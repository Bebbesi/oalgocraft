package com.latexcraft.v2.flora;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.BlockTags;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.LeavesBlock;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Pure deterministic geometry math & zero-GC {@link BlockPos.MutableBlockPos} worldgen placement
 * helpers for the Latex Dimension Hero Tree generators ({@link GiantLatexSequoiaFeature},
 * {@link WeepingGooWillowFeature}, {@link CrimsonResinTreeFeature}).
 *
 * <p>Every canopy leaf, structural bough, buttress root, and hanging tendril is strictly bounded
 * to {@code max(|dx|, |dz|) <= MAX_SAFE_TREE_REACH (7)} blocks from the feature origin, uses
 * {@code LeavesBlock.PERSISTENT = false} with valid L1 {@code DISTANCE in [1, 6]} for natural
 * survival leaf decay, and reuses caller-owned {@link BlockPos.MutableBlockPos} cursors with zero
 * inner-loop heap allocations.
 */
public final class LatexFloraTreeMath {

    /** Golden-angle increment (~137.508 deg) for organic phyllotaxis canopy whorl spacing. */
    public static final double GOLDEN_ANGLE_RAD = 2.399963229728653;

    /**
     * Strict maximum horizontal Chebyshev reach (blocks from origin) allowed for ANY block placed
     * by our tree generators, guaranteeing zero {@code "Detected setBlock in a far chunk"} warnings.
     */
    public static final int MAX_SAFE_TREE_REACH = 7;

    /** Maximum vertical scan depth when grounding buttress roots onto steep slopes. */
    public static final int MAX_ROOT_GROUND_DEPTH = 12;

    /** Maximum non-decaying leaf distance (vanilla {@code LeavesBlock.DECAY_DISTANCE - 1 = 6}). */
    public static final int MAX_ALIVE_LEAF_DISTANCE = 6;

    private LatexFloraTreeMath() {}

    /** Pure immutable 3D integer offset for deterministic tree-geometry unit tests. */
    public record Offset3i(int dx, int dy, int dz) {}

    /**
     * Zero-allocation horizontal Chebyshev fence check ({@code |tx - ox| <= 7 && |tz - oz| <= 7}).
     */
    public static boolean isWithinSafeReach(int originX, int originZ, int targetX, int targetZ) {
        return Math.abs(targetX - originX) <= MAX_SAFE_TREE_REACH
                && Math.abs(targetZ - originZ) <= MAX_SAFE_TREE_REACH;
    }

    /**
     * Returns {@code true} iff {@code target} stays strictly within the safe horizontal worldgen
     * write fence ({@code |dx| <= 7 && |dz| <= 7}) around {@code origin}.
     */
    public static boolean isWithinSafeReach(BlockPos origin, BlockPos target) {
        return isWithinSafeReach(origin.getX(), origin.getZ(), target.getX(), target.getZ());
    }

    /**
     * Computes valid L1 Manhattan distance {@code [1, 6]} from a local trunk/bough log to a leaf
     * at relative offset {@code (dx, dy, dz)}, preventing instant decay on spawn while allowing
     * vanilla {@code LeavesBlock} natural decay once the logs are chopped.
     */
    public static int computeLeafDistance(int dx, int dy, int dz) {
        int manhattan = Math.abs(dx) + Math.abs(dy) + Math.abs(dz);
        return Math.max(1, Math.min(MAX_ALIVE_LEAF_DISTANCE, manhattan));
    }

    /**
     * Computes the horizontal core whorl radius for a giant sequoia canopy tier {@code tierIndex}
     * out of {@code totalTiers} ({@code 0 = lowest wide tier}, {@code totalTiers - 1 = upper spire}).
     * Capped at {@code <= 3} so every core-whorl leaf sits within L1 distance {@code <= 5} of the
     * 2×2 chrome-latex trunk (zero instant leaf decay!).
     */
    public static int computeSequoiaTierRadius(int tierIndex, int totalTiers) {
        if (totalTiers <= 1) {
            return 3;
        }
        double frac = Math.max(0.0, Math.min(1.0, (double) tierIndex / (totalTiers - 1)));
        return Math.max(2, Math.min(3, (int) Math.round(3.4 - frac * 1.4)));
    }

