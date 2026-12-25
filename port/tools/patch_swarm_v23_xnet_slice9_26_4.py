#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for McJty-Suite-26.4.jar (Slice 9: XNet & XNet Gases).

Fixes (3 target classes + 1 helper):
1. mcjty/xnet/modules/cables/client/CableWorldRenderer:
   - Replaces the 41x41x41 (68,921 BlockPos.offset + 68,921 ClientLevel.getBlockState PER FRAME)
     triple loop in renderCables() with a zero-alloc loaded-chunk section scan
     (getChunkNow + hasOnlyAir() + maybeHas(isCableState) palette check), allocating BlockPos
     ONLY for actual GenericCableBlock blocks found.
   - Replaces per-cable `new PoseStack()` allocation in lambda$renderCables$0 with a ThreadLocal<PoseStack>.
2. mcjty/xnet/multiblock/XNetWirelessChannels:
   - Eliminates unconditional per-tick `new HashSet<>()` allocations (1 outer + 1 per channel)
     in tick() when no routers expire (lazy-allocates only on first removal).
3. terrails/xnetgases/module/chemical/ChemicalChannelSettings:
   - Caches ChannelMode.values() array and bounds-checks the map-decoded mode index in update()
     (falls back to ChannelMode.DISTRIBUTE instead of throwing ArrayIndexOutOfBoundsException).

