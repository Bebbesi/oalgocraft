package com.oalgocraft.core.progression;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.assertEquals;

final class AgeStateTest {
    @BeforeEach
    @AfterEach
    void resetCache() {
        AgeState.clearCache();
    }

    @Test
    void cachesLoadedAgeAndReloadsAfterInvalidateAndClear() {
        UUID playerA = UUID.randomUUID();
        UUID playerB = UUID.randomUUID();
        AtomicInteger loadsA = new AtomicInteger();
        AtomicInteger loadsB = new AtomicInteger();

        assertEquals(7, AgeState.getOrLoad(playerA, () -> {
            loadsA.incrementAndGet();
            return 7;
        }));
        assertEquals(7, AgeState.getOrLoad(playerA, () -> {
            loadsA.incrementAndGet();
            return 12;
        }));
        assertEquals(1, loadsA.get(), "Second lookup should hit cache");

        assertEquals(3, AgeState.getOrLoad(playerB, () -> {
            loadsB.incrementAndGet();
            return 3;
        }));

        AgeState.invalidate(playerA);
        assertEquals(12, AgeState.getOrLoad(playerA, () -> {
            loadsA.incrementAndGet();
            return 12;
        }));
        assertEquals(2, loadsA.get(), "Invalidated player should reload");

        assertEquals(3, AgeState.getOrLoad(playerB, () -> {
            loadsB.incrementAndGet();
            return 9;
        }));
        assertEquals(1, loadsB.get(), "Unrelated player should remain cached");

        AgeState.clearCache();
        assertEquals(9, AgeState.getOrLoad(playerB, () -> {
            loadsB.incrementAndGet();
            return 9;
        }));
        assertEquals(2, loadsB.get(), "clearCache should evict all players");
    }

    @Test
    void normalizesOutOfRangeLoadedAgesToMinAge() {
        UUID low = UUID.randomUUID();
        UUID high = UUID.randomUUID();
        AtomicInteger lowLoads = new AtomicInteger();
        AtomicInteger highLoads = new AtomicInteger();

        assertEquals(AgeState.MIN_AGE, AgeState.getOrLoad(low, () -> {
            lowLoads.incrementAndGet();
            return 0;
        }));
        assertEquals(AgeState.MIN_AGE, AgeState.getOrLoad(low, () -> {
            lowLoads.incrementAndGet();
            return 5;
        }));
        assertEquals(1, lowLoads.get());

        assertEquals(AgeState.MIN_AGE, AgeState.getOrLoad(high, () -> {
            highLoads.incrementAndGet();
            return AgeState.MAX_AGE + 5;
        }));
        assertEquals(1, highLoads.get());
    }

    @Test
    void cacheClearMethodsAreSynchronized() throws Exception {
        var ageClear = AgeState.class.getDeclaredMethod("clearCache");
        assertEquals(true, java.lang.reflect.Modifier.isSynchronized(ageClear.getModifiers()),
                "AgeState.clearCache must be synchronized to avoid racing ensureServer");
        var itemAgesClear = com.oalgocraft.core.rules.ItemAges.class.getDeclaredMethod("clearCache");
        assertEquals(true, java.lang.reflect.Modifier.isSynchronized(itemAgesClear.getModifiers()),
                "ItemAges.clearCache must be synchronized to avoid racing ageById table growth");
    }
}
