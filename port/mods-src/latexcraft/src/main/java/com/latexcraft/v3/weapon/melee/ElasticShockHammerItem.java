package com.latexcraft.v3.weapon.melee;

import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModSoundsV2;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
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
 * Kinetic rubber-steel warhammer ({@code latexcraft:v3_elastic_shock_hammer}).
 *
 * <p>Right-Click — <strong>Seismic Bounce Slam</strong> (5s CD): strikes the ground with dual
 * elastium shock-pads, launching nearby hostiles skyward &amp; outward, inflicting 5s Slowness II,
 * and cushioning grounded/near-ground impacts without mid-air fall-cancel exploits.
 */
public final class ElasticShockHammerItem extends Item {

    private static final DustParticleOptions ELASTIUM_AMBER_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.HAMMER_ELASTIUM_AMBER_RGB, 1.28F);
    private static final DustParticleOptions SHOCK_CYAN_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.HAMMER_SHOCK_CYAN_RGB, 1.12F);
    private static final DustParticleOptions STEEL_SMOKE_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.HAMMER_STEEL_RGB, 1.18F);

    public ElasticShockHammerItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return MeleeWeaponsV3Combat.applyHeavyMeleeProperties(
                properties,
                MeleeWeaponsV3Math.HAMMER_DURABILITY,
                MeleeWeaponsV3Math.HAMMER_ATTACK_DAMAGE_MODIFIER,
                MeleeWeaponsV3Math.HAMMER_ATTACK_SPEED_MODIFIER,
                createAttributes(),
                MeleeWeaponsV3Math.HAMMER_SHIELD_DISABLE_SECONDS,
                false,
                MeleeWeaponsV3Ids.REPAIR_ELASTIUM_INGOT
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                MeleeWeaponsV3Math.HAMMER_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                MeleeWeaponsV3Math.HAMMER_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_KNOCKBACK,
                        new AttributeModifier(
                                MeleeWeaponsV3Ids.HAMMER_KNOCKBACK_ID,
                                MeleeWeaponsV3Math.HAMMER_KNOCKBACK_BONUS,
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
        target.addEffect(
                new MobEffectInstance(MobEffects.SLOWNESS, MeleeWeaponsV3Math.HAMMER_MELEE_STAGGER_SLOWNESS_TICKS, 0),
                attacker
        );
        double midY = target.getY() + target.getBbHeight() * 0.50;
        serverLevel.sendParticles(ELASTIUM_AMBER_DUST, target.getX(), midY, target.getZ(), 4, 0.24, 0.20, 0.24, 0.05);
        MeleeWeaponsV3Combat.playThrottledCombatSound(
                serverLevel,
                attacker,
                target.getX(),
                midY,
                target.getZ(),
                ModSounds.RUBBER_BOUNCE.get(),
                MeleeWeaponsV3Math.SOUND_CHANNEL_MELEE_HIT,
                MeleeWeaponsV3Math.MELEE_HIT_SFX_COOLDOWN_TICKS,
                MeleeWeaponsV3Math.MELEE_HIT_SFX_COOLDOWN_TICKS,
                0.54F,
                0.84F + serverLevel.getRandom().nextFloat() * 0.14F
        );
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            performSeismicBounceSlam(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performSeismicBounceSlam(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        double cx = player.getX();
        double cy = player.getY();
        double cz = player.getZ();
        double fallDistance = Math.max(0.0, player.fallDistance);
        double radius = MeleeWeaponsV3Math.HAMMER_SLAM_RADIUS;

        AABB box = player.getBoundingBox().inflate(radius, 3.0, radius);
        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                box,
                living -> MeleeWeaponsV3Combat.isValidAbilityTarget(living, player)
        );

        int struck = 0;
        for (LivingEntity target : candidates) {
            double dx = target.getX() - cx;
            double dy = target.getY() - cy;
            double dz = target.getZ() - cz;
            double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
            if (dist > radius) {
                continue;
            }
            if (!player.hasLineOfSight(target)) {
                continue;
            }
            float dmg = MeleeWeaponsV3Math.computeHammerSlamDamage(fallDistance, dist);
            if (dmg <= 0.0F) {
                continue;
            }
            if (!target.hurtServer(level, level.damageSources().playerAttack(player), dmg)) {
                continue;
            }

            target.addEffect(
                    new MobEffectInstance(
                            MobEffects.SLOWNESS,
                            MeleeWeaponsV3Math.HAMMER_SLOWNESS_TICKS,
                            MeleeWeaponsV3Math.HAMMER_SLOWNESS_AMPLIFIER,
                            false,
                            true,
                            true
                    ),
                    player
            );

            double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            MeleeWeaponsV3Math.Vec3d launch = MeleeWeaponsV3Math.computeHammerBounceVector(
                    dx, dz, dist, fallDistance, kbRes);
            MeleeWeaponsV3Combat.applyImpulseAndSync(target, launch.x(), launch.y(), launch.z());
            struck++;
        }

        // Only cushion fall distance on grounded/near-ground slams (prevents mid-air fall-cancel abuse)
        if (fallDistance >= MeleeWeaponsV3Math.HAMMER_FALL_THRESHOLD
                && MeleeWeaponsV3Combat.isNearGroundForSlam(level, player)) {
            player.resetFallDistance();
        }

        spawnSeismicBounceParticles(level, cx, cy, cz);

        MeleeWeaponsV3Combat.playThrottledCombatSound(
                level,
                player,
                cx,
                cy,
                cz,
                ModSounds.RUBBER_BOUNCE.get(),
                MeleeWeaponsV3Math.SOUND_CHANNEL_MELEE_ABILITY,
                MeleeWeaponsV3Math.MELEE_ABILITY_SFX_COOLDOWN_TICKS,
                MeleeWeaponsV3Math.MELEE_ABILITY_SFX_COOLDOWN_TICKS,
                0.76F,
                0.76F + level.getRandom().nextFloat() * 0.12F
        );
        level.playSound(
                null,
                cx,
                cy,
                cz,
                ModSoundsV2.JUGGERNAUT_SLAM.get(),
                SoundSource.PLAYERS,
                0.58F,
                0.96F + level.getRandom().nextFloat() * 0.10F
        );

        int wear = struck > 0
                ? MeleeWeaponsV3Math.HAMMER_ABILITY_DURABILITY_HIT
                : MeleeWeaponsV3Math.HAMMER_ABILITY_DURABILITY_MISS;
        stack.hurtAndBreak(wear, player, MeleeWeaponsV3Combat.slotForHand(hand));
        player.getCooldowns().addCooldown(stack, MeleeWeaponsV3Math.HAMMER_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        player.swing(hand, SwingAnimation.DEFAULT, true);
    }

    private static void spawnSeismicBounceParticles(ServerLevel level, double cx, double cy, double cz) {
        if (!level.hasNearbyAlivePlayer(cx, cy, cz, 48.0)) {
            return;
        }
        level.sendParticles(ParticleTypes.GUST_EMITTER_SMALL, cx, cy + 0.20, cz, 1, 0.0, 0.0, 0.0, 0.0);
        int points = 16;
        for (int i = 0; i < points; i++) {
            double ang = (Mth.TWO_PI * i) / points;
            double cos = Math.cos(ang);
            double sin = Math.sin(ang);
            DustParticleOptions dust = (i % 3 == 0)
                    ? STEEL_SMOKE_DUST
                    : ((i & 1) == 0 ? ELASTIUM_AMBER_DUST : SHOCK_CYAN_DUST);
            level.sendParticles(dust, cx + cos * 3.8, cy + 0.30, cz + sin * 3.8, 1, 0.14, 0.14, 0.14, 0.05);
            if ((i & 1) == 0) {
                level.sendParticles(ParticleTypes.CLOUD,
                        cx + cos * 2.1, cy + 0.25, cz + sin * 2.1, 1, 0.10, 0.08, 0.10, 0.04);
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
                "tooltip.latexcraft.v3_elastic_shock_hammer.lore",
                "Kinetic rubber-steel warhammer fitted with dual high-rebound elastium shock-pads."
        ).withStyle(ChatFormatting.YELLOW, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_elastic_shock_hammer.ability",
                "Right-Click — Seismic Bounce Slam (5s CD): Launches nearby foes upward & inflicts Slowness II (bonus from falls)."
        ).withStyle(ChatFormatting.GOLD));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_elastic_shock_hammer.passive",
                "Disables shields for 5s; melee hits stagger foes. Repair with Elastium or Rubber-Steel Ingots."
        ).withStyle(ChatFormatting.GRAY));
    }
}
