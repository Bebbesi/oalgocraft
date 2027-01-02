package com.latexcraft.v2.client.fx;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.client.sky.LatexSkyMath;
import com.latexcraft.v2.dimension.ModDimensionV2;
import net.minecraft.client.Options;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ParticleStatus;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.state.BlockState;
import org.jetbrains.annotations.Nullable;

/**
 * Lightweight client-side nighttime falling glossy goo-orb rain FX for
 * {@code latexcraft:latex_dimension}.
 *
 * <p>Uses zero-allocation flat SoA primitive ring buffers ({@value #MAX_ORBS} active falling orbs
 * and {@value #MAX_SPLASH_RINGS} expanding ground-impact splash rings — zero per-frame heap
 * allocations, zero server load, and zero stored {@link ClientLevel} references). During nighttime
 * ({@code dayTime % 24000} in {@code [13000, 23000]}), luminous rose/obsidian/pearl orbs descend
 * with interpolated comet-like droplet trails, soft spatialized {@code GOO_RAIN_WHISTLE} audio,
 * and expanding multi-wave ground-impact radial splash rings with {@code GOO_RAIN_SPLASH} SFX.
 */
public final class NightGooRainFx {

    /** Bounded maximum simultaneous client-side falling goo orbs. */
    public static final int MAX_ORBS = 48;

    /** Bounded maximum simultaneous expanding ground-impact radial splash rings. */
    public static final int MAX_SPLASH_RINGS = 24;

    /** Number of animated expansion ticks per ground-impact radial splash ring. */
    public static final int SPLASH_RING_STAGES = 3;

    /** Dusk onset ramp start (time-of-day ticks) where first sparse goo orbs begin to descend. */
    public static final long DUSK_ONSET_START_TICK = 12500L;
    /** Full evening intensity start (time-of-day ticks). */
    public static final long DUSK_ONSET_END_TICK = 13500L;
    /** Midnight peak tick where falling goo-orb rain density crests at {@code 1.0}. */
    public static final long MIDNIGHT_PEAK_TICK = 18000L;
    /** Pre-dawn taper start (time-of-day ticks). */
    public static final long DAWN_TAPER_START_TICK = 22500L;
    /** Rosy sunrise clear tick (time-of-day ticks) where falling orbs finish tapering to {@code 0.0}. */
    public static final long DAWN_TAPER_END_TICK = 23500L;

    /** Canonical palette RGB values (rose-goo, obsidian-goo, pearl-goo). */
    public static final int ROSE_GOO_RGB = 0xD84FA8;
    public static final int OBSIDIAN_GOO_RGB = 0x1C1426;
    public static final int PEARL_GOO_RGB = 0xE8D8FF;

    /** Luminous soft-bloom outer trail tint RGB values matching each goo palette. */
    private static final int ROSE_HALO_RGB = 0xFF9CD4;
    private static final int OBSIDIAN_HALO_RGB = 0x6A3A8C;
    private static final int PEARL_HALO_RGB = 0xFFF0FF;

    /** Minimum camera Y elevation (inclusive) eligible for open-sky nocturnal goo-orb rain (blocks deep caverns). */
    public static final double MIN_SURFACE_CAMERA_Y = 48.0;

    /** Minimum sky light level allowing surface rain around partial overhangs when {@code canSeeSky} is false. */
    public static final int MIN_SKY_LIGHT_LEVEL = 12;

    /** Studio DSP SFX event IDs registered in {@link ModSoundsV2}. */
    public static final Identifier GOO_RAIN_SPLASH_ID = ModIdsV2.id(ModIdsV2.GOO_RAIN_SPLASH);
    public static final Identifier GOO_RAIN_WHISTLE_ID = ModIdsV2.id(ModIdsV2.GOO_RAIN_WHISTLE);

    private static final int MAX_ORB_LIFETIME_TICKS = 115;
    private static final double MIN_SPAWN_RADIUS = 3.5;
    private static final double MAX_SPAWN_RADIUS = 24.0;
    private static final double MIN_SPAWN_HEIGHT = 15.0;
    private static final double MAX_SPAWN_HEIGHT = 27.0;
    private static final double DESPAWN_DIST_SQ = 38.0 * 38.0;
    private static final int MIN_TICKS_BETWEEN_SPLASH_SFX = 26;
    private static final int MIN_TICKS_BETWEEN_WHISTLE_SFX = 85;

