package com.latexcraft.v2.relic;

import com.latexcraft.compat.curios.CuriosCompat;
import com.latexcraft.v2.ModSoundsV2;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.living.LivingFallEvent;
import net.neoforged.neoforge.event.entity.living.MobEffectEvent;
import net.neoforged.neoforge.event.tick.EntityTickEvent;

/**
 * Common/server NeoForge event handler powering Wave v1.0.66 Boss 9 &amp; Boss 10 Relic Charms
 * across optional Curios {@code charm} slot, offhand, and player inventory.
 *
 * <p>Handles:
 * <ul>
 *   <li>{@link MobEffectEvent.Applicable}: blocks {@code Poison} and {@code Wither} immediately for
 *       {@code hydra_regeneration_charm} bearers.</li>
 *   <li>{@link LivingFallEvent}: feathered twilight landing cushion for {@code archon_eclipse_charm}
 *       bearers so eclipse glides always land safely.</li>
 *   <li>{@link EntityTickEvent.Post}: responsive 4-tick airborne Slow-Fall glide engagement for
 *       {@code archon_eclipse_charm} and throttled 20-tick zero-GC passive pulses for charms
 *       equipped in optional Curios {@code charm} slot.</li>
 * </ul>
 *
 * <p>ZERO client imports, ZERO direct Curios API constant-pool references (delegates solely through
 * {@link CuriosCompat}), and ZERO static entity/level maps.
 */
public final class BossCharmEventsV8 {

    public static final String CURIOS_CHARM_SLOT = "charm";

    private static final DustParticleOptions ECLIPSE_LANDING_DUST =
            new DustParticleOptions(PantheonV8Math.SCYTHE_GOLD_RGB, 1.00F);

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private BossCharmEventsV8() {}

    /** Idempotently attaches all V8 Boss Relic Charm listeners to {@code gameEventBus}. */
    public static void register(IEventBus gameEventBus) {
        if (gameEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(BossCharmEventsV8::onMobEffectApplicable);
        gameEventBus.addListener(BossCharmEventsV8::onLivingFall);
        gameEventBus.addListener(BossCharmEventsV8::onEntityTick);
    }

    public static boolean isRegistered() {
        return REGISTERED.get();
    }

    /**
     * Zero-GC check returning {@code true} when {@code player} carries {@code type} in inventory,
     * hotbar, offhand, OR equipped inside optional Curios {@code charm} slot.
     */
    public static boolean hasActiveCharm(Player player, BossRelicCharmV8Type type) {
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

    private static void onMobEffectApplicable(MobEffectEvent.Applicable event) {
        if (!(event.getEntity() instanceof Player player) || player.level().isClientSide()) {
            return;
        }
        MobEffectInstance effect = event.getEffectInstance();
        if (effect == null) {
            return;
        }
        if ((effect.is(MobEffects.POISON) || effect.is(MobEffects.WITHER))
                && hasActiveCharm(player, BossRelicCharmV8Type.HYDRA_REGENERATION_CHARM)) {
            event.setResult(MobEffectEvent.Applicable.Result.DO_NOT_APPLY);
        }
    }

    private static void onLivingFall(LivingFallEvent event) {
        if (!(event.getEntity() instanceof Player player) || player.level().isClientSide()) {
            return;
        }
        if (player.isShiftKeyDown()) {
            return;
        }
        if (!hasActiveCharm(player, BossRelicCharmV8Type.ARCHON_ECLIPSE_CHARM)) {
            return;
        }
        double rawDist = event.getDistance();
        event.setDistance(0.0F);
        event.setDamageMultiplier(0.0F);
        event.setCanceled(true);

        if (rawDist >= 3.5 && player.level() instanceof ServerLevel serverLevel
                && serverLevel.hasNearbyAlivePlayer(player.getX(), player.getY(), player.getZ(), 48.0)) {
            serverLevel.sendParticles(
                    ECLIPSE_LANDING_DUST,
                    player.getX(),
                    player.getY() + 0.15,
                    player.getZ(),
                    8,
                    0.42,
                    0.10,
                    0.42,
                    0.03
            );
            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    ModSoundsV2.V7_WRAITH_CHIME.get(),
                    SoundSource.PLAYERS,
                    0.42F,
                    1.26F
            );
        }
    }

    private static void onEntityTick(EntityTickEvent.Post event) {
        if (!(event.getEntity() instanceof Player player)
                || player.level().isClientSide()
                || !player.isAlive()
                || player.isSpectator()) {
            return;
        }
        if (!(player.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        long gameTime = serverLevel.getGameTime();
        int entityId = player.getId();

        // 1. Responsive 4-tick airborne glide trigger for Archon Eclipse Charm
        if (!player.onGround()
                && !player.isShiftKeyDown()
                && PantheonV8Math.shouldPollGlide(gameTime, entityId)
                && hasActiveCharm(player, BossRelicCharmV8Type.ARCHON_ECLIPSE_CHARM)) {
            BossRelicCharmV8Item.applyEclipseGlideIfFalling(player);
        }

        // 2. Throttled 20-tick Curios charm-slot passive pulse (inventory/offhand handled by inventoryTick)
        if (!CuriosCompat.isCuriosLoaded() || !PantheonV8Math.shouldTickPassive(gameTime, entityId)) {
            return;
        }
        for (BossRelicCharmV8Type type : BossRelicCharmV8Type.VALUES) {
            if (CuriosCompat.hasCurioInSlot(player, CURIOS_CHARM_SLOT, type.stackMatcher())) {
                BossRelicCharmV8Item.applyPassiveEffect(serverLevel, player, type);
            }
        }
    }
}
