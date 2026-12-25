#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Supplementaries-Suite-26.4.jar.

Fixes 29x live worldgen ERRORs (`Detected setBlock in a far chunk ... currently generating:
supplementaries:shore_barnacles`) in `BarnaclesMultifaceGrowthFeature`:
- `barnacles_growth.json` uses `search_range: 20` on top of `shore_barnacles.json` `offset: [-5..5]`,
  allowing `BarnaclesMultifaceGrowthFeature.place` / `placeGrowthIfPossible` to reach outside
  the `WorldGenRegion` write zone (`writeRadius`).
- Adds self-contained silent write-zone helpers on `BarnaclesMultifaceGrowthFeature`:
  - `oalgo$canWrite(WorldGenLevel, BlockPos)`: uses silent `WorldGenRegion.isWithinWriteZone(BlockPos)`
    (matching #576 so `WorldGenRegion.ensureCanWrite` never emits `DevUtil.logAndPauseIfInIde`),
    falling back to `WorldGenLevel.ensureCanWrite(BlockPos)` for other `WorldGenLevel` implementations.
  - `oalgo$canSpread(WorldGenLevel, BlockPos)`: checks `pos` plus diagonal corners `(x-1, y, z-1)`
    and `(x+1, y, z+1)` on `WorldGenRegion` so `MultifaceSpreader.SpreadType.WRAP_AROUND` (+/-1 X/Z)
    cannot step across a write-zone border into a far chunk.
  - `oalgo$safeSetBlock`, `oalgo$safeSpreadRandom`, `oalgo$safeSpreadFromFace`.
- Guards `placeGrowthIfPossible` entry, `WorldGenLevel.setBlock` (returning `false` if skipped instead
  of falling through to spread), and both `MultifaceSpreader.spreadFrom*` calls in `place` and
  `placeGrowthIfPossible`.

Uses `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` (no `COMPUTE_FRAMES`), explicit `F_NEW`
frames, `CheckClassAdapter` + `BasicVerifier`, deterministic ZIP metadata, and preserves nested JiJ
compression (including `ZIP_STORED`).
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
DEFAULT_TARGET_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Supplementaries-Suite-26.4.jar")
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

TARGET_CLASS = "net/mehvahdjukaar/supplementaries/common/worldgen/BarnaclesMultifaceGrowthFeature.class"

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSuppBarnaclesV25 {
    static final String OWNER = "net/mehvahdjukaar/supplementaries/common/worldgen/BarnaclesMultifaceGrowthFeature";
    static final String CONFIG = OWNER + "$Config";
    static final String WGL = "net/minecraft/world/level/WorldGenLevel";
    static final String WGR = "net/minecraft/server/level/WorldGenRegion";
    static final String LA = "net/minecraft/world/level/LevelAccessor";
    static final String BP = "net/minecraft/core/BlockPos";
    static final String MBP = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String BS = "net/minecraft/world/level/block/state/BlockState";
    static final String DIR = "net/minecraft/core/Direction";
    static final String RND = "net/minecraft/util/RandomSource";
    static final String SPREADER = "net/minecraft/world/level/block/MultifaceSpreader";
    static final String OPT = "java/util/Optional";
    static final String COLL = "java/util/Collection";
    static final String ITER = "java/util/Iterator";

    static final String CAN_WRITE_DESC = "(L" + WGL + ";L" + BP + ";)Z";
    static final String SET_BLOCK_DESC = "(L" + BP + ";L" + BS + ";I)Z";
    static final String SAFE_SET_DESC = "(L" + WGL + ";L" + BP + ";L" + BS + ";I)Z";
    static final String SPREAD_RAND_DESC = "(L" + BS + ";L" + LA + ";L" + BP + ";L" + RND + ";)L" + OPT + ";";
    static final String SAFE_SPREAD_RAND_DESC = "(L" + SPREADER + ";L" + BS + ";L" + LA + ";L" + BP + ";L" + RND + ";)L" + OPT + ";";
    static final String SPREAD_FACE_DESC = "(L" + BS + ";L" + LA + ";L" + BP + ";L" + DIR + ";L" + RND + ";Z)L" + OPT + ";";
    static final String SAFE_SPREAD_FACE_DESC = "(L" + SPREADER + ";L" + BS + ";L" + LA + ";L" + BP + ";L" + DIR + ";L" + RND + ";Z)L" + OPT + ";";

    static final String PLACE_GROWTH_DESC = "(L" + WGL + ";L" + BP + ";L" + BS + ";L" + CONFIG + ";L" + RND + ";L" + COLL + ";)Z";
    static final String PLACE_DESC = "(L" + WGL + ";Lnet/minecraft/world/level/chunk/ChunkGenerator;L" + RND + ";L" + BP + ";)Z";

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + name + desc + " in " + cn.name);
    }

    static int countCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        int c = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.getOpcode() == opcode
                    && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc)) {
                c++;
            }
        }
        return c;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static boolean hasEntryGuard(MethodNode mn) {
        AbstractInsnNode a = nextReal(mn.instructions.getFirst());
        if (!(a instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0)) return false;
        AbstractInsnNode b = nextReal(a.getNext());
        if (!(b instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1)) return false;
        AbstractInsnNode c = nextReal(b.getNext());
        return c instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESTATIC
                && m.owner.equals(OWNER) && m.name.equals("oalgo$canWrite") && m.desc.equals(CAN_WRITE_DESC);
    }

    static boolean isAlreadyPatched(ClassNode cn) {
        MethodNode pg = reqMethod(cn, "placeGrowthIfPossible", PLACE_GROWTH_DESC);
        MethodNode pl = reqMethod(cn, "place", PLACE_DESC);
        return hasMethod(cn, "oalgo$canWrite", CAN_WRITE_DESC)
                && hasMethod(cn, "oalgo$canSpread", CAN_WRITE_DESC)
                && hasMethod(cn, "oalgo$safeSetBlock", SAFE_SET_DESC)
                && hasMethod(cn, "oalgo$safeSpreadRandom", SAFE_SPREAD_RAND_DESC)
                && hasMethod(cn, "oalgo$safeSpreadFromFace", SAFE_SPREAD_FACE_DESC)
                && hasEntryGuard(pg)
                && countCall(pg, Opcodes.INVOKEINTERFACE, WGL, "setBlock", SET_BLOCK_DESC) == 0
                && countCall(pg, Opcodes.INVOKESTATIC, OWNER, "oalgo$safeSetBlock", SAFE_SET_DESC) == 1
                && countCall(pg, Opcodes.INVOKEVIRTUAL, SPREADER, "spreadFromFaceTowardRandomDirection", SPREAD_FACE_DESC) == 0
                && countCall(pg, Opcodes.INVOKESTATIC, OWNER, "oalgo$safeSpreadFromFace", SAFE_SPREAD_FACE_DESC) == 1
                && countCall(pl, Opcodes.INVOKEVIRTUAL, SPREADER, "spreadFromRandomFaceTowardRandomDirection", SPREAD_RAND_DESC) == 0
                && countCall(pl, Opcodes.INVOKESTATIC, OWNER, "oalgo$safeSpreadRandom", SAFE_SPREAD_RAND_DESC) == 1;
    }

    static MethodNode buildCanWrite() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$canWrite", CAN_WRITE_DESC, null, null);
        InsnList ins = mn.instructions;
        LabelNode lblFallback = new LabelNode();
        LabelNode lblFalse = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lblFalse));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lblFalse));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lblFallback));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lblFallback);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{WGL, BP}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "ensureCanWrite", "(L" + BP + ";)Z", true));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lblFalse);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{WGL, BP}, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    static MethodNode buildCanSpread() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$canSpread", CAN_WRITE_DESC, null, null);
        InsnList ins = mn.instructions;
        LabelNode lblFallback = new LabelNode();
        LabelNode lblFalse = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lblFalse));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lblFalse));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lblFallback));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lblFalse));
        // Rectangular chunk write zone: checking (x-1, y, z-1) and (x+1, y, z+1) proves all +/-1 X/Z neighbors.
        ins.add(new TypeInsnNode(Opcodes.NEW, MBP));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MBP, "<init>", "()V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getY", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBP, "set", "(III)L" + MBP + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lblFalse));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBP, "set", "(III)L" + MBP + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lblFallback);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{WGL, BP}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "ensureCanWrite", "(L" + BP + ";)Z", true));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lblFalse);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{WGL, BP}, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    static MethodNode buildSafeSetBlock() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeSetBlock", SAFE_SET_DESC, null, null);
        InsnList ins = mn.instructions;
        LabelNode lblDoSet = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$canWrite", CAN_WRITE_DESC, false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lblDoSet));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lblDoSet);
        ins.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{WGL, BP, BS, Opcodes.INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "setBlock", SET_BLOCK_DESC, true));
        ins.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    static MethodNode buildSafeSpreadRandom() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeSpreadRandom", SAFE_SPREAD_RAND_DESC, null, null);
        InsnList ins = mn.instructions;
        LabelNode lblProceed = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGL));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lblProceed));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, WGL));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$canSpread", CAN_WRITE_DESC, false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lblProceed));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "empty", "()L" + OPT + ";", false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(lblProceed);
        ins.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{SPREADER, BS, LA, BP, RND}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPREADER, "spreadFromRandomFaceTowardRandomDirection", SPREAD_RAND_DESC, false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static MethodNode buildSafeSpreadFromFace() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeSpreadFromFace", SAFE_SPREAD_FACE_DESC, null, null);
        InsnList ins = mn.instructions;
        LabelNode lblProceed = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGL));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lblProceed));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, WGL));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$canSpread", CAN_WRITE_DESC, false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lblProceed));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "empty", "()L" + OPT + ";", false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(lblProceed);
        ins.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{SPREADER, BS, LA, BP, DIR, RND, Opcodes.INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPREADER, "spreadFromFaceTowardRandomDirection", SPREAD_FACE_DESC, false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static byte[] patchClass(byte[] raw) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (isAlreadyPatched(cn)) return null;

        if (!hasMethod(cn, "oalgo$canWrite", CAN_WRITE_DESC)) cn.methods.add(buildCanWrite());
        if (!hasMethod(cn, "oalgo$canSpread", CAN_WRITE_DESC)) cn.methods.add(buildCanSpread());
        if (!hasMethod(cn, "oalgo$safeSetBlock", SAFE_SET_DESC)) cn.methods.add(buildSafeSetBlock());
        if (!hasMethod(cn, "oalgo$safeSpreadRandom", SAFE_SPREAD_RAND_DESC)) cn.methods.add(buildSafeSpreadRandom());
        if (!hasMethod(cn, "oalgo$safeSpreadFromFace", SAFE_SPREAD_FACE_DESC)) cn.methods.add(buildSafeSpreadFromFace());

        MethodNode pg = reqMethod(cn, "placeGrowthIfPossible", PLACE_GROWTH_DESC);
        if (!hasEntryGuard(pg)) {
            InsnList entry = new InsnList();
            LabelNode lblEntryOk = new LabelNode();
            entry.add(new VarInsnNode(Opcodes.ALOAD, 0));
            entry.add(new VarInsnNode(Opcodes.ALOAD, 1));
            entry.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$canWrite", CAN_WRITE_DESC, false));
            entry.add(new JumpInsnNode(Opcodes.IFNE, lblEntryOk));
            entry.add(new InsnNode(Opcodes.ICONST_0));
            entry.add(new InsnNode(Opcodes.IRETURN));
            entry.add(lblEntryOk);
            entry.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{WGL, BP, BS, CONFIG, RND, COLL}, 0, new Object[]{}));
            pg.instructions.insert(entry);
        }

        int setHits = 0;
        int faceSpreadHits = 0;
        for (AbstractInsnNode n : pg.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEINTERFACE
                    && m.owner.equals(WGL) && m.name.equals("setBlock") && m.desc.equals(SET_BLOCK_DESC)) {
                AbstractInsnNode popNode = nextReal(m.getNext());
                if (popNode == null || popNode.getOpcode() != Opcodes.POP) {
                    throw new IllegalStateException("Expected POP after WorldGenLevel.setBlock in placeGrowthIfPossible");
                }
                pg.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$safeSetBlock", SAFE_SET_DESC, false));
                InsnList check = new InsnList();
                LabelNode lblPlaced = new LabelNode();
                check.add(new JumpInsnNode(Opcodes.IFNE, lblPlaced));
                check.add(new InsnNode(Opcodes.ICONST_0));
                check.add(new InsnNode(Opcodes.IRETURN));
                check.add(lblPlaced);
                check.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{WGL, BP, BS, CONFIG, RND, COLL, MBP, ITER, DIR, BS, BS}, 0, new Object[]{}));
                pg.instructions.insert(popNode, check);
                pg.instructions.remove(popNode);
                setHits++;
            } else if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && m.owner.equals(SPREADER) && m.name.equals("spreadFromFaceTowardRandomDirection") && m.desc.equals(SPREAD_FACE_DESC)) {
                pg.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$safeSpreadFromFace", SAFE_SPREAD_FACE_DESC, false));
                faceSpreadHits++;
            }
        }
        if (setHits != 1 || faceSpreadHits != 1) {
            throw new IllegalStateException("Expected 1 setBlock & 1 spreadFromFace in placeGrowthIfPossible, got " + setHits + "/" + faceSpreadHits);
        }

        MethodNode pl = reqMethod(cn, "place", PLACE_DESC);
        int randSpreadHits = 0;
        for (AbstractInsnNode n : pl.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && m.owner.equals(SPREADER) && m.name.equals("spreadFromRandomFaceTowardRandomDirection") && m.desc.equals(SPREAD_RAND_DESC)) {
                pl.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$safeSpreadRandom", SAFE_SPREAD_RAND_DESC, false));
                randSpreadHits++;
            }
        }
        if (randSpreadHits != 1) {
            throw new IllegalStateException("Expected 1 spreadFromRandomFace in place, got " + randSpreadHits);
        }

        if (!isAlreadyPatched(cn)) {
            throw new IllegalStateException("Post-patch verification failed on " + OWNER);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Full ASM CheckClassAdapter + BasicVerifier validation.
        ClassNode verifyNode = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(verifyNode, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : verifyNode.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verifyNode.name, mn);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inClass = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(inClass);
        if (mode.equals("check")) {
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            if (isAlreadyPatched(cn)) {
                System.out.println("ALREADY_PATCHED " + OWNER);
                System.exit(0);
            } else {
                System.out.println("PENDING " + OWNER);
                System.exit(1);
            }
        } else if (mode.equals("apply")) {
            Path outClass = Path.of(args[2]);
            byte[] patched = patchClass(raw);
            if (patched == null) {
                System.out.println("ALREADY_PATCHED " + OWNER);
                System.exit(0);
            }
            Files.write(outClass, patched);
            System.out.println("PATCHED " + OWNER + " bytes=" + patched.length);
            System.exit(0);
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def find_asm_cp(asm_dir: Path) -> str:
    jars = sorted(asm_dir.rglob("*.jar"))
    need = ("asm-", "asm-tree-", "asm-analysis-", "asm-util-", "asm-commons-")
    selected = [str(j) for j in jars if any(k in j.name for k in need)]
    if len(selected) < 4:
        raise RuntimeError(f"Missing OW2 ASM jars under {asm_dir}: found {selected}")
    return os.pathsep.join(selected)


def compile_java_patcher(jdk_bin: Path, asm_cp: str, work_dir: Path) -> str:
    src = work_dir / "PatchSuppBarnaclesV25.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    javac = str(jdk_bin / ("javac.exe" if os.name == "nt" else "javac"))
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
    return f"{work_dir}{os.pathsep}{asm_cp}"


def check_zip_integrity(jar_path: Path) -> tuple[str | None, int, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        for info in z.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(info.filename)
    return tz, dups, bad_jij


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(f".{jar_path.name}.tmp-{os.getpid()}")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements[info.filename] if info.filename in replacements else zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=DETERMINISTIC_ZIP_DATE)
                out_info.external_attr = info.external_attr
                out_info.compress_type = (
                    zipfile.ZIP_STORED
                    if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                    else info.compress_type
                )
                zout.writestr(out_info, data)
        tz, dups, bad_jij = check_zip_integrity(tmp_path)
        if tz is not None or dups != 0 or bad_jij:
            raise RuntimeError(f"Output JAR check failed: testzip={tz} dups={dups} bad_jij={bad_jij}")
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_mode(jar_path: Path, mode: str, asm_dir: Path, jdk_bin: Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: Missing {TARGET_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        raw_bytes = z.read(TARGET_CLASS)

    java_exe = str(jdk_bin / ("java.exe" if os.name == "nt" else "java"))
    asm_cp = find_asm_cp(asm_dir)
    with tempfile.TemporaryDirectory(prefix="supp_barnacles_") as td:
        work_dir = Path(td)
        cp = compile_java_patcher(jdk_bin, asm_cp, work_dir)
        in_file = work_dir / "in.class"
        out_file = work_dir / "out.class"
        in_file.write_bytes(raw_bytes)
        if mode == "check":
            proc = subprocess.run(
                [java_exe, "-cp", cp, "PatchSuppBarnaclesV25", "check", str(in_file)],
                capture_output=True,
                text=True,
            )
            if proc.stdout:
                print(proc.stdout.strip())
            if proc.stderr:
                print(proc.stderr.strip(), file=sys.stderr)
            return proc.returncode
        elif mode == "apply":
            proc = subprocess.run(
                [java_exe, "-cp", cp, "PatchSuppBarnaclesV25", "apply", str(in_file), str(out_file)],
                capture_output=True,
                text=True,
            )
            if proc.stdout:
                print(proc.stdout.strip())
            if proc.stderr:
                print(proc.stderr.strip(), file=sys.stderr)
            if proc.returncode != 0:
                return proc.returncode
            if out_file.exists():
                rewrite_jar_atomic(jar_path, {TARGET_CLASS: out_file.read_bytes()})
            return 0
        else:
            raise ValueError(f"Unknown mode: {mode}")


def run_self_test(jar_path: Path, asm_dir: Path, jdk_bin: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="supp_barnacles_selftest_") as td:
        td_path = Path(td)
        copy1 = td_path / "copy1.jar"
        copy2 = td_path / "copy2.jar"
        neg_jar = td_path / "neg.jar"
        shutil.copy2(jar_path, copy1)
        shutil.copy2(jar_path, copy2)

        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg_jar, "w") as zout:
            for info in zin.infolist():
                if info.filename != TARGET_CLASS:
                    zout.writestr(info, zin.read(info.filename))

        r0 = run_mode(copy1, "check", asm_dir, jdk_bin)
        r1 = run_mode(copy1, "apply", asm_dir, jdk_bin)
        chk1 = run_mode(copy1, "check", asm_dir, jdk_bin)
        sha1 = sha256_file(copy1)

        r2 = run_mode(copy1, "apply", asm_dir, jdk_bin)
        sha2 = sha256_file(copy1)

        r3 = run_mode(copy2, "apply", asm_dir, jdk_bin)
        sha3 = sha256_file(copy2)

        r_neg = run_mode(neg_jar, "check", asm_dir, jdk_bin)
        tz, dups, bad_jij = check_zip_integrity(copy1)

        idem = r1 == 0 and chk1 == 0 and r2 == 0 and sha1 == sha2
        det = r3 == 0 and sha1 == sha3
        neg = r_neg == 2
        ok = idem and det and neg and tz is None and dups == 0 and not bad_jij
        print(
            f"SELF_TEST r0={r0} r1={r1} chk1={chk1} r2={r2} r3={r3} r_neg={r_neg} "
            f"IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha1}"
        )
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    group.add_argument("--self-test", action="store_true")
    parser.add_argument("--jar", type=Path, default=None)
    parser.add_argument("positional_jar", nargs="?", type=Path, default=None)
    parser.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    parser.add_argument("--jdk-bin", type=Path, default=DEFAULT_JDK_BIN)
    args = parser.parse_args()

    jar_path = args.jar or args.positional_jar or DEFAULT_TARGET_JAR
    if args.self_test:
        return run_self_test(jar_path, args.asm_dir, args.jdk_bin)
    return run_mode(jar_path, "check" if args.check else "apply", args.asm_dir, args.jdk_bin)


if __name__ == "__main__":
    sys.exit(main())
