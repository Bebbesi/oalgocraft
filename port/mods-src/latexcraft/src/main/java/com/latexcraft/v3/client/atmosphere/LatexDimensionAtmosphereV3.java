package com.latexcraft.v3.client.atmosphere;

import com.latexcraft.v2.client.sky.LatexDimensionSkyRenderer;
import com.latexcraft.v2.client.sky.LatexSkyMath;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.fog.FogData;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ParticleStatus;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.material.FogType;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.ViewportEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.jetbrains.annotations.Nullable;

/**
 * Zero-GC client-only 62-biome atmospheric sky, fog, lightmap, and ambient VFX controller for
 * {@code latexcraft:latex_dimension} (Minecraft 26.4 / NeoForge 26.4.0.32-beta).
 *
 * <p>Designed to make the Latex Dimension look equally gorgeous with shaders <b>OFF</b> (vanilla
 * Vulkan / RenderPearl) and shaders <b>ON</b> (OalgoCraft-Bliss-Vulkan {@code F8}):
 * <ul>
 *   <li>Covers all <b>62 biomes</b> (12 existing V2 + 50 V3: 10 Lush, 10 Volcanic/Spire,
 *       10 Bioluminescent Aquatic, 10 Crystalline/Surreal, 10 Deep Subterranean Caverns) with
 *       distinct, harmonized fog, underwater, sky-horizon, and ambient lightmap profiles.</li>
 *   <li>Uses a zero-allocation 5-point horizontal spatial kernel + exponential temporal smoother
 *       so fog colors and distances glide seamlessly across biome and cavern transitions with
 *       zero popping.</li>
 *   <li>Preserves crystal-clear bioluminescent underwater optics (extended aquatic sightlines and
 *       vivid sapphire-cyan/indigo-violet scattering) and dramatic obsidian-crimson Molten Black
 *       Latex Lava immersion fog when shaders are OFF.</li>
 *   <li>Coexists cleanly with Iris/Bliss: continues supplying smoothly interpolated 62-biome fog
 *       colors to {@code uniform vec3 fogColor} while yielding vanilla fog plane clipping when
 *       Bliss volumetric fog is active.</li>
 * </ul>
 */
public final class LatexDimensionAtmosphereV3 {

    /** Total canonical biome count in LatexCraft V3 (12 existing V2 + 50 new V3). */
    public static final int EXPECTED_BIOME_COUNT = 62;

    /** Hard ceiling on V3 biome atmosphere accent particles emitted per client tick. */
    public static final int MAX_PARTICLES_PER_TICK = 8;

    /** Canonical dimension key for {@code latexcraft:latex_dimension}. */
    public static final ResourceKey<Level> LATEX_DIMENSION_KEY =
            ResourceKey.create(Registries.DIMENSION, Identifier.fromNamespaceAndPath("latexcraft", "latex_dimension"));

    /** Spatial horizontal probe offset (blocks) for 5-point cross biome averaging. */
    private static final int SPATIAL_KERNEL_OFFSET = 8;

    /** Exponential smoothing time constants (seconds). */
    public static final float SURFACE_SMOOTH_TAU_SEC = 1.65f;
    public static final float CAVERN_SMOOTH_TAU_SEC = 0.90f;
    private static final float TICK_DT_SEC = 0.05f;
    private static final double TELEPORT_SNAP_DIST_SQ = 64.0 * 64.0;

    /** Thematic grouping across all 62 Latex Dimension biomes. */
    public enum BiomeTheme {
        LUSH,
        VOLCANIC,
        AQUATIC,
        CRYSTALLINE,
        CAVERN_BIOLUM,
        CAVERN_MOLTEN
    }

    /** Immutable per-biome atmospheric optics profile (all RGB components normalized in [0, 1]). */
    public record BiomeAtmosphereProfile(
            String biomePath,
            BiomeTheme theme,
            float dayFogR,
            float dayFogG,
            float dayFogB,
            float nightFogR,
            float nightFogG,
            float nightFogB,
            float waterFogR,
            float waterFogG,
            float waterFogB,
            float skyHorizonR,
            float skyHorizonG,
            float skyHorizonB,
            float lightmapR,
            float lightmapG,
            float lightmapB,
            float fogStartScale,
            float fogEndScale,
            float underwaterEndBlocks,
            boolean cavernBiome
    ) {
        public BiomeAtmosphereProfile {
            if (biomePath == null || biomePath.isBlank()) {
                throw new IllegalArgumentException("biomePath must be non-blank");
            }
            if (theme == null) {
                throw new IllegalArgumentException("theme must be non-null");
            }
            if (!(fogStartScale >= 0.0f && fogEndScale > fogStartScale)) {
                throw new IllegalArgumentException("Invalid fog scales for " + biomePath);
            }
            if (!(underwaterEndBlocks >= 12.0f && underwaterEndBlocks <= 96.0f)) {
                throw new IllegalArgumentException("Invalid underwaterEndBlocks for " + biomePath);
            }
        }
    }

    /** Reusable zero-GC output struct populated by {@link #evaluateAtmosphere}. */
    public static final class AtmosphereOutput {
        public float fogR;
        public float fogG;
        public float fogB;
        public float skyR;
        public float skyG;
        public float skyB;
        public float lightmapR;
        public float lightmapG;
        public float lightmapB;
        public float fogStart;
        public float fogEnd;
    }

    /** Molten Black Latex Lava submerged fog RGB (deep obsidian-crimson ember). */
    public static final float MOLTEN_LAVA_FOG_R = 0.22f;
    public static final float MOLTEN_LAVA_FOG_G = 0.032f;
    public static final float MOLTEN_LAVA_FOG_B = 0.054f;

    /** Default fallback profile when a biome is unrecognized. */
    public static final BiomeAtmosphereProfile DEFAULT_PROFILE = profile(
            "velvet_rubber_forest", BiomeTheme.LUSH,
            0xDC7B9E, 0x3C1438, 0x164E68, 0xF395B8, 0xFFF0EC, 0.62f, 0.96f, 36.0f, false);

    private static final Map<String, BiomeAtmosphereProfile> BIOME_PROFILES = buildAll62Profiles();
    private static final Set<String> BIOME_IDS_VIEW = Collections.unmodifiableSet(BIOME_PROFILES.keySet());

    // Pre-allocated DustParticleOptions for zero-GC V3 biome atmospheric motes
    private static final DustParticleOptions VOLC_EMBER_CRIMSON = new DustParticleOptions(0xFF3458, 0.78f);
    private static final DustParticleOptions VOLC_EMBER_AMBER = new DustParticleOptions(0xFF8C36, 0.68f);
    private static final DustParticleOptions AQUA_BIO_CYAN = new DustParticleOptions(0x36F0FF, 0.74f);
    private static final DustParticleOptions AQUA_BIO_VIOLET = new DustParticleOptions(0xB466FF, 0.66f);
    private static final DustParticleOptions LUSH_DEW_EMERALD = new DustParticleOptions(0x78F2B8, 0.62f);
    private static final DustParticleOptions LUSH_POLLEN_ROSE = new DustParticleOptions(0xFFB4D2, 0.60f);
    private static final DustParticleOptions CRYS_PRISM_ICE = new DustParticleOptions(0xC8ECFF, 0.70f);
    private static final DustParticleOptions CRYS_PRISM_AMETHYST = new DustParticleOptions(0xDF96FF, 0.72f);

    // Zero-GC reusable scratch objects (client thread only)
    private static final BlockPos.MutableBlockPos SCRATCH_POS = new BlockPos.MutableBlockPos();
    private static final AtmosphereOutput SCRATCH_OUT = new AtmosphereOutput();
    private static final Map<Biome, BiomeAtmosphereProfile> BIOME_OBJECT_CACHE = new IdentityHashMap<>(96);
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    // Smoothed live client state (primitively stored, zero heap allocs)
    private static boolean initializedState;
    private static int lastLevelIdentity;
    private static double lastCamX;
    private static double lastCamY;
    private static double lastCamZ;

