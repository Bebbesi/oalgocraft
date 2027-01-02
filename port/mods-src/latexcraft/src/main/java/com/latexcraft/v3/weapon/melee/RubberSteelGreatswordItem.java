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
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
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
 * Massive laminated ferro-polymer greatsword ({@code latexcraft:v3_rubber_steel_greatsword}).
 *
 * <p>Right-Click — <strong>Elastic Shock-Cleave</strong> (4s CD): unleashes a wide 130-degree,
 * 5.8m laminated shock-arc delivering massive knockback and 55% armor-piercing cleave damage.
 */
public final class RubberSteelGreatswordItem extends Item {

    private static final DustParticleOptions CHROME_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.GREATSWORD_CHROME_RGB, 1.15F);
    private static final DustParticleOptions RUBBER_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.GREATSWORD_RUBBER_RGB, 1.20F);
    private static final DustParticleOptions ENERGY_DUST =
            new DustParticleOptions(MeleeWeaponsV3Math.GREATSWORD_ENERGY_RGB, 1.05F);

    public RubberSteelGreatswordItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return MeleeWeaponsV3Combat.applyHeavyMeleeProperties(
                properties,
                MeleeWeaponsV3Math.GREATSWORD_DURABILITY,
                MeleeWeaponsV3Math.GREATSWORD_ATTACK_DAMAGE_MODIFIER,
                MeleeWeaponsV3Math.GREATSWORD_ATTACK_SPEED_MODIFIER,
                createAttributes(),
                MeleeWeaponsV3Math.GREATSWORD_SHIELD_DISABLE_SECONDS,
                false,
                MeleeWeaponsV3Ids.REPAIR_FERRO_POLYMER_INGOT
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                MeleeWeaponsV3Math.GREATSWORD_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                MeleeWeaponsV3Math.GREATSWORD_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.SWEEPING_DAMAGE_RATIO,
                        new AttributeModifier(
                                MeleeWeaponsV3Ids.GREATSWORD_SWEEP_ID,
                                MeleeWeaponsV3Math.GREATSWORD_SWEEP_RATIO_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_KNOCKBACK,
                        new AttributeModifier(
                                MeleeWeaponsV3Ids.GREATSWORD_KNOCKBACK_ID,
                                MeleeWeaponsV3Math.GREATSWORD_KNOCKBACK_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                MeleeWeaponsV3Ids.GREATSWORD_REACH_ID,
                                MeleeWeaponsV3Math.GREATSWORD_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public float getAttackDamageBonus(Entity target, float damage, DamageSource damageSource) {
        if (target instanceof LivingEntity living) {
            double armor = living.getAttributeValue(Attributes.ARMOR);
            if (armor > 0.5) {
                double toughness = living.getAttributeValue(Attributes.ARMOR_TOUGHNESS);
                float pierced = MeleeWeaponsV3Math.computeArmorPiercingDamage(
                        damage,
                        armor,
                        toughness,
                        MeleeWeaponsV3Math.GREATSWORD_MELEE_ARMOR_SHRED_FRACTION
                );
                return Math.max(0.0F, pierced - damage);
            }
        }
        return 0.0F;
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (!(attacker.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        double midY = target.getY() + target.getBbHeight() * 0.55;
        if (target.getAttributeValue(Attributes.ARMOR) > 0.5) {
            serverLevel.sendParticles(ParticleTypes.CRIT, target.getX(), midY, target.getZ(), 5, 0.24, 0.20, 0.24, 0.08);
        }
        serverLevel.sendParticles(CHROME_DUST, target.getX(), midY, target.getZ(), 3, 0.20, 0.16, 0.20, 0.03);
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
                0.45F,
                0.88F + serverLevel.getRandom().nextFloat() * 0.14F
        );
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            performElasticShockCleave(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performElasticShockCleave(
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
        double radius = MeleeWeaponsV3Math.GREATSWORD_CLEAVE_RADIUS;

        AABB box = player.getBoundingBox().inflate(radius, 2.5, radius);
        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                box,
                living -> MeleeWeaponsV3Combat.isValidAbilityTarget(living, player)
        );

        int struck = 0;
        for (LivingEntity target : candidates) {
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * 0.5;
            double tz = target.getZ();
            if (!MeleeWeaponsV3Math.isTargetInForwardArc(
                    ox, oy, oz, fx, fz, tx, ty, tz, radius, MeleeWeaponsV3Math.GREATSWORD_CLEAVE_HALF_ARC_DEG)) {
                continue;
            }
            if (!player.hasLineOfSight(target)) {
                continue;
            }
            double armor = target.getAttributeValue(Attributes.ARMOR);
            double toughness = target.getAttributeValue(Attributes.ARMOR_TOUGHNESS);
            float pierceDamage = MeleeWeaponsV3Math.computeArmorPiercingDamage(
                    MeleeWeaponsV3Math.GREATSWORD_CLEAVE_BASE_DAMAGE,
                    armor,
                    toughness,
                    MeleeWeaponsV3Math.GREATSWORD_ARMOR_PIERCE_FRACTION
            );
            if (!target.hurtServer(level, level.damageSources().playerAttack(player), pierceDamage)) {
                continue;
            }

            double dx = tx - ox;
            double dz = tz - oz;
            double dist = Math.sqrt(dx * dx + (ty - oy) * (ty - oy) + dz * dz);
            double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            MeleeWeaponsV3Math.Vec3d push = MeleeWeaponsV3Math.computeGreatswordCleaveKnockback(dx, dz, dist, kbRes);
            MeleeWeaponsV3Combat.applyImpulseAndSync(target, push.x(), push.y(), push.z());

            if (armor > 0.5) {
                level.sendParticles(ParticleTypes.CRIT, tx, ty, tz, 8, 0.28, 0.25, 0.28, 0.10);
            }
            struck++;
        }

        spawnShockCleaveParticles(level, ox, oy, oz, fx, fz);

        MeleeWeaponsV3Combat.playThrottledCombatSound(
                level,
                player,
                ox,
                oy,
                oz,
                ModSounds.RUBBER_BOUNCE.get(),
                MeleeWeaponsV3Math.SOUND_CHANNEL_MELEE_ABILITY,
                MeleeWeaponsV3Math.MELEE_ABILITY_SFX_COOLDOWN_TICKS,
                MeleeWeaponsV3Math.MELEE_ABILITY_SFX_COOLDOWN_TICKS,
                0.70F,
                0.80F + level.getRandom().nextFloat() * 0.12F
        );
        level.playSound(
                null,
                ox,
                oy,
                oz,
                SoundEvents.PLAYER_ATTACK_SWEEP,
                SoundSource.PLAYERS,
                0.62F,
                0.78F + level.getRandom().nextFloat() * 0.10F
        );

        int wear = struck > 0
                ? MeleeWeaponsV3Math.GREATSWORD_ABILITY_DURABILITY_HIT
                : MeleeWeaponsV3Math.GREATSWORD_ABILITY_DURABILITY_MISS;
        stack.hurtAndBreak(wear, player, MeleeWeaponsV3Combat.slotForHand(hand));
        player.getCooldowns().addCooldown(stack, MeleeWeaponsV3Math.GREATSWORD_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        player.swing(hand, SwingAnimation.DEFAULT, true);
    }

    private static void spawnShockCleaveParticles(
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
        level.sendParticles(ParticleTypes.SWEEP_ATTACK, ox + fx * 2.1, oy, oz + fz * 2.1, 1, 0.0, 0.0, 0.0, 0.0);
        double baseYaw = Math.atan2(fz, fx);
        int steps = 16;
        for (int i = 0; i <= steps; i++) {
            double frac = (double) i / steps;
            double ang = baseYaw + Math.toRadians(-65.0 + 130.0 * frac);
            double cos = Math.cos(ang);
            double sin = Math.sin(ang);
            double r = 2.8 + Math.sin(frac * Math.PI) * 2.6;
            double px = ox + cos * r;
            double pz = oz + sin * r;
            double py = oy + Math.sin(frac * Math.PI) * 0.22 - 0.08;
            level.sendParticles((i & 1) == 0 ? CHROME_DUST : ENERGY_DUST,
                    px, py, pz, 2, 0.08, 0.06, 0.08, 0.02);
            if (i % 4 == 0) {
                level.sendParticles(RUBBER_DUST,
                        ox + cos * (r * 0.7), py, oz + sin * (r * 0.7),
                        1, 0.06, 0.06, 0.06, 0.02);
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
                "tooltip.latexcraft.v3_rubber_steel_greatsword.lore",
                "Massive laminated ferro-polymer broadblade built to crack armor and launch lines of hostiles."
        ).withStyle(ChatFormatting.AQUA, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_rubber_steel_greatsword.ability",
                "Right-Click — Elastic Shock-Cleave (4s CD): Wide 130° shockwave deals 55%% armor-piercing damage & heavy knockback."
        ).withStyle(ChatFormatting.BLUE));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_rubber_steel_greatsword.passive",
                "Disables shields for 3s; melee strikes pierce 20%% armor. Repair with Ferro-Polymer or Rubber-Steel Ingots."
        ).withStyle(ChatFormatting.GRAY));
    }
}