    /**
     * Computes the bough reach length for a giant sequoia canopy tier, bounded so that
     * {@code anchor(1) + boughLen + padRadius(2) <= MAX_SAFE_TREE_REACH (7)}.
     */
    public static int computeSequoiaBoughLength(int tierIndex, int totalTiers) {
        if (totalTiers <= 1) {
            return 3;
        }
        double frac = Math.max(0.0, Math.min(1.0, (double) tierIndex / (totalTiers - 1)));
        return Math.max(2, Math.min(4, (int) Math.round(4.0 - frac * 2.0)));
    }

    /**
     * Computes the worst-case horizontal reach (in blocks from origin) of a Giant Latex Sequoia
     * across all tiers, buttresses, and leaf cushions.
     */
    public static int computeMaxSequoiaHorizontalReach(int totalTiers) {
        int worst = 4; // buttress roots: anchor 2 + reach 2 = 4
        int tiers = Math.max(1, totalTiers);
        for (int t = 0; t < tiers; t++) {
            int boughLen = computeSequoiaBoughLength(t, tiers);
            int padR = 2;
            int coreR = computeSequoiaTierRadius(t, tiers);
            worst = Math.max(worst, Math.max(1 + coreR, 1 + boughLen + padR));
        }
        return worst;
    }

    /**
     * Computes the worst-case horizontal reach (in blocks from origin) of a Weeping Goo Willow
     * (max lean 1 + max bough 4 + tip leaf pad 2 = 7).
     */
    public static int computeMaxWillowHorizontalReach() {
        return 1 + 4 + 2;
    }

    /**
     * Computes the worst-case horizontal reach (in blocks from origin) of a Crimson Resin Tree
     * (max fork reach 3 + wide umbrella radius 3 = 6).
     */
    public static int computeMaxCrimsonHorizontalReach() {
        return 3 + 3;
    }

    /**
     * Computes the Y elevation for a canopy whorl tier on a sequoia of {@code trunkHeight}.
     */
    public static int computeSequoiaTierY(int tierIndex, int totalTiers, int trunkHeight) {
        int clampedH = Math.max(10, trunkHeight);
        int startY = Math.max(6, (int) Math.round(clampedH * 0.40));
        int topY = clampedH - 1;
        if (totalTiers <= 1) {
            return topY;
        }
        double frac = Math.max(0.0, Math.min(1.0, (double) tierIndex / (totalTiers - 1)));
        return startY + (int) Math.round(frac * (topY - startY));
    }

    /** Zero-allocation branch X component for angle {@code angleRad} and {@code length}. */
    public static int computeBranchDx(double angleRad, int length) {
        int clampedLen = Math.max(1, Math.min(MAX_SAFE_TREE_REACH - 2, length));
        return (int) Math.round(Math.cos(angleRad) * clampedLen);
    }

    /** Zero-allocation branch Z component for angle {@code angleRad} and {@code length}. */
    public static int computeBranchDz(double angleRad, int length) {
        int clampedLen = Math.max(1, Math.min(MAX_SAFE_TREE_REACH - 2, length));
        return (int) Math.round(Math.sin(angleRad) * clampedLen);
    }

    /**
     * Computes a bounded XZ branch offset vector for angle {@code angleRad} and {@code length}.
     */
    public static Offset3i computeBranchTip(double angleRad, int length, int riseY) {
        return new Offset3i(computeBranchDx(angleRad, length), riseY, computeBranchDz(angleRad, length));
    }

    /**
     * Computes the clamped vertical height of a buttress root ridge at radial step {@code step}
     * ({@code 1..maxReach}) descending outward from {@code peakHeight}.
     */
    public static int computeButtressHeight(int peakHeight, int step, int maxReach) {
        if (maxReach <= 0 || step <= 0) {
            return Math.max(1, peakHeight);
        }
        double t = Math.min(1.0, (double) step / (maxReach + 0.35));
        return Math.max(0, (int) Math.floor(peakHeight * (1.0 - t * 0.85)));
    }

    /**
     * Pure grounding solver for buttress root columns: given a vertical column profile
     * {@code solidAnchor[d]} ({@code d = 0} is directly below base, {@code d = 1} is 1 deeper, ...),
     * returns the exact number of downward root blocks needed to reach the first solid non-liquid
     * support, or {@code -1} if no solid ground exists within {@code maxDepth}.
     */
    public static int computeRootColumnExtension(boolean[] solidAnchorBelow, int maxDepth) {
        if (solidAnchorBelow == null || maxDepth <= 0) {
            return -1;
        }
        int limit = Math.min(solidAnchorBelow.length, maxDepth);
        for (int d = 0; d < limit; d++) {
            if (solidAnchorBelow[d]) {
                return d;
            }
        }
        return -1;
    }

