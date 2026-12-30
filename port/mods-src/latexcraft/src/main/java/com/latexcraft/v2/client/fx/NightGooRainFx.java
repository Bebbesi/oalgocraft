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
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.block.state.BlockState;
import org.jetbrains.annotations.Nullable;

/**
 * Lightweight client-side nighttime falling glossy goo-orb rain FX for
 * {@code latexcraft:latex_dimension}.
 *
 * <p>Uses a zero-allocation flat ring buffer of {@value #MAX_ORBS} active orbs (zero server load,
 * zero stored {@link ClientLevel} references to avoid world-switch memory leaks). During nighttime
 * ({@code dayTime % 24000} in {@code [13000, 23000]}), iridescent glossy orbs descend around the
 * player with trailing droplets and burst into multi-droplet splash rings, ripples, and directional
 * wet splash SFX on impact with any non-air block or liquid surface.
 */
public final class NightGooRainFx {

    /** Bounded maximum simultaneous client-side falling goo orbs. */
    public static final int MAX_ORBS = 48;

    /** Canonical palette RGB values (rose-goo, obsidian-goo, pearl-goo). */
    public static final int ROSE_GOO_RGB = 0xD84FA8;
    public static final int OBSIDIAN_GOO_RGB = 0x1C1426;
    public static final int PEARL_GOO_RGB = 0xE8D8FF;

    /** Optional Studio SFX event IDs wired by audio module with safe runtime lookup. */
    public static final Identifier GOO_RAIN_SPLASH_ID = ModIdsV2.id("goo_rain_splash");
    public static final Identifier GOO_RAIN_WHISTLE_ID = ModIdsV2.id("goo_rain_whistle");

    private static final int MAX_ORB_LIFETIME_TICKS = 110;
    private static final double MIN_SPAWN_RADIUS = 3.5;
    private static final double MAX_SPAWN_RADIUS = 24.0;
    private static final double MIN_SPAWN_HEIGHT = 15.0;
    private static final double MAX_SPAWN_HEIGHT = 27.0;
    private static final double DESPAWN_DIST_SQ = 38.0 * 38.0;
    private static final int MIN_TICKS_BETWEEN_SPLASH_SFX = 3;
    private static final int MIN_TICKS_BETWEEN_WHISTLE_SFX = 18;

    // Reusable immutable DustParticleOptions per color (zero per-tick allocation)
    private static final DustParticleOptions[] ORB_CORE_PARTICLES = {
            new DustParticleOptions(ROSE_GOO_RGB, 1.48f),
            new DustParticleOptions(OBSIDIAN_GOO_RGB, 1.48f),
            new DustParticleOptions(PEARL_GOO_RGB, 1.45f)
    };
    private static final DustParticleOptions[] ORB_TRAIL_PARTICLES = {
            new DustParticleOptions(ROSE_GOO_RGB, 0.78f),
            new DustParticleOptions(OBSIDIAN_GOO_RGB, 0.78f),
            new DustParticleOptions(PEARL_GOO_RGB, 0.75f)
    };
    private static final DustParticleOptions[] ORB_SPLASH_PARTICLES = {
            new DustParticleOptions(ROSE_GOO_RGB, 1.05f),
            new DustParticleOptions(OBSIDIAN_GOO_RGB, 1.05f),
            new DustParticleOptions(PEARL_GOO_RGB, 1.02f)
    };

    // Flat SoA bounded ring buffer (zero per-tick object allocations)
    private static final double[] ORB_X = new double[MAX_ORBS];
    private static final double[] ORB_Y = new double[MAX_ORBS];
    private static final double[] ORB_Z = new double[MAX_ORBS];
    private static final double[] ORB_VX = new double[MAX_ORBS];
    private static final double[] ORB_VY = new double[MAX_ORBS];
    private static final double[] ORB_VZ = new double[MAX_ORBS];
    private static final byte[] ORB_COLOR = new byte[MAX_ORBS];
    private static final short[] ORB_AGE = new short[MAX_ORBS];
    private static final boolean[] ORB_ACTIVE = new boolean[MAX_ORBS];

    private static final BlockPos.MutableBlockPos SCRATCH_POS = new BlockPos.MutableBlockPos();

    private static int nextSlot;
    private static int activeCount;
    private static int lastLevelIdentity;
    private static long lastSplashSfxTick = Long.MIN_VALUE;
    private static long lastWhistleSfxTick = Long.MIN_VALUE;

    private NightGooRainFx() {}

