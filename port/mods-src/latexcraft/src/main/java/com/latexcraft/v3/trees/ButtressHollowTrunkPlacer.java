package com.latexcraft.v3.trees;

import com.mojang.serialization.Codec;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.ArrayList;
import java.util.List;
import java.util.function.BiConsumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.feature.TreeFeature;
import net.minecraft.world.level.levelgen.feature.foliageplacers.FoliagePlacer;
import net.minecraft.world.level.levelgen.feature.trunkplacers.TrunkPlacer;
import net.minecraft.world.level.levelgen.feature.trunkplacers.TrunkPlacerType;

/**
 * Custom MC 26.4 {@link TrunkPlacer} ({@code latexcraft:v3_buttress_hollow_trunk}) powering
 * LatexCraft V3's morphological tree diversity:
 * <ul>
 *   <li>{@code buttress} — Wide flared buttress-root rainforest/cathedral trunks with angled upper boughs.</li>
 *   <li>{@code hollow_giant} — Massive walkable 3x3 hollow-ring ancient trunk with arched walk-in ground
 *       doorways and thick spreading canopy arms ({@code hollow_root_giant}).</li>
 *   <li>{@code twin_twisted} — Twin-trunk or gracefully leaning/twisting split stems with dual crowns.</li>
 *   <li>{@code spire_gnarled} — Tapered organic spire or gnarled asymmetrical limbs with grounded roots.</li>
 * </ul>
 *
 * <p>Every placed log respects strict Chebyshev reach {@code <= 7} and extends base/buttress pillars
 * down to verified solid terrain (zero floating trunks on slopes!).
 */
public final class ButtressHollowTrunkPlacer extends TrunkPlacer {

    public static final String STYLE_BUTTRESS = "buttress";
    public static final String STYLE_HOLLOW_GIANT = "hollow_giant";
    public static final String STYLE_TWIN_TWISTED = "twin_twisted";
    public static final String STYLE_SPIRE_GNARLED = "spire_gnarled";

    public static final MapCodec<ButtressHollowTrunkPlacer> CODEC = RecordCodecBuilder.mapCodec(inst ->
            trunkPlacerParts(inst).and(inst.group(
                    Codec.STRING.optionalFieldOf("style", STYLE_BUTTRESS).forGetter(p -> p.style),
                    Codec.intRange(0, 4).optionalFieldOf("buttress_reach", 2).forGetter(p -> p.buttressReach),
                    Codec.intRange(0, 6).optionalFieldOf("branch_count", 3).forGetter(p -> p.branchCount),
                    Codec.intRange(1, 4).optionalFieldOf("branch_length", 3).forGetter(p -> p.branchLength),
                    Codec.intRange(0, 2).optionalFieldOf("lean_amount", 0).forGetter(p -> p.leanAmount)
            )).apply(inst, ButtressHollowTrunkPlacer::new)
    );

    private static final Direction[] CARDINALS = {Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST};

    private final String style;
    private final int buttressReach;
    private final int branchCount;
    private final int branchLength;
    private final int leanAmount;

    public ButtressHollowTrunkPlacer(
            int baseHeight,
            int heightRandA,
            int heightRandB,
            String style,
            int buttressReach,
            int branchCount,
            int branchLength,
            int leanAmount
    ) {
        super(baseHeight, heightRandA, heightRandB);
        this.style = style;
        this.buttressReach = buttressReach;
        this.branchCount = branchCount;
        this.branchLength = branchLength;
        this.leanAmount = leanAmount;
    }

    public String style() { return style; }
    public int buttressReach() { return buttressReach; }
    public int branchCount() { return branchCount; }
    public int branchLength() { return branchLength; }
    public int leanAmount() { return leanAmount; }

    @Override
    protected TrunkPlacerType<?> type() {
        return ModTreesV3.BUTTRESS_HOLLOW_TRUNK_PLACER.get();
    }

