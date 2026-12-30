package com.latexcraft.v2.relic;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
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
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Boss 7 Signature Weapon: Trench Behemoth's Abyssal Trident
 * ({@code latexcraft:behemoth_abyssal_trident}).
 *
 * <p>Forged from the {@code latexcraft:behemoth_abyssal_fang} trophy of the Abyssal Trench
 * Behemoth:
 * <ul>
 *   <li><b>Stats:</b> {@code 12.0} attack damage ({@code 1.0} base + {@code 11.0} modifier),
 *       {@code 1.4} attack speed ({@code 4.0 - 2.6}), {@code +1.25} harpoon-trident reach,
 *       {@code 1750} durability, fireproof {@link Rarity#EPIC} with permanent epic foil sheen.</li>
 *   <li><b>Right-Click — Hadal Sonar Surge &amp; Whirlpool Pull ({@code 4.5s} / {@code 90}-tick
 *       cooldown):</b> drags surrounding hostiles inward via a 3-arm abyssal whirlpool undertow
 *       ({@code 8.5}m) while firing a piercing {@code 13.0}m forward hydro-sonic cone blast
 *       ({@code +20%} Hadal Resonance bonus in water, rain, or liquid latex/goo), empowering the
 *       wielder with Conduit Power, Dolphin's Grace, and Speed II (plus forward hydro-propulsion
 *       when submerged) with zero per-step heap allocations.</li>
 * </ul>
 */
public final class BehemothAbyssalTridentItem extends Item {

    public static final Identifier REACH_MODIFIER_ID = ModIdsV2.id("behemoth_abyssal_trident_reach");

    // Preallocated static particle options (zero per-cast / per-hit GC allocations)
    private static final DustParticleOptions ABYSSAL_INK_DUST =
            new DustParticleOptions(BehemothAbyssalTridentMath.ABYSSAL_INK_RGB, 1.35F);
    private static final DustParticleOptions BIOLUM_CYAN_DUST =
            new DustParticleOptions(BehemothAbyssalTridentMath.BIOLUM_CYAN_RGB, 1.20F);
    private static final DustParticleOptions HADAL_VIOLET_DUST =
            new DustParticleOptions(BehemothAbyssalTridentMath.HADAL_VIOLET_RGB, 1.05F);
    private static final DustParticleOptions SONAR_CREST_DUST =
            new DustParticleOptions(BehemothAbyssalTridentMath.SONAR_CREST_RGB, 1.00F);

    public BehemothAbyssalTridentItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.stacksTo(1)
                .rarity(Rarity.EPIC)
                .fireResistant();
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                BehemothAbyssalTridentMath.DURABILITY,
                BehemothAbyssalTridentMath.ATTACK_DAMAGE_MODIFIER,
                BehemothAbyssalTridentMath.ATTACK_SPEED_MODIFIER,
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
                                BehemothAbyssalTridentMath.ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                BehemothAbyssalTridentMath.ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                BehemothAbyssalTridentMath.REACH_BONUS,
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
        ModEffectsV2.applyBlackGooCoating(target, BehemothAbyssalTridentMath.MELEE_GOO_COATING_TICKS, 0);
        if (target.isInWaterOrRain() || isInLatexFluid(serverLevel, target)) {
            target.hurtServer(
                    serverLevel,
                    serverLevel.damageSources().indirectMagic(attacker, attacker),
                    BehemothAbyssalTridentMath.WET_MELEE_BONUS_DAMAGE
            );
        }

        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(
                BIOLUM_CYAN_DUST,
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
                ParticleTypes.BUBBLE_POP,
                target.getX(),
                midY,
                target.getZ(),
                3,
                0.20,
                0.20,
                0.20,
                0.05
        );
        serverLevel.playSound(
                null,
                target.getX(),
                midY,
                target.getZ(),
                ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get(),
                SoundSource.PLAYERS,
                0.62F,
                1.18F + serverLevel.getRandom().nextFloat() * 0.14F
        );
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            unleashHadalSonarSurge(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void unleashHadalSonarSurge(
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
        double lookLen = Math.sqrt(lookX * lookX + lookY * lookY + lookZ * lookZ);
        double dirX = lookLen > 1.0E-5 ? lookX / lookLen : 0.0;
        double dirY = lookLen > 1.0E-5 ? lookY / lookLen : 0.0;
        double dirZ = lookLen > 1.0E-5 ? lookZ / lookLen : 1.0;

        double lookHoriz = Math.hypot(lookX, lookZ);
        double fwdX = lookHoriz > 1.0E-5 ? lookX / lookHoriz : 0.0;
        double fwdZ = lookHoriz > 1.0E-5 ? lookZ / lookHoriz : 1.0;
        double baseYawRad = Math.atan2(fwdZ, fwdX);

        boolean submerged = player.isInWater() || isInLatexFluid(level, player);
        boolean aquaticEmpowered = submerged || player.isInWaterOrRain();

        // Vortex focal center slightly ahead of wielder so pulled foes land cleanly in trident reach
        double vortexX = ox + fwdX * 1.65;
        double vortexZ = oz + fwdZ * 1.65;

        double queryRange = BehemothAbyssalTridentMath.SONAR_CONE_RANGE;
        AABB searchBox = new AABB(
                ox - queryRange,
                oy - BehemothAbyssalTridentMath.MAX_VERTICAL_DELTA,
                oz - queryRange,
                ox + queryRange,
                oy + BehemothAbyssalTridentMath.MAX_VERTICAL_DELTA + 1.0,
                oz + queryRange
        );

        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                searchBox,
                entity -> isValidSurgeTarget(player, entity)
        );

        DamageSource hadalDamage = level.damageSources().indirectMagic(player, player);
        int impactParticleBudget = 0;

        for (int i = 0; i < candidates.size(); i++) {
            LivingEntity target = candidates.get(i);
            double dx = target.getX() - ox;
            double dy = (target.getY() + target.getBbHeight() * 0.5) - (oy + 1.0);
            double dz = target.getZ() - oz;

            float damage = BehemothAbyssalTridentMath.computeSurgeDamage(
                    dx, dy, dz, fwdX, lookY, fwdZ, aquaticEmpowered
            );
            if (damage <= 0.0F) {
                continue;
            }
            if (!player.hasLineOfSight(target)) {
                continue;
            }

            if (target.hurtServer(level, hadalDamage, damage)) {
                target.addEffect(
                        new MobEffectInstance(
                                MobEffects.SLOWNESS,
                                BehemothAbyssalTridentMath.TARGET_SLOWNESS_TICKS,
                                BehemothAbyssalTridentMath.TARGET_SLOWNESS_AMPLIFIER,
                                false,
                                true,
                                true
                        ),
                        player
                );
                ModEffectsV2.applyBlackGooCoating(
                        target,
                        BehemothAbyssalTridentMath.TARGET_GOO_COATING_TICKS,
                        0
                );

                // Scalar zero-GC Whirlpool inward undertow + tangential swirl pull
                double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
                double relX = target.getX() - vortexX;
                double relZ = target.getZ() - vortexZ;
                double pullX = BehemothAbyssalTridentMath.computeWhirlpoolPullX(relX, relZ, kbRes);
                double pullY = BehemothAbyssalTridentMath.computeWhirlpoolLift(kbRes);
                double pullZ = BehemothAbyssalTridentMath.computeWhirlpoolPullZ(relX, relZ, kbRes);

                Vec3 curVel = target.getDeltaMovement();
                target.setDeltaMovement(
                        curVel.x * 0.25 + pullX,
                        Math.max(curVel.y * 0.35, pullY),
                        curVel.z * 0.25 + pullZ
                );
                target.needsSync = true;
                if (target instanceof ServerPlayer serverVictim) {
                    serverVictim.connection.send(new ClientboundSetEntityMotionPacket(serverVictim));
                }

                // Cap per-target impact bursts so dense swarms remain 100% TPS-safe
                if (impactParticleBudget < BehemothAbyssalTridentMath.MAX_IMPACT_PARTICLE_TARGETS) {
                    impactParticleBudget++;
                    double midY = target.getY() + target.getBbHeight() * 0.55;
                    level.sendParticles(
                            SONAR_CREST_DUST,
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
                            ParticleTypes.BUBBLE_POP,
                            target.getX(),
                            midY,
                            target.getZ(),
                            3,
                            0.22,
                            0.22,
                            0.22,
                            0.06
                    );
                }
            }
        }

        // Grant wielder Aquatic Conduit Power, Dolphin's Grace, and Speed II burst
        int aquaticTicks = BehemothAbyssalTridentMath.computeAquaticBuffTicks(submerged);
        int speedTicks = BehemothAbyssalTridentMath.computeSpeedBurstTicks(submerged);
        player.addEffect(new MobEffectInstance(
                MobEffects.CONDUIT_POWER, aquaticTicks, 0, false, true, true
        ));
        player.addEffect(new MobEffectInstance(
                MobEffects.DOLPHINS_GRACE, aquaticTicks, 0, false, true, true
        ));
        player.addEffect(new MobEffectInstance(
                MobEffects.SPEED, speedTicks, BehemothAbyssalTridentMath.SPEED_AMPLIFIER, false, true, true
        ));

        // Forward Hadal hydro-propulsion surge when submerged in water or LatexCraft liquid
        if (submerged) {
            Vec3 pVel = player.getDeltaMovement();
            double imp = BehemothAbyssalTridentMath.AQUATIC_PROPULSION_IMPULSE;
            player.setDeltaMovement(
                    pVel.x * 0.35 + dirX * imp,
                    pVel.y * 0.35 + dirY * imp,
                    pVel.z * 0.35 + dirZ * imp
            );
            player.needsSync = true;
            if (player instanceof ServerPlayer serverPlayer) {
                serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
            }
        }

        // Render 3-arm abyssal whirlpool spiral + 4 expanding forward hydro-sonic sonar rings (zero-GC)
        spawnWhirlpoolAndSonarParticles(level, ox, oy, oz, dirX, dirY, dirZ, fwdX, fwdZ, baseYawRad);

        // OpenAL-safe custom ModSoundsV2 Behemoth Sonar + Whirlpool SFX (volumes <= 1.0F)
        level.playSound(
                null,
                ox,
                oy + 1.0,
                oz,
                ModSoundsV2.V6_BEHEMOTH_SONAR.get(),
                SoundSource.PLAYERS,
                0.90F,
                1.08F + level.getRandom().nextFloat() * 0.12F
        );
        level.playSound(
                null,
                ox,
                oy + 0.6,
                oz,
                ModSoundsV2.V6_BEHEMOTH_WHIRLPOOL.get(),
                SoundSource.PLAYERS,
                0.78F,
                1.04F + level.getRandom().nextFloat() * 0.10F
        );

        stack.hurtAndBreak(BehemothAbyssalTridentMath.SURGE_DURABILITY_COST, player, slotForHand(hand));
        player.awardStat(Stats.ITEM_USED.get(this));
        player.getCooldowns().addCooldown(stack, BehemothAbyssalTridentMath.SURGE_COOLDOWN_TICKS);
        player.swing(hand, SwingAnimation.DEFAULT, true);
    }

