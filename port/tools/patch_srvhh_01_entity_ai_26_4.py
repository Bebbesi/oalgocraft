#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Slice 1:
Entity AI, pathfinding, hot-path allocations, empty-dimension ticks, and memory leaks
across 4 server JARs (13 classes, 18 bytecode-verified bug fixes; zero COMPUTE_FRAMES).

Target JARs & confirmed bytecode fixes:

  1. IceAndFire-Suite-26.4.jar (5 classes, 6 fixes):
     - `com/github/alexthe666/iceandfire/entity/EntityPixie#findAHouse(Entity, Level)BlockPos`:
       Replaces 8,000-iteration triple nested loop (up to 16,000 `BlockPos` allocations and
       16,000 `Level.getBlockEntity` lookups with NO chunk-load guard) with a loaded-chunk-only
       `ChunkSource.getChunkNow(cx, cz)` + `LevelChunk.getBlockEntities().values()` scan matching
       the exact `[ex-10, ex+9] x [ey-10, ey+9] x [ez-10, ez+9]` bounds and
       `be instanceof TileEntityPixieHouse h && !h.hasPixie`. Fallback returns `entity.blockPosition()`.
     - `com/github/alexthe666/iceandfire/entity/ai/PixieAIEnterHouse#canUse()Z`:
       Replaces `pos.toString().equals(pixie.blockPosition().toString())` (allocating 2 Strings)
       with `!pos.equals(pixie.blockPosition())`.
     - `com/github/alexthe666/iceandfire/entity/ai/PixieAIEnterHouse#tick()V`:
       Collapses redundant `for (int i = 0; i < 3; i++)` loop that called `findAHouse` 3x in a row
       and overwrote `housePos`/`wantedPosition` identically (`ICONST_3` -> `ICONST_1`).
     - `com/github/alexthe666/iceandfire/entity/ai/PixieAIMoveRandom#canUse()Z`:
       Moves cheap guards (`!isOwnerClose() && !isPixieSitting() && !hasWanted() &&
       getHousePos() == null && random.nextInt(4) == 0`) BEFORE computing
       `getPositionRelativetoGround` and running the `Level.clip(...)` raycast (~90% fewer raycasts
       and allocations across all 66 live pixies).
     - `com/github/alexthe666/iceandfire/entity/ai/PixieAISteal#tick()V`:
       Defers `new ArrayList<>()` allocation until inside the `distanceToSqr < 3.0 && !inventory.isEmpty()`
       branch (eliminates per-tick allocation while chasing a player).
     - `com/github/alexthe666/iceandfire/pathfinding/raycoms/pathjobs/AbstractPathJob#<clinit>()V`:
       Replaces strong-key `HashMap<Player, UUID>` `trackingMap` with
       `Collections.synchronizedMap(new WeakHashMap<>())` (fixes Player/ServerLevel memory leak
       and thread-safety across async pathfinding worker threads).

  2. AlexsMobs-Suite-26.4.jar (4 classes, 4 fixes):
     - `com/github/alexthe666/alexsmobs/world/AMWorldData`:
       Replaces `HashMap<Level, AMWorldData>` `dataMap` with `Collections.synchronizedMap(new HashMap<>())`
       and adds `public static void removeLevel(Level)` for deterministic unload cleanup.
       (Explicit removal avoids the `AMWorldData.level -> ServerLevel` cycle that defeats `WeakHashMap`.)
     - `com/github/alexthe666/alexsmobs/event/ServerEvents`:
       * Replaces `HashMap<ServerLevel, BeachedCachalotWhaleSpawner>` `BEACHED_CACHALOT_WHALE_SPAWNER_MAP`
         with `Collections.synchronizedMap(new HashMap<>())`.
       * Adds `@SubscribeEvent public void onLevelUnload(LevelEvent$Unload)` removing the unloaded
         level from both `BEACHED_CACHALOT_WHALE_SPAWNER_MAP` and `AMWorldData.removeLevel(...)`.
       * Guards the `BEACHED_CACHALOT_WHALE_SPAWNER_MAP` lookup/create/`spawner.tick()` block inside
         `onLevelTick(Level)V` with `if (!serverLevel.players().isEmpty())` (skips 41 empty dimensions
         every tick while keeping `AMTeleportQueue` and OVERWORLD `tickPupfish()` untouched).
     - `com/github/alexthe666/alexsmobs/entity/EntityVoidPortal#tick()V`:
       Moves `!level().isClientSide() && getDestination() != null && getLifespan() > 20 && tickCount > 20`
       BEFORE `new ArrayList<>()`, `getEntities(...)`, and `getEntitiesOfClass(EntityVoidWorm.class, ...)`
       (eliminates client-side and early-portal per-tick entity scans + list allocations).
     - `com/github/alexthe666/alexsmobs/citadel/server/entity/pathfinding/raycoms/pathjobs/AbstractPathJob#<clinit>()V`:
       Replaces strong-key `HashMap<Player, UUID>` `trackingMap` with
       `Collections.synchronizedMap(new WeakHashMap<>())`.

  3. Ecologics-NeoFab-26.4-2.8.1.jar (2 classes, 4 fixes):
     - `samebutdifferent/ecologics/entity/Squirrel$SquirrelSearchForSaplingsGoal`:
       Throttles `canUse()` `getEntitiesOfClass` behind `(squirrel.tickCount & 15) == 0` and
       `tick()` `getEntitiesOfClass` + `navigation.moveTo(...)` behind `(squirrel.tickCount & 7) == 0`.
     - `samebutdifferent/ecologics/entity/Penguin$PenguinSearchForItemsGoal`:
       Throttles `canUse()` `getEntitiesOfClass` behind `(penguin.tickCount & 15) == 0` and
       `tick()` `getEntitiesOfClass` + `navigation.moveTo(...)` behind `(penguin.tickCount & 7) == 0`.

  4. LetsDo-Suite-26.4.jar (3 classes, 4 fixes — `net/satisfy/wildernature/`):
     - `net/satisfy/wildernature/core/entity/ai/goal/CacheStoreGoal#findNearestAvailableCache()BlockPos`:
       Replaces `25x11x25 = 6,875` `Level.getBlockState` loop (no chunk-load guard) with loaded-chunk-only
       `ChunkSource.getChunkNow(cx, cz)` + `LevelChunk.getBlockEntities().values()` scan matching exact
       bounds `|dx| <= range, |dy| <= 5, |dz| <= range`, `HollowCacheBlockEntity`, `hasFreeSlot()`.
     - `net/satisfy/wildernature/core/entity/ai/goal/CacheEatGoal#findNearestFoodCache()BlockPos`:
       Same loaded-chunk-only BlockEntity scan matching `|dx| <= range, |dy| <= 5, |dz| <= range`,
       `HollowCacheBlockEntity`, `mob.hasEdibleItemInCache(be)`.
     - `net/satisfy/wildernature/core/entity/ai/goal/animal/BisonGoals$BisonHerdRunGoal`:
       Replaces `HashMap` `WAVES` with `ConcurrentHashMap` and prunes expired waves in `addWave`
       before inserting new waves so stale waves cannot accumulate in dimensions with no active bison.

Usage:
  py port/tools/patch_srvhh_01_entity_ai_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py port/tools/patch_srvhh_01_entity_ai_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]

Exit codes:
  0  already patched (--check) or applied cleanly (--apply)
  1  pending patches detected (--check)
  2  error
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
    write_zip_entry,
)

JAR_CLASSES: dict[str, list[str]] = {
    "IceAndFire-Suite-26.4.jar": [
        "com/github/alexthe666/iceandfire/entity/EntityPixie.class",
        "com/github/alexthe666/iceandfire/entity/ai/PixieAIEnterHouse.class",
        "com/github/alexthe666/iceandfire/entity/ai/PixieAIMoveRandom.class",
        "com/github/alexthe666/iceandfire/entity/ai/PixieAISteal.class",
        "com/github/alexthe666/iceandfire/pathfinding/raycoms/pathjobs/AbstractPathJob.class",
    ],
    "AlexsMobs-Suite-26.4.jar": [
        "com/github/alexthe666/alexsmobs/world/AMWorldData.class",
        "com/github/alexthe666/alexsmobs/event/ServerEvents.class",
        "com/github/alexthe666/alexsmobs/entity/EntityVoidPortal.class",
        "com/github/alexthe666/alexsmobs/citadel/server/entity/pathfinding/raycoms/pathjobs/AbstractPathJob.class",
    ],
    "Ecologics-NeoFab-26.4-2.8.1.jar": [
        "samebutdifferent/ecologics/entity/Squirrel$SquirrelSearchForSaplingsGoal.class",
        "samebutdifferent/ecologics/entity/Penguin$PenguinSearchForItemsGoal.class",
    ],
    "LetsDo-Suite-26.4.jar": [
        "net/satisfy/wildernature/core/entity/ai/goal/CacheStoreGoal.class",
        "net/satisfy/wildernature/core/entity/ai/goal/CacheEatGoal.class",
        "net/satisfy/wildernature/core/entity/ai/goal/animal/BisonGoals$BisonHerdRunGoal.class",
    ],
}