    // Reusable immutable DustParticleOptions per color (zero per-tick heap allocation)
    private static final DustParticleOptions[] ORB_CORE_PARTICLES = {
            new DustParticleOptions(ROSE_GOO_RGB, 1.52f),
            new DustParticleOptions(OBSIDIAN_GOO_RGB, 1.52f),
            new DustParticleOptions(PEARL_GOO_RGB, 1.48f)
    };
    private static final DustParticleOptions[] ORB_HALO_PARTICLES = {
            new DustParticleOptions(ROSE_HALO_RGB, 1.08f),
            new DustParticleOptions(OBSIDIAN_HALO_RGB, 1.02f),
            new DustParticleOptions(PEARL_HALO_RGB, 1.06f)
    };
    private static final DustParticleOptions[] ORB_TRAIL_PARTICLES = {
            new DustParticleOptions(ROSE_GOO_RGB, 0.72f),
            new DustParticleOptions(OBSIDIAN_GOO_RGB, 0.72f),
            new DustParticleOptions(PEARL_GOO_RGB, 0.70f)
    };
    private static final DustParticleOptions[] ORB_SPLASH_PARTICLES = {
            new DustParticleOptions(ROSE_GOO_RGB, 1.06f),
            new DustParticleOptions(OBSIDIAN_GOO_RGB, 1.06f),
            new DustParticleOptions(PEARL_GOO_RGB, 1.02f)
    };
    private static final DustParticleOptions[] ORB_RING_PARTICLES = {
            new DustParticleOptions(ROSE_HALO_RGB, 0.84f),
            new DustParticleOptions(OBSIDIAN_HALO_RGB, 0.82f),
            new DustParticleOptions(PEARL_HALO_RGB, 0.82f)
    };

    // Flat SoA bounded falling-orb ring buffer (zero per-tick heap allocations)
    private static final double[] ORB_X = new double[MAX_ORBS];
    private static final double[] ORB_Y = new double[MAX_ORBS];
    private static final double[] ORB_Z = new double[MAX_ORBS];
    private static final double[] ORB_VX = new double[MAX_ORBS];
    private static final double[] ORB_VY = new double[MAX_ORBS];
    private static final double[] ORB_VZ = new double[MAX_ORBS];
    private static final byte[] ORB_COLOR = new byte[MAX_ORBS];
    private static final short[] ORB_AGE = new short[MAX_ORBS];
    private static final boolean[] ORB_ACTIVE = new boolean[MAX_ORBS];

    // Flat SoA bounded ground-impact radial splash ring buffer (zero per-tick heap allocations)
    private static final double[] RING_X = new double[MAX_SPLASH_RINGS];
    private static final double[] RING_Y = new double[MAX_SPLASH_RINGS];
    private static final double[] RING_Z = new double[MAX_SPLASH_RINGS];
    private static final float[] RING_PHASE = new float[MAX_SPLASH_RINGS];
    private static final byte[] RING_COLOR = new byte[MAX_SPLASH_RINGS];
    private static final byte[] RING_STAGE = new byte[MAX_SPLASH_RINGS];
    private static final boolean[] RING_ACTIVE = new boolean[MAX_SPLASH_RINGS];

    private static final BlockPos.MutableBlockPos SCRATCH_POS = new BlockPos.MutableBlockPos();

    private static int nextOrbSlot;
    private static int activeOrbCount;
    private static int nextRingSlot;
    private static int activeRingCount;
    private static int lastLevelIdentity;
    private static long lastSplashSfxTick = Long.MIN_VALUE;
    private static long lastWhistleSfxTick = Long.MIN_VALUE;

    private NightGooRainFx() {}

