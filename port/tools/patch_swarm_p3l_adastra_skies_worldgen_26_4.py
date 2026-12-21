#!/usr/bin/env python3
"""p3l MC 26.4 patcher: fix Ad Astra skies (sky_aesthetics + MC 26.4 RenderPass), unique 5-planet worldgen, and globe icons.

Root cause (board #597 / #599 / #602):
  1. Pitch-black space & orbits:
     - Ad Astra's 1.21.1 `ModSkyRenderer` relied on removed `DimensionSpecialEffects` and
       no-op `Pass37ClientCompat` stubs. `sky_aesthetics` natively renders data-driven
       `assets/<ns>/sky_aesthetics/*.json` on MC 26.4 Vulkan.
     - In MC 26.4.0.32-beta `LevelRenderer`, `addSkyPass` renders into `targets.sky`
       (`RenderPassLayouts.COLOR_ONLY`) when `improvedFog == true` (default) and `addMainPass`
       clears `targets.main` and calls `blitSky()`. `sky_aesthetics-neoforge-26.4-2.1.4.jar`'s
       legacy `LevelRendererMixin` cancelled `addSkyPass` and drew into `targets.main`
       (`COLOR_DEPTH`), leaving `targets.sky` empty so `addMainPass` wiped it blank.
  2. Identical, flattened terrain across all 5 planets (`moon`, `mars`, `venus`, `mercury`,
     `glacio`): all 5 `data/ad_astra/worldgen/noise_settings/*.json` shared identical
     `noise_router`s referencing vanilla `minecraft:*` noises (same world seed!) with constant
     `ad_astra:depth` (`spline: 0.3`) and `ad_astra:factor` (`spline: 4`).
  3. Broken globe item icons: `assets/ad_astra/items/*_globe.json` pointed to dead
     `ad_astra:item/rendered_item` BEWLR stub, and `GlobeBlockEntityRenderer` uses no-op
     model rendering so placed globes missed the planet cube.

Fix (deterministic, idempotent across `adastra-26.4-1.16.26-neoforge.jar` and
`sky_aesthetics-neoforge-26.4-2.1.4.jar`):
  1. `adastra-26.4-1.16.26-neoforge.jar` (78 managed entries, pure stdlib):
     - Task 1A (33 entries):
       * `assets/minecraft/atlases/celestials.json` declaring 12 `ad_astra:environment/*` sprites.
       * 11 `assets/ad_astra/sky_aesthetics/<dim>.json` configs (6 orbits + 5 planets),
         with explicit `moon.show=false`, delicate pinpoint star scale (`0.07-0.085`),
         vanilla-calibrated Sun (`22-52`) and planet (`4-90`) sizes, and clean fog/sky.
       * 6 `assets/ad_astra/items/{earth,moon,mars,venus,mercury,glacio}_globe.json` -> block models,
         plus idempotent merge of `globe_cube.json` into `assets/ad_astra/models/block/globe.json`.
       * 9 planet biome JSONs + 5 planet `dimension_type/*.json`: eliminates Mercury's `#8b0000`
         blood-red fog band (`#040406`), eliminates Moon's `#161614` horizon seam (`#000000`),
         and harmonizes Mars (`#d9956a`), Venus (`#d4954a`), Glacio (`#9bc4f2`) daytime sky+fog.
     - Task 2 (45 entries):
       * 40 unique `data/ad_astra/worldgen/noise/<planet>_*.json` `NoiseParameters` (8 per planet)
         so MC 26.4 `RandomState` hashes each planet's unique `Identifier` with `worldSeed`.
       * 5 distinct, non-flat `data/ad_astra/worldgen/noise_settings/{moon,mars,venus,mercury,glacio}.json`
         using 100% pure MC 26.4 vanilla `DensityFunction` codecs (GPUCraft CUDA safe), preserving
         each planet's `material_rule`, `sea_level`, `default_fluid`, `noise` bounds, and biome selection.
  2. `sky_aesthetics-neoforge-26.4-2.1.4.jar` (10 managed entries + remove orphaned `LevelRendererMixin.class`):
     - Task 1B (v3):
       * Replaces `client.LevelRendererMixin` with `client.SkyRendererMixin` injecting at `HEAD` of
         `SkyRenderer.render(SkyRenderState, RenderPass, Vector4f)` (fires for both `improvedFog=true`
         on `targets.sky` `COLOR_ONLY` and `improvedFog=false` on `targets.main` `COLOR_DEPTH`).
       * Updates `Compat264` to reuse the active `RenderPass` via a `Proxy`-based non-closing wrapper,
         compile pipelines against `rp.activeSubpass()`, snapshot mutable `Matrix4fStack` via
         `writeTransformCopy` (fixing MC 26.4 `DynamicGpuDataStorageMapped.lastData.equals` UBO aliasing
         that caused Sun & all `SkyObject` planets to reuse the Stars' transform!), cache per-sprite
         `SkyObject` vertex `GpuBuffer`s (eliminating mid-RenderPass GPU buffer UAF and per-frame churn),
         defer closing any remaining temp buffers across 4 frames, and restore shader fog + default
         uniforms in `finally`.
       * ASM patches `SkyObject`, `DimensionRenderer`, `StarSettings$BufferHolder`, `ConstellationRenderer`,
         `RenderPipelineRegistry.<clinit>` (translucent alpha blending on `CELESTIAL_NO_BLEND`), and
         `StarSettings.buildCustomStars` (`0.1f -> 0.04f` jitter for crisp pinpoint stars).

Usage:
  python -B port/tools/patch_swarm_p3l_adastra_skies_worldgen_26_4.py --check <mods_dir|jar>... [--lib-dir <dir>]
  python -B port/tools/patch_swarm_p3l_adastra_skies_worldgen_26_4.py --apply <mods_dir|jar>... [--lib-dir <dir>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

ADASTRA_JAR = "adastra-26.4-1.16.26-neoforge.jar"
SKY_AESTHETICS_JAR = "sky_aesthetics-neoforge-26.4-2.1.4.jar"
TARGET_JARS = (ADASTRA_JAR, SKY_AESTHETICS_JAR)
TARGET_SET = set(TARGET_JARS)

ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DIGEST_RE = re.compile(r"^(?:SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", re.IGNORECASE)

PLANETS = ("moon", "mars", "venus", "mercury", "glacio")
GLOBE_PLANETS = ("earth", "moon", "mars", "venus", "mercury", "glacio")

CELESTIAL_SPRITES = (
    "ad_astra:environment/sun",
    "ad_astra:environment/red_sun",
    "ad_astra:environment/blue_sun",
    "ad_astra:environment/earth",
    "ad_astra:environment/moon",
    "ad_astra:environment/mars",
    "ad_astra:environment/phobos",
    "ad_astra:environment/deimos",
    "ad_astra:environment/venus",
    "ad_astra:environment/mercury",
    "ad_astra:environment/glacio",
    "ad_astra:environment/vicinus",
)

# Task 1B constants (`sky_aesthetics-neoforge-26.4-2.1.4.jar`)
SKY_MIXIN_JSON = "sky_aesthetics-neoforge.mixins.json"
SKY_RENDERER_MIXIN_CLS = "fr/tathan/sky_aesthetics/neoforge/mixin/client/SkyRendererMixin.class"
SKY_LEGACY_MIXIN_CLS = "fr/tathan/sky_aesthetics/neoforge/mixin/client/LevelRendererMixin.class"
SKY_OBJECT_CLS = "fr/tathan/sky_aesthetics/client/settings/SkyObject.class"
SKY_DIM_RENDERER_CLS = "fr/tathan/sky_aesthetics/client/DimensionRenderer.class"
SKY_PIPELINE_REG_CLS = "fr/tathan/sky_aesthetics/client/registry/RenderPipelineRegistry.class"
SKY_STAR_SETTINGS_CLS = "fr/tathan/sky_aesthetics/client/settings/StarSettings.class"
SKY_STAR_BUFFER_CLS = "fr/tathan/sky_aesthetics/client/settings/StarSettings$BufferHolder.class"
SKY_CONSTELLATION_CLS = "fr/tathan/sky_aesthetics/client/ConstellationRenderer.class"
SKY_MARKER_ENTRY = "META-INF/oalgo-p3l-sky-renderpass-26.4.marker"
SKY_MARKER_VALUE = b"p3l-sky-aesthetics-renderpass-v3\n"

# Planet biome & dimension_type sky/fog harmonization (eliminates Mercury #8b0000 blood-red band
# and Moon #161614 horizon seam, harmonizes Mars/Venus/Glacio smooth atmospheric sky+fog).
BIOME_SKY_FOG_OVERRIDES: dict[str, tuple[str, str]] = {
    "data/ad_astra/worldgen/biome/mercury_deltas.json": ("#040406", "#040406"),
    "data/ad_astra/worldgen/biome/lunar_wastelands.json": ("#000000", "#000000"),
    "data/ad_astra/worldgen/biome/martian_canyon_creek.json": ("#d9956a", "#d9956a"),
    "data/ad_astra/worldgen/biome/martian_polar_caps.json": ("#d9956a", "#d9956a"),
    "data/ad_astra/worldgen/biome/martian_wastelands.json": ("#d9956a", "#d9956a"),
    "data/ad_astra/worldgen/biome/infernal_venus_barrens.json": ("#d4954a", "#d4954a"),
    "data/ad_astra/worldgen/biome/venus_wastelands.json": ("#d4954a", "#d4954a"),
    "data/ad_astra/worldgen/biome/glacio_ice_peaks.json": ("#9bc4f2", "#9bc4f2"),
    "data/ad_astra/worldgen/biome/glacio_snowy_barrens.json": ("#9bc4f2", "#9bc4f2"),
}

DIM_TYPE_SKY_FOG_OVERRIDES: dict[str, tuple[str, str]] = {
    "data/ad_astra/dimension_type/mercury.json": ("#040406", "#040406"),
    "data/ad_astra/dimension_type/moon.json": ("#000000", "#000000"),
    "data/ad_astra/dimension_type/mars.json": ("#d9956a", "#d9956a"),
    "data/ad_astra/dimension_type/venus.json": ("#d4954a", "#d4954a"),
    "data/ad_astra/dimension_type/glacio.json": ("#9bc4f2", "#9bc4f2"),
}

SKY_MIXIN_JSON_CONTENT = (
    json.dumps(
        {
            "required": True,
            "package": "fr.tathan.sky_aesthetics.neoforge.mixin",
            "compatibilityLevel": "JAVA_25",
            "minVersion": "0.8",
            "client": ["client.SkyRendererMixin"],
            "injectors": {"defaultRequire": 1},
        },
        indent=2,
    )
    + "\n"
).encode("utf-8")

COMPAT264_SRC = r"""package fr.tathan.sky_aesthetics;

