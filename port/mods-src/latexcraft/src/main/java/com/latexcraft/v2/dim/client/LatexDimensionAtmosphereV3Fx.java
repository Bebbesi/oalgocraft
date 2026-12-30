package com.latexcraft.v2.dim.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.fx.NightGooRainFx;
import java.util.IdentityHashMap;
import java.util.Map;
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
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.block.state.BlockState;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.jetbrains.annotations.Nullable;

/**
 * Zero-GC v1.0.61 client-only atmospheric VFX engine for {@code latexcraft:latex_dimension}.
 *
 * <p>Hook instruction for {@code LatexV2ClientSetup.initClient(IEventBus)} (strictly behind
 * {@code Dist.CLIENT}):
 * <pre>{@code
 * LatexDimensionAtmosphereV3Fx.register();
 * }</pre>
 *
 * <p>Provides four distinct atmospheric layers strictly capped inside a hard
 * {@value #MAX_PARTICLES_PER_TICK} particles/tick budget with zero per-tick heap allocations:
 * <ol>
 *   <li>Rising bioluminescent plankton &amp; bubbles over {@code latex_basin} and
 *       {@code pearlescent_latex_marsh} fluid pools.</li>
 *   <li>Theme-calibrated ambient aura motes around nearby Mega-Dungeon Bosses
 *       ({@code abyssal_tentacle_sovereign}, {@code cavern_brood_mother},
 *       {@code chrome_architect_warden}, {@code crimson_seraph_hydra}).</li>
 *   <li>Warm sunlit golden-amber pollen drift across {@code amethyst_crystal_savanna}.</li>
 *   <li>Enhanced nighttime goo-rain splash ripple sparks where falling goo strikes surfaces.</li>
 * </ol>
 */
public final class LatexDimensionAtmosphereV3Fx {

    /** Hard ceiling on total client particles emitted per tick across all 4 FX layers combined. */
    public static final int MAX_PARTICLES_PER_TICK = 16;

    /** Maximum horizontal radius (blocks) to detect nearby Mega-Dungeon Bosses for aura motes. */
    public static final double BOSS_AURA_RANGE = 36.0;
    private static final double BOSS_AURA_RANGE_SQ = BOSS_AURA_RANGE * BOSS_AURA_RANGE;

    /** Bounded primitive SoA capacity for simultaneously tracked nearby bosses (zero heap alloc). */
    public static final int MAX_TRACKED_BOSSES = 4;

    /** Interned dimension key for {@code latexcraft:latex_dimension}. */
    public static final ResourceKey<Level> LATEX_DIMENSION_KEY =
            ResourceKey.create(Registries.DIMENSION, ModIdsV2.id(ModIdsV2.LATEX_DIMENSION));

    /** Interned target biome keys for surface biome-specific atmospheric layers. */
    public static final ResourceKey<Biome> LATEX_BASIN_KEY =
            ResourceKey.create(Registries.BIOME, ModIdsV2.id("latex_basin"));
    public static final ResourceKey<Biome> PEARLESCENT_MARSH_KEY =
            ResourceKey.create(Registries.BIOME, ModIdsV2.id("pearlescent_latex_marsh"));
    public static final ResourceKey<Biome> AMETHYST_SAVANNA_KEY =
            ResourceKey.create(Registries.BIOME, ModIdsV2.id("amethyst_crystal_savanna"));

    /** Interned entity IDs for the 4 Track-E/F Mega-Dungeon Bosses. */
    public static final Identifier BOSS_SOVEREIGN_ID =
            Identifier.fromNamespaceAndPath("latexcraft", "abyssal_tentacle_sovereign");
    public static final Identifier BOSS_BROODMOTHER_ID =
            Identifier.fromNamespaceAndPath("latexcraft", "cavern_brood_mother");
    public static final Identifier BOSS_WARDEN_ID =
            Identifier.fromNamespaceAndPath("latexcraft", "chrome_architect_warden");
    public static final Identifier BOSS_HYDRA_ID =
            Identifier.fromNamespaceAndPath("latexcraft", "crimson_seraph_hydra");

    public static final int BOSS_KIND_NONE = -1;
    public static final int BOSS_KIND_SOVEREIGN = 0;
    public static final int BOSS_KIND_BROODMOTHER = 1;
    public static final int BOSS_KIND_WARDEN = 2;
    public static final int BOSS_KIND_HYDRA = 3;

