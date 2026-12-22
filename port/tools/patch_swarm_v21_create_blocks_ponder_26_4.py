#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar
Create Schematics Block Positioning, Ponder 3D Scene Rendering, Client
Schematic Owner Guard, and Hypertube / Create Train Parts Overlays (MC 26.4).

Builds on PR #297 (DefaultSuperRenderTypeBuffer.oalgo$beginSubmit / endSubmit)
and preserves PR #284 (P21RP=0) and all prior Create-Suite patches.

Fixes:
  1. ShadedBlockSbbBuilder.putBlockBakedQuad(float x, float y, float z, ...):
     Original MC 26.4 port ignored (x, y, z) and passed an untranslated
     `new PoseStack$Pose()` to `bufferBuilder.putBakedQuad(...)`, collapsing
     every schematic hologram block onto (0, 0, 0). Now translates
     `pose.pose().translate(x, y, z)` before emitting the quad.
  2. PonderSceneRenderer.renderScene(PonderSceneRenderState, PoseStack,
     SubmitNodeCollector):
     Called `DefaultSuperRenderTypeBuffer.getInstance()` + `draw()` without
     binding the PiP `SubmitNodeCollector`, so `draw()` fell through to
     `SuperRenderTypeBufferPhase.clear()` and discarded all 3D Ponder scene
     blocks and platform shadows. Now binds `DefaultSuperRenderTypeBuffer`
     via `oalgo$beginSubmit(collector, null)` / `oalgo$endSubmit()` in
     try/finally.
  3. SchematicItem.loadSchematic(Level, ItemStack):
     Rejected `owner == null` even on `level.isClientSide()`, where `owner` is
     never used (`CreatePaths.SCHEMATICS_DIR.resolve(file)`), causing client
     schematic previews without `create:schematic_owner` to return an empty
     `StructureTemplate` and render 0 blocks. Server side still strictly
     requires non-null `owner`.
  4. com.pedrorok.hypertube.events.ClientEvents.onRenderAfterParticles &
     com.tiestoettoet.create_train_parts.foundation.events.ClientEvents.onRenderWorld:
     Migrate `@SubscribeEvent` listeners from skipped
     `RenderLevelStageEvent$AfterTranslucentParticles` to
     `SubmitCustomGeometryEvent` and bind `DefaultSuperRenderTypeBuffer` in
     try/finally so hypertube placement & train bellow overlays render.

