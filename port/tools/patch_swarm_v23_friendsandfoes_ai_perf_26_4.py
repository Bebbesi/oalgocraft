#!/usr/bin/env python3
"""Idempotent OW2 ASM 9.x patcher for FriendsAndFoes AI tick-scan performance (MC 26.4).

Targets: `friendsandfoes-neoforge-5.0.7+mc26.4.jar`
Fixes:
1. `TuffGolemEntity` + `TemptGoalMixin`:
   - `TemptGoalMixin` runs `ServerLevel.getNearestEntity(TuffGolemEntity.class, ..., inflate(16, 3, 16))`
     on every passive mob with `TemptGoal` whenever no player holds tempt food, even when zero
     Tuff Golems are loaded anywhere on the server.
   - Adds `public static volatile long oalgo$lastServerTick` (init `-1000L`) on `TuffGolemEntity`,
     updated in `customServerAiStep(ServerLevel)`.
   - `TemptGoalMixin.friendsandfoes$canStartWithReturn()` fast-returns `false` when not on a
     `ServerLevel` or no Tuff Golem ticked within the last 40 game ticks.
   - `TemptGoalMixin.friendsandfoes$canStart(boolean)` additionally staggers idle polls by
     `((mob.tickCount + mob.getId()) & 7) != 0` (8x reduction even when Tuff Golems exist).
2. `MoobloomEntity` + `BeePollinateMoobloomGoal`:
   - `BeeEntityMixin` attaches `BeePollinateMoobloomGoal` to every vanilla and modded `Bee`.
     `findMoobloom()` scans a 65x65x65 AABB (`inflate(32.0)`, ~25 chunks) at 50% of idle polls.
   - Adds `public static volatile long oalgo$lastServerTick` (init `-1000L`) on `MoobloomEntity`,
     updated in `aiStep()` when server-side.
   - `BeePollinateMoobloomGoal.findMoobloom()` fast-returns `null` when no Moobloom ticked within
     the last 40 game ticks.
   - `BeePollinateMoobloomGoal.canUse()` tightens the idle roll from `0.5f` to `0.9f` (5x fewer
     scans even when Mooblooms exist).
3. `GlareLocateDarkSpotTask.findDarkSpots`:
   - Guards block queries with `ServerLevel.hasChunk(pos.getX() >> 4, pos.getZ() >> 4)` right
     after `closerThan(16.0)` to avoid synchronous border chunk loads.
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

from jar_tools import rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\friendsandfoes-neoforge-5.0.7+mc26.4.jar")
DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_build\gpucraft-test-server\libraries\org\ow2\asm")

TARGET_CLASSES = (
    "com/faboslav/friendsandfoes/common/entity/TuffGolemEntity.class",
    "com/faboslav/friendsandfoes/common/mixin/TemptGoalMixin.class",
    "com/faboslav/friendsandfoes/common/entity/MoobloomEntity.class",
    "com/faboslav/friendsandfoes/common/entity/ai/goal/bee/BeePollinateMoobloomGoal.class",
    "com/faboslav/friendsandfoes/common/entity/ai/brain/task/glare/GlareLocateDarkSpotTask.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchFriendsAndFoesAiPerf {
    static final String TUFF = "com/faboslav/friendsandfoes/common/entity/TuffGolemEntity";
    static final String TEMPT = "com/faboslav/friendsandfoes/common/mixin/TemptGoalMixin";
    static final String MOOBLOOM = "com/faboslav/friendsandfoes/common/entity/MoobloomEntity";
    static final String BEE_GOAL = "com/faboslav/friendsandfoes/common/entity/ai/goal/bee/BeePollinateMoobloomGoal";
    static final String GLARE_TASK = "com/faboslav/friendsandfoes/common/entity/ai/brain/task/glare/GlareLocateDarkSpotTask";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String MOB = "net/minecraft/world/entity/Mob";
    static final String BEE = "net/minecraft/world/entity/animal/bee/Bee";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String TICK_FIELD = "oalgo$lastServerTick";

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static void ensureTickField(ClassNode cn) {
        if (!hasField(cn, TICK_FIELD, "J")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                TICK_FIELD, "J", null, -1000L));
        }
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new LdcInsnNode(-1000L));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, TICK_FIELD, "J"));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
            return;
        }
        boolean setsField = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTSTATIC
                && cn.name.equals(f.owner) && TICK_FIELD.equals(f.name)) {
                setsField = true;
                break;
            }
        }
        if (!setsField) {
            InsnList pre = new InsnList();
            pre.add(new LdcInsnNode(-1000L));
            pre.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, TICK_FIELD, "J"));
            clinit.instructions.insert(pre);
        }
    }

    static boolean containsFieldGet(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && owner.equals(f.owner) && name.equals(f.name)) return true;
        }
        return false;
    }

    static boolean patchTuff(ClassNode cn) {
        boolean hasField = hasField(cn, TICK_FIELD, "J");
        MethodNode mn = findMethod(cn, "customServerAiStep", "(L" + SERVER_LEVEL + ";)V");
        if (mn == null) throw new IllegalStateException("Missing TuffGolemEntity.customServerAiStep");
        if (hasField && containsFieldGet(mn, TUFF, TICK_FIELD)) return false;
        ensureTickField(cn);
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getGameTime", "()J", false));
        pre.add(new FieldInsnNode(Opcodes.PUTSTATIC, TUFF, TICK_FIELD, "J"));
        mn.instructions.insert(pre);
        return true;
    }

    static boolean patchTempt(ClassNode cn) {
        MethodNode canRet = findMethod(cn, "friendsandfoes$canStartWithReturn", "()Z");
        MethodNode canStart = findMethod(cn, "friendsandfoes$canStart", "(Z)Z");
        if (canRet == null || canStart == null) throw new IllegalStateException("Missing TemptGoalMixin methods");
        if (containsFieldGet(canRet, TUFF, TICK_FIELD)) return false;

        // Guard friendsandfoes$canStartWithReturn():
        //   if (!(this.mob.level() instanceof ServerLevel)) return false;
        //   long now = this.mob.level().getGameTime();
        //   long last = TuffGolemEntity.oalgo$lastServerTick;
        //   if (now < last || now - last > 40L) return false;
        InsnList retPre = new InsnList();
        LabelNode lProceed = new LabelNode();
        LabelNode lFail = new LabelNode();
        retPre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        retPre.add(new FieldInsnNode(Opcodes.GETFIELD, TEMPT, "mob", "L" + MOB + ";"));
        retPre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "level", "()L" + LEVEL + ";", false));
        retPre.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
        retPre.add(new JumpInsnNode(Opcodes.IFEQ, lFail));
        retPre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        retPre.add(new FieldInsnNode(Opcodes.GETFIELD, TEMPT, "mob", "L" + MOB + ";"));
        retPre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "level", "()L" + LEVEL + ";", false));
        retPre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        retPre.add(new FieldInsnNode(Opcodes.GETSTATIC, TUFF, TICK_FIELD, "J"));
        // stack: now(J), last(J)
        retPre.add(new InsnNode(Opcodes.DUP2_X2));
        // stack: last(J), now(J), last(J)
        retPre.add(new InsnNode(Opcodes.LSUB));
        // stack: last(J), diff(J) -- wait: DUP2_X2 on (J, J) produces (last, now, last)
        // Simpler: use dedicated locals (maxLocals may be 1; find safe slots after args)
        retPre.clear();

        int nowSlot = mnSafeSlot(canRet);
        int lastSlot = nowSlot + 2;
        LabelNode lFail2 = new LabelNode();
        LabelNode lOk2 = new LabelNode();
        retPre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        retPre.add(new FieldInsnNode(Opcodes.GETFIELD, TEMPT, "mob", "L" + MOB + ";"));
        retPre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "level", "()L" + LEVEL + ";", false));
        retPre.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
        retPre.add(new JumpInsnNode(Opcodes.IFEQ, lFail2));
        retPre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        retPre.add(new FieldInsnNode(Opcodes.GETFIELD, TEMPT, "mob", "L" + MOB + ";"));
        retPre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "level", "()L" + LEVEL + ";", false));
        retPre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        retPre.add(new VarInsnNode(Opcodes.LSTORE, nowSlot));
        retPre.add(new FieldInsnNode(Opcodes.GETSTATIC, TUFF, TICK_FIELD, "J"));
        retPre.add(new VarInsnNode(Opcodes.LSTORE, lastSlot));
        retPre.add(new VarInsnNode(Opcodes.LLOAD, nowSlot));
        retPre.add(new VarInsnNode(Opcodes.LLOAD, lastSlot));
        retPre.add(new InsnNode(Opcodes.LCMP));
        retPre.add(new JumpInsnNode(Opcodes.IFLT, lFail2));
        retPre.add(new VarInsnNode(Opcodes.LLOAD, nowSlot));
        retPre.add(new VarInsnNode(Opcodes.LLOAD, lastSlot));
        retPre.add(new InsnNode(Opcodes.LSUB));
        retPre.add(new LdcInsnNode(40L));
        retPre.add(new InsnNode(Opcodes.LCMP));
        retPre.add(new JumpInsnNode(Opcodes.IFLE, lOk2));
        retPre.add(lFail2);
        retPre.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{TEMPT}, 0, new Object[]{}));
        retPre.add(new InsnNode(Opcodes.ICONST_0));
        retPre.add(new InsnNode(Opcodes.IRETURN));
        retPre.add(lOk2);
        retPre.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{TEMPT}, 0, new Object[]{}));
        canRet.instructions.insert(retPre);

        // Throttle friendsandfoes$canStart(Z)Z when original == false:
        //   if (original) return true;
        //   if (((this.mob.tickCount + this.mob.getId()) & 7) != 0) return false;
        //   return this.friendsandfoes$canStartWithReturn();
        canStart.instructions.clear();
        canStart.tryCatchBlocks.clear();
        canStart.localVariables = null;
        LabelNode lCheck = new LabelNode();
        LabelNode lSkip = new LabelNode();
        canStart.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        canStart.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCheck));
        canStart.instructions.add(new InsnNode(Opcodes.ICONST_1));
        canStart.instructions.add(new InsnNode(Opcodes.IRETURN));
        canStart.instructions.add(lCheck);
        canStart.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{TEMPT, Opcodes.INTEGER}, 0, new Object[]{}));
        canStart.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        canStart.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, TEMPT, "mob", "L" + MOB + ";"));
        canStart.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, MOB, "tickCount", "I"));
        canStart.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        canStart.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, TEMPT, "mob", "L" + MOB + ";"));
        canStart.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "getId", "()I", false));
        canStart.instructions.add(new InsnNode(Opcodes.IADD));
        canStart.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 7));
        canStart.instructions.add(new InsnNode(Opcodes.IAND));
        canStart.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
        canStart.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        canStart.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TEMPT, "friendsandfoes$canStartWithReturn", "()Z", false));
        canStart.instructions.add(new InsnNode(Opcodes.IRETURN));
        canStart.instructions.add(lSkip);
        canStart.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{TEMPT, Opcodes.INTEGER}, 0, new Object[]{}));
        canStart.instructions.add(new InsnNode(Opcodes.ICONST_0));
        canStart.instructions.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    static int mnSafeSlot(MethodNode mn) {
        int max = (mn.access & Opcodes.ACC_STATIC) != 0 ? 0 : 1;
        for (Type t : Type.getArgumentTypes(mn.desc)) max += t.getSize();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v) {
                int end = v.var + (v.getOpcode() == Opcodes.LLOAD || v.getOpcode() == Opcodes.LSTORE
                    || v.getOpcode() == Opcodes.DLOAD || v.getOpcode() == Opcodes.DSTORE ? 2 : 1);
                if (end > max) max = end;
            }
        }
        return max;
    }

    static boolean patchMoobloom(ClassNode cn) {
        boolean hasField = hasField(cn, TICK_FIELD, "J");
        MethodNode mn = findMethod(cn, "aiStep", "()V");
        if (mn == null) throw new IllegalStateException("Missing MoobloomEntity.aiStep");
        if (hasField && containsFieldGet(mn, MOOBLOOM, TICK_FIELD)) return false;
        ensureTickField(cn);
        InsnList pre = new InsnList();
        LabelNode lCont = new LabelNode();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOOBLOOM, "level", "()L" + LEVEL + ";", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOOBLOOM, "level", "()L" + LEVEL + ";", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        pre.add(new FieldInsnNode(Opcodes.PUTSTATIC, MOOBLOOM, TICK_FIELD, "J"));
        pre.add(lCont);
        pre.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{MOOBLOOM}, 0, new Object[]{}));
        mn.instructions.insert(pre);
        return true;
    }

    static boolean patchBeeGoal(ClassNode cn) {
        MethodNode canUse = findMethod(cn, "canUse", "()Z");
        MethodNode findM = findMethod(cn, "findMoobloom", "()L" + MOOBLOOM + ";");
        if (canUse == null || findM == null) throw new IllegalStateException("Missing BeePollinateMoobloomGoal methods");
        if (containsFieldGet(findM, MOOBLOOM, TICK_FIELD)) return false;

        boolean replacedRoll = false;
        for (AbstractInsnNode n = canUse.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && l.cst instanceof Float f && Math.abs(f - 0.5f) < 1e-6f) {
                l.cst = 0.9f;
                replacedRoll = true;
                break;
            }
        }
        if (!replacedRoll) throw new IllegalStateException("Could not find 0.5f roll in BeePollinateMoobloomGoal.canUse");

        int nowSlot = mnSafeSlot(findM);
        int lastSlot = nowSlot + 2;
        InsnList pre = new InsnList();
        LabelNode lNull = new LabelNode();
        LabelNode lOk = new LabelNode();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, BEE_GOAL, "bee", "L" + BEE + ";"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BEE, "level", "()L" + LEVEL + ";", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        pre.add(new VarInsnNode(Opcodes.LSTORE, nowSlot));
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, MOOBLOOM, TICK_FIELD, "J"));
        pre.add(new VarInsnNode(Opcodes.LSTORE, lastSlot));
        pre.add(new VarInsnNode(Opcodes.LLOAD, nowSlot));
        pre.add(new VarInsnNode(Opcodes.LLOAD, lastSlot));
        pre.add(new InsnNode(Opcodes.LCMP));
        pre.add(new JumpInsnNode(Opcodes.IFLT, lNull));
        pre.add(new VarInsnNode(Opcodes.LLOAD, nowSlot));
        pre.add(new VarInsnNode(Opcodes.LLOAD, lastSlot));
        pre.add(new InsnNode(Opcodes.LSUB));
        pre.add(new LdcInsnNode(40L));
        pre.add(new InsnNode(Opcodes.LCMP));
        pre.add(new JumpInsnNode(Opcodes.IFLE, lOk));
        pre.add(lNull);
        pre.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{BEE_GOAL}, 0, new Object[]{}));
        pre.add(new InsnNode(Opcodes.ACONST_NULL));
        pre.add(new InsnNode(Opcodes.ARETURN));
        pre.add(lOk);
        pre.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{BEE_GOAL}, 0, new Object[]{}));
        findM.instructions.insert(pre);
        return true;
    }

    static boolean patchGlare(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findDarkSpots", "(Lcom/faboslav/friendsandfoes/common/entity/GlareEntity;)Ljava/util/ArrayList;");
        if (mn == null) throw new IllegalStateException("Missing GlareLocateDarkSpotTask.findDarkSpots");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "hasChunk".equals(m.name)) return false;
        }
        // Insert right after: if (!origin.closerThan(pos, 16.0)) continue;
        AbstractInsnNode target = null;
        JumpInsnNode skipJump = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && BLOCK_POS.equals(m.owner) && "closerThan".equals(m.name)) {
                AbstractInsnNode nxt = m.getNext();
                while (nxt != null && (nxt instanceof LineNumberNode || nxt instanceof LabelNode)) nxt = nxt.getNext();
                if (nxt instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                    target = j;
                    skipJump = j;
                    break;
                }
            }
        }
        if (target == null || skipJump == null) {
            throw new IllegalStateException("Could not find closerThan guard in GlareLocateDarkSpotTask.findDarkSpots");
        }
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2)); // ServerLevel
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6)); // BlockPos pos
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        ins.add(new InsnNode(Opcodes.ICONST_4));
        ins.add(new InsnNode(Opcodes.ISHR));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        ins.add(new InsnNode(Opcodes.ICONST_4));
        ins.add(new InsnNode(Opcodes.ISHR));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "hasChunk", "(II)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, skipJump.label));
        mn.instructions.insert(target, ins);
        return true;
    }

    static void verify(byte[] bytes) throws Exception {
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassNode(), false);
        cr.accept(cca, 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if (mn.instructions.size() > 0) {
                analyzer.analyze(cn.name, mn);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String clsKey = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean changed = switch (clsKey) {
            case "tuff" -> patchTuff(cn);
            case "tempt" -> patchTempt(cn);
            case "moobloom" -> patchMoobloom(cn);
            case "beegoal" -> patchBeeGoal(cn);
            case "glare" -> patchGlare(cn);
            default -> throw new IllegalArgumentException("Unknown key: " + clsKey);
        };

        if ("check".equals(mode)) {
            verify(raw);
            System.out.println(changed ? "UNPATCHED" : "PATCHED");
            return;
        }
        if (!changed) {
            verify(raw);
            Files.write(outPath, raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        Files.write(outPath, out);
        System.out.println("PATCHED");
    }
}
"""

