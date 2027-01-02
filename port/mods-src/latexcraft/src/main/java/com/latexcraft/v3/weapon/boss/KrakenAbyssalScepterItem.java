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
 * Wave 2 Boss Weapon #3: Kraken's Abyssal Scepter ({@code latexcraft:v3_kraken_abyssal_scepter}).
 *
 * <p>Forged from {@code v3_kraken_abyssal_pearl} + {@code aether_elastomer_ingot}:
 * <ul>
 *   <li><strong>Stats:</strong> {@code 11.5} attack damage, {@code 1.50} attack speed, {@code 2200}
 *       durability, {@code +1.25} reach, fireproof EPIC.</li>
 *   <li><strong>Right-Click — Abyssal Bioluminescent Vortex (5.0s CD):</strong> casts a swirling
 *       4-arm bioluminescent vortex up to 15m ahead that drags hostiles inward, coats them in
 *       bioluminescent goo, and grants Conduit Power, Dolphin's Grace, Speed II, and a submerged
 *       hydro-swim surge.</li>
 * </ul>
 */
public final class KrakenAbyssalScepterItem extends BossWeaponV3BaseItem {

    public static final Identifier REACH_MODIFIER_ID =
            BossWeaponIdsV3.id("v3_kraken_abyssal_scepter_reach");

    private static final DustParticleOptions BIOLUM_CYAN_DUST =
            new DustParticleOptions(BossWeaponsV3Math.KRAKEN_BIOLUM_CYAN_RGB, 1.25F);
    private static final DustParticleOptions DEEP_VIOLET_DUST =
            new DustParticleOptions(BossWeaponsV3Math.KRAKEN_DEEP_VIOLET_RGB, 1.18F);
    private static final DustParticleOptions ABYSSAL_INK_DUST =
            new DustParticleOptions(BossWeaponsV3Math.KRAKEN_ABYSSAL_INK_RGB, 1.32F);

    public KrakenAbyssalScepterItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return applyBossWeaponProperties(
                properties,
                BossWeaponsV3Math.KRAKEN_DURABILITY,
                BossWeaponsV3Math.KRAKEN_ATTACK_DAMAGE_MOD,
                BossWeaponsV3Math.KRAKEN_ATTACK_SPEED_MOD,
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
                                BossWeaponsV3Math.KRAKEN_ATTACK_DAMAGE_MOD,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                BossWeaponsV3Math.KRAKEN_ATTACK_SPEED_MOD,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                BossWeaponsV3Math.KRAKEN_REACH_BONUS,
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
        // Black Goo + Glowing triggers V3's Bioluminescent Cyan-Violet Goo Coating!
        ModEffectsV2.applyBlackGooCoating(
                target,
                BossWeaponsV3Math.KRAKEN_MELEE_GOO_TICKS,
                BossWeaponsV3Math.KRAKEN_MELEE_GOO_AMP
        );
        target.addEffect(
                new MobEffectInstance(MobEffects.GLOWING, BossWeaponsV3Math.KRAKEN_MELEE_GLOWING_TICKS, 0),
                attacker
        );
        if (target.isInWaterOrRain() || isInWaterOrAnyLatexFluid(serverLevel, target)) {
            target.hurtServer(
                    serverLevel,
                    serverLevel.damageSources().indirectMagic(attacker, attacker),
                    BossWeaponsV3Math.KRAKEN_WET_MELEE_BONUS_DAMAGE
            );
        }
        playThrottledWeaponSound(
                serverLevel,
                attacker,
                BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_MELEE,
                BossWeaponIdsV3.MELEE_SFX_COOLDOWN_TICKS,
                target.getX(),
                target.getY(),
                target.getZ(),
                ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get(),
                0.60F,
                1.14F + serverLevel.getRandom().nextFloat() * 0.14F
        );
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(BIOLUM_CYAN_DUST, target.getX(), midY, target.getZ(), 5, 0.26, 0.24, 0.26, 0.04);
        serverLevel.sendParticles(ParticleTypes.BUBBLE_POP, target.getX(), midY, target.getZ(), 3, 0.20, 0.20, 0.20, 0.05);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            castAbyssalVortex(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void castAbyssalVortex(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        Vec3 eye = player.getEyePosition();
        Vec3 look = player.getLookAngle().normalize();
        double ox = eye.x;
        double oy = eye.y - 0.12;
        double oz = eye.z;

        double castDist = traceSolidRayLength(
                level, ox, oy, oz, look.x, look.y, look.z,
                BossWeaponsV3Math.KRAKEN_CAST_RANGE, 0.65
        );
        double vx = ox + look.x * castDist;
        double vy = oy + look.y * castDist;
        double vz = oz + look.z * castDist;

        // If a hostile stands closer along the cast ray, center the vortex on the closest target
        double minX = Math.min(ox, vx) - 1.8;
        double minY = Math.min(oy, vy) - 1.8;
        double minZ = Math.min(oz, vz) - 1.8;
        double maxX = Math.max(ox, vx) + 1.8;
        double maxY = Math.max(oy, vy) + 1.8;
        double maxZ = Math.max(oz, vz) + 1.8;
        List<LivingEntity> rayMobs = level.getEntitiesOfClass(
                LivingEntity.class,
                new AABB(minX, minY, minZ, maxX, maxY, maxZ),
                living -> isValidBossWeaponTarget(living, player)
        );
        double bestProj = castDist;
        for (LivingEntity mob : rayMobs) {
            double rx = mob.getX() - ox;
            double ry = (mob.getY() + mob.getBbHeight() * 0.5) - oy;
            double rz = mob.getZ() - oz;
            double proj = rx * look.x + ry * look.y + rz * look.z;
            if (proj > 1.0 && proj < bestProj) {
                double px = rx - look.x * proj;
                double py = ry - look.y * proj;
                double pz = rz - look.z * proj;
                double hitR = 1.15 + mob.getBbWidth() * 0.5;
                if (px * px + py * py + pz * pz <= hitR * hitR) {
                    bestProj = proj;
                    vx = mob.getX();
                    vy = mob.getY() + 0.5;
                    vz = mob.getZ();
                }
            }
        }

        boolean submerged = isInWaterOrAnyLatexFluid(level, player);
        boolean aquaticEmpowered = submerged || player.isInWaterOrRain();

        double vortexR = BossWeaponsV3Math.KRAKEN_VORTEX_RADIUS;
        AABB vortexBox = new AABB(
                vx - vortexR, vy - 3.5, vz - vortexR,
                vx + vortexR, vy + 3.5, vz + vortexR
        );
        List<LivingEntity> victims = level.getEntitiesOfClass(
                LivingEntity.class,
                vortexBox,
                living -> isValidBossWeaponTarget(living, player)
        );

        for (LivingEntity victim : victims) {
            double relX = victim.getX() - vx;
            double relZ = victim.getZ() - vz;
            double hDist = Math.hypot(relX, relZ);
            float dmg = BossWeaponsV3Math.computeAbyssalVortexDamage(hDist, aquaticEmpowered);
            if (dmg <= 0.0F) {
                continue;
            }
            if (!victim.hurtServer(level, level.damageSources().indirectMagic(player, player), dmg)) {
                continue;
            }
            ModEffectsV2.applyBlackGooCoating(
                    victim,
                    BossWeaponsV3Math.KRAKEN_VORTEX_GOO_TICKS,
                    BossWeaponsV3Math.KRAKEN_VORTEX_GOO_AMP
            );
            victim.addEffect(
                    new MobEffectInstance(MobEffects.GLOWING, BossWeaponsV3Math.KRAKEN_VORTEX_GLOWING_TICKS, 0, false, true, true),
                    player
            );
            victim.addEffect(
                    new MobEffectInstance(MobEffects.SLOWNESS, BossWeaponsV3Math.KRAKEN_VORTEX_SLOWNESS_TICKS, 1, false, true, true),
                    player
            );

            double kbRes = victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            BossWeaponsV3Math.MotionVec pull = BossWeaponsV3Math.computeAbyssalVortexPull(relX, relZ, kbRes);
            Vec3 cur = victim.getDeltaMovement();
            victim.setDeltaMovement(
                    cur.x * 0.25 + pull.x(),
                    Math.max(cur.y * 0.35, pull.y()),
                    cur.z * 0.25 + pull.z()
            );
            syncVelocity(victim);
        }

        // Grant temporary Conduit Power + Dolphin's Grace + Speed II swim surge!
        int conduitTicks = BossWeaponsV3Math.computeKrakenConduitTicks(submerged);
        player.addEffect(new MobEffectInstance(MobEffects.CONDUIT_POWER, conduitTicks, 0, false, true, true));
        player.addEffect(new MobEffectInstance(MobEffects.DOLPHINS_GRACE, conduitTicks, 0, false, true, true));
        player.addEffect(new MobEffectInstance(MobEffects.SPEED, BossWeaponsV3Math.KRAKEN_SPEED_BURST_TICKS, 1, false, true, true));

        if (submerged && !player.isPassenger()) {
            double imp = BossWeaponsV3Math.KRAKEN_SWIM_SURGE_IMPULSE;
            Vec3 cur = player.getDeltaMovement();
            player.setDeltaMovement(
                    cur.x * 0.35 + look.x * imp,
                    cur.y * 0.35 + look.y * imp,
                    cur.z * 0.35 + look.z * imp
            );
            syncVelocity(player);
        }

        // Zero-GC bioluminescent cast beam + 4-arm swirling abyssal vortex particles
        if (level.hasNearbyAlivePlayer(vx, vy, vz, 64.0)) {
            int beamSteps = Math.max(4, Math.min(14, (int) Math.ceil(bestProj * 1.1)));
            for (int s = 1; s <= beamSteps; s++) {
                double frac = (double) s / beamSteps;
                double bx = ox + (vx - ox) * frac;
                double by = oy + (vy - oy) * frac;
                double bz = oz + (vz - oz) * frac;
                level.sendParticles((s & 1) == 0 ? BIOLUM_CYAN_DUST : DEEP_VIOLET_DUST,
                        bx, by, bz, 1, 0.05, 0.05, 0.05, 0.01);
            }
            int arms = BossWeaponsV3Math.KRAKEN_VORTEX_ARMS;
            int steps = BossWeaponsV3Math.KRAKEN_VORTEX_STEPS_PER_ARM;
            double yawOffset = Math.toRadians(player.getYRot());
            for (int arm = 0; arm < arms; arm++) {
                double armBase = yawOffset + (Math.PI * 2.0 * arm) / arms;
                for (int step = 1; step <= steps; step++) {
                    double frac = (double) step / steps;
                    double r = 0.8 + frac * (vortexR - 1.0);
                    double ang = armBase + frac * 2.8;
                    double px = vx + Math.cos(ang) * r;
                    double py = vy + (1.0 - frac) * 1.2;
                    double pz = vz + Math.sin(ang) * r;
                    DustParticleOptions dust = (step == steps)
                            ? BIOLUM_CYAN_DUST
                            : ((step & 1) == 0 ? DEEP_VIOLET_DUST : ABYSSAL_INK_DUST);
                    level.sendParticles(dust, px, py, pz, 1, 0.08, 0.08, 0.08, 0.02);
                    if (step == 2 || step == steps) {
                        level.sendParticles(ParticleTypes.BUBBLE_POP, px, py + 0.1, pz, 1, 0.08, 0.08, 0.08, 0.03);
                    }
                }
            }
            level.sendParticles(ParticleTypes.END_ROD, vx, vy + 0.5, vz, 6, 0.35, 0.35, 0.35, 0.05);
        }

        // Gentle throttled abyssal whirlpool & sonar SFX
        playThrottledWeaponSound(
                level,
                player,
                BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_ABILITY,
                BossWeaponIdsV3.ABILITY_SFX_COOLDOWN_TICKS,
                vx, vy, vz,
                ModSoundsV2.V6_BEHEMOTH_WHIRLPOOL.get(),
                0.80F,
                1.04F + level.getRandom().nextFloat() * 0.12F
        );
        playAccentWeaponSound(
                level,
                ox, oy, oz,
                ModSoundsV2.V6_BEHEMOTH_SONAR.get(),
                0.68F,
                1.14F
        );

        damageWeapon(stack, player, hand, BossWeaponsV3Math.KRAKEN_DURABILITY_COST);
        player.getCooldowns().addCooldown(stack, BossWeaponsV3Math.KRAKEN_COOLDOWN_TICKS);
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
                "tooltip.latexcraft.v3_kraken_abyssal_scepter.lore",
                "Crowned with the Bioluminescent Kraken-Empress's abyssal pearl and deep-trench elastomer."
        ).withStyle(ChatFormatting.DARK_AQUA, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_kraken_abyssal_scepter.ability",
                "Right-Click — Abyssal Vortex (5s CD): Fires a swirling 15m bioluminescent vortex pulling foes inward & granting Conduit/Swim Surge."
        ).withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_kraken_abyssal_scepter.passive",
                "Strikes coat foes in bioluminescent goo and deal bonus hydro-magic damage in water or liquid latex."
        ).withStyle(ChatFormatting.GRAY));
    }
}
