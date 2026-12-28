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

        double distance = Math.sqrt(Math.max(0.0, distanceSq));
        double margin = Math.max(0.0, settings.getHysteresisMargin());

        double d0 = Math.max(0.0, settings.getMaxDistance(LodLevel.LOD0));
        double d1 = Math.max(d0, settings.getMaxDistance(LodLevel.LOD1));
        double d2 = Math.max(d1, settings.getMaxDistance(LodLevel.LOD2));
        double d3 = Math.max(d2, settings.getMaxDistance(LodLevel.LOD3));

        if (blacklisted && distance > d1) {
            return LodLevel.SUSPENDED;
        }

        if (previousLod == null || margin <= 0.0) {
            return resolveWithoutHysteresis(distance, d0, d1, d2, d3);
        }

        LodLevel raw = resolveWithoutHysteresis(distance, d0, d1, d2, d3);
        if (raw == previousLod) {
            return previousLod;
        }

        if (raw.getTier() > previousLod.getTier()) {
            // Moving farther away: require crossing threshold + margin before downgrading.
            return switch (previousLod) {
                case LOD0 -> distance <= d0 + margin ? LodLevel.LOD0 : resolveDowngradeFrom(distance, margin, d1, d2, d3);
                case LOD1 -> distance <= d1 + margin ? LodLevel.LOD1 : resolveDowngradeFrom(distance, margin, Double.NEGATIVE_INFINITY, d2, d3);
                case LOD2 -> distance <= d2 + margin ? LodLevel.LOD2 : (distance <= d3 + margin ? LodLevel.LOD3 : LodLevel.SUSPENDED);
                case LOD3 -> distance <= d3 + margin ? LodLevel.LOD3 : LodLevel.SUSPENDED;
                case SUSPENDED -> LodLevel.SUSPENDED;
            };
        }

        // Moving closer: require crossing threshold - margin before upgrading.
        double in0 = Math.max(0.0, d0 - margin);
        double in1 = Math.max(0.0, d1 - margin);
        double in2 = Math.max(0.0, d2 - margin);
        double in3 = Math.max(0.0, d3 - margin);

        if (distance <= in0) {
            return LodLevel.LOD0;
        }
        if (distance <= in1 && previousLod.getTier() > LodLevel.LOD1.getTier()) {
            return LodLevel.LOD1;
        }
        if (distance <= in2 && previousLod.getTier() > LodLevel.LOD2.getTier()) {
            return LodLevel.LOD2;
        }
        if (distance <= in3 && previousLod.getTier() > LodLevel.LOD3.getTier()) {
            return LodLevel.LOD3;
        }
        return previousLod;
    }

    public LodVisualProfile getVisualProfile(LodLevel level) {
        return LodVisualProfile.forLevel(level);
    }

    private static LodLevel resolveWithoutHysteresis(double distance, double d0, double d1, double d2, double d3) {
        if (distance <= d0) {
            return LodLevel.LOD0;
        }
        if (distance <= d1) {
            return LodLevel.LOD1;
        }
        if (distance <= d2) {
            return LodLevel.LOD2;
        }
        if (distance <= d3) {
            return LodLevel.LOD3;
        }
        return LodLevel.SUSPENDED;
    }

    private static LodLevel resolveDowngradeFrom(double distance, double margin, double d1, double d2, double d3) {
        if (distance <= d1 + margin) {
            return LodLevel.LOD1;
        }
        if (distance <= d2 + margin) {
            return LodLevel.LOD2;
        }
        if (distance <= d3 + margin) {
            return LodLevel.LOD3;
        }
        return LodLevel.SUSPENDED;
    }
}
