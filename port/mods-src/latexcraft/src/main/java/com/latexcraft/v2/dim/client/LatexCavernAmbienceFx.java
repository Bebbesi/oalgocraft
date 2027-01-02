package com.latexcraft.v2.dim.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ParticleStatus;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.state.BlockState;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.jetbrains.annotations.Nullable;

/**
 * Client-only subterranean cavern atmosphere, underground goo-drip, and crystal shimmer FX for
 * {@code latexcraft:latex_dimension}.
 *
 * <p>Hook instruction for {@code LatexV2ClientSetup.initClient(IEventBus)} (strictly behind
 * {@code Dist.CLIENT}):
 * <pre>{@code
 * LatexCavernAmbienceFx.register();
 * }</pre>
 *
 * <p>Designed for zero per-tick / per-frame GC allocations:
 * <ul>
 *   <li>All {@link DustParticleOptions} instances and the single {@link BlockPos.MutableBlockPos}
 *       scratch cursor are statically pre-allocated and reused across ticks.</li>
 *   <li>Active falling ceiling goo droplets are tracked inside a bounded primitive Structure-of-Arrays
 *       ring buffer ({@value #MAX_ACTIVE_DRIPS} slots) with zero stored {@link ClientLevel} or
 *       {@link LivingEntity} references.</li>
 *   <li>Strictly client-only with zero server-class coupling and zero legacy OpenGL calls.</li>
 * </ul>
 */
public final class LatexCavernAmbienceFx {

    /** Canonical dimension identifier for {@code latexcraft:latex_dimension}. */
    public static final Identifier LATEX_DIMENSION_ID = ModIdsV2.id(ModIdsV2.LATEX_DIMENSION);

    /** Interned {@link ResourceKey} matching {@code ModDimensionV2.LATEX_DIMENSION_KEY}. */
    public static final ResourceKey<Level> LATEX_DIMENSION_KEY =
            ResourceKey.create(Registries.DIMENSION, LATEX_DIMENSION_ID);

    /** Maximum player Y elevation (exclusive) considered subterranean in the Latex Dimension. */
    public static final double MAX_CAVERN_Y = 56.0;

    /** Depth at which subterranean atmosphere reaches full intensity. */
    public static final double DEEP_CAVERN_Y = 12.0;

    /** Maximum sky-light level (inclusive) considered enclosed underground. */
    public static final int MAX_CAVERN_SKY_LIGHT = 4;

    /** Active per-tick cavern spore budget bounds under {@link ParticleStatus#ALL}. */
    public static final int MIN_SPORES_PER_TICK = 2;
    public static final int MAX_SPORES_PER_TICK = 4;

    /** Bounded capacity for simultaneous falling ceiling goo droplets. */
    public static final int MAX_ACTIVE_DRIPS = 16;

    /** Bioluminescent cavern spore &amp; crystal shimmer RGB palette. */
    public static final int ROSE_MAGENTA_RGB = 0xE848A8;
    public static final int DEEP_VIOLET_RGB = 0x8838E8;
    public static final int CYAN_CRYSTAL_RGB = 0x3CE8FF;

    /** Glossy dark-latex ceiling droplet &amp; splash highlight RGB palette. */
    public static final int DARK_LATEX_GOO_RGB = 0x16101F;
    public static final int GOO_SPLASH_HIGHLIGHT_RGB = 0xB85CE8;

    /** Subtle ambient audio volume bounds for distant cavern drips &amp; crystal chimes. */
    public static final float AUDIO_MIN_VOLUME = 0.18f;
    public static final float AUDIO_MAX_VOLUME = 0.28f;

    /** Sound event identifiers registered in {@link ModSoundsV2}. */
    public static final Identifier DIM_AMBIENT_DRIP_ID = ModIdsV2.id(ModIdsV2.DIM_AMBIENT_DRIP);
    public static final Identifier DIM_CRYSTAL_CHIME_ID = ModIdsV2.id(ModIdsV2.DIM_CRYSTAL_CHIME);

    private static final double SPORE_MIN_RADIUS = 2.0;
    private static final double SPORE_MAX_RADIUS = 13.5;
    private static final double SPORE_MIN_DY = -3.0;
    private static final double SPORE_MAX_DY = 8.5;

