package com.oalgocraft.core.compat;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.compat.CuriosCompat.CurioSlotSnapshot;
import com.oalgocraft.core.compat.CuriosCompat.PlaceResult;
import com.oalgocraft.core.compat.CuriosCompat.SlotPlaceOutcome;
import com.oalgocraft.core.compat.GravestoneCuriosData.SlotHint;
import com.oalgocraft.core.rules.AgeLock;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Function;
import java.util.function.Predicate;
import net.minecraft.core.NonNullList;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.common.util.FakePlayer;
import net.neoforged.neoforge.event.entity.living.LivingDeathEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;

/**
 * Bridges Max Henkel's Gravestone mod with Curios 26.4 so breaking/picking up a gravestone restores Curios items
 * back into their original active &amp; cosmetic Curios slots instead of dumping them loose into the player's inventory.
 */
public final class GravestoneCuriosSupport {
    private static final ConcurrentHashMap<UUID, List<SlotHint>> PENDING_DEATH_CURIOS = new ConcurrentHashMap<>();

    private GravestoneCuriosSupport() {
    }

    public static void registerEvents() {
        NeoForge.EVENT_BUS.addListener(EventPriority.HIGHEST, GravestoneCuriosSupport::onLivingDeath);
        NeoForge.EVENT_BUS.addListener(GravestoneCuriosSupport::onPlayerLogout);
        NeoForge.EVENT_BUS.addListener(GravestoneCuriosSupport::onPlayerRespawn);
        NeoForge.EVENT_BUS.addListener(GravestoneCuriosSupport::onServerStopped);
    }

    private static void onLivingDeath(LivingDeathEvent event) {
        if (event.isCanceled()) return;
        if (!(event.getEntity() instanceof ServerPlayer player) || player instanceof FakePlayer || player.isSpectator()) return;
        List<CurioSlotSnapshot> snap = CuriosCompat.snapshotEquipped(player);
        if (snap.isEmpty()) {
            PENDING_DEATH_CURIOS.remove(player.getUUID());
            return;
        }
        List<SlotHint> hints = new ArrayList<>(snap.size());
        for (CurioSlotSnapshot entry : snap) {
            ItemStack stack = entry.stack();
            if (stack == null || stack.isEmpty()) continue;
            String itemId = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
            hints.add(new SlotHint(entry.slotId(), entry.slotIndex(), entry.cosmetic(), itemId, stack.getCount()));
        }
        if (hints.isEmpty()) {
            PENDING_DEATH_CURIOS.remove(player.getUUID());
        } else {
            PENDING_DEATH_CURIOS.put(player.getUUID(), List.copyOf(hints));
        }
    }

    private static void onPlayerLogout(PlayerEvent.PlayerLoggedOutEvent event) {
        PENDING_DEATH_CURIOS.remove(event.getEntity().getUUID());
    }

    private static void onPlayerRespawn(PlayerEvent.PlayerRespawnEvent event) {
        PENDING_DEATH_CURIOS.remove(event.getEntity().getUUID());
    }

    private static void onServerStopped(ServerStoppedEvent event) {
        clearPendingSnapshots();
    }

    static void clearPendingSnapshots() {
        PENDING_DEATH_CURIOS.clear();
    }

    static void putPendingSnapshotForTest(UUID playerId, List<SlotHint> hints) {
        PENDING_DEATH_CURIOS.put(playerId, List.copyOf(hints));
    }

    static int pendingSnapshotCount() {
        return PENDING_DEATH_CURIOS.size();
    }