CLASS_KEYS = {
    "tuff": TARGET_CLASSES[0],
    "tempt": TARGET_CLASSES[1],
    "moobloom": TARGET_CLASSES[2],
    "beegoal": TARGET_CLASSES[3],
    "glare": TARGET_CLASSES[4],
}


def find_asm_cp(asm_dir: Path) -> str:
    jars = []
    for name in ("asm", "asm-tree", "asm-analysis", "asm-util"):
        matches = sorted(asm_dir.glob(f"{name}/*/*.jar"))
        if not matches:
            raise FileNotFoundError(f"Missing OW2 ASM jar {name} under {asm_dir}")
        jars.append(str(matches[-1]))
    return os.pathsep.join(jars)


def compile_helper(tmp: Path, cp: str) -> Path:
    src = tmp / "PatchFriendsAndFoesAiPerf.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", cp, str(src)], check=True)
    return tmp


def run_helper(cls_dir: Path, cp: str, mode: str, key: str, in_path: Path, out_path: Path | None = None) -> str:
    cmd = ["java", "-Xverify:all", "-cp", f"{cp}{os.pathsep}{cls_dir}", "PatchFriendsAndFoesAiPerf", mode, key, str(in_path)]
    if out_path is not None:
        cmd.append(str(out_path))
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return res.stdout.strip()


