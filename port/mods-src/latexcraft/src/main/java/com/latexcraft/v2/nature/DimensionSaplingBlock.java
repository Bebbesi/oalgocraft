package com.latexcraft.v2.nature;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.flora.LatexFloraSoils;
import com.latexcraft.v2.flora.ModFloraV2;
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
 * Latex Dimension sapling block ({@code chrome_latex_sapling} -> {@code latexcraft:chrome_cathedral_tree},
 * {@code crimson_resin_sapling} -> {@code latexcraft:crimson_coral_bonsai}).
 *
 * <p>Follows the exact MC 26.4 {@link TreeGrower} pattern of {@code LatexTreeSaplingBlock}, accepts
 * all 13 Latex Dimension soils plus vanilla dirt/grass/moss, and provides a deterministic
 * natural-decay fallback tree builder if the datapack feature key is absent.
 */
public class DimensionSaplingBlock extends SaplingBlock {
    public static final ResourceKey<Feature> CHROME_CATHEDRAL_TREE_KEY =
            ResourceKey.create(Registries.FEATURE, ModIdsV2.id("chrome_cathedral_tree"));
    public static final ResourceKey<Feature> CRIMSON_CORAL_BONSAI_KEY =
            ResourceKey.create(Registries.FEATURE, ModIdsV2.id("crimson_coral_bonsai"));

    public static final TreeGrower CHROME_CATHEDRAL_GROWER = createGrower(CHROME_CATHEDRAL_TREE_KEY);
    public static final TreeGrower CRIMSON_CORAL_GROWER = createGrower(CRIMSON_CORAL_BONSAI_KEY);

    private static final VoxelShape SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 13.0, 14.0);

    private final ResourceKey<Feature> featureKey;
    private final Supplier<Block> fallbackLog;
    private final Supplier<Block> fallbackLeaves;
    private final boolean tallCathedralFallback;

    public DimensionSaplingBlock(
            TreeGrower grower,
            ResourceKey<Feature> featureKey,
            Supplier<Block> fallbackLog,
            Supplier<Block> fallbackLeaves,
            boolean tallCathedralFallback,
            BlockBehaviour.Properties properties
    ) {
        super(grower, properties);
        this.featureKey = featureKey;
        this.fallbackLog = fallbackLog;
        this.fallbackLeaves = fallbackLeaves;
        this.tallCathedralFallback = tallCathedralFallback;
    }

    public static DimensionSaplingBlock chromeCathedral(BlockBehaviour.Properties properties) {
        return new DimensionSaplingBlock(
                CHROME_CATHEDRAL_GROWER,
                CHROME_CATHEDRAL_TREE_KEY,
                ModFloraV2.CHROME_LATEX_LOG::get,
                ModFloraV2.CHROME_LATEX_LEAVES::get,
                true,
                properties
        );
    }

    public static DimensionSaplingBlock crimsonCoralBonsai(BlockBehaviour.Properties properties) {
        return new DimensionSaplingBlock(
                CRIMSON_CORAL_GROWER,
                CRIMSON_CORAL_BONSAI_KEY,
                ModFloraV2.CRIMSON_RESIN_LOG::get,
                ModFloraV2.CRIMSON_RESIN_LEAVES::get,
                false,
                properties
        );
    }

    private static TreeGrower createGrower(ResourceKey<Feature> key) {
        return new TreeGrower(
                WeightedList.of(key),
                WeightedList.of(),
                WeightedList.of(),
                key
        );
    }

    public ResourceKey<Feature> featureKey() {
        return this.featureKey;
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
                .flatMap(reg -> reg.get(this.featureKey))
                .isPresent();

        if (hasDatapackFeature) {
            super.advanceTree(level, pos, state, random);
        } else {
            growFallbackTree(level, pos, random);
        }
    }

    private void growFallbackTree(ServerLevel level, BlockPos origin, RandomSource random) {
        int trunkHeight = this.tallCathedralFallback ? (9 + random.nextInt(4)) : (5 + random.nextInt(3));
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
                .setValue(RotatedPillarBlock.AXIS, Direction.Axis.Y);
        BlockState leafState = this.fallbackLeaves.get()
                .defaultBlockState()
                .setValue(LeavesBlock.PERSISTENT, false);

        for (int y = 0; y < trunkHeight; y++) {
            level.setBlock(origin.above(y), logState, Block.UPDATE_ALL);
        }

        int canopyBase = trunkHeight - 2;
        int[] radii = this.tallCathedralFallback ? new int[]{3, 3, 2, 1} : new int[]{2, 3, 2, 1};
        for (int layer = 0; layer < radii.length; layer++) {
            int radius = radii[layer];
            int y = canopyBase + layer;
            for (int dx = -radius; dx <= radius; dx++) {
                for (int dz = -radius; dz <= radius; dz++) {
                    if (Math.abs(dx) == radius && Math.abs(dz) == radius && (layer == 0 || layer == radii.length - 1)) {
                        continue;
                    }
                    BlockPos leafPos = origin.offset(dx, y, dz);
                    if (level.getBlockState(leafPos).isAir() || level.getBlockState(leafPos).canBeReplaced()) {
                        level.setBlock(leafPos, leafState, Block.UPDATE_ALL);
                    }
                }
            }
        }
    }
}
