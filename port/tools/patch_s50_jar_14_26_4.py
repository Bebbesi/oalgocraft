#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bytecode patcher for Slice JAR-14
(Bosses & Megafauna: AlexsCaves, AlexsMobs, Cataclysm, IceAndFire, BOMD — MC 26.4 / Java 25).

Applies verified bug fixes, memory-leak fixes, unloaded-chunk sync-load guards,
and high-ROI Java 25 hot-path allocation fixes across all 5 suite JARs:

  1. AlexsCaves-Suite-26.4.jar (17 classes):
     - `ACBiomeRarity`: 16-slot 4x4 chunk-aligned ThreadLocal cache on
       `getRareBiomeInfoForQuad(long, int, int)` with config-reload generation counter
       in `init()` (eliminates ~98.96% of redundant per-Y-quart `SimplexNoise` +
       `VoronoiGenerator.get2` calls and `VoronoiInfo`/`Vec3` allocations during worldgen).
     - `FillBiomeAboveFeature#place` & `AbstractCaveGenerationStructurePiece#replaceBiomes`:
       Cache `LevelChunkSection.biomes` reflective `Field` in a `volatile` static field
       instead of calling `ObfuscationReflectionHelper.findField` + `setAccessible(true)`
       on every chunk section during worldgen.
     - `LuxtructosaurusEntity#aiStep`: Guard `Level.getBlockState` inside `BlockPos.betweenClosed`
       boss block-breaking loop with `Level.isLoaded(pos)` check.
     - `TephraEntity#tick` & `WaterBoltEntity#tick`: Replace
       `level.getBlockStates(aabb).noneMatch(BlockStateBase::isAir)` Stream pipeline with
       zero-alloc `MutableBlockPos` loop + `isLoaded` guard.
     - `CandicornEntity#touchingWall`, `SubterranodonEntity#isRiderInWall`,
       `GumWormEntity#isTouchingBedrock`, `GumWormEntity#isDigLogic`: Replace per-tick
       `BlockPos.betweenClosedStream(aabb).anyMatch(...)` Stream pipelines with zero-alloc
       `MutableBlockPos` loops + `isLoaded` guard.
     - `CitadelItemstackRenderer#submit`: Replace per-frame `new Random()` with
       `ThreadLocalRandom.current()`.
     - `FissurePrimalMagmaBlock#tick`, `MusselBlock#randomTick`, `SulfurBlock#randomTick`,
       `NuclearBombRenderer#lambda$renderTintedBlock$0`: Cache read-only `Direction.values()`
       and guard `FissurePrimalMagmaBlock#tick` `getBlockState` with `isLoaded`.
     - `citadel/client/gui/EntityLinkButton`, `alexscaves/client/ClientProxy`,
       `citadel/ClientProxy#onClientLogout`: Fix `ClientLevel`/`Entity` memory leaks across
       dimension changes and world logout (WeakReference level-sync in `EntityLinkButton` +
       clearing static client maps/level refs in `onClientLogout`).

  2. AlexsMobs-Suite-26.4.jar (19 classes):
     - `alexsmobs/citadel/client/gui/EntityLinkButton` & `AMItemstackRenderer`: Fix
       `ClientLevel`/`Entity` memory leaks across dimension changes and logout via
       `WeakReference<Level>` level-sync cleanup on `renderedEntites`.
     - `EntityWarpedMosco#tick`: Guard `Level.getBlockState` inside `BlockPos.betweenClosed`
       block-breaking loop with `Level.isLoaded(pos)` check.
     - `MantisShrimpAIBreakBlocks#resetTarget`: Replace 35,937-element
       `betweenClosedStream(a,b).map(BlockPos::immutable).collect(Collectors.toList())`
       with streaming `BlockPos.betweenClosed(a,b).iterator()`, materializing `.immutable()`
       only for matching blocks and guarding `isEmptyBlock` with `isLoaded`.
     - 7 projectile `tick()` methods (`EntityHemolymph`, `EntityIceShard`, `EntityMosquitoSpit`,
       `EntitySandShot`, `EntitySquidGrapple`, `EntityVineLasso`, `EntityVoidWormShot`):
       Replace `level.getBlockStates(aabb).noneMatch(BlockStateBase::isAir)` with zero-alloc
       `MutableBlockPos` loop + `isLoaded` guard.
     - 5 opaque-block checks (`EntityAnacondaPart`, `EntityCentipedeBody`, `EntityLaviathan`,
       `EntitySkreecher`, `EffectDebilitatingSting`) + `EntityUnderminer#isActuallyInAWall`:
       Replace per-tick `getBlockStates`/`betweenClosedStream` Stream pipelines with zero-alloc
       `MutableBlockPos` loops + `isLoaded` guard + lazy `VoxelShape` creation.
     - `EntityMungus#explode`: Replace `betweenClosedStream(a,b).forEach(...)` with
       `BlockPos.betweenClosed(a,b).forEach(...)` + `isLoaded` guard in `lambda$explode$0`.
     - `BlockEndPirateFlag#animateTick`: Use `RandomSource` directly instead of allocating
       `new java.util.Random(random.nextLong())` on every client `animateTick`.

  3. Cataclysm-Suite-26.4.jar (5 classes):
     - `Abyss_Blast_Entity#tick`, `Portal_Abyss_Blast_Entity#tick`,
       `Death_Laser_Beam_Entity#tick`, `Scylla_Entity#aiStep`: Guard `Level.getBlockState`
       in beam/boss loops with `Level.isLoaded(pos)` check.
     - `Octo_Ink_Entity#tick`: Replace `level.getBlockStates(aabb).noneMatch(BlockStateBase::isAir)`
       with zero-alloc `MutableBlockPos` loop + `isLoaded` guard.

  4. IceAndFire-Suite-26.4.jar (14 classes):
     - `PathNavigateDeathWormLand#isPositionClear`: Fix `MutableBlockPos` aliasing bug in
       `betweenClosedStream(a,b).collect(Collectors.toList())` (missing `.immutable()`, which
       checked only the final corner N times) by switching to `BlockPos.betweenClosed(a,b).iterator()`.
     - 9 WorldGen classes (`WorldGenCyclopsCave`, `WorldGenDragonRoosts`, `WorldGenHydraCave`,
       `WorldGenMyrmexDecoration`, `WorldGenMyrmexHive`, `WorldGenRoostBoulder`,
       `WorldGenRoostGoldPile`, `WorldGenRoostPile`, `WorldGenRoostSpike`): Replace all 19
       `betweenClosedStream(a,b).map(BlockPos::immutable).collect(Collectors.toSet()).iterator()`
       allocating 10k-50k `BlockPos` + `HashSet` nodes per feature with
       `BlockPos.betweenClosed(a,b).iterator()`; replace `new Random()` in
       `WorldGenDragonRoosts#place` with `ThreadLocalRandom.current()`; cache read-only
       `Direction.values()` in `WorldGenHydraCave#place`.
     - `EntityDragonBase#breakBlocks` & `IafDragonDestructionManager#{destroyAreaCharge,destroyBlocks}`:
       Replace `betweenClosedStream(...).forEach(...)` with `BlockPos.betweenClosed(...).forEach(...)`.
     - `LayerDragonBanner#{submit,postRender}`: Early-return when offhand is not a `BannerItem`
       (eliminating per-frame `poseParent` + `new IafBufferSource()` + `PoseStack` push/pop on
       bannerless dragons); replace `StreamSupport.stream(...).filter(...).findFirst().get()`
       (unchecked `Optional.get()`) with zero-alloc loop + null guard in `postRender`.
     - `TileEntityDragonforge#getRecipes`: Cache server-side `List<DragonForgeRecipe>` atomically
       via a single `volatile Object[2]` (`{WeakReference<RecipeManager>, List}`) instead of
       streaming all pack recipes on every hopper/pipe `canPlaceItem` check.

  5. BOMD-Suite-26.4.jar (3 classes):
     - `ObsidilithEntity#serverTick`: Replace `new java.util.Random()` with
       `ThreadLocalRandom.current()`.
     - `TargetSwitcher#trySwitchTarget`: Replace 3 nested Streams + `Collectors.groupingBy` +
       per-comparison `List.stream().mapToDouble().sum()` with a single zero-Stream loop.
     - `WeakHashPredicate#test`: Synchronize `test` and eliminate double `WeakHashMap` lookup.

