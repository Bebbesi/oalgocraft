package com.latexcraft.v3.weapon.tactical;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModSoundsV2;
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
 * Crystalline Boss-Tier Prismatic Barrier Aegis
 * ({@code latexcraft:v3_prismatic_barrier_aegis}).
 *
 * <p>Uses MC 26.4 {@link DataComponents#BLOCKS_ATTACKS} ({@code 0.10s} raise delay, {@code 110°}
 * wide barrier arc, {@code 2400} durability, fire-resistant). Blocking an attack releases a
 * glowing prismatic ring pulse that restores minor Absorption ({@code +2.0F}, capped at
 * {@code 4.0F} with a gentle 2.5s pulse cooldown) and gently repulses close melee attackers.
 */
public final class PrismaticBarrierAegisItem extends Item {

    private static final DustParticleOptions PRISM_CYAN = new DustParticleOptions(0x3CE8F4, 1.05F);
    private static final DustParticleOptions PRISM_MAGENTA = new DustParticleOptions(0xD85CF0, 1.05F);
    private static final DustParticleOptions PRISM_GOLD = new DustParticleOptions(0xE6C25A, 0.95F);

    public PrismaticBarrierAegisItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .durability(TacticalGearMath.PRISMATIC_AEGIS_DURABILITY)
                .rarity(Rarity.EPIC)
                .enchantable(18)
                .fireResistant()
                .component(DataComponents.BREAK_SOUND, SoundEvents.SHIELD_BREAK)
                .delayedComponent(DataComponents.BLOCKS_ATTACKS, registries -> new BlocksAttacks(
                        TacticalGearMath.PRISMATIC_AEGIS_BLOCK_DELAY_SECONDS,
                        TacticalGearMath.PRISMATIC_AEGIS_DISABLE_SCALE,
                        List.of(new BlocksAttacks.DamageReduction(
                                TacticalGearMath.PRISMATIC_AEGIS_BLOCK_ARC_DEG,
                                Optional.empty(),
                                0.0F,
                                1.0F
                        )),
                        new BlocksAttacks.ItemDamageFunction(4.0F, 1.0F, 0.85F),
                        Optional.of(registries.getOrThrow(DamageTypeTags.BYPASSES_SHIELD)),
                        Optional.of(SoundEvents.SHIELD_BLOCK),
                        Optional.of(SoundEvents.SHIELD_BREAK)
                ))
                .delayedComponent(DataComponents.REPAIRABLE, registries -> {
                    var itemLookup = registries.lookupOrThrow(Registries.ITEM);
                    return itemLookup.get(TacticalGearIds.AETHER_ELASTOMER_INGOT_KEY)
                            .<Repairable>map(holder -> new Repairable(HolderSet.direct(holder)))
                            .or(() -> itemLookup.get(TacticalGearIds.PRISMATIC_AMBER_GEM_KEY)
                                    .map(holder -> new Repairable(HolderSet.direct(holder))))
                            .orElseGet(() -> new Repairable(itemLookup.getOrThrow(RubberSteelMaterial.REPAIR_ITEMS_TAG)));
                });
    }

    /**
     * Releases a glowing prismatic pulse restoring minor Absorption on a gentle cooldown when this
     * aegis blocks an incoming hit.
     */
    public static void onBlockedHit(LivingShieldBlockEvent event, LivingEntity defender) {
        if (!(defender.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        DamageSource source = event.getDamageSource();
        if (source.is(DamageTypeTags.BYPASSES_SHIELD) || source.is(DamageTypeTags.BYPASSES_INVULNERABILITY)) {
            return;
        }

        // Gentle repulse on close direct melee attackers
        if (!source.is(DamageTypeTags.IS_PROJECTILE)
                && source.getEntity() instanceof LivingEntity attacker
                && source.getDirectEntity() == attacker
                && isValidRepulseTarget(defender, attacker)) {
            double dx = attacker.getX() - defender.getX();
            double dz = attacker.getZ() - defender.getZ();
            TacticalGearMath.Vec3d push = TacticalGearMath.computeShieldKnockback(
                    dx,
                    dz,
                    TacticalGearMath.PRISMATIC_REPULSE_HORIZONTAL,
                    TacticalGearMath.PRISMATIC_REPULSE_VERTICAL
            );
            Vec3 cur = attacker.getDeltaMovement();
            attacker.setDeltaMovement(cur.x * 0.4 + push.x(), Math.max(cur.y, push.y()), cur.z * 0.4 + push.z());
            attacker.needsSync = true;
            if (attacker instanceof ServerPlayer sp) {
                sp.connection.send(new ClientboundSetEntityMotionPacket(sp));
            }
        }

        // Throttled glowing prismatic pulse + minor absorption restoration
        boolean pulseReady = LatexSoundThrottle.tryAcquireEntityCooldown(
                defender,
                TacticalGearMath.SOUND_CHANNEL_PRISMATIC_AEGIS_PULSE,
                TacticalGearMath.PRISMATIC_PULSE_COOLDOWN_TICKS
        );
        if (!pulseReady) {
            return;
        }

        // Restore minor absorption (+2.0F capped at 4.0F) without downgrading stronger existing absorption
        float beforeAbsorption = defender.getAbsorptionAmount();
        MobEffectInstance existing = defender.getEffect(MobEffects.ABSORPTION);
        if (existing == null || existing.getDuration() < 60) {
            int amp = existing != null ? existing.getAmplifier() : 0;
            defender.addEffect(new MobEffectInstance(
                    MobEffects.ABSORPTION,
                    TacticalGearMath.PRISMATIC_ABSORPTION_DURATION_TICKS,
                    amp,
                    false,
                    false,
                    true
            ));
        }
        float restored = TacticalGearMath.computeRestoredAbsorption(
                beforeAbsorption,
                defender.getMaxAbsorption(),
                TacticalGearMath.PRISMATIC_ABSORPTION_RESTORE,
                TacticalGearMath.PRISMATIC_ABSORPTION_CAP
        );
        defender.setAbsorptionAmount(restored);

        // Emit 16-point glowing prismatic barrier ring
        double cy = defender.getY() + defender.getBbHeight() * 0.55;
        for (int i = 0; i < TacticalGearMath.PRISMATIC_PULSE_POINTS; i++) {
            TacticalGearMath.Vec3d pt = TacticalGearMath.samplePrismaticRingPoint(
                    defender.getX(),
                    cy,
                    defender.getZ(),
                    i,
                    TacticalGearMath.PRISMATIC_PULSE_POINTS,
                    TacticalGearMath.PRISMATIC_PULSE_RADIUS
            );
            DustParticleOptions dust = switch (i % 3) {
                case 0 -> PRISM_CYAN;
                case 1 -> PRISM_MAGENTA;
                default -> PRISM_GOLD;
            };
            serverLevel.sendParticles(dust, pt.x(), pt.y(), pt.z(), 1, 0.04, 0.04, 0.04, 0.01);
            if ((i & 3) == 0) {
                serverLevel.sendParticles(ParticleTypes.END_ROD, pt.x(), pt.y() + 0.12, pt.z(), 1, 0.03, 0.03, 0.03, 0.02);
            }
        }

        serverLevel.playSound(
                null,
                defender.getX(),
                defender.getY(),
                defender.getZ(),
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                SoundSource.PLAYERS,
                0.72F,
                1.14F + serverLevel.getRandom().nextFloat() * 0.12F
        );
    }

    private static boolean isValidRepulseTarget(LivingEntity defender, LivingEntity candidate) {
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
                "tooltip.latexcraft.v3_prismatic_barrier_aegis.role",
                "Crystalline Boss-Tier Aegis Shield (110° wide arc)"
        ).withStyle(ChatFormatting.LIGHT_PURPLE));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_prismatic_barrier_aegis.effect",
                "Blocking emits a glowing prismatic pulse restoring minor Absorption (+1 heart, 2.5s CD)."
        ).withStyle(ChatFormatting.AQUA));
    }
}
