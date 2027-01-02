package com.latexcraft.v3.blocks.geology;

import com.latexcraft.v2.nature.LatexFluidLoggable;
import java.util.function.Supplier;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import org.jetbrains.annotations.Nullable;

/**
 * Geode budding core block that organically sprouts and matures crystal buds
 * ({@code small_bud -> medium_cluster -> large_cluster}) on any of its six adjacent air or
 * fluid-logged faces during {@link #randomTick}.
 */
public class BuddingGemCoreBlock extends Block {

    public static final int GROWTH_CHANCE = 5;
    private static final Direction[] DIRECTIONS = Direction.values();

    private final Supplier<? extends DirectionalCrystalClusterBlock> smallBud;
    private final Supplier<? extends DirectionalCrystalClusterBlock> mediumCluster;
    private final Supplier<? extends DirectionalCrystalClusterBlock> largeCluster;
    private final @Nullable DustParticleOptions resonanceParticle;

    public BuddingGemCoreBlock(
            Supplier<? extends DirectionalCrystalClusterBlock> smallBud,
            Supplier<? extends DirectionalCrystalClusterBlock> mediumCluster,
            Supplier<? extends DirectionalCrystalClusterBlock> largeCluster,
            int resonanceRgb,
            BlockBehaviour.Properties properties
    ) {
        super(properties);
        this.smallBud = smallBud;
        this.mediumCluster = mediumCluster;
        this.largeCluster = largeCluster;
        this.resonanceParticle = resonanceRgb > 0 ? new DustParticleOptions(resonanceRgb, 0.55F) : null;
    }

    @Override
    protected boolean isRandomlyTicking(BlockState state) {
        return true;
    }

    @Override
    protected void randomTick(BlockState state, ServerLevel level, BlockPos pos, RandomSource random) {
        if (random.nextInt(GROWTH_CHANCE) != 0) {
            return;
        }
        Direction dir = DIRECTIONS[random.nextInt(DIRECTIONS.length)];
        BlockPos targetPos = pos.relative(dir);
        if (level.isOutsideBuildHeight(targetPos) || !level.isLoaded(targetPos)) {
            return;
        }

        BlockState existing = level.getBlockState(targetPos);
        DirectionalCrystalClusterBlock small = this.smallBud.get();
        DirectionalCrystalClusterBlock medium = this.mediumCluster.get();
        DirectionalCrystalClusterBlock large = this.largeCluster.get();

        DirectionalCrystalClusterBlock nextStage = null;
        if (canSproutInto(existing)) {
            nextStage = small;
        } else if (existing.is(small) && existing.getValue(DirectionalCrystalClusterBlock.FACING) == dir) {
            nextStage = medium;
        } else if (existing.is(medium) && existing.getValue(DirectionalCrystalClusterBlock.FACING) == dir) {
            nextStage = large;
        }

        if (nextStage != null) {
            FluidState fluid = level.getFluidState(targetPos);
            BlockState grown = LatexFluidLoggable.applyFluidState(
                    nextStage.defaultBlockState().setValue(DirectionalCrystalClusterBlock.FACING, dir),
                    fluid
            );
            level.setBlockAndUpdate(targetPos, grown);
        }
    }

    /** Pure predicate helper (also unit-testable) for valid empty or source-fluid growth spaces. */
    public static boolean canSproutInto(BlockState existing) {
        if (existing.isAir()) {
            return true;
        }
        FluidState fluid = existing.getFluidState();
        return !fluid.isEmpty() && LatexFluidLoggable.isSupportedSourceFluid(fluid) && existing.canBeReplaced();
    }

    private static final ThreadLocal<BlockPos.MutableBlockPos> ANIMATE_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (this.resonanceParticle == null || random.nextInt(14) != 0) {
            return;
        }
        Direction dir = DIRECTIONS[random.nextInt(DIRECTIONS.length)];
        BlockPos.MutableBlockPos adj = ANIMATE_CURSOR.get().setWithOffset(pos, dir);
        if (!level.isLoaded(adj) || level.getBlockState(adj).isSolidRender()) {
            return;
        }
        double x = pos.getX() + 0.5 + dir.getStepX() * 0.55 + (random.nextDouble() - 0.5) * 0.45;
        double y = pos.getY() + 0.5 + dir.getStepY() * 0.55 + (random.nextDouble() - 0.5) * 0.45;
        double z = pos.getZ() + 0.5 + dir.getStepZ() * 0.55 + (random.nextDouble() - 0.5) * 0.45;
        level.addParticle(this.resonanceParticle, x, y, z, 0.0, 0.015, 0.0);
    }
}
