#!/usr/bin/env python3
"""Deterministic OW2 ASM bytecode patcher for CelesTech sky / Distant Horizons ordering (MC 26.4).

Root cause:
- All 9 CelesTech sky layers (CampoEstelar, CapaCometa, CapaFirmamento, CapaMeteoritos,
  CapaProfunda, CapaSol, ExplosionesCielo, FondoOptica, Planetas) hook NeoForge's
  `SubmitCustomGeometryEvent` and funnel through `DibujoCielo.sprites(SubmitCustomGeometryEvent, Consumer)`.
- Both `TiposRender.cielo` (additive) and `TiposRender.cieloOpaco` (translucent) have
  `hasBlending() == true`, so MC 26.4 `SubmitNodeCollection.submitCustomGeometry` routes them
  to `translucentCustomGeometry`, executed inside `LevelRenderer.executeClassicTransparency` /
  `executeOit`.
- Distant Horizons `MixinLevelRenderer` injects at `@At("HEAD")` of `executeClassicTransparency`
  and `executeOit` and composites DH LOD terrain onto the main color buffer with
  `withDepthWrite(false)` where MC `mainDepth == 0.0` (reverse-Z far plane).
- Immediately after HEAD, `translucentCustomGeometry` draws CelesTech's sky at
  `distanciaCielo = max(100, depthFar * 0.85)` (`depth > 0.0` in reverse-Z), which passes the
  MC depth test on every DH pixel and draws the Milky Way, stars, nebulae, and planets IN FRONT
  of Distant Horizons trees and mountains.

Fix (when shaderpack is OFF, `!CompatShaders.packActivo()`):
1. Injects helper classes `CieloSkyPass`, `CieloSkyPass$Batch`, and `CieloSkyPass$LabelSupplier`
   into `com/crist/celestech/cliente/cielo/`.
2. Intercepts `DibujoCielo.sprites(SubmitCustomGeometryEvent, Consumer)` when `!CompatShaders.packActivo()`
   to capture all CelesTech sky quads into `CieloSkyPass` (using MC 26.4's `BufferBuilder` +
   `DefaultVertexFormat.POSITION_TEX_COLOR`) instead of submitting to `SubmitNodeCollector`.
3. Hooks `SkyRendererMixin`:
   - `extractRenderState` TAIL -> `beginFrame()`
   - `prepare` TAIL -> `prepare(SkyRenderState)` [uploads vertices via 3-slot `MappableRingBuffer`
     and pre-sizes the shared quad index buffer OUTSIDE any `RenderPass`]
   - `render` INVOKE `renderSunMoonAndStars` AFTER -> `render(SkyRenderState, RenderPass)` [draws
     directly into `SkyRenderer`'s active `RenderPass` inside the `Sky` debug group, BEFORE
     `renderSkyOccluder`, BEFORE opaque terrain, and BEFORE DH composite; binds vertex/index
     buffers after `setPipeline` matching vanilla `SkyRenderer.renderStars`]
   - `close` TAIL -> `close()` [releases GPU `vboRing` without discarding captured CPU `BATCHES`
     so a mid-frame `shouldResetSkyRenderer` reset does not blank the current frame's sky].
4. When a shaderpack IS active (`CompatShaders.packActivo() == true`), `CieloSkyPass.prepare`/`render`
   early-return and CelesTech's original `SubmitNodeCollector` path runs untouched (and Bliss
   `all_vanilla_emissives.{vsh,fsh}` guards both `SPIDER_EYES` and `GLOWING` sky fragments
   against `depthtex1`, `dhDepthTex1`, and `dhDepthTex`).
5. Upgrades cleanly and idempotently from both unpatched and V1-patched `celestech-26.4.jar`.

Invariants:
- ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES / EXPAND_FRAMES)
- Explicit FrameNodes matching exact local variable slots
- Classfile major <= 69 (Java 25), verified with CheckClassAdapter + BasicVerifier
- Preserves ZIP_STORED for META-INF/jarjar/*.jar, strips .SF/.RSA/.DSA/.EC signatures
- Idempotent (--check / --apply) and deterministic (FIXED_ZIP_TIME)
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DIBUJO_CLASS = "com/crist/celestech/cliente/cielo/DibujoCielo.class"
SKY_MIXIN_CLASS = "com/crist/celestech/mixin/SkyRendererMixin.class"
HELPER_MAIN_CLASS = "com/crist/celestech/cliente/cielo/CieloSkyPass.class"
HELPER_BATCH_CLASS = "com/crist/celestech/cliente/cielo/CieloSkyPass$Batch.class"
HELPER_SUPPLIER_CLASS = "com/crist/celestech/cliente/cielo/CieloSkyPass$LabelSupplier.class"
MARKER_BYTES = b"oalgo$celestechSkyDhOrderV2"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

ASM_JAVA_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchCelestechSkyDhOrder implements Opcodes {
    private static final String MARKER_FIELD = "oalgo$celestechSkyDhOrderV2";
    private static final String OLD_MARKER_FIELD = "oalgo$celestechSkyDhOrderV1";
    private static final String CIELO_PKG = "com/crist/celestech/cliente/cielo";
    private static final String SKY_PASS = CIELO_PKG + "/CieloSkyPass";
    private static final String BATCH = CIELO_PKG + "/CieloSkyPass$Batch";
    private static final String LABEL_SUP = CIELO_PKG + "/CieloSkyPass$LabelSupplier";
    private static final String DIBUJO = CIELO_PKG + "/DibujoCielo";
    private static final String SPRITES = CIELO_PKG + "/DibujoCielo$Sprites";
    private static final String TEXTURAS = CIELO_PKG + "/TexturasCielo";
    private static final String CLAVE = CIELO_PKG + "/TexturasCielo$Clave";
    private static final String TEXTURA = CIELO_PKG + "/TexturasCielo$Textura";
    private static final String COMPAT_SHADERS = "com/crist/celestech/cliente/comun/CompatShaders";
    private static final String TIPOS_RENDER = "com/crist/celestech/cliente/comun/TiposRender";

    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String BUFFER_BUILDER = "com/mojang/blaze3d/vertex/BufferBuilder";
    private static final String BYTE_BUFFER_BUILDER = "com/mojang/blaze3d/vertex/ByteBufferBuilder";
    private static final String MESH_DATA = "com/mojang/blaze3d/vertex/MeshData";
    private static final String DRAW_STATE = "com/mojang/blaze3d/vertex/MeshData$DrawState";
    private static final String DEFAULT_VF = "com/mojang/blaze3d/vertex/DefaultVertexFormat";
    private static final String VERTEX_FORMAT = "com/mojang/blaze3d/vertex/VertexFormat";
    private static final String VERTEX_CONSUMER = "com/mojang/blaze3d/vertex/VertexConsumer";
    private static final String PRIM_TOPO = "com/mojang/renderpearl/api/pipeline/PrimitiveTopology";
    private static final String SKY_STATE = "net/minecraft/client/renderer/state/level/SkyRenderState";
    private static final String SKYBOX = "net/minecraft/world/level/dimension/DimensionType$Skybox";
    private static final String RING_BUF = "net/minecraft/client/renderer/MappableRingBuffer";
    private static final String GPU_BUF = "com/mojang/renderpearl/api/buffers/GpuBuffer";
    private static final String GPU_SLICE = "com/mojang/renderpearl/api/buffers/GpuBufferSlice";
    private static final String MAPPED_VIEW = "com/mojang/renderpearl/api/buffers/GpuBufferSlice$MappedView";
    private static final String RENDER_PASS = "com/mojang/renderpearl/api/commands/RenderPass";
    private static final String RENDER_PIPELINE = "com/mojang/blaze3d/pipeline/RenderPipeline";
    private static final String RP_BUILDER = "com/mojang/blaze3d/pipeline/RenderPipeline$Builder";
    private static final String RP_SNIPPET = "com/mojang/blaze3d/pipeline/RenderPipeline$Snippet";
    private static final String RENDER_PIPELINES = "net/minecraft/client/renderer/pipeline/RenderPipelines";
    private static final String BIND_LAYOUTS = "net/minecraft/client/renderer/BindGroupLayouts";
    private static final String BIND_LAYOUT = "com/mojang/renderpearl/api/pipeline/BindGroupLayout";
    private static final String COLOR_TARGET = "com/mojang/renderpearl/api/pipeline/ColorTargetState";
    private static final String BLEND_FN = "com/mojang/renderpearl/api/pipeline/BlendFunction";
    private static final String RENDER_SYS = "com/mojang/blaze3d/systems/RenderSystem";
    private static final String AUTO_IDX = "com/mojang/blaze3d/systems/RenderSystem$AutoStorageIndexBuffer";
    private static final String SAMPLER_CACHE = "com/mojang/blaze3d/systems/SamplerCache";
    private static final String DYN_GPU = "net/minecraft/client/renderer/DynamicGpuData";
    private static final String FILTER_MODE = "com/mojang/renderpearl/api/textures/FilterMode";
    private static final String GPU_SAMPLER = "com/mojang/renderpearl/api/textures/GpuSampler";
    private static final String GPU_TEX_VIEW = "com/mojang/renderpearl/api/textures/GpuTextureView";
    private static final String TEX_MGR = "net/minecraft/client/renderer/texture/TextureManager";
    private static final String TEX_HANDLE = "net/minecraft/client/renderer/texture/TextureHandle";
    private static final String SUBPASS = "com/mojang/renderpearl/api/pipeline/RenderPassLayout$Subpass";
    private static final String COMPILED_RP = "com/mojang/renderpearl/api/pipeline/CompiledRenderPipeline";
    private static final String INDEX_TYPE = "com/mojang/renderpearl/api/pipeline/IndexType";
    private static final String MINECRAFT = "net/minecraft/client/Minecraft";
    private static final String MAT4F = "org/joml/Matrix4f";
    private static final String VEC4F = "org/joml/Vector4f";
    private static final String CALLBACK_INFO = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("emit-helpers".equals(mode)) {
            Path outDir = Path.of(args[1]);
            byte[] batchBytes = emitBatchClass();
            verifyBytes("CieloSkyPass$Batch", batchBytes);
            Files.write(outDir.resolve("CieloSkyPass$Batch.class"), batchBytes);

            byte[] supBytes = emitLabelSupplierClass();
            verifyBytes("CieloSkyPass$LabelSupplier", supBytes);
            Files.write(outDir.resolve("CieloSkyPass$LabelSupplier.class"), supBytes);

            byte[] passBytes = emitSkyPassClass();
            verifyBytes("CieloSkyPass", passBytes);
            Files.write(outDir.resolve("CieloSkyPass.class"), passBytes);
            return;
        }
        if ("patch-dibujo".equals(mode)) {
            byte[] raw = Files.readAllBytes(Path.of(args[1]));
            byte[] out = patchDibujoCielo(raw);
            verifyBytes("DibujoCielo", out);
            Files.write(Path.of(args[2]), out);
            return;
        }
        if ("patch-mixin".equals(mode)) {
            byte[] raw = Files.readAllBytes(Path.of(args[1]));
            byte[] out = patchSkyRendererMixin(raw);
            verifyBytes("SkyRendererMixin", out);
            Files.write(Path.of(args[2]), out);
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }

    private static void verifyBytes(String name, byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        // 1. Structural & descriptor validation via CheckClassAdapter
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        // 2. Stack/local type & control-flow verification via BasicVerifier (no MC classpath required)
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            try {
                analyzer.analyze(cn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed for " + name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 1. CieloSkyPass$Batch (texId, opaca, baseVertex, indexCount)
    // -------------------------------------------------------------------------
    private static byte[] emitBatchClass() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_FINAL | ACC_SUPER, BATCH, null, "java/lang/Object", null);
        cw.visitNestHost(SKY_PASS);
        cw.visitInnerClass(BATCH, SKY_PASS, "Batch", ACC_STATIC | ACC_FINAL);
        cw.visitField(ACC_FINAL, "texId", "L" + IDENTIFIER + ";", null, null).visitEnd();
        cw.visitField(ACC_FINAL, "opaca", "Z", null, null).visitEnd();
        cw.visitField(ACC_FINAL, "baseVertex", "I", null, null).visitEnd();
        cw.visitField(ACC_FINAL, "indexCount", "I", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(0, "<init>", "(L" + IDENTIFIER + ";ZII)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(PUTFIELD, BATCH, "texId", "L" + IDENTIFIER + ";");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitFieldInsn(PUTFIELD, BATCH, "opaca", "Z");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 3);
        mv.visitFieldInsn(PUTFIELD, BATCH, "baseVertex", "I");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 4);
        mv.visitFieldInsn(PUTFIELD, BATCH, "indexCount", "I");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    // -------------------------------------------------------------------------
    // 2. CieloSkyPass$LabelSupplier implements java.util.function.Supplier
    // -------------------------------------------------------------------------
    private static byte[] emitLabelSupplierClass() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_FINAL | ACC_SUPER, LABEL_SUP, null, "java/lang/Object",
            new String[]{"java/util/function/Supplier"});
        cw.visitNestHost(SKY_PASS);
        cw.visitInnerClass(LABEL_SUP, SKY_PASS, "LabelSupplier", ACC_STATIC | ACC_FINAL);
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "label", "Ljava/lang/String;", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(0, "<init>", "(Ljava/lang/String;)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(PUTFIELD, LABEL_SUP, "label", "Ljava/lang/String;");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "get", "()Ljava/lang/Object;", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, LABEL_SUP, "label", "Ljava/lang/String;");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    // -------------------------------------------------------------------------
    // 3. CieloSkyPass (main sky pass capture/prepare/render/close helper)
    // -------------------------------------------------------------------------
    private static byte[] emitSkyPassClass() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, SKY_PASS, null, "java/lang/Object", null);
        cw.visitNestMember(BATCH);
        cw.visitNestMember(LABEL_SUP);
        cw.visitInnerClass(BATCH, SKY_PASS, "Batch", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(LABEL_SUP, SKY_PASS, "LabelSupplier", ACC_STATIC | ACC_FINAL);

        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, MARKER_FIELD, "Z", null, 1).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "BATCHES", "Ljava/util/List;", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "READY_BATCHES", "Ljava/util/List;", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "VBO_LABEL", "Ljava/util/function/Supplier;", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "DEBUG_LABEL", "Ljava/util/function/Supplier;", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "scratchBbb", "L" + BYTE_BUFFER_BUILDER + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "stagingVerts", "Ljava/nio/ByteBuffer;", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "totalVertices", "I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "maxBatchIndexCount", "I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "distanciaCielo", "F", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "vboRing", "L" + RING_BUF + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "readyVboSlice", "L" + GPU_SLICE + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "readyMaxIndexCount", "I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "pipelineAditivo", "L" + RENDER_PIPELINE + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "pipelineOpaco", "L" + RENDER_PIPELINE + ";", null, null).visitEnd();

        // <clinit>
        {
            MethodVisitor mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
            mv.visitCode();
            mv.visitTypeInsn(NEW, "java/util/ArrayList");
            mv.visitInsn(DUP);
            mv.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "BATCHES", "Ljava/util/List;");

            mv.visitTypeInsn(NEW, "java/util/ArrayList");
            mv.visitInsn(DUP);
            mv.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "READY_BATCHES", "Ljava/util/List;");

            mv.visitTypeInsn(NEW, LABEL_SUP);
            mv.visitInsn(DUP);
            mv.visitLdcInsn("celestech_sky_vbo");
            mv.visitMethodInsn(INVOKESPECIAL, LABEL_SUP, "<init>", "(Ljava/lang/String;)V", false);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "VBO_LABEL", "Ljava/util/function/Supplier;");

            mv.visitTypeInsn(NEW, LABEL_SUP);
            mv.visitInsn(DUP);
            mv.visitLdcInsn("CelesTechSky");
            mv.visitMethodInsn(INVOKESPECIAL, LABEL_SUP, "<init>", "(Ljava/lang/String;)V", false);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "DEBUG_LABEL", "Ljava/util/function/Supplier;");

            mv.visitLdcInsn(256.0f);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "distanciaCielo", "F");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // private <init>()
        {
            MethodVisitor mv = cw.visitMethod(ACC_PRIVATE, "<init>", "()V", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public static void beginFrame()
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "beginFrame", "()V", null, null);
            mv.visitCode();
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "BATCHES", "Ljava/util/List;");
            mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "clear", "()V", true);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "READY_BATCHES", "Ljava/util/List;");
            mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "clear", "()V", true);
            mv.visitInsn(ICONST_0);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "totalVertices", "I");
            mv.visitInsn(ICONST_0);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "maxBatchIndexCount", "I");
            mv.visitInsn(ICONST_0);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "readyMaxIndexCount", "I");
            mv.visitInsn(ACONST_NULL);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "readyVboSlice", "L" + GPU_SLICE + ";");
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "stagingVerts", "Ljava/nio/ByteBuffer;");
            Label noBuf = new Label();
            mv.visitJumpInsn(IFNULL, noBuf);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "stagingVerts", "Ljava/nio/ByteBuffer;");
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "clear", "()Ljava/nio/ByteBuffer;", false);
            mv.visitInsn(POP);
            mv.visitLabel(noBuf);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public static void setDistancia(float dist)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "setDistancia", "(F)V", null, null);
            mv.visitCode();
            mv.visitLdcInsn(100.0f);
            mv.visitVarInsn(FLOAD, 0);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "distanciaCielo", "F");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // private static void ensureStagingCapacity(int addBytes)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "ensureStagingCapacity", "(I)V", null, null);
            mv.visitCode();
            // slot 0: int addBytes
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "stagingVerts", "Ljava/nio/ByteBuffer;");
            mv.visitVarInsn(ASTORE, 1);
            Label hasBuf = new Label();
            mv.visitVarInsn(ALOAD, 1);
            mv.visitJumpInsn(IFNONNULL, hasBuf);
            // allocate initial max(524288, addBytes)
            mv.visitLdcInsn(524288);
            mv.visitVarInsn(ILOAD, 0);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
            mv.visitMethodInsn(INVOKESTATIC, "java/nio/ByteBuffer", "allocateDirect", "(I)Ljava/nio/ByteBuffer;", false);
            mv.visitMethodInsn(INVOKESTATIC, "java/nio/ByteOrder", "nativeOrder", "()Ljava/nio/ByteOrder;", false);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "order", "(Ljava/nio/ByteOrder;)Ljava/nio/ByteBuffer;", false);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "stagingVerts", "Ljava/nio/ByteBuffer;");
            mv.visitInsn(RETURN);

            mv.visitLabel(hasBuf);
            mv.visitFrame(F_APPEND, 1, new Object[]{"java/nio/ByteBuffer"}, 0, null);
            // if (buf.remaining() >= addBytes) return;
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "remaining", "()I", false);
            mv.visitVarInsn(ILOAD, 0);
            Label needGrow = new Label();
            mv.visitJumpInsn(IF_ICMPLT, needGrow);
            mv.visitInsn(RETURN);

            mv.visitLabel(needGrow);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            // int needed = buf.position() + addBytes;
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "position", "()I", false);
            mv.visitVarInsn(ILOAD, 0);
            mv.visitInsn(IADD);
            mv.visitVarInsn(ISTORE, 2);
            // int cap = Math.max(needed, buf.capacity() * 2);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "capacity", "()I", false);
            mv.visitInsn(ICONST_2);
            mv.visitInsn(IMUL);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
            mv.visitVarInsn(ISTORE, 3);
            // ByteBuffer grown = ByteBuffer.allocateDirect(cap).order(ByteOrder.nativeOrder());
            mv.visitVarInsn(ILOAD, 3);
            mv.visitMethodInsn(INVOKESTATIC, "java/nio/ByteBuffer", "allocateDirect", "(I)Ljava/nio/ByteBuffer;", false);
            mv.visitMethodInsn(INVOKESTATIC, "java/nio/ByteOrder", "nativeOrder", "()Ljava/nio/ByteOrder;", false);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "order", "(Ljava/nio/ByteOrder;)Ljava/nio/ByteBuffer;", false);
            mv.visitVarInsn(ASTORE, 4);
            // buf.flip(); grown.put(buf); stagingVerts = grown;
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "flip", "()Ljava/nio/ByteBuffer;", false);
            mv.visitInsn(POP);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "put", "(Ljava/nio/ByteBuffer;)Ljava/nio/ByteBuffer;", false);
            mv.visitInsn(POP);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "stagingVerts", "Ljava/nio/ByteBuffer;");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public static BufferBuilder beginBatch()
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "beginBatch", "()L" + BUFFER_BUILDER + ";", null, null);
            mv.visitCode();
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "scratchBbb", "L" + BYTE_BUFFER_BUILDER + ";");
            Label hasBbb = new Label();
            mv.visitJumpInsn(IFNONNULL, hasBbb);
            mv.visitTypeInsn(NEW, BYTE_BUFFER_BUILDER);
            mv.visitInsn(DUP);
            mv.visitLdcInsn(65536);
            mv.visitMethodInsn(INVOKESPECIAL, BYTE_BUFFER_BUILDER, "<init>", "(I)V", false);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "scratchBbb", "L" + BYTE_BUFFER_BUILDER + ";");
            mv.visitLabel(hasBbb);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitTypeInsn(NEW, BUFFER_BUILDER);
            mv.visitInsn(DUP);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "scratchBbb", "L" + BYTE_BUFFER_BUILDER + ";");
            mv.visitFieldInsn(GETSTATIC, PRIM_TOPO, "QUADS", "L" + PRIM_TOPO + ";");
            mv.visitFieldInsn(GETSTATIC, DEFAULT_VF, "POSITION_TEX_COLOR", "L" + VERTEX_FORMAT + ";");
            mv.visitMethodInsn(INVOKESPECIAL, BUFFER_BUILDER, "<init>",
                "(L" + BYTE_BUFFER_BUILDER + ";L" + PRIM_TOPO + ";L" + VERTEX_FORMAT + ";)V", false);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public static void endBatch(BufferBuilder bb, Identifier texId, boolean opaca)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "endBatch",
                "(L" + BUFFER_BUILDER + ";L" + IDENTIFIER + ";Z)V", null, null);
            mv.visitCode();
            // slot 0: bb, slot 1: texId, slot 2: opaca
            mv.visitVarInsn(ALOAD, 0);
            mv.visitMethodInsn(INVOKEVIRTUAL, BUFFER_BUILDER, "build", "()L" + MESH_DATA + ";", false);
            mv.visitVarInsn(ASTORE, 3); // mesh
            Label nullMesh = new Label();
            mv.visitVarInsn(ALOAD, 3);
            mv.visitJumpInsn(IFNULL, nullMesh);

            Label tryStart = new Label();
            Label tryEnd = new Label();
            Label catchBlock = new Label();
            mv.visitTryCatchBlock(tryStart, tryEnd, catchBlock, null);

            mv.visitLabel(tryStart);
            mv.visitVarInsn(ALOAD, 3);
            mv.visitMethodInsn(INVOKEVIRTUAL, MESH_DATA, "vertexBuffer", "()Ljava/nio/ByteBuffer;", false);
            mv.visitVarInsn(ASTORE, 4); // src
            mv.visitVarInsn(ALOAD, 3);
            mv.visitMethodInsn(INVOKEVIRTUAL, MESH_DATA, "drawState", "()L" + DRAW_STATE + ";", false);
            mv.visitMethodInsn(INVOKEVIRTUAL, DRAW_STATE, "vertexCount", "()I", false);
            mv.visitVarInsn(ISTORE, 5); // vCount

            Label skipEmit = new Label();
            mv.visitVarInsn(ALOAD, 4);
            mv.visitJumpInsn(IFNULL, skipEmit);
            mv.visitVarInsn(ILOAD, 5);
            mv.visitInsn(ICONST_4);
            mv.visitJumpInsn(IF_ICMPLT, skipEmit);

            mv.visitVarInsn(ALOAD, 4);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "remaining", "()I", false);
            mv.visitVarInsn(ISTORE, 6); // bytes
            mv.visitVarInsn(ILOAD, 6);
            mv.visitJumpInsn(IFLE, skipEmit);

            mv.visitVarInsn(ILOAD, 6);
            mv.visitMethodInsn(INVOKESTATIC, SKY_PASS, "ensureStagingCapacity", "(I)V", false);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "stagingVerts", "Ljava/nio/ByteBuffer;");
            mv.visitVarInsn(ALOAD, 4);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "put", "(Ljava/nio/ByteBuffer;)Ljava/nio/ByteBuffer;", false);
            mv.visitInsn(POP);

            // int idxCount = (vCount / 4) * 6;
            mv.visitVarInsn(ILOAD, 5);
            mv.visitInsn(ICONST_4);
            mv.visitInsn(IDIV);
            mv.visitIntInsn(BIPUSH, 6);
            mv.visitInsn(IMUL);
            mv.visitVarInsn(ISTORE, 7); // idxCount

            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "BATCHES", "Ljava/util/List;");
            mv.visitTypeInsn(NEW, BATCH);
            mv.visitInsn(DUP);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "totalVertices", "I");
            mv.visitVarInsn(ILOAD, 7);
            mv.visitMethodInsn(INVOKESPECIAL, BATCH, "<init>", "(L" + IDENTIFIER + ";ZII)V", false);
            mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
            mv.visitInsn(POP);

            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "totalVertices", "I");
            mv.visitVarInsn(ILOAD, 5);
            mv.visitInsn(IADD);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "totalVertices", "I");

            mv.visitVarInsn(ILOAD, 7);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "maxBatchIndexCount", "I");
            mv.visitJumpInsn(IF_ICMPLE, skipEmit);
            mv.visitVarInsn(ILOAD, 7);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "maxBatchIndexCount", "I");

            mv.visitLabel(skipEmit);
            mv.visitFrame(F_FULL, 6, new Object[]{BUFFER_BUILDER, IDENTIFIER, INTEGER, MESH_DATA, "java/nio/ByteBuffer", INTEGER}, 0, new Object[]{});
            mv.visitLabel(tryEnd);
            mv.visitVarInsn(ALOAD, 3);
            mv.visitMethodInsn(INVOKEVIRTUAL, MESH_DATA, "close", "()V", false);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "scratchBbb", "L" + BYTE_BUFFER_BUILDER + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, BYTE_BUFFER_BUILDER, "clear", "()V", false);
            mv.visitInsn(RETURN);

            mv.visitLabel(catchBlock);
            mv.visitFrame(F_FULL, 4, new Object[]{BUFFER_BUILDER, IDENTIFIER, INTEGER, MESH_DATA}, 1, new Object[]{"java/lang/Throwable"});
            mv.visitVarInsn(ASTORE, 4);
            mv.visitVarInsn(ALOAD, 3);
            mv.visitMethodInsn(INVOKEVIRTUAL, MESH_DATA, "close", "()V", false);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "scratchBbb", "L" + BYTE_BUFFER_BUILDER + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, BYTE_BUFFER_BUILDER, "clear", "()V", false);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitInsn(ATHROW);

            mv.visitLabel(nullMesh);
            mv.visitFrame(F_FULL, 4, new Object[]{BUFFER_BUILDER, IDENTIFIER, INTEGER, MESH_DATA}, 0, new Object[]{});
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "scratchBbb", "L" + BYTE_BUFFER_BUILDER + ";");
            Label noScratch = new Label();
            mv.visitJumpInsn(IFNULL, noScratch);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "scratchBbb", "L" + BYTE_BUFFER_BUILDER + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, BYTE_BUFFER_BUILDER, "clear", "()V", false);
            mv.visitLabel(noScratch);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // private static void ensureVboRing(int byteLen)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "ensureVboRing", "(I)V", null, null);
            mv.visitCode();
            // slot 0: int byteLen
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "vboRing", "L" + RING_BUF + ";");
            mv.visitVarInsn(ASTORE, 1);
            Label allocNew = new Label();
            mv.visitVarInsn(ALOAD, 1);
            mv.visitJumpInsn(IFNULL, allocNew);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, RING_BUF, "size", "()I", false);
            mv.visitVarInsn(ILOAD, 0);
            Label growOld = new Label();
            mv.visitJumpInsn(IF_ICMPLT, growOld);
            mv.visitInsn(RETURN);

            mv.visitLabel(growOld);
            mv.visitFrame(F_APPEND, 1, new Object[]{RING_BUF}, 0, null);
            // Await all 3 ring fences before closing old ring
            mv.visitInsn(ICONST_0);
            mv.visitVarInsn(ISTORE, 2);
            Label loopHdr = new Label();
            Label loopEnd = new Label();
            mv.visitLabel(loopHdr);
            mv.visitFrame(F_APPEND, 1, new Object[]{INTEGER}, 0, null);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitInsn(ICONST_3);
            mv.visitJumpInsn(IF_ICMPGE, loopEnd);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, RING_BUF, "rotate", "()V", false);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, RING_BUF, "currentBuffer", "()L" + GPU_BUF + ";", false);
            mv.visitInsn(POP);
            mv.visitIincInsn(2, 1);
            mv.visitJumpInsn(GOTO, loopHdr);
            mv.visitLabel(loopEnd);
            mv.visitFrame(F_CHOP, 1, null, 0, null);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, RING_BUF, "size", "()I", false);
            mv.visitInsn(ICONST_2);
            mv.visitInsn(IMUL);
            mv.visitVarInsn(ILOAD, 0);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
            mv.visitVarInsn(ISTORE, 2);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, RING_BUF, "close", "()V", false);
            mv.visitTypeInsn(NEW, RING_BUF);
            mv.visitInsn(DUP);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "VBO_LABEL", "Ljava/util/function/Supplier;");
            mv.visitIntInsn(BIPUSH, 34); // USAGE_VERTEX (32) | USAGE_MAP_WRITE (2)
            mv.visitVarInsn(ILOAD, 2);
            mv.visitMethodInsn(INVOKESPECIAL, RING_BUF, "<init>", "(Ljava/util/function/Supplier;II)V", false);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "vboRing", "L" + RING_BUF + ";");
            mv.visitInsn(RETURN);

            mv.visitLabel(allocNew);
            mv.visitFrame(F_FULL, 2, new Object[]{INTEGER, RING_BUF}, 0, new Object[]{});
            mv.visitTypeInsn(NEW, RING_BUF);
            mv.visitInsn(DUP);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "VBO_LABEL", "Ljava/util/function/Supplier;");
            mv.visitIntInsn(BIPUSH, 34); // USAGE_VERTEX | USAGE_MAP_WRITE
            mv.visitLdcInsn(2097152); // 2 MB initial
            mv.visitVarInsn(ILOAD, 0);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
            mv.visitMethodInsn(INVOKESPECIAL, RING_BUF, "<init>", "(Ljava/util/function/Supplier;II)V", false);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "vboRing", "L" + RING_BUF + ";");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public static void prepare(SkyRenderState state)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "prepare", "(L" + SKY_STATE + ";)V", null, null);
            mv.visitCode();
            // slot 0: SkyRenderState state
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "READY_BATCHES", "Ljava/util/List;");
            mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "clear", "()V", true);
            mv.visitInsn(ACONST_NULL);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "readyVboSlice", "L" + GPU_SLICE + ";");
            mv.visitInsn(ICONST_0);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "readyMaxIndexCount", "I");

            Label retEarly = new Label();
            mv.visitMethodInsn(INVOKESTATIC, COMPAT_SHADERS, "packActivo", "()Z", false);
            mv.visitJumpInsn(IFNE, retEarly);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitJumpInsn(IFNULL, retEarly);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_STATE, "skybox", "L" + SKYBOX + ";");
            mv.visitFieldInsn(GETSTATIC, SKYBOX, "OVERWORLD", "L" + SKYBOX + ";");
            mv.visitJumpInsn(IF_ACMPNE, retEarly);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "BATCHES", "Ljava/util/List;");
            mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true);
            mv.visitJumpInsn(IFNE, retEarly);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "totalVertices", "I");
            mv.visitJumpInsn(IFLE, retEarly);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "stagingVerts", "Ljava/nio/ByteBuffer;");
            mv.visitVarInsn(ASTORE, 1); // src
            mv.visitVarInsn(ALOAD, 1);
            mv.visitJumpInsn(IFNULL, retEarly);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "position", "()I", false);
            mv.visitVarInsn(ISTORE, 2); // byteLen
            mv.visitVarInsn(ILOAD, 2);
            mv.visitJumpInsn(IFLE, retEarly);

            mv.visitVarInsn(ILOAD, 2);
            mv.visitMethodInsn(INVOKESTATIC, SKY_PASS, "ensureVboRing", "(I)V", false);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "vboRing", "L" + RING_BUF + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, RING_BUF, "rotate", "()V", false);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "vboRing", "L" + RING_BUF + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, RING_BUF, "currentBuffer", "()L" + GPU_BUF + ";", false);
            mv.visitVarInsn(ASTORE, 3); // buf

            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "flip", "()Ljava/nio/ByteBuffer;", false);
            mv.visitInsn(POP);

            mv.visitVarInsn(ALOAD, 3);
            mv.visitInsn(ICONST_0);
            mv.visitInsn(ICONST_1);
            mv.visitMethodInsn(INVOKEINTERFACE, GPU_BUF, "map", "(ZZ)L" + MAPPED_VIEW + ";", true);
            mv.visitVarInsn(ASTORE, 4); // view

            Label tryS = new Label(), tryE = new Label(), catchB = new Label();
            mv.visitTryCatchBlock(tryS, tryE, catchB, null);
            mv.visitLabel(tryS);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitMethodInsn(INVOKEVIRTUAL, MAPPED_VIEW, "data", "()Ljava/nio/ByteBuffer;", false);
            mv.visitVarInsn(ASTORE, 5); // dst
            mv.visitVarInsn(ALOAD, 5);
            mv.visitInsn(ICONST_0);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "position", "(I)Ljava/nio/ByteBuffer;", false);
            mv.visitInsn(POP);
            mv.visitVarInsn(ALOAD, 5);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "put", "(Ljava/nio/ByteBuffer;)Ljava/nio/ByteBuffer;", false);
            mv.visitInsn(POP);
            mv.visitLabel(tryE);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitMethodInsn(INVOKEVIRTUAL, MAPPED_VIEW, "close", "()V", false);
            Label afterMap = new Label();
            mv.visitJumpInsn(GOTO, afterMap);

            mv.visitLabel(catchB);
            mv.visitFrame(F_FULL, 5, new Object[]{SKY_STATE, "java/nio/ByteBuffer", INTEGER, GPU_BUF, MAPPED_VIEW}, 1, new Object[]{"java/lang/Throwable"});
            mv.visitVarInsn(ASTORE, 5);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitMethodInsn(INVOKEVIRTUAL, MAPPED_VIEW, "close", "()V", false);
            mv.visitVarInsn(ALOAD, 5);
            mv.visitInsn(ATHROW);

            mv.visitLabel(afterMap);
            mv.visitFrame(F_FULL, 4, new Object[]{SKY_STATE, "java/nio/ByteBuffer", INTEGER, GPU_BUF}, 0, new Object[]{});
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/nio/ByteBuffer", "clear", "()Ljava/nio/ByteBuffer;", false);
            mv.visitInsn(POP);

            mv.visitVarInsn(ALOAD, 3);
            mv.visitInsn(LCONST_0);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitInsn(I2L);
            mv.visitMethodInsn(INVOKEINTERFACE, GPU_BUF, "slice", "(JJ)L" + GPU_SLICE + ";", true);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "readyVboSlice", "L" + GPU_SLICE + ";");

            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "READY_BATCHES", "Ljava/util/List;");
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "BATCHES", "Ljava/util/List;");
            mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "addAll", "(Ljava/util/Collection;)Z", true);
            mv.visitInsn(POP);

            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "maxBatchIndexCount", "I");
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "readyMaxIndexCount", "I");

            // Pre-size shared sequential quad index buffer OUTSIDE RenderPass!
            mv.visitFieldInsn(GETSTATIC, PRIM_TOPO, "QUADS", "L" + PRIM_TOPO + ";");
            mv.visitMethodInsn(INVOKESTATIC, RENDER_SYS, "getSequentialBuffer", "(L" + PRIM_TOPO + ";)L" + AUTO_IDX + ";", false);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "readyMaxIndexCount", "I");
            mv.visitMethodInsn(INVOKEVIRTUAL, AUTO_IDX, "getBuffer", "(I)L" + GPU_BUF + ";", false);
            mv.visitInsn(POP);

            mv.visitLabel(retEarly);
            mv.visitFrame(F_FULL, 1, new Object[]{SKY_STATE}, 0, new Object[]{});
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // private static RenderPipeline buildPipeline(String location, BlendFunction blend)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "buildPipeline",
                "(Ljava/lang/String;L" + BLEND_FN + ";)L" + RENDER_PIPELINE + ";", null, null);
            mv.visitCode();
            mv.visitInsn(ICONST_1);
            mv.visitTypeInsn(ANEWARRAY, RP_SNIPPET);
            mv.visitInsn(DUP);
            mv.visitInsn(ICONST_0);
            mv.visitFieldInsn(GETSTATIC, RENDER_PIPELINES, "GLOBALS_SNIPPET", "L" + RP_SNIPPET + ";");
            mv.visitInsn(AASTORE);
            mv.visitMethodInsn(INVOKESTATIC, RENDER_PIPELINE, "builder", "([L" + RP_SNIPPET + ";)L" + RP_BUILDER + ";", false);
            mv.visitFieldInsn(GETSTATIC, BIND_LAYOUTS, "PROJECTION", "L" + BIND_LAYOUT + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, RP_BUILDER, "withBindGroupLayout", "(L" + BIND_LAYOUT + ";)L" + RP_BUILDER + ";", false);
            mv.visitFieldInsn(GETSTATIC, BIND_LAYOUTS, "DYNAMIC_TRANSFORMS", "L" + BIND_LAYOUT + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, RP_BUILDER, "withBindGroupLayout", "(L" + BIND_LAYOUT + ";)L" + RP_BUILDER + ";", false);
            mv.visitFieldInsn(GETSTATIC, BIND_LAYOUTS, "SAMPLER0", "L" + BIND_LAYOUT + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, RP_BUILDER, "withBindGroupLayout", "(L" + BIND_LAYOUT + ";)L" + RP_BUILDER + ";", false);
            mv.visitLdcInsn("core/position_tex_color");
            mv.visitMethodInsn(INVOKEVIRTUAL, RP_BUILDER, "withVertexShader", "(Ljava/lang/String;)L" + RP_BUILDER + ";", false);
            mv.visitLdcInsn("core/position_tex_color");
            mv.visitMethodInsn(INVOKEVIRTUAL, RP_BUILDER, "withFragmentShader", "(Ljava/lang/String;)L" + RP_BUILDER + ";", false);
            mv.visitTypeInsn(NEW, COLOR_TARGET);
            mv.visitInsn(DUP);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKESPECIAL, COLOR_TARGET, "<init>", "(L" + BLEND_FN + ";)V", false);
            mv.visitMethodInsn(INVOKEVIRTUAL, RP_BUILDER, "withColorTargetState", "(L" + COLOR_TARGET + ";)L" + RP_BUILDER + ";", false);
            mv.visitInsn(ICONST_0);
            mv.visitMethodInsn(INVOKEVIRTUAL, RP_BUILDER, "withCull", "(Z)L" + RP_BUILDER + ";", false);
            mv.visitInsn(ICONST_0);
            mv.visitFieldInsn(GETSTATIC, DEFAULT_VF, "POSITION_TEX_COLOR", "L" + VERTEX_FORMAT + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, RP_BUILDER, "withVertexBinding", "(IL" + VERTEX_FORMAT + ";)L" + RP_BUILDER + ";", false);
            mv.visitFieldInsn(GETSTATIC, PRIM_TOPO, "QUADS", "L" + PRIM_TOPO + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, RP_BUILDER, "withPrimitiveTopology", "(L" + PRIM_TOPO + ";)L" + RP_BUILDER + ";", false);
            mv.visitLdcInsn("celestech");
            mv.visitVarInsn(ALOAD, 0);
            mv.visitMethodInsn(INVOKESTATIC, IDENTIFIER, "fromNamespaceAndPath",
                "(Ljava/lang/String;Ljava/lang/String;)L" + IDENTIFIER + ";", false);
            mv.visitMethodInsn(INVOKEVIRTUAL, RP_BUILDER, "withLocation", "(L" + IDENTIFIER + ";)L" + RP_BUILDER + ";", false);
            mv.visitMethodInsn(INVOKEVIRTUAL, RP_BUILDER, "build", "()L" + RENDER_PIPELINE + ";", false);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public static void render(SkyRenderState state, RenderPass renderPass)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "render",
                "(L" + SKY_STATE + ";L" + RENDER_PASS + ";)V", null, null);
            mv.visitCode();
            // slot 0: state, slot 1: renderPass
            Label retEarly = new Label();
            mv.visitMethodInsn(INVOKESTATIC, COMPAT_SHADERS, "packActivo", "()Z", false);
            mv.visitJumpInsn(IFNE, retEarly);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "readyVboSlice", "L" + GPU_SLICE + ";");
            mv.visitVarInsn(ASTORE, 2); // vboSlice
            mv.visitVarInsn(ALOAD, 2);
            mv.visitJumpInsn(IFNULL, retEarly);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "READY_BATCHES", "Ljava/util/List;");
            mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true);
            mv.visitJumpInsn(IFNE, retEarly);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitJumpInsn(IFNULL, retEarly);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_STATE, "skybox", "L" + SKYBOX + ";");
            mv.visitFieldInsn(GETSTATIC, SKYBOX, "OVERWORLD", "L" + SKYBOX + ";");
            mv.visitJumpInsn(IF_ACMPNE, retEarly);

            // Lazy-init pipelines
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "pipelineAditivo", "L" + RENDER_PIPELINE + ";");
            Label hasPipes = new Label();
            mv.visitJumpInsn(IFNONNULL, hasPipes);
            mv.visitLdcInsn("pipeline/cielo_sky_aditivo");
            mv.visitFieldInsn(GETSTATIC, BLEND_FN, "LIGHTNING", "L" + BLEND_FN + ";");
            mv.visitMethodInsn(INVOKESTATIC, SKY_PASS, "buildPipeline", "(Ljava/lang/String;L" + BLEND_FN + ";)L" + RENDER_PIPELINE + ";", false);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "pipelineAditivo", "L" + RENDER_PIPELINE + ";");
            mv.visitLdcInsn("pipeline/cielo_sky_opaco");
            mv.visitFieldInsn(GETSTATIC, BLEND_FN, "TRANSLUCENT", "L" + BLEND_FN + ";");
            mv.visitMethodInsn(INVOKESTATIC, SKY_PASS, "buildPipeline", "(Ljava/lang/String;L" + BLEND_FN + ";)L" + RENDER_PIPELINE + ";", false);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "pipelineOpaco", "L" + RENDER_PIPELINE + ";");

            mv.visitLabel(hasPipes);
            mv.visitFrame(F_FULL, 3, new Object[]{SKY_STATE, RENDER_PASS, GPU_SLICE}, 0, new Object[]{});

            // Matrix4f mvm = RenderSystem.getModelViewMatrixCopy().scale(distanciaCielo);
            mv.visitMethodInsn(INVOKESTATIC, RENDER_SYS, "getModelViewMatrixCopy", "()L" + MAT4F + ";", false);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "distanciaCielo", "F");
            mv.visitMethodInsn(INVOKEVIRTUAL, MAT4F, "scale", "(F)L" + MAT4F + ";", false);
            mv.visitVarInsn(ASTORE, 3); // mvm

            // GpuBufferSlice dynUniform = RenderSystem.getDynamicUniforms().writeTransform(mvm, new Vector4f(1,1,1,1));
            mv.visitMethodInsn(INVOKESTATIC, RENDER_SYS, "getDynamicUniforms", "()L" + DYN_GPU + ";", false);
            mv.visitVarInsn(ALOAD, 3);
            mv.visitTypeInsn(NEW, VEC4F);
            mv.visitInsn(DUP);
            mv.visitInsn(FCONST_1);
            mv.visitInsn(FCONST_1);
            mv.visitInsn(FCONST_1);
            mv.visitInsn(FCONST_1);
            mv.visitMethodInsn(INVOKESPECIAL, VEC4F, "<init>", "(FFFF)V", false);
            mv.visitMethodInsn(INVOKEVIRTUAL, DYN_GPU, "writeTransform", "(L" + MAT4F + ";L" + VEC4F + ";)L" + GPU_SLICE + ";", false);
            mv.visitVarInsn(ASTORE, 4); // dynUniform

            // GpuSampler linearSampler = RenderSystem.getSamplerCache().getClampToEdge(FilterMode.LINEAR);
            mv.visitMethodInsn(INVOKESTATIC, RENDER_SYS, "getSamplerCache", "()L" + SAMPLER_CACHE + ";", false);
            mv.visitFieldInsn(GETSTATIC, FILTER_MODE, "LINEAR", "L" + FILTER_MODE + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, SAMPLER_CACHE, "getClampToEdge", "(L" + FILTER_MODE + ";)L" + GPU_SAMPLER + ";", false);
            mv.visitVarInsn(ASTORE, 5); // linearSampler

            // AutoStorageIndexBuffer seq = RenderSystem.getSequentialBuffer(QUADS);
            mv.visitFieldInsn(GETSTATIC, PRIM_TOPO, "QUADS", "L" + PRIM_TOPO + ";");
            mv.visitMethodInsn(INVOKESTATIC, RENDER_SYS, "getSequentialBuffer", "(L" + PRIM_TOPO + ";)L" + AUTO_IDX + ";", false);
            mv.visitVarInsn(ASTORE, 6); // seq
            mv.visitVarInsn(ALOAD, 6);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "readyMaxIndexCount", "I");
            mv.visitMethodInsn(INVOKEVIRTUAL, AUTO_IDX, "getBuffer", "(I)L" + GPU_BUF + ";", false);
            mv.visitVarInsn(ASTORE, 7); // idxBuf

            // TextureManager texMgr = Minecraft.getInstance().getTextureManager();
            mv.visitMethodInsn(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false);
            mv.visitMethodInsn(INVOKEVIRTUAL, MINECRAFT, "getTextureManager", "()L" + TEX_MGR + ";", false);
            mv.visitVarInsn(ASTORE, 8); // texMgr

            // Subpass subpass = renderPass.activeSubpass();
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEINTERFACE, RENDER_PASS, "activeSubpass", "()L" + SUBPASS + ";", true);
            mv.visitVarInsn(ASTORE, 9); // subpass

            mv.visitInsn(ACONST_NULL);
            mv.visitVarInsn(ASTORE, 10); // compAdd
            mv.visitInsn(ACONST_NULL);
            mv.visitVarInsn(ASTORE, 11); // compOpa
            mv.visitInsn(ICONST_M1);
            mv.visitVarInsn(ISTORE, 12); // lastMode

            mv.visitVarInsn(ALOAD, 1);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "DEBUG_LABEL", "Ljava/util/function/Supplier;");
            mv.visitMethodInsn(INVOKEINTERFACE, RENDER_PASS, "pushDebugGroup", "(Ljava/util/function/Supplier;)V", true);

            Label tryS = new Label(), tryE = new Label(), catchB = new Label();
            mv.visitTryCatchBlock(tryS, tryE, catchB, null);

            mv.visitLabel(tryS);
            // for (int i = 0; i < READY_BATCHES.size(); i++)
            mv.visitInsn(ICONST_0);
            mv.visitVarInsn(ISTORE, 13); // i
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "READY_BATCHES", "Ljava/util/List;");
            mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "size", "()I", true);
            mv.visitVarInsn(ISTORE, 14); // n

            Label loopHdr = new Label();
            Label loopEnd = new Label();
            Label loopNext = new Label();

            mv.visitLabel(loopHdr);
            mv.visitFrame(F_FULL, 15, new Object[]{
                SKY_STATE, RENDER_PASS, GPU_SLICE, MAT4F, GPU_SLICE, GPU_SAMPLER,
                AUTO_IDX, GPU_BUF, TEX_MGR, SUBPASS, COMPILED_RP, COMPILED_RP,
                INTEGER, INTEGER, INTEGER
            }, 0, new Object[]{});
            mv.visitVarInsn(ILOAD, 13);
            mv.visitVarInsn(ILOAD, 14);
            mv.visitJumpInsn(IF_ICMPGE, loopEnd);

            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "READY_BATCHES", "Ljava/util/List;");
            mv.visitVarInsn(ILOAD, 13);
            mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true);
            mv.visitTypeInsn(CHECKCAST, BATCH);
            mv.visitVarInsn(ASTORE, 15); // b

            mv.visitVarInsn(ALOAD, 8);
            mv.visitVarInsn(ALOAD, 15);
            mv.visitFieldInsn(GETFIELD, BATCH, "texId", "L" + IDENTIFIER + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, TEX_MGR, "getTexture", "(L" + IDENTIFIER + ";)L" + TEX_HANDLE + ";", false);
            mv.visitVarInsn(ASTORE, 16); // th
            mv.visitVarInsn(ALOAD, 16);
            mv.visitJumpInsn(IFNULL, loopNext);
            mv.visitVarInsn(ALOAD, 16);
            mv.visitMethodInsn(INVOKEINTERFACE, TEX_HANDLE, "textureView", "()L" + GPU_TEX_VIEW + ";", true);
            mv.visitVarInsn(ASTORE, 17); // tv
            mv.visitVarInsn(ALOAD, 17);
            mv.visitJumpInsn(IFNULL, loopNext);

            // int mode = b.opaca ? 1 : 0;
            mv.visitVarInsn(ALOAD, 15);
            mv.visitFieldInsn(GETFIELD, BATCH, "opaca", "Z");
            mv.visitVarInsn(ISTORE, 18); // mode (0 or 1)
            Label samePipe = new Label();
            mv.visitVarInsn(ILOAD, 18);
            mv.visitVarInsn(ILOAD, 12);
            mv.visitJumpInsn(IF_ICMPEQ, samePipe);

            Label useAdd = new Label();
            Label havePipe = new Label();
            mv.visitVarInsn(ILOAD, 18);
            mv.visitJumpInsn(IFEQ, useAdd);
            // opaque pipeline
            mv.visitVarInsn(ALOAD, 11);
            Label opaReady = new Label();
            mv.visitJumpInsn(IFNONNULL, opaReady);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "pipelineOpaco", "L" + RENDER_PIPELINE + ";");
            mv.visitVarInsn(ALOAD, 9);
            mv.visitMethodInsn(INVOKESTATIC, RENDER_SYS, "getCompiledPipeline", "(L" + RENDER_PIPELINE + ";L" + SUBPASS + ";)L" + COMPILED_RP + ";", false);
            mv.visitVarInsn(ASTORE, 11);
            mv.visitLabel(opaReady);
            mv.visitFrame(F_FULL, 19, new Object[]{
                SKY_STATE, RENDER_PASS, GPU_SLICE, MAT4F, GPU_SLICE, GPU_SAMPLER,
                AUTO_IDX, GPU_BUF, TEX_MGR, SUBPASS, COMPILED_RP, COMPILED_RP,
                INTEGER, INTEGER, INTEGER, BATCH, TEX_HANDLE, GPU_TEX_VIEW, INTEGER
            }, 0, new Object[]{});
            mv.visitVarInsn(ALOAD, 11);
            mv.visitJumpInsn(GOTO, havePipe);

            mv.visitLabel(useAdd);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(ALOAD, 10);
            Label addReady = new Label();
            mv.visitJumpInsn(IFNONNULL, addReady);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "pipelineAditivo", "L" + RENDER_PIPELINE + ";");
            mv.visitVarInsn(ALOAD, 9);
            mv.visitMethodInsn(INVOKESTATIC, RENDER_SYS, "getCompiledPipeline", "(L" + RENDER_PIPELINE + ";L" + SUBPASS + ";)L" + COMPILED_RP + ";", false);
            mv.visitVarInsn(ASTORE, 10);
            mv.visitLabel(addReady);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(ALOAD, 10);

            mv.visitLabel(havePipe);
            mv.visitFrame(F_SAME1, 0, null, 1, new Object[]{COMPILED_RP});
            mv.visitVarInsn(ASTORE, 19); // cp
            mv.visitVarInsn(ALOAD, 1);
            mv.visitVarInsn(ALOAD, 19);
            mv.visitMethodInsn(INVOKEINTERFACE, RENDER_PASS, "setPipeline", "(L" + COMPILED_RP + ";)V", true);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKESTATIC, RENDER_SYS, "bindDefaultUniforms", "(L" + RENDER_PASS + ";)V", false);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitLdcInsn("DynamicTransforms");
            mv.visitVarInsn(ALOAD, 4);
            mv.visitMethodInsn(INVOKEINTERFACE, RENDER_PASS, "setUniform", "(Ljava/lang/String;L" + GPU_SLICE + ";)V", true);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitInsn(ICONST_0);
            mv.visitVarInsn(ALOAD, 2);
            mv.visitMethodInsn(INVOKEINTERFACE, RENDER_PASS, "setVertexBuffer", "(IL" + GPU_SLICE + ";)V", true);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitVarInsn(ALOAD, 7);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitMethodInsn(INVOKEVIRTUAL, AUTO_IDX, "type", "()L" + INDEX_TYPE + ";", false);
            mv.visitMethodInsn(INVOKEINTERFACE, RENDER_PASS, "setIndexBuffer", "(L" + GPU_BUF + ";L" + INDEX_TYPE + ";)V", true);
            mv.visitVarInsn(ILOAD, 18);
            mv.visitVarInsn(ISTORE, 12);

            mv.visitLabel(samePipe);
            mv.visitFrame(F_FULL, 19, new Object[]{
                SKY_STATE, RENDER_PASS, GPU_SLICE, MAT4F, GPU_SLICE, GPU_SAMPLER,
                AUTO_IDX, GPU_BUF, TEX_MGR, SUBPASS, COMPILED_RP, COMPILED_RP,
                INTEGER, INTEGER, INTEGER, BATCH, TEX_HANDLE, GPU_TEX_VIEW, INTEGER
            }, 0, new Object[]{});
            mv.visitVarInsn(ALOAD, 1);
            mv.visitLdcInsn("Sampler0");
            mv.visitVarInsn(ALOAD, 17);
            mv.visitVarInsn(ALOAD, 5);
            mv.visitMethodInsn(INVOKEINTERFACE, RENDER_PASS, "setUniform",
                "(Ljava/lang/String;L" + GPU_TEX_VIEW + ";L" + GPU_SAMPLER + ";)V", true);

            mv.visitVarInsn(ALOAD, 1);
            mv.visitVarInsn(ALOAD, 15);
            mv.visitFieldInsn(GETFIELD, BATCH, "indexCount", "I");
            mv.visitInsn(ICONST_1);
            mv.visitInsn(ICONST_0);
            mv.visitVarInsn(ALOAD, 15);
            mv.visitFieldInsn(GETFIELD, BATCH, "baseVertex", "I");
            mv.visitInsn(ICONST_0);
            mv.visitMethodInsn(INVOKEINTERFACE, RENDER_PASS, "drawIndexed", "(IIIII)V", true);

            mv.visitLabel(loopNext);
            mv.visitFrame(F_FULL, 15, new Object[]{
                SKY_STATE, RENDER_PASS, GPU_SLICE, MAT4F, GPU_SLICE, GPU_SAMPLER,
                AUTO_IDX, GPU_BUF, TEX_MGR, SUBPASS, COMPILED_RP, COMPILED_RP,
                INTEGER, INTEGER, INTEGER
            }, 0, new Object[]{});
            mv.visitIincInsn(13, 1);
            mv.visitJumpInsn(GOTO, loopHdr);

            mv.visitLabel(loopEnd);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitLabel(tryE);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEINTERFACE, RENDER_PASS, "popDebugGroup", "()V", true);
            mv.visitInsn(RETURN);

            mv.visitLabel(catchB);
            mv.visitFrame(F_FULL, 2, new Object[]{SKY_STATE, RENDER_PASS}, 1, new Object[]{"java/lang/Throwable"});
            mv.visitVarInsn(ASTORE, 2);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEINTERFACE, RENDER_PASS, "popDebugGroup", "()V", true);
            mv.visitVarInsn(ALOAD, 2);
            mv.visitInsn(ATHROW);

            mv.visitLabel(retEarly);
            mv.visitFrame(F_FULL, 2, new Object[]{SKY_STATE, RENDER_PASS}, 0, new Object[]{});
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public static void close()
        // Releases GPU vboRing + ready state without clearing pending CPU BATCHES/stagingVerts,
        // because LevelRenderer.render may reset SkyRenderer AFTER submitFeatures() captured this frame.
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "close", "()V", null, null);
            mv.visitCode();
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "vboRing", "L" + RING_BUF + ";");
            Label noRing = new Label();
            mv.visitJumpInsn(IFNULL, noRing);
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "vboRing", "L" + RING_BUF + ";");
            mv.visitMethodInsn(INVOKEVIRTUAL, RING_BUF, "close", "()V", false);
            mv.visitInsn(ACONST_NULL);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "vboRing", "L" + RING_BUF + ";");
            mv.visitLabel(noRing);
            mv.visitFrame(F_SAME, 0, null, 0, null);

            mv.visitInsn(ACONST_NULL);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "readyVboSlice", "L" + GPU_SLICE + ";");
            mv.visitFieldInsn(GETSTATIC, SKY_PASS, "READY_BATCHES", "Ljava/util/List;");
            mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "clear", "()V", true);
            mv.visitInsn(ICONST_0);
            mv.visitFieldInsn(PUTSTATIC, SKY_PASS, "readyMaxIndexCount", "I");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        cw.visitEnd();
        return cw.toByteArray();
    }

    // -------------------------------------------------------------------------
    // 4. Patch DibujoCielo
    // -------------------------------------------------------------------------
    private static byte[] patchDibujoCielo(byte[] input) {
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        for (FieldNode f : cn.fields) {
            if (MARKER_FIELD.equals(f.name)) {
                return input; // idempotent
            }
        }
        cn.fields.removeIf(f -> OLD_MARKER_FIELD.equals(f.name));

        // 4a. Patch sprites(SubmitCustomGeometryEvent, Consumer)
        boolean patchedSprites = false;
        String targetDesc = "(Lnet/neoforged/neoforge/client/event/SubmitCustomGeometryEvent;Ljava/util/function/Consumer;)V";
        for (MethodNode m : cn.methods) {
            if ("sprites".equals(m.name) && targetDesc.equals(m.desc)) {
                AbstractInsnNode anchor = null;
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode min
                        && min.getOpcode() == INVOKESTATIC
                        && TIPOS_RENDER.equals(min.owner)
                        && "fijarDistanciaCielo".equals(min.name)
                        && "(F)V".equals(min.desc)) {
                        anchor = insn;
                        break;
                    }
                }
                if (anchor == null) {
                    throw new IllegalStateException("Could not find TiposRender.fijarDistanciaCielo call in DibujoCielo.sprites");
                }
                // Strip any prior V1 injected block immediately after anchor for clean V1 -> V2 upgrade
                AbstractInsnNode afterAnchor = anchor.getNext();
                if (afterAnchor instanceof MethodInsnNode m0
                    && m0.getOpcode() == INVOKESTATIC
                    && COMPAT_SHADERS.equals(m0.owner)
                    && "packActivo".equals(m0.name)
                    && "()Z".equals(m0.desc)
                    && m0.getNext() instanceof JumpInsnNode j0
                    && j0.getOpcode() == IFNE) {
                    LabelNode fallLabel = j0.label;
                    boolean sawCapture = false;
                    boolean sawReturn = false;
                    for (AbstractInsnNode p = j0.getNext(); p != null && p != fallLabel; p = p.getNext()) {
                        if (p instanceof MethodInsnNode pm && DIBUJO.equals(pm.owner) && "capturarParaSkyPass".equals(pm.name)) {
                            sawCapture = true;
                        } else if (p.getOpcode() == RETURN) {
                            sawReturn = true;
                        }
                    }
                    if (!sawCapture || !sawReturn) {
                        throw new IllegalStateException("Unexpected prior hook layout in DibujoCielo.sprites");
                    }
                    AbstractInsnNode endRemove = fallLabel;
                    if (fallLabel.getNext() instanceof FrameNode) {
                        endRemove = fallLabel.getNext();
                    }
                    AbstractInsnNode cur = afterAnchor;
                    while (cur != null) {
                        AbstractInsnNode nxt = cur.getNext();
                        m.instructions.remove(cur);
                        if (cur == endRemove) {
                            break;
                        }
                        cur = nxt;
                    }
                }
                // After fijarDistanciaCielo(F)V, locals are: [0: SubmitCustomGeometryEvent, 1: Consumer, 2: float depthFar]
                InsnList inject = new InsnList();
                LabelNode fallthrough = new LabelNode();
                inject.add(new MethodInsnNode(INVOKESTATIC, COMPAT_SHADERS, "packActivo", "()Z", false));
                inject.add(new JumpInsnNode(IFNE, fallthrough));
                inject.add(new LdcInsnNode(100.0f));
                inject.add(new VarInsnNode(FLOAD, 2));
                inject.add(new LdcInsnNode(0.85f));
                inject.add(new InsnNode(FMUL));
                inject.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
                inject.add(new MethodInsnNode(INVOKESTATIC, SKY_PASS, "setDistancia", "(F)V", false));
                inject.add(new VarInsnNode(ALOAD, 1));
                inject.add(new MethodInsnNode(INVOKESTATIC, DIBUJO, "capturarParaSkyPass", "(Ljava/util/function/Consumer;)V", false));
                inject.add(new InsnNode(RETURN));
                inject.add(fallthrough);
                inject.add(new FrameNode(F_SAME, 0, null, 0, null));
                m.instructions.insert(anchor, inject);
                patchedSprites = true;
                break;
            }
        }
        if (!patchedSprites) {
            throw new IllegalStateException("DibujoCielo.sprites(SubmitCustomGeometryEvent, Consumer) not found");
        }

        // 4b. Replace or add static void capturarParaSkyPass(Consumer)
        cn.methods.removeIf(m -> "capturarParaSkyPass".equals(m.name) && "(Ljava/util/function/Consumer;)V".equals(m.desc));
        {
            MethodNode m = new MethodNode(ACC_STATIC, "capturarParaSkyPass", "(Ljava/util/function/Consumer;)V", null, null);
            // slot 0: Consumer
            // Sprites s = new Sprites(); consumer.accept(s);
            m.instructions.add(new TypeInsnNode(NEW, SPRITES));
            m.instructions.add(new InsnNode(DUP));
            m.instructions.add(new MethodInsnNode(INVOKESPECIAL, SPRITES, "<init>", "()V", false));
            m.instructions.add(new VarInsnNode(ASTORE, 1)); // s
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));

            // Iterator itCapas = s.capas.iterator();
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new FieldInsnNode(GETFIELD, SPRITES, "capas", "Ljava/util/List;"));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            m.instructions.add(new VarInsnNode(ASTORE, 2)); // itCapas

            LabelNode outerHdr = new LabelNode();
            LabelNode outerEnd = new LabelNode();
            m.instructions.add(outerHdr);
            m.instructions.add(new FrameNode(F_FULL, 3, new Object[]{"java/util/function/Consumer", SPRITES, "java/util/Iterator"}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            m.instructions.add(new JumpInsnNode(IFEQ, outerEnd));

            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(CHECKCAST, "java/util/Map"));
            m.instructions.add(new VarInsnNode(ASTORE, 3)); // capa
            m.instructions.add(new VarInsnNode(ALOAD, 3));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            m.instructions.add(new JumpInsnNode(IFNE, outerHdr));

            // Iterator itEntries = capa.entrySet().iterator();
            m.instructions.add(new VarInsnNode(ALOAD, 3));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            m.instructions.add(new VarInsnNode(ASTORE, 4)); // itEntries

            LabelNode midHdr = new LabelNode();
            m.instructions.add(midHdr);
            m.instructions.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/function/Consumer", SPRITES, "java/util/Iterator", "java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(ALOAD, 4));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            m.instructions.add(new JumpInsnNode(IFEQ, outerHdr));

            m.instructions.add(new VarInsnNode(ALOAD, 4));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
            m.instructions.add(new VarInsnNode(ASTORE, 5)); // entry

            m.instructions.add(new VarInsnNode(ALOAD, 5));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(CHECKCAST, CLAVE));
            m.instructions.add(new VarInsnNode(ASTORE, 6)); // clave

            m.instructions.add(new VarInsnNode(ALOAD, 6));
            m.instructions.add(new InsnNode(ICONST_0)); // packActivo = false
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, TEXTURAS, "id", "(L" + CLAVE + ";Z)L" + IDENTIFIER + ";", false));
            m.instructions.add(new VarInsnNode(ASTORE, 7)); // texId
            m.instructions.add(new VarInsnNode(ALOAD, 7));
            m.instructions.add(new JumpInsnNode(IFNULL, midHdr));

            m.instructions.add(new VarInsnNode(ALOAD, 6));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CLAVE, "t", "()L" + TEXTURA + ";", false));
            m.instructions.add(new FieldInsnNode(GETFIELD, TEXTURA, "opaca", "Z"));
            m.instructions.add(new VarInsnNode(ISTORE, 8)); // opaca

            m.instructions.add(new MethodInsnNode(INVOKESTATIC, SKY_PASS, "beginBatch", "()L" + BUFFER_BUILDER + ";", false));
            m.instructions.add(new VarInsnNode(ASTORE, 9)); // bb

            m.instructions.add(new VarInsnNode(ALOAD, 5));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(CHECKCAST, "java/util/List"));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            m.instructions.add(new VarInsnNode(ASTORE, 10)); // itQuads

            LabelNode qHdr = new LabelNode();
            LabelNode qEnd = new LabelNode();
            m.instructions.add(qHdr);
            m.instructions.add(new FrameNode(F_FULL, 11, new Object[]{
                "java/util/function/Consumer", SPRITES, "java/util/Iterator", "java/util/Map",
                "java/util/Iterator", "java/util/Map$Entry", CLAVE, IDENTIFIER,
                INTEGER, BUFFER_BUILDER, "java/util/Iterator"
            }, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(ALOAD, 10));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            m.instructions.add(new JumpInsnNode(IFEQ, qEnd));

            m.instructions.add(new VarInsnNode(ALOAD, 9));
            m.instructions.add(new VarInsnNode(ALOAD, 10));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(CHECKCAST, "[F"));
            m.instructions.add(new InsnNode(ICONST_0)); // packActivo = false
            m.instructions.add(new VarInsnNode(ILOAD, 8)); // opaca
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, DIBUJO, "quad", "(L" + VERTEX_CONSUMER + ";[FZZ)V", false));
            m.instructions.add(new JumpInsnNode(GOTO, qHdr));

            m.instructions.add(qEnd);
            m.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
            m.instructions.add(new VarInsnNode(ALOAD, 9));
            m.instructions.add(new VarInsnNode(ALOAD, 7));
            m.instructions.add(new VarInsnNode(ILOAD, 8));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, SKY_PASS, "endBatch", "(L" + BUFFER_BUILDER + ";L" + IDENTIFIER + ";Z)V", false));
            m.instructions.add(new JumpInsnNode(GOTO, midHdr));

            m.instructions.add(outerEnd);
            m.instructions.add(new FrameNode(F_FULL, 3, new Object[]{"java/util/function/Consumer", SPRITES, "java/util/Iterator"}, 0, new Object[]{}));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER_FIELD, "Z", null, 1));
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // -------------------------------------------------------------------------
    // 5. Patch SkyRendererMixin
    // -------------------------------------------------------------------------
    private static void addTailInjectAnnotation(MethodNode m, String targetMethod) {
        AnnotationNode inj = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/Inject;");
        inj.visit("method", java.util.List.of(targetMethod));
        AnnotationNode at = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/At;");
        at.visit("value", "TAIL");
        inj.visit("at", java.util.List.of(at));
        if (m.visibleAnnotations == null) {
            m.visibleAnnotations = new java.util.ArrayList<>();
        }
        m.visibleAnnotations.add(inj);
    }

    private static void addInvokeAfterInjectAnnotation(MethodNode m, String targetMethod, String invokeTarget) {
        AnnotationNode inj = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/Inject;");
        inj.visit("method", java.util.List.of(targetMethod));
        AnnotationNode at = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/At;");
        at.visit("value", "INVOKE");
        at.visit("target", invokeTarget);
        at.visitEnum("shift", "Lorg/spongepowered/asm/mixin/injection/At$Shift;", "AFTER");
        inj.visit("at", java.util.List.of(at));
        if (m.visibleAnnotations == null) {
            m.visibleAnnotations = new java.util.ArrayList<>();
        }
        m.visibleAnnotations.add(inj);
    }

    private static byte[] patchSkyRendererMixin(byte[] input) {
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        for (FieldNode f : cn.fields) {
            if (MARKER_FIELD.equals(f.name)) {
                return input; // idempotent
            }
        }
        cn.fields.removeIf(f -> OLD_MARKER_FIELD.equals(f.name));

        // 5a. Ensure exactly one CieloSkyPass.beginFrame() at head of celestech$estrellasConZoom (extractRenderState TAIL)
        boolean patchedExtract = false;
        for (MethodNode m : cn.methods) {
            if ("celestech$estrellasConZoom".equals(m.name)) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; ) {
                    AbstractInsnNode nxt = insn.getNext();
                    if (insn instanceof MethodInsnNode min
                        && min.getOpcode() == INVOKESTATIC
                        && SKY_PASS.equals(min.owner)
                        && "beginFrame".equals(min.name)
                        && "()V".equals(min.desc)) {
                        m.instructions.remove(insn);
                    }
                    insn = nxt;
                }
                m.instructions.insert(new MethodInsnNode(INVOKESTATIC, SKY_PASS, "beginFrame", "()V", false));
                patchedExtract = true;
                break;
            }
        }
        if (!patchedExtract) {
            throw new IllegalStateException("celestech$estrellasConZoom not found in SkyRendererMixin");
        }

        // Remove any prior V1 injected mixin methods before emitting fresh V2 hooks (zero duplicate members)
        cn.methods.removeIf(m ->
            "celestech$oalgoPrepareSky".equals(m.name)
                || "celestech$oalgoRenderSky".equals(m.name)
                || "celestech$oalgoCloseSky".equals(m.name));

        // 5b. Add @Inject(method = "prepare", at = @At("TAIL"))
        {
            MethodNode m = new MethodNode(ACC_PRIVATE, "celestech$oalgoPrepareSky",
                "(L" + SKY_STATE + ";L" + CALLBACK_INFO + ";)V", null, null);
            addTailInjectAnnotation(m, "prepare");
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, SKY_PASS, "prepare", "(L" + SKY_STATE + ";)V", false));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // 5c. Add @Inject(method = "render", at = @At(value = "INVOKE", target = "...renderSunMoonAndStars...", shift = AFTER))
        // Draws CelesTech sky inside the Sky debug group and BEFORE renderSkyOccluder (below-horizon fog mask).
        {
            MethodNode m = new MethodNode(ACC_PRIVATE, "celestech$oalgoRenderSky",
                "(L" + SKY_STATE + ";L" + RENDER_PASS + ";L" + VEC4F + ";L" + CALLBACK_INFO + ";)V", null, null);
            addInvokeAfterInjectAnnotation(
                m,
                "render",
                "Lnet/minecraft/client/renderer/SkyRenderer;renderSunMoonAndStars(Lcom/mojang/renderpearl/api/commands/RenderPass;Lcom/mojang/blaze3d/vertex/PoseStack;FFFLnet/minecraft/world/level/MoonPhase;FF)V"
            );
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, SKY_PASS, "render",
                "(L" + SKY_STATE + ";L" + RENDER_PASS + ";)V", false));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // 5d. Add @Inject(method = "close", at = @At("TAIL"))
        {
            MethodNode m = new MethodNode(ACC_PRIVATE, "celestech$oalgoCloseSky",
                "(L" + CALLBACK_INFO + ";)V", null, null);
            addTailInjectAnnotation(m, "close");
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, SKY_PASS, "close", "()V", false));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER_FIELD, "Z", null, 1));
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def is_patched(jar_path: Path) -> bool:
    if not jar_path.is_file():
        return False
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in (DIBUJO_CLASS, SKY_MIXIN_CLASS, HELPER_MAIN_CLASS, HELPER_BATCH_CLASS, HELPER_SUPPLIER_CLASS):
            if req not in names:
                return False
        return (
            MARKER_BYTES in zf.read(DIBUJO_CLASS)
            and MARKER_BYTES in zf.read(SKY_MIXIN_CLASS)
            and MARKER_BYTES in zf.read(HELPER_MAIN_CLASS)
        )


def _compile_tool(tdir: Path, asm_cp: str) -> tuple[str, str]:
    javac_bin, java_bin = find_java_tools()
    src = tdir / "PatchCelestechSkyDhOrder.java"
    src.write_text(ASM_JAVA_SOURCE, encoding="utf-8")
    r = subprocess.run(
        [javac_bin, "--release", "25", "-cp", asm_cp, str(src)],
        capture_output=True,
    )
    if r.returncode != 0:
        raise RuntimeError(
            "javac failed:\n"
            + r.stdout.decode("utf-8", errors="replace")
            + "\n"
            + r.stderr.decode("utf-8", errors="replace")
        )
    return java_bin, f"{tdir}{os.pathsep}{asm_cp}"


def _run_tool(java_bin: str, cp: str, *args: str) -> None:
    r = subprocess.run([java_bin, "-cp", cp, "PatchCelestechSkyDhOrder", *args], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(
            f"ASM tool failed ({args[0]}):\n"
            + r.stdout.decode("latin-1", errors="replace")
            + "\n"
            + r.stderr.decode("latin-1", errors="replace")
        )


def apply_patch(jar_path: Path, asm_cp: str) -> bool:
    if is_patched(jar_path):
        return False

    with tempfile.TemporaryDirectory(prefix="oalgo_celestech_sky_") as td:
        tdir = Path(td)
        java_bin, cp = _compile_tool(tdir, asm_cp)

        with zipfile.ZipFile(jar_path, "r") as zin:
            if DIBUJO_CLASS not in zin.namelist() or SKY_MIXIN_CLASS not in zin.namelist():
                raise FileNotFoundError(f"Expected CelesTech classes missing in {jar_path}")
            dibujo_in = tdir / "DibujoCielo.in.class"
            mixin_in = tdir / "SkyRendererMixin.in.class"
            dibujo_in.write_bytes(zin.read(DIBUJO_CLASS))
            mixin_in.write_bytes(zin.read(SKY_MIXIN_CLASS))

        _run_tool(java_bin, cp, "emit-helpers", str(tdir))
        dibujo_out = tdir / "DibujoCielo.out.class"
        mixin_out = tdir / "SkyRendererMixin.out.class"
        _run_tool(java_bin, cp, "patch-dibujo", str(dibujo_in), str(dibujo_out))
        _run_tool(java_bin, cp, "patch-mixin", str(mixin_in), str(mixin_out))

        replacements = {
            DIBUJO_CLASS: dibujo_out.read_bytes(),
            SKY_MIXIN_CLASS: mixin_out.read_bytes(),
            HELPER_MAIN_CLASS: (tdir / "CieloSkyPass.class").read_bytes(),
            HELPER_BATCH_CLASS: (tdir / "CieloSkyPass$Batch.class").read_bytes(),
            HELPER_SUPPLIER_CLASS: (tdir / "CieloSkyPass$LabelSupplier.class").read_bytes(),
        }

    tmp_jar = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.compress_type = info.compress_type
                    oi.external_attr = info.external_attr
                    oi.internal_attr = info.internal_attr
                    write_zip_entry(zout, oi, data)
                for extra_name in sorted(replacements):
                    if extra_name not in seen:
                        seen.add(extra_name)
                        oi = zipfile.ZipInfo(extra_name, date_time=FIXED_ZIP_TIME)
                        oi.compress_type = zipfile.ZIP_DEFLATED
                        write_zip_entry(zout, oi, replacements[extra_name])
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()

    verify_zip_integrity(jar_path)
    return True


def _self_test(asm_cp: str) -> int:
    """Synthetic self-test: emits helpers + verifies CheckClassAdapter + idempotency + determinism."""
    with tempfile.TemporaryDirectory(prefix="oalgo_celestech_selftest_") as td:
        tdir = Path(td)
        java_bin, cp = _compile_tool(tdir, asm_cp)

        # Build minimal synthetic DibujoCielo + SkyRendererMixin matching real signatures
        synth_src = tdir / "SynthBuilder.java"
        synth_src.write_text(
            r"""
