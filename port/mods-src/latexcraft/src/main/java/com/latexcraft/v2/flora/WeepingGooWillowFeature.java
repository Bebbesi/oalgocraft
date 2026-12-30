package com.latexcraft.v2.flora;

import com.latexcraft.v2.tree.LatexTreeFruitBlock;
import com.latexcraft.v2.tree.ModLatexTreeV2;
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
 * Hero MC 26.4 procedural worldgen feature for the sculpted **Weeping Goo Willow**
 * ({@code latexcraft:weeping_goo_willow}):
 * <ul>
 *   <li>Zero-GC {@link BlockPos.MutableBlockPos} reuse across all trunk, shoreline root, bough,
 *       canopy, and tendril placement loops (zero inner-loop {@code BlockPos} allocations).</li>
 *   <li>Gracefully curving {@code latex_tree_log} trunk (7–11 blocks tall, max lean 1 block) with
 *       flared shoreline roots anchored strictly onto solid terrain.</li>
 *   <li>5–7 arching asymmetric boughs + drooping {@code PERSISTENT=false} canopies within L1
 *       distance {@code <= 5} of logs and strictly fenced inside {@code <= 7} blocks of origin.</li>
 * </ul>
 */
public record WeepingGooWillowFeature(
        int minHeight,
        int maxHeight,
        int boughCount,
        float tendrilChance,
        int maxTendrilLength
) implements Feature {

    private static final Direction[] CARDINAL_DIRS = {Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST};

    public static final MapCodec<WeepingGooWillowFeature> CODEC = RecordCodecBuilder.mapCodec(inst -> inst.group(
            Codec.intRange(5, 16).optionalFieldOf("min_height", 7).forGetter(WeepingGooWillowFeature::minHeight),
            Codec.intRange(6, 20).optionalFieldOf("max_height", 11).forGetter(WeepingGooWillowFeature::maxHeight),
            Codec.intRange(3, 8).optionalFieldOf("bough_count", 6).forGetter(WeepingGooWillowFeature::boughCount),
            Codec.floatRange(0.0F, 1.0F).optionalFieldOf("tendril_chance", 0.54F).forGetter(WeepingGooWillowFeature::tendrilChance),
            Codec.intRange(2, 8).optionalFieldOf("max_tendril_length", 6).forGetter(WeepingGooWillowFeature::maxTendrilLength)
    ).apply(inst, WeepingGooWillowFeature::new));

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

        BlockState willowLog = ModLatexTreeV2.LATEX_TREE_LOG.get().defaultBlockState();
        BlockState willowLeaves = ModLatexTreeV2.LATEX_TREE_LEAVES.get().defaultBlockState();
        BlockState ripeFruit = ModLatexTreeV2.LATEX_TREE_FRUIT_BLOCK.get().defaultBlockState()
                .trySetValue(LatexTreeFruitBlock.AGE, 2);

        // 1. Anchor trunk base cleanly into solid terrain (zero floating base)
        LatexFloraTreeMath.groundRootColumn(level, cursor, ox, oz, ox, oy - 1, oz, willowLog, 4);

        // 2. Flared curved shoreline roots gripping outward in 4 directions (strictly grounded!)
        for (Direction d : CARDINAL_DIRS) {
            if (random.nextFloat() < 0.85F) {
                int r1x = ox + d.getStepX();
                int r1z = oz + d.getStepZ();
                if (LatexFloraTreeMath.groundRootColumn(level, cursor, ox, oz, r1x, oy - 1, r1z, willowLog, 8)) {
                    LatexFloraTreeMath.placeLog(level, cursor, ox, oz, r1x, oy + 1, r1z, willowLog, Direction.Axis.Y);
                    LatexFloraTreeMath.placeLog(level, cursor, ox, oz, r1x, oy, r1z, willowLog, d.getAxis());

                    if (random.nextFloat() < 0.65F) {
                        int r2x = r1x + d.getStepX();
                        int r2z = r1z + d.getStepZ();
                        if (LatexFloraTreeMath.groundRootColumn(level, cursor, ox, oz, r2x, oy - 1, r2z, willowLog, 8)) {
                            LatexFloraTreeMath.placeLog(level, cursor, ox, oz, r2x, oy, r2z, willowLog, d.getAxis());
                        }
                    }
                }
            }
        }

        // 3. Gently leaning curved trunk rising to the willow crown (max lean = 1 block for <= 7 reach!)
        Direction leanDir = CARDINAL_DIRS[random.nextInt(CARDINAL_DIRS.length)];
        int leanStart = Math.max(3, height / 2);
        int crownX = ox;
        int crownY = oy;
        int crownZ = oz;
        int curX = 0;
        int curZ = 0;
        for (int y = 0; y < height; y++) {
            if (y == leanStart) {
                curX = leanDir.getStepX();
                curZ = leanDir.getStepZ();
            }
            crownX = ox + curX;
            crownY = oy + y;
            crownZ = oz + curZ;
            LatexFloraTreeMath.placeLog(level, cursor, ox, oz, crownX, crownY, crownZ, willowLog, Direction.Axis.Y);
            if (y <= 1) {
                int bx = ox + leanDir.getStepX();
                int bz = oz + leanDir.getStepZ();
                if (LatexFloraTreeMath.findSolidGroundDepth(level, cursor, bx, oy - 1, bz, 6) >= 0) {
                    LatexFloraTreeMath.placeLog(level, cursor, ox, oz, bx, oy + y, bz, willowLog, Direction.Axis.Y);
                }
            }
        }

        // Extend top crown log 1 block into upper dome center so all dome leaves stay L1 <= 5 from a log
        LatexFloraTreeMath.placeLog(level, cursor, ox, oz, crownX, crownY + 1, crownZ, willowLog, Direction.Axis.Y);

        // 4. Broad domed upper canopy cap over the crown center
        LatexFloraTreeMath.placeLeafCushion(
                level, random, cursor, probe, ox, oz, crownX, crownY + 1, crownZ,
                3, 3, 2, willowLeaves,
                tendrilChance * 0.42F, Math.max(2, maxTendrilLength - 2)
        );

        // 5. Arching asymmetric willow boughs + drooping leaf skirts + weeping goo tendril cascades
        double phase = random.nextDouble() * Math.PI * 2.0;
        for (int i = 0; i < boughCount; i++) {
            double angle = phase + (i * Math.PI * 2.0 / boughCount) + (random.nextDouble() - 0.5) * 0.34;
            int len = 3 + random.nextInt(2); // 3..4 blocks outward (1 lean + 4 bough + 2 pad = 7 <= MAX_SAFE_TREE_REACH!)
            int anchorY = crownY + ((i % 2 == 0) ? 0 : -1);
            int tipDx = LatexFloraTreeMath.computeBranchDx(angle, len);
            int tipDz = LatexFloraTreeMath.computeBranchDz(angle, len);
            Direction.Axis axis = LatexFloraTreeMath.dominantAxis(tipDx, 0, tipDz);

            int steps = Math.max(2, Math.max(Math.abs(tipDx), Math.abs(tipDz)));
            int tipX = crownX;
            int tipY = anchorY;
            int tipZ = crownZ;
            for (int s = 1; s <= steps; s++) {
                double frac = (double) s / steps;
                int archY = (s < steps) ? 1 : 0;
                tipX = crownX + (int) Math.round(tipDx * frac);
                tipY = anchorY + archY;
                tipZ = crownZ + (int) Math.round(tipDz * frac);
                LatexFloraTreeMath.placeLog(level, cursor, ox, oz, tipX, tipY, tipZ, willowLog, axis);
            }

            // Drooping willow leaf pad around bough tip with heavy weeping goo tendril curtains!
            LatexFloraTreeMath.placeLeafCushion(
                    level, random, cursor, probe, ox, oz, tipX, tipY, tipZ,
                    2, 2, 2, willowLeaves,
                    tendrilChance, maxTendrilLength
            );

            // Hanging leaf frond at outer tip (L1 distance 1 from tip log) + draped weeping tendril
            if (LatexFloraTreeMath.placeLeaf(level, cursor, ox, oz, tipX, tipY - 1, tipZ, willowLeaves, 1)) {
                int dropLen = LatexFloraTreeMath.clampTendrilLength(
                        2 + random.nextInt(Math.max(1, maxTendrilLength - 1)), maxTendrilLength);
                LatexFloraTreeMath.drapeTendrilCurtain(level, probe, ox, oz, tipX, tipY - 2, tipZ, dropLen);
            }

            // Occasional ripe latex fruit tucked beneath inner boughs
            int fx = crownX + tipDx / 2;
            int fz = crownZ + tipDz / 2;
            if (random.nextFloat() < 0.28F && LatexFloraTreeMath.isWithinSafeReach(ox, oz, fx, fz)) {
                cursor.set(fx, anchorY, fz);
                probe.set(fx, anchorY + 1, fz);
                if (!level.isOutsideBuildHeight(cursor)
                        && level.getBlockState(cursor).isAir()
                        && level.getBlockState(probe).is(ModLatexTreeV2.LATEX_TREE_LEAVES.get())) {
                    level.setBlock(cursor, ripeFruit, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
                }
            }
        }

        // 6. Subtle glowing resin bush nestled near the mossy willow roots
        for (int attempt = 0; attempt < 2; attempt++) {
            int gx = random.nextIntBetweenInclusive(-2, 2);
            int gz = random.nextIntBetweenInclusive(-2, 2);
            if (Math.abs(gx) + Math.abs(gz) < 2) {
                continue;
            }
            int bx = ox + gx;
            int bz = oz + gz;
            if (LatexFloraTreeMath.isWithinSafeReach(ox, oz, bx, bz)) {
                cursor.set(bx, oy, bz);
                probe.set(bx, oy - 1, bz);
                if (!level.isOutsideBuildHeight(cursor)
                        && level.getBlockState(cursor).isAir()
                        && LatexFloraSoils.isValidPlantingSoil(level.getBlockState(probe))
                        && random.nextFloat() < 0.48F) {
                    level.setBlock(cursor, ModFloraV2.GLOWING_RESIN_BUSH.get().defaultBlockState(),
                            Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
                }
            }
        }

        return true;
    }
}