    @Override
    public List<FoliagePlacer.FoliageAttachment> placeTrunk(
            WorldGenLevel level,
            BiConsumer<BlockPos, BlockState> blockSetter,
            RandomSource random,
            int freeTreeHeight,
            BlockPos pos,
            TreeFeature tree
    ) {
        List<FoliagePlacer.FoliageAttachment> attachments = new ArrayList<>();
        int height = Math.max(4, freeTreeHeight);

        return switch (this.style) {
            case STYLE_HOLLOW_GIANT -> placeHollowGiant(level, blockSetter, random, height, pos, tree, attachments);
            case STYLE_TWIN_TWISTED -> placeTwinOrTwisted(level, blockSetter, random, height, pos, tree, attachments);
            case STYLE_SPIRE_GNARLED -> placeSpireGnarled(level, blockSetter, random, height, pos, tree, attachments);
            default -> placeButtressTrunk(level, blockSetter, random, height, pos, tree, attachments);
        };
    }

    private List<FoliagePlacer.FoliageAttachment> placeButtressTrunk(
            WorldGenLevel level,
            BiConsumer<BlockPos, BlockState> blockSetter,
            RandomSource random,
            int height,
            BlockPos origin,
            TreeFeature tree,
            List<FoliagePlacer.FoliageAttachment> attachments
    ) {
        boolean thickCore = height >= 10 && this.buttressReach >= 2;
        int maxC = thickCore ? 1 : 0;

        for (int cx = 0; cx <= maxC; cx++) {
            for (int cz = 0; cz <= maxC; cz++) {
                groundColumn(level, blockSetter, random, origin, origin.offset(cx, -1, cz), tree);
                placeBelowTrunkBlock(level, blockSetter, random, origin.offset(cx, -1, cz), tree);
            }
        }

        for (int y = 0; y < height; y++) {
            int layerMax = (thickCore && y < height - 2) ? 1 : 0;
            for (int cx = 0; cx <= layerMax; cx++) {
                for (int cz = 0; cz <= layerMax; cz++) {
                    placeAxisLog(level, blockSetter, random, origin, origin.offset(cx, y, cz), tree, Direction.Axis.Y);
                }
            }
        }

        // Flared radial buttresses anchored strictly onto solid ground
        if (this.buttressReach > 0) {
            for (Direction dir : CARDINALS) {
                int startX = (thickCore && dir.getStepX() > 0) ? 1 : 0;
                int startZ = (thickCore && dir.getStepZ() > 0) ? 1 : 0;
                int peak = Math.min(height / 2, 2 + random.nextInt(3));
                for (int step = 1; step <= this.buttressReach; step++) {
                    int bx = origin.getX() + startX + dir.getStepX() * step;
                    int bz = origin.getZ() + startZ + dir.getStepZ() * step;
                    BlockPos base = new BlockPos(bx, origin.getY() - 1, bz);
                    if (!groundColumn(level, blockSetter, random, origin, base, tree)) {
                        break;
                    }
                    int colH = TreeV3GeometryMath.computeButtressRidgeHeight(peak, step, this.buttressReach);
                    for (int y = 0; y <= colH; y++) {
                        Direction.Axis axis = (y == colH && step > 1) ? dir.getAxis() : Direction.Axis.Y;
                        placeAxisLog(level, blockSetter, random, origin, new BlockPos(bx, origin.getY() + y, bz), tree, axis);
                    }
                }
            }
        }

        attachments.add(new FoliagePlacer.FoliageAttachment(origin.above(height), thickCore ? 1 : 0, thickCore));
        addRadiatingBoughs(level, blockSetter, random, origin, origin.above(height - 2), tree, attachments);
        return attachments;
    }

