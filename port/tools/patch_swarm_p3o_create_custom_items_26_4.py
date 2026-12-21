#!/usr/bin/env python3
"""p3o MC 26.4 patcher: fix Create CustomRenderedItemModel + PartialItemModelRenderer.

Root cause (board #647 / #655):
  Create's MC 26.4 port wraps all 19+ custom-rendered items (wrench, potato_cannon,
  extendo_grip, wand_of_symmetry, linked_controller, cardboard_sword, sand_paper,
  worldshaper, chemical_sprayer, hammer, lighter, wire_cutters, mold, recaser,
  carbon_brushes, blaze_enchanter, classic_blaze_enchanter, blaze_forger, etc.)
  in `CustomRenderedItemModel` + `PartialItemModelRenderer`, with two compounding bugs:
  1. `CustomRenderedItemModel.update(...)` creates a bare `LayerRenderState` without
     delegating to `originalModel.update(...)`, leaving `itemTransform` at
     `ItemTransform.NO_TRANSFORM`, `usesBlockLight = false`, `localTransform = I`,
     `extents = NO_EXTENTS`, and `animated = false`. Every partial model (`GEAR`,
     `LighterModel`, etc.) is therefore drawn unrotated (edge-on) with flat lighting.
  2. `PartialItemModelRenderer.render(ItemModel, int)` manually translates
     `(-0.5, -0.5, -0.5)` and THEN runs `originalModel.update(..., this.transformType)`
     + `submit(...)`, which applies `display.gui` + another `(-0.5, -0.5, -0.5)`
     around the bottom-left corner, clipping the base model in GUI slots.

Fix (deterministic, idempotent, pure OW2 ASM — zero reflection on MC internals):
  1. Emits `com/simibubi/create/foundation/item/render/CustomRenderedItemModelCompat264`
     (plus `$CaptureState`, `$CaptureLayer`, `$InnerScratchState`) using pure public
     MC 26.4 `ItemStackRenderState` / `LayerRenderState` APIs:
     - `prepareLayer(...)`: marks `state.appendModelIdentityElement(self)` and
       `state.setAnimated()`, allocates one `LayerRenderState`, and captures layer-0
       `itemTransform`, `localTransform`, `usesBlockLight`, `particleMaterial`,
       `extents`, `foilType`, and `oversizedInGui` from `originalModel.update(...)`
       via `CaptureState`/`CaptureLayer` without adding duplicate layers or quads.
     - `renderInnerItemModel(...)`: updates `originalModel` into an `InnerScratchState`
       with the real `ItemDisplayContext`, strips each captured layer's `itemTransform`
       to `ItemTransform.NO_TRANSFORM` and `localTransform` to identity (cancelling
       `CustomRenderedItemModelRenderer.renderByItem`'s `(+0.5, +0.5, +0.5)` exactly
       once without double-applying display or root transforms), and submits it.
  2. ASM-patches `CustomRenderedItemModel.update(...)` to delegate layer creation to
     `CustomRenderedItemModelCompat264.prepareLayer(...)`.
  3. ASM-patches `PartialItemModelRenderer.render(ItemModel, int)` to delegate to
     `CustomRenderedItemModelCompat264.renderInnerItemModel(...)`.

Usage:
  python -B port/tools/patch_swarm_p3o_create_custom_items_26_4.py --check <mods_dir|jar>... [--asm-dir <dir>]
  python -B port/tools/patch_swarm_p3o_create_custom_items_26_4.py --apply <mods_dir|jar>... [--asm-dir <dir>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_JAR = "Create-Suite-26.4.jar"
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DIGEST_RE = re.compile(r"^(?:SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", re.IGNORECASE)

CUSTOM_MODEL_CLS = "com/simibubi/create/foundation/item/render/CustomRenderedItemModel.class"
PARTIAL_RENDERER_CLS = "com/simibubi/create/foundation/item/render/PartialItemModelRenderer.class"
COMPAT_BASE = "com/simibubi/create/foundation/item/render/CustomRenderedItemModelCompat264"
COMPAT_CLASSES = (
    f"{COMPAT_BASE}.class",
    f"{COMPAT_BASE}$CaptureState.class",
    f"{COMPAT_BASE}$CaptureLayer.class",
    f"{COMPAT_BASE}$InnerScratchState.class",
)

MARKER_ENTRY = "META-INF/oalgo-p3o-create-custom-items-26.4.marker"
MARKER_VALUE = b"p3o-create-custom-items-26.4-v1\n"

ASM_PATCHER_JAVA = r"""
import java.io.IOException;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.FieldVisitor;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchP3oCreateCustomItems implements Opcodes {
    private static final int CLASS_VERSION = V25;

    private static final String PKG = "com/simibubi/create/foundation/item/render/";
    private static final String CUSTOM_MODEL = PKG + "CustomRenderedItemModel";
    private static final String PARTIAL_RENDERER = PKG + "PartialItemModelRenderer";
    private static final String COMPAT = PKG + "CustomRenderedItemModelCompat264";
    private static final String CAPTURE_STATE = COMPAT + "$CaptureState";
    private static final String CAPTURE_LAYER = COMPAT + "$CaptureLayer";
    private static final String INNER_SCRATCH = COMPAT + "$InnerScratchState";

    private static final String ITEM_MODEL = "net/minecraft/client/renderer/item/ItemModel";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_RESOLVER = "net/minecraft/client/renderer/item/ItemModelResolver";
    private static final String DISPLAY_CTX = "net/minecraft/world/item/ItemDisplayContext";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String ITEM_OWNER = "net/minecraft/world/entity/ItemOwner";
    private static final String ISRS = "net/minecraft/client/renderer/item/ItemStackRenderState";
    private static final String LAYER = ISRS + "$LayerRenderState";
    private static final String FOIL_TYPE = ISRS + "$FoilType";
    private static final String ITEM_QUADS = "net/minecraft/client/resources/model/geometry/ItemQuads";
    private static final String MATERIAL_BAKED = "net/minecraft/client/resources/model/sprite/Material$Baked";
    private static final String ITEM_TRANSFORM = "net/minecraft/client/resources/model/cuboid/ItemTransform";
    private static final String SPECIAL_RENDERER = "net/minecraft/client/renderer/special/SpecialModelRenderer";
    private static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String SUBMIT_COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
    private static final String CREATE_MBS = "com/simibubi/create/foundation/render/MultiBufferSource";
    private static final String MINECRAFT = "net/minecraft/client/Minecraft";
    private static final String MATRIX4F = "org/joml/Matrix4f";
    private static final String MATRIX4FC = "org/joml/Matrix4fc";

    private static final String UPDATE_DESC =
        "(L" + ISRS + ";L" + ITEM_STACK + ";L" + ITEM_RESOLVER + ";L" + DISPLAY_CTX
        + ";L" + CLIENT_LEVEL + ";L" + ITEM_OWNER + ";I)V";

    private static final String PREPARE_LAYER_DESC =
        "(L" + CUSTOM_MODEL + ";L" + ITEM_MODEL + ";L" + ISRS + ";L" + ITEM_STACK
        + ";L" + ITEM_RESOLVER + ";L" + DISPLAY_CTX + ";L" + CLIENT_LEVEL
        + ";L" + ITEM_OWNER + ";I)L" + LAYER + ";";

    private static final String RENDER_INNER_DESC =
        "(L" + ITEM_MODEL + ";L" + ITEM_STACK + ";L" + DISPLAY_CTX
        + ";L" + POSE_STACK + ";L" + CREATE_MBS + ";II)V";

    private static final String RENDER_INNER_RESOLVER_DESC =
        "(L" + ITEM_MODEL + ";L" + ITEM_STACK + ";L" + ITEM_RESOLVER + ";L" + DISPLAY_CTX
        + ";L" + CLIENT_LEVEL + ";L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR + ";II)V";

    private static final class SafeClassWriter extends ClassWriter {
        SafeClassWriter(int flags) {
            super(flags);
        }

        SafeClassWriter(ClassReader cr, int flags) {
            super(cr, flags);
        }

        @Override
        protected String getCommonSuperClass(String type1, String type2) {
            if (type1.equals(type2)) {
                return type1;
            }
            if ((type1.equals(CAPTURE_LAYER) && type2.equals(LAYER))
                    || (type2.equals(CAPTURE_LAYER) && type1.equals(LAYER))) {
                return LAYER;
            }
            if ((type1.equals(CAPTURE_STATE) || type1.equals(INNER_SCRATCH))
                    && (type2.equals(ISRS) || type2.equals(CAPTURE_STATE) || type2.equals(INNER_SCRATCH))) {
                return ISRS;
            }
            if ((type2.equals(CAPTURE_STATE) || type2.equals(INNER_SCRATCH)) && type1.equals(ISRS)) {
                return ISRS;
            }
            return "java/lang/Object";
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException("Usage: PatchP3oCreateCustomItems <mode:check|apply> <workDir>");
        }
        String mode = args[0];
        Path workDir = Path.of(args[1]);
        Path customModelPath = workDir.resolve(CUSTOM_MODEL + ".class");
        Path partialRendererPath = workDir.resolve(PARTIAL_RENDERER + ".class");

        byte[] customBytes = Files.readAllBytes(customModelPath);
        byte[] partialBytes = Files.readAllBytes(partialRendererPath);

        boolean customAlready = isCustomModelPatched(customBytes);
        boolean partialAlready = isPartialRendererPatched(partialBytes);

        if ("check".equals(mode)) {
            System.out.println("CHECK custom=" + customAlready + " partial=" + partialAlready);
            System.exit((customAlready && partialAlready) ? 0 : 1);
            return;
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        byte[] compatBytes = buildCompatMain();
        byte[] captureStateBytes = buildCaptureState();
        byte[] captureLayerBytes = buildCaptureLayer();
        byte[] innerScratchBytes = buildInnerScratchState();

        byte[] newCustomBytes = customAlready ? customBytes : patchCustomModel(customBytes);
        byte[] newPartialBytes = partialAlready ? partialBytes : patchPartialRenderer(partialBytes);

        verifyClass("CustomRenderedItemModelCompat264", compatBytes);
        verifyClass("CustomRenderedItemModelCompat264$CaptureState", captureStateBytes);
        verifyClass("CustomRenderedItemModelCompat264$CaptureLayer", captureLayerBytes);
        verifyClass("CustomRenderedItemModelCompat264$InnerScratchState", innerScratchBytes);
        verifyClass("CustomRenderedItemModel", newCustomBytes);
        verifyClass("PartialItemModelRenderer", newPartialBytes);

        writeBytes(workDir.resolve(COMPAT + ".class"), compatBytes);
        writeBytes(workDir.resolve(CAPTURE_STATE + ".class"), captureStateBytes);
        writeBytes(workDir.resolve(CAPTURE_LAYER + ".class"), captureLayerBytes);
        writeBytes(workDir.resolve(INNER_SCRATCH + ".class"), innerScratchBytes);
        writeBytes(customModelPath, newCustomBytes);
        writeBytes(partialRendererPath, newPartialBytes);

        System.out.println(
            "APPLIED custom_changed=" + (!customAlready)
            + " partial_changed=" + (!partialAlready)
            + " verified=6/6"
        );
    }

    private static void writeBytes(Path path, byte[] data) throws IOException {
        Files.createDirectories(path.getParent());
        Files.write(path, data);
    }

    private static void verifyClass(String label, byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(cr, false, new PrintWriter(sw));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + label + "." + mn.name + mn.desc + ": " + e.getMessage(),
                    e
                );
            }
        }
    }

    private static boolean isCustomModelPatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("update".equals(mn.name) && UPDATE_DESC.equals(mn.desc)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode min
                            && COMPAT.equals(min.owner)
                            && "prepareLayer".equals(min.name)
                            && PREPARE_LAYER_DESC.equals(min.desc)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static boolean isPartialRendererPatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        String targetDesc = "(L" + ITEM_MODEL + ";I)V";
        for (MethodNode mn : cn.methods) {
            if ("render".equals(mn.name) && targetDesc.equals(mn.desc)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode min
                            && COMPAT.equals(min.owner)
                            && "renderInnerItemModel".equals(min.name)
                            && RENDER_INNER_DESC.equals(min.desc)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static byte[] patchCustomModel(byte[] bytecode) {
        ClassReader cr = new ClassReader(bytecode);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if (!"update".equals(mn.name) || !UPDATE_DESC.equals(mn.desc)) {
                continue;
            }
            MethodInsnNode newLayerCall = null;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min
                        && ISRS.equals(min.owner)
                        && "newLayer".equals(min.name)
                        && ("()L" + LAYER + ";").equals(min.desc)) {
                    newLayerCall = min;
                    break;
                }
            }
            if (newLayerCall == null) {
                throw new IllegalStateException("CustomRenderedItemModel.update: newLayer() call not found");
            }
            // Locate ASTORE <layerVar> immediately after newLayer()
            AbstractInsnNode next = newLayerCall.getNext();
            while (next != null && next.getOpcode() == -1) {
                next = next.getNext();
            }
            if (!(next instanceof VarInsnNode storeInsn) || storeInsn.getOpcode() != ASTORE) {
                throw new IllegalStateException("CustomRenderedItemModel.update: expected ASTORE after newLayer()");
            }
            int layerVar = storeInsn.var;

            // Remove everything before storeInsn (original appendModelIdentityElement + newLayer)
            // and replace with prepareLayer(this, this.originalModel, state, stack, resolver, ctx, level, owner, seed)
            InsnList replacement = new InsnList();
            replacement.add(new VarInsnNode(ALOAD, 0));
            replacement.add(new VarInsnNode(ALOAD, 0));
            replacement.add(new org.objectweb.asm.tree.FieldInsnNode(
                GETFIELD, CUSTOM_MODEL, "originalModel", "L" + ITEM_MODEL + ";"
            ));
            replacement.add(new VarInsnNode(ALOAD, 1));
            replacement.add(new VarInsnNode(ALOAD, 2));
            replacement.add(new VarInsnNode(ALOAD, 3));
            replacement.add(new VarInsnNode(ALOAD, 4));
            replacement.add(new VarInsnNode(ALOAD, 5));
            replacement.add(new VarInsnNode(ALOAD, 6));
            replacement.add(new VarInsnNode(ILOAD, 7));
            replacement.add(new MethodInsnNode(
                INVOKESTATIC, COMPAT, "prepareLayer", PREPARE_LAYER_DESC, false
            ));

            // Delete instructions strictly before storeInsn (keep Labels/LineNumbers untouched)
            AbstractInsnNode cur = mn.instructions.getFirst();
            while (cur != null && cur != storeInsn) {
                AbstractInsnNode nxt = cur.getNext();
                if (cur.getOpcode() != -1) {
                    mn.instructions.remove(cur);
                }
                cur = nxt;
            }
            mn.instructions.insertBefore(storeInsn, replacement);
            // Sanity check storeInsn var unchanged
            if (storeInsn.var != layerVar) {
                throw new IllegalStateException("Unexpected layerVar drift");
            }
            patched = true;
            break;
        }
        if (!patched) {
            throw new IllegalStateException("CustomRenderedItemModel.update method not found");
        }

        SafeClassWriter cw = new SafeClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchPartialRenderer(byte[] bytecode) {
        ClassReader cr = new ClassReader(bytecode);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String targetDesc = "(L" + ITEM_MODEL + ";I)V";
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if (!"render".equals(mn.name) || !targetDesc.equals(mn.desc)) {
                continue;
            }
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            mn.localVariables = null;

            mn.instructions.add(new VarInsnNode(ALOAD, 1));
            mn.instructions.add(new VarInsnNode(ALOAD, 0));
            mn.instructions.add(new org.objectweb.asm.tree.FieldInsnNode(
                GETFIELD, PARTIAL_RENDERER, "stack", "L" + ITEM_STACK + ";"
            ));
            mn.instructions.add(new VarInsnNode(ALOAD, 0));
            mn.instructions.add(new org.objectweb.asm.tree.FieldInsnNode(
                GETFIELD, PARTIAL_RENDERER, "transformType", "L" + DISPLAY_CTX + ";"
            ));
            mn.instructions.add(new VarInsnNode(ALOAD, 0));
            mn.instructions.add(new org.objectweb.asm.tree.FieldInsnNode(
                GETFIELD, PARTIAL_RENDERER, "ms", "L" + POSE_STACK + ";"
            ));
            mn.instructions.add(new VarInsnNode(ALOAD, 0));
            mn.instructions.add(new org.objectweb.asm.tree.FieldInsnNode(
                GETFIELD, PARTIAL_RENDERER, "buffer", "L" + CREATE_MBS + ";"
            ));
            mn.instructions.add(new VarInsnNode(ILOAD, 2));
            mn.instructions.add(new VarInsnNode(ALOAD, 0));
            mn.instructions.add(new org.objectweb.asm.tree.FieldInsnNode(
                GETFIELD, PARTIAL_RENDERER, "overlay", "I"
            ));
            mn.instructions.add(new MethodInsnNode(
                INVOKESTATIC, COMPAT, "renderInnerItemModel", RENDER_INNER_DESC, false
            ));
            mn.instructions.add(new org.objectweb.asm.tree.InsnNode(RETURN));
            patched = true;
            break;
        }
        if (!patched) {
            throw new IllegalStateException("PartialItemModelRenderer.render(ItemModel, int) not found");
        }

        SafeClassWriter cw = new SafeClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] buildCompatMain() {
        SafeClassWriter cw = new SafeClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cw.visit(CLASS_VERSION, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, COMPAT, null, "java/lang/Object", null);
        cw.visitSource("CustomRenderedItemModelCompat264.java", null);
        cw.visitInnerClass(CAPTURE_STATE, COMPAT, "CaptureState", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(CAPTURE_LAYER, COMPAT, "CaptureLayer", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(INNER_SCRATCH, COMPAT, "InnerScratchState", ACC_STATIC | ACC_FINAL);

        // static final Matrix4f IDENTITY_MATRIX = new Matrix4f();
        FieldVisitor fv = cw.visitField(
            ACC_STATIC | ACC_FINAL, "IDENTITY_MATRIX", "L" + MATRIX4F + ";", null, null
        );
        fv.visitEnd();

        // <clinit>
        MethodVisitor clinit = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.visitCode();
        clinit.visitTypeInsn(NEW, MATRIX4F);
        clinit.visitInsn(DUP);
        clinit.visitMethodInsn(INVOKESPECIAL, MATRIX4F, "<init>", "()V", false);
        clinit.visitFieldInsn(PUTSTATIC, COMPAT, "IDENTITY_MATRIX", "L" + MATRIX4F + ";");
        clinit.visitInsn(RETURN);
        clinit.visitMaxs(0, 0);
        clinit.visitEnd();

        // private <init>()
        MethodVisitor ctor = cw.visitMethod(ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        ctor.visitInsn(RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        // public static LayerRenderState prepareLayer(self, originalModel, state, stack, resolver, ctx, level, owner, seed)
        // locals: 0=self, 1=originalModel, 2=state, 3=stack, 4=resolver, 5=ctx, 6=level, 7=owner, 8=seed, 9=layer
        MethodVisitor pl = cw.visitMethod(
            ACC_PUBLIC | ACC_STATIC, "prepareLayer", PREPARE_LAYER_DESC, null, null
        );
        pl.visitCode();
        pl.visitVarInsn(ALOAD, 2);
        pl.visitVarInsn(ALOAD, 0);
        pl.visitMethodInsn(INVOKEVIRTUAL, ISRS, "appendModelIdentityElement", "(Ljava/lang/Object;)V", false);

        pl.visitVarInsn(ALOAD, 2);
        pl.visitMethodInsn(INVOKEVIRTUAL, ISRS, "setAnimated", "()V", false);

        pl.visitVarInsn(ALOAD, 2);
        pl.visitMethodInsn(INVOKEVIRTUAL, ISRS, "newLayer", "()L" + LAYER + ";", false);
        pl.visitVarInsn(ASTORE, 9);

        Label skipOrig = new Label();
        pl.visitVarInsn(ALOAD, 1);
        pl.visitJumpInsn(IFNULL, skipOrig);

        pl.visitVarInsn(ALOAD, 1);
        pl.visitTypeInsn(NEW, CAPTURE_STATE);
        pl.visitInsn(DUP);
        pl.visitVarInsn(ALOAD, 2);
        pl.visitVarInsn(ALOAD, 9);
        pl.visitMethodInsn(INVOKESPECIAL, CAPTURE_STATE, "<init>", "(L" + ISRS + ";L" + LAYER + ";)V", false);
        pl.visitVarInsn(ALOAD, 3);
        pl.visitVarInsn(ALOAD, 4);
        pl.visitVarInsn(ALOAD, 5);
        pl.visitVarInsn(ALOAD, 6);
        pl.visitVarInsn(ALOAD, 7);
        pl.visitVarInsn(ILOAD, 8);
        pl.visitMethodInsn(INVOKEINTERFACE, ITEM_MODEL, "update", UPDATE_DESC, true);

        pl.visitLabel(skipOrig);
        pl.visitVarInsn(ALOAD, 9);
        pl.visitInsn(ARETURN);
        pl.visitMaxs(0, 0);
        pl.visitEnd();

        // public static void renderInnerItemModel(model, stack, ctx, ms, buffer, light, overlay)
        // locals: 0=model, 1=stack, 2=ctx, 3=ms, 4=buffer, 5=light, 6=overlay, 7=collector, 8=mc
        MethodVisitor ri = cw.visitMethod(
            ACC_PUBLIC | ACC_STATIC, "renderInnerItemModel", RENDER_INNER_DESC, null, null
        );
        ri.visitCode();
        Label retEarly = new Label();
        ri.visitVarInsn(ALOAD, 0);
        ri.visitJumpInsn(IFNULL, retEarly);
        ri.visitVarInsn(ALOAD, 1);
        ri.visitJumpInsn(IFNULL, retEarly);
        ri.visitVarInsn(ALOAD, 1);
        ri.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false);
        ri.visitJumpInsn(IFNE, retEarly);
        ri.visitVarInsn(ALOAD, 3);
        ri.visitJumpInsn(IFNULL, retEarly);
        ri.visitVarInsn(ALOAD, 4);
        ri.visitJumpInsn(IFNULL, retEarly);

        ri.visitVarInsn(ALOAD, 4);
        ri.visitMethodInsn(INVOKEINTERFACE, CREATE_MBS, "getCollector", "()L" + SUBMIT_COLLECTOR + ";", true);
        ri.visitVarInsn(ASTORE, 7);
        ri.visitVarInsn(ALOAD, 7);
        ri.visitJumpInsn(IFNULL, retEarly);

        ri.visitMethodInsn(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false);
        ri.visitVarInsn(ASTORE, 8);
        ri.visitVarInsn(ALOAD, 8);
        ri.visitJumpInsn(IFNULL, retEarly);

        ri.visitVarInsn(ALOAD, 0);
        ri.visitVarInsn(ALOAD, 1);
        ri.visitVarInsn(ALOAD, 8);
        ri.visitMethodInsn(INVOKEVIRTUAL, MINECRAFT, "getItemModelResolver", "()L" + ITEM_RESOLVER + ";", false);
        ri.visitVarInsn(ALOAD, 2);
        ri.visitVarInsn(ALOAD, 8);
        ri.visitFieldInsn(GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";");
        ri.visitVarInsn(ALOAD, 3);
        ri.visitVarInsn(ALOAD, 7);
        ri.visitVarInsn(ILOAD, 5);
        ri.visitVarInsn(ILOAD, 6);
        ri.visitMethodInsn(INVOKESTATIC, COMPAT, "renderInnerItemModelWithResolver", RENDER_INNER_RESOLVER_DESC, false);

        ri.visitLabel(retEarly);
        ri.visitInsn(RETURN);
        ri.visitMaxs(0, 0);
        ri.visitEnd();

        // public static void renderInnerItemModelWithResolver(model, stack, resolver, ctx, level, ms, collector, light, overlay)
        // locals: 0=model, 1=stack, 2=resolver, 3=ctx, 4=level, 5=ms, 6=collector, 7=light, 8=overlay, 9=scratch
        MethodVisitor rir = cw.visitMethod(
            ACC_PUBLIC | ACC_STATIC, "renderInnerItemModelWithResolver", RENDER_INNER_RESOLVER_DESC, null, null
        );
        rir.visitCode();
        Label retEnd = new Label();
        rir.visitVarInsn(ALOAD, 0);
        rir.visitJumpInsn(IFNULL, retEnd);
        rir.visitVarInsn(ALOAD, 1);
        rir.visitJumpInsn(IFNULL, retEnd);
        rir.visitVarInsn(ALOAD, 1);
        rir.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false);
        rir.visitJumpInsn(IFNE, retEnd);
        rir.visitVarInsn(ALOAD, 5);
        rir.visitJumpInsn(IFNULL, retEnd);
        rir.visitVarInsn(ALOAD, 6);
        rir.visitJumpInsn(IFNULL, retEnd);

        rir.visitTypeInsn(NEW, INNER_SCRATCH);
        rir.visitInsn(DUP);
        rir.visitMethodInsn(INVOKESPECIAL, INNER_SCRATCH, "<init>", "()V", false);
        rir.visitVarInsn(ASTORE, 9);

        rir.visitVarInsn(ALOAD, 0);
        rir.visitVarInsn(ALOAD, 9);
        rir.visitVarInsn(ALOAD, 1);
        rir.visitVarInsn(ALOAD, 2);
        rir.visitVarInsn(ALOAD, 3);
        rir.visitVarInsn(ALOAD, 4);
        rir.visitInsn(ACONST_NULL);
        rir.visitInsn(ICONST_0);
        rir.visitMethodInsn(INVOKEINTERFACE, ITEM_MODEL, "update", UPDATE_DESC, true);

        rir.visitVarInsn(ALOAD, 9);
        rir.visitMethodInsn(INVOKEVIRTUAL, ISRS, "isEmpty", "()Z", false);
        rir.visitJumpInsn(IFNE, retEnd);

        rir.visitVarInsn(ALOAD, 9);
        rir.visitMethodInsn(INVOKEVIRTUAL, INNER_SCRATCH, "stripTransformsForInnerRender", "()V", false);

        rir.visitVarInsn(ALOAD, 5);
        rir.visitMethodInsn(INVOKEVIRTUAL, POSE_STACK, "pushPose", "()V", false);

        rir.visitVarInsn(ALOAD, 9);
        rir.visitVarInsn(ALOAD, 5);
        rir.visitVarInsn(ALOAD, 6);
        rir.visitVarInsn(ILOAD, 7);
        rir.visitVarInsn(ILOAD, 8);
        rir.visitInsn(ICONST_0);
        rir.visitMethodInsn(
            INVOKEVIRTUAL,
            ISRS,
            "submit",
            "(L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR + ";III)V",
            false
        );

        rir.visitVarInsn(ALOAD, 5);
        rir.visitMethodInsn(INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false);

        rir.visitLabel(retEnd);
        rir.visitInsn(RETURN);
        rir.visitMaxs(0, 0);
        rir.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] buildCaptureState() {
        SafeClassWriter cw = new SafeClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cw.visit(CLASS_VERSION, ACC_FINAL | ACC_SUPER, CAPTURE_STATE, null, ISRS, null);
        cw.visitSource("CustomRenderedItemModelCompat264.java", null);
        cw.visitInnerClass(CAPTURE_STATE, COMPAT, "CaptureState", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(CAPTURE_LAYER, COMPAT, "CaptureLayer", ACC_STATIC | ACC_FINAL);

        cw.visitField(ACC_PRIVATE | ACC_FINAL, "delegate", "L" + ISRS + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "targetLayer", "L" + LAYER + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "firstLayerCaptured", "Z", null, null).visitEnd();

        MethodVisitor ctor = cw.visitMethod(0, "<init>", "(L" + ISRS + ";L" + LAYER + ";)V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitMethodInsn(INVOKESPECIAL, ISRS, "<init>", "()V", false);
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitVarInsn(ALOAD, 1);
        ctor.visitFieldInsn(PUTFIELD, CAPTURE_STATE, "delegate", "L" + ISRS + ";");
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitVarInsn(ALOAD, 2);
        ctor.visitFieldInsn(PUTFIELD, CAPTURE_STATE, "targetLayer", "L" + LAYER + ";");
        ctor.visitInsn(RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        // public LayerRenderState newLayer()
        MethodVisitor nl = cw.visitMethod(ACC_PUBLIC, "newLayer", "()L" + LAYER + ";", null, null);
        nl.visitCode();
        Label alreadyCaptured = new Label();
        nl.visitVarInsn(ALOAD, 0);
        nl.visitFieldInsn(GETFIELD, CAPTURE_STATE, "firstLayerCaptured", "Z");
        nl.visitJumpInsn(IFNE, alreadyCaptured);

        nl.visitVarInsn(ALOAD, 0);
        nl.visitInsn(ICONST_1);
        nl.visitFieldInsn(PUTFIELD, CAPTURE_STATE, "firstLayerCaptured", "Z");
        nl.visitTypeInsn(NEW, CAPTURE_LAYER);
        nl.visitInsn(DUP);
        nl.visitVarInsn(ALOAD, 0);
        nl.visitVarInsn(ALOAD, 0);
        nl.visitFieldInsn(GETFIELD, CAPTURE_STATE, "targetLayer", "L" + LAYER + ";");
        nl.visitMethodInsn(INVOKESPECIAL, CAPTURE_LAYER, "<init>", "(L" + ISRS + ";L" + LAYER + ";)V", false);
        nl.visitInsn(ARETURN);

        nl.visitLabel(alreadyCaptured);
        nl.visitTypeInsn(NEW, LAYER);
        nl.visitInsn(DUP);
        nl.visitVarInsn(ALOAD, 0);
        nl.visitMethodInsn(INVOKESPECIAL, LAYER, "<init>", "(L" + ISRS + ";)V", false);
        nl.visitInsn(ARETURN);
        nl.visitMaxs(0, 0);
        nl.visitEnd();

        // public void setAnimated()
        MethodVisitor sa = cw.visitMethod(ACC_PUBLIC, "setAnimated", "()V", null, null);
        sa.visitCode();
        sa.visitVarInsn(ALOAD, 0);
        sa.visitFieldInsn(GETFIELD, CAPTURE_STATE, "delegate", "L" + ISRS + ";");
        sa.visitMethodInsn(INVOKEVIRTUAL, ISRS, "setAnimated", "()V", false);
        sa.visitInsn(RETURN);
        sa.visitMaxs(0, 0);
        sa.visitEnd();

        // public void setOversizedInGui(boolean)
        MethodVisitor so = cw.visitMethod(ACC_PUBLIC, "setOversizedInGui", "(Z)V", null, null);
        so.visitCode();
        so.visitVarInsn(ALOAD, 0);
        so.visitFieldInsn(GETFIELD, CAPTURE_STATE, "delegate", "L" + ISRS + ";");
        so.visitVarInsn(ILOAD, 1);
        so.visitMethodInsn(INVOKEVIRTUAL, ISRS, "setOversizedInGui", "(Z)V", false);
        so.visitInsn(RETURN);
        so.visitMaxs(0, 0);
        so.visitEnd();

        // public void appendModelIdentityElement(Object)
        MethodVisitor ai = cw.visitMethod(ACC_PUBLIC, "appendModelIdentityElement", "(Ljava/lang/Object;)V", null, null);
        ai.visitCode();
        ai.visitVarInsn(ALOAD, 0);
        ai.visitFieldInsn(GETFIELD, CAPTURE_STATE, "delegate", "L" + ISRS + ";");
        ai.visitVarInsn(ALOAD, 1);
        ai.visitMethodInsn(INVOKEVIRTUAL, ISRS, "appendModelIdentityElement", "(Ljava/lang/Object;)V", false);
        ai.visitInsn(RETURN);
        ai.visitMaxs(0, 0);
        ai.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] buildCaptureLayer() {
        SafeClassWriter cw = new SafeClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cw.visit(CLASS_VERSION, ACC_FINAL | ACC_SUPER, CAPTURE_LAYER, null, LAYER, null);
        cw.visitSource("CustomRenderedItemModelCompat264.java", null);
        cw.visitInnerClass(CAPTURE_LAYER, COMPAT, "CaptureLayer", ACC_STATIC | ACC_FINAL);

        cw.visitField(ACC_PRIVATE | ACC_FINAL, "target", "L" + LAYER + ";", null, null).visitEnd();

        MethodVisitor ctor = cw.visitMethod(0, "<init>", "(L" + ISRS + ";L" + LAYER + ";)V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitVarInsn(ALOAD, 1);
        ctor.visitMethodInsn(INVOKESPECIAL, LAYER, "<init>", "(L" + ISRS + ";)V", false);
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitVarInsn(ALOAD, 2);
        ctor.visitFieldInsn(PUTFIELD, CAPTURE_LAYER, "target", "L" + LAYER + ";");
        ctor.visitInsn(RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        emitForward1(cw, "setUsesBlockLight", "(Z)V", ILOAD);
        emitForward1(cw, "setExtents", "(Ljava/util/function/Supplier;)V", ALOAD);
        emitForward1(cw, "setParticleMaterial", "(L" + MATERIAL_BAKED + ";)V", ALOAD);
        emitForward1(cw, "setItemTransform", "(L" + ITEM_TRANSFORM + ";)V", ALOAD);
        emitForward1(cw, "setLocalTransform", "(L" + MATRIX4FC + ";)V", ALOAD);
        emitForward1(cw, "setFoilType", "(L" + FOIL_TYPE + ";)V", ALOAD);

        // Intentionally ignored so raw quads / inner special renderers do not overwrite outer SpecialAdapter
        MethodVisitor sq = cw.visitMethod(ACC_PUBLIC, "setQuads", "(L" + ITEM_QUADS + ";)V", null, null);
        sq.visitCode();
        sq.visitInsn(RETURN);
        sq.visitMaxs(0, 0);
        sq.visitEnd();

        MethodVisitor ssm = cw.visitMethod(
            ACC_PUBLIC, "setupSpecialModel", "(L" + SPECIAL_RENDERER + ";Ljava/lang/Object;)V", null, null
        );
        ssm.visitCode();
        ssm.visitInsn(RETURN);
        ssm.visitMaxs(0, 0);
        ssm.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static void emitForward1(ClassWriter cw, String name, String desc, int loadOp) {
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, name, desc, null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, CAPTURE_LAYER, "target", "L" + LAYER + ";");
        mv.visitVarInsn(loadOp, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, LAYER, name, desc, false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
    }

    private static byte[] buildInnerScratchState() {
        SafeClassWriter cw = new SafeClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cw.visit(CLASS_VERSION, ACC_FINAL | ACC_SUPER, INNER_SCRATCH, null, ISRS, null);
        cw.visitSource("CustomRenderedItemModelCompat264.java", null);
        cw.visitInnerClass(INNER_SCRATCH, COMPAT, "InnerScratchState", ACC_STATIC | ACC_FINAL);

        cw.visitField(ACC_PRIVATE | ACC_FINAL, "capturedLayers", "Ljava/util/ArrayList;", null, null).visitEnd();

        MethodVisitor ctor = cw.visitMethod(0, "<init>", "()V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitMethodInsn(INVOKESPECIAL, ISRS, "<init>", "()V", false);
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitTypeInsn(NEW, "java/util/ArrayList");
        ctor.visitInsn(DUP);
        ctor.visitInsn(ICONST_2);
        ctor.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false);
        ctor.visitFieldInsn(PUTFIELD, INNER_SCRATCH, "capturedLayers", "Ljava/util/ArrayList;");
        ctor.visitInsn(RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        // public LayerRenderState newLayer() { LayerRenderState l = super.newLayer(); capturedLayers.add(l); return l; }
        MethodVisitor nl = cw.visitMethod(ACC_PUBLIC, "newLayer", "()L" + LAYER + ";", null, null);
        nl.visitCode();
        nl.visitVarInsn(ALOAD, 0);
        nl.visitMethodInsn(INVOKESPECIAL, ISRS, "newLayer", "()L" + LAYER + ";", false);
        nl.visitVarInsn(ASTORE, 1);
        nl.visitVarInsn(ALOAD, 0);
        nl.visitFieldInsn(GETFIELD, INNER_SCRATCH, "capturedLayers", "Ljava/util/ArrayList;");
        nl.visitVarInsn(ALOAD, 1);
        nl.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false);
        nl.visitInsn(POP);
        nl.visitVarInsn(ALOAD, 1);
        nl.visitInsn(ARETURN);
        nl.visitMaxs(0, 0);
        nl.visitEnd();

        // void stripTransformsForInnerRender()
        // locals: 0=this, 1=i, 2=n, 3=layer
        MethodVisitor st = cw.visitMethod(0, "stripTransformsForInnerRender", "()V", null, null);
        st.visitCode();
        st.visitInsn(ICONST_0);
        st.visitVarInsn(ISTORE, 1);
        st.visitVarInsn(ALOAD, 0);
        st.visitFieldInsn(GETFIELD, INNER_SCRATCH, "capturedLayers", "Ljava/util/ArrayList;");
        st.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false);
        st.visitVarInsn(ISTORE, 2);

        Label loopHead = new Label();
        Label loopEnd = new Label();
        st.visitLabel(loopHead);
        st.visitVarInsn(ILOAD, 1);
        st.visitVarInsn(ILOAD, 2);
        st.visitJumpInsn(IF_ICMPGE, loopEnd);

        st.visitVarInsn(ALOAD, 0);
        st.visitFieldInsn(GETFIELD, INNER_SCRATCH, "capturedLayers", "Ljava/util/ArrayList;");
        st.visitVarInsn(ILOAD, 1);
        st.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false);
        st.visitTypeInsn(CHECKCAST, LAYER);
        st.visitVarInsn(ASTORE, 3);

        st.visitVarInsn(ALOAD, 3);
        st.visitFieldInsn(GETSTATIC, ITEM_TRANSFORM, "NO_TRANSFORM", "L" + ITEM_TRANSFORM + ";");
        st.visitMethodInsn(INVOKEVIRTUAL, LAYER, "setItemTransform", "(L" + ITEM_TRANSFORM + ";)V", false);

        st.visitVarInsn(ALOAD, 3);
        st.visitFieldInsn(GETSTATIC, COMPAT, "IDENTITY_MATRIX", "L" + MATRIX4F + ";");
        st.visitMethodInsn(INVOKEVIRTUAL, LAYER, "setLocalTransform", "(L" + MATRIX4FC + ";)V", false);

        st.visitIincInsn(1, 1);
        st.visitJumpInsn(GOTO, loopHead);

        st.visitLabel(loopEnd);
        st.visitInsn(RETURN);
        st.visitMaxs(0, 0);
        st.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }
}
"""


def find_javac() -> str:
    env_java_home = os.environ.get("JAVA_HOME")
    exe = "javac.exe" if os.name == "nt" else "javac"
    if env_java_home:
        cand = Path(env_java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    found = shutil.which("javac")
    if found:
        return found
    if os.name == "nt":
        for root_str in (
            r"C:\Program Files\Eclipse Adoptium",
            r"C:\Program Files\Java",
            r"C:\Program Files\Microsoft",
        ):
            root = Path(root_str)
            if root.is_dir():
                for p in sorted(root.glob("jdk-25*/bin/javac.exe"), reverse=True):
                    if p.is_file():
                        return str(p)
                for p in sorted(root.glob("jdk-*/bin/javac.exe"), reverse=True):
                    if p.is_file():
                        return str(p)
    raise FileNotFoundError("JDK 25 javac not found (set JAVA_HOME or put javac on PATH)")


def find_java_from_javac(javac: str) -> str:
    exe = "java.exe" if os.name == "nt" else "java"
    cand = Path(javac).parent / exe
    if cand.is_file():
        return str(cand)
    found = shutil.which("java")
    if found:
        return found
    raise FileNotFoundError("JDK 25 java not found")


def find_asm_classpath(extra_asm_dirs: list[Path] | None = None) -> list[str]:
    cand_dirs: list[Path] = []
    if extra_asm_dirs:
        cand_dirs.extend(extra_asm_dirs)
    env_asm = os.environ.get("ASM_DIR")
    if env_asm:
        cand_dirs.append(Path(env_asm))
    repo_root = Path(__file__).resolve().parents[2]
    cand_dirs.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    cand_dirs.append(Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
    cand_dirs.append(Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")

    for d in cand_dirs:
        if not d.is_dir():
            continue
        by_artifact: dict[str, Path] = {}
        for j in sorted(d.rglob("asm*.jar")):
            name = j.name
            if not j.is_file() or "sources" in name or "javadoc" in name or "commons" in name:
                continue
            m = re.match(r"^(asm(?:-(?:tree|util|analysis))?)-(\d+(?:\.\d+)*)\.jar$", name)
            if not m:
                continue
            art = m.group(1)
            ver = tuple(int(x) for x in m.group(2).split("."))
            prev = by_artifact.get(art)
            if prev is None:
                by_artifact[art] = j.resolve()
            else:
                pm = re.match(r"^(asm(?:-(?:tree|util|analysis))?)-(\d+(?:\.\d+)*)\.jar$", prev.name)
                pver = tuple(int(x) for x in pm.group(2).split(".")) if pm else (0,)
                if ver > pver:
                    by_artifact[art] = j.resolve()
        required = ("asm", "asm-tree", "asm-util", "asm-analysis")
        if all(k in by_artifact for k in required):
            return [str(by_artifact[k]) for k in required]
    raise FileNotFoundError(
        "OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis) not found "
        "(pass --asm-dir or set ASM_DIR)"
    )


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    # Unfold RFC-822 continuation lines before stripping per-entry sections
    unfolded: list[str] = []
    for line in text.split("\n"):
        if line.startswith(" ") and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)

    out_lines: list[str] = []
    in_main = True
    for line in unfolded:
        if line == "":
            in_main = False
            break
        if DIGEST_RE.match(line):
            continue
        out_lines.append(line)

    if not out_lines:
        return b"Manifest-Version: 1.0\r\n\r\n"
    return ("\r\n".join(out_lines) + "\r\n\r\n").encode("utf-8")


def run_asm_tool(
    jar_path: Path,
    mode: str,
    asm_dirs: list[Path] | None = None,
) -> tuple[int, dict[str, bytes], str]:
    javac = find_javac()
    java = find_java_from_javac(javac)
    asm_jars = find_asm_classpath(asm_dirs)
    sep = ";" if os.name == "nt" else ":"
    asm_cp = sep.join(asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_p3o_create_items_") as td:
        tdir = Path(td)
        tool_dir = tdir / "tool"
        work_dir = tdir / "work"
        tool_dir.mkdir()
        work_dir.mkdir()

        java_src = tool_dir / "PatchP3oCreateCustomItems.java"
        java_src.write_text(ASM_PATCHER_JAVA, encoding="utf-8", newline="\n")

        compile_af = tdir / "compile_cp.txt"
        compile_af.write_text(
            '-cp "' + asm_cp.replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_c = subprocess.run(
            [javac, f"@{compile_af}", "-d", str(tool_dir), str(java_src)],
            capture_output=True,
            text=True,
        )
        if rc_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in (CUSTOM_MODEL_CLS, PARTIAL_RENDERER_CLS):
                if rel not in names:
                    raise RuntimeError(f"Missing expected class {rel} in {jar_path.name}")
                dst = work_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))

        run_af = tdir / "run_cp.txt"
        run_af.write_text(
            '-cp "' + (str(tool_dir) + sep + asm_cp).replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_r = subprocess.run(
            [java, f"@{run_af}", "PatchP3oCreateCustomItems", mode, str(work_dir)],
            capture_output=True,
            text=True,
        )
        if mode == "check":
            return rc_r.returncode, {}, (rc_r.stdout + rc_r.stderr).strip()
        if rc_r.returncode != 0:
            raise RuntimeError(f"ASM patcher failed:\n{rc_r.stdout}\n{rc_r.stderr}")

        out_entries: dict[str, bytes] = {}
        for rel in (*COMPAT_CLASSES, CUSTOM_MODEL_CLS, PARTIAL_RENDERER_CLS):
            p = work_dir / rel
            if not p.is_file():
                raise RuntimeError(f"ASM patcher did not emit {rel}")
            out_entries[rel] = p.read_bytes()
        out_entries[MARKER_ENTRY] = MARKER_VALUE
        return 0, out_entries, (rc_r.stdout + rc_r.stderr).strip()


def is_jar_patched(jar_path: Path, asm_dirs: list[Path] | None = None) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if MARKER_ENTRY not in names or zf.read(MARKER_ENTRY) != MARKER_VALUE:
            return False, "marker missing/outdated"
        for rel in COMPAT_CLASSES:
            if rel not in names:
                return False, f"missing helper {rel}"
    rc, _, msg = run_asm_tool(jar_path, "check", asm_dirs)
    return rc == 0, msg


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".oalgo_p3o_tmp_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, updates[name])
                    written.add(name)
                    continue
                data = zin.read(name)
                if name == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                zi.external_attr = info.external_attr
                if info.is_dir() or name.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
                written.add(name)

            for name in sorted(updates):
                if name in written:
                    continue
                zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, updates[name])
                written.add(name)

        with zipfile.ZipFile(tmp_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")

        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def collect_target_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                r = cand.resolve()
                if r not in seen:
                    seen.add(r)
                    found.append(cand)
        elif p.is_file() and p.name == TARGET_JAR:
            r = p.resolve()
            if r not in seen:
                seen.add(r)
                found.append(p)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="p3o Create-Suite MC 26.4 CustomRenderedItemModel + PartialItemModelRenderer patcher"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether Create-Suite-26.4.jar is patched")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently to Create-Suite-26.4.jar")
    parser.add_argument("--asm-dir", action="append", default=[], help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="+", help="Mods directory or Create-Suite-26.4.jar path(s)")
    args = parser.parse_args(argv)

    asm_dirs = [Path(d) for d in args.asm_dir]
    jars = collect_target_jars(args.paths)
    if not jars:
        print(f"[p3o-create-custom-items] ERROR: no {TARGET_JAR} found in {args.paths}", file=sys.stderr)
        return 2

    pending = 0
    for jar in jars:
        patched, detail = is_jar_patched(jar, asm_dirs)
        if args.check:
            status = "OK" if patched else "PENDING"
            print(f"[p3o-create-custom-items] CHECK {status}: {jar.name} ({detail})")
            if not patched:
                pending += 1
        else:
            if patched:
                print(f"[p3o-create-custom-items] UP-TO-DATE: {jar.name} ({detail})")
                continue
            _, updates, msg = run_asm_tool(jar, "apply", asm_dirs)
            rewrite_jar(jar, updates)
            ok, check_msg = is_jar_patched(jar, asm_dirs)
            if not ok:
                print(f"[p3o-create-custom-items] ERROR: post-apply check failed for {jar.name}: {check_msg}", file=sys.stderr)
                return 2
            print(f"[p3o-create-custom-items] APPLIED: {jar.name} ({msg}; {check_msg})")

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
