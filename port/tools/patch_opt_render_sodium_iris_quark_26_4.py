#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x render/color/Vulkan optimizer for MC 26.4.

Covers 3 canonical client JARs (zero cross-mod hard dependencies; preserves
nested Jar-in-Jar ZIP_STORED compression; ClassWriter.COMPUTE_MAXS only, never
COMPUTE_FRAMES or EXPAND_FRAMES; inline CheckClassAdapter + BasicVerifier):

1. Quark-Suite-26.4.jar
   - ConvulsionMatrixConfig: adds 3x256 int[] LUTs (oalgo$lutR/G/B) plus
     oalgo$isDiagonal / oalgo$isIdentity flags rebuilt in <init> and onReload,
     eliminating 9 double muls + 6 double adds + 6 i2d/d2i + 3 clamps per tinted
     quad for diagonal matrices (falls back to exact convolve([DI)I otherwise).
   - GreenerGrassModule$Client.registerGreenerColor: skips wrapping when
     disabled, when colorMatrix is identity, or when a block registers >1
     BlockTintSource (prevents ForgeZetaClient.getBlockColor from dropping
     secondary tint sources).
   - BiomeMixin.getWaterColor: static fast-path returning color immediately
     when GreenerGrassModule.affectWater is false (skips ZetaModuleManager.get).
   - MixinTBTheEndBiomeSource.biolith$cancelGetBiome: removes dead
     cir.setReturnValue(cir.getReturnValue()) no-op write.
   - assets/quark/textures/misc/panorama/panorama_{0..5}.png: deterministic
     1024x1024 -> 512x512 RGBA resize (~2.2 MB JAR reduction; only used in
     QuarkConfigHomeScreen).

2. Sodium-Suite-26.4.jar (nested net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar)
   - Adds OalgoQuarkMatrixColorProvider (pure Java, zero hard dependency on
     Quark) + single INVOKESTATIC hook at end of ColorProviderRegistry.<init>:
     detects GreenerGrassModule$Client$1 wrappers once at registry build time,
     restoring Sodium's fast BlendedColorProvider per-vertex smooth biome
     blending on vanilla grass/foliage blocks while preserving exact Quark
     tint math and preserving Aether/SereneSeasons/modded delegates.
   - BlockRenderer: hoists slice.hasBiomeBlend() out of tintQuad into prepare().

3. iris-neoforge-1.12.5+mc26.4.1.jar
   - Adds OalgoIrisRenderHelpers (EnumMap<Phase, Set<String>> unmapped cache +
     isDebugOverlayVisible() helper).
   - MixinBlockRenderer & MixinDefaultFluidRenderer: fixes inverted if_icmpeq
     in overrideBlock(int) and uninitialized lastBlockId (uses Integer.MIN_VALUE
     sentinel so blockId == -1 is also saved/restored correctly); hoists
     getBlockTypeIds() to a local in handleShaderPackTransparency.
   - MixinChunkMeshBuildTask: hoists getBlockStateIds() to a local in
     iris$onRenderModel and iris$onRenderLiquid.
   - MixinRenderSectionManagerShadow: converts iris$traverseFix @WrapOperation
     to zero-alloc @ModifyArg(index=3), and finalizeShadowRenderLists
     @WrapMethod to @Inject(HEAD, cancellable=true) (eliminates Object[]/boxing).
   - MixinDefaultChunkRenderer: converts iris$checkPreparedBatch @WrapOperation
     to zero-alloc @Inject with @Local RenderRegion / MultiDrawBatch.
   - MixinVulkanCommandEncoder: converts iris$endRenderPass and
     iris$finishWorldPass @WrapOperation to zero-alloc @WrapWithCondition.
   - MixinWorldUniforms.oalgo$shouldLogUnmapped: delegates to
     OalgoIrisRenderHelpers.shouldLogUnmapped (zero StringBuilder alloc).
   - IrisPipelines.getPipeline: short-circuits non-null primary map hits and
     checks "sodium".equals(ns) before ns.contains("sodium").
   - ShadowRenderer.renderShadowPass: removes redundant first ArrayList<>(),
     reuses List<BlockEntity> + 3x Matrix4f fields, and gates debugStringTerrain
     StringJoiner behind OalgoIrisRenderHelpers.isDebugOverlayVisible().
   - WorldRenderPass: caches gameTime & frameCounter once in <init> for
     beforeDraw().
   - VulkanTextureState: reuses flush/single-view buffers in flush() and
     short-circuits takeClears() before ArrayList allocation when no keys match.
   - Wave-2 Spark fixes:
     * MixinBufferBuilder: replaces fillExtendedData's BufferBuilderPolygonView
       + 35 QuadView/TriView interface calls + duplicate memGetFloat loads +
       dead Arrays.fill(vertexOffsets, 0L) with direct-pointer
       OalgoIrisRenderHelpers.fillExtendedDataFast; hoists
       CapturedRenderingState.INSTANCE in iris$fillPerVertexData entityId write.
     * VulkanPackResources + VulkanShaderBindings.bind (OalgoVulkanBindHelper):
       caches flat sampler/slot/descriptor/binding/type arrays per heap,
       eliminating LinkedHashMap/Iterator allocations, map lookups,
       Type.valueOf(), per-slot VkDescriptorImageInfo.calloc(1), and repeated
       uniformBuffers() calls on every draw call.
     * IrisDhProgram.drawBatch: reuses Vector2i passSize, caches uniform byte
       offsets (modelOffset/uSkyLight/uBlockLight) in int[3] (eliminates 3
       HashMap lookups per DH LOD draw), and replaces List.iterator() with
       indexed loop.
     * ShadowRenderer.extractVisibleEntities: hoists 9x Minecraft.getInstance()
       and precomputes frozen/unfrozen partialTicks outside the entity loop;
       reorders the cheap build-height/section-visibility check before
       shouldRender/hasIndirectPassenger (exact original semantics).

Usage:
  py -3.14 port/tools/patch_opt_render_sodium_iris_quark_26_4.py --check --mods <dir>
  py -3.14 port/tools/patch_opt_render_sodium_iris_quark_26_4.py --apply --mods <dir>

Exit codes:
  0  patched / already up to date
  1  pending changes (--check)
  2  error / missing target / invalid jar
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

QUARK_JAR = "Quark-Suite-26.4.jar"
SODIUM_JAR = "Sodium-Suite-26.4.jar"
SODIUM_INNER_JAR = "META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar"
IRIS_JAR = "iris-neoforge-1.12.5+mc26.4.1.jar"

MARKER_QUARK = "META-INF/oalgo-opt-render-quark-26.4.marker"
MARKER_SODIUM = "META-INF/oalgo-opt-render-sodium-26.4.marker"
MARKER_IRIS = "META-INF/oalgo-opt-render-iris-26.4.marker"
MARKER_VERSION = b"oalgo-opt-render-sodium-iris-quark-26.4:v1\n"
MARKER_VERSION_IRIS = b"oalgo-opt-render-sodium-iris-quark-26.4:v4\n"

PANORAMA_ENTRIES = tuple(
    f"assets/quark/textures/misc/panorama/panorama_{i}.png" for i in range(6)
)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

# Stub Java sources for compiling pure-Java helper classes with javac 25
# (compile-time only; never packaged into the patched JARs).
STUB_SOURCES: dict[str, str] = {
    "net/minecraft/world/level/block/Block.java": """
package net.minecraft.world.level.block;
public class Block {}
""",
    "net/minecraft/world/level/block/Blocks.java": """
package net.minecraft.world.level.block;
public class Blocks {
    public static final Block GRASS_BLOCK = null;
    public static final Block FERN = null;
    public static final Block SHORT_GRASS = null;
    public static final Block POTTED_FERN = null;
    public static final Block PINK_PETALS = null;
    public static final Block SUGAR_CANE = null;
    public static final Block LARGE_FERN = null;
    public static final Block TALL_GRASS = null;
    public static final Block OAK_LEAVES = null;
    public static final Block JUNGLE_LEAVES = null;
    public static final Block ACACIA_LEAVES = null;
    public static final Block DARK_OAK_LEAVES = null;
    public static final Block VINE = null;
    public static final Block MANGROVE_LEAVES = null;
}
""",
    "net/minecraft/world/level/block/state/BlockState.java": """
package net.minecraft.world.level.block.state;
public class BlockState {}
""",
    "net/minecraft/core/BlockPos.java": """
package net.minecraft.core;
public class BlockPos {
    public int getY() { return 0; }
    public static class MutableBlockPos extends BlockPos {}
}
""",
    "net/minecraft/client/color/block/BlockTintSource.java": """
package net.minecraft.client.color.block;
public interface BlockTintSource {}
""",
    "net/minecraft/client/color/block/BlockColors.java": """
package net.minecraft.client.color.block;
public class BlockColors {}
""",
    "net/minecraft/client/gui/components/debug/DebugScreenEntryList.java": """
package net.minecraft.client.gui.components.debug;
public class DebugScreenEntryList {
    public boolean isOverlayVisible() { return false; }
}
""",
    "net/minecraft/client/Minecraft.java": """
package net.minecraft.client;
import net.minecraft.client.gui.components.debug.DebugScreenEntryList;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.renderer.LevelRenderer;
import net.minecraft.client.renderer.entity.EntityRenderDispatcher;
public class Minecraft {
    public DebugScreenEntryList debugEntries;
    public ClientLevel level;
    public Options options;
    public LevelRenderer levelRenderer;
    public LocalPlayer player;
    public EntityRenderDispatcher getEntityRenderDispatcher() { return null; }
    public static Minecraft getInstance() { return null; }
}
""",
    "net/minecraft/client/OptionInstance.java": """
package net.minecraft.client;
public class OptionInstance<T> {
    public T get() { return null; }
}
""",
    "net/minecraft/client/Options.java": """
package net.minecraft.client;
public class Options {
    public int getEffectiveRenderDistance() { return 0; }
    public OptionInstance<Double> entityDistanceScaling() { return null; }
}
""",
    "net/minecraft/client/DeltaTracker.java": """
package net.minecraft.client;
public interface DeltaTracker {
    float getGameTimeDeltaPartialTick(boolean runsNormally);
}
""",
    "net/minecraft/world/TickRateManager.java": """
package net.minecraft.world;
import net.minecraft.world.entity.Entity;
public class TickRateManager {
    public boolean isEntityFrozen(Entity e) { return false; }
}
""",
    "net/minecraft/world/entity/Entity.java": """
package net.minecraft.world.entity;
import net.minecraft.core.BlockPos;
public class Entity {
    public int tickCount;
    public double xOld;
    public double yOld;
    public double zOld;
    public static void setViewScale(double s) {}
    public boolean hasIndirectPassenger(Entity e) { return false; }
    public BlockPos blockPosition() { return null; }
    public double getX() { return 0; }
    public double getY() { return 0; }
    public double getZ() { return 0; }
}
""",
    "net/minecraft/client/player/AbstractClientPlayer.java": """
package net.minecraft.client.player;
import net.minecraft.world.entity.Entity;
public class AbstractClientPlayer extends Entity {
    public boolean isSpectator() { return false; }
}
""",
    "net/minecraft/client/player/LocalPlayer.java": """
package net.minecraft.client.player;
public class LocalPlayer extends AbstractClientPlayer {}
""",
    "net/minecraft/client/multiplayer/ClientLevel.java": """
package net.minecraft.client.multiplayer;
import net.minecraft.world.TickRateManager;
import net.minecraft.world.entity.Entity;
public class ClientLevel {
    public TickRateManager tickRateManager() { return null; }
    public Iterable<Entity> entitiesForRendering() { return null; }
    public boolean isOutsideBuildHeight(int y) { return false; }
}
""",
    "net/minecraft/world/phys/Vec3.java": """
package net.minecraft.world.phys;
public class Vec3 {
    public double x() { return 0; }
    public double y() { return 0; }
    public double z() { return 0; }
}
""",
    "net/minecraft/client/Camera.java": """
package net.minecraft.client;
import net.minecraft.world.phys.Vec3;
public class Camera {
    public Vec3 position() { return null; }
}
""",
    "net/minecraft/client/renderer/culling/Frustum.java": """
package net.minecraft.client.renderer.culling;
public class Frustum {}
""",
    "net/minecraft/client/renderer/entity/state/EntityRenderState.java": """
package net.minecraft.client.renderer.entity.state;
public class EntityRenderState {}
""",
    "net/minecraft/client/renderer/state/level/LevelRenderState.java": """
package net.minecraft.client.renderer.state.level;
import java.util.List;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
public class LevelRenderState {
    public List<EntityRenderState> entityRenderStates;
}
""",
    "net/minecraft/client/renderer/entity/EntityRenderDispatcher.java": """
package net.minecraft.client.renderer.entity;
import net.minecraft.client.renderer.culling.Frustum;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.world.entity.Entity;
public class EntityRenderDispatcher {
    public boolean shouldRender(Entity e, Frustum f, double x, double y, double z, float pt) { return false; }
    public EntityRenderState extractEntity(Entity e, float pt) { return null; }
}
""",
    "net/minecraft/client/renderer/LevelRenderer.java": """
package net.minecraft.client.renderer;
import net.minecraft.core.BlockPos;
public class LevelRenderer {
    public boolean isSectionCompiledAndVisible(BlockPos p, long l) { return false; }
}
""",
    "org/joml/Vector3f.java": """
package org.joml;
public class Vector3f {
    public float x, y, z;
}
""",
    "org/joml/Vector2i.java": """
package org.joml;
public class Vector2i {
    public Vector2i() {}
    public Vector2i set(int x, int y) { return this; }
}
""",
    "org/lwjgl/system/Pointer.java": """
package org.lwjgl.system;
public interface Pointer {
    long address();
}
""",
    "org/lwjgl/system/Struct.java": """
package org.lwjgl.system;
public abstract class Struct implements Pointer {
    @Override public long address() { return 0; }
}
""",
    "org/lwjgl/system/StructBuffer.java": """
package org.lwjgl.system;
public abstract class StructBuffer<T extends Struct> implements Pointer {
    @Override public long address() { return 0; }
    public T get(int index) { return null; }
}
""",
    "org/lwjgl/system/MemoryStack.java": """
package org.lwjgl.system;
import java.nio.LongBuffer;
public class MemoryStack implements AutoCloseable {
    public static MemoryStack stackPush() { return null; }
    public LongBuffer longs(long v) { return null; }
    @Override public void close() {}
}
""",
    "org/lwjgl/system/MemoryUtil.java": """
package org.lwjgl.system;
public class MemoryUtil {
    public static float memGetFloat(long ptr) { return 0; }
    public static int memGetInt(long ptr) { return 0; }
    public static void memPutFloat(long ptr, float v) {}
    public static void memPutInt(long ptr, int v) {}
    public static void memPutShort(long ptr, short v) {}
    public static void memPutAddress(long ptr, long addr) {}
}
""",
    "org/lwjgl/vulkan/VkCommandBuffer.java": """
package org.lwjgl.vulkan;
public class VkCommandBuffer {}
""",
    "org/lwjgl/vulkan/VkDescriptorImageInfo.java": """
package org.lwjgl.vulkan;
import org.lwjgl.system.MemoryStack;
import org.lwjgl.system.Struct;
import org.lwjgl.system.StructBuffer;
public class VkDescriptorImageInfo extends Struct {
    public static final int SIZEOF;
    static { SIZEOF = 0; }
    public static Buffer calloc(int cap, MemoryStack stack) { return null; }
    public static void nimageView(long addr, long v) {}
    public static void nsampler(long addr, long v) {}
    public static void nimageLayout(long addr, int v) {}
    public static class Buffer extends StructBuffer<VkDescriptorImageInfo> {}
}
""",
    "org/lwjgl/vulkan/VkDescriptorBufferInfo.java": """
package org.lwjgl.vulkan;
import org.lwjgl.system.MemoryStack;
import org.lwjgl.system.Struct;
import org.lwjgl.system.StructBuffer;
public class VkDescriptorBufferInfo extends Struct {
    public static final int SIZEOF;
    static { SIZEOF = 0; }
    public static Buffer calloc(int cap, MemoryStack stack) { return null; }
    public static void nbuffer(long addr, long v) {}
    public static void noffset(long addr, long v) {}
    public static void nrange(long addr, long v) {}
    public static class Buffer extends StructBuffer<VkDescriptorBufferInfo> {}
}
""",
    "org/lwjgl/vulkan/VkWriteDescriptorSet.java": """
package org.lwjgl.vulkan;
import java.nio.LongBuffer;
import org.lwjgl.system.MemoryStack;
import org.lwjgl.system.Struct;
import org.lwjgl.system.StructBuffer;
public class VkWriteDescriptorSet extends Struct {
    public static final int PIMAGEINFO;
    public static final int PBUFFERINFO;
    static { PIMAGEINFO = 0; PBUFFERINFO = 0; }
    public static Buffer calloc(int cap, MemoryStack stack) { return null; }
    public VkWriteDescriptorSet sType$Default() { return this; }
    public VkWriteDescriptorSet dstBinding(int v) { return this; }
    public VkWriteDescriptorSet dstArrayElement(int v) { return this; }
    public VkWriteDescriptorSet descriptorCount(int v) { return this; }
    public VkWriteDescriptorSet descriptorType(int v) { return this; }
    public VkWriteDescriptorSet pTexelBufferView(LongBuffer b) { return this; }
    public static class Buffer extends StructBuffer<VkWriteDescriptorSet> {}
}
""",
    "com/mojang/renderpearl/api/buffers/GpuBuffer.java": """
package com.mojang.renderpearl.api.buffers;
public interface GpuBuffer {
    GpuBufferSlice slice();
}
""",
    "com/mojang/renderpearl/api/buffers/GpuBufferSlice.java": """
package com.mojang.renderpearl.api.buffers;
public class GpuBufferSlice {
    public GpuBuffer buffer() { return null; }
    public long offset() { return 0; }
    public long length() { return 0; }
}
""",
    "com/mojang/renderpearl/api/pipeline/IndexType.java": """
package com.mojang.renderpearl.api.pipeline;
public enum IndexType {}
""",
    "com/mojang/renderpearl/api/textures/GpuTextureView.java": """
package com.mojang.renderpearl.api.textures;
public interface GpuTextureView {
    int getWidth(int mip);
    int getHeight(int mip);
}
""",
    "com/mojang/renderpearl/backend/vulkan/VulkanGpuBuffer.java": """
package com.mojang.renderpearl.backend.vulkan;
import com.mojang.renderpearl.api.buffers.GpuBuffer;
public abstract class VulkanGpuBuffer implements GpuBuffer {
    public long vkBuffer() { return 0; }
}
""",
    "net/irisshaders/iris/vertices/views/TriView.java": """
package net.irisshaders.iris.vertices.views;
public interface TriView {}
""",
    "net/irisshaders/iris/vertices/views/QuadView.java": """
package net.irisshaders.iris.vertices.views;
public interface QuadView extends TriView {}
""",
    "net/irisshaders/iris/vertices/BufferBuilderPolygonView.java": """
package net.irisshaders.iris.vertices;
import net.irisshaders.iris.vertices.views.QuadView;
public class BufferBuilderPolygonView implements QuadView {
    public void setup(long ptr, long[] offsets, int posOff, int uvOff) {}
}
""",
    "net/irisshaders/iris/vertices/NormI8.java": """
package net.irisshaders.iris.vertices;
public class NormI8 {
    public static int pack(float x, float y, float z, float w) { return 0; }
    public static float unpackX(int v) { return 0; }
    public static float unpackY(int v) { return 0; }
    public static float unpackZ(int v) { return 0; }
}
""",
    "net/irisshaders/iris/vertices/NormalHelper.java": """
package net.irisshaders.iris.vertices;
import net.irisshaders.iris.vertices.views.TriView;
import org.joml.Vector3f;
public class NormalHelper {
    public static void computeFaceNormalManual(Vector3f n, float x0, float y0, float z0, float x1, float y1, float z1, float x2, float y2, float z2, float x3, float y3, float z3) {}
    public static int computeTangentSmooth(float nx, float ny, float nz, TriView tri) { return 0; }
}
""",
    "net/irisshaders/iris/vertices/ImmediateState.java": """
package net.irisshaders.iris.vertices;
public class ImmediateState {
    public static boolean temporarilyIgnorePass;
}
""",
    "net/irisshaders/iris/uniforms/CapturedRenderingState.java": """
package net.irisshaders.iris.uniforms;
public class CapturedRenderingState {
    public static final CapturedRenderingState INSTANCE = null;
    public int getCurrentRenderedEntity() { return 0; }
    public int getCurrentRenderedBlockEntity() { return 0; }
    public int getCurrentRenderedItem() { return 0; }
}
""",
    "net/irisshaders/iris/pipeline/transform/ShaderResourceLayout.java": """
package net.irisshaders.iris.pipeline.transform;
import java.util.Map;
public class ShaderResourceLayout {
    public Map<String, Uniform> uniforms() { return null; }
    public static class Uniform {
        public int offset() { return 0; }
    }
    public static class Descriptor {
        public int binding() { return 0; }
        public String name() { return null; }
    }
}
""",
    "net/irisshaders/iris/uniforms/buffer/UniformValues.java": """
package net.irisshaders.iris.uniforms.buffer;
import java.nio.ByteBuffer;
import net.irisshaders.iris.pipeline.transform.ShaderResourceLayout;
public class UniformValues {
    public ShaderResourceLayout getLayout() { return null; }
    public ByteBuffer data() { return null; }
    public void set3f(String name, float x, float y, float z) {}
    public void set1i(String name, int v) {}
}
""",
    "net/irisshaders/iris/uniforms/buffer/DrawUniforms.java": """
package net.irisshaders.iris.uniforms.buffer;
import com.mojang.renderpearl.api.buffers.GpuBufferSlice;
import java.util.List;
import java.util.Map;
public class DrawUniforms extends UniformValues {
    public Map<String, List<GpuBufferSlice>> uniformBuffers() { return null; }
}
""",
    "net/irisshaders/iris/uniforms/CommonUniforms.java": """
package net.irisshaders.iris.uniforms;
import net.irisshaders.iris.uniforms.buffer.DrawUniforms;
public class CommonUniforms {
    public static void writeDrawUniforms(DrawUniforms u) {}
}
""",
    "net/irisshaders/iris/backend/FramebufferDescription.java": """
package net.irisshaders.iris.backend;
public class FramebufferDescription {}
""",
    "net/irisshaders/iris/backend/GraphicsPipeline.java": """
package net.irisshaders.iris.backend;
public interface GraphicsPipeline {
    FramebufferDescription framebuffer();
}
""",
    "net/irisshaders/iris/backend/IrisRenderPass.java": """
package net.irisshaders.iris.backend;
import com.mojang.renderpearl.api.buffers.GpuBuffer;
import com.mojang.renderpearl.api.buffers.GpuBufferSlice;
import com.mojang.renderpearl.api.pipeline.IndexType;
public interface IrisRenderPass extends AutoCloseable {
    void setVertexBuffer(int slot, GpuBufferSlice slice);
    void setIndexBuffer(GpuBuffer buf, IndexType type);
    void bindPipeline(GraphicsPipeline p);
    void drawIndexed(int count, int inst, int firstIdx, int baseVtx, int firstInst);
    @Override void close();
}
""",
    "net/irisshaders/iris/backend/RenderBackend.java": """
package net.irisshaders.iris.backend;
import com.mojang.renderpearl.api.textures.GpuTextureView;
import java.util.List;
import org.joml.Vector2i;
public interface RenderBackend {
    IrisRenderPass createRenderPass(String name, FramebufferDescription fb, List<GpuTextureView> colors, GpuTextureView depth, Vector2i size);
}
""",
    "net/irisshaders/iris/Iris.java": """
package net.irisshaders.iris;
import net.irisshaders.iris.backend.RenderBackend;
public class Iris {
    public static RenderBackend getRenderBackend() { return null; }
}
""",
    "net/irisshaders/iris/targets/RenderFramebuffer.java": """
package net.irisshaders.iris.targets;
import com.mojang.renderpearl.api.textures.GpuTextureView;
import java.util.List;
public class RenderFramebuffer {
    public List<GpuTextureView> getColorViews() { return null; }
    public GpuTextureView getDepthView() { return null; }
}
""",
    "net/irisshaders/iris/compat/dh/IrisDhProgram.java": """
package net.irisshaders.iris.compat.dh;
import com.mojang.renderpearl.api.buffers.GpuBuffer;
import com.mojang.renderpearl.api.pipeline.IndexType;
public class IrisDhProgram {
    public static final class Draw {
        public GpuBuffer vertices() { return null; }
        public GpuBuffer indices() { return null; }
        public IndexType indexType() { return null; }
        public int count() { return 0; }
        public float offsetX() { return 0; }
        public float offsetY() { return 0; }
        public float offsetZ() { return 0; }
        public int skyLight() { return 0; }
        public int blockLight() { return 0; }
    }
}
""",
    "net/irisshaders/iris/samplers/SamplerHeapLayout.java": """
package net.irisshaders.iris.samplers;
public class SamplerHeapLayout {
    public boolean isDraw(Slot s) { return false; }
    public static class Type {
        public int binding() { return 0; }
    }
    public static class Slot {
        public Type type() { return null; }
    }
}
""",
    "net/irisshaders/iris/samplers/SamplerBindingPlan.java": """
package net.irisshaders.iris.samplers;
public class SamplerBindingPlan {
    public static class DescriptorIndices {}
}
""",
    "net/irisshaders/iris/gl/sampler/SamplerHolder.java": """
package net.irisshaders.iris.gl.sampler;
import net.irisshaders.iris.samplers.SamplerHeapLayout;
public class SamplerHolder {
    public static class TextureBinding {
        public Resolved resolve(SamplerHeapLayout.Type t) { return null; }
        public static class Resolved {}
    }
}
""",
    "net/irisshaders/iris/samplers/PackSamplers.java": """
package net.irisshaders.iris.samplers;
public class PackSamplers {
    public SamplerHeapLayout.Slot getSlot(Reference r) { return null; }
    public static class Reference {
        public SamplerHeapLayout.Type type() { return null; }
    }
}
""",
    "net/irisshaders/iris/samplers/ProgramSamplers.java": """
package net.irisshaders.iris.samplers;
import java.util.Map;
import java.util.function.LongSupplier;
import net.irisshaders.iris.gl.sampler.SamplerHolder;
public class ProgramSamplers {
    public Map<String, SamplerBinding> getSamplers() { return null; }
    public static class SamplerBinding {
        public PackSamplers.Reference reference() { return null; }
        public SamplerHolder.TextureBinding texture() { return null; }
        public LongSupplier texelBuffer() { return null; }
    }
}
""",
    "net/irisshaders/iris/vulkan/VulkanSamplerHeap.java": """
package net.irisshaders.iris.vulkan;
import net.irisshaders.iris.samplers.SamplerBindingPlan;
import org.lwjgl.vulkan.VkCommandBuffer;
public class VulkanSamplerHeap {
    public interface Entry {}
    public static final class ImageSampler implements Entry {
        public long imageView() { return 0; }
        public long sampler() { return 0; }
        public int imageLayout() { return 0; }
    }
    public static final class TexelBuffer implements Entry {
        public TexelBuffer(long bv) {}
        public long bufferView() { return 0; }
    }
    public void update(SamplerBindingPlan.DescriptorIndices idx, ImageSampler img) {}
    public void updateStorageImages(int[] imgs) {}
    public void bind(VkCommandBuffer cmd, int bindPoint) {}
}
""",
    "net/irisshaders/iris/vulkan/VulkanPackResources.java": """
package net.irisshaders.iris.vulkan;
import java.util.Map;
import net.irisshaders.iris.gl.sampler.SamplerHolder;
import net.irisshaders.iris.samplers.PackSamplers;
import net.irisshaders.iris.samplers.SamplerBindingPlan;
import net.irisshaders.iris.samplers.SamplerHeapLayout;
public class VulkanPackResources {
    public VulkanSamplerHeap getSamplerHeap() { return null; }
    public SamplerHeapLayout getLayout() { return null; }
    public PackSamplers oalgo$pack() { return null; }
    public Map<SamplerHeapLayout.Slot, SamplerBindingPlan.DescriptorIndices> oalgo$descriptors() { return null; }
    public VulkanSamplerHeap.ImageSampler oalgo$resolveImage(SamplerHolder.TextureBinding.Resolved r) { return null; }
}
""",
    "net/irisshaders/iris/vulkan/VulkanCommandBridge.java": """
package net.irisshaders.iris.vulkan;
import org.lwjgl.system.MemoryStack;
import org.lwjgl.vulkan.VkCommandBuffer;
import org.lwjgl.vulkan.VkWriteDescriptorSet;
public class VulkanCommandBridge {
    public static void bindDrawDescriptors(VkCommandBuffer cmd, int bindPoint, long pipeLayout, long drawLayout, VkWriteDescriptorSet.Buffer writes, MemoryStack stack) {}
}
""",
    "net/irisshaders/iris/vulkan/VulkanShaderBindings.java": """
package net.irisshaders.iris.vulkan;
import java.util.List;
import net.irisshaders.iris.pipeline.transform.ShaderResourceLayout;
import net.irisshaders.iris.samplers.ProgramSamplers;
import net.irisshaders.iris.samplers.SamplerBindingPlan;
import net.irisshaders.iris.samplers.SamplerHeapLayout;
public class VulkanShaderBindings {
    public transient VulkanSamplerHeap oalgo$cachedHeap;
    public transient ProgramSamplers.SamplerBinding[] oalgo$allBindings;
    public transient SamplerHeapLayout.Slot[] oalgo$allSlots;
    public transient SamplerBindingPlan.DescriptorIndices[] oalgo$allDesc;
    public transient int[] oalgo$allDrawIdx;
    public transient SamplerHeapLayout.Slot[] oalgo$drawSlotsArr;
    public transient int[] oalgo$drawSlotBindings;
    public transient int[] oalgo$drawSlotArrayElems;
    public transient ShaderResourceLayout.Descriptor[] oalgo$drawResArr;
    public transient int[] oalgo$drawResTypes;
    public transient VulkanSamplerHeap.Entry[] oalgo$drawEntries;
    public static int descriptorType(ShaderResourceLayout.Descriptor d) { return 0; }
}
""",
    "com/mojang/renderpearl/frontend/FrontendRenderPipeline.java": """
package com.mojang.renderpearl.frontend;
public class FrontendRenderPipeline {
    public String name() { return null; }
}
""",
    "it/unimi/dsi/fastutil/objects/ObjectIterator.java": """
package it.unimi.dsi.fastutil.objects;
import java.util.Iterator;
public interface ObjectIterator<K> extends Iterator<K> {}
""",
    "it/unimi/dsi/fastutil/objects/ObjectSet.java": """
package it.unimi.dsi.fastutil.objects;
import java.util.Set;
public interface ObjectSet<K> extends Set<K> {
    @Override ObjectIterator<K> iterator();
}
""",
    "it/unimi/dsi/fastutil/objects/Reference2ReferenceMap.java": """
package it.unimi.dsi.fastutil.objects;
import java.util.Map;
public interface Reference2ReferenceMap<K, V> extends Map<K, V> {
    interface Entry<K, V> extends Map.Entry<K, V> {}
    ObjectSet<Entry<K, V>> reference2ReferenceEntrySet();
}
""",
    "net/caffeinemc/mods/sodium/client/world/LevelSlice.java": """
package net.caffeinemc.mods.sodium.client.world;
public class LevelSlice {}
""",
    "net/caffeinemc/mods/sodium/client/model/quad/ModelQuadView.java": """
package net.caffeinemc.mods.sodium.client.model.quad;
public interface ModelQuadView {
    int sodium$getTintIndex();
}
""",
    "net/caffeinemc/mods/sodium/client/model/color/ColorProvider.java": """
package net.caffeinemc.mods.sodium.client.model.color;
import net.caffeinemc.mods.sodium.client.model.quad.ModelQuadView;
import net.caffeinemc.mods.sodium.client.world.LevelSlice;
import net.minecraft.core.BlockPos;
public interface ColorProvider<T> {
    void getColors(LevelSlice slice, BlockPos pos, BlockPos.MutableBlockPos scratchPos,
                   T state, ModelQuadView quad, int[] output, boolean blend);
}
""",
    "net/caffeinemc/mods/sodium/client/model/color/interop/BlockColorsExtension.java": """
package net.caffeinemc.mods.sodium.client.model.color.interop;
import it.unimi.dsi.fastutil.objects.Reference2ReferenceMap;
import net.minecraft.client.color.block.BlockColors;
import net.minecraft.client.color.block.BlockTintSource;
import net.minecraft.world.level.block.Block;
public interface BlockColorsExtension {
    static Reference2ReferenceMap<Block, BlockTintSource[]> getProviders(BlockColors bc) { return null; }
}
""",
    "net/caffeinemc/mods/sodium/client/model/color/DefaultColorProviders.java": """
package net.caffeinemc.mods.sodium.client.model.color;
import net.minecraft.client.color.block.BlockTintSource;
import net.minecraft.world.level.block.state.BlockState;
public class DefaultColorProviders {
    public static ColorProvider<BlockState> adapt(BlockTintSource src) { return null; }
    public static class GrassColorProvider {
        public static final ColorProvider<BlockState> BLOCKS = null;
    }
    public static class FoliageColorProvider {
        public static final ColorProvider<BlockState> BLOCKS = null;
    }
}
""",
    "org/violetmoon/zetaimplforge/mixin/mixins/client/AccessorBlockColors.java": """
package org.violetmoon.zetaimplforge.mixin.mixins.client;
import java.util.List;
import java.util.Map;
import net.minecraft.client.color.block.BlockTintSource;
import net.minecraft.world.level.block.Block;
public interface AccessorBlockColors {
    Map<Block, List<BlockTintSource>> zeta$getBlockColors();
}
""",
    "net/irisshaders/iris/targets/WorldRenderTargets.java": """
package net.irisshaders.iris.targets;
public class WorldRenderTargets {
    public enum Phase { SHADOW, OPAQUE, TRANSLUCENT }
}
""",
    "net/irisshaders/iris/pipeline/WorldRenderPass.java": """
package net.irisshaders.iris.pipeline;
import net.irisshaders.iris.targets.WorldRenderTargets;
public class WorldRenderPass {
    public WorldRenderTargets.Phase getPhase() { return null; }
}
""",
}

# Real helper classes compiled by javac 25 and packaged into target JARs.
HELPER_SOURCES: dict[str, str] = {
    "org/violetmoon/quark/content/client/module/OalgoGreenerGrassGuard.java": r"""
package org.violetmoon.quark.content.client.module;

import java.util.List;
import java.util.Map;
import net.minecraft.client.color.block.BlockColors;
import net.minecraft.client.color.block.BlockTintSource;
import net.minecraft.world.level.block.Block;
import org.violetmoon.zetaimplforge.mixin.mixins.client.AccessorBlockColors;

public final class OalgoGreenerGrassGuard {
    private OalgoGreenerGrassGuard() {}

    public static boolean hasSingleTintSource(BlockColors colors, Block block) {
        if (colors instanceof AccessorBlockColors accessor) {
            Map<Block, List<BlockTintSource>> map = accessor.zeta$getBlockColors();
            if (map != null) {
                List<BlockTintSource> list = map.get(block);
                return list == null || list.size() <= 1;
            }
        }
        return true;
    }
}
""",
    "net/caffeinemc/mods/sodium/client/model/color/OalgoQuarkMatrixColorProvider.java": r"""
package net.caffeinemc.mods.sodium.client.model.color;

import it.unimi.dsi.fastutil.objects.Reference2ReferenceMap;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.function.BooleanSupplier;
import net.caffeinemc.mods.sodium.client.model.color.interop.BlockColorsExtension;
import net.caffeinemc.mods.sodium.client.model.quad.ModelQuadView;
import net.caffeinemc.mods.sodium.client.world.LevelSlice;
import net.minecraft.client.color.block.BlockColors;
import net.minecraft.client.color.block.BlockTintSource;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;

public final class OalgoQuarkMatrixColorProvider implements ColorProvider<BlockState> {
    private static final String QUARK_WRAPPER =
            "org.violetmoon.quark.content.client.module.GreenerGrassModule$Client$1";

    private static volatile boolean reflectionReady;
    private static volatile boolean reflectionFailed;
    private static Field fOrigColor;
    private static Field fCondition;
    private static Field fThis0;
    private static Field fColorMatrix;
    private static MethodHandle mhIsEnabled;
    private static MethodHandle mhConvolve;

    private final ColorProvider<BlockState> delegate;
    private final boolean checkTintIndexZero;
    private final Object moduleClient;
    private final BooleanSupplier condition;

    private OalgoQuarkMatrixColorProvider(
            ColorProvider<BlockState> delegate,
            boolean checkTintIndexZero,
            Object moduleClient,
            BooleanSupplier condition) {
        this.delegate = delegate;
        this.checkTintIndexZero = checkTintIndexZero;
        this.moduleClient = moduleClient;
        this.condition = condition;
    }

    private static boolean ensureReflection(Class<?> wrapperCls) {
        if (reflectionReady) return true;
        if (reflectionFailed) return false;
        synchronized (OalgoQuarkMatrixColorProvider.class) {
            if (reflectionReady) return true;
            if (reflectionFailed) return false;
            try {
                Field orig = wrapperCls.getDeclaredField("val$color");
                orig.setAccessible(true);
                Field cond = wrapperCls.getDeclaredField("val$condition");
                cond.setAccessible(true);
                Field self = wrapperCls.getDeclaredField("this$0");
                self.setAccessible(true);

                Class<?> clientCls = self.getType();
                Class<?> moduleCls = clientCls.getSuperclass();
                Field matrixField = moduleCls.getField("colorMatrix");
                matrixField.setAccessible(true);

                Method isEnabledM = clientCls.getMethod("isEnabled");
                isEnabledM.setAccessible(true);
                MethodHandles.Lookup lookup = MethodHandles.lookup();
                MethodHandle isEn = lookup.unreflect(isEnabledM)
                        .asType(MethodType.methodType(boolean.class, Object.class));

                Class<?> matrixCls = matrixField.getType();
                Method convolveM = matrixCls.getMethod("convolve", int.class);
                convolveM.setAccessible(true);
                MethodHandle conv = lookup.unreflect(convolveM)
                        .asType(MethodType.methodType(int.class, Object.class, int.class));

                fOrigColor = orig;
                fCondition = cond;
                fThis0 = self;
                fColorMatrix = matrixField;
                mhIsEnabled = isEn;
                mhConvolve = conv;
                reflectionReady = true;
                return true;
            } catch (Throwable t) {
                reflectionFailed = true;
                return false;
            }
        }
    }

    private static boolean isVanillaGrass(Block b) {
        return b == Blocks.GRASS_BLOCK
                || b == Blocks.FERN
                || b == Blocks.SHORT_GRASS
                || b == Blocks.POTTED_FERN
                || b == Blocks.PINK_PETALS
                || b == Blocks.SUGAR_CANE
                || b == Blocks.LARGE_FERN
                || b == Blocks.TALL_GRASS;
    }

    private static boolean isVanillaFoliage(Block b) {
        return b == Blocks.OAK_LEAVES
                || b == Blocks.JUNGLE_LEAVES
                || b == Blocks.ACACIA_LEAVES
                || b == Blocks.DARK_OAK_LEAVES
                || b == Blocks.VINE
                || b == Blocks.MANGROVE_LEAVES;
    }

    public static void rewriteRegistry(
            BlockColors blockColors,
            Reference2ReferenceMap<Block, ColorProvider<BlockState>> blocks) {
        if (blockColors == null || blocks == null || reflectionFailed) {
            return;
        }
        Reference2ReferenceMap<Block, BlockTintSource[]> providers =
                BlockColorsExtension.getProviders(blockColors);
        if (providers == null) {
            return;
        }
        for (Reference2ReferenceMap.Entry<Block, BlockTintSource[]> entry :
                providers.reference2ReferenceEntrySet()) {
            BlockTintSource[] srcs = entry.getValue();
            if (srcs == null || srcs.length != 1) continue;
            BlockTintSource src = srcs[0];
            if (src == null || !QUARK_WRAPPER.equals(src.getClass().getName())) continue;
            if (!ensureReflection(src.getClass())) return;

            try {
                BlockTintSource orig = (BlockTintSource) fOrigColor.get(src);
                BooleanSupplier cond = (BooleanSupplier) fCondition.get(src);
                Object client = fThis0.get(src);
                if (orig == null || cond == null || client == null) continue;

                Block block = entry.getKey();
                ColorProvider<BlockState> base;
                boolean checkTintZero;
                boolean isVanilla = orig.getClass().getName().startsWith("net.minecraft.");
                if (isVanilla && isVanillaGrass(block)) {
                    base = DefaultColorProviders.GrassColorProvider.BLOCKS;
                    checkTintZero = false;
                } else if (isVanilla && isVanillaFoliage(block)) {
                    base = DefaultColorProviders.FoliageColorProvider.BLOCKS;
                    checkTintZero = false;
                } else {
                    base = DefaultColorProviders.adapt(orig);
                    checkTintZero = true;
                }
                blocks.put(block, new OalgoQuarkMatrixColorProvider(base, checkTintZero, client, cond));
            } catch (Throwable ignored) {
                // Keep original VanillaAdapter entry if any field read fails.
            }
        }
    }

    @Override
    public void getColors(
            LevelSlice slice,
            BlockPos pos,
            BlockPos.MutableBlockPos scratchPos,
            BlockState state,
            ModelQuadView quad,
            int[] output,
            boolean blend) {
        this.delegate.getColors(slice, pos, scratchPos, state, quad, output, blend);
        if (this.checkTintIndexZero && quad.sodium$getTintIndex() != 0) {
            return;
        }
        try {
            if (!((boolean) mhIsEnabled.invokeExact(this.moduleClient))
                    || !this.condition.getAsBoolean()) {
                return;
            }
            Object matrix = fColorMatrix.get(null);
            if (matrix == null) {
                return;
            }
            if (blend) {
                int raw0 = output[0];
                int conv0 = (int) mhConvolve.invokeExact(matrix, raw0);
                output[0] = conv0;
                int prevRaw = raw0;
                int prevConv = conv0;
                for (int i = 1; i < 4; i++) {
                    int raw = output[i];
                    if (raw == prevRaw) {
                        output[i] = prevConv;
                    } else {
                        prevRaw = raw;
                        prevConv = (int) mhConvolve.invokeExact(matrix, raw);
                        output[i] = prevConv;
                    }
                }
            } else {
                int conv = (int) mhConvolve.invokeExact(matrix, output[0]);
                output[0] = conv;
                output[1] = conv;
                output[2] = conv;
                output[3] = conv;
            }
        } catch (Throwable ignored) {
            // Preserve un-convolved base color on unexpected reflection failure.
        }
    }
}
""",
    "net/irisshaders/iris/pipeline/OalgoIrisRenderHelpers.java": r"""
package net.irisshaders.iris.pipeline;

import com.mojang.renderpearl.api.textures.GpuTextureView;
import com.mojang.renderpearl.frontend.FrontendRenderPipeline;
import java.nio.ByteBuffer;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import net.irisshaders.iris.Iris;
import net.irisshaders.iris.backend.GraphicsPipeline;
import net.irisshaders.iris.backend.IrisRenderPass;
import net.irisshaders.iris.backend.RenderBackend;
import net.irisshaders.iris.compat.dh.IrisDhProgram;
import net.irisshaders.iris.pipeline.transform.ShaderResourceLayout;
import net.irisshaders.iris.targets.RenderFramebuffer;
import net.irisshaders.iris.targets.WorldRenderTargets;
import net.irisshaders.iris.uniforms.CapturedRenderingState;
import net.irisshaders.iris.uniforms.CommonUniforms;
import net.irisshaders.iris.uniforms.buffer.DrawUniforms;
import net.irisshaders.iris.vertices.BufferBuilderPolygonView;
import net.irisshaders.iris.vertices.ImmediateState;
import net.irisshaders.iris.vertices.NormI8;
import net.irisshaders.iris.vertices.NormalHelper;
import net.minecraft.client.Camera;
import net.minecraft.client.DeltaTracker;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Options;
import net.minecraft.client.gui.components.debug.DebugScreenEntryList;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.AbstractClientPlayer;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.renderer.LevelRenderer;
import net.minecraft.client.renderer.culling.Frustum;
import net.minecraft.client.renderer.entity.EntityRenderDispatcher;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.client.renderer.state.level.LevelRenderState;
import net.minecraft.core.BlockPos;
import net.minecraft.world.TickRateManager;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.phys.Vec3;
import org.joml.Vector2i;
import org.joml.Vector3f;
import org.lwjgl.system.MemoryUtil;

public final class OalgoIrisRenderHelpers {
    private static final EnumMap<WorldRenderTargets.Phase, Set<String>> UNMAPPED_BY_PHASE =
            new EnumMap<>(WorldRenderTargets.Phase.class);

    static {
        for (WorldRenderTargets.Phase p : WorldRenderTargets.Phase.values()) {
            UNMAPPED_BY_PHASE.put(p, ConcurrentHashMap.newKeySet());
        }
    }

    private OalgoIrisRenderHelpers() {}

    public static boolean shouldLogUnmapped(WorldRenderPass pass, FrontendRenderPipeline pipeline) {
        WorldRenderTargets.Phase phase = pass.getPhase();
        String name = pipeline.name();
        if (phase == WorldRenderTargets.Phase.SHADOW
                && "minecraft:pipeline/entity_shadow".equals(name)) {
            return false;
        }
        if (name != null && name.contains("end_sea_layers")) {
            return false;
        }
        if (phase == null || name == null) {
            return false;
        }
        Set<String> seen = UNMAPPED_BY_PHASE.get(phase);
        return seen != null && seen.add(name);
    }

    public static boolean isDebugOverlayVisible() {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return false;
        }
        DebugScreenEntryList list = mc.debugEntries;
        return list != null && list.isOverlayVisible();
    }

    public static void writeEntityIds(long addr) {
        CapturedRenderingState crs = CapturedRenderingState.INSTANCE;
        MemoryUtil.memPutShort(addr, (short) crs.getCurrentRenderedEntity());
        MemoryUtil.memPutShort(addr + 2L, (short) crs.getCurrentRenderedBlockEntity());
        MemoryUtil.memPutShort(addr + 4L, (short) crs.getCurrentRenderedItem());
        MemoryUtil.memPutShort(addr + 6L, (short) 0);
    }

    private static float rsqrt(float x) {
        return x == 0.0f ? 1.0f : (float) (1.0 / Math.sqrt(x));
    }

    public static void fillExtendedDataFast(
            long ptr,
            long[] offsets,
            int count,
            int posOff,
            int uvOff,
            int normOff,
            int midTexOff,
            int tanOff,
            boolean isLevel,
            Vector3f normal,
            BufferBuilderPolygonView polygon) {
        if (count == 4) {
            long p0 = ptr + offsets[0];
            long p1 = ptr + offsets[1];
            long p2 = ptr + offsets[2];
            long p3 = ptr + offsets[3];

            long pos0 = p0 + posOff;
            long pos1 = p1 + posOff;
            long pos2 = p2 + posOff;
            long pos3 = p3 + posOff;
            float x0 = MemoryUtil.memGetFloat(pos0);
            float y0 = MemoryUtil.memGetFloat(pos0 + 4L);
            float z0 = MemoryUtil.memGetFloat(pos0 + 8L);
            float x1 = MemoryUtil.memGetFloat(pos1);
            float y1 = MemoryUtil.memGetFloat(pos1 + 4L);
            float z1 = MemoryUtil.memGetFloat(pos1 + 8L);
            float x2 = MemoryUtil.memGetFloat(pos2);
            float y2 = MemoryUtil.memGetFloat(pos2 + 4L);
            float z2 = MemoryUtil.memGetFloat(pos2 + 8L);
            float x3 = MemoryUtil.memGetFloat(pos3);
            float y3 = MemoryUtil.memGetFloat(pos3 + 4L);
            float z3 = MemoryUtil.memGetFloat(pos3 + 8L);

            long uv0 = p0 + uvOff;
            long uv1 = p1 + uvOff;
            long uv2 = p2 + uvOff;
            long uv3 = p3 + uvOff;
            float u0 = MemoryUtil.memGetFloat(uv0);
            float v0 = MemoryUtil.memGetFloat(uv0 + 4L);
            float u1 = MemoryUtil.memGetFloat(uv1);
            float v1 = MemoryUtil.memGetFloat(uv1 + 4L);
            float u2 = MemoryUtil.memGetFloat(uv2);
            float v2 = MemoryUtil.memGetFloat(uv2 + 4L);
            float u3 = MemoryUtil.memGetFloat(uv3);
            float v3 = MemoryUtil.memGetFloat(uv3 + 4L);

            float midU = (((u0 + u1) + u2) + u3) / 4.0f;
            float midV = (((v0 + v1) + v2) + v3) / 4.0f;

            NormalHelper.computeFaceNormalManual(normal, x0, y0, z0, x1, y1, z1, x2, y2, z2, x3, y3, z3);
            float nx = normal.x;
            float ny = normal.y;
            float nz = normal.z;

            // Exact parity with NormalHelper.computeTangent(nx, ny, nz, triView)
            float e1x = x1 - x0;
            float e1y = y1 - y0;
            float e1z = z1 - z0;
            float e2x = x2 - x0;
            float e2y = y2 - y0;
            float e2z = z2 - z0;
            float du1 = u1 - u0;
            float dv1 = v1 - v0;
            float du2 = u2 - u0;
            float dv2 = v2 - v0;
            float det = du1 * dv2 - du2 * dv1;
            float inv = det == 0.0 ? 1.0f : 1.0f / det;

            float tx = inv * (dv2 * e1x - dv1 * e2x);
            float ty = inv * (dv2 * e1y - dv1 * e2y);
            float tz = inv * (dv2 * e1z - dv1 * e2z);
            float tLen = rsqrt(tx * tx + ty * ty + tz * tz);
            tx *= tLen;
            ty *= tLen;
            tz *= tLen;

            float bx = inv * (-du2 * e1x + du1 * e2x);
            float by = inv * (-du2 * e1y + du1 * e2y);
            float bz = inv * (-du2 * e1z + du1 * e2z);
            float bLen = rsqrt(bx * bx + by * by + bz * bz);
            bx *= bLen;
            by *= bLen;
            bz *= bLen;

            float cx = ty * nz - tz * ny;
            float cy = tz * nx - tx * nz;
            float cz = tx * ny - ty * nx;
            float w = (bx * cx + by * cy + bz * cz) < 0.0f ? -1.0f : 1.0f;
            int tangent = NormI8.pack(tx, ty, tz, w);

            MemoryUtil.memPutFloat(p0 + midTexOff, midU);
            MemoryUtil.memPutFloat(p0 + midTexOff + 4L, midV);
            MemoryUtil.memPutInt(p0 + tanOff, tangent);
            MemoryUtil.memPutFloat(p1 + midTexOff, midU);
            MemoryUtil.memPutFloat(p1 + midTexOff + 4L, midV);
            MemoryUtil.memPutInt(p1 + tanOff, tangent);
            MemoryUtil.memPutFloat(p2 + midTexOff, midU);
            MemoryUtil.memPutFloat(p2 + midTexOff + 4L, midV);
            MemoryUtil.memPutInt(p2 + tanOff, tangent);
            MemoryUtil.memPutFloat(p3 + midTexOff, midU);
            MemoryUtil.memPutFloat(p3 + midTexOff + 4L, midV);
            MemoryUtil.memPutInt(p3 + tanOff, tangent);
            if (isLevel) {
                int packedNormal = NormI8.pack(nx, ny, nz, 0.0f);
                MemoryUtil.memPutInt(p0 + normOff, packedNormal);
                MemoryUtil.memPutInt(p1 + normOff, packedNormal);
                MemoryUtil.memPutInt(p2 + normOff, packedNormal);
                MemoryUtil.memPutInt(p3 + normOff, packedNormal);
            }
            return;
        }

        polygon.setup(ptr, offsets, posOff, uvOff);
        float midU = 0.0f;
        float midV = 0.0f;
        for (int i = 0; i < count; i++) {
            long uv = ptr + offsets[i] + uvOff;
            midU += MemoryUtil.memGetFloat(uv);
            midV += MemoryUtil.memGetFloat(uv + 4L);
        }
        midU /= count;
        midV /= count;
        for (int i = 0; i < count; i++) {
            long vPtr = ptr + offsets[i];
            int pn = MemoryUtil.memGetInt(vPtr + normOff);
            int tangent = NormalHelper.computeTangentSmooth(
                    NormI8.unpackX(pn), NormI8.unpackY(pn), NormI8.unpackZ(pn), polygon);
            MemoryUtil.memPutFloat(vPtr + midTexOff, midU);
            MemoryUtil.memPutFloat(vPtr + midTexOff + 4L, midV);
            MemoryUtil.memPutInt(vPtr + tanOff, tangent);
        }
    }

    public static void drawBatchFast(
            List<IrisDhProgram.Draw> draws,
            String name,
            DrawUniforms uniforms,
            RenderFramebuffer framebuffer,
            GraphicsPipeline pipeline,
            Vector2i passSize,
            int[] dhOffs) {
        if (draws.isEmpty()) {
            return;
        }
        if (dhOffs[0] == -2) {
            ShaderResourceLayout layout = uniforms.getLayout();
            if (layout != null) {
                Map<String, ShaderResourceLayout.Uniform> map = layout.uniforms();
                ShaderResourceLayout.Uniform m = map.get("modelOffset");
                ShaderResourceLayout.Uniform s = map.get("uSkyLight");
                ShaderResourceLayout.Uniform b = map.get("uBlockLight");
                dhOffs[0] = m != null ? m.offset() : -1;
                dhOffs[1] = s != null ? s.offset() : -1;
                dhOffs[2] = b != null ? b.offset() : -1;
            } else {
                dhOffs[0] = -1;
                dhOffs[1] = -1;
                dhOffs[2] = -1;
            }
        }
        int offM = dhOffs[0];
        int offS = dhOffs[1];
        int offB = dhOffs[2];
        CommonUniforms.writeDrawUniforms(uniforms);
        RenderBackend backend = Iris.getRenderBackend();
        List<GpuTextureView> colorViews = framebuffer.getColorViews();
        GpuTextureView depthView = framebuffer.getDepthView();
        boolean prevIgnore = ImmediateState.temporarilyIgnorePass;
        ImmediateState.temporarilyIgnorePass = true;
        try (IrisRenderPass pass = backend.createRenderPass(
                name,
                pipeline.framebuffer(),
                colorViews,
                depthView,
                passSize.set(depthView.getWidth(0), depthView.getHeight(0)))) {
            for (int i = 0, n = draws.size(); i < n; i++) {
                IrisDhProgram.Draw d = draws.get(i);
                if (offM >= 0) {
                    uniforms.set3f("modelOffset", d.offsetX(), d.offsetY(), d.offsetZ());
                }
                if (offS >= 0) {
                    uniforms.set1i("uSkyLight", d.skyLight());
                }
                if (offB >= 0) {
                    uniforms.set1i("uBlockLight", d.blockLight());
                }
                pass.setVertexBuffer(0, d.vertices().slice());
                pass.setIndexBuffer(d.indices(), d.indexType());
                pass.bindPipeline(pipeline);
                pass.drawIndexed(d.count(), 1, 0, 0, 0);
            }
        } finally {
            ImmediateState.temporarilyIgnorePass = prevIgnore;
        }
    }

    public static void extractVisibleEntitiesFast(
            Camera camera, Frustum frustum, DeltaTracker deltaTracker, LevelRenderState state) {
        Vec3 camPos = camera.position();
        double cx = camPos.x();
        double cy = camPos.y();
        double cz = camPos.z();
        Minecraft mc = Minecraft.getInstance();
        ClientLevel level = mc.level;
        Options options = mc.options;
        TickRateManager tickRate = level.tickRateManager();
        EntityRenderDispatcher dispatcher = mc.getEntityRenderDispatcher();
        LevelRenderer levelRenderer = mc.levelRenderer;
        LocalPlayer player = mc.player;
        List<EntityRenderState> out = state.entityRenderStates;
        float ptUnfrozen = deltaTracker.getGameTimeDeltaPartialTick(true);
        float ptFrozen = deltaTracker.getGameTimeDeltaPartialTick(false);
        Entity.setViewScale(
                Math.clamp((double) options.getEffectiveRenderDistance() / 8.0, 1.0, 2.5)
                        * options.entityDistanceScaling().get());
        for (Entity entity : level.entitiesForRendering()) {
            if (entity instanceof AbstractClientPlayer p && p.isSpectator()) {
                continue;
            }
            BlockPos bp = entity.blockPosition();
            if (!level.isOutsideBuildHeight(bp.getY())
                    && !levelRenderer.isSectionCompiledAndVisible(bp, 0L)) {
                continue;
            }
            float pt = tickRate.isEntityFrozen(entity) ? ptFrozen : ptUnfrozen;
            if (!dispatcher.shouldRender(entity, frustum, cx, cy, cz, pt)
                    && (player == null || !entity.hasIndirectPassenger(player))) {
                continue;
            }
            if (entity.tickCount == 0) {
                entity.xOld = entity.getX();
                entity.yOld = entity.getY();
                entity.zOld = entity.getZ();
            }
            out.add(dispatcher.extractEntity(entity, pt));
        }
    }
}
""",
    "net/irisshaders/iris/vulkan/OalgoVulkanBindHelper.java": r"""
package net.irisshaders.iris.vulkan;

import com.mojang.renderpearl.api.buffers.GpuBufferSlice;
import com.mojang.renderpearl.backend.vulkan.VulkanGpuBuffer;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import net.irisshaders.iris.gl.sampler.SamplerHolder;
import net.irisshaders.iris.pipeline.transform.ShaderResourceLayout;
import net.irisshaders.iris.samplers.PackSamplers;
import net.irisshaders.iris.samplers.ProgramSamplers;
import net.irisshaders.iris.samplers.SamplerBindingPlan;
import net.irisshaders.iris.samplers.SamplerHeapLayout;
import net.irisshaders.iris.uniforms.buffer.DrawUniforms;
import org.lwjgl.system.MemoryStack;
import org.lwjgl.system.MemoryUtil;
import org.lwjgl.vulkan.VkCommandBuffer;
import org.lwjgl.vulkan.VkDescriptorBufferInfo;
import org.lwjgl.vulkan.VkDescriptorImageInfo;
import org.lwjgl.vulkan.VkWriteDescriptorSet;

public final class OalgoVulkanBindHelper {
    private OalgoVulkanBindHelper() {}

    private static void ensureCache(
            VulkanShaderBindings self,
            VulkanPackResources pack,
            VulkanSamplerHeap heap,
            ProgramSamplers resources,
            List<SamplerHeapLayout.Slot> drawSlots,
            List<ShaderResourceLayout.Descriptor> drawResources) {
        int nds = drawSlots.size();
        SamplerHeapLayout.Slot[] drawSlotsArr = new SamplerHeapLayout.Slot[nds];
        int[] drawSlotBindings = new int[nds];
        int[] drawSlotArrayElems = new int[nds];
        IdentityHashMap<SamplerHeapLayout.Slot, Integer> drawIdxMap = new IdentityHashMap<>(Math.max(4, nds * 2));
        SamplerHeapLayout.Type lastType = null;
        int elem = 0;
        for (int i = 0; i < nds; i++) {
            SamplerHeapLayout.Slot s = drawSlots.get(i);
            drawSlotsArr[i] = s;
            SamplerHeapLayout.Type t = s.type();
            if (t != lastType) {
                lastType = t;
                elem = 0;
            }
            drawSlotBindings[i] = t.binding();
            drawSlotArrayElems[i] = elem++;
            drawIdxMap.put(s, i);
        }

        int ndr = drawResources.size();
        ShaderResourceLayout.Descriptor[] drawResArr = new ShaderResourceLayout.Descriptor[ndr];
        int[] drawResTypes = new int[ndr];
        for (int i = 0; i < ndr; i++) {
            ShaderResourceLayout.Descriptor d = drawResources.get(i);
            drawResArr[i] = d;
            drawResTypes[i] = VulkanShaderBindings.descriptorType(d);
        }

        PackSamplers packSamplers = pack.oalgo$pack();
        SamplerHeapLayout layout = pack.getLayout();
        Map<SamplerHeapLayout.Slot, SamplerBindingPlan.DescriptorIndices> descMap = pack.oalgo$descriptors();
        Map<String, ProgramSamplers.SamplerBinding> allMap = resources.getSamplers();
        int cap = allMap.size();
        ProgramSamplers.SamplerBinding[] tmpB = new ProgramSamplers.SamplerBinding[cap];
        SamplerHeapLayout.Slot[] tmpS = new SamplerHeapLayout.Slot[cap];
        SamplerBindingPlan.DescriptorIndices[] tmpD = new SamplerBindingPlan.DescriptorIndices[cap];
        int[] tmpI = new int[cap];
        HashSet<SamplerHeapLayout.Slot> seen = new HashSet<>(Math.max(4, cap * 2));
        int count = 0;
        for (ProgramSamplers.SamplerBinding b : allMap.values()) {
            SamplerHeapLayout.Slot slot = packSamplers.getSlot(b.reference());
            if (!seen.add(slot)) {
                continue;
            }
            tmpB[count] = b;
            tmpS[count] = slot;
            Integer dIdx = drawIdxMap.get(slot);
            if (dIdx != null) {
                tmpI[count] = dIdx;
                tmpD[count] = null;
            } else {
                tmpI[count] = -1;
                tmpD[count] = layout.isDraw(slot) ? null : descMap.get(slot);
            }
            count++;
        }

        ProgramSamplers.SamplerBinding[] allBindings = new ProgramSamplers.SamplerBinding[count];
        SamplerHeapLayout.Slot[] allSlots = new SamplerHeapLayout.Slot[count];
        SamplerBindingPlan.DescriptorIndices[] allDesc = new SamplerBindingPlan.DescriptorIndices[count];
        int[] allDrawIdx = new int[count];
        System.arraycopy(tmpB, 0, allBindings, 0, count);
        System.arraycopy(tmpS, 0, allSlots, 0, count);
        System.arraycopy(tmpD, 0, allDesc, 0, count);
        System.arraycopy(tmpI, 0, allDrawIdx, 0, count);

        self.oalgo$drawSlotsArr = drawSlotsArr;
        self.oalgo$drawSlotBindings = drawSlotBindings;
        self.oalgo$drawSlotArrayElems = drawSlotArrayElems;
        self.oalgo$drawResArr = drawResArr;
        self.oalgo$drawResTypes = drawResTypes;
        self.oalgo$drawEntries = new VulkanSamplerHeap.Entry[nds];
        self.oalgo$allBindings = allBindings;
        self.oalgo$allSlots = allSlots;
        self.oalgo$allDesc = allDesc;
        self.oalgo$allDrawIdx = allDrawIdx;
        self.oalgo$cachedHeap = heap;
    }

    public static void bindFast(
            VulkanShaderBindings self,
            VulkanPackResources pack,
            ProgramSamplers resources,
            int[] storageImages,
            List<SamplerHeapLayout.Slot> drawSlots,
            List<ShaderResourceLayout.Descriptor> drawResources,
            long drawLayout,
            VkCommandBuffer cmd,
            long pipelineLayout,
            int bindPoint,
            DrawUniforms drawUniforms) {
        VulkanSamplerHeap heap = pack.getSamplerHeap();
        if (self.oalgo$cachedHeap != heap) {
            ensureCache(self, pack, heap, resources, drawSlots, drawResources);
        }
        ProgramSamplers.SamplerBinding[] allBindings = self.oalgo$allBindings;
        SamplerBindingPlan.DescriptorIndices[] allDesc = self.oalgo$allDesc;
        int[] allDrawIdx = self.oalgo$allDrawIdx;
        VulkanSamplerHeap.Entry[] drawEntries = self.oalgo$drawEntries;

        for (int i = 0, n = allBindings.length; i < n; i++) {
            int dIdx = allDrawIdx[i];
            SamplerBindingPlan.DescriptorIndices desc = allDesc[i];
            if (dIdx < 0 && desc == null) {
                continue;
            }
            ProgramSamplers.SamplerBinding b = allBindings[i];
            SamplerHolder.TextureBinding tb = b.texture();
            VulkanSamplerHeap.Entry entry = tb != null
                    ? pack.oalgo$resolveImage(tb.resolve(b.reference().type()))
                    : new VulkanSamplerHeap.TexelBuffer(b.texelBuffer().getAsLong());
            if (dIdx >= 0) {
                drawEntries[dIdx] = entry;
            } else {
                heap.update(desc, (VulkanSamplerHeap.ImageSampler) entry);
            }
        }

        heap.updateStorageImages(storageImages);
        heap.bind(cmd, bindPoint);

        int nds = self.oalgo$drawSlotsArr.length;
        int ndr = self.oalgo$drawResArr.length;
        int totalWrites = nds + ndr;
        if (totalWrites == 0) {
            return;
        }
        int[] drawSlotBindings = self.oalgo$drawSlotBindings;
        int[] drawSlotArrayElems = self.oalgo$drawSlotArrayElems;
        ShaderResourceLayout.Descriptor[] drawResArr = self.oalgo$drawResArr;
        int[] drawResTypes = self.oalgo$drawResTypes;

        try (MemoryStack stack = MemoryStack.stackPush()) {
            VkWriteDescriptorSet.Buffer writes = VkWriteDescriptorSet.calloc(totalWrites, stack);
            if (nds > 0) {
                VkDescriptorImageInfo.Buffer imgInfos = VkDescriptorImageInfo.calloc(nds, stack);
                long imgBase = imgInfos.address();
                for (int i = 0; i < nds; i++) {
                    VkWriteDescriptorSet ws = writes.get(i)
                            .sType$Default()
                            .dstBinding(drawSlotBindings[i])
                            .dstArrayElement(drawSlotArrayElems[i])
                            .descriptorCount(1);
                    VulkanSamplerHeap.Entry e = drawEntries[i];
                    if (e instanceof VulkanSamplerHeap.ImageSampler img) {
                        long imgAddr = imgBase + (long) i * VkDescriptorImageInfo.SIZEOF;
                        VkDescriptorImageInfo.nimageView(imgAddr, img.imageView());
                        VkDescriptorImageInfo.nsampler(imgAddr, img.sampler());
                        VkDescriptorImageInfo.nimageLayout(imgAddr, img.imageLayout());
                        ws.descriptorType(1);
                        MemoryUtil.memPutAddress(ws.address() + VkWriteDescriptorSet.PIMAGEINFO, imgAddr);
                    } else {
                        ws.descriptorType(4)
                                .pTexelBufferView(stack.longs(((VulkanSamplerHeap.TexelBuffer) e).bufferView()));
                    }
                }
            }
            if (ndr > 0) {
                Map<String, List<GpuBufferSlice>> uboMap = drawUniforms.uniformBuffers();
                int totalBufs = 0;
                for (int j = 0; j < ndr; j++) {
                    totalBufs += uboMap.get(drawResArr[j].name()).size();
                }
                VkDescriptorBufferInfo.Buffer bufInfos = totalBufs > 0
                        ? VkDescriptorBufferInfo.calloc(totalBufs, stack)
                        : null;
                long bufBase = bufInfos != null ? bufInfos.address() : 0L;
                int bufCursor = 0;
                for (int j = 0; j < ndr; j++) {
                    ShaderResourceLayout.Descriptor d = drawResArr[j];
                    List<GpuBufferSlice> slices = uboMap.get(d.name());
                    int sc = slices.size();
                    long startAddr = bufBase + (long) bufCursor * VkDescriptorBufferInfo.SIZEOF;
                    for (int k = 0; k < sc; k++) {
                        GpuBufferSlice s = slices.get(k);
                        long bAddr = bufBase + (long) (bufCursor + k) * VkDescriptorBufferInfo.SIZEOF;
                        VkDescriptorBufferInfo.nbuffer(bAddr, ((VulkanGpuBuffer) s.buffer()).vkBuffer());
                        VkDescriptorBufferInfo.noffset(bAddr, s.offset());
                        VkDescriptorBufferInfo.nrange(bAddr, s.length());
                    }
                    bufCursor += sc;
                    VkWriteDescriptorSet ws = writes.get(nds + j)
                            .sType$Default()
                            .dstBinding(d.binding())
                            .descriptorType(drawResTypes[j])
                            .descriptorCount(sc);
                    MemoryUtil.memPutAddress(ws.address() + VkWriteDescriptorSet.PBUFFERINFO, startAddr);
                }
            }
            VulkanCommandBridge.bindDrawDescriptors(cmd, bindPoint, pipelineLayout, drawLayout, writes, stack);
        }
    }
}
""",
}

# Java ASM patcher compiled against OW2 ASM 9.x.
# Strictly uses ClassReader.accept(cn, 0) + ClassWriter(cr, COMPUTE_MAXS) ONLY,
# explicit FrameNodes, and CheckClassAdapter + BasicVerifier on every class!
ASM_PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchOptRender {
    private static final String UNIQUE = "Lorg/spongepowered/asm/mixin/Unique;";

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    private static byte[] writeAndVerify(byte[] orig, ClassNode cn) {
        ClassWriter cw = new ClassWriter(new ClassReader(orig), ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out, cn.name);
        return out;
    }

    private static byte[] verifyExisting(byte[] bytes, String label) {
        verifyBytes(bytes, label);
        return bytes;
    }

    private static void verifyBytes(byte[] bytes, String label) {
        // Basic structural validation via CheckClassAdapter (handles unresolved external refs cleanly).
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, false), 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        return mn;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static void ensureUniqueAnnotation(FieldNode fn) {
        if (fn.visibleAnnotations == null) fn.visibleAnnotations = new ArrayList<>();
        for (AnnotationNode an : fn.visibleAnnotations) {
            if (UNIQUE.equals(an.desc)) return;
        }
        fn.visibleAnnotations.add(new AnnotationNode(UNIQUE));
    }

    private static AnnotationNode findAnnotation(List<AnnotationNode> list, String desc) {
        if (list == null) return null;
        for (AnnotationNode an : list) {
            if (desc.equals(an.desc)) return an;
        }
        return null;
    }

    private static Object getAnnValue(AnnotationNode an, String key) {
        if (an == null || an.values == null) return null;
        for (int i = 0; i + 1 < an.values.size(); i += 2) {
            if (key.equals(an.values.get(i))) return an.values.get(i + 1);
        }
        return null;
    }

    private static void setAnnValue(AnnotationNode an, String key, Object val) {
        if (an.values == null) an.values = new ArrayList<>();
        for (int i = 0; i + 1 < an.values.size(); i += 2) {
            if (key.equals(an.values.get(i))) {
                an.values.set(i + 1, val);
                return;
            }
        }
        an.values.add(key);
        an.values.add(val);
    }

    private static void checkNoDuplicateMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            if (!fields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field " + fn.name + fn.desc + " in " + cn.name);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method " + mn.name + mn.desc + " in " + cn.name);
            }
        }
    }

    // ---------- 1a. Quark ConvulsionMatrixConfig ----------
    private static byte[] patchConvulsionMatrixConfig(byte[] orig) {
        ClassNode cn = readClass(orig);
        String owner = cn.name;
        if (hasField(cn, "oalgo$lutR")) return orig;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT, "oalgo$lutR", "[I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT, "oalgo$lutG", "[I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT, "oalgo$lutB", "[I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT, "oalgo$isDiagonal", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT, "oalgo$isIdentity", "Z", null, null));

        // public boolean oalgo$isIdentity()
        MethodNode mIsId = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$isIdentity", "()Z", null, null);
        mIsId.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mIsId.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$isIdentity", "Z"));
        mIsId.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mIsId);

        // private void oalgo$rebuildLut()
        MethodNode mRebuild = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$rebuildLut", "()V", null, null);
        InsnList r = mRebuild.instructions;
        LabelNode lNotDiag = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lNotId = new LabelNode();

        // double[] m = this.colorMatrix;
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "colorMatrix", "[D"));
        r.add(new VarInsnNode(Opcodes.ASTORE, 1));
        // if (m == null || m.length < 9 || off-diags != 0.0) goto lNotDiag;
        r.add(new VarInsnNode(Opcodes.ALOAD, 1));
        r.add(new JumpInsnNode(Opcodes.IFNULL, lNotDiag));
        r.add(new VarInsnNode(Opcodes.ALOAD, 1));
        r.add(new InsnNode(Opcodes.ARRAYLENGTH));
        r.add(new IntInsnNode(Opcodes.BIPUSH, 9));
        r.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNotDiag));
        for (int idx : new int[]{1, 2, 3, 5, 6, 7}) {
            r.add(new VarInsnNode(Opcodes.ALOAD, 1));
            r.add(new IntInsnNode(Opcodes.BIPUSH, idx));
            r.add(new InsnNode(Opcodes.DALOAD));
            r.add(new InsnNode(Opcodes.DCONST_0));
            r.add(new InsnNode(Opcodes.DCMPL));
            r.add(new JumpInsnNode(Opcodes.IFNE, lNotDiag));
        }
        // int[] lr = new int[256]; lg = new int[256]; lb = new int[256];
        r.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        r.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        r.add(new VarInsnNode(Opcodes.ASTORE, 2));
        r.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        r.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        r.add(new VarInsnNode(Opcodes.ASTORE, 3));
        r.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        r.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        r.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // int i = 0;
        r.add(new InsnNode(Opcodes.ICONST_0));
        r.add(new VarInsnNode(Opcodes.ISTORE, 5));
        r.add(lLoop);
        r.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{owner, "[D", "[I", "[I", "[I", Opcodes.INTEGER}, 0, new Object[]{}));
        r.add(new VarInsnNode(Opcodes.ILOAD, 5));
        r.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        r.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        int[] locals = {2, 3, 4};
        int[] mIdxs = {0, 4, 8};
        for (int k = 0; k < 3; k++) {
            r.add(new VarInsnNode(Opcodes.ALOAD, locals[k]));
            r.add(new VarInsnNode(Opcodes.ILOAD, 5));
            r.add(new VarInsnNode(Opcodes.ILOAD, 5));
            r.add(new InsnNode(Opcodes.I2D));
            r.add(new VarInsnNode(Opcodes.ALOAD, 1));
            r.add(new IntInsnNode(Opcodes.BIPUSH, mIdxs[k]));
            r.add(new InsnNode(Opcodes.DALOAD));
            r.add(new InsnNode(Opcodes.DMUL));
            r.add(new InsnNode(Opcodes.D2I));
            r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "clamp", "(I)I", false));
            r.add(new InsnNode(Opcodes.IASTORE));
        }
        r.add(new IincInsnNode(5, 1));
        r.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        r.add(lDone);
        r.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new VarInsnNode(Opcodes.ALOAD, 2));
        r.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lutR", "[I"));
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new VarInsnNode(Opcodes.ALOAD, 3));
        r.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lutG", "[I"));
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new VarInsnNode(Opcodes.ALOAD, 4));
        r.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lutB", "[I"));
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new InsnNode(Opcodes.ICONST_1));
        r.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$isDiagonal", "Z"));
        // oalgo$isIdentity = (m[0]==1.0 && m[4]==1.0 && m[8]==1.0)
        for (int idx : mIdxs) {
            r.add(new VarInsnNode(Opcodes.ALOAD, 1));
            r.add(new IntInsnNode(Opcodes.BIPUSH, idx));
            r.add(new InsnNode(Opcodes.DALOAD));
            r.add(new InsnNode(Opcodes.DCONST_1));
            r.add(new InsnNode(Opcodes.DCMPL));
            r.add(new JumpInsnNode(Opcodes.IFNE, lNotId));
        }
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new InsnNode(Opcodes.ICONST_1));
        r.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$isIdentity", "Z"));
        r.add(new InsnNode(Opcodes.RETURN));

        r.add(lNotId);
        r.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new InsnNode(Opcodes.ICONST_0));
        r.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$isIdentity", "Z"));
        r.add(new InsnNode(Opcodes.RETURN));

        r.add(lNotDiag);
        r.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, "[D"}, 0, new Object[]{}));
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new InsnNode(Opcodes.ACONST_NULL));
        r.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lutR", "[I"));
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new InsnNode(Opcodes.ACONST_NULL));
        r.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lutG", "[I"));
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new InsnNode(Opcodes.ACONST_NULL));
        r.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lutB", "[I"));
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new InsnNode(Opcodes.ICONST_0));
        r.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$isDiagonal", "Z"));
        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.add(new InsnNode(Opcodes.ICONST_0));
        r.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$isIdentity", "Z"));
        r.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mRebuild);

        // Call oalgo$rebuildLut() before every RETURN in <init> and onReload
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name) || "onReload".equals(mn.name)) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.RETURN) {
                        InsnList call = new InsnList();
                        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        call.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, owner, "oalgo$rebuildLut", "()V", false));
                        mn.instructions.insertBefore(n, call);
                    }
                }
            }
        }

        // Rewrite public int convolve(int)
        MethodNode mConv = requireMethod(cn, "convolve", "(I)I");
        mConv.instructions.clear();
        mConv.tryCatchBlocks.clear();
        mConv.localVariables = null;
        InsnList c = mConv.instructions;
        LabelNode lCheckDiag = new LabelNode();
        LabelNode lFallback = new LabelNode();
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$isIdentity", "Z"));
        c.add(new JumpInsnNode(Opcodes.IFEQ, lCheckDiag));
        c.add(new LdcInsnNode(-16777216));
        c.add(new VarInsnNode(Opcodes.ILOAD, 1));
        c.add(new LdcInsnNode(0xFFFFFF));
        c.add(new InsnNode(Opcodes.IAND));
        c.add(new InsnNode(Opcodes.IOR));
        c.add(new InsnNode(Opcodes.IRETURN));

        c.add(lCheckDiag);
        c.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$isDiagonal", "Z"));
        c.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$lutR", "[I"));
        c.add(new VarInsnNode(Opcodes.ASTORE, 2));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$lutG", "[I"));
        c.add(new VarInsnNode(Opcodes.ASTORE, 3));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$lutB", "[I"));
        c.add(new VarInsnNode(Opcodes.ASTORE, 4));
        c.add(new VarInsnNode(Opcodes.ALOAD, 2));
        c.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        c.add(new VarInsnNode(Opcodes.ALOAD, 3));
        c.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        c.add(new VarInsnNode(Opcodes.ALOAD, 4));
        c.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));

        c.add(new LdcInsnNode(-16777216));
        c.add(new VarInsnNode(Opcodes.ALOAD, 2));
        c.add(new VarInsnNode(Opcodes.ILOAD, 1));
        c.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        c.add(new InsnNode(Opcodes.IUSHR));
        c.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        c.add(new InsnNode(Opcodes.IAND));
        c.add(new InsnNode(Opcodes.IALOAD));
        c.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        c.add(new InsnNode(Opcodes.ISHL));
        c.add(new InsnNode(Opcodes.IOR));

        c.add(new VarInsnNode(Opcodes.ALOAD, 3));
        c.add(new VarInsnNode(Opcodes.ILOAD, 1));
        c.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        c.add(new InsnNode(Opcodes.IUSHR));
        c.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        c.add(new InsnNode(Opcodes.IAND));
        c.add(new InsnNode(Opcodes.IALOAD));
        c.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        c.add(new InsnNode(Opcodes.ISHL));
        c.add(new InsnNode(Opcodes.IOR));

        c.add(new VarInsnNode(Opcodes.ALOAD, 4));
        c.add(new VarInsnNode(Opcodes.ILOAD, 1));
        c.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        c.add(new InsnNode(Opcodes.IAND));
        c.add(new InsnNode(Opcodes.IALOAD));
        c.add(new InsnNode(Opcodes.IOR));
        c.add(new InsnNode(Opcodes.IRETURN));

        c.add(lFallback);
        c.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, Opcodes.INTEGER}, 0, new Object[]{}));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "colorMatrix", "[D"));
        c.add(new VarInsnNode(Opcodes.ILOAD, 1));
        c.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "convolve", "([DI)I", false));
        c.add(new InsnNode(Opcodes.IRETURN));

        checkNoDuplicateMembers(cn);
        return writeAndVerify(orig, cn);
    }

    // ---------- 1b. Quark GreenerGrassModule$Client ----------
    private static byte[] patchGreenerGrassClient(byte[] orig) {
        ClassNode cn = readClass(orig);
        MethodNode mn = requireMethod(cn, "registerGreenerColor",
            "(Ljava/lang/Iterable;Ljava/util/function/BooleanSupplier;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min
                    && min.name.equals("oalgo$isIdentity")) {
                return orig;
            }
        }
        // 1) Fast-skip entire registration if module disabled or colorMatrix is identity.
        LabelNode lProceed = new LabelNode();
        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isEnabled", "()Z", false));
        head.add(new JumpInsnNode(Opcodes.IFNE, lProceed));
        head.add(new InsnNode(Opcodes.RETURN));
        head.add(lProceed);
        head.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        LabelNode lDoWrap = new LabelNode();
        head.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "org/violetmoon/quark/content/client/module/GreenerGrassModule",
            "colorMatrix",
            "Lorg/violetmoon/quark/base/config/type/ConvulsionMatrixConfig;"));
        head.add(new JumpInsnNode(Opcodes.IFNULL, lDoWrap));
        head.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "org/violetmoon/quark/content/client/module/GreenerGrassModule",
            "colorMatrix",
            "Lorg/violetmoon/quark/base/config/type/ConvulsionMatrixConfig;"));
        head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "org/violetmoon/quark/base/config/type/ConvulsionMatrixConfig",
            "oalgo$isIdentity", "()Z", false));
        head.add(new JumpInsnNode(Opcodes.IFEQ, lDoWrap));
        head.add(new InsnNode(Opcodes.RETURN));
        head.add(lDoWrap);
        head.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(head);

        // 2) Skip blocks with >1 registered BlockTintSource before getBlockColor().
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min
                    && min.owner.equals("org/violetmoon/zeta/client/ZetaClient")
                    && min.name.equals("getBlockColor")) {
                // Find the preceding GETSTATIC QuarkClient.ZETA_CLIENT and loop target after register()
                AbstractInsnNode anchor = n.getPrevious();
                while (anchor != null && !(anchor instanceof FieldInsnNode fin
                        && fin.getOpcode() == Opcodes.GETSTATIC
                        && fin.name.equals("ZETA_CLIENT"))) {
                    anchor = anchor.getPrevious();
                }
                JumpInsnNode skipTarget = null;
                for (AbstractInsnNode k = n.getNext(); k != null; k = k.getNext()) {
                    if (k instanceof JumpInsnNode jin && jin.getOpcode() == Opcodes.IFNULL) {
                        skipTarget = jin;
                        break;
                    }
                }
                if (anchor != null && skipTarget != null) {
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 3)); // colors (BlockColors)
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 6)); // block (Block)
                    guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        "org/violetmoon/quark/content/client/module/OalgoGreenerGrassGuard",
                        "hasSingleTintSource",
                        "(Lnet/minecraft/client/color/block/BlockColors;Lnet/minecraft/world/level/block/Block;)Z",
                        false));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, skipTarget.label));
                    mn.instructions.insertBefore(anchor, guard);
                }
                break;
            }
        }
        checkNoDuplicateMembers(cn);
        return writeAndVerify(orig, cn);
    }

    // ---------- 1c. Quark BiomeMixin.getWaterColor ----------
    private static byte[] patchQuarkBiomeMixin(byte[] orig) {
        ClassNode cn = readClass(orig);
        MethodNode mn = requireMethod(cn, "getWaterColor", "(I)I");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fin && fin.name.equals("affectWater")) {
                return orig;
            }
        }
        LabelNode lSlow = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "org/violetmoon/quark/content/client/module/GreenerGrassModule", "affectWater", "Z"));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lSlow));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 1));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(lSlow);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(guard);
        return writeAndVerify(orig, cn);
    }

    // ---------- 1d. Biolith MixinTBTheEndBiomeSource.biolith$cancelGetBiome ----------
    private static byte[] patchBiolithCancelGetBiome(byte[] orig) {
        ClassNode cn = readClass(orig);
        MethodNode mn = findMethod(cn, "biolith$cancelGetBiome", null);
        if (mn == null) return orig;
        if (mn.instructions.size() <= 2) return orig;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return writeAndVerify(orig, cn);
    }

    // ---------- 2b. Sodium ColorProviderRegistry.<init> ----------
    private static byte[] patchColorProviderRegistry(byte[] orig) {
        ClassNode cn = readClass(orig);
        MethodNode mn = requireMethod(cn, "<init>", "(Lnet/minecraft/client/color/block/BlockColors;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && min.name.equals("rewriteRegistry")) {
                return orig;
            }
        }
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 1));
                call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blocks",
                    "Lit/unimi/dsi/fastutil/objects/Reference2ReferenceMap;"));
                call.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "net/caffeinemc/mods/sodium/client/model/color/OalgoQuarkMatrixColorProvider",
                    "rewriteRegistry",
                    "(Lnet/minecraft/client/color/block/BlockColors;Lit/unimi/dsi/fastutil/objects/Reference2ReferenceMap;)V",
                    false));
                mn.instructions.insertBefore(n, call);
                patched = true;
            }
        }
        if (!patched) throw new IllegalStateException("No RETURN found in ColorProviderRegistry.<init>");
        return writeAndVerify(orig, cn);
    }

    // ---------- 2c. Sodium BlockRenderer.hasBiomeBlend hoist ----------
    private static byte[] patchSodiumBlockRenderer(byte[] orig) {
        ClassNode cn = readClass(orig);
        if (hasField(cn, "oalgo$hasBiomeBlend")) return orig;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$hasBiomeBlend", "Z", null, null));

        MethodNode mPrep = requireMethod(cn, "prepare",
            "(Lnet/caffeinemc/mods/sodium/client/render/chunk/compile/ChunkBuildBuffers;"
            + "Lnet/caffeinemc/mods/sodium/client/world/LevelSlice;"
            + "Lnet/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/TranslucentGeometryCollector;)V");
        for (AbstractInsnNode n = mPrep.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList set = new InsnList();
                set.add(new VarInsnNode(Opcodes.ALOAD, 0));
                set.add(new VarInsnNode(Opcodes.ALOAD, 2));
                set.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "net/caffeinemc/mods/sodium/client/world/LevelSlice", "hasBiomeBlend", "()Z", false));
                set.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$hasBiomeBlend", "Z"));
                mPrep.instructions.insertBefore(n, set);
            }
        }

        MethodNode mTint = requireMethod(cn, "tintQuad",
            "(Lnet/caffeinemc/mods/sodium/client/render/model/MutableQuadViewImpl;)V");
        boolean replaced = false;
        for (AbstractInsnNode n = mTint.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min
                    && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && min.owner.equals("net/caffeinemc/mods/sodium/client/world/LevelSlice")
                    && min.name.equals("hasBiomeBlend")
                    && min.desc.equals("()Z")) {
                AbstractInsnNode prev = min.getPrevious();
                if (prev instanceof FieldInsnNode fin && fin.name.equals("slice")) {
                    mTint.instructions.remove(prev);
                    mTint.instructions.set(min,
                        new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$hasBiomeBlend", "Z"));
                    replaced = true;
                }
            }
        }
        if (!replaced) throw new IllegalStateException("Could not hoist hasBiomeBlend in BlockRenderer.tintQuad");
        return writeAndVerify(orig, cn);
    }

    // ---------- 3a. Iris MixinBlockRenderer / MixinDefaultFluidRenderer ----------
    private static byte[] patchIrisOverrideBlock(byte[] orig, boolean hoistTypeIds) {
        ClassNode cn = readClass(orig);
        boolean changed = false;

        MethodNode mInit = requireMethod(cn, "<init>", "()V");
        boolean initHasMin = false;
        for (AbstractInsnNode n = mInit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.PUTFIELD && fin.name.equals("lastBlockId")) {
                initHasMin = true;
                break;
            }
        }
        if (!initHasMin) {
            for (AbstractInsnNode n = mInit.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    InsnList init = new InsnList();
                    init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    init.add(new LdcInsnNode(Integer.MIN_VALUE));
                    init.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "lastBlockId", "I"));
                    mInit.instructions.insertBefore(n, init);
                    changed = true;
                }
            }
        }

        MethodNode mOver = requireMethod(cn, "overrideBlock", "(I)V");
        for (AbstractInsnNode n = mOver.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ICONST_M1
                    && n.getNext() instanceof JumpInsnNode jin
                    && jin.getOpcode() == Opcodes.IF_ICMPEQ) {
                mOver.instructions.set(n, new LdcInsnNode(Integer.MIN_VALUE));
                jin.setOpcode(Opcodes.IF_ICMPNE);
                changed = true;
                break;
            }
        }

        MethodNode mRest = requireMethod(cn, "restoreBlock", "()V");
        for (AbstractInsnNode n = mRest.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n.getOpcode() == Opcodes.ICONST_M1) {
                mRest.instructions.set(n, new LdcInsnNode(Integer.MIN_VALUE));
                changed = true;
            }
            n = next;
        }

        if (hoistTypeIds) {
            MethodNode mTrans = findMethod(cn, "handleShaderPackTransparency", null);
            if (mTrans != null) {
                changed |= hoistWorldSettingMapSafe(cn.name, mTrans, "getBlockTypeIds", "Ljava/util/Map;", "java/util/Map");
            }
        }
        return changed ? writeAndVerify(orig, cn) : orig;
    }

    private static Object descToFrameType(Type t) {
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> Opcodes.INTEGER;
            case Type.FLOAT -> Opcodes.FLOAT;
            case Type.LONG -> Opcodes.LONG;
            case Type.DOUBLE -> Opcodes.DOUBLE;
            default -> t.getInternalName();
        };
    }

    private static boolean hoistWorldSettingMapSafe(String owner, MethodNode mn, String getter, String retDesc, String localType) {
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min
                    && min.owner.equals("net/irisshaders/iris/shaderpack/materialmap/WorldRenderingSettings")
                    && min.name.equals(getter)
                    && min.desc.equals("()" + retDesc)) {
                calls.add(min);
            }
        }
        if (calls.size() < 2) return false;

        // Place hoisted map strictly past all existing locals AND keep every FrameNode valid for HotSpot -Xverify:all.
        int slot = mn.maxLocals;
        mn.maxLocals = slot + 1;

        List<Object> curLocals = new ArrayList<>();
        if ((mn.access & Opcodes.ACC_STATIC) == 0) {
            curLocals.add(owner);
        }
        for (Type arg : Type.getArgumentTypes(mn.desc)) {
            curLocals.add(descToFrameType(arg));
            if (arg.getSize() == 2) curLocals.add(Opcodes.TOP);
        }
        // Rewrite the FIRST FrameNode to F_FULL including `localType` at `slot`,
        // and ensure any subsequent F_FULL also carries `localType` at `slot`.
        // (Any F_APPEND/F_CHOP/F_SAME after that stays untouched because `slot` is strictly >= all orig locals!)
        boolean wroteSlotInFirstFrame = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof FrameNode fn) {
                Object[] stackCopy = fn.stack != null ? fn.stack.toArray() : new Object[0];
                int nStack = fn.type == Opcodes.F_SAME1 ? 1 : (fn.type == Opcodes.F_FULL ? (fn.stack != null ? fn.stack.size() : 0) : 0);
                if (fn.type == Opcodes.F_SAME1 && fn.stack != null) {
                    stackCopy = fn.stack.toArray();
                } else if (fn.type != Opcodes.F_FULL) {
                    stackCopy = new Object[0];
                }
                if (fn.type == Opcodes.F_FULL && fn.local != null) {
                    curLocals = new ArrayList<>(fn.local);
                } else if (fn.type == Opcodes.F_APPEND && fn.local != null) {
                    for (Object l : fn.local) {
                        curLocals.add(l);
                    }
                } else if (fn.type == Opcodes.F_CHOP) {
                    for (int k = 0; k < fn.local.size() && !curLocals.isEmpty(); k++) {
                        curLocals.remove(curLocals.size() - 1);
                    }
                }
                if (!wroteSlotInFirstFrame || fn.type == Opcodes.F_FULL
                        || fn.type == Opcodes.F_APPEND || fn.type == Opcodes.F_CHOP) {
                    List<Object> full = new ArrayList<>(curLocals);
                    while (full.size() < slot) full.add(Opcodes.TOP);
                    if (full.size() == slot) {
                        full.add(localType);
                    } else {
                        full.set(slot, localType);
                    }
                    mn.instructions.set(fn, new FrameNode(
                        Opcodes.F_FULL, full.size(), full.toArray(), nStack, stackCopy));
                    wroteSlotInFirstFrame = true;
                }
            }
            n = next;
        }

        InsnList head = new InsnList();
        head.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "net/irisshaders/iris/shaderpack/materialmap/WorldRenderingSettings",
            "INSTANCE",
            "Lnet/irisshaders/iris/shaderpack/materialmap/WorldRenderingSettings;"));
        head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/irisshaders/iris/shaderpack/materialmap/WorldRenderingSettings",
            getter, "()" + retDesc, false));
        head.add(new VarInsnNode(Opcodes.ASTORE, slot));
        mn.instructions.insert(head);

        for (MethodInsnNode c : calls) {
            AbstractInsnNode prev = c.getPrevious();
            if (prev instanceof FieldInsnNode fin
                    && fin.getOpcode() == Opcodes.GETSTATIC
                    && fin.name.equals("INSTANCE")) {
                mn.instructions.remove(prev);
                mn.instructions.set(c, new VarInsnNode(Opcodes.ALOAD, slot));
            }
        }
        return true;
    }

    // ---------- 3b. Iris MixinChunkMeshBuildTask ----------
    private static byte[] patchIrisChunkMeshBuildTask(byte[] orig) {
        ClassNode cn = readClass(orig);
        boolean changed = false;
        for (String name : new String[]{"iris$onRenderModel", "iris$onRenderLiquid"}) {
            MethodNode mn = findMethod(cn, name, null);
            if (mn != null) {
                changed |= hoistWorldSettingMapSafe(
                    cn.name, mn, "getBlockStateIds",
                    "Lit/unimi/dsi/fastutil/objects/Object2IntMap;",
                    "it/unimi/dsi/fastutil/objects/Object2IntMap");
            }
        }
        return changed ? writeAndVerify(orig, cn) : orig;
    }

    // ---------- 3c. Iris MixinRenderSectionManagerShadow ----------
    private static byte[] patchIrisRenderSectionManagerShadow(byte[] orig) {
        ClassNode cn = readClass(orig);
        boolean changed = false;

        // 1) iris$traverseFix: @WrapOperation -> @ModifyArg(index=3)
        MethodNode mTrav = findMethod(cn, "iris$traverseFix", null);
        if (mTrav != null && mTrav.desc.contains("Operation")) {
            mTrav.desc = "(Z)Z";
            mTrav.signature = null;
            mTrav.localVariables = null;
            mTrav.parameters = null;
            mTrav.instructions.clear();
            mTrav.tryCatchBlocks.clear();
            LabelNode lRetOrig = new LabelNode();
            mTrav.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "net/irisshaders/iris/shadows/ShadowRenderingState",
                "areShadowsCurrentlyBeingRendered", "()Z", false));
            mTrav.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRetOrig));
            mTrav.instructions.add(new InsnNode(Opcodes.ICONST_0));
            mTrav.instructions.add(new InsnNode(Opcodes.IRETURN));
            mTrav.instructions.add(lRetOrig);
            mTrav.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mTrav.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            mTrav.instructions.add(new InsnNode(Opcodes.IRETURN));

            AnnotationNode oldAnn = findAnnotation(mTrav.visibleAnnotations,
                "Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;");
            if (oldAnn != null) {
                Object methodVal = getAnnValue(oldAnn, "method");
                Object atVal = getAnnValue(oldAnn, "at");
                mTrav.visibleAnnotations.remove(oldAnn);
                AnnotationNode newAnn = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/ModifyArg;");
                setAnnValue(newAnn, "method", methodVal);
                // @ModifyArg expects a single AnnotationNode for `at`, not a List!
                if (atVal instanceof List<?> list && !list.isEmpty()) {
                    setAnnValue(newAnn, "at", list.get(0));
                } else if (atVal != null) {
                    setAnnValue(newAnn, "at", atVal);
                }
                setAnnValue(newAnn, "index", Integer.valueOf(3));
                mTrav.visibleAnnotations.add(newAnn);
            }
            changed = true;
        }

        // 2) finalizeShadowRenderLists: @WrapMethod -> @Inject(HEAD, cancellable=true)
        MethodNode mFin = findMethod(cn, "finalizeShadowRenderLists", null);
        if (mFin != null && mFin.desc.contains("Operation")) {
            mFin.desc = "(Lnet/minecraft/client/Camera;"
                + "Lnet/caffeinemc/mods/sodium/client/render/viewport/Viewport;"
                + "Lnet/caffeinemc/mods/sodium/client/util/FogParameters;"
                + "ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
            mFin.signature = null;
            mFin.localVariables = null;
            mFin.parameters = null;
            mFin.instructions.clear();
            mFin.tryCatchBlocks.clear();
            InsnList f = mFin.instructions;
            LabelNode lShadow = new LabelNode();
            f.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "net/irisshaders/iris/shadows/ShadowRenderingState",
                "areShadowsCurrentlyBeingRendered", "()Z", false));
            f.add(new JumpInsnNode(Opcodes.IFNE, lShadow));
            f.add(new InsnNode(Opcodes.RETURN));
            f.add(lShadow);
            f.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            f.add(new VarInsnNode(Opcodes.ALOAD, 0));
            f.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "iris$swapToShadowRenderLists", "()V", false));
            f.add(new VarInsnNode(Opcodes.ALOAD, 0));
            f.add(new VarInsnNode(Opcodes.ALOAD, 2));
            f.add(new VarInsnNode(Opcodes.ALOAD, 3));
            f.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "renderOutOfGraph",
                "(Lnet/caffeinemc/mods/sodium/client/render/viewport/Viewport;"
                + "Lnet/caffeinemc/mods/sodium/client/util/FogParameters;)V", false));
            f.add(new VarInsnNode(Opcodes.ALOAD, 0));
            f.add(new VarInsnNode(Opcodes.ALOAD, 0));
            f.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "renderLists",
                "Lnet/caffeinemc/mods/sodium/client/render/chunk/lists/SortedRenderLists;"));
            f.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "shadowRenderLists",
                "Lnet/caffeinemc/mods/sodium/client/render/chunk/lists/SortedRenderLists;"));
            f.add(new VarInsnNode(Opcodes.ALOAD, 0));
            f.add(new VarInsnNode(Opcodes.ALOAD, 0));
            f.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "taskLists",
                "Lnet/caffeinemc/mods/sodium/client/render/chunk/lists/DeferredTaskList;"));
            f.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "shadowTaskLists",
                "Lnet/caffeinemc/mods/sodium/client/render/chunk/lists/DeferredTaskList;"));
            for (String flag : new String[]{"needsRenderListUpdate", "needsGraphUpdate", "cameraChanged"}) {
                f.add(new VarInsnNode(Opcodes.ALOAD, 0));
                f.add(new InsnNode(Opcodes.ICONST_0));
                f.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, flag, "Z"));
            }
            f.add(new VarInsnNode(Opcodes.ALOAD, 5));
            f.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", "cancel", "()V", false));
            f.add(new InsnNode(Opcodes.RETURN));

            AnnotationNode oldAnn = findAnnotation(mFin.visibleAnnotations,
                "Lcom/llamalad7/mixinextras/injector/wrapmethod/WrapMethod;");
            if (oldAnn != null) {
                Object methodVal = getAnnValue(oldAnn, "method");
                Object remapVal = getAnnValue(oldAnn, "remap");
                mFin.visibleAnnotations.remove(oldAnn);
                AnnotationNode newAnn = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/Inject;");
                setAnnValue(newAnn, "method", methodVal);
                AnnotationNode atHead = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/At;");
                setAnnValue(atHead, "value", "HEAD");
                setAnnValue(newAnn, "at", List.of(atHead));
                setAnnValue(newAnn, "cancellable", Boolean.TRUE);
                if (remapVal != null) setAnnValue(newAnn, "remap", remapVal);
                mFin.visibleAnnotations.add(newAnn);
            }
            changed = true;
        }
        return changed ? writeAndVerify(orig, cn) : orig;
    }

    // ---------- 3d. Iris MixinDefaultChunkRenderer ----------
    private static byte[] patchIrisDefaultChunkRenderer(byte[] orig) {
        ClassNode cn = readClass(orig);
        MethodNode mn = findMethod(cn, "iris$checkPreparedBatch", null);
        if (mn == null || !mn.desc.contains("Operation")) return orig;

        // Replace @WrapOperation(isEmpty) with zero-alloc @Inject(INVOKE isEmpty) + @Local batch, region.
        String newDesc = "("
            + "Lnet/caffeinemc/mods/sodium/client/render/chunk/ChunkRenderMatrices;"
            + "Lnet/caffeinemc/mods/sodium/client/render/chunk/lists/ChunkRenderListIterable;"
            + "Lnet/caffeinemc/mods/sodium/client/render/chunk/terrain/TerrainRenderPass;"
            + "Lnet/caffeinemc/mods/sodium/client/render/viewport/CameraTransform;"
            + "Lnet/caffeinemc/mods/sodium/client/util/FogParameters;"
            + "Z"
            + "Lcom/mojang/renderpearl/api/commands/RenderPass;"
            + "Lcom/mojang/renderpearl/api/buffers/GpuBufferSlice;"
            + "Lcom/mojang/renderpearl/api/buffers/GpuBuffer;"
            + "Lnet/minecraft/client/renderer/oit/OitStage;"
            + "Z"
            + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;"
            + "Lnet/caffeinemc/mods/sodium/client/render/chunk/region/RenderRegion;"
            + "Lnet/caffeinemc/mods/sodium/client/gpu/device/batch/MultiDrawBatch;"
            + ")V";
        // Find the InvokeDynamic bootstrap for the error message string from existing method!
        InvokeDynamicInsnNode msgIndy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idin && idin.name.equals("makeConcatWithConstants")) {
                msgIndy = (InvokeDynamicInsnNode) idin.clone(Collections.emptyMap());
                break;
            }
        }
        if (msgIndy == null) throw new IllegalStateException("Missing makeConcatWithConstants in iris$checkPreparedBatch");

        mn.desc = newDesc;
        mn.signature = null;
        mn.localVariables = null;
        mn.parameters = null;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        // Param slots: this=0, matrices=1, lists=2, pass=3, cam=4, fog=5, flag=6,
        //              rpass=7, bufSlice=8, idxBuf=9, oit=10, flag2=11, ci=12, region=13, batch=14
        InsnList c = mn.instructions;
        LabelNode lOk = new LabelNode();
        c.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "net/irisshaders/iris/shadows/ShadowRenderingState",
            "areShadowsCurrentlyBeingRendered", "()Z", false));
        c.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        c.add(new VarInsnNode(Opcodes.ALOAD, 14));
        c.add(new FieldInsnNode(Opcodes.GETFIELD,
            "net/caffeinemc/mods/sodium/client/gpu/device/batch/MultiDrawBatch", "isFilled", "Z"));
        c.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        c.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
        c.add(new InsnNode(Opcodes.DUP));
        c.add(new VarInsnNode(Opcodes.ALOAD, 13));
        c.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/caffeinemc/mods/sodium/client/render/chunk/region/RenderRegion", "getOriginX", "()I", false));
        c.add(new VarInsnNode(Opcodes.ALOAD, 13));
        c.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/caffeinemc/mods/sodium/client/render/chunk/region/RenderRegion", "getOriginY", "()I", false));
        c.add(new VarInsnNode(Opcodes.ALOAD, 13));
        c.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/caffeinemc/mods/sodium/client/render/chunk/region/RenderRegion", "getOriginZ", "()I", false));
        c.add(new VarInsnNode(Opcodes.ALOAD, 3));
        c.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "net/caffeinemc/mods/sodium/client/render/chunk/terrain/DefaultTerrainRenderPasses",
            "getPassIndex",
            "(Lnet/caffeinemc/mods/sodium/client/render/chunk/terrain/TerrainRenderPass;)I", false));
        c.add(new VarInsnNode(Opcodes.ALOAD, 14));
        c.add(new FieldInsnNode(Opcodes.GETFIELD,
            "net/caffeinemc/mods/sodium/client/gpu/device/batch/MultiDrawBatch", "size", "I"));
        c.add(msgIndy);
        c.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
        c.add(new InsnNode(Opcodes.ATHROW));
        c.add(lOk);
        c.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        c.add(new InsnNode(Opcodes.RETURN));

        AnnotationNode oldAnn = findAnnotation(mn.visibleAnnotations,
            "Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;");
        if (oldAnn != null) {
            Object methodVal = getAnnValue(oldAnn, "method");
            Object atVal = getAnnValue(oldAnn, "at");
            Object reqVal = getAnnValue(oldAnn, "require");
            Object remapVal = getAnnValue(oldAnn, "remap");
            mn.visibleAnnotations.remove(oldAnn);
            AnnotationNode newAnn = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/Inject;");
            setAnnValue(newAnn, "method", methodVal);
            setAnnValue(newAnn, "at", atVal);
            if (reqVal != null) setAnnValue(newAnn, "require", reqVal);
            if (remapVal != null) setAnnValue(newAnn, "remap", remapVal);
            mn.visibleAnnotations.add(newAnn);
        }
        // Parameter annotations: 14 params total; only params 12 (region) and 13 (batch) get @Local
        List<AnnotationNode>[] pAnns = new List[14];
        pAnns[12] = List.of(new AnnotationNode("Lcom/llamalad7/mixinextras/sugar/Local;"));
        pAnns[13] = List.of(new AnnotationNode("Lcom/llamalad7/mixinextras/sugar/Local;"));
        mn.invisibleParameterAnnotations = pAnns;
        mn.invisibleAnnotableParameterCount = 14;
        return writeAndVerify(orig, cn);
    }

    // ---------- 3e. Iris MixinVulkanCommandEncoder ----------
    private static byte[] patchIrisVulkanCommandEncoder(byte[] orig) {
        ClassNode cn = readClass(orig);
        boolean changed = false;

        MethodNode mEnd = findMethod(cn, "iris$endRenderPass", null);
        if (mEnd != null && mEnd.desc.contains("Operation")) {
            mEnd.desc = "(Lorg/lwjgl/vulkan/VkCommandBuffer;Lorg/lwjgl/vulkan/VkSubpassEndInfo;)Z";
            mEnd.signature = null;
            mEnd.localVariables = null;
            mEnd.parameters = null;
            mEnd.instructions.clear();
            mEnd.tryCatchBlocks.clear();
            LabelNode lRunOrig = new LabelNode();
            InsnList c = mEnd.instructions;
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "iris$worldPass",
                "Lnet/irisshaders/iris/vulkan/VulkanWorldCommands;"));
            c.add(new JumpInsnNode(Opcodes.IFNULL, lRunOrig));
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "iris$worldPass",
                "Lnet/irisshaders/iris/vulkan/VulkanWorldCommands;"));
            c.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/irisshaders/iris/vulkan/VulkanWorldCommands", "isOwned", "()Z", false));
            c.add(new JumpInsnNode(Opcodes.IFEQ, lRunOrig));
            c.add(new VarInsnNode(Opcodes.ALOAD, 1));
            c.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/lwjgl/vulkan/VK10",
                "vkCmdEndRenderPass", "(Lorg/lwjgl/vulkan/VkCommandBuffer;)V", false));
            c.add(new InsnNode(Opcodes.ICONST_0));
            c.add(new InsnNode(Opcodes.IRETURN));
            c.add(lRunOrig);
            c.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            c.add(new InsnNode(Opcodes.ICONST_1));
            c.add(new InsnNode(Opcodes.IRETURN));
            swapWrapOpToCondition(mEnd);
            changed = true;
        }

        MethodNode mFin = findMethod(cn, "iris$finishWorldPass", null);
        if (mFin != null && mFin.desc.contains("Operation")) {
            mFin.desc = "(Lcom/mojang/renderpearl/backend/vulkan/VulkanCommandEncoder;Lorg/lwjgl/system/MemoryStack;)Z";
            mFin.signature = null;
            mFin.localVariables = null;
            mFin.parameters = null;
            mFin.instructions.clear();
            mFin.tryCatchBlocks.clear();
            LabelNode lTrue = new LabelNode();
            InsnList c = mFin.instructions;
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "iris$worldPass",
                "Lnet/irisshaders/iris/vulkan/VulkanWorldCommands;"));
            c.add(new VarInsnNode(Opcodes.ASTORE, 3));
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new InsnNode(Opcodes.ACONST_NULL));
            c.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "iris$worldPass",
                "Lnet/irisshaders/iris/vulkan/VulkanWorldCommands;"));
            c.add(new VarInsnNode(Opcodes.ALOAD, 3));
            c.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
            c.add(new InsnNode(Opcodes.ICONST_0));
            c.add(new InsnNode(Opcodes.IRETURN));
            c.add(lTrue);
            c.add(new FrameNode(Opcodes.F_APPEND, 1,
                new Object[]{"net/irisshaders/iris/vulkan/VulkanWorldCommands"}, 0, null));
            c.add(new InsnNode(Opcodes.ICONST_1));
            c.add(new InsnNode(Opcodes.IRETURN));
            swapWrapOpToCondition(mFin);
            changed = true;
        }
        return changed ? writeAndVerify(orig, cn) : orig;
    }

    private static void swapWrapOpToCondition(MethodNode mn) {
        AnnotationNode oldAnn = findAnnotation(mn.visibleAnnotations,
            "Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;");
        if (oldAnn != null) {
            Object methodVal = getAnnValue(oldAnn, "method");
            Object atVal = getAnnValue(oldAnn, "at");
            mn.visibleAnnotations.remove(oldAnn);
            AnnotationNode newAnn = new AnnotationNode("Lcom/llamalad7/mixinextras/injector/v2/WrapWithCondition;");
            setAnnValue(newAnn, "method", methodVal);
            setAnnValue(newAnn, "at", atVal);
            mn.visibleAnnotations.add(newAnn);
        }
    }

    // ---------- 3f. Iris MixinWorldUniforms.oalgo$shouldLogUnmapped ----------
    private static byte[] patchIrisWorldUniforms(byte[] orig) {
        ClassNode cn = readClass(orig);
        MethodNode mn = findMethod(cn, "oalgo$shouldLogUnmapped",
            "(Lnet/irisshaders/iris/pipeline/WorldRenderPass;Lcom/mojang/renderpearl/frontend/FrontendRenderPipeline;)Z");
        if (mn == null) return orig;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && min.owner.endsWith("OalgoIrisRenderHelpers")) {
                return orig;
            }
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "net/irisshaders/iris/pipeline/OalgoIrisRenderHelpers",
            "shouldLogUnmapped",
            "(Lnet/irisshaders/iris/pipeline/WorldRenderPass;Lcom/mojang/renderpearl/frontend/FrontendRenderPipeline;)Z",
            false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return writeAndVerify(orig, cn);
    }

    // ---------- 3g. Iris IrisPipelines.getPipeline fast-return on hit ----------
    private static byte[] patchIrisPipelines(byte[] orig) {
        ClassNode cn = readClass(orig);
        MethodNode mn = requireMethod(cn, "getPipeline",
            "(Lnet/irisshaders/iris/pipeline/IrisRenderingPipeline;"
            + "Lcom/mojang/blaze3d/pipeline/RenderPipeline;"
            + "Lnet/irisshaders/iris/targets/WorldRenderTargets$Phase;)"
            + "Lnet/irisshaders/iris/pipeline/programs/ShaderKey;");
        // Check idempotency: already checks IFNULL before oalgo$orFallback
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && min.name.equals("oalgo$orFallback")) {
                AbstractInsnNode p = n.getPrevious();
                while (p != null && (p instanceof LineNumberNode || p instanceof LabelNode)) p = p.getPrevious();
                if (p instanceof FrameNode) return orig;
                break;
            }
        }
        boolean changed = false;
        // 1) Fast-path "sodium".equals(ns) before ns.contains("sodium")
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min
                    && min.owner.equals("java/lang/String")
                    && min.name.equals("contains")
                    && min.getNext() instanceof JumpInsnNode jin
                    && jin.getOpcode() == Opcodes.IFEQ) {
                AbstractInsnNode ldc = min.getPrevious();
                if (ldc instanceof LdcInsnNode lin && "sodium".equals(lin.cst)) {
                    LabelNode lIsSodium = new LabelNode();
                    InsnList fast = new InsnList();
                    fast.add(new InsnNode(Opcodes.DUP));
                    fast.add(new LdcInsnNode("sodium"));
                    fast.add(new InsnNode(Opcodes.SWAP));
                    fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals",
                        "(Ljava/lang/Object;)Z", false));
                    fast.add(new JumpInsnNode(Opcodes.IFEQ, lIsSodium));
                    fast.add(new InsnNode(Opcodes.POP));
                    fast.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    fast.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    fast.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "sodiumPipeline",
                        "(Lcom/mojang/blaze3d/pipeline/RenderPipeline;Z)Lnet/irisshaders/iris/pipeline/programs/ShaderKey;",
                        false));
                    fast.add(new InsnNode(Opcodes.ARETURN));
                    fast.add(lIsSodium);
                    fast.add(new FrameNode(Opcodes.F_FULL, 4,
                        new Object[]{"net/irisshaders/iris/pipeline/IrisRenderingPipeline",
                            "com/mojang/blaze3d/pipeline/RenderPipeline",
                            "net/irisshaders/iris/targets/WorldRenderTargets$Phase",
                            Opcodes.INTEGER},
                        1, new Object[]{"java/lang/String"}));
                    mn.instructions.insertBefore(ldc, fast);
                    // Original frame at jin.label (@53) was F_APPEND [INTEGER] relative to @12;
                    // now that lIsSodium defines all 4 locals, flip jin.label's frame to F_SAME.
                    for (AbstractInsnNode fnScan = jin.label.getNext(); fnScan != null; fnScan = fnScan.getNext()) {
                        if (fnScan instanceof FrameNode fn) {
                            if (fn.type == Opcodes.F_APPEND && fn.local != null
                                    && fn.local.size() == 1 && Opcodes.INTEGER.equals(fn.local.get(0))) {
                                mn.instructions.set(fn, new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                            }
                            break;
                        }
                        if (!(fnScan instanceof LineNumberNode) && !(fnScan instanceof LabelNode)) {
                            break;
                        }
                    }
                    changed = true;
                    break;
                }
            }
        }
        // 2) Short-circuit non-null ShaderKey right before calling oalgo$orFallback (both branches)
        List<MethodInsnNode> fallbacks = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && min.name.equals("oalgo$orFallback")) {
                fallbacks.add(min);
            }
        }
        for (MethodInsnNode fb : fallbacks) {
            // Stack right before `aload_0; aload_1; iload_3; invokestatic oalgo$orFallback`: [ShaderKey]
            AbstractInsnNode p3 = fb.getPrevious(); // iload_3
            AbstractInsnNode p2 = p3 != null ? p3.getPrevious() : null; // aload_1
            AbstractInsnNode p1 = p2 != null ? p2.getPrevious() : null; // aload_0
            if (p1 != null) {
                LabelNode lFallback = new LabelNode();
                InsnList check = new InsnList();
                check.add(new InsnNode(Opcodes.DUP));
                check.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
                check.add(new InsnNode(Opcodes.ARETURN));
                check.add(lFallback);
                check.add(new FrameNode(Opcodes.F_FULL, 4,
                    new Object[]{"net/irisshaders/iris/pipeline/IrisRenderingPipeline",
                        "com/mojang/blaze3d/pipeline/RenderPipeline",
                        "net/irisshaders/iris/targets/WorldRenderTargets$Phase",
                        Opcodes.INTEGER},
                    1, new Object[]{"net/irisshaders/iris/pipeline/programs/ShaderKey"}));
                mn.instructions.insertBefore(p1, check);
                changed = true;
            }
        }
        return changed ? writeAndVerify(orig, cn) : orig;
    }

    // ---------- 3h. Iris ShadowRenderer.renderShadowPass ----------
    private static byte[] patchIrisShadowRenderer(byte[] orig) {
        ClassNode cn = readClass(orig);
        if (hasField(cn, "oalgo$visibleBeBuf")) return orig;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$visibleBeBuf", "Ljava/util/ArrayList;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$tmpMat0", "Lorg/joml/Matrix4f;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$tmpMat1", "Lorg/joml/Matrix4f;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$tmpMat2", "Lorg/joml/Matrix4f;", null, null));

        // Init reusable buffers in <init>
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name)) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.RETURN) {
                        InsnList init = new InsnList();
                        init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        init.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                        init.add(new InsnNode(Opcodes.DUP));
                        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                        init.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$visibleBeBuf", "Ljava/util/ArrayList;"));
                        for (String mf : new String[]{"oalgo$tmpMat0", "oalgo$tmpMat1", "oalgo$tmpMat2"}) {
                            init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Matrix4f"));
                            init.add(new InsnNode(Opcodes.DUP));
                            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Matrix4f", "<init>", "()V", false));
                            init.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, mf, "Lorg/joml/Matrix4f;"));
                        }
                        mn.instructions.insertBefore(n, init);
                    }
                }
            }
        }

        MethodNode mPass = requireMethod(cn, "renderShadowPass",
            "(Lnet/irisshaders/iris/mixin/LevelRendererAccessor;"
            + "Lnet/minecraft/client/Camera;"
            + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;Z)V");

        // 1) Replace both back-to-back `new ArrayList(); dup; invokespecial <init>; putstatic visibleBlockEntities`:
        //    Drop the first one completely; replace the second with `this.oalgo$visibleBeBuf.clear(); visibleBlockEntities = this.oalgo$visibleBeBuf;`
        List<FieldInsnNode> vbePuts = new ArrayList<>();
        for (AbstractInsnNode n = mPass.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fin
                    && fin.getOpcode() == Opcodes.PUTSTATIC
                    && fin.name.equals("visibleBlockEntities")) {
                vbePuts.add(fin);
            }
        }
        if (vbePuts.size() >= 2) {
            // Remove first: NEW, DUP, INVOKESPECIAL, PUTSTATIC
            FieldInsnNode firstPut = vbePuts.get(0);
            AbstractInsnNode fInit = firstPut.getPrevious();
            AbstractInsnNode fDup = fInit != null ? fInit.getPrevious() : null;
            AbstractInsnNode fNew = fDup != null ? fDup.getPrevious() : null;
            if (fNew instanceof TypeInsnNode tin && tin.desc.equals("java/util/ArrayList")
                    && fDup.getOpcode() == Opcodes.DUP
                    && fInit instanceof MethodInsnNode min && min.name.equals("<init>")) {
                mPass.instructions.remove(fNew);
                mPass.instructions.remove(fDup);
                mPass.instructions.remove(fInit);
                mPass.instructions.remove(firstPut);
            }
            // Replace second: reuse this.oalgo$visibleBeBuf
            FieldInsnNode secPut = vbePuts.get(1);
            AbstractInsnNode sInit = secPut.getPrevious();
            AbstractInsnNode sDup = sInit != null ? sInit.getPrevious() : null;
            AbstractInsnNode sNew = sDup != null ? sDup.getPrevious() : null;
            if (sNew instanceof TypeInsnNode tin && tin.desc.equals("java/util/ArrayList")
                    && sDup.getOpcode() == Opcodes.DUP
                    && sInit instanceof MethodInsnNode min && min.name.equals("<init>")) {
                InsnList reuse = new InsnList();
                reuse.add(new VarInsnNode(Opcodes.ALOAD, 0));
                reuse.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$visibleBeBuf", "Ljava/util/ArrayList;"));
                reuse.add(new InsnNode(Opcodes.DUP));
                reuse.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
                mPass.instructions.insertBefore(sNew, reuse);
                mPass.instructions.remove(sNew);
                mPass.instructions.remove(sDup);
                mPass.instructions.remove(sInit);
            }
        }

        // 2) Replace the 3 `new Matrix4f(Matrix4fc)` copies with `this.oalgo$tmpMat{0,1,2}.set(Matrix4fc)`
        String[] matFields = {"oalgo$tmpMat0", "oalgo$tmpMat1", "oalgo$tmpMat2"};
        int matIdx = 0;
        for (AbstractInsnNode n = mPass.instructions.getFirst(); n != null && matIdx < 3; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof TypeInsnNode tin
                    && tin.getOpcode() == Opcodes.NEW
                    && tin.desc.equals("org/joml/Matrix4f")
                    && n.getNext() != null
                    && n.getNext().getOpcode() == Opcodes.DUP) {
                // Find matching invokespecial Matrix4f.<init>(Lorg/joml/Matrix4fc;)V
                AbstractInsnNode dup = n.getNext();
                AbstractInsnNode scan = dup.getNext();
                while (scan != null && !(scan instanceof MethodInsnNode min
                        && min.owner.equals("org/joml/Matrix4f")
                        && min.name.equals("<init>")
                        && min.desc.equals("(Lorg/joml/Matrix4fc;)V"))) {
                    if (scan instanceof JumpInsnNode || scan instanceof LabelNode) { scan = null; break; }
                    scan = scan.getNext();
                }
                if (scan instanceof MethodInsnNode min) {
                    next = min.getNext();
                    InsnList ld = new InsnList();
                    ld.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    ld.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, matFields[matIdx], "Lorg/joml/Matrix4f;"));
                    mPass.instructions.insertBefore(n, ld);
                    mPass.instructions.remove(n);
                    mPass.instructions.remove(dup);
                    mPass.instructions.set(min, new MethodInsnNode(
                        Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "set",
                        "(Lorg/joml/Matrix4fc;)Lorg/joml/Matrix4f;", false));
                    matIdx++;
                }
            }
            n = next;
        }

        // 3) Gate StringJoiner debugStringTerrain build behind OalgoIrisRenderHelpers.isDebugOverlayVisible()
        AbstractInsnNode sjNew = null;
        AbstractInsnNode dbgPut = null;
        for (AbstractInsnNode n = mPass.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.NEW
                    && tin.desc.equals("java/util/StringJoiner")) {
                sjNew = n;
            } else if (sjNew != null && n instanceof FieldInsnNode fin
                    && fin.getOpcode() == Opcodes.PUTFIELD
                    && fin.name.equals("debugStringTerrain")) {
                dbgPut = n;
                break;
            }
        }
        if (sjNew != null && dbgPut != null) {
            LabelNode lSkipDbg = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "net/irisshaders/iris/pipeline/OalgoIrisRenderHelpers",
                "isDebugOverlayVisible", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, lSkipDbg));
            mPass.instructions.insertBefore(sjNew, guard);
            InsnList after = new InsnList();
            after.add(lSkipDbg);
            after.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mPass.instructions.insert(dbgPut, after);
            // Convert the next F_APPEND [StringJoiner] frame (dead after dbgPut) to F_SAME.
            for (AbstractInsnNode scan = lSkipDbg.getNext(); scan != null; scan = scan.getNext()) {
                if (scan instanceof FrameNode fn && scan.getPrevious() != lSkipDbg) {
                    if (fn.type == Opcodes.F_APPEND && fn.local != null
                            && fn.local.size() == 1 && "java/util/StringJoiner".equals(fn.local.get(0))) {
                        mPass.instructions.set(fn, new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    }
                    break;
                }
            }
        }

        // 4) Wave-2: hoist Minecraft.getInstance() + partialTicks + section visibility check in extractVisibleEntities
        MethodNode mExt = findMethod(cn, "extractVisibleEntities",
            "(Lnet/minecraft/client/Camera;Lnet/minecraft/client/renderer/culling/Frustum;"
            + "Lnet/minecraft/client/DeltaTracker;Lnet/minecraft/client/renderer/state/level/LevelRenderState;)V");
        if (mExt != null) {
            mExt.instructions.clear();
            mExt.tryCatchBlocks.clear();
            mExt.localVariables = null;
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            mExt.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "net/irisshaders/iris/pipeline/OalgoIrisRenderHelpers",
                "extractVisibleEntitiesFast",
                "(Lnet/minecraft/client/Camera;Lnet/minecraft/client/renderer/culling/Frustum;"
                + "Lnet/minecraft/client/DeltaTracker;Lnet/minecraft/client/renderer/state/level/LevelRenderState;)V",
                false));
            mExt.instructions.add(new InsnNode(Opcodes.RETURN));
        }

        return writeAndVerify(orig, cn);
    }

    // ---------- Wave-2: Iris MixinBufferBuilder ----------
    private static byte[] patchIrisMixinBufferBuilder(byte[] orig) {
        ClassNode cn = readClass(orig);
        boolean changed = false;

        MethodNode mFill = requireMethod(cn, "fillExtendedData", "(I)V");
        boolean alreadyFast = false;
        for (AbstractInsnNode n = mFill.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && min.name.equals("fillExtendedDataFast")) {
                alreadyFast = true;
                break;
            }
        }
        if (!alreadyFast) {
            mFill.instructions.clear();
            mFill.tryCatchBlocks.clear();
            mFill.localVariables = null;
            LabelNode lRun = new LabelNode();
            InsnList c = mFill.instructions;
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new InsnNode(Opcodes.ICONST_0));
            c.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "iris$vertexCount", "I"));
            for (String offField : new String[]{"positionOffset", "uvOffset", "midTexOffset", "normalOffset", "tangentOffset"}) {
                c.add(new VarInsnNode(Opcodes.ALOAD, 0));
                c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, offField, "I"));
                c.add(new InsnNode(Opcodes.ICONST_M1));
                LabelNode lNext = new LabelNode();
                c.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNext));
                c.add(new InsnNode(Opcodes.RETURN));
                c.add(lNext);
                c.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            }
            c.add(lRun);
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "buffer", "Lcom/mojang/blaze3d/vertex/ByteBufferBuilder;"));
            c.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/irisshaders/iris/vertices/MojangBufferAccessor"));
            c.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/irisshaders/iris/vertices/MojangBufferAccessor", "getPointer", "()J", true));
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "vertexOffsets", "[J"));
            c.add(new VarInsnNode(Opcodes.ILOAD, 1));
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "positionOffset", "I"));
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "uvOffset", "I"));
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "normalOffset", "I"));
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "midTexOffset", "I"));
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tangentOffset", "I"));
            c.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/irisshaders/iris/vertices/ImmediateState", "isRenderingLevel", "Z"));
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "normal", "Lorg/joml/Vector3f;"));
            c.add(new VarInsnNode(Opcodes.ALOAD, 0));
            c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "polygon", "Lnet/irisshaders/iris/vertices/BufferBuilderPolygonView;"));
            c.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "net/irisshaders/iris/pipeline/OalgoIrisRenderHelpers",
                "fillExtendedDataFast",
                "(J[JIIIIIIZLorg/joml/Vector3f;Lnet/irisshaders/iris/vertices/BufferBuilderPolygonView;)V",
                false));
            c.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        }

        // In iris$fillPerVertexData, collapse the 3 CapturedRenderingState.INSTANCE loads + 4 memPutShorts into writeEntityIds(addr).
        MethodNode mPerVtx = findMethod(cn, "iris$fillPerVertexData",
            "(FFFLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (mPerVtx != null) {
            boolean hasWrite = false;
            for (AbstractInsnNode n = mPerVtx.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode min && min.name.equals("writeEntityIds")) {
                    hasWrite = true;
                    break;
                }
            }
            if (!hasWrite) {
                AbstractInsnNode start = null;
                AbstractInsnNode end = null;
                for (AbstractInsnNode n = mPerVtx.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (start == null && n instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.LLOAD && vin.var == 5
                            && n.getNext() instanceof FieldInsnNode fin
                            && fin.owner.equals("net/irisshaders/iris/uniforms/CapturedRenderingState")
                            && fin.name.equals("INSTANCE")
                            && fin.getNext() instanceof MethodInsnNode min
                            && min.name.equals("getCurrentRenderedEntity")) {
                        start = n;
                    } else if (start != null && n.getOpcode() == Opcodes.RETURN) {
                        end = n;
                        break;
                    }
                }
                if (start != null && end != null) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.LLOAD, 5));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        "net/irisshaders/iris/pipeline/OalgoIrisRenderHelpers",
                        "writeEntityIds", "(J)V", false));
                    mPerVtx.instructions.insertBefore(start, rep);
                    AbstractInsnNode cur = start;
                    while (cur != end) {
                        AbstractInsnNode nxt = cur.getNext();
                        if (!(cur instanceof LabelNode) && !(cur instanceof FrameNode)) {
                            mPerVtx.instructions.remove(cur);
                        }
                        cur = nxt;
                    }
                    mPerVtx.localVariables = null;
                    changed = true;
                }
            }
        }
        return changed ? writeAndVerify(orig, cn) : orig;
    }

    // ---------- Wave-2: Iris VulkanPackResources bridge getters ----------
    private static byte[] patchIrisVulkanPackResources(byte[] orig) {
        ClassNode cn = readClass(orig);
        if (findMethod(cn, "oalgo$pack", "()Lnet/irisshaders/iris/samplers/PackSamplers;") != null) {
            return orig;
        }
        MethodNode mPack = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$pack",
            "()Lnet/irisshaders/iris/samplers/PackSamplers;", null, null);
        mPack.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mPack.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pack",
            "Lnet/irisshaders/iris/samplers/PackSamplers;"));
        mPack.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mPack);

        MethodNode mDesc = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$descriptors",
            "()Ljava/util/Map;", null, null);
        mDesc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mDesc.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "descriptors",
            "Ljava/util/Map;"));
        mDesc.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mDesc);

        MethodNode mRes = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$resolveImage",
            "(Lnet/irisshaders/iris/gl/sampler/SamplerHolder$TextureBinding$Resolved;)"
            + "Lnet/irisshaders/iris/vulkan/VulkanSamplerHeap$ImageSampler;", null, null);
        mRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mRes.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "resolve",
            "(Lnet/irisshaders/iris/gl/sampler/SamplerHolder$TextureBinding$Resolved;)"
            + "Lnet/irisshaders/iris/vulkan/VulkanSamplerHeap$ImageSampler;", false));
        mRes.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mRes);

        return writeAndVerify(orig, cn);
    }

    // ---------- Wave-2: Iris VulkanShaderBindings.bind zero-alloc flat cache ----------
    private static byte[] patchIrisVulkanShaderBindings(byte[] orig) {
        ClassNode cn = readClass(orig);
        if (hasField(cn, "oalgo$cachedHeap")) return orig;
        int acc = Opcodes.ACC_PUBLIC | Opcodes.ACC_TRANSIENT;
        cn.fields.add(new FieldNode(acc, "oalgo$cachedHeap", "Lnet/irisshaders/iris/vulkan/VulkanSamplerHeap;", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$allBindings", "[Lnet/irisshaders/iris/samplers/ProgramSamplers$SamplerBinding;", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$allSlots", "[Lnet/irisshaders/iris/samplers/SamplerHeapLayout$Slot;", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$allDesc", "[Lnet/irisshaders/iris/samplers/SamplerBindingPlan$DescriptorIndices;", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$allDrawIdx", "[I", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$drawSlotsArr", "[Lnet/irisshaders/iris/samplers/SamplerHeapLayout$Slot;", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$drawSlotBindings", "[I", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$drawSlotArrayElems", "[I", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$drawResArr", "[Lnet/irisshaders/iris/pipeline/transform/ShaderResourceLayout$Descriptor;", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$drawResTypes", "[I", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$drawEntries", "[Lnet/irisshaders/iris/vulkan/VulkanSamplerHeap$Entry;", null, null));

        MethodNode mBind = requireMethod(cn, "bind",
            "(Lorg/lwjgl/vulkan/VkCommandBuffer;JILnet/irisshaders/iris/uniforms/buffer/DrawUniforms;)V");
        mBind.instructions.clear();
        mBind.tryCatchBlocks.clear();
        mBind.localVariables = null;
        InsnList c = mBind.instructions;
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pack", "Lnet/irisshaders/iris/vulkan/VulkanPackResources;"));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "resources", "Lnet/irisshaders/iris/samplers/ProgramSamplers;"));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "storageImages", "[I"));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "drawSlots", "Ljava/util/List;"));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "drawResources", "Ljava/util/List;"));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "drawLayout", "J"));
        c.add(new VarInsnNode(Opcodes.ALOAD, 1));
        c.add(new VarInsnNode(Opcodes.LLOAD, 2));
        c.add(new VarInsnNode(Opcodes.ILOAD, 4));
        c.add(new VarInsnNode(Opcodes.ALOAD, 5));
        c.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "net/irisshaders/iris/vulkan/OalgoVulkanBindHelper",
            "bindFast",
            "(Lnet/irisshaders/iris/vulkan/VulkanShaderBindings;"
            + "Lnet/irisshaders/iris/vulkan/VulkanPackResources;"
            + "Lnet/irisshaders/iris/samplers/ProgramSamplers;"
            + "[ILjava/util/List;Ljava/util/List;J"
            + "Lorg/lwjgl/vulkan/VkCommandBuffer;JI"
            + "Lnet/irisshaders/iris/uniforms/buffer/DrawUniforms;)V",
            false));
        c.add(new InsnNode(Opcodes.RETURN));
        return writeAndVerify(orig, cn);
    }

    // ---------- Wave-2: Iris IrisDhProgram.drawBatch ----------
    private static byte[] patchIrisDhProgram(byte[] orig) {
        ClassNode cn = readClass(orig);
        if (hasField(cn, "oalgo$passSize")) return orig;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$passSize", "Lorg/joml/Vector2i;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$dhOffs", "[I", null, null));

        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name)) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.RETURN) {
                        InsnList init = new InsnList();
                        init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        init.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector2i"));
                        init.add(new InsnNode(Opcodes.DUP));
                        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector2i", "<init>", "()V", false));
                        init.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$passSize", "Lorg/joml/Vector2i;"));
                        init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        init.add(new InsnNode(Opcodes.ICONST_3));
                        init.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
                        for (int k = 0; k < 3; k++) {
                            init.add(new InsnNode(Opcodes.DUP));
                            init.add(new InsnNode(Opcodes.ICONST_0 + k));
                            init.add(new IntInsnNode(Opcodes.BIPUSH, -2));
                            init.add(new InsnNode(Opcodes.IASTORE));
                        }
                        init.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$dhOffs", "[I"));
                        mn.instructions.insertBefore(n, init);
                    }
                }
            }
        }

        MethodNode mDraw = requireMethod(cn, "drawBatch", "(Ljava/util/List;)V");
        mDraw.instructions.clear();
        mDraw.tryCatchBlocks.clear();
        mDraw.localVariables = null;
        InsnList c = mDraw.instructions;
        c.add(new VarInsnNode(Opcodes.ALOAD, 1));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "name", "Ljava/lang/String;"));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "uniforms", "Lnet/irisshaders/iris/uniforms/buffer/DrawUniforms;"));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "framebuffer", "Lnet/irisshaders/iris/targets/RenderFramebuffer;"));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pipeline", "Lnet/irisshaders/iris/backend/GraphicsPipeline;"));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$passSize", "Lorg/joml/Vector2i;"));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$dhOffs", "[I"));
        c.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "net/irisshaders/iris/pipeline/OalgoIrisRenderHelpers",
            "drawBatchFast",
            "(Ljava/util/List;Ljava/lang/String;Lnet/irisshaders/iris/uniforms/buffer/DrawUniforms;"
            + "Lnet/irisshaders/iris/targets/RenderFramebuffer;Lnet/irisshaders/iris/backend/GraphicsPipeline;"
            + "Lorg/joml/Vector2i;[I)V",
            false));
        c.add(new InsnNode(Opcodes.RETURN));
        return writeAndVerify(orig, cn);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    // ---------- 3i. Iris WorldRenderPass cached gameTime & frameCounter ----------
    private static byte[] patchIrisWorldRenderPass(byte[] orig) {
        ClassNode cn = readClass(orig);
        if (hasField(cn, "oalgo$gameTime")) return orig;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$gameTime", "J", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$frameCounter", "J", null, null));

        MethodNode mInit = requireMethod(cn, "<init>",
            "(Lnet/irisshaders/iris/pipeline/IrisRenderingPipeline;"
            + "Lnet/irisshaders/iris/backend/WorldPassCommands;"
            + "Lcom/mojang/renderpearl/api/commands/RenderPass$RenderArea;"
            + "Lcom/mojang/renderpearl/api/textures/GpuTextureView;"
            + "Lnet/irisshaders/iris/targets/WorldRenderTargets$Phase;)V");
        for (AbstractInsnNode n = mInit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                LabelNode lHasLevel = new LabelNode();
                LabelNode lStoreTime = new LabelNode();
                InsnList init = new InsnList();
                init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                init.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
                init.add(new FieldInsnNode(Opcodes.GETFIELD,
                    "net/minecraft/client/Minecraft", "level",
                    "Lnet/minecraft/client/multiplayer/ClientLevel;"));
                init.add(new InsnNode(Opcodes.DUP));
                init.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasLevel));
                init.add(new InsnNode(Opcodes.POP));
                init.add(new InsnNode(Opcodes.LCONST_0));
                init.add(new JumpInsnNode(Opcodes.GOTO, lStoreTime));
                init.add(lHasLevel);
                init.add(new FrameNode(Opcodes.F_FULL, 6,
                    new Object[]{cn.name,
                        "net/irisshaders/iris/pipeline/IrisRenderingPipeline",
                        "net/irisshaders/iris/backend/WorldPassCommands",
                        "com/mojang/renderpearl/api/commands/RenderPass$RenderArea",
                        "com/mojang/renderpearl/api/textures/GpuTextureView",
                        "net/irisshaders/iris/targets/WorldRenderTargets$Phase"},
                    2, new Object[]{cn.name, "net/minecraft/client/multiplayer/ClientLevel"}));
                init.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/client/multiplayer/ClientLevel", "getGameTime", "()J", false));
                init.add(lStoreTime);
                init.add(new FrameNode(Opcodes.F_FULL, 6,
                    new Object[]{cn.name,
                        "net/irisshaders/iris/pipeline/IrisRenderingPipeline",
                        "net/irisshaders/iris/backend/WorldPassCommands",
                        "com/mojang/renderpearl/api/commands/RenderPass$RenderArea",
                        "com/mojang/renderpearl/api/textures/GpuTextureView",
                        "net/irisshaders/iris/targets/WorldRenderTargets$Phase"},
                    2, new Object[]{cn.name, Opcodes.LONG}));
                init.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$gameTime", "J"));
                init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                init.add(new FieldInsnNode(Opcodes.GETSTATIC,
                    "net/irisshaders/iris/uniforms/SystemTimeUniforms", "COUNTER",
                    "Lnet/irisshaders/iris/uniforms/SystemTimeUniforms$FrameCounter;"));
                init.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "net/irisshaders/iris/uniforms/SystemTimeUniforms$FrameCounter", "getAsInt", "()I", false));
                init.add(new InsnNode(Opcodes.I2L));
                init.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$frameCounter", "J"));
                mInit.instructions.insertBefore(n, init);
            }
        }

        // In beforeDraw(), replace the tail `Minecraft.getInstance().level ... ExtendedShader.apply(...)`
        // sequence starting from `invokestatic Minecraft.getInstance()` right before `getGameTime()`/COUNTER.
        MethodNode mDraw = requireMethod(cn, "beforeDraw", "()V");
        AbstractInsnNode mcCall = null;
        MethodInsnNode applyCall = null;
        for (AbstractInsnNode n = mDraw.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min
                    && min.owner.equals("net/minecraft/client/Minecraft")
                    && min.name.equals("getInstance")) {
                mcCall = n;
            } else if (n instanceof MethodInsnNode min
                    && min.owner.equals("net/irisshaders/iris/pipeline/programs/ExtendedShader")
                    && min.name.equals("apply")) {
                applyCall = min;
                break;
            }
        }
        if (mcCall != null && applyCall != null) {
            // Find `getGameTime` and `COUNTER` inside [mcCall, applyCall]
            // Replace `aload_1; ifnonnull ... getGameTime` -> `aload_0; getfield oalgo$gameTime`
            // and `getstatic COUNTER; invokevirtual getAsInt; i2l` -> `aload_0; getfield oalgo$frameCounter`.
            boolean gotTime = false;
            boolean gotFrame = false;
            for (AbstractInsnNode n = mcCall; n != null && n != applyCall; ) {
                AbstractInsnNode next = n.getNext();
                if (!gotTime && n instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ALOAD && vin.var == 1
                        && n.getNext() instanceof JumpInsnNode jin && jin.getOpcode() == Opcodes.IFNONNULL) {
                    // Skip until the matching `invokevirtual ClientLevel.getGameTime` + its target label
                    AbstractInsnNode scan = n;
                    while (scan != null && scan != applyCall && !(scan instanceof MethodInsnNode min
                            && min.name.equals("getGameTime"))) {
                        scan = scan.getNext();
                    }
                    if (scan != null && scan != applyCall) {
                        AbstractInsnNode afterTime = scan.getNext();
                        // Remove [n..scan], insert `ALOAD 0; GETFIELD oalgo$gameTime`
                        AbstractInsnNode cur = n;
                        while (cur != afterTime) {
                            AbstractInsnNode cn2 = cur.getNext();
                            mDraw.instructions.remove(cur);
                            cur = cn2;
                        }
                        InsnList lt = new InsnList();
                        lt.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        lt.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$gameTime", "J"));
                        mDraw.instructions.insertBefore(afterTime, lt);
                        // Also drop any orphaned FrameNode right at afterTime (now stack has exact LONG without branch!)
                        if (afterTime instanceof LabelNode && afterTime.getNext() instanceof FrameNode fn) {
                            mDraw.instructions.remove(fn);
                        }
                        next = afterTime;
                        gotTime = true;
                        n = next;
                        continue;
                    }
                }
                if (!gotFrame && n instanceof FieldInsnNode fin
                        && fin.getOpcode() == Opcodes.GETSTATIC
                        && fin.name.equals("COUNTER")) {
                    AbstractInsnNode mGetNode = nextReal(n.getNext());
                    AbstractInsnNode i2l = mGetNode != null ? nextReal(mGetNode.getNext()) : null;
                    if (mGetNode instanceof MethodInsnNode mGet
                            && mGet.name.equals("getAsInt")
                            && i2l != null
                            && i2l.getOpcode() == Opcodes.I2L) {
                        next = i2l.getNext();
                        InsnList lf = new InsnList();
                        lf.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        lf.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$frameCounter", "J"));
                        mDraw.instructions.insertBefore(n, lf);
                        mDraw.instructions.remove(n);
                        mDraw.instructions.remove(mGet);
                        mDraw.instructions.remove(i2l);
                        gotFrame = true;
                        n = next;
                        continue;
                    }
                }
                n = next;
            }
            // Drop the now-unused `Minecraft.getInstance().level; astore 1` and shrink
            // subsequent F_FULL frames that still listed ClientLevel in slot 1.
            if (gotTime) {
                AbstractInsnNode n1 = mcCall.getNext(); // getfield level
                AbstractInsnNode n2 = n1 != null ? n1.getNext() : null; // astore 1
                if (n1 instanceof FieldInsnNode fin && fin.name.equals("level")
                        && n2 instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ASTORE && vin.var == 1) {
                    AbstractInsnNode scan = n2.getNext();
                    mDraw.instructions.remove(mcCall);
                    mDraw.instructions.remove(n1);
                    mDraw.instructions.remove(n2);
                    for (; scan != null; ) {
                        AbstractInsnNode sn = scan.getNext();
                        if (scan instanceof FrameNode fn
                                && fn.type == Opcodes.F_FULL
                                && fn.local != null
                                && fn.local.size() == 2
                                && cn.name.equals(fn.local.get(0))
                                && "net/minecraft/client/multiplayer/ClientLevel".equals(fn.local.get(1))) {
                            Object[] stackCopy = fn.stack != null ? fn.stack.toArray() : new Object[0];
                            mDraw.instructions.set(fn, new FrameNode(
                                Opcodes.F_FULL, 1, new Object[]{cn.name}, stackCopy.length, stackCopy));
                        }
                        scan = sn;
                    }
                }
            }
        }
        return writeAndVerify(orig, cn);
    }

    // ---------- 3j. Iris VulkanTextureState ----------
    private static byte[] patchIrisVulkanTextureState(byte[] orig) {
        ClassNode cn = readClass(orig);
        if (hasField(cn, "oalgo$flushTmp")) return orig;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
            "oalgo$flushTmp", "Ljava/util/ArrayList;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
            "oalgo$singleView", "Ljava/util/ArrayList;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT,
            "oalgo$anyClearMatched", "Z", null, null));

        MethodNode mInit = requireMethod(cn, "<init>", "()V");
        for (AbstractInsnNode n = mInit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList init = new InsnList();
                init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                init.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                init.add(new InsnNode(Opcodes.DUP));
                init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                init.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$flushTmp", "Ljava/util/ArrayList;"));
                init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                init.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                init.add(new InsnNode(Opcodes.DUP));
                init.add(new InsnNode(Opcodes.ICONST_1));
                init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
                init.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$singleView", "Ljava/util/ArrayList;"));
                mInit.instructions.insertBefore(n, init);
            }
        }

        // Rewrite flush() with zero ArrayList / List.of allocations
        MethodNode mFlush = requireMethod(cn, "flush", "()V");
        mFlush.instructions.clear();
        mFlush.tryCatchBlocks.clear();
        mFlush.localVariables = null;
        LabelNode lHasClears = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        InsnList fl = mFlush.instructions;
        fl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "clears",
            "Lit/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap;"));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "it/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap", "isEmpty", "()Z", false));
        fl.add(new JumpInsnNode(Opcodes.IFEQ, lHasClears));
        fl.add(new InsnNode(Opcodes.RETURN));

        fl.add(lHasClears);
        fl.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$flushTmp", "Ljava/util/ArrayList;"));
        fl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "clears",
            "Lit/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap;"));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "it/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap", "values",
            "()Lit/unimi/dsi/fastutil/objects/ObjectCollection;", false));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "addAll",
            "(Ljava/util/Collection;)Z", false));
        fl.add(new InsnNode(Opcodes.POP));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "clears",
            "Lit/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap;"));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "it/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap", "clear", "()V", false));

        fl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$singleView", "Ljava/util/ArrayList;"));
        fl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        fl.add(new InsnNode(Opcodes.ICONST_0));
        fl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        fl.add(new VarInsnNode(Opcodes.ISTORE, 4));

        fl.add(lLoop);
        fl.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{cn.name, "java/util/ArrayList", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        fl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        fl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        fl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        fl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/irisshaders/iris/vulkan/VulkanTextureState$Clear"));
        fl.add(new VarInsnNode(Opcodes.ASTORE, 5));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/irisshaders/iris/vulkan/VulkanTextureState$Clear", "view",
            "()Lcom/mojang/renderpearl/api/textures/GpuTextureView;", false));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        fl.add(new InsnNode(Opcodes.POP));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/irisshaders/iris/vulkan/VulkanTextureState$Clear", "color",
            "()Lorg/joml/Vector4fc;", false));
        fl.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "net/irisshaders/iris/vulkan/VulkanTextureOps", "clearColors",
            "(Ljava/util/List;Lorg/joml/Vector4fc;)V", false));
        fl.add(new IincInsnNode(3, 1));
        fl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        fl.add(lDone);
        fl.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
        fl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
        fl.add(new InsnNode(Opcodes.RETURN));

        // In takeClears(): short-circuit before `new ArrayList(attachments.size())` if zero keys matched!
        // Uses instance field oalgo$anyClearMatched so compressed F_APPEND/F_CHOP frames stay untouched.
        MethodNode mTake = requireMethod(cn, "takeClears",
            "(Lcom/mojang/renderpearl/api/commands/RenderPassDescriptor;)Lcom/mojang/renderpearl/api/commands/RenderPassDescriptor;");
        AbstractInsnNode afterEmptyRet = null;
        MethodInsnNode containsCall = null;
        TypeInsnNode newArr = null;
        for (AbstractInsnNode n = mTake.instructions.getFirst(); n != null; n = n.getNext()) {
            if (afterEmptyRet == null && n.getOpcode() == Opcodes.ARETURN) {
                afterEmptyRet = n.getNext();
            } else if (containsCall == null && n instanceof MethodInsnNode min && min.name.equals("containsKey")) {
                containsCall = min;
            } else if (newArr == null && n instanceof TypeInsnNode tin
                    && tin.getOpcode() == Opcodes.NEW && tin.desc.equals("java/util/ArrayList")) {
                newArr = tin;
                break;
            }
        }
        if (afterEmptyRet != null && containsCall != null && newArr != null
                && containsCall.getNext() instanceof JumpInsnNode jinContains
                && jinContains.getOpcode() == Opcodes.IFEQ) {
            InsnList z = new InsnList();
            z.add(new VarInsnNode(Opcodes.ALOAD, 0));
            z.add(new InsnNode(Opcodes.ICONST_0));
            z.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$anyClearMatched", "Z"));
            AbstractInsnNode anchor = afterEmptyRet;
            while (anchor instanceof LabelNode || anchor instanceof LineNumberNode) {
                AbstractInsnNode nxt = anchor.getNext();
                if (nxt instanceof FrameNode fn) {
                    anchor = fn;
                    break;
                }
                if (nxt instanceof LabelNode || nxt instanceof LineNumberNode) {
                    anchor = nxt;
                } else {
                    break;
                }
            }
            if (anchor instanceof FrameNode fn) {
                mTake.instructions.insert(fn, z);
            } else {
                // Ensure a StackMapTable frame exists at the jump target right after ARETURN.
                mTake.instructions.insertBefore(afterEmptyRet, new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mTake.instructions.insertBefore(afterEmptyRet, z);
            }
            InsnList setOne = new InsnList();
            setOne.add(new VarInsnNode(Opcodes.ALOAD, 0));
            setOne.add(new InsnNode(Opcodes.ICONST_1));
            setOne.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$anyClearMatched", "Z"));
            mTake.instructions.insert(jinContains, setOne);
            LabelNode lNeedRebuild = new LabelNode();
            InsnList early = new InsnList();
            early.add(new VarInsnNode(Opcodes.ALOAD, 0));
            early.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$anyClearMatched", "Z"));
            early.add(new JumpInsnNode(Opcodes.IFNE, lNeedRebuild));
            early.add(new VarInsnNode(Opcodes.ALOAD, 1));
            early.add(new InsnNode(Opcodes.ARETURN));
            early.add(lNeedRebuild);
            early.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mTake.instructions.insertBefore(newArr, early);
        }
        return writeAndVerify(orig, cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path dir = Path.of(args[1]);
        if (mode.equals("verify-dir")) {
            try (var stream = Files.walk(dir)) {
                List<Path> files = stream.filter(p -> p.toString().endsWith(".class")).sorted().toList();
                for (Path p : files) {
                    verifyExisting(Files.readAllBytes(p), p.toString());
                }
            }
            return;
        }
        // mode = patch-dir: reads *.class inside dir/<rel> and overwrites with patched+verified bytes
        Map<String, java.util.function.Function<byte[], byte[]>> handlers = new LinkedHashMap<>();
        handlers.put("quark/ConvulsionMatrixConfig.class", PatchOptRender::patchConvulsionMatrixConfig);
        handlers.put("quark/GreenerGrassClient.class", PatchOptRender::patchGreenerGrassClient);
        handlers.put("quark/BiomeMixin.class", PatchOptRender::patchQuarkBiomeMixin);
        handlers.put("quark/MixinTBTheEndBiomeSource.class", PatchOptRender::patchBiolithCancelGetBiome);
        handlers.put("sodium/ColorProviderRegistry.class", PatchOptRender::patchColorProviderRegistry);
        handlers.put("sodium/BlockRenderer.class", PatchOptRender::patchSodiumBlockRenderer);
        handlers.put("iris/MixinBlockRenderer.class", b -> patchIrisOverrideBlock(b, true));
        handlers.put("iris/MixinDefaultFluidRenderer.class", b -> patchIrisOverrideBlock(b, false));
        handlers.put("iris/MixinChunkMeshBuildTask.class", PatchOptRender::patchIrisChunkMeshBuildTask);
        handlers.put("iris/MixinRenderSectionManagerShadow.class", PatchOptRender::patchIrisRenderSectionManagerShadow);
        handlers.put("iris/MixinDefaultChunkRenderer.class", PatchOptRender::patchIrisDefaultChunkRenderer);
        handlers.put("iris/MixinVulkanCommandEncoder.class", PatchOptRender::patchIrisVulkanCommandEncoder);
        handlers.put("iris/MixinWorldUniforms.class", PatchOptRender::patchIrisWorldUniforms);
        handlers.put("iris/IrisPipelines.class", PatchOptRender::patchIrisPipelines);
        handlers.put("iris/ShadowRenderer.class", PatchOptRender::patchIrisShadowRenderer);
        handlers.put("iris/WorldRenderPass.class", PatchOptRender::patchIrisWorldRenderPass);
        handlers.put("iris/VulkanTextureState.class", PatchOptRender::patchIrisVulkanTextureState);
        handlers.put("iris/MixinBufferBuilder.class", PatchOptRender::patchIrisMixinBufferBuilder);
        handlers.put("iris/VulkanPackResources.class", PatchOptRender::patchIrisVulkanPackResources);
        handlers.put("iris/VulkanShaderBindings.class", PatchOptRender::patchIrisVulkanShaderBindings);
        handlers.put("iris/IrisDhProgram.class", PatchOptRender::patchIrisDhProgram);

        for (var e : handlers.entrySet()) {
            Path p = dir.resolve(e.getKey());
            if (!Files.exists(p)) continue;
            byte[] in = Files.readAllBytes(p);
            byte[] out = e.getValue().apply(in);
            Files.write(p, out);
            System.out.println("VERIFIED " + e.getKey() + " (" + in.length + " -> " + out.length + " B)");
        }
    }
}
"""


def _png_resize_512(raw: bytes) -> bytes | None:
    """Deterministically resize a 1024x1024 PNG to 512x512. Returns None if already <=512."""
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        return None
    w, h = struct.unpack(">II", raw[16:24])
    if w <= 512 and h <= 512:
        return None
    try:
        from PIL import Image  # type: ignore

        with Image.open(io.BytesIO(raw)) as im:
            im = im.convert("RGBA") if im.mode in ("RGBA", "LA", "P") else im.convert("RGB")
            resized = im.resize((512, 512), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            resized.save(buf, format="PNG", optimize=True, compress_level=9)
            return buf.getvalue()
    except ImportError:
        return _png_resize_2x_pure(raw)


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _png_resize_2x_pure(raw: bytes) -> bytes | None:
    """Pure-stdlib 2x2 box-downsample fallback for 8-bit RGB/RGBA PNGs."""
    pos = 8
    idat = bytearray()
    ihdr = None
    while pos < len(raw):
        length = struct.unpack(">I", raw[pos : pos + 4])[0]
        ctype = raw[pos + 4 : pos + 8]
        data = raw[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", data)
        elif ctype == b"IDAT":
            idat.extend(data)
        elif ctype == b"IEND":
            break
    if ihdr is None:
        return None
    w, h, depth, ctype, comp, filt, interlace = ihdr
    if depth != 8 or comp != 0 or filt != 0 or interlace != 0 or ctype not in (2, 6):
        return None
    if w % 2 != 0 or h % 2 != 0:
        return None
    bpp = 3 if ctype == 2 else 4
    stride = w * bpp
    decomp = zlib.decompress(bytes(idat))
    rows: list[bytearray] = []
    off = 0
    for y in range(h):
        ftype = decomp[off]
        off += 1
        row = bytearray(decomp[off : off + stride])
        off += stride
        prev = rows[y - 1] if y > 0 else None
        if ftype == 1:
            for x in range(bpp, stride):
                row[x] = (row[x] + row[x - bpp]) & 0xFF
        elif ftype == 2 and prev is not None:
            for x in range(stride):
                row[x] = (row[x] + prev[x]) & 0xFF
        elif ftype == 3:
            for x in range(stride):
                a = row[x - bpp] if x >= bpp else 0
                b = prev[x] if prev is not None else 0
                row[x] = (row[x] + ((a + b) >> 1)) & 0xFF
        elif ftype == 4:
            for x in range(stride):
                a = row[x - bpp] if x >= bpp else 0
                b = prev[x] if prev is not None else 0
                c = prev[x - bpp] if (prev is not None and x >= bpp) else 0
                row[x] = (row[x] + _paeth(a, b, c)) & 0xFF
        rows.append(row)

    nw, nh = w // 2, h // 2
    out_raw = bytearray()
    for y in range(nh):
        out_raw.append(0)
        r0, r1 = rows[y * 2], rows[y * 2 + 1]
        for x in range(nw):
            b0 = x * 2 * bpp
            b1 = b0 + bpp
            for ch in range(bpp):
                out_raw.append((r0[b0 + ch] + r0[b1 + ch] + r1[b0 + ch] + r1[b1 + ch] + 2) >> 2)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    new_ihdr = struct.pack(">IIBBBBB", nw, nh, 8, ctype, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", new_ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(out_raw), level=9))
        + chunk(b"IEND", b"")
    )


def _rewrite_zip_bytes(src_bytes: bytes, replacements: dict[str, bytes], additions: dict[str, bytes]) -> bytes:
    """Rewrite a nested jar in-memory, stripping signatures and keeping entry compression."""
    out_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(src_bytes), "r") as zin:
        with zipfile.ZipFile(out_buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = additions.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.extra = b""
                ctype = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                zi.compress_type = ctype
                zout.writestr(zi, data, compress_type=ctype)
            for name, data in sorted(additions.items()):
                if name in seen:
                    continue
                zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED)
    out = out_buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out), "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt nested jar entry: {bad}")
    return out


def _rewrite_jar_with_additions(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    """Rewrite a JAR atomically, stripping signatures, preserving ZIP_STORED on nested jarjar/*.jar."""
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                seen: set[str] = set()
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = additions.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    zi.external_attr = info.external_attr
                    zi.internal_attr = info.internal_attr
                    zi.create_system = info.create_system
                    zi.comment = info.comment
                    zi.extra = b"" if (info.filename in replacements or info.filename in additions) else info.extra
                    force_store = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                    if force_store or info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        zi.compress_type = zipfile.ZIP_STORED
                        zi.file_size = len(data)
                        zi.compress_size = len(data)
                        zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    else:
                        zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zi.compress_type)
                for name, data in sorted(additions.items()):
                    if name in seen:
                        continue
                    zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _check_status(mods_dir: Path) -> tuple[bool, list[str]]:
    """Fast read-only status check across the 3 target JARs."""
    pending: list[str] = []
    q_path = mods_dir / QUARK_JAR
    s_path = mods_dir / SODIUM_JAR
    i_path = mods_dir / IRIS_JAR
    for p in (q_path, s_path, i_path):
        if not p.is_file():
            raise FileNotFoundError(f"Missing required JAR: {p}")

    with zipfile.ZipFile(q_path, "r") as z:
        if MARKER_QUARK not in z.namelist() or z.read(MARKER_QUARK) != MARKER_VERSION:
            pending.append(QUARK_JAR)
        else:
            for p_entry in PANORAMA_ENTRIES:
                if p_entry in z.namelist():
                    raw = z.read(p_entry)
                    if raw[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", raw[16:24])[0] > 512:
                        pending.append(f"{QUARK_JAR}:{p_entry}")
                        break

    with zipfile.ZipFile(s_path, "r") as z:
        if MARKER_SODIUM not in z.namelist() or z.read(MARKER_SODIUM) != MARKER_VERSION:
            pending.append(SODIUM_JAR)
        else:
            info = z.getinfo(SODIUM_INNER_JAR)
            if info.compress_type != zipfile.ZIP_STORED:
                pending.append(f"{SODIUM_JAR}:inner-not-stored")

    with zipfile.ZipFile(i_path, "r") as z:
        if MARKER_IRIS not in z.namelist() or z.read(MARKER_IRIS) != MARKER_VERSION_IRIS:
            pending.append(IRIS_JAR)

    return (len(pending) == 0, pending)


def _compile_helpers_and_patcher(work: Path, javac: str, asm_cp: str) -> tuple[dict[str, bytes], Path]:
    stub_src = work / "stubs"
    stub_out = work / "stub_cls"
    helper_src = work / "helpers"
    helper_out = work / "helper_cls"
    patcher_dir = work / "patcher"
    for d in (stub_src, stub_out, helper_src, helper_out, patcher_dir):
        d.mkdir(parents=True, exist_ok=True)

    stub_files: list[str] = []
    for rel, code in STUB_SOURCES.items():
        fp = stub_src / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(code.lstrip("\n"), encoding="utf-8")
        stub_files.append(str(fp))
    subprocess.run([javac, "--release", "25", "-d", str(stub_out)] + stub_files, check=True)

    helper_files: list[str] = []
    for rel, code in HELPER_SOURCES.items():
        fp = helper_src / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(code.lstrip("\n"), encoding="utf-8")
        helper_files.append(str(fp))
    subprocess.run(
        [javac, "--release", "25", "-cp", str(stub_out), "-d", str(helper_out)] + helper_files,
        check=True,
    )
    compiled_helpers: dict[str, bytes] = {}
    for p in sorted(helper_out.rglob("*.class")):
        rel = p.relative_to(helper_out).as_posix()
        compiled_helpers[rel] = p.read_bytes()

    patcher_java = patcher_dir / "PatchOptRender.java"
    patcher_java.write_text(ASM_PATCHER_JAVA.lstrip("\n"), encoding="utf-8")
    subprocess.run([javac, "--release", "25", "-cp", asm_cp, "-d", str(patcher_dir), str(patcher_java)], check=True)
    return compiled_helpers, patcher_dir


def _apply_all(mods_dir: Path, asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    work = Path(tempfile.mkdtemp(prefix="oalgo_opt_render_"))
    try:
        helpers, patcher_dir = _compile_helpers_and_patcher(work, javac, asm_cp)
        stage = work / "cls"
        for sub in ("quark", "sodium", "iris"):
            (stage / sub).mkdir(parents=True, exist_ok=True)

        # Verify freshly compiled helpers with CheckClassAdapter + BasicVerifier
        hdir = work / "helper_cls"
        subprocess.run([java, "-cp", f"{patcher_dir}{os.pathsep}{asm_cp}", "PatchOptRender", "verify-dir", str(hdir)], check=True)

        q_path = mods_dir / QUARK_JAR
        s_path = mods_dir / SODIUM_JAR
        i_path = mods_dir / IRIS_JAR

        q_map = {
            "quark/ConvulsionMatrixConfig.class": "org/violetmoon/quark/base/config/type/ConvulsionMatrixConfig.class",
            "quark/GreenerGrassClient.class": "org/violetmoon/quark/content/client/module/GreenerGrassModule$Client.class",
            "quark/BiomeMixin.class": "org/violetmoon/quark/mixin/mixins/client/BiomeMixin.class",
            "quark/MixinTBTheEndBiomeSource.class": "com/terraformersmc/biolith/impl/mixin/MixinTBTheEndBiomeSource.class",
        }
        s_map = {
            "sodium/ColorProviderRegistry.class": "net/caffeinemc/mods/sodium/client/model/color/ColorProviderRegistry.class",
            "sodium/BlockRenderer.class": "net/caffeinemc/mods/sodium/client/render/chunk/compile/pipeline/BlockRenderer.class",
        }
        i_map = {
            "iris/MixinBlockRenderer.class": "net/irisshaders/iris/compat/sodium/mixin/MixinBlockRenderer.class",
            "iris/MixinDefaultFluidRenderer.class": "net/irisshaders/iris/compat/sodium/mixin/MixinDefaultFluidRenderer.class",
            "iris/MixinChunkMeshBuildTask.class": "net/irisshaders/iris/compat/sodium/mixin/MixinChunkMeshBuildTask.class",
            "iris/MixinRenderSectionManagerShadow.class": "net/irisshaders/iris/compat/sodium/mixin/MixinRenderSectionManagerShadow.class",
            "iris/MixinDefaultChunkRenderer.class": "net/irisshaders/iris/compat/sodium/mixin/MixinDefaultChunkRenderer.class",
            "iris/MixinVulkanCommandEncoder.class": "net/irisshaders/iris/mixin/MixinVulkanCommandEncoder.class",
            "iris/MixinWorldUniforms.class": "net/irisshaders/iris/mixin/MixinWorldUniforms.class",
            "iris/IrisPipelines.class": "net/irisshaders/iris/pipeline/IrisPipelines.class",
            "iris/ShadowRenderer.class": "net/irisshaders/iris/shadows/ShadowRenderer.class",
            "iris/WorldRenderPass.class": "net/irisshaders/iris/pipeline/WorldRenderPass.class",
            "iris/VulkanTextureState.class": "net/irisshaders/iris/vulkan/VulkanTextureState.class",
            "iris/MixinBufferBuilder.class": "net/irisshaders/iris/mixin/vertices/MixinBufferBuilder.class",
            "iris/VulkanPackResources.class": "net/irisshaders/iris/vulkan/VulkanPackResources.class",
            "iris/VulkanShaderBindings.class": "net/irisshaders/iris/vulkan/VulkanShaderBindings.class",
            "iris/IrisDhProgram.class": "net/irisshaders/iris/compat/dh/IrisDhProgram.class",
        }

        with zipfile.ZipFile(q_path, "r") as zq:
            for local_rel, entry in q_map.items():
                (stage / local_rel).write_bytes(zq.read(entry))
        with zipfile.ZipFile(s_path, "r") as zs:
            inner_raw = zs.read(SODIUM_INNER_JAR)
        with zipfile.ZipFile(io.BytesIO(inner_raw), "r") as zsn:
            for local_rel, entry in s_map.items():
                (stage / local_rel).write_bytes(zsn.read(entry))
        with zipfile.ZipFile(i_path, "r") as zi:
            for local_rel, entry in i_map.items():
                (stage / local_rel).write_bytes(zi.read(entry))

        subprocess.run(
            [java, "-cp", f"{patcher_dir}{os.pathsep}{asm_cp}", "PatchOptRender", "patch-dir", str(stage)],
            check=True,
        )

        # 1) Apply Quark-Suite-26.4.jar
        q_repl: dict[str, bytes] = {entry: (stage / local_rel).read_bytes() for local_rel, entry in q_map.items()}
        q_saved_bytes = 0
        with zipfile.ZipFile(q_path, "r") as zq:
            for p_entry in PANORAMA_ENTRIES:
                if p_entry in zq.namelist():
                    orig_png = zq.read(p_entry)
                    resized = _png_resize_512(orig_png)
                    if resized is not None and len(resized) < len(orig_png):
                        q_repl[p_entry] = resized
                        q_saved_bytes += len(orig_png) - len(resized)
        q_add: dict[str, bytes] = {
            k: v for k, v in helpers.items() if k.startswith("org/violetmoon/")
        }
        q_add[MARKER_QUARK] = MARKER_VERSION
        _rewrite_jar_with_additions(q_path, q_repl, q_add)
        print(f"PATCHED {QUARK_JAR} sha256={sha256_file(q_path)} panorama_saved={q_saved_bytes:,}B")

        # 2) Apply Sodium-Suite-26.4.jar (nested jarjar preserved ZIP_STORED)
        s_repl: dict[str, bytes] = {entry: (stage / local_rel).read_bytes() for local_rel, entry in s_map.items()}
        s_add: dict[str, bytes] = {
            k: v for k, v in helpers.items() if k.startswith("net/caffeinemc/")
        }
        new_inner = _rewrite_zip_bytes(inner_raw, s_repl, s_add)
        _rewrite_jar_with_additions(s_path, {SODIUM_INNER_JAR: new_inner}, {MARKER_SODIUM: MARKER_VERSION})
        print(f"PATCHED {SODIUM_JAR} sha256={sha256_file(s_path)} inner_len={len(new_inner):,}B")

        # 3) Apply iris-neoforge-1.12.5+mc26.4.1.jar
        i_repl: dict[str, bytes] = {entry: (stage / local_rel).read_bytes() for local_rel, entry in i_map.items()}
        i_add: dict[str, bytes] = {
            k: v for k, v in helpers.items() if k.startswith("net/irisshaders/")
        }
        i_add[MARKER_IRIS] = MARKER_VERSION_IRIS
        _rewrite_jar_with_additions(i_path, i_repl, i_add)
        print(f"PATCHED {IRIS_JAR} sha256={sha256_file(i_path)}")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="MC 26.4 Sodium/Iris/Quark render, color-provider, and Vulkan optimizer."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if up to date, 1 if pending.")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    parser.add_argument("--mods", type=Path, required=True, help="Directory containing the 3 target JARs.")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9.x JARs.")
    args = parser.parse_args(argv)

    mods_dir = args.mods
    try:
        up_to_date, pending = _check_status(mods_dir)
        if args.check:
            if up_to_date:
                print("OK: all 3 JARs up to date.")
                return 0
            print("PENDING:", ", ".join(pending))
            return 1
        if up_to_date:
            print("OK: already up to date.")
            return 0
        return _apply_all(mods_dir, args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
