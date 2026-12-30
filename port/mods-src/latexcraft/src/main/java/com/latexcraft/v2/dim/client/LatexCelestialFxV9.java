package com.latexcraft.v2.dim.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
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
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.block.state.BlockState;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.jetbrains.annotations.Nullable;

/**
 * Strictly client-only, zero-GC Wave {@code v1.0.67} Celestial Atmosphere &amp; Deep-Cavern FX
 * engine for {@code latexcraft:latex_dimension}.
 *
 * <p>Hook instruction for {@code LatexV2ClientSetup.initClient(IEventBus)} (strictly behind
 * {@code Dist.CLIENT}):
 * <pre>{@code
 * LatexCelestialFxV9.register();
 * }</pre>
 *
 * <p>Provides three distinct atmospheric layers strictly capped inside a hard
 * {@value #MAX_PARTICLES_PER_TICK} particles/tick budget with <b>zero heap-allocation opcodes</b>
 * ({@code NEW}, {@code NEWARRAY}, {@code ANEWARRAY}, {@code MULTIANEWARRAY}, {@code INVOKEDYNAMIC})
 * anywhere in its tick execution path:
 * <ol>
 *   <li><b>Celestial Rose-Violet Shooting Stars (Night):</b> Periodic luminous shooting-star comet
 *       trails streaking high across the starry aurora sky with soft distant chime SFX.</li>
 *   <li><b>Nocturnal Glowing Goo-Rain Splash Rings (Night):</b> Falling glowing droplets bursting
 *       into expanding 3-stage radial splash rings with soft droplet SFX upon surface impact.</li>
 *   <li><b>Deep-Cavern Biome Motes ({@code Y < 50}):</b> Floating amethyst/rose spore motes in
 *       {@code latexcraft:bioluminescent_geode_caverns} and warm rising volcanic embers in
 *       {@code latexcraft:obsidian_magma_abyss}.</li>
 * </ol>
 */
public final class LatexCelestialFxV9 {

    /** Hard ceiling on total client particles emitted per tick across all 3 FX layers combined. */
    public static final int MAX_PARTICLES_PER_TICK = 20;

    /** Maximum player Y elevation (exclusive) considered deep underground for cavern spore/ember FX. */
    public static final double MAX_DEEP_CAVERN_Y = 50.0;

    /** Minimum player Y elevation (inclusive) for high-sky shooting stars and surface goo-rain FX. */
    public static final double MIN_SURFACE_SKY_Y = 48.0;

    /** Night sky window ticks (matching Latex Dimension dusk-to-dawn nocturnal arc). */
    public static final long NIGHT_START_TICK = 12500L;
    public static final long NIGHT_FULL_TICK = 13500L;
    public static final long NIGHT_TAPER_TICK = 22500L;
    public static final long NIGHT_END_TICK = 23500L;

    /** Bounded primitive SoA capacities (zero heap allocations during ticks). */
    public static final int MAX_ACTIVE_STARS = 6;
    public static final int MAX_ACTIVE_DROPLETS = 16;
    public static final int MAX_SPLASH_RINGS = 10;
    public static final int SPLASH_RING_STAGES = 3;

    /** Interned dimension &amp; biome keys (zero runtime Identifier/ResourceKey allocations). */
    public static final Identifier LATEX_DIMENSION_ID = ModIdsV2.id(ModIdsV2.LATEX_DIMENSION);
    public static final ResourceKey<Level> LATEX_DIMENSION_KEY =
            ResourceKey.create(Registries.DIMENSION, LATEX_DIMENSION_ID);

    public static final Identifier BIOLUMINESCENT_GEODE_CAVERNS_ID =
            Identifier.fromNamespaceAndPath(ModIdsV2.MOD_ID, "bioluminescent_geode_caverns");
    public static final Identifier OBSIDIAN_MAGMA_ABYSS_ID =
            Identifier.fromNamespaceAndPath(ModIdsV2.MOD_ID, "obsidian_magma_abyss");
    public static final Identifier AMETHYST_CRYSTAL_SAVANNA_ID =
            Identifier.fromNamespaceAndPath(ModIdsV2.MOD_ID, "amethyst_crystal_savanna");
    public static final Identifier CRIMSON_RESIN_GROTTOS_ID =
            Identifier.fromNamespaceAndPath(ModIdsV2.MOD_ID, "crimson_resin_grottos");

    public static final ResourceKey<Biome> BIOLUMINESCENT_GEODE_CAVERNS_KEY =
            ResourceKey.create(Registries.BIOME, BIOLUMINESCENT_GEODE_CAVERNS_ID);
    public static final ResourceKey<Biome> OBSIDIAN_MAGMA_ABYSS_KEY =
            ResourceKey.create(Registries.BIOME, OBSIDIAN_MAGMA_ABYSS_ID);
    public static final ResourceKey<Biome> AMETHYST_CRYSTAL_SAVANNA_KEY =
            ResourceKey.create(Registries.BIOME, AMETHYST_CRYSTAL_SAVANNA_ID);
    public static final ResourceKey<Biome> CRIMSON_RESIN_GROTTOS_KEY =
            ResourceKey.create(Registries.BIOME, CRIMSON_RESIN_GROTTOS_ID);

