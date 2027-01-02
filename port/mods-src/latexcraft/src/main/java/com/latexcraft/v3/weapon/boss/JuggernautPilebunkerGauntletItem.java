package com.latexcraft.v3.weapon.boss;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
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
 * Wave 2 Boss Weapon #4: Juggernaut's Pilebunker Gauntlet
 * ({@code latexcraft:v3_juggernaut_pilebunker_gauntlet}).
 *
 * <p>Forged from {@code v3_juggernaut_reactor_core} + {@code aether_elastomer_ingot}:
 * <ul>
 *   <li><strong>Stats:</strong> {@code 15.0} attack damage, {@code 1.05} attack speed, {@code 2400}
 *       durability, {@code +2.0} knockback, {@code +2.0} mainhand armor, {@code 5.0s} shield
 *       disable, fireproof EPIC.</li>
 *   <li><strong>Right-Click — Hydraulic Rocket-Punch Shockwave (5.5s CD):</strong> launches a
 *       collision-safe forward hydraulic surge and blasts a 6.5m industrial shockwave cone with
 *       massive armor-shatter damage (scaling directly with enemy Armor + Toughness), staggering
 *       and hurling foes backward.</li>
 * </ul>
 */
public final class JuggernautPilebunkerGauntletItem extends BossWeaponV3BaseItem {

    public static final Identifier KNOCKBACK_MODIFIER_ID =
            BossWeaponIdsV3.id("v3_juggernaut_pilebunker_gauntlet_knockback");
    public static final Identifier ARMOR_MODIFIER_ID =
            BossWeaponIdsV3.id("v3_juggernaut_pilebunker_gauntlet_armor");

    private static final ThreadLocal<BlockPos.MutableBlockPos> LUNGE_PROBE =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private static final DustParticleOptions FURNACE_AMBER_DUST =
            new DustParticleOptions(BossWeaponsV3Math.JUGGERNAUT_FURNACE_AMBER_RGB, 1.35F);
    private static final DustParticleOptions GUNMETAL_DUST =
            new DustParticleOptions(BossWeaponsV3Math.JUGGERNAUT_GUNMETAL_RGB, 1.25F);
    private static final DustParticleOptions SPARK_GOLD_DUST =
            new DustParticleOptions(BossWeaponsV3Math.JUGGERNAUT_SPARK_GOLD_RGB, 1.12F);

    public JuggernautPilebunkerGauntletItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return applyBossWeaponProperties(
                properties,
                BossWeaponsV3Math.JUGGERNAUT_DURABILITY,
                BossWeaponsV3Math.JUGGERNAUT_ATTACK_DAMAGE_MOD,
                BossWeaponsV3Math.JUGGERNAUT_ATTACK_SPEED_MOD,
                createAttributes(),
                BossWeaponsV3Math.JUGGERNAUT_SHIELD_DISABLE_SECONDS
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                BossWeaponsV3Math.JUGGERNAUT_ATTACK_DAMAGE_MOD,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                BossWeaponsV3Math.JUGGERNAUT_ATTACK_SPEED_MOD,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_KNOCKBACK,
                        new AttributeModifier(
                                KNOCKBACK_MODIFIER_ID,
                                BossWeaponsV3Math.JUGGERNAUT_KNOCKBACK_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ARMOR,
                        new AttributeModifier(
                                ARMOR_MODIFIER_ID,
                                BossWeaponsV3Math.JUGGERNAUT_ARMOR_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (!(attacker.level() instanceof ServerLevel serverLevel) || !target.isAlive()) {
            return;
        }
        // Hydraulic pilebunker punch deals bonus armor-shatter pierce damage against armored targets
        double armor = target.getAttributeValue(Attributes.ARMOR);
        double toughness = target.getAttributeValue(Attributes.ARMOR_TOUGHNESS);
        float shatter = BossWeaponsV3Math.computeArmorShatterBonus(
                armor, toughness, BossWeaponsV3Math.JUGGERNAUT_MELEE_SHATTER_CAP);
        if (shatter >= 0.5F) {
            int savedInvuln = target.getInvulnerableTime();
            target.setInvulnerableTime(0);
            target.hurtServer(
                    serverLevel,
                    serverLevel.damageSources().indirectMagic(attacker, attacker),
                    shatter
            );
            target.setInvulnerableTime(savedInvuln);
        }

        playThrottledWeaponSound(
                serverLevel,
                attacker,
                BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_MELEE,
                BossWeaponIdsV3.MELEE_SFX_COOLDOWN_TICKS,
                target.getX(),
                target.getY(),
                target.getZ(),
                ModSoundsV2.GRATE_CLANK.get(),
                0.68F,
                0.78F + serverLevel.getRandom().nextFloat() * 0.14F
        );
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(FURNACE_AMBER_DUST, target.getX(), midY, target.getZ(), 5, 0.28, 0.24, 0.28, 0.05);
        serverLevel.sendParticles(ParticleTypes.CRIT, target.getX(), midY, target.getZ(), 6, 0.25, 0.25, 0.25, 0.08);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            performRocketPunchShockwave(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performRocketPunchShockwave(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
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

        double ox = player.getX();
        double oy = player.getY();
        double oz = player.getZ();

        // 1. Collision-, chunk-, and worldborder-safe hydraulic rocket-punch lunge (blocked if caged/mounted)
        if (!ModEffectsV2.isRubberCaged(player) && !player.isPassenger()) {
            double safeDist = findSafeRocketLungeDistance(level, player, ox, oy, oz, fwdX, fwdZ);
            if (safeDist >= 0.6) {
                double destX = ox + fwdX * safeDist;
                double destZ = oz + fwdZ * safeDist;
                player.teleportTo(destX, oy, destZ);
                player.resetFallDistance();
                ox = destX;
                oz = destZ;
            }
            // Brief forward momentum follow-through
            Vec3 cur = player.getDeltaMovement();
            player.setDeltaMovement(cur.x * 0.25 + fwdX * 0.55, Math.max(cur.y, 0.14), cur.z * 0.25 + fwdZ * 0.55);
            syncVelocity(player);
        }

        // 2. Blast 6.5m forward hydraulic shockwave cone + 3.8m impact sphere with huge armor-shatter!
        double range = BossWeaponsV3Math.JUGGERNAUT_CONE_RANGE;
        AABB blastBox = new AABB(
                ox - range, oy - 2.6, oz - range,
                ox + range, oy + 3.6, oz + range
        );
        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                blastBox,
                living -> isValidBossWeaponTarget(living, player)
        );

        for (LivingEntity target : candidates) {
            double tx = target.getX();
            double ty = target.getY();
            double tz = target.getZ();
            if (!BossWeaponsV3Math.isTargetInPilebunkerShockwave(ox, oy, oz, fwdX, fwdZ, tx, ty, tz)) {
                continue;
            }
            if (!player.hasLineOfSight(target)) {
                continue;
            }
            double armor = target.getAttributeValue(Attributes.ARMOR);
            double toughness = target.getAttributeValue(Attributes.ARMOR_TOUGHNESS);
            float shatterBonus = BossWeaponsV3Math.computeArmorShatterBonus(
                    armor, toughness, BossWeaponsV3Math.JUGGERNAUT_ABILITY_SHATTER_CAP);
            float totalDmg = BossWeaponsV3Math.JUGGERNAUT_SHOCKWAVE_BASE_DAMAGE + shatterBonus;

            // Armor-piercing shockwave impact
            if (!target.hurtServer(level, level.damageSources().indirectMagic(player, player), totalDmg)) {
                continue;
            }
            target.addEffect(
                    new MobEffectInstance(MobEffects.WEAKNESS, BossWeaponsV3Math.JUGGERNAUT_WEAKNESS_TICKS, 1, false, true, true),
                    player
            );
            target.addEffect(
                    new MobEffectInstance(MobEffects.SLOWNESS, BossWeaponsV3Math.JUGGERNAUT_SLOWNESS_TICKS, 2, false, true, true),
                    player
            );
            target.addEffect(
                    new MobEffectInstance(MobEffects.MINING_FATIGUE, BossWeaponsV3Math.JUGGERNAUT_FATIGUE_TICKS, 1, false, true, true),
                    player
            );

            double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            BossWeaponsV3Math.MotionVec kb = BossWeaponsV3Math.computePilebunkerKnockback(
                    tx - ox, tz - oz, fwdX, fwdZ, kbRes);
            Vec3 cur = target.getDeltaMovement();
            target.setDeltaMovement(
                    cur.x * 0.20 + kb.x(),
                    Math.max(cur.y * 0.25, kb.y()),
                    cur.z * 0.20 + kb.z()
            );
            syncVelocity(target);
        }

        // 3. Zero-GC hydraulic shockwave blast cone + pressurized steam burst particles
        if (level.hasNearbyAlivePlayer(ox, oy, oz, 64.0)) {
            double impactX = ox + fwdX * 1.6;
            double impactY = oy + 1.05;
            double impactZ = oz + fwdZ * 1.6;
            level.sendParticles(ParticleTypes.GUST, impactX, impactY, impactZ, 2, 0.25, 0.20, 0.25, 0.04);
            level.sendParticles(ParticleTypes.CAMPFIRE_COSY_SMOKE, ox, oy + 0.8, oz, 5, 0.35, 0.20, 0.35, 0.04);

            double baseYaw = Math.atan2(fwdZ, fwdX);
            for (int ring = 1; ring <= 3; ring++) {
                double dist = 1.4 + ring * 1.55;
                int pts = 7;
                for (int i = 0; i < pts; i++) {
                    double frac = (double) i / (pts - 1);
                    double ang = baseYaw + Math.toRadians(-36.0 + 72.0 * frac);
                    double px = ox + Math.cos(ang) * dist;
                    double pz = oz + Math.sin(ang) * dist;
                    double py = oy + 0.75 + ring * 0.14;
                    DustParticleOptions dust = switch (ring) {
                        case 1 -> SPARK_GOLD_DUST;
                        case 2 -> FURNACE_AMBER_DUST;
                        default -> GUNMETAL_DUST;
                    };
                    level.sendParticles(dust, px, py, pz, 1, 0.10, 0.10, 0.10, 0.03);
                    if (ring == 2 && (i & 1) == 0) {
                        level.sendParticles(ParticleTypes.CRIT, px, py, pz, 2, 0.12, 0.12, 0.12, 0.08);
                    }
                }
            }
        }

        // 4. Gentle throttled industrial pilebunker slam & hydraulic piston clank SFX
        playThrottledWeaponSound(
                level,
                player,
                BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_ABILITY,
                BossWeaponIdsV3.ABILITY_SFX_COOLDOWN_TICKS,
                ox, oy + 0.8, oz,
                ModSoundsV2.JUGGERNAUT_SLAM.get(),
                0.86F,
                0.86F + level.getRandom().nextFloat() * 0.12F
        );
        playAccentWeaponSound(
                level,
                ox, oy + 0.8, oz,
                ModSoundsV2.GRATE_CLANK.get(),
                0.72F,
                0.74F
        );

        damageWeapon(stack, player, hand, BossWeaponsV3Math.JUGGERNAUT_DURABILITY_COST);
        player.getCooldowns().addCooldown(stack, BossWeaponsV3Math.JUGGERNAUT_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        player.swing(hand, SwingAnimation.DEFAULT, true);
    }

    private static double findSafeRocketLungeDistance(
            ServerLevel level,
            Player player,
            double ox,
            double oy,
            double oz,
            double fwdX,
            double fwdZ
    ) {
        BlockPos.MutableBlockPos cursor = LUNGE_PROBE.get();
        int footY = Mth.floor(oy);
        double maxDist = BossWeaponsV3Math.JUGGERNAUT_LUNGE_DISTANCE;
        double safe = 0.0;
        for (double d = 0.6; d <= maxDist; d += 0.6) {
            double cx = ox + fwdX * d;
            double cz = oz + fwdZ * d;
            if (!level.getWorldBorder().isWithinBounds(cx, cz)) {
                break;
            }
            int bx = Mth.floor(cx);
            int bz = Mth.floor(cz);
            cursor.set(bx, footY, bz);
            if (level.isOutsideBuildHeight(cursor) || !level.isLoaded(cursor)
                    || !level.getBlockState(cursor).getCollisionShape(level, cursor).isEmpty()) {
                break;
            }
            cursor.set(bx, footY + 1, bz);
            if (level.isOutsideBuildHeight(cursor)
                    || !level.getBlockState(cursor).getCollisionShape(level, cursor).isEmpty()) {
                break;
            }
            AABB moved = player.getBoundingBox().move(fwdX * d, 0.0, fwdZ * d);
            if (!level.noCollision(player, moved)) {
                break;
            }
            safe = d;
        }
        return safe;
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
                "tooltip.latexcraft.v3_juggernaut_pilebunker_gauntlet.lore",
                "Pressurized siege gauntlet built around the Ferro-Polymer Juggernaut's furnace reactor core."
        ).withStyle(ChatFormatting.GOLD, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_juggernaut_pilebunker_gauntlet.ability",
                "Right-Click — Rocket-Punch Shockwave (5.5s CD): Hydraulic surge blasting a 6.5m cone with massive armor-shatter & knockback."
        ).withStyle(ChatFormatting.YELLOW));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_juggernaut_pilebunker_gauntlet.passive",
                "Grants +2 Armor, disables shields for 5s, and punches bonus armor-shatter through heavy plating."
        ).withStyle(ChatFormatting.GRAY));
    }
}
