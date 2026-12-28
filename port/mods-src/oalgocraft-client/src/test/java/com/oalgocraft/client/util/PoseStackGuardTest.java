package com.oalgocraft.client.util;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

class PoseStackGuardTest {
    @Test
    void balancedStackDoesNothingAndLogsNothing() {
        AtomicInteger depth = new AtomicInteger(1);
        Set<String> seen = new HashSet<>();
        List<String> logs = new ArrayList<>();

        int popped = PoseStackGuard.unwind(depth::get, depth::decrementAndGet, 1, seen, 16, "entity:foo", logs::add);

        assertEquals(0, popped);
        assertEquals(1, depth.get());
        assertTrue(logs.isEmpty());
    }

    @Test
    void leakedPosesAreUnwoundAndLoggedOncePerKey() {
        AtomicInteger depth = new AtomicInteger(3);
        Set<String> seen = new HashSet<>();
        List<String> logs = new ArrayList<>();

        int popped1 = PoseStackGuard.unwind(depth::get, depth::decrementAndGet, 1, seen, 16, "entity:bad", logs::add);
        assertEquals(2, popped1);
        assertEquals(1, depth.get());
        assertEquals(1, logs.size());
        assertTrue(logs.get(0).contains("entity:bad"));

        // Second leak from the same source still unwinds, without spamming logs.
        depth.set(2);
        int popped2 = PoseStackGuard.unwind(depth::get, depth::decrementAndGet, 1, seen, 16, "entity:bad", logs::add);
        assertEquals(1, popped2);
        assertEquals(1, depth.get());
        assertEquals(1, logs.size());
    }

    @Test
    void negativeTargetClampsToZero() {
        AtomicInteger depth = new AtomicInteger(2);
        Set<String> seen = new HashSet<>();
        List<String> logs = new ArrayList<>();

        int popped = PoseStackGuard.unwind(depth::get, depth::decrementAndGet, -5, seen, 16, "level:post", logs::add);
        assertEquals(2, popped);
        assertEquals(0, depth.get());
        assertEquals(1, logs.size());
    }
}