    /** Wave v1.0.67 optional studio SFX IDs (auto-resolved once with safe v2 fallbacks). */
    public static final Identifier V9_SHOOTING_STAR_CHIME_ID =
            Identifier.fromNamespaceAndPath(ModIdsV2.MOD_ID, "v9_shooting_star_chime");
    public static final Identifier V9_GOO_RAIN_SPLASH_ID =
            Identifier.fromNamespaceAndPath(ModIdsV2.MOD_ID, "v9_goo_rain_splash");

    /** Deep-cavern biome atmosphere categories. */
    public static final int CAVERN_KIND_NONE = 0;
    public static final int CAVERN_KIND_GEODE_PRIMARY = 1;
    public static final int CAVERN_KIND_MAGMA_PRIMARY = 2;
    public static final int CAVERN_KIND_GEODE_SECONDARY = 3;
    public static final int CAVERN_KIND_MAGMA_SECONDARY = 4;

    /** Bliss-safe RGB palette constants (all channels capped <= 232 to prevent shader over-bloom). */
    public static final int STAR_ROSE_HEAD_RGB = 0xE67AC4;
    public static final int STAR_VIOLET_TAIL_RGB = 0xA85CE6;
    public static final int STAR_CYAN_TAIL_RGB = 0x5ADAE6;
    public static final int GOO_DROP_ROSE_RGB = 0xDC5AA8;
    public static final int GOO_DROP_VIOLET_RGB = 0x9B4CE0;
    public static final int GOO_DROP_CYAN_RGB = 0x48D4E4;
    public static final int GEODE_AMETHYST_SPORE_RGB = 0xBA68E6;
    public static final int GEODE_ROSE_SPORE_RGB = 0xE26CB8;
    public static final int MAGMA_EMBER_AMBER_RGB = 0xE68A34;
    public static final int MAGMA_EMBER_CRIMSON_RGB = 0xDC483E;

    // Static pre-allocated immutable DustParticleOptions (ZERO per-tick allocations!)
    private static final DustParticleOptions STAR_HEAD_ROSE = new DustParticleOptions(STAR_ROSE_HEAD_RGB, 1.38f);
    private static final DustParticleOptions STAR_TAIL_VIOLET = new DustParticleOptions(STAR_VIOLET_TAIL_RGB, 0.92f);
    private static final DustParticleOptions STAR_TAIL_CYAN = new DustParticleOptions(STAR_CYAN_TAIL_RGB, 0.84f);

    private static final DustParticleOptions[] DROP_CORE_DUST = {
            new DustParticleOptions(GOO_DROP_ROSE_RGB, 1.15f),
            new DustParticleOptions(GOO_DROP_VIOLET_RGB, 1.12f),
            new DustParticleOptions(GOO_DROP_CYAN_RGB, 1.08f)
    };
    private static final DustParticleOptions[] DROP_RING_DUST = {
            new DustParticleOptions(GOO_DROP_ROSE_RGB, 0.78f),
            new DustParticleOptions(GOO_DROP_VIOLET_RGB, 0.76f),
            new DustParticleOptions(GOO_DROP_CYAN_RGB, 0.74f)
    };

    private static final DustParticleOptions GEODE_AMETHYST_MOTE =
            new DustParticleOptions(GEODE_AMETHYST_SPORE_RGB, 0.76f);
    private static final DustParticleOptions GEODE_ROSE_MOTE =
            new DustParticleOptions(GEODE_ROSE_SPORE_RGB, 0.72f);
    private static final DustParticleOptions MAGMA_AMBER_EMBER =
            new DustParticleOptions(MAGMA_EMBER_AMBER_RGB, 0.82f);
    private static final DustParticleOptions MAGMA_CRIMSON_EMBER =
            new DustParticleOptions(MAGMA_EMBER_CRIMSON_RGB, 0.78f);

    // Single reusable MutableBlockPos cursor (ZERO per-tick BlockPos allocations!)
    private static final BlockPos.MutableBlockPos SCRATCH_POS = new BlockPos.MutableBlockPos();

    // Flat SoA primitive ring buffer: Celestial Shooting Stars
    private static final double[] STAR_X = new double[MAX_ACTIVE_STARS];
    private static final double[] STAR_Y = new double[MAX_ACTIVE_STARS];
    private static final double[] STAR_Z = new double[MAX_ACTIVE_STARS];
    private static final double[] STAR_VX = new double[MAX_ACTIVE_STARS];
    private static final double[] STAR_VY = new double[MAX_ACTIVE_STARS];
    private static final double[] STAR_VZ = new double[MAX_ACTIVE_STARS];
    private static final short[] STAR_AGE = new short[MAX_ACTIVE_STARS];
    private static final short[] STAR_LIFE = new short[MAX_ACTIVE_STARS];
    private static final byte[] STAR_PALETTE = new byte[MAX_ACTIVE_STARS];
    private static final boolean[] STAR_ACTIVE = new boolean[MAX_ACTIVE_STARS];

