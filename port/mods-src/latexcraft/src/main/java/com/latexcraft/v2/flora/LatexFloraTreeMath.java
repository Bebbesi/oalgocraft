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
 * Pure deterministic geometry math & safe worldgen placement helpers for the Latex Dimension
 * Hero Tree generators ({@link GiantLatexSequoiaFeature}, {@link WeepingGooWillowFeature},
 * {@link CrimsonResinTreeFeature}).
 *
 * <p>Every canopy leaf, structural bough, buttress root, and hanging tendril is strictly bounded
 * to {@code max(|dx|, |dz|) <= MAX_SAFE_TREE_REACH (7)} blocks from the feature origin so worldgen
 * stays comfortably inside Minecraft's 3×3 chunk write-region with zero far-chunk warnings or
 * chunk-cascade lag.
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

    private LatexFloraTreeMath() {}

    /** Pure immutable 3D integer offset for deterministic tree-geometry tests. */
    public record Offset3i(int dx, int dy, int dz) {}

    /**
     * Returns {@code true} iff {@code target} stays strictly within the safe horizontal worldgen
     * write fence ({@code |dx| <= 7 && |dz| <= 7}) around {@code origin}.
     */
    public static boolean isWithinSafeReach(BlockPos origin, BlockPos target) {
        return Math.abs(target.getX() - origin.getX()) <= MAX_SAFE_TREE_REACH
                && Math.abs(target.getZ() - origin.getZ()) <= MAX_SAFE_TREE_REACH;
    }

    /**
     * Computes the horizontal core whorl radius for a giant sequoia canopy tier {@code tierIndex}
     * out of {@code totalTiers} ({@code 0 = lowest wide tier}, {@code totalTiers - 1 = upper spire}).
     * Stays within {@code [2, 4]} so bough tips + leaf pads remain strictly {@code <= 7} from origin.
     */
    public static int computeSequoiaTierRadius(int tierIndex, int totalTiers) {
        if (totalTiers <= 1) {
            return 3;
        }
        double frac = Math.max(0.0, Math.min(1.0, (double) tierIndex / (totalTiers - 1)));
        return Math.max(2, Math.min(4, (int) Math.round(4.0 - frac * 2.0)));
    }

    /**
     * Computes the bough reach length for a giant sequoia canopy tier, bounded so that
     * {@code anchor(1) + boughLen + padRadius(2) <= MAX_SAFE_TREE_REACH (7)}.
     */
    public static int computeSequoiaBoughLength(int tierIndex, int totalTiers) {
        int tierR = computeSequoiaTierRadius(tierIndex, totalTiers);
        return Math.max(2, Math.min(4, tierR));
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

    /**
     * Computes a bounded XZ branch offset vector for angle {@code angleRad} and {@code length}.
     */
    public static Offset3i computeBranchTip(double angleRad, int length, int riseY) {
        int clampedLen = Math.max(1, Math.min(MAX_SAFE_TREE_REACH - 2, length));
        int dx = (int) Math.round(Math.cos(angleRad) * clampedLen);
        int dz = (int) Math.round(Math.sin(angleRad) * clampedLen);
        return new Offset3i(dx, riseY, dz);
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
     * support, or {@code -1} if no solid ground exists within {@code maxDepth} (meaning the root
     * must NOT be placed so it can never float over an abyss or liquid pool).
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
        if (available == 0) {
            return 0;
        }
        if (available > cap) {
            return cap;
        }
        // Obstacle (floor/fluid/structure) exists immediately below available[available-1]: keep 1-block gap when >1
        boolean hitObstacleImmediatelyBelow = (available < dryAirBelow.length) && !dryAirBelow[available];
        if (hitObstacleImmediatelyBelow && available > 1) {
            return available - 1;
        }
        return Math.min(cap, available);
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
     * Scans straight down from {@code start} up to {@code maxDepth} blocks to find the first solid
     * non-liquid terrain anchor. Returns the number of blocks to fill ({@code 0..maxDepth-1}) or
     * {@code -1} if no solid ground exists within {@code maxDepth}.
     */
    public static int findSolidGroundDepth(WorldGenLevel level, BlockPos start, int maxDepth) {
        int limit = Math.max(1, Math.min(MAX_ROOT_GROUND_DEPTH, maxDepth));
        BlockPos.MutableBlockPos cursor = start.mutable();
        for (int depth = 0; depth < limit; depth++) {
            if (level.isOutsideBuildHeight(cursor)) {
                return -1;
            }
            BlockState st = level.getBlockState(cursor);
            if (isSolidRootAnchor(st)) {
                return depth;
            }
            cursor.move(Direction.DOWN);
        }
        return -1;
    }

    /** Safely places a log block with the requested axis if within safe chunk reach and replaceable. */
    public static boolean placeLog(WorldGenLevel level, BlockPos origin, BlockPos pos, BlockState baseLog, Direction.Axis axis) {
        if (!isWithinSafeReach(origin, pos) || level.isOutsideBuildHeight(pos)) {
            return false;
        }
        if (!isReplaceableForTree(level.getBlockState(pos))) {
            return false;
        }
        BlockState oriented = baseLog.trySetValue(RotatedPillarBlock.AXIS, axis);
        level.setBlock(pos, oriented, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        return true;
    }

    /** Safely places a non-persistent leaf block if within safe chunk reach and air/replaceable. */
    public static boolean placeLeaf(WorldGenLevel level, BlockPos origin, BlockPos pos, BlockState baseLeaves, int distance) {
        if (!isWithinSafeReach(origin, pos) || level.isOutsideBuildHeight(pos)) {
            return false;
        }
        if (!isAirOrFoliageReplaceable(level.getBlockState(pos))) {
            return false;
        }
        int clampedDist = Math.max(1, Math.min(7, distance));
        BlockState state = baseLeaves
                .trySetValue(LeavesBlock.PERSISTENT, false)
                .trySetValue(LeavesBlock.DISTANCE, clampedDist);
        level.setBlock(pos, state, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        return true;
    }

    /**
     * Anchors a vertical column of root logs straight down into verified solid terrain (up to
     * {@code maxDepth} blocks). Returns {@code true} iff solid ground was reached and anchored;
     * never places hanging logs over an unanchored abyss!
     */
    public static boolean groundRootColumn(WorldGenLevel level, BlockPos origin, BlockPos start, BlockState logState, int maxDepth) {
        if (!isWithinSafeReach(origin, start)) {
            return false;
        }
        int depthNeeded = findSolidGroundDepth(level, start, maxDepth);
        if (depthNeeded < 0) {
            return false;
        }
        BlockPos.MutableBlockPos cursor = start.mutable();
        BlockState vertical = logState.trySetValue(RotatedPillarBlock.AXIS, Direction.Axis.Y);
        for (int i = 0; i < depthNeeded; i++) {
            if (level.isOutsideBuildHeight(cursor)) {
                break;
            }
            BlockState existing = level.getBlockState(cursor);
            if (isReplaceableForTree(existing) || !existing.getFluidState().isEmpty()) {
                level.setBlock(cursor, vertical, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
            }
            cursor.move(Direction.DOWN);
        }
        return true;
    }

    /**
     * Places a multi-block cascading {@code hanging_goo_tendril} curtain straight down from
     * {@code startPos} (strictly beneath a valid leaf/cap support and strictly within
     * {@link #MAX_SAFE_TREE_REACH}), terminating in a glowing {@code tip=true} bulb strictly above
     * any solid ground, structure, or liquid pool.
     */
    public static int drapeTendrilCurtain(WorldGenLevel level, BlockPos origin, BlockPos startPos, int desiredLength) {
        if (desiredLength <= 0 || !isWithinSafeReach(origin, startPos) || level.isOutsideBuildHeight(startPos)) {
            return 0;
        }
        BlockPos abovePos = startPos.above();
        if (level.isOutsideBuildHeight(abovePos)
                || !LatexFloraSoils.canSupportHangingTendril(level.getBlockState(abovePos), level, abovePos)) {
            return 0;
        }

        int cap = clampTendrilLength(desiredLength, 8);
        boolean[] dryAir = new boolean[cap + 1];
        for (int i = 0; i < dryAir.length; i++) {
            BlockPos p = startPos.below(i);
            if (level.isOutsideBuildHeight(p)) {
                dryAir[i] = false;
                break;
            }
            BlockState st = level.getBlockState(p);
            dryAir[i] = st.isAir() && st.getFluidState().isEmpty();
            if (!dryAir[i]) {
                break;
            }
        }

        int actual = computeSafeTendrilDropLength(dryAir, cap);
        if (actual <= 0) {
            return 0;
        }

        BlockState body = ModFloraV2.HANGING_GOO_TENDRIL.get().defaultBlockState()
                .trySetValue(HangingGooTendrilBlock.TIP, false);
        BlockState tip = ModFloraV2.HANGING_GOO_TENDRIL.get().defaultBlockState()
                .trySetValue(HangingGooTendrilBlock.TIP, true);

        for (int i = 0; i < actual; i++) {
            BlockPos p = startPos.below(i);
            level.setBlock(p, (i == actual - 1) ? tip : body,
                    Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        }
        return actual;
    }

    /**
     * Draws a sculpted elliptical leaf cushion around {@code center} (strictly fenced within
     * {@link #MAX_SAFE_TREE_REACH} of {@code origin}) with organic scalloped edge jitter and
     * cascading {@code hanging_goo_tendril} draping on outer rim leaves.
     */
    public static void placeLeafCushion(
            WorldGenLevel level,
            RandomSource random,
            BlockPos origin,
            BlockPos center,
            int radiusX,
            int radiusZ,
            int thickness,
            BlockState leavesState,
            float tendrilChance,
            int maxTendrilLength
    ) {
        int rx = Math.max(1, Math.min(4, radiusX));
        int rz = Math.max(1, Math.min(4, radiusZ));
        int th = Math.max(1, Math.min(3, thickness));

        for (int dy = 0; dy < th; dy++) {
            double layerScale = (dy == 0) ? 1.0 : (dy == th - 1 ? 0.68 : 0.86);
            double effRx = Math.max(1.0, rx * layerScale);
            double effRz = Math.max(1.0, rz * layerScale);
            int spanX = (int) Math.ceil(effRx);
            int spanZ = (int) Math.ceil(effRz);

            for (int dx = -spanX; dx <= spanX; dx++) {
                for (int dz = -spanZ; dz <= spanZ; dz++) {
                    double normDist = Math.hypot(dx / effRx, dz / effRz);
                    if (normDist > 1.06) {
                        continue;
                    }
                    if (normDist > 0.84 && random.nextFloat() < 0.30F) {
                        continue;
                    }
                    BlockPos leafPos = center.offset(dx, dy, dz);
                    int approxDist = Math.max(1, Math.min(6, (int) Math.ceil(Math.hypot(dx, dz)) + dy));
                    if (placeLeaf(level, origin, leafPos, leavesState, approxDist)) {
                        if (dy == 0 && tendrilChance > 0.0F && normDist >= 0.50
                                && random.nextFloat() < tendrilChance) {
                            int len = clampTendrilLength(1 + random.nextInt(Math.max(1, maxTendrilLength)), maxTendrilLength);
                            drapeTendrilCurtain(level, origin, leafPos.below(), len);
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
