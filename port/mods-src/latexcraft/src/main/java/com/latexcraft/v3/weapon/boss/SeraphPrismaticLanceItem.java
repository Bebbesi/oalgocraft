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
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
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
import net.minecraft.world.phys.Vec3;

/**
 * Wave 2 Boss Weapon #5: Seraph's Prismatic Lance ({@code latexcraft:v3_seraph_prismatic_lance}).
 *
 * <p>Forged from {@code v3_seraph_prism_crown} + {@code aether_elastomer_ingot}:
 * <ul>
 *   <li><strong>Stats:</strong> {@code 13.0} attack damage, {@code 1.45} attack speed, {@code 2200}
 *       durability, {@code +1.75} lance reach, {@code 1.5s} shield disable, fireproof EPIC.</li>
 *   <li><strong>Right-Click — Aerial Lunge &amp; Prismatic Shard Fan (4.5s CD):</strong> launches
 *       the wielder into a soaring aerial seraphic lunge with Slow Falling while fanning 5
 *       solid-clipped radiant crystal shard rays ({@code -32°..+32°}, 13.5m) with stacking
 *       multi-shard damage.</li>
 * </ul>
 */
public final class SeraphPrismaticLanceItem extends BossWeaponV3BaseItem {

    public static final Identifier REACH_MODIFIER_ID =
            BossWeaponIdsV3.id("v3_seraph_prismatic_lance_reach");

    private static final DustParticleOptions PRISM_CYAN_DUST =
            new DustParticleOptions(BossWeaponsV3Math.SERAPH_PRISM_CYAN_RGB, 1.22F);
    private static final DustParticleOptions PRISM_ROSE_DUST =
            new DustParticleOptions(BossWeaponsV3Math.SERAPH_PRISM_ROSE_RGB, 1.20F);
    private static final DustParticleOptions PRISM_GOLD_DUST =
            new DustParticleOptions(BossWeaponsV3Math.SERAPH_PRISM_GOLD_RGB, 1.15F);
    private static final DustParticleOptions PRISM_VIOLET_DUST =
            new DustParticleOptions(BossWeaponsV3Math.SERAPH_PRISM_VIOLET_RGB, 1.18F);

    public SeraphPrismaticLanceItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return applyBossWeaponProperties(
                properties,
                BossWeaponsV3Math.SERAPH_DURABILITY,
                BossWeaponsV3Math.SERAPH_ATTACK_DAMAGE_MOD,
                BossWeaponsV3Math.SERAPH_ATTACK_SPEED_MOD,
                createAttributes(),
                BossWeaponsV3Math.SERAPH_SHIELD_DISABLE_SECONDS
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                BossWeaponsV3Math.SERAPH_ATTACK_DAMAGE_MOD,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                BossWeaponsV3Math.SERAPH_ATTACK_SPEED_MOD,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                BossWeaponsV3Math.SERAPH_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public float getAttackDamageBonus(Entity target, float damage, DamageSource damageSource) {
        if (damageSource != null && damageSource.getEntity() instanceof LivingEntity attacker && !attacker.onGround()) {
            return BossWeaponsV3Math.SERAPH_AIRBORNE_MELEE_BONUS;
        }
        return 0.0F;
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (!(attacker.level() instanceof ServerLevel serverLevel) || !target.isAlive()) {
            return;
        }
        target.addEffect(
                new MobEffectInstance(MobEffects.GLOWING, BossWeaponsV3Math.SERAPH_MELEE_GLOWING_TICKS, 0),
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
                ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(),
                0.62F,
                1.24F + serverLevel.getRandom().nextFloat() * 0.14F
        );
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(PRISM_CYAN_DUST, target.getX(), midY, target.getZ(), 4, 0.25, 0.24, 0.25, 0.04);
        serverLevel.sendParticles(PRISM_ROSE_DUST, target.getX(), midY + 0.12, target.getZ(), 3, 0.22, 0.20, 0.22, 0.03);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            performAerialLungeAndShardFan(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performAerialLungeAndShardFan(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        Vec3 eye = player.getEyePosition();
        Vec3 look = player.getLookAngle().normalize();
        double ox = eye.x;
        double oy = eye.y - 0.14;
        double oz = eye.z;

        // 1. Aerial seraphic lunge + graceful Slow Falling (blocked only if caged or mounted)
        if (!ModEffectsV2.isRubberCaged(player) && !player.isPassenger()) {
            BossWeaponsV3Math.MotionVec lunge =
                    BossWeaponsV3Math.computeSeraphAerialLunge(look.x, look.y, look.z);
            player.setDeltaMovement(lunge.x(), lunge.y(), lunge.z());
            player.resetFallDistance();
            syncVelocity(player);
            player.addEffect(new MobEffectInstance(
                    MobEffects.SLOW_FALLING,
                    BossWeaponsV3Math.SERAPH_SLOW_FALL_TICKS,
                    0,
                    false,
                    true,
                    true
            ));
        }

        // 2. Compute 5 diverging radiant prismatic shard rays (-32, -16, 0, +16, +32 deg)
        double[] angles = BossWeaponsV3Math.SERAPH_SHARD_FAN_ANGLES_RAD;
        int rayCount = angles.length;
        double[] dirX = new double[rayCount];
        double[] dirY = new double[rayCount];
        double[] dirZ = new double[rayCount];
        double[] clippedLen = new double[rayCount];
        double maxRange = BossWeaponsV3Math.SERAPH_SHARD_RANGE;

        for (int r = 0; r < rayCount; r++) {
            double cos = Math.cos(angles[r]);
            double sin = Math.sin(angles[r]);
            double dx = look.x * cos - look.z * sin;
            double dy = look.y;
            double dz = look.x * sin + look.z * cos;
            double invLen = 1.0 / Math.max(1.0E-5, Math.sqrt(dx * dx + dy * dy + dz * dz));
            dirX[r] = dx * invLen;
            dirY[r] = dy * invLen;
            dirZ[r] = dz * invLen;
            clippedLen[r] = traceSolidRayLength(level, ox, oy, oz, dirX[r], dirY[r], dirZ[r], maxRange, 0.65);
        }

        AABB fanBox = new AABB(
                ox - maxRange, oy - 4.5, oz - maxRange,
                ox + maxRange, oy + 4.5, oz + maxRange
        );
        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                fanBox,
                living -> isValidBossWeaponTarget(living, player)
        );

        for (LivingEntity target : candidates) {
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * 0.5;
            double tz = target.getZ();
            double halfW = target.getBbWidth() * 0.5;

            int shardHits = 0;
            for (int r = 0; r < rayCount; r++) {
                if (BossWeaponsV3Math.isTargetInShardRay(
                        ox, oy, oz, dirX[r], dirY[r], dirZ[r], clippedLen[r], tx, ty, tz, halfW)) {
                    shardHits++;
                }
            }
            if (shardHits == 0) {
                continue;
            }
            float dmg = BossWeaponsV3Math.computePrismaticShardDamage(shardHits);
            if (!target.hurtServer(level, level.damageSources().indirectMagic(player, player), dmg)) {
                continue;
            }
            target.addEffect(
                    new MobEffectInstance(MobEffects.GLOWING, BossWeaponsV3Math.SERAPH_SHARD_GLOWING_TICKS, 0, false, true, true),
                    player
            );
            target.addEffect(
                    new MobEffectInstance(MobEffects.SLOWNESS, BossWeaponsV3Math.SERAPH_SHARD_SLOWNESS_TICKS, 0, false, true, true),
                    player
            );
            double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            double push = 0.52 * Math.max(0.25, 1.0 - Math.clamp(kbRes, 0.0, 1.0) * 0.70);
            Vec3 cur = target.getDeltaMovement();
            target.setDeltaMovement(cur.x * 0.35 + look.x * push, Math.max(cur.y, 0.22), cur.z * 0.35 + look.z * push);
            syncVelocity(target);
        }

        // 3. Zero-GC 5-ray prismatic crystal shard fan + radiant wing burst particles
        if (level.hasNearbyAlivePlayer(ox, oy, oz, 64.0)) {
            for (int r = 0; r < rayCount; r++) {
                DustParticleOptions dust = switch (r % 4) {
                    case 0 -> PRISM_CYAN_DUST;
                    case 1 -> PRISM_ROSE_DUST;
                    case 2 -> PRISM_GOLD_DUST;
                    default -> PRISM_VIOLET_DUST;
                };
                double len = clippedLen[r];
                int steps = Math.max(4, Math.min(12, (int) Math.ceil(len * 0.9)));
                for (int s = 1; s <= steps; s++) {
                    double dist = (len * s) / steps;
                    double px = ox + dirX[r] * dist;
                    double py = oy + dirY[r] * dist;
                    double pz = oz + dirZ[r] * dist;
                    level.sendParticles(dust, px, py, pz, 1, 0.05, 0.05, 0.05, 0.01);
                    if (s == steps || (s % 4 == 0)) {
                        level.sendParticles(ParticleTypes.END_ROD, px, py, pz, 1, 0.04, 0.04, 0.04, 0.02);
                    }
                }
            }
        }

        // 4. Gentle throttled seraphic dash & prismatic resonance SFX
        playThrottledWeaponSound(
                level,
                player,
                BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_ABILITY,
                BossWeaponIdsV3.ABILITY_SFX_COOLDOWN_TICKS,
                ox, oy, oz,
                ModSoundsV2.V3_SERAPH_DASH.get(),
                0.80F,
                1.12F + level.getRandom().nextFloat() * 0.12F
        );
        playAccentWeaponSound(
                level,
                ox, oy, oz,
                ModSoundsV2.V6_MATRIARCH_BEAM.get(),
                0.68F,
                1.18F
        );

        damageWeapon(stack, player, hand, BossWeaponsV3Math.SERAPH_DURABILITY_COST);
        player.getCooldowns().addCooldown(stack, BossWeaponsV3Math.SERAPH_COOLDOWN_TICKS);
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
                "tooltip.latexcraft.v3_seraph_prismatic_lance.lore",
                "Iridescent sky-lance crystallized from the Prismatic Resin Seraph's radiant crown."
        ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_seraph_prismatic_lance.ability",
                "Right-Click — Aerial Prismatic Lunge (4.5s CD): Soars forward with Slow Falling while fanning 5 piercing crystal shard rays."
        ).withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_seraph_prismatic_lance.passive",
                "Extended 4.75-block cavalry reach; airborne thrusts deal bonus radiant magic damage."
        ).withStyle(ChatFormatting.GRAY));
    }
}
