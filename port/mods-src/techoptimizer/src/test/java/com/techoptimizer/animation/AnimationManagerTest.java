package com.techoptimizer.animation;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.techoptimizer.api.LodLevel;
import net.minecraft.core.BlockPos;
import org.junit.jupiter.api.Test;

class AnimationManagerTest {

    @Test
    void lod0AlwaysAnimatesAndLod2SuspendedThrottle() {
        AnimationManager manager = new AnimationManager(10);
        BlockPos pos = new BlockPos(12, 64, -8);

        for (long tick = 0; tick < 10; tick++) {
            assertTrue(manager.shouldAnimate(pos, LodLevel.LOD0, tick));
            assertFalse(manager.shouldAnimate(pos, LodLevel.LOD2, tick));
            assertFalse(manager.shouldAnimate(pos, LodLevel.SUSPENDED, tick));
        }

        // LOD1 animates on half of the ticks (interval = 2)
        int lod1ActiveCount = 0;
        for (long tick = 0; tick < 10; tick++) {
            if (manager.shouldAnimate(pos, LodLevel.LOD1, tick)) {
                lod1ActiveCount++;
            }
        }
        assertEquals(5, lod1ActiveCount, "LOD1 should animate every 2 ticks");
    }

    @Test
    void smoothResyncBlendsWithoutSnappingWhenApproaching() {
        AnimationManager manager = new AnimationManager(10);
        BlockPos pos = new BlockPos(4, 70, 4);

        // Start at LOD0 with partialTick 0.25
        float initial = manager.getInterpolatedPartialTick(pos, LodLevel.LOD0, 0L, 0.25f);
        assertEquals(0.25f, initial, 1e-4f);

        // Move away to LOD2 -> freezes at 0.25
        float frozen = manager.getInterpolatedPartialTick(pos, LodLevel.LOD2, 5L, 0.90f);
        assertEquals(0.25f, frozen, 1e-4f);

        // Approach back to LOD0 when rawPartialTick is 0.85 -> starts resyncing from 0.25
        float atStart = manager.getInterpolatedPartialTick(pos, LodLevel.LOD0, 10L, 0.85f);
        assertEquals(0.25f, atStart, 1e-4f, "At resync start (t=0), value should not snap");
        assertTrue(manager.getState(pos).isResyncing());

        // Midpoint of resync (t=0.5 -> smoothstep = 0.5 -> midpoint between 0.25 and 0.85 = 0.55)
        float atMid = manager.getInterpolatedPartialTick(pos, LodLevel.LOD0, 15L, 0.85f);
        assertEquals(0.55f, atMid, 1e-4f, "Mid-resync should smoothly interpolate");

        // End of resync (10 ticks elapsed) -> fully synced to 0.85 and evicted cleanly
        float atEnd = manager.getInterpolatedPartialTick(pos, LodLevel.LOD0, 20L, 0.85f);
        assertEquals(0.85f, atEnd, 1e-4f);
        var endState = manager.getState(pos);
        assertTrue(endState == null || !endState.isResyncing());
    }

    @Test
    void interpolatedPhaseAdvancesContinuously() {
        AnimationManager manager = new AnimationManager(10);
        BlockPos pos = new BlockPos(0, 64, 0);

        float p1 = manager.getInterpolatedPhase(pos, LodLevel.LOD0, 10L, 0.0f, 0.1f);
        float p2 = manager.getInterpolatedPhase(pos, LodLevel.LOD0, 10L, 0.5f, 0.1f);
        assertTrue(p2 > p1, "Phase should advance smoothly with partialTick");
    }

    @Test
    void removeChunkEvictsOnlyTargetChunkAndUpdatesHasState() {
        AnimationManager manager = new AnimationManager(10);
        BlockPos c0 = new BlockPos(3, 64, 5);
        BlockPos c1 = new BlockPos(20, 64, 20);
        manager.getInterpolatedPartialTick(c0, LodLevel.LOD2, 1L, 0.5f);
        manager.getInterpolatedPartialTick(c1, LodLevel.LOD2, 1L, 0.5f);
        assertTrue(manager.hasState(c0.asLong()));
        assertEquals(2, manager.getTrackedAnimationCount());

        manager.removeChunk(0, 0);
        assertFalse(manager.hasState(c0.asLong()));
        assertTrue(manager.hasState(c1.asLong()));
        assertEquals(1, manager.getTrackedAnimationCount());

        manager.invalidate(c1);
        assertFalse(manager.hasState(c1.asLong()));
        assertEquals(0, manager.getTrackedAnimationCount());
    }

