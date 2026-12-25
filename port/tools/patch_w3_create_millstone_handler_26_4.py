#!/usr/bin/env python3
"""Override NeoForge 26.4 ResourceHandler methods on Create MillstoneInventoryHandler.

Root cause (Create 6.0.11 / Create-Suite-26.4.jar):
  `com.simibubi.create.content.kinetics.millstone.MillstoneBlockEntity$MillstoneInventoryHandler`
  extends `CreateCombinedInvWrapper` (which extends NeoForge 26.4's
  `CombinedResourceHandler<ItemResource>`), but only overrides the legacy
  Forge-era methods (`isItemValid`, `insertItem`, `extractItem`).
  It does NOT override the NeoForge 26.4 Transfer API methods (`isValid`,
  `insert`, `extract`) or their erased `Resource` bridge methods.

  As a result, NeoForge hoppers, Create chutes, and any `ResourceHandler`
  caller invoke `CombinedResourceHandler.isValid` / `insert` / `extract`
  directly on `[inputInv, outputInv]`:
    - `outputInv` accepts arbitrary inserted items.
    - `inputInv` accepts unmillable items.
    - Chutes and hoppers below a Millstone extract raw `inputInv` items
      (e.g. `minecraft:wheat`) straight through the Millstone before it can
      finish milling, leaving `create:wheat_flour` output at 0.

  By contrast, Create Crafts & Additions'
  `RollingMillBlockEntity$MillstoneInventoryHandler` in the same suite jar
  already overrides all 5 `ItemResource` methods plus the 5 erased `Resource`
  bridge methods.

Fix (idempotent, deterministic, OW2 ASM 9.x):
  Adds the 5 NeoForge 26.4 `ItemResource` overrides (`isValid`, both `insert`
  overloads, both `extract` overloads) and the 5 corresponding
  `ACC_PUBLIC | ACC_BRIDGE | ACC_SYNTHETIC` generic `Resource` bridge methods
  to `MillstoneBlockEntity$MillstoneInventoryHandler`, matching
  `RollingMillBlockEntity$MillstoneInventoryHandler` semantics:
    - `isValid(slot, resource)`: reject `outputInv` slots; require
      `this$0.canProcess(resource.toStack()) && super.isValid(slot, resource)`.
    - `insert(slot, resource, amount, tx)`: reject when `!isValid(slot, resource)`.
    - `insert(resource, amount, tx)`: require `this$0.canProcess(resource.toStack())`
      and route exclusively to `this$0.inputInv`.
    - `extract(slot, resource, amount, tx)`: reject `inputInv` slots; delegate
      output slots to `super.extract`.
    - `extract(resource, amount, tx)`: delegate exclusively to `this$0.outputInv`.

  Uses `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` with explicit
  `FrameNode`s so existing methods and stack map tables remain untouched.
  Every emitted class is verified with `CheckClassAdapter` (data-flow enabled)
  and `BasicVerifier`. Rewriting uses `jar_tools.rewrite_jar_atomic`,
  preserving entry order, timestamps, attributes, and `ZIP_STORED` on nested jars.

Usage:
  python port/tools/patch_w3_create_millstone_handler_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w3_create_millstone_handler_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w3_create_millstone_handler_26_4.py --self-test <jar_or_mods_dir>
Exit code: 0 patched/up to date, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tool,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
TARGET_CLASS = "com/simibubi/create/content/kinetics/millstone/MillstoneBlockEntity$MillstoneInventoryHandler"
TARGET_ENTRY = TARGET_CLASS + ".class"
NEG_CLASS = "com/simibubi/create/foundation/transfer/CreateCombinedInvWrapper.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchCreateMillstoneHandler {
    static final String OWNER = "com/simibubi/create/content/kinetics/millstone/MillstoneBlockEntity$MillstoneInventoryHandler";
    static final String OUTER = "com/simibubi/create/content/kinetics/millstone/MillstoneBlockEntity";
    static final String OUTER_DESC = "L" + OUTER + ";";
    static final String SUPER = "com/simibubi/create/foundation/transfer/CreateCombinedInvWrapper";
    static final String CISH = "com/simibubi/create/foundation/transfer/CreateItemStackHandler";
    static final String CISH_DESC = "L" + CISH + ";";
    static final String RH = "net/neoforged/neoforge/transfer/ResourceHandler";
    static final String RH_DESC = "L" + RH + ";";
    static final String RES = "net/neoforged/neoforge/transfer/resource/Resource";
    static final String RES_DESC = "L" + RES + ";";
    static final String IRES = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String IRES_DESC = "L" + IRES + ";";
    static final String TX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    static final String TX_DESC = "L" + TX + ";";
    static final String STACK_DESC = "Lnet/minecraft/world/item/ItemStack;";

    static final int PUB = Opcodes.ACC_PUBLIC;
    static final int PUB_BRIDGE = Opcodes.ACC_PUBLIC | Opcodes.ACC_BRIDGE | Opcodes.ACC_SYNTHETIC;

    record MethodSig(int access, String name, String desc) {}

    static final MethodSig[] REQUIRED_NEW_METHODS = new MethodSig[] {
        new MethodSig(PUB, "isValid", "(I" + IRES_DESC + ")Z"),
        new MethodSig(PUB, "insert", "(I" + IRES_DESC + "I" + TX_DESC + ")I"),
        new MethodSig(PUB, "insert", "(" + IRES_DESC + "I" + TX_DESC + ")I"),
        new MethodSig(PUB, "extract", "(I" + IRES_DESC + "I" + TX_DESC + ")I"),
        new MethodSig(PUB, "extract", "(" + IRES_DESC + "I" + TX_DESC + ")I"),
        new MethodSig(PUB_BRIDGE, "isValid", "(I" + RES_DESC + ")Z"),
        new MethodSig(PUB_BRIDGE, "insert", "(I" + RES_DESC + "I" + TX_DESC + ")I"),
        new MethodSig(PUB_BRIDGE, "insert", "(" + RES_DESC + "I" + TX_DESC + ")I"),
        new MethodSig(PUB_BRIDGE, "extract", "(I" + RES_DESC + "I" + TX_DESC + ")I"),
        new MethodSig(PUB_BRIDGE, "extract", "(" + RES_DESC + "I" + TX_DESC + ")I"),
    };

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("synth".equals(mode)) {
            buildSynth(Path.of(args[1]));
            System.out.println("SYNTH_BUILT");
            return;
        }
        if ("check".equals(mode) || "negcheck".equals(mode)) {
            byte[] data = Files.readAllBytes(Path.of(args[1]));
            ClassNode cn = readCn(data);
            String state = inspect(cn);
            if ("negcheck".equals(mode)) {
                throw new IllegalStateException("NEG_UNEXPECTED_STATE " + state);
            }
            if ("PATCHED".equals(state)) {
                System.out.println("PATCHED " + OWNER + " methods=" + REQUIRED_NEW_METHODS.length);
                return;
            }
            if ("UNPATCHED".equals(state)) {
                System.out.println("UNPATCHED " + OWNER);
                System.exit(1);
            }
            throw new IllegalStateException("UNEXPECTED_STATE " + state);
        }
        if ("apply".equals(mode)) {
            Path inPath = Path.of(args[1]);
            Path outPath = Path.of(args[2]);
            byte[] data = Files.readAllBytes(inPath);
            ClassNode cn = readCn(data);
            String state = inspect(cn);
            if ("PATCHED".equals(state)) {
                System.out.println("ALREADY_PATCHED " + OWNER + " methods=" + REQUIRED_NEW_METHODS.length);
                return;
            }
            if (!"UNPATCHED".equals(state)) {
                throw new IllegalStateException("PRECONDITION_FAIL " + state);
            }
            patch(cn);
            byte[] out = writeAndVerify(cn);
            String after = inspect(readCn(out));
            if (!"PATCHED".equals(after)) {
                throw new IllegalStateException("POSTCONDITION_FAIL " + after);
            }
            Files.write(outPath, out);
            System.out.println("PATCHED " + OWNER + " methods=" + REQUIRED_NEW_METHODS.length);
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }

    static ClassNode readCn(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        if (cn.methods == null) return null;
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
        }
        return false;
    }

    static boolean hasCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == opcode
                && owner.equals(mi.owner)
                && name.equals(mi.name)
                && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean hasFieldInsn(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == opcode
                && owner.equals(fi.owner)
                && name.equals(fi.name)
                && desc.equals(fi.desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean isExpectedMethodShape(MethodNode mn, MethodSig sig) {
        if (mn == null || mn.access != sig.access()) return false;
        if (sig.access() == PUB_BRIDGE) {
            return hasCall(mn, Opcodes.INVOKEVIRTUAL, OWNER, sig.name(), sig.desc().replace(RES_DESC, IRES_DESC));
        }
        return switch (sig.name() + sig.desc()) {
            case "isValid(ILnet/neoforged/neoforge/transfer/item/ItemResource;)Z" ->
                hasFieldInsn(mn, Opcodes.GETFIELD, OUTER, "outputInv", CISH_DESC)
                    && hasCall(mn, Opcodes.INVOKEVIRTUAL, OUTER, "canProcess", "(" + STACK_DESC + ")Z")
                    && hasCall(mn, Opcodes.INVOKESPECIAL, SUPER, "isValid", "(I" + RES_DESC + ")Z");
            case "insert(ILnet/neoforged/neoforge/transfer/item/ItemResource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I" ->
                hasCall(mn, Opcodes.INVOKEVIRTUAL, OWNER, "isValid", "(I" + IRES_DESC + ")Z")
                    && hasCall(mn, Opcodes.INVOKESPECIAL, SUPER, "insert", "(I" + RES_DESC + "I" + TX_DESC + ")I");
            case "insert(Lnet/neoforged/neoforge/transfer/item/ItemResource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I" ->
                hasCall(mn, Opcodes.INVOKEVIRTUAL, OUTER, "canProcess", "(" + STACK_DESC + ")Z")
                    && hasFieldInsn(mn, Opcodes.GETFIELD, OUTER, "inputInv", CISH_DESC)
                    && hasCall(mn, Opcodes.INVOKEVIRTUAL, CISH, "insert", "(" + RES_DESC + "I" + TX_DESC + ")I");
            case "extract(ILnet/neoforged/neoforge/transfer/item/ItemResource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I" ->
                hasFieldInsn(mn, Opcodes.GETFIELD, OUTER, "inputInv", CISH_DESC)
                    && hasCall(mn, Opcodes.INVOKESPECIAL, SUPER, "extract", "(I" + RES_DESC + "I" + TX_DESC + ")I");
            case "extract(Lnet/neoforged/neoforge/transfer/item/ItemResource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I" ->
                hasFieldInsn(mn, Opcodes.GETFIELD, OUTER, "outputInv", CISH_DESC)
                    && hasCall(mn, Opcodes.INVOKEVIRTUAL, CISH, "extract", "(" + RES_DESC + "I" + TX_DESC + ")I");
            default -> false;
        };
    }

    static String inspect(ClassNode cn) {
        if (!OWNER.equals(cn.name)) {
            throw new IllegalStateException("WRONG_CLASS expected=" + OWNER + " actual=" + cn.name);
        }
        if (!SUPER.equals(cn.superName)) {
            throw new IllegalStateException("WRONG_SUPER expected=" + SUPER + " actual=" + cn.superName);
        }
        if (!hasField(cn, "this$0", OUTER_DESC)) {
            throw new IllegalStateException("MISSING_FIELD this$0");
        }
        if (findMethod(cn, "isItemValid", "(I" + STACK_DESC + ")Z") == null
            || findMethod(cn, "insertItem", "(I" + STACK_DESC + "Z)" + STACK_DESC) == null
            || findMethod(cn, "extractItem", "(IIZ)" + STACK_DESC) == null) {
            throw new IllegalStateException("MISSING_LEGACY_METHODS");
        }
        int present = 0;
        int valid = 0;
        for (MethodSig sig : REQUIRED_NEW_METHODS) {
            MethodNode mn = findMethod(cn, sig.name(), sig.desc());
            if (mn != null) {
                present++;
                if (isExpectedMethodShape(mn, sig)) valid++;
            }
        }
        if (present == 0) return "UNPATCHED";
        if (present == REQUIRED_NEW_METHODS.length && valid == REQUIRED_NEW_METHODS.length) return "PATCHED";
        return "MIXED(present=" + present + ",valid=" + valid + ",expected=" + REQUIRED_NEW_METHODS.length + ")";
    }

    static void patch(ClassNode cn) {
        cn.methods.add(buildIsValid());
        cn.methods.add(buildInsertSlot());
        cn.methods.add(buildInsertAll());
        cn.methods.add(buildExtractSlot());
        cn.methods.add(buildExtractAll());
        cn.methods.add(buildBridgeExtractAll());
        cn.methods.add(buildBridgeExtractSlot());
        cn.methods.add(buildBridgeInsertAll());
        cn.methods.add(buildBridgeInsertSlot());
        cn.methods.add(buildBridgeIsValid());
    }

    static MethodNode buildIsValid() {
        MethodNode mn = new MethodNode(PUB, "isValid", "(I" + IRES_DESC + ")Z", null, null);
        InsnList il = mn.instructions;
        LabelNode lCheck = new LabelNode();
        LabelNode lFalse = new LabelNode();
        LabelNode lDone = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "this$0", OUTER_DESC));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OUTER, "outputInv", CISH_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getHandlerIndex", "(I)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getHandlerFromIndex", "(I)" + RH_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCheck));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lCheck);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "this$0", OUTER_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IRES, "toStack", "()" + STACK_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OUTER, "canProcess", "(" + STACK_DESC + ")Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SUPER, "isValid", "(I" + RES_DESC + ")Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDone));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[] { Opcodes.INTEGER }));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 3;
        return mn;
    }

    static MethodNode buildInsertSlot() {
        MethodNode mn = new MethodNode(PUB, "insert", "(I" + IRES_DESC + "I" + TX_DESC + ")I", null, null);
        InsnList il = mn.instructions;
        LabelNode lSuper = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "isValid", "(I" + IRES_DESC + ")Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSuper));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lSuper);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SUPER, "insert", "(I" + RES_DESC + "I" + TX_DESC + ")I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 5;
        mn.maxLocals = 5;
        return mn;
    }

    static MethodNode buildInsertAll() {
        MethodNode mn = new MethodNode(PUB, "insert", "(" + IRES_DESC + "I" + TX_DESC + ")I", null, null);
        InsnList il = mn.instructions;
        LabelNode lInsert = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "this$0", OUTER_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IRES, "toStack", "()" + STACK_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OUTER, "canProcess", "(" + STACK_DESC + ")Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lInsert));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lInsert);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "this$0", OUTER_DESC));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OUTER, "inputInv", CISH_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CISH, "insert", "(" + RES_DESC + "I" + TX_DESC + ")I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 4;
        return mn;
    }

    static MethodNode buildExtractSlot() {
        MethodNode mn = new MethodNode(PUB, "extract", "(I" + IRES_DESC + "I" + TX_DESC + ")I", null, null);
        InsnList il = mn.instructions;
        LabelNode lSuper = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "this$0", OUTER_DESC));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OUTER, "inputInv", CISH_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getHandlerIndex", "(I)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getHandlerFromIndex", "(I)" + RH_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lSuper));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lSuper);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SUPER, "extract", "(I" + RES_DESC + "I" + TX_DESC + ")I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 5;
        mn.maxLocals = 5;
        return mn;
    }

    static MethodNode buildExtractAll() {
        MethodNode mn = new MethodNode(PUB, "extract", "(" + IRES_DESC + "I" + TX_DESC + ")I", null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "this$0", OUTER_DESC));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OUTER, "outputInv", CISH_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CISH, "extract", "(" + RES_DESC + "I" + TX_DESC + ")I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 4;
        return mn;
    }

    static MethodNode buildBridgeExtractAll() {
        MethodNode mn = new MethodNode(PUB_BRIDGE, "extract", "(" + RES_DESC + "I" + TX_DESC + ")I", null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IRES));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "extract", "(" + IRES_DESC + "I" + TX_DESC + ")I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 4;
        return mn;
    }

    static MethodNode buildBridgeExtractSlot() {
        MethodNode mn = new MethodNode(PUB_BRIDGE, "extract", "(I" + RES_DESC + "I" + TX_DESC + ")I", null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IRES));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "extract", "(I" + IRES_DESC + "I" + TX_DESC + ")I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 5;
        mn.maxLocals = 5;
        return mn;
    }

    static MethodNode buildBridgeInsertAll() {
        MethodNode mn = new MethodNode(PUB_BRIDGE, "insert", "(" + RES_DESC + "I" + TX_DESC + ")I", null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IRES));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "insert", "(" + IRES_DESC + "I" + TX_DESC + ")I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 4;
        return mn;
    }

    static MethodNode buildBridgeInsertSlot() {
        MethodNode mn = new MethodNode(PUB_BRIDGE, "insert", "(I" + RES_DESC + "I" + TX_DESC + ")I", null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IRES));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "insert", "(I" + IRES_DESC + "I" + TX_DESC + ")I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 5;
        mn.maxLocals = 5;
        return mn;
    }

    static MethodNode buildBridgeIsValid() {
        MethodNode mn = new MethodNode(PUB_BRIDGE, "isValid", "(I" + RES_DESC + ")Z", null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IRES));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "isValid", "(I" + IRES_DESC + ")Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 3;
        mn.maxLocals = 3;
        return mn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);

        ClassNode verifyCn = readCn(out);
        for (MethodNode mn : verifyCn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verifyCn.name, mn);
        }
        return out;
    }

    static void buildSynth(Path outDir) throws Exception {
        Files.createDirectories(outDir);
        Files.write(outDir.resolve("synth_buggy.class"), emitSynth(false));
        Files.write(outDir.resolve("synth_partial.class"), emitSynth(true));
    }

    static byte[] emitSynth(boolean withPartial) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, 0, OWNER, null, SUPER, null);
        cw.visitField(Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "this$0", OUTER_DESC, null, null).visitEnd();

        MethodVisitor init = cw.visitMethod(PUB, "<init>", "(" + OUTER_DESC + ")V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitVarInsn(Opcodes.ALOAD, 1);
        init.visitFieldInsn(Opcodes.PUTFIELD, OWNER, "this$0", OUTER_DESC);
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitInsn(Opcodes.ICONST_2);
        init.visitTypeInsn(Opcodes.ANEWARRAY, RH);
        init.visitInsn(Opcodes.DUP);
        init.visitInsn(Opcodes.ICONST_0);
        init.visitVarInsn(Opcodes.ALOAD, 1);
        init.visitFieldInsn(Opcodes.GETFIELD, OUTER, "inputInv", CISH_DESC);
        init.visitInsn(Opcodes.AASTORE);
        init.visitInsn(Opcodes.DUP);
        init.visitInsn(Opcodes.ICONST_1);
        init.visitVarInsn(Opcodes.ALOAD, 1);
        init.visitFieldInsn(Opcodes.GETFIELD, OUTER, "outputInv", CISH_DESC);
        init.visitInsn(Opcodes.AASTORE);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, SUPER, "<init>", "([" + RH_DESC + ")V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        MethodVisitor mv1 = cw.visitMethod(PUB, "isItemValid", "(I" + STACK_DESC + ")Z", null, null);
        mv1.visitCode();
        mv1.visitInsn(Opcodes.ICONST_1);
        mv1.visitInsn(Opcodes.IRETURN);
        mv1.visitMaxs(0, 0);
        mv1.visitEnd();

        MethodVisitor mv2 = cw.visitMethod(PUB, "insertItem", "(I" + STACK_DESC + "Z)" + STACK_DESC, null, null);
        mv2.visitCode();
        mv2.visitVarInsn(Opcodes.ALOAD, 2);
        mv2.visitInsn(Opcodes.ARETURN);
        mv2.visitMaxs(0, 0);
        mv2.visitEnd();

        MethodVisitor mv3 = cw.visitMethod(PUB, "extractItem", "(IIZ)" + STACK_DESC, null, null);
        mv3.visitCode();
        mv3.visitInsn(Opcodes.ACONST_NULL);
        mv3.visitInsn(Opcodes.ARETURN);
        mv3.visitMaxs(0, 0);
        mv3.visitEnd();

        if (withPartial) {
            MethodVisitor p = cw.visitMethod(PUB, "extract", "(" + IRES_DESC + "I" + TX_DESC + ")I", null, null);
            p.visitCode();
            p.visitInsn(Opcodes.ICONST_0);
            p.visitInsn(Opcodes.IRETURN);
            p.visitMaxs(0, 0);
            p.visitEnd();
        }
        cw.visitEnd();
        return cw.toByteArray();
    }
}
"""

