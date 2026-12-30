package com.latexcraft.v2.nature;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.tags.BlockTags;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Horizontal trunk- and wall-attached glowing bracket fungus
 * ({@code latexcraft:bioluminescent_shelf_fungus}).
 *
 * <p>Uses standard horizontal wall facing: {@code facing=north} mounts against the south (+Z)
 * supporting trunk or wall face and projects northward (-Z).
 */
public class BioluminescentShelfFungusBlock extends Block {
    public static final int LIGHT_LEVEL = 10;
    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;

    private static final VoxelShape SHAPE_NORTH = Block.box(2.0, 3.0, 9.0, 14.0, 13.0, 16.0);
    private static final VoxelShape SHAPE_SOUTH = Block.box(2.0, 3.0, 0.0, 14.0, 13.0, 7.0);
    private static final VoxelShape SHAPE_WEST = Block.box(9.0, 3.0, 2.0, 16.0, 13.0, 14.0);
    private static final VoxelShape SHAPE_EAST = Block.box(0.0, 3.0, 2.0, 7.0, 13.0, 14.0);

    private static final DustParticleOptions SPORE_GLOW = new DustParticleOptions(0xFF78C8, 0.62F);

    public BioluminescentShelfFungusBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any().setValue(FACING, Direction.NORTH));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return switch (state.getValue(FACING)) {
            case SOUTH -> SHAPE_SOUTH;
            case WEST -> SHAPE_WEST;
            case EAST -> SHAPE_EAST;
            default -> SHAPE_NORTH;
        };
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
        Direction facing = state.getValue(FACING);
        BlockPos supportPos = pos.relative(facing.getOpposite());
        if (level.isOutsideBuildHeight(supportPos)) {
            return false;
        }
        BlockState support = level.getBlockState(supportPos);
        return support.is(BlockTags.LOGS) || support.isFaceSturdy(level, supportPos, facing);
    }

    @Nullable
    @Override
    public BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        Direction clicked = context.getClickedFace();
        if (clicked.getAxis().isHorizontal()) {
            BlockState candidate = this.defaultBlockState().setValue(FACING, clicked);
            if (candidate.canSurvive(level, pos)) {
                return candidate;
            }
        }
        for (Direction dir : context.getNearestLookingDirections()) {
            if (dir.getAxis().isHorizontal()) {
                BlockState candidate = this.defaultBlockState().setValue(FACING, dir.getOpposite());
                if (candidate.canSurvive(level, pos)) {
                    return candidate;
                }
            }
        }
        return null;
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
        if (direction == state.getValue(FACING).getOpposite() && !state.canSurvive(level, pos)) {
            return Blocks.AIR.defaultBlockState();
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return state.setValue(FACING, rotation.rotate(state.getValue(FACING)));
    }

    @Override
    protected BlockState mirror(BlockState state, Mirror mirror) {
        return state.rotate(mirror.getRotation(state.getValue(FACING)));
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(16) == 0) {
            double x = pos.getX() + 0.25 + random.nextDouble() * 0.50;
            double y = pos.getY() + 0.35 + random.nextDouble() * 0.35;
            double z = pos.getZ() + 0.25 + random.nextDouble() * 0.50;
            level.addParticle(SPORE_GLOW, x, y, z, 0.0, 0.012, 0.0);
        }
    }
}