    // Pre-allocated static DustParticleOptions (ZERO per-tick allocations!)
    private static final DustParticleOptions PLANKTON_CYAN = new DustParticleOptions(0x46F4FF, 0.72f);
    private static final DustParticleOptions PLANKTON_PEARL = new DustParticleOptions(0xF0D8FF, 0.68f);
    private static final DustParticleOptions POLLEN_GOLD = new DustParticleOptions(0xFFD66B, 0.64f);
    private static final DustParticleOptions POLLEN_AMETHYST = new DustParticleOptions(0xD89CFF, 0.58f);
    private static final DustParticleOptions RAIN_RIPPLE_ROSE = new DustParticleOptions(0xF86EC8, 0.76f);
    private static final DustParticleOptions RAIN_RIPPLE_CYAN = new DustParticleOptions(0x4CEEFF, 0.66f);

    private static final DustParticleOptions[] BOSS_AURA_PARTICLES = {
            new DustParticleOptions(0x9A3CF4, 0.96f), // 0: Abyssal Tentacle Sovereign (royal violet)
            new DustParticleOptions(0xE862C8, 0.92f), // 1: Cavern Brood Mother (amethyst rose)
            new DustParticleOptions(0x3AF2FF, 0.94f), // 2: Chrome Architect Warden (electric cyan)
            new DustParticleOptions(0xFF4C68, 0.98f)  // 3: Crimson Seraph Hydra (crimson-gold)
    };

    // Single reusable MutableBlockPos scratch cursor (ZERO per-tick BlockPos allocations!)
    private static final BlockPos.MutableBlockPos SCRATCH_POS = new BlockPos.MutableBlockPos();

    // Flat primitive SoA boss cache (refreshed every 4 ticks, ZERO stored Entity/Level refs!)
    private static final double[] BOSS_X = new double[MAX_TRACKED_BOSSES];
    private static final double[] BOSS_Y = new double[MAX_TRACKED_BOSSES];
    private static final double[] BOSS_Z = new double[MAX_TRACKED_BOSSES];
    private static final byte[] BOSS_KIND = new byte[MAX_TRACKED_BOSSES];
    // Client-thread O(1) cache mapping EntityType<?> -> BOSS_KIND_* (avoids registry lookup per entity)
    private static final Map<EntityType<?>, Integer> ENTITY_TYPE_BOSS_KIND_CACHE = new IdentityHashMap<>(64);

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private static int cachedBossCount;
    private static long lastBossScanTick = Long.MIN_VALUE;
    private static int lastLevelIdentity;

    private LatexDimensionAtmosphereV3Fx() {}

    /**
     * Idempotently attaches the {@link ClientTickEvent.Post} listener on {@link NeoForge#EVENT_BUS}.
     * Call strictly on {@code Dist.CLIENT}.
     */
    public static void register() {
        if (REGISTERED.compareAndSet(false, true)) {
            NeoForge.EVENT_BUS.addListener(LatexDimensionAtmosphereV3Fx::onClientTick);
        }
    }

    /** Returns {@code true} once {@link #register()} has registered the client tick listener. */
    public static boolean isRegistered() {
        return REGISTERED.get();
    }

    /** NeoForge game-bus {@link ClientTickEvent.Post} entry point. */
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

    /** Clears cached boss coordinates and world identity (world unload / disconnect hygiene). */
    public static void reset() {
        cachedBossCount = 0;
        lastBossScanTick = Long.MIN_VALUE;
        lastLevelIdentity = 0;
        for (int i = 0; i < MAX_TRACKED_BOSSES; i++) {
            BOSS_KIND[i] = BOSS_KIND_NONE;
        }
    }