    /**
     * Advances the nighttime falling goo-orb and expanding splash-ring buffers by one client tick.
     *
     * <p>Clears all active FX immediately when leaving {@code latexcraft:latex_dimension},
     * switching worlds, or setting particles to {@link ParticleStatus#MINIMAL}.
     */
    public static void tick(
            @Nullable ClientLevel level,
            @Nullable LivingEntity cameraEntity,
            @Nullable Options options
    ) {
        if (level == null || cameraEntity == null) {
            reset();
            return;
        }
        int levelIdentity = System.identityHashCode(level);
        if (levelIdentity != lastLevelIdentity) {
            reset();
            lastLevelIdentity = levelIdentity;
        }

        if (!level.dimension().equals(ModDimensionV2.LATEX_DIMENSION_KEY)) {
            if (activeOrbCount > 0 || activeRingCount > 0) {
                reset();
            }
            return;
        }

        ParticleStatus particleStatus = options != null ? options.particles().get() : ParticleStatus.ALL;
        boolean minimal = (particleStatus == ParticleStatus.MINIMAL);
        boolean decreased = (particleStatus == ParticleStatus.DECREASED);
        if (minimal && activeRingCount > 0) {
            clearSplashRings();
        }

        long clockTicks = level.getDefaultClockTime();
        float nightIntensity = twilightRainIntensity(clockTicks);
        long gameTime = level.getGameTime();
        RandomSource rand = level.getRandom();
        double camX = cameraEntity.getX();
        double camY = cameraEntity.getY();
        double camZ = cameraEntity.getZ();

        // 1. Spawn new nighttime falling glossy goo orbs within ParticleStatus-scaled FPS budget,
        // strictly gated to open-sky surface areas (blocks deep caverns and enclosed buildings)
        if (nightIntensity > 0.005f && camY >= MIN_SURFACE_CAMERA_Y) {
            SCRATCH_POS.set(Mth.floor(camX), Mth.floor(camY + 1.0), Mth.floor(camZ));
            boolean cameraLoaded = !level.isOutsideBuildHeight(SCRATCH_POS) && level.isLoaded(SCRATCH_POS);
            boolean cameraCanSeeSky = cameraLoaded && level.canSeeSky(SCRATCH_POS);
            int cameraSkyLight = cameraLoaded ? level.getBrightness(LightLayer.SKY, SCRATCH_POS) : 0;
            if (isCameraEligibleForNightRain(camY, cameraCanSeeSky, cameraSkyLight)) {
                int maxTarget = maxTargetOrbsFor(particleStatus);
                int targetActive = Math.max(1, Math.round(maxTarget * nightIntensity));
                int spawnBudget = (minimal || decreased || nightIntensity < 0.45f) ? 1 : 2;
                float spawnChance = minimal ? 0.18f : (decreased ? 0.30f : 0.46f);
                for (int s = 0; s < spawnBudget && activeOrbCount < targetActive; s++) {
                    if (rand.nextFloat() <= spawnChance * nightIntensity) {
                        spawnOrb(level, rand, camX, camY, camZ, gameTime, nightIntensity);
                    }
                }
            }
        }

        // 2. Advance active expanding ground-impact radial goo splash rings (skipped on MINIMAL)
        if (!minimal && activeRingCount > 0) {
            stepSplashRings(level, rand, particleStatus);
        }

        // 3. Step every active falling orb, emit luminous interpolated trails, and trigger splash bursts
        if (activeOrbCount <= 0) {
            return;
        }
        for (int i = 0; i < MAX_ORBS; i++) {
            if (!ORB_ACTIVE[i]) {
                continue;
            }
            int age = ++ORB_AGE[i];
            if (age > MAX_ORB_LIFETIME_TICKS) {
                deactivateOrb(i);
                continue;
            }

            double prevX = ORB_X[i];
            double prevY = ORB_Y[i];
            double prevZ = ORB_Z[i];

            // Gentle viscous terminal velocity (slower & weightier than ordinary rain)
            double vy = Math.max(-0.42, ORB_VY[i] - 0.010);
            ORB_VY[i] = vy;

            double nx = prevX + ORB_VX[i];
            double ny = prevY + vy;
            double nz = prevZ + ORB_VZ[i];

            double dx = nx - camX;
            double dy = ny - camY;
            double dz = nz - camZ;
            if (dx * dx + dy * dy + dz * dz > DESPAWN_DIST_SQ || ny < level.getMinY() - 2.0) {
                deactivateOrb(i);
                continue;
            }

            // Check block or fluid impact at new position (zero BlockPos allocations, chunk-guarded)
            SCRATCH_POS.set(Mth.floor(nx), Mth.floor(ny), Mth.floor(nz));
            if (level.isOutsideBuildHeight(SCRATCH_POS) || !level.isLoaded(SCRATCH_POS)) {
                deactivateOrb(i);
                continue;
            }
            BlockState hitState = level.getBlockState(SCRATCH_POS);
            if (!hitState.isAir() || !hitState.getFluidState().isEmpty()) {
                double impactY = Math.min(prevY, Math.floor(ny) + 1.04);
                triggerImpactSplash(level, rand, nx, impactY, nz, ORB_COLOR[i], gameTime, particleStatus);
                deactivateOrb(i);
                continue;
            }

            ORB_X[i] = nx;
            ORB_Y[i] = ny;
            ORB_Z[i] = nz;

            // Render glossy falling orb core + ParticleStatus-gated trails (zero extra trails on MINIMAL)
            int colorIdx = ORB_COLOR[i];
            level.addParticle(
                    ORB_CORE_PARTICLES[colorIdx],
                    nx, ny, nz,
                    ORB_VX[i] * 0.22, vy * 0.16, ORB_VZ[i] * 0.22);

            if (shouldEmitExtraTrails(particleStatus)) {
                double midX = (prevX + nx) * 0.5;
                double midY = (prevY + ny) * 0.5 + 0.06;
                double midZ = (prevZ + nz) * 0.5;

                if (particleStatus == ParticleStatus.ALL) {
                    // Soft luminous halo wake immediately behind the glossy core
                    level.addParticle(
                            ORB_HALO_PARTICLES[colorIdx],
                            midX, midY, midZ,
                            0.0, -0.015, 0.0);
                    // Delicate upper trailing viscous tail droplet
                    level.addParticle(
                            ORB_TRAIL_PARTICLES[colorIdx],
                            prevX + (rand.nextDouble() - 0.5) * 0.06,
                            prevY + 0.20,
                            prevZ + (rand.nextDouble() - 0.5) * 0.06,
                            0.0, -0.01, 0.0);
                    // Palette-specific luminous glint accents along descent
                    if (colorIdx == 2 && (age % 4 == 0)) {
                        level.addParticle(ParticleTypes.END_ROD, midX, midY, midZ, 0.0, -0.008, 0.0);
                    } else if (colorIdx == 0 && (age % 5 == 0)) {
                        level.addParticle(ParticleTypes.GLOW, midX, midY, midZ, 0.0, -0.010, 0.0);
                    } else if (colorIdx == 1 && (age % 6 == 0)) {
                        level.addParticle(ParticleTypes.DRIPPING_OBSIDIAN_TEAR, nx, ny, nz, 0.0, -0.03, 0.0);
                    }
                } else if ((age & 1) == 0) {
                    // DECREASED: lightweight single trailing droplet every other tick
                    level.addParticle(
                            ORB_TRAIL_PARTICLES[colorIdx],
                            midX, midY + 0.08, midZ,
                            0.0, -0.015, 0.0);
                }
            }
        }
    }

