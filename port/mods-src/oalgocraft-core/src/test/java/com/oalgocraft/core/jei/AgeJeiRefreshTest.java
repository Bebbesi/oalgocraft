package com.oalgocraft.core.jei;

import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.function.Predicate;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Verifies that restoring previously Age-locked items invokes JEI's runtime refresh hook right
 * after re-adding them so JEI rebuilds {@code ListElementInfo} and updates its Lucene search
 * index (replacing the {@code "???"} display name indexed while locked).
 */
class AgeJeiRefreshTest {
    @Test
    void restoringHiddenStacksRefreshesSearchIndexAfterAdding() {
        AgeJeiVisibility<String, String> visibility = new AgeJeiVisibility<>(s -> s, String::isEmpty);
        Set<String> jeiVisible = new LinkedHashSet<>(List.of("oak_log", "iron_ingot", "diamond_sword", "seared_tank"));
        Set<String> locked = new LinkedHashSet<>(List.of("iron_ingot", "diamond_sword", "seared_tank"));

        List<String> events = new ArrayList<>();
        List<String> refreshed = new ArrayList<>();

        // Initial Age 1 pass: hide locked stacks, no refresh needed.
        visibility.refresh(
                true,
                true,
                () -> List.copyOf(jeiVisible),
                locked::contains,
                show -> {
                    events.add("add:" + show.size());
                    jeiVisible.addAll(show);
                },
                show -> {
                    events.add("refresh:" + show.size());
                    refreshed.addAll(show);
                },
                hide -> {
                    events.add("remove:" + hide.size());
                    jeiVisible.removeAll(hide);
                }
        );

        assertEquals(List.of("remove:3"), events);
        assertEquals(Set.of("oak_log"), jeiVisible);
        assertTrue(refreshed.isEmpty());

        // Unlock all (e.g. /gamemode creative or advancing Ages): must add first, then refresh.
        events.clear();
        locked.clear();
        visibility.refresh(
                true,
                true,
                () -> List.copyOf(jeiVisible),
                locked::contains,
                show -> {
                    events.add("add:" + show.size());
                    jeiVisible.addAll(show);
                },
                show -> {
                    events.add("refresh:" + show.size());
                    refreshed.addAll(show);
                },
                hide -> {
                    events.add("remove:" + hide.size());
                    jeiVisible.removeAll(hide);
                }
        );

        assertEquals(List.of("add:3", "refresh:3"), events);
        assertEquals(Set.of("oak_log", "iron_ingot", "diamond_sword", "seared_tank"), jeiVisible);
        assertEquals(Set.of("iron_ingot", "diamond_sword", "seared_tank"), Set.copyOf(refreshed));
    }

    @Test
    void inactiveSessionSkipsRefreshCallback() {
        AgeJeiVisibility<String, String> visibility = new AgeJeiVisibility<>(s -> s, String::isEmpty);
        List<String> calls = new ArrayList<>();
        Predicate<String> neverLocked = s -> false;

        visibility.refresh(
                true,
                false,
                () -> {
                    calls.add("supply");
                    return List.of("iron_ingot");
                },
                neverLocked,
                show -> calls.add("add"),
                show -> calls.add("refresh"),
                hide -> calls.add("remove")
        );

        assertTrue(calls.isEmpty());
    }

    @Test
    void initialPassRefreshesUnlockedHigherAgeStacksWhenAgeSyncRacedAheadOfJeiStartup() {
        AgeJeiVisibility<String, String> visibility = new AgeJeiVisibility<>(s -> s, String::isEmpty);
        // Simulate multiplayer login where AgeSyncPacket(age=3) arrived before onRuntimeAvailable:
        // oak_log (Age 1), iron_ingot (Age 2, unlocked), seared_tank (Age 3, unlocked), diamond_sword (Age 4, still locked).
        Set<String> jeiVisible = new LinkedHashSet<>(List.of("oak_log", "iron_ingot", "seared_tank", "diamond_sword"));
        Set<String> ageAboveOne = Set.of("iron_ingot", "seared_tank", "diamond_sword");
        Set<String> locked = new LinkedHashSet<>(List.of("diamond_sword"));

        List<List<String>> refreshes = new ArrayList<>();
        List<List<String>> removes = new ArrayList<>();

        // First active pass: hides diamond_sword AND refreshes unlocked Age > 1 items (iron_ingot, seared_tank) once.
        visibility.refresh(
                true,
                true,
                () -> List.copyOf(jeiVisible),
                locked::contains,
                ageAboveOne::contains,
                show -> jeiVisible.addAll(show),
                show -> refreshes.add(List.copyOf(show)),
                hide -> {
                    removes.add(List.copyOf(hide));
                    jeiVisible.removeAll(hide);
                }
        );

        assertEquals(List.of(List.of("diamond_sword")), removes);
        assertEquals(List.of(List.of("iron_ingot", "seared_tank")), refreshes);

        // Second pass with no state change must NOT redundantly re-refresh already-synced items.
        visibility.refresh(
                true,
                true,
                () -> List.copyOf(jeiVisible),
                locked::contains,
                ageAboveOne::contains,
                show -> jeiVisible.addAll(show),
                show -> refreshes.add(List.copyOf(show)),
                hide -> jeiVisible.removeAll(hide)
        );

        assertEquals(1, refreshes.size());

        // After logout/rejoin clear(), initialSyncDone resets so the next session refreshes cleanly again.
        visibility.clear();
        visibility.refresh(
                true,
                true,
                () -> List.copyOf(jeiVisible),
                locked::contains,
                ageAboveOne::contains,
                show -> jeiVisible.addAll(show),
                show -> refreshes.add(List.copyOf(show)),
                hide -> jeiVisible.removeAll(hide)
        );

        assertEquals(2, refreshes.size());
        assertEquals(List.of("iron_ingot", "seared_tank"), refreshes.get(1));
    }

