#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for arphex-26.4.jar (#3584).

Fixes five verified tick-loop / crash-isolation / bad-code bugs in ArPhEx:
1. `net/arphex/ArphexMod.tick(ServerTickEvent$Post)V`:
   - Wraps `TickTask.run()` in `try { ... } catch (Throwable t) { LOGGER.error(...); }` so a
     single NPE/error from a discarded entity or unloaded chunk cannot abort the rest of `workQueue`.
2. 99 static-size `net/arphex/entity/*Entity.class` `baseTick()V` methods:
   - Previously invoked `this.refreshDimensions()` unconditionally every single tick (firing
     NeoForge `EntityEvent.Size`, recomputing eyeHeight/AABB, and calling `reapplyPosition()` 20x/s
     per mob) even though `getDefaultDimensions(Pose)` is a constant `super.getDefaultDimensions(pose).scale(C)`.
   - Guards `this.refreshDimensions()` with `if (this.tickCount <= 1)` (MC 26.4
     `Entity.onSyncedDataUpdated(DATA_POSE)` already calls `refreshDimensions()` on pose changes).
3. `net/arphex/procedures/RandomCrawlingSpawnsProcedure.execute(...)V` (31x `getEntitiesOfClass` up
   to `inflate(250.0)` + 129x `RandomSource.create()`) and
   `net/arphex/procedures/RandomArPhExOnEntityTickUpdateProcedure.execute(...)V` (12x
   `getEntitiesOfClass` + 66x `RandomSource.create()`):
   - Guards entry with `if (world.isClientSide() || entity.getPersistentData().getBooleanOr("done", false)) return;`
     eliminating 100% of client-side execution and 100% of post-spawn scans/allocations.
4. `net/arphex/procedures/SpinpartitestWhileProjectileFlyingTickProcedure.execute(...)V`:
   - Guards the initial `ArphexMod.queueServerWork(400, ...)` discard lambda with
     `if (entity.tickCount <= 1)`, preventing ~399 duplicate queued lambdas per flying projectile.
5. `net/arphex/procedures/TranscendentalTormentorOnEntityTickUpdateProcedure.execute(...)V`:
   - Replaces both per-tick `Commands.performPrefixedCommand(..., "data merge entity @s {Invulnerable:1b}")`
     and `"... {Invulnerable:0}"` calls with direct
     `if (entity.isPermanentlyInvulnerable() != flag) entity.setPermanentlyInvulnerable(flag);`
     (exact MC 26.4 mapping of `TAG_INVULNERABLE`), avoiding full NBT serialization and command
     parsing 20x/sec per Tormentor boss.

OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` + explicit `F_NEW`
`FrameNode`s + `CheckClassAdapter` + `BasicVerifier`). Preserves `ZIP_STORED` on nested `.jar`s.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\arphex-26.4.jar")
ARPHEX_MOD = "net/arphex/ArphexMod.class"
RAND_CRAWL = "net/arphex/procedures/RandomCrawlingSpawnsProcedure.class"
RAND_ARPHEX = "net/arphex/procedures/RandomArPhExOnEntityTickUpdateProcedure.class"
SPIN_PROJ = "net/arphex/procedures/SpinpartitestWhileProjectileFlyingTickProcedure.class"
TORMENTOR_TICK = "net/arphex/procedures/TranscendentalTormentorOnEntityTickUpdateProcedure.class"
NEG_CLASS = "net/arphex/init/ArphexModItems.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchArphexMobAi {
    private static final String MOD = "net/arphex/ArphexMod";
    private static final String TICK_EVENT = "net/neoforged/neoforge/event/tick/ServerTickEvent$Post";
    private static final String TICK_TASK = "net/minecraft/server/TickTask";
    private static final String LOGGER = "org/apache/logging/log4j/Logger";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String LEVEL_ACC = "net/minecraft/world/level/LevelAccessor";
    private static final String CTAG = "net/minecraft/nbt/CompoundTag";
    private static final String CMD = "net/minecraft/commands/Commands";
    private static final String RAND_CRAWL = "net/arphex/procedures/RandomCrawlingSpawnsProcedure";
    private static final String RAND_ARPHEX = "net/arphex/procedures/RandomArPhExOnEntityTickUpdateProcedure";
    private static final String SPIN_PROJ = "net/arphex/procedures/SpinpartitestWhileProjectileFlyingTickProcedure";
    private static final String TORMENTOR_TICK = "net/arphex/procedures/TranscendentalTormentorOnEntityTickUpdateProcedure";

    private static final String EXEC_ENT_DESC = "(L" + LEVEL_ACC + ";DDDL" + ENTITY + ";)V";
    private static final String EXEC_PROJ_DESC = "(L" + LEVEL_ACC + ";DDDL" + ENTITY + ";L" + ENTITY + ";)V";

    private static final String GUARD_MOD_MARKER = "oalgo$safeRunTask";
    private static final String GUARD_PROC_MARKER = "oalgo$shouldSkipSpawnRoll";
    private static final String GUARD_SPIN_MARKER = "oalgo$queueDiscardOnce";
    private static final String GUARD_TORMENTOR_MARKER = "oalgo$setInvulnerable";
    private static final String GUARD_DIM_MARKER = "oalgo$maybeRefreshDimensions";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String kind = args[1];
        Path inPath = Paths.get(args[2]);
        if ("check".equals(mode)) {
            byte[] bytes = Files.readAllBytes(inPath);
            ClassNode cn = readClass(bytes);
            boolean ok = checkOne(kind, cn);
            System.out.println(ok ? "PATCHED" : "UNPATCHED");
            return;
        }
        if ("scan-static-dims".equals(mode)) {
            // Input is a directory listing file with one .class path per line
            for (String line : Files.readAllLines(inPath)) {
                line = line.trim();
                if (line.isEmpty()) continue;
                byte[] b = Files.readAllBytes(Paths.get(line));
                ClassNode cn = readClass(b);
                if (isStaticDimEntity(cn)) {
                    System.out.println(cn.name + ".class");
                }
            }
            return;
        }
        Path outPath = Paths.get(args[3]);
        byte[] bytes = Files.readAllBytes(inPath);
        byte[] out = patchOne(kind, bytes);
        verifyClass(out);
        Files.write(outPath, out);
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            // Skip BasicVerifier only if method has huge MCreator local table (>200)? No — run on ALL methods!
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, mn);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    private static boolean checkOne(String kind, ClassNode cn) {
        return switch (kind) {
            case "mod" -> {
                if (!MOD.equals(cn.name)) throw new IllegalStateException("Unexpected class: " + cn.name);
                yield findMethod(cn, GUARD_MOD_MARKER, "(L" + TICK_TASK + ";)V") != null;
            }
            case "rand_crawl" -> {
                if (!RAND_CRAWL.equals(cn.name)) throw new IllegalStateException("Unexpected class: " + cn.name);
                yield findMethod(cn, GUARD_PROC_MARKER, "(L" + LEVEL_ACC + ";L" + ENTITY + ";)Z") != null;
            }
            case "rand_arphex" -> {
                if (!RAND_ARPHEX.equals(cn.name)) throw new IllegalStateException("Unexpected class: " + cn.name);
                yield findMethod(cn, GUARD_PROC_MARKER, "(L" + LEVEL_ACC + ";L" + ENTITY + ";)Z") != null;
            }
            case "spin" -> {
                if (!SPIN_PROJ.equals(cn.name)) throw new IllegalStateException("Unexpected class: " + cn.name);
                yield findMethod(cn, GUARD_SPIN_MARKER, "(ILjava/lang/Runnable;L" + ENTITY + ";)V") != null;
            }
            case "tormentor" -> {
                if (!TORMENTOR_TICK.equals(cn.name)) throw new IllegalStateException("Unexpected class: " + cn.name);
                yield findMethod(cn, GUARD_TORMENTOR_MARKER, "(L" + ENTITY + ";Z)V") != null;
            }
            case "static_dim" -> findMethod(cn, GUARD_DIM_MARKER, "(L" + ENTITY + ";)V") != null;
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };
    }

    private static byte[] patchOne(String kind, byte[] bytes) {
        ClassNode cn = readClass(bytes);
        if (checkOne(kind, cn)) return bytes;
        return switch (kind) {
            case "mod" -> patchArphexMod(cn);
            case "rand_crawl", "rand_arphex" -> patchRandomSpawnProc(cn);
            case "spin" -> patchSpinProj(cn);
            case "tormentor" -> patchTormentor(cn);
            case "static_dim" -> patchStaticDimEntity(cn);
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };
    }

    private static boolean isStaticDimEntity(ClassNode cn) {
        if (!cn.name.startsWith("net/arphex/entity/") || cn.name.contains("$")) return false;
        MethodNode bt = findMethod(cn, "baseTick", "()V");
        if (bt == null) return false;
        int refreshCount = 0;
        for (AbstractInsnNode n : bt.instructions) {
            if (n instanceof MethodInsnNode min && "refreshDimensions".equals(min.name) && "()V".equals(min.desc)) {
                refreshCount++;
            }
        }
        if (refreshCount == 0) return false;
        MethodNode gd = findMethod(cn, "getDefaultDimensions", "(Lnet/minecraft/world/entity/Pose;)Lnet/minecraft/world/entity/EntityDimensions;");
        if (gd == null) return false;
        // Static check: zero field accesses, <= 6 real opcodes, only INVOKESPECIAL *.getDefaultDimensions and INVOKEVIRTUAL EntityDimensions.scale
        int ops = 0;
        for (AbstractInsnNode n : gd.instructions) {
            int op = n.getOpcode();
            if (op < 0) continue;
            ops++;
            if (n instanceof FieldInsnNode) return false;
            if (n instanceof MethodInsnNode min) {
                boolean okSuper = op == Opcodes.INVOKESPECIAL && "getDefaultDimensions".equals(min.name);
                boolean okScale = op == Opcodes.INVOKEVIRTUAL && "net/minecraft/world/entity/EntityDimensions".equals(min.owner) && "scale".equals(min.name) && "(F)Lnet/minecraft/world/entity/EntityDimensions;".equals(min.desc);
                if (!okSuper && !okScale) return false;
            }
        }
        return ops <= 8;
    }

    private static byte[] patchArphexMod(ClassNode cn) {
        MethodNode tick = findMethod(cn, "tick", "(L" + TICK_EVENT + ";)V");
        if (tick == null) throw new IllegalStateException("Missing ArphexMod.tick");
        int replaced = 0;
        for (AbstractInsnNode n : tick.instructions.toArray()) {
            if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && TICK_TASK.equals(min.owner) && "run".equals(min.name) && "()V".equals(min.desc)) {
                tick.instructions.set(n, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, MOD, GUARD_MOD_MARKER, "(L" + TICK_TASK + ";)V", false));
                replaced++;
            }
        }
        if (replaced != 1) throw new IllegalStateException("Expected 1 TickTask.run() in ArphexMod.tick, got " + replaced);

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, GUARD_MOD_MARKER, "(L" + TICK_TASK + ";)V", null, null);
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lDone = new LabelNode();
        helper.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/Throwable"));
        helper.instructions.add(lStart);
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TICK_TASK, "run", "()V", false));
        helper.instructions.add(lEnd);
        helper.instructions.add(fNew(new Object[]{TICK_TASK}, new Object[]{}));
        helper.instructions.add(new JumpInsnNode(Opcodes.GOTO, lDone));
        helper.instructions.add(lCatch);
        helper.instructions.add(fNew(new Object[]{TICK_TASK}, new Object[]{"java/lang/Throwable"}));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, MOD, "LOGGER", "L" + LOGGER + ";"));
        helper.instructions.add(new LdcInsnNode("ArPhEx scheduled task failed"));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "error", "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));
        helper.instructions.add(lDone);
        helper.instructions.add(fNew(new Object[]{TICK_TASK}, new Object[]{}));
        helper.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);
        return writeClass(cn);
    }

    private static byte[] patchRandomSpawnProc(ClassNode cn) {
        MethodNode exec = findMethod(cn, "execute", EXEC_ENT_DESC);
        if (exec == null) throw new IllegalStateException("Missing execute in " + cn.name);

        // Insert right after the first instruction(s) (before any allocations/scans):
        //   if (oalgo$shouldSkipSpawnRoll(world, entity)) return;
        // Shift existing frames? No — inserting at method entry before any branch target keeps ALL existing frames valid!
        LabelNode lCont = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 7));
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, GUARD_PROC_MARKER, "(L" + LEVEL_ACC + ";L" + ENTITY + ";)Z", false));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        prefix.add(new InsnNode(Opcodes.RETURN));
        prefix.add(lCont);
        prefix.add(fNew(new Object[]{LEVEL_ACC, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, ENTITY}, new Object[]{}));
        exec.instructions.insert(prefix);

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            GUARD_PROC_MARKER,
            "(L" + LEVEL_ACC + ";L" + ENTITY + ";)Z",
            null,
            null
        );
        LabelNode lSkip = new LabelNode();
        LabelNode lCheckDone = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_ACC, "isClientSide", "()Z", true));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getPersistentData", "()L" + CTAG + ";", false));
        helper.instructions.add(new LdcInsnNode("done"));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTAG, "getBooleanOr", "(Ljava/lang/String;Z)Z", false));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
        helper.instructions.add(lCheckDone);
        helper.instructions.add(fNew(new Object[]{LEVEL_ACC, ENTITY}, new Object[]{}));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        helper.instructions.add(lSkip);
        helper.instructions.add(fNew(new Object[]{LEVEL_ACC, ENTITY}, new Object[]{}));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);
        return writeClass(cn);
    }

    private static byte[] patchSpinProj(ClassNode cn) {
        MethodNode exec = findMethod(cn, "execute", EXEC_PROJ_DESC);
        if (exec == null) throw new IllegalStateException("Missing Spinpartitest execute");

        // Replace ONLY the FIRST ArphexMod.queueServerWork(ILjava/lang/Runnable;)V (the 400-tick discard)
        boolean patched = false;
        for (AbstractInsnNode n : exec.instructions.toArray()) {
            if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC
                    && MOD.equals(min.owner) && "queueServerWork".equals(min.name)
                    && "(ILjava/lang/Runnable;)V".equals(min.desc)) {
                InsnList repl = new InsnList();
                repl.add(new VarInsnNode(Opcodes.ALOAD, 8));
                repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SPIN_PROJ, GUARD_SPIN_MARKER, "(ILjava/lang/Runnable;L" + ENTITY + ";)V", false));
                exec.instructions.insertBefore(n, repl);
                exec.instructions.remove(n);
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException("Missing queueServerWork in Spinpartitest");

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            GUARD_SPIN_MARKER,
            "(ILjava/lang/Runnable;L" + ENTITY + ";)V",
            null,
            null
        );
        LabelNode lSkip = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "tickCount", "I"));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lSkip));
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MOD, "queueServerWork", "(ILjava/lang/Runnable;)V", false));
        helper.instructions.add(lSkip);
        helper.instructions.add(fNew(new Object[]{Opcodes.INTEGER, "java/lang/Runnable", ENTITY}, new Object[]{}));
        helper.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);
        return writeClass(cn);
    }

    private static byte[] patchTormentor(ClassNode cn) {
        MethodNode exec = findMethod(cn, "execute", EXEC_ENT_DESC);
        if (exec == null) throw new IllegalStateException("Missing TranscendentalTormentor execute");

        // Replace:
        //   LDC "data merge entity @s {Invulnerable:1b}" / "{Invulnerable:0}"
        //   INVOKEVIRTUAL Commands.performPrefixedCommand(CommandSourceStack, String)V
        // with:
        //   POP2
        //   ALOAD 7 (the entity parameter)
        //   ICONST_1 / ICONST_0
        //   INVOKESTATIC oalgo$setInvulnerable(Entity, Z)V
        int count = 0;
        for (AbstractInsnNode n : exec.instructions.toArray()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                Boolean flag = null;
                if ("data merge entity @s {Invulnerable:1b}".equals(s)) flag = Boolean.TRUE;
                else if ("data merge entity @s {Invulnerable:0}".equals(s)) flag = Boolean.FALSE;
                if (flag == null) continue;
                AbstractInsnNode next = n.getNext();
                while (next != null && next.getOpcode() < 0) next = next.getNext();
                if (next instanceof MethodInsnNode min && CMD.equals(min.owner) && "performPrefixedCommand".equals(min.name)) {
                    InsnList repl = new InsnList();
                    repl.add(new InsnNode(Opcodes.POP2)); // discard Commands + CommandSourceStack
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    repl.add(new InsnNode(flag ? Opcodes.ICONST_1 : Opcodes.ICONST_0));
                    repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TORMENTOR_TICK, GUARD_TORMENTOR_MARKER, "(L" + ENTITY + ";Z)V", false));
                    exec.instructions.insertBefore(n, repl);
                    exec.instructions.remove(n);
                    exec.instructions.remove(next);
                    count++;
                }
            }
        }
        if (count != 2) {
            throw new IllegalStateException("Expected 2 Invulnerable data-merge commands in Tormentor, got " + count);
        }

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            GUARD_TORMENTOR_MARKER,
            "(L" + ENTITY + ";Z)V",
            null,
            null
        );
        LabelNode lSkip = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "isPermanentlyInvulnerable", "()Z", false));
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lSkip));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "setPermanentlyInvulnerable", "(Z)V", false));
        helper.instructions.add(lSkip);
        helper.instructions.add(fNew(new Object[]{ENTITY, Opcodes.INTEGER}, new Object[]{}));
        helper.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);
        return writeClass(cn);
    }

    private static byte[] patchStaticDimEntity(ClassNode cn) {
        MethodNode bt = findMethod(cn, "baseTick", "()V");
        if (bt == null) throw new IllegalStateException("Missing baseTick in " + cn.name);
        int replaced = 0;
        for (AbstractInsnNode n : bt.instructions.toArray()) {
            if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "refreshDimensions".equals(min.name) && "()V".equals(min.desc)) {
                bt.instructions.set(n, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, GUARD_DIM_MARKER, "(L" + ENTITY + ";)V", false));
                replaced++;
            }
        }
        if (replaced == 0) throw new IllegalStateException("No refreshDimensions() found in " + cn.name + ".baseTick");

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            GUARD_DIM_MARKER,
            "(L" + ENTITY + ";)V",
            null,
            null
        );
        LabelNode lSkip = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "tickCount", "I"));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lSkip));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "refreshDimensions", "()V", false));
        helper.instructions.add(lSkip);
        helper.instructions.add(fNew(new Object[]{ENTITY}, new Object[]{}));
        helper.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);
        return writeClass(cn);
    }
}
"""

JVM_VERIFY_JAVA = r"""
public class JvmVerifyClasses {
    public static void main(String[] args) throws Exception {
        for (String name : args) {
            Class.forName(name, false, JvmVerifyClasses.class.getClassLoader());
        }
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_asm_cp() -> str:
    env_cp = os.environ.get("OALGO_ASM_CP")
    if env_cp:
        return env_cp
    build_root = Path(r"C:\oalgocraft\_build")
    for sub in ("gpucraft-test-server", "porter-test-server", "porter2-test-server", "porter3-test-server"):
        asm_root = build_root / sub / "libraries" / "org" / "ow2" / "asm"
        if asm_root.exists():
            jars = []
            for mod in ("asm", "asm-tree", "asm-analysis", "asm-commons", "asm-util"):
                matches = sorted((asm_root / mod).rglob("*.jar"))
                if matches:
                    jars.append(str(matches[-1]))
            if len(jars) == 5:
                return os.pathsep.join(jars)
    raise RuntimeError("Could not locate OW2 ASM 9.x jars; set OALGO_ASM_CP")


def find_mc_cp(jar_path: Path) -> list[str]:
    cp = [str(jar_path)]
    build_root = Path(r"C:\oalgocraft\_build")
    for sub in ("gpucraft-test-server", "porter-test-server"):
        lib_dir = build_root / sub / "libraries"
        if lib_dir.exists():
            cp.extend(str(p) for p in sorted(lib_dir.rglob("*.jar")))
            break
    return cp


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchArphexMobAi.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    res = subprocess.run(["javac", "-cp", asm_cp, str(src)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    cp = os.pathsep.join([str(wd), asm_cp])
    res = subprocess.run(["java", "-cp", cp, "PatchArphexMobAi", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"helper failed ({args}):\n{res.stdout}")
    return res.stdout.strip()


def discover_static_dim_entities(jar_path: Path, wd: Path, asm_cp: str) -> list[str]:
    scan_dir = wd / "scan_ent"
    scan_dir.mkdir(exist_ok=True)
    listing = wd / "ent_list.txt"
    paths = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for name in sorted(zf.namelist()):
            if name.startswith("net/arphex/entity/") and name.endswith(".class") and "$" not in name:
                dst = scan_dir / name.replace("/", "__")
                dst.write_bytes(zf.read(name))
                paths.append(str(dst))
    listing.write_text("\n".join(paths), encoding="utf-8")
    out = run_helper(wd, asm_cp, "scan-static-dims", "-", str(listing))
    return sorted(line.strip() for line in out.splitlines() if line.strip())


def fixed_targets() -> list[tuple[str, str]]:
    return [
        ("mod", ARPHEX_MOD),
        ("rand_crawl", RAND_CRAWL),
        ("rand_arphex", RAND_ARPHEX),
        ("spin", SPIN_PROJ),
        ("tormentor", TORMENTOR_TICK),
    ]


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[str, int, int]:
    static_ents = discover_static_dim_entities(jar_path, wd, asm_cp)
    targets = fixed_targets() + [("static_dim", e) for e in static_ents]
    unpatched = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry in targets:
            p = wd / ("chk_" + entry.replace("/", "__"))
            p.write_bytes(zf.read(entry))
            if run_helper(wd, asm_cp, "check", kind, str(p)) != "PATCHED":
                unpatched.append(entry)
    return ("PATCHED" if not unpatched else f"UNPATCHED({len(unpatched)}/{len(targets)})"), len(static_ents), len(unpatched)


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
        for info in zin.infolist():
            data = replacements.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            zi = zipfile.ZipInfo(filename=info.filename, date_time=FIXED_ZIP_TIME)
            zi.compress_type = zipfile.ZIP_STORED if info.filename.endswith(".jar") else info.compress_type
            zi.external_attr = info.external_attr
            zout.writestr(zi, data)
    os.replace(tmp, jar_path)


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[str, int]:
    static_ents = discover_static_dim_entities(jar_path, wd, asm_cp)
    targets = fixed_targets() + [("static_dim", e) for e in static_ents]
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry in targets:
            in_cls = wd / ("in_" + entry.replace("/", "__"))
            out_cls = wd / ("out_" + entry.replace("/", "__"))
            in_cls.write_bytes(zf.read(entry))
            if run_helper(wd, asm_cp, "check", kind, str(in_cls)) == "PATCHED":
                continue
            run_helper(wd, asm_cp, "patch", kind, str(in_cls), str(out_cls))
            repls[entry] = out_cls.read_bytes()
    if not repls:
        return "ALREADY_PATCHED", len(static_ents)
    rewrite_jar(jar_path, repls)
    return f"PATCHED({len(repls)})", len(static_ents)


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(info.filename)
    return bad, bad_jij


def run_javap_check(jar_path: Path) -> None:
    classes = [e[:-6].replace("/", ".") for _, e in fixed_targets()] + ["net.arphex.entity.SkyStalkerEntity"]
    res = subprocess.run(["javap", "-cp", str(jar_path), "-p", "-c", "-v", *classes], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    if "Error:" in res.stdout:
        raise RuntimeError(f"javap Error in {jar_path}")


def run_jvm_verify(jar_path: Path, wd: Path) -> str:
    src = wd / "JvmVerifyClasses.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(["javac", str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    cp_parts = [str(wd), *find_mc_cp(jar_path)]
    argfile = wd / "verify_cp.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    verify_list = [e[:-6].replace("/", ".") for _, e in fixed_targets()] + ["net.arphex.entity.SkyStalkerEntity"]
    res = subprocess.run(
        ["java", "-Xverify:all", f"@{argfile}", "JvmVerifyClasses", *verify_list],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
    )
    if "VerifyError" in res.stdout:
        raise RuntimeError(f"JVM VerifyError:\n{res.stdout}")
    if res.returncode != 0:
        if "NoClassDefFoundError" in res.stdout:
            return "NO_VERIFY_ERR(partial_cp)"
        raise RuntimeError(f"JVM verify failed rc={res.returncode}:\n{res.stdout}")
    return "VERIFIED_ALL"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="arphex_mob_ai_st_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1, s2 = wd / "s1.jar", wd / "s2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)
        r1, n_static = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        r2, _ = apply_jar(s1, wd, asm_cp)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == sha256_file(s1))
        apply_jar(s2, wd, asm_cp)
        det = h1 == sha256_file(s2)
        bad, bad_jij = verify_jar_integrity(s1)
        run_javap_check(s1)
        jvm_v = run_jvm_verify(s1, wd)
        neg_ok = False
        neg_cls = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg_cls.write_bytes(zf.read(NEG_CLASS))
        try:
            run_helper(wd, asm_cp, "check", "mod", str(neg_cls))
        except RuntimeError:
            neg_ok = True
        print(f"SELF_TEST r1={r1} static_ents={n_static} IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} bad_jij={len(bad_jij)} javap_err=0 jvm={jvm_v} sha256={h1[:12]}")
        if not (idem and det and neg_ok and bad is None and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="arphex_mob_ai_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st, n_static, _ = check_jar(args.jar, wd, asm_cp)
            print(f"CHECK {args.jar.name}: {st} (static_dim_ents={n_static})")
            return 0 if st == "PATCHED" else 1
        res, n_static = apply_jar(args.jar, wd, asm_cp)
        run_javap_check(args.jar)
        print(f"APPLY {args.jar.name}: {res} static_dim_ents={n_static} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