    /** Resets all tracked orbs and splash rings cleanly (e.g. on world/dim switch or disconnect). */
    public static void reset() {
        for (int i = 0; i < MAX_ORBS; i++) {
            ORB_ACTIVE[i] = false;
            ORB_AGE[i] = 0;
        }
        for (int i = 0; i < MAX_SPLASH_RINGS; i++) {
            RING_ACTIVE[i] = false;
            RING_STAGE[i] = 0;
        }
        nextOrbSlot = 0;
        activeOrbCount = 0;
        nextRingSlot = 0;
        activeRingCount = 0;
        lastLevelIdentity = 0;
        lastSplashSfxTick = Long.MIN_VALUE;
        lastWhistleSfxTick = Long.MIN_VALUE;
    }

    /** Returns the current number of active tracked falling goo orbs (always in {@code [0, MAX_ORBS]}). */
    public static int activeOrbCount() {
        return activeOrbCount;
    }

    /** Returns the current number of active expanding radial splash rings (always in {@code [0, MAX_SPLASH_RINGS]}). */
    public static int activeSplashRingCount() {
        return activeRingCount;
    }

    /**
     * Smooth C1-continuous twilight/night rain intensity curve in {@code [0, 1]} across the full
     * 24,000-tick cycle (zero per-frame heap allocations, zero abrupt snaps):
     * <ul>
     *   <li>{@code [0, 12500)} &amp; {@code (23500, 24000)}: {@code 0.0} (rosy sunset daylight)</li>
     *   <li>{@code [12500, 13500]}: smooth Hermite dusk onset ramp {@code 0.0 -> 0.72}</li>
     *   <li>{@code [13500, 22500]}: smooth cosine crest peaking at {@code 1.0} at midnight ({@code 18000})</li>
     *   <li>{@code [22500, 23500]}: smooth Hermite pre-sunrise taper {@code 0.72 -> 0.0}</li>
     * </ul>
     */
    public static float twilightRainIntensity(long clockTicks) {
        long tod = LatexSkyMath.normalizeTimeOfDay(clockTicks);
        if (tod <= DUSK_ONSET_START_TICK || tod >= DAWN_TAPER_END_TICK) {
            return 0.0f;
        }
        if (tod < DUSK_ONSET_END_TICK) {
            float t = LatexSkyMath.smoothstep(
                    (float) DUSK_ONSET_START_TICK, (float) DUSK_ONSET_END_TICK, (float) tod);
            return 0.72f * t;
        }
        if (tod > DAWN_TAPER_START_TICK) {
            float t = 1.0f - LatexSkyMath.smoothstep(
                    (float) DAWN_TAPER_START_TICK, (float) DAWN_TAPER_END_TICK, (float) tod);
            return 0.72f * t;
        }
        // Smooth midnight crest (0.72 at dusk/pre-dawn edges -> 1.00 at 18000 midnight)
        double phase = ((tod - MIDNIGHT_PEAK_TICK) / 4500.0) * Math.PI;
        float crest = 0.5f * (1.0f + (float) Math.cos(phase));
        return 0.72f + 0.28f * crest;
    }

