package com.latexcraft.v2.relic;

import com.latexcraft.item.weapon.RubberSteelMaterial;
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
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;

/**
 * Signature Boss Weapon 2: Broodmother's Crystal Fang ({@code latexcraft:broodmother_crystal_fang}).
 *
 * <p>Forged from the Cavern Brood Mother's Crystal Heart:
 * <ul>
 *   <li>Melee stats: {@code 11.0} total attack damage ({@code 1.0} base + {@code 10.0} modifier),
 *       {@code 1.4} attack speed ({@code 4.0 - 2.6}), {@code 1400} durability, fireproof
 *       {@link Rarity#EPIC}, anvil-repairable with {@code latexcraft:rubber_steel_ingot}.</li>
 *   <li>Right-click ability — <b>Crystal Shatter Slam</b> ({@code 5s} / {@code 100}-tick cooldown):
 *       unleashes a {@code 5.5}-block radial seismic amethyst-crystal burst dealing AoE magic damage
 *       with radial knockback, granting the wielder {@code Regeneration I} for {@code 4s}
 *       ({@code 80} ticks) when at least one target is struck, accompanied by an amethyst nova
 *       particle shockwave and custom {@link ModSoundsV2} resonance.</li>
 * </ul>
 */
public class BroodmotherCrystalFangItem extends Item {

    public static final double TOTAL_ATTACK_DAMAGE = 11.0;
    public static final float ATTACK_DAMAGE_MODIFIER = 10.0F; // 1.0 player base + 10.0 = 11.0
    public static final double TOTAL_ATTACK_SPEED = 1.4;
    public static final float ATTACK_SPEED_MODIFIER = -2.6F; // 4.0 player base - 2.6 = 1.4
    public static final int DURABILITY = 1400;

    public static final int COOLDOWN_TICKS = 100; // 5.0 seconds
    public static final double SLAM_RADIUS = 5.5;
    public static final float SLAM_BASE_MAGIC_DAMAGE = 8.5F;
    public static final double SLAM_KNOCKBACK_STRENGTH = 1.15;
    public static final double SLAM_KNOCKBACK_LIFT = 0.38;
    public static final int REGEN_DURATION_TICKS = 80; // 4.0 seconds
    public static final int REGEN_AMPLIFIER = 0; // Regeneration I
    public static final int SLAM_DURABILITY_COST = 2;

    private static final DustParticleOptions AMETHYST_NOVA_PRIMARY =
            new DustParticleOptions(0xC952FF, 1.35F);
    private static final DustParticleOptions ROSE_CRYSTAL_ACCENT =
            new DustParticleOptions(0xFF66BA, 1.10F);
    private static final DustParticleOptions LAVENDER_GLINT_DUST =
            new DustParticleOptions(0xE0C2FF, 0.85F);

    public BroodmotherCrystalFangItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.rarity(Rarity.EPIC).fireResistant();
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                DURABILITY,
                ATTACK_DAMAGE_MODIFIER,
                ATTACK_SPEED_MODIFIER,
                createAttributes(),
                0.5F
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    /**
     * Pure distance-falloff magic damage helper for Crystal Shatter Slam.
     * Returns {@code 0} outside {@link #SLAM_RADIUS} or on non-finite input; scales smoothly from
     * {@code 100%} at epicenter down to {@code 55%} at the {@code 5.5}-block rim.
     */
    public static float computeSlamMagicDamage(double distance) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > SLAM_RADIUS) {
            return 0.0F;
        }
        float falloff = Math.clamp(1.0F - (float) (distance / SLAM_RADIUS) * 0.45F, 0.55F, 1.0F);
        return SLAM_BASE_MAGIC_DAMAGE * falloff;
    }

    /**
     * Pure radial knockback scaling helper in {@code [0, 1]} for Crystal Shatter Slam.
     */
    public static float computeSlamKnockbackScale(double distance) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > SLAM_RADIUS) {
            return 0.0F;
        }
        return Math.clamp(1.0F - (float) (distance / SLAM_RADIUS) * 0.40F, 0.60F, 1.0F);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            int hitCount = executeCrystalShatterSlam(serverLevel, player);

            if (hitCount > 0) {
                player.addEffect(new MobEffectInstance(
                        MobEffects.REGENERATION,
                        REGEN_DURATION_TICKS,
                        REGEN_AMPLIFIER,
                        false,
                        true,
                        true
                ));
            }

            EquipmentSlot slot = hand == InteractionHand.MAIN_HAND
                    ? EquipmentSlot.MAINHAND
                    : EquipmentSlot.OFFHAND;
            stack.hurtAndBreak(SLAM_DURABILITY_COST, player, slot);

            player.awardStat(Stats.ITEM_USED.get(this));
            player.getCooldowns().addCooldown(stack, COOLDOWN_TICKS);
        }

        return InteractionResult.SUCCESS;
    }

    private static int executeCrystalShatterSlam(ServerLevel level, Player wielder) {
        double cx = wielder.getX();
        double cy = wielder.getY();
        double cz = wielder.getZ();

        // Seismic impact + crystalline shatter resonance via custom ModSoundsV2
        level.playSound(
                null,
                cx,
                cy,
                cz,
                ModSoundsV2.JUGGERNAUT_SLAM.get(),
                SoundSource.PLAYERS,
                1.12F,
                1.08F + level.getRandom().nextFloat() * 0.12F
        );
        level.playSound(
                null,
                cx,
                cy + 0.8,
                cz,
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                SoundSource.PLAYERS,
                1.05F,
                0.92F + level.getRandom().nextFloat() * 0.16F
        );

        spawnAmethystNova(level, cx, cy, cz);

        AABB area = wielder.getBoundingBox().inflate(SLAM_RADIUS, 2.5, SLAM_RADIUS);
        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                area,
                entity -> isSlamHostileTarget(wielder, entity)
        );
        int hitCount = 0;

        for (LivingEntity target : candidates) {
            double dist = Math.sqrt(wielder.distanceToSqr(target));
            float magicDmg = computeSlamMagicDamage(dist);
            if (magicDmg <= 0.0F) {
                continue;
            }
            if (target.hurtServer(level, level.damageSources().indirectMagic(wielder, wielder), magicDmg)) {
                hitCount++;
                float kbScale = computeSlamKnockbackScale(dist);
                double dx = target.getX() - cx;
                double dz = target.getZ() - cz;
                double hDist = Math.max(0.35, Math.hypot(dx, dz));
                target.push(
                        (dx / hDist) * SLAM_KNOCKBACK_STRENGTH * kbScale,
                        SLAM_KNOCKBACK_LIFT,
                        (dz / hDist) * SLAM_KNOCKBACK_STRENGTH * kbScale
                );
                if (hitCount <= 6) {
                    level.sendParticles(
                            ROSE_CRYSTAL_ACCENT,
                            target.getX(),
                            target.getY() + target.getBbHeight() * 0.55,
                            target.getZ(),
                            6,
                            0.28,
                            0.28,
                            0.28,
                            0.06
                    );
                }
            }
        }
        return hitCount;
    }

    private static boolean isSlamHostileTarget(Player wielder, LivingEntity candidate) {
        if (candidate == wielder || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        if (candidate instanceof Player otherPlayer) {
            return !otherPlayer.isCreative() && wielder.canHarmPlayer(otherPlayer);
        }
        if (candidate instanceof TamableAnimal pet && pet.isOwnedBy(wielder)) {
            return false;
        }
        if (candidate instanceof Enemy) {
            return true;
        }
        return candidate instanceof Mob mob && mob.getTarget() == wielder;
    }

    private static void spawnAmethystNova(ServerLevel level, double cx, double cy, double cz) {
        int ringPoints = 24;
        for (int i = 0; i < ringPoints; i++) {
            double angle = (Math.PI * 2.0 * i) / ringPoints;
            double cos = Math.cos(angle);
            double sin = Math.sin(angle);

            double innerR = SLAM_RADIUS * 0.45;
            double outerR = SLAM_RADIUS * 0.90;

            level.sendParticles(
                    AMETHYST_NOVA_PRIMARY,
                    cx + cos * outerR,
                    cy + 0.30,
                    cz + sin * outerR,
                    2,
                    0.16,
                    0.18,
                    0.16,
                    0.05
            );
            level.sendParticles(
                    (i & 1) == 0 ? ROSE_CRYSTAL_ACCENT : LAVENDER_GLINT_DUST,
                    cx + cos * innerR,
                    cy + 0.65,
                    cz + sin * innerR,
                    2,
                    0.14,
                    0.22,
                    0.14,
                    0.04
            );
            if ((i % 3) == 0) {
                level.sendParticles(
                        ParticleTypes.CRIT,
                        cx + cos * (SLAM_RADIUS * 0.65),
                        cy + 0.45,
                        cz + sin * (SLAM_RADIUS * 0.65),
                        1,
                        0.12,
                        0.18,
                        0.12,
                        0.14
                );
            }
        }
        level.sendParticles(ParticleTypes.END_ROD, cx, cy + 0.9, cz, 8, 0.8, 0.5, 0.8, 0.08);
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (attacker.level() instanceof ServerLevel serverLevel) {
            double midY = target.getY() + target.getBbHeight() * 0.55;
            serverLevel.sendParticles(
                    AMETHYST_NOVA_PRIMARY,
                    target.getX(),
                    midY,
                    target.getZ(),
                    5,
                    0.22,
                    0.22,
                    0.22,
                    0.04
            );
            serverLevel.playSound(
                    null,
                    target.getX(),
                    midY,
                    target.getZ(),
                    ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                    SoundSource.PLAYERS,
                    0.42F,
                    1.28F + serverLevel.getRandom().nextFloat() * 0.16F
            );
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
                "tooltip.latexcraft.broodmother_crystal_fang.lore",
                "Serrated amethyst-basalt fang forged from the Cavern Brood Mother's heart."
        ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.broodmother_crystal_fang.ability",
                "Right-click: Crystal Shatter Slam (5.5m AoE magic burst + knockback + Regeneration I for 4s on hit, 5s cooldown)."
        ).withStyle(ChatFormatting.DARK_PURPLE));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.broodmother_crystal_fang.stats",
                "Fireproof Relic Weapon — 11.0 Attack Damage | 1.4 Attack Speed | 1400 Durability"
        ).withStyle(ChatFormatting.GRAY));
    }
}
