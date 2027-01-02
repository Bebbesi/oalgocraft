package com.latexcraft.v3.trees;

import com.latexcraft.v2.flora.LatexFloraSoils;
import java.util.Objects;
import java.util.function.Supplier;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.RandomSource;
import net.minecraft.util.random.WeightedList;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.LeavesBlock;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.SaplingBlock;
import net.minecraft.world.level.block.grower.TreeGrower;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.feature.Feature;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * MC 26.4 sapling block for all 10 LatexCraft V3 tree species.
 *
 * <p>Uses MC 26.4's 4-arg {@link TreeGrower} with weighted morphological variety across each
 * species' 4 {@code v3_tree_<slug>_*} worldgen features (single sapling grows young/tall/gnarled/
 * weeping forms; 2x2 saplings grow the colossal tall/gnarled hero forms), accepts all Latex
 * Dimension soils plus vanilla dirt/grass/moss, and includes a safe natural-decay fallback builder.
 */
public final class V3TreeSaplingBlock extends SaplingBlock {

    private static final VoxelShape SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 13.0, 14.0);

    private final TreeSpeciesV3 species;
    private final ResourceKey<Feature> primaryFeatureKey;
    private final Supplier<? extends Block> fallbackLog;
    private final Supplier<? extends Block> fallbackLeaves;

    public V3TreeSaplingBlock(
            TreeSpeciesV3 species,
            Supplier<? extends Block> fallbackLog,
            Supplier<? extends Block> fallbackLeaves,
            BlockBehaviour.Properties properties
    ) {
        super(createSpeciesGrower(species), properties);
        this.species = Objects.requireNonNull(species, "species must not be null");
        this.primaryFeatureKey = species.featureKey(0);
        this.fallbackLog = Objects.requireNonNull(fallbackLog, "fallbackLog must not be null");
        this.fallbackLeaves = Objects.requireNonNull(fallbackLeaves, "fallbackLeaves must not be null");
    }

    public static TreeGrower createSpeciesGrower(TreeSpeciesV3 species) {
        ResourceKey<Feature> youngKey = species.featureKey(0);
        ResourceKey<Feature> tallKey = species.featureKey(1);
        ResourceKey<Feature> gnarledKey = species.featureKey(2);
        ResourceKey<Feature> specialKey = species.featureKey(3);

        WeightedList<ResourceKey<Feature>> singleTrees = WeightedList.<ResourceKey<Feature>>builder()
                .add(youngKey, 4)
                .add(tallKey, 3)
                .add(gnarledKey, 2)
                .add(specialKey, 2)
                .build();

        WeightedList<ResourceKey<Feature>> megaTrees = WeightedList.<ResourceKey<Feature>>builder()
                .add(tallKey, 3)
                .add(gnarledKey, 3)
                .add(specialKey, 2)
                .build();

        WeightedList<ResourceKey<Feature>> flowerTrees = WeightedList.<ResourceKey<Feature>>builder()
                .add(specialKey, 3)
                .add(tallKey, 2)
                .build();

        return new TreeGrower(singleTrees, megaTrees, flowerTrees, youngKey);
    }

    public TreeSpeciesV3 species() {
        return this.species;
    }

    public ResourceKey<Feature> primaryFeatureKey() {
        return this.primaryFeatureKey;
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
    }

    @Override
    protected VoxelShape getOcclusionShape(BlockState state) {
        return Shapes.empty();
    }

    @Override
    protected boolean useShapeForLightOcclusion(BlockState state) {
        return false;
    }

    @Override
    protected boolean mayPlaceOn(BlockState state, BlockGetter level, BlockPos pos) {
        return super.mayPlaceOn(state, level, pos) || LatexFloraSoils.isValidPlantingSoil(state);
    }

    @Override
    public void advanceTree(ServerLevel level, BlockPos pos, BlockState state, RandomSource random) {
        if (state.getValue(STAGE) == 0) {
            level.setBlock(pos, state.cycle(STAGE), Block.UPDATE_NONE);
            return;
        }

        boolean hasDatapackFeature = level.registryAccess()
                .lookup(Registries.FEATURE)
                .flatMap(reg -> reg.get(this.primaryFeatureKey))
                .isPresent();

        if (hasDatapackFeature) {
            super.advanceTree(level, pos, state, random);
        } else {
            growFallbackTree(level, pos, random);
        }
    }

    private void growFallbackTree(ServerLevel level, BlockPos origin, RandomSource random) {
        int trunkHeight = 6 + random.nextInt(4);
        if (level.isOutsideBuildHeight(origin.above(trunkHeight + 2))) {
            return;
        }
        for (int y = 1; y <= trunkHeight + 2; y++) {
            BlockState existing = level.getBlockState(origin.above(y));
            if (!existing.isAir() && !existing.canBeReplaced()) {
                return;
            }
        }

        BlockState logState = this.fallbackLog.get()
                .defaultBlockState()
                .trySetValue(RotatedPillarBlock.AXIS, Direction.Axis.Y);
        BlockState leafState = this.fallbackLeaves.get()
                .defaultBlockState()
                .trySetValue(LeavesBlock.PERSISTENT, false)
                .trySetValue(LeavesBlock.DISTANCE, 2);

        for (int y = 0; y < trunkHeight; y++) {
            level.setBlock(origin.above(y), logState, Block.UPDATE_ALL);
        }

        int canopyBase = trunkHeight - 2;
        int[] radii = {2, 3, 2, 1};
        for (int layer = 0; layer < radii.length; layer++) {
            int r = radii[layer];
            int y = canopyBase + layer;
            for (int dx = -r; dx <= r; dx++) {
                for (int dz = -r; dz <= r; dz++) {
                    if (Math.abs(dx) == r && Math.abs(dz) == r && (layer == 0 || layer == radii.length - 1)) {
                        continue;
                    }
                    BlockPos p = origin.offset(dx, y, dz);
                    if (level.getBlockState(p).isAir() || level.getBlockState(p).canBeReplaced()) {
                        level.setBlock(p, leafState, Block.UPDATE_ALL);
                    }
                }
            }
        }
    }
}
