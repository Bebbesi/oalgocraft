package com.latexcraft.v2.fluid;

import com.latexcraft.block.GooImmunityHelper;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.entity.boss.ModBossLeviathanV2;
import com.latexcraft.v2.entity.cultist.ModMobCultistV2;
import com.latexcraft.v2.entity.drone.ModMobDroneV2;
import com.latexcraft.v2.entity.goo.ModMobGooV2;
import com.latexcraft.v2.mob.v8.mount.AbyssalMantaMountEntity;
import com.latexcraft.v2.mob.v8.mount.ObsidianVelvetSteedEntity;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.InsideBlockEffectApplier;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.LiquidBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FlowingFluid;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.jspecify.annotations.Nullable;

/**
 * Shared MC 26.4 {@link LiquidBlock} for LatexCraft v2.0 placeable fluids
 * ({@code black_liquid_latex_block}, {@code white_liquid_latex_block}, {@code liquid_goo_block}).
 *
 * <p>Handles fall cushioning, debounced splash SFX + droplet particles, automatic glossy goo
 * coating ({@code goo_coated_black} / {@code goo_coated_white}), and {@code liquid_goo}'s heavy
 * sticky drag + mild slowness/hazard against non-goo entities.
 */
public class V2LiquidBlock extends LiquidBlock {
    /** Minimum ticks between splash sound triggers per entity to avoid audio spam. */
    public static final long SPLASH_DEBOUNCE_TICKS = 24L;

    /** Minimum ticks between coating effect refreshes per entity. */
    public static final long COATING_REFRESH_INTERVAL_TICKS = 15L;

    /** Minimum ticks between mild goo hazard damage ticks for non-goo entities. */
    public static final long GOO_HAZARD_INTERVAL_TICKS = 40L;

    /** Mild hazard damage dealt periodically to non-goo mobs wading in {@code liquid_goo}. */
    public static final float GOO_HAZARD_DAMAGE = 1.0f;

    /** Legacy slowness duration constant (disabled in v3 so liquid goo never stacks Slowness II drag). */
    public static final int GOO_SLOWNESS_DURATION_TICKS = 0;

    /** Whether {@link #entityInside} applies cobweb-style {@code makeStuckInBlock} stalling (false in v3). */
    public static final boolean APPLIES_COBWEB_STUCK_DRAG = false;

