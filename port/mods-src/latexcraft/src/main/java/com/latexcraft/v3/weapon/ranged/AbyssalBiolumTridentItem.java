package com.latexcraft.v3.weapon.ranged;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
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
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;

/**
 * Weapon 5: Abyssal Bioluminescent Trident ({@code latexcraft:v3_abyssal_biolum_trident}).
 *
 * <p>Throwable glowing deep-sea trident with passive &amp; active underwater speed boosts
 * (Dolphin's Grace, Conduit Power, Speed I while held underwater/in liquid latex + forward
 * hydro-glide dash when thrown submerged) and a glowing bioluminescent lightning burst on impact.
 */
public final class AbyssalBiolumTridentItem extends Item {

    private static final DustParticleOptions BIOLUM_CYAN_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.TRIDENT_COLOR_CYAN_RGB, 1.10F);
    private static final DustParticleOptions BIOLUM_VIOLET_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.TRIDENT_COLOR_VIOLET_RGB, 1.00F);

    public AbyssalBiolumTridentItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.stacksTo(1)
                .rarity(Rarity.EPIC)
                .fireResistant();
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                RangedWeaponsV3Math.TRIDENT_DURABILITY,
                RangedWeaponsV3Math.TRIDENT_ATTACK_DAMAGE_MODIFIER,
                RangedWeaponsV3Math.TRIDENT_ATTACK_SPEED_MODIFIER,
                createAttributes(),
                0.5F
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                RangedWeaponsV3Math.TRIDENT_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                RangedWeaponsV3Math.TRIDENT_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                RangedWeaponsV3Ids.id(RangedWeaponsV3Ids.ABYSSAL_TRIDENT_REACH_MODIFIER_PATH),
                                RangedWeaponsV3Math.TRIDENT_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return true;
    }

    @Override
    public void inventoryTick(
            ItemStack stack,
            ServerLevel level,
            Entity entity,
            @Nullable EquipmentSlot slot
    ) {
        if (!(entity instanceof Player player) || !player.isAlive() || player.isSpectator()) {
            return;
        }
        // Only grant passive underwater swim boost when held in mainhand or offhand
        if (slot != EquipmentSlot.MAINHAND && slot != EquipmentSlot.OFFHAND) {
            return;
        }
        if (!RangedWeaponsV3Math.shouldRefreshUnderwaterBoost(level.getGameTime(), player.getId())) {
            return;
        }
        if (RangedWeaponsV3Support.isSubmergedAquatic(level, player)) {
            int dur = RangedWeaponsV3Math.TRIDENT_UNDERWATER_BUFF_TICKS;
            player.addEffect(new MobEffectInstance(MobEffects.DOLPHINS_GRACE, dur, 0, true, false, true));
            player.addEffect(new MobEffectInstance(MobEffects.CONDUIT_POWER, dur, 0, true, false, true));
            player.addEffect(new MobEffectInstance(MobEffects.SPEED, dur, 0, true, false, true));
        }
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (!(attacker.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        ModEffectsV2.applyBlackGooCoating(target, 80, 0);
        target.addEffect(new MobEffectInstance(MobEffects.GLOWING, 100, 0), attacker);

        if (RangedWeaponsV3Support.isWetOrAquatic(serverLevel, target)) {
            target.hurtServer(
                    serverLevel,
                    serverLevel.damageSources().indirectMagic(attacker, attacker),
                    2.5F
            );
        }

        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(BIOLUM_CYAN_DUST, target.getX(), midY, target.getZ(), 5, 0.22, 0.22, 0.22, 0.04);
        serverLevel.sendParticles(ParticleTypes.ELECTRIC_SPARK, target.getX(), midY, target.getZ(), 4, 0.20, 0.20, 0.20, 0.08);
        serverLevel.playSound(
                null,
                target.getX(),
                midY,
                target.getZ(),
                ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get(),
                SoundSource.PLAYERS,
                0.62F,
                1.22F
        );
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            AbyssalBiolumTridentEntity trident = new AbyssalBiolumTridentEntity(serverLevel, player, stack.copy());
            trident.shootFromRotation(
                    player,
                    player.getXRot(),
                    player.getYRot(),
                    0.0F,
                    RangedWeaponsV3Math.TRIDENT_THROW_SPEED,
                    RangedWeaponsV3Math.TRIDENT_THROW_INACCURACY
            );
            serverLevel.addFreshEntity(trident);

            boolean submerged = RangedWeaponsV3Support.isSubmergedAquatic(serverLevel, player);
            Vec3 look = player.getLookAngle();
            double dashSpeed = RangedWeaponsV3Math.computeUnderwaterDashSpeed(submerged);
            if (dashSpeed > 0.0) {
                Vec3 cur = player.getDeltaMovement();
                RangedWeaponsV3Support.applyAndSyncVelocity(
                        player,
                        cur.x * 0.35 + look.x * dashSpeed,
                        cur.y * 0.35 + look.y * dashSpeed,
                        cur.z * 0.35 + look.z * dashSpeed
                );
                player.addEffect(new MobEffectInstance(MobEffects.DOLPHINS_GRACE, 100, 0, false, true, true));
                player.addEffect(new MobEffectInstance(MobEffects.CONDUIT_POWER, 100, 0, false, true, true));
            }

            double mx = player.getX() + look.x * 0.7;
            double my = player.getEyeY() - 0.12 + look.y * 0.7;
            double mz = player.getZ() + look.z * 0.7;
            serverLevel.sendParticles(BIOLUM_CYAN_DUST, mx, my, mz, 7, 0.18, 0.18, 0.18, 0.05);
            serverLevel.sendParticles(BIOLUM_VIOLET_DUST, mx, my, mz, 5, 0.15, 0.15, 0.15, 0.04);

            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getEyeY(),
                    player.getZ(),
                    ModSoundsV2.V6_BEHEMOTH_SONAR.get(),
                    SoundSource.PLAYERS,
                    0.82F,
                    1.24F + serverLevel.getRandom().nextFloat() * 0.12F
            );

            stack.hurtAndBreak(2, player, RangedWeaponsV3Support.slotForHand(hand));
            player.getCooldowns().addCooldown(stack, RangedWeaponsV3Math.TRIDENT_THROW_COOLDOWN_TICKS);
            player.awardStat(Stats.ITEM_USED.get(this));
            player.swing(hand, SwingAnimation.DEFAULT, true);
        }

        return InteractionResult.SUCCESS;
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
                "tooltip.latexcraft.v3_abyssal_biolum_trident.lore",
                "Deep-sea abyssal-latexite trident infused with pulsing cyan-violet bioluminescence."
        ).withStyle(ChatFormatting.DARK_AQUA, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_abyssal_biolum_trident.ability",
                "Right-Click — Bioluminescent Throw (2.2s CD): Unleashes an arcing 5m lightning burst on impact (+25% wet) and recalls."
        ).withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_abyssal_biolum_trident.passive",
                "Holding submerged grants Dolphin's Grace, Conduit Power & Speed; throwing underwater triggers a hydro-glide surge."
        ).withStyle(ChatFormatting.GRAY));
    }
}