    @Test
    void firstFrameAtLod2MatchesSubsequentFrozenFrameWithoutSnap() {
        AnimationManager manager = new AnimationManager(10);
        BlockPos pos = new BlockPos(48, 64, 0);

        float first = manager.getInterpolatedPartialTick(pos, LodLevel.LOD2, 10L, 0.7f);
        float second = manager.getInterpolatedPartialTick(pos, LodLevel.LOD2, 11L, 0.9f);
        assertEquals(first, second, 1e-6f, "First LOD2 frame must match subsequent frozen frame without snapping");
        assertEquals(0.0f, first, 1e-6f);
    }

    @Test
    void nanPartialTickDoesNotPoisonAnimationState() {
        AnimationManager manager = new AnimationManager(10);
        BlockPos pos = new BlockPos(6, 64, 6);

        float first = manager.getInterpolatedPartialTick(pos, LodLevel.LOD0, 1L, Float.NaN);
        assertFalse(Float.isNaN(first));
        assertEquals(0.0f, first, 1e-6f);

        float stored = manager.getState(pos).getLastPartialTick();
        assertFalse(Float.isNaN(stored));
        assertEquals(0.0f, stored, 1e-6f);
    }

    @Test
    void interpolatedPhaseStaysStrictlyInHalfOpenUnitIntervalAndHandlesNonFiniteSpeed() {
        AnimationManager manager = new AnimationManager(10);
        BlockPos pos = new BlockPos(0, 64, 0);

        // Negative speed near integer boundary produces phase ~ 1.0 - 1e-17 -> float rounds to 1.0f if unclamped.
        float negBoundary = manager.getInterpolatedPhase(pos, LodLevel.LOD0, 1L, 0.0f, -1e-17f);
        assertTrue(negBoundary >= 0.0f && negBoundary < 1.0f,
                "Phase must strictly satisfy [0, 1), got " + negBoundary);
        assertEquals(0.0f, manager.getInterpolatedPhase(pos, LodLevel.LOD0, 1L, 0.5f, Float.NaN));
        assertEquals(0.0f, manager.getInterpolatedPhase(pos, LodLevel.LOD0, 1L, 0.5f, Float.POSITIVE_INFINITY));
    }

    @Test
    void horizontalFloorMachinesSpreadEvenlyAcrossLod1AnimationTicks() {
        AnimationManager manager = new AnimationManager(6);
        int activeAtEvenTick = 0;
        int total = 100;
        for (int x = 0; x < 10; x++) {
            for (int z = 0; z < 10; z++) {
                // Identical Y=64 previously clumped 100% onto even ticks due to pos.asLong() % interval.
                if (manager.shouldAnimate(new BlockPos(x, 64, z), LodLevel.LOD1, 0L, 2)) {
                    activeAtEvenTick++;
                }
            }
        }
        assertTrue(activeAtEvenTick > 25 && activeAtEvenTick < 75,
            "Expected balanced horizontal-layer animation staggering, got " + activeAtEvenTick + "/" + total);
    }

    @Test
    void respectsMaxEntriesCapAndEffectivePresetInterval() {
        AnimationManager manager = new AnimationManager(6, 4);
        for (int i = 0; i < 10; i++) {
            manager.getInterpolatedPartialTick(new BlockPos(i, 64, 0).asLong(), LodLevel.LOD2, i, 0.2f, 4);
        }
        assertEquals(4, manager.getTrackedAnimationCount(), "LRU cap must bound AnimationManager entries");

        // Verify LOD1 honors custom effectiveIntervalTicks=4 (at elapsed=0, raw=0.0 -> 0.0; elapsed=2, raw=0.0 -> 0.5)
        BlockPos p = new BlockPos(50, 64, 50);
        manager.getInterpolatedPartialTick(p.asLong(), LodLevel.LOD1, 10L, 0.0f, 4);
        float mid = manager.getInterpolatedPartialTick(p.asLong(), LodLevel.LOD1, 12L, 0.0f, 4);
        assertEquals(0.5f, mid, 1e-4f, "LOD1 interpolation must use configured interval instead of hardcoded 2");
    }

    @Test
    void lod1ToLod0TransitionsImmediatelyWithoutResyncDrag() {
        AnimationManager manager = new AnimationManager(10);
        BlockPos p = new BlockPos(2, 64, 2);
        manager.getInterpolatedPartialTick(p.asLong(), LodLevel.LOD1, 0L, 0.1f, 2);
        float atLod0 = manager.getInterpolatedPartialTick(p.asLong(), LodLevel.LOD0, 1L, 0.85f, 1);
        assertEquals(0.85f, atLod0, 1e-4f, "LOD1 -> LOD0 should snap straight to live partialTick without dragging");
        assertEquals(0, manager.getTrackedAnimationCount(), "Synced LOD0 entry should be evicted from AnimationManager");
    }
}