    private static final double CEILING_MIN_RADIUS = 1.5;
    private static final double CEILING_MAX_RADIUS = 11.0;
    private static final int CEILING_SCAN_MIN_DY = 2;
    private static final int CEILING_SCAN_MAX_DY = 14;
    private static final int MAX_DRIP_LIFETIME_TICKS = 90;
    private static final double DRIP_DESPAWN_DIST_SQ = 26.0 * 26.0;
    private static final double DRIP_GRAVITY = 0.014;
    private static final double DRIP_TERMINAL_VY = -0.34;

    private static final int MIN_AUDIO_SEPARATION_TICKS = 110;
    private static final int CAVERN_AUDIO_PACING_MULTIPLIER = 2;

    // Pre-allocated immutable DustParticleOptions (zero per-tick heap allocations)
    private static final DustParticleOptions SPORE_ROSE_MAGENTA =
            new DustParticleOptions(ROSE_MAGENTA_RGB, 0.70f);
    private static final DustParticleOptions SPORE_DEEP_VIOLET =
            new DustParticleOptions(DEEP_VIOLET_RGB, 0.64f);
    private static final DustParticleOptions SPORE_CYAN_CRYSTAL =
            new DustParticleOptions(CYAN_CRYSTAL_RGB, 0.60f);
    private static final DustParticleOptions[] SPORE_PALETTE = {
            SPORE_ROSE_MAGENTA,
            SPORE_DEEP_VIOLET,
            SPORE_CYAN_CRYSTAL
    };

    private static final DustParticleOptions SHIMMER_CYAN_CRYSTAL =
            new DustParticleOptions(CYAN_CRYSTAL_RGB, 0.86f);
    private static final DustParticleOptions SHIMMER_ROSE_MAGENTA =
            new DustParticleOptions(ROSE_MAGENTA_RGB, 0.78f);

    private static final DustParticleOptions GOO_DRIP_CORE =
            new DustParticleOptions(DARK_LATEX_GOO_RGB, 1.12f);
    private static final DustParticleOptions GOO_DRIP_TRAIL =
            new DustParticleOptions(DARK_LATEX_GOO_RGB, 0.68f);
    private static final DustParticleOptions GOO_SPLASH_SPARKLE =
            new DustParticleOptions(GOO_SPLASH_HIGHLIGHT_RGB, 0.72f);

    // Pre-allocated mutable cursor reused for all skylight, air-pocket, ceiling, and floor probes
    private static final BlockPos.MutableBlockPos SCRATCH_POS = new BlockPos.MutableBlockPos();

    // Flat SoA primitive ring buffer for active ceiling goo droplets (zero heap allocations)
    private static final double[] DRIP_X = new double[MAX_ACTIVE_DRIPS];
    private static final double[] DRIP_Y = new double[MAX_ACTIVE_DRIPS];
    private static final double[] DRIP_Z = new double[MAX_ACTIVE_DRIPS];
    private static final double[] DRIP_VY = new double[MAX_ACTIVE_DRIPS];
    private static final short[] DRIP_AGE = new short[MAX_ACTIVE_DRIPS];
    private static final byte[] DRIP_ACCENT = new byte[MAX_ACTIVE_DRIPS];
    private static final boolean[] DRIP_ACTIVE = new boolean[MAX_ACTIVE_DRIPS];

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private static int nextDripSlot;
    private static int activeDripCount;
    private static int lastLevelIdentity;
    private static long lastCeilingScanTick = Long.MIN_VALUE;
    private static long nextDripAudioTick = Long.MIN_VALUE;
    private static long nextChimeAudioTick = Long.MIN_VALUE;

    private LatexCavernAmbienceFx() {}

    /**
     * Idempotently registers the {@link ClientTickEvent.Post} listener on {@link NeoForge#EVENT_BUS}.
     *
     * <p>Call strictly on {@code Dist.CLIENT} from {@code LatexV2ClientSetup.initClient(IEventBus)}.
     */
    public static void register() {
        if (REGISTERED.compareAndSet(false, true)) {
            NeoForge.EVENT_BUS.addListener(LatexCavernAmbienceFx::onClientTick);
        }
    }