    /**
     * Called right after Gravestone's {@code DeathEvents.playerDeath(PlayerDeathEvent)} stores a death.
     * Filters the pre-death Curios snapshot down to only items that actually landed in {@code additionalItems}
     * (excluding {@code DropRule.KEEP}/{@code DESTROY} items) and persists them keyed by {@code deathId}.
     */
    public static void onGravestoneDeathStored(
            ServerPlayer player, UUID deathId, NonNullList<ItemStack> additionalItems
    ) {
        if (player == null || player instanceof FakePlayer) return;
        List<SlotHint> snapshot = PENDING_DEATH_CURIOS.remove(player.getUUID());
        if (snapshot == null || snapshot.isEmpty() || deathId == null || additionalItems == null || additionalItems.isEmpty()) {
            return;
        }
        List<ItemDescriptor> additionalDescriptors = new ArrayList<>(additionalItems.size());
        for (ItemStack s : additionalItems) {
            if (s != null && !s.isEmpty()) {
                additionalDescriptors.add(new ItemDescriptor(
                        BuiltInRegistries.ITEM.getKey(s.getItem()).toString(), s.getCount()));
            }
        }
        List<SlotHint> matched = matchSnapshotToAdditional(snapshot, additionalDescriptors);
        if (matched.isEmpty()) return;
        GravestoneCuriosData data = GravestoneCuriosData.get(player.level().getServer());
        if (data != null) {
            data.put(deathId, matched);
        }
    }

    /**
     * Called at {@code @At("HEAD")} of {@code GraveStoneBlock.fillPlayerInventory(Player, Death)}.
     * Restores Curios items out of {@code graveAdditional} into their exact saved slots (or first empty valid Curios
     * slot for legacy gravestones), appending any displaced items back to {@code graveAdditional} so Gravestone puts
     * them into the player's inventory or drops them safely.
     */
    public static void restoreCuriosFromDeath(
            Player player, UUID deathId, NonNullList<ItemStack> graveAdditional
    ) {
        if (!(player instanceof ServerPlayer serverPlayer)
                || serverPlayer instanceof FakePlayer
                || serverPlayer.level().isClientSide()) return;
        GravestoneCuriosData data = GravestoneCuriosData.get(serverPlayer.level().getServer());
        List<SlotHint> savedHints = data != null ? data.remove(deathId) : List.of();
        if (graveAdditional == null || graveAdditional.isEmpty()) return;

        try {
            List<ItemStack> working = new ArrayList<>(graveAdditional.size());
            for (ItemStack s : graveAdditional) {
                if (s != null && !s.isEmpty()) {
                    working.add(s);
                }
            }
            if (working.isEmpty()) return;

            List<ItemStack> remaining = restoreStacks(
                    working,
                    savedHints,
                    s -> BuiltInRegistries.ITEM.getKey(s.getItem()).toString(),
                    ItemStack::getCount,
                    (hint, stack) -> CuriosCompat.tryPlaceInSlot(
                            serverPlayer, hint.slotId(), hint.slotIndex(), hint.cosmetic(), stack),
                    stack -> CuriosCompat.tryEquipFirstEmptySlot(serverPlayer, stack),
                    stack -> AgeLock.isLocked(serverPlayer, stack));

            graveAdditional.clear();
            graveAdditional.addAll(remaining);
        } catch (Throwable t) {
            OalgoCraft.LOG.warn("[oalgocraft] error restoring Curios from gravestone {}", deathId, t);
        }
    }

    // ---- Pure, unit-testable matching and restoration engine ----

    record ItemDescriptor(String itemId, int count) {
    }

    @FunctionalInterface
    interface SlotPlacer<T> {
        PlaceOutcome<T> place(SlotHint hint, T item);
    }

    @FunctionalInterface
    interface FallbackPlacer<T> {
        boolean equipFirstEmpty(T item);
    }

    record PlaceOutcome<T>(PlaceResult result, T displaced) {
    }

    static List<SlotHint> matchSnapshotToAdditional(List<SlotHint> snapshot, List<ItemDescriptor> additional) {
        if (snapshot.isEmpty() || additional.isEmpty()) return List.of();
        boolean[] used = new boolean[additional.size()];
        List<SlotHint> matched = new ArrayList<>();
        for (SlotHint hint : snapshot) {
            int idx = findMatchingIndex(additional, used, hint.itemId(), hint.count());
            if (idx >= 0) {
                used[idx] = true;
                matched.add(hint);
            }
        }
        return matched;
    }

