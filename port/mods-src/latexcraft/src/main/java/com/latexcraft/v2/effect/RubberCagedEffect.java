package com.latexcraft.v2.effect;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectCategory;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.phys.Vec3;

/**
 * {@code rubber_caged} — total entrapment inside a vulcanized rubber cage (applied by
 * {@code chain_bolas}).
 *
 * <p>Locks movement and jumping completely while active and blocks non-admin teleportation via
 * {@link EffectEventsV2}.
 */
public class RubberCagedEffect extends MobEffect {
    public static final int RUBBER_CAGED_COLOR_RGB = 0x3E1E4A;

    private final DustParticleOptions cageParticle =
            new DustParticleOptions(RUBBER_CAGED_COLOR_RGB, 0.90f);

    public RubberCagedEffect() {
        super(
                MobEffectCategory.HARMFUL,
                RUBBER_CAGED_COLOR_RGB,
                new DustParticleOptions(RUBBER_CAGED_COLOR_RGB, 0.90f));

        this.addAttributeModifier(
                Attributes.MOVEMENT_SPEED,
                ModIdsV2.id("effect_rubber_caged_lock"),
                -0.98,
                AttributeModifier.Operation.ADD_MULTIPLIED_TOTAL);
        this.addAttributeModifier(
                Attributes.JUMP_STRENGTH,
                ModIdsV2.id("effect_rubber_caged_no_jump"),
                -1.0,
                AttributeModifier.Operation.ADD_MULTIPLIED_TOTAL);
        this.addAttributeModifier(
                Attributes.KNOCKBACK_RESISTANCE,
                ModIdsV2.id("effect_rubber_caged_anchor"),
                1.0,
                AttributeModifier.Operation.ADD_VALUE);
    }

    @Override
    public boolean shouldApplyEffectTickThisTick(int duration, int amplifier) {
        return duration > 0;
    }

    @Override
    public boolean applyEffectTick(ServerLevel level, LivingEntity entity, int amplifier) {
        if (!entity.isAlive()) {
            return false;
        }
        Vec3 currentVel = entity.getDeltaMovement();
        EffectMathV2.Vec3d locked = EffectMathV2.computeCagedVelocity(currentVel.y);
        if (Math.abs(currentVel.x) > 1.0e-4
                || Math.abs(currentVel.z) > 1.0e-4
                || currentVel.y > 1.0e-4) {
            entity.setDeltaMovement(locked.x(), locked.y(), locked.z());
            entity.needsSync = true;
        }
        if (entity.isSprinting()) {
            entity.setSprinting(false);
        }
        if (entity.tickCount % 15 == 0) {
            level.sendParticles(
                    cageParticle,
                    entity.getX(),
                    entity.getY() + entity.getBbHeight() * 0.5,
                    entity.getZ(),
                    4,
                    entity.getBbWidth() * 0.45,
                    entity.getBbHeight() * 0.4,
                    entity.getBbWidth() * 0.45,
                    0.01);
        }
        return true;
    }
}