    // Flat SoA primitive ring buffer: Falling Nocturnal Glowing Goo Droplets
    private static final double[] DROP_X = new double[MAX_ACTIVE_DROPLETS];
    private static final double[] DROP_Y = new double[MAX_ACTIVE_DROPLETS];
    private static final double[] DROP_Z = new double[MAX_ACTIVE_DROPLETS];
    private static final double[] DROP_VX = new double[MAX_ACTIVE_DROPLETS];
    private static final double[] DROP_VY = new double[MAX_ACTIVE_DROPLETS];
    private static final double[] DROP_VZ = new double[MAX_ACTIVE_DROPLETS];
    private static final byte[] DROP_COLOR = new byte[MAX_ACTIVE_DROPLETS];
    private static final short[] DROP_AGE = new short[MAX_ACTIVE_DROPLETS];
    private static final boolean[] DROP_ACTIVE = new boolean[MAX_ACTIVE_DROPLETS];

    // Flat SoA primitive ring buffer: Expanding Surface-Impact Splash Rings
    private static final double[] RING_X = new double[MAX_SPLASH_RINGS];
    private static final double[] RING_Y = new double[MAX_SPLASH_RINGS];
    private static final double[] RING_Z = new double[MAX_SPLASH_RINGS];
    private static final float[] RING_PHASE = new float[MAX_SPLASH_RINGS];
    private static final byte[] RING_COLOR = new byte[MAX_SPLASH_RINGS];
    private static final byte[] RING_STAGE = new byte[MAX_SPLASH_RINGS];
    private static final boolean[] RING_ACTIVE = new boolean[MAX_SPLASH_RINGS];

    private static final double DROP_GRAVITY = 0.022;
    private static final double DROP_TERMINAL_VY = -0.44;
    private static final int MAX_DROP_LIFETIME_TICKS = 96;
    private static final double DROP_DESPAWN_DIST_SQ = 34.0 * 34.0;
    private static final int MIN_STAR_CHIME_INTERVAL = 120;
    private static final int MIN_SPLASH_SFX_INTERVAL = 8;

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    // Cached resolved SoundEvents (resolved lazily once, zero allocations in hot tick!)
    private static boolean starChimeResolved;
    private static @Nullable SoundEvent cachedStarChime;
    private static boolean gooSplashResolved;
    private static @Nullable SoundEvent cachedGooSplash;

    private static int nextStarSlot;
    private static int activeStarCount;
    private static int nextDropSlot;
    private static int activeDropCount;
    private static int nextRingSlot;
    private static int activeRingCount;

    private static int lastLevelIdentity;
    private static long nextStarSpawnTick = Long.MIN_VALUE;
    private static long lastStarChimeTick = Long.MIN_VALUE;
    private static long lastSplashSfxTick = Long.MIN_VALUE;

    private LatexCelestialFxV9() {}

    /**
     * Idempotently registers the {@link ClientTickEvent.Post} listener on {@link NeoForge#EVENT_BUS}.
     * Call strictly on {@code Dist.CLIENT} from {@code LatexV2ClientSetup.initClient(IEventBus)}.
     */
    public static void register() {
        if (REGISTERED.compareAndSet(false, true)) {
            NeoForge.EVENT_BUS.addListener(LatexCelestialFxV9::onClientTick);
        }
    }

    /** Returns {@code true} once {@link #register()} has attached the client tick listener. */
    public static boolean isRegistered() {
        return REGISTERED.get();
    }

    /** NeoForge game-bus {@link ClientTickEvent.Post} entry point (zero heap allocations). */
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

    /** Clears all active primitive SoA pools &amp; timers (world switch / disconnect hygiene). */
    public static void reset() {
        for (int i = 0; i < MAX_ACTIVE_STARS; i++) {
            STAR_ACTIVE[i] = false;
            STAR_AGE[i] = 0;
            STAR_LIFE[i] = 0;
        }
        for (int i = 0; i < MAX_ACTIVE_DROPLETS; i++) {
            DROP_ACTIVE[i] = false;
            DROP_AGE[i] = 0;
        }
        for (int i = 0; i < MAX_SPLASH_RINGS; i++) {
            RING_ACTIVE[i] = false;
            RING_STAGE[i] = 0;
        }
        nextStarSlot = 0;
        activeStarCount = 0;
        nextDropSlot = 0;
        activeDropCount = 0;
        nextRingSlot = 0;
        activeRingCount = 0;
        lastLevelIdentity = 0;
        nextStarSpawnTick = Long.MIN_VALUE;
        lastStarChimeTick = Long.MIN_VALUE;
        lastSplashSfxTick = Long.MIN_VALUE;
    }

    public static int activeStarCount() {
        return activeStarCount;
    }

    public static int activeDropletCount() {
        return activeDropCount;
    }

    public static int activeSplashRingCount() {
        return activeRingCount;
    }

