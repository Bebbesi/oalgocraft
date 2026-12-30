package com.techoptimizer.perf;

import com.techoptimizer.api.LodLevel;
import com.techoptimizer.api.OptimizationPreset;
import com.techoptimizer.api.PerformanceSnapshot;
import com.techoptimizer.api.TrackedMachineState;
import java.util.Collection;
import java.util.concurrent.atomic.AtomicReference;

/**
 * Thread-safe, zero-allocation-per-frame performance telemetry collector for TechOptimizer.
 * Tracks LOD distribution, culled/rendered machines, visual updates saved, animations suspended,
 * particles avoided, and rolling-average frame time / estimated render time saved.
 */
public final class PerformanceMonitor {
    private static final int ROLLING_WINDOW_SIZE = 60;
    private static final double ESTIMATED_US_PER_CULLED_ENTITY = 25.0;
    private static final double ESTIMATED_US_PER_THROTTLED_UPDATE = 10.0;
    private static final double ESTIMATED_US_PER_SUSPENDED_ANIMATION = 5.0;
    private static final double ESTIMATED_US_PER_AVOIDED_PARTICLE = 2.0;

    private final long[] frameTimeNsRing = new long[ROLLING_WINDOW_SIZE];
    private final double[] savedTimeUsRing = new double[ROLLING_WINDOW_SIZE];
    private int ringIndex;
    private int ringCount;
    private long rollingFrameTimeNsSum;
    private double rollingSavedTimeUsSum;

    // Per-frame counters (mutated on render/client thread, zero allocations)
    private int frameDetectedMachines;
    private int frameRenderedMachines;
    private int frameCulledMachines;
    private int frameLod0Count;
    private int frameLod1Count;
    private int frameLod2Count;
    private int frameLod3Count;
    private int frameSuspendedCount;
    private int frameVisualUpdatesSaved;
    private int frameAnimationsSuspended;
    private int frameActiveAnimations;
    private int frameParticlesAvoided;

    // World-tracked counts (updated cleanly without clobbering per-frame evaluation counters)
    private int worldTrackedTotal;
    private int worldLod0Count;
    private int worldLod1Count;
    private int worldLod2Count;
    private int worldLod3Count;
    private int worldSuspendedCount;
    private int worldCulledCount;

    // Cumulative counters for session reporting
    private long totalVisualUpdatesSaved;
    private long totalAnimationsSuspended;
    private long totalParticlesAvoided;

    private long lastFrameStartNs;
    private long prevFramePreNs;

    private final AtomicReference<PerformanceSnapshot> latestSnapshot =
        new AtomicReference<>(PerformanceSnapshot.EMPTY);
    private final AtomicReference<DetailedMetrics> latestDetailedMetrics =
        new AtomicReference<>(DetailedMetrics.EMPTY);

    /**
     * Immutable extended telemetry for HUD overlay and /techoptimizer stats.
     */
    public record DetailedMetrics(
        PerformanceSnapshot snapshot,
        int lod0Count,
        int lod1Count,
        int lod2Count,
        int lod3Count,
        int suspendedCount,
        int frameVisualUpdatesSaved,
        int frameAnimationsSuspended,
        long totalVisualUpdatesSaved,
        long totalAnimationsSuspended,
        long totalParticlesAvoided,
        double estimatedSavedTimeUs,
        double estimatedSavedTimeMs
    ) {
        public static final DetailedMetrics EMPTY = new DetailedMetrics(
            PerformanceSnapshot.EMPTY,
            0, 0, 0, 0, 0,
            0, 0,
            0L, 0L, 0L,
            0.0, 0.0
        );
    }

    /**
     * Marks the start of a render frame. Zero allocations.
     */
    public void beginFrame() {
        lastFrameStartNs = System.nanoTime();
        resetFrameCounters();
    }

    /**
     * Records the start timestamp of a render frame without clearing pre-frame tick counters
     * such as particles suppressed during {@code ClientTickEvent}. Zero allocations.
     */
    public void markFrameStart() {
        long now = System.nanoTime();
        if (prevFramePreNs > 0L) {
            lastFrameStartNs = prevFramePreNs;
        } else {
            lastFrameStartNs = now;
        }
        prevFramePreNs = now;
    }

    /**
     * Resets per-frame counters without allocating.
     */
    public void resetFrameCounters() {
        frameDetectedMachines = 0;
        frameRenderedMachines = 0;
        frameCulledMachines = 0;
        frameLod0Count = 0;
        frameLod1Count = 0;
        frameLod2Count = 0;
        frameLod3Count = 0;
        frameSuspendedCount = 0;
        frameVisualUpdatesSaved = 0;
        frameAnimationsSuspended = 0;
        frameActiveAnimations = 0;
        frameParticlesAvoided = 0;
    }

