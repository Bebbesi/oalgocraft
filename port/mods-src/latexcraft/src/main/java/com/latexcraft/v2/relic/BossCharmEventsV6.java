package com.latexcraft.v2.relic;

import com.latexcraft.compat.curios.CuriosCompat;
import com.latexcraft.v2.ModSoundsV2;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.DamageTypeTags;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.living.LivingDamageEvent;
import net.neoforged.neoforge.event.entity.living.LivingFallEvent;
import net.neoforged.neoforge.event.entity.living.LivingIncomingDamageEvent;
import net.neoforged.neoforge.event.entity.living.LivingKnockBackEvent;
import net.neoforged.neoforge.event.tick.EntityTickEvent;

/**
 * Common/server NeoForge event handler powering Wave v1.0.64 Boss 5 &amp; Boss 6 Relic Charms
 * across optional Curios {@code charm} slot, offhand, and player inventory.
 *
 * <p>Handles:
 * <ul>
 *   <li>{@link LivingFallEvent}: full fall-damage negation + amethyst veil cushion particles for
 *       {@code empress_velvet_veil_charm}.</li>
 *   <li>{@link LivingIncomingDamageEvent}: full fire/lava/magma immunity + fire extinguish for
 *       {@code colossus_magma_core_charm}.</li>
 *   <li>{@link LivingKnockBackEvent}: 80% knockback resistance for
 *       {@code colossus_magma_core_charm}.</li>
 *   <li>{@link LivingDamageEvent.Post}: burning melee retaliation (4s ignite + 3.5F molten fire
 *       damage + ember burst, recursion-guarded against fire sources) for
 *       {@code colossus_magma_core_charm}.</li>
 *   <li>{@link EntityTickEvent.Post}: throttled 20-tick zero-GC passive pulse when equipped inside
 *       Curios's {@code charm} slot.</li>
 * </ul>
 *
 * <p>ZERO client imports, ZERO direct Curios API constant-pool references
 * (delegates solely through {@link CuriosCompat}), and ZERO static entity/level maps.
 */
public final class BossCharmEventsV6 {

    public static final String CURIOS_CHARM_SLOT = "charm";

    private static final DustParticleOptions AMETHYST_CUSHION_DUST =
            new DustParticleOptions(0xC966FF, 1.05F);
    private static final DustParticleOptions MOLTEN_RETALIATION_DUST =
            new DustParticleOptions(0xF68624, 1.15F);

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private BossCharmEventsV6() {}

    /** Idempotently attaches all V6 Boss Relic Charm listeners to {@code gameEventBus}. */
    public static void register(IEventBus gameEventBus) {
        if (gameEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(BossCharmEventsV6::onLivingFall);
        gameEventBus.addListener(BossCharmEventsV6::onLivingIncomingDamage);
        gameEventBus.addListener(BossCharmEventsV6::onLivingKnockBack);
        gameEventBus.addListener(BossCharmEventsV6::onLivingDamagePost);
        gameEventBus.addListener(BossCharmEventsV6::onEntityTick);
    }

    public static boolean isRegistered() {
        return REGISTERED.get();
    }

    /**
     * Zero-GC check returning {@code true} when {@code player} carries {@code type} in inventory,
     * hotbar, offhand, OR equipped inside optional Curios {@code charm} slot.
     */
    public static boolean hasActiveCharm(Player player, BossRelicCharmV6Type type) {
        if (player == null || type == null || !player.isAlive() || player.isSpectator()) {
            return false;
        }
        if (type.matchesStack(player.getItemBySlot(EquipmentSlot.OFFHAND))) {
            return true;
        }
        Inventory inventory = player.getInventory();
        int size = inventory.getContainerSize();
        for (int i = 0; i < size; i++) {
            if (type.matchesStack(inventory.getItem(i))) {
                return true;
            }
        }
        return CuriosCompat.hasCurioInSlot(player, CURIOS_CHARM_SLOT, type.stackMatcher());
    }

    private static void onLivingFall(LivingFallEvent event) {
        if (!(event.getEntity() instanceof Player player) || player.level().isClientSide()) {
            return;
        }
        if (!hasActiveCharm(player, BossRelicCharmV6Type.EMPRESS_VELVET_VEIL_CHARM)) {
            return;
        }
        double rawDist = event.getDistance();
        event.setDistance(0.0F);
        event.setDamageMultiplier(0.0F);
        event.setCanceled(true);

        if (rawDist >= BossRelicCharmV6Math.AMETHYST_LANDING_PARTICLE_MIN_FALL
                && player.level() instanceof ServerLevel serverLevel) {
            serverLevel.sendParticles(
                    AMETHYST_CUSHION_DUST,
                    player.getX(),
                    player.getY() + 0.15,
                    player.getZ(),
                    10,
                    0.45,
                    0.12,
                    0.45,
                    0.04);
            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                    SoundSource.PLAYERS,
                    0.55F,
                    1.32F);
        }
    }

