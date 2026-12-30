package com.latexcraft.v2.dimension;

import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.function.IntPredicate;

/**
 * Pure-Java rectangular portal frame detector and safe landing platform calculator for the
 * Latex Dimension portal ({@code latexcraft:latex_portal}).
 *
 * <p>Kept free of Minecraft runtime classes so unit tests can exhaustively verify frame detection,
 * size bounds, breakage checks, and safe void/suffocation-proof arrival calculations without
 * bootstrapping registries.
 */
public final class PortalFrameMath {

    /** Minimum inner opening width (outer frame width = 4, matching Nether portal). */
    public static final int MIN_INNER_WIDTH = 2;
    /** Maximum inner opening width (outer frame width = 23). */
    public static final int MAX_INNER_WIDTH = 21;
    /** Minimum inner opening height (outer frame height = 5, matching Nether portal). */
    public static final int MIN_INNER_HEIGHT = 3;
    /** Maximum inner opening height (outer frame height = 23). */
    public static final int MAX_INNER_HEIGHT = 21;

    /** Standard return portal opening dimensions (4x5 outer frame). */
    public static final int DEFAULT_RETURN_INNER_WIDTH = 2;
    public static final int DEFAULT_RETURN_INNER_HEIGHT = 3;

    /** Half-extent of the solid landing platform (2 -> 5x5 cobble pad). */
    public static final int PLATFORM_HALF_EXTENT = 2;

    /** Vertical safe clamping band for dimension arrival when no natural ground is found. */
    public static final int SAFE_MIN_Y = 48;
    public static final int SAFE_MAX_Y = 120;
    public static final int DEFAULT_FALLBACK_Y = 72;

    /** Horizontal plane axis along which the portal opening spans. */
    public enum PortalAxis {
        /** Opening spans along X; entities walk through along Z. */
        X(1, 0, 0, 1),
        /** Opening spans along Z; entities walk through along X. */
        Z(0, 1, 1, 0);

        private final int stepX;
        private final int stepZ;
        private final int normalX;
        private final int normalZ;

        PortalAxis(int stepX, int stepZ, int normalX, int normalZ) {
            this.stepX = stepX;
            this.stepZ = stepZ;
            this.normalX = normalX;
            this.normalZ = normalZ;
        }

        public int stepX() {
            return stepX;
        }

        public int stepZ() {
            return stepZ;
        }

        public int normalX() {
            return normalX;
        }

        public int normalZ() {
            return normalZ;
        }
    }

    /** Simple 3D integer block coordinate. */
    public record IntPos(int x, int y, int z) {
        public IntPos offset(int dx, int dy, int dz) {
            return new IntPos(x + dx, y + dy, z + dz);
        }
    }

    /** Predicate testing a 3D world cell. */
    @FunctionalInterface
    public interface CellPredicate {
        boolean test(int x, int y, int z);
    }

    /** Validated rectangular portal opening inside a frame. */
    public record DetectedFrame(
            PortalAxis axis,
            int originX,
            int originY,
            int originZ,
            int innerWidth,
            int innerHeight
    ) {
        public int outerWidth() {
            return innerWidth + 2;
        }

        public int outerHeight() {
            return innerHeight + 2;
        }

        public int interiorCellCount() {
            return innerWidth * innerHeight;
        }

        public IntPos interiorCell(int w, int h) {
            return new IntPos(
                    originX + axis.stepX() * w,
                    originY + h,
                    originZ + axis.stepZ() * w
            );
        }

        public List<IntPos> interiorCells() {
            List<IntPos> cells = new ArrayList<>(interiorCellCount());
            for (int h = 0; h < innerHeight; h++) {
                for (int w = 0; w < innerWidth; w++) {
                    cells.add(interiorCell(w, h));
                }
            }
            return cells;
        }

        /**
         * Returns all required frame edge cells (bottom, top, left, right), excluding the 4
         * optional corners.
         */
        public List<IntPos> requiredFrameEdgeCells() {
            List<IntPos> edges = new ArrayList<>(2 * innerWidth + 2 * innerHeight);
            for (int w = 0; w < innerWidth; w++) {
                edges.add(interiorCell(w, -1));
                edges.add(interiorCell(w, innerHeight));
            }
            for (int h = 0; h < innerHeight; h++) {
                edges.add(interiorCell(-1, h));
                edges.add(interiorCell(innerWidth, h));
            }
            return edges;
        }

        /** Returns the 4 corner cells of the outer frame. */
        public List<IntPos> cornerCells() {
            return List.of(
                    interiorCell(-1, -1),
                    interiorCell(innerWidth, -1),
                    interiorCell(-1, innerHeight),
                    interiorCell(innerWidth, innerHeight)
            );
        }

        public double centerX() {
            return originX + axis.stepX() * (innerWidth * 0.5) + (axis == PortalAxis.Z ? 0.5 : 0.0);
        }

        public double centerZ() {
            return originZ + axis.stepZ() * (innerWidth * 0.5) + (axis == PortalAxis.X ? 0.5 : 0.0);
        }
    }

