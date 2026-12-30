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
 *   <li>Zero-GC {@link BlockPos.MutableBlockPos} reuse across all trunk, root spur, fork,
 *       canopy, and tendril placement loops (zero inner-loop {@code BlockPos} allocations).</li>
 *   <li>Flared {@code crimson_resin_log} root spurs anchored strictly onto solid terrain.</li>
 *   <li>Sinuous forked trunk crowned by wide, glowing {@code PERSISTENT=false} umbrella canopies
 *       within L1 distance {@code <= 4} of logs and strictly fenced inside {@code <= 6} blocks of
 *       origin.</li>
 * </ul>
 */
public record CrimsonResinTreeFeature(
        int minHeight,
        int maxHeight,
        int forkCount,
        float tendrilChance
) implements Feature {

    private static final Direction[] CARDINAL_DIRS = {Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST};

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
        final int ox = origin.getX();
        final int oy = origin.getY();
        final int oz = origin.getZ();
        final BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        final BlockPos.MutableBlockPos probe = new BlockPos.MutableBlockPos();

        cursor.set(ox, oy - 1, oz);
        if (!LatexFloraSoils.isValidPlantingSoil(level.getBlockState(cursor))) {
            return false;
        }
        int lo = Math.min(minHeight, maxHeight);
        int hi = Math.max(minHeight, maxHeight);
        int height = lo + random.nextInt(Math.max(1, hi - lo + 1));

        cursor.set(ox, oy + height + 4, oz);
        if (level.isOutsideBuildHeight(cursor)) {
            return false;
        }
        if (LatexFloraTreeMath.findSolidGroundDepth(level, cursor, ox, oy - 1, oz, 4) < 0) {
            return false;
        }
        int checkTop = Math.min(height, 7);
        for (int y = 1; y <= checkTop; y++) {
            cursor.set(ox, oy + y, oz);
            if (!LatexFloraTreeMath.isReplaceableForTree(level.getBlockState(cursor))) {
                return false;
            }
        }

        BlockState resinLog = ModFloraV2.CRIMSON_RESIN_LOG.get().defaultBlockState();
        BlockState resinLeaves = ModFloraV2.CRIMSON_RESIN_LEAVES.get().defaultBlockState();

        LatexFloraTreeMath.groundRootColumn(level, cursor, ox, oz, ox, oy - 1, oz, resinLog, 4);

        // 1. Flared root spurs (only placed when grounded cleanly onto solid terrain!)
        for (Direction d : CARDINAL_DIRS) {
            if (random.nextFloat() < 0.78F) {
                int sx = ox + d.getStepX();
                int sz = oz + d.getStepZ();
                if (LatexFloraTreeMath.groundRootColumn(level, cursor, ox, oz, sx, oy - 1, sz, resinLog, 8)) {
                    LatexFloraTreeMath.placeLog(level, cursor, ox, oz, sx, oy, sz, resinLog, d.getAxis());
                }
            }
        }

        // 2. Lower bole rising to the split crown
        int splitY = Math.max(4, height / 2);
        for (int y = 0; y < splitY; y++) {
            LatexFloraTreeMath.placeLog(level, cursor, ox, oz, ox, oy + y, oz, resinLog, Direction.Axis.Y);
        }

        // 3. Diverging ascending forks topped with wide luminous umbrella canopies (max reach 3 + 3 = 6 <= 7!)
        int splitBaseY = oy + splitY - 1;
        double phase = random.nextDouble() * Math.PI * 2.0;
        for (int f = 0; f < forkCount; f++) {
            double angle = phase + (f * Math.PI * 2.0 / forkCount) + (random.nextDouble() - 0.5) * 0.38;
            int forkRise = Math.max(3, (height - splitY) + random.nextIntBetweenInclusive(-1, 1));
            int forkReach = 2 + random.nextInt(2); // 2..3 blocks out
            int tipDx = LatexFloraTreeMath.computeBranchDx(angle, forkReach);
            int tipDz = LatexFloraTreeMath.computeBranchDz(angle, forkReach);

            int steps = Math.max(forkRise, Math.max(Math.abs(tipDx), Math.abs(tipDz)));
            int prevX = ox;
            int prevY = splitBaseY;
            int prevZ = oz;
            for (int s = 1; s <= steps; s++) {
                double frac = (double) s / steps;
                int curX = ox + (int) Math.round(tipDx * frac);
                int curY = splitBaseY + (int) Math.round(forkRise * frac);
                int curZ = oz + (int) Math.round(tipDz * frac);
                Direction.Axis axis = LatexFloraTreeMath.dominantAxis(curX - prevX, curY - prevY, curZ - prevZ);
                LatexFloraTreeMath.placeLog(level, cursor, ox, oz, curX, curY, curZ, resinLog, axis);
                prevX = curX;
                prevY = curY;
                prevZ = curZ;
            }

            // Wide layered glowing umbrella canopy (max 3 + 3 = 6 reach; every leaf L1 <= 4 from fork log!)
            LatexFloraTreeMath.placeLeafCushion(level, random, cursor, probe, ox, oz, prevX, prevY, prevZ, 3, 3, 1, resinLeaves, tendrilChance, 4);
            LatexFloraTreeMath.placeLeafCushion(level, random, cursor, probe, ox, oz, prevX, prevY + 1, prevZ, 2, 2, 1, resinLeaves, 0.0F, 0);
        }

        // 4. Optional rose crystal spire nestled at root base
        Direction crystalDir = CARDINAL_DIRS[random.nextInt(CARDINAL_DIRS.length)];
        int cx = ox + crystalDir.getStepX() * 2;
        int cz = oz + crystalDir.getStepZ() * 2;
        if (random.nextFloat() < 0.40F && LatexFloraTreeMath.isWithinSafeReach(ox, oz, cx, cz)) {
            cursor.set(cx, oy, cz);
            probe.set(cx, oy - 1, cz);
            if (!level.isOutsideBuildHeight(cursor)
                    && level.getBlockState(cursor).isAir()
                    && LatexFloraSoils.isValidPropSupport(level.getBlockState(probe), level, probe)) {
                level.setBlock(cursor, ModFloraV2.ROSE_CRYSTAL_SPIRE.get().defaultBlockState(),
                        Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
            }
        }

        return true;
    }
}