    /**
     * Records a single BlockEntity visual evaluation for the current frame. Zero allocations.
     */
    public void recordMachineEvaluation(
        LodLevel lod,
        boolean rendered,
        boolean culled,
        boolean animationActive,
        boolean animationSuspended,
        boolean visualUpdateSaved
    ) {
        frameDetectedMachines++;
        if (rendered) {
            frameRenderedMachines++;
        }
        if (culled) {
            frameCulledMachines++;
        }
        switch (lod) {
            case LOD0 -> frameLod0Count++;
            case LOD1 -> frameLod1Count++;
            case LOD2 -> frameLod2Count++;
            case LOD3 -> frameLod3Count++;
            case SUSPENDED -> frameSuspendedCount++;
        }
        if (animationActive) {
            frameActiveAnimations++;
        }
        if (animationSuspended) {
            frameAnimationsSuspended++;
            totalAnimationsSuspended++;
        }
        if (visualUpdateSaved) {
            frameVisualUpdatesSaved++;
            totalVisualUpdatesSaved++;
        }
    }

    /**
     * Records a particle that was suppressed by LOD/distance throttling. Zero allocations.
     */
    public void recordParticleAvoided() {
        frameParticlesAvoided++;
        totalParticlesAvoided++;
    }

    /**
     * Updates world-tracked LOD distribution using zero-allocation primitive counts without
     * mixing scopes into per-frame {@code frameRenderedMachines} / {@code frameVisualUpdatesSaved}.
     */
    public void updateTrackedDistribution(int total, int l0, int l1, int l2, int l3, int susp, int culled) {
        worldTrackedTotal = total;
        worldLod0Count = l0;
        worldLod1Count = l1;
        worldLod2Count = l2;
        worldLod3Count = l3;
        worldSuspendedCount = susp;
        worldCulledCount = culled;
    }

    /**
     * Synchronizes world-tracked LOD distribution from tracked machine states without clobbering
     * per-frame evaluation counters.
     */
    public void recordTrackedDistribution(Collection<TrackedMachineState> states) {
        if (states == null || states.isEmpty()) {
            updateTrackedDistribution(0, 0, 0, 0, 0, 0, 0);
            return;
        }
        int total = 0;
        int l0 = 0;
        int l1 = 0;
        int l2 = 0;
        int l3 = 0;
        int susp = 0;
        int culled = 0;
        for (TrackedMachineState state : states) {
            total++;
            if (state.occluded() || !state.visibleInFrustum()) {
                culled++;
            }
            switch (state.lodLevel()) {
                case LOD0 -> l0++;
                case LOD1 -> l1++;
                case LOD2 -> l2++;
                case LOD3 -> l3++;
                case SUSPENDED -> susp++;
            }
        }
        updateTrackedDistribution(total, l0, l1, l2, l3, susp, culled);
    }

    /**
     * Completes the current frame using elapsed wall-clock time since {@link #beginFrame()}
     * and publishes an immutable {@link PerformanceSnapshot}.
     */
    public PerformanceSnapshot endFrame(OptimizationPreset activePreset) {
        long now = System.nanoTime();
        long elapsedNs = lastFrameStartNs > 0L ? Math.max(1L, now - lastFrameStartNs) : 16_666_667L;
        return endFrameWithDurationNs(elapsedNs, activePreset);
    }

    /**
     * Completes the current frame using elapsed wall-clock time since {@link #beginFrame()},
     * optionally skipping immutable snapshot allocation when no HUD or command needs a fresh publish.
     */
    public void endFrameDeferred(OptimizationPreset activePreset, boolean publishSnapshot) {
        long now = System.nanoTime();
        long elapsedNs = lastFrameStartNs > 0L ? Math.max(1L, now - lastFrameStartNs) : 16_666_667L;
        if (publishSnapshot) {
            endFrameWithDurationNs(elapsedNs, activePreset);
        } else {
            recordFrameTimingOnly(elapsedNs);
        }
    }

