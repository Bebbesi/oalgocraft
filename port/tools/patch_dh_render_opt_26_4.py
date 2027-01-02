#!/usr/bin/env python3
"""Wave 9 (MC 26.4 / NeoForge 26.4.0.32-beta) Distant Horizons render/culling/shader patcher.

Standalone, deterministic, idempotent OW2 ASM 9.x + GLSL patcher for:
  mods/DistantHorizons-Suite-26.4.jar

Strict visual fidelity policy:
  ZERO downgrades to LOD render distance, shading, fog, SSAO, noise texture,
  biome tinting, sky/water blending, dithered fade, block models, textured LODs,
  or Iris/Vulkan shader visual quality. KairaVK is skipped completely.

Disjoint ownership (20 existing classes + 1 synthetic helper + 8 Blaze GLSL shaders,
0 @Mixin classes modified, 0% overlap with w09-dh-fix-mem / w09-dh-fix-stringpool /
w09-dh-fix-allocs, and 100% preservation of all prior DH & SeedGen anchors):

  Group R1 — Shared Culling, Render List & MC Wrappers (Blaze + Iris):
    1. DhFrustumBounds: zero-alloc testAab(6 floats) + reusable Matrix4f scratch + drop dead invert/frustumAabb
    2. RenderBufferHandler: indexed loop in buildRenderList (0 ArrayList$Itr alloc) + *0.5 in distanceSquaredToCamera
    3. CloudRenderHandler: fast-path !enableCloudRendering (skips 363/frame work) + reusable DhApiVec3d + primitive culling
    4. MinecraftRenderWrapper: Fluids.EMPTY/WATER/LAVA identity fast-path in isFogStateSpecial (excludes flowing_*)
    5. McObjectConverter: convert(Matrix4fc) -> new DhMat4f(matrix) (0 FloatBuffer/float[16] allocs)

  Group R2 — Blaze/Vulkan Pipeline, Draw Loop & Post-Processing:
    6. BlazeDhTerrainRenderer: empty-pass early exit (keeping TAA frameIndexMod8), dedup lastIbo,
       lazy vertUniqueUniformBlock bind, hoisted debug config & 0-listener DhApiBeforeBufferRenderEvent skip, cached pass Supplier
    7. BlazeDhFogRenderer: Single-Pass Fog Fusion blending directly onto dhColorTextureWrapper
       (-1 full-screen Vulkan RenderPass/frame, -8..32 MiB RGBA8 VRAM, reuse dhInverseMvmProjectionMatrix)
    8. RenderPassWrapper: cache static RenderPassLayout constants (Color / Color + Depth)
    9. BlazeDhCopyRenderer: CommandEncoder.copyTextureToTexture DMA fast-path with 8 verified preconditions + fallback
   10. BlazeVanillaFadeRenderer: reuse dhInverseMvmProjectionMatrix + reusable scratch mcInv (preserving mcProj*mcMvm!)
   11. BlazeDhGenericObjectRenderer: empty early-exit before UBO/pass, 1x getOriginBlockPos (was 6x), reuse dhMvmProjMatrix & camPos
   12. BlazeGenericObjectVertexContainer: static 24-byte corner table (0 new double[72]/box) + hoist color unpack 1x/box
   13. BlazeDhTaaRenderer: 2x reusable DhMat4f scratch + copy dhMvmProjMatrix directly + cached pass Supplier
   14. BlazeDhSsaoRenderer: reusable DhMat4f scratch + pass dhProjectionMatrix directly + cached pass Supplier
   15. BlazeTextureWrapper: reusable Vector4f scratch in clearColor(int)
   16. BlazeUniformBufferWrapper: reusable Matrix4f scratch in putMat4f + byte-identical UBO upload skip in finishAndUpload

  Group R3 — Shared LOD Mesh Builder Hot-Loops (Blaze + Iris):
   17. OalgoW09MeshRenderHelper (NEW): IConfigListener volatile cache + ThreadLocal section scratch arrays + Matrix4f helper
   18. BufferQuad: volatile earthCurveActive & showOverlappingQuadErrors + arithmetic right shift (>> 11 / >> 4)
   19. ColumnRenderBufferBuilder: reuse debugEnable local, ThreadLocal scratch arrays (cleared on all exits), volatile configs
   20. ColumnBox: volatile enableCaveCulling / caveCullingHeight (makeAdjVerticalQuad untouched for SeedGen)
   21. ColumnModel: volatile saturationMultiplier / brightnessMultiplier / transparency

  Group R4 — Zero-Visual-Loss Blaze/Vulkan GLSL Shaders (8 shaders, line-2 marker after #version):
   S1. assets/distanthorizons/shaders/terrain/blaze/vert.vsh
   S2. assets/distanthorizons/shaders/terrain/blaze/frag.fsh
   S3. assets/distanthorizons/shaders/fog/blaze/frag.fsh
   S4. assets/distanthorizons/shaders/fade/blaze/vanilla_fade.fsh
   S5. assets/distanthorizons/shaders/composite/blaze/frag.fsh
   S6. assets/distanthorizons/shaders/ssao/blaze/apply.fsh
   S7. assets/distanthorizons/shaders/ssao/blaze/frag.fsh (preserves exact v25_27 anchor substrings!)
   S8. assets/distanthorizons/shaders/generic/blaze/vert.vsh

Usage:
  python port/tools/patch_dh_render_opt_26_4.py --check <mods_dir_or_jar> [--asm-dir DIR]
  python port/tools/patch_dh_render_opt_26_4.py --apply <mods_dir_or_jar> [--asm-dir DIR]
  python port/tools/patch_dh_render_opt_26_4.py --check --mods <mods_dir> [--asm-dir DIR]
  python port/tools/patch_dh_render_opt_26_4.py --apply --jar <jar_path> [--asm-dir DIR]

Exit codes:
  --check: 0 already patched, 1 unpatched, 2 error
  --apply: 0 patched or already patched, 2 error
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DH_JAR_NAMES: tuple[str, ...] = (
    "DistantHorizons-Suite-26.4.jar",
    "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar",
)

SHADER_MARKER = "/* oalgo:w09-dh-render-opt-v1 */"

HELPER_CLASS_ENTRY = (
    "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/OalgoW09MeshRenderHelper.class"
)

TARGET_CLASS_ENTRIES: tuple[str, ...] = (
    "com/seibel/distanthorizons/core/render/renderer/cullingFrustum/DhFrustumBounds.class",
    "com/seibel/distanthorizons/core/render/RenderBufferHandler.class",
    "com/seibel/distanthorizons/core/render/renderer/CloudRenderHandler.class",
    "com/seibel/distanthorizons/common/wrappers/minecraft/MinecraftRenderWrapper.class",
    "com/seibel/distanthorizons/common/wrappers/McObjectConverter.class",
    "com/seibel/distanthorizons/common/render/blaze/BlazeDhTerrainRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhFogRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/wrappers/RenderPassWrapper.class",
    "com/seibel/distanthorizons/common/render/blaze/apply/BlazeDhCopyRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeVanillaFadeRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/BlazeDhGenericObjectRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/objects/BlazeGenericObjectVertexContainer.class",
    "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhTaaRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhSsaoRenderer.class",
    "com/seibel/distanthorizons/common/render/blaze/wrappers/texture/BlazeTextureWrapper.class",
    "com/seibel/distanthorizons/common/render/blaze/wrappers/uniform/BlazeUniformBufferWrapper.class",
    "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/BufferQuad.class",
    "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/ColumnRenderBufferBuilder.class",
    "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/ColumnBox.class",
    "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/ColumnModel.class",
)

TARGET_SHADER_ENTRIES: tuple[str, ...] = (
    "assets/distanthorizons/shaders/terrain/blaze/vert.vsh",
    "assets/distanthorizons/shaders/terrain/blaze/frag.fsh",
    "assets/distanthorizons/shaders/fog/blaze/frag.fsh",
    "assets/distanthorizons/shaders/fade/blaze/vanilla_fade.fsh",
    "assets/distanthorizons/shaders/composite/blaze/frag.fsh",
    "assets/distanthorizons/shaders/ssao/blaze/apply.fsh",
    "assets/distanthorizons/shaders/ssao/blaze/frag.fsh",
    "assets/distanthorizons/shaders/generic/blaze/vert.vsh",
)


def _replace_once(src: str, old: str, new: str, label: str) -> str:
    cnt = src.count(old)
    if cnt != 1:
        raise RuntimeError(f"Shader anchor mismatch in {label}: expected 1 occurrence, found {cnt}")
    return src.replace(old, new, 1)


def _inject_line2_marker(norm: str, label: str) -> str:
    lines = norm.split("\n", 1)
    if not lines[0].startswith("#version "):
        raise RuntimeError(f"Shader {label} line 1 does not start with '#version ': {lines[0]!r}")
    rest = lines[1] if len(lines) > 1 else ""
    return lines[0] + "\n" + SHADER_MARKER + "\n" + rest


def patch_shader(entry_name: str, raw: bytes) -> tuple[bytes, bool]:
    """Return (new_bytes, already_patched) for one of the 8 Blaze GLSL shaders."""
    text = raw.decode("utf-8")
    crlf = "\r\n" in text
    norm = text.replace("\r\n", "\n")

    lines = norm.split("\n")
    if len(lines) >= 2 and lines[0].startswith("#version ") and lines[1].strip() == SHADER_MARKER:
        if entry_name == "assets/distanthorizons/shaders/ssao/blaze/frag.fsh":
            _verify_ssao_v25_27_anchors(norm)
        return raw, True

    out = _inject_line2_marker(norm, entry_name)

    if entry_name == "assets/distanthorizons/shaders/terrain/blaze/vert.vsh":
        out = _replace_once(
            out,
            "vec2 jitterOffsets[8] = vec2[8](",
            "const vec2 jitterOffsets[8] = vec2[8](",
            entry_name + ":jitterOffsets",
        )
        out = _replace_once(
            out,
            "    vPosition += vec3(offsetData.xyz) / 256.0;\n",
            "    vPosition += vec3(offsetData.xyz) * 0.00390625;\n",
            entry_name + ":offset256",
        )
        out = _replace_once(
            out,
            "    float skyLight = (float(lights/16u)+0.5) / 16.0;\n"
            "    float blockLight = (mod(float(lights), 16.0)+0.5) / 16.0;\n",
            "    float skyLight = (float(lights >> 4u) + 0.5) * 0.0625;\n"
            "    float blockLight = (float(lights & 15u) + 0.5) * 0.0625;\n",
            entry_name + ":lights",
        )

    elif entry_name == "assets/distanthorizons/shaders/terrain/blaze/frag.fsh":
        out = _replace_once(
            out,
            "    float lum = (fragColor.r + fragColor.g + fragColor.b) / 3.0;\n"
            "    noiseAmplification = (1.0 - pow(lum * 2.0 - 1.0, 2.0)) * noiseAmplification; // Lessen the effect on depending on how dark the object is, equasion for this is -(2x-1)^{2}+1\n",
            "    float lum = (fragColor.r + fragColor.g + fragColor.b) / 3.0;\n"
            "    float lumT = lum * 2.0 - 1.0;\n"
            "    noiseAmplification = (1.0 - lumT * lumT) * noiseAmplification; // Lessen the effect on depending on how dark the object is, equasion for this is -(2x-1)^{2}+1\n",
            entry_name + ":applyNoise_pow",
        )
        out = _replace_once(
            out,
            "/** returns a normalized value between 0.0 and 1.0 */\n"
            "float bayerMatrix4x4(vec2 st) \n"
            "{\n"
            "    int x = int(mod(st.x, 4.0));\n"
            "    int y = int(mod(st.y, 4.0));\n"
            "\n"
            "    // Flattened 4x4 Bayer matrix\n"
            "    float bayer4x4[16] = float[16](\n"
            "        0.0,  8.0,  2.0, 10.0,\n"
            "        12.0,  4.0, 14.0,  6.0,\n"
            "        3.0, 11.0,  1.0,  9.0,\n"
            "        15.0,  7.0, 13.0,  5.0\n"
            "    );\n"
            "\n"
            "    // Calculate the 1D index from the 2D coordinates\n"
            "    int index = y * 4 + x;\n"
            "\n"
            "    // Return the Bayer value normalized between 0.0 and 1.0\n"
            "    return bayer4x4[index] / 16.0;\n"
            "}\n",
            "const float BAYER4X4[16] = float[16](\n"
            "    0.0 / 16.0,  8.0 / 16.0,  2.0 / 16.0, 10.0 / 16.0,\n"
            "    12.0 / 16.0,  4.0 / 16.0, 14.0 / 16.0,  6.0 / 16.0,\n"
            "    3.0 / 16.0, 11.0 / 16.0,  1.0 / 16.0,  9.0 / 16.0,\n"
            "    15.0 / 16.0,  7.0 / 16.0, 13.0 / 16.0,  5.0 / 16.0\n"
            ");\n"
            "\n"
            "/** returns a normalized value between 0.0 and 1.0 */\n"
            "float bayerMatrix4x4(vec2 st)\n"
            "{\n"
            "    int index = (int(st.x) & 3) | ((int(st.y) & 3) << 2);\n"
            "    return BAYER4X4[index];\n"
            "}\n",
            entry_name + ":bayer",
        )
        out = _replace_once(
            out,
            "        ivec2 atlasSize = textureSize(uBlockAtlas, 0);\n"
            "        vec2 tileOrigin = vec2(float(vTextureTileId % 256u), float(vTextureTileId / 256u)) * 16.0;\n"
            "        // 1.0 would land on the next tile\n"
            "        vec2 faceUv = (vUsesModelUv != 0u) ? min(vModelUv, vec2(0.999)) : blockFaceUv();\n"
            "        vec2 tileScale = 16.0 / vec2(atlasSize);\n"
            "        vec2 uv = tileOrigin / vec2(atlasSize) + fract(faceUv) * tileScale;\n",
            "        ivec2 atlasSize = textureSize(uBlockAtlas, 0);\n"
            "        vec2 invAtlasSize = 1.0 / vec2(atlasSize);\n"
            "        vec2 tileOrigin = vec2(float(vTextureTileId & 255u), float(vTextureTileId >> 8u)) * 16.0;\n"
            "        // 1.0 would land on the next tile\n"
            "        vec2 faceUv = (vUsesModelUv != 0u) ? min(vModelUv, vec2(0.999)) : blockFaceUv();\n"
            "        vec2 tileScale = 16.0 * invAtlasSize;\n"
            "        vec2 uv = tileOrigin * invAtlasSize + fract(faceUv) * tileScale;\n",
            entry_name + ":blockAtlas",
        )
        out = _replace_once(
            out,
            "    if (uDitherDhRendering)\n"
            "    {\n"
            "        // Dither out the fragment based on distance and noise.\n"
            "        // Dithering is used since it works for both opaque and transparent rendering\n"
            "\n"
            "        // noise increases as the distance increases\n"
            "        // the fragCoord is used since it is stable and small so the dithering is cleaner\n"
            "        float worldNoise = bayerMatrix4x4(gl_FragCoord.xy);\n"
            "        // minor fudge factor to make sure all pixels fade out\n"
            "        // if not included 1 in 16 pixels would never fade away\n"
            "        worldNoise += 0.001;\n"
            "        \n"
            "        float fadeStep = smoothstep(uClipDistance, uClipDistance * 1.5, viewDist);\n"
            "        if (fadeStep <= worldNoise)\n"
            "        {\n"
            "            discard;\n"
            "        }\n"
            "    }\n",
            "    if (uDitherDhRendering)\n"
            "    {\n"
            "        float ditherEnd = uClipDistance * 1.5;\n"
            "        if (viewDist < ditherEnd)\n"
            "        {\n"
            "            if (viewDist <= uClipDistance)\n"
            "            {\n"
            "                discard;\n"
            "            }\n"
            "            float worldNoise = bayerMatrix4x4(gl_FragCoord.xy) + 0.001;\n"
            "            float fadeStep = smoothstep(uClipDistance, ditherEnd, viewDist);\n"
            "            if (fadeStep <= worldNoise)\n"
            "            {\n"
            "                discard;\n"
            "            }\n"
            "        }\n"
            "    }\n",
            entry_name + ":dither",
        )
        out = _replace_once(
            out,
            "    if (uNoiseEnabled\n"
            "        // only apply noise to untextured blocks, \n"
            "        // textured blocks don't need the fake texturing\n"
            "        && vTextureTileId == 0u)\n",
            "    if (uNoiseEnabled\n"
            "        // only apply noise to untextured blocks, \n"
            "        // textured blocks don't need the fake texturing\n"
            "        && vTextureTileId == 0u\n"
            "        && (uNoiseDropoff == 0 || viewDist < float(uNoiseDropoff)))\n",
            entry_name + ":noiseDropoff",
        )

    elif entry_name == "assets/distanthorizons/shaders/fog/blaze/frag.fsh":
        out = _replace_once(
            out,
            "    if (drawnTo)\n"
            "    {\n"
            "        int fogDebugMode = uFogDebugMode;\n"
            "        if (fogDebugMode == 0)\n"
            "        {\n"
            "            // render fog based on distance from the camera\n"
            "            vec3 vertexWorldPos = calcViewPosition(fragmentDepth, uInvMvmProj);\n"
            "\n"
            "            float horizontalWorldDistance = length(vertexWorldPos.xz) * uFogScale;\n"
            "            float worldDistance = length(vertexWorldPos.xyz) * uFogScale;\n"
            "            float activeDistance = uUseSphericalFog ? worldDistance : horizontalWorldDistance;\n"
            "\n"
            "\n"
            "            // far fog\n"
            "            float farFogThickness = getFarFogThickness(activeDistance);\n"
            "\n"
            "            // height fog\n"
            "            float heightFogDepth = calculateHeightFogDepth(vertexWorldPos.y);\n"
            "            float heightFogThickness = getHeightFogThickness(heightFogDepth);\n"
            "\n"
            "            // combined fog\n"
            "            float mixedFogThickness = mixFogThickness(farFogThickness, heightFogThickness);\n"
            "            fragColor.a = clamp(mixedFogThickness, 0.0, 1.0);\n"
            "        }\n",
            "    if (!drawnTo)\n"
            "    {\n"
            "        discard;\n"
            "    }\n"
            "    {\n"
            "        int fogDebugMode = uFogDebugMode;\n"
            "        if (fogDebugMode == 0)\n"
            "        {\n"
            "            // render fog based on distance from the camera\n"
            "            vec3 vertexWorldPos = calcViewPosition(fragmentDepth, uInvMvmProj);\n"
            "\n"
            "            float activeDistance = (uUseSphericalFog ? length(vertexWorldPos.xyz) : length(vertexWorldPos.xz)) * uFogScale;\n"
            "\n"
            "            // far fog\n"
            "            float farFogThickness = getFarFogThickness(activeDistance);\n"
            "\n"
            "            // height fog (skip when disabled; SPHERICAL/CYLINDRICAL always return far)\n"
            "            float mixedFogThickness = farFogThickness;\n"
            "            if (uHeightFogEnabled)\n"
            "            {\n"
            "                float heightFogDepth = calculateHeightFogDepth(vertexWorldPos.y);\n"
            "                float heightFogThickness = getHeightFogThickness(heightFogDepth);\n"
            "                mixedFogThickness = mixFogThickness(farFogThickness, heightFogThickness);\n"
            "            }\n"
            "            fragColor.a = clamp(mixedFogThickness, 0.0, 1.0);\n"
            "        }\n",
            entry_name + ":mainFog",
        )
        out = _replace_once(
            out,
            "    return fogMin + fogRange - fogRange/exp(x);\n",
            "    return fogMin + fogRange - fogRange * exp(-x);\n",
            entry_name + ":expFog",
        )
        out = _replace_once(
            out,
            "    return fogMin + fogRange - fogRange/exp(x*x);\n",
            "    return fogMin + fogRange - fogRange * exp(-(x * x));\n",
            entry_name + ":expSqFog",
        )

    elif entry_name == "assets/distanthorizons/shaders/fade/blaze/vanilla_fade.fsh":
        out = _replace_once(
            out,
            "void main() \n"
            "{\n"
            "    // includes both the vanilla chunks as well as DH\n"
            "    vec4 combinedMcDhColor = texture(uCombinedMcDhColorTexture, texCoord);\n"
            "    // just the DH render pass\n"
            "    vec4 dhColor = texture(uDhColorTexture, texCoord);\n"
            "    \n"
            "    // completely remove the MC render pass to only show LODs\n"
            "    // useful for debugging/troubleshooting, but doesn't improve performance since MC is still rendering\n"
            "    if (uOnlyRenderLods)\n"
            "    {\n"
            "        fragColor = dhColor;\n"
            "        return;\n"
            "    }\n"
            "    \n"
            "    \n"
            "    // ignore anything that DH hasn't drawn to\n"
            "    if (dhColor.a == 0.0f)\n"
            "    {\n"
            "        // if not done vanilla clouds will render incorrectly at night\n"
            "        dhColor = combinedMcDhColor;\n"
            "    }\n"
            "    \n"
            "    float mcFragmentDepth = texture(uMcDepthTexture, texCoord).r;\n"
            "    float dhFragmentDepth = texture(uDhDepthTexture, texCoord).r;\n"
            "    vec3 dhVertexWorldPos = calcViewPosition(dhFragmentDepth, uDhInvMvmProj);\n"
            "\n"
            "    // we only want to fade vanilla rendered objects, not to the sky or LODs\n"
            "    bool isGround;\n"
            "    if (uIsMcReverseZDepth)\n"
            "    {\n"
            "        isGround = (mcFragmentDepth > 0);\n"
            "    }\n"
            "    else\n"
            "    {\n"
            "        // a fragment depth of \"1\" means the fragment wasn't drawn to\n"
            "        isGround = (mcFragmentDepth < 1.0);\n"
            "    }\n"
            "    \n"
            "\t// this is a work around to prevent MC clouds rendering behind DH clouds\n"
            "    if (dhVertexWorldPos.y > uMaxLevelHeight)\n"
            "    {\n"
            "        fragColor = vec4(combinedMcDhColor.rgb, 0.0);\n"
            "    }\n"
            "    else if (isGround)\n"
            "    {\n"
            "        // fade based on distance from the camera\n"
            "        vec3 mcVertexWorldPos = calcViewPosition(mcFragmentDepth, uMcInvMvmProj);\n"
            "        float mcFragmentDistance = length(mcVertexWorldPos.xzy);\n"
            "        \n"
            "        \n"
            "        // Smoothly transition between combinedMcDhColor and uDhColorTexture\n"
            "        // as the depth increases from the camera\n"
            "        float fadeStep = smoothstep(uStartFadeBlockDistance, uEndFadeBlockDistance, mcFragmentDistance);\n"
            "        fragColor = mix(combinedMcDhColor, dhColor, fadeStep);\n"
            "        fragColor.a = 1.0;\n"
            "    }\n"
            "    else\n"
            "    {\n"
            "        fragColor = vec4(combinedMcDhColor.rgb, 0.0);\n"
            "    }\n"
            "}\n",
            "void main() \n"
            "{\n"
            "    // completely remove the MC render pass to only show LODs\n"
            "    if (uOnlyRenderLods)\n"
            "    {\n"
            "        fragColor = texture(uDhColorTexture, texCoord);\n"
            "        return;\n"
            "    }\n"
            "\n"
            "    // includes both the vanilla chunks as well as DH\n"
            "    vec4 combinedMcDhColor = texture(uCombinedMcDhColorTexture, texCoord);\n"
            "    float mcFragmentDepth = texture(uMcDepthTexture, texCoord).r;\n"
            "\n"
            "    // we only want to fade vanilla rendered objects, not to the sky or LODs\n"
            "    bool isGround = uIsMcReverseZDepth ? (mcFragmentDepth > 0) : (mcFragmentDepth < 1.0);\n"
            "    if (!isGround)\n"
            "    {\n"
            "        fragColor = vec4(combinedMcDhColor.rgb, 0.0);\n"
            "        return;\n"
            "    }\n"
            "\n"
            "    float dhFragmentDepth = texture(uDhDepthTexture, texCoord).r;\n"
            "    vec3 dhVertexWorldPos = calcViewPosition(dhFragmentDepth, uDhInvMvmProj);\n"
            "\n"
            "    // this is a work around to prevent MC clouds rendering behind DH clouds\n"
            "    if (dhVertexWorldPos.y > uMaxLevelHeight)\n"
            "    {\n"
            "        fragColor = vec4(combinedMcDhColor.rgb, 0.0);\n"
            "        return;\n"
            "    }\n"
            "\n"
            "    // just the DH render pass\n"
            "    vec4 dhColor = texture(uDhColorTexture, texCoord);\n"
            "    // ignore anything that DH hasn't drawn to\n"
            "    if (dhColor.a == 0.0f)\n"
            "    {\n"
            "        // if not done vanilla clouds will render incorrectly at night\n"
            "        dhColor = combinedMcDhColor;\n"
            "    }\n"
            "\n"
            "    // fade based on distance from the camera\n"
            "    vec3 mcVertexWorldPos = calcViewPosition(mcFragmentDepth, uMcInvMvmProj);\n"
            "    float mcFragmentDistance = length(mcVertexWorldPos.xzy);\n"
            "\n"
            "    // Smoothly transition between combinedMcDhColor and uDhColorTexture\n"
            "    // as the depth increases from the camera\n"
            "    float fadeStep = smoothstep(uStartFadeBlockDistance, uEndFadeBlockDistance, mcFragmentDistance);\n"
            "    fragColor = mix(combinedMcDhColor, dhColor, fadeStep);\n"
            "    fragColor.a = 1.0;\n"
            "}\n",
            entry_name + ":main",
        )

    elif entry_name == "assets/distanthorizons/shaders/composite/blaze/frag.fsh":
        out = _replace_once(
            out,
            "        // check the 8 adjacent (and center) pixels\n"
            "        for (int x = -1; x <= 1; x++)\n"
            "        {\n"
            "            for (int y = -1; y <= 1; y++)\n"
            "            {\n"
            "                vec2 neighborCoord = texCoord + vec2(x, y) * texelSize;\n",
            "        // check the 8 adjacent pixels (center already known !isDrawnTo)\n"
            "        for (int x = -1; x <= 1; x++)\n"
            "        {\n"
            "            for (int y = -1; y <= 1; y++)\n"
            "            {\n"
            "                if (x == 0 && y == 0)\n"
            "                {\n"
            "                    continue;\n"
            "                }\n"
            "                vec2 neighborCoord = texCoord + vec2(x, y) * texelSize;\n",
            entry_name + ":neighborSkipCenter",
        )
        out = _replace_once(
            out,
            "void main()\n"
            "{\n"
            "    float dhDepth = texture(uDhDepthTexture, texCoord).r;\n"
            "    vec4 dhColor = texture(uDhColorTexture, texCoord);\n"
            "    \n"
            "    // How much of this pixel is covered by LODs.\n"
            "    // When anti-aliasing is active the coverage is accumulated over several jittered frames,\n"
            "    // using the depth directly would cause edges to flicker between DH and the sky.\n"
            "    float coverage;\n"
            "    if (uUseCoverageAlpha)\n"
            "    {\n"
            "        coverage = dhColor.a;\n"
            "    }\n"
            "    else\n"
            "    {\n"
            "        coverage = isDrawnTo(dhDepth) ? 1.0 : 0.0;\n"
            "    }\n"
            "    \n"
            "    // if coverage is near zero then no LODs were drawn to this fragment\n"
            "    // (0.5 / 255.0) = (~0.001) is a fudge factor to allow for the depth to be slightly above 0 and still work correctly\n"
            "    if (coverage <= (0.5 / 255.0))\n"
            "    {\n"
            "        // use MC's color if no LODs were drawn to this fragment\n"
            "        discard;\n"
            "    }\n",
            "void main()\n"
            "{\n"
            "    float dhDepth = texture(uDhDepthTexture, texCoord).r;\n"
            "    if (!uUseCoverageAlpha && !isDrawnTo(dhDepth))\n"
            "    {\n"
            "        discard;\n"
            "    }\n"
            "    vec4 dhColor = texture(uDhColorTexture, texCoord);\n"
            "\n"
            "    // How much of this pixel is covered by LODs.\n"
            "    // When anti-aliasing is active the coverage is accumulated over several jittered frames,\n"
            "    // using the depth directly would cause edges to flicker between DH and the sky.\n"
            "    float coverage = uUseCoverageAlpha ? dhColor.a : 1.0;\n"
            "\n"
            "    // if coverage is near zero then no LODs were drawn to this fragment\n"
            "    // (0.5 / 255.0) = (~0.001) is a fudge factor to allow for the depth to be slightly above 0 and still work correctly\n"
            "    if (coverage <= (0.5 / 255.0))\n"
            "    {\n"
            "        // use MC's color if no LODs were drawn to this fragment\n"
            "        discard;\n"
            "    }\n",
            entry_name + ":earlyDiscard",
        )

    elif entry_name == "assets/distanthorizons/shaders/ssao/blaze/apply.fsh":
        out = _replace_once(
            out,
            "float BilateralGaussianBlur(const in vec2 texcoord, const in float linearDepth, const in float g_sigmaV) \n"
            "{\n"
            "    float g_sigmaX = 1.6;\n"
            "    float g_sigmaY = 1.6;\n"
            "\n"
            "    int radius = clamp(uBlurRadius, 1, 3);\n"
            "    \n"
            "    vec2 pixelSize = 1.0 / uViewSize;\n"
            "\n"
            "    float accum = 0.0;\n"
            "    float total = 0.0;\n"
            "    for (int iy = -radius; iy <= radius; iy++) \n"
            "    {\n"
            "        float fy = Gaussian(g_sigmaY, iy);\n"
            "\n"
            "        for (int ix = -radius; ix <= radius; ix++) \n"
            "        {\n"
            "            float fx = Gaussian(g_sigmaX, ix);\n"
            "\n"
            "            vec2 sampleTexCoord = texcoord + ivec2(ix, iy) * pixelSize;\n"
            "            \n"
            "            float sampleValue = textureLod(uSourceColorTexture, sampleTexCoord, 0).r;\n"
            "            \n"
            "            float sampleDepth = textureLod(uSourceDepthTexture, sampleTexCoord, 0).r;\n"
            "            float sampleLinearDepth = linearizeDepth(sampleDepth);\n"
            "\n"
            "            float depthDiff = abs(sampleLinearDepth - linearDepth);\n"
            "            float fv = Gaussian(g_sigmaV, depthDiff);\n"
            "\n"
            "            float weight = fx*fy*fv;\n"
            "            accum += weight * sampleValue;\n"
            "            total += weight;\n"
            "        }\n"
            "    }\n",
            "const float GAUSS_SPATIAL[4] = float[4](1.0, 0.8225776, 0.45783336, 0.17242162);\n"
            "\n"
            "float BilateralGaussianBlur(const in vec2 texcoord, const in float linearDepth, const in float g_sigmaV) \n"
            "{\n"
            "    int radius = clamp(uBlurRadius, 1, 3);\n"
            "    vec2 pixelSize = 1.0 / uViewSize;\n"
            "    float nearFar = uNearClipPlane * uFarClipPlane;\n"
            "    float nearMinusFar = uNearClipPlane - uFarClipPlane;\n"
            "    float invTwoSigmaV2 = -1.0 / (2.0 * g_sigmaV * g_sigmaV);\n"
            "\n"
            "    float accum = 0.0;\n"
            "    float total = 0.0;\n"
            "    for (int iy = -radius; iy <= radius; iy++) \n"
            "    {\n"
            "        float fy = GAUSS_SPATIAL[abs(iy)];\n"
            "\n"
            "        for (int ix = -radius; ix <= radius; ix++) \n"
            "        {\n"
            "            float fx = GAUSS_SPATIAL[abs(ix)];\n"
            "\n"
            "            vec2 sampleTexCoord = texcoord + ivec2(ix, iy) * pixelSize;\n"
            "            \n"
            "            float sampleValue = textureLod(uSourceColorTexture, sampleTexCoord, 0).r;\n"
            "            \n"
            "            float sampleDepth = textureLod(uSourceDepthTexture, sampleTexCoord, 0).r;\n"
            "            float sampleLinearDepth = nearFar / (sampleDepth * nearMinusFar + uFarClipPlane);\n"
            "\n"
            "            float depthDiff = sampleLinearDepth - linearDepth;\n"
            "            float fv = exp((depthDiff * depthDiff) * invTwoSigmaV2);\n"
            "\n"
            "            float weight = fx * fy * fv;\n"
            "            accum += weight * sampleValue;\n"
            "            total += weight;\n"
            "        }\n"
            "    }\n",
            entry_name + ":blurLoop",
        )

    elif entry_name == "assets/distanthorizons/shaders/ssao/blaze/frag.fsh":
        out = _replace_once(
            out,
            "    float ao = 0.0;\n"
            "    int sampleCount = 0;\n"
            "    float radius = rStep;\n"
            "    for (int i = 0; i < clamp(uSampleCount, 1, SAMPLE_MAX); i++) \n",
            "    int count = clamp(uSampleCount, 1, SAMPLE_MAX);\n"
            "    float invRadius = 1.0 / uRadius;\n"
            "    float ao = 0.0;\n"
            "    int sampleCount = 0;\n"
            "    float radius = rStep;\n"
            "    for (int i = 0; i < count; i++) \n",
            entry_name + ":hoistCount",
        )
        out = _replace_once(
            out,
            "        float aoF = 1.0 - saturate(sampleDist / uRadius);\n",
            "        float aoF = 1.0 - saturate(sampleDist * invRadius);\n",
            entry_name + ":invRadius",
        )
        _verify_ssao_v25_27_anchors(out)

    elif entry_name == "assets/distanthorizons/shaders/generic/blaze/vert.vsh":
        out = _replace_once(
            out,
            "    vec3 aScale = vec3(1);\n"
            "    \n"
            "    // aTranslate - moves the vertex to the boxGroup's relative position\n"
            "    // uOffset - moves the vertex to the boxGroup's world position\n"
            "    // uCameraPos - moves the vertex into camera space\n"
            "    vec3 trans = (uOffsetChunk - uCameraPosChunk) * 16.0f;\n"
            "    // separate float and int values are to fix percission loss at extreme distances from the origin (IE 10,000,000+)\n"
            "    // luckily large translate values minus large cameraPos generally equal values that cleanly fit in a float\n"
            "    trans += (uOffsetSubChunk - uCameraPosSubChunk);\n"
            "    \n"
            "    // combination translation and scaling matrix\n"
            "    mat4 transform = mat4(\n"
            "        aScale.x, 0.0,      0.0,      0.0,\n"
            "        0.0,      aScale.y, 0.0,      0.0,\n"
            "        0.0,      0.0,      aScale.z, 0.0,\n"
            "        trans.x,  trans.y,  trans.z,  1.0\n"
            "    );\n"
            "    \n"
            "    gl_Position = uProjectionMvm * transform * vec4(vPosition, 1.0);\n",
            "    // uOffset - moves the vertex to the boxGroup's world position\n"
            "    // uCameraPos - moves the vertex into camera space\n"
            "    vec3 trans = (uOffsetChunk - uCameraPosChunk) * 16.0f;\n"
            "    // separate float and int values are to fix percission loss at extreme distances from the origin (IE 10,000,000+)\n"
            "    // luckily large translate values minus large cameraPos generally equal values that cleanly fit in a float\n"
            "    trans += (uOffsetSubChunk - uCameraPosSubChunk);\n"
            "\n"
            "    gl_Position = uProjectionMvm * vec4(vPosition + trans, 1.0);\n",
            entry_name + ":translate",
        )
    else:
        raise RuntimeError(f"Unknown shader entry: {entry_name}")

    if crlf:
        out = out.replace("\n", "\r\n")
    return out.encode("utf-8"), False


def _verify_ssao_v25_27_anchors(norm: str) -> None:
    req_sky = "        if (uIsReverseZDepth ? sampleClipDepth <= EPSILON : sampleClipDepth >= 1.0 - EPSILON)\n"
    req_dist = (
        "        float sampleDist = length(diff);\n"
        "        if (sampleDist <= EPSILON)\n"
        "        {\n"
        "            continue;\n"
        "        }\n"
        "        vec3 sampleNormal = diff / sampleDist;\n"
    )
    if req_sky not in norm or req_dist not in norm:
        raise RuntimeError("patch_swarm_v25_27_26_4.py SSAO anchor violated in ssao/blaze/frag.fsh!")


JAVA_PATCHER_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchDhRenderOpt implements Opcodes {
    private static final String MARKER = "oalgo$w09DhRenderOptV1";

    // Target internal names
    private static final String FRUSTUM = "com/seibel/distanthorizons/core/render/renderer/cullingFrustum/DhFrustumBounds";
    private static final String RBH = "com/seibel/distanthorizons/core/render/RenderBufferHandler";
    private static final String CLOUD = "com/seibel/distanthorizons/core/render/renderer/CloudRenderHandler";
    private static final String CLOUD_PARAMS = CLOUD + "$CloudParams";
    private static final String MC_RENDER_W = "com/seibel/distanthorizons/common/wrappers/minecraft/MinecraftRenderWrapper";
    private static final String MC_CONV = "com/seibel/distanthorizons/common/wrappers/McObjectConverter";

    private static final String TERRAIN_R = "com/seibel/distanthorizons/common/render/blaze/BlazeDhTerrainRenderer";
    private static final String FOG_R = "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhFogRenderer";
    private static final String RPW = "com/seibel/distanthorizons/common/render/blaze/wrappers/RenderPassWrapper";
    private static final String COPY_R = "com/seibel/distanthorizons/common/render/blaze/apply/BlazeDhCopyRenderer";
    private static final String FADE_R = "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeVanillaFadeRenderer";
    private static final String GEN_R = "com/seibel/distanthorizons/common/render/blaze/BlazeDhGenericObjectRenderer";
    private static final String GEN_VC = "com/seibel/distanthorizons/common/render/blaze/objects/BlazeGenericObjectVertexContainer";
    private static final String TAA_R = "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhTaaRenderer";
    private static final String SSAO_R = "com/seibel/distanthorizons/common/render/blaze/postProcessing/BlazeDhSsaoRenderer";
    private static final String TEX_W = "com/seibel/distanthorizons/common/render/blaze/wrappers/texture/BlazeTextureWrapper";
    private static final String UBO_W = "com/seibel/distanthorizons/common/render/blaze/wrappers/uniform/BlazeUniformBufferWrapper";

    private static final String BQUAD = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/BufferQuad";
    private static final String CRBB = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/ColumnRenderBufferBuilder";
    private static final String CBOX = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/ColumnBox";
    private static final String CMODEL = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/ColumnModel";
    private static final String HELPER = "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/OalgoW09MeshRenderHelper";

    // External/DH types
    private static final String DH_MAT4F = "com/seibel/distanthorizons/core/util/math/DhMat4f";
    private static final String DH_API_MAT4F = "com/seibel/distanthorizons/api/objects/math/DhApiMat4f";
    private static final String DH_VEC3D = "com/seibel/distanthorizons/core/util/math/DhVec3d";
    private static final String DH_VEC3F = "com/seibel/distanthorizons/core/util/math/DhVec3f";
    private static final String DH_API_VEC3D = "com/seibel/distanthorizons/api/objects/math/DhApiVec3d";
    private static final String DH_API_VEC3I = "com/seibel/distanthorizons/api/objects/math/DhApiVec3i";
    private static final String DH_API_VEC3F = "com/seibel/distanthorizons/api/objects/math/DhApiVec3f";
    private static final String RENDER_PARAM = "com/seibel/distanthorizons/core/render/RenderParam";
    private static final String API_RENDER_PARAM = "com/seibel/distanthorizons/api/methods/events/sharedParameterObjects/DhApiRenderParam";
    private static final String PASS_ENUM = "com/seibel/distanthorizons/api/enums/rendering/EDhApiTerrainRenderPass";
    private static final String RO_LIST = "com/seibel/distanthorizons/api/objects/util/IDhApiReadOnlyList";
    private static final String TERRAIN_BC = "com/seibel/distanthorizons/api/interfaces/render/renderDef/objects/IDhApiTerrainBufferContainer";
    private static final String TERRAIN_UBO = "com/seibel/distanthorizons/api/interfaces/render/renderDef/objects/IDhApiTerrainContainerUniformBufferWrapper";
    private static final String LOD_UBO = "com/seibel/distanthorizons/common/render/blaze/wrappers/uniform/BlazeLodUniformBufferWrapper";
    private static final String API_VBO = "com/seibel/distanthorizons/api/interfaces/render/renderDef/objects/IDhApiVertexBufferWrapper";
    private static final String BLAZE_VBO = "com/seibel/distanthorizons/common/render/blaze/wrappers/buffer/BlazeVertexBufferWrapper";
    private static final String META_R = "com/seibel/distanthorizons/common/render/blaze/BlazeDhMetaRenderer";
    private static final String IDH_BLAZE_TEX = "com/seibel/distanthorizons/common/render/blaze/wrappers/texture/IDhBlazeTexture";
    private static final String RP_BUILDER = "com/seibel/distanthorizons/common/render/blaze/wrappers/RenderPipelineBuilderWrapper";
    private static final String APPLY_R = "com/seibel/distanthorizons/common/render/blaze/apply/BlazeDhApplyRenderer";
    private static final String BOX_GROUP = "com/seibel/distanthorizons/api/interfaces/render/IDhApiRenderableBoxGroup";
    private static final String BOX_SHADING = "com/seibel/distanthorizons/api/objects/render/DhApiRenderableBoxGroupShading";
    private static final String RENDERABLE_BOX = "com/seibel/distanthorizons/api/objects/render/DhApiRenderableBox";
    private static final String LIGHTMAP_W = "com/seibel/distanthorizons/common/wrappers/misc/LightMapWrapper";
    private static final String TEX_VIEW_W = "com/seibel/distanthorizons/common/render/blaze/wrappers/texture/BlazeTextureViewWrapper";
    private static final String I_MC_RENDER = "com/seibel/distanthorizons/core/wrapperInterfaces/minecraft/IMinecraftRenderWrapper";
    private static final String I_CLIENT_LVL = "com/seibel/distanthorizons/core/wrapperInterfaces/world/IClientLevelWrapper";
    private static final String I_DH_CLIENT_LVL = "com/seibel/distanthorizons/core/level/IDhClientLevel";
    private static final String I_LVL = "com/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper";
    private static final String API_EVT_INJ = "com/seibel/distanthorizons/coreapi/DependencyInjection/ApiEventInjector";
    private static final String BEFORE_BUF_EVT = "com/seibel/distanthorizons/api/methods/events/abstractEvents/DhApiBeforeBufferRenderEvent";
    private static final String BEFORE_BUF_PARAM = BEFORE_BUF_EVT + "$EventParam";
    private static final String COL_VIEW = "com/seibel/distanthorizons/core/dataObjects/render/columnViews/ColumnRenderView";
    private static final String EDH_DIR = "com/seibel/distanthorizons/core/enums/EDhDirection";
    private static final String CFG_ENTRY = "com/seibel/distanthorizons/core/config/types/ConfigEntry";
    private static final String I_CFG_LISTENER = "com/seibel/distanthorizons/core/config/listeners/IConfigListener";
    private static final String CFG_EXP = "com/seibel/distanthorizons/core/config/Config$Client$Advanced$Graphics$Experimental";
    private static final String CFG_DBG = "com/seibel/distanthorizons/core/config/Config$Client$Advanced$Debugging";
    private static final String CFG_COL_DBG = CFG_DBG + "$ColumnBuilderDebugging";
    private static final String CFG_CULL = "com/seibel/distanthorizons/core/config/Config$Client$Advanced$Graphics$Culling";
    private static final String CFG_QUAL = "com/seibel/distanthorizons/core/config/Config$Client$Advanced$Graphics$Quality";
    private static final String CFG_GEN = "com/seibel/distanthorizons/core/config/Config$Client$Advanced$Graphics$GenericRendering";
    private static final String TRANSP_ENUM = "com/seibel/distanthorizons/api/enums/rendering/EDhApiTransparency";
    private static final String DBG_ENUM = "com/seibel/distanthorizons/api/enums/rendering/EDhApiDebugRendering";
    private static final String COLOR_UTIL = "com/seibel/distanthorizons/coreapi/util/ColorUtil";
    private static final String LOD_UTIL = "com/seibel/distanthorizons/core/util/LodUtil";

    private static final String GPU_BUF = "com/mojang/renderpearl/api/buffers/GpuBuffer";
    private static final String GPU_TEX = "com/mojang/renderpearl/api/textures/GpuTexture";
    private static final String GPU_TEX_VIEW = "com/mojang/renderpearl/api/textures/GpuTextureView";
    private static final String GPU_FMT = "com/mojang/renderpearl/api/GpuFormat";
    private static final String RP_LAYOUT = "com/mojang/renderpearl/api/pipeline/RenderPassLayout";
    private static final String CMD_ENC = "com/mojang/renderpearl/api/commands/CommandEncoder";
    private static final String BLEND_FN = "com/mojang/renderpearl/api/pipeline/BlendFunction";
    private static final String STD140 = "com/mojang/blaze3d/buffers/Std140Builder";

    private static final String JOML_MAT4F = "org/joml/Matrix4f";
    private static final String JOML_MAT4FC = "org/joml/Matrix4fc";
    private static final String JOML_VEC4F = "org/joml/Vector4f";
    private static final String JOML_VEC4FC = "org/joml/Vector4fc";
    private static final String JOML_FRUSTUM = "org/joml/FrustumIntersection";
    private static final String SUPPLIER = "java/util/function/Supplier";

    private static ClassNode readClass(byte[] data) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode(ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        Set<String> seenFields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!seenFields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + f.name + " " + f.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!seenMethods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + m.name + m.desc);
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        try {
            cn.accept(new CheckClassAdapter(cw, true));
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed for " + cn.name + ": " + ex.getMessage(), ex);
        }
        byte[] out = cw.toByteArray();
        ClassNode vn = readClass(out);
        if ((vn.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major version > 69 for " + vn.name + ": " + (vn.version & 0xFFFF));
        }
        for (MethodNode mn : vn.methods) {
            try {
                new Analyzer<BasicValue>(new BasicVerifier()).analyze(vn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + vn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex
                );
            }
        }
        return out;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n != null ? n.getPrevious() : null;
        while (p != null && p.getOpcode() == -1) p = p.getPrevious();
        return p;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n != null ? n.getNext() : null;
        while (p != null && p.getOpcode() == -1) p = p.getNext();
        return p;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) {
                return m;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc != null ? desc : ""));
        }
        return m;
    }

    private static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, Integer.valueOf(1)));
        }
    }

    private static void ensureField(ClassNode cn, int access, String name, String desc) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(access, name, desc, null, null));
        }
    }

    private static void insertBeforeReturns(MethodNode mn, InsnListSupplier factory) {
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) rets.add(n);
        }
        if (rets.isEmpty()) throw new IllegalStateException("No RETURN in " + mn.name);
        for (AbstractInsnNode r : rets) {
            mn.instructions.insertBefore(r, factory.build());
        }
    }

    @FunctionalInterface
    private interface InsnListSupplier {
        InsnList build();
    }

    /**
     * Moves a `this::getRenderPassName` InvokeDynamic from targetMethod to a cached field
     * `private final Supplier oalgo$passNameSupplier` initialized in `<init>`.
     */
    private static void cachePassNameSupplier(ClassNode cn, MethodNode targetMethod) {
        InvokeDynamicInsnNode found = null;
        for (AbstractInsnNode n = targetMethod.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy
                    && "get".equals(indy.name)
                    && indy.desc.endsWith(")L" + SUPPLIER + ";")) {
                found = indy;
                break;
            }
        }
        if (found == null) {
            throw new IllegalStateException("Missing Supplier InvokeDynamic in " + cn.name + "." + targetMethod.name);
        }
        ensureField(cn, ACC_PRIVATE | ACC_FINAL, "oalgo$passNameSupplier", "L" + SUPPLIER + ";");
        MethodNode ctor = requireMethod(cn, "<init>", "()V");
        final InvokeDynamicInsnNode indyTemplate = found;
        insertBeforeReturns(ctor, () -> {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InvokeDynamicInsnNode(
                indyTemplate.name, indyTemplate.desc, indyTemplate.bsm,
                Arrays.copyOf(indyTemplate.bsmArgs, indyTemplate.bsmArgs.length)
            ));
            il.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$passNameSupplier", "L" + SUPPLIER + ";"));
            return il;
        });
        // Replace `aload_0; invokedynamic` in targetMethod with `aload_0; getfield oalgo$passNameSupplier`
        targetMethod.instructions.set(
            found,
            new FieldInsnNode(GETFIELD, cn.name, "oalgo$passNameSupplier", "L" + SUPPLIER + ";")
        );
    }

    private static void replaceBody(MethodNode mn, InsnList newCode, List<TryCatchBlockNode> tcb) {
        mn.instructions.clear();
        mn.instructions.add(newCode);
        mn.tryCatchBlocks.clear();
        if (tcb != null) mn.tryCatchBlocks.addAll(tcb);
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.maxStack = 0;
        mn.maxLocals = 0;
    }

    // =========================================================================
    // NEW HELPER CLASS: OalgoW09MeshRenderHelper
    // =========================================================================
    private static byte[] buildHelperClass() {
        ClassNode cn = new ClassNode(ASM9);
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(I_CFG_LISTENER);

        addMarker(cn);
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "INSTANCE", "L" + HELPER + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "SECTION_SCRATCH", "Ljava/lang/ThreadLocal;", null, null));

        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_VOLATILE, "earthCurveActive", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_VOLATILE, "showOverlappingQuadErrors", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_VOLATILE, "enableCaveCulling", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_VOLATILE, "caveCullingHeight", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_VOLATILE, "saturationMultiplier", "F", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_VOLATILE, "brightnessMultiplier", "F", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_VOLATILE, "transparency", "L" + TRANSP_ENUM + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_VOLATILE, "debugRenderingColors", "L" + DBG_ENUM + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_VOLATILE, "enableCloudRendering", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_VOLATILE, "enableMultiLayerClouds", "Z", null, null));

        // Per-thread section scratch arrays
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_FINAL, "adjViews", "[L" + COL_VIEW + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_FINAL, "fluidTileIds", "[S", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_FINAL, "adjFaceColors", "[I", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_FINAL, "modelSideHidden", "[Z", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_FINAL, "modelSideSkyLight", "[B", null, null));

        // <init>(Z)V
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "<init>", "(Z)V", null, null);
            InsnList il = new InsnList();
            LabelNode lNull = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFEQ, lNull));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, EDH_DIR, "CARDINAL_COMPASS", "[L" + EDH_DIR + ";"));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new TypeInsnNode(ANEWARRAY, COL_VIEW));
            il.add(new FieldInsnNode(PUTFIELD, HELPER, "adjViews", "[L" + COL_VIEW + ";"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, EDH_DIR, "ALL", "[L" + EDH_DIR + ";"));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new IntInsnNode(NEWARRAY, T_SHORT));
            il.add(new FieldInsnNode(PUTFIELD, HELPER, "fluidTileIds", "[S"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, EDH_DIR, "ALL", "[L" + EDH_DIR + ";"));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new IntInsnNode(NEWARRAY, T_INT));
            il.add(new FieldInsnNode(PUTFIELD, HELPER, "adjFaceColors", "[I"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, EDH_DIR, "ALL", "[L" + EDH_DIR + ";"));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new IntInsnNode(NEWARRAY, T_BOOLEAN));
            il.add(new FieldInsnNode(PUTFIELD, HELPER, "modelSideHidden", "[Z"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, EDH_DIR, "ALL", "[L" + EDH_DIR + ";"));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new IntInsnNode(NEWARRAY, T_BYTE));
            il.add(new FieldInsnNode(PUTFIELD, HELPER, "modelSideSkyLight", "[B"));
            il.add(new InsnNode(RETURN));

            il.add(lNull);
            il.add(new FrameNode(F_NEW, 2, new Object[]{HELPER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, HELPER, "adjViews", "[L" + COL_VIEW + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, HELPER, "fluidTileIds", "[S"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, HELPER, "adjFaceColors", "[I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, HELPER, "modelSideHidden", "[Z"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, HELPER, "modelSideSkyLight", "[B"));
            il.add(new InsnNode(RETURN));
            m.instructions.add(il);
            cn.methods.add(m);
        }

        // getScratch()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getScratch", "()L" + HELPER + ";", null, null);
            InsnList il = new InsnList();
            LabelNode lRet = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, HELPER, "SECTION_SCRATCH", "Ljava/lang/ThreadLocal;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, HELPER));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNONNULL, lRet));
            il.add(new TypeInsnNode(NEW, HELPER));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKESPECIAL, HELPER, "<init>", "(Z)V", false));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new FieldInsnNode(GETSTATIC, HELPER, "SECTION_SCRATCH", "Ljava/lang/ThreadLocal;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
            il.add(lRet);
            il.add(new FrameNode(F_NEW, 1, new Object[]{HELPER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
            m.instructions.add(il);
            cn.methods.add(m);
        }

        // clearCurrentAdjViews()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "clearCurrentAdjViews", "()V", null, null);
            InsnList il = new InsnList();
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, HELPER, "SECTION_SCRATCH", "Ljava/lang/ThreadLocal;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, HELPER));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lEnd));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HELPER, "adjViews", "[L" + COL_VIEW + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lEnd));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(lLoop);
            il.add(new FrameNode(F_NEW, 3, new Object[]{HELPER, "[L" + COL_VIEW + ";", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(AASTORE));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lEnd);
            il.add(new FrameNode(F_NEW, 1, new Object[]{HELPER}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
            m.instructions.add(il);
            cn.methods.add(m);
        }

        // setJomlMatrix(Matrix4f dst, DhApiMat4f src) -> Matrix4f
        {
            MethodNode m = new MethodNode(
                ACC_PUBLIC | ACC_STATIC,
                "setJomlMatrix",
                "(L" + JOML_MAT4F + ";L" + DH_API_MAT4F + ";)L" + JOML_MAT4F + ";",
                null, null
            );
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            String[] fields = {
                "m00", "m10", "m20", "m30",
                "m01", "m11", "m21", "m31",
                "m02", "m12", "m22", "m32",
                "m03", "m13", "m23", "m33"
            };
            for (String fn : fields) {
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new FieldInsnNode(GETFIELD, DH_API_MAT4F, fn, "F"));
            }
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOML_MAT4F, "set", "(FFFFFFFFFFFFFFFF)L" + JOML_MAT4F + ";", false));
            il.add(new InsnNode(ARETURN));
            m.instructions.add(il);
            cn.methods.add(m);
        }

        // refresh()V
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "refresh", "()V", null, null);
            InsnList il = new InsnList();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lDone = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
            il.add(lTryStart);

            // 1. earthCurveActive
            LabelNode lEcFalse = new LabelNode();
            LabelNode lEcStore = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, CFG_EXP, "earthCurveRatio", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new JumpInsnNode(IFEQ, lEcFalse));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(GOTO, lEcStore));
            il.add(lEcFalse);
            il.add(new FrameNode(F_NEW, 0, new Object[]{}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(lEcStore);
            il.add(new FrameNode(F_NEW, 0, new Object[]{}, 1, new Object[]{INTEGER}));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "earthCurveActive", "Z"));

            // 2. showOverlappingQuadErrors
            il.add(new FieldInsnNode(GETSTATIC, CFG_DBG, "showOverlappingQuadErrors", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "showOverlappingQuadErrors", "Z"));

            // 3. enableCaveCulling
            il.add(new FieldInsnNode(GETSTATIC, CFG_CULL, "enableCaveCulling", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "enableCaveCulling", "Z"));

            // 4. caveCullingHeight
            il.add(new FieldInsnNode(GETSTATIC, CFG_CULL, "caveCullingHeight", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "caveCullingHeight", "I"));

            // 5. saturationMultiplier
            il.add(new FieldInsnNode(GETSTATIC, CFG_QUAL, "saturationMultiplier", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Float"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "saturationMultiplier", "F"));

            // 6. brightnessMultiplier
            il.add(new FieldInsnNode(GETSTATIC, CFG_QUAL, "brightnessMultiplier", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Float"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "brightnessMultiplier", "F"));

            // 7. transparency
            il.add(new FieldInsnNode(GETSTATIC, CFG_QUAL, "transparency", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, TRANSP_ENUM));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "transparency", "L" + TRANSP_ENUM + ";"));

            // 8. debugRenderingColors
            il.add(new FieldInsnNode(GETSTATIC, CFG_DBG, "debugRenderingColors", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, DBG_ENUM));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "debugRenderingColors", "L" + DBG_ENUM + ";"));

            // 9. enableCloudRendering
            il.add(new FieldInsnNode(GETSTATIC, CFG_GEN, "enableCloudRendering", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "enableCloudRendering", "Z"));

            // 10. enableMultiLayerClouds
            il.add(new FieldInsnNode(GETSTATIC, CFG_GEN, "enableMultiLayerClouds", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "enableMultiLayerClouds", "Z"));

            il.add(lTryEnd);
            il.add(new JumpInsnNode(GOTO, lDone));
            il.add(lCatch);
            il.add(new FrameNode(F_NEW, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(POP));
            il.add(lDone);
            il.add(new FrameNode(F_NEW, 0, new Object[]{}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
            m.instructions.add(il);
            cn.methods.add(m);
        }

        // onConfigValueSet()V and onUiModify()V
        for (String mname : new String[]{"onConfigValueSet", "onUiModify"}) {
            MethodNode m = new MethodNode(ACC_PUBLIC, mname, "()V", null, null);
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, HELPER, "refresh", "()V", false));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // <clinit>
        {
            MethodNode m = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            InsnList il = new InsnList();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lDone = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "earthCurveActive", "Z"));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "showOverlappingQuadErrors", "Z"));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "enableCaveCulling", "Z"));
            il.add(new IntInsnNode(BIPUSH, 40));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "caveCullingHeight", "I"));
            il.add(new InsnNode(FCONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "saturationMultiplier", "F"));
            il.add(new InsnNode(FCONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "brightnessMultiplier", "F"));
            il.add(new FieldInsnNode(GETSTATIC, TRANSP_ENUM, "COMPLETE", "L" + TRANSP_ENUM + ";"));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "transparency", "L" + TRANSP_ENUM + ";"));
            il.add(new FieldInsnNode(GETSTATIC, DBG_ENUM, "OFF", "L" + DBG_ENUM + ";"));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "debugRenderingColors", "L" + DBG_ENUM + ";"));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "enableCloudRendering", "Z"));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "enableMultiLayerClouds", "Z"));

            il.add(new TypeInsnNode(NEW, HELPER));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESPECIAL, HELPER, "<init>", "(Z)V", false));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "INSTANCE", "L" + HELPER + ";"));

            il.add(new TypeInsnNode(NEW, "java/lang/ThreadLocal"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTSTATIC, HELPER, "SECTION_SCRATCH", "Ljava/lang/ThreadLocal;"));

            il.add(lTryStart);
            String[][] entries = {
                {CFG_EXP, "earthCurveRatio"},
                {CFG_DBG, "showOverlappingQuadErrors"},
                {CFG_CULL, "enableCaveCulling"},
                {CFG_CULL, "caveCullingHeight"},
                {CFG_QUAL, "saturationMultiplier"},
                {CFG_QUAL, "brightnessMultiplier"},
                {CFG_QUAL, "transparency"},
                {CFG_DBG, "debugRenderingColors"},
                {CFG_GEN, "enableCloudRendering"},
                {CFG_GEN, "enableMultiLayerClouds"},
            };
            for (String[] pair : entries) {
                il.add(new FieldInsnNode(GETSTATIC, pair[0], pair[1], "L" + CFG_ENTRY + ";"));
                il.add(new FieldInsnNode(GETSTATIC, HELPER, "INSTANCE", "L" + HELPER + ";"));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "addListener", "(L" + I_CFG_LISTENER + ";)V", false));
            }
            il.add(new MethodInsnNode(INVOKESTATIC, HELPER, "refresh", "()V", false));
            il.add(lTryEnd);
            il.add(new JumpInsnNode(GOTO, lDone));
            il.add(lCatch);
            il.add(new FrameNode(F_NEW, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(POP));
            il.add(lDone);
            il.add(new FrameNode(F_NEW, 0, new Object[]{}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
            m.instructions.add(il);
            cn.methods.add(m);
        }

        return writeAndVerify(cn);
    }

    // =========================================================================
    // 1. DhFrustumBounds
    // =========================================================================
    private static void patchDhFrustumBounds(ClassNode cn) {
        ensureField(cn, ACC_PRIVATE | ACC_FINAL, "oalgo$matScratch", "L" + JOML_MAT4F + ";");
        MethodNode ctor = requireMethod(cn, "<init>", "()V");
        insertBeforeReturns(ctor, () -> {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(NEW, JOML_MAT4F));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, JOML_MAT4F, "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTFIELD, FRUSTUM, "oalgo$matScratch", "L" + JOML_MAT4F + ";"));
            return il;
        });

        MethodNode update = requireMethod(cn, "update", "(IIL" + DH_API_MAT4F + ";)V");
        {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(I2F));
            il.add(new FieldInsnNode(PUTFIELD, FRUSTUM, "worldMinY", "F"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(I2F));
            il.add(new FieldInsnNode(PUTFIELD, FRUSTUM, "worldMaxY", "F"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FRUSTUM, "frustum", "L" + JOML_FRUSTUM + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FRUSTUM, "oalgo$matScratch", "L" + JOML_MAT4F + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, HELPER, "setJomlMatrix",
                "(L" + JOML_MAT4F + ";L" + DH_API_MAT4F + ";)L" + JOML_MAT4F + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOML_FRUSTUM, "set",
                "(L" + JOML_MAT4FC + ";)L" + JOML_FRUSTUM + ";", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));
            replaceBody(update, il, null);
        }

        MethodNode intersects = requireMethod(cn, "intersects", "(IIII)Z");
        {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FRUSTUM, "frustum", "L" + JOML_FRUSTUM + ";"));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(I2F));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FRUSTUM, "worldMinY", "F"));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(I2F));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(I2F));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FRUSTUM, "worldMaxY", "F"));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(I2F));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOML_FRUSTUM, "testAab", "(FFFFFF)Z", false));
            il.add(new InsnNode(IRETURN));
            replaceBody(intersects, il, null);
        }
        addMarker(cn);
    }

    // =========================================================================
    // 2. RenderBufferHandler
    // =========================================================================
    private static void patchRenderBufferHandler(ClassNode cn) {
        // 2a. distanceSquaredToCamera: `/ 2.0` -> `* 0.5`
        MethodNode dist = requireMethod(cn, "distanceSquaredToCamera", "(J)D");
        boolean replacedDiv = false;
        for (AbstractInsnNode n = dist.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && Double.valueOf(2.0).equals(ldc.cst)) {
                AbstractInsnNode nxt = ldc.getNext();
                if (nxt != null && nxt.getOpcode() == DDIV) {
                    ldc.cst = Double.valueOf(0.5);
                    dist.instructions.set(nxt, new InsnNode(DMUL));
                    replacedDiv = true;
                    break;
                }
            }
        }
        if (!replacedDiv) {
            throw new IllegalStateException("Expected `/ 2.0` in RenderBufferHandler.distanceSquaredToCamera");
        }

        // 2b. buildRenderList: replace tempProcessNodeList.iterator() loop with indexed loop
        MethodNode build = requireMethod(cn, "buildRenderList", "(L" + RENDER_PARAM + ";)V");
        MethodInsnNode iterCall = null;
        for (AbstractInsnNode n = build.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                    && "java/util/ArrayList".equals(mi.owner)
                    && "iterator".equals(mi.name)
                    && "()Ljava/util/Iterator;".equals(mi.desc)) {
                iterCall = mi;
                break;
            }
        }
        if (iterCall == null) {
            throw new IllegalStateException("Missing ArrayList.iterator() in RenderBufferHandler.buildRenderList");
        }
        // Locate: aload_0; getfield tempProcessNodeList; invokevirtual iterator(); astore 5
        AbstractInsnNode getList = iterCall.getPrevious();
        AbstractInsnNode aload0 = getList != null ? getList.getPrevious() : null;
        AbstractInsnNode astore5 = iterCall.getNext();
        if (!(aload0 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0)
                || !(getList instanceof FieldInsnNode fi && "tempProcessNodeList".equals(fi.name))
                || !(astore5 instanceof VarInsnNode vs5 && vs5.getOpcode() == ASTORE && vs5.var == 5)) {
            throw new IllegalStateException("Unexpected iterator init sequence in RenderBufferHandler.buildRenderList");
        }

        // Find loop header: aload 5; invokeinterface hasNext()Z; ifeq L_AFTER; aload 5; invokeinterface next(); checkcast LodRenderSection; astore 6
        AbstractInsnNode cur = astore5.getNext();
        while (cur != null && !(cur instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 5)) {
            cur = cur.getNext();
        }
        AbstractInsnNode aload5a = cur;
        AbstractInsnNode hasNext = aload5a != null ? aload5a.getNext() : null;
        AbstractInsnNode ifeqAfter = hasNext != null ? hasNext.getNext() : null;
        AbstractInsnNode aload5b = ifeqAfter != null ? ifeqAfter.getNext() : null;
        AbstractInsnNode nextCall = aload5b != null ? aload5b.getNext() : null;
        AbstractInsnNode checkCast = nextCall != null ? nextCall.getNext() : null;
        if (!(aload5a instanceof VarInsnNode)
                || !(hasNext instanceof MethodInsnNode mh && "hasNext".equals(mh.name))
                || !(ifeqAfter instanceof JumpInsnNode jmp && jmp.getOpcode() == IFEQ)
                || !(aload5b instanceof VarInsnNode)
                || !(nextCall instanceof MethodInsnNode mn2 && "next".equals(mn2.name))
                || !(checkCast instanceof TypeInsnNode tc && tc.getOpcode() == CHECKCAST)) {
            throw new IllegalStateException("Unexpected iterator loop header in RenderBufferHandler.buildRenderList");
        }
        LabelNode lAfter = jmp.label;

        // Replace `aload_0; getfield tempProcessNodeList; invokevirtual iterator; astore 5` -> `iconst_m1; istore 5`
        build.instructions.insertBefore(aload0, new InsnNode(ICONST_M1));
        build.instructions.insertBefore(aload0, new VarInsnNode(ISTORE, 5));
        build.instructions.remove(aload0);
        build.instructions.remove(getList);
        build.instructions.remove(iterCall);
        build.instructions.remove(astore5);

        // Replace `aload 5; hasNext; ifeq L_AFTER; aload 5; next` with indexed access (keep checkcast + astore 6)
        InsnList hdr = new InsnList();
        hdr.add(new IincInsnNode(5, 1));
        hdr.add(new VarInsnNode(ILOAD, 5));
        hdr.add(new VarInsnNode(ALOAD, 0));
        hdr.add(new FieldInsnNode(GETFIELD, RBH, "tempProcessNodeList", "Ljava/util/ArrayList;"));
        hdr.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        hdr.add(new JumpInsnNode(IF_ICMPGE, lAfter));
        hdr.add(new VarInsnNode(ALOAD, 0));
        hdr.add(new FieldInsnNode(GETFIELD, RBH, "tempProcessNodeList", "Ljava/util/ArrayList;"));
        hdr.add(new VarInsnNode(ILOAD, 5));
        hdr.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        build.instructions.insertBefore(aload5a, hdr);
        build.instructions.remove(aload5a);
        build.instructions.remove(hasNext);
        build.instructions.remove(ifeqAfter);
        build.instructions.remove(aload5b);
        build.instructions.remove(nextCall);

        // Update all F_FULL frames where slot 5 was java/util/Iterator -> INTEGER
        for (AbstractInsnNode n = build.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() > 5
                    && "java/util/Iterator".equals(fn.local.get(5))) {
                fn.local.set(5, INTEGER);
            }
        }
        if (build.localVariables != null) build.localVariables.clear();
        addMarker(cn);
    }

    // =========================================================================
    // 3. CloudRenderHandler
    // =========================================================================
    private static void patchCloudRenderHandler(ClassNode cn) {
        ensureField(cn, ACC_PRIVATE | ACC_FINAL, "oalgo$cloudOriginScratch", "L" + DH_API_VEC3D + ";");
        MethodNode ctor = requireMethod(cn, "<init>",
            "(L" + I_DH_CLIENT_LVL + ";Lcom/seibel/distanthorizons/api/interfaces/render/IDhApiCustomRenderRegister;)V");
        insertBeforeReturns(ctor, () -> {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(NEW, DH_API_VEC3D));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, DH_API_VEC3D, "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTFIELD, CLOUD, "oalgo$cloudOriginScratch", "L" + DH_API_VEC3D + ";"));
            return il;
        });

        // Add primitive zero-alloc helper: oalgo$shouldCloudBeCulled(FFFLCloudParams;LDhVec3d;)Z
        MethodNode cullHelper = new MethodNode(
            ACC_PRIVATE,
            "oalgo$shouldCloudBeCulled",
            "(FFFL" + CLOUD_PARAMS + ";L" + DH_VEC3D + ";)Z",
            null, null
        );
        {
            // Locals:
            // 0: this, 1: cx (F), 2: cy (F), 3: cz (F), 4: params, 5: camPos
            // 6: look (DhVec3f), 7-8: maxDistSq (D), 9: allTooFar (I), 10: allBehind (I)
            // 11: w (F), 12: cornerIdx (I), 13-14: cornerX (D), 15-16: cornerZ (D), 17-18: dx (D), 19-20: dz (D)
            // 21: vx (F), 22: vy (F), 23: vz (F), 24: lenSq (F), 25: invLen (F)
            InsnList il = new InsnList();
            LabelNode lCheckCorners = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lBit1Zero = new LabelNode();
            LabelNode lHaveX = new LabelNode();
            LabelNode lBit0Zero = new LabelNode();
            LabelNode lHaveZ = new LabelNode();
            LabelNode lSkipFar = new LabelNode();
            LabelNode lNoNorm = new LabelNode();
            LabelNode lHaveInvLen = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lAfterLoop = new LabelNode();
            LabelNode lRetFalse = new LabelNode();

            // Center 3x3 clouds never culled
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "instanceOffsetX", "I"));
            il.add(new InsnNode(ICONST_M1));
            il.add(new JumpInsnNode(IF_ICMPLT, lCheckCorners));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "instanceOffsetX", "I"));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPGT, lCheckCorners));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "instanceOffsetZ", "I"));
            il.add(new InsnNode(ICONST_M1));
            il.add(new JumpInsnNode(IF_ICMPLT, lCheckCorners));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "instanceOffsetZ", "I"));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPGT, lCheckCorners));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lCheckCorners);
            il.add(new FrameNode(F_NEW, 6, new Object[]{CLOUD, FLOAT, FLOAT, FLOAT, CLOUD_PARAMS, DH_VEC3D}, 0, new Object[]{}));

            il.add(new FieldInsnNode(GETSTATIC, CLOUD, "MC_RENDER", "L" + I_MC_RENDER + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_MC_RENDER, "getLookAtVector", "()L" + DH_VEC3F + ";", true));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_VEC3F, "normalize", "()Z", false));
            il.add(new InsnNode(POP));

            // double maxDist = Math.max(lodChunkRenderDistanceRadius.get(), 256) * 16 * 1.5; maxDistSq = maxDist * maxDist
            il.add(new FieldInsnNode(GETSTATIC, CFG_QUAL, "lodChunkRenderDistanceRadius", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new IntInsnNode(SIPUSH, 256));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new InsnNode(IMUL));
            il.add(new InsnNode(I2D));
            il.add(new LdcInsnNode(Double.valueOf(1.5)));
            il.add(new InsnNode(DMUL));
            il.add(new InsnNode(DUP2));
            il.add(new InsnNode(DMUL));
            il.add(new VarInsnNode(DSTORE, 7));

            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 9));  // allTooFar = true
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 10)); // allBehind = true
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "widthInBlocks", "I"));
            il.add(new InsnNode(I2F));
            il.add(new VarInsnNode(FSTORE, 11)); // w
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 12)); // idx = 0..3

            Object[] loopLocals = new Object[]{
                CLOUD, FLOAT, FLOAT, FLOAT, CLOUD_PARAMS, DH_VEC3D,
                DH_VEC3F, DOUBLE, INTEGER, INTEGER, FLOAT, INTEGER
            };
            il.add(lLoop);
            il.add(new FrameNode(F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new InsnNode(ICONST_4));
            il.add(new JumpInsnNode(IF_ICMPGE, lAfterLoop));

            // cornerX = ((idx & 2) != 0) ? (cx + w) : cx
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IAND));
            il.add(new JumpInsnNode(IFEQ, lBit1Zero));
            il.add(new VarInsnNode(FLOAD, 1));
            il.add(new VarInsnNode(FLOAD, 11));
            il.add(new InsnNode(FADD));
            il.add(new InsnNode(F2D));
            il.add(new JumpInsnNode(GOTO, lHaveX));
            il.add(lBit1Zero);
            il.add(new FrameNode(F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(FLOAD, 1));
            il.add(new InsnNode(F2D));
            il.add(lHaveX);
            il.add(new FrameNode(F_NEW, loopLocals.length, loopLocals, 1, new Object[]{DOUBLE}));
            il.add(new VarInsnNode(DSTORE, 13));

            // cornerZ = ((idx & 1) != 0) ? (cz + w) : cz
            Object[] loopLocalsX = new Object[]{
                CLOUD, FLOAT, FLOAT, FLOAT, CLOUD_PARAMS, DH_VEC3D,
                DH_VEC3F, DOUBLE, INTEGER, INTEGER, FLOAT, INTEGER, DOUBLE
            };
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IAND));
            il.add(new JumpInsnNode(IFEQ, lBit0Zero));
            il.add(new VarInsnNode(FLOAD, 3));
            il.add(new VarInsnNode(FLOAD, 11));
            il.add(new InsnNode(FADD));
            il.add(new InsnNode(F2D));
            il.add(new JumpInsnNode(GOTO, lHaveZ));
            il.add(lBit0Zero);
            il.add(new FrameNode(F_NEW, loopLocalsX.length, loopLocalsX, 0, new Object[]{}));
            il.add(new VarInsnNode(FLOAD, 3));
            il.add(new InsnNode(F2D));
            il.add(lHaveZ);
            il.add(new FrameNode(F_NEW, loopLocalsX.length, loopLocalsX, 1, new Object[]{DOUBLE}));
            il.add(new VarInsnNode(DSTORE, 15));

            // dx = cornerX - camPos.x; dz = cornerZ - camPos.z
            il.add(new VarInsnNode(DLOAD, 13));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3D, "x", "D"));
            il.add(new InsnNode(DSUB));
            il.add(new VarInsnNode(DSTORE, 17));

            il.add(new VarInsnNode(DLOAD, 15));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3D, "z", "D"));
            il.add(new InsnNode(DSUB));
            il.add(new VarInsnNode(DSTORE, 19));

            // if (dx*dx + dz*dz <= maxDistSq) allTooFar = false
            il.add(new VarInsnNode(DLOAD, 17));
            il.add(new VarInsnNode(DLOAD, 17));
            il.add(new InsnNode(DMUL));
            il.add(new VarInsnNode(DLOAD, 19));
            il.add(new VarInsnNode(DLOAD, 19));
            il.add(new InsnNode(DMUL));
            il.add(new InsnNode(DADD));
            il.add(new VarInsnNode(DLOAD, 7));
            il.add(new InsnNode(DCMPG));
            il.add(new JumpInsnNode(IFGT, lSkipFar));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 9));

            Object[] loopLocalsXZ = new Object[]{
                CLOUD, FLOAT, FLOAT, FLOAT, CLOUD_PARAMS, DH_VEC3D,
                DH_VEC3F, DOUBLE, INTEGER, INTEGER, FLOAT, INTEGER, DOUBLE, DOUBLE, DOUBLE, DOUBLE
            };
            il.add(lSkipFar);
            il.add(new FrameNode(F_NEW, loopLocalsXZ.length, loopLocalsXZ, 0, new Object[]{}));

            // vx = (float) dx, vy = (float)((double)cy - camPos.y), vz = (float) dz
            il.add(new VarInsnNode(DLOAD, 17));
            il.add(new InsnNode(D2F));
            il.add(new VarInsnNode(FSTORE, 21));
            il.add(new VarInsnNode(FLOAD, 2));
            il.add(new InsnNode(F2D));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3D, "y", "D"));
            il.add(new InsnNode(DSUB));
            il.add(new InsnNode(D2F));
            il.add(new VarInsnNode(FSTORE, 22));
            il.add(new VarInsnNode(DLOAD, 19));
            il.add(new InsnNode(D2F));
            il.add(new VarInsnNode(FSTORE, 23));

            // lenSq = vx*vx + vy*vy + vz*vz
            il.add(new VarInsnNode(FLOAD, 21));
            il.add(new VarInsnNode(FLOAD, 21));
            il.add(new InsnNode(FMUL));
            il.add(new VarInsnNode(FLOAD, 22));
            il.add(new VarInsnNode(FLOAD, 22));
            il.add(new InsnNode(FMUL));
            il.add(new InsnNode(FADD));
            il.add(new VarInsnNode(FLOAD, 23));
            il.add(new VarInsnNode(FLOAD, 23));
            il.add(new InsnNode(FMUL));
            il.add(new InsnNode(FADD));
            il.add(new VarInsnNode(FSTORE, 24));

            Object[] loopLocalsV = new Object[]{
                CLOUD, FLOAT, FLOAT, FLOAT, CLOUD_PARAMS, DH_VEC3D,
                DH_VEC3F, DOUBLE, INTEGER, INTEGER, FLOAT, INTEGER, DOUBLE, DOUBLE, DOUBLE, DOUBLE,
                FLOAT, FLOAT, FLOAT, FLOAT
            };
            il.add(new VarInsnNode(FLOAD, 24));
            il.add(new InsnNode(F2D));
            il.add(new LdcInsnNode(Double.valueOf(1.0E-5)));
            il.add(new InsnNode(DCMPG));
            il.add(new JumpInsnNode(IFLT, lNoNorm));
            il.add(new InsnNode(FCONST_1));
            il.add(new VarInsnNode(FLOAD, 24));
            il.add(new InsnNode(F2D));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false));
            il.add(new InsnNode(D2F));
            il.add(new InsnNode(FDIV));
            il.add(new JumpInsnNode(GOTO, lHaveInvLen));
            il.add(lNoNorm);
            il.add(new FrameNode(F_NEW, loopLocalsV.length, loopLocalsV, 0, new Object[]{}));
            il.add(new InsnNode(FCONST_1));
            il.add(lHaveInvLen);
            il.add(new FrameNode(F_NEW, loopLocalsV.length, loopLocalsV, 1, new Object[]{FLOAT}));
            il.add(new VarInsnNode(FSTORE, 25));

            // dot = look.x*(vx*invLen) + look.y*(vy*invLen) + look.z*(vz*invLen)
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3F, "x", "F"));
            il.add(new VarInsnNode(FLOAD, 21));
            il.add(new VarInsnNode(FLOAD, 25));
            il.add(new InsnNode(FMUL));
            il.add(new InsnNode(FMUL));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3F, "y", "F"));
            il.add(new VarInsnNode(FLOAD, 22));
            il.add(new VarInsnNode(FLOAD, 25));
            il.add(new InsnNode(FMUL));
            il.add(new InsnNode(FMUL));
            il.add(new InsnNode(FADD));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3F, "z", "F"));
            il.add(new VarInsnNode(FLOAD, 23));
            il.add(new VarInsnNode(FLOAD, 25));
            il.add(new InsnNode(FMUL));
            il.add(new InsnNode(FMUL));
            il.add(new InsnNode(FADD));
            il.add(new InsnNode(FCONST_0));
            il.add(new InsnNode(FCMPL));
            il.add(new JumpInsnNode(IFLE, lNext));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 10));

            il.add(lNext);
            il.add(new FrameNode(F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
            il.add(new IincInsnNode(12, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lAfterLoop);
            il.add(new FrameNode(F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new JumpInsnNode(IFNE, lRetFalse)); // Wait: if allTooFar != 0 -> return 1 (culled)
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new JumpInsnNode(IFNE, lRetFalse));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            il.add(lRetFalse);
            il.add(new FrameNode(F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            cullHelper.instructions.add(il);
            cn.methods.add(cullHelper);
        }

        // Delegate original shouldCloudBeCulled to oalgo$shouldCloudBeCulled
        MethodNode origCull = requireMethod(cn, "shouldCloudBeCulled", "(FFFL" + CLOUD_PARAMS + ";)Z");
        {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(FLOAD, 1));
            il.add(new VarInsnNode(FLOAD, 2));
            il.add(new VarInsnNode(FLOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETSTATIC, CLOUD, "MC_RENDER", "L" + I_MC_RENDER + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_MC_RENDER, "getCameraExactPosition", "()L" + DH_VEC3D + ";", true));
            il.add(new MethodInsnNode(INVOKESPECIAL, CLOUD, "oalgo$shouldCloudBeCulled",
                "(FFFL" + CLOUD_PARAMS + ";L" + DH_VEC3D + ";)Z", false));
            il.add(new InsnNode(IRETURN));
            replaceBody(origCull, il, null);
        }

        // Rewrite preRender(DhApiRenderParam, CloudParams)
        MethodNode preRender = requireMethod(cn, "preRender", "(L" + API_RENDER_PARAM + ";L" + CLOUD_PARAMS + ";)V");
        {
            // Locals:
            // 0: this, 1: renderParam, 2: params, 3: group, 4: active (I), 5: lvl
            // 6-7: now (J), 8: dt (F), 9: dxSpeed (F), 10: camPos (DhVec3d)
            // 11: camX (I), 12: camZ (I), 13: cellX (I), 14: cellZ (I), 15: baseX (F), 16: baseZ (F)
            // 17: cx (F), 18: cy (F), 19: cz (F), 20: orig (DhApiVec3d), 21: cloudColor (Color), 22: iter (Iterator)
            InsnList il = new InsnList();
            LabelNode lDeactivateAndRet = new LabelNode();
            LabelNode lRetAfterDeact = new LabelNode();
            LabelNode lActive = new LabelNode();
            LabelNode lCamFallback = new LabelNode();
            LabelNode lHaveCam = new LabelNode();
            LabelNode lXNonNeg = new LabelNode();
            LabelNode lZNonNeg = new LabelNode();
            LabelNode lNotCulled = new LabelNode();
            LabelNode lSkipSetAct = new LabelNode();
            LabelNode lColorLoop = new LabelNode();
            LabelNode lColorLoopEnd = new LabelNode();
            LabelNode lDone = new LabelNode();

            // group = boxGroupByOffset[params.instanceOffsetY][params.instanceOffsetX + 5][params.instanceOffsetZ + 5]
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLOUD, "boxGroupByOffset", "[[[L" + BOX_GROUP + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "instanceOffsetY", "I"));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "instanceOffsetX", "I"));
            il.add(new InsnNode(ICONST_5));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "instanceOffsetZ", "I"));
            il.add(new InsnNode(ICONST_5));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 3));

            // Fast-path: volatile enableCloudRendering & enableMultiLayerClouds
            il.add(new FieldInsnNode(GETSTATIC, HELPER, "enableCloudRendering", "Z"));
            il.add(new JumpInsnNode(IFEQ, lDeactivateAndRet));
            il.add(new FieldInsnNode(GETSTATIC, HELPER, "enableMultiLayerClouds", "Z"));
            il.add(new JumpInsnNode(IFNE, lActive));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "instanceOffsetY", "I"));
            il.add(new JumpInsnNode(IFEQ, lActive));

            il.add(lDeactivateAndRet);
            il.add(new FrameNode(F_NEW, 4, new Object[]{CLOUD, API_RENDER_PARAM, CLOUD_PARAMS, BOX_GROUP}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BOX_GROUP, "isActive", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lRetAfterDeact));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BOX_GROUP, "setActive", "(Z)V", true));
            il.add(lRetAfterDeact);
            il.add(new FrameNode(F_NEW, 4, new Object[]{CLOUD, API_RENDER_PARAM, CLOUD_PARAMS, BOX_GROUP}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));

            il.add(lActive);
            il.add(new FrameNode(F_NEW, 4, new Object[]{CLOUD, API_RENDER_PARAM, CLOUD_PARAMS, BOX_GROUP}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLOUD, "level", "L" + I_DH_CLIENT_LVL + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_DH_CLIENT_LVL, "getClientLevelWrapper", "()L" + I_CLIENT_LVL + ";", true));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lRetAfterDeact));

            // Time / drift update
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
            il.add(new VarInsnNode(LSTORE, 6));
            il.add(new VarInsnNode(LLOAD, 6));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "lastFrameTime", "J"));
            il.add(new InsnNode(LSUB));
            il.add(new InsnNode(L2F));
            il.add(new LdcInsnNode(Float.valueOf(1000.0f)));
            il.add(new InsnNode(FDIV));
            il.add(new VarInsnNode(FSTORE, 8));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(LLOAD, 6));
            il.add(new FieldInsnNode(PUTFIELD, CLOUD_PARAMS, "lastFrameTime", "J"));
            il.add(new LdcInsnNode(Float.valueOf(6.0f)));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "heightSpeedOffset", "F"));
            il.add(new InsnNode(FADD));
            il.add(new VarInsnNode(FLOAD, 8));
            il.add(new InsnNode(FMUL));
            il.add(new VarInsnNode(FSTORE, 9));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(DUP));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "deltaOffsetX", "F"));
            il.add(new VarInsnNode(FLOAD, 9));
            il.add(new InsnNode(FSUB));
            il.add(new FieldInsnNode(PUTFIELD, CLOUD_PARAMS, "deltaOffsetX", "F"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(DUP));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "deltaOffsetX", "F"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "widthInBlocks", "I"));
            il.add(new InsnNode(I2F));
            il.add(new InsnNode(FREM));
            il.add(new FieldInsnNode(PUTFIELD, CLOUD_PARAMS, "deltaOffsetX", "F"));

            // Reuse ((RenderParam) renderParam).exactCameraPosition
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, RENDER_PARAM));
            il.add(new JumpInsnNode(IFEQ, lCamFallback));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, RENDER_PARAM));
            il.add(new FieldInsnNode(GETFIELD, RENDER_PARAM, "exactCameraPosition", "L" + DH_VEC3D + ";"));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNONNULL, lHaveCam));

            Object[] preCamLocals = new Object[]{
                CLOUD, API_RENDER_PARAM, CLOUD_PARAMS, BOX_GROUP, TOP, I_CLIENT_LVL,
                LONG, FLOAT, FLOAT
            };
            il.add(lCamFallback);
            il.add(new FrameNode(F_NEW, preCamLocals.length, preCamLocals, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, CLOUD, "MC_RENDER", "L" + I_MC_RENDER + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_MC_RENDER, "getCameraExactPosition", "()L" + DH_VEC3D + ";", true));
            il.add(new VarInsnNode(ASTORE, 10));

            Object[] haveCamLocals = new Object[]{
                CLOUD, API_RENDER_PARAM, CLOUD_PARAMS, BOX_GROUP, TOP, I_CLIENT_LVL,
                LONG, FLOAT, FLOAT, DH_VEC3D
            };
            il.add(lHaveCam);
            il.add(new FrameNode(F_NEW, haveCamLocals.length, haveCamLocals, 0, new Object[]{}));

            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3D, "x", "D"));
            il.add(new InsnNode(D2I));
            il.add(new VarInsnNode(ISTORE, 11));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3D, "z", "D"));
            il.add(new InsnNode(D2I));
            il.add(new VarInsnNode(ISTORE, 12));

            Object[] haveXZLocals = new Object[]{
                CLOUD, API_RENDER_PARAM, CLOUD_PARAMS, BOX_GROUP, TOP, I_CLIENT_LVL,
                LONG, FLOAT, FLOAT, DH_VEC3D, INTEGER, INTEGER
            };
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new JumpInsnNode(IFGE, lXNonNeg));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "widthInBlocks", "I"));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 11));
            il.add(lXNonNeg);
            il.add(new FrameNode(F_NEW, haveXZLocals.length, haveXZLocals, 0, new Object[]{}));

            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new JumpInsnNode(IFGE, lZNonNeg));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "widthInBlocks", "I"));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 12));
            il.add(lZNonNeg);
            il.add(new FrameNode(F_NEW, haveXZLocals.length, haveXZLocals, 0, new Object[]{}));

            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "widthInBlocks", "I"));
            il.add(new InsnNode(IDIV));
            il.add(new VarInsnNode(ISTORE, 13));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "widthInBlocks", "I"));
            il.add(new InsnNode(IDIV));
            il.add(new VarInsnNode(ISTORE, 14));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "widthInBlocks", "I"));
            il.add(new InsnNode(IMUL));
            il.add(new InsnNode(I2F));
            il.add(new VarInsnNode(FSTORE, 15));
            il.add(new VarInsnNode(ILOAD, 14));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "widthInBlocks", "I"));
            il.add(new InsnNode(IMUL));
            il.add(new InsnNode(I2F));
            il.add(new VarInsnNode(FSTORE, 16));

            // cx, cy, cz
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "deltaOffsetX", "F"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "instanceOffsetX", "I"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "widthInBlocks", "I"));
            il.add(new InsnNode(IMUL));
            il.add(new InsnNode(I2F));
            il.add(new InsnNode(FADD));
            il.add(new VarInsnNode(FLOAD, 15));
            il.add(new InsnNode(FADD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "halfWidthInBlocks", "I"));
            il.add(new InsnNode(I2F));
            il.add(new InsnNode(FADD));
            il.add(new VarInsnNode(FSTORE, 17));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLOUD, "level", "L" + I_DH_CLIENT_LVL + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_DH_CLIENT_LVL, "getLevelWrapper", "()L" + I_LVL + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_LVL, "getMaxHeight", "()I", true));
            il.add(new IntInsnNode(BIPUSH, 100));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "heightOffset", "I"));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(I2F));
            il.add(new VarInsnNode(FSTORE, 18));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "deltaOffsetZ", "F"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "instanceOffsetZ", "I"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "widthInBlocks", "I"));
            il.add(new InsnNode(IMUL));
            il.add(new InsnNode(I2F));
            il.add(new InsnNode(FADD));
            il.add(new VarInsnNode(FLOAD, 16));
            il.add(new InsnNode(FADD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "halfWidthInBlocks", "I"));
            il.add(new InsnNode(I2F));
            il.add(new InsnNode(FADD));
            il.add(new VarInsnNode(FSTORE, 19));

            // Cull check — if culled, deactivate & return immediately!
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(FLOAD, 17));
            il.add(new VarInsnNode(FLOAD, 18));
            il.add(new VarInsnNode(FLOAD, 19));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKESPECIAL, CLOUD, "oalgo$shouldCloudBeCulled",
                "(FFFL" + CLOUD_PARAMS + ";L" + DH_VEC3D + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNotCulled));
            il.add(new JumpInsnNode(GOTO, lDeactivateAndRet));

            Object[] visLocals = new Object[]{
                CLOUD, API_RENDER_PARAM, CLOUD_PARAMS, BOX_GROUP, TOP, I_CLIENT_LVL,
                LONG, FLOAT, FLOAT, DH_VEC3D, INTEGER, INTEGER, INTEGER, INTEGER, FLOAT, FLOAT,
                FLOAT, FLOAT, FLOAT
            };
            il.add(lNotCulled);
            il.add(new FrameNode(F_NEW, visLocals.length, visLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BOX_GROUP, "isActive", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lSkipSetAct));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BOX_GROUP, "setActive", "(Z)V", true));
            il.add(lSkipSetAct);
            il.add(new FrameNode(F_NEW, visLocals.length, visLocals, 0, new Object[]{}));

            // Reuse oalgo$cloudOriginScratch (0 allocations)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CLOUD, "oalgo$cloudOriginScratch", "L" + DH_API_VEC3D + ";"));
            il.add(new VarInsnNode(ASTORE, 20));
            il.add(new VarInsnNode(ALOAD, 20));
            il.add(new VarInsnNode(FLOAD, 17));
            il.add(new InsnNode(F2D));
            il.add(new FieldInsnNode(PUTFIELD, DH_API_VEC3D, "x", "D"));
            il.add(new VarInsnNode(ALOAD, 20));
            il.add(new VarInsnNode(FLOAD, 18));
            il.add(new InsnNode(F2D));
            il.add(new FieldInsnNode(PUTFIELD, DH_API_VEC3D, "y", "D"));
            il.add(new VarInsnNode(ALOAD, 20));
            il.add(new VarInsnNode(FLOAD, 19));
            il.add(new InsnNode(F2D));
            il.add(new FieldInsnNode(PUTFIELD, DH_API_VEC3D, "z", "D"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 20));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BOX_GROUP, "setOriginBlockPos", "(L" + DH_API_VEC3D + ";)V", true));

            // Color update
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, API_RENDER_PARAM, "partialTicks", "F"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, I_CLIENT_LVL, "getCloudColor", "(F)Ljava/awt/Color;", true));
            il.add(new VarInsnNode(ASTORE, 21));
            il.add(new VarInsnNode(ALOAD, 21));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CLOUD_PARAMS, "previousColor", "Ljava/awt/Color;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/awt/Color", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFNE, lDone));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BOX_GROUP, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 22));

            Object[] colorLocals = new Object[]{
                CLOUD, API_RENDER_PARAM, CLOUD_PARAMS, BOX_GROUP, TOP, I_CLIENT_LVL,
                LONG, FLOAT, FLOAT, DH_VEC3D, INTEGER, INTEGER, INTEGER, INTEGER, FLOAT, FLOAT,
                FLOAT, FLOAT, FLOAT, DH_API_VEC3D, "java/awt/Color", "java/util/Iterator"
            };
            il.add(lColorLoop);
            il.add(new FrameNode(F_NEW, colorLocals.length, colorLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 22));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lColorLoopEnd));
            il.add(new VarInsnNode(ALOAD, 22));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, RENDERABLE_BOX));
            il.add(new VarInsnNode(ALOAD, 21));
            il.add(new FieldInsnNode(PUTFIELD, RENDERABLE_BOX, "color", "Ljava/awt/Color;"));
            il.add(new JumpInsnNode(GOTO, lColorLoop));

            il.add(lColorLoopEnd);
            il.add(new FrameNode(F_NEW, colorLocals.length, colorLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 21));
            il.add(new FieldInsnNode(PUTFIELD, CLOUD_PARAMS, "previousColor", "Ljava/awt/Color;"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BOX_GROUP, "triggerBoxChange", "()V", true));

            il.add(lDone);
            il.add(new FrameNode(F_NEW, visLocals.length, visLocals, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
            replaceBody(preRender, il, null);
        }
        addMarker(cn);
    }

    // =========================================================================
    // 4. MinecraftRenderWrapper
    // =========================================================================
    private static void patchMinecraftRenderWrapper(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "isFogStateSpecial", "()Z");
        InsnList il = new InsnList();
        LabelNode lCheckFluid = new LabelNode();
        LabelNode lCheckBlind = new LabelNode();
        LabelNode lRetTrue = new LabelNode();

        // Minecraft mc = Minecraft.getInstance(); (slot 1)
        il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
            "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new VarInsnNode(ASTORE, 1));
        // Camera cam = mc.gameRenderer.mainCamera(); (slot 2)
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, "net/minecraft/client/Minecraft", "gameRenderer",
            "Lnet/minecraft/client/renderer/GameRenderer;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/renderer/GameRenderer", "mainCamera",
            "()Lnet/minecraft/client/Camera;", false));
        il.add(new VarInsnNode(ASTORE, 2));
        // if (cam.calculateFogType() != FogType.NONE) return true;
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/Camera", "calculateFogType",
            "()Lnet/minecraft/world/level/material/FogType;", false));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/material/FogType", "NONE",
            "Lnet/minecraft/world/level/material/FogType;"));
        il.add(new JumpInsnNode(IF_ACMPEQ, lCheckFluid));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lCheckFluid);
        il.add(new FrameNode(F_NEW, 3, new Object[]{MC_RENDER_W, "net/minecraft/client/Minecraft", "net/minecraft/client/Camera"}, 0, new Object[]{}));
        // Fluid fluid = mc.level.getFluidState(cam.blockPosition()).getType(); (slot 3)
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, "net/minecraft/client/Minecraft", "level",
            "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/Camera", "blockPosition",
            "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "getFluidState",
            "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/material/FluidState;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/material/FluidState", "getType",
            "()Lnet/minecraft/world/level/material/Fluid;", false));
        il.add(new VarInsnNode(ASTORE, 3));

        // Fast-path ONLY exact Fluids.EMPTY / Fluids.WATER / Fluids.LAVA (NOT flowing_*!)
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/material/Fluids", "EMPTY",
            "Lnet/minecraft/world/level/material/Fluid;"));
        il.add(new JumpInsnNode(IF_ACMPEQ, lCheckBlind));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/material/Fluids", "WATER",
            "Lnet/minecraft/world/level/material/FlowingFluid;"));
        il.add(new JumpInsnNode(IF_ACMPEQ, lCheckBlind));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/material/Fluids", "LAVA",
            "Lnet/minecraft/world/level/material/FlowingFluid;"));
        il.add(new JumpInsnNode(IF_ACMPEQ, lCheckBlind));

        // Slow fallback: exact original registry key comparison
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "FLUID",
            "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getKey",
            "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString",
            "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new LdcInsnNode("minecraft:water"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFNE, lCheckBlind));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new LdcInsnNode("minecraft:lava"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFNE, lCheckBlind));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new LdcInsnNode("minecraft:empty"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFNE, lCheckBlind));
        // isModdedFluid == true -> return true (also still invokes playerHasBlindingEffect? No side effects, pure read)
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lCheckBlind);
        il.add(new FrameNode(F_NEW, 4, new Object[]{MC_RENDER_W, "net/minecraft/client/Minecraft", "net/minecraft/client/Camera", "net/minecraft/world/level/material/Fluid"}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MC_RENDER_W, "playerHasBlindingEffect", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lRetTrue));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        il.add(lRetTrue);
        il.add(new FrameNode(F_NEW, 4, new Object[]{MC_RENDER_W, "net/minecraft/client/Minecraft", "net/minecraft/client/Camera", "net/minecraft/world/level/material/Fluid"}, 0, new Object[]{}));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        replaceBody(mn, il, null);
        addMarker(cn);
    }

    // =========================================================================
    // 5. McObjectConverter
    // =========================================================================
    private static void patchMcObjectConverter(ClassNode cn) {
        MethodNode conv = requireMethod(cn, "convert", "(L" + JOML_MAT4FC + ";)L" + DH_MAT4F + ";");
        InsnList il = new InsnList();
        il.add(new TypeInsnNode(NEW, DH_MAT4F));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, DH_MAT4F, "<init>", "(L" + JOML_MAT4FC + ";)V", false));
        il.add(new InsnNode(ARETURN));
        replaceBody(conv, il, null);
        addMarker(cn);
    }

    // =========================================================================
    // 6. BlazeDhTerrainRenderer
    // =========================================================================
    private static void patchBlazeDhTerrainRenderer(ClassNode cn) {
        MethodNode render = requireMethod(cn, "render",
            "(L" + API_RENDER_PARAM + ";L" + PASS_ENUM + ";L" + RO_LIST + ";)V");

        cachePassNameSupplier(cn, render);

        // 6a. Early return on empty buffers AFTER frameIndexMod8 update (right before profiler.push("terrain render"))
        AbstractInsnNode profPushLdc = null;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "terrain render".equals(ldc.cst)) {
                profPushLdc = n;
                break;
            }
        }
        if (profPushLdc == null) {
            throw new IllegalStateException("Missing 'terrain render' profiler push in BlazeDhTerrainRenderer.render");
        }
        // Back up 2 insns: aload 4; getfield profiler; ldc "terrain render"
        AbstractInsnNode getProf = profPushLdc.getPrevious();
        AbstractInsnNode aload4 = getProf != null ? getProf.getPrevious() : null;
        if (!(aload4 instanceof VarInsnNode v4 && v4.getOpcode() == ALOAD && v4.var == 4)
                || !(getProf instanceof FieldInsnNode fp && "profiler".equals(fp.name))) {
            throw new IllegalStateException("Unexpected profiler push pattern in BlazeDhTerrainRenderer.render");
        }
        {
            LabelNode lEmpty = new LabelNode();
            LabelNode lContinue = new LabelNode();
            Object[] preLocals = new Object[]{
                TERRAIN_R, API_RENDER_PARAM, PASS_ENUM, RO_LIST, RENDER_PARAM,
                "com/seibel/distanthorizons/core/wrapperInterfaces/minecraft/IProfilerWrapper", INTEGER
            };
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(ALOAD, 3));
            guard.add(new JumpInsnNode(IFNULL, lEmpty));
            guard.add(new VarInsnNode(ALOAD, 3));
            guard.add(new MethodInsnNode(INVOKEINTERFACE, RO_LIST, "size", "()I", true));
            guard.add(new JumpInsnNode(IFNE, lContinue));
            guard.add(lEmpty);
            guard.add(new FrameNode(F_NEW, preLocals.length, preLocals, 0, new Object[]{}));
            guard.add(new InsnNode(RETURN));
            guard.add(lContinue);
            guard.add(new FrameNode(F_NEW, preLocals.length, preLocals, 0, new Object[]{}));
            render.instructions.insertBefore(aload4, guard);
        }

        // 6b. Replace container + VBO draw loop (between setUniform("vertSharedUniformBlock", ...) and renderPass.close())
        MethodInsnNode setVertShared = null;
        MethodInsnNode firstRpClose = null;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "vertSharedUniformBlock".equals(ldc.cst)) {
                AbstractInsnNode q = ldc.getNext();
                for (int k = 0; k < 5 && q != null; k++, q = q.getNext()) {
                    if (q instanceof MethodInsnNode mi && RPW.equals(mi.owner) && "setUniform".equals(mi.name)) {
                        setVertShared = mi;
                        break;
                    }
                }
            }
            if (setVertShared != null && firstRpClose == null
                    && n instanceof MethodInsnNode mi && RPW.equals(mi.owner) && "close".equals(mi.name)) {
                firstRpClose = mi;
                break;
            }
        }
        if (setVertShared == null || firstRpClose == null) {
            throw new IllegalStateException("Missing draw loop bounds in BlazeDhTerrainRenderer.render");
        }
        AbstractInsnNode aload8BeforeClose = firstRpClose.getPrevious();
        if (!(aload8BeforeClose instanceof VarInsnNode v8 && v8.getOpcode() == ALOAD && v8.var == 8)) {
            throw new IllegalStateException("Expected aload 8 before RenderPassWrapper.close() in BlazeDhTerrainRenderer.render");
        }
        // Collect labels referenced by tryCatchBlocks so we never delete tcb.end before aload 8
        Set<LabelNode> tcbLabels = new HashSet<>();
        for (TryCatchBlockNode tcb : render.tryCatchBlocks) {
            tcbLabels.add(tcb.start);
            tcbLabels.add(tcb.end);
            tcbLabels.add(tcb.handler);
        }
        // Remove all instructions strictly between setVertShared and aload8BeforeClose EXCEPT tcb labels
        AbstractInsnNode del = setVertShared.getNext();
        while (del != null && del != aload8BeforeClose) {
            AbstractInsnNode nxt = del.getNext();
            if (!(del instanceof LabelNode ln && tcbLabels.contains(ln))) {
                render.instructions.remove(del);
            }
            del = nxt;
        }
        InsnList callDraw = new InsnList();
        callDraw.add(new VarInsnNode(ALOAD, 0));
        callDraw.add(new VarInsnNode(ALOAD, 8));
        callDraw.add(new VarInsnNode(ALOAD, 4));
        callDraw.add(new VarInsnNode(ALOAD, 2));
        callDraw.add(new VarInsnNode(ALOAD, 3));
        callDraw.add(new VarInsnNode(ILOAD, 6));
        callDraw.add(new MethodInsnNode(INVOKESPECIAL, TERRAIN_R, "oalgo$drawBuffers",
            "(L" + RPW + ";L" + RENDER_PARAM + ";L" + PASS_ENUM + ";L" + RO_LIST + ";Z)V", false));
        render.instructions.insert(setVertShared, callDraw);
        if (render.localVariables != null) render.localVariables.clear();

        // 6c. Add oalgo$drawBuffers(RenderPassWrapper, RenderParam, EDhApiTerrainRenderPass, IDhApiReadOnlyList, boolean)
        MethodNode drawM = new MethodNode(
            ACC_PRIVATE,
            "oalgo$drawBuffers",
            "(L" + RPW + ";L" + RENDER_PARAM + ";L" + PASS_ENUM + ";L" + RO_LIST + ";Z)V",
            null, null
        );
        {
            // Locals:
            // 0: this, 1: renderPass, 2: renderParam, 3: passEnum, 4: buffers, 5: isOpaque
            // 6: size (I), 7: debugEnable (I), 8: debugDetail (I), 9: debugX (I), 10: debugZ (I)
            // 11: hasBufListeners (I), 12: lastIbo (GpuBuffer), 13: i (I), 14: idx (I)
            // 15: container (IDhApiTerrainBufferContainer), 16: vboWrappers (IDhApiVertexBufferWrapper[])
            // 17: boundUnique (I), 18: j (I), 19: vbo (BlazeVertexBufferWrapper), 20: ibo (GpuBuffer)
            // 21: minPos (DhApiVec3i), 22: camPos (DhVec3d)
            InsnList il = new InsnList();
            LabelNode lSkipDebugLoad = new LabelNode();
            LabelNode lHasListFalse = new LabelNode();
            LabelNode lHasListStore = new LabelNode();
            LabelNode lOuter = new LabelNode();
            LabelNode lOuterEnd = new LabelNode();
            LabelNode lTransIdx = new LabelNode();
            LabelNode lHaveIdx = new LabelNode();
            LabelNode lDebugOk = new LabelNode();
            LabelNode lOpaquePass = new LabelNode();
            LabelNode lNormalOpaque = new LabelNode();
            LabelNode lHaveVbos = new LabelNode();
            LabelNode lInner = new LabelNode();
            LabelNode lInnerNext = new LabelNode();
            LabelNode lOuterNext = new LabelNode();
            LabelNode lSkipBindUnique = new LabelNode();
            LabelNode lSkipEvt = new LabelNode();
            LabelNode lSkipBindIbo = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, RO_LIST, "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 6));

            // Hoist debug config ONCE
            il.add(new FieldInsnNode(GETSTATIC, CFG_COL_DBG, "columnBuilderDebugEnable", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new VarInsnNode(ISTORE, 7));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 8));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 9));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 10));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IFEQ, lSkipDebugLoad));
            il.add(new FieldInsnNode(GETSTATIC, CFG_COL_DBG, "columnBuilderDebugDetailLevel", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new VarInsnNode(ISTORE, 8));
            il.add(new FieldInsnNode(GETSTATIC, CFG_COL_DBG, "columnBuilderDebugXPos", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new VarInsnNode(ISTORE, 9));
            il.add(new FieldInsnNode(GETSTATIC, CFG_COL_DBG, "columnBuilderDebugZPos", "L" + CFG_ENTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_ENTRY, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new VarInsnNode(ISTORE, 10));

            Object[] hoisted10 = new Object[]{
                TERRAIN_R, RPW, RENDER_PARAM, PASS_ENUM, RO_LIST, INTEGER,
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
            };
            il.add(lSkipDebugLoad);
            il.add(new FrameNode(F_NEW, hoisted10.length, hoisted10, 0, new Object[]{}));

            // boolean hasBufListeners = !ApiEventInjector.INSTANCE.getAll(DhApiBeforeBufferRenderEvent.class).isEmpty()
            il.add(new FieldInsnNode(GETSTATIC, API_EVT_INJ, "INSTANCE", "L" + API_EVT_INJ + ";"));
            il.add(new LdcInsnNode(Type.getObjectType(BEFORE_BUF_EVT)));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, API_EVT_INJ, "getAll", "(Ljava/lang/Class;)Ljava/util/ArrayList;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lHasListFalse));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(GOTO, lHasListStore));
            il.add(lHasListFalse);
            il.add(new FrameNode(F_NEW, hoisted10.length, hoisted10, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(lHasListStore);
            il.add(new FrameNode(F_NEW, hoisted10.length, hoisted10, 1, new Object[]{INTEGER}));
            il.add(new VarInsnNode(ISTORE, 11));

            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 12)); // lastIbo = null
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 13)); // i = 0

            Object[] outerLocals = new Object[]{
                TERRAIN_R, RPW, RENDER_PARAM, PASS_ENUM, RO_LIST, INTEGER,
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, GPU_BUF, INTEGER
            };
            il.add(lOuter);
            il.add(new FrameNode(F_NEW, outerLocals.length, outerLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new JumpInsnNode(IF_ICMPGE, lOuterEnd));

            // idx = isOpaque ? i : (size - 1 - i)
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFEQ, lTransIdx));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new JumpInsnNode(GOTO, lHaveIdx));
            il.add(lTransIdx);
            il.add(new FrameNode(F_NEW, outerLocals.length, outerLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new InsnNode(ISUB));
            il.add(lHaveIdx);
            il.add(new FrameNode(F_NEW, outerLocals.length, outerLocals, 1, new Object[]{INTEGER}));
            il.add(new VarInsnNode(ISTORE, 14));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 14));
            il.add(new MethodInsnNode(INVOKEINTERFACE, RO_LIST, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, TERRAIN_BC));
            il.add(new VarInsnNode(ASTORE, 15));

            // Debug filter
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IFEQ, lDebugOk));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TERRAIN_BC, "getDetailLevel", "()B", true));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new JumpInsnNode(IF_ICMPNE, lOuterNext));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TERRAIN_BC, "getLodPosX", "()I", true));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new JumpInsnNode(IF_ICMPNE, lOuterNext));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TERRAIN_BC, "getLodPosZ", "()I", true));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new JumpInsnNode(IF_ICMPNE, lOuterNext));

            Object[] contLocals = new Object[]{
                TERRAIN_R, RPW, RENDER_PARAM, PASS_ENUM, RO_LIST, INTEGER,
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, GPU_BUF, INTEGER, INTEGER, TERRAIN_BC
            };
            il.add(lDebugOk);
            il.add(new FrameNode(F_NEW, contLocals.length, contLocals, 0, new Object[]{}));

            // Fetch vboWrappers FIRST before binding vertUniqueUniformBlock
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFNE, lOpaquePass));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TERRAIN_BC, "getVboTransparentWrappers", "()[L" + API_VBO + ";", true));
            il.add(new JumpInsnNode(GOTO, lHaveVbos));
            il.add(lOpaquePass);
            il.add(new FrameNode(F_NEW, contLocals.length, contLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETSTATIC, PASS_ENUM, "OPAQUE_WITHOUT_SSAO", "L" + PASS_ENUM + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lNormalOpaque));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TERRAIN_BC, "getVboWithoutSsaoWrappers", "()[L" + API_VBO + ";", true));
            il.add(new JumpInsnNode(GOTO, lHaveVbos));
            il.add(lNormalOpaque);
            il.add(new FrameNode(F_NEW, contLocals.length, contLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TERRAIN_BC, "getVboOpaqueWrappers", "()[L" + API_VBO + ";", true));

            il.add(lHaveVbos);
            il.add(new FrameNode(F_NEW, contLocals.length, contLocals, 1, new Object[]{"[L" + API_VBO + ";"}));
            il.add(new VarInsnNode(ASTORE, 16));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new JumpInsnNode(IFNULL, lOuterNext));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IFEQ, lOuterNext));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 17)); // boundUnique = false
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 18)); // j = 0

            Object[] innerLocals = new Object[]{
                TERRAIN_R, RPW, RENDER_PARAM, PASS_ENUM, RO_LIST, INTEGER,
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, GPU_BUF, INTEGER, INTEGER, TERRAIN_BC,
                "[L" + API_VBO + ";", INTEGER, INTEGER
            };
            il.add(lInner);
            il.add(new FrameNode(F_NEW, innerLocals.length, innerLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 18));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lOuterNext));

            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new VarInsnNode(ILOAD, 18));
            il.add(new InsnNode(AALOAD));
            il.add(new TypeInsnNode(CHECKCAST, BLAZE_VBO));
            il.add(new VarInsnNode(ASTORE, 19));

            il.add(new VarInsnNode(ALOAD, 19));
            il.add(new JumpInsnNode(IFNULL, lInnerNext));
            il.add(new VarInsnNode(ALOAD, 19));
            il.add(new FieldInsnNode(GETFIELD, BLAZE_VBO, "uploaded", "Z"));
            il.add(new JumpInsnNode(IFEQ, lInnerNext));
            il.add(new VarInsnNode(ALOAD, 19));
            il.add(new FieldInsnNode(GETFIELD, BLAZE_VBO, "vertexCount", "I"));
            il.add(new JumpInsnNode(IFEQ, lInnerNext));

            // Lazy bind vertUniqueUniformBlock once per non-empty container
            Object[] vboLocals = new Object[]{
                TERRAIN_R, RPW, RENDER_PARAM, PASS_ENUM, RO_LIST, INTEGER,
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, GPU_BUF, INTEGER, INTEGER, TERRAIN_BC,
                "[L" + API_VBO + ";", INTEGER, INTEGER, BLAZE_VBO
            };
            il.add(new VarInsnNode(ILOAD, 17));
            il.add(new JumpInsnNode(IFNE, lSkipBindUnique));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new LdcInsnNode("vertUniqueUniformBlock"));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TERRAIN_BC, "getUniformContainer", "()L" + TERRAIN_UBO + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, LOD_UBO));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, RPW, "setUniform", "(Ljava/lang/String;L" + UBO_W + ";)V", false));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 17));

            il.add(lSkipBindUnique);
            il.add(new FrameNode(F_NEW, vboLocals.length, vboLocals, 0, new Object[]{}));

            // Fire DhApiBeforeBufferRenderEvent ONLY if listeners exist
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new JumpInsnNode(IFEQ, lSkipEvt));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TERRAIN_BC, "getMinCornerBlockPos", "()L" + DH_API_VEC3I + ";", true));
            il.add(new VarInsnNode(ASTORE, 21));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, RENDER_PARAM, "exactCameraPosition", "L" + DH_VEC3D + ";"));
            il.add(new VarInsnNode(ASTORE, 22));
            il.add(new FieldInsnNode(GETSTATIC, TERRAIN_R, "MODEL_POS", "L" + DH_VEC3F + ";"));
            il.add(new VarInsnNode(ALOAD, 21));
            il.add(new FieldInsnNode(GETFIELD, DH_API_VEC3I, "x", "I"));
            il.add(new InsnNode(I2D));
            il.add(new VarInsnNode(ALOAD, 22));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3D, "x", "D"));
            il.add(new InsnNode(DSUB));
            il.add(new InsnNode(D2F));
            il.add(new VarInsnNode(ALOAD, 21));
            il.add(new FieldInsnNode(GETFIELD, DH_API_VEC3I, "y", "I"));
            il.add(new InsnNode(I2D));
            il.add(new VarInsnNode(ALOAD, 22));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3D, "y", "D"));
            il.add(new InsnNode(DSUB));
            il.add(new InsnNode(D2F));
            il.add(new VarInsnNode(ALOAD, 21));
            il.add(new FieldInsnNode(GETFIELD, DH_API_VEC3I, "z", "I"));
            il.add(new InsnNode(I2D));
            il.add(new VarInsnNode(ALOAD, 22));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3D, "z", "D"));
            il.add(new InsnNode(DSUB));
            il.add(new InsnNode(D2F));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DH_VEC3F, "set", "(FFF)V", false));
            il.add(new FieldInsnNode(GETSTATIC, TERRAIN_R, "BEFORE_BUFFER_RENDER_EVENT_PARAM", "L" + BEFORE_BUF_PARAM + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, TERRAIN_R, "MODEL_POS", "L" + DH_VEC3F + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BEFORE_BUF_PARAM, "update",
                "(L" + API_RENDER_PARAM + ";L" + DH_API_VEC3F + ";)V", false));
            il.add(new FieldInsnNode(GETSTATIC, API_EVT_INJ, "INSTANCE", "L" + API_EVT_INJ + ";"));
            il.add(new LdcInsnNode(Type.getObjectType(BEFORE_BUF_EVT)));
            il.add(new FieldInsnNode(GETSTATIC, TERRAIN_R, "BEFORE_BUFFER_RENDER_EVENT_PARAM", "L" + BEFORE_BUF_PARAM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, API_EVT_INJ, "fireAllEvents", "(Ljava/lang/Class;Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new FieldInsnNode(GETSTATIC, TERRAIN_R, "BEFORE_BUFFER_RENDER_EVENT_PARAM", "L" + BEFORE_BUF_PARAM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BEFORE_BUF_PARAM, "clearLevelReferences", "()V", false));

            il.add(lSkipEvt);
            il.add(new FrameNode(F_NEW, vboLocals.length, vboLocals, 0, new Object[]{}));

            // Dedup IBO bind via lastIbo
            il.add(new VarInsnNode(ALOAD, 19));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLAZE_VBO, "getIndexGpuBuffer", "()L" + GPU_BUF + ";", false));
            il.add(new VarInsnNode(ASTORE, 20));
            il.add(new VarInsnNode(ALOAD, 20));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new JumpInsnNode(IF_ACMPEQ, lSkipBindIbo));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 20));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, RPW, "setIndexBuffer", "(L" + GPU_BUF + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 20));
            il.add(new VarInsnNode(ASTORE, 12));

            il.add(lSkipBindIbo);
            il.add(new FrameNode(F_NEW, vboLocals.length, vboLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 19));
            il.add(new FieldInsnNode(GETFIELD, BLAZE_VBO, "vertexGpuBuffer", "L" + GPU_BUF + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, RPW, "setVertexBuffer", "(L" + GPU_BUF + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 19));
            il.add(new FieldInsnNode(GETFIELD, BLAZE_VBO, "vertexGpuBuffer", "L" + GPU_BUF + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_BUF, "isClosed", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lInnerNext));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 19));
            il.add(new FieldInsnNode(GETFIELD, BLAZE_VBO, "indexCount", "I"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, RPW, "drawIndexed", "(I)V", false));

            il.add(lInnerNext);
            il.add(new FrameNode(F_NEW, innerLocals.length, innerLocals, 0, new Object[]{}));
            il.add(new IincInsnNode(18, 1));
            il.add(new JumpInsnNode(GOTO, lInner));

            il.add(lOuterNext);
            il.add(new FrameNode(F_NEW, outerLocals.length, outerLocals, 0, new Object[]{}));
            il.add(new IincInsnNode(13, 1));
            il.add(new JumpInsnNode(GOTO, lOuter));

            il.add(lOuterEnd);
            il.add(new FrameNode(F_NEW, outerLocals.length, outerLocals, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
            drawM.instructions.add(il);
            cn.methods.add(drawM);
        }
        addMarker(cn);
    }

    // =========================================================================
    // 7. BlazeDhFogRenderer (Single-Pass Fog Fusion; preserves oalgo$s70DhIrisV1 & oalgo$releaseTextures)
    // =========================================================================
    private static void patchBlazeDhFogRenderer(ClassNode cn) {
        // 7a. tryInit: skip creating applyRenderer and use withBlend(local 1) instead of withoutBlend()
        MethodNode tryInit = requireMethod(cn, "tryInit", "()V");
        AbstractInsnNode putApply = null;
        MethodInsnNode withoutBlend = null;
        for (AbstractInsnNode n = tryInit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD && "applyRenderer".equals(fi.name)) {
                putApply = fi;
            }
            if (n instanceof MethodInsnNode mi && RP_BUILDER.equals(mi.owner) && "withoutBlend".equals(mi.name)) {
                withoutBlend = mi;
            }
        }
        if (putApply == null || withoutBlend == null) {
            throw new IllegalStateException("Unexpected tryInit layout in BlazeDhFogRenderer");
        }
        // Remove `aload_0; new BlazeDhApplyRenderer; dup; ldc; aload_1; ldc; ldc; invokespecial; putfield applyRenderer`
        AbstractInsnNode startDel = putApply;
        while (startDel != null) {
            if (startDel instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 0
                    && startDel.getNext() instanceof TypeInsnNode t && APPLY_R.equals(t.desc)) {
                break;
            }
            startDel = startDel.getPrevious();
        }
        if (startDel == null) {
            throw new IllegalStateException("Could not locate applyRenderer instantiation in BlazeDhFogRenderer.tryInit");
        }
        AbstractInsnNode stopDel = putApply.getNext();
        for (AbstractInsnNode p = startDel; p != stopDel; ) {
            AbstractInsnNode nxt = p.getNext();
            tryInit.instructions.remove(p);
            p = nxt;
        }
        // Replace `withoutBlend()` with `aload_1; withBlend(BlendFunction)`
        tryInit.instructions.insertBefore(withoutBlend, new VarInsnNode(ALOAD, 1));
        tryInit.instructions.set(
            withoutBlend,
            new MethodInsnNode(INVOKEVIRTUAL, RP_BUILDER, "withBlend", "(L" + BLEND_FN + ";)L" + RP_BUILDER + ";", false)
        );

        // 7b. render:
        // - remove fogColorTextureWrapper.tryCreateOrResizeToScreenSize()
        // - replace `new DhMat4f(renderParam.dhMvmProjMatrix); astore 5; aload 5; invert();` with `aload 3; getfield dhInverseMvmProjectionMatrix; astore 5;`
        // - remove `this.applyRenderer.render(...)`
        MethodNode render = requireMethod(cn, "render",
            "(L" + API_RENDER_PARAM + ";Lcom/seibel/distanthorizons/api/methods/events/sharedParameterObjects/DhApiFogRenderParam;)V");
        MethodInsnNode resizeCall = null;
        MethodInsnNode invertCall = null;
        MethodInsnNode applyCall = null;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && TEX_W.equals(mi.owner) && "tryCreateOrResizeToScreenSize".equals(mi.name)) {
                resizeCall = mi;
            } else if (n instanceof MethodInsnNode mi && DH_MAT4F.equals(mi.owner) && "invert".equals(mi.name)) {
                invertCall = mi;
            } else if (n instanceof MethodInsnNode mi && APPLY_R.equals(mi.owner) && "render".equals(mi.name)) {
                applyCall = mi;
            }
        }
        if (resizeCall == null || invertCall == null || applyCall == null) {
            throw new IllegalStateException("Unexpected render() layout in BlazeDhFogRenderer");
        }
        // Remove `aload_0; getfield fogColorTextureWrapper; invokevirtual tryCreateOrResizeToScreenSize; pop`
        AbstractInsnNode rGet = resizeCall.getPrevious();
        AbstractInsnNode rAload0 = rGet.getPrevious();
        AbstractInsnNode rPop = resizeCall.getNext();
        if (!(rAload0 instanceof VarInsnNode v0 && v0.var == 0) || !(rPop.getOpcode() == POP)) {
            throw new IllegalStateException("Unexpected resize sequence in BlazeDhFogRenderer.render");
        }
        render.instructions.remove(rAload0);
        render.instructions.remove(rGet);
        render.instructions.remove(resizeCall);
        render.instructions.remove(rPop);

        // Replace `new DhMat4f; dup; aload_3; getfield dhMvmProjMatrix; invokespecial; astore 5; aload 5; invokevirtual invert`
        AbstractInsnNode newMat = invertCall;
        while (newMat != null && !(newMat instanceof TypeInsnNode t && t.getOpcode() == NEW && DH_MAT4F.equals(t.desc))) {
            newMat = newMat.getPrevious();
        }
        if (newMat == null) throw new IllegalStateException("Missing new DhMat4f in BlazeDhFogRenderer.render");
        AbstractInsnNode afterInvert = invertCall.getNext();
        for (AbstractInsnNode p = newMat; p != afterInvert; ) {
            AbstractInsnNode nxt = p.getNext();
            render.instructions.remove(p);
            p = nxt;
        }
        InsnList loadInv = new InsnList();
        loadInv.add(new VarInsnNode(ALOAD, 3));
        loadInv.add(new FieldInsnNode(GETFIELD, RENDER_PARAM, "dhInverseMvmProjectionMatrix", "L" + DH_API_MAT4F + ";"));
        loadInv.add(new VarInsnNode(ASTORE, 5));
        render.instructions.insertBefore(afterInvert, loadInv);
        // Update frames where slot 5 was DhMat4f -> DhApiMat4f
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() > 5
                    && DH_MAT4F.equals(fn.local.get(5))) {
                fn.local.set(5, DH_API_MAT4F);
            }
        }

        // Remove `this.applyRenderer.render(...)` (everything after renderFogToTexture() up to RETURN)
        MethodInsnNode renderFogCall = null;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && FOG_R.equals(mi.owner) && "renderFogToTexture".equals(mi.name)) {
                renderFogCall = mi;
                break;
            }
        }
        if (renderFogCall == null) throw new IllegalStateException("Missing renderFogToTexture() call");
        AbstractInsnNode p = renderFogCall.getNext();
        while (p != null && p.getOpcode() != RETURN) {
            AbstractInsnNode nxt = p.getNext();
            render.instructions.remove(p);
            p = nxt;
        }
        if (render.localVariables != null) render.localVariables.clear();

        // 7c. renderFogToTexture: target BlazeDhMetaRenderer.INSTANCE.dhColorTextureWrapper + cache Supplier
        MethodNode rft = requireMethod(cn, "renderFogToTexture", "()V");
        cachePassNameSupplier(cn, rft);
        FieldInsnNode getFogColor = null;
        for (AbstractInsnNode n = rft.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD
                    && FOG_R.equals(fi.owner) && "fogColorTextureWrapper".equals(fi.name)) {
                getFogColor = fi;
                break;
            }
        }
        if (getFogColor == null || !(getFogColor.getPrevious() instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 0)) {
            throw new IllegalStateException("Missing fogColorTextureWrapper load in BlazeDhFogRenderer.renderFogToTexture");
        }
        rft.instructions.remove(getFogColor.getPrevious());
        rft.instructions.insertBefore(getFogColor, new FieldInsnNode(GETSTATIC, META_R, "INSTANCE", "L" + META_R + ";"));
        rft.instructions.set(getFogColor, new FieldInsnNode(GETFIELD, META_R, "dhColorTextureWrapper", "L" + TEX_W + ";"));
        addMarker(cn);
    }

    // =========================================================================
    // 8. RenderPassWrapper (preserves oalgo$s70DhIrisV1 & both 2-arg and 3-arg ctors)
    // =========================================================================
    private static void patchRenderPassWrapper(ClassNode cn) {
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "OALGO_COLOR_LAYOUT", "L" + RP_LAYOUT + ";");
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "OALGO_COLOR_DEPTH_LAYOUT", "L" + RP_LAYOUT + ";");

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        insertBeforeReturns(clinit, () -> {
            InsnList il = new InsnList();
            il.add(new LdcInsnNode("Color"));
            il.add(new FieldInsnNode(GETSTATIC, GPU_FMT, "RGBA8_UNORM", "L" + GPU_FMT + ";"));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKESTATIC, RP_LAYOUT, "simple",
                "(Ljava/lang/String;L" + GPU_FMT + ";I)L" + RP_LAYOUT + ";", false));
            il.add(new FieldInsnNode(PUTSTATIC, RPW, "OALGO_COLOR_LAYOUT", "L" + RP_LAYOUT + ";"));

            il.add(new LdcInsnNode("Color + Depth"));
            il.add(new FieldInsnNode(GETSTATIC, GPU_FMT, "RGBA8_UNORM", "L" + GPU_FMT + ";"));
            il.add(new InsnNode(ICONST_1));
            il.add(new TypeInsnNode(ANEWARRAY, GPU_FMT));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(GETSTATIC, GPU_FMT, "D32_FLOAT", "L" + GPU_FMT + ";"));
            il.add(new InsnNode(AASTORE));
            il.add(new MethodInsnNode(INVOKESTATIC, RP_LAYOUT, "simple",
                "(Ljava/lang/String;L" + GPU_FMT + ";[L" + GPU_FMT + ";)L" + RP_LAYOUT + ";", false));
            il.add(new FieldInsnNode(PUTSTATIC, RPW, "OALGO_COLOR_DEPTH_LAYOUT", "L" + RP_LAYOUT + ";"));
            return il;
        });

        MethodNode ctor3 = requireMethod(cn, "<init>",
            "(L" + SUPPLIER + ";L" + IDH_BLAZE_TEX + ";L" + IDH_BLAZE_TEX + ";)V");
        InsnList il = new InsnList();
        LabelNode lWithDepth = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(PUTFIELD, RPW, "ownsRenderPass", "Z"));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNONNULL, lWithDepth));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETSTATIC, RPW, "COMMAND_ENCODER", "L" + CMD_ENC + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETSTATIC, RPW, "OALGO_COLOR_LAYOUT", "L" + RP_LAYOUT + ";"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, IDH_BLAZE_TEX, "getTextureView", "()L" + GPU_TEX_VIEW + ";", true));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, CMD_ENC, "createRenderPass",
            "(L" + SUPPLIER + ";L" + RP_LAYOUT + ";L" + GPU_TEX_VIEW + ";Ljava/util/Optional;)Lcom/mojang/renderpearl/api/commands/RenderPass;", true));
        il.add(new FieldInsnNode(PUTFIELD, RPW, "renderPass", "Lcom/mojang/renderpearl/api/commands/RenderPass;"));
        il.add(new InsnNode(RETURN));

        il.add(lWithDepth);
        il.add(new FrameNode(F_NEW, 4, new Object[]{RPW, SUPPLIER, IDH_BLAZE_TEX, IDH_BLAZE_TEX}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETSTATIC, RPW, "COMMAND_ENCODER", "L" + CMD_ENC + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETSTATIC, RPW, "OALGO_COLOR_DEPTH_LAYOUT", "L" + RP_LAYOUT + ";"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, IDH_BLAZE_TEX, "getTextureView", "()L" + GPU_TEX_VIEW + ";", true));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, IDH_BLAZE_TEX, "getTextureView", "()L" + GPU_TEX_VIEW + ";", true));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/OptionalDouble", "empty", "()Ljava/util/OptionalDouble;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, CMD_ENC, "createRenderPass",
            "(L" + SUPPLIER + ";L" + RP_LAYOUT + ";L" + GPU_TEX_VIEW + ";Ljava/util/Optional;L" + GPU_TEX_VIEW + ";Ljava/util/OptionalDouble;)Lcom/mojang/renderpearl/api/commands/RenderPass;", true));
        il.add(new FieldInsnNode(PUTFIELD, RPW, "renderPass", "Lcom/mojang/renderpearl/api/commands/RenderPass;"));
        il.add(new InsnNode(RETURN));
        replaceBody(ctor3, il, null);
        addMarker(cn);
    }

    // =========================================================================
    // 9. BlazeDhCopyRenderer (DMA fast-path via CommandEncoder.copyTextureToTexture)
    // =========================================================================
    private static void patchBlazeDhCopyRenderer(ClassNode cn) {
        MethodNode render = requireMethod(cn, "render", "(L" + IDH_BLAZE_TEX + ";L" + IDH_BLAZE_TEX + ";)V");
        cachePassNameSupplier(cn, render);

        // Add private static boolean oalgo$tryHardwareCopy(IDhBlazeTexture srcW, IDhBlazeTexture dstW)
        MethodNode hw = new MethodNode(
            ACC_PRIVATE | ACC_STATIC,
            "oalgo$tryHardwareCopy",
            "(L" + IDH_BLAZE_TEX + ";L" + IDH_BLAZE_TEX + ";)Z",
            null, null
        );
        {
            // Locals: 0: srcW, 1: dstW, 2: srcView, 3: dstView, 4: src, 5: dst, 6: w, 7: h
            InsnList il = new InsnList();
            LabelNode lFail = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lFail));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lFail));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, IDH_BLAZE_TEX, "getTextureView", "()L" + GPU_TEX_VIEW + ";", true));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, IDH_BLAZE_TEX, "getTextureView", "()L" + GPU_TEX_VIEW + ";", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lFail));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lFail));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX_VIEW, "isClosed", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lFail));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX_VIEW, "isClosed", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lFail));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX_VIEW, "baseMipLevel", "()I", true));
            il.add(new JumpInsnNode(IFNE, lFail));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX_VIEW, "baseMipLevel", "()I", true));
            il.add(new JumpInsnNode(IFNE, lFail));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX_VIEW, "texture", "()L" + GPU_TEX + ";", true));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX_VIEW, "texture", "()L" + GPU_TEX + ";", true));
            il.add(new VarInsnNode(ASTORE, 5));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lFail));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lFail));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IF_ACMPEQ, lFail));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "isClosed", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lFail));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "isClosed", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lFail));
            // (src.usage() & 2) != 0 && (dst.usage() & 1) != 0
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "usage", "()I", true));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IAND));
            il.add(new JumpInsnNode(IFEQ, lFail));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "usage", "()I", true));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IAND));
            il.add(new JumpInsnNode(IFEQ, lFail));
            // getDepthOrLayers <= 1
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "getDepthOrLayers", "()I", true));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPGT, lFail));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "getDepthOrLayers", "()I", true));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPGT, lFail));
            // getMipLevels > 0
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "getMipLevels", "()I", true));
            il.add(new JumpInsnNode(IFLE, lFail));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "getMipLevels", "()I", true));
            il.add(new JumpInsnNode(IFLE, lFail));
            // same GpuFormat
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "getFormat", "()L" + GPU_FMT + ";", true));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "getFormat", "()L" + GPU_FMT + ";", true));
            il.add(new JumpInsnNode(IF_ACMPNE, lFail));
            // w > 0 && h > 0 && w == dst.getWidth(0) && h == dst.getHeight(0)
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "getWidth", "(I)I", true));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "getHeight", "(I)I", true));
            il.add(new VarInsnNode(ISTORE, 7));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new JumpInsnNode(IFLE, lFail));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IFLE, lFail));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "getWidth", "(I)I", true));
            il.add(new JumpInsnNode(IF_ICMPNE, lFail));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, GPU_TEX, "getHeight", "(I)I", true));
            il.add(new JumpInsnNode(IF_ICMPNE, lFail));

            // COMMAND_ENCODER.copyTextureToTexture(src, dst, 0, 0, 0, 0, 0, w, h)
            il.add(new FieldInsnNode(GETSTATIC, COPY_R, "COMMAND_ENCODER", "L" + CMD_ENC + ";"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CMD_ENC, "copyTextureToTexture",
                "(L" + GPU_TEX + ";L" + GPU_TEX + ";IIIIIII)V", true));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lFail);
            il.add(new FrameNode(F_NEW, 2, new Object[]{IDH_BLAZE_TEX, IDH_BLAZE_TEX}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            hw.instructions.add(il);
            cn.methods.add(hw);
        }

        // At top of render(src, dst): if (oalgo$tryHardwareCopy(src, dst)) return;
        LabelNode lFallback = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(ALOAD, 1));
        pre.add(new VarInsnNode(ALOAD, 2));
        pre.add(new MethodInsnNode(INVOKESTATIC, COPY_R, "oalgo$tryHardwareCopy",
            "(L" + IDH_BLAZE_TEX + ";L" + IDH_BLAZE_TEX + ";)Z", false));
        pre.add(new JumpInsnNode(IFEQ, lFallback));
        pre.add(new InsnNode(RETURN));
        pre.add(lFallback);
        pre.add(new FrameNode(F_NEW, 3, new Object[]{COPY_R, IDH_BLAZE_TEX, IDH_BLAZE_TEX}, 0, new Object[]{}));
        render.instructions.insert(pre);
        addMarker(cn);
    }

    // =========================================================================
    // 10. BlazeVanillaFadeRenderer
    // =========================================================================
    private static void patchBlazeVanillaFadeRenderer(ClassNode cn) {
        ensureField(cn, ACC_PRIVATE | ACC_FINAL, "oalgo$mcInvScratch", "L" + DH_MAT4F + ";");
        MethodNode ctor = requireMethod(cn, "<init>", "()V");
        insertBeforeReturns(ctor, () -> {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(NEW, DH_MAT4F));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, DH_MAT4F, "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTFIELD, FADE_R, "oalgo$mcInvScratch", "L" + DH_MAT4F + ";"));
            return il;
        });

        MethodNode rft = requireMethod(cn, "renderFadeToTexture", "()V");
        cachePassNameSupplier(cn, rft);

        // In render(DhApiRenderParam): replace the 2 matrix allocations (slots 6..9)
        MethodNode render = requireMethod(cn, "render", "(L" + API_RENDER_PARAM + ";)V");
        // Find first `new DhMat4f` (mcProj*mcMvm invert) and second `invert` (dhProj*dhMvm invert -> astore 9)
        AbstractInsnNode firstNew = null;
        AbstractInsnNode astore9 = null;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (firstNew == null && n instanceof TypeInsnNode t && t.getOpcode() == NEW && DH_MAT4F.equals(t.desc)) {
                firstNew = t;
            }
            if (firstNew != null && n instanceof VarInsnNode v && v.getOpcode() == ASTORE && v.var == 9) {
                astore9 = v;
                break;
            }
        }
        if (firstNew == null || astore9 == null) {
            throw new IllegalStateException("Missing matrix inversion block in BlazeVanillaFadeRenderer.render");
        }
        AbstractInsnNode afterBlock = astore9.getNext();
        for (AbstractInsnNode p = firstNew; p != afterBlock; ) {
            AbstractInsnNode nxt = p.getNext();
            render.instructions.remove(p);
            p = nxt;
        }
        InsnList matCode = new InsnList();
        // mcInv (slot 7) = oalgo$mcInvScratch; mcInv.set(mcProjectionMatrix); mcInv.multiply(mcModelViewMatrix); mcInv.invert();
        matCode.add(new VarInsnNode(ALOAD, 0));
        matCode.add(new FieldInsnNode(GETFIELD, FADE_R, "oalgo$mcInvScratch", "L" + DH_MAT4F + ";"));
        matCode.add(new VarInsnNode(ASTORE, 7));
        matCode.add(new VarInsnNode(ALOAD, 7));
        matCode.add(new VarInsnNode(ALOAD, 2));
        matCode.add(new FieldInsnNode(GETFIELD, RENDER_PARAM, "mcProjectionMatrix", "L" + DH_API_MAT4F + ";"));
        matCode.add(new MethodInsnNode(INVOKEVIRTUAL, DH_MAT4F, "set", "(L" + DH_API_MAT4F + ";)V", false));
        matCode.add(new VarInsnNode(ALOAD, 7));
        matCode.add(new VarInsnNode(ALOAD, 2));
        matCode.add(new FieldInsnNode(GETFIELD, RENDER_PARAM, "mcModelViewMatrix", "L" + DH_API_MAT4F + ";"));
        matCode.add(new MethodInsnNode(INVOKEVIRTUAL, DH_MAT4F, "multiply", "(L" + DH_API_MAT4F + ";)V", false));
        matCode.add(new VarInsnNode(ALOAD, 7));
        matCode.add(new MethodInsnNode(INVOKEVIRTUAL, DH_MAT4F, "invert", "()V", false));
        // slot 6 = slot 7 (keep frame slot 6 valid as DhMat4f!)
        matCode.add(new VarInsnNode(ALOAD, 7));
        matCode.add(new VarInsnNode(ASTORE, 6));
        // slot 9 = renderParam.dhInverseMvmProjectionMatrix; slot 8 = slot 9
        matCode.add(new VarInsnNode(ALOAD, 2));
        matCode.add(new FieldInsnNode(GETFIELD, RENDER_PARAM, "dhInverseMvmProjectionMatrix", "L" + DH_API_MAT4F + ";"));
        matCode.add(new InsnNode(DUP));
        matCode.add(new VarInsnNode(ASTORE, 8));
        matCode.add(new VarInsnNode(ASTORE, 9));
        render.instructions.insertBefore(afterBlock, matCode);

        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null) {
                if (fn.local.size() > 8 && DH_MAT4F.equals(fn.local.get(8))) fn.local.set(8, DH_API_MAT4F);
                if (fn.local.size() > 9 && DH_MAT4F.equals(fn.local.get(9))) fn.local.set(9, DH_API_MAT4F);
            }
        }
        if (render.localVariables != null) render.localVariables.clear();
        addMarker(cn);
    }

    // =========================================================================
    // 11. BlazeDhGenericObjectRenderer
    // =========================================================================
    private static void patchBlazeDhGenericObjectRenderer(ClassNode cn) {
        MethodNode render = requireMethod(cn, "render", "(L" + API_RENDER_PARAM + ";L" + BOX_GROUP + ";)V");
        cachePassNameSupplier(cn, render);

        // Rewrite render cleanly:
        // Locals: 0:this, 1:apiParam, 2:group, 3:renderParam, 4:container, 5:shading, 6:camPos, 7:origin, 8:rp, 9:ex, 10:sup
        InsnList il = new InsnList();
        LabelNode lShadingOk = new LabelNode();
        LabelNode lHaveCam = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCloseTryStart = new LabelNode();
        LabelNode lCloseTryEnd = new LabelNode();
        LabelNode lCloseCatch = new LabelNode();
        LabelNode lRethrow = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, BOX_GROUP, "getRenderVertexBufferContainer",
            "()Lcom/seibel/distanthorizons/api/interfaces/render/renderDef/objects/IDhApiGenericObjectVertexBufferContainer;", true));
        il.add(new TypeInsnNode(CHECKCAST, GEN_VC));
        il.add(new VarInsnNode(ASTORE, 4));
        // Early-exit BEFORE UBO upload and Vulkan RenderPass when empty/unready!
        LabelNode lNotEmpty = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, lRethrow));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "uploadedBoxCount", "I"));
        il.add(new JumpInsnNode(IFLE, lRethrow));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "vboGpuBuffer", "L" + GPU_BUF + ";"));
        il.add(new JumpInsnNode(IFNULL, lRethrow));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "indexGpuBuffer", "L" + GPU_BUF + ";"));
        il.add(new JumpInsnNode(IFNONNULL, lNotEmpty));
        il.add(lRethrow);
        il.add(new FrameNode(F_NEW, 5, new Object[]{GEN_R, API_RENDER_PARAM, BOX_GROUP, TOP, GEN_VC}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));

        il.add(lNotEmpty);
        il.add(new FrameNode(F_NEW, 5, new Object[]{GEN_R, API_RENDER_PARAM, BOX_GROUP, TOP, GEN_VC}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(CHECKCAST, RENDER_PARAM));
        il.add(new VarInsnNode(ASTORE, 3));

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, BOX_GROUP, "getShading", "()L" + BOX_SHADING + ";", true));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNONNULL, lShadingOk));
        il.add(new FieldInsnNode(GETSTATIC, GEN_R, "DEFAULT_SHADING", "L" + BOX_SHADING + ";"));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(lShadingOk);
        il.add(new FrameNode(F_NEW, 6, new Object[]{GEN_R, API_RENDER_PARAM, BOX_GROUP, RENDER_PARAM, GEN_VC, BOX_SHADING}, 0, new Object[]{}));

        // Reuse renderParam.exactCameraPosition (fallback to MC_RENDER.getCameraExactPosition)
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, RENDER_PARAM, "exactCameraPosition", "L" + DH_VEC3D + ";"));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNONNULL, lHaveCam));
        il.add(new FieldInsnNode(GETSTATIC, GEN_R, "MC_RENDER", "L" + I_MC_RENDER + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_MC_RENDER, "getCameraExactPosition", "()L" + DH_VEC3D + ";", true));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(lHaveCam);
        il.add(new FrameNode(F_NEW, 7, new Object[]{GEN_R, API_RENDER_PARAM, BOX_GROUP, RENDER_PARAM, GEN_VC, BOX_SHADING, DH_VEC3D}, 0, new Object[]{}));

        // Fetch origin ONCE instead of 6 times!
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, BOX_GROUP, "getOriginBlockPos", "()L" + DH_API_VEC3D + ";", true));
        il.add(new VarInsnNode(ASTORE, 7));

        // Upload UBO using renderParam.dhMvmProjMatrix directly
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, GEN_R, "vertUniformBufferWrapper", "L" + UBO_W + ";"));
        for (String axis : new String[]{"x", "y", "z"}) {
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new FieldInsnNode(GETFIELD, DH_API_VEC3D, axis, "D"));
            il.add(new MethodInsnNode(INVOKESTATIC, LOD_UTIL, "getChunkPosFromDouble", "(D)I", false));
        }
        il.add(new MethodInsnNode(INVOKEVIRTUAL, UBO_W, "putVec3i", "(III)L" + UBO_W + ";", false));
        for (String axis : new String[]{"x", "y", "z"}) {
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new FieldInsnNode(GETFIELD, DH_API_VEC3D, axis, "D"));
            il.add(new MethodInsnNode(INVOKESTATIC, LOD_UTIL, "getSubChunkPosFromDouble", "(D)F", false));
        }
        il.add(new MethodInsnNode(INVOKEVIRTUAL, UBO_W, "putVec3f", "(FFF)L" + UBO_W + ";", false));
        for (String axis : new String[]{"x", "y", "z"}) {
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3D, axis, "D"));
            il.add(new MethodInsnNode(INVOKESTATIC, LOD_UTIL, "getChunkPosFromDouble", "(D)I", false));
        }
        il.add(new MethodInsnNode(INVOKEVIRTUAL, UBO_W, "putVec3i", "(III)L" + UBO_W + ";", false));
        for (String axis : new String[]{"x", "y", "z"}) {
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new FieldInsnNode(GETFIELD, DH_VEC3D, axis, "D"));
            il.add(new MethodInsnNode(INVOKESTATIC, LOD_UTIL, "getSubChunkPosFromDouble", "(D)F", false));
        }
        il.add(new MethodInsnNode(INVOKEVIRTUAL, UBO_W, "putVec3f", "(FFF)L" + UBO_W + ";", false));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, RENDER_PARAM, "dhMvmProjMatrix", "L" + DH_API_MAT4F + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, UBO_W, "putMat4f", "(L" + DH_API_MAT4F + ";)L" + UBO_W + ";", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, BOX_GROUP, "getSkyLight", "()I", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, UBO_W, "putInt", "(I)L" + UBO_W + ";", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, BOX_GROUP, "getBlockLight", "()I", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, UBO_W, "putInt", "(I)L" + UBO_W + ";", false));
        for (String face : new String[]{"north", "south", "east", "west", "top", "bottom"}) {
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, BOX_SHADING, face, "F"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, UBO_W, "putFloat", "(F)L" + UBO_W + ";", false));
        }
        il.add(new MethodInsnNode(INVOKEVIRTUAL, UBO_W, "finishAndUpload", "()V", false));

        // try (RenderPassWrapper rp = new RenderPassWrapper(this.oalgo$passNameSupplier, dhColor, dhDepth))
        il.add(new TypeInsnNode(NEW, RPW));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, GEN_R, "oalgo$passNameSupplier", "L" + SUPPLIER + ";"));
        il.add(new FieldInsnNode(GETSTATIC, META_R, "INSTANCE", "L" + META_R + ";"));
        il.add(new FieldInsnNode(GETFIELD, META_R, "dhColorTextureWrapper", "L" + TEX_W + ";"));
        il.add(new FieldInsnNode(GETSTATIC, META_R, "INSTANCE", "L" + META_R + ";"));
        il.add(new FieldInsnNode(GETFIELD, META_R, "dhDepthTextureWrapper", "L" + TEX_W + ";"));
        il.add(new MethodInsnNode(INVOKESPECIAL, RPW, "<init>", "(L" + SUPPLIER + ";L" + IDH_BLAZE_TEX + ";L" + IDH_BLAZE_TEX + ";)V", false));
        il.add(new VarInsnNode(ASTORE, 8));

        il.add(lTryStart);
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new LdcInsnNode("uLightMap"));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, RENDER_PARAM, "lightmap", "Lcom/seibel/distanthorizons/core/wrapperInterfaces/misc/ILightMapWrapper;"));
        il.add(new TypeInsnNode(CHECKCAST, LIGHTMAP_W));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LIGHTMAP_W, "getTextureViewWrapper", "()L" + TEX_VIEW_W + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RPW, "bindTexture", "(Ljava/lang/String;L" + IDH_BLAZE_TEX + ";)V", false));

        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new LdcInsnNode("vertUniformBlock"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, GEN_R, "vertUniformBufferWrapper", "L" + UBO_W + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RPW, "setUniform", "(Ljava/lang/String;L" + UBO_W + ";)V", false));

        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, GEN_R, "pipeline", "Lcom/mojang/blaze3d/pipeline/RenderPipeline;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RPW, "setPipeline", "(Lcom/mojang/blaze3d/pipeline/RenderPipeline;)V", false));

        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "indexGpuBuffer", "L" + GPU_BUF + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RPW, "setIndexBuffer", "(L" + GPU_BUF + ";)V", false));

        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "vboGpuBuffer", "L" + GPU_BUF + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RPW, "setVertexBuffer", "(L" + GPU_BUF + ";)V", false));

        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "uploadedBoxCount", "I"));
        il.add(new IntInsnNode(BIPUSH, 36));
        il.add(new InsnNode(IMUL));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RPW, "drawIndexed", "(I)V", false));
        il.add(lTryEnd);
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RPW, "close", "()V", false));
        il.add(new InsnNode(RETURN));

        Object[] catchLocals = new Object[]{GEN_R, API_RENDER_PARAM, BOX_GROUP, RENDER_PARAM, GEN_VC, BOX_SHADING, DH_VEC3D, DH_API_VEC3D, RPW};
        il.add(lCatch);
        il.add(new FrameNode(F_NEW, catchLocals.length, catchLocals, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(lCloseTryStart);
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RPW, "close", "()V", false));
        il.add(lCloseTryEnd);
        LabelNode lThrowEx = new LabelNode();
        il.add(new JumpInsnNode(GOTO, lThrowEx));
        Object[] catch2Locals = new Object[]{GEN_R, API_RENDER_PARAM, BOX_GROUP, RENDER_PARAM, GEN_VC, BOX_SHADING, DH_VEC3D, DH_API_VEC3D, RPW, "java/lang/Throwable"};
        il.add(lCloseCatch);
        il.add(new FrameNode(F_NEW, catch2Locals.length, catch2Locals, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));
        il.add(lThrowEx);
        il.add(new FrameNode(F_NEW, catch2Locals.length, catch2Locals, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new InsnNode(ATHROW));

        List<TryCatchBlockNode> tcb = Arrays.asList(
            new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"),
            new TryCatchBlockNode(lCloseTryStart, lCloseTryEnd, lCloseCatch, "java/lang/Throwable")
        );
        replaceBody(render, il, tcb);
        addMarker(cn);
    }

    // =========================================================================
    // 12. BlazeGenericObjectVertexContainer
    // =========================================================================
    private static void patchBlazeGenericObjectVertexContainer(ClassNode cn) {
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "OALGO_BOX_CORNERS", "[B");
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        // Exact 24-vertex bitmask (bit0=maxX, bit1=maxY, bit2=maxZ) extracted from original bytecode
        final int[] masks = {
            0, 1, 3, 2,  // face 0
            6, 7, 5, 4,  // face 1
            4, 0, 2, 6,  // face 2
            5, 7, 3, 1,  // face 3
            4, 5, 1, 0,  // face 4
            6, 7, 3, 2   // face 5
        };
        insertBeforeReturns(clinit, () -> {
            InsnList il = new InsnList();
            il.add(new IntInsnNode(BIPUSH, 24));
            il.add(new IntInsnNode(NEWARRAY, T_BYTE));
            for (int i = 0; i < 24; i++) {
                il.add(new InsnNode(DUP));
                il.add(new IntInsnNode(BIPUSH, i));
                il.add(new IntInsnNode(BIPUSH, masks[i]));
                il.add(new InsnNode(BASTORE));
            }
            il.add(new FieldInsnNode(PUTSTATIC, GEN_VC, "OALGO_BOX_CORNERS", "[B"));
            return il;
        });

        MethodNode upd = requireMethod(cn, "updateCpuSideVertexData", "(Ljava/util/List;)V");
        // Locals:
        // 0:this, 1:boxes, 2:count, 3:i (box idx), 4:baseVert (or idxBufSize), 5:j/box
        // 6:vb (ByteBuffer), 7:minX, 8:minY, 9:minZ, 10:maxX, 11:maxY, 12:maxZ
        // 13:colorInt, 14:r, 15:g, 16:b, 17:a, 18:mat, 19:v (0..23), 20:mask
        InsnList il = new InsnList();
        LabelNode lKeepBufs = new LabelNode();
        LabelNode lBoxLoop = new LabelNode();
        LabelNode lIdxLoop = new LabelNode();
        LabelNode lVertLoop = new LabelNode();
        LabelNode lXMax = new LabelNode();
        LabelNode lXPut = new LabelNode();
        LabelNode lYMax = new LabelNode();
        LabelNode lYPut = new LabelNode();
        LabelNode lZMax = new LabelNode();
        LabelNode lZPut = new LabelNode();
        LabelNode lAfterBoxes = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "uploadedBoxCount", "I"));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IF_ICMPEQ, lKeepBufs));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new FieldInsnNode(PUTFIELD, GEN_VC, "uploadedBoxCount", "I"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, GEN_VC, "vertexBufferSize", "()I", false));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/nio/ByteBuffer", "allocateDirect", "(I)Ljava/nio/ByteBuffer;", false));
        il.add(new FieldInsnNode(PUTFIELD, GEN_VC, "vertexBuffer", "Ljava/nio/ByteBuffer;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "vertexBuffer", "Ljava/nio/ByteBuffer;"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/nio/ByteOrder", "nativeOrder", "()Ljava/nio/ByteOrder;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "order", "(Ljava/nio/ByteOrder;)Ljava/nio/ByteBuffer;", false));
        il.add(new InsnNode(POP));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, GEN_VC, "indexBufferSize", "()I", false));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/nio/ByteBuffer", "allocateDirect", "(I)Ljava/nio/ByteBuffer;", false));
        il.add(new FieldInsnNode(PUTFIELD, GEN_VC, "indexBuffer", "Ljava/nio/ByteBuffer;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "indexBuffer", "Ljava/nio/ByteBuffer;"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/nio/ByteOrder", "nativeOrder", "()Ljava/nio/ByteOrder;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "order", "(Ljava/nio/ByteOrder;)Ljava/nio/ByteBuffer;", false));
        il.add(new InsnNode(POP));

        il.add(lKeepBufs);
        il.add(new FrameNode(F_NEW, 3, new Object[]{GEN_VC, "java/util/List", INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "vertexBuffer", "Ljava/nio/ByteBuffer;"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "position", "(I)Ljava/nio/ByteBuffer;", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "indexBuffer", "Ljava/nio/ByteBuffer;"));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "position", "(I)Ljava/nio/ByteBuffer;", false));
        il.add(new InsnNode(POP));

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 3)); // i = 0

        Object[] boxLoopLocals = new Object[]{GEN_VC, "java/util/List", INTEGER, INTEGER, TOP, TOP, "java/nio/ByteBuffer"};
        il.add(lBoxLoop);
        il.add(new FrameNode(F_NEW, boxLoopLocals.length, boxLoopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IF_ICMPGE, lAfterBoxes));

        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new IntInsnNode(BIPUSH, 24));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));

        Object[] idxLoopLocals = new Object[]{GEN_VC, "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, "java/nio/ByteBuffer"};
        il.add(lIdxLoop);
        il.add(new FrameNode(F_NEW, idxLoopLocals.length, idxLoopLocals, 0, new Object[]{}));
        LabelNode lAfterIdx = new LabelNode();
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new FieldInsnNode(GETSTATIC, GEN_VC, "BOX_INDICES", "[I"));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new JumpInsnNode(IF_ICMPGE, lAfterIdx));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "indexBuffer", "Ljava/nio/ByteBuffer;"));
        il.add(new FieldInsnNode(GETSTATIC, GEN_VC, "BOX_INDICES", "[I"));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(IADD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "putInt", "(I)Ljava/nio/ByteBuffer;", false));
        il.add(new InsnNode(POP));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, lIdxLoop));

        il.add(lAfterIdx);
        il.add(new FrameNode(F_NEW, idxLoopLocals.length, idxLoopLocals, 0, new Object[]{}));
        // Fetch box & hoist min/max floats + RGBA + material ONCE per box
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, RENDERABLE_BOX));
        il.add(new VarInsnNode(ASTORE, 5));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new FieldInsnNode(GETFIELD, RENDERABLE_BOX, "minPos", "L" + DH_API_VEC3D + ";"));
        il.add(new InsnNode(DUP));
        il.add(new FieldInsnNode(GETFIELD, DH_API_VEC3D, "x", "D"));
        il.add(new InsnNode(D2F));
        il.add(new VarInsnNode(FSTORE, 7));
        il.add(new InsnNode(DUP));
        il.add(new FieldInsnNode(GETFIELD, DH_API_VEC3D, "y", "D"));
        il.add(new InsnNode(D2F));
        il.add(new VarInsnNode(FSTORE, 8));
        il.add(new FieldInsnNode(GETFIELD, DH_API_VEC3D, "z", "D"));
        il.add(new InsnNode(D2F));
        il.add(new VarInsnNode(FSTORE, 9));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new FieldInsnNode(GETFIELD, RENDERABLE_BOX, "maxPos", "L" + DH_API_VEC3D + ";"));
        il.add(new InsnNode(DUP));
        il.add(new FieldInsnNode(GETFIELD, DH_API_VEC3D, "x", "D"));
        il.add(new InsnNode(D2F));
        il.add(new VarInsnNode(FSTORE, 10));
        il.add(new InsnNode(DUP));
        il.add(new FieldInsnNode(GETFIELD, DH_API_VEC3D, "y", "D"));
        il.add(new InsnNode(D2F));
        il.add(new VarInsnNode(FSTORE, 11));
        il.add(new FieldInsnNode(GETFIELD, DH_API_VEC3D, "z", "D"));
        il.add(new InsnNode(D2F));
        il.add(new VarInsnNode(FSTORE, 12));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new FieldInsnNode(GETFIELD, RENDERABLE_BOX, "color", "Ljava/awt/Color;"));
        il.add(new MethodInsnNode(INVOKESTATIC, COLOR_UTIL, "toColorInt", "(Ljava/awt/Color;)I", false));
        il.add(new VarInsnNode(ISTORE, 13));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new MethodInsnNode(INVOKESTATIC, COLOR_UTIL, "getRed", "(I)I", false));
        il.add(new InsnNode(I2B));
        il.add(new VarInsnNode(ISTORE, 14));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new MethodInsnNode(INVOKESTATIC, COLOR_UTIL, "getGreen", "(I)I", false));
        il.add(new InsnNode(I2B));
        il.add(new VarInsnNode(ISTORE, 15));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new MethodInsnNode(INVOKESTATIC, COLOR_UTIL, "getBlue", "(I)I", false));
        il.add(new InsnNode(I2B));
        il.add(new VarInsnNode(ISTORE, 16));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new MethodInsnNode(INVOKESTATIC, COLOR_UTIL, "getAlpha", "(I)I", false));
        il.add(new InsnNode(I2B));
        il.add(new VarInsnNode(ISTORE, 17));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new FieldInsnNode(GETFIELD, RENDERABLE_BOX, "material", "B"));
        il.add(new VarInsnNode(ISTORE, 18));

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 19)); // v = 0..23

        Object[] vertLocals = new Object[]{
            GEN_VC, "java/util/List", INTEGER, INTEGER, INTEGER, RENDERABLE_BOX, "java/nio/ByteBuffer",
            FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        };
        Object[] vertMaskLocals = new Object[]{
            GEN_VC, "java/util/List", INTEGER, INTEGER, INTEGER, RENDERABLE_BOX, "java/nio/ByteBuffer",
            FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        };
        LabelNode lAfterVerts = new LabelNode();
        il.add(lVertLoop);
        il.add(new FrameNode(F_NEW, vertLocals.length, vertLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 19));
        il.add(new IntInsnNode(BIPUSH, 24));
        il.add(new JumpInsnNode(IF_ICMPGE, lAfterVerts));

        il.add(new FieldInsnNode(GETSTATIC, GEN_VC, "OALGO_BOX_CORNERS", "[B"));
        il.add(new VarInsnNode(ILOAD, 19));
        il.add(new InsnNode(BALOAD));
        il.add(new VarInsnNode(ISTORE, 20));

        // X
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ILOAD, 20));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IAND));
        il.add(new JumpInsnNode(IFNE, lXMax));
        il.add(new VarInsnNode(FLOAD, 7));
        il.add(new JumpInsnNode(GOTO, lXPut));
        il.add(lXMax);
        il.add(new FrameNode(F_NEW, vertMaskLocals.length, vertMaskLocals, 1, new Object[]{"java/nio/ByteBuffer"}));
        il.add(new VarInsnNode(FLOAD, 10));
        il.add(lXPut);
        il.add(new FrameNode(F_NEW, vertMaskLocals.length, vertMaskLocals, 2, new Object[]{"java/nio/ByteBuffer", FLOAT}));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "putFloat", "(F)Ljava/nio/ByteBuffer;", false));

        // Y (vb is already on stack from putFloat return!)
        il.add(new VarInsnNode(ILOAD, 20));
        il.add(new InsnNode(ICONST_2));
        il.add(new InsnNode(IAND));
        il.add(new JumpInsnNode(IFNE, lYMax));
        il.add(new VarInsnNode(FLOAD, 8));
        il.add(new JumpInsnNode(GOTO, lYPut));
        il.add(lYMax);
        il.add(new FrameNode(F_NEW, vertMaskLocals.length, vertMaskLocals, 1, new Object[]{"java/nio/ByteBuffer"}));
        il.add(new VarInsnNode(FLOAD, 11));
        il.add(lYPut);
        il.add(new FrameNode(F_NEW, vertMaskLocals.length, vertMaskLocals, 2, new Object[]{"java/nio/ByteBuffer", FLOAT}));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "putFloat", "(F)Ljava/nio/ByteBuffer;", false));

        // Z
        il.add(new VarInsnNode(ILOAD, 20));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(IAND));
        il.add(new JumpInsnNode(IFNE, lZMax));
        il.add(new VarInsnNode(FLOAD, 9));
        il.add(new JumpInsnNode(GOTO, lZPut));
        il.add(lZMax);
        il.add(new FrameNode(F_NEW, vertMaskLocals.length, vertMaskLocals, 1, new Object[]{"java/nio/ByteBuffer"}));
        il.add(new VarInsnNode(FLOAD, 12));
        il.add(lZPut);
        il.add(new FrameNode(F_NEW, vertMaskLocals.length, vertMaskLocals, 2, new Object[]{"java/nio/ByteBuffer", FLOAT}));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "putFloat", "(F)Ljava/nio/ByteBuffer;", false));

        // r, g, b, a, mat, 0, 0, 0
        for (int slot : new int[]{14, 15, 16, 17, 18}) {
            il.add(new VarInsnNode(ILOAD, slot));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "put", "(B)Ljava/nio/ByteBuffer;", false));
        }
        for (int pad = 0; pad < 3; pad++) {
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "put", "(B)Ljava/nio/ByteBuffer;", false));
        }
        il.add(new InsnNode(POP));

        il.add(new IincInsnNode(19, 1));
        il.add(new JumpInsnNode(GOTO, lVertLoop));

        il.add(lAfterVerts);
        il.add(new FrameNode(F_NEW, vertLocals.length, vertLocals, 0, new Object[]{}));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(GOTO, lBoxLoop));

        il.add(lAfterBoxes);
        il.add(new FrameNode(F_NEW, boxLoopLocals.length, boxLoopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "flip", "()Ljava/nio/ByteBuffer;", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, GEN_VC, "indexBuffer", "Ljava/nio/ByteBuffer;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "flip", "()Ljava/nio/ByteBuffer;", false));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(RETURN));

        replaceBody(upd, il, null);
        addMarker(cn);
    }

    // =========================================================================
    // 13. BlazeDhTaaRenderer
    // =========================================================================
    private static void patchBlazeDhTaaRenderer(ClassNode cn) {
        ensureField(cn, ACC_PRIVATE | ACC_FINAL, "oalgo$projInvScratch", "L" + DH_MAT4F + ";");
        ensureField(cn, ACC_PRIVATE | ACC_FINAL, "oalgo$mvmInvScratch", "L" + DH_MAT4F + ";");
        MethodNode ctor = requireMethod(cn, "<init>", "()V");
        insertBeforeReturns(ctor, () -> {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(NEW, DH_MAT4F));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, DH_MAT4F, "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTFIELD, TAA_R, "oalgo$projInvScratch", "L" + DH_MAT4F + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(NEW, DH_MAT4F));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, DH_MAT4F, "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTFIELD, TAA_R, "oalgo$mvmInvScratch", "L" + DH_MAT4F + ";"));
            return il;
        });

        MethodNode render = requireMethod(cn, "render", "(L" + API_RENDER_PARAM + ";)V");
        cachePassNameSupplier(cn, render);

        // Replace `new DhMat4f(dhProjectionMatrix) -> astore 5` and `new DhMat4f(dhModelViewMatrix) -> astore 6`
        int replacedNews = 0;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof TypeInsnNode t && t.getOpcode() == NEW && DH_MAT4F.equals(t.desc)) {
                // new DhMat4f; dup; aload_2; getfield <dhProjectionMatrix|dhModelViewMatrix>; invokespecial <init>(DhApiMat4f); astore 5|6
                AbstractInsnNode dup = t.getNext();
                AbstractInsnNode al2 = dup != null ? dup.getNext() : null;
                AbstractInsnNode gf = al2 != null ? al2.getNext() : null;
                AbstractInsnNode init = gf != null ? gf.getNext() : null;
                AbstractInsnNode ast = init != null ? init.getNext() : null;
                if (gf instanceof FieldInsnNode fi && ast instanceof VarInsnNode va && va.getOpcode() == ASTORE) {
                    String scratchField = "dhProjectionMatrix".equals(fi.name)
                        ? "oalgo$projInvScratch" : "oalgo$mvmInvScratch";
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(ALOAD, 0));
                    rep.add(new FieldInsnNode(GETFIELD, TAA_R, scratchField, "L" + DH_MAT4F + ";"));
                    rep.add(new InsnNode(DUP));
                    rep.add(new VarInsnNode(ALOAD, 2));
                    rep.add(new FieldInsnNode(GETFIELD, RENDER_PARAM, fi.name, "L" + DH_API_MAT4F + ";"));
                    rep.add(new MethodInsnNode(INVOKEVIRTUAL, DH_MAT4F, "set", "(L" + DH_API_MAT4F + ";)V", false));
                    rep.add(new VarInsnNode(ASTORE, va.var));
                    render.instructions.insertBefore(t, rep);
                    nxt = ast.getNext();
                    render.instructions.remove(t);
                    render.instructions.remove(dup);
                    render.instructions.remove(al2);
                    render.instructions.remove(gf);
                    render.instructions.remove(init);
                    render.instructions.remove(ast);
                    replacedNews++;
                }
            }
            n = nxt;
        }
        if (replacedNews != 2) {
            throw new IllegalStateException("Expected 2 DhMat4f allocations in BlazeDhTaaRenderer.render, found " + replacedNews);
        }

        // Replace `previousDhProjMvmMatrix.set(dhProjectionMatrix); previousDhProjMvmMatrix.multiply(dhModelViewMatrix);`
        // with `previousDhProjMvmMatrix.set(dhMvmProjMatrix);`
        boolean replacedPrevMul = false;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && DH_MAT4F.equals(mi.owner) && "multiply".equals(mi.name)) {
                AbstractInsnNode gfMvm = prevReal(mi);
                AbstractInsnNode al2b = prevReal(gfMvm);
                AbstractInsnNode gfPrev2 = prevReal(al2b);
                AbstractInsnNode al0b = prevReal(gfPrev2);
                AbstractInsnNode setCall = prevReal(al0b);
                AbstractInsnNode gfProj = prevReal(setCall);
                if (gfProj instanceof FieldInsnNode fp && "dhProjectionMatrix".equals(fp.name)
                        && gfMvm instanceof FieldInsnNode fm && "dhModelViewMatrix".equals(fm.name)) {
                    fp.name = "dhMvmProjMatrix";
                    render.instructions.remove(al0b);
                    render.instructions.remove(gfPrev2);
                    render.instructions.remove(al2b);
                    render.instructions.remove(gfMvm);
                    render.instructions.remove(mi);
                    replacedPrevMul = true;
                    break;
                }
            }
        }
        if (!replacedPrevMul) {
            throw new IllegalStateException("Missing previousDhProjMvmMatrix multiply in BlazeDhTaaRenderer.render");
        }
        addMarker(cn);
    }

    // =========================================================================
    // 14. BlazeDhSsaoRenderer
    // =========================================================================
    private static void patchBlazeDhSsaoRenderer(ClassNode cn) {
        ensureField(cn, ACC_PRIVATE | ACC_FINAL, "oalgo$projInvScratch", "L" + DH_MAT4F + ";");
        MethodNode ctor = requireMethod(cn, "<init>", "()V");
        insertBeforeReturns(ctor, () -> {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(NEW, DH_MAT4F));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, DH_MAT4F, "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTFIELD, SSAO_R, "oalgo$projInvScratch", "L" + DH_MAT4F + ";"));
            return il;
        });

        MethodNode rst = requireMethod(cn, "renderSsaoToTexture", "()V");
        cachePassNameSupplier(cn, rst);

        MethodNode render = requireMethod(cn, "render", "(L" + API_RENDER_PARAM + ";)V");
        int replacedNews = 0;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof TypeInsnNode t && t.getOpcode() == NEW && DH_MAT4F.equals(t.desc)) {
                AbstractInsnNode dup = t.getNext();
                AbstractInsnNode al2 = dup.getNext();
                AbstractInsnNode gf = al2.getNext();
                AbstractInsnNode init = gf.getNext();
                AbstractInsnNode ast = init.getNext();
                if (gf instanceof FieldInsnNode fi && "dhProjectionMatrix".equals(fi.name)
                        && ast instanceof VarInsnNode va && va.getOpcode() == ASTORE) {
                    InsnList rep = new InsnList();
                    if (va.var == 3) {
                        // slot 3 (dhProj): pass renderParam.dhProjectionMatrix directly!
                        rep.add(new VarInsnNode(ALOAD, 2));
                        rep.add(new FieldInsnNode(GETFIELD, RENDER_PARAM, "dhProjectionMatrix", "L" + DH_API_MAT4F + ";"));
                        rep.add(new VarInsnNode(ASTORE, 3));
                    } else {
                        // slot 4 (dhProjInv): reuse oalgo$projInvScratch
                        rep.add(new VarInsnNode(ALOAD, 0));
                        rep.add(new FieldInsnNode(GETFIELD, SSAO_R, "oalgo$projInvScratch", "L" + DH_MAT4F + ";"));
                        rep.add(new InsnNode(DUP));
                        rep.add(new VarInsnNode(ALOAD, 2));
                        rep.add(new FieldInsnNode(GETFIELD, RENDER_PARAM, "dhProjectionMatrix", "L" + DH_API_MAT4F + ";"));
                        rep.add(new MethodInsnNode(INVOKEVIRTUAL, DH_MAT4F, "set", "(L" + DH_API_MAT4F + ";)V", false));
                        rep.add(new VarInsnNode(ASTORE, va.var));
                    }
                    render.instructions.insertBefore(t, rep);
                    nxt = ast.getNext();
                    render.instructions.remove(t);
                    render.instructions.remove(dup);
                    render.instructions.remove(al2);
                    render.instructions.remove(gf);
                    render.instructions.remove(init);
                    render.instructions.remove(ast);
                    replacedNews++;
                }
            }
            n = nxt;
        }
        if (replacedNews != 2) {
            throw new IllegalStateException("Expected 2 DhMat4f allocations in BlazeDhSsaoRenderer.render, found " + replacedNews);
        }
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() > 3 && DH_MAT4F.equals(fn.local.get(3))) {
                fn.local.set(3, DH_API_MAT4F);
            }
        }
        if (render.localVariables != null) render.localVariables.clear();
        addMarker(cn);
    }

    // =========================================================================
    // 15. BlazeTextureWrapper (preserves oalgo$s70DhIrisV1 & oalgo$release)
    // =========================================================================
    private static void patchBlazeTextureWrapper(ClassNode cn) {
        ensureField(cn, ACC_PRIVATE | ACC_FINAL, "oalgo$clearColorScratch", "L" + JOML_VEC4F + ";");
        MethodNode ctor = requireMethod(cn, "<init>",
            "(Ljava/lang/String;L" + GPU_FMT + ";Lcom/mojang/renderpearl/api/textures/FilterMode;IIZ)V");
        insertBeforeReturns(ctor, () -> {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(NEW, JOML_VEC4F));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, JOML_VEC4F, "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTFIELD, TEX_W, "oalgo$clearColorScratch", "L" + JOML_VEC4F + ";"));
            return il;
        });

        MethodNode cc = requireMethod(cn, "clearColor", "(I)V");
        InsnList il = new InsnList();
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, TEX_W, "texture", "L" + GPU_TEX + ";"));
        il.add(new JumpInsnNode(IFNULL, lEnd));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, TEX_W, "oalgo$clearColorScratch", "L" + JOML_VEC4F + ";"));
        for (String getter : new String[]{"getRed", "getGreen", "getBlue", "getAlpha"}) {
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, COLOR_UTIL, getter, "(I)I", false));
            il.add(new InsnNode(I2F));
            il.add(new LdcInsnNode(Float.valueOf(255.0f)));
            il.add(new InsnNode(FDIV));
        }
        il.add(new MethodInsnNode(INVOKEVIRTUAL, JOML_VEC4F, "set", "(FFFF)L" + JOML_VEC4F + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new FieldInsnNode(GETSTATIC, TEX_W, "COMMAND_ENCODER", "L" + CMD_ENC + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, TEX_W, "texture", "L" + GPU_TEX + ";"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, CMD_ENC, "clearColorTexture", "(L" + GPU_TEX + ";L" + JOML_VEC4FC + ";)V", true));
        il.add(lEnd);
        il.add(new FrameNode(F_NEW, 2, new Object[]{TEX_W, INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));
        replaceBody(cc, il, null);
        addMarker(cn);
    }

    // =========================================================================
    // 16. BlazeUniformBufferWrapper (preserves oalgo$s70DhMem, oalgo$releaseCpuCheckout, recreateCpuBuffer.flip!)
    // =========================================================================
    private static void patchBlazeUniformBufferWrapper(ClassNode cn) {
        ensureField(cn, ACC_PRIVATE | ACC_FINAL, "oalgo$matScratch", "L" + JOML_MAT4F + ";");
        ensureField(cn, ACC_PRIVATE, "oalgo$lastUploadedBytes", "[B");
        ensureField(cn, ACC_PRIVATE, "oalgo$lastUploadedLen", "I");

        MethodNode ctor = requireMethod(cn, "<init>", "(Ljava/lang/String;)V");
        insertBeforeReturns(ctor, () -> {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(NEW, JOML_MAT4F));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, JOML_MAT4F, "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTFIELD, UBO_W, "oalgo$matScratch", "L" + JOML_MAT4F + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_M1));
            il.add(new FieldInsnNode(PUTFIELD, UBO_W, "oalgo$lastUploadedLen", "I"));
            return il;
        });

        // 16a. putMat4f(DhApiMat4f): reuse oalgo$matScratch (0 allocations)
        MethodNode putMat = requireMethod(cn, "putMat4f", "(L" + DH_API_MAT4F + ";)L" + UBO_W + ";");
        {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, UBO_W + "$EUniformElement", "MAT4f", "L" + UBO_W + "$EUniformElement;"));
            il.add(new MethodInsnNode(INVOKESPECIAL, UBO_W, "putElement", "(L" + UBO_W + "$EUniformElement;)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, UBO_W, "uniformBufferBuilder", "L" + STD140 + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, UBO_W, "oalgo$matScratch", "L" + JOML_MAT4F + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, HELPER, "setJomlMatrix",
                "(L" + JOML_MAT4F + ";L" + DH_API_MAT4F + ";)L" + JOML_MAT4F + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STD140, "putMat4f", "(L" + JOML_MAT4FC + ";)L" + STD140 + ";", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
            replaceBody(putMat, il, null);
        }

        // 16b. Add helper private boolean oalgo$shouldUpload(ByteBuffer buf, int len, boolean recreated)
        MethodNode shouldUp = new MethodNode(
            ACC_PRIVATE,
            "oalgo$shouldUpload",
            "(Ljava/nio/ByteBuffer;IZ)Z",
            null, null
        );
        {
            // Locals: 0:this, 1:buf, 2:len, 3:recreated, 4:prev (byte[]), 5:i (int)
            InsnList il = new InsnList();
            LabelNode lForceTrue = new LabelNode();
            LabelNode lDirty = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lAllocDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lForceTrue));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFLE, lForceTrue));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "limit", "()I", false));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPLT, lForceTrue));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, UBO_W, "oalgo$lastUploadedBytes", "[B"));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFNE, lDirty));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, UBO_W, "oalgo$lastUploadedLen", "I"));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPNE, lDirty));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lDirty));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPLT, lDirty));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 5));
            Object[] cmpLocals = new Object[]{UBO_W, "java/nio/ByteBuffer", INTEGER, INTEGER, "[B", INTEGER};
            il.add(lLoop);
            il.add(new FrameNode(F_NEW, cmpLocals.length, cmpLocals, 0, new Object[]{}));
            LabelNode lAllMatch = new LabelNode();
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPGE, lAllMatch));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(BALOAD));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "get", "(I)B", false));
            il.add(new JumpInsnNode(IF_ICMPNE, lDirty));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lAllMatch);
            il.add(new FrameNode(F_NEW, cmpLocals.length, cmpLocals, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            Object[] dirtyLocals = new Object[]{UBO_W, "java/nio/ByteBuffer", INTEGER, INTEGER, "[B"};
            il.add(lDirty);
            il.add(new FrameNode(F_NEW, dirtyLocals.length, dirtyLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lAllocDone));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPLT, lAllocDone));
            LabelNode lCopyBytes = new LabelNode();
            il.add(new JumpInsnNode(GOTO, lCopyBytes));

            il.add(lAllocDone);
            il.add(new FrameNode(F_NEW, dirtyLocals.length, dirtyLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new IntInsnNode(NEWARRAY, T_BYTE));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(PUTFIELD, UBO_W, "oalgo$lastUploadedBytes", "[B"));

            il.add(lCopyBytes);
            il.add(new FrameNode(F_NEW, dirtyLocals.length, dirtyLocals, 0, new Object[]{}));
            // buf.get(0, prev, 0, len) (JDK 13+ absolute bulk get — does NOT mutate position/limit!)
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/ByteBuffer", "get", "(I[BII)Ljava/nio/ByteBuffer;", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, UBO_W, "oalgo$lastUploadedLen", "I"));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lForceTrue);
            il.add(new FrameNode(F_NEW, 4, new Object[]{UBO_W, "java/nio/ByteBuffer", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_M1));
            il.add(new FieldInsnNode(PUTFIELD, UBO_W, "oalgo$lastUploadedLen", "I"));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            shouldUp.instructions.add(il);
            cn.methods.add(shouldUp);
        }

        // 16c. finishAndUpload(): guard COMMAND_ENCODER.writeToBuffer(...) with oalgo$shouldUpload(...)
        MethodNode fau = requireMethod(cn, "finishAndUpload", "()V");
        MethodInsnNode writeBuf = null;
        for (AbstractInsnNode n = fau.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && CMD_ENC.equals(mi.owner) && "writeToBuffer".equals(mi.name)) {
                writeBuf = mi;
                break;
            }
        }
        if (writeBuf == null) throw new IllegalStateException("Missing writeToBuffer in BlazeUniformBufferWrapper.finishAndUpload");
        // Sequence: getstatic COMMAND_ENCODER; aload_0; getfield bufferSlice; aload_0; getfield cpuBuffer; invokeinterface writeToBuffer
        AbstractInsnNode getCpu = writeBuf.getPrevious();
        AbstractInsnNode al0b = getCpu.getPrevious();
        AbstractInsnNode getSlice = al0b.getPrevious();
        AbstractInsnNode al0a = getSlice.getPrevious();
        AbstractInsnNode getEnc = al0a.getPrevious();
        if (!(getEnc instanceof FieldInsnNode fe && "COMMAND_ENCODER".equals(fe.name))) {
            throw new IllegalStateException("Unexpected writeToBuffer sequence in BlazeUniformBufferWrapper.finishAndUpload");
        }
        LabelNode lSkipWrite = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new FieldInsnNode(GETFIELD, UBO_W, "cpuBuffer", "Ljava/nio/ByteBuffer;"));
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new FieldInsnNode(GETFIELD, UBO_W, "bufferSize", "I"));
        guard.add(new VarInsnNode(ILOAD, 2));
        guard.add(new MethodInsnNode(INVOKESPECIAL, UBO_W, "oalgo$shouldUpload", "(Ljava/nio/ByteBuffer;IZ)Z", false));
        guard.add(new JumpInsnNode(IFEQ, lSkipWrite));
        fau.instructions.insertBefore(getEnc, guard);
        InsnList afterWrite = new InsnList();
        afterWrite.add(lSkipWrite);
        afterWrite.add(new FrameNode(F_NEW, 3, new Object[]{UBO_W, GPU_BUF, INTEGER}, 0, new Object[]{}));
        fau.instructions.insert(writeBuf, afterWrite);

        // 16d. close(): reset oalgo$lastUploadedLen = -1 at entry (preserves gpuBuffer.close & oalgo$releaseCpuCheckout!)
        MethodNode closeM = requireMethod(cn, "close", "()V");
        InsnList resetLen = new InsnList();
        resetLen.add(new VarInsnNode(ALOAD, 0));
        resetLen.add(new InsnNode(ICONST_M1));
        resetLen.add(new FieldInsnNode(PUTFIELD, UBO_W, "oalgo$lastUploadedLen", "I"));
        closeM.instructions.insert(resetLen);
        addMarker(cn);
    }

    // =========================================================================
    // 17. BufferQuad
    // =========================================================================
    private static void patchBufferQuad(ClassNode cn) {
        MethodNode tm = requireMethod(cn, "tryMerge",
            "(L" + BQUAD + ";Lcom/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/BufferMergeDirectionEnum;)Z");

        // Replace `sipush 2048; istore 11; getstatic earthCurveRatio ... ifeq ... bipush 16; istore 11;
        // iload 7; iload 11; if_icmplt ...; iload 5; iload 11; floorDiv; iload 3; iload 11; floorDiv; if_icmpeq ...`
        AbstractInsnNode sipush2048 = null;
        MethodInsnNode floorDiv2 = null;
        int floorDivCount = 0;
        for (AbstractInsnNode n = tm.instructions.getFirst(); n != null; n = n.getNext()) {
            if (sipush2048 == null && n instanceof IntInsnNode ii && ii.getOpcode() == SIPUSH && ii.operand == 2048) {
                sipush2048 = ii;
            }
            if (n instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "floorDiv".equals(mi.name)) {
                floorDivCount++;
                if (floorDivCount == 2) floorDiv2 = mi;
            }
        }
        if (sipush2048 == null || floorDiv2 == null || floorDivCount != 2) {
            throw new IllegalStateException("Unexpected earthCurve/floorDiv block in BufferQuad.tryMerge (count=" + floorDivCount + ")");
        }
        // After floorDiv2: if_icmpeq L_OK; iconst_0; ireturn; L_OK
        AbstractInsnNode ifEqOk = floorDiv2.getNext();
        if (!(ifEqOk instanceof JumpInsnNode jmpOk && jmpOk.getOpcode() == IF_ICMPEQ)) {
            throw new IllegalStateException("Expected IF_ICMPEQ after second floorDiv in BufferQuad.tryMerge");
        }
        LabelNode lAfterDiv = jmpOk.label;
        AbstractInsnNode afterBlock = ifEqOk.getNext(); // iconst_0; ireturn stay intact right after our new IF_ICMPEQ!

        // Remove [sipush2048 .. ifEqOk] inclusive
        for (AbstractInsnNode p = sipush2048; p != afterBlock; ) {
            AbstractInsnNode nxt = p.getNext();
            tm.instructions.remove(p);
            p = nxt;
        }
        Object[] mergeLocals = new Object[]{
            BQUAD, BQUAD, "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/BufferMergeDirectionEnum",
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        };
        LabelNode lEcFalse = new LabelNode();
        LabelNode lCheckWidth = new LabelNode();
        LabelNode lShiftFalse = new LabelNode();
        LabelNode lDoShift = new LabelNode();
        InsnList fastDiv = new InsnList();
        // int maxWidth = earthCurveActive ? 16 : 2048; (slot 11)
        fastDiv.add(new FieldInsnNode(GETSTATIC, HELPER, "earthCurveActive", "Z"));
        fastDiv.add(new JumpInsnNode(IFEQ, lEcFalse));
        fastDiv.add(new IntInsnNode(BIPUSH, 16));
        fastDiv.add(new JumpInsnNode(GOTO, lCheckWidth));
        fastDiv.add(lEcFalse);
        fastDiv.add(new FrameNode(F_NEW, mergeLocals.length, mergeLocals, 0, new Object[]{}));
        fastDiv.add(new IntInsnNode(SIPUSH, 2048));
        fastDiv.add(lCheckWidth);
        fastDiv.add(new FrameNode(F_NEW, mergeLocals.length, mergeLocals, 1, new Object[]{INTEGER}));
        fastDiv.add(new VarInsnNode(ISTORE, 11));
        // if (thisWidth >= maxWidth) return false;
        LabelNode lWidthOk = new LabelNode();
        Object[] mergeLocals11 = new Object[]{
            BQUAD, BQUAD, "com/seibel/distanthorizons/core/dataObjects/render/bufferBuilding/BufferMergeDirectionEnum",
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        };
        fastDiv.add(new VarInsnNode(ILOAD, 7));
        fastDiv.add(new VarInsnNode(ILOAD, 11));
        fastDiv.add(new JumpInsnNode(IF_ICMPLT, lWidthOk));
        fastDiv.add(new InsnNode(ICONST_0));
        fastDiv.add(new InsnNode(IRETURN));
        fastDiv.add(lWidthOk);
        fastDiv.add(new FrameNode(F_NEW, mergeLocals11.length, mergeLocals11, 0, new Object[]{}));
        // int shift = (maxWidth == 16) ? 4 : 11; (reuse slot 11!)
        fastDiv.add(new VarInsnNode(ILOAD, 11));
        fastDiv.add(new IntInsnNode(BIPUSH, 16));
        fastDiv.add(new JumpInsnNode(IF_ICMPNE, lShiftFalse));
        fastDiv.add(new InsnNode(ICONST_4));
        fastDiv.add(new JumpInsnNode(GOTO, lDoShift));
        fastDiv.add(lShiftFalse);
        fastDiv.add(new FrameNode(F_NEW, mergeLocals11.length, mergeLocals11, 0, new Object[]{}));
        fastDiv.add(new IntInsnNode(BIPUSH, 11));
        fastDiv.add(lDoShift);
        fastDiv.add(new FrameNode(F_NEW, mergeLocals11.length, mergeLocals11, 1, new Object[]{INTEGER}));
        fastDiv.add(new VarInsnNode(ISTORE, 11));
        // if ((otherPos >> shift) == (thisPos >> shift)) goto lAfterDiv; else fallthrough to iconst_0; ireturn
        fastDiv.add(new VarInsnNode(ILOAD, 5));
        fastDiv.add(new VarInsnNode(ILOAD, 11));
        fastDiv.add(new InsnNode(ISHR));
        fastDiv.add(new VarInsnNode(ILOAD, 3));
        fastDiv.add(new VarInsnNode(ILOAD, 11));
        fastDiv.add(new InsnNode(ISHR));
        fastDiv.add(new JumpInsnNode(IF_ICMPEQ, lAfterDiv));
        tm.instructions.insertBefore(afterBlock, fastDiv);

        // Also replace Config...showOverlappingQuadErrors.get().booleanValue() with volatile field read
        replaceBooleanConfigRead(tm, CFG_DBG, "showOverlappingQuadErrors", HELPER, "showOverlappingQuadErrors");
        if (tm.localVariables != null) tm.localVariables.clear();
        addMarker(cn);
    }

    // =========================================================================
    // Helper: replace `GETSTATIC owner.cfgField; INVOKEVIRTUAL ConfigEntry.get; CHECKCAST Box; INVOKEVIRTUAL unbox`
    // =========================================================================
    private static int replaceBooleanConfigRead(MethodNode mn, String cfgOwner, String cfgField, String dstOwner, String dstField) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && cfgOwner.equals(fi.owner) && cfgField.equals(fi.name)) {
                AbstractInsnNode g = fi.getNext();
                AbstractInsnNode cc = g != null ? g.getNext() : null;
                AbstractInsnNode ub = cc != null ? cc.getNext() : null;
                if (g instanceof MethodInsnNode mg && "get".equals(mg.name)
                        && cc instanceof TypeInsnNode tc && "java/lang/Boolean".equals(tc.desc)
                        && ub instanceof MethodInsnNode mu && "booleanValue".equals(mu.name)) {
                    nxt = ub.getNext();
                    mn.instructions.set(fi, new FieldInsnNode(GETSTATIC, dstOwner, dstField, "Z"));
                    mn.instructions.remove(g);
                    mn.instructions.remove(cc);
                    mn.instructions.remove(ub);
                    count++;
                }
            }
            n = nxt;
        }
        if (count == 0) throw new IllegalStateException("Missing boolean config read " + cfgOwner + "." + cfgField + " in " + mn.name);
        return count;
    }

    private static int replaceIntConfigRead(MethodNode mn, String cfgOwner, String cfgField, String dstOwner, String dstField) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && cfgOwner.equals(fi.owner) && cfgField.equals(fi.name)) {
                AbstractInsnNode g = fi.getNext();
                AbstractInsnNode cc = g != null ? g.getNext() : null;
                AbstractInsnNode ub = cc != null ? cc.getNext() : null;
                if (g instanceof MethodInsnNode mg && "get".equals(mg.name)
                        && cc instanceof TypeInsnNode tc && "java/lang/Integer".equals(tc.desc)
                        && ub instanceof MethodInsnNode mu && "intValue".equals(mu.name)) {
                    nxt = ub.getNext();
                    mn.instructions.set(fi, new FieldInsnNode(GETSTATIC, dstOwner, dstField, "I"));
                    mn.instructions.remove(g);
                    mn.instructions.remove(cc);
                    mn.instructions.remove(ub);
                    count++;
                }
            }
            n = nxt;
        }
        if (count == 0) throw new IllegalStateException("Missing int config read " + cfgOwner + "." + cfgField + " in " + mn.name);
        return count;
    }

    private static int replaceFloatConfigRead(MethodNode mn, String cfgOwner, String cfgField, String dstOwner, String dstField) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && cfgOwner.equals(fi.owner) && cfgField.equals(fi.name)) {
                AbstractInsnNode g = fi.getNext();
                AbstractInsnNode cc = g != null ? g.getNext() : null;
                AbstractInsnNode ub = cc != null ? cc.getNext() : null;
                if (g instanceof MethodInsnNode mg && "get".equals(mg.name)
                        && cc instanceof TypeInsnNode tc && "java/lang/Float".equals(tc.desc)
                        && ub instanceof MethodInsnNode mu && "floatValue".equals(mu.name)) {
                    nxt = ub.getNext();
                    mn.instructions.set(fi, new FieldInsnNode(GETSTATIC, dstOwner, dstField, "F"));
                    mn.instructions.remove(g);
                    mn.instructions.remove(cc);
                    mn.instructions.remove(ub);
                    count++;
                }
            }
            n = nxt;
        }
        if (count == 0) throw new IllegalStateException("Missing float config read " + cfgOwner + "." + cfgField + " in " + mn.name);
        return count;
    }

    private static int replaceObjConfigRead(MethodNode mn, String cfgOwner, String cfgField, String dstOwner, String dstField, String dstDesc, boolean hasCheckcast) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && cfgOwner.equals(fi.owner) && cfgField.equals(fi.name)) {
                AbstractInsnNode g = fi.getNext();
                if (g instanceof MethodInsnNode mg && "get".equals(mg.name)) {
                    if (hasCheckcast) {
                        AbstractInsnNode cc = g.getNext();
                        if (cc instanceof TypeInsnNode tc && tc.getOpcode() == CHECKCAST) {
                            nxt = cc.getNext();
                            mn.instructions.set(fi, new FieldInsnNode(GETSTATIC, dstOwner, dstField, dstDesc));
                            mn.instructions.remove(g);
                            mn.instructions.remove(cc);
                            count++;
                        }
                    } else {
                        nxt = g.getNext();
                        mn.instructions.set(fi, new FieldInsnNode(GETSTATIC, dstOwner, dstField, dstDesc));
                        mn.instructions.remove(g);
                        count++;
                    }
                }
            }
            n = nxt;
        }
        if (count == 0) throw new IllegalStateException("Missing obj config read " + cfgOwner + "." + cfgField + " in " + mn.name);
        return count;
    }

    // =========================================================================
    // 18. ColumnRenderBufferBuilder (preserves exact SeedGen HEAD/RETURN & signatures!)
    // =========================================================================
    private static void patchColumnRenderBufferBuilder(ClassNode cn) {
        // 18a. makeLodRenderData:
        //   - Call OalgoW09MeshRenderHelper.refresh() once per section
        //   - Pool the 5 scratch arrays (slots 17..21) from OalgoW09MeshRenderHelper.getScratch()
        //   - Clear adjViews on BOTH normal exit and catch exit of innermost try-with-resources
        //   - Reuse local 7 (debugEnable) in the inner loop instead of re-reading columnBuilderDebugEnable.get()
        MethodNode make = requireMethod(cn, "makeLodRenderData", null);

        // Locate the 5 array allocations:
        //   1) GETSTATIC CARDINAL_COMPASS; ARRAYLENGTH; ANEWARRAY ColumnRenderView; ASTORE 17
        //   2) GETSTATIC ALL; ARRAYLENGTH; NEWARRAY short; ASTORE 18
        //   3) GETSTATIC ALL; ARRAYLENGTH; NEWARRAY int; ASTORE 19
        //   4) GETSTATIC ALL; ARRAYLENGTH; NEWARRAY boolean; ASTORE 20
        //   5) GETSTATIC ALL; ARRAYLENGTH; NEWARRAY byte; ASTORE 21
        FieldInsnNode firstCardinal = null;
        VarInsnNode astore21 = null;
        for (AbstractInsnNode n = make.instructions.getFirst(); n != null; n = n.getNext()) {
            if (firstCardinal == null && n instanceof FieldInsnNode fi && EDH_DIR.equals(fi.owner)
                    && "CARDINAL_COMPASS".equals(fi.name)
                    && fi.getNext() != null && fi.getNext().getOpcode() == ARRAYLENGTH
                    && fi.getNext().getNext() instanceof TypeInsnNode ti && COL_VIEW.equals(ti.desc)) {
                firstCardinal = fi;
            }
            if (firstCardinal != null && n instanceof VarInsnNode v && v.getOpcode() == ASTORE && v.var == 21
                    && v.getPrevious() instanceof IntInsnNode ii && ii.getOpcode() == NEWARRAY && ii.operand == T_BYTE) {
                astore21 = v;
                break;
            }
        }
        if (firstCardinal == null || astore21 == null) {
            throw new IllegalStateException("Missing scratch array allocations in ColumnRenderBufferBuilder.makeLodRenderData");
        }
        // Replace ONLY the 5 allocations while keeping the 4 `adjViews[DIR] = local12..15` stores intact!
        // Specifically:
        //   - Replace `CARDINAL_COMPASS; ARRAYLENGTH; ANEWARRAY ColumnRenderView; ASTORE 17` with:
        //     `refresh(); getScratch(); dup -> astore 17 = .adjViews; dup -> astore 18 = .fluidTileIds; dup -> astore 19 = .adjFaceColors; dup -> astore 20 = .modelSideHidden; .modelSideSkyLight -> astore 21`
        //   - Remove the 4 primitive `ALL; ARRAYLENGTH; NEWARRAY ...; ASTORE 18..21` blocks!
        AbstractInsnNode astore17 = firstCardinal.getNext().getNext().getNext();
        if (!(astore17 instanceof VarInsnNode v17 && v17.getOpcode() == ASTORE && v17.var == 17)) {
            throw new IllegalStateException("Expected ASTORE 17 after ANEWARRAY ColumnRenderView");
        }
        // Find start of primitive array allocs (right after `aastore` for WEST, which is `GETSTATIC EDhDirection.ALL`)
        AbstractInsnNode firstAll = astore17.getNext();
        while (firstAll != null && !(firstAll instanceof FieldInsnNode fi && EDH_DIR.equals(fi.owner) && "ALL".equals(fi.name))) {
            firstAll = firstAll.getNext();
        }
        if (firstAll == null) throw new IllegalStateException("Missing EDhDirection.ALL scratch array start");

        InsnList loadScratch = new InsnList();
        loadScratch.add(new MethodInsnNode(INVOKESTATIC, HELPER, "refresh", "()V", false));
        loadScratch.add(new MethodInsnNode(INVOKESTATIC, HELPER, "getScratch", "()L" + HELPER + ";", false));
        loadScratch.add(new InsnNode(DUP));
        loadScratch.add(new FieldInsnNode(GETFIELD, HELPER, "adjViews", "[L" + COL_VIEW + ";"));
        loadScratch.add(new VarInsnNode(ASTORE, 17));
        loadScratch.add(new InsnNode(DUP));
        loadScratch.add(new FieldInsnNode(GETFIELD, HELPER, "fluidTileIds", "[S"));
        loadScratch.add(new VarInsnNode(ASTORE, 18));
        loadScratch.add(new InsnNode(DUP));
        loadScratch.add(new FieldInsnNode(GETFIELD, HELPER, "adjFaceColors", "[I"));
        loadScratch.add(new VarInsnNode(ASTORE, 19));
        loadScratch.add(new InsnNode(DUP));
        loadScratch.add(new FieldInsnNode(GETFIELD, HELPER, "modelSideHidden", "[Z"));
        loadScratch.add(new VarInsnNode(ASTORE, 20));
        loadScratch.add(new FieldInsnNode(GETFIELD, HELPER, "modelSideSkyLight", "[B"));
        loadScratch.add(new VarInsnNode(ASTORE, 21));

        make.instructions.insertBefore(firstCardinal, loadScratch);
        AbstractInsnNode after17 = astore17.getNext();
        for (AbstractInsnNode p = firstCardinal; p != after17; ) {
            AbstractInsnNode nxt = p.getNext();
            make.instructions.remove(p);
            p = nxt;
        }
        AbstractInsnNode after21 = astore21.getNext();
        for (AbstractInsnNode p = firstAll; p != after21; ) {
            AbstractInsnNode nxt = p.getNext();
            make.instructions.remove(p);
            p = nxt;
        }

        // Insert `OalgoW09MeshRenderHelper.clearCurrentAdjViews()` at the normal exit AND catch handler
        // of the innermost try-with-resources covering `local 16`!
        // In makeLodRenderData, the innermost TryCatchBlock is the first one whose handler stores into local 17
        // and calls `local 16.close()`!
        TryCatchBlockNode innerTcb = null;
        for (TryCatchBlockNode tcb : make.tryCatchBlocks) {
            if ("java/lang/Throwable".equals(tcb.type)) {
                AbstractInsnNode h = tcb.handler.getNext();
                while (h != null && (h instanceof FrameNode || h instanceof LabelNode || h.getOpcode() == -1)) {
                    h = h.getNext();
                }
                if (h instanceof VarInsnNode vh && vh.getOpcode() == ASTORE && vh.var == 17) {
                    innerTcb = tcb;
                    break;
                }
            }
        }
        if (innerTcb == null) {
            throw new IllegalStateException("Could not find innermost try-with-resources handler (astore 17) in makeLodRenderData");
        }
        // Normal exit: right at innerTcb.end (after FrameNode at innerTcb.end if any, before `aload 16`)
        AbstractInsnNode normPos = innerTcb.end.getNext();
        while (normPos != null && (normPos instanceof FrameNode || normPos instanceof LabelNode || normPos.getOpcode() == -1)) {
            normPos = normPos.getNext();
        }
        if (!(normPos instanceof VarInsnNode vn && vn.getOpcode() == ALOAD && vn.var == 16)) {
            throw new IllegalStateException("Expected ALOAD 16 at normal exit of innermost try in makeLodRenderData");
        }
        make.instructions.insertBefore(
            normPos,
            new MethodInsnNode(INVOKESTATIC, HELPER, "clearCurrentAdjViews", "()V", false)
        );
        // Catch exit: right after `astore 17` at innerTcb.handler
        AbstractInsnNode catchAstore = innerTcb.handler.getNext();
        while (catchAstore != null && (catchAstore instanceof FrameNode || catchAstore instanceof LabelNode || catchAstore.getOpcode() == -1)) {
            catchAstore = catchAstore.getNext();
        }
        make.instructions.insert(
            catchAstore,
            new MethodInsnNode(INVOKESTATIC, HELPER, "clearCurrentAdjViews", "()V", false)
        );

        // Replace SECOND occurrence of `columnBuilderDebugEnable.get().booleanValue()` (inside inner loop) with `iload 7`
        int dbgSeen = 0;
        boolean replacedInnerDbg = false;
        for (AbstractInsnNode n = make.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && CFG_COL_DBG.equals(fi.owner) && "columnBuilderDebugEnable".equals(fi.name)) {
                dbgSeen++;
                if (dbgSeen == 2) {
                    AbstractInsnNode g = fi.getNext();
                    AbstractInsnNode cc = g.getNext();
                    AbstractInsnNode ub = cc.getNext();
                    nxt = ub.getNext();
                    make.instructions.set(fi, new VarInsnNode(ILOAD, 7));
                    make.instructions.remove(g);
                    make.instructions.remove(cc);
                    make.instructions.remove(ub);
                    replacedInnerDbg = true;
                    break;
                }
            }
            n = nxt;
        }
        if (!replacedInnerDbg) {
            throw new IllegalStateException("Missing inner-loop columnBuilderDebugEnable read in makeLodRenderData");
        }
        if (make.localVariables != null) make.localVariables.clear();

        // 18b. addRenderDataPointToBuilder: replace 3 ConfigEntry.get() reads with volatile fields
        MethodNode addDp = requireMethod(cn, "addRenderDataPointToBuilder", null);
        replaceObjConfigRead(addDp, CFG_DBG, "debugRenderingColors", HELPER, "debugRenderingColors", "L" + DBG_ENUM + ";", true);
        replaceFloatConfigRead(addDp, CFG_QUAL, "saturationMultiplier", HELPER, "saturationMultiplier");
        replaceFloatConfigRead(addDp, CFG_QUAL, "brightnessMultiplier", HELPER, "brightnessMultiplier");
        addMarker(cn);
    }

    // =========================================================================
    // 19. ColumnBox (makeAdjVerticalQuad untouched for SeedGen SkipCpuSideQuadMixin!)
    // =========================================================================
    private static void patchColumnBox(ClassNode cn) {
        MethodNode addBox = requireMethod(cn, "addBoxQuadsToBuilder", null);
        replaceBooleanConfigRead(addBox, CFG_CULL, "enableCaveCulling", HELPER, "enableCaveCulling");
        replaceIntConfigRead(addBox, CFG_CULL, "caveCullingHeight", HELPER, "caveCullingHeight");
        addMarker(cn);
    }

    // =========================================================================
    // 20. ColumnModel
    // =========================================================================
    private static void patchColumnModel(ClassNode cn) {
        MethodNode addModel = requireMethod(cn, "addModelQuadsToBuilder", null);
        replaceFloatConfigRead(addModel, CFG_QUAL, "saturationMultiplier", HELPER, "saturationMultiplier");
        replaceFloatConfigRead(addModel, CFG_QUAL, "brightnessMultiplier", HELPER, "brightnessMultiplier");
        replaceObjConfigRead(addModel, CFG_QUAL, "transparency", HELPER, "transparency", "L" + TRANSP_ENUM + ";", false);
        addMarker(cn);
    }

    // =========================================================================
    // Driver: <check|apply> <inDir> <outDir>
    // =========================================================================
    private static final String[] TARGETS = {
        FRUSTUM, RBH, CLOUD, MC_RENDER_W, MC_CONV,
        TERRAIN_R, FOG_R, RPW, COPY_R, FADE_R,
        GEN_R, GEN_VC, TAA_R, SSAO_R, TEX_W, UBO_W,
        BQUAD, CRBB, CBOX, CMODEL
    };

    private static void applyToClass(ClassNode cn) {
        switch (cn.name) {
            case FRUSTUM -> patchDhFrustumBounds(cn);
            case RBH -> patchRenderBufferHandler(cn);
            case CLOUD -> patchCloudRenderHandler(cn);
            case MC_RENDER_W -> patchMinecraftRenderWrapper(cn);
            case MC_CONV -> patchMcObjectConverter(cn);
            case TERRAIN_R -> patchBlazeDhTerrainRenderer(cn);
            case FOG_R -> patchBlazeDhFogRenderer(cn);
            case RPW -> patchRenderPassWrapper(cn);
            case COPY_R -> patchBlazeDhCopyRenderer(cn);
            case FADE_R -> patchBlazeVanillaFadeRenderer(cn);
            case GEN_R -> patchBlazeDhGenericObjectRenderer(cn);
            case GEN_VC -> patchBlazeGenericObjectVertexContainer(cn);
            case TAA_R -> patchBlazeDhTaaRenderer(cn);
            case SSAO_R -> patchBlazeDhSsaoRenderer(cn);
            case TEX_W -> patchBlazeTextureWrapper(cn);
            case UBO_W -> patchBlazeUniformBufferWrapper(cn);
            case BQUAD -> patchBufferQuad(cn);
            case CRBB -> patchColumnRenderBufferBuilder(cn);
            case CBOX -> patchColumnBox(cn);
            case CMODEL -> patchColumnModel(cn);
            default -> throw new IllegalStateException("Unknown target class: " + cn.name);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchDhRenderOpt <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);

        int patchedCount = 0;
        int unpatchedCount = 0;

        Path helperIn = inDir.resolve(HELPER + ".class");
        boolean helperPresent = Files.isRegularFile(helperIn);
        if (helperPresent) {
            ClassNode hcn = readClass(Files.readAllBytes(helperIn));
            if (!hasField(hcn, MARKER)) helperPresent = false;
        }
        if (helperPresent) patchedCount++; else unpatchedCount++;

        for (String t : TARGETS) {
            Path p = inDir.resolve(t + ".class");
            if (!Files.isRegularFile(p)) {
                System.err.println("ERROR: missing class " + t);
                System.exit(2);
            }
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = readClass(raw);
            if (!t.equals(cn.name)) {
                System.err.println("ERROR: expected " + t + " got " + cn.name);
                System.exit(2);
            }
            boolean done = hasField(cn, MARKER);
            if (done) {
                patchedCount++;
            } else {
                unpatchedCount++;
                if (!checkOnly) {
                    applyToClass(cn);
                    byte[] out = writeAndVerify(cn);
                    Path dst = outDir.resolve(t + ".class");
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                }
            }
        }

        if (checkOnly) {
            if (unpatchedCount == 0) {
                System.out.println("PATCHED " + patchedCount + "/" + (TARGETS.length + 1));
                System.exit(0);
            } else {
                System.out.println("UNPATCHED patched=" + patchedCount + " unpatched=" + unpatchedCount);
                System.exit(1);
            }
        }

        if (unpatchedCount == 0) {
            System.out.println("ALREADY_PATCHED");
            System.exit(0);
        }

        if (!helperPresent) {
            byte[] hBytes = buildHelperClass();
            Path hOut = outDir.resolve(HELPER + ".class");
            Files.createDirectories(hOut.getParent());
            Files.write(hOut, hBytes);
        }
        System.out.println("PATCHED_CLASSES " + unpatchedCount);
    }
}
"""