    /** Returns the midnight max active orb budget for a given Minecraft {@link ParticleStatus}. */
    public static int maxTargetOrbsFor(@Nullable ParticleStatus status) {
        if (status == ParticleStatus.MINIMAL) {
            return 6;
        }
        if (status == ParticleStatus.DECREASED) {
            return 18;
        }
        return 36;
    }

    /**
     * Pure-Java surface/sky gate for the camera position: rejects subterranean caverns
     * ({@code cameraY < 48.0}) and enclosed interiors without sky exposure.
     */
    public static boolean isCameraEligibleForNightRain(double cameraY, boolean canSeeSky, int skyLight) {
        return Double.isFinite(cameraY)
                && cameraY >= MIN_SURFACE_CAMERA_Y
                && (canSeeSky || skyLight >= MIN_SKY_LIGHT_LEVEL);
    }

    /**
     * Pure-Java spawn gate for an individual falling goo orb: requires surface camera elevation,
     * a loaded chunk, unobstructed open sky (or bright sky light >= 12), and air at the spawn block.
     */
    public static boolean isOrbSpawnEligible(
            double cameraY,
            boolean loaded,
            boolean canSeeSky,
            int skyLight,
            boolean airBlock
    ) {
        return Double.isFinite(cameraY)
                && cameraY >= MIN_SURFACE_CAMERA_Y
                && loaded
                && (canSeeSky || skyLight >= MIN_SKY_LIGHT_LEVEL)
                && airBlock;
    }

    /** Returns {@code true} when interpolated orb trails &amp; glints should be emitted (disabled on {@code MINIMAL}). */
    public static boolean shouldEmitExtraTrails(@Nullable ParticleStatus status) {
        return status != ParticleStatus.MINIMAL;
    }

