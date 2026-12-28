#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Slice 10:
Chunkloading, claims, backups & server utility hotspots (MC 26.4).

Confirmed bytecode fixes (3 JARs, 3 classes):

1. `PerfUtils-Suite-26.4.jar`:
   - `de/melanx/simplebackups/sbk/SbkWriter`:
     `compress(...)` spawns `Math.max(1, Runtime.getRuntime().availableProcessors() - 1)`
     normal-priority, non-daemon worker threads (`Executors.newFixedThreadPool(threads)`)
     with `inFlight = threads * 2` queued frames (up to 128 MiB unpacked each).
     On a 16C/32T host that starts 31 CPU-bound non-daemon threads during every
     SBK backup, starving the Minecraft server thread, GC, and chunk-gen workers
     and risking shutdown hangs.
     Fix: cap thread count via `oalgo$sbkThreadCount()` to
     `Math.max(1, Math.min(4, availableProcessors() / 4))` (4 workers / 8 in-flight
     frames on 16C/32T) and pass `oalgo$sbkThreadFactory()` producing daemon threads
     named `"SimpleBackups-SBK-Worker"` at priority `Thread.NORM_PRIORITY - 1` (4).

2. `open-parties-and-claims-neoforge-26.4-0.34.1.jar`:
   - `xaero/pac/common/server/claims/forceload/ForceLoadTicketManager`:
     `removeTicket(Identifier, UUID, int, int)` dereferences
     `playerTickets.remove(new ClaimTicket(...)).isEnabled()` without a null check,
     throwing `NullPointerException` on the server thread if a ticket is missing or
     desynced (e.g., duplicate removal or addon API call).
     Fix: guard `if (ticket != null && ticket.isEnabled())`.

3. `Almanac-Suite-26.4.jar`:
   - `com/frikinjay/letmedespawn/util/DespawnUtil`:
     `isCountedByTrialSpawner(Mob)` scans the 7x7 chunk area (`radius = 3`, 49 chunks)
     TWICE when `trialSpawnerPos == null`: first in `isTrialAreaLoaded` (49x
     `getChunkNow`), then again in `findCountingTrialSpawner` (49x more `getChunkNow`
     calls plus iterating every BlockEntity in all 49 chunks), and calls
     `countsTrialMob(level, be.getBlockPos(), uuid)` which performs a redundant
     `level.getBlockEntity(pos)` lookup even though the `TrialSpawnerBlockEntity` is
     already in hand.
     Fix: replace the double-pass block with single-pass
     `oalgo$checkTrialAreaSinglePass(ServerLevel, Mob, DespawnTracked)` which scans
     the 7x7 chunk grid once, checks `TrialSpawnerBlockEntity` state directly, caches
     `trialSpawnerPos` immediately when found (even if unrelated corners are unloaded),
     and otherwise preserves exact keep/release semantics.

Usage:
  py -B port/tools/patch_srvhh_10_claims_utils_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py -B port/tools/patch_srvhh_10_claims_utils_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

JAR_SPEC: dict[str, list[tuple[str, str]]] = {
    "PerfUtils-Suite-26.4.jar": [
        ("sbk_writer", "de/melanx/simplebackups/sbk/SbkWriter.class"),
    ],
    "open-parties-and-claims-neoforge-26.4-0.34.1.jar": [
        ("opac_ticket_mgr", "xaero/pac/common/server/claims/forceload/ForceLoadTicketManager.class"),
    ],
    "Almanac-Suite-26.4.jar": [
        ("lmd_despawn_util", "com/frikinjay/letmedespawn/util/DespawnUtil.class"),
    ],
}