    /**
     * Advances Celestial Shooting Stars, Nocturnal Goo-Rain Splash Rings, and Deep-Cavern Spore /
     * Ember FX by one client tick inside the strict {@value #MAX_PARTICLES_PER_TICK} particle cap.
     *
     * <p>Guaranteed zero heap-allocation opcodes in bytecode.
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

        int levelId = System.identityHashCode(level);
        if (levelId != lastLevelIdentity) {
            reset();
            lastLevelIdentity = levelId;
        }

        if (!level.dimension().equals(LATEX_DIMENSION_KEY)) {
            if (activeStarCount > 0 || activeDropCount > 0 || activeRingCount > 0) {
                reset();
            }
            return;
        }

        ParticleStatus effectiveStatus = particleStatus != null ? particleStatus : ParticleStatus.ALL;
        int remainingBudget = budgetForStatus(effectiveStatus);
        if (remainingBudget <= 0) {
            return;
        }

        long gameTime = level.getGameTime();
        RandomSource rand = level.getRandom();
        double px = player.getX();
        double py = player.getY();
        double pz = player.getZ();

        // Advance any active splash rings and in-flight droplets/stars first
        if (activeRingCount > 0 && remainingBudget > 0) {
            remainingBudget -= stepSplashRings(level, remainingBudget);
        }
        if (activeStarCount > 0 && remainingBudget > 0) {
            remainingBudget -= stepShootingStars(level, remainingBudget);
        }
        if (activeDropCount > 0 && remainingBudget > 0) {
            remainingBudget -= stepNocturnalDroplets(level, rand, px, py, pz, gameTime, remainingBudget);
        }

        // Layer 1 & 2: Nighttime Shooting Stars & Nocturnal Glowing Goo-Rain Droplets (surface/open sky)
        float nightIntensity = computeNightSkyIntensity(level.getDefaultClockTime());
        if (nightIntensity > 0.05f && py >= MIN_SURFACE_SKY_Y) {
            int pbx = Mth.floor(px);
            int pby = Mth.floor(py + 1.0);
            int pbz = Mth.floor(pz);
            SCRATCH_POS.set(pbx, pby, pbz);
            int skyLight = (!level.isOutsideBuildHeight(SCRATCH_POS) && level.isLoaded(SCRATCH_POS))
                    ? level.getBrightness(LightLayer.SKY, SCRATCH_POS)
                    : 0;

            if (skyLight >= 8) {
                maybeSpawnShootingStar(level, rand, px, py, pz, gameTime, nightIntensity, effectiveStatus);
                maybeSpawnNocturnalDroplet(level, rand, px, py, pz, nightIntensity, effectiveStatus);
            }
        }

        // Layer 3: Deep-Cavern Subterranean Spores (Bioluminescent Geode Caverns) & Embers (Obsidian Magma Abyss)
        if (remainingBudget > 0 && py < MAX_DEEP_CAVERN_Y) {
            tickDeepCavernBiomeParticles(level, rand, px, py, pz, gameTime, effectiveStatus, remainingBudget);
        }
    }

    // -------------------------------------------------------------------------
    // Pure-Java Gating, Budget & Night-Cycle Math (Zero Allocations)
    // -------------------------------------------------------------------------

    /**
     * Smooth C1 night sky intensity in {@code [0, 1]}: {@code 0} during daylight, smoothly ramping
     * over {@code [12500..13500]}, holding {@code 1.0} through midnight, and tapering over
     * {@code [22500..23500]}.
     */
    public static float computeNightSkyIntensity(long clockTime) {
        long tod = Math.floorMod(clockTime, 24000L);
        if (tod < NIGHT_START_TICK || tod >= NIGHT_END_TICK) {
            return 0.0f;
        }
        if (tod < NIGHT_FULL_TICK) {
            float t = (float) (tod - NIGHT_START_TICK) / (float) (NIGHT_FULL_TICK - NIGHT_START_TICK);
            return t * t * (3.0f - 2.0f * t);
        }
        if (tod <= NIGHT_TAPER_TICK) {
            return 1.0f;
        }
        float t = (float) (NIGHT_END_TICK - tod) / (float) (NIGHT_END_TICK - NIGHT_TAPER_TICK);
        return t * t * (3.0f - 2.0f * t);
    }

    /** Hard per-tick particle budget respecting vanilla ParticleStatus setting. */
    public static int budgetForStatus(@Nullable ParticleStatus status) {
        if (status == null || status == ParticleStatus.ALL) {
            return MAX_PARTICLES_PER_TICK;
        }
        if (status == ParticleStatus.DECREASED) {
            return 10;
        }
        return 3;
    }

    /** Computes shooting-star spawn cooldown ticks based on night intensity &amp; particle setting. */
    public static int computeStarSpawnIntervalTicks(float nightIntensity, @Nullable ParticleStatus status) {
        if (!Float.isFinite(nightIntensity) || nightIntensity <= 0.05f) {
            return 240;
        }
        float base = 64.0f - 30.0f * Math.clamp(nightIntensity, 0.0f, 1.0f);
        if (status == ParticleStatus.DECREASED) {
            base *= 1.6f;
        } else if (status == ParticleStatus.MINIMAL) {
            base *= 2.8f;
        }
        return Math.max(24, Math.round(base));
    }