    /** Complete deterministic build plan for a safe arrival platform + return portal. */
    public record SafeLandingPlan(
            DetectedFrame returnPortal,
            List<IntPos> platformFloorCells,
            List<IntPos> frameCells,
            List<IntPos> portalInteriorCells,
            List<IntPos> clearAirCells,
            double spawnX,
            double spawnY,
            double spawnZ
    ) {}

    private PortalFrameMath() {}

    /**
     * Pure-Java O(1) portal break-cascade rule: an already-lit portal cell only cares about
     * neighbor changes along the portal plane (Y or its own horizontal axis), and remains intact
     * iff that neighbor is either a portal cell on the same axis or a frame block.
     */
    public static boolean shouldPortalCellSurviveUpdate(
            PortalAxis portalAxis,
            boolean neighborAlongY,
            PortalAxis neighborHorizontalAxis,
            boolean neighborIsSameAxisPortal,
            boolean neighborIsFrame
    ) {
        if (portalAxis == null) {
            return false;
        }
        boolean alongPortalPlane = neighborAlongY || neighborHorizontalAxis == portalAxis;
        if (!alongPortalPlane) {
            return true;
        }
        return neighborIsSameAxisPortal || neighborIsFrame;
    }

    /**
     * Attempts to detect a valid rectangular portal frame along either {@link PortalAxis#X} or
     * {@link PortalAxis#Z} containing {@code (startX, startY, startZ)}.
     */
    public static Optional<DetectedFrame> detectAnyAxis(
            int startX,
            int startY,
            int startZ,
            CellPredicate isFrame,
            CellPredicate isInterior
    ) {
        return detectAnyAxisInBounds(
                startX, startY, startZ, Integer.MIN_VALUE + 32, Integer.MAX_VALUE - 32, isFrame, isInterior);
    }

    /**
     * Bounds-clamped variant of {@link #detectAnyAxis} that guarantees vertical scans stay strictly
     * inside {@code [minY, maxY)} (world build height).
     */
    public static Optional<DetectedFrame> detectAnyAxisInBounds(
            int startX,
            int startY,
            int startZ,
            int minY,
            int maxY,
            CellPredicate isFrame,
            CellPredicate isInterior
    ) {
        Optional<DetectedFrame> xFrame = detectFrameInBounds(
                startX, startY, startZ, PortalAxis.X, minY, maxY, isFrame, isInterior);
        if (xFrame.isPresent()) {
            return xFrame;
        }
        return detectFrameInBounds(startX, startY, startZ, PortalAxis.Z, minY, maxY, isFrame, isInterior);
    }

    /**
     * Detects a valid rectangular portal frame aligned with {@code axis} that encloses the interior
     * cell {@code (startX, startY, startZ)}.
     */
    public static Optional<DetectedFrame> detectFrame(
            int startX,
            int startY,
            int startZ,
            PortalAxis axis,
            CellPredicate isFrame,
            CellPredicate isInterior
    ) {
        return detectFrameInBounds(
                startX, startY, startZ, axis, Integer.MIN_VALUE + 32, Integer.MAX_VALUE - 32, isFrame, isInterior);
    }

