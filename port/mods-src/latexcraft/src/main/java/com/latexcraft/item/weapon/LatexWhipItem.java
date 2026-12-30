package com.latexcraft.item.weapon;

import com.latexcraft.ModIds;
import com.latexcraft.ModSounds;
import com.latexcraft.block.GooImmunityHelper;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.projectile.ProjectileUtil;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Extended-reach Glossy Latex Whip ({@code latexcraft:latex_whip}).
 *
 * <p>Grants {@code 5.5} blocks attack reach via {@link Attributes#ENTITY_INTERACTION_RANGE}, cracks
 * on right-click ({@link ModSounds#WHIP_CRACK}) to snap mobs and pull light targets slightly toward
 * the wielder, and deals <strong>+50% bonus damage</strong> against entities stuck in goo.
 */
public class LatexWhipItem extends Item {
    public static final Identifier REACH_MODIFIER_ID = ModIds.id("whip_entity_reach");
    private static final Identifier GOO_TRAP_ID = ModIds.id(ModIds.LATEX_GOO_TRAP);
    private static final Identifier SOLID_GOO_ID = ModIds.id(ModIds.SOLID_GOO_BLOCK);

    public LatexWhipItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                WeaponMechanics.WHIP_DURABILITY,
                WeaponMechanics.WHIP_ATTACK_DAMAGE_MODIFIER,
                WeaponMechanics.WHIP_ATTACK_SPEED_MODIFIER,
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
                                WeaponMechanics.WHIP_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                WeaponMechanics.WHIP_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                WeaponMechanics.WHIP_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    /**
     * Returns {@code true} if the target is currently standing in/on a LatexCraft goo block
     * ({@code latex_goo_trap} or {@code solid_goo_block}) or afflicted with the goo-sprayer
     * snare combination ({@link MobEffects#SLOWNESS} + {@link MobEffects#OOZING}).
     */
    public static boolean isStuckInGoo(Entity target) {
        if (target == null) {
            return false;
        }
        Level level = target.level();
        BlockPos pos = target.blockPosition();
        if (!GooImmunityHelper.hasGooImmunity(target)
                && (isGooBlock(target.getInBlockState())
                        || isGooBlock(level.getBlockState(pos))
                        || isGooBlock(level.getBlockState(pos.below())))) {
            return true;
        }
        if (target instanceof LivingEntity living) {
            return living.hasEffect(MobEffects.SLOWNESS) && living.hasEffect(MobEffects.OOZING);
        }
        return false;
    }

    private static boolean isGooBlock(BlockState state) {
        if (state == null || state.isAir()) {
            return false;
        }
        Identifier blockId = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        return GOO_TRAP_ID.equals(blockId) || SOLID_GOO_ID.equals(blockId);
    }

    @Override
    public float getAttackDamageBonus(Entity target, float damage, DamageSource damageSource) {
        return WeaponMechanics.computeWhipGooBonusDamage(damage, isStuckInGoo(target));
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (attacker.level() instanceof ServerLevel serverLevel) {
            serverLevel.playSound(
                    null,
                    target.getX(),
                    target.getY(),
                    target.getZ(),
                    ModSounds.WHIP_CRACK.get(),
                    SoundSource.PLAYERS,
                    0.85f,
                    1.05f + serverLevel.getRandom().nextFloat() * 0.2f
            );
            if (isStuckInGoo(target)) {
                serverLevel.sendParticles(
                        ParticleTypes.ITEM_SLIME,
                        target.getX(),
                        target.getY() + target.getBbHeight() * 0.5,
                        target.getZ(),
                        10,
                        0.3,
                        0.3,
                        0.3,
                        0.08
                );
                serverLevel.sendParticles(
                        ParticleTypes.CRIT,
                        target.getX(),
                        target.getY() + target.getBbHeight() * 0.6,
                        target.getZ(),
                        6,
                        0.25,
                        0.25,
                        0.25,
                        0.12
                );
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
            performWhipCrack(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performWhipCrack(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        Vec3 eye = player.getEyePosition();
        Vec3 look = player.getLookAngle();
        double range = WeaponMechanics.WHIP_CRACK_RANGE;
        Vec3 end = eye.add(look.scale(range));

        // Clip whip crack against solid colliders first so it never strikes or pulls through walls
        BlockHitResult blockHit = level.clip(new ClipContext(
                eye,
                end,
                ClipContext.Block.COLLIDER,
                ClipContext.Fluid.NONE,
                player
        ));
        Vec3 clippedEnd = blockHit.getType() != HitResult.Type.MISS ? blockHit.getLocation() : end;
        AABB searchBox = new AABB(eye, clippedEnd).inflate(1.0);

        EntityHitResult hit = ProjectileUtil.getEntityHitResult(
                level,
                player,
                eye,
                clippedEnd,
                searchBox,
                entity -> entity instanceof LivingEntity living && isValidWhipTarget(player, living),
                0.45f
        );

        level.playSound(
                null,
                player.getX(),
                player.getY(),
                player.getZ(),
                ModSounds.WHIP_CRACK.get(),
                SoundSource.PLAYERS,
                1.0f,
                0.95f + level.getRandom().nextFloat() * 0.2f
        );

        if (hit != null && hit.getEntity() instanceof LivingEntity target) {
            boolean stuckInGoo = isStuckInGoo(target);
            float snapDamage = WeaponMechanics.computeWhipTotalDamage(
                    WeaponMechanics.WHIP_CRACK_BASE_DAMAGE,
                    stuckInGoo
            );
            if (target.hurtServer(level, level.damageSources().playerAttack(player), snapDamage)) {
                double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
                if (WeaponMechanics.isWhipPullableTarget(kbRes, target.getBbWidth(), target.getBbHeight())) {
                    double dx = player.getX() - target.getX();
                    double dz = player.getZ() - target.getZ();
                    WeaponMechanics.Vec3d pull = WeaponMechanics.computeWhipPullVector(dx, dz, kbRes);
                    Vec3 current = target.getDeltaMovement();
                    target.setDeltaMovement(
                            current.x * 0.35 + pull.x(),
                            Math.max(current.y, pull.y()),
                            current.z * 0.35 + pull.z()
                    );
                    target.needsSync = true;
                    if (target instanceof ServerPlayer serverPlayer) {
                        serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
                    }
                }
            }

            spawnWhipTrail(level, eye, hit.getLocation(), stuckInGoo);
            stack.hurtAndBreak(1, player, slotForHand(hand));
            player.getCooldowns().addCooldown(stack, WeaponMechanics.WHIP_CRACK_HIT_COOLDOWN_TICKS);
        } else {
            Vec3 missEnd = blockHit.getType() != HitResult.Type.MISS
                    ? clippedEnd
                    : eye.add(look.scale(WeaponMechanics.WHIP_TOTAL_REACH));
            spawnWhipTrail(level, eye, missEnd, false);
            player.getCooldowns().addCooldown(stack, WeaponMechanics.WHIP_CRACK_MISS_COOLDOWN_TICKS);
        }
    }

    private static boolean isValidWhipTarget(Player player, LivingEntity target) {
        if (target == null
                || target == player
                || !target.isAlive()
                || target.isSpectator()
                || target.isAlliedTo(player)) {
            return false;
        }
        if (target instanceof Player other) {
            return !other.isCreative() && player.canHarmPlayer(other);
        }
        if (target instanceof TamableAnimal pet && pet.isOwnedBy(player)) {
            return false;
        }
        return true;
    }

    private static void spawnWhipTrail(ServerLevel level, Vec3 start, Vec3 end, boolean gooBurst) {
        int steps = 10;
        for (int i = 2; i <= steps; i++) {
            double t = (double) i / steps;
            double x = start.x + (end.x - start.x) * t;
            double y = start.y + (end.y - start.y) * t;
            double z = start.z + (end.z - start.z) * t;
            level.sendParticles(
                    i == steps ? ParticleTypes.CRIT : ParticleTypes.CLOUD,
                    x,
                    y,
                    z,
                    i == steps ? 4 : 1,
                    0.04,
                    0.04,
                    0.04,
                    0.02
            );
        }
        if (gooBurst) {
            level.sendParticles(ParticleTypes.ITEM_SLIME, end.x, end.y, end.z, 10, 0.25, 0.25, 0.25, 0.08);
        }
    }

    private static EquipmentSlot slotForHand(InteractionHand hand) {
        return hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND;
    }
}
