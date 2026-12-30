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
 *   <li>Gracefully curving/leaning {@code latex_tree_log} trunk (7–11 blocks tall) with 3–5 flared
 *       shoreline roots gripping down into {@code latex_basin_mud} or uneven slopes (zero floating roots).</li>
 *   <li>5–7 arching asymmetric boughs spreading outward into a wide weeping dome of glossy
 *       {@code latex_tree_leaves} with drooping skirt fringes.</li>
 *   <li>Lush cascading 2–6 block curtains of glowing {@code hanging_goo_tendril} draped around the
 *       outer canopy perimeter, plus occasional ripe {@code latex_tree_fruit_block} under inner boughs
 *       and glowing resin accents around the roots.</li>
 * </ul>
 */
public record WeepingGooWillowFeature(
        int minHeight,
        int maxHeight,
        int boughCount,
        float tendrilChance,
        int maxTendrilLength
) implements Feature {

    public static final MapCodec<WeepingGooWillowFeature> CODEC = RecordCodecBuilder.mapCodec(inst -> inst.group(
            Codec.intRange(5, 16).optionalFieldOf("min_height", 7).forGetter(WeepingGooWillowFeature::minHeight),
            Codec.intRange(6, 20).optionalFieldOf("max_height", 11).forGetter(WeepingGooWillowFeature::maxHeight),
            Codec.intRange(3, 8).optionalFieldOf("bough_count", 6).forGetter(WeepingGooWillowFeature::boughCount),
            Codec.floatRange(0.0F, 1.0F).optionalFieldOf("tendril_chance", 0.50F).forGetter(WeepingGooWillowFeature::tendrilChance),
            Codec.intRange(2, 8).optionalFieldOf("max_tendril_length", 6).forGetter(WeepingGooWillowFeature::maxTendrilLength)
    ).apply(inst, WeepingGooWillowFeature::new));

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

        BlockState willowLog = ModLatexTreeV2.LATEX_TREE_LOG.get().defaultBlockState();
        BlockState willowLeaves = ModLatexTreeV2.LATEX_TREE_LEAVES.get().defaultBlockState();
        BlockState ripeFruit = ModLatexTreeV2.LATEX_TREE_FRUIT_BLOCK.get().defaultBlockState()
                .trySetValue(LatexTreeFruitBlock.AGE, 2);
        BlockState basinMud = LatexFloraTreeMath.resolveLatexBlock("latex_basin_mud");

        // 1. Anchor trunk base into basin mud / soil (zero dirt scars)
        if (basinMud != null && LatexFloraTreeMath.isReplaceableForTree(level.getBlockState(origin.below()))) {
            level.setBlock(origin.below(), basinMud, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        }
        LatexFloraTreeMath.groundRootColumn(level, origin.below(), willowLog, 3);

        // 2. Flared curved shoreline roots gripping outward in 4 directions
        Direction[] dirs = {Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST};
        for (Direction d : dirs) {
            if (random.nextFloat() < 0.85F) {
                BlockPos r1 = origin.relative(d);
                LatexFloraTreeMath.placeLog(level, r1.above(), willowLog, Direction.Axis.Y);
                LatexFloraTreeMath.placeLog(level, r1, willowLog, d.getAxis());
                LatexFloraTreeMath.groundRootColumn(level, r1.below(), willowLog, 4);

                if (random.nextFloat() < 0.65F) {
                    BlockPos r2 = r1.relative(d);
                    LatexFloraTreeMath.placeLog(level, r2, willowLog, d.getAxis());
                    LatexFloraTreeMath.groundRootColumn(level, r2.below(), willowLog, 4);
                }
            }
        }

        // 3. Gently leaning curved trunk rising to the willow crown
        Direction leanDir = dirs[random.nextInt(dirs.length)];
        int leanStart = Math.max(3, height / 2);
        BlockPos crownCenter = origin;
        int curX = 0;
        int curZ = 0;
        for (int y = 0; y < height; y++) {
            if (y >= leanStart && (y - leanStart) % 3 == 1 && Math.abs(curX) + Math.abs(curZ) < 2) {
                curX += leanDir.getStepX();
                curZ += leanDir.getStepZ();
            }
            crownCenter = origin.offset(curX, y, curZ);
            LatexFloraTreeMath.placeLog(level, crownCenter, willowLog, Direction.Axis.Y);
            // Thicker sculptural lower bole on y=0..2
            if (y <= 1) {
                LatexFloraTreeMath.placeLog(level, origin.offset(leanDir.getStepX(), y, leanDir.getStepZ()),
                        willowLog, Direction.Axis.Y);
            }
        }

        // 4. Broad domed upper canopy cap over the crown center
        LatexFloraTreeMath.placeLeafCushion(
                level, random, crownCenter.above(1),
                3, 3, 2, willowLeaves,
                tendrilChance * 0.40F, Math.max(2, maxTendrilLength - 2)
        );

        // 5. Arching asymmetric willow boughs + drooping leaf skirts + weeping goo tendril cascades
        double phase = random.nextDouble() * Math.PI * 2.0;
        for (int i = 0; i < boughCount; i++) {
            double angle = phase + (i * Math.PI * 2.0 / boughCount) + (random.nextDouble() - 0.5) * 0.36;
            int len = 3 + random.nextInt(3); // 3..5 blocks outward
            int startDrop = (i % 2 == 0) ? 0 : -1;
            BlockPos boughAnchor = crownCenter.offset(0, startDrop, 0);
            LatexFloraTreeMath.Offset3i tip = LatexFloraTreeMath.computeBranchTip(angle, len, 0);
            Direction.Axis axis = LatexFloraTreeMath.dominantAxis(tip.dx(), 0, tip.dz());

            int steps = Math.max(2, Math.max(Math.abs(tip.dx()), Math.abs(tip.dz())));
            BlockPos tipPos = boughAnchor;
            for (int s = 1; s <= steps; s++) {
                double frac = (double) s / steps;
                // Parabolic arch: rises +1 at mid-bough, then gracefully droops at tip
                int archY = (s < steps) ? 1 : 0;
                int px = (int) Math.round(tip.dx() * frac);
                int pz = (int) Math.round(tip.dz() * frac);
                tipPos = boughAnchor.offset(px, archY, pz);
                LatexFloraTreeMath.placeLog(level, tipPos, willowLog, axis);
            }

            // Drooping willow leaf pad around bough tip with heavy weeping goo tendril curtains!
            LatexFloraTreeMath.placeLeafCushion(
                    level, random, tipPos,
                    2, 2, 2, willowLeaves,
                    tendrilChance, maxTendrilLength
            );

            // Add 1-2 vertical hanging leaf fronds at the very edge of each bough with tendrils underneath
            BlockPos skirtPos = tipPos.below();
            if (LatexFloraTreeMath.placeLeaf(level, skirtPos, willowLeaves, 3)) {
                int dropLen = LatexFloraTreeMath.clampTendrilLength(
                        2 + random.nextInt(Math.max(1, maxTendrilLength - 1)), maxTendrilLength);
                LatexFloraTreeMath.drapeTendrilCurtain(level, skirtPos.below(), dropLen);
            }

            // Occasional ripe latex fruit tucked beneath inner boughs
            BlockPos innerUnder = boughAnchor.offset(tip.dx() / 2, 0, tip.dz() / 2);
            if (random.nextFloat() < 0.28F
                    && !level.isOutsideBuildHeight(innerUnder)
                    && level.getBlockState(innerUnder).isAir()
                    && level.getBlockState(innerUnder.above()).is(ModLatexTreeV2.LATEX_TREE_LEAVES.get())) {
                level.setBlock(innerUnder, ripeFruit, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
            }
        }

        // 6. Subtle glowing resin bush nestled near the mossy willow roots
        for (int attempt = 0; attempt < 2; attempt++) {
            int gx = random.nextIntBetweenInclusive(-2, 2);
            int gz = random.nextIntBetweenInclusive(-2, 2);
            if (Math.abs(gx) + Math.abs(gz) < 2) {
                continue;
            }
            BlockPos bushPos = origin.offset(gx, 0, gz);
            if (!level.isOutsideBuildHeight(bushPos)
                    && level.getBlockState(bushPos).isAir()
                    && LatexFloraSoils.isValidPlantingSoil(level.getBlockState(bushPos.below()))
                    && random.nextFloat() < 0.45F) {
                level.setBlock(bushPos, ModFloraV2.GLOWING_RESIN_BUSH.get().defaultBlockState(),
                        Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
            }
        }

        return true;
    }
}