    @Test
    void deferredInitialSnapshotDoesNotResurrectStacksRemovedByPeerPlugins() {
        AgeJeiVisibility<String, String> visibility = new AgeJeiVisibility<>(s -> s, String::isEmpty);
        // JEI starts with vanilla/mod items plus AE2 facades and EnderIO soul vials.
        Set<String> jeiVisible = new LinkedHashSet<>(List.of(
                "oak_log", "iron_ingot", "ae2:facade#stone", "enderio:filled_soul_vial#zombie"));
        Set<String> locked = new LinkedHashSet<>(List.of(
                "iron_ingot", "ae2:facade#stone", "enderio:filled_soul_vial#zombie"));

        // Peer plugins (ae2:core, kubejs:jei) remove facades and soul vials during Sending Runtime
        // BEFORE AgeJeiPlugin's mc.schedule(...) callback runs on the next Render tick.
        jeiVisible.remove("ae2:facade#stone");
        jeiVisible.remove("enderio:filled_soul_vial#zombie");

        List<String> restored = new ArrayList<>();
        visibility.refresh(
                true,
                true,
                () -> List.copyOf(jeiVisible),
                locked::contains,
                restored::addAll,
                show -> {},
                jeiVisible::removeAll
        );
        assertEquals(Set.of("oak_log"), jeiVisible);

        // Entering Creative / advancing Ages must restore ONLY iron_ingot — NEVER facades or soul vials.
        locked.clear();
        visibility.refresh(
                true,
                true,
                () -> List.copyOf(jeiVisible),
                locked::contains,
                show -> {
                    restored.addAll(show);
                    jeiVisible.addAll(show);
                },
                show -> {},
                jeiVisible::removeAll
        );
        assertEquals(List.of("iron_ingot"), restored);
        assertEquals(Set.of("oak_log", "iron_ingot"), jeiVisible);
    }

    @Test
    void removesAll13886AgeHiddenStacksInSingleBulkPassWithZeroRedundantLockChecks() {
        AgeJeiVisibility<String, String> visibility = new AgeJeiVisibility<>(s -> s, String::isEmpty);
        int totalVisible = 20_000;
        int lockedCount = 13_886;
        List<String> allStacks = new ArrayList<>(totalVisible);
        Set<String> locked = new java.util.HashSet<>(lockedCount * 2);
        for (int i = 0; i < totalVisible; i++) {
            String id = "mod:item_" + i;
            allStacks.add(id);
            if (i < lockedCount) {
                locked.add(id);
            }
        }

        java.util.concurrent.atomic.AtomicInteger removeCalls = new java.util.concurrent.atomic.AtomicInteger();
        java.util.concurrent.atomic.AtomicInteger addCalls = new java.util.concurrent.atomic.AtomicInteger();
        java.util.concurrent.atomic.AtomicInteger lockChecks = new java.util.concurrent.atomic.AtomicInteger();
        List<Integer> removedBatchSizes = new ArrayList<>();

        int visibleAfter = visibility.refresh(
                true,
                true,
                () -> allStacks,
                stack -> {
                    lockChecks.incrementAndGet();
                    return locked.contains(stack);
                },
                null,
                show -> addCalls.incrementAndGet(),
                null,
                hide -> {
                    removeCalls.incrementAndGet();
                    removedBatchSizes.add(hide.size());
                }
        );

        assertEquals(1, removeCalls.get(), "all 13,886 age-hidden stacks must be removed in ONE single bulk pass");
        assertEquals(List.of(lockedCount), removedBatchSizes);
        assertEquals(0, addCalls.get());
        assertEquals(lockedCount, visibility.hiddenStackCount());
        assertEquals(totalVisible - lockedCount, visibleAfter);
        assertEquals(totalVisible, lockChecks.get(),
                "newly hidden stacks must NOT be re-evaluated a second time inside the same pass");
    }
}
