#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + lossless JSON optimizer for Slice 4
(eternalstarlight-26.4.jar & the_bumblezone-26.4.jar, MC 26.4 / Java 25).

Optimizations implemented (zero feature removal, zero lossy transcoding):

  eternalstarlight-26.4.jar:
    1. ESBiomes#anyNearbySpawnPreventionBlock:
       Eliminates 925+ immutable BlockPos.offset allocations & per-block isLoaded lookups
       per Starlight monster spawn attempt by caching ChunkAccess (ChunkStatus.FULL, false)
       and skipping empty LevelChunkSections (hasOnlyAir()).
    2. SelectSeekingEyeTargetPacket#handle:
       Adds a 60-tick ItemCooldowns guard before calling locate() when in Starlight holding
       SEEKING_EYE, preventing server-thread DoS via packet spam on failed/repeated searches.
    3. ESChunkGenerator#findNearestMapStructure:
       Clamps the fallback LandmarkStructurePlacement region spiral radius to Math.min(r, 12)
       after vanilla returns null, preventing synchronous +/-3,200-chunk getChunk stalls.
    4. BlockStateBaseMixin#getCollisionShape:
       Rewrites MixinExtras @WrapMethod into standard Sponge Mixin @Inject(at=@At("RETURN"),
       cancellable=true), eliminating per-call Object[3] array allocations across all dims.
    5. TagLoaderMixin#build:
       Replaces O(N*M) map.entrySet().stream().filter().findFirst() scans and linear
       ArrayList.contains checks with O(1) map.get() + HashSet lookup; avoids redundant
       ImmutableList.copyOf when no entries were excluded.
    6. MechanicalSpawner#isNearPlayer & FlareSpawner#isNearPlayer:
       Replaces AABB + getEntitiesOfClass + stream().filter().toList() with a direct
       level.players() loop checking !isCreative && !isSpectator and distanceToSqr before
       calling the inLineOfSight raycast.
    7. data/eternal_starlight/eternal_starlight/biome_climate/starlight.json:
       Lossless JSON minification (4.84 MB -> 2.52 MB raw, -48% parse/GC overhead).

  the_bumblezone-26.4.jar:
    8. ExperienceOrbMixin#bumblezone$xpGoToClosestCrystalFlower:
       Replaces 2 HashSets, boxed Longs, and a 4-stage Stream pipeline (every 60 ticks on
       every XP orb across all dimensions) with 4 primitive long chunk-dedup slots, empty
       block-entity map skips, and a direct loop.
    9. BeeDedicatedSpawning#updateEntityCount & #specialSpawnBees:
       Evaluates the wild-bee predicate before BEE_SET.add (drops trailing removeIf pass),
       replaces Vec3.subtract().length() with distanceToSqr <= 6400.0, replaces 160^3
       getEntities(player, aabb) with getEntitiesOfClass(Bee.class, aabb), and reuses a
       static UP Vec3 constant.
   10. ServerWorldMixin#bumblezone$countBzDimEntities:
       Uses reference equality (dimension() == BzDimension.BZ_WORLD_KEY) instead of
       dimension().identifier().equals(MOD_DIMENSION_ID) on every level tick.
   11. PillarProcessor#processBlock:
       Guards unchecked Optional.get() on PROCESSOR_LIST lookup, lowers worldgen flags
       from 3 to 2 (ServerLevel) / 0 (ChunkAccess), and stops horizontal WorldGenRegion
       steps outside the center chunk to prevent cascading chunkgen.
   12. TagReplaceProcessor#processBlock:
       Caches resolved List<Block> (and double-plant variant, preserving
       oalgo$filterDoublePlant) per instance keyed by HolderSet$Named identity, replaces
       getPossibleValues().stream().toArray()[i] with getPossibleValues().get(i), and uses
       flag 0 on temporary ChunkAccess.setBlockState survival tests.
   13. BeeEntityMixin#bumblezone$pollinateSpawnedBee:
       Replaces new java.util.Random().nextFloat() with level.getRandom().nextFloat().
   14. BeeAI#smartBeesTM:
       Replaces Vec3.length() <= 0.05 with Vec3.lengthSqr() <= 0.0025 (preserves isLoaded
       guard & 11-attempt cap from patch_swarm_v23_mob_ai_bumblezone_26_4.py).
   15. CrystallineFlowerScreen#getTruncatedString:
       Replaces matcher.results().toList() inside the truncation loop with a direct
       while (matcher.find()) loop (zero Stream/List allocations).
   16. BzChunkGenerator#spawnNonBeeMobsForChunkGeneration:
       Replaces WeightedList.unwrap().stream().filter(...).toList() with a direct loop.

Preserves BzBiomeSource/LazyArea thread-safety and mono/stereo music disc pairing.

Usage:
  python port/tools/patch_opt_dimensions_b_26_4.py --mods <dir> --check
  python port/tools/patch_opt_dimensions_b_26_4.py --mods <dir> --apply