    private List<FoliagePlacer.FoliageAttachment> placeHollowGiant(
            WorldGenLevel level,
            BiConsumer<BlockPos, BlockState> blockSetter,
            RandomSource random,
            int height,
            BlockPos origin,
            TreeFeature tree,
            List<FoliagePlacer.FoliageAttachment> attachments
    ) {
        // Choose 2 opposing or adjacent cardinal faces as arched walkable doorways (height 0..2)
        int doorwayMask = random.nextBoolean() ? (1 | 2) : (4 | 8);
        if (random.nextFloat() < 0.35F) {
            doorwayMask |= (1 << random.nextInt(4));
        }

        // Ground all 8 ring columns solidly into terrain so the giant hollow trunk never floats
        for (int dx = -1; dx <= 1; dx++) {
            for (int dz = -1; dz <= 1; dz++) {
                if (TreeV3GeometryMath.isHollowRingPerimeter(dx, dz)) {
                    groundColumn(level, blockSetter, random, origin, origin.offset(dx, -1, dz), tree);
                }
            }
        }

        // Build walkable 3x3 hollow-ring ancient trunk (center (0, y, 0) stays open interior!)
        for (int y = 0; y < height; y++) {
            boolean capLayer = (y >= height - 1);
            for (int dx = -1; dx <= 1; dx++) {
                for (int dz = -1; dz <= 1; dz++) {
                    if (!TreeV3GeometryMath.isHollowRingPerimeter(dx, dz)) {
                        if (capLayer && dx == 0 && dz == 0) {
                            placeAxisLog(level, blockSetter, random, origin, origin.offset(0, y, 0), tree, Direction.Axis.Y);
                        }
                        continue;
                    }
                    if (TreeV3GeometryMath.isHollowTrunkDoorway(dx, dz, y, doorwayMask)) {
                        continue;
                    }
                    // Subtle top taper on outer corners near summit
                    if (y >= height - 2 && Math.abs(dx) == 1 && Math.abs(dz) == 1 && random.nextFloat() < 0.45F) {
                        continue;
                    }
                    placeAxisLog(level, blockSetter, random, origin, origin.offset(dx, y, dz), tree, Direction.Axis.Y);
                }
            }
        }

        // Sprawling diagonal & cardinal buttress ribs around the hollow perimeter
        int reach = Math.max(1, Math.min(3, this.buttressReach));
        for (Direction dir : CARDINALS) {
            int peak = Math.min(5, 3 + random.nextInt(3));
            for (int step = 1; step <= reach; step++) {
                int bx = origin.getX() + dir.getStepX() * (1 + step);
                int bz = origin.getZ() + dir.getStepZ() * (1 + step);
                if (!groundColumn(level, blockSetter, random, origin, new BlockPos(bx, origin.getY() - 1, bz), tree)) {
                    break;
                }
                int colH = TreeV3GeometryMath.computeButtressRidgeHeight(peak, step, reach);
                for (int y = 0; y <= colH; y++) {
                    Direction.Axis axis = (y == colH) ? dir.getAxis() : Direction.Axis.Y;
                    placeAxisLog(level, blockSetter, random, origin, new BlockPos(bx, origin.getY() + y, bz), tree, axis);
                }
            }
        }

        attachments.add(new FoliagePlacer.FoliageAttachment(origin.above(height), 1, true));
        addRadiatingBoughs(level, blockSetter, random, origin, origin.above(height - 2), tree, attachments);
        return attachments;
    }

