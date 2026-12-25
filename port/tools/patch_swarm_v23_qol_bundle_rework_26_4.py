#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x rework, SDL3 mouse & perf patcher for QoL-Bundle-26.4.jar.

Fixes (merged-suites-v5/QoL-Bundle-26.4.jar):
1. `OutputWidget` (`polymorph`): MC 26.4 SDL3 mouse button alignment in `isValidClickButton`
   (`button() == 0 || button() == 1` -> `button() == 1 || button() == 3`, since SDL3 uses 1=Left, 3=Right).
2. `BlockEntityTicker` (`polymorph`): fast-return `if (TICKABLE_BLOCKS.isEmpty()) return;` at entry
   of `tick()` (eliminates 20 ArrayList + EntrySet + Iterator allocations/sec while idle).
3. `BlockIronFurnaceTileBase` (`ironfurnaces`): moves `instanceof BlockMillionFurnaceTile` guard
   before the 10 `new ArrayList<>()` allocations in `tick()` (non-Million generator furnaces were
   allocating & discarding 10 ArrayLists every tick; preserves `OALGO$DIRECTIONS`).
4. `RenderBlockBE` (`buildinggadgets2`): replaces `new java.util.Random()` in `drawParticles()`
   with `ThreadLocalRandom.current()`.
5. `RenderFluidBlock` (`buildinggadgets2`): replaces 6x `ImmutableList.of(new Vec3 x4)` in
   `renderFluidBlock` with zero-alloc `oalgo$createQuad(double x12, ...)` + cached `OALGO$NORMALS`
   (eliminates 24 Vec3 + 6 ImmutableList allocations per fluid block per frame).
6. `GuardRenderer$GuardVariantLayer` (`guardvillagers`): caches resolved variant `Identifier`s
   per `(steve, variant)` with reload-safe `ResourceManager` identity invalidation (eliminates
   per-guard per-frame String concat, Identifier parse, and `ResourceManager.getResource` I/O).
7. `Guard` AI goals (`guardvillagers`): staggers idle `getEntitiesOfClass` scans with
   `((guard.tickCount + guard.getId()) & mask) != 0` across `DefendVillageGuardGoal`,
   `FollowShieldGuards`, `GuardEatFoodGoal`, `GuardLookAtAndStopMovingWhenBeingTheInteractionTarget`,
   and `GuardRunToEatGoal.tick` (preserving `walkTimer--` every tick).
8. `RandomPool` (`constructionstick`): replaces `pool.stream().reduce(...)` in `draw()` with
   zero-stream `oalgo$totalWeight(HashSet, HashMap)`.
9. `PlayerFunctions` (`collective_common_neoforge`): replaces `BlockPos.betweenClosedStream` in
   `getSpawnVec` with `BlockPos.betweenClosed`.
10. `MobFarmScreen` (`easymobfarm`): replaces consecutive `list.stream().anyMatch(cls::isInstance)`
    calls with zero-stream `oalgo$hasType(List, Class)`.
11. `FarmerTileentity` (`easyvillagers`): replaces `getProperties().stream().filter(...).findFirst()`
    in `ageCrop` with zero-stream `oalgo$findAgeProperty(Collection)`.

Usage:
  python -B port/tools/patch_swarm_v23_qol_bundle_rework_26_4.py --check [jar_or_dir]
  python -B port/tools/patch_swarm_v23_qol_bundle_rework_26_4.py --apply [jar_or_dir]
  python -B port/tools/patch_swarm_v23_qol_bundle_rework_26_4.py --self-test [jar_or_dir]
Exit code: 0 ok/patched, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\QoL-Bundle-26.4.jar")
JAR_NAME = "QoL-Bundle-26.4.jar"

