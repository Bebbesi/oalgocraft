#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Goety perf, allocation & bad-code rework (MC 26.4).

Target jar (canonical path from client-v4-modlist.txt):
  missing-mods-staged/goety-3.2.3.jar

Preserves all prior Goety patches (`p2i`, `p3r`, `v21`, `v23_goety_layer_pose`, `#658` `v23_goety_mob_ai`).

Fixes (12 classes):
1. `ForbiddenGrassBlockEntity.tick`:
   - Moves the unconditional `getEntitiesOfClass(LivingEntity.class, ...)` count scan INSIDE
     the `random.nextFloat() <= 0.005F && ...isEmpty()` guard (200x fewer entity scans per block!).
   - Replaces `spawners.unwrap().stream().map(Weighted::value).toList()` with zero-alloc
     direct indexing `((Weighted) list.get(idx)).value()`.
   - Uses a single `BlockPos.MutableBlockPos` and `hasChunkAt` guard in the 80-block fire check
     (eliminates 160 `BlockPos` allocations per tick per block).
2. `ResonanceCrystalBlockEntity.tick`:
   - Guards `level.setBlock(..., POWERED, 3)` on value change (stops 20x/sec redundant block
     updates and chunk remeshing).
   - Guards `level.isLoaded(blockPos1)` before `level.getBlockEntity(blockPos1)` (stops
     remote chunk force-loading).
3. `BrewGas.isInSolid`:
   - Replaces `BlockPos.betweenClosedStream(aabb).anyMatch(lambda)` with a zero-stream
     `BlockPos.betweenClosed(aabb)` loop (skips `Shapes.create(aabb)` on air blocks too).
4. `IlluminateSpell`:
   - Moves `castTime % SpellConfig.IlluminateDuration.get() == 0` BEFORE constructing the
     33x17x33 volume scan (eliminates 18,513-block `betweenClosedStream` allocs on idle cast ticks!).
   - Replaces `BlockPos.betweenClosedStream(...)` with a `MutableBlockPos` loop guarded by
     `worldIn.isLoaded(pos)`.
   - Replaces per-block `Lists.newArrayList(new Direction[]{...})` in `tryToPlaceGlowLight`
     with a cached `private static final Direction[] OALGO$DIRS`.
5. `SpiderMotherDenBlockEntity.tick`:
   - Rolls the spawn count `random.nextInt(4) + 1` once instead of re-rolling every loop iteration.
   - Replaces the throwaway `EntityTypes.SPIDER.create(...)` bounds dummy with
     `EntityTypes.SPIDER.getDimensions().makeBoundingBox(d0, d1, d2)`.
   - Rolls Spider vs CaveSpider BEFORE creating the entity (stops discarding a fresh Spider 25% of the time).
6. `RitualChecker.checkBlocks(boolean)`:
   - Uses a single `BlockPos.MutableBlockPos`, guards `level.isLoaded(pos)`, and early-returns
     `true` as soon as `currentCount >= this.totalCount`.
7. `VoidVaultSharedData.updateConnectedPlayers`:
   - Replaces `.stream().filter(...).collect(Collectors.toSet())` with a zero-stream indexed loop
     building an `ObjectLinkedOpenHashSet`.
8. `GraveSoilBlock.randomTick`:
   - Replaces `spawners.unwrap().stream().map(Weighted::value).toList()` with zero-alloc
     direct indexing `((Weighted) list.get(idx)).value()`.
9. `CorruptedBeamRenderer`:
   - Reuses static render-thread scratch `Vector3f`/`Vector4f` instances across `drawBeam` and
     `drawClosingBeam` (17 -> 0 JOML allocations per beam per frame; class already uses a
     single-threaded static `QUEUE`).
10. `ApostleRenderer.render`:
    - Reuses static `OALGO$DEATH_RAND` (`setSeed(432L)`) instead of allocating `new Random(432L)`
      every frame during Apostle's 10-second death animation.
11. `SoulLeaderParticle` & `SoulLeaderCCParticle`:
    - Reuses instance scratch buffers (`oalgo$pts`, `oalgo$ages`, `oalgo$u`, `oalgo$sides`,
      `oalgo$t0..t7`) across `render`/`renderTrail`/`renderLeader`, driving ~250 JOML/array
      allocations per particle per frame down to 0.
12. `PatchouliLoaded.getBookStack`:
    - Caches `Class<?>`, `get()`, and `getBookStack(Identifier)` `Method` handles once instead of
      repeating `Class.forName` + `getMethod` on every call.

Uses OW2 ASM 9.x (`EXPAND_FRAMES`, `COMPUTE_MAXS`, explicit `Opcodes.F_NEW` frames,
`CheckClassAdapter`, `BasicVerifier`) and verifies patched classes with `java -Xverify:all`.

Usage:
  python -B port/tools/patch_swarm_v23_goety_perf_26_4.py --check <jar>
  python -B port/tools/patch_swarm_v23_goety_perf_26_4.py --apply <jar>
  python -B port/tools/patch_swarm_v23_goety_perf_26_4.py --self-test [jar]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\goety-3.2.3.jar")
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)

