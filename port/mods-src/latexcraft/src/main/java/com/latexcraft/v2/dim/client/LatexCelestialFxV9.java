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
 * <p>Provides two non-overlapping atmospheric layers strictly capped inside a hard
 * {@value #MAX_PARTICLES_PER_TICK} particles/tick budget with <b>zero heap-allocation opcodes</b>
 * ({@code NEW}, {@code NEWARRAY}, {@code ANEWARRAY}, {@code MULTIANEWARRAY}, {@code INVOKEDYNAMIC})
 * anywhere in its tick execution path (nocturnal falling goo-orb rain and ground-impact splash
 * rings are consolidated into the sky-gated {@link com.latexcraft.v2.client.fx.NightGooRainFx} to
 * eliminate duplicate nocturnal rain layers):
 * <ol>
 *   <li><b>Celestial Rose-Violet Shooting Stars (Night):</b> Periodic luminous shooting-star comet
 *       trails streaking high across the starry aurora sky with soft distant chime SFX.</li>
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

    private static final int MIN_STAR_CHIME_INTERVAL = 120;

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    // Cached resolved SoundEvent from ModSoundsV2 (resolved lazily once, zero allocations in hot tick!)
    private static @Nullable SoundEvent cachedStarChime;

    private static int nextStarSlot;
    private static int activeStarCount;

    private static int lastLevelIdentity;
    private static long nextStarSpawnTick = Long.MIN_VALUE;
    private static long lastStarChimeTick = Long.MIN_VALUE;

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
        nextStarSlot = 0;
        activeStarCount = 0;
        lastLevelIdentity = 0;
        nextStarSpawnTick = Long.MIN_VALUE;
        lastStarChimeTick = Long.MIN_VALUE;
    }

    public static int activeStarCount() {
        return activeStarCount;
    }

    /**
     * Retained API compatibility accessor; always {@code 0} because nocturnal falling goo-rain
     * droplets are consolidated into the sky-gated {@link com.latexcraft.v2.client.fx.NightGooRainFx}.
     */
    public static int activeDropletCount() {
        return 0;
    }

    /**
     * Retained API compatibility accessor; always {@code 0} because nocturnal goo-rain splash
     * rings are consolidated into the sky-gated {@link com.latexcraft.v2.client.fx.NightGooRainFx}.
     */
    public static int activeSplashRingCount() {
        return 0;
    }

    /**
     * Advances Celestial Shooting Stars and Deep-Cavern Spore / Ember FX by one client tick inside
     * the strict {@value #MAX_PARTICLES_PER_TICK} particle cap.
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
            if (activeStarCount > 0) {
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

        // Advance any active in-flight shooting stars first
        if (activeStarCount > 0 && remainingBudget > 0) {
            remainingBudget -= stepShootingStars(level, remainingBudget);
        }

        // Layer 1: Nighttime Celestial Shooting Stars (surface/open sky; nocturnal goo rain is
        // consolidated into sky-gated NightGooRainFx)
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
    // Direct Zero-Alloc ModSoundsV2 Resolver & Ring-Buffer Slot Allocator
    // -------------------------------------------------------------------------

    /**
     * Resolves the shooting-star celestial chime directly from {@link ModSoundsV2} holders
     * ({@link ModSoundsV2#V9_SHOOTING_STAR_CHIME} with {@link ModSoundsV2#DIM_CRYSTAL_CHIME}
     * fallback) without probing string IDs in {@code BuiltInRegistries}.
     */
    public static @Nullable SoundEvent resolveShootingStarChime() {
        if (cachedStarChime != null) {
            return cachedStarChime;
        }
        if (ModSoundsV2.V9_SHOOTING_STAR_CHIME.isBound()) {
            cachedStarChime = ModSoundsV2.V9_SHOOTING_STAR_CHIME.get();
        } else if (ModSoundsV2.DIM_CRYSTAL_CHIME.isBound()) {
            cachedStarChime = ModSoundsV2.DIM_CRYSTAL_CHIME.get();
        }
        return cachedStarChime;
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
}
