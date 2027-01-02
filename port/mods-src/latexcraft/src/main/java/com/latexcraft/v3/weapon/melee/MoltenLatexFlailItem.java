package com.latexcraft.v3.weapon.melee;

import com.latexcraft.ModSounds;
import com.latexcraft.block.GooImmunityHelper;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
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
import net.minecraft.world.phys.AABB;

/**
 * Heavy molten-spiked vulcanized chain-flail ({@code latexcraft:v3_molten_latex_flail}).
 *
 * <p>Right-Click — <strong>Molten Arc Sweep</strong> (5s CD): whips the burning chain-head across
 * a 140-degree, 5.5m arc, igniting hostiles for 5s and coating them in glowing molten black-latex
 * goo (automatically rendered in molten magma-vein visuals by the V3 goo coating layer).
 */
public final class MoltenLatexFlailItem extends Item {

    private static final DustParticleOptions MOLTEN_CRIMSON_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.FLAIL_MOLTEN_CRIMSON_RGB, 1.25F);
    private static final DustParticleOptions MOLTEN_AMBER_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.FLAIL_MOLTEN_AMBER_RGB, 1.08F);
    private static final DustParticleOptions OBSIDIAN_GOO_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.FLAIL_OBSIDIAN_RGB, 1.15F);

    public MoltenLatexFlailItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return MeleeWeaponsV3Combat.applyHeavyMeleeProperties(
                properties,
                MeleeWeaponsV3Math.FLAIL_DURABILITY,
                MeleeWeaponsV3Math.FLAIL_ATTACK_DAMAGE_MODIFIER,
                MeleeWeaponsV3Math.FLAIL_ATTACK_SPEED_MODIFIER,
                createAttributes(),
                MeleeWeaponsV3Math.FLAIL_SHIELD_DISABLE_SECONDS,
                true,
                MeleeWeaponsV3Ids.REPAIR_VULCANITE_INGOT
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                MeleeWeaponsV3Math.FLAIL_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                MeleeWeaponsV3Math.FLAIL_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_KNOCKBACK,
                        new AttributeModifier(
                                MeleeWeaponsV3Ids.FLAIL_KNOCKBACK_ID,
                                MeleeWeaponsV3Math.FLAIL_KNOCKBACK_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                MeleeWeaponsV3Ids.FLAIL_REACH_ID,
                                MeleeWeaponsV3Math.FLAIL_REACH_BONUS,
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
        target.igniteForSeconds(MeleeWeaponsV3Math.FLAIL_MELEE_IGNITE_SECONDS);
        if (!GooImmunityHelper.hasGooImmunity(target)) {
            ModEffectsV2.applyBlackGooCoating(target, MeleeWeaponsV3Math.FLAIL_MELEE_GOO_TICKS, 0);
        }
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(MOLTEN_CRIMSON_DUST, target.getX(), midY, target.getZ(), 4, 0.24, 0.20, 0.24, 0.04);
        serverLevel.sendParticles(ParticleTypes.FLAME, target.getX(), midY, target.getZ(), 3, 0.20, 0.18, 0.20, 0.03);
        MeleeWeaponsV3Combat.playThrottledCombatSound(
                serverLevel,
                attacker,
                target.getX(),
                midY,
                target.getZ(),
                ModSoundsV2.V9_MAGMA_SALAMANDER_HISS.get(),
                MeleeWeaponsV3Math.SOUND_CHANNEL_MELEE_HIT,
                MeleeWeaponsV3Math.MELEE_HIT_SFX_COOLDOWN_TICKS,
                MeleeWeaponsV3Math.MELEE_HIT_SFX_COOLDOWN_TICKS,
                0.48F,
                0.92F + serverLevel.getRandom().nextFloat() * 0.14F
        );
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            performMoltenArcSweep(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performMoltenArcSweep(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        double ox = player.getX();
        double oy = player.getY() + 1.05;
        double oz = player.getZ();
        double[] fwd = MeleeWeaponsV3Combat.horizontalLookUnit(player);
        double fx = fwd[0];
        double fz = fwd[1];
        double radius = MeleeWeaponsV3Math.FLAIL_SWEEP_RADIUS;

        AABB sweepBox = player.getBoundingBox().inflate(radius, 2.5, radius);
        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                sweepBox,
                living -> MeleeWeaponsV3Combat.isValidAbilityTarget(living, player)
        );

        int struck = 0;
        for (LivingEntity target : candidates) {
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * 0.5;
            double tz = target.getZ();
            if (!MeleeWeaponsV3Math.isTargetInForwardArc(
                    ox, oy, oz, fx, fz, tx, ty, tz, radius, MeleeWeaponsV3Math.FLAIL_SWEEP_HALF_ARC_DEG)) {
                continue;
            }
            if (!player.hasLineOfSight(target)) {
                continue;
            }
            if (!target.hurtServer(level, level.damageSources().playerAttack(player), MeleeWeaponsV3Math.FLAIL_SWEEP_DAMAGE)) {
                continue;
            }
            target.igniteForSeconds(MeleeWeaponsV3Math.FLAIL_SWEEP_IGNITE_SECONDS);
            if (!GooImmunityHelper.hasGooImmunity(target)) {
                ModEffectsV2.applyBlackGooCoating(
                        target,
                        MeleeWeaponsV3Math.FLAIL_SWEEP_GOO_TICKS,
                        MeleeWeaponsV3Math.FLAIL_SWEEP_GOO_AMPLIFIER
                );
            }
            double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            double dx = tx - ox;
            double dz = tz - oz;
            double horiz = Math.hypot(dx, dz);
            double nx = horiz > 1.0e-4 ? dx / horiz : fx;
            double nz = horiz > 1.0e-4 ? dz / horiz : fz;
            double push = MeleeWeaponsV3Math.FLAIL_SWEEP_KNOCKBACK * (1.0 - Math.clamp(kbRes, 0.0, 1.0) * 0.70);
            MeleeWeaponsV3Combat.applyImpulseAndSync(target, nx * push, 0.28 * (1.0 - kbRes * 0.5), nz * push);
            struck++;
        }

        spawnMoltenArcParticles(level, ox, oy, oz, fx, fz);

        MeleeWeaponsV3Combat.playThrottledCombatSound(
                level,
                player,
                ox,
                oy,
                oz,
                ModSounds.WHIP_CRACK.get(),
                MeleeWeaponsV3Math.SOUND_CHANNEL_MELEE_ABILITY,
                MeleeWeaponsV3Math.MELEE_ABILITY_SFX_COOLDOWN_TICKS,
                MeleeWeaponsV3Math.MELEE_ABILITY_SFX_COOLDOWN_TICKS,
                0.62F,
                0.72F + level.getRandom().nextFloat() * 0.10F
        );
        level.playSound(
                null,
                ox,
                oy,
                oz,
                SoundEvents.FIRECHARGE_USE,
                net.minecraft.sounds.SoundSource.PLAYERS,
                0.42F,
                0.86F + level.getRandom().nextFloat() * 0.12F
        );

        int wear = struck > 0
                ? MeleeWeaponsV3Math.FLAIL_ABILITY_DURABILITY_HIT
                : MeleeWeaponsV3Math.FLAIL_ABILITY_DURABILITY_MISS;
        stack.hurtAndBreak(wear, player, MeleeWeaponsV3Combat.slotForHand(hand));
        player.getCooldowns().addCooldown(stack, MeleeWeaponsV3Math.FLAIL_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        player.swing(hand, SwingAnimation.DEFAULT, true);
    }

    private static void spawnMoltenArcParticles(
            ServerLevel level,
            double ox,
            double oy,
            double oz,
            double fx,
            double fz
    ) {
        if (!level.hasNearbyAlivePlayer(ox, oy, oz, 48.0)) {
            return;
        }
        double baseYaw = Math.atan2(fz, fx);
        int steps = 16;
        for (int i = 0; i <= steps; i++) {
            double frac = (double) i / steps;
            double ang = baseYaw + Math.toRadians(-70.0 + 140.0 * frac);
            double cos = Math.cos(ang);
            double sin = Math.sin(ang);
            double r = 2.6 + Math.sin(frac * Math.PI) * 2.5;
            double px = ox + cos * r;
            double pz = oz + sin * r;
            double py = oy + Math.sin(frac * Math.PI) * 0.25 - 0.10;
            level.sendParticles((i & 1) == 0 ? MOLTEN_CRIMSON_DUST : MOLTEN_AMBER_DUST,
                    px, py, pz, 2, 0.08, 0.08, 0.08, 0.02);
            if (i % 3 == 0) {
                level.sendParticles(OBSIDIAN_GOO_DUST,
                        ox + cos * (r * 0.72), py - 0.05, oz + sin * (r * 0.72),
                        1, 0.06, 0.06, 0.06, 0.02);
                level.sendParticles(ParticleTypes.LAVA, px, py, pz, 1, 0.06, 0.06, 0.06, 0.02);
            }
        }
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
                "tooltip.latexcraft.v3_molten_latex_flail.lore",
                "Vulcanized obsidian chain-flail forged with molten magma spikes and chrome-ferrite links."
        ).withStyle(ChatFormatting.GOLD, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_molten_latex_flail.ability",
                "Right-Click — Molten Arc Sweep (5s CD): 140° fiery chain arc ignites foes & coats them in molten latex goo."
        ).withStyle(ChatFormatting.RED));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_molten_latex_flail.passive",
                "Fire-resistant; melee strikes sear targets with molten goo. Repair with Vulcanite or Rubber-Steel Ingots."
        ).withStyle(ChatFormatting.GRAY));
    }
}