    /**
     * Advances all 4 v1.0.61 Latex Dimension atmospheric FX layers within the hard
     * {@value #MAX_PARTICLES_PER_TICK} particles/tick budget.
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
            if (cachedBossCount > 0) {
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

        // Refresh cached nearby boss coordinates every 4 ticks via zero-alloc entitiesForRendering()
        if (lastBossScanTick == Long.MIN_VALUE || gameTime < lastBossScanTick || (gameTime - lastBossScanTick) >= 4L) {
            refreshNearbyBossCache(level, px, py, pz);
            lastBossScanTick = gameTime;
        }

        // Layer 1: Subtle atmospheric aura motes near our 4 Mega-Dungeon Bosses (up to 4 particles/tick)
        if (cachedBossCount > 0 && remainingBudget > 0) {
            int bossAlloc = Math.min(remainingBudget, bossMoteBudget(cachedBossCount, effectiveStatus, gameTime));
            remainingBudget -= emitBossAuraMotes(level, rand, bossAlloc);
        }

        // Determine current surface biome at player position using single SCRATCH_POS cursor
        int pbx = Mth.floor(px);
        int pby = Mth.floor(py);
        int pbz = Mth.floor(pz);
        SCRATCH_POS.set(pbx, pby, pbz);
        if (level.isOutsideBuildHeight(SCRATCH_POS) || !level.isLoaded(SCRATCH_POS)) {
            return;
        }
        Holder<Biome> biomeHolder = level.getBiome(SCRATCH_POS);

        // Layer 2: Rising bioluminescent plankton & bubbles over latex_basin & pearlescent_latex_marsh
        if (remainingBudget > 0 && (biomeHolder.is(LATEX_BASIN_KEY) || biomeHolder.is(PEARLESCENT_MARSH_KEY))) {
            int planktonAlloc = Math.min(remainingBudget, aquaticPlanktonBudget(effectiveStatus, gameTime));
            remainingBudget -= emitAquaticPlanktonAndBubbles(
                    level, rand, px, py, pz, biomeHolder.is(PEARLESCENT_MARSH_KEY), planktonAlloc);
        }

        // Layer 3: Warm golden pollen drift in amethyst_crystal_savanna
        if (remainingBudget > 0 && biomeHolder.is(AMETHYST_SAVANNA_KEY) && py >= 52.0) {
            int pollenAlloc = Math.min(remainingBudget, savannaPollenBudget(effectiveStatus, gameTime));
            remainingBudget -= emitSavannaGoldenPollen(level, rand, px, py, pz, pollenAlloc);
        }

        // Layer 4: Enhanced nighttime goo-rain splash ripple sparks
        float nightRain = NightGooRainFx.twilightRainIntensity(level.getDefaultClockTime());
        if (remainingBudget > 0 && nightRain > 0.05f && py >= 50.0) {
            int sparkAlloc = Math.min(remainingBudget, nightRainRippleBudget(nightRain, effectiveStatus, gameTime));
            emitNightRainSplashSparks(level, rand, px, py, pz, sparkAlloc);
        }
    }

    // -------------------------------------------------------------------------
    // Zero-Alloc FX Emitters (Strictly Bounded by Caller-Supplied Budget)
    // -------------------------------------------------------------------------

    private static void refreshNearbyBossCache(ClientLevel level, double px, double py, double pz) {
        int found = 0;
        for (Entity entity : level.entitiesForRendering()) {
            if (found >= MAX_TRACKED_BOSSES) {
                break;
            }
            if (!(entity instanceof LivingEntity) || !entity.isAlive()) {
                continue;
            }
            double dx = entity.getX() - px;
            double dy = entity.getY() - py;
            double dz = entity.getZ() - pz;
            if (dx * dx + dy * dy + dz * dz > BOSS_AURA_RANGE_SQ) {
                continue;
            }
            EntityType<?> entityType = entity.getType();
            Integer cachedKind = ENTITY_TYPE_BOSS_KIND_CACHE.get(entityType);
            int kind;
            if (cachedKind != null) {
                kind = cachedKind;
            } else {
                kind = classifyBossEntityId(BuiltInRegistries.ENTITY_TYPE.getKey(entityType));
                ENTITY_TYPE_BOSS_KIND_CACHE.put(entityType, kind);
            }
            if (kind != BOSS_KIND_NONE) {
                BOSS_X[found] = entity.getX();
                BOSS_Y[found] = entity.getY() + entity.getBbHeight() * 0.55;
                BOSS_Z[found] = entity.getZ();
                BOSS_KIND[found] = (byte) kind;
                found++;
            }
        }
        cachedBossCount = found;
    }

    private static int emitBossAuraMotes(ClientLevel level, RandomSource rand, int budget) {
        int emitted = 0;
        for (int i = 0; i < budget && cachedBossCount > 0; i++) {
            int slot = i % cachedBossCount;
            int kind = BOSS_KIND[slot];
            if (kind < 0 || kind >= BOSS_AURA_PARTICLES.length) {
                continue;
            }
            double theta = rand.nextDouble() * (Math.PI * 2.0);
            double rad = 1.6 + rand.nextDouble() * 3.8;
            double mx = BOSS_X[slot] + Math.cos(theta) * rad;
            double my = BOSS_Y[slot] + (rand.nextDouble() - 0.35) * 2.8;
            double mz = BOSS_Z[slot] + Math.sin(theta) * rad;
            level.addParticle(BOSS_AURA_PARTICLES[kind], mx, my, mz, 0.0, 0.032, 0.0);
            emitted++;
            if (kind == BOSS_KIND_WARDEN && emitted < budget && rand.nextInt(3) == 0) {
                level.addParticle(ParticleTypes.ELECTRIC_SPARK, mx, my, mz, 0.0, 0.04, 0.0);
                emitted++;
            }
        }
        return emitted;
    }

    private static int emitAquaticPlanktonAndBubbles(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            boolean pearlescentMarsh,
            int budget
    ) {
        int emitted = 0;
        int attempts = budget * 2;
        int minY = level.getMinY();
        int maxY = level.getMaxY() - 1;
        for (int a = 0; a < attempts && emitted < budget; a++) {
            double ox = px + (rand.nextDouble() - 0.5) * 22.0;
            double oz = pz + (rand.nextDouble() - 0.5) * 22.0;
            int bx = Mth.floor(ox);
            int bz = Mth.floor(oz);
            int baseY = Mth.floor(py);

            // Probe small vertical window around player for open liquid surface (zero BlockPos alloc)
            for (int dy = 2; dy >= -6; dy--) {
                int y = baseY + dy;
                if (y < minY || y >= maxY) {
                    continue;
                }
                SCRATCH_POS.set(bx, y, bz);
                if (!level.isLoaded(SCRATCH_POS)) {
                    break;
                }
                BlockState state = level.getBlockState(SCRATCH_POS);
                if (!state.getFluidState().isEmpty()) {
                    SCRATCH_POS.set(bx, y + 1, bz);
                    if (level.isLoaded(SCRATCH_POS) && level.getBlockState(SCRATCH_POS).isAir()) {
                        double sy = y + 1.06 + rand.nextDouble() * 0.45;
                        DustParticleOptions dust = (pearlescentMarsh && rand.nextBoolean())
                                ? PLANKTON_PEARL
                                : PLANKTON_CYAN;
                        level.addParticle(dust, ox, sy, oz, 0.0, 0.028 + rand.nextDouble() * 0.025, 0.0);
                        emitted++;
                        if (emitted < budget && rand.nextInt(3) == 0) {
                            level.addParticle(ParticleTypes.BUBBLE_POP, ox, y + 1.02, oz, 0.0, 0.035, 0.0);
                            emitted++;
                        }
                    }
                    break;
                }
            }
        }
        return emitted;
    }

    private static int emitSavannaGoldenPollen(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            int budget
    ) {
        int emitted = 0;
        int minY = level.getMinY();
        int maxY = level.getMaxY();
        for (int i = 0; i < budget; i++) {
            double ox = px + (rand.nextDouble() - 0.5) * 20.0;
            double oy = py + 0.5 + rand.nextDouble() * 6.5;
            double oz = pz + (rand.nextDouble() - 0.5) * 20.0;
            int by = Mth.floor(oy);
            if (by < minY || by >= maxY) {
                continue;
            }
            SCRATCH_POS.set(Mth.floor(ox), by, Mth.floor(oz));
            if (!level.isLoaded(SCRATCH_POS) || !level.getBlockState(SCRATCH_POS).isAir()) {
                continue;
            }
            DustParticleOptions pollen = rand.nextInt(4) == 0 ? POLLEN_AMETHYST : POLLEN_GOLD;
            // Gentle sunlit breeze drift
            level.addParticle(pollen, ox, oy, oz, 0.038, -0.006 + rand.nextDouble() * 0.012, 0.022);
            emitted++;
        }
        return emitted;
    }

    private static int emitNightRainSplashSparks(
            ClientLevel level,
            RandomSource rand,
            double px,
            double py,
            double pz,
            int budget
    ) {
        int emitted = 0;
        int attempts = budget + 2;
        int minY = level.getMinY();
        int maxY = level.getMaxY() - 1;
        for (int a = 0; a < attempts && emitted < budget; a++) {
            double ox = px + (rand.nextDouble() - 0.5) * 20.0;
            double oz = pz + (rand.nextDouble() - 0.5) * 20.0;
            int bx = Mth.floor(ox);
            int bz = Mth.floor(oz);
            int startY = Mth.floor(py + 3.0);

            for (int dy = 0; dy < 9; dy++) {
                int y = startY - dy;
                if (y < minY || y >= maxY) {
                    continue;
                }
                SCRATCH_POS.set(bx, y, bz);
                if (!level.isLoaded(SCRATCH_POS)) {
                    break;
                }
                BlockState state = level.getBlockState(SCRATCH_POS);
                if (!state.isAir() || !state.getFluidState().isEmpty()) {
                    SCRATCH_POS.set(bx, y + 1, bz);
                    if (level.isLoaded(SCRATCH_POS)
                            && level.getBlockState(SCRATCH_POS).isAir()
                            && level.canSeeSky(SCRATCH_POS)) {
                        double sy = y + 1.04;
                        DustParticleOptions spark = rand.nextBoolean() ? RAIN_RIPPLE_ROSE : RAIN_RIPPLE_CYAN;
                        double ang = rand.nextDouble() * (Math.PI * 2.0);
                        double r = 0.28;
                        level.addParticle(spark, ox + Math.cos(ang) * r, sy, oz + Math.sin(ang) * r,
                                Math.cos(ang) * 0.04, 0.035, Math.sin(ang) * 0.04);
                        emitted++;
                        if (emitted < budget) {
                            level.addParticle(ParticleTypes.SPLASH, ox, sy, oz, 0.0, 0.06, 0.0);
                            emitted++;
                        }
                    }
                    break;
                }
            }
        }
        return emitted;
    }

    // -------------------------------------------------------------------------
    // Pure-Java Budget & Classification Helpers (Unit-Tested Without MC World)
    // -------------------------------------------------------------------------

    /** Hard per-tick particle ceiling for a given {@link ParticleStatus} (always {@code <= 16}). */
    public static int budgetForStatus(@Nullable ParticleStatus status) {
        if (status == ParticleStatus.MINIMAL) {
            return 3;
        }
        if (status == ParticleStatus.DECREASED) {
            return 8;
        }
        return MAX_PARTICLES_PER_TICK;
    }

