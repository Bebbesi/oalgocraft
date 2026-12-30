package com.latexcraft.v2.nature;

import com.latexcraft.v2.flora.LatexFloraSoils;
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
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Glossy obsidian-latex cave formation ({@code latexcraft:dripping_latex_stalactite}) supporting
 * both ceiling-hanging stalactites ({@code hanging=true}) and floor-standing stalagmites
 * ({@code hanging=false}).
 */
public class DrippingLatexStalactiteBlock extends Block {
    public static final BooleanProperty HANGING = BlockStateProperties.HANGING;

    private static final VoxelShape HANGING_SHAPE = Block.box(4.0, 2.0, 4.0, 12.0, 16.0, 12.0);
    private static final VoxelShape STANDING_SHAPE = Block.box(4.0, 0.0, 4.0, 12.0, 14.0, 12.0);
    private static final DustParticleOptions DRIP_PARTICLE = new DustParticleOptions(0x52205E, 0.55F);

    public DrippingLatexStalactiteBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any().setValue(HANGING, true));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(HANGING);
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
    protected boolean canSurvive(BlockState state, LevelReader level, BlockPos pos) {
        if (state.getValue(HANGING)) {
            BlockPos abovePos = pos.above();
            BlockState aboveState = level.getBlockState(abovePos);
            return (aboveState.is(this) && aboveState.getValue(HANGING))
                    || aboveState.isFaceSturdy(level, abovePos, Direction.DOWN);
        }
        BlockPos belowPos = pos.below();
        BlockState belowState = level.getBlockState(belowPos);
        return (belowState.is(this) && !belowState.getValue(HANGING))
                || LatexFloraSoils.isValidPropSupport(belowState, level, belowPos);
    }

    @Nullable
    @Override
    public BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        Direction clicked = context.getClickedFace();

        boolean preferHanging = clicked == Direction.DOWN
                || (clicked != Direction.UP && context.getClickLocation().y - pos.getY() > 0.5);
        BlockState primary = this.defaultBlockState().setValue(HANGING, preferHanging);
        if (primary.canSurvive(level, pos)) {
            return primary;
        }
        BlockState fallback = this.defaultBlockState().setValue(HANGING, !preferHanging);
        return fallback.canSurvive(level, pos) ? fallback : null;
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
        Direction supportDir = state.getValue(HANGING) ? Direction.UP : Direction.DOWN;
        if (direction == supportDir && !state.canSurvive(level, pos)) {
            return Blocks.AIR.defaultBlockState();
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (state.getValue(HANGING) && random.nextInt(14) == 0 && level.getBlockState(pos.below()).isAir()) {
            double x = pos.getX() + 0.44 + random.nextDouble() * 0.12;
            double y = pos.getY() + 0.12;
            double z = pos.getZ() + 0.44 + random.nextDouble() * 0.12;
            level.addParticle(DRIP_PARTICLE, x, y, z, 0.0, -0.06, 0.0);
        }
    }
}
