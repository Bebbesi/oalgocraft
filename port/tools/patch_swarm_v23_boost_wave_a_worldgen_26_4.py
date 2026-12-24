#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x Wave A (/boost #3121) optimizer for:
1. AlexsCaves-Suite-26.4.jar:
   - VoronoiGenerator#get2(DD): eliminate 9x/call int[2] varargs array + in-loop Vec3 allocations
     (inline 2D prime-XOR hash, track primitive bestCell/bestLocal doubles, materialize final 2 Vec3s once).
   - VoronoiGenerator#get3(DDD): inline 3D prime-XOR hash to eliminate 27x/call int[3] varargs allocations.
2. Draconic-Suite-26.4.jar:
   - ChaosIslandFeature#overrideHeightValue & #overrideBiome: zero-allocation ChunkPos.x()/z() integer
     bounding-box fast-path (|dx| >= 56 or |dz| >= 56 -> immediate return; 0 BlockPos allocations).
   - EntityFilter#test: replace List.parallelStream() (2 sites) with List.stream().
3. ExtremeReactors-Suite-26.4.jar:
   - AbstractMultiblockController#visitAllLoadedParts: replace List.parallelStream() with List.stream()
     to eliminate ForkJoinPool contention on server tick.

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

JAVA_PATCHER_SOURCE = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.ListIterator;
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

