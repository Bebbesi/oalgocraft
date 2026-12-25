#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for KotlinAddons-Suite-26.4.jar hot-path allocations.

Targets `KotlinAddons-Suite-26.4.jar` (canonical: `C:\\oalgocraft\\_build\\merged-suites-v5\\`):
  1. `dev/hybridlabs/hapi/entity/ai/goal/aquatic/FishFollowGroupLeaderGoal.canUse()`:
     Eliminates BOTH `.stream().filter(...)` pipelines AND 4 boxed-`Boolean` Kotlin lambda wrappers
     (`canUse$lambda$1..4`) plus the `Stream` passed into `BaseSchoolingFishEntity.pullInOtherFish(Stream)`
     by calling a zero-stream indexed-loop helper `oalgo$findAndPullLeader(fish, list)`.
     Preserves exact schooling leader selection, variant equality (`Intrinsics.areEqual`),
     `getMaxGroupSize()`, and `joinGroupOf(...)` behavior.
  2. `com/possible_triangle/sliceanddice/block/sprinkler/actions/DamageAction$Type.tick(...)`:
     Hoists `new DamageSource(config.getType())` outside the per-entity loop (lazily allocated
     only when `!list.isEmpty()`) and replaces the `Iterator` loop with a zero-alloc indexed loop.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\KotlinAddons-Suite-26.4.jar")

