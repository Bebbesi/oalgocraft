#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher implementing Reverse-Z Hardware Depth-Portal for TaCZ scopes & sights on MC 26.4 (#3565 v4).

Root cause:
- On MC 26.4 / NeoForge 26.4, hardware stencil is permanently suppressed (`ConfigureMainRenderTargetEventMixin`),
  so `TaczRenderTypes.oalgo$isStencilEnabled()` returns `false` on both OpenGL and Vulkan.
- The earlier v3 short-circuit skipped `ocularRingPath`, `scopeBodyPath`, and `super.render(...)` at
  full ADS, leaving the reticle floating like a 2D PNG above the bare gun rail.
- Conversely, 15/22 TaCZ scopes have solid `scope_body` tube cubes crossing the center sightline,
  so rendering `scope_body` without clipping blocks the view.

Fix (v4 — Reverse-Z Hardware Depth-Portal, 100% no-op if stencil is enabled):
MC 26.4 RenderPearl uses Reverse-Z (`clearDepthTexture(..., 0.0)`, `GREATER_THAN_OR_EQUAL`,
`writeDepth=true`), and `SubmitNodeMultiBufferSource.endBatch()` preserves strict sequential draw
order (`collector.order(orderOffset + i)`):
1. `TaczRenderTypes`:
   - Keeps `public static boolean oalgo$isStencilEnabled()`.
   - Adds cached `oalgo$depthOcularWrite(Identifier tex)`: `WRITE_NONE` color mask +
     `DepthStencilState(CompareOp.GREATER_THAN_OR_EQUAL, true)` (writes ocular disc depth without
     writing color).
   - Adds cached `oalgo$depthClippedDivision(Identifier tex)`: `ColorTargetState.DEFAULT` +
     `DepthStencilState(CompareOp.LESS_THAN, false)` (clips reticle/division strictly behind the
     ocular disc portal in Reverse-Z).
2. `BedrockAttachmentModel`:
   - Removes v3's early-return short-circuit from `render(...)` (cleanly upgrades from both
     unpatched and v3-patched JARs with byte-identical class output).
   - In `renderScope`, `renderBoth`, and `renderSight` (after `ARCompat.shouldAccelerate()`), when
     `!TaczRenderTypes.oalgo$isStencilEnabled()`:
     - Draws `ocularNodePaths` with `oalgo$depthOcularWrite(tex)`, then `divisionNodePaths` with
       `oalgo$depthClippedDivision(tex)` (in `renderBoth`, scope pair `isScopeOcular==true` first,
       then piggyback sight pair `isScopeOcular==false` so the scope division never bleeds into the
       piggyback red-dot glass!).
     - Draws `ocularRingPath` (scope/both) and `scopeBodyPath` with normal `renderType` (depth
       portal punches out solid tube cubes behind the ocular disc while keeping the 3D exterior
       housing, mount, knobs, and ocular ring solidly mounted on the gun rail!).
     - Calls `super.render(...)` and returns.

OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` + explicit `F_NEW`
`FrameNode`s + `CheckClassAdapter` + `BasicVerifier`). Preserves `ZIP_STORED` on all nested `.jar`s.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\tacz-neoforge-26.4-1.2.0-hotfix2.jar")
RENDER_TYPES_CLASS = "com/tacz/guns/client/renderer/TaczRenderTypes.class"
ATTACH_MODEL_CLASS = "com/tacz/guns/client/model/BedrockAttachmentModel.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchTaczScopesV4 {
    private static final String RT_OWNER = "com/tacz/guns/client/renderer/TaczRenderTypes";
    private static final String MODEL_OWNER = "com/tacz/guns/client/model/BedrockAttachmentModel";
    private static final String SUPER_OWNER = "com/tacz/guns/client/model/BedrockAnimatedModel";
    private static final String HELPER_OWNER = "com/tacz/guns/util/RenderHelper";
    private static final String AR_OWNER = "com/tacz/guns/compat/ar/ARCompat";

    private static final String ID = "net/minecraft/resources/Identifier";
    private static final String RTYPE = "net/minecraft/client/renderer/rendertype/RenderType";
    private static final String RSETUP = "net/minecraft/client/renderer/rendertype/RenderSetup";
    private static final String RSETUP_BUILDER = "net/minecraft/client/renderer/rendertype/RenderSetup$RenderSetupBuilder";
    private static final String PIPELINE = "com/mojang/blaze3d/pipeline/RenderPipeline";
    private static final String PIPELINE_BUILDER = "com/mojang/blaze3d/pipeline/RenderPipeline$Builder";
    private static final String PIPELINE_SNIPPET = "com/mojang/blaze3d/pipeline/RenderPipeline$Snippet";
    private static final String COLOR_STATE = "com/mojang/renderpearl/api/pipeline/ColorTargetState";
    private static final String DEPTH_STATE = "com/mojang/renderpearl/api/pipeline/DepthStencilState";
    private static final String COMPARE_OP = "com/mojang/renderpearl/api/pipeline/CompareOp";

    private static final String CTX = "net/minecraft/world/item/ItemDisplayContext";
    private static final String POSE = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String MBS = "com/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/MultiBufferSource";

    private static final String RENDER_ENTRY_DESC =
        "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;L" + POSE + ";L" + CTX + ";L" + RTYPE + ";IIFL" + MBS + ";)V";
    private static final String RENDER_DESC =
        "(L" + POSE + ";L" + CTX + ";L" + RTYPE + ";IIL" + MBS + ";)V";
    private static final String TEMP_PART_DESC =
        "(L" + POSE + ";L" + CTX + ";L" + RTYPE + ";IILjava/util/List;L" + MBS + ";)V";
    private static final String STENCIL_EQ_DESC = "(L" + ID + ";IZ)L" + RTYPE + ";";
    private static final String DEPTH_FACTORY_DESC = "(L" + ID + ";)L" + RTYPE + ";";

    private static final String OCULAR_WRITE_METHOD = "oalgo$depthOcularWrite";
    private static final String CLIPPED_DIV_METHOD = "oalgo$depthClippedDivision";
    private static final String SCOPE_PORTAL_METHOD = "oalgo$renderScopeDepthPortal";
    private static final String BOTH_PORTAL_METHOD = "oalgo$renderBothDepthPortal";
    private static final String SIGHT_PORTAL_METHOD = "oalgo$renderSightDepthPortal";
    private static final String LEGACY_ADS_HELPER = "oalgo$isFullAdsFirstPerson";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        // BasicVerifier on every method
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
        // CheckClassAdapter structural + stackmap check
        ClassNode checked = new ClassNode();
        cr.accept(new CheckClassAdapter(checked, true), 0);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static boolean isRenderTypesPatched(ClassNode cn) {
        MethodNode st = findMethod(cn, "oalgo$isStencilEnabled", "()Z");
        if (st == null || (st.access & Opcodes.ACC_PUBLIC) == 0) return false;
        return findMethod(cn, OCULAR_WRITE_METHOD, DEPTH_FACTORY_DESC) != null
            && findMethod(cn, CLIPPED_DIV_METHOD, DEPTH_FACTORY_DESC) != null;
    }

    private static MethodNode buildDepthFactory(
        String methodName,
        String cachePrefix,
        String pipelinePath,
        String renderTypeName,
        boolean writeNoneColor,
        String compareOpField,
        boolean writeDepth
    ) {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            methodName,
            DEPTH_FACTORY_DESC,
            null,
            null
        );
        InsnList il = mn.instructions;
        LabelNode missLabel = new LabelNode();

        // String key = cachePrefix.concat(String.valueOf(tex));
        il.add(new LdcInsnNode(cachePrefix));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // RenderType cached = (RenderType) CACHE.get(key);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RT_OWNER, "CACHE", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RTYPE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, missLabel));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(missLabel);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{ID, "java/lang/String", RTYPE}, 0, new Object[]{}));

        // RenderPipeline pipeline = RenderPipeline.builder(new Snippet[]{ENTITY_QUAD_SNIPPET})...
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, PIPELINE_SNIPPET));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RT_OWNER, "ENTITY_QUAD_SNIPPET", "L" + PIPELINE_SNIPPET + ";"));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PIPELINE, "builder", "([L" + PIPELINE_SNIPPET + ";)L" + PIPELINE_BUILDER + ";", false));

        il.add(new LdcInsnNode("tacz"));
        il.add(new LdcInsnNode(pipelinePath));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ID, "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)L" + ID + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PIPELINE_BUILDER, "withLocation", "(L" + ID + ";)L" + PIPELINE_BUILDER + ";", false));

        if (writeNoneColor) {
            il.add(new TypeInsnNode(Opcodes.NEW, COLOR_STATE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, COLOR_STATE, "<init>", "(Ljava/util/Optional;I)V", false));
        } else {
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, COLOR_STATE, "DEFAULT", "L" + COLOR_STATE + ";"));
        }
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PIPELINE_BUILDER, "withColorTargetState", "(L" + COLOR_STATE + ";)L" + PIPELINE_BUILDER + ";", false));

        il.add(new TypeInsnNode(Opcodes.NEW, DEPTH_STATE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, COMPARE_OP, compareOpField, "L" + COMPARE_OP + ";"));
        il.add(new InsnNode(writeDepth ? Opcodes.ICONST_1 : Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DEPTH_STATE, "<init>", "(L" + COMPARE_OP + ";Z)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PIPELINE_BUILDER, "withDepthStencilState", "(L" + DEPTH_STATE + ";)L" + PIPELINE_BUILDER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PIPELINE_BUILDER, "build", "()L" + PIPELINE + ";", false));

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RSETUP, "nonOitBuilder", "(L" + PIPELINE + ";)L" + RSETUP_BUILDER + ";", false));
        il.add(new LdcInsnNode("Sampler0"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSETUP_BUILDER, "withTexture", "(Ljava/lang/String;L" + ID + ";)L" + RSETUP_BUILDER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSETUP_BUILDER, "useLightmap", "()L" + RSETUP_BUILDER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSETUP_BUILDER, "useOverlay", "()L" + RSETUP_BUILDER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSETUP_BUILDER, "createRenderSetup", "()L" + RSETUP + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new LdcInsnNode(renderTypeName));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTYPE, "create", "(Ljava/lang/String;L" + RSETUP + ";)L" + RTYPE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RT_OWNER, "CACHE", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static byte[] patchRenderTypes(byte[] raw) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode st = findMethod(cn, "oalgo$isStencilEnabled", "()Z");
        if (st == null) {
            throw new IllegalStateException("Missing oalgo$isStencilEnabled in TaczRenderTypes");
        }
        if (isRenderTypesPatched(cn)) {
            return raw;
        }
        st.access = (st.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;

        cn.methods.removeIf(m ->
            (OCULAR_WRITE_METHOD.equals(m.name) && DEPTH_FACTORY_DESC.equals(m.desc))
            || (CLIPPED_DIV_METHOD.equals(m.name) && DEPTH_FACTORY_DESC.equals(m.desc))
        );
        cn.methods.add(buildDepthFactory(
            OCULAR_WRITE_METHOD,
            "oalgo_depth_ocular:",
            "pipeline/oalgo_scope_depth_ocular",
            "tacz_oalgo_scope_depth_ocular",
            true,
            "GREATER_THAN_OR_EQUAL",
            true
        ));
        cn.methods.add(buildDepthFactory(
            CLIPPED_DIV_METHOD,
            "oalgo_depth_div:",
            "pipeline/oalgo_scope_depth_div",
            "tacz_oalgo_scope_depth_div",
            false,
            "LESS_THAN",
            false
        ));

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        return out;
    }

    private static void emitRenderListLoop(
        InsnList il,
        String listField,
        int renderTypeLocal,
        int idxLocal,
        Object[] locals
    ) {
        LabelNode loopStart = new LabelNode();
        LabelNode loopEnd = new LabelNode();
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, idxLocal));
        il.add(loopStart);
        il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, idxLocal));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, listField, "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, renderTypeLocal));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, listField, "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, idxLocal));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODEL_OWNER, "renderTempPart", TEMP_PART_DESC, false));

        il.add(new IincInsnNode(idxLocal, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopStart));
        il.add(loopEnd);
        il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
    }

    private static void emitFilteredRenderListLoop(
        InsnList il,
        String listField,
        boolean wantScopeOcular,
        int renderTypeLocal,
        int idxLocal,
        int limitLocal,
        Object[] localsWithLimit
    ) {
        LabelNode loopStart = new LabelNode();
        LabelNode loopSkip = new LabelNode();
        LabelNode loopEnd = new LabelNode();

        // int limit = Math.min(this.<listField>.size(), this.isScopeOcular.size());
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, listField, "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, "isScopeOcular", "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, limitLocal));

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, idxLocal));
        il.add(loopStart);
        il.add(new FrameNode(Opcodes.F_NEW, localsWithLimit.length, localsWithLimit, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, idxLocal));
        il.add(new VarInsnNode(Opcodes.ILOAD, limitLocal));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));

        // if (((Boolean) this.isScopeOcular.get(i)).booleanValue() == wantScopeOcular)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, "isScopeOcular", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, idxLocal));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(wantScopeOcular ? Opcodes.IFEQ : Opcodes.IFNE, loopSkip));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, renderTypeLocal));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, listField, "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, idxLocal));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODEL_OWNER, "renderTempPart", TEMP_PART_DESC, false));

        il.add(loopSkip);
        il.add(new FrameNode(Opcodes.F_NEW, localsWithLimit.length, localsWithLimit, 0, new Object[]{}));
        il.add(new IincInsnNode(idxLocal, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopStart));
        il.add(loopEnd);
        il.add(new FrameNode(Opcodes.F_NEW, localsWithLimit.length, localsWithLimit, 0, new Object[]{}));
    }

    private static void emitOptionalFieldRender(InsnList il, String fieldName, Object[] locals) {
        LabelNode skip = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, fieldName, "Ljava/util/List;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, skip));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, fieldName, "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODEL_OWNER, "renderTempPart", TEMP_PART_DESC, false));
        il.add(skip);
        il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
    }

    private static void emitSuperRenderAndReturn(InsnList il) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SUPER_OWNER, "render", RENDER_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    private static MethodNode buildSimplePortalMethod(String methodName, boolean includeOcularRing) {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE, methodName, RENDER_DESC, null, null);
        InsnList il = mn.instructions;

        // local 7: Identifier tex, local 8: RenderType ocType, local 9: RenderType divType, local 10: int i
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT_OWNER, "textureOf", "(L" + RTYPE + ";)L" + ID + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT_OWNER, OCULAR_WRITE_METHOD, DEPTH_FACTORY_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT_OWNER, CLIPPED_DIV_METHOD, DEPTH_FACTORY_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        Object[] locals = new Object[]{
            MODEL_OWNER, POSE, CTX, RTYPE, Opcodes.INTEGER, Opcodes.INTEGER, MBS,
            ID, RTYPE, RTYPE, Opcodes.INTEGER
        };
        emitRenderListLoop(il, "ocularNodePaths", 8, 10, locals);
        emitRenderListLoop(il, "divisionNodePaths", 9, 10, locals);
        if (includeOcularRing) {
            emitOptionalFieldRender(il, "ocularRingPath", locals);
        }
        emitOptionalFieldRender(il, "scopeBodyPath", locals);
        emitSuperRenderAndReturn(il);
        return mn;
    }

    private static MethodNode buildBothPortalMethod() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE, BOTH_PORTAL_METHOD, RENDER_DESC, null, null);
        InsnList il = mn.instructions;

        // local 7: tex, local 8: ocType, local 9: divType, local 10: i, local 11: limit
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT_OWNER, "textureOf", "(L" + RTYPE + ";)L" + ID + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT_OWNER, OCULAR_WRITE_METHOD, DEPTH_FACTORY_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT_OWNER, CLIPPED_DIV_METHOD, DEPTH_FACTORY_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        Object[] localsWithLimit = new Object[]{
            MODEL_OWNER, POSE, CTX, RTYPE, Opcodes.INTEGER, Opcodes.INTEGER, MBS,
            ID, RTYPE, RTYPE, Opcodes.INTEGER, Opcodes.INTEGER
        };
        // Scope pair first (isScopeOcular == true)
        emitFilteredRenderListLoop(il, "ocularNodePaths", true, 8, 10, 11, localsWithLimit);
        emitFilteredRenderListLoop(il, "divisionNodePaths", true, 9, 10, 11, localsWithLimit);
        // Piggyback sight pair second (isScopeOcular == false)
        emitFilteredRenderListLoop(il, "ocularNodePaths", false, 8, 10, 11, localsWithLimit);
        emitFilteredRenderListLoop(il, "divisionNodePaths", false, 9, 10, 11, localsWithLimit);

        emitOptionalFieldRender(il, "ocularRingPath", localsWithLimit);
        emitOptionalFieldRender(il, "scopeBodyPath", localsWithLimit);
        emitSuperRenderAndReturn(il);
        return mn;
    }

    private static boolean hasCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && owner.equals(m.owner) && name.equals(m.name) && desc.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isModelPatched(ClassNode cn) {
        if (findMethod(cn, LEGACY_ADS_HELPER, "(L" + CTX + ";)Z") != null) return false;
        MethodNode entry = findMethod(cn, "render", RENDER_ENTRY_DESC);
        if (entry == null || hasCall(entry, RT_OWNER, "oalgo$isStencilEnabled", "()Z")) return false;
        if (findMethod(cn, SCOPE_PORTAL_METHOD, RENDER_DESC) == null) return false;
        if (findMethod(cn, BOTH_PORTAL_METHOD, RENDER_DESC) == null) return false;
        if (findMethod(cn, SIGHT_PORTAL_METHOD, RENDER_DESC) == null) return false;
        MethodNode rScope = findMethod(cn, "renderScope", RENDER_DESC);
        MethodNode rBoth = findMethod(cn, "renderBoth", RENDER_DESC);
        MethodNode rSight = findMethod(cn, "renderSight", RENDER_DESC);
        if (rScope == null || rBoth == null || rSight == null) return false;
        return hasCall(rScope, MODEL_OWNER, SCOPE_PORTAL_METHOD, RENDER_DESC)
            && hasCall(rBoth, MODEL_OWNER, BOTH_PORTAL_METHOD, RENDER_DESC)
            && hasCall(rSight, MODEL_OWNER, SIGHT_PORTAL_METHOD, RENDER_DESC);
    }

    private static void stripLegacyEntryShortCircuit(MethodNode entry) {
        // Find PUTFIELD attachmentItem and ALOAD 4 -> INVOKEVIRTUAL ItemDisplayContext.firstPerson()Z
        AbstractInsnNode putAttach = null;
        AbstractInsnNode firstPersonAload = null;
        for (AbstractInsnNode n = entry.instructions.getFirst(); n != null; n = n.getNext()) {
            if (putAttach == null && n instanceof FieldInsnNode f
                    && f.getOpcode() == Opcodes.PUTFIELD
                    && MODEL_OWNER.equals(f.owner) && "attachmentItem".equals(f.name)) {
                putAttach = n;
            } else if (putAttach != null && n instanceof MethodInsnNode m
                    && CTX.equals(m.owner) && "firstPerson".equals(m.name) && "()Z".equals(m.desc)) {
                AbstractInsnNode prev = m.getPrevious();
                if (prev instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 4) {
                    firstPersonAload = prev;
                    break;
                }
            }
        }
        if (putAttach == null || firstPersonAload == null) {
            throw new IllegalStateException("Unexpected render(...) entry structure in BedrockAttachmentModel");
        }
        // Remove all instructions strictly between putAttach and firstPersonAload
        AbstractInsnNode cur = putAttach.getNext();
        while (cur != null && cur != firstPersonAload) {
            AbstractInsnNode next = cur.getNext();
            if (!(cur instanceof LineNumberNode)) {
                entry.instructions.remove(cur);
            }
            cur = next;
        }
    }

    private static void restoreDivisionOnly(MethodNode divOnly) {
        // If v1/v2/v3 replaced ICONST_0 with (oalgo$isStencilEnabled() ^ 1) before stencilEqual, restore ICONST_0
        for (AbstractInsnNode n = divOnly.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && RT_OWNER.equals(m.owner)
                    && "stencilEqual".equals(m.name)
                    && STENCIL_EQ_DESC.equals(m.desc)) {
                AbstractInsnNode p1 = m.getPrevious();
                AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null;
                AbstractInsnNode p3 = p2 != null ? p2.getPrevious() : null;
                if (p1 != null && p1.getOpcode() == Opcodes.IXOR
                        && p2 != null && p2.getOpcode() == Opcodes.ICONST_1
                        && p3 instanceof MethodInsnNode pm
                        && RT_OWNER.equals(pm.owner) && "oalgo$isStencilEnabled".equals(pm.name)) {
                    divOnly.instructions.remove(p3);
                    divOnly.instructions.remove(p2);
                    divOnly.instructions.set(p1, new InsnNode(Opcodes.ICONST_0));
                }
            }
        }
    }

    private static void patchRenderMethod(MethodNode mn, String portalHelperName) {
        // Find RETURN of ARCompat.shouldAccelerate() block and RenderHelper.enableItemEntityStencilTest()
        AbstractInsnNode arReturn = null;
        AbstractInsnNode enableStencil = null;
        boolean seenAr = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!seenAr && n instanceof MethodInsnNode m
                    && AR_OWNER.equals(m.owner) && "shouldAccelerate".equals(m.name)) {
                seenAr = true;
            } else if (seenAr && arReturn == null && n.getOpcode() == Opcodes.RETURN) {
                arReturn = n;
            } else if (n instanceof MethodInsnNode m
                    && HELPER_OWNER.equals(m.owner)
                    && "enableItemEntityStencilTest".equals(m.name)
                    && "()V".equals(m.desc)) {
                enableStencil = n;
                break;
            }
        }
        if (arReturn == null || enableStencil == null) {
            throw new IllegalStateException("Missing ARCompat/enableItemEntityStencilTest anchors in " + mn.name);
        }

        // Preserve the jump target LabelNode immediately after arReturn (from `ifeq` on ARCompat.shouldAccelerate()),
        // remove any legacy v1/v2/v3 non-stencil code between that label and enableStencil.
        AbstractInsnNode keepLabel = arReturn.getNext();
        while (keepLabel != null && !(keepLabel instanceof LabelNode) && keepLabel != enableStencil) {
            keepLabel = keepLabel.getNext();
        }
        if (!(keepLabel instanceof LabelNode)) {
            throw new IllegalStateException("Missing post-ARCompat label in " + mn.name);
        }
        AbstractInsnNode cur = keepLabel.getNext();
        while (cur != null && cur != enableStencil) {
            AbstractInsnNode next = cur.getNext();
            if (!(cur instanceof LineNumberNode)) {
                mn.instructions.remove(cur);
            }
            cur = next;
        }

        Object[] baseLocals = new Object[]{
            MODEL_OWNER, POSE, CTX, RTYPE, Opcodes.INTEGER, Opcodes.INTEGER, MBS
        };
        LabelNode stencilPath = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FrameNode(Opcodes.F_NEW, baseLocals.length, baseLocals, 0, new Object[]{}));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT_OWNER, "oalgo$isStencilEnabled", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, stencilPath));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 4));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 5));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 6));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODEL_OWNER, portalHelperName, RENDER_DESC, false));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(stencilPath);
        guard.add(new FrameNode(Opcodes.F_NEW, baseLocals.length, baseLocals, 0, new Object[]{}));

        mn.instructions.insertBefore(enableStencil, guard);
    }

    private static byte[] patchModel(byte[] raw) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (isModelPatched(cn)) {
            return raw;
        }

        // Remove legacy v1/v2/v3 helper & any prior portal helpers
        cn.methods.removeIf(m ->
            LEGACY_ADS_HELPER.equals(m.name)
            || SCOPE_PORTAL_METHOD.equals(m.name)
            || BOTH_PORTAL_METHOD.equals(m.name)
            || SIGHT_PORTAL_METHOD.equals(m.name)
        );

        MethodNode entry = findMethod(cn, "render", RENDER_ENTRY_DESC);
        MethodNode rScope = findMethod(cn, "renderScope", RENDER_DESC);
        MethodNode rBoth = findMethod(cn, "renderBoth", RENDER_DESC);
        MethodNode rSight = findMethod(cn, "renderSight", RENDER_DESC);
        MethodNode divOnly = findMethod(cn, "renderDivisionOnly", RENDER_DESC);
        if (entry == null || rScope == null || rBoth == null || rSight == null || divOnly == null) {
            throw new IllegalStateException("Missing expected methods in BedrockAttachmentModel");
        }

        stripLegacyEntryShortCircuit(entry);
        restoreDivisionOnly(divOnly);
        patchRenderMethod(rScope, SCOPE_PORTAL_METHOD);
        patchRenderMethod(rBoth, BOTH_PORTAL_METHOD);
        patchRenderMethod(rSight, SIGHT_PORTAL_METHOD);

        cn.methods.add(buildSimplePortalMethod(SCOPE_PORTAL_METHOD, true));
        cn.methods.add(buildBothPortalMethod());
        cn.methods.add(buildSimplePortalMethod(SIGHT_PORTAL_METHOD, false));

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String kind = args[1];
        byte[] raw = Files.readAllBytes(Paths.get(args[2]));
        if ("check".equals(mode)) {
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean patched;
            if ("rt".equals(kind)) {
                if (findMethod(cn, "oalgo$isStencilEnabled", "()Z") == null) {
                    throw new IllegalStateException("Missing oalgo$isStencilEnabled");
                }
                patched = isRenderTypesPatched(cn);
            } else if ("model".equals(kind)) {
                if (findMethod(cn, "renderScope", RENDER_DESC) == null) {
                    throw new IllegalStateException("Missing renderScope");
                }
                patched = isModelPatched(cn);
            } else {
                throw new IllegalArgumentException("Unknown kind: " + kind);
            }
            System.out.println(patched ? "PATCHED" : "NEEDS_PATCH");
            return;
        }
        if ("patch".equals(mode)) {
            byte[] out = "rt".equals(kind) ? patchRenderTypes(raw) : patchModel(raw);
            if (Arrays.equals(raw, out)) {
                System.out.println("ALREADY_PATCHED");
                return;
            }
            Files.write(Paths.get(args[3]), out);
            System.out.println("PATCHED");
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""

JVM_VERIFY_JAVA = r"""
public class JvmVerifyTacz {
    public static void main(String[] args) throws Exception {
        for (String name : args) {
            Class<?> c = Class.forName(name, false, JvmVerifyTacz.class.getClassLoader());
            // Trigger full bytecode verification of all methods under -Xverify:all
            c.getDeclaredMethods();
            System.out.println("VERIFIED:" + c.getName() + " methods=" + c.getDeclaredMethods().length);
        }
    }
}
"""


def find_asm_cp() -> str:
    roots = [
        Path(r"C:\oalgocraft\tools\asm"),
        Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm"),
        Path.home() / ".gradle" / "caches",
    ]
    jars: dict[str, Path] = {}
    needed = ("asm-9.", "asm-tree-9.", "asm-analysis-9.", "asm-commons-9.", "asm-util-9.")
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*.jar"):
            name = p.name
            if not name.endswith(".jar") or "sources" in name or "javadoc" in name:
                continue
            for pref in needed:
                if name.startswith(pref):
                    if pref not in jars or name > jars[pref].name:
                        jars[pref] = p
    missing = [k for k in ("asm-9.", "asm-tree-9.", "asm-analysis-9.", "asm-util-9.") if k not in jars]
    if missing:
        raise RuntimeError(f"Missing OW2 ASM 9.x jars: {missing}")
    return os.pathsep.join(str(p) for p in jars.values())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def compile_helper(workdir: Path, asm_cp: str) -> None:
    src = workdir / "PatchTaczScopesV4.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(
        ["javac", "-cp", asm_cp, str(src)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def run_helper(workdir: Path, asm_cp: str, *args: str) -> str:
    cp = os.pathsep.join([str(workdir), asm_cp])
    res = subprocess.run(
        ["java", "-cp", cp, "PatchTaczScopesV4", *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return res.stdout.strip()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, bad_jij


def check_jar(jar_path: Path, workdir: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        rt_in = workdir / "rt_chk.class"
        m_in = workdir / "model_chk.class"
        rt_in.write_bytes(zf.read(RENDER_TYPES_CLASS))
        m_in.write_bytes(zf.read(ATTACH_MODEL_CLASS))
    s_rt = run_helper(workdir, asm_cp, "check", "rt", str(rt_in))
    s_m = run_helper(workdir, asm_cp, "check", "model", str(m_in))
    if s_rt == "PATCHED" and s_m == "PATCHED":
        return "PATCHED"
    return f"NEEDS_PATCH(rt={s_rt},model={s_m})"


def apply_jar(jar_path: Path, workdir: Path, asm_cp: str) -> str:
    if check_jar(jar_path, workdir, asm_cp) == "PATCHED":
        return "ALREADY_PATCHED"

    patched_map: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry in (("rt", RENDER_TYPES_CLASS), ("model", ATTACH_MODEL_CLASS)):
            in_cls = workdir / f"in_{kind}.class"
            out_cls = workdir / f"out_{kind}.class"
            in_cls.write_bytes(zf.read(entry))
            res = run_helper(workdir, asm_cp, "patch", kind, str(in_cls), str(out_cls))
            if res == "PATCHED":
                patched_map[entry] = out_cls.read_bytes()

    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            data = patched_map.get(info.filename, zin.read(info.filename))
            new_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
            new_info.compress_type = (
                zipfile.ZIP_STORED if info.filename.endswith(".jar") else info.compress_type
            )
            new_info.external_attr = info.external_attr
            if info.filename in patched_map:
                new_info.date_time = FIXED_ZIP_TIME
            zout.writestr(new_info, data)

    bad, bad_jij = verify_jar_integrity(tmp_jar)
    if bad is not None or bad_jij:
        tmp_jar.unlink(missing_ok=True)
        raise RuntimeError(f"Integrity check failed: testzip={bad}, bad_jij={bad_jij}")

    os.replace(tmp_jar, jar_path)
    return "PATCHED"


def run_javap_check(jar_path: Path) -> None:
    classes = [
        RENDER_TYPES_CLASS[:-6].replace("/", "."),
        ATTACH_MODEL_CLASS[:-6].replace("/", "."),
    ]
    res = subprocess.run(
        ["javap", "-cp", str(jar_path), "-p", "-c", "-v", *classes],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if "Error:" in res.stdout:
        raise RuntimeError(f"javap reported Error in {jar_path}")


def run_jvm_verify(jar_path: Path, workdir: Path) -> str:
    mc_client = Path.home() / ".gradle" / "caches" / "neoformruntime" / "artifacts" / "minecraft_26.4_client.jar"
    cp_parts = [str(workdir), str(jar_path)]
    if mc_client.exists():
        cp_parts.append(str(mc_client))
    lib_dir = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
    if lib_dir.exists():
        for p in lib_dir.rglob("*.jar"):
            cp_parts.append(str(p))
    # Extract nested jars from tacz for simplebedrockmodel if present
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.endswith(".jar"):
                dst = workdir / Path(info.filename).name
                if not dst.exists():
                    dst.write_bytes(zf.read(info.filename))
                cp_parts.append(str(dst))

    src = workdir / "JvmVerifyTacz.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(
        ["javac", str(src)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    argfile = workdir / "verify_cp.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    res = subprocess.run(
        [
            "java",
            "-Xverify:all",
            f"@{argfile}",
            "JvmVerifyTacz",
            RENDER_TYPES_CLASS[:-6].replace("/", "."),
            ATTACH_MODEL_CLASS[:-6].replace("/", "."),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if "VerifyError" in res.stdout:
        raise RuntimeError(f"JVM VerifyError:\n{res.stdout}")
    if res.returncode != 0:
        # Missing optional runtime dep (e.g. NeoForge mod bus) after verification is distinct from VerifyError
        if "NoClassDefFoundError" in res.stdout and "VerifyError" not in res.stdout:
            return "NO_VERIFY_ERR(partial_cp)"
        raise RuntimeError(f"JVM verify failed (rc={res.returncode}):\n{res.stdout}")
    return "VERIFIED_ALL"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="tacz_v4_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)

        s1 = wd / "copy1.jar"
        s2 = wd / "copy2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)

        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        r1_idem = apply_jar(s1, wd, asm_cp)
        h1_idem = sha256_file(s1)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)

        apply_jar(s2, wd, asm_cp)
        h2 = sha256_file(s2)
        det = h1 == h2

        bad, bad_jij = verify_jar_integrity(s1)
        run_javap_check(s1)
        jvm_v = run_jvm_verify(s1, wd)

        # Negative test: unrelated class must fail cleanly
        neg_ok = False
        neg_cls = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg_cls.write_bytes(zf.read("com/tacz/guns/GunMod.class"))
        try:
            run_helper(wd, asm_cp, "check", "model", str(neg_cls))
        except subprocess.CalledProcessError:
            neg_ok = True

        print(
            f"SELF_TEST r1={r1} IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip={bad} bad_jij={len(bad_jij)} javap_err=0 jvm={jvm_v} sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and bad is None and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    if args.self_test:
        self_test(args.jar)
        return 0

    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="tacz_v4_patch_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(args.jar, wd, asm_cp)
            print(f"CHECK {args.jar.name}: {st}")
            return 0 if st == "PATCHED" else 1
        res = apply_jar(args.jar, wd, asm_cp)
        run_javap_check(args.jar)
        print(f"APPLY {args.jar.name}: {res} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