public final class WaveAWorldgenPatcher implements Opcodes {
    private static final String VORONOI = "com/github/alexmodguy/alexscaves/server/misc/VoronoiGenerator";
    private static final String VORONOI_INFO = VORONOI + "$VoronoiInfo";
    private static final String VORONOI_DIST = VORONOI + "$DistanceType";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String CHAOS = "com/brandon3055/draconicevolution/world/ChaosIslandFeature";
    private static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    private static final String MATH_HELPER = "codechicken/lib/math/MathHelper";
    private static final String ENTITY_FILTER = "com/brandon3055/brandonscore/lib/entityfilter/EntityFilter";
    private static final String MULTIBLOCK = "it/zerono/mods/zerocore/lib/multiblock/AbstractMultiblockController";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: WaveAWorldgenPatcher <check|apply|verify> <kind> <inClass> [outClass]");
            System.exit(2);
        }
        String mode = args[0];
        String kind = args[1];
        Path inPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if ("verify".equals(mode)) {
            verifyClass(cn);
            System.out.println("VERIFY_OK=" + cn.name);
            return;
        }

        boolean needsPatch;
        switch (kind) {
            case "voronoi" -> needsPatch = checkOrPatchVoronoi(cn, "apply".equals(mode));
            case "chaos" -> needsPatch = checkOrPatchChaos(cn, "apply".equals(mode));
            case "entity_filter" -> needsPatch = checkOrPatchParallelStream(cn, "test", "(Lnet/minecraft/world/entity/Entity;)Z", "apply".equals(mode));
            case "multiblock" -> needsPatch = checkOrPatchParallelStream(cn, "visitAllLoadedParts", "()V", "apply".equals(mode));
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

        // Re-read and run BasicVerifier before writing
        ClassNode checkCn = new ClassNode();
        new ClassReader(out).accept(checkCn, 0);
        verifyClass(checkCn);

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

    private static boolean hasCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m
                    && (owner == null || m.owner.equals(owner))
                    && m.name.equals(name)
                    && (desc == null || m.desc.equals(desc))) {
                return true;
            }
        }
        return false;
    }

    private static boolean checkOrPatchParallelStream(ClassNode cn, String methodName, String desc, boolean apply) {
        MethodNode mn = findMethod(cn, methodName, desc);
        boolean found = hasCall(mn, null, "parallelStream", "()Ljava/util/stream/Stream;");
        if (!apply || !found) {
            return found;
        }
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m
                    && m.name.equals("parallelStream")
                    && m.desc.equals("()Ljava/util/stream/Stream;")) {
                m.name = "stream";
            }
        }
        return true;
    }

    private static boolean checkOrPatchVoronoi(ClassNode cn, boolean apply) {
        MethodNode get2 = findMethod(cn, "get2", "(DD)L" + VORONOI_INFO + ";");
        MethodNode get3 = findMethod(cn, "get3", "(DDD)L" + VORONOI_INFO + ";");
        boolean get2Needs = hasCall(get2, VORONOI, "hash", "(I[I)I");
        boolean get3Needs = hasCall(get3, VORONOI, "hash", "(I[I)I");
        if (!apply || (!get2Needs && !get3Needs)) {
            return get2Needs || get3Needs;
        }
        if (get2Needs) {
            rewriteVoronoiGet2(get2);
        }
        if (get3Needs) {
            inlineVoronoiGet3Hash(get3);
        }
        return true;
    }

    /**
     * Bit-exact rewrite of VoronoiGenerator#get2(double x, double z):
     * - Eliminates 9x/call int[2] varargs allocation by inlining ((seed ^ xPrimed ^ zPrimed) * 668265261)
     * - Eliminates all in-loop Vec3 allocations by tracking bestLocalX/Z and bestCellX/Z as primitive doubles
     *   and materializing the 2 final Vec3 instances once at return.
     *
     * Locals layout:
     *  0: this (VORONOI)
     *  1-2: x (DOUBLE)
     *  3-4: z (DOUBLE)
     *  5: xr (INT)
     *  6: zr (INT)
     *  7-8: distance (DOUBLE)
     *  9-10: distance1 (DOUBLE)
     *  11: closestHash (INT)
     *  12-13: jitter (DOUBLE)
     *  14: xPrimed (INT)
     *  15: zPrimedBase (INT)
     *  16-17: bestLocalX (DOUBLE)
     *  18-19: bestLocalZ (DOUBLE)
     *  20-21: bestCellX (DOUBLE)
     *  22-23: bestCellZ (DOUBLE)
     *  24: xi (INT)
     *  25: zPrimed (INT)
     *  26: zi (INT)
     *  27: seedInt (INT)
     *  28: hash (INT)
     *  29: idx (INT)
     *  30-31: vecX (DOUBLE)
     *  32-33: vecZ (DOUBLE)
     *  34-35: d (DOUBLE)
     */
    private static void rewriteVoronoiGet2(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode outerLoop = new LabelNode();
        LabelNode innerLoop = new LabelNode();
        LabelNode skipUpdate = new LabelNode();
        LabelNode outerNext = new LabelNode();
        LabelNode loopDone = new LabelNode();

        Object[] outerFrame = new Object[] {
            VORONOI, DOUBLE, DOUBLE, INTEGER, INTEGER, DOUBLE, DOUBLE, INTEGER, DOUBLE,
            INTEGER, INTEGER, DOUBLE, DOUBLE, DOUBLE, DOUBLE, INTEGER
        };
        Object[] innerFrame = new Object[] {
            VORONOI, DOUBLE, DOUBLE, INTEGER, INTEGER, DOUBLE, DOUBLE, INTEGER, DOUBLE,
            INTEGER, INTEGER, DOUBLE, DOUBLE, DOUBLE, DOUBLE, INTEGER, INTEGER, INTEGER, INTEGER
        };

        // xr = (int) Math.round(x); zr = (int) Math.round(z);
        il.add(new VarInsnNode(DLOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "round", "(D)J", false));
        il.add(new InsnNode(L2I));
        il.add(new VarInsnNode(ISTORE, 5));

        il.add(new VarInsnNode(DLOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "round", "(D)J", false));
        il.add(new InsnNode(L2I));
        il.add(new VarInsnNode(ISTORE, 6));

        // distance = Float.MAX_VALUE; distance1 = Float.MAX_VALUE; closestHash = 0;
        il.add(new LdcInsnNode(3.4028234663852886E38d));
        il.add(new VarInsnNode(DSTORE, 7));
        il.add(new LdcInsnNode(3.4028234663852886E38d));
        il.add(new VarInsnNode(DSTORE, 9));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 11));

        // jitter = 0.43701595067977905d * this.offsetAmount;
        il.add(new LdcInsnNode(0.43701595067977905d));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, VORONOI, "offsetAmount", "D"));
        il.add(new InsnNode(DMUL));
        il.add(new VarInsnNode(DSTORE, 12));

        // xPrimed = (xr - 1) * 501125321; zPrimedBase = (zr - 1) * 1720413743;
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new LdcInsnNode(501125321));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ISTORE, 14));

        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new LdcInsnNode(1720413743));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ISTORE, 15));

        // bestLocalX = bestCellX = (double) xr; bestLocalZ = bestCellZ = (double) zr;
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(I2D));
        il.add(new InsnNode(DUP2));
        il.add(new VarInsnNode(DSTORE, 16));
        il.add(new VarInsnNode(DSTORE, 20));

        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new InsnNode(I2D));
        il.add(new InsnNode(DUP2));
        il.add(new VarInsnNode(DSTORE, 18));
        il.add(new VarInsnNode(DSTORE, 22));

        // xi = xr - 1;
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 24));

        // outerLoop:
        il.add(outerLoop);
        il.add(new FrameNode(F_FULL, outerFrame.length, outerFrame, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 24));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new JumpInsnNode(IF_ICMPGT, loopDone));

        // zPrimed = zPrimedBase; zi = zr - 1; seedInt = (int) this.seed;
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new VarInsnNode(ISTORE, 25));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 26));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, VORONOI, "seed", "J"));
        il.add(new InsnNode(L2I));
        il.add(new VarInsnNode(ISTORE, 27));

        // innerLoop:
        il.add(innerLoop);
        il.add(new FrameNode(F_FULL, innerFrame.length, innerFrame, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 26));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new JumpInsnNode(IF_ICMPGT, outerNext));

        // hash = ((seedInt ^ xPrimed) ^ zPrimed) * 668265261;
        il.add(new VarInsnNode(ILOAD, 27));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new InsnNode(IXOR));
        il.add(new VarInsnNode(ILOAD, 25));
        il.add(new InsnNode(IXOR));
        il.add(new LdcInsnNode(668265261));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ISTORE, 28));

        // idx = hash & 510;
        il.add(new VarInsnNode(ILOAD, 28));
        il.add(new IntInsnNode(SIPUSH, 510));
        il.add(new InsnNode(IAND));
        il.add(new VarInsnNode(ISTORE, 29));

        // vecX = (xi - x) + RandVecs2D[idx] * jitter;
        il.add(new VarInsnNode(ILOAD, 24));
        il.add(new InsnNode(I2D));
        il.add(new VarInsnNode(DLOAD, 1));
        il.add(new InsnNode(DSUB));
        il.add(new FieldInsnNode(GETSTATIC, VORONOI, "RandVecs2D", "[D"));
        il.add(new VarInsnNode(ILOAD, 29));
        il.add(new InsnNode(DALOAD));
        il.add(new VarInsnNode(DLOAD, 12));
        il.add(new InsnNode(DMUL));
        il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(DSTORE, 30));

        // vecZ = (zi - z) + RandVecs2D[idx | 1] * jitter;
        il.add(new VarInsnNode(ILOAD, 26));
        il.add(new InsnNode(I2D));
        il.add(new VarInsnNode(DLOAD, 3));
        il.add(new InsnNode(DSUB));
        il.add(new FieldInsnNode(GETSTATIC, VORONOI, "RandVecs2D", "[D"));
        il.add(new VarInsnNode(ILOAD, 29));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IOR));
        il.add(new InsnNode(DALOAD));
        il.add(new VarInsnNode(DLOAD, 12));
        il.add(new InsnNode(DMUL));
        il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(DSTORE, 32));

        // d = this.distanceType.getComparisonLength(vecX, 0.0, vecZ);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, VORONOI, "distanceType", "L" + VORONOI_DIST + ";"));
        il.add(new VarInsnNode(DLOAD, 30));
        il.add(new InsnNode(DCONST_0));
        il.add(new VarInsnNode(DLOAD, 32));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, VORONOI_DIST, "getComparisonLength", "(DDD)D", false));
        il.add(new VarInsnNode(DSTORE, 34));

        // if (d < distance) {
        il.add(new VarInsnNode(DLOAD, 34));
        il.add(new VarInsnNode(DLOAD, 7));
        il.add(new InsnNode(DCMPG));
        il.add(new JumpInsnNode(IFGE, skipUpdate));

        // distance1 = distance; distance = d; closestHash = hash;
        il.add(new VarInsnNode(DLOAD, 7));
        il.add(new VarInsnNode(DSTORE, 9));
        il.add(new VarInsnNode(DLOAD, 34));
        il.add(new VarInsnNode(DSTORE, 7));
        il.add(new VarInsnNode(ILOAD, 28));
        il.add(new VarInsnNode(ISTORE, 11));

        // bestLocalX = vecX; bestLocalZ = vecZ;
        il.add(new VarInsnNode(DLOAD, 30));
        il.add(new VarInsnNode(DSTORE, 16));
        il.add(new VarInsnNode(DLOAD, 32));
        il.add(new VarInsnNode(DSTORE, 18));

        // bestCellX = xi + RandVecs2D[idx] * jitter;
        il.add(new VarInsnNode(ILOAD, 24));
        il.add(new InsnNode(I2D));
        il.add(new FieldInsnNode(GETSTATIC, VORONOI, "RandVecs2D", "[D"));
        il.add(new VarInsnNode(ILOAD, 29));
        il.add(new InsnNode(DALOAD));
        il.add(new VarInsnNode(DLOAD, 12));
        il.add(new InsnNode(DMUL));
        il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(DSTORE, 20));

        // bestCellZ = zi + RandVecs2D[idx | 1] * jitter;
        il.add(new VarInsnNode(ILOAD, 26));
        il.add(new InsnNode(I2D));
        il.add(new FieldInsnNode(GETSTATIC, VORONOI, "RandVecs2D", "[D"));
        il.add(new VarInsnNode(ILOAD, 29));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IOR));
        il.add(new InsnNode(DALOAD));
        il.add(new VarInsnNode(DLOAD, 12));
        il.add(new InsnNode(DMUL));
        il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(DSTORE, 22));

        // skipUpdate:
        il.add(skipUpdate);
        il.add(new FrameNode(F_FULL, innerFrame.length, innerFrame, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 25));
        il.add(new LdcInsnNode(1720413743));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 25));
        il.add(new IincInsnNode(26, 1));
        il.add(new JumpInsnNode(GOTO, innerLoop));

        // outerNext:
        il.add(outerNext);
        il.add(new FrameNode(F_FULL, outerFrame.length, outerFrame, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new LdcInsnNode(501125321));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 14));
        il.add(new IincInsnNode(24, 1));
        il.add(new JumpInsnNode(GOTO, outerLoop));

        // loopDone: return new VoronoiInfo(getDistance(distance), getDistance(distance1), closestHash * 4.656612873077393E-10d, new Vec3(bestCellX, 0, bestCellZ), new Vec3(bestLocalX, 0, bestLocalZ));
        il.add(loopDone);
        il.add(new FrameNode(F_FULL, outerFrame.length, outerFrame, 0, new Object[0]));
        il.add(new TypeInsnNode(NEW, VORONOI_INFO));
        il.add(new InsnNode(DUP));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, VORONOI, "distanceType", "L" + VORONOI_DIST + ";"));
        il.add(new VarInsnNode(DLOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, VORONOI_DIST, "getDistance", "(D)D", false));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, VORONOI, "distanceType", "L" + VORONOI_DIST + ";"));
        il.add(new VarInsnNode(DLOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, VORONOI_DIST, "getDistance", "(D)D", false));

        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new InsnNode(I2D));
        il.add(new LdcInsnNode(4.656612873077393E-10d));
        il.add(new InsnNode(DMUL));

        il.add(new TypeInsnNode(NEW, VEC3));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(DLOAD, 20));
        il.add(new InsnNode(DCONST_0));
        il.add(new VarInsnNode(DLOAD, 22));
        il.add(new MethodInsnNode(INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));

        il.add(new TypeInsnNode(NEW, VEC3));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(DLOAD, 16));
        il.add(new InsnNode(DCONST_0));
        il.add(new VarInsnNode(DLOAD, 18));
        il.add(new MethodInsnNode(INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));

        il.add(new MethodInsnNode(INVOKESPECIAL, VORONOI_INFO, "<init>", "(DDDL" + VEC3 + ";L" + VEC3 + ";)V", false));
        il.add(new InsnNode(ARETURN));
    }

    /**
     * Replaces the 15-insn varargs int[3] allocation + hash(I[I)I call inside get3(DDD)
     * with inlined ((seed ^ v0 ^ v1 ^ v2) * 668265261) — zero allocations, zero StackMapTable changes.
     */
    private static void inlineVoronoiGet3Hash(MethodNode mn) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m
                    && m.getOpcode() == INVOKESTATIC
                    && m.owner.equals(VORONOI)
                    && m.name.equals("hash")
                    && m.desc.equals("(I[I)I")) {
                // Walk back 14 instructions: ICONST_3, NEWARRAY T_INT, DUP, ICONST_0, ILOAD a, IASTORE,
                // DUP, ICONST_1, ILOAD b, IASTORE, DUP, ICONST_2, ILOAD c, IASTORE
                AbstractInsnNode[] seq = new AbstractInsnNode[15];
                AbstractInsnNode cur = m;
                for (int i = 14; i >= 0; i--) {
                    if (cur == null) {
                        throw new IllegalStateException("Unexpected get3 hash pattern");
                    }
                    seq[i] = cur;
                    cur = cur.getPrevious();
                }
                if (seq[0].getOpcode() != ICONST_3
                        || !(seq[1] instanceof IntInsnNode ni && ni.getOpcode() == NEWARRAY && ni.operand == T_INT)
                        || !(seq[4] instanceof VarInsnNode v0 && v0.getOpcode() == ILOAD)
                        || !(seq[8] instanceof VarInsnNode v1 && v1.getOpcode() == ILOAD)
                        || !(seq[12] instanceof VarInsnNode v2 && v2.getOpcode() == ILOAD)) {
                    throw new IllegalStateException("Unexpected get3 int[3] varargs sequence");
                }
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(ILOAD, v0.var));
                rep.add(new InsnNode(IXOR));
                rep.add(new VarInsnNode(ILOAD, v1.var));
                rep.add(new InsnNode(IXOR));
                rep.add(new VarInsnNode(ILOAD, v2.var));
                rep.add(new InsnNode(IXOR));
                rep.add(new LdcInsnNode(668265261));
                rep.add(new InsnNode(IMUL));
                mn.instructions.insertBefore(seq[0], rep);
                for (AbstractInsnNode old : seq) {
                    mn.instructions.remove(old);
                }
                return;
            }
        }
        throw new IllegalStateException("hash(I[I)I not found in VoronoiGenerator.get3");
    }

    private static boolean checkOrPatchChaos(ClassNode cn, boolean apply) {
        MethodNode ovHeight = findMethod(cn, "overrideHeightValue", "(L" + CHUNK_POS + ";L" + CHUNK_POS + ";FLjava/util/function/Consumer;)V");
        MethodNode ovBiome = findMethod(cn, "overrideBiome", "(L" + CHUNK_POS + ";L" + CHUNK_POS + ";)Z");
        boolean hNeeds = hasCall(ovHeight, CHUNK_POS, "getMiddleBlockPosition", "(I)Lnet/minecraft/core/BlockPos;");
        boolean bNeeds = hasCall(ovBiome, CHUNK_POS, "getMiddleBlockPosition", "(I)Lnet/minecraft/core/BlockPos;");
        if (!apply || (!hNeeds && !bNeeds)) {
            return hNeeds || bNeeds;
        }
        if (hNeeds) {
            rewriteChaosOverrideHeight(ovHeight);
        }
        if (bNeeds) {
            rewriteChaosOverrideBiome(ovBiome);
        }
        return true;
    }

    private static void rewriteChaosOverrideHeight(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode checkTrans = new LabelNode();
        LabelNode ret = new LabelNode();

        Object[] baseFrame = new Object[] { CHUNK_POS, CHUNK_POS, FLOAT, "java/util/function/Consumer" };
        Object[] distFrame = new Object[] { CHUNK_POS, CHUNK_POS, FLOAT, "java/util/function/Consumer", INTEGER, INTEGER, DOUBLE };

        // int dxChunks = chunkPos.x() - islandPos.x();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_POS, "x", "()I", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_POS, "x", "()I", false));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 4));

        // if (dxChunks >= 56 || dxChunks <= -56) return;
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new IntInsnNode(BIPUSH, 56));
        il.add(new JumpInsnNode(IF_ICMPGE, ret));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new IntInsnNode(BIPUSH, -56));
        il.add(new JumpInsnNode(IF_ICMPLE, ret));

        // int dzChunks = chunkPos.z() - islandPos.z();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_POS, "z", "()I", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_POS, "z", "()I", false));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 5));

        // if (dzChunks >= 56 || dzChunks <= -56) return;
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new IntInsnNode(BIPUSH, 56));
        il.add(new JumpInsnNode(IF_ICMPGE, ret));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new IntInsnNode(BIPUSH, -56));
        il.add(new JumpInsnNode(IF_ICMPLE, ret));

        // double distSqr = (double)((dxChunks << 4) * (dxChunks << 4) + (dzChunks << 4) * (dzChunks << 4));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(ISHL));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(ISHL));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(IMUL));
        il.add(new InsnNode(IADD));
        il.add(new InsnNode(I2D));
        il.add(new VarInsnNode(DSTORE, 6));

        // if (distSqr < 589824.0) { setter.accept(-100.0F); return; }
        il.add(new VarInsnNode(DLOAD, 6));
        il.add(new LdcInsnNode(589824.0d));
        il.add(new InsnNode(DCMPG));
        il.add(new JumpInsnNode(IFGE, checkTrans));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new LdcInsnNode(-100.0f));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
        il.add(new JumpInsnNode(GOTO, ret));

        // checkTrans: if (distSqr < 802816.0) { ... }
        il.add(checkTrans);
        il.add(new FrameNode(F_FULL, distFrame.length, distFrame, 0, new Object[0]));
        il.add(new VarInsnNode(DLOAD, 6));
        il.add(new LdcInsnNode(802816.0d));
        il.add(new InsnNode(DCMPG));
        il.add(new JumpInsnNode(IFGE, ret));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(DLOAD, 6));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH_HELPER, "sqrt", "(D)F", false));
        il.add(new LdcInsnNode(768.0f));
        il.add(new InsnNode(FSUB));
        il.add(new InsnNode(F2D));
        il.add(new InsnNode(DCONST_0));
        il.add(new LdcInsnNode(128.0d));
        il.add(new LdcInsnNode(-100.0d));
        il.add(new VarInsnNode(FLOAD, 2));
        il.add(new InsnNode(F2D));
        il.add(new MethodInsnNode(INVOKESTATIC, MATH_HELPER, "map", "(DDDDD)D", false));
        il.add(new InsnNode(D2F));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));

        // ret:
        il.add(ret);
        il.add(new FrameNode(F_FULL, baseFrame.length, baseFrame, 0, new Object[0]));
        il.add(new InsnNode(RETURN));
    }

    private static void rewriteChaosOverrideBiome(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode retFalse = new LabelNode();
        Object[] baseFrame = new Object[] { CHUNK_POS, CHUNK_POS };

        // int dxChunks = chunkPos.x() - islandPos.x();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_POS, "x", "()I", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_POS, "x", "()I", false));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 2));

        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new IntInsnNode(BIPUSH, 48));
        il.add(new JumpInsnNode(IF_ICMPGE, retFalse));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new IntInsnNode(BIPUSH, -48));
        il.add(new JumpInsnNode(IF_ICMPLE, retFalse));

        // int dzChunks = chunkPos.z() - islandPos.z();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_POS, "z", "()I", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_POS, "z", "()I", false));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 3));

        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new IntInsnNode(BIPUSH, 48));
        il.add(new JumpInsnNode(IF_ICMPGE, retFalse));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new IntInsnNode(BIPUSH, -48));
        il.add(new JumpInsnNode(IF_ICMPLE, retFalse));

        // ((dxChunks << 4)^2 + (dzChunks << 4)^2) < 589824
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(ISHL));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(ISHL));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(IMUL));
        il.add(new InsnNode(IADD));
        il.add(new LdcInsnNode(589824));
        il.add(new JumpInsnNode(IF_ICMPGE, retFalse));

        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(retFalse);
        il.add(new FrameNode(F_FULL, baseFrame.length, baseFrame, 0, new Object[0]));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
    }
}
"""

TARGETS = {
    "AlexsCaves-Suite-26.4.jar": [
        ("voronoi", "com/github/alexmodguy/alexscaves/server/misc/VoronoiGenerator.class"),
    ],
    "Draconic-Suite-26.4.jar": [
        ("chaos", "com/brandon3055/draconicevolution/world/ChaosIslandFeature.class"),
        ("entity_filter", "com/brandon3055/brandonscore/lib/entityfilter/EntityFilter.class"),
    ],
    "ExtremeReactors-Suite-26.4.jar": [
        ("multiblock", "it/zerono/mods/zerocore/lib/multiblock/AbstractMultiblockController.class"),
    ],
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


def compile_patcher(tmp_dir: Path, asm_cp: str) -> Path:
    src = tmp_dir / "WaveAWorldgenPatcher.java"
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


def detect_targets(jar_path: Path) -> list[tuple[str, str]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    found: list[tuple[str, str]] = []
    for entries in TARGETS.values():
        for kind, cls_path in entries:
            if cls_path in names:
                found.append((kind, cls_path))
    return found


def run_patcher_cmd(classes_dir: Path, asm_cp: str, mode: str, kind: str, in_cls: Path, out_cls: Path | None = None) -> subprocess.CompletedProcess:
    cp = f"{classes_dir}{os.pathsep}{asm_cp}"
    cmd = [resolve_tool("java"), "-cp", cp, "WaveAWorldgenPatcher", mode, kind, str(in_cls)]
    if out_cls is not None:
        cmd.append(str(out_cls))
    return subprocess.run(cmd, capture_output=True, text=True)


def verify_javap(cls_path: Path) -> None:
    proc = subprocess.run(
        [resolve_tool("javap"), "-p", "-c", "-v", str(cls_path)],
        capture_output=True,
        text=True,
    )
    has_err = any(line.lstrip().startswith("Error:") for line in proc.stdout.splitlines())
    if proc.returncode != 0 or has_err or proc.stderr.strip():
        raise RuntimeError(f"javap -p -c -v error on {cls_path.name}:\n{proc.stderr}\n{proc.stdout[:1000]}")


def check_jar(jar_path: Path, asm_dir: Path) -> int:
    if not jar_path.is_file() or not zipfile.is_zipfile(jar_path):
        print(f"[ERROR] Invalid JAR: {jar_path}", file=sys.stderr)
        return 2
    entries = detect_targets(jar_path)
    if not entries:
        print(f"[ERROR] No Wave A worldgen target classes in {jar_path.name}", file=sys.stderr)
        return 2
    asm_cp = asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_wavea_chk_") as tmp:
        tmp_dir = Path(tmp)
        classes_dir = compile_patcher(tmp_dir, asm_cp)
        needs = 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            for kind, cls_path in entries:
                in_cls = tmp_dir / (kind + ".class")
                in_cls.write_bytes(zf.read(cls_path))
                proc = run_patcher_cmd(classes_dir, asm_cp, "check", kind, in_cls)
                if proc.returncode == 1:
                    needs += 1
                elif proc.returncode != 0:
                    print(f"[ERROR] check failed for {cls_path}: {proc.stderr}", file=sys.stderr)
                    return 2
        if needs > 0:
            print(f"[NEEDS_PATCH] {jar_path.name}: {needs}/{len(entries)} targets unpatched")
            return 1
        print(f"[OK] {jar_path.name}: {len(entries)}/{len(entries)} targets patched")
        return 0


def apply_jar(jar_path: Path, asm_dir: Path) -> int:
    if not jar_path.is_file() or not zipfile.is_zipfile(jar_path):
        print(f"[ERROR] Invalid JAR: {jar_path}", file=sys.stderr)
        return 2
    entries = detect_targets(jar_path)
    if not entries:
        print(f"[ERROR] No Wave A worldgen target classes in {jar_path.name}", file=sys.stderr)
        return 2
    asm_cp = asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_wavea_apply_") as tmp:
        tmp_dir = Path(tmp)
        classes_dir = compile_patcher(tmp_dir, asm_cp)
        patched_bytes: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as zf:
            for kind, cls_path in entries:
                in_cls = tmp_dir / (kind + "_in.class")
                out_cls = tmp_dir / (kind + "_out.class")
                in_cls.write_bytes(zf.read(cls_path))
                proc = run_patcher_cmd(classes_dir, asm_cp, "apply", kind, in_cls, out_cls)
                if proc.returncode != 0:
                    raise RuntimeError(f"apply failed for {cls_path}:\n{proc.stdout}\n{proc.stderr}")
                if "PATCHED" in proc.stdout:
                    verify_javap(out_cls)
                    patched_bytes[cls_path] = out_cls.read_bytes()

        if not patched_bytes:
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
        print(f"[APPLIED] {jar_path.name}: patched={len(patched_bytes)} classes (javap=OK, BasicVerifier=OK)")
    return check_jar(jar_path, asm_dir)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def self_test(jar_path: Path, asm_dir: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="oalgo_wavea_st_") as tmp:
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