    private static boolean isInLatexFluid(ServerLevel level, LivingEntity entity) {
        BlockPos pos = entity.blockPosition();
        if (level.isOutsideBuildHeight(pos) || !level.isLoaded(pos)) {
            return false;
        }
        FluidState feetFluid = level.getFluidState(pos);
        if (feetFluid.isEmpty()) {
            return false;
        }
        Fluid fluid = feetFluid.getType();
        return ModFluidsV2.isAnyV2Fluid(fluid) || FluidRegistry.isLatexFluid(fluid);
    }

    private static boolean isValidSurgeTarget(Player wielder, LivingEntity candidate) {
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

    private static void spawnWhirlpoolAndSonarParticles(
            ServerLevel level,
            double ox,
            double oy,
            double oz,
            double dirX,
            double dirY,
            double dirZ,
            double fwdX,
            double fwdZ,
            double baseYawRad
    ) {
        // 1. Three-arm spiraling abyssal whirlpool converging around the wielder
        int armSteps = BehemothAbyssalTridentMath.WHIRLPOOL_STEPS_PER_ARM;
        for (int arm = 0; arm < BehemothAbyssalTridentMath.WHIRLPOOL_ARMS; arm++) {
            for (int step = 1; step <= armSteps; step++) {
                double frac = (double) step / armSteps;
                double wx = BehemothAbyssalTridentMath.sampleWhirlpoolX(ox, arm, frac, baseYawRad);
                double wy = oy + 0.25 + (1.0 - frac) * 0.95;
                double wz = BehemothAbyssalTridentMath.sampleWhirlpoolZ(oz, arm, frac, baseYawRad);

                DustParticleOptions dust = (step == armSteps)
                        ? SONAR_CREST_DUST
                        : ((step & 1) == 0 ? BIOLUM_CYAN_DUST : ABYSSAL_INK_DUST);
                level.sendParticles(dust, wx, wy, wz, 1, 0.08, 0.08, 0.08, 0.02);

                if (step == 2 || step == armSteps) {
                    level.sendParticles(ParticleTypes.BUBBLE_POP, wx, wy + 0.10, wz, 1, 0.06, 0.06, 0.06, 0.03);
                }
            }
        }

        // 2. Four expanding forward hydro-sonic sonar pressure rings along the look ray
        // Construct orthonormal basis (right, up) perpendicular to (dirX, dirY, dirZ) with pure scalars
        double rightX = -fwdZ;
        double rightZ = fwdX;
        double upX = dirY * rightZ;
        double upY = dirZ * rightX - dirX * rightZ;
        double upZ = -dirY * rightX;
        double upLen = Math.sqrt(upX * upX + upY * upY + upZ * upZ);
        if (upLen > 1.0E-5) {
            upX /= upLen;
            upY /= upLen;
            upZ /= upLen;
        } else {
            upX = 0.0;
            upY = 1.0;
            upZ = 0.0;
        }

        double eyeY = oy + 1.35;
        for (int r = 0; r < BehemothAbyssalTridentMath.SONAR_RING_COUNT; r++) {
            double dist = BehemothAbyssalTridentMath.computeSonarRingDistance(r);
            double radius = BehemothAbyssalTridentMath.computeSonarRingRadius(r);
            double cx = ox + dirX * dist;
            double cy = eyeY + dirY * dist;
            double cz = oz + dirZ * dist;
            DustParticleOptions ringDust = (r & 1) == 0 ? SONAR_CREST_DUST : HADAL_VIOLET_DUST;

            for (int p = 0; p < BehemothAbyssalTridentMath.SONAR_RING_POINTS; p++) {
                double c = BehemothAbyssalTridentMath.SONAR_RING_COS[p] * radius;
                double s = BehemothAbyssalTridentMath.SONAR_RING_SIN[p] * radius;
                double rx = cx + rightX * c + upX * s;
                double ry = cy + upY * s;
                double rz = cz + rightZ * c + upZ * s;
                level.sendParticles(ringDust, rx, ry, rz, 1, 0.05, 0.05, 0.05, 0.02);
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
                "tooltip.latexcraft.behemoth_abyssal_trident.lore",
                "Forged from the Bioluminescent Abyssal Fang of the Abyssal Trench Behemoth."
        ).withStyle(ChatFormatting.DARK_AQUA, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.behemoth_abyssal_trident.ability",
                "Right-click — Hadal Sonar Surge (4.5s CD): 8.5m Whirlpool pull + 13m hydro-sonic cone blast (+20% submerged) & Conduit/Dolphin/Speed burst."
        ).withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.behemoth_abyssal_trident.passive",
                "Extended harpoon reach (+1.25); melee strikes coat foes in Black Goo and deal bonus hydro damage in water or liquid latex."
        ).withStyle(ChatFormatting.GRAY));
    }
}
