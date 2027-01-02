#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x render & culling optimizer for
sable-neoforge-26.4-2.0.7.jar (incl. nested Veil 4.4.1 JiJ, kept ZIP_STORED).

Wave 6 render/culling/GPU-lifecycle/GLSL-writer patcher (35 disjoint targets):

Part I — Nested Veil JiJ (`META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar`, ZIP_STORED):
  V1-V2. `NativeShaderInjectionFrames` + `$Scope`: lazy Vulkan UBO materialization
         (eliminates ~9 eager VkBuffer create/map/destroy cycles/frame when 0 injected
         shaders bind named blocks).
  V3.    `VeilShaderBufferCache`: cache-first `getBlock` / `unbind` (eliminates ~18x/frame
         registry stream + copy allocations).
  V4.    `QuasarParticleHandler`: zero-emitter fast path in `COLLECT_SUBMITS` + empty-list
         guard in `renderPending` before reflective `GpuFramebuffer.borrow`.
  V5.    `VeilBloomRenderer`: cached `MethodHandle` probe to `IrisApi.isShaderPackInUse()`
         in `acquire()` (preserves `oalgo$bloomLazyV1` & `tryEnable()`).
  V6.    `NativeDynamicBuffers`: idle `activeBuffers == 0` fast path in `beginWorld()`,
         Iris shader pack + Distant Horizons `"DH*"` label rejection in `select()`,
         plus `oalgo$hasActiveOit()` helper.
  V7.    `NativeDynamicLevelRendererMixin` (`@Mixin`, zero synthetic members): skip OIT
         transmittance stream in `veil$compose` when `!NativeDynamicBuffers.oalgo$hasActiveOit()`.
  V8.    `NativeGlslNodeWriter`: 5 disjoint GLSL codegen fixes (preserves all 6 methods
         checked by `patch_sable_veil_glsl_writer_26_4.py`): `visitForLoop` null init/cond
         guards, `visitSpecifiedType` suppress `struct` for `IN`/`OUT` interface blocks,
         `visitArraySuffix` multi-dim loop + `trimSemicolon`, `visitConstant` negative octal
         leading `0` + unsigned decimal `toUnsignedString`, `visitTypeQualifier` layout
         `trimSemicolon`.
  V9.    `NativeShaderIncludes`: strip trailing `//` & `/*` comments before checking
         `#pragma once`.
  V10.   `VeilRenderer`: pool `CameraMatrices` backup instances across World/Hand/GUI views.
  V11.   `CameraMatrices`: reuse scratch `Matrix4f`/`Vector3f` fields in `extractPlanes`
         and `update`.
  V12.   `NativeDynamicCoverage$Frame`: reuse static 16-byte direct buffer in `initialize`.

Part II — Outer Sable JAR (`sable-neoforge-26.4-2.0.7.jar`):
  S1.    `SableNativeWorldShaders`: gate `sable:sky_light_shadows` predicate on
         `SableSkyLightShadows.isEnabled()`, and wire `FreeNativeResourcesEvent` shutdown
         cleanup for `WATER_OCCLUSION_RENDERER.close()`, `SableSkyLightShadows.reload()`,
         and `SubLevelRenderer.free()`.
  S2.    `SableDynamicSkyLightShadowPreProcessor`: skip 49-tap vertex shader rewrite when
         `!SableSkyLightShadows.isEnabled()`.
  S3.    `SableSkyLightShadows`: skip `prepareFrame()` default GPU alloc when disabled;
         batch `renderShadowMap` into <=2 reused `VertexArray`s + 1 reused `ByteBufferBuilder`
         with ±160 ortho-box culling; free batched GPU resources in `closeTarget()`/`reload()`.
  S4.    `WaterOcclusionRenderer`: skip `captureRenderProjection` when disabled/empty and
         reuse scratch `Matrix4f` when active.
  S5.    `WaterOcclusionRenderer$Targets`: cover `createSampler` inside `try/catch` to
         close both `entry` and `exit` FBOs on error.
  S6.    `VanillaSubLevelRenderDispatcher`: wire `F3+T` reload cleanup for
         `WATER_OCCLUSION_RENDERER.reload()` + `SableSkyLightShadows.reload()`; add
         `oalgo$extractTerrain(..., Frustum)` with coarse per-sublevel frustum + ±144
         overhead skylight-shadow culling.
  S7.    `VanillaChunkedSubLevelRenderData`: empty-dirty fast path + 6/frame incremental
         compile budget under `PrioritizeChunkUpdates.NONE`; add `oalgo$extract(..., Frustum)`
         with fine per-section world-AABB frustum + ±144 overhead skylight-shadow culling.
  S8.    `PlotSectionMesh`: null-`materialInfo()` NPE guard -> `SOLID`, `ThreadLocal<Pose>`
         in `viewPose`, hoist `cutoutLeaves` out of 4096-block loop, zero-stream collector finish.
  S9.    `PlotSectionMesh$Snapshot`: `withExtensions` empty short-circuit, single `PoseStack`
         in 1-arg `submit`, quad-normal shading cache + unit-scale fast path in `lambda$submit$0`.
  S10.   `PlotSectionMeshExtension`: `FACTORIES.isEmpty()` fast path in `begin`.
  S11.   `VanillaSubLevelBlockEntityRenderer`: coarse per-sublevel frustum culling (+2.0 margin).
  S12.   `SablePlotTerrainHooks`: add `oalgo$isEmpty()` helper.
  S13.   `SableClientGizmoHandler`: add `oalgo$isEnabled()` helper.
  S14.   `mixin/sublevel_render/LevelRendererMixin`: empty-dim fast path + wire `oalgo$extractTerrain`.
  S15.   `mixin/sublevel_render/block_entity_render/LevelRendererMixin`: `oalgo$isEmptySelf()` guard.
  S16.   `mixin/entity/entity_rendering/LevelRendererMixin`: `oalgo$isEmpty` fast paths in
         `sable$distanceToCamera` and `sable$extractTransform`.
  S17.   `mixin/sublevel_render/BlockEntityRenderDispatcherMixin`: `oalgo$isEmpty` guards in
         `sable$localCamera`, `sable$isSubLevelBeVisible`, `sable$extractPlotTransform`.
  S18.   `neoforge/mixin/block_entity_visible/LevelRendererMixin`: `oalgo$isEmpty` fast path.
  S19.   `mixin/block_decal_render/LevelExtractorMixin`: `oalgo$isEmpty` fast paths across
         all 4 methods.
  S20.   `mixin/debug_render/LevelRendererMixin`: skip `Gizmos.withCollector` when idle.
  S21.   `SubLevelTextureCache`: reuse direct `ByteBuffer` in `flush()` when capacity unchanged.
  S22.   `BlockClusterOutlineMixin`: move `@Inject`/`@ModifyVariable` from `oalgo$*Impl` to
         `sable$*` wrappers (preserving `oalgo$optSable264` & `oalgo$*Impl`).
  S23.   `AABBOutlineMixin`: move `@ModifyArg` from `oalgo$moveBBImpl` to `sable$moveBB` +
         add `oalgo$isEmpty` guard in `sable$pushPose` (preserving `oalgo$optSable264`).

