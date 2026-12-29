package com.latexcraft.v2.effect;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectCategory;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;

/**
 * {@code rubberscreen} — protective rubber-film shield granted by the Latex Shower.
 *
 * <p>Provides absorption shield hearts, armor/resistance boost, fire/lightning/goo hazard
 * mitigation (via {@link EffectEventsV2}), mild speed sheen, and drives the crisp client HUD border
 * shimmer in {@code w5-java-coating-fx}.
 */
public class RubberscreenEffect extends MobEffect {
    public static final int RUBBERSCREEN_COLOR_RGB = 0x6EE7F8;

    private final DustParticleOptions shimmerParticle =
            new DustParticleOptions(RUBBERSCREEN_COLOR_RGB, 0.65f);

    public RubberscreenEffect() {
        super(
                MobEffectCategory.BENEFICIAL,
                RUBBERSCREEN_COLOR_RGB,
                new DustParticleOptions(RUBBERSCREEN_COLOR_RGB, 0.65f));

        this.addAttributeModifier(
                Attributes.MAX_ABSORPTION,
                ModIdsV2.id("effect_rubberscreen_max_absorption"),
                4.0,
                AttributeModifier.Operation.ADD_VALUE);
        this.addAttributeModifier(
                Attributes.ARMOR,
                ModIdsV2.id("effect_rubberscreen_armor"),
                2.0,
                AttributeModifier.Operation.ADD_VALUE);
        this.addAttributeModifier(
                Attributes.MOVEMENT_SPEED,
                ModIdsV2.id("effect_rubberscreen_speed"),
                0.08,
                AttributeModifier.Operation.ADD_MULTIPLIED_BASE);
        this.addAttributeModifier(
                Attributes.BURNING_TIME,
                ModIdsV2.id("effect_rubberscreen_fire_shield"),
                -0.40,
                AttributeModifier.Operation.ADD_MULTIPLIED_BASE);
    }

    @Override
    public void onEffectStarted(LivingEntity entity, int amplifier) {
        super.onEffectStarted(entity, amplifier);
        applyAbsorptionFloor(entity, amplifier);
    }

    @Override
    public void onEffectAdded(LivingEntity entity, int amplifier) {
        super.onEffectAdded(entity, amplifier);
        applyAbsorptionFloor(entity, amplifier);
    }

    @Override
    public boolean shouldApplyEffectTickThisTick(int duration, int amplifier) {
        return duration > 0 && (duration % 20 == 0);
    }

    @Override
    public boolean applyEffectTick(ServerLevel level, LivingEntity entity, int amplifier) {
        if (!entity.isAlive()) {
            return false;
        }
        // Rapidly dampens fire hazards through the vulcanized rubber film
        if (entity.isOnFire()) {
            entity.setRemainingFireTicks(Math.max(0, entity.getRemainingFireTicks() - 20));
        }
        level.sendParticles(
                shimmerParticle,
                entity.getX(),
                entity.getY() + entity.getBbHeight() * 0.6,
                entity.getZ(),
                3,
                entity.getBbWidth() * 0.4,
                entity.getBbHeight() * 0.35,
                entity.getBbWidth() * 0.4,
                0.02);
        return true;
    }

    private static void applyAbsorptionFloor(LivingEntity entity, int amplifier) {
        float target = EffectMathV2.computeRubberscreenAbsorption(amplifier);
        if (entity.getAbsorptionAmount() < target) {
            entity.setAbsorptionAmount(target);
        }
    }
}
