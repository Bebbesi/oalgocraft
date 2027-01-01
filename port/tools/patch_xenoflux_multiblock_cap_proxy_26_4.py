#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for TechPower-Suite-26.4.jar:
Forward Fluid, Energy, and Item capabilities from all formed XenoFlux multiblock
casing and glass shell blocks (`CtmCasingBlock` and `CyberMachineGlassBlock`) to
their owning `AbstractMultiblockControllerBE`.

Root cause:
  In XenoFlux, `XenoMachineModule.registerCapabilities` registers `Capabilities.Fluid.BLOCK`,
  `Capabilities.Energy.BLOCK`, and `Capabilities.Item.BLOCK` ONLY on the single controller
  BlockEntity (`xenoflux:alloy_foundry`, `magma_press`, `quantum_crucible`, etc.), while
  none of the 11 `CtmCasingBlock` tiers or `CyberMachineGlassBlock` expose any capability
  and the mod defines no hatch/port blocks. Because formed multiblocks are 3x3x3+ structures
  rendered as a single full-scale machine, pipes and cables placed on the sides, back, top,
  or bottom of any formed XenoFlux multiblock fail to connect.

Bytecode fix (ClassWriter(COMPUTE_MAXS) + explicit FrameNodes + CheckClassAdapter/BasicVerifier):
  - Synthesize `com/triptech/xenoflux/multiblock/OalgoXenoMultiblockCapProxy` implementing
    `IBlockCapabilityProvider` with:
      * Per-Level `WeakHashMap<Level, ConcurrentHashMap<Long, BlockPos>>` shell->controller cache.
      * Self-healing chunk BlockEntity scan (never force-loads chunks, works identically on
        client and server for all multiblock sizes) on cache miss.
      * Re-entrancy guard via `ThreadLocal<Boolean>`.
      * `onControllerShellUpdate(Level, BlockPos, List<BlockPos>, boolean)` updating cache,
        invalidating block capabilities, and notifying neighbors on form/unform.
      * `registerAll(RegisterCapabilitiesEvent)` registering Fluid, Energy, and Item block
        capabilities on all bound `XenoMultiblockModule.ALL_CASINGS` + `CYBER_MACHINE_GLASS`.
  - Hook `XenoMachineModule.registerCapabilities(RegisterCapabilitiesEvent)` to call
    `OalgoXenoMultiblockCapProxy.registerAll(event)`.
  - Hook `AbstractMultiblockControllerBE.propagateCtmFormed(Level, boolean)` to call
    `OalgoXenoMultiblockCapProxy.onControllerShellUpdate(level, this.worldPosition, this.formedCasingPositions, formed)`.

Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, META-INF/jarjar/*.jar and
existing stored entries kept ZIP_STORED, stale signatures stripped.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import atomic_replace, find_asm_classpath, find_java_tool, is_signature_entry, sha256_file

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

MACHINE_MOD_CLS = "com/triptech/xenoflux/machine/XenoMachineModule.class"
CTRL_BE_CLS = "com/triptech/xenoflux/multiblock/AbstractMultiblockControllerBE.class"
PROXY_CLS = "com/triptech/xenoflux/multiblock/OalgoXenoMultiblockCapProxy.class"

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class XenoMultiblockCapProxyPatcher implements Opcodes {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String MACHINE_MOD = "com/triptech/xenoflux/machine/XenoMachineModule";
    static final String MB_MOD = "com/triptech/xenoflux/multiblock/XenoMultiblockModule";
    static final String CTRL_BE = "com/triptech/xenoflux/multiblock/AbstractMultiblockControllerBE";
    static final String CASING_BLK = "com/triptech/xenoflux/multiblock/CtmCasingBlock";
    static final String PATTERN = "com/triptech/xenoflux/multiblock/MultiblockPattern";
    static final String WORLD_CELL = PATTERN + "$WorldCell";
    static final String PATTERN_CELL = PATTERN + "$PatternCell";
    static final String PROXY = "com/triptech/xenoflux/multiblock/OalgoXenoMultiblockCapProxy";

    static final String MARKER = "oalgo$xenoMultiblockCapProxy26";

    static final String REG_CAP_EVT = "net/neoforged/neoforge/capabilities/RegisterCapabilitiesEvent";
    static final String BLOCK_CAP = "net/neoforged/neoforge/capabilities/BlockCapability";
    static final String IBCP = "net/neoforged/neoforge/capabilities/IBlockCapabilityProvider";
    static final String CAP_FLUID = "net/neoforged/neoforge/capabilities/Capabilities$Fluid";
    static final String CAP_ENERGY = "net/neoforged/neoforge/capabilities/Capabilities$Energy";
    static final String CAP_ITEM = "net/neoforged/neoforge/capabilities/Capabilities$Item";
    static final String DEF_BLOCK = "net/neoforged/neoforge/registries/DeferredBlock";

    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String BLOCK_ARR = "[L" + BLOCK + ";";
    static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String DIRECTION = "net/minecraft/core/Direction";
    static final String ORIENTATION = "net/minecraft/world/level/redstone/Orientation";
    static final String CHUNK_STATUS = "net/minecraft/world/level/chunk/status/ChunkStatus";
    static final String CHUNK_ACCESS = "net/minecraft/world/level/chunk/ChunkAccess";
    static final String LEVEL_CHUNK = "net/minecraft/world/level/chunk/LevelChunk";

    static final String MAP = "java/util/Map";
    static final String WEAK_MAP = "java/util/WeakHashMap";
    static final String COLLECTIONS = "java/util/Collections";
    static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    static final String THREAD_LOCAL = "java/lang/ThreadLocal";
    static final String LIST = "java/util/List";
    static final String ARRAY_LIST = "java/util/ArrayList";
    static final String COLLECTION = "java/util/Collection";
    static final String ITERATOR = "java/util/Iterator";
    static final String LONG_OBJ = "java/lang/Long";
    static final String BOOLEAN_OBJ = "java/lang/Boolean";
    static final String MATH = "java/lang/Math";

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: XenoMultiblockCapProxyPatcher <check|apply> <XenoMachineModule.class> <AbstractMultiblockControllerBE.class> <OalgoXenoMultiblockCapProxy.class>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        Path pMod = Path.of(args[1]);
        Path pCtrl = Path.of(args[2]);
        Path pProxy = Path.of(args[3]);

        byte[] bMod = Files.readAllBytes(pMod);
        byte[] bCtrl = Files.readAllBytes(pCtrl);
        ClassNode cMod = readClass(bMod);
        ClassNode cCtrl = readClass(bCtrl);

        if (!validatePreconditions(cMod, cCtrl)) {
            System.exit(RC_PRECOND_FAIL);
        }

        boolean patched =
                findField(cMod, MARKER, "Z") != null
                && findField(cCtrl, MARKER, "Z") != null
                && Files.exists(pProxy);

        if ("check".equals(mode)) {
            System.exit(patched ? RC_OK : RC_NEEDS_PATCH);
        }

        if ("apply".equals(mode)) {
            if (patched) {
                System.exit(RC_OK);
            }
            patchMachineModule(cMod);
            patchControllerBe(cCtrl);
            byte[] outProxy = buildProxyClass();
            verifyClassBytes(outProxy);

            Files.write(pMod, writeAndVerify(bMod, cMod));
            Files.write(pCtrl, writeAndVerify(bCtrl, cCtrl));
            Files.write(pProxy, outProxy);
            System.exit(RC_OK);
        }

        System.err.println("Unknown mode: " + mode);
        System.exit(RC_PRECOND_FAIL);
    }

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) {
                return fn;
            }
        }
        return null;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static boolean validatePreconditions(ClassNode cMod, ClassNode cCtrl) {
        if (!MACHINE_MOD.equals(cMod.name)
                || findMethod(cMod, "registerCapabilities", "(L" + REG_CAP_EVT + ";)V") == null) {
            System.err.println("Precondition failed on XenoMachineModule");
            return false;
        }
        if (!CTRL_BE.equals(cCtrl.name)
                || findMethod(cCtrl, "propagateCtmFormed", "(L" + LEVEL + ";Z)V") == null
                || findField(cCtrl, "formedCasingPositions", "L" + LIST + ";") == null) {
            System.err.println("Precondition failed on AbstractMultiblockControllerBE");
            return false;
        }
        return true;
    }

    static void patchMachineModule(ClassNode cn) {
        if (findField(cn, MARKER, "Z") == null) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER, "Z", null, Integer.valueOf(1)));
        }
        MethodNode mn = findMethod(cn, "registerCapabilities", "(L" + REG_CAP_EVT + ";)V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = mn.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                ret = n;
                break;
            }
        }
        if (ret == null) {
            throw new IllegalStateException("Missing RETURN in XenoMachineModule.registerCapabilities");
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new MethodInsnNode(INVOKESTATIC, PROXY, "registerAll", "(L" + REG_CAP_EVT + ";)V", false));
        mn.instructions.insertBefore(ret, call);
    }

    static void patchControllerBe(ClassNode cn) {
        if (findField(cn, MARKER, "Z") == null) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER, "Z", null, Integer.valueOf(1)));
        }
        MethodNode mn = findMethod(cn, "propagateCtmFormed", "(L" + LEVEL + ";Z)V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = mn.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                ret = n;
                break;
            }
        }
        if (ret == null) {
            throw new IllegalStateException("Missing RETURN in AbstractMultiblockControllerBE.propagateCtmFormed");
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 1));
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new FieldInsnNode(GETFIELD, CTRL_BE, "worldPosition", "L" + BLOCK_POS + ";"));
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new FieldInsnNode(GETFIELD, CTRL_BE, "formedCasingPositions", "L" + LIST + ";"));
        call.add(new VarInsnNode(ILOAD, 2));
        call.add(new MethodInsnNode(
                INVOKESTATIC, PROXY, "onControllerShellUpdate",
                "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + LIST + ";Z)V", false));
        mn.instructions.insertBefore(ret, call);
    }

    static byte[] buildProxyClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = PROXY;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(IBCP);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "SHELL_TO_CONTROLLER", "L" + MAP + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "IN_PROXY", "L" + THREAD_LOCAL + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "cap", "L" + BLOCK_CAP + ";", null, null));

        // <clinit>
        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(NEW, WEAK_MAP));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, WEAK_MAP, "<init>", "()V", false));
        clinit.instructions.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "synchronizedMap", "(L" + MAP + ";)L" + MAP + ";", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, PROXY, "SHELL_TO_CONTROLLER", "L" + MAP + ";"));
        clinit.instructions.add(new TypeInsnNode(NEW, THREAD_LOCAL));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, THREAD_LOCAL, "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, PROXY, "IN_PROXY", "L" + THREAD_LOCAL + ";"));
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // public <init>(BlockCapability cap)
        MethodNode init = new MethodNode(ACC_PUBLIC, "<init>", "(L" + BLOCK_CAP + ";)V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 1));
        init.instructions.add(new FieldInsnNode(PUTFIELD, PROXY, "cap", "L" + BLOCK_CAP + ";"));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        // private static ConcurrentHashMap getLevelMap(Level level, boolean create)
        // locals: 0=level, 1=create, 2=map, 3=sync/ex
        MethodNode getLevelMap = new MethodNode(
                ACC_PRIVATE | ACC_STATIC, "getLevelMap", "(L" + LEVEL + ";Z)L" + CHM + ";", null, null);
        {
            InsnList il = getLevelMap.instructions;
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lReturn = new LabelNode();

            getLevelMap.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

            il.add(new FieldInsnNode(GETSTATIC, PROXY, "SHELL_TO_CONTROLLER", "L" + MAP + ";"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(MONITORENTER));

            il.add(lTryStart);
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, CHM));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNONNULL, lReturn));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFEQ, lReturn));
            il.add(new TypeInsnNode(NEW, CHM));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));

            il.add(lReturn);
            il.add(new FrameNode(F_NEW, 4, new Object[] { LEVEL, INTEGER, CHM, MAP }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lTryEnd);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));

            il.add(lCatch);
            il.add(new FrameNode(F_NEW, 4, new Object[] { LEVEL, INTEGER, TOP, MAP }, 1, new Object[] { "java/lang/Throwable" }));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new InsnNode(ATHROW));
        }
        cn.methods.add(getLevelMap);

        // public static void onControllerShellUpdate(Level level, BlockPos controllerPos, List shellPositions, boolean formed)
        // locals: 0=level, 1=controllerPos, 2=shellPositions, 3=formed, 4=map, 5=it, 6=p
        MethodNode onUpdate = new MethodNode(
                ACC_PUBLIC | ACC_STATIC, "onControllerShellUpdate",
                "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + LIST + ";Z)V", null, null);
        {
            InsnList il = onUpdate.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lUnform = new LabelNode();
            LabelNode lAfterMap = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lRet));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, PROXY, "getLevelMap", "(L" + LEVEL + ";Z)L" + CHM + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 5));

            il.add(lLoop);
            il.add(new FrameNode(F_NEW, 6, new Object[] { LEVEL, BLOCK_POS, LIST, INTEGER, CHM, ITERATOR }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, BLOCK_POS));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lLoop));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lAfterMap));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFEQ, lUnform));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "asLong", "()J", false));
            il.add(new MethodInsnNode(INVOKESTATIC, LONG_OBJ, "valueOf", "(J)L" + LONG_OBJ + ";", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lAfterMap));

            il.add(lUnform);
            il.add(new FrameNode(F_NEW, 7, new Object[] { LEVEL, BLOCK_POS, LIST, INTEGER, CHM, ITERATOR, BLOCK_POS }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "asLong", "()J", false));
            il.add(new MethodInsnNode(INVOKESTATIC, LONG_OBJ, "valueOf", "(J)L" + LONG_OBJ + ";", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "remove", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));

            il.add(lAfterMap);
            il.add(new FrameNode(F_NEW, 7, new Object[] { LEVEL, BLOCK_POS, LIST, INTEGER, CHM, ITERATOR, BLOCK_POS }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "invalidateCapabilities", "(L" + BLOCK_POS + ";)V", false));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lLoop));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";", false));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "updateNeighborsAt", "(L" + BLOCK_POS + ";L" + BLOCK + ";L" + ORIENTATION + ";)V", false));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(F_NEW, 6, new Object[] { LEVEL, BLOCK_POS, LIST, INTEGER, CHM, ITERATOR }, 0, new Object[] {}));
            il.add(new InsnNode(RETURN));

            il.add(lRet);
            il.add(new FrameNode(F_NEW, 4, new Object[] { LEVEL, BLOCK_POS, LIST, INTEGER }, 0, new Object[] {}));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(onUpdate);

        // public static BlockPos findController(Level level, BlockPos pos, BlockState state)
        // locals:
        // 0=level, 1=pos, 2=state, 3=map, 4=posKey(Long), 5=ctrlPos, 6=be/minCx, 7=maxCx, 8=minCz, 9=maxCz,
        // 10=cx, 11=cz, 12=chunk/itBe, 13=ctrl, 14=cells, 15=itCell, 16=wc, 17=matched
        MethodNode findCtrl = new MethodNode(
                ACC_PUBLIC | ACC_STATIC, "findController",
                "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)L" + BLOCK_POS + ";", null, null);
        {
            InsnList il = findCtrl.instructions;
            LabelNode lRetNull = new LabelNode();
            LabelNode lNotCasing = new LabelNode();
            LabelNode lScan = new LabelNode();
            LabelNode lCxLoop = new LabelNode();
            LabelNode lCzLoop = new LabelNode();
            LabelNode lBeLoop = new LabelNode();
            LabelNode lCzNext = new LabelNode();
            LabelNode lCxNext = new LabelNode();
            LabelNode lCellCheckLoop = new LabelNode();
            LabelNode lCellCheckDone = new LabelNode();
            LabelNode lCacheLoop = new LabelNode();
            LabelNode lCacheDone = new LabelNode();
            LabelNode lScanDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRetNull));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRetNull));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lRetNull));

            // Fast gate: unformed CtmCasingBlock -> return null
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";", false));
            il.add(new TypeInsnNode(INSTANCEOF, CASING_BLK));
            il.add(new JumpInsnNode(IFEQ, lNotCasing));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, CASING_BLK, "isFormed", "(L" + BLOCK_STATE + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetNull));

            il.add(lNotCasing);
            il.add(new FrameNode(F_NEW, 3, new Object[] { LEVEL, BLOCK_POS, BLOCK_STATE }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESTATIC, PROXY, "getLevelMap", "(L" + LEVEL + ";Z)L" + CHM + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "asLong", "()J", false));
            il.add(new MethodInsnNode(INVOKESTATIC, LONG_OBJ, "valueOf", "(J)L" + LONG_OBJ + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lScan));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, BLOCK_POS));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lScan));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lScan));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new TypeInsnNode(INSTANCEOF, CTRL_BE));
            il.add(new JumpInsnNode(IFEQ, lScan));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new TypeInsnNode(CHECKCAST, CTRL_BE));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CTRL_BE, "isFormed", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lScan));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ARETURN));

            // Self-healing chunk-BE scan (radius +-6 X/Z, +-8 Y, never force-loads chunks)
            il.add(lScan);
            il.add(new FrameNode(F_NEW, 5, new Object[] { LEVEL, BLOCK_POS, BLOCK_STATE, CHM, LONG_OBJ }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(ISHR));
            il.add(new VarInsnNode(ISTORE, 6)); // minCx

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(ISHR));
            il.add(new VarInsnNode(ISTORE, 7)); // maxCx

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(ISHR));
            il.add(new VarInsnNode(ISTORE, 8)); // minCz

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(ISHR));
            il.add(new VarInsnNode(ISTORE, 9)); // maxCz

            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ISTORE, 10)); // cx = minCx

            il.add(lCxLoop);
            il.add(new FrameNode(F_NEW, 11, new Object[] {
                    LEVEL, BLOCK_POS, BLOCK_STATE, CHM, LONG_OBJ, TOP,
                    INTEGER, INTEGER, INTEGER, INTEGER, INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IF_ICMPGT, lScanDone));

            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ISTORE, 11)); // cz = minCz

            il.add(lCzLoop);
            il.add(new FrameNode(F_NEW, 12, new Object[] {
                    LEVEL, BLOCK_POS, BLOCK_STATE, CHM, LONG_OBJ, TOP,
                    INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new JumpInsnNode(IF_ICMPGT, lCxNext));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new FieldInsnNode(GETSTATIC, CHUNK_STATUS, "FULL", "L" + CHUNK_STATUS + ";"));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getChunk", "(IIL" + CHUNK_STATUS + ";Z)L" + CHUNK_ACCESS + ";", false));
            il.add(new VarInsnNode(ASTORE, 12));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new TypeInsnNode(INSTANCEOF, LEVEL_CHUNK));
            il.add(new JumpInsnNode(IFEQ, lCzNext));

            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new TypeInsnNode(CHECKCAST, LEVEL_CHUNK));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL_CHUNK, "getBlockEntities", "()L" + MAP + ";", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "values", "()L" + COLLECTION + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 12)); // reuse slot 12 as itBe

            il.add(lBeLoop);
            il.add(new FrameNode(F_NEW, 13, new Object[] {
                    LEVEL, BLOCK_POS, BLOCK_STATE, CHM, LONG_OBJ, TOP,
                    INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, ITERATOR }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lCzNext));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(ASTORE, 13));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new TypeInsnNode(INSTANCEOF, CTRL_BE));
            il.add(new JumpInsnNode(IFEQ, lBeLoop));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new TypeInsnNode(CHECKCAST, CTRL_BE));
            il.add(new VarInsnNode(ASTORE, 13));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CTRL_BE, "isFormed", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lBeLoop));

            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CTRL_BE, "getBlockPos", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(ASTORE, 5)); // ctrlPos

            // Quick distance check: |dx|<=6, |dy|<=8, |dz|<=6
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new InsnNode(ISUB));
            il.add(new MethodInsnNode(INVOKESTATIC, MATH, "abs", "(I)I", false));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new JumpInsnNode(IF_ICMPGT, lBeLoop));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
            il.add(new InsnNode(ISUB));
            il.add(new MethodInsnNode(INVOKESTATIC, MATH, "abs", "(I)I", false));
            il.add(new IntInsnNode(BIPUSH, 8));
            il.add(new JumpInsnNode(IF_ICMPGT, lBeLoop));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new InsnNode(ISUB));
            il.add(new MethodInsnNode(INVOKESTATIC, MATH, "abs", "(I)I", false));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new JumpInsnNode(IF_ICMPGT, lBeLoop));

            // Resolve world cells for this formed controller
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CTRL_BE, "getPattern", "()L" + PATTERN + ";", false));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CTRL_BE, "getFormedFacing", "()L" + DIRECTION + ";", false));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CTRL_BE, "isFormedMirrored", "()Z", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, PATTERN, "resolveWorldCells", "(L" + BLOCK_POS + ";L" + DIRECTION + ";Z)L" + LIST + ";", false));
            il.add(new VarInsnNode(ASTORE, 14));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 17)); // matched = false
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 15));

            il.add(lCellCheckLoop);
            il.add(new FrameNode(F_NEW, 18, new Object[] {
                    LEVEL, BLOCK_POS, BLOCK_STATE, CHM, LONG_OBJ, BLOCK_POS,
                    INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, ITERATOR,
                    CTRL_BE, LIST, ITERATOR, TOP, INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lCellCheckDone));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, WORLD_CELL));
            il.add(new VarInsnNode(ASTORE, 16));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WORLD_CELL, "cell", "()L" + PATTERN_CELL + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, PATTERN_CELL, "controller", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lCellCheckLoop));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WORLD_CELL, "cell", "()L" + PATTERN_CELL + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, PATTERN_CELL, "expectsAir", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lCellCheckLoop));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WORLD_CELL, "worldPos", "()L" + BLOCK_POS + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lCellCheckLoop));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 17));

            il.add(lCellCheckDone);
            il.add(new FrameNode(F_NEW, 18, new Object[] {
                    LEVEL, BLOCK_POS, BLOCK_STATE, CHM, LONG_OBJ, BLOCK_POS,
                    INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, ITERATOR,
                    CTRL_BE, LIST, ITERATOR, TOP, INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ILOAD, 17));
            il.add(new JumpInsnNode(IFEQ, lBeLoop));

            // Cache all shell cells of this controller
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKESTATIC, PROXY, "getLevelMap", "(L" + LEVEL + ";Z)L" + CHM + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 15));

            il.add(lCacheLoop);
            il.add(new FrameNode(F_NEW, 18, new Object[] {
                    LEVEL, BLOCK_POS, BLOCK_STATE, CHM, LONG_OBJ, BLOCK_POS,
                    INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, ITERATOR,
                    CTRL_BE, LIST, ITERATOR, TOP, INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lCacheDone));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, WORLD_CELL));
            il.add(new VarInsnNode(ASTORE, 16));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WORLD_CELL, "cell", "()L" + PATTERN_CELL + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, PATTERN_CELL, "controller", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lCacheLoop));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WORLD_CELL, "cell", "()L" + PATTERN_CELL + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, PATTERN_CELL, "expectsAir", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lCacheLoop));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WORLD_CELL, "worldPos", "()L" + BLOCK_POS + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "asLong", "()J", false));
            il.add(new MethodInsnNode(INVOKESTATIC, LONG_OBJ, "valueOf", "(J)L" + LONG_OBJ + ";", false));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lCacheLoop));

            il.add(lCacheDone);
            il.add(new FrameNode(F_NEW, 6, new Object[] { LEVEL, BLOCK_POS, BLOCK_STATE, CHM, LONG_OBJ, BLOCK_POS }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ARETURN));

            il.add(lCzNext);
            il.add(new FrameNode(F_NEW, 12, new Object[] {
                    LEVEL, BLOCK_POS, BLOCK_STATE, CHM, LONG_OBJ, TOP,
                    INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER }, 0, new Object[] {}));
            il.add(new IincInsnNode(11, 1));
            il.add(new JumpInsnNode(GOTO, lCzLoop));

            il.add(lCxNext);
            il.add(new FrameNode(F_NEW, 11, new Object[] {
                    LEVEL, BLOCK_POS, BLOCK_STATE, CHM, LONG_OBJ, TOP,
                    INTEGER, INTEGER, INTEGER, INTEGER, INTEGER }, 0, new Object[] {}));
            il.add(new IincInsnNode(10, 1));
            il.add(new JumpInsnNode(GOTO, lCxLoop));

            il.add(lScanDone);
            il.add(new FrameNode(F_NEW, 3, new Object[] { LEVEL, BLOCK_POS, BLOCK_STATE }, 0, new Object[] {}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lRetNull);
            il.add(new FrameNode(F_NEW, 3, new Object[] { LEVEL, BLOCK_POS, BLOCK_STATE }, 0, new Object[] {}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(findCtrl);

        // public Object getCapability(Level level, BlockPos pos, BlockState state, BlockEntity be, Object side)
        // locals: 0=this, 1=level, 2=pos, 3=state, 4=be, 5=side, 6=ctrlPos, 7=res/ex
        MethodNode getCap = new MethodNode(
                ACC_PUBLIC, "getCapability",
                "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + BLOCK_ENTITY + ";Ljava/lang/Object;)Ljava/lang/Object;",
                null, null);
        {
            InsnList il = getCap.instructions;
            LabelNode lRetNull = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();

            getCap.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

            il.add(new FieldInsnNode(GETSTATIC, BOOLEAN_OBJ, "TRUE", "L" + BOOLEAN_OBJ + ";"));
            il.add(new FieldInsnNode(GETSTATIC, PROXY, "IN_PROXY", "L" + THREAD_LOCAL + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "get", "()Ljava/lang/Object;", false));
            il.add(new JumpInsnNode(IF_ACMPEQ, lRetNull));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, PROXY, "findController", "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lRetNull));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFNE, lRetNull));

            il.add(new FieldInsnNode(GETSTATIC, PROXY, "IN_PROXY", "L" + THREAD_LOCAL + ";"));
            il.add(new FieldInsnNode(GETSTATIC, BOOLEAN_OBJ, "TRUE", "L" + BOOLEAN_OBJ + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "set", "(Ljava/lang/Object;)V", false));

            il.add(lTryStart);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PROXY, "cap", "L" + BLOCK_CAP + ";"));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getCapability", "(L" + BLOCK_CAP + ";L" + BLOCK_POS + ";Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(lTryEnd);
            il.add(new FieldInsnNode(GETSTATIC, PROXY, "IN_PROXY", "L" + THREAD_LOCAL + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "remove", "()V", false));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ARETURN));

            il.add(lCatch);
            il.add(new FrameNode(F_NEW, 7, new Object[] { PROXY, LEVEL, BLOCK_POS, BLOCK_STATE, BLOCK_ENTITY, "java/lang/Object", BLOCK_POS }, 1, new Object[] { "java/lang/Throwable" }));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new FieldInsnNode(GETSTATIC, PROXY, "IN_PROXY", "L" + THREAD_LOCAL + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "remove", "()V", false));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ATHROW));

            il.add(lRetNull);
            il.add(new FrameNode(F_NEW, 6, new Object[] { PROXY, LEVEL, BLOCK_POS, BLOCK_STATE, BLOCK_ENTITY, "java/lang/Object" }, 0, new Object[] {}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(getCap);

        // public static void registerAll(RegisterCapabilitiesEvent event)
        // locals: 0=event, 1=blocksList, 2=it, 3=db, 4=arr
        MethodNode regAll = new MethodNode(ACC_PUBLIC | ACC_STATIC, "registerAll", "(L" + REG_CAP_EVT + ";)V", null, null);
        {
            InsnList il = regAll.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lLoopDone = new LabelNode();
            LabelNode lAfterGlass = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRet));

            il.add(new TypeInsnNode(NEW, ARRAY_LIST));
            il.add(new InsnNode(DUP));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 1));

            il.add(new FieldInsnNode(GETSTATIC, MB_MOD, "ALL_CASINGS", "L" + LIST + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lLoop);
            il.add(new FrameNode(F_NEW, 3, new Object[] { REG_CAP_EVT, ARRAY_LIST, ITERATOR }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoopDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, DEF_BLOCK));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DEF_BLOCK, "isBound", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DEF_BLOCK, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, BLOCK));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLoopDone);
            il.add(new FrameNode(F_NEW, 2, new Object[] { REG_CAP_EVT, ARRAY_LIST }, 0, new Object[] {}));
            il.add(new FieldInsnNode(GETSTATIC, MB_MOD, "CYBER_MACHINE_GLASS", "L" + DEF_BLOCK + ";"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lAfterGlass));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DEF_BLOCK, "isBound", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lAfterGlass));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DEF_BLOCK, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, BLOCK));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));

            il.add(lAfterGlass);
            il.add(new FrameNode(F_NEW, 2, new Object[] { REG_CAP_EVT, ARRAY_LIST }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lRet));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
            il.add(new TypeInsnNode(ANEWARRAY, BLOCK));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, BLOCK_ARR));
            il.add(new VarInsnNode(ASTORE, 4));

            // Fluid.BLOCK
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, CAP_FLUID, "BLOCK", "L" + BLOCK_CAP + ";"));
            il.add(new TypeInsnNode(NEW, PROXY));
            il.add(new InsnNode(DUP));
            il.add(new FieldInsnNode(GETSTATIC, CAP_FLUID, "BLOCK", "L" + BLOCK_CAP + ";"));
            il.add(new MethodInsnNode(INVOKESPECIAL, PROXY, "<init>", "(L" + BLOCK_CAP + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REG_CAP_EVT, "registerBlock", "(L" + BLOCK_CAP + ";L" + IBCP + ";" + BLOCK_ARR + ")V", false));

            // Energy.BLOCK
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, CAP_ENERGY, "BLOCK", "L" + BLOCK_CAP + ";"));
            il.add(new TypeInsnNode(NEW, PROXY));
            il.add(new InsnNode(DUP));
            il.add(new FieldInsnNode(GETSTATIC, CAP_ENERGY, "BLOCK", "L" + BLOCK_CAP + ";"));
            il.add(new MethodInsnNode(INVOKESPECIAL, PROXY, "<init>", "(L" + BLOCK_CAP + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REG_CAP_EVT, "registerBlock", "(L" + BLOCK_CAP + ";L" + IBCP + ";" + BLOCK_ARR + ")V", false));

            // Item.BLOCK
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, CAP_ITEM, "BLOCK", "L" + BLOCK_CAP + ";"));
            il.add(new TypeInsnNode(NEW, PROXY));
            il.add(new InsnNode(DUP));
            il.add(new FieldInsnNode(GETSTATIC, CAP_ITEM, "BLOCK", "L" + BLOCK_CAP + ";"));
            il.add(new MethodInsnNode(INVOKESPECIAL, PROXY, "<init>", "(L" + BLOCK_CAP + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REG_CAP_EVT, "registerBlock", "(L" + BLOCK_CAP + ";L" + IBCP + ";" + BLOCK_ARR + ")V", false));

            il.add(lRet);
            il.add(new FrameNode(F_NEW, 1, new Object[] { REG_CAP_EVT }, 0, new Object[] {}));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(regAll);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static byte[] writeAndVerify(byte[] origRaw, ClassNode cn) throws Exception {
        ClassReader origCr = new ClassReader(origRaw);
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out);
        return out;
    }

    static void verifyClassBytes(byte[] out) throws Exception {
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(new CheckClassAdapter(vcn, true), 0);

        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            String key = fn.name + ":" + fn.desc;
            if (!seenFields.add(key)) {
                throw new IllegalStateException("Duplicate field " + key + " in " + vcn.name);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            String key = mn.name + mn.desc;
            if (!seenMethods.add(key)) {
                throw new IllegalStateException("Duplicate method " + key + " in " + vcn.name);
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(vcn.name, mn);
        }
    }
}
"""


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    javac = find_java_tool("javac")
    src = work_dir / "XenoMultiblockCapProxyPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    cmd = [javac, "--release", "21", "-cp", asm_cp, str(src)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        sys.stderr.write(f"[ERROR] javac failed:\n{res.stdout}\n{res.stderr}\n")
        sys.exit(2)
    return work_dir


def resolve_jar(path_arg: str) -> pathlib.Path:
    p = pathlib.Path(path_arg)
    if p.is_dir():
        cand = p / "TechPower-Suite-26.4.jar"
        if cand.is_file():
            return cand
        raise FileNotFoundError(f"TechPower-Suite-26.4.jar not found in {p}")
    if not p.is_file():
        raise FileNotFoundError(f"JAR not found: {p}")
    return p


def rewrite_jar(jar_path: pathlib.Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries: dict[str, tuple[bytes, int]] = {}
        for info in zin.infolist():
            name = info.filename
            if is_signature_entry(name):
                continue
            if name in updates:
                entries[name] = (updates[name], zipfile.ZIP_DEFLATED)
                continue
            data = zin.read(name)
            compress = (
                zipfile.ZIP_STORED
                if (name.startswith("META-INF/jarjar/") and name.endswith(".jar"))
                or info.compress_type == zipfile.ZIP_STORED
                else zipfile.ZIP_DEFLATED
            )
            entries[name] = (data, compress)
        for name, data in updates.items():
            if name not in entries:
                entries[name] = (data, zipfile.ZIP_DEFLATED)

    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for name in sorted(entries.keys()):
                data, compress = entries[name]
                zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                zi.compress_type = compress
                zi.external_attr = 0o100644 << 16
                if compress == zipfile.ZIP_DEFLATED:
                    zout.writestr(zi, data, compress_type=compress, compresslevel=DEFLATE_LEVEL)
                else:
                    zout.writestr(zi, data, compress_type=compress)
        with zipfile.ZipFile(tmp_path, "r") as zcheck:
            bad = zcheck.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", metavar="JAR_OR_DIR", help="Check if patch is already applied")
    group.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch idempotently in place")
    args = ap.parse_args()

    mode = "check" if args.check else "apply"
    jar_path = resolve_jar(args.check or args.apply)
    asm_cp = find_asm_classpath()

    with tempfile.TemporaryDirectory(prefix="xeno_mb_cap_proxy_") as td:
        work = pathlib.Path(td)
        compile_java_patcher(work, asm_cp)

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for req in (MACHINE_MOD_CLS, CTRL_BE_CLS):
                if req not in names:
                    sys.stderr.write(f"[ERROR] Missing {req} in {jar_path}\n")
                    return 2
            p_mod = work / "XenoMachineModule.class"
            p_ctrl = work / "AbstractMultiblockControllerBE.class"
            p_proxy = work / "OalgoXenoMultiblockCapProxy.class"
            p_mod.write_bytes(zf.read(MACHINE_MOD_CLS))
            p_ctrl.write_bytes(zf.read(CTRL_BE_CLS))
            if PROXY_CLS in names:
                p_proxy.write_bytes(zf.read(PROXY_CLS))

        java = find_java_tool("java")
        cp = f"{work}{os.pathsep}{asm_cp}"
        cmd = [java, "-cp", cp, "XenoMultiblockCapProxyPatcher", mode, str(p_mod), str(p_ctrl), str(p_proxy)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.stderr:
            sys.stderr.write(res.stderr)
        if mode == "check":
            return res.returncode
        if res.returncode != 0:
            return res.returncode

        before_sha = sha256_file(jar_path)
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            old_mod = zf.read(MACHINE_MOD_CLS)
            old_ctrl = zf.read(CTRL_BE_CLS)
            old_proxy = zf.read(PROXY_CLS) if PROXY_CLS in names else None
        new_mod = p_mod.read_bytes()
        new_ctrl = p_ctrl.read_bytes()
        new_proxy = p_proxy.read_bytes()
        if old_mod == new_mod and old_ctrl == new_ctrl and old_proxy == new_proxy:
            print(f"[OK] {jar_path.name} already patched (sha256={before_sha[:12]})")
            return 0

        rewrite_jar(jar_path, {
            MACHINE_MOD_CLS: new_mod,
            CTRL_BE_CLS: new_ctrl,
            PROXY_CLS: new_proxy,
        })
        after_sha = sha256_file(jar_path)
        print(f"[PATCHED] {jar_path.name} (sha256={before_sha[:12]} -> {after_sha[:12]})")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
