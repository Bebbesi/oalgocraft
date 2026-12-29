package com.latexcraft.v2.weapon.bolas;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.phys.Vec3;

/**
 * Cult Goo Glaive ({@code latexcraft:cult_goo_glaive}).
 *
 * <p>Signature polearm carried by {@code latex_cultist} fanatics and usable by players:
 * deals {@code 7.5F} melee damage ({@code 1.0} base + {@code 6.5} weapon modifier), extends reach
 * slightly, inflicts brief {@link ModEffectsV2#GOO_COATED_BLACK} and mild Slowness on hit, and
 * emits a glossy dark-violet/obsidian particle slash arc.
 */
public class CultGooGlaiveItem extends Item {

    public static final Identifier REACH_MODIFIER_ID = ModIdsV2.id("cult_goo_glaive_reach");
    public static final Identifier SWEEPING_MODIFIER_ID = ModIdsV2.id("cult_goo_glaive_sweeping");

    private static final DustParticleOptions GOO_SLASH_BLACK =
            new DustParticleOptions(0x161820, 1.10f);
    private static final DustParticleOptions GOO_SLASH_VIOLET =
            new DustParticleOptions(0x8824C8, 0.90f);

    public CultGooGlaiveItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.rarity(Rarity.UNCOMMON);
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                BolasCageMath.GLAIVE_DURABILITY,
                BolasCageMath.GLAIVE_ATTACK_DAMAGE_MODIFIER,
                BolasCageMath.GLAIVE_ATTACK_SPEED_MODIFIER,
                createAttributes(),
                0.0f
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                BolasCageMath.GLAIVE_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                BolasCageMath.GLAIVE_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                BolasCageMath.GLAIVE_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.SWEEPING_DAMAGE_RATIO,
                        new AttributeModifier(
                                SWEEPING_MODIFIER_ID,
                                BolasCageMath.GLAIVE_SWEEPING_RATIO_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (!(attacker.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        // Apply brief black goo coating + mild slowness
        ModEffectsV2.applyBlackGooCoating(target, BolasCageMath.GLAIVE_GOO_COATING_TICKS, 0);
        target.addEffect(
                new MobEffectInstance(
                        MobEffects.SLOWNESS,
                        BolasCageMath.GLAIVE_SLOWNESS_TICKS,
                        BolasCageMath.GLAIVE_SLOWNESS_AMPLIFIER
                ),
                attacker
        );

        // Emit glossy crescent particle slash arc across the struck target
        spawnGlossySlashParticles(serverLevel, target, attacker);
    }

    private static void spawnGlossySlashParticles(
            ServerLevel level,
            LivingEntity target,
            LivingEntity attacker
    ) {
        double midY = target.getY() + target.getBbHeight() * 0.55;
        level.sendParticles(
                ParticleTypes.SWEEP_ATTACK,
                target.getX(),
                midY,
                target.getZ(),
                1,
                0.0,
                0.0,
                0.0,
                0.0
        );

        Vec3 toTarget = target.position().subtract(attacker.position());
        double horizLen = Math.hypot(toTarget.x, toTarget.z);
        double rightX = horizLen > 1.0e-4 ? -toTarget.z / horizLen : 1.0;
        double rightZ = horizLen > 1.0e-4 ? toTarget.x / horizLen : 0.0;

        for (int i = -3; i <= 3; i++) {
            double t = i / 3.0;
            double px = target.getX() + rightX * t * 0.85;
            double py = midY + (0.28 - 0.16 * t * t) + t * 0.18;
            double pz = target.getZ() + rightZ * t * 0.85;
            level.sendParticles(
                    (i & 1) == 0 ? GOO_SLASH_BLACK : GOO_SLASH_VIOLET,
                    px,
                    py,
                    pz,
                    2,
                    0.06,
                    0.06,
                    0.06,
                    0.02
            );
        }
        level.sendParticles(
                ParticleTypes.SQUID_INK,
                target.getX(),
                midY,
                target.getZ(),
                6,
                0.30,
                0.22,
                0.30,
                0.04
        );
    }

    @Override
    @SuppressWarnings("deprecation")
    public void appendHoverText(
            ItemStack stack,
            TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.cult_goo_glaive.desc",
                "Obsidian-latex polearm wielded by Latex Cultists"
        ).withStyle(ChatFormatting.GRAY));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.cult_goo_glaive.effect",
                "On hit: glossy goo slash + brief Black Goo Coating & Slowness"
        ).withStyle(ChatFormatting.DARK_PURPLE));
    }
}