    /**
     * Pure safe hanging-tendril drop solver: given {@code dryAirBelow[i]} for {@code i = 0..n-1}
     * downward from the leaf underside, returns the exact safe number of tendril blocks to place
     * without ever overwriting fluids or solid blocks (leaving 1 block clearance above floors/pools
     * whenever the drop is longer than 1 block).
     */
    public static int computeSafeTendrilDropLength(boolean[] dryAirBelow, int desiredLength) {
        if (dryAirBelow == null || desiredLength <= 0) {
            return 0;
        }
        int cap = clampTendrilLength(desiredLength, 8);
        int available = 0;
        int scan = Math.min(dryAirBelow.length, cap + 1);
        for (int i = 0; i < scan; i++) {
            if (!dryAirBelow[i]) {
                break;
            }
            available++;
        }
        boolean hitObstacleImmediatelyBelow = (available < dryAirBelow.length) && !dryAirBelow[available];
        return computeSafeTendrilDropLengthScalar(available, hitObstacleImmediatelyBelow, cap);
    }

    /** Zero-allocation scalar equivalent of {@link #computeSafeTendrilDropLength}. */
    public static int computeSafeTendrilDropLengthScalar(int availableDryAir, boolean hitObstacleBelow, int desiredLength) {
        if (availableDryAir <= 0 || desiredLength <= 0) {
            return 0;
        }
        int cap = clampTendrilLength(desiredLength, 8);
        if (availableDryAir > cap) {
            return cap;
        }
        if (hitObstacleBelow && availableDryAir > 1) {
            return availableDryAir - 1;
        }
        return Math.min(cap, availableDryAir);
    }

    /**
     * Clamps a hanging goo tendril curtain length to a safe {@code [1, maxLen]} range.
     */
    public static int clampTendrilLength(int rawLength, int maxLength) {
        int cap = Math.max(1, Math.min(8, maxLength));
        return Math.max(1, Math.min(cap, rawLength));
    }

    /**
     * Returns {@code true} if {@code state} is solid, non-liquid terrain suitable for anchoring a
     * tree trunk or buttress root column.
     */
    public static boolean isSolidRootAnchor(BlockState state) {
        if (state.isAir() || !state.getFluidState().isEmpty()) {
            return false;
        }
        return !isReplaceableForTree(state);
    }

    /**
     * Returns {@code true} if a block state may safely be replaced by tree logs, leaves, or
     * decorative tendrils (never replaces bedrock, solid stone structures, portal frames, etc.).
     */
    public static boolean isReplaceableForTree(BlockState state) {
        if (state.isAir() || state.canBeReplaced()) {
            return true;
        }
        if (state.is(BlockTags.LEAVES) || state.is(BlockTags.REPLACEABLE_BY_TREES)) {
            return true;
        }
        Block block = state.getBlock();
        return block instanceof LeavesBlock
                || block instanceof LatexPlantBlock
                || block instanceof RubberBushBlock
                || block instanceof HangingGooTendrilBlock
                || block instanceof ResinLotusBlock;
    }

    /**
     * Returns {@code true} if a block is dry air or replaceable non-liquid foliage space suitable
     * for leaves (never overwrites logs, liquids, or solid structures).
     */
    public static boolean isAirOrFoliageReplaceable(BlockState state) {
        if (state.isAir()) {
            return true;
        }
        if (!state.getFluidState().isEmpty()) {
            return false;
        }
        return state.canBeReplaced()
                || state.getBlock() instanceof LeavesBlock
                || state.getBlock() instanceof LatexPlantBlock
                || state.getBlock() instanceof HangingGooTendrilBlock;
    }

    /** Resolves a registered LatexCraft block state by path (e.g. {@code "dim_rubber_grass"}), or null. */
    public static BlockState resolveLatexBlock(String path) {
        return BuiltInRegistries.BLOCK.getOptional(Identifier.fromNamespaceAndPath("latexcraft", path))
                .map(Block::defaultBlockState)
                .orElse(null);
    }