    /** Returns {@code true} when multi-tick expanding radial splash rings should animate (disabled on {@code MINIMAL}). */
    public static boolean shouldAnimateSplashRings(@Nullable ParticleStatus status) {
        return status != ParticleStatus.MINIMAL;
    }

    private static void clearSplashRings() {
        for (int i = 0; i < MAX_SPLASH_RINGS; i++) {
            RING_ACTIVE[i] = false;
            RING_STAGE[i] = 0;
        }
        nextRingSlot = 0;
        activeRingCount = 0;
    }

    /** Pure-Java expansion radius in blocks for splash-ring stage {@code 0..SPLASH_RING_STAGES - 1}. */
    public static double ringRadiusForStage(int stage) {
        int clamped = Math.clamp(stage, 0, SPLASH_RING_STAGES - 1);
        return 0.28 + clamped * 0.27;
    }

    /** Selects the glossy palette index ({@code 0}=rose, {@code 1}=obsidian, {@code 2}=pearl) from a roll in {@code [0, 1)}. */
    public static byte chooseColorIndex(float roll) {
        if (roll < 0.48f) {
            return 0; // #d84fa8 rose-goo
        }
        if (roll < 0.80f) {
            return 1; // #1c1426 obsidian-goo
        }
        return 2; // #e8d8ff pearl-goo
    }

    /** Resolves {@link ModSoundsV2#GOO_RAIN_SPLASH} with safe fallback to {@link ModSoundsV2#TANK_SPLASH_BLACK}. */
    @Nullable
    public static SoundEvent resolveSplashSound() {
        if (ModSoundsV2.GOO_RAIN_SPLASH.isBound()) {
            return ModSoundsV2.GOO_RAIN_SPLASH.get();
        }
        SoundEvent dedicated = BuiltInRegistries.SOUND_EVENT.getOptional(GOO_RAIN_SPLASH_ID).orElse(null);
        if (dedicated != null) {
            return dedicated;
        }
        return ModSoundsV2.TANK_SPLASH_BLACK.isBound() ? ModSoundsV2.TANK_SPLASH_BLACK.get() : null;
    }

    /** Resolves {@link ModSoundsV2#GOO_RAIN_WHISTLE} directly via {@link ModSoundsV2} or registry lookup. */
    @Nullable
    public static SoundEvent resolveWhistleSound() {
        if (ModSoundsV2.GOO_RAIN_WHISTLE.isBound()) {
            return ModSoundsV2.GOO_RAIN_WHISTLE.get();
        }
        return BuiltInRegistries.SOUND_EVENT.getOptional(GOO_RAIN_WHISTLE_ID).orElse(null);
    }

