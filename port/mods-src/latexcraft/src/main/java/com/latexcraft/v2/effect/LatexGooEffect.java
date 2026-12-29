package com.latexcraft.v2.effect;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModIdsV2;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectCategory;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;

/**
 * Glossy black ({@code goo_coated_black}) or pearl-white ({@code goo_coated_white}) latex goo
 * coating effect.
 *
 * <p>Uses exact MC 26.4 {@link MobEffect} signatures:
 * {@link #applyEffectTick(ServerLevel, LivingEntity, int)} and {@code Identifier}-based
 * {@link #addAttributeModifier}.
 */
public class LatexGooEffect extends MobEffect {
    public enum CoatingVariant {
        BLACK(ModIdsV2.GOO_COATED_BLACK, LatexV2Contracts.COLOR_BLACK_LATEX_RGB),
        WHITE(ModIdsV2.GOO_COATED_WHITE, LatexV2Contracts.COLOR_WHITE_LATEX_RGB);

        private final String id;
        private final int colorRgb;

        CoatingVariant(String id, int colorRgb) {
            this.id = id;
            this.colorRgb = colorRgb;
        }

        public String id() {
            return id;
        }

        public int colorRgb() {
            return colorRgb;
        }
    }

    private final CoatingVariant variant;
    private final DustParticleOptions dripParticle;

    public LatexGooEffect(CoatingVariant variant) {
        super(
                MobEffectCategory.BENEFICIAL,
                variant.colorRgb(),
                new DustParticleOptions(variant.colorRgb(), 0.75f));
        this.variant = variant;
        this.dripParticle = new DustParticleOptions(variant.colorRgb(), 0.70f);

        if (variant == CoatingVariant.BLACK) {
            this.addAttributeModifier(
                    Attributes.ARMOR,
                    ModIdsV2.id("effect_goo_black_armor"),
                    1.0,
                    AttributeModifier.Operation.ADD_VALUE);
            this.addAttributeModifier(
                    Attributes.KNOCKBACK_RESISTANCE,
                    ModIdsV2.id("effect_goo_black_knockback_res"),
                    0.08,
                    AttributeModifier.Operation.ADD_VALUE);
            this.addAttributeModifier(
                    Attributes.MOVEMENT_SPEED,
                    ModIdsV2.id("effect_goo_black_drag"),
                    -0.04,
                    AttributeModifier.Operation.ADD_MULTIPLIED_TOTAL);
        } else {
            this.addAttributeModifier(
                    Attributes.ARMOR,
                    ModIdsV2.id("effect_goo_white_armor"),
                    2.0,
                    AttributeModifier.Operation.ADD_VALUE);
            this.addAttributeModifier(
                    Attributes.ARMOR_TOUGHNESS,
                    ModIdsV2.id("effect_goo_white_toughness"),
                    1.0,
                    AttributeModifier.Operation.ADD_VALUE);
            this.addAttributeModifier(
                    Attributes.BURNING_TIME,
                    ModIdsV2.id("effect_goo_white_insulation"),
                    -0.20,
                    AttributeModifier.Operation.ADD_MULTIPLIED_BASE);
        }
    }

    public CoatingVariant getVariant() {
        return variant;
    }

    @Override
    public boolean shouldApplyEffectTickThisTick(int duration, int amplifier) {
        int interval = EffectMathV2.computeCoatingHealIntervalTicks(amplifier);
        return duration > 0 && (duration % interval == 0);
    }

    @Override
    public boolean applyEffectTick(ServerLevel level, LivingEntity entity, int amplifier) {
        if (!entity.isAlive()) {
            return false;
        }
        // Gentle restorative coating regen when below max health
        if (entity.getHealth() < entity.getMaxHealth()) {
            float heal = variant == CoatingVariant.BLACK
                    ? LatexV2Contracts.GOO_COATED_HEAL_AMOUNT
                    : LatexV2Contracts.GOO_COATED_HEAL_AMOUNT * 0.75f;
            entity.heal(heal);
        }
        // Glossy surface droplet cues synced to nearby clients
        level.sendParticles(
                dripParticle,
                entity.getX(),
                entity.getY() + entity.getBbHeight() * 0.55,
                entity.getZ(),
                2,
                entity.getBbWidth() * 0.35,
                entity.getBbHeight() * 0.30,
                entity.getBbWidth() * 0.35,
                0.01);
        return true;
    }
}
