#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Storage-Addons-Suite-26.4.jar (Slice 9: Pipez & Modular Routers).

Fixes (does NOT touch storagedrawers or toms_storage):
1. Pipez (de/maxhenkel/pipez/):
   - Emits de/maxhenkel/pipez/OalgoPipezCache caching Direction.values() and 6 Quaternionf rotations.
   - Rewrites all 18 non-<clinit> Direction.values() calls across de/maxhenkel/pipez/** to cached DIRECTIONS.
   - PipeRenderer.getRotation(Direction): returns cached Quaternionf (eliminates per-frame alloc per extracting side).
   - PipeBlock.neighborChanged: replaces Collection.stream().allMatch(...) + lambda alloc with zero-alloc loop.
   - PipeTileEntity.updateConnectionCache: replaces map.entrySet().stream().findAny().get() with iterator().next().
2. Modular Routers (me/desht/modularrouters/):
   - RegexFilterScreen$RegexTextField.mouseClicked: fixes SDL3 bug where button == 1 (Left-Click!) wiped
     the regex input field via setValue("") -> checks button == 3 (SDL3 Right-Click).
   - ModularRouterBER.extractRenderState: fast-paths empty beams (Collections.emptyList()) and replaces
     stream().map().toList() with pre-sized ArrayList loop.
   - CompiledVacuumModule.handleItemMode: removes duplicate getTarget() lookup.
   - CompiledSenderModule2.findTargetInventory: removes duplicate Optional.get() call.
   - CompiledFluidModule.tryPourOutFluid: guards entry with level.isLoaded(pos).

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

from jar_tools import find_asm_classpath, find_java_tool, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Storage-Addons-Suite-26.4.jar")

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchPipezMrSlice9 {
    private static final String HELPER = "de/maxhenkel/pipez/OalgoPipezCache";
    private static final String DIR = "net/minecraft/core/Direction";
    private static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";
    private static final String QUAT = "org/joml/Quaternionf";
    private static final String QUAT_ARR = "[Lorg/joml/Quaternionf;";
    private static final String AXIS = "com/mojang/math/Axis";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String PIPE_BLOCK = "de/maxhenkel/pipez/blocks/PipeBlock";
    private static final String PIPE_TE = "de/maxhenkel/pipez/blocks/tileentity/PipeTileEntity";
    private static final String PIPE_REN = "de/maxhenkel/pipez/blocks/tileentity/render/PipeRenderer";
    private static final String MR_REGEX = "me/desht/modularrouters/client/gui/filter/RegexFilterScreen$RegexTextField";
    private static final String MR_BER = "me/desht/modularrouters/client/render/blockentity/ModularRouterBER";
    private static final String MR_BE = "me/desht/modularrouters/block/tile/ModularRouterBlockEntity";
    private static final String MR_RS = "me/desht/modularrouters/client/render/blockentity/ModularRouterRenderState";
    private static final String MR_BEAM = "me/desht/modularrouters/util/BeamData";
    private static final String MR_RBEAM = "me/desht/modularrouters/client/render/blockentity/ModularRouterRenderState$RenderedBeamData";
    private static final String MR_VAC = "me/desht/modularrouters/logic/compiled/CompiledVacuumModule";
    private static final String MR_SND2 = "me/desht/modularrouters/logic/compiled/CompiledSenderModule2";
    private static final String MR_FLUID = "me/desht/modularrouters/logic/compiled/CompiledFluidModule";

    private static byte[] buildHelper() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";

        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "DIRECTIONS", DIR_ARR, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "ROTATIONS", QUAT_ARR, null, null));

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // public static boolean allPropertiesEqual(BlockState a, BlockState b)
        MethodNode eq = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "allPropertiesEqual", "(L" + BLOCK_STATE + ";L" + BLOCK_STATE + ";)Z", null, null);
        LabelNode loop = new LabelNode(), done = new LabelNode();
        eq.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        eq.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getProperties", "()Ljava/util/Collection;", false));
        eq.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        eq.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        eq.instructions.add(loop);
        eq.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{BLOCK_STATE, BLOCK_STATE, "java/util/Iterator"}, 0, new Object[0]));
        eq.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        eq.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        eq.instructions.add(new JumpInsnNode(Opcodes.IFEQ, done));
        eq.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        eq.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        eq.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/properties/Property"));
        eq.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        eq.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        eq.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        eq.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        eq.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        eq.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        eq.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        eq.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        eq.instructions.add(new JumpInsnNode(Opcodes.IFNE, loop));
        eq.instructions.add(new InsnNode(Opcodes.ICONST_0));
        eq.instructions.add(new InsnNode(Opcodes.IRETURN));
        eq.instructions.add(done);
        eq.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{BLOCK_STATE, BLOCK_STATE, "java/util/Iterator"}, 0, new Object[0]));
        eq.instructions.add(new InsnNode(Opcodes.ICONST_1));
        eq.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(eq);

        // public static Map.Entry firstEntry(Map map)
        MethodNode fe = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "firstEntry", "(Ljava/util/Map;)Ljava/util/Map$Entry;", null, null);
        fe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fe.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        fe.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        fe.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        fe.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        fe.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(fe);

        // <clinit>: DIRECTIONS and ROTATIONS matching PipeRenderer.getRotation exactly:
        // NORTH(2)=id, SOUTH(3)=YP 180, WEST(4)=YP 90, EAST(5)=YP 270, UP(1)=XP 90, DOWN(0)=XP 270
        MethodNode cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
        cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "DIRECTIONS", DIR_ARR));
        cl.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        cl.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, QUAT));
        cl.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        addRot(cl.instructions, "DOWN", "XP", 270.0f);
        addRot(cl.instructions, "UP", "XP", 90.0f);
        addRot(cl.instructions, "NORTH", null, 0.0f);
        addRot(cl.instructions, "SOUTH", "YP", 180.0f);
        addRot(cl.instructions, "WEST", "YP", 90.0f);
        addRot(cl.instructions, "EAST", "YP", 270.0f);
        cl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "ROTATIONS", QUAT_ARR));
        cl.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(cl);

        return emitAndVerify(cn);
    }

    private static void addRot(InsnList il, String dirName, String axisName, float deg) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DIR, dirName, "L" + DIR + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIR, "ordinal", "()I", false));
        il.add(new TypeInsnNode(Opcodes.NEW, QUAT));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, QUAT, "<init>", "()V", false));
        if (axisName != null) {
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AXIS, axisName, "L" + AXIS + ";"));
            il.add(new LdcInsnNode(Float.valueOf(deg)));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, AXIS, "rotationDegrees", "(F)L" + QUAT + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, QUAT, "mul", "(Lorg/joml/Quaternionfc;)L" + QUAT + ";", false));
        }
        il.add(new InsnNode(Opcodes.AASTORE));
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

    private static int rewriteDirValues(ClassNode cn) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESTATIC
                        && DIR.equals(m.owner) && "values".equals(m.name) && ("()" + DIR_ARR).equals(m.desc)) {
                    mn.instructions.set(n, new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "DIRECTIONS", DIR_ARR));
                    count++;
                }
            }
        }
        return count;
    }

    private static void patchPipeRenderer(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getRotation", "(L" + DIR + ";)L" + QUAT + ";");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "ROTATIONS", QUAT_ARR));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIR, "ordinal", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.AALOAD));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
    }

    private static void patchPipeBlock(ClassNode cn) {
        MethodNode mn = findMethod(cn, "neighborChanged",
            "(L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/Block;Lnet/minecraft/world/level/redstone/Orientation;Z)V");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && BLOCK_STATE.equals(m.owner) && "getProperties".equals(m.name)) {
                start = n;
            }
            if (start != null && n instanceof MethodInsnNode m && "java/util/stream/Stream".equals(m.owner) && "allMatch".equals(m.name)) {
                end = n;
                break;
            }
        }
        if (start == null || end == null) throw new IllegalStateException("PipeBlock stream not found");
        // Insert aload 7 before start, remove start..end, invoke allPropertiesEqual(state, newState)
        mn.instructions.insertBefore(start, new VarInsnNode(Opcodes.ALOAD, 7));
        AbstractInsnNode cur = start;
        while (cur != end) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.set(end, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "allPropertiesEqual", "(L" + BLOCK_STATE + ";L" + BLOCK_STATE + ";)Z", false));
    }

    private static void patchPipeTileEntity(ClassNode cn) {
        MethodNode mn = findMethod(cn, "updateConnectionCache", "()V");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/Map".equals(m.owner) && "entrySet".equals(m.name)) start = n;
            if (start != null && n instanceof MethodInsnNode m && "java/util/Optional".equals(m.owner) && "get".equals(m.name)) { end = n; break; }
        }
        if (start == null || end == null) throw new IllegalStateException("PipeTileEntity stream not found");
        AbstractInsnNode cur = start;
        while (cur != end) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.set(end, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "firstEntry", "(Ljava/util/Map;)Ljava/util/Map$Entry;", false));
    }

    private static void patchMrRegexField(ClassNode cn) {
        MethodNode mn = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 7) {
                AbstractInsnNode c = v.getNext();
                if (c != null && c.getOpcode() == Opcodes.ICONST_1) {
                    AbstractInsnNode j = c.getNext();
                    if (j instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IF_ICMPNE) {
                        mn.instructions.set(c, new InsnNode(Opcodes.ICONST_3));
                        fixed++;
                    }
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("RegexTextField fixed=" + fixed);
    }

    private static void patchMrBer(ClassNode cn) {
        MethodNode mn = findMethod(cn, "extractRenderState",
            "(L" + MR_BE + ";L" + MR_RS + ";FLnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V");
        // Replace `aload_2; aload_1; getfield beams; stream; ...; toList; putfield state.beams`
        AbstractInsnNode gfield = null, putfield = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && MR_BE.equals(f.owner) && "beams".equals(f.name)) gfield = n;
            if (gfield != null && n instanceof FieldInsnNode f && MR_RS.equals(f.owner) && "beams".equals(f.name)) { putfield = n; break; }
        }
        if (gfield == null || putfield == null) throw new IllegalStateException("ModularRouterBER beams stream not found");
        // Remove aload_2; aload_1; gfield .. putfield
        AbstractInsnNode start = gfield.getPrevious().getPrevious();
        AbstractInsnNode after = putfield.getNext();
        AbstractInsnNode cur = start;
        while (cur != after) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        InsnList il = new InsnList();
        LabelNode empty = new LabelNode(), loop = new LabelNode(), done = new LabelNode(), store = new LabelNode();
        Object[] baseLocals = {MR_BER, MR_BE, MR_RS, Opcodes.FLOAT, "net/minecraft/world/phys/Vec3", "net/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay"};
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MR_BE, "beams", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFEQ, empty));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, 10, new Object[]{baseLocals[0], baseLocals[1], baseLocals[2], baseLocals[3], baseLocals[4], baseLocals[5], "java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, MR_BEAM));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MR_BE, "getLevel", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MR_BER, "itemModelResolver", "Lnet/minecraft/client/renderer/item/ItemModelResolver;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MR_RBEAM, "create", "(L" + MR_BEAM + ";L" + LEVEL + ";FLnet/minecraft/client/renderer/item/ItemModelResolver;)L" + MR_RBEAM + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{baseLocals[0], baseLocals[1], baseLocals[2], baseLocals[3], baseLocals[4], baseLocals[5], "java/util/List", Opcodes.INTEGER, "java/util/ArrayList"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.GOTO, store));
        il.add(empty);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{baseLocals[0], baseLocals[1], baseLocals[2], baseLocals[3], baseLocals[4], baseLocals[5], "java/util/List", Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        il.add(store);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{baseLocals[0], baseLocals[1], baseLocals[2], baseLocals[3], baseLocals[4], baseLocals[5], "java/util/List", Opcodes.INTEGER}, 2, new Object[]{MR_RS, "java/util/List"}));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, MR_RS, "beams", "Ljava/util/List;"));
        mn.instructions.insertBefore(after, il);
        mn.localVariables = null;
    }

    private static void patchMrVacuum(ClassNode cn) {
        MethodNode mn = findMethod(cn, "handleItemMode", "(L" + MR_BE + ";)Z");
        AbstractInsnNode firstGet = null, secondGet = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "getTarget".equals(m.name) && "()Ljava/util/Optional;".equals(m.desc)) {
                if (firstGet == null) firstGet = n;
                else { secondGet = n; break; }
            }
        }
        if (firstGet == null || secondGet == null) throw new IllegalStateException("CompiledVacuumModule double getTarget not found");
        // Cache Optional in free local slot and update L2 FrameNode so verifier preserves slot type.
        int slot = mn.maxLocals;
        mn.instructions.insert(firstGet, new VarInsnNode(Opcodes.ASTORE, slot));
        mn.instructions.insert(firstGet.getNext(), new VarInsnNode(Opcodes.ALOAD, slot));
        // Find the IFEQ L2 jump right after isEmpty(), and expand L2's FrameNode to include Optional at `slot`
        for (AbstractInsnNode n = firstGet.getNext(); n != null && n != secondGet; n = n.getNext()) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                AbstractInsnNode f = j.label.getNext();
                while (f instanceof LineNumberNode) f = f.getNext();
                if (f instanceof FrameNode fn) {
                    List<Object> nl = new ArrayList<>(fn.local != null ? fn.local : List.of());
                    while (nl.size() < slot) nl.add(Opcodes.TOP);
                    nl.add("java/util/Optional");
                    mn.instructions.set(fn, new FrameNode(Opcodes.F_NEW, nl.size(), nl.toArray(), 0, new Object[0]));
                }
                break;
            }
        }
        mn.instructions.remove(secondGet.getPrevious());
        mn.instructions.set(secondGet, new VarInsnNode(Opcodes.ALOAD, slot));
        mn.localVariables = null;
    }

    private static void patchMrSender2(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findTargetInventory", "(L" + MR_BE + ";)Ljava/util/Optional;");
        int gets = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/Optional".equals(m.owner) && "get".equals(m.name)) {
                gets++;
                if (gets == 2) {
                    // Replace `aload_2; invokevirtual Optional.get; checkcast ModuleTarget` with `aload_3`
                    AbstractInsnNode prev = n.getPrevious();
                    AbstractInsnNode nxt = n.getNext();
                    mn.instructions.remove(prev);
                    mn.instructions.remove(nxt);
                    mn.instructions.set(n, new VarInsnNode(Opcodes.ALOAD, 3));
                    return;
                }
            }
        }
        throw new IllegalStateException("CompiledSenderModule2 duplicate Optional.get not found");
    }

    private static void patchMrFluid(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tryPourOutFluid",
            "(L" + MR_BE + ";Lnet/neoforged/neoforge/transfer/ResourceHandler;L" + LEVEL + ";L" + BLOCK_POS + ";Z)Z");
        LabelNode loaded = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 3));
        g.add(new VarInsnNode(Opcodes.ALOAD, 4));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, loaded));
        g.add(new InsnNode(Opcodes.ICONST_0));
        g.add(new InsnNode(Opcodes.IRETURN));
        g.add(loaded);
        g.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{MR_FLUID, MR_BE, "net/neoforged/neoforge/transfer/ResourceHandler", LEVEL, BLOCK_POS, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.insert(g);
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
            int totalDir = 0;
            Files.write(outDir.resolve((HELPER + ".class").replace('/', '_')), buildHelper());
            Set<String> handled = new HashSet<>();

            // Pipez Direction.values() sweep + specific patches
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!name.startsWith("de/maxhenkel/pipez/") || !name.endsWith(".class")) continue;
                byte[] b = zf.getInputStream(ze).readAllBytes();
                ClassNode cn = read(b);
                boolean mod = false;
                int c = rewriteDirValues(cn);
                if (c > 0) { totalDir += c; mod = true; }
                if (name.equals(PIPE_REN + ".class")) { patchPipeRenderer(cn); mod = true; }
                if (name.equals(PIPE_BLOCK + ".class")) { patchPipeBlock(cn); mod = true; }
                if (name.equals(PIPE_TE + ".class")) { patchPipeTileEntity(cn); mod = true; }
                if (mod) {
                    Files.write(outDir.resolve(name.replace('/', '_')), emitAndVerify(cn));
                    handled.add(name);
                }
            }
            if (totalDir < 10) throw new IllegalStateException("Expected >=10 Direction.values(), got " + totalDir);

            // Modular Routers patches
            {
                ClassNode cn = read(zf.getInputStream(zf.getEntry(MR_REGEX + ".class")).readAllBytes());
                patchMrRegexField(cn);
                Files.write(outDir.resolve((MR_REGEX + ".class").replace('/', '_')), emitAndVerify(cn));
            }
            {
                ClassNode cn = read(zf.getInputStream(zf.getEntry(MR_BER + ".class")).readAllBytes());
                patchMrBer(cn);
                Files.write(outDir.resolve((MR_BER + ".class").replace('/', '_')), emitAndVerify(cn));
            }
            {
                ClassNode cn = read(zf.getInputStream(zf.getEntry(MR_VAC + ".class")).readAllBytes());
                patchMrVacuum(cn);
                Files.write(outDir.resolve((MR_VAC + ".class").replace('/', '_')), emitAndVerify(cn));
            }
            {
                ClassNode cn = read(zf.getInputStream(zf.getEntry(MR_SND2 + ".class")).readAllBytes());
                patchMrSender2(cn);
                Files.write(outDir.resolve((MR_SND2 + ".class").replace('/', '_')), emitAndVerify(cn));
            }
            {
                ClassNode cn = read(zf.getInputStream(zf.getEntry(MR_FLUID + ".class")).readAllBytes());
                patchMrFluid(cn);
                Files.write(outDir.resolve((MR_FLUID + ".class").replace('/', '_')), emitAndVerify(cn));
            }
            System.out.println("PATCHED dirValues=" + totalDir + " pipezClasses=" + handled.size());
        }
    }
}
"""


def compile_helper(td: Path, asm_cp: str) -> Path:
    src = td / "PatchPipezMrSlice9.java"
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
        return subprocess.check_output([find_java_tool("java"), "-cp", cp, "PatchPipezMrSlice9", "check", str(jar)], text=True).strip()
    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td) / "out"
        st = subprocess.check_output([find_java_tool("java"), "-cp", cp, "PatchPipezMrSlice9", "apply", str(jar), str(out_dir)], text=True).strip()
        if not st.startswith("PATCHED"):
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
            if not name.endswith("OalgoPipezCache.class"):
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
            z.writestr("dummy.txt", b"not pipez")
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
            "de.maxhenkel.pipez.OalgoPipezCache",
            "de.maxhenkel.pipez.blocks.PipeBlock",
            "de.maxhenkel.pipez.blocks.tileentity.PipeTileEntity",
            "de.maxhenkel.pipez.blocks.tileentity.render.PipeRenderer",
            "me.desht.modularrouters.client.gui.filter.RegexFilterScreen$RegexTextField",
            "me.desht.modularrouters.client.render.blockentity.ModularRouterBER",
            "me.desht.modularrouters.logic.compiled.CompiledVacuumModule",
            "me.desht.modularrouters.logic.compiled.CompiledSenderModule2",
            "me.desht.modularrouters.logic.compiled.CompiledFluidModule",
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