import com.mojang.blaze3d.pipeline.RenderPipeline;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.renderpearl.api.buffers.GpuBuffer;
import com.mojang.renderpearl.api.buffers.GpuBufferSlice;
import com.mojang.renderpearl.api.commands.CommandEncoder;
import com.mojang.renderpearl.api.commands.RenderPass;
import com.mojang.renderpearl.api.pipeline.CompiledRenderPipeline;
import com.mojang.renderpearl.api.pipeline.RenderPassLayout;
import com.mojang.renderpearl.api.textures.GpuSampler;
import com.mojang.renderpearl.api.textures.GpuTextureView;
import fr.tathan.sky_aesthetics.client.DimensionRenderer;
import fr.tathan.sky_aesthetics.client.FogDataCapture;
import fr.tathan.sky_aesthetics.client.data.SkiesRegistry;
import fr.tathan.sky_aesthetics.client.settings.FogSettings;
import fr.tathan.sky_aesthetics.client.settings.SkyObject;
import fr.tathan.sky_aesthetics.client.settings.SkyProperties;
import fr.tathan.sky_aesthetics.client.utils.SkyHelper;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.tabs.MenuTabBar;
import net.minecraft.client.gui.components.tabs.Tab;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.DynamicGpuData;
import net.minecraft.client.renderer.RenderPassLayouts;
import net.minecraft.client.renderer.SkyRenderer;
import net.minecraft.client.renderer.fog.FogData;
import net.minecraft.client.renderer.pipeline.RenderPipelines;
import net.minecraft.client.renderer.state.level.SkyRenderState;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.dimension.DimensionType;
import org.joml.Matrix4f;
import org.joml.Vector3f;
import org.joml.Vector4f;
import org.joml.Vector4fc;

import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.OptionalDouble;
import java.util.function.Supplier;

public final class Compat264 {
    private static final ThreadLocal<RenderPass> ACTIVE_PASS = new ThreadLocal<>();
    private static TextureAtlas cachedSkyAtlas;
    private static final Map<Identifier, GpuBuffer> SKY_OBJECT_CACHE = new HashMap<>();
    private static final ArrayDeque<List<GpuBuffer>> DEFERRED_CLOSE_RING = new ArrayDeque<>();
    private static final int DEFER_CLOSE_FRAMES = 4;

    private Compat264() {}

    public static GpuBufferSlice writeTransformCopy(
            DynamicGpuData dynamic,
            Matrix4f modelView,
            Vector4f colorModulator,
            Vector3f modelOffset,
            Matrix4f textureMatrix
    ) {
        return dynamic.writeTransform(
                new Matrix4f(modelView),
                new Vector4f(colorModulator),
                new Vector3f(modelOffset),
                new Matrix4f(textureMatrix)
        );
    }

    public static GpuBuffer getOrBuildSkyObjectBuffer(SkyObject obj, TextureAtlas atlas) {
        if (cachedSkyAtlas != atlas) {
            if (!SKY_OBJECT_CACHE.isEmpty()) {
                DEFERRED_CLOSE_RING.addLast(new ArrayList<>(SKY_OBJECT_CACHE.values()));
                SKY_OBJECT_CACHE.clear();
            }
            cachedSkyAtlas = atlas;
        }
        return SKY_OBJECT_CACHE.computeIfAbsent(obj.texture(), id -> obj.buildSkyObject(atlas));
    }

    public static void deferCloseTempBuffers(List<GpuBuffer> buffers) {
        if (buffers != null && !buffers.isEmpty()) {
            DEFERRED_CLOSE_RING.addLast(new ArrayList<>(buffers));
            buffers.clear();
        }
    }

    private static void flushDeferredBuffers() {
        while (DEFERRED_CLOSE_RING.size() >= DEFER_CLOSE_FRAMES) {
            List<GpuBuffer> old = DEFERRED_CLOSE_RING.pollFirst();
            if (old != null) {
                for (GpuBuffer b : old) {
                    if (b != null) {
                        try {
                            b.close();
                        } catch (Throwable ignored) {}
                    }
                }
            }
        }
    }

    public static RenderPipeline celestialPipeline() {
        return RenderPipelines.sky(new RenderPipelines.SkyParameters(SkyRenderer.SkyElement.CELESTIAL));
    }

    public static RenderPipeline starsPipeline() {
        return RenderPipelines.sky(new RenderPipelines.SkyParameters(SkyRenderer.SkyElement.STARS));
    }

    public static RenderPipeline registerPipeline(RenderPipeline p) {
        return p;
    }

    public static CompiledRenderPipeline getCompiledPipeline(RenderPipeline p) {
        RenderPass rp = ACTIVE_PASS.get();
        RenderPassLayout.Subpass subpass = (rp != null) ? rp.activeSubpass() : RenderPassLayouts.COLOR_DEPTH.subpass(0);
        return RenderSystem.getCompiledPipeline(p, subpass);
    }

    public static RenderPass createRenderPass(
            CommandEncoder enc,
            Supplier<String> label,
            GpuTextureView color,
            Optional<Vector4fc> clearColor,
            GpuTextureView depth,
            OptionalDouble clearDepth
    ) {
        RenderPass rp = ACTIVE_PASS.get();
        if (rp != null) {
            return wrapNonClosing(rp);
        }
        return enc.createRenderPass(label, RenderPassLayouts.COLOR_DEPTH, color, clearColor, depth, clearDepth);
    }

    private static RenderPass wrapNonClosing(RenderPass delegate) {
        return (RenderPass) Proxy.newProxyInstance(
                RenderPass.class.getClassLoader(),
                new Class<?>[]{RenderPass.class},
                (proxy, method, args) -> {
                    if ("close".equals(method.getName()) && method.getParameterCount() == 0) {
                        return null;
                    }
                    try {
                        return method.invoke(delegate, args);
                    } catch (InvocationTargetException e) {
                        throw e.getCause();
                    }
                }
        );
    }

    public static boolean tryRenderCustomSky(
            SkyRenderState state,
            SkyRenderer skyRenderer,
            RenderPass pass
    ) {
        if (state.skybox == DimensionType.Skybox.NONE) {
            return false;
        }
        ClientLevel level = Minecraft.getInstance().level;
        if (level == null) {
            return false;
        }
        return SkyHelper.canRenderSky(level, props -> renderSkyInPass(props, state, skyRenderer, pass));
    }

    public static void renderSkyInPass(
            SkyProperties props,
            SkyRenderState state,
            SkyRenderer skyRenderer,
            RenderPass pass
    ) {
        flushDeferredBuffers();
        DimensionRenderer renderer = SkiesRegistry.getOrBuildRenderer(props);
        GpuBufferSlice prevFog = RenderSystem.getShaderFog();
        GpuBuffer dynamicFog = null;
        ACTIVE_PASS.set(pass);
        try {
            FogSettings fog = renderer.fogSettings;
            if (fog != null && fog.needsDynamicBuffer()) {
                FogData captured = FogDataCapture.getLast();
                dynamicFog = (captured != null) ? fog.buildDynamicFogBuffer(captured) : null;
                RenderSystem.setShaderFog(dynamicFog != null ? dynamicFog.slice() : prevFog);
            } else {
                RenderSystem.setShaderFog(renderer.getCustomFogSlice(prevFog));
            }
            renderer.render(state, skyRenderer);
        } finally {
            ACTIVE_PASS.remove();
            RenderSystem.setShaderFog(prevFog);
            RenderSystem.bindDefaultUniforms(pass);
            if (dynamicFog != null) {
                DEFERRED_CLOSE_RING.addLast(List.of(dynamicFog));
            }
        }
    }

    public static GpuSampler getAtlasSampler(TextureAtlas atlas) {
        return atlas.getTexture().sampler();
    }

    public static GpuTextureView getAtlasTextureView(TextureAtlas atlas) {
        return atlas.getTexture().textureView();
    }

    public static void extractWidgetRenderState(AbstractWidget w, GuiGraphicsExtractor g, int mx, int my, float pt) {
        w.extractRenderState(g);
    }

