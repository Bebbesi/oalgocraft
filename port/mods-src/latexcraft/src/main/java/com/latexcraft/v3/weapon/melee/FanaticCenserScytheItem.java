package com.latexcraft.v3.weapon.melee;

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
import net.minecraft.stats.Stats;
import net.minecraft.util.Mth;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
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
 * Ornate crimson fanatic war-scythe ({@code latexcraft:v3_fanatic_censer_scythe}).
 *
 * <p>Right-Click — <strong>Ritual Siphon</strong> (6s CD): swings its crimson incense censer across
 * a 6.0m ring, draining life from hostiles (capped cleanly at 8 HP per cast) and enveloping them in
 * weakening crimson-black goo mist.
 */
public final class FanaticCenserScytheItem extends Item {

    private static final DustParticleOptions CRIMSON_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.SCYTHE_CRIMSON_RGB, 1.22F);
    private static final DustParticleOptions MIST_DARK_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.SCYTHE_MIST_DARK_RGB, 1.32F);
    private static final DustParticleOptions BRASS_SPARK_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.SCYTHE_BRASS_RGB, 0.92F);

    public FanaticCenserScytheItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return MeleeWeaponsV3Combat.applyHeavyMeleeProperties(
                properties,
                MeleeWeaponsV3Math.SCYTHE_DURABILITY,
                MeleeWeaponsV3Math.SCYTHE_ATTACK_DAMAGE_MODIFIER,
                MeleeWeaponsV3Math.SCYTHE_ATTACK_SPEED_MODIFIER,
                createAttributes(),
                MeleeWeaponsV3Math.SCYTHE_SHIELD_DISABLE_SECONDS,
                false,
                MeleeWeaponsV3Ids.REPAIR_ABYSSAL_LATEXITE_INGOT
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                MeleeWeaponsV3Math.SCYTHE_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                MeleeWeaponsV3Math.SCYTHE_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                MeleeWeaponsV3Ids.SCYTHE_REACH_ID,
                                MeleeWeaponsV3Math.SCYTHE_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.SWEEPING_DAMAGE_RATIO,
                        new AttributeModifier(
                                MeleeWeaponsV3Ids.SCYTHE_SWEEP_ID,
                                MeleeWeaponsV3Math.SCYTHE_SWEEP_RATIO_BONUS,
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
        if (!GooImmunityHelper.hasGooImmunity(target)) {
            ModEffectsV2.applyBlackGooCoating(target, MeleeWeaponsV3Math.SCYTHE_MELEE_GOO_TICKS, 0);
        }
        if (attacker.getHealth() < attacker.getMaxHealth()
                && MeleeWeaponsV3Events.tryAcquireScytheMeleeSiphon(serverLevel, attacker)) {
            attacker.heal(MeleeWeaponsV3Math.SCYTHE_MELEE_SIPHON_HEAL);
        }
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(CRIMSON_DUST, target.getX(), midY, target.getZ(), 4, 0.24, 0.22, 0.24, 0.04);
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
                0.46F,
                0.96F + serverLevel.getRandom().nextFloat() * 0.14F
        );
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            performRitualSiphon(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performRitualSiphon(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        double cx = player.getX();
        double cy = player.getY() + 1.0;
        double cz = player.getZ();
        double radius = MeleeWeaponsV3Math.SCYTHE_SIPHON_RADIUS;

        AABB box = player.getBoundingBox().inflate(radius, 3.0, radius);
        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                box,
                living -> MeleeWeaponsV3Combat.isValidAbilityTarget(living, player)
        );

        int struck = 0;
        for (LivingEntity target : candidates) {
            double dist = target.position().distanceTo(player.position());
            if (dist > radius) {
                continue;
            }
            if (!player.hasLineOfSight(target)) {
                continue;
            }
            if (!target.hurtServer(
                    level,
                    level.damageSources().indirectMagic(player, player),
                    MeleeWeaponsV3Math.SCYTHE_SIPHON_DAMAGE)) {
                continue;
            }
            if (!GooImmunityHelper.hasGooImmunity(target)) {
                ModEffectsV2.applyBlackGooCoating(target, MeleeWeaponsV3Math.SCYTHE_MIST_GOO_TICKS, 0);
            }
            target.addEffect(
                    new MobEffectInstance(MobEffects.WEAKNESS, MeleeWeaponsV3Math.SCYTHE_MIST_WEAKNESS_TICKS, 0),
                    player
            );
            spawnSiphonTendrilParticles(level, target.getX(), target.getY() + target.getBbHeight() * 0.5, target.getZ(), cx, cy, cz);
            struck++;
        }

        float totalHeal = MeleeWeaponsV3Math.computeScytheSiphonHeal(struck);
        if (totalHeal > 0.0F && player.isAlive()) {
            player.heal(totalHeal);
            level.sendParticles(ParticleTypes.HEART, cx, cy + 0.65, cz, Math.min(5, struck + 1), 0.35, 0.25, 0.35, 0.02);
        }

        spawnGooMistRing(level, cx, player.getY() + 0.45, cz, radius);

        MeleeWeaponsV3Combat.playThrottledCombatSound(
                level,
                player,
                cx,
                cy,
                cz,
                ModSoundsV2.CULTIST_CHANT.get(),
                MeleeWeaponsV3Math.SOUND_CHANNEL_MELEE_ABILITY,
                MeleeWeaponsV3Math.MELEE_ABILITY_SFX_COOLDOWN_TICKS,
                MeleeWeaponsV3Math.MELEE_ABILITY_SFX_COOLDOWN_TICKS,
                0.54F,
                1.10F + level.getRandom().nextFloat() * 0.12F
        );
        if (totalHeal > 0.0F) {
            level.playSound(
                    null,
                    cx,
                    cy,
                    cz,
                    ModSoundsV2.GOO_HEAL_PULSE.get(),
                    net.minecraft.sounds.SoundSource.PLAYERS,
                    0.56F,
                    0.96F + level.getRandom().nextFloat() * 0.10F
            );
        }

        int wear = struck > 0
                ? MeleeWeaponsV3Math.SCYTHE_ABILITY_DURABILITY_HIT
                : MeleeWeaponsV3Math.SCYTHE_ABILITY_DURABILITY_MISS;
        stack.hurtAndBreak(wear, player, MeleeWeaponsV3Combat.slotForHand(hand));
        player.getCooldowns().addCooldown(stack, MeleeWeaponsV3Math.SCYTHE_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        player.swing(hand, SwingAnimation.DEFAULT, true);
    }

    private static void spawnSiphonTendrilParticles(
            ServerLevel level,
            double sx,
            double sy,
            double sz,
            double dx,
            double dy,
            double dz
    ) {
        if (!level.hasNearbyAlivePlayer(dx, dy, dz, 48.0)) {
            return;
        }
        int steps = 5;
        for (int i = 1; i <= steps; i++) {
            double t = (double) i / (steps + 1);
            double px = Mth.lerp(t, sx, dx);
            double py = Mth.lerp(t, sy, dy) + Math.sin(t * Math.PI) * 0.35;
            double pz = Mth.lerp(t, sz, dz);
            level.sendParticles((i & 1) == 0 ? CRIMSON_DUST : BRASS_SPARK_DUST,
                    px, py, pz, 1, 0.04, 0.04, 0.04, 0.01);
        }
    }

    private static void spawnGooMistRing(ServerLevel level, double cx, double cy, double cz, double radius) {
        if (!level.hasNearbyAlivePlayer(cx, cy, cz, 48.0)) {
            return;
        }
        int points = 20;
        for (int i = 0; i < points; i++) {
            double ang = (Mth.TWO_PI * i) / points;
            double cos = Math.cos(ang);
            double sin = Math.sin(ang);
            double outerR = radius * 0.80;
            level.sendParticles((i & 1) == 0 ? MIST_DARK_DUST : CRIMSON_DUST,
                    cx + cos * outerR, cy + 0.15, cz + sin * outerR, 2, 0.22, 0.18, 0.22, 0.03);
            if (i % 4 == 0) {
                double innerR = radius * 0.42;
                level.sendParticles(ParticleTypes.WITCH,
                        cx + cos * innerR, cy + 0.35, cz + sin * innerR, 1, 0.12, 0.14, 0.12, 0.02);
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
                "tooltip.latexcraft.v3_fanatic_censer_scythe.lore",
                "Ornate crimson fanatic war-scythe whose swinging censer exhales clinging ritual latex mist."
        ).withStyle(ChatFormatting.DARK_RED, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_fanatic_censer_scythe.ability",
                "Right-Click — Ritual Siphon (6s CD): Drains life from nearby foes (up to 8 HP) & spreads weakening goo mist."
        ).withStyle(ChatFormatting.LIGHT_PURPLE));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_fanatic_censer_scythe.passive",
                "+1.0 reach; melee hits taint foes with goo and siphon minor vitality. Repair with Abyssal Latexite or Rubber-Steel."
        ).withStyle(ChatFormatting.GRAY));
    }
}