    private static float smoothDayFogR = DEFAULT_PROFILE.dayFogR();
    private static float smoothDayFogG = DEFAULT_PROFILE.dayFogG();
    private static float smoothDayFogB = DEFAULT_PROFILE.dayFogB();
    private static float smoothNightFogR = DEFAULT_PROFILE.nightFogR();
    private static float smoothNightFogG = DEFAULT_PROFILE.nightFogG();
    private static float smoothNightFogB = DEFAULT_PROFILE.nightFogB();
    private static float smoothWaterFogR = DEFAULT_PROFILE.waterFogR();
    private static float smoothWaterFogG = DEFAULT_PROFILE.waterFogG();
    private static float smoothWaterFogB = DEFAULT_PROFILE.waterFogB();
    private static float smoothSkyR = DEFAULT_PROFILE.skyHorizonR();
    private static float smoothSkyG = DEFAULT_PROFILE.skyHorizonG();
    private static float smoothSkyB = DEFAULT_PROFILE.skyHorizonB();
    private static float smoothLightR = DEFAULT_PROFILE.lightmapR();
    private static float smoothLightG = DEFAULT_PROFILE.lightmapG();
    private static float smoothLightB = DEFAULT_PROFILE.lightmapB();
    private static float smoothFogStartScale = DEFAULT_PROFILE.fogStartScale();
    private static float smoothFogEndScale = DEFAULT_PROFILE.fogEndScale();
    private static float smoothUnderwaterEnd = DEFAULT_PROFILE.underwaterEndBlocks();
    private static float smoothCavernFactor;
    private static float smoothMoltenCaveWeight;
    private static BiomeTheme activeCenterTheme = BiomeTheme.LUSH;

    private LatexDimensionAtmosphereV3() {}

    /**
     * Zero-arg client registration entry point matching {@code V3_FRAGMENT_SCHEMA.md}.
     * Idempotently attaches game-bus listeners on {@link NeoForge#EVENT_BUS}. Call strictly on {@code Dist.CLIENT}.
     */
    public static void register() {
        if (REGISTERED.compareAndSet(false, true)) {
            NeoForge.EVENT_BUS.addListener(LatexDimensionAtmosphereV3::onClientTick);
            NeoForge.EVENT_BUS.addListener(LatexDimensionAtmosphereV3::onComputeFogColor);
            NeoForge.EVENT_BUS.addListener(LatexDimensionAtmosphereV3::onRenderFog);
        }
    }

    /** Mod-bus client bootstrap alias forwarding to {@link #register()}. */
    public static void initClient(@Nullable IEventBus modEventBus) {
        register();
    }

    /** Returns {@code true} once client event listeners have been registered. */
    public static boolean isRegistered() {
        return REGISTERED.get();
    }

    /** Resets cached smoothed state on disconnect / dimension change. */
    public static void reset() {
        initializedState = false;
        lastLevelIdentity = 0;
        smoothCavernFactor = 0.0f;
        smoothMoltenCaveWeight = 0.0f;
        activeCenterTheme = BiomeTheme.LUSH;
        BIOME_OBJECT_CACHE.clear();
    }

    /** Returns an unmodifiable ordered set of all 62 registered Latex Dimension biome path IDs. */
    public static Set<String> all62BiomeIds() {
        return BIOME_IDS_VIEW;
    }

    /** Looks up a biome's atmospheric profile by path or full {@code latexcraft:<path>} ID. */
    public static BiomeAtmosphereProfile getProfile(@Nullable String biomeIdOrPath) {
        if (biomeIdOrPath == null || biomeIdOrPath.isBlank()) {
            return DEFAULT_PROFILE;
        }
        String path = biomeIdOrPath;
        int colon = path.indexOf(':');
        if (colon >= 0 && colon + 1 < path.length()) {
            path = path.substring(colon + 1);
        }
        BiomeAtmosphereProfile exact = BIOME_PROFILES.get(path);
        if (exact != null) {
            return exact;
        }
        if (path.startsWith("v3_volc_")) {
            return BIOME_PROFILES.get("v3_volc_molten_latex_caldera");
        }
        if (path.startsWith("v3_aqua_")) {
            return BIOME_PROFILES.get("v3_aqua_bioluminescent_trench");
        }
        if (path.startsWith("v3_crys_")) {
            return BIOME_PROFILES.get("v3_crys_prismatic_quartz_spirelands");
        }
        if (path.startsWith("v3_cave_")) {
            return BIOME_PROFILES.get("v3_cave_flooded_biolum_grotto");
        }
        if (path.startsWith("v3_lush_")) {
            return BIOME_PROFILES.get("v3_lush_primeval_rubber_rainforest");
        }
        return DEFAULT_PROFILE;
    }

    /** Returns the current temporally smoothed ambient lightmap tint RGB into {@code outRgb[0..2]}. */
    public static void copyCurrentLightmapTint(float[] outRgb) {
        if (outRgb == null || outRgb.length < 3) {
            return;
        }
        outRgb[0] = smoothLightR;
        outRgb[1] = smoothLightG;
        outRgb[2] = smoothLightB;
    }

    /** Returns the current temporally smoothed sky horizon RGB into {@code outRgb[0..2]}. */
    public static void copyCurrentSkyHorizonTint(float[] outRgb) {
        if (outRgb == null || outRgb.length < 3) {
            return;
        }
        outRgb[0] = smoothSkyR;
        outRgb[1] = smoothSkyG;
        outRgb[2] = smoothSkyB;
    }

    // -------------------------------------------------------------------------
    // NeoForge 26.4 Client Event Handlers
    // -------------------------------------------------------------------------

