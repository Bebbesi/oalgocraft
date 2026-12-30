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
 *   <li>Flared {@code crimson_resin_log} root spurs anchoring solidly into crimson/obsidian terrain.</li>
 *   <li>Sinuous trunk splitting into 2–4 diverging ascending forks crowned by wide, glowing
 *       layered umbrella canopies of {@code crimson_resin_leaves}.</li>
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
            Codec.floatRange(0.0F, 1.0F).optionalFieldOf("tendril_chance", 0.24F).forGetter(CrimsonResinTreeFeature::tendrilChance)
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
        for (int y = 1; y <= Math.min(height, 7); y++) {
            if (!LatexFloraTreeMath.isReplaceableForTree(level.getBlockState(origin.above(y)))) {
                return false;
            }
        }

        BlockState resinLog = ModFloraV2.CRIMSON_RESIN_LOG.get().defaultBlockState();
        BlockState resinLeaves = ModFloraV2.CRIMSON_RESIN_LEAVES.get().defaultBlockState();
        BlockState crimsonStone = LatexFloraTreeMath.resolveLatexBlock("crimson_resin_stone");

        if (crimsonStone != null && LatexFloraTreeMath.isReplaceableForTree(level.getBlockState(origin.below()))) {
            level.setBlock(origin.below(), crimsonStone, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        }
        LatexFloraTreeMath.groundRootColumn(level, origin.below(), resinLog, 3);

        // 1. Flared root spurs
        Direction[] dirs = {Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST};
        for (Direction d : dirs) {
            if (random.nextFloat() < 0.72F) {
                BlockPos spur = origin.relative(d);
                LatexFloraTreeMath.placeLog(level, spur, resinLog, d.getAxis());
                LatexFloraTreeMath.groundRootColumn(level, spur.below(), resinLog, 4);
            }
        }

        // 2. Lower bole rising to the split crown
        int splitY = Math.max(4, height / 2);
        for (int y = 0; y < splitY; y++) {
            LatexFloraTreeMath.placeLog(level, origin.above(y), resinLog, Direction.Axis.Y);
        }

        // 3. Diverging ascending forks topped with wide luminous umbrella canopies
        BlockPos splitOrigin = origin.above(splitY - 1);
        double phase = random.nextDouble() * Math.PI * 2.0;
        for (int f = 0; f < forkCount; f++) {
            double angle = phase + (f * Math.PI * 2.0 / forkCount) + (random.nextDouble() - 0.5) * 0.4;
            int forkRise = Math.max(3, (height - splitY) + random.nextIntBetweenInclusive(-1, 1));
            int forkReach = 2 + random.nextInt(3); // 2..4 blocks out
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
                LatexFloraTreeMath.placeLog(level, cur, resinLog, axis);
                prev = cur;
            }

            // Wide layered glowing umbrella canopy (flat dramatic savanna-meets-alien profile)
            int rad = (f == 0) ? 4 : 3;
            LatexFloraTreeMath.placeLeafCushion(level, random, prev, rad, rad, 1, resinLeaves, tendrilChance, 4);
            LatexFloraTreeMath.placeLeafCushion(level, random, prev.above(), Math.max(2, rad - 1), Math.max(2, rad - 1), 1, resinLeaves, 0.0F, 0);
        }

        // 4. Optional rose crystal spire nestled at root base
        Direction crystalDir = dirs[random.nextInt(dirs.length)];
        BlockPos crystalPos = origin.relative(crystalDir, 2);
        if (random.nextFloat() < 0.35F
                && !level.isOutsideBuildHeight(crystalPos)
                && level.getBlockState(crystalPos).isAir()
                && LatexFloraSoils.isValidPropSupport(level.getBlockState(crystalPos.below()), level, crystalPos.below())) {
            level.setBlock(crystalPos, ModFloraV2.ROSE_CRYSTAL_SPIRE.get().defaultBlockState(),
                    Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        }

        return true;
    }
}
