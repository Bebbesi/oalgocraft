package com.latexcraft.v2.decor;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Sculpted 3D waterloggable bioluminescent hanging/standing lantern
 * ({@code latexcraft:bioluminescent_hanging_lantern}, light level {@code 15}).
 *
 * <p>Automatically switches between ceiling-hung chain posture ({@code hanging=true}) and
 * standing pedestal posture ({@code hanging=false}) on placement, works both dry and submerged,
 * and emits zero-GC cyan/violet bioluminescent motes.
 */
public class BioluminescentHangingLanternBlock extends Block implements SimpleWaterloggedBlock {
    public static final int LIGHT_LEVEL = 15;
    public static final BooleanProperty HANGING = BlockStateProperties.HANGING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    private static final VoxelShape STANDING_SHAPE = Block.box(4.0, 0.0, 4.0, 12.0, 13.0, 12.0);
    private static final VoxelShape HANGING_SHAPE = Block.box(4.0, 2.0, 4.0, 12.0, 16.0, 12.0);

    private static final DustParticleOptions BIOLUM_CYAN_MOTE = new DustParticleOptions(0x36D8E4, 0.68F);
    private static final DustParticleOptions BIOLUM_VIOLET_MOTE = new DustParticleOptions(0xA44EE4, 0.62F);

    public BioluminescentHangingLanternBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(HANGING, Boolean.FALSE)
                .setValue(WATERLOGGED, Boolean.FALSE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(HANGING, WATERLOGGED);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        boolean hang = context.getClickedFace() == Direction.DOWN;
        if (!hang && context.getClickedFace() != Direction.UP) {
            Level level = context.getLevel();
            BlockPos above = context.getClickedPos().above();
            BlockPos below = context.getClickedPos().below();
            boolean ceilingSolid = !level.isOutsideBuildHeight(above)
                    && level.getBlockState(above).isFaceSturdy(level, above, Direction.DOWN);
            boolean floorSolid = !level.isOutsideBuildHeight(below)
                    && level.getBlockState(below).isFaceSturdy(level, below, Direction.UP);
            hang = ceilingSolid && !floorSolid;
        }
        return this.defaultBlockState()
                .setValue(HANGING, hang)
                .setValue(WATERLOGGED, fluid.isSourceOfType(Fluids.WATER));
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return state.getValue(HANGING) ? HANGING_SHAPE : STANDING_SHAPE;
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
    protected FluidState getFluidState(BlockState state) {
        return state.getValue(WATERLOGGED) ? Fluids.WATER.getSource() : super.getFluidState(state);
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
        if (state.getValue(WATERLOGGED)) {
            scheduledTickAccess.scheduleTick(pos, Fluids.WATER, Fluids.WATER.getTickDelay(level));
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType type) {
        return false;
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        double baseY = state.getValue(HANGING) ? 0.42 : 0.34;
        if (random.nextInt(5) == 0) {
            double x = pos.getX() + 0.32 + random.nextDouble() * 0.36;
            double y = pos.getY() + baseY + random.nextDouble() * 0.24;
            double z = pos.getZ() + 0.32 + random.nextDouble() * 0.36;
            level.addParticle(
                    random.nextBoolean() ? BIOLUM_CYAN_MOTE : BIOLUM_VIOLET_MOTE,
                    x, y, z, 0.0, 0.018, 0.0);
        }
        if (!state.getValue(WATERLOGGED) && random.nextInt(16) == 0) {
            double x = pos.getX() + 0.36 + random.nextDouble() * 0.28;
            double y = pos.getY() + baseY + 0.16;
            double z = pos.getZ() + 0.36 + random.nextDouble() * 0.28;
            level.addParticle(ParticleTypes.END_ROD, x, y, z, 0.0, 0.014, 0.0);
        }
    }
}
