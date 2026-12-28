package com.oalgocraft.core.perf;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Arrays;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

final class EmptyDimensionTickGuardTest {
    @AfterEach
    void restoreFlag() {
        EmptyDimensionTickGuard.setEnabledForTest(true);
    }

    @Test
    void skipsOnlyWhenDimensionIsCompletelyIdleAndSpawnStateInitialized() {
        assertTrue(EmptyDimensionTickGuard.shouldSkipEmptyDimensionTickChunks(
                true, true, false, false, true));

        // Any player present -> must not skip.
        assertFalse(EmptyDimensionTickGuard.shouldSkipEmptyDimensionTickChunks(
                true, false, false, false, true));
        // Any active keep-alive ticket (chunkloader / forceload / portal) -> must not skip.
        assertFalse(EmptyDimensionTickGuard.shouldSkipEmptyDimensionTickChunks(
                true, true, true, false, true));
        // Any DistanceManager ticket -> must not skip.
        assertFalse(EmptyDimensionTickGuard.shouldSkipEmptyDimensionTickChunks(
                true, true, false, true, true));
        // Initial tick before lastSpawnState is populated -> must not skip.
        assertFalse(EmptyDimensionTickGuard.shouldSkipEmptyDimensionTickChunks(
                true, true, false, false, false));
        // Kill-switch disabled -> must not skip.
        assertFalse(EmptyDimensionTickGuard.shouldSkipEmptyDimensionTickChunks(
                false, true, false, false, true));
    }

    @Test
    void killSwitchControlsDefaultOverload() {
        EmptyDimensionTickGuard.setEnabledForTest(true);
        assertTrue(EmptyDimensionTickGuard.isEnabled());
        assertTrue(EmptyDimensionTickGuard.shouldSkipEmptyDimensionTickChunks(true, false, false, true));

        EmptyDimensionTickGuard.setEnabledForTest(false);
        assertFalse(EmptyDimensionTickGuard.isEnabled());
        assertFalse(EmptyDimensionTickGuard.shouldSkipEmptyDimensionTickChunks(true, false, false, true));
    }

    @Test
    void serverChunkCacheAndLegacyNeighborMixinsApplyCleanly() {
        boolean hasDirtyFlag = Arrays.stream(ServerChunkCache.class.getDeclaredFields())
                .map(Field::getName)
                .anyMatch(name -> name.contains("oalgo$cachePopulated"));
        assertTrue(hasDirtyFlag, "Expected ServerChunkCacheFastMixin oalgo$cachePopulated field");

        boolean hasBatchHead = Arrays.stream(ServerChunkCache.class.getDeclaredMethods())
                .map(Method::getName)
                .anyMatch(name -> name.contains("oalgocraft$resetParallelSpawnBatchHead"));
        assertTrue(hasBatchHead, "Expected ParallelNaturalSpawnerMixin head hook");

        boolean hasDirectionsCache = Arrays.stream(Level.class.getDeclaredFields())
                .map(Field::getName)
                .anyMatch(name -> name.contains("OALGO$DIRECTIONS"));
        assertTrue(hasDirectionsCache, "Expected LegacyNeighborChangeMixin cached OALGO$DIRECTIONS field");
    }
}