    /** Classifies an entity registry ID into one of the 4 Mega-Dungeon Boss aura palettes. */
    public static int classifyBossEntityId(@Nullable Identifier entityId) {
        if (entityId == null) {
            return BOSS_KIND_NONE;
        }
        if (BOSS_SOVEREIGN_ID.equals(entityId)) {
            return BOSS_KIND_SOVEREIGN;
        }
        if (BOSS_BROODMOTHER_ID.equals(entityId)) {
            return BOSS_KIND_BROODMOTHER;
        }
        if (BOSS_WARDEN_ID.equals(entityId)) {
            return BOSS_KIND_WARDEN;
        }
        if (BOSS_HYDRA_ID.equals(entityId)) {
            return BOSS_KIND_HYDRA;
        }
        return BOSS_KIND_NONE;
    }

    /** Per-tick boss aura mote allocation ({@code 0..4}). */
    public static int bossMoteBudget(int bossCount, ParticleStatus status, long gameTime) {
        if (bossCount <= 0) {
            return 0;
        }
        if (status == ParticleStatus.MINIMAL) {
            return (gameTime & 3L) == 0L ? 1 : 0;
        }
        if (status == ParticleStatus.DECREASED) {
            return (gameTime & 1L) == 0L ? Math.min(2, bossCount) : 0;
        }
        return Math.min(4, bossCount * 2);
    }