    /**
     * Bounds-clamped rectangular portal frame detector preventing vertical world-limit escapes or
     * integer overflow near extreme coordinates.
     */
    public static Optional<DetectedFrame> detectFrameInBounds(
            int startX,
            int startY,
            int startZ,
            PortalAxis axis,
            int minY,
            int maxY,
            CellPredicate isFrame,
            CellPredicate isInterior
    ) {
        if (axis == null || isFrame == null || isInterior == null) {
            return Optional.empty();
        }
        if (minY >= maxY || startY <= minY || startY >= maxY - 1) {
            return Optional.empty();
        }
        // Guard against int overflow when scanning +/- (MAX_INNER_WIDTH + 1)
        if (startX < Integer.MIN_VALUE + 64 || startX > Integer.MAX_VALUE - 64
                || startZ < Integer.MIN_VALUE + 64 || startZ > Integer.MAX_VALUE - 64) {
            return Optional.empty();
        }
        if (!isInterior.test(startX, startY, startZ)) {
            return Optional.empty();
        }

        // 1. Scan downward to find the bottom interior row (leaving room for bottom frame at originY - 1 >= minY).
        int originY = startY;
        int downSteps = 0;
        while (downSteps < MAX_INNER_HEIGHT
                && originY - 1 > minY
                && isInterior.test(startX, originY - 1, startZ)) {
            originY--;
            downSteps++;
        }
        if (originY - 1 < minY || !isFrame.test(startX, originY - 1, startZ)) {
            return Optional.empty();
        }

        // 2. Scan negative along the axis to find the left-most interior column.
        int originX = startX;
        int originZ = startZ;
        int leftSteps = 0;
        while (leftSteps < MAX_INNER_WIDTH
                && isInterior.test(originX - axis.stepX(), originY, originZ - axis.stepZ())) {
            originX -= axis.stepX();
            originZ -= axis.stepZ();
            leftSteps++;
        }
        if (!isFrame.test(originX - axis.stepX(), originY, originZ - axis.stepZ())) {
            return Optional.empty();
        }

        // 3. Measure inner width scanning positive along the axis.
        int innerWidth = 0;
        while (innerWidth <= MAX_INNER_WIDTH) {
            int cx = originX + axis.stepX() * innerWidth;
            int cz = originZ + axis.stepZ() * innerWidth;
            if (!isInterior.test(cx, originY, cz)) {
                break;
            }
            if (!isFrame.test(cx, originY - 1, cz)) {
                return Optional.empty();
            }
            innerWidth++;
        }
        if (innerWidth < MIN_INNER_WIDTH || innerWidth > MAX_INNER_WIDTH) {
            return Optional.empty();
        }
        // Right boundary on bottom row must be a frame block.
        if (!isFrame.test(
                originX + axis.stepX() * innerWidth,
                originY,
                originZ + axis.stepZ() * innerWidth)) {
            return Optional.empty();
        }

        // 4. Measure inner height scanning upward row by row (leaving room for top frame bar < maxY).
        int innerHeight = 0;
        while (innerHeight < MAX_INNER_HEIGHT && originY + innerHeight < maxY - 1) {
            int y = originY + innerHeight;
            boolean allInterior = true;
            for (int w = 0; w < innerWidth; w++) {
                int cx = originX + axis.stepX() * w;
                int cz = originZ + axis.stepZ() * w;
                if (!isInterior.test(cx, y, cz)) {
                    allInterior = false;
                    break;
                }
            }
            if (!allInterior) {
                break;
            }
            // Verify left and right vertical frame pillars on this interior row (corners are optional).
            if (!isFrame.test(originX - axis.stepX(), y, originZ - axis.stepZ())
                    || !isFrame.test(
                            originX + axis.stepX() * innerWidth,
                            y,
                            originZ + axis.stepZ() * innerWidth)) {
                return Optional.empty();
            }
            innerHeight++;
        }

        if (innerHeight < MIN_INNER_HEIGHT || innerHeight > MAX_INNER_HEIGHT) {
            return Optional.empty();
        }

        // 5. Verify top horizontal frame bar spans the entire inner width.
        int topY = originY + innerHeight;
        if (topY >= maxY) {
            return Optional.empty();
        }
        for (int w = 0; w < innerWidth; w++) {
            int cx = originX + axis.stepX() * w;
            int cz = originZ + axis.stepZ() * w;
            if (!isFrame.test(cx, topY, cz)) {
                return Optional.empty();
            }
        }

        return Optional.of(new DetectedFrame(axis, originX, originY, originZ, innerWidth, innerHeight));
    }

    /**
     * Checks whether an already-lit portal frame still has all required border blocks intact and
     * all interior cells filled with portal blocks.
     */
    public static boolean isFrameStillIntact(
            DetectedFrame frame,
            CellPredicate isFrame,
            CellPredicate isPortal
    ) {
        if (frame == null || isFrame == null || isPortal == null) {
            return false;
        }
        for (IntPos edge : frame.requiredFrameEdgeCells()) {
            if (!isFrame.test(edge.x(), edge.y(), edge.z())) {
                return false;
            }
        }
        for (IntPos cell : frame.interiorCells()) {
            if (!isPortal.test(cell.x(), cell.y(), cell.z())) {
                return false;
            }
        }
        return true;
    }