JAVA_PATCHER_SOURCE = r'''
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchSrvhh01 implements Opcodes {
    private static final String MARKER_PREFIX = "oalgo$srvhh01$";

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static void verifyClass(byte[] bytes, String label) {
        ClassReader cr = new ClassReader(bytes);
        StringWriter sw = new StringWriter();
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), false);
        cr.accept(cca, 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed for " + label + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    private static byte[] writeClass(ClassNode cn, String label) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, label);
        return out;
    }

    private static void addMarker(ClassNode cn, String suffix) {
        String name = MARKER_PREFIX + suffix;
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, name, "Z", null, Boolean.TRUE));
        }
    }

    private static boolean hasMarker(ClassNode cn, String suffix) {
        return hasField(cn, MARKER_PREFIX + suffix);
    }

    private static InsnNode intConst(int v) {
        return switch (v) {
            case -1 -> new InsnNode(ICONST_M1);
            case 0 -> new InsnNode(ICONST_0);
            case 1 -> new InsnNode(ICONST_1);
            case 2 -> new InsnNode(ICONST_2);
            case 3 -> new InsnNode(ICONST_3);
            case 4 -> new InsnNode(ICONST_4);
            case 5 -> new InsnNode(ICONST_5);
            default -> throw new IllegalArgumentException("Unexpected const: " + v);
        };
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getType() == AbstractInsnNode.LABEL
                || n.getType() == AbstractInsnNode.LINE
                || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }

    // -------------------------------------------------------------------------
    // 1A. IceAndFire EntityPixie.findAHouse(Entity, Level) -> loaded-chunk BE scan
    // -------------------------------------------------------------------------
    private static boolean patchEntityPixie(ClassNode cn) {
        if (hasMarker(cn, "pixie_house")) return false;
        MethodNode mn = findMethod(cn, "findAHouse",
                "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/level/Level;)Lnet/minecraft/core/BlockPos;");

        InsnList insn = new InsnList();
        // BlockPos origin = entity.blockPosition();
        insn.add(new VarInsnNode(ALOAD, 0));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        insn.add(new VarInsnNode(ASTORE, 2));
        // int ex = origin.getX(), ey = origin.getY(), ez = origin.getZ();
        insn.add(new VarInsnNode(ALOAD, 2));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        insn.add(new VarInsnNode(ISTORE, 3));
        insn.add(new VarInsnNode(ALOAD, 2));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        insn.add(new VarInsnNode(ISTORE, 4));
        insn.add(new VarInsnNode(ALOAD, 2));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        insn.add(new VarInsnNode(ISTORE, 5));
        // Bounds: [ex-10, ex+9], [ey-10, ey+9], [ez-10, ez+9]
        insn.add(new VarInsnNode(ILOAD, 3));
        insn.add(new IntInsnNode(BIPUSH, 10));
        insn.add(new InsnNode(ISUB));
        insn.add(new VarInsnNode(ISTORE, 6)); // minX
        insn.add(new VarInsnNode(ILOAD, 3));
        insn.add(new IntInsnNode(BIPUSH, 9));
        insn.add(new InsnNode(IADD));
        insn.add(new VarInsnNode(ISTORE, 7)); // maxX
        insn.add(new VarInsnNode(ILOAD, 4));
        insn.add(new IntInsnNode(BIPUSH, 10));
        insn.add(new InsnNode(ISUB));
        insn.add(new VarInsnNode(ISTORE, 8)); // minY
        insn.add(new VarInsnNode(ILOAD, 4));
        insn.add(new IntInsnNode(BIPUSH, 9));
        insn.add(new InsnNode(IADD));
        insn.add(new VarInsnNode(ISTORE, 9)); // maxY
        insn.add(new VarInsnNode(ILOAD, 5));
        insn.add(new IntInsnNode(BIPUSH, 10));
        insn.add(new InsnNode(ISUB));
        insn.add(new VarInsnNode(ISTORE, 10)); // minZ
        insn.add(new VarInsnNode(ILOAD, 5));
        insn.add(new IntInsnNode(BIPUSH, 9));
        insn.add(new InsnNode(IADD));
        insn.add(new VarInsnNode(ISTORE, 11)); // maxZ
        // Chunk bounds: cx in [minX>>4, maxX>>4], cz in [minZ>>4, maxZ>>4]
        insn.add(new VarInsnNode(ILOAD, 6));
        insn.add(new InsnNode(ICONST_4));
        insn.add(new InsnNode(ISHR));
        insn.add(new VarInsnNode(ISTORE, 12)); // minCX
        insn.add(new VarInsnNode(ILOAD, 7));
        insn.add(new InsnNode(ICONST_4));
        insn.add(new InsnNode(ISHR));
        insn.add(new VarInsnNode(ISTORE, 13)); // maxCX
        insn.add(new VarInsnNode(ILOAD, 10));
        insn.add(new InsnNode(ICONST_4));
        insn.add(new InsnNode(ISHR));
        insn.add(new VarInsnNode(ISTORE, 14)); // minCZ
        insn.add(new VarInsnNode(ILOAD, 11));
        insn.add(new InsnNode(ICONST_4));
        insn.add(new InsnNode(ISHR));
        insn.add(new VarInsnNode(ISTORE, 15)); // maxCZ
        // ChunkSource cs = level.getChunkSource();
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getChunkSource", "()Lnet/minecraft/world/level/chunk/ChunkSource;", false));
        insn.add(new VarInsnNode(ASTORE, 16));
        // int cx = minCX;
        insn.add(new VarInsnNode(ILOAD, 12));
        insn.add(new VarInsnNode(ISTORE, 17));

        LabelNode lCX = new LabelNode();
        LabelNode lCXEnd = new LabelNode();
        LabelNode lCZ = new LabelNode();
        LabelNode lCZEnd = new LabelNode();
        LabelNode lCZNext = new LabelNode();
        LabelNode lIt = new LabelNode();
        LabelNode lNextBE = new LabelNode();

        // Full locals frame at lCX:
        // 0:Entity, 1:Level, 2:BlockPos, 3..15:int, 16:ChunkSource, 17:int(cx)
        Object[] cxLocals = new Object[] {
            "net/minecraft/world/entity/Entity",
            "net/minecraft/world/level/Level",
            "net/minecraft/core/BlockPos",
            INTEGER, INTEGER, INTEGER,
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER,
            INTEGER, INTEGER, INTEGER, INTEGER,
            "net/minecraft/world/level/chunk/ChunkSource",
            INTEGER
        };
        insn.add(lCX);
        insn.add(new FrameNode(F_FULL, cxLocals.length, cxLocals, 0, new Object[] {}));
        insn.add(new VarInsnNode(ILOAD, 17));
        insn.add(new VarInsnNode(ILOAD, 13));
        insn.add(new JumpInsnNode(IF_ICMPGT, lCXEnd));
        // int cz = minCZ;
        insn.add(new VarInsnNode(ILOAD, 14));
        insn.add(new VarInsnNode(ISTORE, 18));

        Object[] czLocals = Arrays.copyOf(cxLocals, 19);
        czLocals[18] = INTEGER;
        insn.add(lCZ);
        insn.add(new FrameNode(F_FULL, czLocals.length, czLocals, 0, new Object[] {}));
        insn.add(new VarInsnNode(ILOAD, 18));
        insn.add(new VarInsnNode(ILOAD, 15));
        insn.add(new JumpInsnNode(IF_ICMPGT, lCZEnd));
        // LevelChunk chunk = cs.getChunkNow(cx, cz);
        insn.add(new VarInsnNode(ALOAD, 16));
        insn.add(new VarInsnNode(ILOAD, 17));
        insn.add(new VarInsnNode(ILOAD, 18));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkSource", "getChunkNow", "(II)Lnet/minecraft/world/level/chunk/LevelChunk;", false));
        insn.add(new VarInsnNode(ASTORE, 19));
        insn.add(new VarInsnNode(ALOAD, 19));
        insn.add(new JumpInsnNode(IFNULL, lCZNext));
        // Map<BlockPos, BlockEntity> bes = chunk.getBlockEntities();
        insn.add(new VarInsnNode(ALOAD, 19));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunk", "getBlockEntities", "()Ljava/util/Map;", false));
        insn.add(new VarInsnNode(ASTORE, 20));
        insn.add(new VarInsnNode(ALOAD, 20));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        insn.add(new JumpInsnNode(IFNE, lCZNext));
        // Iterator it = bes.values().iterator();
        insn.add(new VarInsnNode(ALOAD, 20));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        insn.add(new VarInsnNode(ASTORE, 21));

        Object[] itLocals = Arrays.copyOf(czLocals, 22);
        itLocals[19] = "net/minecraft/world/level/chunk/LevelChunk";
        itLocals[20] = "java/util/Map";
        itLocals[21] = "java/util/Iterator";
        insn.add(lIt);
        insn.add(new FrameNode(F_FULL, itLocals.length, itLocals, 0, new Object[] {}));
        insn.add(new VarInsnNode(ALOAD, 21));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insn.add(new JumpInsnNode(IFEQ, lCZNext));
        // Object o = it.next();
        insn.add(new VarInsnNode(ALOAD, 21));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insn.add(new VarInsnNode(ASTORE, 22));
        insn.add(new VarInsnNode(ALOAD, 22));
        insn.add(new TypeInsnNode(INSTANCEOF, "com/github/alexthe666/iceandfire/entity/tile/TileEntityPixieHouse"));
        insn.add(new JumpInsnNode(IFEQ, lNextBE));
        insn.add(new VarInsnNode(ALOAD, 22));
        insn.add(new TypeInsnNode(CHECKCAST, "com/github/alexthe666/iceandfire/entity/tile/TileEntityPixieHouse"));
        insn.add(new VarInsnNode(ASTORE, 23));
        insn.add(new VarInsnNode(ALOAD, 23));
        insn.add(new FieldInsnNode(GETFIELD, "com/github/alexthe666/iceandfire/entity/tile/TileEntityPixieHouse", "hasPixie", "Z"));
        insn.add(new JumpInsnNode(IFNE, lNextBE));
        insn.add(new VarInsnNode(ALOAD, 23));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        insn.add(new VarInsnNode(ASTORE, 24));
        // Check x, y, z within [minX..maxX], [minY..maxY], [minZ..maxZ]
        insn.add(new VarInsnNode(ALOAD, 24));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        insn.add(new VarInsnNode(ISTORE, 25));
        insn.add(new VarInsnNode(ILOAD, 25));
        insn.add(new VarInsnNode(ILOAD, 6));
        insn.add(new JumpInsnNode(IF_ICMPLT, lNextBE));
        insn.add(new VarInsnNode(ILOAD, 25));
        insn.add(new VarInsnNode(ILOAD, 7));
        insn.add(new JumpInsnNode(IF_ICMPGT, lNextBE));
        insn.add(new VarInsnNode(ALOAD, 24));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        insn.add(new VarInsnNode(ISTORE, 25));
        insn.add(new VarInsnNode(ILOAD, 25));
        insn.add(new VarInsnNode(ILOAD, 8));
        insn.add(new JumpInsnNode(IF_ICMPLT, lNextBE));
        insn.add(new VarInsnNode(ILOAD, 25));
        insn.add(new VarInsnNode(ILOAD, 9));
        insn.add(new JumpInsnNode(IF_ICMPGT, lNextBE));
        insn.add(new VarInsnNode(ALOAD, 24));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        insn.add(new VarInsnNode(ISTORE, 25));
        insn.add(new VarInsnNode(ILOAD, 25));
        insn.add(new VarInsnNode(ILOAD, 10));
        insn.add(new JumpInsnNode(IF_ICMPLT, lNextBE));
        insn.add(new VarInsnNode(ILOAD, 25));
        insn.add(new VarInsnNode(ILOAD, 11));
        insn.add(new JumpInsnNode(IF_ICMPGT, lNextBE));
        insn.add(new VarInsnNode(ALOAD, 24));
        insn.add(new InsnNode(ARETURN));

        insn.add(lNextBE);
        insn.add(new FrameNode(F_FULL, itLocals.length, itLocals, 0, new Object[] {}));
        insn.add(new JumpInsnNode(GOTO, lIt));

        insn.add(lCZNext);
        insn.add(new FrameNode(F_FULL, czLocals.length, czLocals, 0, new Object[] {}));
        insn.add(new IincInsnNode(18, 1));
        insn.add(new JumpInsnNode(GOTO, lCZ));

        insn.add(lCZEnd);
        insn.add(new FrameNode(F_FULL, cxLocals.length, cxLocals, 0, new Object[] {}));
        insn.add(new IincInsnNode(17, 1));
        insn.add(new JumpInsnNode(GOTO, lCX));

        insn.add(lCXEnd);
        insn.add(new FrameNode(F_FULL, cxLocals.length, cxLocals, 0, new Object[] {}));
        insn.add(new VarInsnNode(ALOAD, 2));
        insn.add(new InsnNode(ARETURN));

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(insn);
        mn.maxStack = 6;
        mn.maxLocals = 26;
        addMarker(cn, "pixie_house");
        return true;
    }

    // -------------------------------------------------------------------------
    // 1B. IceAndFire PixieAIEnterHouse: no toString() + collapse 3x loop to 1x
    // -------------------------------------------------------------------------
    private static boolean patchPixieAIEnterHouse(ClassNode cn) {
        if (hasMarker(cn, "pixie_enter")) return false;
        MethodNode canUse = findMethod(cn, "canUse", "()Z");
        int replacedToString = 0;
        for (AbstractInsnNode n = canUse.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/BlockPos")
                    && mi.name.equals("toString") && mi.desc.equals("()Ljava/lang/String;")) {
                canUse.instructions.remove(n);
                replacedToString++;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/String")
                    && mi.name.equals("equals") && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                canUse.instructions.set(n, new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos",
                        "equals", "(Ljava/lang/Object;)Z", false));
            }
            n = next;
        }
        if (replacedToString != 2) {
            throw new IllegalStateException("Expected 2 BlockPos.toString() calls in PixieAIEnterHouse.canUse, got " + replacedToString);
        }

        MethodNode tick = findMethod(cn, "tick", "()V");
        int collapsed = 0;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == ICONST_3) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx != null && nx.getOpcode() == IF_ICMPGE) {
                    tick.instructions.set(n, new InsnNode(ICONST_1));
                    collapsed++;
                }
            }
        }
        if (collapsed != 1) {
            throw new IllegalStateException("Expected 1 loop bound ICONST_3 in PixieAIEnterHouse.tick, got " + collapsed);
        }
        addMarker(cn, "pixie_enter");
        return true;
    }

    // -------------------------------------------------------------------------
    // 1C. IceAndFire PixieAIMoveRandom.canUse(): cheap guards BEFORE clip raycast
    // -------------------------------------------------------------------------
    private static boolean patchPixieAIMoveRandom(ClassNode cn) {
        if (hasMarker(cn, "pixie_move_rand")) return false;
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        InsnList insn = new InsnList();
        LabelNode lFalse = new LabelNode();

        // if (this.pixie.isOwnerClose()) return false;
        insn.add(new VarInsnNode(ALOAD, 0));
        insn.add(new FieldInsnNode(GETFIELD, cn.name, "pixie", "Lcom/github/alexthe666/iceandfire/entity/EntityPixie;"));
        insn.add(new VarInsnNode(ASTORE, 1));
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "com/github/alexthe666/iceandfire/entity/EntityPixie", "isOwnerClose", "()Z", false));
        insn.add(new JumpInsnNode(IFNE, lFalse));
        // if (pixie.isPixieSitting()) return false;
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "com/github/alexthe666/iceandfire/entity/EntityPixie", "isPixieSitting", "()Z", false));
        insn.add(new JumpInsnNode(IFNE, lFalse));
        // if (pixie.getMoveControl().hasWanted()) return false;
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "com/github/alexthe666/iceandfire/entity/EntityPixie", "getMoveControl", "()Lnet/minecraft/world/entity/ai/control/MoveControl;", false));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/ai/control/MoveControl", "hasWanted", "()Z", false));
        insn.add(new JumpInsnNode(IFNE, lFalse));
        // if (pixie.getHousePos() != null) return false;
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "com/github/alexthe666/iceandfire/entity/EntityPixie", "getHousePos", "()Lnet/minecraft/core/BlockPos;", false));
        insn.add(new JumpInsnNode(IFNONNULL, lFalse));
        // if (this.random.nextInt(4) != 0) return false;
        insn.add(new VarInsnNode(ALOAD, 0));
        insn.add(new FieldInsnNode(GETFIELD, cn.name, "random", "Lnet/minecraft/util/RandomSource;"));
        insn.add(new InsnNode(ICONST_4));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
        insn.add(new JumpInsnNode(IFNE, lFalse));
        // this.target = EntityPixie.getPositionRelativetoGround(pixie, pixie.level(), x + nextInt(15) - 7, z + nextInt(15) - 7, random);
        insn.add(new VarInsnNode(ALOAD, 0));
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "com/github/alexthe666/iceandfire/entity/EntityPixie", "level", "()Lnet/minecraft/world/level/Level;", false));
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "com/github/alexthe666/iceandfire/entity/EntityPixie", "getX", "()D", false));
        insn.add(new VarInsnNode(ALOAD, 0));
        insn.add(new FieldInsnNode(GETFIELD, cn.name, "random", "Lnet/minecraft/util/RandomSource;"));
        insn.add(new IntInsnNode(BIPUSH, 15));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
        insn.add(new InsnNode(I2D));
        insn.add(new InsnNode(DADD));
        insn.add(new LdcInsnNode(7.0d));
        insn.add(new InsnNode(DSUB));
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "com/github/alexthe666/iceandfire/entity/EntityPixie", "getZ", "()D", false));
        insn.add(new VarInsnNode(ALOAD, 0));
        insn.add(new FieldInsnNode(GETFIELD, cn.name, "random", "Lnet/minecraft/util/RandomSource;"));
        insn.add(new IntInsnNode(BIPUSH, 15));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
        insn.add(new InsnNode(I2D));
        insn.add(new InsnNode(DADD));
        insn.add(new LdcInsnNode(7.0d));
        insn.add(new InsnNode(DSUB));
        insn.add(new VarInsnNode(ALOAD, 0));
        insn.add(new FieldInsnNode(GETFIELD, cn.name, "random", "Lnet/minecraft/util/RandomSource;"));
        insn.add(new MethodInsnNode(INVOKESTATIC, "com/github/alexthe666/iceandfire/entity/EntityPixie", "getPositionRelativetoGround",
                "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/level/Level;DDLnet/minecraft/util/RandomSource;)Lnet/minecraft/core/BlockPos;", false));
        insn.add(new FieldInsnNode(PUTFIELD, cn.name, "target", "Lnet/minecraft/core/BlockPos;"));
        // return this.isDirectPathBetweenPoints(pixie.blockPosition(), this.target);
        insn.add(new VarInsnNode(ALOAD, 0));
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "com/github/alexthe666/iceandfire/entity/EntityPixie", "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        insn.add(new VarInsnNode(ALOAD, 0));
        insn.add(new FieldInsnNode(GETFIELD, cn.name, "target", "Lnet/minecraft/core/BlockPos;"));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "isDirectPathBetweenPoints",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Z", false));
        insn.add(new InsnNode(IRETURN));

        insn.add(lFalse);
        insn.add(new FrameNode(F_APPEND, 1, new Object[] { "com/github/alexthe666/iceandfire/entity/EntityPixie" }, 0, null));
        insn.add(new InsnNode(ICONST_0));
        insn.add(new InsnNode(IRETURN));

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(insn);
        mn.maxStack = 10;
        mn.maxLocals = 2;
        addMarker(cn, "pixie_move_rand");
        return true;
    }

    // -------------------------------------------------------------------------
    // 1D. IceAndFire PixieAISteal.tick(): defer ArrayList alloc into distance<3 branch
    // -------------------------------------------------------------------------
    private static boolean patchPixieAISteal(ClassNode cn) {
        if (hasMarker(cn, "pixie_steal_alloc")) return false;
        MethodNode tick = findMethod(cn, "tick", "()V");
        // Find: NEW java/util/ArrayList; DUP; INVOKESPECIAL <init>; ASTORE 1
        AbstractInsnNode allocStart = null, allocEnd = null;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ti.desc.equals("java/util/ArrayList")) {
                AbstractInsnNode d = nextReal(n.getNext());
                AbstractInsnNode init = nextReal(d != null ? d.getNext() : null);
                AbstractInsnNode st = nextReal(init != null ? init.getNext() : null);
                if (d != null && d.getOpcode() == DUP
                        && init instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL && mi.name.equals("<init>") && mi.desc.equals("()V")
                        && st instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 1) {
                    allocStart = n;
                    allocEnd = st;
                    break;
                }
            }
        }
        if (allocStart == null) throw new IllegalStateException("Could not find ArrayList alloc in PixieAISteal.tick");
        // Find: ICONST_0; ISTORE 2 (start of inventory slot loop inside distanceToSqr < 3.0 branch)
        AbstractInsnNode loopStart = null;
        for (AbstractInsnNode n = allocEnd.getNext(); n != null; n = n.getNext()) {
            if (n.getOpcode() == ICONST_0) {
                AbstractInsnNode st = nextReal(n.getNext());
                if (st instanceof VarInsnNode vi && vi.getOpcode() == ISTORE && vi.var == 2) {
                    loopStart = n;
                    break;
                }
            }
        }
        if (loopStart == null) throw new IllegalStateException("Could not find loopStart (ICONST_0; ISTORE 2) in PixieAISteal.tick");

        // Replace original alloc with ACONST_NULL; ASTORE 1 (keeps local slot 1 initialized for existing frames!)
        tick.instructions.insertBefore(allocStart, new InsnNode(ACONST_NULL));
        tick.instructions.insertBefore(allocStart, new VarInsnNode(ASTORE, 1));
        AbstractInsnNode cur = allocStart;
        while (true) {
            AbstractInsnNode nx = cur.getNext();
            tick.instructions.remove(cur);
            if (cur == allocEnd) break;
            cur = nx;
        }
        // Allocate ArrayList right before loopStart (inside distanceToSqr < 3.0 && !inventory.isEmpty())
        InsnList lateAlloc = new InsnList();
        lateAlloc.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        lateAlloc.add(new InsnNode(DUP));
        lateAlloc.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        lateAlloc.add(new VarInsnNode(ASTORE, 1));
        tick.instructions.insertBefore(loopStart, lateAlloc);

        addMarker(cn, "pixie_steal_alloc");
        return true;
    }

    // -------------------------------------------------------------------------
    // 1E & 2D. AbstractPathJob.trackingMap -> Collections.synchronizedMap(new WeakHashMap<>())
    // -------------------------------------------------------------------------
    private static boolean patchAbstractPathJob(ClassNode cn) {
        if (hasMarker(cn, "weak_tracking_map")) return false;
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        int patched = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                    && fi.owner.equals(cn.name) && fi.name.equals("trackingMap") && fi.desc.equals("Ljava/util/Map;")) {
                // Walk backwards to NEW java/util/HashMap
                AbstractInsnNode p = n.getPrevious();
                TypeInsnNode newHash = null;
                MethodInsnNode initHash = null;
                while (p != null) {
                    if (p instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                            && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                        initHash = mi;
                    } else if (p instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ti.desc.equals("java/util/HashMap")) {
                        newHash = ti;
                        break;
                    }
                    p = p.getPrevious();
                }
                if (newHash == null || initHash == null) {
                    throw new IllegalStateException("Could not find new HashMap<>() for trackingMap in " + cn.name);
                }
                newHash.desc = "java/util/WeakHashMap";
                initHash.owner = "java/util/WeakHashMap";
                clinit.instructions.insertBefore(n, new MethodInsnNode(INVOKESTATIC, "java/util/Collections",
                        "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                patched++;
            }
        }
        if (patched != 1) throw new IllegalStateException("Expected 1 trackingMap PUTSTATIC in " + cn.name + ", got " + patched);
        addMarker(cn, "weak_tracking_map");
        return true;
    }

    // -------------------------------------------------------------------------
    // 2A. AlexsMobs AMWorldData: synchronizedMap + public static void removeLevel(Level)
    // -------------------------------------------------------------------------
    private static boolean patchAMWorldData(ClassNode cn) {
        if (hasMarker(cn, "am_world_data_evict")) return false;
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        int patched = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                    && fi.owner.equals(cn.name) && fi.name.equals("dataMap") && fi.desc.equals("Ljava/util/Map;")) {
                clinit.instructions.insertBefore(n, new MethodInsnNode(INVOKESTATIC, "java/util/Collections",
                        "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                patched++;
            }
        }
        if (patched != 1) throw new IllegalStateException("Expected 1 dataMap PUTSTATIC in AMWorldData, got " + patched);
        if (!hasMethod(cn, "removeLevel", "(Lnet/minecraft/world/level/Level;)V")) {
            MethodNode rm = new MethodNode(ACC_PUBLIC | ACC_STATIC, "removeLevel",
                    "(Lnet/minecraft/world/level/Level;)V", null, null);
            rm.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "dataMap", "Ljava/util/Map;"));
            rm.instructions.add(new VarInsnNode(ALOAD, 0));
            rm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            rm.instructions.add(new InsnNode(POP));
            rm.instructions.add(new InsnNode(RETURN));
            rm.maxStack = 2;
            rm.maxLocals = 1;
            cn.methods.add(rm);
        }
        addMarker(cn, "am_world_data_evict");
        return true;
    }

    // -------------------------------------------------------------------------
    // 2B. AlexsMobs ServerEvents: synchronizedMap + onLevelUnload + empty-dim guard
    // -------------------------------------------------------------------------
    private static boolean patchServerEvents(ClassNode cn) {
        if (hasMarker(cn, "server_events_opt")) return false;
        // 1) Wrap BEACHED_CACHALOT_WHALE_SPAWNER_MAP in Collections.synchronizedMap
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        int wrapped = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                    && fi.owner.equals(cn.name) && fi.name.equals("BEACHED_CACHALOT_WHALE_SPAWNER_MAP")) {
                clinit.instructions.insertBefore(n, new MethodInsnNode(INVOKESTATIC, "java/util/Collections",
                        "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                wrapped++;
            }
        }
        if (wrapped != 1) throw new IllegalStateException("Expected 1 BEACHED_CACHALOT_WHALE_SPAWNER_MAP PUTSTATIC, got " + wrapped);

        // 2) Guard spawner block in onLevelTick(Level) with if (!serverLevel.players().isEmpty())
        MethodNode onLevelTick = findMethod(cn, "onLevelTick", "(Lnet/minecraft/world/level/Level;)V");
        AbstractInsnNode spawnerMapGet = null;
        JumpInsnNode skipTargetJump = null;
        for (AbstractInsnNode n = onLevelTick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && fi.name.equals("BEACHED_CACHALOT_WHALE_SPAWNER_MAP")) {
                spawnerMapGet = n;
                // Earlier IFNE / IFEQ jumps right to the AMTeleportQueue / OVERWORLD block after spawner.tick()
                break;
            }
        }
        if (spawnerMapGet == null) throw new IllegalStateException("Could not find BEACHED_CACHALOT_WHALE_SPAWNER_MAP in onLevelTick");
        // Find the spawner.tick() call, then the label/next insn right after it
        AbstractInsnNode afterSpawner = null;
        for (AbstractInsnNode n = spawnerMapGet; n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("com/github/alexthe666/alexsmobs/world/BeachedCachalotWhaleSpawner")
                    && mi.name.equals("tick") && mi.desc.equals("()V")) {
                afterSpawner = n.getNext();
                break;
            }
        }
        if (afterSpawner == null) throw new IllegalStateException("Could not find BeachedCachalotWhaleSpawner.tick() in onLevelTick");
        LabelNode lSkipSpawner = new LabelNode();
        onLevelTick.instructions.insertBefore(afterSpawner, lSkipSpawner);
        // Right before spawnerMapGet, local 2 is ServerLevel. If serverLevel.players().isEmpty(), jump to lSkipSpawner.
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 2));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "players", "()Ljava/util/List;", false));
        guard.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(IFNE, lSkipSpawner));
        onLevelTick.instructions.insertBefore(spawnerMapGet, guard);
        // Add matching F_SAME frame at lSkipSpawner (Wait: local 3 might be assigned inside spawner block! Check.)
        // Use F_FULL with locals [this, Level, ServerLevel] — wait check if local 3 is referenced after lSkipSpawner:
        // In javap output, line 60 starts `GETSTATIC AMTeleportQueue.PLAYERS` and overwrites nothing from local 3!
        onLevelTick.instructions.insert(lSkipSpawner, new FrameNode(F_FULL, 3,
                new Object[] { cn.name, "net/minecraft/world/level/Level", "net/minecraft/server/level/ServerLevel" },
                0, new Object[] {}));

        // 3) Add @SubscribeEvent public void onLevelUnload(LevelEvent$Unload)
        if (!hasMethod(cn, "oalgo$onLevelUnload", "(Lnet/neoforged/neoforge/event/level/LevelEvent$Unload;)V")) {
            MethodNode ul = new MethodNode(ACC_PUBLIC, "oalgo$onLevelUnload",
                    "(Lnet/neoforged/neoforge/event/level/LevelEvent$Unload;)V", null, null);
            ul.visibleAnnotations = new ArrayList<>();
            ul.visibleAnnotations.add(new AnnotationNode("Lnet/neoforged/bus/api/SubscribeEvent;"));
            LabelNode lDone = new LabelNode();
            ul.instructions.add(new VarInsnNode(ALOAD, 1));
            ul.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/event/level/LevelEvent$Unload",
                    "getLevel", "()Lnet/minecraft/world/level/LevelAccessor;", false));
            ul.instructions.add(new VarInsnNode(ASTORE, 2));
            ul.instructions.add(new VarInsnNode(ALOAD, 2));
            ul.instructions.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
            ul.instructions.add(new JumpInsnNode(IFEQ, lDone));
            ul.instructions.add(new VarInsnNode(ALOAD, 2));
            ul.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/server/level/ServerLevel"));
            ul.instructions.add(new VarInsnNode(ASTORE, 3));
            ul.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "BEACHED_CACHALOT_WHALE_SPAWNER_MAP", "Ljava/util/Map;"));
            ul.instructions.add(new VarInsnNode(ALOAD, 3));
            ul.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            ul.instructions.add(new InsnNode(POP));
            ul.instructions.add(new VarInsnNode(ALOAD, 3));
            ul.instructions.add(new MethodInsnNode(INVOKESTATIC, "com/github/alexthe666/alexsmobs/world/AMWorldData",
                    "removeLevel", "(Lnet/minecraft/world/level/Level;)V", false));
            ul.instructions.add(lDone);
            ul.instructions.add(new FrameNode(F_APPEND, 1, new Object[] { "net/minecraft/world/level/LevelAccessor" }, 0, null));
            ul.instructions.add(new InsnNode(RETURN));
            ul.maxStack = 2;
            ul.maxLocals = 4;
            cn.methods.add(ul);
        }

        addMarker(cn, "server_events_opt");
        return true;
    }

    // -------------------------------------------------------------------------
    // 2C. AlexsMobs EntityVoidPortal.tick(): guard entity scans behind server+ready checks
    // -------------------------------------------------------------------------
    private static boolean patchEntityVoidPortal(ClassNode cn) {
        if (hasMarker(cn, "void_portal_guard")) return false;
        MethodNode mn = findMethod(cn, "tick", "()V");
        // Find `NEW java/util/ArrayList` and `ALOAD 0; INVOKEVIRTUAL level()Lnet/minecraft/world/level/Level;`
        // followed by `isClientSide()Z` (bci 475..541). Guard the ArrayList + getEntities block with
        // if (level.isClientSide() || getDestination() == null || getLifespan() <= 20 || tickCount <= 20) skip!
        AbstractInsnNode listNew = null;
        AbstractInsnNode clientCheck = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (listNew == null && n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ti.desc.equals("java/util/ArrayList")) {
                listNew = n;
            } else if (listNew != null && n instanceof MethodInsnNode mi && mi.name.equals("isClientSide")) {
                // Find the IFNE jumping to end of tick()
                AbstractInsnNode jf = nextReal(n.getNext());
                if (jf instanceof JumpInsnNode ji && ji.getOpcode() == IFNE) {
                    clientCheck = ji;
                    break;
                }
            }
        }
        if (listNew == null || clientCheck == null) {
            throw new IllegalStateException("Could not locate ArrayList + isClientSide guard in EntityVoidPortal.tick");
        }
        LabelNode skipTarget = ((JumpInsnNode) clientCheck).label;
        // Wait: local 9 (ArrayList) is initialized at listNew; if we jump past listNew to skipTarget,
        // local 9 is never read at/after skipTarget (it's only read inside the server branch before skipTarget!).
        // Verify by BasicVerifier during writeClass!
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(ALOAD, 0));
        pre.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
        pre.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        pre.add(new JumpInsnNode(IFNE, skipTarget));
        pre.add(new VarInsnNode(ALOAD, 0));
        pre.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getDestination", "()Lnet/minecraft/core/BlockPos;", false));
        pre.add(new JumpInsnNode(IFNULL, skipTarget));
        pre.add(new VarInsnNode(ALOAD, 0));
        pre.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getLifespan", "()I", false));
        pre.add(new IntInsnNode(BIPUSH, 20));
        pre.add(new JumpInsnNode(IF_ICMPLE, skipTarget));
        pre.add(new VarInsnNode(ALOAD, 0));
        pre.add(new FieldInsnNode(GETFIELD, cn.name, "tickCount", "I"));
        pre.add(new IntInsnNode(BIPUSH, 20));
        pre.add(new JumpInsnNode(IF_ICMPLE, skipTarget));
        mn.instructions.insertBefore(listNew, pre);
        addMarker(cn, "void_portal_guard");
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. Ecologics Squirrel/Penguin SearchFor*Goal: throttle canUse (16t) & tick (8t)
    // -------------------------------------------------------------------------
    private static boolean patchEcologicsSearchGoal(ClassNode cn, String entityField, String entityDesc, String entityOwner) {
        if (hasMarker(cn, "eco_search_throttle")) return false;
        MethodNode canUse = findMethod(cn, "canUse", "()Z");
        // Insert `(this.<field>.tickCount & 15) != 0 -> return false;` right at the start of canUse()
        InsnList cu = new InsnList();
        LabelNode lCuOk = new LabelNode();
        cu.add(new VarInsnNode(ALOAD, 0));
        cu.add(new FieldInsnNode(GETFIELD, cn.name, entityField, entityDesc));
        cu.add(new FieldInsnNode(GETFIELD, entityOwner, "tickCount", "I"));
        cu.add(new IntInsnNode(BIPUSH, 15));
        cu.add(new InsnNode(IAND));
        cu.add(new JumpInsnNode(IFEQ, lCuOk));
        cu.add(new InsnNode(ICONST_0));
        cu.add(new InsnNode(IRETURN));
        cu.add(lCuOk);
        cu.add(new FrameNode(F_SAME, 0, null, 0, null));
        canUse.instructions.insert(cu);

        MethodNode tick = findMethod(cn, "tick", "()V");
        // Insert `(this.<field>.tickCount & 7) != 0 -> return;` right at the start of tick()
        InsnList tk = new InsnList();
        LabelNode lTkOk = new LabelNode();
        tk.add(new VarInsnNode(ALOAD, 0));
        tk.add(new FieldInsnNode(GETFIELD, cn.name, entityField, entityDesc));
        tk.add(new FieldInsnNode(GETFIELD, entityOwner, "tickCount", "I"));
        tk.add(new IntInsnNode(BIPUSH, 7));
        tk.add(new InsnNode(IAND));
        tk.add(new JumpInsnNode(IFEQ, lTkOk));
        tk.add(new InsnNode(RETURN));
        tk.add(lTkOk);
        tk.add(new FrameNode(F_SAME, 0, null, 0, null));
        tick.instructions.insert(tk);

        addMarker(cn, "eco_search_throttle");
        return true;
    }

    // -------------------------------------------------------------------------
    // 4A/4B. WilderNature CacheStoreGoal & CacheEatGoal: loaded-chunk BE scan
    // -------------------------------------------------------------------------
    private static boolean patchWilderNatureCacheGoal(ClassNode cn, String methodName, String rangeIface,
                                                      String rangeMethod, boolean isEat) {
        if (hasMarker(cn, "wn_cache_scan")) return false;
        MethodNode mn = findMethod(cn, methodName, "()Lnet/minecraft/core/BlockPos;");

        InsnList insn = new InsnList();
        // Level level = this.mob.level();
        insn.add(new VarInsnNode(ALOAD, 0));
        insn.add(new FieldInsnNode(GETFIELD, cn.name, "mob", "Lnet/minecraft/world/entity/PathfinderMob;"));
        insn.add(new VarInsnNode(ASTORE, 1)); // mob
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/PathfinderMob", "level", "()Lnet/minecraft/world/level/Level;", false));
        insn.add(new VarInsnNode(ASTORE, 2)); // level
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/PathfinderMob", "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        insn.add(new VarInsnNode(ASTORE, 3)); // origin
        // BlockPos best = null; double bestDist = Double.MAX_VALUE;
        insn.add(new InsnNode(ACONST_NULL));
        insn.add(new VarInsnNode(ASTORE, 4)); // best
        insn.add(new LdcInsnNode(Double.MAX_VALUE));
        insn.add(new VarInsnNode(DSTORE, 5)); // bestDist (slots 5,6)
        // int range = ((rangeIface) mob).rangeMethod();
        insn.add(new VarInsnNode(ALOAD, 1));
        insn.add(new TypeInsnNode(CHECKCAST, rangeIface));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, rangeIface, rangeMethod, "()I", true));
        insn.add(new VarInsnNode(ISTORE, 7)); // range
        // ex, ey, ez
        insn.add(new VarInsnNode(ALOAD, 3));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        insn.add(new VarInsnNode(ISTORE, 8)); // ex
        insn.add(new VarInsnNode(ALOAD, 3));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        insn.add(new VarInsnNode(ISTORE, 9)); // ey
        insn.add(new VarInsnNode(ALOAD, 3));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        insn.add(new VarInsnNode(ISTORE, 10)); // ez
        // chunk bounds: minCX=(ex-range)>>4, maxCX=(ex+range)>>4, minCZ=(ez-range)>>4, maxCZ=(ez+range)>>4
        insn.add(new VarInsnNode(ILOAD, 8));
        insn.add(new VarInsnNode(ILOAD, 7));
        insn.add(new InsnNode(ISUB));
        insn.add(new InsnNode(ICONST_4));
        insn.add(new InsnNode(ISHR));
        insn.add(new VarInsnNode(ISTORE, 11)); // minCX
        insn.add(new VarInsnNode(ILOAD, 8));
        insn.add(new VarInsnNode(ILOAD, 7));
        insn.add(new InsnNode(IADD));
        insn.add(new InsnNode(ICONST_4));
        insn.add(new InsnNode(ISHR));
        insn.add(new VarInsnNode(ISTORE, 12)); // maxCX
        insn.add(new VarInsnNode(ILOAD, 10));
        insn.add(new VarInsnNode(ILOAD, 7));
        insn.add(new InsnNode(ISUB));
        insn.add(new InsnNode(ICONST_4));
        insn.add(new InsnNode(ISHR));
        insn.add(new VarInsnNode(ISTORE, 13)); // minCZ
        insn.add(new VarInsnNode(ILOAD, 10));
        insn.add(new VarInsnNode(ILOAD, 7));
        insn.add(new InsnNode(IADD));
        insn.add(new InsnNode(ICONST_4));
        insn.add(new InsnNode(ISHR));
        insn.add(new VarInsnNode(ISTORE, 14)); // maxCZ
        // ChunkSource cs = level.getChunkSource();
        insn.add(new VarInsnNode(ALOAD, 2));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getChunkSource", "()Lnet/minecraft/world/level/chunk/ChunkSource;", false));
        insn.add(new VarInsnNode(ASTORE, 15)); // cs
        // int cx = minCX;
        insn.add(new VarInsnNode(ILOAD, 11));
        insn.add(new VarInsnNode(ISTORE, 16)); // cx

        LabelNode lCX = new LabelNode();
        LabelNode lCXEnd = new LabelNode();
        LabelNode lCZ = new LabelNode();
        LabelNode lCZEnd = new LabelNode();
        LabelNode lCZNext = new LabelNode();
        LabelNode lIt = new LabelNode();
        LabelNode lNextBE = new LabelNode();

        Object[] cxLocals = new Object[] {
            cn.name,
            "net/minecraft/world/entity/PathfinderMob",
            "net/minecraft/world/level/Level",
            "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos",
            DOUBLE,
            INTEGER, INTEGER, INTEGER, INTEGER,
            INTEGER, INTEGER, INTEGER, INTEGER,
            "net/minecraft/world/level/chunk/ChunkSource",
            INTEGER
        };
        insn.add(lCX);
        insn.add(new FrameNode(F_FULL, cxLocals.length, cxLocals, 0, new Object[] {}));
        insn.add(new VarInsnNode(ILOAD, 16));
        insn.add(new VarInsnNode(ILOAD, 12));
        insn.add(new JumpInsnNode(IF_ICMPGT, lCXEnd));
        // int cz = minCZ;
        insn.add(new VarInsnNode(ILOAD, 13));
        insn.add(new VarInsnNode(ISTORE, 17)); // cz

        Object[] czLocals = Arrays.copyOf(cxLocals, 17);
        czLocals[16] = INTEGER;
        insn.add(lCZ);
        insn.add(new FrameNode(F_FULL, czLocals.length, czLocals, 0, new Object[] {}));
        insn.add(new VarInsnNode(ILOAD, 17));
        insn.add(new VarInsnNode(ILOAD, 14));
        insn.add(new JumpInsnNode(IF_ICMPGT, lCZEnd));
        // LevelChunk chunk = cs.getChunkNow(cx, cz);
        insn.add(new VarInsnNode(ALOAD, 15));
        insn.add(new VarInsnNode(ILOAD, 16));
        insn.add(new VarInsnNode(ILOAD, 17));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkSource", "getChunkNow", "(II)Lnet/minecraft/world/level/chunk/LevelChunk;", false));
        insn.add(new VarInsnNode(ASTORE, 18)); // chunk
        insn.add(new VarInsnNode(ALOAD, 18));
        insn.add(new JumpInsnNode(IFNULL, lCZNext));
        insn.add(new VarInsnNode(ALOAD, 18));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunk", "getBlockEntities", "()Ljava/util/Map;", false));
        insn.add(new VarInsnNode(ASTORE, 19)); // bes
        insn.add(new VarInsnNode(ALOAD, 19));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        insn.add(new JumpInsnNode(IFNE, lCZNext));
        insn.add(new VarInsnNode(ALOAD, 19));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        insn.add(new VarInsnNode(ASTORE, 20)); // it

        Object[] itLocals = Arrays.copyOf(czLocals, 20);
        itLocals[17] = "net/minecraft/world/level/chunk/LevelChunk";
        itLocals[18] = "java/util/Map";
        itLocals[19] = "java/util/Iterator";
        insn.add(lIt);
        insn.add(new FrameNode(F_FULL, itLocals.length, itLocals, 0, new Object[] {}));
        insn.add(new VarInsnNode(ALOAD, 20));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insn.add(new JumpInsnNode(IFEQ, lCZNext));
        insn.add(new VarInsnNode(ALOAD, 20));
        insn.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insn.add(new VarInsnNode(ASTORE, 21));
        insn.add(new VarInsnNode(ALOAD, 21));
        insn.add(new TypeInsnNode(INSTANCEOF, "net/satisfy/wildernature/core/block/entity/HollowCacheBlockEntity"));
        insn.add(new JumpInsnNode(IFEQ, lNextBE));
        insn.add(new VarInsnNode(ALOAD, 21));
        insn.add(new TypeInsnNode(CHECKCAST, "net/satisfy/wildernature/core/block/entity/HollowCacheBlockEntity"));
        insn.add(new VarInsnNode(ASTORE, 22));
        // Check eligibility before distSqr
        if (isEat) {
            insn.add(new VarInsnNode(ALOAD, 1));
            insn.add(new TypeInsnNode(CHECKCAST, rangeIface));
            insn.add(new VarInsnNode(ALOAD, 22));
            insn.add(new MethodInsnNode(INVOKEINTERFACE, rangeIface, "hasEdibleItemInCache",
                    "(Lnet/satisfy/wildernature/core/block/entity/HollowCacheBlockEntity;)Z", true));
            insn.add(new JumpInsnNode(IFEQ, lNextBE));
        } else {
            insn.add(new VarInsnNode(ALOAD, 22));
            insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/satisfy/wildernature/core/block/entity/HollowCacheBlockEntity",
                    "hasFreeSlot", "()Z", false));
            insn.add(new JumpInsnNode(IFEQ, lNextBE));
        }
        // Check exact bounds: |x-ex|<=range, |y-ey|<=5, |z-ez|<=range
        insn.add(new VarInsnNode(ALOAD, 22));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        insn.add(new VarInsnNode(ASTORE, 23));
        insn.add(new VarInsnNode(ALOAD, 23));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        insn.add(new VarInsnNode(ILOAD, 8));
        insn.add(new InsnNode(ISUB));
        insn.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
        insn.add(new VarInsnNode(ILOAD, 7));
        insn.add(new JumpInsnNode(IF_ICMPGT, lNextBE));
        insn.add(new VarInsnNode(ALOAD, 23));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        insn.add(new VarInsnNode(ILOAD, 9));
        insn.add(new InsnNode(ISUB));
        insn.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
        insn.add(new InsnNode(ICONST_5));
        insn.add(new JumpInsnNode(IF_ICMPGT, lNextBE));
        insn.add(new VarInsnNode(ALOAD, 23));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        insn.add(new VarInsnNode(ILOAD, 10));
        insn.add(new InsnNode(ISUB));
        insn.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
        insn.add(new VarInsnNode(ILOAD, 7));
        insn.add(new JumpInsnNode(IF_ICMPGT, lNextBE));
        // double d = pos.distSqr(origin); if (d < bestDist) { bestDist = d; best = pos; }
        insn.add(new VarInsnNode(ALOAD, 23));
        insn.add(new VarInsnNode(ALOAD, 3));
        insn.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "distSqr", "(Lnet/minecraft/core/Vec3i;)D", false));
        insn.add(new VarInsnNode(DSTORE, 24));
        insn.add(new VarInsnNode(DLOAD, 24));
        insn.add(new VarInsnNode(DLOAD, 5));
        insn.add(new InsnNode(DCMPG));
        insn.add(new JumpInsnNode(IFGE, lNextBE));
        insn.add(new VarInsnNode(DLOAD, 24));
        insn.add(new VarInsnNode(DSTORE, 5));
        insn.add(new VarInsnNode(ALOAD, 23));
        insn.add(new VarInsnNode(ASTORE, 4));

        insn.add(lNextBE);
        insn.add(new FrameNode(F_FULL, itLocals.length, itLocals, 0, new Object[] {}));
        insn.add(new JumpInsnNode(GOTO, lIt));

        insn.add(lCZNext);
        insn.add(new FrameNode(F_FULL, czLocals.length, czLocals, 0, new Object[] {}));
        insn.add(new IincInsnNode(17, 1));
        insn.add(new JumpInsnNode(GOTO, lCZ));

        insn.add(lCZEnd);
        insn.add(new FrameNode(F_FULL, cxLocals.length, cxLocals, 0, new Object[] {}));
        insn.add(new IincInsnNode(16, 1));
        insn.add(new JumpInsnNode(GOTO, lCX));

        insn.add(lCXEnd);
        insn.add(new FrameNode(F_FULL, cxLocals.length, cxLocals, 0, new Object[] {}));
        insn.add(new VarInsnNode(ALOAD, 4));
        insn.add(new InsnNode(ARETURN));

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(insn);
        mn.maxStack = 6;
        mn.maxLocals = 26;
        addMarker(cn, "wn_cache_scan");
        return true;
    }

    // -------------------------------------------------------------------------
    // 4C. WilderNature BisonHerdRunGoal: ConcurrentHashMap + prune expired waves in addWave
    // -------------------------------------------------------------------------
    private static boolean patchBisonHerdRunGoal(ClassNode cn) {
        if (hasMarker(cn, "bison_waves_safe")) return false;
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        int patched = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                    && fi.owner.equals(cn.name) && fi.name.equals("WAVES")) {
                AbstractInsnNode p = n.getPrevious();
                TypeInsnNode newHash = null;
                MethodInsnNode initHash = null;
                while (p != null) {
                    if (p instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                            && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                        initHash = mi;
                    } else if (p instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ti.desc.equals("java/util/HashMap")) {
                        newHash = ti;
                        break;
                    }
                    p = p.getPrevious();
                }
                if (newHash == null || initHash == null) {
                    throw new IllegalStateException("Could not find new HashMap<>() for WAVES");
                }
                newHash.desc = "java/util/concurrent/ConcurrentHashMap";
                initHash.owner = "java/util/concurrent/ConcurrentHashMap";
                patched++;
            }
        }
        if (patched != 1) throw new IllegalStateException("Expected 1 WAVES PUTSTATIC, got " + patched);

        // In addWave(ResourceKey, Wave), prune expired waves (w.until < wave.start - 2L) before adding
        String waveDesc = "Lnet/satisfy/wildernature/core/entity/ai/goal/animal/BisonGoals$BisonHerdRunGoal$Wave;";
        String waveOwner = "net/satisfy/wildernature/core/entity/ai/goal/animal/BisonGoals$BisonHerdRunGoal$Wave";
        MethodNode addWave = findMethod(cn, "addWave",
                "(Lnet/minecraft/resources/ResourceKey;" + waveDesc + ")V");
        InsnList prune = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        // long now = wave.start - 2L; Iterator it = list.iterator();
        prune.add(new VarInsnNode(ALOAD, 1));
        prune.add(new FieldInsnNode(GETFIELD, waveOwner, "start", "J"));
        prune.add(new LdcInsnNode(2L));
        prune.add(new InsnNode(LSUB));
        prune.add(new VarInsnNode(LSTORE, 3)); // now (slots 3,4)
        prune.add(new VarInsnNode(ALOAD, 2));
        prune.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        prune.add(new VarInsnNode(ASTORE, 5)); // it
        prune.add(lLoop);
        prune.add(new FrameNode(F_FULL, 5, new Object[] {
            "net/minecraft/resources/ResourceKey", waveOwner, "java/util/List", LONG, "java/util/Iterator"
        }, 0, new Object[] {}));
        prune.add(new VarInsnNode(ALOAD, 5));
        prune.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        prune.add(new JumpInsnNode(IFEQ, lDone));
        prune.add(new VarInsnNode(ALOAD, 5));
        prune.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        prune.add(new TypeInsnNode(CHECKCAST, waveOwner));
        prune.add(new FieldInsnNode(GETFIELD, waveOwner, "until", "J"));
        prune.add(new VarInsnNode(LLOAD, 3));
        prune.add(new InsnNode(LCMP));
        prune.add(new JumpInsnNode(IFGE, lLoop));
        prune.add(new VarInsnNode(ALOAD, 5));
        prune.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
        prune.add(new JumpInsnNode(GOTO, lLoop));
        prune.add(lDone);
        prune.add(new FrameNode(F_FULL, 5, new Object[] {
            "net/minecraft/resources/ResourceKey", waveOwner, "java/util/List", LONG, "java/util/Iterator"
        }, 0, new Object[] {}));

        // Insert right before `ALOAD 2; ALOAD 1; INVOKEINTERFACE List.add`
        AbstractInsnNode insertAt = null;
        for (AbstractInsnNode n = addWave.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 2) {
                insertAt = n.getNext();
                break;
            }
        }
        if (insertAt == null) throw new IllegalStateException("Could not find ASTORE 2 in BisonHerdRunGoal.addWave");
        addWave.instructions.insertBefore(insertAt, prune);
        addWave.maxLocals = Math.max(addWave.maxLocals, 6);
        addWave.maxStack = Math.max(addWave.maxStack, 4);

        addMarker(cn, "bison_waves_safe");
        return true;
    }

    public static void main(String[] args) throws Exception {
        String classKey = args[0];
        Path inFile = Path.of(args[1]);
        Path outFile = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inFile);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        boolean changed = switch (classKey) {
            case "com/github/alexthe666/iceandfire/entity/EntityPixie.class" -> patchEntityPixie(cn);
            case "com/github/alexthe666/iceandfire/entity/ai/PixieAIEnterHouse.class" -> patchPixieAIEnterHouse(cn);
            case "com/github/alexthe666/iceandfire/entity/ai/PixieAIMoveRandom.class" -> patchPixieAIMoveRandom(cn);
            case "com/github/alexthe666/iceandfire/entity/ai/PixieAISteal.class" -> patchPixieAISteal(cn);
            case "com/github/alexthe666/iceandfire/pathfinding/raycoms/pathjobs/AbstractPathJob.class" -> patchAbstractPathJob(cn);
            case "com/github/alexthe666/alexsmobs/world/AMWorldData.class" -> patchAMWorldData(cn);
            case "com/github/alexthe666/alexsmobs/event/ServerEvents.class" -> patchServerEvents(cn);
            case "com/github/alexthe666/alexsmobs/entity/EntityVoidPortal.class" -> patchEntityVoidPortal(cn);
            case "com/github/alexthe666/alexsmobs/citadel/server/entity/pathfinding/raycoms/pathjobs/AbstractPathJob.class" -> patchAbstractPathJob(cn);
            case "samebutdifferent/ecologics/entity/Squirrel$SquirrelSearchForSaplingsGoal.class" -> patchEcologicsSearchGoal(
                    cn, "squirrel", "Lsamebutdifferent/ecologics/entity/Squirrel;", "samebutdifferent/ecologics/entity/Squirrel");
            case "samebutdifferent/ecologics/entity/Penguin$PenguinSearchForItemsGoal.class" -> patchEcologicsSearchGoal(
                    cn, "penguin", "Lsamebutdifferent/ecologics/entity/Penguin;", "samebutdifferent/ecologics/entity/Penguin");
            case "net/satisfy/wildernature/core/entity/ai/goal/CacheStoreGoal.class" -> patchWilderNatureCacheGoal(
                    cn, "findNearestAvailableCache", "net/satisfy/wildernature/core/entity/ai/behavior/CacheStoringMob", "getCacheSearchRange", false);
            case "net/satisfy/wildernature/core/entity/ai/goal/CacheEatGoal.class" -> patchWilderNatureCacheGoal(
                    cn, "findNearestFoodCache", "net/satisfy/wildernature/core/entity/ai/behavior/CacheEatingMob", "getCacheEatSearchRange", true);
            case "net/satisfy/wildernature/core/entity/ai/goal/animal/BisonGoals$BisonHerdRunGoal.class" -> patchBisonHerdRunGoal(cn);
            default -> throw new IllegalArgumentException("Unknown class: " + classKey);
        };

        if (changed) {
            byte[] out = writeClass(cn, classKey);
            Files.write(outFile, out);
            System.out.println("PATCHED");
        } else {
            System.out.println("ALREADY");
        }
    }
}
'''