def process_jar(jar_path: Path, apply: bool, asm_dir: Path) -> str:
    cp = find_asm_cp(asm_dir)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cls_dir = compile_helper(tmp, cp)
        replacements: dict[str, bytes] = {}
        statuses: dict[str, str] = {}
        with zipfile.ZipFile(jar_path, "r") as zf:
            for key, entry in CLASS_KEYS.items():
                in_file = tmp / f"{key}.in.class"
                out_file = tmp / f"{key}.out.class"
                in_file.write_bytes(zf.read(entry))
                if not apply:
                    statuses[key] = run_helper(cls_dir, cp, "check", key, in_file)
                else:
                    st = run_helper(cls_dir, cp, "apply", key, in_file, out_file)
                    statuses[key] = st
                    if st == "PATCHED":
                        replacements[entry] = out_file.read_bytes()
        if not apply:
            all_patched = all(s == "PATCHED" for s in statuses.values())
            print(f"CHECK {jar_path.name}: {'PATCHED' if all_patched else 'UNPATCHED'} {statuses}")
            return "PATCHED" if all_patched else "UNPATCHED"
        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            print(f"APPLIED {jar_path.name}: {len(replacements)} classes updated {statuses}")
            return "PATCHED"
        verify_zip_integrity(jar_path)
        print(f"ALREADY_PATCHED {jar_path.name}: {statuses}")
        return "ALREADY_PATCHED"


