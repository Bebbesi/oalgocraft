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
 * <p>All canopy, bough, and buttress-root radii stay strictly within {@code <= 6} blocks of the
 * trunk origin so generation remains safely inside Minecraft's 3×3 chunk write region.
 */
public final class LatexFloraTreeMath {

    /** Golden-angle increment (~137.508 deg) for organic phyllotaxis canopy whorl spacing. */
    public static final double GOLDEN_ANGLE_RAD = 2.399963229728653;

    /** Maximum horizontal reach (blocks) from origin to stay safely within MC worldgen write margin. */
    public static final int MAX_SAFE_TREE_REACH = 7;

    private LatexFloraTreeMath() {}

    /** Pure immutable 3D integer offset for deterministic tree-geometry tests. */
    public record Offset3i(int dx, int dy, int dz) {}

    /**
     * Computes the horizontal radius for a giant sequoia canopy whorl tier {@code tierIndex}
     * out of {@code totalTiers} ({@code 0 = lowest wide tier}, {@code totalTiers - 1 = spire}).
     */
    public static int computeSequoiaTierRadius(int tierIndex, int totalTiers) {
        if (totalTiers <= 1) {
            return 3;
        }
        double frac = Math.max(0.0, Math.min(1.0, (double) tierIndex / (totalTiers - 1)));
        // Taper gracefully from radius 5 at base whorl down to 2 at upper crown
        return Math.max(2, Math.min(5, (int) Math.round(5.0 - frac * 3.0)));
    }

    /**
     * Computes the Y elevation for a canopy whorl tier on a sequoia of {@code trunkHeight}.
     */
    public static int computeSequoiaTierY(int tierIndex, int totalTiers, int trunkHeight) {
        int clampedH = Math.max(10, trunkHeight);
        int startY = Math.max(6, (int) Math.round(clampedH * 0.42));
        int topY = clampedH - 1;
        if (totalTiers <= 1) {
            return topY;
        }
        double frac = Math.max(0.0, Math.min(1.0, (double) tierIndex / (totalTiers - 1)));
        return startY + (int) Math.round(frac * (topY - startY));
    }

