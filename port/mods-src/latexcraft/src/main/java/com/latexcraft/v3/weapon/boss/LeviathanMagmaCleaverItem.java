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
 * Wave 2 Boss Weapon #1: Leviathan's Magma Cleaver ({@code latexcraft:v3_leviathan_magma_cleaver}).
 *
 * <p>Forged from {@code v3_obsidian_leviathan_heart} + {@code aether_elastomer_ingot}:
 * <ul>
 *   <li><strong>Stats:</strong> {@code 14.0} attack damage, {@code 1.15} attack speed, {@code 2250}
 *       durability, {@code +0.75} reach, {@code +1.20} knockback, {@code 3.0s} shield disable,
 *       fireproof EPIC.</li>
 *   <li><strong>Right-Click — Molten Caldera Fissure (5.5s CD):</strong> tears a 14-block
 *       terrain-hugging volcanic molten-latex fissure line ahead, erupting 10 lava-latex vents
 *       that ignite, coat foes in molten black-latex goo, and launch them upward.</li>
 * </ul>
 */
public final class LeviathanMagmaCleaverItem extends BossWeaponV3BaseItem {

    public static final Identifier REACH_MODIFIER_ID =
            BossWeaponIdsV3.id("v3_leviathan_magma_cleaver_reach");
    public static final Identifier KNOCKBACK_MODIFIER_ID =
            BossWeaponIdsV3.id("v3_leviathan_magma_cleaver_knockback");

    private static final DustParticleOptions MAGMA_DUST =
            new DustParticleOptions(BossWeaponsV3Math.LEVIATHAN_MAGMA_RGB, 1.38F);
    private static final DustParticleOptions EMBER_DUST =
            new DustParticleOptions(BossWeaponsV3Math.LEVIATHAN_EMBER_RGB, 1.15F);
    private static final DustParticleOptions OBSIDIAN_DUST =
            new DustParticleOptions(BossWeaponsV3Math.LEVIATHAN_OBSIDIAN_RGB, 1.25F);

    public LeviathanMagmaCleaverItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return applyBossWeaponProperties(
                properties,
                BossWeaponsV3Math.LEVIATHAN_DURABILITY,
                BossWeaponsV3Math.LEVIATHAN_ATTACK_DAMAGE_MOD,
                BossWeaponsV3Math.LEVIATHAN_ATTACK_SPEED_MOD,
                createAttributes(),
                BossWeaponsV3Math.LEVIATHAN_SHIELD_DISABLE_SECONDS
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                BossWeaponsV3Math.LEVIATHAN_ATTACK_DAMAGE_MOD,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                BossWeaponsV3Math.LEVIATHAN_ATTACK_SPEED_MOD,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                BossWeaponsV3Math.LEVIATHAN_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_KNOCKBACK,
                        new AttributeModifier(
                                KNOCKBACK_MODIFIER_ID,
                                BossWeaponsV3Math.LEVIATHAN_KNOCKBACK_BONUS,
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
        // Ignited + Black Goo triggers V3's glowing Molten Crimson-Black Latex visual coating!
        target.igniteForSeconds(BossWeaponsV3Math.LEVIATHAN_MELEE_IGNITE_SECONDS);
        ModEffectsV2.applyBlackGooCoating(
                target,
                BossWeaponsV3Math.LEVIATHAN_MELEE_GOO_TICKS,
                BossWeaponsV3Math.LEVIATHAN_MELEE_GOO_AMP
        );
        playThrottledWeaponSound(
                serverLevel,
                attacker,
                BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_MELEE,
                BossWeaponIdsV3.MELEE_SFX_COOLDOWN_TICKS,
                target.getX(),
                target.getY(),
                target.getZ(),
                ModSoundsV2.V9_MAGMA_SALAMANDER_HISS.get(),
                0.62F,
                0.90F + serverLevel.getRandom().nextFloat() * 0.14F
        );
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(MAGMA_DUST, target.getX(), midY, target.getZ(), 5, 0.28, 0.24, 0.28, 0.04);
        serverLevel.sendParticles(ParticleTypes.FLAME, target.getX(), midY, target.getZ(), 4, 0.24, 0.20, 0.24, 0.04);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            unleashMoltenFissure(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void unleashMoltenFissure(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        double ox = player.getX();
        double oy = player.getY();
        double oz = player.getZ();

        Vec3 look = player.getLookAngle();
        double horizLen = Math.hypot(look.x, look.z);
        double fwdX;
        double fwdZ;
        if (horizLen < 1.0E-5) {
            double yawRad = Math.toRadians(player.getYRot());
            fwdX = -Math.sin(yawRad);
            fwdZ = Math.cos(yawRad);
        } else {
            fwdX = look.x / horizLen;
            fwdZ = look.z / horizLen;
        }

        double maxLen = BossWeaponsV3Math.LEVIATHAN_FISSURE_LENGTH;
        double fissureLen = traceSolidRayLength(level, ox, oy + 1.0, oz, fwdX, 0.0, fwdZ, maxLen, 0.65);

        double endX = ox + fwdX * fissureLen;
        double endZ = oz + fwdZ * fissureLen;
        double pad = BossWeaponsV3Math.LEVIATHAN_FISSURE_HALF_WIDTH + 1.25;
        AABB searchBox = new AABB(
                Math.min(ox, endX) - pad,
                oy - BossWeaponsV3Math.LEVIATHAN_FISSURE_MAX_VERT_DELTA,
                Math.min(oz, endZ) - pad,
                Math.max(ox, endX) + pad,
                oy + BossWeaponsV3Math.LEVIATHAN_FISSURE_MAX_VERT_DELTA + 1.5,
                Math.max(oz, endZ) + pad
        );

        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                searchBox,
                living -> isValidBossWeaponTarget(living, player)
        );

        for (LivingEntity target : candidates) {
            double tx = target.getX();
            double ty = target.getY();
            double tz = target.getZ();
            if (!BossWeaponsV3Math.isTargetInMoltenFissure(
                    ox, oy, oz, fwdX, fwdZ, fissureLen, tx, ty, tz, target.getBbWidth() * 0.5)) {
                continue;
            }
            if (!player.hasLineOfSight(target)) {
                continue;
            }
            double along = (tx - ox) * fwdX + (tz - oz) * fwdZ;
            float damage = BossWeaponsV3Math.computeMoltenFissureDamage(along, maxLen);
            if (damage <= 0.0F) {
                continue;
            }
            if (!target.hurtServer(level, level.damageSources().playerAttack(player), damage)) {
                continue;
            }
            target.igniteForSeconds(BossWeaponsV3Math.LEVIATHAN_FISSURE_IGNITE_SECONDS);
            ModEffectsV2.applyBlackGooCoating(
                    target,
                    BossWeaponsV3Math.LEVIATHAN_FISSURE_GOO_TICKS,
                    BossWeaponsV3Math.LEVIATHAN_FISSURE_GOO_AMP
            );
            target.addEffect(
                    new MobEffectInstance(
                            MobEffects.SLOWNESS,
                            BossWeaponsV3Math.LEVIATHAN_FISSURE_SLOWNESS_TICKS,
                            1,
                            false,
                            true,
                            true
                    ),
                    player
            );

            double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            double lift = 0.56 * Math.max(0.25, 1.0 - Math.clamp(kbRes, 0.0, 1.0) * 0.70);
            double push = 0.42 * Math.max(0.25, 1.0 - Math.clamp(kbRes, 0.0, 1.0) * 0.70);
            Vec3 cur = target.getDeltaMovement();
            target.setDeltaMovement(cur.x * 0.30 + fwdX * push, Math.max(cur.y * 0.25, lift), cur.z * 0.30 + fwdZ * push);
            syncVelocity(target);
        }

        // Zero-GC terrain-hugging volcanic molten-latex fissure eruption vents
        if (level.hasNearbyAlivePlayer(ox, oy, oz, 64.0)) {
            int vents = BossWeaponsV3Math.LEVIATHAN_FISSURE_VENT_COUNT;
            double sideX = -fwdZ;
            double sideZ = fwdX;
            for (int i = 1; i <= vents; i++) {
                double dist = (fissureLen * i) / vents;
                double vx = ox + fwdX * dist;
                double vz = oz + fwdZ * dist;
                double vy = findGroundSurfaceY(level, vx, oy, vz);
                level.sendParticles(MAGMA_DUST, vx, vy + 0.35, vz, 3, 0.32, 0.40, 0.32, 0.05);
                level.sendParticles(OBSIDIAN_DUST, vx + sideX * 0.7, vy + 0.20, vz + sideZ * 0.7, 1, 0.14, 0.18, 0.14, 0.02);
                level.sendParticles(OBSIDIAN_DUST, vx - sideX * 0.7, vy + 0.20, vz - sideZ * 0.7, 1, 0.14, 0.18, 0.14, 0.02);
                if ((i & 1) == 0) {
                    level.sendParticles(EMBER_DUST, vx, vy + 0.90, vz, 2, 0.22, 0.32, 0.22, 0.06);
                    level.sendParticles(ParticleTypes.LAVA, vx, vy + 0.40, vz, 2, 0.18, 0.30, 0.18, 0.08);
                    level.sendParticles(ParticleTypes.FLAME, vx, vy + 0.55, vz, 2, 0.24, 0.25, 0.24, 0.04);
                }
            }
        }

        // Gentle throttled volcanic eruption SFX
        playThrottledWeaponSound(
                level,
                player,
                BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_ABILITY,
                BossWeaponIdsV3.ABILITY_SFX_COOLDOWN_TICKS,
                ox, oy + 0.6, oz,
                ModSoundsV2.V5_COLOSSUS_SLAM.get(),
                0.84F,
                0.84F + level.getRandom().nextFloat() * 0.12F
        );
        playAccentWeaponSound(
                level,
                ox + fwdX * 4.0, oy + 0.6, oz + fwdZ * 4.0,
                ModSoundsV2.V9_MAGMA_SALAMANDER_HISS.get(),
                0.62F,
                0.92F
        );

        damageWeapon(stack, player, hand, BossWeaponsV3Math.LEVIATHAN_DURABILITY_COST);
        player.getCooldowns().addCooldown(stack, BossWeaponsV3Math.LEVIATHAN_COOLDOWN_TICKS);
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
                "tooltip.latexcraft.v3_leviathan_magma_cleaver.lore",
                "Forged from the Obsidian Latex Leviathan's burning heart and Aether-Elastomer steel."
        ).withStyle(ChatFormatting.GOLD, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_leviathan_magma_cleaver.ability",
                "Right-Click — Molten Caldera Fissure (5.5s CD): Tears a 14m volcanic molten-latex fissure line launching & scorching foes."
        ).withStyle(ChatFormatting.RED));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_leviathan_magma_cleaver.passive",
                "Disables shields for 3s; melee strikes sear enemies in glowing molten black-latex coating."
        ).withStyle(ChatFormatting.GRAY));
    }
}
