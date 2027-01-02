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
import net.minecraft.world.phys.Vec3;

/**
 * Wave 2 Boss Weapon #2: Inquisitor's Judgment Halberd
 * ({@code latexcraft:v3_inquisitor_judgment_halberd}).
 *
 * <p>Forged from {@code v3_inquisitor_seal_relic} + {@code aether_elastomer_ingot}:
 * <ul>
 *   <li><strong>Stats:</strong> {@code 13.5} attack damage, {@code 1.30} attack speed, {@code 2200}
 *       durability, {@code +1.50} reach, {@code +0.40} sweeping, {@code 2.0s} shield disable,
 *       fireproof EPIC.</li>
 *   <li><strong>Right-Click — Binding Stakes &amp; Crimson Halo (6.0s CD):</strong> summons a
 *       6-stake steel-rubber binding perimeter around the wielder that tethers hostiles via
 *       {@code rubber_bound} and detonates a sweeping 7.0m crimson judgment halo burst.</li>
 * </ul>
 */
public final class InquisitorJudgmentHalberdItem extends BossWeaponV3BaseItem {

    public static final Identifier REACH_MODIFIER_ID =
            BossWeaponIdsV3.id("v3_inquisitor_judgment_halberd_reach");
    public static final Identifier SWEEP_MODIFIER_ID =
            BossWeaponIdsV3.id("v3_inquisitor_judgment_halberd_sweep");

    private static final DustParticleOptions CRIMSON_HALO_DUST =
            new DustParticleOptions(BossWeaponsV3Math.INQUISITOR_CRIMSON_RGB, 1.35F);
    private static final DustParticleOptions SEAL_GOLD_DUST =
            new DustParticleOptions(BossWeaponsV3Math.INQUISITOR_GOLD_RGB, 1.15F);
    private static final DustParticleOptions STAKE_STEEL_DUST =
            new DustParticleOptions(BossWeaponsV3Math.INQUISITOR_STEEL_RUBBER_RGB, 1.25F);

    public InquisitorJudgmentHalberdItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return applyBossWeaponProperties(
                properties,
                BossWeaponsV3Math.INQUISITOR_DURABILITY,
                BossWeaponsV3Math.INQUISITOR_ATTACK_DAMAGE_MOD,
                BossWeaponsV3Math.INQUISITOR_ATTACK_SPEED_MOD,
                createAttributes(),
                BossWeaponsV3Math.INQUISITOR_SHIELD_DISABLE_SECONDS
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                BossWeaponsV3Math.INQUISITOR_ATTACK_DAMAGE_MOD,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                BossWeaponsV3Math.INQUISITOR_ATTACK_SPEED_MOD,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                BossWeaponsV3Math.INQUISITOR_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.SWEEPING_DAMAGE_RATIO,
                        new AttributeModifier(
                                SWEEP_MODIFIER_ID,
                                BossWeaponsV3Math.INQUISITOR_SWEEP_BONUS,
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
                new MobEffectInstance(MobEffects.WEAKNESS, BossWeaponsV3Math.INQUISITOR_MELEE_WEAKNESS_TICKS, 0),
                attacker
        );
        target.addEffect(
                new MobEffectInstance(MobEffects.SLOWNESS, BossWeaponsV3Math.INQUISITOR_MELEE_SLOWNESS_TICKS, 0),
                attacker
        );
        playThrottledWeaponSound(
                serverLevel,
                attacker,
                BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_MELEE,
                BossWeaponIdsV3.MELEE_SFX_COOLDOWN_TICKS,
                target.getX(),
                target.getY(),
                target.getZ(),
                ModSoundsV2.V6_MANTIS_SLASH.get(),
                0.64F,
                0.92F + serverLevel.getRandom().nextFloat() * 0.14F
        );
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(CRIMSON_HALO_DUST, target.getX(), midY, target.getZ(), 5, 0.28, 0.22, 0.28, 0.04);
        serverLevel.sendParticles(SEAL_GOLD_DUST, target.getX(), midY + 0.15, target.getZ(), 3, 0.22, 0.18, 0.22, 0.03);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            summonBindingStakesAndHalo(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void summonBindingStakesAndHalo(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        double cx = player.getX();
        double cy = player.getY();
        double cz = player.getZ();
        double baseYawRad = Math.toRadians(player.getYRot());

        // Precompute the 6 steel-rubber stake anchor positions on the perimeter (stack-local primitives)
        int stakeCount = BossWeaponsV3Math.INQUISITOR_STAKE_COUNT;
        double[] stakeX = new double[stakeCount];
        double[] stakeY = new double[stakeCount];
        double[] stakeZ = new double[stakeCount];
        for (int i = 0; i < stakeCount; i++) {
            stakeX[i] = BossWeaponsV3Math.computeStakeX(cx, i, baseYawRad);
            stakeZ[i] = BossWeaponsV3Math.computeStakeZ(cz, i, baseYawRad);
            stakeY[i] = findGroundSurfaceY(level, stakeX[i], cy, stakeZ[i]);
        }

        double burstR = BossWeaponsV3Math.INQUISITOR_HALO_BURST_RADIUS;
        AABB area = new AABB(
                cx - burstR, cy - 2.8, cz - burstR,
                cx + burstR, cy + 4.2, cz + burstR
        );
        List<LivingEntity> targets = level.getEntitiesOfClass(
                LivingEntity.class,
                area,
                living -> isValidBossWeaponTarget(living, player)
        );

        for (LivingEntity target : targets) {
            double hDist = Math.hypot(target.getX() - cx, target.getZ() - cz);
            float dmg = BossWeaponsV3Math.computeJudgmentHaloDamage(hDist);
            if (dmg <= 0.0F || !player.hasLineOfSight(target)) {
                continue;
            }
            if (!target.hurtServer(level, level.damageSources().indirectMagic(player, player), dmg)) {
                continue;
            }

            // Anchor the condemned foe to the nearest summoned steel-rubber stake!
            int nearest = 0;
            double bestDistSq = Double.MAX_VALUE;
            for (int i = 0; i < stakeCount; i++) {
                double dx = target.getX() - stakeX[i];
                double dz = target.getZ() - stakeZ[i];
                double dSq = dx * dx + dz * dz;
                if (dSq < bestDistSq) {
                    bestDistSq = dSq;
                    nearest = i;
                }
            }
            Vec3 stakeAnchor = new Vec3(
                    (target.getX() + stakeX[nearest]) * 0.5,
                    target.getY(),
                    (target.getZ() + stakeZ[nearest]) * 0.5
            );
            ModEffectsV2.applyRubberBound(
                    target,
                    BossWeaponsV3Math.INQUISITOR_BOUND_TICKS,
                    BossWeaponsV3Math.INQUISITOR_BOUND_AMP,
                    stakeAnchor
            );
            target.addEffect(
                    new MobEffectInstance(MobEffects.SLOWNESS, BossWeaponsV3Math.INQUISITOR_SLOWNESS_TICKS, 1, false, true, true),
                    player
            );
            target.addEffect(
                    new MobEffectInstance(MobEffects.GLOWING, BossWeaponsV3Math.INQUISITOR_GLOWING_TICKS, 0, false, true, true),
                    player
            );
        }

        // Zero-GC 6 binding stake pillars + crimson-gold halo burst ring
        if (level.hasNearbyAlivePlayer(cx, cy, cz, 64.0)) {
            for (int i = 0; i < stakeCount; i++) {
                double sx = stakeX[i];
                double sy = stakeY[i];
                double sz = stakeZ[i];
                for (int h = 0; h < 4; h++) {
                    level.sendParticles(STAKE_STEEL_DUST, sx, sy + 0.25 + h * 0.45, sz, 2, 0.08, 0.12, 0.08, 0.01);
                }
                level.sendParticles(SEAL_GOLD_DUST, sx, sy + 1.95, sz, 2, 0.10, 0.10, 0.10, 0.02);
                // Tether line linking adjacent stakes around the judgment sanctum
                int next = (i + 1) % stakeCount;
                for (int s = 1; s <= 3; s++) {
                    double t = s / 4.0;
                    double lx = sx + (stakeX[next] - sx) * t;
                    double ly = sy + (stakeY[next] - sy) * t + 1.05;
                    double lz = sz + (stakeZ[next] - sz) * t;
                    level.sendParticles(CRIMSON_HALO_DUST, lx, ly, lz, 1, 0.05, 0.05, 0.05, 0.01);
                }
            }
            // Radiant overhead Crimson Judgment Halo ring
            int haloPts = 18;
            for (int p = 0; p < haloPts; p++) {
                double ang = (Mth.TWO_PI * p) / haloPts;
                double hx = cx + Math.cos(ang) * 4.2;
                double hz = cz + Math.sin(ang) * 4.2;
                level.sendParticles(
                        (p % 3 == 0) ? SEAL_GOLD_DUST : CRIMSON_HALO_DUST,
                        hx, cy + 1.85, hz,
                        1, 0.08, 0.08, 0.08, 0.03
                );
                if (p % 3 == 0) {
                    level.sendParticles(ParticleTypes.CRIMSON_SPORE, hx, cy + 1.40, hz, 2, 0.16, 0.20, 0.16, 0.03);
                }
            }
        }

        // Gentle throttled cathedral stake & crimson halo SFX
        playThrottledWeaponSound(
                level,
                player,
                BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_ABILITY,
                BossWeaponIdsV3.ABILITY_SFX_COOLDOWN_TICKS,
                cx, cy + 0.8, cz,
                ModSoundsV2.ROPE_STAKE_PLANT.get(),
                0.80F,
                0.90F + level.getRandom().nextFloat() * 0.12F
        );
        playAccentWeaponSound(
                level,
                cx, cy + 1.4, cz,
                ModSoundsV2.V5_ALTAR_RITUAL.get(),
                0.66F,
                1.14F
        );

        damageWeapon(stack, player, hand, BossWeaponsV3Math.INQUISITOR_DURABILITY_COST);
        player.getCooldowns().addCooldown(stack, BossWeaponsV3Math.INQUISITOR_COOLDOWN_TICKS);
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
                "tooltip.latexcraft.v3_inquisitor_judgment_halberd.lore",
                "Sanctified polearm forged from the Arch-Zealot High Inquisitor's crimson seal relic."
        ).withStyle(ChatFormatting.DARK_RED, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_inquisitor_judgment_halberd.ability",
                "Right-Click — Binding Stakes & Crimson Halo (6s CD): Summons 6 steel-rubber stakes that tether foes & detonate a 7m crimson burst."
        ).withStyle(ChatFormatting.RED));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_inquisitor_judgment_halberd.passive",
                "Extended 4.5-block polearm reach; sweeping strikes afflict foes with Weakness & snare."
        ).withStyle(ChatFormatting.GRAY));
    }
}