    /** Classifies a deep-cavern biome holder into Geode Spore or Magma Ember category (zero alloc). */
    public static int classifyDeepCavernBiome(@Nullable Holder<Biome> biomeHolder) {
        if (biomeHolder == null) {
            return CAVERN_KIND_NONE;
        }
        if (biomeHolder.is(BIOLUMINESCENT_GEODE_CAVERNS_KEY)) {
            return CAVERN_KIND_GEODE_PRIMARY;
        }
        if (biomeHolder.is(OBSIDIAN_MAGMA_ABYSS_KEY)) {
            return CAVERN_KIND_MAGMA_PRIMARY;
        }
        if (biomeHolder.is(AMETHYST_CRYSTAL_SAVANNA_KEY)) {
            return CAVERN_KIND_GEODE_SECONDARY;
        }
        if (biomeHolder.is(CRIMSON_RESIN_GROTTOS_KEY)) {
            return CAVERN_KIND_MAGMA_SECONDARY;
        }
        return CAVERN_KIND_NONE;
    }

    /** Computes per-tick deep-cavern spore/ember particle count inside budget. */
    public static int computeCavernMoteBudget(
            int cavernKind,
            double playerY,
            @Nullable ParticleStatus status,
            long gameTime
    ) {
        if (cavernKind == CAVERN_KIND_NONE || !Double.isFinite(playerY) || playerY >= MAX_DEEP_CAVERN_Y) {
            return 0;
        }
        boolean primary = cavernKind == CAVERN_KIND_GEODE_PRIMARY || cavernKind == CAVERN_KIND_MAGMA_PRIMARY;
        if (status == ParticleStatus.MINIMAL) {
            return (primary && (gameTime & 3L) == 0L) ? 1 : 0;
        }
        if (status == ParticleStatus.DECREASED) {
            return primary ? (((gameTime & 1L) == 0L) ? 3 : 1) : (((gameTime & 3L) == 0L) ? 1 : 0);
        }
        return primary ? 5 : (((gameTime & 1L) == 0L) ? 2 : 1);
    }

    // -------------------------------------------------------------------------
    // Layer 1: Celestial Rose-Violet Shooting Stars (Zero-Alloc SoA)
    // -------------------------------------------------------------------------

    private static void maybeSpawnShootingStar(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            long gameTime,
            float nightIntensity,
            ParticleStatus status
    ) {
        if (activeStarCount >= MAX_ACTIVE_STARS) {
            return;
        }
        if (nextStarSpawnTick != Long.MIN_VALUE && gameTime >= nextStarSpawnTick - 400L && gameTime < nextStarSpawnTick) {
            return;
        }
        int interval = computeStarSpawnIntervalTicks(nightIntensity, status);
        nextStarSpawnTick = gameTime + interval + rand.nextInt(Math.max(8, interval / 2));

        int slot = findFreeStarSlot();
        if (slot < 0) {
            return;
        }

        double spawnAngle = rand.nextDouble() * (Math.PI * 2.0);
        double spawnDist = 28.0 + rand.nextDouble() * 34.0;
        double sx = px + Math.cos(spawnAngle) * spawnDist;
        double sy = Math.min(level.getMaxY() - 6.0, py + 42.0 + rand.nextDouble() * 24.0);
        double sz = pz + Math.sin(spawnAngle) * spawnDist;

        // Sweep tangentially across the aurora vault
        double travelAngle = spawnAngle + (rand.nextBoolean() ? 1.35 : -1.35) + (rand.nextDouble() - 0.5) * 0.55;
        double speed = 1.60 + rand.nextDouble() * 0.75;
        STAR_X[slot] = sx;
        STAR_Y[slot] = sy;
        STAR_Z[slot] = sz;
        STAR_VX[slot] = Math.cos(travelAngle) * speed;
        STAR_VY[slot] = -0.18 - rand.nextDouble() * 0.18;
        STAR_VZ[slot] = Math.sin(travelAngle) * speed;
        STAR_AGE[slot] = 0;
        STAR_LIFE[slot] = (short) (16 + rand.nextInt(11));
        STAR_PALETTE[slot] = (byte) (rand.nextBoolean() ? 0 : 1);
        STAR_ACTIVE[slot] = true;
        activeStarCount++;

        // Soft distant celestial chime on spawn (strictly throttled)
        if (lastStarChimeTick == Long.MIN_VALUE
                || gameTime < lastStarChimeTick
                || (gameTime - lastStarChimeTick) >= MIN_STAR_CHIME_INTERVAL) {
            SoundEvent chime = resolveShootingStarChime();
            if (chime != null) {
                lastStarChimeTick = gameTime;
                float vol = 0.14f + rand.nextFloat() * 0.08f;
                float pitch = 1.18f + rand.nextFloat() * 0.24f;
                level.playLocalSound(px, py + 12.0, pz, chime, SoundSource.AMBIENT, vol, pitch, false);
            }
        }
    }

