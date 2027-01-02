package com.latexcraft.v3.weapon.melee;

import com.latexcraft.v2.ModSoundsV2;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;

/**
 * Motorized chrome-latex rip-saw ({@code latexcraft:v3_pressurized_latex_sawblade}).
 *
 * <p>Right-Click — <strong>Overdrive Rev</strong> (4s duration, 8s CD): pressurizes the rotary
 * saw-chain into overdrive, granting {@code +0.85} attack speed (1.55 -&gt; 2.40 atk/s) and
 * {@code +3.5} shred damage per hit for 4 seconds with pressurized coolant steam &amp; chrome
 * spark feedback.
 */
public final class PressurizedLatexSawbladeItem extends Item {

    private static final DustParticleOptions CHROME_SPARK_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.SAWBLADE_CHROME_SPARK_RGB, 1.05F);
    private static final DustParticleOptions PRESSURE_CYAN_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.SAWBLADE_PRESSURE_CYAN_RGB, 1.15F);
    private static final DustParticleOptions OVERDRIVE_AMBER_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.SAWBLADE_OVERDRIVE_AMBER_RGB, 1.08F);

    public PressurizedLatexSawbladeItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return MeleeWeaponsV3Combat.applyHeavyMeleeProperties(
                properties,
                MeleeWeaponsV3Math.SAWBLADE_DURABILITY,
                MeleeWeaponsV3Math.SAWBLADE_ATTACK_DAMAGE_MODIFIER,
                MeleeWeaponsV3Math.SAWBLADE_ATTACK_SPEED_MODIFIER,
                createAttributes(),
                MeleeWeaponsV3Math.SAWBLADE_SHIELD_DISABLE_SECONDS,
                false,
                MeleeWeaponsV3Ids.REPAIR_CHROME_FERRITE_INGOT
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                MeleeWeaponsV3Math.SAWBLADE_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                MeleeWeaponsV3Math.SAWBLADE_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public float getAttackDamageBonus(Entity target, float damage, DamageSource damageSource) {
        if (damageSource.getDirectEntity() instanceof LivingEntity attacker
                && MeleeWeaponsV3Events.isSawbladeOverdriveActive(attacker)) {
            return MeleeWeaponsV3Math.computeSawbladeShredBonus(true);
        }
        return 0.0F;
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (!(attacker.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        boolean revving = MeleeWeaponsV3Events.isSawbladeOverdriveActive(attacker);
        double midY = target.getY() + target.getBbHeight() * 0.55;
        if (revving) {
            serverLevel.sendParticles(ParticleTypes.CRIT, target.getX(), midY, target.getZ(), 7, 0.28, 0.24, 0.28, 0.10);
            serverLevel.sendParticles(OVERDRIVE_AMBER_DUST, target.getX(), midY, target.getZ(), 5, 0.24, 0.20, 0.24, 0.05);
            serverLevel.sendParticles(CHROME_SPARK_DUST, target.getX(), midY, target.getZ(), 4, 0.22, 0.18, 0.22, 0.04);
            stack.hurtAndBreak(1, attacker, EquipmentSlot.MAINHAND);
            MeleeWeaponsV3Combat.playThrottledCombatSound(
                    serverLevel,
                    attacker,
                    target.getX(),
                    midY,
                    target.getZ(),
                    ModSoundsV2.V6_MANTIS_SLASH.get(),
                    MeleeWeaponsV3Math.SOUND_CHANNEL_MELEE_HIT,
                    MeleeWeaponsV3Math.MELEE_HIT_SFX_COOLDOWN_TICKS,
                    MeleeWeaponsV3Math.MELEE_HIT_SFX_COOLDOWN_TICKS,
                    0.54F,
                    1.34F + serverLevel.getRandom().nextFloat() * 0.12F
            );
        } else {
            serverLevel.sendParticles(CHROME_SPARK_DUST, target.getX(), midY, target.getZ(), 3, 0.18, 0.16, 0.18, 0.03);
            MeleeWeaponsV3Combat.playThrottledCombatSound(
                    serverLevel,
                    attacker,
                    target.getX(),
                    midY,
                    target.getZ(),
                    ModSoundsV2.GRATE_CLANK.get(),
                    MeleeWeaponsV3Math.SOUND_CHANNEL_MELEE_HIT,
                    MeleeWeaponsV3Math.MELEE_HIT_SFX_COOLDOWN_TICKS,
                    MeleeWeaponsV3Math.MELEE_HIT_SFX_COOLDOWN_TICKS,
                    0.42F,
                    1.18F + serverLevel.getRandom().nextFloat() * 0.12F
            );
        }
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            performOverdriveRev(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performOverdriveRev(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        MeleeWeaponsV3Events.activateSawbladeOverdrive(level, player);

        double[] fwd = MeleeWeaponsV3Combat.horizontalLookUnit(player);
        double px = player.getX() + fwd[0] * 0.85;
        double py = player.getY() + 1.10;
        double pz = player.getZ() + fwd[1] * 0.85;

        level.sendParticles(PRESSURE_CYAN_DUST, px, py, pz, 10, 0.28, 0.22, 0.28, 0.06);
        level.sendParticles(OVERDRIVE_AMBER_DUST, px, py, pz, 8, 0.24, 0.20, 0.24, 0.06);
        level.sendParticles(ParticleTypes.CLOUD, px, py, pz, 5, 0.20, 0.16, 0.20, 0.04);

        MeleeWeaponsV3Combat.playThrottledCombatSound(
                level,
                player,
                px,
                py,
                pz,
                ModSoundsV2.VACBED_HISS.get(),
                MeleeWeaponsV3Math.SOUND_CHANNEL_MELEE_ABILITY,
                MeleeWeaponsV3Math.MELEE_ABILITY_SFX_COOLDOWN_TICKS,
                MeleeWeaponsV3Math.MELEE_ABILITY_SFX_COOLDOWN_TICKS,
                0.62F,
                1.28F + level.getRandom().nextFloat() * 0.08F
        );
        level.playSound(
                null,
                px,
                py,
                pz,
                ModSoundsV2.GRATE_CLANK.get(),
                SoundSource.PLAYERS,
                0.48F,
                1.36F + level.getRandom().nextFloat() * 0.08F
        );

        player.sendOverlayMessage(
                Component.translatableWithFallback(
                        "actionbar.latexcraft.v3_pressurized_latex_sawblade.overdrive",
                        "Overdrive Rev Active — +Attack Speed & Shred Damage (4s)"
                ).withStyle(ChatFormatting.AQUA)
        );

        stack.hurtAndBreak(MeleeWeaponsV3Math.SAWBLADE_OVERDRIVE_DURABILITY_COST, player, MeleeWeaponsV3Combat.slotForHand(hand));
        player.getCooldowns().addCooldown(stack, MeleeWeaponsV3Math.SAWBLADE_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        player.swing(hand, SwingAnimation.DEFAULT, true);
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
                "tooltip.latexcraft.v3_pressurized_latex_sawblade.lore",
                "Motorized chrome-ferrite rip-saw cooled by twin pressurized latex canisters."
        ).withStyle(ChatFormatting.AQUA, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_pressurized_latex_sawblade.ability",
                "Right-Click — Overdrive Rev (4s / 8s CD): Surges attack speed (+0.85) & adds +3.5 shred damage per strike."
        ).withStyle(ChatFormatting.GOLD));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_pressurized_latex_sawblade.passive",
                "Fast base rip-saw cadence; repair with Chrome-Ferrite or Rubber-Steel Ingots."
        ).withStyle(ChatFormatting.GRAY));
    }
}