    /**
     * Advances the nighttime falling goo-orb ring buffer by one client tick.
     *
     * <p>Clears all active orbs immediately when leaving {@code latexcraft:latex_dimension},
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
            if (activeCount > 0) {
                reset();
            }
            return;
        }

        ParticleStatus particleStatus = options != null ? options.particles().get() : ParticleStatus.ALL;
        if (particleStatus == ParticleStatus.MINIMAL) {
            if (activeCount > 0) {
                reset();
            }
            return;
        }

        long clockTicks = level.getDefaultClockTime();
        float nightIntensity = LatexSkyMath.nightRainIntensity(clockTicks);
        long gameTime = level.getGameTime();
        RandomSource rand = level.getRandom();
        double camX = cameraEntity.getX();
        double camY = cameraEntity.getY();
        double camZ = cameraEntity.getZ();

        // 1. Spawn new nighttime falling glossy goo orbs within the bounded 48-slot ring buffer
        if (nightIntensity > 0.01f) {
            boolean reduced = (particleStatus == ParticleStatus.DECREASED);
            int targetActive = Math.max(4, Math.round((reduced ? 18 : 34) * nightIntensity));
            int spawnBudget = reduced ? 1 : 2;
            for (int s = 0; s < spawnBudget && activeCount < targetActive; s++) {
                if (rand.nextFloat() <= 0.42f * nightIntensity) {
                    spawnOrb(level, rand, camX, camY, camZ, gameTime);
                }
            }
        }

        // 2. Step every active orb, emit trailing droplets, and trigger glossy splash bursts on impact
        if (activeCount <= 0) {
            return;
        }
        for (int i = 0; i < MAX_ORBS; i++) {
            if (!ORB_ACTIVE[i]) {
                continue;
            }
            int age = ++ORB_AGE[i];
            if (age > MAX_ORB_LIFETIME_TICKS) {
                deactivate(i);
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
                deactivate(i);
                continue;
            }

            // Check block or fluid impact at new position (zero BlockPos allocations)
            SCRATCH_POS.set(Math.floor(nx), Math.floor(ny), Math.floor(nz));
            BlockState hitState = level.getBlockState(SCRATCH_POS);
            if (!hitState.isAir() || !hitState.getFluidState().isEmpty()) {
                double impactY = Math.min(prevY, Math.floor(ny) + 1.04);
                triggerImpactSplash(level, rand, nx, impactY, nz, ORB_COLOR[i], gameTime, particleStatus);
                deactivate(i);
                continue;
            }

            ORB_X[i] = nx;
            ORB_Y[i] = ny;
            ORB_Z[i] = nz;

            // Render glossy falling orb core + trailing viscous droplet
            int colorIdx = ORB_COLOR[i];
            level.addParticle(
                    ORB_CORE_PARTICLES[colorIdx],
                    nx, ny, nz,
                    ORB_VX[i] * 0.25, vy * 0.18, ORB_VZ[i] * 0.25);
            if (particleStatus == ParticleStatus.ALL || (age & 1) == 0) {
                level.addParticle(
                        ORB_TRAIL_PARTICLES[colorIdx],
                        prevX + (rand.nextDouble() - 0.5) * 0.08,
                        prevY + 0.16,
                        prevZ + (rand.nextDouble() - 0.5) * 0.08,
                        0.0, -0.02, 0.0);
            }
            if (colorIdx == 2 && (age % 5 == 0)) {
                level.addParticle(ParticleTypes.GLOW, nx, ny, nz, 0.0, -0.01, 0.0);
            } else if (colorIdx == 1 && (age % 6 == 0)) {
                level.addParticle(ParticleTypes.DRIPPING_OBSIDIAN_TEAR, nx, ny, nz, 0.0, -0.03, 0.0);
            }
        }
    }

    /** Resets all tracked orbs cleanly (e.g. on world/dimension switch or disconnect). */
    public static void reset() {
        for (int i = 0; i < MAX_ORBS; i++) {
            ORB_ACTIVE[i] = false;
            ORB_AGE[i] = 0;
        }
        nextSlot = 0;
        activeCount = 0;
        lastLevelIdentity = 0;
        lastSplashSfxTick = Long.MIN_VALUE;
        lastWhistleSfxTick = Long.MIN_VALUE;
    }