    private static void spawnOrb(
            ClientLevel level,
            RandomSource rand,
            double camX,
            double camY,
            double camZ,
            long gameTime,
            float nightIntensity
    ) {
        if (!Double.isFinite(camY) || camY < MIN_SURFACE_CAMERA_Y) {
            return;
        }
        int slot = findFreeOrNextOrbSlot();
        boolean wasActive = ORB_ACTIVE[slot];

        double angle = rand.nextDouble() * Math.PI * 2.0;
        double dist = MIN_SPAWN_RADIUS + Math.sqrt(rand.nextDouble()) * (MAX_SPAWN_RADIUS - MIN_SPAWN_RADIUS);
        double sx = camX + Math.cos(angle) * dist;
        double sy = Math.min(level.getMaxY() - 2.0, camY + MIN_SPAWN_HEIGHT + rand.nextDouble() * (MAX_SPAWN_HEIGHT - MIN_SPAWN_HEIGHT));
        double sz = camZ + Math.sin(angle) * dist;

        // Strictly gate orb spawning to loaded open-sky air (never inside deep caves or enclosed roofs)
        SCRATCH_POS.set(Mth.floor(sx), Mth.floor(sy), Mth.floor(sz));
        if (level.isOutsideBuildHeight(SCRATCH_POS) || !level.isLoaded(SCRATCH_POS)) {
            return;
        }
        boolean spawnCanSeeSky = level.canSeeSky(SCRATCH_POS);
        int spawnSkyLight = spawnCanSeeSky ? 15 : level.getBrightness(LightLayer.SKY, SCRATCH_POS);
        boolean spawnIsAir = level.getBlockState(SCRATCH_POS).isAir();
        if (!isOrbSpawnEligible(camY, true, spawnCanSeeSky, spawnSkyLight, spawnIsAir)) {
            return;
        }

        ORB_X[slot] = sx;
        ORB_Y[slot] = sy;
        ORB_Z[slot] = sz;
        ORB_VX[slot] = (rand.nextDouble() - 0.5) * 0.045;
        ORB_VY[slot] = -0.22 - rand.nextDouble() * 0.10;
        ORB_VZ[slot] = (rand.nextDouble() - 0.5) * 0.045;
        ORB_COLOR[slot] = chooseColorIndex(rand.nextFloat());
        ORB_AGE[slot] = 0;
        ORB_ACTIVE[slot] = true;
        if (!wasActive) {
            activeOrbCount++;
        }

        // Gentle spatialized overhead whistle SFX (scales smoothly with twilight/midnight intensity)
        if (dist < 14.0 && (gameTime - lastWhistleSfxTick) >= MIN_TICKS_BETWEEN_WHISTLE_SFX) {
            SoundEvent whistle = resolveWhistleSound();
            if (whistle != null) {
                lastWhistleSfxTick = gameTime;
                float volScale = 0.55f + 0.45f * nightIntensity;
                level.playLocalSound(
                        sx, sy - 4.0, sz,
                        whistle,
                        SoundSource.AMBIENT,
                        (0.09f + rand.nextFloat() * 0.05f) * volScale,
                        0.90f + rand.nextFloat() * 0.24f,
                        false
                );
            }
        }
    }

    private static void triggerImpactSplash(
            ClientLevel level,
            RandomSource rand,
            double x,
            double y,
            double z,
            byte colorIdx,
            long gameTime,
            ParticleStatus status
    ) {
        int crownDroplets = (status == ParticleStatus.MINIMAL) ? 3 : ((status == ParticleStatus.DECREASED) ? 6 : 10);
        DustParticleOptions splashDust = ORB_SPLASH_PARTICLES[colorIdx];
        DustParticleOptions haloDust = ORB_HALO_PARTICLES[colorIdx];

        // 1. Multi-droplet glossy splash crown arcing radially outward & upward
        double baseAngle = rand.nextDouble() * Math.PI * 2.0;
        for (int i = 0; i < crownDroplets; i++) {
            double theta = baseAngle + (Math.PI * 2.0 * i) / crownDroplets + (rand.nextDouble() - 0.5) * 0.20;
            double cos = Math.cos(theta);
            double sin = Math.sin(theta);
            double speed = 0.09 + rand.nextDouble() * 0.11;
            level.addParticle(
                    (i & 1) == 0 ? splashDust : haloDust,
                    x + cos * 0.14,
                    y + 0.04,
                    z + sin * 0.14,
                    cos * speed,
                    0.13 + rand.nextDouble() * 0.14,
                    sin * speed
            );
        }

        // 2. Enqueue expanding radial splash ring on ALL/DECREASED (disabled on MINIMAL for Potato Mode FPS)
        if (shouldAnimateSplashRings(status)) {
            enqueueSplashRing(x, y + 0.03, z, (float) baseAngle, colorIdx);
            if (colorIdx != 1 && status == ParticleStatus.ALL) {
                level.addParticle(ParticleTypes.GLOW, x, y + 0.09, z, 0.0, 0.035, 0.0);
            }
        }

        // 3. Gentle spatialized wet splash SFX (rate-limited for atmospheric clarity)
        if ((gameTime - lastSplashSfxTick) >= MIN_TICKS_BETWEEN_SPLASH_SFX) {
            lastSplashSfxTick = gameTime;
            SoundEvent splashSound = resolveSplashSound();
            if (splashSound != null) {
                float volume = 0.14f + rand.nextFloat() * 0.08f;
                float pitch = 0.86f + rand.nextFloat() * 0.30f;
                level.playLocalSound(x, y, z, splashSound, SoundSource.AMBIENT, volume, pitch, false);
            }
        }
    }