    private static int findMatchingIndex(List<ItemDescriptor> list, boolean[] used, String itemId, int count) {
        int fallback = -1;
        for (int i = 0; i < list.size(); i++) {
            if (used[i]) continue;
            ItemDescriptor d = list.get(i);
            if (!d.itemId().equals(itemId)) continue;
            if (d.count() == count) return i;
            if (fallback < 0) fallback = i;
        }
        return fallback;
    }

    private static List<ItemStack> restoreStacks(
            List<ItemStack> working,
            List<SlotHint> savedHints,
            Function<ItemStack, String> idFn,
            Function<ItemStack, Integer> countFn,
            java.util.function.BiFunction<SlotHint, ItemStack, SlotPlaceOutcome> exactPlacer,
            FallbackPlacer<ItemStack> fallbackPlacer,
            Predicate<ItemStack> isAgeLocked
    ) {
        return restoreGeneric(
                working,
                savedHints,
                idFn,
                countFn,
                (hint, stack) -> {
                    SlotPlaceOutcome o = exactPlacer.apply(hint, stack);
                    return new PlaceOutcome<>(o.result(), o.displaced().isEmpty() ? null : o.displaced());
                },
                fallbackPlacer,
                isAgeLocked);
    }

    static <T> List<T> restoreGeneric(
            List<T> working,
            List<SlotHint> savedHints,
            Function<T, String> idFn,
            Function<T, Integer> countFn,
            SlotPlacer<T> exactPlacer,
            FallbackPlacer<T> fallbackPlacer
    ) {
        return restoreGeneric(working, savedHints, idFn, countFn, exactPlacer, fallbackPlacer, item -> false);
    }

    static <T> List<T> restoreGeneric(
            List<T> working,
            List<SlotHint> savedHints,
            Function<T, String> idFn,
            Function<T, Integer> countFn,
            SlotPlacer<T> exactPlacer,
            FallbackPlacer<T> fallbackPlacer,
            Predicate<T> isAgeLocked
    ) {
        List<T> pool = new ArrayList<>(working.size());
        List<T> lockedKeptLoose = new ArrayList<>();
        for (T item : working) {
            if (isAgeLocked != null && isAgeLocked.test(item)) {
                lockedKeptLoose.add(item);
            } else {
                pool.add(item);
            }
        }
        List<T> displaced = new ArrayList<>();

        // Pass 1: exact saved (slotId, slotIndex, cosmetic) placement
        if (savedHints != null && !savedHints.isEmpty()) {
            for (SlotHint hint : savedHints) {
                int matchIdx = findMatchingStackIndex(pool, idFn, countFn, hint.itemId(), hint.count());
                if (matchIdx < 0) continue;
                T item = pool.get(matchIdx);
                PlaceOutcome<T> outcome = exactPlacer.place(hint, item);
                if (outcome.result() == PlaceResult.PLACED) {
                    pool.remove(matchIdx);
                } else if (outcome.result() == PlaceResult.SWAPPED) {
                    pool.remove(matchIdx);
                    if (outcome.displaced() != null) {
                        displaced.add(outcome.displaced());
                    }
                }
            }
        }

        // Pass 2: auto-equip any remaining valid Curios (legacy gravestones or slot-count fallback)
        List<T> leftover = new ArrayList<>(pool.size() + displaced.size() + lockedKeptLoose.size());
        for (T item : pool) {
            if (!fallbackPlacer.equipFirstEmpty(item)) {
                leftover.add(item);
            }
        }
        leftover.addAll(displaced);
        leftover.addAll(lockedKeptLoose);
        return leftover;
    }

    private static <T> int findMatchingStackIndex(
            List<T> pool,
            Function<T, String> idFn,
            Function<T, Integer> countFn,
            String itemId,
            int count
    ) {
        int fallback = -1;
        for (int i = 0; i < pool.size(); i++) {
            T item = pool.get(i);
            if (!itemId.equals(idFn.apply(item))) continue;
            if (countFn.apply(item) == count) return i;
            if (fallback < 0) fallback = i;
        }
        return fallback;
    }
}