    public static MenuTabBar.Builder addTabs(MenuTabBar.Builder builder, Tab[] tabs) {
        if (tabs != null) {
            for (Tab t : tabs) {
                Component title = Component.empty();
                try {
                    Method m = t.getClass().getMethod("getTabTitle");
                    Object r = m.invoke(t);
                    if (r instanceof Component c) title = c;
                } catch (Throwable ignored) {}
                builder.addTab(title, t);
            }
        }
        return builder;
    }

    public static int clamp(int value, int min, int max) {
        return value < min ? min : Math.min(value, max);
    }
}
"""

SKY_RENDERER_MIXIN_SRC = r"""package fr.tathan.sky_aesthetics.neoforge.mixin.client;

import com.mojang.renderpearl.api.commands.RenderPass;
import fr.tathan.sky_aesthetics.Compat264;
import net.minecraft.client.renderer.SkyRenderer;
import net.minecraft.client.renderer.state.level.SkyRenderState;
import org.joml.Vector4f;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(SkyRenderer.class)
public abstract class SkyRendererMixin {
    @Inject(
            method = "render(Lnet/minecraft/client/renderer/state/level/SkyRenderState;Lcom/mojang/renderpearl/api/commands/RenderPass;Lorg/joml/Vector4f;)V",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgo$renderCustomSky(SkyRenderState state, RenderPass pass, Vector4f fogColor, CallbackInfo ci) {
        if (Compat264.tryRenderCustomSky(state, (SkyRenderer) (Object) this, pass)) {
            ci.cancel();
        }
    }
}
"""

ASM_SKY_PATCHER_SRC = r"""import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;
import java.nio.file.*;
import java.util.*;

public final class PatchSkyAestheticsV2 implements Opcodes {
    private static final String COMPAT = "fr/tathan/sky_aesthetics/Compat264";
    private static final String SKY_OBJ = "fr/tathan/sky_aesthetics/client/settings/SkyObject";
    private static final String BUILD_DESC =
            "(Lnet/minecraft/client/renderer/texture/TextureAtlas;)Lcom/mojang/renderpearl/api/buffers/GpuBuffer;";
    private static final String CACHED_DESC =
            "(Lfr/tathan/sky_aesthetics/client/settings/SkyObject;Lnet/minecraft/client/renderer/texture/TextureAtlas;)Lcom/mojang/renderpearl/api/buffers/GpuBuffer;";
    private static final String DYN_GPU = "net/minecraft/client/renderer/DynamicGpuData";
    private static final String WT_DESC =
            "(Lorg/joml/Matrix4f;Lorg/joml/Vector4f;Lorg/joml/Vector3f;Lorg/joml/Matrix4f;)Lcom/mojang/renderpearl/api/buffers/GpuBufferSlice;";
    private static final String WT_COPY_DESC =
            "(Lnet/minecraft/client/renderer/DynamicGpuData;Lorg/joml/Matrix4f;Lorg/joml/Vector4f;Lorg/joml/Vector3f;Lorg/joml/Matrix4f;)Lcom/mojang/renderpearl/api/buffers/GpuBufferSlice;";

