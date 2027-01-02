package com.latexcraft.v3.weapon.boss;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.stats.Stats;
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
import net.minecraft.world.phys.Vec3;

/**
 * Wave 2 Boss Weapon #6: Goo-Mother's Hive Blade ({@code latexcraft:v3_goomother_hive_blade}).
 *
 * <p>Forged from {@code v3_goomother_brood_core} + {@code aether_elastomer_ingot}:
 * <ul>
 *   <li><strong>Stats:</strong> {@code 13.5} attack damage, {@code 1.40} attack speed, {@code 2350}
 *       durability, {@code +1.00} reach, {@code +0.45} sweeping, fireproof EPIC.</li>
 *   <li><strong>Right-Click — Hive Tendril Eruption (5.5s CD):</strong> erupts 8 subterranean
 *       hive tendrils across a 7.2m brood field, inflicting dark-hive damage, Poison II, Slowness
 *       II, <strong>maximum-tier Goo Coating (Tier V / amp 4)</strong>, and siphoning capped
 *       lifesteal + Absorption back to the wielder.</li>
 * </ul>
 */
public final class GoomotherHiveBladeItem extends BossWeaponV3BaseItem {

    public static final Identifier REACH_MODIFIER_ID =
            BossWeaponIdsV3.id("v3_goomother_hive_blade_reach");
    public static final Identifier SWEEP_MODIFIER_ID =
            BossWeaponIdsV3.id("v3_goomother_hive_blade_sweep");

    private static final DustParticleOptions HIVE_MAGENTA_DUST =
            new DustParticleOptions(BossWeaponsV3Math.GOOMOTHER_HIVE_MAGENTA_RGB, 1.32F);
    private static final DustParticleOptions BROOD_CYAN_DUST =
            new DustParticleOptions(BossWeaponsV3Math.GOOMOTHER_BROOD_CYAN_RGB, 1.15F);
    private static final DustParticleOptions OBSIDIAN_GOO_DUST =
            new DustParticleOptions(BossWeaponsV3Math.GOOMOTHER_OBSIDIAN_GOO_RGB, 1.38F);

