#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x Wave-2 optimizer & bugfix patcher
for OalgoCraft MC 26.4 Slice OPT-9 (Vulkan / Iris / Veil Frame-Time & Dynamic Pipeline Fix).

Targets (2 JARs, layered cleanly on top of Wave-1 JAR-20 & JAR-2):
  1. iris-neoforge-1.12.5+mc26.4.1.jar
     - IrisPipelines:
       * Add cached `oalgo$orFallbackVeil` wired on both main & shadow return paths of
         `getPipeline(IrisRenderingPipeline, RenderPipeline, Phase)`: dynamically maps and
         caches any unmapped `veil:dynamic/*` or `veil:draw/*` pipeline by vertex format,
         topology, alpha cutout define, and blend/depth state (eliminating silent draw skips).
     - MixinWorldUniforms.iris$checkPipeline:
       * Add zero-allocation fast-path before `String.valueOf(phase) + ":" + name` concat +
         HashSet probe for the already-suppressed `SHADOW` `minecraft:pipeline/entity_shadow`
         pipeline (executed for every entity every frame under Iris shadows).
     - ExtendedShader:
       * Rewrite `texture(int)` with zero allocations (no per-call `List.of` / `Iterator`)
         and safe fallback for slot 0 (checks `"Sampler0"`, `"u_BlockTex"`, `"u_MainSampler"`,
         then any `TextureViewAndSampler` entry in `drawResources`, returning `null` instead of
         throwing `IllegalStateException` so Iris's `biggerWhitePixel` fallback handles untextured
         or custom-sampler Veil pipelines cleanly).
       * Rewrite `lambda$new$3` and `lambda$new$5` to invoke `texture(int)` once instead of twice.
       * Cache `blend(RenderPipeline)` per `ExtendedShader` via `oalgo$blendCache` (eliminating
         per-draw `new BlendMode(...)` allocations when `blendOverride == null`).
       * Optimize `apply(...)`: add 1-entry inline pipeline cache + `variant.pipelines.get(key)`
         before allocating 6-capture `computeIfAbsent` lambda; pre-extract UBO descriptor pairs
         cached per `variant.layout` + reusable `oalgo$uboMap` & single-element `ArrayList` slots
         (eliminating per-draw `LinkedHashMap`, descriptor scan, `substring(5)`, and `List.of`).
     - VulkanPackResources.resolve(ProgramSamplers):
       * Replace per-sampler `LinkedHashMap.computeIfAbsent(slot, 3-capture lambda)` with
         direct `containsKey` / `put` helper (eliminating 15-30 lambda allocations per draw).
     - SamplerHolder$TextureBinding.resolve(Type):
       * Reuse `GlSampler.description()` when `desc.hardwareShadow() == isShadow` (eliminating
         15-30 `GlSampler$Description` record allocations per draw).
     - VulkanSamplerHeap$Frame.{writeImage, writeSampler}:
       * Check `written.get(key)` primitives BEFORE allocating `new DescriptorWrite(...)`
         (eliminating 30-60 `DescriptorWrite` allocations per draw on unchanged bindings).
     - VulkanRenderPassCache.{get, begin, framebuffer}:
       * Check `renderPasses.getOrDefault(key, 0L)` before allocating `this::create` lambda.
       * Check `framebuffers.getOrDefault(key, 0L)` before allocating 5-capture lambda.
       * In `begin(...)`, reuse the first `VkRenderPass` handle when `depthLoadOp == 0` and all
         color `loadOps[i] == 0` (avoiding duplicate `get(formats, depthFmt)` + `new int[n]`).
     - AtlasPBRLoader.createPBRSprite:
       * Add thread-safe `WeakReference<ResourceManager>` + `listResources("textures", ...)`
         `_n.png`/`_s.png` `Set<Identifier>` cache (`oalgo$hasPbrTexture`) for O(1) negative lookup
         (eliminates 163,694 sequential resource-pack probes / multi-second Render-thread stall
         on world join & F8 shader toggle, while keeping `AtlasPBRLoader.load` untouched for
         100% Fusion `AtlasPBRLoaderMixinIris` compatibility and passing `optifine/cit/` through).

  2. sable-neoforge-26.4-2.0.7.jar (nested `META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar`, ZIP_STORED)
     - NativePipelineBridge:
       * Fix `registerWithIris(RenderPipeline)`: allow untextured `BASIC`/`LINES` vertex formats
         and `PrimitiveTopology.LINES` to reach Iris registration instead of early-returning when
         `"Sampler0"`/`"u_BlockTex"`/`"u_MainSampler"` is absent; also register depth-testing
         blended `BLOCK` pipelines with `SHADOW_TRANSLUCENT`.
       * Wire `oalgo$registerActualWithIris` into `compileVariant(...)` and
         `prepareDirectDefinition(...)` (closing the remaining unregistered dynamic pipeline paths).
       * Add lock-free volatile fast-paths (`oalgo$boundCount`, `oalgo$hasCompiled`) in
         `beforeDraw(RenderPass)` and `bind(RenderPass, CompiledRenderPipeline)` (maintaining
         counters inside the existing synchronized mutators of `BOUND` and `COMPILED`).
     - NativeDynamicOit + `assets/veil/shaders/core/dynamic_oit_composite.fsh`:
       * Fix Vulkan 1.2 `shaderc` compilation failure against MC 26.4's `minecraft:oit.glsl` /
         `oit_sample.glsl` (`subpassInput Bins0..3`, 2-arg `sampleTransmittance(float, float)`):
         pass MC 26.4 `OIT_NUMBER_OF_DEPTH_BINS=8` and `OIT_TRANSMITTANCE_TARGET_COUNT=2` defines
         and update `dynamic_oit_composite.fsh` to sample the bound `Coeff0`/`Coeff1` `sampler2D`
         transmittance targets directly with `oit_common.glsl` (zero `subpassInput` mismatch,
         verified against Mojang `lwjgl-shaderc` Vulkan 1.2).