Strict bytecode precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "net/createmod/catnip/api/client/render/ShadedBlockSbbBuilder.class",
    "net/createmod/ponder/impl/client/gui/PonderSceneRenderer.class",
    "com/simibubi/create/content/schematics/SchematicItem.class",
    "com/pedrorok/hypertube/events/ClientEvents.class",
    "com/tiestoettoet/create_train_parts/foundation/events/ClientEvents.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21CreateBlocksPonderPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String SBB_REL = "net/createmod/catnip/api/client/render/ShadedBlockSbbBuilder.class";
    static final String SBB_OWNER = "net/createmod/catnip/api/client/render/ShadedBlockSbbBuilder";

    static final String PSR_REL = "net/createmod/ponder/impl/client/gui/PonderSceneRenderer.class";
    static final String PSR_OWNER = "net/createmod/ponder/impl/client/gui/PonderSceneRenderer";
    static final String PSR_STATE = "net/createmod/ponder/impl/client/gui/PonderSceneRenderState";

    static final String SCHEM_ITEM_REL = "com/simibubi/create/content/schematics/SchematicItem.class";
    static final String SCHEM_ITEM_OWNER = "com/simibubi/create/content/schematics/SchematicItem";

    static final String HT_CE_REL = "com/pedrorok/hypertube/events/ClientEvents.class";
    static final String HT_CE_OWNER = "com/pedrorok/hypertube/events/ClientEvents";

    static final String CTP_CE_REL = "com/tiestoettoet/create_train_parts/foundation/events/ClientEvents.class";
    static final String CTP_CE_OWNER = "com/tiestoettoet/create_train_parts/foundation/events/ClientEvents";

    static final String DSRTB_OWNER = "net/createmod/catnip/api/client/render/DefaultSuperRenderTypeBuffer";
    static final String SNC_OWNER = "net/minecraft/client/renderer/SubmitNodeCollector";
    static final String CRS_OWNER = "net/minecraft/client/renderer/state/level/CameraRenderState";
    static final String LRS_OWNER = "net/minecraft/client/renderer/state/level/LevelRenderState";
    static final String SCGE_OWNER = "net/neoforged/neoforge/client/event/SubmitCustomGeometryEvent";
    static final String SCGE_DESC = "(L" + SCGE_OWNER + ";)V";
    static final String RLSE_ATP_OWNER = "net/neoforged/neoforge/client/event/RenderLevelStageEvent$AfterTranslucentParticles";
    static final String RLSE_ATP_DESC = "(L" + RLSE_ATP_OWNER + ";)V";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    // 1. ShadedBlockSbbBuilder.putBlockBakedQuad(FFF, BakedQuad, QuadInstance)
    static int patchShadedBlockSbbBuilder(Path clsPath, boolean checkOnly) throws Exception {
        byte[] bytes = Files.readAllBytes(clsPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String desc = "(FFFLnet/minecraft/client/resources/model/geometry/BakedQuad;Lcom/mojang/blaze3d/vertex/QuadInstance;)V";
        MethodNode mn = findMethod(cn, "putBlockBakedQuad", desc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: ShadedBlockSbbBuilder.putBlockBakedQuad missing");
            return RC_PRECOND_FAIL;
        }

        boolean hasTranslate = callsMethod(mn, "org/joml/Matrix4f", "translate", "(FFF)Lorg/joml/Matrix4f;");
        boolean hasPutBakedQuad = callsMethod(mn, "com/mojang/blaze3d/vertex/BufferBuilder", "putBakedQuad",
            "(Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lnet/minecraft/client/resources/model/geometry/BakedQuad;Lcom/mojang/blaze3d/vertex/QuadInstance;)V");

        if (hasTranslate && hasPutBakedQuad) {
            return RC_OK;
        }
        if (hasTranslate || !hasPutBakedQuad) {
            System.err.println("PRECOND_FAIL: unexpected ShadedBlockSbbBuilder.putBlockBakedQuad state");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        // Rewrite body cleanly:
        // this.prepareForGeometry(quad);
        // PoseStack$Pose pose = new PoseStack$Pose();
        // pose.pose().translate(x, y, z);
        // this.bufferBuilder.putBakedQuad(pose, quad, instance);
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SBB_OWNER, "prepareForGeometry",
            "(Lnet/minecraft/client/resources/model/geometry/BakedQuad;)V", false));

        il.add(new TypeInsnNode(Opcodes.NEW, "com/mojang/blaze3d/vertex/PoseStack$Pose"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mojang/blaze3d/vertex/PoseStack$Pose", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack$Pose", "pose",
            "()Lorg/joml/Matrix4f;", false));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "translate",
            "(FFF)Lorg/joml/Matrix4f;", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SBB_OWNER, "bufferBuilder",
            "Lcom/mojang/blaze3d/vertex/BufferBuilder;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/BufferBuilder", "putBakedQuad",
            "(Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lnet/minecraft/client/resources/model/geometry/BakedQuad;Lcom/mojang/blaze3d/vertex/QuadInstance;)V",
            false));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(clsPath, cw.toByteArray());
        return RC_OK;
    }

    // 2. PonderSceneRenderer.renderScene(PonderSceneRenderState, PoseStack, SubmitNodeCollector)
    static int patchPonderSceneRenderer(Path clsPath, boolean checkOnly) throws Exception {
        byte[] bytes = Files.readAllBytes(clsPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String desc = "(L" + PSR_STATE + ";Lcom/mojang/blaze3d/vertex/PoseStack;L" + SNC_OWNER + ";)V";
        String bodyName = "oalgo$renderSceneBody";
        String beginDesc = "(L" + SNC_OWNER + ";L" + CRS_OWNER + ";)V";

        MethodNode mRender = findMethod(cn, "renderScene", desc);
        MethodNode mBody = findMethod(cn, bodyName, desc);
        if (mRender == null) {
            System.err.println("PRECOND_FAIL: PonderSceneRenderer.renderScene missing");
            return RC_PRECOND_FAIL;
        }

        boolean callsBegin = callsMethod(mRender, DSRTB_OWNER, "oalgo$beginSubmit", beginDesc);
        boolean callsEnd = callsMethod(mRender, DSRTB_OWNER, "oalgo$endSubmit", "()V");
        if (mBody != null && callsBegin && callsEnd) {
            return RC_OK;
        }
        if (mBody != null || callsBegin || callsEnd) {
            System.err.println("PRECOND_FAIL: unexpected PonderSceneRenderer state");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        // Rename original renderScene -> oalgo$renderSceneBody
        mRender.name = bodyName;

        // Build wrapper renderScene(state, poseStack, collector)
        MethodNode wrapper = new MethodNode(Opcodes.ACC_PRIVATE, "renderScene", desc, null, null);
        InsnList il = wrapper.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, "oalgo$beginSubmit", beginDesc, false));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PSR_OWNER, bodyName, desc, false));
        il.add(lTryEnd);

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, "oalgo$endSubmit", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] {
            PSR_OWNER, PSR_STATE, "com/mojang/blaze3d/vertex/PoseStack", SNC_OWNER
        }, 1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, "oalgo$endSubmit", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ATHROW));

        wrapper.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        cn.methods.add(wrapper);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(clsPath, cw.toByteArray());
        return RC_OK;
    }

    // 3. SchematicItem.loadSchematic(Level, ItemStack): allow owner == null on client side
    static MethodNode buildMissingOwnerHelper() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$missingOwner",
            "(Lnet/minecraft/world/level/Level;Ljava/lang/String;)Z",
            null,
            null
        );
        InsnList il = mn.instructions;
        LabelNode lFalse = new LabelNode();
        // if (owner != null) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lFalse));
        // if (level.isClientSide()) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        // return true;
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {
            "net/minecraft/world/level/Level", "java/lang/String"
        }, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    static int patchSchematicItem(Path clsPath, boolean checkOnly) throws Exception {
        byte[] bytes = Files.readAllBytes(clsPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String desc = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate;";
        String helperName = "oalgo$missingOwner";
        String helperDesc = "(Lnet/minecraft/world/level/Level;Ljava/lang/String;)Z";
        MethodNode mn = findMethod(cn, "loadSchematic", desc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: SchematicItem.loadSchematic missing");
            return RC_PRECOND_FAIL;
        }

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        boolean callsHelper = callsMethod(mn, SCHEM_ITEM_OWNER, helperName, helperDesc);
        if (hasHelper && callsHelper) {
            return RC_OK;
        }
        if (hasHelper || callsHelper) {
            System.err.println("PRECOND_FAIL: partial SchematicItem.oalgo$missingOwner state");
            return RC_PRECOND_FAIL;
        }

        // Locate exact sequence: ASTORE 4, ALOAD 3, IFNULL target
        VarInsnNode aload3 = null;
        JumpInsnNode ifnullNode = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof VarInsnNode v4 && v4.getOpcode() == Opcodes.ASTORE && v4.var == 4) {
                AbstractInsnNode n1 = v4.getNext();
                while (n1 instanceof LineNumberNode || n1 instanceof LabelNode) {
                    n1 = n1.getNext();
                }
                if (n1 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == 3) {
                    AbstractInsnNode n2 = v3.getNext();
                    if (n2 instanceof JumpInsnNode jn && jn.getOpcode() == Opcodes.IFNULL) {
                        aload3 = v3;
                        ifnullNode = jn;
                        break;
                    }
                }
            }
        }
        if (aload3 == null || ifnullNode == null) {
            System.err.println("PRECOND_FAIL: SchematicItem.loadSchematic owner null check pattern not found");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        // Replace (ALOAD 3; IFNULL returnEmpty) with (ALOAD 0; ALOAD 3; INVOKESTATIC oalgo$missingOwner; IFNE returnEmpty)
        LabelNode returnEmpty = ifnullNode.label;
        mn.instructions.insertBefore(aload3, new VarInsnNode(Opcodes.ALOAD, 0));
        InsnList repl = new InsnList();
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCHEM_ITEM_OWNER, helperName, helperDesc, false));
        repl.add(new JumpInsnNode(Opcodes.IFNE, returnEmpty));
        mn.instructions.insert(aload3, repl);
        mn.instructions.remove(ifnullNode);

        cn.methods.add(buildMissingOwnerHelper());

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(clsPath, cw.toByteArray());
        return RC_OK;
    }

    // 4 & 5. Migrate addon RenderLevelStageEvent$AfterTranslucentParticles -> SubmitCustomGeometryEvent
    static int patchAddonRenderListener(Path clsPath, String owner, String methodName, String bodyName, boolean checkOnly) throws Exception {
        byte[] bytes = Files.readAllBytes(clsPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String beginDesc = "(L" + SNC_OWNER + ";L" + CRS_OWNER + ";)V";
        MethodNode mNew = findMethod(cn, methodName, SCGE_DESC);
        MethodNode mOld = findMethod(cn, methodName, RLSE_ATP_DESC);
        MethodNode mBody = findMethod(cn, bodyName, SCGE_DESC);

        if (mNew != null && mOld == null && mBody != null
                && callsMethod(mNew, DSRTB_OWNER, "oalgo$beginSubmit", beginDesc)
                && callsMethod(mNew, DSRTB_OWNER, "oalgo$endSubmit", "()V")) {
            return RC_OK;
        }
        if (mOld == null || mNew != null || mBody != null) {
            System.err.println("PRECOND_FAIL: unexpected listener state in " + owner + "." + methodName);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        // Convert original method into private static body(SubmitCustomGeometryEvent)
        mOld.name = bodyName;
        mOld.desc = SCGE_DESC;
        mOld.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC;
        List<AnnotationNode> origAnns = mOld.visibleAnnotations;
        mOld.visibleAnnotations = null;
        mOld.localVariables = null;

        for (AbstractInsnNode insn : mOld.instructions) {
            if (insn instanceof MethodInsnNode mi && RLSE_ATP_OWNER.equals(mi.owner)) {
                if ("getPoseStack".equals(mi.name) && "()Lcom/mojang/blaze3d/vertex/PoseStack;".equals(mi.desc)) {
                    mi.owner = SCGE_OWNER;
                } else {
                    System.err.println("PRECOND_FAIL: unsupported RLSE call " + mi.name + mi.desc + " in " + owner);
                    return RC_PRECOND_FAIL;
                }
            }
        }

        // Build public static @SubscribeEvent wrapper(SubmitCustomGeometryEvent)
        MethodNode wrapper = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, methodName, SCGE_DESC, null, null);
        wrapper.visibleAnnotations = origAnns;

        InsnList il = wrapper.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCGE_OWNER, "getSubmitNodeCollector",
            "()L" + SNC_OWNER + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCGE_OWNER, "getLevelRenderState",
            "()L" + LRS_OWNER + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LRS_OWNER, "cameraRenderState",
            "L" + CRS_OWNER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, "oalgo$beginSubmit", beginDesc, false));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, bodyName, SCGE_DESC, false));
        il.add(lTryEnd);

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, "oalgo$endSubmit", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { SCGE_OWNER }, 1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, "oalgo$endSubmit", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ATHROW));

        wrapper.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        cn.methods.add(wrapper);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(clsPath, cw.toByteArray());
        return RC_OK;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = "--check".equals(args[0]);
        Path dir = Path.of(args[1]);

        int r1 = patchShadedBlockSbbBuilder(dir.resolve(SBB_REL), checkOnly);
        int r2 = patchPonderSceneRenderer(dir.resolve(PSR_REL), checkOnly);
        int r3 = patchSchematicItem(dir.resolve(SCHEM_ITEM_REL), checkOnly);
        int r4 = patchAddonRenderListener(dir.resolve(HT_CE_REL), HT_CE_OWNER,
            "onRenderAfterParticles", "oalgo$hypertubeRenderBody", checkOnly);
        int r5 = patchAddonRenderListener(dir.resolve(CTP_CE_REL), CTP_CE_OWNER,
            "onRenderWorld", "oalgo$trainPartsRenderBody", checkOnly);

        int[] results = new int[] { r1, r2, r3, r4, r5 };
        for (int r : results) {
            if (r == RC_PRECOND_FAIL) {
                System.exit(RC_PRECOND_FAIL);
            }
        }
        int needs = 0;
        for (int r : results) {
            if (r == RC_NEEDS_PATCH) {
                needs++;
            }
        }
        if (checkOnly) {
            if (needs == 0) {
                System.out.println("ALREADY_PATCHED: all 5 Create-Suite block/ponder/addon fixes present");
                System.exit(RC_OK);
            }
            System.out.println("NEEDS_PATCH: " + needs + "/5 Create-Suite classes need patching");
            System.exit(RC_NEEDS_PATCH);
        }
        System.out.println("PATCHED: ShadedBlockSbbBuilder + PonderSceneRenderer + SchematicItem + hypertube + create_train_parts");
        System.exit(RC_OK);
    }
}
'''


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP")
    if env_cp:
        jars = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p]
        if jars and all(p.exists() for p in jars):
            return jars
    search_roots = [
        pathlib.Path(r"C:\oalgocraft\tools\asm"),
        pathlib.Path(r"C:\oalgocraft\_tools\asm"),
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm",
        pathlib.Path(r"C:\oalgocraft\servers\oalgocraft-26.4\libraries\org\ow2\asm"),
        pathlib.Path(r"C:\oalgocraft\prism\libraries\org\ow2\asm"),
    ]
    needed = ("asm-9.", "asm-tree-9.")
    found: dict[str, pathlib.Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for p in sorted(root.rglob("*.jar"), reverse=True):
            name = p.name
            if "sources" in name or "javadoc" in name:
                continue
            for prefix in needed:
                if name.startswith(prefix) and prefix not in found:
                    found[prefix] = p
        if len(found) == len(needed):
            break
    if len(found) != len(needed):
        raise RuntimeError(
            "OW2 ASM 9.x jars (asm, asm-tree) not found. Set OALGO_ASM_CP."
        )
    return [found[k] for k in needed]


def rewrite_jar_deterministic(
    jar_path: pathlib.Path, replacements: dict[str, bytes]
) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries = sorted(zin.infolist(), key=lambda zi: zi.filename)
        with zipfile.ZipFile(tmp_jar, "w") as zout:
            for zi in entries:
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                nzi = zipfile.ZipInfo(zi.filename, date_time=ZIP_DT)
                nzi.compress_type = (
                    zipfile.ZIP_STORED
                    if zi.filename.endswith(".jar") or zi.is_dir()
                    else zipfile.ZIP_DEFLATED
                )
                nzi.external_attr = zi.external_attr
                zout.writestr(nzi, data)
    os.replace(tmp_jar, jar_path)


def run_patcher(jar_path: pathlib.Path, check_only: bool) -> int:
    if not jar_path.exists():
        print(f"PRECOND_FAIL: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    orig_map: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                print(f"PRECOND_FAIL: {rel} missing in {jar_path}", file=sys.stderr)
                return 2
            orig_map[rel] = zf.read(rel)

    asm_jars = find_asm_jars()
    cp = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_create_bp_") as td:
        tdir = pathlib.Path(td)
        cls_root = tdir / "classes"
        for rel, data in orig_map.items():
            out_p = cls_root / rel
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_bytes(data)

        java_src = tdir / "V21CreateBlocksPonderPatcher.java"
        java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")

        c_res = subprocess.run(
            ["javac", "-cp", cp, "-d", str(tdir), str(java_src)],
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print("javac failed:\n" + c_res.stderr, file=sys.stderr)
            return 2

        run_cp = f"{tdir}{os.pathsep}{cp}"
        mode_flag = "--check" if check_only else "--apply"
        r_res = subprocess.run(
            ["java", "-cp", run_cp, "V21CreateBlocksPonderPatcher", mode_flag, str(cls_root)],
            capture_output=True,
            text=True,
        )
        if r_res.stdout:
            print(r_res.stdout.strip())
        if r_res.stderr:
            print(r_res.stderr.strip(), file=sys.stderr)
        if r_res.returncode != 0:
            return r_res.returncode

        if not check_only:
            replacements: dict[str, bytes] = {}
            for rel, orig_data in orig_map.items():
                new_data = (cls_root / rel).read_bytes()
                if new_data != orig_data:
                    replacements[rel] = new_data
            if replacements:
                rewrite_jar_deterministic(jar_path, replacements)
                print(
                    f"UPDATED {len(replacements)} classes | "
                    f"SHA256: {sha256_file(jar_path)}  ({jar_path.stat().st_size} bytes)"
                )
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("jar", type=pathlib.Path, help="Path to Create-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check status without modifying JAR")
    args = ap.parse_args()
    return run_patcher(args.jar, args.check)


if __name__ == "__main__":
    sys.exit(main())
