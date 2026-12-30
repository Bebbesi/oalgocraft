package com.latexcraft.item.weapon;

import com.latexcraft.ModIds;
import com.latexcraft.ModSounds;
import java.util.List;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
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
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Heavy Rubber-Steel Maul ({@code latexcraft:rubber_steel_maul}).
 *
 * <p>Delivers massive knockback, shield-breaking strikes, and an AoE elastic ground slam (triggered
 * either via right-click or via a falling melee smash) that launches nearby hostiles upward with
 * {@link ModSounds#RUBBER_BOUNCE} while cushioning the wielder for zero self-damage.
 */
public class RubberSteelMaulItem extends Item {
    public static final Identifier KNOCKBACK_MODIFIER_ID = ModIds.id("maul_attack_knockback");

    public RubberSteelMaulItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                RubberSteelMaterial.DURABILITY,
                WeaponMechanics.MAUL_ATTACK_DAMAGE_MODIFIER,
                WeaponMechanics.MAUL_ATTACK_SPEED_MODIFIER,
                createAttributes(),
                WeaponMechanics.MAUL_SHIELD_DISABLE_SECONDS
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                WeaponMechanics.MAUL_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                WeaponMechanics.MAUL_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_KNOCKBACK,
                        new AttributeModifier(
                                KNOCKBACK_MODIFIER_ID,
                                WeaponMechanics.MAUL_ATTACK_KNOCKBACK_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    public static boolean canFallingSlam(LivingEntity attacker) {
        return attacker.fallDistance >= WeaponMechanics.MAUL_FALL_THRESHOLD && !attacker.isFallFlying();
    }

    @Override
    public float getAttackDamageBonus(Entity target, float damage, DamageSource damageSource) {
        if (damageSource.getDirectEntity() instanceof LivingEntity attacker && canFallingSlam(attacker)) {
            return WeaponMechanics.computeMaulFallingBonusDamage(attacker.fallDistance);
        }
        return 0.0f;
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (attacker.level() instanceof ServerLevel serverLevel && canFallingSlam(attacker)) {
            if (attacker instanceof Player player && player.getCooldowns().isOnCooldown(stack)) {
                return;
            }
            double fallDistance = attacker.fallDistance;
            performElasticGroundSlam(serverLevel, attacker, target.position(), fallDistance, target);
            cushionWielderZeroSelfDamage(attacker);
            stack.hurtAndBreak(WeaponMechanics.MAUL_FALL_SLAM_DURABILITY_COST, attacker, EquipmentSlot.MAINHAND);
            if (attacker instanceof Player player) {
                player.getCooldowns().addCooldown(stack, WeaponMechanics.MAUL_FALL_SLAM_COOLDOWN_TICKS);
            }
        }
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            double fallDistance = player.fallDistance;
            performElasticGroundSlam(serverLevel, player, player.position(), fallDistance, null);
            cushionWielderZeroSelfDamage(player);
            stack.hurtAndBreak(WeaponMechanics.MAUL_SLAM_DURABILITY_COST, player, slotForHand(hand));
            player.getCooldowns().addCooldown(stack, WeaponMechanics.MAUL_SLAM_COOLDOWN_TICKS);
        }
        return InteractionResult.SUCCESS;
    }

    private static void performElasticGroundSlam(
            ServerLevel level,
            LivingEntity wielder,
            Vec3 epicenter,
            double fallDistance,
            LivingEntity alreadyHitTarget
    ) {
        double radius = WeaponMechanics.MAUL_AOE_RADIUS;
        AABB box = new AABB(
                epicenter.x - radius,
                epicenter.y - 2.0,
                epicenter.z - radius,
                epicenter.x + radius,
                epicenter.y + radius,
                epicenter.z + radius
        );

        List<LivingEntity> nearby = level.getEntitiesOfClass(
                LivingEntity.class,
                box,
                entity -> isValidSlamTarget(wielder, entity, alreadyHitTarget)
        );

        DamageSource source = wielder instanceof Player player
                ? level.damageSources().playerAttack(player)
                : level.damageSources().mobAttack(wielder);

        for (LivingEntity target : nearby) {
            double dist = target.position().distanceTo(epicenter);
            if (dist > radius) {
                continue;
            }

            boolean damaged;
            if (target == alreadyHitTarget) {
                damaged = true;
            } else {
                float slamDamage = WeaponMechanics.computeMaulSlamDamage(fallDistance, dist);
                damaged = slamDamage > 0.0f && target.hurtServer(level, source, slamDamage);
            }
            if (!damaged) {
                continue;
            }

            double dx = target.getX() - epicenter.x;
            double dz = target.getZ() - epicenter.z;
            WeaponMechanics.Vec3d bounce =
                    WeaponMechanics.computeMaulBounceVector(dx, dz, dist, fallDistance);
            Vec3 current = target.getDeltaMovement();
            target.setDeltaMovement(
                    current.x * 0.25 + bounce.x(),
                    Math.max(current.y, bounce.y()),
                    current.z * 0.25 + bounce.z()
            );
            target.needsSync = true;
            if (target instanceof ServerPlayer serverPlayer) {
                serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
            }
        }

        level.playSound(
                null,
                epicenter.x,
                epicenter.y,
                epicenter.z,
                ModSounds.RUBBER_BOUNCE.get(),
                SoundSource.PLAYERS,
                1.15f,
                0.82f + level.getRandom().nextFloat() * 0.14f
        );

        spawnSlamParticles(level, epicenter);
    }

    private static boolean isValidSlamTarget(
            LivingEntity wielder,
            LivingEntity candidate,
            LivingEntity alreadyHitTarget
    ) {
        if (candidate == null
                || candidate == wielder
                || !candidate.isAlive()
                || candidate.isSpectator()
                || candidate.isAlliedTo(wielder)) {
            return false;
        }
        if (candidate instanceof Player other) {
            if (other.isCreative()) {
                return false;
            }
            return !(wielder instanceof Player wielderPlayer) || wielderPlayer.canHarmPlayer(other);
        }
        if (candidate instanceof TamableAnimal pet && pet.isOwnedBy(wielder)) {
            return false;
        }
        if (candidate == alreadyHitTarget) {
            return true;
        }
        if (candidate instanceof Enemy || candidate.getType().getCategory() == MobCategory.MONSTER) {
            return true;
        }
        if (candidate instanceof Mob mob
                && (mob.getTarget() == wielder || mob.getLastHurtByMob() == wielder)) {
            return true;
        }
        return candidate == wielder.getLastHurtByMob();
    }

    /**
     * Resets fall distance and absorbs downward velocity so the elastic slam deals zero self-damage.
     */
    private static void cushionWielderZeroSelfDamage(LivingEntity wielder) {
        wielder.resetFallDistance();
        Vec3 motion = wielder.getDeltaMovement();
        if (motion.y < 0.0) {
            wielder.setDeltaMovement(motion.x, 0.08, motion.z);
            wielder.setIgnoreFallDamageFromCurrentImpulse(true, wielder.position());
            wielder.needsSync = true;
            if (wielder instanceof ServerPlayer serverPlayer) {
                serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
            }
        }
    }

    private static void spawnSlamParticles(ServerLevel level, Vec3 center) {
        level.sendParticles(
                ParticleTypes.GUST_EMITTER_SMALL,
                center.x,
                center.y + 0.2,
                center.z,
                1,
                0.0,
                0.0,
                0.0,
                0.0
        );
        int points = 20;
        for (int i = 0; i < points; i++) {
            double angle = (Math.PI * 2.0 * i) / points;
            double px = center.x + Math.cos(angle) * 2.4;
            double pz = center.z + Math.sin(angle) * 2.4;
            level.sendParticles(ParticleTypes.CLOUD, px, center.y + 0.25, pz, 1, 0.1, 0.05, 0.1, 0.06);
        }
    }

    private static EquipmentSlot slotForHand(InteractionHand hand) {
        return hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND;
    }
}
