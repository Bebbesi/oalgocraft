package com.techoptimizer.lod;

import com.techoptimizer.api.LodLevel;
import com.techoptimizer.config.ConfigManager;

/**
 * Resolves visual {@link LodLevel} tiers with configurable distance hysteresis
 * to prevent rapid flickering/pop-in when the camera hovers near a boundary.
 */
public final class LODManager {
    public static final double DEFAULT_HYSTERESIS_MARGIN = 3.0;

    private final LodSettings settings;

    public LODManager(ConfigManager configManager) {
        this(LodSettings.fromConfig(configManager, DEFAULT_HYSTERESIS_MARGIN));
    }

    public LODManager(ConfigManager configManager, double hysteresisMargin) {
        this(LodSettings.fromConfig(configManager, Math.max(0.0, hysteresisMargin)));
    }

    public LODManager(LodSettings settings) {
        this.settings = settings;
    }

    /**
     * Computes the {@link LodLevel} for a squared distance, applying hysteresis relative
     * to {@code previousLod} when non-null.
     */
    public LodLevel resolveLod(double distanceSq, LodLevel previousLod, boolean whitelisted, boolean blacklisted) {
        if (whitelisted) {
            return LodLevel.LOD0;
        }
        if (!settings.isLodEnabled()) {
            return LodLevel.LOD0;
        }
        if (Double.isNaN(distanceSq)) {
            return previousLod != null ? previousLod : LodLevel.LOD0;
        }

        double margin = Math.max(0.0, settings.getHysteresisMargin());
        double d0 = Math.max(0.0, settings.getMaxDistance(LodLevel.LOD0));
        double d1 = Math.max(d0, settings.getMaxDistance(LodLevel.LOD1));
        double d2 = Math.max(d1, settings.getMaxDistance(LodLevel.LOD2));
        double d3 = Math.max(d2, settings.getMaxDistance(LodLevel.LOD3));
        double safeDistSq = Math.max(0.0, distanceSq);

        if (blacklisted && safeDistSq > d1 * d1) {
            return LodLevel.SUSPENDED;
        }

        if (previousLod == null || margin <= 0.0) {
            return resolveWithoutHysteresisSq(safeDistSq, d0 * d0, d1 * d1, d2 * d2, d3 * d3);
        }

        LodLevel raw = resolveWithoutHysteresisSq(safeDistSq, d0 * d0, d1 * d1, d2 * d2, d3 * d3);
        if (raw == previousLod) {
            return previousLod;
        }

        if (raw.getTier() > previousLod.getTier()) {
            // Moving farther away: require crossing threshold + margin before downgrading.
            double out0Sq = (d0 + margin) * (d0 + margin);
            double out1Sq = (d1 + margin) * (d1 + margin);
            double out2Sq = (d2 + margin) * (d2 + margin);
            double out3Sq = (d3 + margin) * (d3 + margin);
            return switch (previousLod) {
                case LOD0 -> safeDistSq <= out0Sq ? LodLevel.LOD0 : resolveDowngradeFromSq(safeDistSq, out1Sq, out2Sq, out3Sq);
                case LOD1 -> safeDistSq <= out1Sq ? LodLevel.LOD1 : resolveDowngradeFromSq(safeDistSq, -1.0, out2Sq, out3Sq);
                case LOD2 -> safeDistSq <= out2Sq ? LodLevel.LOD2 : (safeDistSq <= out3Sq ? LodLevel.LOD3 : LodLevel.SUSPENDED);
                case LOD3 -> safeDistSq <= out3Sq ? LodLevel.LOD3 : LodLevel.SUSPENDED;
                case SUSPENDED -> LodLevel.SUSPENDED;
            };
        }

        // Moving closer: require crossing threshold - margin before upgrading.
        double in0 = Math.max(0.0, d0 - margin);
        double in1 = Math.max(0.0, d1 - margin);
        double in2 = Math.max(0.0, d2 - margin);
        double in3 = Math.max(0.0, d3 - margin);

        if (safeDistSq <= in0 * in0) {
            return LodLevel.LOD0;
        }
        if (safeDistSq <= in1 * in1 && previousLod.getTier() > LodLevel.LOD1.getTier()) {
            return LodLevel.LOD1;
        }
        if (safeDistSq <= in2 * in2 && previousLod.getTier() > LodLevel.LOD2.getTier()) {
            return LodLevel.LOD2;
        }
        if (safeDistSq <= in3 * in3 && previousLod.getTier() > LodLevel.LOD3.getTier()) {
            return LodLevel.LOD3;
        }
        return previousLod;
    }

    public LodVisualProfile getVisualProfile(LodLevel level) {
        return LodVisualProfile.forLevel(level);
    }

    private static LodLevel resolveWithoutHysteresisSq(double distSq, double d0Sq, double d1Sq, double d2Sq, double d3Sq) {
        if (distSq <= d0Sq) {
            return LodLevel.LOD0;
        }
        if (distSq <= d1Sq) {
            return LodLevel.LOD1;
        }
        if (distSq <= d2Sq) {
            return LodLevel.LOD2;
        }
        if (distSq <= d3Sq) {
            return LodLevel.LOD3;
        }
        return LodLevel.SUSPENDED;
    }

    private static LodLevel resolveDowngradeFromSq(double distSq, double out1Sq, double out2Sq, double out3Sq) {
        if (distSq <= out1Sq) {
            return LodLevel.LOD1;
        }
        if (distSq <= out2Sq) {
            return LodLevel.LOD2;
        }
        if (distSq <= out3Sq) {
            return LodLevel.LOD3;
        }
        return LodLevel.SUSPENDED;
    }
}
