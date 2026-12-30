package com.techoptimizer.culling;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.techoptimizer.api.TechMachineCategory;
import java.lang.reflect.Proxy;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.phys.AABB;
import org.junit.jupiter.api.Test;

class OcclusionCullingManagerTest {

    @Test
    void openLineOfSightIsVisible() {
        OcclusionCullingManager manager = new OcclusionCullingManager(4.0, 10);
        OcclusionCullingManager.OccluderLookup emptyWorld = (x, y, z) -> false;

        boolean visible = manager.isBlockVisible(emptyWorld, 20, 64, 0, 0.5, 65.6, 0.5);
        assertTrue(visible, "Machine with unobstructed line of sight should be visible");
    }

    @Test
    void solidWallBetweenCameraAndMachineOccludesMachine() {
        OcclusionCullingManager manager = new OcclusionCullingManager(4.0, 10);
        // Solid 5x5 wall at x = 10, covering y = 62..68, z = -3..3
        OcclusionCullingManager.OccluderLookup wallLookup = (x, y, z) ->
            x == 10 && y >= 62 && y <= 68 && z >= -3 && z <= 3;

        boolean visible = manager.isBlockVisible(wallLookup, 15, 64, 0, 0.5, 65.5, 0.5);
        assertFalse(visible, "Machine behind a solid opaque wall should be occluded");
    }

    @Test
    void floorOrCeilingBetweenCameraAndMachineOccludesMachine() {
        OcclusionCullingManager manager = new OcclusionCullingManager(4.0, 10);
        // Solid floor/ceiling slab at y = 68 covering x = -5..5, z = -5..5
        OcclusionCullingManager.OccluderLookup ceilingLookup = (x, y, z) ->
            y == 68 && x >= -5 && x <= 5 && z >= -5 && z <= 5;

        // Camera upstairs at y=72, machine downstairs at y=64
        boolean visibleFromAbove = manager.isBlockVisible(ceilingLookup, 0, 64, 0, 0.5, 72.5, 0.5);
        assertFalse(visibleFromAbove, "Machine below a solid floor should be occluded");

        // Camera downstairs at y=63, machine upstairs at y=72
        boolean visibleFromBelow = manager.isBlockVisible(ceilingLookup, 0, 72, 0, 0.5, 63.5, 0.5);
        assertFalse(visibleFromBelow, "Machine above a solid ceiling should be occluded");
    }

    @Test
    void partiallyExposedCornerRemainsVisibleConservatively() {
        OcclusionCullingManager manager = new OcclusionCullingManager(4.0, 10);
        // Wall only blocks z <= -1, leaving z >= 0 open so the machine's +Z corners peek out
        // while the center and -Z corners are blocked from camera at z = -1.5.
        OcclusionCullingManager.OccluderLookup halfWall = (x, y, z) ->
            x == 10 && y >= 60 && y <= 70 && z <= -1;

        boolean visible = manager.isBlockVisible(halfWall, 15, 64, 0, 0.5, 65.5, -1.5);
        assertTrue(visible, "Partially peeking machine must remain visible conservatively");
    }

    @Test
    void nearMachineIsNeverOccluded() {
        OcclusionCullingManager manager = new OcclusionCullingManager(4.0, 10);
        OcclusionCullingManager.OccluderLookup allSolid = (x, y, z) -> true;

        boolean visible = manager.isBlockVisible(allSolid, 2, 64, 0, 0.5, 64.5, 0.5);
        assertTrue(visible, "Machines within minOcclusionDistance must never be culled");
    }

    @Test
    void cacheHitsAndInvalidatesOnTtlCameraMoveAndSectionInvalidation() {
        OcclusionCullingManager manager = new OcclusionCullingManager(4.0, 5);
        Set<BlockPos> occluders = new HashSet<>();
        for (int y = 62; y <= 68; y++) {
            for (int z = -3; z <= 3; z++) {
                occluders.add(new BlockPos(10, y, z));
            }
        }
        AtomicInteger lookupCalls = new AtomicInteger();
        OcclusionCullingManager.OccluderLookup countingLookup = (x, y, z) -> {
            lookupCalls.incrementAndGet();
            return occluders.contains(new BlockPos(x, y, z));
        };

        manager.onClientTick(1L);
        assertFalse(manager.isBlockVisible(countingLookup, 15, 64, 0, 0.5, 65.5, 0.5));
        int callsAfterFirst = lookupCalls.get();
        assertTrue(callsAfterFirst > 0);

        // Same tick, same camera cell -> must hit cache (0 additional lookups)
        manager.onClientTick(2L);
        assertFalse(manager.isBlockVisible(countingLookup, 15, 64, 0, 0.5, 65.5, 0.5));
        assertTrue(lookupCalls.get() == callsAfterFirst, "Cache hit should perform zero occluder lookups");

        // Remove wall and invalidate chunk section -> must re-evaluate and become visible
        occluders.clear();
        manager.invalidateChunkSection(15 >> 4, 64 >> 4, 0 >> 4);
        assertTrue(manager.isBlockVisible(countingLookup, 15, 64, 0, 0.5, 65.5, 0.5));

        // Add wall back, advance beyond TTL -> must re-evaluate and become occluded
        for (int y = 62; y <= 68; y++) {
            for (int z = -3; z <= 3; z++) {
                occluders.add(new BlockPos(10, y, z));
            }
        }
        manager.onClientTick(20L);
        assertFalse(manager.isBlockVisible(countingLookup, 15, 64, 0, 0.5, 65.5, 0.5));

        // Move camera to a new cell -> must re-evaluate
        int callsBeforeMove = lookupCalls.get();
        manager.isBlockVisible(countingLookup, 15, 64, 0, 4.5, 65.5, 0.5);
        assertTrue(lookupCalls.get() > callsBeforeMove, "Moving camera cell should invalidate cached visibility");
    }