    public static void onClientTick(ClientTickEvent.Post event) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return;
        }
        ClientLevel level = mc.level;
        LivingEntity player = mc.player;
        if (level == null || player == null) {
            if (initializedState) {
                reset();
            }
            return;
        }
        if (mc.isPaused()) {
            return;
        }

        int levelId = System.identityHashCode(level);
        if (levelId != lastLevelIdentity) {
            reset();
            lastLevelIdentity = levelId;
        }
        if (!level.dimension().equals(LATEX_DIMENSION_KEY)) {
            if (initializedState) {
                reset();
            }
            return;
        }

        double px = player.getX();
        double py = player.getY();
        double pz = player.getZ();

        boolean snap = !initializedState;
        if (!snap) {
            double dx = px - lastCamX;
            double dy = py - lastCamY;
            double dz = pz - lastCamZ;
            if (dx * dx + dy * dy + dz * dz > TELEPORT_SNAP_DIST_SQ) {
                snap = true;
            }
        }
        lastCamX = px;
        lastCamY = py;
        lastCamZ = pz;

        sampleAndSmoothBiomes(level, px, py, pz, snap);

        ParticleStatus status = mc.options != null ? mc.options.particles().get() : ParticleStatus.ALL;
        int budget = particleBudgetFor(status, level.getGameTime());
        if (budget > 0) {
            emitThemeAtmosphereParticles(level, level.getRandom(), px, py, pz, activeCenterTheme, budget);
        }
    }

    public static void onComputeFogColor(ViewportEvent.ComputeFogColor event) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.level == null || !mc.level.dimension().equals(LATEX_DIMENSION_KEY)) {
            return;
        }
        Camera camera = event.getCamera();
        if (camera == null) {
            return;
        }
        FogType fogType = camera.getFogType();
        if (fogType == FogType.POWDER_SNOW) {
            return;
        }

        ClientLevel level = mc.level;
        if (!initializedState) {
            Vec3 pos = camera.position();
            sampleAndSmoothBiomes(level, pos.x, pos.y, pos.z, true);
        }

        long clockTime = level.getDefaultClockTime();
        float sunAngleRad = clockTicksToSunAngleRadians(clockTime);
        float day = LatexSkyMath.daylightFromSunAngle(sunAngleRad);
        float twilight = twilightBellFromDayFactor(day);
        boolean shadersActive = LatexDimensionSkyRenderer.isIrisShaderPackActive();

        evaluateSmoothedCurrent(day, twilight, fogType, shadersActive, 192.0f, SCRATCH_OUT);

        // Preserve vanilla fluid extensions when submerged in custom fluids?
        // For WATER (ocean/rivers/aquatic biomes), LAVA (molten black latex), and ATMOSPHERIC,
        // apply smooth biome-calibrated Latex Dimension optics.
        if (fogType == FogType.ATMOSPHERIC || fogType == FogType.NONE) {
            float blend = shadersActive ? 0.85f : 0.90f;
            event.setRed(Mth.lerp(blend, event.getRed(), SCRATCH_OUT.fogR));
            event.setGreen(Mth.lerp(blend, event.getGreen(), SCRATCH_OUT.fogG));
            event.setBlue(Mth.lerp(blend, event.getBlue(), SCRATCH_OUT.fogB));
        } else if (fogType == FogType.WATER) {
            event.setRed(Mth.lerp(0.82f, event.getRed(), SCRATCH_OUT.fogR));
            event.setGreen(Mth.lerp(0.82f, event.getGreen(), SCRATCH_OUT.fogG));
            event.setBlue(Mth.lerp(0.82f, event.getBlue(), SCRATCH_OUT.fogB));
        } else if (fogType == FogType.LAVA) {
            event.setRed(Mth.lerp(0.85f, event.getRed(), MOLTEN_LAVA_FOG_R));
            event.setGreen(Mth.lerp(0.85f, event.getGreen(), MOLTEN_LAVA_FOG_G));
            event.setBlue(Mth.lerp(0.85f, event.getBlue(), MOLTEN_LAVA_FOG_B));
        }
    }

    public static void onRenderFog(ViewportEvent.RenderFog event) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.level == null || !mc.level.dimension().equals(LATEX_DIMENSION_KEY)) {
            return;
        }
        // When Bliss Vulkan shaders (F8) are active, yield fog-plane clipping so Bliss volumetric fog
        // and Distant Horizons never get clipped prematurely by vanilla near/far fog planes.
        if (LatexDimensionSkyRenderer.isIrisShaderPackActive()) {
            return;
        }
        FogType fogType = event.getType();
        if (fogType == FogType.POWDER_SNOW) {
            return;
        }

        FogData fogData = event.getFogData();
        if (fogData == null) {
            return;
        }
        float baseFar = Math.max(event.getFarPlaneDistance(), 16.0f);
        long clockTime = mc.level.getDefaultClockTime();
        float sunAngleRad = clockTicksToSunAngleRadians(clockTime);
        float day = LatexSkyMath.daylightFromSunAngle(sunAngleRad);
        float twilight = twilightBellFromDayFactor(day);

        evaluateSmoothedCurrent(day, twilight, fogType, false, baseFar, SCRATCH_OUT);

        if (fogType == FogType.WATER) {
            // Crystal-clear underwater visibility across bioluminescent aquatic biomes with shaders OFF
            float targetStart = Math.max(1.5f, SCRATCH_OUT.fogStart);
            float targetEnd = Math.max(targetStart + 12.0f, SCRATCH_OUT.fogEnd);
            fogData.environmentalStart = targetStart;
            fogData.environmentalEnd = targetEnd;
            fogData.renderDistanceStart = Math.min(fogData.renderDistanceStart, targetStart);
            fogData.renderDistanceEnd = Math.max(fogData.renderDistanceEnd, targetEnd);
            event.setNearPlaneDistance(targetStart);
            event.setFarPlaneDistance(targetEnd);
        } else if (fogType == FogType.LAVA) {
            fogData.environmentalStart = 0.45f;
            fogData.environmentalEnd = 5.5f;
            event.setNearPlaneDistance(0.45f);
            event.setFarPlaneDistance(5.5f);
        } else if (fogType == FogType.ATMOSPHERIC || fogType == FogType.NONE) {
            float targetStart = clampFinite(SCRATCH_OUT.fogStart, 4.0f, baseFar * 0.92f);
            float targetEnd = clampFinite(SCRATCH_OUT.fogEnd, targetStart + 16.0f, baseFar * 1.15f);
            fogData.environmentalStart = targetStart;
            fogData.environmentalEnd = targetEnd;
            fogData.skyEnd = Math.max(fogData.skyEnd, targetEnd);
            event.setNearPlaneDistance(targetStart);
            event.setFarPlaneDistance(targetEnd);
        }
    }

    // -------------------------------------------------------------------------
    // Zero-GC 5-Point Spatial Kernel + Exponential Temporal Smoother
    // -------------------------------------------------------------------------

    private static void sampleAndSmoothBiomes(ClientLevel level, double px, double py, double pz, boolean snap) {
        int bx = Mth.floor(px);
        int by = Math.clamp(Mth.floor(py + 1.0), level.getMinY(), level.getMaxY() - 1);
        int bz = Mth.floor(pz);

        BiomeAtmosphereProfile center = resolveBiomeAt(level, bx, by, bz);
        BiomeAtmosphereProfile north = resolveBiomeAt(level, bx, by, bz - SPATIAL_KERNEL_OFFSET);
        BiomeAtmosphereProfile south = resolveBiomeAt(level, bx, by, bz + SPATIAL_KERNEL_OFFSET);
        BiomeAtmosphereProfile east = resolveBiomeAt(level, bx + SPATIAL_KERNEL_OFFSET, by, bz);
        BiomeAtmosphereProfile west = resolveBiomeAt(level, bx - SPATIAL_KERNEL_OFFSET, by, bz);
        activeCenterTheme = center.theme();

        // Weighted 5-point cross kernel (center 0.40, each cardinal neighbor 0.15)
        float tDayR = w5(center.dayFogR(), north.dayFogR(), south.dayFogR(), east.dayFogR(), west.dayFogR());
        float tDayG = w5(center.dayFogG(), north.dayFogG(), south.dayFogG(), east.dayFogG(), west.dayFogG());
        float tDayB = w5(center.dayFogB(), north.dayFogB(), south.dayFogB(), east.dayFogB(), west.dayFogB());
        float tNightR = w5(center.nightFogR(), north.nightFogR(), south.nightFogR(), east.nightFogR(), west.nightFogR());
        float tNightG = w5(center.nightFogG(), north.nightFogG(), south.nightFogG(), east.nightFogG(), west.nightFogG());
        float tNightB = w5(center.nightFogB(), north.nightFogB(), south.nightFogB(), east.nightFogB(), west.nightFogB());
        float tWaterR = w5(center.waterFogR(), north.waterFogR(), south.waterFogR(), east.waterFogR(), west.waterFogR());
        float tWaterG = w5(center.waterFogG(), north.waterFogG(), south.waterFogG(), east.waterFogG(), west.waterFogG());
        float tWaterB = w5(center.waterFogB(), north.waterFogB(), south.waterFogB(), east.waterFogB(), west.waterFogB());
        float tSkyR = w5(center.skyHorizonR(), north.skyHorizonR(), south.skyHorizonR(), east.skyHorizonR(), west.skyHorizonR());
        float tSkyG = w5(center.skyHorizonG(), north.skyHorizonG(), south.skyHorizonG(), east.skyHorizonG(), west.skyHorizonG());
        float tSkyB = w5(center.skyHorizonB(), north.skyHorizonB(), south.skyHorizonB(), east.skyHorizonB(), west.skyHorizonB());
        float tLightR = w5(center.lightmapR(), north.lightmapR(), south.lightmapR(), east.lightmapR(), west.lightmapR());
        float tLightG = w5(center.lightmapG(), north.lightmapG(), south.lightmapG(), east.lightmapG(), west.lightmapG());
        float tLightB = w5(center.lightmapB(), north.lightmapB(), south.lightmapB(), east.lightmapB(), west.lightmapB());
        float tStartScale = w5(center.fogStartScale(), north.fogStartScale(), south.fogStartScale(), east.fogStartScale(), west.fogStartScale());
        float tEndScale = w5(center.fogEndScale(), north.fogEndScale(), south.fogEndScale(), east.fogEndScale(), west.fogEndScale());
        float tUwEnd = w5(center.underwaterEndBlocks(), north.underwaterEndBlocks(), south.underwaterEndBlocks(), east.underwaterEndBlocks(), west.underwaterEndBlocks());

        SCRATCH_POS.set(bx, by, bz);
        int skyLight = level.isLoaded(SCRATCH_POS) ? level.getBrightness(LightLayer.SKY, SCRATCH_POS) : 15;
        float targetCavern = computeCavernDepthFactor(py, skyLight, center.cavernBiome());
        float targetMoltenCave = (center.theme() == BiomeTheme.CAVERN_MOLTEN || center.theme() == BiomeTheme.VOLCANIC) ? 1.0f : 0.0f;

        if (snap) {
            smoothDayFogR = tDayR;
            smoothDayFogG = tDayG;
            smoothDayFogB = tDayB;
            smoothNightFogR = tNightR;
            smoothNightFogG = tNightG;
            smoothNightFogB = tNightB;
            smoothWaterFogR = tWaterR;
            smoothWaterFogG = tWaterG;
            smoothWaterFogB = tWaterB;
            smoothSkyR = tSkyR;
            smoothSkyG = tSkyG;
            smoothSkyB = tSkyB;
            smoothLightR = tLightR;
            smoothLightG = tLightG;
            smoothLightB = tLightB;
            smoothFogStartScale = tStartScale;
            smoothFogEndScale = tEndScale;
            smoothUnderwaterEnd = tUwEnd;
            smoothCavernFactor = targetCavern;
            smoothMoltenCaveWeight = targetMoltenCave;
            initializedState = true;
            return;
        }

        float surfaceAlpha = expSmoothAlpha(TICK_DT_SEC, SURFACE_SMOOTH_TAU_SEC);
        float cavernAlpha = expSmoothAlpha(TICK_DT_SEC, CAVERN_SMOOTH_TAU_SEC);

        smoothDayFogR = Mth.lerp(surfaceAlpha, smoothDayFogR, tDayR);
        smoothDayFogG = Mth.lerp(surfaceAlpha, smoothDayFogG, tDayG);
        smoothDayFogB = Mth.lerp(surfaceAlpha, smoothDayFogB, tDayB);
        smoothNightFogR = Mth.lerp(surfaceAlpha, smoothNightFogR, tNightR);
        smoothNightFogG = Mth.lerp(surfaceAlpha, smoothNightFogG, tNightG);
        smoothNightFogB = Mth.lerp(surfaceAlpha, smoothNightFogB, tNightB);
        smoothWaterFogR = Mth.lerp(surfaceAlpha, smoothWaterFogR, tWaterR);
        smoothWaterFogG = Mth.lerp(surfaceAlpha, smoothWaterFogG, tWaterG);
        smoothWaterFogB = Mth.lerp(surfaceAlpha, smoothWaterFogB, tWaterB);
        smoothSkyR = Mth.lerp(surfaceAlpha, smoothSkyR, tSkyR);
        smoothSkyG = Mth.lerp(surfaceAlpha, smoothSkyG, tSkyG);
        smoothSkyB = Mth.lerp(surfaceAlpha, smoothSkyB, tSkyB);
        smoothLightR = Mth.lerp(surfaceAlpha, smoothLightR, tLightR);
        smoothLightG = Mth.lerp(surfaceAlpha, smoothLightG, tLightG);
        smoothLightB = Mth.lerp(surfaceAlpha, smoothLightB, tLightB);
        smoothFogStartScale = Mth.lerp(surfaceAlpha, smoothFogStartScale, tStartScale);
        smoothFogEndScale = Mth.lerp(surfaceAlpha, smoothFogEndScale, tEndScale);
        smoothUnderwaterEnd = Mth.lerp(surfaceAlpha, smoothUnderwaterEnd, tUwEnd);
        smoothCavernFactor = Mth.lerp(cavernAlpha, smoothCavernFactor, targetCavern);
        smoothMoltenCaveWeight = Mth.lerp(cavernAlpha, smoothMoltenCaveWeight, targetMoltenCave);
    }

    private static BiomeAtmosphereProfile resolveBiomeAt(ClientLevel level, int x, int y, int z) {
        SCRATCH_POS.set(x, y, z);
        if (level.isOutsideBuildHeight(SCRATCH_POS) || !level.isLoaded(SCRATCH_POS)) {
            return DEFAULT_PROFILE;
        }
        Holder<Biome> holder = level.getBiome(SCRATCH_POS);
        Biome biomeObj = holder.value();
        BiomeAtmosphereProfile cached = BIOME_OBJECT_CACHE.get(biomeObj);
        if (cached != null) {
            return cached;
        }
        Optional<ResourceKey<Biome>> key = holder.unwrapKey();
        BiomeAtmosphereProfile resolved = key.isPresent()
                ? getProfile(key.get().identifier().getPath())
                : DEFAULT_PROFILE;
        BIOME_OBJECT_CACHE.put(biomeObj, resolved);
        return resolved;
    }

    private static void evaluateSmoothedCurrent(
            float dayFactor,
            float twilightFactor,
            FogType fogType,
            boolean shadersActive,
            float renderDistanceBlocks,
            AtmosphereOutput out
    ) {
        float d = LatexSkyMath.clamp01(dayFactor);
        float tw = LatexSkyMath.clamp01(twilightFactor);
        float cav = LatexSkyMath.clamp01(smoothCavernFactor);
        float safeRenderDist = Math.max(renderDistanceBlocks, 32.0f);

        if (fogType == FogType.WATER) {
            float uwDayLift = Mth.lerp(d, 0.58f, 1.0f);
            float caveDark = Mth.lerp(cav, 1.0f, 0.64f);
            out.fogR = LatexSkyMath.clamp01(smoothWaterFogR * uwDayLift * caveDark);
            out.fogG = LatexSkyMath.clamp01(smoothWaterFogG * uwDayLift * caveDark);
            out.fogB = LatexSkyMath.clamp01(smoothWaterFogB * uwDayLift * caveDark);
            out.fogStart = 1.5f;
            out.fogEnd = clampFinite(smoothUnderwaterEnd * Mth.lerp(cav, 1.0f, 0.78f), 16.0f, 72.0f);
        } else if (fogType == FogType.LAVA) {
            out.fogR = MOLTEN_LAVA_FOG_R;
            out.fogG = MOLTEN_LAVA_FOG_G;
            out.fogB = MOLTEN_LAVA_FOG_B;
            out.fogStart = 0.45f;
            out.fogEnd = 5.5f;
        } else {
            float surfR = Mth.lerp(d, smoothNightFogR, smoothDayFogR);
            float surfG = Mth.lerp(d, smoothNightFogG, smoothDayFogG);
            float surfB = Mth.lerp(d, smoothNightFogB, smoothDayFogB);

            // Warm gilded-orchid twilight infusion across dusk/dawn
            surfR = LatexSkyMath.clamp01(surfR + 0.11f * tw);
            surfG = LatexSkyMath.clamp01(surfG + 0.045f * tw);
            surfB = LatexSkyMath.clamp01(surfB + 0.030f * tw);

            // Deep cavern atmosphere transition (bioluminescent indigo-violet vs molten obsidian-crimson)
            float caveR = Mth.lerp(smoothMoltenCaveWeight, 0.095f, 0.24f);
            float caveG = Mth.lerp(smoothMoltenCaveWeight, 0.042f, 0.055f);
            float caveB = Mth.lerp(smoothMoltenCaveWeight, 0.185f, 0.085f);

            out.fogR = LatexSkyMath.clamp01(Mth.lerp(cav, surfR, caveR));
            out.fogG = LatexSkyMath.clamp01(Mth.lerp(cav, surfG, caveG));
            out.fogB = LatexSkyMath.clamp01(Mth.lerp(cav, surfB, caveB));

            float startScale = Mth.lerp(cav, smoothFogStartScale, 0.36f);
            float endScale = Mth.lerp(cav, smoothFogEndScale, 0.78f);
            out.fogStart = safeRenderDist * startScale;
            out.fogEnd = Math.max(out.fogStart + 16.0f, safeRenderDist * endScale);
        }

        out.skyR = LatexSkyMath.clamp01(Mth.lerp(cav, smoothSkyR * Mth.lerp(d, 0.28f, 1.0f), 0.10f));
        out.skyG = LatexSkyMath.clamp01(Mth.lerp(cav, smoothSkyG * Mth.lerp(d, 0.20f, 1.0f), 0.04f));
        out.skyB = LatexSkyMath.clamp01(Mth.lerp(cav, smoothSkyB * Mth.lerp(d, 0.38f, 1.0f), 0.18f));
        out.lightmapR = LatexSkyMath.clamp01(Mth.lerp(cav, smoothLightR, Mth.lerp(smoothMoltenCaveWeight, 0.86f, 1.00f)));
        out.lightmapG = LatexSkyMath.clamp01(Mth.lerp(cav, smoothLightG, Mth.lerp(smoothMoltenCaveWeight, 0.78f, 0.74f)));
        out.lightmapB = LatexSkyMath.clamp01(Mth.lerp(cav, smoothLightB, Mth.lerp(smoothMoltenCaveWeight, 1.00f, 0.78f)));
    }

    // -------------------------------------------------------------------------
    // Pure-Math Deterministic API (Headless JUnit Testable!)
    // -------------------------------------------------------------------------

    /**
     * Deterministically evaluates atmospheric fog, sky, lightmap, and distance planes for any of
     * the 62 biome profiles without requiring a live Minecraft client instance.
     */
    public static void evaluateAtmosphere(
            BiomeAtmosphereProfile profile,
            float dayFactor,
            float twilightFactor,
            float cavernFactor,
            FogType fogType,
            boolean shadersActive,
            float renderDistanceBlocks,
            AtmosphereOutput out
    ) {
        BiomeAtmosphereProfile p = profile != null ? profile : DEFAULT_PROFILE;
        float d = LatexSkyMath.clamp01(dayFactor);
        float tw = LatexSkyMath.clamp01(twilightFactor);
        float cav = LatexSkyMath.clamp01(cavernFactor);
        float moltenW = (p.theme() == BiomeTheme.CAVERN_MOLTEN || p.theme() == BiomeTheme.VOLCANIC) ? 1.0f : 0.0f;
        float safeRenderDist = Math.max(renderDistanceBlocks, 32.0f);

        if (fogType == FogType.WATER) {
            float uwDayLift = Mth.lerp(d, 0.58f, 1.0f);
            float caveDark = Mth.lerp(cav, 1.0f, 0.64f);
            out.fogR = LatexSkyMath.clamp01(p.waterFogR() * uwDayLift * caveDark);
            out.fogG = LatexSkyMath.clamp01(p.waterFogG() * uwDayLift * caveDark);
            out.fogB = LatexSkyMath.clamp01(p.waterFogB() * uwDayLift * caveDark);
            out.fogStart = 1.5f;
            out.fogEnd = clampFinite(p.underwaterEndBlocks() * Mth.lerp(cav, 1.0f, 0.78f), 16.0f, 72.0f);
        } else if (fogType == FogType.LAVA) {
            out.fogR = MOLTEN_LAVA_FOG_R;
            out.fogG = MOLTEN_LAVA_FOG_G;
            out.fogB = MOLTEN_LAVA_FOG_B;
            out.fogStart = 0.45f;
            out.fogEnd = 5.5f;
        } else {
            float surfR = Mth.lerp(d, p.nightFogR(), p.dayFogR());
            float surfG = Mth.lerp(d, p.nightFogG(), p.dayFogG());
            float surfB = Mth.lerp(d, p.nightFogB(), p.dayFogB());
            surfR = LatexSkyMath.clamp01(surfR + 0.11f * tw);
            surfG = LatexSkyMath.clamp01(surfG + 0.045f * tw);
            surfB = LatexSkyMath.clamp01(surfB + 0.030f * tw);

            float caveR = Mth.lerp(moltenW, 0.095f, 0.24f);
            float caveG = Mth.lerp(moltenW, 0.042f, 0.055f);
            float caveB = Mth.lerp(moltenW, 0.185f, 0.085f);

            out.fogR = LatexSkyMath.clamp01(Mth.lerp(cav, surfR, caveR));
            out.fogG = LatexSkyMath.clamp01(Mth.lerp(cav, surfG, caveG));
            out.fogB = LatexSkyMath.clamp01(Mth.lerp(cav, surfB, caveB));

            float startScale = Mth.lerp(cav, p.fogStartScale(), 0.36f);
            float endScale = Mth.lerp(cav, p.fogEndScale(), 0.78f);
            out.fogStart = shadersActive ? safeRenderDist * 0.85f : safeRenderDist * startScale;
            out.fogEnd = Math.max(out.fogStart + 16.0f, shadersActive ? safeRenderDist * 1.05f : safeRenderDist * endScale);
        }

        out.skyR = LatexSkyMath.clamp01(Mth.lerp(cav, p.skyHorizonR() * Mth.lerp(d, 0.28f, 1.0f), 0.10f));
        out.skyG = LatexSkyMath.clamp01(Mth.lerp(cav, p.skyHorizonG() * Mth.lerp(d, 0.20f, 1.0f), 0.04f));
        out.skyB = LatexSkyMath.clamp01(Mth.lerp(cav, p.skyHorizonB() * Mth.lerp(d, 0.38f, 1.0f), 0.18f));
        out.lightmapR = LatexSkyMath.clamp01(Mth.lerp(cav, p.lightmapR(), Mth.lerp(moltenW, 0.86f, 1.00f)));
        out.lightmapG = LatexSkyMath.clamp01(Mth.lerp(cav, p.lightmapG(), Mth.lerp(moltenW, 0.78f, 0.74f)));
        out.lightmapB = LatexSkyMath.clamp01(Mth.lerp(cav, p.lightmapB(), Mth.lerp(moltenW, 1.00f, 0.78f)));
    }

    /** Frame-rate-independent exponential smoothing factor {@code 1 - exp(-dt / tau)} in {@code [0, 1]}. */
    public static float expSmoothAlpha(float dtSeconds, float tauSeconds) {
        if (!Float.isFinite(dtSeconds) || dtSeconds <= 0.0f) {
            return 0.0f;
        }
        if (!Float.isFinite(tauSeconds) || tauSeconds <= 1e-4f) {
            return 1.0f;
        }
        return LatexSkyMath.clamp01(1.0f - (float) Math.exp(-dtSeconds / tauSeconds));
    }

    /** Computes smooth cavern depth factor in {@code [0, 1]} from player Y, sky light [0..15], and cavern flag. */
    public static float computeCavernDepthFactor(double playerY, int skyLight, boolean cavernBiome) {
        if (!Double.isFinite(playerY)) {
            return 0.0f;
        }
        float skyEnclosure = 1.0f - LatexSkyMath.smoothstep(1.0f, 7.0f, (float) skyLight);
        float depthRamp = 1.0f - LatexSkyMath.smoothstep(8.0f, 52.0f, (float) playerY);
        float base = skyEnclosure * (0.45f + 0.55f * depthRamp);
        if (cavernBiome) {
            return LatexSkyMath.clamp01(Math.max(base, 0.55f * skyEnclosure + 0.35f * depthRamp));
        }
        return LatexSkyMath.clamp01(base);
    }

    /** Converts Minecraft clock ticks [0..24000) to radians where 6000=noon(0), 18000=midnight(PI). */
    public static float clockTicksToSunAngleRadians(long clockTicks) {
        long tod = LatexSkyMath.normalizeTimeOfDay(clockTicks);
        float normalized = (float) ((tod - 6000L) / (double) LatexSkyMath.DAY_CYCLE_TICKS);
        return normalized * (float) (Math.PI * 2.0);
    }

    /** Smooth twilight bell peaking at 1.0 when {@code dayFactor == 0.5}, 0.0 at pure noon/midnight. */
    public static float twilightBellFromDayFactor(float dayFactor) {
        float d = LatexSkyMath.clamp01(dayFactor);
        return LatexSkyMath.clamp01(4.0f * d * (1.0f - d));
    }

    /** Returns capped per-tick particle budget respecting Minecraft's {@link ParticleStatus}. */
    public static int particleBudgetFor(@Nullable ParticleStatus status, long gameTime) {
        ParticleStatus effective = status != null ? status : ParticleStatus.ALL;
        return switch (effective) {
            case ALL -> (gameTime % 2L == 0L) ? 4 : 3;
            case DECREASED -> (gameTime % 3L == 0L) ? 2 : 1;
            case MINIMAL -> (gameTime % 6L == 0L) ? 1 : 0;
        };
    }

    // -------------------------------------------------------------------------
    // Zero-Alloc Biome Accent Particle Emitter (<= MAX_PARTICLES_PER_TICK)
    // -------------------------------------------------------------------------

    private static void emitThemeAtmosphereParticles(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            BiomeTheme theme,
            int budget
    ) {
        int clamped = Math.min(budget, MAX_PARTICLES_PER_TICK);
        int minY = level.getMinY();
        int maxY = level.getMaxY() - 1;

        for (int i = 0; i < clamped; i++) {
            double ox = px + (rand.nextDouble() - 0.5) * 24.0;
            double oy = py + (rand.nextDouble() - 0.25) * 10.0;
            double oz = pz + (rand.nextDouble() - 0.5) * 24.0;
            int by = Mth.floor(oy);
            if (by < minY || by >= maxY) {
                continue;
            }
            SCRATCH_POS.set(Mth.floor(ox), by, Mth.floor(oz));
            if (!level.isLoaded(SCRATCH_POS)) {
                continue;
            }
            boolean inFluid = !level.getBlockState(SCRATCH_POS).getFluidState().isEmpty();
            boolean inAir = level.getBlockState(SCRATCH_POS).isAir();

            switch (theme) {
                case VOLCANIC, CAVERN_MOLTEN -> {
                    if (inAir) {
                        DustParticleOptions ember = (rand.nextInt(3) == 0) ? VOLC_EMBER_AMBER : VOLC_EMBER_CRIMSON;
                        level.addParticle(ember, ox, oy, oz,
                                (rand.nextDouble() - 0.5) * 0.02, 0.028 + rand.nextDouble() * 0.022, (rand.nextDouble() - 0.5) * 0.02);
                    }
                }
                case AQUATIC, CAVERN_BIOLUM -> {
                    if (inFluid || inAir) {
                        DustParticleOptions bio = rand.nextBoolean() ? AQUA_BIO_CYAN : AQUA_BIO_VIOLET;
                        level.addParticle(bio, ox, oy, oz, 0.0, 0.014 + rand.nextDouble() * 0.016, 0.0);
                        if (inFluid && rand.nextInt(4) == 0) {
                            level.addParticle(ParticleTypes.GLOW, ox, oy, oz, 0.0, 0.01, 0.0);
                        }
                    }
                }
                case LUSH -> {
                    if (inAir) {
                        DustParticleOptions spore = rand.nextBoolean() ? LUSH_DEW_EMERALD : LUSH_POLLEN_ROSE;
                        level.addParticle(spore, ox, oy, oz, 0.018, -0.005 + rand.nextDouble() * 0.012, 0.012);
                    }
                }
                case CRYSTALLINE -> {
                    if (inAir) {
                        DustParticleOptions prism = rand.nextBoolean() ? CRYS_PRISM_ICE : CRYS_PRISM_AMETHYST;
                        level.addParticle(prism, ox, oy, oz, 0.0, 0.016, 0.0);
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Complete 62-Biome Atmospheric Registry
    // -------------------------------------------------------------------------

    private static Map<String, BiomeAtmosphereProfile> buildAll62Profiles() {
        Map<String, BiomeAtmosphereProfile> m = new LinkedHashMap<>(80);

        // --- 12 Existing V2 Latex Dimension Biomes ---
        add(m, profile("amethyst_crystal_savanna", BiomeTheme.CRYSTALLINE,
                0xE88FA8, 0x3E1848, 0x26486E, 0xF8A6BC, 0xFFEAE2, 0.72f, 1.02f, 36.0f, false));
        add(m, profile("bioluminescent_abyss_canyon", BiomeTheme.AQUATIC,
                0xC46CA8, 0x1E1240, 0x14587A, 0xE882B2, 0xE2EEFF, 0.66f, 0.96f, 46.0f, false));
        add(m, profile("bioluminescent_geode_caverns", BiomeTheme.CAVERN_BIOLUM,
                0x6E48A8, 0x241448, 0x1A5A88, 0x8E58C8, 0xDCE6FF, 0.42f, 0.80f, 44.0f, true));
        add(m, profile("containment_citadel_grounds", BiomeTheme.CRYSTALLINE,
                0xCE729C, 0x2C1838, 0x1C3854, 0xEC8FB7, 0xF2EBF6, 0.74f, 1.04f, 34.0f, false));
        add(m, profile("crimson_resin_grottos", BiomeTheme.VOLCANIC,
                0xD6627E, 0x3E1028, 0x381A32, 0xF895AD, 0xFFE4DC, 0.56f, 0.90f, 30.0f, false));
        add(m, profile("latex_basin", BiomeTheme.AQUATIC,
                0xD27AA6, 0x28143E, 0x164E6E, 0xEE98BF, 0xF5ECFF, 0.72f, 1.02f, 42.0f, false));
        add(m, profile("metallic_canopy_glades", BiomeTheme.LUSH,
                0xDF8AA9, 0x301A3C, 0x1E4C64, 0xF4A3C0, 0xF6F2FA, 0.64f, 0.96f, 34.0f, false));
        add(m, profile("obsidian_magma_abyss", BiomeTheme.CAVERN_MOLTEN,
                0x6C283C, 0x360C18, 0x3A1424, 0x94384E, 0xFFD8D0, 0.40f, 0.76f, 26.0f, true));
        add(m, profile("obsidian_spire_highlands", BiomeTheme.VOLCANIC,
                0xC86B8E, 0x2E122C, 0x1C2E48, 0xE88EB2, 0xFCEAE8, 0.64f, 0.96f, 34.0f, false));
        add(m, profile("pearlescent_latex_marsh", BiomeTheme.LUSH,
                0xDC8AB2, 0x321840, 0x24566E, 0xF0A2C8, 0xFAF0F8, 0.58f, 0.90f, 38.0f, false));
        add(m, profile("rubber_wastes", BiomeTheme.VOLCANIC,
                0xD47A88, 0x321426, 0x26283E, 0xF49EA3, 0xFFEAE4, 0.68f, 0.98f, 32.0f, false));
        add(m, profile("velvet_rubber_forest", BiomeTheme.LUSH,
                0xDC7B9E, 0x341436, 0x1C4C68, 0xF395B8, 0xFFF0EE, 0.60f, 0.94f, 36.0f, false));

        // --- 10 V3 Lush / Dense Wild Vegetation Biomes (lc1-bio-lush-10) ---
        add(m, profile("v3_lush_primeval_rubber_rainforest", BiomeTheme.LUSH,
                0xB492A8, 0x241B36, 0x165E6A, 0xD8A8C2, 0xF2F8EE, 0.56f, 0.90f, 38.0f, false));
        add(m, profile("v3_lush_weeping_white_canopy", BiomeTheme.LUSH,
                0xE4C4D8, 0x3A244A, 0x2C687E, 0xF6D8EA, 0xFCF8FF, 0.62f, 0.94f, 40.0f, false));
        add(m, profile("v3_lush_emerald_gloss_jungle", BiomeTheme.LUSH,
                0x9CA8A6, 0x1A2634, 0x146C6E, 0xC6B4C8, 0xECFAEE, 0.54f, 0.88f, 40.0f, false));
        add(m, profile("v3_lush_elastomer_mangroves", BiomeTheme.LUSH,
                0xAE8CA4, 0x201D38, 0x185C6C, 0xD2A0BE, 0xEEF6F2, 0.52f, 0.86f, 42.0f, false));
        add(m, profile("v3_lush_amber_sap_fen", BiomeTheme.LUSH,
                0xDC9884, 0x361B2C, 0x2E5456, 0xF4B49A, 0xFFF2DE, 0.54f, 0.88f, 34.0f, false));
        add(m, profile("v3_lush_velvet_moss_highlands", BiomeTheme.LUSH,
                0xC88CA8, 0x2A1A3C, 0x1E566E, 0xE6A6C4, 0xF4F2FA, 0.66f, 0.98f, 38.0f, false));
        add(m, profile("v3_lush_giant_canopy_sanctuary", BiomeTheme.LUSH,
                0xBC8EA8, 0x22183A, 0x185C72, 0xDEA8C6, 0xF2F6F4, 0.58f, 0.92f, 40.0f, false));
        add(m, profile("v3_lush_dewdrop_latex_meadow", BiomeTheme.LUSH,
                0xE4A4C2, 0x321C44, 0x226882, 0xF8BCD8, 0xFFF6FA, 0.72f, 1.02f, 42.0f, false));
        add(m, profile("v3_lush_overgrown_vine_gorge", BiomeTheme.LUSH,
                0xB87E9C, 0x241634, 0x1A5268, 0xDA98B8, 0xF2F0F4, 0.54f, 0.88f, 38.0f, false));
        add(m, profile("v3_lush_silkbark_oldgrowth", BiomeTheme.LUSH,
                0xD69CB8, 0x2E1A3E, 0x205A72, 0xEEB4D0, 0xFCF4F8, 0.60f, 0.94f, 38.0f, false));

        // --- 10 V3 Volcanic / Molten Black-Latex Lava & Spire Biomes (lc1-bio-volc-10) ---
        add(m, profile("v3_volc_obsidian_spire_wastes", BiomeTheme.VOLCANIC,
                0x9E445A, 0x280D1C, 0x241A30, 0xC65C74, 0xFFE2DC, 0.56f, 0.90f, 28.0f, false));
        add(m, profile("v3_volc_molten_latex_caldera", BiomeTheme.VOLCANIC,
                0x963244, 0x2E0A16, 0x361422, 0xBC4458, 0xFFD6CC, 0.48f, 0.84f, 24.0f, false));
        add(m, profile("v3_volc_black_lava_cascade_chasm", BiomeTheme.VOLCANIC,
                0x8E3046, 0x2A0A18, 0x301224, 0xB4425A, 0xFFD8D0, 0.50f, 0.86f, 26.0f, false));
        add(m, profile("v3_volc_emissive_needle_badlands", BiomeTheme.VOLCANIC,
                0xAE4864, 0x2C0E22, 0x281834, 0xD46280, 0xFFE0DC, 0.58f, 0.92f, 28.0f, false));
        add(m, profile("v3_volc_vulcanized_ash_flats", BiomeTheme.VOLCANIC,
                0xA46272, 0x261220, 0x242032, 0xC87E8E, 0xF6E6E4, 0.54f, 0.88f, 30.0f, false));
        add(m, profile("v3_volc_cinder_rubber_crags", BiomeTheme.VOLCANIC,
                0xA03E4E, 0x2A0D18, 0x2E1626, 0xC45466, 0xFFDCD4, 0.52f, 0.88f, 28.0f, false));
        add(m, profile("v3_volc_sulfur_vent_basin", BiomeTheme.VOLCANIC,
                0xBC705A, 0x30161A, 0x362C2C, 0xDE8E74, 0xFFE8CC, 0.50f, 0.86f, 28.0f, false));
        add(m, profile("v3_volc_charred_polymer_canyon", BiomeTheme.VOLCANIC,
                0x924052, 0x240C1A, 0x24182C, 0xB8566C, 0xFADED8, 0.54f, 0.88f, 28.0f, false));
        add(m, profile("v3_volc_shattered_gloss_monoliths", BiomeTheme.VOLCANIC,
                0xAA5276, 0x2A102A, 0x241C3C, 0xCE6E94, 0xFCE4EC, 0.62f, 0.94f, 32.0f, false));
        add(m, profile("v3_volc_magma_vein_pillars", BiomeTheme.VOLCANIC,
                0x9C384C, 0x2C0C1A, 0x341426, 0xC24C64, 0xFFD8D0, 0.52f, 0.86f, 26.0f, false));

        // --- 10 V3 Bioluminescent Aquatic / Abyssal / Coastal Biomes (lc1-bio-aqua-10) ---
        add(m, profile("v3_aqua_bioluminescent_trench", BiomeTheme.AQUATIC,
                0x9C84C8, 0x121A44, 0x0E5278, 0xBC9EE0, 0xDCF4FF, 0.78f, 1.06f, 54.0f, false));
        add(m, profile("v3_aqua_neon_coral_goo_reef", BiomeTheme.AQUATIC,
                0xB496CE, 0x18204A, 0x14728A, 0xD4B2E6, 0xE6FCFF, 0.80f, 1.08f, 56.0f, false));
        add(m, profile("v3_aqua_luminous_kelp_abyss", BiomeTheme.AQUATIC,
                0x9498C4, 0x122240, 0x106878, 0xB4B2DC, 0xD8FAF6, 0.76f, 1.04f, 52.0f, false));
        add(m, profile("v3_aqua_phosphor_tidepools", BiomeTheme.AQUATIC,
                0xB8A6D4, 0x1C244E, 0x1C7C92, 0xD8C0EC, 0xECFEFF, 0.78f, 1.06f, 50.0f, false));
        add(m, profile("v3_aqua_opalescent_latex_lagoon", BiomeTheme.AQUATIC,
                0xD2A4CE, 0x26204C, 0x247492, 0xECBEE6, 0xF6F6FF, 0.80f, 1.08f, 52.0f, false));
        add(m, profile("v3_aqua_abyssal_thermal_chimneys", BiomeTheme.AQUATIC,
                0x9A6EA6, 0x1E1238, 0x18486A, 0xBE88C2, 0xE8E4F8, 0.72f, 1.02f, 46.0f, false));
        add(m, profile("v3_aqua_sunken_resin_atoll", BiomeTheme.AQUATIC,
                0xC896C0, 0x221C44, 0x1C6A84, 0xE4B2DA, 0xF4F4FC, 0.78f, 1.06f, 50.0f, false));
        add(m, profile("v3_aqua_midnight_jellyfish_sea", BiomeTheme.AQUATIC,
                0x9676C6, 0x14123E, 0x164482, 0xB490E0, 0xE0ECFF, 0.78f, 1.06f, 54.0f, false));
        add(m, profile("v3_aqua_glowing_estuary", BiomeTheme.AQUATIC,
                0xB49EC8, 0x1A2246, 0x187488, 0xD4B8E0, 0xE8FAF8, 0.74f, 1.04f, 48.0f, false));
        add(m, profile("v3_aqua_crystal_shore_sea", BiomeTheme.AQUATIC,
                0xC6A2D6, 0x1E224C, 0x207C9C, 0xE2BCEE, 0xF0FAFF, 0.82f, 1.08f, 56.0f, false));

        // --- 10 V3 Surreal Crystalline / Chrome / Fanatic Biomes (lc1-bio-crys-10) ---
        add(m, profile("v3_crys_prismatic_quartz_spirelands", BiomeTheme.CRYSTALLINE,
                0xD6A6E4, 0x2A1A52, 0x286892, 0xEEBEF6, 0xF6F2FF, 0.82f, 1.08f, 44.0f, false));
        add(m, profile("v3_crys_cinnabar_crystal_steppe", BiomeTheme.CRYSTALLINE,
                0xE08498, 0x38142E, 0x323854, 0xF69EB2, 0xFFEAE8, 0.78f, 1.06f, 38.0f, false));
        add(m, profile("v3_crys_chrome_monolith_plains", BiomeTheme.CRYSTALLINE,
                0xC2A8CC, 0x221E3E, 0x224E6E, 0xDCC2E4, 0xF2F6FC, 0.84f, 1.10f, 40.0f, false));
        add(m, profile("v3_crys_mirror_gloss_salt_flats", BiomeTheme.CRYSTALLINE,
                0xE2C4DC, 0x322248, 0x2C6A88, 0xF6DCF0, 0xFCFAFF, 0.86f, 1.10f, 44.0f, false));
        add(m, profile("v3_crys_fanatic_cathedral_wastes", BiomeTheme.CRYSTALLINE,
                0xBE749A, 0x2C1232, 0x242A48, 0xDA8EB4, 0xF8E8F0, 0.74f, 1.02f, 36.0f, false));
        add(m, profile("v3_crys_shattered_containment_grounds", BiomeTheme.CRYSTALLINE,
                0xB686AE, 0x22183A, 0x1E4666, 0xD2A0C8, 0xEEF2FA, 0.76f, 1.04f, 38.0f, false));
        add(m, profile("v3_crys_violet_resonant_dunes", BiomeTheme.CRYSTALLINE,
                0xCC8ED6, 0x2C144C, 0x264A7E, 0xE6A8EE, 0xF6ECFF, 0.80f, 1.06f, 40.0f, false));
        add(m, profile("v3_crys_alabaster_rubber_terraces", BiomeTheme.CRYSTALLINE,
                0xE6C6D4, 0x362040, 0x2C647E, 0xFADCE8, 0xFFFAFC, 0.82f, 1.08f, 42.0f, false));
        add(m, profile("v3_crys_electro_polymer_marsh", BiomeTheme.CRYSTALLINE,
                0xA696CE, 0x1C1E48, 0x186E8E, 0xC4B2E6, 0xE8F6FF, 0.68f, 0.98f, 44.0f, false));
        add(m, profile("v3_crys_sovereign_crown_plateau", BiomeTheme.CRYSTALLINE,
                0xCE84B4, 0x2E1442, 0x264270, 0xE89ECE, 0xFCEEF6, 0.82f, 1.08f, 42.0f, false));

        // --- 10 V3 Deep Subterranean Cavern Biomes (lc1-bio-cave-10) ---
        add(m, profile("v3_cave_flooded_biolum_grotto", BiomeTheme.CAVERN_BIOLUM,
                0x466CA8, 0x14264E, 0x146E8E, 0x5E84C2, 0xD4F4FF, 0.44f, 0.82f, 48.0f, true));
        add(m, profile("v3_cave_molten_latex_magma_vault", BiomeTheme.CAVERN_MOLTEN,
                0x742438, 0x340A16, 0x3A1220, 0x98344C, 0xFFD4CA, 0.38f, 0.74f, 24.0f, true));
        add(m, profile("v3_cave_hanging_tendril_caverns", BiomeTheme.CAVERN_BIOLUM,
                0x6A3C7E, 0x241036, 0x203E68, 0x86549C, 0xECE4FA, 0.42f, 0.78f, 38.0f, true));
        add(m, profile("v3_cave_abyssal_geode_labyrinth", BiomeTheme.CAVERN_BIOLUM,
                0x6646A6, 0x201246, 0x1C5286, 0x825EC2, 0xE2E8FF, 0.44f, 0.82f, 44.0f, true));
        add(m, profile("v3_cave_vulcanized_dripstone_chasm", BiomeTheme.CAVERN_MOLTEN,
                0x68364A, 0x281020, 0x282038, 0x864A62, 0xF4DCE0, 0.42f, 0.78f, 30.0f, true));
        add(m, profile("v3_cave_spore_lantern_hollows", BiomeTheme.CAVERN_BIOLUM,
                0x5A669E, 0x1A2246, 0x186684, 0x7682BA, 0xE0F6FA, 0.44f, 0.82f, 44.0f, true));
        add(m, profile("v3_cave_obsidian_root_tunnels", BiomeTheme.CAVERN_MOLTEN,
                0x5A2C46, 0x220E20, 0x241C36, 0x763E5E, 0xF0DCE8, 0.40f, 0.76f, 32.0f, true));
        add(m, profile("v3_cave_sunken_fanatic_catacombs", BiomeTheme.CAVERN_MOLTEN,
                0x6E304C, 0x2A0E22, 0x2A1A36, 0x8E4466, 0xF6DCE4, 0.40f, 0.76f, 30.0f, true));
        add(m, profile("v3_cave_liquid_white_aquifers", BiomeTheme.CAVERN_BIOLUM,
                0x887CA8, 0x2C2446, 0x286C88, 0xA69AC4, 0xF4F4FF, 0.46f, 0.84f, 44.0f, true));
        add(m, profile("v3_cave_deep_elastomer_core", BiomeTheme.CAVERN_MOLTEN,
                0x782840, 0x360C1C, 0x361428, 0x9C3A56, 0xFFD6D4, 0.38f, 0.74f, 26.0f, true));

        return Collections.unmodifiableMap(m);
    }

    private static void add(Map<String, BiomeAtmosphereProfile> map, BiomeAtmosphereProfile p) {
        if (map.put(p.biomePath(), p) != null) {
            throw new IllegalStateException("Duplicate biome atmosphere profile: " + p.biomePath());
        }
    }

    private static BiomeAtmosphereProfile profile(
            String path,
            BiomeTheme theme,
            int dayFogHex,
            int nightFogHex,
            int waterFogHex,
            int skyHex,
            int lightmapHex,
            float fogStartScale,
            float fogEndScale,
            float underwaterEndBlocks,
            boolean cavernBiome
    ) {
        return new BiomeAtmosphereProfile(
                path,
                theme,
                r(dayFogHex), g(dayFogHex), b(dayFogHex),
                r(nightFogHex), g(nightFogHex), b(nightFogHex),
                r(waterFogHex), g(waterFogHex), b(waterFogHex),
                r(skyHex), g(skyHex), b(skyHex),
                r(lightmapHex), g(lightmapHex), b(lightmapHex),
                fogStartScale,
                fogEndScale,
                underwaterEndBlocks,
                cavernBiome
        );
    }

    private static float w5(float c, float n, float s, float e, float w) {
        return c * 0.40f + (n + s + e + w) * 0.15f;
    }

    private static float r(int rgbHex) {
        return ((rgbHex >>> 16) & 0xFF) / 255.0f;
    }

    private static float g(int rgbHex) {
        return ((rgbHex >>> 8) & 0xFF) / 255.0f;
    }

    private static float b(int rgbHex) {
        return (rgbHex & 0xFF) / 255.0f;
    }

    private static float clampFinite(float value, float min, float max) {
        if (!Float.isFinite(value)) {
            return min;
        }
        return Math.max(min, Math.min(max, value));
    }
}
