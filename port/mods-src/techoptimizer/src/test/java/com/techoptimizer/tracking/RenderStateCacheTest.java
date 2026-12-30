package com.techoptimizer.tracking;

import net.minecraft.core.BlockPos;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;

class RenderStateCacheTest {

    @Test
    void returnsCachedStateOnThrottledFramesWithoutNullFlicker() {
        RenderStateCache<String> cache = new RenderStateCache<>();
        BlockPos pos = new BlockPos(10, 64, 12);
        Object typeA = new Object();

        // Initially empty -> allows one extraction to populate cache
        assertNull(cache.get(pos, typeA, false));

        String extractedState = "state_frame_0";
        cache.put(pos, extractedState, typeA);

        // Subsequent throttled frames reuse the cached state instead of returning null
        String cachedFrame1 = cache.get(pos, typeA, false);
        String cachedFrame2 = cache.get(pos, typeA, false);
        assertNotNull(cachedFrame1);
        assertSame(extractedState, cachedFrame1);
        assertSame(extractedState, cachedFrame2);
    }

    @Test
    void invalidatesOnBreakProgressAndTypeChange() {
        RenderStateCache<String> cache = new RenderStateCache<>();
        BlockPos pos = new BlockPos(4, 70, -8);
        Object typeA = new Object();
        Object typeB = new Object();

        cache.put(pos, "state_A", typeA);
        assertSame("state_A", cache.get(pos, typeA, false));

        // Break progress invalidates cached state so crumbling overlay extracts fresh
        assertNull(cache.get(pos, typeA, true));
        assertEquals(0, cache.size());

        // Type change invalidates cached state
        cache.put(pos, "state_A", typeA);
        assertNull(cache.get(pos, typeB, false));
        assertEquals(0, cache.size());
    }

    @Test
    void evictsByBlockAndChunkAndClear() {
        RenderStateCache<String> cache = new RenderStateCache<>();
        BlockPos c0a = new BlockPos(2, 64, 3);    // chunk (0, 0)
        BlockPos c0b = new BlockPos(8, 65, 9);    // chunk (0, 0)
        BlockPos c1 = new BlockPos(20, 64, 20);   // chunk (1, 1)
        Object type = new Object();

        cache.put(c0a, "s0a", type);
        cache.put(c0b, "s0b", type);
        cache.put(c1, "s1", type);
        assertEquals(3, cache.size());

        cache.invalidate(c0a);
        assertNull(cache.get(c0a, type, false));
        assertEquals(2, cache.size());

        cache.invalidateChunk(0, 0);
        assertNull(cache.get(c0b, type, false));
        assertSame("s1", cache.get(c1, type, false));
        assertEquals(1, cache.size());

        cache.clear();
        assertEquals(0, cache.size());
    }

    @Test
    void overwritesExistingSlotInPlaceAndPreservesChunkEviction() {
        RenderStateCache<String> cache = new RenderStateCache<>();
        BlockPos pos = new BlockPos(5, 64, 5);
        Object type = new Object();
        cache.put(pos.asLong(), "v1", type);
        cache.put(pos.asLong(), "v2", type);
        assertEquals(1, cache.size());
        assertSame("v2", cache.get(pos.asLong(), type, false));

        cache.invalidateChunk(0, 0);
        assertEquals(0, cache.size());
        assertNull(cache.get(pos.asLong(), type, false));
    }

    @Test
    void enforcesLruCapacityCap() {
        RenderStateCache<String> cache = new RenderStateCache<>(3, 20);
        Object type = new Object();
        Object bs = new Object();
        BlockPos p0 = new BlockPos(0, 64, 0);
        BlockPos p1 = new BlockPos(1, 64, 0);
        BlockPos p2 = new BlockPos(2, 64, 0);
        BlockPos p3 = new BlockPos(3, 64, 0);

        cache.put(p0.asLong(), "s0", type, bs, 1L);
        cache.put(p1.asLong(), "s1", type, bs, 1L);
        cache.put(p2.asLong(), "s2", type, bs, 1L);
        // Touch p0 so p1 becomes the least recently used entry.
        assertSame("s0", cache.get(p0.asLong(), type, bs, 2L, false));
        cache.put(p3.asLong(), "s3", type, bs, 2L);

        assertEquals(3, cache.size());
        assertSame("s0", cache.get(p0.asLong(), type, bs, 3L, false));
        assertNull(cache.get(p1.asLong(), type, bs, 3L, false), "LRU entry must be evicted when cap is reached");
        assertSame("s3", cache.get(p3.asLong(), type, bs, 3L, false));
    }

    @Test
    void invalidatesOnBlockStateChangeAndTtlExpiry() {
        RenderStateCache<String> cache = new RenderStateCache<>(16, 5);
        Object type = new Object();
        Object litOff = new Object();
        Object litOn = new Object();
        BlockPos pos = new BlockPos(8, 64, 8);

        cache.put(pos.asLong(), "off", type, litOff, 10L);
        assertSame("off", cache.get(pos.asLong(), type, litOff, 15L, false));
        assertNull(cache.get(pos.asLong(), type, litOff, 16L, false), "Entry older than TTL must expire");
        assertEquals(0, cache.size());

        cache.put(pos.asLong(), "off", type, litOff, 20L);
        assertNull(cache.get(pos.asLong(), type, litOn, 21L, false), "BlockState change must invalidate cached state");
        assertEquals(0, cache.size());

        cache.put(pos.asLong(), "on", type, litOn, 25L);
        assertNull(cache.get(pos.asLong(), type, litOn, 5L, false), "Negative tick delta must invalidate cached state");
        assertEquals(0, cache.size());
    }
}