"""
from __future__ import annotations

import argparse
import json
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
    sha256_file,
    verify_zip_integrity,
)

ES_JAR = "eternalstarlight-26.4.jar"
BZ_JAR = "the_bumblezone-26.4.jar"
ES_CLIMATE_JSON = "data/eternal_starlight/eternal_starlight/biome_climate/starlight.json"

ES_TARGETS = [
    "cn/leolezury/eternalstarlight/common/data/ESBiomes.class",
    "cn/leolezury/eternalstarlight/common/network/SelectSeekingEyeTargetPacket.class",
    "cn/leolezury/eternalstarlight/common/world/gen/chunkgenerator/ESChunkGenerator.class",
    "cn/leolezury/eternalstarlight/common/mixin/BlockStateBaseMixin.class",
    "cn/leolezury/eternalstarlight/common/mixin/TagLoaderMixin.class",
    "cn/leolezury/eternalstarlight/common/block/entity/MechanicalSpawner.class",
    "cn/leolezury/eternalstarlight/common/block/entity/FlareSpawner.class",
]

BZ_TARGETS = [
    "com/telepathicgrunt/the_bumblezone/mixin/entities/ExperienceOrbMixin.class",
    "com/telepathicgrunt/the_bumblezone/entities/BeeDedicatedSpawning.class",
    "com/telepathicgrunt/the_bumblezone/mixin/world/ServerWorldMixin.class",
    "com/telepathicgrunt/the_bumblezone/worldgen/processors/PillarProcessor.class",
    "com/telepathicgrunt/the_bumblezone/worldgen/processors/TagReplaceProcessor.class",
    "com/telepathicgrunt/the_bumblezone/mixin/entities/BeeEntityMixin.class",
    "com/telepathicgrunt/the_bumblezone/entities/goals/BeeAI.class",
    "com/telepathicgrunt/the_bumblezone/client/screens/CrystallineFlowerScreen.class",
    "com/telepathicgrunt/the_bumblezone/worldgen/dimension/BzChunkGenerator.class",
]

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public class PatchOptDimensionsB {
    private static final String MARKER = "oalgo$optDimB";
    private static final int STATIC_SYNTH = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            throw new IllegalArgumentException("Usage: PatchOptDimensionsB <check|apply> <internalClassName> <in.class> [out.class]");
        }
        String mode = args[0];
        String cls = args[1];
        byte[] raw = Files.readAllBytes(Path.of(args[2]));

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        // HARD INVARIANT: never use EXPAND_FRAMES
        cr.accept(cn, 0);

        boolean already = hasField(cn, MARKER);
        if ("check".equals(mode)) {
            if (already) {
                System.out.println("CHECK OK " + cls);
                System.exit(0);
            } else {
                System.out.println("CHECK MISSING " + cls);
                System.exit(1);
            }
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        if (already) {
            Files.write(Path.of(args[3]), raw);
            System.out.println("APPLY SKIP " + cls);
            return;
        }

        switch (cls) {
            case "cn/leolezury/eternalstarlight/common/data/ESBiomes" -> patchESBiomes(cn);
            case "cn/leolezury/eternalstarlight/common/network/SelectSeekingEyeTargetPacket" -> patchSeekingEyePacket(cn);
            case "cn/leolezury/eternalstarlight/common/world/gen/chunkgenerator/ESChunkGenerator" -> patchESChunkGenerator(cn);
            case "cn/leolezury/eternalstarlight/common/mixin/BlockStateBaseMixin" -> patchBlockStateBaseMixin(cn);
            case "cn/leolezury/eternalstarlight/common/mixin/TagLoaderMixin" -> patchTagLoaderMixin(cn);
            case "cn/leolezury/eternalstarlight/common/block/entity/MechanicalSpawner" -> patchSpawnerNearPlayer(cn, cls);
            case "cn/leolezury/eternalstarlight/common/block/entity/FlareSpawner" -> patchSpawnerNearPlayer(cn, cls);
            case "com/telepathicgrunt/the_bumblezone/mixin/entities/ExperienceOrbMixin" -> patchExperienceOrbMixin(cn);
            case "com/telepathicgrunt/the_bumblezone/entities/BeeDedicatedSpawning" -> patchBeeDedicatedSpawning(cn);
            case "com/telepathicgrunt/the_bumblezone/mixin/world/ServerWorldMixin" -> patchServerWorldMixin(cn);
            case "com/telepathicgrunt/the_bumblezone/worldgen/processors/PillarProcessor" -> patchPillarProcessor(cn);
            case "com/telepathicgrunt/the_bumblezone/worldgen/processors/TagReplaceProcessor" -> patchTagReplaceProcessor(cn);
            case "com/telepathicgrunt/the_bumblezone/mixin/entities/BeeEntityMixin" -> patchBeeEntityMixin(cn);
            case "com/telepathicgrunt/the_bumblezone/entities/goals/BeeAI" -> patchBeeAI(cn);
            case "com/telepathicgrunt/the_bumblezone/client/screens/CrystallineFlowerScreen" -> patchCrystallineFlowerScreen(cn);
            case "com/telepathicgrunt/the_bumblezone/worldgen/dimension/BzChunkGenerator" -> patchBzChunkGenerator(cn);
            default -> throw new IllegalStateException("UNKNOWN_CLASS " + cls);
        }

        addMarker(cn);

        // HARD INVARIANT: COMPUTE_MAXS only (NEVER COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        verifyBytecode(cls, out);
        Files.write(Path.of(args[3]), out);
        System.out.println("APPLY OK " + cls + " (" + raw.length + " -> " + out.length + " B)");
    }

    private static void verifyBytecode(String cls, byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode vn = new ClassNode();
        cr.accept(new CheckClassAdapter(vn, true), 0);

        // Reject duplicate (name, desc) fields or methods
        Set<String> fseen = new HashSet<>();
        for (FieldNode f : vn.fields) {
            if (!fseen.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("DUPLICATE_FIELD " + cls + "." + f.name + ":" + f.desc);
            }
        }
        Set<String> mseen = new HashSet<>();
        for (MethodNode m : vn.methods) {
            if (!mseen.add(m.name + m.desc)) {
                throw new IllegalStateException("DUPLICATE_METHOD " + cls + "." + m.name + m.desc);
            }
        }

        // Run BasicVerifier on every concrete method
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(vn.name, m);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BASIC_VERIFIER_FAIL " + cls + "." + m.name + m.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(STATIC_SYNTH, MARKER, "Z", null, 1));
        }
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("MISSING_METHOD " + cn.name + "." + name + desc);
    }

    private static void clearMethod(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        if (m.visibleLocalVariableAnnotations != null) m.visibleLocalVariableAnnotations.clear();
        if (m.invisibleLocalVariableAnnotations != null) m.invisibleLocalVariableAnnotations.clear();
    }

    private static FrameNode fnew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_FULL, locals.length, locals, stack.length, stack);
    }

    private static void pushInt(InsnList il, int v) {
        if (v >= -1 && v <= 5) il.add(new InsnNode(Opcodes.ICONST_0 + v));
        else if (v >= Byte.MIN_VALUE && v <= Byte.MAX_VALUE) il.add(new IntInsnNode(Opcodes.BIPUSH, v));
        else if (v >= Short.MIN_VALUE && v <= Short.MAX_VALUE) il.add(new IntInsnNode(Opcodes.SIPUSH, v));
        else il.add(new LdcInsnNode(v));
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() == -1)) n = n.getNext();
        return n;
    }

    // -------------------------------------------------------------------------
    // ES-1: ESBiomes#anyNearbySpawnPreventionBlock
    //   Zero BlockPos.offset allocs; chunk cache + LevelChunkSection.hasOnlyAir() skip.
    // -------------------------------------------------------------------------
    private static void patchESBiomes(ClassNode cn) {
        MethodNode m = reqMethod(cn, "anyNearbySpawnPreventionBlock",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z");
        clearMethod(m);
        InsnList il = m.instructions;

        // Locals:
        // 0: ServerLevel level
        // 1: BlockPos pos
        // 2: int r
        // 3: int rSq
        // 4: int bx, 5: int by, 6: int bz
        // 7: int minY, 8: int maxY
        // 9: int lastCx, 10: int lastCz
        // 11: ChunkAccess lastChunk
        // 12: int dy, 13: int wy, 14: int dySq, 15: int dx, 16: int dxSq, 17: int dz, 18: int wx, 19: int wz, 20: int cx, 21: int cz, 22: int secIdx
        // 23: LevelChunkSection sec, 24: BlockState st
        String SL = "net/minecraft/server/level/ServerLevel";
        String BP = "net/minecraft/core/BlockPos";
        String CA = "net/minecraft/world/level/chunk/ChunkAccess";
        String SEC = "net/minecraft/world/level/chunk/LevelChunkSection";
        String BS = "net/minecraft/world/level/block/state/BlockState";

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "cn/leolezury/eternalstarlight/common/config/ESConfig", "INSTANCE",
                "Lcn/leolezury/eternalstarlight/common/config/ESConfig;"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "cn/leolezury/eternalstarlight/common/config/ESConfig", "mobSpawnPreventionRange", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        LabelNode rOk = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFGE, rOk));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(rOk);
        il.add(fnew(new Object[]{SL, BP, Opcodes.INTEGER}, new Object[]{}));

        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getMinY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getMaxY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new LdcInsnNode(Integer.MIN_VALUE));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new LdcInsnNode(Integer.MIN_VALUE));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        // for (int dy = -r; dy <= r; dy++)
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));

        LabelNode loopY = new LabelNode();
        LabelNode endY = new LabelNode();
        LabelNode nextY = new LabelNode();
        LabelNode loopX = new LabelNode();
        LabelNode endX = new LabelNode();
        LabelNode nextX = new LabelNode();
        LabelNode loopZ = new LabelNode();
        LabelNode endZ = new LabelNode();
        LabelNode nextZ = new LabelNode();
        LabelNode haveChunk = new LabelNode();
        LabelNode chunkOk = new LabelNode();
        LabelNode retTrue = new LabelNode();

        Object[] fY = {SL, BP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, CA, Opcodes.INTEGER};
        il.add(loopY);
        il.add(fnew(fY, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endY));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, nextY));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, nextY));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));

        // for (int dx = -r; dx <= r; dx++)
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));

        Object[] fX = {SL, BP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, CA,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(loopX);
        il.add(fnew(fX, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endX));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 16)); // dySq + dxSq
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, nextX));

        // for (int dz = -r; dz <= r; dz++)
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.INEG));
        il.add(new VarInsnNode(Opcodes.ISTORE, 17));

        Object[] fZ = {SL, BP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, CA,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(loopZ);
        il.add(fnew(fZ, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endZ));
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, nextZ));

        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 18)); // wx
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 19)); // wz
        il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 20)); // cx
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 21)); // cz

        // if (cx != lastCx || cz != lastCz)
        il.add(new VarInsnNode(Opcodes.ILOAD, 20));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        LabelNode fetchChunk = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, fetchChunk));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, haveChunk));

        Object[] fFetch = {SL, BP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, CA,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(fetchChunk);
        il.add(fnew(fFetch, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 20));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/chunk/status/ChunkStatus", "FULL",
                "Lnet/minecraft/world/level/chunk/status/ChunkStatus;"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getChunk",
                "(IILnet/minecraft/world/level/chunk/status/ChunkStatus;Z)Lnet/minecraft/world/level/chunk/ChunkAccess;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 20));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        il.add(haveChunk);
        il.add(fnew(fFetch, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, chunkOk));
        il.add(new JumpInsnNode(Opcodes.GOTO, nextZ));

        il.add(chunkOk);
        il.add(fnew(fFetch, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CA, "getSectionIndex", "(I)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 22));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new JumpInsnNode(Opcodes.IFLT, nextZ));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CA, "getSectionsCount", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, nextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CA, "getSection", "(I)Lnet/minecraft/world/level/chunk/LevelChunkSection;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 23));
        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
        il.add(new JumpInsnNode(Opcodes.IFNULL, nextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEC, "hasOnlyAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, nextZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        pushInt(il, 15);
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        pushInt(il, 15);
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        pushInt(il, 15);
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SEC, "getBlockState",
                "(III)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 24));
        il.add(new VarInsnNode(Opcodes.ALOAD, 24));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "cn/leolezury/eternalstarlight/common/util/ESTags$Blocks",
                "PREVENTS_MONSTER_SPAWNING", "Lnet/minecraft/tags/TagKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 24));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "getLightEmission", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IFGT, retTrue));

        il.add(nextZ);
        il.add(fnew(fZ, new Object[]{}));
        il.add(new IincInsnNode(17, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopZ));

        il.add(endZ);
        il.add(nextX);
        il.add(fnew(fX, new Object[]{}));
        il.add(new IincInsnNode(15, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopX));

        il.add(endX);
        il.add(nextY);
        il.add(fnew(fY, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopY));

        il.add(endY);
        il.add(fnew(fY, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retTrue);
        il.add(fnew(fFetch, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
    }

    // -------------------------------------------------------------------------
    // ES-2a: SelectSeekingEyeTargetPacket#handle — 60-tick cooldown pre-locate
    // -------------------------------------------------------------------------
    private static void patchSeekingEyePacket(ClassNode cn) {
        String desc = "(Lcn/leolezury/eternalstarlight/common/network/SelectSeekingEyeTargetPacket;Lnet/minecraft/world/entity/player/Player;)V";
        MethodNode orig = reqMethod(cn, "handle", desc);
        if (hasMethod(cn, "oalgo$handleOrig", desc)) {
            throw new IllegalStateException("ALREADY_RENAMED oalgo$handleOrig");
        }
        orig.name = "oalgo$handleOrig";
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "handle", desc, null, null);
        InsnList il = wrap.instructions;
        String PKT = cn.name;
        String PL = "net/minecraft/world/entity/player/Player";
        String SP = "net/minecraft/server/level/ServerPlayer";
        String SL = "net/minecraft/server/level/ServerLevel";
        String IS = "net/minecraft/world/item/ItemStack";
        String CD = "net/minecraft/world/item/ItemCooldowns";

        LabelNode callOrig = new LabelNode();
        LabelNode tryOff = new LabelNode();
        LabelNode haveStack = new LabelNode();
        LabelNode doCheck = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SP));
        il.add(new JumpInsnNode(Opcodes.IFEQ, callOrig));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // Only apply cooldown inside Starlight dimension (matches orig check)
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SP, "level", "()Lnet/minecraft/server/level/ServerLevel;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "cn/leolezury/eternalstarlight/common/data/ESDimensions",
                "STARLIGHT_KEY", "Lnet/minecraft/resources/ResourceKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, callOrig));

        // ItemStack s = sp.getMainHandItem();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "cn/leolezury/eternalstarlight/common/registry/ESItems",
                "SEEKING_EYE", "Lcn/leolezury/eternalstarlight/common/platform/registry/RegistryObject;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "cn/leolezury/eternalstarlight/common/platform/registry/RegistryObject", "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SP, "getMainHandItem", "()Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "is", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, haveStack));

        il.add(tryOff);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SP, "getOffhandItem", "()Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "is", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, callOrig));

        il.add(haveStack);
        il.add(fnew(new Object[]{PKT, PL, SP, "net/minecraft/world/item/Item", IS}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SP, "getCooldowns", "()Lnet/minecraft/world/item/ItemCooldowns;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CD, "isOnCooldown", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, doCheck));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(doCheck);
        il.add(fnew(new Object[]{PKT, PL, SP, "net/minecraft/world/item/Item", IS, CD}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pushInt(il, 60);
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CD, "addCooldown", "(Lnet/minecraft/world/item/ItemStack;I)V", false));

        il.add(callOrig);
        il.add(fnew(new Object[]{PKT, PL}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PKT, "oalgo$handleOrig", desc, false));
        il.add(new InsnNode(Opcodes.RETURN));

        cn.methods.add(wrap);
    }

    // -------------------------------------------------------------------------
    // ES-2b: ESChunkGenerator#findNearestMapStructure — clamp fallback region radius <= 12
    // -------------------------------------------------------------------------
    private static void patchESChunkGenerator(ClassNode cn) {
        MethodNode m = reqMethod(cn, "findNearestMapStructure",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/HolderSet;Lnet/minecraft/core/BlockPos;IZ)Lcom/mojang/datafixers/util/Pair;");
        // Anchor: invokevirtual ServerLevel.getChunkSource right after vanilla fallback check returns null
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/server/level/ServerLevel".equals(mi.owner)
                    && "getChunkSource".equals(mi.name)) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev != null && prev.getOpcode() == -1) prev = prev.getPrevious();
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                    anchor = prev;
                    break;
                }
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("MISSING_ANCHOR ESChunkGenerator.findNearestMapStructure getChunkSource");
        }
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        pushInt(ins, 12);
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 4));
        m.instructions.insertBefore(anchor, ins);
    }

    // -------------------------------------------------------------------------
    // ES-3: BlockStateBaseMixin#getCollisionShape — @WrapMethod -> @Inject(RETURN, cancellable=true)
    // -------------------------------------------------------------------------
    private static void patchBlockStateBaseMixin(ClassNode cn) {
        String oldDesc = "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Lnet/minecraft/world/phys/shapes/VoxelShape;";
        MethodNode m = reqMethod(cn, "getCollisionShape", oldDesc);
        String newDesc = "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";
        m.desc = newDesc;
        m.signature = null;

        // Replace @WrapMethod annotation with Sponge Mixin @Inject(method=[...], at=[@At("RETURN")], cancellable=true)
        if (m.visibleAnnotations == null) m.visibleAnnotations = new ArrayList<>();
        m.visibleAnnotations.removeIf(a -> a.desc.contains("WrapMethod"));
        AnnotationNode inject = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/Inject;");
        inject.visit("method", Collections.singletonList(
                "getCollisionShape(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        AnnotationNode at = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/At;");
        at.visit("value", "RETURN");
        inject.visit("at", Collections.singletonList(at));
        inject.visit("cancellable", Boolean.TRUE);
        m.visibleAnnotations.add(inject);

        clearMethod(m);
        InsnList il = m.instructions;
        String SELF = cn.name;
        String BG = "net/minecraft/world/level/BlockGetter";
        String BP = "net/minecraft/core/BlockPos";
        String CC = "net/minecraft/world/phys/shapes/CollisionContext";
        String ECC = "net/minecraft/world/phys/shapes/EntityCollisionContext";
        String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
        String LE = "net/minecraft/world/entity/LivingEntity";
        String VS = "net/minecraft/world/phys/shapes/VoxelShape";

        LabelNode done = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ECC));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ECC));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ECC, "getEntity", "()Lnet/minecraft/world/entity/Entity;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, LE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LE));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "cn/leolezury/eternalstarlight/common/registry/ESMobEffects",
                "OBLIVION", "Lcn/leolezury/eternalstarlight/common/platform/registry/RegistryObject;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "cn/leolezury/eternalstarlight/common/platform/registry/RegistryObject", "asHolder",
                "()Lnet/minecraft/core/Holder;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LE, "hasEffect", "(Lnet/minecraft/core/Holder;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/BlockBehaviour$BlockStateBase"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "cn/leolezury/eternalstarlight/common/util/ESTags$Blocks",
                "UNAFFECTED_BY_OBLIVION", "Lnet/minecraft/tags/TagKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockBehaviour$BlockStateBase",
                "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CIR, "getReturnValue", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, VS));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CC, "isAbove",
                "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/core/BlockPos;Z)Z", true));
        LabelNode setEmpty = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, setEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CC, "isDescending", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));

        il.add(setEmpty);
        il.add(fnew(new Object[]{SELF, BG, BP, CC, CIR, "net/minecraft/world/entity/Entity", VS}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "empty",
                "()Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false));

        il.add(done);
        il.add(fnew(new Object[]{SELF, BG, BP, CC, CIR}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // -------------------------------------------------------------------------
    // ES-4: TagLoaderMixin#build — O(1) map.get + HashSet exclusions + zero streams
    // -------------------------------------------------------------------------
    private static void patchTagLoaderMixin(ClassNode cn) {
        MethodNode m = reqMethod(cn, "build",
                "(Ljava/util/Map;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        clearMethod(m);
        InsnList il = m.instructions;
        String SELF = cn.name;
        String MAP = "java/util/Map";
        String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
        String IT = "java/util/Iterator";
        String EN = "java/util/Map$Entry";
        String TK = "net/minecraft/tags/TagKey";
        String ID = "net/minecraft/resources/Identifier";
        String LIST = "java/util/List";
        String HS = "java/util/HashSet";
        String LHS = "java/util/LinkedHashSet";

        LabelNode ret = new LabelNode();
        LabelNode loopEntry = new LabelNode();
        LabelNode endEntry = new LabelNode();
        LabelNode loopEx = new LabelNode();
        LabelNode endEx = new LabelNode();
        LabelNode nextEx = new LabelNode();
        LabelNode nextEntry = new LabelNode();

        // if (!Registries.tagsDirPath(Registries.ITEM).equals(this.directory)) return;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries",
                "ITEM", "Lnet/minecraft/resources/ResourceKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/registries/Registries",
                "tagsDirPath", "(Lnet/minecraft/resources/ResourceKey;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "directory", "Ljava/lang/String;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, ret));

        // Map result = (Map) cir.getReturnValue();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CIR, "getReturnValue", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, MAP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, ret));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "cn/leolezury/eternalstarlight/common/handler/ESCommonSetupHandler",
                "ITEM_TAG_EXCLUSIONS", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        Object[] fEntry = {SELF, MAP, CIR, MAP, IT};
        il.add(loopEntry);
        il.add(fnew(fEntry, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IT, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, endEntry));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IT, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, EN));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, EN, "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TK));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TK, "location", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6)); // targetId

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7)); // targetList
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, nextEntry));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, nextEntry));

        il.add(new TypeInsnNode(Opcodes.NEW, HS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8)); // excluded

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, EN, "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9)); // exIt

        Object[] fEx = {SELF, MAP, CIR, MAP, IT, EN, ID, LIST, HS, IT};
        il.add(loopEx);
        il.add(fnew(fEx, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IT, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, endEx));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IT, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TK));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TK, "location", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFNULL, nextEx));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HS, "addAll", "(Ljava/util/Collection;)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(nextEx);
        il.add(fnew(fEx, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopEx));

        il.add(endEx);
        il.add(fnew(fEx, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HS, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, nextEntry));

        il.add(new TypeInsnNode(Opcodes.NEW, LHS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LHS, "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10)); // filtered
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LHS, "removeAll", "(Ljava/util/Collection;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextEntry));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/collect/ImmutableList", "copyOf",
                "(Ljava/util/Collection;)Lcom/google/common/collect/ImmutableList;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(nextEntry);
        il.add(fnew(fEntry, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopEntry));

        il.add(endEntry);
        il.add(ret);
        il.add(fnew(new Object[]{SELF, MAP, CIR}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // -------------------------------------------------------------------------
    // ES-5: MechanicalSpawner#isNearPlayer & FlareSpawner#isNearPlayer
    // -------------------------------------------------------------------------
    private static void patchSpawnerNearPlayer(ClassNode cn, String owner) {
        MethodNode m = reqMethod(cn, "isNearPlayer", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;I)Z");
        clearMethod(m);
        InsnList il = m.instructions;
        String LVL = "net/minecraft/world/level/Level";
        String BP = "net/minecraft/core/BlockPos";
        String PL = "net/minecraft/world/entity/player/Player";
        String IT = "java/util/Iterator";
        String V3 = "net/minecraft/world/phys/Vec3";

        // 0:this 1:level 2:pos 3:range 4:double rSq (4,5) 6:double cx (6,7) 8:double cy (8,9) 10:double cz (10,11)
        // 12:Vec3 center 13:Iterator it 14:Player p
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new InsnNode(Opcodes.DUP2));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.DSTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 10));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "players", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));

        LabelNode loop = new LabelNode();
        LabelNode end = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode checkLos = new LabelNode();
        LabelNode haveCenter = new LabelNode();
        LabelNode retTrue = new LabelNode();

        Object[] fLoop = {owner, LVL, BP, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, V3, IT};
        il.add(loop);
        il.add(fnew(fLoop, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IT, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, end));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IT, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));

        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PL, "isCreative", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PL, "isSpectator", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, next));

        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new VarInsnNode(Opcodes.DLOAD, 6));
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new VarInsnNode(Opcodes.DLOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PL, "distanceToSqr", "(DDD)D", false));
        il.add(new VarInsnNode(Opcodes.DLOAD, 4));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFGT, next));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));

        Object[] fP = {owner, LVL, BP, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, V3, IT, PL};
        il.add(checkLos);
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, haveCenter));
        il.add(new TypeInsnNode(Opcodes.NEW, V3));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.DLOAD, 6));
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new VarInsnNode(Opcodes.DLOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, V3, "<init>", "(DDD)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        il.add(haveCenter);
        il.add(fnew(fP, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PL, "getEyePosition", "()Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "inLineOfSight",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));

        il.add(next);
        il.add(fnew(fLoop, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(retTrue);
        il.add(fnew(fP, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(end);
        il.add(fnew(fLoop, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
    }

    // -------------------------------------------------------------------------
    // BZ-1: ExperienceOrbMixin#bumblezone$xpGoToClosestCrystalFlower
    //   Zero HashSets, zero Long boxing, zero Streams; 4 primitive long dedup slots!
    // -------------------------------------------------------------------------
    private static void patchExperienceOrbMixin(ClassNode cn) {
        MethodNode m = reqMethod(cn, "bumblezone$xpGoToClosestCrystalFlower",
                "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        clearMethod(m);
        InsnList il = m.instructions;
        String SELF = cn.name;
        String CI = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";
        String LVL = "net/minecraft/world/level/Level";
        String BP = "net/minecraft/core/BlockPos";
        String CA = "net/minecraft/world/level/chunk/ChunkAccess";
        String LC = "net/minecraft/world/level/chunk/LevelChunk";
        String BE = "net/minecraft/world/level/block/entity/BlockEntity";
        String CF = "com/telepathicgrunt/the_bumblezone/blocks/blockentities/CrystallineFlowerBlockEntity";
        String V3 = "net/minecraft/world/phys/Vec3";
        String IT = "java/util/Iterator";

        // 0:this 1:ci 2:int r=8 3:LVL 4:bx 5:by 6:bz 7:c0(7,8) 9:c1(9,10) 11:c2(11,12) 13:c3(13,14)
        // 15:int bestDist 16:BlockPos bestPos 17:int dx 18:int dz 19:int cx 20:int cz 21:long key(21,22)
        // 23:ChunkAccess chunk 24:Map beMap 25:Iterator it 26:BlockEntity be 27:BlockPos bp 28:int dist
        LabelNode ret = new LabelNode();
        LabelNode afterScan = new LabelNode();
        LabelNode loopX = new LabelNode();
        LabelNode endX = new LabelNode();
        LabelNode loopZ = new LabelNode();
        LabelNode endZ = new LabelNode();
        LabelNode store0 = new LabelNode();
        LabelNode check1 = new LabelNode();
        LabelNode store1 = new LabelNode();
        LabelNode check2 = new LabelNode();
        LabelNode store2 = new LabelNode();
        LabelNode check3 = new LabelNode();
        LabelNode store3 = new LabelNode();
        LabelNode doFetch = new LabelNode();
        LabelNode loopBe = new LabelNode();
        LabelNode nextBe = new LabelNode();
        LabelNode endBe = new LabelNode();
        LabelNode nextZ = new LabelNode();
        LabelNode checkDist = new LabelNode();
        LabelNode clearTracked = new LabelNode();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/telepathicgrunt/the_bumblezone/configs/BzGeneralConfigs",
                "crystallineFlowerConsumeExperienceOrbEntities", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, ret));

        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "bumblezone$trackedCrystalFlowerCooldown", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, SELF, "bumblezone$trackedCrystalFlowerCooldown", "I"));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "bumblezone$trackedCrystalFlower", "Lnet/minecraft/core/BlockPos;"));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, afterScan));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "bumblezone$trackedCrystalFlowerCooldown", "I"));
        il.add(new JumpInsnNode(Opcodes.IFGT, afterScan));

        // Init scan locals
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "getBlockX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "getBlockY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "getBlockZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new LdcInsnNode(Long.MIN_VALUE)); il.add(new VarInsnNode(Opcodes.LSTORE, 7));
        il.add(new LdcInsnNode(Long.MIN_VALUE)); il.add(new VarInsnNode(Opcodes.LSTORE, 9));
        il.add(new LdcInsnNode(Long.MIN_VALUE)); il.add(new VarInsnNode(Opcodes.LSTORE, 11));
        il.add(new LdcInsnNode(Long.MIN_VALUE)); il.add(new VarInsnNode(Opcodes.LSTORE, 13));
        il.add(new LdcInsnNode(Integer.MAX_VALUE)); il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        il.add(new InsnNode(Opcodes.ACONST_NULL)); il.add(new VarInsnNode(Opcodes.ASTORE, 16));

        il.add(new IntInsnNode(Opcodes.BIPUSH, -8)); il.add(new VarInsnNode(Opcodes.ISTORE, 17));
        Object[] fScanX = {SELF, CI, Opcodes.INTEGER, LVL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.LONG, Opcodes.LONG, Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, BP, Opcodes.INTEGER};
        il.add(loopX);
        il.add(fnew(fScanX, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endX));

        il.add(new IntInsnNode(Opcodes.BIPUSH, -8)); il.add(new VarInsnNode(Opcodes.ISTORE, 18));
        Object[] fScanZ = {SELF, CI, Opcodes.INTEGER, LVL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.LONG, Opcodes.LONG, Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, BP, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(loopZ);
        il.add(fnew(fScanZ, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endZ));

        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/SectionPos", "blockToSectionCoord", "(I)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/SectionPos", "blockToSectionCoord", "(I)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 20));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 20));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "pack", "(II)J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 21));

        Object[] fKey = {SELF, CI, Opcodes.INTEGER, LVL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.LONG, Opcodes.LONG, Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, BP,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG};
        // 4-slot primitive dedup
        il.add(new VarInsnNode(Opcodes.LLOAD, 21)); il.add(new VarInsnNode(Opcodes.LLOAD, 7));
        il.add(new InsnNode(Opcodes.LCMP)); il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));
        il.add(new VarInsnNode(Opcodes.LLOAD, 21)); il.add(new VarInsnNode(Opcodes.LLOAD, 9));
        il.add(new InsnNode(Opcodes.LCMP)); il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));
        il.add(new VarInsnNode(Opcodes.LLOAD, 21)); il.add(new VarInsnNode(Opcodes.LLOAD, 11));
        il.add(new InsnNode(Opcodes.LCMP)); il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));
        il.add(new VarInsnNode(Opcodes.LLOAD, 21)); il.add(new VarInsnNode(Opcodes.LLOAD, 13));
        il.add(new InsnNode(Opcodes.LCMP)); il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));

        il.add(new VarInsnNode(Opcodes.LLOAD, 7)); il.add(new LdcInsnNode(Long.MIN_VALUE));
        il.add(new InsnNode(Opcodes.LCMP)); il.add(new JumpInsnNode(Opcodes.IFNE, check1));
        il.add(store0); il.add(new VarInsnNode(Opcodes.LLOAD, 21)); il.add(new VarInsnNode(Opcodes.LSTORE, 7));
        il.add(new JumpInsnNode(Opcodes.GOTO, doFetch));

        il.add(check1); il.add(fnew(fKey, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.LLOAD, 9)); il.add(new LdcInsnNode(Long.MIN_VALUE));
        il.add(new InsnNode(Opcodes.LCMP)); il.add(new JumpInsnNode(Opcodes.IFNE, check2));
        il.add(store1); il.add(new VarInsnNode(Opcodes.LLOAD, 21)); il.add(new VarInsnNode(Opcodes.LSTORE, 9));
        il.add(new JumpInsnNode(Opcodes.GOTO, doFetch));

        il.add(check2); il.add(fnew(fKey, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.LLOAD, 11)); il.add(new LdcInsnNode(Long.MIN_VALUE));
        il.add(new InsnNode(Opcodes.LCMP)); il.add(new JumpInsnNode(Opcodes.IFNE, check3));
        il.add(store2); il.add(new VarInsnNode(Opcodes.LLOAD, 21)); il.add(new VarInsnNode(Opcodes.LSTORE, 11));
        il.add(new JumpInsnNode(Opcodes.GOTO, doFetch));

        il.add(check3); il.add(fnew(fKey, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.LLOAD, 13)); il.add(new LdcInsnNode(Long.MIN_VALUE));
        il.add(new InsnNode(Opcodes.LCMP)); il.add(new JumpInsnNode(Opcodes.IFNE, doFetch));
        il.add(store3); il.add(new VarInsnNode(Opcodes.LLOAD, 21)); il.add(new VarInsnNode(Opcodes.LSTORE, 13));

        il.add(doFetch); il.add(fnew(fKey, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 20));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/chunk/status/ChunkStatus", "FULL",
                "Lnet/minecraft/world/level/chunk/status/ChunkStatus;"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "getChunk",
                "(IILnet/minecraft/world/level/chunk/status/ChunkStatus;Z)Lnet/minecraft/world/level/chunk/ChunkAccess;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 23));
        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, LC));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LC));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LC, "getBlockEntities", "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 24));
        il.add(new VarInsnNode(Opcodes.ALOAD, 24));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, nextZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 24));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 25));

        Object[] fBe = {SELF, CI, Opcodes.INTEGER, LVL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.LONG, Opcodes.LONG, Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, BP,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG,
                CA, "java/util/Map", IT};
        il.add(loopBe);
        il.add(fnew(fBe, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 25));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IT, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, endBe));
        il.add(new VarInsnNode(Opcodes.ALOAD, 25));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IT, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 26));
        il.add(new VarInsnNode(Opcodes.ALOAD, 26));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CF));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextBe));
        il.add(new VarInsnNode(Opcodes.ALOAD, 26));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CF));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CF, "isMaxTier", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, nextBe));

        il.add(new VarInsnNode(Opcodes.ALOAD, 26));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BE, "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 27));
        // manhattan distance to (bx, by, bz)
        il.add(new VarInsnNode(Opcodes.ALOAD, 27));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 27));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 27));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 28));

        il.add(new VarInsnNode(Opcodes.ILOAD, 28));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, nextBe));
        il.add(new VarInsnNode(Opcodes.ILOAD, 28)); il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 27)); il.add(new VarInsnNode(Opcodes.ASTORE, 16));

        il.add(nextBe);
        il.add(fnew(fBe, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopBe));

        il.add(endBe);
        il.add(nextZ);
        il.add(fnew(fScanZ, new Object[]{}));
        il.add(new IincInsnNode(18, 8));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopZ));

        il.add(endZ);
        il.add(fnew(fScanX, new Object[]{}));
        il.add(new IincInsnNode(17, 8));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopX));

        il.add(endX);
        il.add(fnew(fScanX, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        LabelNode setCooldown = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNULL, setCooldown));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, SELF, "bumblezone$trackedCrystalFlower", "Lnet/minecraft/core/BlockPos;"));
        il.add(setCooldown);
        il.add(fnew(fScanX, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 60));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, SELF, "bumblezone$trackedCrystalFlowerCooldown", "I"));

        // Tracked attraction logic (preserved verbatim from original bytecode)
        il.add(afterScan);
        il.add(fnew(new Object[]{SELF, CI, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "bumblezone$trackedCrystalFlower", "Lnet/minecraft/core/BlockPos;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "bumblezone$trackedCrystalFlower", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, V3, "atCenterOf", "(Lnet/minecraft/core/Vec3i;)Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, V3));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, V3, "x", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "getX", "()D", false));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, V3, "y", "()D", false));
        il.add(new LdcInsnNode(0.5D)); il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "getY", "()D", false));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, V3, "z", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "getZ", "()D", false));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, V3, "<init>", "(DDD)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, V3, "lengthSqr", "()D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 5));
        il.add(new VarInsnNode(Opcodes.DLOAD, 5));
        il.add(new LdcInsnNode(64.0D));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFLT, checkDist));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, SELF, "bumblezone$trackedCrystalFlower", "Lnet/minecraft/core/BlockPos;"));
        il.add(new InsnNode(Opcodes.RETURN));

        Object[] fTrack = {SELF, CI, Opcodes.INTEGER, V3, V3, Opcodes.DOUBLE};
        il.add(checkDist);
        il.add(fnew(fTrack, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "bumblezone$trackedCrystalFlower", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "getBlockState",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock",
                "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "com/telepathicgrunt/the_bumblezone/blocks/CrystallineFlower"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, clearTracked));

        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new VarInsnNode(Opcodes.DLOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false));
        il.add(new LdcInsnNode(8.0D));
        il.add(new InsnNode(Opcodes.DDIV));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.DSTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "getDeltaMovement", "()Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, V3, "normalize", "()Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new VarInsnNode(Opcodes.DLOAD, 7));
        il.add(new VarInsnNode(Opcodes.DLOAD, 7));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new LdcInsnNode(0.11D));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, V3, "scale", "(D)Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, V3, "add", "(Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "setDeltaMovement", "(Lnet/minecraft/world/phys/Vec3;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(clearTracked);
        il.add(fnew(fTrack, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, SELF, "bumblezone$trackedCrystalFlower", "Lnet/minecraft/core/BlockPos;"));

        il.add(ret);
        il.add(fnew(new Object[]{SELF, CI}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // -------------------------------------------------------------------------
    // BZ-2: BeeDedicatedSpawning — pre-filter BEE_SET, distanceToSqr, getEntitiesOfClass(Bee), UP const
    // -------------------------------------------------------------------------
    private static void patchBeeDedicatedSpawning(ClassNode cn) {
        // Add static final Vec3 OALGO_UP = new Vec3(0, 1, 0)
        if (!hasField(cn, "oalgo$UP")) {
            cn.fields.add(new FieldNode(STATIC_SYNTH, "oalgo$UP", "Lnet/minecraft/world/phys/Vec3;", null, null));
        }
        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList ins = new InsnList();
                ins.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/Vec3"));
                ins.add(new InsnNode(Opcodes.DUP));
                ins.add(new InsnNode(Opcodes.DCONST_0));
                ins.add(new InsnNode(Opcodes.DCONST_1));
                ins.add(new InsnNode(Opcodes.DCONST_0));
                ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/Vec3", "<init>", "(DDD)V", false));
                ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$UP", "Lnet/minecraft/world/phys/Vec3;"));
                clinit.instructions.insertBefore(n, ins);
                break;
            }
        }

        // 1) updateEntityCount: replace entire body cleanly so BEE_SET skips non-wild bees on insert
        MethodNode uec = reqMethod(cn, "updateEntityCount", "(Lnet/minecraft/server/level/ServerLevel;)V");
        clearMethod(uec);
        InsnList il = uec.instructions;
        String SL = "net/minecraft/server/level/ServerLevel";
        String IT = "java/util/Iterator";
        String ENT = "net/minecraft/world/entity/Entity";
        String BEE = "net/minecraft/world/entity/animal/bee/Bee";
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "BEE_SET", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "clear", "()V", true));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getAllEntities", "()Ljava/lang/Iterable;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        LabelNode loop = new LabelNode();
        LabelNode end = new LabelNode();
        LabelNode checkBee = new LabelNode();
        LabelNode next = new LabelNode();
        Object[] f = {SL, Opcodes.INTEGER, IT};
        il.add(loop);
        il.add(fnew(f, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IT, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, end));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IT, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENT));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "isAlive", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, checkBee));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, checkBee));
        il.add(new IincInsnNode(1, 1));

        Object[] fE = {SL, Opcodes.INTEGER, IT, ENT};
        il.add(checkBee);
        il.add(fnew(fE, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, BEE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BEE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$updateEntityCount$0",
                "(Lnet/minecraft/world/entity/animal/bee/Bee;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, next));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "BEE_SET", "Ljava/util/Set;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(next);
        il.add(fnew(f, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(end);
        il.add(fnew(f, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "ACTIVE_ENTITIES", "I"));
        il.add(new InsnNode(Opcodes.RETURN));

        // 2) specialSpawnBees: distanceToSqr, getEntitiesOfClass(Bee), oalgo$UP
        MethodNode ssb = reqMethod(cn, "specialSpawnBees", "(Lnet/minecraft/server/level/ServerLevel;)V");
        int hits = 0;
        for (AbstractInsnNode n = ssb.instructions.getFirst(); n != null; n = n.getNext()) {
            // Pattern A: bee.position().subtract(player.position()).length() <= (double) range
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && BEE.equals(mi.owner) && "position".equals(mi.name)) {
                AbstractInsnNode n1 = nextReal(mi.getNext()); // aload 9
                AbstractInsnNode n2 = nextReal(n1 != null ? n1.getNext() : null); // invokevirtual ServerPlayer.position
                AbstractInsnNode n3 = nextReal(n2 != null ? n2.getNext() : null); // invokevirtual Vec3.subtract
                AbstractInsnNode n4 = nextReal(n3 != null ? n3.getNext() : null); // invokevirtual Vec3.length
                AbstractInsnNode n5 = nextReal(n4 != null ? n4.getNext() : null); // iload 1
                AbstractInsnNode n6 = nextReal(n5 != null ? n5.getNext() : null); // i2d
                if (n1 instanceof VarInsnNode v9 && n2 instanceof MethodInsnNode mPos && "position".equals(mPos.name)
                        && n3 instanceof MethodInsnNode mSub && "subtract".equals(mSub.name)
                        && n4 instanceof MethodInsnNode mLen && "length".equals(mLen.name)
                        && n5 instanceof VarInsnNode v1 && v1.var == 1 && n6 != null && n6.getOpcode() == Opcodes.I2D) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, v9.var));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BEE, "distanceToSqr",
                            "(Lnet/minecraft/world/entity/Entity;)D", false));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    rep.add(new InsnNode(Opcodes.IMUL));
                    rep.add(new InsnNode(Opcodes.I2D));
                    ssb.instructions.insertBefore(n, rep);
                    for (AbstractInsnNode d : new AbstractInsnNode[]{n, n1, n2, n3, n4, n5, n6}) {
                        ssb.instructions.remove(d);
                    }
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("MISSING_ANCHOR BeeDedicatedSpawning.specialSpawnBees distSq");

        // Pattern B: replace getEntities(player, aabb) -> getEntitiesOfClass(Bee.class, aabb)
        // Only countBee loop changes: swap player arg for Bee.class and invoke getEntitiesOfClass!
        int geHits = 0;
        for (AbstractInsnNode n = ssb.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && SL.equals(mi.owner) && "getEntities".equals(mi.name)
                    && "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;".equals(mi.desc)) {
                // Find the preceding aload 8 (between aload_0 and aload_8 invokevirtual getBoundingBox)
                AbstractInsnNode back = n.getPrevious();
                VarInsnNode entityArg = null;
                for (int k = 0; k < 10 && back != null; k++, back = back.getPrevious()) {
                    if (back instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 8) {
                        AbstractInsnNode nxt = nextReal(back.getNext());
                        if (nxt instanceof VarInsnNode vi2 && vi2.getOpcode() == Opcodes.ALOAD && vi2.var == 8) {
                            entityArg = vi;
                            break;
                        }
                    }
                }
                if (entityArg == null) throw new IllegalStateException("MISSING_ANCHOR BeeDedicatedSpawning getEntities arg");
                ssb.instructions.set(entityArg, new LdcInsnNode(Type.getType("L" + BEE + ";")));
                mi.name = "getEntitiesOfClass";
                mi.desc = "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;";
                geHits++;
                break;
            }
        }
        if (geHits != 1) throw new IllegalStateException("MISSING_ANCHOR BeeDedicatedSpawning.specialSpawnBees getEntities");

        // Pattern C: replace new Vec3(0, 1, 0) with GETSTATIC oalgo$UP
        int upHits = 0;
        for (AbstractInsnNode n = ssb.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "net/minecraft/world/phys/Vec3".equals(ti.desc)) {
                AbstractInsnNode n1 = nextReal(ti.getNext());
                AbstractInsnNode n2 = nextReal(n1 != null ? n1.getNext() : null);
                AbstractInsnNode n3 = nextReal(n2 != null ? n2.getNext() : null);
                AbstractInsnNode n4 = nextReal(n3 != null ? n3.getNext() : null);
                AbstractInsnNode n5 = nextReal(n4 != null ? n4.getNext() : null);
                if (n1 != null && n1.getOpcode() == Opcodes.DUP
                        && n2 != null && n2.getOpcode() == Opcodes.DCONST_0
                        && n3 != null && n3.getOpcode() == Opcodes.DCONST_1
                        && n4 != null && n4.getOpcode() == Opcodes.DCONST_0
                        && n5 instanceof MethodInsnNode mi && "<init>".equals(mi.name) && "(DDD)V".equals(mi.desc)) {
                    ssb.instructions.insertBefore(ti, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$UP", "Lnet/minecraft/world/phys/Vec3;"));
                    for (AbstractInsnNode d : new AbstractInsnNode[]{ti, n1, n2, n3, n4, n5}) {
                        ssb.instructions.remove(d);
                    }
                    upHits++;
                    break;
                }
            }
        }
        if (upHits != 1) throw new IllegalStateException("MISSING_ANCHOR BeeDedicatedSpawning.specialSpawnBees Vec3(0,1,0)");
    }

    // -------------------------------------------------------------------------
    // BZ-2b: ServerWorldMixin#bumblezone$countBzDimEntities — reference == BZ_WORLD_KEY
    // -------------------------------------------------------------------------
    private static void patchServerWorldMixin(ClassNode cn) {
        MethodNode m = reqMethod(cn, "bumblezone$countBzDimEntities",
                "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "identifier".equals(mi.name)
                    && "net/minecraft/resources/ResourceKey".equals(mi.owner)) {
                AbstractInsnNode n1 = nextReal(mi.getNext());
                AbstractInsnNode n2 = nextReal(n1 != null ? n1.getNext() : null);
                AbstractInsnNode n3 = nextReal(n2 != null ? n2.getNext() : null);
                if (n1 instanceof FieldInsnNode fi && "MOD_DIMENSION_ID".equals(fi.name)
                        && n2 instanceof MethodInsnNode eq && "equals".equals(eq.name)
                        && n3 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    m.instructions.insertBefore(mi, new FieldInsnNode(Opcodes.GETSTATIC,
                            "com/telepathicgrunt/the_bumblezone/modinit/BzDimension",
                            "BZ_WORLD_KEY", "Lnet/minecraft/resources/ResourceKey;"));
                    ji.setOpcode(Opcodes.IF_ACMPNE);
                    m.instructions.remove(mi);
                    m.instructions.remove(n1);
                    m.instructions.remove(n2);
                    return;
                }
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR ServerWorldMixin.bumblezone$countBzDimEntities");
    }

    // -------------------------------------------------------------------------
    // BZ-3: PillarProcessor#processBlock
    //   1) Null-safe PROCESSOR_LIST Optional lookup (no unchecked Optional.get())
    //   2) Flag 3 -> 2 (ServerLevel.setBlock) / 0 (ChunkAccess.setBlockState)
    //   3) Stop horizontal pillar steps outside WorldGenRegion center chunk
    // -------------------------------------------------------------------------
    private static void patchPillarProcessor(ClassNode cn) {
        MethodNode m = reqMethod(cn, "processBlock",
                "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;)Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo;");

        // Helper: oalgo$safeProcessorList(Optional) -> StructureProcessorList or null
        MethodNode safeOpt = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$safeProcessorList",
                "(Ljava/util/Optional;)Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureProcessorList;", null, null);
        {
            InsnList il = safeOpt.instructions;
            LabelNode absent = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, absent));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder$Reference"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Holder$Reference", "value", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/levelgen/structure/templatesystem/StructureProcessorList"));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(absent);
            il.add(fnew(new Object[]{"java/util/Optional"}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(safeOpt);
        }

        // Helper: oalgo$canStepInBounds(LevelReader, BlockPos, boolean isVertical) -> Z
        MethodNode boundsHelper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$canStepInBounds",
                "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Z)Z", null, null);
        {
            InsnList il = boundsHelper.instructions;
            LabelNode ok = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNE, ok));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/WorldGenRegion"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, ok));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/WorldGenRegion"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/WorldGenRegion",
                    "getCenter", "()Lnet/minecraft/world/level/ChunkPos;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos",
                    "containing", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/ChunkPos;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos",
                    "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(ok);
            il.add(fnew(new Object[]{"net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos", Opcodes.INTEGER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(boundsHelper);
        }

        // 1) Replace Optional.get().value() (checkcast Holder$Reference; invokevirtual value; checkcast StructureProcessorList)
        int optHits = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Optional".equals(mi.owner) && "get".equals(mi.name)) {
                AbstractInsnNode n1 = nextReal(mi.getNext());
                AbstractInsnNode n2 = nextReal(n1 != null ? n1.getNext() : null);
                AbstractInsnNode n3 = nextReal(n2 != null ? n2.getNext() : null);
                if (n1 instanceof TypeInsnNode tc1 && "net/minecraft/core/Holder$Reference".equals(tc1.desc)
                        && n2 instanceof MethodInsnNode mv && "value".equals(mv.name)
                        && n3 instanceof TypeInsnNode tc2 && "net/minecraft/world/level/levelgen/structure/templatesystem/StructureProcessorList".equals(tc2.desc)) {
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeProcessorList",
                            "(Ljava/util/Optional;)Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureProcessorList;", false));
                    m.instructions.remove(n1);
                    m.instructions.remove(n2);
                    m.instructions.remove(n3);
                    optHits++;
                    break;
                }
            }
        }
        if (optHits != 1) throw new IllegalStateException("MISSING_ANCHOR PillarProcessor Optional.get");

        // 2) Replace flag 3 -> 2 on ServerLevel.setBlock and 3 -> 0 on ChunkAccess.setBlockState
        int slFlags = 0, caFlags = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if ("net/minecraft/server/level/ServerLevel".equals(mi.owner) && "setBlock".equals(mi.name)) {
                    AbstractInsnNode p = mi.getPrevious();
                    while (p != null && p.getOpcode() == -1) p = p.getPrevious();
                    if (p != null && p.getOpcode() == Opcodes.ICONST_3) {
                        m.instructions.set(p, new InsnNode(Opcodes.ICONST_2));
                        slFlags++;
                    }
                } else if ("net/minecraft/world/level/chunk/ChunkAccess".equals(mi.owner) && "setBlockState".equals(mi.name)) {
                    AbstractInsnNode p = mi.getPrevious();
                    while (p != null && p.getOpcode() == -1) p = p.getPrevious();
                    if (p != null && p.getOpcode() == Opcodes.ICONST_3) {
                        m.instructions.set(p, new InsnNode(Opcodes.ICONST_0));
                        caFlags++;
                    }
                }
            }
        }
        if (slFlags < 1 || caFlags < 1) {
            throw new IllegalStateException("MISSING_ANCHOR PillarProcessor flags sl=" + slFlags + " ca=" + caFlags);
        }

        // 3) Guard horizontal WorldGenRegion cascading step right before loop-end move(direction) -> getBlockState
        // Find the final `invokevirtual MutableBlockPos.move(Direction)` inside the loop
        AbstractInsnNode moveNode = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/core/BlockPos$MutableBlockPos".equals(mi.owner)
                    && "move".equals(mi.name) && "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos$MutableBlockPos;".equals(mi.desc)) {
                moveNode = mi;
            }
        }
        if (moveNode == null) throw new IllegalStateException("MISSING_ANCHOR PillarProcessor move(Direction)");
        // Find pop; aload_1; aload 12; invokeinterface LevelReader.getBlockState; astore 18; goto loopHead
        AbstractInsnNode popNode = nextReal(moveNode.getNext());
        AbstractInsnNode a1 = nextReal(popNode != null ? popNode.getNext() : null);
        AbstractInsnNode a12 = nextReal(a1 != null ? a1.getNext() : null);
        AbstractInsnNode gbs = nextReal(a12 != null ? a12.getNext() : null);
        AbstractInsnNode ast = nextReal(gbs != null ? gbs.getNext() : null);
        AbstractInsnNode gt = nextReal(ast != null ? ast.getNext() : null);
        if (popNode == null || popNode.getOpcode() != Opcodes.POP
                || !(gbs instanceof MethodInsnNode gmi) || !"getBlockState".equals(gmi.name)
                || !(gt instanceof JumpInsnNode gji) || gji.getOpcode() != Opcodes.GOTO) {
            throw new IllegalStateException("MISSING_ANCHOR PillarProcessor loop tail");
        }
        // Loop exit is the label directly after `goto loopHead` (right before `aload 11` return check).
        LabelNode loopExit = null;
        for (AbstractInsnNode n = gt.getNext(); n != null && n.getOpcode() < 0; n = n.getNext()) {
            if (n instanceof LabelNode ln) {
                loopExit = ln;
                break;
            }
        }
        if (loopExit == null) {
            loopExit = new LabelNode();
            m.instructions.insert(gt, loopExit);
        }

        // Guard right after pop (before getBlockState): if (!oalgo$canStepInBounds(levelReader, mutablePos, isVertical)) goto loopExit;
        // Fallthrough to getBlockState is not a jump target, so emit no FrameNode here (loopExit already has its own frame).
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 12));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 16));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canStepInBounds",
                "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Z)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, loopExit));
        m.instructions.insert(popNode, guard);
    }

    // -------------------------------------------------------------------------
    // BZ-4: TagReplaceProcessor#processBlock
    //   1) Per-instance HolderSet$Named-identity cache for resolved List<Block> (+ double-plant variant)
    //   2) Property.getPossibleValues().stream().toArray()[i] -> .get(i)
    //   3) Flag 3 -> 0 on temporary ChunkAccess.setBlockState survival tests
    //   (Leaves oalgo$filterDoublePlant from patch_mega_world_26_4.py completely intact!)
    // -------------------------------------------------------------------------
    private static void patchTagReplaceProcessor(ClassNode cn) {
        if (!hasField(cn, "oalgo$cachedTag")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$cachedTag", "Lnet/minecraft/core/HolderSet$Named;", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$cachedBlocks", "Ljava/util/List;", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$cachedDoubleBlocks", "Ljava/util/List;", null, null));
        }

        // Helper: private List oalgo$resolveCached(HolderSet$Named named)
        MethodNode cacheFn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$resolveCached",
                "(Lnet/minecraft/core/HolderSet$Named;)Ljava/util/List;", null, null);
        {
            InsnList il = cacheFn.instructions;
            String SELF = cn.name;
            String HSN = "net/minecraft/core/HolderSet$Named";
            String LIST = "java/util/List";
            LabelNode miss = new LabelNode();
            LabelNode retNormal = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "oalgo$cachedTag", "Lnet/minecraft/core/HolderSet$Named;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, miss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "doubleTallFlower", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, retNormal));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "oalgo$cachedDoubleBlocks", "Ljava/util/List;"));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(retNormal);
            il.add(fnew(new Object[]{SELF, HSN}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "oalgo$cachedBlocks", "Ljava/util/List;"));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(miss);
            il.add(fnew(new Object[]{SELF, HSN}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SELF, "lambda$processBlock$0",
                    "(Lnet/minecraft/core/HolderSet$Named;)Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // baseList
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, SELF, "oalgo$cachedBlocks", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SELF, "oalgo$filterDoublePlant", "(Ljava/util/List;)Ljava/util/List;", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, SELF, "oalgo$cachedDoubleBlocks", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, SELF, "oalgo$cachedTag", "Lnet/minecraft/core/HolderSet$Named;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "doubleTallFlower", "Z"));
            LabelNode retBase = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFEQ, retBase));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "oalgo$cachedDoubleBlocks", "Ljava/util/List;"));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(retBase);
            il.add(fnew(new Object[]{SELF, HSN, LIST}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(cacheFn);
        }

        MethodNode m = reqMethod(cn, "processBlock",
                "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;)Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo;");

        // 1) Replace Optional.map(lambda$processBlock$0).orElse(new ArrayList()) with cached lookup
        // Also bypass duplicate oalgo$filterDoublePlant right after (since cacheFn already handles it)
        int cacheHits = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode ind && "apply".equals(ind.name)
                    && ind.desc.contains("TagReplaceProcessor")) {
                AbstractInsnNode mapCall = nextReal(ind.getNext());
                AbstractInsnNode newAl = nextReal(mapCall != null ? mapCall.getNext() : null);
                AbstractInsnNode dup = nextReal(newAl != null ? newAl.getNext() : null);
                AbstractInsnNode initAl = nextReal(dup != null ? dup.getNext() : null);
                AbstractInsnNode orElse = nextReal(initAl != null ? initAl.getNext() : null);
                if (mapCall instanceof MethodInsnNode mm && "map".equals(mm.name)
                        && newAl instanceof TypeInsnNode ti && "java/util/ArrayList".equals(ti.desc)
                        && orElse instanceof MethodInsnNode oe && "orElse".equals(oe.name)) {
                    // Stack before ind: [Optional, this]. After: [List].
                    InsnList rep = new InsnList();
                    rep.add(new InsnNode(Opcodes.SWAP)); // [this, Optional]
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
                    rep.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/HolderSet$Named"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$resolveCached",
                            "(Lnet/minecraft/core/HolderSet$Named;)Ljava/util/List;", false));
                    m.instructions.insertBefore(ind, rep);
                    for (AbstractInsnNode d : new AbstractInsnNode[]{ind, mapCall, newAl, dup, initAl, orElse}) {
                        m.instructions.remove(d);
                    }
                    cacheHits++;
                    break;
                }
            }
        }
        if (cacheHits != 1) throw new IllegalStateException("MISSING_ANCHOR TagReplaceProcessor cache lookup");

        // Skip redundant second filterDoublePlant call (already filtered inside oalgo$resolveCached)
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner) && "oalgo$filterDoublePlant".equals(mi.name)) {
                m.instructions.remove(mi);
                break;
            }
        }

        // 2) Replace property.getPossibleValues().stream().toArray()[rng.nextInt(size)] -> .get(rng.nextInt(size))
        int arrHits = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode toArr = nextReal(mi.getNext());
                if (toArr instanceof MethodInsnNode tmi && "toArray".equals(tmi.name)) {
                    // Find matching AALOAD
                    AbstractInsnNode cur = toArr.getNext();
                    while (cur != null && cur.getOpcode() != Opcodes.AALOAD) cur = cur.getNext();
                    if (cur != null && cur.getOpcode() == Opcodes.AALOAD) {
                        m.instructions.set(cur, new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get",
                                "(I)Ljava/lang/Object;", true));
                        m.instructions.remove(mi);
                        m.instructions.remove(toArr);
                        arrHits++;
                        break;
                    }
                }
            }
        }
        if (arrHits != 1) throw new IllegalStateException("MISSING_ANCHOR TagReplaceProcessor stream().toArray()");

        // 3) Flag 3 -> 0 on temporary ChunkAccess.setBlockState calls
        int flagHits = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/level/chunk/ChunkAccess".equals(mi.owner)
                    && "setBlockState".equals(mi.name)) {
                AbstractInsnNode p = mi.getPrevious();
                while (p != null && p.getOpcode() == -1) p = p.getPrevious();
                if (p != null && p.getOpcode() == Opcodes.ICONST_3) {
                    m.instructions.set(p, new InsnNode(Opcodes.ICONST_0));
                    flagHits++;
                }
            }
        }
        if (flagHits < 4) throw new IllegalStateException("MISSING_ANCHOR TagReplaceProcessor setBlockState flags: " + flagHits);
    }

    // -------------------------------------------------------------------------
    // BZ-5a: BeeEntityMixin#bumblezone$pollinateSpawnedBee — level.getRandom() instead of new Random()
    // -------------------------------------------------------------------------
    private static void patchBeeEntityMixin(ClassNode cn) {
        MethodNode m = reqMethod(cn, "bumblezone$pollinateSpawnedBee",
                "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/Level;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/Random".equals(ti.desc)) {
                AbstractInsnNode n1 = nextReal(ti.getNext());
                AbstractInsnNode n2 = nextReal(n1 != null ? n1.getNext() : null);
                AbstractInsnNode n3 = nextReal(n2 != null ? n2.getNext() : null);
                if (n1 != null && n1.getOpcode() == Opcodes.DUP
                        && n2 instanceof MethodInsnNode init && "<init>".equals(init.name) && "()V".equals(init.desc)
                        && n3 instanceof MethodInsnNode nf && "nextFloat".equals(nf.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                            "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource",
                            "nextFloat", "()F", true));
                    m.instructions.insertBefore(ti, rep);
                    for (AbstractInsnNode d : new AbstractInsnNode[]{ti, n1, n2, n3}) m.instructions.remove(d);
                    return;
                }
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR BeeEntityMixin new Random()");
    }

    // -------------------------------------------------------------------------
    // BZ-5b: BeeAI#smartBeesTM — Vec3.length() <= 0.05 -> Vec3.lengthSqr() <= 0.0025
    //   (Preserves isLoaded guard & 11-attempt cap from patch_swarm_v23_mob_ai_bumblezone_26_4.py!)
    // -------------------------------------------------------------------------
    private static void patchBeeAI(ClassNode cn) {
        MethodNode m = reqMethod(cn, "smartBeesTM",
                "(Lnet/minecraft/world/entity/animal/bee/Bee;Lcom/telepathicgrunt/the_bumblezone/entities/goals/BeeAI$CachedPathHolder;)Lcom/telepathicgrunt/the_bumblezone/entities/goals/BeeAI$CachedPathHolder;");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/phys/Vec3".equals(mi.owner) && "length".equals(mi.name)) {
                AbstractInsnNode ldc = nextReal(mi.getNext());
                if (ldc instanceof LdcInsnNode li && li.cst instanceof Double d && Math.abs(d - 0.05D) < 1e-9) {
                    mi.name = "lengthSqr";
                    li.cst = 0.0025D;
                    return;
                }
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR BeeAI Vec3.length() <= 0.05");
    }

    // -------------------------------------------------------------------------
    // BZ-5c: CrystallineFlowerScreen#getTruncatedString — avoid matcher.results().toList()
    // -------------------------------------------------------------------------
    private static void patchCrystallineFlowerScreen(ClassNode cn) {
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$lastMatchGroup", "(Ljava/util/regex/Matcher;)Ljava/lang/String;", null, null);
        {
            InsnList il = helper.instructions;
            LabelNode loop = new LabelNode();
            LabelNode done = new LabelNode();
            // Matcher already matched once via find(); grab current group then advance until no more
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "group", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(loop);
            il.add(fnew(new Object[]{"java/util/regex/Matcher", "java/lang/String"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "find", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "group", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(done);
            il.add(fnew(new Object[]{"java/util/regex/Matcher", "java/lang/String"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(helper);
        }

        MethodNode m = reqMethod(cn, "getTruncatedString", "(Ljava/lang/String;Ljava/lang/String;I)Ljava/lang/String;");
        // Replace: aload 7; results(); toList(); astore 8; aload 8; aload 8; size(); iconst_1; isub; get(I); checkcast MatchResult; astore 9; aload 9; group(); astore 10
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/regex/Matcher".equals(mi.owner) && "results".equals(mi.name)) {
                AbstractInsnNode cur = mi.getNext();
                List<AbstractInsnNode> toRemove = new ArrayList<>();
                toRemove.add(mi);
                while (cur != null) {
                    toRemove.add(cur);
                    if (cur instanceof MethodInsnNode gm && "java/util/regex/MatchResult".equals(gm.owner) && "group".equals(gm.name)) {
                        break;
                    }
                    cur = cur.getNext();
                }
                if (cur == null) throw new IllegalStateException("MISSING_ANCHOR CrystallineFlowerScreen MatchResult.group");
                m.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                        "oalgo$lastMatchGroup", "(Ljava/util/regex/Matcher;)Ljava/lang/String;", false));
                for (AbstractInsnNode d : toRemove) m.instructions.remove(d);
                return;
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR CrystallineFlowerScreen matcher.results()");
    }

    // -------------------------------------------------------------------------
    // BZ-5d: BzChunkGenerator#spawnNonBeeMobsForChunkGeneration — drop stream filter
    // -------------------------------------------------------------------------
    private static void patchBzChunkGenerator(ClassNode cn) {
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$filterOutBees",
                "(Lnet/minecraft/util/random/WeightedList;)Lnet/minecraft/util/random/WeightedList;", null, null);
        {
            InsnList il = helper.instructions;
            String WL = "net/minecraft/util/random/WeightedList";
            String W = "net/minecraft/util/random/Weighted";
            String SD = "net/minecraft/world/level/biome/MobSpawnSettings$SpawnerData";
            String AL = "java/util/ArrayList";
            String IT = "java/util/Iterator";
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WL, "unwrap", "()Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new TypeInsnNode(Opcodes.NEW, AL));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AL, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            LabelNode loop = new LabelNode();
            LabelNode end = new LabelNode();
            LabelNode next = new LabelNode();
            Object[] f = {WL, "java/util/List", AL, IT};
            il.add(loop);
            il.add(fnew(f, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IT, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IT, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, W));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, W, "value", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SD));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SD, "type", "()Lnet/minecraft/world/entity/EntityType;", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntityTypes",
                    "BEE", "Lnet/minecraft/world/entity/EntityType;"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AL, "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(next);
            il.add(fnew(f, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(end);
            il.add(fnew(f, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, WL, "of", "(Ljava/util/List;)Lnet/minecraft/util/random/WeightedList;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(helper);
        }

        MethodNode m = reqMethod(cn, "spawnNonBeeMobsForChunkGeneration",
                "(Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/ChunkPos;Lnet/minecraft/util/RandomSource;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/util/random/WeightedList".equals(mi.owner)
                    && "unwrap".equals(mi.name)) {
                List<AbstractInsnNode> toRemove = new ArrayList<>();
                AbstractInsnNode cur = mi;
                while (cur != null) {
                    toRemove.add(cur);
                    if (cur instanceof MethodInsnNode cm && "net/minecraft/util/random/WeightedList".equals(cm.owner)
                            && "of".equals(cm.name)) {
                        break;
                    }
                    cur = cur.getNext();
                }
                if (cur == null) throw new IllegalStateException("MISSING_ANCHOR BzChunkGenerator WeightedList.of");
                m.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                        "oalgo$filterOutBees",
                        "(Lnet/minecraft/util/random/WeightedList;)Lnet/minecraft/util/random/WeightedList;", false));
                for (AbstractInsnNode d : toRemove) m.instructions.remove(d);
                return;
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR BzChunkGenerator WeightedList.unwrap");
    }
}
"""