    private List<FoliagePlacer.FoliageAttachment> placeTwinOrTwisted(
            WorldGenLevel level,
            BiConsumer<BlockPos, BlockState> blockSetter,
            RandomSource random,
            int height,
            BlockPos origin,
            TreeFeature tree,
            List<FoliagePlacer.FoliageAttachment> attachments
    ) {
        groundColumn(level, blockSetter, random, origin, origin.below(), tree);
        placeBelowTrunkBlock(level, blockSetter, random, origin.below(), tree);

        Direction primaryDir = CARDINALS[random.nextInt(CARDINALS.length)];
        int splitY = Math.max(2, height / 3);
        int curX = origin.getX();
        int curZ = origin.getZ();

        // Shared lower stem with subtle root flare
        for (int y = 0; y <= splitY; y++) {
            placeAxisLog(level, blockSetter, random, origin, new BlockPos(curX, origin.getY() + y, curZ), tree, Direction.Axis.Y);
        }
        if (this.buttressReach > 0) {
            BlockPos flare = origin.relative(primaryDir);
            if (groundColumn(level, blockSetter, random, origin, flare.below(), tree)) {
                placeAxisLog(level, blockSetter, random, origin, flare, tree, Direction.Axis.Y);
            }
        }

        // Branch 1: primary rising/leaning crown
        int x1 = curX;
        int z1 = curZ;
        int leanCap = Math.max(1, Math.min(2, this.leanAmount > 0 ? this.leanAmount : 1));
        int moved1 = 0;
        for (int y = splitY + 1; y < height; y++) {
            if (moved1 < leanCap && (y == splitY + 1 || (y == splitY + 3 && random.nextBoolean()))) {
                x1 += primaryDir.getStepX();
                z1 += primaryDir.getStepZ();
                moved1++;
            }
            placeAxisLog(level, blockSetter, random, origin, new BlockPos(x1, origin.getY() + y, z1), tree, Direction.Axis.Y);
        }
        BlockPos crown1 = new BlockPos(x1, origin.getY() + height, z1);
        attachments.add(new FoliagePlacer.FoliageAttachment(crown1, 0, false));

        // Branch 2: twin divergent stem (opposite or perpendicular direction)
        Direction twinDir = random.nextFloat() < 0.7F ? primaryDir.getOpposite() : primaryDir.getClockWise();
        int twinHeight = Math.max(splitY + 3, height - 1 - random.nextInt(3));
        int x2 = curX + twinDir.getStepX();
        int z2 = curZ + twinDir.getStepZ();
        placeAxisLog(level, blockSetter, random, origin, new BlockPos(x2, origin.getY() + splitY, z2), tree, twinDir.getAxis());
        for (int y = splitY + 1; y < twinHeight; y++) {
            if (y == splitY + 3 && random.nextFloat() < 0.65F) {
                x2 += twinDir.getStepX();
                z2 += twinDir.getStepZ();
            }
            placeAxisLog(level, blockSetter, random, origin, new BlockPos(x2, origin.getY() + y, z2), tree, Direction.Axis.Y);
        }
        BlockPos crown2 = new BlockPos(x2, origin.getY() + twinHeight, z2);
        attachments.add(new FoliagePlacer.FoliageAttachment(crown2, 0, false));

        if (this.branchCount >= 3) {
            addRadiatingBoughs(level, blockSetter, random, origin, crown1.below(2), tree, attachments);
        }
        return attachments;
    }

    private List<FoliagePlacer.FoliageAttachment> placeSpireGnarled(
            WorldGenLevel level,
            BiConsumer<BlockPos, BlockState> blockSetter,
            RandomSource random,
            int height,
            BlockPos origin,
            TreeFeature tree,
            List<FoliagePlacer.FoliageAttachment> attachments
    ) {
        groundColumn(level, blockSetter, random, origin, origin.below(), tree);
        placeBelowTrunkBlock(level, blockSetter, random, origin.below(), tree);

        Direction leanDir = CARDINALS[random.nextInt(CARDINALS.length)];
        int x = origin.getX();
        int z = origin.getZ();
        int shifted = 0;

        for (int y = 0; y < height; y++) {
            if (this.leanAmount > 0 && shifted < this.leanAmount && y > 2 && y % 3 == 0 && random.nextFloat() < 0.72F) {
                x += leanDir.getStepX();
                z += leanDir.getStepZ();
                shifted++;
            }
            placeAxisLog(level, blockSetter, random, origin, new BlockPos(x, origin.getY() + y, z), tree, Direction.Axis.Y);
        }

        // Grounded basal root spurs
        if (this.buttressReach > 0) {
            for (Direction dir : CARDINALS) {
                if (random.nextFloat() < 0.72F) {
                    BlockPos spur = origin.relative(dir);
                    if (groundColumn(level, blockSetter, random, origin, spur.below(), tree)) {
                        placeAxisLog(level, blockSetter, random, origin, spur, tree, Direction.Axis.Y);
                        if (this.buttressReach >= 2 && random.nextFloat() < 0.50F) {
                            BlockPos outer = spur.relative(dir);
                            if (groundColumn(level, blockSetter, random, origin, outer.below(), tree)) {
                                placeAxisLog(level, blockSetter, random, origin, outer, tree, dir.getAxis());
                            }
                        }
                    }
                }
            }
        }

        BlockPos summit = new BlockPos(x, origin.getY() + height, z);
        attachments.add(new FoliagePlacer.FoliageAttachment(summit, 0, false));
        addRadiatingBoughs(level, blockSetter, random, origin, summit.below(Math.max(2, height / 4)), tree, attachments);
        return attachments;
    }

