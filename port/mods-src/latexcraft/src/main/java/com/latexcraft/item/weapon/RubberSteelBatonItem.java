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
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Fast Rubber-Steel Riot Baton ({@code latexcraft:rubber_steel_baton}).
 *
 * <p>Delivers rapid high-control strikes and discharges an elastic shockwave pulse on right-click
 * that knocks back nearby enemies, inflicts brief Slowness + Weakness stun, plays
 * {@link ModSounds#BATON_SHOCK}, and enters cooldown.
 */
public class RubberSteelBatonItem extends Item {
    public static final Identifier KNOCKBACK_MODIFIER_ID = ModIds.id("baton_attack_knockback");

    public RubberSteelBatonItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                RubberSteelMaterial.DURABILITY,
                WeaponMechanics.BATON_ATTACK_DAMAGE_MODIFIER,
                WeaponMechanics.BATON_ATTACK_SPEED_MODIFIER,
                createAttributes(),
                0.0f
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                WeaponMechanics.BATON_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                WeaponMechanics.BATON_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_KNOCKBACK,
                        new AttributeModifier(
                                KNOCKBACK_MODIFIER_ID,
                                WeaponMechanics.BATON_ATTACK_KNOCKBACK_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (attacker.level() instanceof ServerLevel serverLevel) {
            serverLevel.sendParticles(
                    ParticleTypes.ELECTRIC_SPARK,
                    target.getX(),
                    target.getY() + target.getBbHeight() * 0.5,
                    target.getZ(),
                    5,
                    0.25,
                    0.25,
                    0.25,
                    0.06
            );
        }
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            triggerShockwave(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void triggerShockwave(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        double radius = WeaponMechanics.BATON_SHOCKWAVE_RADIUS;
        Vec3 origin = player.position();
        AABB area = player.getBoundingBox().inflate(radius, radius * 0.75, radius);

        List<LivingEntity> targets = level.getEntitiesOfClass(
                LivingEntity.class,
                area,
                entity -> isValidShockwaveTarget(player, entity)
        );

        for (LivingEntity target : targets) {
            double distance = target.position().distanceTo(origin);
            if (distance > radius) {
                continue;
            }

            if (!target.hurtServer(
                    level,
                    level.damageSources().playerAttack(player),
                    WeaponMechanics.BATON_SHOCKWAVE_DAMAGE
            )) {
                continue;
            }

            double dx = target.getX() - player.getX();
            double dz = target.getZ() - player.getZ();
            double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            WeaponMechanics.Vec3d impulse =
                    WeaponMechanics.computeBatonShockwaveVector(dx, dz, distance, kbRes);

            Vec3 current = target.getDeltaMovement();
            target.setDeltaMovement(
                    current.x * 0.3 + impulse.x(),
                    Math.max(current.y, impulse.y()),
                    current.z * 0.3 + impulse.z()
            );
            target.needsSync = true;
            if (target instanceof ServerPlayer serverPlayer) {
                serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
            }

            target.addEffect(
                    new MobEffectInstance(
                            MobEffects.SLOWNESS,
                            WeaponMechanics.BATON_STUN_DURATION_TICKS,
                            WeaponMechanics.BATON_SLOWNESS_AMPLIFIER
                    ),
                    player
            );
            target.addEffect(
                    new MobEffectInstance(
                            MobEffects.WEAKNESS,
                            WeaponMechanics.BATON_STUN_DURATION_TICKS,
                            WeaponMechanics.BATON_WEAKNESS_AMPLIFIER
                    ),
                    player
            );
        }

        level.playSound(
                null,
                player.getX(),
                player.getY(),
                player.getZ(),
                ModSounds.BATON_SHOCK.get(),
                SoundSource.PLAYERS,
                1.0f,
                0.95f + level.getRandom().nextFloat() * 0.15f
        );

        spawnShockwaveRing(level, player);
        stack.hurtAndBreak(WeaponMechanics.BATON_SHOCKWAVE_DURABILITY_COST, player, slotForHand(hand));
        player.getCooldowns().addCooldown(stack, WeaponMechanics.BATON_COOLDOWN_TICKS);
    }

    private static boolean isValidShockwaveTarget(Player player, LivingEntity candidate) {
        if (candidate == null
                || candidate == player
                || !candidate.isAlive()
                || candidate.isSpectator()
                || candidate.isAlliedTo(player)) {
            return false;
        }
        if (candidate instanceof Player other) {
            return !other.isCreative() && player.canHarmPlayer(other);
        }
        if (candidate instanceof TamableAnimal pet && pet.isOwnedBy(player)) {
            return false;
        }
        if (candidate instanceof Enemy || candidate.getType().getCategory() == MobCategory.MONSTER) {
            return true;
        }
        if (candidate instanceof Mob mob
                && (mob.getTarget() == player || mob.getLastHurtByMob() == player)) {
            return true;
        }
        return candidate == player.getLastHurtByMob();
    }

    private static void spawnShockwaveRing(ServerLevel level, Player player) {
        double y = player.getY() + 0.9;
        int points = 16;
        for (int i = 0; i < points; i++) {
            double angle = (Math.PI * 2.0 * i) / points;
            double px = player.getX() + Math.cos(angle) * 2.0;
            double pz = player.getZ() + Math.sin(angle) * 2.0;
            level.sendParticles(ParticleTypes.ELECTRIC_SPARK, px, y, pz, 2, 0.12, 0.12, 0.12, 0.12);
        }
        level.sendParticles(
                ParticleTypes.SMALL_GUST,
                player.getX(),
                y,
                player.getZ(),
                6,
                1.2,
                0.25,
                1.2,
                0.08
        );
    }

    private static EquipmentSlot slotForHand(InteractionHand hand) {
        return hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND;
    }
}
