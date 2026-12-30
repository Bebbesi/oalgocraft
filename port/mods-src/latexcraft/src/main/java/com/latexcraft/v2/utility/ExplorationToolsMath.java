package com.latexcraft.v2.utility;

import java.util.List;

/**
 * Pure-Java geometry, compass octant, particle-beam sampling, and safe obelisk arrival-offset
 * calculations for {@link ModExplorationToolsV4}.
 *
 * <p>Kept completely free of Minecraft registry bootstrap so unit tests can exercise every edge
 * case directly.
 */
public final class ExplorationToolsMath {

    /**
     * Ordered candidate landing offsets around a bound {@code obsidian_resonance_obelisk}
     * (4 cardinal sides -> 4 diagonals -> directly atop the obelisk as a last resort).
     */
    public static final List<IntOffset> OBELISK_LANDING_OFFSETS = List.of(
            new IntOffset(0, 0, -1),
            new IntOffset(0, 0, 1),
            new IntOffset(1, 0, 0),
            new IntOffset(-1, 0, 0),
            new IntOffset(1, 0, -1),
            new IntOffset(-1, 0, -1),
            new IntOffset(1, 0, 1),
            new IntOffset(-1, 0, 1),
            new IntOffset(0, 1, 0)
    );

    public record IntOffset(int dx, int dy, int dz) {}

    public record Vec3Point(double x, double y, double z) {}

    /** 8-way Minecraft horizontal compass octants (-Z = North, +X = East, +Z = South, -X = West). */
    public enum CompassOctant {
        NORTH("N", "north", "North"),
        NORTHEAST("NE", "northeast", "Northeast"),
        EAST("E", "east", "East"),
        SOUTHEAST("SE", "southeast", "Southeast"),
        SOUTH("S", "south", "South"),
        SOUTHWEST("SW", "southwest", "Southwest"),
        WEST("W", "west", "West"),
        NORTHWEST("NW", "northwest", "Northwest");

        private final String abbr;
        private final String langSuffix;
        private final String fallbackEn;

        CompassOctant(String abbr, String langSuffix, String fallbackEn) {
            this.abbr = abbr;
            this.langSuffix = langSuffix;
            this.fallbackEn = fallbackEn;
        }

        public String abbr() {
            return abbr;
        }

        public String langKey() {
            return "direction.latexcraft." + langSuffix;
        }

        public String fallbackEn() {
            return fallbackEn;
        }
    }

    private ExplorationToolsMath() {}

    /** Safely normalizes an arbitrary index into {@code [0, count - 1]}. */
    public static int normalizeTargetIndex(int index, int count) {
        if (count <= 0) {
            throw new IllegalArgumentException("count must be positive: " + count);
        }
        return Math.floorMod(index, count);
    }

    /** Advances the selected target index by one with safe wrap-around. */
    public static int cycleTargetIndex(int currentIndex, int count) {
        return normalizeTargetIndex(normalizeTargetIndex(currentIndex, count) + 1, count);
    }

    /** Computes horizontal Euclidean block distance between two XZ coordinates. */
    public static int computeHorizontalDistance(int fromX, int fromZ, int toX, int toZ) {
        double dx = (double) toX - fromX;
        double dz = (double) toZ - fromZ;
        return (int) Math.round(Math.hypot(dx, dz));
    }

    /**
     * Resolves the 8-way compass octant pointing from origin toward {@code (dx, dz)} in Minecraft
     * world space ({@code -Z = North}, {@code +X = East}, {@code +Z = South}, {@code -X = West}).
     */
    public static CompassOctant computeCompassOctant(double dx, double dz) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz) || (Math.abs(dx) < 1.0e-9 && Math.abs(dz) < 1.0e-9)) {
            return CompassOctant.NORTH;
        }
        // Angle clockwise from North (-Z): atan2(dx, -dz) in [-pi, pi]
        double deg = Math.toDegrees(Math.atan2(dx, -dz));
        if (deg < 0.0) {
            deg += 360.0;
        }
        int sector = (int) Math.floor((deg + 22.5) / 45.0) & 7;
        return switch (sector) {
            case 0 -> CompassOctant.NORTH;
            case 1 -> CompassOctant.NORTHEAST;
            case 2 -> CompassOctant.EAST;
            case 3 -> CompassOctant.SOUTHEAST;
            case 4 -> CompassOctant.SOUTH;
            case 5 -> CompassOctant.SOUTHWEST;
            case 6 -> CompassOctant.WEST;
            default -> CompassOctant.NORTHWEST;
        };
    }

    /**
     * Computes a smooth slightly arching guiding particle beam sample from {@code origin} toward
     * {@code targetXZ}, clamped to {@code maxBeamLength} blocks (or rising gently overhead when
     * standing right on top of the structure).
     */
    public static Vec3Point sampleGuidingBeamPoint(
            double originX,
            double originY,
            double originZ,
            double targetX,
            double targetZ,
            int stepIndex,
            int totalSteps,
            double maxBeamLength
    ) {
        if (totalSteps <= 0) {
            return new Vec3Point(originX, originY, originZ);
        }
        double t = Math.clamp((double) (stepIndex + 1) / totalSteps, 0.0, 1.0);
        double dx = targetX - originX;
        double dz = targetZ - originZ;
        double dist = Math.hypot(dx, dz);
        if (!Double.isFinite(dist) || dist < 1.0e-4) {
            return new Vec3Point(originX, originY + 0.4 + t * 3.0, originZ);
        }
        double length = Math.min(Math.max(0.0, maxBeamLength), dist);
        double dirX = dx / dist;
        double dirZ = dz / dist;
        double px = originX + dirX * (length * t);
        double pz = originZ + dirZ * (length * t);
        double archY = Math.sin(t * Math.PI) * 0.85 + t * 0.65;
        return new Vec3Point(px, originY + archY, pz);
    }
}
