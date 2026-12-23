#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for Create-Suite-26.4.jar:
Create Schematics, Ponder 3D Scene Rendering, BakedModelBuffererImpl, and
Bells & Whistles / Steam 'n' Rails broken model JSONs (MC 26.4).

Preserves prior PR #284 (Catnip TemplateMesh/Iris stride), PR #297
(StructureTemplate.load + DefaultSuperRenderTypeBuffer SubmitNodeCollector
bridge), and PR #306 (ShadedBlockSbbBuilder translation + PonderSceneRenderer
submit binding + client SchematicItem owner guard + addon render events).

Fixes:
  1. CreateSubmitNodeBufferSource.getBuffer(RenderType) & RenderHelper.convertLayerToType:
     Remap MC 26.4 moving-block RenderTypes (solidMovingBlock/cutoutMovingBlock/
     translucentMovingBlock, which use cull=true core/block pipelines) to
     RenderTypes.entityCutout(TextureAtlas.LOCATION_BLOCKS) and
     RenderTypes.entityTranslucent(TextureAtlas.LOCATION_BLOCKS) (cull=false,
     core/entity pipeline matching proven PonderRenderTypes.outlineSolid).
     Fixes Ponder 3D blocks + Kinetic BlockEntities AND SchematicRenderer
     in-world ghost blocks rendering 0 pixels under both Bliss Vulkan and
     vanilla shaders-off.
  2. ShadeSeparatingSuperByteBuffer.renderInto(PoseStack$Pose, VertexConsumer):
     Detect negative-determinant transforms (modelMat.determinant() < 0.0f,
     such as Ponder's UIRenderHelper.flipForGuiRender or mirrored schematics)
     and reverse quad vertex winding (0, 1, 2, 3) -> (0, 3, 2, 1) so even
     backface-culled render types maintain front-facing winding.
  3. BakedModelBuffererImpl.bufferBlocks, bufferModel & lambda$bufferBlocks$0:
     - Remove TransformingVertexConsumer double-transform and 0.5d coordinate
       hack in bufferBlocks (translate poseStack by 1.0*pos and emit directly
       into bufferSource.getBuffer(layer, true).putBakedQuad(...)).
     - Remove TransformingVertexConsumer double-transform in fluid lambda.
     - Upgrade 2-arg BlockStateModel.collectParts(RandomSource, List) to
       NeoForge 5-arg collectParts(BlockAndTintGetter, BlockPos, BlockState,
       RandomSource, List) in both bufferBlocks and bufferModel.
     - Reset shared BlockModelLighter via lighter.reset() before each block.
  4. SchematicRenderer, SchematicRenderer$1, and SchematicPromptScreen:
     - SchematicRenderer$1: add getBrightness(LightLayer, BlockPos) delegating
       to val$renderWorld.getBrightness(layer, pos) (returns 15 instead of 0).
     - SchematicRenderer.lambda$render$0: resolve moving-block RenderTypes to
       entityCutout/entityTranslucent on TextureAtlas.LOCATION_BLOCKS.
     - SchematicPromptScreen.keyPressed(KeyEvent): replace `key == 40` check
       with `keyEvent.isConfirmation()` so both Enter and Numpad Enter confirm.
  5. Resource JSON fixes (#1968):
     - 6 bellsandwhistles metro door models under
       assets/bellsandwhistles/models/block/metro/door/: fix missing `/door/`
       segment in texture identifiers.
     - 7 railways smokestack_woodburner_*.json models under
       assets/railways/models/block/: reparent missing
       `railways:block/smokestack/block_woodburner` to
       `railways:block/smokestack/woodburner/double`.

Strict bytecode and JSON precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource.class",
    "net/createmod/catnip/api/client/render/RenderHelper.class",
    "net/createmod/catnip/api/client/render/ShadeSeparatingSuperByteBuffer.class",
    "net/createmod/catnip/impl/neoforge/render/BakedModelBuffererImpl.class",
    "com/simibubi/create/content/schematics/client/SchematicRenderer.class",
    "com/simibubi/create/content/schematics/client/SchematicRenderer$1.class",
    "com/simibubi/create/content/schematics/client/SchematicPromptScreen.class",
)

BW_DOOR_JSONS = (
    "assets/bellsandwhistles/models/block/metro/door/fold_left.json",
    "assets/bellsandwhistles/models/block/metro/door/fold_right.json",
    "assets/bellsandwhistles/models/block/metro/door/folding_metro_door_bottom.json",
    "assets/bellsandwhistles/models/block/metro/door/folding_metro_door_top.json",
    "assets/bellsandwhistles/models/block/metro/door/sliding_metro_door_bottom.json",
    "assets/bellsandwhistles/models/block/metro/door/sliding_metro_door_top.json",
)

BW_TEX_REWRITES = {
    "bellsandwhistles:block/metro/metro_door_side": "bellsandwhistles:block/metro/door/metro_door_side",
    "bellsandwhistles:block/metro/folding_metro_door_top": "bellsandwhistles:block/metro/door/folding_metro_door_top",
    "bellsandwhistles:block/metro/folding_metro_door_bottom": "bellsandwhistles:block/metro/door/folding_metro_door_bottom",
    "bellsandwhistles:block/metro/sliding_metro_door_top": "bellsandwhistles:block/metro/door/sliding_metro_door_top",
    "bellsandwhistles:block/metro/sliding_metro_door_bottom": "bellsandwhistles:block/metro/door/sliding_metro_door_bottom",
}

RW_SMOKESTACK_JSONS = (
    "assets/railways/models/block/smokestack_woodburner_brass.json",
    "assets/railways/models/block/smokestack_woodburner_brass_cap_copper.json",
    "assets/railways/models/block/smokestack_woodburner_brass_cap_steel.json",
    "assets/railways/models/block/smokestack_woodburner_copper.json",
    "assets/railways/models/block/smokestack_woodburner_copper_cap_brass.json",
    "assets/railways/models/block/smokestack_woodburner_copper_cap_steel.json",
    "assets/railways/models/block/smokestack_woodburner_steel.json",
)

RW_OLD_PARENT = "railways:block/smokestack/block_woodburner"
RW_NEW_PARENT = "railways:block/smokestack/woodburner/double"

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21CreateSchematicsPonderPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String CSNBS_REL = "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource.class";
    static final String CSNBS_OWNER = "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource";

    static final String RH_REL = "net/createmod/catnip/api/client/render/RenderHelper.class";
    static final String RH_OWNER = "net/createmod/catnip/api/client/render/RenderHelper";

    static final String SSSBB_REL = "net/createmod/catnip/api/client/render/ShadeSeparatingSuperByteBuffer.class";
    static final String SSSBB_OWNER = "net/createmod/catnip/api/client/render/ShadeSeparatingSuperByteBuffer";

    static final String BMBI_REL = "net/createmod/catnip/impl/neoforge/render/BakedModelBuffererImpl.class";
    static final String BMBI_OWNER = "net/createmod/catnip/impl/neoforge/render/BakedModelBuffererImpl";

    static final String SR_REL = "com/simibubi/create/content/schematics/client/SchematicRenderer.class";
    static final String SR_OWNER = "com/simibubi/create/content/schematics/client/SchematicRenderer";

    static final String SR1_REL = "com/simibubi/create/content/schematics/client/SchematicRenderer$1.class";
    static final String SR1_OWNER = "com/simibubi/create/content/schematics/client/SchematicRenderer$1";

    static final String SPS_REL = "com/simibubi/create/content/schematics/client/SchematicPromptScreen.class";
    static final String SPS_OWNER = "com/simibubi/create/content/schematics/client/SchematicPromptScreen";

    static final String RT_OWNER = "net/minecraft/client/renderer/rendertype/RenderType";
    static final String RTS_OWNER = "net/minecraft/client/renderer/rendertype/RenderTypes";
    static final String TA_OWNER = "net/minecraft/client/renderer/texture/TextureAtlas";
    static final String ID_OWNER = "net/minecraft/resources/Identifier";
    static final String VC_OWNER = "com/mojang/blaze3d/vertex/VertexConsumer";
    static final String POSE_OWNER = "com/mojang/blaze3d/vertex/PoseStack";
    static final String POSE_ENTRY_OWNER = "com/mojang/blaze3d/vertex/PoseStack$Pose";
    static final String QI_OWNER = "com/mojang/blaze3d/vertex/QuadInstance";
    static final String BQ_OWNER = "net/minecraft/client/resources/model/geometry/BakedQuad";
    static final String BSM_OWNER = "net/minecraft/client/renderer/block/dispatch/BlockStateModel";
    static final String BATG_OWNER = "net/minecraft/client/renderer/block/BlockAndTintGetter";
    static final String BML_OWNER = "net/minecraft/client/renderer/block/BlockModelLighter";
    static final String CSL_OWNER = "net/minecraft/client/renderer/chunk/ChunkSectionLayer";
    static final String SSBS_OWNER = "net/createmod/catnip/api/client/render/model/ShadeSeparatedBufferSource";
    static final String TVC_OWNER = "net/createmod/catnip/impl/client/render/TransformingVertexConsumer";
    static final String TM_OWNER = "net/createmod/catnip/api/client/render/TemplateMesh";
    static final String KE_OWNER = "net/minecraft/client/input/KeyEvent";

    static final String COLLECT_PARTS_2_DESC = "(Lnet/minecraft/util/RandomSource;Ljava/util/List;)V";
    static final String COLLECT_PARTS_5_DESC =
        "(L" + BATG_OWNER + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/util/RandomSource;Ljava/util/List;)V";
    static final String PUT_BAKED_QUAD_DESC = "(L" + POSE_ENTRY_OWNER + ";L" + BQ_OWNER + ";L" + QI_OWNER + ";)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V21CreateSchematicsPonderPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("PRECOND_FAIL: invalid mode " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        int[] statuses = new int[7];
        statuses[0] = patchCreateSubmitNodeBufferSource(inDir, outDir, checkOnly);
        statuses[1] = patchRenderHelper(inDir, outDir, checkOnly);
        statuses[2] = patchShadeSeparatingSuperByteBuffer(inDir, outDir, checkOnly);
        statuses[3] = patchBakedModelBuffererImpl(inDir, outDir, checkOnly);
        statuses[4] = patchSchematicRenderer(inDir, outDir, checkOnly);
        statuses[5] = patchSchematicRenderer1(inDir, outDir, checkOnly);
        statuses[6] = patchSchematicPromptScreen(inDir, outDir, checkOnly);

        boolean allOk = true;
        for (int i = 0; i < statuses.length; i++) {
            if (statuses[i] == RC_PRECOND_FAIL) {
                System.err.println("PRECOND_FAIL: bytecode step " + i + " failed");
                System.exit(RC_PRECOND_FAIL);
            }
            if (statuses[i] != RC_OK) {
                allOk = false;
            }
        }
        if (checkOnly) {
            if (allOk) {
                System.out.println("BYTECODE_CHECK_OK: all 7 classes already patched");
                System.exit(RC_OK);
            }
            System.out.println("BYTECODE_CHECK_NEEDS_PATCH: statuses=" + Arrays.toString(statuses));
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return f;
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

    static AbstractInsnNode nextRealInsn(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static ClassNode readClass(Path p, ClassReader[] crOut) throws Exception {
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        if (crOut != null) crOut[0] = cr;
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static void writeClass(Path outDir, String rel, ClassReader cr, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dest = outDir.resolve(rel);
        Files.createDirectories(dest.getParent());
        Files.write(dest, cw.toByteArray());
    }

    static MethodNode buildResolveMovingBlockRenderType(String name) {
        // private static RenderType <name>(RenderType rt) {
        //   if (rt == RenderTypes.solidMovingBlock() || rt == RenderTypes.cutoutMovingBlock())
        //     return RenderTypes.entityCutout(TextureAtlas.LOCATION_BLOCKS);
        //   if (rt == RenderTypes.translucentMovingBlock())
        //     return RenderTypes.entityTranslucent(TextureAtlas.LOCATION_BLOCKS);
        //   return rt;
        // }
        String desc = "(L" + RT_OWNER + ";)L" + RT_OWNER + ";";
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lCutout = new LabelNode();
        LabelNode lCheckTranslucent = new LabelNode();
        LabelNode lPass = new LabelNode();
        Object[] fLocals = new Object[]{RT_OWNER};

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTS_OWNER, "solidMovingBlock", "()L" + RT_OWNER + ";", false));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lCutout));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTS_OWNER, "cutoutMovingBlock", "()L" + RT_OWNER + ";", false));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCheckTranslucent));

        il.add(lCutout);
        il.add(new FrameNode(Opcodes.F_FULL, 1, fLocals, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, TA_OWNER, "LOCATION_BLOCKS", "L" + ID_OWNER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTS_OWNER, "entityCutout", "(L" + ID_OWNER + ";)L" + RT_OWNER + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCheckTranslucent);
        il.add(new FrameNode(Opcodes.F_FULL, 1, fLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTS_OWNER, "translucentMovingBlock", "()L" + RT_OWNER + ";", false));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lPass));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, TA_OWNER, "LOCATION_BLOCKS", "L" + ID_OWNER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTS_OWNER, "entityTranslucent", "(L" + ID_OWNER + ";)L" + RT_OWNER + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lPass);
        il.add(new FrameNode(Opcodes.F_FULL, 1, fLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    // 1. CreateSubmitNodeBufferSource.getBuffer(RenderType) -> remap moving-block RenderTypes
    static int patchCreateSubmitNodeBufferSource(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(CSNBS_REL), crBox);
        String getBufDesc = "(L" + RT_OWNER + ";)L" + VC_OWNER + ";";
        String helperName = "oalgo$resolveRenderType";
        String helperDesc = "(L" + RT_OWNER + ";)L" + RT_OWNER + ";";

        MethodNode mn = findMethod(cn, "getBuffer", getBufDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: CreateSubmitNodeBufferSource.getBuffer missing");
            return RC_PRECOND_FAIL;
        }
        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        boolean callsHelper = callsMethod(mn, CSNBS_OWNER, helperName, helperDesc);
        if (hasHelper && callsHelper) return RC_OK;
        if (hasHelper != callsHelper) {
            System.err.println("PRECOND_FAIL: partial CreateSubmitNodeBufferSource patch state");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 1));
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CSNBS_OWNER, helperName, helperDesc, false));
        prefix.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.insert(prefix);

        cn.methods.add(buildResolveMovingBlockRenderType(helperName));
        writeClass(outDir, CSNBS_REL, crBox[0], cn);
        return RC_OK;
    }

    // 2. RenderHelper.convertLayerToType(ChunkSectionLayer) -> entityCutout / entityTranslucent on LOCATION_BLOCKS
    static int patchRenderHelper(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(RH_REL), crBox);
        String desc = "(L" + CSL_OWNER + ";)L" + RT_OWNER + ";";
        MethodNode mn = findMethod(cn, "convertLayerToType", desc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: RenderHelper.convertLayerToType missing");
            return RC_PRECOND_FAIL;
        }
        boolean hasOld = callsMethod(mn, RTS_OWNER, "cutoutMovingBlock", "()L" + RT_OWNER + ";")
            || callsMethod(mn, RTS_OWNER, "solidMovingBlock", "()L" + RT_OWNER + ";")
            || callsMethod(mn, RTS_OWNER, "translucentMovingBlock", "()L" + RT_OWNER + ";");
        boolean hasNew = callsMethod(mn, RTS_OWNER, "entityCutout", "(L" + ID_OWNER + ";)L" + RT_OWNER + ";")
            && callsMethod(mn, RTS_OWNER, "entityTranslucent", "(L" + ID_OWNER + ";)L" + RT_OWNER + ";");

        if (hasNew && !hasOld) return RC_OK;
        if (hasNew || !hasOld) {
            System.err.println("PRECOND_FAIL: unexpected RenderHelper.convertLayerToType state");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        // Rewrite cleanly:
        // if (layer == ChunkSectionLayer.TRANSLUCENT) return RenderTypes.entityTranslucent(TextureAtlas.LOCATION_BLOCKS);
        // return RenderTypes.entityCutout(TextureAtlas.LOCATION_BLOCKS);
        InsnList il = new InsnList();
        LabelNode lCutout = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CSL_OWNER, "TRANSLUCENT", "L" + CSL_OWNER + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCutout));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, TA_OWNER, "LOCATION_BLOCKS", "L" + ID_OWNER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTS_OWNER, "entityTranslucent", "(L" + ID_OWNER + ";)L" + RT_OWNER + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCutout);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{CSL_OWNER}, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, TA_OWNER, "LOCATION_BLOCKS", "L" + ID_OWNER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTS_OWNER, "entityCutout", "(L" + ID_OWNER + ";)L" + RT_OWNER + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        writeClass(outDir, RH_REL, crBox[0], cn);
        return RC_OK;
    }

    // 3. ShadeSeparatingSuperByteBuffer.renderInto -> reverse quad winding when modelMat.determinant() < 0
    static int patchShadeSeparatingSuperByteBuffer(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(SSSBB_REL), crBox);
        String renderDesc = "(L" + POSE_ENTRY_OWNER + ";L" + VC_OWNER + ";)V";
        String fRev = "oalgo$reverseWinding";
        String mPrep = "oalgo$prepareWinding";
        String mPrepDesc = "(Lorg/joml/Matrix4f;)V";
        String mMap = "oalgo$mapVertexIndex";
        String mMapDesc = "(II)I";

        MethodNode mn = findMethod(cn, "renderInto", renderDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: ShadeSeparatingSuperByteBuffer.renderInto missing");
            return RC_PRECOND_FAIL;
        }
        boolean hasField = findField(cn, fRev) != null;
        boolean hasPrep = findMethod(cn, mPrep, mPrepDesc) != null;
        boolean hasMap = findMethod(cn, mMap, mMapDesc) != null;
        boolean callsPrep = callsMethod(mn, SSSBB_OWNER, mPrep, mPrepDesc);
        boolean callsMap = callsMethod(mn, SSSBB_OWNER, mMap, mMapDesc);

        if (hasField && hasPrep && hasMap && callsPrep && callsMap) return RC_OK;
        if (hasField || hasPrep || hasMap || callsPrep || callsMap) {
            System.err.println("PRECOND_FAIL: partial ShadeSeparatingSuperByteBuffer patch state");
            return RC_PRECOND_FAIL;
        }

        // Locate modelMat.mul(transformsPose) POP and all 7 template.<x/y/z/color/u/v/light>(local 14) calls
        AbstractInsnNode modelMatMulPop = null;
        List<VarInsnNode> tmIndexLoads = new ArrayList<>();
        Set<String> tmMethods = Set.of("x", "y", "z", "color", "u", "v", "light");

        for (AbstractInsnNode insn : mn.instructions) {
            if (modelMatMulPop == null
                && insn instanceof MethodInsnNode mi
                && "org/joml/Matrix4f".equals(mi.owner)
                && "mul".equals(mi.name)
                && "(Lorg/joml/Matrix4fc;)Lorg/joml/Matrix4f;".equals(mi.desc)) {
                AbstractInsnNode nxt = nextRealInsn(mi);
                if (nxt != null && nxt.getOpcode() == Opcodes.POP) {
                    modelMatMulPop = nxt;
                }
            }
            if (insn instanceof MethodInsnNode mi
                && TM_OWNER.equals(mi.owner)
                && tmMethods.contains(mi.name)
                && mi.desc.startsWith("(I)")) {
                AbstractInsnNode prev = mi.getPrevious();
                while (prev != null && (prev instanceof LabelNode || prev instanceof LineNumberNode || prev instanceof FrameNode)) {
                    prev = prev.getPrevious();
                }
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 14) {
                    tmIndexLoads.add(vi);
                }
            }
        }
        if (modelMatMulPop == null || tmIndexLoads.size() != 7) {
            System.err.println("PRECOND_FAIL: ShadeSeparatingSuperByteBuffer.renderInto pattern mismatch (mulPop="
                + (modelMatMulPop != null) + ", tmLoads=" + tmIndexLoads.size() + ")");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        // Add private boolean oalgo$reverseWinding
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, fRev, "Z", null, null));

        // After modelMat.mul(...); POP -> this.oalgo$prepareWinding(modelMat)
        InsnList prepCall = new InsnList();
        prepCall.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prepCall.add(new VarInsnNode(Opcodes.ALOAD, 3));
        prepCall.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SSSBB_OWNER, mPrep, mPrepDesc, false));
        mn.instructions.insert(modelMatMulPop, prepCall);

        // Replace each `iload 14` feeding template.<attr>(I) with `aload 0; iload 14; iload 13; invokespecial oalgo$mapVertexIndex(II)I`
        for (VarInsnNode vi : tmIndexLoads) {
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 14));
            repl.add(new VarInsnNode(Opcodes.ILOAD, 13));
            repl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SSSBB_OWNER, mMap, mMapDesc, false));
            mn.instructions.insertBefore(vi, repl);
            mn.instructions.remove(vi);
        }

        // private void oalgo$prepareWinding(Matrix4f mat) { this.oalgo$reverseWinding = mat.determinant() < 0.0f; }
        MethodNode mnPrep = new MethodNode(Opcodes.ACC_PRIVATE, mPrep, mPrepDesc, null, null);
        LabelNode lFalse = new LabelNode();
        LabelNode lStore = new LabelNode();
        Object[] fPrep = new Object[]{SSSBB_OWNER, "org/joml/Matrix4f"};
        mnPrep.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mnPrep.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mnPrep.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "determinant", "()F", false));
        mnPrep.instructions.add(new InsnNode(Opcodes.FCONST_0));
        mnPrep.instructions.add(new InsnNode(Opcodes.FCMPL));
        mnPrep.instructions.add(new JumpInsnNode(Opcodes.IFGE, lFalse));
        mnPrep.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mnPrep.instructions.add(new JumpInsnNode(Opcodes.GOTO, lStore));
        mnPrep.instructions.add(lFalse);
        mnPrep.instructions.add(new FrameNode(Opcodes.F_FULL, 2, fPrep, 1, new Object[]{SSSBB_OWNER}));
        mnPrep.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mnPrep.instructions.add(lStore);
        mnPrep.instructions.add(new FrameNode(Opcodes.F_FULL, 2, fPrep, 2, new Object[]{SSSBB_OWNER, Opcodes.INTEGER}));
        mnPrep.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, SSSBB_OWNER, fRev, "Z"));
        mnPrep.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mnPrep);

        // private int oalgo$mapVertexIndex(int i, int count) {
        //   if (this.oalgo$reverseWinding && (count & 3) == 0) {
        //     int lane = i & 3;
        //     if (lane != 0) return (i & ~3) + (4 - lane);
        //   }
        //   return i;
        // }
        MethodNode mnMap = new MethodNode(Opcodes.ACC_PRIVATE, mMap, mMapDesc, null, null);
        LabelNode lRet = new LabelNode();
        Object[] fMap = new Object[]{SSSBB_OWNER, Opcodes.INTEGER, Opcodes.INTEGER};
        mnMap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mnMap.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SSSBB_OWNER, fRev, "Z"));
        mnMap.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        mnMap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mnMap.instructions.add(new InsnNode(Opcodes.ICONST_3));
        mnMap.instructions.add(new InsnNode(Opcodes.IAND));
        mnMap.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        mnMap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mnMap.instructions.add(new InsnNode(Opcodes.ICONST_3));
        mnMap.instructions.add(new InsnNode(Opcodes.IAND));
        mnMap.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        mnMap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mnMap.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        mnMap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mnMap.instructions.add(new IntInsnNode(Opcodes.BIPUSH, -4));
        mnMap.instructions.add(new InsnNode(Opcodes.IAND));
        mnMap.instructions.add(new InsnNode(Opcodes.ICONST_4));
        mnMap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mnMap.instructions.add(new InsnNode(Opcodes.ISUB));
        mnMap.instructions.add(new InsnNode(Opcodes.IADD));
        mnMap.instructions.add(new InsnNode(Opcodes.IRETURN));
        mnMap.instructions.add(lRet);
        mnMap.instructions.add(new FrameNode(Opcodes.F_FULL, 3, fMap, 0, new Object[0]));
        mnMap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mnMap.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mnMap);

        writeClass(outDir, SSSBB_REL, crBox[0], cn);
        return RC_OK;
    }

    // 4. BakedModelBuffererImpl: fix bufferModel, bufferBlocks, and fluid lambda$bufferBlocks$0
    static int patchBakedModelBuffererImpl(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(BMBI_REL), crBox);

        String bufModelDesc =
            "(L" + BSM_OWNER + ";Lnet/minecraft/core/BlockPos;L" + BATG_OWNER + ";Lnet/minecraft/world/level/block/state/BlockState;L" + POSE_OWNER + ";L" + SSBS_OWNER + ";)V";
        String bufBlocksDesc =
            "(Ljava/util/Iterator;L" + BATG_OWNER + ";L" + POSE_OWNER + ";ZL" + SSBS_OWNER + ";)V";
        String fluidLamDesc =
            "(L" + TVC_OWNER + ";L" + SSBS_OWNER + ";L" + POSE_OWNER + ";L" + CSL_OWNER + ";FFFL" + BQ_OWNER + ";III)V";

        MethodNode mModel = findMethod(cn, "bufferModel", bufModelDesc);
        MethodNode mBlocks = findMethod(cn, "bufferBlocks", bufBlocksDesc);
        MethodNode mFluid = findMethod(cn, "lambda$bufferBlocks$0", fluidLamDesc);
        if (mModel == null || mBlocks == null || mFluid == null) {
            System.err.println("PRECOND_FAIL: missing BakedModelBuffererImpl methods");
            return RC_PRECOND_FAIL;
        }

        boolean modelHas5 = callsMethod(mModel, BSM_OWNER, "collectParts", COLLECT_PARTS_5_DESC);
        boolean modelHas2 = callsMethod(mModel, BSM_OWNER, "collectParts", COLLECT_PARTS_2_DESC);
        boolean modelHasReset = callsMethod(mModel, BML_OWNER, "reset", "()V");

        boolean blocksHas5 = callsMethod(mBlocks, BSM_OWNER, "collectParts", COLLECT_PARTS_5_DESC);
        boolean blocksHas2 = callsMethod(mBlocks, BSM_OWNER, "collectParts", COLLECT_PARTS_2_DESC);
        boolean blocksHasReset = callsMethod(mBlocks, BML_OWNER, "reset", "()V");
        boolean blocksHasTvcPut = callsMethod(mBlocks, TVC_OWNER, "putBakedQuad", PUT_BAKED_QUAD_DESC);
        boolean fluidHasTvcPut = callsMethod(mFluid, TVC_OWNER, "putBakedQuad", PUT_BAKED_QUAD_DESC);

        if (modelHas5 && !modelHas2 && modelHasReset
            && blocksHas5 && !blocksHas2 && blocksHasReset
            && !blocksHasTvcPut && !fluidHasTvcPut) {
            return RC_OK;
        }
        if (modelHas5 || modelHasReset || blocksHas5 || blocksHasReset
            || !modelHas2 || !blocksHas2 || !blocksHasTvcPut || !fluidHasTvcPut) {
            System.err.println("PRECOND_FAIL: unexpected BakedModelBuffererImpl state");
            return RC_PRECOND_FAIL;
        }

        // Verify patterns in bufferModel:
        //   ALOAD 0; LLOAD 8; INVOKESTATIC RandomSource.create; ALOAD 11; INVOKEINTERFACE collectParts(2)
        //   NEW QuadInstance; DUP; INVOKESPECIAL QuadInstance.<init>; ASTORE 13
        VarInsnNode modelModelLoad = null;
        MethodInsnNode modelCollectCall = null;
        VarInsnNode modelQiStore = null;
        for (AbstractInsnNode insn : mModel.instructions) {
            if (insn instanceof MethodInsnNode mi
                && BSM_OWNER.equals(mi.owner)
                && "collectParts".equals(mi.name)
                && COLLECT_PARTS_2_DESC.equals(mi.desc)) {
                modelCollectCall = mi;
                // Walk backwards 3 real insns: ALOAD 11 <- INVOKESTATIC create <- LLOAD 8 <- ALOAD 0
                AbstractInsnNode p1 = prevRealInsn(mi);
                AbstractInsnNode p2 = prevRealInsn(p1);
                AbstractInsnNode p3 = prevRealInsn(p2);
                AbstractInsnNode p4 = prevRealInsn(p3);
                if (p4 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    modelModelLoad = vi;
                }
            }
            if (insn instanceof MethodInsnNode mi
                && QI_OWNER.equals(mi.owner)
                && "<init>".equals(mi.name)
                && "()V".equals(mi.desc)) {
                AbstractInsnNode nxt = nextRealInsn(mi);
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 13) {
                    modelQiStore = vi;
                }
            }
        }
        if (modelModelLoad == null || modelCollectCall == null || modelQiStore == null) {
            System.err.println("PRECOND_FAIL: BakedModelBuffererImpl.bufferModel patterns not found");
            return RC_PRECOND_FAIL;
        }

        // Verify patterns in bufferBlocks:
        //   - 3x (LDC 0.5d; DMUL) before PoseStack.translate(DDD)V
        //   - ALOAD 15; LLOAD 13; INVOKESTATIC RandomSource.create; ALOAD 17; INVOKEINTERFACE collectParts(2)
        //   - NEW QuadInstance; DUP; INVOKESPECIAL <init>; ASTORE 18
        //   - 2x (ALOAD 7; ALOAD 2; INVOKEVIRTUAL PoseStack.last; ALOAD <28|24>; ALOAD 18; INVOKEVIRTUAL TVC.putBakedQuad)
        List<AbstractInsnNode> halfDmulNodes = new ArrayList<>();
        VarInsnNode blocksModelLoad = null;
        MethodInsnNode blocksCollectCall = null;
        VarInsnNode blocksQiStore = null;
        List<VarInsnNode> tvcLoad7Nodes = new ArrayList<>();
        List<MethodInsnNode> tvcPutNodes = new ArrayList<>();

        for (AbstractInsnNode insn : mBlocks.instructions) {
            if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof Double d && d.doubleValue() == 0.5d) {
                AbstractInsnNode nxt = nextRealInsn(ldc);
                if (nxt != null && nxt.getOpcode() == Opcodes.DMUL) {
                    halfDmulNodes.add(ldc);
                    halfDmulNodes.add(nxt);
                }
            }
            if (insn instanceof MethodInsnNode mi
                && BSM_OWNER.equals(mi.owner)
                && "collectParts".equals(mi.name)
                && COLLECT_PARTS_2_DESC.equals(mi.desc)) {
                blocksCollectCall = mi;
                AbstractInsnNode p1 = prevRealInsn(mi);
                AbstractInsnNode p2 = prevRealInsn(p1);
                AbstractInsnNode p3 = prevRealInsn(p2);
                AbstractInsnNode p4 = prevRealInsn(p3);
                if (p4 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 15) {
                    blocksModelLoad = vi;
                }
            }
            if (insn instanceof MethodInsnNode mi
                && QI_OWNER.equals(mi.owner)
                && "<init>".equals(mi.name)
                && "()V".equals(mi.desc)) {
                AbstractInsnNode nxt = nextRealInsn(mi);
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 18) {
                    blocksQiStore = vi;
                }
            }
            if (insn instanceof MethodInsnNode mi
                && TVC_OWNER.equals(mi.owner)
                && "putBakedQuad".equals(mi.name)
                && PUT_BAKED_QUAD_DESC.equals(mi.desc)) {
                // Walk backwards 5 real insns: ALOAD 18 <- ALOAD 28/24 <- INVOKEVIRTUAL last <- ALOAD 2 <- ALOAD 7
                AbstractInsnNode p1 = prevRealInsn(mi);
                AbstractInsnNode p2 = prevRealInsn(p1);
                AbstractInsnNode p3 = prevRealInsn(p2);
                AbstractInsnNode p4 = prevRealInsn(p3);
                AbstractInsnNode p5 = prevRealInsn(p4);
                if (p5 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 7) {
                    tvcLoad7Nodes.add(vi);
                    tvcPutNodes.add(mi);
                }
            }
        }
        if (halfDmulNodes.size() != 6 || blocksModelLoad == null || blocksCollectCall == null
            || blocksQiStore == null || tvcPutNodes.size() != 2) {
            System.err.println("PRECOND_FAIL: BakedModelBuffererImpl.bufferBlocks patterns mismatch ("
                + "half=" + halfDmulNodes.size() + ", put=" + tvcPutNodes.size() + ")");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        // Patch bufferModel: 5-arg collectParts + lighter.reset()
        InsnList modelArgs = new InsnList();
        modelArgs.add(new VarInsnNode(Opcodes.ALOAD, 2)); // level
        modelArgs.add(new VarInsnNode(Opcodes.ALOAD, 1)); // pos
        modelArgs.add(new VarInsnNode(Opcodes.ALOAD, 3)); // state
        mModel.instructions.insert(modelModelLoad, modelArgs);
        modelCollectCall.desc = COLLECT_PARTS_5_DESC;

        InsnList modelReset = new InsnList();
        modelReset.add(new FieldInsnNode(Opcodes.GETSTATIC, BMBI_OWNER, "lighter", "L" + BML_OWNER + ";"));
        modelReset.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BML_OWNER, "reset", "()V", false));
        mModel.instructions.insert(modelQiStore, modelReset);

        // Patch bufferBlocks: remove 0.5d*3, 5-arg collectParts, lighter.reset(), direct VertexConsumer.putBakedQuad
        for (AbstractInsnNode n : halfDmulNodes) {
            mBlocks.instructions.remove(n);
        }
        InsnList blocksArgs = new InsnList();
        blocksArgs.add(new VarInsnNode(Opcodes.ALOAD, 1));  // level
        blocksArgs.add(new VarInsnNode(Opcodes.ALOAD, 11)); // pos
        blocksArgs.add(new VarInsnNode(Opcodes.ALOAD, 12)); // state
        mBlocks.instructions.insert(blocksModelLoad, blocksArgs);
        blocksCollectCall.desc = COLLECT_PARTS_5_DESC;

        InsnList blocksReset = new InsnList();
        blocksReset.add(new FieldInsnNode(Opcodes.GETSTATIC, BMBI_OWNER, "lighter", "L" + BML_OWNER + ";"));
        blocksReset.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BML_OWNER, "reset", "()V", false));
        mBlocks.instructions.insert(blocksQiStore, blocksReset);

        for (int i = 0; i < tvcPutNodes.size(); i++) {
            VarInsnNode load7 = tvcLoad7Nodes.get(i);
            MethodInsnNode putCall = tvcPutNodes.get(i);
            InsnList getBuf = new InsnList();
            getBuf.add(new VarInsnNode(Opcodes.ALOAD, 4));
            getBuf.add(new VarInsnNode(Opcodes.ALOAD, 16));
            getBuf.add(new InsnNode(Opcodes.ICONST_1));
            getBuf.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SSBS_OWNER, "getBuffer",
                "(L" + CSL_OWNER + ";Z)L" + VC_OWNER + ";", true));
            mBlocks.instructions.insertBefore(load7, getBuf);
            mBlocks.instructions.remove(load7);

            putCall.setOpcode(Opcodes.INVOKEINTERFACE);
            putCall.owner = VC_OWNER;
            putCall.itf = true;
        }

        // Patch lambda$bufferBlocks$0 (fluids): bypass TransformingVertexConsumer double-transform
        InsnList fl = new InsnList();
        fl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fl.add(new InsnNode(Opcodes.ICONST_1));
        fl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SSBS_OWNER, "getBuffer",
            "(L" + CSL_OWNER + ";Z)L" + VC_OWNER + ";", true));
        fl.add(new VarInsnNode(Opcodes.ASTORE, 11));
        fl.add(new TypeInsnNode(Opcodes.NEW, QI_OWNER));
        fl.add(new InsnNode(Opcodes.DUP));
        fl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, QI_OWNER, "<init>", "()V", false));
        fl.add(new VarInsnNode(Opcodes.ASTORE, 12));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 12));
        fl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/renderer/texture/OverlayTexture", "NO_OVERLAY", "I"));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, QI_OWNER, "setOverlayCoords", "(I)V", false));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 11));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_OWNER, "last", "()L" + POSE_ENTRY_OWNER + ";", false));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 12));
        fl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC_OWNER, "putBakedQuad", PUT_BAKED_QUAD_DESC, true));
        fl.add(new InsnNode(Opcodes.RETURN));
        mFluid.instructions = fl;
        mFluid.tryCatchBlocks.clear();
        mFluid.localVariables = null;

        writeClass(outDir, BMBI_REL, crBox[0], cn);
        return RC_OK;
    }

    static AbstractInsnNode prevRealInsn(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    // 5. SchematicRenderer.lambda$render$0 -> resolve moving-block RenderType to entityCutout / entityTranslucent
    static int patchSchematicRenderer(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(SR_REL), crBox);
        String lamDesc =
            "(L" + POSE_OWNER + ";Lnet/createmod/catnip/api/client/render/SuperRenderTypeBuffer;L" + RT_OWNER + ";Lnet/createmod/catnip/api/client/render/SuperByteBuffer;)V";
        String helperName = "oalgo$resolveRenderType";
        String helperDesc = "(L" + RT_OWNER + ";)L" + RT_OWNER + ";";

        MethodNode mn = findMethod(cn, "lambda$render$0", lamDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: SchematicRenderer.lambda$render$0 missing");
            return RC_PRECOND_FAIL;
        }
        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        boolean callsHelper = callsMethod(mn, SR_OWNER, helperName, helperDesc);
        if (hasHelper && callsHelper) return RC_OK;
        if (hasHelper != callsHelper) {
            System.err.println("PRECOND_FAIL: partial SchematicRenderer patch state");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 2));
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SR_OWNER, helperName, helperDesc, false));
        prefix.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.insert(prefix);

        cn.methods.add(buildResolveMovingBlockRenderType(helperName));
        writeClass(outDir, SR_REL, crBox[0], cn);
        return RC_OK;
    }

    // 6. SchematicRenderer$1: add getBrightness(LightLayer, BlockPos) delegating to val$renderWorld
    static int patchSchematicRenderer1(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(SR1_REL), crBox);
        String desc = "(Lnet/minecraft/world/level/LightLayer;Lnet/minecraft/core/BlockPos;)I";

        if (findField(cn, "val$renderWorld") == null) {
            System.err.println("PRECOND_FAIL: SchematicRenderer$1.val$renderWorld missing");
            return RC_PRECOND_FAIL;
        }
        if (findMethod(cn, "getBrightness", desc) != null) {
            return RC_OK;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "getBrightness", desc, null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SR1_OWNER, "val$renderWorld",
            "Lnet/createmod/catnip/api/level/wrapper/SchematicLevel;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/createmod/catnip/api/level/wrapper/SchematicLevel", "getBrightness", desc, false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mn);

        writeClass(outDir, SR1_REL, crBox[0], cn);
        return RC_OK;
    }

    // 7. SchematicPromptScreen.keyPressed(KeyEvent): key() == 40 -> isConfirmation()
    static int patchSchematicPromptScreen(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(SPS_REL), crBox);
        String desc = "(L" + KE_OWNER + ";)Z";
        MethodNode mn = findMethod(cn, "keyPressed", desc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: SchematicPromptScreen.keyPressed missing");
            return RC_PRECOND_FAIL;
        }
        boolean hasIsConf = callsMethod(mn, KE_OWNER, "isConfirmation", "()Z");
        boolean hasKey = callsMethod(mn, KE_OWNER, "key", "()I");
        if (hasIsConf && !hasKey) return RC_OK;
        if (hasIsConf || !hasKey) {
            System.err.println("PRECOND_FAIL: unexpected SchematicPromptScreen.keyPressed state");
            return RC_PRECOND_FAIL;
        }

        // Locate: INVOKEVIRTUAL KeyEvent.key()I -> BIPUSH 40 -> IF_ICMPNE target
        MethodInsnNode keyCall = null;
        IntInsnNode push40 = null;
        JumpInsnNode ifNe = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                && KE_OWNER.equals(mi.owner)
                && "key".equals(mi.name)
                && "()I".equals(mi.desc)) {
                AbstractInsnNode n1 = nextRealInsn(mi);
                AbstractInsnNode n2 = nextRealInsn(n1);
                if (n1 instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 40
                    && n2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                    keyCall = mi;
                    push40 = ii;
                    ifNe = ji;
                    break;
                }
            }
        }
        if (keyCall == null || push40 == null || ifNe == null) {
            System.err.println("PRECOND_FAIL: SchematicPromptScreen key()==40 pattern not found");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        keyCall.name = "isConfirmation";
        keyCall.desc = "()Z";
        mn.instructions.remove(push40);
        ifNe.setOpcode(Opcodes.IFEQ);

        writeClass(outDir, SPS_REL, crBox[0], cn);
        return RC_OK;
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    jh = os.environ.get("JAVA_HOME")
    if jh:
        cand = pathlib.Path(jh) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_classpath(asm_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if asm_dir:
        candidates.append(pathlib.Path(asm_dir))
    env_dir = os.environ.get("ASM_LIB_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        jars: list[str] = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            found = sorted(
                p for p in root.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if found:
                jars.append(str(found[-1]))
        if len(jars) >= 2:
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set ASM_LIB_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_and_patch_jsons(zf: zipfile.ZipFile) -> tuple[int, dict[str, bytes]]:
    """Returns (rc, replacements) where rc: 0=already patched, 1=needs patch, 2=precond fail."""
    names = set(zf.namelist())
    replacements: dict[str, bytes] = {}
    needs_patch = False

    # Verify target textures and parent exist
    required_assets = [
        "assets/bellsandwhistles/textures/block/metro/door/metro_door_side.png",
        "assets/bellsandwhistles/textures/block/metro/door/folding_metro_door_top.png",
        "assets/bellsandwhistles/textures/block/metro/door/folding_metro_door_bottom.png",
        "assets/bellsandwhistles/textures/block/metro/door/sliding_metro_door_top.png",
        "assets/bellsandwhistles/textures/block/metro/door/sliding_metro_door_bottom.png",
        "assets/railways/models/block/smokestack/woodburner/double.json",
    ]
    for req in required_assets:
        if req not in names:
            sys.stderr.write(f"PRECOND_FAIL: required target asset missing: {req}\n")
            return 2, {}

    # 1. Bells & Whistles door models
    for rel in BW_DOOR_JSONS:
        if rel not in names:
            sys.stderr.write(f"PRECOND_FAIL: missing JSON {rel}\n")
            return 2, {}
        try:
            data = json.loads(zf.read(rel).decode("utf-8"))
        except Exception as exc:
            sys.stderr.write(f"PRECOND_FAIL: invalid JSON {rel}: {exc}\n")
            return 2, {}
        textures = data.get("textures")
        if not isinstance(textures, dict):
            sys.stderr.write(f"PRECOND_FAIL: missing textures dict in {rel}\n")
            return 2, {}
        changed = False
        already_fixed = False
        for k, v in list(textures.items()):
            if v in BW_TEX_REWRITES:
                textures[k] = BW_TEX_REWRITES[v]
                changed = True
            elif v in BW_TEX_REWRITES.values():
                already_fixed = True
        if changed:
            needs_patch = True
            replacements[rel] = (json.dumps(data, indent=2) + "\n").encode("utf-8")
        elif not already_fixed:
            sys.stderr.write(f"PRECOND_FAIL: unexpected textures in {rel}: {textures}\n")
            return 2, {}

    # 2. Railways woodburner smokestack block models
    for rel in RW_SMOKESTACK_JSONS:
        if rel not in names:
            sys.stderr.write(f"PRECOND_FAIL: missing JSON {rel}\n")
            return 2, {}
        try:
            data = json.loads(zf.read(rel).decode("utf-8"))
        except Exception as exc:
            sys.stderr.write(f"PRECOND_FAIL: invalid JSON {rel}: {exc}\n")
            return 2, {}
        parent = data.get("parent")
        if parent == RW_OLD_PARENT:
            data["parent"] = RW_NEW_PARENT
            needs_patch = True
            replacements[rel] = (json.dumps(data, indent=2) + "\n").encode("utf-8")
        elif parent != RW_NEW_PARENT:
            sys.stderr.write(f"PRECOND_FAIL: unexpected parent in {rel}: {parent!r}\n")
            return 2, {}

    return (1 if needs_patch else 0), replacements


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21CreateSchematicsPonderPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Patch Create-Suite-26.4.jar for Ponder 3D, Schematics, BakedModelBuffererImpl, and broken JSONs."
    )
    ap.add_argument("jar", type=pathlib.Path, help="Path to Create-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 already patched, rc=1 needs patch, rc=2 precondition fail)")
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_create_schem_ponder_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(src_jar, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing class {rel}\n")
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))

            json_rc, json_replacements = check_and_patch_jsons(zf)
            if json_rc == 2:
                return 2

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21CreateSchematicsPonderPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode == 2:
            return 2

        if args.check:
            if proc.returncode == 0 and json_rc == 0:
                print("CHECK_OK: all 7 classes + 13 JSONs already patched")
                return 0
            print(f"CHECK_NEEDS_PATCH: bytecode_rc={proc.returncode} json_rc={json_rc}")
            return 1

        if proc.returncode != 0:
            return proc.returncode

        replacements: dict[str, bytes] = dict(json_replacements)
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            cls_cnt = sum(1 for k in replacements if k.endswith(".class"))
            js_cnt = sum(1 for k in replacements if k.endswith(".json"))
            print(
                f"PATCHED {cls_cnt} classes + {js_cnt} JSONs -> {out_jar} "
                f"({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})"
            )
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
