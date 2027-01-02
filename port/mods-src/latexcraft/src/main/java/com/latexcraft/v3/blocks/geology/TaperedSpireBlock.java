package com.latexcraft.v3.blocks.geology;

import com.latexcraft.v2.flora.LatexFloraSoils;
import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v2.nature.SubmergedLatexFluid;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Non-occluding sculpted 3D tapered rock pinnacle, spire base/shaft/tip, molten-vein spike,
 * crystal-crowned pinnacle, or twisted basalt fang.
 *
 * <p>Implements {@link LatexFluidLoggable} so submerged shoreline and abyssal spires never produce
 * air-pocket boxes. Supports vertical stacking across any {@code TaperedSpireBlock} or sturdy
 * volcanic/latex rock face.
 */
public class TaperedSpireBlock extends Block implements LatexFluidLoggable {

    public static final BooleanProperty WATERLOGGED = LatexFluidLoggable.WATERLOGGED;
    public static final EnumProperty<SubmergedLatexFluid> LATEX_FLUID = LatexFluidLoggable.LATEX_FLUID;

    private final VoxelShape shape;
    private final @Nullable DustParticleOptions emissiveParticle;
    private final int particleRarity;

    public TaperedSpireBlock(
            VoxelShape shape,
            int emissiveRgb,
            int particleRarity,
            BlockBehaviour.Properties properties
    ) {
        super(properties);
        this.shape = shape;
        this.emissiveParticle = emissiveRgb > 0 ? new DustParticleOptions(emissiveRgb, 0.65F) : null;
        this.particleRarity = Math.max(4, particleRarity);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(WATERLOGGED, false)
                .setValue(LATEX_FLUID, SubmergedLatexFluid.NONE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(WATERLOGGED, LATEX_FLUID);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return this.shape;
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
    protected boolean canSurvive(BlockState state, LevelReader level, BlockPos pos) {
        BlockPos belowPos = pos.below();
        if (level.isOutsideBuildHeight(belowPos)) {
            return false;
        }
        BlockState below = level.getBlockState(belowPos);
        if (below.getBlock() instanceof TaperedSpireBlock
                || below.getBlock() instanceof ThermalVentSpireBlock
                || below.getBlock() instanceof PointedStalactiteBlock) {
            return true;
        }
        return LatexFloraSoils.isValidPropSupport(below, level, belowPos)
                || below.isFaceSturdy(level, belowPos, Direction.UP);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        BlockState candidate = LatexFluidLoggable.applyFluidState(this.defaultBlockState(), level.getFluidState(pos));
        return candidate.canSurvive(level, pos) ? candidate : null;
    }

    @Override
    protected FluidState getFluidState(BlockState state) {
        return LatexFluidLoggable.resolveFluidState(state);
    }

    @Override
    protected BlockState updateShape(
            BlockState state,
            LevelReader level,
            ScheduledTickAccess scheduledTickAccess,
            BlockPos pos,
            Direction direction,
            BlockPos neighborPos,
            BlockState neighborState,
            RandomSource random
    ) {
        LatexFluidLoggable.scheduleLoggedFluidTick(state, level, scheduledTickAccess, pos);
        if (direction == Direction.DOWN && !state.canSurvive(level, pos)) {
            return LatexFluidLoggable.getReplacementStateOnBreak(state);
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (this.emissiveParticle == null || random.nextInt(this.particleRarity) != 0) {
            return;
        }
        double x = pos.getX() + 0.30 + random.nextDouble() * 0.40;
        double y = pos.getY() + 0.55 + random.nextDouble() * 0.42;
        double z = pos.getZ() + 0.30 + random.nextDouble() * 0.40;
        level.addParticle(this.emissiveParticle, x, y, z, 0.0, 0.022, 0.0);
    }
}