    public GoomotherHiveBladeItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return applyBossWeaponProperties(
                properties,
                BossWeaponsV3Math.GOOMOTHER_DURABILITY,
                BossWeaponsV3Math.GOOMOTHER_ATTACK_DAMAGE_MOD,
                BossWeaponsV3Math.GOOMOTHER_ATTACK_SPEED_MOD,
                createAttributes(),
                0.0F
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                BossWeaponsV3Math.GOOMOTHER_ATTACK_DAMAGE_MOD,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                BossWeaponsV3Math.GOOMOTHER_ATTACK_SPEED_MOD,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                BossWeaponsV3Math.GOOMOTHER_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.SWEEPING_DAMAGE_RATIO,
                        new AttributeModifier(
                                SWEEP_MODIFIER_ID,
                                BossWeaponsV3Math.GOOMOTHER_SWEEP_BONUS,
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
        ModEffectsV2.applyBlackGooCoating(
                target,
                BossWeaponsV3Math.GOOMOTHER_MELEE_GOO_TICKS,
                BossWeaponsV3Math.GOOMOTHER_MELEE_GOO_AMP
        );
        // Gentle melee hive lifesteal when attacker is injured
        if (attacker.isAlive() && attacker.getHealth() < attacker.getMaxHealth()) {
            attacker.heal(BossWeaponsV3Math.GOOMOTHER_MELEE_LIFESTEAL_HP);
        }
        playThrottledWeaponSound(
                serverLevel,
                attacker,
                BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_MELEE,
                BossWeaponIdsV3.MELEE_SFX_COOLDOWN_TICKS,
                target.getX(),
                target.getY(),
                target.getZ(),
                ModSoundsV2.V7_WEAVER_SNARE.get(),
                0.62F,
                0.96F + serverLevel.getRandom().nextFloat() * 0.14F
        );
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(HIVE_MAGENTA_DUST, target.getX(), midY, target.getZ(), 5, 0.28, 0.24, 0.28, 0.04);
        serverLevel.sendParticles(OBSIDIAN_GOO_DUST, target.getX(), midY, target.getZ(), 4, 0.26, 0.22, 0.26, 0.03);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            eruptHiveTendrils(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void eruptHiveTendrils(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        double cx = player.getX();
        double cy = player.getY();
        double cz = player.getZ();

        // Bias eruption center slightly ahead of the wielder for responsive combat aiming
        Vec3 look = player.getLookAngle();
        double hLen = Math.hypot(look.x, look.z);
        double fwdX = hLen > 1.0E-5 ? look.x / hLen : 0.0;
        double fwdZ = hLen > 1.0E-5 ? look.z / hLen : 1.0;
        double focusX = cx + fwdX * 1.8;
        double focusZ = cz + fwdZ * 1.8;

        double radius = BossWeaponsV3Math.GOOMOTHER_ERUPTION_RADIUS;
        AABB fieldBox = new AABB(
                focusX - radius, cy - 3.0, focusZ - radius,
                focusX + radius, cy + 4.0, focusZ + radius
        );
        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                fieldBox,
                living -> isValidBossWeaponTarget(living, player)
        );

        int struck = 0;
        double maxDistSq = radius * radius;
        for (LivingEntity target : candidates) {
            double dx = target.getX() - focusX;
            double dz = target.getZ() - focusZ;
            if (dx * dx + dz * dz > maxDistSq || !player.hasLineOfSight(target)) {
                continue;
            }
            if (!target.hurtServer(
                    level,
                    level.damageSources().indirectMagic(player, player),
                    BossWeaponsV3Math.GOOMOTHER_ERUPTION_DAMAGE
            )) {
                continue;
            }
            // Maximum-tier Goo Coating (Tier V = amplifier 4!) + Slowness II + Poison II
            ModEffectsV2.applyBlackGooCoating(
                    target,
                    BossWeaponsV3Math.GOOMOTHER_ERUPTION_GOO_TICKS,
                    BossWeaponsV3Math.GOOMOTHER_MAX_GOO_AMPLIFIER
            );
            target.addEffect(
                    new MobEffectInstance(MobEffects.SLOWNESS, BossWeaponsV3Math.GOOMOTHER_ERUPTION_SLOWNESS_TICKS, 1, false, true, true),
                    player
            );
            target.addEffect(
                    new MobEffectInstance(MobEffects.POISON, BossWeaponsV3Math.GOOMOTHER_ERUPTION_POISON_TICKS, 1, false, true, true),
                    player
            );

            // Erupting ground tendril lift & mild inward brood snare
            double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            double scale = Math.max(0.20, 1.0 - Math.clamp(kbRes, 0.0, 1.0) * 0.70);
            Vec3 cur = target.getDeltaMovement();
            target.setDeltaMovement(cur.x * 0.30, Math.max(cur.y * 0.25, 0.46 * scale), cur.z * 0.30);
            syncVelocity(target);
            struck++;
        }

        // Hive lifesteal & brood absorption shield when targets are drained
        if (struck > 0) {
            float healAmount = BossWeaponsV3Math.computeHiveEruptionLifesteal(struck);
            if (healAmount > 0.0F && player.isAlive()) {
                player.heal(healAmount);
            }
            if (struck >= 2) {
                player.addEffect(new MobEffectInstance(
                        MobEffects.ABSORPTION,
                        BossWeaponsV3Math.GOOMOTHER_ABSORPTION_TICKS,
                        0,
                        false,
                        true,
                        true
                ));
            }
        }

        // Zero-GC 8 erupting subterranean ground tendril columns + siphon wisps
        if (level.hasNearbyAlivePlayer(focusX, cy, focusZ, 64.0)) {
            int tendrils = BossWeaponsV3Math.GOOMOTHER_TENDRIL_COUNT;
            for (int i = 0; i < tendrils; i++) {
                double ringR = (i & 1) == 0 ? 4.8 : 2.9;
                double tx = BossWeaponsV3Math.computeHiveTendrilX(focusX, i, ringR);
                double tz = BossWeaponsV3Math.computeHiveTendrilZ(focusZ, i, ringR);
                double ty = findGroundSurfaceY(level, tx, cy, tz);
                for (int h = 0; h < 5; h++) {
                    double py = ty + 0.22 + h * 0.48;
                    DustParticleOptions dust = (h == 4)
                            ? BROOD_CYAN_DUST
                            : ((h & 1) == 0 ? OBSIDIAN_GOO_DUST : HIVE_MAGENTA_DUST);
                    level.sendParticles(dust, tx, py, tz, 2, 0.14, 0.12, 0.14, 0.02);
                }
                if ((i & 1) == 0) {
                    level.sendParticles(ParticleTypes.WITCH, tx, ty + 1.6, tz, 2, 0.20, 0.25, 0.20, 0.03);
                }
            }
            if (struck > 0) {
                level.sendParticles(BROOD_CYAN_DUST, cx, cy + 1.1, cz, 8, 0.45, 0.45, 0.45, 0.04);
            }
        }

        // Gentle throttled subterranean tendril eruption & siphon SFX
        playThrottledWeaponSound(
                level,
                player,
                BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_ABILITY,
                BossWeaponIdsV3.ABILITY_SFX_COOLDOWN_TICKS,
                focusX, cy + 0.6, focusZ,
                ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(),
                0.82F,
                0.88F + level.getRandom().nextFloat() * 0.12F
        );
        if (struck > 0) {
            playAccentWeaponSound(
                    level,
                    cx, cy + 1.0, cz,
                    ModSoundsV2.GOO_HEAL_PULSE.get(),
                    0.62F,
                    1.08F
            );
        }

        damageWeapon(stack, player, hand, BossWeaponsV3Math.GOOMOTHER_DURABILITY_COST);
        player.getCooldowns().addCooldown(stack, BossWeaponsV3Math.GOOMOTHER_COOLDOWN_TICKS);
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
                "tooltip.latexcraft.v3_goomother_hive_blade.lore",
                "Living brood-blade grown from the Primordial Goo-Mother Hive's pulsing core."
        ).withStyle(ChatFormatting.DARK_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_goomother_hive_blade.ability",
                "Right-Click — Hive Tendril Eruption (5.5s CD): Erupts 8 ground tendrils applying max-tier Goo Coating V, Poison II & lifesteal."
        ).withStyle(ChatFormatting.LIGHT_PURPLE));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_goomother_hive_blade.passive",
                "Sweeping brood strikes drench foes in dense Black Goo and siphon vitality back to the wielder."
        ).withStyle(ChatFormatting.GRAY));
    }
}
