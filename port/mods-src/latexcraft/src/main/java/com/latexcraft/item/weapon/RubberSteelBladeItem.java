package com.latexcraft.item.weapon;

import com.latexcraft.ModIds;
import com.latexcraft.ModSounds;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.DamageTypeTags;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemUseAnimation;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.event.entity.living.LivingIncomingDamageEvent;

/**
 * Sleek Glossy Rubber-Steel Blade ({@code latexcraft:rubber_steel_blade}).
 *
 * <p>High-DPS greatsword/katana with an elastic parry stance on right-click: holding right-click
 * enters {@link ItemUseAnimation#BLOCK}, mitigating incoming damage (60% standard, 80% perfect
 * timing) and rebounding attackers backward with {@link ModSounds#RUBBER_BOUNCE}.
 */
public class RubberSteelBladeItem extends Item {
    public static final Identifier SWEEPING_MODIFIER_ID = ModIds.id("blade_sweeping_ratio");
    private static final ThreadLocal<Boolean> PARRY_IN_PROGRESS =
            ThreadLocal.withInitial(() -> Boolean.FALSE);

    public RubberSteelBladeItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                RubberSteelMaterial.DURABILITY,
                WeaponMechanics.BLADE_ATTACK_DAMAGE_MODIFIER,
                WeaponMechanics.BLADE_ATTACK_SPEED_MODIFIER,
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
                                WeaponMechanics.BLADE_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                WeaponMechanics.BLADE_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.SWEEPING_DAMAGE_RATIO,
                        new AttributeModifier(
                                SWEEPING_MODIFIER_ID,
                                WeaponMechanics.BLADE_SWEEPING_RATIO_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public ItemUseAnimation getUseAnimation(ItemStack stack) {
        return ItemUseAnimation.BLOCK;
    }

    @Override
    public int getUseDuration(ItemStack stack, LivingEntity entity) {
        return WeaponMechanics.BLADE_PARRY_MAX_USE_TICKS;
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        player.startUsingItem(hand);
        return InteractionResult.CONSUME;
    }

    @Override
    public ItemStack finishUsingItem(ItemStack stack, Level level, LivingEntity entity) {
        if (!level.isClientSide() && entity instanceof Player player) {
            player.getCooldowns().addCooldown(stack, WeaponMechanics.BLADE_PARRY_RECOVERY_COOLDOWN_TICKS);
        }
        return stack;
    }

    /**
     * Registered on {@code NeoForge.EVENT_BUS} by {@link WeaponRegistry#init()} to resolve elastic
     * parry mitigation and attacker rebound while holding the blade's guard stance.
     */
    public static void onLivingIncomingDamage(LivingIncomingDamageEvent event) {
        if (Boolean.TRUE.equals(PARRY_IN_PROGRESS.get())) {
            return;
        }
        LivingEntity defender = event.getEntity();
        if (defender.level().isClientSide() || !defender.isUsingItem()) {
            return;
        }

        ItemStack activeStack = defender.getUseItem();
        if (!(activeStack.getItem() instanceof RubberSteelBladeItem)) {
            return;
        }

        DamageSource source = event.getSource();
        if (event.getAmount() <= 0.0f
                || source.is(DamageTypeTags.BYPASSES_INVULNERABILITY)
                || source.is(DamageTypeTags.BYPASSES_SHIELD)
                || source.is(DamageTypeTags.IS_FALL)
                || source.is(DamageTypeTags.IS_FIRE)
                || source.is(DamageTypeTags.IS_DROWNING)
                || source.is(DamageTypeTags.WITCH_RESISTANT_TO)) {
            return;
        }

        int elapsedTicks = WeaponMechanics.BLADE_PARRY_MAX_USE_TICKS - defender.getUseItemRemainingTicks();
        boolean perfectParry = WeaponMechanics.isPerfectParry(elapsedTicks);
        float reducedDamage = WeaponMechanics.computeBladeParryDamage(event.getAmount(), perfectParry);
        event.setAmount(reducedDamage);

        // Consume guard stance, durability, and cooldown BEFORE counter-attacking to prevent re-entrancy loops
        InteractionHand usedHand = defender.getUsedItemHand();
        activeStack.hurtAndBreak(
                1,
                defender,
                usedHand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND
        );
        defender.stopUsingItem();

        if (defender instanceof Player player) {
            int cooldown = perfectParry
                    ? WeaponMechanics.BLADE_PERFECT_PARRY_COOLDOWN_TICKS
                    : WeaponMechanics.BLADE_PARRY_COOLDOWN_TICKS;
            player.getCooldowns().addCooldown(activeStack, cooldown);
        }

        if (defender.level() instanceof ServerLevel serverLevel) {
            if (source.getEntity() instanceof LivingEntity attacker
                    && attacker != defender
                    && source.getDirectEntity() == attacker
                    && !source.is(DamageTypeTags.IS_PROJECTILE)) {
                if (!(attacker instanceof Player attackerPlayer && attackerPlayer.isCreative())) {
                    double dx = attacker.getX() - defender.getX();
                    double dz = attacker.getZ() - defender.getZ();
                    WeaponMechanics.Vec3d rebound =
                            WeaponMechanics.computeBladeReboundVector(dx, dz, perfectParry);
                    Vec3 current = attacker.getDeltaMovement();
                    attacker.setDeltaMovement(
                            current.x * 0.2 + rebound.x(),
                            Math.max(current.y, rebound.y()),
                            current.z * 0.2 + rebound.z()
                    );
                    attacker.needsSync = true;
                    if (attacker instanceof ServerPlayer serverPlayer) {
                        serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
                    }
                }

                if (perfectParry) {
                    DamageSource counterSource = defender instanceof Player player
                            ? serverLevel.damageSources().playerAttack(player)
                            : serverLevel.damageSources().mobAttack(defender);
                    PARRY_IN_PROGRESS.set(Boolean.TRUE);
                    try {
                        attacker.hurtServer(
                                serverLevel,
                                counterSource,
                                WeaponMechanics.BLADE_PERFECT_PARRY_COUNTER_DAMAGE
                        );
                    } finally {
                        PARRY_IN_PROGRESS.set(Boolean.FALSE);
                    }
                }
            }

            serverLevel.playSound(
                    null,
                    defender.getX(),
                    defender.getY(),
                    defender.getZ(),
                    ModSounds.RUBBER_BOUNCE.get(),
                    SoundSource.PLAYERS,
                    1.0f,
                    perfectParry ? 1.25f : 0.95f
            );

            serverLevel.sendParticles(
                    ParticleTypes.SWEEP_ATTACK,
                    defender.getX(),
                    defender.getY() + defender.getBbHeight() * 0.6,
                    defender.getZ(),
                    1,
                    0.0,
                    0.0,
                    0.0,
                    0.0
            );
            serverLevel.sendParticles(
                    ParticleTypes.SMALL_GUST,
                    defender.getX(),
                    defender.getY() + defender.getBbHeight() * 0.5,
                    defender.getZ(),
                    perfectParry ? 8 : 4,
                    0.45,
                    0.25,
                    0.45,
                    0.08
            );
        }
    }
}