SYNTH_RUNTIME_HARNESS = {
    "net/minecraft/world/item/ItemStack.java": """
package net.minecraft.world.item;
public class ItemStack {
    public static final ItemStack EMPTY = new ItemStack("");
    public final String id;
    public ItemStack(String id) { this.id = id; }
}
""",
    "net/neoforged/neoforge/transfer/resource/Resource.java": """
package net.neoforged.neoforge.transfer.resource;
public interface Resource {}
""",
    "net/neoforged/neoforge/transfer/item/ItemResource.java": """
package net.neoforged.neoforge.transfer.item;
import net.minecraft.world.item.ItemStack;
import net.neoforged.neoforge.transfer.resource.Resource;
public class ItemResource implements Resource {
    public final String id;
    public ItemResource(String id) { this.id = id; }
    public ItemStack toStack() { return new ItemStack(id); }
}
""",
    "net/neoforged/neoforge/transfer/transaction/TransactionContext.java": """
package net.neoforged.neoforge.transfer.transaction;
public interface TransactionContext {}
""",
    "net/neoforged/neoforge/transfer/ResourceHandler.java": """
package net.neoforged.neoforge.transfer;
import net.neoforged.neoforge.transfer.resource.Resource;
import net.neoforged.neoforge.transfer.transaction.TransactionContext;
public interface ResourceHandler<T extends Resource> {
    boolean isValid(int slot, T resource);
    int insert(int slot, T resource, int amount, TransactionContext tx);
    int insert(T resource, int amount, TransactionContext tx);
    int extract(int slot, T resource, int amount, TransactionContext tx);
    int extract(T resource, int amount, TransactionContext tx);
}
""",
    "com/simibubi/create/foundation/transfer/CreateCombinedInvWrapper.java": """
package com.simibubi.create.foundation.transfer;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.resource.Resource;
import net.neoforged.neoforge.transfer.transaction.TransactionContext;
public class CreateCombinedInvWrapper {
    private final ResourceHandler<Resource>[] handlers;
    @SuppressWarnings({"unchecked", "rawtypes"})
    public CreateCombinedInvWrapper(ResourceHandler[] handlers) { this.handlers = handlers; }
    protected int getHandlerIndex(int slot) { return slot == 0 ? 0 : 1; }
    protected ResourceHandler<Resource> getHandlerFromIndex(int idx) { return handlers[idx]; }
    public boolean isValid(int slot, Resource res) { return handlers[getHandlerIndex(slot)].isValid(slot, res); }
    public int insert(int slot, Resource res, int amt, TransactionContext tx) { return handlers[getHandlerIndex(slot)].insert(slot, res, amt, tx); }
    public int extract(int slot, Resource res, int amt, TransactionContext tx) { return handlers[getHandlerIndex(slot)].extract(slot, res, amt, tx); }
}
""",
    "com/simibubi/create/foundation/transfer/CreateItemStackHandler.java": """
package com.simibubi.create.foundation.transfer;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforge.transfer.resource.Resource;
import net.neoforged.neoforge.transfer.transaction.TransactionContext;
public class CreateItemStackHandler implements ResourceHandler<Resource> {
    public final String name;
    public int lastInserted;
    public int lastExtracted;
    public String lastItem;
    public CreateItemStackHandler(String name) { this.name = name; }
    public boolean isValid(int slot, Resource res) { return true; }
    public int insert(int slot, Resource res, int amt, TransactionContext tx) {
        lastInserted += amt; lastItem = ((ItemResource) res).id; return amt;
    }
    public int insert(Resource res, int amt, TransactionContext tx) {
        lastInserted += amt; lastItem = ((ItemResource) res).id; return amt;
    }
    public int extract(int slot, Resource res, int amt, TransactionContext tx) {
        lastExtracted += amt; lastItem = ((ItemResource) res).id; return amt;
    }
    public int extract(Resource res, int amt, TransactionContext tx) {
        lastExtracted += amt; lastItem = ((ItemResource) res).id; return amt;
    }
}
""",
    "com/simibubi/create/content/kinetics/millstone/MillstoneBlockEntity.java": """
package com.simibubi.create.content.kinetics.millstone;
import com.simibubi.create.foundation.transfer.CreateItemStackHandler;
import net.minecraft.world.item.ItemStack;
public class MillstoneBlockEntity {
    public CreateItemStackHandler inputInv = new CreateItemStackHandler("input");
    public CreateItemStackHandler outputInv = new CreateItemStackHandler("output");
    boolean canProcess(ItemStack stack) { return "minecraft:wheat".equals(stack.id); }
}
""",
    "RunSynthTest.java": """
import com.simibubi.create.content.kinetics.millstone.MillstoneBlockEntity;
import com.simibubi.create.foundation.transfer.CreateCombinedInvWrapper;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforge.transfer.resource.Resource;
import net.neoforged.neoforge.transfer.transaction.TransactionContext;
import java.lang.reflect.*;

public class RunSynthTest {
    public static void main(String[] args) throws Exception {
        MillstoneBlockEntity be = new MillstoneBlockEntity();
        Class<?> hc = Class.forName("com.simibubi.create.content.kinetics.millstone.MillstoneBlockEntity$MillstoneInventoryHandler");
        Constructor<?> ctor = hc.getDeclaredConstructor(MillstoneBlockEntity.class);
        ctor.setAccessible(true);
        CreateCombinedInvWrapper h = (CreateCombinedInvWrapper) ctor.newInstance(be);

        ItemResource wheat = new ItemResource("minecraft:wheat");
        ItemResource stone = new ItemResource("minecraft:stone");
        ItemResource flour = new ItemResource("create:wheat_flour");
        TransactionContext tx = new TransactionContext() {};

        Method isValidRes = hc.getMethod("isValid", int.class, Resource.class);
        Method insertSlotRes = hc.getMethod("insert", int.class, Resource.class, int.class, TransactionContext.class);
        Method insertAllRes = hc.getMethod("insert", Resource.class, int.class, TransactionContext.class);
        Method extractSlotRes = hc.getMethod("extract", int.class, Resource.class, int.class, TransactionContext.class);
        Method extractAllRes = hc.getMethod("extract", Resource.class, int.class, TransactionContext.class);
        for (Method m : new Method[] { isValidRes, insertSlotRes, insertAllRes, extractSlotRes, extractAllRes }) {
            m.setAccessible(true);
        }

        if (!((Boolean) isValidRes.invoke(h, 0, wheat))) throw new AssertionError("input wheat should be valid");
        if ((Boolean) isValidRes.invoke(h, 0, stone)) throw new AssertionError("input stone should be rejected");
        if ((Boolean) isValidRes.invoke(h, 1, wheat)) throw new AssertionError("output slot should reject wheat");

        if (((Integer) insertSlotRes.invoke(h, 1, wheat, 4, tx)) != 0) throw new AssertionError("output insert must return 0");
        if (((Integer) insertSlotRes.invoke(h, 0, stone, 4, tx)) != 0) throw new AssertionError("unmillable insert must return 0");
        if (((Integer) insertSlotRes.invoke(h, 0, wheat, 3, tx)) != 3 || be.inputInv.lastInserted != 3) throw new AssertionError("valid input insert failed");
        if (((Integer) insertAllRes.invoke(h, stone, 5, tx)) != 0) throw new AssertionError("insertAll stone must return 0");
        if (((Integer) insertAllRes.invoke(h, wheat, 2, tx)) != 2 || be.inputInv.lastInserted != 5 || be.outputInv.lastInserted != 0) throw new AssertionError("insertAll wheat must target inputInv only");

        if (((Integer) extractSlotRes.invoke(h, 0, wheat, 5, tx)) != 0 || be.inputInv.lastExtracted != 0) throw new AssertionError("extract from inputInv slot must return 0");
        if (((Integer) extractSlotRes.invoke(h, 1, flour, 2, tx)) != 2 || be.outputInv.lastExtracted != 2) throw new AssertionError("extract from outputInv slot failed");
        if (((Integer) extractAllRes.invoke(h, flour, 1, tx)) != 1 || be.outputInv.lastExtracted != 3 || be.inputInv.lastExtracted != 0) throw new AssertionError("extractAll must target outputInv only");

        System.out.println("SYNTH_RUNTIME_OK");
    }
}
""",
}