    /**
     * Zero-allocation vertical scan using caller-owned {@code cursor} to find the first solid
     * non-liquid terrain anchor beneath {@code (x, startY, z)}. Returns depth {@code 0..maxDepth-1}
     * or {@code -1} if no solid ground exists within {@code maxDepth}.
     */
    public static int findSolidGroundDepth(
            WorldGenLevel level,
            BlockPos.MutableBlockPos cursor,
            int x,
            int startY,
            int z,
            int maxDepth
    ) {
        int limit = Math.max(1, Math.min(MAX_ROOT_GROUND_DEPTH, maxDepth));
        for (int depth = 0; depth < limit; depth++) {
            cursor.set(x, startY - depth, z);
            if (level.isOutsideBuildHeight(cursor)) {
                return -1;
            }
            if (isSolidRootAnchor(level.getBlockState(cursor))) {
                return depth;
            }
        }
        return -1;
    }

    /** Zero-allocation log placement guarded by strict {@code <= 7} horizontal chunk-border reach. */
    public static boolean placeLog(
            WorldGenLevel level,
            BlockPos.MutableBlockPos cursor,
            int originX,
            int originZ,
            int x,
            int y,
            int z,
            BlockState baseLog,
            Direction.Axis axis
    ) {
        if (!isWithinSafeReach(originX, originZ, x, z)) {
            return false;
        }
        cursor.set(x, y, z);
        if (level.isOutsideBuildHeight(cursor)) {
            return false;
        }
        if (!isReplaceableForTree(level.getBlockState(cursor))) {
            return false;
        }
        BlockState oriented = baseLog.trySetValue(RotatedPillarBlock.AXIS, axis);
        level.setBlock(cursor, oriented, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        return true;
    }

    /**
     * Zero-allocation non-persistent leaf placement guarded by strict {@code <= 7} horizontal reach.
     * Always enforces {@code LeavesBlock.PERSISTENT = false} and valid {@code DISTANCE in [1, 6]}
     * so leaves stay alive while logs stand and decay cleanly when chopped!
     */
    public static boolean placeLeaf(
            WorldGenLevel level,
            BlockPos.MutableBlockPos cursor,
            int originX,
            int originZ,
            int x,
            int y,
            int z,
            BlockState baseLeaves,
            int distance
    ) {
        if (!isWithinSafeReach(originX, originZ, x, z)) {
            return false;
        }
        cursor.set(x, y, z);
        if (level.isOutsideBuildHeight(cursor)) {
            return false;
        }
        if (!isAirOrFoliageReplaceable(level.getBlockState(cursor))) {
            return false;
        }
        int clampedDist = Math.max(1, Math.min(MAX_ALIVE_LEAF_DISTANCE, distance));
        BlockState state = baseLeaves
                .trySetValue(LeavesBlock.PERSISTENT, false)
                .trySetValue(LeavesBlock.DISTANCE, clampedDist);
        level.setBlock(cursor, state, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        return true;
    }

    /**
     * Zero-allocation buttress root grounding: fills downward strictly to verified solid terrain
     * using caller-owned {@code cursor}. Returns {@code false} without placing floating blocks if
     * no solid ground exists within {@code maxDepth}.
     */
    public static boolean groundRootColumn(
            WorldGenLevel level,
            BlockPos.MutableBlockPos cursor,
            int originX,
            int originZ,
            int x,
            int startY,
            int z,
            BlockState logState,
            int maxDepth
    ) {
        if (!isWithinSafeReach(originX, originZ, x, z)) {
            return false;
        }
        int depthNeeded = findSolidGroundDepth(level, cursor, x, startY, z, maxDepth);
        if (depthNeeded < 0) {
            return false;
        }
        BlockState vertical = logState.trySetValue(RotatedPillarBlock.AXIS, Direction.Axis.Y);
        for (int i = 0; i < depthNeeded; i++) {
            cursor.set(x, startY - i, z);
            if (level.isOutsideBuildHeight(cursor)) {
                break;
            }
            BlockState existing = level.getBlockState(cursor);
            if (isReplaceableForTree(existing) || !existing.getFluidState().isEmpty()) {
                level.setBlock(cursor, vertical, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
            }
        }
        return true;
    }

    /**
     * Zero-allocation cascading {@code hanging_goo_tendril} curtain builder using caller-owned
     * {@code cursor}. Verifies ceiling support, stops strictly before any solid or fluid block,
     * and leaves 1-block clearance above floors and liquid latex pools.
     */
    public static int drapeTendrilCurtain(
            WorldGenLevel level,
            BlockPos.MutableBlockPos cursor,
            int originX,
            int originZ,
            int x,
            int startY,
            int z,
            int desiredLength
    ) {
        if (desiredLength <= 0 || !isWithinSafeReach(originX, originZ, x, z)) {
            return 0;
        }
        cursor.set(x, startY + 1, z);
        if (level.isOutsideBuildHeight(cursor)
                || !LatexFloraSoils.canSupportHangingTendril(level.getBlockState(cursor), level, cursor)) {
            return 0;
        }

        int cap = clampTendrilLength(desiredLength, 8);
        int available = 0;
        boolean hitObstacle = false;
        for (int i = 0; i <= cap; i++) {
            cursor.set(x, startY - i, z);
            if (level.isOutsideBuildHeight(cursor)) {
                hitObstacle = true;
                break;
            }
            BlockState st = level.getBlockState(cursor);
            if (!st.isAir() || !st.getFluidState().isEmpty()) {
                hitObstacle = true;
                break;
            }
            available++;
        }

        int actual = computeSafeTendrilDropLengthScalar(available, hitObstacle, cap);
        if (actual <= 0) {
            return 0;
        }

        BlockState body = ModFloraV2.HANGING_GOO_TENDRIL.get().defaultBlockState()
                .trySetValue(HangingGooTendrilBlock.TIP, false);
        BlockState tip = ModFloraV2.HANGING_GOO_TENDRIL.get().defaultBlockState()
                .trySetValue(HangingGooTendrilBlock.TIP, true);

        for (int i = 0; i < actual; i++) {
            cursor.set(x, startY - i, z);
            level.setBlock(cursor, (i == actual - 1) ? tip : body,
                    Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        }
        return actual;
    }

    /**
     * Zero-allocation elliptical leaf cushion builder using caller-owned {@code cursor} and
     * {@code probe} (strictly fenced within {@link #MAX_SAFE_TREE_REACH} and enforcing valid L1
     * {@code DISTANCE in [1, 6]} + {@code PERSISTENT = false}).
     */
    public static void placeLeafCushion(
            WorldGenLevel level,
            RandomSource random,
            BlockPos.MutableBlockPos cursor,
            BlockPos.MutableBlockPos probe,
            int originX,
            int originZ,
            int centerX,
            int centerY,
            int centerZ,
            int radiusX,
            int radiusZ,
            int thickness,
            BlockState leavesState,
            float tendrilChance,
            int maxTendrilLength
    ) {
        int rx = Math.max(1, Math.min(3, radiusX));
        int rz = Math.max(1, Math.min(3, radiusZ));
        int th = Math.max(1, Math.min(3, thickness));

        for (int dy = 0; dy < th; dy++) {
            double layerScale = (dy == 0) ? 1.0 : (dy == th - 1 ? 0.68 : 0.86);
            double effRx = Math.max(1.0, rx * layerScale);
            double effRz = Math.max(1.0, rz * layerScale);
            int spanX = (int) Math.ceil(effRx);
            int spanZ = (int) Math.ceil(effRz);
            int py = centerY + dy;

            for (int dx = -spanX; dx <= spanX; dx++) {
                int px = centerX + dx;
                for (int dz = -spanZ; dz <= spanZ; dz++) {
                    double normDist = Math.hypot(dx / effRx, dz / effRz);
                    if (normDist > 1.06) {
                        continue;
                    }
                    if (normDist > 0.84 && random.nextFloat() < 0.30F) {
                        continue;
                    }
                    int pz = centerZ + dz;
                    int leafDist = computeLeafDistance(dx, dy, dz);
                    if (placeLeaf(level, cursor, originX, originZ, px, py, pz, leavesState, leafDist)) {
                        if (dy == 0 && tendrilChance > 0.0F && normDist >= 0.50
                                && random.nextFloat() < tendrilChance) {
                            int len = clampTendrilLength(1 + random.nextInt(Math.max(1, maxTendrilLength)), maxTendrilLength);
                            drapeTendrilCurtain(level, probe, originX, originZ, px, py - 1, pz, len);
                        }
                    }
                }
            }
        }
    }

    /** Picks horizontal axis along the dominant step component of a branch. */
    public static Direction.Axis dominantAxis(int dx, int dy, int dz) {
        int ax = Math.abs(dx);
        int ay = Math.abs(dy);
        int az = Math.abs(dz);
        if (ay >= ax && ay >= az) {
            return Direction.Axis.Y;
        }
        return (ax >= az) ? Direction.Axis.X : Direction.Axis.Z;
    }
}
