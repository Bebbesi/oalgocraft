package com.latexcraft.v3.weapon.tactical;

import com.latexcraft.ModSounds;
import com.latexcraft.block.GooImmunityHelper;
import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.List;
import java.util.Optional;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.HolderSet;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.DamageTypeTags;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.BlocksAttacks;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.item.enchantment.Repairable;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.event.entity.living.LivingShieldBlockEvent;

/**
 * Reinforced Rubber-Steel Ferro-Polymer Riot Shield
 * ({@code latexcraft:v3_ferro_polymer_riot_shield}).
 *
 * <p>Uses MC 26.4 {@link DataComponents#BLOCKS_ATTACKS} for snappy ballistic blocking ({@code 0.15s}
 * raise delay, {@code 98°} horizontal guard arc, {@code 1280} durability, fire-resistant). Blocking
 * a direct melee strike reflects elastic knockback onto the attacker and briefly coats them in
 * glossy black goo ({@code goo_coated_black}) with brief stagger slowness.
 */
public final class FerroPolymerRiotShieldItem extends Item {

    private static final DustParticleOptions BLACK_GOO_BURST =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 1.05F);
    private static final DustParticleOptions STEEL_SPARK_DUST =
            new DustParticleOptions(0x9FB0C4, 0.85F);

    public FerroPolymerRiotShieldItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .durability(TacticalGearMath.RIOT_SHIELD_DURABILITY)
                .rarity(Rarity.RARE)
                .enchantable(14)
                .fireResistant()
                .component(DataComponents.BREAK_SOUND, SoundEvents.SHIELD_BREAK)
                .delayedComponent(DataComponents.BLOCKS_ATTACKS, registries -> new BlocksAttacks(
                        TacticalGearMath.RIOT_SHIELD_BLOCK_DELAY_SECONDS,
                        TacticalGearMath.RIOT_SHIELD_DISABLE_SCALE,
                        List.of(new BlocksAttacks.DamageReduction(
                                TacticalGearMath.RIOT_SHIELD_BLOCK_ARC_DEG,
                                Optional.empty(),
                                0.0F,
                                1.0F
                        )),
                        new BlocksAttacks.ItemDamageFunction(3.0F, 1.0F, 1.0F),
                        Optional.of(registries.getOrThrow(DamageTypeTags.BYPASSES_SHIELD)),
                        Optional.of(SoundEvents.SHIELD_BLOCK),
                        Optional.of(SoundEvents.SHIELD_BREAK)
                ))
                .delayedComponent(DataComponents.REPAIRABLE, registries -> {
                    var itemLookup = registries.lookupOrThrow(Registries.ITEM);
                    return itemLookup.get(TacticalGearIds.FERRO_POLYMER_INGOT_KEY)
                            .<Repairable>map(holder -> new Repairable(HolderSet.direct(holder)))
                            .or(() -> itemLookup.get(TacticalGearIds.RUBBER_STEEL_INGOT_KEY)
                                    .map(holder -> new Repairable(HolderSet.direct(holder))))
                            .orElseGet(() -> new Repairable(itemLookup.getOrThrow(RubberSteelMaterial.REPAIR_ITEMS_TAG)));
                });
    }

    /**
     * Resolves knockback reflection and brief black-goo counter-coating when this riot shield
     * successfully blocks an incoming attack.
     */
    public static void onBlockedHit(LivingShieldBlockEvent event, LivingEntity defender) {
        if (!(defender.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        DamageSource source = event.getDamageSource();
        if (source.is(DamageTypeTags.BYPASSES_SHIELD) || source.is(DamageTypeTags.BYPASSES_INVULNERABILITY)) {
            return;
        }

        // Direct melee rebound + brief black goo coating
        if (!source.is(DamageTypeTags.IS_PROJECTILE)
                && source.getEntity() instanceof LivingEntity attacker
                && source.getDirectEntity() == attacker
                && isValidCounterTarget(defender, attacker)) {
            double dx = attacker.getX() - defender.getX();
            double dz = attacker.getZ() - defender.getZ();
            TacticalGearMath.Vec3d rebound = TacticalGearMath.computeShieldKnockback(
                    dx,
                    dz,
                    TacticalGearMath.RIOT_SHIELD_KNOCKBACK_HORIZONTAL,
                    TacticalGearMath.RIOT_SHIELD_KNOCKBACK_VERTICAL
            );
            Vec3 current = attacker.getDeltaMovement();
            attacker.setDeltaMovement(
                    current.x * 0.25 + rebound.x(),
                    Math.max(current.y, rebound.y()),
                    current.z * 0.25 + rebound.z()
            );
            attacker.needsSync = true;
            if (attacker instanceof ServerPlayer attackerPlayer) {
                attackerPlayer.connection.send(new ClientboundSetEntityMotionPacket(attackerPlayer));
            }

            if (!GooImmunityHelper.hasGooImmunity(attacker)) {
                ModEffectsV2.applyBlackGooCoating(attacker, TacticalGearMath.RIOT_SHIELD_BLACK_GOO_TICKS, 0);
                attacker.addEffect(new MobEffectInstance(
                        MobEffects.SLOWNESS,
                        TacticalGearMath.RIOT_SHIELD_SLOWNESS_TICKS,
                        0,
                        false,
                        true,
                        true
                ));
            }

            serverLevel.sendParticles(
                    BLACK_GOO_BURST,
                    attacker.getX(),
                    attacker.getY() + attacker.getBbHeight() * 0.55,
                    attacker.getZ(),
                    10,
                    0.35,
                    0.30,
                    0.35,
                    0.05
            );
        }

        // Ballistic deflection sparks at shield front
        Vec3 look = defender.getLookAngle();
        double fx = defender.getX() + look.x * 0.7;
        double fy = defender.getY() + defender.getEyeHeight() * 0.78;
        double fz = defender.getZ() + look.z * 0.7;
        serverLevel.sendParticles(STEEL_SPARK_DUST, fx, fy, fz, 6, 0.22, 0.22, 0.22, 0.04);
        serverLevel.sendParticles(ParticleTypes.CRIT, fx, fy, fz, 4, 0.18, 0.18, 0.18, 0.08);

        if (LatexSoundThrottle.tryAcquireEntityCooldown(
                defender,
                TacticalGearMath.SOUND_CHANNEL_RIOT_SHIELD_BLOCK,
                TacticalGearMath.RIOT_SHIELD_COUNTER_SFX_COOLDOWN_TICKS
        )) {
            serverLevel.playSound(
                    null,
                    defender.getX(),
                    defender.getY(),
                    defender.getZ(),
                    ModSounds.RUBBER_BOUNCE.get(),
                    SoundSource.PLAYERS,
                    0.78F,
                    0.96F + serverLevel.getRandom().nextFloat() * 0.12F
            );
        }
    }

    private static boolean isValidCounterTarget(LivingEntity defender, LivingEntity candidate) {
        if (candidate == null || candidate == defender || !candidate.isAlive()) {
            return false;
        }
        if (candidate.isAlliedTo(defender)) {
            return false;
        }
        if (candidate instanceof TamableAnimal pet && pet.isOwnedBy(defender)) {
            return false;
        }
        if (candidate instanceof Player otherPlayer) {
            if (otherPlayer.isCreative() || otherPlayer.isSpectator()) {
                return false;
            }
            if (defender instanceof Player defenderPlayer && !defenderPlayer.canHarmPlayer(otherPlayer)) {
                return false;
            }
        }
        return true;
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
                "tooltip.latexcraft.v3_ferro_polymer_riot_shield.role",
                "Reinforced Rubber-Steel Ballistic Shield (98° guard arc)"
        ).withStyle(ChatFormatting.GRAY));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_ferro_polymer_riot_shield.effect",
                "Blocking melee hits reflects knockback & coats attackers in black goo (5s)."
        ).withStyle(ChatFormatting.AQUA));
    }
}
