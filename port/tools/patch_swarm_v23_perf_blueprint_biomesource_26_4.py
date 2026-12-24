#!/usr/bin/env python3
"""
v23 Worldgen Speed Optimization patcher for Abnormals-Suite-26.4.jar (Blueprint, MC 26.4).

Eliminates per-biome-lookup allocations and redundant deep equality checks in the #1 Phase 3
hotspot (`#2690` asus-rog JFR: `ModdedBiomeSource.getSlice` = 1,764 samples / 25.1% of Phase 3):

1. `com.teamabnormals.blueprint.common.world.modification.ModdedBiomeSource.getSlice(...)`:
   - Root cause: Allocates a fresh `new Pair[slices.length]` array and calls `System.arraycopy(...)`
     on EVERY single biome sample (millions of times during `generateRingPositions` and chunk
     generation), and calls `originalSource.createResolver(sampler)` on fallback.
   - Fix: For `slices.length <= 64` (100% of packs), replaces the per-call array clone with a
     stack-local `long excludedMask` bitmask (zero heap allocation, zero `System.arraycopy`,
     100% identical weighted selection & retry semantics) and delegates fallback resolution to
     `ScopedDensityFunctionContext.getOriginalBiome(...)` (cached resolver).

2. `com.teamabnormals.blueprint.core.util.BiomeUtil$ScopedDensityFunctionContext`:
   - `reset(Climate$Sampler, int, int, int)`: Adds `oalgo$lastRawSampler` identity fast-path
     (`this.oalgo$lastRawSampler == sampler && this.optimizedSampler != null`) that skips all 6
     deep `DensitySampler$Bound.equals(...)` checks on every biome lookup while still resetting
     all 6 `SinglePointCacheDensitySampler` coordinates and clearing `originalBiome`/`targetPoint`.
   - `getOriginalBiome(int, int, int, BiomeSource)`: Caches `(oalgo$lastOrigSource,
     oalgo$lastOrigSampler) -> oalgo$cachedOrigResolver` on the thread-local context, eliminating
     millions of `originalSource.createResolver(optimizedSampler)` lambda allocations.

Preserves prior `#442` (`--target blueprint`) and `v21_zero_warn_track2_nbt_blueprint` patches.
Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit F_FULL FrameNodes only
(never COMPUTE_FRAMES), verified with ASM BasicVerifier before writing.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, ZIP_STORED JiJ.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TARGET_JAR = "Abnormals-Suite-26.4.jar"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchBlueprintBiomeSource {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String MBS_CLASS =
            "com/teamabnormals/blueprint/common/world/modification/ModdedBiomeSource.class";
    private static final String MBS_OWNER =
            "com/teamabnormals/blueprint/common/world/modification/ModdedBiomeSource";
    private static final String PRC_OWNER =
            "com/teamabnormals/blueprint/common/world/modification/ModdedBiomeSource$PositionalRandomCache";
    private static final String SLICE_OWNER =
            "com/teamabnormals/blueprint/common/world/modification/ModdedBiomeSlice";
    private static final String PROVIDER_IF =
            "com/teamabnormals/blueprint/core/util/BiomeUtil$ModdedBiomeProvider";
    private static final String SDFC_CLASS =
            "com/teamabnormals/blueprint/core/util/BiomeUtil$ScopedDensityFunctionContext.class";
    private static final String SDFC_OWNER =
            "com/teamabnormals/blueprint/core/util/BiomeUtil$ScopedDensityFunctionContext";
    private static final String SPCDS_OWNER =
            "com/teamabnormals/blueprint/core/registry/BlueprintDensityFunctions$SinglePointCacheDensitySampler";
    private static final String SAMPLER = "net/minecraft/world/level/biome/Climate$Sampler";
    private static final String BIOME_SOURCE = "net/minecraft/world/level/biome/BiomeSource";
    private static final String RESOLVER = "net/minecraft/world/level/biome/NoiseBiomeResolver";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String PAIR = "com/mojang/datafixers/util/Pair";

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/")
                && (u.endsWith(".SF") || u.endsWith(".DSA") || u.endsWith(".RSA") || u.endsWith(".EC"));
    }

    private static void verifyClass(byte[] bytecode) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytecode).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                        "BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes);
        return bytes;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    // ==================== 1. ModdedBiomeSource.getSlice ====================
    private static byte[] patchModdedBiomeSource(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        String desc = "(IIIL" + SAMPLER + ";Z)Ljava/lang/Object;";
        MethodNode orig = findMethod(cn, "getSlice", desc);
        if (orig == null) {
            throw new IllegalStateException("Missing ModdedBiomeSource.getSlice");
        }
        MethodNode slow = findMethod(cn, "oalgo$getSliceSlow", desc);
        if (slow != null) {
            return null;
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: ModdedBiomeSource.getSlice allocates Pair[] per lookup");
        }

        // Keep original as oalgo$getSliceSlow for >64 slices edge case
        String sig = orig.signature;
        orig.name = "oalgo$getSliceSlow";

        // Build zero-alloc bitmask fast-path getSlice(int x, int y, int z, Climate$Sampler sampler, boolean returnBiome)
        // Locals:
        //   0: this (ModdedBiomeSource)
        //   1: int x
        //   2: int y
        //   3: int z
        //   4: Climate$Sampler sampler
        //   5: boolean returnBiome
        //   6: Pair[] slices
        //   7: int totalWeight
        //   8: PositionalRandomCache prc
        //   9..10: long rand
        //  11: ScopedDensityFunctionContext ctx
        //  12: int targetWeight
        //  13: int i
        //  14..15: long excludedMask
        //  16: Pair pair
        //  17: ModdedBiomeSlice slice
        //  18: Holder biome
        MethodNode fast = new MethodNode(Opcodes.ACC_PRIVATE, "getSlice", desc, sig, null);
        InsnList il = fast.instructions;

        LabelNode lFastPath = new LabelNode();
        LabelNode lLoopHead = new LabelNode();
        LabelNode lNextIter = new LabelNode();
        LabelNode lReturnName = new LabelNode();
        LabelNode lFallback = new LabelNode();
        LabelNode lRetNull = new LabelNode();

        // Pair[] slices = this.slices;
        // if (slices.length > 64) return this.oalgo$getSliceSlow(x, y, z, sampler, returnBiome);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MBS_OWNER, "slices", "[L" + PAIR + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lFastPath));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MBS_OWNER, "oalgo$getSliceSlow", desc, false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lFastPath);
        il.add(new FrameNode(Opcodes.F_FULL, 7,
                new Object[]{MBS_OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                        SAMPLER, Opcodes.INTEGER, "[L" + PAIR + ";"},
                0, new Object[]{}));

        // int totalWeight = this.totalWeight;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MBS_OWNER, "totalWeight", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        // PositionalRandomCache prc = (PositionalRandomCache) this.positionalRandomCache.get();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MBS_OWNER, "positionalRandomCache", "Ljava/lang/ThreadLocal;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PRC_OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // long rand = prc.getRandom(this, x, z);
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PRC_OWNER, "getRandom",
                "(L" + MBS_OWNER + ";II)J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 9));

        // ScopedDensityFunctionContext ctx = prc.context;
        // ctx.reset(sampler, x, y, z);
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, PRC_OWNER, "context", "L" + SDFC_OWNER + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SDFC_OWNER, "reset",
                "(L" + SAMPLER + ";III)V", false));

        // if (totalWeight <= 0) goto lFallback;
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFLE, lFallback));

        // int targetWeight = Math.floorMod(rand, totalWeight);
        il.add(new VarInsnNode(Opcodes.LLOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "floorMod", "(JI)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));

        // int i = 0; long excludedMask = 0L;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new VarInsnNode(Opcodes.LSTORE, 14));

        // while (i < slices.length)
        il.add(lLoopHead);
        il.add(new FrameNode(Opcodes.F_FULL, 14,
                new Object[]{MBS_OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                        SAMPLER, Opcodes.INTEGER, "[L" + PAIR + ";", Opcodes.INTEGER,
                        PRC_OWNER, Opcodes.LONG, SDFC_OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG},
                0, new Object[]{}));

        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFallback));

        // if ((excludedMask & (1L << i)) != 0L) goto lNextIter;
        il.add(new VarInsnNode(Opcodes.LLOAD, 14));
        il.add(new InsnNode(Opcodes.LCONST_1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new InsnNode(Opcodes.LSHL));
        il.add(new InsnNode(Opcodes.LAND));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNextIter));

        // Pair pair = slices[i];
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 16));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNextIter));

        // ModdedBiomeSlice slice = (ModdedBiomeSlice) pair.getSecond();
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAIR, "getSecond", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLICE_OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 17));

        // targetWeight -= slice.weight(); if (targetWeight >= 0) goto lNextIter;
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLICE_OWNER, "weight", "()I", false));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new JumpInsnNode(Opcodes.IFGE, lNextIter));

        // Holder biome = slice.provider().getNoiseBiome(x, y, z, ctx, this.originalSource, this.biomes);
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLICE_OWNER, "provider", "()L" + PROVIDER_IF + ";", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MBS_OWNER, "originalSource", "L" + BIOME_SOURCE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MBS_OWNER, "biomes", "Lnet/minecraft/core/Registry;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PROVIDER_IF, "getNoiseBiome",
                "(IIIL" + SDFC_OWNER + ";L" + BIOME_SOURCE + ";Lnet/minecraft/core/Registry;)L" + HOLDER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));

        // if (biome.value() == this.originalSourceMarker) { exclude i, reduce totalWeight, retry }
        LabelNode lFound = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MBS_OWNER, "originalSourceMarker",
                "Lnet/minecraft/world/level/biome/Biome;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFound));

        // excludedMask |= (1L << i);
        il.add(new VarInsnNode(Opcodes.LLOAD, 14));
        il.add(new InsnNode(Opcodes.LCONST_1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new InsnNode(Opcodes.LSHL));
        il.add(new InsnNode(Opcodes.LOR));
        il.add(new VarInsnNode(Opcodes.LSTORE, 14));

        // totalWeight -= slice.weight(); if (totalWeight <= 0) goto lFallback;
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLICE_OWNER, "weight", "()I", false));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new JumpInsnNode(Opcodes.IFLE, lFallback));

        // targetWeight = Math.floorMod(rand, totalWeight); i = 0; goto lLoopHead;
        il.add(new VarInsnNode(Opcodes.LLOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "floorMod", "(JI)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoopHead));

        // Found! return returnBiome ? biome : pair.getFirst();
        il.add(lFound);
        il.add(new FrameNode(Opcodes.F_FULL, 17,
                new Object[]{MBS_OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                        SAMPLER, Opcodes.INTEGER, "[L" + PAIR + ";", Opcodes.INTEGER,
                        PRC_OWNER, Opcodes.LONG, SDFC_OWNER, Opcodes.INTEGER, Opcodes.INTEGER,
                        Opcodes.LONG, PAIR, SLICE_OWNER, HOLDER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lReturnName));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lReturnName);
        il.add(new FrameNode(Opcodes.F_FULL, 17,
                new Object[]{MBS_OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                        SAMPLER, Opcodes.INTEGER, "[L" + PAIR + ";", Opcodes.INTEGER,
                        PRC_OWNER, Opcodes.LONG, SDFC_OWNER, Opcodes.INTEGER, Opcodes.INTEGER,
                        Opcodes.LONG, PAIR, SLICE_OWNER, HOLDER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAIR, "getFirst", "()Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Next iteration: i++
        il.add(lNextIter);
        il.add(new FrameNode(Opcodes.F_FULL, 14,
                new Object[]{MBS_OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                        SAMPLER, Opcodes.INTEGER, "[L" + PAIR + ";", Opcodes.INTEGER,
                        PRC_OWNER, Opcodes.LONG, SDFC_OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG},
                0, new Object[]{}));
        il.add(new IincInsnNode(13, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoopHead));

        // Fallback: return returnBiome ? ctx.getOriginalBiome(x, y, z, this.originalSource) : null;
        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
                new Object[]{MBS_OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                        SAMPLER, Opcodes.INTEGER, "[L" + PAIR + ";", Opcodes.INTEGER,
                        PRC_OWNER, Opcodes.LONG, SDFC_OWNER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MBS_OWNER, "originalSource", "L" + BIOME_SOURCE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SDFC_OWNER, "getOriginalBiome",
                "(IIIL" + BIOME_SOURCE + ";)L" + HOLDER + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRetNull);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
                new Object[]{MBS_OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                        SAMPLER, Opcodes.INTEGER, "[L" + PAIR + ";", Opcodes.INTEGER,
                        PRC_OWNER, Opcodes.LONG, SDFC_OWNER},
                0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(fast);
        return writeAndVerify(cn);
    }

    // ==================== 2. ScopedDensityFunctionContext ====================
    private static byte[] patchScopedContext(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        String resetDesc = "(L" + SAMPLER + ";III)V";
        String getOrigDesc = "(IIIL" + BIOME_SOURCE + ";)L" + HOLDER + ";";
        MethodNode reset = findMethod(cn, "reset", resetDesc);
        MethodNode getOrig = findMethod(cn, "getOriginalBiome", getOrigDesc);
        if (reset == null || getOrig == null) {
            throw new IllegalStateException("Missing ScopedDensityFunctionContext.reset or getOriginalBiome");
        }
        if (hasField(cn, "oalgo$lastRawSampler") && hasField(cn, "oalgo$cachedOrigResolver")) {
            return null;
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: ScopedDensityFunctionContext lacks sampler/resolver fast-path");
        }

        // Add fields
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$lastRawSampler", "L" + SAMPLER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$lastOrigSource", "L" + BIOME_SOURCE + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$lastOrigSampler", "L" + SAMPLER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$cachedOrigResolver", "L" + RESOLVER + ";", null, null));

        // 2a. Rename reset -> oalgo$resetSlow and wrap with identity fast-path
        reset.name = "oalgo$resetSlow";
        MethodNode fastReset = new MethodNode(Opcodes.ACC_PUBLIC, "reset", resetDesc, null, null);
        InsnList fr = fastReset.instructions;
        LabelNode lSlow = new LabelNode();

        // if (this.oalgo$lastRawSampler != sampler || this.optimizedSampler == null) goto lSlow;
        fr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fr.add(new FieldInsnNode(Opcodes.GETFIELD, SDFC_OWNER, "oalgo$lastRawSampler", "L" + SAMPLER + ";"));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lSlow));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fr.add(new FieldInsnNode(Opcodes.GETFIELD, SDFC_OWNER, "optimizedSampler", "L" + SAMPLER + ";"));
        fr.add(new JumpInsnNode(Opcodes.IFNULL, lSlow));

        // Fast path: int bx = QuartPos.toBlock(x), by = QuartPos.toBlock(y), bz = QuartPos.toBlock(z);
        fr.add(new VarInsnNode(Opcodes.ILOAD, 2));
        fr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I", false));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 5));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 3));
        fr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I", false));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 6));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 4));
        fr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I", false));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 7));

        for (String fn : new String[]{"temperature", "humidity", "continentalness", "erosion", "depth", "weirdness"}) {
            fr.add(new VarInsnNode(Opcodes.ALOAD, 0));
            fr.add(new FieldInsnNode(Opcodes.GETFIELD, SDFC_OWNER, fn, "L" + SPCDS_OWNER + ";"));
            fr.add(new VarInsnNode(Opcodes.ILOAD, 5));
            fr.add(new VarInsnNode(Opcodes.ILOAD, 6));
            fr.add(new VarInsnNode(Opcodes.ILOAD, 7));
            fr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPCDS_OWNER, "reset", "(III)V", false));
        }

        // this.originalBiome = null; this.targetPoint = null; this.blockX = bx; this.blockY = by; this.blockZ = bz;
        fr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fr.add(new InsnNode(Opcodes.ACONST_NULL));
        fr.add(new FieldInsnNode(Opcodes.PUTFIELD, SDFC_OWNER, "originalBiome", "L" + HOLDER + ";"));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fr.add(new InsnNode(Opcodes.ACONST_NULL));
        fr.add(new FieldInsnNode(Opcodes.PUTFIELD, SDFC_OWNER, "targetPoint", "Lnet/minecraft/world/level/biome/Climate$TargetPoint;"));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 5));
        fr.add(new FieldInsnNode(Opcodes.PUTFIELD, SDFC_OWNER, "blockX", "I"));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 6));
        fr.add(new FieldInsnNode(Opcodes.PUTFIELD, SDFC_OWNER, "blockY", "I"));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 7));
        fr.add(new FieldInsnNode(Opcodes.PUTFIELD, SDFC_OWNER, "blockZ", "I"));
        fr.add(new InsnNode(Opcodes.RETURN));

        // Slow path: call oalgo$resetSlow and record oalgo$lastRawSampler = sampler
        fr.add(lSlow);
        fr.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{SDFC_OWNER, SAMPLER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[]{}));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 2));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 3));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 4));
        fr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SDFC_OWNER, "oalgo$resetSlow", resetDesc, false));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new FieldInsnNode(Opcodes.PUTFIELD, SDFC_OWNER, "oalgo$lastRawSampler", "L" + SAMPLER + ";"));
        fr.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(fastReset);

        // 2b. Replace getOriginalBiome with cached resolver lookup
        getOrig.instructions.clear();
        getOrig.tryCatchBlocks.clear();
        getOrig.localVariables = null;
        InsnList go = getOrig.instructions;
        LabelNode lCompute = new LabelNode();
        LabelNode lRebuildResolver = new LabelNode();
        LabelNode lHaveResolver = new LabelNode();

        // if (this.originalBiome != null) return this.originalBiome;
        go.add(new VarInsnNode(Opcodes.ALOAD, 0));
        go.add(new FieldInsnNode(Opcodes.GETFIELD, SDFC_OWNER, "originalBiome", "L" + HOLDER + ";"));
        go.add(new JumpInsnNode(Opcodes.IFNULL, lCompute));
        go.add(new VarInsnNode(Opcodes.ALOAD, 0));
        go.add(new FieldInsnNode(Opcodes.GETFIELD, SDFC_OWNER, "originalBiome", "L" + HOLDER + ";"));
        go.add(new InsnNode(Opcodes.ARETURN));

        go.add(lCompute);
        go.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{SDFC_OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BIOME_SOURCE},
                0, new Object[]{}));
        // NoiseBiomeResolver res = this.oalgo$cachedOrigResolver;
        // if (res == null || this.oalgo$lastOrigSource != src || this.oalgo$lastOrigSampler != this.optimizedSampler) rebuild
        go.add(new VarInsnNode(Opcodes.ALOAD, 0));
        go.add(new FieldInsnNode(Opcodes.GETFIELD, SDFC_OWNER, "oalgo$cachedOrigResolver", "L" + RESOLVER + ";"));
        go.add(new VarInsnNode(Opcodes.ASTORE, 5));
        go.add(new VarInsnNode(Opcodes.ALOAD, 5));
        go.add(new JumpInsnNode(Opcodes.IFNULL, lRebuildResolver));
        go.add(new VarInsnNode(Opcodes.ALOAD, 0));
        go.add(new FieldInsnNode(Opcodes.GETFIELD, SDFC_OWNER, "oalgo$lastOrigSource", "L" + BIOME_SOURCE + ";"));
        go.add(new VarInsnNode(Opcodes.ALOAD, 4));
        go.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRebuildResolver));
        go.add(new VarInsnNode(Opcodes.ALOAD, 0));
        go.add(new FieldInsnNode(Opcodes.GETFIELD, SDFC_OWNER, "oalgo$lastOrigSampler", "L" + SAMPLER + ";"));
        go.add(new VarInsnNode(Opcodes.ALOAD, 0));
        go.add(new FieldInsnNode(Opcodes.GETFIELD, SDFC_OWNER, "optimizedSampler", "L" + SAMPLER + ";"));
        go.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lHaveResolver));

        go.add(lRebuildResolver);
        go.add(new FrameNode(Opcodes.F_FULL, 6,
                new Object[]{SDFC_OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BIOME_SOURCE, RESOLVER},
                0, new Object[]{}));
        go.add(new VarInsnNode(Opcodes.ALOAD, 4));
        go.add(new VarInsnNode(Opcodes.ALOAD, 0));
        go.add(new FieldInsnNode(Opcodes.GETFIELD, SDFC_OWNER, "optimizedSampler", "L" + SAMPLER + ";"));
        go.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BIOME_SOURCE, "createResolver",
                "(L" + SAMPLER + ";)L" + RESOLVER + ";", false));
        go.add(new VarInsnNode(Opcodes.ASTORE, 5));
        go.add(new VarInsnNode(Opcodes.ALOAD, 0));
        go.add(new VarInsnNode(Opcodes.ALOAD, 4));
        go.add(new FieldInsnNode(Opcodes.PUTFIELD, SDFC_OWNER, "oalgo$lastOrigSource", "L" + BIOME_SOURCE + ";"));
        go.add(new VarInsnNode(Opcodes.ALOAD, 0));
        go.add(new VarInsnNode(Opcodes.ALOAD, 0));
        go.add(new FieldInsnNode(Opcodes.GETFIELD, SDFC_OWNER, "optimizedSampler", "L" + SAMPLER + ";"));
        go.add(new FieldInsnNode(Opcodes.PUTFIELD, SDFC_OWNER, "oalgo$lastOrigSampler", "L" + SAMPLER + ";"));
        go.add(new VarInsnNode(Opcodes.ALOAD, 0));
        go.add(new VarInsnNode(Opcodes.ALOAD, 5));
        go.add(new FieldInsnNode(Opcodes.PUTFIELD, SDFC_OWNER, "oalgo$cachedOrigResolver", "L" + RESOLVER + ";"));

        go.add(lHaveResolver);
        go.add(new FrameNode(Opcodes.F_FULL, 6,
                new Object[]{SDFC_OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BIOME_SOURCE, RESOLVER},
                0, new Object[]{}));
        go.add(new VarInsnNode(Opcodes.ALOAD, 5));
        go.add(new VarInsnNode(Opcodes.ILOAD, 1));
        go.add(new VarInsnNode(Opcodes.ILOAD, 2));
        go.add(new VarInsnNode(Opcodes.ILOAD, 3));
        go.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RESOLVER, "getNoiseBiome", "(III)L" + HOLDER + ";", true));
        go.add(new InsnNode(Opcodes.DUP));
        go.add(new VarInsnNode(Opcodes.ALOAD, 0));
        go.add(new InsnNode(Opcodes.SWAP));
        go.add(new FieldInsnNode(Opcodes.PUTFIELD, SDFC_OWNER, "originalBiome", "L" + HOLDER + ";"));
        go.add(new InsnNode(Opcodes.ARETURN));

        return writeAndVerify(cn);
    }

    private static void rewriteJarDeterministic(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        TreeMap<String, byte[]> entries = new TreeMap<>();
        HashMap<String, Boolean> storedFlags = new HashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (ze.isDirectory() || isSigEntry(name)) continue;
                byte[] payload = replacements.containsKey(name)
                        ? replacements.get(name)
                        : readAll(zf.getInputStream(ze));
                entries.put(name, payload);
                boolean isStored = ze.getMethod() == ZipEntry.STORED
                        || (name.startsWith("META-INF/jarjar/") && name.endsWith(".jar"));
                storedFlags.put(name, isStored);
            }
        }

        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_bp_bs_", ".jar");
        try {
            try (ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                for (Map.Entry<String, byte[]> e : entries.entrySet()) {
                    String name = e.getKey();
                    byte[] payload = e.getValue();
                    ZipEntry outE = new ZipEntry(name);
                    outE.setTime(FIXED_ZIP_TIME);
                    if (Boolean.TRUE.equals(storedFlags.get(name))) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(payload.length);
                        outE.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        outE.setCrc(crc.getValue());
                    } else {
                        outE.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outE);
                    if (payload.length > 0) zout.write(payload);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchBlueprintBiomeSource <check|apply> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jarPath = Path.of(args[1]);

        byte[] rawMbs, rawSdfc;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze1 = zf.getEntry(MBS_CLASS);
            ZipEntry ze2 = zf.getEntry(SDFC_CLASS);
            if (ze1 == null || ze2 == null) {
                System.err.println("ERROR: Missing ModdedBiomeSource or ScopedDensityFunctionContext in " + jarPath);
                System.exit(2);
                return;
            }
            try (InputStream is = zf.getInputStream(ze1)) { rawMbs = readAll(is); }
            try (InputStream is = zf.getInputStream(ze2)) { rawSdfc = readAll(is); }
        }

        byte[] pMbs, pSdfc;
        try {
            pMbs = patchModdedBiomeSource(rawMbs, checkOnly);
            pSdfc = patchScopedContext(rawSdfc, checkOnly);
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [blueprint-biomesource]: " + ex.getMessage());
            System.exit(checkOnly && ex.getMessage() != null && ex.getMessage().startsWith("UNPATCHED:") ? 1 : 2);
            return;
        }

        if (pMbs == null && pSdfc == null) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + jarPath.getFileName());
            return;
        }

        Map<String, byte[]> replacements = new HashMap<>();
        if (pMbs != null) replacements.put(MBS_CLASS, pMbs);
        if (pSdfc != null) replacements.put(SDFC_CLASS, pSdfc);
        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + jarPath.getFileName() + " (" + replacements.size() + " classes)");
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    cands = [Path(asm_dir)] if asm_dir else [Path(d) for d in DEFAULT_ASM_DIRS]
    prefixes = ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9.")
    for d in cands:
        if d.is_dir():
            jars = sorted(d.rglob("*.jar"))
            by_prefix: dict[str, Path] = {}
            for j in jars:
                if "-sources" in j.name or "-javadoc" in j.name:
                    continue
                for pfx in prefixes:
                    if j.name.startswith(pfx):
                        by_prefix[pfx] = j
            if all(pfx in by_prefix for pfx in ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")):
                return list(by_prefix.values())
    raise FileNotFoundError("OW2 ASM 9.x jars not found; pass --asm-dir")


def find_java_tools() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for base in (
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.10.7-hotspot\bin"),
    ):
        if (base / "javac.exe").is_file() and (base / "java.exe").is_file():
            return str(base / "javac.exe"), str(base / "java.exe")
    raise FileNotFoundError("JDK javac/java not found")


def resolve_jar(path_arg: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JAR
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="v23 worldgen speed patcher: zero-alloc ModdedBiomeSource.getSlice + ScopedDensityFunctionContext fast-path."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or Abnormals-Suite-26.4.jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or Abnormals-Suite-26.4.jar to verify.")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    try:
        jar_path = resolve_jar(args.apply or args.check)
    except FileNotFoundError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2

    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="v23_bp_bs_") as td:
        src = Path(td) / "PatchBlueprintBiomeSource.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run(
            [java, "-cp", td + os.pathsep + cp, "PatchBlueprintBiomeSource", mode, str(jar_path)],
            capture_output=True,
        )
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
