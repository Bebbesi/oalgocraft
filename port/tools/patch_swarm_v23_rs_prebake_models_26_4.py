#!/usr/bin/env python3
"""
Deterministic OW2 ASM 9.x patcher for RefinedStorage-Suite-26.4.jar:
Fixes custom BlockStateModel rendering (disk_drive, cable, importer, exporter,
external_storage, constructor, destructor, disk_interface, portable_grid) in
Minecraft / NeoForge 26.4:
  1. Switches all 4 custom BlockStateModel implementations
     (DiskDriveBlockStateModel, CableBlockStateModel,
     DiskInterfaceBlockStateModel, PortableGridBlockStateModel) from plain
     BlockStateModel to net.neoforged.neoforge.client.model.DynamicBlockStateModel.
  2. Returns -1 (all material flags) from materialFlags() instead of 0.
  3. Pre-bakes all static SimpleModelWrapper parts inside each model constructor
     (which runs during Unbaked.bake(ModelBaker)) via a synthesized private
     static oalgo$prebake(...) helper so ModelBaker is populated eagerly during
     resource reload rather than lazily during chunk compilation.
  4. Replaces no-op 2-arg collectParts(RandomSource, List) on DiskDrive,
     DiskInterface, and PortableGrid with default OrientedDirection.NORTH base
     part emission.

Usage:
    python patch_swarm_v23_rs_prebake_models_26_4.py --check <jar>
    python patch_swarm_v23_rs_prebake_models_26_4.py --apply <jar>
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

JAVA_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public class PatchRsPrebakeModels {
    static final String BLOCK_STATE_MODEL = "net/minecraft/client/renderer/block/dispatch/BlockStateModel";
    static final String DYNAMIC_BLOCK_STATE_MODEL = "net/neoforged/neoforge/client/model/DynamicBlockStateModel";
    static final String MODEL_BAKER = "net/minecraft/client/resources/model/ModelBaker";
    static final String SHARED_OP_KEY = "net/minecraft/client/resources/model/ModelBaker$SharedOperationKey";
    static final String ORIENTED_DIR = "com/refinedmods/refinedstorage/common/support/direction/OrientedDirection";
    static final String DYE_COLOR = "net/minecraft/world/item/DyeColor";
    static final String DISK = "com/refinedmods/refinedstorage/common/storage/Disk";
    static final String CABLE_CONNS = "com/refinedmods/refinedstorage/common/networking/CableConnections";

    static final String DISK_DRIVE = "com/refinedmods/refinedstorage/neoforge/storage/diskdrive/DiskDriveBlockStateModel";
    static final String DISK_DRIVE_KEY = DISK_DRIVE + "$DiskDriveOperationKey";

    static final String DISK_IFACE = "com/refinedmods/refinedstorage/neoforge/storage/diskinterface/DiskInterfaceBlockStateModel";
    static final String DISK_IFACE_KEY = DISK_IFACE + "$DiskInterfaceOperationKey";

    static final String PORTABLE_GRID = "com/refinedmods/refinedstorage/neoforge/storage/portablegrid/PortableGridBlockStateModel";
    static final String PORTABLE_GRID_KEY = PORTABLE_GRID + "$PortableGridOperationKey";

    static final String CABLE = "com/refinedmods/refinedstorage/neoforge/networking/CableBlockStateModel";
    static final String CABLE_CORE_KEY = CABLE + "$CoreSharedOperationKey";
    static final String CABLE_SHARED_KEY = CABLE + "$SharedOperationKey";

    static final String HELPER_NAME = "oalgo$prebake";

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean isMaterialFlagsAll(ClassNode cn) {
        MethodNode mn = findMethod(cn, "materialFlags", "()I");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ICONST_M1) return true;
        }
        return false;
    }

    static boolean isAlreadyPatched(ClassNode cn) {
        return cn.interfaces.contains(DYNAMIC_BLOCK_STATE_MODEL)
            && isMaterialFlagsAll(cn)
            && hasMethod(cn, HELPER_NAME);
    }

    static void patchInterfaceAndFlags(ClassNode cn) {
        if (!cn.interfaces.contains(DYNAMIC_BLOCK_STATE_MODEL)) {
            int idx = cn.interfaces.indexOf(BLOCK_STATE_MODEL);
            if (idx >= 0) {
                cn.interfaces.set(idx, DYNAMIC_BLOCK_STATE_MODEL);
            } else {
                cn.interfaces.add(DYNAMIC_BLOCK_STATE_MODEL);
            }
        }
        MethodNode mf = findMethod(cn, "materialFlags", "()I");
        if (mf == null) throw new IllegalStateException("Missing materialFlags()I in " + cn.name);
        mf.instructions.clear();
        mf.tryCatchBlocks.clear();
        mf.localVariables = null;
        mf.instructions.add(new InsnNode(Opcodes.ICONST_M1));
        mf.instructions.add(new InsnNode(Opcodes.IRETURN));
        mf.maxStack = 1;
        mf.maxLocals = 1;
    }

    static void injectBeforeReturn(MethodNode ctor, InsnList inject) {
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = ctor.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                ret = n;
                break;
            }
        }
        if (ret == null) throw new IllegalStateException("No RETURN in " + ctor.name + ctor.desc);
        ctor.instructions.insertBefore(ret, inject);
    }

    static void verifyClass(ClassNode cn) throws Exception {
        for (MethodNode mn : cn.methods) {
            if (mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            a.analyze(cn.name, mn);
        }
    }

    static void patchDiskDrive(ClassNode cn) {
        patchInterfaceAndFlags(cn);

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            HELPER_NAME,
            "(L" + MODEL_BAKER + ";)V",
            null, null
        );
        InsnList il = helper.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ORIENTED_DIR, "values", "()[L" + ORIENTED_DIR + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{"[L" + ORIENTED_DIR + ";", Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, DISK_DRIVE_KEY));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DISK_DRIVE, "NO_DISKS", "[L" + DISK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DISK_DRIVE_KEY, "<init>", "(L" + ORIENTED_DIR + ";[L" + DISK + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MODEL_BAKER, "compute", "(L" + SHARED_OP_KEY + ";)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_CHOP, 3, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        helper.maxStack = 6;
        helper.maxLocals = 4;
        cn.methods.add(helper);

        MethodNode ctor = findMethod(cn, "<init>", "(Lnet/minecraft/client/resources/model/sprite/Material$Baked;L" + MODEL_BAKER + ";)V");
        if (ctor == null) throw new IllegalStateException("Missing DiskDriveBlockStateModel.<init>");
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 2));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DISK_DRIVE, HELPER_NAME, "(L" + MODEL_BAKER + ";)V", false));
        injectBeforeReturn(ctor, call);

        MethodNode cp2 = findMethod(cn, "collectParts", "(Lnet/minecraft/util/RandomSource;Ljava/util/List;)V");
        if (cp2 != null) {
            cp2.instructions.clear();
            cp2.tryCatchBlocks.clear();
            cp2.localVariables = null;
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, DISK_DRIVE, "modelBaker", "L" + MODEL_BAKER + ";"));
            cp2.instructions.add(new TypeInsnNode(Opcodes.NEW, DISK_DRIVE_KEY));
            cp2.instructions.add(new InsnNode(Opcodes.DUP));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ORIENTED_DIR, "NORTH", "L" + ORIENTED_DIR + ";"));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, DISK_DRIVE, "NO_DISKS", "[L" + DISK + ";"));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DISK_DRIVE_KEY, "<init>", "(L" + ORIENTED_DIR + ";[L" + DISK + ";)V", false));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MODEL_BAKER, "compute", "(L" + SHARED_OP_KEY + ";)Ljava/lang/Object;", true));
            cp2.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Collection"));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "addAll", "(Ljava/util/Collection;)Z", true));
            cp2.instructions.add(new InsnNode(Opcodes.POP));
            cp2.instructions.add(new InsnNode(Opcodes.RETURN));
            cp2.maxStack = 6;
            cp2.maxLocals = 3;
        }
    }

    static void patchDiskInterface(ClassNode cn) {
        patchInterfaceAndFlags(cn);

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            HELPER_NAME,
            "(L" + MODEL_BAKER + ";L" + DYE_COLOR + ";)V",
            null, null
        );
        InsnList il = helper.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ORIENTED_DIR, "values", "()[L" + ORIENTED_DIR + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{"[L" + ORIENTED_DIR + ";", Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        for (int activeConst : new int[]{Opcodes.ICONST_0, Opcodes.ICONST_1}) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, DISK_IFACE_KEY));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(activeConst));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DISK_IFACE, "NO_DISKS", "[L" + DISK + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DISK_IFACE_KEY, "<init>", "(ZL" + DYE_COLOR + ";L" + ORIENTED_DIR + ";[L" + DISK + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MODEL_BAKER, "compute", "(L" + SHARED_OP_KEY + ";)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
        }
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_CHOP, 3, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        helper.maxStack = 8;
        helper.maxLocals = 5;
        cn.methods.add(helper);

        MethodNode ctor = findMethod(cn, "<init>", "(Lnet/minecraft/client/resources/model/sprite/Material$Baked;L" + MODEL_BAKER + ";L" + DYE_COLOR + ";)V");
        if (ctor == null) throw new IllegalStateException("Missing DiskInterfaceBlockStateModel.<init>");
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 2));
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DISK_IFACE, HELPER_NAME, "(L" + MODEL_BAKER + ";L" + DYE_COLOR + ";)V", false));
        injectBeforeReturn(ctor, call);

        MethodNode cp2 = findMethod(cn, "collectParts", "(Lnet/minecraft/util/RandomSource;Ljava/util/List;)V");
        if (cp2 != null) {
            cp2.instructions.clear();
            cp2.tryCatchBlocks.clear();
            cp2.localVariables = null;
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, DISK_IFACE, "modelBaker", "L" + MODEL_BAKER + ";"));
            cp2.instructions.add(new TypeInsnNode(Opcodes.NEW, DISK_IFACE_KEY));
            cp2.instructions.add(new InsnNode(Opcodes.DUP));
            cp2.instructions.add(new InsnNode(Opcodes.ICONST_0));
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, DISK_IFACE, "color", "L" + DYE_COLOR + ";"));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ORIENTED_DIR, "NORTH", "L" + ORIENTED_DIR + ";"));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, DISK_IFACE, "NO_DISKS", "[L" + DISK + ";"));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DISK_IFACE_KEY, "<init>", "(ZL" + DYE_COLOR + ";L" + ORIENTED_DIR + ";[L" + DISK + ";)V", false));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MODEL_BAKER, "compute", "(L" + SHARED_OP_KEY + ";)Ljava/lang/Object;", true));
            cp2.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Collection"));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "addAll", "(Ljava/util/Collection;)Z", true));
            cp2.instructions.add(new InsnNode(Opcodes.POP));
            cp2.instructions.add(new InsnNode(Opcodes.RETURN));
            cp2.maxStack = 8;
            cp2.maxLocals = 3;
        }
    }

    static void patchPortableGrid(ClassNode cn) {
        patchInterfaceAndFlags(cn);

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            HELPER_NAME,
            "(L" + MODEL_BAKER + ";)V",
            null, null
        );
        InsnList il = helper.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ORIENTED_DIR, "values", "()[L" + ORIENTED_DIR + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{"[L" + ORIENTED_DIR + ";", Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        for (int activeConst : new int[]{Opcodes.ICONST_0, Opcodes.ICONST_1}) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, PORTABLE_GRID_KEY));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new InsnNode(activeConst));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, PORTABLE_GRID, "NO_DISK", "L" + DISK + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PORTABLE_GRID_KEY, "<init>", "(L" + ORIENTED_DIR + ";ZL" + DISK + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MODEL_BAKER, "compute", "(L" + SHARED_OP_KEY + ";)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
        }
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_CHOP, 3, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        helper.maxStack = 7;
        helper.maxLocals = 4;
        cn.methods.add(helper);

        MethodNode ctor = findMethod(cn, "<init>", "(Lnet/minecraft/client/resources/model/sprite/Material$Baked;L" + MODEL_BAKER + ";)V");
        if (ctor == null) throw new IllegalStateException("Missing PortableGridBlockStateModel.<init>");
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 2));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PORTABLE_GRID, HELPER_NAME, "(L" + MODEL_BAKER + ";)V", false));
        injectBeforeReturn(ctor, call);

        MethodNode cp2 = findMethod(cn, "collectParts", "(Lnet/minecraft/util/RandomSource;Ljava/util/List;)V");
        if (cp2 != null) {
            cp2.instructions.clear();
            cp2.tryCatchBlocks.clear();
            cp2.localVariables = null;
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, PORTABLE_GRID, "modelBaker", "L" + MODEL_BAKER + ";"));
            cp2.instructions.add(new TypeInsnNode(Opcodes.NEW, PORTABLE_GRID_KEY));
            cp2.instructions.add(new InsnNode(Opcodes.DUP));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ORIENTED_DIR, "NORTH", "L" + ORIENTED_DIR + ";"));
            cp2.instructions.add(new InsnNode(Opcodes.ICONST_0));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, PORTABLE_GRID, "NO_DISK", "L" + DISK + ";"));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PORTABLE_GRID_KEY, "<init>", "(L" + ORIENTED_DIR + ";ZL" + DISK + ";)V", false));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MODEL_BAKER, "compute", "(L" + SHARED_OP_KEY + ";)Ljava/lang/Object;", true));
            cp2.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Collection"));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "addAll", "(Ljava/util/Collection;)Z", true));
            cp2.instructions.add(new InsnNode(Opcodes.POP));
            cp2.instructions.add(new InsnNode(Opcodes.RETURN));
            cp2.maxStack = 7;
            cp2.maxLocals = 3;
        }
    }

    static void patchCable(ClassNode cn) {
        patchInterfaceAndFlags(cn);

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            HELPER_NAME,
            "(L" + MODEL_BAKER + ";L" + DYE_COLOR + ";)V",
            null, null
        );
        InsnList il = helper.instructions;
        // Core
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, CABLE_CORE_KEY));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CABLE_CORE_KEY, "<init>", "(L" + DYE_COLOR + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MODEL_BAKER, "compute", "(L" + SHARED_OP_KEY + ";)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        // NONE connections
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, CABLE_SHARED_KEY));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CABLE_CONNS, "NONE", "L" + CABLE_CONNS + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CABLE_SHARED_KEY, "<init>", "(L" + DYE_COLOR + ";L" + CABLE_CONNS + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MODEL_BAKER, "compute", "(L" + SHARED_OP_KEY + ";)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        // ALL 6 extensions
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, CABLE_SHARED_KEY));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, CABLE_CONNS));
        il.add(new InsnNode(Opcodes.DUP));
        for (int k = 0; k < 6; k++) il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CABLE_CONNS, "<init>", "(ZZZZZZ)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CABLE_SHARED_KEY, "<init>", "(L" + DYE_COLOR + ";L" + CABLE_CONNS + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MODEL_BAKER, "compute", "(L" + SHARED_OP_KEY + ";)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));
        helper.maxStack = 12;
        helper.maxLocals = 2;
        cn.methods.add(helper);

        MethodNode ctor = findMethod(cn, "<init>", "(Lnet/minecraft/client/resources/model/sprite/Material$Baked;L" + MODEL_BAKER + ";L" + DYE_COLOR + ";Lcom/refinedmods/refinedstorage/neoforge/networking/CablePart;)V");
        if (ctor == null) throw new IllegalStateException("Missing CableBlockStateModel.<init>");
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 2));
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CABLE, HELPER_NAME, "(L" + MODEL_BAKER + ";L" + DYE_COLOR + ";)V", false));
        injectBeforeReturn(ctor, call);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;
        byte[] bytes = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        boolean patched = isAlreadyPatched(cn);
        if ("--check".equals(mode)) {
            System.out.println(cn.name + ": " + (patched ? "PATCHED" : "UNPATCHED"));
            System.exit(patched ? 0 : 1);
        }
        if (patched) {
            Files.write(outPath, bytes);
            System.out.println(cn.name + ": ALREADY_PATCHED");
            return;
        }
        switch (cn.name) {
            case DISK_DRIVE -> patchDiskDrive(cn);
            case DISK_IFACE -> patchDiskInterface(cn);
            case PORTABLE_GRID -> patchPortableGrid(cn);
            case CABLE -> patchCable(cn);
            default -> throw new IllegalArgumentException("Unexpected class: " + cn.name);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        // Verify rewritten bytecode with BasicVerifier
        ClassNode vcn = new ClassNode();
        new ClassReader(outBytes).accept(vcn, 0);
        verifyClass(vcn);
        Files.write(outPath, outBytes);
        System.out.println(cn.name + ": PATCHED_OK (" + outBytes.length + " bytes)");
    }
}
'''

TARGET_CLASSES = [
    "com/refinedmods/refinedstorage/neoforge/storage/diskdrive/DiskDriveBlockStateModel.class",
    "com/refinedmods/refinedstorage/neoforge/storage/diskinterface/DiskInterfaceBlockStateModel.class",
    "com/refinedmods/refinedstorage/neoforge/storage/portablegrid/PortableGridBlockStateModel.class",
    "com/refinedmods/refinedstorage/neoforge/networking/CableBlockStateModel.class",
]


def find_asm_classpath():
    roots = [
        r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\asm",
    ]
    jars = []
    for root in roots:
        if os.path.isdir(root):
            for dp, _, fns in os.walk(root):
                for fn in sorted(fns):
                    if fn.endswith(".jar"):
                        jars.append(os.path.join(dp, fn))
            if jars:
                break
    if not jars:
        raise RuntimeError("Could not locate OW2 ASM 9.x JARs")
    return os.pathsep.join(jars)


def compile_helper(tmp_dir, asm_cp):
    src = os.path.join(tmp_dir, "PatchRsPrebakeModels.java")
    with open(src, "w", encoding="utf-8") as f:
        f.write(JAVA_SRC)
    subprocess.run(
        ["javac", "-cp", asm_cp, "-d", tmp_dir, src],
        check=True,
    )


def rewrite_jar_deterministic(jar_path, replacements):
    tmp_jar = jar_path + ".tmp"
    with zipfile.ZipFile(jar_path, "r") as zin:
        infos = sorted(zin.infolist(), key=lambda i: i.filename)
        with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in infos:
                data = replacements.get(info.filename, zin.read(info.filename))
                zi = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_STORED if info.filename.endswith("/") else zipfile.ZIP_DEFLATED
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
    os.replace(tmp_jar, jar_path)


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("jar_path")
    args = ap.parse_args()

    if not os.path.isfile(args.jar_path):
        print(f"ERROR: JAR not found: {args.jar_path}", file=sys.stderr)
        sys.exit(2)

    try:
        with zipfile.ZipFile(args.jar_path, "r") as z:
            names = set(z.namelist())
            missing = [c for c in TARGET_CLASSES if c not in names]
            if missing:
                print(f"ERROR: Target classes not found in JAR: {missing}", file=sys.stderr)
                sys.exit(2)
    except zipfile.BadZipFile:
        print(f"ERROR: Not a valid JAR/ZIP: {args.jar_path}", file=sys.stderr)
        sys.exit(2)

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory() as tmp:
        compile_helper(tmp, asm_cp)
        cp = tmp + os.pathsep + asm_cp

        if args.check:
            all_patched = True
            with zipfile.ZipFile(args.jar_path, "r") as z:
                for cls in TARGET_CLASSES:
                    in_f = os.path.join(tmp, os.path.basename(cls))
                    with open(in_f, "wb") as f:
                        f.write(z.read(cls))
                    r = subprocess.run(["java", "-cp", cp, "PatchRsPrebakeModels", "--check", in_f])
                    if r.returncode != 0:
                        all_patched = False
            sys.exit(0 if all_patched else 1)

        replacements = {}
        with zipfile.ZipFile(args.jar_path, "r") as z:
            for cls in TARGET_CLASSES:
                in_f = os.path.join(tmp, "in_" + os.path.basename(cls))
                out_f = os.path.join(tmp, "out_" + os.path.basename(cls))
                with open(in_f, "wb") as f:
                    f.write(z.read(cls))
                subprocess.run(
                    ["java", "-cp", cp, "PatchRsPrebakeModels", "--apply", in_f, out_f],
                    check=True,
                )
                with open(out_f, "rb") as f:
                    replacements[cls] = f.read()

        rewrite_jar_deterministic(args.jar_path, replacements)
        print(f"OK: Patched {len(replacements)} RefinedStorage BlockStateModel classes in {args.jar_path}")


if __name__ == "__main__":
    main()
