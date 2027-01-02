package com.latexcraft.v3.fluid;

import com.latexcraft.item.armor.WearableHelper;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.relic.SovereignAbyssalArmorItem;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.InsideBlockEffectApplier;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.LiquidBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FlowingFluid;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * In-world liquid block for Molten Black Latex Lava ({@code latexcraft:molten_latex_block}).
 *
 * <p>Deals debounced vulcanizing molten-latex damage &amp; ignition (substantially mitigated by
 * Rubber-Steel Armor and Latex Sovereign Abyssal Armor, and negated by Fire Resistance or fire
 * immunity), scorches non-fireproof dropped items while preserving fireproof gear/buckets,
 * applies glossy vulcanized black coating, and never applies cobweb-style {@code makeStuckInBlock}.
 */
public class MoltenLatexBlock extends LiquidBlock {
    private static final long COATING_DEBOUNCE_TICKS = 20L;
    private static final long ITEM_BURN_DEBOUNCE_TICKS = 10L;

    private static final int MAX_TRACKED_ENTITIES = 512;
    private static final long PRUNE_INTERVAL_TICKS = 200L;
    private static final long ENTRY_EXPIRY_TICKS = 600L;

    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);
    private static final AtomicLong LAST_PRUNE_TICK = new AtomicLong(Long.MIN_VALUE);

    private static final ConcurrentHashMap<UUID, Long> LAST_DAMAGE_TICK = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<UUID, Long> LAST_SIZZLE_SOUND_TICK = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<UUID, Long> LAST_COAT_TICK = new ConcurrentHashMap<>();

    private static final class SizzleParticles {
        static final DustParticleOptions CRIMSON =
                new DustParticleOptions(MoltenLatexFluidType.MAGMA_VEIN_CRIMSON_RGB, 0.95f);
        static final DustParticleOptions AMBER =
                new DustParticleOptions(MoltenLatexFluidType.MAGMA_VEIN_AMBER_RGB, 0.85f);
    }

    public MoltenLatexBlock(FlowingFluid fluid, BlockBehaviour.Properties properties) {
        super(fluid, properties);
    }

    /** Idempotently registers server lifecycle cleanup listeners for debounce tracking maps. */
    public static void registerEvents(IEventBus gameEventBus) {
        if (gameEventBus == null || !EVENTS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(MoltenLatexBlock::onEntityLeaveLevel);
        gameEventBus.addListener(MoltenLatexBlock::onServerStopped);
    }

    private static void onEntityLeaveLevel(EntityLeaveLevelEvent event) {
        if (!event.getLevel().isClientSide()) {
            UUID uuid = event.getEntity().getUUID();
            LAST_DAMAGE_TICK.remove(uuid);
            LAST_SIZZLE_SOUND_TICK.remove(uuid);
            LAST_COAT_TICK.remove(uuid);
        }
    }

    private static void onServerStopped(ServerStoppedEvent event) {
        clearTrackingState();
    }

    /** Clears all tracking state (used on server stop and in unit tests). */
    public static void clearTrackingState() {
        LAST_DAMAGE_TICK.clear();
        LAST_SIZZLE_SOUND_TICK.clear();
        LAST_COAT_TICK.clear();
        LAST_PRUNE_TICK.set(Long.MIN_VALUE);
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
        // Thick molten polymer partially cushions fall impacts without cobweb movement stalls.
        entity.fallDistance *= MoltenLatexFluidType.FALL_DISTANCE_MULTIPLIER;

        if (level.isClientSide() || !entity.isAlive()) {
            return;
        }

        ServerLevel serverLevel = (ServerLevel) level;
        long gameTime = serverLevel.getGameTime();
        UUID uuid = entity.getUUID();
        pruneMapsIfNeeded(gameTime);

        // Non-fireproof dropped items burn in molten latex; fireproof items (molten bucket, Sovereign gear) survive.
        if (entity instanceof ItemEntity itemEntity) {
            if (!itemEntity.fireImmune()) {
                Long lastBurn = LAST_DAMAGE_TICK.get(uuid);
                if (MoltenLatexMath.shouldTriggerDebounced(lastBurn, gameTime, ITEM_BURN_DEBOUNCE_TICKS)) {
                    LAST_DAMAGE_TICK.put(uuid, gameTime);
                    itemEntity.igniteForSeconds(5.0f);
                    itemEntity.hurtServer(serverLevel, serverLevel.damageSources().lava(), 4.0f);
                }
            }
            return;
        }

        if (!(entity instanceof LivingEntity living)) {
            return;
        }

        // Refresh glossy vulcanized black coating gently.
        Long lastCoat = LAST_COAT_TICK.get(uuid);
        if (MoltenLatexMath.shouldTriggerDebounced(lastCoat, gameTime, COATING_DEBOUNCE_TICKS)) {
            LAST_COAT_TICK.put(uuid, gameTime);
            applyVulcanizedCoating(living);
        }

        if (living instanceof Player player && (player.isCreative() || player.isSpectator())) {
            return;
        }

        int rubberSteelPieces = WearableHelper.countRubberSteelPieces(living);
        int sovereignPieces = countSovereignArmorPieces(living);
        boolean hasFireRes = living.hasEffect(MobEffects.FIRE_RESISTANCE);
        boolean isFireImmune = living.fireImmune();

        float igniteSeconds = MoltenLatexMath.computeIgniteSeconds(
                rubberSteelPieces, sovereignPieces, hasFireRes, isFireImmune);
        if (igniteSeconds > 0.0f) {
            living.igniteForSeconds(igniteSeconds);
        }

        float damage = MoltenLatexMath.computeVulcanizingDamage(
                MoltenLatexFluidType.BASE_VULCANIZING_DAMAGE,
                rubberSteelPieces,
                sovereignPieces,
                hasFireRes,
                isFireImmune
        );
        if (damage <= 0.0f) {
            return;
        }

        Long lastDamage = LAST_DAMAGE_TICK.get(uuid);
        if (MoltenLatexMath.shouldTriggerDebounced(
                lastDamage, gameTime, MoltenLatexFluidType.DAMAGE_INTERVAL_TICKS)) {
            LAST_DAMAGE_TICK.put(uuid, gameTime);
            living.hurtServer(serverLevel, serverLevel.damageSources().lava(), damage);
            spawnSizzleParticles(serverLevel, living);

            Long lastSound = LAST_SIZZLE_SOUND_TICK.get(uuid);
            if (MoltenLatexMath.shouldTriggerDebounced(
                    lastSound, gameTime, MoltenLatexFluidType.HURT_SOUND_DEBOUNCE_TICKS)) {
                LAST_SIZZLE_SOUND_TICK.put(uuid, gameTime);
                float pitch = 0.84f + serverLevel.getRandom().nextFloat() * 0.22f;
                serverLevel.playSound(
                        null,
                        living.getX(),
                        living.getY(),
                        living.getZ(),
                        SoundEvents.LAVA_EXTINGUISH,
                        SoundSource.BLOCKS,
                        0.32f,
                        pitch
                );
            }
        }
    }

    /** Counts equipped Latex Sovereign Abyssal Armor pieces across the 4 humanoid armor slots. */
    public static int countSovereignArmorPieces(LivingEntity entity) {
        if (entity == null) {
            return 0;
        }
        int count = 0;
        if (entity.getItemBySlot(EquipmentSlot.HEAD).getItem() instanceof SovereignAbyssalArmorItem) {
            count++;
        }
        if (entity.getItemBySlot(EquipmentSlot.CHEST).getItem() instanceof SovereignAbyssalArmorItem) {
            count++;
        }
        if (entity.getItemBySlot(EquipmentSlot.LEGS).getItem() instanceof SovereignAbyssalArmorItem) {
            count++;
        }
        if (entity.getItemBySlot(EquipmentSlot.FEET).getItem() instanceof SovereignAbyssalArmorItem) {
            count++;
        }
        return count;
    }

    private static void applyVulcanizedCoating(LivingEntity entity) {
        DeferredHolder<MobEffect, ? extends MobEffect> holder = ModEffectsV2.GOO_COATED_BLACK;
        if (!holder.isBound()) {
            return;
        }
        Holder<MobEffect> effect = holder;
        MobEffectInstance existing = entity.getEffect(effect);
        if (existing == null || existing.getDuration() < LatexV2Contracts.GOO_COATED_DURATION_TICKS - 40) {
            entity.addEffect(new MobEffectInstance(
                    effect,
                    LatexV2Contracts.GOO_COATED_DURATION_TICKS,
                    0,
                    false,
                    true,
                    true
            ));
        }
    }

    private static void spawnSizzleParticles(ServerLevel level, LivingEntity entity) {
        level.sendParticles(
                SizzleParticles.CRIMSON,
                entity.getX(),
                entity.getY() + 0.45,
                entity.getZ(),
                4,
                0.25,
                0.20,
                0.25,
                0.03
        );
        level.sendParticles(
                SizzleParticles.AMBER,
                entity.getX(),
                entity.getY() + 0.55,
                entity.getZ(),
                2,
                0.20,
                0.18,
                0.20,
                0.04
        );
        level.sendParticles(
                ParticleTypes.SMOKE,
                entity.getX(),
                entity.getY() + 0.70,
                entity.getZ(),
                2,
                0.18,
                0.15,
                0.18,
                0.02
        );
    }

    private static void pruneMapsIfNeeded(long currentTick) {
        if (LAST_DAMAGE_TICK.size() <= MAX_TRACKED_ENTITIES
                && LAST_SIZZLE_SOUND_TICK.size() <= MAX_TRACKED_ENTITIES
                && LAST_COAT_TICK.size() <= MAX_TRACKED_ENTITIES) {
            return;
        }
        long lastPrune = LAST_PRUNE_TICK.get();
        if (lastPrune != Long.MIN_VALUE && currentTick >= lastPrune && (currentTick - lastPrune) < PRUNE_INTERVAL_TICKS) {
            return;
        }
        if (!LAST_PRUNE_TICK.compareAndSet(lastPrune, currentTick)) {
            return;
        }
        pruneExpired(LAST_DAMAGE_TICK, currentTick);
        pruneExpired(LAST_SIZZLE_SOUND_TICK, currentTick);
        pruneExpired(LAST_COAT_TICK, currentTick);
    }

    private static void pruneExpired(ConcurrentHashMap<UUID, Long> map, long currentTick) {
        map.entrySet().removeIf(e -> currentTick < e.getValue() || (currentTick - e.getValue()) > ENTRY_EXPIRY_TICKS);
        if (map.size() > MAX_TRACKED_ENTITIES * 4) {
            map.clear();
        }
    }
}
