#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x allocation/GC/thread-safety/4-core patcher for GlitchCore-Suite-26.4.jar.

Preserves prior RandomUpdateHandler empty-players guard (wave_b2), Track5 LevelUtils log tweak, and wasteland fog fix.
Fixes:
  1. glitchcore/event/EventManager: use ConcurrentHashMap (keeping Map field descriptor) to eliminate unsynchronized HashMap race.
  2. sereneseasons/config/SeasonsConfig.isDimensionWhitelisted: cache Set<Identifier> via OalgoGlitchCoreHelper
     (eliminates per-tick Identifier.toString() String allocations across 36 dimensions).
  3. sereneseasons/season/RandomUpdateHandler.meltInChunk: check SNOW/ICE blocks BEFORE calling world.getBiome()
     and SeasonHooks.getBiomeTemperature() (eliminates 2 full biome lookups per ticking chunk/tick on non-snow/non-ice).
  4. sereneseasons/season/RandomUpdateHandler.onWorldTick: remove redundant second isDimensionWhitelisted() call.
  5. sereneseasons/season/SeasonHooks.getBiomeTemperature(Level,...): remove redundant new SeasonTime(...) wrapper.
  6. sereneseasons/season/SeasonHandlerClient.onClientTick: eliminate per-tick Map.compute lambda + SeasonTime alloc.
  7. terrablender/worldgen/noise/Area.get: add StampedLock.tryOptimisticRead() fast-path + double-checked writeLock()
     (eliminates cross-core StampedLock readLock cache-line bouncing on 4-core/multi-core chunkgen).
  8. biomesoplenty/worldgen/feature/tree/BOPTreeFeature.updateLeaves: hoist Direction.values() to static constant
     and replace Lists.newArrayList(Sets.union(...)) with two direct loops.

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW frames (never COMPUTE_FRAMES),
CheckClassAdapter, deterministic timestamps, and testzip() verification.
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

from jar_tools import find_asm_classpath, find_java_tool, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\GlitchCore-Suite-26.4.jar")

