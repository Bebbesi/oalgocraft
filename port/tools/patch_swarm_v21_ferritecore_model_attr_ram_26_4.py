#!/usr/bin/env python3
"""Deterministic ASM RAM-reduction patcher for FerriteCore 9.0.0 on MC 26.4.

Composes cleanly on top of PR #329 (OalgoOcclusionDedup + OalgoVoxelShapeArrayHash)
in ferritecore-9.0.0-neoforge.jar while preserving #329 --target ferritecore --check
(rc=0) and #328 config/ferritecore-mixin.toml (compactFastMap=true).

Three non-overlapping permanent Old-Gen heap optimizations (zero overlap with
oalgocraft-core BakedQuad/BlockStateBase$Cache/DFU mixins):

1. Client-only ModelManagerPruneMixin + OalgoModelPruner + OalgoPrunableMap
   (registered under "client" in ferritecore.oalgo.mixin.json so dedicated server
   never loads client classes):
   NeoForge 26.4 retains ModelBakery in ModelManager.modelBakery (and Mekanism's
   RobitSkinManager captures modelBakery.resolvedModels during BakingCompleted).
   - At ModelManager.apply(ReloadState) HEAD (before ClientHooks.onModelBake):
     wraps ModelBakery.resolvedModels in OalgoPrunableMap (O(1) zero-copy).
   - At ModelManager.apply(ReloadState) RETURN (after ClientHooks.onModelBake):
     clears unbakedBlockStateModels (2.13M HashMap$Nodes, 417.5K SimpleCachedUnbakedRoot,
     456K SingleVariant$Unbaked, 457K Variant + SimpleModelState -> ~135-155 MB),
     clears clientInfos, standaloneModels, pendingAnimations, clears every
     ModelDiscovery$ModelWrapper.modelBakeCache (137K ConcurrentHashMaps -> ~25-45 MB),
     and prunes OalgoPrunableMap in-place to retain only runtime dynamic-bake
     templates (FramedBlocks resource/fluid cubes, minecraft cube/block/builtin,
     and Mekanism Robit skin models -> ~100-120 MB freed across both ModelBakery
     and RobitSkinManager).

2. Common AttributeInstanceLazyMapMixin + OalgoEmptyMap (client + server):
   MC 26.4 AttributeInstance.<init> eagerly allocates an EnumMap + 2x
   Object2ObjectArrayMap for all 275K+ AttributeInstances even though >98% have
   zero modifiers. Replaces empty maps with the shared immutable OalgoEmptyMap
   singleton (safe no-op clear/remove/putAll-empty/forEach), materializing mutable
   maps lazily on first modifier write and shrinking back to OalgoEmptyMap when
   the last modifier is removed (~40-65 MB permanent heap saved on client & server).

3. Common OalgoFaceSliceDedup hooked before OalgoOcclusionDedup.deduplicateOcclusion
   in BlockStateCacheImpl.deduplicateCachePost:
   Deduplicates individual VoxelShape face-slice elements (SliceShape + SubShape)
   inside BlockStateBase.occlusionShapesByFace[0..5] via VoxelShapeHash.INSTANCE
   before #329 interns the 6-element VoxelShape[] array.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

DETERMINISTIC_DT = (2026, 4, 1, 0, 0, 0)

MIXIN_CONFIG_NAME = "ferritecore.oalgo.mixin.json"
MIXIN_CONFIG_JSON = (
    '{\n'
    '  "required": true,\n'
    '  "package": "malte0811.ferritecore.mixin.oalgo",\n'
    '  "compatibilityLevel": "JAVA_17",\n'
    '  "minVersion": "0.8",\n'
    '  "injectors": {\n'
    '    "defaultRequire": 1\n'
    '  },\n'
    '  "mixins": [\n'
    '    "AttributeInstanceLazyMapMixin"\n'
    '  ],\n'
    '  "client": [\n'
    '    "ModelManagerPruneMixin"\n'
    '  ]\n'
    '}\n'
).encode("utf-8")

MODS_TOML_ENTRY = "META-INF/neoforge.mods.toml"
MODS_TOML_SNIPPET = f'[[mixins]]\nconfig="{MIXIN_CONFIG_NAME}"\n'

PREREQ_CLASSES = (
    "malte0811/ferritecore/impl/OalgoOcclusionDedup.class",
    "malte0811/ferritecore/impl/OalgoVoxelShapeArrayHash.class",
)

MODIFIED_CLASSES = (
    "malte0811/ferritecore/impl/BlockStateCacheImpl.class",
)

ADDED_CLASSES = (
    "malte0811/ferritecore/impl/OalgoFaceSliceDedup.class",
    "malte0811/ferritecore/impl/OalgoEmptyMap.class",
    "malte0811/ferritecore/impl/OalgoPrunableMap.class",
    "malte0811/ferritecore/impl/OalgoModelPruner.class",
    "malte0811/ferritecore/mixin/oalgo/ModelManagerPruneMixin.class",
    "malte0811/ferritecore/mixin/oalgo/AttributeInstanceLazyMapMixin.class",
)

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class FerriteOalgoPatcher implements Opcodes {
    private static final String FC_IMPL = "malte0811/ferritecore/impl/BlockStateCacheImpl";
    private static final String FC_OCC_DEDUP = "malte0811/ferritecore/impl/OalgoOcclusionDedup";
    private static final String FC_FACE_DEDUP = "malte0811/ferritecore/impl/OalgoFaceSliceDedup";
    private static final String FC_VS_HASH = "malte0811/ferritecore/hash/VoxelShapeHash";
    private static final String FC_EMPTY_MAP = "malte0811/ferritecore/impl/OalgoEmptyMap";
    private static final String FC_PRUNABLE_MAP = "malte0811/ferritecore/impl/OalgoPrunableMap";
    private static final String FC_MODEL_PRUNER = "malte0811/ferritecore/impl/OalgoModelPruner";
    private static final String FC_MM_MIXIN = "malte0811/ferritecore/mixin/oalgo/ModelManagerPruneMixin";
    private static final String FC_AI_MIXIN = "malte0811/ferritecore/mixin/oalgo/AttributeInstanceLazyMapMixin";

    private static final String MC_BS_BASE = "net/minecraft/world/level/block/state/BlockBehaviour$BlockStateBase";
    private static final String MC_VOXEL_SHAPE = "net/minecraft/world/phys/shapes/VoxelShape";
    private static final String MC_SHAPES = "net/minecraft/world/phys/shapes/Shapes";
    private static final String MC_MODEL_MANAGER = "net/minecraft/client/resources/model/ModelManager";
    private static final String MC_RELOAD_STATE = "net/minecraft/client/resources/model/ModelManager$ReloadState";
    private static final String MC_ATTR_INST = "net/minecraft/world/entity/ai/attributes/AttributeInstance";
    private static final String MC_ATTR_PACKED = "net/minecraft/world/entity/ai/attributes/AttributeInstance$Packed";
    private static final String MC_ATTR_MOD = "net/minecraft/world/entity/ai/attributes/AttributeModifier";
    private static final String MC_ATTR_OP = "net/minecraft/world/entity/ai/attributes/AttributeModifier$Operation";
    private static final String MC_HOLDER = "net/minecraft/core/Holder";
    private static final String MC_ID = "net/minecraft/resources/Identifier";

    private static final String MIXIN_ANN = "Lorg/spongepowered/asm/mixin/Mixin;";
    private static final String SHADOW_ANN = "Lorg/spongepowered/asm/mixin/Shadow;";
    private static final String FINAL_ANN = "Lorg/spongepowered/asm/mixin/Final;";
    private static final String MUTABLE_ANN = "Lorg/spongepowered/asm/mixin/Mutable;";
    private static final String UNIQUE_ANN = "Lorg/spongepowered/asm/mixin/Unique;";
    private static final String INJECT_ANN = "Lorg/spongepowered/asm/mixin/injection/Inject;";
    private static final String AT_ANN = "Lorg/spongepowered/asm/mixin/injection/At;";
    private static final String AT_SHIFT = "Lorg/spongepowered/asm/mixin/injection/At$Shift;";
    private static final String CI_DESC = "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;";
    private static final String CIR_DESC = "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: FerriteOalgoPatcher <check|apply> <dir>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path dir = Path.of(args[1]);
        boolean pending = patch(dir, apply);
        if (!apply) {
            System.exit(pending ? 1 : 0);
        }
    }

    private static ClassNode readClass(Path path) throws IOException {
        ClassReader cr = new ClassReader(Files.readAllBytes(path));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path path, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.createDirectories(path.getParent());
        Files.write(path, cw.toByteArray());
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static MethodInsnNode findMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return mi;
            }
        }
        return null;
    }

    private static boolean patch(Path dir, boolean apply) throws IOException {
        Path pImpl = dir.resolve(FC_IMPL + ".class");
        Path pFace = dir.resolve(FC_FACE_DEDUP + ".class");
        Path pEmpty = dir.resolve(FC_EMPTY_MAP + ".class");
        Path pPrunable = dir.resolve(FC_PRUNABLE_MAP + ".class");
        Path pPruner = dir.resolve(FC_MODEL_PRUNER + ".class");
        Path pMmMixin = dir.resolve(FC_MM_MIXIN + ".class");
        Path pAiMixin = dir.resolve(FC_AI_MIXIN + ".class");

        ClassNode cnImpl = readClass(pImpl);
        String postDesc = "(L" + MC_BS_BASE + ";)V";
        MethodNode mPost = requireMethod(cnImpl, "deduplicateCachePost", postDesc);

        MethodInsnNode occCall = findMethodCall(mPost, FC_OCC_DEDUP, "deduplicateOcclusion", postDesc);
        if (occCall == null) {
            throw new IllegalStateException(
                    "Missing PR #329 OalgoOcclusionDedup.deduplicateOcclusion call in BlockStateCacheImpl");
        }

        boolean hookDone = findMethodCall(mPost, FC_FACE_DEDUP, "deduplicateFaceElements", postDesc) != null;
        boolean allGenerated = Files.isRegularFile(pFace)
                && Files.isRegularFile(pEmpty)
                && Files.isRegularFile(pPrunable)
                && Files.isRegularFile(pPruner)
                && Files.isRegularFile(pMmMixin)
                && Files.isRegularFile(pAiMixin);

        if (hookDone && allGenerated) {
            return false;
        }
        if (!apply) {
            return true;
        }

        if (!hookDone) {
            // Insert before `aload_0; invokestatic OalgoOcclusionDedup.deduplicateOcclusion`
            AbstractInsnNode prev = occCall.getPrevious();
            if (!(prev instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0)) {
                throw new IllegalStateException("Expected ALOAD 0 immediately before deduplicateOcclusion");
            }
            InsnList hook = new InsnList();
            hook.add(new VarInsnNode(ALOAD, 0));
            hook.add(new MethodInsnNode(INVOKESTATIC, FC_FACE_DEDUP, "deduplicateFaceElements", postDesc, false));
            mPost.instructions.insertBefore(prev, hook);
            writeClass(pImpl, cnImpl);
        }

        writeClass(pFace, buildFaceSliceDedupClass());
        writeClass(pEmpty, buildEmptyMapClass());
        writeClass(pPrunable, buildPrunableMapClass());
        writeClass(pPruner, buildModelPrunerClass());
        writeClass(pMmMixin, buildModelManagerPruneMixinClass());
        writeClass(pAiMixin, buildAttributeInstanceLazyMapMixinClass());
        return true;
    }

    // =========================================================================
    // 1. OalgoFaceSliceDedup: deduplicate individual VoxelShape elements in
    //    BlockStateBase.occlusionShapesByFace[0..5] via VoxelShapeHash.INSTANCE
    // =========================================================================
    private static ClassNode buildFaceSliceDedupClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = FC_FACE_DEDUP;
        cn.superName = "java/lang/Object";

        String mapInternal = "it/unimi/dsi/fastutil/objects/Object2ObjectOpenCustomHashMap";
        String mapDesc = "L" + mapInternal + ";";
        String vsDesc = "L" + MC_VOXEL_SHAPE + ";";
        String vsArrDesc = "[L" + MC_VOXEL_SHAPE + ";";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "CACHE_FACE_SHAPE", mapDesc, null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, "F_OCC_FACES", "Ljava/lang/reflect/Field;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, "EMPTY_FACES", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, "FULL_FACES", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, "SHAPE_EMPTY", vsDesc, null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, "SHAPE_BLOCK", vsDesc, null, null));

        // static { ... }
        // locals: 0=cls, 1=f
        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        LabelNode lTry = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lDone = new LabelNode();
        clinit.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Throwable"));

        InsnList ci = clinit.instructions;
        ci.add(new TypeInsnNode(NEW, mapInternal));
        ci.add(new InsnNode(DUP));
        ci.add(new FieldInsnNode(GETSTATIC, FC_VS_HASH, "INSTANCE", "L" + FC_VS_HASH + ";"));
        ci.add(new MethodInsnNode(
                INVOKESPECIAL, mapInternal, "<init>", "(Lit/unimi/dsi/fastutil/Hash$Strategy;)V", false));
        ci.add(new FieldInsnNode(PUTSTATIC, FC_FACE_DEDUP, "CACHE_FACE_SHAPE", mapDesc));

        ci.add(lTry);
        ci.add(new MethodInsnNode(INVOKESTATIC, MC_SHAPES, "empty", "()" + vsDesc, false));
        ci.add(new FieldInsnNode(PUTSTATIC, FC_FACE_DEDUP, "SHAPE_EMPTY", vsDesc));
        ci.add(new MethodInsnNode(INVOKESTATIC, MC_SHAPES, "block", "()" + vsDesc, false));
        ci.add(new FieldInsnNode(PUTSTATIC, FC_FACE_DEDUP, "SHAPE_BLOCK", vsDesc));

        ci.add(new LdcInsnNode(Type.getObjectType(MC_BS_BASE)));
        ci.add(new VarInsnNode(ASTORE, 0));

        // F_OCC_FACES
        ci.add(new VarInsnNode(ALOAD, 0));
        ci.add(new LdcInsnNode("occlusionShapesByFace"));
        ci.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        ci.add(new VarInsnNode(ASTORE, 1));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new InsnNode(ICONST_1));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(PUTSTATIC, FC_FACE_DEDUP, "F_OCC_FACES", "Ljava/lang/reflect/Field;"));

        // EMPTY_FACES
        ci.add(new VarInsnNode(ALOAD, 0));
        ci.add(new LdcInsnNode("EMPTY_OCCLUSION_SHAPES"));
        ci.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        ci.add(new VarInsnNode(ASTORE, 1));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new InsnNode(ICONST_1));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new InsnNode(ACONST_NULL));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ci.add(new FieldInsnNode(PUTSTATIC, FC_FACE_DEDUP, "EMPTY_FACES", "Ljava/lang/Object;"));

        // FULL_FACES
        ci.add(new VarInsnNode(ALOAD, 0));
        ci.add(new LdcInsnNode("FULL_BLOCK_OCCLUSION_SHAPES"));
        ci.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        ci.add(new VarInsnNode(ASTORE, 1));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new InsnNode(ICONST_1));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new InsnNode(ACONST_NULL));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ci.add(new FieldInsnNode(PUTSTATIC, FC_FACE_DEDUP, "FULL_FACES", "Ljava/lang/Object;"));

        ci.add(lEnd);
        ci.add(new JumpInsnNode(GOTO, lDone));

        ci.add(lCatch);
        ci.add(new FrameNode(F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        ci.add(new InsnNode(POP));

        ci.add(lDone);
        ci.add(new FrameNode(F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        ci.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // public static synchronized VoxelShape internFaceShape(VoxelShape s)
        // locals: 0=s, 1=existing
        MethodNode mIntern = new MethodNode(
                ACC_PUBLIC | ACC_STATIC | ACC_SYNCHRONIZED,
                "internFaceShape",
                "(" + vsDesc + ")" + vsDesc,
                null,
                null);
        LabelNode lNotNull = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lRetS = new LabelNode();
        InsnList mil = mIntern.instructions;
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new JumpInsnNode(IFNONNULL, lNotNull));
        mil.add(new InsnNode(ACONST_NULL));
        mil.add(new InsnNode(ARETURN));

        mil.add(lNotNull);
        mil.add(new FrameNode(F_SAME, 0, null, 0, null));
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new TypeInsnNode(INSTANCEOF, "malte0811/ferritecore/mixin/accessors/VoxelShapeAccess"));
        mil.add(new JumpInsnNode(IFEQ, lRetS));
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new FieldInsnNode(GETSTATIC, FC_FACE_DEDUP, "SHAPE_EMPTY", vsDesc));
        mil.add(new JumpInsnNode(IF_ACMPEQ, lRetS));
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new FieldInsnNode(GETSTATIC, FC_FACE_DEDUP, "SHAPE_BLOCK", vsDesc));
        mil.add(new JumpInsnNode(IF_ACMPEQ, lRetS));

        mil.add(new FieldInsnNode(GETSTATIC, FC_FACE_DEDUP, "CACHE_FACE_SHAPE", mapDesc));
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new MethodInsnNode(INVOKEVIRTUAL, mapInternal, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mil.add(new TypeInsnNode(CHECKCAST, MC_VOXEL_SHAPE));
        mil.add(new VarInsnNode(ASTORE, 1));
        mil.add(new VarInsnNode(ALOAD, 1));
        mil.add(new JumpInsnNode(IFNULL, lMiss));
        mil.add(new VarInsnNode(ALOAD, 1));
        mil.add(new InsnNode(ARETURN));

        mil.add(lMiss);
        mil.add(new FrameNode(
                F_FULL, 2, new Object[]{MC_VOXEL_SHAPE, MC_VOXEL_SHAPE}, 0, new Object[]{}));
        mil.add(new FieldInsnNode(GETSTATIC, FC_FACE_DEDUP, "CACHE_FACE_SHAPE", mapDesc));
        mil.add(new MethodInsnNode(INVOKEVIRTUAL, mapInternal, "size", "()I", false));
        mil.add(new LdcInsnNode(131072));
        mil.add(new JumpInsnNode(IF_ICMPGE, lRetS));
        mil.add(new FieldInsnNode(GETSTATIC, FC_FACE_DEDUP, "CACHE_FACE_SHAPE", mapDesc));
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new MethodInsnNode(
                INVOKEVIRTUAL, mapInternal, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mil.add(new InsnNode(POP));

        mil.add(lRetS);
        mil.add(new FrameNode(
                F_FULL, 1, new Object[]{MC_VOXEL_SHAPE}, 0, new Object[]{}));
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new InsnNode(ARETURN));
        cn.methods.add(mIntern);

        // public static void deduplicateFaceElements(BlockBehaviour$BlockStateBase state)
        // locals: 0=state, 1=raw, 2=arr, 3=i, 4=cur, 5=canon
        MethodNode mDedup = new MethodNode(
                ACC_PUBLIC | ACC_STATIC,
                "deduplicateFaceElements",
                "(L" + MC_BS_BASE + ";)V",
                null,
                null);
        LabelNode lRet = new LabelNode();
        LabelNode lDTry = new LabelNode();
        LabelNode lDEnd = new LabelNode();
        LabelNode lDCatch = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        mDedup.tryCatchBlocks.add(new TryCatchBlockNode(lDTry, lDEnd, lDCatch, "java/lang/Throwable"));

        InsnList dl = mDedup.instructions;
        dl.add(new VarInsnNode(ALOAD, 0));
        dl.add(new JumpInsnNode(IFNULL, lRet));
        dl.add(new FieldInsnNode(GETSTATIC, FC_FACE_DEDUP, "F_OCC_FACES", "Ljava/lang/reflect/Field;"));
        dl.add(new JumpInsnNode(IFNULL, lRet));

        dl.add(lDTry);
        dl.add(new FieldInsnNode(GETSTATIC, FC_FACE_DEDUP, "F_OCC_FACES", "Ljava/lang/reflect/Field;"));
        dl.add(new VarInsnNode(ALOAD, 0));
        dl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        dl.add(new VarInsnNode(ASTORE, 1));
        dl.add(new VarInsnNode(ALOAD, 1));
        dl.add(new JumpInsnNode(IFNULL, lDEnd));
        dl.add(new VarInsnNode(ALOAD, 1));
        dl.add(new FieldInsnNode(GETSTATIC, FC_FACE_DEDUP, "EMPTY_FACES", "Ljava/lang/Object;"));
        dl.add(new JumpInsnNode(IF_ACMPEQ, lDEnd));
        dl.add(new VarInsnNode(ALOAD, 1));
        dl.add(new FieldInsnNode(GETSTATIC, FC_FACE_DEDUP, "FULL_FACES", "Ljava/lang/Object;"));
        dl.add(new JumpInsnNode(IF_ACMPEQ, lDEnd));
        dl.add(new VarInsnNode(ALOAD, 1));
        dl.add(new TypeInsnNode(INSTANCEOF, vsArrDesc));
        dl.add(new JumpInsnNode(IFEQ, lDEnd));

        dl.add(new VarInsnNode(ALOAD, 1));
        dl.add(new TypeInsnNode(CHECKCAST, vsArrDesc));
        dl.add(new VarInsnNode(ASTORE, 2));
        dl.add(new InsnNode(ICONST_0));
        dl.add(new VarInsnNode(ISTORE, 3));

        dl.add(lLoop);
        dl.add(new FrameNode(
                F_FULL,
                4,
                new Object[]{MC_BS_BASE, "java/lang/Object", vsArrDesc, INTEGER},
                0,
                new Object[]{}));
        dl.add(new VarInsnNode(ILOAD, 3));
        dl.add(new VarInsnNode(ALOAD, 2));
        dl.add(new InsnNode(ARRAYLENGTH));
        dl.add(new JumpInsnNode(IF_ICMPGE, lDEnd));

        dl.add(new VarInsnNode(ALOAD, 2));
        dl.add(new VarInsnNode(ILOAD, 3));
        dl.add(new InsnNode(AALOAD));
        dl.add(new VarInsnNode(ASTORE, 4));
        dl.add(new VarInsnNode(ALOAD, 4));
        dl.add(new JumpInsnNode(IFNULL, lNext));
        dl.add(new VarInsnNode(ALOAD, 4));
        dl.add(new MethodInsnNode(INVOKESTATIC, FC_FACE_DEDUP, "internFaceShape", "(" + vsDesc + ")" + vsDesc, false));
        dl.add(new VarInsnNode(ASTORE, 5));
        dl.add(new VarInsnNode(ALOAD, 5));
        dl.add(new VarInsnNode(ALOAD, 4));
        dl.add(new JumpInsnNode(IF_ACMPEQ, lNext));
        dl.add(new VarInsnNode(ALOAD, 2));
        dl.add(new VarInsnNode(ILOAD, 3));
        dl.add(new VarInsnNode(ALOAD, 5));
        dl.add(new InsnNode(AASTORE));

        dl.add(lNext);
        dl.add(new FrameNode(
                F_FULL,
                4,
                new Object[]{MC_BS_BASE, "java/lang/Object", vsArrDesc, INTEGER},
                0,
                new Object[]{}));
        dl.add(new VarInsnNode(ILOAD, 3));
        dl.add(new InsnNode(ICONST_1));
        dl.add(new InsnNode(IADD));
        dl.add(new VarInsnNode(ISTORE, 3));
        dl.add(new JumpInsnNode(GOTO, lLoop));

        dl.add(lDEnd);
        dl.add(new FrameNode(F_FULL, 1, new Object[]{MC_BS_BASE}, 0, new Object[]{}));
        dl.add(new JumpInsnNode(GOTO, lRet));

        dl.add(lDCatch);
        dl.add(new FrameNode(F_FULL, 1, new Object[]{MC_BS_BASE}, 1, new Object[]{"java/lang/Throwable"}));
        dl.add(new InsnNode(POP));

        dl.add(lRet);
        dl.add(new FrameNode(F_FULL, 1, new Object[]{MC_BS_BASE}, 0, new Object[]{}));
        dl.add(new InsnNode(RETURN));
        cn.methods.add(mDedup);
        return cn;
    }

    // =========================================================================
    // 2. OalgoEmptyMap: shared immutable empty Map singleton with safe no-op
    //    clear(), remove(), putAll(empty), and forEach()
    // =========================================================================
    private static ClassNode buildEmptyMapClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = FC_EMPTY_MAP;
        cn.superName = "java/util/AbstractMap";

        String selfDesc = "L" + FC_EMPTY_MAP + ";";
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "INSTANCE", selfDesc, null, null));

        MethodNode ctor = new MethodNode(ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/AbstractMap", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(RETURN));
        cn.methods.add(ctor);

        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(NEW, FC_EMPTY_MAP));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, FC_EMPTY_MAP, "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, FC_EMPTY_MAP, "INSTANCE", selfDesc));
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // size() -> 0
        MethodNode mSize = new MethodNode(ACC_PUBLIC, "size", "()I", null, null);
        mSize.instructions.add(new InsnNode(ICONST_0));
        mSize.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mSize);

        // isEmpty() -> true
        MethodNode mEmpty = new MethodNode(ACC_PUBLIC, "isEmpty", "()Z", null, null);
        mEmpty.instructions.add(new InsnNode(ICONST_1));
        mEmpty.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mEmpty);

        // containsKey(Object) -> false
        MethodNode mCK = new MethodNode(ACC_PUBLIC, "containsKey", "(Ljava/lang/Object;)Z", null, null);
        mCK.instructions.add(new InsnNode(ICONST_0));
        mCK.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mCK);

        // containsValue(Object) -> false
        MethodNode mCV = new MethodNode(ACC_PUBLIC, "containsValue", "(Ljava/lang/Object;)Z", null, null);
        mCV.instructions.add(new InsnNode(ICONST_0));
        mCV.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mCV);

        // get(Object) -> null
        MethodNode mGet = new MethodNode(ACC_PUBLIC, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", null, null);
        mGet.instructions.add(new InsnNode(ACONST_NULL));
        mGet.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mGet);

        // getOrDefault(Object, Object) -> defaultValue
        MethodNode mGod = new MethodNode(
                ACC_PUBLIC, "getOrDefault", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", null, null);
        mGod.instructions.add(new VarInsnNode(ALOAD, 2));
        mGod.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mGod);

        // remove(Object) -> null (no-op)
        MethodNode mRem = new MethodNode(ACC_PUBLIC, "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", null, null);
        mRem.instructions.add(new InsnNode(ACONST_NULL));
        mRem.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mRem);

        // clear() -> no-op
        MethodNode mClr = new MethodNode(ACC_PUBLIC, "clear", "()V", null, null);
        mClr.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mClr);

        // putAll(Map m) -> if (m != null && !m.isEmpty()) throw UOE;
        MethodNode mPutAll = new MethodNode(ACC_PUBLIC, "putAll", "(Ljava/util/Map;)V", null, null);
        LabelNode lOk = new LabelNode();
        InsnList pal = mPutAll.instructions;
        pal.add(new VarInsnNode(ALOAD, 1));
        pal.add(new JumpInsnNode(IFNULL, lOk));
        pal.add(new VarInsnNode(ALOAD, 1));
        pal.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        pal.add(new JumpInsnNode(IFNE, lOk));
        pal.add(new TypeInsnNode(NEW, "java/lang/UnsupportedOperationException"));
        pal.add(new InsnNode(DUP));
        pal.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/UnsupportedOperationException", "<init>", "()V", false));
        pal.add(new InsnNode(ATHROW));
        pal.add(lOk);
        pal.add(new FrameNode(F_SAME, 0, null, 0, null));
        pal.add(new InsnNode(RETURN));
        cn.methods.add(mPutAll);

        // forEach(BiConsumer) -> no-op
        MethodNode mFe = new MethodNode(ACC_PUBLIC, "forEach", "(Ljava/util/function/BiConsumer;)V", null, null);
        mFe.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mFe);

        // keySet() -> Collections.emptySet()
        MethodNode mKs = new MethodNode(ACC_PUBLIC, "keySet", "()Ljava/util/Set;", null, null);
        mKs.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptySet", "()Ljava/util/Set;", false));
        mKs.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mKs);

        // values() -> Collections.emptyList()
        MethodNode mVals = new MethodNode(ACC_PUBLIC, "values", "()Ljava/util/Collection;", null, null);
        mVals.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        mVals.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mVals);

        // entrySet() -> Collections.emptySet()
        MethodNode mEs = new MethodNode(ACC_PUBLIC, "entrySet", "()Ljava/util/Set;", null, null);
        mEs.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptySet", "()Ljava/util/Set;", false));
        mEs.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mEs);

        // equals(Object o) -> (o instanceof Map) && ((Map) o).isEmpty()
        MethodNode mEq = new MethodNode(ACC_PUBLIC, "equals", "(Ljava/lang/Object;)Z", null, null);
        LabelNode lFalse = new LabelNode();
        InsnList eql = mEq.instructions;
        eql.add(new VarInsnNode(ALOAD, 1));
        eql.add(new TypeInsnNode(INSTANCEOF, "java/util/Map"));
        eql.add(new JumpInsnNode(IFEQ, lFalse));
        eql.add(new VarInsnNode(ALOAD, 1));
        eql.add(new TypeInsnNode(CHECKCAST, "java/util/Map"));
        eql.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        eql.add(new InsnNode(IRETURN));
        eql.add(lFalse);
        eql.add(new FrameNode(F_SAME, 0, null, 0, null));
        eql.add(new InsnNode(ICONST_0));
        eql.add(new InsnNode(IRETURN));
        cn.methods.add(mEq);

        // hashCode() -> 0
        MethodNode mHc = new MethodNode(ACC_PUBLIC, "hashCode", "()I", null, null);
        mHc.instructions.add(new InsnNode(ICONST_0));
        mHc.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mHc);

        return cn;
    }

    // =========================================================================
    // 3. OalgoPrunableMap: volatile-delegating Map so both ModelBakery and
    //    listeners capturing resolvedModels (e.g. RobitSkinManager) drop the
    //    unbaked model graph when replaceDelegate(kept) runs after apply()
    // =========================================================================
    private static ClassNode buildPrunableMapClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = FC_PRUNABLE_MAP;
        cn.superName = "java/util/AbstractMap";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_VOLATILE, "delegate", "Ljava/util/Map;", null, null));

        // public OalgoPrunableMap(Map initial)
        MethodNode ctor = new MethodNode(ACC_PUBLIC, "<init>", "(Ljava/util/Map;)V", null, null);
        LabelNode lNonNull = new LabelNode();
        InsnList cl = ctor.instructions;
        cl.add(new VarInsnNode(ALOAD, 0));
        cl.add(new MethodInsnNode(INVOKESPECIAL, "java/util/AbstractMap", "<init>", "()V", false));
        cl.add(new VarInsnNode(ALOAD, 1));
        cl.add(new JumpInsnNode(IFNONNULL, lNonNull));
        cl.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyMap", "()Ljava/util/Map;", false));
        cl.add(new VarInsnNode(ASTORE, 1));
        cl.add(lNonNull);
        cl.add(new FrameNode(
                F_FULL, 2, new Object[]{FC_PRUNABLE_MAP, "java/util/Map"}, 0, new Object[]{}));
        cl.add(new VarInsnNode(ALOAD, 0));
        cl.add(new VarInsnNode(ALOAD, 1));
        cl.add(new FieldInsnNode(PUTFIELD, FC_PRUNABLE_MAP, "delegate", "Ljava/util/Map;"));
        cl.add(new InsnNode(RETURN));
        cn.methods.add(ctor);

        // public Map getDelegate()
        MethodNode mGetD = new MethodNode(ACC_PUBLIC, "getDelegate", "()Ljava/util/Map;", null, null);
        mGetD.instructions.add(new VarInsnNode(ALOAD, 0));
        mGetD.instructions.add(new FieldInsnNode(GETFIELD, FC_PRUNABLE_MAP, "delegate", "Ljava/util/Map;"));
        mGetD.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mGetD);

        // public void replaceDelegate(Map next)
        MethodNode mRep = new MethodNode(ACC_PUBLIC, "replaceDelegate", "(Ljava/util/Map;)V", null, null);
        LabelNode lRNonNull = new LabelNode();
        InsnList rl = mRep.instructions;
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new JumpInsnNode(IFNONNULL, lRNonNull));
        rl.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyMap", "()Ljava/util/Map;", false));
        rl.add(new VarInsnNode(ASTORE, 1));
        rl.add(lRNonNull);
        rl.add(new FrameNode(F_SAME, 0, null, 0, null));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new FieldInsnNode(PUTFIELD, FC_PRUNABLE_MAP, "delegate", "Ljava/util/Map;"));
        rl.add(new InsnNode(RETURN));
        cn.methods.add(mRep);

        addDelegate0(cn, "size", "()I", IRETURN);
        addDelegate0(cn, "isEmpty", "()Z", IRETURN);
        addDelegate0(cn, "entrySet", "()Ljava/util/Set;", ARETURN);
        addDelegate0(cn, "keySet", "()Ljava/util/Set;", ARETURN);
        addDelegate0(cn, "values", "()Ljava/util/Collection;", ARETURN);
        addDelegate1(cn, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", ARETURN);
        addDelegate1(cn, "containsKey", "(Ljava/lang/Object;)Z", IRETURN);
        addDelegate1(cn, "containsValue", "(Ljava/lang/Object;)Z", IRETURN);
        addDelegate1(cn, "forEach", "(Ljava/util/function/BiConsumer;)V", RETURN);

        // getOrDefault(Object, Object)
        MethodNode mGod = new MethodNode(
                ACC_PUBLIC, "getOrDefault", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", null, null);
        mGod.instructions.add(new VarInsnNode(ALOAD, 0));
        mGod.instructions.add(new FieldInsnNode(GETFIELD, FC_PRUNABLE_MAP, "delegate", "Ljava/util/Map;"));
        mGod.instructions.add(new VarInsnNode(ALOAD, 1));
        mGod.instructions.add(new VarInsnNode(ALOAD, 2));
        mGod.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Map", "getOrDefault", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        mGod.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mGod);

        return cn;
    }

    private static void addDelegate0(ClassNode cn, String name, String desc, int retOp) {
        MethodNode mn = new MethodNode(ACC_PUBLIC, name, desc, null, null);
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, FC_PRUNABLE_MAP, "delegate", "Ljava/util/Map;"));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", name, desc, true));
        mn.instructions.add(new InsnNode(retOp));
        cn.methods.add(mn);
    }

    private static void addDelegate1(ClassNode cn, String name, String desc, int retOp) {
        MethodNode mn = new MethodNode(ACC_PUBLIC, name, desc, null, null);
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, FC_PRUNABLE_MAP, "delegate", "Ljava/util/Map;"));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", name, desc, true));
        mn.instructions.add(new InsnNode(retOp));
        cn.methods.add(mn);
    }

    // =========================================================================
    // 4. OalgoModelPruner: defensive reflection-based pruner called at
    //    ModelManager.apply HEAD & RETURN
    // =========================================================================
    private static ClassNode buildModelPrunerClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = FC_MODEL_PRUNER;
        cn.superName = "java/lang/Object";

        // private static Field findField(Class cls, String name)
        // locals: 0=cls, 1=name, 2=c, 3=f, 4=e
        MethodNode mFind = new MethodNode(
                ACC_PRIVATE | ACC_STATIC,
                "findField",
                "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;",
                null,
                null);
        LabelNode lFLoop = new LabelNode();
        LabelNode lFTry = new LabelNode();
        LabelNode lFCatch = new LabelNode();
        LabelNode lFNull = new LabelNode();
        mFind.tryCatchBlocks.add(new TryCatchBlockNode(lFTry, lFCatch, lFCatch, "java/lang/NoSuchFieldException"));

        InsnList fl = mFind.instructions;
        fl.add(new VarInsnNode(ALOAD, 0));
        fl.add(new VarInsnNode(ASTORE, 2));
        fl.add(lFLoop);
        fl.add(new FrameNode(
                F_FULL, 3, new Object[]{"java/lang/Class", "java/lang/String", "java/lang/Class"}, 0, new Object[]{}));
        fl.add(new VarInsnNode(ALOAD, 2));
        fl.add(new JumpInsnNode(IFNULL, lFNull));
        fl.add(lFTry);
        fl.add(new VarInsnNode(ALOAD, 2));
        fl.add(new VarInsnNode(ALOAD, 1));
        fl.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        fl.add(new VarInsnNode(ASTORE, 3));
        fl.add(new VarInsnNode(ALOAD, 3));
        fl.add(new InsnNode(ICONST_1));
        fl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        fl.add(new VarInsnNode(ALOAD, 3));
        fl.add(new InsnNode(ARETURN));
        fl.add(lFCatch);
        fl.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{"java/lang/Class", "java/lang/String", "java/lang/Class"},
                1,
                new Object[]{"java/lang/NoSuchFieldException"}));
        fl.add(new InsnNode(POP));
        fl.add(new VarInsnNode(ALOAD, 2));
        fl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getSuperclass", "()Ljava/lang/Class;", false));
        fl.add(new VarInsnNode(ASTORE, 2));
        fl.add(new JumpInsnNode(GOTO, lFLoop));
        fl.add(lFNull);
        fl.add(new FrameNode(
                F_FULL, 3, new Object[]{"java/lang/Class", "java/lang/String", "java/lang/Class"}, 0, new Object[]{}));
        fl.add(new InsnNode(ACONST_NULL));
        fl.add(new InsnNode(ARETURN));
        cn.methods.add(mFind);

        // private static Object getBakery(Object modelManager)
        // locals: 0=mm, 1=f, 2=val
        MethodNode mGetB = new MethodNode(
                ACC_PRIVATE | ACC_STATIC,
                "getBakery",
                "(Ljava/lang/Object;)Ljava/lang/Object;",
                null,
                null);
        LabelNode lBRetNull = new LabelNode();
        LabelNode lBTry = new LabelNode();
        LabelNode lBCatch = new LabelNode();
        LabelNode lBNotAtomic = new LabelNode();
        mGetB.tryCatchBlocks.add(new TryCatchBlockNode(lBTry, lBCatch, lBCatch, "java/lang/Throwable"));

        InsnList bl = mGetB.instructions;
        bl.add(new VarInsnNode(ALOAD, 0));
        bl.add(new JumpInsnNode(IFNULL, lBRetNull));
        bl.add(lBTry);
        bl.add(new VarInsnNode(ALOAD, 0));
        bl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        bl.add(new LdcInsnNode("modelBakery"));
        bl.add(new MethodInsnNode(
                INVOKESTATIC, FC_MODEL_PRUNER, "findField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        bl.add(new VarInsnNode(ASTORE, 1));
        bl.add(new VarInsnNode(ALOAD, 1));
        bl.add(new JumpInsnNode(IFNULL, lBRetNull));
        bl.add(new VarInsnNode(ALOAD, 1));
        bl.add(new VarInsnNode(ALOAD, 0));
        bl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        bl.add(new VarInsnNode(ASTORE, 2));
        bl.add(new VarInsnNode(ALOAD, 2));
        bl.add(new TypeInsnNode(INSTANCEOF, "java/util/concurrent/atomic/AtomicReference"));
        bl.add(new JumpInsnNode(IFEQ, lBNotAtomic));
        bl.add(new VarInsnNode(ALOAD, 2));
        bl.add(new TypeInsnNode(CHECKCAST, "java/util/concurrent/atomic/AtomicReference"));
        bl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicReference", "get", "()Ljava/lang/Object;", false));
        bl.add(new InsnNode(ARETURN));
        bl.add(lBNotAtomic);
        bl.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{"java/lang/Object", "java/lang/reflect/Field", "java/lang/Object"},
                0,
                new Object[]{}));
        bl.add(new VarInsnNode(ALOAD, 2));
        bl.add(new InsnNode(ARETURN));
        bl.add(lBCatch);
        bl.add(new FrameNode(F_FULL, 1, new Object[]{"java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
        bl.add(new InsnNode(POP));
        bl.add(lBRetNull);
        bl.add(new FrameNode(F_FULL, 1, new Object[]{"java/lang/Object"}, 0, new Object[]{}));
        bl.add(new InsnNode(ACONST_NULL));
        bl.add(new InsnNode(ARETURN));
        cn.methods.add(mGetB);

        // private static void clearFieldToStaticConst(Object obj, String fieldName, String constFieldName)
        // If constFieldName == null -> sets field to Collections.emptyMap()
        // Else reads static field constFieldName from the field's declared type and sets it.
        // locals: 0=obj, 1=fieldName, 2=constFieldName, 3=f, 4=emptyVal, 5=cf
        MethodNode mClearF = new MethodNode(
                ACC_PRIVATE | ACC_STATIC,
                "clearField",
                "(Ljava/lang/Object;Ljava/lang/String;Ljava/lang/String;)V",
                null,
                null);
        LabelNode lCTry = new LabelNode();
        LabelNode lCCatch = new LabelNode();
        LabelNode lCRet = new LabelNode();
        LabelNode lCConst = new LabelNode();
        mClearF.tryCatchBlocks.add(new TryCatchBlockNode(lCTry, lCCatch, lCCatch, "java/lang/Throwable"));

        InsnList cfl = mClearF.instructions;
        cfl.add(lCTry);
        cfl.add(new VarInsnNode(ALOAD, 0));
        cfl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        cfl.add(new VarInsnNode(ALOAD, 1));
        cfl.add(new MethodInsnNode(
                INVOKESTATIC, FC_MODEL_PRUNER, "findField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        cfl.add(new VarInsnNode(ASTORE, 3));
        cfl.add(new VarInsnNode(ALOAD, 3));
        cfl.add(new JumpInsnNode(IFNULL, lCRet));
        cfl.add(new VarInsnNode(ALOAD, 2));
        cfl.add(new JumpInsnNode(IFNONNULL, lCConst));
        // empty map
        cfl.add(new VarInsnNode(ALOAD, 3));
        cfl.add(new VarInsnNode(ALOAD, 0));
        cfl.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyMap", "()Ljava/util/Map;", false));
        cfl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
        cfl.add(new JumpInsnNode(GOTO, lCRet));

        cfl.add(lCConst);
        cfl.add(new FrameNode(
                F_FULL,
                4,
                new Object[]{"java/lang/Object", "java/lang/String", "java/lang/String", "java/lang/reflect/Field"},
                0,
                new Object[]{}));
        cfl.add(new VarInsnNode(ALOAD, 3));
        cfl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "getType", "()Ljava/lang/Class;", false));
        cfl.add(new VarInsnNode(ALOAD, 2));
        cfl.add(new MethodInsnNode(
                INVOKESTATIC, FC_MODEL_PRUNER, "findField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        cfl.add(new VarInsnNode(ASTORE, 5));
        cfl.add(new VarInsnNode(ALOAD, 5));
        cfl.add(new JumpInsnNode(IFNULL, lCRet));
        cfl.add(new VarInsnNode(ALOAD, 5));
        cfl.add(new InsnNode(ACONST_NULL));
        cfl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        cfl.add(new VarInsnNode(ASTORE, 4));
        cfl.add(new VarInsnNode(ALOAD, 4));
        cfl.add(new JumpInsnNode(IFNULL, lCRet));
        cfl.add(new VarInsnNode(ALOAD, 3));
        cfl.add(new VarInsnNode(ALOAD, 0));
        cfl.add(new VarInsnNode(ALOAD, 4));
        cfl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
        cfl.add(new JumpInsnNode(GOTO, lCRet));

        cfl.add(lCCatch);
        cfl.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{"java/lang/Object", "java/lang/String", "java/lang/String"},
                1,
                new Object[]{"java/lang/Throwable"}));
        cfl.add(new InsnNode(POP));

        cfl.add(lCRet);
        cfl.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{"java/lang/Object", "java/lang/String", "java/lang/String"},
                0,
                new Object[]{}));
        cfl.add(new InsnNode(RETURN));
        cn.methods.add(mClearF);

        // private static Set getRobitKeepSet()
        // Reads mekanism.client.model.robit.RobitSkinManager$ModelGatherer.robitModelIds if present & done
        // locals: 0=cls, 1=f, 2=futObj, 3=fut, 4=res
        MethodNode mRobit = new MethodNode(
                ACC_PRIVATE | ACC_STATIC,
                "getRobitKeepSet",
                "()Ljava/util/Set;",
                null,
                null);
        LabelNode lRTry = new LabelNode();
        LabelNode lRCatch = new LabelNode();
        LabelNode lRNull = new LabelNode();
        mRobit.tryCatchBlocks.add(new TryCatchBlockNode(lRTry, lRCatch, lRCatch, "java/lang/Throwable"));

        InsnList rbl = mRobit.instructions;
        rbl.add(lRTry);
        rbl.add(new LdcInsnNode("mekanism.client.model.robit.RobitSkinManager$ModelGatherer"));
        rbl.add(new InsnNode(ICONST_0));
        rbl.add(new LdcInsnNode(Type.getObjectType(FC_MODEL_PRUNER)));
        rbl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getClassLoader", "()Ljava/lang/ClassLoader;", false));
        rbl.add(new MethodInsnNode(
                INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;ZLjava/lang/ClassLoader;)Ljava/lang/Class;", false));
        rbl.add(new VarInsnNode(ASTORE, 0));
        rbl.add(new VarInsnNode(ALOAD, 0));
        rbl.add(new LdcInsnNode("robitModelIds"));
        rbl.add(new MethodInsnNode(
                INVOKESTATIC, FC_MODEL_PRUNER, "findField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        rbl.add(new VarInsnNode(ASTORE, 1));
        rbl.add(new VarInsnNode(ALOAD, 1));
        rbl.add(new JumpInsnNode(IFNULL, lRNull));
        rbl.add(new VarInsnNode(ALOAD, 1));
        rbl.add(new InsnNode(ACONST_NULL));
        rbl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        rbl.add(new VarInsnNode(ASTORE, 2));
        rbl.add(new VarInsnNode(ALOAD, 2));
        rbl.add(new TypeInsnNode(INSTANCEOF, "java/util/concurrent/CompletableFuture"));
        rbl.add(new JumpInsnNode(IFEQ, lRNull));
        rbl.add(new VarInsnNode(ALOAD, 2));
        rbl.add(new TypeInsnNode(CHECKCAST, "java/util/concurrent/CompletableFuture"));
        rbl.add(new VarInsnNode(ASTORE, 3));
        rbl.add(new VarInsnNode(ALOAD, 3));
        rbl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/CompletableFuture", "isDone", "()Z", false));
        rbl.add(new JumpInsnNode(IFEQ, lRNull));
        rbl.add(new VarInsnNode(ALOAD, 3));
        rbl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/CompletableFuture", "isCompletedExceptionally", "()Z", false));
        rbl.add(new JumpInsnNode(IFNE, lRNull));
        rbl.add(new VarInsnNode(ALOAD, 3));
        rbl.add(new InsnNode(ACONST_NULL));
        rbl.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/util/concurrent/CompletableFuture", "getNow", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        rbl.add(new VarInsnNode(ASTORE, 4));
        rbl.add(new VarInsnNode(ALOAD, 4));
        rbl.add(new TypeInsnNode(INSTANCEOF, "java/util/Set"));
        rbl.add(new JumpInsnNode(IFEQ, lRNull));
        rbl.add(new VarInsnNode(ALOAD, 4));
        rbl.add(new TypeInsnNode(CHECKCAST, "java/util/Set"));
        rbl.add(new InsnNode(ARETURN));

        rbl.add(lRCatch);
        rbl.add(new FrameNode(F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        rbl.add(new InsnNode(POP));

        rbl.add(lRNull);
        rbl.add(new FrameNode(F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        rbl.add(new InsnNode(ACONST_NULL));
        rbl.add(new InsnNode(ARETURN));
        cn.methods.add(mRobit);

        // public static boolean shouldKeepResolvedModel(Object id, Set extraKeep)
        // locals: 0=id, 1=extraKeep, 2=s
        MethodNode mKeep = new MethodNode(
                ACC_PUBLIC | ACC_STATIC,
                "shouldKeepResolvedModel",
                "(Ljava/lang/Object;Ljava/util/Set;)Z",
                null,
                null);
        LabelNode lKFalse = new LabelNode();
        LabelNode lKTrue = new LabelNode();
        LabelNode lKCheckStr = new LabelNode();
        InsnList kl = mKeep.instructions;
        kl.add(new VarInsnNode(ALOAD, 0));
        kl.add(new JumpInsnNode(IFNULL, lKFalse));
        kl.add(new VarInsnNode(ALOAD, 1));
        kl.add(new JumpInsnNode(IFNULL, lKCheckStr));
        kl.add(new VarInsnNode(ALOAD, 1));
        kl.add(new VarInsnNode(ALOAD, 0));
        kl.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        kl.add(new JumpInsnNode(IFNE, lKTrue));

        kl.add(lKCheckStr);
        kl.add(new FrameNode(F_SAME, 0, null, 0, null));
        kl.add(new VarInsnNode(ALOAD, 0));
        kl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "toString", "()Ljava/lang/String;", false));
        kl.add(new VarInsnNode(ASTORE, 2));

        // framedblocks:resource/
        kl.add(new VarInsnNode(ALOAD, 2));
        kl.add(new LdcInsnNode("framedblocks:resource/"));
        kl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        kl.add(new JumpInsnNode(IFNE, lKTrue));

        // minecraft:block/cube_all
        kl.add(new VarInsnNode(ALOAD, 2));
        kl.add(new LdcInsnNode("minecraft:block/cube_all"));
        kl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        kl.add(new JumpInsnNode(IFNE, lKTrue));

        // minecraft:block/cube
        kl.add(new VarInsnNode(ALOAD, 2));
        kl.add(new LdcInsnNode("minecraft:block/cube"));
        kl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        kl.add(new JumpInsnNode(IFNE, lKTrue));

        // minecraft:block/block
        kl.add(new VarInsnNode(ALOAD, 2));
        kl.add(new LdcInsnNode("minecraft:block/block"));
        kl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        kl.add(new JumpInsnNode(IFNE, lKTrue));

        // minecraft:builtin/
        kl.add(new VarInsnNode(ALOAD, 2));
        kl.add(new LdcInsnNode("minecraft:builtin/"));
        kl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        kl.add(new JumpInsnNode(IFNE, lKTrue));

        // minecraft:missingno
        kl.add(new VarInsnNode(ALOAD, 2));
        kl.add(new LdcInsnNode("minecraft:missingno"));
        kl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        kl.add(new JumpInsnNode(IFNE, lKTrue));

        // contains("robit")
        kl.add(new VarInsnNode(ALOAD, 2));
        kl.add(new LdcInsnNode("robit"));
        kl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        kl.add(new JumpInsnNode(IFNE, lKTrue));

        kl.add(lKFalse);
        kl.add(new FrameNode(F_FULL, 2, new Object[]{"java/lang/Object", "java/util/Set"}, 0, new Object[]{}));
        kl.add(new InsnNode(ICONST_0));
        kl.add(new InsnNode(IRETURN));

        kl.add(lKTrue);
        kl.add(new FrameNode(F_FULL, 2, new Object[]{"java/lang/Object", "java/util/Set"}, 0, new Object[]{}));
        kl.add(new InsnNode(ICONST_1));
        kl.add(new InsnNode(IRETURN));
        cn.methods.add(mKeep);

        // public static void beforeApply(Object modelManager)
        // Wraps bakery.resolvedModels in OalgoPrunableMap so listeners (e.g. RobitSkinManager)
        // capturing resolvedModels share the prunable reference.
        // locals: 0=mm, 1=bakery, 2=fRes, 3=cur
        MethodNode mBefore = new MethodNode(
                ACC_PUBLIC | ACC_STATIC,
                "beforeApply",
                "(Ljava/lang/Object;)V",
                null,
                null);
        LabelNode lBTry2 = new LabelNode();
        LabelNode lBCatch2 = new LabelNode();
        LabelNode lBRet = new LabelNode();
        mBefore.tryCatchBlocks.add(new TryCatchBlockNode(lBTry2, lBCatch2, lBCatch2, "java/lang/Throwable"));

        InsnList bel = mBefore.instructions;
        bel.add(lBTry2);
        bel.add(new VarInsnNode(ALOAD, 0));
        bel.add(new MethodInsnNode(INVOKESTATIC, FC_MODEL_PRUNER, "getBakery", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        bel.add(new VarInsnNode(ASTORE, 1));
        bel.add(new VarInsnNode(ALOAD, 1));
        bel.add(new JumpInsnNode(IFNULL, lBRet));
        bel.add(new VarInsnNode(ALOAD, 1));
        bel.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        bel.add(new LdcInsnNode("resolvedModels"));
        bel.add(new MethodInsnNode(
                INVOKESTATIC, FC_MODEL_PRUNER, "findField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        bel.add(new VarInsnNode(ASTORE, 2));
        bel.add(new VarInsnNode(ALOAD, 2));
        bel.add(new JumpInsnNode(IFNULL, lBRet));
        bel.add(new VarInsnNode(ALOAD, 2));
        bel.add(new VarInsnNode(ALOAD, 1));
        bel.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        bel.add(new VarInsnNode(ASTORE, 3));
        bel.add(new VarInsnNode(ALOAD, 3));
        bel.add(new TypeInsnNode(INSTANCEOF, "java/util/Map"));
        bel.add(new JumpInsnNode(IFEQ, lBRet));
        bel.add(new VarInsnNode(ALOAD, 3));
        bel.add(new TypeInsnNode(INSTANCEOF, FC_PRUNABLE_MAP));
        bel.add(new JumpInsnNode(IFNE, lBRet));
        bel.add(new VarInsnNode(ALOAD, 2));
        bel.add(new VarInsnNode(ALOAD, 1));
        bel.add(new TypeInsnNode(NEW, FC_PRUNABLE_MAP));
        bel.add(new InsnNode(DUP));
        bel.add(new VarInsnNode(ALOAD, 3));
        bel.add(new TypeInsnNode(CHECKCAST, "java/util/Map"));
        bel.add(new MethodInsnNode(INVOKESPECIAL, FC_PRUNABLE_MAP, "<init>", "(Ljava/util/Map;)V", false));
        bel.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
        bel.add(new JumpInsnNode(GOTO, lBRet));

        bel.add(lBCatch2);
        bel.add(new FrameNode(F_FULL, 1, new Object[]{"java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
        bel.add(new InsnNode(POP));

        bel.add(lBRet);
        bel.add(new FrameNode(F_FULL, 1, new Object[]{"java/lang/Object"}, 0, new Object[]{}));
        bel.add(new InsnNode(RETURN));
        cn.methods.add(mBefore);

        // public static void afterApply(Object modelManager)
        // locals:
        //  0=mm, 1=bakery, 2=fRes, 3=rawRes, 4=prunable, 5=srcMap, 6=extraKeep,
        //  7=kept, 8=fCache, 9=iter, 10=entry, 11=k, 12=v, 13=cacheVal
        MethodNode mAfter = new MethodNode(
                ACC_PUBLIC | ACC_STATIC,
                "afterApply",
                "(Ljava/lang/Object;)V",
                null,
                null);
        LabelNode lATry = new LabelNode();
        LabelNode lACatch = new LabelNode();
        LabelNode lARet = new LabelNode();
        LabelNode lNotPrunable = new LabelNode();
        LabelNode lHaveSrc = new LabelNode();
        LabelNode lALoop = new LabelNode();
        LabelNode lAEndLoop = new LabelNode();
        LabelNode lSkipCache = new LabelNode();
        LabelNode lSkipKeep = new LabelNode();
        LabelNode lSetDirect = new LabelNode();
        mAfter.tryCatchBlocks.add(new TryCatchBlockNode(lATry, lACatch, lACatch, "java/lang/Throwable"));

        InsnList al = mAfter.instructions;
        al.add(lATry);
        al.add(new VarInsnNode(ALOAD, 0));
        al.add(new MethodInsnNode(INVOKESTATIC, FC_MODEL_PRUNER, "getBakery", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        al.add(new VarInsnNode(ASTORE, 1));
        al.add(new VarInsnNode(ALOAD, 1));
        al.add(new JumpInsnNode(IFNULL, lARet));

        // Clear unbakedBlockStateModels -> emptyMap
        al.add(new VarInsnNode(ALOAD, 1));
        al.add(new LdcInsnNode("unbakedBlockStateModels"));
        al.add(new InsnNode(ACONST_NULL));
        al.add(new MethodInsnNode(
                INVOKESTATIC, FC_MODEL_PRUNER, "clearField", "(Ljava/lang/Object;Ljava/lang/String;Ljava/lang/String;)V", false));

        // Clear clientInfos -> emptyMap
        al.add(new VarInsnNode(ALOAD, 1));
        al.add(new LdcInsnNode("clientInfos"));
        al.add(new InsnNode(ACONST_NULL));
        al.add(new MethodInsnNode(
                INVOKESTATIC, FC_MODEL_PRUNER, "clearField", "(Ljava/lang/Object;Ljava/lang/String;Ljava/lang/String;)V", false));

        // Clear standaloneModels -> LoadedModels.EMPTY
        al.add(new VarInsnNode(ALOAD, 1));
        al.add(new LdcInsnNode("standaloneModels"));
        al.add(new LdcInsnNode("EMPTY"));
        al.add(new MethodInsnNode(
                INVOKESTATIC, FC_MODEL_PRUNER, "clearField", "(Ljava/lang/Object;Ljava/lang/String;Ljava/lang/String;)V", false));

        // Clear pendingAnimations -> PendingAnimations.EMPTY
        al.add(new VarInsnNode(ALOAD, 1));
        al.add(new LdcInsnNode("pendingAnimations"));
        al.add(new LdcInsnNode("EMPTY"));
        al.add(new MethodInsnNode(
                INVOKESTATIC, FC_MODEL_PRUNER, "clearField", "(Ljava/lang/Object;Ljava/lang/String;Ljava/lang/String;)V", false));

        // Now prune resolvedModels & clear every ModelWrapper.modelBakeCache
        al.add(new VarInsnNode(ALOAD, 1));
        al.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        al.add(new LdcInsnNode("resolvedModels"));
        al.add(new MethodInsnNode(
                INVOKESTATIC, FC_MODEL_PRUNER, "findField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        al.add(new VarInsnNode(ASTORE, 2));
        al.add(new VarInsnNode(ALOAD, 2));
        al.add(new JumpInsnNode(IFNULL, lARet));

        al.add(new VarInsnNode(ALOAD, 2));
        al.add(new VarInsnNode(ALOAD, 1));
        al.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        al.add(new VarInsnNode(ASTORE, 3));
        al.add(new VarInsnNode(ALOAD, 3));
        al.add(new JumpInsnNode(IFNULL, lARet));

        al.add(new InsnNode(ACONST_NULL));
        al.add(new VarInsnNode(ASTORE, 4));
        al.add(new VarInsnNode(ALOAD, 3));
        al.add(new TypeInsnNode(INSTANCEOF, FC_PRUNABLE_MAP));
        al.add(new JumpInsnNode(IFEQ, lNotPrunable));
        al.add(new VarInsnNode(ALOAD, 3));
        al.add(new TypeInsnNode(CHECKCAST, FC_PRUNABLE_MAP));
        al.add(new VarInsnNode(ASTORE, 4));
        al.add(new VarInsnNode(ALOAD, 4));
        al.add(new MethodInsnNode(INVOKEVIRTUAL, FC_PRUNABLE_MAP, "getDelegate", "()Ljava/util/Map;", false));
        al.add(new VarInsnNode(ASTORE, 5));
        al.add(new JumpInsnNode(GOTO, lHaveSrc));

        al.add(lNotPrunable);
        al.add(new FrameNode(
                F_FULL,
                5,
                new Object[]{"java/lang/Object", "java/lang/Object", "java/lang/reflect/Field", "java/lang/Object", FC_PRUNABLE_MAP},
                0,
                new Object[]{}));
        al.add(new VarInsnNode(ALOAD, 3));
        al.add(new TypeInsnNode(INSTANCEOF, "java/util/Map"));
        al.add(new JumpInsnNode(IFEQ, lARet));
        al.add(new VarInsnNode(ALOAD, 3));
        al.add(new TypeInsnNode(CHECKCAST, "java/util/Map"));
        al.add(new VarInsnNode(ASTORE, 5));

        al.add(lHaveSrc);
        al.add(new FrameNode(
                F_FULL,
                6,
                new Object[]{
                    "java/lang/Object", "java/lang/Object", "java/lang/reflect/Field",
                    "java/lang/Object", FC_PRUNABLE_MAP, "java/util/Map"
                },
                0,
                new Object[]{}));
        al.add(new VarInsnNode(ALOAD, 5));
        al.add(new JumpInsnNode(IFNULL, lARet));
        al.add(new MethodInsnNode(INVOKESTATIC, FC_MODEL_PRUNER, "getRobitKeepSet", "()Ljava/util/Set;", false));
        al.add(new VarInsnNode(ASTORE, 6));
        al.add(new TypeInsnNode(NEW, "java/util/HashMap"));
        al.add(new InsnNode(DUP));
        al.add(new IntInsnNode(BIPUSH, 64));
        al.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        al.add(new VarInsnNode(ASTORE, 7));
        al.add(new InsnNode(ACONST_NULL));
        al.add(new VarInsnNode(ASTORE, 8));
        al.add(new VarInsnNode(ALOAD, 5));
        al.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        al.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        al.add(new VarInsnNode(ASTORE, 9));

        al.add(lALoop);
        al.add(new FrameNode(
                F_FULL,
                10,
                new Object[]{
                    "java/lang/Object", "java/lang/Object", "java/lang/reflect/Field",
                    "java/lang/Object", FC_PRUNABLE_MAP, "java/util/Map",
                    "java/util/Set", "java/util/HashMap", "java/lang/reflect/Field", "java/util/Iterator"
                },
                0,
                new Object[]{}));
        al.add(new VarInsnNode(ALOAD, 9));
        al.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        al.add(new JumpInsnNode(IFEQ, lAEndLoop));
        al.add(new VarInsnNode(ALOAD, 9));
        al.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        al.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
        al.add(new VarInsnNode(ASTORE, 10));
        al.add(new VarInsnNode(ALOAD, 10));
        al.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        al.add(new VarInsnNode(ASTORE, 11));
        al.add(new VarInsnNode(ALOAD, 10));
        al.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        al.add(new VarInsnNode(ASTORE, 12));

        // Clear v.modelBakeCache if v != null
        al.add(new VarInsnNode(ALOAD, 12));
        al.add(new JumpInsnNode(IFNULL, lSkipCache));
        LabelNode lHaveFCache = new LabelNode();
        al.add(new VarInsnNode(ALOAD, 8));
        al.add(new JumpInsnNode(IFNONNULL, lHaveFCache));
        al.add(new VarInsnNode(ALOAD, 12));
        al.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        al.add(new LdcInsnNode("modelBakeCache"));
        al.add(new MethodInsnNode(
                INVOKESTATIC, FC_MODEL_PRUNER, "findField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        al.add(new VarInsnNode(ASTORE, 8));
        al.add(lHaveFCache);
        al.add(new FrameNode(
                F_FULL,
                13,
                new Object[]{
                    "java/lang/Object", "java/lang/Object", "java/lang/reflect/Field",
                    "java/lang/Object", FC_PRUNABLE_MAP, "java/util/Map",
                    "java/util/Set", "java/util/HashMap", "java/lang/reflect/Field", "java/util/Iterator",
                    "java/util/Map$Entry", "java/lang/Object", "java/lang/Object"
                },
                0,
                new Object[]{}));
        al.add(new VarInsnNode(ALOAD, 8));
        al.add(new JumpInsnNode(IFNULL, lSkipCache));
        al.add(new VarInsnNode(ALOAD, 8));
        al.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "getDeclaringClass", "()Ljava/lang/Class;", false));
        al.add(new VarInsnNode(ALOAD, 12));
        al.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        al.add(new JumpInsnNode(IFEQ, lSkipCache));
        al.add(new VarInsnNode(ALOAD, 8));
        al.add(new VarInsnNode(ALOAD, 12));
        al.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        al.add(new VarInsnNode(ASTORE, 13));
        al.add(new VarInsnNode(ALOAD, 13));
        al.add(new TypeInsnNode(INSTANCEOF, "java/util/Map"));
        al.add(new JumpInsnNode(IFEQ, lSkipCache));
        al.add(new VarInsnNode(ALOAD, 13));
        al.add(new TypeInsnNode(CHECKCAST, "java/util/Map"));
        al.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));

        al.add(lSkipCache);
        al.add(new FrameNode(
                F_FULL,
                13,
                new Object[]{
                    "java/lang/Object", "java/lang/Object", "java/lang/reflect/Field",
                    "java/lang/Object", FC_PRUNABLE_MAP, "java/util/Map",
                    "java/util/Set", "java/util/HashMap", "java/lang/reflect/Field", "java/util/Iterator",
                    "java/util/Map$Entry", "java/lang/Object", "java/lang/Object"
                },
                0,
                new Object[]{}));
        al.add(new VarInsnNode(ALOAD, 11));
        al.add(new VarInsnNode(ALOAD, 6));
        al.add(new MethodInsnNode(
                INVOKESTATIC, FC_MODEL_PRUNER, "shouldKeepResolvedModel", "(Ljava/lang/Object;Ljava/util/Set;)Z", false));
        al.add(new JumpInsnNode(IFEQ, lSkipKeep));
        al.add(new VarInsnNode(ALOAD, 7));
        al.add(new VarInsnNode(ALOAD, 11));
        al.add(new VarInsnNode(ALOAD, 12));
        al.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        al.add(new InsnNode(POP));

        al.add(lSkipKeep);
        al.add(new FrameNode(
                F_FULL,
                10,
                new Object[]{
                    "java/lang/Object", "java/lang/Object", "java/lang/reflect/Field",
                    "java/lang/Object", FC_PRUNABLE_MAP, "java/util/Map",
                    "java/util/Set", "java/util/HashMap", "java/lang/reflect/Field", "java/util/Iterator"
                },
                0,
                new Object[]{}));
        al.add(new JumpInsnNode(GOTO, lALoop));

        al.add(lAEndLoop);
        al.add(new FrameNode(
                F_FULL,
                10,
                new Object[]{
                    "java/lang/Object", "java/lang/Object", "java/lang/reflect/Field",
                    "java/lang/Object", FC_PRUNABLE_MAP, "java/util/Map",
                    "java/util/Set", "java/util/HashMap", "java/lang/reflect/Field", "java/util/Iterator"
                },
                0,
                new Object[]{}));
        al.add(new VarInsnNode(ALOAD, 4));
        al.add(new JumpInsnNode(IFNULL, lSetDirect));
        al.add(new VarInsnNode(ALOAD, 4));
        al.add(new VarInsnNode(ALOAD, 7));
        al.add(new MethodInsnNode(INVOKEVIRTUAL, FC_PRUNABLE_MAP, "replaceDelegate", "(Ljava/util/Map;)V", false));
        al.add(new JumpInsnNode(GOTO, lARet));

        al.add(lSetDirect);
        al.add(new FrameNode(
                F_FULL,
                10,
                new Object[]{
                    "java/lang/Object", "java/lang/Object", "java/lang/reflect/Field",
                    "java/lang/Object", FC_PRUNABLE_MAP, "java/util/Map",
                    "java/util/Set", "java/util/HashMap", "java/lang/reflect/Field", "java/util/Iterator"
                },
                0,
                new Object[]{}));
        al.add(new VarInsnNode(ALOAD, 2));
        al.add(new VarInsnNode(ALOAD, 1));
        al.add(new VarInsnNode(ALOAD, 7));
        al.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
        al.add(new JumpInsnNode(GOTO, lARet));

        al.add(lACatch);
        al.add(new FrameNode(F_FULL, 1, new Object[]{"java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
        al.add(new InsnNode(POP));

        al.add(lARet);
        al.add(new FrameNode(F_FULL, 1, new Object[]{"java/lang/Object"}, 0, new Object[]{}));
        al.add(new InsnNode(RETURN));
        cn.methods.add(mAfter);
        return cn;
    }

    // =========================================================================
    // 5. Client-only Mixin: ModelManagerPruneMixin
    // =========================================================================
    private static ClassNode buildModelManagerPruneMixinClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_ABSTRACT | ACC_SUPER;
        cn.name = FC_MM_MIXIN;
        cn.superName = "java/lang/Object";

        AnnotationNode mixinAnn = new AnnotationNode(MIXIN_ANN);
        mixinAnn.values = Arrays.asList("value", List.of(Type.getObjectType(MC_MODEL_MANAGER)));
        cn.invisibleAnnotations = new ArrayList<>();
        cn.invisibleAnnotations.add(mixinAnn);

        MethodNode ctor = new MethodNode(ACC_PUBLIC, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(RETURN));
        cn.methods.add(ctor);

        String applyTarget = "apply(L" + MC_RELOAD_STATE + ";)V";
        String handlerDesc = "(L" + MC_RELOAD_STATE + ";" + CI_DESC + ")V";

        MethodNode mHead = new MethodNode(ACC_PRIVATE, "oalgo$beforeApply", handlerDesc, null, null);
        mHead.visibleAnnotations = new ArrayList<>();
        mHead.visibleAnnotations.add(makeInjectAnn(List.of(applyTarget), makeAtAnn("HEAD", null, null)));
        mHead.instructions.add(new VarInsnNode(ALOAD, 0));
        mHead.instructions.add(new MethodInsnNode(INVOKESTATIC, FC_MODEL_PRUNER, "beforeApply", "(Ljava/lang/Object;)V", false));
        mHead.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mHead);

        MethodNode mRet = new MethodNode(ACC_PRIVATE, "oalgo$afterApply", handlerDesc, null, null);
        mRet.visibleAnnotations = new ArrayList<>();
        mRet.visibleAnnotations.add(makeInjectAnn(List.of(applyTarget), makeAtAnn("RETURN", null, null)));
        mRet.instructions.add(new VarInsnNode(ALOAD, 0));
        mRet.instructions.add(new MethodInsnNode(INVOKESTATIC, FC_MODEL_PRUNER, "afterApply", "(Ljava/lang/Object;)V", false));
        mRet.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mRet);

        return cn;
    }

    // =========================================================================
    // 6. Common Mixin: AttributeInstanceLazyMapMixin
    // =========================================================================
    private static ClassNode buildAttributeInstanceLazyMapMixinClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_ABSTRACT | ACC_SUPER;
        cn.name = FC_AI_MIXIN;
        cn.superName = "java/lang/Object";

        AnnotationNode mixinAnn = new AnnotationNode(MIXIN_ANN);
        mixinAnn.values = Arrays.asList("value", List.of(Type.getObjectType(MC_ATTR_INST)));
        cn.invisibleAnnotations = new ArrayList<>();
        cn.invisibleAnnotations.add(mixinAnn);

        // @Shadow @Final @Mutable private Map modifiersByOperation, modifierById, permanentModifiers;
        for (String fname : new String[]{"modifiersByOperation", "modifierById", "permanentModifiers"}) {
            FieldNode fn = new FieldNode(ACC_PRIVATE | ACC_FINAL, fname, "Ljava/util/Map;", null, null);
            fn.visibleAnnotations = new ArrayList<>();
            fn.visibleAnnotations.add(new AnnotationNode(SHADOW_ANN));
            fn.visibleAnnotations.add(new AnnotationNode(FINAL_ANN));
            fn.visibleAnnotations.add(new AnnotationNode(MUTABLE_ANN));
            cn.fields.add(fn);
        }

        MethodNode ctor = new MethodNode(ACC_PUBLIC, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(RETURN));
        cn.methods.add(ctor);

        String emptyDesc = "L" + FC_EMPTY_MAP + ";";
        String arrMapInternal = "it/unimi/dsi/fastutil/objects/Object2ObjectArrayMap";

        // @Unique private void oalgo$shrinkIfEmpty()
        MethodNode mShrink = new MethodNode(ACC_PRIVATE, "oalgo$shrinkIfEmpty", "()V", null, null);
        mShrink.visibleAnnotations = new ArrayList<>();
        mShrink.visibleAnnotations.add(new AnnotationNode(UNIQUE_ANN));
        LabelNode lNotAllEmpty = new LabelNode();
        LabelNode lShrinkDone = new LabelNode();
        InsnList sl = mShrink.instructions;
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new FieldInsnNode(GETFIELD, FC_AI_MIXIN, "modifierById", "Ljava/util/Map;"));
        sl.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        sl.add(new JumpInsnNode(IFEQ, lNotAllEmpty));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        sl.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "modifierById", "Ljava/util/Map;"));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        sl.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "permanentModifiers", "Ljava/util/Map;"));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        sl.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "modifiersByOperation", "Ljava/util/Map;"));
        sl.add(new InsnNode(RETURN));

        sl.add(lNotAllEmpty);
        sl.add(new FrameNode(F_SAME, 0, null, 0, null));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new FieldInsnNode(GETFIELD, FC_AI_MIXIN, "permanentModifiers", "Ljava/util/Map;"));
        sl.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        sl.add(new JumpInsnNode(IFEQ, lShrinkDone));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        sl.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "permanentModifiers", "Ljava/util/Map;"));

        sl.add(lShrinkDone);
        sl.add(new FrameNode(F_SAME, 0, null, 0, null));
        sl.add(new InsnNode(RETURN));
        cn.methods.add(mShrink);

        // 1. @Inject(method="<init>", at=@At("RETURN"))
        MethodNode mInit = new MethodNode(
                ACC_PRIVATE,
                "oalgo$initEmptyMaps",
                "(L" + MC_HOLDER + ";Ljava/util/function/Consumer;" + CI_DESC + ")V",
                null,
                null);
        mInit.visibleAnnotations = new ArrayList<>();
        mInit.visibleAnnotations.add(makeInjectAnn(List.of("<init>"), makeAtAnn("RETURN", null, null)));
        mInit.instructions.add(new VarInsnNode(ALOAD, 0));
        mInit.instructions.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        mInit.instructions.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "modifiersByOperation", "Ljava/util/Map;"));
        mInit.instructions.add(new VarInsnNode(ALOAD, 0));
        mInit.instructions.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        mInit.instructions.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "modifierById", "Ljava/util/Map;"));
        mInit.instructions.add(new VarInsnNode(ALOAD, 0));
        mInit.instructions.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        mInit.instructions.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "permanentModifiers", "Ljava/util/Map;"));
        mInit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mInit);

        // 2. @Inject(method="getModifiers(Operation)Map", at=@At("HEAD"))
        MethodNode mOps = new MethodNode(
                ACC_PRIVATE,
                "oalgo$ensureOpsMap",
                "(L" + MC_ATTR_OP + ";" + CIR_DESC + ")V",
                null,
                null);
        mOps.visibleAnnotations = new ArrayList<>();
        mOps.visibleAnnotations.add(makeInjectAnn(
                List.of("getModifiers(L" + MC_ATTR_OP + ";)Ljava/util/Map;"),
                makeAtAnn("HEAD", null, null)));
        LabelNode lOpsDone = new LabelNode();
        mOps.instructions.add(new VarInsnNode(ALOAD, 0));
        mOps.instructions.add(new FieldInsnNode(GETFIELD, FC_AI_MIXIN, "modifiersByOperation", "Ljava/util/Map;"));
        mOps.instructions.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        mOps.instructions.add(new JumpInsnNode(IF_ACMPNE, lOpsDone));
        mOps.instructions.add(new VarInsnNode(ALOAD, 0));
        mOps.instructions.add(new TypeInsnNode(NEW, "java/util/EnumMap"));
        mOps.instructions.add(new InsnNode(DUP));
        mOps.instructions.add(new LdcInsnNode(Type.getObjectType(MC_ATTR_OP)));
        mOps.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/EnumMap", "<init>", "(Ljava/lang/Class;)V", false));
        mOps.instructions.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "modifiersByOperation", "Ljava/util/Map;"));
        mOps.instructions.add(lOpsDone);
        mOps.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        mOps.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mOps);

        // 3. @Inject(method={"addModifier", "addOrUpdateTransientModifier"}, at=@At("HEAD"))
        MethodNode mId = new MethodNode(
                ACC_PRIVATE,
                "oalgo$ensureIdMap",
                "(L" + MC_ATTR_MOD + ";" + CI_DESC + ")V",
                null,
                null);
        mId.visibleAnnotations = new ArrayList<>();
        mId.visibleAnnotations.add(makeInjectAnn(
                List.of(
                        "addModifier(L" + MC_ATTR_MOD + ";)V",
                        "addOrUpdateTransientModifier(L" + MC_ATTR_MOD + ";)V"),
                makeAtAnn("HEAD", null, null)));
        LabelNode lIdDone = new LabelNode();
        mId.instructions.add(new VarInsnNode(ALOAD, 0));
        mId.instructions.add(new FieldInsnNode(GETFIELD, FC_AI_MIXIN, "modifierById", "Ljava/util/Map;"));
        mId.instructions.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        mId.instructions.add(new JumpInsnNode(IF_ACMPNE, lIdDone));
        mId.instructions.add(new VarInsnNode(ALOAD, 0));
        mId.instructions.add(new TypeInsnNode(NEW, arrMapInternal));
        mId.instructions.add(new InsnNode(DUP));
        mId.instructions.add(new InsnNode(ICONST_1));
        mId.instructions.add(new MethodInsnNode(INVOKESPECIAL, arrMapInternal, "<init>", "(I)V", false));
        mId.instructions.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "modifierById", "Ljava/util/Map;"));
        mId.instructions.add(lIdDone);
        mId.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        mId.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mId);

        // 4. @Inject(method={"addPermanentModifier", "addOrReplacePermanentModifier"},
        //            at=@At(value="INVOKE", target="AttributeInstance;addModifier(...)V", shift=AFTER))
        MethodNode mPerm = new MethodNode(
                ACC_PRIVATE,
                "oalgo$ensurePermMap",
                "(L" + MC_ATTR_MOD + ";" + CI_DESC + ")V",
                null,
                null);
        mPerm.visibleAnnotations = new ArrayList<>();
        mPerm.visibleAnnotations.add(makeInjectAnn(
                List.of(
                        "addPermanentModifier(L" + MC_ATTR_MOD + ";)V",
                        "addOrReplacePermanentModifier(L" + MC_ATTR_MOD + ";)V"),
                makeAtAnn("INVOKE", "L" + MC_ATTR_INST + ";addModifier(L" + MC_ATTR_MOD + ";)V", "AFTER")));
        LabelNode lPermDone = new LabelNode();
        mPerm.instructions.add(new VarInsnNode(ALOAD, 0));
        mPerm.instructions.add(new FieldInsnNode(GETFIELD, FC_AI_MIXIN, "permanentModifiers", "Ljava/util/Map;"));
        mPerm.instructions.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        mPerm.instructions.add(new JumpInsnNode(IF_ACMPNE, lPermDone));
        mPerm.instructions.add(new VarInsnNode(ALOAD, 0));
        mPerm.instructions.add(new TypeInsnNode(NEW, arrMapInternal));
        mPerm.instructions.add(new InsnNode(DUP));
        mPerm.instructions.add(new InsnNode(ICONST_1));
        mPerm.instructions.add(new MethodInsnNode(INVOKESPECIAL, arrMapInternal, "<init>", "(I)V", false));
        mPerm.instructions.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "permanentModifiers", "Ljava/util/Map;"));
        mPerm.instructions.add(lPermDone);
        mPerm.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        mPerm.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mPerm);

        // 5. @Inject(method="apply(AttributeInstance$Packed)V", at=@At("HEAD"))
        // locals: 0=this, 1=packed, 2=ci, 3=n
        MethodNode mApply = new MethodNode(
                ACC_PRIVATE,
                "oalgo$ensureMapsForApply",
                "(L" + MC_ATTR_PACKED + ";" + CI_DESC + ")V",
                null,
                null);
        mApply.visibleAnnotations = new ArrayList<>();
        mApply.visibleAnnotations.add(makeInjectAnn(
                List.of("apply(L" + MC_ATTR_PACKED + ";)V"),
                makeAtAnn("HEAD", null, null)));
        LabelNode lApplyDone = new LabelNode();
        LabelNode lApplyPerm = new LabelNode();
        InsnList apl = mApply.instructions;
        apl.add(new VarInsnNode(ALOAD, 1));
        apl.add(new MethodInsnNode(INVOKEVIRTUAL, MC_ATTR_PACKED, "modifiers", "()Ljava/util/List;", false));
        apl.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        apl.add(new VarInsnNode(ISTORE, 3));
        apl.add(new VarInsnNode(ILOAD, 3));
        apl.add(new JumpInsnNode(IFLE, lApplyDone));

        apl.add(new VarInsnNode(ALOAD, 0));
        apl.add(new FieldInsnNode(GETFIELD, FC_AI_MIXIN, "modifierById", "Ljava/util/Map;"));
        apl.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        apl.add(new JumpInsnNode(IF_ACMPNE, lApplyPerm));
        apl.add(new VarInsnNode(ALOAD, 0));
        apl.add(new TypeInsnNode(NEW, arrMapInternal));
        apl.add(new InsnNode(DUP));
        apl.add(new VarInsnNode(ILOAD, 3));
        apl.add(new MethodInsnNode(INVOKESPECIAL, arrMapInternal, "<init>", "(I)V", false));
        apl.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "modifierById", "Ljava/util/Map;"));

        apl.add(lApplyPerm);
        apl.add(new FrameNode(
                F_FULL,
                4,
                new Object[]{FC_AI_MIXIN, MC_ATTR_PACKED, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", INTEGER},
                0,
                new Object[]{}));
        apl.add(new VarInsnNode(ALOAD, 0));
        apl.add(new FieldInsnNode(GETFIELD, FC_AI_MIXIN, "permanentModifiers", "Ljava/util/Map;"));
        apl.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        apl.add(new JumpInsnNode(IF_ACMPNE, lApplyDone));
        apl.add(new VarInsnNode(ALOAD, 0));
        apl.add(new TypeInsnNode(NEW, arrMapInternal));
        apl.add(new InsnNode(DUP));
        apl.add(new VarInsnNode(ILOAD, 3));
        apl.add(new MethodInsnNode(INVOKESPECIAL, arrMapInternal, "<init>", "(I)V", false));
        apl.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "permanentModifiers", "Ljava/util/Map;"));

        apl.add(lApplyDone);
        apl.add(new FrameNode(
                F_FULL,
                4,
                new Object[]{FC_AI_MIXIN, MC_ATTR_PACKED, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", INTEGER},
                0,
                new Object[]{}));
        apl.add(new InsnNode(RETURN));
        cn.methods.add(mApply);

        // 6a. @Inject(method="replaceFrom(AttributeInstance)V", at=@At("HEAD"))
        // locals: 0=this, 1=other, 2=ci, 3=otherMixin, 4=n
        MethodNode mRepHead = new MethodNode(
                ACC_PRIVATE,
                "oalgo$ensureMapsForReplace",
                "(L" + MC_ATTR_INST + ";" + CI_DESC + ")V",
                null,
                null);
        mRepHead.visibleAnnotations = new ArrayList<>();
        mRepHead.visibleAnnotations.add(makeInjectAnn(
                List.of("replaceFrom(L" + MC_ATTR_INST + ";)V"),
                makeAtAnn("HEAD", null, null)));
        LabelNode lRepPerm = new LabelNode();
        LabelNode lRepDone = new LabelNode();
        InsnList rhl = mRepHead.instructions;
        rhl.add(new VarInsnNode(ALOAD, 1));
        rhl.add(new TypeInsnNode(CHECKCAST, FC_AI_MIXIN));
        rhl.add(new VarInsnNode(ASTORE, 3));

        rhl.add(new VarInsnNode(ALOAD, 3));
        rhl.add(new FieldInsnNode(GETFIELD, FC_AI_MIXIN, "modifierById", "Ljava/util/Map;"));
        rhl.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        rhl.add(new VarInsnNode(ISTORE, 4));
        rhl.add(new VarInsnNode(ILOAD, 4));
        rhl.add(new JumpInsnNode(IFLE, lRepPerm));
        rhl.add(new VarInsnNode(ALOAD, 0));
        rhl.add(new FieldInsnNode(GETFIELD, FC_AI_MIXIN, "modifierById", "Ljava/util/Map;"));
        rhl.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        rhl.add(new JumpInsnNode(IF_ACMPNE, lRepPerm));
        rhl.add(new VarInsnNode(ALOAD, 0));
        rhl.add(new TypeInsnNode(NEW, arrMapInternal));
        rhl.add(new InsnNode(DUP));
        rhl.add(new VarInsnNode(ILOAD, 4));
        rhl.add(new MethodInsnNode(INVOKESPECIAL, arrMapInternal, "<init>", "(I)V", false));
        rhl.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "modifierById", "Ljava/util/Map;"));

        rhl.add(lRepPerm);
        rhl.add(new FrameNode(
                F_FULL,
                5,
                new Object[]{
                    FC_AI_MIXIN, MC_ATTR_INST,
                    "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", FC_AI_MIXIN, INTEGER
                },
                0,
                new Object[]{}));
        rhl.add(new VarInsnNode(ALOAD, 3));
        rhl.add(new FieldInsnNode(GETFIELD, FC_AI_MIXIN, "permanentModifiers", "Ljava/util/Map;"));
        rhl.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        rhl.add(new VarInsnNode(ISTORE, 4));
        rhl.add(new VarInsnNode(ILOAD, 4));
        rhl.add(new JumpInsnNode(IFLE, lRepDone));
        rhl.add(new VarInsnNode(ALOAD, 0));
        rhl.add(new FieldInsnNode(GETFIELD, FC_AI_MIXIN, "permanentModifiers", "Ljava/util/Map;"));
        rhl.add(new FieldInsnNode(GETSTATIC, FC_EMPTY_MAP, "INSTANCE", emptyDesc));
        rhl.add(new JumpInsnNode(IF_ACMPNE, lRepDone));
        rhl.add(new VarInsnNode(ALOAD, 0));
        rhl.add(new TypeInsnNode(NEW, arrMapInternal));
        rhl.add(new InsnNode(DUP));
        rhl.add(new VarInsnNode(ILOAD, 4));
        rhl.add(new MethodInsnNode(INVOKESPECIAL, arrMapInternal, "<init>", "(I)V", false));
        rhl.add(new FieldInsnNode(PUTFIELD, FC_AI_MIXIN, "permanentModifiers", "Ljava/util/Map;"));

        rhl.add(lRepDone);
        rhl.add(new FrameNode(
                F_FULL,
                5,
                new Object[]{
                    FC_AI_MIXIN, MC_ATTR_INST,
                    "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", FC_AI_MIXIN, INTEGER
                },
                0,
                new Object[]{}));
        rhl.add(new InsnNode(RETURN));
        cn.methods.add(mRepHead);

        // 6b. @Inject(method="replaceFrom(AttributeInstance)V", at=@At("RETURN"))
        MethodNode mRepRet = new MethodNode(
                ACC_PRIVATE,
                "oalgo$shrinkAfterReplace",
                "(L" + MC_ATTR_INST + ";" + CI_DESC + ")V",
                null,
                null);
        mRepRet.visibleAnnotations = new ArrayList<>();
        mRepRet.visibleAnnotations.add(makeInjectAnn(
                List.of("replaceFrom(L" + MC_ATTR_INST + ";)V"),
                makeAtAnn("RETURN", null, null)));
        mRepRet.instructions.add(new VarInsnNode(ALOAD, 0));
        mRepRet.instructions.add(new MethodInsnNode(INVOKESPECIAL, FC_AI_MIXIN, "oalgo$shrinkIfEmpty", "()V", false));
        mRepRet.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mRepRet);

        // 7. @Inject(method="removeModifier(Identifier)Z", at=@At("RETURN"))
        MethodNode mRemRet = new MethodNode(
                ACC_PRIVATE,
                "oalgo$shrinkAfterRemove",
                "(L" + MC_ID + ";" + CIR_DESC + ")V",
                null,
                null);
        mRemRet.visibleAnnotations = new ArrayList<>();
        mRemRet.visibleAnnotations.add(makeInjectAnn(
                List.of("removeModifier(L" + MC_ID + ";)Z"),
                makeAtAnn("RETURN", null, null)));
        mRemRet.instructions.add(new VarInsnNode(ALOAD, 0));
        mRemRet.instructions.add(new MethodInsnNode(INVOKESPECIAL, FC_AI_MIXIN, "oalgo$shrinkIfEmpty", "()V", false));
        mRemRet.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mRemRet);

        return cn;
    }

    private static AnnotationNode makeAtAnn(String value, String target, String shift) {
        AnnotationNode at = new AnnotationNode(AT_ANN);
        List<Object> vals = new ArrayList<>();
        vals.add("value");
        vals.add(value);
        if (target != null) {
            vals.add("target");
            vals.add(target);
        }
        if (shift != null) {
            vals.add("shift");
            vals.add(new String[]{AT_SHIFT, shift});
        }
        at.values = vals;
        return at;
    }

    private static AnnotationNode makeInjectAnn(List<String> methods, AnnotationNode at) {
        AnnotationNode inj = new AnnotationNode(INJECT_ANN);
        inj.values = Arrays.asList("method", methods, "at", List.of(at));
        return inj;
    }
}
"""


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots = [
        repo_root.parent / "_build",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    asm_core: pathlib.Path | None = None
    asm_tree: pathlib.Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        for candidate in sorted(root.rglob("asm-*.jar"), reverse=True):
            name = candidate.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-tree-") and asm_tree is None:
                asm_tree = candidate
            elif name.startswith("asm-") and not any(
                name.startswith(p) for p in ("asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
            ) and asm_core is None:
                asm_core = candidate
        if asm_core and asm_tree:
            return [asm_core, asm_tree]
    raise RuntimeError("Could not locate asm.jar and asm-tree.jar (set OALGO_ASM_CP)")


def find_jdk_bin() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        javac = pathlib.Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        java = pathlib.Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    raise RuntimeError("Could not locate javac/java on PATH or JAVA_HOME")


def run_asm(mode: str, work_dir: pathlib.Path) -> int:
    asm_jars = find_asm_jars()
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "FerriteOalgoPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "FerriteOalgoPatcher", mode, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def rewrite_jar_deterministic(
    jar_path: pathlib.Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".fc_oalgo_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                written.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = additions.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
            for name in sorted(additions):
                if name in written:
                    continue
                new_info = zipfile.ZipInfo(name, date_time=DETERMINISTIC_DT)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, additions[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def update_mods_toml(raw: bytes) -> tuple[bytes, bool]:
    text = raw.decode("utf-8")
    if MIXIN_CONFIG_NAME in text:
        return raw, False
    sep = "" if text.endswith("\n") else "\n"
    updated = (text + sep + MODS_TOML_SNIPPET).encode("utf-8")
    return updated, True


def handle_jar(jar_path: pathlib.Path, apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in (*PREREQ_CLASSES, *MODIFIED_CLASSES, MODS_TOML_ENTRY):
            if req not in names:
                print(f"ERROR: {jar_path.name} missing required entry {req}", file=sys.stderr)
                return 2
        extracted = {entry: zf.read(entry) for entry in MODIFIED_CLASSES}
        for entry in ADDED_CLASSES:
            if entry in names:
                extracted[entry] = zf.read(entry)
        mods_toml_raw = zf.read(MODS_TOML_ENTRY)
        has_mixin_json = MIXIN_CONFIG_NAME in names and zf.read(MIXIN_CONFIG_NAME) == MIXIN_CONFIG_JSON

    mods_toml_new, mods_toml_pending = update_mods_toml(mods_toml_raw)

    with tempfile.TemporaryDirectory(prefix="fc_oalgo_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in extracted.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)

        rc_check = run_asm("check", work_dir)
        if rc_check not in (0, 1):
            return 2

        pending = (rc_check == 1) or mods_toml_pending or (not has_mixin_json)
        if not apply:
            if pending:
                print(f"{jar_path.name}: pending")
                return 1
            print(f"{jar_path.name}: up-to-date")
            return 0

        if not pending:
            print(f"{jar_path.name}: already up-to-date")
            return 0

        if rc_check == 1:
            rc_apply = run_asm("apply", work_dir)
            if rc_apply != 0:
                return 2

        replacements: dict[str, bytes] = {
            entry: (work_dir / entry).read_bytes() for entry in MODIFIED_CLASSES
        }
        if mods_toml_pending:
            replacements[MODS_TOML_ENTRY] = mods_toml_new

        additions: dict[str, bytes] = {
            entry: (work_dir / entry).read_bytes() for entry in ADDED_CLASSES
        }
        additions[MIXIN_CONFIG_NAME] = MIXIN_CONFIG_JSON

        rewrite_jar_deterministic(jar_path, replacements, additions)
        print(f"{jar_path.name}: patched")
        return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Patch FerriteCore 9.0.0 with post-bake model pruning, lazy AttributeInstance maps, and face-slice dedup"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("jar", type=pathlib.Path, help="Target ferritecore JAR path")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    return handle_jar(args.jar, args.apply)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