def resolve_target_jar(target: Path) -> Path:
    if target.is_file():
        return target
    if target.is_dir():
        for name in DH_JAR_NAMES:
            cand = target / name
            if cand.is_file():
                return cand
        raise FileNotFoundError(
            f"None of {', '.join(DH_JAR_NAMES)} found in {target}"
        )
    raise FileNotFoundError(f"Target path not found: {target}")


def compile_java_patcher(tmp_dir: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_java_tools()
    src = tmp_dir / "PatchDhRenderOpt.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
    cls_dir = tmp_dir / "classes"
    cls_dir.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [javac, "--release", "21", "-proc:none", "-cp", asm_cp, "-d", str(cls_dir), str(src)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed to compile PatchDhRenderOpt.java:\n{res.stderr}\n{res.stdout}")
    return java, os.pathsep.join([str(cls_dir), asm_cp])


def rewrite_jar_canonical(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Canonical deterministic Python zipfile rewrite (aligned with Wave 9 DH combiner)."""
    entries: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zin:
        seen: set[str] = set()
        for info in zin.infolist():
            name = info.filename
            if name in seen:
                raise ValueError(f"Duplicate entry in source JAR {jar_path.name}: {name}")
            seen.add(name)
            if is_signature_entry(name):
                continue
            entries[name] = zin.read(name)

    for name, data in replacements.items():
        if is_signature_entry(name):
            continue
        entries[name] = data

    tmp_path = jar_path.with_name(jar_path.name + ".w09render.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name in sorted(entries.keys()):
                data = entries[name]
                zi = zipfile.ZipInfo(name, date_time=(2026, 4, 1, 0, 0, 0))
                zi.create_system = 0
                zi.external_attr = 0
                zi.extra = b""
                low = name.lower()
                if name.endswith("/") or (low.startswith("meta-inf/jarjar/") and low.endswith(".jar")):
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data, compress_type=zi.compress_type)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in rewritten JAR {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_patcher(mode: str, jar_path: Path, asm_dir: str | None) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    shader_replacements: dict[str, bytes] = {}
    shaders_unpatched = 0

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [e for e in (*TARGET_CLASS_ENTRIES, *TARGET_SHADER_ENTRIES) if e not in names]
        if missing:
            print(f"ERROR: missing expected entries in {jar_path.name}: {missing[:5]}", file=sys.stderr)
            return 2

        for se in TARGET_SHADER_ENTRIES:
            new_bytes, already = patch_shader(se, zf.read(se))
            if not already:
                shaders_unpatched += 1
                shader_replacements[se] = new_bytes

        with tempfile.TemporaryDirectory(prefix="oalgo_w09_dh_render_") as td:
            tmp = Path(td)
            in_dir = tmp / "in"
            out_dir = tmp / "out"
            in_dir.mkdir(parents=True, exist_ok=True)
            out_dir.mkdir(parents=True, exist_ok=True)

            for ce in TARGET_CLASS_ENTRIES:
                dst = in_dir / ce
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(ce))
            if HELPER_CLASS_ENTRY in names:
                hdst = in_dir / HELPER_CLASS_ENTRY
                hdst.parent.mkdir(parents=True, exist_ok=True)
                hdst.write_bytes(zf.read(HELPER_CLASS_ENTRY))

            java, cp = compile_java_patcher(tmp, asm_cp)
            proc = subprocess.run(
                [java, "-cp", cp, "PatchDhRenderOpt", mode, str(in_dir), str(out_dir)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            stdout = proc.stdout.strip()
            stderr = proc.stderr.strip()

            if mode == "check":
                if proc.returncode == 0 and shaders_unpatched == 0:
                    print(
                        f"OK {jar_path.name}: 20 classes + OalgoW09MeshRenderHelper + 8 Blaze shaders patched"
                    )
                    return 0
                if proc.returncode in (0, 1):
                    print(
                        f"UNPATCHED {jar_path.name}: classes=({stdout}) shaders_unpatched={shaders_unpatched}/8"
                    )
                    return 1
                print(f"ERROR {jar_path.name}: {stderr or stdout}", file=sys.stderr)
                return 2

            # apply mode
            if proc.returncode != 0:
                print(f"ERROR {jar_path.name}: {stderr or stdout}", file=sys.stderr)
                return 2

            class_replacements: dict[str, bytes] = {}
            for p in sorted(out_dir.rglob("*.class")):
                rel = p.relative_to(out_dir).as_posix()
                class_replacements[rel] = p.read_bytes()

    all_replacements = {**class_replacements, **shader_replacements}
    if not all_replacements:
        print(f"ALREADY_PATCHED {jar_path.name} (sha256={sha256_file(jar_path)[:16]})")
        return 0

    rewrite_jar_canonical(jar_path, all_replacements)
    print(
        f"PATCHED {jar_path.name}: classes={len(class_replacements)} shaders={len(shader_replacements)} "
        f"sha256={sha256_file(jar_path)}"
    )
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Wave 9 Distant Horizons quality-preserving render/culling/shader patcher (MC 26.4)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether target JAR is patched")
    mode.add_argument("--apply", action="store_true", help="Apply patch to target JAR")
    parser.add_argument("--mods", type=Path, default=None, help="Mods directory containing DistantHorizons-Suite-26.4.jar")
    parser.add_argument("--jar", type=Path, default=None, help="Direct path to DistantHorizons-Suite-26.4.jar")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("target", nargs="?", type=Path, default=None, help="Mods directory or JAR path")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    chosen = args.jar or args.mods or args.target
    if chosen is None:
        print("ERROR: specify a target JAR or mods directory via positional arg, --mods, or --jar", file=sys.stderr)
        return 2
    try:
        jar_path = resolve_target_jar(chosen)
        mode = "check" if args.check else "apply"
        return run_patcher(mode, jar_path, args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