Safety invariants:
  - Strictly `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (NEVER `COMPUTE_FRAMES`).
  - Explicit `F_FULL` `FrameNode`s on all synthesized branches/loops.
  - Every modified class verified with `CheckClassAdapter`, `BasicVerifier`, and duplicate
    `(name, desc)` member checks.
  - Strips `.SF/.RSA/.DSA/.EC` signatures and preserves `ZIP_STORED` for `META-INF/jarjar/*.jar`.
  - Exit codes: 0 = patched/clean, 1 = pending (--check), 2 = error.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

MARKER_BYTES = b"oalgo$s50Jar14"

SLICE_TARGETS: dict[str, list[str]] = {
    "AlexsCaves-Suite-26.4.jar": [
        "com/github/alexmodguy/alexscaves/server/level/biome/ACBiomeRarity.class",
        "com/github/alexmodguy/alexscaves/server/level/feature/FillBiomeAboveFeature.class",
        "com/github/alexmodguy/alexscaves/server/level/structure/piece/AbstractCaveGenerationStructurePiece.class",
        "com/github/alexmodguy/alexscaves/server/entity/living/LuxtructosaurusEntity.class",
        "com/github/alexmodguy/alexscaves/server/entity/item/TephraEntity.class",
        "com/github/alexmodguy/alexscaves/server/entity/item/WaterBoltEntity.class",
        "com/github/alexmodguy/alexscaves/server/entity/living/CandicornEntity.class",
        "com/github/alexmodguy/alexscaves/server/entity/living/SubterranodonEntity.class",
        "com/github/alexmodguy/alexscaves/server/entity/living/GumWormEntity.class",
        "com/github/alexthe666/citadel/client/CitadelItemstackRenderer.class",
        "com/github/alexmodguy/alexscaves/server/block/FissurePrimalMagmaBlock.class",
        "com/github/alexmodguy/alexscaves/server/block/MusselBlock.class",
        "com/github/alexmodguy/alexscaves/server/block/SulfurBlock.class",
        "com/github/alexmodguy/alexscaves/client/render/entity/NuclearBombRenderer.class",
        "com/github/alexthe666/citadel/client/gui/EntityLinkButton.class",
        "com/github/alexmodguy/alexscaves/client/ClientProxy.class",
        "com/github/alexthe666/citadel/ClientProxy.class",
    ],
    "AlexsMobs-Suite-26.4.jar": [
        "com/github/alexthe666/alexsmobs/citadel/client/gui/EntityLinkButton.class",
        "com/github/alexthe666/alexsmobs/client/render/AMItemstackRenderer.class",
        "com/github/alexthe666/alexsmobs/entity/EntityWarpedMosco.class",
        "com/github/alexthe666/alexsmobs/entity/ai/MantisShrimpAIBreakBlocks.class",
        "com/github/alexthe666/alexsmobs/entity/EntityHemolymph.class",
        "com/github/alexthe666/alexsmobs/entity/EntityIceShard.class",
        "com/github/alexthe666/alexsmobs/entity/EntityMosquitoSpit.class",
        "com/github/alexthe666/alexsmobs/entity/EntitySandShot.class",
        "com/github/alexthe666/alexsmobs/entity/EntitySquidGrapple.class",
        "com/github/alexthe666/alexsmobs/entity/EntityVineLasso.class",
        "com/github/alexthe666/alexsmobs/entity/EntityVoidWormShot.class",
        "com/github/alexthe666/alexsmobs/entity/EntityAnacondaPart.class",
        "com/github/alexthe666/alexsmobs/entity/EntityCentipedeBody.class",
        "com/github/alexthe666/alexsmobs/entity/EntityLaviathan.class",
        "com/github/alexthe666/alexsmobs/entity/EntitySkreecher.class",
        "com/github/alexthe666/alexsmobs/effect/EffectDebilitatingSting.class",
        "com/github/alexthe666/alexsmobs/entity/EntityUnderminer.class",
        "com/github/alexthe666/alexsmobs/entity/EntityMungus.class",
        "com/github/alexthe666/alexsmobs/block/BlockEndPirateFlag.class",
    ],
    "Cataclysm-Suite-26.4.jar": [
        "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Abyss_Blast_Entity.class",
        "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Portal_Abyss_Blast_Entity.class",
        "com/github/L_Ender/cataclysm/entity/projectile/Death_Laser_Beam_Entity.class",
        "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/IABossMonsters/Scylla/Scylla_Entity.class",
        "com/github/L_Ender/cataclysm/entity/projectile/Octo_Ink_Entity.class",
    ],
    "IceAndFire-Suite-26.4.jar": [
        "com/github/alexthe666/iceandfire/pathfinding/PathNavigateDeathWormLand.class",
        "com/github/alexthe666/iceandfire/world/gen/WorldGenCyclopsCave.class",
        "com/github/alexthe666/iceandfire/world/gen/WorldGenDragonRoosts.class",
        "com/github/alexthe666/iceandfire/world/gen/WorldGenHydraCave.class",
        "com/github/alexthe666/iceandfire/world/gen/WorldGenMyrmexDecoration.class",
        "com/github/alexthe666/iceandfire/world/gen/WorldGenMyrmexHive.class",
        "com/github/alexthe666/iceandfire/world/gen/WorldGenRoostBoulder.class",
        "com/github/alexthe666/iceandfire/world/gen/WorldGenRoostGoldPile.class",
        "com/github/alexthe666/iceandfire/world/gen/WorldGenRoostPile.class",
        "com/github/alexthe666/iceandfire/world/gen/WorldGenRoostSpike.class",
        "com/github/alexthe666/iceandfire/entity/EntityDragonBase.class",
        "com/github/alexthe666/iceandfire/entity/IafDragonDestructionManager.class",
        "com/github/alexthe666/iceandfire/client/render/entity/layer/LayerDragonBanner.class",
        "com/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforge.class",
    ],
    "BOMD-Suite-26.4.jar": [
        "com/cerbon/bosses_of_mass_destruction/entity/custom/obsidilith/ObsidilithEntity.class",
        "com/cerbon/bosses_of_mass_destruction/entity/ai/TargetSwitcher.class",
        "com/cerbon/cerbons_api/api/general/data/WeakHashPredicate.class",
    ],
}

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchS50Jar14 implements Opcodes {
    private static final String MARKER = "oalgo$s50Jar14";

    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String MUTABLE_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK_GETTER = "net/minecraft/world/level/BlockGetter";
    private static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String SHAPES = "net/minecraft/world/phys/shapes/Shapes";
    private static final String VOXEL_SHAPE = "net/minecraft/world/phys/shapes/VoxelShape";
    private static final String BOOLEAN_OP = "net/minecraft/world/phys/shapes/BooleanOp";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String MOB = "net/minecraft/world/entity/Mob";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String MTH = "net/minecraft/util/Mth";
    private static final String MINECRAFT = "net/minecraft/client/Minecraft";
    private static final String WEAK_REF = "java/lang/ref/WeakReference";
    private static final String THREAD_LOCAL = "java/lang/ThreadLocal";
    private static final String TLR = "java/util/concurrent/ThreadLocalRandom";
    private static final String STREAM = "java/util/stream/Stream";
    private static final String ITERABLE = "java/lang/Iterable";
    private static final String ITERATOR = "java/util/Iterator";
    private static final String COLLECTORS = "java/util/stream/Collectors";
    private static final String LIST = "java/util/List";
    private static final String SET = "java/util/Set";
    private static final String MAP = "java/util/Map";
    private static final String HASH_MAP = "java/util/HashMap";
    private static final String OBJECT = "java/lang/Object";
    private static final String FIELD = "java/lang/reflect/Field";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            throw new IllegalArgumentException("Usage: PatchS50Jar14 <jarName> <inDir> <outDir>");
        }
        String jarName = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        int count = 0;
        try (var stream = Files.walk(inDir)) {
            List<Path> files = stream.filter(Files::isRegularFile).sorted().toList();
            for (Path p : files) {
                String rel = inDir.relativize(p).toString().replace('\\', '/');
                if (!rel.endsWith(".class")) continue;
                byte[] raw = Files.readAllBytes(p);
                byte[] out = transform(jarName, rel, raw);
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, out);
                count++;
            }
        }
        System.out.println("JAVA_TRANSFORMED " + jarName + ": " + count + " classes");
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)
            ));
        }
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "#" + name + (desc == null ? "" : desc));
    }

    private static void verifyClassBytes(String label, byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), 0);

        Set<String> seenFields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!seenFields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!seenMethods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + m.name + m.desc);
            }
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(cn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "#" + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static byte[] writeAndVerify(ClassReader cr, ClassNode cn) {
        // HARD INVARIANT: COMPUTE_MAXS ONLY — NEVER COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(cn.name, out);
        return out;
    }

    private static byte[] transform(String jarName, String relPath, byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (hasField(cn, MARKER, "Z")) {
            return raw;
        }

        switch (jarName) {
            case "AlexsCaves-Suite-26.4.jar" -> transformAlexsCaves(cn);
            case "AlexsMobs-Suite-26.4.jar" -> transformAlexsMobs(cn);
            case "Cataclysm-Suite-26.4.jar" -> transformCataclysm(cn);
            case "IceAndFire-Suite-26.4.jar" -> transformIceAndFire(cn);
            case "BOMD-Suite-26.4.jar" -> transformBomd(cn);
            default -> throw new IllegalStateException("Unknown JAR: " + jarName);
        }

        addMarker(cn);
        return writeAndVerify(cr, cn);
    }

    // ==================== SHARED HELPER EMITTERS ====================

    private static void ensureGetBlockStateIfLoaded(ClassNode cn) {
        String name = "oalgo$getBlockStateIfLoaded";
        String desc = "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";
        if (hasMethod(cn, name, desc)) return;
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, name, desc, null, null);
        LabelNode unloaded = new LabelNode();
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, unloaded));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        mn.instructions.add(new InsnNode(ARETURN));
        mn.instructions.add(unloaded);
        mn.instructions.add(new FrameNode(F_FULL, 2, new Object[]{LEVEL, BLOCK_POS}, 0, new Object[]{}));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, BLOCKS, "AIR", "L" + BLOCK + ";"));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BLOCK_STATE + ";", false));
        mn.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mn);
    }

    private static int guardGetBlockStateCalls(ClassNode cn, MethodNode mn, boolean onlyAfterBetweenClosed) {
        int replaced = 0;
        boolean seenBetweenClosed = !onlyAfterBetweenClosed;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode min) {
                if (min.owner.equals(BLOCK_POS) && min.name.equals("betweenClosed")) {
                    seenBetweenClosed = true;
                } else if (seenBetweenClosed
                        && (min.owner.equals(LEVEL) || min.owner.equals(SERVER_LEVEL))
                        && min.name.equals("getBlockState")
                        && min.desc.equals("(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";")) {
                    ensureGetBlockStateIfLoaded(cn);
                    mn.instructions.set(min, new MethodInsnNode(
                        INVOKESTATIC, cn.name, "oalgo$getBlockStateIfLoaded",
                        "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false
                    ));
                    replaced++;
                }
            }
        }
        return replaced;
    }

    private static void ensureNoneAir(ClassNode cn) {
        String name = "oalgo$noneAir";
        String desc = "(L" + LEVEL + ";L" + AABB + ";)Z";
        if (hasMethod(cn, name, desc)) return;
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, name, desc, null, null);
        // locals: 0=Level, 1=AABB, 2=minX, 3=minY, 4=minZ, 5=maxX, 6=maxY, 7=maxZ, 8=mpos, 9=x, 10=y, 11=z
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "minX", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 2));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "minY", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 3));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "minZ", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 4));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "maxX", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 5));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "maxY", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 6));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "maxZ", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 7));

        mn.instructions.add(new TypeInsnNode(NEW, MUTABLE_POS));
        mn.instructions.add(new InsnNode(DUP));
        mn.instructions.add(new MethodInsnNode(INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 8));

        LabelNode loopX = new LabelNode();
        LabelNode endX = new LabelNode();
        LabelNode loopY = new LabelNode();
        LabelNode endY = new LabelNode();
        LabelNode loopZ = new LabelNode();
        LabelNode endZ = new LabelNode();
        LabelNode retFalse = new LabelNode();

        Object[] fX = {LEVEL, AABB, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, INTEGER};
        Object[] fY = {LEVEL, AABB, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, INTEGER, INTEGER};
        Object[] fZ = {LEVEL, AABB, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, INTEGER, INTEGER, INTEGER};

        mn.instructions.add(new VarInsnNode(ILOAD, 2));
        mn.instructions.add(new VarInsnNode(ISTORE, 9));
        mn.instructions.add(loopX);
        mn.instructions.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ILOAD, 9));
        mn.instructions.add(new VarInsnNode(ILOAD, 5));
        mn.instructions.add(new JumpInsnNode(IF_ICMPGT, endX));

        mn.instructions.add(new VarInsnNode(ILOAD, 3));
        mn.instructions.add(new VarInsnNode(ISTORE, 10));
        mn.instructions.add(loopY);
        mn.instructions.add(new FrameNode(F_FULL, fY.length, fY, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ILOAD, 10));
        mn.instructions.add(new VarInsnNode(ILOAD, 6));
        mn.instructions.add(new JumpInsnNode(IF_ICMPGT, endY));

        mn.instructions.add(new VarInsnNode(ILOAD, 4));
        mn.instructions.add(new VarInsnNode(ISTORE, 11));
        mn.instructions.add(loopZ);
        mn.instructions.add(new FrameNode(F_FULL, fZ.length, fZ, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ILOAD, 11));
        mn.instructions.add(new VarInsnNode(ILOAD, 7));
        mn.instructions.add(new JumpInsnNode(IF_ICMPGT, endZ));

        mn.instructions.add(new VarInsnNode(ALOAD, 8));
        mn.instructions.add(new VarInsnNode(ILOAD, 9));
        mn.instructions.add(new VarInsnNode(ILOAD, 10));
        mn.instructions.add(new VarInsnNode(ILOAD, 11));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        mn.instructions.add(new InsnNode(POP));

        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new VarInsnNode(ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, retFalse));

        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new VarInsnNode(ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
        mn.instructions.add(new JumpInsnNode(IFNE, retFalse));

        mn.instructions.add(new IincInsnNode(11, 1));
        mn.instructions.add(new JumpInsnNode(GOTO, loopZ));

        mn.instructions.add(retFalse);
        mn.instructions.add(new FrameNode(F_FULL, fZ.length, fZ, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(ICONST_0));
        mn.instructions.add(new InsnNode(IRETURN));

        mn.instructions.add(endZ);
        mn.instructions.add(new FrameNode(F_FULL, fY.length, fY, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(10, 1));
        mn.instructions.add(new JumpInsnNode(GOTO, loopY));

        mn.instructions.add(endY);
        mn.instructions.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(9, 1));
        mn.instructions.add(new JumpInsnNode(GOTO, loopX));

        mn.instructions.add(endX);
        mn.instructions.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(ICONST_1));
        mn.instructions.add(new InsnNode(IRETURN));

        cn.methods.add(mn);
    }

    private static int replaceGetBlockStatesNoneMatchAir(ClassNode cn, MethodNode mn) {
        int replaced = 0;
        AbstractInsnNode[] insns = mn.instructions.toArray();
        for (int i = 0; i + 2 < insns.length; i++) {
            if (insns[i] instanceof MethodInsnNode m1
                    && m1.owner.equals(LEVEL)
                    && m1.name.equals("getBlockStates")
                    && m1.desc.equals("(L" + AABB + ";)L" + STREAM + ";")) {
                AbstractInsnNode n2 = nextReal(m1);
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                if (n2 instanceof InvokeDynamicInsnNode indy
                        && indy.name.equals("test")
                        && indy.desc.equals("()Ljava/util/function/Predicate;")
                        && n3 instanceof MethodInsnNode m3
                        && m3.owner.equals(STREAM)
                        && m3.name.equals("noneMatch")) {
                    ensureNoneAir(cn);
                    mn.instructions.insertBefore(m1, new MethodInsnNode(
                        INVOKESTATIC, cn.name, "oalgo$noneAir",
                        "(L" + LEVEL + ";L" + AABB + ";)Z", false
                    ));
                    mn.instructions.remove(m1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    replaced++;
                }
            }
        }
        return replaced;
    }

    private static void ensureAnyTouchingWall(ClassNode cn) {
        String name = "oalgo$anyTouchingWall";
        String desc = "(L" + AABB + ";L" + ENTITY + ";)Z";
        if (hasMethod(cn, name, desc)) return;
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, name, desc, null, null);
        // locals: 0=AABB, 1=Entity, 2=Level, 3..8=min/max(I), 9=mpos, 10=aabbShape, 11=x, 12=y, 13=z, 14=state
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 2));

        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "minX", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 3));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "minY", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 4));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "minZ", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 5));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "maxX", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 6));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "maxY", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 7));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "maxZ", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 8));

        mn.instructions.add(new TypeInsnNode(NEW, MUTABLE_POS));
        mn.instructions.add(new InsnNode(DUP));
        mn.instructions.add(new MethodInsnNode(INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 9));
        mn.instructions.add(new InsnNode(ACONST_NULL));
        mn.instructions.add(new VarInsnNode(ASTORE, 10));

        LabelNode loopX = new LabelNode(), endX = new LabelNode();
        LabelNode loopY = new LabelNode(), endY = new LabelNode();
        LabelNode loopZ = new LabelNode(), endZ = new LabelNode();
        LabelNode contZ = new LabelNode(), hasShape = new LabelNode();

        Object[] fX = {AABB, ENTITY, LEVEL, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, VOXEL_SHAPE, INTEGER};
        Object[] fY = {AABB, ENTITY, LEVEL, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, VOXEL_SHAPE, INTEGER, INTEGER};
        Object[] fZ = {AABB, ENTITY, LEVEL, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, VOXEL_SHAPE, INTEGER, INTEGER, INTEGER};
        Object[] fS = {AABB, ENTITY, LEVEL, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, VOXEL_SHAPE, INTEGER, INTEGER, INTEGER, BLOCK_STATE};

        mn.instructions.add(new VarInsnNode(ILOAD, 3));
        mn.instructions.add(new VarInsnNode(ISTORE, 11));
        mn.instructions.add(loopX);
        mn.instructions.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ILOAD, 11));
        mn.instructions.add(new VarInsnNode(ILOAD, 6));
        mn.instructions.add(new JumpInsnNode(IF_ICMPGT, endX));

        mn.instructions.add(new VarInsnNode(ILOAD, 4));
        mn.instructions.add(new VarInsnNode(ISTORE, 12));
        mn.instructions.add(loopY);
        mn.instructions.add(new FrameNode(F_FULL, fY.length, fY, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ILOAD, 12));
        mn.instructions.add(new VarInsnNode(ILOAD, 7));
        mn.instructions.add(new JumpInsnNode(IF_ICMPGT, endY));

        mn.instructions.add(new VarInsnNode(ILOAD, 5));
        mn.instructions.add(new VarInsnNode(ISTORE, 13));
        mn.instructions.add(loopZ);
        mn.instructions.add(new FrameNode(F_FULL, fZ.length, fZ, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ILOAD, 13));
        mn.instructions.add(new VarInsnNode(ILOAD, 8));
        mn.instructions.add(new JumpInsnNode(IF_ICMPGT, endZ));

        mn.instructions.add(new VarInsnNode(ALOAD, 9));
        mn.instructions.add(new VarInsnNode(ILOAD, 11));
        mn.instructions.add(new VarInsnNode(ILOAD, 12));
        mn.instructions.add(new VarInsnNode(ILOAD, 13));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        mn.instructions.add(new InsnNode(POP));

        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new VarInsnNode(ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, contZ));

        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new VarInsnNode(ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 14));

        mn.instructions.add(new VarInsnNode(ALOAD, 14));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
        mn.instructions.add(new JumpInsnNode(IFNE, contZ));

        mn.instructions.add(new VarInsnNode(ALOAD, 14));
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new VarInsnNode(ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "isSuffocating", "(L" + BLOCK_GETTER + ";L" + BLOCK_POS + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, contZ));

        mn.instructions.add(new VarInsnNode(ALOAD, 10));
        mn.instructions.add(new JumpInsnNode(IFNONNULL, hasShape));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, SHAPES, "create", "(L" + AABB + ";)L" + VOXEL_SHAPE + ";", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 10));

        mn.instructions.add(hasShape);
        mn.instructions.add(new FrameNode(F_FULL, fS.length, fS, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ALOAD, 14));
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new VarInsnNode(ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getCollisionShape", "(L" + BLOCK_GETTER + ";L" + BLOCK_POS + ";)L" + VOXEL_SHAPE + ";", false));
        mn.instructions.add(new VarInsnNode(ILOAD, 11));
        mn.instructions.add(new InsnNode(I2D));
        mn.instructions.add(new VarInsnNode(ILOAD, 12));
        mn.instructions.add(new InsnNode(I2D));
        mn.instructions.add(new VarInsnNode(ILOAD, 13));
        mn.instructions.add(new InsnNode(I2D));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, VOXEL_SHAPE, "move", "(DDD)L" + VOXEL_SHAPE + ";", false));
        mn.instructions.add(new VarInsnNode(ALOAD, 10));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, BOOLEAN_OP, "AND", "L" + BOOLEAN_OP + ";"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, SHAPES, "joinIsNotEmpty", "(L" + VOXEL_SHAPE + ";L" + VOXEL_SHAPE + ";L" + BOOLEAN_OP + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, contZ));
        mn.instructions.add(new InsnNode(ICONST_1));
        mn.instructions.add(new InsnNode(IRETURN));

        mn.instructions.add(contZ);
        mn.instructions.add(new FrameNode(F_FULL, fZ.length, fZ, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(13, 1));
        mn.instructions.add(new JumpInsnNode(GOTO, loopZ));

        mn.instructions.add(endZ);
        mn.instructions.add(new FrameNode(F_FULL, fY.length, fY, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(12, 1));
        mn.instructions.add(new JumpInsnNode(GOTO, loopY));

        mn.instructions.add(endY);
        mn.instructions.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(11, 1));
        mn.instructions.add(new JumpInsnNode(GOTO, loopX));

        mn.instructions.add(endX);
        mn.instructions.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(ICONST_0));
        mn.instructions.add(new InsnNode(IRETURN));

        cn.methods.add(mn);
    }

    private static void replaceBetweenClosedStreamAnyMatchWall(ClassNode cn, MethodNode mn) {
        int hits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode m1
                    && m1.owner.equals(BLOCK_POS)
                    && m1.name.equals("betweenClosedStream")
                    && m1.desc.equals("(L" + AABB + ";)L" + STREAM + ";")) {
                AbstractInsnNode n2 = nextReal(m1); // ALOAD 0
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // ALOAD aabb
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null; // INDY
                AbstractInsnNode n5 = n4 != null ? nextReal(n4) : null; // Stream.anyMatch
                if (n2 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0
                        && n3 instanceof VarInsnNode va && va.getOpcode() == ALOAD
                        && n4 instanceof InvokeDynamicInsnNode
                        && n5 instanceof MethodInsnNode m5 && m5.owner.equals(STREAM) && m5.name.equals("anyMatch")) {
                    ensureAnyTouchingWall(cn);
                    mn.instructions.insertBefore(m1, new VarInsnNode(ALOAD, 0));
                    mn.instructions.insertBefore(m1, new MethodInsnNode(
                        INVOKESTATIC, cn.name, "oalgo$anyTouchingWall",
                        "(L" + AABB + ";L" + ENTITY + ";)Z", false
                    ));
                    mn.instructions.remove(m1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    mn.instructions.remove(n4);
                    mn.instructions.remove(n5);
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 betweenClosedStream.anyMatch wall in " + cn.name + "#" + mn.name + ", got " + hits);
    }

    private static int replaceNewRandomWithTlr(MethodNode mn) {
        int replaced = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof TypeInsnNode tin && tin.getOpcode() == NEW && tin.desc.equals("java/util/Random")) {
                AbstractInsnNode n2 = nextReal(tin);
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                if (n2 != null && n2.getOpcode() == DUP
                        && n3 instanceof MethodInsnNode m3
                        && m3.getOpcode() == INVOKESPECIAL
                        && m3.owner.equals("java/util/Random")
                        && m3.name.equals("<init>")
                        && m3.desc.equals("()V")) {
                    mn.instructions.insertBefore(tin, new MethodInsnNode(
                        INVOKESTATIC, TLR, "current", "()L" + TLR + ";", false
                    ));
                    mn.instructions.remove(tin);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    replaced++;
                }
            }
        }
        return replaced;
    }

    private static void ensureCachedDirections(ClassNode cn) {
        String fName = "oalgo$DIRS";
        String fDesc = "[L" + DIRECTION + ";";
        if (!hasField(cn, fName, fDesc)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, fName, fDesc, null, null));
        }
        String mName = "oalgo$dirs";
        String mDesc = "()[L" + DIRECTION + ";";
        if (hasMethod(cn, mName, mDesc)) return;
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, mName, mDesc, null, null);
        LabelNode hit = new LabelNode();
        mn.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, fName, fDesc));
        mn.instructions.add(new VarInsnNode(ASTORE, 0));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(IFNONNULL, hit));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, DIRECTION, "values", mDesc, false));
        mn.instructions.add(new InsnNode(DUP));
        mn.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, fName, fDesc));
        mn.instructions.add(new VarInsnNode(ASTORE, 0));
        mn.instructions.add(hit);
        mn.instructions.add(new FrameNode(F_FULL, 1, new Object[]{fDesc}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mn);
    }

    private static int replaceDirectionValues(ClassNode cn, MethodNode mn) {
        int replaced = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode min
                    && min.getOpcode() == INVOKESTATIC
                    && min.owner.equals(DIRECTION)
                    && min.name.equals("values")
                    && min.desc.equals("()[L" + DIRECTION + ";")) {
                ensureCachedDirections(cn);
                mn.instructions.set(min, new MethodInsnNode(
                    INVOKESTATIC, cn.name, "oalgo$dirs", "()[L" + DIRECTION + ";", false
                ));
                replaced++;
            }
        }
        return replaced;
    }

    private static int replaceBetweenClosedStreamForEach(MethodNode mn) {
        int replaced = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode min
                    && min.owner.equals(BLOCK_POS)
                    && min.name.equals("betweenClosedStream")
                    && (min.desc.equals("(L" + BLOCK_POS + ";L" + BLOCK_POS + ";)L" + STREAM + ";")
                        || min.desc.equals("(IIIIII)L" + STREAM + ";"))) {
                // Find matching Stream.forEach with no intermediate Stream ops
                AbstractInsnNode cur = nextReal(min);
                MethodInsnNode forEach = null;
                boolean clean = true;
                for (int steps = 0; cur != null && steps < 16; steps++, cur = nextReal(cur)) {
                    if (cur instanceof MethodInsnNode m2) {
                        if (m2.owner.equals(STREAM) && m2.name.equals("forEach") && m2.desc.equals("(Ljava/util/function/Consumer;)V")) {
                            forEach = m2;
                            break;
                        }
                        if (m2.owner.equals(STREAM)) {
                            clean = false;
                            break;
                        }
                    }
                    if (cur instanceof JumpInsnNode) {
                        clean = false;
                        break;
                    }
                }
                if (clean && forEach != null) {
                    String newDesc = min.desc.replace(")L" + STREAM + ";", ")L" + ITERABLE + ";");
                    mn.instructions.set(min, new MethodInsnNode(INVOKESTATIC, BLOCK_POS, "betweenClosed", newDesc, false));
                    mn.instructions.set(forEach, new MethodInsnNode(INVOKEINTERFACE, ITERABLE, "forEach", "(Ljava/util/function/Consumer;)V", true));
                    replaced++;
                }
            }
        }
        return replaced;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode n = insn.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    // ==================== 1. ALEXS CAVES ====================

    private static void transformAlexsCaves(ClassNode cn) {
        switch (cn.name) {
            case "com/github/alexmodguy/alexscaves/server/level/biome/ACBiomeRarity" -> patchAcBiomeRarity(cn);
            case "com/github/alexmodguy/alexscaves/server/level/feature/FillBiomeAboveFeature" ->
                patchBiomesReflection(cn, "place", "(Lcom/github/alexmodguy/alexscaves/server/level/feature/FeaturePlaceContext;)Z");
            case "com/github/alexmodguy/alexscaves/server/level/structure/piece/AbstractCaveGenerationStructurePiece" ->
                patchBiomesReflection(cn, "replaceBiomes", "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/resources/ResourceKey;I)V");
            case "com/github/alexmodguy/alexscaves/server/entity/living/LuxtructosaurusEntity" -> {
                MethodNode mn = requireMethod(cn, "aiStep", "()V");
                if (guardGetBlockStateCalls(cn, mn, true) < 1) throw new IllegalStateException("LuxtructosaurusEntity guard miss");
            }
            case "com/github/alexmodguy/alexscaves/server/entity/item/TephraEntity",
                 "com/github/alexmodguy/alexscaves/server/entity/item/WaterBoltEntity" -> {
                MethodNode mn = requireMethod(cn, "tick", "()V");
                if (replaceGetBlockStatesNoneMatchAir(cn, mn) != 1) throw new IllegalStateException("AC projectile noneAir miss: " + cn.name);
            }
            case "com/github/alexmodguy/alexscaves/server/entity/living/CandicornEntity" ->
                replaceBetweenClosedStreamAnyMatchWall(cn, requireMethod(cn, "touchingWall", "()Z"));
            case "com/github/alexmodguy/alexscaves/server/entity/living/SubterranodonEntity" ->
                replaceBetweenClosedStreamAnyMatchWall(cn, requireMethod(cn, "isRiderInWall", "()Z"));
            case "com/github/alexmodguy/alexscaves/server/entity/living/GumWormEntity" -> patchGumWorm(cn);
            case "com/github/alexthe666/citadel/client/CitadelItemstackRenderer" -> {
                MethodNode mn = requireMethod(cn, "submit", null);
                if (replaceNewRandomWithTlr(mn) != 1) throw new IllegalStateException("CitadelItemstackRenderer Random miss");
            }
            case "com/github/alexmodguy/alexscaves/server/block/FissurePrimalMagmaBlock" -> {
                MethodNode mn = requireMethod(cn, "tick", null);
                if (replaceDirectionValues(cn, mn) < 1) throw new IllegalStateException("FissurePrimalMagmaBlock dirs miss");
                if (guardGetBlockStateCalls(cn, mn, false) < 1) throw new IllegalStateException("FissurePrimalMagmaBlock getBlockState miss");
            }
            case "com/github/alexmodguy/alexscaves/server/block/MusselBlock",
                 "com/github/alexmodguy/alexscaves/server/block/SulfurBlock" -> {
                MethodNode mn = requireMethod(cn, "randomTick", null);
                if (replaceDirectionValues(cn, mn) < 1) throw new IllegalStateException("AC block dirs miss: " + cn.name);
            }
            case "com/github/alexmodguy/alexscaves/client/render/entity/NuclearBombRenderer" -> {
                MethodNode mn = requireMethod(cn, "lambda$renderTintedBlock$0", null);
                if (replaceDirectionValues(cn, mn) < 1) throw new IllegalStateException("NuclearBombRenderer dirs miss");
            }
            case "com/github/alexthe666/citadel/client/gui/EntityLinkButton" ->
                patchStaticEntityLinkButton(cn, "renderedEntities", "extractContents", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V", true);
            case "com/github/alexmodguy/alexscaves/client/ClientProxy" -> patchAlexsCavesClientProxy(cn);
            case "com/github/alexthe666/citadel/ClientProxy" -> patchCitadelClientProxyLogout(cn);
            default -> throw new IllegalStateException("Unexpected AC class: " + cn.name);
        }
    }

    private static void patchAcBiomeRarity(ClassNode cn) {
        String vInfo = "com/github/alexmodguy/alexscaves/server/misc/VoronoiGenerator$VoronoiInfo";
        String vInfoArr = "[L" + vInfo + ";";
        String desc = "(JII)L" + vInfo + ";";

        // Add volatile configGen & final ThreadLocal quadCache (initialized in <clinit>)
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$configGen", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$quadCache", "L" + THREAD_LOCAL + ";", null, null));

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        InsnList tlInit = new InsnList();
        tlInit.add(new TypeInsnNode(NEW, THREAD_LOCAL));
        tlInit.add(new InsnNode(DUP));
        tlInit.add(new MethodInsnNode(INVOKESPECIAL, THREAD_LOCAL, "<init>", "()V", false));
        tlInit.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$quadCache", "L" + THREAD_LOCAL + ";"));
        clinit.instructions.insert(tlInit);

        // Bump oalgo$configGen in init()V before every RETURN
        MethodNode initM = requireMethod(cn, "init", "()V");
        int initRets = 0;
        for (AbstractInsnNode insn : initM.instructions.toArray()) {
            if (insn.getOpcode() == RETURN) {
                InsnList bump = new InsnList();
                bump.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$configGen", "I"));
                bump.add(new InsnNode(ICONST_1));
                bump.add(new InsnNode(IADD));
                bump.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$configGen", "I"));
                initM.instructions.insertBefore(insn, bump);
                initRets++;
            }
        }
        if (initRets < 1) throw new IllegalStateException("ACBiomeRarity.init return miss");

        // Rename original getRareBiomeInfoForQuad -> oalgo$computeRareBiomeInfoForQuad
        MethodNode orig = requireMethod(cn, "getRareBiomeInfoForQuad", desc);
        orig.name = "oalgo$computeRareBiomeInfoForQuad";
        orig.access = (orig.access & ~(ACC_PUBLIC | ACC_PROTECTED)) | ACC_PRIVATE | ACC_STATIC;

        // Helper: private static Object[] oalgo$getQuadCache()
        // Returns Object[5]: [0]=long[16], [1]=int[16], [2]=int[16], [3]=int[16](filled -1), [4]=VoronoiInfo[16]
        MethodNode getCache = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$getQuadCache", "()[Ljava/lang/Object;", null, null);
        LabelNode hasArr = new LabelNode();
        // locals: 0=ThreadLocal, 1=Object[], 2=int[]
        getCache.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$quadCache", "L" + THREAD_LOCAL + ";"));
        getCache.instructions.add(new VarInsnNode(ASTORE, 0));
        getCache.instructions.add(new VarInsnNode(ALOAD, 0));
        getCache.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "get", "()L" + OBJECT + ";", false));
        getCache.instructions.add(new TypeInsnNode(CHECKCAST, "[Ljava/lang/Object;"));
        getCache.instructions.add(new VarInsnNode(ASTORE, 1));
        getCache.instructions.add(new VarInsnNode(ALOAD, 1));
        getCache.instructions.add(new JumpInsnNode(IFNONNULL, hasArr));

        getCache.instructions.add(new IntInsnNode(BIPUSH, 16));
        getCache.instructions.add(new IntInsnNode(NEWARRAY, T_INT));
        getCache.instructions.add(new VarInsnNode(ASTORE, 2));
        getCache.instructions.add(new VarInsnNode(ALOAD, 2));
        getCache.instructions.add(new InsnNode(ICONST_M1));
        getCache.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/util/Arrays", "fill", "([II)V", false));

        getCache.instructions.add(new InsnNode(ICONST_5));
        getCache.instructions.add(new TypeInsnNode(ANEWARRAY, OBJECT));
        getCache.instructions.add(new VarInsnNode(ASTORE, 1));
        // [0] = new long[16]
        getCache.instructions.add(new VarInsnNode(ALOAD, 1));
        getCache.instructions.add(new InsnNode(ICONST_0));
        getCache.instructions.add(new IntInsnNode(BIPUSH, 16));
        getCache.instructions.add(new IntInsnNode(NEWARRAY, T_LONG));
        getCache.instructions.add(new InsnNode(AASTORE));
        // [1] = new int[16]
        getCache.instructions.add(new VarInsnNode(ALOAD, 1));
        getCache.instructions.add(new InsnNode(ICONST_1));
        getCache.instructions.add(new IntInsnNode(BIPUSH, 16));
        getCache.instructions.add(new IntInsnNode(NEWARRAY, T_INT));
        getCache.instructions.add(new InsnNode(AASTORE));
        // [2] = new int[16]
        getCache.instructions.add(new VarInsnNode(ALOAD, 1));
        getCache.instructions.add(new InsnNode(ICONST_2));
        getCache.instructions.add(new IntInsnNode(BIPUSH, 16));
        getCache.instructions.add(new IntInsnNode(NEWARRAY, T_INT));
        getCache.instructions.add(new InsnNode(AASTORE));
        // [3] = gens (filled -1)
        getCache.instructions.add(new VarInsnNode(ALOAD, 1));
        getCache.instructions.add(new InsnNode(ICONST_3));
        getCache.instructions.add(new VarInsnNode(ALOAD, 2));
        getCache.instructions.add(new InsnNode(AASTORE));
        // [4] = new VoronoiInfo[16]
        getCache.instructions.add(new VarInsnNode(ALOAD, 1));
        getCache.instructions.add(new InsnNode(ICONST_4));
        getCache.instructions.add(new IntInsnNode(BIPUSH, 16));
        getCache.instructions.add(new TypeInsnNode(ANEWARRAY, vInfo));
        getCache.instructions.add(new InsnNode(AASTORE));

        getCache.instructions.add(new VarInsnNode(ALOAD, 0));
        getCache.instructions.add(new VarInsnNode(ALOAD, 1));
        getCache.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "set", "(L" + OBJECT + ";)V", false));

        getCache.instructions.add(hasArr);
        getCache.instructions.add(new FrameNode(F_FULL, 2, new Object[]{THREAD_LOCAL, "[Ljava/lang/Object;"}, 0, new Object[]{}));
        getCache.instructions.add(new VarInsnNode(ALOAD, 1));
        getCache.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(getCache);

        // New public static VoronoiInfo getRareBiomeInfoForQuad(long seed, int x, int z)
        // locals: 0-1=seed(J), 2=x(I), 3=z(I), 4=cache(Object[]), 5=slot(I), 6=gen(I),
        //         7=seeds(long[]), 8=xs(int[]), 9=zs(int[]), 10=gens(int[]), 11=vals(VoronoiInfo[]), 12=res(VoronoiInfo)
        MethodNode wrapper = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getRareBiomeInfoForQuad", desc, null, null);
        LabelNode miss = new LabelNode();

        wrapper.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$getQuadCache", "()[Ljava/lang/Object;", false));
        wrapper.instructions.add(new VarInsnNode(ASTORE, 4));
        // slot = ((x & 3) << 2) | (z & 3)
        wrapper.instructions.add(new VarInsnNode(ILOAD, 2));
        wrapper.instructions.add(new InsnNode(ICONST_3));
        wrapper.instructions.add(new InsnNode(IAND));
        wrapper.instructions.add(new InsnNode(ICONST_2));
        wrapper.instructions.add(new InsnNode(ISHL));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 3));
        wrapper.instructions.add(new InsnNode(ICONST_3));
        wrapper.instructions.add(new InsnNode(IAND));
        wrapper.instructions.add(new InsnNode(IOR));
        wrapper.instructions.add(new VarInsnNode(ISTORE, 5));

        wrapper.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$configGen", "I"));
        wrapper.instructions.add(new VarInsnNode(ISTORE, 6));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 4));
        wrapper.instructions.add(new InsnNode(ICONST_0));
        wrapper.instructions.add(new InsnNode(AALOAD));
        wrapper.instructions.add(new TypeInsnNode(CHECKCAST, "[J"));
        wrapper.instructions.add(new VarInsnNode(ASTORE, 7));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 4));
        wrapper.instructions.add(new InsnNode(ICONST_1));
        wrapper.instructions.add(new InsnNode(AALOAD));
        wrapper.instructions.add(new TypeInsnNode(CHECKCAST, "[I"));
        wrapper.instructions.add(new VarInsnNode(ASTORE, 8));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 4));
        wrapper.instructions.add(new InsnNode(ICONST_2));
        wrapper.instructions.add(new InsnNode(AALOAD));
        wrapper.instructions.add(new TypeInsnNode(CHECKCAST, "[I"));
        wrapper.instructions.add(new VarInsnNode(ASTORE, 9));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 4));
        wrapper.instructions.add(new InsnNode(ICONST_3));
        wrapper.instructions.add(new InsnNode(AALOAD));
        wrapper.instructions.add(new TypeInsnNode(CHECKCAST, "[I"));
        wrapper.instructions.add(new VarInsnNode(ASTORE, 10));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 4));
        wrapper.instructions.add(new InsnNode(ICONST_4));
        wrapper.instructions.add(new InsnNode(AALOAD));
        wrapper.instructions.add(new TypeInsnNode(CHECKCAST, vInfoArr));
        wrapper.instructions.add(new VarInsnNode(ASTORE, 11));

        // if (gens[slot] == gen && xs[slot] == x && zs[slot] == z && seeds[slot] == seed) return vals[slot];
        wrapper.instructions.add(new VarInsnNode(ALOAD, 10));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 5));
        wrapper.instructions.add(new InsnNode(IALOAD));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 6));
        wrapper.instructions.add(new JumpInsnNode(IF_ICMPNE, miss));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 8));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 5));
        wrapper.instructions.add(new InsnNode(IALOAD));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 2));
        wrapper.instructions.add(new JumpInsnNode(IF_ICMPNE, miss));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 9));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 5));
        wrapper.instructions.add(new InsnNode(IALOAD));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 3));
        wrapper.instructions.add(new JumpInsnNode(IF_ICMPNE, miss));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 7));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 5));
        wrapper.instructions.add(new InsnNode(LALOAD));
        wrapper.instructions.add(new VarInsnNode(LLOAD, 0));
        wrapper.instructions.add(new InsnNode(LCMP));
        wrapper.instructions.add(new JumpInsnNode(IFNE, miss));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 11));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 5));
        wrapper.instructions.add(new InsnNode(AALOAD));
        wrapper.instructions.add(new InsnNode(ARETURN));

        // miss:
        wrapper.instructions.add(miss);
        // FrameNode locals: LONG counts as 1 item for slots 0-1!
        Object[] fMiss = {LONG, INTEGER, INTEGER, "[Ljava/lang/Object;", INTEGER, INTEGER, "[J", "[I", "[I", "[I", vInfoArr};
        wrapper.instructions.add(new FrameNode(F_FULL, fMiss.length, fMiss, 0, new Object[]{}));

        wrapper.instructions.add(new VarInsnNode(LLOAD, 0));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 2));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 3));
        wrapper.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$computeRareBiomeInfoForQuad", desc, false));
        wrapper.instructions.add(new VarInsnNode(ASTORE, 12));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 11));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 5));
        wrapper.instructions.add(new VarInsnNode(ALOAD, 12));
        wrapper.instructions.add(new InsnNode(AASTORE));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 7));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 5));
        wrapper.instructions.add(new VarInsnNode(LLOAD, 0));
        wrapper.instructions.add(new InsnNode(LASTORE));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 8));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 5));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 2));
        wrapper.instructions.add(new InsnNode(IASTORE));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 9));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 5));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 3));
        wrapper.instructions.add(new InsnNode(IASTORE));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 10));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 5));
        wrapper.instructions.add(new VarInsnNode(ILOAD, 6));
        wrapper.instructions.add(new InsnNode(IASTORE));

        wrapper.instructions.add(new VarInsnNode(ALOAD, 12));
        wrapper.instructions.add(new InsnNode(ARETURN));

        cn.methods.add(wrapper);
    }

    private static void patchBiomesReflection(ClassNode cn, String methodName, String methodDesc) {
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$biomesField", "L" + FIELD + ";", null, null));

        MethodNode helper = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "oalgo$getBiomesField",
            "(Ljava/lang/Class;Ljava/lang/String;)L" + FIELD + ";",
            null, null
        );
        LabelNode hit = new LabelNode();
        helper.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$biomesField", "L" + FIELD + ";"));
        helper.instructions.add(new VarInsnNode(ASTORE, 2));
        helper.instructions.add(new VarInsnNode(ALOAD, 2));
        helper.instructions.add(new JumpInsnNode(IFNONNULL, hit));
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(
            INVOKESTATIC, "net/neoforged/fml/util/ObfuscationReflectionHelper",
            "findField", "(Ljava/lang/Class;Ljava/lang/String;)L" + FIELD + ";", false
        ));
        helper.instructions.add(new VarInsnNode(ASTORE, 2));
        helper.instructions.add(new VarInsnNode(ALOAD, 2));
        helper.instructions.add(new InsnNode(ICONST_1));
        helper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, FIELD, "setAccessible", "(Z)V", false));
        helper.instructions.add(new VarInsnNode(ALOAD, 2));
        helper.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$biomesField", "L" + FIELD + ";"));
        helper.instructions.add(hit);
        helper.instructions.add(new FrameNode(F_FULL, 3, new Object[]{"java/lang/Class", "java/lang/String", FIELD}, 0, new Object[]{}));
        helper.instructions.add(new VarInsnNode(ALOAD, 2));
        helper.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(helper);

        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        int hits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode min
                    && min.owner.equals("net/neoforged/fml/util/ObfuscationReflectionHelper")
                    && min.name.equals("findField")) {
                mn.instructions.set(min, new MethodInsnNode(
                    INVOKESTATIC, cn.name, "oalgo$getBiomesField",
                    "(Ljava/lang/Class;Ljava/lang/String;)L" + FIELD + ";", false
                ));
                // Remove redundant aload v; iconst_1; invokevirtual Field.setAccessible(Z)V if immediately after astore v
                AbstractInsnNode store = nextReal(min);
                if (store instanceof VarInsnNode vs && vs.getOpcode() == ASTORE) {
                    AbstractInsnNode a1 = nextReal(vs);
                    AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                    AbstractInsnNode a3 = a2 != null ? nextReal(a2) : null;
                    if (a1 instanceof VarInsnNode vl && vl.getOpcode() == ALOAD && vl.var == vs.var
                            && a2 != null && a2.getOpcode() == ICONST_1
                            && a3 instanceof MethodInsnNode ms && ms.owner.equals(FIELD) && ms.name.equals("setAccessible")) {
                        mn.instructions.remove(a1);
                        mn.instructions.remove(a2);
                        mn.instructions.remove(a3);
                    }
                }
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 findField in " + cn.name + "#" + methodName + ", got " + hits);
    }

    private static void patchGumWorm(ClassNode cn) {
        // Emit oalgo$anyBedrock(AABB, GumWormEntity)Z and oalgo$anyDiggable(AABB, GumWormEntity)Z
        emitGumWormHelper(cn, "oalgo$anyBedrock", false);
        emitGumWormHelper(cn, "oalgo$anyDiggable", true);

        patchGumWormCall(cn, requireMethod(cn, "isTouchingBedrock", "()Z"), "oalgo$anyBedrock");
        patchGumWormCall(cn, requireMethod(cn, "isDigLogic", "()Z"), "oalgo$anyDiggable");
    }

    private static void emitGumWormHelper(ClassNode cn, String name, boolean digLogic) {
        String desc = "(L" + AABB + ";L" + cn.name + ";)Z";
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, name, desc, null, null);
        // locals: 0=AABB, 1=GumWorm, 2=Level, 3..8=bounds, 9=mpos, 10=x, 11=y, 12=z, 13=state
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "level", "()L" + LEVEL + ";", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 2));

        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "minX", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 3));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "minY", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 4));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "minZ", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 5));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "maxX", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 6));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "maxY", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 7));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB, "maxZ", "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, 8));

        mn.instructions.add(new TypeInsnNode(NEW, MUTABLE_POS));
        mn.instructions.add(new InsnNode(DUP));
        mn.instructions.add(new MethodInsnNode(INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 9));

        LabelNode loopX = new LabelNode(), endX = new LabelNode();
        LabelNode loopY = new LabelNode(), endY = new LabelNode();
        LabelNode loopZ = new LabelNode(), endZ = new LabelNode();
        LabelNode contZ = new LabelNode();

        Object[] fX = {AABB, cn.name, LEVEL, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, INTEGER};
        Object[] fY = {AABB, cn.name, LEVEL, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, INTEGER, INTEGER};
        Object[] fZ = {AABB, cn.name, LEVEL, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, INTEGER, INTEGER, INTEGER};

        mn.instructions.add(new VarInsnNode(ILOAD, 3));
        mn.instructions.add(new VarInsnNode(ISTORE, 10));
        mn.instructions.add(loopX);
        mn.instructions.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ILOAD, 10));
        mn.instructions.add(new VarInsnNode(ILOAD, 6));
        mn.instructions.add(new JumpInsnNode(IF_ICMPGT, endX));

        mn.instructions.add(new VarInsnNode(ILOAD, 4));
        mn.instructions.add(new VarInsnNode(ISTORE, 11));
        mn.instructions.add(loopY);
        mn.instructions.add(new FrameNode(F_FULL, fY.length, fY, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ILOAD, 11));
        mn.instructions.add(new VarInsnNode(ILOAD, 7));
        mn.instructions.add(new JumpInsnNode(IF_ICMPGT, endY));

        mn.instructions.add(new VarInsnNode(ILOAD, 5));
        mn.instructions.add(new VarInsnNode(ISTORE, 12));
        mn.instructions.add(loopZ);
        mn.instructions.add(new FrameNode(F_FULL, fZ.length, fZ, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ILOAD, 12));
        mn.instructions.add(new VarInsnNode(ILOAD, 8));
        mn.instructions.add(new JumpInsnNode(IF_ICMPGT, endZ));

        mn.instructions.add(new VarInsnNode(ALOAD, 9));
        mn.instructions.add(new VarInsnNode(ILOAD, 10));
        mn.instructions.add(new VarInsnNode(ILOAD, 11));
        mn.instructions.add(new VarInsnNode(ILOAD, 12));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        mn.instructions.add(new InsnNode(POP));

        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new VarInsnNode(ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, contZ));

        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new VarInsnNode(ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 13));

        if (!digLogic) {
            mn.instructions.add(new VarInsnNode(ALOAD, 13));
            mn.instructions.add(new FieldInsnNode(GETSTATIC, BLOCKS, "BEDROCK", "L" + BLOCK + ";"));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "is", "(L" + OBJECT + ";)Z", false));
            mn.instructions.add(new JumpInsnNode(IFEQ, contZ));
        } else {
            mn.instructions.add(new VarInsnNode(ALOAD, 13));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "isSolid", "()Z", false));
            mn.instructions.add(new JumpInsnNode(IFEQ, contZ));
            mn.instructions.add(new VarInsnNode(ALOAD, 13));
            mn.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "canDigBlock", "(L" + BLOCK_STATE + ";)Z", false));
            mn.instructions.add(new JumpInsnNode(IFEQ, contZ));
        }
        mn.instructions.add(new InsnNode(ICONST_1));
        mn.instructions.add(new InsnNode(IRETURN));

        mn.instructions.add(contZ);
        mn.instructions.add(new FrameNode(F_FULL, fZ.length, fZ, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(12, 1));
        mn.instructions.add(new JumpInsnNode(GOTO, loopZ));

        mn.instructions.add(endZ);
        mn.instructions.add(new FrameNode(F_FULL, fY.length, fY, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(11, 1));
        mn.instructions.add(new JumpInsnNode(GOTO, loopY));

        mn.instructions.add(endY);
        mn.instructions.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(10, 1));
        mn.instructions.add(new JumpInsnNode(GOTO, loopX));

        mn.instructions.add(endX);
        mn.instructions.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(ICONST_0));
        mn.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mn);
    }

    private static void patchGumWormCall(ClassNode cn, MethodNode mn, String helperName) {
        int hits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode m1
                    && m1.owner.equals(BLOCK_POS)
                    && m1.name.equals("betweenClosedStream")
                    && m1.desc.equals("(L" + AABB + ";)L" + STREAM + ";")) {
                AbstractInsnNode n2 = nextReal(m1); // ALOAD 0
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // INDY
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null; // Stream.anyMatch
                if (n2 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0
                        && n3 instanceof InvokeDynamicInsnNode
                        && n4 instanceof MethodInsnNode m4 && m4.owner.equals(STREAM) && m4.name.equals("anyMatch")) {
                    mn.instructions.insertBefore(m1, new VarInsnNode(ALOAD, 0));
                    mn.instructions.insertBefore(m1, new MethodInsnNode(
                        INVOKESTATIC, cn.name, helperName, "(L" + AABB + ";L" + cn.name + ";)Z", false
                    ));
                    mn.instructions.remove(m1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    mn.instructions.remove(n4);
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("GumWorm miss in " + mn.name + ": " + hits);
    }

    private static void patchStaticEntityLinkButton(ClassNode cn, String mapFieldName, String targetMethod, String targetDesc, boolean addPublicClear) {
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$lastLevel", "L" + WEAK_REF + ";", null, null));

        if (addPublicClear) {
            MethodNode clr = new MethodNode(ACC_PUBLIC | ACC_STATIC | ACC_SYNTHETIC, "oalgo$clearCache", "()V", null, null);
            clr.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, mapFieldName, "L" + MAP + ";"));
            clr.instructions.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "clear", "()V", true));
            clr.instructions.add(new InsnNode(ACONST_NULL));
            clr.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$lastLevel", "L" + WEAK_REF + ";"));
            clr.instructions.add(new InsnNode(RETURN));
            cn.methods.add(clr);
        }

        MethodNode sync = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$syncLevel", "()V", null, null);
        LabelNode doClear = new LabelNode(), setNull = new LabelNode(), done = new LabelNode();
        Object[] fLocs = {CLIENT_LEVEL, WEAK_REF};
        sync.instructions.add(new MethodInsnNode(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        sync.instructions.add(new FieldInsnNode(GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";"));
        sync.instructions.add(new VarInsnNode(ASTORE, 0));
        sync.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$lastLevel", "L" + WEAK_REF + ";"));
        sync.instructions.add(new VarInsnNode(ASTORE, 1));
        sync.instructions.add(new VarInsnNode(ALOAD, 0));
        sync.instructions.add(new JumpInsnNode(IFNULL, doClear));
        sync.instructions.add(new VarInsnNode(ALOAD, 1));
        sync.instructions.add(new JumpInsnNode(IFNULL, doClear));
        sync.instructions.add(new VarInsnNode(ALOAD, 1));
        sync.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, WEAK_REF, "get", "()L" + OBJECT + ";", false));
        sync.instructions.add(new VarInsnNode(ALOAD, 0));
        sync.instructions.add(new JumpInsnNode(IF_ACMPEQ, done));

        sync.instructions.add(doClear);
        sync.instructions.add(new FrameNode(F_FULL, 2, fLocs, 0, new Object[]{}));
        sync.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, mapFieldName, "L" + MAP + ";"));
        sync.instructions.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "clear", "()V", true));
        sync.instructions.add(new VarInsnNode(ALOAD, 0));
        sync.instructions.add(new JumpInsnNode(IFNULL, setNull));
        sync.instructions.add(new TypeInsnNode(NEW, WEAK_REF));
        sync.instructions.add(new InsnNode(DUP));
        sync.instructions.add(new VarInsnNode(ALOAD, 0));
        sync.instructions.add(new MethodInsnNode(INVOKESPECIAL, WEAK_REF, "<init>", "(L" + OBJECT + ";)V", false));
        sync.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$lastLevel", "L" + WEAK_REF + ";"));
        sync.instructions.add(new JumpInsnNode(GOTO, done));

        sync.instructions.add(setNull);
        sync.instructions.add(new FrameNode(F_FULL, 2, fLocs, 0, new Object[]{}));
        sync.instructions.add(new InsnNode(ACONST_NULL));
        sync.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$lastLevel", "L" + WEAK_REF + ";"));

        sync.instructions.add(done);
        sync.instructions.add(new FrameNode(F_FULL, 2, fLocs, 0, new Object[]{}));
        sync.instructions.add(new InsnNode(RETURN));
        cn.methods.add(sync);

        MethodNode mn = requireMethod(cn, targetMethod, targetDesc);
        mn.instructions.insert(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$syncLevel", "()V", false));
    }

    private static void patchAlexsCavesClientProxy(ClassNode cn) {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC | ACC_SYNTHETIC, "oalgo$onLogout", "()V", null, null);
        // Null-safe clears on static fields
        emitClearIfNonNull(mn, cn.name, "blockedParticleLocations", "Ljava/util/Map;", MAP, true);
        emitClearIfNonNull(mn, cn.name, "bossBarRenderTypes", "Ljava/util/Map;", MAP, true);
        emitClearIfNonNull(mn, cn.name, "blockedEntityRenders", "Ljava/util/List;", LIST, true);
        emitClearIfNonNull(mn, cn.name, "darknessTrailPosMap", "Ljava/util/Map;", MAP, true);
        emitClearIfNonNull(mn, cn.name, "darknessTrailPointerMap", "Ljava/util/Map;", MAP, true);
        emitClearIfNonNull(mn, cn.name, "BLOCK_ENTITY_SOUND_INSTANCE_MAP", "Ljava/util/Map;", MAP, true);
        emitClearIfNonNull(mn, cn.name, "ENTITY_SOUND_INSTANCE_MAP", "Lit/unimi/dsi/fastutil/ints/Int2ObjectMap;", "it/unimi/dsi/fastutil/ints/Int2ObjectMap", true);
        emitClearIfNonNull(mn, cn.name, "BUBBLED_EFFECT_TICKS", "Lit/unimi/dsi/fastutil/ints/Int2IntMap;", "it/unimi/dsi/fastutil/ints/Int2IntMap", true);
        mn.instructions.add(new InsnNode(ACONST_NULL));
        mn.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, "lastBossLevel", "L" + CLIENT_LEVEL + ";"));
        mn.instructions.add(new InsnNode(ACONST_NULL));
        mn.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, "lastCameraEntity", "L" + ENTITY + ";"));
        mn.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mn);
    }

    private static void emitClearIfNonNull(MethodNode mn, String owner, String field, String desc, String iface, boolean isItf) {
        LabelNode skip = new LabelNode();
        mn.instructions.add(new FieldInsnNode(GETSTATIC, owner, field, desc));
        mn.instructions.add(new InsnNode(DUP));
        mn.instructions.add(new JumpInsnNode(IFNULL, skip));
        mn.instructions.add(new MethodInsnNode(isItf ? INVOKEINTERFACE : INVOKEVIRTUAL, iface, "clear", "()V", isItf));
        LabelNode next = new LabelNode();
        mn.instructions.add(new JumpInsnNode(GOTO, next));
        mn.instructions.add(skip);
        mn.instructions.add(new FrameNode(F_FULL, 0, new Object[]{}, 1, new Object[]{iface}));
        mn.instructions.add(new InsnNode(POP));
        mn.instructions.add(next);
        mn.instructions.add(new FrameNode(F_FULL, 0, new Object[]{}, 0, new Object[]{}));
    }

    private static void patchCitadelClientProxyLogout(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "onClientLogout", "(Lnet/neoforged/neoforge/client/event/ClientPlayerNetworkEvent$LoggingOut;)V");
        int rets = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == RETURN) {
                InsnList calls = new InsnList();
                calls.add(new MethodInsnNode(INVOKESTATIC, "com/github/alexthe666/citadel/client/gui/EntityLinkButton", "oalgo$clearCache", "()V", false));
                calls.add(new MethodInsnNode(INVOKESTATIC, "com/github/alexmodguy/alexscaves/client/ClientProxy", "oalgo$onLogout", "()V", false));
                mn.instructions.insertBefore(insn, calls);
                rets++;
            }
        }
        if (rets < 1) throw new IllegalStateException("citadel ClientProxy.onClientLogout return miss");
    }

    // ==================== 2. ALEXS MOBS ====================

    private static void transformAlexsMobs(ClassNode cn) {
        switch (cn.name) {
            case "com/github/alexthe666/alexsmobs/citadel/client/gui/EntityLinkButton" ->
                patchStaticEntityLinkButton(cn, "renderedEntites", "extractContents", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V", false);
            case "com/github/alexthe666/alexsmobs/client/render/AMItemstackRenderer" -> patchAmItemstackRenderer(cn);
            case "com/github/alexthe666/alexsmobs/entity/EntityWarpedMosco" -> {
                MethodNode mn = requireMethod(cn, "tick", "()V");
                if (guardGetBlockStateCalls(cn, mn, true) < 1) throw new IllegalStateException("EntityWarpedMosco guard miss");
            }
            case "com/github/alexthe666/alexsmobs/entity/ai/MantisShrimpAIBreakBlocks" -> patchMantisShrimp(cn);
            case "com/github/alexthe666/alexsmobs/entity/EntityHemolymph",
                 "com/github/alexthe666/alexsmobs/entity/EntityIceShard",
                 "com/github/alexthe666/alexsmobs/entity/EntityMosquitoSpit",
                 "com/github/alexthe666/alexsmobs/entity/EntitySandShot",
                 "com/github/alexthe666/alexsmobs/entity/EntitySquidGrapple",
                 "com/github/alexthe666/alexsmobs/entity/EntityVineLasso",
                 "com/github/alexthe666/alexsmobs/entity/EntityVoidWormShot" -> {
                MethodNode mn = requireMethod(cn, "tick", "()V");
                if (replaceGetBlockStatesNoneMatchAir(cn, mn) != 1) throw new IllegalStateException("AM projectile noneAir miss: " + cn.name);
            }
            case "com/github/alexthe666/alexsmobs/entity/EntityAnacondaPart" ->
                patchAmOpaqueBlockStream(cn, requireMethod(cn, "isOpaqueBlockAt", "(DDD)Z"), 9);
            case "com/github/alexthe666/alexsmobs/entity/EntityCentipedeBody" ->
                patchAmOpaqueBlockStream(cn, requireMethod(cn, "isOpaqueBlockAt", "(DDD)Z"), 8);
            case "com/github/alexthe666/alexsmobs/entity/EntityLaviathan" ->
                patchAmOpaqueBlockStream(cn, requireMethod(cn, "isHeadInWall", "(F)Z"), 3);
            case "com/github/alexthe666/alexsmobs/entity/EntitySkreecher" ->
                patchAmOpaqueBlockStream(cn, requireMethod(cn, "isOpaqueBlockAt", "(DDD)Z"), 9);
            case "com/github/alexthe666/alexsmobs/effect/EffectDebilitatingSting" ->
                patchAmOpaqueBlockStream(cn, requireMethod(cn, "isEntityInsideOpaqueBlock", "(L" + ENTITY + ";)Z"), 2);
            case "com/github/alexthe666/alexsmobs/entity/EntityUnderminer" ->
                replaceBetweenClosedStreamAnyMatchWall(cn, requireMethod(cn, "isActuallyInAWall", "()Z"));
            case "com/github/alexthe666/alexsmobs/entity/EntityMungus" -> {
                MethodNode ex = requireMethod(cn, "explode", "()V");
                if (replaceBetweenClosedStreamForEach(ex) != 1) throw new IllegalStateException("EntityMungus explode BCS miss");
                MethodNode lam = requireMethod(cn, "lambda$explode$0", null);
                if (guardGetBlockStateCalls(cn, lam, false) < 1) throw new IllegalStateException("EntityMungus lambda getBlockState miss");
            }
            case "com/github/alexthe666/alexsmobs/block/BlockEndPirateFlag" -> patchBlockEndPirateFlag(cn);
            default -> throw new IllegalStateException("Unexpected AM class: " + cn.name);
        }
    }

    private static void patchAmItemstackRenderer(ClassNode cn) {
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$lastLevel", "L" + WEAK_REF + ";", null, null));

        MethodNode sync = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$syncLevel", "(L" + LEVEL + ";)V", null, null);
        LabelNode doClear = new LabelNode(), setNull = new LabelNode(), done = new LabelNode();
        Object[] fLocs = {cn.name, LEVEL, WEAK_REF};
        sync.instructions.add(new VarInsnNode(ALOAD, 0));
        sync.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$lastLevel", "L" + WEAK_REF + ";"));
        sync.instructions.add(new VarInsnNode(ASTORE, 2));
        sync.instructions.add(new VarInsnNode(ALOAD, 1));
        sync.instructions.add(new JumpInsnNode(IFNULL, doClear));
        sync.instructions.add(new VarInsnNode(ALOAD, 2));
        sync.instructions.add(new JumpInsnNode(IFNULL, doClear));
        sync.instructions.add(new VarInsnNode(ALOAD, 2));
        sync.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, WEAK_REF, "get", "()L" + OBJECT + ";", false));
        sync.instructions.add(new VarInsnNode(ALOAD, 1));
        sync.instructions.add(new JumpInsnNode(IF_ACMPEQ, done));

        sync.instructions.add(doClear);
        sync.instructions.add(new FrameNode(F_FULL, 3, fLocs, 0, new Object[]{}));
        sync.instructions.add(new VarInsnNode(ALOAD, 0));
        sync.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "renderedEntites", "L" + MAP + ";"));
        sync.instructions.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "clear", "()V", true));
        sync.instructions.add(new VarInsnNode(ALOAD, 1));
        sync.instructions.add(new JumpInsnNode(IFNULL, setNull));
        sync.instructions.add(new VarInsnNode(ALOAD, 0));
        sync.instructions.add(new TypeInsnNode(NEW, WEAK_REF));
        sync.instructions.add(new InsnNode(DUP));
        sync.instructions.add(new VarInsnNode(ALOAD, 1));
        sync.instructions.add(new MethodInsnNode(INVOKESPECIAL, WEAK_REF, "<init>", "(L" + OBJECT + ";)V", false));
        sync.instructions.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$lastLevel", "L" + WEAK_REF + ";"));
        sync.instructions.add(new JumpInsnNode(GOTO, done));

        sync.instructions.add(setNull);
        sync.instructions.add(new FrameNode(F_FULL, 3, fLocs, 0, new Object[]{}));
        sync.instructions.add(new VarInsnNode(ALOAD, 0));
        sync.instructions.add(new InsnNode(ACONST_NULL));
        sync.instructions.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$lastLevel", "L" + WEAK_REF + ";"));

        sync.instructions.add(done);
        sync.instructions.add(new FrameNode(F_FULL, 3, fLocs, 0, new Object[]{}));
        sync.instructions.add(new InsnNode(RETURN));
        cn.methods.add(sync);

        MethodNode mn = requireMethod(cn, "renderByItem", null);
        // Find GETFIELD Minecraft.level followed by ASTORE 8
        int hits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fin && fin.owner.equals(MINECRAFT) && fin.name.equals("level")) {
                AbstractInsnNode nxt = nextReal(fin);
                if (nxt instanceof VarInsnNode vs && vs.getOpcode() == ASTORE) {
                    InsnList call = new InsnList();
                    call.add(new VarInsnNode(ALOAD, 0));
                    call.add(new VarInsnNode(ALOAD, vs.var));
                    call.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "oalgo$syncLevel", "(L" + LEVEL + ";)V", false));
                    mn.instructions.insert(vs, call);
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("AMItemstackRenderer level store miss");
    }

    private static void patchMantisShrimp(ClassNode cn) {
        // Add oalgo$isEmptyOrUnloaded(Level, BlockPos)Z
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$isEmptyOrUnloaded", "(L" + LEVEL + ";L" + BLOCK_POS + ";)Z", null, null);
        LabelNode loaded = new LabelNode();
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        helper.instructions.add(new JumpInsnNode(IFNE, loaded));
        helper.instructions.add(new InsnNode(ICONST_1));
        helper.instructions.add(new InsnNode(IRETURN));
        helper.instructions.add(loaded);
        helper.instructions.add(new FrameNode(F_FULL, 2, new Object[]{LEVEL, BLOCK_POS}, 0, new Object[]{}));
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isEmptyBlock", "(L" + BLOCK_POS + ";)Z", false));
        helper.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(helper);

        MethodNode mn = requireMethod(cn, "resetTarget", "()V");
        // 1. Replace betweenClosedStream(a,b).map(BlockPos::immutable).collect(Collectors.toList()).iterator() with betweenClosed(a,b).iterator()
        int bcsHits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode m1 && m1.owner.equals(BLOCK_POS) && m1.name.equals("betweenClosedStream")) {
                AbstractInsnNode n2 = nextReal(m1); // INDY apply
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // Stream.map
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null; // Collectors.toList
                AbstractInsnNode n5 = n4 != null ? nextReal(n4) : null; // Stream.collect
                AbstractInsnNode n6 = n5 != null ? nextReal(n5) : null; // CHECKCAST List
                AbstractInsnNode n7 = n6 != null ? nextReal(n6) : null; // List.iterator
                if (n2 instanceof InvokeDynamicInsnNode
                        && n3 instanceof MethodInsnNode m3 && m3.name.equals("map")
                        && n4 instanceof MethodInsnNode m4 && m4.owner.equals(COLLECTORS) && m4.name.equals("toList")
                        && n5 instanceof MethodInsnNode m5 && m5.name.equals("collect")
                        && n6 instanceof TypeInsnNode t6 && t6.getOpcode() == CHECKCAST && t6.desc.equals(LIST)
                        && n7 instanceof MethodInsnNode m7 && m7.owner.equals(LIST) && m7.name.equals("iterator")) {
                    mn.instructions.insertBefore(m1, new MethodInsnNode(INVOKESTATIC, BLOCK_POS, "betweenClosed", "(L" + BLOCK_POS + ";L" + BLOCK_POS + ";)L" + ITERABLE + ";", false));
                    mn.instructions.insertBefore(m1, new MethodInsnNode(INVOKEINTERFACE, ITERABLE, "iterator", "()L" + ITERATOR + ";", true));
                    mn.instructions.remove(m1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    mn.instructions.remove(n4);
                    mn.instructions.remove(n5);
                    mn.instructions.remove(n6);
                    mn.instructions.remove(n7);
                    bcsHits++;
                }
            }
        }
        if (bcsHits != 1) throw new IllegalStateException("MantisShrimp BCS miss: " + bcsHits);

        // 2. Guard Level.isEmptyBlock with oalgo$isEmptyOrUnloaded
        int emptyHits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(LEVEL) && min.name.equals("isEmptyBlock")) {
                mn.instructions.set(min, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$isEmptyOrUnloaded", "(L" + LEVEL + ";L" + BLOCK_POS + ";)Z", false));
                emptyHits++;
            }
        }
        if (emptyHits != 1) throw new IllegalStateException("MantisShrimp isEmptyBlock miss: " + emptyHits);

        // 3. Before List.add(Object)Z (stack: [List, BlockPos]), call BlockPos.immutable()
        int addHits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(LIST) && min.name.equals("add") && min.desc.equals("(L" + OBJECT + ";)Z")) {
                mn.instructions.insertBefore(min, new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "immutable", "()L" + BLOCK_POS + ";", false));
                addHits++;
            }
        }
        if (addHits != 1) throw new IllegalStateException("MantisShrimp List.add miss: " + addHits);
    }

    private static void patchAmOpaqueBlockStream(ClassNode cn, MethodNode mn, int vec3Local) {
        // Emit oalgo$anySuffocatingInAabb(Level, AABB, Vec3)Z
        String hName = "oalgo$anySuffocatingInAabb";
        String hDesc = "(L" + LEVEL + ";L" + AABB + ";L" + VEC3 + ";)Z";
        if (!hasMethod(cn, hName, hDesc)) {
            MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hName, hDesc, null, null);
            // locals: 0=Level, 1=AABB, 2=Vec3, 3..8=bounds, 9=mpos, 10=checkPos, 11=aabbShape, 12=x, 13=y, 14=z, 15=state
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new FieldInsnNode(GETFIELD, AABB, "minX", "D"));
            hm.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
            hm.instructions.add(new VarInsnNode(ISTORE, 3));
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new FieldInsnNode(GETFIELD, AABB, "minY", "D"));
            hm.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
            hm.instructions.add(new VarInsnNode(ISTORE, 4));
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new FieldInsnNode(GETFIELD, AABB, "minZ", "D"));
            hm.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
            hm.instructions.add(new VarInsnNode(ISTORE, 5));
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new FieldInsnNode(GETFIELD, AABB, "maxX", "D"));
            hm.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
            hm.instructions.add(new VarInsnNode(ISTORE, 6));
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new FieldInsnNode(GETFIELD, AABB, "maxY", "D"));
            hm.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
            hm.instructions.add(new VarInsnNode(ISTORE, 7));
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new FieldInsnNode(GETFIELD, AABB, "maxZ", "D"));
            hm.instructions.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
            hm.instructions.add(new VarInsnNode(ISTORE, 8));

            hm.instructions.add(new TypeInsnNode(NEW, MUTABLE_POS));
            hm.instructions.add(new InsnNode(DUP));
            hm.instructions.add(new MethodInsnNode(INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
            hm.instructions.add(new VarInsnNode(ASTORE, 9));
            hm.instructions.add(new InsnNode(ACONST_NULL));
            hm.instructions.add(new VarInsnNode(ASTORE, 10));
            hm.instructions.add(new InsnNode(ACONST_NULL));
            hm.instructions.add(new VarInsnNode(ASTORE, 11));

            LabelNode loopX = new LabelNode(), endX = new LabelNode();
            LabelNode loopY = new LabelNode(), endY = new LabelNode();
            LabelNode loopZ = new LabelNode(), endZ = new LabelNode();
            LabelNode contZ = new LabelNode(), hasPos = new LabelNode(), hasShape = new LabelNode();

            Object[] fX = {LEVEL, AABB, VEC3, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, BLOCK_POS, VOXEL_SHAPE, INTEGER};
            Object[] fY = {LEVEL, AABB, VEC3, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, BLOCK_POS, VOXEL_SHAPE, INTEGER, INTEGER};
            Object[] fZ = {LEVEL, AABB, VEC3, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, BLOCK_POS, VOXEL_SHAPE, INTEGER, INTEGER, INTEGER};
            Object[] fS = {LEVEL, AABB, VEC3, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MUTABLE_POS, BLOCK_POS, VOXEL_SHAPE, INTEGER, INTEGER, INTEGER, BLOCK_STATE};

            hm.instructions.add(new VarInsnNode(ILOAD, 3));
            hm.instructions.add(new VarInsnNode(ISTORE, 12));
            hm.instructions.add(loopX);
            hm.instructions.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
            hm.instructions.add(new VarInsnNode(ILOAD, 12));
            hm.instructions.add(new VarInsnNode(ILOAD, 6));
            hm.instructions.add(new JumpInsnNode(IF_ICMPGT, endX));

            hm.instructions.add(new VarInsnNode(ILOAD, 4));
            hm.instructions.add(new VarInsnNode(ISTORE, 13));
            hm.instructions.add(loopY);
            hm.instructions.add(new FrameNode(F_FULL, fY.length, fY, 0, new Object[]{}));
            hm.instructions.add(new VarInsnNode(ILOAD, 13));
            hm.instructions.add(new VarInsnNode(ILOAD, 7));
            hm.instructions.add(new JumpInsnNode(IF_ICMPGT, endY));

            hm.instructions.add(new VarInsnNode(ILOAD, 5));
            hm.instructions.add(new VarInsnNode(ISTORE, 14));
            hm.instructions.add(loopZ);
            hm.instructions.add(new FrameNode(F_FULL, fZ.length, fZ, 0, new Object[]{}));
            hm.instructions.add(new VarInsnNode(ILOAD, 14));
            hm.instructions.add(new VarInsnNode(ILOAD, 8));
            hm.instructions.add(new JumpInsnNode(IF_ICMPGT, endZ));

            hm.instructions.add(new VarInsnNode(ALOAD, 9));
            hm.instructions.add(new VarInsnNode(ILOAD, 12));
            hm.instructions.add(new VarInsnNode(ILOAD, 13));
            hm.instructions.add(new VarInsnNode(ILOAD, 14));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
            hm.instructions.add(new InsnNode(POP));

            hm.instructions.add(new VarInsnNode(ALOAD, 0));
            hm.instructions.add(new VarInsnNode(ALOAD, 9));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            hm.instructions.add(new JumpInsnNode(IFEQ, contZ));

            hm.instructions.add(new VarInsnNode(ALOAD, 0));
            hm.instructions.add(new VarInsnNode(ALOAD, 9));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
            hm.instructions.add(new VarInsnNode(ASTORE, 15));

            hm.instructions.add(new VarInsnNode(ALOAD, 15));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
            hm.instructions.add(new JumpInsnNode(IFNE, contZ));

            hm.instructions.add(new VarInsnNode(ALOAD, 10));
            hm.instructions.add(new JumpInsnNode(IFNONNULL, hasPos));
            hm.instructions.add(new VarInsnNode(ALOAD, 2));
            hm.instructions.add(new MethodInsnNode(INVOKESTATIC, "com/github/alexthe666/alexsmobs/misc/AMBlockPos", "fromVec3", "(L" + VEC3 + ";)L" + BLOCK_POS + ";", false));
            hm.instructions.add(new VarInsnNode(ASTORE, 10));

            hm.instructions.add(hasPos);
            hm.instructions.add(new FrameNode(F_FULL, fS.length, fS, 0, new Object[]{}));
            hm.instructions.add(new VarInsnNode(ALOAD, 15));
            hm.instructions.add(new VarInsnNode(ALOAD, 0));
            hm.instructions.add(new VarInsnNode(ALOAD, 10));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "isSuffocating", "(L" + BLOCK_GETTER + ";L" + BLOCK_POS + ";)Z", false));
            hm.instructions.add(new JumpInsnNode(IFEQ, contZ));

            hm.instructions.add(new VarInsnNode(ALOAD, 11));
            hm.instructions.add(new JumpInsnNode(IFNONNULL, hasShape));
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new MethodInsnNode(INVOKESTATIC, SHAPES, "create", "(L" + AABB + ";)L" + VOXEL_SHAPE + ";", false));
            hm.instructions.add(new VarInsnNode(ASTORE, 11));

            hm.instructions.add(hasShape);
            hm.instructions.add(new FrameNode(F_FULL, fS.length, fS, 0, new Object[]{}));
            hm.instructions.add(new VarInsnNode(ALOAD, 15));
            hm.instructions.add(new VarInsnNode(ALOAD, 0));
            hm.instructions.add(new VarInsnNode(ALOAD, 10));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getCollisionShape", "(L" + BLOCK_GETTER + ";L" + BLOCK_POS + ";)L" + VOXEL_SHAPE + ";", false));
            hm.instructions.add(new VarInsnNode(ALOAD, 2));
            hm.instructions.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
            hm.instructions.add(new VarInsnNode(ALOAD, 2));
            hm.instructions.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
            hm.instructions.add(new VarInsnNode(ALOAD, 2));
            hm.instructions.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, VOXEL_SHAPE, "move", "(DDD)L" + VOXEL_SHAPE + ";", false));
            hm.instructions.add(new VarInsnNode(ALOAD, 11));
            hm.instructions.add(new FieldInsnNode(GETSTATIC, BOOLEAN_OP, "AND", "L" + BOOLEAN_OP + ";"));
            hm.instructions.add(new MethodInsnNode(INVOKESTATIC, SHAPES, "joinIsNotEmpty", "(L" + VOXEL_SHAPE + ";L" + VOXEL_SHAPE + ";L" + BOOLEAN_OP + ";)Z", false));
            hm.instructions.add(new JumpInsnNode(IFEQ, contZ));
            hm.instructions.add(new InsnNode(ICONST_1));
            hm.instructions.add(new InsnNode(IRETURN));

            hm.instructions.add(contZ);
            hm.instructions.add(new FrameNode(F_FULL, fZ.length, fZ, 0, new Object[]{}));
            hm.instructions.add(new IincInsnNode(14, 1));
            hm.instructions.add(new JumpInsnNode(GOTO, loopZ));

            hm.instructions.add(endZ);
            hm.instructions.add(new FrameNode(F_FULL, fY.length, fY, 0, new Object[]{}));
            hm.instructions.add(new IincInsnNode(13, 1));
            hm.instructions.add(new JumpInsnNode(GOTO, loopY));

            hm.instructions.add(endY);
            hm.instructions.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
            hm.instructions.add(new IincInsnNode(12, 1));
            hm.instructions.add(new JumpInsnNode(GOTO, loopX));

            hm.instructions.add(endX);
            hm.instructions.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
            hm.instructions.add(new InsnNode(ICONST_0));
            hm.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(hm);
        }

        // Match getBlockStates(AABB) .. Stream.anyMatch(Predicate)Z
        int hits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode m1 && m1.owner.equals(LEVEL) && m1.name.equals("getBlockStates")
                    && m1.desc.equals("(L" + AABB + ";)L" + STREAM + ";")) {
                List<AbstractInsnNode> toRemove = new ArrayList<>();
                toRemove.add(m1);
                AbstractInsnNode cur = nextReal(m1);
                boolean matched = false;
                for (int k = 0; cur != null && k < 12; k++, cur = nextReal(cur)) {
                    toRemove.add(cur);
                    if (cur instanceof MethodInsnNode mEnd && mEnd.owner.equals(STREAM) && mEnd.name.equals("anyMatch")) {
                        matched = true;
                        break;
                    }
                }
                if (matched) {
                    mn.instructions.insertBefore(m1, new VarInsnNode(ALOAD, vec3Local));
                    mn.instructions.insertBefore(m1, new MethodInsnNode(INVOKESTATIC, cn.name, hName, hDesc, false));
                    for (AbstractInsnNode r : toRemove) mn.instructions.remove(r);
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("AM opaque-block stream miss in " + cn.name + "#" + mn.name + ": " + hits);
    }

    private static void patchBlockEndPirateFlag(ClassNode cn) {
        String rsrc = "net/minecraft/util/RandomSource";
        MethodNode mn = requireMethod(cn, "animateTick", "(L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";L" + rsrc + ";)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode end = new LabelNode();
        mn.instructions.add(new VarInsnNode(ALOAD, 4));
        mn.instructions.add(new InsnNode(ICONST_5));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, rsrc, "nextInt", "(I)I", true));
        mn.instructions.add(new JumpInsnNode(IFNE, end));

        // d0 = pos.getX() + 0.55D - (double)(random.nextFloat() * 0.1F)
        mn.instructions.add(new VarInsnNode(ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        mn.instructions.add(new InsnNode(I2D));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(0.55d)));
        mn.instructions.add(new InsnNode(DADD));
        mn.instructions.add(new VarInsnNode(ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, rsrc, "nextFloat", "()F", true));
        mn.instructions.add(new LdcInsnNode(Float.valueOf(0.1f)));
        mn.instructions.add(new InsnNode(FMUL));
        mn.instructions.add(new InsnNode(F2D));
        mn.instructions.add(new InsnNode(DSUB));
        mn.instructions.add(new VarInsnNode(DSTORE, 5));

        // d1 = pos.getY() + 0.55D - (double)(random.nextFloat() * 0.1F)
        mn.instructions.add(new VarInsnNode(ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        mn.instructions.add(new InsnNode(I2D));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(0.55d)));
        mn.instructions.add(new InsnNode(DADD));
        mn.instructions.add(new VarInsnNode(ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, rsrc, "nextFloat", "()F", true));
        mn.instructions.add(new LdcInsnNode(Float.valueOf(0.1f)));
        mn.instructions.add(new InsnNode(FMUL));
        mn.instructions.add(new InsnNode(F2D));
        mn.instructions.add(new InsnNode(DSUB));
        mn.instructions.add(new VarInsnNode(DSTORE, 7));

        // d2 = pos.getZ() + 0.55D - (double)(random.nextFloat() * 0.1F)
        mn.instructions.add(new VarInsnNode(ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        mn.instructions.add(new InsnNode(I2D));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(0.55d)));
        mn.instructions.add(new InsnNode(DADD));
        mn.instructions.add(new VarInsnNode(ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, rsrc, "nextFloat", "()F", true));
        mn.instructions.add(new LdcInsnNode(Float.valueOf(0.1f)));
        mn.instructions.add(new InsnNode(FMUL));
        mn.instructions.add(new InsnNode(F2D));
        mn.instructions.add(new InsnNode(DSUB));
        mn.instructions.add(new VarInsnNode(DSTORE, 9));

        // d3 = (double)(0.4F - (random.nextFloat() + random.nextFloat()) * 0.4F)
        mn.instructions.add(new LdcInsnNode(Float.valueOf(0.4f)));
        mn.instructions.add(new VarInsnNode(ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, rsrc, "nextFloat", "()F", true));
        mn.instructions.add(new VarInsnNode(ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, rsrc, "nextFloat", "()F", true));
        mn.instructions.add(new InsnNode(FADD));
        mn.instructions.add(new LdcInsnNode(Float.valueOf(0.4f)));
        mn.instructions.add(new InsnNode(FMUL));
        mn.instructions.add(new InsnNode(FSUB));
        mn.instructions.add(new InsnNode(F2D));
        mn.instructions.add(new VarInsnNode(DSTORE, 11));

        // level.addParticle(ParticleTypes.END_ROD, d0, d1 + d3, d2, g*0.005, g*0.005, g*0.005)
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/core/particles/ParticleTypes", "END_ROD", "Lnet/minecraft/core/particles/SimpleParticleType;"));
        mn.instructions.add(new VarInsnNode(DLOAD, 5));
        mn.instructions.add(new VarInsnNode(DLOAD, 7));
        mn.instructions.add(new VarInsnNode(DLOAD, 11));
        mn.instructions.add(new InsnNode(DADD));
        mn.instructions.add(new VarInsnNode(DLOAD, 9));
        for (int g = 0; g < 3; g++) {
            mn.instructions.add(new VarInsnNode(ALOAD, 4));
            mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, rsrc, "nextGaussian", "()D", true));
            mn.instructions.add(new LdcInsnNode(Double.valueOf(0.005d)));
            mn.instructions.add(new InsnNode(DMUL));
        }
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "addParticle", "(Lnet/minecraft/core/particles/ParticleOptions;DDDDDD)V", false));

        mn.instructions.add(end);
        mn.instructions.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, BLOCK_STATE, LEVEL, BLOCK_POS, rsrc}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(RETURN));
    }

    // ==================== 3. CATACLYSM ====================

    private static void transformCataclysm(ClassNode cn) {
        switch (cn.name) {
            case "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Abyss_Blast_Entity",
                 "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Portal_Abyss_Blast_Entity",
                 "com/github/L_Ender/cataclysm/entity/projectile/Death_Laser_Beam_Entity" -> {
                MethodNode mn = requireMethod(cn, "tick", "()V");
                if (guardGetBlockStateCalls(cn, mn, true) < 1) throw new IllegalStateException("Cataclysm beam guard miss: " + cn.name);
            }
            case "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/IABossMonsters/Scylla/Scylla_Entity" -> {
                MethodNode mn = requireMethod(cn, "aiStep", "()V");
                if (guardGetBlockStateCalls(cn, mn, false) < 1) throw new IllegalStateException("Scylla_Entity guard miss");
            }
            case "com/github/L_Ender/cataclysm/entity/projectile/Octo_Ink_Entity" -> {
                MethodNode mn = requireMethod(cn, "tick", "()V");
                if (replaceGetBlockStatesNoneMatchAir(cn, mn) != 1) throw new IllegalStateException("Octo_Ink_Entity noneAir miss");
            }
            default -> throw new IllegalStateException("Unexpected Cataclysm class: " + cn.name);
        }
    }

    // ==================== 4. ICE AND FIRE ====================

    private static void transformIceAndFire(ClassNode cn) {
        switch (cn.name) {
            case "com/github/alexthe666/iceandfire/pathfinding/PathNavigateDeathWormLand" -> patchDeathWormNav(cn);
            case "com/github/alexthe666/iceandfire/world/gen/WorldGenCyclopsCave",
                 "com/github/alexthe666/iceandfire/world/gen/WorldGenMyrmexDecoration",
                 "com/github/alexthe666/iceandfire/world/gen/WorldGenMyrmexHive",
                 "com/github/alexthe666/iceandfire/world/gen/WorldGenRoostBoulder",
                 "com/github/alexthe666/iceandfire/world/gen/WorldGenRoostGoldPile",
                 "com/github/alexthe666/iceandfire/world/gen/WorldGenRoostPile",
                 "com/github/alexthe666/iceandfire/world/gen/WorldGenRoostSpike" -> {
                if (replaceAllBcsToSetIterators(cn) < 1) throw new IllegalStateException("IaF WorldGen BCS+toSet miss: " + cn.name);
            }
            case "com/github/alexthe666/iceandfire/world/gen/WorldGenDragonRoosts" -> {
                if (replaceAllBcsToSetIterators(cn) < 2) throw new IllegalStateException("WorldGenDragonRoosts BCS+toSet miss");
                if (replaceNewRandomWithTlr(requireMethod(cn, "place", null)) != 1) throw new IllegalStateException("WorldGenDragonRoosts Random miss");
            }
            case "com/github/alexthe666/iceandfire/world/gen/WorldGenHydraCave" -> {
                if (replaceAllBcsToSetIterators(cn) < 3) throw new IllegalStateException("WorldGenHydraCave BCS+toSet miss");
                if (replaceDirectionValues(cn, requireMethod(cn, "place", null)) < 1) throw new IllegalStateException("WorldGenHydraCave dirs miss");
            }
            case "com/github/alexthe666/iceandfire/entity/EntityDragonBase" -> {
                if (replaceBetweenClosedStreamForEach(requireMethod(cn, "breakBlocks", "(Z)V")) != 1) {
                    throw new IllegalStateException("EntityDragonBase breakBlocks BCS miss");
                }
            }
            case "com/github/alexthe666/iceandfire/entity/IafDragonDestructionManager" -> {
                int c = replaceBetweenClosedStreamForEach(requireMethod(cn, "destroyAreaCharge", null));
                c += replaceBetweenClosedStreamForEach(requireMethod(cn, "destroyBlocks", null));
                if (c != 3) throw new IllegalStateException("IafDragonDestructionManager BCS miss: " + c);
            }
            case "com/github/alexthe666/iceandfire/client/render/entity/layer/LayerDragonBanner" -> patchLayerDragonBanner(cn);
            case "com/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforge" -> patchTileEntityDragonforge(cn);
            default -> throw new IllegalStateException("Unexpected IaF class: " + cn.name);
        }
    }

    private static void patchDeathWormNav(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "isPositionClear", null);
        int hits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode m1 && m1.owner.equals(BLOCK_POS) && m1.name.equals("betweenClosedStream")) {
                AbstractInsnNode n2 = nextReal(m1); // Collectors.toList
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // Stream.collect
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null; // CHECKCAST List
                AbstractInsnNode n5 = n4 != null ? nextReal(n4) : null; // List.iterator
                if (n2 instanceof MethodInsnNode m2 && m2.owner.equals(COLLECTORS) && m2.name.equals("toList")
                        && n3 instanceof MethodInsnNode m3 && m3.name.equals("collect")
                        && n4 instanceof TypeInsnNode t4 && t4.getOpcode() == CHECKCAST && t4.desc.equals(LIST)
                        && n5 instanceof MethodInsnNode m5 && m5.owner.equals(LIST) && m5.name.equals("iterator")) {
                    mn.instructions.insertBefore(m1, new MethodInsnNode(INVOKESTATIC, BLOCK_POS, "betweenClosed", "(L" + BLOCK_POS + ";L" + BLOCK_POS + ";)L" + ITERABLE + ";", false));
                    mn.instructions.insertBefore(m1, new MethodInsnNode(INVOKEINTERFACE, ITERABLE, "iterator", "()L" + ITERATOR + ";", true));
                    mn.instructions.remove(m1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    mn.instructions.remove(n4);
                    mn.instructions.remove(n5);
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("PathNavigateDeathWormLand BCS miss: " + hits);
    }

    private static int replaceAllBcsToSetIterators(ClassNode cn) {
        int total = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode m1
                        && m1.owner.equals(BLOCK_POS)
                        && m1.name.equals("betweenClosedStream")
                        && m1.desc.equals("(L" + BLOCK_POS + ";L" + BLOCK_POS + ";)L" + STREAM + ";")) {
                    AbstractInsnNode n2 = nextReal(m1); // INDY apply (BlockPos::immutable)
                    AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // Stream.map
                    AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null; // Collectors.toSet
                    AbstractInsnNode n5 = n4 != null ? nextReal(n4) : null; // Stream.collect
                    AbstractInsnNode n6 = n5 != null ? nextReal(n5) : null; // CHECKCAST Set
                    AbstractInsnNode n7 = n6 != null ? nextReal(n6) : null; // Set.iterator
                    if (n2 instanceof InvokeDynamicInsnNode
                            && n3 instanceof MethodInsnNode m3 && m3.owner.equals(STREAM) && m3.name.equals("map")
                            && n4 instanceof MethodInsnNode m4 && m4.owner.equals(COLLECTORS) && m4.name.equals("toSet")
                            && n5 instanceof MethodInsnNode m5 && m5.owner.equals(STREAM) && m5.name.equals("collect")
                            && n6 instanceof TypeInsnNode t6 && t6.getOpcode() == CHECKCAST && t6.desc.equals(SET)
                            && n7 instanceof MethodInsnNode m7 && m7.owner.equals(SET) && m7.name.equals("iterator")) {
                        mn.instructions.insertBefore(m1, new MethodInsnNode(INVOKESTATIC, BLOCK_POS, "betweenClosed", "(L" + BLOCK_POS + ";L" + BLOCK_POS + ";)L" + ITERABLE + ";", false));
                        mn.instructions.insertBefore(m1, new MethodInsnNode(INVOKEINTERFACE, ITERABLE, "iterator", "()L" + ITERATOR + ";", true));
                        mn.instructions.remove(m1);
                        mn.instructions.remove(n2);
                        mn.instructions.remove(n3);
                        mn.instructions.remove(n4);
                        mn.instructions.remove(n5);
                        mn.instructions.remove(n6);
                        mn.instructions.remove(n7);
                        total++;
                    }
                }
            }
        }
        return total;
    }

    private static void patchLayerDragonBanner(ClassNode cn) {
        String dragon = "com/github/alexthe666/iceandfire/entity/EntityDragonBase";
        String modBox = "dev/vladeezyy/rampart/client/model/AdvancedModelBox";
        String stackCls = "net/minecraft/world/item/ItemStack";
        String handCls = "net/minecraft/world/InteractionHand";

        // 1. oalgo$hasBanner(EntityDragonBase)Z
        MethodNode hasBanner = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$hasBanner", "(L" + dragon + ";)Z", null, null);
        LabelNode retFalse = new LabelNode();
        hasBanner.instructions.add(new VarInsnNode(ALOAD, 0));
        hasBanner.instructions.add(new FieldInsnNode(GETSTATIC, handCls, "OFF_HAND", "L" + handCls + ";"));
        hasBanner.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dragon, "getItemInHand", "(L" + handCls + ";)L" + stackCls + ";", false));
        hasBanner.instructions.add(new VarInsnNode(ASTORE, 1));
        hasBanner.instructions.add(new VarInsnNode(ALOAD, 1));
        hasBanner.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, stackCls, "isEmpty", "()Z", false));
        hasBanner.instructions.add(new JumpInsnNode(IFNE, retFalse));
        hasBanner.instructions.add(new VarInsnNode(ALOAD, 1));
        hasBanner.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, stackCls, "getItem", "()Lnet/minecraft/world/item/Item;", false));
        hasBanner.instructions.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/item/BannerItem"));
        hasBanner.instructions.add(new InsnNode(IRETURN));
        hasBanner.instructions.add(retFalse);
        hasBanner.instructions.add(new FrameNode(F_FULL, 2, new Object[]{dragon, stackCls}, 0, new Object[]{}));
        hasBanner.instructions.add(new InsnNode(ICONST_0));
        hasBanner.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(hasBanner);

        // 2. oalgo$findBodyUpper(Iterable)AdvancedModelBox
        MethodNode findBox = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$findBodyUpper", "(L" + ITERABLE + ";)L" + modBox + ";", null, null);
        LabelNode loop = new LabelNode(), done = new LabelNode();
        findBox.instructions.add(new VarInsnNode(ALOAD, 0));
        findBox.instructions.add(new MethodInsnNode(INVOKEINTERFACE, ITERABLE, "iterator", "()L" + ITERATOR + ";", true));
        findBox.instructions.add(new VarInsnNode(ASTORE, 1));
        findBox.instructions.add(loop);
        findBox.instructions.add(new FrameNode(F_FULL, 2, new Object[]{ITERABLE, ITERATOR}, 0, new Object[]{}));
        findBox.instructions.add(new VarInsnNode(ALOAD, 1));
        findBox.instructions.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
        findBox.instructions.add(new JumpInsnNode(IFEQ, done));
        findBox.instructions.add(new VarInsnNode(ALOAD, 1));
        findBox.instructions.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
        findBox.instructions.add(new VarInsnNode(ASTORE, 2));
        findBox.instructions.add(new VarInsnNode(ALOAD, 2));
        findBox.instructions.add(new TypeInsnNode(INSTANCEOF, modBox));
        findBox.instructions.add(new JumpInsnNode(IFEQ, loop));
        findBox.instructions.add(new VarInsnNode(ALOAD, 2));
        findBox.instructions.add(new TypeInsnNode(CHECKCAST, modBox));
        findBox.instructions.add(new VarInsnNode(ASTORE, 3));
        findBox.instructions.add(new LdcInsnNode("BodyUpper"));
        findBox.instructions.add(new VarInsnNode(ALOAD, 3));
        findBox.instructions.add(new FieldInsnNode(GETFIELD, modBox, "boxName", "Ljava/lang/String;"));
        findBox.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(L" + OBJECT + ";)Z", false));
        findBox.instructions.add(new JumpInsnNode(IFEQ, loop));
        findBox.instructions.add(new VarInsnNode(ALOAD, 3));
        findBox.instructions.add(new InsnNode(ARETURN));
        findBox.instructions.add(done);
        findBox.instructions.add(new FrameNode(F_FULL, 2, new Object[]{ITERABLE, ITERATOR}, 0, new Object[]{}));
        findBox.instructions.add(new InsnNode(ACONST_NULL));
        findBox.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(findBox);

        // 3. Patch submit(...)
        String submitDesc = "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILcom/github/alexthe666/iceandfire/client/render/entity/IafMobRenderState;L" + dragon + ";)V";
        MethodNode submit = requireMethod(cn, "submit", submitDesc);
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 5));
        guard.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$hasBanner", "(L" + dragon + ";)Z", false));
        guard.add(new JumpInsnNode(IFNE, cont));
        guard.add(new InsnNode(RETURN));
        guard.add(cont);
        guard.add(new FrameNode(F_FULL, 6, new Object[]{
            cn.name, "com/mojang/blaze3d/vertex/PoseStack",
            "net/minecraft/client/renderer/SubmitNodeCollector", INTEGER,
            "com/github/alexthe666/iceandfire/client/render/entity/IafMobRenderState", dragon
        }, 0, new Object[]{}));
        submit.instructions.insert(guard);

        // Replace spliterator .. checkcast AdvancedModelBox with oalgo$findBodyUpper
        int streamHits = 0;
        for (AbstractInsnNode insn : submit.instructions.toArray()) {
            if (insn instanceof MethodInsnNode m1 && m1.owner.equals(ITERABLE) && m1.name.equals("spliterator")) {
                List<AbstractInsnNode> rem = new ArrayList<>();
                rem.add(m1);
                AbstractInsnNode cur = nextReal(m1);
                boolean matched = false;
                for (int k = 0; cur != null && k < 10; k++, cur = nextReal(cur)) {
                    rem.add(cur);
                    if (cur instanceof TypeInsnNode t && t.getOpcode() == CHECKCAST && t.desc.equals(modBox)) {
                        matched = true;
                        break;
                    }
                }
                if (matched) {
                    submit.instructions.insertBefore(m1, new MethodInsnNode(
                        INVOKESTATIC, cn.name, "oalgo$findBodyUpper", "(L" + ITERABLE + ";)L" + modBox + ";", false
                    ));
                    for (AbstractInsnNode r : rem) submit.instructions.remove(r);
                    streamHits++;
                }
            }
        }
        if (streamHits != 1) throw new IllegalStateException("LayerDragonBanner stream miss: " + streamHits);

        // 4. Null-guard postRender(AdvancedModelBox, PoseStack, float)V
        MethodNode pr = requireMethod(cn, "postRender", "(L" + modBox + ";Lcom/mojang/blaze3d/vertex/PoseStack;F)V");
        LabelNode prCont = new LabelNode();
        InsnList prGuard = new InsnList();
        prGuard.add(new VarInsnNode(ALOAD, 1));
        prGuard.add(new JumpInsnNode(IFNONNULL, prCont));
        prGuard.add(new InsnNode(RETURN));
        prGuard.add(prCont);
        prGuard.add(new FrameNode(F_FULL, 4, new Object[]{cn.name, modBox, "com/mojang/blaze3d/vertex/PoseStack", FLOAT}, 0, new Object[]{}));
        pr.instructions.insert(prGuard);
    }

    private static void patchTileEntityDragonforge(ClassNode cn) {
        MethodNode orig = requireMethod(cn, "getRecipes", "()L" + LIST + ";");
        // Capture exact FieldInsnNode owner for `level` from original method
        String levelFieldOwner = null;
        for (AbstractInsnNode insn : orig.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fin && fin.name.equals("level") && fin.desc.equals("L" + LEVEL + ";")) {
                levelFieldOwner = fin.owner;
                break;
            }
        }
        if (levelFieldOwner == null) throw new IllegalStateException("TileEntityDragonforge level field owner miss");

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$recipeCache", "[Ljava/lang/Object;", null, null));
        orig.name = "oalgo$computeRecipes";
        orig.access = (orig.access & ~(ACC_PUBLIC | ACC_PROTECTED)) | ACC_PRIVATE;

        String rmCls = "net/minecraft/world/item/crafting/RecipeManager";
        MethodNode wrapper = new MethodNode(ACC_PUBLIC, "getRecipes", "()L" + LIST + ";", orig.signature, null);
        LabelNode isSrv = new LabelNode(), miss = new LabelNode();
        // locals: 0=this, 1=Level, 2=RecipeManager, 3=Object[], 4=List
        wrapper.instructions.add(new VarInsnNode(ALOAD, 0));
        wrapper.instructions.add(new FieldInsnNode(GETFIELD, levelFieldOwner, "level", "L" + LEVEL + ";"));
        wrapper.instructions.add(new VarInsnNode(ASTORE, 1));
        wrapper.instructions.add(new VarInsnNode(ALOAD, 1));
        wrapper.instructions.add(new TypeInsnNode(INSTANCEOF, SERVER_LEVEL));
        wrapper.instructions.add(new JumpInsnNode(IFNE, isSrv));
        wrapper.instructions.add(new MethodInsnNode(INVOKESTATIC, "dev/vladeezyy/iceandfire/platform/ClientRecipes", "dragonForge", "()L" + LIST + ";", false));
        wrapper.instructions.add(new InsnNode(ARETURN));

        wrapper.instructions.add(isSrv);
        wrapper.instructions.add(new FrameNode(F_FULL, 2, new Object[]{cn.name, LEVEL}, 0, new Object[]{}));
        wrapper.instructions.add(new VarInsnNode(ALOAD, 1));
        wrapper.instructions.add(new TypeInsnNode(CHECKCAST, SERVER_LEVEL));
        wrapper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER_LEVEL, "recipeAccess", "()L" + rmCls + ";", false));
        wrapper.instructions.add(new VarInsnNode(ASTORE, 2));
        wrapper.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$recipeCache", "[Ljava/lang/Object;"));
        wrapper.instructions.add(new VarInsnNode(ASTORE, 3));
        wrapper.instructions.add(new VarInsnNode(ALOAD, 3));
        wrapper.instructions.add(new JumpInsnNode(IFNULL, miss));
        wrapper.instructions.add(new VarInsnNode(ALOAD, 3));
        wrapper.instructions.add(new InsnNode(ICONST_0));
        wrapper.instructions.add(new InsnNode(AALOAD));
        wrapper.instructions.add(new TypeInsnNode(CHECKCAST, WEAK_REF));
        wrapper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, WEAK_REF, "get", "()L" + OBJECT + ";", false));
        wrapper.instructions.add(new VarInsnNode(ALOAD, 2));
        wrapper.instructions.add(new JumpInsnNode(IF_ACMPNE, miss));
        wrapper.instructions.add(new VarInsnNode(ALOAD, 3));
        wrapper.instructions.add(new InsnNode(ICONST_1));
        wrapper.instructions.add(new InsnNode(AALOAD));
        wrapper.instructions.add(new TypeInsnNode(CHECKCAST, LIST));
        wrapper.instructions.add(new InsnNode(ARETURN));

        wrapper.instructions.add(miss);
        wrapper.instructions.add(new FrameNode(F_FULL, 4, new Object[]{cn.name, LEVEL, rmCls, "[Ljava/lang/Object;"}, 0, new Object[]{}));
        wrapper.instructions.add(new VarInsnNode(ALOAD, 0));
        wrapper.instructions.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "oalgo$computeRecipes", "()L" + LIST + ";", false));
        wrapper.instructions.add(new VarInsnNode(ASTORE, 4));
        wrapper.instructions.add(new InsnNode(ICONST_2));
        wrapper.instructions.add(new TypeInsnNode(ANEWARRAY, OBJECT));
        wrapper.instructions.add(new InsnNode(DUP));
        wrapper.instructions.add(new InsnNode(ICONST_0));
        wrapper.instructions.add(new TypeInsnNode(NEW, WEAK_REF));
        wrapper.instructions.add(new InsnNode(DUP));
        wrapper.instructions.add(new VarInsnNode(ALOAD, 2));
        wrapper.instructions.add(new MethodInsnNode(INVOKESPECIAL, WEAK_REF, "<init>", "(L" + OBJECT + ";)V", false));
        wrapper.instructions.add(new InsnNode(AASTORE));
        wrapper.instructions.add(new InsnNode(DUP));
        wrapper.instructions.add(new InsnNode(ICONST_1));
        wrapper.instructions.add(new VarInsnNode(ALOAD, 4));
        wrapper.instructions.add(new InsnNode(AASTORE));
        wrapper.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$recipeCache", "[Ljava/lang/Object;"));
        wrapper.instructions.add(new VarInsnNode(ALOAD, 4));
        wrapper.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(wrapper);
    }

    // ==================== 5. BOMD ====================

    private static void transformBomd(ClassNode cn) {
        switch (cn.name) {
            case "com/cerbon/bosses_of_mass_destruction/entity/custom/obsidilith/ObsidilithEntity" -> {
                MethodNode mn = requireMethod(cn, "serverTick", "(L" + SERVER_LEVEL + ";)V");
                if (replaceNewRandomWithTlr(mn) != 1) throw new IllegalStateException("ObsidilithEntity Random miss");
            }
            case "com/cerbon/bosses_of_mass_destruction/entity/ai/TargetSwitcher" -> patchBomdTargetSwitcher(cn);
            case "com/cerbon/cerbons_api/api/general/data/WeakHashPredicate" -> patchWeakHashPredicate(cn);
            default -> throw new IllegalStateException("Unexpected BOMD class: " + cn.name);
        }
    }

    private static void patchBomdTargetSwitcher(ClassNode cn) {
        String dmgMem = "com/cerbon/bosses_of_mass_destruction/entity/damage/DamageMemory";
        String dmgHist = dmgMem + "$DamageHistory";
        String dmgSrc = "net/minecraft/world/damagesource/DamageSource";
        MethodNode mn = requireMethod(cn, "trySwitchTarget", "()V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        // locals: 0=this, 1=List, 2=size(I), 3=tickCount(I), 4=HashMap, 5=best(Entity), 6-7=bestDmg(D),
        //         8=i(I), 9=h(DamageHistory), 10=attacker(Entity), 11=prev(Double), 12-13=sum(D)
        LabelNode loop = new LabelNode(), endLoop = new LabelNode(), cont = new LabelNode();
        LabelNode hasMap = new LabelNode(), prevZero = new LabelNode(), havePrev = new LabelNode();
        LabelNode doSetBest = new LabelNode(), done = new LabelNode();

        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "damageMemory", "L" + dmgMem + ";"));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dmgMem, "getDamageHistory", "()L" + LIST + ";", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 1));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        mn.instructions.add(new VarInsnNode(ISTORE, 2));
        LabelNode nonEmpty = new LabelNode();
        mn.instructions.add(new VarInsnNode(ILOAD, 2));
        mn.instructions.add(new JumpInsnNode(IFNE, nonEmpty));
        mn.instructions.add(new InsnNode(RETURN));

        mn.instructions.add(nonEmpty);
        mn.instructions.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, LIST, INTEGER}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "entity", "L" + MOB + ";"));
        mn.instructions.add(new FieldInsnNode(GETFIELD, MOB, "tickCount", "I"));
        mn.instructions.add(new VarInsnNode(ISTORE, 3));
        mn.instructions.add(new InsnNode(ACONST_NULL));
        mn.instructions.add(new VarInsnNode(ASTORE, 4));
        mn.instructions.add(new InsnNode(ACONST_NULL));
        mn.instructions.add(new VarInsnNode(ASTORE, 5));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(-1.0d)));
        mn.instructions.add(new VarInsnNode(DSTORE, 6));
        mn.instructions.add(new InsnNode(ICONST_0));
        mn.instructions.add(new VarInsnNode(ISTORE, 8));

        // Note DOUBLE occupies slots 6-7 -> 1 entry in FrameNode!
        Object[] fLoop = {cn.name, LIST, INTEGER, INTEGER, HASH_MAP, ENTITY, DOUBLE, INTEGER};
        Object[] fAtt = {cn.name, LIST, INTEGER, INTEGER, HASH_MAP, ENTITY, DOUBLE, INTEGER, dmgHist, ENTITY};
        Object[] fPrev = {cn.name, LIST, INTEGER, INTEGER, HASH_MAP, ENTITY, DOUBLE, INTEGER, dmgHist, ENTITY, "java/lang/Double"};
        Object[] fSum = {cn.name, LIST, INTEGER, INTEGER, HASH_MAP, ENTITY, DOUBLE, INTEGER, dmgHist, ENTITY, "java/lang/Double", DOUBLE};

        mn.instructions.add(loop);
        mn.instructions.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ILOAD, 8));
        mn.instructions.add(new VarInsnNode(ILOAD, 2));
        mn.instructions.add(new JumpInsnNode(IF_ICMPGE, endLoop));

        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new VarInsnNode(ILOAD, 8));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)L" + OBJECT + ";", true));
        mn.instructions.add(new TypeInsnNode(CHECKCAST, dmgHist));
        mn.instructions.add(new VarInsnNode(ASTORE, 9));

        // if (h.ageWhenDamaged() + 600 < tickCount) continue;
        mn.instructions.add(new VarInsnNode(ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dmgHist, "ageWhenDamaged", "()I", false));
        mn.instructions.add(new IntInsnNode(SIPUSH, 600));
        mn.instructions.add(new InsnNode(IADD));
        mn.instructions.add(new VarInsnNode(ILOAD, 3));
        mn.instructions.add(new JumpInsnNode(IF_ICMPLT, cont));

        // Entity attacker = h.source().getEntity();
        mn.instructions.add(new VarInsnNode(ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dmgHist, "source", "()L" + dmgSrc + ";", false));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dmgSrc, "getEntity", "()L" + ENTITY + ";", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 10));
        mn.instructions.add(new VarInsnNode(ALOAD, 10));
        mn.instructions.add(new JumpInsnNode(IFNULL, cont));

        // if (!this.filterTargetableEntities(h)) continue;
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new VarInsnNode(ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "filterTargetableEntities", "(L" + dmgHist + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, cont));

        // if (totals == null) totals = new HashMap<>(4);
        mn.instructions.add(new VarInsnNode(ALOAD, 4));
        mn.instructions.add(new JumpInsnNode(IFNONNULL, hasMap));
        mn.instructions.add(new TypeInsnNode(NEW, HASH_MAP));
        mn.instructions.add(new InsnNode(DUP));
        mn.instructions.add(new InsnNode(ICONST_4));
        mn.instructions.add(new MethodInsnNode(INVOKESPECIAL, HASH_MAP, "<init>", "(I)V", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 4));

        mn.instructions.add(hasMap);
        mn.instructions.add(new FrameNode(F_FULL, fAtt.length, fAtt, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ALOAD, 4));
        mn.instructions.add(new VarInsnNode(ALOAD, 10));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, HASH_MAP, "get", "(L" + OBJECT + ";)L" + OBJECT + ";", false));
        mn.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/Double"));
        mn.instructions.add(new VarInsnNode(ASTORE, 11));
        mn.instructions.add(new VarInsnNode(ALOAD, 11));
        mn.instructions.add(new JumpInsnNode(IFNULL, prevZero));
        mn.instructions.add(new VarInsnNode(ALOAD, 11));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        mn.instructions.add(new JumpInsnNode(GOTO, havePrev));

        mn.instructions.add(prevZero);
        mn.instructions.add(new FrameNode(F_FULL, fPrev.length, fPrev, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(DCONST_0));

        mn.instructions.add(havePrev);
        mn.instructions.add(new FrameNode(F_FULL, fPrev.length, fPrev, 1, new Object[]{DOUBLE}));
        mn.instructions.add(new VarInsnNode(ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dmgHist, "amount", "()F", false));
        mn.instructions.add(new InsnNode(F2D));
        mn.instructions.add(new InsnNode(DADD));
        mn.instructions.add(new VarInsnNode(DSTORE, 12));

        mn.instructions.add(new VarInsnNode(ALOAD, 4));
        mn.instructions.add(new VarInsnNode(ALOAD, 10));
        mn.instructions.add(new VarInsnNode(DLOAD, 12));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "valueOf", "(D)Ljava/lang/Double;", false));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, HASH_MAP, "put", "(L" + OBJECT + ";L" + OBJECT + ";)L" + OBJECT + ";", false));
        mn.instructions.add(new InsnNode(POP));

        // if (best == null || sum > bestDmg)
        mn.instructions.add(new VarInsnNode(ALOAD, 5));
        mn.instructions.add(new JumpInsnNode(IFNULL, doSetBest));
        mn.instructions.add(new VarInsnNode(DLOAD, 12));
        mn.instructions.add(new VarInsnNode(DLOAD, 6));
        mn.instructions.add(new InsnNode(DCMPG));
        mn.instructions.add(new JumpInsnNode(IFLE, cont));

        mn.instructions.add(doSetBest);
        mn.instructions.add(new FrameNode(F_FULL, fSum.length, fSum, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ALOAD, 10));
        mn.instructions.add(new VarInsnNode(ASTORE, 5));
        mn.instructions.add(new VarInsnNode(DLOAD, 12));
        mn.instructions.add(new VarInsnNode(DSTORE, 6));

        mn.instructions.add(cont);
        mn.instructions.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(8, 1));
        mn.instructions.add(new JumpInsnNode(GOTO, loop));

        mn.instructions.add(endLoop);
        mn.instructions.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ALOAD, 5));
        mn.instructions.add(new JumpInsnNode(IFNULL, done));
        mn.instructions.add(new VarInsnNode(ALOAD, 5));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "entity", "L" + MOB + ";"));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MOB, "getTarget", "()L" + LIVING + ";", false));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "equals", "(L" + OBJECT + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(IFNE, done));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "entity", "L" + MOB + ";"));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MOB, "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        mn.instructions.add(new InsnNode(ICONST_2));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
        mn.instructions.add(new JumpInsnNode(IFNE, done));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "entity", "L" + MOB + ";"));
        mn.instructions.add(new VarInsnNode(ALOAD, 5));
        mn.instructions.add(new TypeInsnNode(CHECKCAST, LIVING));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MOB, "setTarget", "(L" + LIVING + ";)V", false));

        mn.instructions.add(done);
        mn.instructions.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(RETURN));
    }

    private static void patchWeakHashPredicate(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "test", "(L" + OBJECT + ";)Z");
        mn.access |= ACC_SYNCHRONIZED;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        String whm = "java/util/WeakHashMap";
        String sup = "java/util/function/Supplier";
        LabelNode hit = new LabelNode();

        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "conditionals", "L" + whm + ";"));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, whm, "get", "(L" + OBJECT + ";)L" + OBJECT + ";", false));
        mn.instructions.add(new TypeInsnNode(CHECKCAST, sup));
        mn.instructions.add(new VarInsnNode(ASTORE, 2));
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(IFNONNULL, hit));

        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "predicateFactory", "L" + sup + ";"));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, sup, "get", "()L" + OBJECT + ";", true));
        mn.instructions.add(new TypeInsnNode(CHECKCAST, sup));
        mn.instructions.add(new VarInsnNode(ASTORE, 2));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "conditionals", "L" + whm + ";"));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, whm, "put", "(L" + OBJECT + ";L" + OBJECT + ";)L" + OBJECT + ";", false));
        mn.instructions.add(new InsnNode(POP));

        mn.instructions.add(hit);
        mn.instructions.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, OBJECT, sup}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, sup, "get", "()L" + OBJECT + ";", true));
        mn.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        mn.instructions.add(new InsnNode(IRETURN));
    }
}
"""


def resolve_targets(target: Path) -> list[tuple[str, Path]]:
    if target.is_file():
        if target.name not in SLICE_TARGETS:
            raise FileNotFoundError(f"Unsupported JAR for patch_s50_jar_14_26_4.py: {target.name}")
        return [(target.name, target)]
    if target.is_dir():
        found: list[tuple[str, Path]] = []
        for jar_name in SLICE_TARGETS:
            p = target / jar_name
            if p.is_file():
                found.append((jar_name, p))
        if not found:
            raise FileNotFoundError(f"No slice JAR-14 files found in {target}")
        return found
    raise FileNotFoundError(f"Path not found: {target}")


def check_jar(jar_name: str, jar_path: Path) -> tuple[bool, list[str]]:
    missing: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for cls in SLICE_TARGETS[jar_name]:
            if cls not in names:
                missing.append(f"MISSING_CLASS:{cls}")
            elif MARKER_BYTES not in zf.read(cls):
                missing.append(cls)
    return (len(missing) == 0), missing


def compile_java_patcher(work_dir: Path, asm_cp: str) -> Path:
    javac, _ = find_java_tools()
    src = work_dir / "PatchS50Jar14.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    proc = subprocess.run(
        [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return work_dir


def apply_jar(jar_name: str, jar_path: Path, class_dir: Path, asm_cp: str) -> bool:
    ok, _ = check_jar(jar_name, jar_path)
    if ok:
        return False

    _, java = find_java_tools()
    targets = set(SLICE_TARGETS[jar_name])

    with tempfile.TemporaryDirectory(prefix="s50_jar14_") as td:
        tdir = Path(td)
        in_dir = tdir / "in"
        out_dir = tdir / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(jar_path, "r") as zin:
            for cls in sorted(targets):
                raw = zin.read(cls)
                dst = in_dir / cls
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(raw)

        proc = subprocess.run(
            [java, "-Xmx1G", "-cp", f"{class_dir}{os.pathsep}{asm_cp}", "PatchS50Jar14", jar_name, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Transformer failed on {jar_name}:\n{proc.stdout}\n{proc.stderr}")
        if proc.stdout.strip():
            print(proc.stdout.strip())

        replacements: dict[str, bytes] = {}
        for cls in sorted(targets):
            replacements[cls] = (out_dir / cls).read_bytes()

        tmp_jar = jar_path.with_name(jar_path.name + ".oalgo_tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
                seen: set[str] = set()
                for info in zin.infolist():
                    fn = info.filename
                    if fn in seen:
                        raise RuntimeError(f"Duplicate entry in {jar_name}: {fn}")
                    seen.add(fn)
                    if is_signature_entry(fn):
                        continue
                    data = replacements.get(fn)
                    if data is None:
                        data = zin.read(fn)
                    fn_low = fn.lower()
                    out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    if info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = info.compress_type
                    write_zip_entry(zout, out_info, data)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                try:
                    tmp_jar.unlink()
                except OSError:
                    pass
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Slice JAR-14 (Bosses & Megafauna) MC 26.4 / Java 25 bytecode patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="PATH", help="Check JAR or mods dir (exit 0 iff fully patched)")
    mode.add_argument("--apply", metavar="PATH", help="Apply patches in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    args = parser.parse_args()

    target = Path(args.check or args.apply)
    try:
        entries = resolve_targets(target)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check:
        all_ok = True
        for jar_name, jar_path in entries:
            ok, missing = check_jar(jar_name, jar_path)
            if ok:
                print(f"OK      {jar_name} ({len(SLICE_TARGETS[jar_name])} classes)")
            else:
                all_ok = False
                print(f"PENDING {jar_name} ({len(missing)}/{len(SLICE_TARGETS[jar_name])} unpatched: {missing[:3]})")
        return 0 if all_ok else 1

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="s50_jar14_javac_") as td:
            cls_dir = compile_java_patcher(Path(td), asm_cp)
            for jar_name, jar_path in entries:
                changed = apply_jar(jar_name, jar_path, cls_dir, asm_cp)
                print(f"{'PATCHED' if changed else 'ALREADY'} {jar_name}")
        # Post-apply verification
        for jar_name, jar_path in entries:
            ok, missing = check_jar(jar_name, jar_path)
            if not ok:
                print(f"ERROR: post-apply check failed for {jar_name}: {missing}", file=sys.stderr)
                return 2
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
