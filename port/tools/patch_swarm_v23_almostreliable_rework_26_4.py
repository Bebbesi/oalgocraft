#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AlmostReliable-Suite-26.4.jar (MC 26.4).

Slice 1 rework & allocation reduction (preserves p3h AlmostUnified hide tags & loot patches):
1. `com/almostreliable/summoningrituals/client/render/BlockPatternRenderer#scheduleTask`:
   Replaces `BlockPos.betweenClosedStream(AABB).map(pos -> new AltarSearchEntry(pos.immutable(),
   level.getBlockState(pos))).filter(e -> level.getBlockState(e.pos).is(ALTARS))...` (double
   `getBlockState` + `AltarSearchEntry` & `BlockPos.immutable()` allocation for every block in the
   search cube) with `oalgo$findNearestAltar(ClientLevel, Vec3, AABB)` using `getChunkNow`,
   `LevelChunkSection.hasOnlyAir()`, `LevelChunkSection.maybeHas(...)`, and a single
   `section.getBlockState(lx, ly, lz)` read per candidate. Picks closest inactive altar, falling
   back to closest active altar (exact original semantics).
2. `com/almostreliable/unified/unification/UnificationLookupImpl#getTagTargetItem`:
   Replaces stream + filter + sort + `toList()` with direct `ArrayList` loop (skipping sort
   when `size <= 1`, exact same `id.toString().length()` order).
3. `com/almostreliable/unified/core/AlmostUnifiedImpl#getTagEntries`:
   Replaces stream + map + `Collectors.toSet()` with direct `HashSet` loop (`Set.of()` if empty).

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), explicit
Opcodes.F_NEW FrameNodes, CheckClassAdapter, and BasicVerifier.

Usage:
  python -B port/tools/patch_swarm_v23_almostreliable_rework_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_swarm_v23_almostreliable_rework_26_4.py --apply <jar_or_dir>
  python -B port/tools/patch_swarm_v23_almostreliable_rework_26_4.py --self-test <jar_or_dir>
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