    private void recordFrameTimingOnly(long frameTimeNs) {
        long clampedNs = Math.max(1L, frameTimeNs);
        int effectiveCulled = Math.max(frameCulledMachines, worldCulledCount);
        double estimatedSavedUs =
            (effectiveCulled * ESTIMATED_US_PER_CULLED_ENTITY)
                + (frameVisualUpdatesSaved * ESTIMATED_US_PER_THROTTLED_UPDATE)
                + (frameAnimationsSuspended * ESTIMATED_US_PER_SUSPENDED_ANIMATION)
                + (frameParticlesAvoided * ESTIMATED_US_PER_AVOIDED_PARTICLE);

        if (ringCount == ROLLING_WINDOW_SIZE) {
            rollingFrameTimeNsSum -= frameTimeNsRing[ringIndex];
            rollingSavedTimeUsSum -= savedTimeUsRing[ringIndex];
        } else {
            ringCount++;
        }
        frameTimeNsRing[ringIndex] = clampedNs;
        savedTimeUsRing[ringIndex] = estimatedSavedUs;
        rollingFrameTimeNsSum += clampedNs;
        rollingSavedTimeUsSum += estimatedSavedUs;
        ringIndex = (ringIndex + 1) % ROLLING_WINDOW_SIZE;
    }

    /**
     * Completes the current frame with an explicit frame duration in nanoseconds (useful for tests
     * and external frame timers) and publishes an immutable {@link PerformanceSnapshot}.
     */
    public PerformanceSnapshot endFrameWithDurationNs(long frameTimeNs, OptimizationPreset activePreset) {
        recordFrameTimingOnly(frameTimeNs);

        double avgFrameTimeMs = (rollingFrameTimeNsSum / (double) ringCount) / 1_000_000.0;
        double estimatedFps = avgFrameTimeMs > 0.0001 ? Math.min(9999.0, 1000.0 / avgFrameTimeMs) : 0.0;
        double avgSavedUs = rollingSavedTimeUsSum / ringCount;

        int outTotal = worldTrackedTotal > 0 ? worldTrackedTotal : frameDetectedMachines;
        int outL0 = worldTrackedTotal > 0 ? worldLod0Count : frameLod0Count;
        int outL1 = worldTrackedTotal > 0 ? worldLod1Count : frameLod1Count;
        int outL2 = worldTrackedTotal > 0 ? worldLod2Count : frameLod2Count;
        int outL3 = worldTrackedTotal > 0 ? worldLod3Count : frameLod3Count;
        int outSusp = worldTrackedTotal > 0 ? worldSuspendedCount : frameSuspendedCount;
        int outCulled = Math.max(frameCulledMachines, worldCulledCount);
        int throttled = outL1 + outL2 + outL3;
        OptimizationPreset preset = activePreset != null ? activePreset : OptimizationPreset.BALANCED;

        PerformanceSnapshot snapshot = new PerformanceSnapshot(
            avgFrameTimeMs,
            estimatedFps,
            outTotal,
            frameRenderedMachines,
            outCulled,
            throttled,
            outSusp,
            frameParticlesAvoided,
            frameActiveAnimations,
            preset
        );

        DetailedMetrics detailed = new DetailedMetrics(
            snapshot,
            outL0,
            outL1,
            outL2,
            outL3,
            outSusp,
            frameVisualUpdatesSaved,
            frameAnimationsSuspended,
            totalVisualUpdatesSaved,
            totalAnimationsSuspended,
            totalParticlesAvoided,
            avgSavedUs,
            avgSavedUs / 1000.0
        );

        latestSnapshot.set(snapshot);
        latestDetailedMetrics.set(detailed);
        return snapshot;
    }

    /**
     * Thread-safe read of the latest published performance snapshot.
     */
    public PerformanceSnapshot getSnapshot() {
        return latestSnapshot.get();
    }

    /**
     * Thread-safe read of the latest extended telemetry metrics.
     */
    public DetailedMetrics getDetailedMetrics() {
        return latestDetailedMetrics.get();
    }

    /**
     * Clears all rolling averages, frame counters, and cumulative totals (e.g. on world unload).
     */
    public void resetAll() {
        resetFrameCounters();
        for (int i = 0; i < ROLLING_WINDOW_SIZE; i++) {
            frameTimeNsRing[i] = 0L;
            savedTimeUsRing[i] = 0.0;
        }
        ringIndex = 0;
        ringCount = 0;
        rollingFrameTimeNsSum = 0L;
        rollingSavedTimeUsSum = 0.0;
        worldTrackedTotal = 0;
        worldLod0Count = 0;
        worldLod1Count = 0;
        worldLod2Count = 0;
        worldLod3Count = 0;
        worldSuspendedCount = 0;
        worldCulledCount = 0;
        totalVisualUpdatesSaved = 0L;
        totalAnimationsSuspended = 0L;
        totalParticlesAvoided = 0L;
        lastFrameStartNs = 0L;
        prevFramePreNs = 0L;
        latestSnapshot.set(PerformanceSnapshot.EMPTY);
        latestDetailedMetrics.set(DetailedMetrics.EMPTY);
    }
}