    private static int redirectWriteTransforms(ClassNode cn) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode mi) {
                    if (mi.getOpcode() == INVOKEVIRTUAL && DYN_GPU.equals(mi.owner)
                            && "writeTransform".equals(mi.name) && WT_DESC.equals(mi.desc)) {
                        mn.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, COMPAT, "writeTransformCopy", WT_COPY_DESC, false));
                        count++;
                    } else if (mi.getOpcode() == INVOKESTATIC && COMPAT.equals(mi.owner)
                            && "writeTransformCopy".equals(mi.name) && WT_COPY_DESC.equals(mi.desc)) {
                        count++;
                    }
                }
            }
        }
        return count;
    }

    private static ClassNode readClass(Path p) throws Exception {
        ClassNode cn = new ClassNode(ASM9);
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static void writeVerified(Path p, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode vn = new ClassNode(ASM9);
        new ClassReader(out).accept(vn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(vn.name, mn);
        }
        Files.write(p, out);
    }

    private static void patchSkyObject(Path p) throws Exception {
        ClassNode cn = readClass(p);
        boolean patchedBuild = false;
        boolean patchedAdd = false;
        for (MethodNode mn : cn.methods) {
            if (!"renderObject".equals(mn.name)) continue;
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode mi) {
                    if (mi.getOpcode() == INVOKEVIRTUAL && SKY_OBJ.equals(mi.owner)
                            && "buildSkyObject".equals(mi.name) && BUILD_DESC.equals(mi.desc)) {
                        mn.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, COMPAT, "getOrBuildSkyObjectBuffer", CACHED_DESC, false));
                        patchedBuild = true;
                    } else if (mi.getOpcode() == INVOKESTATIC && COMPAT.equals(mi.owner)
                            && "getOrBuildSkyObjectBuffer".equals(mi.name) && CACHED_DESC.equals(mi.desc)) {
                        patchedBuild = true;
                    } else if (mi.getOpcode() == INVOKEINTERFACE && "java/util/List".equals(mi.owner)
                            && "add".equals(mi.name) && "(Ljava/lang/Object;)Z".equals(mi.desc)) {
                        InsnList rep = new InsnList();
                        rep.add(new InsnNode(POP2));
                        rep.add(new InsnNode(ICONST_0));
                        mn.instructions.insertBefore(mi, rep);
                        mn.instructions.remove(mi);
                        patchedAdd = true;
                    }
                }
            }
        }
        if (!patchedBuild) {
            throw new IllegalStateException("SkyObject.renderObject buildSkyObject call not found");
        }
        if (!patchedAdd) {
            // Already patched on an input jar that already had v2 applied
            boolean hasListAdd = false;
            for (MethodNode mn : cn.methods) {
                if (!"renderObject".equals(mn.name)) continue;
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "add".equals(mi.name)) {
                        hasListAdd = true;
                    }
                }
            }
            if (hasListAdd) {
                throw new IllegalStateException("SkyObject.renderObject List.add not removed");
            }
        }
        if (redirectWriteTransforms(cn) == 0) {
            throw new IllegalStateException("SkyObject writeTransform call not found");
        }
        writeVerified(p, cn);
    }

    private static void patchDimensionRenderer(Path p) throws Exception {
        ClassNode cn = readClass(p);
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if (!"render".equals(mn.name)) continue;
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode mi) {
                    if (mi.getOpcode() == INVOKEINTERFACE && "java/util/List".equals(mi.owner)
                            && "forEach".equals(mi.name) && "(Ljava/util/function/Consumer;)V".equals(mi.desc)) {
                        InsnList rep = new InsnList();
                        rep.add(new InsnNode(POP));
                        rep.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "deferCloseTempBuffers", "(Ljava/util/List;)V", false));
                        mn.instructions.insertBefore(mi, rep);
                        mn.instructions.remove(mi);
                        patched = true;
                    } else if (mi.getOpcode() == INVOKESTATIC && COMPAT.equals(mi.owner)
                            && "deferCloseTempBuffers".equals(mi.name)) {
                        patched = true;
                    }
                }
            }
        }
        if (!patched) {
            throw new IllegalStateException("DimensionRenderer.render tempBuffers.forEach not found");
        }
        if (redirectWriteTransforms(cn) == 0) {
            throw new IllegalStateException("DimensionRenderer writeTransform calls not found");
        }
        writeVerified(p, cn);
    }

    private static void patchRenderPipelineRegistry(Path p) throws Exception {
        ClassNode cn = readClass(p);
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if (!"<clinit>".equals(mn.name)) continue;
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                        && "com/mojang/renderpearl/api/pipeline/ColorTargetState".equals(fi.owner)
                        && "DEFAULT".equals(fi.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new TypeInsnNode(NEW, "com/mojang/renderpearl/api/pipeline/ColorTargetState"));
                    rep.add(new InsnNode(DUP));
                    rep.add(new FieldInsnNode(GETSTATIC, "com/mojang/renderpearl/api/pipeline/BlendFunction",
                            "TRANSLUCENT", "Lcom/mojang/renderpearl/api/pipeline/BlendFunction;"));
                    rep.add(new MethodInsnNode(INVOKESPECIAL, "com/mojang/renderpearl/api/pipeline/ColorTargetState",
                            "<init>", "(Lcom/mojang/renderpearl/api/pipeline/BlendFunction;)V", false));
                    mn.instructions.insertBefore(fi, rep);
                    mn.instructions.remove(fi);
                    patched = true;
                }
            }
        }
        // Idempotent if already converted to BlendFunction.TRANSLUCENT
        if (!patched) {
            boolean hasDefault = false;
            for (MethodNode mn : cn.methods) {
                if (!"<clinit>".equals(mn.name)) continue;
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof FieldInsnNode fi && "DEFAULT".equals(fi.name)) hasDefault = true;
                }
            }
            if (hasDefault) throw new IllegalStateException("RenderPipelineRegistry ColorTargetState.DEFAULT not patched");
        }
        writeVerified(p, cn);
    }

    private static void patchStarSettings(Path p) throws Exception {
        ClassNode cn = readClass(p);
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if (!"buildCustomStars".equals(mn.name)) continue;
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof Float f) {
                    if (Math.abs(f - 0.1f) < 1e-6f) {
                        ldc.cst = Float.valueOf(0.04f);
                        patched = true;
                    } else if (Math.abs(f - 0.04f) < 1e-6f) {
                        patched = true;
                    }
                }
            }
        }
        if (!patched) {
            throw new IllegalStateException("StarSettings.buildCustomStars 0.1f jitter constant not found");
        }
        writeVerified(p, cn);
    }

    private static void patchWriteTransformsOnly(Path p, boolean requireAtLeastOne) throws Exception {
        ClassNode cn = readClass(p);
        int n = redirectWriteTransforms(cn);
        if (requireAtLeastOne && n == 0) {
            throw new IllegalStateException("writeTransform not found in " + cn.name);
        }
        if (n > 0) {
            writeVerified(p, cn);
        }
    }

    public static void main(String[] args) throws Exception {
        patchSkyObject(Path.of(args[0]));
        patchDimensionRenderer(Path.of(args[1]));
        patchRenderPipelineRegistry(Path.of(args[2]));
        patchStarSettings(Path.of(args[3]));
        patchWriteTransformsOnly(Path.of(args[4]), true);
        patchWriteTransformsOnly(Path.of(args[5]), false);
    }
}
"""


# ---------------------------------------------------------------------------
# Task 1A: Ad Astra sky_aesthetics JSONs, celestials atlas, and globe icons
# ---------------------------------------------------------------------------

def _dump_json(obj: Any, sort_keys: bool = False) -> bytes:
    return (json.dumps(obj, indent=2, sort_keys=sort_keys) + "\n").encode("utf-8")


def _sky_obj(
    texture: str,
    size: float,
    rotation: list[float],
    rotation_type: str = "STATIC",
    blend: bool = True,
    height: int = 100,
    object_rotation: list[float] | None = None,
) -> dict[str, Any]:
    return {
        "texture": texture,
        "blend": blend,
        "size": float(size),
        "rotation": [float(v) for v in rotation],
        "object_rotation": [float(v) for v in (object_rotation or [0.0, 0.0, 0.0])],
        "height": int(height),
        "rotation_type": rotation_type,
    }


def _orbit_sky(
    dim: str,
    planet_tex: str,
    sun_size: float = 28.0,
    extra_objects: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    objects = [
        _sky_obj(planet_tex, size=90.0, rotation=[180.0, 0.0, 0.0], rotation_type="STATIC", blend=True),
    ]
    if extra_objects:
        objects.extend(extra_objects)
    return {
        "world": f"ad_astra:{dim}",
        "id": f"ad_astra:{dim}",
        "cloud_settings": {"cloud": False},
        "weather": False,
        "sun": {
            "show": True,
            "texture": "ad_astra:environment/sun",
            "size": float(sun_size),
            "intensity": 1.0,
        },
        "moon": {"show": False},
        "stars": {
            "vanilla": False,
            "moving_stars": True,
            "count": 2200,
            "all_days_visible": True,
            "scale": 0.085,
            "color": [220, 232, 255],
        },
        "sky_color": {
            "sky_color": [0.0, 0.0, 0.0],
            "sunset_color": [0, 0, 0],
            "sunset_alpha_modifier": 0,
        },
        "fog_settings": {"fog": False},
        "sky_objects": objects,
    }


def build_celestials_atlas() -> dict[str, Any]:
    return {
        "sources": [
            {"type": "minecraft:single", "resource": sprite}
            for sprite in CELESTIAL_SPRITES
        ]
    }


def build_all_sky_aesthetics() -> dict[str, dict[str, Any]]:
    skies: dict[str, dict[str, Any]] = {}

    # 6 Orbits: crisp pinpoint starfields, Sun (28), massive parent planet below (90), companions
    skies["earth_orbit"] = _orbit_sky(
        "earth_orbit",
        "ad_astra:environment/earth",
        sun_size=28.0,
        extra_objects=[
            _sky_obj("ad_astra:environment/moon", size=16.0, rotation=[50.0, 0.0, 25.0], rotation_type="STATIC"),
        ],
    )
    skies["moon_orbit"] = _orbit_sky(
        "moon_orbit",
        "ad_astra:environment/moon",
        sun_size=28.0,
        extra_objects=[
            _sky_obj("ad_astra:environment/earth", size=28.0, rotation=[45.0, 0.0, 20.0], rotation_type="STATIC"),
        ],
    )
    skies["mars_orbit"] = _orbit_sky(
        "mars_orbit",
        "ad_astra:environment/mars",
        sun_size=28.0,
        extra_objects=[
            _sky_obj("ad_astra:environment/phobos", size=10.0, rotation=[40.0, 0.0, 20.0], rotation_type="STATIC"),
            _sky_obj("ad_astra:environment/deimos", size=6.0, rotation=[55.0, 0.0, -25.0], rotation_type="STATIC"),
        ],
    )
    skies["venus_orbit"] = _orbit_sky("venus_orbit", "ad_astra:environment/venus", sun_size=28.0)
    skies["mercury_orbit"] = _orbit_sky("mercury_orbit", "ad_astra:environment/mercury", sun_size=28.0)
    skies["glacio_orbit"] = _orbit_sky(
        "glacio_orbit",
        "ad_astra:environment/glacio",
        sun_size=28.0,
        extra_objects=[
            _sky_obj("ad_astra:environment/vicinus", size=52.0, rotation=[45.0, 0.0, 15.0], rotation_type="STATIC"),
        ],
    )

    # Moon: airless pitch-black space, delicate pinpoint stars, Sun (26), vivid Earth (28)
    skies["moon"] = {
        "world": "ad_astra:moon",
        "id": "ad_astra:moon",
        "cloud_settings": {"cloud": False},
        "weather": False,
        "sun": {
            "show": True,
            "texture": "ad_astra:environment/sun",
            "size": 26.0,
            "intensity": 1.0,
        },
        "moon": {"show": False},
        "stars": {
            "vanilla": False,
            "moving_stars": True,
            "count": 1800,
            "all_days_visible": True,
            "scale": 0.08,
            "color": [215, 228, 255],
        },
        "sky_color": {
            "sky_color": [0.0, 0.0, 0.0],
            "sunset_color": [0, 0, 0],
            "sunset_alpha_modifier": 0,
        },
        "fog_settings": {"fog": False},
        "sky_objects": [
            _sky_obj("ad_astra:environment/earth", size=28.0, rotation=[45.0, 0.0, 20.0], rotation_type="STATIC"),
        ],
    }

    # Mercury: airless scorching world, massive blazing red Sun (52), delicate stars, Venus (6)
    skies["mercury"] = {
        "world": "ad_astra:mercury",
        "id": "ad_astra:mercury",
        "cloud_settings": {"cloud": False},
        "weather": False,
        "sun": {
            "show": True,
            "texture": "ad_astra:environment/red_sun",
            "size": 52.0,
            "intensity": 1.0,
        },
        "moon": {"show": False},
        "stars": {
            "vanilla": False,
            "moving_stars": True,
            "count": 1800,
            "all_days_visible": True,
            "scale": 0.08,
            "color": [215, 228, 255],
        },
        "sky_color": {
            "sky_color": [0.0, 0.0, 0.0],
            "sunset_color": [0, 0, 0],
            "sunset_alpha_modifier": 0,
        },
        "fog_settings": {"fog": False},
        "sky_objects": [
            _sky_obj("ad_astra:environment/venus", size=6.0, rotation=[50.0, 0.0, 25.0], rotation_type="STATIC"),
        ],
    }

    # Mars: rich salmon atmosphere (#d9956a), blue Sun (22), Phobos (10), Deimos (6), Earth (4)
    skies["mars"] = {
        "world": "ad_astra:mars",
        "id": "ad_astra:mars",
        "cloud_settings": {"cloud": False},
        "weather": False,
        "sun": {
            "show": True,
            "texture": "ad_astra:environment/blue_sun",
            "size": 22.0,
            "intensity": 1.0,
        },
        "moon": {"show": False},
        "stars": {
            "vanilla": False,
            "moving_stars": True,
            "count": 900,
            "all_days_visible": False,
            "scale": 0.08,
            "color": [230, 210, 195],
        },
        "fog_settings": {"fog": True},
        "sky_objects": [
            _sky_obj("ad_astra:environment/phobos", size=10.0, rotation=[40.0, 0.0, 20.0], rotation_type="STATIC"),
            _sky_obj("ad_astra:environment/deimos", size=6.0, rotation=[55.0, 0.0, -25.0], rotation_type="STATIC"),
            _sky_obj("ad_astra:environment/earth", size=4.0, rotation=[48.0, 130.0, 15.0], rotation_type="STATIC"),
        ],
    }

    # Venus: rich golden-amber atmosphere (#d4954a), blazing red Sun (34), golden cloud deck
    skies["venus"] = {
        "world": "ad_astra:venus",
        "id": "ad_astra:venus",
        "cloud_settings": {
            "cloud": True,
            "cloud_height": 192,
            "cloud_color": [212, 149, 74],
        },
        "weather": True,
        "sun": {
            "show": True,
            "texture": "ad_astra:environment/red_sun",
            "size": 34.0,
            "intensity": 1.0,
        },
        "moon": {"show": False},
        "stars": {
            "vanilla": False,
            "moving_stars": True,
            "count": 350,
            "all_days_visible": False,
            "scale": 0.07,
            "color": [240, 220, 185],
        },
        "fog_settings": {"fog": True},
        "sky_objects": [
            _sky_obj("ad_astra:environment/earth", size=4.5, rotation=[50.0, 0.0, 30.0], rotation_type="STATIC"),
            _sky_obj("ad_astra:environment/mercury", size=3.5, rotation=[45.0, 0.0, -25.0], rotation_type="STATIC"),
        ],
    }

    # Glacio: crisp glacial blue atmosphere (#9bc4f2), icy clouds, Sun (26), massive Vicinus (52)
    skies["glacio"] = {
        "world": "ad_astra:glacio",
        "id": "ad_astra:glacio",
        "cloud_settings": {
            "cloud": True,
            "cloud_height": 192,
            "cloud_color": [215, 232, 250],
        },
        "weather": True,
        "sun": {
            "show": True,
            "texture": "ad_astra:environment/sun",
            "size": 26.0,
            "intensity": 1.0,
        },
        "moon": {"show": False},
        "stars": {
            "vanilla": False,
            "moving_stars": True,
            "count": 1200,
            "all_days_visible": False,
            "scale": 0.08,
            "color": [220, 238, 255],
        },
        "fog_settings": {"fog": True},
        "sky_objects": [
            _sky_obj("ad_astra:environment/vicinus", size=52.0, rotation=[45.0, 0.0, 15.0], rotation_type="STATIC"),
        ],
    }

    return skies


def build_task1_entries(zf: zipfile.ZipFile) -> dict[str, bytes]:
    """Return all 19 Task 1A managed zip entries for adastra-26.4-1.16.26-neoforge.jar."""
    existing = set(zf.namelist())
    entries: dict[str, bytes] = {}

    for sprite in CELESTIAL_SPRITES:
        ns, path = sprite.split(":", 1)
        png_entry = f"assets/{ns}/textures/{path}.png"
        if png_entry not in existing:
            raise RuntimeError(f"Missing Ad Astra celestial texture in jar: {png_entry}")
    entries["assets/minecraft/atlases/celestials.json"] = _dump_json(build_celestials_atlas())

    for dim, cfg in build_all_sky_aesthetics().items():
        entries[f"assets/ad_astra/sky_aesthetics/{dim}.json"] = _dump_json(cfg)

    globe_base = json.loads(zf.read("assets/ad_astra/models/block/globe.json").decode("utf-8"))
    globe_cube = json.loads(zf.read("assets/ad_astra/models/block/globe_cube.json").decode("utf-8"))
    cube_elems = globe_cube.get("elements", [])
    existing_elems = globe_base.get("elements", [])
    existing_boxes = {(tuple(e.get("from", ())), tuple(e.get("to", ()))) for e in existing_elems}
    merged_elems = list(existing_elems)
    for ce in cube_elems:
        box = (tuple(ce.get("from", ())), tuple(ce.get("to", ())))
        if box not in existing_boxes:
            merged_elems.append(ce)
    globe_base["elements"] = merged_elems
    entries["assets/ad_astra/models/block/globe.json"] = _dump_json(globe_base)

    for planet in GLOBE_PLANETS:
        block_model = f"assets/ad_astra/models/block/{planet}_globe.json"
        if block_model not in existing:
            raise RuntimeError(f"Missing Ad Astra globe block model: {block_model}")
        entries[f"assets/ad_astra/items/{planet}_globe.json"] = _dump_json(
            {
                "model": {
                    "type": "minecraft:model",
                    "model": f"ad_astra:block/{planet}_globe",
                }
            }
        )

    # Fix B: Harmonize planet biome & dimension_type sky/fog colors (eliminates Mercury #8b0000
    # blood-red band and Moon #161614 horizon seam; smooth daytime atmosphere on Mars/Venus/Glacio).
    for path, (sky_hex, fog_hex) in BIOME_SKY_FOG_OVERRIDES.items():
        if path not in existing:
            raise RuntimeError(f"Missing Ad Astra biome entry: {path}")
        obj = json.loads(zf.read(path).decode("utf-8"))
        attrs = dict(obj.get("attributes", {}))
        attrs["minecraft:visual/sky_color"] = sky_hex
        attrs["minecraft:visual/fog_color"] = fog_hex
        obj["attributes"] = attrs
        entries[path] = _dump_json(obj)

    for path, (sky_hex, fog_hex) in DIM_TYPE_SKY_FOG_OVERRIDES.items():
        if path not in existing:
            raise RuntimeError(f"Missing Ad Astra dimension_type entry: {path}")
        obj = json.loads(zf.read(path).decode("utf-8"))
        attrs = dict(obj.get("attributes", {}))
        attrs["minecraft:visual/sky_color"] = sky_hex
        attrs["minecraft:visual/fog_color"] = fog_hex
        obj["attributes"] = attrs
        entries[path] = _dump_json(obj)

    return entries


# ---------------------------------------------------------------------------
# Task 2: Pure MC 26.4 vanilla DensityFunction & NoiseParameters JSON builders
# ---------------------------------------------------------------------------

def df_noise(noise_id: str, xz_scale: float = 1.0, y_scale: float = 0.0) -> dict[str, Any]:
    return {
        "type": "minecraft:noise",
        "noise": noise_id,
        "xz_scale": xz_scale,
        "y_scale": y_scale,
    }


def df_cache(inp: Any) -> dict[str, Any]:
    return {"type": "minecraft:cache", "input": inp}


def df_abs(inp: Any) -> dict[str, Any]:
    return {"type": "minecraft:abs", "input": inp}


def df_add(left: Any, right: Any) -> dict[str, Any]:
    return {"type": "minecraft:add", "left": left, "right": right}


def df_mul(left: Any, right: Any) -> dict[str, Any]:
    return {"type": "minecraft:mul", "left": left, "right": right}


def df_max(left: Any, right: Any) -> dict[str, Any]:
    return {"type": "minecraft:max", "left": left, "right": right}


def df_min(left: Any, right: Any) -> dict[str, Any]:
    return {"type": "minecraft:min", "left": left, "right": right}


def df_gradient(from_y: int, to_y: int, from_val: float, to_val: float) -> dict[str, Any]:
    return {
        "type": "minecraft:gradient",
        "axis": "y",
        "from_coordinate": from_y,
        "to_coordinate": to_y,
        "from_value": from_val,
        "to_value": to_val,
    }


def df_spline(coord: Any, points: list[tuple[float, float, float]]) -> dict[str, Any]:
    return {
        "type": "minecraft:spline",
        "spline": {
            "coordinate": coord,
            "points": [
                {"location": loc, "value": val, "derivative": deriv}
                for loc, val, deriv in points
            ],
        },
    }


def df_range_choice(
    inp: Any, min_inc: float, max_exc: float, when_in: Any, when_out: Any
) -> dict[str, Any]:
    return {
        "type": "minecraft:range_choice",
        "input": inp,
        "min_inclusive": min_inc,
        "max_exclusive": max_exc,
        "when_in_range": when_in,
        "when_out_of_range": when_out,
    }


def noise_params(
    base_octave: int,
    base_amplitude: float,
    octave_count: int,
    amplitude_modifiers: list[float] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "base_amplitude": base_amplitude,
        "base_octave": base_octave,
        "octave_count": octave_count,
    }
    if amplitude_modifiers is not None:
        out["amplitude_modifiers"] = amplitude_modifiers
    return out


def build_planet_noises() -> dict[str, dict[str, Any]]:
    """40 unique NoiseParameters (8 per planet) for 5 independent terrain & biome seeds."""
    specs: dict[str, dict[str, Any]] = {}

    specs["moon_continents"] = noise_params(-7, 1.0, 4, [1.0, 1.2, 0.8, 0.5])
    specs["moon_erosion"] = noise_params(-4, 1.0, 2, [1.0, 0.6])
    specs["moon_ridges"] = noise_params(-6, 1.0, 2, [1.0, 0.5])
    specs["moon_detail"] = noise_params(-5, 0.95, 3, [1.0, 0.8, 0.5])
    specs["moon_caves_a"] = noise_params(-6, 0.95, 3, [1.0, 0.7, 0.4])
    specs["moon_caves_b"] = noise_params(-6, 0.95, 3, [1.0, 0.7, 0.4])
    specs["moon_temperature"] = noise_params(-8, 1.0, 3, [1.0, 0.8, 0.5])
    specs["moon_vegetation"] = noise_params(-8, 1.0, 3, [1.0, 0.8, 0.5])

    specs["mars_continents"] = noise_params(-7, 1.05, 4, [1.2, 1.0, 0.7, 0.4])
    specs["mars_erosion"] = noise_params(-5, 1.0, 3, [1.0, 0.9, 0.5])
    specs["mars_ridges"] = noise_params(-7, 1.1, 3, [1.2, 0.8, 0.4])
    specs["mars_detail"] = noise_params(-5, 0.95, 3, [1.0, 0.8, 0.6])
    specs["mars_caves_a"] = noise_params(-6, 0.95, 3, [1.0, 0.8, 0.4])
    specs["mars_caves_b"] = noise_params(-6, 0.95, 3, [1.0, 0.8, 0.4])
    specs["mars_temperature"] = noise_params(-8, 1.0, 3, [1.0, 0.7, 0.5])
    specs["mars_vegetation"] = noise_params(-8, 1.0, 3, [1.0, 0.7, 0.5])

    specs["venus_continents"] = noise_params(-7, 1.05, 4, [1.0, 1.1, 0.8, 0.5])
    specs["venus_erosion"] = noise_params(-6, 1.05, 2, [1.0, 0.6])
    specs["venus_ridges"] = noise_params(-6, 1.1, 4, [1.2, 1.0, 0.7, 0.4])
    specs["venus_detail"] = noise_params(-5, 1.0, 3, [1.0, 0.9, 0.7])
    specs["venus_caves_a"] = noise_params(-6, 1.0, 3, [1.1, 0.8, 0.5])
    specs["venus_caves_b"] = noise_params(-6, 1.0, 3, [1.1, 0.8, 0.5])
    specs["venus_temperature"] = noise_params(-8, 1.05, 3, [1.0, 0.8, 0.5])
    specs["venus_vegetation"] = noise_params(-8, 1.05, 3, [1.0, 0.8, 0.5])

    specs["mercury_continents"] = noise_params(-7, 1.05, 4, [1.1, 0.9, 0.7, 0.4])
    specs["mercury_erosion"] = noise_params(-4, 1.0, 2, [1.0, 0.55])
    specs["mercury_ridges"] = noise_params(-6, 1.05, 2, [1.0, 0.55])
    specs["mercury_detail"] = noise_params(-5, 0.95, 3, [1.0, 0.85, 0.6])
    specs["mercury_caves_a"] = noise_params(-6, 0.95, 3, [1.0, 0.7, 0.4])
    specs["mercury_caves_b"] = noise_params(-6, 0.95, 3, [1.0, 0.7, 0.4])
    specs["mercury_temperature"] = noise_params(-8, 1.0, 3, [1.0, 0.7, 0.4])
    specs["mercury_vegetation"] = noise_params(-8, 1.0, 3, [1.0, 0.7, 0.4])

    specs["glacio_continents"] = noise_params(-7, 1.05, 4, [1.1, 1.0, 0.7, 0.4])
    specs["glacio_erosion"] = noise_params(-6, 1.0, 3, [1.0, 0.8, 0.5])
    specs["glacio_ridges"] = noise_params(-6, 1.15, 4, [1.2, 1.0, 0.7, 0.4])
    specs["glacio_detail"] = noise_params(-5, 0.95, 3, [1.0, 0.8, 0.5])
    specs["glacio_caves_a"] = noise_params(-6, 0.95, 3, [1.0, 0.75, 0.4])
    specs["glacio_caves_b"] = noise_params(-6, 0.95, 3, [1.0, 0.75, 0.4])
    specs["glacio_temperature"] = noise_params(-8, 1.05, 3, [1.0, 0.8, 0.5])
    specs["glacio_vegetation"] = noise_params(-8, 1.05, 3, [1.0, 0.8, 0.5])

    return specs


def build_final_density(
    planet: str,
    height_offset_2d: dict[str, Any],
    detail_scale: float,
    detail_xz: float,
    detail_y: float,
    cave_threshold: float,
    cave_depth_min: float = 0.12,
) -> dict[str, Any]:
    y_grad = df_gradient(-64, 256, 1.6, -1.6)
    detail_3d = df_mul(
        detail_scale,
        df_noise(f"ad_astra:{planet}_detail", detail_xz, detail_y),
    )
    surface_density = df_add(df_add(y_grad, height_offset_2d), detail_3d)

    cave_a = df_abs(df_noise(f"ad_astra:{planet}_caves_a", 1.15, 1.6))
    cave_b = df_abs(df_noise(f"ad_astra:{planet}_caves_b", 1.15, 1.6))
    cave_carve = df_mul(4.0, df_add(df_add(cave_a, cave_b), -cave_threshold))
    carved = df_min(surface_density, cave_carve)

    with_caves = df_range_choice(
        surface_density,
        cave_depth_min,
        10.0,
        carved,
        surface_density,
    )

    ceiling_taper = df_gradient(236, 256, 0.0, -0.5)
    tapered = df_add(with_caves, ceiling_taper)
    bedrock_floor = df_gradient(-64, -59, 2.0, -2.0)

    return df_max(
        bedrock_floor,
        {
            "type": "minecraft:squeeze",
            "input": {
                "type": "minecraft:upscale",
                "input": tapered,
                "x": {"cell_size": 4, "mode": "interpolate_linear"},
                "y": {"cell_size": 8, "mode": "interpolate_linear"},
                "z": {"cell_size": 4, "mode": "interpolate_linear"},
            },
        },
    )


def build_planet_router(planet: str) -> dict[str, Any]:
    temp_df = df_cache(df_noise(f"ad_astra:{planet}_temperature", 0.35, 0.0))
    veg_df = df_cache(df_noise(f"ad_astra:{planet}_vegetation", 0.35, 0.0))

    if planet == "moon":
        cont_raw = df_cache(df_noise("ad_astra:moon_continents", 0.65, 0.0))
        crater_big = df_cache(df_noise("ad_astra:moon_ridges", 1.0, 0.0))
        crater_small = df_cache(df_noise("ad_astra:moon_erosion", 1.0, 0.0))

        cont_h = df_spline(
            cont_raw,
            [
                (-0.75, -0.36, 0.0),
                (-0.20, -0.28, 0.15),
                (0.05, 0.02, 0.6),
                (0.35, 0.18, 0.3),
                (0.75, 0.26, 0.0),
            ],
        )
        big_crater_h = df_spline(
            df_abs(crater_big),
            [
                (0.00, -0.22, 0.0),
                (0.14, -0.15, 1.2),
                (0.24, 0.12, 0.0),
                (0.36, 0.02, -0.3),
                (0.50, 0.00, 0.0),
            ],
        )
        small_crater_h = df_spline(
            df_abs(crater_small),
            [
                (0.00, -0.09, 0.0),
                (0.11, -0.05, 0.8),
                (0.19, 0.05, 0.0),
                (0.32, 0.00, 0.0),
            ],
        )
        height_offset = df_cache(df_add(df_add(cont_h, big_crater_h), small_crater_h))
        final_density = build_final_density("moon", height_offset, 0.04, 1.0, 1.2, 0.13)
        continents_df, erosion_df, ridges_df = cont_raw, crater_small, crater_big

    elif planet == "mars":
        cont_raw = df_cache(df_noise("ad_astra:mars_continents", 0.65, 0.0))
        canyon_raw = df_cache(df_noise("ad_astra:mars_ridges", 0.90, 0.0))
        erosion_raw = df_cache(df_noise("ad_astra:mars_erosion", 1.0, 0.0))

        mesa_h = df_spline(
            cont_raw,
            [
                (-0.70, -0.18, 0.0),
                (-0.22, -0.12, 0.05),
                (-0.06, 0.12, 0.1),
                (0.24, 0.14, 0.05),
                (0.38, 0.34, 0.1),
                (0.75, 0.40, 0.0),
            ],
        )
        canyon_h = df_spline(
            df_abs(canyon_raw),
            [
                (0.00, -0.44, 0.0),
                (0.06, -0.40, 1.0),
                (0.12, -0.16, 2.0),
                (0.19, -0.02, 0.4),
                (0.28, 0.00, 0.0),
            ],
        )
        butte_h = df_spline(
            erosion_raw,
            [
                (-0.65, -0.06, 0.0),
                (0.15, 0.00, 0.1),
                (0.45, 0.11, 0.2),
                (0.75, 0.14, 0.0),
            ],
        )
        height_offset = df_cache(df_add(df_add(mesa_h, canyon_h), butte_h))
        final_density = build_final_density("mars", height_offset, 0.045, 1.0, 1.6, 0.14)
        continents_df = cont_raw
        erosion_df = erosion_raw
        ridges_df = df_cache(df_add(-0.25, df_mul(0.55, canyon_raw)))

    elif planet == "venus":
        cont_raw = df_cache(df_noise("ad_astra:venus_continents", 0.70, 0.0))
        ridge_raw = df_cache(df_noise("ad_astra:venus_ridges", 0.85, 0.0))
        caldera_raw = df_cache(df_noise("ad_astra:venus_erosion", 0.90, 0.0))

        plateau_h = df_spline(
            cont_raw,
            [
                (-0.70, -0.16, 0.0),
                (-0.18, -0.08, 0.08),
                (0.04, 0.12, 0.1),
                (0.40, 0.16, 0.05),
                (0.75, 0.22, 0.0),
            ],
        )
        volcanic_h = df_spline(
            df_abs(ridge_raw),
            [
                (0.00, 0.44, -0.5),
                (0.14, 0.28, -1.2),
                (0.32, 0.04, -0.6),
                (0.60, -0.08, 0.0),
            ],
        )
        caldera_h = df_spline(
            df_abs(caldera_raw),
            [
                (0.00, -0.32, 0.0),
                (0.15, -0.22, 1.5),
                (0.25, 0.14, 0.0),
                (0.40, 0.00, 0.0),
            ],
        )
        height_offset = df_cache(df_add(df_add(plateau_h, volcanic_h), caldera_h))
        final_density = build_final_density("venus", height_offset, 0.065, 1.1, 1.2, 0.16)
        continents_df = cont_raw
        erosion_df = caldera_raw
        ridges_df = df_cache(df_add(-0.90, df_mul(0.85, ridge_raw)))

    elif planet == "mercury":
        cont_raw = df_cache(df_noise("ad_astra:mercury_continents", 0.75, 0.0))
        crater_big = df_cache(df_noise("ad_astra:mercury_ridges", 1.10, 0.0))
        crater_small = df_cache(df_noise("ad_astra:mercury_erosion", 1.10, 0.0))

        scarp_h = df_spline(
            cont_raw,
            [
                (-0.70, -0.26, 0.0),
                (-0.10, -0.22, 0.05),
                (0.04, 0.14, 0.1),
                (0.55, 0.20, 0.0),
            ],
        )
        basin_h = df_spline(
            df_abs(crater_big),
            [
                (0.00, -0.26, 0.0),
                (0.14, -0.17, 1.4),
                (0.25, 0.15, 0.0),
                (0.39, 0.00, 0.0),
            ],
        )
        pock_h = df_spline(
            df_abs(crater_small),
            [
                (0.00, -0.12, 0.0),
                (0.10, -0.07, 1.0),
                (0.18, 0.07, 0.0),
                (0.32, 0.00, 0.0),
            ],
        )
        height_offset = df_cache(df_add(df_add(scarp_h, basin_h), pock_h))
        final_density = build_final_density("mercury", height_offset, 0.05, 1.2, 1.3, 0.12)
        continents_df, erosion_df, ridges_df = cont_raw, crater_small, crater_big

    elif planet == "glacio":
        cont_raw = df_cache(df_noise("ad_astra:glacio_continents", 0.65, 0.0))
        peak_raw = df_cache(df_noise("ad_astra:glacio_ridges", 0.80, 0.0))
        valley_raw = df_cache(df_noise("ad_astra:glacio_erosion", 0.85, 0.0))

        snowfield_h = df_spline(
            cont_raw,
            [
                (-0.70, -0.22, 0.0),
                (-0.10, -0.06, 0.25),
                (0.35, 0.14, 0.35),
                (0.75, 0.26, 0.0),
            ],
        )
        spire_h = df_spline(
            df_abs(peak_raw),
            [
                (0.00, 0.64, -0.8),
                (0.12, 0.44, -1.6),
                (0.28, 0.12, -1.0),
                (0.48, -0.10, -0.6),
                (0.76, -0.28, 0.0),
            ],
        )
        drift_h = df_mul(0.12, valley_raw)
        height_offset = df_cache(df_add(df_add(snowfield_h, spire_h), drift_h))
        final_density = build_final_density("glacio", height_offset, 0.055, 0.9, 1.0, 0.14)
        continents_df = cont_raw
        erosion_df = valley_raw
        ridges_df = df_cache(df_add(-0.95, df_mul(0.85, peak_raw)))

    else:
        raise ValueError(f"Unknown planet: {planet}")

    depth_df = df_add(df_gradient(-64, 256, 1.6, -1.6), height_offset)
    surface_level_df = df_cache(df_add(96.0, df_mul(100.0, height_offset)))

    return {
        "chunk_surface_level": surface_level_df,
        "continents": continents_df,
        "depth": depth_df,
        "erosion": erosion_df,
        "final_density": final_density,
        "ridges": ridges_df,
        "temperature": temp_df,
        "vegetation": veg_df,
    }


def build_task2_entries(zf: zipfile.ZipFile) -> dict[str, bytes]:
    """Generate all 40 per-planet NoiseParameters + 5 updated planet noise_settings JSONs."""
    entries: dict[str, bytes] = {}

    for noise_name, params in build_planet_noises().items():
        path = f"data/ad_astra/worldgen/noise/{noise_name}.json"
        entries[path] = _dump_json(params, sort_keys=True)

    for planet in PLANETS:
        ns_path = f"data/ad_astra/worldgen/noise_settings/{planet}.json"
        if ns_path not in zf.namelist():
            raise RuntimeError(f"Missing expected entry {ns_path} in {ADASTRA_JAR}")
        orig = json.loads(zf.read(ns_path).decode("utf-8"))
        updated = dict(orig)
        updated["noise_router"] = build_planet_router(planet)
        entries[ns_path] = _dump_json(updated, sort_keys=True)

    return entries


def build_adastra_entries(zf: zipfile.ZipFile) -> dict[str, bytes]:
    out = build_task1_entries(zf)
    out.update(build_task2_entries(zf))
    return out


# ---------------------------------------------------------------------------
# Task 1B: sky_aesthetics MC 26.4 RenderPass fix (javac compile)
# ---------------------------------------------------------------------------

def default_client_root() -> Path:
    local_app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    return local_app_data / "OalgoCraft" / "_client"


def find_javac() -> str:
    found = shutil.which("javac")
    if found:
        return found
    exe = "javac.exe" if os.name == "nt" else "javac"
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    client_cand = default_client_root() / "runtime" / "java-25" / "bin" / exe
    if client_cand.is_file():
        return str(client_cand)
    if os.name == "nt":
        prog = Path(os.environ.get("ProgramFiles") or "C:/Program Files")
        for vendor in ("Eclipse Adoptium", "Java", "Microsoft", "Zulu"):
            vdir = prog / vendor
            if vdir.is_dir():
                for cand in sorted(vdir.glob(f"jdk-25*/bin/{exe}"), reverse=True):
                    if cand.is_file():
                        return str(cand)
    raise FileNotFoundError("JDK 25 javac not found")


def find_compile_classpath(sky_jar: Path, extra_lib_dirs: list[Path] | None = None) -> list[str]:
    jars: list[str] = []
    seen: set[Path] = set()

    def add_jar(p: Path) -> None:
        r = p.resolve()
        if r.is_file() and r not in seen:
            seen.add(r)
            jars.append(str(r))

    loom_root = Path.home() / ".gradle" / "caches" / "fabric-loom" / "minecraftMaven" / "net" / "minecraft"
    if loom_root.is_dir():
        for j in sorted(loom_root.rglob("*26.4*.jar")):
            if not j.name.endswith(("-sources.jar", "-javadoc.jar")):
                add_jar(j)

    cand_dirs: list[Path] = []
    if extra_lib_dirs:
        cand_dirs.extend(extra_lib_dirs)
    repo_root = Path(__file__).resolve().parents[2]
    cand_dirs.append(repo_root / "_client" / "libraries")
    cand_dirs.append(default_client_root() / "libraries")
    cand_dirs.append(Path.home() / "Documents" / "OalgoCraft Server" / "libraries")

    for d in cand_dirs:
        if d.is_dir():
            for j in sorted(d.rglob("*.jar")):
                add_jar(j)

    add_jar(sky_jar)
    return jars


def is_sky_aesthetics_patched(zf: zipfile.ZipFile) -> bool:
    names = set(zf.namelist())
    if SKY_MARKER_ENTRY not in names or zf.read(SKY_MARKER_ENTRY) != SKY_MARKER_VALUE:
        return False
    if SKY_RENDERER_MIXIN_CLS not in names:
        return False
    if SKY_LEGACY_MIXIN_CLS in names:
        return False
    if SKY_MIXIN_JSON not in names or zf.read(SKY_MIXIN_JSON) != SKY_MIXIN_JSON_CONTENT:
        return False
    return True


def find_java_from_javac(javac: str) -> str:
    exe = "java.exe" if os.name == "nt" else "java"
    cand = Path(javac).parent / exe
    if cand.is_file():
        return str(cand)
    found = shutil.which("java")
    if found:
        return found
    raise FileNotFoundError("JDK 25 java not found")


def find_asm_classpath(extra_lib_dirs: list[Path] | None = None) -> list[str]:
    cand_dirs: list[Path] = []
    if extra_lib_dirs:
        cand_dirs.extend(extra_lib_dirs)
    repo_root = Path(__file__).resolve().parents[2]
    cand_dirs.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    cand_dirs.append(default_client_root() / "libraries" / "org" / "ow2" / "asm")
    cand_dirs.append(Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
    jars: list[str] = []
    seen: set[Path] = set()
    for d in cand_dirs:
        if d.is_dir():
            asm_hits = sorted(d.rglob("asm*.jar"))
            for j in asm_hits:
                r = j.resolve()
                if r.is_file() and r not in seen and "sources" not in r.name and "javadoc" not in r.name:
                    seen.add(r)
                    jars.append(str(r))
            if jars:
                return jars
    raise FileNotFoundError("OW2 ASM 9.x jars not found")


def build_sky_aesthetics_entries(sky_jar: Path, extra_lib_dirs: list[Path] | None = None) -> dict[str, bytes]:
    javac = find_javac()
    java = find_java_from_javac(javac)
    cp_list = find_compile_classpath(sky_jar, extra_lib_dirs)
    asm_list = find_asm_classpath(extra_lib_dirs)
    sep = ";" if os.name == "nt" else ":"
    cp_str = sep.join(cp_list)
    asm_str = sep.join(asm_list)

    with tempfile.TemporaryDirectory(prefix="oalgo_p3l_sky_") as td:
        tdir = Path(td)
        src_dir = tdir / "src"
        out_dir = tdir / "out"
        asm_dir = tdir / "asm"
        out_dir.mkdir()
        asm_dir.mkdir()

        compat_java = src_dir / "fr" / "tathan" / "sky_aesthetics" / "Compat264.java"
        compat_java.parent.mkdir(parents=True, exist_ok=True)
        compat_java.write_text(COMPAT264_SRC, encoding="utf-8", newline="\n")

        mixin_java = (
            src_dir
            / "fr"
            / "tathan"
            / "sky_aesthetics"
            / "neoforge"
            / "mixin"
            / "client"
            / "SkyRendererMixin.java"
        )
        mixin_java.parent.mkdir(parents=True, exist_ok=True)
        mixin_java.write_text(SKY_RENDERER_MIXIN_SRC, encoding="utf-8", newline="\n")

        asm_java = asm_dir / "PatchSkyAestheticsV2.java"
        asm_java.write_text(ASM_SKY_PATCHER_SRC, encoding="utf-8", newline="\n")

        argfile = tdir / "cp.txt"
        argfile.write_text('-cp "' + cp_str.replace("\\", "\\\\") + '"\n', encoding="utf-8", newline="\n")

        cmd = [javac, "--release", "25", f"@{argfile}", "-d", str(out_dir), str(compat_java), str(mixin_java)]
        rc = subprocess.run(cmd, capture_output=True, text=True)
        if rc.returncode != 0:
            raise RuntimeError(f"javac failed for sky_aesthetics Task 1B:\n{rc.stdout}\n{rc.stderr}")

        asm_af = tdir / "asm_cp.txt"
        asm_af.write_text('-cp "' + asm_str.replace("\\", "\\\\") + '"\n', encoding="utf-8", newline="\n")
        cmd_asm = [javac, "--release", "25", f"@{asm_af}", "-d", str(asm_dir), str(asm_java)]
        rc_asm = subprocess.run(cmd_asm, capture_output=True, text=True)
        if rc_asm.returncode != 0:
            raise RuntimeError(f"javac failed for PatchSkyAestheticsV2:\n{rc_asm.stdout}\n{rc_asm.stderr}")

        # Extract the 6 target classes from sky_jar, run ASM transforms + CheckClassAdapter + BasicVerifier
        targets = [
            SKY_OBJECT_CLS,
            SKY_DIM_RENDERER_CLS,
            SKY_PIPELINE_REG_CLS,
            SKY_STAR_SETTINGS_CLS,
            SKY_STAR_BUFFER_CLS,
            SKY_CONSTELLATION_CLS,
        ]
        extracted: list[Path] = []
        with zipfile.ZipFile(sky_jar, "r") as zf:
            for rel in targets:
                if rel not in zf.namelist():
                    raise RuntimeError(f"Missing expected class {rel} in {sky_jar.name}")
                dst_p = out_dir / rel
                dst_p.parent.mkdir(parents=True, exist_ok=True)
                dst_p.write_bytes(zf.read(rel))
                extracted.append(dst_p)

        run_af = tdir / "run_cp.txt"
        run_af.write_text(
            '-cp "' + (str(asm_dir) + sep + asm_str).replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_run = subprocess.run(
            [java, f"@{run_af}", "PatchSkyAestheticsV2", *[str(p) for p in extracted]],
            capture_output=True,
            text=True,
        )
        if rc_run.returncode != 0:
            raise RuntimeError(f"PatchSkyAestheticsV2 failed:\n{rc_run.stdout}\n{rc_run.stderr}")

        entries: dict[str, bytes] = {
            SKY_MIXIN_JSON: SKY_MIXIN_JSON_CONTENT,
            SKY_MARKER_ENTRY: SKY_MARKER_VALUE,
        }
        for cls_path in sorted(out_dir.rglob("*.class")):
            rel = cls_path.relative_to(out_dir).as_posix()
            entries[rel] = cls_path.read_bytes()
        return entries


# ---------------------------------------------------------------------------
# Deterministic, idempotent zip rewriter
# ---------------------------------------------------------------------------

def is_signature_entry(name: str) -> bool:
    return bool(SIG_RE.match(name))


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
    for idx, sec in enumerate(sections):
        if idx == 0:
            kept.append(sec.strip("\n"))
            continue
        lines = sec.split("\n")
        filtered: list[str] = []
        has_name = False
        for ln in lines:
            if not ln or DIGEST_RE.match(ln):
                continue
            if ln.startswith("Name:"):
                has_name = True
            filtered.append(ln)
        if has_name and len(filtered) > 1:
            kept.append("\r\n".join(filtered))
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8")


def write_zip_entry(
    zos: zipfile.ZipFile,
    name: str,
    data: bytes,
    compress_type: int,
    date_time: tuple[int, int, int, int, int, int],
) -> None:
    zi = zipfile.ZipInfo(name, date_time=date_time)
    zi.compress_type = compress_type
    zi.create_system = 3
    if compress_type == zipfile.ZIP_STORED:
        zos.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
    else:
        zos.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)


def rewrite_jar(
    jar_path: Path,
    desired: dict[str, bytes],
    remove_entries: set[str],
) -> int:
    tmp_path = jar_path.with_name(jar_path.name + ".p3l.tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zf_in, zipfile.ZipFile(tmp_path, "w") as zf_out:
            has_sigs = any(is_signature_entry(n) for n in zf_in.namelist())
            written: set[str] = set()

            for info in zf_in.infolist():
                name = info.filename
                if is_signature_entry(name) or name in remove_entries:
                    continue
                if name in desired:
                    write_zip_entry(zf_out, name, desired[name], zipfile.ZIP_DEFLATED, ENTRY_TIME)
                    written.add(name)
                    continue
                data = zf_in.read(name)
                if has_sigs and name == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                ctype = (
                    zipfile.ZIP_STORED
                    if (info.compress_type == zipfile.ZIP_STORED or name.endswith(".jar"))
                    else zipfile.ZIP_DEFLATED
                )
                write_zip_entry(zf_out, name, data, ctype, info.date_time)
                written.add(name)

            for name in sorted(desired):
                if name not in written:
                    write_zip_entry(zf_out, name, desired[name], zipfile.ZIP_DEFLATED, ENTRY_TIME)

        os.replace(tmp_path, jar_path)
        print(f"Patched {jar_path.name} ({len(desired)} managed entries).")
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    with zipfile.ZipFile(jar_path, "r") as zf_chk:
        bad = zf_chk.testzip()
        if bad is not None:
            print(f"POST_APPLY_CORRUPT: {jar_path.name} :: {bad}", file=sys.stderr)
            return 2
    return 0


def process_adastra(jar_path: Path, apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        desired = build_adastra_entries(zf)
        existing_names = set(zf.namelist())
        has_sigs = any(is_signature_entry(n) for n in existing_names)
        pending = [n for n, exp in desired.items() if n not in existing_names or zf.read(n) != exp]
        bad_nested = [
            info.filename
            for info in zf.infolist()
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED
        ]
        if not apply:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {jar_path.name} :: {bad}", file=sys.stderr)
                return 2
            if has_sigs:
                print(f"SIGNATURE_PRESENT: {jar_path.name}", file=sys.stderr)
            for b in bad_nested:
                print(f"NESTED_JAR_NOT_STORED: {jar_path.name} :: {b}", file=sys.stderr)
            for p in pending:
                print(f"UNPATCHED_ENTRY: {jar_path.name} :: {p}", file=sys.stderr)
            return 1 if (pending or has_sigs or bad_nested) else 0

        if not pending and not has_sigs and not bad_nested:
            print(f"Already patched: {jar_path.name} ({len(desired)} entries verified).")
            return 0

    return rewrite_jar(jar_path, desired, set())


def process_sky_aesthetics(jar_path: Path, apply: bool, extra_lib_dirs: list[Path] | None) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        existing_names = set(zf.namelist())
        has_sigs = any(is_signature_entry(n) for n in existing_names)
        patched = is_sky_aesthetics_patched(zf)
        bad_nested = [
            info.filename
            for info in zf.infolist()
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED
        ]
        if not apply:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {jar_path.name} :: {bad}", file=sys.stderr)
                return 2
            if has_sigs:
                print(f"SIGNATURE_PRESENT: {jar_path.name}", file=sys.stderr)
            for b in bad_nested:
                print(f"NESTED_JAR_NOT_STORED: {jar_path.name} :: {b}", file=sys.stderr)
            if not patched:
                print(f"UNPATCHED_JAR: {jar_path.name} (SkyRendererMixin / Compat264 RenderPass fix pending)", file=sys.stderr)
            return 1 if ((not patched) or has_sigs or bad_nested) else 0

        if patched and not has_sigs and not bad_nested:
            print(f"Already patched: {jar_path.name} (SkyRendererMixin + Compat264 verified).")
            return 0

    desired = build_sky_aesthetics_entries(jar_path, extra_lib_dirs)
    return rewrite_jar(jar_path, desired, {SKY_LEGACY_MIXIN_CLS})


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in TARGET_SET:
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(
        description="p3l (MC 26.4) Ad Astra skies, unique 5-planet worldgen, globe icons, and sky_aesthetics RenderPass patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--lib-dir", action="append", default=[], help="Extra library directory for javac classpath.")
    args = parser.parse_args()

    jars = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 2

    extra_libs = [Path(d) for d in args.lib_dir] if args.lib_dir else None
    worst = 0
    for jp in jars:
        if jp.name == ADASTRA_JAR:
            rc = process_adastra(jp, apply=bool(args.apply))
        elif jp.name == SKY_AESTHETICS_JAR:
            rc = process_sky_aesthetics(jp, apply=bool(args.apply), extra_lib_dirs=extra_libs)
        else:
            continue
        if rc == 2:
            return 2
        if rc == 1:
            worst = 1
    if not args.apply:
        print(f"Checked {len(jars)} target jar(s): {worst} problem(s).")
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