    /** Returns the current number of active tracked falling goo orbs (always in {@code [0, MAX_ORBS]}). */
    public static int activeOrbCount() {
        return activeCount;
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

    private static void spawnOrb(
            ClientLevel level,
            RandomSource rand,
            double camX,
            double camY,
            double camZ,
            long gameTime
    ) {
        int slot = findFreeOrNextSlot();
        boolean wasActive = ORB_ACTIVE[slot];

        double angle = rand.nextDouble() * Math.PI * 2.0;
        double dist = MIN_SPAWN_RADIUS + Math.sqrt(rand.nextDouble()) * (MAX_SPAWN_RADIUS - MIN_SPAWN_RADIUS);
        double sx = camX + Math.cos(angle) * dist;
        double sy = Math.min(level.getMaxY() - 2.0, camY + MIN_SPAWN_HEIGHT + rand.nextDouble() * (MAX_SPAWN_HEIGHT - MIN_SPAWN_HEIGHT));
        double sz = camZ + Math.sin(angle) * dist;

        // Avoid spawning inside solid roofs/caves
        SCRATCH_POS.set(Math.floor(sx), Math.floor(sy), Math.floor(sz));
        if (!level.getBlockState(SCRATCH_POS).isAir()) {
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
            activeCount++;
        }

        // Occasional soft descending whistle SFX when an orb spawns relatively close overhead
        if (dist < 13.0 && (gameTime - lastWhistleSfxTick) >= MIN_TICKS_BETWEEN_WHISTLE_SFX) {
            SoundEvent whistle = BuiltInRegistries.SOUND_EVENT.getOptional(GOO_RAIN_WHISTLE_ID).orElse(null);
            if (whistle != null) {
                lastWhistleSfxTick = gameTime;
                level.playLocalSound(
                        sx, sy - 4.0, sz,
                        whistle,
                        SoundSource.AMBIENT,
                        0.22f + rand.nextFloat() * 0.10f,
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
        int ringDroplets = (status == ParticleStatus.DECREASED) ? 6 : 10;
        DustParticleOptions splashDust = ORB_SPLASH_PARTICLES[colorIdx];
        DustParticleOptions mistDust = ORB_TRAIL_PARTICLES[colorIdx];

        // Multi-droplet glossy splash burst ring arcing radially outward
        double baseAngle = rand.nextDouble() * Math.PI * 2.0;
        for (int i = 0; i < ringDroplets; i++) {
            double theta = baseAngle + (Math.PI * 2.0 * i) / ringDroplets + (rand.nextDouble() - 0.5) * 0.22;
            double cos = Math.cos(theta);
            double sin = Math.sin(theta);
            double speed = 0.09 + rand.nextDouble() * 0.10;
            level.addParticle(
                    (i & 1) == 0 ? splashDust : mistDust,
                    x + cos * 0.14,
                    y + 0.04,
                    z + sin * 0.14,
                    cos * speed,
                    0.12 + rand.nextDouble() * 0.14,
                    sin * speed
            );
        }

        // Surface ripple ring (splash + glossy bubble pop + pearl/rose shimmer glint)
        for (int r = 0; r < 4; r++) {
            double theta = (Math.PI * 0.5) * r + baseAngle;
            double ox = Math.cos(theta) * 0.28;
            double oz = Math.sin(theta) * 0.28;
            level.addParticle(ParticleTypes.SPLASH, x + ox, y + 0.02, z + oz, ox * 0.35, 0.05, oz * 0.35);
            if ((r & 1) == 0) {
                level.addParticle(ParticleTypes.BUBBLE_POP, x + ox * 0.65, y + 0.03, z + oz * 0.65, 0.0, 0.03, 0.0);
            }
        }
        if (colorIdx != 1) {
            level.addParticle(ParticleTypes.GLOW, x, y + 0.08, z, 0.0, 0.03, 0.0);
        }

        // Directional wet splash SFX (rate-limited to keep audio lush and crisp)
        if ((gameTime - lastSplashSfxTick) >= MIN_TICKS_BETWEEN_SPLASH_SFX) {
            lastSplashSfxTick = gameTime;
            SoundEvent splashSound = resolveSplashSound();
            if (splashSound != null) {
                float volume = 0.28f + rand.nextFloat() * 0.18f;
                float pitch = 0.86f + rand.nextFloat() * 0.30f;
                level.playLocalSound(x, y, z, splashSound, SoundSource.AMBIENT, volume, pitch, false);
            }
        }
    }

    @Nullable
    private static SoundEvent resolveSplashSound() {
        SoundEvent dedicated = BuiltInRegistries.SOUND_EVENT.getOptional(GOO_RAIN_SPLASH_ID).orElse(null);
        if (dedicated != null) {
            return dedicated;
        }
        return ModSoundsV2.TANK_SPLASH_BLACK.isBound() ? ModSoundsV2.TANK_SPLASH_BLACK.get() : null;
    }

    private static int findFreeOrNextSlot() {
        for (int offset = 0; offset < MAX_ORBS; offset++) {
            int idx = (nextSlot + offset) % MAX_ORBS;
            if (!ORB_ACTIVE[idx]) {
                nextSlot = (idx + 1) % MAX_ORBS;
                return idx;
            }
        }
        int overwrite = nextSlot;
        nextSlot = (nextSlot + 1) % MAX_ORBS;
        return overwrite;
    }

    private static void deactivate(int slot) {
        if (ORB_ACTIVE[slot]) {
            ORB_ACTIVE[slot] = false;
            ORB_AGE[slot] = 0;
            activeCount = Math.max(0, activeCount - 1);
        }
    }
}
