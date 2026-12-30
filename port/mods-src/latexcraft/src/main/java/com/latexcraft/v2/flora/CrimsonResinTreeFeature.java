package com.latexcraft.v2.flora;

import com.mojang.serialization.Codec;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.levelgen.feature.Feature;

/**
 * Hero MC 26.4 procedural worldgen feature for the sculptural **Crimson Resin Tree**
 * ({@code latexcraft:crimson_resin_tree}):
 * <ul>
 *   <li>Flared {@code crimson_resin_log} root spurs strictly anchored into crimson/obsidian terrain
 *       (zero hovering roots over cavern ledges).</li>
 *   <li>Sinuous trunk splitting into 2–4 diverging ascending forks (reach 2–3 + umbrella r=3 ->
 *       strictly {@code <= 6} blocks from origin) crowned by wide, glowing layered umbrella
 *       canopies of {@code crimson_resin_leaves}.</li>
 *   <li>Hanging {@code hanging_goo_tendril} fringes and occasional {@code rose_crystal_spire}
 *       outcrops nestled at the root collar.</li>
 * </ul>
 */
public record CrimsonResinTreeFeature(
        int minHeight,
        int maxHeight,
        int forkCount,
        float tendrilChance
) implements Feature {

    public static final MapCodec<CrimsonResinTreeFeature> CODEC = RecordCodecBuilder.mapCodec(inst -> inst.group(
            Codec.intRange(6, 18).optionalFieldOf("min_height", 8).forGetter(CrimsonResinTreeFeature::minHeight),
            Codec.intRange(7, 22).optionalFieldOf("max_height", 13).forGetter(CrimsonResinTreeFeature::maxHeight),
            Codec.intRange(2, 5).optionalFieldOf("fork_count", 3).forGetter(CrimsonResinTreeFeature::forkCount),
            Codec.floatRange(0.0F, 1.0F).optionalFieldOf("tendril_chance", 0.28F).forGetter(CrimsonResinTreeFeature::tendrilChance)
    ).apply(inst, CrimsonResinTreeFeature::new));

    @Override
    public MapCodec<? extends Feature> codec() {
        return CODEC;
    }

    @Override
    public boolean place(WorldGenLevel level, ChunkGenerator generator, RandomSource random, BlockPos origin) {
        if (!LatexFloraSoils.isValidPlantingSoil(level.getBlockState(origin.below()))) {
            return false;
        }
        int lo = Math.min(minHeight, maxHeight);
        int hi = Math.max(minHeight, maxHeight);
        int height = lo + random.nextInt(Math.max(1, hi - lo + 1));

        if (level.isOutsideBuildHeight(origin.above(height + 4))) {
            return false;
        }
        if (LatexFloraTreeMath.findSolidGroundDepth(level, origin.below(), 4) < 0) {
            return false;
        }
        for (int y = 1; y <= Math.min(height, 7); y++) {
            if (!LatexFloraTreeMath.isReplaceableForTree(level.getBlockState(origin.above(y)))) {
                return false;
            }
        }

        BlockState resinLog = ModFloraV2.CRIMSON_RESIN_LOG.get().defaultBlockState();
        BlockState resinLeaves = ModFloraV2.CRIMSON_RESIN_LEAVES.get().defaultBlockState();

        LatexFloraTreeMath.groundRootColumn(level, origin, origin.below(), resinLog, 4);

        // 1. Flared root spurs (only placed when grounded cleanly onto solid terrain!)
        Direction[] dirs = {Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST};
        for (Direction d : dirs) {
            if (random.nextFloat() < 0.78F) {
                BlockPos spur = origin.relative(d);
                if (LatexFloraTreeMath.groundRootColumn(level, origin, spur.below(), resinLog, 8)) {
                    LatexFloraTreeMath.placeLog(level, origin, spur, resinLog, d.getAxis());
                }
            }
        }

        // 2. Lower bole rising to the split crown
        int splitY = Math.max(4, height / 2);
        for (int y = 0; y < splitY; y++) {
            LatexFloraTreeMath.placeLog(level, origin, origin.above(y), resinLog, Direction.Axis.Y);
        }

        // 3. Diverging ascending forks topped with wide luminous umbrella canopies (max reach 3 + 3 = 6 <= 7!)
        BlockPos splitOrigin = origin.above(splitY - 1);
        double phase = random.nextDouble() * Math.PI * 2.0;
        for (int f = 0; f < forkCount; f++) {
            double angle = phase + (f * Math.PI * 2.0 / forkCount) + (random.nextDouble() - 0.5) * 0.38;
            int forkRise = Math.max(3, (height - splitY) + random.nextIntBetweenInclusive(-1, 1));
            int forkReach = 2 + random.nextInt(2); // 2..3 blocks out
            LatexFloraTreeMath.Offset3i tip = LatexFloraTreeMath.computeBranchTip(angle, forkReach, forkRise);

            int steps = Math.max(forkRise, Math.max(Math.abs(tip.dx()), Math.abs(tip.dz())));
            BlockPos prev = splitOrigin;
            for (int s = 1; s <= steps; s++) {
                double frac = (double) s / steps;
                BlockPos cur = splitOrigin.offset(
                        (int) Math.round(tip.dx() * frac),
                        (int) Math.round(tip.dy() * frac),
                        (int) Math.round(tip.dz() * frac)
                );
                Direction.Axis axis = LatexFloraTreeMath.dominantAxis(
                        cur.getX() - prev.getX(),
                        cur.getY() - prev.getY(),
                        cur.getZ() - prev.getZ()
                );
                LatexFloraTreeMath.placeLog(level, origin, cur, resinLog, axis);
                prev = cur;
            }

            // Wide layered glowing umbrella canopy (max 3 + 3 = 6 <= MAX_SAFE_TREE_REACH!)
            LatexFloraTreeMath.placeLeafCushion(level, random, origin, prev, 3, 3, 1, resinLeaves, tendrilChance, 4);
            LatexFloraTreeMath.placeLeafCushion(level, random, origin, prev.above(), 2, 2, 1, resinLeaves, 0.0F, 0);
        }

        // 4. Optional rose crystal spire nestled at root base
        Direction crystalDir = dirs[random.nextInt(dirs.length)];
        BlockPos crystalPos = origin.relative(crystalDir, 2);
        if (random.nextFloat() < 0.40F
                && LatexFloraTreeMath.isWithinSafeReach(origin, crystalPos)
                && !level.isOutsideBuildHeight(crystalPos)
                && level.getBlockState(crystalPos).isAir()
                && LatexFloraSoils.isValidPropSupport(level.getBlockState(crystalPos.below()), level, crystalPos.below())) {
            level.setBlock(crystalPos, ModFloraV2.ROSE_CRYSTAL_SPIRE.get().defaultBlockState(),
                    Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        }

        return true;
    }
}