OW2 ASM 9.x EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames + CheckClassAdapter + BasicVerifier.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\McJty-Suite-26.4.jar")

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchXNetSlice9 {
    private static final String HELPER = "mcjty/xnet/OalgoXNetSlice9Helper";
    private static final String CWR = "mcjty/xnet/modules/cables/client/CableWorldRenderer";
    private static final String WCH = "mcjty/xnet/multiblock/XNetWirelessChannels";
    private static final String CCS = "terrails/xnetgases/module/chemical/ChemicalChannelSettings";
    private static final String CMODE = "terrails/xnetgases/module/chemical/enums/ChannelMode";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String LOCAL_PLAYER = "net/minecraft/client/player/LocalPlayer";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String CHUNK_SRC = "net/minecraft/world/level/chunk/ChunkSource";
    private static final String LEVEL_CHUNK = "net/minecraft/world/level/chunk/LevelChunk";
    private static final String SECTION = "net/minecraft/world/level/chunk/LevelChunkSection";
    private static final String GEN_CABLE = "mcjty/xnet/modules/cables/blocks/GenericCableBlock";
    private static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String EVENT = "net/neoforged/neoforge/client/event/SubmitCustomGeometryEvent";
    private static final String MC = "net/minecraft/client/Minecraft";

    private static byte[] buildHelper() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "CHEMICAL_MODES", "[L" + CMODE + ";", null, null));
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "CABLE_PREDICATE", "Ljava/util/function/Predicate;", null, null));
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "SCRATCH_POSE", "Ljava/lang/ThreadLocal;", null, null));

        // private <init>()
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // public static boolean isCableState(BlockState state)
        MethodNode pred = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isCableState", "(L" + BLOCK_STATE + ";)Z", null, null);
        pred.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pred.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        pred.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, GEN_CABLE));
        pred.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(pred);

        // public static PoseStack getScratchPose()
        MethodNode gp = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getScratchPose", "()L" + POSE_STACK + ";", null, null);
        gp.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "SCRATCH_POSE", "Ljava/lang/ThreadLocal;"));
        gp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        gp.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, POSE_STACK));
        gp.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gp);

        // public static ChannelMode getChemicalMode(int idx)
        MethodNode gm = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getChemicalMode", "(I)L" + CMODE + ";", null, null);
        LabelNode bad = new LabelNode();
        gm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        gm.instructions.add(new JumpInsnNode(Opcodes.IFLT, bad));
        gm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        gm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "CHEMICAL_MODES", "[L" + CMODE + ";"));
        gm.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        gm.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, bad));
        gm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "CHEMICAL_MODES", "[L" + CMODE + ";"));
        gm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        gm.instructions.add(new InsnNode(Opcodes.AALOAD));
        gm.instructions.add(new InsnNode(Opcodes.ARETURN));
        gm.instructions.add(bad);
        gm.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[0]));
        gm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CMODE, "DISTRIBUTE", "L" + CMODE + ";"));
        gm.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gm);

        // public static PoseStack newPoseStack() (bootstrap target for ThreadLocal.withInitial)
        MethodNode np = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "newPoseStack", "()L" + POSE_STACK + ";", null, null);
        np.instructions.add(new TypeInsnNode(Opcodes.NEW, POSE_STACK));
        np.instructions.add(new InsnNode(Opcodes.DUP));
        np.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, POSE_STACK, "<init>", "()V", false));
        np.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(np);

        // public static List<BlockPos> findNearbyCables(Level level, BlockPos center, int radius)
        // Only allocates a List/BlockPos when a section actually contains a GenericCableBlock!
        MethodNode find = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "findNearbyCables",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";I)Ljava/util/List;",
            null, null
        );
        // locals: 0=level, 1=center, 2=r, 3=minX, 4=maxX, 5=minY, 6=maxY, 7=minZ, 8=maxZ,
        //         9=out, 10=minCX, 11=maxCX, 12=minCZ, 13=maxCZ, 14=cx, 15=cz,
        //         16=chunk, 17=sections, 18=sy, 19=maxSY, 20=secIdx, 21=sec,
        //         22=sx0, 23=sx1, 24=sy0, 25=sy1, 26=sz0, 27=sz1, 28=x, 29=y, 30=z
        InsnList il = find.instructions;
        LabelNode lCx = new LabelNode(), lCxEnd = new LabelNode(), lCz = new LabelNode(), lCzNext = new LabelNode(), lCzEnd = new LabelNode();
        LabelNode lSy = new LabelNode(), lSyNext = new LabelNode(), lSyEnd = new LabelNode();
        LabelNode lX = new LabelNode(), lXEnd = new LabelNode(), lY = new LabelNode(), lYEnd = new LabelNode();
        LabelNode lZ = new LabelNode(), lZNext = new LabelNode(), lZEnd = new LabelNode();
        LabelNode lHasList = new LabelNode(), lClampMin = new LabelNode(), lClampMax = new LabelNode();
        LabelNode lRet = new LabelNode();

        // minX/maxX
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.IADD)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        // minY/maxY clamped to level [getMinY, getMaxY]
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getMinY", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.IADD)); il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getMaxY", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        // minZ/maxZ
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.ISUB)); il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.IADD)); il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        // out = null
        il.add(new InsnNode(Opcodes.ACONST_NULL)); il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        // chunk bounds
        il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHR)); il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHR)); il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHR)); il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHR)); il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        // for (cx = minCX; cx <= maxCX; cx++)
        il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        Object[] fOuter = {LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lCx);
        il.add(new FrameNode(Opcodes.F_NEW, fOuter.length, fOuter, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new VarInsnNode(Opcodes.ILOAD, 11)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCxEnd));
        // for (cz = minCZ; cz <= maxCZ; cz++)
        il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        Object[] fCz = Arrays.copyOf(fOuter, 16); fCz[15] = Opcodes.INTEGER;
        il.add(lCz);
        il.add(new FrameNode(Opcodes.F_NEW, fCz.length, fCz, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15)); il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCzEnd));
        // chunk = level.getChunkSource().getChunkNow(cx, cz)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getChunkSource", "()L" + CHUNK_SRC + ";", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_SRC, "getChunkNow", "(II)L" + LEVEL_CHUNK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 16));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16)); il.add(new JumpInsnNode(Opcodes.IFNULL, lCzNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_CHUNK, "getSections", "()[L" + SECTION + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 17));
        // sy = minY >> 4 .. maxY >> 4
        il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHR)); il.add(new VarInsnNode(Opcodes.ISTORE, 18));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHR)); il.add(new VarInsnNode(Opcodes.ISTORE, 19));
        Object[] fSy = Arrays.copyOf(fCz, 20);
        fSy[16] = LEVEL_CHUNK; fSy[17] = "[L" + SECTION + ";"; fSy[18] = Opcodes.INTEGER; fSy[19] = Opcodes.INTEGER;
        il.add(lSy);
        il.add(new FrameNode(Opcodes.F_NEW, fSy.length, fSy, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18)); il.add(new VarInsnNode(Opcodes.ILOAD, 19)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lSyEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getSectionIndexFromSectionY", "(I)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 20));
        il.add(new VarInsnNode(Opcodes.ILOAD, 20)); il.add(new JumpInsnNode(Opcodes.IFLT, lSyNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 20)); il.add(new VarInsnNode(Opcodes.ALOAD, 17)); il.add(new InsnNode(Opcodes.ARRAYLENGTH)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSyNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17)); il.add(new VarInsnNode(Opcodes.ILOAD, 20)); il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 21));
        il.add(new VarInsnNode(Opcodes.ALOAD, 21)); il.add(new JumpInsnNode(Opcodes.IFNULL, lSyNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SECTION, "hasOnlyAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSyNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "CABLE_PREDICATE", "Ljava/util/function/Predicate;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SECTION, "maybeHas", "(Ljava/util/function/Predicate;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSyNext));
        // Compute intersection bounds inside this 16x16x16 section
        il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 22));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHL)); il.add(new IntInsnNode(Opcodes.BIPUSH, 15)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 23));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new VarInsnNode(Opcodes.ILOAD, 18)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 24));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new VarInsnNode(Opcodes.ILOAD, 18)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHL)); il.add(new IntInsnNode(Opcodes.BIPUSH, 15)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 25));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new VarInsnNode(Opcodes.ILOAD, 15)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 26));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new VarInsnNode(Opcodes.ILOAD, 15)); il.add(new InsnNode(Opcodes.ICONST_4)); il.add(new InsnNode(Opcodes.ISHL)); il.add(new IntInsnNode(Opcodes.BIPUSH, 15)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 27));
        // x, y, z loops
        Object[] fX = Arrays.copyOf(fSy, 29);
        fX[20] = Opcodes.INTEGER; fX[21] = SECTION;
        for (int k = 22; k <= 28; k++) fX[k] = Opcodes.INTEGER;
        Object[] fY = Arrays.copyOf(fX, 30); fY[29] = Opcodes.INTEGER;
        Object[] fZ = Arrays.copyOf(fY, 31); fZ[30] = Opcodes.INTEGER;

        il.add(new VarInsnNode(Opcodes.ILOAD, 22)); il.add(new VarInsnNode(Opcodes.ISTORE, 28));
        il.add(lX);
        il.add(new FrameNode(Opcodes.F_NEW, fX.length, fX, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 28)); il.add(new VarInsnNode(Opcodes.ILOAD, 23)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lXEnd));
        il.add(new VarInsnNode(Opcodes.ILOAD, 24)); il.add(new VarInsnNode(Opcodes.ISTORE, 29));
        il.add(lY);
        il.add(new FrameNode(Opcodes.F_NEW, fY.length, fY, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 29)); il.add(new VarInsnNode(Opcodes.ILOAD, 25)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lYEnd));
        il.add(new VarInsnNode(Opcodes.ILOAD, 26)); il.add(new VarInsnNode(Opcodes.ISTORE, 30));
        il.add(lZ);
        il.add(new FrameNode(Opcodes.F_NEW, fZ.length, fZ, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 30)); il.add(new VarInsnNode(Opcodes.ILOAD, 27)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lZEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 28)); il.add(new IntInsnNode(Opcodes.BIPUSH, 15)); il.add(new InsnNode(Opcodes.IAND));
        il.add(new VarInsnNode(Opcodes.ILOAD, 29)); il.add(new IntInsnNode(Opcodes.BIPUSH, 15)); il.add(new InsnNode(Opcodes.IAND));
        il.add(new VarInsnNode(Opcodes.ILOAD, 30)); il.add(new IntInsnNode(Opcodes.BIPUSH, 15)); il.add(new InsnNode(Opcodes.IAND));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SECTION, "getBlockState", "(III)L" + BLOCK_STATE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, GEN_CABLE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lZNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9)); il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasList));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList")); il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(lHasList);
        il.add(new FrameNode(Opcodes.F_NEW, fZ.length, fZ, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new TypeInsnNode(Opcodes.NEW, BLOCK_POS)); il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 28)); il.add(new VarInsnNode(Opcodes.ILOAD, 29)); il.add(new VarInsnNode(Opcodes.ILOAD, 30));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLOCK_POS, "<init>", "(III)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lZNext);
        il.add(new FrameNode(Opcodes.F_NEW, fZ.length, fZ, 0, new Object[0]));
        il.add(new IincInsnNode(30, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lZ));
        il.add(lZEnd);
        il.add(new FrameNode(Opcodes.F_NEW, fY.length, fY, 0, new Object[0]));
        il.add(new IincInsnNode(29, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lY));
        il.add(lYEnd);
        il.add(new FrameNode(Opcodes.F_NEW, fX.length, fX, 0, new Object[0]));
        il.add(new IincInsnNode(28, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lX));
        il.add(lXEnd);
        il.add(lSyNext);
        il.add(new FrameNode(Opcodes.F_NEW, fSy.length, fSy, 0, new Object[0]));
        il.add(new IincInsnNode(18, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lSy));
        il.add(lSyEnd);
        il.add(lCzNext);
        il.add(new FrameNode(Opcodes.F_NEW, fCz.length, fCz, 0, new Object[0]));
        il.add(new IincInsnNode(15, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lCz));
        il.add(lCzEnd);
        il.add(new FrameNode(Opcodes.F_NEW, fOuter.length, fOuter, 0, new Object[0]));
        il.add(new IincInsnNode(14, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, lCx));
        il.add(lCxEnd);
        il.add(new FrameNode(Opcodes.F_NEW, fOuter.length, fOuter, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, fOuter.length, fOuter, 0, new Object[0]));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(find);

        // <clinit>
        MethodNode cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CMODE, "values", "()[L" + CMODE + ";", false));
        cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "CHEMICAL_MODES", "[L" + CMODE + ";"));
        Handle bsm = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
            false
        );
        cl.instructions.add(new InvokeDynamicInsnNode(
            "test",
            "()Ljava/util/function/Predicate;",
            bsm,
            Type.getType("(Ljava/lang/Object;)Z"),
            new Handle(Opcodes.H_INVOKESTATIC, HELPER, "isCableState", "(L" + BLOCK_STATE + ";)Z", false),
            Type.getType("(L" + BLOCK_STATE + ";)Z")
        ));
        cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "CABLE_PREDICATE", "Ljava/util/function/Predicate;"));
        cl.instructions.add(new InvokeDynamicInsnNode(
            "get",
            "()Ljava/util/function/Supplier;",
            bsm,
            Type.getType("()Ljava/lang/Object;"),
            new Handle(Opcodes.H_INVOKESTATIC, HELPER, "newPoseStack", "()L" + POSE_STACK + ";", false),
            Type.getType("()L" + POSE_STACK + ";")
        ));
        cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/ThreadLocal", "withInitial", "(Ljava/util/function/Supplier;)Ljava/lang/ThreadLocal;", false));
        cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "SCRATCH_POSE", "Ljava/lang/ThreadLocal;"));
        cl.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(cl);

        return emitAndVerify(cn);
    }

    private static byte[] emitAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(vcn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (Exception e) {
                throw new RuntimeException("BasicVerifier failed: " + vcn.name + "." + mn.name + mn.desc + ": " + e, e);
            }
        }
        return out;
    }

    private static ClassNode read(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static void patchCableWorldRenderer(ClassNode cn) {
        // 1. Replace the 41x41x41 triple loop in renderCables with findNearbyCables iteration
        MethodNode mn = findMethod(cn, "renderCables", "(L" + EVENT + ";L" + MC + ";)V");
        AbstractInsnNode loopStart = null;
        AbstractInsnNode bodyStart = null;
        LabelNode continueLabel = null;
        LabelNode exitLabel = null;
        // Find `bipush -20; istore 6` and the following `player.blockPosition().offset(...)`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (loopStart == null && n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == -20) {
                loopStart = n;
            }
            if (loopStart != null && n instanceof MethodInsnNode m && BLOCK_POS.equals(m.owner) && "offset".equals(m.name)) {
                // Next is astore 9, then level.getBlockState(pos)
                bodyStart = n.getNext().getNext();
                break;
            }
        }
        // Find the popPose() at the end of renderCables to identify exit label
        for (AbstractInsnNode n = mn.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n instanceof MethodInsnNode m && POSE_STACK.equals(m.owner) && "popPose".equals(m.name)) {
                AbstractInsnNode p = n.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                if (p instanceof LabelNode) {
                    // Find label of iinc 8, 1
                    exitLabel = (LabelNode) p;
                }
                break;
            }
        }
        AbstractInsnNode iinc8 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IincInsnNode ii && ii.var == 8 && ii.incr == 1) {
                iinc8 = n;
                AbstractInsnNode p = n.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                if (p instanceof LabelNode) continueLabel = (LabelNode) p;
                break;
            }
        }
        if (loopStart == null || bodyStart == null || continueLabel == null || iinc8 == null) {
            throw new IllegalStateException("CableWorldRenderer loop pattern not found");
        }
        // Find end of all 3 loop increments (right before popPose label)
        AbstractInsnNode afterLoops = iinc8;
        while (afterLoops != null && !(afterLoops instanceof MethodInsnNode m && POSE_STACK.equals(m.owner) && "popPose".equals(m.name))) {
            afterLoops = afterLoops.getNext();
        }
        if (afterLoops == null) throw new IllegalStateException("popPose not found");

        // Remove loopStart .. bodyStart-1 and replace with findNearbyCables loop header (using slots 6=list, 7=idx, 8=size, 9=pos)
        AbstractInsnNode cur = loopStart;
        while (cur != bodyStart) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        LabelNode iterLoop = new LabelNode();
        LabelNode iterDone = new LabelNode();
        InsnList hdr = new InsnList();
        hdr.add(new VarInsnNode(Opcodes.ALOAD, 4)); // ClientLevel
        hdr.add(new VarInsnNode(Opcodes.ALOAD, 2)); // LocalPlayer
        hdr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "blockPosition", "()L" + BLOCK_POS + ";", false));
        hdr.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        hdr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findNearbyCables", "(L" + LEVEL + ";L" + BLOCK_POS + ";I)Ljava/util/List;", false));
        hdr.add(new VarInsnNode(Opcodes.ASTORE, 6));
        hdr.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hdr.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hdr.add(new VarInsnNode(Opcodes.ISTORE, 8));
        hdr.add(new InsnNode(Opcodes.ICONST_0));
        hdr.add(new VarInsnNode(Opcodes.ISTORE, 7));
        hdr.add(iterLoop);
        Object[] hdrLocals = {EVENT, MC, PLAYER, POSE_STACK, LEVEL, "net/minecraft/world/phys/Vec3", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
        hdr.add(new FrameNode(Opcodes.F_NEW, hdrLocals.length, hdrLocals, 0, new Object[0]));
        hdr.add(new VarInsnNode(Opcodes.ILOAD, 7));
        hdr.add(new VarInsnNode(Opcodes.ILOAD, 8));
        hdr.add(new JumpInsnNode(Opcodes.IF_ICMPGE, iterDone));
        hdr.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hdr.add(new VarInsnNode(Opcodes.ILOAD, 7));
        hdr.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hdr.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
        hdr.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.insertBefore(bodyStart, hdr);

        // Replace iinc8 .. afterLoops-1 with iinc 7, 1; goto iterLoop; iterDone:
        AbstractInsnNode incCur = iinc8;
        while (incCur != afterLoops) {
            AbstractInsnNode nxt = incCur.getNext();
            if (incCur == continueLabel) { incCur = nxt; continue; }
            if (!(incCur instanceof LabelNode)) {
                mn.instructions.remove(incCur);
            }
            incCur = nxt;
        }
        // Remove any stray labels that came after iinc8 except the popPose target — easier: rewrite jumps targeting old exit labels
        InsnList tail = new InsnList();
        tail.add(new IincInsnNode(7, 1));
        tail.add(new JumpInsnNode(Opcodes.GOTO, iterLoop));
        tail.add(iterDone);
        tail.add(new FrameNode(Opcodes.F_NEW, hdrLocals.length, hdrLocals, 0, new Object[0]));
        tail.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.insertBefore(afterLoops, tail);

        // Remove any existing FrameNode (possibly after LineNumberNode) immediately following continueLabel
        AbstractInsnNode nxtCL = continueLabel.getNext();
        while (nxtCL instanceof LineNumberNode || nxtCL instanceof FrameNode) {
            AbstractInsnNode toRm = nxtCL;
            nxtCL = nxtCL.getNext();
            if (toRm instanceof FrameNode) mn.instructions.remove(toRm);
        }
        // Rewrite all FrameNodes between bodyStart and continueLabel to have List at slot 6
        boolean inBody = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n == bodyStart) inBody = true;
            if (n == continueLabel) {
                Object[] cLocals = {EVENT, MC, PLAYER, POSE_STACK, LEVEL, "net/minecraft/world/phys/Vec3", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
                mn.instructions.insert(continueLabel, new FrameNode(Opcodes.F_NEW, cLocals.length, cLocals, 0, new Object[0]));
                break;
            }
            if (inBody && n instanceof FrameNode fn && fn.local != null && fn.local.size() > 6) {
                fn.local.set(6, "java/util/List");
            }
        }
        // Remove any consecutive duplicate FrameNodes anywhere in renderCables (keeping the last/ours)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof FrameNode) {
                AbstractInsnNode scan = nx;
                while (scan instanceof LineNumberNode) scan = scan.getNext();
                if (scan instanceof FrameNode) {
                    mn.instructions.remove(n);
                }
            }
            n = nx;
        }
        // 2. Replace `new PoseStack(); dup; invokespecial <init>` in lambda$renderCables$0 with getScratchPose()
        MethodNode lam = findMethod(cn, "lambda$renderCables$0",
            "(Ljava/util/List;L" + BLOCK_POS + ";FFFLcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V");
        for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && POSE_STACK.equals(ti.desc)) {
                AbstractInsnNode dup = ti.getNext();
                AbstractInsnNode init = dup != null ? dup.getNext() : null;
                if (dup != null && dup.getOpcode() == Opcodes.DUP && init instanceof MethodInsnNode mi && "<init>".equals(mi.name)) {
                    lam.instructions.remove(dup);
                    lam.instructions.remove(init);
                    lam.instructions.set(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getScratchPose", "()L" + POSE_STACK + ";", false));
                    break;
                }
            }
        }
        // Remove unused FrameNodes from the removed loop increment area? Already clean. Let's make sure no jump targets a removed label.
        // Note: all `goto 406` already target `continueLabel`. And `tail` follows `continueLabel`.
        // Re-verify FrameNodes immediately before `popPose` -> `iterDone`'s frame is valid!
        mn.localVariables = null;
        // Remove stale labels in `afterLoops` gap by rewriting any FrameNode right after `iterDone`
        for (AbstractInsnNode n = iterDone.getNext(); n != null && n != afterLoops; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof FrameNode && n != iterDone.getNext()) mn.instructions.remove(n);
            n = nxt;
        }
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) {
            n = n.getNext();
        }
        return n;
    }

    private static void patchXNetWirelessChannels(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "(L" + LEVEL + ";I)V");
        // Lazy-allocate outer Set (slot 4) and inner Set (slot 8) only on first add()
        boolean outerDone = false, innerDone = false;
        List<AbstractInsnNode> all = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) all.add(n);
        for (AbstractInsnNode n : all) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/HashSet".equals(ti.desc)) {
                AbstractInsnNode dup = nextReal(ti);
                AbstractInsnNode init = dup != null ? nextReal(dup) : null;
                AbstractInsnNode store = init != null ? nextReal(init) : null;
                if (store instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE && (sv.var == 4 || sv.var == 8)) {
                    mn.instructions.remove(dup);
                    mn.instructions.remove(init);
                    mn.instructions.set(ti, new InsnNode(Opcodes.ACONST_NULL));
                    if (sv.var == 4) outerDone = true;
                    if (sv.var == 8) innerDone = true;
                }
            }
        }
        if (!outerDone || !innerDone) throw new IllegalStateException("HashSet allocs not found in XNetWirelessChannels.tick outer=" + outerDone + " inner=" + innerDone);

        List<AbstractInsnNode> snapshot = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) snapshot.add(n);
        for (AbstractInsnNode n : snapshot) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && (v.var == 4 || v.var == 8)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof MethodInsnNode m && "java/util/Set".equals(m.owner) && "iterator".equals(m.name) && v.var == 8) {
                    LabelNode skip = null;
                    for (AbstractInsnNode s = m.getNext(); s != null; s = s.getNext()) {
                        if (s instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ALOAD && sv.var == 7
                                && nextReal(sv) instanceof MethodInsnNode gm && "getRouters".equals(gm.name)) {
                            AbstractInsnNode p = s.getPrevious();
                            while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                            if (p instanceof LabelNode ln) { skip = ln; break; }
                        }
                    }
                    if (skip == null) throw new IllegalStateException("inner skip label not found");
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    g.add(new JumpInsnNode(Opcodes.IFNULL, skip));
                    mn.instructions.insertBefore(v, g);
                } else if (nx instanceof MethodInsnNode m && "java/util/Set".equals(m.owner) && "isEmpty".equals(m.name) && v.var == 4) {
                    LabelNode retLbl = null;
                    for (AbstractInsnNode s = m.getNext(); s != null; s = s.getNext()) {
                        if (s instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IFNE) {
                            retLbl = jj.label;
                            break;
                        }
                    }
                    if (retLbl == null) throw new IllegalStateException("outer skip label not found");
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    g.add(new JumpInsnNode(Opcodes.IFNULL, retLbl));
                    mn.instructions.insertBefore(v, g);
                } else if (nx instanceof VarInsnNode vNext && vNext.getOpcode() == Opcodes.ALOAD && (vNext.var == 10 || vNext.var == 6)) {
                    boolean isAdd = false;
                    AbstractInsnNode s = vNext;
                    for (int k = 0; k < 5 && s != null; k++) {
                        if (s instanceof MethodInsnNode m && "java/util/Set".equals(m.owner) && "add".equals(m.name)) { isAdd = true; break; }
                        s = s.getNext();
                    }
                    if (isAdd) {
                        LabelNode ok = new LabelNode();
                        InsnList init = new InsnList();
                        init.add(new VarInsnNode(Opcodes.ALOAD, v.var));
                        init.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                        init.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
                        init.add(new InsnNode(Opcodes.DUP));
                        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
                        init.add(new VarInsnNode(Opcodes.ASTORE, v.var));
                        init.add(ok);
                        mn.instructions.insertBefore(v, init);
                        Object[] locals;
                        if (v.var == 8) {
                            locals = new Object[]{WCH, LEVEL, Opcodes.INTEGER, "mcjty/xnet/multiblock/XNetBlobData", "java/util/Set", "java/util/Iterator", "java/util/Map$Entry", WCH + "$WirelessChannelInfo", "java/util/Set", "java/util/Iterator", "java/util/Map$Entry", WCH + "$WirelessRouterInfo", Opcodes.INTEGER};
                        } else {
                            locals = new Object[]{WCH, LEVEL, Opcodes.INTEGER, "mcjty/xnet/multiblock/XNetBlobData", "java/util/Set", "java/util/Iterator", "java/util/Map$Entry", WCH + "$WirelessChannelInfo", "java/util/Set"};
                        }
                        mn.instructions.insert(ok, new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
                    }
                }
            }
        }
        mn.localVariables = null;
    }

    private static void patchChemicalChannelSettings(ClassNode cn) {
        MethodNode mn = findMethod(cn, "update", "(Ljava/util/Map;)V");
        AbstractInsnNode vals = null, aaload = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && CMODE.equals(m.owner) && "values".equals(m.name)) vals = n;
            if (vals != null && n.getOpcode() == Opcodes.AALOAD) { aaload = n; break; }
        }
        if (vals == null || aaload == null) throw new IllegalStateException("ChannelMode.values()[idx] not found");
        mn.instructions.remove(vals);
        mn.instructions.set(aaload, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getChemicalMode", "(I)L" + CMODE + ";", false));
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jar = Path.of(args[1]);
        Path outDir = args.length > 2 ? Path.of(args[2]) : null;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            boolean hasHelper = zf.getEntry(HELPER + ".class") != null;
            if ("check".equals(mode)) {
                System.out.println(hasHelper ? "PATCHED" : "UNPATCHED");
                return;
            }
            if (hasHelper) {
                System.out.println("ALREADY_PATCHED");
                return;
            }
            Files.createDirectories(outDir);
            Files.write(outDir.resolve((HELPER + ".class").replace('/', '_')), buildHelper());

            ClassNode cwr = read(zf.getInputStream(zf.getEntry(CWR + ".class")).readAllBytes());
            patchCableWorldRenderer(cwr);
            Files.write(outDir.resolve((CWR + ".class").replace('/', '_')), emitAndVerify(cwr));

            ClassNode wch = read(zf.getInputStream(zf.getEntry(WCH + ".class")).readAllBytes());
            patchXNetWirelessChannels(wch);
            Files.write(outDir.resolve((WCH + ".class").replace('/', '_')), emitAndVerify(wch));

            ClassNode ccs = read(zf.getInputStream(zf.getEntry(CCS + ".class")).readAllBytes());
            patchChemicalChannelSettings(ccs);
            Files.write(outDir.resolve((CCS + ".class").replace('/', '_')), emitAndVerify(ccs));
            System.out.println("PATCHED");
        }
    }
}
"""


def compile_helper(td: Path, asm_cp: str) -> Path:
    src = td / "PatchXNetSlice9.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    out = td / "classes"
    out.mkdir()
    subprocess.check_call([find_java_tool("javac"), "-cp", asm_cp, "-d", str(out), str(src)])
    return out


def add_new_entries_atomic(jar_path: Path, replacements: dict[str, bytes], new_entries: dict[str, bytes]) -> None:
    tmp = jar_path.with_name(jar_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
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
                for name, data in sorted(new_entries.items()):
                    oi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                    oi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(oi, data)
        verify_zip_integrity(tmp)
        os.replace(tmp, jar_path)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


def process_jar(jar: Path, check: bool, helper_dir: Path, asm_cp: str) -> str:
    cp = str(helper_dir) + os.pathsep + asm_cp
    if check:
        return subprocess.check_output([find_java_tool("java"), "-cp", cp, "PatchXNetSlice9", "check", str(jar)], text=True).strip()
    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td) / "out"
        st = subprocess.check_output([find_java_tool("java"), "-cp", cp, "PatchXNetSlice9", "apply", str(jar), str(out_dir)], text=True).strip()
        if st != "PATCHED":
            return st
        with zipfile.ZipFile(jar, "r") as zf:
            existing = set(zf.namelist())
        reps: dict[str, bytes] = {}
        news: dict[str, bytes] = {}
        for f in sorted(out_dir.glob("*.class")):
            entry = f.stem.replace("_", "/") + ".class"
            if entry in existing:
                reps[entry] = f.read_bytes()
            else:
                news[entry] = f.read_bytes()
        for name in news:
            if not name.endswith("OalgoXNetSlice9Helper.class"):
                raise RuntimeError(f"Unexpected new class entry: {name}")
        add_new_entries_atomic(jar, reps, news)
        return "PATCHED"


def self_test(jar: Path, helper_dir: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        t1 = Path(td) / "t1.jar"
        t2 = Path(td) / "t2.jar"
        neg = Path(td) / "neg.jar"
        t1.write_bytes(jar.read_bytes())
        t2.write_bytes(jar.read_bytes())
        with zipfile.ZipFile(neg, "w") as z:
            z.writestr("dummy.txt", b"not xnet")
        r0 = process_jar(t1, True, helper_dir, asm_cp)
        r1 = process_jar(t1, False, helper_dir, asm_cp)
        chk = process_jar(t1, True, helper_dir, asm_cp)
        h1 = sha256_file(t1)
        r2 = process_jar(t1, False, helper_dir, asm_cp)
        h2 = sha256_file(t1)
        r1b = process_jar(t2, False, helper_dir, asm_cp)
        h3 = sha256_file(t2)
        idem = (r2 == "ALREADY_PATCHED" and h1 == h2)
        det = (r1 == "PATCHED" and r1b == "PATCHED" and h1 == h3)
        try:
            process_jar(neg, False, helper_dir, asm_cp)
            neg_ok = False
        except Exception:
            neg_ok = True
        with zipfile.ZipFile(t1, "r") as z:
            tz = z.testzip()
            bad_jij = sum(1 for i in z.infolist() if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar") and i.compress_type != zipfile.ZIP_STORED)
        classes = [
            "mcjty.xnet.OalgoXNetSlice9Helper",
            "mcjty.xnet.modules.cables.client.CableWorldRenderer",
            "mcjty.xnet.multiblock.XNetWirelessChannels",
            "terrails.xnetgases.module.chemical.ChemicalChannelSettings",
        ]
        jp_err = 0 if subprocess.run([find_java_tool("javap"), "-cp", str(t1), "-p", "-c", "-v"] + classes, capture_output=True).returncode == 0 else 1
        print(f"r0={r0} r1={r1} chk={chk} r2={r2} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} bad_jij={bad_jij} javap_err={jp_err} sha256={h1}")
        return 0 if (idem and det and neg_ok and tz is None and bad_jij == 0 and jp_err == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"JAR not found: {args.jar}", file=sys.stderr)
        return 2
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory() as td:
        hd = compile_helper(Path(td), asm_cp)
        if args.self_test:
            return self_test(args.jar, hd, asm_cp)
        st = process_jar(args.jar, args.check, hd, asm_cp)
        print(st)
        if args.check:
            return 0 if st == "PATCHED" else 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
