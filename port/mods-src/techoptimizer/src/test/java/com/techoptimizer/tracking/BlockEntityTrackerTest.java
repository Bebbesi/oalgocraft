package com.techoptimizer.tracking;

import com.techoptimizer.api.LodLevel;
import com.techoptimizer.api.OptimizationPreset;
import com.techoptimizer.api.TechMachineCategory;
import com.techoptimizer.api.TrackedMachineState;
import com.techoptimizer.api.VisualDecision;
import com.techoptimizer.detection.DetectionPolicy;
import com.techoptimizer.detection.DetectionResult;
import com.techoptimizer.detection.ModDetectionManager;
import com.techoptimizer.lod.LODManager;
import com.techoptimizer.lod.LodSettings;
import com.techoptimizer.update.AdaptiveUpdateManager;
import com.techoptimizer.update.AdaptiveUpdateSettings;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.block.entity.BlockEntityType;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class BlockEntityTrackerTest {
    private static BlockEntityTracker createTracker() {
        DetectionPolicy policy = new DetectionPolicy() {
            @Override public boolean isWhitelisted(String id) { return false; }
            @Override public boolean isBlacklisted(String id) { return false; }
            @Override public boolean isModExcluded(String modId) { return false; }
            @Override public boolean hasCustomRenderer(BlockEntityType<?> type) { return false; }
        };
        ModDetectionManager detection = new ModDetectionManager(policy);
        LODManager lod = new LODManager(LodSettings.fixed(true, 16, 32, 64, 128, 3.0));
        AdaptiveUpdateManager update = new AdaptiveUpdateManager(AdaptiveUpdateSettings.forPreset(OptimizationPreset.BALANCED, true));
        return new BlockEntityTracker(detection, lod, update);
    }

    private static DetectionResult sampleDetection(String id) {
        return new DetectionResult(id, "create", true, TechMachineCategory.PROCESSING_MACHINE, true, false, false, false, "create", "test");
    }

    @Test
    void indexesByChunkAndSupportsChunkAndBlockRemoval() {
        BlockEntityTracker tracker = createTracker();
        BlockPos p1 = new BlockPos(2, 64, 3);     // chunk (0, 0)
        BlockPos p2 = new BlockPos(5, 65, 7);     // chunk (0, 0)
        BlockPos p3 = new BlockPos(20, 64, 20);   // chunk (1, 1)

        DetectionResult det = sampleDetection("create:mechanical_press");
        tracker.evaluateEntry(p1.asLong(), p1, det, 0, 64, 0, true, false, true);
        tracker.evaluateEntry(p2.asLong(), p2, det, 0, 64, 0, true, false, true);
        tracker.evaluateEntry(p3.asLong(), p3, det, 0, 64, 0, true, false, true);

        assertEquals(3, tracker.getTrackedCount());
        assertEquals(2, tracker.getChunkCount());
        assertEquals(2, tracker.getTrackedInChunk(new ChunkPos(0, 0)).size());
        assertEquals(1, tracker.getTrackedInChunk(1, 1).size());

        tracker.removeBlockEntity(p1);
        assertEquals(2, tracker.getTrackedCount());
        assertEquals(1, tracker.getTrackedInChunk(0, 0).size());

        tracker.removeChunk(0, 0);
        assertEquals(1, tracker.getTrackedCount());
        assertEquals(1, tracker.getChunkCount());
        assertTrue(tracker.getTrackedState(p3).isPresent());

        tracker.clear();
        assertEquals(0, tracker.getTrackedCount());
        assertEquals(0, tracker.getChunkCount());
    }

    @Test
    void amortizedTickRespectsBudgetAndUpdatesDistances() {
        BlockEntityTracker tracker = createTracker();
        tracker.setTickBudget(2, 10_000_000L);
        DetectionResult det = sampleDetection("mekanism:crusher");

        for (int i = 0; i < 5; i++) {
            BlockPos pos = new BlockPos(i * 4, 64, 0);
            tracker.evaluateEntry(pos.asLong(), pos, det, 0, 64, 0, true, false, true);
        }

        tracker.setCameraPosition(100.0, 64.0, 0.0);
        int processedTick1 = tracker.processAmortizedTick(1L);
        int processedTick2 = tracker.processAmortizedTick(2L);
        int processedTick3 = tracker.processAmortizedTick(3L);

        assertEquals(2, processedTick1);
        assertEquals(2, processedTick2);
        assertEquals(2, processedTick3);

        TrackedMachineState first = tracker.getTrackedState(new BlockPos(0, 64, 0)).orElseThrow();
        assertTrue(first.distanceSq() > 9000.0);
    }

    @Test
    void amortizedTickPrunesStaleEntriesAndInvokesCallback() {
        BlockEntityTracker tracker = createTracker();
        tracker.setTickBudget(10, 10_000_000L);
        DetectionResult det = sampleDetection("mekanism:crusher");

        BlockPos keepPos = new BlockPos(0, 64, 0);
        BlockPos stalePos = new BlockPos(4, 64, 0);
        tracker.evaluateEntry(keepPos.asLong(), keepPos, det, 0, 64, 0, true, false, true);
        tracker.evaluateEntry(stalePos.asLong(), stalePos, det, 0, 64, 0, true, false, true);
        assertEquals(2, tracker.getTrackedCount());

        List<BlockPos> pruned = new ArrayList<>();
        tracker.processAmortizedTick(1L, state -> !state.pos().equals(stalePos), pruned::add);

        assertEquals(1, tracker.getTrackedCount());
        assertTrue(tracker.getTrackedState(keepPos).isPresent());
        assertFalse(tracker.getTrackedState(stalePos).isPresent());
        assertEquals(List.of(stalePos), pruned);
    }

    @Test
    void preservesOccludedStateOnThrottledFrames() {
        BlockEntityTracker tracker = createTracker();
        DetectionResult det = sampleDetection("create:mechanical_press");
        // Distance ~40 blocks -> LOD2 (throttled interval > 1)
        BlockPos pos = new BlockPos(40, 64, 0);

        // Find a tick where LOD2 is throttled
        long throttledTick = -1L;
        for (long t = 1L; t <= 20L; t++) {
            tracker.onClientTick(t);
            VisualDecision d = tracker.evaluateEntry(pos.asLong(), pos, det, 0, 64, 0, true, false, true);
            assertEquals(LodLevel.LOD2, d.lodLevel());
            if (!d.shouldExtractAndSubmit()) {
                throttledTick = t;
                break;
            }
        }
        assertTrue(throttledTick > 0L, "Expected at least one throttled tick at LOD2");

        // Mark machine as occluded
        tracker.updateOcclusion(pos, true);
        assertTrue(tracker.getTrackedState(pos).orElseThrow().occluded());

        // Re-evaluate on the same throttled tick with occluded=false (simulating skipped occlusion check)
        tracker.evaluateEntry(pos.asLong(), pos, det, 0, 64, 0, true, false, true);
        assertTrue(tracker.getTrackedState(pos).orElseThrow().occluded(),
            "Occluded state must be preserved on throttled frames instead of overwritten with false");
    }

    @Test
    void removeAndReaddBeforeCompactionDoesNotDuplicateRoundRobinKeys() {
        BlockEntityTracker tracker = createTracker();
        DetectionResult det = sampleDetection("mekanism:crusher");
        BlockPos pos = new BlockPos(8, 64, 8);

        tracker.evaluateEntry(pos.asLong(), pos, det, 0, 64, 0, true, false, true);
        assertEquals(1, tracker.getRoundRobinQueueSize());

        for (int i = 0; i < 5; i++) {
            tracker.removeBlockEntity(pos);
            tracker.evaluateEntry(pos.asLong(), pos, det, 0, 64, 0, true, false, true);
        }
        assertEquals(1, tracker.getTrackedCount());
        assertEquals(1, tracker.getRoundRobinQueueSize(),
            "Re-adding before lazy compaction must not duplicate keys in roundRobinKeys");

        tracker.removeChunk(0, 0);
        tracker.evaluateEntry(pos.asLong(), pos, det, 0, 64, 0, true, false, true);
        assertEquals(1, tracker.getTrackedCount());
        assertEquals(1, tracker.getRoundRobinQueueSize(),
            "Chunk unload/reload before lazy compaction must not duplicate keys in roundRobinKeys");
    }

    @Test
    void processAmortizedTickDoesNotResurrectRemovedOrClobberOcclusion() {
        BlockEntityTracker tracker = createTracker();
        tracker.setTickBudget(10, 10_000_000L);
        DetectionResult det = sampleDetection("mekanism:crusher");
        BlockPos removedPos = new BlockPos(4, 64, 0);
        BlockPos occludedPos = new BlockPos(12, 64, 0);

        tracker.evaluateEntry(removedPos.asLong(), removedPos, det, 0, 64, 0, true, false, true);
        tracker.evaluateEntry(occludedPos.asLong(), occludedPos, det, 0, 64, 0, true, false, true);

        tracker.setCameraPosition(50.0, 64.0, 0.0);
        tracker.processAmortizedTick(1L, state -> {
            if (state.pos().equals(removedPos)) {
                tracker.removeBlockEntity(removedPos);
            } else if (state.pos().equals(occludedPos)) {
                tracker.updateOcclusion(occludedPos, true);
            }
            return true;
        }, null);

        assertFalse(tracker.getTrackedState(removedPos).isPresent(),
            "Amortized tick must not resurrect an entry removed mid-tick");
        TrackedMachineState occludedState = tracker.getTrackedState(occludedPos).orElseThrow();
        assertTrue(occludedState.occluded(),
            "Amortized tick must preserve concurrent occlusion updates");
        assertTrue(occludedState.distanceSq() > 1000.0);
    }

    @Test
    void compactsTombstonesAndDoesNotStarveLiveEntriesAfterMassChunkUnload() {
        BlockEntityTracker tracker = createTracker();
        tracker.setTickBudget(4, 10_000_000L);
        DetectionResult det = sampleDetection("mekanism:crusher");

        // Populate 10 chunks x 20 machines = 200 entries; unload 9 chunks (180 tombstones).
        for (int c = 0; c < 10; c++) {
            for (int i = 0; i < 20; i++) {
                BlockPos pos = new BlockPos(c * 16 + (i % 16), 64 + (i / 16), 0);
                tracker.evaluateEntry(pos.asLong(), pos, det, 0, 64, 0, true, false, true);
            }
        }
        for (int c = 0; c < 9; c++) {
            tracker.removeChunk(c, 0);
        }
        assertEquals(20, tracker.getTrackedCount());
        assertEquals(20, tracker.getRoundRobinQueueSize(),
            "Mass chunk unload must eagerly compact roundRobinKeys instead of leaking tombstones");

        tracker.setCameraPosition(500.0, 64.0, 0.0);
        assertEquals(4, tracker.processAmortizedTick(1L),
            "Live entries must receive full tick budget without tombstone starvation");
    }

    @Test
    void fillDistributionMatchesTrackedStateWithoutListAllocation() {
        BlockEntityTracker tracker = createTracker();
        DetectionResult det = sampleDetection("oritech:foundry");
        BlockPos p0 = new BlockPos(2, 64, 0);   // LOD0
        BlockPos p1 = new BlockPos(24, 64, 0);  // LOD1
        BlockPos p2 = new BlockPos(150, 64, 0); // SUSPENDED
        tracker.evaluateEntry(p0.asLong(), p0, det, 0, 64, 0, true, false, true);
        tracker.evaluateEntry(p1.asLong(), p1, det, 0, 64, 0, true, true, true);
        tracker.evaluateEntry(p2.asLong(), p2, det, 0, 64, 0, false, false, true);

        int[] counts = new int[7];
        tracker.fillDistribution(counts);
        assertEquals(3, counts[0]); // total
        assertEquals(1, counts[1]); // LOD0
        assertEquals(1, counts[2]); // LOD1
        assertEquals(1, counts[5]); // SUSPENDED
        assertEquals(2, counts[6]); // culled (p1 occluded + p2 outside frustum)
    }

    @Test
    void whitelistedMachineKeepsIntervalOneOnAmortizedTick() {
        BlockEntityTracker tracker = createTracker();
        tracker.setTickBudget(10, 10_000_000L);
        DetectionResult whitelisted = new DetectionResult(
            "minecraft:beacon", "minecraft", false, TechMachineCategory.OTHER,
            true, true, false, false, "fallback", "whitelisted"
        );
        BlockPos pos = new BlockPos(4, 64, 0);
        tracker.evaluateEntry(pos.asLong(), pos, whitelisted, 0, 64, 0, true, false, true);
        tracker.setCameraPosition(200.0, 64.0, 0.0);
        tracker.processAmortizedTick(1L);
        TrackedMachineState state = tracker.getTrackedState(pos).orElseThrow();
        assertEquals(LodLevel.LOD0, state.lodLevel());
        assertEquals(1, state.updateIntervalTicks());
    }

    @Test
    void getTrackedStateOrBelowResolvesExactThenBelowInOneLookup() {
        BlockEntityTracker tracker = createTracker();
        DetectionResult det = sampleDetection("create:basin");
        DetectionResult detTop = sampleDetection("create:mechanical_mixer");
        BlockPos base = new BlockPos(10, 64, 10);
        BlockPos above = new BlockPos(10, 65, 10);

        assertEquals(null, tracker.getTrackedStateOrBelow(10, 65, 10, true));

        tracker.evaluateEntry(base.asLong(), base, det, 0, 64, 0, true, false, true);
        assertEquals(base, tracker.getTrackedStateOrBelow(10, 64, 10, false).pos());
        assertEquals(null, tracker.getTrackedStateOrBelow(10, 65, 10, false));
        assertEquals(base, tracker.getTrackedStateOrBelow(10, 65, 10, true).pos());

        tracker.evaluateEntry(above.asLong(), above, detTop, 0, 64, 0, true, false, true);
        assertEquals(above, tracker.getTrackedStateOrBelow(10, 65, 10, true).pos());
    }
}