    /** Per-tick aquatic bioluminescent plankton/bubble allocation ({@code 0..4}). */
    public static int aquaticPlanktonBudget(ParticleStatus status, long gameTime) {
        if (status == ParticleStatus.MINIMAL) {
            return (gameTime & 3L) == 0L ? 1 : 0;
        }
        if (status == ParticleStatus.DECREASED) {
            return (gameTime & 1L) == 0L ? 2 : 0;
        }
        return 4;
    }

    /** Per-tick savanna golden pollen allocation ({@code 0..4}). */
    public static int savannaPollenBudget(ParticleStatus status, long gameTime) {
        if (status == ParticleStatus.MINIMAL) {
            return (gameTime & 3L) == 0L ? 1 : 0;
        }
        if (status == ParticleStatus.DECREASED) {
            return (gameTime & 1L) == 0L ? 2 : 0;
        }
        return 4;
    }

    /** Per-tick enhanced night goo-rain splash ripple spark allocation ({@code 0..4}). */
    public static int nightRainRippleBudget(float nightIntensity, ParticleStatus status, long gameTime) {
        if (!Float.isFinite(nightIntensity) || nightIntensity <= 0.05f) {
            return 0;
        }
        if (status == ParticleStatus.MINIMAL) {
            return (gameTime & 3L) == 0L ? 1 : 0;
        }
        if (status == ParticleStatus.DECREASED) {
            return (gameTime & 1L) == 0L ? 2 : 0;
        }
        return nightIntensity >= 0.65f ? 4 : 2;
    }
}