TARGET_CLASSES = [
    "com/Polarice3/Goety/common/blocks/entities/ForbiddenGrassBlockEntity.class",
    "com/Polarice3/Goety/common/blocks/entities/ResonanceCrystalBlockEntity.class",
    "com/Polarice3/Goety/common/entities/util/BrewGas.class",
    "com/Polarice3/Goety/common/magic/spells/utility/IlluminateSpell.class",
    "com/Polarice3/Goety/common/blocks/entities/SpiderMotherDenBlockEntity.class",
    "com/Polarice3/Goety/common/ritual/RitualChecker.class",
    "com/Polarice3/Goety/common/blocks/entities/void_vault/VoidVaultSharedData.class",
    "com/Polarice3/Goety/common/blocks/GraveSoilBlock.class",
    "com/Polarice3/Goety/client/render/CorruptedBeamRenderer.class",
    "com/Polarice3/Goety/client/render/ApostleRenderer.class",
    "com/Polarice3/Goety/client/render/layer/GoetyRenderLayer.class",
    "com/Polarice3/Goety/client/particles/SoulLeaderParticle.class",
    "com/Polarice3/Goety/client/particles/SoulLeaderCCParticle.class",
    "com/Polarice3/Goety/client/events/ClientEvents.class",
    "com/Polarice3/Goety/compat/patchouli/PatchouliLoaded.class",
]

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchGoetyPerf {
    static final String FG = "com/Polarice3/Goety/common/blocks/entities/ForbiddenGrassBlockEntity";
    static final String RC = "com/Polarice3/Goety/common/blocks/entities/ResonanceCrystalBlockEntity";
    static final String BG = "com/Polarice3/Goety/common/entities/util/BrewGas";
    static final String ILLUM = "com/Polarice3/Goety/common/magic/spells/utility/IlluminateSpell";
    static final String SMD = "com/Polarice3/Goety/common/blocks/entities/SpiderMotherDenBlockEntity";
    static final String RIT_CHK = "com/Polarice3/Goety/common/ritual/RitualChecker";
    static final String VV = "com/Polarice3/Goety/common/blocks/entities/void_vault/VoidVaultSharedData";
    static final String GS = "com/Polarice3/Goety/common/blocks/GraveSoilBlock";
    static final String BEAM = "com/Polarice3/Goety/client/render/CorruptedBeamRenderer";
    static final String APOSTLE = "com/Polarice3/Goety/client/render/ApostleRenderer";
    static final String RENDER_LAYER = "com/Polarice3/Goety/client/render/layer/GoetyRenderLayer";
    static final String SLP = "com/Polarice3/Goety/client/particles/SoulLeaderParticle";
    static final String SLCCP = "com/Polarice3/Goety/client/particles/SoulLeaderCCParticle";
    static final String CLIENT_EV = "com/Polarice3/Goety/client/events/ClientEvents";
    static final String PATCH_L = "com/Polarice3/Goety/compat/patchouli/PatchouliLoaded";

    static void require(boolean cond, String msg) {
        if (!cond) {
            System.err.println("PRECONDITION_FAIL: " + msg);
            System.exit(2);
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        return null;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (fn.name.equals(name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static boolean hasCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals(owner) && m.name.equals(name)) return true;
        }
        return false;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) p = p.getPrevious();
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode x = n.getNext();
        while (x != null && (x instanceof LabelNode || x instanceof LineNumberNode || x instanceof FrameNode)) x = x.getNext();
        return x;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode ensureClinit(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) {
            cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(cl);
        }
        return cl;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeClass(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode v = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(v, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : v.methods) {
            try {
                analyzer.analyze(v.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + v.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static void addPickWeightedHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$pickSpawner", "(Lnet/minecraft/util/random/WeightedList;Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/level/biome/MobSpawnSettings$SpawnerData;")) return;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$pickSpawner",
                "(Lnet/minecraft/util/random/WeightedList;Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/level/biome/MobSpawnSettings$SpawnerData;",
                null, null);
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/util/random/WeightedList", "unwrap", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/util/random/Weighted"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/util/random/Weighted", "value", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/biome/MobSpawnSettings$SpawnerData"));
        il.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(il);
        cn.methods.add(h);
    }

    // 1. ForbiddenGrassBlockEntity.tick
    static int patchForbiddenGrass(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "tick", "()V");
        require(m != null, "ForbiddenGrassBlockEntity.tick missing");
        if (hasMethod(cn, "oalgo$pickSpawner", "(Lnet/minecraft/util/random/WeightedList;Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/level/biome/MobSpawnSettings$SpawnerData;")) {
            return 0;
        }
        require(hasCall(m, "java/util/List", "stream"), "ForbiddenGrassBlockEntity missing List.stream");
        if (checkOnly) return 1;
        addPickWeightedHelper(cn);

        InsnList il = new InsnList();
        LabelNode lRet = new LabelNode();
        LabelNode lFireEnd = new LabelNode();
        LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
        LabelNode lNextZ = new LabelNode(), lNextY = new LabelNode(), lNextX = new LabelNode();
        LabelNode lSkipSky = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lAfterTry = new LabelNode();

        // ServerLevel guard
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FG, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FG, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FG, "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "above", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBlockState",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "isSolidRender", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isEmptyBlock", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFireEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getLightLevelDependentMagicValue", "(Lnet/minecraft/core/BlockPos;)F", false));
        il.add(new LdcInsnNode(0.5f));
        il.add(new InsnNode(Opcodes.FCMPL));
        il.add(new JumpInsnNode(Opcodes.IFLE, lSkipSky));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "canSeeSky", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSkipSky));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isBrightOutside", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSkipSky));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/BaseFireBlock", "getState",
                "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "setBlockAndUpdate",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lSkipSky);
        il.add(fNew(new Object[]{FG, "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos"}, new Object[0]));

        // Single MutableBlockPos scan across same [-2,2) x [-2,2] x [-2,2) + 1 above with hasChunkAt guard
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FG, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FG, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FG, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // j1 = -2
        Object[] fLoc = new Object[]{FG, "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos",
                "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lX);
        il.add(fNew(new Object[]{FG, "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos",
                "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFireEnd));
        il.add(new IntInsnNode(Opcodes.BIPUSH, -2));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8)); // k1
        il.add(lY);
        il.add(fNew(new Object[]{FG, "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos",
                "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextX));
        il.add(new IntInsnNode(Opcodes.BIPUSH, -2));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9)); // l1
        il.add(lZ);
        il.add(fNew(fLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNextY));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "set",
                "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "hasChunkAt",
                "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBlockState",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock",
                "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/BaseFireBlock"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom",
                "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextFloat", "()F", true));
        il.add(new LdcInsnNode(0.01f));
        il.add(new InsnNode(Opcodes.FCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGT, lNextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/BaseFireBlock", "getState",
                "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "setBlockAndUpdate",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lNextZ);
        il.add(fNew(fLoc, new Object[0]));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lZ));
        il.add(lNextY);
        il.add(fNew(fLoc, new Object[0]));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lY));
        il.add(lNextX);
        il.add(fNew(new Object[]{FG, "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos",
                "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER}, new Object[0]));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lX));

        // 200x spawn scan fast-exit: roll random <= 0.005F FIRST before ANY AABB or entity scan!
        il.add(lFireEnd);
        il.add(fNew(new Object[]{FG, "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom",
                "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextFloat", "()F", true));
        il.add(new LdcInsnNode(0.005f));
        il.add(new InsnNode(Opcodes.FCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGT, lRet));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/LivingEntity;")));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/AABB"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/AABB", "<init>", "(Lnet/minecraft/core/BlockPos;)V", false));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(D)Lnet/minecraft/world/phys/AABB;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getEntitiesOfClass",
                "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTryEnd));

        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/AABB"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/AABB", "<init>", "(DDDDDD)V", false));
        il.add(new LdcInsnNode(4.0d));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(D)Lnet/minecraft/world/phys/AABB;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/LivingEntity;")));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getEntitiesOfClass",
                "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lTryEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "structureManager", "()Lnet/minecraft/world/level/StructureManager;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getChunkSource", "()Lnet/minecraft/server/level/ServerChunkCache;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerChunkCache", "getGenerator", "()Lnet/minecraft/world/level/chunk/ChunkGenerator;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/MobCategory", "MONSTER", "Lnet/minecraft/world/entity/MobCategory;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FG, "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FG, "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBiome", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/Holder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/Polarice3/Goety/utils/MobUtil", "mobsAt",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/StructureManager;Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/world/entity/MobCategory;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Holder;)Lnet/minecraft/util/random/WeightedList;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/util/random/WeightedList", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lTryEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FG, "oalgo$pickSpawner",
                "(Lnet/minecraft/util/random/WeightedList;Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/level/biome/MobSpawnSettings$SpawnerData;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/biome/MobSpawnSettings$SpawnerData", "type", "()Lnet/minecraft/world/entity/EntityType;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lTryEnd));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/Polarice3/Goety/config/MainConfig", "ForbiddenGrassBlackList",
                "Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/Polarice3/Goety/utils/MobUtil", "hasEntityTypesConfig",
                "(Ljava/util/List;Lnet/minecraft/world/entity/EntityType;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lTryEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntitySpawnReason", "SPAWNER", "Lnet/minecraft/world/entity/EntitySpawnReason;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/entity/SpawnPlacements", "checkSpawnRules",
                "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/world/entity/EntitySpawnReason;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTryEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntitySpawnReason", "MOB_SUMMONED", "Lnet/minecraft/world/entity/EntitySpawnReason;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/EntityType", "create",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/EntitySpawnReason;)Lnet/minecraft/world/entity/Entity;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/Mob"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTryEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Mob"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new LdcInsnNode(0.5f));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new LdcInsnNode(0.5f));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "setPos", "(DDD)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "noCollision", "(Lnet/minecraft/world/entity/Entity;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTryEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBlockState",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getShape",
                "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isUnobstructed",
                "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/shapes/VoxelShape;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTryEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FG, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/Polarice3/Goety/utils/GoetyNbtHelper", "getCurrentDifficultyAt",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/DifficultyInstance;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntitySpawnReason", "SPAWNER", "Lnet/minecraft/world/entity/EntitySpawnReason;"));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/event/EventHooks", "finalizeMobSpawn",
                "(Lnet/minecraft/world/entity/Mob;Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/world/DifficultyInstance;Lnet/minecraft/world/entity/EntitySpawnReason;Lnet/minecraft/world/entity/SpawnGroupData;)Lnet/minecraft/world/entity/SpawnGroupData;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "addFreshEntity",
                "(Lnet/minecraft/world/entity/Entity;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lTryEnd);
        il.add(fNew(new Object[]{FG, "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos"}, new Object[0]));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterTry));
        il.add(lCatch);
        il.add(fNew(new Object[]{FG, "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos"}, new Object[]{"java/util/ConcurrentModificationException"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lAfterTry);
        il.add(fNew(new Object[]{FG, "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos"}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lRet);
        il.add(fNew(new Object[]{FG}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        m.instructions.clear();
        m.instructions.add(il);
        m.tryCatchBlocks.clear();
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/util/ConcurrentModificationException"));
        m.localVariables = null;
        return 1;
    }

    // 2. ResonanceCrystalBlockEntity.tick: guard isLoaded before getBlockEntity + only setBlock when POWERED changes
    static int patchResonanceCrystal(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "tick", "()V");
        require(m != null, "ResonanceCrystalBlockEntity.tick missing");
        if (hasCall(m, "net/minecraft/world/level/Level", "isLoaded")) return 0;
        if (checkOnly) return 1;

        boolean didBe = false, didSet = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!didBe && n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("getBlockEntity")) {
                AbstractInsnNode posVar = prevReal(n);
                AbstractInsnNode lvlGet = prevReal(posVar);
                AbstractInsnNode aload0 = prevReal(lvlGet);
                LabelNode lNext = null;
                for (AbstractInsnNode s = n; s != null; s = s.getNext()) {
                    if (s instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO) { lNext = j.label; break; }
                }
                require(lNext != null && aload0 != null, "ResonanceCrystal getBlockEntity loop jump missing");
                LabelNode lOk = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, RC, "level", "Lnet/minecraft/world/level/Level;"));
                g.add(new VarInsnNode(Opcodes.ALOAD, ((VarInsnNode) posVar).var));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
                g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                g.add(new JumpInsnNode(Opcodes.GOTO, lNext));
                g.add(lOk);
                g.add(fNew(new Object[]{RC, Opcodes.INTEGER, "java/util/Iterator", "net/minecraft/core/BlockPos"}, new Object[0]));
                m.instructions.insertBefore(aload0, g);
                didBe = true;
            }
            if (!didSet && n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("setBlock")) {
                // Find the aload_0 starting `this.level.setBlock(...)` (preceded by frame/label 319)
                AbstractInsnNode start = n;
                for (int k = 0; k < 20 && start != null; k++) {
                    start = start.getPrevious();
                    if (start instanceof FrameNode) { start = start.getNext(); break; }
                }
                LabelNode lRet = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RC, "getBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
                g.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/Polarice3/Goety/common/blocks/ResonanceCrystalBlock",
                        "POWERED", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getValue",
                        "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
                g.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
                g.add(new VarInsnNode(Opcodes.ILOAD, 1));
                g.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lRet));
                m.instructions.insertBefore(start, g);
                AbstractInsnNode pop = nextReal(n);
                InsnList tail = new InsnList();
                tail.add(lRet);
                tail.add(fNew(new Object[]{RC, Opcodes.INTEGER}, new Object[0]));
                tail.add(new InsnNode(Opcodes.RETURN));
                m.instructions.insert(pop, tail);
                didSet = true;
            }
        }
        require(didBe && didSet, "ResonanceCrystal patch sites missing be=" + didBe + " set=" + didSet);
        return 1;
    }

    // 3. BrewGas.isInSolid: replace betweenClosedStream with betweenClosed loop
    static int patchBrewGas(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "isInSolid", "()Z");
        require(m != null, "BrewGas.isInSolid missing");
        if (!hasCall(m, "net/minecraft/core/BlockPos", "betweenClosedStream")) return 0;
        if (checkOnly) return 1;
        MethodNode lam = findMethod(cn, "lambda$isInSolid$0", "(Lnet/minecraft/world/phys/AABB;Lnet/minecraft/core/BlockPos;)Z");
        require(lam != null, "BrewGas lambda$isInSolid$0 missing");

        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/BlockPos") && mi.name.equals("betweenClosedStream")) {
                AbstractInsnNode i1 = nextReal(n); // aload_0
                AbstractInsnNode i2 = i1 != null ? nextReal(i1) : null; // aload_2
                AbstractInsnNode i3 = i2 != null ? nextReal(i2) : null; // indy
                AbstractInsnNode i4 = i3 != null ? nextReal(i3) : null; // anyMatch
                require(i4 instanceof MethodInsnNode m4 && m4.name.equals("anyMatch"), "BrewGas anyMatch missing");
                LabelNode lLoop = new LabelNode();
                LabelNode lFalse = new LabelNode();
                InsnList rep = new InsnList();
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "betweenClosed",
                        "(Lnet/minecraft/world/phys/AABB;)Ljava/lang/Iterable;", false));
                rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
                rep.add(new VarInsnNode(Opcodes.ASTORE, 3));
                rep.add(lLoop);
                rep.add(fNew(new Object[]{BG, Opcodes.FLOAT, "net/minecraft/world/phys/AABB", "java/util/Iterator"}, new Object[0]));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                rep.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                rep.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
                rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BG, "lambda$isInSolid$0",
                        "(Lnet/minecraft/world/phys/AABB;Lnet/minecraft/core/BlockPos;)Z", false));
                rep.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
                rep.add(new InsnNode(Opcodes.ICONST_1));
                rep.add(new InsnNode(Opcodes.IRETURN));
                rep.add(lFalse);
                rep.add(fNew(new Object[]{BG, Opcodes.FLOAT, "net/minecraft/world/phys/AABB", "java/util/Iterator"}, new Object[0]));
                rep.add(new InsnNode(Opcodes.ICONST_0));
                m.instructions.insertBefore(n, rep);
                for (AbstractInsnNode rm : new AbstractInsnNode[]{n, i1, i2, i3, i4}) m.instructions.remove(rm);
                return 1;
            }
            n = next;
        }
        require(false, "BrewGas betweenClosedStream not replaced");
        return 2;
    }

    // 4. IlluminateSpell: move duration% check BEFORE volume scan + zero-stream MutableBlockPos + cached Direction[]
    static int patchIlluminate(ClassNode cn, boolean checkOnly) {
        MethodNode use = findMethod(cn, "useSpell",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;ILcom/Polarice3/Goety/common/magic/SpellStat;)V");
        MethodNode place = findMethod(cn, "tryToPlaceGlowLight",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/server/level/ServerLevel;)Z");
        require(use != null && place != null, "IlluminateSpell methods missing");
        if (!hasCall(use, "net/minecraft/core/BlockPos", "betweenClosedStream") && hasField(cn, "OALGO$DIRS")) return 0;
        if (checkOnly) return 1;

        if (!hasField(cn, "OALGO$DIRS")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    "OALGO$DIRS", "[Lnet/minecraft/core/Direction;", null, null));
            MethodNode cl = ensureClinit(cn);
            InsnList init = new InsnList();
            init.add(new InsnNode(Opcodes.ICONST_5));
            init.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/core/Direction"));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new InsnNode(Opcodes.ICONST_0));
            init.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction", "DOWN", "Lnet/minecraft/core/Direction;"));
            init.add(new InsnNode(Opcodes.AASTORE));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new InsnNode(Opcodes.ICONST_1));
            init.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction", "NORTH", "Lnet/minecraft/core/Direction;"));
            init.add(new InsnNode(Opcodes.AASTORE));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new InsnNode(Opcodes.ICONST_2));
            init.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction", "SOUTH", "Lnet/minecraft/core/Direction;"));
            init.add(new InsnNode(Opcodes.AASTORE));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new InsnNode(Opcodes.ICONST_3));
            init.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction", "WEST", "Lnet/minecraft/core/Direction;"));
            init.add(new InsnNode(Opcodes.AASTORE));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new InsnNode(Opcodes.ICONST_4));
            init.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction", "EAST", "Lnet/minecraft/core/Direction;"));
            init.add(new InsnNode(Opcodes.AASTORE));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, ILLUM, "OALGO$DIRS", "[Lnet/minecraft/core/Direction;"));
            cl.instructions.insert(init);
        }

        // Replace useSpell cleanly
        InsnList ul = new InsnList();
        LabelNode lRet = new LabelNode();
        LabelNode lRadDone = new LabelNode();
        LabelNode lFound = new LabelNode();
        LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
        LabelNode lNextZ = new LabelNode(), lNextY = new LabelNode(), lNextX = new LabelNode();
        ul.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ul.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/Polarice3/Goety/config/SpellConfig", "IlluminateChargeUp",
                "Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;"));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue", "get", "()Ljava/lang/Object;", false));
        ul.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        ul.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lRet));
        // Duration check FIRST before radius/volume math!
        ul.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ul.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/Polarice3/Goety/config/SpellConfig", "IlluminateDuration",
                "Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;"));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue", "get", "()Ljava/lang/Object;", false));
        ul.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        ul.add(new InsnNode(Opcodes.IREM));
        ul.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/Polarice3/Goety/common/magic/SpellStat", "getRadius", "()D", false));
        ul.add(new VarInsnNode(Opcodes.DSTORE, 6));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ul.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/Polarice3/Goety/utils/WandUtil", "enchantedFocus",
                "(Lnet/minecraft/world/entity/LivingEntity;)Z", false));
        ul.add(new JumpInsnNode(Opcodes.IFEQ, lRadDone));
        ul.add(new VarInsnNode(Opcodes.DLOAD, 6));
        ul.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/Polarice3/Goety/common/enchantments/ModEnchantments", "RADIUS",
                "Lnet/minecraft/resources/ResourceKey;"));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ul.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/Polarice3/Goety/utils/WandUtil", "getLevels",
                "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/world/entity/LivingEntity;)I", false));
        ul.add(new InsnNode(Opcodes.I2D));
        ul.add(new LdcInsnNode(2.0d));
        ul.add(new InsnNode(Opcodes.DDIV));
        ul.add(new InsnNode(Opcodes.DMUL));
        ul.add(new VarInsnNode(Opcodes.DSTORE, 6));
        ul.add(lRadDone);
        Object[] baseL = new Object[]{ILLUM, "net/minecraft/server/level/ServerLevel", "net/minecraft/world/entity/LivingEntity",
                "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "com/Polarice3/Goety/common/magic/SpellStat", Opcodes.DOUBLE};
        ul.add(fNew(baseL, new Object[0]));
        ul.add(new VarInsnNode(Opcodes.DLOAD, 6));
        ul.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        ul.add(new VarInsnNode(Opcodes.ISTORE, 8)); // r
        ul.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        ul.add(new VarInsnNode(Opcodes.ASTORE, 9));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        ul.add(new VarInsnNode(Opcodes.ISTORE, 10));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        ul.add(new VarInsnNode(Opcodes.ISTORE, 11));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        ul.add(new VarInsnNode(Opcodes.ISTORE, 12));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ul.add(new InsnNode(Opcodes.ICONST_2));
        ul.add(new InsnNode(Opcodes.IDIV));
        ul.add(new VarInsnNode(Opcodes.ISTORE, 13)); // ry
        ul.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        ul.add(new InsnNode(Opcodes.DUP));
        ul.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        ul.add(new VarInsnNode(Opcodes.ASTORE, 14));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ul.add(new InsnNode(Opcodes.INEG));
        ul.add(new VarInsnNode(Opcodes.ISTORE, 15)); // dx
        Object[] scanL = new Object[]{ILLUM, "net/minecraft/server/level/ServerLevel", "net/minecraft/world/entity/LivingEntity",
                "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "com/Polarice3/Goety/common/magic/SpellStat", Opcodes.DOUBLE,
                Opcodes.INTEGER, "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        ul.add(lX);
        ul.add(fNew(new Object[]{ILLUM, "net/minecraft/server/level/ServerLevel", "net/minecraft/world/entity/LivingEntity",
                "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "com/Polarice3/Goety/common/magic/SpellStat", Opcodes.DOUBLE,
                Opcodes.INTEGER, "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER}, new Object[0]));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 15));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ul.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lRet));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ul.add(new InsnNode(Opcodes.INEG));
        ul.add(new VarInsnNode(Opcodes.ISTORE, 16)); // dy
        ul.add(lY);
        ul.add(fNew(new Object[]{ILLUM, "net/minecraft/server/level/ServerLevel", "net/minecraft/world/entity/LivingEntity",
                "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "com/Polarice3/Goety/common/magic/SpellStat", Opcodes.DOUBLE,
                Opcodes.INTEGER, "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 16));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ul.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextX));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ul.add(new InsnNode(Opcodes.INEG));
        ul.add(new VarInsnNode(Opcodes.ISTORE, 17)); // dz
        ul.add(lZ);
        ul.add(fNew(scanL, new Object[0]));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 17));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ul.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextY));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 14));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 10));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 15));
        ul.add(new InsnNode(Opcodes.IADD));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 11));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 16));
        ul.add(new InsnNode(Opcodes.IADD));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 12));
        ul.add(new VarInsnNode(Opcodes.ILOAD, 17));
        ul.add(new InsnNode(Opcodes.IADD));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "set",
                "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        ul.add(new InsnNode(Opcodes.POP));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 14));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isLoaded",
                "(Lnet/minecraft/core/BlockPos;)Z", false));
        ul.add(new JumpInsnNode(Opcodes.IFEQ, lNextZ));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 14));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ILLUM, "tryToPlaceAtPos",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/core/BlockPos;)Z", false));
        ul.add(new JumpInsnNode(Opcodes.IFNE, lFound));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 14));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ILLUM, "replaceSoulLight",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/server/level/ServerLevel;)Z", false));
        ul.add(new JumpInsnNode(Opcodes.IFNE, lFound));
        ul.add(lNextZ);
        ul.add(fNew(scanL, new Object[0]));
        ul.add(new IincInsnNode(17, 1));
        ul.add(new JumpInsnNode(Opcodes.GOTO, lZ));
        ul.add(lNextY);
        ul.add(fNew(scanL, new Object[0]));
        ul.add(new IincInsnNode(16, 1));
        ul.add(new JumpInsnNode(Opcodes.GOTO, lY));
        ul.add(lNextX);
        ul.add(fNew(new Object[]{ILLUM, "net/minecraft/server/level/ServerLevel", "net/minecraft/world/entity/LivingEntity",
                "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "com/Polarice3/Goety/common/magic/SpellStat", Opcodes.DOUBLE,
                Opcodes.INTEGER, "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER}, new Object[0]));
        ul.add(new IincInsnNode(15, 1));
        ul.add(new JumpInsnNode(Opcodes.GOTO, lX));
        ul.add(lFound);
        ul.add(fNew(scanL, new Object[0]));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ul.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/Polarice3/Goety/client/particles/ModParticleTypes", "GLOW_EFFECT",
                "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder", "get", "()Ljava/lang/Object;", false));
        ul.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/particles/ParticleOptions"));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ul.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/Polarice3/Goety/utils/ServerParticleUtil", "addParticlesAroundMiddleSelf",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/particles/ParticleOptions;Lnet/minecraft/world/entity/Entity;)V", false));
        ul.add(lRet);
        ul.add(fNew(new Object[]{ILLUM, "net/minecraft/server/level/ServerLevel", "net/minecraft/world/entity/LivingEntity",
                "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "com/Polarice3/Goety/common/magic/SpellStat"}, new Object[0]));
        ul.add(new InsnNode(Opcodes.RETURN));
        use.instructions.clear();
        use.instructions.add(ul);
        use.tryCatchBlocks.clear();
        use.localVariables = null;

        // Replace tryToPlaceGlowLight with OALGO$DIRS indexed loop (zero ArrayList alloc)
        InsnList pl = new InsnList();
        LabelNode pLoop = new LabelNode(), pNext = new LabelNode(), pRet0 = new LabelNode();
        pl.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/Polarice3/Goety/common/blocks/ModBlocks", "GLOW_LIGHT_BLOCK",
                "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder", "get", "()Ljava/lang/Object;", false));
        pl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState",
                "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        pl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "canSurvive",
                "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;)Z", false));
        pl.add(new JumpInsnNode(Opcodes.IFEQ, pRet0));
        pl.add(new InsnNode(Opcodes.ICONST_0));
        pl.add(new VarInsnNode(Opcodes.ISTORE, 4));
        Object[] pLoc = new Object[]{ILLUM, "net/minecraft/core/BlockPos", "net/minecraft/server/level/ServerLevel",
                "net/minecraft/world/level/block/state/BlockState", Opcodes.INTEGER};
        pl.add(pLoop);
        pl.add(fNew(pLoc, new Object[0]));
        pl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        pl.add(new InsnNode(Opcodes.ICONST_5));
        pl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, pRet0));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pl.add(new FieldInsnNode(Opcodes.GETSTATIC, ILLUM, "OALGO$DIRS", "[Lnet/minecraft/core/Direction;"));
        pl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        pl.add(new InsnNode(Opcodes.AALOAD));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "relative",
                "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos;", false));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBlockState",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        pl.add(new VarInsnNode(Opcodes.ASTORE, 5));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "isAir", "()Z", false));
        pl.add(new JumpInsnNode(Opcodes.IFNE, pNext));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/shapes/CollisionContext", "empty",
                "()Lnet/minecraft/world/phys/shapes/CollisionContext;", true));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isUnobstructed",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Z", false));
        pl.add(new JumpInsnNode(Opcodes.IFEQ, pNext));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pl.add(new InsnNode(Opcodes.ICONST_3));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "setBlock",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z", false));
        pl.add(new JumpInsnNode(Opcodes.IFEQ, pNext));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pl.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/Polarice3/Goety/client/particles/ModParticleTypes", "GLOW_EFFECT",
                "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder", "get", "()Ljava/lang/Object;", false));
        pl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/particles/SimpleParticleType"));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        pl.add(new InsnNode(Opcodes.I2D));
        pl.add(new LdcInsnNode(0.5d));
        pl.add(new InsnNode(Opcodes.DADD));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        pl.add(new InsnNode(Opcodes.I2D));
        pl.add(new LdcInsnNode(0.5d));
        pl.add(new InsnNode(Opcodes.DADD));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        pl.add(new InsnNode(Opcodes.I2D));
        pl.add(new LdcInsnNode(0.5d));
        pl.add(new InsnNode(Opcodes.DADD));
        pl.add(new InsnNode(Opcodes.ICONST_1));
        pl.add(new InsnNode(Opcodes.DCONST_0));
        pl.add(new InsnNode(Opcodes.DCONST_0));
        pl.add(new InsnNode(Opcodes.DCONST_0));
        pl.add(new InsnNode(Opcodes.DCONST_0));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "sendParticles",
                "(Lnet/minecraft/core/particles/ParticleOptions;DDDIDDDD)I", false));
        pl.add(new InsnNode(Opcodes.POP));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pl.add(new InsnNode(Opcodes.ACONST_NULL));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pl.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/Polarice3/Goety/utils/GoetyNbtHelper", "EMPTY_SOUND", "Lnet/minecraft/sounds/SoundEvent;"));
        pl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/sounds/SoundSource", "BLOCKS", "Lnet/minecraft/sounds/SoundSource;"));
        pl.add(new InsnNode(Opcodes.FCONST_1));
        pl.add(new LdcInsnNode(0.8f));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "playSound",
                "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/core/BlockPos;Lnet/minecraft/sounds/SoundEvent;Lnet/minecraft/sounds/SoundSource;FF)V", false));
        pl.add(new InsnNode(Opcodes.ICONST_1));
        pl.add(new InsnNode(Opcodes.IRETURN));
        pl.add(pNext);
        pl.add(fNew(pLoc, new Object[0]));
        pl.add(new IincInsnNode(4, 1));
        pl.add(new JumpInsnNode(Opcodes.GOTO, pLoop));
        pl.add(pRet0);
        pl.add(fNew(new Object[]{ILLUM, "net/minecraft/core/BlockPos", "net/minecraft/server/level/ServerLevel",
                "net/minecraft/world/level/block/state/BlockState"}, new Object[0]));
        pl.add(new InsnNode(Opcodes.ICONST_0));
        pl.add(new InsnNode(Opcodes.IRETURN));
        place.instructions.clear();
        place.instructions.add(pl);
        place.tryCatchBlocks.clear();
        place.localVariables = null;
        return 1;
    }

    // 5. SpiderMotherDenBlockEntity.tick: fixed loop count + getDimensions().makeBoundingBox + single entity create
    static int patchSpiderDen(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "tick", "()V");
        require(m != null, "SpiderMotherDenBlockEntity.tick missing");
        if (hasCall(m, "net/minecraft/world/entity/EntityDimensions", "makeBoundingBox")) {
            // Also repair #3965 ABI mismatch: getGameRule(ServerLevel,GameRule,Z)Z -> (Level,GameRule,Object)Object
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.owner.equals("com/Polarice3/Goety/utils/GoetyNbtHelper")
                        && mi.name.equals("getGameRule")
                        && mi.desc.equals("(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/gamerules/GameRule;Z)Z")) {
                    if (checkOnly) return 1;
                    m.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
                    mi.desc = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/gamerules/GameRule;Ljava/lang/Object;)Ljava/lang/Object;";
                    InsnList unbox = new InsnList();
                    unbox.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
                    unbox.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
                    m.instructions.insert(mi, unbox);
                    return 1;
                }
            }
            return 0;
        }
        if (checkOnly) return 1;

        InsnList il = new InsnList();
        LabelNode lRet = new LabelNode();
        LabelNode lDelay = new LabelNode();
        LabelNode lDec = new LabelNode();
        LabelNode lCheckRule = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lCave = new LabelNode();
        LabelNode lCreateDone = new LabelNode();
        LabelNode lNotNull = new LabelNode();
        LabelNode lNotMob = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SMD, "isNearPlayer", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "spawnDelay", "I"));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lDec));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SMD, "delay", "(Lnet/minecraft/world/level/Level;)V", false));
        il.add(lDec);
        il.add(fNew(new Object[]{SMD, "net/minecraft/world/level/Level", "net/minecraft/server/level/ServerLevel"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "spawnDelay", "I"));
        il.add(new JumpInsnNode(Opcodes.IFLE, lCheckRule));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "spawnDelay", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, SMD, "spawnDelay", "I"));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lCheckRule);
        il.add(fNew(new Object[]{SMD, "net/minecraft/world/level/Level", "net/minecraft/server/level/ServerLevel"}, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // flag
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/gamerules/GameRules", "SPAWN_MOBS",
                "Lnet/minecraft/world/level/gamerules/GameRule;"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/Polarice3/Goety/utils/GoetyNbtHelper", "getGameRule",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/gamerules/GameRule;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        // Roll count ONCE
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // count
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // i
        Object[] loopL = new Object[]{SMD, "net/minecraft/world/level/Level", "net/minecraft/server/level/ServerLevel",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lLoop);
        il.add(fNew(loopL, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterLoop));
        // d0, d1, d2
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextDouble", "()D", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextDouble", "()D", true));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new LdcInsnNode(4.0d));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new LdcInsnNode(0.5d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.DSTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextDouble", "()D", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextDouble", "()D", true));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new LdcInsnNode(4.0d));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new LdcInsnNode(0.5d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 10));
        // noCollision(EntityTypes.SPIDER.getDimensions().makeBoundingBox(d0, d1, d2))
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntityTypes", "SPIDER", "Lnet/minecraft/world/entity/EntityType;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/EntityType", "getDimensions",
                "()Lnet/minecraft/world/entity/EntityDimensions;", false));
        il.add(new VarInsnNode(Opcodes.DLOAD, 6));
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new VarInsnNode(Opcodes.DLOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/EntityDimensions", "makeBoundingBox",
                "(DDD)Lnet/minecraft/world/phys/AABB;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "noCollision",
                "(Lnet/minecraft/world/phys/AABB;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new VarInsnNode(Opcodes.DLOAD, 6));
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new VarInsnNode(Opcodes.DLOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "containing",
                "(DDD)Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntityTypes", "SPIDER", "Lnet/minecraft/world/entity/EntityType;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntitySpawnReason", "SPAWNER", "Lnet/minecraft/world/entity/EntitySpawnReason;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/entity/SpawnPlacements", "checkSpawnRules",
                "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/world/entity/EntitySpawnReason;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        // Roll Spider vs CaveSpider ONCE before calling .create()
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCave));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntityTypes", "SPIDER", "Lnet/minecraft/world/entity/EntityType;"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCreateDone));
        il.add(lCave);
        il.add(fNew(new Object[]{SMD, "net/minecraft/world/level/Level", "net/minecraft/server/level/ServerLevel",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                "net/minecraft/core/BlockPos"}, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntityTypes", "CAVE_SPIDER", "Lnet/minecraft/world/entity/EntityType;"));
        il.add(lCreateDone);
        il.add(fNew(new Object[]{SMD, "net/minecraft/world/level/Level", "net/minecraft/server/level/ServerLevel",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                "net/minecraft/core/BlockPos"}, new Object[]{"net/minecraft/world/entity/EntityType"}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntitySpawnReason", "SPAWNER", "Lnet/minecraft/world/entity/EntitySpawnReason;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/EntityType", "create",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/EntitySpawnReason;)Lnet/minecraft/world/entity/Entity;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SMD, "delay", "(Lnet/minecraft/world/level/Level;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lNotNull);
        il.add(fNew(new Object[]{SMD, "net/minecraft/world/level/Level", "net/minecraft/server/level/ServerLevel",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                "net/minecraft/core/BlockPos", "net/minecraft/world/entity/Entity"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/AABB"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/AABB", "<init>", "(DDDDDD)V", false));
        il.add(new LdcInsnNode(4.0d));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(D)Lnet/minecraft/world/phys/AABB;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntitiesOfClass",
                "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lDelay));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SMD, "delay", "(Lnet/minecraft/world/level/Level;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lDelay);
        il.add(fNew(new Object[]{SMD, "net/minecraft/world/level/Level", "net/minecraft/server/level/ServerLevel",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                "net/minecraft/core/BlockPos", "net/minecraft/world/entity/Entity"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextFloat", "()F", true));
        il.add(new LdcInsnNode(360.0f));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "snapTo", "(DDDFF)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/Mob"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotMob));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Mob"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/Polarice3/Goety/utils/GoetyNbtHelper", "getCurrentDifficultyAt",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/DifficultyInstance;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntitySpawnReason", "SPAWNER", "Lnet/minecraft/world/entity/EntitySpawnReason;"));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/event/EventHooks", "finalizeMobSpawn",
                "(Lnet/minecraft/world/entity/Mob;Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/world/DifficultyInstance;Lnet/minecraft/world/entity/EntitySpawnReason;Lnet/minecraft/world/entity/SpawnGroupData;)Lnet/minecraft/world/entity/SpawnGroupData;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "spawnAnim", "()V", false));
        il.add(lNotMob);
        il.add(fNew(new Object[]{SMD, "net/minecraft/world/level/Level", "net/minecraft/server/level/ServerLevel",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                "net/minecraft/core/BlockPos", "net/minecraft/world/entity/Entity"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "tryAddFreshEntityWithPassengers",
                "(Lnet/minecraft/world/entity/Entity;)Z", false));
        LabelNode lAdded = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, lAdded));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SMD, "delay", "(Lnet/minecraft/world/level/Level;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lAdded);
        il.add(fNew(new Object[]{SMD, "net/minecraft/world/level/Level", "net/minecraft/server/level/ServerLevel",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                "net/minecraft/core/BlockPos", "net/minecraft/world/entity/Entity"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 2004));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SMD, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "levelEvent",
                "(ILnet/minecraft/core/BlockPos;I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/gameevent/GameEvent", "ENTITY_PLACE",
                "Lnet/minecraft/core/Holder$Reference;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "gameEvent",
                "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/core/Holder;Lnet/minecraft/core/BlockPos;)V", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lNext);
        il.add(fNew(loopL, new Object[0]));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lAfterLoop);
        il.add(fNew(loopL, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SMD, "delay", "(Lnet/minecraft/world/level/Level;)V", false));
        il.add(lRet);
        il.add(fNew(new Object[]{SMD}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        m.instructions.clear();
        m.instructions.add(il);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        return 1;
    }

    // 6. RitualChecker.checkBlocks(boolean): MutableBlockPos + isLoaded + early return
    static int patchRitualChecker(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "checkBlocks", "(Z)Z");
        require(m != null, "RitualChecker.checkBlocks missing");
        if (hasCall(m, "net/minecraft/world/level/Level", "isLoaded")) return 0;
        if (checkOnly) return 1;
        InsnList il = new InsnList();
        LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
        LabelNode lNextZ = new LabelNode(), lNextY = new LabelNode(), lNextX = new LabelNode();
        LabelNode lBlock = new LabelNode(), lDone = new LabelNode(), lHit = new LabelNode();
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2)); // count
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "initialPos", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "initialPos", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "initialPos", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "xRange", "I"));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        Object[] l7 = new Object[]{RIT_CHK, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER};
        Object[] l8 = new Object[]{RIT_CHK, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] l9 = new Object[]{RIT_CHK, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lX);
        il.add(fNew(l7, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "xRange", "I"));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "yRange", "I"));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(lY);
        il.add(fNew(l8, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "yRange", "I"));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextX));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "zRange", "I"));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(lZ);
        il.add(fNew(l9, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "zRange", "I"));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextY));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "set",
                "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextZ));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBlock));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockEntity",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RIT_CHK, "isCorrectBlockEntity",
                "(Lnet/minecraft/world/level/block/entity/BlockEntity;Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lHit));
        il.add(new JumpInsnNode(Opcodes.GOTO, lNextZ));
        il.add(lBlock);
        il.add(fNew(l9, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RIT_CHK, "isCorrectBlock",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextZ));
        il.add(lHit);
        il.add(fNew(l9, new Object[0]));
        il.add(new IincInsnNode(2, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "totalCount", "I"));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNextZ));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lNextZ);
        il.add(fNew(l9, new Object[0]));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lZ));
        il.add(lNextY);
        il.add(fNew(l9, new Object[0]));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lY));
        il.add(lNextX);
        il.add(fNew(l8, new Object[0]));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lX));
        il.add(lDone);
        il.add(fNew(l7, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RIT_CHK, "totalCount", "I"));
        LabelNode lRet1 = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lRet1);
        il.add(fNew(l7, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.clear();
        m.instructions.add(il);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        return 1;
    }

    // 7. VoidVaultSharedData.updateConnectedPlayers
    static int patchVoidVault(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "updateConnectedPlayers",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lcom/Polarice3/Goety/common/blocks/entities/void_vault/VoidVaultServerData;Lcom/Polarice3/Goety/common/blocks/entities/void_vault/VoidVaultConfig;D)V");
        require(m != null, "VoidVaultSharedData.updateConnectedPlayers missing");
        if (!hasCall(m, "java/util/List", "stream")) return 0;
        if (checkOnly) return 1;
        InsnList il = new InsnList();
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode(), lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/Polarice3/Goety/common/blocks/entities/void_vault/VoidVaultConfig", "playerDetector",
                "()Lcom/Polarice3/Goety/utils/PlayerDetector;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/Polarice3/Goety/common/blocks/entities/void_vault/VoidVaultConfig", "entitySelector",
                "()Lcom/Polarice3/Goety/utils/PlayerDetector$EntitySelector;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.DLOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/Polarice3/Goety/utils/PlayerDetector", "detect",
                "(Lnet/minecraft/server/level/ServerLevel;Lcom/Polarice3/Goety/utils/PlayerDetector$EntitySelector;Lnet/minecraft/core/BlockPos;DZ)Ljava/util/List;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new TypeInsnNode(Opcodes.NEW, "it/unimi/dsi/fastutil/objects/ObjectLinkedOpenHashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "it/unimi/dsi/fastutil/objects/ObjectLinkedOpenHashSet", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        Object[] loc = new Object[]{VV, "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos",
                "com/Polarice3/Goety/common/blocks/entities/void_vault/VoidVaultServerData",
                "com/Polarice3/Goety/common/blocks/entities/void_vault/VoidVaultConfig", Opcodes.DOUBLE,
                "java/util/List", "it/unimi/dsi/fastutil/objects/ObjectLinkedOpenHashSet", Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lLoop);
        il.add(fNew(loc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/UUID"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/Polarice3/Goety/common/blocks/entities/void_vault/VoidVaultServerData",
                "getRewardedPlayers", "()Ljava/util/Set;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/objects/ObjectLinkedOpenHashSet", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lNext);
        il.add(fNew(loc, new Object[0]));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(fNew(loc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VV, "connectedPlayers", "Ljava/util/Set;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "equals", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, VV, "connectedPlayers", "Ljava/util/Set;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VV, "markDirty", "()V", false));
        il.add(lRet);
        il.add(fNew(loc, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        m.instructions.clear();
        m.instructions.add(il);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        return 1;
    }

    // 8. GraveSoilBlock.randomTick: replace stream().map(Weighted::value).toList() + random index
    static int patchGraveSoil(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "randomTick",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)V");
        require(m != null, "GraveSoilBlock.randomTick missing");
        if (!hasCall(m, "java/util/List", "stream")) return 0;
        if (checkOnly) return 1;
        addPickWeightedHelper(cn);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/util/random/WeightedList") && mi.name.equals("unwrap")) {
                // Sequence: aload 5; unwrap; stream; indy; map; toList; astore 6; aload 6; aload 2; getRandom; aload 6; size; nextInt; get; checkcast SpawnerData
                AbstractInsnNode cur = n;
                AbstractInsnNode target = null;
                List<AbstractInsnNode> rm = new ArrayList<>();
                rm.add(n);
                for (int k = 0; k < 13; k++) {
                    cur = nextReal(cur);
                    require(cur != null, "GraveSoilBlock sequence truncated");
                    if (k < 12) rm.add(cur);
                    else target = cur;
                }
                require(target instanceof TypeInsnNode t && t.getOpcode() == Opcodes.CHECKCAST
                        && t.desc.equals("net/minecraft/world/level/biome/MobSpawnSettings$SpawnerData"),
                        "GraveSoilBlock expected checkcast SpawnerData");
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getRandom",
                        "()Lnet/minecraft/util/RandomSource;", false));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GS, "oalgo$pickSpawner",
                        "(Lnet/minecraft/util/random/WeightedList;Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/level/biome/MobSpawnSettings$SpawnerData;", false));
                m.instructions.insertBefore(n, rep);
                for (AbstractInsnNode x : rm) m.instructions.remove(x);
                m.instructions.remove(target);
                return 1;
            }
        }
        require(false, "GraveSoilBlock unwrap missing");
        return 2;
    }

    // 9. CorruptedBeamRenderer: reuse static scratch Vector3f + 4 Vector4f in drawBeam & drawClosingBeam
    static int patchBeamRenderer(ClassNode cn, boolean checkOnly) {
        MethodNode db = findMethod(cn, "drawBeam",
                "(Lcom/mojang/blaze3d/vertex/VertexConsumer;Lorg/joml/Matrix4f;Lorg/joml/Matrix3f;FDDDFF)V");
        MethodNode dcb = findMethod(cn, "drawClosingBeam",
                "(Lcom/mojang/blaze3d/vertex/VertexConsumer;Lorg/joml/Matrix4f;Lorg/joml/Matrix3f;FDDDFF)V");
        require(db != null && dcb != null, "CorruptedBeamRenderer methods missing");
        if (hasField(cn, "OALGO$V1")) return 0;
        if (checkOnly) return 1;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "OALGO$N", "Lorg/joml/Vector3f;", null, null));
        for (int k = 1; k <= 4; k++) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "OALGO$V" + k, "Lorg/joml/Vector4f;", null, null));
        }
        MethodNode cl = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector3f"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector3f", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, BEAM, "OALGO$N", "Lorg/joml/Vector3f;"));
        for (int k = 1; k <= 4; k++) {
            init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector4f"));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector4f", "<init>", "()V", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, BEAM, "OALGO$V" + k, "Lorg/joml/Vector4f;"));
        }
        cl.instructions.insert(init);

        for (MethodNode mn : new MethodNode[]{db, dcb}) {
            java.util.List<TypeInsnNode> jomlNews = new java.util.ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW
                        && (t.desc.equals("org/joml/Vector3f") || t.desc.equals("org/joml/Vector4f"))) {
                    jomlNews.add(t);
                }
            }
            int vIdx = 0;
            int replaced = 0;
            for (TypeInsnNode t : jomlNews) {
                AbstractInsnNode dup = nextReal(t);
                require(dup != null && dup.getOpcode() == Opcodes.DUP, "CorruptedBeamRenderer#" + mn.name + " missing DUP");
                AbstractInsnNode startSearch = dup.getNext();
                if (t.desc.equals("org/joml/Vector3f")) {
                    mn.instructions.insertBefore(t, new FieldInsnNode(Opcodes.GETSTATIC, BEAM, "OALGO$N", "Lorg/joml/Vector3f;"));
                    mn.instructions.remove(t);
                    mn.instructions.remove(dup);
                    for (AbstractInsnNode s = startSearch; s != null; s = s.getNext()) {
                        if (s instanceof MethodInsnNode mi && mi.owner.equals("org/joml/Vector3f") && mi.name.equals("<init>") && mi.desc.equals("(FFF)V")) {
                            mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                            mi.name = "set";
                            mi.desc = "(FFF)Lorg/joml/Vector3f;";
                            replaced++;
                            break;
                        }
                    }
                } else {
                    String f = "OALGO$V" + ((vIdx % 4) + 1);
                    vIdx++;
                    mn.instructions.insertBefore(t, new FieldInsnNode(Opcodes.GETSTATIC, BEAM, f, "Lorg/joml/Vector4f;"));
                    mn.instructions.remove(t);
                    mn.instructions.remove(dup);
                    for (AbstractInsnNode s = startSearch; s != null; s = s.getNext()) {
                        if (s instanceof MethodInsnNode mi && mi.owner.equals("org/joml/Vector4f") && mi.name.equals("<init>") && mi.desc.equals("(FFFF)V")) {
                            mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                            mi.name = "set";
                            mi.desc = "(FFFF)Lorg/joml/Vector4f;";
                            replaced++;
                            break;
                        }
                    }
                }
            }
            require(replaced == 17, "CorruptedBeamRenderer#" + mn.name + " expected 17 JOML replacements, got " + replaced);
        }
        return 1;
    }

    // 10. ApostleRenderer.render: reuse static Random(432L)
    static int patchApostleRenderer(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "render",
                "(Lcom/Polarice3/Goety/common/entities/boss/Apostle;FFLcom/mojang/blaze3d/vertex/PoseStack;Lcom/Polarice3/Goety/client/render/GoetyBufferSource;I)V");
        require(m != null, "ApostleRenderer.render missing");
        if (hasField(cn, "OALGO$DEATH_RAND")) return 0;
        if (checkOnly) return 1;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "OALGO$DEATH_RAND", "Ljava/util/Random;", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, "java/util/Random"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/Random", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, APOSTLE, "OALGO$DEATH_RAND", "Ljava/util/Random;"));
        cl.instructions.insert(init);

        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals("java/util/Random")) {
                AbstractInsnNode dup = nextReal(n);
                AbstractInsnNode ldc = nextReal(dup);
                AbstractInsnNode ctor = nextReal(ldc);
                require(ctor instanceof MethodInsnNode ci && ci.owner.equals("java/util/Random") && ci.name.equals("<init>"),
                        "ApostleRenderer Random ctor missing");
                InsnList rep = new InsnList();
                rep.add(new FieldInsnNode(Opcodes.GETSTATIC, APOSTLE, "OALGO$DEATH_RAND", "Ljava/util/Random;"));
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new LdcInsnNode(432L));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Random", "setSeed", "(J)V", false));
                m.instructions.insertBefore(n, rep);
                m.instructions.remove(n);
                m.instructions.remove(dup);
                m.instructions.remove(ldc);
                m.instructions.remove(ctor);
                return 1;
            }
        }
        require(false, "ApostleRenderer new Random(432L) missing");
        return 2;
    }

    // 11. SoulLeaderParticle & SoulLeaderCCParticle: reuse static thread-local-free scratch pool in render/renderTrail/renderLeader
    static int patchSoulLeader(ClassNode cn, boolean checkOnly) {
        MethodNode r = findMethod(cn, "render", "(Lcom/mojang/blaze3d/vertex/VertexConsumer;Lnet/minecraft/client/Camera;F)V");
        MethodNode rt = findMethod(cn, "renderTrail", "(Lcom/mojang/blaze3d/vertex/VertexConsumer;Lnet/minecraft/client/Camera;Lnet/minecraft/world/phys/Vec3;Lorg/joml/Vector3f;ZF)V");
        MethodNode rl = findMethod(cn, "renderLeader", "(Lcom/mojang/blaze3d/vertex/VertexConsumer;Lnet/minecraft/client/Camera;Lorg/joml/Vector3f;)V");
        require(r != null && rt != null && rl != null, cn.name + " render methods missing");
        if (hasField(cn, "OALGO$PTS")) {
            // Also repair v1 renderTrail lRet frame bug (11 locals with INT at slot 10 vs [F from uLoc/sLoc)
            AbstractInsnNode lastRet = null;
            for (AbstractInsnNode s = rt.instructions.getFirst(); s != null; s = s.getNext()) {
                if (s.getOpcode() == Opcodes.RETURN) lastRet = s;
            }
            if (lastRet != null) {
                for (AbstractInsnNode s = lastRet.getPrevious(); s != null; s = s.getPrevious()) {
                    if (s instanceof FrameNode fn) {
                        if (fn.local != null && fn.local.size() > 10) {
                            if (checkOnly) return 1;
                            fn.local = new ArrayList<>(fn.local.subList(0, 10));
                            return 1;
                        }
                        break;
                    }
                    if (!(s instanceof LabelNode || s instanceof LineNumberNode)) break;
                }
            }
            return 0;
        }
        if (checkOnly) return 1;

        String owner = cn.name;
        boolean isCC = owner.equals(SLCCP);
        // Add pooled static scratch fields (single MC render thread)
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "OALGO$PTS", "[Lorg/joml/Vector3f;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "OALGO$SIDES", "[Lorg/joml/Vector3f;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "OALGO$AGES", "[F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "OALGO$U", "[F", null, null));
        for (int k = 0; k < 8; k++) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "OALGO$T" + k, "Lorg/joml/Vector3f;", null, null));
        }

        MethodNode cl = ensureClinit(cn);
        InsnList init = new InsnList();
        LabelNode iLoop = new LabelNode(), iDone = new LabelNode();
        init.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        init.add(new TypeInsnNode(Opcodes.ANEWARRAY, "org/joml/Vector3f"));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "OALGO$PTS", "[Lorg/joml/Vector3f;"));
        init.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        init.add(new TypeInsnNode(Opcodes.ANEWARRAY, "org/joml/Vector3f"));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "OALGO$SIDES", "[Lorg/joml/Vector3f;"));
        init.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        init.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_FLOAT));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "OALGO$AGES", "[F"));
        init.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        init.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_FLOAT));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "OALGO$U", "[F"));
        init.add(new InsnNode(Opcodes.ICONST_0));
        init.add(new VarInsnNode(Opcodes.ISTORE, 0));
        init.add(iLoop);
        init.add(fNew(new Object[]{Opcodes.INTEGER}, new Object[0]));
        init.add(new VarInsnNode(Opcodes.ILOAD, 0));
        init.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        init.add(new JumpInsnNode(Opcodes.IF_ICMPGE, iDone));
        init.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$PTS", "[Lorg/joml/Vector3f;"));
        init.add(new VarInsnNode(Opcodes.ILOAD, 0));
        init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector3f"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector3f", "<init>", "()V", false));
        init.add(new InsnNode(Opcodes.AASTORE));
        init.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$SIDES", "[Lorg/joml/Vector3f;"));
        init.add(new VarInsnNode(Opcodes.ILOAD, 0));
        init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector3f"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector3f", "<init>", "()V", false));
        init.add(new InsnNode(Opcodes.AASTORE));
        init.add(new IincInsnNode(0, 1));
        init.add(new JumpInsnNode(Opcodes.GOTO, iLoop));
        init.add(iDone);
        init.add(fNew(new Object[]{Opcodes.INTEGER}, new Object[0]));
        for (int k = 0; k < 8; k++) {
            init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector3f"));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector3f", "<init>", "()V", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "OALGO$T" + k, "Lorg/joml/Vector3f;"));
        }
        // Append init right before original RETURN (no frame conflict with existing <clinit>!)
        // Actually insert BEFORE first instruction so `locals=[int]` doesn't collide; wait: restore top frame at iDone -> insert at end of <clinit> instead!
        AbstractInsnNode lastRet = null;
        for (AbstractInsnNode s = cl.instructions.getFirst(); s != null; s = s.getNext()) {
            if (s.getOpcode() == Opcodes.RETURN) lastRet = s;
        }
        require(lastRet != null, owner + " <clinit> missing RETURN");
        cl.instructions.insertBefore(lastRet, init);

        // Replace `new Vector3f(x, y, z)` in render() with OALGO$T0.set(x, y, z)
        for (AbstractInsnNode n = r.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals("org/joml/Vector3f")) {
                AbstractInsnNode dup = nextReal(n);
                r.instructions.insertBefore(n, new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$T0", "Lorg/joml/Vector3f;"));
                r.instructions.remove(n);
                r.instructions.remove(dup);
                for (AbstractInsnNode s = r.instructions.getFirst(); s != null; s = s.getNext()) {
                    if (s instanceof MethodInsnNode mi && mi.owner.equals("org/joml/Vector3f") && mi.name.equals("<init>") && mi.desc.equals("(FFF)V")) {
                        mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                        mi.name = "set";
                        mi.desc = "(FFF)Lorg/joml/Vector3f;";
                        break;
                    }
                }
                break;
            }
        }

        // Replace renderTrail cleanly with ZERO allocations (reusing OALGO$PTS, OALGO$AGES, OALGO$U, OALGO$SIDES, OALGO$T1..T7)
        InsnList tl = new InsnList();
        LabelNode lAliveEnd = new LabelNode(), lH = new LabelNode(), lHNext = new LabelNode(), lHDone = new LabelNode();
        LabelNode lNoInterp = new LabelNode(), lRet = new LabelNode();
        LabelNode lULoop = new LabelNode(), lUDone = new LabelNode(), lNorm = new LabelNode(), lNormDone = new LabelNode();
        LabelNode lSLoop = new LabelNode(), lSCheckPrev = new LabelNode(), lSCam = new LabelNode(), lSSet = new LabelNode(), lSDone = new LabelNode();
        LabelNode lQLoop = new LabelNode(), lQNext = new LabelNode(), lQCol = new LabelNode();
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$PTS", "[Lorg/joml/Vector3f;"));
        tl.add(new VarInsnNode(Opcodes.ASTORE, 7)); // pts
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$AGES", "[F"));
        tl.add(new VarInsnNode(Opcodes.ASTORE, 8)); // ages
        tl.add(new InsnNode(Opcodes.ICONST_0));
        tl.add(new VarInsnNode(Opcodes.ISTORE, 9)); // n
        tl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        tl.add(new JumpInsnNode(Opcodes.IFEQ, lAliveEnd));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new InsnNode(Opcodes.ICONST_0));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new InsnNode(Opcodes.POP));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        tl.add(new InsnNode(Opcodes.ICONST_0));
        tl.add(new InsnNode(Opcodes.FCONST_0));
        tl.add(new InsnNode(Opcodes.FASTORE));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new VarInsnNode(Opcodes.ISTORE, 9));
        tl.add(lAliveEnd);
        Object[] hLoc = new Object[]{owner, "com/mojang/blaze3d/vertex/VertexConsumer", "net/minecraft/client/Camera",
                "net/minecraft/world/phys/Vec3", "org/joml/Vector3f", Opcodes.INTEGER, Opcodes.FLOAT,
                "[Lorg/joml/Vector3f;", "[F", Opcodes.INTEGER, Opcodes.INTEGER};
        tl.add(fNew(new Object[]{owner, "com/mojang/blaze3d/vertex/VertexConsumer", "net/minecraft/client/Camera",
                "net/minecraft/world/phys/Vec3", "org/joml/Vector3f", Opcodes.INTEGER, Opcodes.FLOAT,
                "[Lorg/joml/Vector3f;", "[F", Opcodes.INTEGER}, new Object[0]));
        tl.add(new InsnNode(Opcodes.ICONST_0));
        tl.add(new VarInsnNode(Opcodes.ISTORE, 10)); // k
        tl.add(lH);
        tl.add(fNew(hLoc, new Object[0]));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 10));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tl.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "hCount", "I"));
        tl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lHDone));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        tl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lHDone));
        tl.add(new VarInsnNode(Opcodes.FLOAD, 6));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tl.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "hT", "[F"));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 10));
        tl.add(new InsnNode(Opcodes.FALOAD));
        tl.add(new InsnNode(Opcodes.FSUB));
        tl.add(new VarInsnNode(Opcodes.FSTORE, 11)); // a
        tl.add(new VarInsnNode(Opcodes.FLOAD, 11));
        tl.add(new InsnNode(Opcodes.FCONST_0));
        tl.add(new InsnNode(Opcodes.FCMPG));
        LabelNode lKeepAge = new LabelNode();
        tl.add(new JumpInsnNode(Opcodes.IFGT, lKeepAge));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        tl.add(new JumpInsnNode(Opcodes.IFNE, lHNext));
        tl.add(lKeepAge);
        Object[] hLoc12 = new Object[]{owner, "com/mojang/blaze3d/vertex/VertexConsumer", "net/minecraft/client/Camera",
                "net/minecraft/world/phys/Vec3", "org/joml/Vector3f", Opcodes.INTEGER, Opcodes.FLOAT,
                "[Lorg/joml/Vector3f;", "[F", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT};
        tl.add(fNew(hLoc12, new Object[0]));
        // p = OALGO$T1.set(...)
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$T1", "Lorg/joml/Vector3f;"));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tl.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "hX", "[D"));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 10));
        tl.add(new InsnNode(Opcodes.DALOAD));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
        tl.add(new InsnNode(Opcodes.DSUB));
        tl.add(new InsnNode(Opcodes.D2F));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tl.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "hY", "[D"));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 10));
        tl.add(new InsnNode(Opcodes.DALOAD));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
        tl.add(new InsnNode(Opcodes.DSUB));
        tl.add(new InsnNode(Opcodes.D2F));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tl.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "hZ", "[D"));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 10));
        tl.add(new InsnNode(Opcodes.DALOAD));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
        tl.add(new InsnNode(Opcodes.DSUB));
        tl.add(new InsnNode(Opcodes.D2F));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(FFF)Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ASTORE, 12)); // p
        tl.add(new VarInsnNode(Opcodes.FLOAD, 11));
        tl.add(new LdcInsnNode(8.0f));
        tl.add(new InsnNode(Opcodes.FCMPL));
        tl.add(new JumpInsnNode(Opcodes.IFLT, lNoInterp));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new JumpInsnNode(Opcodes.IFLE, lHDone));
        tl.add(new LdcInsnNode(8.0f));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.ISUB));
        tl.add(new InsnNode(Opcodes.FALOAD));
        tl.add(new InsnNode(Opcodes.FSUB));
        tl.add(new VarInsnNode(Opcodes.FLOAD, 11));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.ISUB));
        tl.add(new InsnNode(Opcodes.FALOAD));
        tl.add(new InsnNode(Opcodes.FSUB));
        tl.add(new LdcInsnNode(1.0e-4f));
        tl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
        tl.add(new InsnNode(Opcodes.FDIV));
        tl.add(new InsnNode(Opcodes.FCONST_0));
        tl.add(new InsnNode(Opcodes.FCONST_1));
        tl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(FFF)F", false));
        tl.add(new VarInsnNode(Opcodes.FSTORE, 13)); // t
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.ISUB));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 12));
        tl.add(new VarInsnNode(Opcodes.FLOAD, 13));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "lerp", "(Lorg/joml/Vector3fc;F)Lorg/joml/Vector3f;", false));
        tl.add(new InsnNode(Opcodes.POP));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new LdcInsnNode(8.0f));
        tl.add(new InsnNode(Opcodes.FASTORE));
        tl.add(new IincInsnNode(9, 1));
        tl.add(new JumpInsnNode(Opcodes.GOTO, lHDone));
        tl.add(lNoInterp);
        tl.add(fNew(new Object[]{owner, "com/mojang/blaze3d/vertex/VertexConsumer", "net/minecraft/client/Camera",
                "net/minecraft/world/phys/Vec3", "org/joml/Vector3f", Opcodes.INTEGER, Opcodes.FLOAT,
                "[Lorg/joml/Vector3f;", "[F", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT, "org/joml/Vector3f"}, new Object[0]));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 12));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new InsnNode(Opcodes.POP));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new VarInsnNode(Opcodes.FLOAD, 11));
        tl.add(new InsnNode(Opcodes.FCONST_0));
        tl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
        tl.add(new InsnNode(Opcodes.FASTORE));
        tl.add(new IincInsnNode(9, 1));
        tl.add(lHNext);
        tl.add(fNew(hLoc, new Object[0]));
        tl.add(new IincInsnNode(10, 1));
        tl.add(new JumpInsnNode(Opcodes.GOTO, lH));
        tl.add(lHDone);
        tl.add(fNew(hLoc, new Object[0]));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new InsnNode(Opcodes.ICONST_2));
        tl.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lRet));
        // u[] loop
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$U", "[F"));
        tl.add(new VarInsnNode(Opcodes.ASTORE, 10)); // u
        tl.add(new VarInsnNode(Opcodes.ALOAD, 10));
        tl.add(new InsnNode(Opcodes.ICONST_0));
        tl.add(new InsnNode(Opcodes.FCONST_0));
        tl.add(new InsnNode(Opcodes.FASTORE));
        tl.add(new InsnNode(Opcodes.FCONST_0));
        tl.add(new VarInsnNode(Opcodes.FSTORE, 11)); // total
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new VarInsnNode(Opcodes.ISTORE, 12)); // i
        Object[] uLoc = new Object[]{owner, "com/mojang/blaze3d/vertex/VertexConsumer", "net/minecraft/client/Camera",
                "net/minecraft/world/phys/Vec3", "org/joml/Vector3f", Opcodes.INTEGER, Opcodes.FLOAT,
                "[Lorg/joml/Vector3f;", "[F", Opcodes.INTEGER, "[F", Opcodes.FLOAT, Opcodes.INTEGER};
        tl.add(lULoop);
        tl.add(fNew(uLoc, new Object[0]));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lUDone));
        tl.add(new VarInsnNode(Opcodes.FLOAD, 11));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.ISUB));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "distance", "(Lorg/joml/Vector3fc;)F", false));
        tl.add(new InsnNode(Opcodes.FADD));
        tl.add(new VarInsnNode(Opcodes.FSTORE, 11));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 10));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new VarInsnNode(Opcodes.FLOAD, 11));
        tl.add(new InsnNode(Opcodes.FASTORE));
        tl.add(new IincInsnNode(12, 1));
        tl.add(new JumpInsnNode(Opcodes.GOTO, lULoop));
        tl.add(lUDone);
        tl.add(fNew(uLoc, new Object[0]));
        tl.add(new VarInsnNode(Opcodes.FLOAD, 11));
        tl.add(new LdcInsnNode(1.0e-4f));
        tl.add(new InsnNode(Opcodes.FCMPG));
        tl.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new VarInsnNode(Opcodes.ISTORE, 12));
        tl.add(lNorm);
        tl.add(fNew(uLoc, new Object[0]));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNormDone));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 10));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.DUP2));
        tl.add(new InsnNode(Opcodes.FALOAD));
        tl.add(new VarInsnNode(Opcodes.FLOAD, 11));
        tl.add(new InsnNode(Opcodes.FDIV));
        tl.add(new InsnNode(Opcodes.FASTORE));
        tl.add(new IincInsnNode(12, 1));
        tl.add(new JumpInsnNode(Opcodes.GOTO, lNorm));
        // sides[] loop
        tl.add(lNormDone);
        tl.add(fNew(uLoc, new Object[0]));
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$SIDES", "[Lorg/joml/Vector3f;"));
        tl.add(new VarInsnNode(Opcodes.ASTORE, 13)); // sides
        tl.add(new InsnNode(Opcodes.ICONST_0));
        tl.add(new VarInsnNode(Opcodes.ISTORE, 12));
        Object[] sLoc = new Object[]{owner, "com/mojang/blaze3d/vertex/VertexConsumer", "net/minecraft/client/Camera",
                "net/minecraft/world/phys/Vec3", "org/joml/Vector3f", Opcodes.INTEGER, Opcodes.FLOAT,
                "[Lorg/joml/Vector3f;", "[F", Opcodes.INTEGER, "[F", Opcodes.FLOAT, Opcodes.INTEGER, "[Lorg/joml/Vector3f;"};
        tl.add(lSLoop);
        tl.add(fNew(sLoc, new Object[0]));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSDone));
        // tangent = T1.set(pts[max(i-1,0)]).sub(pts[min(i+1,n-1)])
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$T1", "Lorg/joml/Vector3f;"));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.ISUB));
        tl.add(new InsnNode(Opcodes.ICONST_0));
        tl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.IADD));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.ISUB));
        tl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "sub", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        // side = tangent.cross(T2.set(pts[i]).negate(), sides[i])
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$T2", "Lorg/joml/Vector3f;"));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "negate", "()Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 13));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "cross", "(Lorg/joml/Vector3fc;Lorg/joml/Vector3f;)Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ASTORE, 14)); // side == sides[i]
        tl.add(new VarInsnNode(Opcodes.ALOAD, 14));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "lengthSquared", "()F", false));
        tl.add(new LdcInsnNode(1.0e-10f));
        tl.add(new InsnNode(Opcodes.FCMPG));
        tl.add(new JumpInsnNode(Opcodes.IFGE, lSSet));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new JumpInsnNode(Opcodes.IFLE, lSCam));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 14));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 13));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.ISUB));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new InsnNode(Opcodes.POP));
        tl.add(new JumpInsnNode(Opcodes.GOTO, lSSet));
        tl.add(lSCam);
        tl.add(fNew(new Object[]{owner, "com/mojang/blaze3d/vertex/VertexConsumer", "net/minecraft/client/Camera",
                "net/minecraft/world/phys/Vec3", "org/joml/Vector3f", Opcodes.INTEGER, Opcodes.FLOAT,
                "[Lorg/joml/Vector3f;", "[F", Opcodes.INTEGER, "[F", Opcodes.FLOAT, Opcodes.INTEGER, "[Lorg/joml/Vector3f;", "org/joml/Vector3f"}, new Object[0]));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 14));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Camera", "leftVector", "()Lorg/joml/Vector3fc;", false));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new InsnNode(Opcodes.POP));
        tl.add(lSSet);
        tl.add(fNew(new Object[]{owner, "com/mojang/blaze3d/vertex/VertexConsumer", "net/minecraft/client/Camera",
                "net/minecraft/world/phys/Vec3", "org/joml/Vector3f", Opcodes.INTEGER, Opcodes.FLOAT,
                "[Lorg/joml/Vector3f;", "[F", Opcodes.INTEGER, "[F", Opcodes.FLOAT, Opcodes.INTEGER, "[Lorg/joml/Vector3f;", "org/joml/Vector3f"}, new Object[0]));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 14));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "normalize", "()Lorg/joml/Vector3f;", false));
        tl.add(new LdcInsnNode(0.15f));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "mul", "(F)Lorg/joml/Vector3f;", false));
        tl.add(new InsnNode(Opcodes.POP));
        tl.add(new IincInsnNode(12, 1));
        tl.add(new JumpInsnNode(Opcodes.GOTO, lSLoop));
        // Quad emission loop using OALGO$T1..T4
        tl.add(lSDone);
        tl.add(fNew(sLoc, new Object[0]));
        tl.add(new InsnNode(Opcodes.ICONST_0));
        tl.add(new VarInsnNode(Opcodes.ISTORE, 12));
        tl.add(lQLoop);
        tl.add(fNew(sLoc, new Object[0]));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.ISUB));
        tl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        if (isCC) {
            tl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            tl.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "hue", "[F"));
        } else {
            tl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            tl.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "necro", "Z"));
            LabelNode lNotNecro = new LabelNode();
            tl.add(new JumpInsnNode(Opcodes.IFEQ, lNotNecro));
            tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "NECRO_TRAIL_RGB", "[F"));
            tl.add(new JumpInsnNode(Opcodes.GOTO, lQCol));
            tl.add(lNotNecro);
            tl.add(fNew(sLoc, new Object[0]));
            tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "TRAIL_RGB", "[F"));
            tl.add(lQCol);
            tl.add(fNew(sLoc, new Object[]{"[F"}));
        }
        tl.add(new VarInsnNode(Opcodes.ASTORE, 14)); // trail
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.IADD));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "distanceSquared", "(Lorg/joml/Vector3fc;)F", false));
        tl.add(new LdcInsnNode(1.0e-8f));
        tl.add(new InsnNode(Opcodes.FCMPG));
        tl.add(new JumpInsnNode(Opcodes.IFLT, lQNext));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        // p0 = T1.set(pts[i]).add(sides[i])
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$T1", "Lorg/joml/Vector3f;"));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 13));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "add", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 10));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.FALOAD));
        tl.add(new InsnNode(Opcodes.FCONST_0));
        // p1 = T2.set(pts[i+1]).add(sides[i+1])
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$T2", "Lorg/joml/Vector3f;"));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.IADD));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 13));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.IADD));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "add", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 10));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.IADD));
        tl.add(new InsnNode(Opcodes.FALOAD));
        tl.add(new InsnNode(Opcodes.FCONST_0));
        // p2 = T3.set(pts[i+1]).sub(sides[i+1])
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$T3", "Lorg/joml/Vector3f;"));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.IADD));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 13));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.IADD));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "sub", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 10));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.IADD));
        tl.add(new InsnNode(Opcodes.FALOAD));
        tl.add(new InsnNode(Opcodes.FCONST_1));
        // p3 = T4.set(pts[i]).sub(sides[i])
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO$T4", "Lorg/joml/Vector3f;"));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 13));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.AALOAD));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "sub", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 10));
        tl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tl.add(new InsnNode(Opcodes.FALOAD));
        tl.add(new InsnNode(Opcodes.FCONST_1));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 14));
        tl.add(new InsnNode(Opcodes.ICONST_0));
        tl.add(new InsnNode(Opcodes.FALOAD));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 14));
        tl.add(new InsnNode(Opcodes.ICONST_1));
        tl.add(new InsnNode(Opcodes.FALOAD));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 14));
        tl.add(new InsnNode(Opcodes.ICONST_2));
        tl.add(new InsnNode(Opcodes.FALOAD));
        tl.add(new InsnNode(Opcodes.FCONST_1));
        tl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "quad",
                "(Lcom/mojang/blaze3d/vertex/VertexConsumer;ILorg/joml/Vector3f;FFLorg/joml/Vector3f;FFLorg/joml/Vector3f;FFLorg/joml/Vector3f;FFFFFF)V", false));
        tl.add(lQNext);
        tl.add(fNew(sLoc, new Object[0]));
        tl.add(new IincInsnNode(12, 1));
        tl.add(new JumpInsnNode(Opcodes.GOTO, lQLoop));
        tl.add(lRet);
        tl.add(fNew(Arrays.copyOf(hLoc, 10), new Object[0]));
        tl.add(new InsnNode(Opcodes.RETURN));
        rt.instructions.clear();
        rt.instructions.add(tl);
        rt.tryCatchBlocks.clear();
        rt.localVariables = null;

        // Replace `new Vector3f` allocations in renderLeader with OALGO$T1..T7 reuse
        String[] leaderPool = {"OALGO$T1", "OALGO$T2", "OALGO$T3", "OALGO$T4", "OALGO$T5", "OALGO$T6", "OALGO$T7", "OALGO$T1", "OALGO$T2", "OALGO$T3"};
        int lp = 0;
        java.util.List<TypeInsnNode> vecNews = new java.util.ArrayList<>();
        for (AbstractInsnNode n = rl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals("org/joml/Vector3f")) {
                vecNews.add(t);
            }
        }
        require(vecNews.size() == 10, owner + " renderLeader expected 10 Vector3f allocs, got " + vecNews.size());
        for (TypeInsnNode n : vecNews) {
            AbstractInsnNode dup = nextReal(n);
            require(dup != null && dup.getOpcode() == Opcodes.DUP, owner + " renderLeader Vector3f DUP missing");
            String fld = leaderPool[lp++ % leaderPool.length];
            // Walk forward to matching `<init>` at depth 0
            MethodInsnNode ctor = null;
            for (AbstractInsnNode s = dup.getNext(); s != null; s = s.getNext()) {
                if (s instanceof MethodInsnNode mi && mi.owner.equals("org/joml/Vector3f") && mi.name.equals("<init>")) { ctor = mi; break; }
            }
            require(ctor != null, owner + " renderLeader Vector3f ctor missing");
            rl.instructions.insertBefore(n, new FieldInsnNode(Opcodes.GETSTATIC, owner, fld, "Lorg/joml/Vector3f;"));
            rl.instructions.remove(n);
            rl.instructions.remove(dup);
            if (ctor.desc.equals("()V")) {
                rl.instructions.remove(ctor);
            } else {
                ctor.setOpcode(Opcodes.INVOKEVIRTUAL);
                ctor.name = "set";
                ctor.desc = ctor.desc.replace("Lorg/joml/Vector3f;)V", "Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;")
                        .replace(")V", ")Lorg/joml/Vector3f;");
            }
        }
        return 1;
    }

    // 12. PatchouliLoaded.getBookStack: cache API instance + getBookStack Method once
    static int patchPatchouliLoaded(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "getBookStack", "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/world/item/ItemStack;");
        require(m != null, "PatchouliLoaded.getBookStack missing");
        if (hasField(cn, "OALGO$INIT")) return 0;
        if (checkOnly) return 1;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "OALGO$INIT", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "OALGO$API", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "OALGO$METHOD", "Ljava/lang/reflect/Method;", null, null));

        InsnList il = new InsnList();
        LabelNode lEmpty = new LabelNode(), lInvoke = new LabelNode(), lTryStart = new LabelNode(), lTryEnd = new LabelNode(), lCatch = new LabelNode(), lRetEmpty = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PATCH_L, "PATCHOULI", "L" + PATCH_L + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PATCH_L, "isLoaded", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetEmpty));
        il.add(lTryStart);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PATCH_L, "OALGO$INIT", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lInvoke));
        il.add(new LdcInsnNode("vazkii.patchouli.api.PatchouliAPI"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("get"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, PATCH_L, "OALGO$API", "Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("getBookStack"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new LdcInsnNode(Type.getType("Lnet/minecraft/resources/Identifier;")));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, PATCH_L, "OALGO$METHOD", "Ljava/lang/reflect/Method;"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, PATCH_L, "OALGO$INIT", "Z"));
        il.add(lInvoke);
        il.add(fNew(new Object[]{"net/minecraft/resources/Identifier"}, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PATCH_L, "OALGO$METHOD", "Ljava/lang/reflect/Method;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PATCH_L, "OALGO$API", "Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/ItemStack"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lEmpty);
        il.add(fNew(new Object[]{"net/minecraft/resources/Identifier"}, new Object[0]));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lRetEmpty));
        il.add(lCatch);
        il.add(fNew(new Object[]{"net/minecraft/resources/Identifier"}, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, PATCH_L, "OALGO$INIT", "Z"));
        il.add(lRetEmpty);
        il.add(fNew(new Object[]{"net/minecraft/resources/Identifier"}, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
        il.add(new InsnNode(Opcodes.ARETURN));
        m.instructions.clear();
        m.instructions.add(il);
        m.tryCatchBlocks.clear();
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
        m.localVariables = null;
        return 1;
    }

    // 13. GoetyRenderLayer.submit: fix missing GoetyRenderState.partialTick:F -> Mth.frac(state.ageInTicks)
    static int patchGoetyRenderLayer(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "submit",
                "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILcom/Polarice3/Goety/client/render/GoetyRenderState;FF)V");
        require(m != null, "GoetyRenderLayer.submit missing");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals("com/Polarice3/Goety/client/render/GoetyRenderState")
                    && fi.name.equals("partialTick")
                    && fi.desc.equals("F")) {
                if (checkOnly) return 1;
                fi.name = "ageInTicks";
                m.instructions.insert(fi, new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "frac", "(F)F", false));
                return 1;
            }
        }
        return 0;
    }

    // 14. ClientEvents: guard boolean ModConfigSpec$ConfigValue.get() reads against unloaded configs (e.g. onSetupCamera)
    static int patchClientEventsConfig(ClassNode cn, boolean checkOnly) {
        String hDesc = "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;Lnet/neoforged/neoforge/common/ModConfigSpec;)Z";
        if (hasMethod(cn, "oalgo$safeBool", hDesc)) return 0;
        if (checkOnly) return 1;

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$safeBool", hDesc, null, null);
        InsnList hl = new InsnList();
        LabelNode lTryStart = new LabelNode(), lTryEnd = new LabelNode(), lCatch = new LabelNode(), lFalse = new LabelNode();
        Object[] argsLoc = new Object[]{
                "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue",
                "net/neoforged/neoforge/common/ModConfigSpec"
        };
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        hl.add(lTryStart);
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue", "get", "()Ljava/lang/Object;", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/Boolean"));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lTryEnd));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        hl.add(new InsnNode(Opcodes.IRETURN));
        hl.add(lTryEnd);
        hl.add(fNew(new Object[]{argsLoc[0], argsLoc[1], "java/lang/Object"}, new Object[0]));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lFalse));
        hl.add(lCatch);
        hl.add(fNew(argsLoc, new Object[]{"java/lang/IllegalStateException"}));
        hl.add(new InsnNode(Opcodes.POP));
        hl.add(lFalse);
        hl.add(fNew(argsLoc, new Object[0]));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(hl);
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/IllegalStateException"));
        cn.methods.add(h);

        int patched = 0;
        boolean sawCameraShake = false;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("oalgo$safeBool")) continue;
            List<AbstractInsnNode[]> hits = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && (fi.owner.equals("com/Polarice3/Goety/config/MainConfig")
                            || fi.owner.equals("com/Polarice3/Goety/config/ItemConfig")
                            || fi.owner.equals("com/Polarice3/Goety/config/SpellConfig"))
                        && fi.desc.equals("Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;")) {
                    AbstractInsnNode i1 = nextReal(fi);
                    AbstractInsnNode i2 = i1 != null ? nextReal(i1) : null;
                    AbstractInsnNode i3 = i2 != null ? nextReal(i2) : null;
                    if (i1 instanceof MethodInsnNode m1 && m1.owner.equals("net/neoforged/neoforge/common/ModConfigSpec$ConfigValue") && m1.name.equals("get")
                            && i2 instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.CHECKCAST && t2.desc.equals("java/lang/Boolean")
                            && i3 instanceof MethodInsnNode m3 && m3.owner.equals("java/lang/Boolean") && m3.name.equals("booleanValue")) {
                        hits.add(new AbstractInsnNode[]{fi, i1, i2, i3});
                        if (mn.name.equals("onSetupCamera") && fi.name.equals("CameraShake")) sawCameraShake = true;
                    }
                }
            }
            for (AbstractInsnNode[] hit : hits) {
                FieldInsnNode fi = (FieldInsnNode) hit[0];
                InsnList rep = new InsnList();
                rep.add(new FieldInsnNode(Opcodes.GETSTATIC, fi.owner, "SPEC", "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_EV, "oalgo$safeBool", hDesc, false));
                mn.instructions.insert(fi, rep);
                mn.instructions.remove(hit[1]);
                mn.instructions.remove(hit[2]);
                mn.instructions.remove(hit[3]);
                patched++;
            }
        }
        require(sawCameraShake && patched >= 1, "ClientEvents.onSetupCamera MainConfig.CameraShake site missing");
        return 1;
    }

    static int patchEntry(String entry, byte[] bytes, boolean checkOnly, Map<String, byte[]> out) throws Exception {
        ClassNode cn = readClass(bytes);
        int rc = switch (cn.name) {
            case FG -> patchForbiddenGrass(cn, checkOnly);
            case RC -> patchResonanceCrystal(cn, checkOnly);
            case BG -> patchBrewGas(cn, checkOnly);
            case ILLUM -> patchIlluminate(cn, checkOnly);
            case SMD -> patchSpiderDen(cn, checkOnly);
            case RIT_CHK -> patchRitualChecker(cn, checkOnly);
            case VV -> patchVoidVault(cn, checkOnly);
            case GS -> patchGraveSoil(cn, checkOnly);
            case BEAM -> patchBeamRenderer(cn, checkOnly);
            case APOSTLE -> patchApostleRenderer(cn, checkOnly);
            case RENDER_LAYER -> patchGoetyRenderLayer(cn, checkOnly);
            case SLP, SLCCP -> patchSoulLeader(cn, checkOnly);
            case CLIENT_EV -> patchClientEventsConfig(cn, checkOnly);
            case PATCH_L -> patchPatchouliLoaded(cn, checkOnly);
            default -> throw new IllegalStateException("Unexpected class: " + cn.name);
        };
        if (rc == 1 && !checkOnly) out.put(entry, writeClass(cn));
        return rc;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        boolean checkOnly = mode.equals("check");
        int pending = 0, already = 0;
        Map<String, byte[]> out = new LinkedHashMap<>();
        for (Path p : Files.list(inDir).sorted().toList()) {
            if (!p.toString().endsWith(".class")) continue;
            byte[] data = Files.readAllBytes(p);
            String internal = new ClassReader(data).getClassName();
            int rc = patchEntry(internal + ".class", data, checkOnly, out);
            if (rc == 1) pending++;
            else if (rc == 0) already++;
            else require(false, "Unexpected rc=" + rc + " for " + internal);
        }
        if (!checkOnly) {
            Files.createDirectories(outDir);
            for (var e : out.entrySet()) {
                Files.write(outDir.resolve(e.getKey().replace('/', '_')), e.getValue());
            }
        }
        System.out.println("RESULT mode=" + mode + " pending=" + pending + " already=" + already + " written=" + out.size());
        if (checkOnly && pending > 0) System.exit(1);
    }
}
"""


def _compile_helper(work: Path, asm_cp: str) -> Path:
    src = work / "PatchGoetyPerf.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    cls_dir = work / "helper_cls"
    cls_dir.mkdir(exist_ok=True)
    javac = find_java_tool("javac")
    res = subprocess.run([javac, "-cp", asm_cp, "-d", str(cls_dir), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return cls_dir


def _run_helper(jar_path: Path, mode: str, work: Path) -> tuple[int, dict[str, bytes], str]:
    asm_jars = find_asm_paths()
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    cls_dir = _compile_helper(work, asm_cp)
    in_dir = work / "in_cls"
    out_dir = work / "out_cls"
    in_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry in TARGET_CLASSES:
            if entry not in zf.namelist():
                raise RuntimeError(f"PRECONDITION_FAIL: missing {entry} in {jar_path}")
            (in_dir / entry.replace("/", "_")).write_bytes(zf.read(entry))
    java = find_java_tool("java")
    res = subprocess.run(
        [java, "-cp", os.pathsep.join([str(cls_dir), asm_cp]), "PatchGoetyPerf", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    out_map: dict[str, bytes] = {}
    if mode == "apply" and res.returncode == 0:
        for entry in TARGET_CLASSES:
            fp = out_dir / entry.replace("/", "_")
            if fp.exists():
                out_map[entry] = fp.read_bytes()
    return res.returncode, out_map, (res.stdout + res.stderr).strip()


def check_jar(jar_path: Path) -> tuple[int, str]:
    with tempfile.TemporaryDirectory(prefix="goety_perf_chk_") as td:
        rc, _, msg = _run_helper(jar_path, "check", Path(td))
    return rc, msg


def apply_jar(jar_path: Path) -> tuple[int, str]:
    with tempfile.TemporaryDirectory(prefix="goety_perf_app_") as td:
        rc, replacements, msg = _run_helper(jar_path, "apply", Path(td))
    if rc != 0:
        return rc, msg
    if not replacements:
        return 0, f"ALREADY_PATCHED ({msg})"
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    else:
                        zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                        zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    return 0, f"PATCHED ({msg})"


def self_test(src_jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="goety_perf_st_") as td:
        t1 = Path(td) / "a.jar"
        t2 = Path(td) / "b.jar"
        shutil.copy2(src_jar, t1)
        shutil.copy2(src_jar, t2)
        rc0, m0 = check_jar(t1)
        rc1, m1 = apply_jar(t1)
        sha1 = sha256_file(t1)
        rcc, mc = check_jar(t1)
        rc2, m2 = apply_jar(t1)
        sha2 = sha256_file(t1)
        rcb, mb = apply_jar(t2)
        shab = sha256_file(t2)
        verify_zip_integrity(t1)
        idem = sha1 == sha2
        det = sha1 == shab
        neg = rc0 == 1
        print(f"SELF_TEST r0=({rc0}) {m0}")
        print(f"SELF_TEST r1=({rc1}) {m1}")
        print(f"SELF_TEST chk=({rcc}) {mc}")
        print(f"SELF_TEST r2=({rc2}) {m2}")
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip=None SHA256={sha1}")
        if not (rc1 == 0 and rcc == 0 and rc2 == 0 and rcb == 0 and idem and det):
            return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", type=Path)
    g.add_argument("--apply", type=Path)
    g.add_argument("--self-test", nargs="?", const=DEFAULT_JAR, type=Path)
    args = ap.parse_args()
    if args.check is not None:
        rc, msg = check_jar(args.check)
        print(msg)
        return rc
    if args.apply is not None:
        rc, msg = apply_jar(args.apply)
        print(msg)
        return rc
    return self_test(args.self_test)


if __name__ == "__main__":
    raise SystemExit(main())
