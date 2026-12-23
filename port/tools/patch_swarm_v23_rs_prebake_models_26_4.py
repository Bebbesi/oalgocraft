#!/usr/bin/env python3
"""
Deterministic OW2 ASM 9.x patcher (v2) for RefinedStorage-Suite-26.4.jar:
Fixes custom BlockStateModel rendering (disk_drive, cable, importer, exporter,
external_storage, constructor, destructor, disk_interface, portable_grid) in
Minecraft / NeoForge 26.4 (#2546, #2573, #2584, #2591, #2610):
  1. Switches all 4 custom BlockStateModel implementations
     (DiskDriveBlockStateModel, CableBlockStateModel,
     DiskInterfaceBlockStateModel, PortableGridBlockStateModel) from plain
     BlockStateModel to net.neoforged.neoforge.client.model.DynamicBlockStateModel
     with materialFlags() = -1.
  2. Eliminates ALL ModelBaker.compute(...) calls (both during bake() and during
     chunk-compile collectParts()), fixing BOTH:
       - java.lang.IllegalStateException: Recursive update in ConcurrentHashMap
       - "Requested a model that was not discovered previously" missingno cubes
     Instead, pre-bakes all static BlockStateModelPart arrays directly via
     SimpleModelWrapper.bake(modelBaker, id, rotation) inside each model
     constructor (during Unbaked.bake(ModelBaker)) and reads directly from
     pre-baked instance fields in collectParts().
  3. Adds "textures": {"particle": "#cable"} to cable/core/base.json and
     cable/extension/base.json, eliminating all 32 MaterialBaker missing
     particle WARNs across all 16 dye colors.

Usage:
    python patch_swarm_v23_rs_prebake_models_26_4.py --check <jar>
    python patch_swarm_v23_rs_prebake_models_26_4.py --apply <jar>
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile

JAVA_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import java.nio.file.*;
import java.util.*;

public class PatchRsPrebakeModelsV2 {
    static final String BLOCK_STATE_MODEL = "net/minecraft/client/renderer/block/dispatch/BlockStateModel";
    static final String DYNAMIC_BLOCK_STATE_MODEL = "net/neoforged/neoforge/client/model/DynamicBlockStateModel";
    static final String PART = "net/minecraft/client/renderer/block/dispatch/BlockStateModelPart";
    static final String PART_DESC = "L" + PART + ";";
    static final String PART_ARR = "[L" + PART + ";";
    static final String MODEL_BAKER = "net/minecraft/client/resources/model/ModelBaker";
    static final String MODEL_STATE = "net/minecraft/client/renderer/block/dispatch/ModelState";
    static final String SIMPLE_WRAPPER = "net/minecraft/client/resources/model/SimpleModelWrapper";
    static final String BLOCK_ROT = "net/minecraft/client/renderer/block/dispatch/BlockModelRotation";
    static final String ID = "net/minecraft/resources/Identifier";
    static final String ID_UTIL = "com/refinedmods/refinedstorage/common/util/IdentifierUtil";
    static final String CLIENT_UTIL = "com/refinedmods/refinedstorage/common/util/ClientPlatformUtil";
    static final String ORIENTED_DIR = "com/refinedmods/refinedstorage/common/support/direction/OrientedDirection";
    static final String ORIENTED_DIR_TYPE = "com/refinedmods/refinedstorage/common/support/direction/OrientedDirectionType";
    static final String DIR_TYPE = "com/refinedmods/refinedstorage/common/support/direction/DirectionType";
    static final String DIRECTION = "net/minecraft/core/Direction";
    static final String DYE_COLOR = "net/minecraft/world/item/DyeColor";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String PROPERTY = "net/minecraft/world/level/block/state/properties/Property";
    static final String ENUM_PROP = "net/minecraft/world/level/block/state/properties/EnumProperty";
    static final String BOOL_PROP = "net/minecraft/world/level/block/state/properties/BooleanProperty";
    static final String BLOCK_TINT = "net/minecraft/client/renderer/block/BlockAndTintGetter";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String RANDOM = "net/minecraft/util/RandomSource";
    static final String MODEL_DATA = "net/neoforged/neoforge/model/data/ModelData";
    static final String MODEL_PROP = "net/neoforged/neoforge/model/data/ModelProperty";

    static final String DISK_DRIVE = "com/refinedmods/refinedstorage/neoforge/storage/diskdrive/DiskDriveBlockStateModel";
    static final String DISK_DRIVE_PROPS = "com/refinedmods/refinedstorage/neoforge/storage/diskdrive/DiskDriveRenderingProperties";

    static final String DISK_IFACE = "com/refinedmods/refinedstorage/neoforge/storage/diskinterface/DiskInterfaceBlockStateModel";
    static final String DISK_IFACE_PROPS = "com/refinedmods/refinedstorage/neoforge/storage/diskinterface/DiskInterfaceRenderingProperties";
    static final String ACTIVE_COLORED_BLOCK = "com/refinedmods/refinedstorage/common/support/AbstractActiveColoredDirectionalBlock";

    static final String PORTABLE_GRID = "com/refinedmods/refinedstorage/neoforge/storage/portablegrid/PortableGridBlockStateModel";
    static final String PORTABLE_GRID_PROPS = "com/refinedmods/refinedstorage/neoforge/storage/portablegrid/PortableGridRenderingProperties";
    static final String PORTABLE_GRID_BLOCK = "com/refinedmods/refinedstorage/common/storage/portablegrid/PortableGridBlock";

    static final String CABLE = "com/refinedmods/refinedstorage/neoforge/networking/CableBlockStateModel";
    static final String CABLE_PART = "com/refinedmods/refinedstorage/neoforge/networking/CablePart";
    static final String SIMPLE_CABLE_PART = "com/refinedmods/refinedstorage/neoforge/networking/SimpleCablePart";
    static final String ACTIVE_CABLE_PART = "com/refinedmods/refinedstorage/neoforge/networking/ActiveInactiveCablePart";
    static final String CABLE_CONNS = "com/refinedmods/refinedstorage/common/networking/CableConnections";
    static final String MODEL_PROPS = "com/refinedmods/refinedstorage/neoforge/support/render/ModelProperties";
    static final String ABSTRACT_DIR_BLOCK = "com/refinedmods/refinedstorage/common/support/AbstractDirectionalBlock";
    static final String CD_BLOCK = "com/refinedmods/refinedstorage/common/constructordestructor/AbstractConstructorDestructorBlock";

    static final String MARKER_V4 = "oalgo$prebakeV4";
    static final String OLD_HELPER = "oalgo$prebake";
    static final String OLD_MARKER_V2 = "oalgo$prebakeV2";
    static final String OLD_MARKER_V3 = "oalgo$prebakeV3";

    static final String CP5_DESC = "(L" + BLOCK_TINT + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + RANDOM + ";Ljava/util/List;)V";
    static final String CP2_DESC = "(L" + RANDOM + ";Ljava/util/List;)V";

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name)) return true;
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static void ensureField(ClassNode cn, int access, String name, String desc) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(access, name, desc, null, null));
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static void stripOldV1Helper(ClassNode cn) {
        cn.methods.removeIf(mn -> mn.name.equals(OLD_HELPER)
            || mn.name.equals(OLD_MARKER_V2)
            || mn.name.equals(OLD_MARKER_V3)
            || mn.name.equals("oalgo$bakeOriented")
            || mn.name.equals("oalgo$bakeByDir")
            || mn.name.equals("oalgo$initParts"));
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("<init>")) continue;
            List<AbstractInsnNode> toRemove = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals(OLD_HELPER)) {
                    AbstractInsnNode p = mi.getPrevious();
                    int argCount = Type.getArgumentTypes(mi.desc).length;
                    for (int k = 0; k < argCount && p != null; k++) {
                        toRemove.add(p);
                        p = p.getPrevious();
                    }
                    toRemove.add(mi);
                }
            }
            for (AbstractInsnNode r : toRemove) {
                mn.instructions.remove(r);
            }
        }
    }

    static boolean ctorCallsOalgo(MethodNode ctor) {
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.startsWith("oalgo$")) return true;
        }
        return false;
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

    static void addV4Marker(ClassNode cn) {
        if (!hasMethod(cn, MARKER_V4)) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MARKER_V4, "()Z", null, null);
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.maxStack = 1;
            m.maxLocals = 0;
            cn.methods.add(m);
        }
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

    // Helper: static BlockStateModelPart[] oalgo$bakeOriented(ModelBaker baker, Identifier id)
    static void addBakeOrientedHelper(ClassNode cn) {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$bakeOriented",
            "(L" + MODEL_BAKER + ";L" + ID + ";)" + PART_ARR,
            null, null
        );
        InsnList il = m.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ORIENTED_DIR, "values", "()[L" + ORIENTED_DIR + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, PART));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{"[L" + ORIENTED_DIR + ";", PART_ARR, Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_UTIL, "getRotation", "(L" + ORIENTED_DIR + ";)L" + BLOCK_ROT + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SIMPLE_WRAPPER, "bake", "(L" + MODEL_BAKER + ";L" + ID + ";L" + MODEL_STATE + ";)" + PART_DESC, false));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        m.maxStack = 6;
        m.maxLocals = 5;
        cn.methods.add(m);
    }

    // Helper: static BlockStateModelPart[] oalgo$bakeByDir(ModelBaker baker, Identifier id)
    static void addBakeByDirHelper(ClassNode cn) {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$bakeByDir",
            "(L" + MODEL_BAKER + ";L" + ID + ";)" + PART_ARR,
            null, null
        );
        InsnList il = m.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIRECTION, "values", "()[L" + DIRECTION + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, PART));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{"[L" + DIRECTION + ";", PART_ARR, Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CABLE, "getRotation", "(L" + DIRECTION + ";)L" + BLOCK_ROT + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SIMPLE_WRAPPER, "bake", "(L" + MODEL_BAKER + ";L" + ID + ";L" + MODEL_STATE + ";)" + PART_DESC, false));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        m.maxStack = 6;
        m.maxLocals = 5;
        cn.methods.add(m);
    }

    static void patchDiskDrive(ClassNode cn) {
        stripOldV1Helper(cn);
        patchInterfaceAndFlags(cn);
        ensureField(cn, Opcodes.ACC_PRIVATE, "oalgo$baseByDir", PART_ARR);
        addBakeOrientedHelper(cn);

        MethodNode ctor = findMethod(cn, "<init>", "(Lnet/minecraft/client/resources/model/sprite/Material$Baked;L" + MODEL_BAKER + ";)V");
        if (ctor == null) throw new IllegalStateException("Missing DiskDriveBlockStateModel.<init>");
        if (!ctorCallsOalgo(ctor)) {
            InsnList init = new InsnList();
            init.add(new VarInsnNode(Opcodes.ALOAD, 0));
            init.add(new VarInsnNode(Opcodes.ALOAD, 2));
            init.add(new FieldInsnNode(Opcodes.GETSTATIC, DISK_DRIVE_PROPS, "BASE_MODEL", "L" + ID + ";"));
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DISK_DRIVE, "oalgo$bakeOriented", "(L" + MODEL_BAKER + ";L" + ID + ";)" + PART_ARR, false));
            init.add(new FieldInsnNode(Opcodes.PUTFIELD, DISK_DRIVE, "oalgo$baseByDir", PART_ARR));
            injectBeforeReturn(ctor, init);
        }

        // Rewrite 5-arg collectParts to use pre-baked oalgo$baseByDir[dir.ordinal()] (zero ModelBaker calls!)
        MethodNode cp5 = findMethod(cn, "collectParts", CP5_DESC);
        if (cp5 == null) throw new IllegalStateException("Missing DiskDrive collectParts(5)");
        cp5.instructions.clear();
        cp5.tryCatchBlocks.clear();
        cp5.localVariables = null;
        InsnList il = cp5.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ORIENTED_DIR_TYPE, "INSTANCE", "L" + DIR_TYPE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DIR_TYPE, "getProperty", "()L" + ENUM_PROP + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "hasProperty", "(L" + PROPERTY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ORIENTED_DIR));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ORIENTED_DIR, "ordinal", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, DISK_DRIVE, "oalgo$baseByDir", PART_ARR));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{ENUM_PROP}, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        cp5.maxStack = 4;
        cp5.maxLocals = 8;

        // 2-arg collectParts
        MethodNode cp2 = findMethod(cn, "collectParts", CP2_DESC);
        if (cp2 != null) {
            cp2.instructions.clear();
            cp2.tryCatchBlocks.clear();
            cp2.localVariables = null;
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, DISK_DRIVE, "oalgo$baseByDir", PART_ARR));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ORIENTED_DIR, "NORTH", "L" + ORIENTED_DIR + ";"));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ORIENTED_DIR, "ordinal", "()I", false));
            cp2.instructions.add(new InsnNode(Opcodes.AALOAD));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            cp2.instructions.add(new InsnNode(Opcodes.POP));
            cp2.instructions.add(new InsnNode(Opcodes.RETURN));
            cp2.maxStack = 4;
            cp2.maxLocals = 3;
        }
        addV4Marker(cn);
    }

    static void patchDiskInterface(ClassNode cn) {
        stripOldV1Helper(cn);
        patchInterfaceAndFlags(cn);
        ensureField(cn, Opcodes.ACC_PRIVATE, "oalgo$inactiveByDir", PART_ARR);
        ensureField(cn, Opcodes.ACC_PRIVATE, "oalgo$activeByDir", PART_ARR);
        addBakeOrientedHelper(cn);

        MethodNode ctor = findMethod(cn, "<init>", "(Lnet/minecraft/client/resources/model/sprite/Material$Baked;L" + MODEL_BAKER + ";L" + DYE_COLOR + ";)V");
        if (ctor == null) throw new IllegalStateException("Missing DiskInterfaceBlockStateModel.<init>");
        if (!ctorCallsOalgo(ctor)) {
            InsnList init = new InsnList();
            init.add(new VarInsnNode(Opcodes.ALOAD, 0));
            init.add(new VarInsnNode(Opcodes.ALOAD, 2));
            init.add(new FieldInsnNode(Opcodes.GETSTATIC, DISK_IFACE_PROPS, "INACTIVE_BASE_MODEL", "L" + ID + ";"));
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DISK_IFACE, "oalgo$bakeOriented", "(L" + MODEL_BAKER + ";L" + ID + ";)" + PART_ARR, false));
            init.add(new FieldInsnNode(Opcodes.PUTFIELD, DISK_IFACE, "oalgo$inactiveByDir", PART_ARR));
            init.add(new VarInsnNode(Opcodes.ALOAD, 0));
            init.add(new VarInsnNode(Opcodes.ALOAD, 2));
            init.add(new VarInsnNode(Opcodes.ALOAD, 3));
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DISK_IFACE_PROPS, "getActiveBaseModel", "(L" + DYE_COLOR + ";)L" + ID + ";", false));
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DISK_IFACE, "oalgo$bakeOriented", "(L" + MODEL_BAKER + ";L" + ID + ";)" + PART_ARR, false));
            init.add(new FieldInsnNode(Opcodes.PUTFIELD, DISK_IFACE, "oalgo$activeByDir", PART_ARR));
            injectBeforeReturn(ctor, init);
        }

        MethodNode cp5 = findMethod(cn, "collectParts", CP5_DESC);
        if (cp5 == null) throw new IllegalStateException("Missing DiskInterface collectParts(5)");
        cp5.instructions.clear();
        cp5.tryCatchBlocks.clear();
        cp5.localVariables = null;
        InsnList il = cp5.instructions;
        LabelNode lInactive = new LabelNode();
        LabelNode lHaveActive = new LabelNode();
        LabelNode lRet = new LabelNode();
        LabelNode lUseInactive = new LabelNode();
        LabelNode lEmit = new LabelNode();
        // boolean active (local 6)
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ACTIVE_COLORED_BLOCK, "ACTIVE", "L" + BOOL_PROP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "hasProperty", "(L" + PROPERTY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lInactive));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ACTIVE_COLORED_BLOCK, "ACTIVE", "L" + BOOL_PROP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveActive));
        il.add(lInactive);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(lHaveActive);
        il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ORIENTED_DIR_TYPE, "INSTANCE", "L" + DIR_TYPE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DIR_TYPE, "getProperty", "()L" + ENUM_PROP + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "hasProperty", "(L" + PROPERTY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ORIENTED_DIR));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ORIENTED_DIR, "ordinal", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUseInactive));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, DISK_IFACE, "oalgo$activeByDir", PART_ARR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new JumpInsnNode(Opcodes.GOTO, lEmit));
        il.add(lUseInactive);
        il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{DISK_IFACE, BLOCK_TINT, BLOCK_POS, BLOCK_STATE, RANDOM, "java/util/List", Opcodes.INTEGER, ENUM_PROP, Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, DISK_IFACE, "oalgo$inactiveByDir", PART_ARR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(lEmit);
        il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{DISK_IFACE, BLOCK_TINT, BLOCK_POS, BLOCK_STATE, RANDOM, "java/util/List", Opcodes.INTEGER, ENUM_PROP, Opcodes.INTEGER, PART_ARR}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{DISK_IFACE, BLOCK_TINT, BLOCK_POS, BLOCK_STATE, RANDOM, "java/util/List", Opcodes.INTEGER, ENUM_PROP}, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        cp5.maxStack = 4;
        cp5.maxLocals = 10;

        MethodNode cp2 = findMethod(cn, "collectParts", CP2_DESC);
        if (cp2 != null) {
            cp2.instructions.clear();
            cp2.tryCatchBlocks.clear();
            cp2.localVariables = null;
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, DISK_IFACE, "oalgo$inactiveByDir", PART_ARR));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ORIENTED_DIR, "NORTH", "L" + ORIENTED_DIR + ";"));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ORIENTED_DIR, "ordinal", "()I", false));
            cp2.instructions.add(new InsnNode(Opcodes.AALOAD));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            cp2.instructions.add(new InsnNode(Opcodes.POP));
            cp2.instructions.add(new InsnNode(Opcodes.RETURN));
            cp2.maxStack = 4;
            cp2.maxLocals = 3;
        }
        addV4Marker(cn);
    }

    static void patchPortableGrid(ClassNode cn) {
        stripOldV1Helper(cn);
        patchInterfaceAndFlags(cn);
        ensureField(cn, Opcodes.ACC_PRIVATE, "oalgo$inactiveByDir", PART_ARR);
        ensureField(cn, Opcodes.ACC_PRIVATE, "oalgo$activeByDir", PART_ARR);
        addBakeOrientedHelper(cn);

        MethodNode ctor = findMethod(cn, "<init>", "(Lnet/minecraft/client/resources/model/sprite/Material$Baked;L" + MODEL_BAKER + ";)V");
        if (ctor == null) throw new IllegalStateException("Missing PortableGridBlockStateModel.<init>");
        if (!ctorCallsOalgo(ctor)) {
            InsnList init = new InsnList();
            init.add(new VarInsnNode(Opcodes.ALOAD, 0));
            init.add(new VarInsnNode(Opcodes.ALOAD, 2));
            init.add(new FieldInsnNode(Opcodes.GETSTATIC, PORTABLE_GRID_PROPS, "INACTIVE_MODEL", "L" + ID + ";"));
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PORTABLE_GRID, "oalgo$bakeOriented", "(L" + MODEL_BAKER + ";L" + ID + ";)" + PART_ARR, false));
            init.add(new FieldInsnNode(Opcodes.PUTFIELD, PORTABLE_GRID, "oalgo$inactiveByDir", PART_ARR));
            init.add(new VarInsnNode(Opcodes.ALOAD, 0));
            init.add(new VarInsnNode(Opcodes.ALOAD, 2));
            init.add(new FieldInsnNode(Opcodes.GETSTATIC, PORTABLE_GRID_PROPS, "ACTIVE_MODEL", "L" + ID + ";"));
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PORTABLE_GRID, "oalgo$bakeOriented", "(L" + MODEL_BAKER + ";L" + ID + ";)" + PART_ARR, false));
            init.add(new FieldInsnNode(Opcodes.PUTFIELD, PORTABLE_GRID, "oalgo$activeByDir", PART_ARR));
            injectBeforeReturn(ctor, init);
        }

        MethodNode cp5 = findMethod(cn, "collectParts", CP5_DESC);
        if (cp5 == null) throw new IllegalStateException("Missing PortableGrid collectParts(5)");
        cp5.instructions.clear();
        cp5.tryCatchBlocks.clear();
        cp5.localVariables = null;
        InsnList il = cp5.instructions;
        LabelNode lInactive = new LabelNode();
        LabelNode lHaveActive = new LabelNode();
        LabelNode lRet = new LabelNode();
        LabelNode lUseInactive = new LabelNode();
        LabelNode lEmit = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PORTABLE_GRID_BLOCK, "ACTIVE", "L" + BOOL_PROP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "hasProperty", "(L" + PROPERTY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lInactive));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PORTABLE_GRID_BLOCK, "ACTIVE", "L" + BOOL_PROP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveActive));
        il.add(lInactive);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(lHaveActive);
        il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ORIENTED_DIR_TYPE, "INSTANCE", "L" + DIR_TYPE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DIR_TYPE, "getProperty", "()L" + ENUM_PROP + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "hasProperty", "(L" + PROPERTY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ORIENTED_DIR));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ORIENTED_DIR, "ordinal", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUseInactive));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, PORTABLE_GRID, "oalgo$activeByDir", PART_ARR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new JumpInsnNode(Opcodes.GOTO, lEmit));
        il.add(lUseInactive);
        il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{PORTABLE_GRID, BLOCK_TINT, BLOCK_POS, BLOCK_STATE, RANDOM, "java/util/List", Opcodes.INTEGER, ENUM_PROP, Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, PORTABLE_GRID, "oalgo$inactiveByDir", PART_ARR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(lEmit);
        il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{PORTABLE_GRID, BLOCK_TINT, BLOCK_POS, BLOCK_STATE, RANDOM, "java/util/List", Opcodes.INTEGER, ENUM_PROP, Opcodes.INTEGER, PART_ARR}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{PORTABLE_GRID, BLOCK_TINT, BLOCK_POS, BLOCK_STATE, RANDOM, "java/util/List", Opcodes.INTEGER, ENUM_PROP}, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        cp5.maxStack = 4;
        cp5.maxLocals = 10;

        MethodNode cp2 = findMethod(cn, "collectParts", CP2_DESC);
        if (cp2 != null) {
            cp2.instructions.clear();
            cp2.tryCatchBlocks.clear();
            cp2.localVariables = null;
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, PORTABLE_GRID, "oalgo$inactiveByDir", PART_ARR));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ORIENTED_DIR, "NORTH", "L" + ORIENTED_DIR + ";"));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ORIENTED_DIR, "ordinal", "()I", false));
            cp2.instructions.add(new InsnNode(Opcodes.AALOAD));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            cp2.instructions.add(new InsnNode(Opcodes.POP));
            cp2.instructions.add(new InsnNode(Opcodes.RETURN));
            cp2.maxStack = 4;
            cp2.maxLocals = 3;
        }
        addV4Marker(cn);
    }

    static void patchCable(ClassNode cn) {
        stripOldV1Helper(cn);
        patchInterfaceAndFlags(cn);
        ensureField(cn, Opcodes.ACC_PRIVATE, "oalgo$core", PART_DESC);
        ensureField(cn, Opcodes.ACC_PRIVATE, "oalgo$extByDir", PART_ARR);
        ensureField(cn, Opcodes.ACC_PRIVATE, "oalgo$partInactiveByDir", PART_ARR);
        ensureField(cn, Opcodes.ACC_PRIVATE, "oalgo$partActiveByDir", PART_ARR);
        addBakeByDirHelper(cn);

        // Private instance helper: void oalgo$initParts(ModelBaker baker, DyeColor color, CablePart part)
        MethodNode initH = new MethodNode(
            Opcodes.ACC_PRIVATE,
            "oalgo$initParts",
            "(L" + MODEL_BAKER + ";L" + DYE_COLOR + ";L" + CABLE_PART + ";)V",
            null, null
        );
        InsnList hi = initH.instructions;
        LabelNode lCheckActive = new LabelNode();
        LabelNode lDonePart = new LabelNode();
        // String cName = color.getName(); (local 4)
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DYE_COLOR, "getName", "()Ljava/lang/String;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // this.oalgo$core = SimpleModelWrapper.bake(baker, IdentifierUtil.createIdentifier("block/cable/core/".concat(cName)), BlockModelRotation.IDENTITY);
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new LdcInsnNode("block/cable/core/"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ID_UTIL, "createIdentifier", "(Ljava/lang/String;)L" + ID + ";", false));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCK_ROT, "IDENTITY", "L" + BLOCK_ROT + ";"));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SIMPLE_WRAPPER, "bake", "(L" + MODEL_BAKER + ";L" + ID + ";L" + MODEL_STATE + ";)" + PART_DESC, false));
        hi.add(new FieldInsnNode(Opcodes.PUTFIELD, CABLE, "oalgo$core", PART_DESC));
        // this.oalgo$extByDir = oalgo$bakeByDir(baker, IdentifierUtil.createIdentifier("block/cable/extension/".concat(cName)));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new LdcInsnNode("block/cable/extension/"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ID_UTIL, "createIdentifier", "(Ljava/lang/String;)L" + ID + ";", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CABLE, "oalgo$bakeByDir", "(L" + MODEL_BAKER + ";L" + ID + ";)" + PART_ARR, false));
        hi.add(new FieldInsnNode(Opcodes.PUTFIELD, CABLE, "oalgo$extByDir", PART_ARR));
        // if (part instanceof SimpleCablePart scp) { oalgo$partInactiveByDir = oalgo$bakeByDir(baker, scp.model); }
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, SIMPLE_CABLE_PART));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lCheckActive));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, SIMPLE_CABLE_PART));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, SIMPLE_CABLE_PART, "model", "L" + ID + ";"));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CABLE, "oalgo$bakeByDir", "(L" + MODEL_BAKER + ";L" + ID + ";)" + PART_ARR, false));
        hi.add(new FieldInsnNode(Opcodes.PUTFIELD, CABLE, "oalgo$partInactiveByDir", PART_ARR));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lDonePart));
        // else if (part instanceof ActiveInactiveCablePart acp) { ... }
        hi.add(lCheckActive);
        hi.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/String"}, 0, null));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, ACTIVE_CABLE_PART));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lDonePart));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, ACTIVE_CABLE_PART));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, ACTIVE_CABLE_PART, "inactiveModel", "L" + ID + ";"));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CABLE, "oalgo$bakeByDir", "(L" + MODEL_BAKER + ";L" + ID + ";)" + PART_ARR, false));
        hi.add(new FieldInsnNode(Opcodes.PUTFIELD, CABLE, "oalgo$partInactiveByDir", PART_ARR));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, ACTIVE_CABLE_PART, "activeModel", "L" + ID + ";"));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CABLE, "oalgo$bakeByDir", "(L" + MODEL_BAKER + ";L" + ID + ";)" + PART_ARR, false));
        hi.add(new FieldInsnNode(Opcodes.PUTFIELD, CABLE, "oalgo$partActiveByDir", PART_ARR));
        hi.add(lDonePart);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new InsnNode(Opcodes.RETURN));
        initH.maxStack = 6;
        initH.maxLocals = 6;
        cn.methods.add(initH);

        MethodNode ctor = findMethod(cn, "<init>", "(Lnet/minecraft/client/resources/model/sprite/Material$Baked;L" + MODEL_BAKER + ";L" + DYE_COLOR + ";L" + CABLE_PART + ";)V");
        if (ctor == null) throw new IllegalStateException("Missing CableBlockStateModel.<init>");
        if (!ctorCallsOalgo(ctor)) {
            InsnList call = new InsnList();
            call.add(new VarInsnNode(Opcodes.ALOAD, 0));
            call.add(new VarInsnNode(Opcodes.ALOAD, 2));
            call.add(new VarInsnNode(Opcodes.ALOAD, 3));
            call.add(new VarInsnNode(Opcodes.ALOAD, 4));
            call.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CABLE, "oalgo$initParts", "(L" + MODEL_BAKER + ";L" + DYE_COLOR + ";L" + CABLE_PART + ";)V", false));
            injectBeforeReturn(ctor, call);
        }

        // Rewrite 5-arg collectParts to use pre-baked fields ONLY (zero ModelBaker calls!)
        MethodNode cp5 = findMethod(cn, "collectParts", CP5_DESC);
        if (cp5 == null) throw new IllegalStateException("Missing Cable collectParts(5)");
        cp5.instructions.clear();
        cp5.tryCatchBlocks.clear();
        cp5.localVariables = null;
        InsnList il = cp5.instructions;
        LabelNode lAfterConns = new LabelNode();
        LabelNode lDirLoop = new LabelNode();
        LabelNode lDirNext = new LabelNode();
        LabelNode lAfterPart = new LabelNode();
        LabelNode lPartInactive = new LabelNode();
        // parts.add(this.oalgo$core);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CABLE, "oalgo$core", PART_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        // CableConnections conns = level.getModelData(pos).get(ModelProperties.CABLE_CONNECTIONS); (local 6)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BLOCK_TINT, "getModelData", "(L" + BLOCK_POS + ";)L" + MODEL_DATA + ";", true));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MODEL_PROPS, "CABLE_CONNECTIONS", "L" + MODEL_PROP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODEL_DATA, "get", "(L" + MODEL_PROP + ";)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CABLE_CONNS));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterConns));
        // for (Direction d : Direction.values()) if (conns.isConnected(d)) parts.add(oalgo$extByDir[d.ordinal()]);
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIRECTION, "values", "()[L" + DIRECTION + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(lDirLoop);
        il.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{CABLE_CONNS, "[L" + DIRECTION + ";", Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterConns));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CABLE_CONNS, "isConnected", "(L" + DIRECTION + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDirNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CABLE, "oalgo$extByDir", PART_ARR));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lDirNext);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDirLoop));
        // Part attachment (importer/exporter/external_storage/constructor/destructor)
        il.add(lAfterConns);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{CABLE, BLOCK_TINT, BLOCK_POS, BLOCK_STATE, RANDOM, "java/util/List", CABLE_CONNS}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CABLE, "oalgo$partInactiveByDir", PART_ARR));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterPart));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ABSTRACT_DIR_BLOCK));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterPart));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ABSTRACT_DIR_BLOCK));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ABSTRACT_DIR_BLOCK, "getDirection", "(L" + BLOCK_STATE + ";)Ljava/lang/Enum;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, DIRECTION));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterPart));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, DIRECTION));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "ordinal", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        // If active array != null && state has ACTIVE && state.getValue(ACTIVE) -> emit active, else inactive
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CABLE, "oalgo$partActiveByDir", PART_ARR));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lPartInactive));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CD_BLOCK, "ACTIVE", "L" + BOOL_PROP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "hasProperty", "(L" + PROPERTY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPartInactive));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CD_BLOCK, "ACTIVE", "L" + BOOL_PROP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPartInactive));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CABLE, "oalgo$partActiveByDir", PART_ARR));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterPart));
        il.add(lPartInactive);
        il.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{"net/minecraft/world/level/block/Block", "java/lang/Enum", Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CABLE, "oalgo$partInactiveByDir", PART_ARR));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lAfterPart);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{CABLE, BLOCK_TINT, BLOCK_POS, BLOCK_STATE, RANDOM, "java/util/List", CABLE_CONNS}, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        cp5.maxStack = 4;
        cp5.maxLocals = 10;

        // 2-arg collectParts
        MethodNode cp2 = findMethod(cn, "collectParts", CP2_DESC);
        if (cp2 != null) {
            cp2.instructions.clear();
            cp2.tryCatchBlocks.clear();
            cp2.localVariables = null;
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            cp2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cp2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CABLE, "oalgo$core", PART_DESC));
            cp2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            cp2.instructions.add(new InsnNode(Opcodes.POP));
            cp2.instructions.add(new InsnNode(Opcodes.RETURN));
            cp2.maxStack = 3;
            cp2.maxLocals = 3;
        }
        addV4Marker(cn);
    }

    static boolean isPartFieldsPublic(ClassNode cn) {
        for (FieldNode fn : cn.fields) {
            if ((fn.name.equals("model") || fn.name.equals("activeModel") || fn.name.equals("inactiveModel"))
                && (fn.access & Opcodes.ACC_PUBLIC) == 0) {
                return false;
            }
        }
        return true;
    }

    static void makePartFieldsPublic(ClassNode cn) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals("model") || fn.name.equals("activeModel") || fn.name.equals("inactiveModel")) {
                fn.access = (fn.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
            }
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;
        byte[] bytes = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        boolean isCablePart = cn.name.equals(SIMPLE_CABLE_PART) || cn.name.equals(ACTIVE_CABLE_PART);
        boolean patched = isCablePart ? isPartFieldsPublic(cn) : hasMethod(cn, MARKER_V4);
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
            case SIMPLE_CABLE_PART, ACTIVE_CABLE_PART -> makePartFieldsPublic(cn);
            default -> throw new IllegalArgumentException("Unexpected class: " + cn.name);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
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
    "com/refinedmods/refinedstorage/neoforge/networking/SimpleCablePart.class",
    "com/refinedmods/refinedstorage/neoforge/networking/ActiveInactiveCablePart.class",
]

PARTICLE_MODEL_JSONS = {
    "assets/refinedstorage/models/block/cable/core/base.json": "#cable",
    "assets/refinedstorage/models/block/cable/extension/base.json": "#cable",
    "assets/refinedstorage/models/block/destructor/active.json": "#front",
    "assets/refinedstorage/models/block/destructor/inactive.json": "#front",
    "assets/refinedstorage/models/block/constructor/active.json": "#front",
    "assets/refinedstorage/models/block/constructor/inactive.json": "#front",
    "assets/refinedstorage/models/block/importer/base.json": "#border",
    "assets/refinedstorage/models/block/exporter/base.json": "#border",
    "assets/refinedstorage/models/block/external_storage/base.json": "#border",
}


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
    src = os.path.join(tmp_dir, "PatchRsPrebakeModelsV2.java")
    with open(src, "w", encoding="utf-8") as f:
        f.write(JAVA_SRC)
    subprocess.run(["javac", "-cp", asm_cp, "-d", tmp_dir, src], check=True)


def check_particle_json(raw_bytes, expected_particle):
    obj = json.loads(raw_bytes.decode("utf-8"))
    tex = obj.get("textures")
    return isinstance(tex, dict) and tex.get("particle") == expected_particle


def patch_particle_json(raw_bytes, expected_particle):
    obj = json.loads(raw_bytes.decode("utf-8"))
    tex = obj.get("textures")
    if not isinstance(tex, dict):
        tex = {}
        obj["textures"] = tex
    tex["particle"] = expected_particle
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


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
            missing = [c for c in TARGET_CLASSES + list(PARTICLE_MODEL_JSONS.keys()) if c not in names]
            if missing:
                print(f"ERROR: Target entries not found in JAR: {missing}", file=sys.stderr)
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
                    r = subprocess.run(["java", "-cp", cp, "PatchRsPrebakeModelsV2", "--check", in_f])
                    if r.returncode != 0:
                        all_patched = False
                for jp, particle_val in PARTICLE_MODEL_JSONS.items():
                    ok = check_particle_json(z.read(jp), particle_val)
                    print(f"{jp}: {'PATCHED' if ok else 'UNPATCHED'}")
                    if not ok:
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
                    ["java", "-cp", cp, "PatchRsPrebakeModelsV2", "--apply", in_f, out_f],
                    check=True,
                )
                with open(out_f, "rb") as f:
                    replacements[cls] = f.read()
            for jp, particle_val in PARTICLE_MODEL_JSONS.items():
                raw = z.read(jp)
                if not check_particle_json(raw, particle_val):
                    replacements[jp] = patch_particle_json(raw, particle_val)
                    print(f"{jp}: PATCHED_OK")
                else:
                    print(f"{jp}: ALREADY_PATCHED")

        rewrite_jar_deterministic(args.jar_path, replacements)
        print(f"OK: Patched {len(TARGET_CLASSES)} RS classes + {len(PARTICLE_MODEL_JSONS)} particle model JSONs in {args.jar_path}")


if __name__ == "__main__":
    main()