Safety invariants:
  - Strictly uses ClassReader.accept(cn, 0) + ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY.
  - Explicit Opcodes.F_FULL FrameNodes on all injected branches and generated helpers.
  - CheckClassAdapter + BasicVerifier + binary duplicate (name, desc) check + max_major <= 69.
  - Preserves ZIP_STORED for all META-INF/jarjar/*.jar entries; strips stale JAR signatures.
  - Preserves all prior Wave-1 JAR-20 & JAR-2 patches (`--check` = 0 on all prior patchers).
  - Strict read-only `--check` (exit 0 iff fully patched, 1 if pending) and idempotent `--apply`.

Usage:
  python port/tools/patch_w2_opt9_vulkan_veil_26_4.py --check <jar_or_mods_dir>...
  python port/tools/patch_w2_opt9_vulkan_veil_26_4.py --apply <jar_or_mods_dir>...

Exit codes:
  0  patched / already up-to-date
  1  pending changes (--check)
  2  error
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_classpath, find_java_tools, verify_zip_integrity

IRIS_JAR = "iris-neoforge-1.12.5+mc26.4.1.jar"
SABLE_JAR = "sable-neoforge-26.4-2.0.7.jar"
ALL_JARS = (IRIS_JAR, SABLE_JAR)

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchW2Opt9 {

    static final String IRIS_JAR = "iris-neoforge-1.12.5+mc26.4.1.jar";
    static final String SABLE_JAR = "sable-neoforge-26.4-2.0.7.jar";
    static final String VEIL_JIJ = "META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar";

    static final String OIT_FSH_ENTRY = "assets/veil/shaders/core/dynamic_oit_composite.fsh";
    static final String OIT_FSH_PATCHED =
            "#version 330\n"
            + "#extension GL_ARB_separate_shader_objects : require\n"
            + "// oalgo:w2-opt9-oit-26-4\n"
            + "#include <minecraft:oit_common.glsl>\n"
            + "uniform sampler2D OpaqueProperty;\n"
            + "uniform sampler2D PropertyAccum;\n"
            + "uniform sampler2D PropertyWeights;\n"
            + "uniform sampler2D VanillaAccum;\n"
            + "uniform sampler2D Coeff0;\n"
            + "#if OIT_TRANSMITTANCE_TARGET_COUNT > 1\n"
            + "uniform sampler2D Coeff1;\n"
            + "#endif\n"
            + "#if OIT_TRANSMITTANCE_TARGET_COUNT > 2\n"
            + "uniform sampler2D Coeff2;\n"
            + "#endif\n"
            + "#if OIT_TRANSMITTANCE_TARGET_COUNT > 3\n"
            + "uniform sampler2D Coeff3;\n"
            + "#endif\n"
            + "layout(location = 0) out vec4 fragColor;\n"
            + "void main() {\n"
            + "    ivec2 pixel = ivec2(gl_FragCoord.xy);\n"
            + "    vec4 property = texelFetch(PropertyAccum, pixel, 0);\n"
            + "    float nativeWeight = texelFetch(VanillaAccum, pixel, 0).a;\n"
            + "    #if OIT_TRANSMITTANCE_TARGET_COUNT > 3\n"
            + "    float totalAbsorbance = texelFetch(Coeff3, pixel, 0).w;\n"
            + "    #elif OIT_TRANSMITTANCE_TARGET_COUNT > 2\n"
            + "    float totalAbsorbance = texelFetch(Coeff2, pixel, 0).w;\n"
            + "    #elif OIT_TRANSMITTANCE_TARGET_COUNT > 1\n"
            + "    float totalAbsorbance = texelFetch(Coeff1, pixel, 0).w;\n"
            + "    #else\n"
            + "    float totalAbsorbance = texelFetch(Coeff0, pixel, 0).w;\n"
            + "    #endif\n"
            + "    float transmittance = totalAbsorbance <= 0.0 ? 1.0 : toTransmittance(totalAbsorbance);\n"
            + "    float coverage = 1.0 - (transmittance < OIT_FULLY_OPAQUE_TOTAL_TRANSMITTANCE ? 0.0 : transmittance);\n"
            + "    float normalization = nativeWeight > 0.00001 ? coverage / nativeWeight : 1.0;\n"
            + "    float producedWeight = texelFetch(PropertyWeights, pixel, 0)[VEIL_OIT_WEIGHT_CHANNEL];\n"
            + "    float producedCoverage = clamp(producedWeight * normalization, 0.0, 1.0);\n"
            + "    fragColor = property * normalization + texelFetch(OpaqueProperty, pixel, 0) * (1.0 - producedCoverage);\n"
            + "}\n";

    static final String RENDER_PIPELINE = "com/mojang/blaze3d/pipeline/RenderPipeline";
    static final String VERTEX_FORMAT = "com/mojang/blaze3d/vertex/VertexFormat";
    static final String DEFAULT_VERTEX_FORMAT = "com/mojang/blaze3d/vertex/DefaultVertexFormat";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String SHADER_KEY = "net/irisshaders/iris/pipeline/programs/ShaderKey";
    static final String IRIS_PIPELINE = "net/irisshaders/iris/pipeline/IrisRenderingPipeline";
    static final String IRIS_PIPELINES = "net/irisshaders/iris/pipeline/IrisPipelines";
    static final String EXTENDED_SHADER = "net/irisshaders/iris/pipeline/programs/ExtendedShader";
    static final String EXTENDED_SHADER_VARIANT = "net/irisshaders/iris/pipeline/programs/ExtendedShader$Variant";
    static final String EXTENDED_SHADER_KEY = "net/irisshaders/iris/pipeline/programs/ExtendedShader$PipelineKey";
    static final String BLEND_MODE = "net/irisshaders/iris/gl/blending/BlendMode";
    static final String TEX_VIEW_SAMPLER = "com/mojang/renderpearl/util/TextureViewAndSampler";
    static final String GPU_FORMAT = "com/mojang/renderpearl/api/GpuFormat";
    static final String GPU_BUFFER_SLICE = "com/mojang/renderpearl/api/buffers/GpuBufferSlice";
    static final String GRAPHICS_PIPELINE = "net/irisshaders/iris/backend/GraphicsPipeline";
    static final String PHASE = "net/irisshaders/iris/targets/WorldRenderTargets$Phase";
    static final String COLOR_TARGET = "com/mojang/renderpearl/api/pipeline/ColorTargetState";
    static final String DEPTH_STENCIL = "com/mojang/renderpearl/api/pipeline/DepthStencilState";
    static final String COMPARE_OP = "com/mojang/renderpearl/api/pipeline/CompareOp";
    static final String TOPOLOGY = "com/mojang/renderpearl/api/pipeline/PrimitiveTopology";
    static final String SHADER_DEFINES = "net/minecraft/client/renderer/ShaderDefines";
    static final String SRL = "net/irisshaders/iris/pipeline/transform/ShaderResourceLayout";
    static final String SRL_DESC = "net/irisshaders/iris/pipeline/transform/ShaderResourceLayout$Descriptor";
    static final String SRL_KIND = "net/irisshaders/iris/pipeline/transform/ShaderResourceLayout$Kind";
    static final String VPR = "net/irisshaders/iris/vulkan/VulkanPackResources";
    static final String VSH_FRAME = "net/irisshaders/iris/vulkan/VulkanSamplerHeap$Frame";
    static final String VSH_DW = "net/irisshaders/iris/vulkan/VulkanSamplerHeap$DescriptorWrite";
    static final String VSH_IS = "net/irisshaders/iris/vulkan/VulkanSamplerHeap$ImageSampler";
    static final String VSH_ENTRY = "net/irisshaders/iris/vulkan/VulkanSamplerHeap$Entry";
    static final String VRPC = "net/irisshaders/iris/vulkan/VulkanRenderPassCache";
    static final String VRPC_KEY = "net/irisshaders/iris/vulkan/VulkanRenderPassCache$Key";
    static final String VRPC_FBKEY = "net/irisshaders/iris/vulkan/VulkanRenderPassCache$FramebufferKey";
    static final String GL_SAMPLER_DESC = "net/irisshaders/iris/gl/sampler/GlSampler$Description";
    static final String TEX_BINDING = "net/irisshaders/iris/gl/sampler/SamplerHolder$TextureBinding";
    static final String ATLAS_PBR = "net/irisshaders/iris/pbr/loader/AtlasPBRLoader";
    static final String RESOURCE_MANAGER = "net/minecraft/server/packs/resources/ResourceManager";
    static final String RM_SELECTOR = "net/minecraft/server/packs/resources/ResourceManager$Selector";
    static final String NPB = "foundry/veil/api/client/render/shader/NativePipelineBridge";
    static final String RENDER_PASS = "com/mojang/renderpearl/api/commands/RenderPass";
    static final String COMPILED_RP = "com/mojang/renderpearl/api/pipeline/CompiledRenderPipeline";
    static final String NATIVE_OIT = "foundry/veil/impl/client/render/dynamicbuffer/NativeDynamicOit";

    @FunctionalInterface
    interface ClassPatcher {
        boolean patch(ClassNode cn);
    }

    public static void main(String[] args) {
        try {
            if (args.length < 2) {
                System.err.println("Usage: PatchW2Opt9 <check|apply> <jar1> [jar2 ...]");
                System.exit(2);
            }
            boolean apply = "apply".equals(args[0]);
            if (!apply && !"check".equals(args[0])) {
                throw new IllegalArgumentException("Invalid mode: " + args[0]);
            }
            boolean pending = false;
            for (int i = 1; i < args.length; i++) {
                Path jarPath = Path.of(args[i]);
                if (!Files.isRegularFile(jarPath)) {
                    throw new IllegalArgumentException("Missing JAR: " + jarPath);
                }
                String jarName = jarPath.getFileName().toString();
                boolean changed = processJar(jarPath, jarName, apply);
                if (changed) {
                    pending = true;
                }
            }
            if (!apply && pending) {
                System.exit(1);
            }
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }

    static boolean processJar(Path jarPath, String jarName, boolean apply) throws Exception {
        if (IRIS_JAR.equals(jarName)) {
            return processIrisJar(jarPath, apply);
        }
        if (SABLE_JAR.equals(jarName)) {
            return processSableJar(jarPath, apply);
        }
        throw new IllegalArgumentException("Unsupported JAR: " + jarName);
    }

    static boolean processIrisJar(Path jarPath, boolean apply) throws Exception {
        Map<String, ClassPatcher> patchers = new LinkedHashMap<>();
        patchers.put(IRIS_PIPELINES + ".class", PatchW2Opt9::patchIrisPipelines);
        patchers.put("net/irisshaders/iris/mixin/MixinWorldUniforms.class", PatchW2Opt9::patchMixinWorldUniforms);
        patchers.put(EXTENDED_SHADER + ".class", PatchW2Opt9::patchExtendedShader);
        patchers.put(VPR + ".class", PatchW2Opt9::patchVulkanPackResources);
        patchers.put(TEX_BINDING + ".class", PatchW2Opt9::patchTextureBinding);
        patchers.put(VSH_FRAME + ".class", PatchW2Opt9::patchVulkanSamplerHeapFrame);
        patchers.put(VRPC + ".class", PatchW2Opt9::patchVulkanRenderPassCache);
        patchers.put(ATLAS_PBR + ".class", PatchW2Opt9::patchAtlasPBRLoader);
        return rewriteJar(jarPath, patchers, Map.of(), null, apply);
    }

    static boolean processSableJar(Path jarPath, boolean apply) throws Exception {
        Map<String, ClassPatcher> veilPatchers = new LinkedHashMap<>();
        veilPatchers.put(NPB + ".class", PatchW2Opt9::patchNativePipelineBridge);
        veilPatchers.put(NATIVE_OIT + ".class", PatchW2Opt9::patchNativeDynamicOit);

        Map<String, byte[]> veilResources = new LinkedHashMap<>();
        veilResources.put(OIT_FSH_ENTRY, OIT_FSH_PATCHED.getBytes(StandardCharsets.UTF_8));

        return rewriteJar(jarPath, Map.of(), Map.of(), new NestedSpec(VEIL_JIJ, veilPatchers, veilResources), apply);
    }

    static final class NestedSpec {
        final String entryName;
        final Map<String, ClassPatcher> patchers;
        final Map<String, byte[]> resources;
        NestedSpec(String entryName, Map<String, ClassPatcher> patchers, Map<String, byte[]> resources) {
            this.entryName = entryName;
            this.patchers = patchers;
            this.resources = resources;
        }
    }

    static boolean rewriteJar(
            Path jarPath,
            Map<String, ClassPatcher> patchers,
            Map<String, byte[]> resources,
            NestedSpec nested,
            boolean apply
    ) throws Exception {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        Set<String> seenTargets = new HashSet<>();
        boolean anyChanged = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                ZipEntry ze = entries.nextElement();
                String name = ze.getName();
                if (patchers.containsKey(name)) {
                    seenTargets.add(name);
                    byte[] raw = readAll(zf.getInputStream(ze));
                    byte[] out = applyClassPatch(name, raw, patchers.get(name));
                    if (out != null) {
                        anyChanged = true;
                        replacements.put(name, out);
                    }
                } else if (resources.containsKey(name)) {
                    seenTargets.add(name);
                    byte[] raw = readAll(zf.getInputStream(ze));
                    byte[] wanted = resources.get(name);
                    if (!Arrays.equals(raw, wanted)) {
                        anyChanged = true;
                        replacements.put(name, wanted);
                    }
                } else if (nested != null && nested.entryName.equals(name)) {
                    seenTargets.add(name);
                    byte[] rawNested = readAll(zf.getInputStream(ze));
                    byte[] outNested = rewriteNestedBytes(rawNested, nested);
                    if (outNested != null) {
                        anyChanged = true;
                        replacements.put(name, outNested);
                    }
                }
            }
        }

        for (String expected : patchers.keySet()) {
            if (!seenTargets.contains(expected)) {
                throw new IllegalStateException("Missing expected class " + expected + " in " + jarPath);
            }
        }
        for (String expected : resources.keySet()) {
            if (!seenTargets.contains(expected)) {
                throw new IllegalStateException("Missing expected resource " + expected + " in " + jarPath);
            }
        }
        if (nested != null && !seenTargets.contains(nested.entryName)) {
            throw new IllegalStateException("Missing expected nested JAR " + nested.entryName + " in " + jarPath);
        }

        System.out.println((apply ? "APPLY " : "CHECK ") + jarPath.getFileName() + ": " + (anyChanged ? "CHANGED" : "UP_TO_DATE")
                + " (entries=" + replacements.size() + ")");
        if (!apply || !anyChanged) {
            return anyChanged;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".w2opt9.tmp");
        Files.deleteIfExists(tmp);
        try (ZipFile zin = new ZipFile(jarPath.toFile());
             ZipOutputStream zout = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            Enumeration<? extends ZipEntry> entries = zin.entries();
            Set<String> written = new HashSet<>();
            while (entries.hasMoreElements()) {
                ZipEntry ze = entries.nextElement();
                String name = ze.getName();
                if (isSignature(name)) {
                    continue;
                }
                if (!written.add(name)) {
                    throw new IllegalStateException("Duplicate ZIP entry in source: " + name);
                }
                byte[] data = replacements.containsKey(name) ? replacements.get(name) : readAll(zin.getInputStream(ze));
                writeZipEntry(zout, ze, data);
            }
        } catch (Throwable t) {
            Files.deleteIfExists(tmp);
            throw t;
        }
        atomicMove(tmp, jarPath);
        return true;
    }

    static byte[] rewriteNestedBytes(byte[] rawNested, NestedSpec nested) throws Exception {
        Path tmpIn = Files.createTempFile("w2opt9_in_", ".jar");
        Path tmpOut = Files.createTempFile("w2opt9_out_", ".jar");
        try {
            Files.write(tmpIn, rawNested);
            Map<String, byte[]> replacements = new LinkedHashMap<>();
            Set<String> seen = new HashSet<>();
            boolean anyChanged = false;
            try (ZipFile zf = new ZipFile(tmpIn.toFile())) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    if (nested.patchers.containsKey(name)) {
                        seen.add(name);
                        byte[] raw = readAll(zf.getInputStream(ze));
                        byte[] out = applyClassPatch(nested.entryName + "!/" + name, raw, nested.patchers.get(name));
                        if (out != null) {
                            anyChanged = true;
                            replacements.put(name, out);
                        }
                    } else if (nested.resources.containsKey(name)) {
                        seen.add(name);
                        byte[] raw = readAll(zf.getInputStream(ze));
                        byte[] wanted = nested.resources.get(name);
                        if (!Arrays.equals(raw, wanted)) {
                            anyChanged = true;
                            replacements.put(name, wanted);
                        }
                    }
                }
            }
            for (String expected : nested.patchers.keySet()) {
                if (!seen.contains(expected)) {
                    throw new IllegalStateException("Missing expected nested class " + expected + " in " + nested.entryName);
                }
            }
            for (String expected : nested.resources.keySet()) {
                if (!seen.contains(expected)) {
                    throw new IllegalStateException("Missing expected nested resource " + expected + " in " + nested.entryName);
                }
            }
            if (!anyChanged) {
                return null;
            }
            try (ZipFile zin = new ZipFile(tmpIn.toFile());
                 ZipOutputStream zout = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpOut)))) {
                Enumeration<? extends ZipEntry> entries = zin.entries();
                Set<String> written = new HashSet<>();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    if (isSignature(name)) {
                        continue;
                    }
                    if (!written.add(name)) {
                        throw new IllegalStateException("Duplicate nested ZIP entry: " + name);
                    }
                    byte[] data = replacements.containsKey(name) ? replacements.get(name) : readAll(zin.getInputStream(ze));
                    writeZipEntry(zout, ze, data);
                }
            }
            return Files.readAllBytes(tmpOut);
        } finally {
            Files.deleteIfExists(tmpIn);
            Files.deleteIfExists(tmpOut);
        }
    }

    static byte[] applyClassPatch(String label, byte[] raw, ClassPatcher patcher) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        boolean changed = patcher.patch(cn);
        if (!changed) {
            return null;
        }
        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES, never EXPAND_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(label, out);
        return out;
    }

    static void verifyClassBytes(String label, byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major > 69 (" + major + ") in " + label);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(new CheckClassAdapter(cn, true), 0);
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            String k = fn.name + ":" + fn.desc;
            if (!fieldKeys.add(k)) {
                throw new IllegalStateException("Duplicate field " + k + " in " + label);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            String k = mn.name + mn.desc;
            if (!methodKeys.add(k)) {
                throw new IllegalStateException("Duplicate method " + k + " in " + label);
            }
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + " :: " + k + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean isSignature(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    static void writeZipEntry(ZipOutputStream zout, ZipEntry src, byte[] data) throws IOException {
        String name = src.getName();
        String lower = name.toLowerCase(Locale.ROOT);
        boolean mustStore = src.isDirectory()
                || (lower.startsWith("meta-inf/jarjar/") && lower.endsWith(".jar"))
                || src.getMethod() == ZipEntry.STORED;
        ZipEntry out = new ZipEntry(name);
        if (src.getTime() != -1L) {
            out.setTime(src.getTime());
        }
        if (mustStore) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(data.length);
            out.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zout.putNextEntry(out);
        if (!src.isDirectory() && data.length > 0) {
            zout.write(data);
        }
        zout.closeEntry();
    }

    static byte[] readAll(InputStream in) throws IOException {
        try (InputStream s = in) {
            return s.readAllBytes();
        }
    }

    static void atomicMove(Path src, Path dst) throws IOException, InterruptedException {
        IOException last = null;
        for (int i = 0; i < 8; i++) {
            try {
                Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                return;
            } catch (AtomicMoveNotSupportedException e) {
                Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
                return;
            } catch (IOException e) {
                last = e;
                Thread.sleep(250L);
            }
        }
        throw last;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return fn;
        }
        return null;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static void requireMethod(MethodNode mn, String label) {
        if (mn == null) throw new IllegalStateException("Missing method: " + label);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static boolean hasField(ClassNode cn, String name) {
        return findField(cn, name) != null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode cur = n != null ? n.getPrevious() : null; cur != null; cur = cur.getPrevious()) {
            if (cur.getOpcode() >= 0) return cur;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode cur = n != null ? n.getNext() : null; cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) return cur;
        }
        return null;
    }

    static boolean hasCallTo(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m
                    && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean hasFieldInsn(MethodNode mn, int opcode, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode f
                    && f.getOpcode() == opcode && f.owner.equals(owner) && f.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    // =========================================================================
    // 1. IRIS: IrisPipelines — oalgo$orFallbackVeil (dynamic mapping + cache)
    // =========================================================================
    static boolean patchIrisPipelines(ClassNode cn) {
        boolean changed = false;

        if (!hasField(cn, "oalgo$veilMainCache")) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    "oalgo$veilMainCache", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
            changed = true;
        }
        if (!hasField(cn, "oalgo$veilShadowCache")) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    "oalgo$veilShadowCache", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
            changed = true;
        }
        if (!hasField(cn, "oalgo$veilNoneSentinel")) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    "oalgo$veilNoneSentinel", "Ljava/lang/Object;", null, null));
            changed = true;
        }

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        requireMethod(clinit, IRIS_PIPELINES + ".<clinit>");
        if (!hasFieldInsn(clinit, Opcodes.PUTSTATIC, IRIS_PIPELINES, "oalgo$veilMainCache")) {
            InsnList init = new InsnList();
            init.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, IRIS_PIPELINES, "oalgo$veilMainCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
            init.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, IRIS_PIPELINES, "oalgo$veilShadowCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
            init.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Object"));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, IRIS_PIPELINES, "oalgo$veilNoneSentinel", "Ljava/lang/Object;"));
            clinit.instructions.insert(init);
            changed = true;
        }

        String fbDesc = "(L" + SHADER_KEY + ";L" + IRIS_PIPELINE + ";L" + RENDER_PIPELINE + ";Z)L" + SHADER_KEY + ";";
        String customDesc = "(L" + RENDER_PIPELINE + ";)Z";
        if (!hasMethod(cn, "oalgo$isCustomNonIrisPipeline", customDesc)) {
            cn.methods.add(buildIsCustomNonIrisPipeline(customDesc));
            changed = true;
        }
        MethodNode existingFb = findMethod(cn, "oalgo$orFallbackVeil", fbDesc);
        if (existingFb == null) {
            cn.methods.add(buildOrFallbackVeilMethod(fbDesc, customDesc));
            changed = true;
        } else if (!hasCallTo(existingFb, IRIS_PIPELINES, "oalgo$isCustomNonIrisPipeline", customDesc)) {
            cn.methods.remove(existingFb);
            cn.methods.add(buildOrFallbackVeilMethod(fbDesc, customDesc));
            changed = true;
        }

        MethodNode getPipeline = findMethod(cn, "getPipeline",
                "(L" + IRIS_PIPELINE + ";L" + RENDER_PIPELINE + ";L" + PHASE + ";)L" + SHADER_KEY + ";");
        requireMethod(getPipeline, IRIS_PIPELINES + ".getPipeline(3)");
        if (!hasCallTo(getPipeline, IRIS_PIPELINES, "oalgo$orFallbackVeil", fbDesc)) {
            int wired = 0;
            for (AbstractInsnNode insn = getPipeline.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode m
                        && m.getOpcode() == Opcodes.INVOKESTATIC
                        && m.owner.equals(IRIS_PIPELINES)
                        && m.name.equals("oalgo$orFallbackRenderVulkan")
                        && m.desc.equals(fbDesc)) {
                    InsnList call = new InsnList();
                    call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    call.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    call.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IRIS_PIPELINES, "oalgo$orFallbackVeil", fbDesc, false));
                    getPipeline.instructions.insert(m, call);
                    wired++;
                }
            }
            if (wired != 2) {
                throw new IllegalStateException("Expected 2 oalgo$orFallbackRenderVulkan calls in IrisPipelines.getPipeline, found " + wired);
            }
            changed = true;
        }

        return changed;
    }

    static MethodNode buildIsCustomNonIrisPipeline(String desc) {
        // private static boolean oalgo$isCustomNonIrisPipeline(RenderPipeline rp)
        // Returns true for custom Veil extension-only shaders that cannot be replaced by generic Iris shaders
        // (e.g., simulated:native/end_sea_layers with EndSeaLayerParams UBO & 48 additive shadow-masked quads).
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$isCustomNonIrisPipeline", desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lCheckShaders = new LabelNode();
        LabelNode lShaderLoop = new LabelNode();
        LabelNode lShaderLoopEnd = new LabelNode();
        LabelNode lUniformLoop = new LabelNode();
        LabelNode lReturnTrue = new LabelNode();
        LabelNode lReturnFalse = new LabelNode();

        Object[] f0 = new Object[]{RENDER_PIPELINE};
        Object[] f1 = new Object[]{RENDER_PIPELINE, "java/util/Iterator"};

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCheckShaders));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // 1. Check rp.getShaders().values() for simulated:*end_sea_layers
        il.add(lCheckShaders);
        il.add(new FrameNode(Opcodes.F_FULL, f0.length, f0, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getShaders", "()Ljava/util/Map;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(lShaderLoop);
        il.add(new FrameNode(Opcodes.F_FULL, f1.length, f1, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lShaderLoopEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IDENTIFIER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lShaderLoop));
        il.add(new LdcInsnNode("simulated"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getNamespace", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lShaderLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getPath", "()Ljava/lang/String;", false));
        il.add(new LdcInsnNode("end_sea_layers"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lReturnTrue));
        il.add(new JumpInsnNode(Opcodes.GOTO, lShaderLoop));

        // 2. Check BindGroupLayout.flattenUniforms(rp.getBindGroupLayouts()) for "EndSeaLayerParams"
        il.add(lShaderLoopEnd);
        il.add(new FrameNode(Opcodes.F_FULL, f0.length, f0, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getBindGroupLayouts", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/renderpearl/api/pipeline/BindGroupLayout",
                "flattenUniforms", "(Ljava/util/List;)Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(lUniformLoop);
        il.add(new FrameNode(Opcodes.F_FULL, f1.length, f1, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lReturnFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/renderpearl/api/pipeline/BindGroupLayout$UniformDescription"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lUniformLoop));
        il.add(new LdcInsnNode("EndSeaLayerParams"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/renderpearl/api/pipeline/BindGroupLayout$UniformDescription",
                "name", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lReturnTrue));
        il.add(new JumpInsnNode(Opcodes.GOTO, lUniformLoop));

        il.add(lReturnTrue);
        il.add(new FrameNode(Opcodes.F_FULL, f0.length, f0, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lReturnFalse);
        il.add(new FrameNode(Opcodes.F_FULL, f0.length, f0, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    static MethodNode buildOrFallbackVeilMethod(String desc, String customDesc) {
        // private static ShaderKey oalgo$orFallbackVeil(ShaderKey key, IrisRenderingPipeline iris, RenderPipeline rp, boolean isShadow)
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$orFallbackVeil", desc, null, null);
        InsnList il = mn.instructions;

        // Locals:
        // 0: ShaderKey key, 1: IrisRenderingPipeline iris, 2: RenderPipeline rp, 3: boolean isShadow
        // 4: ConcurrentHashMap cache, 5: Object cached, 6: Identifier loc, 7: String path
        // 8: VertexFormat fmt, 9: boolean blended, 10: boolean cutout, 11: boolean castsShadow
        // 12: ShaderKey resolved
        LabelNode lCheckRp = new LabelNode();
        LabelNode lShadowCache = new LabelNode();
        LabelNode lHaveCache = new LabelNode();
        LabelNode lCacheMiss = new LabelNode();
        LabelNode lReturnNull = new LabelNode();
        LabelNode lCheckPath = new LabelNode();
        LabelNode lFmtNull = new LabelNode();
        LabelNode lHaveFmt = new LabelNode();
        LabelNode lNotBlended = new LabelNode();
        LabelNode lHaveBlended = new LabelNode();
        LabelNode lNoCutout = new LabelNode();
        LabelNode lHaveCutout = new LabelNode();
        LabelNode lNoShadow = new LabelNode();
        LabelNode lHaveCastsShadow = new LabelNode();
        LabelNode lNotLines = new LabelNode();
        LabelNode lNotBlock = new LabelNode();
        LabelNode lNotEntity = new LabelNode();
        LabelNode lNotPosColor = new LabelNode();
        LabelNode lNotPosTex = new LabelNode();
        LabelNode lBlockMain = new LabelNode();
        LabelNode lBlockOpaque = new LabelNode();
        LabelNode lBlockShadow = new LabelNode();
        LabelNode lEntityMain = new LabelNode();
        LabelNode lEntityOpaque = new LabelNode();
        LabelNode lEntityShadow = new LabelNode();
        LabelNode lLinesMain = new LabelNode();
        LabelNode lPosColorMain = new LabelNode();
        LabelNode lPosTexMain = new LabelNode();
        LabelNode lFallbackMain = new LabelNode();
        LabelNode lStoreResult = new LabelNode();
        LabelNode lStoreSentinel = new LabelNode();

        Object[] f0 = new Object[]{SHADER_KEY, IRIS_PIPELINE, RENDER_PIPELINE, Opcodes.INTEGER};

        // if (key != null) return key;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckRp));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCheckRp);
        il.add(new FrameNode(Opcodes.F_FULL, f0.length, f0, 0, new Object[]{}));
        // if (rp == null) return null;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lShadowCache));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        // cache = isShadow ? oalgo$veilShadowCache : oalgo$veilMainCache;
        il.add(lShadowCache);
        il.add(new FrameNode(Opcodes.F_FULL, f0.length, f0, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        LabelNode lUseMain = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUseMain));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IRIS_PIPELINES, "oalgo$veilShadowCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveCache));

        il.add(lUseMain);
        il.add(new FrameNode(Opcodes.F_FULL, f0.length, f0, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IRIS_PIPELINES, "oalgo$veilMainCache", "Ljava/util/concurrent/ConcurrentHashMap;"));

        il.add(lHaveCache);
        il.add(new FrameNode(Opcodes.F_FULL, f0.length, f0, 1, new Object[]{"java/util/concurrent/ConcurrentHashMap"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Object cached = cache.get(rp);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCacheMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IRIS_PIPELINES, "oalgo$veilNoneSentinel", "Ljava/lang/Object;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lReturnNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SHADER_KEY));
        il.add(new InsnNode(Opcodes.ARETURN));

        Object[] f5 = new Object[]{SHADER_KEY, IRIS_PIPELINE, RENDER_PIPELINE, Opcodes.INTEGER, "java/util/concurrent/ConcurrentHashMap", "java/lang/Object"};
        il.add(lReturnNull);
        il.add(new FrameNode(Opcodes.F_FULL, f5.length, f5, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Cache miss: inspect location
        il.add(lCacheMiss);
        il.add(new FrameNode(Opcodes.F_FULL, f5.length, f5, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getLocation", "()L" + IDENTIFIER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnNull));
        il.add(new LdcInsnNode("veil"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getNamespace", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lReturnNull));

        // Only handle veil:dynamic/* and veil:draw/*
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getPath", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new LdcInsnNode("dynamic/"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCheckPath));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new LdcInsnNode("draw/"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lReturnNull));

        Object[] f7 = new Object[]{SHADER_KEY, IRIS_PIPELINE, RENDER_PIPELINE, Opcodes.INTEGER, "java/util/concurrent/ConcurrentHashMap", "java/lang/Object", IDENTIFIER, "java/lang/String"};
        il.add(lCheckPath);
        il.add(new FrameNode(Opcodes.F_FULL, f7.length, f7, 0, new Object[]{}));

        // Never override custom extension-only Veil shaders (e.g. simulated:native/end_sea_layers) with generic Iris shaders
        LabelNode lNotCustom = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IRIS_PIPELINES, "oalgo$isCustomNonIrisPipeline", customDesc, false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotCustom));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IRIS_PIPELINES, "oalgo$veilNoneSentinel", "Ljava/lang/Object;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNotCustom);
        il.add(new FrameNode(Opcodes.F_FULL, f7.length, f7, 0, new Object[]{}));

        // VertexFormat fmt = rp.getVertexFormatBindings().isEmpty() ? null : rp.getVertexFormatBinding(0);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getVertexFormatBindings", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFmtNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getVertexFormatBinding", "(I)L" + VERTEX_FORMAT + ";", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveFmt));

        il.add(lFmtNull);
        il.add(new FrameNode(Opcodes.F_FULL, f7.length, f7, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));

        il.add(lHaveFmt);
        il.add(new FrameNode(Opcodes.F_FULL, f7.length, f7, 1, new Object[]{VERTEX_FORMAT}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // boolean blended = !rp.getColorTargetStates().isEmpty() && first != null && first.blendFunction().isPresent();
        Object[] f8 = new Object[]{SHADER_KEY, IRIS_PIPELINE, RENDER_PIPELINE, Opcodes.INTEGER, "java/util/concurrent/ConcurrentHashMap", "java/lang/Object", IDENTIFIER, "java/lang/String", VERTEX_FORMAT};
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getColorTargetStates", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNotBlended));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getColorTargetStates", "()Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, COLOR_TARGET));
        il.add(new InsnNode(Opcodes.DUP));
        LabelNode lPopNotBlended = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNULL, lPopNotBlended));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COLOR_TARGET, "blendFunction", "()Ljava/util/Optional;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveBlended));

        il.add(lPopNotBlended);
        il.add(new FrameNode(Opcodes.F_FULL, f8.length, f8, 1, new Object[]{COLOR_TARGET}));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNotBlended);
        il.add(new FrameNode(Opcodes.F_FULL, f8.length, f8, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));

        il.add(lHaveBlended);
        il.add(new FrameNode(Opcodes.F_FULL, f8.length, f8, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        // boolean cutout = rp.getShaderDefines() != null && (flags contains ALPHA_CUTOUT || values containsKey ALPHA_CUTOUT)
        Object[] f9 = new Object[]{SHADER_KEY, IRIS_PIPELINE, RENDER_PIPELINE, Opcodes.INTEGER, "java/util/concurrent/ConcurrentHashMap", "java/lang/Object", IDENTIFIER, "java/lang/String", VERTEX_FORMAT, Opcodes.INTEGER};
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getShaderDefines", "()L" + SHADER_DEFINES + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNoCutout));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getShaderDefines", "()L" + SHADER_DEFINES + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SHADER_DEFINES, "asSourceDirectives", "()Ljava/lang/String;", false));
        il.add(new LdcInsnNode("CUTOUT"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveCutout));

        il.add(lNoCutout);
        il.add(new FrameNode(Opcodes.F_FULL, f9.length, f9, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));

        il.add(lHaveCutout);
        il.add(new FrameNode(Opcodes.F_FULL, f9.length, f9, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        // boolean castsShadow = depth != null && depth.depthTest() != CompareOp.ALWAYS_PASS && (depth.writeDepth() || blended);
        Object[] f10 = new Object[]{SHADER_KEY, IRIS_PIPELINE, RENDER_PIPELINE, Opcodes.INTEGER, "java/util/concurrent/ConcurrentHashMap", "java/lang/Object", IDENTIFIER, "java/lang/String", VERTEX_FORMAT, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getDepthStencilState", "()L" + DEPTH_STENCIL + ";", false));
        il.add(new InsnNode(Opcodes.DUP));
        LabelNode lPopNoShadow = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNULL, lPopNoShadow));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEPTH_STENCIL, "depthTest", "()L" + COMPARE_OP + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, COMPARE_OP, "ALWAYS_PASS", "L" + COMPARE_OP + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lPopNoShadow));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEPTH_STENCIL, "writeDepth", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lHaveCastsShadow)); // actually wait: need value on stack!
        // Let's keep stack exact:
        // Replace that jump cleanly:
        il.remove(il.getLast());
        LabelNode lShadowYes = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, lShadowYes));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); // blended
        il.add(new JumpInsnNode(Opcodes.IFNE, lShadowYes));
        il.add(new JumpInsnNode(Opcodes.GOTO, lNoShadow));

        il.add(lPopNoShadow);
        il.add(new FrameNode(Opcodes.F_FULL, f10.length, f10, 1, new Object[]{DEPTH_STENCIL}));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNoShadow);
        il.add(new FrameNode(Opcodes.F_FULL, f10.length, f10, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveCastsShadow));

        il.add(lShadowYes);
        il.add(new FrameNode(Opcodes.F_FULL, f10.length, f10, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));

        il.add(lHaveCastsShadow);
        il.add(new FrameNode(Opcodes.F_FULL, f10.length, f10, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));

        Object[] f11 = new Object[]{SHADER_KEY, IRIS_PIPELINE, RENDER_PIPELINE, Opcodes.INTEGER, "java/util/concurrent/ConcurrentHashMap", "java/lang/Object", IDENTIFIER, "java/lang/String", VERTEX_FORMAT, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        // 1) LINES topology or LINE_WIDTH formats
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getPrimitiveTopology", "()L" + TOPOLOGY + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, TOPOLOGY, "LINES", "L" + TOPOLOGY + ";"));
        LabelNode lIsLines = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lIsLines));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEFAULT_VERTEX_FORMAT, "POSITION_COLOR_LINE_WIDTH", "L" + VERTEX_FORMAT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERTEX_FORMAT, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lIsLines));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEFAULT_VERTEX_FORMAT, "POSITION_COLOR_NORMAL_LINE_WIDTH", "L" + VERTEX_FORMAT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERTEX_FORMAT, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotLines));

        il.add(lIsLines);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3)); // isShadow
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLinesMain));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11)); // castsShadow
        il.add(new JumpInsnNode(Opcodes.IFEQ, lStoreSentinel));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); // blended -> no shadow for blended lines
        il.add(new JumpInsnNode(Opcodes.IFNE, lStoreSentinel));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "SHADOW_LINES", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        il.add(lLinesMain);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "LINES", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        // 2) BLOCK format
        il.add(lNotLines);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEFAULT_VERTEX_FORMAT, "BLOCK", "L" + VERTEX_FORMAT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERTEX_FORMAT, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotBlock));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBlockMain));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lStoreSentinel));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBlockShadow));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "SHADOW_TRANSLUCENT", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        il.add(lBlockShadow);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "SHADOW_TERRAIN_CUTOUT", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        il.add(lBlockMain);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBlockOpaque));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "TERRAIN_TRANSLUCENT", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        il.add(lBlockOpaque);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        LabelNode lBlockSolid = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBlockSolid));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "TERRAIN_CUTOUT", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));
        il.add(lBlockSolid);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "TERRAIN_SOLID", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        // 3) ENTITY / ENTITY_GLINT_SPECIAL
        il.add(lNotBlock);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEFAULT_VERTEX_FORMAT, "ENTITY", "L" + VERTEX_FORMAT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERTEX_FORMAT, "equals", "(Ljava/lang/Object;)Z", false));
        LabelNode lIsEntity = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, lIsEntity));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEFAULT_VERTEX_FORMAT, "ENTITY_GLINT_SPECIAL", "L" + VERTEX_FORMAT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERTEX_FORMAT, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotEntity));

        il.add(lIsEntity);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEntityMain));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lStoreSentinel));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNE, lStoreSentinel));
        il.add(lEntityShadow);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "SHADOW_ENTITIES_CUTOUT", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        il.add(lEntityMain);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEntityOpaque));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "ENTITIES_TRANSLUCENT", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        il.add(lEntityOpaque);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        LabelNode lEntitySolid = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEntitySolid));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "ENTITIES_CUTOUT_DIFFUSE", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));
        il.add(lEntitySolid);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "ENTITIES_SOLID", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        // 4) POSITION / POSITION_COLOR / POSITION_COLOR_NORMAL / POSITION_COLOR_LIGHTMAP (untextured)
        il.add(lNotEntity);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        LabelNode lIsPosColor = new LabelNode();
        for (String fn : new String[]{"POSITION", "POSITION_COLOR", "POSITION_COLOR_NORMAL", "POSITION_COLOR_LIGHTMAP"}) {
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEFAULT_VERTEX_FORMAT, fn, "L" + VERTEX_FORMAT + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERTEX_FORMAT, "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lIsPosColor));
        }
        il.add(new JumpInsnNode(Opcodes.GOTO, lNotPosColor));

        il.add(lIsPosColor);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPosColorMain));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lStoreSentinel));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNE, lStoreSentinel));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "SHADOW_BASIC_COLOR", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        il.add(lPosColorMain);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "BASIC_COLOR", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        // 5) POSITION_TEX* / PARTICLE
        il.add(lNotPosColor);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        LabelNode lIsPosTex = new LabelNode();
        for (String fn : new String[]{"POSITION_TEX", "POSITION_TEX_COLOR", "POSITION_TEX_LIGHTMAP_COLOR", "POSITION_TEX_COLOR_NORMAL", "POSITION_COLOR_TEX_LIGHTMAP", "PARTICLE"}) {
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEFAULT_VERTEX_FORMAT, fn, "L" + VERTEX_FORMAT + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERTEX_FORMAT, "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lIsPosTex));
        }
        il.add(new JumpInsnNode(Opcodes.GOTO, lNotPosTex));

        il.add(lIsPosTex);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPosTexMain));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lStoreSentinel));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNE, lStoreSentinel));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "SHADOW_TEX_COLOR", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        il.add(lPosTexMain);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "TEXTURED_COLOR", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        // 6) Fallback for custom Veil vertex formats
        il.add(lNotPosTex);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallbackMain));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lStoreSentinel));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNE, lStoreSentinel));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "SHADOW_TEX_COLOR", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        il.add(lFallbackMain);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        LabelNode lFbOpaque = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFbOpaque));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "TERRAIN_TRANSLUCENT", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));
        il.add(lFbOpaque);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SHADER_KEY, "TEXTURED_COLOR", "L" + SHADER_KEY + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStoreResult));

        // Store null sentinel (intentional non-shadow-casting pipeline)
        il.add(lStoreSentinel);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IRIS_PIPELINES, "oalgo$veilNoneSentinel", "Ljava/lang/Object;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Store resolved ShaderKey & return
        il.add(lStoreResult);
        il.add(new FrameNode(Opcodes.F_FULL, f11.length, f11, 1, new Object[]{SHADER_KEY}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new InsnNode(Opcodes.ARETURN));

        return mn;
    }

    // =========================================================================
    // 2. IRIS: MixinWorldUniforms — zero-alloc fast-path for skipped entity_shadow
    // =========================================================================
    static boolean patchMixinWorldUniforms(ClassNode cn) {
        String helperDesc = "(Lnet/irisshaders/iris/pipeline/WorldRenderPass;Lcom/mojang/renderpearl/frontend/FrontendRenderPipeline;)Z";
        MethodNode existingHelper = findMethod(cn, "oalgo$shouldLogUnmapped", helperDesc);
        if (existingHelper != null) {
            boolean hasEndSeaSuppress = false;
            for (AbstractInsnNode insn = existingHelper.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof LdcInsnNode ldc && "end_sea_layers".equals(ldc.cst)) {
                    hasEndSeaSuppress = true;
                    break;
                }
            }
            if (hasEndSeaSuppress) {
                return false;
            }
            cn.methods.remove(existingHelper);
        } else {
            MethodNode check = findMethod(cn, "iris$checkPipeline",
                    "(Lcom/mojang/renderpearl/api/pipeline/CompiledRenderPipeline;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)V");
            requireMethod(check, "MixinWorldUniforms.iris$checkPipeline");

            // Replace `iris$unmappedPipelines.add(phase + ":" + name)` (bci 97..117) with a single
            // `INVOKESTATIC oalgo$shouldLogUnmapped(pass, frontend)` — ZERO branches/FrameNodes added
            // inside iris$checkPipeline (100% preserving all existing StackMapTable F_APPEND/F_CHOP deltas)!
            FieldInsnNode targetGet = null;
            MethodInsnNode targetAdd = null;
            for (AbstractInsnNode insn = check.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode f
                        && f.getOpcode() == Opcodes.GETSTATIC
                        && f.owner.equals(cn.name)
                        && f.name.equals("iris$unmappedPipelines")) {
                    targetGet = f;
                } else if (targetGet != null && insn instanceof MethodInsnNode m
                        && m.getOpcode() == Opcodes.INVOKEINTERFACE
                        && m.owner.equals("java/util/Set")
                        && m.name.equals("add")) {
                    targetAdd = m;
                    break;
                }
            }
            if (targetGet == null || targetAdd == null) {
                throw new IllegalStateException("Could not find iris$unmappedPipelines.add(...) in MixinWorldUniforms.iris$checkPipeline");
            }

            InsnList call = new InsnList();
            call.add(new VarInsnNode(Opcodes.ALOAD, 3));
            call.add(new VarInsnNode(Opcodes.ALOAD, 4));
            call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$shouldLogUnmapped", helperDesc, false));
            check.instructions.insertBefore(targetGet, call);
            AbstractInsnNode cur = targetGet;
            while (true) {
                AbstractInsnNode next = cur.getNext();
                check.instructions.remove(cur);
                if (cur == targetAdd) break;
                cur = next;
            }
        }

        // Add private static helper annotated @Unique:
        //   if (pass.getPhase() == Phase.SHADOW && "minecraft:pipeline/entity_shadow".equals(fp.name())) return false;
        //   if (name != null && name.contains("end_sea_layers")) return false;
        //   return iris$unmappedPipelines.add(pass.getPhase() + ":" + fp.name());
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$shouldLogUnmapped", helperDesc, null, null);
        helper.visitAnnotation("Lorg/spongepowered/asm/mixin/Unique;", true);
        InsnList il = helper.instructions;
        LabelNode lCheckEndSea = new LabelNode();
        LabelNode lNormal = new LabelNode();
        Object[] fh = new Object[]{
                "net/irisshaders/iris/pipeline/WorldRenderPass",
                "com/mojang/renderpearl/frontend/FrontendRenderPipeline",
                PHASE,
                "java/lang/String"
        };
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/pipeline/WorldRenderPass", "getPhase", "()L" + PHASE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/renderpearl/frontend/FrontendRenderPipeline", "name", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PHASE, "SHADOW", "L" + PHASE + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCheckEndSea));
        il.add(new LdcInsnNode("minecraft:pipeline/entity_shadow"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckEndSea));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lCheckEndSea);
        il.add(new FrameNode(Opcodes.F_FULL, fh.length, fh, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNormal));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode("end_sea_layers"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNormal));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lNormal);
        il.add(new FrameNode(Opcodes.F_FULL, fh.length, fh, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "iris$unmappedPipelines", "Ljava/util/Set;"));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/Object;)Ljava/lang/StringBuilder;", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, ':'));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        return true;
    }

    // =========================================================================
    // 3. IRIS: ExtendedShader — zero-alloc texture(int), blend cache, apply fast-path
    // =========================================================================
    static boolean patchExtendedShader(ClassNode cn) {
        if (hasField(cn, "oalgo$opt9Patched")) {
            return false;
        }

        // Marker + instance cache fields
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$opt9Patched", "Z", null, 1));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$nullBlendSentinel", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$blendCache", "Ljava/util/IdentityHashMap;", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$lastVariant", "L" + EXTENDED_SHADER_VARIANT + ";", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$lastSource", "L" + RENDER_PIPELINE + ";", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$lastFormats", "Ljava/util/List;", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$lastDepth", "L" + GPU_FORMAT + ";", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$lastPipeline", "L" + GRAPHICS_PIPELINE + ";", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$lastUboLayout", "L" + SRL + ";", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$uboPairs", "[Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$uboHasPush", "Z", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$uboMap", "Ljava/util/HashMap;", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$uboLists", "[Ljava/util/ArrayList;", null, null));

        // Ensure <clinit> initializes oalgo$nullBlendSentinel
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Object"));
            clinit.instructions.add(new InsnNode(Opcodes.DUP));
            clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, EXTENDED_SHADER, "oalgo$nullBlendSentinel", "Ljava/lang/Object;"));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            InsnList init = new InsnList();
            init.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Object"));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, EXTENDED_SHADER, "oalgo$nullBlendSentinel", "Ljava/lang/Object;"));
            clinit.instructions.insert(init);
        }

        // 3a. Rewrite texture(int) -> zero-alloc switch + safe fallback for idx==0
        MethodNode textureM = findMethod(cn, "texture", "(I)L" + TEX_VIEW_SAMPLER + ";");
        requireMethod(textureM, EXTENDED_SHADER + ".texture(I)");
        rewriteExtendedShaderTexture(textureM);

        // 3b. Rewrite lambda$new$3 and lambda$new$5 to call texture(int) once
        MethodNode lam3 = findMethod(cn, "lambda$new$3", "(IL" + IRIS_PIPELINE + ";)Lcom/mojang/renderpearl/api/textures/GpuTextureView;");
        requireMethod(lam3, EXTENDED_SHADER + ".lambda$new$3");
        rewriteExtendedShaderLam3(lam3);

        MethodNode lam5 = findMethod(cn, "lambda$new$5", "(I)Lcom/mojang/renderpearl/api/textures/GpuSampler;");
        requireMethod(lam5, EXTENDED_SHADER + ".lambda$new$5");
        rewriteExtendedShaderLam5(lam5);

        // 3c. Cache blend(RenderPipeline)
        MethodNode blendM = findMethod(cn, "blend", "(L" + RENDER_PIPELINE + ";)L" + BLEND_MODE + ";");
        requireMethod(blendM, EXTENDED_SHADER + ".blend");
        rewriteExtendedShaderBlend(cn, blendM);

        // 3d. Add oalgo$resolvePipeline & oalgo$bindUbos helpers, and rewrite apply(...)
        cn.methods.add(buildExtendedShaderResolvePipeline());
        cn.methods.add(buildExtendedShaderBindUbos());

        MethodNode applyM = findMethod(cn, "apply",
                "(Lnet/irisshaders/iris/backend/IrisRenderPass;Lnet/irisshaders/iris/pipeline/IrisRenderPipeline;L" + PHASE + ";L" + GPU_FORMAT + ";Ljava/util/Map;Ljava/nio/ByteBuffer;JJ)V");
        requireMethod(applyM, EXTENDED_SHADER + ".apply");
        rewriteExtendedShaderApply(applyM);

        return true;
    }

    static void rewriteExtendedShaderTexture(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lCase0 = new LabelNode();
        LabelNode lCase1 = new LabelNode();
        LabelNode lCase2 = new LabelNode();
        LabelNode lDefault = new LabelNode();
        LabelNode lLoop0 = new LabelNode();
        LabelNode lLoop0End = new LabelNode();

        Object[] fBase = new Object[]{EXTENDED_SHADER, Opcodes.INTEGER};
        Object[] fMap = new Object[]{EXTENDED_SHADER, Opcodes.INTEGER, "java/util/Map"};

        // Map m = this.drawResources;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "drawResources", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new TableSwitchInsnNode(0, 2, lDefault, lCase0, lCase1, lCase2));

        // Case 0: Sampler0, u_BlockTex, u_MainSampler, then any TextureViewAndSampler fallback, else null
        il.add(lCase0);
        il.add(new FrameNode(Opcodes.F_FULL, fMap.length, fMap, 0, new Object[]{}));
        for (String key : new String[]{"Sampler0", "u_BlockTex", "u_MainSampler"}) {
            LabelNode lNext = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new LdcInsnNode(key));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, TEX_VIEW_SAMPLER));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, TEX_VIEW_SAMPLER));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_FULL, fMap.length, fMap, 1, new Object[]{"java/lang/Object"}));
            il.add(new InsnNode(Opcodes.POP));
        }
        // Fallback scan values for any TextureViewAndSampler (e.g., custom Veil sampler name)
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoop0End));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        Object[] fIter = new Object[]{EXTENDED_SHADER, Opcodes.INTEGER, "java/util/Map", "java/util/Iterator"};
        il.add(lLoop0);
        il.add(new FrameNode(Opcodes.F_FULL, fIter.length, fIter, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop0End));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.DUP));
        LabelNode lNotTex = new LabelNode();
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, TEX_VIEW_SAMPLER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotTex));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TEX_VIEW_SAMPLER));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNotTex);
        il.add(new FrameNode(Opcodes.F_FULL, fIter.length, fIter, 1, new Object[]{"java/lang/Object"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop0));

        il.add(lLoop0End);
        il.add(new FrameNode(Opcodes.F_FULL, fMap.length, fMap, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Case 1: Sampler1
        il.add(lCase1);
        il.add(new FrameNode(Opcodes.F_FULL, fMap.length, fMap, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("Sampler1"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.DUP));
        LabelNode lCase1Null = new LabelNode();
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, TEX_VIEW_SAMPLER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCase1Null));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TEX_VIEW_SAMPLER));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCase1Null);
        il.add(new FrameNode(Opcodes.F_FULL, fMap.length, fMap, 1, new Object[]{"java/lang/Object"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Case 2: Sampler2, u_LightTex, u_Lightmap
        il.add(lCase2);
        il.add(new FrameNode(Opcodes.F_FULL, fMap.length, fMap, 0, new Object[]{}));
        for (String key : new String[]{"Sampler2", "u_LightTex", "u_Lightmap"}) {
            LabelNode lNext = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new LdcInsnNode(key));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, TEX_VIEW_SAMPLER));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, TEX_VIEW_SAMPLER));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_FULL, fMap.length, fMap, 1, new Object[]{"java/lang/Object"}));
            il.add(new InsnNode(Opcodes.POP));
        }
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Default: throw IllegalArgumentException("Unsupported external texture unit " + idx)
        il.add(lDefault);
        il.add(new FrameNode(Opcodes.F_FULL, fMap.length, fMap, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalArgumentException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Unsupported external texture unit "));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));
    }

    static void rewriteExtendedShaderLam3(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lNotNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EXTENDED_SHADER, "texture", "(I)L" + TEX_VIEW_SAMPLER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IRIS_PIPELINE, "getBiggerWhitePixel", "()Lnet/irisshaders/iris/targets/backed/NativeImageBackedSingleColorTexture;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/targets/backed/NativeImageBackedSingleColorTexture", "getTextureView", "()Lcom/mojang/renderpearl/api/textures/GpuTextureView;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNotNull);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{EXTENDED_SHADER, Opcodes.INTEGER, IRIS_PIPELINE, TEX_VIEW_SAMPLER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TEX_VIEW_SAMPLER, "view", "()Lcom/mojang/renderpearl/api/textures/GpuTextureView;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    static void rewriteExtendedShaderLam5(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lNotNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EXTENDED_SHADER, "texture", "(I)L" + TEX_VIEW_SAMPLER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNotNull);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{EXTENDED_SHADER, Opcodes.INTEGER, TEX_VIEW_SAMPLER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TEX_VIEW_SAMPLER, "sampler", "()Lcom/mojang/renderpearl/api/textures/GpuSampler;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    static void rewriteExtendedShaderBlend(ClassNode cn, MethodNode blendM) {
        // Rename original blend -> oalgo$computeBlend, then write cached wrapper in blend
        MethodNode orig = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$computeBlend", blendM.desc, null, null);
        blendM.accept(orig);
        orig.name = "oalgo$computeBlend";
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        cn.methods.add(orig);

        blendM.instructions.clear();
        blendM.tryCatchBlocks.clear();
        blendM.localVariables = null;

        InsnList il = blendM.instructions;
        LabelNode lUseCache = new LabelNode();
        LabelNode lHaveMap = new LabelNode();
        LabelNode lCacheMiss = new LabelNode();
        LabelNode lReturnNull = new LabelNode();
        LabelNode lStoreVal = new LabelNode();

        Object[] f1 = new Object[]{EXTENDED_SHADER, RENDER_PIPELINE};
        Object[] f2 = new Object[]{EXTENDED_SHADER, RENDER_PIPELINE, "java/util/IdentityHashMap"};
        Object[] f3 = new Object[]{EXTENDED_SHADER, RENDER_PIPELINE, "java/util/IdentityHashMap", "java/lang/Object"};

        // Fast path: if (this.blendOverride != null) return this.blendOverride.blendMode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "blendOverride", "Lnet/irisshaders/iris/gl/blending/BlendModeOverride;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lUseCache));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "blendOverride", "Lnet/irisshaders/iris/gl/blending/BlendModeOverride;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/gl/blending/BlendModeOverride", "blendMode", "()L" + BLEND_MODE + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lUseCache);
        il.add(new FrameNode(Opcodes.F_FULL, f1.length, f1, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "oalgo$blendCache", "Ljava/util/IdentityHashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMap));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "(I)V", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "oalgo$blendCache", "Ljava/util/IdentityHashMap;"));

        il.add(lHaveMap);
        il.add(new FrameNode(Opcodes.F_FULL, f2.length, f2, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCacheMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, EXTENDED_SHADER, "oalgo$nullBlendSentinel", "Ljava/lang/Object;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lReturnNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLEND_MODE));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lReturnNull);
        il.add(new FrameNode(Opcodes.F_FULL, f3.length, f3, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCacheMiss);
        il.add(new FrameNode(Opcodes.F_FULL, f3.length, f3, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, EXTENDED_SHADER, "oalgo$computeBlend", blendM.desc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lStoreVal));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, EXTENDED_SHADER, "oalgo$nullBlendSentinel", "Ljava/lang/Object;"));
        LabelNode lPut = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.GOTO, lPut));

        Object[] f4 = new Object[]{EXTENDED_SHADER, RENDER_PIPELINE, "java/util/IdentityHashMap", "java/lang/Object", BLEND_MODE};
        il.add(lStoreVal);
        il.add(new FrameNode(Opcodes.F_FULL, f4.length, f4, 2, new Object[]{"java/util/IdentityHashMap", RENDER_PIPELINE}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));

        il.add(lPut);
        il.add(new FrameNode(Opcodes.F_FULL, f4.length, f4, 3, new Object[]{"java/util/IdentityHashMap", RENDER_PIPELINE, "java/lang/Object"}));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    static MethodNode buildExtendedShaderResolvePipeline() {
        // private GraphicsPipeline oalgo$resolvePipeline(Variant variant, RenderPipeline vanilla, IrisRenderPipeline override, Phase phase, GpuFormat depthFormat)
        String desc = "(L" + EXTENDED_SHADER_VARIANT + ";L" + RENDER_PIPELINE + ";Lnet/irisshaders/iris/pipeline/IrisRenderPipeline;L" + PHASE + ";L" + GPU_FORMAT + ";)L" + GRAPHICS_PIPELINE + ";";
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$resolvePipeline", desc, null, null);
        InsnList il = mn.instructions;

        // Locals: 0=this, 1=variant, 2=vanilla, 3=override, 4=phase, 5=depthFormat, 6=formats, 7=key, 8=pipe
        Object[] f6 = new Object[]{EXTENDED_SHADER, EXTENDED_SHADER_VARIANT, RENDER_PIPELINE, "net/irisshaders/iris/pipeline/IrisRenderPipeline", PHASE, GPU_FORMAT, "java/util/List"};
        Object[] f8 = new Object[]{EXTENDED_SHADER, EXTENDED_SHADER_VARIANT, RENDER_PIPELINE, "net/irisshaders/iris/pipeline/IrisRenderPipeline", PHASE, GPU_FORMAT, "java/util/List", EXTENDED_SHADER_KEY, GRAPHICS_PIPELINE};

        LabelNode lSlow = new LabelNode();
        LabelNode lCacheHit = new LabelNode();

        // List formats = override.vertexFormats();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/pipeline/IrisRenderPipeline", "vertexFormats", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // Fast 1-entry inline cache (identity match on variant, vanilla, formats, depthFormat)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "oalgo$lastPipeline", "L" + GRAPHICS_PIPELINE + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSlow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "oalgo$lastVariant", "L" + EXTENDED_SHADER_VARIANT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lSlow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "oalgo$lastSource", "L" + RENDER_PIPELINE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lSlow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "oalgo$lastFormats", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lSlow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "oalgo$lastDepth", "L" + GPU_FORMAT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lSlow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "oalgo$lastPipeline", "L" + GRAPHICS_PIPELINE + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Slow path: lookup variant.pipelines.get(key), only call prepare(..., false) on miss!
        il.add(lSlow);
        il.add(new FrameNode(Opcodes.F_FULL, f6.length, f6, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, EXTENDED_SHADER_KEY));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, EXTENDED_SHADER_KEY, "<init>", "(L" + RENDER_PIPELINE + ";Ljava/util/List;L" + GPU_FORMAT + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER_VARIANT, "pipelines", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, GRAPHICS_PIPELINE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCacheHit));

        // Miss: pipe = this.prepare(variant, vanilla, formats, phase, depthFormat, false); variant.pipelines.put(key, pipe);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, EXTENDED_SHADER, "prepare",
                "(L" + EXTENDED_SHADER_VARIANT + ";L" + RENDER_PIPELINE + ";Ljava/util/List;L" + PHASE + ";L" + GPU_FORMAT + ";Z)L" + GRAPHICS_PIPELINE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER_VARIANT, "pipelines", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        // Update 1-entry inline cache
        il.add(lCacheHit);
        il.add(new FrameNode(Opcodes.F_FULL, f8.length, f8, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "oalgo$lastVariant", "L" + EXTENDED_SHADER_VARIANT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "oalgo$lastSource", "L" + RENDER_PIPELINE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "oalgo$lastFormats", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "oalgo$lastDepth", "L" + GPU_FORMAT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "oalgo$lastPipeline", "L" + GRAPHICS_PIPELINE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static MethodNode buildExtendedShaderBindUbos() {
        // private Map oalgo$bindUbos(Variant variant, Map resources, ByteBuffer pushConstants)
        String desc = "(L" + EXTENDED_SHADER_VARIANT + ";Ljava/util/Map;Ljava/nio/ByteBuffer;)Ljava/util/Map;";
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$bindUbos", desc, null, null);
        InsnList il = mn.instructions;

        // Locals:
        // 0=this, 1=variant, 2=resources, 3=pushConstants, 4=layout
        // Build-cache locals: 5=ArrayList tmp, 6=boolean hasPush, 7=Iterator it, 8=Descriptor d, 9=String dname, 10=String keyName
        // Hot-path locals: 5=String[] pairs, 6=int pairCount, 7=HashMap map, 8=ArrayList[] lists, 9=int i, 10=Object buf
        Object[] f4 = new Object[]{EXTENDED_SHADER, EXTENDED_SHADER_VARIANT, "java/util/Map", "java/nio/ByteBuffer", SRL};
        Object[] fBuildIter = new Object[]{EXTENDED_SHADER, EXTENDED_SHADER_VARIANT, "java/util/Map", "java/nio/ByteBuffer", SRL, "java/util/ArrayList", Opcodes.INTEGER, "java/util/Iterator"};
        Object[] fBuildD = new Object[]{EXTENDED_SHADER, EXTENDED_SHADER_VARIANT, "java/util/Map", "java/nio/ByteBuffer", SRL, "java/util/ArrayList", Opcodes.INTEGER, "java/util/Iterator", SRL_DESC, "java/lang/String"};
        Object[] fBuildArr = new Object[]{EXTENDED_SHADER, EXTENDED_SHADER_VARIANT, "java/util/Map", "java/nio/ByteBuffer", SRL, "java/util/ArrayList", Opcodes.INTEGER, "[Ljava/lang/String;", Opcodes.INTEGER, "java/util/HashMap", "[Ljava/util/ArrayList;", Opcodes.INTEGER};
        Object[] fHot = new Object[]{EXTENDED_SHADER, EXTENDED_SHADER_VARIANT, "java/util/Map", "java/nio/ByteBuffer", SRL, "[Ljava/lang/String;", Opcodes.INTEGER, "java/util/HashMap", "[Ljava/util/ArrayList;", Opcodes.INTEGER};

        LabelNode lCacheValid = new LabelNode();
        LabelNode lIterLoop = new LabelNode();
        LabelNode lIterNext = new LabelNode();
        LabelNode lIterDone = new LabelNode();
        LabelNode lNotPush = new LabelNode();
        LabelNode lNotIrisPref = new LabelNode();
        LabelNode lHaveKey = new LabelNode();
        LabelNode lAllocLoop = new LabelNode();
        LabelNode lAllocDone = new LabelNode();
        LabelNode lCheckPushOk = new LabelNode();
        LabelNode lHotLoop = new LabelNode();
        LabelNode lHotDone = new LabelNode();
        LabelNode lBufOk = new LabelNode();

        // ShaderResourceLayout layout = variant.layout;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER_VARIANT, "layout", "L" + SRL + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // if (this.oalgo$lastUboLayout == layout) goto lCacheValid;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "oalgo$lastUboLayout", "L" + SRL + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lCacheValid));

        // Rebuild cached UBO descriptor pairs once per layout
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRL, "descriptors", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lIterLoop);
        il.add(new FrameNode(Opcodes.F_FULL, fBuildIter.length, fBuildIter, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lIterDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SRL_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRL_DESC, "kind", "()L" + SRL_KIND + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SRL_KIND, "UNIFORM_BUFFER", "L" + SRL_KIND + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lIterLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRL_DESC, "name", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new LdcInsnNode("iris_FrameUniforms"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lIterLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new LdcInsnNode("iris_SodiumPushConstants"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotPush));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new JumpInsnNode(Opcodes.GOTO, lIterLoop));

        il.add(lNotPush);
        il.add(new FrameNode(Opcodes.F_FULL, fBuildD.length, fBuildD, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new LdcInsnNode("iris_"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotIrisPref));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveKey));

        il.add(lNotIrisPref);
        il.add(new FrameNode(Opcodes.F_FULL, fBuildD.length, fBuildD, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));

        il.add(lHaveKey);
        il.add(new FrameNode(Opcodes.F_FULL, fBuildD.length, fBuildD, 1, new Object[]{"java/lang/String"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lIterNext);
        il.add(new JumpInsnNode(Opcodes.GOTO, lIterLoop));

        il.add(lIterDone);
        il.add(new FrameNode(Opcodes.F_FULL, fBuildIter.length, fBuildIter, 0, new Object[]{}));
        // String[] pairs = tmp.toArray(new String[0]);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/String"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[Ljava/lang/String;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        // int count = pairs.length >>> 1;
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IUSHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        // HashMap map = new HashMap(Math.max(4, count * 2));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        // ArrayList[] lists = new ArrayList[count];
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/util/ArrayList"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));

        il.add(lAllocLoop);
        il.add(new FrameNode(Opcodes.F_FULL, fBuildArr.length, fBuildArr, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAllocDone));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new InsnNode(Opcodes.AASTORE));
        // map.put(pairs[i*2], list)
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAllocLoop));

        il.add(lAllocDone);
        il.add(new FrameNode(Opcodes.F_FULL, fBuildArr.length, fBuildArr, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "oalgo$uboPairs", "[Ljava/lang/String;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "oalgo$uboHasPush", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "oalgo$uboMap", "Ljava/util/HashMap;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "oalgo$uboLists", "[Ljava/util/ArrayList;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "oalgo$lastUboLayout", "L" + SRL + ";"));

        // Hot path:
        il.add(lCacheValid);
        il.add(new FrameNode(Opcodes.F_FULL, f4.length, f4, 0, new Object[]{}));
        // if (this.oalgo$uboHasPush && pushConstants == null) throw IllegalStateException(...)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "oalgo$uboHasPush", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckPushOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCheckPushOk));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Missing Sodium push constants for shader "));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "name", "Ljava/lang/String;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lCheckPushOk);
        il.add(new FrameNode(Opcodes.F_FULL, f4.length, f4, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "oalgo$uboPairs", "[Ljava/lang/String;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IUSHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "oalgo$uboMap", "Ljava/util/HashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "oalgo$uboLists", "[Ljava/util/ArrayList;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        il.add(lHotLoop);
        il.add(new FrameNode(Opcodes.F_FULL, fHot.length, fHot, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lHotDone));
        // Object buf = resources.get(pairs[i*2 + 1]);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, GPU_BUFFER_SLICE));
        il.add(new JumpInsnNode(Opcodes.IFNE, lBufOk));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Missing uniform buffer "));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode(" for shader "));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "name", "Ljava/lang/String;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));

        Object[] fHotBuf = new Object[]{EXTENDED_SHADER, EXTENDED_SHADER_VARIANT, "java/util/Map", "java/nio/ByteBuffer", SRL, "[Ljava/lang/String;", Opcodes.INTEGER, "java/util/HashMap", "[Ljava/util/ArrayList;", Opcodes.INTEGER, "java/lang/Object"};
        il.add(lBufOk);
        il.add(new FrameNode(Opcodes.F_FULL, fHotBuf.length, fHotBuf, 0, new Object[]{}));
        // lists[i].set(0, (GpuBufferSlice) buf);
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, GPU_BUFFER_SLICE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHotLoop));

        il.add(lHotDone);
        il.add(new FrameNode(Opcodes.F_FULL, fHot.length, fHot, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static void rewriteExtendedShaderApply(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lNotClosed = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNoPush = new LabelNode();
        LabelNode lRet = new LabelNode();

        // Locals:
        // 0=this, 1=IrisRenderPass, 2=IrisRenderPipeline, 3=Phase, 4=GpuFormat,
        // 5=Map resources, 6=ByteBuffer pushConstants, 7..8=long tick, 9..10=long frame,
        // 11=RenderPipeline vanilla, 12=Variant variant, 13=GraphicsPipeline pipeline, 14=Throwable ex
        Object[] fEntry = new Object[]{
                EXTENDED_SHADER,
                "net/irisshaders/iris/backend/IrisRenderPass",
                "net/irisshaders/iris/pipeline/IrisRenderPipeline",
                PHASE,
                GPU_FORMAT,
                "java/util/Map",
                "java/nio/ByteBuffer",
                Opcodes.LONG,
                Opcodes.LONG
        };
        Object[] fInTry = new Object[]{
                EXTENDED_SHADER,
                "net/irisshaders/iris/backend/IrisRenderPass",
                "net/irisshaders/iris/pipeline/IrisRenderPipeline",
                PHASE,
                GPU_FORMAT,
                "java/util/Map",
                "java/nio/ByteBuffer",
                Opcodes.LONG,
                Opcodes.LONG,
                RENDER_PIPELINE,
                EXTENDED_SHADER_VARIANT
        };
        Object[] fWithPipe = new Object[]{
                EXTENDED_SHADER,
                "net/irisshaders/iris/backend/IrisRenderPass",
                "net/irisshaders/iris/pipeline/IrisRenderPipeline",
                PHASE,
                GPU_FORMAT,
                "java/util/Map",
                "java/nio/ByteBuffer",
                Opcodes.LONG,
                Opcodes.LONG,
                RENDER_PIPELINE,
                EXTENDED_SHADER_VARIANT,
                GRAPHICS_PIPELINE
        };

        // if (this.closed) throw new IllegalStateException("Shader " + this.name + " is closed");
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "closed", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotClosed));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Shader "));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "name", "Ljava/lang/String;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode(" is closed"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lNotClosed);
        il.add(new FrameNode(Opcodes.F_FULL, fEntry.length, fEntry, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/pipeline/IrisRenderPipeline", "source", "()L" + RENDER_PIPELINE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "variants", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, EXTENDED_SHADER_VARIANT));
        il.add(new LdcInsnNode("world shader used in wrong phase"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "requireNonNull", "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, EXTENDED_SHADER_VARIANT));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "drawResources", "Ljava/util/Map;"));

        il.add(lTryStart);
        // GraphicsPipeline pipeline = oalgo$resolvePipeline(variant, vanilla, override, phase, depthFormat);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, EXTENDED_SHADER, "oalgo$resolvePipeline",
                "(L" + EXTENDED_SHADER_VARIANT + ";L" + RENDER_PIPELINE + ";Lnet/irisshaders/iris/pipeline/IrisRenderPipeline;L" + PHASE + ";L" + GPU_FORMAT + ";)L" + GRAPHICS_PIPELINE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));

        // CapturedRenderingState.INSTANCE.setCurrentAlphaTest(this.alpha.reference());
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/irisshaders/iris/uniforms/CapturedRenderingState", "INSTANCE", "Lnet/irisshaders/iris/uniforms/CapturedRenderingState;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER, "alpha", "Lnet/irisshaders/iris/gl/blending/AlphaTest;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/gl/blending/AlphaTest", "reference", "()F", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/uniforms/CapturedRenderingState", "setCurrentAlphaTest", "(F)V", false));

        // CapturedRenderingState.INSTANCE.setBlendMode(this.blend(vanilla));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/irisshaders/iris/uniforms/CapturedRenderingState", "INSTANCE", "Lnet/irisshaders/iris/uniforms/CapturedRenderingState;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, EXTENDED_SHADER, "blend", "(L" + RENDER_PIPELINE + ";)L" + BLEND_MODE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/uniforms/CapturedRenderingState", "setBlendMode", "(L" + BLEND_MODE + ";)V", false));

        // CommonUniforms.writeDrawUniforms(variant.uniforms);
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EXTENDED_SHADER_VARIANT, "uniforms", "Lnet/irisshaders/iris/uniforms/buffer/DrawUniforms;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/irisshaders/iris/uniforms/CommonUniforms", "writeDrawUniforms", "(Lnet/irisshaders/iris/uniforms/buffer/DrawUniforms;)V", false));

        // this.uniformBuffers = this.oalgo$bindUbos(variant, resources, pushConstants);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, EXTENDED_SHADER, "oalgo$bindUbos",
                "(L" + EXTENDED_SHADER_VARIANT + ";Ljava/util/Map;Ljava/nio/ByteBuffer;)Ljava/util/Map;", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "uniformBuffers", "Ljava/util/Map;"));

        // context.bindPipeline(pipeline);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/irisshaders/iris/backend/IrisRenderPass", "bindPipeline", "(L" + GRAPHICS_PIPELINE + ";)V", true));

        // if (pushConstants != null) context.pushConstants(pushConstants);
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNoPush));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/irisshaders/iris/backend/IrisRenderPass", "pushConstants", "(Ljava/nio/ByteBuffer;)V", true));

        il.add(lNoPush);
        il.add(new FrameNode(Opcodes.F_FULL, fWithPipe.length, fWithPipe, 0, new Object[]{}));
        il.add(lTryEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Map", "of", "()Ljava/util/Map;", true));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "drawResources", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Map", "of", "()Ljava/util/Map;", true));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "uniformBuffers", "Ljava/util/Map;"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, fInTry.length, fInTry, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Map", "of", "()Ljava/util/Map;", true));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "drawResources", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Map", "of", "()Ljava/util/Map;", true));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, EXTENDED_SHADER, "uniformBuffers", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, fInTry.length, fInTry, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
    }

    // =========================================================================
    // 4. IRIS: VulkanPackResources.resolve(ProgramSamplers) — zero-lambda loop
    // =========================================================================
    static boolean patchVulkanPackResources(ClassNode cn) {
        if (hasField(cn, "oalgo$opt9ResolveNoLambda")) {
            return false;
        }
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$opt9ResolveNoLambda", "Z", null, 1));

        MethodNode mn = findMethod(cn, "resolve", "(Lnet/irisshaders/iris/samplers/ProgramSamplers;)Ljava/util/Map;");
        requireMethod(mn, VPR + ".resolve(ProgramSamplers)");

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lTexel = new LabelNode();
        LabelNode lPutEntry = new LabelNode();
        LabelNode lDone = new LabelNode();

        // Locals: 0=this, 1=ProgramSamplers, 2=LinkedHashMap out, 3=Iterator it,
        // 4=SamplerBinding b, 5=PackSamplers$Reference ref, 6=SamplerHeapLayout$Slot slot
        Object[] fLoop = new Object[]{
                VPR,
                "net/irisshaders/iris/samplers/ProgramSamplers",
                "java/util/LinkedHashMap",
                "java/util/Iterator"
        };
        Object[] fSlot = new Object[]{
                VPR,
                "net/irisshaders/iris/samplers/ProgramSamplers",
                "java/util/LinkedHashMap",
                "java/util/Iterator",
                "net/irisshaders/iris/samplers/ProgramSamplers$SamplerBinding",
                "net/irisshaders/iris/samplers/PackSamplers$Reference",
                "net/irisshaders/iris/samplers/SamplerHeapLayout$Slot"
        };

        // this.getSamplerHeap();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VPR, "getSamplerHeap", "()Lnet/irisshaders/iris/vulkan/VulkanSamplerHeap;", false));
        il.add(new InsnNode(Opcodes.POP));

        // LinkedHashMap out = new LinkedHashMap();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // Iterator it = program.getSamplers().values().iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/samplers/ProgramSamplers", "getSamplers", "()Ljava/util/Map;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/irisshaders/iris/samplers/ProgramSamplers$SamplerBinding"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/samplers/ProgramSamplers$SamplerBinding", "reference", "()Lnet/irisshaders/iris/samplers/PackSamplers$Reference;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VPR, "pack", "Lnet/irisshaders/iris/samplers/PackSamplers;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/samplers/PackSamplers", "getSlot", "(Lnet/irisshaders/iris/samplers/PackSamplers$Reference;)Lnet/irisshaders/iris/samplers/SamplerHeapLayout$Slot;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // if (out.containsKey(slot)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashMap", "containsKey", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

        // Compute entry directly (no lambda allocation!)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/samplers/ProgramSamplers$SamplerBinding", "texture", "()L" + TEX_BINDING + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lTexel));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/samplers/ProgramSamplers$SamplerBinding", "texture", "()L" + TEX_BINDING + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/samplers/PackSamplers$Reference", "type", "()Lnet/irisshaders/iris/samplers/SamplerHeapLayout$Type;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TEX_BINDING, "resolve", "(Lnet/irisshaders/iris/samplers/SamplerHeapLayout$Type;)Lnet/irisshaders/iris/gl/sampler/SamplerHolder$TextureBinding$Resolved;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VPR, "resolve", "(Lnet/irisshaders/iris/gl/sampler/SamplerHolder$TextureBinding$Resolved;)L" + VSH_IS + ";", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lPutEntry));

        il.add(lTexel);
        il.add(new FrameNode(Opcodes.F_FULL, fSlot.length, fSlot, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/irisshaders/iris/vulkan/VulkanSamplerHeap$TexelBuffer"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/samplers/ProgramSamplers$SamplerBinding", "texelBuffer", "()Ljava/util/function/LongSupplier;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/LongSupplier", "getAsLong", "()J", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/irisshaders/iris/vulkan/VulkanSamplerHeap$TexelBuffer", "<init>", "(J)V", false));

        il.add(lPutEntry);
        il.add(new FrameNode(Opcodes.F_FULL, fSlot.length, fSlot, 1, new Object[]{VSH_ENTRY}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // =========================================================================
    // 5. IRIS: SamplerHolder$TextureBinding.resolve — reuse GlSampler$Description
    // =========================================================================
    static boolean patchTextureBinding(ClassNode cn) {
        String helperDesc = "(L" + GL_SAMPLER_DESC + ";Z)L" + GL_SAMPLER_DESC + ";";
        if (hasMethod(cn, "oalgo$withHardwareShadow", helperDesc)) {
            return false;
        }

        MethodNode resolve = findMethod(cn, "resolve",
                "(Lnet/irisshaders/iris/samplers/SamplerHeapLayout$Type;)Lnet/irisshaders/iris/gl/sampler/SamplerHolder$TextureBinding$Resolved;");
        requireMethod(resolve, TEX_BINDING + ".resolve");

        // Locate: NEW GlSampler$Description ... INVOKESPECIAL GlSampler$Description.<init>(ZZZZZ)V ; ASTORE 4
        TypeInsnNode newDesc = null;
        MethodInsnNode initDesc = null;
        for (AbstractInsnNode insn = resolve.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals(GL_SAMPLER_DESC)) {
                newDesc = t;
            } else if (newDesc != null && insn instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKESPECIAL
                    && m.owner.equals(GL_SAMPLER_DESC)
                    && m.name.equals("<init>")
                    && m.desc.equals("(ZZZZZ)V")) {
                initDesc = m;
                break;
            }
        }
        if (newDesc == null || initDesc == null) {
            throw new IllegalStateException("Could not find GlSampler$Description allocation in TextureBinding.resolve");
        }

        // Replace [newDesc .. initDesc] with: ALOAD 3; ILOAD 2; INVOKESTATIC oalgo$withHardwareShadow
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new VarInsnNode(Opcodes.ILOAD, 2));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TEX_BINDING, "oalgo$withHardwareShadow", helperDesc, false));
        resolve.instructions.insertBefore(newDesc, call);
        AbstractInsnNode cur = newDesc;
        while (true) {
            AbstractInsnNode next = cur.getNext();
            resolve.instructions.remove(cur);
            if (cur == initDesc) break;
            cur = next;
        }

        // Build oalgo$withHardwareShadow(GlSampler$Description desc, boolean shadow)
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$withHardwareShadow", helperDesc, null, null);
        InsnList il = helper.instructions;
        LabelNode lAlloc = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GL_SAMPLER_DESC, "hardwareShadow", "()Z", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lAlloc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lAlloc);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{GL_SAMPLER_DESC, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, GL_SAMPLER_DESC));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GL_SAMPLER_DESC, "linear", "()Z", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GL_SAMPLER_DESC, "linearMips", "()Z", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GL_SAMPLER_DESC, "mipmapped", "()Z", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GL_SAMPLER_DESC, "clamp", "()Z", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, GL_SAMPLER_DESC, "<init>", "(ZZZZZ)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        return true;
    }

    // =========================================================================
    // 6. IRIS: VulkanSamplerHeap$Frame.{writeImage, writeSampler} — zero-alloc hit
    // =========================================================================
    static boolean patchVulkanSamplerHeapFrame(ClassNode cn) {
        if (hasField(cn, "oalgo$opt9ZeroAllocWrites")) {
            return false;
        }
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$opt9ZeroAllocWrites", "Z", null, 1));

        MethodNode writeImg = findMethod(cn, "writeImage", "(IL" + VSH_IS + ";)V");
        requireMethod(writeImg, VSH_FRAME + ".writeImage");
        rewriteFrameWriteImage(writeImg);

        MethodNode writeSamp = findMethod(cn, "writeSampler", "(IJ)V");
        requireMethod(writeSamp, VSH_FRAME + ".writeSampler");
        rewriteFrameWriteSampler(writeSamp);

        return true;
    }

    static void rewriteFrameWriteImage(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;

        // Locals: 0=this, 1=index, 2=ImageSampler, 3..4=long key, 5..6=long view, 7=int layout, 8=DescriptorWrite prev
        LabelNode lDiff = new LabelNode();
        LabelNode lDoneHit = new LabelNode();

        // long key = (1L << 32) | Integer.toUnsignedLong(index);
        il.add(new LdcInsnNode(1L << 32));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "toUnsignedLong", "(I)J", false));
        il.add(new InsnNode(Opcodes.LOR));
        il.add(new VarInsnNode(Opcodes.LSTORE, 3));

        // long view = image.imageView(); int layout = image.imageLayout();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VSH_IS, "imageView", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VSH_IS, "imageLayout", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        // DescriptorWrite prev = this.written.get(key);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VSH_FRAME, "written", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "get", "(J)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, VSH_DW));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // Match exact DescriptorWrite(index, binding=1, type=2, view, sampler=0L, layout, buffer=null)
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDiff));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VSH_DW, "view", "()J", false));
        il.add(new VarInsnNode(Opcodes.LLOAD, 5));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDiff));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VSH_DW, "layout", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lDiff));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VSH_DW, "type", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lDiff));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VSH_DW, "sampler", "()J", false));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDiff));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VSH_DW, "buffer", "()L" + GPU_BUFFER_SLICE + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lDiff));

        // Exact hit: remove from pending if non-empty, return without allocation!
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VSH_FRAME, "pending", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDoneHit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VSH_FRAME, "pending", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "remove", "(J)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        Object[] f8 = new Object[]{VSH_FRAME, Opcodes.INTEGER, VSH_IS, Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, VSH_DW};
        il.add(lDoneHit);
        il.add(new FrameNode(Opcodes.F_FULL, f8.length, f8, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        // Miss: allocate DescriptorWrite and put directly in pending
        il.add(lDiff);
        il.add(new FrameNode(Opcodes.F_FULL, f8.length, f8, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VSH_FRAME, "pending", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, VSH_DW));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new VarInsnNode(Opcodes.LLOAD, 5));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VSH_DW, "<init>", "(IIIJJIL" + GPU_BUFFER_SLICE + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "put", "(JLjava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    static void rewriteFrameWriteSampler(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;

        // Locals: 0=this, 1=index, 2..3=long sampler, 4..5=long key, 6=DescriptorWrite prev
        LabelNode lDiff = new LabelNode();
        LabelNode lDoneHit = new LabelNode();

        // long key = Integer.toUnsignedLong(index); (binding == 0)
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "toUnsignedLong", "(I)J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VSH_FRAME, "written", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "get", "(J)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, VSH_DW));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // Match exact DescriptorWrite(index, binding=0, type=0, view=0L, sampler, layout=0, buffer=null)
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDiff));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VSH_DW, "sampler", "()J", false));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDiff));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VSH_DW, "type", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDiff));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VSH_DW, "view", "()J", false));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDiff));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VSH_DW, "layout", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDiff));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VSH_DW, "buffer", "()L" + GPU_BUFFER_SLICE + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lDiff));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VSH_FRAME, "pending", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDoneHit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VSH_FRAME, "pending", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "remove", "(J)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        Object[] f6 = new Object[]{VSH_FRAME, Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG, VSH_DW};
        il.add(lDoneHit);
        il.add(new FrameNode(Opcodes.F_FULL, f6.length, f6, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lDiff);
        il.add(new FrameNode(Opcodes.F_FULL, f6.length, f6, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VSH_FRAME, "pending", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 4));
        il.add(new TypeInsnNode(Opcodes.NEW, VSH_DW));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VSH_DW, "<init>", "(IIIJJIL" + GPU_BUFFER_SLICE + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "put", "(JLjava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // =========================================================================
    // 7. IRIS: VulkanRenderPassCache — hit-before-lambda + reuse renderPass in begin
    // =========================================================================
    static boolean patchVulkanRenderPassCache(ClassNode cn) {
        if (hasField(cn, "oalgo$opt9RpcFastPath")) {
            return false;
        }
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$opt9RpcFastPath", "Z", null, 1));

        // 7a. get([II[III)J: check renderPasses.getOrDefault(key, 0L) before computeLongIfAbsent
        MethodNode getM = findMethod(cn, "get", "([II[III)J");
        requireMethod(getM, VRPC + ".get(5)");
        MethodInsnNode computeLong = null;
        for (AbstractInsnNode insn = getM.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m && m.name.equals("computeLongIfAbsent")) {
                computeLong = m;
                break;
            }
        }
        if (computeLong == null) {
            throw new IllegalStateException("Missing computeLongIfAbsent in VulkanRenderPassCache.get");
        }
        // Insert right before `aload_0; getfield renderPasses; aload 7; ... computeLongIfAbsent`
        // Find `astore 7` preceding computeLong
        VarInsnNode astore7 = null;
        for (AbstractInsnNode insn = computeLong; insn != null; insn = insn.getPrevious()) {
            if (insn instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 7) {
                astore7 = v;
                break;
            }
        }
        if (astore7 == null) {
            throw new IllegalStateException("Missing astore 7 in VulkanRenderPassCache.get");
        }
        // Note: check the FrameNode immediately after `astore 6` in framebuffer() / `astore 7` in get():
        // Neither get() nor framebuffer() has ANY FrameNode after astore 7 / astore 6! (verified in javap)
        LabelNode lGetMiss = new LabelNode();
        InsnList getFast = new InsnList();
        getFast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getFast.add(new FieldInsnNode(Opcodes.GETFIELD, VRPC, "renderPasses", "Lit/unimi/dsi/fastutil/objects/Object2LongMap;"));
        getFast.add(new VarInsnNode(Opcodes.ALOAD, 7));
        getFast.add(new InsnNode(Opcodes.LCONST_0));
        getFast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Object2LongMap", "getOrDefault", "(Ljava/lang/Object;J)J", true));
        getFast.add(new InsnNode(Opcodes.DUP2));
        getFast.add(new InsnNode(Opcodes.LCONST_0));
        getFast.add(new InsnNode(Opcodes.LCMP));
        getFast.add(new JumpInsnNode(Opcodes.IFEQ, lGetMiss));
        getFast.add(new InsnNode(Opcodes.LRETURN));
        getFast.add(lGetMiss);
        getFast.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
                VRPC, "[I", Opcodes.INTEGER, "[I", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/ArrayList", VRPC_KEY
        }, 1, new Object[]{Opcodes.LONG}));
        getFast.add(new InsnNode(Opcodes.POP2));
        getM.instructions.insert(astore7, getFast);

        // 7b. framebuffer(J[JII)J: check framebuffers.getOrDefault(key, 0L) before computeIfAbsent
        MethodNode fbM = findMethod(cn, "framebuffer", "(J[JII)J");
        requireMethod(fbM, VRPC + ".framebuffer");
        VarInsnNode astore6 = null;
        for (AbstractInsnNode insn = fbM.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 6) {
                astore6 = v;
                break;
            }
        }
        if (astore6 == null) {
            throw new IllegalStateException("Missing astore 6 in VulkanRenderPassCache.framebuffer");
        }
        LabelNode lFbMiss = new LabelNode();
        InsnList fbFast = new InsnList();
        fbFast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fbFast.add(new FieldInsnNode(Opcodes.GETFIELD, VRPC, "framebuffers", "Lit/unimi/dsi/fastutil/objects/Object2LongMap;"));
        fbFast.add(new VarInsnNode(Opcodes.ALOAD, 6));
        fbFast.add(new InsnNode(Opcodes.LCONST_0));
        fbFast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Object2LongMap", "getOrDefault", "(Ljava/lang/Object;J)J", true));
        fbFast.add(new InsnNode(Opcodes.DUP2));
        fbFast.add(new InsnNode(Opcodes.LCONST_0));
        fbFast.add(new InsnNode(Opcodes.LCMP));
        fbFast.add(new JumpInsnNode(Opcodes.IFEQ, lFbMiss));
        fbFast.add(new InsnNode(Opcodes.LRETURN));
        fbFast.add(lFbMiss);
        fbFast.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
                VRPC, Opcodes.LONG, "[J", Opcodes.INTEGER, Opcodes.INTEGER, VRPC_FBKEY
        }, 1, new Object[]{Opcodes.LONG}));
        fbFast.add(new InsnNode(Opcodes.POP2));
        fbM.instructions.insert(astore6, fbFast);

        // 7c. begin(VkCommandBuffer, MemoryStack, RenderPassDescriptor):
        // Add helper oalgo$compatPass(long pass, int[] formats, int depthFmt, int[] loadOps, int depthLoadOp)
        // that returns `pass` directly if depthLoadOp == 0 && all loadOps[i] == 0, else this.get(formats, depthFmt)
        String compatDesc = "(J[II[II)J";
        MethodNode compat = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$compatPass", compatDesc, null, null);
        InsnList cil = compat.instructions;
        LabelNode lNeedGet = new LabelNode();
        LabelNode lLoop = new LabelNode();
        Object[] fc = new Object[]{VRPC, Opcodes.LONG, "[I", Opcodes.INTEGER, "[I", Opcodes.INTEGER};
        Object[] fcLoop = new Object[]{VRPC, Opcodes.LONG, "[I", Opcodes.INTEGER, "[I", Opcodes.INTEGER, Opcodes.INTEGER};
        cil.add(new VarInsnNode(Opcodes.ILOAD, 6)); // depthLoadOp
        cil.add(new JumpInsnNode(Opcodes.IFNE, lNeedGet));
        cil.add(new InsnNode(Opcodes.ICONST_0));
        cil.add(new VarInsnNode(Opcodes.ISTORE, 7));
        cil.add(lLoop);
        cil.add(new FrameNode(Opcodes.F_FULL, fcLoop.length, fcLoop, 0, new Object[]{}));
        cil.add(new VarInsnNode(Opcodes.ILOAD, 7));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cil.add(new InsnNode(Opcodes.ARRAYLENGTH));
        LabelNode lReuse = new LabelNode();
        cil.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lReuse));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cil.add(new VarInsnNode(Opcodes.ILOAD, 7));
        cil.add(new InsnNode(Opcodes.IALOAD));
        cil.add(new JumpInsnNode(Opcodes.IFNE, lNeedGet));
        cil.add(new IincInsnNode(7, 1));
        cil.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        cil.add(lReuse);
        cil.add(new FrameNode(Opcodes.F_FULL, fcLoop.length, fcLoop, 0, new Object[]{}));
        cil.add(new VarInsnNode(Opcodes.LLOAD, 1));
        cil.add(new InsnNode(Opcodes.LRETURN));

        cil.add(lNeedGet);
        cil.add(new FrameNode(Opcodes.F_FULL, fc.length, fc, 0, new Object[]{}));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cil.add(new VarInsnNode(Opcodes.ILOAD, 4));
        cil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VRPC, "get", "([II)J", false));
        cil.add(new InsnNode(Opcodes.LRETURN));
        cn.methods.add(compat);

        // Wire into begin(VkCommandBuffer, MemoryStack, RenderPassDescriptor)
        MethodNode beginM = findMethod(cn, "begin",
                "(Lorg/lwjgl/vulkan/VkCommandBuffer;Lorg/lwjgl/system/MemoryStack;Lcom/mojang/renderpearl/api/commands/RenderPassDescriptor;)V");
        requireMethod(beginM, VRPC + ".begin(3)");
        MethodInsnNode secondGet = null;
        for (AbstractInsnNode insn = beginM.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m && m.owner.equals(VRPC) && m.name.equals("get") && m.desc.equals("([II)J")) {
                secondGet = m;
                break;
            }
        }
        if (secondGet == null) {
            throw new IllegalStateException("Missing get([II)J in VulkanRenderPassCache.begin(3)");
        }
        // Right before `aload_0; aload 7; iload 13; invokevirtual get([II)J`, top of stack is `long rp` (from get([II[III)J).
        // Replace `aload_0; aload 7; iload 13; invokevirtual get([II)J` with:
        //   dup2; lstore 15; aload_0; lload 15; aload 7; iload 13; aload 8; iload 14; invokespecial oalgo$compatPass(J[II[II)J
        AbstractInsnNode iload13 = prevReal(secondGet);
        AbstractInsnNode aload7 = prevReal(iload13);
        AbstractInsnNode aload0 = prevReal(aload7);
        if (!(aload0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                && aload7 instanceof VarInsnNode v7 && v7.getOpcode() == Opcodes.ALOAD && v7.var == 7
                && iload13 instanceof VarInsnNode v13 && v13.getOpcode() == Opcodes.ILOAD && v13.var == 13)) {
            throw new IllegalStateException("Unexpected instruction sequence before get([II)J in VulkanRenderPassCache.begin(3)");
        }
        InsnList repl = new InsnList();
        repl.add(new InsnNode(Opcodes.DUP2));
        repl.add(new VarInsnNode(Opcodes.LSTORE, 17));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new VarInsnNode(Opcodes.LLOAD, 17));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 13));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 14));
        repl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VRPC, "oalgo$compatPass", compatDesc, false));
        beginM.instructions.insertBefore(aload0, repl);
        beginM.instructions.remove(aload0);
        beginM.instructions.remove(aload7);
        beginM.instructions.remove(iload13);
        beginM.instructions.remove(secondGet);

        return true;
    }

    // =========================================================================
    // 8. IRIS: AtlasPBRLoader.createPBRSprite — O(1) listResources index cache
    //    (Leaves load() 100% untouched for Fusion AtlasPBRLoaderMixinIris!)
    // =========================================================================
    static boolean patchAtlasPBRLoader(ClassNode cn) {
        String checkDesc = "(L" + RESOURCE_MANAGER + ";L" + IDENTIFIER + ";)Z";
        if (hasMethod(cn, "oalgo$hasPbrTexture", checkDesc)) {
            return false;
        }

        // Static atomic 2-element cache holder [WeakReference<ResourceManager>, Set<Identifier>]
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "oalgo$pbrIndexCache", "[Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$pbrIndexLock", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$pbrSelector", "L" + RM_SELECTOR + ";", null, null));

        // Add static selector lambda target: private static boolean oalgo$isPbrPath(Identifier id)
        MethodNode isPbr = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$isPbrPath", "(L" + IDENTIFIER + ";)Z", null, null);
        InsnList pil = isPbr.instructions;
        LabelNode lTrue = new LabelNode();
        pil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getPath", "()Ljava/lang/String;", false));
        pil.add(new VarInsnNode(Opcodes.ASTORE, 1));
        pil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pil.add(new LdcInsnNode("_n.png"));
        pil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        pil.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
        pil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pil.add(new LdcInsnNode("_s.png"));
        pil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        pil.add(new InsnNode(Opcodes.IRETURN));
        pil.add(lTrue);
        pil.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{IDENTIFIER, "java/lang/String"}, 0, new Object[]{}));
        pil.add(new InsnNode(Opcodes.ICONST_1));
        pil.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(isPbr);

        // Initialize lock + selector in <clinit>
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        requireMethod(clinit, ATLAS_PBR + ".<clinit>");
        Handle bsm = new Handle(
                Opcodes.H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                false);
        Handle impl = new Handle(Opcodes.H_INVOKESTATIC, ATLAS_PBR, "oalgo$isPbrPath", "(L" + IDENTIFIER + ";)Z", false);
        InsnList cinit = new InsnList();
        cinit.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Object"));
        cinit.add(new InsnNode(Opcodes.DUP));
        cinit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        cinit.add(new FieldInsnNode(Opcodes.PUTSTATIC, ATLAS_PBR, "oalgo$pbrIndexLock", "Ljava/lang/Object;"));
        cinit.add(new InvokeDynamicInsnNode(
                "isIncluded",
                "()L" + RM_SELECTOR + ";",
                bsm,
                Type.getMethodType("(L" + IDENTIFIER + ";)Z"),
                impl,
                Type.getMethodType("(L" + IDENTIFIER + ";)Z")));
        cinit.add(new FieldInsnNode(Opcodes.PUTSTATIC, ATLAS_PBR, "oalgo$pbrSelector", "L" + RM_SELECTOR + ";"));
        clinit.instructions.insert(cinit);

        // Add private static boolean oalgo$hasPbrTexture(ResourceManager rm, Identifier pbrLoc)
        cn.methods.add(buildAtlasPbrHasTexture(checkDesc));

        // Inject guard in createPBRSprite right before `aload_2; aload 9; invokeinterface ResourceManager.getResource`
        MethodNode create = findMethod(cn, "createPBRSprite",
                "(Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;L" + RESOURCE_MANAGER + ";Lnet/minecraft/client/renderer/texture/TextureAtlas;IIILnet/irisshaders/iris/pbr/texture/PBRType;)Lnet/irisshaders/iris/pbr/loader/AtlasPBRLoader$PBRTextureAtlasSprite;");
        requireMethod(create, ATLAS_PBR + ".createPBRSprite");

        MethodInsnNode getRes = null;
        for (AbstractInsnNode insn = create.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKEINTERFACE
                    && m.owner.equals(RESOURCE_MANAGER)
                    && m.name.equals("getResource")) {
                getRes = m;
                break;
            }
        }
        if (getRes == null) {
            throw new IllegalStateException("Could not find ResourceManager.getResource in AtlasPBRLoader.createPBRSprite");
        }
        // At getRes, locals[8]=Identifier, locals[9]=Identifier, and the next frame in createPBRSprite
        // is `append_frame(@39, Identifier, Identifier, Optional)` relative to the method entry (8 locals)!
        // Converting that first FrameNode after `getRes` from F_APPEND(3) to F_FULL (11 locals) or
        // simply replacing `ResourceManager.getResource(pbrLoc)` with `oalgo$getPbrResource(rm, pbrLoc)`
        // avoids adding ANY branch or FrameNode inside createPBRSprite at all!
        MethodInsnNode callHelper = new MethodInsnNode(
                Opcodes.INVOKESTATIC, ATLAS_PBR, "oalgo$getPbrResource",
                "(L" + RESOURCE_MANAGER + ";L" + IDENTIFIER + ";)Ljava/util/Optional;", false);
        create.instructions.set(getRes, callHelper);

        // Add oalgo$getPbrResource(ResourceManager rm, Identifier pbrLoc) -> Optional
        MethodNode getHelper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$getPbrResource", "(L" + RESOURCE_MANAGER + ";L" + IDENTIFIER + ";)Ljava/util/Optional;", null, null);
        InsnList gil = getHelper.instructions;
        LabelNode lLookup = new LabelNode();
        gil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ATLAS_PBR, "oalgo$hasPbrTexture", checkDesc, false));
        gil.add(new JumpInsnNode(Opcodes.IFNE, lLookup));
        gil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        gil.add(new InsnNode(Opcodes.ARETURN));
        gil.add(lLookup);
        gil.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{RESOURCE_MANAGER, IDENTIFIER}, 0, new Object[]{}));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RESOURCE_MANAGER, "getResource", "(L" + IDENTIFIER + ";)Ljava/util/Optional;", true));
        gil.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getHelper);

        return true;
    }

    static MethodNode buildAtlasPbrHasTexture(String desc) {
        // private static boolean oalgo$hasPbrTexture(ResourceManager rm, Identifier pbrLoc)
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$hasPbrTexture", desc, null, null);
        InsnList il = mn.instructions;

        // Locals: 0=rm, 1=pbrLoc, 2=String path, 3=Object[] pair, 4=Set set, 5=Object lock, 6=Throwable
        LabelNode lReturnTrue = new LabelNode();
        LabelNode lCheckCache = new LabelNode();
        LabelNode lSlow = new LabelNode();
        LabelNode lSyncTryStart = new LabelNode();
        LabelNode lSyncTryEnd = new LabelNode();
        LabelNode lSyncCatch = new LabelNode();
        LabelNode lSyncDone = new LabelNode();
        LabelNode lBuild = new LabelNode();
        LabelNode lCheckSet = new LabelNode();
        LabelNode lListCatch = new LabelNode();
        LabelNode lListTryStart = new LabelNode();
        LabelNode lListTryEnd = new LabelNode();

        Object[] f2 = new Object[]{RESOURCE_MANAGER, IDENTIFIER, "java/lang/String"};
        Object[] f3 = new Object[]{RESOURCE_MANAGER, IDENTIFIER, "java/lang/String", "[Ljava/lang/Object;"};
        Object[] f4 = new Object[]{RESOURCE_MANAGER, IDENTIFIER, "java/lang/String", "[Ljava/lang/Object;", "java/util/Set"};
        Object[] fSync = new Object[]{RESOURCE_MANAGER, IDENTIFIER, "java/lang/String", "[Ljava/lang/Object;", "java/util/Set", "java/lang/Object"};

        // if (rm == null || pbrLoc == null) return true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnTrue));

        // String path = pbrLoc.getPath(); if (!path.startsWith("textures/")) return true; (preserves optifine/cit/ etc.)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getPath", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("textures/"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCheckCache));

        il.add(lReturnTrue);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{RESOURCE_MANAGER, IDENTIFIER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Fast lock-free volatile read of Object[2] = {WeakReference<ResourceManager>, Set<Identifier>}
        il.add(lCheckCache);
        il.add(new FrameNode(Opcodes.F_FULL, f2.length, f2, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ATLAS_PBR, "oalgo$pbrIndexCache", "[Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSlow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/ref/WeakReference"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lSlow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCheckSet));

        // Synchronized double-checked build
        il.add(lSlow);
        il.add(new FrameNode(Opcodes.F_FULL, f3.length, f3, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ATLAS_PBR, "oalgo$pbrIndexLock", "Ljava/lang/Object;"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new InsnNode(Opcodes.MONITORENTER));

        il.add(lSyncTryStart);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ATLAS_PBR, "oalgo$pbrIndexCache", "[Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lBuild));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/ref/WeakReference"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lBuild));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSyncDone));

        il.add(lBuild);
        il.add(new FrameNode(Opcodes.F_FULL, fSync.length, fSync, 0, new Object[]{}));
        il.add(lListTryStart);
        // Set set = Set.copyOf(rm.listResources("textures", oalgo$pbrSelector).keySet());
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new LdcInsnNode("textures"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ATLAS_PBR, "oalgo$pbrSelector", "L" + RM_SELECTOR + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RESOURCE_MANAGER, "listResources", "(Ljava/lang/String;L" + RM_SELECTOR + ";)Ljava/util/Map;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "copyOf", "(Ljava/util/Collection;)Ljava/util/Set;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(lListTryEnd);
        // Publish new Object[]{new WeakReference(rm), set}
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/WeakReference"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, ATLAS_PBR, "oalgo$pbrIndexCache", "[Ljava/lang/Object;"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSyncDone));

        // If a custom/mock ResourceManager throws from listResources, fail open (set = null -> return true)
        il.add(lListCatch);
        il.add(new FrameNode(Opcodes.F_FULL, fSync.length, fSync, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lSyncDone);
        il.add(new FrameNode(Opcodes.F_FULL, fSync.length, fSync, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(lSyncTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lCheckSet));

        il.add(lSyncCatch);
        il.add(new FrameNode(Opcodes.F_FULL, fSync.length, fSync, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lCheckSet);
        il.add(new FrameNode(Opcodes.F_FULL, f4.length, f4, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lListTryStart, lListTryEnd, lListCatch, "java/lang/Throwable"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lSyncTryStart, lSyncTryEnd, lSyncCatch, null));
        return mn;
    }

    // =========================================================================
    // 9. VEIL (nested in Sable): NativePipelineBridge
    //    - Allow untextured BASIC/LINES & blended BLOCK SHADOW_TRANSLUCENT in registerWithIris
    //    - Wire registerWithIris into compileVariant & prepareDirectDefinition
    //    - Lock-free volatile fast-paths (oalgo$boundCount, oalgo$hasCompiled) in beforeDraw & bind
    // =========================================================================
    static boolean patchNativePipelineBridge(ClassNode cn) {
        String untexDesc = "(L" + RENDER_PIPELINE + ";)Z";
        boolean basePatched = hasField(cn, "oalgo$opt9NpbPatched");
        boolean hasSkipHelper = hasMethod(cn, "oalgo$shouldSkipIrisRegistration", untexDesc);
        if (basePatched && hasSkipHelper) {
            return false;
        }
        MethodNode reg = findMethod(cn, "registerWithIris", "(L" + RENDER_PIPELINE + ";)V");
        requireMethod(reg, NPB + ".registerWithIris");

        if (!hasSkipHelper) {
            if (!hasMethod(cn, "oalgo$isCustomNonIrisPipeline", untexDesc)) {
                cn.methods.add(buildIsCustomNonIrisPipeline(untexDesc));
            }
            cn.methods.add(buildNpbShouldSkipIrisRegistration(untexDesc));
            // Replace leading `GETSTATIC irisAbsent` in registerWithIris with `ALOAD 0; INVOKESTATIC oalgo$shouldSkipIrisRegistration`
            // — ZERO branches/FrameNodes added inside registerWithIris!
            FieldInsnNode irisAbsentGet = null;
            for (AbstractInsnNode insn = reg.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC
                        && f.owner.equals(NPB) && f.name.equals("irisAbsent")) {
                    irisAbsentGet = f;
                    break;
                }
            }
            if (irisAbsentGet == null) {
                throw new IllegalStateException("Could not find GETSTATIC irisAbsent in NativePipelineBridge.registerWithIris");
            }
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NPB, "oalgo$shouldSkipIrisRegistration", untexDesc, false));
            reg.instructions.insertBefore(irisAbsentGet, repl);
            reg.instructions.remove(irisAbsentGet);
        }

        if (basePatched) {
            return true;
        }

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$opt9NpbPatched", "Z", null, 1));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "oalgo$boundCount", "I", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "oalgo$hasCompiled", "Z", null, null));

        // 9a. Add helpers oalgo$isUntexturedIrisEligible & oalgo$resolveShadowName
        cn.methods.add(buildNpbUntexturedEligible(untexDesc));
        cn.methods.add(buildNpbResolveShadowName());

        // 9b. Patch registerWithIris:
        //   (1) At `iload_3; ifne ...; return`: if !hasMainSampler && !oalgo$isUntexturedIrisEligible(rp) return;
        //   (2) For BLOCK blended with valid depth-testing: register SHADOW_TRANSLUCENT as shadowName!
        patchNpbRegisterWithIris(reg, untexDesc);

        // 9c. Wire oalgo$registerActualWithIris into prepareDirectDefinition and compileVariant
        String regActualDesc = "(L" + RENDER_PIPELINE + ";L" + RENDER_PIPELINE + ";)L" + RENDER_PIPELINE + ";";
        if (!hasMethod(cn, "oalgo$registerActualWithIris", regActualDesc)) {
            throw new IllegalStateException("Expected Wave-1 JAR-2 helper oalgo$registerActualWithIris in NativePipelineBridge");
        }
        MethodNode prepDirect = findMethod(cn, "prepareDirectDefinition",
                "(L" + RENDER_PIPELINE + ";Lcom/mojang/blaze3d/pipeline/ShaderSource;)L" + RENDER_PIPELINE + ";");
        requireMethod(prepDirect, NPB + ".prepareDirectDefinition");
        for (AbstractInsnNode insn = prepDirect.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m && m.owner.equals(NPB) && m.name.equals("generatedBindings")) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NPB, "oalgo$registerActualWithIris", regActualDesc, false));
                prepDirect.instructions.insert(m, call);
                break;
            }
        }

        MethodNode compVar = findMethod(cn, "compileVariant",
                "(Lcom/mojang/renderpearl/api/device/GpuDevice;L" + COMPILED_RP + ";L" + RENDER_PIPELINE + ";ILjava/util/List;Ljava/util/concurrent/Executor;Ljava/util/function/UnaryOperator;Lcom/mojang/renderpearl/api/pipeline/RenderPassLayout$Subpass;)Ljava/util/concurrent/CompletableFuture;");
        requireMethod(compVar, NPB + ".compileVariant(8)");
        boolean wiredCompVar = false;
        for (AbstractInsnNode insn = compVar.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m && m.owner.equals(NPB) && m.name.equals("generatedBindings")) {
                InsnList call = new InsnList();
                call.add(new InsnNode(Opcodes.DUP));
                call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NPB, "registerWithIris", "(L" + RENDER_PIPELINE + ";)V", false));
                compVar.instructions.insert(m, call);
                wiredCompVar = true;
                break;
            }
        }
        if (!wiredCompVar) {
            throw new IllegalStateException("Could not find generatedBindings in NativePipelineBridge.compileVariant");
        }

        // 9d. Maintain oalgo$hasCompiled = true whenever COMPILED.put(...) runs
        int compiledPutSites = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("directCompiled") || mn.name.equals("lambda$compile$11") || mn.name.equals("lambda$compileVariant$4")) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC
                            && f.owner.equals(NPB) && f.name.equals("COMPILED")) {
                        // Find next Map.put
                        for (AbstractInsnNode cur = f.getNext(); cur != null; cur = cur.getNext()) {
                            if (cur instanceof MethodInsnNode m && m.name.equals("put")) {
                                InsnList setTrue = new InsnList();
                                setTrue.add(new InsnNode(Opcodes.ICONST_1));
                                setTrue.add(new FieldInsnNode(Opcodes.PUTSTATIC, NPB, "oalgo$hasCompiled", "Z"));
                                mn.instructions.insert(cur, setTrue);
                                compiledPutSites++;
                                break;
                            }
                        }
                    }
                }
            }
        }
        if (compiledPutSites != 3) {
            throw new IllegalStateException("Expected 3 COMPILED.put sites in NativePipelineBridge, found " + compiledPutSites);
        }

        // 9e. Maintain oalgo$boundCount = BOUND.size() inside bind() and closed() synchronized mutators,
        //     and add lock-free volatile fast-paths at entry of beforeDraw() and bind()!
        MethodNode bindM = findMethod(cn, "bind", "(L" + RENDER_PASS + ";L" + COMPILED_RP + ";)V");
        requireMethod(bindM, NPB + ".bind");
        patchNpbBind(bindM);

        MethodNode beforeDrawM = findMethod(cn, "beforeDraw", "(L" + RENDER_PASS + ";)V");
        requireMethod(beforeDrawM, NPB + ".beforeDraw");
        patchNpbBeforeDraw(beforeDrawM);

        MethodNode closedM = findMethod(cn, "closed", "(L" + RENDER_PASS + ";)V");
        requireMethod(closedM, NPB + ".closed");
        patchNpbClosed(closedM);

        return true;
    }

    static MethodNode buildNpbShouldSkipIrisRegistration(String desc) {
        // private static boolean oalgo$shouldSkipIrisRegistration(RenderPipeline rp)
        // return irisAbsent || oalgo$isCustomNonIrisPipeline(rp);
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$shouldSkipIrisRegistration", desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lCheckCustom = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, NPB, "irisAbsent", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckCustom));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lCheckCustom);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{RENDER_PIPELINE}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NPB, "oalgo$isCustomNonIrisPipeline", desc, false));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    static MethodNode buildNpbUntexturedEligible(String desc) {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$isUntexturedIrisEligible", desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lTrue = new LabelNode();
        LabelNode lFalse = new LabelNode();

        // Check LINES topology first
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getPrimitiveTopology", "()L" + TOPOLOGY + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, TOPOLOGY, "LINES", "L" + TOPOLOGY + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lTrue));

        // VertexFormat fmt
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getVertexFormatBindings", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PIPELINE, "getVertexFormatBinding", "(I)L" + VERTEX_FORMAT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        for (String fn : new String[]{
                "POSITION", "POSITION_COLOR", "POSITION_COLOR_NORMAL", "POSITION_COLOR_LIGHTMAP",
                "POSITION_COLOR_LINE_WIDTH", "POSITION_COLOR_NORMAL_LINE_WIDTH"
        }) {
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEFAULT_VERTEX_FORMAT, fn, "L" + VERTEX_FORMAT + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERTEX_FORMAT, "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
        }

        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{RENDER_PIPELINE}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lTrue);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{RENDER_PIPELINE}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    static void patchNpbRegisterWithIris(MethodNode reg, String untexDesc) {
        // Find `iload_3; ifne <target>; return` at bci 151..155
        VarInsnNode iload3 = null;
        JumpInsnNode ifne = null;
        InsnNode ret = null;
        for (AbstractInsnNode insn = reg.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 3) {
                AbstractInsnNode n1 = nextReal(v);
                AbstractInsnNode n2 = nextReal(n1);
                if (n1 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE
                        && n2 instanceof InsnNode r && r.getOpcode() == Opcodes.RETURN) {
                    iload3 = v;
                    ifne = j;
                    ret = r;
                    break;
                }
            }
        }
        if (iload3 == null) {
            throw new IllegalStateException("Could not find `if (!hasMainSampler) return;` in NativePipelineBridge.registerWithIris");
        }
        // Right before `return`, insert: aload_0; invokestatic oalgo$isUntexturedIrisEligible; ifne ifne.label
        InsnList extraCheck = new InsnList();
        extraCheck.add(new VarInsnNode(Opcodes.ALOAD, 0));
        extraCheck.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NPB, "oalgo$isUntexturedIrisEligible", untexDesc, false));
        extraCheck.add(new JumpInsnNode(Opcodes.IFNE, ifne.label));
        reg.instructions.insertBefore(ret, extraCheck);

        // Also handle BLOCK blended shadow mapping via zero-FrameNode helper call!
        // In registerWithIris, right after `astore 9` (shadowName) in the BLOCK branch, or simply replace
        // `iload 7; ifeq <target>; ldc "SHADOW_TERRAIN_CUTOUT"; astore 9`? Even safer:
        // Replace `getstatic irisShadowPrograms; aload 9; invokeinterface Map.get` with a helper
        // `oalgo$resolveShadowName(String shadowName, VertexFormat fmt, boolean translucent, DepthStencilState depth)`
        // right before `aload 9; ifnull`! ZERO branches/FrameNodes inserted into registerWithIris!
        // Specifically: find `aload 9; ifnull` at bci 649, insert `aload 9; aload 4; iload 5; aload 6; invokestatic oalgo$resolveShadowName; astore 9`
        // BEFORE `aload 9; ifnull`!
        VarInsnNode aload9Shadow = null;
        for (AbstractInsnNode insn = reg.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 9) {
                AbstractInsnNode n1 = nextReal(v);
                if (n1 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                    aload9Shadow = v;
                    break;
                }
            }
        }
        if (aload9Shadow == null) {
            throw new IllegalStateException("Could not find `if (shadowName != null)` in registerWithIris");
        }
        String shadowDesc = "(Ljava/lang/String;L" + VERTEX_FORMAT + ";ZL" + DEPTH_STENCIL + ";)Ljava/lang/String;";
        InsnList updShadow = new InsnList();
        updShadow.add(new VarInsnNode(Opcodes.ALOAD, 9));
        updShadow.add(new VarInsnNode(Opcodes.ALOAD, 4));
        updShadow.add(new VarInsnNode(Opcodes.ILOAD, 5));
        updShadow.add(new VarInsnNode(Opcodes.ALOAD, 6));
        updShadow.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NPB, "oalgo$resolveShadowName", shadowDesc, false));
        updShadow.add(new VarInsnNode(Opcodes.ASTORE, 9));
        reg.instructions.insertBefore(aload9Shadow, updShadow);
    }

    static MethodNode buildNpbResolveShadowName() {
        String desc = "(Ljava/lang/String;L" + VERTEX_FORMAT + ";ZL" + DEPTH_STENCIL + ";)Ljava/lang/String;";
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$resolveShadowName", desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        Object[] f = new Object[]{"java/lang/String", VERTEX_FORMAT, Opcodes.INTEGER, DEPTH_STENCIL};
        // if (shadowName == null && translucent && depth != null && depth.depthTest() != ALWAYS_PASS && BLOCK.equals(fmt)) return "SHADOW_TRANSLUCENT";
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEPTH_STENCIL, "depthTest", "()L" + COMPARE_OP + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, COMPARE_OP, "ALWAYS_PASS", "L" + COMPARE_OP + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DEFAULT_VERTEX_FORMAT, "BLOCK", "L" + VERTEX_FORMAT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERTEX_FORMAT, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new LdcInsnNode("SHADOW_TRANSLUCENT"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, f.length, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static void patchNpbBeforeDraw(MethodNode mn) {
        // Entry guard: if (oalgo$boundCount == 0) return;
        LabelNode lEnter = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, NPB, "oalgo$boundCount", "I"));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lEnter));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lEnter);
        guard.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{RENDER_PASS}, 0, new Object[]{}));
        mn.instructions.insert(guard);
    }

    static void patchNpbBind(MethodNode mn) {
        // 1) Update oalgo$boundCount = BOUND.size() right before first monitorexit (in normal path, after BOUND.remove/put)
        // Find the first `MONITOREXIT` in the non-exception path: `aload_3; monitorexit; goto`
        int updated = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.MONITOREXIT) {
                AbstractInsnNode n1 = nextReal(insn);
                if (n1 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO) {
                    InsnList syncCount = new InsnList();
                    syncCount.add(new FieldInsnNode(Opcodes.GETSTATIC, NPB, "BOUND", "Ljava/util/Map;"));
                    syncCount.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
                    syncCount.add(new FieldInsnNode(Opcodes.PUTSTATIC, NPB, "oalgo$boundCount", "I"));
                    // Insert before `aload_3; monitorexit` so it's inside the synchronized block!
                    mn.instructions.insertBefore(prevReal(insn), syncCount);
                    updated++;
                    break;
                }
            }
        }
        if (updated != 1) {
            throw new IllegalStateException("Could not find BOUND sync block exit in NativePipelineBridge.bind");
        }

        // 2) Entry fast-path: if (!oalgo$hasCompiled && oalgo$boundCount == 0) return;
        LabelNode lEnter = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, NPB, "oalgo$hasCompiled", "Z"));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lEnter));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, NPB, "oalgo$boundCount", "I"));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lEnter));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lEnter);
        guard.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{RENDER_PASS, COMPILED_RP}, 0, new Object[]{}));
        mn.instructions.insert(guard);
    }

    static void patchNpbClosed(MethodNode mn) {
        // synchronized static void closed(RenderPass): after BOUND.remove(pass); update oalgo$boundCount = BOUND.size();
        AbstractInsnNode ret = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                ret = insn;
                break;
            }
        }
        if (ret == null) {
            throw new IllegalStateException("Missing RETURN in NativePipelineBridge.closed");
        }
        InsnList upd = new InsnList();
        upd.add(new FieldInsnNode(Opcodes.GETSTATIC, NPB, "BOUND", "Ljava/util/Map;"));
        upd.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        upd.add(new FieldInsnNode(Opcodes.PUTSTATIC, NPB, "oalgo$boundCount", "I"));
        mn.instructions.insertBefore(ret, upd);
    }

    // =========================================================================
    // 10. VEIL (nested in Sable): NativeDynamicOit.compile — MC 26.4 OIT defines
    // =========================================================================
    static boolean patchNativeDynamicOit(ClassNode cn) {
        MethodNode compile = findMethod(cn, "compile",
                "(L" + GPU_FORMAT + ";ILcom/mojang/renderpearl/api/pipeline/RenderPassLayout$Subpass;)Lfoundry/veil/api/client/render/gpu/GpuShaderProgram;");
        requireMethod(compile, NATIVE_OIT + ".compile");

        for (AbstractInsnNode insn = compile.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode l && "OIT_TRANSMITTANCE_TARGET_COUNT".equals(l.cst)) {
                return false; // Already patched
            }
        }

        // Find `ldc "OIT_COEFF_COUNT"; iconst_2; invokevirtual withShaderDefine(String, int)`
        LdcInsnNode coeffLdc = null;
        for (AbstractInsnNode insn = compile.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode l && "OIT_COEFF_COUNT".equals(l.cst)) {
                coeffLdc = l;
                break;
            }
        }
        if (coeffLdc == null) {
            throw new IllegalStateException("Could not find OIT_COEFF_COUNT in NativeDynamicOit.compile");
        }
        MethodInsnNode defineCall = (MethodInsnNode) nextReal(nextReal(coeffLdc));
        if (!"withShaderDefine".equals(defineCall.name)) {
            throw new IllegalStateException("Unexpected insn after OIT_COEFF_COUNT: " + defineCall.name);
        }

        // Chain `.withShaderDefine("OIT_TRANSMITTANCE_TARGET_COUNT", 2).withShaderDefine("OIT_NUMBER_OF_DEPTH_BINS", 8)`
        String builderOwner = "com/mojang/blaze3d/pipeline/RenderPipeline$Builder";
        String defIntDesc = "(Ljava/lang/String;I)L" + builderOwner + ";";
        InsnList addDefines = new InsnList();
        addDefines.add(new LdcInsnNode("OIT_TRANSMITTANCE_TARGET_COUNT"));
        addDefines.add(new InsnNode(Opcodes.ICONST_2));
        addDefines.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, builderOwner, "withShaderDefine", defIntDesc, false));
        addDefines.add(new LdcInsnNode("OIT_NUMBER_OF_DEPTH_BINS"));
        addDefines.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        addDefines.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, builderOwner, "withShaderDefine", defIntDesc, false));
        compile.instructions.insert(defineCall, addDefines);
        return true;
    }
}
"""


def collect_targets(paths: list[str]) -> list[Path]:
    targets: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in ALL_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        targets.append(cand)
        elif p.is_file():
            if p.name not in ALL_JARS:
                raise ValueError(f"Unsupported JAR for OPT-9 patcher: {p.name}")
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                targets.append(p)
        else:
            raise FileNotFoundError(f"Target not found: {p}")
    if not targets:
        raise FileNotFoundError("No OPT-9 target JARs found in arguments.")
    return targets


def run_java_patcher(mode: str, targets: list[Path], asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_w2_opt9_") as td:
        tdir = Path(td)
        src = tdir / "PatchW2Opt9.java"
        src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "25", "-cp", asm_cp, str(src)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout)
            sys.stderr.write(comp.stderr)
            return 2

        run_cp = f"{tdir}{os.pathsep}{asm_cp}"
        proc = subprocess.run(
            [java, "-cp", run_cp, "PatchW2Opt9", mode, *[str(t) for t in targets]],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if mode == "apply" and proc.returncode == 0:
            for t in targets:
                verify_zip_integrity(t)
        return proc.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave-2 OPT-9 Vulkan/Iris/Veil frame-time & dynamic pipeline ASM bytecode patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Read-only check (exit 0 iff fully patched, 1 if pending)")
    group.add_argument("--apply", action="store_true", help="Idempotent atomic in-place apply")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    parser.add_argument("targets", nargs="+", help="Target JAR file(s) or mods directory")
    args = parser.parse_args(argv)

    try:
        targets = collect_targets(args.targets)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    mode = "apply" if args.apply else "check"
    return run_java_patcher(mode, targets, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