    /**
     * Computes a safe Y coordinate for placing the arrival platform and return portal so the
     * player never drops into the void or suffocates inside solid rock.
     *
     * @param preferredY          preferred arrival Y (e.g. source Y)
     * @param worldMinY           target dimension min build height
     * @param worldMaxY           target dimension max build height (exclusive)
     * @param isSolidSupportAtY   returns true if {@code y - 1} is solid walkable ground
     * @param isHeadroomClearAtY  returns true if {@code y .. y + 3} is clear of solid obstructions
     * @return safe Y coordinate where the return portal's bottom interior row will sit
     */
    public static int calculateSafeLandingY(
            int preferredY,
            int worldMinY,
            int worldMaxY,
            IntPredicate isSolidSupportAtY,
            IntPredicate isHeadroomClearAtY
    ) {
        int minAllowed = Math.max(worldMinY + 8, SAFE_MIN_Y);
        int maxAllowed = Math.min(worldMaxY - 8, SAFE_MAX_Y);
        if (minAllowed > maxAllowed) {
            minAllowed = worldMinY + 4;
            maxAllowed = Math.max(minAllowed, worldMaxY - 6);
        }

        int clampedPref = clamp(preferredY, minAllowed, maxAllowed);

        if (isSolidSupportAtY != null && isHeadroomClearAtY != null) {
            int maxRadius = Math.max(clampedPref - minAllowed, maxAllowed - clampedPref);
            for (int dy = 0; dy <= maxRadius; dy++) {
                int upY = clampedPref + dy;
                if (upY <= maxAllowed && isSolidSupportAtY.test(upY) && isHeadroomClearAtY.test(upY)) {
                    return upY;
                }
                if (dy > 0) {
                    int downY = clampedPref - dy;
                    if (downY >= minAllowed && isSolidSupportAtY.test(downY) && isHeadroomClearAtY.test(downY)) {
                        return downY;
                    }
                }
            }
        }

        return clamp(DEFAULT_FALLBACK_Y, minAllowed, maxAllowed);
    }

    /**
     * Generates a complete deterministic build plan for a 5x5 solid cobble landing pad + 4x5
     * return portal centered around {@code (anchorX, anchorY, anchorZ)}.
     *
     * <p>The portal's bottom frame bar sits flush with the platform floor at {@code anchorY - 1},
     * the portal opening spans {@code anchorY .. anchorY + 2}, headroom around the pad is cleared
     * to air up to {@code anchorY + 3}, and the entity spawns standing safely on the solid pad
     * 1 block in front of the return portal.
     */
    public static SafeLandingPlan computeLandingPlan(int anchorX, int anchorY, int anchorZ, PortalAxis axis) {
        PortalAxis safeAxis = axis == null ? PortalAxis.X : axis;
        DetectedFrame returnPortal = new DetectedFrame(
                safeAxis,
                anchorX,
                anchorY,
                anchorZ,
                DEFAULT_RETURN_INNER_WIDTH,
                DEFAULT_RETURN_INNER_HEIGHT
        );

        int floorY = anchorY - 1;
        int minPadX = anchorX - PLATFORM_HALF_EXTENT;
        int maxPadX = anchorX + PLATFORM_HALF_EXTENT + (safeAxis == PortalAxis.X ? 1 : 0);
        int minPadZ = anchorZ - PLATFORM_HALF_EXTENT;
        int maxPadZ = anchorZ + PLATFORM_HALF_EXTENT + (safeAxis == PortalAxis.Z ? 1 : 0);

        List<IntPos> platformFloor = new ArrayList<>();
        for (int x = minPadX; x <= maxPadX; x++) {
            for (int z = minPadZ; z <= maxPadZ; z++) {
                platformFloor.add(new IntPos(x, floorY, z));
            }
        }

        List<IntPos> frameCells = new ArrayList<>(returnPortal.requiredFrameEdgeCells());
        frameCells.addAll(returnPortal.cornerCells());

        List<IntPos> interiorCells = returnPortal.interiorCells();

        List<IntPos> clearAir = new ArrayList<>();
        for (int y = anchorY; y <= anchorY + DEFAULT_RETURN_INNER_HEIGHT; y++) {
            for (int x = minPadX; x <= maxPadX; x++) {
                for (int z = minPadZ; z <= maxPadZ; z++) {
                    IntPos p = new IntPos(x, y, z);
                    if (!frameCells.contains(p) && !interiorCells.contains(p)) {
                        clearAir.add(p);
                    }
                }
            }
        }

        // Spawn 1 block in front of the portal opening, centered on the solid cobble platform.
        double spawnX = returnPortal.centerX() + safeAxis.normalX();
        double spawnY = anchorY;
        double spawnZ = returnPortal.centerZ() + safeAxis.normalZ();

        return new SafeLandingPlan(
                returnPortal,
                List.copyOf(platformFloor),
                List.copyOf(frameCells),
                List.copyOf(interiorCells),
                List.copyOf(clearAir),
                spawnX,
                spawnY,
                spawnZ
        );
    }

    private static int clamp(int value, int min, int max) {
        return Math.max(min, Math.min(max, value));
    }
}
