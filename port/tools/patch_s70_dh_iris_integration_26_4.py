#!/usr/bin/env python3
"""Reproducible, idempotent OW2 ASM 9.x patcher for Distant Horizons 3.4.1 + Iris 1.12.5 integration.

Targets (v1.0.72 / MC 26.4 / Java 25, Vulkan-first, zero cross-JAR hard deps):
  1. iris-neoforge-1.12.5+mc26.4.1.jar (3 classes):
     - compat/dh/DHCompatInternal.class:
       * Replace 3x/frame unconditional full-viewport D32_FLOAT copyTextureToTexture
         (depth -> opaqueDepth) with a 3-state dirty flag (0=clean, 1=cleared, 2=dirty)
         synced at most once via oalgo$syncOpaqueDepth() (clearDepthTexture on empty
         frames, single copyTextureToTexture after opaque draws before deferred1.fsh).
       * Early-return on empty buffer lists after syncing opaque depth.
       * Reuse a single oalgo$bufferOffset DhApiVec3f field instead of allocating a
         new DhApiVec3f per LOD container every frame.
       * Null out depth/opaqueDepth/depthView/opaqueDepthView in closeDepth() and add
         oalgo$releaseDepth() so inactive dimensions drop DH depth VRAM while keeping
         compiled IrisDhProgram shaders cached for zero-recompile dimension switches.
       * Fallback to mainRenderTarget depth view if getDepthTexture() observes null.
     - compat/dh/LodRendererEvents.class:
       * Reuse static float[16] + 2x DhApiMat4f scratch objects in renderLodPass()
         with direct transposed assignment (eliminates 4-6 matrix allocs/frame).
       * Flush DHCompatInternal.oalgo$syncOpaqueDepth() once at the end of non-shadow
         opaque renderLodPass(false) (outside any render pass, before deferred1.fsh).
     - pipeline/PipelineManager.class:
       * On dimension switch in preparePipeline(), release the outgoing dimension's
         DH depth/opaqueDepth textures via oalgo$releaseDepth() and ensure the incoming
         dimension's DH depth textures are allocated via setup().

  2. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar (14 classes):
     - common/render/blaze/wrappers/texture/BlazeBlockTextureAtlas.class:
       * Fix upstream DH 3.4.1 mip-chain IOOB (Q3 / QA1-P1-1): checkout 2 ping-pong
         buffers (checkoutByteBuffers(2)) in writeToTexture() and pass (mipLevel & 1)
         into generateNextMipLevel(ByteBuffer, int, PhantomArrayListCheckout, int) so
         mip N never overwrites/shrinks the buffer mip N+1 reads from.
     - common/render/blaze/wrappers/texture/BlazeTextureWrapper.class:
       * Add oalgo$release() (closes textureView, texture, textureSampler safely;
         resets refs to null and dims to -1 for lazy recreation on shaders-OFF toggle).
     - common/render/blaze/wrappers/RenderPipelineBuilderWrapper.class:
       * When depthTest == NONE && !writeDepth, emit Optional.empty() to
         RenderPipeline$Builder.withDepthStencilState(Optional) so
         RenderPipeline.wantsDepthTexture() is false (Vulkan-native depthless pass).
     - common/render/blaze/wrappers/RenderPassWrapper.class:
       * Add color-only constructor (Supplier, IDhBlazeTexture) and branch the 3-arg
         constructor when depth == null to RenderPassLayout.simple("Color", RGBA8_UNORM, 1)
         + CommandEncoder.createRenderPass(name, layout, colorView, Optional.empty()).
     - 7 dummy-depth Blaze renderers (verified depthTest=NONE, writeDepth=false):
       * BlazeDhApplyRenderer, BlazeDhCopyRenderer, BlazeDhFogRenderer,
         BlazeDhSharpenRenderer, BlazeDhSsaoRenderer, BlazeDhTaaRenderer,
         BlazeVanillaFadeRenderer: skip createDepth() and resize on unused dummy depth
         attachments (field left null; RenderPassWrapper uses color-only pass).
       * Add oalgo$releaseTextures() on BlazeDhFogRenderer, BlazeDhSsaoRenderer,
         BlazeDhTaaRenderer, BlazeVanillaFadeRenderer.
     - BlazeDhFarFadeRenderer.tryInit():
       * Early-return (far_fade pipeline + VBO are dead; render() only calls
         BlazeDhMcCompositeRenderer.enableFarFade()).
     - BlazeDhMetaRenderer:
       * Add static oalgo$releaseTextures() releasing DH Blaze color/depth + active
         post-processing color textures and clearing DhApiRenderProxy.activeBlazeDh*
         texture wrapper references.
     - common/wrappers/DependencySetup.lambda$trySetRenderDefinitionAsync$0:
       * When engine == EDhApiRenderingEngine.API (Iris takes over on render thread),
         call BlazeDhMetaRenderer.oalgo$releaseTextures().

Usage:
  py -3.14 port/tools/patch_s70_dh_iris_integration_26_4.py --check <jar-or-dir>
  py -3.14 port/tools/patch_s70_dh_iris_integration_26_4.py --apply <jar-or-dir>

Exit codes:
  0  patched / already up to date
  1  pending changes (--check)
  2  error / missing target / invalid jar
"""

from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

ZIP_DT = (1980, 1, 1, 0, 0, 0)
IRIS_PREFIX = "iris-neoforge-"
DH_PREFIX = "DistantHorizons-"

IRIS_CLASSES: tuple[str, ...] = (
    "net/irisshaders/iris/compat/dh/DHCompatInternal.class",
    "net/irisshaders/iris/compat/dh/LodRendererEvents.class",
    "net/irisshaders/iris/pipeline/PipelineManager.class",
)

DH_CLASSES: tuple[str, ...] = (
    "com/seibel/distanthorizons/common/render/blaze/wrappers/texture/BlazeBlockTextureAtlas.class",
    "com/seibel/distanthorizons/common/render/blaze/wrappers/texture/BlazeTextureWrapper.class",
    "com/seibel/distanthorizons/common/render/blaze/wrappers/RenderPipelineBuilderWrapper.class",
    "com/seibel/distanthorizons/common/render/blaze/wrappers/RenderPassWrapper.class",
    "com/seibel/distanthorizons/common/render/blaze/apply/BlazeDhApplyRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/apply/BlazeDhCopyRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhFarFadeRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhFogRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhSharpenRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhSsaoRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhTaaRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeVanillaFadeRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/BlazeDhMetaRenderer.class",
    "com/seibel/distanthorizons/common/wrappers/DependencySetup.class",
)