JAVA_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSrvhh10ClaimsUtils {
    static final int ASM_API = Opcodes.ASM9;

    static ClassNode readClass(Path path) throws Exception {
        byte[] bytes = Files.readAllBytes(path);
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur.getOpcode() < 0)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur.getOpcode() < 0)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    static void writeAndVerify(ClassNode cn, Path outPath, boolean computeFrames) throws Exception {
        int flags = computeFrames ? ClassWriter.COMPUTE_FRAMES : ClassWriter.COMPUTE_MAXS;
        ClassWriter cw = new ClassWriter(flags) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                if (type1.equals(type2)) {
                    return type1;
                }
                if ((type1.endsWith("Exception") && type2.endsWith("Exception"))) {
                    return "java/lang/Exception";
                }
                try {
                    return super.getCommonSuperClass(type1, type2);
                } catch (RuntimeException | LinkageError ex) {
                    return "java/lang/Object";
                }
            }
        };
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassReader cr = new ClassReader(out);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);

        ClassNode checkNode = new ClassNode(ASM_API);
        cr.accept(checkNode, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checkNode.methods) {
            analyzer.analyze(checkNode.name, mn);
        }

        Files.write(outPath, out);
    }

    // 1. PerfUtils-Suite-26.4.jar: de/melanx/simplebackups/sbk/SbkWriter
    static int patchSbkWriter(Path inPath, Path outPath) throws Exception {
        ClassNode cn = readClass(inPath);
        String tcDesc = "()I";
        String ntDesc = "(Ljava/lang/Runnable;)Ljava/lang/Thread;";
        String tfDesc = "()Ljava/util/concurrent/ThreadFactory;";
        if (hasMethod(cn, "oalgo$sbkThreadCount", tcDesc)) {
            return 0;
        }

        MethodNode compress = requireMethod(
                cn,
                "compress",
                "(Ljava/nio/file/Path;Ljava/util/List;Ljava/nio/file/Path;Ljava/nio/file/Path;"
                        + "Lde/melanx/simplebackups/sbk/SbkWriteOptions;"
                        + "Lde/melanx/simplebackups/sbk/SbkReadErrorHandler;"
                        + "Lde/melanx/simplebackups/sbk/SbkProgress;)J");

        // Replace:
        //   ICONST_1
        //   INVOKESTATIC java/lang/Runtime.getRuntime ()Ljava/lang/Runtime;
        //   INVOKEVIRTUAL java/lang/Runtime.availableProcessors ()I
        //   ICONST_1
        //   ISUB
        //   INVOKESTATIC java/lang/Math.max (II)I
        // with:
        //   INVOKESTATIC de/melanx/simplebackups/sbk/SbkWriter.oalgo$sbkThreadCount ()I
        int replacedThreads = 0;
        for (AbstractInsnNode n = compress.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ICONST_1) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                AbstractInsnNode n5 = nextReal(n4);
                if (n1 instanceof MethodInsnNode m1
                        && m1.owner.equals("java/lang/Runtime") && m1.name.equals("getRuntime")
                        && n2 instanceof MethodInsnNode m2
                        && m2.owner.equals("java/lang/Runtime") && m2.name.equals("availableProcessors")
                        && n3 != null && n3.getOpcode() == Opcodes.ICONST_1
                        && n4 != null && n4.getOpcode() == Opcodes.ISUB
                        && n5 instanceof MethodInsnNode m5
                        && m5.owner.equals("java/lang/Math") && m5.name.equals("max") && m5.desc.equals("(II)I")) {
                    compress.instructions.set(n, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, cn.name, "oalgo$sbkThreadCount", tcDesc, false));
                    compress.instructions.remove(n1);
                    compress.instructions.remove(n2);
                    compress.instructions.remove(n3);
                    compress.instructions.remove(n4);
                    compress.instructions.remove(n5);
                    replacedThreads++;
                    break;
                }
            }
        }
        if (replacedThreads != 1) {
            throw new IllegalStateException("Expected 1 thread-count calc in SbkWriter.compress, got " + replacedThreads);
        }

        // Replace:
        //   INVOKESTATIC java/util/concurrent/Executors.newFixedThreadPool (I)Ljava/util/concurrent/ExecutorService;
        // with:
        //   INVOKESTATIC de/melanx/simplebackups/sbk/SbkWriter.oalgo$sbkThreadFactory ()Ljava/util/concurrent/ThreadFactory;
        //   INVOKESTATIC java/util/concurrent/Executors.newFixedThreadPool (ILjava/util/concurrent/ThreadFactory;)Ljava/util/concurrent/ExecutorService;
        int replacedPool = 0;
        for (AbstractInsnNode n = compress.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKESTATIC
                    && m.owner.equals("java/util/concurrent/Executors")
                    && m.name.equals("newFixedThreadPool")
                    && m.desc.equals("(I)Ljava/util/concurrent/ExecutorService;")) {
                compress.instructions.insertBefore(n, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$sbkThreadFactory", tfDesc, false));
                compress.instructions.set(n, new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "java/util/concurrent/Executors",
                        "newFixedThreadPool",
                        "(ILjava/util/concurrent/ThreadFactory;)Ljava/util/concurrent/ExecutorService;",
                        false));
                replacedPool++;
                break;
            }
        }
        if (replacedPool != 1) {
            throw new IllegalStateException("Expected 1 newFixedThreadPool in SbkWriter.compress, got " + replacedPool);
        }

        // Add private static int oalgo$sbkThreadCount()
        MethodNode tc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sbkThreadCount", tcDesc, null, null);
        tc.instructions.add(new InsnNode(Opcodes.ICONST_1));
        tc.instructions.add(new InsnNode(Opcodes.ICONST_4));
        tc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Runtime", "getRuntime", "()Ljava/lang/Runtime;", false));
        tc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Runtime", "availableProcessors", "()I", false));
        tc.instructions.add(new InsnNode(Opcodes.ICONST_4));
        tc.instructions.add(new InsnNode(Opcodes.IDIV));
        tc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        tc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        tc.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(tc);

        // Add private static Thread oalgo$sbkNewThread(Runnable)
        MethodNode nt = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sbkNewThread", ntDesc, null, null);
        nt.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Thread"));
        nt.instructions.add(new InsnNode(Opcodes.DUP));
        nt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        nt.instructions.add(new LdcInsnNode("SimpleBackups-SBK-Worker"));
        nt.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Thread", "<init>", "(Ljava/lang/Runnable;Ljava/lang/String;)V", false));
        nt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        nt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        nt.instructions.add(new InsnNode(Opcodes.ICONST_1));
        nt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setDaemon", "(Z)V", false));
        nt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        nt.instructions.add(new InsnNode(Opcodes.ICONST_4));
        nt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setPriority", "(I)V", false));
        nt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        nt.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(nt);

        // Add private static ThreadFactory oalgo$sbkThreadFactory()
        MethodNode tf = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sbkThreadFactory", tfDesc, null, null);
        Handle bsm = new Handle(
                Opcodes.H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                        + "Ljava/lang/invoke/CallSite;",
                false);
        Handle target = new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$sbkNewThread", ntDesc, false);
        Type sam = Type.getType(ntDesc);
        tf.instructions.add(new InvokeDynamicInsnNode("newThread", tfDesc, bsm, sam, target, sam));
        tf.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(tf);

        writeAndVerify(cn, outPath, false);
        return 1;
    }

    // 2. open-parties-and-claims: ForceLoadTicketManager.removeTicket null-guard
    static int patchOpacTicketMgr(Path inPath, Path outPath) throws Exception {
        ClassNode cn = readClass(inPath);
        MethodNode mn = requireMethod(cn, "removeTicket", "(Lnet/minecraft/resources/Identifier;Ljava/util/UUID;II)V");

        // Idempotency check: IFNULL already inserted before ClaimTicket.isEnabled()
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && m.owner.equals("xaero/pac/common/server/claims/forceload/ClaimTicket")
                    && m.name.equals("isEnabled")
                    && m.desc.equals("()Z")) {
                AbstractInsnNode p1 = prevReal(n); // aload 6
                AbstractInsnNode p2 = prevReal(p1); // ifnull
                if (p2 != null && p2.getOpcode() == Opcodes.IFNULL) {
                    return 0;
                }
                AbstractInsnNode next = nextReal(n);
                if (p1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD
                        && next instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFEQ) {
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, v.var));
                    guard.add(new JumpInsnNode(Opcodes.IFNULL, jmp.label));
                    mn.instructions.insertBefore(p1, guard);
                    writeAndVerify(cn, outPath, false);
                    return 1;
                }
                throw new IllegalStateException("Unexpected bytecode around ClaimTicket.isEnabled in removeTicket");
            }
        }
        throw new IllegalStateException("Could not locate ClaimTicket.isEnabled in ForceLoadTicketManager.removeTicket");
    }

    // 3. Almanac-Suite-26.4.jar: DespawnUtil single-pass trial spawner area scan
    static int patchLmdDespawnUtil(Path inPath, Path outPath) throws Exception {
        ClassNode cn = readClass(inPath);
        String helperDesc = "(Lnet/minecraft/server/level/ServerLevel;"
                + "Lnet/minecraft/world/entity/Mob;"
                + "Lcom/frikinjay/letmedespawn/util/DespawnTracked;)Z";
        if (hasMethod(cn, "oalgo$checkTrialAreaSinglePass", helperDesc)) {
            return 0;
        }

        MethodNode mn = requireMethod(cn, "isCountedByTrialSpawner", "(Lnet/minecraft/world/entity/Mob;)Z");

        // Find start: ALOAD 2; ALOAD 0; INVOKESTATIC isTrialAreaLoaded
        // Find end:   ALOAD 1; ALOAD 3; INVOKEINTERFACE setTrialSpawnerPos
        AbstractInsnNode startNode = null;
        AbstractInsnNode endNode = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (startNode == null
                    && n instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 2) {
                AbstractInsnNode a1 = nextReal(n);
                AbstractInsnNode a2 = nextReal(a1);
                if (a1 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                        && a2 instanceof MethodInsnNode m
                        && m.owner.equals(cn.name) && m.name.equals("isTrialAreaLoaded")) {
                    startNode = n;
                }
            } else if (startNode != null && endNode == null
                    && n instanceof MethodInsnNode m
                    && m.owner.equals("com/frikinjay/letmedespawn/util/DespawnTracked")
                    && m.name.equals("letmedespawn$setTrialSpawnerPos")) {
                endNode = n;
                break;
            }
        }
        if (startNode == null || endNode == null) {
            throw new IllegalStateException("Could not locate double-pass scan block in DespawnUtil.isCountedByTrialSpawner");
        }

        // Remove instructions strictly between startNode and endNode inclusive, replace with helper call + IRETURN
        AbstractInsnNode afterEnd = endNode.getNext();
        AbstractInsnNode cur = startNode;
        while (cur != null && cur != afterEnd) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 2));
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$checkTrialAreaSinglePass", helperDesc, false));
        call.add(new InsnNode(Opcodes.IRETURN));
        if (afterEnd != null) {
            mn.instructions.insertBefore(afterEnd, call);
        } else {
            mn.instructions.add(call);
        }

        // Inject private static boolean oalgo$checkTrialAreaSinglePass(ServerLevel level, Mob mob, DespawnTracked tracked)
        // Locals:
        //   0: ServerLevel level
        //   1: Mob mob
        //   2: DespawnTracked tracked
        //   3: int baseCx
        //   4: int baseCz
        //   5: int radius
        //   6: UUID mobUuid
        //   7: boolean allLoaded
        //   8: int dx
        //   9: int dz
        //  10: LevelChunk chunk
        //  11: Iterator it
        //  12: BlockEntity be
        //  13: TrialSpawnerBlockEntity ts
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$checkTrialAreaSinglePass", helperDesc, null, null);
        InsnList ins = h.instructions;

        LabelNode loopDx = new LabelNode();
        LabelNode loopDxEnd = new LabelNode();
        LabelNode loopDz = new LabelNode();
        LabelNode loopDzNext = new LabelNode();
        LabelNode loopDzEnd = new LabelNode();
        LabelNode loopBe = new LabelNode();
        LabelNode loopBeNext = new LabelNode();
        LabelNode afterLoop = new LabelNode();
        LabelNode retTrue = new LabelNode();

        // baseCx = SectionPos.blockToSectionCoord(mob.getBlockX());
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "getBlockX", "()I", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/SectionPos", "blockToSectionCoord", "(I)I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 3));

        // baseCz = SectionPos.blockToSectionCoord(mob.getBlockZ());
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "getBlockZ", "()I", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/SectionPos", "blockToSectionCoord", "(I)I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 4));

        // radius = trialChunkRadius();
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "trialChunkRadius", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 5));

        // mobUuid = mob.getUUID();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "getUUID", "()Ljava/util/UUID;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // allLoaded = true;
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 7));

        // for (int dx = -radius; dx <= radius; dx++)
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new InsnNode(Opcodes.INEG));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 8));
        ins.add(loopDx);
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, loopDxEnd));

        // for (int dz = -radius; dz <= radius; dz++)
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new InsnNode(Opcodes.INEG));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 9));
        ins.add(loopDz);
        ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, loopDzEnd));

        // LevelChunk chunk = level.getChunkSource().getChunkNow(baseCx + dx, baseCz + dz);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getChunkSource", "()Lnet/minecraft/server/level/ServerChunkCache;", false));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerChunkCache", "getChunkNow", "(II)Lnet/minecraft/world/level/chunk/LevelChunk;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 10));

        // if (chunk == null) { allLoaded = false; continue; }
        LabelNode chunkLoaded = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, chunkLoaded));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 7));
        ins.add(new JumpInsnNode(Opcodes.GOTO, loopDzNext));

        ins.add(chunkLoaded);
        // Iterator it = chunk.getBlockEntities().values().iterator();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunk", "getBlockEntities", "()Ljava/util/Map;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 11));

        ins.add(loopBe);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, loopDzNext));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/entity/BlockEntity"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 12));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 12));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/entity/TrialSpawnerBlockEntity"));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, loopBeNext));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 12));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/entity/TrialSpawnerBlockEntity"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/TrialSpawnerBlockEntity", "getTrialSpawner", "()Lnet/minecraft/world/level/block/entity/trialspawner/TrialSpawner;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/trialspawner/TrialSpawner", "getStateData", "()Lnet/minecraft/world/level/block/entity/trialspawner/TrialSpawnerStateData;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/frikinjay/letmedespawn/mixin/TrialSpawnerStateDataAccessor"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/frikinjay/letmedespawn/mixin/TrialSpawnerStateDataAccessor", "letmedespawn$getCurrentMobs", "()Ljava/util/Set;", true));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, loopBeNext));

        // Found: tracked.letmedespawn$setTrialSpawnerPos(be.getBlockPos()); return true;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 12));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/frikinjay/letmedespawn/util/DespawnTracked", "letmedespawn$setTrialSpawnerPos", "(Lnet/minecraft/core/BlockPos;)V", true));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(loopBeNext);
        ins.add(new JumpInsnNode(Opcodes.GOTO, loopBe));

        ins.add(loopDzNext);
        ins.add(new org.objectweb.asm.tree.IincInsnNode(9, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, loopDz));

        ins.add(loopDzEnd);
        ins.add(new org.objectweb.asm.tree.IincInsnNode(8, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, loopDx));

        ins.add(loopDxEnd);
        // if (!allLoaded) return true;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
        // tracked.letmedespawn$releaseFromTrialSpawner(); return false;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/frikinjay/letmedespawn/util/DespawnTracked", "letmedespawn$releaseFromTrialSpawner", "()V", true));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(retTrue);
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));

        cn.methods.add(h);
        writeAndVerify(cn, outPath, true);
        return 1;
    }

    static int dispatch(String mode, Path inPath, Path outPath) throws Exception {
        switch (mode) {
            case "sbk_writer": return patchSbkWriter(inPath, outPath);
            case "opac_ticket_mgr": return patchOpacTicketMgr(inPath, outPath);
            case "lmd_despawn_util": return patchLmdDespawnUtil(inPath, outPath);
            default: throw new IllegalArgumentException("Unknown mode: " + mode);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length == 0 || args.length % 3 != 0) {
            throw new IllegalArgumentException("Expected triples of <mode> <inClass> <outClass>");
        }
        for (int i = 0; i < args.length; i += 3) {
            String mode = args[i];
            Path inPath = Path.of(args[i + 1]);
            Path outPath = Path.of(args[i + 2]);
            int changed = dispatch(mode, inPath, outPath);
            System.out.println(mode + "=" + changed);
        }
    }
}
"""


def resolve_targets(paths: list[str]) -> list[tuple[Path, list[tuple[str, str]]]]:
    found: list[tuple[Path, list[tuple[str, str]]]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            continue
        if p.is_dir():
            for jar_name, classes in JAR_SPEC.items():
                jar = (p / jar_name).resolve()
                if jar.is_file() and jar not in seen:
                    seen.add(jar)
                    found.append((jar, classes))
        elif p.is_file() and p.name in JAR_SPEC:
            jar = p.resolve()
            if jar not in seen:
                seen.add(jar)
                found.append((jar, JAR_SPEC[p.name]))
    return found


def rewrite_jar_drop_sigs(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Slice 10 OW2 ASM 9.x patcher: SimpleBackups SbkWriter, OPAC ForceLoadTicketManager, LetMeDespawn DespawnUtil (MC 26.4)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 1 if patches are pending, 0 if up to date.")
    group.add_argument("--apply", action="store_true", help="Apply patches atomically and verify.")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9 jars.")
    parser.add_argument("targets", nargs="+", help="Mods directory or target JAR path(s).")
    args = parser.parse_args()

    targets = resolve_targets(args.targets)
    if not targets:
        print(
            "No target jars found (" + ", ".join(JAR_SPEC.keys()) + ").",
            file=sys.stderr,
        )
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    pending_total = 0
    with tempfile.TemporaryDirectory(prefix="patch_srvhh_10_claims_utils_") as td:
        tmp = Path(td)
        java_file = tmp / "PatchSrvhh10ClaimsUtils.java"
        java_file.write_text(JAVA_SRC, encoding="utf-8")
        compile_res = subprocess.run(
            [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(tmp), str(java_file)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if compile_res.returncode != 0:
            print(compile_res.stdout + compile_res.stderr, file=sys.stderr)
            return 2

        full_cp = str(tmp) + os.pathsep + asm_cp

        for jar, class_specs in targets:
            cli_args: list[str] = []
            io_map: dict[str, tuple[str, Path, int]] = {}
            with zipfile.ZipFile(jar, "r") as zf:
                names = set(zf.namelist())
                for mode, cls_entry in class_specs:
                    if cls_entry not in names:
                        print(f"[{jar.name}] Missing {cls_entry}", file=sys.stderr)
                        return 2
                    raw = zf.read(cls_entry)
                    in_cls = tmp / f"{mode}.in.class"
                    out_cls = tmp / f"{mode}.out.class"
                    in_cls.write_bytes(raw)
                    if out_cls.exists():
                        out_cls.unlink()
                    cli_args.extend([mode, str(in_cls), str(out_cls)])
                    io_map[mode] = (cls_entry, out_cls, len(raw))

            res = subprocess.run(
                [java, "-cp", full_cp, "PatchSrvhh10ClaimsUtils", *cli_args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if res.returncode != 0:
                print(f"[{jar.name}] FAILED:\n{res.stdout}{res.stderr}", file=sys.stderr)
                return 2

            results: dict[str, bool] = {}
            for line in res.stdout.splitlines():
                line = line.strip()
                if "=" in line:
                    k, v = line.split("=", 1)
                    results[k] = v == "1"
            if len(results) != len(class_specs):
                print(f"[{jar.name}] Unexpected transformer output:\n{res.stdout}", file=sys.stderr)
                return 2

            changed_modes = [mode for mode, _ in class_specs if results.get(mode)]
            if args.check:
                if changed_modes:
                    pending_total += len(changed_modes)
                    print(f"[{jar.name}] PENDING ({len(changed_modes)}/{len(class_specs)}: {', '.join(changed_modes)})")
                else:
                    print(f"[{jar.name}] OK ({len(class_specs)}/{len(class_specs)})")
            else:
                if changed_modes:
                    replacements: dict[str, bytes] = {}
                    details: list[str] = []
                    for mode in changed_modes:
                        cls_entry, out_cls, orig_len = io_map[mode]
                        patched = out_cls.read_bytes()
                        replacements[cls_entry] = patched
                        details.append(f"{mode}:{orig_len}->{len(patched)}")
                    rewrite_jar_drop_sigs(jar, replacements)
                    print(f"[{jar.name}] PATCHED ({len(changed_modes)}/{len(class_specs)}: {', '.join(details)})")
                else:
                    print(f"[{jar.name}] ALREADY_PATCHED ({len(class_specs)}/{len(class_specs)})")

    if args.check:
        return 1 if pending_total > 0 else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
