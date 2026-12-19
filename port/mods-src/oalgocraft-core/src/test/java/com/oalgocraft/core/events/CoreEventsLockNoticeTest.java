package com.oalgocraft.core.events;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class CoreEventsLockNoticeTest {
    private static final long MS = TimeUnit.MILLISECONDS.toNanos(1L);
    private static final long SEC = TimeUnit.SECONDS.toNanos(1L);

    @BeforeEach
    @AfterEach
    void resetState() {
        CoreEvents.clearAllLockNoticeState();
    }

    @Test
    void enforcesTwoSecondCooldownPerPlayerAndAllowsFirstNoticeImmediately() {
        UUID alice = UUID.randomUUID();
        UUID bob = UUID.randomUUID();

        // Works even when monotonic timestamp is 0 or negative (unlike gameTime default 0L).
        assertTrue(CoreEvents.shouldSendLockNotice(alice, 0L));
        assertFalse(CoreEvents.shouldSendLockNotice(alice, 1L));
        assertFalse(CoreEvents.shouldSendLockNotice(alice, 1_999L * MS));

        // Independent per-player cooldown.
        assertTrue(CoreEvents.shouldSendLockNotice(bob, 500L * MS));
        assertFalse(CoreEvents.shouldSendLockNotice(bob, 2_499L * MS));
        assertTrue(CoreEvents.shouldSendLockNotice(bob, 2_500L * MS));

        // Alice eligible again at exact 2,000 ms boundary.
        assertTrue(CoreEvents.shouldSendLockNotice(alice, 2_000L * MS));
        assertFalse(CoreEvents.shouldSendLockNotice(alice, 3_500L * MS));
    }

    @Test
    void burstOfEventsProducesSingleNotice() {
        UUID player = UUID.randomUUID();
        int sent = 0;
        for (int i = 0; i < 29; i++) {
            if (CoreEvents.shouldSendLockNotice(player, 10_000L * MS + i * 14L * MS)) {
                sent++;
            }
        }
        assertEquals(1, sent);
    }

    @Test
    void deduplicatesStandingOnSameDroppedItemAcrossLongLagOrJeiFreeze() {
        UUID player = UUID.randomUUID();
        long t = 1_000L * SEC;

        // Simulate ejectLockedInventory dropping 3 locked items at the player's feet and notifying once.
        CoreEvents.recordSuppressedPickup(player, 101, t);
        CoreEvents.recordSuppressedPickup(player, 102, t);
        CoreEvents.recordSuppressedPickup(player, 103, t);
        assertTrue(CoreEvents.shouldSendLockNotice(player, t));

        // Standing on those exact 3 items for 120 seconds (e.g. during JEI load) with 5s ticks produces 0 extra lines.
        int extra = 0;
        for (int step = 1; step <= 24; step++) {
            long now = t + step * 5L * SEC;
            for (int entityId : new int[]{101, 102, 103}) {
                if (CoreEvents.shouldSendLockedPickupNotice(player, entityId, now)) {
                    extra++;
                }
            }
        }
        assertEquals(0, extra);

        // Touching a brand-new dropped locked item notifies once (and respects the 2s cooldown).
        long afterFreeze = t + 125L * SEC;
        assertTrue(CoreEvents.shouldSendLockedPickupNotice(player, 204, afterFreeze));
        assertFalse(CoreEvents.shouldSendLockedPickupNotice(player, 205, afterFreeze + 500L * MS));

        // Stepping away from item 101 for >= 30s and returning notifies once again.
        long returned = t + 120L * SEC + 30L * SEC;
        assertTrue(CoreEvents.shouldSendLockedPickupNotice(player, 101, returned));
        assertFalse(CoreEvents.shouldSendLockedPickupNotice(player, 101, returned + 5L * SEC));
    }

    @Test
    void logoutAndServerStopClearStateAndNullIsSafe() {
        UUID alice = UUID.randomUUID();
        UUID bob = UUID.randomUUID();

        assertFalse(CoreEvents.shouldSendLockNotice(null, 100L));
        assertFalse(CoreEvents.shouldSendLockedPickupNotice(null, 1, 100L));
        CoreEvents.recordSuppressedPickup(null, 1, 100L);
        CoreEvents.clearLockNoticeState(null);

        assertTrue(CoreEvents.shouldSendLockNotice(alice, 100L * MS));
        assertTrue(CoreEvents.shouldSendLockNotice(bob, 100L * MS));
        CoreEvents.recordSuppressedPickup(alice, 7, 100L * MS);

        // Logout clears only Alice's cooldown and pickup history.
        CoreEvents.clearLockNoticeState(alice);
        assertTrue(CoreEvents.shouldSendLockedPickupNotice(alice, 7, 150L * MS));
        assertFalse(CoreEvents.shouldSendLockNotice(bob, 150L * MS));

        // Server stop clears everyone.
        CoreEvents.clearAllLockNoticeState();
        assertTrue(CoreEvents.shouldSendLockNotice(bob, 150L * MS));
    }

    @Test
    void perPlayerPickupTrackingIsBounded() {
        UUID player = UUID.randomUUID();
        long t = 1_000L * MS;
        for (int i = 0; i < CoreEvents.MAX_TRACKED_PICKUPS_PER_PLAYER + 10; i++) {
            CoreEvents.recordSuppressedPickup(player, i, t + i);
        }
        // The oldest 10 entity IDs were evicted (so entity 0 notifies again), while the newest stays suppressed.
        assertFalse(CoreEvents.shouldSendLockedPickupNotice(
                player, CoreEvents.MAX_TRACKED_PICKUPS_PER_PLAYER + 9, t + 100L));
        assertTrue(CoreEvents.shouldSendLockedPickupNotice(player, 0, t + 100L));
    }
}