    /** Returns {@code true} once {@link #register()} has attached the client tick listener. */
    public static boolean isRegistered() {
        return REGISTERED.get();
    }

    /**
     * NeoForge game-bus {@link ClientTickEvent.Post} entry point driving subterranean cavern FX.
     */
    public static void onClientTick(ClientTickEvent.Post event) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return;
        }
        ClientLevel level = mc.level;
        LivingEntity player = mc.player;
        if (level == null || player == null) {
            reset();
            return;
        }
        if (mc.isPaused()) {
            return;
        }
        ParticleStatus status = mc.options != null ? mc.options.particles().get() : ParticleStatus.ALL;
        tick(level, player, status);
    }

    /**
     * Advances subterranean cavern spores, ceiling goo drips, and ambient cavern audio by one tick.
     */
    public static void tick(
            @Nullable ClientLevel level,
            @Nullable LivingEntity player,
            @Nullable ParticleStatus particleStatus
    ) {
        if (level == null || player == null) {
            reset();
            return;
        }

        int levelIdentity = System.identityHashCode(level);
        if (levelIdentity != lastLevelIdentity) {
            reset();
            lastLevelIdentity = levelIdentity;
        }

        if (!level.dimension().equals(LATEX_DIMENSION_KEY)) {
            if (activeDripCount > 0 || nextDripAudioTick != Long.MIN_VALUE || nextChimeAudioTick != Long.MIN_VALUE) {
                reset();
            }
            return;
        }

        double px = player.getX();
        double py = player.getY();
        double pz = player.getZ();

        // Advance any in-flight ceiling droplets cleanly even as the player ascends out of a cave
        if (activeDripCount > 0) {
            stepActiveDrips(level, level.getRandom(), px, py, pz, particleStatus);
        }

        if (py >= MAX_CAVERN_Y) {
            return;
        }

        SCRATCH_POS.set(Mth.floor(px), Mth.floor(py + 1.0), Mth.floor(pz));
        int skyLight = level.getBrightness(LightLayer.SKY, SCRATCH_POS);
        float intensity = computeCavernIntensity(py, skyLight);
        if (intensity <= 0.0f) {
            return;
        }

        long gameTime = level.getGameTime();
        RandomSource rand = level.getRandom();
        ParticleStatus effectiveStatus = particleStatus != null ? particleStatus : ParticleStatus.ALL;

        // 1. Subtle floating bioluminescent cavern spores & crystal shimmer in vaulted air chambers
        int sporeCount = computeSporeCountForTick(intensity, effectiveStatus, gameTime);
        if (sporeCount > 0) {
            spawnCavernSpores(level, rand, px, py, pz, sporeCount, intensity, effectiveStatus);
        }

        // 2. Periodic solid cave ceiling detection -> glossy dark-latex / goo ceiling droplets
        int scanInterval = ceilingScanIntervalFor(effectiveStatus);
        if (activeDripCount < MAX_ACTIVE_DRIPS
                && (lastCeilingScanTick == Long.MIN_VALUE
                || gameTime < lastCeilingScanTick
                || (gameTime - lastCeilingScanTick) >= scanInterval)) {
            lastCeilingScanTick = gameTime;
            if (rand.nextFloat() <= 0.40f + 0.45f * intensity) {
                trySpawnCeilingGooDrip(level, rand, px, py, pz, effectiveStatus);
            }
        }

        // 3. Subtle distant subterranean drip & crystal chime audio (0.18..0.28 volume)
        tickSubterraneanAudio(level, rand, px, py, pz, gameTime, intensity);
    }

    /** Clears all active ceiling drip slots and audio/scan cooldowns (world switch / disconnect). */
    public static void reset() {
        for (int i = 0; i < MAX_ACTIVE_DRIPS; i++) {
            DRIP_ACTIVE[i] = false;
            DRIP_AGE[i] = 0;
            DRIP_ACCENT[i] = 0;
        }
        nextDripSlot = 0;
        activeDripCount = 0;
        lastLevelIdentity = 0;
        lastCeilingScanTick = Long.MIN_VALUE;
        nextDripAudioTick = Long.MIN_VALUE;
        nextChimeAudioTick = Long.MIN_VALUE;
    }

    /** Returns the count of currently tracked falling ceiling goo droplets ({@code [0, MAX_ACTIVE_DRIPS]}). */
    public static int activeDripCount() {
        return activeDripCount;
    }

    // -------------------------------------------------------------------------
    // Pure-Java Gating, Throttling & Audio Math (Unit-Tested Without MC World)
    // -------------------------------------------------------------------------

    /**
     * Returns {@code true} when the player is underground in a dimly lit cavern
     * ({@code playerY < 56.0} and {@code 0 <= skyLight <= 4}).
     */
    public static boolean isInUndergroundCavern(double playerY, int skyLight) {
        return Double.isFinite(playerY)
                && playerY < MAX_CAVERN_Y
                && skyLight >= 0
                && skyLight <= MAX_CAVERN_SKY_LIGHT;
    }

    /**
     * Smooth C1 depth factor in {@code [0, 1]}: {@code 0.0} at or above {@value #MAX_CAVERN_Y},
     * rising smoothly from {@code 0.35} just below {@value #MAX_CAVERN_Y} to {@code 1.0} at or
     * below {@value #DEEP_CAVERN_Y}.
     */
    public static float computeDepthFactor(double playerY) {
        if (!Double.isFinite(playerY) || playerY >= MAX_CAVERN_Y) {
            return 0.0f;
        }
        if (playerY <= DEEP_CAVERN_Y) {
            return 1.0f;
        }
        float raw = (float) ((MAX_CAVERN_Y - playerY) / (MAX_CAVERN_Y - DEEP_CAVERN_Y));
        float smooth = raw * raw * (3.0f - 2.0f * raw);
        return 0.35f + 0.65f * smooth;
    }

    /**
     * Sky-occlusion factor in {@code [0, 1]}: {@code 1.0} at pitch-dark sky light {@code 0},
     * stepping cleanly down to {@code 0.20} at {@code skyLight == 4}, and {@code 0.0} above {@code 4}.
     */
    public static float computeSkyOcclusionFactor(int skyLight) {
        if (skyLight < 0 || skyLight > MAX_CAVERN_SKY_LIGHT) {
            return 0.0f;
        }
        return (float) (MAX_CAVERN_SKY_LIGHT - skyLight + 1) / (float) (MAX_CAVERN_SKY_LIGHT + 1);
    }

    /**
     * Combined underground cavern atmosphere intensity in {@code [0, 1]} gated by both depth and
     * sky brightness.
     */
    public static float computeCavernIntensity(double playerY, int skyLight) {
        if (!isInUndergroundCavern(playerY, skyLight)) {
            return 0.0f;
        }
        return Math.clamp(computeDepthFactor(playerY) * computeSkyOcclusionFactor(skyLight), 0.0f, 1.0f);
    }

    /**
     * Throttled spore spawn budget for a single client tick:
     * <ul>
     *   <li>{@link ParticleStatus#ALL}: {@code 2..4} spores on active ticks (every 2nd tick in shallow
     *       cavern entrances where {@code intensity < 0.30}, every tick deeper underground).</li>
     *   <li>{@link ParticleStatus#DECREASED}: {@code 1..2} spores on even ticks only.</li>
     *   <li>{@link ParticleStatus#MINIMAL}: {@code 1} spore every 4th tick.</li>
     * </ul>
     */
    public static int computeSporeCountForTick(float intensity, @Nullable ParticleStatus status, long gameTime) {
        if (!Float.isFinite(intensity) || intensity <= 0.0f) {
            return 0;
        }
        float clamped = Math.clamp(intensity, 0.0f, 1.0f);
        if (status == ParticleStatus.MINIMAL) {
            return (gameTime & 3L) == 0L ? 1 : 0;
        }
        if (status == ParticleStatus.DECREASED) {
            if ((gameTime & 1L) != 0L) {
                return 0;
            }
            return clamped >= 0.60f ? 2 : 1;
        }
        if (clamped < 0.30f && (gameTime & 1L) != 0L) {
            return 0;
        }
        return Math.clamp(MIN_SPORES_PER_TICK + Math.round(clamped * 2.0f), MIN_SPORES_PER_TICK, MAX_SPORES_PER_TICK);
    }

    /** Returns the ceiling-drip probe interval in ticks scaled to {@link ParticleStatus}. */
    public static int ceilingScanIntervalFor(@Nullable ParticleStatus status) {
        if (status == ParticleStatus.MINIMAL) {
            return 18;
        }
        if (status == ParticleStatus.DECREASED) {
            return 10;
        }
        return 6;
    }

    /**
     * Maps a uniform roll in {@code [0, 1)} to the bioluminescent spore palette index:
     * {@code 0} = rose-magenta ({@code #E848A8}), {@code 1} = deep violet ({@code #8838E8}),
     * {@code 2} = cyan crystal ({@code #3CE8FF}).
     */
    public static int chooseSporePaletteIndex(float roll) {
        if (roll < 0.44f) {
            return 0;
        }
        if (roll < 0.74f) {
            return 1;
        }
        return 2;
    }

    /**
     * Computes subtle subterranean ambient audio volume strictly clamped within
     * {@code [0.18, 0.28]}.
     */
    public static float computeAmbientAudioVolume(float intensity, float jitter01) {
        float clampedIntensity = Float.isFinite(intensity) ? Math.clamp(intensity, 0.0f, 1.0f) : 0.0f;
        float clampedJitter = Float.isFinite(jitter01) ? Math.clamp(jitter01, 0.0f, 1.0f) : 0.0f;
        float span = AUDIO_MAX_VOLUME - AUDIO_MIN_VOLUME;
        float blend = 0.65f * clampedIntensity + 0.35f * clampedJitter;
        return Math.clamp(AUDIO_MIN_VOLUME + span * blend, AUDIO_MIN_VOLUME, AUDIO_MAX_VOLUME);
    }

    /** Computes randomized cooldown ticks ({@code 90..190}) between distant cavern drip audio cues. */
    public static int computeDripAudioCooldownTicks(float intensity, float roll01) {
        float clampedI = Float.isFinite(intensity) ? Math.clamp(intensity, 0.0f, 1.0f) : 0.0f;
        float clampedR = Float.isFinite(roll01) ? Math.clamp(roll01, 0.0f, 1.0f) : 0.0f;
        int base = 135 - Math.round(clampedI * 45.0f); // 135 shallow -> 90 deep
        return base + Math.round(clampedR * 55.0f);    // 90..190 ticks
    }

    /** Computes randomized cooldown ticks ({@code 180..340}) between distant crystal chime cues. */
    public static int computeChimeAudioCooldownTicks(float intensity, float roll01) {
        float clampedI = Float.isFinite(intensity) ? Math.clamp(intensity, 0.0f, 1.0f) : 0.0f;
        float clampedR = Float.isFinite(roll01) ? Math.clamp(roll01, 0.0f, 1.0f) : 0.0f;
        int base = 240 - Math.round(clampedI * 60.0f); // 240 shallow -> 180 deep
        return base + Math.round(clampedR * 100.0f);   // 180..340 ticks
    }

    /** Resolves {@link ModSoundsV2#DIM_AMBIENT_DRIP} cleanly without allocating on the hot path. */
    @Nullable
    public static SoundEvent resolveAmbientDripSound() {
        if (ModSoundsV2.DIM_AMBIENT_DRIP.isBound()) {
            return ModSoundsV2.DIM_AMBIENT_DRIP.get();
        }
        return BuiltInRegistries.SOUND_EVENT.getOptional(DIM_AMBIENT_DRIP_ID).orElse(null);
    }

    /** Resolves {@link ModSoundsV2#DIM_CRYSTAL_CHIME} cleanly without allocating on the hot path. */
    @Nullable
    public static SoundEvent resolveCrystalChimeSound() {
        if (ModSoundsV2.DIM_CRYSTAL_CHIME.isBound()) {
            return ModSoundsV2.DIM_CRYSTAL_CHIME.get();
        }
        return BuiltInRegistries.SOUND_EVENT.getOptional(DIM_CRYSTAL_CHIME_ID).orElse(null);
    }

    // -------------------------------------------------------------------------
    // Client-Side Spore, Ceiling Goo-Drip & Audio Execution
    // -------------------------------------------------------------------------

    private static void spawnCavernSpores(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            int count,
            float intensity,
            ParticleStatus status
    ) {
        int minY = level.getMinY() + 1;
        int maxY = Math.min(level.getMaxY() - 1, (int) MAX_CAVERN_Y);
        int maxAttempts = count * 2;
        int spawned = 0;

        for (int attempt = 0; attempt < maxAttempts && spawned < count; attempt++) {
            double angle = rand.nextDouble() * (Math.PI * 2.0);
            double dist = SPORE_MIN_RADIUS + Math.sqrt(rand.nextDouble()) * (SPORE_MAX_RADIUS - SPORE_MIN_RADIUS);
            double sx = px + Math.cos(angle) * dist;
            double sy = py + SPORE_MIN_DY + rand.nextDouble() * (SPORE_MAX_DY - SPORE_MIN_DY);
            double sz = pz + Math.sin(angle) * dist;

            int bx = Mth.floor(sx);
            int by = Mth.floor(sy);
            int bz = Mth.floor(sz);
            if (by < minY || by >= maxY) {
                continue;
            }

            SCRATCH_POS.set(bx, by, bz);
            if (!level.isLoaded(SCRATCH_POS) || !level.getBlockState(SCRATCH_POS).isAir()) {
                continue;
            }
            if (level.getBrightness(LightLayer.SKY, SCRATCH_POS) > MAX_CAVERN_SKY_LIGHT) {
                continue;
            }

            int paletteIdx = chooseSporePaletteIndex(rand.nextFloat());
            double vx = (rand.nextDouble() - 0.5) * 0.014;
            double vy = 0.004 + rand.nextDouble() * 0.013;
            double vz = (rand.nextDouble() - 0.5) * 0.014;

            level.addParticle(SPORE_PALETTE[paletteIdx], sx, sy, sz, vx, vy, vz);

            // Subtle crystal shimmer highlight in deeper chambers (skipped on MINIMAL)
            if (status == ParticleStatus.ALL && paletteIdx == 2 && rand.nextFloat() < 0.22f * intensity) {
                level.addParticle(
                        rand.nextBoolean() ? SHIMMER_CYAN_CRYSTAL : SHIMMER_ROSE_MAGENTA,
                        sx, sy + 0.08, sz,
                        vx * 0.4, vy * 0.6, vz * 0.4
                );
                if (rand.nextInt(3) == 0) {
                    level.addParticle(ParticleTypes.END_ROD, sx, sy, sz, 0.0, 0.006, 0.0);
                }
            }
            spawned++;
        }
    }

    private static void trySpawnCeilingGooDrip(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            ParticleStatus status
    ) {
        double angle = rand.nextDouble() * (Math.PI * 2.0);
        double dist = CEILING_MIN_RADIUS + Math.sqrt(rand.nextDouble()) * (CEILING_MAX_RADIUS - CEILING_MIN_RADIUS);
        int bx = Mth.floor(px + Math.cos(angle) * dist);
        int bz = Mth.floor(pz + Math.sin(angle) * dist);
        int startY = Mth.floor(py) + CEILING_SCAN_MIN_DY;
        int endY = Math.min(level.getMaxY() - 2, Mth.floor(py) + CEILING_SCAN_MAX_DY);
        if (startY >= endY) {
            return;
        }

        // Require the block right beneath the candidate ceiling to be open cavern air
        SCRATCH_POS.set(bx, startY - 1, bz);
        if (!level.isLoaded(SCRATCH_POS)) {
            return;
        }
        boolean belowWasAir = level.getBlockState(SCRATCH_POS).isAir();

        for (int y = startY; y <= endY; y++) {
            SCRATCH_POS.set(bx, y, bz);
            BlockState state = level.getBlockState(SCRATCH_POS);
            if (state.isAir()) {
                belowWasAir = true;
                continue;
            }
            if (belowWasAir
                    && state.getFluidState().isEmpty()
                    && state.isFaceSturdy(level, SCRATCH_POS, Direction.DOWN)) {
                // Verify the pocket under the ceiling is genuinely shaded underground
                SCRATCH_POS.set(bx, y - 1, bz);
                if (level.getBrightness(LightLayer.SKY, SCRATCH_POS) > MAX_CAVERN_SKY_LIGHT) {
                    return;
                }
                double dx = bx + 0.15 + rand.nextDouble() * 0.70;
                double dy = y - 0.06;
                double dz = bz + 0.15 + rand.nextDouble() * 0.70;
                enqueueCeilingDrip(dx, dy, dz, (byte) chooseSporePaletteIndex(rand.nextFloat()));
                if (status != ParticleStatus.MINIMAL) {
                    level.addParticle(ParticleTypes.DRIPPING_OBSIDIAN_TEAR, dx, dy, dz, 0.0, -0.015, 0.0);
                }
                return;
            }
            // Hit a non-sturdy / fluid obstruction before finding a solid roof
            return;
        }
    }

    private static void enqueueCeilingDrip(double x, double y, double z, byte accentIdx) {
        int slot = findFreeOrNextDripSlot();
        boolean wasActive = DRIP_ACTIVE[slot];
        DRIP_X[slot] = x;
        DRIP_Y[slot] = y;
        DRIP_Z[slot] = z;
        DRIP_VY[slot] = -0.04;
        DRIP_AGE[slot] = 0;
        DRIP_ACCENT[slot] = accentIdx;
        DRIP_ACTIVE[slot] = true;
        if (!wasActive) {
            activeDripCount++;
        }
    }

    private static void stepActiveDrips(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            @Nullable ParticleStatus status
    ) {
        boolean minimal = (status == ParticleStatus.MINIMAL);
        boolean all = (status == null || status == ParticleStatus.ALL);
        int minY = level.getMinY();

        for (int i = 0; i < MAX_ACTIVE_DRIPS; i++) {
            if (!DRIP_ACTIVE[i]) {
                continue;
            }
            int age = ++DRIP_AGE[i];
            if (age > MAX_DRIP_LIFETIME_TICKS) {
                deactivateDrip(i);
                continue;
            }

            double prevY = DRIP_Y[i];
            double vy = Math.max(DRIP_TERMINAL_VY, DRIP_VY[i] - DRIP_GRAVITY);
            DRIP_VY[i] = vy;

            double x = DRIP_X[i];
            double ny = prevY + vy;
            double z = DRIP_Z[i];

            double dx = x - px;
            double dy = ny - py;
            double dz = z - pz;
            if (dx * dx + dy * dy + dz * dz > DRIP_DESPAWN_DIST_SQ || ny < minY) {
                deactivateDrip(i);
                continue;
            }

            SCRATCH_POS.set(Mth.floor(x), Mth.floor(ny), Mth.floor(z));
            if (!level.isLoaded(SCRATCH_POS)) {
                deactivateDrip(i);
                continue;
            }
            BlockState hitState = level.getBlockState(SCRATCH_POS);
            if (!hitState.isAir() || !hitState.getFluidState().isEmpty()) {
                double impactY = Math.min(prevY, Math.floor(ny) + 1.03);
                spawnDripImpactSparkles(level, rand, x, impactY, z, DRIP_ACCENT[i], status);
                deactivateDrip(i);
                continue;
            }

            DRIP_Y[i] = ny;
            level.addParticle(GOO_DRIP_CORE, x, ny, z, 0.0, vy * 0.25, 0.0);
            if (all && (age & 1) == 0) {
                level.addParticle(GOO_DRIP_TRAIL, x, prevY, z, 0.0, -0.01, 0.0);
            } else if (!minimal && (age % 3 == 0)) {
                level.addParticle(GOO_DRIP_TRAIL, x, prevY, z, 0.0, -0.01, 0.0);
            }
        }
    }

    private static void spawnDripImpactSparkles(
            ClientLevel level,
            RandomSource rand,
            double x,
            double y,
            double z,
            byte accentIdx,
            @Nullable ParticleStatus status
    ) {
        int sparkles = (status == ParticleStatus.MINIMAL) ? 2 : ((status == ParticleStatus.DECREASED) ? 3 : 5);
        DustParticleOptions accentDust = (accentIdx == 2) ? SHIMMER_CYAN_CRYSTAL : GOO_SPLASH_SPARKLE;
        for (int i = 0; i < sparkles; i++) {
            double theta = (Math.PI * 2.0 * i) / sparkles + rand.nextDouble() * 0.5;
            double speed = 0.035 + rand.nextDouble() * 0.045;
            level.addParticle(
                    (i & 1) == 0 ? GOO_DRIP_TRAIL : accentDust,
                    x, y, z,
                    Math.cos(theta) * speed,
                    0.06 + rand.nextDouble() * 0.06,
                    Math.sin(theta) * speed
            );
        }
        if (status != ParticleStatus.MINIMAL) {
            level.addParticle(ParticleTypes.SPLASH, x, y + 0.02, z, 0.0, 0.04, 0.0);
            if (status == null || status == ParticleStatus.ALL) {
                level.addParticle(ParticleTypes.GLOW, x, y + 0.05, z, 0.0, 0.025, 0.0);
            }
        }
    }

    private static void tickSubterraneanAudio(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            long gameTime,
            float intensity
    ) {
        if (nextDripAudioTick == Long.MIN_VALUE || gameTime + 1200L < nextDripAudioTick) {
            nextDripAudioTick = gameTime + computeDripAudioCooldownTicks(intensity, rand.nextFloat());
        }
        if (nextChimeAudioTick == Long.MIN_VALUE || gameTime + 1600L < nextChimeAudioTick) {
            nextChimeAudioTick = gameTime + computeChimeAudioCooldownTicks(intensity, rand.nextFloat());
        }

        if (gameTime >= nextDripAudioTick) {
            nextDripAudioTick = gameTime + (long) computeDripAudioCooldownTicks(intensity, rand.nextFloat()) * CAVERN_AUDIO_PACING_MULTIPLIER;
            if (nextChimeAudioTick < gameTime + MIN_AUDIO_SEPARATION_TICKS) {
                nextChimeAudioTick = gameTime + MIN_AUDIO_SEPARATION_TICKS;
            }
            SoundEvent dripSound = resolveAmbientDripSound();
            if (dripSound != null) {
                playDistantCavernSound(level, rand, px, py, pz, dripSound, intensity, 5.5, 10.5, 0.86f, 0.24f);
            }
            return;
        }

        if (gameTime >= nextChimeAudioTick) {
            nextChimeAudioTick = gameTime + (long) computeChimeAudioCooldownTicks(intensity, rand.nextFloat()) * CAVERN_AUDIO_PACING_MULTIPLIER;
            if (nextDripAudioTick < gameTime + MIN_AUDIO_SEPARATION_TICKS) {
                nextDripAudioTick = gameTime + MIN_AUDIO_SEPARATION_TICKS;
            }
            SoundEvent chimeSound = resolveCrystalChimeSound();
            if (chimeSound != null) {
                playDistantCavernSound(level, rand, px, py, pz, chimeSound, intensity, 7.0, 12.5, 0.92f, 0.20f);
            }
        }
    }

    private static void playDistantCavernSound(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            SoundEvent sound,
            float intensity,
            double minDist,
            double maxDist,
            float pitchBase,
            float pitchSpread
    ) {
        double angle = rand.nextDouble() * (Math.PI * 2.0);
        double dist = minDist + rand.nextDouble() * (maxDist - minDist);
        double sx = px + Math.cos(angle) * dist;
        double sy = py + (rand.nextDouble() - 0.35) * 4.5;
        double sz = pz + Math.sin(angle) * dist;
        float volume = computeAmbientAudioVolume(intensity, rand.nextFloat());
        float pitch = pitchBase + rand.nextFloat() * pitchSpread;
        level.playLocalSound(sx, sy, sz, sound, SoundSource.AMBIENT, volume, pitch, false);
    }

    private static int findFreeOrNextDripSlot() {
        for (int offset = 0; offset < MAX_ACTIVE_DRIPS; offset++) {
            int idx = (nextDripSlot + offset) % MAX_ACTIVE_DRIPS;
            if (!DRIP_ACTIVE[idx]) {
                nextDripSlot = (idx + 1) % MAX_ACTIVE_DRIPS;
                return idx;
            }
        }
        int overwrite = nextDripSlot;
        nextDripSlot = (nextDripSlot + 1) % MAX_ACTIVE_DRIPS;
        return overwrite;
    }

    private static void deactivateDrip(int slot) {
        if (DRIP_ACTIVE[slot]) {
            DRIP_ACTIVE[slot] = false;
            DRIP_AGE[slot] = 0;
            activeDripCount = Math.max(0, activeDripCount - 1);
        }
    }
}