    @Test
    void multiblockAndCriticalVisualsBypassOcclusionCulling() {
        AABB unitBox = new AABB(0, 64, 0, 1, 65, 1);
        assertTrue(OcclusionCullingManager.shouldBypassOcclusionCulling(TechMachineCategory.MULTIBLOCK, false, unitBox));
        assertTrue(OcclusionCullingManager.shouldBypassOcclusionCulling(TechMachineCategory.PROCESSING_MACHINE, true, unitBox));
        assertTrue(OcclusionCullingManager.shouldBypassOcclusionCulling(TechMachineCategory.PROCESSING_MACHINE, false, AABB.INFINITE));
        assertFalse(OcclusionCullingManager.shouldBypassOcclusionCulling(TechMachineCategory.PROCESSING_MACHINE, false, unitBox));
    }

    @Test
    void largeBoundingBoxRemainsVisibleWhenControllerIsOccludedButPartPeeksOut() {
        OcclusionCullingManager manager = new OcclusionCullingManager(4.0, 10);
        BlockPos controllerPos = new BlockPos(15, 64, 0);
        AABB largeBounds = new AABB(14, 64, -2, 17, 68, 3);
        assertTrue(OcclusionCullingManager.isLargeBoundingBox(largeBounds, controllerPos));

        // Wall blocks the controller at z = 0..1, but leaves z = 2 open for the multiblock's +Z edge
        OcclusionCullingManager.OccluderLookup partialWall = (x, y, z) ->
            x == 10 && y >= 62 && y <= 68 && z <= 1;

        assertFalse(manager.isBlockVisible(partialWall, 15, 64, 0, 0.5, 65.5, 0.5),
            "1x1x1 controller check alone would falsely treat it as occluded");
        assertTrue(manager.isBoxVisibleUncached(partialWall, 14, 64, -2, 17, 68, 3, 0.5, 65.5, 0.5),
            "Full multiblock AABB check must remain visible when part of it peeks out");
    }

    @Test
    void invalidateChunkEvictsOnlyTargetChunkAcrossAllYSections() {
        OcclusionCullingManager manager = new OcclusionCullingManager(4.0, 100);
        AtomicInteger lookupCalls = new AtomicInteger();
        OcclusionCullingManager.OccluderLookup counting = (x, y, z) -> {
            lookupCalls.incrementAndGet();
            return x == 10;
        };

        manager.onClientTick(1L);
        // Chunk (0, 0) at two different Y sections, and chunk (1, 0)
        manager.isBlockVisible(counting, 15, 10, 5, 0.5, 10.5, 5.5);
        manager.isBlockVisible(counting, 15, 80, 5, 0.5, 80.5, 5.5);
        manager.isBlockVisible(counting, 20, 64, 5, 0.5, 64.5, 5.5);
        int afterWarm = lookupCalls.get();

        manager.invalidateChunk(0, 0);

        // Chunk (1, 0) should still hit cache (0 lookups)
        manager.isBlockVisible(counting, 20, 64, 5, 0.5, 64.5, 5.5);
        assertTrue(lookupCalls.get() == afterWarm, "Unrelated chunk should remain cached");

        // Chunk (0, 0) at both Y sections should be evicted and recompute
        manager.isBlockVisible(counting, 15, 10, 5, 0.5, 10.5, 5.5);
        manager.isBlockVisible(counting, 15, 80, 5, 0.5, 80.5, 5.5);
        assertTrue(lookupCalls.get() > afterWarm, "Invalidated chunk must recompute visibility");
    }