    /**
     * Computes a unit-scale direction vector on the XZ plane for branch {@code index} with golden-angle
     * phyllotaxis offset {@code phaseRad}, scaled to {@code length} blocks (clamped to safe reach).
     */
    public static Offset3i computeBranchTip(double angleRad, int length, int riseY) {
        int clampedLen = Math.max(1, Math.min(MAX_SAFE_TREE_REACH - 1, length));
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
     * Clamps a hanging goo tendril curtain length to a safe {@code [1, maxLen]} range.
     */
    public static int clampTendrilLength(int rawLength, int maxLength) {
        int cap = Math.max(1, Math.min(8, maxLength));
        return Math.max(1, Math.min(cap, rawLength));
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
     * Returns {@code true} if a block is air or replaceable non-liquid space suitable for foliage
     * or hanging tendrils (avoids overwriting existing logs or solid ground).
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

    /** Safely places a log block with the requested axis if in build height and replaceable. */
    public static boolean placeLog(WorldGenLevel level, BlockPos pos, BlockState baseLog, Direction.Axis axis) {
        if (level.isOutsideBuildHeight(pos)) {
            return false;
        }
        if (!isReplaceableForTree(level.getBlockState(pos))) {
            return false;
        }
        BlockState oriented = baseLog.trySetValue(RotatedPillarBlock.AXIS, axis);
        level.setBlock(pos, oriented, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        return true;
    }

    /** Safely places a non-persistent leaf block with computed distance if in build height and air/replaceable. */
    public static boolean placeLeaf(WorldGenLevel level, BlockPos pos, BlockState baseLeaves, int distance) {
        if (level.isOutsideBuildHeight(pos)) {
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
     * Anchors a vertical column of root logs straight down into terrain (up to {@code maxDepth}
     * blocks) so buttress roots never float over slopes or steep cliffs.
     */
    public static void groundRootColumn(WorldGenLevel level, BlockPos start, BlockState logState, int maxDepth) {
        BlockPos.MutableBlockPos cursor = start.mutable();
        for (int depth = 0; depth < maxDepth; depth++) {
            if (level.isOutsideBuildHeight(cursor)) {
                break;
            }
            BlockState existing = level.getBlockState(cursor);
            if (!isReplaceableForTree(existing) && existing.getFluidState().isEmpty()) {
                break;
            }
            level.setBlock(cursor, logState.trySetValue(RotatedPillarBlock.AXIS, Direction.Axis.Y),
                    Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
            cursor.move(Direction.DOWN);
        }
    }

    /**
     * Places a multi-block cascading {@code hanging_goo_tendril} curtain straight down from
     * {@code startPos} (which should be directly beneath a canopy leaf), terminating in a glowing
     * {@code tip=true} bulb strictly above solid ground or liquid.
     */
    public static int drapeTendrilCurtain(WorldGenLevel level, BlockPos startPos, int desiredLength) {
        if (desiredLength <= 0 || level.isOutsideBuildHeight(startPos)) {
            return 0;
        }
        BlockState body = ModFloraV2.HANGING_GOO_TENDRIL.get().defaultBlockState()
                .trySetValue(HangingGooTendrilBlock.TIP, false);
        BlockState tip = ModFloraV2.HANGING_GOO_TENDRIL.get().defaultBlockState()
                .trySetValue(HangingGooTendrilBlock.TIP, true);

        // Measure clear air downward so we leave at least 1 block breathing room above ground when long
        int available = 0;
        for (int i = 0; i < desiredLength; i++) {
            BlockPos p = startPos.below(i);
            if (level.isOutsideBuildHeight(p) || !level.getBlockState(p).isAir()) {
                break;
            }
            available++;
        }
        if (available == 0) {
            return 0;
        }
        int actual = available;
        // If we hit solid ground right below and length > 1, stop 1 block short for graceful clearance
        if (actual > 1 && !level.isOutsideBuildHeight(startPos.below(actual))
                && !level.getBlockState(startPos.below(actual)).isAir()) {
            actual = Math.max(1, actual - 1);
        }
        for (int i = 0; i < actual; i++) {
            BlockPos p = startPos.below(i);
            level.setBlock(p, (i == actual - 1) ? tip : body,
                    Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        }
        return actual;
    }

    /**
     * Draws a sculpted elliptical leaf cushion around {@code center} with organic scalloped edge
     * jitter and optional cascading {@code hanging_goo_tendril} draping on outer rim leaves.
     */
    public static void placeLeafCushion(
            WorldGenLevel level,
            RandomSource random,
            BlockPos center,
            int radiusX,
            int radiusZ,
            int thickness,
            BlockState leavesState,
            float tendrilChance,
            int maxTendrilLength
    ) {
        int rx = Math.max(1, Math.min(5, radiusX));
        int rz = Math.max(1, Math.min(5, radiusZ));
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
                    // Organic scalloped perimeter: solid core, jittered fringe
                    if (normDist > 1.06) {
                        continue;
                    }
                    if (normDist > 0.84 && random.nextFloat() < 0.32F) {
                        continue;
                    }
                    BlockPos leafPos = center.offset(dx, dy, dz);
                    int approxDist = Math.max(1, Math.min(6, (int) Math.ceil(Math.hypot(dx, dz)) + dy));
                    if (placeLeaf(level, leafPos, leavesState, approxDist)) {
                        // Drape tendrils from bottom layer outer canopy leaves
                        if (dy == 0 && tendrilChance > 0.0F && normDist >= 0.52
                                && random.nextFloat() < tendrilChance) {
                            int len = clampTendrilLength(1 + random.nextInt(Math.max(1, maxTendrilLength)), maxTendrilLength);
                            drapeTendrilCurtain(level, leafPos.below(), len);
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