def _compile_patcher(asm_cp: str, work_dir: Path) -> Path:
    javac, _ = find_java_tools()
    src = work_dir / "PatchSrvhh01.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    proc = subprocess.run(
        [javac, "--release", "21", "-cp", asm_cp, str(src)],
        cwd=work_dir,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return work_dir


def _resolve_targets(inputs: list[str]) -> list[tuple[str, Path]]:
    found: dict[str, Path] = {}
    for raw in inputs:
        p = Path(raw)
        if p.is_file() and p.name in JAR_CLASSES:
            found[p.name] = p
        elif p.is_dir():
            for name in JAR_CLASSES:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        else:
            raise FileNotFoundError(f"Path not found or unrecognized target: {raw}")
    return [(name, found[name]) for name in JAR_CLASSES if name in found]


def _patch_jar(jar_name: str, jar_path: Path, class_list: list[str], asm_cp: str,
               classes_dir: Path, apply: bool) -> tuple[int, int]:
    _, java = find_java_tools()
    cp = f"{classes_dir}{os.pathsep}{asm_cp}"
    replacements: dict[str, bytes] = {}
    already = 0
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        for cls in class_list:
            if cls not in names:
                raise KeyError(f"Missing entry {cls} in {jar_path}")
            raw = zin.read(cls)
            in_file = classes_dir / "in.class"
            out_file = classes_dir / "out.class"
            if out_file.exists():
                out_file.unlink()
            in_file.write_bytes(raw)
            proc = subprocess.run(
                [java, "-Xverify:all", "-cp", cp, "PatchSrvhh01", cls, str(in_file), str(out_file)],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"Patch failed on {jar_name}!{cls}:\n{proc.stdout}\n{proc.stderr}")
            status = proc.stdout.strip().splitlines()[-1]
            if status == "PATCHED":
                replacements[cls] = out_file.read_bytes()
            elif status == "ALREADY":
                already += 1
            else:
                raise RuntimeError(f"Unexpected patcher output for {cls}: {proc.stdout!r}")

    if apply and replacements:
        tmp = jar_path.with_name(jar_path.name + ".srvhh01.tmp")
        if tmp.exists():
            tmp.unlink()
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    write_zip_entry(zout, zi, data)
            verify_zip_integrity(tmp)
            atomic_replace(tmp, jar_path)
        except BaseException:
            if tmp.exists():
                tmp.unlink()
            raise

    return len(replacements), already


