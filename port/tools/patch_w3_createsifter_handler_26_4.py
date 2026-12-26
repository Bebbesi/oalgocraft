#!/usr/bin/env python3
"""Override 3-arg ResourceHandler methods on Create Sifter's SifterInventoryHandler.

Root cause (Create: Sifter in Create-Suite-26.4.jar):
  `com.oierbravo.createsifter.content.contraptions.components.sifter.AbstractSifterBlockEntity$SifterInventoryHandler`
  extends NeoForge 26.4's `CombinedResourceHandler<ItemResource>` over
  `[inputInventory, outputInventory, meshInventory]`.
  It overrides the 4-arg per-slot methods (`isValid(int, ItemResource)`,
  `insert(int, ItemResource, int, TransactionContext)`,
  `extract(int, ItemResource, int, TransactionContext)`) and their 3 erased
  `Resource` bridges, but omits the 3-arg ANY-slot methods:
    - `insert(ItemResource, int, TransactionContext)`
    - `extract(ItemResource, int, TransactionContext)`
    - plus their 2 erased `Resource` bridge methods.

  In NeoForge 26.4, `VanillaInventoryCodeHooks.insertHook` (called by vanilla
  hoppers) invokes the 3-arg `ResourceHandler.insert(ItemResource, int, TransactionContext)`.
  `CombinedResourceHandler.insert(T, int, tx)` loops directly over
  `[inputInventory, outputInventory, meshInventory]` and calls `handler.insert(T, int, tx)`
  on `outputInventory` (which has no `isValid` guard), bypassing `SifterInventoryHandler`'s
  slot restrictions:
    - Hoppers push raw input items (e.g. `minecraft:gravel`) straight into
      `outputInventory` whenever `inputInventory` refuses them (e.g. before a
      mesh is installed or while full).
    - Any 3-arg `extract` caller can pull raw input or the installed mesh
      straight out of `inputInventory` / `meshInventory`.

  By contrast, `RollingMillBlockEntity$MillstoneInventoryHandler` and the
  patched `MillstoneBlockEntity$MillstoneInventoryHandler` in the same suite
  jar override both the 4-arg and 3-arg `ItemResource` methods plus all 5
  erased `Resource` bridge methods.

Fix (idempotent, deterministic, OW2 ASM 9.x):
  Adds the 2 missing 3-arg `ItemResource` overrides and their 2
  `ACC_PUBLIC | ACC_BRIDGE | ACC_SYNTHETIC` erased `Resource` bridge methods
  to `AbstractSifterBlockEntity$SifterInventoryHandler`:
    - `insert(resource, amount, tx)`: if `MeshUtils.isMeshItem(resource.toStack())`,
      delegate exclusively to `this$0.meshInventory.insert(resource, amount, tx)`;
      otherwise delegate exclusively to `this$0.inputInventory.insert(resource, amount, tx)`
      (which enforces `hasMesh()` via `AbstractSifterBlockEntity$2.isItemValid`).
      Never inserts into `this$0.outputInventory`.
    - `extract(resource, amount, tx)`: delegate exclusively to
      `this$0.outputInventory.extract(resource, amount, tx)`.
      Never extracts from `this$0.inputInventory` or `this$0.meshInventory`.

  Uses `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` with explicit
  `FrameNode`s so existing methods and stack map tables remain untouched.
  Every emitted class is verified with `CheckClassAdapter` (data-flow enabled)
  and `BasicVerifier`. Rewriting uses `jar_tools.rewrite_jar_atomic`,
  preserving entry order, timestamps, attributes, and `ZIP_STORED` on nested jars.

Usage:
  python port/tools/patch_w3_createsifter_handler_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w3_createsifter_handler_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w3_createsifter_handler_26_4.py --self-test <jar_or_mods_dir>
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
TARGET_CLASS = "com/oierbravo/createsifter/content/contraptions/components/sifter/AbstractSifterBlockEntity$SifterInventoryHandler"
TARGET_ENTRY = TARGET_CLASS + ".class"
NEG_CLASS = "net/neoforged/neoforge/transfer/CombinedResourceHandler.class"
ALT_NEG_CLASS = "com/simibubi/create/foundation/transfer/CreateCombinedInvWrapper.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchCreateSifterHandler {
    static final String OWNER = "com/oierbravo/createsifter/content/contraptions/components/sifter/AbstractSifterBlockEntity$SifterInventoryHandler";
    static final String OUTER = "com/oierbravo/createsifter/content/contraptions/components/sifter/AbstractSifterBlockEntity";
    static final String OUTER_DESC = "L" + OUTER + ";";
    static final String SUPER = "net/neoforged/neoforge/transfer/CombinedResourceHandler";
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
    static final String MESH_UTILS = "com/oierbravo/createsifter/content/contraptions/components/meshes/MeshUtils";

    static final int PUB = Opcodes.ACC_PUBLIC;
    static final int PUB_BRIDGE = Opcodes.ACC_PUBLIC | Opcodes.ACC_BRIDGE | Opcodes.ACC_SYNTHETIC;

    record MethodSig(int access, String name, String desc) {}

    static final MethodSig[] REQUIRED_EXISTING_METHODS = new MethodSig[] {
        new MethodSig(PUB, "isValid", "(I" + IRES_DESC + ")Z"),
        new MethodSig(PUB, "insert", "(I" + IRES_DESC + "I" + TX_DESC + ")I"),
        new MethodSig(PUB, "extract", "(I" + IRES_DESC + "I" + TX_DESC + ")I"),
        new MethodSig(PUB_BRIDGE, "isValid", "(I" + RES_DESC + ")Z"),
        new MethodSig(PUB_BRIDGE, "insert", "(I" + RES_DESC + "I" + TX_DESC + ")I"),
        new MethodSig(PUB_BRIDGE, "extract", "(I" + RES_DESC + "I" + TX_DESC + ")I"),
    };

    static final MethodSig[] REQUIRED_NEW_METHODS = new MethodSig[] {
        new MethodSig(PUB, "insert", "(" + IRES_DESC + "I" + TX_DESC + ")I"),
        new MethodSig(PUB, "extract", "(" + IRES_DESC + "I" + TX_DESC + ")I"),
        new MethodSig(PUB_BRIDGE, "insert", "(" + RES_DESC + "I" + TX_DESC + ")I"),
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
                System.out.println("PATCHED " + OWNER + " added=" + REQUIRED_NEW_METHODS.length);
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
                System.out.println("ALREADY_PATCHED " + OWNER + " added=" + REQUIRED_NEW_METHODS.length);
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
            System.out.println("PATCHED " + OWNER + " added=" + REQUIRED_NEW_METHODS.length);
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
            case "insert(Lnet/neoforged/neoforge/transfer/item/ItemResource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I" ->
                hasCall(mn, Opcodes.INVOKESTATIC, MESH_UTILS, "isMeshItem", "(" + STACK_DESC + ")Z")
                    && hasFieldInsn(mn, Opcodes.GETFIELD, OUTER, "meshInventory", CISH_DESC)
                    && hasFieldInsn(mn, Opcodes.GETFIELD, OUTER, "inputInventory", CISH_DESC)
                    && !hasFieldInsn(mn, Opcodes.GETFIELD, OUTER, "outputInventory", CISH_DESC)
                    && hasCall(mn, Opcodes.INVOKEVIRTUAL, CISH, "insert", "(" + RES_DESC + "I" + TX_DESC + ")I");
            case "extract(Lnet/neoforged/neoforge/transfer/item/ItemResource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I" ->
                hasFieldInsn(mn, Opcodes.GETFIELD, OUTER, "outputInventory", CISH_DESC)
                    && !hasFieldInsn(mn, Opcodes.GETFIELD, OUTER, "inputInventory", CISH_DESC)
                    && !hasFieldInsn(mn, Opcodes.GETFIELD, OUTER, "meshInventory", CISH_DESC)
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
        for (MethodSig sig : REQUIRED_EXISTING_METHODS) {
            MethodNode mn = findMethod(cn, sig.name(), sig.desc());
            if (mn == null || mn.access != sig.access()) {
                throw new IllegalStateException("MISSING_EXISTING_METHOD " + sig.name() + sig.desc());
            }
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
        cn.methods.add(buildInsertAll());
        cn.methods.add(buildExtractAll());
        cn.methods.add(buildBridgeInsertAll());
        cn.methods.add(buildBridgeExtractAll());
    }

    static MethodNode buildInsertAll() {
        MethodNode mn = new MethodNode(PUB, "insert", "(" + IRES_DESC + "I" + TX_DESC + ")I", null, null);
        InsnList il = mn.instructions;
        LabelNode lInput = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IRES, "toStack", "()" + STACK_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MESH_UTILS, "isMeshItem", "(" + STACK_DESC + ")Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lInput));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "this$0", OUTER_DESC));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OUTER, "meshInventory", CISH_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CISH, "insert", "(" + RES_DESC + "I" + TX_DESC + ")I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lInput);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "this$0", OUTER_DESC));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OUTER, "inputInventory", CISH_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CISH, "insert", "(" + RES_DESC + "I" + TX_DESC + ")I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 4;
        return mn;
    }

    static MethodNode buildExtractAll() {
        MethodNode mn = new MethodNode(PUB, "extract", "(" + IRES_DESC + "I" + TX_DESC + ")I", null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "this$0", OUTER_DESC));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OUTER, "outputInventory", CISH_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CISH, "extract", "(" + RES_DESC + "I" + TX_DESC + ")I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 4;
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

        MethodVisitor init = cw.visitMethod(PUB, "<init>", "(" + OUTER_DESC + CISH_DESC + CISH_DESC + CISH_DESC + ")V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitVarInsn(Opcodes.ALOAD, 1);
        init.visitFieldInsn(Opcodes.PUTFIELD, OWNER, "this$0", OUTER_DESC);
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitInsn(Opcodes.ICONST_3);
        init.visitTypeInsn(Opcodes.ANEWARRAY, RH);
        init.visitInsn(Opcodes.DUP);
        init.visitInsn(Opcodes.ICONST_0);
        init.visitVarInsn(Opcodes.ALOAD, 2);
        init.visitInsn(Opcodes.AASTORE);
        init.visitInsn(Opcodes.DUP);
        init.visitInsn(Opcodes.ICONST_1);
        init.visitVarInsn(Opcodes.ALOAD, 3);
        init.visitInsn(Opcodes.AASTORE);
        init.visitInsn(Opcodes.DUP);
        init.visitInsn(Opcodes.ICONST_2);
        init.visitVarInsn(Opcodes.ALOAD, 4);
        init.visitInsn(Opcodes.AASTORE);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, SUPER, "<init>", "([" + RH_DESC + ")V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        MethodVisitor mv1 = cw.visitMethod(PUB, "isValid", "(I" + IRES_DESC + ")Z", null, null);
        mv1.visitCode();
        mv1.visitInsn(Opcodes.ICONST_1);
        mv1.visitInsn(Opcodes.IRETURN);
        mv1.visitMaxs(0, 0);
        mv1.visitEnd();

        MethodVisitor mv2 = cw.visitMethod(PUB, "insert", "(I" + IRES_DESC + "I" + TX_DESC + ")I", null, null);
        mv2.visitCode();
        mv2.visitInsn(Opcodes.ICONST_0);
        mv2.visitInsn(Opcodes.IRETURN);
        mv2.visitMaxs(0, 0);
        mv2.visitEnd();

        MethodVisitor mv3 = cw.visitMethod(PUB, "extract", "(I" + IRES_DESC + "I" + TX_DESC + ")I", null, null);
        mv3.visitCode();
        mv3.visitInsn(Opcodes.ICONST_0);
        mv3.visitInsn(Opcodes.IRETURN);
        mv3.visitMaxs(0, 0);
        mv3.visitEnd();

        MethodVisitor b1 = cw.visitMethod(PUB_BRIDGE, "isValid", "(I" + RES_DESC + ")Z", null, null);
        b1.visitCode();
        b1.visitVarInsn(Opcodes.ALOAD, 0);
        b1.visitVarInsn(Opcodes.ILOAD, 1);
        b1.visitVarInsn(Opcodes.ALOAD, 2);
        b1.visitTypeInsn(Opcodes.CHECKCAST, IRES);
        b1.visitMethodInsn(Opcodes.INVOKEVIRTUAL, OWNER, "isValid", "(I" + IRES_DESC + ")Z", false);
        b1.visitInsn(Opcodes.IRETURN);
        b1.visitMaxs(0, 0);
        b1.visitEnd();

        MethodVisitor b2 = cw.visitMethod(PUB_BRIDGE, "insert", "(I" + RES_DESC + "I" + TX_DESC + ")I", null, null);
        b2.visitCode();
        b2.visitVarInsn(Opcodes.ALOAD, 0);
        b2.visitVarInsn(Opcodes.ILOAD, 1);
        b2.visitVarInsn(Opcodes.ALOAD, 2);
        b2.visitTypeInsn(Opcodes.CHECKCAST, IRES);
        b2.visitVarInsn(Opcodes.ILOAD, 3);
        b2.visitVarInsn(Opcodes.ALOAD, 4);
        b2.visitMethodInsn(Opcodes.INVOKEVIRTUAL, OWNER, "insert", "(I" + IRES_DESC + "I" + TX_DESC + ")I", false);
        b2.visitInsn(Opcodes.IRETURN);
        b2.visitMaxs(0, 0);
        b2.visitEnd();

        MethodVisitor b3 = cw.visitMethod(PUB_BRIDGE, "extract", "(I" + RES_DESC + "I" + TX_DESC + ")I", null, null);
        b3.visitCode();
        b3.visitVarInsn(Opcodes.ALOAD, 0);
        b3.visitVarInsn(Opcodes.ILOAD, 1);
        b3.visitVarInsn(Opcodes.ALOAD, 2);
        b3.visitTypeInsn(Opcodes.CHECKCAST, IRES);
        b3.visitVarInsn(Opcodes.ILOAD, 3);
        b3.visitVarInsn(Opcodes.ALOAD, 4);
        b3.visitMethodInsn(Opcodes.INVOKEVIRTUAL, OWNER, "extract", "(I" + IRES_DESC + "I" + TX_DESC + ")I", false);
        b3.visitInsn(Opcodes.IRETURN);
        b3.visitMaxs(0, 0);
        b3.visitEnd();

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
    default int insert(T resource, int amount, TransactionContext tx) { return insert(0, resource, amount, tx); }
    int extract(int slot, T resource, int amount, TransactionContext tx);
    default int extract(T resource, int amount, TransactionContext tx) { return extract(0, resource, amount, tx); }
}
""",
    "net/neoforged/neoforge/transfer/CombinedResourceHandler.java": """
package net.neoforged.neoforge.transfer;
import net.neoforged.neoforge.transfer.resource.Resource;
import net.neoforged.neoforge.transfer.transaction.TransactionContext;
public class CombinedResourceHandler<T extends Resource> implements ResourceHandler<T> {
    private final ResourceHandler<T>[] handlers;
    @SafeVarargs
    public CombinedResourceHandler(ResourceHandler<T>... handlers) { this.handlers = handlers; }
    public boolean isValid(int slot, T res) { return true; }
    public int insert(int slot, T res, int amt, TransactionContext tx) { return 0; }
    public int extract(int slot, T res, int amt, TransactionContext tx) { return 0; }
    public int insert(T res, int amt, TransactionContext tx) {
        int total = 0;
        for (ResourceHandler<T> h : handlers) {
            total += h.insert(res, amt - total, tx);
            if (total == amt) break;
        }
        return total;
    }
    public int extract(T res, int amt, TransactionContext tx) {
        int total = 0;
        for (ResourceHandler<T> h : handlers) {
            total += h.extract(res, amt - total, tx);
            if (total == amt) break;
        }
        return total;
    }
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
    public boolean allowInsert = true;
    public CreateItemStackHandler(String name) { this.name = name; }
    public boolean isValid(int slot, Resource res) { return allowInsert; }
    public int insert(int slot, Resource res, int amt, TransactionContext tx) {
        if (!allowInsert) return 0;
        lastInserted += amt; return amt;
    }
    public int extract(int slot, Resource res, int amt, TransactionContext tx) {
        lastExtracted += amt; return amt;
    }
}
""",
    "com/oierbravo/createsifter/content/contraptions/components/meshes/MeshUtils.java": """
package com.oierbravo.createsifter.content.contraptions.components.meshes;
import net.minecraft.world.item.ItemStack;
public class MeshUtils {
    public static boolean isMeshItem(ItemStack s) { return s.id.endsWith("_mesh"); }
}
""",
    "com/oierbravo/createsifter/content/contraptions/components/sifter/AbstractSifterBlockEntity.java": """
package com.oierbravo.createsifter.content.contraptions.components.sifter;
import com.simibubi.create.foundation.transfer.CreateItemStackHandler;
public class AbstractSifterBlockEntity {
    public CreateItemStackHandler inputInventory = new CreateItemStackHandler("input");
    public CreateItemStackHandler outputInventory = new CreateItemStackHandler("output");
    public CreateItemStackHandler meshInventory = new CreateItemStackHandler("mesh");
}
""",
    "RunSynthTest.java": """
import com.oierbravo.createsifter.content.contraptions.components.sifter.AbstractSifterBlockEntity;
import com.simibubi.create.foundation.transfer.CreateItemStackHandler;
import net.neoforged.neoforge.transfer.CombinedResourceHandler;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforge.transfer.resource.Resource;
import net.neoforged.neoforge.transfer.transaction.TransactionContext;
import java.lang.reflect.*;

public class RunSynthTest {
    @SuppressWarnings("unchecked")
    public static void main(String[] args) throws Exception {
        AbstractSifterBlockEntity be = new AbstractSifterBlockEntity();
        be.inputInventory.allowInsert = false; // simulate missing mesh
        Class<?> hc = Class.forName("com.oierbravo.createsifter.content.contraptions.components.sifter.AbstractSifterBlockEntity$SifterInventoryHandler");
        Constructor<?> ctor = hc.getDeclaredConstructor(
            AbstractSifterBlockEntity.class,
            CreateItemStackHandler.class,
            CreateItemStackHandler.class,
            CreateItemStackHandler.class);
        ctor.setAccessible(true);
        CombinedResourceHandler<Resource> h = (CombinedResourceHandler<Resource>) ctor.newInstance(
            be, be.inputInventory, be.outputInventory, be.meshInventory);

        ItemResource gravel = new ItemResource("minecraft:gravel");
        ItemResource mesh = new ItemResource("createsifter:andesite_mesh");
        ItemResource flint = new ItemResource("minecraft:flint");
        TransactionContext tx = new TransactionContext() {};

        Method insertAll = hc.getMethod("insert", Resource.class, int.class, TransactionContext.class);
        Method extractAll = hc.getMethod("extract", Resource.class, int.class, TransactionContext.class);
        insertAll.setAccessible(true);
        extractAll.setAccessible(true);

        // No mesh: gravel must NOT bypass into outputInventory or meshInventory
        if (((Integer) insertAll.invoke(h, gravel, 2, tx)) != 0) throw new AssertionError("gravel without mesh must return 0");
        if (be.outputInventory.lastInserted != 0 || be.meshInventory.lastInserted != 0) throw new AssertionError("gravel leaked out of inputInventory");

        // Mesh item: must route to meshInventory only
        if (((Integer) insertAll.invoke(h, mesh, 1, tx)) != 1) throw new AssertionError("mesh insert failed");
        if (be.meshInventory.lastInserted != 1 || be.inputInventory.lastInserted != 0 || be.outputInventory.lastInserted != 0) {
            throw new AssertionError("mesh routed to wrong inventory");
        }

        // Mesh installed: gravel routes to inputInventory only (even if input is full/blocked)
        be.inputInventory.allowInsert = true;
        if (((Integer) insertAll.invoke(h, gravel, 4, tx)) != 4) throw new AssertionError("gravel with mesh failed");
        if (be.inputInventory.lastInserted != 4 || be.outputInventory.lastInserted != 0) throw new AssertionError("gravel leaked to outputInventory");

        // 3-arg extract: must pull from outputInventory only
        if (((Integer) extractAll.invoke(h, flint, 3, tx)) != 3) throw new AssertionError("extract failed");
        if (be.outputInventory.lastExtracted != 3 || be.inputInventory.lastExtracted != 0 || be.meshInventory.lastExtracted != 0) {
            throw new AssertionError("extract pulled from input or mesh");
        }

        // Mesh must not spill into input/output when meshInventory is full
        be.meshInventory.allowInsert = false;
        if (((Integer) insertAll.invoke(h, mesh, 1, tx)) != 0) throw new AssertionError("full mesh must return 0");
        if (be.inputInventory.lastInserted != 4 || be.outputInventory.lastInserted != 0) throw new AssertionError("mesh leaked to input/output");

        System.out.println("SYNTH_RUNTIME_OK");
    }
}
""",
}