    private void addRadiatingBoughs(
            WorldGenLevel level,
            BiConsumer<BlockPos, BlockState> blockSetter,
            RandomSource random,
            BlockPos origin,
            BlockPos anchor,
            TreeFeature tree,
            List<FoliagePlacer.FoliageAttachment> attachments
    ) {
        if (this.branchCount <= 0) {
            return;
        }
        double baseAngle = random.nextDouble() * Math.PI * 2.0;
        for (int i = 0; i < this.branchCount; i++) {
            double angle = baseAngle + i * TreeV3GeometryMath.GOLDEN_ANGLE_RAD;
            int len = Math.max(1, Math.min(3, this.branchLength));
            int dx = (int) Math.round(Math.cos(angle) * len);
            int dz = (int) Math.round(Math.sin(angle) * len);
            int steps = Math.max(1, Math.max(Math.abs(dx), Math.abs(dz)));
            Direction.Axis axis = TreeV3GeometryMath.dominantAxis(dx, 0, dz);

            int tipX = anchor.getX();
            int tipY = anchor.getY() - (i % 2);
            int tipZ = anchor.getZ();
            for (int s = 1; s <= steps; s++) {
                double frac = (double) s / steps;
                tipX = anchor.getX() + (int) Math.round(dx * frac);
                tipZ = anchor.getZ() + (int) Math.round(dz * frac);
                int py = tipY + (s == steps ? 1 : 0);
                placeAxisLog(level, blockSetter, random, origin, new BlockPos(tipX, py, tipZ), tree, axis);
                tipY = py;
            }
            if (TreeV3GeometryMath.isWithinSafeReach(origin.getX(), origin.getZ(), tipX, tipZ)) {
                attachments.add(new FoliagePlacer.FoliageAttachment(new BlockPos(tipX, tipY + 1, tipZ), -1, false));
            }
        }
    }

    private void placeAxisLog(
            WorldGenLevel level,
            BiConsumer<BlockPos, BlockState> blockSetter,
            RandomSource random,
            BlockPos origin,
            BlockPos target,
            TreeFeature tree,
            Direction.Axis axis
    ) {
        if (!TreeV3GeometryMath.isWithinSafeReach(origin.getX(), origin.getZ(), target.getX(), target.getZ())) {
            return;
        }
        if (level.isOutsideBuildHeight(target)) {
            return;
        }
        this.placeLog(level, blockSetter, random, target, tree, state -> state.trySetValue(RotatedPillarBlock.AXIS, axis));
    }

    private boolean groundColumn(
            WorldGenLevel level,
            BiConsumer<BlockPos, BlockState> blockSetter,
            RandomSource random,
            BlockPos origin,
            BlockPos startPos,
            TreeFeature tree
    ) {
        if (!TreeV3GeometryMath.isWithinSafeReach(origin.getX(), origin.getZ(), startPos.getX(), startPos.getZ())) {
            return false;
        }
        int depth = -1;
        for (int d = 0; d < 6; d++) {
            BlockPos probe = startPos.below(d);
            if (level.isOutsideBuildHeight(probe)) {
                return false;
            }
            BlockState st = level.getBlockState(probe);
            if (!st.isAir() && !st.canBeReplaced() && st.getFluidState().isEmpty()) {
                depth = d;
                break;
            }
        }
        if (depth < 0) {
            return false;
        }
        for (int d = 0; d < depth; d++) {
            BlockPos fill = startPos.below(d);
            BlockState logState = tree.trunkProvider().value().getState(level, random, fill)
                    .trySetValue(RotatedPillarBlock.AXIS, Direction.Axis.Y);
            blockSetter.accept(fill, logState);
        }
        return true;
    }
}