JAVA_PATCHER_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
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
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class S70DhIrisPatcher implements Opcodes {
    private static final String MARKER = "oalgo$s70DhIrisV1";

    private static final String GPU_TEX = "com/mojang/renderpearl/api/textures/GpuTexture";
    private static final String GPU_TEX_DESC = "L" + GPU_TEX + ";";
    private static final String GPU_VIEW = "com/mojang/renderpearl/api/textures/GpuTextureView";
    private static final String GPU_VIEW_DESC = "L" + GPU_VIEW + ";";
    private static final String GPU_SAMPLER = "com/mojang/renderpearl/api/textures/GpuSampler";
    private static final String GPU_SAMPLER_DESC = "L" + GPU_SAMPLER + ";";
    private static final String GPU_FMT = "com/mojang/renderpearl/api/GpuFormat";
    private static final String GPU_FMT_DESC = "L" + GPU_FMT + ";";
    private static final String CMD_ENC = "com/mojang/renderpearl/api/commands/CommandEncoder";
    private static final String CMD_ENC_DESC = "L" + CMD_ENC + ";";
    private static final String GPU_DEV = "com/mojang/renderpearl/api/device/GpuDevice";
    private static final String RENDER_SYS = "com/mojang/blaze3d/systems/RenderSystem";
    private static final String RPL = "com/mojang/renderpearl/api/pipeline/RenderPassLayout";
    private static final String RPL_DESC = "L" + RPL + ";";
    private static final String RENDER_PASS = "com/mojang/renderpearl/api/commands/RenderPass";
    private static final String RENDER_PASS_DESC = "L" + RENDER_PASS + ";";

    private static final String DHCI = "net/irisshaders/iris/compat/dh/DHCompatInternal";
    private static final String LRE = "net/irisshaders/iris/compat/dh/LodRendererEvents";
    private static final String PM = "net/irisshaders/iris/pipeline/PipelineManager";
    private static final String DH_COMPAT = "net/irisshaders/iris/compat/dh/DHCompat";
    private static final String WRP = "net/irisshaders/iris/pipeline/WorldRenderingPipeline";
    private static final String IRIS_DH_PROG = "net/irisshaders/iris/compat/dh/IrisDhProgram";
    private static final String IRIS_DH_BATCH = "net/irisshaders/iris/compat/dh/IrisDhProgram$Batch";
    private static final String IRIS_DH_VBO = "net/irisshaders/iris/compat/dh/IrisDhVertexBuffer";
    private static final String DH_MAT4F = "com/seibel/distanthorizons/api/objects/math/DhApiMat4f";
    private static final String DH_MAT4F_DESC = "L" + DH_MAT4F + ";";
    private static final String DH_VEC3F = "com/seibel/distanthorizons/api/objects/math/DhApiVec3f";
    private static final String DH_VEC3F_DESC = "L" + DH_VEC3F + ";";
    private static final String DH_VEC3I = "com/seibel/distanthorizons/api/objects/math/DhApiVec3i";
    private static final String DH_RENDER_PARAM = "com/seibel/distanthorizons/api/methods/events/sharedParameterObjects/DhApiRenderParam";
    private static final String DH_PASS_ENUM = "com/seibel/distanthorizons/api/enums/rendering/EDhApiTerrainRenderPass";
    private static final String DH_RO_LIST = "com/seibel/distanthorizons/api/objects/util/IDhApiReadOnlyList";
    private static final String DH_BUF_CONT = "com/seibel/distanthorizons/api/interfaces/render/renderDef/objects/IDhApiTerrainBufferContainer";
    private static final String DH_VBO_IF = "com/seibel/distanthorizons/api/interfaces/render/renderDef/objects/IDhApiVertexBufferWrapper";
    private static final String DH_EVT_PARAM = "com/seibel/distanthorizons/api/methods/events/abstractEvents/DhApiBeforeBufferRenderEvent$EventParam";
    private static final String DH_EVT_BUF = "com/seibel/distanthorizons/api/methods/events/abstractEvents/DhApiBeforeBufferRenderEvent";
    private static final String DH_API_INJ = "com/seibel/distanthorizons/coreapi/DependencyInjection/ApiEventInjector";

    private static final String BBTA = "com/seibel/distanthorizons/common/render/blaze/wrappers/texture/BlazeBlockTextureAtlas";
    private static final String PALL_CHK = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListCheckout";
    private static final String PALL_POOL = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool";
    private static final String BTW = "com/seibel/distanthorizons/common/render/blaze/wrappers/texture/BlazeTextureWrapper";
    private static final String BTW_DESC = "L" + BTW + ";";
    private static final String IDH_BT = "com/seibel/distanthorizons/common/render/blaze/wrappers/texture/IDhBlazeTexture";
    private static final String IDH_BT_DESC = "L" + IDH_BT + ";";
    private static final String RPW = "com/seibel/distanthorizons/common/render/blaze/wrappers/RenderPassWrapper";
    private static final String RPBW = "com/seibel/distanthorizons/common/render/blaze/wrappers/RenderPipelineBuilderWrapper";
    private static final String DEPTH_ENUM = RPBW + "$EDhDepthTest";
    private static final String DEPTH_ENUM_DESC = "L" + DEPTH_ENUM + ";";
    private static final String META = "com/seibel/distanthorizons/common/render/blaze/BlazeDhMetaRenderer";
    private static final String FOG = "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhFogRenderer";
    private static final String SSAO = "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhSsaoRenderer";
    private static final String TAA = "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhTaaRenderer";
    private static final String VFADE = "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeVanillaFadeRenderer";
    private static final String FFADE = "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhFarFadeRenderer";
    private static final String APPLY = "com/seibel/distanthorizons/common/render/blaze/apply/BlazeDhApplyRenderer";
    private static final String COPY = "com/seibel/distanthorizons/common/render/blaze/apply/BlazeDhCopyRenderer";
    private static final String SHARPEN = "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhSharpenRenderer";
    private static final String DEP_SETUP = "com/seibel/distanthorizons/common/wrappers/DependencySetup";
    private static final String PROXY = "com/seibel/distanthorizons/core/render/DhApiRenderProxy";
    private static final String ENGINE_ENUM = "com/seibel/distanthorizons/api/enums/config/EDhApiRenderingEngine";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: S70DhIrisPatcher <iris|dh> <check|apply> <extractDir>");
            System.exit(2);
        }
        String suite = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        int pending = 0;

        if ("iris".equals(suite)) {
            pending += patchDHCompatInternal(dir, apply);
            pending += patchLodRendererEvents(dir, apply);
            pending += patchPipelineManager(dir, apply);
        } else if ("dh".equals(suite)) {
            pending += patchBlazeBlockTextureAtlas(dir, apply);
            pending += patchBlazeTextureWrapper(dir, apply);
            pending += patchRenderPipelineBuilderWrapper(dir, apply);
            pending += patchRenderPassWrapper(dir, apply);
            pending += patchDummyDepthRenderer(dir, apply, APPLY, "dummyDepthTextureWrapper", false, null);
            pending += patchDummyDepthRenderer(dir, apply, COPY, "dummyDepthTextureWrapper", false, null);
            pending += patchDummyDepthRenderer(dir, apply, SHARPEN, "sharpenDepthTextureWrapper", false, null);
            pending += patchDummyDepthRenderer(dir, apply, FOG, "fogDepthTextureWrapper", true, new String[]{"fogColorTextureWrapper"});
            pending += patchDummyDepthRenderer(dir, apply, SSAO, "ssaoDepthTextureWrapper", true, new String[]{"ssaoColorTextureWrapper"});
            pending += patchDummyDepthRenderer(dir, apply, TAA, "taaDepthTextureWrapper", true, new String[]{"colorTextureA", "colorTextureB"});
            pending += patchDummyDepthRenderer(dir, apply, VFADE, "fadeDepthTextureWrapper", true, new String[]{"fadeColorTextureWrapper"});
            pending += patchBlazeDhFarFadeRenderer(dir, apply);
            pending += patchBlazeDhMetaRenderer(dir, apply);
            pending += patchDependencySetup(dir, apply);
        } else {
            System.err.println("Unknown suite: " + suite);
            System.exit(2);
        }

        if (!apply) {
            System.out.println("CHECK_PENDING=" + pending);
            System.exit(pending == 0 ? 0 : 1);
        }
        System.out.println("APPLIED=" + pending);
    }

    private static ClassNode readClass(Path path) throws Exception {
        byte[] data = Files.readAllBytes(path);
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void verifyAndWrite(Path path, ClassNode cn) throws Exception {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }
        if (cn.version > 69) {
            throw new IllegalStateException("Class major > 69 in " + cn.name + ": " + cn.version);
        }
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), 0);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(vcn.name, m);
            } catch (Throwable t) {
                StringWriter sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException(
                    "BasicVerifier failed for " + vcn.name + "." + m.name + m.desc + ":\n" + sw, t);
            }
        }
        Files.write(path, out);
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(
            ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
            MARKER, "Z", null, Integer.valueOf(1)));
    }

    private static void clearMethod(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        if (m.visibleLocalVariableAnnotations != null) m.visibleLocalVariableAnnotations.clear();
        if (m.invisibleLocalVariableAnnotations != null) m.invisibleLocalVariableAnnotations.clear();
    }

    // =========================================================================
    // IRIS 1: DHCompatInternal
    // =========================================================================
    private static int patchDHCompatInternal(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(DHCI + ".class");
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        if (!hasField(cn, "oalgo$opaqueDepthState", "I")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$opaqueDepthState", "I", null, null));
        }
        if (!hasField(cn, "oalgo$bufferOffset", DH_VEC3F_DESC)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "oalgo$bufferOffset", DH_VEC3F_DESC, null, null));
        }

        // 1a. Initialize oalgo$bufferOffset in <init> right after bufferEvent is set.
        MethodNode init = findMethod(cn, "<init>", "(Lnet/irisshaders/iris/pipeline/IrisRenderingPipeline;Z)V");
        boolean initHooked = false;
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD
                && fi.owner.equals(DHCI) && fi.name.equals("bufferEvent")) {
                InsnList add = new InsnList();
                add.add(new VarInsnNode(ALOAD, 0));
                add.add(new TypeInsnNode(NEW, DH_VEC3F));
                add.add(new InsnNode(DUP));
                add.add(new MethodInsnNode(INVOKESPECIAL, DH_VEC3F, "<init>", "()V", false));
                add.add(new FieldInsnNode(PUTFIELD, DHCI, "oalgo$bufferOffset", DH_VEC3F_DESC));
                init.instructions.insert(fi, add);
                initHooked = true;
                break;
            }
        }
        if (!initHooked) throw new IllegalStateException("Failed to hook bufferEvent PUTFIELD in DHCompatInternal.<init>");

        // 1b. Rewrite closeDepth() to null-guard each handle, null all 4 fields, and reset dirty state.
        MethodNode closeDepth = findMethod(cn, "closeDepth", "()V");
        clearMethod(closeDepth);
        {
            InsnList il = closeDepth.instructions;
            String[][] viewFields = {{"depthView", GPU_VIEW}, {"opaqueDepthView", GPU_VIEW}};
            for (String[] vf : viewFields) {
                LabelNode lNext = new LabelNode();
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, DHCI, vf[0], "L" + vf[1] + ";"));
                il.add(new JumpInsnNode(IFNULL, lNext));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, DHCI, vf[0], "L" + vf[1] + ";"));
                il.add(new MethodInsnNode(INVOKEINTERFACE, vf[1], "close", "()V", true));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new InsnNode(ACONST_NULL));
                il.add(new FieldInsnNode(PUTFIELD, DHCI, vf[0], "L" + vf[1] + ";"));
                il.add(lNext);
                il.add(new FrameNode(F_FULL, 1, new Object[]{DHCI}, 0, new Object[]{}));
            }
            String[][] texFields = {{"depth", GPU_TEX}, {"opaqueDepth", GPU_TEX}};
            for (String[] tf : texFields) {
                LabelNode lNext = new LabelNode();
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, DHCI, tf[0], "L" + tf[1] + ";"));
                il.add(new JumpInsnNode(IFNULL, lNext));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, DHCI, tf[0], "L" + tf[1] + ";"));
                il.add(new MethodInsnNode(INVOKEINTERFACE, tf[1], "close", "()V", true));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new InsnNode(ACONST_NULL));
                il.add(new FieldInsnNode(PUTFIELD, DHCI, tf[0], "L" + tf[1] + ";"));
                il.add(lNext);
                il.add(new FrameNode(F_FULL, 1, new Object[]{DHCI}, 0, new Object[]{}));
            }
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTFIELD, DHCI, "oalgo$opaqueDepthState", "I"));
            il.add(new InsnNode(RETURN));
        }

        // 1c. Add public void oalgo$releaseDepth() (keeps IrisDhProgram shaders/pipelines cached).
        if (!hasMethod(cn, "oalgo$releaseDepth", "()V")) {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgo$releaseDepth", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "closed", "Z"));
            il.add(new JumpInsnNode(IFNE, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, DHCI, "closeDepth", "()V", false));
            il.add(lRet);
            il.add(new FrameNode(F_FULL, 1, new Object[]{DHCI}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // 1d. Add public void oalgo$syncOpaqueDepth() (0=clean, 1=clearDepthTexture, 2=copyTextureToTexture).
        if (!hasMethod(cn, "oalgo$syncOpaqueDepth", "()V")) {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgo$syncOpaqueDepth", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lCopy = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "oalgo$opaqueDepthState", "I"));
            il.add(new VarInsnNode(ISTORE, 1));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFEQ, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "depth", GPU_TEX_DESC));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "opaqueDepth", GPU_TEX_DESC));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "depthView", GPU_VIEW_DESC));
            il.add(new JumpInsnNode(IFNULL, lRet));
            // state = 0 before command
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTFIELD, DHCI, "oalgo$opaqueDepthState", "I"));
            // encoder
            il.add(new MethodInsnNode(INVOKESTATIC, RENDER_SYS, "getDevice", "()L" + GPU_DEV + ";", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_DEV, "createCommandEncoder", "()" + CMD_ENC_DESC, true));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(ICONST_2));
            il.add(new JumpInsnNode(IF_ICMPEQ, lCopy));
            // state == 1: clearDepthTexture(opaqueDepth, 0.0)
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "opaqueDepth", GPU_TEX_DESC));
            il.add(new InsnNode(DCONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CMD_ENC, "clearDepthTexture", "(" + GPU_TEX_DESC + "D)V", true));
            il.add(new InsnNode(RETURN));
            // state == 2: copyTextureToTexture(depth -> opaqueDepth)
            il.add(lCopy);
            il.add(new FrameNode(F_FULL, 3, new Object[]{DHCI, INTEGER, CMD_ENC}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "depth", GPU_TEX_DESC));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "opaqueDepth", GPU_TEX_DESC));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "depthView", GPU_VIEW_DESC));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_VIEW, "getWidth", "(I)I", true));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "depthView", GPU_VIEW_DESC));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_VIEW, "getHeight", "(I)I", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CMD_ENC, "copyTextureToTexture",
                "(" + GPU_TEX_DESC + GPU_TEX_DESC + "IIIIIII)V", true));
            il.add(lRet);
            il.add(new FrameNode(F_FULL, 2, new Object[]{DHCI, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // 1e. clearDepth(): mark oalgo$opaqueDepthState = 1 after clearing depth texture.
        MethodNode clearDepth = findMethod(cn, "clearDepth", "()V");
        boolean clearHooked = false;
        for (AbstractInsnNode insn = clearDepth.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE
                && mi.owner.equals(CMD_ENC) && mi.name.equals("clearDepthTexture")) {
                InsnList add = new InsnList();
                add.add(new VarInsnNode(ALOAD, 0));
                add.add(new InsnNode(ICONST_1));
                add.add(new FieldInsnNode(PUTFIELD, DHCI, "oalgo$opaqueDepthState", "I"));
                clearDepth.instructions.insert(mi, add);
                clearHooked = true;
                break;
            }
        }
        if (!clearHooked) throw new IllegalStateException("Failed to hook clearDepthTexture in DHCompatInternal.clearDepth");

        // 1f. getDepthTexture(boolean): fallback to mainRenderTarget().getDepthTextureView() if released/null.
        MethodNode getDepthTex = findMethod(cn, "getDepthTexture", "(Z)" + GPU_VIEW_DESC);
        clearMethod(getDepthTex);
        {
            InsnList il = getDepthTex.instructions;
            LabelNode lOpaqueFalse = new LabelNode();
            LabelNode lCheckNull = new LabelNode();
            LabelNode lNonNull = new LabelNode();
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFEQ, lOpaqueFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "opaqueDepthView", GPU_VIEW_DESC));
            il.add(new JumpInsnNode(GOTO, lCheckNull));
            il.add(lOpaqueFalse);
            il.add(new FrameNode(F_FULL, 2, new Object[]{DHCI, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "depthView", GPU_VIEW_DESC));
            il.add(lCheckNull);
            il.add(new FrameNode(F_FULL, 2, new Object[]{DHCI, INTEGER}, 1, new Object[]{GPU_VIEW}));
            il.add(new InsnNode(DUP));
            il.add(new JumpInsnNode(IFNONNULL, lNonNull));
            il.add(new InsnNode(POP));
            il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
            il.add(new FieldInsnNode(GETFIELD, "net/minecraft/client/Minecraft", "gameRenderer", "Lnet/minecraft/client/renderer/GameRenderer;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/renderer/GameRenderer", "mainRenderTarget", "()Lcom/mojang/blaze3d/pipeline/RenderTarget;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/mojang/blaze3d/pipeline/RenderTarget", "getDepthTextureView", "()" + GPU_VIEW_DESC, false));
            il.add(lNonNull);
            il.add(new FrameNode(F_FULL, 2, new Object[]{DHCI, INTEGER}, 1, new Object[]{GPU_VIEW}));
            il.add(new InsnNode(ARETURN));
        }

        // 1g. Rewrite renderTerrain cleanly:
        //     - 0 redundant copyTextureToTexture (syncs via oalgo$syncOpaqueDepth once if needed)
        //     - Early-return on empty buffers list (after syncing opaque depth on transparent pass)
        //     - Reuses this.oalgo$bufferOffset (0 DhApiVec3f allocs per LOD container)
        //     - Sets oalgo$opaqueDepthState = 2 iff opaque && !shadow && drewAny
        MethodNode rt = findMethod(cn, "renderTerrain",
            "(L" + DH_RENDER_PARAM + ";L" + DH_PASS_ENUM + ";L" + DH_RO_LIST + ";)V");
        clearMethod(rt);
        {
            InsnList il = rt.instructions;
            LabelNode lNotOpaque = new LabelNode();
            LabelNode lOpaqueDone = new LabelNode();
            LabelNode lNotShadowProg = new LabelNode();
            LabelNode lWaterProg = new LabelNode();
            LabelNode lProgSelected = new LabelNode();
            LabelNode lProgOk = new LabelNode();
            LabelNode lAfterSync = new LabelNode();
            LabelNode lHasBuffers = new LabelNode();
            LabelNode lPreLoop = new LabelNode();
            LabelNode lPreNoSsao = new LabelNode();
            LabelNode lPreTrans = new LabelNode();
            LabelNode lPreGotWrappers = new LabelNode();
            LabelNode lPreInner = new LabelNode();
            LabelNode lPreInnerNext = new LabelNode();
            LabelNode lPreInnerDone = new LabelNode();
            LabelNode lPreDone = new LabelNode();

            LabelNode lTryStart = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lMainNoSsao = new LabelNode();
            LabelNode lMainTrans = new LabelNode();
            LabelNode lMainGotWrappers = new LabelNode();
            LabelNode lInner = new LabelNode();
            LabelNode lInnerNext = new LabelNode();
            LabelNode lInnerDone = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lCloseSupStart = new LabelNode();
            LabelNode lCloseSupEnd = new LabelNode();
            LabelNode lCloseSupCatch = new LabelNode();
            LabelNode lRethrow = new LabelNode();
            LabelNode lAfterBatch = new LabelNode();
            LabelNode lReturn = new LabelNode();

            // boolean isShadow = ShadowRenderingState.areShadowsCurrentlyBeingRendered(); (slot 4)
            il.add(new MethodInsnNode(INVOKESTATIC, "net/irisshaders/iris/shadows/ShadowRenderingState",
                "areShadowsCurrentlyBeingRendered", "()Z", false));
            il.add(new VarInsnNode(ISTORE, 4));
            // boolean isOpaque = pass == OPAQUE || pass == OPAQUE_WITHOUT_SSAO; (slot 5)
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, DH_PASS_ENUM, "OPAQUE", "L" + DH_PASS_ENUM + ";"));
            LabelNode lIsOpaqueTrue = new LabelNode();
            il.add(new JumpInsnNode(IF_ACMPEQ, lIsOpaqueTrue));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, DH_PASS_ENUM, "OPAQUE_WITHOUT_SSAO", "L" + DH_PASS_ENUM + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lNotOpaque));
            il.add(lIsOpaqueTrue);
            il.add(new FrameNode(F_FULL, 5, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(GOTO, lOpaqueDone));
            il.add(lNotOpaque);
            il.add(new FrameNode(F_FULL, 5, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(lOpaqueDone);
            il.add(new FrameNode(F_FULL, 5, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER}, 1, new Object[]{INTEGER}));
            il.add(new VarInsnNode(ISTORE, 5));

            // IrisDhProgram program = isShadow ? shadow : (isOpaque ? terrain : water); (slot 6)
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFEQ, lNotShadowProg));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "shadow", "L" + IRIS_DH_PROG + ";"));
            il.add(new JumpInsnNode(GOTO, lProgSelected));
            il.add(lNotShadowProg);
            il.add(new FrameNode(F_FULL, 6, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFEQ, lWaterProg));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "terrain", "L" + IRIS_DH_PROG + ";"));
            il.add(new JumpInsnNode(GOTO, lProgSelected));
            il.add(lWaterProg);
            il.add(new FrameNode(F_FULL, 6, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "water", "L" + IRIS_DH_PROG + ";"));
            il.add(lProgSelected);
            il.add(new FrameNode(F_FULL, 6, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER}, 1, new Object[]{IRIS_DH_PROG}));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNONNULL, lProgOk));
            il.add(new InsnNode(RETURN));

            // If !isOpaque && !isShadow: ensure opaque depth synced once (no-op if renderLodPass(false) already ran)
            il.add(lProgOk);
            il.add(new FrameNode(F_FULL, 7, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFNE, lAfterSync));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFNE, lAfterSync));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DHCI, "oalgo$syncOpaqueDepth", "()V", false));

            // int count = buffers.size(); (slot 7) — early return when empty
            il.add(lAfterSync);
            il.add(new FrameNode(F_FULL, 7, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DH_RO_LIST, "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 7));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IFNE, lHasBuffers));
            il.add(new InsnNode(RETURN));

            il.add(lHasBuffers);
            il.add(new FrameNode(F_FULL, 8, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER}, 0, new Object[]{}));
            // Fire DhApiBeforeRenderPassEvent once
            il.add(new FieldInsnNode(GETSTATIC, DH_API_INJ, "INSTANCE", "L" + DH_API_INJ + ";"));
            il.add(new LdcInsnNode(org.objectweb.asm.Type.getObjectType("com/seibel/distanthorizons/api/methods/events/abstractEvents/DhApiBeforeRenderPassEvent")));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_API_INJ, "fireAllEvents", "(Ljava/lang/Class;Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));

            // Pre-pass: ensure sequential index buffer is sized outside beginBatch() (required for Vulkan)
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 8)); // i
            il.add(lPreLoop);
            il.add(new FrameNode(F_FULL, 9, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IF_ICMPGE, lPreDone));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DH_RO_LIST, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, DH_BUF_CONT));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFEQ, lPreTrans));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, DH_PASS_ENUM, "OPAQUE_WITHOUT_SSAO", "L" + DH_PASS_ENUM + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lPreNoSsao));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DH_BUF_CONT, "getVboWithoutSsaoWrappers", "()[L" + DH_VBO_IF + ";", true));
            il.add(new JumpInsnNode(GOTO, lPreGotWrappers));
            il.add(lPreNoSsao);
            il.add(new FrameNode(F_FULL, 10, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, DH_BUF_CONT}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DH_BUF_CONT, "getVboOpaqueWrappers", "()[L" + DH_VBO_IF + ";", true));
            il.add(new JumpInsnNode(GOTO, lPreGotWrappers));
            il.add(lPreTrans);
            il.add(new FrameNode(F_FULL, 10, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, DH_BUF_CONT}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DH_BUF_CONT, "getVboTransparentWrappers", "()[L" + DH_VBO_IF + ";", true));
            il.add(lPreGotWrappers);
            il.add(new FrameNode(F_FULL, 10, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, DH_BUF_CONT}, 1, new Object[]{"[L" + DH_VBO_IF + ";"}));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ISTORE, 11));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 12));
            il.add(lPreInner);
            il.add(new FrameNode(F_FULL, 13, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, DH_BUF_CONT, "[L" + DH_VBO_IF + ";", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new JumpInsnNode(IF_ICMPGE, lPreInnerDone));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new InsnNode(AALOAD));
            il.add(new TypeInsnNode(CHECKCAST, IRIS_DH_VBO));
            il.add(new VarInsnNode(ASTORE, 13));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IRIS_DH_VBO, "getVertexCount", "()I", false));
            il.add(new JumpInsnNode(IFEQ, lPreInnerNext));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IRIS_DH_VBO, "getIndexBuffer", "()Lcom/mojang/renderpearl/api/buffers/GpuBuffer;", false));
            il.add(new InsnNode(POP));
            il.add(lPreInnerNext);
            il.add(new FrameNode(F_FULL, 14, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, DH_BUF_CONT, "[L" + DH_VBO_IF + ";", INTEGER, INTEGER, IRIS_DH_VBO}, 0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(12, 1));
            il.add(new JumpInsnNode(GOTO, lPreInner));
            il.add(lPreInnerDone);
            il.add(new FrameNode(F_FULL, 13, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, DH_BUF_CONT, "[L" + DH_VBO_IF + ";", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(8, 1));
            il.add(new JumpInsnNode(GOTO, lPreLoop));

            // Main pass
            il.add(lPreDone);
            il.add(new FrameNode(F_FULL, 9, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER}, 0, new Object[]{}));
            // boolean drewAny = false; (slot 8 re-used)
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 8));
            // Vec3 cam = Minecraft.getInstance().gameRenderer.mainCamera().position(); (slot 9)
            il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
            il.add(new FieldInsnNode(GETFIELD, "net/minecraft/client/Minecraft", "gameRenderer", "Lnet/minecraft/client/renderer/GameRenderer;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/renderer/GameRenderer", "mainCamera", "()Lnet/minecraft/client/Camera;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/Camera", "position", "()Lnet/minecraft/world/phys/Vec3;", false));
            il.add(new VarInsnNode(ASTORE, 9));
            // Batch batch = program.beginBatch(); (slot 10)
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IRIS_DH_PROG, "beginBatch", "()L" + IRIS_DH_BATCH + ";", false));
            il.add(new VarInsnNode(ASTORE, 10));

            il.add(lTryStart);
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 11)); // i
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 12, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IF_ICMPGE, lTryEnd));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DH_RO_LIST, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, DH_BUF_CONT));
            il.add(new VarInsnNode(ASTORE, 12));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DH_BUF_CONT, "getMinCornerBlockPos", "()L" + DH_VEC3I + ";", true));
            il.add(new VarInsnNode(ASTORE, 13));
            // modelOffset.set((float)(pos.x - cam.x), (float)(pos.y - cam.y), (float)(pos.z - cam.z));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "modelOffset", "Lorg/joml/Vector3f;"));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3I, "x", "I"));
            il.add(new InsnNode(I2D));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
            il.add(new InsnNode(DSUB));
            il.add(new InsnNode(D2F));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3I, "y", "I"));
            il.add(new InsnNode(I2D));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
            il.add(new InsnNode(DSUB));
            il.add(new InsnNode(D2F));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3I, "z", "I"));
            il.add(new InsnNode(I2D));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
            il.add(new InsnNode(DSUB));
            il.add(new InsnNode(D2F));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(FFF)Lorg/joml/Vector3f;", false));
            il.add(new InsnNode(POP));

            // Reuse this.oalgo$bufferOffset (zero heap alloc per LOD container)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "oalgo$bufferOffset", DH_VEC3F_DESC));
            il.add(new VarInsnNode(ASTORE, 14));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "modelOffset", "Lorg/joml/Vector3f;"));
            il.add(new FieldInsnNode(GETFIELD, "org/joml/Vector3f", "x", "F"));
            il.add(new FieldInsnNode(PUTFIELD, DH_VEC3F, "x", "F"));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "modelOffset", "Lorg/joml/Vector3f;"));
            il.add(new FieldInsnNode(GETFIELD, "org/joml/Vector3f", "y", "F"));
            il.add(new FieldInsnNode(PUTFIELD, DH_VEC3F, "y", "F"));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "modelOffset", "Lorg/joml/Vector3f;"));
            il.add(new FieldInsnNode(GETFIELD, "org/joml/Vector3f", "z", "F"));
            il.add(new FieldInsnNode(PUTFIELD, DH_VEC3F, "z", "F"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "bufferEvent", "L" + DH_EVT_PARAM + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_EVT_PARAM, "update", "(L" + DH_RENDER_PARAM + ";" + DH_VEC3F_DESC + ")V", false));
            il.add(new FieldInsnNode(GETSTATIC, DH_API_INJ, "INSTANCE", "L" + DH_API_INJ + ";"));
            il.add(new LdcInsnNode(org.objectweb.asm.Type.getObjectType(DH_EVT_BUF)));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DHCI, "bufferEvent", "L" + DH_EVT_PARAM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_API_INJ, "fireAllEvents", "(Ljava/lang/Class;Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));

            // Select wrappers
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFEQ, lMainTrans));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, DH_PASS_ENUM, "OPAQUE_WITHOUT_SSAO", "L" + DH_PASS_ENUM + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lMainNoSsao));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DH_BUF_CONT, "getVboWithoutSsaoWrappers", "()[L" + DH_VBO_IF + ";", true));
            il.add(new JumpInsnNode(GOTO, lMainGotWrappers));
            il.add(lMainNoSsao);
            il.add(new FrameNode(F_FULL, 15, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH, INTEGER, DH_BUF_CONT, DH_VEC3I, DH_VEC3F}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DH_BUF_CONT, "getVboOpaqueWrappers", "()[L" + DH_VBO_IF + ";", true));
            il.add(new JumpInsnNode(GOTO, lMainGotWrappers));
            il.add(lMainTrans);
            il.add(new FrameNode(F_FULL, 15, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH, INTEGER, DH_BUF_CONT, DH_VEC3I, DH_VEC3F}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DH_BUF_CONT, "getVboTransparentWrappers", "()[L" + DH_VBO_IF + ";", true));
            il.add(lMainGotWrappers);
            il.add(new FrameNode(F_FULL, 15, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH, INTEGER, DH_BUF_CONT, DH_VEC3I, DH_VEC3F}, 1, new Object[]{"[L" + DH_VBO_IF + ";"}));
            il.add(new VarInsnNode(ASTORE, 15));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ISTORE, 16));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 17));
            il.add(lInner);
            il.add(new FrameNode(F_FULL, 18, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH, INTEGER, DH_BUF_CONT, DH_VEC3I, DH_VEC3F, "[L" + DH_VBO_IF + ";", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 17));
            il.add(new VarInsnNode(ILOAD, 16));
            il.add(new JumpInsnNode(IF_ICMPGE, lInnerDone));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new VarInsnNode(ILOAD, 17));
            il.add(new InsnNode(AALOAD));
            il.add(new TypeInsnNode(CHECKCAST, IRIS_DH_VBO));
            il.add(new VarInsnNode(ASTORE, 18));
            il.add(new VarInsnNode(ALOAD, 18));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IRIS_DH_VBO, "getVertexCount", "()I", false));
            il.add(new JumpInsnNode(IFEQ, lInnerNext));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 8)); // drewAny = true
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new VarInsnNode(ALOAD, 18));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IRIS_DH_VBO, "getVertexBuffer", "()Lcom/mojang/renderpearl/api/buffers/GpuBuffer;", false));
            il.add(new VarInsnNode(ALOAD, 18));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IRIS_DH_VBO, "getIndexBuffer", "()Lcom/mojang/renderpearl/api/buffers/GpuBuffer;", false));
            il.add(new VarInsnNode(ALOAD, 18));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IRIS_DH_VBO, "getIndexType", "()Lcom/mojang/renderpearl/api/pipeline/IndexType;", false));
            il.add(new VarInsnNode(ALOAD, 18));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IRIS_DH_VBO, "getIndexCount", "()I", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IRIS_DH_BATCH, "draw",
                "(Lcom/mojang/renderpearl/api/buffers/GpuBuffer;Lcom/mojang/renderpearl/api/buffers/GpuBuffer;Lcom/mojang/renderpearl/api/pipeline/IndexType;I)V", false));
            il.add(lInnerNext);
            il.add(new FrameNode(F_FULL, 19, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH, INTEGER, DH_BUF_CONT, DH_VEC3I, DH_VEC3F, "[L" + DH_VBO_IF + ";", INTEGER, INTEGER, IRIS_DH_VBO}, 0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(17, 1));
            il.add(new JumpInsnNode(GOTO, lInner));
            il.add(lInnerDone);
            il.add(new FrameNode(F_FULL, 18, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH, INTEGER, DH_BUF_CONT, DH_VEC3I, DH_VEC3F, "[L" + DH_VBO_IF + ";", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(11, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            // Normal close of batch
            il.add(lTryEnd);
            il.add(new FrameNode(F_FULL, 12, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNULL, lAfterBatch));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IRIS_DH_BATCH, "close", "()V", false));
            il.add(new JumpInsnNode(GOTO, lAfterBatch));

            // Exception close with suppressed handling
            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 11, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNULL, lRethrow));
            il.add(lCloseSupStart);
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IRIS_DH_BATCH, "close", "()V", false));
            il.add(lCloseSupEnd);
            il.add(new JumpInsnNode(GOTO, lRethrow));
            il.add(lCloseSupCatch);
            il.add(new FrameNode(F_FULL, 12, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH, "java/lang/Throwable"}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 12));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));
            il.add(lRethrow);
            il.add(new FrameNode(F_FULL, 12, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH, "java/lang/Throwable"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new InsnNode(ATHROW));

            // After batch: mark oalgo$opaqueDepthState = 2 iff opaque && !shadow && drewAny
            il.add(lAfterBatch);
            il.add(new FrameNode(F_FULL, 11, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFEQ, lReturn));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFNE, lReturn));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new JumpInsnNode(IFEQ, lReturn));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_2));
            il.add(new FieldInsnNode(PUTFIELD, DHCI, "oalgo$opaqueDepthState", "I"));
            il.add(lReturn);
            il.add(new FrameNode(F_FULL, 11, new Object[]{DHCI, DH_RENDER_PARAM, DH_PASS_ENUM, DH_RO_LIST, INTEGER, INTEGER, IRIS_DH_PROG, INTEGER, INTEGER, "net/minecraft/world/phys/Vec3", IRIS_DH_BATCH}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));

            rt.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
            rt.tryCatchBlocks.add(new TryCatchBlockNode(lCloseSupStart, lCloseSupEnd, lCloseSupCatch, "java/lang/Throwable"));
        }

        addMarker(cn);
        verifyAndWrite(p, cn);
        return 1;
    }

    // =========================================================================
    // IRIS 2: LodRendererEvents
    // =========================================================================
    private static int patchLodRendererEvents(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(LRE + ".class");
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$matScratch", "[F", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$mvScratch", DH_MAT4F_DESC, null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$projScratch", DH_MAT4F_DESC, null, null));

        // Add or extend <clinit>
        MethodNode clinit = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("<clinit>") && m.desc.equals("()V")) {
                clinit = m;
                break;
            }
        }
        InsnList initScratch = new InsnList();
        initScratch.add(new IntInsnNode(BIPUSH, 16));
        initScratch.add(new IntInsnNode(NEWARRAY, T_FLOAT));
        initScratch.add(new FieldInsnNode(PUTSTATIC, LRE, "oalgo$matScratch", "[F"));
        initScratch.add(new TypeInsnNode(NEW, DH_MAT4F));
        initScratch.add(new InsnNode(DUP));
        initScratch.add(new MethodInsnNode(INVOKESPECIAL, DH_MAT4F, "<init>", "()V", false));
        initScratch.add(new FieldInsnNode(PUTSTATIC, LRE, "oalgo$mvScratch", DH_MAT4F_DESC));
        initScratch.add(new TypeInsnNode(NEW, DH_MAT4F));
        initScratch.add(new InsnNode(DUP));
        initScratch.add(new MethodInsnNode(INVOKESPECIAL, DH_MAT4F, "<init>", "()V", false));
        initScratch.add(new FieldInsnNode(PUTSTATIC, LRE, "oalgo$projScratch", DH_MAT4F_DESC));
        if (clinit == null) {
            clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            initScratch.add(new InsnNode(RETURN));
            clinit.instructions.add(initScratch);
            cn.methods.add(clinit);
        } else {
            clinit.instructions.insert(initScratch);
        }

        // Add private static DhApiMat4f oalgo$toDhMatrixInto(Matrix4fc src, DhApiMat4f dst)
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$toDhMatrixInto",
            "(Lorg/joml/Matrix4fc;" + DH_MAT4F_DESC + ")" + DH_MAT4F_DESC, null, null);
        {
            InsnList il = helper.instructions;
            il.add(new FieldInsnNode(GETSTATIC, LRE, "oalgo$matScratch", "[F"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "org/joml/Matrix4fc", "get", "([F)[F", true));
            il.add(new InsnNode(POP));
            // Transposed copy matching new DhApiMat4f(float[]) followed by transpose()
            int[] idxMap = {
                0, 4, 8, 12,
                1, 5, 9, 13,
                2, 6, 10, 14,
                3, 7, 11, 15
            };
            for (int r = 0; r < 4; r++) {
                for (int c = 0; c < 4; c++) {
                    String fn = "m" + r + c;
                    int ai = idxMap[r * 4 + c];
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new VarInsnNode(ALOAD, 2));
                    if (ai <= 5) {
                        il.add(new InsnNode(ICONST_0 + ai));
                    } else {
                        il.add(new IntInsnNode(BIPUSH, ai));
                    }
                    il.add(new InsnNode(FALOAD));
                    il.add(new FieldInsnNode(PUTFIELD, DH_MAT4F, fn, "F"));
                }
            }
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(helper);

        // Rewrite renderLodPass(Z)V calls to toDhMatrix with scratch objects and sync opaque depth on non-shadow opaque exit
        MethodNode rlp = findMethod(cn, "renderLodPass", "(Z)V");
        int matrixSwaps = 0;
        boolean syncHooked = false;
        for (AbstractInsnNode insn = rlp.instructions.getFirst(); insn != null; ) {
            AbstractInsnNode next = insn.getNext();
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                && mi.owner.equals(LRE) && mi.name.equals("toDhMatrix")) {
                String scratchName = (matrixSwaps == 0) ? "oalgo$mvScratch" : "oalgo$projScratch";
                InsnList rep = new InsnList();
                rep.add(new FieldInsnNode(GETSTATIC, LRE, scratchName, DH_MAT4F_DESC));
                rep.add(new MethodInsnNode(INVOKESTATIC, LRE, "oalgo$toDhMatrixInto",
                    "(Lorg/joml/Matrix4fc;" + DH_MAT4F_DESC + ")" + DH_MAT4F_DESC, false));
                rlp.instructions.insertBefore(mi, rep);
                rlp.instructions.remove(mi);
                matrixSwaps++;
            } else if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE
                && mi.name.equals("renderLodPass")) {
                // Local slot 0 = boolean isDeferred, local slot 2 = boolean isShadow
                InsnList sync = new InsnList();
                LabelNode lSkip = new LabelNode();
                sync.add(new VarInsnNode(ILOAD, 0));
                sync.add(new JumpInsnNode(IFNE, lSkip));
                sync.add(new VarInsnNode(ILOAD, 2));
                sync.add(new JumpInsnNode(IFNE, lSkip));
                sync.add(new MethodInsnNode(INVOKESTATIC, DHCI, "current", "()L" + DHCI + ";", false));
                sync.add(new VarInsnNode(ASTORE, 6));
                sync.add(new VarInsnNode(ALOAD, 6));
                sync.add(new JumpInsnNode(IFNULL, lSkip));
                sync.add(new VarInsnNode(ALOAD, 6));
                sync.add(new MethodInsnNode(INVOKEVIRTUAL, DHCI, "oalgo$syncOpaqueDepth", "()V", false));
                sync.add(lSkip);
                sync.add(new FrameNode(F_FULL, 6, new Object[]{
                    INTEGER,
                    "com/seibel/distanthorizons/api/interfaces/world/IDhApiLevelWrapper",
                    INTEGER,
                    "net/irisshaders/iris/uniforms/CapturedRenderingState",
                    "org/joml/Matrix4fc",
                    "org/joml/Matrix4fc"
                }, 0, new Object[]{}));
                rlp.instructions.insert(mi, sync);
                syncHooked = true;
            }
            insn = next;
        }
        if (matrixSwaps != 2) {
            throw new IllegalStateException("Expected 2 toDhMatrix calls in renderLodPass, found " + matrixSwaps);
        }
        if (!syncHooked) {
            throw new IllegalStateException("Failed to hook renderProxy.renderLodPass in LodRendererEvents");
        }

        addMarker(cn);
        verifyAndWrite(p, cn);
        return 1;
    }

    // =========================================================================
    // IRIS 3: PipelineManager (release inactive-dim DH depth, keep shaders cached)
    // =========================================================================
    private static int patchPipelineManager(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(PM + ".class");
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        // Static helper: oalgo$onPipelineSwitch(WorldRenderingPipeline prev, WorldRenderingPipeline next)
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$onPipelineSwitch",
            "(L" + WRP + ";L" + WRP + ";)V", null, null);
        {
            InsnList il = helper.instructions;
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lNext));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPEQ, lDone));
            // release prev DH depth
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, WRP, "getDHCompat", "()L" + DH_COMPAT + ";", true));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lNext));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_COMPAT, "getInstance", "()L" + DHCI + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lNext));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DHCI, "oalgo$releaseDepth", "()V", false));
            // ensure next DH depth allocated (when returning to cached dim)
            il.add(lNext);
            il.add(new FrameNode(F_FULL, 2, new Object[]{WRP, WRP}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, WRP, "getDHCompat", "()L" + DH_COMPAT + ";", true));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_COMPAT, "getInstance", "()L" + DHCI + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DHCI, "setup", "()V", false));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 2, new Object[]{WRP, WRP}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(helper);

        MethodNode pp = findMethod(cn, "preparePipeline",
            "(Lnet/irisshaders/iris/shaderpack/materialmap/NamespacedId;)L" + WRP + ";");
        clearMethod(pp);
        {
            String nsId = "net/irisshaders/iris/shaderpack/materialmap/NamespacedId";
            String wrs = "net/irisshaders/iris/shaderpack/materialmap/WorldRenderingSettings";
            String mc = "net/minecraft/client/Minecraft";
            String le = "net/minecraft/client/renderer/extract/LevelExtractor";
            InsnList il = pp.instructions;
            LabelNode lCached = new LabelNode();
            LabelNode lAfterReload = new LabelNode();
            LabelNode lAfterSwitch = new LabelNode();

            // WorldRenderingPipeline prev = this.pipeline; (slot 2)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PM, "pipeline", "L" + WRP + ";"));
            il.add(new VarInsnNode(ASTORE, 2));

            // if (!this.pipelinesPerDimension.containsKey(id))
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PM, "pipelinesPerDimension", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFNE, lCached));

            il.add(new FieldInsnNode(GETSTATIC, "net/irisshaders/iris/uniforms/SystemTimeUniforms", "COUNTER",
                "Lnet/irisshaders/iris/uniforms/SystemTimeUniforms$FrameCounter;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/irisshaders/iris/uniforms/SystemTimeUniforms$FrameCounter", "reset", "()V", false));
            il.add(new FieldInsnNode(GETSTATIC, "net/irisshaders/iris/uniforms/SystemTimeUniforms", "TIMER",
                "Lnet/irisshaders/iris/uniforms/SystemTimeUniforms$Timer;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/irisshaders/iris/uniforms/SystemTimeUniforms$Timer", "reset", "()V", false));
            il.add(new FieldInsnNode(GETSTATIC, "net/irisshaders/iris/Iris", "logger", "Lnet/irisshaders/iris/IrisLogging;"));
            il.add(new LdcInsnNode("Creating pipeline for dimension {}"));
            il.add(new InsnNode(ICONST_1));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(AASTORE));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/irisshaders/iris/IrisLogging", "info",
                "(Ljava/lang/String;[Ljava/lang/Object;)V", false));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PM, "pipelineFactory", "Ljava/util/function/Function;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Function", "apply",
                "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, WRP));
            il.add(new FieldInsnNode(PUTFIELD, PM, "pipeline", "L" + WRP + ";"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PM, "pipelinesPerDimension", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PM, "pipeline", "L" + WRP + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));

            il.add(new FieldInsnNode(GETSTATIC, wrs, "INSTANCE", "L" + wrs + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, wrs, "isReloadRequired", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lAfterSwitch));
            il.add(new MethodInsnNode(INVOKESTATIC, mc, "getInstance", "()L" + mc + ";", false));
            il.add(new FieldInsnNode(GETFIELD, mc, "levelExtractor", "L" + le + ";"));
            il.add(new JumpInsnNode(IFNULL, lAfterReload));
            il.add(new MethodInsnNode(INVOKESTATIC, mc, "getInstance", "()L" + mc + ";", false));
            il.add(new FieldInsnNode(GETFIELD, mc, "levelExtractor", "L" + le + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, le, "allChanged", "()V", false));
            il.add(lAfterReload);
            il.add(new FrameNode(F_FULL, 3, new Object[]{PM, nsId, WRP}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, wrs, "INSTANCE", "L" + wrs + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, wrs, "clearReloadRequired", "()V", false));
            il.add(new JumpInsnNode(GOTO, lAfterSwitch));

            il.add(lCached);
            il.add(new FrameNode(F_FULL, 3, new Object[]{PM, nsId, WRP}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PM, "pipelinesPerDimension", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get",
                "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, WRP));
            il.add(new FieldInsnNode(PUTFIELD, PM, "pipeline", "L" + WRP + ";"));

            il.add(lAfterSwitch);
            il.add(new FrameNode(F_FULL, 3, new Object[]{PM, nsId, WRP}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PM, "pipeline", "L" + WRP + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, PM, "oalgo$onPipelineSwitch",
                "(L" + WRP + ";L" + WRP + ";)V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, DH_COMPAT, "checkFrame", "()Z", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PM, "pipeline", "L" + WRP + ";"));
            il.add(new InsnNode(ARETURN));
        }

        addMarker(cn);
        verifyAndWrite(p, cn);
        return 1;
    }

    // =========================================================================
    // DH 0: BlazeBlockTextureAtlas (fix ping-pong mip-buffer IOOB, Q3 / QA1-P1-1)
    // =========================================================================
    private static int patchBlazeBlockTextureAtlas(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(BBTA + ".class");
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        String oldDesc = "(Ljava/nio/ByteBuffer;IL" + PALL_CHK + ";)Ljava/nio/ByteBuffer;";
        String newDesc = "(Ljava/nio/ByteBuffer;IL" + PALL_CHK + ";I)Ljava/nio/ByteBuffer;";

        MethodNode wt = findMethod(cn, "writeToTexture", "(Ljava/nio/ByteBuffer;IIII)V");
        boolean patchedCheckout = false;
        boolean patchedCall = false;
        for (AbstractInsnNode insn = wt.instructions.getFirst(); insn != null; ) {
            AbstractInsnNode next = insn.getNext();
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                && mi.owner.equals(PALL_POOL) && mi.name.equals("checkoutByteBuffers")
                && mi.desc.equals("(I)L" + PALL_CHK + ";")) {
                AbstractInsnNode prev = mi.getPrevious();
                if (prev == null || prev.getOpcode() != ICONST_1) {
                    throw new IllegalStateException("Expected ICONST_1 before checkoutByteBuffers in writeToTexture");
                }
                wt.instructions.set(prev, new InsnNode(ICONST_2));
                patchedCheckout = true;
            } else if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                && mi.owner.equals(BBTA) && mi.name.equals("generateNextMipLevel")
                && mi.desc.equals(oldDesc)) {
                // Pass mipLevel & 1 (local slot 7) as the ping-pong buffer index
                InsnList arg = new InsnList();
                arg.add(new VarInsnNode(ILOAD, 7));
                arg.add(new InsnNode(ICONST_1));
                arg.add(new InsnNode(IAND));
                wt.instructions.insertBefore(mi, arg);
                mi.desc = newDesc;
                patchedCall = true;
            }
            insn = next;
        }
        if (!patchedCheckout || !patchedCall) {
            throw new IllegalStateException(
                "BlazeBlockTextureAtlas.writeToTexture hook failed: checkout=" + patchedCheckout + " call=" + patchedCall);
        }

        // Rewrite private generateNextMipLevel(ByteBuffer src, int size, PhantomArrayListCheckout checkout, int bufIdx)
        // with explicit F_FULL frames (locals >= 4 shifted by +1; bufIdx in slot 4 replaces constant 0).
        MethodNode gnml = findMethod(cn, "generateNextMipLevel", oldDesc);
        gnml.desc = newDesc;
        clearMethod(gnml);
        {
            InsnList il = gnml.instructions;
            LabelNode lOuter = new LabelNode();
            LabelNode lInner = new LabelNode();
            LabelNode lChan = new LabelNode();
            LabelNode lChanDone = new LabelNode();
            LabelNode lInnerDone = new LabelNode();
            LabelNode lOuterDone = new LabelNode();

            // int nextSize = size / 2; (slot 5)
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IDIV));
            il.add(new VarInsnNode(ISTORE, 5));
            // ByteBuffer dst = checkout.getByteBuffer(bufIdx, nextSize * nextSize * 4); (slot 6)
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(IMUL));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(IMUL));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, PALL_CHK, "getByteBuffer", "(II)Ljava/nio/ByteBuffer;", false));
            il.add(new VarInsnNode(ASTORE, 6));

            // for (int y = 0; y < nextSize; y++) (slot 7)
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 7));
            il.add(lOuter);
            il.add(new FrameNode(F_FULL, 8, new Object[]{
                BBTA, "java/nio/ByteBuffer", INTEGER, PALL_CHK, INTEGER, INTEGER, "java/nio/ByteBuffer", INTEGER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IF_ICMPGE, lOuterDone));

            // for (int x = 0; x < nextSize; x++) (slot 8)
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 8));
            il.add(lInner);
            il.add(new FrameNode(F_FULL, 9, new Object[]{
                BBTA, "java/nio/ByteBuffer", INTEGER, PALL_CHK, INTEGER, INTEGER, "java/nio/ByteBuffer", INTEGER, INTEGER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IF_ICMPGE, lInnerDone));

            // srcX = x * 2 (slot 9), srcY = y * 2 (slot 10)
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ISTORE, 9));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ISTORE, 10));

            // i00 (slot 11), i10 (slot 12), i01 (slot 13), i11 (slot 14)
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ISTORE, 11));

            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ISTORE, 12));

            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ISTORE, 13));

            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ISTORE, 14));

            // for (int c = 0; c < 4; c++) (slot 15)
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 15));
            il.add(lChan);
            il.add(new FrameNode(F_FULL, 16, new Object[]{
                BBTA, "java/nio/ByteBuffer", INTEGER, PALL_CHK, INTEGER, INTEGER, "java/nio/ByteBuffer",
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new InsnNode(ICONST_4));
            il.add(new JumpInsnNode(IF_ICMPGE, lChanDone));

            // sum = (u8(src[i00+c]) + u8(src[i10+c]) + u8(src[i01+c]) + u8(src[i11+c])) / 4 (slot 16)
            for (int k = 0; k < 4; k++) {
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new VarInsnNode(ILOAD, 11 + k));
                il.add(new VarInsnNode(ILOAD, 15));
                il.add(new InsnNode(IADD));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "get", "(I)B", false));
                il.add(new IntInsnNode(SIPUSH, 255));
                il.add(new InsnNode(IAND));
                if (k > 0) il.add(new InsnNode(IADD));
            }
            il.add(new VarInsnNode(ISTORE, 16));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 16));
            il.add(new InsnNode(ICONST_4));
            il.add(new InsnNode(IDIV));
            il.add(new InsnNode(I2B));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "put", "(B)Ljava/nio/ByteBuffer;", false));
            il.add(new InsnNode(POP));

            il.add(new org.objectweb.asm.tree.IincInsnNode(15, 1));
            il.add(new JumpInsnNode(GOTO, lChan));

            il.add(lChanDone);
            il.add(new FrameNode(F_FULL, 16, new Object[]{
                BBTA, "java/nio/ByteBuffer", INTEGER, PALL_CHK, INTEGER, INTEGER, "java/nio/ByteBuffer",
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
            }, 0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(8, 1));
            il.add(new JumpInsnNode(GOTO, lInner));

            il.add(lInnerDone);
            il.add(new FrameNode(F_FULL, 9, new Object[]{
                BBTA, "java/nio/ByteBuffer", INTEGER, PALL_CHK, INTEGER, INTEGER, "java/nio/ByteBuffer", INTEGER, INTEGER
            }, 0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(7, 1));
            il.add(new JumpInsnNode(GOTO, lOuter));

            il.add(lOuterDone);
            il.add(new FrameNode(F_FULL, 8, new Object[]{
                BBTA, "java/nio/ByteBuffer", INTEGER, PALL_CHK, INTEGER, INTEGER, "java/nio/ByteBuffer", INTEGER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "flip", "()Ljava/nio/ByteBuffer;", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ARETURN));
        }

        addMarker(cn);
        verifyAndWrite(p, cn);
        return 1;
    }

    // =========================================================================
    // DH 1: BlazeTextureWrapper.oalgo$release()
    // =========================================================================
    private static int patchBlazeTextureWrapper(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(BTW + ".class");
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        MethodNode rel = new MethodNode(ACC_PUBLIC, "oalgo$release", "()V", null, null);
        {
            InsnList il = rel.instructions;
            String[][] handles = {
                {"textureView", GPU_VIEW},
                {"texture", GPU_TEX},
                {"textureSampler", GPU_SAMPLER},
            };
            for (String[] h : handles) {
                LabelNode lNext = new LabelNode();
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, BTW, h[0], "L" + h[1] + ";"));
                il.add(new JumpInsnNode(IFNULL, lNext));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, BTW, h[0], "L" + h[1] + ";"));
                il.add(new MethodInsnNode(INVOKEINTERFACE, h[1], "close", "()V", true));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new InsnNode(ACONST_NULL));
                il.add(new FieldInsnNode(PUTFIELD, BTW, h[0], "L" + h[1] + ";"));
                il.add(lNext);
                il.add(new FrameNode(F_FULL, 1, new Object[]{BTW}, 0, new Object[]{}));
            }
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_M1));
            il.add(new FieldInsnNode(PUTFIELD, BTW, "width", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_M1));
            il.add(new FieldInsnNode(PUTFIELD, BTW, "height", "I"));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(rel);

        addMarker(cn);
        verifyAndWrite(p, cn);
        return 1;
    }

    // =========================================================================
    // DH 2: RenderPipelineBuilderWrapper (omit DepthStencilState when NONE && !writeDepth)
    // =========================================================================
    private static int patchRenderPipelineBuilderWrapper(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(RPBW + ".class");
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        MethodNode build = findMethod(cn, "build", "()Lcom/mojang/blaze3d/pipeline/RenderPipeline;");
        // Find the `aload_0; getfield blazePipelineBuilder; new DepthStencilState; ...; invokevirtual withDepthStencilState`
        // sequence starting right after label offset 95 (right before `new DepthStencilState`).
        boolean hooked = false;
        for (AbstractInsnNode insn = build.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                && mi.owner.equals("com/mojang/blaze3d/pipeline/RenderPipeline$Builder")
                && mi.name.equals("withDepthStencilState")
                && mi.desc.equals("(Lcom/mojang/renderpearl/api/pipeline/DepthStencilState;)Lcom/mojang/blaze3d/pipeline/RenderPipeline$Builder;")) {
                // Walk backwards to `getfield blazePipelineBuilder` before `new DepthStencilState`
                AbstractInsnNode newNode = mi.getPrevious();
                while (newNode != null && !(newNode instanceof TypeInsnNode ti && ti.getOpcode() == NEW
                    && ti.desc.equals("com/mojang/renderpearl/api/pipeline/DepthStencilState"))) {
                    newNode = newNode.getPrevious();
                }
                if (newNode == null) throw new IllegalStateException("Could not locate NEW DepthStencilState");
                AbstractInsnNode beforeDepth = newNode.getPrevious(); // getfield blazePipelineBuilder
                if (!(beforeDepth instanceof FieldInsnNode fi && fi.name.equals("blazePipelineBuilder"))) {
                    throw new IllegalStateException("Unexpected insn before NEW DepthStencilState: " + beforeDepth);
                }
                AbstractInsnNode aload0 = beforeDepth.getPrevious();

                LabelNode lWithDepth = new LabelNode();
                LabelNode lAfterDepth = new LabelNode();
                InsnList check = new InsnList();
                check.add(new VarInsnNode(ALOAD, 0));
                check.add(new FieldInsnNode(GETFIELD, RPBW, "depthTest", DEPTH_ENUM_DESC));
                check.add(new FieldInsnNode(GETSTATIC, DEPTH_ENUM, "NONE", DEPTH_ENUM_DESC));
                check.add(new JumpInsnNode(IF_ACMPNE, lWithDepth));
                check.add(new VarInsnNode(ALOAD, 0));
                check.add(new FieldInsnNode(GETFIELD, RPBW, "writeDepth", "Z"));
                check.add(new JumpInsnNode(IFNE, lWithDepth));
                // Color-only: Optional.empty() -> RenderPipeline.wantsDepthTexture() == false
                check.add(new VarInsnNode(ALOAD, 0));
                check.add(new FieldInsnNode(GETFIELD, RPBW, "blazePipelineBuilder",
                    "Lcom/mojang/blaze3d/pipeline/RenderPipeline$Builder;"));
                check.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
                check.add(new MethodInsnNode(INVOKEVIRTUAL, "com/mojang/blaze3d/pipeline/RenderPipeline$Builder",
                    "withDepthStencilState", "(Ljava/util/Optional;)Lcom/mojang/blaze3d/pipeline/RenderPipeline$Builder;", false));
                check.add(new InsnNode(POP));
                check.add(new JumpInsnNode(GOTO, lAfterDepth));
                check.add(lWithDepth);
                check.add(new FrameNode(F_FULL, 2, new Object[]{RPBW, "com/mojang/renderpearl/api/pipeline/CompareOp"}, 0, new Object[]{}));

                build.instructions.insertBefore(aload0, check);
                AbstractInsnNode popNode = mi.getNext(); // pop after withDepthStencilState
                if (popNode == null || popNode.getOpcode() != POP) {
                    throw new IllegalStateException("Expected POP after withDepthStencilState");
                }
                InsnList endLabel = new InsnList();
                endLabel.add(lAfterDepth);
                endLabel.add(new FrameNode(F_FULL, 2, new Object[]{RPBW, "com/mojang/renderpearl/api/pipeline/CompareOp"}, 0, new Object[]{}));
                build.instructions.insert(popNode, endLabel);
                hooked = true;
                break;
            }
        }
        if (!hooked) throw new IllegalStateException("Failed to hook withDepthStencilState in RenderPipelineBuilderWrapper.build");

        addMarker(cn);
        verifyAndWrite(p, cn);
        return 1;
    }

    // =========================================================================
    // DH 3: RenderPassWrapper (support color-only passes when depth == null)
    // =========================================================================
    private static int patchRenderPassWrapper(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(RPW + ".class");
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        // Add 2-arg color-only constructor: (Supplier<String>, IDhBlazeTexture)
        String ctor2Desc = "(Ljava/util/function/Supplier;" + IDH_BT_DESC + ")V";
        if (!hasMethod(cn, "<init>", ctor2Desc)) {
            MethodNode c2 = new MethodNode(ACC_PUBLIC, "<init>", ctor2Desc,
                "(Ljava/util/function/Supplier<Ljava/lang/String;>;" + IDH_BT_DESC + ")V", null);
            InsnList il = c2.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKESPECIAL, RPW, "<init>",
                "(Ljava/util/function/Supplier;" + IDH_BT_DESC + IDH_BT_DESC + ")V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(c2);
        }

        // Rewrite 3-arg constructor: if depth == null, use RenderPassLayout.simple("Color", RGBA8_UNORM, 1)
        MethodNode c3 = findMethod(cn, "<init>",
            "(Ljava/util/function/Supplier;" + IDH_BT_DESC + IDH_BT_DESC + ")V");
        clearMethod(c3);
        {
            InsnList il = c3.instructions;
            LabelNode lWithDepth = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, RPW, "ownsRenderPass", "Z"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNONNULL, lWithDepth));
            // Color-only path
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, RPW, "COMMAND_ENCODER", CMD_ENC_DESC));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new LdcInsnNode("Color"));
            il.add(new FieldInsnNode(GETSTATIC, GPU_FMT, "RGBA8_UNORM", GPU_FMT_DESC));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKESTATIC, RPL, "simple",
                "(Ljava/lang/String;" + GPU_FMT_DESC + "I)" + RPL_DESC, false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, IDH_BT, "getTextureView", "()" + GPU_VIEW_DESC, true));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CMD_ENC, "createRenderPass",
                "(Ljava/util/function/Supplier;" + RPL_DESC + GPU_VIEW_DESC + "Ljava/util/Optional;)" + RENDER_PASS_DESC, true));
            il.add(new FieldInsnNode(PUTFIELD, RPW, "renderPass", RENDER_PASS_DESC));
            il.add(new InsnNode(RETURN));
            // Original Color + Depth path
            il.add(lWithDepth);
            il.add(new FrameNode(F_FULL, 4, new Object[]{RPW, "java/util/function/Supplier", IDH_BT, IDH_BT}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, RPW, "COMMAND_ENCODER", CMD_ENC_DESC));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new LdcInsnNode("Color + Depth"));
            il.add(new FieldInsnNode(GETSTATIC, GPU_FMT, "RGBA8_UNORM", GPU_FMT_DESC));
            il.add(new InsnNode(ICONST_1));
            il.add(new TypeInsnNode(ANEWARRAY, GPU_FMT));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(GETSTATIC, GPU_FMT, "D32_FLOAT", GPU_FMT_DESC));
            il.add(new InsnNode(AASTORE));
            il.add(new MethodInsnNode(INVOKESTATIC, RPL, "simple",
                "(Ljava/lang/String;" + GPU_FMT_DESC + "[" + GPU_FMT_DESC + ")" + RPL_DESC, false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, IDH_BT, "getTextureView", "()" + GPU_VIEW_DESC, true));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, IDH_BT, "getTextureView", "()" + GPU_VIEW_DESC, true));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/OptionalDouble", "empty", "()Ljava/util/OptionalDouble;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CMD_ENC, "createRenderPass",
                "(Ljava/util/function/Supplier;" + RPL_DESC + GPU_VIEW_DESC + "Ljava/util/Optional;" + GPU_VIEW_DESC + "Ljava/util/OptionalDouble;)" + RENDER_PASS_DESC, true));
            il.add(new FieldInsnNode(PUTFIELD, RPW, "renderPass", RENDER_PASS_DESC));
            il.add(new InsnNode(RETURN));
        }

        addMarker(cn);
        verifyAndWrite(p, cn);
        return 1;
    }

    // =========================================================================
    // DH 4: Strip unused dummy depth wrapper allocation/resize from 7 Blaze renderers
    // =========================================================================
    private static int patchDummyDepthRenderer(Path dir, boolean apply, String owner, String depthField,
                                               boolean addRelease, String[] colorFields) throws Exception {
        Path p = dir.resolve(owner + ".class");
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        int nullifiedInit = 0;
        int removedResize = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD
                    && fi.owner.equals(owner) && fi.name.equals(depthField) && fi.desc.equals(BTW_DESC)) {
                    AbstractInsnNode prev1 = fi.getPrevious();
                    AbstractInsnNode prev2 = (prev1 != null) ? prev1.getPrevious() : null;
                    if (prev1 instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                        && mi.owner.equals(BTW) && mi.name.equals("createDepth")
                        && prev2 instanceof LdcInsnNode) {
                        m.instructions.remove(prev2);
                        m.instructions.remove(prev1);
                        m.instructions.insertBefore(fi, new InsnNode(ACONST_NULL));
                        nullifiedInit++;
                    }
                } else if (insn instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD
                    && fi.owner.equals(owner) && fi.name.equals(depthField) && fi.desc.equals(BTW_DESC)) {
                    AbstractInsnNode n1 = fi.getNext();
                    if (n1 instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && mi.owner.equals(BTW) && mi.name.equals("tryCreateOrResizeToScreenSize")) {
                        AbstractInsnNode aload = fi.getPrevious();
                        AbstractInsnNode n2 = n1.getNext();
                        if (aload instanceof VarInsnNode vi && vi.getOpcode() == ALOAD
                            && n2 != null && n2.getOpcode() == POP) {
                            next = n2.getNext();
                            m.instructions.remove(aload);
                            m.instructions.remove(fi);
                            m.instructions.remove(n1);
                            m.instructions.remove(n2);
                            removedResize++;
                        }
                    }
                }
                insn = next;
            }
        }
        if (nullifiedInit != 1 || removedResize != 1) {
            throw new IllegalStateException(
                owner + "." + depthField + ": expected (nullifiedInit=1, removedResize=1), got ("
                + nullifiedInit + ", " + removedResize + ")");
        }

        if (addRelease && colorFields != null && !hasMethod(cn, "oalgo$releaseTextures", "()V")) {
            MethodNode rel = new MethodNode(ACC_PUBLIC, "oalgo$releaseTextures", "()V", null, null);
            InsnList il = rel.instructions;
            for (String cf : colorFields) {
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, owner, cf, BTW_DESC));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, BTW, "oalgo$release", "()V", false));
            }
            il.add(new InsnNode(RETURN));
            cn.methods.add(rel);
        }

        addMarker(cn);
        verifyAndWrite(p, cn);
        return 1;
    }

    // =========================================================================
    // DH 5: BlazeDhFarFadeRenderer (skip dead tryInit() pipeline + VBO creation)
    // =========================================================================
    private static int patchBlazeDhFarFadeRenderer(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(FFADE + ".class");
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        MethodNode tryInit = findMethod(cn, "tryInit", "()V");
        clearMethod(tryInit);
        tryInit.instructions.add(new VarInsnNode(ALOAD, 0));
        tryInit.instructions.add(new InsnNode(ICONST_1));
        tryInit.instructions.add(new FieldInsnNode(PUTFIELD, FFADE, "init", "Z"));
        tryInit.instructions.add(new InsnNode(RETURN));

        addMarker(cn);
        verifyAndWrite(p, cn);
        return 1;
    }

    // =========================================================================
    // DH 6: BlazeDhMetaRenderer.oalgo$releaseTextures()
    // =========================================================================
    private static int patchBlazeDhMetaRenderer(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(META + ".class");
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        if (!hasMethod(cn, "oalgo$releaseTextures", "()V")) {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$releaseTextures", "()V", null, null);
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(GETSTATIC, META, "INSTANCE", "L" + META + ";"));
            il.add(new FieldInsnNode(GETFIELD, META, "dhDepthTextureWrapper", BTW_DESC));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BTW, "oalgo$release", "()V", false));
            il.add(new FieldInsnNode(GETSTATIC, META, "INSTANCE", "L" + META + ";"));
            il.add(new FieldInsnNode(GETFIELD, META, "dhColorTextureWrapper", BTW_DESC));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BTW, "oalgo$release", "()V", false));
            for (String cls : new String[]{FOG, SSAO, TAA, VFADE}) {
                il.add(new FieldInsnNode(GETSTATIC, cls, "INSTANCE", "L" + cls + ";"));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, cls, "oalgo$releaseTextures", "()V", false));
            }
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, PROXY, "activeBlazeDhDepthTextureWrapper",
                "Lcom/seibel/distanthorizons/api/interfaces/render/IDhApiBlazeTextureWrapper;"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, PROXY, "activeBlazeDhColorTextureWrapper",
                "Lcom/seibel/distanthorizons/api/interfaces/render/IDhApiBlazeTextureWrapper;"));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        addMarker(cn);
        verifyAndWrite(p, cn);
        return 1;
    }

    // =========================================================================
    // DH 7: DependencySetup (release Blaze VRAM targets when Iris API engine activates)
    // =========================================================================
    private static int patchDependencySetup(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(DEP_SETUP + ".class");
        ClassNode cn = readClass(p);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("lambda$trySetRenderDefinitionAsync$0")) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing lambda$trySetRenderDefinitionAsync$0 in DependencySetup");
        }
        // Hook right before Config$Client$Advanced$Graphics$Experimental.renderingEngine.setApiValueWithoutFiringEvents(API, source)
        // in the else (engine == EDhApiRenderingEngine.API) branch.
        boolean hooked = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                && fi.owner.equals(ENGINE_ENUM) && fi.name.equals("API")) {
                AbstractInsnNode prev = fi.getPrevious();
                if (prev instanceof FieldInsnNode fi2 && fi2.getOpcode() == GETSTATIC
                    && fi2.name.equals("renderingEngine")) {
                    target.instructions.insertBefore(fi2,
                        new MethodInsnNode(INVOKESTATIC, META, "oalgo$releaseTextures", "()V", false));
                    hooked = true;
                    break;
                }
            }
        }
        if (!hooked) {
            throw new IllegalStateException("Failed to hook API engine branch in DependencySetup.lambda$trySetRenderDefinitionAsync$0");
        }

        addMarker(cn);
        verifyAndWrite(p, cn);
        return 1;
    }
}
"""


def locate_target_jars(target: pathlib.Path) -> list[tuple[str, pathlib.Path]]:
    if target.is_file():
        name = target.name
        if name.startswith(IRIS_PREFIX) and name.endswith(".jar"):
            return [("iris", target)]
        if name.startswith(DH_PREFIX) and name.endswith(".jar"):
            return [("dh", target)]
        raise ValueError(f"Unrecognized JAR target: {target}")
    if not target.is_dir():
        raise FileNotFoundError(f"Target path not found: {target}")
    found: list[tuple[str, pathlib.Path]] = []
    for p in sorted(target.glob("*.jar")):
        if p.name.startswith(IRIS_PREFIX):
            found.append(("iris", p))
        elif p.name.startswith(DH_PREFIX):
            found.append(("dh", p))
    if not found:
        raise FileNotFoundError(f"No Iris or DistantHorizons JARs found in {target}")
    return found


def compile_patcher(work_dir: pathlib.Path) -> tuple[str, str]:
    javac_exe, java_exe = find_java_tools()
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(j) for j in asm_jars) if sys.platform == "win32" else ":".join(str(j) for j in asm_jars)
    src = work_dir / "S70DhIrisPatcher.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    proc = subprocess.run(
        [javac_exe, "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    sep = ";" if sys.platform == "win32" else ":"
    return java_exe, f"{work_dir}{sep}{asm_cp}"


def rewrite_jar_with_classes(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".s70tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            entries: dict[str, tuple[zipfile.ZipInfo, bytes]] = {}
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in entries:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                entries[info.filename] = (info, data)
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name in sorted(entries.keys()):
                info, data = entries[name]
                out_info = zipfile.ZipInfo(name, date_time=ZIP_DT)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                fn_low = name.lower()
                if info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = info.compress_type
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_suite(suite: str, jar_path: pathlib.Path, apply: bool, java_exe: str, cp: str,
              work_dir: pathlib.Path) -> int:
    classes = IRIS_CLASSES if suite == "iris" else DH_CLASSES
    extract_dir = work_dir / f"ex_{suite}_{jar_path.stem}"
    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in classes:
            if rel not in names:
                raise FileNotFoundError(f"Missing required class {rel} in {jar_path.name}")
            dst = extract_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))

    mode = "apply" if apply else "check"
    proc = subprocess.run(
        [java_exe, "-cp", cp, "S70DhIrisPatcher", suite, mode, str(extract_dir)],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if proc.stdout.strip():
        print(f"[{suite.upper()}] {jar_path.name}: {proc.stdout.strip()}")
    if proc.stderr.strip():
        print(f"[{suite.upper()}] {jar_path.name} STDERR: {proc.stderr.strip()}", file=sys.stderr)

    if not apply:
        return proc.returncode

    if proc.returncode != 0:
        raise RuntimeError(f"Patcher failed for {jar_path.name} (rc={proc.returncode})")

    applied_count = 0
    for line in proc.stdout.splitlines():
        if line.startswith("APPLIED="):
            applied_count = int(line.split("=", 1)[1])
    if applied_count == 0:
        print(f"[{suite.upper()}] {jar_path.name}: ALREADY_APPLIED (sha256={sha256_file(jar_path)})")
        return 0

    replacements = {rel: (extract_dir / rel).read_bytes() for rel in classes}
    rewrite_jar_with_classes(jar_path, replacements)
    print(f"[{suite.upper()}] {jar_path.name}: PATCHED {applied_count} classes (sha256={sha256_file(jar_path)})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reproducible ASM patcher for DH 3.4.1 + Iris 1.12.5 integration (MC 26.4 / Java 25)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="PATH", help="Read-only check on JAR or mods directory (exit 0=patched, 1=pending)")
    mode.add_argument("--apply", metavar="PATH", help="Apply patch idempotently in place to JAR or mods directory")
    args = parser.parse_args()

    apply = args.apply is not None
    target = pathlib.Path(args.apply if apply else args.check)
    try:
        targets = locate_target_jars(target)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="s70_dh_iris_") as td:
        work_dir = pathlib.Path(td)
        try:
            java_exe, cp = compile_patcher(work_dir)
            worst_rc = 0
            for suite, jar_path in targets:
                rc = run_suite(suite, jar_path, apply, java_exe, cp, work_dir)
                if rc == 2:
                    return 2
                if rc != 0:
                    worst_rc = 1
            return worst_rc
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2


if __name__ == "__main__":
    raise SystemExit(main())