    private static void onLivingIncomingDamage(LivingIncomingDamageEvent event) {
        if (!(event.getEntity() instanceof Player player) || player.level().isClientSide()) {
            return;
        }
        if (!event.getSource().is(DamageTypeTags.IS_FIRE)) {
            return;
        }
        if (!hasActiveCharm(player, BossRelicCharmV6Type.COLOSSUS_MAGMA_CORE_CHARM)) {
            return;
        }
        event.setCanceled(true);
        if (player.isOnFire()) {
            player.clearFire();
        }
    }

    private static void onLivingKnockBack(LivingKnockBackEvent event) {
        if (!(event.getEntity() instanceof Player player) || player.level().isClientSide()) {
            return;
        }
        if (!hasActiveCharm(player, BossRelicCharmV6Type.COLOSSUS_MAGMA_CORE_CHARM)) {
            return;
        }
        event.setStrength(BossRelicCharmV6Math.computeColossusKnockbackStrength(event.getStrength()));
    }

    private static void onLivingDamagePost(LivingDamageEvent.Post event) {
        if (!(event.getEntity() instanceof Player player)
                || !(player.level() instanceof ServerLevel serverLevel)
                || event.getInflictedDamage() <= 0.0F) {
            return;
        }
        // Only trigger burning melee retaliation on direct non-projectile, non-fire strikes (prevents recursion!)
        if (event.getSource().is(DamageTypeTags.IS_PROJECTILE) || event.getSource().is(DamageTypeTags.IS_FIRE)) {
            return;
        }
        if (!(event.getSource().getDirectEntity() instanceof LivingEntity attacker)
                || attacker == player
                || !attacker.isAlive()) {
            return;
        }
        if (!hasActiveCharm(player, BossRelicCharmV6Type.COLOSSUS_MAGMA_CORE_CHARM)) {
            return;
        }

        attacker.igniteForSeconds(BossRelicCharmV6Math.RETALIATION_BURN_SECONDS);
        attacker.hurtServer(
                serverLevel,
                serverLevel.damageSources().onFire(),
                BossRelicCharmV6Math.RETALIATION_FIRE_DAMAGE);
        serverLevel.sendParticles(
                MOLTEN_RETALIATION_DUST,
                attacker.getX(),
                attacker.getY() + attacker.getBbHeight() * 0.5,
                attacker.getZ(),
                8,
                0.28,
                0.25,
                0.28,
                0.05);
        serverLevel.sendParticles(
                ParticleTypes.FLAME,
                attacker.getX(),
                attacker.getY() + attacker.getBbHeight() * 0.5,
                attacker.getZ(),
                4,
                0.22,
                0.20,
                0.22,
                0.04);
        serverLevel.playSound(
                null,
                attacker.getX(),
                attacker.getY(),
                attacker.getZ(),
                ModSoundsV2.GRATE_CLANK.get(),
                SoundSource.PLAYERS,
                0.48F,
                1.22F);
    }

    private static void onEntityTick(EntityTickEvent.Post event) {
        if (!CuriosCompat.isCuriosLoaded()) {
            return;
        }
        if (!(event.getEntity() instanceof Player player)
                || player.level().isClientSide()
                || !player.isAlive()
                || player.isSpectator()) {
            return;
        }
        if (!BossRelicCharmV6Math.shouldTickPassive(player.level().getGameTime(), player.getId())) {
            return;
        }
        if (!(player.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        for (BossRelicCharmV6Type type : BossRelicCharmV6Type.VALUES) {
            if (CuriosCompat.hasCurioInSlot(player, CURIOS_CHARM_SLOT, type.stackMatcher())) {
                BossRelicCharmV6Item.applyPassiveEffect(serverLevel, player, type);
            }
        }
    }
}
