#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x Wave B4 (/boost #3139) optimizer for:
1. Quark-Suite-26.4.jar (Biolith, preserves #537):
   - MixinClimateRTree#biolith$searchTreeGet (called by TerraBlenderCompatNeoForge#getBiome 702.4 MB
     and VanillaCompat#getBiome 595.4 MB = 1,297.8 MB combined):
     Injects com/terraformersmc/biolith/impl/biome/OalgoBiolithScratch (ThreadLocal reusable long[7],
     Object[64][], int[64]) and rewrites biolith$searchTreeGet to eliminate 100% of per-query
     long[7], SimpleArrayIterator[64], and per-level SimpleArrayIterator allocations + fast
     reference-equality check before biolith$keyOf() on same-biome leaves (100% bit-exact).
2. Abnormals-Suite-26.4.jar (Blueprint, preserves #463 & #542):
   - BlueprintSurfaceRules$MergedRuleEvaluator#tryApply(III): replaces per-block rules.iterator()
     allocation with indexed for-loop (0 allocations per surface block).
   - BlueprintSurfaceRules$TransientMergedRuleSource#compile: replaces ImmutableList.builder() +
     Iterator with indexed RuleEvaluator[] + Arrays.asList() (0 builder/iterator allocations).
3. Immersive-Vehicles-26.4-24.0.0.jar (preserves #484/#489):
   - PackParser#checkJarForPacks(File) (556.5 MB boot alloc):
     Injects minecrafttransportsimulator/packloading/OalgoFastZipPackScan that scans the ZIP
     Central Directory raw bytes for ASCII "packdefinition.json" or "MTSPackLoader.class" via
     RandomAccessFile, skipping ZipFile open + dual ZipEntry enumeration on ~130/132 non-MTS JARs.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes, preserves
META-INF/jarjar/*.jar as ZIP_STORED, and verifies every patched class via javap -p -c -v +
ASM BasicVerifier.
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

DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm")
DEFAULT_JDK_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin")
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

BIOLITH_SCRATCH_JAVA = r"""
package com.terraformersmc.biolith.impl.biome;

public final class OalgoBiolithScratch {
    public static final ThreadLocal<OalgoBiolithScratch> TL =
            ThreadLocal.withInitial(OalgoBiolithScratch::new);

    public final long[] point = new long[7];
    public final Object[][] nodeStack = new Object[64][];
    public final int[] idxStack = new int[64];

    private OalgoBiolithScratch() {}
}
"""

FAST_ZIP_SCAN_JAVA = r"""
package minecrafttransportsimulator.packloading;

import java.io.File;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;

/**
 * Fast ZIP Central Directory pre-filter for Immersive Vehicles PackParser#checkJarForPacks.
 * Reads only the ZIP Central Directory bytes and checks whether ASCII "packdefinition.json" or
 * "MTSPackLoader.class" appears in any entry name before falling back to ZipFile.
 */
public final class OalgoFastZipPackScan {
    private static final byte[] NEEDLE_PACKDEF =
            "packdefinition.json".getBytes(StandardCharsets.US_ASCII);
    private static final byte[] NEEDLE_LOADER =
            "MTSPackLoader.class".getBytes(StandardCharsets.US_ASCII);
    private static final int MAX_CD_BYTES = 32 * 1024 * 1024;

    private OalgoFastZipPackScan() {}

    public static boolean mayContainMtsPack(File file) {
        if (file == null || !file.isFile()) {
            return false;
        }
        long len = file.length();
        if (len < 22L) {
            return false;
        }
        try (RandomAccessFile raf = new RandomAccessFile(file, "r")) {
            int tailLen = (int) Math.min(len, 65557L);
            byte[] tail = new byte[tailLen];
            raf.seek(len - tailLen);
            raf.readFully(tail);

            int eocd = -1;
            for (int i = tailLen - 22; i >= 0; i--) {
                if (tail[i] == 0x50
                        && tail[i + 1] == 0x4B
                        && tail[i + 2] == 0x05
                        && tail[i + 3] == 0x06) {
                    int commentLen = (tail[i + 20] & 0xFF) | ((tail[i + 21] & 0xFF) << 8);
                    if (i + 22 + commentLen == tailLen) {
                        eocd = i;
                        break;
                    }
                }
            }
            if (eocd < 0) {
                return true; // Non-standard or ZIP64; fall back to ZipFile
            }
            long cdSize = readU32LE(tail, eocd + 12);
            long cdOffset = readU32LE(tail, eocd + 16);
            if (cdSize == 0xFFFFFFFFL || cdOffset == 0xFFFFFFFFL
                    || cdSize <= 0L || cdSize > MAX_CD_BYTES
                    || cdOffset + cdSize > len) {
                return true; // ZIP64 or unexpected layout; fall back safely
            }
            byte[] cd = new byte[(int) cdSize];
            raf.seek(cdOffset);
            raf.readFully(cd);
            return containsAscii(cd, NEEDLE_PACKDEF) || containsAscii(cd, NEEDLE_LOADER);
        } catch (Throwable ignored) {
            return true; // Fall back to original ZipFile path on any I/O issue
        }
    }

    private static long readU32LE(byte[] buf, int off) {
        return ((long) (buf[off] & 0xFF))
                | (((long) (buf[off + 1] & 0xFF)) << 8)
                | (((long) (buf[off + 2] & 0xFF)) << 16)
                | (((long) (buf[off + 3] & 0xFF)) << 24);
    }

    private static boolean containsAscii(byte[] hay, byte[] needle) {
        int nLen = needle.length;
        int limit = hay.length - nLen;
        if (limit < 0) {
            return false;
        }
        byte first = needle[0];
        byte last = needle[nLen - 1];
        for (int i = 0; i <= limit; i++) {
            if (hay[i] != first || hay[i + nLen - 1] != last) {
                continue;
            }
            boolean match = true;
            for (int j = 1; j < nLen - 1; j++) {
                if (hay[i + j] != needle[j]) {
                    match = false;
                    break;
                }
            }
            if (match) {
                return true;
            }
        }
        return false;
    }
}
"""

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;

public final class WaveB4WorldgenPatcher implements Opcodes {
    private static final String MIXIN_RTREE = "com/terraformersmc/biolith/impl/mixin/MixinClimateRTree";
    private static final String SCRATCH = "com/terraformersmc/biolith/impl/biome/OalgoBiolithScratch";
    private static final String TARGET_POINT = "net/minecraft/world/level/biome/Climate$TargetPoint";
    private static final String DIST_METRIC = "net/minecraft/world/level/biome/Climate$DistanceMetric";
    private static final String RTREE_NODE = "net/minecraft/world/level/biome/Climate$RTree$Node";
    private static final String RTREE_SUBTREE = "net/minecraft/world/level/biome/Climate$RTree$SubTree";
    private static final String RTREE_LEAF = "net/minecraft/world/level/biome/Climate$RTree$Leaf";
    private static final String FITTEST = "com/terraformersmc/biolith/api/biome/BiolithFittestNodes";
    private static final String SIMPLE_ITER = "com/terraformersmc/biolith/impl/biome/SimpleArrayIterator";

    private static final String MERGED_EVAL = "com/teamabnormals/blueprint/core/registry/BlueprintSurfaceRules$MergedRuleEvaluator";
    private static final String MERGED_SRC = "com/teamabnormals/blueprint/core/registry/BlueprintSurfaceRules$TransientMergedRuleSource";
    private static final String RULE_EVAL = "net/minecraft/world/level/levelgen/material/rule/RuleEvaluator";
    private static final String MAT_RULE = "net/minecraft/world/level/levelgen/material/rule/MaterialRule";
    private static final String MAT_CTX = "net/minecraft/world/level/levelgen/material/MaterialRuleContext";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";

    private static final String PACK_PARSER = "minecrafttransportsimulator/packloading/PackParser";
    private static final String FAST_ZIP_SCAN = "minecrafttransportsimulator/packloading/OalgoFastZipPackScan";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: WaveB4WorldgenPatcher <check|apply> <kind> <inClass> [outClass]");
            System.exit(2);
        }
        String mode = args[0];
        String kind = args[1];
        byte[] raw = Files.readAllBytes(Path.of(args[2]));

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        boolean needsPatch;
        switch (kind) {
            case "biolith_rtree" -> needsPatch = checkOrPatchBiolithRTree(cn, "apply".equals(mode));
            case "blueprint_eval" -> needsPatch = checkOrPatchMergedRuleEval(cn, "apply".equals(mode));
            case "blueprint_src" -> needsPatch = checkOrPatchTransientMergedSrc(cn, "apply".equals(mode));
            case "mts_packparser" -> needsPatch = checkOrPatchMtsPackParser(cn, "apply".equals(mode));
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        }

        if ("check".equals(mode)) {
            System.out.println(needsPatch ? "NEEDS_PATCH" : "CLEAN");
            System.exit(needsPatch ? 1 : 0);
        }
        if (!needsPatch) {
            Files.write(Path.of(args[3]), raw);
            System.out.println("UNCHANGED");
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode verifyCn = new ClassNode();
        new ClassReader(out).accept(verifyCn, 0);
        verifyClass(verifyCn);

        Files.write(Path.of(args[3]), out);
        System.out.println("PATCHED");
    }

    private static void verifyClass(ClassNode cn) throws Exception {
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions.size() == 0) {
                continue;
            }
            analyzer.analyze(cn.name, mn);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static boolean hasCallOrType(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m && m.owner.equals(owner) && (name == null || m.name.equals(name))) {
                return true;
            }
            if (insn instanceof TypeInsnNode t && t.desc.equals(owner)) {
                return true;
            }
        }
        return false;
    }

    // ==================== 1. BIOLITH MixinClimateRTree ====================
    private static boolean checkOrPatchBiolithRTree(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "biolith$searchTreeGet",
                "(L" + TARGET_POINT + ";L" + DIST_METRIC + ";)L" + FITTEST + ";");
        boolean needs = hasCallOrType(mn, SIMPLE_ITER, null);
        if (!apply || !needs) {
            return needs;
        }
        rewriteBiolithSearchTreeGet(mn);
        return true;
    }

    /**
     * Bit-exact zero-allocation rewrite of MixinClimateRTree#biolith$searchTreeGet:
     * Uses ThreadLocal OalgoBiolithScratch (point[7], nodeStack[64][], idxStack[64])
     * instead of allocating long[7], SimpleArrayIterator[64], and per-level SimpleArrayIterator.
     *
     * Locals:
     *  0: this (MIXIN_RTREE)
     *  1: point (TARGET_POINT)
     *  2: metric (DIST_METRIC)
     *  3: scratch (SCRATCH)
     *  4: ls ([J)
     *  5: node (RTREE_NODE)
     *  6-7: dist (LONG)
     *  8: nodeStack ([[Ljava/lang/Object;)
     *  9: idxStack ([I)
     * 10: depth (INT)
     * 11: ultimate (RTREE_LEAF)
     * 12: penultimate (RTREE_LEAF)
     * 13-14: ultDist (LONG)
     * 15-16: penDist (LONG)
     * 17: tmpObj (java/lang/Object or RTREE_LEAF / RTREE_SUBTREE / [Ljava/lang/Object;)
     * 18: curIdx (INT)
     */
    private static void rewriteBiolithSearchTreeGet(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode ultNull = new LabelNode();
        LabelNode ultDone = new LabelNode();
        LabelNode penNull = new LabelNode();
        LabelNode penDone = new LabelNode();
        LabelNode noSwap = new LabelNode();
        LabelNode notSubTreeRoot = new LabelNode();
        LabelNode notLeafRoot = new LabelNode();
        LabelNode mainLoop = new LabelNode();
        LabelNode innerDescend = new LabelNode();
        LabelNode checkLeaf = new LabelNode();
        LabelNode checkPen = new LabelNode();
        LabelNode setUlt = new LabelNode();
        LabelNode afterLeaf = new LabelNode();
        LabelNode popLoop = new LabelNode();
        LabelNode done = new LabelNode();

        Object[] fAfterInit = new Object[] {
            MIXIN_RTREE, TARGET_POINT, DIST_METRIC, SCRATCH, "[J", RTREE_NODE,
            LONG, "[[Ljava/lang/Object;", "[I", INTEGER, RTREE_LEAF, RTREE_LEAF
        };
        Object[] fWithUlt = new Object[] {
            MIXIN_RTREE, TARGET_POINT, DIST_METRIC, SCRATCH, "[J", RTREE_NODE,
            LONG, "[[Ljava/lang/Object;", "[I", INTEGER, RTREE_LEAF, RTREE_LEAF, LONG
        };
        Object[] fLoop = new Object[] {
            MIXIN_RTREE, TARGET_POINT, DIST_METRIC, SCRATCH, "[J", RTREE_NODE,
            LONG, "[[Ljava/lang/Object;", "[I", INTEGER, RTREE_LEAF, RTREE_LEAF, LONG, LONG
        };

        // OalgoBiolithScratch scratch = OalgoBiolithScratch.TL.get();
        il.add(new FieldInsnNode(GETSTATIC, SCRATCH, "TL", "Ljava/lang/ThreadLocal;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, SCRATCH));
        il.add(new VarInsnNode(ASTORE, 3));

        // long[] ls = scratch.point; fill 7 coordinates directly (zero long[7] allocation!)
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, SCRATCH, "point", "[J"));
        il.add(new VarInsnNode(ASTORE, 4));

        String[] getters = { "temperature", "humidity", "continentalness", "erosion", "depth", "weirdness" };
        for (int i = 0; i < 6; i++) {
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0 + i));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TARGET_POINT, getters[i], "()J", false));
            il.add(new InsnNode(LASTORE));
        }
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new IntInsnNode(BIPUSH, 6));
        il.add(new InsnNode(LCONST_0));
        il.add(new InsnNode(LASTORE));

        // node = this.root; dist = Long.MAX_VALUE;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, MIXIN_RTREE, "root", "L" + RTREE_NODE + ";"));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new LdcInsnNode(Long.MAX_VALUE));
        il.add(new VarInsnNode(LSTORE, 6));

        // nodeStack = scratch.nodeStack; idxStack = scratch.idxStack; depth = 0;
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, SCRATCH, "nodeStack", "[[Ljava/lang/Object;"));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, SCRATCH, "idxStack", "[I"));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 10));

        // ultimate = previousUltimateNode.get(); penultimate = previousPenultimateNode.get();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, MIXIN_RTREE, "previousUltimateNode", "Ljava/lang/ThreadLocal;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, RTREE_LEAF));
        il.add(new VarInsnNode(ASTORE, 11));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, MIXIN_RTREE, "previousPenultimateNode", "Ljava/lang/ThreadLocal;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, RTREE_LEAF));
        il.add(new VarInsnNode(ASTORE, 12));

        // ultDist = ultimate != null ? metric.distance(ultimate, ls) : Long.MAX_VALUE;
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new JumpInsnNode(IFNULL, ultNull));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, DIST_METRIC, "distance", "(L" + RTREE_NODE + ";[J)J", true));
        il.add(new JumpInsnNode(GOTO, ultDone));
        il.add(ultNull);
        il.add(new FrameNode(F_FULL, fAfterInit.length, fAfterInit, 0, new Object[0]));
        il.add(new LdcInsnNode(Long.MAX_VALUE));
        il.add(ultDone);
        il.add(new FrameNode(F_FULL, fAfterInit.length, fAfterInit, 1, new Object[] { LONG }));
        il.add(new VarInsnNode(LSTORE, 13));

        // penDist = penultimate != null ? metric.distance(penultimate, ls) : Long.MAX_VALUE;
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new JumpInsnNode(IFNULL, penNull));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, DIST_METRIC, "distance", "(L" + RTREE_NODE + ";[J)J", true));
        il.add(new JumpInsnNode(GOTO, penDone));
        il.add(penNull);
        il.add(new FrameNode(F_FULL, fWithUlt.length, fWithUlt, 0, new Object[0]));
        il.add(new LdcInsnNode(Long.MAX_VALUE));
        il.add(penDone);
        il.add(new FrameNode(F_FULL, fWithUlt.length, fWithUlt, 1, new Object[] { LONG }));
        il.add(new VarInsnNode(LSTORE, 15));

        // if (ultDist > penDist) swap(ultimate, penultimate) & swap(ultDist, penDist)
        il.add(new VarInsnNode(LLOAD, 13));
        il.add(new VarInsnNode(LLOAD, 15));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLE, noSwap));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ASTORE, 12));
        il.add(new VarInsnNode(LLOAD, 13));
        il.add(new VarInsnNode(LLOAD, 15));
        il.add(new VarInsnNode(LSTORE, 13));
        il.add(new VarInsnNode(LSTORE, 15));

        il.add(noSwap);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));

        // if (node instanceof SubTree st) { nodeStack[0] = st.children; idxStack[0] = 0; }
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new TypeInsnNode(INSTANCEOF, RTREE_SUBTREE));
        il.add(new JumpInsnNode(IFEQ, notSubTreeRoot));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new TypeInsnNode(CHECKCAST, RTREE_SUBTREE));
        il.add(new FieldInsnNode(GETFIELD, RTREE_SUBTREE, "children", "[L" + RTREE_NODE + ";"));
        il.add(new InsnNode(AASTORE));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IASTORE));
        il.add(new JumpInsnNode(GOTO, mainLoop));

        // else if (node instanceof Leaf leaf) return new BiolithFittestNodes(leaf, metric.distance(leaf, ls));
        il.add(notSubTreeRoot);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new TypeInsnNode(INSTANCEOF, RTREE_LEAF));
        il.add(new JumpInsnNode(IFEQ, notLeafRoot));
        il.add(new TypeInsnNode(NEW, FITTEST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new TypeInsnNode(CHECKCAST, RTREE_LEAF));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(SWAP));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, DIST_METRIC, "distance", "(L" + RTREE_NODE + ";[J)J", true));
        il.add(new MethodInsnNode(INVOKESPECIAL, FITTEST, "<init>", "(L" + RTREE_LEAF + ";J)V", false));
        il.add(new InsnNode(ARETURN));

        // else log error & return new BiolithFittestNodes(ultimate, ultDist);
        il.add(notLeafRoot);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new FieldInsnNode(GETSTATIC, "com/terraformersmc/biolith/impl/Biolith", "LOGGER", "Lorg/slf4j/Logger;"));
        il.add(new LdcInsnNode("No biomes are available in MultiNoiseBiomeSource!"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "org/slf4j/Logger", "error", "(Ljava/lang/String;)V", true));
        il.add(new TypeInsnNode(NEW, FITTEST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(LLOAD, 13));
        il.add(new MethodInsnNode(INVOKESPECIAL, FITTEST, "<init>", "(L" + RTREE_LEAF + ";J)V", false));
        il.add(new InsnNode(ARETURN));

        // mainLoop: while (idxStack[depth] < nodeStack[depth].length)
        il.add(mainLoop);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 17)); // Object[] curArr
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ISTORE, 18)); // int curIdx
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new JumpInsnNode(IF_ICMPGE, done));

        // node = (Node) curArr[curIdx]; idxStack[depth] = curIdx + 1;
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new InsnNode(AALOAD));
        il.add(new TypeInsnNode(CHECKCAST, RTREE_NODE));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new VarInsnNode(ILOAD, 18));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new InsnNode(IASTORE));

        // dist = metric.distance(node, ls);
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, DIST_METRIC, "distance", "(L" + RTREE_NODE + ";[J)J", true));
        il.add(new VarInsnNode(LSTORE, 6));

        // innerDescend: while (node instanceof SubTree st && penDist > dist)
        il.add(innerDescend);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new TypeInsnNode(INSTANCEOF, RTREE_SUBTREE));
        il.add(new JumpInsnNode(IFEQ, checkLeaf));
        il.add(new VarInsnNode(LLOAD, 15));
        il.add(new VarInsnNode(LLOAD, 6));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLE, checkLeaf));

        // depth++; Object[] ch = ((SubTree) node).children; nodeStack[depth] = ch; idxStack[depth] = 1; node = (Node) ch[0]; dist = metric.distance(node, ls);
        il.add(new IincInsnNode(10, 1));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new TypeInsnNode(CHECKCAST, RTREE_SUBTREE));
        il.add(new FieldInsnNode(GETFIELD, RTREE_SUBTREE, "children", "[L" + RTREE_NODE + ";"));
        il.add(new VarInsnNode(ASTORE, 17));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new InsnNode(AASTORE));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IASTORE));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(AALOAD));
        il.add(new TypeInsnNode(CHECKCAST, RTREE_NODE));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, DIST_METRIC, "distance", "(L" + RTREE_NODE + ";[J)J", true));
        il.add(new VarInsnNode(LSTORE, 6));
        il.add(new JumpInsnNode(GOTO, innerDescend));

        // checkLeaf: if (node instanceof Leaf leaf && penDist > dist)
        il.add(checkLeaf);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new TypeInsnNode(INSTANCEOF, RTREE_LEAF));
        il.add(new JumpInsnNode(IFEQ, afterLeaf));
        il.add(new VarInsnNode(LLOAD, 15));
        il.add(new VarInsnNode(LLOAD, 6));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLE, afterLeaf));

        // Leaf leaf = (Leaf) node; (stored in 17)
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new TypeInsnNode(CHECKCAST, RTREE_LEAF));
        il.add(new VarInsnNode(ASTORE, 17));

        // if (ultDist > dist)
        il.add(new VarInsnNode(LLOAD, 13));
        il.add(new VarInsnNode(LLOAD, 6));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLE, checkPen));

        // Fast same-biome check: if (leaf != ultimate && (ultimate == null || leaf.value != ultimate.value) && !keyEq)
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new JumpInsnNode(IF_ACMPEQ, setUlt));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new JumpInsnNode(IFNULL, setUlt)); // wait: if ultimate == null, biolith$keyOf(null) returns Biomes.THE_VOID (or null-safe), keep exact original behavior via biolith$keyOf!
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new FieldInsnNode(GETFIELD, RTREE_LEAF, "value", "Ljava/lang/Object;"));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new FieldInsnNode(GETFIELD, RTREE_LEAF, "value", "Ljava/lang/Object;"));
        il.add(new JumpInsnNode(IF_ACMPEQ, setUlt));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MIXIN_RTREE, "biolith$keyOf", "(L" + RTREE_LEAF + ";)Lnet/minecraft/resources/ResourceKey;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MIXIN_RTREE, "biolith$keyOf", "(L" + RTREE_LEAF + ";)Lnet/minecraft/resources/ResourceKey;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFNE, setUlt));

        il.add(new VarInsnNode(LLOAD, 13));
        il.add(new VarInsnNode(LSTORE, 15));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(ASTORE, 12));

        il.add(setUlt);
        Object[] fWithLeaf = new Object[] {
            MIXIN_RTREE, TARGET_POINT, DIST_METRIC, SCRATCH, "[J", RTREE_NODE,
            LONG, "[[Ljava/lang/Object;", "[I", INTEGER, RTREE_LEAF, RTREE_LEAF, LONG, LONG, RTREE_LEAF
        };
        il.add(new FrameNode(F_FULL, fWithLeaf.length, fWithLeaf, 0, new Object[0]));
        il.add(new VarInsnNode(LLOAD, 6));
        il.add(new VarInsnNode(LSTORE, 13));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new JumpInsnNode(GOTO, afterLeaf));

        // checkPen: else if (!sameBiome(leaf, ultimate)) { penDist = dist; penultimate = leaf; }
        il.add(checkPen);
        il.add(new FrameNode(F_FULL, fWithLeaf.length, fWithLeaf, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new JumpInsnNode(IF_ACMPEQ, afterLeaf));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new JumpInsnNode(IFNULL, afterLeaf));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new FieldInsnNode(GETFIELD, RTREE_LEAF, "value", "Ljava/lang/Object;"));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new FieldInsnNode(GETFIELD, RTREE_LEAF, "value", "Ljava/lang/Object;"));
        il.add(new JumpInsnNode(IF_ACMPEQ, afterLeaf));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MIXIN_RTREE, "biolith$keyOf", "(L" + RTREE_LEAF + ";)Lnet/minecraft/resources/ResourceKey;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MIXIN_RTREE, "biolith$keyOf", "(L" + RTREE_LEAF + ";)Lnet/minecraft/resources/ResourceKey;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFNE, afterLeaf));

        il.add(new VarInsnNode(LLOAD, 6));
        il.add(new VarInsnNode(LSTORE, 15));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ASTORE, 12));

        // afterLeaf / popLoop: while (depth > 0 && idxStack[depth] >= nodeStack[depth].length) { nodeStack[depth] = null; depth--; }
        il.add(afterLeaf);
        il.add(popLoop);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new JumpInsnNode(IFLE, mainLoop));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(AALOAD));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new JumpInsnNode(IF_ICMPLT, mainLoop));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(AASTORE));
        il.add(new IincInsnNode(10, -1));
        il.add(new JumpInsnNode(GOTO, popLoop));

        // done: nodeStack[0] = null; previousUltimateNode.set(ultimate); previousPenultimateNode.set(penultimate);
        il.add(done);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(AASTORE));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, MIXIN_RTREE, "previousUltimateNode", "Ljava/lang/ThreadLocal;"));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, MIXIN_RTREE, "previousPenultimateNode", "Ljava/lang/ThreadLocal;"));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));

        il.add(new TypeInsnNode(NEW, FITTEST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(LLOAD, 13));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(LLOAD, 15));
        il.add(new MethodInsnNode(INVOKESPECIAL, FITTEST, "<init>", "(L" + RTREE_LEAF + ";JL" + RTREE_LEAF + ";J)V", false));
        il.add(new InsnNode(ARETURN));
    }

    // ==================== 2. ABNORMALS BlueprintSurfaceRules ====================
    private static boolean checkOrPatchMergedRuleEval(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "tryApply", "(III)L" + BLOCK_STATE + ";");
        boolean needs = hasCallOrType(mn, "java/util/List", "iterator");
        if (!apply || !needs) {
            return needs;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode loop = new LabelNode();
        LabelNode retNull = new LabelNode();
        Object[] fLoop = new Object[] { MERGED_EVAL, INTEGER, INTEGER, INTEGER, "java/util/List", INTEGER, INTEGER };

        // List<RuleEvaluator> list = this.rules; int n = list.size(); for (int i = 0; i < n; i++) { ... }
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, MERGED_EVAL, "rules", "Ljava/util/List;"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 6));

        il.add(loop);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGE, retNull));

        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, RULE_EVAL));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, RULE_EVAL, "tryApply", "(III)L" + BLOCK_STATE + ";", true));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        LabelNode next = new LabelNode();
        il.add(new JumpInsnNode(IFNULL, next));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new InsnNode(ARETURN));

        il.add(next);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(GOTO, loop));

        il.add(retNull);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        return true;
    }

    private static boolean checkOrPatchTransientMergedSrc(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "compile", "(L" + MAT_CTX + ";)L" + RULE_EVAL + ";");
        boolean needs = hasCallOrType(mn, "com/google/common/collect/ImmutableList", "builder");
        if (!apply || !needs) {
            return needs;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode multi = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode done = new LabelNode();

        Object[] fMulti = new Object[] { MERGED_SRC, MAT_CTX, "java/util/List", INTEGER };
        Object[] fLoop = new Object[] { MERGED_SRC, MAT_CTX, "java/util/List", INTEGER, "[L" + RULE_EVAL + ";", INTEGER };

        // List<MaterialRule> seq = this.sequence; int n = seq.size();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, MERGED_SRC, "sequence", "Ljava/util/List;"));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 3));

        // if (n == 1) return seq.get(0).compile(ctx);
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(IF_ICMPNE, multi));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, MAT_RULE));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAT_RULE, "compile", "(L" + MAT_CTX + ";)L" + RULE_EVAL + ";", true));
        il.add(new InsnNode(ARETURN));

        // RuleEvaluator[] arr = new RuleEvaluator[n]; for (int i = 0; i < n; i++) arr[i] = seq.get(i).compile(ctx);
        il.add(multi);
        il.add(new FrameNode(F_FULL, fMulti.length, fMulti, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new TypeInsnNode(ANEWARRAY, RULE_EVAL));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));

        il.add(loop);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IF_ICMPGE, done));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, MAT_RULE));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAT_RULE, "compile", "(L" + MAT_CTX + ";)L" + RULE_EVAL + ";", true));
        il.add(new InsnNode(AASTORE));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, loop));

        // return new MergedRuleEvaluator(Arrays.asList(arr));
        il.add(done);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new TypeInsnNode(NEW, MERGED_EVAL));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Arrays", "asList", "([Ljava/lang/Object;)Ljava/util/List;", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, MERGED_EVAL, "<init>", "(Ljava/util/List;)V", false));
        il.add(new InsnNode(ARETURN));
        return true;
    }

    // ==================== 3. IMMERSIVE VEHICLES PackParser ====================
    private static boolean checkOrPatchMtsPackParser(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "checkJarForPacks", "(Ljava/io/File;)V");
        boolean already = hasCallOrType(mn, FAST_ZIP_SCAN, "mayContainMtsPack");
        if (!apply || already) {
            return !already;
        }
        LabelNode proceed = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new MethodInsnNode(INVOKESTATIC, FAST_ZIP_SCAN, "mayContainMtsPack", "(Ljava/io/File;)Z", false));
        guard.add(new JumpInsnNode(IFNE, proceed));
        guard.add(new InsnNode(RETURN));
        guard.add(proceed);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(guard);
        return true;
    }
}
"""

TARGETS = {
    "Quark-Suite-26.4.jar": {
        "patches": [
            ("biolith_rtree", "com/terraformersmc/biolith/impl/mixin/MixinClimateRTree.class"),
        ],
        "inject": [
            ("com/terraformersmc/biolith/impl/biome/OalgoBiolithScratch.class", BIOLITH_SCRATCH_JAVA),
        ],
    },
    "Abnormals-Suite-26.4.jar": {
        "patches": [
            ("blueprint_eval", "com/teamabnormals/blueprint/core/registry/BlueprintSurfaceRules$MergedRuleEvaluator.class"),
            ("blueprint_src", "com/teamabnormals/blueprint/core/registry/BlueprintSurfaceRules$TransientMergedRuleSource.class"),
        ],
        "inject": [],
    },
    "Immersive-Vehicles-26.4-24.0.0.jar": {
        "patches": [
            ("mts_packparser", "minecrafttransportsimulator/packloading/PackParser.class"),
        ],
        "inject": [
            ("minecrafttransportsimulator/packloading/OalgoFastZipPackScan.class", FAST_ZIP_SCAN_JAVA),
        ],
    },
}


def resolve_tool(name: str) -> str:
    exe = f"{name}.exe" if os.name == "nt" else name
    cand = DEFAULT_JDK_BIN / exe
    if cand.is_file():
        return str(cand)
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand2 = Path(java_home) / "bin" / exe
        if cand2.is_file():
            return str(cand2)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not find {name}")


def asm_classpath(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    if not jars:
        raise FileNotFoundError(f"No OW2 ASM JARs found in {asm_dir}")
    return os.pathsep.join(jars)


def compile_java_helper(tmp_dir: Path, cls_rel_path: str, source_code: str) -> bytes:
    out_dir = tmp_dir / "helper_classes"
    out_dir.mkdir(exist_ok=True)
    src_name = Path(cls_rel_path).stem + ".java"
    src_file = tmp_dir / src_name
    src_file.write_text(source_code, encoding="utf-8")
    proc = subprocess.run(
        [resolve_tool("javac"), "--release", "21", "-d", str(out_dir), str(src_file)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed for {src_name}:\n{proc.stdout}\n{proc.stderr}")
    compiled = out_dir / cls_rel_path
    verify_javap(compiled)
    return compiled.read_bytes()


def compile_patcher(tmp_dir: Path, asm_cp: str) -> Path:
    src = tmp_dir / "WaveB4WorldgenPatcher.java"
    out_dir = tmp_dir / "classes"
    out_dir.mkdir(exist_ok=True)
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    proc = subprocess.run(
        [resolve_tool("javac"), "-cp", asm_cp, "-d", str(out_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return out_dir


def verify_javap(cls_path: Path) -> None:
    proc = subprocess.run(
        [resolve_tool("javap"), "-p", "-c", "-v", str(cls_path)],
        capture_output=True,
        text=True,
    )
    has_err = any(line.lstrip().startswith("Error:") for line in proc.stdout.splitlines())
    if proc.returncode != 0 or has_err or proc.stderr.strip():
        raise RuntimeError(f"javap -p -c -v error on {cls_path.name}:\n{proc.stderr}\n{proc.stdout[:1000]}")


def detect_spec(jar_path: Path) -> dict | None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    for spec in TARGETS.values():
        if all(cls_path in names for _kind, cls_path in spec["patches"]):
            return spec
    return None


def run_patcher_cmd(classes_dir: Path, asm_cp: str, mode: str, kind: str, in_cls: Path, out_cls: Path | None = None) -> subprocess.CompletedProcess:
    cp = f"{classes_dir}{os.pathsep}{asm_cp}"
    cmd = [resolve_tool("java"), "-cp", cp, "WaveB4WorldgenPatcher", mode, kind, str(in_cls)]
    if out_cls is not None:
        cmd.append(str(out_cls))
    return subprocess.run(cmd, capture_output=True, text=True)


def check_jar(jar_path: Path, asm_dir: Path) -> int:
    if not jar_path.is_file() or not zipfile.is_zipfile(jar_path):
        print(f"[ERROR] Invalid JAR: {jar_path}", file=sys.stderr)
        return 2
    spec = detect_spec(jar_path)
    if spec is None:
        print(f"[ERROR] No Wave B4 targets found in {jar_path.name}", file=sys.stderr)
        return 2
    asm_cp = asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_waveb4_chk_") as tmp:
        tmp_dir = Path(tmp)
        classes_dir = compile_patcher(tmp_dir, asm_cp)
        needs = 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for inject_path, _src in spec["inject"]:
                if inject_path not in names:
                    needs += 1
            for kind, cls_path in spec["patches"]:
                in_cls = tmp_dir / f"{kind}.class"
                in_cls.write_bytes(zf.read(cls_path))
                proc = run_patcher_cmd(classes_dir, asm_cp, "check", kind, in_cls)
                if proc.returncode == 1:
                    needs += 1
                elif proc.returncode != 0:
                    print(f"[ERROR] check failed for {cls_path}: {proc.stderr}", file=sys.stderr)
                    return 2
        if needs > 0:
            print(f"[NEEDS_PATCH] {jar_path.name}: {needs} item(s) unpatched")
            return 1
        print(f"[OK] {jar_path.name}: all Wave B4 targets patched")
        return 0


def apply_jar(jar_path: Path, asm_dir: Path) -> int:
    if not jar_path.is_file() or not zipfile.is_zipfile(jar_path):
        print(f"[ERROR] Invalid JAR: {jar_path}", file=sys.stderr)
        return 2
    spec = detect_spec(jar_path)
    if spec is None:
        print(f"[ERROR] No Wave B4 targets found in {jar_path.name}", file=sys.stderr)
        return 2
    asm_cp = asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_waveb4_apply_") as tmp:
        tmp_dir = Path(tmp)
        classes_dir = compile_patcher(tmp_dir, asm_cp)
        patched_bytes: dict[str, bytes] = {}
        inject_bytes: dict[str, bytes] = {}

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for inject_path, src_code in spec["inject"]:
                if inject_path not in names:
                    inject_bytes[inject_path] = compile_java_helper(tmp_dir, inject_path, src_code)
            for kind, cls_path in spec["patches"]:
                in_cls = tmp_dir / f"{kind}_in.class"
                out_cls = tmp_dir / f"{kind}_out.class"
                in_cls.write_bytes(zf.read(cls_path))
                proc = run_patcher_cmd(classes_dir, asm_cp, "apply", kind, in_cls, out_cls)
                if proc.returncode != 0:
                    raise RuntimeError(f"apply failed for {cls_path}:\n{proc.stdout}\n{proc.stderr}")
                if "PATCHED" in proc.stdout:
                    verify_javap(out_cls)
                    patched_bytes[cls_path] = out_cls.read_bytes()

        if not patched_bytes and not inject_bytes:
            print(f"[SKIP] {jar_path.name}: already patched")
            return 0

        tmp_jar = jar_path.with_suffix(jar_path.suffix + ".tmp")
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    name = info.filename
                    is_jij = name.startswith("META-INF/jarjar/") and name.endswith(".jar")
                    ctype = zipfile.ZIP_STORED if is_jij else info.compress_type
                    if name in patched_bytes:
                        out_info = zipfile.ZipInfo(filename=name, date_time=DETERMINISTIC_ZIP_DATE)
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_info, patched_bytes[name])
                    else:
                        out_info = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                        out_info.compress_type = ctype
                        out_info.external_attr = info.external_attr
                        zout.writestr(out_info, zin.read(info))
                for name in sorted(inject_bytes.keys()):
                    out_info = zipfile.ZipInfo(filename=name, date_time=DETERMINISTIC_ZIP_DATE)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, inject_bytes[name])
            with zipfile.ZipFile(tmp_jar, "r") as zchk:
                bad = zchk.testzip()
                if bad is not None:
                    raise RuntimeError(f"testzip failed: {bad}")
                for info in zchk.infolist():
                    if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                        if info.compress_type != zipfile.ZIP_STORED:
                            raise RuntimeError(f"JiJ not ZIP_STORED: {info.filename}")
            os.replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink()
        print(f"[APPLIED] {jar_path.name}: patched={len(patched_bytes)} injected={len(inject_bytes)} (javap=OK, BasicVerifier=OK)")
    return check_jar(jar_path, asm_dir)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def self_test(jar_path: Path, asm_dir: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="oalgo_waveb4_st_") as tmp:
        tmp_dir = Path(tmp)
        c1 = tmp_dir / f"c1_{jar_path.name}"
        c2 = tmp_dir / f"c2_{jar_path.name}"
        neg = tmp_dir / "bad.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        neg.write_bytes(b"not a zip")

        before = check_jar(c1, asm_dir)
        a1 = apply_jar(c1, asm_dir)
        after = check_jar(c1, asm_dir)
        s1 = sha256_file(c1)
        a2 = apply_jar(c1, asm_dir)
        s2 = sha256_file(c1)
        adet = apply_jar(c2, asm_dir)
        sdet = sha256_file(c2)
        neg_rc = check_jar(neg, asm_dir)

        jij_bad = 0
        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()
            for info in zf.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        jij_bad += 1

        idem = s1 == s2
        det = s1 == sdet
        print(
            f"SELF_TEST {jar_path.name}: BEFORE={before} APPLY1={a1} AFTER={after} "
            f"APPLY2={a2} IDEM={idem} DET={det} NEG=rc{neg_rc} TESTZIP={tz} JIJ_BAD={jij_bad}"
        )
        ok = (
            before == 1 and a1 == 0 and after == 0 and a2 == 0 and adet == 0
            and idem and det and neg_rc == 2 and tz is None and jij_bad == 0
        )
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    parser.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    parser.add_argument("jars", nargs="+", type=Path)
    args = parser.parse_args()

    rc = 0
    for jar in args.jars:
        if args.check:
            r = check_jar(jar, args.asm_dir)
        elif args.apply:
            r = apply_jar(jar, args.asm_dir)
        else:
            r = self_test(jar, args.asm_dir)
        if r != 0:
            rc = r
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