    private static void enqueueSplashRing(double x, double y, double z, float phase, byte colorIdx) {
        int slot = findFreeOrNextRingSlot();
        boolean wasActive = RING_ACTIVE[slot];
        RING_X[slot] = x;
        RING_Y[slot] = y;
        RING_Z[slot] = z;
        RING_PHASE[slot] = phase;
        RING_COLOR[slot] = colorIdx;
        RING_STAGE[slot] = 0;
        RING_ACTIVE[slot] = true;
        if (!wasActive) {
            activeRingCount++;
        }
    }

    private static void stepSplashRings(ClientLevel level, RandomSource rand, ParticleStatus status) {
        boolean reduced = (status == ParticleStatus.DECREASED);
        for (int i = 0; i < MAX_SPLASH_RINGS; i++) {
            if (!RING_ACTIVE[i]) {
                continue;
            }
            int stage = RING_STAGE[i];
            double radius = ringRadiusForStage(stage);
            int points = reduced ? 6 : (8 + stage * 2);
            double cx = RING_X[i];
            double cy = RING_Y[i];
            double cz = RING_Z[i];
            float basePhase = RING_PHASE[i] + stage * 0.35f;
            int colorIdx = RING_COLOR[i];
            DustParticleOptions rimParticle = (stage == 0) ? ORB_SPLASH_PARTICLES[colorIdx] : ORB_RING_PARTICLES[colorIdx];

            for (int p = 0; p < points; p++) {
                double theta = basePhase + (Math.PI * 2.0 * p) / points;
                double cos = Math.cos(theta);
                double sin = Math.sin(theta);
                double px = cx + cos * radius;
                double pz = cz + sin * radius;
                level.addParticle(rimParticle, px, cy, pz, cos * 0.025, 0.015, sin * 0.025);
                if (stage == 0 && (p & 1) == 0) {
                    level.addParticle(ParticleTypes.SPLASH, px, cy, pz, cos * 0.09, 0.05, sin * 0.09);
                } else if (stage == 1 && (p % 3 == 0) && rand.nextBoolean()) {
                    level.addParticle(ParticleTypes.BUBBLE_POP, px, cy + 0.01, pz, 0.0, 0.025, 0.0);
                }
            }

            if (stage + 1 >= SPLASH_RING_STAGES) {
                RING_ACTIVE[i] = false;
                RING_STAGE[i] = 0;
                activeRingCount = Math.max(0, activeRingCount - 1);
            } else {
                RING_STAGE[i] = (byte) (stage + 1);
            }
        }
    }

    private static int findFreeOrNextOrbSlot() {
        for (int offset = 0; offset < MAX_ORBS; offset++) {
            int idx = (nextOrbSlot + offset) % MAX_ORBS;
            if (!ORB_ACTIVE[idx]) {
                nextOrbSlot = (idx + 1) % MAX_ORBS;
                return idx;
            }
        }
        int overwrite = nextOrbSlot;
        nextOrbSlot = (nextOrbSlot + 1) % MAX_ORBS;
        return overwrite;
    }

    private static int findFreeOrNextRingSlot() {
        for (int offset = 0; offset < MAX_SPLASH_RINGS; offset++) {
            int idx = (nextRingSlot + offset) % MAX_SPLASH_RINGS;
            if (!RING_ACTIVE[idx]) {
                nextRingSlot = (idx + 1) % MAX_SPLASH_RINGS;
                return idx;
            }
        }
        int overwrite = nextRingSlot;
        nextRingSlot = (nextRingSlot + 1) % MAX_SPLASH_RINGS;
        return overwrite;
    }

    private static void deactivateOrb(int slot) {
        if (ORB_ACTIVE[slot]) {
            ORB_ACTIVE[slot] = false;
            ORB_AGE[slot] = 0;
            activeOrbCount = Math.max(0, activeOrbCount - 1);
        }
    }
}
