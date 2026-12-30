package com.latexcraft.v2.relic;

import com.latexcraft.compat.curios.CuriosCompat;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.living.LivingFallEvent;
import net.neoforged.neoforge.event.entity.living.MobEffectEvent;
import net.neoforged.neoforge.event.tick.EntityTickEvent;

/**
 * Common/server NeoForge event handler powering immediate Boss Relic Charm passives and optional
 * Curios {@code charm} slot ticking.
 *
 * <p>Handles:
 * <ul>
 *   <li>{@link LivingFallEvent}: applies {@code architect_kinetic_capacitor}'s -50% fall damage
 *       multiplier and +2.0 safe fall block grace without transient attribute leaks.</li>
 *   <li>{@link MobEffectEvent.Applicable}: grants {@code broodmother_chitin_sigil} proactive
 *       immunity to {@code Poison} and {@code Slowness} at application time.</li>
 *   <li>{@link EntityTickEvent.Post}: when optional Curios is loaded, runs the same 20-tick
 *       zero-GC passive charm pulse for charms equipped inside Curios's {@code charm} slot.</li>
 * </ul>
 *
 * <p>Zero client imports, zero direct {@code top.theillusivec4.curios.*} constant-pool references
 * (delegates solely through {@link CuriosCompat}), and zero static entity/level maps.
 */
public final class BossCharmEventsV4 {

    /** Curios slot identifier matching {@code data/curios/tags/item/charm.json}. */
    public static final String CURIOS_CHARM_SLOT = "charm";

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private BossCharmEventsV4() {}

    /** Idempotently attaches all Boss Relic Charm listeners to {@code gameEventBus}. */
    public static void register(IEventBus gameEventBus) {
        if (gameEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(BossCharmEventsV4::onLivingFall);
        gameEventBus.addListener(BossCharmEventsV4::onMobEffectApplicable);
        gameEventBus.addListener(BossCharmEventsV4::onEntityTick);
    }

    /** Returns {@code true} once Boss Relic Charm game-bus listeners have been attached. */
    public static boolean isRegistered() {
        return REGISTERED.get();
    }

    /**
     * Zero-GC check returning {@code true} when {@code player} carries the given charm anywhere in
     * their inventory/hotbar/offhand OR equipped in the optional Curios {@code charm} slot.
     */
    public static boolean hasActiveCharm(Player player, BossRelicCharmType type) {
        if (player == null || type == null || !player.isAlive() || player.isSpectator()) {
            return false;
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
        if (!hasActiveCharm(player, BossRelicCharmType.ARCHITECT_KINETIC_CAPACITOR)) {
            return;
        }
        event.setDistance(BossRelicCharmMath.computeReducedFallDistance(event.getDistance()));
        event.setDamageMultiplier(BossRelicCharmMath.computeReducedFallMultiplier(event.getDamageMultiplier()));
    }

    private static void onMobEffectApplicable(MobEffectEvent.Applicable event) {
        if (!(event.getEntity() instanceof Player player) || player.level().isClientSide()) {
            return;
        }
        MobEffectInstance instance = event.getEffectInstance();
        if (instance == null || (!instance.is(MobEffects.POISON) && !instance.is(MobEffects.SLOWNESS))) {
            return;
        }
        if (hasActiveCharm(player, BossRelicCharmType.BROODMOTHER_CHITIN_SIGIL)) {
            event.setResult(MobEffectEvent.Applicable.Result.DO_NOT_APPLY);
        }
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
        if (!BossRelicCharmMath.shouldTickPassive(player.level().getGameTime(), player.getId())) {
            return;
        }
        if (!(player.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        for (BossRelicCharmType type : BossRelicCharmType.VALUES) {
            if (CuriosCompat.hasCurioInSlot(player, CURIOS_CHARM_SLOT, type.stackMatcher())) {
                BossRelicCharmItem.applyPassiveEffect(serverLevel, player, type);
            }
        }
    }
}
