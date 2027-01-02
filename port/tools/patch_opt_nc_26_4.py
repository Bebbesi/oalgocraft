#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x optimization patcher for nuclearcraftneohaul-26.4.jar.

Targets (MC 26.4 / NeoForge 26.4 / Java 25, COMPUTE_MAXS + CheckClassAdapter + BasicVerifier):
  1. RadiationHandler.updateLevelRadiation:
     - Replaces full O(C) scan of ChunkMap.visibleChunkMap.values() every tick per dimension
       with a per-ServerLevel long[] ring cursor sampled in O(count) time (refreshed only on wrap
       or size change), keeping totalChunks/invRatio math identical.
     - Skips ServerLevel.getBiome(...) when dim is blacklisted or RadBiomes maps are empty.
     - Guards mutateTerrain(...) when NCConfig.radiation_block_effect_max_rate <= 0.
  2. RadiationHandler.updatePlayerRadiation:
     - Dirty-checks all 20 serialized fields of PlayerRadsUpdatePacket per ServerPlayer
       (WeakHashMap<ServerPlayer, long[]>) so idle players skip redundant 121 B packets.
     - Uses ServerChunkCache.getChunkNow(cx, cz) with null check instead of blocking getChunk.
     - Caches NCConfig.radiation_immune_players as a Set<UUID> instead of per-cycle toString scan.
  3. RadiationEnvironmentHandler & $DimensionEnvironment:
     - Adds a reverse index (FourPos -> LongOpenHashSet) inside synchronized(dimEnv) so
       removeTile performs O(1) lookups per registered offset instead of scanning active+backup.
     - Swaps active/backup map references in O(1) instead of putAll() + clear().
  4. AbstractRecipeHandler & BasicRecipeHandler:
     - Replaces non-atomic dual-volatile (recipeIndex, indexedRecipeMap) and unsynchronized
       mutable ArrayList (validFluids) with lock-free volatile snapshot pairs rebuilt under
       synchronized slow paths, preventing races with off-thread ItemTooltipEvent lookups.

Usage:
  py -3.14 port/tools/patch_opt_nc_26_4.py --check [--mods <dir> | <jar_or_dir>]
  py -3.14 port/tools/patch_opt_nc_26_4.py --apply [--mods <dir> | <jar_or_dir>]
Exit codes: 0 ok/applied, 1 unpatched (--check), 2 error.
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

