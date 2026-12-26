package com.oalgocraft.core.perf;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.AbstractMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Test;

class ParallelMapTransformHelperTest {

    @Test
    void snapshotsNullEmptyAndExactMaps() {
        assertEquals(0, ParallelMapTransformHelper.snapshotEntries(null).count());
        assertEquals(0, ParallelMapTransformHelper.snapshotEntries(Map.of()).count());

        Map<String, Integer> exact = new LinkedHashMap<>();
        exact.put("a", 1);
        exact.put("b", 2);
        exact.put("c", 3);
        var snap = ParallelMapTransformHelper.snapshotEntries(exact);
        assertEquals(3, snap.count());
        assertEquals("a", snap.keys()[0]);
        assertEquals(1, snap.values()[0]);
        assertEquals("c", snap.keys()[2]);
        assertEquals(3, snap.values()[2]);
    }

    @Test
    void handlesConcurrentGrowthAndShrinkBetweenSizeAndIteration() {
        Map<String, Integer> growing = new AbstractMap<>() {
            private final Set<Entry<String, Integer>> entries = Set.of(
                    Map.entry("k0", 0),
                    Map.entry("k1", 1),
                    Map.entry("k2", 2),
                    Map.entry("k3", 3),
                    Map.entry("k4", 4),
                    Map.entry("k5", 5)
            );

            @Override
            public int size() {
                return 1; // Simulate map growing after size() returned 1.
            }

            @Override
            public Set<Entry<String, Integer>> entrySet() {
                return entries;
            }
        };

        var grown = ParallelMapTransformHelper.snapshotEntries(growing);
        assertEquals(6, grown.count());
        assertEquals(6, List.of(grown.keys()).subList(0, grown.count()).stream().distinct().count());

        Map<String, Integer> shrinkingToEmpty = new AbstractMap<>() {
            @Override
            public int size() {
                return 10; // Simulate map clearing after size() returned 10.
            }

            @Override
            public Set<Entry<String, Integer>> entrySet() {
                return Set.of();
            }
        };

        var shrunk = ParallelMapTransformHelper.snapshotEntries(shrinkingToEmpty);
        assertEquals(0, shrunk.count());
    }
}