    private static int stepShootingStars(ClientLevel level, int budget) {
        int emitted = 0;
        for (int i = 0; i < MAX_ACTIVE_STARS; i++) {
            if (!STAR_ACTIVE[i]) {
                continue;
            }
            double x = STAR_X[i];
            double y = STAR_Y[i];
            double z = STAR_Z[i];
            double vx = STAR_VX[i];
            double vy = STAR_VY[i];
            double vz = STAR_VZ[i];

            if (emitted < budget) {
                level.addParticle(STAR_HEAD_ROSE, x, y, z, vx * 0.04, vy * 0.04, vz * 0.04);
                emitted++;
            }
            DustParticleOptions tail = (STAR_PALETTE[i] == 0) ? STAR_TAIL_VIOLET : STAR_TAIL_CYAN;
            if (emitted < budget) {
                level.addParticle(tail, x - vx * 0.38, y - vy * 0.38, z - vz * 0.38, 0.0, -0.01, 0.0);
                emitted++;
            }
            if (emitted < budget) {
                level.addParticle(ParticleTypes.END_ROD, x - vx * 0.72, y - vy * 0.72, z - vz * 0.72, 0.0, -0.012, 0.0);
                emitted++;
            }

            STAR_X[i] = x + vx;
            STAR_Y[i] = y + vy;
            STAR_Z[i] = z + vz;
            int age = STAR_AGE[i] + 1;
            STAR_AGE[i] = (short) age;
            if (age >= STAR_LIFE[i]) {
                STAR_ACTIVE[i] = false;
                activeStarCount = Math.max(0, activeStarCount - 1);
            }
        }
        return emitted;
    }

    // -------------------------------------------------------------------------
    // Layer 2: Nocturnal Glowing Goo-Droplets & Expanding Splash Rings (Zero-Alloc SoA)
    // -------------------------------------------------------------------------

    private static void maybeSpawnNocturnalDroplet(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            float nightIntensity,
            ParticleStatus status
    ) {
        if (activeDropCount >= MAX_ACTIVE_DROPLETS) {
            return;
        }
        float chance = (status == ParticleStatus.ALL)
                ? (0.28f + 0.42f * nightIntensity)
                : (status == ParticleStatus.DECREASED ? 0.24f * nightIntensity : 0.10f * nightIntensity);
        if (rand.nextFloat() > chance) {
            return;
        }

        int slot = findFreeDropletSlot();
        if (slot < 0) {
            return;
        }

        double ang = rand.nextDouble() * (Math.PI * 2.0);
        double rad = 2.5 + rand.nextDouble() * 16.5;
        double dx = px + Math.cos(ang) * rad;
        double dz = pz + Math.sin(ang) * rad;
        double dy = Math.min(level.getMaxY() - 2.0, py + 11.0 + rand.nextDouble() * 9.0);

        SCRATCH_POS.set(Mth.floor(dx), Mth.floor(dy), Mth.floor(dz));
        if (level.isOutsideBuildHeight(SCRATCH_POS) || !level.isLoaded(SCRATCH_POS)) {
            return;
        }
        if (!level.getBlockState(SCRATCH_POS).isAir()) {
            return;
        }

        DROP_X[slot] = dx;
        DROP_Y[slot] = dy;
        DROP_Z[slot] = dz;
        DROP_VX[slot] = (rand.nextDouble() - 0.5) * 0.03;
        DROP_VY[slot] = -0.18 - rand.nextDouble() * 0.12;
        DROP_VZ[slot] = (rand.nextDouble() - 0.5) * 0.03;
        DROP_COLOR[slot] = (byte) rand.nextInt(DROP_CORE_DUST.length);
        DROP_AGE[slot] = 0;
        DROP_ACTIVE[slot] = true;
        activeDropCount++;
    }

    private static int stepNocturnalDroplets(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            long gameTime,
            int budget
    ) {
        int emitted = 0;
        for (int i = 0; i < MAX_ACTIVE_DROPLETS; i++) {
            if (!DROP_ACTIVE[i]) {
                continue;
            }
            double x = DROP_X[i];
            double y = DROP_Y[i];
            double z = DROP_Z[i];
            double vy = Math.max(DROP_TERMINAL_VY, DROP_VY[i] - DROP_GRAVITY);
            double nx = x + DROP_VX[i];
            double ny = y + vy;
            double nz = z + DROP_VZ[i];

            double ddx = nx - px;
            double ddy = ny - py;
            double ddz = nz - pz;
            int age = DROP_AGE[i] + 1;
            if (age >= MAX_DROP_LIFETIME_TICKS || (ddx * ddx + ddy * ddy + ddz * ddz) > DROP_DESPAWN_DIST_SQ) {
                DROP_ACTIVE[i] = false;
                activeDropCount = Math.max(0, activeDropCount - 1);
                continue;
            }

            int bx = Mth.floor(nx);
            int by = Mth.floor(ny);
            int bz = Mth.floor(nz);
            SCRATCH_POS.set(bx, by, bz);
            if (level.isOutsideBuildHeight(SCRATCH_POS) || !level.isLoaded(SCRATCH_POS)) {
                DROP_ACTIVE[i] = false;
                activeDropCount = Math.max(0, activeDropCount - 1);
                continue;
            }

            BlockState hitState = level.getBlockState(SCRATCH_POS);
            if (!hitState.isAir() || !hitState.getFluidState().isEmpty()) {
                // Impact! Spawn expanding radial splash ring + soft droplet splash SFX
                double impactY = by + 1.04;
                spawnSplashRing(nx, impactY, nz, DROP_COLOR[i], rand.nextFloat() * 6.2831855f);
                maybePlayGooSplashSound(level, rand, nx, impactY, nz, gameTime);
                DROP_ACTIVE[i] = false;
                activeDropCount = Math.max(0, activeDropCount - 1);
                continue;
            }

            DROP_X[i] = nx;
            DROP_Y[i] = ny;
            DROP_Z[i] = nz;
            DROP_VY[i] = vy;
            DROP_AGE[i] = (short) age;

            if (emitted < budget && (age & 1) == 0) {
                int col = DROP_COLOR[i];
                DustParticleOptions dust = (col >= 0 && col < DROP_CORE_DUST.length)
                        ? DROP_CORE_DUST[col]
                        : DROP_CORE_DUST[0];
                level.addParticle(dust, nx, ny, nz, 0.0, vy * 0.2, 0.0);
                emitted++;
            }
        }
        return emitted;
    }