    private static final int MAX_TRACKED_ENTITIES = 512;
    private static final long PRUNE_INTERVAL_TICKS = 200L;
    private static final long ENTRY_EXPIRY_TICKS = 600L;

    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);
    private static final AtomicLong LAST_PRUNE_TICK = new AtomicLong(Long.MIN_VALUE);

    /** Entity paths belonging to LatexCraft v2 goo/latex natives immune to goo hazard/slowness. */
    private static final Set<String> GOO_IMMUNE_ENTITY_PATHS = Set.of(
            ModIdsV2.GOO_SLIME_STALKER,
            ModIdsV2.LATEX_DRONE,
            ModIdsV2.LATEX_CULTIST,
            ModIdsV2.LATEX_LEVIATHAN
    );

    private static final ConcurrentHashMap<UUID, Long> LAST_SPLASH_TICK = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<UUID, Long> LAST_COAT_TICK = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<UUID, Long> LAST_HAZARD_TICK = new ConcurrentHashMap<>();

    /** Lazy holder isolating MC particle-option construction from pure-Java unit tests. */
    private static final class SplashParticles {
        static final DustParticleOptions BLACK_LATEX =
                new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 0.95f);
        static final DustParticleOptions WHITE_LATEX =
                new DustParticleOptions(LatexV2Contracts.COLOR_WHITE_LATEX_RGB, 0.95f);
        static final DustParticleOptions LIQUID_GOO =
                new DustParticleOptions(LatexV2Contracts.COLOR_LIQUID_GOO_RGB, 0.95f);

        static DustParticleOptions forKind(FluidKind kind) {
            return switch (kind) {
                case WHITE_LATEX -> WHITE_LATEX;
                case LIQUID_GOO -> LIQUID_GOO;
                case BLACK_LATEX -> BLACK_LATEX;
            };
        }
    }

    /** Idempotently registers server lifecycle cleanup listeners for per-entity debounce maps. */
    public static void registerEvents(IEventBus gameEventBus) {
        if (gameEventBus == null || !EVENTS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(V2LiquidBlock::onEntityLeaveLevel);
        gameEventBus.addListener(V2LiquidBlock::onServerStopped);
    }

    private static void onEntityLeaveLevel(EntityLeaveLevelEvent event) {
        if (!event.getLevel().isClientSide()) {
            UUID uuid = event.getEntity().getUUID();
            LAST_SPLASH_TICK.remove(uuid);
            LAST_COAT_TICK.remove(uuid);
            LAST_HAZARD_TICK.remove(uuid);
        }
    }

    private static void onServerStopped(ServerStoppedEvent event) {
        clearTrackingState();
    }

    /** Clears all debounce tracking maps and resets the prune throttle timestamp. */
    public static void clearTrackingState() {
        LAST_SPLASH_TICK.clear();
        LAST_COAT_TICK.clear();
        LAST_HAZARD_TICK.clear();
        LAST_PRUNE_TICK.set(Long.MIN_VALUE);
    }

    /** Behavior profile for each v2 liquid block. */
    public enum FluidKind {
        BLACK_LATEX(
                ModIdsV2.GOO_COATED_BLACK,
                LatexV2Contracts.COLOR_BLACK_LATEX_RGB,
                new Vec3(0.94, 0.96, 0.94),
                false
        ),
        WHITE_LATEX(
                ModIdsV2.GOO_COATED_WHITE,
                LatexV2Contracts.COLOR_WHITE_LATEX_RGB,
                new Vec3(0.93, 0.96, 0.93),
                false
        ),
        LIQUID_GOO(
                ModIdsV2.GOO_COATED_BLACK,
                LatexV2Contracts.COLOR_LIQUID_GOO_RGB,
                new Vec3(0.86, 0.92, 0.86),
                true
        );

        private final String coatingEffectId;
        private final int particleRgb;
        private final Vec3 stuckSpeedMultiplier;
        private final boolean heavyGooTrap;

        FluidKind(
                String coatingEffectId,
                int particleRgb,
                Vec3 stuckSpeedMultiplier,
                boolean heavyGooTrap
        ) {
            this.coatingEffectId = coatingEffectId;
            this.particleRgb = particleRgb;
            this.stuckSpeedMultiplier = stuckSpeedMultiplier;
            this.heavyGooTrap = heavyGooTrap;
        }

        public String coatingEffectId() {
            return coatingEffectId;
        }

        public int particleRgb() {
            return particleRgb;
        }

        public Vec3 stuckSpeedMultiplier() {
            return stuckSpeedMultiplier;
        }

        public boolean isHeavyGooTrap() {
            return heavyGooTrap;
        }
    }

    private final FluidKind fluidKind;

    public V2LiquidBlock(FlowingFluid fluid, FluidKind fluidKind, BlockBehaviour.Properties properties) {
        super(fluid, properties);
        this.fluidKind = fluidKind;
    }

    public FluidKind getFluidKind() {
        return fluidKind;
    }

    @Override
    protected void entityInside(
            BlockState state,
            Level level,
            BlockPos pos,
            Entity entity,
            InsideBlockEffectApplier effectApplier,
            boolean isPrecise
    ) {
        super.entityInside(state, level, pos, entity, effectApplier, isPrecise);
        entity.resetFallDistance();

        boolean gooImmune = isGooImmuneEntity(entity);
        // v3 fluidity overhaul: never invoke makeStuckInBlock (which zeroes deltaMovement like cobwebs);
        // BaseFlowingFluid#move handles responsive ~73-82% fluid drag smoothly instead.

        if (level.isClientSide() || !(entity instanceof LivingEntity living) || !living.isAlive()) {
            return;
        }

        ServerLevel serverLevel = (ServerLevel) level;
        long gameTime = serverLevel.getGameTime();
        UUID uuid = living.getUUID();
        pruneMapsIfNeeded(gameTime);

        // 1. Debounced splash SFX + droplet burst
        Long lastSplash = LAST_SPLASH_TICK.get(uuid);
        if (shouldTriggerDebounced(lastSplash, gameTime, SPLASH_DEBOUNCE_TICKS)) {
            LAST_SPLASH_TICK.put(uuid, gameTime);
            playSplashSound(serverLevel, living);
            spawnSplashDroplets(serverLevel, living);
        }

        // 2. Apply/refresh glossy coating MobEffect (goo_coated_black or goo_coated_white)
        Long lastCoat = LAST_COAT_TICK.get(uuid);
        if (shouldTriggerDebounced(lastCoat, gameTime, COATING_REFRESH_INTERVAL_TICKS)) {
            LAST_COAT_TICK.put(uuid, gameTime);
            applyCoatingEffect(living, fluidKind);
        }

        // 3. Liquid Goo mild periodic hazard for non-immune entities (no Slowness II drag lock!)
        if (fluidKind.isHeavyGooTrap() && !gooImmune) {
            boolean isCreativeOrSpectator = living instanceof Player player
                    && (player.isCreative() || player.isSpectator());
            if (!isCreativeOrSpectator) {
                Long lastHazard = LAST_HAZARD_TICK.get(uuid);
                if (shouldTriggerDebounced(lastHazard, gameTime, GOO_HAZARD_INTERVAL_TICKS)) {
                    LAST_HAZARD_TICK.put(uuid, gameTime);
                    living.hurtServer(serverLevel, serverLevel.damageSources().magic(), GOO_HAZARD_DAMAGE);
                }
            }
        }
    }

    private void playSplashSound(ServerLevel level, LivingEntity entity) {
        DeferredHolder<SoundEvent, SoundEvent> holder = fluidKind == FluidKind.WHITE_LATEX
                ? ModSoundsV2.TANK_SPLASH_WHITE
                : ModSoundsV2.TANK_SPLASH_BLACK;
        if (!holder.isBound()) {
            return;
        }
        // Skip idle/motionless non-player mobs standing in a latex pool and cap 8x8x8 spatial splash rate
        if (!(entity instanceof Player)) {
            Vec3 motion = entity.getDeltaMovement();
            if (motion.horizontalDistanceSqr() < 0.0004 && Math.abs(motion.y) < 0.04) {
                return;
            }
        }
        if (!LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                level,
                entity.blockPosition(),
                3,
                LatexSoundThrottle.CHANNEL_FLUID_SPLASH,
                LatexSoundThrottle.FLUID_SPLASH_SPATIAL_COOLDOWN_TICKS)) {
            return;
        }
        float pitch = fluidKind == FluidKind.LIQUID_GOO
                ? 0.72f + level.getRandom().nextFloat() * 0.14f
                : 0.90f + level.getRandom().nextFloat() * 0.20f;
        level.playSound(
                null,
                entity.getX(),
                entity.getY(),
                entity.getZ(),
                holder.get(),
                SoundSource.BLOCKS,
                0.42f,
                pitch
        );
    }

    private void spawnSplashDroplets(ServerLevel level, LivingEntity entity) {
        level.sendParticles(
                SplashParticles.forKind(fluidKind),
                entity.getX(),
                entity.getY() + 0.35,
                entity.getZ(),
                8,
                0.28,
                0.18,
                0.28,
                0.04
        );
    }

    private static void applyCoatingEffect(LivingEntity entity, FluidKind kind) {
        DeferredHolder<MobEffect, ? extends MobEffect> effectHolder =
                kind == FluidKind.WHITE_LATEX ? ModEffectsV2.GOO_COATED_WHITE : ModEffectsV2.GOO_COATED_BLACK;
        DeferredHolder<MobEffect, ? extends MobEffect> oppositeHolder =
                kind == FluidKind.WHITE_LATEX ? ModEffectsV2.GOO_COATED_BLACK : ModEffectsV2.GOO_COATED_WHITE;
        if (oppositeHolder.isBound() && entity.hasEffect(oppositeHolder)) {
            entity.removeEffect(oppositeHolder);
        }
        if (!effectHolder.isBound()) {
            return;
        }
        Holder<MobEffect> holder = effectHolder;
        MobEffectInstance existing = entity.getEffect(holder);
        if (existing == null || existing.getDuration() < LatexV2Contracts.GOO_COATED_DURATION_TICKS - 40) {
            entity.addEffect(new MobEffectInstance(
                    holder,
                    LatexV2Contracts.GOO_COATED_DURATION_TICKS,
                    0,
                    false,
                    true,
                    true
            ));
        }
    }

    static boolean isGooImmuneEntity(Entity entity) {
        if (entity instanceof Player player) {
            Entity vehicle = player.getVehicle();
            if (vehicle instanceof AbyssalMantaMountEntity
                    || vehicle instanceof ObsidianVelvetSteedEntity) {
                return true;
            }
        }
        if (GooImmunityHelper.hasGooImmunity(entity)) {
            return true;
        }
        EntityType<?> type = entity.getType();
        if ((ModMobGooV2.GOO_SLIME_STALKER.isBound() && type == ModMobGooV2.GOO_SLIME_STALKER.get())
                || (ModMobDroneV2.LATEX_DRONE.isBound() && type == ModMobDroneV2.LATEX_DRONE.get())
                || (ModMobCultistV2.LATEX_CULTIST.isBound() && type == ModMobCultistV2.LATEX_CULTIST.get())
                || (ModBossLeviathanV2.LATEX_LEVIATHAN.isBound() && type == ModBossLeviathanV2.LATEX_LEVIATHAN.get())) {
            return true;
        }
        Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(type);
        if (key != null && ModIdsV2.MOD_ID.equals(key.getNamespace())) {
            return entity instanceof LivingEntity || isGooImmuneEntityPath(key.getPath());
        }
        return false;
    }

    private static void pruneMapsIfNeeded(long currentTick) {
        if (LAST_SPLASH_TICK.size() <= MAX_TRACKED_ENTITIES
                && LAST_COAT_TICK.size() <= MAX_TRACKED_ENTITIES
                && LAST_HAZARD_TICK.size() <= MAX_TRACKED_ENTITIES) {
            return;
        }
        long lastPrune = LAST_PRUNE_TICK.get();
        if (!shouldRunPrune(lastPrune, currentTick, PRUNE_INTERVAL_TICKS)) {
            return;
        }
        if (!LAST_PRUNE_TICK.compareAndSet(lastPrune, currentTick)) {
            return;
        }
        pruneExpired(LAST_SPLASH_TICK, currentTick);
        pruneExpired(LAST_COAT_TICK, currentTick);
        pruneExpired(LAST_HAZARD_TICK, currentTick);
    }

    private static void pruneExpired(ConcurrentHashMap<UUID, Long> map, long currentTick) {
        map.entrySet().removeIf(e -> isEntryExpired(e.getValue(), currentTick, ENTRY_EXPIRY_TICKS));
        if (map.size() > MAX_TRACKED_ENTITIES * 4) {
            map.clear();
        }
    }

    /** Returns {@code true} when throttled map pruning should run. */
    public static boolean shouldRunPrune(long lastPruneTick, long currentTick, long intervalTicks) {
        if (lastPruneTick == Long.MIN_VALUE || currentTick < lastPruneTick) {
            return true;
        }
        return (currentTick - lastPruneTick) >= Math.max(1L, intervalTicks);
    }

    /** Returns {@code true} when a tracked tick entry is stale or ahead of a rewound clock. */
    public static boolean isEntryExpired(long recordedTick, long currentTick, long maxAgeTicks) {
        return currentTick < recordedTick || (currentTick - recordedTick) > Math.max(1L, maxAgeTicks);
    }

    // -------------------------------------------------------------------------
    // Pure-Java unit-testable helpers
    // -------------------------------------------------------------------------

    /** Returns {@code true} if an event debounced by {@code debounceTicks} is allowed to fire. */
    public static boolean shouldTriggerDebounced(@Nullable Long lastTick, long currentTick, long debounceTicks) {
        if (lastTick == null) {
            return true;
        }
        long safeDebounce = Math.max(1L, debounceTicks);
        return currentTick < lastTick || (currentTick - lastTick) >= safeDebounce;
    }

    /** Returns {@code true} if the given {@code latexcraft} entity path is a native goo/latex mob. */
    public static boolean isGooImmuneEntityPath(@Nullable String entityPath) {
        return entityPath != null && GOO_IMMUNE_ENTITY_PATHS.contains(entityPath);
    }

    /** Pure-Java horizontal viscous velocity damping. */
    public static double computeViscousHorizontal(double velocity, double horizontalDamping) {
        return Double.isFinite(velocity) ? velocity * horizontalDamping : 0.0;
    }

    /** Pure-Java vertical viscous velocity + buoyancy solver. */
    public static double computeViscousVertical(
            double vy,
            double gravity,
            double verticalDamping,
            double buoyancyAccel,
            double swimUpAccel,
            boolean jumping,
            boolean sneaking
    ) {
        double safeVy = Double.isFinite(vy) ? vy : 0.0;
        double safeGravity = Double.isFinite(gravity) ? Math.max(0.0, gravity) : 0.08;
        double nextVy = safeVy * verticalDamping;
        if (jumping) {
            nextVy += swimUpAccel;
        } else if (sneaking) {
            nextVy -= safeGravity * 0.45;
        } else {
            nextVy += buoyancyAccel - (safeGravity * 0.25);
        }
        return Math.max(-0.18, Math.min(0.22, nextVy));
    }
}