def main() -> int:
    parser = argparse.ArgumentParser(description="OW2 ASM 9.x patcher for Slice 1 entity AI/pathfinding/leak hotspots (MC 26.4).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Report pending vs already-patched classes without writing.")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically to target JARs.")
    parser.add_argument("targets", nargs="+", help="Mods directory or explicit JAR path(s).")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs.")
    args = parser.parse_args()

    try:
        targets = _resolve_targets(args.targets)
        if not targets:
            print("ERROR: No matching Slice 1 JARs found.", file=sys.stderr)
            return 2
        asm_cp = find_asm_classpath(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="srvhh01_") as td:
            work_dir = Path(td)
            _compile_patcher(asm_cp, work_dir)
            total_pending = 0
            total_already = 0
            for jar_name, jar_path in targets:
                p_cnt, a_cnt = _patch_jar(jar_name, jar_path, JAR_CLASSES[jar_name], asm_cp, work_dir, apply=args.apply)
                total_pending += p_cnt
                total_already += a_cnt
                action = "APPLIED" if (args.apply and p_cnt) else ("PENDING" if p_cnt else "OK")
                print(f"[{action}] {jar_name}: patched={p_cnt} already={a_cnt}")
            print(f"Summary: total_changed={total_pending} total_already={total_already}")
            if args.check and total_pending > 0:
                return 1
            return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