import java.nio.file.*;
import org.objectweb.asm.*;

public class SynthBuilder implements Opcodes {
    public static void main(String[] args) throws Exception {
        Path out = Path.of(args[0]);
        // Synthetic DibujoCielo
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_FINAL | ACC_SUPER, "com/crist/celestech/cliente/cielo/DibujoCielo", null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(ACC_STATIC, "sprites",
            "(Lnet/neoforged/neoforge/client/event/SubmitCustomGeometryEvent;Ljava/util/function/Consumer;)V", null, null);
        mv.visitCode();
        mv.visitLdcInsn(256.0f);
        mv.visitVarInsn(FSTORE, 2);
        mv.visitLdcInsn(100.0f);
        mv.visitVarInsn(FLOAD, 2);
        mv.visitLdcInsn(0.85f);
        mv.visitInsn(FMUL);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false);
        mv.visitMethodInsn(INVOKESTATIC, "com/crist/celestech/cliente/comun/TiposRender", "fijarDistanciaCielo", "(F)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        Files.write(out.resolve("DibujoCielo.class"), cw.toByteArray());

        // Synthetic SkyRendererMixin
        ClassWriter mw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        mw.visit(V25, ACC_ABSTRACT | ACC_SUPER, "com/crist/celestech/mixin/SkyRendererMixin", null, "java/lang/Object", null);
        mv = mw.visitMethod(ACC_PRIVATE, "celestech$estrellasConZoom",
            "(Lnet/minecraft/client/multiplayer/ClientLevel;FLnet/minecraft/client/Camera;Lnet/minecraft/client/renderer/state/level/SkyRenderState;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
            null, null);
        mv.visitCode();
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        mw.visitEnd();
        Files.write(out.resolve("SkyRendererMixin.class"), mw.toByteArray());
    }
}
""",
            encoding="utf-8",
        )
        javac_bin, _ = find_java_tools()
        subprocess.run([javac_bin, "--release", "25", "-cp", asm_cp, str(synth_src)], check=True)
        subprocess.run([java_bin, "-cp", cp, "SynthBuilder", str(tdir)], check=True)

        def make_jar(p: Path) -> None:
            with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zi1 = zipfile.ZipInfo(DIBUJO_CLASS, date_time=FIXED_ZIP_TIME)
                zi2 = zipfile.ZipInfo(SKY_MIXIN_CLASS, date_time=FIXED_ZIP_TIME)
                zf.writestr(zi1, (tdir / "DibujoCielo.class").read_bytes())
                zf.writestr(zi2, (tdir / "SkyRendererMixin.class").read_bytes())

        jar1 = tdir / "test1.jar"
        jar2 = tdir / "test2.jar"
        make_jar(jar1)
        make_jar(jar2)

        assert not is_patched(jar1), "unpatched jar reported patched"
        assert apply_patch(jar1, asm_cp), "first apply should modify jar"
        assert is_patched(jar1), "patched jar reported unpatched"
        h1 = sha256_file(jar1)
        assert not apply_patch(jar1, asm_cp), "second apply should be no-op"
        assert sha256_file(jar1) == h1, "idempotency hash mismatch"

        assert apply_patch(jar2, asm_cp), "second jar apply failed"
        assert sha256_file(jar2) == h1, "determinism hash mismatch"

        # Simulate V1 -> V2 upgrade path on synthetic jars and verify idempotency + determinism
        def make_v1_jar(p: Path) -> None:
            with zipfile.ZipFile(jar1, "r") as zin, zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for info in zin.infolist():
                    raw = zin.read(info.filename).replace(
                        b"oalgo$celestechSkyDhOrderV2", b"oalgo$celestechSkyDhOrderV1"
                    )
                    oi = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    zout.writestr(oi, raw)

        jar_v1a = tdir / "test_v1a.jar"
        jar_v1b = tdir / "test_v1b.jar"
        make_v1_jar(jar_v1a)
        make_v1_jar(jar_v1b)
        assert not is_patched(jar_v1a), "v1 jar should report missing for v2"
        assert apply_patch(jar_v1a, asm_cp), "v1 -> v2 upgrade should modify jar"
        assert is_patched(jar_v1a), "upgraded v1 jar should report patched"
        hv1 = sha256_file(jar_v1a)
        assert not apply_patch(jar_v1a, asm_cp), "v1 -> v2 second apply should be no-op"
        assert sha256_file(jar_v1a) == hv1, "v1 -> v2 idempotency hash mismatch"
        assert apply_patch(jar_v1b, asm_cp), "second v1 -> v2 jar apply failed"
        assert sha256_file(jar_v1b) == hv1, "v1 -> v2 determinism hash mismatch"
        print(f"SELF-TEST PASS (IDEM=True DET=True V1_UPGRADE=True SHA256={h1[:16]}...)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch CelesTech sky rendering to run in SkyRenderer pass before Distant Horizons.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR", help="Check if patch is already applied (exit 0 if present)")
    mode.add_argument("--apply", metavar="JAR", help="Apply patch in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run synthetic self-test with CheckClassAdapter")
    parser.add_argument("--asm-cp", default=os.environ.get("ASM_CP", ""), help="Classpath containing ASM 9 jars")
    args = parser.parse_args()

    if args.check:
        ok = is_patched(Path(args.check))
        print(f"CHECK {args.check}: {'APPLIED' if ok else 'MISSING'}")
        return 0 if ok else 1

    asm_cp = args.asm_cp or find_asm_classpath()
    if args.self_test:
        return _self_test(asm_cp)

    jar = Path(args.apply)
    if not jar.is_file():
        print(f"ERROR: JAR not found: {jar}", file=sys.stderr)
        return 2
    changed = apply_patch(jar, asm_cp)
    print(f"APPLY {jar}: {'PATCHED' if changed else 'ALREADY_APPLIED'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
