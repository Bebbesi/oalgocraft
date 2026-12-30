package com.latexcraft.v2.effect;

import com.latexcraft.v2.relic.SovereignAbyssalArmorItem;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.tags.DamageTypeTags;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.damagesource.DamageTypes;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.LivingEntity;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.entity.EntityTeleportEvent;
import net.neoforged.neoforge.event.entity.living.LivingIncomingDamageEvent;
import net.neoforged.neoforge.event.entity.living.MobEffectEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;

/**
 * Common/server event handler for LatexCraft v2.0 MobEffects.
 *
 * <p>Handles damage mitigation for {@code goo_coated_black}, {@code goo_coated_white}, and
 * {@code rubberscreen}; teleport prevention for {@code rubber_caged}; and anchor cleanup for
 * {@code rubber_bound}. Strictly server-safe with zero client-only references.
 */
public final class EffectEventsV2 {
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private EffectEventsV2() {}

    /** Registers all v2 effect gameplay listeners on {@code NeoForge.EVENT_BUS}. Idempotent. */
    public static void register(IEventBus gameEventBus) {
        if (gameEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(EffectEventsV2::onLivingIncomingDamage);
        gameEventBus.addListener(EffectEventsV2::onEntityTeleport);
        gameEventBus.addListener(EffectEventsV2::onMobEffectExpired);
        gameEventBus.addListener(EffectEventsV2::onMobEffectRemoved);
        gameEventBus.addListener(EffectEventsV2::onEntityLeaveLevel);
        gameEventBus.addListener(EffectEventsV2::onServerStopped);
        SovereignAbyssalArmorItem.registerEvents(gameEventBus);
    }

    private static void onLivingIncomingDamage(LivingIncomingDamageEvent event) {
        LivingEntity entity = event.getEntity();
        if (entity.level().isClientSide() || event.getAmount() <= 0.0f) {
            return;
        }

        MobEffectInstance blackGoo = entity.getEffect(ModEffectsV2.GOO_COATED_BLACK);
        MobEffectInstance whiteGoo = entity.getEffect(ModEffectsV2.GOO_COATED_WHITE);
        MobEffectInstance rubberscreen = entity.getEffect(ModEffectsV2.RUBBERSCREEN);
        if (blackGoo == null && whiteGoo == null && rubberscreen == null) {
            return;
        }

        EffectMathV2.DamageCategory category = classifyDamage(event.getSource());
        float blackMult = blackGoo != null
                ? EffectMathV2.computeBlackGooDamageMultiplier(blackGoo.getAmplifier())
                : 1.0f;
        float whiteMult = whiteGoo != null
                ? EffectMathV2.computeWhiteGooDamageMultiplier(whiteGoo.getAmplifier(), category)
                : 1.0f;
        float screenMult = rubberscreen != null
                ? EffectMathV2.computeRubberscreenDamageMultiplier(rubberscreen.getAmplifier(), category)
                : 1.0f;

        float combined = EffectMathV2.combineDamageMultipliers(blackMult, whiteMult, screenMult);
        if (combined < 1.0f) {
            event.setAmount(event.getAmount() * combined);
        }
    }

    private static void onEntityTeleport(EntityTeleportEvent event) {
        if (!(event.getEntity() instanceof LivingEntity living) || living.level().isClientSide()) {
            return;
        }
        boolean isCaged = living.hasEffect(ModEffectsV2.RUBBER_CAGED);
        boolean isAdminCmd = event instanceof EntityTeleportEvent.TeleportCommand;
        if (EffectMathV2.shouldBlockTeleport(isCaged, isAdminCmd)) {
            event.setCanceled(true);
        }
    }

    private static void onMobEffectExpired(MobEffectEvent.Expired event) {
        if (event.getEntity().level().isClientSide()) {
            return;
        }
        MobEffectInstance inst = event.getEffectInstance();
        if (inst != null && inst.is(ModEffectsV2.RUBBER_BOUND)) {
            RubberBoundEffect.clearAnchor(event.getEntity().getUUID());
        }
    }

    private static void onMobEffectRemoved(MobEffectEvent.Remove event) {
        if (event.getEntity().level().isClientSide()) {
            return;
        }
        if (event.getEffect().is(ModEffectsV2.RUBBER_BOUND.getId())) {
            RubberBoundEffect.clearAnchor(event.getEntity().getUUID());
        }
    }

    private static void onEntityLeaveLevel(EntityLeaveLevelEvent event) {
        if (!event.getLevel().isClientSide()) {
            RubberBoundEffect.clearAnchor(event.getEntity().getUUID());
        }
    }

    private static void onServerStopped(ServerStoppedEvent event) {
        RubberBoundEffect.clearAllAnchors();
    }

    static EffectMathV2.DamageCategory classifyDamage(DamageSource source) {
        if (source == null) {
            return EffectMathV2.DamageCategory.GENERIC;
        }
        if (source.is(DamageTypeTags.IS_LIGHTNING) || source.is(DamageTypes.LIGHTNING_BOLT)) {
            return EffectMathV2.DamageCategory.LIGHTNING;
        }
        if (source.is(DamageTypeTags.IS_FIRE)) {
            return EffectMathV2.DamageCategory.FIRE;
        }
        if (source.is(DamageTypeTags.IS_FALL)) {
            return EffectMathV2.DamageCategory.FALL;
        }
        if (source.is(DamageTypes.IN_WALL)
                || source.is(DamageTypes.DROWN)
                || source.is(DamageTypes.SWEET_BERRY_BUSH)
                || source.is(DamageTypes.CACTUS)) {
            return EffectMathV2.DamageCategory.GOO_HAZARD;
        }
        if (source.is(DamageTypes.MAGIC) || source.is(DamageTypes.INDIRECT_MAGIC)) {
            return EffectMathV2.DamageCategory.MAGIC;
        }
        return EffectMathV2.DamageCategory.GENERIC;
    }
}