def resolve_jar(target: Path) -> Path:
    return target / TARGET_JAR_NAME if target.is_dir() else target


def compile_helper(wd: Path, asm_cp: str) -> None:
    javac = find_java_tool("javac")
    src = wd / "PatchCreateSifterHandler.java"
    src.write_text(JAVA_HELPER.lstrip(), encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Helper javac failed:\n{r.stderr}\n{r.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> tuple[int, str]:
    java = find_java_tool("java")
    cp = f"{wd}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
    r = subprocess.run([java, "-cp", cp, "PatchCreateSifterHandler", *args], capture_output=True, text=True)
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
    with tempfile.TemporaryDirectory(prefix="w3_cs_javap_") as td:
        cls_file = Path(td) / "SifterInventoryHandler.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            cls_file.write_bytes(zf.read(TARGET_ENTRY))
        r = subprocess.run([javap, "-c", "-p", str(cls_file)], capture_output=True, text=True, errors="replace")
        if r.returncode != 0 or "Error:" in r.stderr:
            raise RuntimeError(f"javap failed: {r.stderr[:1000]}")
        out = r.stdout
        for needle in (
            "public int insert(net.neoforged.neoforge.transfer.item.ItemResource, int, net.neoforged.neoforge.transfer.transaction.TransactionContext);",
            "public int extract(net.neoforged.neoforge.transfer.item.ItemResource, int, net.neoforged.neoforge.transfer.transaction.TransactionContext);",
            "public int insert(net.neoforged.neoforge.transfer.resource.Resource, int, net.neoforged.neoforge.transfer.transaction.TransactionContext);",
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
    with tempfile.TemporaryDirectory(prefix="w3_create_cs_st_") as td:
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
            neg_entry = ALT_NEG_CLASS if ALT_NEG_CLASS in zf.namelist() else NEG_CLASS
            neg_cls.write_bytes(zf.read(neg_entry))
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
    with tempfile.TemporaryDirectory(prefix="w3_create_cs_") as td:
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
