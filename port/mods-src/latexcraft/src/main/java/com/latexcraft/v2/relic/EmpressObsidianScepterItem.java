package com.latexcraft.v2.relic;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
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
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Boss 5 Signature Weapon: Sovereign's Obsidian Scepter
 * ({@code latexcraft:empress_obsidian_scepter}).
 *
 * <p>Forged from the {@code latexcraft:empress_obsidian_diadem} trophy of the Abyssal Obsidian
 * Empress:
 * <ul>
 *   <li><b>Stats:</b> {@code 11.5} attack damage ({@code 1.0} base + {@code 10.5} modifier),
 *       {@code 1.5} attack speed ({@code 4.0 - 2.5}), {@code +1.0} royal reach, {@code 1650}
 *       durability, fireproof {@link Rarity#EPIC} with permanent epic foil sheen.</li>
 *   <li><b>Right-Click — 5-Tendril Abyssal Crown Nova &amp; Violet Shard Wave ({@code 4.5s} /
 *       {@code 90}-tick cooldown):</b> unleashes 5 spiraling obsidian-amethyst crown tendrils
 *       ({@code 8.5}-block radial nova) combined with a 5-ray forward violet shard wave
 *       ({@code 11.5}-block cone), dealing AoE magic damage, radial knockback, Slowness II,
 *       Weakness I, and {@link ModEffectsV2#GOO_COATED_BLACK} with zero per-step heap churn.</li>
 * </ul>
 */
public final class EmpressObsidianScepterItem extends Item {

    public static final Identifier REACH_MODIFIER_ID = ModIdsV2.id("empress_obsidian_scepter_reach");

    // Preallocated static particle options (zero per-cast / per-hit GC allocations)
    private static final DustParticleOptions OBSIDIAN_CROWN_DUST =
            new DustParticleOptions(EmpressObsidianScepterMath.OBSIDIAN_CROWN_RGB, 1.30F);
    private static final DustParticleOptions EMPRESS_VIOLET_DUST =
            new DustParticleOptions(EmpressObsidianScepterMath.EMPRESS_VIOLET_RGB, 1.20F);
    private static final DustParticleOptions ROSE_ORCHID_SHARD_DUST =
            new DustParticleOptions(EmpressObsidianScepterMath.ROSE_ORCHID_RGB, 1.00F);
    private static final DustParticleOptions CRYSTAL_HALO_DUST =
            new DustParticleOptions(EmpressObsidianScepterMath.CRYSTAL_HALO_RGB, 0.90F);

    public EmpressObsidianScepterItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.stacksTo(1)
                .rarity(Rarity.EPIC)
                .fireResistant();
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                EmpressObsidianScepterMath.DURABILITY,
                EmpressObsidianScepterMath.ATTACK_DAMAGE_MODIFIER,
                EmpressObsidianScepterMath.ATTACK_SPEED_MODIFIER,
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
                                EmpressObsidianScepterMath.ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                EmpressObsidianScepterMath.ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                EmpressObsidianScepterMath.REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return true;
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (!(attacker.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        ModEffectsV2.applyBlackGooCoating(target, EmpressObsidianScepterMath.MELEE_GOO_COATING_TICKS, 0);
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(
                EMPRESS_VIOLET_DUST,
                target.getX(),
                midY,
                target.getZ(),
                5,
                0.24,
                0.22,
                0.24,
                0.04
        );
        serverLevel.sendParticles(
                ROSE_ORCHID_SHARD_DUST,
                target.getX(),
                midY,
                target.getZ(),
                3,
                0.20,
                0.18,
                0.20,
                0.03
        );
        serverLevel.playSound(
                null,
                target.getX(),
                midY,
                target.getZ(),
                ModSoundsV2.V3_CRYSTAL_SHATTER.get(),
                SoundSource.PLAYERS,
                0.45F,
                1.28F + serverLevel.getRandom().nextFloat() * 0.14F
        );
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            unleashAbyssalCrownNova(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void unleashAbyssalCrownNova(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        double ox = player.getX();
        double oy = player.getY();
        double oz = player.getZ();

        Vec3 look = player.getLookAngle();
        double lookX = look.x;
        double lookY = look.y;
        double lookZ = look.z;
        double lookHoriz = Math.hypot(lookX, lookZ);
        double fwdX = lookHoriz > 1.0E-5 ? lookX / lookHoriz : 0.0;
        double fwdZ = lookHoriz > 1.0E-5 ? lookZ / lookHoriz : 1.0;
        double baseYawRad = Math.atan2(fwdZ, fwdX);

        double queryRange = EmpressObsidianScepterMath.SHARD_WAVE_RANGE;
        AABB searchBox = new AABB(
                ox - queryRange,
                oy - EmpressObsidianScepterMath.MAX_VERTICAL_DELTA,
                oz - queryRange,
                ox + queryRange,
                oy + EmpressObsidianScepterMath.MAX_VERTICAL_DELTA + 1.0,
                oz + queryRange
        );

        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                searchBox,
                entity -> isValidNovaTarget(player, entity)
        );

        DamageSource crownDamage = level.damageSources().indirectMagic(player, player);
        int impactParticleBudget = 0;

        for (int i = 0; i < candidates.size(); i++) {
            LivingEntity target = candidates.get(i);
            double dx = target.getX() - ox;
            double dy = (target.getY() + target.getBbHeight() * 0.5) - (oy + 1.0);
            double dz = target.getZ() - oz;

            float damage = EmpressObsidianScepterMath.computeCrownNovaDamage(
                    dx, dy, dz, fwdX, lookY, fwdZ
            );
            if (damage <= 0.0F) {
                continue;
            }
            if (!player.hasLineOfSight(target)) {
                continue;
            }

            if (target.hurtServer(level, crownDamage, damage)) {
                target.addEffect(
                        new MobEffectInstance(
                                MobEffects.SLOWNESS,
                                EmpressObsidianScepterMath.NOVA_SLOWNESS_TICKS,
                                EmpressObsidianScepterMath.NOVA_SLOWNESS_AMPLIFIER,
                                false,
                                true,
                                true
                        ),
                        player
                );
                target.addEffect(
                        new MobEffectInstance(
                                MobEffects.WEAKNESS,
                                EmpressObsidianScepterMath.NOVA_WEAKNESS_TICKS,
                                EmpressObsidianScepterMath.NOVA_WEAKNESS_AMPLIFIER,
                                false,
                                true,
                                true
                        ),
                        player
                );
                ModEffectsV2.applyBlackGooCoating(target, EmpressObsidianScepterMath.NOVA_GOO_COATING_TICKS, 0);

                // Scalar zero-GC outward radial knockback
                double hDist = Math.hypot(dx, dz);
                double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
                double kbMag = EmpressObsidianScepterMath.computeKnockbackHorizontalMagnitude(hDist, kbRes);
                double kbLift = EmpressObsidianScepterMath.computeKnockbackVertical(kbRes);
                double dirX = hDist > 1.0E-4 ? dx / hDist : fwdX;
                double dirZ = hDist > 1.0E-4 ? dz / hDist : fwdZ;

                Vec3 curVel = target.getDeltaMovement();
                target.setDeltaMovement(
                        curVel.x * 0.25 + dirX * kbMag,
                        Math.max(curVel.y * 0.35, kbLift),
                        curVel.z * 0.25 + dirZ * kbMag
                );
                target.needsSync = true;
                if (target instanceof ServerPlayer serverVictim) {
                    serverVictim.connection.send(new ClientboundSetEntityMotionPacket(serverVictim));
                }

                // Cap per-target impact particles so swarming mobs stay 100% TPS-safe
                if (impactParticleBudget < EmpressObsidianScepterMath.MAX_IMPACT_PARTICLE_TARGETS) {
                    impactParticleBudget++;
                    double midY = target.getY() + target.getBbHeight() * 0.55;
                    level.sendParticles(
                            ROSE_ORCHID_SHARD_DUST,
                            target.getX(),
                            midY,
                            target.getZ(),
                            5,
                            0.28,
                            0.26,
                            0.28,
                            0.05
                    );
                    level.sendParticles(
                            ParticleTypes.WITCH,
                            target.getX(),
                            midY,
                            target.getZ(),
                            2,
                            0.20,
                            0.22,
                            0.20,
                            0.04
                    );
                }
            }
        }

        // Render 5-tendril Abyssal Crown Nova + 5-ray forward Violet Shard Wave (scalar zero-GC)
        spawnCrownNovaAndShardWaveParticles(level, ox, oy, oz, fwdX, fwdZ, baseYawRad);

        // OpenAL-safe custom ModSoundsV2 royal empress chime + crystal shatter resonance
        level.playSound(
                null,
                ox,
                oy + 1.0,
                oz,
                ModSoundsV2.V5_EMPRESS_PHASE.get(),
                SoundSource.PLAYERS,
                0.88F,
                1.14F + level.getRandom().nextFloat() * 0.12F
        );
        level.playSound(
                null,
                ox,
                oy + 1.0,
                oz,
                ModSoundsV2.V3_CRYSTAL_SHATTER.get(),
                SoundSource.PLAYERS,
                0.72F,
                1.22F + level.getRandom().nextFloat() * 0.10F
        );

        stack.hurtAndBreak(EmpressObsidianScepterMath.NOVA_DURABILITY_COST, player, slotForHand(hand));
        player.awardStat(Stats.ITEM_USED.get(this));
        player.getCooldowns().addCooldown(stack, EmpressObsidianScepterMath.NOVA_COOLDOWN_TICKS);
        player.swing(hand, SwingAnimation.DEFAULT, true);
    }

    private static boolean isValidNovaTarget(Player wielder, LivingEntity candidate) {
        if (candidate == null
                || candidate == wielder
                || !candidate.isAlive()
                || candidate.isSpectator()
                || candidate.isAlliedTo(wielder)) {
            return false;
        }
        if (candidate instanceof Player otherPlayer) {
            return !otherPlayer.isCreative() && wielder.canHarmPlayer(otherPlayer);
        }
        if (candidate instanceof TamableAnimal pet && pet.isOwnedBy(wielder)) {
            return false;
        }
        if (candidate instanceof Enemy || candidate.getType().getCategory() == MobCategory.MONSTER) {
            return true;
        }
        if (candidate instanceof Mob mob && mob.getTarget() == wielder) {
            return true;
        }
        return candidate == wielder.getLastHurtByMob();
    }

    private static void spawnCrownNovaAndShardWaveParticles(
            ServerLevel level,
            double ox,
            double oy,
            double oz,
            double fwdX,
            double fwdZ,
            double baseYawRad
    ) {
        // 1. Five spiraling obsidian-amethyst crown tendrils fanning radially around the wielder
        int armSteps = EmpressObsidianScepterMath.TENDRIL_SAMPLES_PER_ARM;
        for (int arm = 0; arm < EmpressObsidianScepterMath.TENDRIL_COUNT; arm++) {
            for (int step = 1; step <= armSteps; step++) {
                double frac = (double) step / armSteps;
                double px = EmpressObsidianScepterMath.sampleTendrilX(ox, arm, frac, baseYawRad);
                double py = EmpressObsidianScepterMath.sampleTendrilY(oy, frac);
                double pz = EmpressObsidianScepterMath.sampleTendrilZ(oz, arm, frac, baseYawRad);

                DustParticleOptions dust = (step == armSteps)
                        ? ROSE_ORCHID_SHARD_DUST
                        : ((step & 1) == 0 ? EMPRESS_VIOLET_DUST : OBSIDIAN_CROWN_DUST);
                level.sendParticles(dust, px, py, pz, 2, 0.08, 0.08, 0.08, 0.02);

                if (step == armSteps || step == 4) {
                    level.sendParticles(ParticleTypes.WITCH, px, py + 0.12, pz, 1, 0.06, 0.06, 0.06, 0.03);
                }
            }
        }

        // 2. Five-ray forward Violet Shard Wave fan piercing up to 11.5 blocks along look direction
        int laneSteps = EmpressObsidianScepterMath.SHARD_WAVE_STEPS_PER_LANE;
        for (int lane = 0; lane < EmpressObsidianScepterMath.SHARD_WAVE_LANES; lane++) {
            for (int step = 1; step <= laneSteps; step++) {
                double frac = (double) step / laneSteps;
                double sx = EmpressObsidianScepterMath.sampleShardWaveX(ox, fwdX, fwdZ, lane, frac);
                double sy = oy + 0.95 + Math.sin(frac * Math.PI) * 0.65;
                double sz = EmpressObsidianScepterMath.sampleShardWaveZ(oz, fwdX, fwdZ, lane, frac);

                DustParticleOptions shardDust = (lane == 2 || step == laneSteps)
                        ? CRYSTAL_HALO_DUST
                        : EMPRESS_VIOLET_DUST;
                level.sendParticles(shardDust, sx, sy, sz, 2, 0.10, 0.10, 0.10, 0.03);

                if (step == laneSteps) {
                    level.sendParticles(ParticleTypes.END_ROD, sx, sy, sz, 1, 0.06, 0.06, 0.06, 0.04);
                }
            }
        }
    }

    private static EquipmentSlot slotForHand(InteractionHand hand) {
        return hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND;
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
                "tooltip.latexcraft.empress_obsidian_scepter.lore",
                "Forged from the Obsidian Diadem of the Abyssal Obsidian Empress."
        ).withStyle(ChatFormatting.DARK_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.empress_obsidian_scepter.ability",
                "Right-click — Abyssal Crown Nova (4.5s CD): Unleashes a 5-tendril crown burst and forward violet shard wave, inflicting Slowness II, Weakness & Black Goo."
        ).withStyle(ChatFormatting.LIGHT_PURPLE));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.empress_obsidian_scepter.passive",
                "Extended royal reach (+1.0); melee strikes coat foes in Black Liquid Latex and shatter violet crystal."
        ).withStyle(ChatFormatting.GRAY));
    }
}
