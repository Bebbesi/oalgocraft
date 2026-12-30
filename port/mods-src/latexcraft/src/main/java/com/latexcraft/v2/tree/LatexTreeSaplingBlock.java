package com.latexcraft.v2.tree;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.RandomSource;
import net.minecraft.util.random.WeightedList;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.SaplingBlock;
import net.minecraft.world.level.block.grower.TreeGrower;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.feature.Feature;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Sapling for the unique boss-reward Latex Tree ({@code latexcraft:latex_tree_sapling}).
 *
 * <p>Uses MC 26.4 {@link TreeGrower} referencing {@code latexcraft:latex_tree} in
 * {@link Registries#FEATURE}, with a deterministic tall white-trunk / black-canopy fallback
 * builder if the datapack feature is absent.
 */
public class LatexTreeSaplingBlock extends SaplingBlock {
    public static final ResourceKey<Feature> LATEX_TREE_FEATURE_KEY =
            ResourceKey.create(Registries.FEATURE, ModIdsV2.id("latex_tree"));

    public static final TreeGrower LATEX_TREE_GROWER = new TreeGrower(
            WeightedList.of(LATEX_TREE_FEATURE_KEY),
            WeightedList.of(),
            WeightedList.of(),
            LATEX_TREE_FEATURE_KEY
    );

    /** Matches {@code w5-bb-latex-tree} 3D sculpted sapling bounds {@code [3,0,3]..[13,14,13]}. */
    private static final VoxelShape SHAPE = Block.box(3.0, 0.0, 3.0, 13.0, 14.0, 13.0);

    public LatexTreeSaplingBlock(BlockBehaviour.Properties properties) {
        super(LATEX_TREE_GROWER, properties);
    }

    @Override
    protected VoxelShape getShape(
            BlockState state,
            BlockGetter level,
            BlockPos pos,
            CollisionContext context
    ) {
        return SHAPE;
    }

    @Override
    protected boolean mayPlaceOn(BlockState state, BlockGetter level, BlockPos pos) {
        return super.mayPlaceOn(state, level, pos) || LatexTreeConstants.isValidPlantingSoil(state);
    }

    @Override
    public void advanceTree(ServerLevel level, BlockPos pos, BlockState state, RandomSource random) {
        if (state.getValue(STAGE) == 0) {
            level.setBlock(pos, state.cycle(STAGE), Block.UPDATE_NONE);
            return;
        }

        boolean hasDatapackFeature = level.registryAccess()
                .lookup(Registries.FEATURE)
                .flatMap(reg -> reg.get(LATEX_TREE_FEATURE_KEY))
                .isPresent();

        if (hasDatapackFeature) {
            super.advanceTree(level, pos, state, random);
        } else {
            growFallbackLatexTree(level, pos, random);
        }
    }

    /**
     * Programmatic fallback that constructs a dramatic tall white-trunk, wide glossy-black canopy
     * Latex Tree with starter hanging fruit orbs if the datapack feature key is not loaded.
     */
    private static void growFallbackLatexTree(ServerLevel level, BlockPos origin, RandomSource random) {
        int trunkHeight = 7 + random.nextInt(4); // 7..10 blocks tall
        if (level.isOutsideBuildHeight(origin.above(trunkHeight + 2))) {
            return;
        }
        // Verify vertical clearance before modifying blocks.
        for (int y = 1; y <= trunkHeight + 2; y++) {
            BlockState existing = level.getBlockState(origin.above(y));
            if (!existing.isAir() && !existing.canBeReplaced()) {
                return;
            }
        }

        BlockState logState = ModLatexTreeV2.LATEX_TREE_LOG.get()
                .defaultBlockState()
                .setValue(RotatedPillarBlock.AXIS, Direction.Axis.Y);
        BlockState leafState = ModLatexTreeV2.LATEX_TREE_LEAVES.get().defaultBlockState();
        BlockState fruitState = ModLatexTreeV2.LATEX_TREE_FRUIT_BLOCK.get().defaultBlockState();

        // Place tall white trunk.
        for (int y = 0; y < trunkHeight; y++) {
            level.setBlock(origin.above(y), logState, Block.UPDATE_ALL);
        }

        // Layered umbrella-like glossy black canopy.
        int canopyBase = trunkHeight - 3;
        int[] layerRadii = {3, 3, 2, 1};
        for (int layer = 0; layer < layerRadii.length; layer++) {
            int radius = layerRadii[layer];
            int y = canopyBase + layer;
            for (int dx = -radius; dx <= radius; dx++) {
                for (int dz = -radius; dz <= radius; dz++) {
                    if (Math.abs(dx) == radius && Math.abs(dz) == radius && (layer == 0 || layer == 2 || random.nextBoolean())) {
                        continue;
                    }
                    BlockPos leafPos = origin.offset(dx, y, dz);
                    if (level.getBlockState(leafPos).isAir() || level.getBlockState(leafPos).canBeReplaced()) {
                        level.setBlock(leafPos, leafState, Block.UPDATE_ALL);
                    }
                }
            }
        }

        // Seed 2-4 starter hanging fruit buds under the outer canopy rim.
        int placedFruits = 0;
        for (int dx = -2; dx <= 2 && placedFruits < 4; dx++) {
            for (int dz = -2; dz <= 2 && placedFruits < 4; dz++) {
                if (Math.abs(dx) + Math.abs(dz) < 2) {
                    continue;
                }
                BlockPos underPos = origin.offset(dx, canopyBase - 1, dz);
                if (level.getBlockState(underPos.above()).is(ModLatexTreeV2.LATEX_TREE_LEAVES.get())
                        && level.getBlockState(underPos).isAir()
                        && random.nextInt(4) == 0) {
                    level.setBlock(underPos, fruitState, Block.UPDATE_ALL);
                    placedFruits++;
                }
            }
        }
    }
}