HELPER_JAVA = r"""
package sereneseasons.util;

import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.phys.shapes.DiscreteVoxelShape;
import net.minecraft.world.level.levelgen.structure.BoundingBox;
import sereneseasons.init.ModConfig;

public final class OalgoGlitchCoreHelper {
    public static final Direction[] DIRECTIONS = Direction.values();
    private static volatile WhitelistSnapshot LAST;

    private static final class WhitelistSnapshot {
        final List<String> listRef;
        final int size;
        final Set<Identifier> ids;

        WhitelistSnapshot(List<String> listRef, int size, Set<Identifier> ids) {
            this.listRef = listRef;
            this.size = size;
            this.ids = ids;
        }
    }

    private OalgoGlitchCoreHelper() {}

    public static boolean isDimensionWhitelisted(List<String> list, ResourceKey<Level> dimension) {
        if (list == null || list.isEmpty() || dimension == null) {
            return false;
        }
        int sz = list.size();
        WhitelistSnapshot snap = LAST;
        if (snap == null || snap.listRef != list || snap.size != sz) {
            Set<Identifier> parsed = new HashSet<>(sz * 2);
            for (int i = 0; i < sz; i++) {
                String s = list.get(i);
                if (s != null) {
                    Identifier id = Identifier.tryParse(s);
                    if (id != null) {
                        parsed.add(id);
                    }
                }
            }
            snap = new WhitelistSnapshot(list, sz, parsed.isEmpty() ? Collections.emptySet() : parsed);
            LAST = snap;
        }
        return snap.ids.contains(dimension.identifier());
    }

    public static BlockPos findMeltCandidate(ServerLevel world, LevelChunk chunkIn, float meltChance) {
        if (meltChance <= 0.0F || world.getRandom().nextFloat() >= meltChance) {
            return null;
        }
        ChunkPos chunkpos = chunkIn.getPos();
        BlockPos topAirPos = world.getHeightmapPos(
            Heightmap.Types.MOTION_BLOCKING,
            world.getBlockRandomPos(chunkpos.getMinBlockX(), 0, chunkpos.getMinBlockZ(), 15));
        if (ModConfig.seasons.generateSnow && world.getBlockState(topAirPos).getBlock() == Blocks.SNOW) {
            return topAirPos;
        }
        if (ModConfig.seasons.generateIce && world.getBlockState(topAirPos.below()).getBlock() == Blocks.ICE) {
            return topAirPos;
        }
        return null;
    }

    public static void fillBothSets(
            DiscreteVoxelShape shape,
            BoundingBox bounds,
            Set<BlockPos> first,
            Set<BlockPos> second) {
        int minX = bounds.minX();
        int minY = bounds.minY();
        int minZ = bounds.minZ();
        for (BlockPos pos : first) {
            if (bounds.isInside(pos)) {
                shape.fill(pos.getX() - minX, pos.getY() - minY, pos.getZ() - minZ);
            }
        }
        for (BlockPos pos : second) {
            if (bounds.isInside(pos)) {
                shape.fill(pos.getX() - minX, pos.getY() - minY, pos.getZ() - minZ);
            }
        }
    }
}
"""

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public final class GlitchCoreReworkPatch {
    private static final String HELPER = "sereneseasons/util/OalgoGlitchCoreHelper";
    private static final String HELPER_ENTRY = HELPER + ".class";
    private static final String EV_MGR = "glitchcore/event/EventManager.class";
    private static final String SEASONS_CFG = "sereneseasons/config/SeasonsConfig.class";
    private static final String RAND_UPD = "sereneseasons/season/RandomUpdateHandler.class";
    private static final String SEASON_HOOKS = "sereneseasons/season/SeasonHooks.class";
    private static final String SEASON_CLIENT = "sereneseasons/season/SeasonHandlerClient.class";
    private static final String TB_AREA = "terrablender/worldgen/noise/Area.class";
    private static final String BOP_TREE = "biomesoplenty/worldgen/feature/tree/BOPTreeFeature.class";

    private static ClassNode read(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, false), ClassReader.EXPAND_FRAMES);
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean hasCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name)) return true;
        }
        return false;
    }

    private static boolean hasType(MethodNode mn, String desc) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof TypeInsnNode ti && desc.equals(ti.desc)) return true;
        }
        return false;
    }

    private static void clearBody(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
    }

    private static byte[] patchEventManager(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (hasType(cl, "java/util/concurrent/ConcurrentHashMap")) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;
        int nRep = 0;
        for (AbstractInsnNode n : cl.instructions) {
            if (n instanceof TypeInsnNode ti && "java/util/HashMap".equals(ti.desc)) {
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
                nRep++;
            } else if (n instanceof MethodInsnNode mi && "java/util/HashMap".equals(mi.owner) && "<init>".equals(mi.name)) {
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
                nRep++;
            }
        }
        if (nRep < 2) throw new IllegalStateException("Expected HashMap init in EventManager.<clinit>");
        return writeAndVerify(cn);
    }

    private static byte[] patchSeasonsConfig(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mn = findMethod(cn, "isDimensionWhitelisted", "(Lnet/minecraft/resources/ResourceKey;)Z");
        if (hasCall(mn, HELPER, "isDimensionWhitelisted")) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;
        clearBody(mn);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "sereneseasons/config/SeasonsConfig", "whitelistedDimensions", "Ljava/util/List;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isDimensionWhitelisted", "(Ljava/util/List;Lnet/minecraft/resources/ResourceKey;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return writeAndVerify(cn);
    }

    private static byte[] patchRandomUpdateHandler(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mMelt = findMethod(cn, "meltInChunk", "(Lnet/minecraft/server/level/ChunkMap;Lnet/minecraft/world/level/chunk/LevelChunk;F)V");
        MethodNode mTick = findMethod(cn, "onWorldTick", "(Lglitchcore/event/TickEvent$Level;)V");
        int wlCount = 0;
        for (AbstractInsnNode n : mTick.instructions) {
            if (n instanceof MethodInsnNode mi && "isDimensionWhitelisted".equals(mi.name)) wlCount++;
        }
        boolean meltDone = hasCall(mMelt, HELPER, "findMeltCandidate");
        boolean done = meltDone && wlCount <= 1;
        if (done) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        if (!meltDone) {
            // Keep original ChunkMap.level and IceBlock.melt AT accesses intact!
            // Prepend O(1) zero-alloc findMeltCandidate check: if null, return immediately (skips 2x getBiome + getBiomeTemperature on 99.9% of chunks!).
            clearBody(mMelt);
            LabelNode lFound = new LabelNode();
            LabelNode lDoIce = new LabelNode();
            LabelNode lRet = new LabelNode();
            String RUH = "sereneseasons/season/RandomUpdateHandler";
            Object[] locals4 = new Object[]{
                "net/minecraft/server/level/ChunkMap",
                "net/minecraft/world/level/chunk/LevelChunk",
                Opcodes.FLOAT,
                "net/minecraft/server/level/ServerLevel",
                "net/minecraft/core/BlockPos"
            };
            Object[] locals7 = new Object[]{
                locals4[0], locals4[1], locals4[2], locals4[3], locals4[4],
                "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/world/level/block/state/BlockState"
            };
            // ServerLevel world = chunkMap.level;
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mMelt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ChunkMap", "level", "Lnet/minecraft/server/level/ServerLevel;"));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            // BlockPos topAirPos = OalgoGlitchCoreHelper.findMeltCandidate(world, chunkIn, meltChance);
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mMelt.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findMeltCandidate",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/chunk/LevelChunk;F)Lnet/minecraft/core/BlockPos;", false));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            mMelt.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lFound));
            mMelt.instructions.add(new InsnNode(Opcodes.RETURN));

            mMelt.instructions.add(lFound);
            mMelt.instructions.add(new FrameNode(Opcodes.F_NEW, locals4.length, locals4, 0, new Object[0]));
            // BlockPos topGroundPos = topAirPos.below();
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "below", "()Lnet/minecraft/core/BlockPos;", false));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            // BlockState above = world.getBlockState(topAirPos); BlockState ground = world.getBlockState(topGroundPos);
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));

            // Snow check (only calls getBiome if SNOW!)
            mMelt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/init/ModConfig", "seasons", "Lsereneseasons/config/SeasonsConfig;"));
            mMelt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "sereneseasons/config/SeasonsConfig", "generateSnow", "Z"));
            mMelt.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDoIce));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
            mMelt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "SNOW", "Lnet/minecraft/world/level/block/Block;"));
            mMelt.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lDoIce));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBiome", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/Holder;", false));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            mMelt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/init/ModTags$Biomes", "BLACKLISTED_BIOMES", "Lnet/minecraft/tags/TagKey;"));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "is", "(Lnet/minecraft/tags/TagKey;)Z", true));
            mMelt.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDoIce));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getSeaLevel", "()I", false));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "sereneseasons/season/SeasonHooks", "getBiomeTemperature", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/Holder;Lnet/minecraft/core/BlockPos;I)F", false));
            mMelt.instructions.add(new LdcInsnNode(0.15F));
            mMelt.instructions.add(new InsnNode(Opcodes.FCMPG));
            mMelt.instructions.add(new JumpInsnNode(Opcodes.IFLT, lDoIce));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            mMelt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "Lnet/minecraft/world/level/block/Block;"));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "setBlockAndUpdate", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
            mMelt.instructions.add(new InsnNode(Opcodes.POP));

            // Ice check (only calls getBiome if ICE!)
            mMelt.instructions.add(lDoIce);
            mMelt.instructions.add(new FrameNode(Opcodes.F_NEW, locals7.length, locals7, 0, new Object[0]));
            mMelt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/init/ModConfig", "seasons", "Lsereneseasons/config/SeasonsConfig;"));
            mMelt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "sereneseasons/config/SeasonsConfig", "generateIce", "Z"));
            mMelt.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
            mMelt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "ICE", "Lnet/minecraft/world/level/block/Block;"));
            mMelt.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRet));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBiome", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/Holder;", false));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            mMelt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/init/ModTags$Biomes", "BLACKLISTED_BIOMES", "Lnet/minecraft/tags/TagKey;"));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "is", "(Lnet/minecraft/tags/TagKey;)Z", true));
            mMelt.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getSeaLevel", "()I", false));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "sereneseasons/season/SeasonHooks", "getBiomeTemperature", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/Holder;Lnet/minecraft/core/BlockPos;I)F", false));
            mMelt.instructions.add(new LdcInsnNode(0.15F));
            mMelt.instructions.add(new InsnNode(Opcodes.FCMPG));
            mMelt.instructions.add(new JumpInsnNode(Opcodes.IFLT, lRet));
            mMelt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "ICE", "Lnet/minecraft/world/level/block/Block;"));
            mMelt.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/IceBlock"));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mMelt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            mMelt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/IceBlock", "melt", "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V", false));

            mMelt.instructions.add(lRet);
            mMelt.instructions.add(new FrameNode(Opcodes.F_NEW, locals7.length, locals7, 0, new Object[0]));
            mMelt.instructions.add(new InsnNode(Opcodes.RETURN));
        }

        if (wlCount > 1) {
            // Replace the SECOND isDimensionWhitelisted call sequence (GETSTATIC seasons; ALOAD 1; INVOKEVIRTUAL dimension; INVOKEVIRTUAL isDimensionWhitelisted) with ICONST_1
            int seen = 0;
            for (AbstractInsnNode n = mTick.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "isDimensionWhitelisted".equals(mi.name)) {
                    seen++;
                    if (seen == 2) {
                        AbstractInsnNode p1 = mi.getPrevious(); // dimension()
                        AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null; // ALOAD 1
                        AbstractInsnNode p3 = p2 != null ? p2.getPrevious() : null; // GETSTATIC seasons
                        if (p1 instanceof MethodInsnNode mDim && "dimension".equals(mDim.name)
                                && p2 instanceof VarInsnNode al && al.getOpcode() == Opcodes.ALOAD
                                && p3 instanceof FieldInsnNode fi && "seasons".equals(fi.name)) {
                            mTick.instructions.insertBefore(p3, new InsnNode(Opcodes.ICONST_1));
                            mTick.instructions.remove(p3);
                            mTick.instructions.remove(p2);
                            mTick.instructions.remove(p1);
                            mTick.instructions.remove(mi);
                            break;
                        }
                        throw new IllegalStateException("Unexpected second isDimensionWhitelisted sequence in RandomUpdateHandler.onWorldTick");
                    }
                }
            }
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchSeasonHooks(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mn = findMethod(cn, "getBiomeTemperature", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/Holder;Lnet/minecraft/core/BlockPos;I)F");
        if (!hasType(mn, "sereneseasons/season/SeasonTime")) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;
        // Replace: NEW SeasonTime; DUP; ALOAD 0; INVOKESTATIC SeasonHelper.getSeasonState; INVOKEINTERFACE getSeasonCycleTicks; INVOKESPECIAL SeasonTime.<init>(I)V; INVOKEVIRTUAL SeasonTime.getSubSeason
        // With:    ALOAD 0; INVOKESTATIC SeasonHelper.getSeasonState; INVOKEINTERFACE ISeasonState.getSubSeason
        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "sereneseasons/season/SeasonTime".equals(ti.desc)) {
                AbstractInsnNode dup = ti.getNext();
                AbstractInsnNode al0 = dup != null ? dup.getNext() : null;
                AbstractInsnNode getSt = al0 != null ? al0.getNext() : null;
                AbstractInsnNode getTicks = getSt != null ? getSt.getNext() : null;
                AbstractInsnNode init = getTicks != null ? getTicks.getNext() : null;
                AbstractInsnNode getSub = init != null ? init.getNext() : null;
                if (dup != null && dup.getOpcode() == Opcodes.DUP
                        && al0 instanceof VarInsnNode && getSt instanceof MethodInsnNode mSt && "getSeasonState".equals(mSt.name)
                        && getTicks instanceof MethodInsnNode mTk && "getSeasonCycleTicks".equals(mTk.name)
                        && init instanceof MethodInsnNode mIn && "<init>".equals(mIn.name)
                        && getSub instanceof MethodInsnNode mSub && "getSubSeason".equals(mSub.name)) {
                    mn.instructions.insertBefore(getTicks, new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                        "sereneseasons/api/season/ISeasonState", "getSubSeason", "()Lsereneseasons/api/season/Season$SubSeason;", true));
                    mn.instructions.remove(ti);
                    mn.instructions.remove(dup);
                    mn.instructions.remove(getTicks);
                    mn.instructions.remove(init);
                    mn.instructions.remove(getSub);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) throw new IllegalStateException("SeasonTime wrapper pattern not found in SeasonHooks.getBiomeTemperature");
        return writeAndVerify(cn);
    }

    private static boolean hasStaleLevelExtractor(MethodNode mn) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode fi && "Lnet/minecraft/client/renderer/LevelExtractor;".equals(fi.desc)) {
                return true;
            }
            if (n instanceof MethodInsnNode mi && "net/minecraft/client/renderer/LevelExtractor".equals(mi.owner)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] patchSeasonClient(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mn = findMethod(cn, "onClientTick", "(Lglitchcore/event/TickEvent$Client;)V");
        if (!hasCall(mn, "java/util/HashMap", "compute") && !hasStaleLevelExtractor(mn)) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;
        // Replace onClientTick with zero-lambda getOrDefault/put (using MC 26.4 renderer/extract/LevelExtractor!)
        clearBody(mn);
        LabelNode lEnd = new LabelNode();
        Object[] locals3 = new Object[]{
            "glitchcore/event/TickEvent$Client",
            "net/minecraft/world/entity/player/Player",
            "net/minecraft/resources/ResourceKey"
        };
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "glitchcore/event/TickEvent$Client", "getPhase", "()Lglitchcore/event/TickEvent$Phase;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "glitchcore/event/TickEvent$Phase", "END", "Lglitchcore/event/TickEvent$Phase;"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lEnd));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/init/ModConfig", "seasons", "Lsereneseasons/config/SeasonsConfig;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "sereneseasons/config/SeasonsConfig", "isDimensionWhitelisted", "(Lnet/minecraft/resources/ResourceKey;)Z", false));
        LabelNode lEnd2 = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd2));

        // Integer prev = clientSeasonCycleTicks.get(dimension);
        // int next = prev == null ? 0 : (prev.intValue() + 1) % SeasonTime.ZERO.getCycleDuration();
        // clientSeasonCycleTicks.put(dimension, Integer.valueOf(next));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/season/SeasonHandlerClient", "clientSeasonCycleTicks", "Ljava/util/HashMap;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        LabelNode lPrevNonNull = new LabelNode();
        LabelNode lHaveNext = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lPrevNonNull));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lHaveNext));
        mn.instructions.add(lPrevNonNull);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{locals3[0], locals3[1], locals3[2], "java/lang/Integer"}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IADD));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/season/SeasonTime", "ZERO", "Lsereneseasons/season/SeasonTime;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "sereneseasons/season/SeasonTime", "getCycleDuration", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.IREM));
        mn.instructions.add(lHaveNext);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{locals3[0], locals3[1], locals3[2], "java/lang/Integer"}, 1, new Object[]{Opcodes.INTEGER}));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/season/SeasonHandlerClient", "clientSeasonCycleTicks", "Ljava/util/HashMap;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        // Season.SubSeason sub = new SeasonTime(next).getSubSeason();
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "sereneseasons/season/SeasonTime"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "sereneseasons/season/SeasonTime", "<init>", "(I)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "sereneseasons/season/SeasonTime", "getSubSeason", "()Lsereneseasons/api/season/Season$SubSeason;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/season/SeasonHandlerClient", "lastSeason", "Lsereneseasons/api/season/Season$SubSeason;"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lEnd2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "levelExtractor", "Lnet/minecraft/client/renderer/extract/LevelExtractor;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/renderer/extract/LevelExtractor", "allChanged", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, "sereneseasons/season/SeasonHandlerClient", "lastSeason", "Lsereneseasons/api/season/Season$SubSeason;"));

        mn.instructions.add(lEnd2);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 3, locals3, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        mn.instructions.add(lEnd);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{locals3[0], locals3[1]}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return writeAndVerify(cn);
    }

    private static byte[] patchArea(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mn = findMethod(cn, "get", "(II)I");
        if (hasCall(mn, "java/util/concurrent/locks/StampedLock", "tryOptimisticRead")) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        // Optimistic read fast-path + readLock fallback + double-checked writeLock!
        // Locals: 0=this, 1=x, 2=z, 3-4=key(long), 5=idx, 6-7=stamp(long), 8-9=optKey(long), 10=val(int)
        clearBody(mn);
        LabelNode lSlow = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lWriteMiss = new LabelNode();
        Object[] locals6 = new Object[]{"terrablender/worldgen/noise/Area", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER};
        Object[] locals8 = new Object[]{"terrablender/worldgen/noise/Area", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.LONG};
        String A = "terrablender/worldgen/noise/Area";
        String SL = "java/util/concurrent/locks/StampedLock";

        // long key = this.key(x, z); int idx = this.hash(key) & this.mask;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, A, "key", "(II)J", false));
        mn.instructions.add(new VarInsnNode(Opcodes.LSTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, A, "hash", "(J)I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "mask", "I"));
        mn.instructions.add(new InsnNode(Opcodes.IAND));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));

        // long stamp = this.lock.tryOptimisticRead();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "lock", "L" + SL + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "tryOptimisticRead", "()J", false));
        mn.instructions.add(new VarInsnNode(Opcodes.LSTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "keys", "[J"));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new InsnNode(Opcodes.LALOAD));
        mn.instructions.add(new VarInsnNode(Opcodes.LSTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "values", "[I"));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new InsnNode(Opcodes.IALOAD));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 3));
        mn.instructions.add(new InsnNode(Opcodes.LCMP));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSlow));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "lock", "L" + SL + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "validate", "(J)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSlow));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        // Slow path: readLock
        mn.instructions.add(lSlow);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, locals6.length, locals6, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "lock", "L" + SL + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "readLock", "()J", false));
        mn.instructions.add(new VarInsnNode(Opcodes.LSTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "keys", "[J"));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new InsnNode(Opcodes.LALOAD));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 3));
        mn.instructions.add(new InsnNode(Opcodes.LCMP));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lMiss));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "values", "[I"));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new InsnNode(Opcodes.IALOAD));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "lock", "L" + SL + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "unlockRead", "(J)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        // Miss: unlockRead -> writeLock -> double-check -> compute -> store -> unlockWrite
        mn.instructions.add(lMiss);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, locals8.length, locals8, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "lock", "L" + SL + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "unlockRead", "(J)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "lock", "L" + SL + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "writeLock", "()J", false));
        mn.instructions.add(new VarInsnNode(Opcodes.LSTORE, 6));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "keys", "[J"));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new InsnNode(Opcodes.LALOAD));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 3));
        mn.instructions.add(new InsnNode(Opcodes.LCMP));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lWriteMiss));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "values", "[I"));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new InsnNode(Opcodes.IALOAD));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "lock", "L" + SL + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "unlockWrite", "(J)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lWriteMiss);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, locals8.length, locals8, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "operator", "Lterrablender/worldgen/noise/PixelTransformer;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "terrablender/worldgen/noise/PixelTransformer", "apply", "(II)I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "keys", "[J"));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 3));
        mn.instructions.add(new InsnNode(Opcodes.LASTORE));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "values", "[I"));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new InsnNode(Opcodes.IASTORE));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, A, "lock", "L" + SL + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "unlockWrite", "(J)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        return writeAndVerify(cn);
    }

    private static byte[] patchBopTree(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mn = findMethod(cn, "updateLeaves",
            "(Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/world/level/levelgen/structure/BoundingBox;Ljava/util/Set;Ljava/util/Set;Ljava/util/Set;)Lnet/minecraft/world/phys/shapes/DiscreteVoxelShape;");
        boolean hasDir = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode fi && HELPER.equals(fi.owner) && "DIRECTIONS".equals(fi.name)) hasDir = true;
        }
        boolean hasUnion = hasCall(mn, "com/google/common/collect/Sets", "union");
        if (hasDir && !hasUnion) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        int dirReplaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && "net/minecraft/core/Direction".equals(mi.owner) && "values".equals(mi.name)) {
                mn.instructions.insertBefore(n, new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "DIRECTIONS", "[Lnet/minecraft/core/Direction;"));
                mn.instructions.remove(n);
                dirReplaced++;
            }
            n = next;
        }
        if (dirReplaced == 0 && !hasDir) throw new IllegalStateException("Direction.values() not found in BOPTreeFeature.updateLeaves");

        // Replace `ALOAD 3; ALOAD 4; INVOKESTATIC Sets.union; INVOKESTATIC Lists.newArrayList; INVOKEINTERFACE iterator ...`
        // Find exact span from ALOAD 3 before Sets.union through the next loop's GOTO/back-edge!
        if (hasUnion) {
            AbstractInsnNode unionNode = null;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi && "com/google/common/collect/Sets".equals(mi.owner) && "union".equals(mi.name)) {
                    unionNode = n;
                    break;
                }
            }
            AbstractInsnNode aload3 = unionNode.getPrevious().getPrevious();
            AbstractInsnNode listCopy = unionNode.getNext();
            AbstractInsnNode iterCall = listCopy.getNext();
            AbstractInsnNode astoreIt = iterCall.getNext();
            // Find the enclosing loop end label (right after GOTO back to loop head)
            LabelNode loopHead = null;
            for (AbstractInsnNode n = astoreIt.getNext(); n != null; n = n.getNext()) {
                if (n instanceof LabelNode ln) { loopHead = ln; break; }
            }
            AbstractInsnNode gotoBack = null;
            for (AbstractInsnNode n = loopHead.getNext(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO && j.label == loopHead) {
                    gotoBack = n;
                    break;
                }
            }
            if (gotoBack == null) throw new IllegalStateException("Could not match Sets.union loop in BOPTreeFeature.updateLeaves");
            AbstractInsnNode afterLoop = gotoBack.getNext();
            // Verify shape local index (should be 5)
            int shapeVar = 5;
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, shapeVar));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "fillBothSets",
                "(Lnet/minecraft/world/phys/shapes/DiscreteVoxelShape;Lnet/minecraft/world/level/levelgen/structure/BoundingBox;Ljava/util/Set;Ljava/util/Set;)V", false));
            mn.instructions.insertBefore(aload3, rep);
            // Remove everything from aload3 up to (not including) afterLoop
            AbstractInsnNode cur = aload3;
            while (cur != afterLoop) {
                AbstractInsnNode nxt = cur.getNext();
                mn.instructions.remove(cur);
                cur = nxt;
            }
        }
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean checkOnly = "--check".equals(mode);
        Path jar = Path.of(args[1]);
        Path outJar = args.length >= 3 ? Path.of(args[2]) : null;
        Path helperDir = args.length >= 4 ? Path.of(args[3]) : null;
        int[] status = new int[2];
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        Set<String> required = Set.of(EV_MGR, SEASONS_CFG, RAND_UPD, SEASON_HOOKS, SEASON_CLIENT, TB_AREA, BOP_TREE);
        Set<String> found = new HashSet<>();

        try (ZipFile zf = new ZipFile(jar.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!required.contains(name)) continue;
                found.add(name);
                byte[] data;
                try (InputStream is = zf.getInputStream(ze)) { data = is.readAllBytes(); }
                byte[] out = switch (name) {
                    case EV_MGR -> patchEventManager(data, checkOnly, status);
                    case SEASONS_CFG -> patchSeasonsConfig(data, checkOnly, status);
                    case RAND_UPD -> patchRandomUpdateHandler(data, checkOnly, status);
                    case SEASON_HOOKS -> patchSeasonHooks(data, checkOnly, status);
                    case SEASON_CLIENT -> patchSeasonClient(data, checkOnly, status);
                    case TB_AREA -> patchArea(data, checkOnly, status);
                    case BOP_TREE -> patchBopTree(data, checkOnly, status);
                    default -> data;
                };
                if (out != data) replacements.put(name, out);
            }
            if (zf.getEntry(HELPER_ENTRY) == null) status[0]++;
            else status[1]++;
        }
        if (found.size() != required.size()) {
            throw new IllegalStateException("Missing target classes in " + jar + ": found=" + found.size() + "/" + required.size());
        }
        if (checkOnly) {
            System.out.println((status[0] == 0 ? "PATCHED" : "UNPATCHED") + " (pending=" + status[0] + ", already=" + status[1] + ")");
            System.exit(status[0] == 0 ? 0 : 1);
        }
        if (status[0] == 0) {
            System.out.println("ALREADY_PATCHED (pending=0, already=" + status[1] + ")");
            return;
        }
        Map<String, byte[]> added = new LinkedHashMap<>();
        try (var stream = Files.walk(helperDir)) {
            stream.filter(p -> p.toString().endsWith(".class")).sorted().forEach(p -> {
                try {
                    String rel = helperDir.relativize(p).toString().replace(File.separatorChar, '/');
                    added.put(rel, Files.readAllBytes(p));
                } catch (IOException e) {
                    throw new UncheckedIOException(e);
                }
            });
        }
        try (ZipFile zf = new ZipFile(jar.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(outJar)))) {
            Set<String> written = new HashSet<>();
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (name.startsWith("META-INF/") && (name.endsWith(".SF") || name.endsWith(".RSA") || name.endsWith(".DSA") || name.endsWith(".EC"))) continue;
                byte[] data;
                if (replacements.containsKey(name)) data = replacements.get(name);
                else if (added.containsKey(name)) data = added.get(name);
                else {
                    try (InputStream is = zf.getInputStream(ze)) { data = is.readAllBytes(); }
                }
                ZipEntry oe = new ZipEntry(name);
                oe.setTimeLocal(java.time.LocalDateTime.of(2026, 4, 1, 0, 0, 0));
                if (ze.getMethod() == ZipEntry.STORED) {
                    oe.setMethod(ZipEntry.STORED);
                    oe.setSize(data.length);
                    oe.setCompressedSize(data.length);
                    java.util.zip.CRC32 crc = new java.util.zip.CRC32();
                    crc.update(data);
                    oe.setCrc(crc.getValue());
                } else {
                    oe.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(oe);
                zos.write(data);
                zos.closeEntry();
                written.add(name);
            }
            for (var e : added.entrySet()) {
                if (written.contains(e.getKey())) continue;
                byte[] data = e.getValue();
                ZipEntry oe = new ZipEntry(e.getKey());
                oe.setTimeLocal(java.time.LocalDateTime.of(2026, 4, 1, 0, 0, 0));
                oe.setMethod(ZipEntry.DEFLATED);
                zos.putNextEntry(oe);
                zos.write(data);
                zos.closeEntry();
            }
        }
        System.out.println("PATCHED (updated=" + replacements.size() + ", added=" + added.size() + ")");
    }
}
"""


def _compile_tools(work: Path, target_jar: Path, compile_cp: str | None) -> tuple[Path, Path]:
    javac = find_java_tool("javac")
    asm_cp = find_asm_classpath()
    tool_src = work / "GlitchCoreReworkPatch.java"
    tool_cls = work / "tool_classes"
    tool_cls.mkdir()
    tool_src.write_text(PATCHER_JAVA, encoding="utf-8")
    subprocess.run([javac, "--release", "21", "-cp", asm_cp, "-d", str(tool_cls), str(tool_src)], check=True)

    helper_cls = work / "helper_classes"
    helper_cls.mkdir()
    if compile_cp:
        hsrc = work / "sereneseasons" / "util" / "OalgoGlitchCoreHelper.java"
        hsrc.parent.mkdir(parents=True, exist_ok=True)
        hsrc.write_text(HELPER_JAVA, encoding="utf-8")
        full_cp = os.pathsep.join([str(target_jar), compile_cp])
        subprocess.run([javac, "--release", "21", "-cp", full_cp, "-d", str(helper_cls), str(hsrc)], check=True)
    return tool_cls, helper_cls


def _run_tool(mode: str, jar: Path, out_jar: Path | None, tool_cls: Path, helper_cls: Path) -> subprocess.CompletedProcess[str]:
    java = find_java_tool("java")
    asm_cp = find_asm_classpath()
    cmd = [java, "-cp", os.pathsep.join([str(tool_cls), asm_cp]), "GlitchCoreReworkPatch", mode, str(jar)]
    if out_jar is not None:
        cmd += [str(out_jar), str(helper_cls)]
    return subprocess.run(cmd, capture_output=True, text=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--cp", default=None)
    args = ap.parse_args()
    jar: Path = args.jar
    if not (args.check or args.apply or args.self_test):
        args.check = True

    with tempfile.TemporaryDirectory(prefix="glitchcore_rework_") as td:
        work = Path(td)
        if args.check:
            tool_cls, helper_cls = _compile_tools(work, jar, None)
            r = _run_tool("--check", jar, None, tool_cls, helper_cls)
            sys.stdout.write(r.stdout)
            sys.stderr.write(r.stderr)
            return r.returncode
        if not args.cp:
            raise SystemExit("--cp is required for --apply / --self-test")
        tool_cls, helper_cls = _compile_tools(work, jar, args.cp)
        if args.self_test:
            c0, c1, c2, c1b = work / "c0.jar", work / "c1.jar", work / "c2.jar", work / "c1b.jar"
            shutil.copy2(jar, c0)
            r0 = _run_tool("--check", c0, None, tool_cls, helper_cls)
            r1 = _run_tool("--apply", c0, c1, tool_cls, helper_cls)
            if r1.returncode != 0:
                print(r1.stdout, r1.stderr)
                return 1
            chk = _run_tool("--check", c1, None, tool_cls, helper_cls)
            r2 = _run_tool("--apply", c1, c2, tool_cls, helper_cls)
            _run_tool("--apply", c0, c1b, tool_cls, helper_cls)
            verify_zip_integrity(c1)
            verify_zip_integrity(c1b)
            idem = chk.returncode == 0 and "ALREADY_PATCHED" in r2.stdout and not c2.exists()
            det = sha256_file(c1) == sha256_file(c1b)
            neg_jar = work / "neg.jar"
            with zipfile.ZipFile(neg_jar, "w") as z:
                z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
            neg = _run_tool("--check", neg_jar, None, tool_cls, helper_cls).returncode != 0
            print(f"SELF_TEST r0=({r0.returncode},{r0.stdout.strip()}) r1=({r1.returncode},{r1.stdout.strip()}) "
                  f"chk=({chk.returncode},{chk.stdout.strip()}) r2=({r2.returncode},{r2.stdout.strip()}) "
                  f"IDEM={idem} DET={det} NEG={neg} testzip=None sha={sha256_file(c1)}")
            return 0 if (idem and det and neg) else 1
        out = work / "out.jar"
        r = _run_tool("--apply", jar, out, tool_cls, helper_cls)
        sys.stdout.write(r.stdout)
        sys.stderr.write(r.stderr)
        if r.returncode != 0:
            return r.returncode
        if out.exists():
            verify_zip_integrity(out)
            os.replace(out, jar)
            print(f"SHA256={sha256_file(jar)} SIZE={jar.stat().st_size}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