def self_test(jar_path: Path, asm_dir: Path) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        j1 = tmp / "run1.jar"
        j2 = tmp / "run2.jar"
        jneg = tmp / "neg.jar"
        shutil.copy2(jar_path, j1)
        r1 = process_jar(j1, True, asm_dir)
        chk1 = process_jar(j1, False, asm_dir)
        h1 = sha256_file(j1)
        shutil.copy2(j1, j2)
        r2 = process_jar(j2, True, asm_dir)
        h2 = sha256_file(j2)
        idem = (r2 == "ALREADY_PATCHED" and h1 == h2 and chk1 == "PATCHED")

        # Determinism check from clean copy
        j1b = tmp / "run1b.jar"
        shutil.copy2(jar_path, j1b)
        process_jar(j1b, True, asm_dir)
        det = (sha256_file(j1b) == h1)

        # Negative test: corrupt a class entry and verify failure
        neg = False
        shutil.copy2(j1, jneg)
        rewrite_jar_atomic(jneg, {TARGET_CLASSES[0]: b"\xca\xfe\xba\xbe\x00\x00\x00\x45bad"})
        try:
            process_jar(jneg, False, asm_dir)
        except subprocess.CalledProcessError:
            neg = True

        # javap -p -c -v sanity
        javap_err = 0
        for entry in TARGET_CLASSES:
            cls_name = entry[:-6].replace("/", ".")
            p = subprocess.run(["javap", "-cp", str(j1), "-p", "-c", "-v", cls_name], capture_output=True, text=True)
            if p.returncode != 0 or "Error:" in p.stderr or "Error:" in p.stdout:
                javap_err += 1
        print(f"SELF_TEST r1={r1} IDEM={idem} DET={det} NEG={neg} javap_err={javap_err} sha256={h1}")
        return 0 if (idem and det and neg and javap_err == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar, args.asm_dir)
    st = process_jar(args.jar, args.apply, args.asm_dir)
    return 0 if (args.apply or st == "PATCHED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
