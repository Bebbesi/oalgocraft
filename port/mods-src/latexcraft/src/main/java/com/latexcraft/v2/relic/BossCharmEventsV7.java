package com.latexcraft.v2.relic;

import com.latexcraft.compat.curios.CuriosCompat;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.common.NeoForgeMod;
import net.neoforged.neoforge.event.entity.living.MobEffectEvent;
import net.neoforged.neoforge.event.tick.PlayerTickEvent;

/**
 * Common/server NeoForge event handler powering Wave v1.0.65 Boss 7 &amp; Boss 8 Relic Charms
 * across optional Curios {@code charm} slot, offhand, and player inventory.
 *
 * <p>Handles:
 * <ul>
 *   <li>{@link MobEffectEvent.Applicable}: blocks {@code Mining Fatigue} (and viscous
 *       {@code Slowness} while inside liquid latex / liquid goo) for
 *       {@code behemoth_hadal_gill_charm} bearers.</li>
 *   <li>{@link PlayerTickEvent.Post}: throttled 20-tick zero-GC passive pulse when equipped inside
 *       Curios's {@code charm} slot, plus automatic cleanup of the transient liquid-latex swim
 *       attribute whenever a player drops or unequips {@code behemoth_hadal_gill_charm}.</li>
 * </ul>
 *
 * <p>ZERO client imports, ZERO direct Curios API constant-pool references (delegates solely through
 * {@link CuriosCompat}), and ZERO static entity/level maps.
 */
public final class BossCharmEventsV7 {

    public static final String CURIOS_CHARM_SLOT = "charm";

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private BossCharmEventsV7() {}

    /** Idempotently attaches all V7 Boss Relic Charm listeners to {@code gameEventBus}. */
    public static void register(IEventBus gameEventBus) {
        if (gameEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(BossCharmEventsV7::onMobEffectApplicable);
        gameEventBus.addListener(BossCharmEventsV7::onEntityTick);
    }

    public static boolean isRegistered() {
        return REGISTERED.get();
    }

    /**
     * Zero-GC check returning {@code true} when {@code player} carries {@code type} in inventory,
     * hotbar, offhand, OR equipped inside optional Curios {@code charm} slot.
     */
    public static boolean hasActiveCharm(Player player, BossRelicCharmV7Type type) {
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
        MobEffectInstance effectInstance = event.getEffectInstance();
        if (effectInstance == null) {
            return;
        }
        if (effectInstance.is(MobEffects.MINING_FATIGUE)) {
            if (hasActiveCharm(player, BossRelicCharmV7Type.BEHEMOTH_HADAL_GILL_CHARM)) {
                event.setResult(MobEffectEvent.Applicable.Result.DO_NOT_APPLY);
            }
            return;
        }
        if (effectInstance.is(MobEffects.SLOWNESS)
                && player.level() instanceof ServerLevel serverLevel
                && BossRelicCharmV7Item.isInLatexFluid(serverLevel, player)
                && hasActiveCharm(player, BossRelicCharmV7Type.BEHEMOTH_HADAL_GILL_CHARM)) {
            event.setResult(MobEffectEvent.Applicable.Result.DO_NOT_APPLY);
        }
    }

    private static void onEntityTick(PlayerTickEvent.Post event) {
        Player player = event.getEntity();
        if (player.level().isClientSide()) {
            return;
        }
        if (!player.isAlive() || player.isSpectator()) {
            removeHadalSwimModifier(player);
            return;
        }
        if (!BossRelicCharmV7Math.shouldTickPassive(player.level().getGameTime(), player.getId())) {
            return;
        }
        if (!(player.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        // 1. Optional Curios charm-slot passive pulse (inventory/offhand handled by BossRelicCharmV7Item#inventoryTick)
        if (CuriosCompat.isCuriosLoaded()) {
            for (BossRelicCharmV7Type type : BossRelicCharmV7Type.VALUES) {
                if (CuriosCompat.hasCurioInSlot(player, CURIOS_CHARM_SLOT, type.stackMatcher())) {
                    BossRelicCharmV7Item.applyPassiveEffect(serverLevel, player, type);
                }
            }
        }

        // 2. Ensure transient liquid-latex swim modifier never lingers if the charm was dropped/unequipped
        //    Fast-skip fluid + full 41-slot inventory scan when the player does not carry the modifier.
        AttributeInstance swimAttr = player.getAttribute(NeoForgeMod.SWIM_SPEED);
        if (swimAttr != null
                && swimAttr.hasModifier(BossRelicCharmV7Item.HADAL_LATEX_SWIM_MODIFIER_ID)
                && (!BossRelicCharmV7Item.isInLatexFluid(serverLevel, player)
                        || !hasActiveCharm(player, BossRelicCharmV7Type.BEHEMOTH_HADAL_GILL_CHARM))) {
            swimAttr.removeModifier(BossRelicCharmV7Item.HADAL_LATEX_SWIM_MODIFIER_ID);
        }
    }

    private static void removeHadalSwimModifier(Player player) {
        AttributeInstance swimAttr = player.getAttribute(NeoForgeMod.SWIM_SPEED);
        if (swimAttr != null && swimAttr.hasModifier(BossRelicCharmV7Item.HADAL_LATEX_SWIM_MODIFIER_ID)) {
            swimAttr.removeModifier(BossRelicCharmV7Item.HADAL_LATEX_SWIM_MODIFIER_ID);
        }
    }
}
