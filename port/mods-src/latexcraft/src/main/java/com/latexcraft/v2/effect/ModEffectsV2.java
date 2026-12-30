package com.latexcraft.v2.effect;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModIdsV2;
import net.minecraft.core.registries.Registries;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Deferred registration and convenience API for all 5 LatexCraft v2.0 MobEffects.
 *
 * <p>Wired into the mod event bus via {@link #register(IEventBus)} and into
 * {@code NeoForge.EVENT_BUS} via {@link #registerEvents(IEventBus)} by {@code w5-int-registries}.
 */
public final class ModEffectsV2 {
    public static final DeferredRegister<MobEffect> EFFECTS =
            DeferredRegister.create(Registries.MOB_EFFECT, ModIdsV2.MOD_ID);

    public static final DeferredHolder<MobEffect, LatexGooEffect> GOO_COATED_BLACK =
            EFFECTS.register(
                    ModIdsV2.GOO_COATED_BLACK,
                    () -> new LatexGooEffect(LatexGooEffect.CoatingVariant.BLACK));

    public static final DeferredHolder<MobEffect, LatexGooEffect> GOO_COATED_WHITE =
            EFFECTS.register(
                    ModIdsV2.GOO_COATED_WHITE,
                    () -> new LatexGooEffect(LatexGooEffect.CoatingVariant.WHITE));

    public static final DeferredHolder<MobEffect, RubberscreenEffect> RUBBERSCREEN =
            EFFECTS.register(ModIdsV2.RUBBERSCREEN, RubberscreenEffect::new);

    public static final DeferredHolder<MobEffect, RubberBoundEffect> RUBBER_BOUND =
            EFFECTS.register(ModIdsV2.RUBBER_BOUND, RubberBoundEffect::new);

    public static final DeferredHolder<MobEffect, RubberCagedEffect> RUBBER_CAGED =
            EFFECTS.register(ModIdsV2.RUBBER_CAGED, RubberCagedEffect::new);

    private ModEffectsV2() {}

    /** Registers {@link #EFFECTS} on the mod event bus. */
    public static void register(IEventBus modEventBus) {
        EFFECTS.register(modEventBus);
    }

    /** Registers {@link EffectEventsV2} on the NeoForge game event bus. */
    public static void registerEvents(IEventBus gameEventBus) {
        EffectEventsV2.register(gameEventBus);
    }

    /** Ensures static effect holders are initialized. */
    public static void init() {}

    // -------------------------------------------------------------------------
    // Query helpers (safe on both client & server for coating/HUD overlays)
    // -------------------------------------------------------------------------

    public static boolean hasBlackGooCoating(LivingEntity entity) {
        return entity != null && entity.hasEffect(GOO_COATED_BLACK);
    }

    public static boolean hasWhiteGooCoating(LivingEntity entity) {
        return entity != null && entity.hasEffect(GOO_COATED_WHITE);
    }

    public static boolean hasAnyGooCoating(LivingEntity entity) {
        return hasBlackGooCoating(entity) || hasWhiteGooCoating(entity);
    }

    public static boolean hasRubberscreen(LivingEntity entity) {
        return entity != null && entity.hasEffect(RUBBERSCREEN);
    }

    public static boolean isRubberBound(LivingEntity entity) {
        return entity != null && entity.hasEffect(RUBBER_BOUND);
    }

    public static boolean isRubberCaged(LivingEntity entity) {
        return entity != null && entity.hasEffect(RUBBER_CAGED);
    }

    // -------------------------------------------------------------------------
    // Application helpers (stacking durations & anchor recording)
    // -------------------------------------------------------------------------

    /** Applies or stacks {@code goo_coated_black} on {@code entity}. */
    public static void applyBlackGooCoating(LivingEntity entity, int addedTicks, int amplifier) {
        if (entity == null || entity.level().isClientSide()) {
            return;
        }
        MobEffectInstance current = entity.getEffect(GOO_COATED_BLACK);
        int existing = current != null ? current.getDuration() : 0;
        int amp = current != null ? Math.max(current.getAmplifier(), amplifier) : Math.max(0, amplifier);
        int nextDuration = EffectMathV2.stackCoatingDuration(existing, addedTicks);
        entity.addEffect(new MobEffectInstance(GOO_COATED_BLACK, nextDuration, amp, false, true, true));
    }

    /** Applies or stacks {@code goo_coated_white} on {@code entity}. */
    public static void applyWhiteGooCoating(LivingEntity entity, int addedTicks, int amplifier) {
        if (entity == null || entity.level().isClientSide()) {
            return;
        }
        MobEffectInstance current = entity.getEffect(GOO_COATED_WHITE);
        int existing = current != null ? current.getDuration() : 0;
        int amp = current != null ? Math.max(current.getAmplifier(), amplifier) : Math.max(0, amplifier);
        int nextDuration = EffectMathV2.stackCoatingDuration(existing, addedTicks);
        entity.addEffect(new MobEffectInstance(GOO_COATED_WHITE, nextDuration, amp, false, true, true));
    }

    /** Applies or refreshes {@code rubberscreen} on {@code entity}. */
    public static void applyRubberscreen(LivingEntity entity, int durationTicks, int amplifier) {
        if (entity == null || entity.level().isClientSide()) {
            return;
        }
        int safeDuration = Math.min(
                EffectMathV2.MAX_RUBBERSCREEN_DURATION_TICKS,
                Math.max(LatexV2Contracts.RUBBERSCREEN_DURATION_TICKS, durationTicks));
        MobEffectInstance current = entity.getEffect(RUBBERSCREEN);
        int amp = current != null ? Math.max(current.getAmplifier(), amplifier) : Math.max(0, amplifier);
        entity.addEffect(new MobEffectInstance(RUBBERSCREEN, safeDuration, amp, false, true, true));
    }

    /** Applies {@code rubber_bound} and records {@code anchorPos} only if the effect is applied. */
    public static void applyRubberBound(
            LivingEntity entity, int durationTicks, int amplifier, Vec3 anchorPos) {
        if (entity == null || entity.level().isClientSide()) {
            return;
        }
        Vec3 anchor = anchorPos != null ? anchorPos : entity.position();
        int safeDuration = Math.max(20, durationTicks);
        boolean applied = entity.addEffect(
                new MobEffectInstance(RUBBER_BOUND, safeDuration, Math.max(0, amplifier), false, true, true));
        if (applied) {
            RubberBoundEffect.setAnchor(entity.getUUID(), anchor);
        } else if (!entity.hasEffect(RUBBER_BOUND)) {
            RubberBoundEffect.clearAnchor(entity.getUUID());
        }
    }

    /** Applies {@code rubber_caged} entrapment on {@code entity}. */
    public static void applyRubberCaged(LivingEntity entity, int durationTicks, int amplifier) {
        if (entity == null || entity.level().isClientSide()) {
            return;
        }
        int safeDuration = Math.max(20, durationTicks);
        entity.addEffect(
                new MobEffectInstance(RUBBER_CAGED, safeDuration, Math.max(0, amplifier), false, true, true));
    }
}
