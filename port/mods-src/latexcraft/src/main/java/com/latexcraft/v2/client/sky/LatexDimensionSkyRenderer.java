package com.latexcraft.v2.client.sky;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.dimension.ModDimensionV2;
import com.mojang.blaze3d.pipeline.RenderPipeline;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.blaze3d.vertex.BufferBuilder;
import com.mojang.blaze3d.vertex.ByteBufferBuilder;
import com.mojang.blaze3d.vertex.DefaultVertexFormat;
import com.mojang.blaze3d.vertex.MeshData;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.math.Axis;
import com.mojang.renderpearl.api.buffers.GpuBuffer;
import com.mojang.renderpearl.api.buffers.GpuBufferSlice;
import com.mojang.renderpearl.api.commands.RenderPass;
import com.mojang.renderpearl.api.pipeline.PrimitiveTopology;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.SkyRenderer;
import net.minecraft.client.renderer.pipeline.RenderPipelines;
import net.minecraft.client.renderer.state.level.LevelRenderState;
import net.minecraft.client.renderer.state.level.SkyRenderState;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.client.renderer.texture.TextureResources;
import net.minecraft.data.AtlasIds;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.server.packs.resources.ResourceManagerReloadListener;
import net.minecraft.util.ARGB;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.CustomSkyboxRenderer;
import net.neoforged.neoforge.client.event.AddClientReloadListenersEvent;
import net.neoforged.neoforge.client.registries.NeoForgeClientRegistries;
import net.neoforged.neoforge.registries.RegisterEvent;
import org.jetbrains.annotations.Nullable;
import org.joml.Matrix4f;
import org.joml.Matrix4fStack;
import org.joml.Matrix4fc;
import org.joml.Vector3f;
import org.joml.Vector4f;

/**
 * Custom Vulkan/RenderPearl-native and Iris-safe skybox renderer for {@code latexcraft:latex_dimension}.
 *
 * <p>Uses exclusively Minecraft 26.4's built-in {@link RenderPipelines#sky} pipelines
 * ({@code SKY_DISC}, {@code SUNRISE_SUNSET}, {@code CELESTIAL}, {@code STARS}) and pre-baked static
 * {@link GpuBuffer}s (zero per-frame GPU buffer allocations and zero legacy OpenGL calls):
 * <ul>
 *   <li>Warm rose-gold sunset gradient sky dome smoothly transitioning to velvety rose-plum twilight at night</li>
 *   <li>Layered warm peach-gold solar corona &amp; horizon bloom following the real day/night cycle</li>
 *   <li>Surreal ringed dark-pearl planet with rose-gold concentric ring bands &amp; twin crescent moons</li>
 *   <li>Sweeping upper-dome rose-violet nebula ribbons &amp; crisp nighttime starfield</li>
 * </ul>
 *
 * <p>When an Iris shaderpack such as {@code OalgoCraft-Bliss-Vulkan} ({@code world0_Latex_Dimension})
 * is enabled, {@link #isIrisShaderPackActive()} detects it via a cached zero-reflection
 * {@link MethodHandle} and {@link #renderSky} yields cleanly ({@code return false}) so Iris/Bliss
 * renders its volumetric sunset/ringed-planet/aurora pass with zero double-skybox artifacts.
 */
