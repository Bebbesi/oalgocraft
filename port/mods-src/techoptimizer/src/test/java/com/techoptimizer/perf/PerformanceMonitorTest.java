package com.techoptimizer.perf;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.techoptimizer.api.LodLevel;
import com.techoptimizer.api.OptimizationPreset;
import com.techoptimizer.api.PerformanceSnapshot;
import com.techoptimizer.api.TechMachineCategory;
import com.techoptimizer.api.TrackedMachineState;
import java.util.List;
import net.minecraft.core.BlockPos;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class PerformanceMonitorTest {
    private PerformanceMonitor monitor;

    @BeforeEach
    void setUp() {
        monitor = new PerformanceMonitor();
    }

    @Test
    void initialSnapshotIsEmpty() {
        PerformanceSnapshot snapshot = monitor.getSnapshot();
        assertEquals(PerformanceSnapshot.EMPTY, snapshot);
        assertEquals(0, monitor.getDetailedMetrics().totalVisualUpdatesSaved());
    }

    @Test
    void recordsFrameMetricsAndLodDistribution() {
        monitor.beginFrame();
        monitor.recordMachineEvaluation(LodLevel.LOD0, true, false, true, false, false);
        monitor.recordMachineEvaluation(LodLevel.LOD1, true, false, true, false, true);
        monitor.recordMachineEvaluation(LodLevel.LOD2, true, false, false, true, true);
        monitor.recordMachineEvaluation(LodLevel.LOD3, false, true, false, true, true);
        monitor.recordMachineEvaluation(LodLevel.SUSPENDED, false, true, false, true, true);
        monitor.recordParticleAvoided();
        monitor.recordParticleAvoided();

        PerformanceSnapshot snapshot = monitor.endFrameWithDurationNs(10_000_000L, OptimizationPreset.PERFORMANCE);
        PerformanceMonitor.DetailedMetrics details = monitor.getDetailedMetrics();

        assertEquals(10.0, snapshot.averageFrameTimeMs(), 0.001);
        assertEquals(100.0, snapshot.estimatedFps(), 0.1);
        assertEquals(5, snapshot.totalTrackedMachines());
        assertEquals(3, snapshot.renderedMachines());
        assertEquals(2, snapshot.culledMachines());
        assertEquals(3, snapshot.throttledMachines());
        assertEquals(1, snapshot.suspendedMachines());
        assertEquals(2, snapshot.particlesSuppressed());
        assertEquals(2, snapshot.activeAnimations());
        assertEquals(OptimizationPreset.PERFORMANCE, snapshot.activePreset());

        assertEquals(1, details.lod0Count());
        assertEquals(1, details.lod1Count());
        assertEquals(1, details.lod2Count());
        assertEquals(1, details.lod3Count());
        assertEquals(1, details.suspendedCount());
        assertEquals(4, details.frameVisualUpdatesSaved());
        assertEquals(3, details.frameAnimationsSuspended());
        assertEquals(4L, details.totalVisualUpdatesSaved());
        assertEquals(3L, details.totalAnimationsSuspended());
        assertEquals(2L, details.totalParticlesAvoided());
        // 2*25 + 4*10 + 3*5 + 2*2 = 50 + 40 + 15 + 4 = 109 us
        assertEquals(109.0, details.estimatedSavedTimeUs(), 0.001);
        assertEquals(0.109, details.estimatedSavedTimeMs(), 0.0001);
    }

    @Test
    void rollingWindowEvictsOldestFramesAfterSixtyFrames() {
        for (int i = 0; i < 60; i++) {
            monitor.beginFrame();
            monitor.endFrameWithDurationNs(20_000_000L, OptimizationPreset.BALANCED);
        }
        assertEquals(20.0, monitor.getSnapshot().averageFrameTimeMs(), 0.001);

        // Push 60 frames at 10ms each; the 20ms frames should be completely evicted
        for (int i = 0; i < 60; i++) {
            monitor.beginFrame();
            monitor.endFrameWithDurationNs(10_000_000L, OptimizationPreset.BALANCED);
        }
        assertEquals(10.0, monitor.getSnapshot().averageFrameTimeMs(), 0.001);
        assertEquals(100.0, monitor.getSnapshot().estimatedFps(), 0.1);
    }

    @Test
    void resetAllClearsRollingAndCumulativeCounters() {
        monitor.beginFrame();
        monitor.recordMachineEvaluation(LodLevel.SUSPENDED, false, true, false, true, true);
        monitor.recordParticleAvoided();
        monitor.endFrameWithDurationNs(16_000_000L, OptimizationPreset.QUALITY);

        monitor.resetAll();

        assertEquals(PerformanceSnapshot.EMPTY, monitor.getSnapshot());
        PerformanceMonitor.DetailedMetrics details = monitor.getDetailedMetrics();
        assertEquals(0L, details.totalVisualUpdatesSaved());
        assertEquals(0L, details.totalAnimationsSuspended());
        assertEquals(0L, details.totalParticlesAvoided());
        assertEquals(0.0, details.estimatedSavedTimeUs(), 0.0001);
    }

    @Test
    void recordTrackedDistributionSynchronizesCounts() {
        List<TrackedMachineState> states = List.of(
            new TrackedMachineState(
                new BlockPos(0, 64, 0), "mekanism:crusher", "mekanism",
                TechMachineCategory.PROCESSING_MACHINE, 4.0, LodLevel.LOD0, 1, 0L, true, false, false, false
            ),
            new TrackedMachineState(
                new BlockPos(10, 64, 0), "ae2:drive", "ae2",
                TechMachineCategory.STORAGE, 100.0, LodLevel.LOD1, 2, 0L, true, false, false, false
            ),
            new TrackedMachineState(
                new BlockPos(80, 64, 0), "create:cogwheel", "create",
                TechMachineCategory.OTHER, 6400.0, LodLevel.SUSPENDED, 40, 0L, false, true, false, false
            )
        );

        monitor.beginFrame();
        monitor.recordTrackedDistribution(states);
        PerformanceSnapshot snap = monitor.endFrameWithDurationNs(16_666_667L, OptimizationPreset.BALANCED);

        assertEquals(3, snap.totalTrackedMachines());
        assertEquals(1, snap.culledMachines());
        assertEquals(1, snap.throttledMachines());
        assertEquals(1, snap.suspendedMachines());
        assertNotNull(monitor.getDetailedMetrics());
        assertTrue(monitor.getDetailedMetrics().estimatedSavedTimeUs() > 0.0);
    }

    @Test
    void endFrameDeferredSkipsPublishingUntilRequested() {
        monitor.beginFrame();
        monitor.recordParticleAvoided();
        monitor.endFrameDeferred(OptimizationPreset.BALANCED, false);
        assertEquals(PerformanceSnapshot.EMPTY, monitor.getSnapshot());
        assertEquals(0L, monitor.getDetailedMetrics().totalParticlesAvoided());

        monitor.beginFrame();
        monitor.recordParticleAvoided();
        monitor.endFrameDeferred(OptimizationPreset.BALANCED, true);
        assertEquals(2L, monitor.getDetailedMetrics().totalParticlesAvoided());
        assertTrue(monitor.getSnapshot().averageFrameTimeMs() > 0.0);
    }

    @Test
    void markFrameStartPreservesPreFrameParticlesUntilPostReset() {
        monitor.recordParticleAvoided();
        monitor.recordParticleAvoided();
        monitor.markFrameStart();
        monitor.recordParticleAvoided();
        monitor.endFrameDeferred(OptimizationPreset.BALANCED, true);

        assertEquals(3, monitor.getSnapshot().particlesSuppressed());
        assertEquals(3L, monitor.getDetailedMetrics().totalParticlesAvoided());

        monitor.resetFrameCounters();
        monitor.markFrameStart();
        monitor.endFrameDeferred(OptimizationPreset.BALANCED, true);
        assertEquals(0, monitor.getSnapshot().particlesSuppressed());
        assertEquals(3L, monitor.getDetailedMetrics().totalParticlesAvoided());
    }

    @Test
    void worldTrackedDistributionDoesNotClobberFrameRenderedOrSavedCounts() {
        monitor.beginFrame();
        monitor.recordMachineEvaluation(LodLevel.LOD0, true, false, true, false, false);
        monitor.recordMachineEvaluation(LodLevel.LOD2, true, false, false, true, true);
        monitor.updateTrackedDistribution(10, 4, 2, 2, 1, 1, 3);

        PerformanceSnapshot snap = monitor.endFrameWithDurationNs(16_000_000L, OptimizationPreset.BALANCED);
        PerformanceMonitor.DetailedMetrics details = monitor.getDetailedMetrics();

        assertEquals(10, snap.totalTrackedMachines());
        assertEquals(2, snap.renderedMachines(), "World-tracked update must not clobber frameRenderedMachines");
        assertEquals(1, details.frameVisualUpdatesSaved(), "World-tracked update must not clobber frameVisualUpdatesSaved");
        assertEquals(3, snap.culledMachines());
        assertEquals(4, details.lod0Count());
        assertEquals(1, details.suspendedCount());
    }
}
