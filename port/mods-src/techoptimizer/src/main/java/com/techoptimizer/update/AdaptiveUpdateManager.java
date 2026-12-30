package com.techoptimizer.update;

import com.techoptimizer.api.LodLevel;
import com.techoptimizer.api.OptimizationPreset;
import com.techoptimizer.api.VisualDecision;
import com.techoptimizer.config.ConfigManager;
import net.minecraft.core.BlockPos;

/**
 * Schedules distance-based visual update intervals with deterministic phase staggering
 * keyed by {@link BlockPos#asLong()} to avoid frame-time spikes across large factories.
 * <p>
 * Strictly governs client-side visual extraction/rendering only; never alters simulation ticks.
 */
public final class AdaptiveUpdateManager {
    private final AdaptiveUpdateSettings settings;

    public AdaptiveUpdateManager(ConfigManager configManager) {
        this(AdaptiveUpdateSettings.fromConfig(configManager));
    }

    public AdaptiveUpdateManager(AdaptiveUpdateSettings settings) {
        this.settings = settings;
    }

    public int getEffectiveIntervalTicks(LodLevel lod) {
        if (!settings.isAdaptiveUpdatesEnabled() || lod == null) {
            return 1;
        }
        return Math.max(1, settings.getIntervalTicks(lod));
    }

    /**
     * Computes a deterministic 3D-mixed phase offset in {@code [0, interval - 1]} from {@code posLong}.
     */
    public static int hashPhaseOffset(long posLong, int interval) {
        if (interval <= 1) {
            return 0;
        }
        long z = posLong * 0x9E3779B97F4A7C15L;
        z = (z ^ (z >>> 30)) * 0xBF58476D1CE4E5B9L;
        z = (z ^ (z >>> 27)) * 0x94D049BB133111EBL;
        z = z ^ (z >>> 31);
        return (int) Math.floorMod(z, interval);
    }

    /**
     * Computes a deterministic phase offset in {@code [0, interval - 1]} from {@code posLong}.
     */
    public int computePhaseOffset(long posLong, int interval) {
        return hashPhaseOffset(posLong, interval);
    }

    public boolean isUpdateTick(BlockPos pos, long currentTick, LodLevel lod) {
        return isUpdateTick(pos != null ? pos.asLong() : 0L, currentTick, lod);
    }

    public boolean isUpdateTick(long posLong, long currentTick, LodLevel lod) {
        int interval = getEffectiveIntervalTicks(lod);
        return isUpdateTickWithInterval(posLong, currentTick, interval);
    }

    public boolean isUpdateTickWithInterval(long posLong, long currentTick, int interval) {
        if (interval <= 1) {
            return true;
        }
        int phase = computePhaseOffset(posLong, interval);
        long sum = currentTick + phase;
        if (sum >= 0L) {
            if ((interval & (interval - 1)) == 0) {
                return (sum & (interval - 1)) == 0L;
            }
            return (sum % interval) == 0L;
        }
        return Math.floorMod(sum, interval) == 0L;
    }

    public VisualDecision evaluateVisualDecision(
        long posLong,
        long currentTick,
        LodLevel lod,
        boolean inFrustum,
        boolean occluded,
        boolean whitelisted,
        boolean hasActiveAnimation
    ) {
        if (whitelisted) {
            return VisualDecision.FULL;
        }
        if (!inFrustum) {
            return VisualDecision.culled(lod, "outside_frustum");
        }
        if (occluded) {
            return VisualDecision.culled(lod, "occluded");
        }
        if (lod == LodLevel.SUSPENDED) {
            return VisualDecision.culled(LodLevel.SUSPENDED, "suspended_distance");
        }

        int interval = getEffectiveIntervalTicks(lod);
        boolean shouldUpdate = isUpdateTickWithInterval(posLong, currentTick, interval);
        OptimizationPreset preset = settings.getPreset();

        boolean shouldAnimate = lod.shouldRenderAnimations() && hasActiveAnimation && shouldUpdate;
        boolean shouldParticles = lod.shouldRenderParticles() && shouldUpdate && (!preset.isThrottleParticles() || lod == LodLevel.LOD0);

        return new VisualDecision(
            lod,
            shouldUpdate,
            shouldAnimate,
            shouldParticles,
            interval,
            shouldUpdate ? "scheduled_update" : "throttled_staggered"
        );
    }
}