TARGET_CLASSES = (
    "dev/hybridlabs/hapi/entity/ai/goal/aquatic/FishFollowGroupLeaderGoal.class",
    "com/possible_triangle/sliceanddice/block/sprinkler/actions/DamageAction$Type.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchKotlinAddonsAllocPerf {
    static final String GOAL_CLS = "dev/hybridlabs/hapi/entity/ai/goal/aquatic/FishFollowGroupLeaderGoal";
    static final String FISH_CLS = "dev/hybridlabs/hapi/entity/base/aquatic/BaseSchoolingFishEntity";
    static final String DMG_TYPE_CLS = "com/possible_triangle/sliceanddice/block/sprinkler/actions/DamageAction$Type";
    static final String DMG_CFG_CLS = "com/possible_triangle/sliceanddice/block/sprinkler/actions/DamageAction";
    static final String CTX_CLS = "com/possible_triangle/sliceanddice/api/sprinkler/SprinkleContext";

    static final String M_PULL = "oalgo$findAndPullLeader";
    static final String M_APPLY_DMG = "oalgo$applyDamage";

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // 1. FishFollowGroupLeaderGoal.canUse
    static byte[] patchFishGoal(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_PULL)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "canUse", "()Z");
        // Replace everything starting from the first `ALOAD 2; INVOKEINTERFACE List.stream` through `pullInOtherFish`
        AbstractInsnNode streamLoad = null;
        AbstractInsnNode pullCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (streamLoad == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2) {
                AbstractInsnNode nx = n.getNext();
                while (nx instanceof LineNumberNode || nx instanceof LabelNode) nx = nx.getNext();
                if (nx instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                    streamLoad = n;
                }
            }
            if (streamLoad != null && n instanceof MethodInsnNode mi && mi.owner.equals(FISH_CLS) && mi.name.equals("pullInOtherFish")) {
                pullCall = n;
                break;
            }
        }
        if (streamLoad == null || pullCall == null) {
            throw new IllegalStateException("Could not locate double stream().filter() block in FishFollowGroupLeaderGoal.canUse()");
        }
        // Delete from streamLoad through pullCall inclusive, inserting:
        //   oalgo$findAndPullLeader(this.fish, list);
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, GOAL_CLS, "fish", "L" + FISH_CLS + ";"));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GOAL_CLS, M_PULL,
            "(L" + FISH_CLS + ";Ljava/util/List;)V", false));
        mn.instructions.insertBefore(streamLoad, rep);
        AbstractInsnNode cur = streamLoad;
        while (cur != null) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == pullCall) break;
            cur = nx;
        }
        mn.localVariables = null;

        // private static void oalgo$findAndPullLeader(BaseSchoolingFishEntity self, List list)
        // Mirrors original semantics:
        //   leader = first f in list with f.canHaveMoreFishInGroup(), else self
        //   leaderVariant = leader.getVariant()
        //   for each f in list:
        //     if (f != null && !f.hasLeader() && f != leader && Intrinsics.areEqual(f.getVariant(), leaderVariant))
        //       if (leader.canHaveMoreFishInGroup()) f.joinGroupOf(leader) else break;
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_PULL, "(L" + FISH_CLS + ";Ljava/util/List;)V", null, null);
        InsnList hl = helper.instructions;
        LabelNode lFind = new LabelNode(), lFound = new LabelNode(), lFindNext = new LabelNode(), lFindDone = new LabelNode();
        LabelNode lPull = new LabelNode(), lPullNext = new LabelNode(), lDone = new LabelNode();

        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 2)); // n = list.size()
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 3)); // leader = self
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 4)); // i = 0

        Object[] fFind = new Object[]{FISH_CLS, "java/util/List", Opcodes.INTEGER, FISH_CLS, Opcodes.INTEGER};
        hl.add(lFind);
        hl.add(fNew(fFind, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFindDone));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, FISH_CLS));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 5)); // f
        hl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lFindNext));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FISH_CLS, "canHaveMoreFishInGroup", "()Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lFindNext));
        hl.add(lFound);
        hl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 3)); // leader = f
        hl.add(new JumpInsnNode(Opcodes.GOTO, lFindDone));
        hl.add(lFindNext);
        hl.add(fNew(new Object[]{FISH_CLS, "java/util/List", Opcodes.INTEGER, FISH_CLS, Opcodes.INTEGER, FISH_CLS}, new Object[]{}));
        hl.add(new IincInsnNode(4, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lFind));

        hl.add(lFindDone);
        hl.add(fNew(fFind, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FISH_CLS, "getVariant", "()Ljava/lang/Object;", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 4)); // leaderVariant
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 5)); // i = 0

        Object[] fPull = new Object[]{FISH_CLS, "java/util/List", Opcodes.INTEGER, FISH_CLS, "java/lang/Object", Opcodes.INTEGER};
        hl.add(lPull);
        hl.add(fNew(fPull, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FISH_CLS, "canHaveMoreFishInGroup", "()Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, FISH_CLS));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 6)); // f
        hl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lPullNext));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lPullNext));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FISH_CLS, "hasLeader", "()Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFNE, lPullNext));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FISH_CLS, "getVariant", "()Ljava/lang/Object;", false));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "kotlin/jvm/internal/Intrinsics", "areEqual", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lPullNext));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FISH_CLS, "joinGroupOf", "(L" + FISH_CLS + ";)L" + FISH_CLS + ";", false));
        hl.add(new InsnNode(Opcodes.POP));
        hl.add(lPullNext);
        hl.add(fNew(new Object[]{FISH_CLS, "java/util/List", Opcodes.INTEGER, FISH_CLS, "java/lang/Object", Opcodes.INTEGER, FISH_CLS}, new Object[]{}));
        hl.add(new IincInsnNode(5, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lPull));

        hl.add(lDone);
        hl.add(fNew(fPull, new Object[]{}));
        hl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        return emitVerified(cn);
    }

    // 2. DamageAction$Type.tick — hoist DamageSource outside loop + indexed loop
    static byte[] patchDamageAction(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_APPLY_DMG)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "tick", "(L" + CTX_CLS + ";L" + DMG_CFG_CLS + ";)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("context"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "kotlin/jvm/internal/Intrinsics", "checkNotNullParameter", "(Ljava/lang/Object;Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("config"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "kotlin/jvm/internal/Intrinsics", "checkNotNullParameter", "(Ljava/lang/Object;Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/LivingEntity;")));
        il.add(new InvokeDynamicInsnNode(
            "invoke",
            "()Lkotlin/jvm/functions/Function1;",
            new Handle(Opcodes.H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                false),
            Type.getType("(Ljava/lang/Object;)Ljava/lang/Object;"),
            new Handle(Opcodes.H_INVOKESTATIC,
                DMG_TYPE_CLS,
                "tick$lambda$0",
                "(Lnet/minecraft/world/entity/LivingEntity;)Z",
                false),
            Type.getType("(Lnet/minecraft/world/entity/LivingEntity;)Ljava/lang/Boolean;")));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CTX_CLS, "getEntities",
            "(Ljava/lang/Class;Lkotlin/jvm/functions/Function1;)Ljava/util/List;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DMG_TYPE_CLS, M_APPLY_DMG,
            "(Ljava/util/List;L" + DMG_CFG_CLS + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        // private static void oalgo$applyDamage(List list, DamageAction config)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_APPLY_DMG, "(Ljava/util/List;L" + DMG_CFG_CLS + ";)V", null, null);
        InsnList hl = helper.instructions;
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 2)); // n
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new JumpInsnNode(Opcodes.IFLE, lDone));
        hl.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/damagesource/DamageSource"));
        hl.add(new InsnNode(Opcodes.DUP));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DMG_CFG_CLS, "getType", "()Lnet/minecraft/core/Holder;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/damagesource/DamageSource", "<init>", "(Lnet/minecraft/core/Holder;)V", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 3)); // source
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DMG_CFG_CLS, "getAmount", "()F", false));
        hl.add(new VarInsnNode(Opcodes.FSTORE, 4)); // amount
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 5)); // i
        Object[] fLoop = new Object[]{"java/util/List", DMG_CFG_CLS, Opcodes.INTEGER, "net/minecraft/world/damagesource/DamageSource", Opcodes.FLOAT, Opcodes.INTEGER};
        hl.add(lLoop);
        hl.add(fNew(fLoop, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new VarInsnNode(Opcodes.FLOAD, 4));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "hurt",
            "(Lnet/minecraft/world/damagesource/DamageSource;F)V", false));
        hl.add(new IincInsnNode(5, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        hl.add(lDone);
        hl.add(fNew(new Object[]{"java/util/List", DMG_CFG_CLS, Opcodes.INTEGER}, new Object[]{}));
        hl.add(new InsnNode(Opcodes.RETURN));
        // Fix lDone frame reached from inside loop (6 locals) vs from IFLE (3 locals)!
        // Split lDone into lEmpty (3 locals) and lLoopEnd (6 locals):
        hl.clear();
        LabelNode lLoop2 = new LabelNode(), lEmpty = new LabelNode(), lLoopEnd = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 2));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new JumpInsnNode(Opcodes.IFLE, lEmpty));
        hl.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/damagesource/DamageSource"));
        hl.add(new InsnNode(Opcodes.DUP));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DMG_CFG_CLS, "getType", "()Lnet/minecraft/core/Holder;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/damagesource/DamageSource", "<init>", "(Lnet/minecraft/core/Holder;)V", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DMG_CFG_CLS, "getAmount", "()F", false));
        hl.add(new VarInsnNode(Opcodes.FSTORE, 4));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 5));
        hl.add(lLoop2);
        hl.add(fNew(fLoop, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoopEnd));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new VarInsnNode(Opcodes.FLOAD, 4));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "hurt",
            "(Lnet/minecraft/world/damagesource/DamageSource;F)V", false));
        hl.add(new IincInsnNode(5, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lLoop2));
        hl.add(lLoopEnd);
        hl.add(fNew(fLoop, new Object[]{}));
        hl.add(new InsnNode(Opcodes.RETURN));
        hl.add(lEmpty);
        hl.add(fNew(new Object[]{"java/util/List", DMG_CFG_CLS, Opcodes.INTEGER}, new Object[]{}));
        hl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path workDir = Path.of(args[1]);
        int pending = 0, already = 0;
        for (int i = 0; i < 2; i++) {
            byte[] data = Files.readAllBytes(workDir.resolve("in_" + i + ".class"));
            byte[] out = i == 0 ? patchFishGoal(data, checkOnly) : patchDamageAction(data, checkOnly);
            if (out == null) {
                already++;
            } else {
                pending++;
                if (!checkOnly) Files.write(workDir.resolve("out_" + i + ".class"), out);
            }
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="ka_alloc_") as td:
        work = Path(td)
        src = work / "PatchKotlinAddonsAllocPerf.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            for i, name in enumerate(TARGET_CLASSES):
                if name not in zf.namelist():
                    raise RuntimeError(f"PRECONDITION_MISMATCH: missing {name} in {jar_path}")
                (work / f"in_{i}.class").write_bytes(zf.read(name))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchKotlinAddonsAllocPerf", mode, str(work)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchKotlinAddonsAllocPerf failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        parts = dict(tok.split("=") for tok in line.split()[1:])
        pending = int(parts["pending"])
        replacements: dict[str, bytes] = {}
        if not check_only:
            for i, name in enumerate(TARGET_CLASSES):
                op = work / f"out_{i}.class"
                if op.exists():
                    replacements[name] = op.read_bytes()
        return pending, replacements


def check_jar(jar_path: Path) -> int:
    pending, _ = run_asm(jar_path, check_only=True)
    if pending == 0:
        print(f"PATCHED {jar_path.name} (pending=0, already={len(TARGET_CLASSES)})")
        return 0
    print(f"UNPATCHED {jar_path.name} (pending={pending}, already={len(TARGET_CLASSES) - pending})")
    return 1


def apply_jar(jar_path: Path) -> int:
    pending, replacements = run_asm(jar_path, check_only=False)
    if not replacements:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    print(f"APPLIED {jar_path.name} (patched={len(replacements)}, sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="ka_st_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1 = apply_jar(a)
        chk = check_jar(a)
        h1 = sha256_file(a)
        rc2 = apply_jar(a)
        h2 = sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
        det = (h1 == hb)

        neg = False
        c = tdir / "neg.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(c, "w") as zout:
            for info in zin.infolist():
                if info.filename == TARGET_CLASSES[0]:
                    continue
                zout.writestr(info, zin.read(info.filename))
        try:
            check_jar(c)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)

        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} sha256={h1}")
        return 0 if (idem and det and neg and tz is None) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    sys.exit(main())