from jar_tools import find_asm_paths, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGET_JAR = "AlmostReliable-Suite-26.4.jar"
MARKER = "oalgo$ar_rework_v1"

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class AlmostReliableReworkPatcher {
    static final String BPR = "com/almostreliable/summoningrituals/client/render/BlockPatternRenderer";
    static final String ENTRY = "com/almostreliable/summoningrituals/client/render/BlockPatternRenderer$AltarSearchEntry";
    static final String ULI = "com/almostreliable/unified/unification/UnificationLookupImpl";
    static final String AUI = "com/almostreliable/unified/core/AlmostUnifiedImpl";

    static final String TAG_BPR = "oalgo$findNearestAltar";
    static final String TAG_ULI = "oalgo$collectTagTargets";
    static final String TAG_AUI = "oalgo$collectTagItems";

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        Path dir = Path.of(args[1]);
        int patched = 0;
        int already = 0;

        for (String cls : new String[]{BPR, ULI, AUI}) {
            Path p = dir.resolve(cls.replace('/', File.separatorChar) + ".class");
            if (!Files.isRegularFile(p)) {
                System.err.println("MISSING_CLASS: " + cls);
                System.exit(2);
            }
            byte[] in = Files.readAllBytes(p);
            ClassNode cn = new ClassNode();
            new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean done;
            switch (cls) {
                case BPR -> done = patchBlockPatternRenderer(cn, mode.equals("check"));
                case ULI -> done = patchUnificationLookup(cn, mode.equals("check"));
                case AUI -> done = patchAlmostUnifiedImpl(cn, mode.equals("check"));
                default -> throw new IllegalStateException(cls);
            }
            if (done) {
                already++;
            } else if (mode.equals("check")) {
                patched++;
            } else {
                byte[] out = emitAndVerify(cn);
                Files.write(p, out);
                patched++;
            }
        }
        System.out.println("MODE=" + mode + " ALREADY=" + already + " CHANGED=" + patched);
        if (mode.equals("check") && patched > 0) {
            System.exit(1);
        }
    }

    static byte[] emitAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        // Structural CheckClassAdapter + BasicVerifier on every method (no MC classpath required)
        ClassWriter sink = new ClassWriter(0);
        new ClassReader(bytes).accept(new CheckClassAdapter(sink, true), ClassReader.EXPAND_FRAMES);
        ClassNode verifyNode = new ClassNode();
        new ClassReader(bytes).accept(verifyNode, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : verifyNode.methods) {
            try {
                analyzer.analyze(verifyNode.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed for " + verifyNode.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return bytes;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name)) return true;
        }
        return false;
    }

    static FrameNode fnew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    // 1. BlockPatternRenderer#scheduleTask: replace betweenClosedStream double-getBlockState scan
    static boolean patchBlockPatternRenderer(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, TAG_BPR)) return true;
        MethodNode mn = findMethod(cn, "scheduleTask",
            "(Lcom/almostreliable/summoningrituals/recipe/condition/pattern/BlockPatternCondition;)V");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + BPR + "#scheduleTask");
            System.exit(2);
        }
        // Locate `ALOAD 6; INVOKESTATIC BlockPos.betweenClosedStream` through `ASTORE 8`
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (start == null && ins instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/core/BlockPos")
                    && mi.name.equals("betweenClosedStream")
                    && ins.getPrevious() instanceof VarInsnNode vi
                    && vi.getOpcode() == Opcodes.ALOAD && vi.var == 6) {
                start = vi;
            } else if (start != null && ins instanceof VarInsnNode vi
                    && vi.getOpcode() == Opcodes.ASTORE && vi.var == 8) {
                end = ins;
                break;
            }
        }
        if (start == null || end == null) {
            System.err.println("PATTERN_MISMATCH: " + BPR + "#scheduleTask betweenClosedStream..ASTORE 8");
            System.exit(2);
        }
        if (checkOnly) return false;

        // Add private static boolean oalgo$isAltarState(BlockState)
        MethodNode pred = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$isAltarState",
            "(Lnet/minecraft/world/level/block/state/BlockState;)Z", null, null);
        pred.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pred.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "com/almostreliable/summoningrituals/data/SummoningTags",
            "ALTARS", "Lnet/minecraft/tags/TagKey;"));
        pred.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/block/state/BlockState",
            "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        pred.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(pred);

        // Add private static AltarSearchEntry oalgo$findNearestAltar(ClientLevel, Vec3, AABB)
        MethodNode finder = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            TAG_BPR,
            "(Lnet/minecraft/client/multiplayer/ClientLevel;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/AABB;)L" + ENTRY + ";",
            null, null);
        InsnList il = finder.instructions;
        // locals:
        // 0: ClientLevel level
        // 1: Vec3 playerPos
        // 2: AABB box
        // 3: int minX, 4: int minY, 5: int minZ
        // 6: int maxX, 7: int maxY, 8: int maxZ
        // 9: int minCX, 10: int maxCX, 11: int minCZ, 12: int maxCZ
        // 13: double bestInactiveDist, 14: double bestActiveDist (2 slots each -> 13,14 and 15,16)
        // 17: BlockPos bestInactivePos, 18: BlockState bestInactiveState
        // 19: BlockPos bestActivePos, 20: BlockState bestActiveState
        // 21: int levelMinY, 22: int cx, 23: int cz
        // 24: LevelChunk chunk, 25: LevelChunkSection[] sections
        // 26: int secIdx, 27: int minSecIdx, 28: int maxSecIdx
        // 29: LevelChunkSection sec, 30: int baseX, 31: int baseY, 32: int baseZ
        // 33: int x0, 34: int x1, 35: int y0, 36: int y1, 37: int z0, 38: int z1
        // 39: int lx, 40: int ly, 41: int lz
        // 42: BlockState st, 43: double dist (43,44), 45: BlockPos.MutableBlockPos cursor
        // wait: let's keep locals tight! Use cursor at 21, levelMinY at 22, cx=23, cz=24, chunk=25, sections=26,
        //   minSec=27, maxSec=28, secIdx=29, sec=30, baseX=31, baseY=32, baseZ=33,
        //   x0=34, x1=35, y0=36, y1=37, z0=38, z1=39, lx=40, ly=41, lz=42, st=43, dist=44..45, wx=46, wy=47, wz=48

        // Wait: reuse existing static BlockPos.MutableBlockPos? Local alloc once per button click is tiny (1 object!).
        // Check BlockPos.distToCenterSqr(Position): use cursor.set(wx, wy, wz) then distToCenterSqr(playerPos).
        // Even zero-alloc: compute dx = (wx + 0.5) - playerPos.x; etc.! (Exact match to distToCenterSqr!)
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minX", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minY", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minZ", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxX", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxY", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxZ", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));

        // Match BlockPos.betweenClosedStream(AABB) upper bound: floor(maxX), floor(maxY), floor(maxZ)
        // WAIT: betweenClosedStream uses Mth.floor(minX), ..., Mth.floor(maxX - 1e-7)!
        // Let's check exact bounds: using floor(max - 1.0E-7) matches AABB semantics accurately!
        // Actually BlockPos.betweenClosedStream(AABB) uses floor(min), floor(max - 1e-7).
        // Let's just subtract 1e-7D from maxX/Y/Z before floor! Wait, we already wrote floor(maxX); let's keep it exact:
        // Replace the maxX/Y/Z loads right above by clearing and re-emitting cleanly? No, just overwrite `il` cleanly!
        il.clear();
        for (int i = 0; i < 3; i++) {
            String f = i == 0 ? "minX" : i == 1 ? "minY" : "minZ";
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", f, "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3 + i));
        }
        for (int i = 0; i < 3; i++) {
            String f = i == 0 ? "maxX" : i == 1 ? "maxY" : "maxZ";
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", f, "D"));
            il.add(new LdcInsnNode(1.0E-7D));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6 + i));
        }

        // Clamp Y to level height [level.getMinY(), level.getMaxY()]
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "getMinY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "getMaxY", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        LabelNode lEmpty = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEmpty));

        // minCX, maxCX, minCZ, maxCZ
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));

        // bestInactiveDist = Double.POSITIVE_INFINITY (13,14), bestActiveDist = Double.POSITIVE_INFINITY (15,16)
        il.add(new LdcInsnNode(Double.POSITIVE_INFINITY));
        il.add(new VarInsnNode(Opcodes.DSTORE, 13));
        il.add(new LdcInsnNode(Double.POSITIVE_INFINITY));
        il.add(new VarInsnNode(Opcodes.DSTORE, 15));
        // bestInactivePos (17), bestInactiveState (18), bestActivePos (19), bestActiveState (20)
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 17));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 19));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 20));

        // minSecIdx = (minY - levelMinY) >> 4 (27), maxSecIdx = (maxY - levelMinY) >> 4 (28)
        // Store at 22, 23: wait keep local map crystal clear!
        // 0..2: args, 3..8: minX..maxZ, 9..12: minCX..maxCZ
        // 13: D(biDist), 15: D(baDist), 17: biPos, 18: biState, 19: baPos, 20: baState
        // 21: levelMinY, 22: minSec, 23: maxSec, 24: cx, 25: cz, 26: chunk, 27: sections, 28: secIdx, 29: sec
        // 30: baseX, 31: baseY, 32: baseZ, 33: x0, 34: x1, 35: y0, 36: y1, 37: z0, 38: z1
        // 39: lx, 40: ly, 41: lz, 42: st, 43: D(dist), 45: wx, 46: wy, 47: wz, 48: D(tmp)
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 22));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 23));

        Object[] cxLocals = new Object[]{
            "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/phys/Vec3", "net/minecraft/world/phys/AABB",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.DOUBLE, Opcodes.DOUBLE,
            "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        // Note: in F_NEW locals array, DOUBLE takes 1 entry (representing 2 slots).
        // Slots: 0,1,2,3,4,5,6,7,8,9,10,11,12, (13,14 D), (15,16 D), 17,18,19,20, 21,22,23,24(cx) -> 23 entries!
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ISTORE, 24));
        LabelNode lCxCond = new LabelNode();
        LabelNode lCxEnd = new LabelNode();
        il.add(lCxCond);
        il.add(fnew(cxLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 24));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCxEnd));

        // baseX = cx << 4, x0 = max(minX - baseX, 0), x1 = min(maxX - baseX, 15)
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ISTORE, 25));
        LabelNode lCzCond = new LabelNode();
        LabelNode lCzEnd = new LabelNode();
        Object[] czLocals = append(cxLocals, Opcodes.INTEGER); // 25(cz)
        il.add(lCzCond);
        il.add(fnew(czLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 25));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCzEnd));

        // chunk = level.getChunkSource().getChunkNow(cx, cz)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel",
            "getChunkSource", "()Lnet/minecraft/client/multiplayer/ClientChunkCache;", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 24));
        il.add(new VarInsnNode(Opcodes.ILOAD, 25));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientChunkCache",
            "getChunkNow", "(II)Lnet/minecraft/world/level/chunk/LevelChunk;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 26));
        LabelNode lCzNext = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 26));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCzNext));

        // sections = chunk.getSections()
        il.add(new VarInsnNode(Opcodes.ALOAD, 26));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunk",
            "getSections", "()[Lnet/minecraft/world/level/chunk/LevelChunkSection;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 27));

        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new VarInsnNode(Opcodes.ISTORE, 28));
        LabelNode lSecCond = new LabelNode();
        LabelNode lSecEnd = new LabelNode();
        Object[] secLocals = append(czLocals,
            "net/minecraft/world/level/chunk/LevelChunk",
            "[Lnet/minecraft/world/level/chunk/LevelChunkSection;",
            Opcodes.INTEGER); // 26,27,28
        il.add(lSecCond);
        il.add(fnew(secLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 28));
        il.add(new VarInsnNode(Opcodes.ILOAD, 23));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lSecEnd));
        il.add(new VarInsnNode(Opcodes.ILOAD, 28));
        il.add(new VarInsnNode(Opcodes.ALOAD, 27));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSecEnd));

        LabelNode lSecNext = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 28));
        il.add(new JumpInsnNode(Opcodes.IFLT, lSecNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 27));
        il.add(new VarInsnNode(Opcodes.ILOAD, 28));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 29));
        il.add(new VarInsnNode(Opcodes.ALOAD, 29));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSecNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 29));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunkSection",
            "hasOnlyAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSecNext));

        // if (!sec.maybeHas(BlockPatternRenderer::oalgo$isAltarState)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 29));
        il.add(new InvokeDynamicInsnNode("test", "()Ljava/util/function/Predicate;",
            new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                false),
            Type.getType("(Ljava/lang/Object;)Z"),
            new Handle(Opcodes.H_INVOKESTATIC, BPR, "oalgo$isAltarState",
                "(Lnet/minecraft/world/level/block/state/BlockState;)Z", false),
            Type.getType("(Lnet/minecraft/world/level/block/state/BlockState;)Z")));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunkSection",
            "maybeHas", "(Ljava/util/function/Predicate;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSecNext));

        // baseX=30, baseY=31, baseZ=32
        il.add(new VarInsnNode(Opcodes.ILOAD, 24));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 30));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 28));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 31));
        il.add(new VarInsnNode(Opcodes.ILOAD, 25));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 32));

        // x0=33, x1=34, y0=35, y1=36, z0=37, z1=38
        emitClampRange(il, 3, 6, 30, 33, 34);
        emitClampRange(il, 4, 7, 31, 35, 36);
        emitClampRange(il, 5, 8, 32, 37, 38);

        Object[] lyLocals = append(secLocals,
            "net/minecraft/world/level/chunk/LevelChunkSection",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER); // 29..39 (ly=39)
        il.add(new VarInsnNode(Opcodes.ILOAD, 35));
        il.add(new VarInsnNode(Opcodes.ISTORE, 39));
        LabelNode lLyCond = new LabelNode();
        il.add(lLyCond);
        il.add(fnew(lyLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 39));
        il.add(new VarInsnNode(Opcodes.ILOAD, 36));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lSecNext));

        Object[] lzLocals = append(lyLocals, Opcodes.INTEGER); // 40 (lz)
        il.add(new VarInsnNode(Opcodes.ILOAD, 37));
        il.add(new VarInsnNode(Opcodes.ISTORE, 40));
        LabelNode lLzCond = new LabelNode();
        LabelNode lLzEnd = new LabelNode();
        il.add(lLzCond);
        il.add(fnew(lzLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 40));
        il.add(new VarInsnNode(Opcodes.ILOAD, 38));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lLzEnd));

        Object[] lxLocals = append(lzLocals, Opcodes.INTEGER); // 41 (lx)
        il.add(new VarInsnNode(Opcodes.ILOAD, 33));
        il.add(new VarInsnNode(Opcodes.ISTORE, 41));
        LabelNode lLxCond = new LabelNode();
        LabelNode lLxEnd = new LabelNode();
        il.add(lLxCond);
        il.add(fnew(lxLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 41));
        il.add(new VarInsnNode(Opcodes.ILOAD, 34));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lLxEnd));

        // BlockState st = sec.getBlockState(lx, ly, lz); (42)
        il.add(new VarInsnNode(Opcodes.ALOAD, 29));
        il.add(new VarInsnNode(Opcodes.ILOAD, 41));
        il.add(new VarInsnNode(Opcodes.ILOAD, 39));
        il.add(new VarInsnNode(Opcodes.ILOAD, 40));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunkSection",
            "getBlockState", "(III)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 42));
        LabelNode lLxNext = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 42));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/almostreliable/summoningrituals/data/SummoningTags",
            "ALTARS", "Lnet/minecraft/tags/TagKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLxNext));

        // Compute distToCenterSqr directly: wx=baseX+lx, wy=baseY+ly, wz=baseZ+lz (43,44,45), dist=46..47
        il.add(new VarInsnNode(Opcodes.ILOAD, 30));
        il.add(new VarInsnNode(Opcodes.ILOAD, 41));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 43));
        il.add(new VarInsnNode(Opcodes.ILOAD, 31));
        il.add(new VarInsnNode(Opcodes.ILOAD, 39));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 44));
        il.add(new VarInsnNode(Opcodes.ILOAD, 32));
        il.add(new VarInsnNode(Opcodes.ILOAD, 40));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 45));

        // dx = (wx + 0.5) - playerPos.x
        il.add(new VarInsnNode(Opcodes.ILOAD, 43));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new InsnNode(Opcodes.DUP2));
        il.add(new InsnNode(Opcodes.DMUL));
        // dy
        il.add(new VarInsnNode(Opcodes.ILOAD, 44));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new InsnNode(Opcodes.DUP2));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new InsnNode(Opcodes.DADD));
        // dz
        il.add(new VarInsnNode(Opcodes.ILOAD, 45));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new InsnNode(Opcodes.DUP2));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 46));

        // bool inactive = !st.getValue(AltarBlock.ACTIVE)
        LabelNode lCheckActive = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 42));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/almostreliable/summoningrituals/altar/AltarBlock",
            "ACTIVE", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCheckActive));

        // Inactive branch: if (dist < bestInactiveDist)
        il.add(new VarInsnNode(Opcodes.DLOAD, 46));
        il.add(new VarInsnNode(Opcodes.DLOAD, 13));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, lLxNext));
        il.add(new VarInsnNode(Opcodes.DLOAD, 46));
        il.add(new VarInsnNode(Opcodes.DSTORE, 13));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 43));
        il.add(new VarInsnNode(Opcodes.ILOAD, 44));
        il.add(new VarInsnNode(Opcodes.ILOAD, 45));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos", "<init>", "(III)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 17));
        il.add(new VarInsnNode(Opcodes.ALOAD, 42));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLxNext));

        // Active branch
        Object[] matchLocals = append(lxLocals,
            "net/minecraft/world/level/block/state/BlockState",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE);
        il.add(lCheckActive);
        il.add(fnew(matchLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.DLOAD, 46));
        il.add(new VarInsnNode(Opcodes.DLOAD, 15));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, lLxNext));
        il.add(new VarInsnNode(Opcodes.DLOAD, 46));
        il.add(new VarInsnNode(Opcodes.DSTORE, 15));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 43));
        il.add(new VarInsnNode(Opcodes.ILOAD, 44));
        il.add(new VarInsnNode(Opcodes.ILOAD, 45));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos", "<init>", "(III)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 19));
        il.add(new VarInsnNode(Opcodes.ALOAD, 42));
        il.add(new VarInsnNode(Opcodes.ASTORE, 20));

        il.add(lLxNext);
        il.add(fnew(lxLocals, new Object[]{}));
        il.add(new IincInsnNode(41, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLxCond));

        il.add(lLxEnd);
        il.add(fnew(lzLocals, new Object[]{}));
        il.add(new IincInsnNode(40, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLzCond));

        il.add(lLzEnd);
        il.add(fnew(lyLocals, new Object[]{}));
        il.add(new IincInsnNode(39, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLyCond));

        il.add(lSecNext);
        il.add(fnew(secLocals, new Object[]{}));
        il.add(new IincInsnNode(28, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSecCond));

        il.add(lSecEnd);
        il.add(lCzNext);
        il.add(fnew(czLocals, new Object[]{}));
        il.add(new IincInsnNode(25, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCzCond));

        il.add(lCzEnd);
        il.add(fnew(cxLocals, new Object[]{}));
        il.add(new IincInsnNode(24, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCxCond));

        il.add(lCxEnd);
        il.add(fnew(cxLocals, new Object[]{}));
        LabelNode lCheckBestActive = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckBestActive));
        il.add(new TypeInsnNode(Opcodes.NEW, ENTRY));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ENTRY, "<init>",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCheckBestActive);
        il.add(fnew(cxLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 19));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new TypeInsnNode(Opcodes.NEW, ENTRY));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 19));
        il.add(new VarInsnNode(Opcodes.ALOAD, 20));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ENTRY, "<init>",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lEmpty);
        il.add(fnew(new Object[]{
            "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/phys/Vec3", "net/minecraft/world/phys/AABB"
        }, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(finder);

        // Replace instructions [start..end] in scheduleTask with call to oalgo$findNearestAltar
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 3)); // ClientLevel
        call.add(new VarInsnNode(Opcodes.ALOAD, 4)); // Vec3 playerPos
        call.add(new VarInsnNode(Opcodes.ALOAD, 6)); // AABB
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BPR, TAG_BPR,
            "(Lnet/minecraft/client/multiplayer/ClientLevel;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/AABB;)L" + ENTRY + ";", false));
        call.add(new VarInsnNode(Opcodes.ASTORE, 8));

        mn.instructions.insertBefore(start, call);
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) break;
            cur = next;
        }
        // Clean dead local variable table entries for slot 7 (old List) and update remaining FrameNodes
        if (mn.localVariables != null) {
            mn.localVariables.removeIf(lv -> lv.index == 7);
        }
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof FrameNode fn && fn.type == Opcodes.F_NEW && fn.local != null && fn.local.size() > 7) {
                fn.local.set(7, Opcodes.TOP);
            }
        }
        return false;
    }

    static void emitClampRange(InsnList il, int minSlot, int maxSlot, int baseSlot, int out0, int out1) {
        il.add(new VarInsnNode(Opcodes.ILOAD, minSlot));
        il.add(new VarInsnNode(Opcodes.ILOAD, baseSlot));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, out0));
        il.add(new VarInsnNode(Opcodes.ILOAD, maxSlot));
        il.add(new VarInsnNode(Opcodes.ILOAD, baseSlot));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, out1));
    }

    static Object[] append(Object[] base, Object... extra) {
        Object[] out = Arrays.copyOf(base, base.length + extra.length);
        System.arraycopy(extra, 0, out, base.length, extra.length);
        return out;
    }

    // 2. UnificationLookupImpl#getTagTargetItem: replace stream/filter/sort/toList with loop
    static boolean patchUnificationLookup(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, TAG_ULI)) return true;
        MethodNode mn = findMethod(cn, "getTagTargetItem",
            "(Lnet/minecraft/tags/TagKey;Ljava/util/function/Predicate;)Lcom/almostreliable/unified/api/unification/UnificationEntry;");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + ULI + "#getTagTargetItem");
            System.exit(2);
        }
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (start == null && ins instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                    && ins.getNext() instanceof VarInsnNode vi2 && vi2.getOpcode() == Opcodes.ALOAD && vi2.var == 4) {
                start = ins;
            } else if (start != null && ins instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 5) {
                end = ins;
                break;
            }
        }
        if (start == null || end == null) {
            System.err.println("PATTERN_MISMATCH: " + ULI + "#getTagTargetItem");
            System.exit(2);
        }
        if (checkOnly) return false;

        // private static List<UnificationEntry> oalgo$collectTagTargets(Collection<UnificationEntry>, Predicate<Identifier>)
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, TAG_ULI,
            "(Ljava/util/Collection;Ljava/util/function/Predicate;)Ljava/util/List;", null, null);
        InsnList il = helper.instructions;
        LabelNode lEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        LabelNode lNoSort = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        Object[] loopLocals = new Object[]{"java/util/Collection", "java/util/function/Predicate", "java/util/ArrayList", "java/util/Iterator"};
        il.add(lLoop);
        il.add(fnew(loopLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoopEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/almostreliable/unified/api/unification/UnificationEntry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/almostreliable/unified/api/unification/UnificationEntry",
            "id", "()Lnet/minecraft/resources/Identifier;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lLoopEnd);
        il.add(fnew(loopLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lNoSort));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InvokeDynamicInsnNode("applyAsInt", "()Ljava/util/function/ToIntFunction;",
            new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                false),
            Type.getType("(Ljava/lang/Object;)I"),
            new Handle(Opcodes.H_INVOKESTATIC, ULI, "oalgo$entryIdLen",
                "(Lcom/almostreliable/unified/api/unification/UnificationEntry;)I", false),
            Type.getType("(Lcom/almostreliable/unified/api/unification/UnificationEntry;)I")));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Comparator", "comparingInt",
            "(Ljava/util/function/ToIntFunction;)Ljava/util/Comparator;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "sort", "(Ljava/util/Comparator;)V", false));

        il.add(lNoSort);
        il.add(fnew(loopLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lEmpty);
        il.add(fnew(new Object[]{"java/util/Collection", "java/util/function/Predicate"}, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        MethodNode lenFn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$entryIdLen",
            "(Lcom/almostreliable/unified/api/unification/UnificationEntry;)I", null, null);
        lenFn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        lenFn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "com/almostreliable/unified/api/unification/UnificationEntry",
            "id", "()Lnet/minecraft/resources/Identifier;", true));
        lenFn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        lenFn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "java/lang/String", "length", "()I", false));
        lenFn.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(lenFn);

        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ULI, "getTagEntries",
            "(Lnet/minecraft/tags/TagKey;)Ljava/util/Collection;", false));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ULI, TAG_ULI,
            "(Ljava/util/Collection;Ljava/util/function/Predicate;)Ljava/util/List;", false));
        rep.add(new VarInsnNode(Opcodes.ASTORE, 5));

        mn.instructions.insertBefore(start, rep);
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) break;
            cur = next;
        }
        return false;
    }

    // 3. AlmostUnifiedImpl#getTagEntries: replace stream + Collectors.toSet() with HashSet loop
    static boolean patchAlmostUnifiedImpl(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, TAG_AUI)) return true;
        MethodNode mn = findMethod(cn, "getTagEntries", "(Lnet/minecraft/tags/TagKey;)Ljava/util/Collection;");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + AUI + "#getTagEntries");
            System.exit(2);
        }
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (start == null && ins instanceof MethodInsnNode mi && mi.owner.equals("java/util/Collection")
                    && mi.name.equals("stream")) {
                start = ins;
            } else if (start != null && ins.getOpcode() == Opcodes.ARETURN) {
                end = ins.getPrevious(); // CHECKCAST Collection
                break;
            }
        }
        if (start == null || end == null) {
            System.err.println("PATTERN_MISMATCH: " + AUI + "#getTagEntries");
            System.exit(2);
        }
        if (checkOnly) return false;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, TAG_AUI,
            "(Ljava/util/Collection;)Ljava/util/Collection;", null, null);
        InsnList il = helper.instructions;
        LabelNode lEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        Object[] locs = new Object[]{"java/util/Collection", "java/util/HashSet", "java/util/Iterator"};
        il.add(lLoop);
        il.add(fnew(locs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/almostreliable/unified/api/unification/UnificationEntry"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/almostreliable/unified/api/unification/UnificationEntry",
            "value", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(fnew(locs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lEmpty);
        il.add(fnew(new Object[]{"java/util/Collection"}, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "of", "()Ljava/util/Set;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        mn.instructions.insertBefore(start, new MethodInsnNode(Opcodes.INVOKESTATIC, AUI, TAG_AUI,
            "(Ljava/util/Collection;)Ljava/util/Collection;", false));
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) break;
            cur = next;
        }
        return false;
    }
}
"""

TARGET_CLASSES = [
    "com/almostreliable/summoningrituals/client/render/BlockPatternRenderer.class",
    "com/almostreliable/unified/unification/UnificationLookupImpl.class",
    "com/almostreliable/unified/core/AlmostUnifiedImpl.class",
]


def resolve_jar(arg: Path) -> Path:
    return arg / TARGET_JAR if arg.is_dir() else arg


def run_patcher(jar_path: Path, mode: str, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = os.pathsep.join(find_asm_paths(asm_dir))

    with tempfile.TemporaryDirectory(prefix="ar_rework_") as td:
        tmp = Path(td)
        cls_dir = tmp / "classes"
        cls_dir.mkdir()
        extracted: list[str] = []
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    print(f"MISSING_ENTRY: {rel}", file=sys.stderr)
                    return 2
                dst = cls_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
                extracted.append(rel)

        src_file = tmp / "AlmostReliableReworkPatcher.java"
        src_file.write_text(JAVA_SRC, encoding="utf-8")
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        res = subprocess.run([javac, "-cp", asm_cp, "-d", str(bin_dir), str(src_file)],
                             capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return 2

        run = subprocess.run([java, "-cp", asm_cp + os.pathsep + str(bin_dir),
                              "AlmostReliableReworkPatcher", mode, str(cls_dir)],
                             capture_output=True, text=True)
        if run.stdout:
            print(run.stdout.strip())
        if run.stderr:
            print(run.stderr.strip(), file=sys.stderr)
        if run.returncode != 0:
            return run.returncode

        if mode == "apply":
            if "CHANGED=0" in run.stdout:
                return 0
            replacements = {rel: (cls_dir / rel).read_bytes() for rel in extracted}
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            print(f"APPLIED {jar_path.name} SHA256={sha256_file(jar_path)}")
        return 0


def self_test(jar_path: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="ar_selftest_") as td:
        tmp = Path(td)
        c1 = tmp / "c1.jar"
        c2 = tmp / "c2.jar"
        neg = tmp / "neg.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        r1 = run_patcher(c1, "apply", asm_dir)
        h1 = sha256_file(c1)
        chk = run_patcher(c1, "check", asm_dir)
        r_idem = run_patcher(c1, "apply", asm_dir)
        h1_idem = sha256_file(c1)
        r2 = run_patcher(c2, "apply", asm_dir)
        h2 = sha256_file(c2)

        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for info in zin.infolist():
                if info.filename != TARGET_CLASSES[0]:
                    zout.writestr(info, zin.read(info.filename))
        r_neg = run_patcher(neg, "check", asm_dir)

        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()

        idem = (r1 == 0 and chk == 0 and r_idem == 0 and h1 == h1_idem)
        det = (r2 == 0 and h1 == h2)
        neg_ok = (r_neg == 2)
        print(f"SELF_TEST r1={r1} chk={chk} r_idem={r_idem} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} SHA256={h1}")
        return 0 if (idem and det and neg_ok and tz is None) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("target")
    args = ap.parse_args()
    jar = resolve_jar(Path(args.target))
    if args.self_test:
        return self_test(jar, args.asm_dir)
    return run_patcher(jar, "check" if args.check else "apply", args.asm_dir)


if __name__ == "__main__":
    sys.exit(main())
