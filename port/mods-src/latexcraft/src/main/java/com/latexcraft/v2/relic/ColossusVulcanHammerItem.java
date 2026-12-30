package com.latexcraft.v2.relic;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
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
import net.minecraft.util.Mth;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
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
 * Boss 6 Signature Weapon: Vulcanized Siege Greatmaul ({@code latexcraft:colossus_vulcan_hammer}).
 *
 * <p>Forged from the {@code colossus_vulcan_heart} of the Vulcanized Titan Colossus:
 * <ul>
 *   <li><strong>Stats:</strong> {@code 13.0} attack damage, {@code 1.1} attack speed, {@code 1600}
 *       durability, {@code +1.6} knockback, {@code +0.75} reach, {@code 5s} shield disable,
 *       fireproof {@link Rarity#EPIC} with epic foil glint.</li>
 *   <li><strong>Right-Click — Seismic Molten Slam (5s cooldown):</strong> 6.5-block radial molten
 *       shockwave launching hostiles upward &amp; outward with falling-slam bonus damage, 3s
 *       ignition, Slowness II slag, magma embers, and custom {@link ModSoundsV2#V5_COLOSSUS_SLAM}
 *       audio (zero per-tick allocations, zero self-damage).</li>
 * </ul>
 */
public final class ColossusVulcanHammerItem extends Item {
    public static final Identifier KNOCKBACK_MODIFIER_ID = ModIdsV2.id("colossus_vulcan_hammer_knockback");
    public static final Identifier REACH_MODIFIER_ID = ModIdsV2.id("colossus_vulcan_hammer_reach");

    private static final ThreadLocal<BlockPos.MutableBlockPos> GROUND_PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private static final DustParticleOptions MOLTEN_AMBER_DUST =
            new DustParticleOptions(ColossusVulcanHammerMath.MOLTEN_AMBER_RGB, 1.35F);
    private static final DustParticleOptions FORGE_EMBER_DUST =
            new DustParticleOptions(ColossusVulcanHammerMath.FORGE_EMBER_RGB, 1.10F);
    private static final DustParticleOptions BASALT_SMOKE_DUST =
            new DustParticleOptions(ColossusVulcanHammerMath.BASALT_SMOKE_RGB, 1.25F);

    public ColossusVulcanHammerItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.rarity(Rarity.EPIC).fireResistant();
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                ColossusVulcanHammerMath.DURABILITY,
                ColossusVulcanHammerMath.ATTACK_DAMAGE_MODIFIER,
                ColossusVulcanHammerMath.ATTACK_SPEED_MODIFIER,
                createAttributes(),
                ColossusVulcanHammerMath.SHIELD_DISABLE_SECONDS
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                ColossusVulcanHammerMath.ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                ColossusVulcanHammerMath.ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_KNOCKBACK,
                        new AttributeModifier(
                                KNOCKBACK_MODIFIER_ID,
                                ColossusVulcanHammerMath.ATTACK_KNOCKBACK_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                ColossusVulcanHammerMath.REACH_BONUS,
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
        target.igniteForSeconds(ColossusVulcanHammerMath.MELEE_IGNITE_SECONDS);
        serverLevel.playSound(
                null,
                target.getX(),
                target.getY(),
                target.getZ(),
                ModSoundsV2.JUGGERNAUT_SLAM.get(),
                SoundSource.PLAYERS,
                0.72F,
                0.88F + serverLevel.getRandom().nextFloat() * 0.14F
        );
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(MOLTEN_AMBER_DUST, target.getX(), midY, target.getZ(), 5, 0.30, 0.24, 0.30, 0.05);
        serverLevel.sendParticles(ParticleTypes.FLAME, target.getX(), midY, target.getZ(), 4, 0.24, 0.20, 0.24, 0.04);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            performSeismicMoltenSlam(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performSeismicMoltenSlam(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        double centerX = player.getX();
        double centerY = player.getY();
        double centerZ = player.getZ();
        double fallDistance = Math.max(0.0, player.fallDistance);
        double radius = ColossusVulcanHammerMath.SLAM_RADIUS;

        AABB searchBox = player.getBoundingBox().inflate(radius, 3.5, radius);
        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                searchBox,
                living -> isValidSlamTarget(living, player)
        );

        int struck = 0;
        for (LivingEntity target : candidates) {
            double dx = target.getX() - centerX;
            double dy = target.getY() - centerY;
            double dz = target.getZ() - centerZ;
            double dist3D = Math.sqrt(dx * dx + dy * dy + dz * dz);
            if (dist3D >= radius) {
                continue;
            }

            float dmg = ColossusVulcanHammerMath.computeSeismicSlamDamage(fallDistance, dist3D);
            if (dmg <= 0.0F) {
                continue;
            }
            if (!player.hasLineOfSight(target)) {
                continue;
            }
            if (!target.hurtServer(level, level.damageSources().playerAttack(player), dmg)) {
                continue;
            }
            target.igniteForSeconds(ColossusVulcanHammerMath.SLAM_IGNITE_SECONDS);
            target.addEffect(
                    new MobEffectInstance(
                            MobEffects.SLOWNESS,
                            ColossusVulcanHammerMath.SLAM_SLOWNESS_TICKS,
                            ColossusVulcanHammerMath.SLAM_SLOWNESS_AMPLIFIER,
                            false,
                            true,
                            true
                    ),
                    player
            );

            double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            double pushHoriz = ColossusVulcanHammerMath.computeSlamHorizontalKnockback(dist3D, kbRes);
            double liftVert = ColossusVulcanHammerMath.computeSlamVerticalLift(dist3D, fallDistance, kbRes);
            double hDist = Math.hypot(dx, dz);
            double nx = hDist > 1.0E-4 ? dx / hDist : 1.0;
            double nz = hDist > 1.0E-4 ? dz / hDist : 0.0;

            Vec3 cur = target.getDeltaMovement();
            target.setDeltaMovement(
                    cur.x * 0.25 + nx * pushHoriz,
                    Math.max(cur.y * 0.25, liftVert),
                    cur.z * 0.25 + nz * pushHoriz
            );
            target.needsSync = true;
            if (target instanceof ServerPlayer serverPlayer) {
                serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
            }
            struck++;
        }

        // Reset fall distance only on ground/near-ground slam impact (prevents mid-air fall cancel)
        if (fallDistance >= ColossusVulcanHammerMath.SLAM_FALL_THRESHOLD
                && isNearGroundForSlam(level, player)) {
            player.resetFallDistance();
        }

        // OpenAL-safe custom Colossus Boss-6 slam & forge rumble SFX (volumes <= 1.0F)
        level.playSound(
                null,
                centerX,
                centerY,
                centerZ,
                ModSoundsV2.V5_COLOSSUS_SLAM.get(),
                SoundSource.PLAYERS,
                0.98F,
                0.88F + level.getRandom().nextFloat() * 0.14F
        );
        if (struck > 0) {
            level.playSound(
                    null,
                    centerX,
                    centerY,
                    centerZ,
                    ModSoundsV2.V5_COLOSSUS_ROAR.get(),
                    SoundSource.PLAYERS,
                    0.48F,
                    1.22F
            );
        }

        // Emit dual expanding molten-amber & magma-ember seismic rings (zero heap allocations!)
        spawnSeismicMoltenShockwave(level, centerX, centerY, centerZ);

        int wear = struck > 0
                ? ColossusVulcanHammerMath.SLAM_DURABILITY_COST_HIT
                : ColossusVulcanHammerMath.SLAM_DURABILITY_COST_MISS;
        stack.hurtAndBreak(wear, player, slotForHand(hand));
        player.getCooldowns().addCooldown(stack, ColossusVulcanHammerMath.SLAM_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        player.swing(hand, SwingAnimation.DEFAULT, true);
    }

    private static boolean isNearGroundForSlam(ServerLevel level, Player player) {
        if (player.onGround()) {
            return true;
        }
        BlockPos.MutableBlockPos probe = GROUND_PROBE_POS.get();
        int bx = Mth.floor(player.getX());
        int bz = Mth.floor(player.getZ());
        int footY = Mth.floor(player.getY());
        for (int dy = 0; dy <= 2; dy++) {
            probe.set(bx, footY - dy, bz);
            if (level.isOutsideBuildHeight(probe) || !level.isLoaded(probe)) {
                continue;
            }
            if (!level.getBlockState(probe).getCollisionShape(level, probe).isEmpty()) {
                double blockTopY = (footY - dy) + 1.0;
                if (player.getY() - blockTopY <= 1.5) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean isValidSlamTarget(LivingEntity living, Player player) {
        if (living == null
                || living == player
                || !living.isAlive()
                || living.isSpectator()
                || living.isAlliedTo(player)) {
            return false;
        }
        if (living instanceof Player other) {
            return !other.isCreative() && player.canHarmPlayer(other);
        }
        if (living instanceof TamableAnimal pet && pet.isOwnedBy(player)) {
            return false;
        }
        if (living instanceof Enemy || living.getType().getCategory() == MobCategory.MONSTER) {
            return true;
        }
        if (living instanceof Mob mob
                && (mob.getTarget() == player || mob.getLastHurtByMob() == player)) {
            return true;
        }
        return living == player.getLastHurtByMob();
    }

    private static void spawnSeismicMoltenShockwave(ServerLevel level, double cx, double cy, double cz) {
        // 12-point outer seismic wave + 6 inner magma ember fountains
        for (int i = 0; i < 12; i++) {
            double ang = (Mth.TWO_PI * i) / 12.0;
            double cos = Math.cos(ang);
            double sin = Math.sin(ang);
            double outerR = 4.6;
            DustParticleOptions dust = (i % 3 == 0)
                    ? BASALT_SMOKE_DUST
                    : ((i & 1) == 0 ? MOLTEN_AMBER_DUST : FORGE_EMBER_DUST);
            level.sendParticles(dust, cx + cos * outerR, cy + 0.35, cz + sin * outerR, 1, 0.16, 0.18, 0.16, 0.06);
            if ((i & 1) == 0) {
                double innerR = 2.2;
                level.sendParticles(
                        ParticleTypes.LAVA,
                        cx + cos * innerR,
                        cy + 0.45,
                        cz + sin * innerR,
                        1,
                        0.12,
                        0.22,
                        0.12,
                        0.08
                );
                level.sendParticles(
                        ParticleTypes.FLAME,
                        cx + cos * 3.4,
                        cy + 0.30,
                        cz + sin * 3.4,
                        1,
                        0.14,
                        0.16,
                        0.14,
                        0.05
                );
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
                "tooltip.latexcraft.colossus_vulcan_hammer.lore",
                "Forged from the Vulcan Heart of the Colossus; its furnace core radiates volcanic fury."
        ).withStyle(ChatFormatting.GOLD, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.colossus_vulcan_hammer.ability",
                "Right-Click — Seismic Molten Slam (5s CD): 6.5-block magma shockwave launches & ignites hostiles (bonus damage from falls)."
        ).withStyle(ChatFormatting.RED));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.colossus_vulcan_hammer.passive",
                "Disables shields for 5s; melee strikes sear foes with molten vulcanized embers."
        ).withStyle(ChatFormatting.GRAY));
    }
}