    @Test
    void hugeFiniteBoundingBoxRemainsVisibleWithoutOverflow() {
        OcclusionCullingManager manager = new OcclusionCullingManager(4.0, 10);
        BlockGetter dummyLevel = (BlockGetter) Proxy.newProxyInstance(
            BlockGetter.class.getClassLoader(),
            new Class<?>[] { BlockGetter.class },
            (proxy, method, args) -> {
                throw new AssertionError("Oversized finite bounds should bypass block lookups: " + method.getName());
            }
        );
        AABB hugeFinite = new AABB(-1e10, 0.0, -1e10, 1e10, 256.0, 1e10);
        assertTrue(manager.isBoxVisible(dummyLevel, hugeFinite, 50_000_000.0, 64.0, 50_000_000.0));

        assertTrue(manager.isBoxVisibleUncached(
            (x, y, z) -> false,
            Integer.MIN_VALUE, -64, Integer.MIN_VALUE,
            Integer.MAX_VALUE, 320, Integer.MAX_VALUE,
            0.5, 64.5, 0.5
        ));
    }

    @Test
    void negativeTickDeltaInvalidatesStaleCacheEntry() {
        OcclusionCullingManager manager = new OcclusionCullingManager(4.0, 10);
        AtomicInteger lookups = new AtomicInteger();
        boolean[] wallPresent = { true };
        OcclusionCullingManager.OccluderLookup dynamicWall = (x, y, z) -> {
            lookups.incrementAndGet();
            return wallPresent[0] && x == 10 && y >= 62 && y <= 68 && z >= -3 && z <= 3;
        };

        manager.onClientTick(100L);
        assertFalse(manager.isBlockVisible(dynamicWall, 15, 64, 0, 0.5, 65.5, 0.5));
        int afterFirst = lookups.get();

        // Simulate tick counter reset backwards (e.g. world change / tick skew) while wall is gone.
        wallPresent[0] = false;
        manager.onClientTick(5L);
        assertTrue(manager.isBlockVisible(dynamicWall, 15, 64, 0, 0.5, 65.5, 0.5),
                "Negative tick delta must invalidate cached occlusion instead of serving stale occluded state");
        assertTrue(lookups.get() > afterFirst);
    }

    @Test
    void boxVisibilityCacheEliminatesRepeatedMultiRayLookupsAndInvalidatesOnBoundaryBlock() {
        OcclusionCullingManager manager = new OcclusionCullingManager(4.0, 20);
        AtomicInteger lookups = new AtomicInteger();
        boolean[] wallPresent = { true };
        OcclusionCullingManager.OccluderLookup wall = (x, y, z) -> {
            lookups.incrementAndGet();
            return wallPresent[0] && x == 10 && y >= 60 && y <= 70 && z >= -5 && z <= 5;
        };

        manager.onClientTick(1L);
        assertFalse(manager.isBoxVisibleCached(wall, 14, 64, -1, 17, 67, 2, 0.5, 65.5, 0.5));
        int afterFirst = lookups.get();
        assertTrue(afterFirst > 0);

        manager.onClientTick(2L);
        assertFalse(manager.isBoxVisibleCached(wall, 14, 64, -1, 17, 67, 2, 0.5, 65.5, 0.5));
        assertTrue(lookups.get() == afterFirst, "Cached box visibility hit must perform zero occluder lookups");

        // Break wall at chunk-boundary coordinate x=15 (actually wall x=10) and call invalidateBlock.
        wallPresent[0] = false;
        manager.invalidateBlock(new BlockPos(15, 65, 0));
        assertTrue(manager.isBoxVisibleCached(wall, 14, 64, -1, 17, 67, 2, 0.5, 65.5, 0.5),
            "invalidateBlock must flush box visibility cache and bump sightline epoch");
    }

    @Test
    void tinyModelOverhangDoesNotTriggerLargeBoundingBox() {
        BlockPos pos = new BlockPos(10, 64, 10);
        AABB tinyOverhang = new AABB(10.0, 64.0, 10.0, 11.002, 65.0, 11.0);
        assertFalse(OcclusionCullingManager.isLargeBoundingBox(tinyOverhang, pos));

        AABB realMultiblock = new AABB(10.0, 64.0, 10.0, 12.0, 66.0, 12.0);
        assertTrue(OcclusionCullingManager.isLargeBoundingBox(realMultiblock, pos));
    }

    @Test
    void invalidateBlockInvalidatesNeighborAcrossChunkBoundary() {
        OcclusionCullingManager manager = new OcclusionCullingManager(4.0, 100);
        AtomicInteger lookups = new AtomicInteger();
        OcclusionCullingManager.OccluderLookup wall = (x, y, z) -> {
            lookups.incrementAndGet();
            return x == 10;
        };
        manager.onClientTick(1L);
        // Machine sits at x=16 (chunk 1, local x=0), neighbor block changes at x=15 (chunk 0, local x=15).
        assertFalse(manager.isBlockVisible(wall, 16, 64, 0, 0.5, 65.5, 0.5));
        int afterFirst = lookups.get();

        manager.invalidateBlock(new BlockPos(15, 64, 0));
        assertFalse(manager.isBlockVisible(wall, 16, 64, 0, 0.5, 65.5, 0.5));
        assertTrue(lookups.get() > afterFirst, "Boundary invalidation at x=15 must invalidate cached entry at x=16");
    }
}