Strict ASM invariants:
  - `ClassReader(raw)` (`cr.accept(cn, 0)`) + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY.
  - Explicit `FrameNode(Opcodes.F_FULL, ...)` on inserted branch/catch targets.
  - Inline `CheckClassAdapter` + `BasicVerifier` + duplicate-member + `major <= 69` checks.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar`, strips `.SF/.RSA/.DSA/.EC`, atomic replace.

Usage:
  py -3 port/tools/patch_sable_render_opt_26_4.py --check [--mods <dir> | --jar <jar> | <jar>]
  py -3 port/tools/patch_sable_render_opt_26_4.py --apply [--mods <dir> | --jar <jar> | <jar>]
"""

from __future__ import annotations

import argparse
import io
import os
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

FIXED_DT = (2026, 1, 1, 0, 0, 0)
SABLE_JAR = "sable-neoforge-26.4-2.0.7.jar"
VEIL_INNER = "META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar"
MARKER = b"oalgo$w6RenderOptV1"

# (key, entry_path) inside nested Veil JiJ
VEIL_TARGETS: tuple[tuple[str, str], ...] = (
    ("v1_inj_frames", "foundry/veil/impl/client/render/shader/injection/NativeShaderInjectionFrames.class"),
    ("v2_inj_scope", "foundry/veil/impl/client/render/shader/injection/NativeShaderInjectionFrames$Scope.class"),
    ("v3_buf_cache", "foundry/veil/impl/client/render/pipeline/VeilShaderBufferCache.class"),
    ("v4_quasar", "foundry/veil/impl/quasar/QuasarParticleHandler.class"),
    ("v5_bloom", "foundry/veil/impl/client/render/pipeline/VeilBloomRenderer.class"),
    ("v6_dynbuf", "foundry/veil/impl/client/render/dynamicbuffer/NativeDynamicBuffers.class"),
    ("v7_dynbuf_mixin", "foundry/veil/mixin/dynamicbuffer/client/NativeDynamicLevelRendererMixin.class"),
    ("v8_glsl_writer", "foundry/veil/impl/client/render/shader/processor/NativeGlslNodeWriter.class"),
    ("v9_shader_inc", "foundry/veil/impl/client/render/shader/processor/NativeShaderIncludes.class"),
    ("v10_veil_renderer", "foundry/veil/api/client/render/VeilRenderer.class"),
    ("v11_cam_mat", "foundry/veil/api/client/render/CameraMatrices.class"),
    ("v12_cov_frame", "foundry/veil/impl/client/render/dynamicbuffer/NativeDynamicCoverage$Frame.class"),
)

# (key, entry_path) inside outer Sable JAR
SABLE_TARGETS: tuple[tuple[str, str], ...] = (
    ("s1_world_shaders", "dev/ryanhcode/sable/render/SableNativeWorldShaders.class"),
    ("s2_sky_preproc", "dev/ryanhcode/sable/render/sky_light_shadow/SableDynamicSkyLightShadowPreProcessor.class"),
    ("s3_sky_shadows", "dev/ryanhcode/sable/render/sky_light_shadow/SableSkyLightShadows.class"),
    ("s4_water_occ", "dev/ryanhcode/sable/render/water_occlusion/WaterOcclusionRenderer.class"),
    ("s5_water_targets", "dev/ryanhcode/sable/render/water_occlusion/WaterOcclusionRenderer$Targets.class"),
    ("s6_dispatcher", "dev/ryanhcode/sable/sublevel/render/dispatcher/VanillaSubLevelRenderDispatcher.class"),
    ("s7_render_data", "dev/ryanhcode/sable/sublevel/render/vanilla/VanillaChunkedSubLevelRenderData.class"),
    ("s8_section_mesh", "dev/ryanhcode/sable/sublevel/render/vanilla/PlotSectionMesh.class"),
    ("s9_mesh_snap", "dev/ryanhcode/sable/sublevel/render/vanilla/PlotSectionMesh$Snapshot.class"),
    ("s10_mesh_ext", "dev/ryanhcode/sable/sublevel/render/vanilla/PlotSectionMeshExtension.class"),
    ("s11_be_renderer", "dev/ryanhcode/sable/mixinhelpers/sublevel_render/vanilla/VanillaSubLevelBlockEntityRenderer.class"),
    ("s12_terrain_hooks", "dev/ryanhcode/sable/api/render/SablePlotTerrainHooks.class"),
    ("s13_gizmo_handler", "dev/ryanhcode/sable/debug/SableClientGizmoHandler.class"),
    ("s14_lr_terrain", "dev/ryanhcode/sable/mixin/sublevel_render/LevelRendererMixin.class"),
    ("s15_lr_be", "dev/ryanhcode/sable/mixin/sublevel_render/block_entity_render/LevelRendererMixin.class"),
    ("s16_lr_entity", "dev/ryanhcode/sable/mixin/entity/entity_rendering/LevelRendererMixin.class"),
    ("s17_berd_mixin", "dev/ryanhcode/sable/mixin/sublevel_render/BlockEntityRenderDispatcherMixin.class"),
    ("s18_nf_be_vis", "dev/ryanhcode/sable/neoforge/mixin/block_entity_visible/LevelRendererMixin.class"),
    ("s19_decal_ext", "dev/ryanhcode/sable/mixin/block_decal_render/LevelExtractorMixin.class"),
    ("s20_lr_debug", "dev/ryanhcode/sable/mixin/debug_render/LevelRendererMixin.class"),
    ("s21_tex_cache", "dev/ryanhcode/sable/sublevel/render/dispatcher/SubLevelTextureCache.class"),
    ("s22_cluster_out", "dev/ryanhcode/sable/neoforge/mixin/compatibility/create/render_fixes/BlockClusterOutlineMixin.class"),
    ("s23_aabb_out", "dev/ryanhcode/sable/neoforge/mixin/compatibility/create/render_fixes/AABBOutlineMixin.class"),
)

# Byte-marker checks for classes where a distinctive constant-pool symbol is added
SIMPLE_BYTE_CHECKS: dict[str, tuple[bytes, ...]] = {
    "v7_dynbuf_mixin": (b"oalgo$hasActiveOit",),
    "s14_lr_terrain": (b"oalgo$extractTerrain", b"oalgo$isEmptySelf", b"oalgo$isEmpty"),
    "s15_lr_be": (b"oalgo$isEmptySelf",),
    "s16_lr_entity": (b"oalgo$isEmpty", b"EMPTY"),
    "s17_berd_mixin": (b"oalgo$isEmpty",),
    "s18_nf_be_vis": (b"oalgo$isEmpty",),
    "s19_decal_ext": (b"oalgo$isEmpty",),
    "s20_lr_debug": (b"oalgo$isEnabled", b"oalgo$isEmpty"),
}

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.nio.file.*;
import java.util.*;

public final class SableRenderOptPatcher {
    private static final String MARKER = "oalgo$w6RenderOptV1";
    private static final int SYN_PRIV_STAT_FIN =
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
    private static final int SYN_PRIV_STAT =
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    private static final int SYN_PUB_STAT =
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    private static final int SYN_PRIV =
            Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
    private static final int SYN_PRIV_FIN =
            Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
    private static final int SYN_PKG = Opcodes.ACC_SYNTHETIC;
    private static final int SYN_PUB = Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC;

    private static final Handle LMF = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                    + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                    + "Ljava/lang/invoke/CallSite;",
            false);

    // Common internal names
    private static final String INJ_FRAMES = "foundry/veil/impl/client/render/shader/injection/NativeShaderInjectionFrames";
    private static final String INJ_SCOPE = INJ_FRAMES + "$Scope";
    private static final String INJ_SVC = "foundry/veil/impl/client/render/shader/injection/NativeShaderInjectionService";
    private static final String INJ_FRAME = INJ_SVC + "$Frame";
    private static final String INJ_REQ = INJ_SVC + "$BindingRequest";
    private static final String SHADER_SNAP = "foundry/veil/api/client/render/shader/block/ShaderBlock$Snapshot";
    private static final String GPU_DEV = "com/mojang/renderpearl/api/device/GpuDevice";
    private static final String GPU_BUF = "com/mojang/renderpearl/api/buffers/GpuBuffer";
    private static final String GPU_SLICE = "com/mojang/renderpearl/api/buffers/GpuBufferSlice";
    private static final String GPU_MAPPED = GPU_SLICE + "$MappedView";
    private static final String CMD_ENC = "com/mojang/renderpearl/api/commands/CommandEncoder";
    private static final String RENDER_PASS = "com/mojang/renderpearl/api/commands/RenderPass";
    private static final String RPD = "com/mojang/renderpearl/api/commands/RenderPassDescriptor";
    private static final String DYN_BUFS = "foundry/veil/impl/client/render/dynamicbuffer/NativeDynamicBuffers";
    private static final String DYN_SCOPE = DYN_BUFS + "$Scope";
    private static final String DYN_MGR = "foundry/veil/impl/client/render/dynamicbuffer/DynamicBufferManager";
    private static final String DYN_WORLD = DYN_MGR + "$World";
    private static final String GLSL_WRITER = "foundry/veil/impl/client/render/shader/processor/NativeGlslNodeWriter";
    private static final String GLSL_NODE = "io/github/ocelot/glslprocessor/api/node/GlslNode";
    private static final String GLSL_VIS = "io/github/ocelot/glslprocessor/api/visitor/GlslNodeVisitor";
    private static final String GLSL_SPEC = "io/github/ocelot/glslprocessor/api/grammar/GlslTypeSpecifier";
    private static final String GLSL_ARR = GLSL_SPEC + "$Array";
    private static final String GLSL_STOR = "io/github/ocelot/glslprocessor/api/grammar/GlslTypeQualifier$StorageType";
    private static final String GLSL_FOR = "io/github/ocelot/glslprocessor/api/node/branch/GlslForLoopNode";
    private static final String GLSL_INT = "io/github/ocelot/glslprocessor/api/node/constant/GlslIntConstantNode";
    private static final String VEIL_RENDERER = "foundry/veil/api/client/render/VeilRenderer";
    private static final String CAM_MAT = "foundry/veil/api/client/render/CameraMatrices";

    private static final String SABLE_CLIENT = "dev/ryanhcode/sable/SableClient";
    private static final String SABLE_SHADERS = "dev/ryanhcode/sable/render/SableNativeWorldShaders";
    private static final String SKY_SHADOWS = "dev/ryanhcode/sable/render/sky_light_shadow/SableSkyLightShadows";
    private static final String SKY_INPUT = "dev/ryanhcode/sable/render/sky_light_shadow/SkyShadowPass$Input";
    private static final String WATER_OCC = "dev/ryanhcode/sable/render/water_occlusion/WaterOcclusionRenderer";
    private static final String WATER_TARGETS = WATER_OCC + "$Targets";
    private static final String SL_RENDERER = "dev/ryanhcode/sable/sublevel/render/SubLevelRenderer";
    private static final String SL_DISP = "dev/ryanhcode/sable/sublevel/render/dispatcher/SubLevelRenderDispatcher";
    private static final String VAN_DISP = "dev/ryanhcode/sable/sublevel/render/dispatcher/VanillaSubLevelRenderDispatcher";
    private static final String VAN_DATA = "dev/ryanhcode/sable/sublevel/render/vanilla/VanillaChunkedSubLevelRenderData";
    private static final String PLOT_MESH = "dev/ryanhcode/sable/sublevel/render/vanilla/PlotSectionMesh";
    private static final String PLOT_SNAP = PLOT_MESH + "$Snapshot";
    private static final String PLOT_VERT = PLOT_MESH + "$Vertex";
    private static final String PLOT_EXT = "dev/ryanhcode/sable/sublevel/render/vanilla/PlotSectionMeshExtension";
    private static final String PLOT_COLL = PLOT_EXT + "$Collector";
    private static final String PLOT_HOOKS = "dev/ryanhcode/sable/api/render/SablePlotTerrainHooks";
    private static final String GIZMO_H = "dev/ryanhcode/sable/debug/SableClientGizmoHandler";
    private static final String SL_CONT = "dev/ryanhcode/sable/api/sublevel/SubLevelContainer";
    private static final String CSL_CONT = "dev/ryanhcode/sable/api/sublevel/ClientSubLevelContainer";
    private static final String CLIENT_SL = "dev/ryanhcode/sable/sublevel/ClientSubLevel";
    private static final String BB3D = "dev/ryanhcode/sable/companion/math/BoundingBox3d";
    private static final String BB3DC = "dev/ryanhcode/sable/companion/math/BoundingBox3dc";
    private static final String POSE3DC = "dev/ryanhcode/sable/companion/math/Pose3dc";
    private static final String VERT_ARR = "foundry/veil/api/client/render/vertex/VertexArray";
    private static final String VERT_DRAW = VERT_ARR + "$Draw";
    private static final String VERT_USAGE = VERT_ARR + "$DrawUsage";
    private static final String GPU_FBO = "foundry/veil/api/client/render/gpu/GpuFramebuffer";
    private static final String GPU_FBO_B = GPU_FBO + "$Builder";
    private static final String PLOT_TERR_EXT = "dev/ryanhcode/sable/mixinterface/PlotTerrainRenderStateExtension";
    private static final String ENT_RS_EXT = "dev/ryanhcode/sable/mixinterface/entity/entity_rendering/EntityRenderStateExtension";
    private static final String ENT_XFORM = "dev/ryanhcode/sable/mixinhelpers/entity/entity_rendering/EntityRenderTransform";
    private static final String PLOT_BLK_EXT = "dev/ryanhcode/sable/mixinterface/PlotBlockRenderStateExtension";

    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String CLEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String FRUSTUM = "net/minecraft/client/renderer/culling/Frustum";
    private static final String CAMERA = "net/minecraft/client/Camera";
    private static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String POSE_POSE = POSE_STACK + "$Pose";
    private static final String SECTION_POS = "net/minecraft/core/SectionPos";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String CHUNK_LAYER = "net/minecraft/client/renderer/chunk/ChunkSectionLayer";
    private static final String PRIO_UP = "net/minecraft/client/PrioritizeChunkUpdates";
    private static final String RRC = "net/minecraft/client/renderer/chunk/RenderRegionCache";
    private static final String RSR = "net/minecraft/client/renderer/chunk/RenderSectionRegion";
    private static final String BBB = "com/mojang/blaze3d/vertex/ByteBufferBuilder";
    private static final String BB = "com/mojang/blaze3d/vertex/BufferBuilder";
    private static final String VC = "com/mojang/blaze3d/vertex/VertexConsumer";
    private static final String DVF = "com/mojang/blaze3d/vertex/DefaultVertexFormat";
    private static final String VF = "com/mojang/blaze3d/vertex/VertexFormat";
    private static final String PRIM_TOP = "com/mojang/renderpearl/api/pipeline/PrimitiveTopology";
    private static final String BAKED_QUAD = "net/minecraft/client/resources/model/geometry/BakedQuad";
    private static final String MAT_INFO = BAKED_QUAD + "$MaterialInfo";

    public static void main(String[] args) throws Exception {
        // Batch mode: pairs of (targetKey, inPath, outPath)
        if (args.length < 3 || (args.length % 3) != 0) {
            throw new IllegalArgumentException("Expected triples of <targetKey> <in.class> <out.class>");
        }
        for (int i = 0; i < args.length; i += 3) {
            String key = args[i];
            Path inP = Path.of(args[i + 1]);
            Path outP = Path.of(args[i + 2]);
            byte[] raw = Files.readAllBytes(inP);
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);

            applyTarget(key, cn);

            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClass(out, key);
            Files.write(outP, out);
            System.out.println("PATCHED " + key + " (" + raw.length + " -> " + out.length + " B)");
        }
    }

    private static void applyTarget(String key, ClassNode cn) {
        switch (key) {
            case "v1_inj_frames" -> patchV1InjFrames(cn);
            case "v2_inj_scope" -> patchV2InjScope(cn);
            case "v3_buf_cache" -> patchV3BufCache(cn);
            case "v4_quasar" -> patchV4Quasar(cn);
            case "v5_bloom" -> patchV5Bloom(cn);
            case "v6_dynbuf" -> patchV6DynBuf(cn);
            case "v7_dynbuf_mixin" -> patchV7DynBufMixin(cn);
            case "v8_glsl_writer" -> patchV8GlslWriter(cn);
            case "v9_shader_inc" -> patchV9ShaderInc(cn);
            case "v10_veil_renderer" -> patchV10VeilRenderer(cn);
            case "v11_cam_mat" -> patchV11CamMat(cn);
            case "v12_cov_frame" -> patchV12CovFrame(cn);
            case "s1_world_shaders" -> patchS1WorldShaders(cn);
            case "s2_sky_preproc" -> patchS2SkyPreproc(cn);
            case "s3_sky_shadows" -> patchS3SkyShadows(cn);
            case "s4_water_occ" -> patchS4WaterOcc(cn);
            case "s5_water_targets" -> patchS5WaterTargets(cn);
            case "s6_dispatcher" -> patchS6Dispatcher(cn);
            case "s7_render_data" -> patchS7RenderData(cn);
            case "s8_section_mesh" -> patchS8SectionMesh(cn);
            case "s9_mesh_snap" -> patchS9MeshSnap(cn);
            case "s10_mesh_ext" -> patchS10MeshExt(cn);
            case "s11_be_renderer" -> patchS11BeRenderer(cn);
            case "s12_terrain_hooks" -> patchS12TerrainHooks(cn);
            case "s13_gizmo_handler" -> patchS13GizmoHandler(cn);
            case "s14_lr_terrain" -> patchS14LrTerrain(cn);
            case "s15_lr_be" -> patchS15LrBe(cn);
            case "s16_lr_entity" -> patchS16LrEntity(cn);
            case "s17_berd_mixin" -> patchS17BerdMixin(cn);
            case "s18_nf_be_vis" -> patchS18NfBeVis(cn);
            case "s19_decal_ext" -> patchS19DecalExt(cn);
            case "s20_lr_debug" -> patchS20LrDebug(cn);
            case "s21_tex_cache" -> patchS21TexCache(cn);
            case "s22_cluster_out" -> patchS22ClusterOut(cn);
            case "s23_aabb_out" -> patchS23AabbOut(cn);
            default -> throw new IllegalArgumentException("Unknown target: " + key);
        }
    }

    // ------------------------------------------------------------------ Utilities
    private static void verifyClass(byte[] bytes, String label) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassNode(), false), 0);
        ClassNode check = new ClassNode();
        cr.accept(check, 0);
        int major = check.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Unsupported class major version " + major + " in " + label);
        }
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : check.fields) {
            if (!fields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + fn.name + ":" + fn.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : check.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + mn.name + mn.desc);
            }
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed in " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (name.equals(f.name)) return true;
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (name.equals(m.name) && desc.equals(m.desc)) return true;
        return false;
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (name.equals(m.name) && desc.equals(m.desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && (owner == null || owner.equals(mi.owner))
                    && name.equals(mi.name)
                    && (desc == null || desc.equals(mi.desc))) {
                return true;
            }
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, MARKER, "Z", null, Boolean.TRUE));
        }
    }

    private static MethodNode ensureClinit(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) return m;
        }
        MethodNode cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        cl.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(cl);
        return cl;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    private static void removeRange(InsnList list, AbstractInsnNode start, AbstractInsnNode endInclusive) {
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            list.remove(cur);
            if (cur == endInclusive) break;
            cur = nxt;
        }
    }

    /** Insert a head guard before the first instruction, placing contLabel + F_FULL safely without duplicating any existing entry FrameNode. */
    private static void insertHeadGuard(MethodNode mn, InsnList guard, LabelNode contLabel, Object[] entryLocals) {
        boolean hasEntryFrame = false;
        AbstractInsnNode firstReal = nextReal(mn.instructions.getFirst());
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null && n != firstReal; n = n.getNext()) {
            if (n instanceof FrameNode) {
                hasEntryFrame = true;
                break;
            }
        }
        guard.add(contLabel);
        if (!hasEntryFrame) {
            guard.add(new FrameNode(Opcodes.F_FULL, entryLocals.length, entryLocals, 0, new Object[0]));
        }
        mn.instructions.insert(guard);
    }

    /** Shared IrisApi.getInstance().isShaderPackInUse() cached MethodHandle probe (zero hard Iris dep). */
    private static void addIrisProbe(ClassNode cn) {
        if (!hasField(cn, "oalgo$irisProbed")) {
            cn.fields.add(new FieldNode(SYN_PRIV_STAT | Opcodes.ACC_VOLATILE, "oalgo$irisProbed", "Z", null, null));
            cn.fields.add(new FieldNode(SYN_PRIV_STAT, "oalgo$irisGetInst", "Ljava/lang/invoke/MethodHandle;", null, null));
            cn.fields.add(new FieldNode(SYN_PRIV_STAT, "oalgo$irisInUse", "Ljava/lang/invoke/MethodHandle;", null, null));
        }
        if (!hasMethod(cn, "oalgo$probeIris", "()V")) {
            MethodNode probe = new MethodNode(SYN_PRIV_STAT, "oalgo$probeIris", "()V", null, null);
            LabelNode tryS = new LabelNode(), tryE = new LabelNode(), catchH = new LabelNode(), done = new LabelNode();
            probe.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/Throwable"));
            InsnList il = probe.instructions;
            il.add(tryS);
            il.add(new LdcInsnNode("net.irisshaders.iris.api.v0.IrisApi"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/invoke/MethodHandles", "publicLookup", "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("getInstance"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect", "(Ljava/lang/reflect/Method;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new LdcInsnNode(Type.getType("Ljava/lang/Object;")));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/invoke/MethodType", "methodType", "(Ljava/lang/Class;)Ljava/lang/invoke/MethodType;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "asType", "(Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$irisGetInst", "Ljava/lang/invoke/MethodHandle;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("isShaderPackInUse"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect", "(Ljava/lang/reflect/Method;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TYPE", "Ljava/lang/Class;"));
            il.add(new LdcInsnNode(Type.getType("Ljava/lang/Object;")));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/invoke/MethodType", "methodType", "(Ljava/lang/Class;Ljava/lang/Class;)Ljava/lang/invoke/MethodType;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "asType", "(Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$irisInUse", "Ljava/lang/invoke/MethodHandle;"));
            il.add(tryE);
            il.add(new JumpInsnNode(Opcodes.GOTO, done));
            il.add(catchH);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$irisGetInst", "Ljava/lang/invoke/MethodHandle;"));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$irisInUse", "Ljava/lang/invoke/MethodHandle;"));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$irisProbed", "Z"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(probe);
        }
        if (!hasMethod(cn, "oalgo$isIrisShaderPackInUse", "()Z")) {
            MethodNode fn = new MethodNode(SYN_PRIV_STAT, "oalgo$isIrisShaderPackInUse", "()Z", null, null);
            LabelNode probed = new LabelNode(), tryS = new LabelNode(), tryE = new LabelNode(), catchH = new LabelNode(), retFalse = new LabelNode();
            fn.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/Throwable"));
            InsnList il = fn.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$irisProbed", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, probed));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$probeIris", "()V", false));
            il.add(probed);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$irisInUse", "Ljava/lang/invoke/MethodHandle;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$irisGetInst", "Ljava/lang/invoke/MethodHandle;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(tryS);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact", "()Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact", "(Ljava/lang/Object;)Z", false));
            il.add(tryE);
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(catchH);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(retFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(fn);
        }
    }

    // ================================================================== PART I: VEIL
    // V1: NativeShaderInjectionFrames
    private static void patchV1InjFrames(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        // Helper 1: private static String oalgo$bufLabel(String name)
        {
            MethodNode m = new MethodNode(SYN_PRIV_STAT, "oalgo$bufLabel", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
            InsnList il = m.instructions;
            il.add(new LdcInsnNode("Native shader block "));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // Helper 2: private static void oalgo$closeAll(List created)
        {
            MethodNode m = new MethodNode(SYN_PRIV_STAT, "oalgo$closeAll", "(Ljava/util/List;)V", null, null);
            LabelNode loop = new LabelNode(), end = new LabelNode();
            InsnList il = m.instructions;
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, GPU_BUF));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GPU_BUF, "close", "()V", true));
            il.add(new IincInsnNode(1, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(end);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // Helper 3: private static GpuBufferSlice oalgo$materialize(GpuDevice, Map uniforms, Map deferred, List created, String name)
        String matDesc = "(L" + GPU_DEV + ";Ljava/util/Map;Ljava/util/Map;Ljava/util/List;Ljava/lang/String;)L" + GPU_SLICE + ";";
        {
            MethodNode m = new MethodNode(SYN_PRIV_STAT, "oalgo$materialize", matDesc, null, null);
            LabelNode checkDef = new LabelNode(), retNull = new LabelNode();
            LabelNode tryS = new LabelNode(), tryE = new LabelNode(), catchH = new LabelNode();
            LabelNode closeTryS = new LabelNode(), closeTryE = new LabelNode(), closeCatch = new LabelNode(), afterClose = new LabelNode(), afterMap = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/Throwable"));
            m.tryCatchBlocks.add(new TryCatchBlockNode(closeTryS, closeTryE, closeCatch, "java/lang/Throwable"));
            InsnList il = m.instructions;
            // local 0=device, 1=uniforms, 2=deferred, 3=created, 4=name
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, GPU_SLICE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, checkDef));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(checkDef);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{GPU_DEV, "java/util/Map", "java/util/Map", "java/util/List", "java/lang/String"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SHADER_SNAP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));

            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SHADER_SNAP, "bytes", "()Ljava/nio/ByteBuffer;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            // GpuBuffer buf = device.createBuffer(() -> oalgo$bufLabel(name), 130, bytes.remaining());
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InvokeDynamicInsnNode(
                    "get", "(Ljava/lang/String;)Ljava/util/function/Supplier;", LMF,
                    Type.getType("()Ljava/lang/Object;"),
                    new Handle(Opcodes.H_INVOKESTATIC, INJ_FRAMES, "oalgo$bufLabel", "(Ljava/lang/String;)Ljava/lang/String;", false),
                    Type.getType("()Ljava/lang/String;")));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 130));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "remaining", "()I", false));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GPU_DEV, "createBuffer", "(Ljava/util/function/Supplier;IJ)L" + GPU_BUF + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));

            // try (MappedView view = buf.map(false, true)) { view.data().put(bytes.duplicate()); }
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GPU_BUF, "map", "(ZZ)L" + GPU_MAPPED + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(tryS);
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GPU_MAPPED, "data", "()Ljava/nio/ByteBuffer;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "duplicate", "()Ljava/nio/ByteBuffer;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "put", "(Ljava/nio/ByteBuffer;)Ljava/nio/ByteBuffer;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(tryE);
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFNULL, afterMap));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GPU_MAPPED, "close", "()V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, afterMap));

            Object[] mapLocals = new Object[]{GPU_DEV, "java/util/Map", "java/util/Map", "java/util/List", "java/lang/String", Opcodes.TOP, SHADER_SNAP, "java/nio/ByteBuffer", GPU_BUF, GPU_MAPPED};
            il.add(catchH);
            il.add(new FrameNode(Opcodes.F_FULL, mapLocals.length, mapLocals, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFNULL, afterClose));
            il.add(closeTryS);
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GPU_MAPPED, "close", "()V", false));
            il.add(closeTryE);
            il.add(new JumpInsnNode(Opcodes.GOTO, afterClose));

            Object[] catchLocals = new Object[]{GPU_DEV, "java/util/Map", "java/util/Map", "java/util/List", "java/lang/String", Opcodes.TOP, SHADER_SNAP, "java/nio/ByteBuffer", GPU_BUF, GPU_MAPPED, "java/lang/Throwable"};
            il.add(closeCatch);
            il.add(new FrameNode(Opcodes.F_FULL, catchLocals.length, catchLocals, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));
            il.add(afterClose);
            il.add(new FrameNode(Opcodes.F_FULL, catchLocals.length, catchLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(afterMap);
            il.add(new FrameNode(Opcodes.F_FULL, mapLocals.length, mapLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GPU_BUF, "slice", "()L" + GPU_SLICE + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(retNull);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{GPU_DEV, "java/util/Map", "java/util/Map", "java/util/List", "java/lang/String"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // Helper 4: private static GpuBufferSlice oalgo$resolve(GpuDevice, Map, Map, List, BindingRequest, String)
        String resDesc = "(L" + GPU_DEV + ";Ljava/util/Map;Ljava/util/Map;Ljava/util/List;L" + INJ_REQ + ";Ljava/lang/String;)L" + GPU_SLICE + ";";
        {
            MethodNode m = new MethodNode(SYN_PRIV_STAT, "oalgo$resolve", resDesc, null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INJ_FRAMES, "oalgo$materialize", matDesc, false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // Rewrite hasNamedBinding(String)Z
        {
            MethodNode m = reqMethod(cn, "hasNamedBinding", "(Ljava/lang/String;)Z");
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            LabelNode retFalse = new LabelNode(), checkDeferred = new LabelNode(), retTrue = new LabelNode();
            InsnList il = m.instructions;
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INJ_FRAMES, "currentRuntimeFrame", "()L" + INJ_SCOPE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_SCOPE, "closed", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_SCOPE, "uniforms", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, GPU_SLICE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, checkDeferred));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GPU_SLICE, "buffer", "()L" + GPU_BUF + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GPU_BUF, "isClosed", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(checkDeferred);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/String", INJ_SCOPE}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_SCOPE, "oalgo$deferred", "Ljava/util/Map;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_SCOPE, "oalgo$deferred", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
            il.add(retTrue);
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(retFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/String", INJ_SCOPE}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // Rewrite bindNamed(RenderPass, Set)V
        {
            MethodNode m = reqMethod(cn, "bindNamed", "(L" + RENDER_PASS + ";Ljava/util/Set;)V");
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            LabelNode notEmpty = new LabelNode(), loop = new LabelNode(), end = new LabelNode();
            LabelNode nullSlice = new LabelNode(), gotSlice = new LabelNode(), throwMissing = new LabelNode();
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, notEmpty));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(notEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{RENDER_PASS, "java/util/Set"}, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INJ_FRAMES, "currentRuntimeFrame", "()L" + INJ_SCOPE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            Object[] loopLocals = new Object[]{RENDER_PASS, "java/util/Set", INJ_SCOPE, "java/util/Iterator"};
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, nullSlice));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_SCOPE, "closed", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, nullSlice));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_SCOPE, "uniforms", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, GPU_SLICE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, gotSlice));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_SCOPE, "oalgo$deferred", "Ljava/util/Map;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, gotSlice));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_SCOPE, "owner", "L" + INJ_FRAMES + ";"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_FRAMES, "device", "L" + GPU_DEV + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_SCOPE, "uniforms", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_SCOPE, "oalgo$deferred", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_SCOPE, "oalgo$created", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INJ_FRAMES, "oalgo$materialize", matDesc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new JumpInsnNode(Opcodes.GOTO, gotSlice));

            Object[] nameLocals = new Object[]{RENDER_PASS, "java/util/Set", INJ_SCOPE, "java/util/Iterator", "java/lang/String"};
            il.add(nullSlice);
            il.add(new FrameNode(Opcodes.F_FULL, nameLocals.length, nameLocals, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            Object[] sliceLocals = new Object[]{RENDER_PASS, "java/util/Set", INJ_SCOPE, "java/util/Iterator", "java/lang/String", GPU_SLICE};
            il.add(gotSlice);
            il.add(new FrameNode(Opcodes.F_FULL, sliceLocals.length, sliceLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, throwMissing));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GPU_SLICE, "buffer", "()L" + GPU_BUF + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GPU_BUF, "isClosed", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, throwMissing));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RENDER_PASS, "setUniform", "(Ljava/lang/String;L" + GPU_SLICE + ";)V", true));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));

            il.add(throwMissing);
            il.add(new FrameNode(Opcodes.F_FULL, sliceLocals.length, sliceLocals, 0, new Object[0]));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("Missing native shader block "));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(end);
            il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Rewrite beginFrame()L...$Scope;
        {
            MethodNode m = reqMethod(cn, "beginFrame", "()L" + INJ_SCOPE + ";");
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            LabelNode notClosed = new LabelNode(), containsOk = new LabelNode(), noDefaults = new LabelNode();
            LabelNode tryS = new LabelNode(), tryE = new LabelNode(), catchH = new LabelNode(), afterTry = new LabelNode();
            LabelNode loop = new LabelNode(), loopEnd = new LabelNode(), notBorrowed = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/RuntimeException"));
            m.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/Error"));
            InsnList il = m.instructions;

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_FRAMES, "closed", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, notClosed));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("Native shader resource frame runtime is closed"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(notClosed);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{INJ_FRAMES}, 0, new Object[0]));
            // local 1: Set names
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_FRAMES, "service", "L" + INJ_SVC + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INJ_SVC, "frameUniformBlocks", "()Ljava/util/Set;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "(Ljava/util/Collection;)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_FRAMES, "layoutNames", "Ljava/util/function/Supplier;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Collection"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "addAll", "(Ljava/util/Collection;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new LdcInsnNode("Projection"));
            il.add(new LdcInsnNode("DynamicTransforms"));
            il.add(new LdcInsnNode("Globals"));
            il.add(new LdcInsnNode("Fog"));
            il.add(new LdcInsnNode("Lighting"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "of",
                    "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)Ljava/util/Set;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "removeAll", "(Ljava/util/Collection;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "copyOf", "(Ljava/util/Collection;)Ljava/util/Set;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));

            // local 2: Map captured
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_FRAMES, "blocks", "Ljava/util/function/Function;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Function", "apply", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "requireNonNull", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(Ljava/util/Map;)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "containsAll", "(Ljava/util/Collection;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, containsOk));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalArgumentException"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("Shader frame capture included unrequested native/global blocks"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(containsOk);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{INJ_FRAMES, "java/util/Set", "java/util/Map"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_FRAMES, "device", "L" + GPU_DEV + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "foundry/veil/api/client/render/shader/NativeShaderDefaults", "snapshot", "(L" + GPU_DEV + ";)Ljava/util/Optional;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, noDefaults));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new LdcInsnNode("VeilStandardDefaults"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(noDefaults);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{INJ_FRAMES, "java/util/Set", "java/util/Map"}, 0, new Object[0]));
            // local 3 = uniforms (HashMap), local 4 = created (ArrayList), local 5 = deferred (HashMap)
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(tryS);
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            Object[] loopLocals = new Object[]{INJ_FRAMES, "java/util/Set", "java/util/Map", "java/util/Map", "java/util/List", "java/util/Map", Opcodes.TOP, "java/util/Iterator"};
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, loopEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SHADER_SNAP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SHADER_SNAP, "isBorrowed", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, notBorrowed));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_FRAMES, "device", "L" + GPU_DEV + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GPU_DEV, "createCommandEncoder", "()L" + CMD_ENC + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SHADER_SNAP, "prepare", "(L" + CMD_ENC + ";)L" + GPU_SLICE + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));

            Object[] entryLocals = new Object[]{INJ_FRAMES, "java/util/Set", "java/util/Map", "java/util/Map", "java/util/List", "java/util/Map", Opcodes.TOP, "java/util/Iterator", "java/util/Map$Entry", "java/lang/String", SHADER_SNAP};
            il.add(notBorrowed);
            il.add(new FrameNode(Opcodes.F_FULL, entryLocals.length, entryLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));

            il.add(loopEnd);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{INJ_FRAMES, "java/util/Set", "java/util/Map", "java/util/Map", "java/util/List", "java/util/Map"}, 0, new Object[0]));
            // Frame frame = this.service.prepareFrame(device, textures, (req, name) -> oalgo$resolve(device, uniforms, deferred, created, req, name));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_FRAMES, "service", "L" + INJ_SVC + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_FRAMES, "device", "L" + GPU_DEV + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_FRAMES, "textures", "Lfoundry/veil/api/client/render/shader/texture/ShaderTextureSource$Context;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_FRAMES, "device", "L" + GPU_DEV + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InvokeDynamicInsnNode(
                    "apply", "(L" + GPU_DEV + ";Ljava/util/Map;Ljava/util/Map;Ljava/util/List;)Ljava/util/function/BiFunction;", LMF,
                    Type.getType("(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;"),
                    new Handle(Opcodes.H_INVOKESTATIC, INJ_FRAMES, "oalgo$resolve", resDesc, false),
                    Type.getType("(L" + INJ_REQ + ";Ljava/lang/String;)L" + GPU_SLICE + ";")));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INJ_SVC, "prepareFrame",
                    "(L" + GPU_DEV + ";Lfoundry/veil/api/client/render/shader/texture/ShaderTextureSource$Context;Ljava/util/function/BiFunction;)L" + INJ_FRAME + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InvokeDynamicInsnNode(
                    "close", "(Ljava/util/List;)Ljava/lang/AutoCloseable;", LMF,
                    Type.getType("()V"),
                    new Handle(Opcodes.H_INVOKESTATIC, INJ_FRAMES, "oalgo$closeAll", "(Ljava/util/List;)V", false),
                    Type.getType("()V")));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INJ_FRAME, "own", "(Ljava/lang/AutoCloseable;)L" + INJ_FRAME + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(tryE);
            il.add(new JumpInsnNode(Opcodes.GOTO, afterTry));

            il.add(catchH);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{INJ_FRAMES, "java/util/Set", "java/util/Map", "java/util/Map", "java/util/List", "java/util/Map"}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INJ_FRAMES, "oalgo$closeAll", "(Ljava/util/List;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(afterTry);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{INJ_FRAMES, "java/util/Set", "java/util/Map", "java/util/Map", "java/util/List", "java/util/Map", INJ_FRAME}, 0, new Object[0]));
            il.add(new TypeInsnNode(Opcodes.NEW, INJ_SCOPE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, INJ_FRAMES, "current", "L" + INJ_SCOPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, INJ_SCOPE, "<init>", "(L" + INJ_FRAMES + ";L" + INJ_SCOPE + ";L" + INJ_FRAME + ";Ljava/util/Map;)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, INJ_SCOPE, "oalgo$deferred", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, INJ_SCOPE, "oalgo$created", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, INJ_FRAMES, "current", "L" + INJ_SCOPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        addMarker(cn);
    }

    // V2: NativeShaderInjectionFrames$Scope
    private static void patchV2InjScope(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        if (!hasField(cn, "oalgo$deferred")) {
            cn.fields.add(new FieldNode(SYN_PKG, "oalgo$deferred", "Ljava/util/Map;", null, null));
        }
        if (!hasField(cn, "oalgo$created")) {
            cn.fields.add(new FieldNode(SYN_PKG, "oalgo$created", "Ljava/util/List;", null, null));
        }
        addMarker(cn);
    }

    // V3: VeilShaderBufferCache
    private static void patchV3BufCache(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String layout = "foundry/veil/api/client/render/VeilShaderBufferLayout";
        String block = "foundry/veil/api/client/render/shader/block/ShaderBlock";
        String impl = "foundry/veil/impl/client/render/shader/block/LayoutShaderBlockImpl";
        String state = "foundry/veil/impl/client/render/pipeline/VeilShaderBlockState";

        // getBlock: check values.get(layout) BEFORE validate(layout)
        MethodNode gb = reqMethod(cn, "getBlock", "(L" + layout + ";)L" + block + ";");
        LabelNode miss = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "values", "Ljava/util/Map;"));
        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        g.add(new TypeInsnNode(Opcodes.CHECKCAST, block));
        g.add(new VarInsnNode(Opcodes.ASTORE, 2));
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new InsnNode(Opcodes.ARETURN));
        insertHeadGuard(gb, g, miss, new Object[]{cn.name, layout});

        // unbind: check values.get(layout) BEFORE validate(layout)
        MethodNode ub = reqMethod(cn, "unbind", "(L" + layout + ";)V");
        ub.instructions.clear();
        ub.tryCatchBlocks.clear();
        ub.localVariables = null;
        LabelNode notCached = new LabelNode();
        InsnList il = ub.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "values", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, impl));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, notCached));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "state", "L" + state + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, state, "unbind", "(L" + block + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(notCached);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, layout}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "validate", "(L" + layout + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn);
    }

    // V4: QuasarParticleHandler
    private static void patchV4Quasar(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String stage = "foundry/veil/api/event/VeilRenderLevelStageEvent$Stage";
        String ctx = "foundry/veil/api/event/VeilRenderLevelStageEvent$Context";

        // 1. lambda$init$0: after discard(ctx.levelRenderer()), return early if getEmitterCount() == 0
        MethodNode l0 = reqMethod(cn, "lambda$init$0", "(L" + stage + ";L" + ctx + ";)V");
        MethodInsnNode discardCall = null;
        for (AbstractInsnNode n = l0.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("discard")) {
                discardCall = mi;
                break;
            }
        }
        if (discardCall == null) throw new IllegalStateException("Missing discard() in QuasarParticleHandler.lambda$init$0");
        LabelNode hasEmitters = new LabelNode();
        InsnList g1 = new InsnList();
        g1.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "foundry/veil/api/client/render/VeilRenderSystem", "renderer", "()L" + VEIL_RENDERER + ";", false));
        g1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEIL_RENDERER, "getParticleManager", "()Lfoundry/veil/api/quasar/particle/ParticleSystemManager;", false));
        g1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "foundry/veil/api/quasar/particle/ParticleSystemManager", "getEmitterCount", "()I", false));
        g1.add(new JumpInsnNode(Opcodes.IFNE, hasEmitters));
        g1.add(new InsnNode(Opcodes.RETURN));
        g1.add(hasEmitters);
        g1.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{stage, ctx}, 0, new Object[0]));
        l0.instructions.insert(discardCall, g1);

        // 2. renderPending: after `if (list == null) return;`, also check `if (list.isEmpty()) return;`
        MethodNode rp = reqMethod(cn, "renderPending", "(L" + ctx + ";)V");
        AbstractInsnNode retAfterNull = null;
        for (AbstractInsnNode n = rp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                AbstractInsnNode nxt = nextReal(ji.getNext());
                if (nxt != null && nxt.getOpcode() == Opcodes.RETURN) {
                    retAfterNull = nxt;
                    break;
                }
            }
        }
        if (retAfterNull == null) throw new IllegalStateException("Missing null check in QuasarParticleHandler.renderPending");
        // Insert after the target of IFNONNULL (right after retAfterNull's label/frame)
        AbstractInsnNode afterNullCheck = nextReal(retAfterNull.getNext());
        LabelNode nonEmpty = new LabelNode();
        InsnList g2 = new InsnList();
        g2.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        g2.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
        g2.add(new InsnNode(Opcodes.RETURN));
        g2.add(nonEmpty);
        g2.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{ctx, "java/util/List"}, 0, new Object[0]));
        rp.instructions.insertBefore(afterNullCheck, g2);

        addMarker(cn);
    }

    // V5: VeilBloomRenderer (preserves oalgo$bloomLazyV1 & tryEnable())
    private static void patchV5Bloom(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        addIrisProbe(cn);
        MethodNode acq = reqMethod(cn, "acquire", "()Lfoundry/veil/api/client/render/rendertype/NativeRenderTypeOutput$Target;");
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isIrisShaderPackInUse", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.ACONST_NULL));
        g.add(new InsnNode(Opcodes.ARETURN));
        insertHeadGuard(acq, g, cont, new Object[0]);
        addMarker(cn);
    }

    // V6: NativeDynamicBuffers
    private static void patchV6DynBuf(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        addIrisProbe(cn);

        // public static boolean oalgo$hasActiveOit()Z
        {
            MethodNode m = new MethodNode(SYN_PUB_STAT, "oalgo$hasActiveOit", "()Z", null, null);
            LabelNode retFalse = new LabelNode();
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DYN_BUFS, "current", "L" + DYN_SCOPE + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, DYN_SCOPE, "world", "L" + DYN_WORLD + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DYN_WORLD, "hasOit", "()Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // beginWorld(GpuTextureView, GpuTextureView, boolean): fast-path when manager == null || manager.getActiveBuffers() == 0
        String tv = "com/mojang/renderpearl/api/textures/GpuTextureView";
        {
            MethodNode bw = reqMethod(cn, "beginWorld", "(L" + tv + ";L" + tv + ";Z)L" + DYN_SCOPE + ";");
            LabelNode idlePath = new LabelNode(), activePath = new LabelNode();
            InsnList g = new InsnList();
            g.add(new FieldInsnNode(Opcodes.GETSTATIC, DYN_BUFS, "manager", "L" + DYN_MGR + ";"));
            g.add(new VarInsnNode(Opcodes.ASTORE, 3));
            g.add(new VarInsnNode(Opcodes.ALOAD, 3));
            g.add(new JumpInsnNode(Opcodes.IFNULL, idlePath));
            g.add(new VarInsnNode(Opcodes.ALOAD, 3));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DYN_MGR, "getActiveBuffers", "()I", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, activePath));
            g.add(idlePath);
            g.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{tv, tv, Opcodes.INTEGER}, 0, new Object[0]));
            g.add(new TypeInsnNode(Opcodes.NEW, DYN_SCOPE));
            g.add(new InsnNode(Opcodes.DUP));
            g.add(new FieldInsnNode(Opcodes.GETSTATIC, DYN_BUFS, "current", "L" + DYN_SCOPE + ";"));
            g.add(new InsnNode(Opcodes.ACONST_NULL));
            g.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DYN_SCOPE, "<init>", "(L" + DYN_SCOPE + ";L" + DYN_WORLD + ";)V", false));
            g.add(new InsnNode(Opcodes.DUP));
            g.add(new FieldInsnNode(Opcodes.PUTSTATIC, DYN_BUFS, "current", "L" + DYN_SCOPE + ";"));
            g.add(new InsnNode(Opcodes.ARETURN));
            insertHeadGuard(bw, g, activePath, new Object[]{tv, tv, Opcodes.INTEGER});
        }

        // select(CommandEncoder, RenderPassDescriptor): after `current.world.mask() != 0`, reject Iris shader pack or DH pass label
        {
            MethodNode sel = reqMethod(cn, "select", "(L" + CMD_ENC + ";L" + RPD + ";)L" + DYN_BUFS + "$Selection;");
            // Locate the first `astore 2` (storing `DynamicBufferManager$World` right after mask != 0 guard)
            AbstractInsnNode storeWorld = null;
            for (AbstractInsnNode n = sel.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                    storeWorld = n;
                    break;
                }
            }
            if (storeWorld == null) throw new IllegalStateException("Missing astore 2 in NativeDynamicBuffers.select");
            LabelNode retNull = new LabelNode(), allowPass = new LabelNode();
            InsnList g = new InsnList();
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DYN_BUFS, "oalgo$isIrisShaderPackInUse", "()Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, retNull));
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RPD, "label", "()Ljava/util/function/Supplier;", false));
            g.add(new VarInsnNode(Opcodes.ASTORE, 3));
            g.add(new VarInsnNode(Opcodes.ALOAD, 3));
            g.add(new JumpInsnNode(Opcodes.IFNULL, allowPass));
            g.add(new VarInsnNode(Opcodes.ALOAD, 3));
            g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            g.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            g.add(new VarInsnNode(Opcodes.ASTORE, 4));
            g.add(new VarInsnNode(Opcodes.ALOAD, 4));
            g.add(new JumpInsnNode(Opcodes.IFNULL, allowPass));
            g.add(new VarInsnNode(Opcodes.ALOAD, 4));
            g.add(new LdcInsnNode("DH"));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFEQ, allowPass));
            g.add(retNull);
            g.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{CMD_ENC, RPD, DYN_WORLD}, 0, new Object[0]));
            g.add(new InsnNode(Opcodes.ACONST_NULL));
            g.add(new InsnNode(Opcodes.ARETURN));
            g.add(allowPass);
            FrameNode allowFrame = new FrameNode(Opcodes.F_FULL, 3, new Object[]{CMD_ENC, RPD, DYN_WORLD}, 0, new Object[0]);
            g.add(allowFrame);
            sel.instructions.insert(storeWorld, g);
            // Convert the next original F_APPEND [DYN_WORLD] frame (was relative to 2-local initial frame) to F_SAME
            for (AbstractInsnNode n = allowFrame.getNext(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn) {
                    if (fn.type == Opcodes.F_APPEND && fn.local != null && fn.local.size() == 1
                            && DYN_WORLD.equals(fn.local.get(0))) {
                        fn.type = Opcodes.F_SAME;
                        fn.local = null;
                        break;
                    }
                    throw new IllegalStateException("Unexpected next frame in NativeDynamicBuffers.select: type=" + fn.type + " local=" + fn.local);
                }
            }
        }

        addMarker(cn);
    }

    // V7: NativeDynamicLevelRendererMixin (@Mixin - NO synthetic members!)
    private static void patchV7DynBufMixin(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "veil$compose",
                "(Lnet/minecraft/client/renderer/chunk/ChunkSectionsToRender;"
                        + "Lnet/minecraft/client/renderer/feature/FeatureRenderDispatcher$PreparedFrame;"
                        + "ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (callsMethod(mn, DYN_BUFS, "oalgo$hasActiveOit", "()Z")) return;
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DYN_BUFS, "oalgo$hasActiveOit", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        insertHeadGuard(mn, g, cont, new Object[]{
                cn.name,
                "net/minecraft/client/renderer/chunk/ChunkSectionsToRender",
                "net/minecraft/client/renderer/feature/FeatureRenderDispatcher$PreparedFrame",
                Opcodes.INTEGER,
                "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"
        });
    }

    // V8: NativeGlslNodeWriter (100% disjoint from patch_sable_veil_glsl_writer_26_4.py's 6 methods!)
    private static void patchV8GlslWriter(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        // Helper for visitConstant DECIMAL branch: oalgo$appendDecimal(StringBuilder, int, boolean)
        {
            MethodNode h = new MethodNode(SYN_PRIV_STAT, "oalgo$appendDecimal", "(Ljava/lang/StringBuilder;IZ)V", null, null);
            LabelNode unsigned = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFEQ, unsigned));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(unsigned);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/lang/StringBuilder", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "toUnsignedString", "(I)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        // 1. visitForLoop: null-guard getInit() and getCondition() in-place (preserves exact String constants)
        {
            MethodNode m = reqMethod(cn, "visitForLoop", "(L" + GLSL_FOR + ";)L" + GLSL_VIS + ";");
            MethodInsnNode getInit = null, getCond = null;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(GLSL_FOR)) {
                    if (mi.name.equals("getInit")) getInit = mi;
                    else if (mi.name.equals("getCondition")) getCond = mi;
                }
            }
            if (getInit == null || getCond == null) {
                throw new IllegalStateException("Missing getInit/getCondition in NativeGlslNodeWriter.visitForLoop");
            }
            // Locate aload_1 before getInit and the 2nd trimSemicolon after getInit
            AbstractInsnNode initStart = prevReal(getInit.getPrevious());
            AbstractInsnNode initEnd = getInit;
            int trims = 0;
            while (initEnd != null && trims < 2) {
                initEnd = initEnd.getNext();
                if (initEnd instanceof MethodInsnNode mi && mi.owner.equals(GLSL_WRITER) && mi.name.equals("trimSemicolon")) {
                    trims++;
                }
            }
            if (initStart == null || trims != 2) throw new IllegalStateException("Unexpected init sequence in visitForLoop");
            LabelNode skipInit = new LabelNode();
            InsnList gi = new InsnList();
            gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GLSL_FOR, "getInit", "()L" + GLSL_NODE + ";", false));
            gi.add(new JumpInsnNode(Opcodes.IFNULL, skipInit));
            m.instructions.insertBefore(initStart, gi);
            InsnList ai = new InsnList();
            ai.add(skipInit);
            ai.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{GLSL_WRITER, GLSL_FOR, GLSL_WRITER}, 0, new Object[0]));
            m.instructions.insert(initEnd, ai);

            // Locate aload_1 before getCondition and the trimSemicolon after getCondition
            AbstractInsnNode condStart = prevReal(getCond.getPrevious());
            AbstractInsnNode condEnd = getCond;
            while (condEnd != null && !(condEnd instanceof MethodInsnNode mi && mi.owner.equals(GLSL_WRITER) && mi.name.equals("trimSemicolon"))) {
                condEnd = condEnd.getNext();
            }
            if (condStart == null || condEnd == null) throw new IllegalStateException("Unexpected cond sequence in visitForLoop");
            LabelNode skipCond = new LabelNode();
            InsnList gc = new InsnList();
            gc.add(new VarInsnNode(Opcodes.ALOAD, 1));
            gc.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GLSL_FOR, "getCondition", "()L" + GLSL_NODE + ";", false));
            gc.add(new JumpInsnNode(Opcodes.IFNULL, skipCond));
            m.instructions.insertBefore(condStart, gc);
            InsnList ac = new InsnList();
            ac.add(skipCond);
            FrameNode condFrame = new FrameNode(Opcodes.F_FULL, 3, new Object[]{GLSL_WRITER, GLSL_FOR, GLSL_WRITER}, 0, new Object[0]);
            ac.add(condFrame);
            m.instructions.insert(condEnd, ac);
            // Convert the next original F_APPEND [GLSL_WRITER] frame (was relative to 2-local initial frame) to F_SAME
            for (AbstractInsnNode n = condFrame.getNext(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn) {
                    if (fn.type == Opcodes.F_APPEND && fn.local != null && fn.local.size() == 1
                            && GLSL_WRITER.equals(fn.local.get(0))) {
                        fn.type = Opcodes.F_SAME;
                        fn.local = null;
                        break;
                    }
                    throw new IllegalStateException("Unexpected next frame in NativeGlslNodeWriter.visitForLoop: type=" + fn.type + " local=" + fn.local);
                }
            }
        }

        // 2. visitSpecifiedType: also suppress "struct " for StorageType.IN and StorageType.OUT
        {
            MethodNode m = reqMethod(cn, "visitSpecifiedType", "(Lio/github/ocelot/glslprocessor/api/grammar/GlslSpecifiedType;)V");
            FieldInsnNode bufField = null;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && fi.owner.equals(GLSL_STOR) && fi.name.equals("BUFFER")) {
                    bufField = fi;
                    break;
                }
            }
            if (bufField == null) throw new IllegalStateException("Missing StorageType.BUFFER in visitSpecifiedType");
            AbstractInsnNode jBuf = nextReal(bufField.getNext());
            // Find label for iconst_1 (from UNIFORM's if_acmpeq)
            FieldInsnNode uniField = null;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && fi.owner.equals(GLSL_STOR) && fi.name.equals("UNIFORM")) {
                    uniField = fi;
                    break;
                }
            }
            AbstractInsnNode jUni = uniField != null ? nextReal(uniField.getNext()) : null;
            if (!(jBuf instanceof JumpInsnNode jb && jb.getOpcode() == Opcodes.IF_ACMPNE)
                    || !(jUni instanceof JumpInsnNode ju && ju.getOpcode() == Opcodes.IF_ACMPEQ)) {
                throw new IllegalStateException("Unexpected StorageType branch in visitSpecifiedType");
            }
            LabelNode isBlockLabel = ju.label;
            LabelNode notBlockLabel = jb.label;
            jb.setOpcode(Opcodes.IF_ACMPEQ);
            jb.label = isBlockLabel;
            InsnList extra = new InsnList();
            extra.add(new VarInsnNode(Opcodes.ALOAD, 5));
            extra.add(new FieldInsnNode(Opcodes.GETSTATIC, GLSL_STOR, "IN", "L" + GLSL_STOR + ";"));
            extra.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, isBlockLabel));
            extra.add(new VarInsnNode(Opcodes.ALOAD, 5));
            extra.add(new FieldInsnNode(Opcodes.GETSTATIC, GLSL_STOR, "OUT", "L" + GLSL_STOR + ";"));
            extra.add(new JumpInsnNode(Opcodes.IF_ACMPNE, notBlockLabel));
            m.instructions.insert(jb, extra);
        }

        // 3. visitArraySuffix: loop multi-dimensional arrays + call trimSemicolon()
        {
            MethodNode m = reqMethod(cn, "visitArraySuffix", "(L" + GLSL_SPEC + ";)V");
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            LabelNode loop = new LabelNode(), noSize = new LabelNode(), next = new LabelNode(), done = new LabelNode();
            InsnList il = m.instructions;
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{GLSL_WRITER, GLSL_SPEC}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, GLSL_ARR));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, GLSL_ARR));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GLSL_ARR, "getSize", "()L" + GLSL_NODE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, noSize));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GLSL_WRITER, "builder", "Ljava/lang/StringBuilder;"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 91));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GLSL_WRITER, "inline", "()L" + GLSL_WRITER + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GLSL_NODE, "visit", "(L" + GLSL_VIS + ";)V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GLSL_WRITER, "trimSemicolon", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GLSL_WRITER, "builder", "Ljava/lang/StringBuilder;"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 93));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, next));

            il.add(noSize);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{GLSL_WRITER, GLSL_SPEC, GLSL_ARR}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GLSL_WRITER, "builder", "Ljava/lang/StringBuilder;"));
            il.add(new LdcInsnNode("[]"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(next);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{GLSL_WRITER, GLSL_SPEC, GLSL_ARR}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GLSL_ARR, "getSpecifier", "()L" + GLSL_SPEC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));

            il.add(done);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{GLSL_WRITER, GLSL_SPEC}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 4. visitConstant: OCTAL ifle -> ifeq; DECIMAL append(I) -> oalgo$appendDecimal(sb, value, node.signed())
        {
            MethodNode m = reqMethod(cn, "visitConstant", "(Lio/github/ocelot/glslprocessor/api/node/constant/GlslConstantNode;)V");
            int octalFixed = 0, decFixed = 0;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Integer") && mi.name.equals("toOctalString")) {
                    // Walk backward to find IFLE (from `value > 0 ? "0" : ""`)
                    AbstractInsnNode back = n.getPrevious();
                    while (back != null) {
                        if (back instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFLE) {
                            ji.setOpcode(Opcodes.IFEQ);
                            octalFixed++;
                            break;
                        }
                        back = back.getPrevious();
                    }
                } else if (n instanceof MethodInsnNode mi
                        && mi.owner.equals("java/lang/StringBuilder")
                        && mi.name.equals("append")
                        && mi.desc.equals("(I)Ljava/lang/StringBuilder;")) {
                    AbstractInsnNode popNode = nextReal(mi.getNext());
                    if (popNode == null || popNode.getOpcode() != Opcodes.POP) {
                        throw new IllegalStateException("Expected POP after StringBuilder.append(I) in visitConstant");
                    }
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GLSL_INT, "signed", "()Z", false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GLSL_WRITER, "oalgo$appendDecimal", "(Ljava/lang/StringBuilder;IZ)V", false));
                    m.instructions.insertBefore(mi, rep);
                    m.instructions.remove(mi);
                    m.instructions.remove(popNode);
                    decFixed++;
                    break;
                }
            }
            if (octalFixed != 1 || decFixed != 1) {
                throw new IllegalStateException("visitConstant patch mismatch: octal=" + octalFixed + " dec=" + decFixed);
            }
        }

        // 5. visitTypeQualifier: call trimSemicolon() after layout expr.visit(inline)
        {
            MethodNode m = reqMethod(cn, "visitTypeQualifier", "(Lio/github/ocelot/glslprocessor/api/grammar/GlslTypeQualifier;)V");
            int hits = 0;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(GLSL_NODE) && mi.name.equals("visit")) {
                    InsnList add = new InsnList();
                    add.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GLSL_WRITER, "trimSemicolon", "()V", false));
                    m.instructions.insert(mi, add);
                    hits++;
                    break;
                }
            }
            if (hits != 1) throw new IllegalStateException("Expected 1 GlslNode.visit in visitTypeQualifier, found " + hits);
        }

        addMarker(cn);
    }

    // V9: NativeShaderIncludes
    private static void patchV9ShaderInc(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        // private static boolean oalgo$isPragmaOnce(String arg)
        {
            MethodNode h = new MethodNode(SYN_PRIV_STAT, "oalgo$isPragmaOnce", "(Ljava/lang/String;)Z", null, null);
            LabelNode noSlash = new LabelNode(), noBlk = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("//"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(Ljava/lang/String;)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFLT, noSlash));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(noSlash);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("/*"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(Ljava/lang/String;)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFLT, noBlk));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(noBlk);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[0]));
            il.add(new LdcInsnNode("once"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "trim", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        MethodNode prot = reqMethod(cn, "protect", "(Ljava/lang/String;)Ljava/lang/String;");
        int hits = 0;
        for (AbstractInsnNode n = prot.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "once".equals(ldc.cst)) {
                AbstractInsnNode eq = nextReal(ldc.getNext());
                if (eq instanceof MethodInsnNode mi && mi.owner.equals("java/lang/String") && mi.name.equals("equals")) {
                    prot.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isPragmaOnce", "(Ljava/lang/String;)Z", false));
                    prot.instructions.remove(ldc);
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 \"once\".equals in NativeShaderIncludes.protect, found " + hits);
        addMarker(cn);
    }

    // V10: VeilRenderer
    private static void patchV10VeilRenderer(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        cn.fields.add(new FieldNode(SYN_PRIV_FIN, "oalgo$camPool", "Ljava/util/ArrayDeque;", null, null));

        // Init pool in <init>
        MethodNode ctor = null;
        for (MethodNode m : cn.methods) if ("<init>".equals(m.name)) { ctor = m; break; }
        if (ctor == null) throw new IllegalStateException("Missing <init> in VeilRenderer");
        int ctorRets = 0;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList init = new InsnList();
                init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                init.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayDeque"));
                init.add(new InsnNode(Opcodes.DUP));
                init.add(new InsnNode(Opcodes.ICONST_4));
                init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayDeque", "<init>", "(I)V", false));
                init.add(new FieldInsnNode(Opcodes.PUTFIELD, VEIL_RENDERER, "oalgo$camPool", "Ljava/util/ArrayDeque;"));
                ctor.instructions.insertBefore(n, init);
                ctorRets++;
            }
        }
        if (ctorRets == 0) throw new IllegalStateException("No RETURN in VeilRenderer.<init>");

        // private CameraMatrices oalgo$borrowCam()
        {
            MethodNode m = new MethodNode(SYN_PRIV, "oalgo$borrowCam", "()L" + CAM_MAT + ";", null, null);
            LabelNode alloc = new LabelNode();
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEIL_RENDERER, "oalgo$camPool", "Ljava/util/ArrayDeque;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "pollFirst", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, CAM_MAT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, alloc));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(alloc);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{VEIL_RENDERER}, 0, new Object[0]));
            il.add(new TypeInsnNode(Opcodes.NEW, CAM_MAT));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CAM_MAT, "<init>", "()V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // private void oalgo$returnCam(CameraMatrices)
        {
            MethodNode m = new MethodNode(SYN_PRIV, "oalgo$returnCam", "(L" + CAM_MAT + ";)V", null, null);
            LabelNode done = new LabelNode();
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEIL_RENDERER, "oalgo$camPool", "Ljava/util/ArrayDeque;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "size", "()I", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEIL_RENDERER, "oalgo$camPool", "Ljava/util/ArrayDeque;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "offerFirst", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{VEIL_RENDERER, CAM_MAT}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // Replace `new CameraMatrices; dup; invokespecial <init>` in enterNativeShaderView
        MethodNode enter = reqMethod(cn, "enterNativeShaderView",
                "(Lfoundry/veil/impl/client/render/shader/injection/NativeShaderViews$View;)"
                        + "Lfoundry/veil/impl/client/render/shader/injection/NativeShaderViews$State;");
        int newHits = 0;
        for (AbstractInsnNode n = enter.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(CAM_MAT)) {
                AbstractInsnNode dup = nextReal(ti.getNext());
                AbstractInsnNode init = dup != null ? nextReal(dup.getNext()) : null;
                if (dup != null && dup.getOpcode() == Opcodes.DUP
                        && init instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals(CAM_MAT) && mi.name.equals("<init>")) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VEIL_RENDERER, "oalgo$borrowCam", "()L" + CAM_MAT + ";", false));
                    enter.instructions.insertBefore(ti, rep);
                    removeRange(enter.instructions, ti, init);
                    newHits++;
                    break;
                }
            }
        }
        if (newHits != 1) throw new IllegalStateException("Expected 1 new CameraMatrices in enterNativeShaderView, found " + newHits);

        // Return backup to pool after guiInfo.restore(...) in lambda$enterNativeShaderView$0
        MethodNode lam = reqMethod(cn, "lambda$enterNativeShaderView$0",
                "(L" + CAM_MAT + ";Lfoundry/veil/api/client/render/GuiInfo$State;)V");
        int retHits = 0;
        for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("foundry/veil/api/client/render/GuiInfo")
                    && mi.name.equals("restore")) {
                InsnList ret = new InsnList();
                ret.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ret.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ret.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VEIL_RENDERER, "oalgo$returnCam", "(L" + CAM_MAT + ";)V", false));
                lam.instructions.insert(mi, ret);
                retHits++;
            }
        }
        if (retHits != 2) throw new IllegalStateException("Expected 2 guiInfo.restore calls in lambda$enterNativeShaderView$0, found " + retHits);
        addMarker(cn);
    }

    // V11: CameraMatrices
    private static void patchV11CamMat(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        cn.fields.add(new FieldNode(SYN_PRIV_FIN, "oalgo$tmpMat4", "Lorg/joml/Matrix4f;", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_FIN, "oalgo$tmpVec3", "Lorg/joml/Vector3f;", null, null));

        MethodNode ctor = reqMethod(cn, "<init>", "()V");
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList init = new InsnList();
                init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Matrix4f"));
                init.add(new InsnNode(Opcodes.DUP));
                init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Matrix4f", "<init>", "()V", false));
                init.add(new FieldInsnNode(Opcodes.PUTFIELD, CAM_MAT, "oalgo$tmpMat4", "Lorg/joml/Matrix4f;"));
                init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector3f"));
                init.add(new InsnNode(Opcodes.DUP));
                init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector3f", "<init>", "()V", false));
                init.add(new FieldInsnNode(Opcodes.PUTFIELD, CAM_MAT, "oalgo$tmpVec3", "Lorg/joml/Vector3f;"));
                ctor.instructions.insertBefore(n, init);
            }
        }

        // extractPlanes: replace 2x `new Vector3f()` with `this.oalgo$tmpVec3`
        MethodNode ep = reqMethod(cn, "extractPlanes", "()V");
        int vecHits = 0;
        for (AbstractInsnNode n = ep.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("org/joml/Vector3f")) {
                AbstractInsnNode dup = nextReal(ti.getNext());
                AbstractInsnNode init = dup != null ? nextReal(dup.getNext()) : null;
                if (dup != null && dup.getOpcode() == Opcodes.DUP
                        && init instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals("org/joml/Vector3f") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    next = init.getNext();
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, CAM_MAT, "oalgo$tmpVec3", "Lorg/joml/Vector3f;"));
                    ep.instructions.insertBefore(ti, rep);
                    removeRange(ep.instructions, ti, init);
                    vecHits++;
                }
            }
            n = next;
        }
        if (vecHits != 2) throw new IllegalStateException("Expected 2 new Vector3f() in CameraMatrices.extractPlanes, found " + vecHits);

        // update(Matrix4fc, Matrix4fc, Matrix4fc, DDD): replace `new Matrix4f()` with `this.oalgo$tmpMat4`
        MethodNode up = reqMethod(cn, "update", "(Lorg/joml/Matrix4fc;Lorg/joml/Matrix4fc;Lorg/joml/Matrix4fc;DDD)V");
        int matHits = 0;
        for (AbstractInsnNode n = up.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("org/joml/Matrix4f")) {
                AbstractInsnNode dup = nextReal(ti.getNext());
                AbstractInsnNode init = dup != null ? nextReal(dup.getNext()) : null;
                if (dup != null && dup.getOpcode() == Opcodes.DUP
                        && init instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals("org/joml/Matrix4f") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    next = init.getNext();
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, CAM_MAT, "oalgo$tmpMat4", "Lorg/joml/Matrix4f;"));
                    up.instructions.insertBefore(ti, rep);
                    removeRange(up.instructions, ti, init);
                    matHits++;
                }
            }
            n = next;
        }
        if (matHits != 1) throw new IllegalStateException("Expected 1 new Matrix4f() in CameraMatrices.update, found " + matHits);
        addMarker(cn);
    }

    // V12: NativeDynamicCoverage$Frame
    private static void patchV12CovFrame(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$INIT_BUF", "Ljava/nio/ByteBuffer;", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList ci = new InsnList();
        ci.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/ByteBuffer", "allocateDirect", "(I)Ljava/nio/ByteBuffer;", false));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/ByteOrder", "nativeOrder", "()Ljava/nio/ByteOrder;", false));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "order", "(Ljava/nio/ByteOrder;)Ljava/nio/ByteBuffer;", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$INIT_BUF", "Ljava/nio/ByteBuffer;"));
        cl.instructions.insert(ci);

        MethodNode init = reqMethod(cn, "initialize",
                "(L" + CMD_ENC + ";Ljava/util/function/Function;Lcom/mojang/renderpearl/api/textures/GpuTextureView;Ljava/util/Optional;)V");
        int hits = 0;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 16) {
                AbstractInsnNode m1 = nextReal(ii.getNext());
                AbstractInsnNode m2 = m1 != null ? nextReal(m1.getNext()) : null;
                AbstractInsnNode m3 = m2 != null ? nextReal(m2.getNext()) : null;
                if (m1 instanceof MethodInsnNode mi1 && mi1.name.equals("allocateDirect")
                        && m2 instanceof MethodInsnNode mi2 && mi2.name.equals("nativeOrder")
                        && m3 instanceof MethodInsnNode mi3 && mi3.name.equals("order")) {
                    InsnList rep = new InsnList();
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$INIT_BUF", "Ljava/nio/ByteBuffer;"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "clear", "()Ljava/nio/ByteBuffer;", false));
                    init.instructions.insertBefore(ii, rep);
                    removeRange(init.instructions, ii, m3);
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 allocateDirect(16) in NativeDynamicCoverage$Frame.initialize, found " + hits);
        addMarker(cn);
    }

    // ================================================================== PART II: SABLE
    // S1: SableNativeWorldShaders
    private static void patchS1WorldShaders(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        cn.fields.add(new FieldNode(SYN_PRIV_STAT, "oalgo$freeHookRegistered", "Z", null, null));

        // private static void oalgo$onFreeNativeResources()V
        {
            MethodNode m = new MethodNode(SYN_PRIV_STAT, "oalgo$onFreeNativeResources", "()V", null, null);
            LabelNode noWater = new LabelNode();
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT, "WATER_OCCLUSION_RENDERER", "L" + WATER_OCC + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, noWater));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WATER_OCC, "close", "()V", false));
            il.add(noWater);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_SHADOWS, "reload", "()V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SL_RENDERER, "free", "()V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // 1. lambda$register$1(RenderPipeline)Z: gate on SableSkyLightShadows.isEnabled()
        MethodNode pred = reqMethod(cn, "lambda$register$1", "(Lcom/mojang/blaze3d/pipeline/RenderPipeline;)Z");
        LabelNode enabledLbl = new LabelNode();
        InsnList g = new InsnList();
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_SHADOWS, "isEnabled", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, enabledLbl));
        g.add(new InsnNode(Opcodes.ICONST_0));
        g.add(new InsnNode(Opcodes.IRETURN));
        insertHeadGuard(pred, g, enabledLbl, new Object[]{"com/mojang/blaze3d/pipeline/RenderPipeline"});

        // 2. register(Supplier, Supplier): register FreeNativeResourcesEvent shutdown hook
        MethodNode reg = reqMethod(cn, "register", "(Ljava/util/function/Supplier;Ljava/util/function/Supplier;)V");
        int rets = 0;
        for (AbstractInsnNode n = reg.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                LabelNode already = new LabelNode();
                InsnList hook = new InsnList();
                hook.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_SHADERS, "oalgo$freeHookRegistered", "Z"));
                hook.add(new JumpInsnNode(Opcodes.IFNE, already));
                hook.add(new InsnNode(Opcodes.ICONST_1));
                hook.add(new FieldInsnNode(Opcodes.PUTSTATIC, SABLE_SHADERS, "oalgo$freeHookRegistered", "Z"));
                hook.add(new FieldInsnNode(Opcodes.GETSTATIC, "foundry/veil/platform/VeilEventPlatform", "INSTANCE", "Lfoundry/veil/platform/VeilEventPlatform;"));
                hook.add(new InvokeDynamicInsnNode(
                        "onFree", "()Lfoundry/veil/api/event/FreeNativeResourcesEvent;", LMF,
                        Type.getType("()V"),
                        new Handle(Opcodes.H_INVOKESTATIC, SABLE_SHADERS, "oalgo$onFreeNativeResources", "()V", false),
                        Type.getType("()V")));
                hook.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "foundry/veil/platform/VeilEventPlatform", "onFreeNativeResources", "(Lfoundry/veil/api/event/FreeNativeResourcesEvent;)V", true));
                hook.add(already);
                hook.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/util/function/Supplier", "java/util/function/Supplier"}, 0, new Object[0]));
                reg.instructions.insertBefore(n, hook);
                rets++;
            }
        }
        if (rets != 1) throw new IllegalStateException("Expected 1 RETURN in SableNativeWorldShaders.register, found " + rets);
        addMarker(cn);
    }

    // S2: SableDynamicSkyLightShadowPreProcessor
    private static void patchS2SkyPreproc(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode mn = reqMethod(cn, "modify",
                "(Lfoundry/veil/api/client/render/shader/processor/ShaderPreProcessor$Context;"
                        + "Lio/github/ocelot/glslprocessor/api/node/GlslTree;)V");
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_SHADOWS, "isEnabled", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        insertHeadGuard(mn, g, cont, new Object[]{
                cn.name,
                "foundry/veil/api/client/render/shader/processor/ShaderPreProcessor$Context",
                "io/github/ocelot/glslprocessor/api/node/GlslTree"
        });
        addMarker(cn);
    }

    // S3: SableSkyLightShadows
    private static void patchS3SkyShadows(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        cn.fields.add(new FieldNode(SYN_PRIV_STAT, "oalgo$solidVa", "L" + VERT_ARR + ";", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT, "oalgo$cutoutVa", "L" + VERT_ARR + ";", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT, "oalgo$buf", "L" + BBB + ";", null, null));
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$IDENTITY", "Lorg/joml/Matrix4f;", null, null));

        MethodNode cl = ensureClinit(cn);
        InsnList ci = new InsnList();
        ci.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Matrix4f"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Matrix4f", "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_SHADOWS, "oalgo$IDENTITY", "Lorg/joml/Matrix4f;"));
        cl.instructions.insert(ci);

        // 1. prepareFrame(): if (!enabled) { bindings = null; return; }
        {
            MethodNode pf = reqMethod(cn, "prepareFrame", "()V");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "enabled", "Z"));
            g.add(new JumpInsnNode(Opcodes.IFNE, cont));
            g.add(new InsnNode(Opcodes.ACONST_NULL));
            g.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_SHADOWS, "bindings", "L" + SKY_SHADOWS + "$Bindings;"));
            g.add(new InsnNode(Opcodes.RETURN));
            insertHeadGuard(pf, g, cont, new Object[0]);
        }

        // 2. closeTarget() (also called at offset 0 of reload()): close & null static batched resources
        {
            MethodNode ct = reqMethod(cn, "closeTarget", "()V");
            for (AbstractInsnNode n = ct.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    LabelNode l1 = new LabelNode(), l2 = new LabelNode(), l3 = new LabelNode();
                    InsnList clean = new InsnList();
                    clean.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$solidVa", "L" + VERT_ARR + ";"));
                    clean.add(new JumpInsnNode(Opcodes.IFNULL, l1));
                    clean.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$solidVa", "L" + VERT_ARR + ";"));
                    clean.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERT_ARR, "close", "()V", false));
                    clean.add(new InsnNode(Opcodes.ACONST_NULL));
                    clean.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_SHADOWS, "oalgo$solidVa", "L" + VERT_ARR + ";"));
                    clean.add(l1);
                    clean.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
                    clean.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$cutoutVa", "L" + VERT_ARR + ";"));
                    clean.add(new JumpInsnNode(Opcodes.IFNULL, l2));
                    clean.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$cutoutVa", "L" + VERT_ARR + ";"));
                    clean.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERT_ARR, "close", "()V", false));
                    clean.add(new InsnNode(Opcodes.ACONST_NULL));
                    clean.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_SHADOWS, "oalgo$cutoutVa", "L" + VERT_ARR + ";"));
                    clean.add(l2);
                    clean.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
                    clean.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$buf", "L" + BBB + ";"));
                    clean.add(new JumpInsnNode(Opcodes.IFNULL, l3));
                    clean.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$buf", "L" + BBB + ";"));
                    clean.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBB, "close", "()V", false));
                    clean.add(new InsnNode(Opcodes.ACONST_NULL));
                    clean.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_SHADOWS, "oalgo$buf", "L" + BBB + ";"));
                    clean.add(l3);
                    clean.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
                    ct.instructions.insertBefore(n, clean);
                }
            }
        }

        // 3. Helper: private static void oalgo$emitVerts(BufferBuilder bb, Matrix4f mv, Vector3f tmp, List verts)
        String emitDesc = "(L" + BB + ";Lorg/joml/Matrix4f;Lorg/joml/Vector3f;Ljava/util/List;)V";
        {
            MethodNode em = new MethodNode(SYN_PRIV_STAT, "oalgo$emitVerts", emitDesc, null, null);
            LabelNode loop = new LabelNode(), done = new LabelNode();
            InsnList il = em.instructions;
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            Object[] loc = new Object[]{BB, "org/joml/Matrix4f", "org/joml/Vector3f", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLOT_VERT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "x", "()F", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "y", "()F", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "z", "()F", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "transformPosition", "(FFFLorg/joml/Vector3f;)Lorg/joml/Vector3f;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "org/joml/Vector3f", "x", "F"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "org/joml/Vector3f", "y", "F"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "org/joml/Vector3f", "z", "F"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "addVertex", "(FFF)L" + VC + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "u", "()F", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "v", "()F", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setUv", "(FF)L" + VC + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "color", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setColor", "(I)L" + VC + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(em);
        }

        // 4. Helper: private static void oalgo$uploadLayer(GpuDevice, CommandEncoder, BufferBuilder, boolean cutout, List draws, List inputs)
        String upDesc = "(L" + GPU_DEV + ";L" + CMD_ENC + ";L" + BB + ";ZLjava/util/List;Ljava/util/List;)V";
        {
            MethodNode up = new MethodNode(SYN_PRIV_STAT, "oalgo$uploadLayer", upDesc, null, null);
            LabelNode isCut = new LabelNode(), haveVa = new LabelNode(), setSolid = new LabelNode(), vaReady = new LabelNode();
            LabelNode tryS = new LabelNode(), tryE = new LabelNode(), catchH = new LabelNode();
            LabelNode cutAlpha = new LabelNode(), addInput = new LabelNode();
            up.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/Throwable"));
            InsnList il = up.instructions;
            // local 0=dev, 1=enc, 2=bb, 3=cutout(Z), 4=draws, 5=inputs, 6=va
            Object[] loc7 = new Object[]{GPU_DEV, CMD_ENC, BB, Opcodes.INTEGER, "java/util/List", "java/util/List", VERT_ARR};
            LabelNode storeSolid = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNE, isCut));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$solidVa", "L" + VERT_ARR + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new JumpInsnNode(Opcodes.GOTO, haveVa));
            il.add(isCut);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{GPU_DEV, CMD_ENC, BB, Opcodes.INTEGER, "java/util/List", "java/util/List"}, 0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$cutoutVa", "L" + VERT_ARR + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(haveVa);
            il.add(new FrameNode(Opcodes.F_FULL, loc7.length, loc7, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, setSolid));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERT_ARR, "isClosed", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, vaReady));

            il.add(setSolid);
            il.add(new FrameNode(Opcodes.F_FULL, loc7.length, loc7, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("Sable shadow batch"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VERT_ARR, "create", "(L" + GPU_DEV + ";Ljava/lang/String;)L" + VERT_ARR + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFEQ, storeSolid));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_SHADOWS, "oalgo$cutoutVa", "L" + VERT_ARR + ";"));
            il.add(new JumpInsnNode(Opcodes.GOTO, vaReady));
            il.add(storeSolid);
            il.add(new FrameNode(Opcodes.F_FULL, loc7.length, loc7, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_SHADOWS, "oalgo$solidVa", "L" + VERT_ARR + ";"));

            il.add(vaReady);
            il.add(new FrameNode(Opcodes.F_FULL, loc7.length, loc7, 0, new Object[0]));
            il.add(tryS);
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "buildOrThrow", "()Lcom/mojang/blaze3d/vertex/MeshData;", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DVF, "POSITION_TEX_COLOR", "L" + VF + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, VERT_USAGE, "STATIC", "L" + VERT_USAGE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERT_ARR, "upload", "(L" + CMD_ENC + ";Lcom/mojang/blaze3d/vertex/MeshData;L" + VF + ";L" + VERT_USAGE + ";)V", false));
            il.add(tryE);
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$buf", "L" + BBB + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBB, "clear", "()V", false));

            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERT_ARR, "retain", "()L" + VERT_DRAW + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNE, cutAlpha));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new VarInsnNode(Opcodes.FSTORE, 8));
            il.add(new JumpInsnNode(Opcodes.GOTO, addInput));
            il.add(cutAlpha);
            il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{GPU_DEV, CMD_ENC, BB, Opcodes.INTEGER, "java/util/List", "java/util/List", VERT_ARR, VERT_DRAW}, 0, new Object[0]));
            il.add(new LdcInsnNode(0.5f));
            il.add(new VarInsnNode(Opcodes.FSTORE, 8));
            il.add(addInput);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{GPU_DEV, CMD_ENC, BB, Opcodes.INTEGER, "java/util/List", "java/util/List", VERT_ARR, VERT_DRAW, Opcodes.FLOAT}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new TypeInsnNode(Opcodes.NEW, SKY_INPUT));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$IDENTITY", "Lorg/joml/Matrix4f;"));
            il.add(new VarInsnNode(Opcodes.FLOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SKY_INPUT, "<init>", "(L" + VERT_DRAW + ";Lorg/joml/Matrix4fc;F)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(catchH);
            il.add(new FrameNode(Opcodes.F_FULL, loc7.length, loc7, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$buf", "L" + BBB + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBB, "discard", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(up);
        }

        // 5. Helper: private static void oalgo$buildBatchedInputs(GpuDevice, CommandEncoder, List snapshots, Matrix4f viewMat, List draws, List inputs)
        String batchDesc = "(L" + GPU_DEV + ";L" + CMD_ENC + ";Ljava/util/List;Lorg/joml/Matrix4f;Ljava/util/List;Ljava/util/List;)V";
        {
            MethodNode bm = new MethodNode(SYN_PRIV_STAT, "oalgo$buildBatchedInputs", batchDesc, null, null);
            LabelNode hasBuf = new LabelNode();
            LabelNode p1Loop = new LabelNode(), p1Next = new LabelNode(), p1End = new LabelNode();
            LabelNode eLoop = new LabelNode(), eNext = new LabelNode(), eDone = new LabelNode();
            LabelNode notCutout = new LabelNode(), mvDone = new LabelNode(), bbDone = new LabelNode();
            LabelNode p2Check = new LabelNode(), p2Loop = new LabelNode(), p2Next = new LabelNode(), p2End = new LabelNode();
            LabelNode p2BbDone = new LabelNode(), allDone = new LabelNode();
            InsnList il = bm.instructions;
            // locals: 0=dev, 1=enc, 2=snaps, 3=viewMat, 4=draws, 5=inputs
            // 6=mv(Matrix4f), 7=tmpPos(Vector3f), 8=hasCutout(I), 9=bb(BufferBuilder), 10=i(I), 11=n(I)
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$buf", "L" + BBB + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasBuf));
            il.add(new TypeInsnNode(Opcodes.NEW, BBB));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode(65536));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BBB, "<init>", "(I)V", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_SHADOWS, "oalgo$buf", "L" + BBB + ";"));

            il.add(hasBuf);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{GPU_DEV, CMD_ENC, "java/util/List", "org/joml/Matrix4f", "java/util/List", "java/util/List"}, 0, new Object[0]));
            il.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Matrix4f"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Matrix4f", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector3f"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector3f", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));

            Object[] p1Loc = new Object[]{GPU_DEV, CMD_ENC, "java/util/List", "org/joml/Matrix4f", "java/util/List", "java/util/List",
                    "org/joml/Matrix4f", "org/joml/Vector3f", Opcodes.INTEGER, BB, Opcodes.INTEGER, Opcodes.INTEGER};
            il.add(p1Loop);
            il.add(new FrameNode(Opcodes.F_FULL, p1Loc.length, p1Loc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, p1End));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLOT_SNAP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            // Ortho cull: |orig.x| > 160.0 || |orig.z| > 160.0
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_SNAP, "cameraRelativeOrigin", "()L" + VEC3 + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
            il.add(new LdcInsnNode(160.0d));
            il.add(new InsnNode(Opcodes.DCMPL));
            il.add(new JumpInsnNode(Opcodes.IFGT, p1Next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
            il.add(new LdcInsnNode(160.0d));
            il.add(new InsnNode(Opcodes.DCMPL));
            il.add(new JumpInsnNode(Opcodes.IFGT, p1Next));

            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_SNAP, "mesh", "()L" + PLOT_MESH + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_MESH, "layers", "()Ljava/util/Map;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 14));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 15)); // mvReady

            Object[] eLoc = new Object[]{GPU_DEV, CMD_ENC, "java/util/List", "org/joml/Matrix4f", "java/util/List", "java/util/List",
                    "org/joml/Matrix4f", "org/joml/Vector3f", Opcodes.INTEGER, BB, Opcodes.INTEGER, Opcodes.INTEGER,
                    PLOT_SNAP, VEC3, "java/util/Iterator", Opcodes.INTEGER};
            il.add(eLoop);
            il.add(new FrameNode(Opcodes.F_FULL, eLoc.length, eLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, eDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 16));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 17));
            il.add(new VarInsnNode(Opcodes.ALOAD, 17));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CHUNK_LAYER, "TRANSLUCENT", "L" + CHUNK_LAYER + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, eNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 18));
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, eNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 17));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CHUNK_LAYER, "CUTOUT", "L" + CHUNK_LAYER + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, notCutout));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new JumpInsnNode(Opcodes.GOTO, eNext));

            Object[] vLoc = new Object[]{GPU_DEV, CMD_ENC, "java/util/List", "org/joml/Matrix4f", "java/util/List", "java/util/List",
                    "org/joml/Matrix4f", "org/joml/Vector3f", Opcodes.INTEGER, BB, Opcodes.INTEGER, Opcodes.INTEGER,
                    PLOT_SNAP, VEC3, "java/util/Iterator", Opcodes.INTEGER, "java/util/Map$Entry", "java/lang/Object", "java/util/List"};
            il.add(notCutout);
            il.add(new FrameNode(Opcodes.F_FULL, vLoc.length, vLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new JumpInsnNode(Opcodes.IFNE, mvDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "set", "(Lorg/joml/Matrix4fc;)Lorg/joml/Matrix4f;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
            il.add(new InsnNode(Opcodes.D2F));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "y", "D"));
            il.add(new InsnNode(Opcodes.D2F));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
            il.add(new InsnNode(Opcodes.D2F));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "translate", "(FFF)Lorg/joml/Matrix4f;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_SNAP, "orientation", "()Lorg/joml/Quaternionfc;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "rotate", "(Lorg/joml/Quaternionfc;)Lorg/joml/Matrix4f;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_SNAP, "scale", "()Lorg/joml/Vector3fc;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "scale", "(Lorg/joml/Vector3fc;)Lorg/joml/Matrix4f;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 15));

            il.add(mvDone);
            il.add(new FrameNode(Opcodes.F_FULL, vLoc.length, vLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, bbDone));
            il.add(new TypeInsnNode(Opcodes.NEW, BB));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$buf", "L" + BBB + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, PRIM_TOP, "QUADS", "L" + PRIM_TOP + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DVF, "POSITION_TEX_COLOR", "L" + VF + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BB, "<init>", "(L" + BBB + ";L" + PRIM_TOP + ";L" + VF + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(bbDone);
            il.add(new FrameNode(Opcodes.F_FULL, vLoc.length, vLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_SHADOWS, "oalgo$emitVerts", emitDesc, false));

            il.add(eNext);
            il.add(new FrameNode(Opcodes.F_FULL, eLoc.length, eLoc, 0, new Object[0]));
            il.add(new JumpInsnNode(Opcodes.GOTO, eLoop));

            il.add(eDone);
            il.add(new FrameNode(Opcodes.F_FULL, p1Loc.length, p1Loc, 0, new Object[0]));
            il.add(p1Next);
            il.add(new IincInsnNode(10, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, p1Loop));

            il.add(p1End);
            il.add(new FrameNode(Opcodes.F_FULL, p1Loc.length, p1Loc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFNULL, p2Check));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_SHADOWS, "oalgo$uploadLayer", upDesc, false));

            il.add(p2Check);
            il.add(new FrameNode(Opcodes.F_FULL, p1Loc.length, p1Loc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFEQ, allDone));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));

            il.add(p2Loop);
            il.add(new FrameNode(Opcodes.F_FULL, p1Loc.length, p1Loc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, p2End));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLOT_SNAP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_SNAP, "cameraRelativeOrigin", "()L" + VEC3 + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
            il.add(new LdcInsnNode(160.0d));
            il.add(new InsnNode(Opcodes.DCMPL));
            il.add(new JumpInsnNode(Opcodes.IFGT, p2Next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
            il.add(new LdcInsnNode(160.0d));
            il.add(new InsnNode(Opcodes.DCMPL));
            il.add(new JumpInsnNode(Opcodes.IFGT, p2Next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_SNAP, "mesh", "()L" + PLOT_MESH + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_MESH, "layers", "()Ljava/util/Map;", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CHUNK_LAYER, "CUTOUT", "L" + CHUNK_LAYER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new JumpInsnNode(Opcodes.IFNULL, p2Next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, p2Next));

            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "set", "(Lorg/joml/Matrix4fc;)Lorg/joml/Matrix4f;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
            il.add(new InsnNode(Opcodes.D2F));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "y", "D"));
            il.add(new InsnNode(Opcodes.D2F));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
            il.add(new InsnNode(Opcodes.D2F));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "translate", "(FFF)Lorg/joml/Matrix4f;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_SNAP, "orientation", "()Lorg/joml/Quaternionfc;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "rotate", "(Lorg/joml/Quaternionfc;)Lorg/joml/Matrix4f;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_SNAP, "scale", "()Lorg/joml/Vector3fc;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "scale", "(Lorg/joml/Vector3fc;)Lorg/joml/Matrix4f;", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, p2BbDone));
            il.add(new TypeInsnNode(Opcodes.NEW, BB));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_SHADOWS, "oalgo$buf", "L" + BBB + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, PRIM_TOP, "QUADS", "L" + PRIM_TOP + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DVF, "POSITION_TEX_COLOR", "L" + VF + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BB, "<init>", "(L" + BBB + ";L" + PRIM_TOP + ";L" + VF + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            Object[] p2EmitLoc = new Object[]{GPU_DEV, CMD_ENC, "java/util/List", "org/joml/Matrix4f", "java/util/List", "java/util/List",
                    "org/joml/Matrix4f", "org/joml/Vector3f", Opcodes.INTEGER, BB, Opcodes.INTEGER, Opcodes.INTEGER,
                    PLOT_SNAP, VEC3, "java/util/List"};
            il.add(p2BbDone);
            il.add(new FrameNode(Opcodes.F_FULL, p2EmitLoc.length, p2EmitLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_SHADOWS, "oalgo$emitVerts", emitDesc, false));

            il.add(p2Next);
            il.add(new FrameNode(Opcodes.F_FULL, p1Loc.length, p1Loc, 0, new Object[0]));
            il.add(new IincInsnNode(10, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, p2Loop));

            il.add(p2End);
            il.add(new FrameNode(Opcodes.F_FULL, p1Loc.length, p1Loc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFNULL, allDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_SHADOWS, "oalgo$uploadLayer", upDesc, false));

            il.add(allDone);
            il.add(new FrameNode(Opcodes.F_FULL, p1Loc.length, p1Loc, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(bm);
        }

        // 6. Patch renderShadowMap: replace per-section VA loop (between `astore 12` and `aload_2; invokevirtual getTextureManager`)
        {
            MethodNode rsm = reqMethod(cn, "renderShadowMap", "(Lnet/minecraft/client/renderer/state/level/LevelRenderState;)V");
            AbstractInsnNode store12 = null, getTexMgr = null;
            for (AbstractInsnNode n = rsm.instructions.getFirst(); n != null; n = n.getNext()) {
                if (store12 == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 12) {
                    store12 = n;
                }
                if (store12 != null && n instanceof MethodInsnNode mi && mi.owner.equals(MC) && mi.name.equals("getTextureManager")) {
                    getTexMgr = prevReal(n.getPrevious()); // `aload_2` right before getTextureManager
                    break;
                }
            }
            if (store12 == null || getTexMgr == null) {
                throw new IllegalStateException("Unexpected renderShadowMap bytecode layout");
            }
            // Collect labels being removed so we drop inner tryCatchBlocks cleanly
            Set<LabelNode> removedLabels = new HashSet<>();
            AbstractInsnNode cur = store12.getNext();
            while (cur != null && cur != getTexMgr) {
                if (cur instanceof LabelNode ln) removedLabels.add(ln);
                cur = cur.getNext();
            }
            rsm.tryCatchBlocks.removeIf(tcb -> removedLabels.contains(tcb.start) || removedLabels.contains(tcb.handler));

            // Remove everything strictly between store12 and getTexMgr (keeping getTexMgr and any preceding FrameNode if it wasn't removed)
            AbstractInsnNode delStart = store12.getNext();
            AbstractInsnNode delEnd = getTexMgr.getPrevious();
            // Note: getTexMgr's immediately preceding LabelNode/FrameNode belonged to loop end (729: ifeq -> 729), so remove it too!
            if (delStart != null && delEnd != null && delStart != getTexMgr) {
                removeRange(rsm.instructions, delStart, delEnd);
            }
            // Insert oalgo$buildBatchedInputs(device[3], encoder[9], snapshots[1], viewMat[8], draws[11], inputs[12])
            InsnList call = new InsnList();
            call.add(new VarInsnNode(Opcodes.ALOAD, 3));
            call.add(new VarInsnNode(Opcodes.ALOAD, 9));
            call.add(new VarInsnNode(Opcodes.ALOAD, 1));
            call.add(new VarInsnNode(Opcodes.ALOAD, 8));
            call.add(new VarInsnNode(Opcodes.ALOAD, 11));
            call.add(new VarInsnNode(Opcodes.ALOAD, 12));
            call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_SHADOWS, "oalgo$buildBatchedInputs", batchDesc, false));
            rsm.instructions.insert(store12, call);
            rsm.localVariables = null;
        }

        addMarker(cn);
    }

    // S4: WaterOcclusionRenderer
    private static void patchS4WaterOcc(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        cn.fields.add(new FieldNode(SYN_PRIV_FIN, "oalgo$projScratch", "Lorg/joml/Matrix4f;", null, null));

        MethodNode ctor = reqMethod(cn, "<init>", "()V");
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList init = new InsnList();
                init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Matrix4f"));
                init.add(new InsnNode(Opcodes.DUP));
                init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Matrix4f", "<init>", "()V", false));
                init.add(new FieldInsnNode(Opcodes.PUTFIELD, WATER_OCC, "oalgo$projScratch", "Lorg/joml/Matrix4f;"));
                ctor.instructions.insertBefore(n, init);
            }
        }

        MethodNode cap = reqMethod(cn, "captureRenderProjection", "(Lorg/joml/Matrix4fc;)V");
        cap.instructions.clear();
        cap.tryCatchBlocks.clear();
        cap.localVariables = null;
        LabelNode ret = new LabelNode();
        InsnList il = cap.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, WATER_OCC, "enabled", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, WATER_OCC, "regions", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, WATER_OCC, "oalgo$projScratch", "Lorg/joml/Matrix4f;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "set", "(Lorg/joml/Matrix4fc;)Lorg/joml/Matrix4f;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, WATER_OCC, "oalgo$projScratch", "Lorg/joml/Matrix4f;"));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, WATER_OCC, "renderProjection", "Lorg/joml/Matrix4fc;"));
        il.add(ret);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{WATER_OCC, "org/joml/Matrix4fc"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn);
    }

    // S5: WaterOcclusionRenderer$Targets
    private static void patchS5WaterTargets(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode ctor = reqMethod(cn, "<init>", "(II)V");
        ctor.instructions.clear();
        ctor.tryCatchBlocks.clear();
        ctor.localVariables = null;
        LabelNode tryS = new LabelNode(), tryE = new LabelNode(), catchH = new LabelNode(), noExit = new LabelNode();
        ctor.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/RuntimeException"));
        ctor.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, catchH, "java/lang/Error"));
        InsnList il = ctor.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/blaze3d/systems/RenderSystem", "getDevice", "()L" + GPU_DEV + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new LdcInsnNode("Sable water entry"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GPU_FBO, "builder", "(Ljava/lang/String;II)L" + GPU_FBO_B + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/mojang/renderpearl/api/GpuFormat", "D32_FLOAT", "Lcom/mojang/renderpearl/api/GpuFormat;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GPU_FBO_B, "depth", "(Lcom/mojang/renderpearl/api/GpuFormat;)L" + GPU_FBO_B + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GPU_FBO_B, "build", "(L" + GPU_DEV + ";)L" + GPU_FBO + ";", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, WATER_TARGETS, "entry", "L" + GPU_FBO + ";"));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4)); // exitBuf

        il.add(tryS);
        il.add(new LdcInsnNode("Sable water exit"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GPU_FBO, "builder", "(Ljava/lang/String;II)L" + GPU_FBO_B + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/mojang/renderpearl/api/GpuFormat", "D32_FLOAT", "Lcom/mojang/renderpearl/api/GpuFormat;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GPU_FBO_B, "depth", "(Lcom/mojang/renderpearl/api/GpuFormat;)L" + GPU_FBO_B + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GPU_FBO_B, "build", "(L" + GPU_DEV + ";)L" + GPU_FBO + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, WATER_TARGETS, "exit", "L" + GPU_FBO + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/mojang/renderpearl/api/textures/AddressMode", "CLAMP_TO_EDGE", "Lcom/mojang/renderpearl/api/textures/AddressMode;"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/mojang/renderpearl/api/textures/AddressMode", "CLAMP_TO_EDGE", "Lcom/mojang/renderpearl/api/textures/AddressMode;"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/mojang/renderpearl/api/textures/FilterMode", "NEAREST", "Lcom/mojang/renderpearl/api/textures/FilterMode;"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/mojang/renderpearl/api/textures/FilterMode", "NEAREST", "Lcom/mojang/renderpearl/api/textures/FilterMode;"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/OptionalDouble", "empty", "()Ljava/util/OptionalDouble;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GPU_DEV, "createSampler",
                "(Lcom/mojang/renderpearl/api/textures/AddressMode;Lcom/mojang/renderpearl/api/textures/AddressMode;"
                        + "Lcom/mojang/renderpearl/api/textures/FilterMode;Lcom/mojang/renderpearl/api/textures/FilterMode;"
                        + "ILjava/util/OptionalDouble;)Lcom/mojang/renderpearl/api/textures/GpuSampler;", true));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, WATER_TARGETS, "sampler", "Lcom/mojang/renderpearl/api/textures/GpuSampler;"));
        il.add(tryE);
        il.add(new InsnNode(Opcodes.RETURN));

        Object[] cLoc = new Object[]{WATER_TARGETS, Opcodes.INTEGER, Opcodes.INTEGER, GPU_DEV, GPU_FBO};
        il.add(catchH);
        il.add(new FrameNode(Opcodes.F_FULL, cLoc.length, cLoc, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, noExit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GPU_FBO, "close", "()V", false));
        il.add(noExit);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{WATER_TARGETS, Opcodes.INTEGER, Opcodes.INTEGER, GPU_DEV, GPU_FBO, "java/lang/Throwable"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, WATER_TARGETS, "entry", "L" + GPU_FBO + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GPU_FBO, "close", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ATHROW));
        addMarker(cn);
    }

    // S6: VanillaSubLevelRenderDispatcher
    private static void patchS6Dispatcher(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        // 1. onResourceManagerReload: reload WATER_OCCLUSION_RENDERER + SableSkyLightShadows
        MethodNode rel = reqMethod(cn, "onResourceManagerReload", "(Lnet/minecraft/server/packs/resources/ResourceManager;)V");
        for (AbstractInsnNode n = rel.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                LabelNode noWater = new LabelNode();
                InsnList add = new InsnList();
                add.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT, "WATER_OCCLUSION_RENDERER", "L" + WATER_OCC + ";"));
                add.add(new VarInsnNode(Opcodes.ASTORE, 4));
                add.add(new VarInsnNode(Opcodes.ALOAD, 4));
                add.add(new JumpInsnNode(Opcodes.IFNULL, noWater));
                add.add(new VarInsnNode(Opcodes.ALOAD, 4));
                add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WATER_OCC, "reload", "()V", false));
                add.add(noWater);
                add.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{VAN_DISP, "net/minecraft/server/packs/resources/ResourceManager", CLEVEL, CSL_CONT}, 0, new Object[0]));
                add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_SHADOWS, "reload", "()V", false));
                rel.instructions.insertBefore(n, add);
            }
        }

        // 2. public static List oalgo$extractTerrain(SubLevelRenderDispatcher, Iterable, Camera, float, Frustum)
        String extDesc = "(L" + SL_DISP + ";Ljava/lang/Iterable;L" + CAMERA + ";FL" + FRUSTUM + ";)Ljava/util/List;";
        {
            MethodNode m = new MethodNode(SYN_PUB_STAT, "oalgo$extractTerrain", extDesc, null, null);
            LabelNode isVanilla = new LabelNode(), loop = new LabelNode(), end = new LabelNode();
            LabelNode visible = new LabelNode(), hasCache = new LabelNode(), hasOut = new LabelNode(), retEmpty = new LabelNode();
            InsnList il = m.instructions;
            // locals: 0=disp, 1=subLevels, 2=camera, 3=pt(F), 4=frustum
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, VAN_DISP));
            il.add(new JumpInsnNode(Opcodes.IFNE, isVanilla));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.FLOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SL_DISP, "extractTerrain", "(Ljava/lang/Iterable;L" + CAMERA + ";F)Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(isVanilla);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{SL_DISP, "java/lang/Iterable", CAMERA, Opcodes.FLOAT, FRUSTUM}, 0, new Object[0]));
            // 5=cache(RRC), 6=prio(PRIO_UP), 7=out(ArrayList), 8=camPos(Vec3), 9=skyShadows(Z), 10=iter
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAMERA, "position", "()L" + VEC3 + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_SHADOWS, "isEnabled", "()Z", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));

            Object[] loopLoc = new Object[]{SL_DISP, "java/lang/Iterable", CAMERA, Opcodes.FLOAT, FRUSTUM,
                    RRC, PRIO_UP, "java/util/ArrayList", VEC3, Opcodes.INTEGER, "java/util/Iterator"};
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_FULL, loopLoc.length, loopLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, CLIENT_SL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_SL, "isRemoved", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, loop));

            // Coarse frustum + overhead skylight shadow box check
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, visible));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_SL, "boundingBox", "()L" + BB3DC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new JumpInsnNode(Opcodes.IFNULL, visible));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, AABB));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "minX", "()D", true));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "minY", "()D", true));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "minZ", "()D", true));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "maxX", "()D", true));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "maxY", "()D", true));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "maxZ", "()D", true));
            il.add(new InsnNode(Opcodes.DCONST_1));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AABB, "<init>", "(DDDDDD)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRUSTUM, "isVisible", "(L" + AABB + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, visible));
            // Not in camera frustum: skip unless skyShadows && overlaps camera +/-144 X/Z
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFEQ, loop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "maxX", "()D", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
            il.add(new LdcInsnNode(144.0d));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFLT, loop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "minX", "()D", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
            il.add(new LdcInsnNode(144.0d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new InsnNode(Opcodes.DCMPL));
            il.add(new JumpInsnNode(Opcodes.IFGT, loop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "maxZ", "()D", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
            il.add(new LdcInsnNode(144.0d));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFLT, loop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "minZ", "()D", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
            il.add(new LdcInsnNode(144.0d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new InsnNode(Opcodes.DCMPL));
            il.add(new JumpInsnNode(Opcodes.IFGT, loop));

            Object[] visLoc = new Object[]{SL_DISP, "java/lang/Iterable", CAMERA, Opcodes.FLOAT, FRUSTUM,
                    RRC, PRIO_UP, "java/util/ArrayList", VEC3, Opcodes.INTEGER, "java/util/Iterator", CLIENT_SL};
            il.add(visible);
            il.add(new FrameNode(Opcodes.F_FULL, visLoc.length, visLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasCache));
            il.add(new TypeInsnNode(Opcodes.NEW, RRC));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RRC, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "options", "Lnet/minecraft/client/Options;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Options", "prioritizeChunkUpdates", "()Lnet/minecraft/client/OptionInstance;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/OptionInstance", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PRIO_UP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(hasCache);
            il.add(new FrameNode(Opcodes.F_FULL, visLoc.length, visLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_SL, "getRenderData", "()Ldev/ryanhcode/sable/sublevel/render/SubLevelRenderData;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, VAN_DATA));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VAN_DATA, "compileSections", "(L" + PRIO_UP + ";L" + RRC + ";L" + CAMERA + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.FLOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VAN_DATA, "oalgo$extract", "(L" + VEC3 + ";FL" + FRUSTUM + ";)Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, loop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasOut));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            Object[] outLoc = new Object[]{SL_DISP, "java/lang/Iterable", CAMERA, Opcodes.FLOAT, FRUSTUM,
                    RRC, PRIO_UP, "java/util/ArrayList", VEC3, Opcodes.INTEGER, "java/util/Iterator", CLIENT_SL, VAN_DATA, "java/util/List"};
            il.add(hasOut);
            il.add(new FrameNode(Opcodes.F_FULL, outLoc.length, outLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "addAll", "(Ljava/util/Collection;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));

            il.add(end);
            il.add(new FrameNode(Opcodes.F_FULL, loopLoc.length, loopLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(retEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, loopLoc.length, loopLoc, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        addMarker(cn);
    }

    // S7: VanillaChunkedSubLevelRenderData
    private static void patchS7RenderData(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        // 1. Rewrite compileSections: dirty.isEmpty() fast path + 6/frame incremental budget under NONE
        {
            MethodNode cs = reqMethod(cn, "compileSections", "(L" + PRIO_UP + ";L" + RRC + ";L" + CAMERA + ";)V");
            cs.instructions.clear();
            cs.tryCatchBlocks.clear();
            cs.localVariables = null;
            LabelNode sameDyn = new LabelNode(), hasDirty = new LabelNode(), unbounded = new LabelNode(), startLoop = new LabelNode();
            LabelNode loop = new LabelNode(), done = new LabelNode(), doCompile = new LabelNode(), putMesh = new LabelNode();
            InsnList il = cs.instructions;
            // locals: 0=this, 1=prio, 2=cache, 3=camera, 4=dyn(Z), 5=budget(I), 6=compiled(I), 7=iter
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/ryanhcode/sable/render/dynamic_shade/SableDynamicDirectionalShading", "isEnabled", "()Z", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "dynamicShading", "Z"));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, sameDyn));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, VAN_DATA, "dynamicShading", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VAN_DATA, "rebuild", "()V", false));

            il.add(sameDyn);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{VAN_DATA, PRIO_UP, RRC, CAMERA, Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "dirty", "Ljava/util/Set;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, hasDirty));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(hasDirty);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{VAN_DATA, PRIO_UP, RRC, CAMERA, Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, PRIO_UP, "NONE", "L" + PRIO_UP + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, unbounded));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "meshes", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, unbounded));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "dirty", "Ljava/util/Set;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, unbounded));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new JumpInsnNode(Opcodes.GOTO, startLoop));

            il.add(unbounded);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{VAN_DATA, PRIO_UP, RRC, CAMERA, Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new LdcInsnNode(Integer.MAX_VALUE));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            il.add(startLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{VAN_DATA, PRIO_UP, RRC, CAMERA, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "dirty", "Ljava/util/Set;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            Object[] loopLoc = new Object[]{VAN_DATA, PRIO_UP, RRC, CAMERA, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator"};
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_FULL, loopLoc.length, loopLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Long"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
            il.add(new VarInsnNode(Opcodes.LSTORE, 9));
            il.add(new VarInsnNode(Opcodes.LLOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SECTION_POS, "of", "(J)L" + SECTION_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "subLevel", "L" + CLIENT_SL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_SL, "getLevel", "()L" + CLEVEL + ";", false));
            il.add(new VarInsnNode(Opcodes.LLOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RRC, "createRegion", "(L" + CLEVEL + ";J)L" + RSR + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, doCompile));
            il.add(new TypeInsnNode(Opcodes.NEW, PLOT_MESH));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Map", "of", "()Ljava/util/Map;", true));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PLOT_MESH, "<init>", "(L" + SECTION_POS + ";Ljava/util/Map;Z)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new JumpInsnNode(Opcodes.GOTO, putMesh));

            Object[] regLoc = new Object[]{VAN_DATA, PRIO_UP, RRC, CAMERA, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator", "java/lang/Long", Opcodes.LONG, SECTION_POS, RSR};
            il.add(doCompile);
            il.add(new FrameNode(Opcodes.F_FULL, regLoc.length, regLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PLOT_MESH, "compile", "(L" + SECTION_POS + ";L" + RSR + ";Z)L" + PLOT_MESH + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));

            Object[] meshLoc = new Object[]{VAN_DATA, PRIO_UP, RRC, CAMERA, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator", "java/lang/Long", Opcodes.LONG, SECTION_POS, RSR, PLOT_MESH};
            il.add(putMesh);
            il.add(new FrameNode(Opcodes.F_FULL, meshLoc.length, meshLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "meshes", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "dirty", "Ljava/util/Set;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "remove", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(6, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, loop));

            il.add(done);
            il.add(new FrameNode(Opcodes.F_FULL, loopLoc.length, loopLoc, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 2. Add public List oalgo$extract(Vec3 camPos, float partialTicks, Frustum frustum)
        {
            MethodNode m = new MethodNode(SYN_PUB, "oalgo$extract", "(L" + VEC3 + ";FL" + FRUSTUM + ";)Ljava/util/List;", null, null);
            LabelNode nonEmpty = new LabelNode(), noScratch = new LabelNode(), startIter = new LabelNode();
            LabelNode loop = new LabelNode(), end = new LabelNode(), nonEmptyMesh = new LabelNode();
            LabelNode visible = new LabelNode(), hasOrient = new LabelNode(), hasOut = new LabelNode(), retEmpty = new LabelNode();
            InsnList il = m.instructions;
            // locals: 0=this, 1=camPos, 2=pt(F), 3=frustum
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "meshes", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(nonEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{VAN_DATA, VEC3, Opcodes.FLOAT, FRUSTUM}, 0, new Object[0]));
            // 4=pose(Pose3dc), 5=out(ArrayList), 6=skyScale(I), 7=lighting(CardinalLighting), 8=skyShadows(Z), 9=scratch(BB3D), 10=orient(Quatf), 11=scale(Vec3f), 12=iter
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "subLevel", "L" + CLIENT_SL + ";"));
            il.add(new VarInsnNode(Opcodes.FLOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_SL, "renderPose", "(F)L" + POSE3DC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "subLevel", "L" + CLIENT_SL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_SL, "getLatestSkyLightScale", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "subLevel", "L" + CLIENT_SL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_SL, "getLevel", "()L" + CLEVEL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLEVEL, "cardinalLighting", "()Lnet/minecraft/world/level/CardinalLighting;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_SHADOWS, "isEnabled", "()Z", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, noScratch));
            il.add(new TypeInsnNode(Opcodes.NEW, BB3D));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BB3D, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new JumpInsnNode(Opcodes.GOTO, startIter));

            il.add(noScratch);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{VAN_DATA, VEC3, Opcodes.FLOAT, FRUSTUM, POSE3DC, "java/util/ArrayList", Opcodes.INTEGER, "net/minecraft/world/level/CardinalLighting", Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(startIter);
            il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{VAN_DATA, VEC3, Opcodes.FLOAT, FRUSTUM, POSE3DC, "java/util/ArrayList", Opcodes.INTEGER, "net/minecraft/world/level/CardinalLighting", Opcodes.INTEGER, BB3D}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "meshes", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));

            Object[] loopLoc = new Object[]{VAN_DATA, VEC3, Opcodes.FLOAT, FRUSTUM, POSE3DC, "java/util/ArrayList", Opcodes.INTEGER,
                    "net/minecraft/world/level/CardinalLighting", Opcodes.INTEGER, BB3D, "org/joml/Quaternionf", "org/joml/Vector3f", "java/util/Iterator"};
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_FULL, loopLoc.length, loopLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLOT_MESH));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_MESH, "layers", "()Ljava/util/Map;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, nonEmptyMesh));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_MESH, "extensions", "()Ljava/util/List;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, loop));

            Object[] mLoc = new Object[]{VAN_DATA, VEC3, Opcodes.FLOAT, FRUSTUM, POSE3DC, "java/util/ArrayList", Opcodes.INTEGER,
                    "net/minecraft/world/level/CardinalLighting", Opcodes.INTEGER, BB3D, "org/joml/Quaternionf", "org/joml/Vector3f", "java/util/Iterator", PLOT_MESH};
            il.add(nonEmptyMesh);
            il.add(new FrameNode(Opcodes.F_FULL, mLoc.length, mLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_MESH, "section", "()L" + SECTION_POS + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SECTION_POS, "origin", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 14));

            // Fine per-section frustum cull
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, visible));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.DSTORE, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.DSTORE, 17));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.DSTORE, 19));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.DLOAD, 15));
            il.add(new VarInsnNode(Opcodes.DLOAD, 17));
            il.add(new VarInsnNode(Opcodes.DLOAD, 19));
            il.add(new VarInsnNode(Opcodes.DLOAD, 15));
            il.add(new LdcInsnNode(16.0d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DLOAD, 17));
            il.add(new LdcInsnNode(16.0d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DLOAD, 19));
            il.add(new LdcInsnNode(16.0d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB3D, "setUnchecked", "(DDDDDD)L" + BB3D + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB3D, "transform", "(L" + POSE3DC + ";L" + BB3D + ";)L" + BB3D + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.NEW, AABB));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BB3D, "minX", "D"));
            il.add(new LdcInsnNode(0.5d));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BB3D, "minY", "D"));
            il.add(new LdcInsnNode(0.5d));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BB3D, "minZ", "D"));
            il.add(new LdcInsnNode(0.5d));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BB3D, "maxX", "D"));
            il.add(new LdcInsnNode(0.5d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BB3D, "maxY", "D"));
            il.add(new LdcInsnNode(0.5d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BB3D, "maxZ", "D"));
            il.add(new LdcInsnNode(0.5d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AABB, "<init>", "(DDDDDD)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRUSTUM, "isVisible", "(L" + AABB + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, visible));
            // Skylight shadow overhead preservation (+/- 144 X/Z)
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFEQ, loop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BB3D, "maxX", "D"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
            il.add(new LdcInsnNode(144.0d));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFLT, loop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BB3D, "minX", "D"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
            il.add(new LdcInsnNode(144.0d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new InsnNode(Opcodes.DCMPL));
            il.add(new JumpInsnNode(Opcodes.IFGT, loop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BB3D, "maxZ", "D"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
            il.add(new LdcInsnNode(144.0d));
            il.add(new InsnNode(Opcodes.DSUB));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFLT, loop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BB3D, "minZ", "D"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
            il.add(new LdcInsnNode(144.0d));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new InsnNode(Opcodes.DCMPL));
            il.add(new JumpInsnNode(Opcodes.IFGT, loop));

            Object[] bpLoc = new Object[]{VAN_DATA, VEC3, Opcodes.FLOAT, FRUSTUM, POSE3DC, "java/util/ArrayList", Opcodes.INTEGER,
                    "net/minecraft/world/level/CardinalLighting", Opcodes.INTEGER, BB3D, "org/joml/Quaternionf", "org/joml/Vector3f", "java/util/Iterator", PLOT_MESH, BLOCK_POS};
            il.add(visible);
            il.add(new FrameNode(Opcodes.F_FULL, bpLoc.length, bpLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasOrient));
            il.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Quaternionf"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, POSE3DC, "orientation", "()Lorg/joml/Quaterniondc;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Quaternionf", "<init>", "(Lorg/joml/Quaterniondc;)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector3f"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, POSE3DC, "scale", "()Lorg/joml/Vector3dc;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector3f", "<init>", "(Lorg/joml/Vector3dc;)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));

            il.add(hasOrient);
            il.add(new FrameNode(Opcodes.F_FULL, bpLoc.length, bpLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEC3, "atLowerCornerOf", "(Lnet/minecraft/core/Vec3i;)L" + VEC3 + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, POSE3DC, "transformPosition", "(L" + VEC3 + ";)L" + VEC3 + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "subtract", "(L" + VEC3 + ";)L" + VEC3 + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasOut));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            Object[] relLoc = new Object[]{VAN_DATA, VEC3, Opcodes.FLOAT, FRUSTUM, POSE3DC, "java/util/ArrayList", Opcodes.INTEGER,
                    "net/minecraft/world/level/CardinalLighting", Opcodes.INTEGER, BB3D, "org/joml/Quaternionf", "org/joml/Vector3f", "java/util/Iterator", PLOT_MESH, BLOCK_POS, VEC3};
            il.add(hasOut);
            il.add(new FrameNode(Opcodes.F_FULL, relLoc.length, relLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new TypeInsnNode(Opcodes.NEW, PLOT_SNAP));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PLOT_SNAP, "<init>",
                    "(L" + PLOT_MESH + ";L" + VEC3 + ";Lorg/joml/Quaternionfc;Lorg/joml/Vector3fc;Lnet/minecraft/world/level/CardinalLighting;I)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, VAN_DATA, "subLevel", "L" + CLIENT_SL + ";"));
            il.add(new VarInsnNode(Opcodes.FLOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_SNAP, "withExtensions", "(L" + CLIENT_SL + ";F)L" + PLOT_SNAP + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));

            il.add(end);
            il.add(new FrameNode(Opcodes.F_FULL, loopLoc.length, loopLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(retEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, loopLoc.length, loopLoc, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        addMarker(cn);
    }

    // S8: PlotSectionMesh
    private static void patchS8SectionMesh(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, "oalgo$TL_POSE", "Ljava/lang/ThreadLocal;", null, null));

        // private static PoseStack$Pose oalgo$newPose()
        {
            MethodNode np = new MethodNode(SYN_PRIV_STAT, "oalgo$newPose", "()L" + POSE_POSE + ";", null, null);
            InsnList il = np.instructions;
            il.add(new TypeInsnNode(Opcodes.NEW, POSE_POSE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, POSE_POSE, "<init>", "()V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(np);
        }

        // Init ThreadLocal in <clinit>
        MethodNode cl = ensureClinit(cn);
        InsnList ci = new InsnList();
        ci.add(new InvokeDynamicInsnNode(
                "get", "()Ljava/util/function/Supplier;", LMF,
                Type.getType("()Ljava/lang/Object;"),
                new Handle(Opcodes.H_INVOKESTATIC, PLOT_MESH, "oalgo$newPose", "()L" + POSE_POSE + ";", false),
                Type.getType("()L" + POSE_POSE + ";")));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/ThreadLocal", "withInitial", "(Ljava/util/function/Supplier;)Ljava/lang/ThreadLocal;", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, PLOT_MESH, "oalgo$TL_POSE", "Ljava/lang/ThreadLocal;"));
        cl.instructions.insert(ci);

        // Helper: private static ChunkSectionLayer oalgo$quadLayer(BakedQuad q)
        {
            MethodNode ql = new MethodNode(SYN_PRIV_STAT, "oalgo$quadLayer", "(L" + BAKED_QUAD + ";)L" + CHUNK_LAYER + ";", null, null);
            LabelNode fallback = new LabelNode();
            InsnList il = ql.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BAKED_QUAD, "materialInfo", "()L" + MAT_INFO + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, fallback));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MAT_INFO, "layer", "()L" + CHUNK_LAYER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, fallback));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(fallback);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{BAKED_QUAD}, 0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CHUNK_LAYER, "SOLID", "L" + CHUNK_LAYER + ";"));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(ql);
        }

        // Helper: private static List oalgo$finishCollectors(List collectors)
        {
            MethodNode fc = new MethodNode(SYN_PRIV_STAT, "oalgo$finishCollectors", "(Ljava/util/List;)Ljava/util/List;", null, null);
            LabelNode nonEmpty = new LabelNode(), loop = new LabelNode(), next = new LabelNode(), done = new LabelNode(), retEmpty = new LabelNode();
            InsnList il = fc.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(nonEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/List"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));

            Object[] loc = new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER};
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLOT_COLL));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PLOT_COLL, "finish", "()L" + PLOT_EXT + "$Geometry;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(next);
            il.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));

            il.add(done);
            il.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(retEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(fc);
        }

        // 1. Rewrite viewPose(FFF)PoseStack$Pose using ThreadLocal<PoseStack$Pose>
        {
            MethodNode vp = reqMethod(cn, "viewPose", "(FFF)L" + POSE_POSE + ";");
            vp.instructions.clear();
            vp.tryCatchBlocks.clear();
            vp.localVariables = null;
            InsnList il = vp.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, PLOT_MESH, "oalgo$TL_POSE", "Ljava/lang/ThreadLocal;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, POSE_POSE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_POSE, "setIdentity", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.FLOAD, 0));
            il.add(new VarInsnNode(Opcodes.FLOAD, 1));
            il.add(new VarInsnNode(Opcodes.FLOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_POSE, "translate", "(FFF)Lorg/joml/Matrix4f;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // 2. Patch lambda$compile$2: replace materialInfo().layer() with oalgo$quadLayer(quad)
        {
            MethodNode l2 = reqMethod(cn, "lambda$compile$2",
                    "(Ljava/util/List;Lnet/minecraft/world/level/block/state/BlockState;ZLjava/util/Map;ZFFFL"
                            + BAKED_QUAD + ";Lcom/mojang/blaze3d/vertex/QuadInstance;)V");
            int hits = 0;
            for (AbstractInsnNode n = l2.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(BAKED_QUAD) && mi.name.equals("materialInfo")) {
                    AbstractInsnNode lay = nextReal(mi.getNext());
                    if (lay instanceof MethodInsnNode mi2 && mi2.owner.equals(MAT_INFO) && mi2.name.equals("layer")) {
                        l2.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, PLOT_MESH, "oalgo$quadLayer", "(L" + BAKED_QUAD + ";)L" + CHUNK_LAYER + ";", false));
                        l2.instructions.remove(mi2);
                        hits++;
                        break;
                    }
                }
            }
            if (hits != 1) throw new IllegalStateException("Expected 1 materialInfo().layer() in PlotSectionMesh.lambda$compile$2, found " + hits);
        }

        // 3. Patch compile(): hoist cutoutLeaves into dead slot 10 (update F_FULL frame 0 local[10] -> INTEGER) + replace collectors.stream()...toList()
        {
            MethodNode comp = reqMethod(cn, "compile", "(L" + SECTION_POS + ";L" + RSR + ";Z)L" + PLOT_MESH + ";");
            // 3a. Find `astore 11` (iterator store right before loop header) and the first FrameNode (F_FULL at loop header)
            AbstractInsnNode store11 = null;
            FrameNode firstFull = null;
            for (AbstractInsnNode n = comp.instructions.getFirst(); n != null; n = n.getNext()) {
                if (store11 == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 11) {
                    store11 = n;
                } else if (store11 != null && firstFull == null && n instanceof FrameNode fn && fn.type == Opcodes.F_FULL) {
                    firstFull = fn;
                    break;
                }
            }
            if (store11 == null || firstFull == null || firstFull.local == null || firstFull.local.size() <= 10
                    || !BLOCK_POS.equals(firstFull.local.get(10))) {
                throw new IllegalStateException("Unexpected loop header frame in PlotSectionMesh.compile");
            }
            // Hoist cutoutLeaves into slot 10 right after `astore 11`
            InsnList hoist = new InsnList();
            hoist.add(new VarInsnNode(Opcodes.ALOAD, 3));
            hoist.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "options", "Lnet/minecraft/client/Options;"));
            hoist.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Options", "cutoutLeaves", "()Lnet/minecraft/client/OptionInstance;", false));
            hoist.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/OptionInstance", "get", "()Ljava/lang/Object;", false));
            hoist.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            hoist.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            hoist.add(new VarInsnNode(Opcodes.ISTORE, 10));
            comp.instructions.insert(store11, hoist);
            firstFull.local.set(10, Opcodes.INTEGER);
            // Slot 10 changes from BlockPos (in try block before istore 10) to int (in loop); drop slot 10 at loop-exit frame
            // so the exception handler (F_SAME1) and post-try (F_SAME) share locals 0..9, valid across the whole try range.
            boolean fixedExitFrame = false;
            for (AbstractInsnNode n = firstFull.getNext(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("clearCache")) {
                    for (AbstractInsnNode b = mi.getPrevious(); b != null; b = b.getPrevious()) {
                        if (b instanceof FrameNode fn) {
                            Object[] locals10 = firstFull.local.subList(0, 10).toArray();
                            comp.instructions.set(fn, new FrameNode(Opcodes.F_FULL, 10, locals10, 0, new Object[0]));
                            fixedExitFrame = true;
                            break;
                        }
                        if (b.getOpcode() >= 0) break;
                    }
                    break;
                }
            }
            if (!fixedExitFrame) throw new IllegalStateException("Missing loop-exit frame before clearCache in PlotSectionMesh.compile");

            // Replace in-loop `aload_3; getfield options; cutoutLeaves(); get(); checkcast Boolean; booleanValue()` with `iload 10`
            int cutHits = 0;
            for (AbstractInsnNode n = firstFull.getNext(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/Options") && mi.name.equals("cutoutLeaves")) {
                    AbstractInsnNode gf = prevReal(mi.getPrevious());
                    AbstractInsnNode a3 = gf != null ? prevReal(gf.getPrevious()) : null;
                    AbstractInsnNode mGet = nextReal(mi.getNext());
                    AbstractInsnNode cc = mGet != null ? nextReal(mGet.getNext()) : null;
                    AbstractInsnNode bv = cc != null ? nextReal(cc.getNext()) : null;
                    if (a3 instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 3
                            && bv instanceof MethodInsnNode mb && mb.name.equals("booleanValue")) {
                        comp.instructions.insertBefore(a3, new VarInsnNode(Opcodes.ILOAD, 10));
                        removeRange(comp.instructions, a3, bv);
                        cutHits++;
                        break;
                    }
                }
            }
            if (cutHits != 1) throw new IllegalStateException("Expected 1 in-loop cutoutLeaves in PlotSectionMesh.compile, found " + cutHits);

            // 3b. Replace `collectors.stream().map(...).filter(...).toList()` with `oalgo$finishCollectors(collectors)`
            int stHits = 0;
            for (AbstractInsnNode n = comp.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                    // Walk forward to `toList`
                    AbstractInsnNode cur = mi.getNext();
                    MethodInsnNode toList = null;
                    while (cur != null) {
                        if (cur instanceof MethodInsnNode m2 && m2.owner.equals("java/util/stream/Stream") && m2.name.equals("toList")) {
                            toList = m2;
                            break;
                        }
                        cur = cur.getNext();
                    }
                    if (toList != null) {
                        comp.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, PLOT_MESH, "oalgo$finishCollectors", "(Ljava/util/List;)Ljava/util/List;", false));
                        removeRange(comp.instructions, mi, toList);
                        stHits++;
                        break;
                    }
                }
            }
            if (stHits != 1) throw new IllegalStateException("Expected 1 collectors stream in PlotSectionMesh.compile, found " + stHits);
            comp.localVariables = null;
        }

        addMarker(cn);
    }

    // S9: PlotSectionMesh$Snapshot
    private static void patchS9MeshSnap(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        // 1. withExtensions: if (this.mesh.extensions().isEmpty()) return this;
        {
            MethodNode we = reqMethod(cn, "withExtensions", "(L" + CLIENT_SL + ";F)L" + PLOT_SNAP + ";");
            LabelNode hasExt = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, PLOT_SNAP, "mesh", "L" + PLOT_MESH + ";"));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_MESH, "extensions", "()Ljava/util/List;", false));
            g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            g.add(new JumpInsnNode(Opcodes.IFEQ, hasExt));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new InsnNode(Opcodes.ARETURN));
            insertHeadGuard(we, g, hasExt, new Object[]{PLOT_SNAP, CLIENT_SL, Opcodes.FLOAT});
        }

        // 2. 1-arg submit(SubmitNodeCollector): pass null PoseStack instead of allocating unused PoseStack
        {
            MethodNode s1 = reqMethod(cn, "submit", "(Lnet/minecraft/client/renderer/SubmitNodeCollector;)V");
            s1.instructions.clear();
            s1.tryCatchBlocks.clear();
            s1.localVariables = null;
            InsnList il = s1.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_SNAP, "submit", "(L" + POSE_STACK + ";Lnet/minecraft/client/renderer/SubmitNodeCollector;Z)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 3. 3-arg submit(PoseStack parent, SubmitNodeCollector, boolean world): guard `if (parent != null)` around `mulPose`
        {
            MethodNode s3 = reqMethod(cn, "submit", "(L" + POSE_STACK + ";Lnet/minecraft/client/renderer/SubmitNodeCollector;Z)V");
            MethodInsnNode mulPose = null;
            for (AbstractInsnNode n = s3.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(POSE_STACK) && mi.name.equals("mulPose")) {
                    mulPose = mi;
                    break;
                }
            }
            if (mulPose == null) throw new IllegalStateException("Missing mulPose in PlotSectionMesh$Snapshot.submit");
            // Walk back to `aload 4` before `aload 1; last(); pose(); mulPose()`
            AbstractInsnNode mPose = prevReal(mulPose.getPrevious());
            AbstractInsnNode mLast = mPose != null ? prevReal(mPose.getPrevious()) : null;
            AbstractInsnNode a1 = mLast != null ? prevReal(mLast.getPrevious()) : null;
            AbstractInsnNode a4 = a1 != null ? prevReal(a1.getPrevious()) : null;
            if (!(a4 instanceof VarInsnNode v4 && v4.var == 4 && a1 instanceof VarInsnNode v1 && v1.var == 1)) {
                throw new IllegalStateException("Unexpected mulPose sequence in PlotSectionMesh$Snapshot.submit");
            }
            LabelNode skipMul = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
            pre.add(new JumpInsnNode(Opcodes.IFNULL, skipMul));
            s3.instructions.insertBefore(a4, pre);
            InsnList post = new InsnList();
            post.add(skipMul);
            FrameNode skipMulFrame = new FrameNode(Opcodes.F_FULL, 5,
                    new Object[]{PLOT_SNAP, POSE_STACK, "net/minecraft/client/renderer/SubmitNodeCollector", Opcodes.INTEGER, POSE_STACK},
                    0, new Object[0]);
            post.add(skipMulFrame);
            s3.instructions.insert(mulPose, post);
            // Next original frame was F_APPEND [PoseStack, Iterator] relative to initial 4 locals; now slot 4 PoseStack is already in skipMulFrame!
            for (AbstractInsnNode n = skipMulFrame.getNext(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn) {
                    if (fn.type == Opcodes.F_APPEND && fn.local != null && fn.local.size() == 2
                            && POSE_STACK.equals(fn.local.get(0)) && "java/util/Iterator".equals(fn.local.get(1))) {
                        fn.local = new ArrayList<>(List.of("java/util/Iterator"));
                        break;
                    }
                    throw new IllegalStateException("Unexpected next frame in PlotSectionMesh$Snapshot.submit: type=" + fn.type + " local=" + fn.local);
                }
            }
        }

        // 4. Rewrite lambda$submit$0: indexed loop + hoisted unitScale/skyFactor + cached quad normal shading
        {
            MethodNode ls = reqMethod(cn, "lambda$submit$0", "(Ljava/util/Map$Entry;L" + POSE_POSE + ";L" + VC + ";)V");
            ls.instructions.clear();
            ls.tryCatchBlocks.clear();
            ls.localVariables = null;
            LabelNode notUnit = new LabelNode(), unitDone = new LabelNode(), loop = new LabelNode(), end = new LabelNode();
            LabelNode notDir = new LabelNode(), recompute = new LabelNode(), skipNorm = new LabelNode(), useCached = new LabelNode();
            InsnList il = ls.instructions;
            // locals:
            // 0=this, 1=entry, 2=pose, 3=vc
            // 4=normal(Vec3f), 5=scale(Vec3fc), 6=unitScale(Z), 7=hasLast(Z)
            // 8=lastNx(F), 9=lastNy(F), 10=lastNz(F), 11=lastBright(F), 12=skyFactor(F)
            // 13=verts(List), 14=i(I), 15=n(I)
            il.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector3f"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector3f", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, PLOT_SNAP, "scale", "Lorg/joml/Vector3fc;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/joml/Vector3fc", "x", "()F", true));
            il.add(new InsnNode(Opcodes.FCONST_1));
            il.add(new InsnNode(Opcodes.FCMPL));
            il.add(new JumpInsnNode(Opcodes.IFNE, notUnit));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/joml/Vector3fc", "y", "()F", true));
            il.add(new InsnNode(Opcodes.FCONST_1));
            il.add(new InsnNode(Opcodes.FCMPL));
            il.add(new JumpInsnNode(Opcodes.IFNE, notUnit));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/joml/Vector3fc", "z", "()F", true));
            il.add(new InsnNode(Opcodes.FCONST_1));
            il.add(new InsnNode(Opcodes.FCMPL));
            il.add(new JumpInsnNode(Opcodes.IFNE, notUnit));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new JumpInsnNode(Opcodes.GOTO, unitDone));

            il.add(notUnit);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{PLOT_SNAP, "java/util/Map$Entry", POSE_POSE, VC, "org/joml/Vector3f", "org/joml/Vector3fc"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));

            il.add(unitDone);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{PLOT_SNAP, "java/util/Map$Entry", POSE_POSE, VC, "org/joml/Vector3f", "org/joml/Vector3fc", Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new VarInsnNode(Opcodes.FSTORE, 8));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new VarInsnNode(Opcodes.FSTORE, 9));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new VarInsnNode(Opcodes.FSTORE, 10));
            il.add(new InsnNode(Opcodes.FCONST_1));
            il.add(new VarInsnNode(Opcodes.FSTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, PLOT_SNAP, "skyLightScale", "I"));
            il.add(new InsnNode(Opcodes.I2F));
            il.add(new LdcInsnNode(15.0f));
            il.add(new InsnNode(Opcodes.FDIV));
            il.add(new VarInsnNode(Opcodes.FSTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 15));

            Object[] loopLoc = new Object[]{PLOT_SNAP, "java/util/Map$Entry", POSE_POSE, VC,
                    "org/joml/Vector3f", "org/joml/Vector3fc", Opcodes.INTEGER, Opcodes.INTEGER,
                    Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT,
                    "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_FULL, loopLoc.length, loopLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLOT_VERT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 16));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "color", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 17));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "directional", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, notDir));

            // Directional shading with quad-normal cache
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "nx", "()F", false));
            il.add(new VarInsnNode(Opcodes.FSTORE, 18));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "ny", "()F", false));
            il.add(new VarInsnNode(Opcodes.FSTORE, 19));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "nz", "()F", false));
            il.add(new VarInsnNode(Opcodes.FSTORE, 20));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFEQ, recompute));
            il.add(new VarInsnNode(Opcodes.FLOAD, 18));
            il.add(new VarInsnNode(Opcodes.FLOAD, 8));
            il.add(new InsnNode(Opcodes.FCMPL));
            il.add(new JumpInsnNode(Opcodes.IFNE, recompute));
            il.add(new VarInsnNode(Opcodes.FLOAD, 19));
            il.add(new VarInsnNode(Opcodes.FLOAD, 9));
            il.add(new InsnNode(Opcodes.FCMPL));
            il.add(new JumpInsnNode(Opcodes.IFNE, recompute));
            il.add(new VarInsnNode(Opcodes.FLOAD, 20));
            il.add(new VarInsnNode(Opcodes.FLOAD, 10));
            il.add(new InsnNode(Opcodes.FCMPL));
            il.add(new JumpInsnNode(Opcodes.IFEQ, useCached));

            Object[] dirLoc = new Object[]{PLOT_SNAP, "java/util/Map$Entry", POSE_POSE, VC,
                    "org/joml/Vector3f", "org/joml/Vector3fc", Opcodes.INTEGER, Opcodes.INTEGER,
                    Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT,
                    "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, PLOT_VERT, Opcodes.INTEGER,
                    Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT};
            il.add(recompute);
            il.add(new FrameNode(Opcodes.F_FULL, dirLoc.length, dirLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.FLOAD, 18));
            il.add(new VarInsnNode(Opcodes.FLOAD, 19));
            il.add(new VarInsnNode(Opcodes.FLOAD, 20));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(FFF)Lorg/joml/Vector3f;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNE, skipNorm));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "div", "(Lorg/joml/Vector3fc;)Lorg/joml/Vector3f;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "normalize", "()Lorg/joml/Vector3f;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(skipNorm);
            il.add(new FrameNode(Opcodes.F_FULL, dirLoc.length, dirLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, PLOT_SNAP, "orientation", "Lorg/joml/Quaternionfc;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "rotate", "(Lorg/joml/Quaternionfc;)Lorg/joml/Vector3f;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, PLOT_SNAP, "lighting", "Lnet/minecraft/world/level/CardinalLighting;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PLOT_MESH, "directionalBrightness", "(Lnet/minecraft/world/level/CardinalLighting;Lorg/joml/Vector3fc;)F", false));
            il.add(new VarInsnNode(Opcodes.FSTORE, 11));
            il.add(new VarInsnNode(Opcodes.FLOAD, 18));
            il.add(new VarInsnNode(Opcodes.FSTORE, 8));
            il.add(new VarInsnNode(Opcodes.FLOAD, 19));
            il.add(new VarInsnNode(Opcodes.FSTORE, 9));
            il.add(new VarInsnNode(Opcodes.FLOAD, 20));
            il.add(new VarInsnNode(Opcodes.FSTORE, 10));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            il.add(useCached);
            il.add(new FrameNode(Opcodes.F_FULL, dirLoc.length, dirLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new VarInsnNode(Opcodes.FLOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PLOT_MESH, "shadeColor", "(IF)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 17));

            Object[] emitLoc = new Object[]{PLOT_SNAP, "java/util/Map$Entry", POSE_POSE, VC,
                    "org/joml/Vector3f", "org/joml/Vector3fc", Opcodes.INTEGER, Opcodes.INTEGER,
                    Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT,
                    "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, PLOT_VERT, Opcodes.INTEGER};
            il.add(notDir);
            il.add(new FrameNode(Opcodes.F_FULL, emitLoc.length, emitLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "light", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 18));
            il.add(new VarInsnNode(Opcodes.ILOAD, 18));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
            il.add(new InsnNode(Opcodes.IUSHR));
            il.add(new InsnNode(Opcodes.I2F));
            il.add(new VarInsnNode(Opcodes.FLOAD, 12));
            il.add(new InsnNode(Opcodes.FMUL));
            il.add(new InsnNode(Opcodes.F2I));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
            il.add(new InsnNode(Opcodes.ISHL));
            il.add(new VarInsnNode(Opcodes.ILOAD, 18));
            il.add(new LdcInsnNode(1048575));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new InsnNode(Opcodes.IOR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 19));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "x", "()F", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "y", "()F", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "z", "()F", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "addVertex", "(L" + POSE_POSE + ";FFF)L" + VC + ";", true));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setColor", "(I)L" + VC + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "u", "()F", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "v", "()F", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setUv", "(FF)L" + VC + ";", true));
            il.add(new VarInsnNode(Opcodes.ILOAD, 19));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setLight", "(I)L" + VC + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "overlay", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setOverlay", "(I)L" + VC + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "nx", "()F", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "ny", "()F", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_VERT, "nz", "()F", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setNormal", "(L" + POSE_POSE + ";FFF)L" + VC + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(14, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));

            il.add(end);
            il.add(new FrameNode(Opcodes.F_FULL, loopLoc.length, loopLoc, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        addMarker(cn);
    }

    // S10: PlotSectionMeshExtension
    private static void patchS10MeshExt(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode mn = reqMethod(cn, "begin", "(L" + SECTION_POS + ";Z)Ljava/util/List;");
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, PLOT_EXT, "FACTORIES", "Ljava/util/List;"));
        g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        g.add(new InsnNode(Opcodes.ARETURN));
        insertHeadGuard(mn, g, cont, new Object[]{SECTION_POS, Opcodes.INTEGER});
        addMarker(cn);
    }

    // S11: VanillaSubLevelBlockEntityRenderer
    private static void patchS11BeRenderer(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String owner = cn.name;
        MethodNode m = reqMethod(cn, "extractAll", "(Ljava/lang/Iterable;F)V");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        LabelNode slLoop = new LabelNode(), slEnd = new LabelNode(), visible = new LabelNode();
        LabelNode chLoop = new LabelNode(), chEnd = new LabelNode(), beLoop = new LabelNode(), beEnd = new LabelNode();
        InsnList il = m.instructions;
        // locals: 0=this, 1=subLevels, 2=pt(F), 3=camPos(Vec3), 4=frustum(Frustum), 5=poseStack, 6=slIter
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "levelState", "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/renderer/state/level/LevelRenderState", "cameraRenderState", "Lnet/minecraft/client/renderer/state/level/CameraRenderState;"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/renderer/state/level/CameraRenderState", "pos", "L" + VEC3 + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/renderer/state/level/CameraRenderState", "cullFrustum", "L" + FRUSTUM + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new TypeInsnNode(Opcodes.NEW, POSE_STACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, POSE_STACK, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        Object[] slLoc = new Object[]{owner, "java/lang/Iterable", Opcodes.FLOAT, VEC3, FRUSTUM, POSE_STACK, "java/util/Iterator"};
        il.add(slLoop);
        il.add(new FrameNode(Opcodes.F_FULL, slLoc.length, slLoc, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, slEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CLIENT_SL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_SL, "isRemoved", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, slLoop));

        // Coarse frustum cull with +2.0 block margin
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, visible));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_SL, "boundingBox", "()L" + BB3DC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, visible));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.NEW, AABB));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "minX", "()D", true));
        il.add(new LdcInsnNode(2.0d));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "minY", "()D", true));
        il.add(new LdcInsnNode(2.0d));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "minZ", "()D", true));
        il.add(new LdcInsnNode(2.0d));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "maxX", "()D", true));
        il.add(new LdcInsnNode(2.0d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "maxY", "()D", true));
        il.add(new LdcInsnNode(2.0d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BB3DC, "maxZ", "()D", true));
        il.add(new LdcInsnNode(2.0d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AABB, "<init>", "(DDDDDD)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRUSTUM, "isVisible", "(L" + AABB + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, slLoop));

        Object[] visLoc = new Object[]{owner, "java/lang/Iterable", Opcodes.FLOAT, VEC3, FRUSTUM, POSE_STACK, "java/util/Iterator", CLIENT_SL};
        il.add(visible);
        il.add(new FrameNode(Opcodes.F_FULL, visLoc.length, visLoc, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_SL, "getPlot", "()Ldev/ryanhcode/sable/sublevel/plot/ClientLevelPlot;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/sublevel/plot/ClientLevelPlot", "getLoadedChunks", "()Ljava/util/Collection;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        Object[] chLoc = new Object[]{owner, "java/lang/Iterable", Opcodes.FLOAT, VEC3, FRUSTUM, POSE_STACK, "java/util/Iterator", CLIENT_SL, "java/util/Iterator"};
        il.add(chLoop);
        il.add(new FrameNode(Opcodes.F_FULL, chLoc.length, chLoc, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, chEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/ryanhcode/sable/sublevel/plot/PlotChunkHolder"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/sublevel/plot/PlotChunkHolder", "getChunk", "()Lnet/minecraft/world/level/chunk/LevelChunk;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunk", "getBlockEntities", "()Ljava/util/Map;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        Object[] beLoc = new Object[]{owner, "java/lang/Iterable", Opcodes.FLOAT, VEC3, FRUSTUM, POSE_STACK, "java/util/Iterator", CLIENT_SL, "java/util/Iterator", "java/util/Iterator"};
        il.add(beLoop);
        il.add(new FrameNode(Opcodes.F_FULL, beLoc.length, beLoc, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, beEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/entity/BlockEntity"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "y", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "renderSingleBE", "(Lnet/minecraft/world/level/block/entity/BlockEntity;L" + POSE_STACK + ";FDDD)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, beLoop));

        il.add(beEnd);
        il.add(new FrameNode(Opcodes.F_FULL, chLoc.length, chLoc, 0, new Object[0]));
        il.add(new JumpInsnNode(Opcodes.GOTO, chLoop));

        il.add(chEnd);
        il.add(new FrameNode(Opcodes.F_FULL, slLoc.length, slLoc, 0, new Object[0]));
        il.add(new JumpInsnNode(Opcodes.GOTO, slLoop));

        il.add(slEnd);
        il.add(new FrameNode(Opcodes.F_FULL, slLoc.length, slLoc, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
    }

    // S12: SablePlotTerrainHooks
    private static void patchS12TerrainHooks(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode m = new MethodNode(SYN_PUB_STAT, "oalgo$isEmpty", "()Z", null, null);
        InsnList il = m.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PLOT_HOOKS, "HOOKS", "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(m);
        addMarker(cn);
    }

    // S13: SableClientGizmoHandler
    private static void patchS13GizmoHandler(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode m = new MethodNode(SYN_PUB, "oalgo$isEnabled", "()Z", null, null);
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, GIZMO_H, "enabled", "Z"));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(m);
        addMarker(cn);
    }

    // S14: mixin/sublevel_render/LevelRendererMixin (@Mixin - NO synthetic members!)
    private static void patchS14LrTerrain(ClassNode cn) {
        String owner = cn.name;
        MethodNode reb = reqMethod(cn, "sable$rebuildPlotMeshes", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        MethodNode ext = reqMethod(cn, "sable$extractPlotTerrain",
                "(Lnet/minecraft/client/DeltaTracker;L" + CAMERA + ";FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (callsMethod(ext, VAN_DISP, "oalgo$extractTerrain", null)) return;

        // 1. Rewrite sable$rebuildPlotMeshes
        {
            reb.instructions.clear();
            reb.tryCatchBlocks.clear();
            reb.localVariables = null;
            LabelNode done = new LabelNode();
            InsnList il = reb.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "level", "L" + CLEVEL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SL_CONT, "getContainer", "(L" + CLEVEL + ";)L" + CSL_CONT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL_CONT, "oalgo$isEmptySelf", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, done));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SL_DISP, "get", "()L" + SL_DISP + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CSL_CONT, "getAllSubLevels", "()Ljava/util/List;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SL_DISP, "rebuild", "(Ljava/lang/Iterable;)V", true));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 2. Rewrite sable$extractPlotTerrain
        {
            ext.instructions.clear();
            ext.tryCatchBlocks.clear();
            ext.localVariables = null;
            LabelNode noLvl = new LabelNode(), noSl = new LabelNode(), slDone = new LabelNode();
            LabelNode noHooks = new LabelNode(), hkDone = new LabelNode(), doWork = new LabelNode();
            LabelNode emptyTerr = new LabelNode(), terrDone = new LabelNode(), hasHooksLbl = new LabelNode();
            InsnList il = ext.instructions;
            // locals: 0=this, 1=delta, 2=camera, 3=pt(F), 4=ci
            Object[] baseLoc = new Object[]{owner, "net/minecraft/client/DeltaTracker", CAMERA, Opcodes.FLOAT, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"};
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "level", "L" + CLEVEL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, noLvl));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "levelRenderState", "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLOT_TERR_EXT));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT, "WATER_OCCLUSION_RENDERER", "L" + WATER_OCC + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "levelRenderState", "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/renderer/state/level/LevelRenderState", "cameraRenderState", "Lnet/minecraft/client/renderer/state/level/CameraRenderState;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "levelRenderState", "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/renderer/state/level/LevelRenderState", "worldPartialTicks", "F"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WATER_OCC, "extract",
                    "(L" + CLEVEL + ";Lnet/minecraft/client/renderer/state/level/CameraRenderState;F)L" + WATER_OCC + "$Snapshot;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PLOT_TERR_EXT, "sable$setWaterOcclusion", "(L" + WATER_OCC + "$Snapshot;)V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SL_CONT, "getContainer", "(L" + CLEVEL + ";)L" + CSL_CONT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new JumpInsnNode(Opcodes.GOTO, slDone));

            Object[] l5Loc = new Object[]{owner, "net/minecraft/client/DeltaTracker", CAMERA, Opcodes.FLOAT, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", CLEVEL};
            il.add(noLvl);
            il.add(new FrameNode(Opcodes.F_FULL, l5Loc.length, l5Loc, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            Object[] l6Loc = new Object[]{owner, "net/minecraft/client/DeltaTracker", CAMERA, Opcodes.FLOAT, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", CLEVEL, CSL_CONT};
            il.add(slDone);
            il.add(new FrameNode(Opcodes.F_FULL, l6Loc.length, l6Loc, 0, new Object[0]));
            // 7=hasSubLevels(Z), 8=hasHooks(Z)
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, noSl));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL_CONT, "oalgo$isEmptySelf", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, noSl));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new JumpInsnNode(Opcodes.GOTO, noHooks));
            il.add(noSl);
            il.add(new FrameNode(Opcodes.F_FULL, l6Loc.length, l6Loc, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            Object[] l7Loc = new Object[]{owner, "net/minecraft/client/DeltaTracker", CAMERA, Opcodes.FLOAT, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", CLEVEL, CSL_CONT, Opcodes.INTEGER};
            il.add(noHooks);
            il.add(new FrameNode(Opcodes.F_FULL, l7Loc.length, l7Loc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, hkDone));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PLOT_HOOKS, "oalgo$isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, hkDone));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new JumpInsnNode(Opcodes.GOTO, doWork));

            il.add(hkDone);
            il.add(new FrameNode(Opcodes.F_FULL, l7Loc.length, l7Loc, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));

            Object[] l8Loc = new Object[]{owner, "net/minecraft/client/DeltaTracker", CAMERA, Opcodes.FLOAT, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", CLEVEL, CSL_CONT, Opcodes.INTEGER, Opcodes.INTEGER};
            il.add(doWork);
            il.add(new FrameNode(Opcodes.F_FULL, l8Loc.length, l8Loc, 0, new Object[0]));
            // If !hasSubLevels && !hasHooks -> fast empty return!
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNE, emptyTerr));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNE, emptyTerr));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "levelRenderState", "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLOT_TERR_EXT));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PLOT_TERR_EXT, "sable$setPlotTerrain", "(Ljava/util/List;)V", true));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(emptyTerr);
            il.add(new FrameNode(Opcodes.F_FULL, l8Loc.length, l8Loc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            LabelNode noSlList = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFEQ, noSlList));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SL_DISP, "get", "()L" + SL_DISP + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CSL_CONT, "getAllSubLevels", "()Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "levelRenderState", "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/renderer/state/level/LevelRenderState", "worldPartialTicks", "F"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "levelRenderState", "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/renderer/state/level/LevelRenderState", "cameraRenderState", "Lnet/minecraft/client/renderer/state/level/CameraRenderState;"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/renderer/state/level/CameraRenderState", "cullFrustum", "L" + FRUSTUM + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VAN_DISP, "oalgo$extractTerrain",
                    "(L" + SL_DISP + ";Ljava/lang/Iterable;L" + CAMERA + ";FL" + FRUSTUM + ";)Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new JumpInsnNode(Opcodes.GOTO, terrDone));

            il.add(noSlList);
            il.add(new FrameNode(Opcodes.F_FULL, l8Loc.length, l8Loc, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            Object[] l9Loc = new Object[]{owner, "net/minecraft/client/DeltaTracker", CAMERA, Opcodes.FLOAT, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", CLEVEL, CSL_CONT, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List"};
            il.add(terrDone);
            il.add(new FrameNode(Opcodes.F_FULL, l9Loc.length, l9Loc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNE, hasHooksLbl));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "levelRenderState", "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLOT_TERR_EXT));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PLOT_TERR_EXT, "sable$setPlotTerrain", "(Ljava/util/List;)V", true));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(hasHooksLbl);
            il.add(new FrameNode(Opcodes.F_FULL, l9Loc.length, l9Loc, 0, new Object[0]));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "levelRenderState", "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/renderer/state/level/LevelRenderState", "worldPartialTicks", "F"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PLOT_HOOKS, "collect", "(L" + CLEVEL + ";L" + CAMERA + ";FLjava/util/List;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "levelRenderState", "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLOT_TERR_EXT));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PLOT_TERR_EXT, "sable$setPlotTerrain", "(Ljava/util/List;)V", true));
            il.add(new InsnNode(Opcodes.RETURN));
        }
    }

    // S15: mixin/sublevel_render/block_entity_render/LevelRendererMixin (@Mixin - NO synthetic members!)
    private static void patchS15LrBe(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "sable$extractPlotBlockEntities",
                "(Lnet/minecraft/client/DeltaTracker;L" + CAMERA + ";FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (callsMethod(mn, SL_CONT, "oalgo$isEmptySelf", "()Z")) return;
        // Find `new VanillaSubLevelBlockEntityRenderer` and insert `if (container.oalgo$isEmptySelf()) return;` right before it
        AbstractInsnNode newBer = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                    && ti.desc.equals("dev/ryanhcode/sable/mixinhelpers/sublevel_render/vanilla/VanillaSubLevelBlockEntityRenderer")) {
                newBer = ti;
                break;
            }
        }
        if (newBer == null) throw new IllegalStateException("Missing VanillaSubLevelBlockEntityRenderer alloc in S15");
        LabelNode nonEmpty = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 5));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL_CONT, "oalgo$isEmptySelf", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(nonEmpty);
        g.add(new FrameNode(Opcodes.F_FULL, 6,
                new Object[]{cn.name, "net/minecraft/client/DeltaTracker", CAMERA, Opcodes.FLOAT, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", CSL_CONT},
                0, new Object[0]));
        mn.instructions.insertBefore(newBer, g);
    }

    // S16: mixin/entity/entity_rendering/LevelRendererMixin (@Mixin - NO synthetic members!)
    private static void patchS16LrEntity(ClassNode cn) {
        String ent = "net/minecraft/world/entity/Entity";
        String cir = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
        MethodNode dist = reqMethod(cn, "sable$distanceToCamera", "(L" + VEC3 + ";L" + VEC3 + ";L" + ent + ";)D");
        MethodNode ext = reqMethod(cn, "sable$extractTransform", "(L" + ent + ";FL" + cir + ";)V");
        if (callsMethod(dist, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")
                && callsMethod(ext, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")) {
            return;
        }

        // 1. sable$distanceToCamera: if (SubLevelContainer.oalgo$isEmpty(entity.level())) return pos.distanceToSqr(cameraPos);
        if (!callsMethod(dist, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")) {
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 3));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ent, "level", "()L" + LEVEL + ";", false));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new VarInsnNode(Opcodes.ALOAD, 2));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "distanceToSqr", "(L" + VEC3 + ";)D", false));
            g.add(new InsnNode(Opcodes.DRETURN));
            insertHeadGuard(dist, g, cont, new Object[]{cn.name, VEC3, VEC3, ent});
        }

        // 2. sable$extractTransform: after `astore 4` (state), if (state == null) return; if (oalgo$isEmpty(entity.level())) { set EMPTY & List.of(); return; }
        if (!callsMethod(ext, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")) {
            AbstractInsnNode store4 = null;
            for (AbstractInsnNode n = ext.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 4) {
                    store4 = n;
                    break;
                }
            }
            if (store4 == null) throw new IllegalStateException("Missing astore 4 in sable$extractTransform");
            LabelNode nonNull = new LabelNode(), cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 4));
            g.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(nonNull);
            Object[] loc5 = new Object[]{cn.name, ent, Opcodes.FLOAT, cir, "net/minecraft/client/renderer/entity/state/EntityRenderState"};
            g.add(new FrameNode(Opcodes.F_FULL, loc5.length, loc5, 0, new Object[0]));
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ent, "level", "()L" + LEVEL + ";", false));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            g.add(new VarInsnNode(Opcodes.ALOAD, 4));
            g.add(new TypeInsnNode(Opcodes.CHECKCAST, ENT_RS_EXT));
            g.add(new InsnNode(Opcodes.DUP));
            g.add(new FieldInsnNode(Opcodes.GETSTATIC, ENT_XFORM, "EMPTY", "L" + ENT_XFORM + ";"));
            g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ENT_RS_EXT, "sable$setRenderTransform", "(L" + ENT_XFORM + ";)V", true));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ENT_RS_EXT, "sable$setShadowVertices", "(Ljava/util/List;)V", true));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(cont);
            FrameNode contFrame = new FrameNode(Opcodes.F_FULL, loc5.length, loc5, 0, new Object[0]);
            g.add(contFrame);
            ext.instructions.insert(store4, g);
            // Next original frame was F_APPEND [EntityRenderState, ClientSubLevel, Quaternionf] relative to 4 initial locals;
            // slot 4 (EntityRenderState) is now already in contFrame, so drop it from F_APPEND.
            for (AbstractInsnNode n = contFrame.getNext(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn) {
                    if (fn.type == Opcodes.F_APPEND && fn.local != null && fn.local.size() == 3
                            && "net/minecraft/client/renderer/entity/state/EntityRenderState".equals(fn.local.get(0))) {
                        fn.local = new ArrayList<>(fn.local.subList(1, 3));
                        break;
                    }
                    throw new IllegalStateException("Unexpected next frame in sable$extractTransform: type=" + fn.type + " local=" + fn.local);
                }
            }
        }
    }

    // S17: mixin/sublevel_render/BlockEntityRenderDispatcherMixin (@Mixin - NO synthetic members!)
    private static void patchS17BerdMixin(ClassNode cn) {
        String be = "net/minecraft/world/level/block/entity/BlockEntity";
        String[][] targets = {
                {"sable$localCamera", "(L" + VEC3 + ";L" + be + ";F)L" + VEC3 + ";"},
                {"sable$isSubLevelBeVisible", "(L" + FRUSTUM + ";L" + AABB + ";L" + be + ";F)Z"},
                {"sable$extractPlotTransform", "(L" + be + ";FLnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;ZL" + FRUSTUM + ";Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V"},
        };
        for (String[] t : targets) {
            MethodNode mn = reqMethod(cn, t[0], t[1]);
            if (callsMethod(mn, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")) continue;
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(be) && mi.name.equals("getLevel")) {
                    AbstractInsnNode nxt = nextReal(mi.getNext());
                    if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                        mn.instructions.insert(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
                        ji.setOpcode(Opcodes.IFEQ);
                        hits++;
                        break;
                    }
                }
            }
            if (hits != 1) throw new IllegalStateException("Expected 1 getLevel()+IFNONNULL in " + cn.name + "." + t[0] + ", found " + hits);
        }
    }

    // S18: neoforge/mixin/block_entity_visible/LevelRendererMixin (@Mixin - NO synthetic members!)
    private static void patchS18NfBeVis(ClassNode cn) {
        String berd = "net/minecraft/client/renderer/blockentity/BlockEntityRenderDispatcher";
        String be = "net/minecraft/world/level/block/entity/BlockEntity";
        String ber = "net/minecraft/client/renderer/blockentity/BlockEntityRenderer";
        MethodNode mn = reqMethod(cn, "isBlockEntityRendererVisible", "(L" + berd + ";L" + be + ";L" + FRUSTUM + ";)Z");
        if (callsMethod(mn, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")) return;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode hasRenderer = new LabelNode(), doTest = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, berd, "getRenderer", "(L" + be + ";)L" + ber + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasRenderer));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(hasRenderer);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{berd, be, FRUSTUM, ber}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ber, "getRenderBoundingBox", "(L" + be + ";)L" + AABB + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // Fast path: skip aabb.getCenter() + getContainingClient when SubLevelContainer is empty
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, be, "getLevel", "()L" + LEVEL + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, doTest));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/ryanhcode/sable/Sable", "HELPER", "Ldev/ryanhcode/sable/ActiveSableCompanion;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "getCenter", "()L" + VEC3 + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/ActiveSableCompanion", "getContainingClient", "(Lnet/minecraft/core/Position;)L" + CLIENT_SL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, doTest));
        il.add(new TypeInsnNode(Opcodes.NEW, BB3D));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BB3D, "<init>", "(L" + AABB + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/sublevel/SubLevel", "logicalPose", "()Ldev/ryanhcode/sable/companion/math/Pose3d;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB3D, "transform", "(L" + POSE3DC + ";L" + BB3D + ";)L" + BB3D + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB3D, "toMojang", "()L" + AABB + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(doTest);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{berd, be, FRUSTUM, ber, AABB}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRUSTUM, "isVisible", "(L" + AABB + ";)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
    }

    // S19: mixin/block_decal_render/LevelExtractorMixin (@Mixin - NO synthetic members!)
    private static void patchS19DecalExt(ClassNode cn) {
        String lrs = "net/minecraft/client/renderer/state/level/LevelRenderState";
        String ci = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";

        // 1. sable$projectBreakingDistance & sable$snapshotTransform: swap `getfield level; ifnonnull` -> `getfield level; oalgo$isEmpty; ifeq`
        String[][] flipTargets = {
                {"sable$projectBreakingDistance", "(L" + BLOCK_POS + ";DDDLcom/llamalad7/mixinextras/injector/wrapoperation/Operation;L" + lrs + ";)D"},
                {"sable$snapshotTransform", "(L" + PLOT_BLK_EXT + ";L" + BLOCK_POS + ";F)V"},
        };
        for (String[] t : flipTargets) {
            MethodNode mn = reqMethod(cn, t[0], t[1]);
            if (callsMethod(mn, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")) continue;
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("level")) {
                    AbstractInsnNode nxt = nextReal(fi.getNext());
                    if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                        mn.instructions.insert(fi, new MethodInsnNode(Opcodes.INVOKESTATIC, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
                        ji.setOpcode(Opcodes.IFEQ);
                        hits++;
                        break;
                    }
                }
            }
            if (hits != 1) throw new IllegalStateException("Expected 1 level+IFNONNULL in LevelExtractorMixin." + t[0]);
        }

        // 2. sable$snapshotBreakingTransforms: head guard `if (SubLevelContainer.oalgo$isEmpty(this.level)) return;`
        {
            MethodNode mn = reqMethod(cn, "sable$snapshotBreakingTransforms", "(L" + CAMERA + ";L" + lrs + ";L" + ci + ";)V");
            if (!callsMethod(mn, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")) {
                LabelNode cont = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + CLEVEL + ";"));
                g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
                g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                g.add(new InsnNode(Opcodes.RETURN));
                insertHeadGuard(mn, g, cont, new Object[]{cn.name, CAMERA, lrs, ci});
            }
        }

        // 3. sable$snapshotOutlineTransform: if outline != null && oalgo$isEmpty(this.level) -> set null and return
        {
            MethodNode mn = reqMethod(cn, "sable$snapshotOutlineTransform", "(L" + CAMERA + ";L" + lrs + ";L" + ci + ";)V");
            if (!callsMethod(mn, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode done = new LabelNode(), nonEmpty = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, lrs, "blockOutlineRenderState", "Lnet/minecraft/client/renderer/state/level/BlockOutlineRenderState;"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new JumpInsnNode(Opcodes.IFNULL, done));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + CLEVEL + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLOT_BLK_EXT));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PLOT_BLK_EXT, "sable$setPlotBlockTransform",
                        "(Ldev/ryanhcode/sable/mixinterface/BlockEntityRenderStateExtension$PlotTransform;)V", true));
                il.add(new InsnNode(Opcodes.RETURN));

                il.add(nonEmpty);
                il.add(new FrameNode(Opcodes.F_FULL, 5,
                        new Object[]{cn.name, CAMERA, lrs, ci, "net/minecraft/client/renderer/state/level/BlockOutlineRenderState"},
                        0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, PLOT_BLK_EXT));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/renderer/state/level/BlockOutlineRenderState", "pos", "()L" + BLOCK_POS + ";", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, lrs, "worldPartialTicks", "F"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "sable$snapshotTransform", "(L" + PLOT_BLK_EXT + ";L" + BLOCK_POS + ";F)V", false));

                il.add(done);
                il.add(new FrameNode(Opcodes.F_FULL, 5,
                        new Object[]{cn.name, CAMERA, lrs, ci, "net/minecraft/client/renderer/state/level/BlockOutlineRenderState"},
                        0, new Object[0]));
                il.add(new InsnNode(Opcodes.RETURN));
            }
        }
    }

    // S20: mixin/debug_render/LevelRendererMixin (@Mixin - NO synthetic members!)
    private static void patchS20LrDebug(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "sable$extractDebugGizmos", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (callsMethod(mn, GIZMO_H, "oalgo$isEnabled", "()Z")) return;
        // Find `aload_0; getfield mainThreadGizmos` (right after `if (this.level == null) return;`)
        AbstractInsnNode getGizmos = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("mainThreadGizmos")) {
                getGizmos = prevReal(fi.getPrevious());
                break;
            }
        }
        if (getGizmos == null) throw new IllegalStateException("Missing mainThreadGizmos in debug_render/LevelRendererMixin");
        LabelNode proceed = new LabelNode();
        InsnList g = new InsnList();
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT, "GIZMO_HANDLER", "L" + GIZMO_H + ";"));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GIZMO_H, "oalgo$isEnabled", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, proceed));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        g.add(new VarInsnNode(Opcodes.ASTORE, 2));
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "debugEntries", "Lnet/minecraft/client/gui/components/debug/DebugScreenEntryList;"));
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/gui/components/debug/DebugScreenEntries", "ENTITY_HITBOXES", "Lnet/minecraft/resources/ResourceKey;"));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/components/debug/DebugScreenEntryList", "isCurrentlyEnabled", "(Lnet/minecraft/resources/ResourceKey;)Z", false));
        LabelNode retEarly = new LabelNode();
        g.add(new JumpInsnNode(Opcodes.IFEQ, retEarly));
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "showOnlyReducedInfo", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, retEarly));
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + CLEVEL + ";"));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
        g.add(retEarly);
        g.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"}, 0, new Object[0]));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(proceed);
        g.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"}, 0, new Object[0]));
        mn.instructions.insertBefore(getGizmos, g);
    }

    // S21: SubLevelTextureCache
    private static void patchS21TexCache(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode fl = reqMethod(cn, "flush", "()V");
        // Find `aload_0; aload_0; getfield capacity; bipush 32; imul; invokestatic allocateDirect; nativeOrder; order; putfield data`
        FieldInsnNode putData = null;
        for (AbstractInsnNode n = fl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("data")) {
                putData = fi;
                break;
            }
        }
        if (putData == null) throw new IllegalStateException("Missing putfield data in SubLevelTextureCache.flush");
        AbstractInsnNode allocStart = putData;
        for (int steps = 0; steps < 8 && allocStart != null; steps++) {
            allocStart = prevReal(allocStart.getPrevious());
        }
        if (!(allocStart instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0)) {
            throw new IllegalStateException("Unexpected allocateDirect sequence in SubLevelTextureCache.flush");
        }
        // Check if `this.data != null && this.data.capacity() == this.capacity * 32`: if so, clear() and skip allocateDirect!
        LabelNode doAlloc = new LabelNode(), afterAlloc = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "data", "Ljava/nio/ByteBuffer;"));
        pre.add(new JumpInsnNode(Opcodes.IFNULL, doAlloc));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "data", "Ljava/nio/ByteBuffer;"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "capacity", "()I", false));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "capacity", "I"));
        pre.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        pre.add(new InsnNode(Opcodes.IMUL));
        pre.add(new JumpInsnNode(Opcodes.IF_ICMPNE, doAlloc));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "data", "Ljava/nio/ByteBuffer;"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "clear", "()Ljava/nio/ByteBuffer;", false));
        pre.add(new InsnNode(Opcodes.POP));
        pre.add(new JumpInsnNode(Opcodes.GOTO, afterAlloc));
        pre.add(doAlloc);
        pre.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[0]));
        fl.instructions.insertBefore(allocStart, pre);
        InsnList post = new InsnList();
        post.add(afterAlloc);
        post.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[0]));
        fl.instructions.insert(putData, post);
        addMarker(cn);
    }

    private static void moveAnnotations(MethodNode from, MethodNode to) {
        if (from.visibleAnnotations != null && !from.visibleAnnotations.isEmpty()) {
            if (to.visibleAnnotations == null) to.visibleAnnotations = new ArrayList<>();
            to.visibleAnnotations.addAll(from.visibleAnnotations);
            from.visibleAnnotations.clear();
            from.visibleAnnotations = null;
        }
        if (from.invisibleAnnotations != null && !from.invisibleAnnotations.isEmpty()) {
            if (to.invisibleAnnotations == null) to.invisibleAnnotations = new ArrayList<>();
            to.invisibleAnnotations.addAll(from.invisibleAnnotations);
            from.invisibleAnnotations.clear();
            from.invisibleAnnotations = null;
        }
    }

    // S22: BlockClusterOutlineMixin (@Mixin - NO new synthetic fields! Preserve oalgo$optSable264!)
    private static void patchS22ClusterOut(ClassNode cn) {
        String d1 = "(L" + POSE_STACK + ";Lnet/minecraft/client/renderer/SubmitNodeCollector;L" + VEC3 + ";FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
        MethodNode wrap1 = reqMethod(cn, "sable$projectFromSublevel", d1);
        MethodNode impl1 = reqMethod(cn, "oalgo$projectFromSublevelImpl", d1);
        moveAnnotations(impl1, wrap1);

        String d2 = "(L" + VEC3 + ";)L" + VEC3 + ";";
        MethodNode wrap2 = reqMethod(cn, "sable$modifyCamera", d2);
        MethodNode impl2 = reqMethod(cn, "oalgo$modifyCameraImpl", d2);
        moveAnnotations(impl2, wrap2);
    }

    // S23: AABBOutlineMixin (@Mixin - NO new synthetic fields! Preserve oalgo$optSable264!)
    private static void patchS23AabbOut(ClassNode cn) {
        String d1 = "(L" + AABB + ";)L" + AABB + ";";
        MethodNode wrap1 = reqMethod(cn, "sable$moveBB", d1);
        MethodNode impl1 = reqMethod(cn, "oalgo$moveBBImpl", d1);
        moveAnnotations(impl1, wrap1);

        // In sable$pushPose: right after `getfield sable$renderWithTransform; ifeq L28`, add `if (oalgo$isEmpty(mc.level)) goto L28`
        String d2 = "(L" + POSE_STACK + ";Lnet/createmod/catnip/api/client/render/SuperRenderTypeBuffer;L" + VEC3 + ";FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
        MethodNode push = reqMethod(cn, "sable$pushPose", d2);
        if (!callsMethod(push, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")) {
            JumpInsnNode ifeq = null;
            for (AbstractInsnNode n = push.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("sable$renderWithTransform")) {
                    AbstractInsnNode nxt = nextReal(fi.getNext());
                    if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                        ifeq = ji;
                        break;
                    }
                }
            }
            if (ifeq == null) throw new IllegalStateException("Missing sable$renderWithTransform IFEQ in AABBOutlineMixin.sable$pushPose");
            InsnList g = new InsnList();
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLEVEL + ";"));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SL_CONT, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, ifeq.label));
            push.instructions.insert(ifeq, g);
        }
    }
}
"""


# ------------------------------------------------------------------ Fast pure-Python classfile inspector for S22 & S23
def _parse_class_methods(data: bytes) -> dict[str, tuple[bool, bytes]]:
    """Parse a JVM .class file minimally and return {method_name: (has_runtime_visible_ann, code_bytes)}."""
    pos = 8  # magic (4) + minor (2) + major (2)
    (cp_count,) = struct.unpack_from(">H", data, pos)
    pos += 2
    cp: list[object] = [None] * cp_count
    i = 1
    while i < cp_count:
        tag = data[pos]
        pos += 1
        if tag == 1:  # Utf8
            (length,) = struct.unpack_from(">H", data, pos)
            pos += 2
            cp[i] = data[pos : pos + length].decode("utf-8", errors="replace")
            pos += length
        elif tag in (3, 4):  # Int, Float
            pos += 4
        elif tag in (5, 6):  # Long, Double (2 slots)
            pos += 8
            i += 1
        elif tag in (7, 8, 16, 19, 20):  # Class, String, MethodType, Module, Package
            (idx,) = struct.unpack_from(">H", data, pos)
            cp[i] = (tag, idx)
            pos += 2
        elif tag in (9, 10, 11, 12, 17, 18):  # Fieldref, Methodref, InterfaceMethodref, NameAndType, Dynamic, InvokeDynamic
            a, b = struct.unpack_from(">HH", data, pos)
            cp[i] = (tag, a, b)
            pos += 4
        elif tag == 15:  # MethodHandle
            pos += 3
        else:
            raise ValueError(f"Unknown CP tag {tag} at {pos - 1}")
        i += 1

    pos += 6  # access_flags + this_class + super_class
    (if_count,) = struct.unpack_from(">H", data, pos)
    pos += 2 + if_count * 2
    (field_count,) = struct.unpack_from(">H", data, pos)
    pos += 2
    for _ in range(field_count):
        pos += 6
        (ac,) = struct.unpack_from(">H", data, pos)
        pos += 2
        for _ in range(ac):
            (_, alen) = struct.unpack_from(">HI", data, pos)
            pos += 6 + alen

    (method_count,) = struct.unpack_from(">H", data, pos)
    pos += 2
    result: dict[str, tuple[bool, bytes]] = {}
    for _ in range(method_count):
        _, name_idx, _ = struct.unpack_from(">HHH", data, pos)
        pos += 6
        mname = str(cp[name_idx])
        (ac,) = struct.unpack_from(">H", data, pos)
        pos += 2
        has_rva = False
        code_bytes = b""
        for _ in range(ac):
            aname_idx, alen = struct.unpack_from(">HI", data, pos)
            pos += 6
            aname = str(cp[aname_idx])
            if aname == "RuntimeVisibleAnnotations":
                has_rva = True
            elif aname == "Code":
                (code_len,) = struct.unpack_from(">I", data, pos + 4)
                code_bytes = data[pos + 8 : pos + 8 + code_len]
            pos += alen
        result[mname] = (has_rva, code_bytes)
    return result


def _invokestatic_names(data: bytes, code_bytes: bytes) -> set[str]:
    """Extract method names targeted by INVOKESTATIC (0xB8) inside code_bytes (approximate scan safe for check)."""
    pos = 8
    (cp_count,) = struct.unpack_from(">H", data, pos)
    pos += 2
    cp: list[object] = [None] * cp_count
    i = 1
    while i < cp_count:
        tag = data[pos]
        pos += 1
        if tag == 1:
            (length,) = struct.unpack_from(">H", data, pos)
            pos += 2
            cp[i] = data[pos : pos + length].decode("utf-8", errors="replace")
            pos += length
        elif tag in (3, 4):
            pos += 4
        elif tag in (5, 6):
            pos += 8
            i += 1
        elif tag in (7, 8, 16, 19, 20):
            (idx,) = struct.unpack_from(">H", data, pos)
            cp[i] = (tag, idx)
            pos += 2
        elif tag in (9, 10, 11, 12, 17, 18):
            a, b = struct.unpack_from(">HH", data, pos)
            cp[i] = (tag, a, b)
            pos += 4
        elif tag == 15:
            pos += 3
        else:
            break
        i += 1

    names: set[str] = set()
    for off in range(len(code_bytes) - 2):
        if code_bytes[off] == 0xB8:
            (idx,) = struct.unpack_from(">H", code_bytes, off + 1)
            if 1 <= idx < cp_count and isinstance(cp[idx], tuple) and cp[idx][0] in (10, 11):
                nat_idx = cp[idx][2]
                if 1 <= nat_idx < cp_count and isinstance(cp[nat_idx], tuple) and cp[nat_idx][0] == 12:
                    mname_idx = cp[nat_idx][1]
                    if 1 <= mname_idx < cp_count and isinstance(cp[mname_idx], str):
                        names.add(cp[mname_idx])
    return names


def is_class_patched(key: str, raw: bytes) -> bool:
    if key == "s22_cluster_out":
        methods = _parse_class_methods(raw)
        p_wrap = methods.get("sable$projectFromSublevel", (False, b""))[0]
        p_impl = methods.get("oalgo$projectFromSublevelImpl", (False, b""))[0]
        c_wrap = methods.get("sable$modifyCamera", (False, b""))[0]
        c_impl = methods.get("oalgo$modifyCameraImpl", (False, b""))[0]
        return p_wrap and (not p_impl) and c_wrap and (not c_impl)
    if key == "s23_aabb_out":
        methods = _parse_class_methods(raw)
        m_wrap = methods.get("sable$moveBB", (False, b""))[0]
        m_impl = methods.get("oalgo$moveBBImpl", (False, b""))[0]
        push_code = methods.get("sable$pushPose", (False, b""))[1]
        has_empty_guard = "oalgo$isEmpty" in _invokestatic_names(raw, push_code)
        return m_wrap and (not m_impl) and has_empty_guard
    if key in SIMPLE_BYTE_CHECKS:
        return all(tok in raw for tok in SIMPLE_BYTE_CHECKS[key])
    return MARKER in raw


# ------------------------------------------------------------------ JAR plumbing
def find_target_jar(mods_dir: Path | None, jar_path: Path | None, pos_jars: list[Path]) -> Path:
    if jar_path is not None:
        return jar_path
    for p in pos_jars:
        if p.is_file() and p.suffix == ".jar":
            return p
        if p.is_dir():
            mods_dir = p
            break
    if mods_dir is None:
        raise FileNotFoundError("Specify --mods <dir>, --jar <sable.jar>, or positional <sable.jar>")
    direct = mods_dir / SABLE_JAR
    if direct.is_file():
        return direct
    for cand in sorted(mods_dir.glob("sable-*.jar")):
        with zipfile.ZipFile(cand, "r") as zf:
            if VEIL_INNER in zf.namelist():
                return cand
    raise FileNotFoundError(f"Could not locate {SABLE_JAR} with {VEIL_INNER} in {mods_dir}")


def check_jar(sable_jar: Path) -> tuple[bool, list[str], list[str]]:
    missing_veil: list[str] = []
    missing_sable: list[str] = []
    with zipfile.ZipFile(sable_jar, "r") as outer:
        outer_names = set(outer.namelist())
        if VEIL_INNER not in outer_names:
            raise FileNotFoundError(f"{VEIL_INNER} not found inside {sable_jar}")
        veil_bytes = outer.read(VEIL_INNER)
        for key, entry in SABLE_TARGETS:
            if entry not in outer_names:
                raise FileNotFoundError(f"{entry} not found inside {sable_jar}")
            if not is_class_patched(key, outer.read(entry)):
                missing_sable.append(key)
    with zipfile.ZipFile(io.BytesIO(veil_bytes), "r") as inner:
        inner_names = set(inner.namelist())
        for key, entry in VEIL_TARGETS:
            if entry not in inner_names:
                raise FileNotFoundError(f"{entry} not found inside {VEIL_INNER}")
            if not is_class_patched(key, inner.read(entry)):
                missing_veil.append(key)
    return (len(missing_veil) == 0 and len(missing_sable) == 0), missing_veil, missing_sable


def compile_patcher(tmp_dir: Path, javac: str, asm_cp: str) -> str:
    src = tmp_dir / "SableRenderOptPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run(
        [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(
            "javac failed:\n"
            + res.stdout.decode("utf-8", errors="replace")
            + res.stderr.decode("utf-8", errors="replace")
        )
    return f"{tmp_dir}{os.pathsep}{asm_cp}"


def rewrite_nested_zip(raw_zip: bytes, replacements: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zin:
        seen: set[str] = set()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in nested veil jar: {info.filename}")
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                    dt = info.date_time
                else:
                    dt = FIXED_DT
                out_info = zipfile.ZipInfo(info.filename, date_time=dt)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b""
                is_jij = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                if info.is_dir() or is_jij or info.compress_type == zipfile.ZIP_STORED:
                    out_info.compress_type = zipfile.ZIP_STORED
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
    out_bytes = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out_bytes), "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt nested veil jar entry: {bad}")
    return out_bytes


def rewrite_outer_jar(sable_jar: Path, outer_replacements: dict[str, bytes]) -> None:
    tmp_path = sable_jar.with_name(sable_jar.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(sable_jar, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in outer sable jar: {info.filename}")
                    seen.add(info.filename)
                    data = outer_replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                        dt = info.date_time
                    else:
                        dt = FIXED_DT
                    out_info = zipfile.ZipInfo(info.filename, date_time=dt)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b""
                    is_jij = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                    if info.is_dir() or is_jij or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, sable_jar)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def apply_jar(sable_jar: Path, asm_dir: Path | None) -> None:
    ok, missing_veil, missing_sable = check_jar(sable_jar)
    if ok:
        print(f"OK (already patched): {sable_jar.name} sha256={sha256_file(sable_jar)}")
        return

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with zipfile.ZipFile(sable_jar, "r") as outer:
        veil_bytes = outer.read(VEIL_INNER)
        outer_data = {entry: outer.read(entry) for key, entry in SABLE_TARGETS if key in missing_sable}

    veil_replacements: dict[str, bytes] = {}
    outer_replacements: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="oalgo_w6_render_") as td:
        tmp = Path(td)
        run_cp = compile_patcher(tmp, javac, asm_cp)

        cli_args: list[str] = []
        outputs: list[tuple[bool, str, Path]] = []

        if missing_veil:
            with zipfile.ZipFile(io.BytesIO(veil_bytes), "r") as inner:
                for key, entry in VEIL_TARGETS:
                    if key not in missing_veil:
                        continue
                    in_f = tmp / f"{key}.in.class"
                    out_f = tmp / f"{key}.out.class"
                    in_f.write_bytes(inner.read(entry))
                    cli_args.extend([key, str(in_f), str(out_f)])
                    outputs.append((True, entry, out_f))

        for key, entry in SABLE_TARGETS:
            if key not in missing_sable:
                continue
            in_f = tmp / f"{key}.in.class"
            out_f = tmp / f"{key}.out.class"
            in_f.write_bytes(outer_data[entry])
            cli_args.extend([key, str(in_f), str(out_f)])
            outputs.append((False, entry, out_f))

        res = subprocess.run(
            [java, "-cp", run_cp, "SableRenderOptPatcher", *cli_args],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", errors="replace").strip()
        stderr = res.stderr.decode("utf-8", errors="replace").strip()
        if res.returncode != 0:
            raise RuntimeError(f"SableRenderOptPatcher failed:\n{stdout}\n{stderr}")
        if stdout:
            print(stdout)

        for is_veil, entry, out_f in outputs:
            b = out_f.read_bytes()
            if is_veil:
                veil_replacements[entry] = b
            else:
                outer_replacements[entry] = b

    if veil_replacements:
        outer_replacements[VEIL_INNER] = rewrite_nested_zip(veil_bytes, veil_replacements)

    rewrite_outer_jar(sable_jar, outer_replacements)
    ok_after, mv_after, ms_after = check_jar(sable_jar)
    if not ok_after:
        raise RuntimeError(f"Post-apply check failed; still missing veil={mv_after} sable={ms_after}")
    print(
        f"APPLIED: {sable_jar.name} (veil={len(veil_replacements)}, sable={len(outer_replacements) - (1 if veil_replacements else 0)}) "
        f"sha256={sha256_file(sable_jar)}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 6 Sable/Veil Vulkan/Iris/DH render, culling, GPU-lifecycle & GLSL-writer optimizer."
    )
    parser.add_argument("--mods", type=Path, default=None, help="Directory containing sable-neoforge-26.4-2.0.7.jar")
    parser.add_argument("--jar", type=Path, default=None, help="Explicit path to sable-neoforge-26.4-2.0.7.jar")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional directory containing OW2 ASM 9 jars")
    parser.add_argument("targets", nargs="*", type=Path, help="Optional positional sable jar or mods directory")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently")
    args = parser.parse_args(argv)

    sable_jar = find_target_jar(args.mods, args.jar, args.targets)
    if args.check:
        ok, mv, ms = check_jar(sable_jar)
        if ok:
            print(f"PATCHED: {sable_jar.name} (35/35 targets ok)")
            return 0
        print(f"UNPATCHED: {sable_jar.name} (missing veil={len(mv)}: {','.join(mv)}; sable={len(ms)}: {','.join(ms)})")
        return 1

    apply_jar(sable_jar, args.asm_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