TARGET_CLASSES = (
    "com/illusivesoulworks/polymorph/api/client/widgets/children/OutputWidget.class",
    "com/illusivesoulworks/polymorph/common/util/BlockEntityTicker.class",
    "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.class",
    "com/direwolf20/buildinggadgets2/common/blockentities/RenderBlockBE.class",
    "com/direwolf20/buildinggadgets2/client/renderer/RenderFluidBlock.class",
    "tallestegg/guardvillagers/client/renderer/GuardRenderer$GuardVariantLayer.class",
    "tallestegg/guardvillagers/common/entities/Guard$DefendVillageGuardGoal.class",
    "tallestegg/guardvillagers/common/entities/Guard$FollowShieldGuards.class",
    "tallestegg/guardvillagers/common/entities/Guard$GuardEatFoodGoal.class",
    "tallestegg/guardvillagers/common/entities/Guard$GuardLookAtAndStopMovingWhenBeingTheInteractionTarget.class",
    "tallestegg/guardvillagers/common/entities/Guard$GuardRunToEatGoal.class",
    "mrbysco/constructionstick/basics/pool/RandomPool.class",
    "com/serilum/collective_common_neoforge/functions/PlayerFunctions.class",
    "de/markusbordihn/easymobfarm/client/screen/MobFarmScreen.class",
    "de/maxhenkel/easyvillagers/blocks/tileentity/FarmerTileentity.class",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class PatchQoLBundleRework {
    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (name.equals(fn.name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) if (name.equals(mn.name)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        return null;
    }

    static void verifyClass(byte[] bytes, String label) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(new StringWriter() {
            @Override public void close() throws IOException {
                String s = toString();
                if (!s.isEmpty()) throw new IllegalStateException("CheckClassAdapter failed on " + label + ":\n" + s);
            }
        }));
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // 1. Polymorph OutputWidget.isValidClickButton: SDL3 0/1 -> 1/3
    static int patchOutputWidget(ClassNode cn) {
        MethodNode mn = findMethod(cn, "isValidClickButton", "(Lnet/minecraft/client/input/MouseButtonInfo;)Z");
        if (mn == null) throw new IllegalStateException("OutputWidget.isValidClickButton not found");
        boolean hasIfeq = false, hasIconst1 = false, hasIconst3 = false;
        AbstractInsnNode[] arr = mn.instructions.toArray();
        for (AbstractInsnNode in : arr) {
            if (in.getOpcode() == Opcodes.IFEQ) hasIfeq = true;
            if (in.getOpcode() == Opcodes.ICONST_1) hasIconst1 = true;
            if (in.getOpcode() == Opcodes.ICONST_3) hasIconst3 = true;
        }
        if (hasIconst3 && !hasIfeq) return 0;
        if (!hasIfeq || !hasIconst1) throw new IllegalStateException("OutputWidget.isValidClickButton unexpected bytecode");

        LabelNode lTrue = new LabelNode();
        LabelNode lFalse = new LabelNode();
        LabelNode lRet = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonInfo", "button", "()I", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lTrue));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lTrue);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/client/input/MouseButtonInfo"}, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/client/input/MouseButtonInfo"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(lRet);
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.clear();
        mn.instructions.add(il);
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        return 1;
    }

    // 2. Polymorph BlockEntityTicker.tick: early return when TICKABLE_BLOCKS.isEmpty()
    static int patchPolymorphTicker(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("BlockEntityTicker.tick not found");
        for (AbstractInsnNode in : mn.instructions.toArray()) {
            if (in instanceof MethodInsnNode mi && "java/util/Map".equals(mi.owner) && "isEmpty".equals(mi.name)) return 0;
        }
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "TICKABLE_BLOCKS", "Ljava/util/Map;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 0, new Object[]{}));
        mn.instructions.insert(guard);
        return 1;
    }

    // 3. BlockIronFurnaceTileBase.tick: guard `instanceof BlockMillionFurnaceTile` BEFORE 10x new ArrayList()
    static int patchIronFurnaceTick(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase;)V");
        if (mn == null) throw new IllegalStateException("BlockIronFurnaceTileBase.tick not found");
        AbstractInsnNode[] arr = mn.instructions.toArray();
        // Find first `new ArrayList` inside tick() (skip any earlier instanceof in unrelated checks)
        int firstNew = -1, instIdx = -1, ifeqIdx = -1;
        int newCount = 0;
        for (int i = 0; i < arr.length; i++) {
            if (arr[i] instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/ArrayList".equals(ti.desc)) {
                if (firstNew == -1) firstNew = i;
                if (instIdx == -1) newCount++;
            } else if (firstNew != -1 && arr[i] instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && "ironfurnaces/tileentity/furnaces/BlockMillionFurnaceTile".equals(ti.desc)) {
                instIdx = i;
                for (int j = i + 1; j < Math.min(arr.length, i + 4); j++) {
                    if (arr[j] instanceof JumpInsnNode jin && jin.getOpcode() == Opcodes.IFEQ) {
                        ifeqIdx = j;
                        break;
                    }
                }
                break;
            }
        }
        if (firstNew == -1 || instIdx == -1 || ifeqIdx == -1) {
            throw new IllegalStateException("BlockIronFurnaceTileBase.tick structure mismatch: " + firstNew + "/" + instIdx + "/" + ifeqIdx);
        }
        // Idempotency check: if an instanceof BlockMillionFurnaceTile already precedes firstNew
        for (int i = 0; i < firstNew; i++) {
            if (arr[i] instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && "ironfurnaces/tileentity/furnaces/BlockMillionFurnaceTile".equals(ti.desc)) {
                return 0;
            }
        }
        if (newCount != 10) {
            throw new IllegalStateException("BlockIronFurnaceTileBase.tick expected 10 ArrayLists, found " + newCount);
        }
        // Expect arr[instIdx - 1] to be ALOAD 3 and arr[ifeqIdx] to jump to the post-generator label
        if (!(arr[instIdx - 1] instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 3)) {
            throw new IllegalStateException("Expected ALOAD 3 before instanceof BlockMillionFurnaceTile");
        }
        LabelNode target = ((JumpInsnNode) arr[ifeqIdx]).label;
        // Insert early `if (!(tile instanceof BlockMillionFurnaceTile)) goto target;` right before ICONST_0; ISTORE 4; (or firstNew)
        InsnList early = new InsnList();
        early.add(new VarInsnNode(Opcodes.ALOAD, 3));
        early.add(new TypeInsnNode(Opcodes.INSTANCEOF, "ironfurnaces/tileentity/furnaces/BlockMillionFurnaceTile"));
        early.add(new JumpInsnNode(Opcodes.IFEQ, target));
        mn.instructions.insertBefore(arr[firstNew], early);
        return 1;
    }

    // 4. RenderBlockBE.drawParticles: new Random() -> ThreadLocalRandom.current()
    static int patchRenderBlockBE(ClassNode cn) {
        MethodNode mn = findMethod(cn, "drawParticles", "()V");
        if (mn == null) throw new IllegalStateException("RenderBlockBE.drawParticles not found");
        AbstractInsnNode[] arr = mn.instructions.toArray();
        int changed = 0;
        for (int i = 0; i <= arr.length - 3; i++) {
            if (arr[i] instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/Random".equals(ti.desc)
                && arr[i+1].getOpcode() == Opcodes.DUP
                && arr[i+2] instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && "java/util/Random".equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                mn.instructions.insertBefore(arr[i], new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom", "current", "()Ljava/util/concurrent/ThreadLocalRandom;", false));
                mn.instructions.remove(arr[i]);
                mn.instructions.remove(arr[i+1]);
                mn.instructions.remove(arr[i+2]);
                changed++;
                i += 2;
            }
        }
        if (changed == 0) {
            for (AbstractInsnNode in : mn.instructions.toArray()) {
                if (in instanceof MethodInsnNode mi && "java/util/concurrent/ThreadLocalRandom".equals(mi.owner)) return 0;
            }
            throw new IllegalStateException("RenderBlockBE.drawParticles expected new Random()");
        }
        return 1;
    }

    // 5. RenderFluidBlock: zero-alloc oalgo$createQuad eliminating 24 Vec3 + 6 ImmutableList per fluid block/frame
    static int patchRenderFluidBlock(ClassNode cn) {
        final String helperName = "oalgo$createQuad";
        if (hasMethod(cn, helperName)) return 0;
        MethodNode mn = findMethod(cn, "renderFluidBlock", null);
        if (mn == null) throw new IllegalStateException("RenderFluidBlock.renderFluidBlock not found");

        String helperDesc = "(DDDDDDDDDDDD[FLnet/minecraft/client/resources/model/sprite/Material$Baked;Lnet/minecraft/core/Direction;FFFF)Lnet/minecraft/client/resources/model/geometry/BakedQuad;";
        String oldCreateDesc = "(Ljava/util/List;[FLnet/minecraft/client/resources/model/sprite/Material$Baked;Lnet/minecraft/core/Direction;FFFF)Lnet/minecraft/client/resources/model/geometry/BakedQuad;";

        AbstractInsnNode[] arr = mn.instructions.toArray();
        int count = 0;
        for (int i = 0; i < arr.length; i++) {
            if (arr[i] instanceof MethodInsnNode imm && "com/google/common/collect/ImmutableList".equals(imm.owner) && "of".equals(imm.name)
                && "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)Lcom/google/common/collect/ImmutableList;".equals(imm.desc)) {
                // Walk backwards to find the 4 (NEW Vec3, DUP, ..., INVOKESPECIAL Vec3.<init>(DDD)V)
                List<AbstractInsnNode> toRemove = new ArrayList<>();
                int vecsFound = 0;
                int cursor = i - 1;
                while (vecsFound < 4 && cursor >= 0) {
                    AbstractInsnNode cur = arr[cursor];
                    if (cur instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && "net/minecraft/world/phys/Vec3".equals(mi.owner) && "<init>".equals(mi.name) && "(DDD)V".equals(mi.desc)) {
                        // Find matching NEW Vec3; DUP before this
                        int newPos = cursor - 1;
                        while (newPos >= 0) {
                            if (arr[newPos] instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "net/minecraft/world/phys/Vec3".equals(ti.desc)
                                && newPos + 1 < arr.length && arr[newPos + 1].getOpcode() == Opcodes.DUP) {
                                break;
                            }
                            newPos--;
                        }
                        if (newPos < 0) throw new IllegalStateException("Could not match NEW Vec3 for ImmutableList.of");
                        toRemove.add(arr[cursor]);
                        toRemove.add(arr[newPos]);
                        toRemove.add(arr[newPos + 1]);
                        vecsFound++;
                        cursor = newPos - 1;
                    } else {
                        cursor--;
                    }
                }
                if (vecsFound != 4) throw new IllegalStateException("Expected 4 Vec3s before ImmutableList.of, got " + vecsFound);
                // Find the matching createQuad call shortly after i
                int cqIdx = -1;
                for (int j = i + 1; j < Math.min(arr.length, i + 15); j++) {
                    if (arr[j] instanceof MethodInsnNode mi && cn.name.equals(mi.owner) && "createQuad".equals(mi.name) && oldCreateDesc.equals(mi.desc)) {
                        cqIdx = j;
                        break;
                    }
                }
                if (cqIdx < 0) throw new IllegalStateException("Could not find createQuad after ImmutableList.of");
                toRemove.add(arr[i]);
                for (AbstractInsnNode rem : toRemove) mn.instructions.remove(rem);
                MethodInsnNode cq = (MethodInsnNode) arr[cqIdx];
                cq.name = helperName;
                cq.desc = helperDesc;
                count++;
            }
        }
        if (count != 6) throw new IllegalStateException("RenderFluidBlock expected 6 fluid quads, got " + count);

        // Add cached static Vec3[] OALGO$NORMALS = new Vec3[6] indexed by Direction.get3DDataValue()
        String normField = "OALGO$NORMALS";
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, normField, "[Lnet/minecraft/world/phys/Vec3;", null, null));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        }
        InsnList initNorm = new InsnList();
        initNorm.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        initNorm.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/world/phys/Vec3"));
        initNorm.add(new VarInsnNode(Opcodes.ASTORE, 0));
        LabelNode lInitLoop = new LabelNode();
        LabelNode lInitDone = new LabelNode();
        initNorm.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/Direction", "values", "()[Lnet/minecraft/core/Direction;", false));
        initNorm.add(new VarInsnNode(Opcodes.ASTORE, 1));
        initNorm.add(new InsnNode(Opcodes.ICONST_0));
        initNorm.add(new VarInsnNode(Opcodes.ISTORE, 2));
        initNorm.add(lInitLoop);
        initNorm.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"[Lnet/minecraft/world/phys/Vec3;", "[Lnet/minecraft/core/Direction;", Opcodes.INTEGER}, 0, new Object[]{}));
        initNorm.add(new VarInsnNode(Opcodes.ILOAD, 2));
        initNorm.add(new VarInsnNode(Opcodes.ALOAD, 1));
        initNorm.add(new InsnNode(Opcodes.ARRAYLENGTH));
        initNorm.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lInitDone));
        initNorm.add(new VarInsnNode(Opcodes.ALOAD, 1));
        initNorm.add(new VarInsnNode(Opcodes.ILOAD, 2));
        initNorm.add(new InsnNode(Opcodes.AALOAD));
        initNorm.add(new VarInsnNode(Opcodes.ASTORE, 3));
        initNorm.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initNorm.add(new VarInsnNode(Opcodes.ALOAD, 3));
        initNorm.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "get3DDataValue", "()I", false));
        initNorm.add(new VarInsnNode(Opcodes.ALOAD, 3));
        initNorm.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getUnitVec3i", "()Lnet/minecraft/core/Vec3i;", false));
        initNorm.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/Vec3", "atLowerCornerOf", "(Lnet/minecraft/core/Vec3i;)Lnet/minecraft/world/phys/Vec3;", false));
        initNorm.add(new InsnNode(Opcodes.AASTORE));
        initNorm.add(new IincInsnNode(2, 1));
        initNorm.add(new JumpInsnNode(Opcodes.GOTO, lInitLoop));
        initNorm.add(lInitDone);
        initNorm.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"[Lnet/minecraft/world/phys/Vec3;", "[Lnet/minecraft/core/Direction;", Opcodes.INTEGER}, 0, new Object[]{}));
        initNorm.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initNorm.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, normField, "[Lnet/minecraft/world/phys/Vec3;"));
        // Insert before clinit RETURN (clinit was empty or just RETURN)
        AbstractInsnNode retInsn = null;
        for (AbstractInsnNode in : clinit.instructions.toArray()) {
            if (in.getOpcode() == Opcodes.RETURN) { retInsn = in; break; }
        }
        clinit.instructions.insertBefore(retInsn, initNorm);

        // Parameter slots for helper:
        // d0=0,1 d1=2,3 d2=4,5 d3=6,7 d4=8,9 d5=10,11 d6=12,13 d7=14,15 d8=16,17 d9=18,19 d10=20,21 d11=22,23
        // color=24 sprite=25 dir=26 u0=27 u1=28 v0=29 v1=30
        // locals: consumer=31 normal=32
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        InsnList il = helper.instructions;
        String qbc = "net/neoforged/neoforge/client/model/pipeline/QuadBakingVertexConsumer";
        il.add(new TypeInsnNode(Opcodes.NEW, qbc));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, qbc, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 31));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, normField, "[Lnet/minecraft/world/phys/Vec3;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 26));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "get3DDataValue", "()I", false));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 32));

        String putDesc = "(L" + qbc + ";Lnet/minecraft/world/phys/Vec3;DDDFFLnet/minecraft/client/resources/model/sprite/Material$Baked;[FLnet/minecraft/core/Direction;)V";
        int[][] uv = {{27, 29}, {27, 30}, {28, 30}, {28, 29}};
        for (int v = 0; v < 4; v++) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 31));
            il.add(new VarInsnNode(Opcodes.ALOAD, 32));
            il.add(new VarInsnNode(Opcodes.DLOAD, v * 6));
            il.add(new VarInsnNode(Opcodes.DLOAD, v * 6 + 2));
            il.add(new VarInsnNode(Opcodes.DLOAD, v * 6 + 4));
            il.add(new VarInsnNode(Opcodes.FLOAD, uv[v][0]));
            il.add(new VarInsnNode(Opcodes.FLOAD, uv[v][1]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 25));
            il.add(new VarInsnNode(Opcodes.ALOAD, 24));
            il.add(new VarInsnNode(Opcodes.ALOAD, 26));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "putVertex", putDesc, false));
        }
        il.add(new VarInsnNode(Opcodes.ALOAD, 31));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, qbc, "bakeQuad", "()Lnet/minecraft/client/resources/model/geometry/BakedQuad;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);
        return 1;
    }

    // 6. GuardRenderer$GuardVariantLayer: cache variant Identifier lookups & avoid per-frame getResource()
    static int patchGuardVariantLayer(ClassNode cn) {
        if (hasField(cn, "OALGO$STEVE_CACHE")) return 0;
        String chmDesc = "Ljava/util/concurrent/ConcurrentHashMap;";
        String chm = "java/util/concurrent/ConcurrentHashMap";
        String rmDesc = "Lnet/minecraft/server/packs/resources/ResourceManager;";
        String idDesc = "Lnet/minecraft/resources/Identifier;";
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "OALGO$STEVE_CACHE", chmDesc, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "OALGO$DEFAULT_CACHE", chmDesc, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "OALGO$LAST_RM", rmDesc, null, null));

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        }
        AbstractInsnNode ret = null;
        for (AbstractInsnNode in : clinit.instructions.toArray()) if (in.getOpcode() == Opcodes.RETURN) { ret = in; break; }
        InsnList ci = new InsnList();
        ci.add(new TypeInsnNode(Opcodes.NEW, chm));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, chm, "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO$STEVE_CACHE", chmDesc));
        ci.add(new TypeInsnNode(Opcodes.NEW, chm));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, chm, "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO$DEFAULT_CACHE", chmDesc));
        clinit.instructions.insertBefore(ret, ci);

        // Add private static Identifier oalgo$resolveTexture(ResourceManager rm, boolean steve, String variant)
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$resolveTexture", "(" + rmDesc + "ZLjava/lang/String;)" + idDesc, null, null);
        LabelNode lRmSame = new LabelNode();
        LabelNode lNotNull = new LabelNode();
        LabelNode lCacheDef = new LabelNode();
        LabelNode lCacheReady = new LabelNode();
        LabelNode lHit = new LabelNode();
        LabelNode lSuffixDef = new LabelNode();
        LabelNode lSuffixReady = new LabelNode();
        LabelNode lMissStore = new LabelNode();
        InsnList hi = helper.instructions;
        // if (rm != OALGO$LAST_RM) { STEVE.clear(); DEFAULT.clear(); LAST_RM = rm; }
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO$LAST_RM", rmDesc));
        hi.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lRmSame));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO$STEVE_CACHE", chmDesc));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chm, "clear", "()V", false));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO$DEFAULT_CACHE", chmDesc));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chm, "clear", "()V", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO$LAST_RM", rmDesc));
        hi.add(lRmSame);
        hi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/server/packs/resources/ResourceManager", Opcodes.INTEGER, "java/lang/String"}, 0, new Object[]{}));
        // if (variant == null) variant = "";
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        hi.add(new LdcInsnNode(""));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(lNotNull);
        hi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/server/packs/resources/ResourceManager", Opcodes.INTEGER, "java/lang/String"}, 0, new Object[]{}));
        // ConcurrentHashMap cache = steve ? STEVE_CACHE : DEFAULT_CACHE;
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lCacheDef));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO$STEVE_CACHE", chmDesc));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lCacheReady));
        hi.add(lCacheDef);
        hi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/server/packs/resources/ResourceManager", Opcodes.INTEGER, "java/lang/String"}, 0, new Object[]{}));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO$DEFAULT_CACHE", chmDesc));
        hi.add(lCacheReady);
        hi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/server/packs/resources/ResourceManager", Opcodes.INTEGER, "java/lang/String"}, 1, new Object[]{chm}));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // Identifier cached = (Identifier) cache.get(variant);
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chm, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/Identifier"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lHit));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new InsnNode(Opcodes.ARETURN));
        // Cache miss: build exact texture path "textures/entity/guard/guard" + suffix + "_" + variant + ".png"
        hi.add(lHit);
        hi.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/server/packs/resources/ResourceManager", Opcodes.INTEGER, "java/lang/String", chm, "net/minecraft/resources/Identifier"}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lSuffixDef));
        hi.add(new LdcInsnNode("_steve"));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lSuffixReady));
        hi.add(lSuffixDef);
        hi.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/server/packs/resources/ResourceManager", Opcodes.INTEGER, "java/lang/String", chm, "net/minecraft/resources/Identifier"}, 0, new Object[]{}));
        hi.add(new LdcInsnNode(""));
        hi.add(lSuffixReady);
        hi.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/server/packs/resources/ResourceManager", Opcodes.INTEGER, "java/lang/String", chm, "net/minecraft/resources/Identifier"}, 1, new Object[]{"java/lang/String"}));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // String path = "textures/entity/guard/guard" + suffix + "_" + variant + ".png" (wait: match original InvokeDynamic pattern!)
        // Wait: instead of guessing prefix/suffix string, inspect original submit()!
        cn.methods.add(helper); // placeholder overridden below once we extract original LDC/bsm args

        MethodNode sub = findMethod(cn, "submit", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILtallestegg/guardvillagers/client/renderer/state/GuardRenderState;FF)V");
        if (sub == null) throw new IllegalStateException("GuardVariantLayer.submit not found");
        // Extract exact concat recipe strings from the two InvokeDynamic #0/#1 bootstrap args in submit()
        String tpl0 = null, tpl1 = null;
        for (AbstractInsnNode in : sub.instructions.toArray()) {
            if (in instanceof InvokeDynamicInsnNode ind && "makeConcatWithConstants".equals(ind.name) && ind.bsmArgs.length > 0 && ind.bsmArgs[0] instanceof String s) {
                if (tpl0 == null) tpl0 = s;
                else if (tpl1 == null) tpl1 = s;
            }
        }
        if (tpl0 == null || tpl1 == null) throw new IllegalStateException("GuardVariantLayer concat templates not found");
        // tpl0 is e.g. "textures/entity/guard/guard\u0001_\u0001.png" (arg0=suffix, arg1=variant)
        // tpl1 is e.g. "textures/entity/guard/guard\u0001_0.png" (arg0=suffix)
        String[] p0 = tpl0.split("\u0001", -1);
        String[] p1 = tpl1.split("\u0001", -1);
        if (p0.length != 3 || p1.length != 2) throw new IllegalStateException("Unexpected concat templates: " + tpl0 + " | " + tpl1);

        // Emit StringBuilder path0 = p0[0] + suffix + p0[1] + variant + p0[2]
        hi.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        hi.add(new LdcInsnNode(p0[0]));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        hi.add(new LdcInsnNode(p0[1]));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        hi.add(new LdcInsnNode(p0[2]));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        hi.add(new LdcInsnNode("guardvillagers"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // if (rm.getResource(id).isEmpty()) id = Identifier.fromNamespaceAndPath("guardvillagers", p1[0] + suffix + p1[1]);
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/resources/ResourceManager", "getResource", "(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;", true));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lMissStore));
        hi.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        hi.add(new LdcInsnNode(p1[0]));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        hi.add(new LdcInsnNode(p1[1]));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        hi.add(new LdcInsnNode("guardvillagers"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(lMissStore);
        hi.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{"net/minecraft/server/packs/resources/ResourceManager", Opcodes.INTEGER, "java/lang/String", chm, "net/minecraft/resources/Identifier", "java/lang/String", "java/lang/String"}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chm, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new InsnNode(Opcodes.ARETURN));

        // Rewrite submit() cleanly
        InsnList si = new InsnList();
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "resourceManager", rmDesc));
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, "tallestegg/guardvillagers/configuration/GuardConfig", "CLIENT", "Ltallestegg/guardvillagers/configuration/GuardConfig$ClientConfig;"));
        si.add(new FieldInsnNode(Opcodes.GETFIELD, "tallestegg/guardvillagers/configuration/GuardConfig$ClientConfig", "GuardSteve", "Lnet/neoforged/neoforge/common/ModConfigSpec$BooleanValue;"));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue", "get", "()Ljava/lang/Object;", false));
        si.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        si.add(new VarInsnNode(Opcodes.ALOAD, 4));
        si.add(new FieldInsnNode(Opcodes.GETFIELD, "tallestegg/guardvillagers/client/renderer/state/GuardRenderState", "variant", "Ljava/lang/String;"));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$resolveTexture", "(" + rmDesc + "ZLjava/lang/String;)" + idDesc, false));
        si.add(new VarInsnNode(Opcodes.ASTORE, 7));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getParentModel", "()Lnet/minecraft/client/model/EntityModel;", false));
        si.add(new VarInsnNode(Opcodes.ALOAD, 7));
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new VarInsnNode(Opcodes.ALOAD, 2));
        si.add(new VarInsnNode(Opcodes.ILOAD, 3));
        si.add(new VarInsnNode(Opcodes.ALOAD, 4));
        si.add(new InsnNode(Opcodes.ICONST_M1));
        si.add(new InsnNode(Opcodes.ICONST_1));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "renderColoredCutoutModel", "(Lnet/minecraft/client/model/Model;Lnet/minecraft/resources/Identifier;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;II)V", false));
        si.add(new InsnNode(Opcodes.RETURN));
        sub.instructions.clear();
        sub.instructions.add(si);
        if (sub.localVariables != null) sub.localVariables.clear();
        return 1;
    }

    // 7. Guard AI goals: stagger idle entity scans
    static int patchGuardGoalThrottle(ClassNode cn, String methodName, String desc, String guardField, int mask, boolean isVoidReturn, int insertAfterWalkTimer) {
        MethodNode mn = findMethod(cn, methodName, desc);
        if (mn == null) throw new IllegalStateException(cn.name + "." + methodName + " not found");
        for (AbstractInsnNode in : mn.instructions.toArray()) {
            if (in instanceof FieldInsnNode fi && "tickCount".equals(fi.name)) return 0;
        }
        LabelNode lCont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, guardField, "Ltallestegg/guardvillagers/common/entities/Guard;"));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, "tallestegg/guardvillagers/common/entities/Guard", "tickCount", "I"));
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, guardField, "Ltallestegg/guardvillagers/common/entities/Guard;"));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "tallestegg/guardvillagers/common/entities/Guard", "getId", "()I", false));
        g.add(new InsnNode(Opcodes.IADD));
        g.add(new IntInsnNode(Opcodes.BIPUSH, mask));
        g.add(new InsnNode(Opcodes.IAND));
        g.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        if (isVoidReturn) {
            g.add(new InsnNode(Opcodes.RETURN));
        } else {
            g.add(new InsnNode(Opcodes.ICONST_0));
            g.add(new InsnNode(Opcodes.IRETURN));
        }
        g.add(lCont);
        g.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));

        if (insertAfterWalkTimer > 0) {
            AbstractInsnNode anchor = null;
            for (AbstractInsnNode in : mn.instructions.toArray()) {
                if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "walkTimer".equals(fi.name)) {
                    anchor = in;
                    break;
                }
            }
            if (anchor == null) throw new IllegalStateException("walkTimer PUTFIELD not found in " + cn.name + "." + methodName);
            mn.instructions.insert(anchor, g);
        } else {
            mn.instructions.insert(g);
        }
        return 1;
    }

    // 7b. GuardEatFoodGoal.canContinueToUse: skip ONLY the getEntitiesOfClass loop (jump to isUsingItem()), never return false!
    static int patchGuardEatFoodGoal(ClassNode cn) {
        MethodNode mn = findMethod(cn, "canContinueToUse", "()Z");
        if (mn == null) throw new IllegalStateException("GuardEatFoodGoal.canContinueToUse not found");
        // Find the `isUsingItem()` call target label (skip-scan destination)
        LabelNode lAfterScan = null;
        AbstractInsnNode[] arr = mn.instructions.toArray();
        for (int i = 0; i < arr.length; i++) {
            if (arr[i] instanceof MethodInsnNode mi && "isUsingItem".equals(mi.name) && "()Z".equals(mi.desc)) {
                // Walk backwards to the label right before ALOAD 0; GETFIELD guard; INVOKEVIRTUAL isUsingItem()
                for (int j = i - 1; j >= 0; j--) {
                    if (arr[j] instanceof LabelNode ln) {
                        lAfterScan = ln;
                        break;
                    }
                }
                break;
            }
        }
        if (lAfterScan == null) throw new IllegalStateException("GuardEatFoodGoal.canContinueToUse isUsingItem label not found");
        // Narrow every FrameNode at/after lAfterScan to 1 local {this} (local 1 List is dead after the scan loop), preserving stack!
        FrameNode afterScanFrame = null;
        for (AbstractInsnNode fn = lAfterScan.getNext(); fn != null; fn = fn.getNext()) {
            if (fn instanceof FrameNode f) { afterScanFrame = f; break; }
            if (fn.getOpcode() >= 0) break;
        }
        boolean allAfterNarrow = true;
        List<FrameNode> framesToNarrow = new ArrayList<>();
        for (AbstractInsnNode fn = lAfterScan.getNext(); fn != null; fn = fn.getNext()) {
            if (fn instanceof FrameNode f) {
                if (f.local != null && f.local.size() > 1) {
                    allAfterNarrow = false;
                    framesToNarrow.add(f);
                }
            }
        }
        boolean frameAlreadyNarrow = allAfterNarrow && afterScanFrame != null && afterScanFrame.local != null && afterScanFrame.local.size() == 1;
        // Check if already throttled
        boolean hasTickCount = false;
        int iconst0Idx = -1;
        int ifeqIdx = -1;
        int ifneIdx = -1;
        for (int i = 0; i < arr.length; i++) {
            if (arr[i] instanceof FieldInsnNode fi && "tickCount".equals(fi.name)) hasTickCount = true;
            if (hasTickCount && i < 28) {
                if (ifeqIdx == -1 && arr[i] instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) ifeqIdx = i;
                if (ifneIdx == -1 && arr[i] instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE && j.label == lAfterScan) ifneIdx = i;
                if (iconst0Idx == -1 && arr[i].getOpcode() == Opcodes.ICONST_0 && i + 1 < arr.length && arr[i+1].getOpcode() == Opcodes.IRETURN) {
                    iconst0Idx = i;
                }
            }
        }
        if (hasTickCount) {
            if (ifneIdx != -1) {
                if (frameAlreadyNarrow) return 0;
                for (FrameNode f : framesToNarrow) {
                    Object[] stk = (f.stack == null || f.stack.isEmpty()) ? new Object[]{} : f.stack.toArray();
                    mn.instructions.set(f, new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, stk.length, stk));
                }
                if (afterScanFrame == null) {
                    mn.instructions.insert(lAfterScan, new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                } else if (afterScanFrame.local != null && afterScanFrame.local.size() != 1) {
                    mn.instructions.set(afterScanFrame, new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                }
                return 1;
            }
            if (ifeqIdx != -1 && iconst0Idx != -1) {
                mn.instructions.insertBefore(arr[ifeqIdx], new JumpInsnNode(Opcodes.IFNE, lAfterScan));
                mn.instructions.remove(arr[ifeqIdx]);
                mn.instructions.remove(arr[iconst0Idx]);
                mn.instructions.remove(arr[iconst0Idx + 1]);
                for (int k = iconst0Idx + 2; k < Math.min(arr.length, iconst0Idx + 6); k++) {
                    if (arr[k] instanceof FrameNode) { mn.instructions.remove(arr[k]); break; }
                }
                for (FrameNode f : framesToNarrow) {
                    Object[] stk = (f.stack == null || f.stack.isEmpty()) ? new Object[]{} : f.stack.toArray();
                    mn.instructions.set(f, new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, stk.length, stk));
                }
                if (afterScanFrame == null) {
                    mn.instructions.insert(lAfterScan, new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                }
                return 1;
            }
            throw new IllegalStateException("GuardEatFoodGoal.canContinueToUse unexpected existing throttle");
        }

        // Fresh class: narrow all frames at/after lAfterScan and prepend `if (((this.guard.tickCount + this.guard.getId()) & 7) != 0) goto lAfterScan;`
        for (FrameNode f : framesToNarrow) {
            Object[] stk = (f.stack == null || f.stack.isEmpty()) ? new Object[]{} : f.stack.toArray();
            mn.instructions.set(f, new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, stk.length, stk));
        }
        if (afterScanFrame == null) {
            mn.instructions.insert(lAfterScan, new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        }
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "guard", "Ltallestegg/guardvillagers/common/entities/Guard;"));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, "tallestegg/guardvillagers/common/entities/Guard", "tickCount", "I"));
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "guard", "Ltallestegg/guardvillagers/common/entities/Guard;"));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "tallestegg/guardvillagers/common/entities/Guard", "getId", "()I", false));
        g.add(new InsnNode(Opcodes.IADD));
        g.add(new IntInsnNode(Opcodes.BIPUSH, 7));
        g.add(new InsnNode(Opcodes.IAND));
        g.add(new JumpInsnNode(Opcodes.IFNE, lAfterScan));
        mn.instructions.insert(g);
        return 1;
    }

    // 8. RandomPool.draw: replace pool.stream().reduce(...) with oalgo$totalWeight
    static int patchRandomPool(ClassNode cn) {
        if (hasMethod(cn, "oalgo$totalWeight")) return 0;
        MethodNode mn = findMethod(cn, "draw", "()Ljava/lang/Object;");
        if (mn == null) throw new IllegalStateException("RandomPool.draw not found");
        AbstractInsnNode[] arr = mn.instructions.toArray();
        int start = -1, end = -1;
        for (int i = 0; i < arr.length; i++) {
            if (arr[i] instanceof FieldInsnNode fi && "pool".equals(fi.name) && start == -1) {
                start = i - 1; // ALOAD 0; GETFIELD pool
            }
            if (start != -1 && arr[i] instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 1) {
                end = i - 1; // keep ISTORE 1
                break;
            }
        }
        if (start < 0 || end < 0) throw new IllegalStateException("RandomPool.draw range mismatch");
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$totalWeight", "()I", false));
        mn.instructions.insertBefore(arr[start], rep);
        for (int i = start; i <= end; i++) mn.instructions.remove(arr[i]);

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$totalWeight", "()I", null, null);
        LabelNode lLoop = new LabelNode();
        LabelNode lSkipNull = new LabelNode();
        LabelNode lDone = new LabelNode();
        InsnList hi = helper.instructions;
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pool", "Ljava/util/HashSet;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "iterator", "()Ljava/util/Iterator;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(lLoop);
        hi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "elements", "Ljava/util/HashMap;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lSkipNull));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 1));
        hi.add(lSkipNull);
        hi.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, Opcodes.INTEGER, "java/util/Iterator", "java/lang/Integer"}, 0, new Object[]{}));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        hi.add(lDone);
        hi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);
        return 1;
    }

    // 9. Collective PlayerFunctions.getSpawnVec: betweenClosedStream().iterator() -> betweenClosed().iterator()
    static int patchPlayerFunctions(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getSpawnVec", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/world/phys/Vec3;");
        if (mn == null) throw new IllegalStateException("PlayerFunctions.getSpawnVec not found");
        AbstractInsnNode[] arr = mn.instructions.toArray();
        for (int i = 0; i <= arr.length - 2; i++) {
            if (arr[i] instanceof MethodInsnNode m0 && "net/minecraft/core/BlockPos".equals(m0.owner) && "betweenClosedStream".equals(m0.name) && "(IIIIII)Ljava/util/stream/Stream;".equals(m0.desc)
                && arr[i+1] instanceof MethodInsnNode m1 && "java/util/stream/Stream".equals(m1.owner) && "iterator".equals(m1.name)) {
                m0.name = "betweenClosed";
                m0.desc = "(IIIIII)Ljava/lang/Iterable;";
                m1.owner = "java/lang/Iterable";
                m1.desc = "()Ljava/util/Iterator;";
                return 1;
            }
        }
        for (AbstractInsnNode in : arr) {
            if (in instanceof MethodInsnNode m && "net/minecraft/core/BlockPos".equals(m.owner) && "betweenClosed".equals(m.name)) return 0;
        }
        throw new IllegalStateException("PlayerFunctions.getSpawnVec betweenClosedStream not found");
    }

    // 10. MobFarmScreen: replace list.stream().anyMatch(cls::isInstance) with oalgo$hasType(List, Class)
    static int patchMobFarmScreen(ClassNode cn) {
        if (hasMethod(cn, "oalgo$hasType")) return 0;
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            AbstractInsnNode[] arr = mn.instructions.toArray();
            for (int i = 0; i <= arr.length - 6; i++) {
                // Match: List.stream(), LDC Class, DUP, Objects.requireNonNull, Indy test, Stream.anyMatch
                if (arr[i] instanceof MethodInsnNode m0 && "java/util/List".equals(m0.owner) && "stream".equals(m0.name)
                    && arr[i+1] instanceof LdcInsnNode ldc && ldc.cst instanceof Type
                    && arr[i+2].getOpcode() == Opcodes.DUP
                    && arr[i+3] instanceof MethodInsnNode m1 && "java/util/Objects".equals(m1.owner) && "requireNonNull".equals(m1.name)
                    && arr[i+4].getOpcode() == Opcodes.POP
                    && arr[i+5] instanceof InvokeDynamicInsnNode id && "test".equals(id.name)
                    && i + 6 < arr.length
                    && arr[i+6] instanceof MethodInsnNode m2 && "java/util/stream/Stream".equals(m2.owner) && "anyMatch".equals(m2.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new LdcInsnNode(ldc.cst));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$hasType", "(Ljava/util/List;Ljava/lang/Class;)Z", false));
                    mn.instructions.insertBefore(arr[i], rep);
                    for (int k = 0; k < 7; k++) mn.instructions.remove(arr[i + k]);
                    replaced++;
                    i += 6;
                }
            }
        }
        if (replaced < 1) throw new IllegalStateException("MobFarmScreen expected >=1 stream().anyMatch, got " + replaced);

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$hasType", "(Ljava/util/List;Ljava/lang/Class;)Z", null, null);
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        InsnList hi = helper.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 2));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 3));
        hi.add(lLoop);
        hi.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/lang/Class", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lNext);
        hi.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/lang/Class", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        hi.add(new IincInsnNode(3, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        hi.add(lDone);
        hi.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/lang/Class", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);
        return 1;
    }

    // 11. EasyVillagers FarmerTileentity.ageCrop: replace getProperties().stream().filter(...).findFirst()
    static int patchFarmerTileentity(ClassNode cn) {
        if (hasMethod(cn, "oalgo$findAgeProperty")) return 0;
        MethodNode mn = findMethod(cn, "ageCrop", "(Lde/maxhenkel/easyvillagers/entity/EasyVillagerEntity;)Z");
        if (mn == null) throw new IllegalStateException("FarmerTileentity.ageCrop not found");
        AbstractInsnNode[] arr = mn.instructions.toArray();
        int replaced = 0;
        for (int i = 0; i <= arr.length - 4; i++) {
            if (arr[i] instanceof MethodInsnNode m0 && "java/util/Collection".equals(m0.owner) && "stream".equals(m0.name)
                && arr[i+1] instanceof InvokeDynamicInsnNode id && "test".equals(id.name)
                && arr[i+2] instanceof MethodInsnNode m1 && "java/util/stream/Stream".equals(m1.owner) && "filter".equals(m1.name)
                && arr[i+3] instanceof MethodInsnNode m2 && "java/util/stream/Stream".equals(m2.owner) && "findFirst".equals(m2.name)) {
                mn.instructions.insertBefore(arr[i], new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$findAgeProperty", "(Ljava/util/Collection;)Ljava/util/Optional;", false));
                for (int k = 0; k < 4; k++) mn.instructions.remove(arr[i + k]);
                replaced++;
                i += 3;
            }
        }
        if (replaced < 1) throw new IllegalStateException("FarmerTileentity.ageCrop expected stream().filter().findFirst()");

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$findAgeProperty", "(Ljava/util/Collection;)Ljava/util/Optional;", null, null);
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        InsnList hi = helper.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(lLoop);
        hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/Collection", "java/util/Iterator"}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/properties/Property"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new LdcInsnNode("age"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/properties/Property", "getName", "()Ljava/lang/String;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(lDone);
        hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/Collection", "java/util/Iterator"}, 0, new Object[]{}));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        String[] targets = {
            "com/illusivesoulworks/polymorph/api/client/widgets/children/OutputWidget.class",
            "com/illusivesoulworks/polymorph/common/util/BlockEntityTicker.class",
            "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.class",
            "com/direwolf20/buildinggadgets2/common/blockentities/RenderBlockBE.class",
            "com/direwolf20/buildinggadgets2/client/renderer/RenderFluidBlock.class",
            "tallestegg/guardvillagers/client/renderer/GuardRenderer$GuardVariantLayer.class",
            "tallestegg/guardvillagers/common/entities/Guard$DefendVillageGuardGoal.class",
            "tallestegg/guardvillagers/common/entities/Guard$FollowShieldGuards.class",
            "tallestegg/guardvillagers/common/entities/Guard$GuardEatFoodGoal.class",
            "tallestegg/guardvillagers/common/entities/Guard$GuardLookAtAndStopMovingWhenBeingTheInteractionTarget.class",
            "tallestegg/guardvillagers/common/entities/Guard$GuardRunToEatGoal.class",
            "mrbysco/constructionstick/basics/pool/RandomPool.class",
            "com/serilum/collective_common_neoforge/functions/PlayerFunctions.class",
            "de/markusbordihn/easymobfarm/client/screen/MobFarmScreen.class",
            "de/maxhenkel/easyvillagers/blocks/tileentity/FarmerTileentity.class"
        };

        int pending = 0, already = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entry : targets) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new IllegalStateException("Missing target class: " + entry);
                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) { orig = is.readAllBytes(); }
                ClassNode cn = new ClassNode();
                new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
                int changed;
                if (entry.endsWith("OutputWidget.class")) changed = patchOutputWidget(cn);
                else if (entry.endsWith("BlockEntityTicker.class")) changed = patchPolymorphTicker(cn);
                else if (entry.endsWith("BlockIronFurnaceTileBase.class")) changed = patchIronFurnaceTick(cn);
                else if (entry.endsWith("RenderBlockBE.class")) changed = patchRenderBlockBE(cn);
                else if (entry.endsWith("RenderFluidBlock.class")) changed = patchRenderFluidBlock(cn);
                else if (entry.endsWith("GuardVariantLayer.class")) changed = patchGuardVariantLayer(cn);
                else if (entry.endsWith("DefendVillageGuardGoal.class")) changed = patchGuardGoalThrottle(cn, "canUse", "()Z", "guard", 7, false, 0);
                else if (entry.endsWith("FollowShieldGuards.class")) changed = patchGuardGoalThrottle(cn, "canUse", "()Z", "taskOwner", 7, false, 0);
                else if (entry.endsWith("GuardEatFoodGoal.class")) changed = patchGuardEatFoodGoal(cn);
                else if (entry.endsWith("GuardLookAtAndStopMovingWhenBeingTheInteractionTarget.class")) changed = patchGuardGoalThrottle(cn, "canUse", "()Z", "guard", 7, false, 0);
                else if (entry.endsWith("GuardRunToEatGoal.class")) changed = patchGuardGoalThrottle(cn, "tick", "()V", "guard", 3, true, 1);
                else if (entry.endsWith("RandomPool.class")) changed = patchRandomPool(cn);
                else if (entry.endsWith("PlayerFunctions.class")) changed = patchPlayerFunctions(cn);
                else if (entry.endsWith("MobFarmScreen.class")) changed = patchMobFarmScreen(cn);
                else changed = patchFarmerTileentity(cn);

                if (changed == 0) {
                    already++;
                } else {
                    pending++;
                    if ("apply".equals(mode)) {
                        byte[] out = writeClass(cn);
                        verifyClass(out, entry);
                        Path dst = outDir.resolve(entry);
                        Files.createDirectories(dst.getParent());
                        Files.write(dst, out);
                    }
                }
            }
        }
        System.out.println("RESULT mode=" + mode + " pending=" + pending + " already=" + already);
        if ("check".equals(mode) && pending > 0) System.exit(1);
    }
}
"""


def resolve_jar(arg: str | None) -> Path:
    if not arg:
        return DEFAULT_JAR
    p = Path(arg)
    if p.is_file():
        return p
    if p.is_dir():
        cand = p / JAR_NAME
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Cannot locate {JAR_NAME} from {arg}")


def compile_helper(tmp: Path) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    src = tmp / "PatchQoLBundleRework.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    rc = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if rc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{rc.stderr}\n{rc.stdout}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def apply_jar(jar_path: Path, mode: str) -> int:
    with tempfile.TemporaryDirectory(prefix="qol_rework_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp)
        out_dir = tmp / "out"
        rc = subprocess.run([java, "-cp", cp, "PatchQoLBundleRework", mode, str(jar_path), str(out_dir)], capture_output=True, text=True)
        print(rc.stdout.strip())
        if rc.stderr.strip():
            print(rc.stderr.strip(), file=sys.stderr)
        if mode == "check":
            return rc.returncode
        if rc.returncode != 0:
            return 2
        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            f = out_dir / rel
            if f.is_file():
                replacements[rel] = f.read_bytes()
        if not replacements:
            return 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            has_sig = any(is_signature_entry(n) for n in zf.namelist())
        if has_sig:
            tmp_jar = jar_path.with_name(jar_path.name + ".nosig.tmp")
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename, zin.read(info.filename))
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
            os.replace(tmp_jar, jar_path)
        else:
            rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="qol_selftest_") as td:
        tmp = Path(td)
        a = tmp / "a.jar"
        b = tmp / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1 = apply_jar(a, "apply")
        h1 = sha256_file(a)
        chk = apply_jar(a, "check")
        r2 = apply_jar(a, "apply")
        h2 = sha256_file(a)
        r3 = apply_jar(b, "apply")
        h3 = sha256_file(b)
        idem = (r1 == 0 and chk == 0 and r2 == 0 and h1 == h2)
        det = (r3 == 0 and h1 == h3)
        bad = tmp / "bad.jar"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("dummy.txt", b"x")
        neg = (apply_jar(bad, "apply") == 2)
        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
            bad_jij = 0
            for info in z.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    bad_jij += 1
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} sha256={h1}")
        return 0 if (idem and det and neg and tz is None and bad_jij == 0) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?")
    args = ap.parse_args()
    try:
        jar = resolve_jar(args.target)
        if args.self_test:
            return self_test(jar)
        return apply_jar(jar, "check" if args.check else "apply")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