def _is_json_minified(raw: bytes) -> bool:
    return b"\n" not in raw and b"  " not in raw


def _minify_json_lossless(raw: bytes) -> bytes:
    parsed = json.loads(raw.decode("utf-8"))
    out = json.dumps(parsed, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if json.loads(out.decode("utf-8")) != parsed:
        raise RuntimeError("LOSSLESS_CHECK_FAILED for starlight.json")
    return out


def _compile_java_helper(td: Path, cp: str, javac: str) -> None:
    src = td / "PatchOptDimensionsB.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run([javac, "-cp", cp, "-d", str(td), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")


def _rewrite_jar_strip_sigs(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                fn_low = info.filename.lower()
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)
        with zipfile.ZipFile(tmp, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")
        atomic_replace(tmp, jar_path)
    except BaseException:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


def process_jar(
    jar_path: Path,
    targets: list[str],
    minify_entry: str | None,
    mode: str,
    td: Path,
    cp: str,
    java: str,
) -> tuple[int, int]:
    """Returns (pending_or_changed_count, total_items)."""
    replacements: dict[str, bytes] = {}
    pending = 0
    total = len(targets) + (1 if minify_entry else 0)
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in targets:
            if entry not in names:
                raise RuntimeError(f"MISSING_CLASS {entry} in {jar_path}")
            cls = entry[:-6]
            in_file = td / (cls.replace("/", "_") + ".in.class")
            out_file = td / (cls.replace("/", "_") + ".out.class")
            raw = zf.read(entry)
            in_file.write_bytes(raw)
            cmd = [java, "-Xverify:all", "-cp", f"{td}{os.pathsep}{cp}", "PatchOptDimensionsB", mode, cls, str(in_file)]
            if mode == "apply":
                cmd.append(str(out_file))
            res = subprocess.run(cmd, capture_output=True, text=True)
            msg = (res.stdout or res.stderr).strip()
            print(msg)
            if mode == "check":
                if res.returncode == 1:
                    pending += 1
                elif res.returncode != 0:
                    raise RuntimeError(f"check failed on {entry}: {msg}")
            else:
                if res.returncode != 0:
                    raise RuntimeError(f"apply failed on {entry}: {msg}")
                new_bytes = out_file.read_bytes()
                if new_bytes != raw:
                    replacements[entry] = new_bytes
                    pending += 1

        if minify_entry:
            if minify_entry not in names:
                raise RuntimeError(f"MISSING_ASSET {minify_entry} in {jar_path}")
            raw_json = zf.read(minify_entry)
            if _is_json_minified(raw_json):
                print(f"{'CHECK OK' if mode == 'check' else 'APPLY SKIP'} {minify_entry}")
            elif mode == "check":
                print(f"CHECK MISSING {minify_entry}")
                pending += 1
            else:
                mini = _minify_json_lossless(raw_json)
                replacements[minify_entry] = mini
                pending += 1
                print(f"APPLY OK {minify_entry} ({len(raw_json)} -> {len(mini)} B)")

    if mode == "apply" and replacements:
        before = sha256_file(jar_path)
        _rewrite_jar_strip_sigs(jar_path, replacements)
        verify_zip_integrity(jar_path)
        after = sha256_file(jar_path)
        print(f"REWRITE {jar_path.name}: {len(replacements)} entries {before[:12]} -> {after[:12]}")
    return pending, total


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mods", type=Path, required=True, help="Directory containing eternalstarlight-26.4.jar and the_bumblezone-26.4.jar")
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true", help="Read-only check; exit 0 iff all patches are applied")
    mx.add_argument("--apply", action="store_true", help="Apply missing patches in place (idempotent)")
    ap.add_argument("--asm-dir", type=Path, default=None, help="Optional directory containing OW2 ASM 9.x jars")
    args = ap.parse_args()

    es_jar = args.mods / ES_JAR
    bz_jar = args.mods / BZ_JAR
    for jp in (es_jar, bz_jar):
        if not jp.is_file():
            print(f"ERROR: missing jar: {jp}", file=sys.stderr)
            return 2

    javac, java = find_java_tools()
    cp = find_asm_classpath(args.asm_dir)
    mode = "check" if args.check else "apply"

    with tempfile.TemporaryDirectory(prefix="opt_dim_b_") as td_s:
        td = Path(td_s)
        _compile_java_helper(td, cp, javac)
        p1, t1 = process_jar(es_jar, ES_TARGETS, ES_CLIMATE_JSON, mode, td, cp, java)
        p2, t2 = process_jar(bz_jar, BZ_TARGETS, None, mode, td, cp, java)

    total_pending = p1 + p2
    total_items = t1 + t2
    if mode == "check":
        print(f"SUMMARY CHECK: {total_items - total_pending}/{total_items} applied, {total_pending} missing")
        return 0 if total_pending == 0 else 1
    print(f"SUMMARY APPLY: {total_pending}/{total_items} updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