def resolve_jar(target: Path) -> Path:
    return target / TARGET_JAR_NAME if target.is_dir() else target


def compile_helper(wd: Path, asm_cp: str) -> None:
    javac = find_java_tool("javac")
    src = wd / "PatchCreateMillstoneHandler.java"
    src.write_text(JAVA_HELPER.lstrip(), encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Helper javac failed:\n{r.stderr}\n{r.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> tuple[int, str]:
    java = find_java_tool("java")
    cp = f"{wd}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
    r = subprocess.run([java, "-cp", cp, "PatchCreateMillstoneHandler", *args], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def verify_jar_structure(jar_path: Path) -> tuple[str | None, list[str], int]:
    verify_zip_integrity(jar_path)
    bad_jij: list[str] = []
    sigs: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dupes = len(names) - len(set(names))
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
            if is_signature_entry(info.filename):
                sigs.append(info.filename)
    if sigs:
        raise RuntimeError(f"Unexpected signature entries in {jar_path.name}: {sigs}")
    return None, bad_jij, dupes


def run_javap_check(jar_path: Path) -> None:
    javap = find_java_tool("javap")
    with tempfile.TemporaryDirectory(prefix="w3_ms_javap_") as td:
        cls_file = Path(td) / "MillstoneInventoryHandler.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            cls_file.write_bytes(zf.read(TARGET_ENTRY))
        r = subprocess.run([javap, "-c", "-p", str(cls_file)], capture_output=True, text=True, errors="replace")
        if r.returncode != 0 or "Error:" in r.stderr:
            raise RuntimeError(f"javap failed: {r.stderr[:1000]}")
        out = r.stdout
        for needle in (
            "public boolean isValid(int, net.neoforged.neoforge.transfer.item.ItemResource);",
            "public int insert(int, net.neoforged.neoforge.transfer.item.ItemResource, int, net.neoforged.neoforge.transfer.transaction.TransactionContext);",
            "public int insert(net.neoforged.neoforge.transfer.item.ItemResource, int, net.neoforged.neoforge.transfer.transaction.TransactionContext);",
            "public int extract(int, net.neoforged.neoforge.transfer.item.ItemResource, int, net.neoforged.neoforge.transfer.transaction.TransactionContext);",
            "public int extract(net.neoforged.neoforge.transfer.item.ItemResource, int, net.neoforged.neoforge.transfer.transaction.TransactionContext);",
            "public boolean isValid(int, net.neoforged.neoforge.transfer.resource.Resource);",
            "public int insert(int, net.neoforged.neoforge.transfer.resource.Resource, int, net.neoforged.neoforge.transfer.transaction.TransactionContext);",
            "public int insert(net.neoforged.neoforge.transfer.resource.Resource, int, net.neoforged.neoforge.transfer.transaction.TransactionContext);",
            "public int extract(int, net.neoforged.neoforge.transfer.resource.Resource, int, net.neoforged.neoforge.transfer.transaction.TransactionContext);",
            "public int extract(net.neoforged.neoforge.transfer.resource.Resource, int, net.neoforged.neoforge.transfer.transaction.TransactionContext);",
        ):
            if needle not in out:
                raise RuntimeError(f"javap missing method: {needle}")


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_ENTRY not in zf.namelist():
            return 2, f"MISSING_CLASS {TARGET_ENTRY}"
        cls_file = wd / "chk.class"
        cls_file.write_bytes(zf.read(TARGET_ENTRY))
    return run_helper(wd, asm_cp, "check", str(cls_file))


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in names:
            if is_signature_entry(entry):
                return 2, f"SIGNATURE_ENTRY_PRESENT {entry}"
        if TARGET_ENTRY not in names:
            return 2, f"MISSING_CLASS {TARGET_ENTRY}"
        in_cls = wd / "in.class"
        out_cls = wd / "out.class"
        if out_cls.exists():
            out_cls.unlink()
        in_cls.write_bytes(zf.read(TARGET_ENTRY))
    rc, msg = run_helper(wd, asm_cp, "apply", str(in_cls), str(out_cls))
    if rc != 0:
        return rc, msg
    if not out_cls.exists():
        return 0, msg
    rewrite_jar_atomic(jar_path, {TARGET_ENTRY: out_cls.read_bytes()})
    return 0, msg


def run_synthetic_tests(wd: Path, asm_cp: str) -> None:
    synth_dir = wd / "synth"
    rc, msg = run_helper(wd, asm_cp, "synth", str(synth_dir))
    if rc != 0:
        raise RuntimeError(f"synth build failed: {msg}")
    buggy = synth_dir / "synth_buggy.class"
    partial = synth_dir / "synth_partial.class"
    patched = synth_dir / "synth_patched.class"

    rc_pre, msg_pre = run_helper(wd, asm_cp, "check", str(buggy))
    if rc_pre != 1 or "UNPATCHED" not in msg_pre:
        raise RuntimeError(f"synth pre-check failed: rc={rc_pre} {msg_pre}")

    rc_part, _ = run_helper(wd, asm_cp, "apply", str(partial), str(synth_dir / "partial_out.class"))
    if rc_part == 0:
        raise RuntimeError("synth partial negative check unexpectedly succeeded")

    rc_app, msg_app = run_helper(wd, asm_cp, "apply", str(buggy), str(patched))
    if rc_app != 0 or not patched.exists():
        raise RuntimeError(f"synth apply failed: rc={rc_app} {msg_app}")

    rc_post, msg_post = run_helper(wd, asm_cp, "check", str(patched))
    if rc_post != 0 or "PATCHED" not in msg_post:
        raise RuntimeError(f"synth post-check failed: rc={rc_post} {msg_post}")

    rc_idem, msg_idem = run_helper(wd, asm_cp, "apply", str(patched), str(synth_dir / "idem_out.class"))
    if rc_idem != 0 or "ALREADY_PATCHED" not in msg_idem or (synth_dir / "idem_out.class").exists():
        raise RuntimeError(f"synth idempotency failed: rc={rc_idem} {msg_idem}")

    rt_src = wd / "rt_src"
    rt_cls = wd / "rt_cls"
    rt_src.mkdir(parents=True, exist_ok=True)
    rt_cls.mkdir(parents=True, exist_ok=True)
    java_files: list[str] = []
    for rel, code in SYNTH_RUNTIME_HARNESS.items():
        p = rt_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code.lstrip(), encoding="utf-8")
        java_files.append(str(p))

    javac, java = find_java_tools()
    comp = subprocess.run([javac, "-d", str(rt_cls), *java_files], capture_output=True, text=True)
    if comp.returncode != 0:
        raise RuntimeError(f"synth runtime javac failed:\n{comp.stderr}\n{comp.stdout}")

    dst = rt_cls / TARGET_ENTRY
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(patched.read_bytes())

    run = subprocess.run([java, "-cp", str(rt_cls), "RunSynthTest"], capture_output=True, text=True)
    if run.returncode != 0 or "SYNTH_RUNTIME_OK" not in run.stdout:
        raise RuntimeError(f"synth runtime execution failed:\n{run.stderr}\n{run.stdout}")


def self_test(jar_path: Path) -> int:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="w3_create_ms_st_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        run_synthetic_tests(wd, asm_cp)

        s1 = wd / "s1.jar"
        s2 = wd / "s2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)

        rc_pre, msg_pre = check_jar(s1, wd, asm_cp)
        if rc_pre != 1:
            raise RuntimeError(f"real jar expected UNPATCHED (rc=1), got rc={rc_pre} {msg_pre}")

        rc1, msg1 = apply_jar(s1, wd, asm_cp)
        if rc1 != 0:
            raise RuntimeError(f"real jar apply #1 failed: rc={rc1} {msg1}")
        h1 = sha256_file(s1)

        rc_post, msg_post = check_jar(s1, wd, asm_cp)
        if rc_post != 0:
            raise RuntimeError(f"real jar post-check failed: rc={rc_post} {msg_post}")

        rc_idem, msg_idem = apply_jar(s1, wd, asm_cp)
        h1b = sha256_file(s1)
        idem = rc_idem == 0 and "ALREADY_PATCHED" in msg_idem and h1 == h1b

        rc2, msg2 = apply_jar(s2, wd, asm_cp)
        if rc2 != 0:
            raise RuntimeError(f"real jar apply #2 failed: rc={rc2} {msg2}")
        det = h1 == sha256_file(s2)

        bad, bad_jij, dupes = verify_jar_structure(s1)
        run_javap_check(s1)

        neg_cls = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg_cls.write_bytes(zf.read(NEG_CLASS))
        neg_rc, _ = run_helper(wd, asm_cp, "negcheck", str(neg_cls))
        neg_ok = neg_rc != 0

        print(
            f"SELF_TEST SYNTH=OK r1={msg1} post={msg_post} IDEM={idem} DET={det} "
            f"NEG={neg_ok} testzip={bad} bad_jij={len(bad_jij)} dupes={dupes} sha256={h1}"
        )
        ok = idem and det and neg_ok and bad is None and not bad_jij and dupes == 0
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("target", type=Path, help=f"Path to {TARGET_JAR_NAME} or mods directory")
    args = ap.parse_args()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    if args.self_test:
        return self_test(jar_path)

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="w3_create_ms_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            rc, msg = check_jar(jar_path, wd, asm_cp)
            print(f"CHECK {jar_path.name}: {msg}")
            return rc
        rc, msg = apply_jar(jar_path, wd, asm_cp)
        if rc != 0:
            print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
            return rc
        run_javap_check(jar_path)
        print(f"APPLY {jar_path.name}: {msg} sha256={sha256_file(jar_path)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