TARGET_JAR = "nuclearcraftneohaul-26.4.jar"
MARKER_CLASS = "com/nred/nuclearcraft/radiation/RadiationHandler.class"

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchOptNc {
    static final String RH = "com/nred/nuclearcraft/radiation/RadiationHandler";
    static final String REH = "com/nred/nuclearcraft/radiation/environment/RadiationEnvironmentHandler";
    static final String DIM_ENV = REH + "$DimensionEnvironment";
    static final String REI = "com/nred/nuclearcraft/radiation/environment/RadiationEnvironmentInfo";
    static final String ITILE_ENV = "com/nred/nuclearcraft/block_entity/radiation/ITileRadiationEnvironment";
    static final String FOUR_POS = "com/nred/nuclearcraft/util/FourPos";
    static final String ARH = "com/nred/nuclearcraft/handler/AbstractRecipeHandler";
    static final String BRH = "com/nred/nuclearcraft/handler/BasicRecipeHandler";
    static final String IRADS = "com/nred/nuclearcraft/capability/radiation/entity/IEntityRads";
    static final String PRUP = "com/nred/nuclearcraft/payload/radiation/PlayerRadsUpdatePacket";
    static final String NCC = "com/nred/nuclearcraft/config/NCConfig";
    static final String RB = "com/nred/nuclearcraft/radiation/RadBiomes";
    static final String RH_CACHE = "com/nred/nuclearcraft/recipe/RecipeHelper$IndexedRecipeCache";
    static final String RH_HELP = "com/nred/nuclearcraft/recipe/RecipeHelper";

    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String LEVEL_CHUNK = "net/minecraft/world/level/chunk/LevelChunk";
    static final String SCC = "net/minecraft/server/level/ServerChunkCache";
    static final String CHUNK_MAP = "net/minecraft/server/level/ChunkMap";
    static final String CHUNK_HOLDER = "net/minecraft/server/level/ChunkHolder";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String MUT_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String BIOME = "net/minecraft/world/level/biome/Biome";
    static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    static final String L2O_LINKED = "it/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap";
    static final String L2O_OPEN = "it/unimi/dsi/fastutil/longs/Long2ObjectOpenHashMap";
    static final String LONG_SET = "it/unimi/dsi/fastutil/longs/LongOpenHashSet";
    static final String LONG_ITER = "it/unimi/dsi/fastutil/longs/LongIterator";
    static final String O2D_MAP = "it/unimi/dsi/fastutil/objects/Object2DoubleMap";
    static final String WEAK_MAP = "java/util/WeakHashMap";

    static final int ACC_PS = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC;
    static final int ACC_PSF = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL;

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (name.equals(f.name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (name.equals(m.name) && desc.equals(m.desc)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (name.equals(m.name) && desc.equals(m.desc)) return m;
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && p.getOpcode() < 0) p = p.getPrevious();
        return p;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vn, false), 0);
        for (MethodNode m : vn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static ClassNode readClass(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    // -------------------------------------------------------------------------
    // 1. RadiationHandler
    // -------------------------------------------------------------------------
    static boolean patchRadiationHandler(ClassNode cn) {
        if (hasField(cn, "oalgo$chunkRings")) return false;

        cn.fields.add(new FieldNode(ACC_PSF, "oalgo$chunkRings", "Ljava/util/Map;", null, null));
        cn.fields.add(new FieldNode(ACC_PSF, "oalgo$radsSnaps", "Ljava/util/Map;", null, null));
        cn.fields.add(new FieldNode(ACC_PS, "oalgo$immuneSrc", "[Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(ACC_PS, "oalgo$immuneSet", "Ljava/util/Set;", null, null));

        // Init static maps in <clinit>
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("Missing RadiationHandler.<clinit>");
        InsnList initMaps = new InsnList();
        initMaps.add(new TypeInsnNode(Opcodes.NEW, WEAK_MAP));
        initMaps.add(new InsnNode(Opcodes.DUP));
        initMaps.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAK_MAP, "<init>", "()V", false));
        initMaps.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
        initMaps.add(new FieldInsnNode(Opcodes.PUTSTATIC, RH, "oalgo$chunkRings", "Ljava/util/Map;"));
        initMaps.add(new TypeInsnNode(Opcodes.NEW, WEAK_MAP));
        initMaps.add(new InsnNode(Opcodes.DUP));
        initMaps.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAK_MAP, "<init>", "()V", false));
        initMaps.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
        initMaps.add(new FieldInsnNode(Opcodes.PUTSTATIC, RH, "oalgo$radsSnaps", "Ljava/util/Map;"));
        clinit.instructions.insert(initMaps);

        // Helper: oalgo$isPlayerImmune(UUID) -> boolean
        // Caches Set<UUID> keyed by NCConfig.radiation_immune_players array reference.
        MethodNode mImmune = new MethodNode(ACC_PS, "oalgo$isPlayerImmune", "(Ljava/util/UUID;)Z", null, null);
        {
            Label haveSet = new Label();
            Label loop = new Label();
            Label loopNext = new Label();
            Label loopEnd = new Label();
            Label catchBad = new Label();
            mImmune.visitTryCatchBlock(loop, loopNext, catchBad, "java/lang/IllegalArgumentException");

            // arr = NCConfig.radiation_immune_players
            mImmune.visitFieldInsn(Opcodes.GETSTATIC, NCC, "radiation_immune_players", "[Ljava/lang/String;");
            mImmune.visitVarInsn(Opcodes.ASTORE, 1);
            mImmune.visitVarInsn(Opcodes.ALOAD, 1);
            Label notNull = new Label();
            mImmune.visitJumpInsn(Opcodes.IFNONNULL, notNull);
            mImmune.visitInsn(Opcodes.ICONST_0);
            mImmune.visitInsn(Opcodes.IRETURN);
            mImmune.visitLabel(notNull);
            mImmune.visitFrame(Opcodes.F_NEW, 2, new Object[] { "java/util/UUID", "[Ljava/lang/String;" }, 0, new Object[0]);
            mImmune.visitVarInsn(Opcodes.ALOAD, 1);
            mImmune.visitInsn(Opcodes.ARRAYLENGTH);
            Label notEmpty = new Label();
            mImmune.visitJumpInsn(Opcodes.IFNE, notEmpty);
            mImmune.visitInsn(Opcodes.ICONST_0);
            mImmune.visitInsn(Opcodes.IRETURN);
            mImmune.visitLabel(notEmpty);
            mImmune.visitFrame(Opcodes.F_NEW, 2, new Object[] { "java/util/UUID", "[Ljava/lang/String;" }, 0, new Object[0]);

            // set = oalgo$immuneSet; if (oalgo$immuneSrc != arr || set == null) rebuild
            mImmune.visitFieldInsn(Opcodes.GETSTATIC, RH, "oalgo$immuneSet", "Ljava/util/Set;");
            mImmune.visitVarInsn(Opcodes.ASTORE, 2);
            mImmune.visitFieldInsn(Opcodes.GETSTATIC, RH, "oalgo$immuneSrc", "[Ljava/lang/String;");
            mImmune.visitVarInsn(Opcodes.ALOAD, 1);
            Label rebuild = new Label();
            mImmune.visitJumpInsn(Opcodes.IF_ACMPNE, rebuild);
            mImmune.visitVarInsn(Opcodes.ALOAD, 2);
            mImmune.visitJumpInsn(Opcodes.IFNONNULL, haveSet);

            mImmune.visitLabel(rebuild);
            mImmune.visitFrame(Opcodes.F_NEW, 3, new Object[] { "java/util/UUID", "[Ljava/lang/String;", "java/util/Set" }, 0, new Object[0]);
            mImmune.visitTypeInsn(Opcodes.NEW, "java/util/HashSet");
            mImmune.visitInsn(Opcodes.DUP);
            mImmune.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false);
            mImmune.visitVarInsn(Opcodes.ASTORE, 2);
            mImmune.visitInsn(Opcodes.ICONST_0);
            mImmune.visitVarInsn(Opcodes.ISTORE, 3);
            Label loopHead = new Label();
            mImmune.visitLabel(loopHead);
            mImmune.visitFrame(Opcodes.F_NEW, 4, new Object[] { "java/util/UUID", "[Ljava/lang/String;", "java/util/Set", Opcodes.INTEGER }, 0, new Object[0]);
            mImmune.visitVarInsn(Opcodes.ILOAD, 3);
            mImmune.visitVarInsn(Opcodes.ALOAD, 1);
            mImmune.visitInsn(Opcodes.ARRAYLENGTH);
            mImmune.visitJumpInsn(Opcodes.IF_ICMPGE, loopEnd);
            mImmune.visitLabel(loop);
            mImmune.visitVarInsn(Opcodes.ALOAD, 1);
            mImmune.visitVarInsn(Opcodes.ILOAD, 3);
            mImmune.visitInsn(Opcodes.AALOAD);
            mImmune.visitVarInsn(Opcodes.ASTORE, 4);
            mImmune.visitVarInsn(Opcodes.ALOAD, 4);
            mImmune.visitJumpInsn(Opcodes.IFNULL, loopNext);
            mImmune.visitVarInsn(Opcodes.ALOAD, 2);
            mImmune.visitVarInsn(Opcodes.ALOAD, 4);
            mImmune.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/UUID", "fromString", "(Ljava/lang/String;)Ljava/util/UUID;", false);
            mImmune.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true);
            mImmune.visitInsn(Opcodes.POP);
            mImmune.visitJumpInsn(Opcodes.GOTO, loopNext);
            mImmune.visitLabel(catchBad);
            mImmune.visitFrame(Opcodes.F_NEW, 4, new Object[] { "java/util/UUID", "[Ljava/lang/String;", "java/util/Set", Opcodes.INTEGER }, 1, new Object[] { "java/lang/IllegalArgumentException" });
            mImmune.visitInsn(Opcodes.POP);
            mImmune.visitLabel(loopNext);
            mImmune.visitFrame(Opcodes.F_NEW, 4, new Object[] { "java/util/UUID", "[Ljava/lang/String;", "java/util/Set", Opcodes.INTEGER }, 0, new Object[0]);
            mImmune.visitIincInsn(3, 1);
            mImmune.visitJumpInsn(Opcodes.GOTO, loopHead);
            mImmune.visitLabel(loopEnd);
            mImmune.visitFrame(Opcodes.F_NEW, 3, new Object[] { "java/util/UUID", "[Ljava/lang/String;", "java/util/Set" }, 0, new Object[0]);
            mImmune.visitVarInsn(Opcodes.ALOAD, 2);
            mImmune.visitFieldInsn(Opcodes.PUTSTATIC, RH, "oalgo$immuneSet", "Ljava/util/Set;");
            mImmune.visitVarInsn(Opcodes.ALOAD, 1);
            mImmune.visitFieldInsn(Opcodes.PUTSTATIC, RH, "oalgo$immuneSrc", "[Ljava/lang/String;");

            mImmune.visitLabel(haveSet);
            mImmune.visitFrame(Opcodes.F_NEW, 3, new Object[] { "java/util/UUID", "[Ljava/lang/String;", "java/util/Set" }, 0, new Object[0]);
            mImmune.visitVarInsn(Opcodes.ALOAD, 2);
            mImmune.visitVarInsn(Opcodes.ALOAD, 0);
            mImmune.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true);
            mImmune.visitInsn(Opcodes.IRETURN);
        }
        cn.methods.add(mImmune);

        // Helper: oalgo$sendPlayerRadsIfDirty(IEntityRads, ServerPlayer)
        // Packs all 20 serialized fields of PlayerRadsUpdatePacket into a long[20] per ServerPlayer.
        // Fresh ServerPlayer (login/respawn) always sends; subsequent ticks skip when unchanged.
        MethodNode mDirty = new MethodNode(ACC_PS, "oalgo$sendPlayerRadsIfDirty", "(L" + IRADS + ";L" + SERVER_PLAYER + ";)V", null, null);
        {
            // local 0: rads, local 1: player, local 2: long[] prev, local 3: long[] cur, local 4: changed
            mDirty.visitFieldInsn(Opcodes.GETSTATIC, RH, "oalgo$radsSnaps", "Ljava/util/Map;");
            mDirty.visitVarInsn(Opcodes.ALOAD, 1);
            mDirty.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
            mDirty.visitTypeInsn(Opcodes.CHECKCAST, "[J");
            mDirty.visitVarInsn(Opcodes.ASTORE, 2);

            mDirty.visitIntInsn(Opcodes.BIPUSH, 20);
            mDirty.visitIntInsn(Opcodes.NEWARRAY, Opcodes.T_LONG);
            mDirty.visitVarInsn(Opcodes.ASTORE, 3);

            int idx = 0;
            // 0..3: 4 doubles
            idx = storeDoubleSnap(mDirty, idx, "getTotalRads", "()D");
            idx = storeDoubleSnap(mDirty, idx, "getRadiationLevel", "()D");
            idx = storeDoubleSnap(mDirty, idx, "getInternalRadiationResistance", "()D");
            idx = storeDoubleSnap(mDirty, idx, "getExternalRadiationResistance", "()D");
            // 4..5: 2 bools
            idx = storeIntSnap(mDirty, idx, "getRadXUsed", "()Z");
            idx = storeIntSnap(mDirty, idx, "getRadXWoreOff", "()Z");
            // 6..7: radawayBuffer(false), radawayBuffer(true)
            mDirty.visitVarInsn(Opcodes.ALOAD, 3);
            mDirty.visitIntInsn(Opcodes.BIPUSH, idx++);
            mDirty.visitVarInsn(Opcodes.ALOAD, 0);
            mDirty.visitInsn(Opcodes.ICONST_0);
            mDirty.visitMethodInsn(Opcodes.INVOKEINTERFACE, IRADS, "getRadawayBuffer", "(Z)D", true);
            mDirty.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Double", "doubleToRawLongBits", "(D)J", false);
            mDirty.visitInsn(Opcodes.LASTORE);
            mDirty.visitVarInsn(Opcodes.ALOAD, 3);
            mDirty.visitIntInsn(Opcodes.BIPUSH, idx++);
            mDirty.visitVarInsn(Opcodes.ALOAD, 0);
            mDirty.visitInsn(Opcodes.ICONST_1);
            mDirty.visitMethodInsn(Opcodes.INVOKEINTERFACE, IRADS, "getRadawayBuffer", "(Z)D", true);
            mDirty.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Double", "doubleToRawLongBits", "(D)J", false);
            mDirty.visitInsn(Opcodes.LASTORE);
            // 8..13
            idx = storeDoubleSnap(mDirty, idx, "getPoisonBuffer", "()D");
            idx = storeIntSnap(mDirty, idx, "getConsumedMedicine", "()Z");
            idx = storeDoubleSnap(mDirty, idx, "getRadawayCooldown", "()D");
            idx = storeDoubleSnap(mDirty, idx, "getRecentRadawayAddition", "()D");
            idx = storeDoubleSnap(mDirty, idx, "getRadXCooldown", "()D");
            idx = storeDoubleSnap(mDirty, idx, "getRecentRadXAddition", "()D");
            // 14: Math.max(0, getMessageCooldownTime()) to avoid endless spam if unclamped negative
            mDirty.visitVarInsn(Opcodes.ALOAD, 3);
            mDirty.visitIntInsn(Opcodes.BIPUSH, idx++);
            mDirty.visitInsn(Opcodes.ICONST_0);
            mDirty.visitVarInsn(Opcodes.ALOAD, 0);
            mDirty.visitMethodInsn(Opcodes.INVOKEINTERFACE, IRADS, "getMessageCooldownTime", "()I", true);
            mDirty.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
            mDirty.visitInsn(Opcodes.I2L);
            mDirty.visitInsn(Opcodes.LASTORE);
            // 15..19
            idx = storeDoubleSnap(mDirty, idx, "getRecentPoisonAddition", "()D");
            idx = storeDoubleSnap(mDirty, idx, "getRadiationImmunityTime", "()D");
            idx = storeIntSnap(mDirty, idx, "getRadiationImmunityStage", "()Z");
            idx = storeIntSnap(mDirty, idx, "getShouldWarn", "()Z");
            idx = storeIntSnap(mDirty, idx, "getGiveGuidebook", "()Z");
            if (idx != 20) throw new IllegalStateException("Expected 20 rads snap slots, got " + idx);

            Label send = new Label();
            mDirty.visitVarInsn(Opcodes.ALOAD, 2);
            mDirty.visitJumpInsn(Opcodes.IFNULL, send);
            mDirty.visitVarInsn(Opcodes.ALOAD, 2);
            mDirty.visitVarInsn(Opcodes.ALOAD, 3);
            mDirty.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/Arrays", "equals", "([J[J)Z", false);
            mDirty.visitJumpInsn(Opcodes.IFEQ, send);
            mDirty.visitInsn(Opcodes.RETURN);

            mDirty.visitLabel(send);
            mDirty.visitFrame(Opcodes.F_NEW, 4, new Object[] { IRADS, SERVER_PLAYER, "[J", "[J" }, 0, new Object[0]);
            mDirty.visitFieldInsn(Opcodes.GETSTATIC, RH, "oalgo$radsSnaps", "Ljava/util/Map;");
            mDirty.visitVarInsn(Opcodes.ALOAD, 1);
            mDirty.visitVarInsn(Opcodes.ALOAD, 3);
            mDirty.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true);
            mDirty.visitInsn(Opcodes.POP);
            mDirty.visitTypeInsn(Opcodes.NEW, PRUP);
            mDirty.visitInsn(Opcodes.DUP);
            mDirty.visitVarInsn(Opcodes.ALOAD, 0);
            mDirty.visitMethodInsn(Opcodes.INVOKESPECIAL, PRUP, "<init>", "(L" + IRADS + ";)V", false);
            mDirty.visitVarInsn(Opcodes.ALOAD, 1);
            mDirty.visitMethodInsn(Opcodes.INVOKEVIRTUAL, PRUP, "sendTo", "(L" + PLAYER + ";)V", false);
            mDirty.visitInsn(Opcodes.RETURN);
        }
        cn.methods.add(mDirty);

        // Helper: oalgo$sampleHolders(ServerLevel, Long2ObjectLinkedOpenHashMap, int count) -> Collection
        // O(count) steady-state sampling using a per-ServerLevel long[] key snapshot ring.
        // Snapshot stored as Object[2] = { long[] keys, int[] cursorAndSize }.
        MethodNode mSample = new MethodNode(
            ACC_PS, "oalgo$sampleHolders",
            "(L" + SERVER_LEVEL + ";L" + L2O_LINKED + ";I)Ljava/util/ArrayList;",
            null, null
        );
        {
            // local 0: level, 1: map, 2: count, 3: out, 4: state(Object[2]), 5: keys(long[]), 6: meta(int[2]={cursor, size}), 7: total, 8: i, 9: key(long,9-10), 11: holder
            mSample.visitTypeInsn(Opcodes.NEW, "java/util/ArrayList");
            mSample.visitInsn(Opcodes.DUP);
            mSample.visitVarInsn(Opcodes.ILOAD, 2);
            mSample.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false);
            mSample.visitVarInsn(Opcodes.ASTORE, 3);

            mSample.visitVarInsn(Opcodes.ALOAD, 1);
            mSample.visitMethodInsn(Opcodes.INVOKEVIRTUAL, L2O_LINKED, "size", "()I", false);
            mSample.visitVarInsn(Opcodes.ISTORE, 7);
            Label hasChunks = new Label();
            mSample.visitVarInsn(Opcodes.ILOAD, 7);
            mSample.visitJumpInsn(Opcodes.IFGT, hasChunks);
            mSample.visitVarInsn(Opcodes.ALOAD, 3);
            mSample.visitInsn(Opcodes.ARETURN);
            mSample.visitLabel(hasChunks);
            mSample.visitFrame(Opcodes.F_NEW, 8, new Object[] { SERVER_LEVEL, L2O_LINKED, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.INTEGER }, 0, new Object[0]);

            mSample.visitFieldInsn(Opcodes.GETSTATIC, RH, "oalgo$chunkRings", "Ljava/util/Map;");
            mSample.visitVarInsn(Opcodes.ALOAD, 0);
            mSample.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
            mSample.visitTypeInsn(Opcodes.CHECKCAST, "[Ljava/lang/Object;");
            mSample.visitVarInsn(Opcodes.ASTORE, 4);
            Label haveState = new Label();
            mSample.visitVarInsn(Opcodes.ALOAD, 4);
            mSample.visitJumpInsn(Opcodes.IFNONNULL, haveState);
            mSample.visitInsn(Opcodes.ICONST_2);
            mSample.visitTypeInsn(Opcodes.ANEWARRAY, "java/lang/Object");
            mSample.visitVarInsn(Opcodes.ASTORE, 4);
            mSample.visitVarInsn(Opcodes.ALOAD, 4);
            mSample.visitInsn(Opcodes.ICONST_1);
            mSample.visitInsn(Opcodes.ICONST_2);
            mSample.visitIntInsn(Opcodes.NEWARRAY, Opcodes.T_INT);
            mSample.visitInsn(Opcodes.AASTORE);
            mSample.visitFieldInsn(Opcodes.GETSTATIC, RH, "oalgo$chunkRings", "Ljava/util/Map;");
            mSample.visitVarInsn(Opcodes.ALOAD, 0);
            mSample.visitVarInsn(Opcodes.ALOAD, 4);
            mSample.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true);
            mSample.visitInsn(Opcodes.POP);
            mSample.visitLabel(haveState);
            mSample.visitFrame(Opcodes.F_NEW, 8, new Object[] { SERVER_LEVEL, L2O_LINKED, Opcodes.INTEGER, "java/util/ArrayList", "[Ljava/lang/Object;", Opcodes.TOP, Opcodes.TOP, Opcodes.INTEGER }, 0, new Object[0]);

            mSample.visitVarInsn(Opcodes.ALOAD, 4);
            mSample.visitInsn(Opcodes.ICONST_0);
            mSample.visitInsn(Opcodes.AALOAD);
            mSample.visitTypeInsn(Opcodes.CHECKCAST, "[J");
            mSample.visitVarInsn(Opcodes.ASTORE, 5);
            mSample.visitVarInsn(Opcodes.ALOAD, 4);
            mSample.visitInsn(Opcodes.ICONST_1);
            mSample.visitInsn(Opcodes.AALOAD);
            mSample.visitTypeInsn(Opcodes.CHECKCAST, "[I");
            mSample.visitVarInsn(Opcodes.ASTORE, 6);

            // Rebuild key array if null, size changed, or cursor >= keys.length
            Label rebuild = new Label();
            Label ready = new Label();
            mSample.visitVarInsn(Opcodes.ALOAD, 5);
            mSample.visitJumpInsn(Opcodes.IFNULL, rebuild);
            mSample.visitVarInsn(Opcodes.ALOAD, 6);
            mSample.visitInsn(Opcodes.ICONST_1);
            mSample.visitInsn(Opcodes.IALOAD);
            mSample.visitVarInsn(Opcodes.ILOAD, 7);
            mSample.visitJumpInsn(Opcodes.IF_ICMPNE, rebuild);
            mSample.visitVarInsn(Opcodes.ALOAD, 6);
            mSample.visitInsn(Opcodes.ICONST_0);
            mSample.visitInsn(Opcodes.IALOAD);
            mSample.visitVarInsn(Opcodes.ALOAD, 5);
            mSample.visitInsn(Opcodes.ARRAYLENGTH);
            mSample.visitJumpInsn(Opcodes.IF_ICMPLT, ready);

            mSample.visitLabel(rebuild);
            mSample.visitFrame(Opcodes.F_NEW, 8, new Object[] { SERVER_LEVEL, L2O_LINKED, Opcodes.INTEGER, "java/util/ArrayList", "[Ljava/lang/Object;", "[J", "[I", Opcodes.INTEGER }, 0, new Object[0]);
            mSample.visitVarInsn(Opcodes.ALOAD, 1);
            mSample.visitMethodInsn(Opcodes.INVOKEVIRTUAL, L2O_LINKED, "keySet", "()Lit/unimi/dsi/fastutil/longs/LongSortedSet;", false);
            mSample.visitMethodInsn(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/LongSortedSet", "toLongArray", "()[J", true);
            mSample.visitVarInsn(Opcodes.ASTORE, 5);
            mSample.visitVarInsn(Opcodes.ALOAD, 4);
            mSample.visitInsn(Opcodes.ICONST_0);
            mSample.visitVarInsn(Opcodes.ALOAD, 5);
            mSample.visitInsn(Opcodes.AASTORE);
            mSample.visitVarInsn(Opcodes.ALOAD, 6);
            mSample.visitInsn(Opcodes.ICONST_1);
            mSample.visitVarInsn(Opcodes.ILOAD, 7);
            mSample.visitInsn(Opcodes.IASTORE);
            // Random start index on rebuild for unbiased coverage
            mSample.visitVarInsn(Opcodes.ALOAD, 6);
            mSample.visitInsn(Opcodes.ICONST_0);
            mSample.visitVarInsn(Opcodes.ALOAD, 5);
            mSample.visitInsn(Opcodes.ARRAYLENGTH);
            Label setZero = new Label();
            mSample.visitJumpInsn(Opcodes.IFLE, setZero);
            mSample.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom", "current", "()Ljava/util/concurrent/ThreadLocalRandom;", false);
            mSample.visitVarInsn(Opcodes.ALOAD, 5);
            mSample.visitInsn(Opcodes.ARRAYLENGTH);
            mSample.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ThreadLocalRandom", "nextInt", "(I)I", false);
            Label setDone = new Label();
            mSample.visitJumpInsn(Opcodes.GOTO, setDone);
            mSample.visitLabel(setZero);
            mSample.visitFrame(Opcodes.F_NEW, 8, new Object[] { SERVER_LEVEL, L2O_LINKED, Opcodes.INTEGER, "java/util/ArrayList", "[Ljava/lang/Object;", "[J", "[I", Opcodes.INTEGER }, 2, new Object[] { "[I", Opcodes.INTEGER });
            mSample.visitInsn(Opcodes.ICONST_0);
            mSample.visitLabel(setDone);
            mSample.visitFrame(Opcodes.F_NEW, 8, new Object[] { SERVER_LEVEL, L2O_LINKED, Opcodes.INTEGER, "java/util/ArrayList", "[Ljava/lang/Object;", "[J", "[I", Opcodes.INTEGER }, 3, new Object[] { "[I", Opcodes.INTEGER, Opcodes.INTEGER });
            mSample.visitInsn(Opcodes.IASTORE);

            mSample.visitLabel(ready);
            mSample.visitFrame(Opcodes.F_NEW, 8, new Object[] { SERVER_LEVEL, L2O_LINKED, Opcodes.INTEGER, "java/util/ArrayList", "[Ljava/lang/Object;", "[J", "[I", Opcodes.INTEGER }, 0, new Object[0]);
            // Sample up to min(count, keys.length) entries starting at cursor
            mSample.visitInsn(Opcodes.ICONST_0);
            mSample.visitVarInsn(Opcodes.ISTORE, 8);
            Label loopHead = new Label();
            Label loopEnd = new Label();
            mSample.visitLabel(loopHead);
            mSample.visitFrame(Opcodes.F_NEW, 9, new Object[] { SERVER_LEVEL, L2O_LINKED, Opcodes.INTEGER, "java/util/ArrayList", "[Ljava/lang/Object;", "[J", "[I", Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            mSample.visitVarInsn(Opcodes.ILOAD, 8);
            mSample.visitVarInsn(Opcodes.ILOAD, 2);
            mSample.visitJumpInsn(Opcodes.IF_ICMPGE, loopEnd);
            mSample.visitVarInsn(Opcodes.ALOAD, 5);
            mSample.visitInsn(Opcodes.ARRAYLENGTH);
            mSample.visitJumpInsn(Opcodes.IFLE, loopEnd);
            mSample.visitVarInsn(Opcodes.ALOAD, 6);
            mSample.visitInsn(Opcodes.ICONST_0);
            mSample.visitInsn(Opcodes.IALOAD);
            mSample.visitVarInsn(Opcodes.ALOAD, 5);
            mSample.visitInsn(Opcodes.ARRAYLENGTH);
            Label noWrap = new Label();
            mSample.visitJumpInsn(Opcodes.IF_ICMPLT, noWrap);
            mSample.visitVarInsn(Opcodes.ALOAD, 6);
            mSample.visitInsn(Opcodes.ICONST_0);
            mSample.visitInsn(Opcodes.ICONST_0);
            mSample.visitInsn(Opcodes.IASTORE);
            mSample.visitLabel(noWrap);
            mSample.visitFrame(Opcodes.F_NEW, 9, new Object[] { SERVER_LEVEL, L2O_LINKED, Opcodes.INTEGER, "java/util/ArrayList", "[Ljava/lang/Object;", "[J", "[I", Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            mSample.visitVarInsn(Opcodes.ALOAD, 5);
            mSample.visitVarInsn(Opcodes.ALOAD, 6);
            mSample.visitInsn(Opcodes.ICONST_0);
            mSample.visitInsn(Opcodes.IALOAD);
            mSample.visitInsn(Opcodes.LALOAD);
            mSample.visitVarInsn(Opcodes.LSTORE, 9);
            mSample.visitVarInsn(Opcodes.ALOAD, 6);
            mSample.visitInsn(Opcodes.ICONST_0);
            mSample.visitInsn(Opcodes.DUP2);
            mSample.visitInsn(Opcodes.IALOAD);
            mSample.visitInsn(Opcodes.ICONST_1);
            mSample.visitInsn(Opcodes.IADD);
            mSample.visitInsn(Opcodes.IASTORE);

            mSample.visitVarInsn(Opcodes.ALOAD, 1);
            mSample.visitVarInsn(Opcodes.LLOAD, 9);
            mSample.visitMethodInsn(Opcodes.INVOKEVIRTUAL, L2O_LINKED, "get", "(J)Ljava/lang/Object;", false);
            mSample.visitTypeInsn(Opcodes.CHECKCAST, CHUNK_HOLDER);
            mSample.visitVarInsn(Opcodes.ASTORE, 11);
            Label skipNull = new Label();
            mSample.visitVarInsn(Opcodes.ALOAD, 11);
            mSample.visitJumpInsn(Opcodes.IFNULL, skipNull);
            mSample.visitVarInsn(Opcodes.ALOAD, 3);
            mSample.visitVarInsn(Opcodes.ALOAD, 11);
            mSample.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false);
            mSample.visitInsn(Opcodes.POP);
            mSample.visitLabel(skipNull);
            mSample.visitFrame(Opcodes.F_NEW, 11, new Object[] { SERVER_LEVEL, L2O_LINKED, Opcodes.INTEGER, "java/util/ArrayList", "[Ljava/lang/Object;", "[J", "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, CHUNK_HOLDER }, 0, new Object[0]);
            mSample.visitIincInsn(8, 1);
            mSample.visitJumpInsn(Opcodes.GOTO, loopHead);
            mSample.visitLabel(loopEnd);
            mSample.visitFrame(Opcodes.F_NEW, 9, new Object[] { SERVER_LEVEL, L2O_LINKED, Opcodes.INTEGER, "java/util/ArrayList", "[Ljava/lang/Object;", "[J", "[I", Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            mSample.visitVarInsn(Opcodes.ALOAD, 3);
            mSample.visitInsn(Opcodes.ARETURN);
        }
        cn.methods.add(mSample);

        // Helper: oalgo$getBiomeIfNeeded(Level, BlockPos, boolean dimBlacklisted) -> Biome
        MethodNode mBiome = new MethodNode(ACC_PS, "oalgo$getBiomeIfNeeded", "(L" + LEVEL + ";L" + BLOCK_POS + ";Z)L" + BIOME + ";", null, null);
        {
            Label doGet = new Label();
            Label retNull = new Label();
            mBiome.visitVarInsn(Opcodes.ILOAD, 2);
            mBiome.visitJumpInsn(Opcodes.IFNE, retNull);
            mBiome.visitFieldInsn(Opcodes.GETSTATIC, RB, "RAD_MAP", "L" + O2D_MAP + ";");
            mBiome.visitMethodInsn(Opcodes.INVOKEINTERFACE, O2D_MAP, "isEmpty", "()Z", true);
            mBiome.visitJumpInsn(Opcodes.IFEQ, doGet);
            mBiome.visitFieldInsn(Opcodes.GETSTATIC, RB, "LIMIT_MAP", "L" + O2D_MAP + ";");
            mBiome.visitMethodInsn(Opcodes.INVOKEINTERFACE, O2D_MAP, "isEmpty", "()Z", true);
            mBiome.visitJumpInsn(Opcodes.IFEQ, doGet);
            mBiome.visitLabel(retNull);
            mBiome.visitFrame(Opcodes.F_NEW, 3, new Object[] { LEVEL, BLOCK_POS, Opcodes.INTEGER }, 0, new Object[0]);
            mBiome.visitInsn(Opcodes.ACONST_NULL);
            mBiome.visitInsn(Opcodes.ARETURN);
            mBiome.visitLabel(doGet);
            mBiome.visitFrame(Opcodes.F_NEW, 3, new Object[] { LEVEL, BLOCK_POS, Opcodes.INTEGER }, 0, new Object[0]);
            mBiome.visitVarInsn(Opcodes.ALOAD, 0);
            mBiome.visitVarInsn(Opcodes.ALOAD, 1);
            mBiome.visitMethodInsn(Opcodes.INVOKESTATIC, RH, "getBiome", "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BIOME + ";", false);
            mBiome.visitInsn(Opcodes.ARETURN);
        }
        cn.methods.add(mBiome);

        // Helper: oalgo$mutateTerrainIfEnabled(Level, LevelChunk, double, MutableBlockPos)
        MethodNode mMut = new MethodNode(ACC_PS, "oalgo$mutateTerrainIfEnabled", "(L" + LEVEL + ";L" + LEVEL_CHUNK + ";DL" + MUT_POS + ";)V", null, null);
        {
            Label skip = new Label();
            mMut.visitFieldInsn(Opcodes.GETSTATIC, NCC, "radiation_block_effect_max_rate", "I");
            mMut.visitJumpInsn(Opcodes.IFLE, skip);
            mMut.visitVarInsn(Opcodes.ALOAD, 0);
            mMut.visitVarInsn(Opcodes.ALOAD, 1);
            mMut.visitVarInsn(Opcodes.DLOAD, 2);
            mMut.visitVarInsn(Opcodes.ALOAD, 4);
            mMut.visitMethodInsn(Opcodes.INVOKESTATIC, RH, "mutateTerrain", "(L" + LEVEL + ";L" + LEVEL_CHUNK + ";DL" + MUT_POS + ";)V", false);
            mMut.visitLabel(skip);
            mMut.visitFrame(Opcodes.F_NEW, 4, new Object[] { LEVEL, LEVEL_CHUNK, Opcodes.DOUBLE, MUT_POS }, 0, new Object[0]);
            mMut.visitInsn(Opcodes.RETURN);
        }
        cn.methods.add(mMut);

        // Patch updatePlayerRadiation
        MethodNode updPlayer = findMethod(cn, "updatePlayerRadiation", "(Lnet/neoforged/neoforge/event/tick/PlayerTickEvent$Pre;)V");
        if (updPlayer == null) throw new IllegalStateException("Missing RadiationHandler.updatePlayerRadiation");
        patchUpdatePlayerRadiation(updPlayer);

        // Patch updateLevelRadiation
        MethodNode updLevel = findMethod(cn, "updateLevelRadiation", "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Pre;)V");
        if (updLevel == null) throw new IllegalStateException("Missing RadiationHandler.updateLevelRadiation");
        patchUpdateLevelRadiation(updLevel);
        return true;
    }

    static int storeDoubleSnap(MethodNode m, int idx, String getter, String desc) {
        m.visitVarInsn(Opcodes.ALOAD, 3);
        m.visitIntInsn(Opcodes.BIPUSH, idx);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, IRADS, getter, desc, true);
        m.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Double", "doubleToRawLongBits", "(D)J", false);
        m.visitInsn(Opcodes.LASTORE);
        return idx + 1;
    }

    static int storeIntSnap(MethodNode m, int idx, String getter, String desc) {
        m.visitVarInsn(Opcodes.ALOAD, 3);
        m.visitIntInsn(Opcodes.BIPUSH, idx);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, IRADS, getter, desc, true);
        m.visitInsn(Opcodes.I2L);
        m.visitInsn(Opcodes.LASTORE);
        return idx + 1;
    }

    static void patchUpdatePlayerRadiation(MethodNode m) {
        // (a) Replace uuid.toString() + radiation_immune_players scan
        int immunePatched = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/UUID".equals(mi.owner) && "toString".equals(mi.name) && "()Ljava/lang/String;".equals(mi.desc)) {
                AbstractInsnNode aloadUuid = prevReal(mi);
                AbstractInsnNode astoreStr = mi.getNext();
                while (astoreStr != null && astoreStr.getOpcode() < 0) astoreStr = astoreStr.getNext();
                if (!(aloadUuid instanceof VarInsnNode vu && vu.getOpcode() == Opcodes.ALOAD && vu.var == 3)) continue;
                // Find the GETSTATIC NCConfig.radiation_immune_players and the end of loop (next ALOAD 4; INVOKEVIRTUAL ServerPlayer.level())
                AbstractInsnNode scan = astoreStr;
                AbstractInsnNode endAnchor = null;
                while (scan != null) {
                    if (scan instanceof MethodInsnNode m2 && SERVER_PLAYER.equals(m2.owner) && "level".equals(m2.name)) {
                        endAnchor = prevReal(scan); // ALOAD 4
                        break;
                    }
                    scan = scan.getNext();
                }
                if (endAnchor == null) throw new IllegalStateException("Could not find end of radiation_immune_players loop");
                // Remove [aloadUuid .. endAnchor)
                AbstractInsnNode cur = aloadUuid;
                while (cur != endAnchor) {
                    AbstractInsnNode nxt = cur.getNext();
                    if (!(cur instanceof LabelNode)) m.instructions.remove(cur);
                    cur = nxt;
                }
                InsnList rep = new InsnList();
                LabelNode notImmune = new LabelNode();
                rep.add(new InsnNode(Opcodes.ACONST_NULL));
                rep.add(new VarInsnNode(Opcodes.ASTORE, 6));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RH, "oalgo$isPlayerImmune", "(Ljava/util/UUID;)Z", false));
                rep.add(new JumpInsnNode(Opcodes.IFEQ, notImmune));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
                rep.add(new InsnNode(Opcodes.ICONST_1));
                rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IRADS, "setRadiationImmunityStage", "(Z)V", true));
                rep.add(notImmune);
                rep.add(new FrameNode(
                    Opcodes.F_NEW,
                    7,
                    new Object[] {
                        RH,
                        "net/neoforged/neoforge/event/tick/PlayerTickEvent$Pre",
                        PLAYER,
                        "java/util/UUID",
                        SERVER_PLAYER,
                        IRADS,
                        "java/lang/String"
                    },
                    0,
                    new Object[0]
                ));
                m.instructions.insertBefore(endAnchor, rep);
                immunePatched++;
                break;
            }
        }
        if (immunePatched != 1) throw new IllegalStateException("Expected 1 immune loop in updatePlayerRadiation, got " + immunePatched);

        // (b) Non-blocking getChunkNow(cx, cz) + null check before chunk.loaded
        int chunkPatched = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && SERVER_LEVEL.equals(mi.owner) && "getChunk".equals(mi.name) && ("(II)L" + LEVEL_CHUNK + ";").equals(mi.desc)) {
                // Insert getChunkSource() after the ServerLevel load before cx,cz? Simpler: call static helper oalgo$getChunkNow(ServerLevel, int, int)
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = RH;
                mi.name = "oalgo$getChunkNow";
                mi.desc = "(L" + SERVER_LEVEL + ";II)L" + LEVEL_CHUNK + ";";
                mi.itf = false;
                // Find the immediately following ASTORE 14; ALOAD 14; GETFIELD LevelChunk.loaded; IFEQ target
                AbstractInsnNode astore = mi.getNext();
                while (astore != null && astore.getOpcode() < 0) astore = astore.getNext();
                AbstractInsnNode aload = (astore != null) ? astore.getNext() : null;
                while (aload != null && aload.getOpcode() < 0) aload = aload.getNext();
                AbstractInsnNode getf = (aload != null) ? aload.getNext() : null;
                while (getf != null && getf.getOpcode() < 0) getf = getf.getNext();
                AbstractInsnNode ifeq = (getf != null) ? getf.getNext() : null;
                while (ifeq != null && ifeq.getOpcode() < 0) ifeq = ifeq.getNext();
                if (!(astore instanceof VarInsnNode va && aload instanceof VarInsnNode vl && va.var == vl.var
                        && getf instanceof FieldInsnNode fi && "loaded".equals(fi.name)
                        && ifeq instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ)) {
                    throw new IllegalStateException("Unexpected chunk.loaded sequence after getChunk");
                }
                InsnList nullChk = new InsnList();
                nullChk.add(new VarInsnNode(Opcodes.ALOAD, va.var));
                nullChk.add(new JumpInsnNode(Opcodes.IFNULL, ji.label));
                m.instructions.insert(astore, nullChk);
                chunkPatched++;
                break;
            }
        }
        if (chunkPatched != 1) throw new IllegalStateException("Expected 1 getChunk in updatePlayerRadiation, got " + chunkPatched);

        // (c) Dirty-checked PlayerRadsUpdatePacket send
        int pktPatched = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && PRUP.equals(mi.owner) && "sendTo".equals(mi.name) && ("(L" + PLAYER + ";)V").equals(mi.desc)) {
                AbstractInsnNode aloadPlayer = prevReal(mi);
                AbstractInsnNode initPkt = (aloadPlayer != null) ? prevReal(aloadPlayer) : null;
                AbstractInsnNode aloadRads = (initPkt != null) ? prevReal(initPkt) : null;
                AbstractInsnNode dup = (aloadRads != null) ? prevReal(aloadRads) : null;
                AbstractInsnNode newPkt = (dup != null) ? prevReal(dup) : null;
                if (!(newPkt instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && PRUP.equals(ti.desc)
                        && dup != null && dup.getOpcode() == Opcodes.DUP
                        && aloadRads instanceof VarInsnNode
                        && initPkt instanceof MethodInsnNode mi2 && "<init>".equals(mi2.name)
                        && aloadPlayer instanceof VarInsnNode)) {
                    throw new IllegalStateException("Unexpected PlayerRadsUpdatePacket send sequence");
                }
                m.instructions.remove(newPkt);
                m.instructions.remove(dup);
                m.instructions.remove(initPkt);
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = RH;
                mi.name = "oalgo$sendPlayerRadsIfDirty";
                mi.desc = "(L" + IRADS + ";L" + SERVER_PLAYER + ";)V";
                mi.itf = false;
                pktPatched++;
                break;
            }
        }
        if (pktPatched != 1) throw new IllegalStateException("Expected 1 PlayerRadsUpdatePacket.sendTo, got " + pktPatched);
    }

    static void patchUpdateLevelRadiation(MethodNode m) {
        // Replace ChunkHolder iteration source with oalgo$sampleHolders(serverLevel, chunkMap.visibleChunkMap, count)
        int iterPatched = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Collection".equals(mi.owner) && "iterator".equals(mi.name) && "()Ljava/util/Iterator;".equals(mi.desc)) {
                AbstractInsnNode aload5 = prevReal(mi);
                if (aload5 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 5) {
                    // Push serverLevel (2), chunkMap (4).visibleChunkMap, count (9) -> call oalgo$sampleHolders -> iterator()
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, CHUNK_MAP, "visibleChunkMap", "L" + L2O_LINKED + ";"));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, 9));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RH, "oalgo$sampleHolders", "(L" + SERVER_LEVEL + ";L" + L2O_LINKED + ";I)Ljava/util/ArrayList;", false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "iterator", "()Ljava/util/Iterator;", false));
                    // Also reset startIdx (var 8) = 0 so floorMod(idx - 0, total) < count accepts all sampled holders
                    rep.add(new InsnNode(Opcodes.ICONST_0));
                    rep.add(new VarInsnNode(Opcodes.ISTORE, 8));
                    m.instructions.insertBefore(aload5, rep);
                    m.instructions.remove(aload5);
                    m.instructions.remove(mi);
                    iterPatched++;
                    break;
                }
            }
        }
        if (iterPatched != 1) throw new IllegalStateException("Expected 1 visibleChunkMap iterator in updateLevelRadiation, got " + iterPatched);

        // Skip getBiome when blacklisted or RadBiomes maps are empty
        int biomePatched = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && RH.equals(mi.owner) && "getBiome".equals(mi.name) && ("(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BIOME + ";").equals(mi.desc)) {
                m.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ILOAD, 20)); // dimBlacklisted
                mi.name = "oalgo$getBiomeIfNeeded";
                mi.desc = "(L" + LEVEL + ";L" + BLOCK_POS + ";Z)L" + BIOME + ";";
                biomePatched++;
                break;
            }
        }
        if (biomePatched != 1) throw new IllegalStateException("Expected 1 getBiome in updateLevelRadiation, got " + biomePatched);

        // Guard mutateTerrain when radiation_block_effect_max_rate <= 0
        int mutPatched = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && RH.equals(mi.owner) && "mutateTerrain".equals(mi.name) && ("(L" + LEVEL + ";L" + LEVEL_CHUNK + ";DL" + MUT_POS + ";)V").equals(mi.desc)) {
                mi.name = "oalgo$mutateTerrainIfEnabled";
                mutPatched++;
                break;
            }
        }
        if (mutPatched != 1) throw new IllegalStateException("Expected 1 mutateTerrain in updateLevelRadiation, got " + mutPatched);
    }

    static void addGetChunkNowHelper(ClassNode cn) {
        MethodNode m = new MethodNode(ACC_PS, "oalgo$getChunkNow", "(L" + SERVER_LEVEL + ";II)L" + LEVEL_CHUNK + ";", null, null);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getChunkSource", "()L" + SCC + ";", false);
        m.visitVarInsn(Opcodes.ILOAD, 1);
        m.visitVarInsn(Opcodes.ILOAD, 2);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SCC, "getChunkNow", "(II)L" + LEVEL_CHUNK + ";", false);
        m.visitInsn(Opcodes.ARETURN);
        cn.methods.add(m);
    }

    // -------------------------------------------------------------------------
    // 2. RadiationEnvironmentHandler$DimensionEnvironment & RadiationEnvironmentHandler
    // -------------------------------------------------------------------------
    static boolean patchDimensionEnvironment(ClassNode cn) {
        if (hasField(cn, "oalgo$tilePositions")) return false;
        // Remove ACC_FINAL from active & backup so we can swap references in O(1)
        for (FieldNode f : cn.fields) {
            if ("active".equals(f.name) || "backup".equals(f.name)) {
                f.access &= ~Opcodes.ACC_FINAL;
            }
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_FINAL, "oalgo$tilePositions", "Ljava/util/HashMap;", null, null));
        MethodNode init = findMethod(cn, "<init>", "()V");
        if (init == null) throw new IllegalStateException("Missing DimensionEnvironment.<init>");
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, DIM_ENV, "oalgo$tilePositions", "Ljava/util/HashMap;"));
                init.instructions.insertBefore(n, il);
                break;
            }
        }
        return true;
    }

    static boolean patchRadiationEnvironmentHandler(ClassNode cn) {
        if (hasMethod(cn, "oalgo$swapIfEmpty", "(L" + DIM_ENV + ";)V")) return false;

        // oalgo$swapIfEmpty(DimensionEnvironment env)
        MethodNode mSwap = new MethodNode(ACC_PS, "oalgo$swapIfEmpty", "(L" + DIM_ENV + ";)V", null, null);
        {
            Label done = new Label();
            mSwap.visitVarInsn(Opcodes.ALOAD, 0);
            mSwap.visitFieldInsn(Opcodes.GETFIELD, DIM_ENV, "active", "L" + L2O_OPEN + ";");
            mSwap.visitMethodInsn(Opcodes.INVOKEVIRTUAL, L2O_OPEN, "isEmpty", "()Z", false);
            mSwap.visitJumpInsn(Opcodes.IFEQ, done);
            mSwap.visitVarInsn(Opcodes.ALOAD, 0);
            mSwap.visitFieldInsn(Opcodes.GETFIELD, DIM_ENV, "backup", "L" + L2O_OPEN + ";");
            mSwap.visitMethodInsn(Opcodes.INVOKEVIRTUAL, L2O_OPEN, "isEmpty", "()Z", false);
            mSwap.visitJumpInsn(Opcodes.IFNE, done);
            mSwap.visitVarInsn(Opcodes.ALOAD, 0);
            mSwap.visitFieldInsn(Opcodes.GETFIELD, DIM_ENV, "active", "L" + L2O_OPEN + ";");
            mSwap.visitVarInsn(Opcodes.ASTORE, 1);
            mSwap.visitVarInsn(Opcodes.ALOAD, 0);
            mSwap.visitVarInsn(Opcodes.ALOAD, 0);
            mSwap.visitFieldInsn(Opcodes.GETFIELD, DIM_ENV, "backup", "L" + L2O_OPEN + ";");
            mSwap.visitFieldInsn(Opcodes.PUTFIELD, DIM_ENV, "active", "L" + L2O_OPEN + ";");
            mSwap.visitVarInsn(Opcodes.ALOAD, 0);
            mSwap.visitVarInsn(Opcodes.ALOAD, 1);
            mSwap.visitFieldInsn(Opcodes.PUTFIELD, DIM_ENV, "backup", "L" + L2O_OPEN + ";");
            mSwap.visitLabel(done);
            mSwap.visitFrame(Opcodes.F_NEW, 1, new Object[] { DIM_ENV }, 0, new Object[0]);
            mSwap.visitInsn(Opcodes.RETURN);
        }
        cn.methods.add(mSwap);

        // oalgo$recordTilePos(DimensionEnvironment env, ITileRadiationEnvironment tile, long posLong)
        MethodNode mRec = new MethodNode(ACC_PS, "oalgo$recordTilePos", "(L" + DIM_ENV + ";L" + ITILE_ENV + ";J)V", null, null);
        {
            // local 0: env, 1: tile, 2-3: posLong, 4: FourPos tp, 5: LongOpenHashSet set
            mRec.visitVarInsn(Opcodes.ALOAD, 1);
            mRec.visitMethodInsn(Opcodes.INVOKEINTERFACE, ITILE_ENV, "getFourPos", "()L" + FOUR_POS + ";", true);
            mRec.visitVarInsn(Opcodes.ASTORE, 4);
            Label ret = new Label();
            mRec.visitVarInsn(Opcodes.ALOAD, 4);
            mRec.visitJumpInsn(Opcodes.IFNULL, ret);
            mRec.visitVarInsn(Opcodes.ALOAD, 0);
            mRec.visitFieldInsn(Opcodes.GETFIELD, DIM_ENV, "oalgo$tilePositions", "Ljava/util/HashMap;");
            mRec.visitVarInsn(Opcodes.ALOAD, 4);
            mRec.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
            mRec.visitTypeInsn(Opcodes.CHECKCAST, LONG_SET);
            mRec.visitVarInsn(Opcodes.ASTORE, 5);
            Label have = new Label();
            mRec.visitVarInsn(Opcodes.ALOAD, 5);
            mRec.visitJumpInsn(Opcodes.IFNONNULL, have);
            mRec.visitTypeInsn(Opcodes.NEW, LONG_SET);
            mRec.visitInsn(Opcodes.DUP);
            mRec.visitMethodInsn(Opcodes.INVOKESPECIAL, LONG_SET, "<init>", "()V", false);
            mRec.visitVarInsn(Opcodes.ASTORE, 5);
            mRec.visitVarInsn(Opcodes.ALOAD, 0);
            mRec.visitFieldInsn(Opcodes.GETFIELD, DIM_ENV, "oalgo$tilePositions", "Ljava/util/HashMap;");
            mRec.visitVarInsn(Opcodes.ALOAD, 4);
            mRec.visitVarInsn(Opcodes.ALOAD, 5);
            mRec.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false);
            mRec.visitInsn(Opcodes.POP);
            mRec.visitLabel(have);
            mRec.visitFrame(Opcodes.F_NEW, 5, new Object[] { DIM_ENV, ITILE_ENV, Opcodes.LONG, FOUR_POS, LONG_SET }, 0, new Object[0]);
            mRec.visitVarInsn(Opcodes.ALOAD, 5);
            mRec.visitVarInsn(Opcodes.LLOAD, 2);
            mRec.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LONG_SET, "add", "(J)Z", false);
            mRec.visitInsn(Opcodes.POP);
            mRec.visitLabel(ret);
            mRec.visitFrame(Opcodes.F_NEW, 4, new Object[] { DIM_ENV, ITILE_ENV, Opcodes.LONG, FOUR_POS }, 0, new Object[0]);
            mRec.visitInsn(Opcodes.RETURN);
        }
        cn.methods.add(mRec);

        // oalgo$removeAt(Long2ObjectOpenHashMap map, long key, FourPos fp)
        MethodNode mRemAt = new MethodNode(ACC_PS, "oalgo$removeAt", "(L" + L2O_OPEN + ";JL" + FOUR_POS + ";)V", null, null);
        {
            // local 0: map, 1-2: key, 3: fp, 4: info
            mRemAt.visitVarInsn(Opcodes.ALOAD, 0);
            mRemAt.visitVarInsn(Opcodes.LLOAD, 1);
            mRemAt.visitMethodInsn(Opcodes.INVOKEVIRTUAL, L2O_OPEN, "get", "(J)Ljava/lang/Object;", false);
            mRemAt.visitTypeInsn(Opcodes.CHECKCAST, REI);
            mRemAt.visitVarInsn(Opcodes.ASTORE, 4);
            Label done = new Label();
            mRemAt.visitVarInsn(Opcodes.ALOAD, 4);
            mRemAt.visitJumpInsn(Opcodes.IFNULL, done);
            mRemAt.visitVarInsn(Opcodes.ALOAD, 4);
            mRemAt.visitFieldInsn(Opcodes.GETFIELD, REI, "tileMap", "Ljava/util/concurrent/ConcurrentMap;");
            mRemAt.visitVarInsn(Opcodes.ALOAD, 3);
            mRemAt.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/concurrent/ConcurrentMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
            mRemAt.visitInsn(Opcodes.POP);
            mRemAt.visitVarInsn(Opcodes.ALOAD, 4);
            mRemAt.visitFieldInsn(Opcodes.GETFIELD, REI, "tileMap", "Ljava/util/concurrent/ConcurrentMap;");
            mRemAt.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/concurrent/ConcurrentMap", "isEmpty", "()Z", true);
            mRemAt.visitJumpInsn(Opcodes.IFEQ, done);
            mRemAt.visitVarInsn(Opcodes.ALOAD, 0);
            mRemAt.visitVarInsn(Opcodes.LLOAD, 1);
            mRemAt.visitMethodInsn(Opcodes.INVOKEVIRTUAL, L2O_OPEN, "remove", "(J)Ljava/lang/Object;", false);
            mRemAt.visitInsn(Opcodes.POP);
            mRemAt.visitLabel(done);
            mRemAt.visitFrame(Opcodes.F_NEW, 4, new Object[] { L2O_OPEN, Opcodes.LONG, FOUR_POS, REI }, 0, new Object[0]);
            mRemAt.visitInsn(Opcodes.RETURN);
        }
        cn.methods.add(mRemAt);

        // oalgo$removeTileIndexed(DimensionEnvironment env, FourPos fp)
        MethodNode mRemIdx = new MethodNode(ACC_PS, "oalgo$removeTileIndexed", "(L" + DIM_ENV + ";L" + FOUR_POS + ";)V", null, null);
        {
            // local 0: env, 1: fp, 2: LongOpenHashSet set, 3: LongIterator it, 4-5: key
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 0);
            mRemIdx.visitFieldInsn(Opcodes.GETFIELD, DIM_ENV, "oalgo$tilePositions", "Ljava/util/HashMap;");
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 1);
            mRemIdx.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
            mRemIdx.visitTypeInsn(Opcodes.CHECKCAST, LONG_SET);
            mRemIdx.visitVarInsn(Opcodes.ASTORE, 2);
            Label fallback = new Label();
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 2);
            mRemIdx.visitJumpInsn(Opcodes.IFNULL, fallback);
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 2);
            mRemIdx.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LONG_SET, "iterator", "()L" + LONG_ITER + ";", false);
            mRemIdx.visitVarInsn(Opcodes.ASTORE, 3);
            Label loopHead = new Label();
            Label loopEnd = new Label();
            mRemIdx.visitLabel(loopHead);
            mRemIdx.visitFrame(Opcodes.F_NEW, 4, new Object[] { DIM_ENV, FOUR_POS, LONG_SET, LONG_ITER }, 0, new Object[0]);
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 3);
            mRemIdx.visitMethodInsn(Opcodes.INVOKEINTERFACE, LONG_ITER, "hasNext", "()Z", true);
            mRemIdx.visitJumpInsn(Opcodes.IFEQ, loopEnd);
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 3);
            mRemIdx.visitMethodInsn(Opcodes.INVOKEINTERFACE, LONG_ITER, "nextLong", "()J", true);
            mRemIdx.visitVarInsn(Opcodes.LSTORE, 4);
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 0);
            mRemIdx.visitFieldInsn(Opcodes.GETFIELD, DIM_ENV, "active", "L" + L2O_OPEN + ";");
            mRemIdx.visitVarInsn(Opcodes.LLOAD, 4);
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 1);
            mRemIdx.visitMethodInsn(Opcodes.INVOKESTATIC, REH, "oalgo$removeAt", "(L" + L2O_OPEN + ";JL" + FOUR_POS + ";)V", false);
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 0);
            mRemIdx.visitFieldInsn(Opcodes.GETFIELD, DIM_ENV, "backup", "L" + L2O_OPEN + ";");
            mRemIdx.visitVarInsn(Opcodes.LLOAD, 4);
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 1);
            mRemIdx.visitMethodInsn(Opcodes.INVOKESTATIC, REH, "oalgo$removeAt", "(L" + L2O_OPEN + ";JL" + FOUR_POS + ";)V", false);
            mRemIdx.visitJumpInsn(Opcodes.GOTO, loopHead);
            mRemIdx.visitLabel(loopEnd);
            mRemIdx.visitFrame(Opcodes.F_NEW, 4, new Object[] { DIM_ENV, FOUR_POS, LONG_SET, LONG_ITER }, 0, new Object[0]);
            mRemIdx.visitInsn(Opcodes.RETURN);

            mRemIdx.visitLabel(fallback);
            mRemIdx.visitFrame(Opcodes.F_NEW, 3, new Object[] { DIM_ENV, FOUR_POS, LONG_SET }, 0, new Object[0]);
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 0);
            mRemIdx.visitFieldInsn(Opcodes.GETFIELD, DIM_ENV, "active", "L" + L2O_OPEN + ";");
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 1);
            mRemIdx.visitMethodInsn(Opcodes.INVOKESTATIC, REH, "removeTileFromMap", "(L" + L2O_OPEN + ";L" + FOUR_POS + ";)V", false);
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 0);
            mRemIdx.visitFieldInsn(Opcodes.GETFIELD, DIM_ENV, "backup", "L" + L2O_OPEN + ";");
            mRemIdx.visitVarInsn(Opcodes.ALOAD, 1);
            mRemIdx.visitMethodInsn(Opcodes.INVOKESTATIC, REH, "removeTileFromMap", "(L" + L2O_OPEN + ";L" + FOUR_POS + ";)V", false);
            mRemIdx.visitInsn(Opcodes.RETURN);
        }
        cn.methods.add(mRemIdx);

        // Patch addTile: record posLong in reverse index right before MONITOREXIT (normal exit)
        MethodNode mAdd = findMethod(cn, "addTile", "(L" + FOUR_POS + ";L" + ITILE_ENV + ";)V");
        if (mAdd == null) throw new IllegalStateException("Missing RadiationEnvironmentHandler.addTile");
        int addPatched = 0;
        for (AbstractInsnNode n = mAdd.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.MONITOREXIT) {
                // Only instrument normal path (local 5 is monitor lock; next real insn is GOTO, not ATHROW)
                AbstractInsnNode next = n.getNext();
                while (next != null && next.getOpcode() < 0) next = next.getNext();
                if (next != null && next.getOpcode() == Opcodes.GOTO) {
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2)); // dimEnv
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1)); // tile
                    il.add(new VarInsnNode(Opcodes.LLOAD, 3)); // posLong
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, REH, "oalgo$recordTilePos", "(L" + DIM_ENV + ";L" + ITILE_ENV + ";J)V", false));
                    AbstractInsnNode aload5 = prevReal(n);
                    mAdd.instructions.insertBefore(aload5, il);
                    addPatched++;
                    break;
                }
            }
        }
        if (addPatched != 1) throw new IllegalStateException("Expected 1 normal MONITOREXIT in addTile, got " + addPatched);

        // Patch removeTile: replace the two removeTileFromMap calls with one oalgo$removeTileIndexed call
        MethodNode mRem = findMethod(cn, "removeTile", "(L" + ITILE_ENV + ";)V");
        if (mRem == null) throw new IllegalStateException("Missing RadiationEnvironmentHandler.removeTile");
        List<MethodInsnNode> remCalls = new ArrayList<>();
        for (AbstractInsnNode n = mRem.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && REH.equals(mi.owner) && "removeTileFromMap".equals(mi.name)) remCalls.add(mi);
        }
        if (remCalls.size() != 2) throw new IllegalStateException("Expected 2 removeTileFromMap calls in removeTile, got " + remCalls.size());
        // First call: ALOAD 2; GETFIELD active; ALOAD 1; INVOKESTATIC removeTileFromMap
        // Second call: ALOAD 2; GETFIELD backup; ALOAD 1; INVOKESTATIC removeTileFromMap
        for (MethodInsnNode mi : remCalls) {
            AbstractInsnNode p1 = prevReal(mi); // ALOAD 1
            AbstractInsnNode p2 = prevReal(p1); // GETFIELD
            AbstractInsnNode p3 = prevReal(p2); // ALOAD 2
            mRem.instructions.remove(p3);
            mRem.instructions.remove(p2);
            mRem.instructions.remove(p1);
        }
        InsnList callIdx = new InsnList();
        callIdx.add(new VarInsnNode(Opcodes.ALOAD, 2));
        callIdx.add(new VarInsnNode(Opcodes.ALOAD, 1));
        callIdx.add(new MethodInsnNode(Opcodes.INVOKESTATIC, REH, "oalgo$removeTileIndexed", "(L" + DIM_ENV + ";L" + FOUR_POS + ";)V", false));
        mRem.instructions.insertBefore(remCalls.get(0), callIdx);
        mRem.instructions.remove(remCalls.get(0));
        mRem.instructions.remove(remCalls.get(1));

        // Patch updateRadiationEnvironment: swap active/backup instead of putAll + clear
        MethodNode mUpd = findMethod(cn, "updateRadiationEnvironment", "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Pre;)V");
        if (mUpd == null) throw new IllegalStateException("Missing RadiationEnvironmentHandler.updateRadiationEnvironment");
        int swaps = 0;
        for (AbstractInsnNode n = mUpd.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && L2O_OPEN.equals(mi.owner) && "putAll".equals(mi.name)) {
                AbstractInsnNode a1 = prevReal(mi); // GETFIELD backup
                AbstractInsnNode a2 = prevReal(a1); // ALOAD 3
                AbstractInsnNode a3 = prevReal(a2); // GETFIELD active
                AbstractInsnNode a4 = prevReal(a3); // ALOAD 3
                AbstractInsnNode c1 = mi.getNext();
                while (c1 != null && c1.getOpcode() < 0) c1 = c1.getNext(); // ALOAD 3
                AbstractInsnNode c2 = (c1 != null) ? c1.getNext() : null;
                while (c2 != null && c2.getOpcode() < 0) c2 = c2.getNext(); // GETFIELD backup
                AbstractInsnNode c3 = (c2 != null) ? c2.getNext() : null;
                while (c3 != null && c3.getOpcode() < 0) c3 = c3.getNext(); // INVOKEVIRTUAL clear
                if (!(c3 instanceof MethodInsnNode mc && "clear".equals(mc.name))) {
                    throw new IllegalStateException("Unexpected putAll/clear sequence in updateRadiationEnvironment");
                }
                InsnList sw = new InsnList();
                sw.add(new VarInsnNode(Opcodes.ALOAD, 3));
                sw.add(new MethodInsnNode(Opcodes.INVOKESTATIC, REH, "oalgo$swapIfEmpty", "(L" + DIM_ENV + ";)V", false));
                AbstractInsnNode swLast = sw.getLast();
                mUpd.instructions.insertBefore(a4, sw);
                mUpd.instructions.remove(a4);
                mUpd.instructions.remove(a3);
                mUpd.instructions.remove(a2);
                mUpd.instructions.remove(a1);
                mUpd.instructions.remove(mi);
                mUpd.instructions.remove(c1);
                mUpd.instructions.remove(c2);
                mUpd.instructions.remove(c3);
                swaps++;
                n = swLast;
            }
        }
        if (swaps != 2) throw new IllegalStateException("Expected 2 putAll+clear swaps in updateRadiationEnvironment, got " + swaps);
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. AbstractRecipeHandler (atomic volatile snapshot pair for off-thread tooltips)
    // -------------------------------------------------------------------------
    static boolean patchAbstractRecipeHandler(ClassNode cn) {
        if (hasField(cn, "oalgo$cachePair")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE, "oalgo$cachePair", "[Ljava/lang/Object;", null, null));

        MethodNode origGet = findMethod(cn, "getIndexedCache", "(L" + RECIPE_MAP + ";)L" + RH_CACHE + ";");
        if (origGet == null) throw new IllegalStateException("Missing AbstractRecipeHandler.getIndexedCache");
        // Rename original body untouched to private synchronized oalgo$getIndexedCacheSync
        origGet.name = "oalgo$getIndexedCacheSync";
        origGet.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNCHRONIZED;

        // Lock-free wrapper: Object[] p = this.oalgo$cachePair; if (p != null && p[0] == map) return (IndexedRecipeCache) p[1];
        MethodNode wrap = new MethodNode(Opcodes.ACC_PROTECTED, "getIndexedCache", "(L" + RECIPE_MAP + ";)L" + RH_CACHE + ";", null, null);
        {
            Label miss = new Label();
            wrap.visitVarInsn(Opcodes.ALOAD, 0);
            wrap.visitFieldInsn(Opcodes.GETFIELD, ARH, "oalgo$cachePair", "[Ljava/lang/Object;");
            wrap.visitVarInsn(Opcodes.ASTORE, 2);
            wrap.visitVarInsn(Opcodes.ALOAD, 2);
            wrap.visitJumpInsn(Opcodes.IFNULL, miss);
            wrap.visitVarInsn(Opcodes.ALOAD, 2);
            wrap.visitInsn(Opcodes.ICONST_0);
            wrap.visitInsn(Opcodes.AALOAD);
            wrap.visitVarInsn(Opcodes.ALOAD, 1);
            wrap.visitJumpInsn(Opcodes.IF_ACMPNE, miss);
            wrap.visitVarInsn(Opcodes.ALOAD, 2);
            wrap.visitInsn(Opcodes.ICONST_1);
            wrap.visitInsn(Opcodes.AALOAD);
            wrap.visitTypeInsn(Opcodes.CHECKCAST, RH_CACHE);
            wrap.visitInsn(Opcodes.ARETURN);
            wrap.visitLabel(miss);
            wrap.visitFrame(Opcodes.F_NEW, 3, new Object[] { ARH, RECIPE_MAP, "[Ljava/lang/Object;" }, 0, new Object[0]);
            wrap.visitVarInsn(Opcodes.ALOAD, 0);
            wrap.visitVarInsn(Opcodes.ALOAD, 1);
            wrap.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ARH, "oalgo$getIndexedCacheSync", "(L" + RECIPE_MAP + ";)L" + RH_CACHE + ";", false);
            wrap.visitVarInsn(Opcodes.ASTORE, 3);
            wrap.visitVarInsn(Opcodes.ALOAD, 0);
            wrap.visitInsn(Opcodes.ICONST_2);
            wrap.visitTypeInsn(Opcodes.ANEWARRAY, "java/lang/Object");
            wrap.visitInsn(Opcodes.DUP);
            wrap.visitInsn(Opcodes.ICONST_0);
            wrap.visitVarInsn(Opcodes.ALOAD, 1);
            wrap.visitInsn(Opcodes.AASTORE);
            wrap.visitInsn(Opcodes.DUP);
            wrap.visitInsn(Opcodes.ICONST_1);
            wrap.visitVarInsn(Opcodes.ALOAD, 3);
            wrap.visitInsn(Opcodes.AASTORE);
            wrap.visitFieldInsn(Opcodes.PUTFIELD, ARH, "oalgo$cachePair", "[Ljava/lang/Object;");
            wrap.visitVarInsn(Opcodes.ALOAD, 3);
            wrap.visitInsn(Opcodes.ARETURN);
        }
        cn.methods.add(wrap);

        // Synchronize setRecipes(RecipeMap) and postReload(RecipeMap) and invalidate oalgo$cachePair
        for (String mn : new String[] { "setRecipes", "postReload" }) {
            MethodNode m = findMethod(cn, mn, "(L" + RECIPE_MAP + ";)V");
            if (m == null) throw new IllegalStateException("Missing AbstractRecipeHandler." + mn);
            m.access |= Opcodes.ACC_SYNCHRONIZED;
            InsnList clr = new InsnList();
            clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
            clr.add(new InsnNode(Opcodes.ACONST_NULL));
            clr.add(new FieldInsnNode(Opcodes.PUTFIELD, ARH, "oalgo$cachePair", "[Ljava/lang/Object;"));
            m.instructions.insert(clr);
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 4. BasicRecipeHandler (atomic volatile validFluids snapshot for off-thread tooltips)
    // -------------------------------------------------------------------------
    static boolean patchBasicRecipeHandler(ClassNode cn) {
        if (hasField(cn, "oalgo$validFluidsPair")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE, "oalgo$validFluidsPair", "[Ljava/lang/Object;", null, null));

        MethodNode mSet = findMethod(cn, "setValidFluids", "()V");
        if (mSet == null) throw new IllegalStateException("Missing BasicRecipeHandler.setValidFluids");
        mSet.access |= Opcodes.ACC_SYNCHRONIZED;
        InsnList clr = new InsnList();
        clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        clr.add(new InsnNode(Opcodes.ACONST_NULL));
        clr.add(new FieldInsnNode(Opcodes.PUTFIELD, BRH, "oalgo$validFluidsPair", "[Ljava/lang/Object;"));
        mSet.instructions.insert(clr);

        MethodNode origGet = findMethod(cn, "getValidFluids", "(L" + RECIPE_MAP + ";)Ljava/util/List;");
        if (origGet == null) throw new IllegalStateException("Missing BasicRecipeHandler.getValidFluids(RecipeMap)");
        // Build immutable copy under synchronized slow path so concurrent readers never hit CME
        MethodNode mBuild = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNCHRONIZED, "oalgo$buildValidFluids", "(L" + RECIPE_MAP + ";)Ljava/util/List;", null, null);
        {
            Label miss = new Label();
            mBuild.visitVarInsn(Opcodes.ALOAD, 0);
            mBuild.visitFieldInsn(Opcodes.GETFIELD, BRH, "oalgo$validFluidsPair", "[Ljava/lang/Object;");
            mBuild.visitVarInsn(Opcodes.ASTORE, 2);
            mBuild.visitVarInsn(Opcodes.ALOAD, 2);
            mBuild.visitJumpInsn(Opcodes.IFNULL, miss);
            mBuild.visitVarInsn(Opcodes.ALOAD, 2);
            mBuild.visitInsn(Opcodes.ICONST_0);
            mBuild.visitInsn(Opcodes.AALOAD);
            mBuild.visitVarInsn(Opcodes.ALOAD, 1);
            mBuild.visitJumpInsn(Opcodes.IF_ACMPNE, miss);
            mBuild.visitVarInsn(Opcodes.ALOAD, 2);
            mBuild.visitInsn(Opcodes.ICONST_1);
            mBuild.visitInsn(Opcodes.AALOAD);
            mBuild.visitTypeInsn(Opcodes.CHECKCAST, "java/util/List");
            mBuild.visitInsn(Opcodes.ARETURN);

            mBuild.visitLabel(miss);
            mBuild.visitFrame(Opcodes.F_NEW, 3, new Object[] { BRH, RECIPE_MAP, "[Ljava/lang/Object;" }, 0, new Object[0]);
            mBuild.visitVarInsn(Opcodes.ALOAD, 0);
            mBuild.visitVarInsn(Opcodes.ALOAD, 1);
            mBuild.visitMethodInsn(Opcodes.INVOKESTATIC, RH_HELP, "validFluids", "(Lcom/nred/nuclearcraft/recipe/IRecipeHandler;L" + RECIPE_MAP + ";)Ljava/util/List;", false);
            // not List.copyOf: the list has a null for every fluid output
            mBuild.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/Collections", "unmodifiableList", "(Ljava/util/List;)Ljava/util/List;", false);
            mBuild.visitVarInsn(Opcodes.ASTORE, 3);
            mBuild.visitVarInsn(Opcodes.ALOAD, 0);
            mBuild.visitInsn(Opcodes.ICONST_2);
            mBuild.visitTypeInsn(Opcodes.ANEWARRAY, "java/lang/Object");
            mBuild.visitInsn(Opcodes.DUP);
            mBuild.visitInsn(Opcodes.ICONST_0);
            mBuild.visitVarInsn(Opcodes.ALOAD, 1);
            mBuild.visitInsn(Opcodes.AASTORE);
            mBuild.visitInsn(Opcodes.DUP);
            mBuild.visitInsn(Opcodes.ICONST_1);
            mBuild.visitVarInsn(Opcodes.ALOAD, 3);
            mBuild.visitInsn(Opcodes.AASTORE);
            mBuild.visitFieldInsn(Opcodes.PUTFIELD, BRH, "oalgo$validFluidsPair", "[Ljava/lang/Object;");
            mBuild.visitVarInsn(Opcodes.ALOAD, 3);
            mBuild.visitInsn(Opcodes.ARETURN);
        }
        cn.methods.add(mBuild);

        // Replace getValidFluids(RecipeMap) body with lock-free read
        origGet.instructions.clear();
        origGet.tryCatchBlocks.clear();
        if (origGet.localVariables != null) origGet.localVariables.clear();
        {
            Label notNull = new Label();
            Label miss = new Label();
            origGet.visitVarInsn(Opcodes.ALOAD, 1);
            origGet.visitJumpInsn(Opcodes.IFNONNULL, notNull);
            origGet.visitFieldInsn(Opcodes.GETSTATIC, RECIPE_MAP, "EMPTY", "L" + RECIPE_MAP + ";");
            origGet.visitVarInsn(Opcodes.ASTORE, 1);
            origGet.visitLabel(notNull);
            origGet.visitFrame(Opcodes.F_NEW, 2, new Object[] { BRH, RECIPE_MAP }, 0, new Object[0]);
            origGet.visitVarInsn(Opcodes.ALOAD, 0);
            origGet.visitFieldInsn(Opcodes.GETFIELD, BRH, "oalgo$validFluidsPair", "[Ljava/lang/Object;");
            origGet.visitVarInsn(Opcodes.ASTORE, 2);
            origGet.visitVarInsn(Opcodes.ALOAD, 2);
            origGet.visitJumpInsn(Opcodes.IFNULL, miss);
            origGet.visitVarInsn(Opcodes.ALOAD, 2);
            origGet.visitInsn(Opcodes.ICONST_0);
            origGet.visitInsn(Opcodes.AALOAD);
            origGet.visitVarInsn(Opcodes.ALOAD, 1);
            origGet.visitJumpInsn(Opcodes.IF_ACMPNE, miss);
            origGet.visitVarInsn(Opcodes.ALOAD, 2);
            origGet.visitInsn(Opcodes.ICONST_1);
            origGet.visitInsn(Opcodes.AALOAD);
            origGet.visitTypeInsn(Opcodes.CHECKCAST, "java/util/List");
            origGet.visitInsn(Opcodes.ARETURN);
            origGet.visitLabel(miss);
            origGet.visitFrame(Opcodes.F_NEW, 3, new Object[] { BRH, RECIPE_MAP, "[Ljava/lang/Object;" }, 0, new Object[0]);
            origGet.visitVarInsn(Opcodes.ALOAD, 0);
            origGet.visitVarInsn(Opcodes.ALOAD, 1);
            origGet.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BRH, "oalgo$buildValidFluids", "(L" + RECIPE_MAP + ";)Ljava/util/List;", false);
            origGet.visitInsn(Opcodes.ARETURN);
        }
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // rh | dimenv | reh | arh | brh
        Path in = Path.of(args[1]);
        Path out = Path.of(args[2]);
        byte[] data = Files.readAllBytes(in);
        ClassNode cn = readClass(data);
        boolean changed = switch (mode) {
            case "rh" -> {
                boolean c = patchRadiationHandler(cn);
                if (c) addGetChunkNowHelper(cn);
                yield c;
            }
            case "dimenv" -> patchDimensionEnvironment(cn);
            case "reh" -> patchRadiationEnvironmentHandler(cn);
            case "arh" -> patchAbstractRecipeHandler(cn);
            case "brh" -> patchBasicRecipeHandler(cn);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        };
        if (!changed) {
            System.out.println("ALREADY_PATCHED:" + mode);
            System.exit(10);
        }
        byte[] patched = writeAndVerify(cn);
        Files.write(out, patched);
        System.out.println("PATCHED:" + mode + " " + data.length + "->" + patched.length);
    }
}
"""

PATCH_TARGETS = [
    ("rh", "com/nred/nuclearcraft/radiation/RadiationHandler.class"),
    ("dimenv", "com/nred/nuclearcraft/radiation/environment/RadiationEnvironmentHandler$DimensionEnvironment.class"),
    ("reh", "com/nred/nuclearcraft/radiation/environment/RadiationEnvironmentHandler.class"),
    ("arh", "com/nred/nuclearcraft/handler/AbstractRecipeHandler.class"),
    ("brh", "com/nred/nuclearcraft/handler/BasicRecipeHandler.class"),
]


def resolve_jar(target: Path | None, mods_dir: Path | None) -> Path:
    if target is not None:
        if target.is_file():
            return target
        if target.is_dir():
            return target / TARGET_JAR
    if mods_dir is not None:
        return mods_dir / TARGET_JAR
    local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    return local / "OalgoCraft" / "_client" / "game" / "mods" / TARGET_JAR


def check_jar(jar_path: Path) -> bool:
    """Return True if all patches are already applied."""
    with zipfile.ZipFile(jar_path, "r") as z:
        rh = z.read("com/nred/nuclearcraft/radiation/RadiationHandler.class")
        de = z.read("com/nred/nuclearcraft/radiation/environment/RadiationEnvironmentHandler$DimensionEnvironment.class")
        reh = z.read("com/nred/nuclearcraft/radiation/environment/RadiationEnvironmentHandler.class")
        arh = z.read("com/nred/nuclearcraft/handler/AbstractRecipeHandler.class")
        brh = z.read("com/nred/nuclearcraft/handler/BasicRecipeHandler.class")
    return (
        b"oalgo$chunkRings" in rh
        and b"oalgo$radsSnaps" in rh
        and b"oalgo$isPlayerImmune" in rh
        and b"oalgo$tilePositions" in de
        and b"oalgo$removeTileIndexed" in reh
        and b"oalgo$cachePair" in arh
        and b"oalgo$validFluidsPair" in brh
    )


def apply_jar(jar_path: Path, asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    replacements: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="patch_opt_nc_") as td:
        tdir = Path(td)
        src = tdir / "PatchOptNc.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            sys.stderr.write(f"javac failed:\n{c.stdout}\n{c.stderr}\n")
            return 2
        cp = asm_cp + os.pathsep + str(tdir)
        with zipfile.ZipFile(jar_path, "r") as z:
            for mode, entry in PATCH_TARGETS:
                if entry not in z.namelist():
                    sys.stderr.write(f"Missing entry {entry} in {jar_path.name}\n")
                    return 2
                in_f = tdir / f"{mode}.in.class"
                out_f = tdir / f"{mode}.out.class"
                in_f.write_bytes(z.read(entry))
                r = subprocess.run([java, "-cp", cp, "PatchOptNc", mode, str(in_f), str(out_f)], capture_output=True, text=True)
                if r.returncode == 10:
                    print(r.stdout.strip())
                    continue
                if r.returncode != 0:
                    sys.stderr.write(f"PatchOptNc({mode}) failed:\n{r.stdout}\n{r.stderr}\n")
                    return 2
                print(r.stdout.strip())
                replacements[entry] = out_f.read_bytes()

        if not replacements:
            print(f"ALREADY_PATCHED: {jar_path}")
            return 0

        tmp_jar = jar_path.with_name(jar_path.name + ".oalgo.tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.external_attr = info.external_attr
                    oi.internal_attr = info.internal_attr
                    oi.create_system = info.create_system
                    oi.comment = info.comment
                    oi.extra = info.extra
                    oi.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(oi, data)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink(missing_ok=True)
    print(f"APPLIED: {jar_path} ({len(replacements)} classes updated)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OW2 ASM optimization patcher for nuclearcraftneohaul-26.4.jar")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched")
    g.add_argument("--apply", action="store_true", help="Apply patches atomically")
    ap.add_argument("--mods", type=Path, help="Mods directory containing nuclearcraftneohaul-26.4.jar")
    ap.add_argument("--asm-dir", type=str, default=None, help="Optional folder containing OW2 ASM 9 jars")
    ap.add_argument("target", nargs="?", type=Path, default=None, help="Optional jar or directory path")
    args = ap.parse_args(argv)

    jar_path = resolve_jar(args.target, args.mods)
    if not jar_path.is_file():
        sys.stderr.write(f"Jar not found: {jar_path}\n")
        return 2
    try:
        if args.check:
            ok = check_jar(jar_path)
            print(("PATCHED: " if ok else "UNPATCHED: ") + str(jar_path))
            return 0 if ok else 1
        return apply_jar(jar_path, args.asm_dir)
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