    private static void spawnSplashRing(double x, double y, double z, byte colorIdx, float phase) {
        int slot = findFreeRingSlot();
        if (slot < 0) {
            return;
        }
        RING_X[slot] = x;
        RING_Y[slot] = y;
        RING_Z[slot] = z;
        RING_COLOR[slot] = colorIdx;
        RING_PHASE[slot] = phase;
        RING_STAGE[slot] = 0;
        RING_ACTIVE[slot] = true;
        activeRingCount++;
    }

    private static int stepSplashRings(ClientLevel level, int budget) {
        int emitted = 0;
        for (int i = 0; i < MAX_SPLASH_RINGS; i++) {
            if (!RING_ACTIVE[i]) {
                continue;
            }
            int stage = RING_STAGE[i];
            double radius = 0.28 + stage * 0.30;
            int points = 4;
            int col = RING_COLOR[i];
            DustParticleOptions ringDust = (col >= 0 && col < DROP_RING_DUST.length)
                    ? DROP_RING_DUST[col]
                    : DROP_RING_DUST[0];

            double cx = RING_X[i];
            double cy = RING_Y[i];
            double cz = RING_Z[i];
            float phase = RING_PHASE[i] + stage * 0.45f;

            for (int p = 0; p < points && emitted < budget; p++) {
                double ang = phase + (p * (Math.PI * 2.0)) / points;
                double ox = cx + Math.cos(ang) * radius;
                double oz = cz + Math.sin(ang) * radius;
                level.addParticle(ringDust, ox, cy, oz, Math.cos(ang) * 0.025, 0.018, Math.sin(ang) * 0.025);
                emitted++;
            }

            stage++;
            if (stage >= SPLASH_RING_STAGES) {
                RING_ACTIVE[i] = false;
                activeRingCount = Math.max(0, activeRingCount - 1);
            } else {
                RING_STAGE[i] = (byte) stage;
            }
        }
        return emitted;
    }

    private static void maybePlayGooSplashSound(
            ClientLevel level,
            RandomSource rand,
            double x,
            double y,
            double z,
            long gameTime
    ) {
        if (lastSplashSfxTick != Long.MIN_VALUE
                && gameTime >= lastSplashSfxTick
                && (gameTime - lastSplashSfxTick) < MIN_SPLASH_SFX_INTERVAL) {
            return;
        }
        SoundEvent splash = resolveGooRainSplash();
        if (splash != null) {
            lastSplashSfxTick = gameTime;
            float vol = 0.12f + rand.nextFloat() * 0.09f;
            float pitch = 0.92f + rand.nextFloat() * 0.28f;
            level.playLocalSound(x, y, z, splash, SoundSource.AMBIENT, vol, pitch, false);
        }
    }

    // -------------------------------------------------------------------------
    // Layer 3: Deep-Cavern Subterranean Geode Spores & Volcanic Magma Embers (Y < 50)
    // -------------------------------------------------------------------------