public final class LatexDimensionSkyRenderer
        implements CustomSkyboxRenderer, ResourceManagerReloadListener, AutoCloseable {

    public static final Identifier RELOAD_LISTENER_ID = ModIdsV2.id("latex_dimension_skybox");

    private static final Identifier SUN_SPRITE = Identifier.withDefaultNamespace("sun");

    private static final int SKY_DISC_VERTS = 10;
    private static final int HORIZON_FAN_SEGMENTS = 32;
    private static final int HORIZON_FAN_VERTS = HORIZON_FAN_SEGMENTS + 2;
    private static final int CORONA_SEGMENTS = 24;
    private static final int CORONA_VERTS = CORONA_SEGMENTS + 2;
    private static final int PLANET_SEGMENTS = 28;
    private static final int PLANET_VERTS = PLANET_SEGMENTS + 2;
    private static final int RING_SEGMENTS = 36;
    private static final int RING_VERTS = RING_SEGMENTS + 2;
    private static final int RIBBON_SEGMENTS = 24;
    private static final int RIBBON_VERTS = RIBBON_SEGMENTS + 2;
    private static final int STAR_COUNT = 1600;

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);
    private static final LatexDimensionSkyRenderer INSTANCE = new LatexDimensionSkyRenderer();

    // Pre-allocated debug-group suppliers (eliminates 14+ per-frame capturing lambda allocations)
    private static final Supplier<String> DBG_SKYBOX = () -> "LatexDimension Skybox";
    private static final Supplier<String> DBG_SKY_DISC = () -> "LatexDim Sky Disc";
    private static final Supplier<String> DBG_HORIZON_GLOW = () -> "LatexDim Horizon Glow";
    private static final Supplier<String> DBG_ROSE_RIBBON = () -> "LatexDim Rose Ribbon";
    private static final Supplier<String> DBG_VIOLET_RIBBON = () -> "LatexDim Violet Ribbon";
    private static final Supplier<String> DBG_PLANET_OUTER_RING = () -> "LatexDim Planet Outer Ring";
    private static final Supplier<String> DBG_PLANET_BODY = () -> "LatexDim Ringed Planet Body";
    private static final Supplier<String> DBG_PLANET_INNER_RING = () -> "LatexDim Planet Inner Ring";
    private static final Supplier<String> DBG_PRIMARY_CRESCENT = () -> "LatexDim Primary Crescent";
    private static final Supplier<String> DBG_COMPANION_CRESCENT = () -> "LatexDim Companion Crescent";
    private static final Supplier<String> DBG_SUN_CORONA = () -> "LatexDim Sun Corona";
    private static final Supplier<String> DBG_SUN_DISC = () -> "LatexDim Sun Disc";
    private static final Supplier<String> DBG_STARS = () -> "LatexDim Stars";

    // One-time cached MethodHandle for IrisApi.getInstance().isShaderPackInUse() (zero per-frame reflection,
    // zero hard bytecode dependency on net.irisshaders.* so Iris-absent clients & servers stay 100% clean)
    private static final String IRIS_API_CLASS = "net.irisshaders.iris.api.v0.IrisApi";
    private static volatile boolean irisProbeCompleted;
    private static volatile @Nullable MethodHandle irisShaderPackInUseBound;

    private boolean buffersInitialized;
    private TextureAtlas celestialsAtlas;
    private RenderPipeline skyDiscPipeline;
    private RenderPipeline sunriseSunsetPipeline;
    private RenderPipeline celestialPipeline;
    private RenderPipeline starsPipeline;
    private GpuBuffer topSkyBuffer;
    private GpuBuffer lowerSkyBuffer;
    private GpuBuffer horizonGlowBuffer;
    private GpuBuffer sunCoronaBuffer;
    private GpuBuffer sunQuadBuffer;
    private GpuBuffer ringedPlanetDiscBuffer;
    private GpuBuffer ringedPlanetHaloBuffer;
    private GpuBuffer crescentDiscBuffer;
    private GpuBuffer nebulaRibbonBuffer;
    private GpuBuffer starBuffer;
    private int starIndexCount;

    // Reusable scratch objects (render-thread only, zero per-frame allocations)
    private final PoseStack scratchPose = new PoseStack();
    private final Matrix4f scratchMat = new Matrix4f();
    private final Vector3f scratchZenith = new Vector3f();
    private final Vector3f scratchMid = new Vector3f();
    private final Vector4f scratchColor = new Vector4f();
    private final Vector4f scratchUniformColor = new Vector4f();

    private LatexDimensionSkyRenderer() {}

    /** Returns the singleton client skybox renderer instance. */
    public static LatexDimensionSkyRenderer getInstance() {
        return INSTANCE;
    }

    /**
     * Idempotently registers this renderer onto NeoForge's {@code CUSTOM_SKYBOX_RENDERER} client
     * registry for {@link ModDimensionV2#LATEX_DIMENSION_TYPE_KEY} and wires a resource-reload
     * listener via {@link AddClientReloadListenersEvent} so F3+T closes static {@link GpuBuffer}s
     * and rebuilds fresh {@code SUN_SPRITE} atlas UVs cleanly with zero GPU buffer leaks.
     * Must only be called on {@code Dist.CLIENT}.
     */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        modEventBus.addListener(LatexDimensionSkyRenderer::onRegisterClientRegistries);
        modEventBus.addListener(LatexDimensionSkyRenderer::onAddClientReloadListeners);
    }

    private static void onRegisterClientRegistries(RegisterEvent event) {
        if (event.getRegistryKey().equals(NeoForgeClientRegistries.Keys.CUSTOM_SKYBOX_RENDERER)) {
            event.register(
                    NeoForgeClientRegistries.Keys.CUSTOM_SKYBOX_RENDERER,
                    ModDimensionV2.LATEX_DIMENSION_TYPE_KEY.identifier(),
                    LatexDimensionSkyRenderer::getInstance
            );
        }
    }

    private static void onAddClientReloadListeners(AddClientReloadListenersEvent event) {
        event.addListener(RELOAD_LISTENER_ID, INSTANCE);
    }

    @Override
    public void onResourceManagerReload(ResourceManager resourceManager) {
        Minecraft mc = Minecraft.getInstance();
        if (mc != null && !mc.isSameThread()) {
            mc.execute(this::close);
        } else {
            this.close();
        }
    }

    /** Returns {@code true} if static skybox {@link GpuBuffer}s are currently initialized. */
    public boolean areBuffersInitialized() {
        return buffersInitialized;
    }

    /**
     * Returns {@code true} when an Iris/Oculus shaderpack (such as {@code OalgoCraft-Bliss-Vulkan})
     * is currently active. Uses a one-time bound {@link MethodHandle} cache with zero per-frame
     * reflection, zero heap allocation, and a clean {@code false} fallback when Iris is not installed.
     */
    public static boolean isIrisShaderPackActive() {
        if (!irisProbeCompleted) {
            probeIrisApiOnce();
        }
        MethodHandle handle = irisShaderPackInUseBound;
        if (handle == null) {
            return false;
        }
        try {
            return (boolean) handle.invokeExact();
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static synchronized void probeIrisApiOnce() {
        if (irisProbeCompleted) {
            return;
        }
        try {
            Class<?> apiClass = Class.forName(IRIS_API_CLASS, false, LatexDimensionSkyRenderer.class.getClassLoader());
            MethodHandles.Lookup lookup = MethodHandles.publicLookup();
            MethodHandle getInstance = lookup.findStatic(apiClass, "getInstance", MethodType.methodType(apiClass));
            Object apiInstance = getInstance.invoke();
            if (apiInstance != null) {
                MethodHandle inUse = lookup.findVirtual(
                        apiClass, "isShaderPackInUse", MethodType.methodType(boolean.class));
                irisShaderPackInUseBound = inUse.bindTo(apiInstance)
                        .asType(MethodType.methodType(boolean.class));
            }
        } catch (Throwable ignored) {
            irisShaderPackInUseBound = null;
        } finally {
            irisProbeCompleted = true;
        }
    }

    private void ensureBuffers() {
        if (buffersInitialized) {
            return;
        }
        celestialsAtlas = Minecraft.getInstance().getAtlasManager().getAtlasOrThrow(AtlasIds.CELESTIALS);
        skyDiscPipeline = RenderPipelines.sky(
                new RenderPipelines.SkyParameters(SkyRenderer.SkyElement.SKY_DISC));
        sunriseSunsetPipeline = RenderPipelines.sky(
                new RenderPipelines.SkyParameters(SkyRenderer.SkyElement.SUNRISE_SUNSET));
        celestialPipeline = RenderPipelines.sky(
                new RenderPipelines.SkyParameters(SkyRenderer.SkyElement.CELESTIAL));
        starsPipeline = RenderPipelines.sky(
                new RenderPipelines.SkyParameters(SkyRenderer.SkyElement.STARS));
        topSkyBuffer = buildSkyDiscBuffer(16.0f, "LatexDim Top Sky Disc");
        lowerSkyBuffer = buildSkyDiscBuffer(-16.0f, "LatexDim Lower Sky Disc");
        horizonGlowBuffer = buildRadialFanBuffer(
                HORIZON_FAN_SEGMENTS, 100.0f, 128.0f, 1.0f, 0.0f, "LatexDim Horizon Glow");
        sunCoronaBuffer = buildRadialFanBuffer(
                CORONA_SEGMENTS, 100.0f, 32.0f, 0.92f, 0.0f, "LatexDim Sun Corona");
        sunQuadBuffer = buildCelestialQuad(
                "LatexDim Sun Quad", celestialsAtlas.getSprite(SUN_SPRITE), 28.0f);
        ringedPlanetDiscBuffer = buildPlanetDiscBuffer(
                PLANET_SEGMENTS, 100.0f, 13.5f, "LatexDim Ringed Planet Disc");
        ringedPlanetHaloBuffer = buildRadialFanBuffer(
                RING_SEGMENTS, 100.0f, 29.0f, 0.78f, 0.0f, "LatexDim Planetary Ring Halo");
        crescentDiscBuffer = buildCrescentFanBuffer(
                CORONA_SEGMENTS, 100.0f, 6.2f, "LatexDim Twin Crescent");
        nebulaRibbonBuffer = buildNebulaRibbonBuffer(
                RIBBON_SEGMENTS, 96.0f, "LatexDim Nebula Ribbon");
        starBuffer = buildStarsBuffer();
        buffersInitialized = true;
    }

    @Override
    public boolean renderSky(
            RenderPass renderPass,
            LevelRenderState levelState,
            SkyRenderState skyState,
            Matrix4fc viewRotationMatrix
    ) {
        // Yield cleanly to Iris/Bliss (world0_Latex_Dimension/) whenever a shaderpack is enabled
        // so we never double-render planets/moons/aurora or contend with Iris's sky pass!
        if (isIrisShaderPackActive()) {
            return false;
        }
        ensureBuffers();
        renderPass.pushDebugGroup(DBG_SKYBOX);

        float sunAngle = skyState.sunAngle;
        float sunHeight = Mth.cos(sunAngle);
        float day = LatexSkyMath.daylightFromSunAngle(sunAngle);
        float night = 1.0f - day;
        float twilight = smoothTwilightBell(sunHeight);
        float rainFade = Mth.lerp(0.45f, skyState.rainBrightness, 1.0f);

        RenderSystem.AutoStorageIndexBuffer quadIndices =
                RenderSystem.getSequentialBuffer(PrimitiveTopology.QUADS);

        // 1. Base zenith & lower sky dome discs (warm rosy sunset <-> golden-rose twilight <-> velvety rose-plum night)
        LatexSkyMath.zenithColor(day, scratchZenith);
        scratchZenith.x = Math.min(1.0f, scratchZenith.x + 0.10f * twilight);
        scratchZenith.y = Math.min(1.0f, scratchZenith.y + 0.04f * twilight);
        renderSkyDisc(renderPass, topSkyBuffer, scratchZenith);

        LatexSkyMath.midSkyColor(day, scratchMid);
        scratchMid.x = Math.min(1.0f, scratchMid.x + 0.08f * twilight);
        scratchMid.y = Math.min(1.0f, scratchMid.y + 0.05f * twilight);
        scratchMid.mul(0.52f);
        renderSkyDisc(renderPass, lowerSkyBuffer, scratchMid);

        // 2. Full 360-degree warm rosy-peach sunset horizon ring smoothly intensifying across dawn/dusk
        float glowStrength = LatexSkyMath.sunsetGlowStrength(sunAngle) * rainFade;
        LatexSkyMath.horizonGlowColor(day, glowStrength * (0.76f + 0.14f * twilight), scratchColor);
        scratchColor.x = Math.min(1.0f, scratchColor.x + 0.08f * twilight);
        scratchColor.y = Math.min(1.0f, scratchColor.y + 0.06f * twilight);
        renderHorizonBand(renderPass, sunAngle, scratchColor);

        // 3. Upper-dome iridescent rose-violet nebula ribbons (silky veil by day, luminous aurora at twilight & night)
        float ribbonAlpha = Math.clamp(
                LatexSkyMath.nebulaRibbonAlpha(sunAngle) + 0.10f * twilight, 0.0f, 0.88f) * rainFade;
        renderNebulaRibbons(renderPass, skyState.starAngle, day, night, ribbonAlpha);

        // 4. Shimmering starfield smoothly emerging through twilight & night (C1 smooth, zero abrupt snap)
        float smoothNightStars = smoothHermite(0.18f, -0.22f, sunHeight);
        float starAlpha = Math.clamp(
                Math.max(LatexSkyMath.starVisibility(sunAngle, skyState.starBrightness), smoothNightStars * 0.92f)
                        * smoothNightStars,
                0.0f,
                1.0f
        ) * rainFade;
        if (starAlpha > 0.002f) {
            renderStars(renderPass, quadIndices, starAlpha, skyState.starAngle);
        }

        // 5. Surreal ringed dark-pearl celestial planet + twin rose-pearl crescents
        renderRingedPlanetAndCrescents(renderPass, sunAngle, day, night, twilight, rainFade);

        // 6. Glowing warm peach-gold sun & soft solar corona smoothly fading below horizon
        renderSunAndCorona(renderPass, quadIndices, sunAngle, sunHeight, twilight, rainFade);

        renderPass.popDebugGroup();
        return true;
    }

    private void renderSkyDisc(RenderPass renderPass, GpuBuffer vertexBuffer, Vector3f rgb) {
        scratchMat.set(RenderSystem.getModelViewStack());
        scratchUniformColor.set(rgb.x, rgb.y, rgb.z, 1.0f);
        GpuBufferSlice transform = RenderSystem.getDynamicUniforms().writeTransform(
                scratchMat,
                scratchUniformColor
        );
        renderPass.pushDebugGroup(DBG_SKY_DISC);
        renderPass.setPipeline(RenderSystem.getCompiledPipeline(skyDiscPipeline, renderPass.activeSubpass()));
        RenderSystem.bindDefaultUniforms(renderPass);
        renderPass.setUniform("DynamicTransforms", transform);
        renderPass.setVertexBuffer(0, vertexBuffer.slice());
        renderPass.draw(SKY_DISC_VERTS, 1, 0, 0);
        renderPass.popDebugGroup();
    }

    private void renderHorizonBand(RenderPass renderPass, float sunAngle, Vector4f horizonColor) {
        if (horizonColor.w <= 0.005f) {
            return;
        }
        // Subtle 4-azimuth wrap so the entire horizon glows warm rose-peach, peaking toward the sun
        float sunAzimuthDeg = (float) Math.toDegrees(sunAngle) * 0.25f;
        for (int i = 0; i < 4; i++) {
            float yaw = sunAzimuthDeg + i * 90.0f;
            float intensity = (i == 0) ? 1.0f : (i == 2 ? 0.65f : 0.78f);
            scratchPose.pushPose();
            scratchPose.rotateDegrees(Axis.YP, yaw);
            scratchPose.rotateDegrees(Axis.XP, 90.0f);
            scratchPose.scale(1.25f, 1.0f, 0.58f);
            drawPositionColorFan(
                    renderPass,
                    horizonGlowBuffer,
                    HORIZON_FAN_VERTS,
                    scratchPose,
                    horizonColor.x,
                    horizonColor.y,
                    horizonColor.z,
                    horizonColor.w * intensity,
                    DBG_HORIZON_GLOW
            );
            scratchPose.popPose();
        }
    }

    private void renderNebulaRibbons(
            RenderPass renderPass,
            float starAngle,
            float day,
            float night,
            float baseAlpha
    ) {
        if (baseAlpha <= 0.01f) {
            return;
        }
        float driftDeg = (float) Math.toDegrees(starAngle) * 0.5f;

        // Primary rose-magenta upper-dome aurora arc
        scratchPose.pushPose();
        scratchPose.rotateDegrees(Axis.YP, 32.0f + driftDeg);
        scratchPose.rotateDegrees(Axis.XP, 28.0f);
        scratchPose.scale(1.35f, 1.0f, 0.36f);
        drawPositionColorFan(
                renderPass,
                nebulaRibbonBuffer,
                RIBBON_VERTS,
                scratchPose,
                LatexSkyMath.lerp(0.95f, 1.00f, day),
                LatexSkyMath.lerp(0.32f, 0.62f, day),
                LatexSkyMath.lerp(0.78f, 0.88f, day),
                baseAlpha * 0.82f,
                DBG_ROSE_RIBBON
        );
        scratchPose.popPose();

        // Secondary iridescent soft-violet intersecting ribbon
        scratchPose.pushPose();
        scratchPose.rotateDegrees(Axis.YP, -118.0f - driftDeg * 0.7f);
        scratchPose.rotateDegrees(Axis.XP, 36.0f);
        scratchPose.scale(1.15f, 1.0f, 0.28f);
        drawPositionColorFan(
                renderPass,
                nebulaRibbonBuffer,
                RIBBON_VERTS,
                scratchPose,
                LatexSkyMath.lerp(0.66f, 0.86f, day),
                LatexSkyMath.lerp(0.34f, 0.56f, day),
                LatexSkyMath.lerp(1.00f, 0.96f, day),
                baseAlpha * (0.45f + 0.45f * night),
                DBG_VIOLET_RIBBON
        );
        scratchPose.popPose();
    }

    private void renderRingedPlanetAndCrescents(
            RenderPass renderPass,
            float sunAngle,
            float day,
            float night,
            float twilight,
            float rainFade
    ) {
        float orbitSlow = (float) Math.toDegrees(sunAngle) * 0.12f;
        float visibility = Math.clamp(0.58f + 0.42f * night + 0.10f * twilight, 0.0f, 1.0f) * rainFade;

        // 1. Surreal ringed dark-pearl planet suspended in the upper sky dome
        scratchPose.pushPose();
        scratchPose.rotateDegrees(Axis.YP, -52.0f + orbitSlow);
        scratchPose.rotateDegrees(Axis.XP, 38.0f);

        // Outer translucent iridescent ring halo (squashed ellipse tilted across planet)
        scratchPose.pushPose();
        scratchPose.rotateDegrees(Axis.YP, 24.0f);
        scratchPose.scale(1.42f, 1.0f, 0.34f);
        drawPositionColorFan(
                renderPass,
                ringedPlanetHaloBuffer,
                RING_VERTS,
                scratchPose,
                LatexSkyMath.lerp(0.92f, 1.00f, day),
                LatexSkyMath.lerp(0.54f, 0.76f, day),
                LatexSkyMath.lerp(0.88f, 0.86f, day),
                visibility * 0.72f,
                DBG_PLANET_OUTER_RING
        );
        scratchPose.popPose();

        // Dark-pearl obsidian planet body with subtle plum-rose sheen
        drawPositionColorFan(
                renderPass,
                ringedPlanetDiscBuffer,
                PLANET_VERTS,
                scratchPose,
                LatexSkyMath.lerp(0.36f, 0.56f, day),
                LatexSkyMath.lerp(0.20f, 0.36f, day),
                LatexSkyMath.lerp(0.44f, 0.54f, day),
                visibility * 0.96f,
                DBG_PLANET_BODY
        );

        // Inner bright rose-gold ring accent passing across the front of the planet
        scratchPose.pushPose();
        scratchPose.rotateDegrees(Axis.YP, 24.0f);
        scratchPose.scale(1.12f, 1.0f, 0.22f);
        drawPositionColorFan(
                renderPass,
                ringedPlanetHaloBuffer,
                RING_VERTS,
                scratchPose,
                1.00f,
                LatexSkyMath.lerp(0.68f, 0.84f, day),
                LatexSkyMath.lerp(0.86f, 0.78f, day),
                visibility * 0.55f,
                DBG_PLANET_INNER_RING
        );
        scratchPose.popPose();
        scratchPose.popPose();

        // 2. Twin rose-pearl crescent moons orbiting at complementary sky inclinations
        scratchPose.pushPose();
        scratchPose.rotateDegrees(Axis.YP, -18.0f + orbitSlow * 1.4f);
        scratchPose.rotateDegrees(Axis.XP, 46.0f);
        drawPositionColorFan(
                renderPass,
                crescentDiscBuffer,
                CORONA_VERTS,
                scratchPose,
                1.00f,
                0.84f,
                0.94f,
                visibility * 0.86f,
                DBG_PRIMARY_CRESCENT
        );
        scratchPose.popPose();

        scratchPose.pushPose();
        scratchPose.rotateDegrees(Axis.YP, -78.0f - orbitSlow * 0.9f);
        scratchPose.rotateDegrees(Axis.XP, 54.0f);
        scratchPose.scale(0.68f, 1.0f, 0.68f);
        drawPositionColorFan(
                renderPass,
                crescentDiscBuffer,
                CORONA_VERTS,
                scratchPose,
                0.86f,
                0.76f,
                1.00f,
                visibility * 0.74f,
                DBG_COMPANION_CRESCENT
        );
        scratchPose.popPose();
    }

    private void renderSunAndCorona(
            RenderPass renderPass,
            RenderSystem.AutoStorageIndexBuffer quadIndices,
            float sunAngle,
            float sunHeight,
            float twilight,
            float rainFade
    ) {
        // C1 smooth sun & corona fade strictly to 0.0 below horizon (zero midnight glow snap)
        float sunAlpha = smoothHermite(-0.18f, 0.16f, sunHeight) * rainFade;
        if (sunAlpha <= 0.002f) {
            return;
        }

        scratchPose.pushPose();
        scratchPose.rotateDegrees(Axis.YP, -90.0f);
        scratchPose.rotateDegrees(Axis.XP, (float) Math.toDegrees(sunAngle));

        // Warm peach-rose solar corona fan behind the sun disc, enriched at golden dawn/dusk
        drawPositionColorFan(
                renderPass,
                sunCoronaBuffer,
                CORONA_VERTS,
                scratchPose,
                1.00f,
                LatexSkyMath.lerp(0.76f, 0.64f, twilight),
                LatexSkyMath.lerp(0.64f, 0.48f, twilight),
                sunAlpha * (0.66f + 0.18f * twilight),
                DBG_SUN_CORONA
        );

        // Textured sun quad tinted warm apricot-rose
        Matrix4fStack mv = RenderSystem.getModelViewStack();
        mv.pushMatrix();
        mv.mul(scratchPose.last().pose());
        scratchMat.set(mv);
        scratchUniformColor.set(1.00f, 0.86f, 0.76f, sunAlpha);
        GpuBufferSlice transform = RenderSystem.getDynamicUniforms().writeTransform(
                scratchMat,
                scratchUniformColor
        );
        GpuBuffer indexBuf = quadIndices.getBuffer(6);
        TextureResources atlasTex = celestialsAtlas.getTexture();

        renderPass.pushDebugGroup(DBG_SUN_DISC);
        renderPass.setPipeline(RenderSystem.getCompiledPipeline(celestialPipeline, renderPass.activeSubpass()));
        RenderSystem.bindDefaultUniforms(renderPass);
        renderPass.setUniform("DynamicTransforms", transform);
        renderPass.setUniform("Sampler0", atlasTex.textureView(), atlasTex.sampler());
        renderPass.setVertexBuffer(0, sunQuadBuffer.slice());
        renderPass.setIndexBuffer(indexBuf, quadIndices.type());
        renderPass.drawIndexed(0, 0, 6, 1, 0);
        renderPass.popDebugGroup();

        mv.popMatrix();
        scratchPose.popPose();
    }

    private void renderStars(
            RenderPass renderPass,
            RenderSystem.AutoStorageIndexBuffer quadIndices,
            float starAlpha,
            float starAngle
    ) {
        scratchPose.pushPose();
        scratchPose.rotateDegrees(Axis.YP, -90.0f);
        scratchPose.rotateDegrees(Axis.XP, (float) Math.toDegrees(starAngle));

        Matrix4fStack mv = RenderSystem.getModelViewStack();
        mv.pushMatrix();
        mv.mul(scratchPose.last().pose());
        scratchMat.set(mv);

        GpuBuffer indexBuf = quadIndices.getBuffer(starIndexCount);
        scratchUniformColor.set(starAlpha, starAlpha * 0.88f, starAlpha * 0.98f, starAlpha);
        GpuBufferSlice transform = RenderSystem.getDynamicUniforms().writeTransform(
                scratchMat,
                scratchUniformColor
        );

        renderPass.pushDebugGroup(DBG_STARS);
        renderPass.setPipeline(RenderSystem.getCompiledPipeline(starsPipeline, renderPass.activeSubpass()));
        RenderSystem.bindDefaultUniforms(renderPass);
        renderPass.setUniform("DynamicTransforms", transform);
        renderPass.setVertexBuffer(0, starBuffer.slice());
        renderPass.setIndexBuffer(indexBuf, quadIndices.type());
        renderPass.drawIndexed(0, 0, starIndexCount, 1, 0);
        renderPass.popDebugGroup();

        mv.popMatrix();
        scratchPose.popPose();
    }

    private void drawPositionColorFan(
            RenderPass renderPass,
            GpuBuffer vertexBuffer,
            int vertexCount,
            PoseStack poseStack,
            float r,
            float g,
            float b,
            float a,
            Supplier<String> debugLabel
    ) {
        Matrix4fStack mv = RenderSystem.getModelViewStack();
        mv.pushMatrix();
        mv.mul(poseStack.last().pose());
        scratchMat.set(mv);
        scratchUniformColor.set(r, g, b, a);
        GpuBufferSlice transform = RenderSystem.getDynamicUniforms().writeTransform(
                scratchMat,
                scratchUniformColor
        );

        renderPass.pushDebugGroup(debugLabel);
        renderPass.setPipeline(RenderSystem.getCompiledPipeline(sunriseSunsetPipeline, renderPass.activeSubpass()));
        RenderSystem.bindDefaultUniforms(renderPass);
        renderPass.setUniform("DynamicTransforms", transform);
        renderPass.setVertexBuffer(0, vertexBuffer.slice());
        renderPass.draw(vertexCount, 1, 0, 0);
        renderPass.popDebugGroup();

        mv.popMatrix();
    }

    // -------------------------------------------------------------------------
    // Static GpuBuffer builders (invoked once lazily on render thread)
    // -------------------------------------------------------------------------

    private static GpuBuffer buildSkyDiscBuffer(float yHeight, String label) {
        int byteSize = SKY_DISC_VERTS * DefaultVertexFormat.POSITION.getVertexSize();
        try (ByteBufferBuilder alloc = ByteBufferBuilder.exactlySized(byteSize)) {
            BufferBuilder buf = new BufferBuilder(
                    alloc, PrimitiveTopology.TRIANGLE_FAN, DefaultVertexFormat.POSITION);
            float radius = Math.signum(yHeight) * 512.0f;
            buf.addVertex(0.0f, yHeight, 0.0f);
            for (int deg = -180; deg <= 180; deg += 45) {
                float rad = deg * Mth.DEG_TO_RAD;
                buf.addVertex(radius * Mth.cos(rad), yHeight, 512.0f * Mth.sin(rad));
            }
            try (MeshData mesh = buf.buildOrThrow()) {
                return RenderSystem.getDevice().createBuffer(
                        () -> label, GpuBuffer.USAGE_VERTEX, mesh.vertexBuffer());
            }
        }
    }

    private static GpuBuffer buildRadialFanBuffer(
            int segments,
            float yDist,
            float radius,
            float centerAlpha,
            float edgeAlpha,
            String label
    ) {
        int verts = segments + 2;
        int byteSize = verts * DefaultVertexFormat.POSITION_COLOR.getVertexSize();
        try (ByteBufferBuilder alloc = ByteBufferBuilder.exactlySized(byteSize)) {
            BufferBuilder buf = new BufferBuilder(
                    alloc, PrimitiveTopology.TRIANGLE_FAN, DefaultVertexFormat.POSITION_COLOR);
            int centerColor = ARGB.white(centerAlpha);
            int edgeColor = ARGB.white(edgeAlpha);
            buf.addVertex(0.0f, yDist, 0.0f).setColor(centerColor);
            for (int i = 0; i <= segments; i++) {
                float angle = (float) (i * Math.PI * 2.0 / segments);
                // (cos, sin) winding matches SkyRenderer.buildSkyDisc (-Y normal facing camera at origin)
                float x = Mth.cos(angle) * radius;
                float z = Mth.sin(angle) * radius;
                buf.addVertex(x, yDist, z).setColor(edgeColor);
            }
            try (MeshData mesh = buf.buildOrThrow()) {
                return RenderSystem.getDevice().createBuffer(
                        () -> label, GpuBuffer.USAGE_VERTEX, mesh.vertexBuffer());
            }
        }
    }

    private static GpuBuffer buildPlanetDiscBuffer(
            int segments, float yDist, float radius, String label) {
        int verts = segments + 2;
        int byteSize = verts * DefaultVertexFormat.POSITION_COLOR.getVertexSize();
        try (ByteBufferBuilder alloc = ByteBufferBuilder.exactlySized(byteSize)) {
            BufferBuilder buf = new BufferBuilder(
                    alloc, PrimitiveTopology.TRIANGLE_FAN, DefaultVertexFormat.POSITION_COLOR);
            // Deep obsidian-pearl center transitioning to a softly lit rose-gold limb
            int coreColor = ARGB.color(255, 74, 52, 92);
            buf.addVertex(0.0f, yDist, 0.0f).setColor(coreColor);
            for (int i = 0; i <= segments; i++) {
                float angle = (float) (i * Math.PI * 2.0 / segments);
                float x = Mth.cos(angle) * radius;
                float z = Mth.sin(angle) * radius;
                // Directional sunlit crescent rim along +X/+Z
                float rimLight = 0.5f + 0.5f * Mth.sin(angle + 0.7f);
                int r = Math.clamp((int) (96 + rimLight * 155), 0, 255);
                int g = Math.clamp((int) (62 + rimLight * 126), 0, 255);
                int b = Math.clamp((int) (112 + rimLight * 112), 0, 255);
                buf.addVertex(x, yDist, z).setColor(ARGB.color(255, r, g, b));
            }
            try (MeshData mesh = buf.buildOrThrow()) {
                return RenderSystem.getDevice().createBuffer(
                        () -> label, GpuBuffer.USAGE_VERTEX, mesh.vertexBuffer());
            }
        }
    }

    private static GpuBuffer buildCrescentFanBuffer(
            int segments, float yDist, float radius, String label) {
        int verts = segments + 2;
        int byteSize = verts * DefaultVertexFormat.POSITION_COLOR.getVertexSize();
        try (ByteBufferBuilder alloc = ByteBufferBuilder.exactlySized(byteSize)) {
            BufferBuilder buf = new BufferBuilder(
                    alloc, PrimitiveTopology.TRIANGLE_FAN, DefaultVertexFormat.POSITION_COLOR);
            buf.addVertex(0.0f, yDist, 0.0f).setColor(ARGB.color(210, 255, 224, 240));
            for (int i = 0; i <= segments; i++) {
                float angle = (float) (i * Math.PI * 2.0 / segments);
                // Asymmetric radius sculpting a graceful luminous crescent silhouette
                float litSide = Math.clamp(Mth.sin(angle) * 0.65f + 0.55f, 0.15f, 1.0f);
                float x = Mth.cos(angle) * radius;
                float z = Mth.sin(angle) * radius;
                int alpha = (int) (litSide * 220.0f);
                buf.addVertex(x, yDist, z).setColor(ARGB.color(alpha, 255, 200, 232));
            }
            try (MeshData mesh = buf.buildOrThrow()) {
                return RenderSystem.getDevice().createBuffer(
                        () -> label, GpuBuffer.USAGE_VERTEX, mesh.vertexBuffer());
            }
        }
    }

    private static GpuBuffer buildNebulaRibbonBuffer(int segments, float yDist, String label) {
        int verts = segments + 2;
        int byteSize = verts * DefaultVertexFormat.POSITION_COLOR.getVertexSize();
        try (ByteBufferBuilder alloc = ByteBufferBuilder.exactlySized(byteSize)) {
            BufferBuilder buf = new BufferBuilder(
                    alloc, PrimitiveTopology.TRIANGLE_FAN, DefaultVertexFormat.POSITION_COLOR);
            buf.addVertex(0.0f, yDist, 0.0f).setColor(ARGB.color(175, 255, 165, 228));
            for (int i = 0; i <= segments; i++) {
                float angle = (float) (i * Math.PI * 2.0 / segments);
                float wave = 1.0f + 0.18f * Mth.sin(angle * 3.0f);
                float x = Mth.cos(angle) * 72.0f * wave;
                float z = Mth.sin(angle) * 58.0f * wave;
                buf.addVertex(x, yDist - 8.0f, z).setColor(ARGB.color(0, 210, 120, 255));
            }
            try (MeshData mesh = buf.buildOrThrow()) {
                return RenderSystem.getDevice().createBuffer(
                        () -> label, GpuBuffer.USAGE_VERTEX, mesh.vertexBuffer());
            }
        }
    }

    private static GpuBuffer buildCelestialQuad(String label, TextureAtlasSprite sprite, float halfSize) {
        int byteSize = 4 * DefaultVertexFormat.POSITION_TEX.getVertexSize();
        try (ByteBufferBuilder alloc = ByteBufferBuilder.exactlySized(byteSize)) {
            BufferBuilder buf = new BufferBuilder(
                    alloc, PrimitiveTopology.QUADS, DefaultVertexFormat.POSITION_TEX);
            float u0 = sprite.getU0();
            float u1 = sprite.getU1();
            float v0 = sprite.getV0();
            float v1 = sprite.getV1();
            buf.addVertex(-halfSize, 100.0f, -halfSize).setUv(u0, v0);
            buf.addVertex(halfSize, 100.0f, -halfSize).setUv(u1, v0);
            buf.addVertex(halfSize, 100.0f, halfSize).setUv(u1, v1);
            buf.addVertex(-halfSize, 100.0f, halfSize).setUv(u0, v1);
            try (MeshData mesh = buf.buildOrThrow()) {
                return RenderSystem.getDevice().createBuffer(
                        () -> label, GpuBuffer.USAGE_VERTEX, mesh.vertexBuffer());
            }
        }
    }

    private GpuBuffer buildStarsBuffer() {
        RandomSource random = RandomSource.create(0x52A7E8C3L);
        int byteSize = STAR_COUNT * 4 * DefaultVertexFormat.POSITION.getVertexSize();
        try (ByteBufferBuilder alloc = ByteBufferBuilder.exactlySized(byteSize)) {
            BufferBuilder buf = new BufferBuilder(
                    alloc, PrimitiveTopology.QUADS, DefaultVertexFormat.POSITION);
            Vector3f dir = new Vector3f();
            Vector3f corner = new Vector3f();
            Vector3f up = new Vector3f();
            Vector3f right = new Vector3f();
            Vector3f orthoUp = new Vector3f();
            for (int i = 0; i < STAR_COUNT; i++) {
                float rx = random.nextFloat() * 2.0f - 1.0f;
                float ry = random.nextFloat() * 2.0f - 1.0f;
                float rz = random.nextFloat() * 2.0f - 1.0f;
                float lenSq = rx * rx + ry * ry + rz * rz;
                if (lenSq <= 0.0001f || lenSq >= 1.0f) {
                    continue;
                }
                dir.set(rx, ry, rz).normalize();
                float size = 0.14f + random.nextFloat() * 0.14f;
                float spin = random.nextFloat() * Mth.TWO_PI;
                // Orient quad perpendicular to star direction on 100-unit sky sphere (zero loop allocations)
                if (Math.abs(dir.y) > 0.95f) {
                    up.set(1.0f, 0.0f, 0.0f);
                } else {
                    up.set(0.0f, 1.0f, 0.0f);
                }
                right.set(up).cross(dir).normalize();
                orthoUp.set(dir).cross(right).normalize();
                float cos = Mth.cos(spin);
                float sin = Mth.sin(spin);
                float cx = dir.x * 100.0f;
                float cy = dir.y * 100.0f;
                float cz = dir.z * 100.0f;

                emitStarCorner(buf, corner, cx, cy, cz, right, orthoUp, -size, -size, cos, sin);
                emitStarCorner(buf, corner, cx, cy, cz, right, orthoUp, -size, size, cos, sin);
                emitStarCorner(buf, corner, cx, cy, cz, right, orthoUp, size, size, cos, sin);
                emitStarCorner(buf, corner, cx, cy, cz, right, orthoUp, size, -size, cos, sin);
            }
            try (MeshData mesh = buf.buildOrThrow()) {
                starIndexCount = mesh.drawState().indexCount();
                return RenderSystem.getDevice().createBuffer(
                        () -> "LatexDim Stars", GpuBuffer.USAGE_VERTEX | GpuBuffer.USAGE_COPY_DST, mesh.vertexBuffer());
            }
        }
    }

    private static void emitStarCorner(
            BufferBuilder buf,
            Vector3f scratch,
            float cx,
            float cy,
            float cz,
            Vector3f right,
            Vector3f up,
            float ox,
            float oy,
            float cos,
            float sin
    ) {
        float rx = ox * cos - oy * sin;
        float ry = ox * sin + oy * cos;
        scratch.set(
                cx + right.x * rx + up.x * ry,
                cy + right.y * rx + up.y * ry,
                cz + right.z * rx + up.z * ry
        );
        buf.addVertex(scratch.x, scratch.y, scratch.z);
    }

    @Override
    public void close() {
        closeQuietly(topSkyBuffer);
        closeQuietly(lowerSkyBuffer);
        closeQuietly(horizonGlowBuffer);
        closeQuietly(sunCoronaBuffer);
        closeQuietly(sunQuadBuffer);
        closeQuietly(ringedPlanetDiscBuffer);
        closeQuietly(ringedPlanetHaloBuffer);
        closeQuietly(crescentDiscBuffer);
        closeQuietly(nebulaRibbonBuffer);
        closeQuietly(starBuffer);
        topSkyBuffer = null;
        lowerSkyBuffer = null;
        horizonGlowBuffer = null;
        sunCoronaBuffer = null;
        sunQuadBuffer = null;
        ringedPlanetDiscBuffer = null;
        ringedPlanetHaloBuffer = null;
        crescentDiscBuffer = null;
        nebulaRibbonBuffer = null;
        starBuffer = null;
        celestialsAtlas = null;
        skyDiscPipeline = null;
        sunriseSunsetPipeline = null;
        celestialPipeline = null;
        starsPipeline = null;
        starIndexCount = 0;
        buffersInitialized = false;
    }

    /** Pure C1 smooth Hermite ramp supporting both ascending and descending edges. */
    public static float smoothHermite(float edge0, float edge1, float x) {
        if (edge0 == edge1) {
            return x < edge0 ? 0.0f : 1.0f;
        }
        float t = Math.clamp((x - edge0) / (edge1 - edge0), 0.0f, 1.0f);
        return t * t * (3.0f - 2.0f * t);
    }

    /** Smooth twilight golden-rose bell peaking near sunrise/sunset ({@code sunHeight ~ 0.04}). */
    public static float smoothTwilightBell(float sunHeight) {
        float d = (sunHeight - 0.04f) / 0.36f;
        return (float) Math.exp(-(d * d));
    }

    private static void closeQuietly(GpuBuffer buffer) {
        if (buffer != null && !buffer.isClosed()) {
            buffer.close();
        }
    }
}