    private static int tickDeepCavernBiomeParticles(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            long gameTime,
            ParticleStatus status,
            int budget
    ) {
        int pbx = Mth.floor(px);
        int pby = Mth.floor(py);
        int pbz = Mth.floor(pz);
        SCRATCH_POS.set(pbx, pby, pbz);
        if (level.isOutsideBuildHeight(SCRATCH_POS) || !level.isLoaded(SCRATCH_POS)) {
            return 0;
        }

        int kind = classifyDeepCavernBiome(level.getBiome(SCRATCH_POS));
        int count = Math.min(budget, computeCavernMoteBudget(kind, py, status, gameTime));
        if (count <= 0) {
            return 0;
        }

        boolean isGeode = (kind == CAVERN_KIND_GEODE_PRIMARY || kind == CAVERN_KIND_GEODE_SECONDARY);
        int emitted = 0;
        int attempts = count * 2;

        for (int a = 0; a < attempts && emitted < count; a++) {
            double mx = px + (rand.nextDouble() - 0.5) * 20.0;
            double my = py + (rand.nextDouble() - 0.35) * 10.0;
            double mz = pz + (rand.nextDouble() - 0.5) * 20.0;
            if (my >= MAX_DEEP_CAVERN_Y) {
                continue;
            }
            SCRATCH_POS.set(Mth.floor(mx), Mth.floor(my), Mth.floor(mz));
            if (level.isOutsideBuildHeight(SCRATCH_POS) || !level.isLoaded(SCRATCH_POS)) {
                continue;
            }
            if (!level.getBlockState(SCRATCH_POS).isAir()) {
                continue;
            }

            if (isGeode) {
                DustParticleOptions spore = rand.nextBoolean() ? GEODE_AMETHYST_MOTE : GEODE_ROSE_MOTE;
                level.addParticle(
                        spore,
                        mx, my, mz,
                        (rand.nextDouble() - 0.5) * 0.014,
                        0.012 + rand.nextDouble() * 0.016,
                        (rand.nextDouble() - 0.5) * 0.014);
                emitted++;
                if (emitted < count && kind == CAVERN_KIND_GEODE_PRIMARY && rand.nextInt(5) == 0) {
                    level.addParticle(ParticleTypes.END_ROD, mx, my + 0.15, mz, 0.0, 0.010, 0.0);
                    emitted++;
                }
            } else {
                DustParticleOptions ember = rand.nextBoolean() ? MAGMA_AMBER_EMBER : MAGMA_CRIMSON_EMBER;
                level.addParticle(
                        ember,
                        mx, my, mz,
                        (rand.nextDouble() - 0.5) * 0.018,
                        0.032 + rand.nextDouble() * 0.028,
                        (rand.nextDouble() - 0.5) * 0.018);
                emitted++;
                if (emitted < count && kind == CAVERN_KIND_MAGMA_PRIMARY && rand.nextInt(4) == 0) {
                    level.addParticle(ParticleTypes.FLAME, mx, my, mz, 0.0, 0.025, 0.0);
                    emitted++;
                }
            }
        }
        return emitted;
    }

    // -------------------------------------------------------------------------
    // Cached Zero-Alloc Sound Resolvers & Ring-Buffer Slot Allocators
    // -------------------------------------------------------------------------

    private static @Nullable SoundEvent resolveShootingStarChime() {
        if (!starChimeResolved) {
            SoundEvent v9 = BuiltInRegistries.SOUND_EVENT.getValue(V9_SHOOTING_STAR_CHIME_ID);
            if (v9 != null) {
                cachedStarChime = v9;
            } else if (ModSoundsV2.DIM_CRYSTAL_CHIME.isBound()) {
                cachedStarChime = ModSoundsV2.DIM_CRYSTAL_CHIME.get();
            }
            starChimeResolved = true;
        }
        return cachedStarChime;
    }

    private static @Nullable SoundEvent resolveGooRainSplash() {
        if (!gooSplashResolved) {
            SoundEvent v9 = BuiltInRegistries.SOUND_EVENT.getValue(V9_GOO_RAIN_SPLASH_ID);
            if (v9 != null) {
                cachedGooSplash = v9;
            } else if (ModSoundsV2.GOO_RAIN_SPLASH.isBound()) {
                cachedGooSplash = ModSoundsV2.GOO_RAIN_SPLASH.get();
            }
            gooSplashResolved = true;
        }
        return cachedGooSplash;
    }

    private static int findFreeStarSlot() {
        for (int offset = 0; offset < MAX_ACTIVE_STARS; offset++) {
            int idx = (nextStarSlot + offset) % MAX_ACTIVE_STARS;
            if (!STAR_ACTIVE[idx]) {
                nextStarSlot = (idx + 1) % MAX_ACTIVE_STARS;
                return idx;
            }
        }
        return -1;
    }

    private static int findFreeDropletSlot() {
        for (int offset = 0; offset < MAX_ACTIVE_DROPLETS; offset++) {
            int idx = (nextDropSlot + offset) % MAX_ACTIVE_DROPLETS;
            if (!DROP_ACTIVE[idx]) {
                nextDropSlot = (idx + 1) % MAX_ACTIVE_DROPLETS;
                return idx;
            }
        }
        return -1;
    }

    private static int findFreeRingSlot() {
        for (int offset = 0; offset < MAX_SPLASH_RINGS; offset++) {
            int idx = (nextRingSlot + offset) % MAX_SPLASH_RINGS;
            if (!RING_ACTIVE[idx]) {
                nextRingSlot = (idx + 1) % MAX_SPLASH_RINGS;
                return idx;
            }
        }
        int overwrite = nextRingSlot;
        nextRingSlot = (nextRingSlot + 1) % MAX_SPLASH_RINGS;
        if (RING_ACTIVE[overwrite]) {
            activeRingCount = Math.max(0, activeRingCount - 1);
            RING_ACTIVE[overwrite] = false;
        }
        return overwrite;
    }
}
