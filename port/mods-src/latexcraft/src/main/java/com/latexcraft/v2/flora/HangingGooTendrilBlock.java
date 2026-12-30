package com.latexcraft.v2.flora;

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
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Translucent-tipped hanging goo vine ({@code latexcraft:hanging_goo_tendril}) draping from giant
 * Latex Dimension tree canopies and cave ceilings.
 *
 * <p>Uses {@link #TIP} ({@code tip=true} for the glowing bulbous terminal drop, {@code tip=false}
 * for upper curtain strands) and updates automatically when tendrils are extended or trimmed.
 */
public class HangingGooTendrilBlock extends Block {
    public static final BooleanProperty TIP = BooleanProperty.create("tip");

    private static final VoxelShape BODY_SHAPE = Block.box(3.0, 0.0, 3.0, 13.0, 16.0, 13.0);
    private static final VoxelShape TIP_SHAPE = Block.box(3.5, 2.0, 3.5, 12.5, 16.0, 12.5);
    private static final DustParticleOptions DRIP_PARTICLE = new DustParticleOptions(0xD86AA8, 0.65f);

    public HangingGooTendrilBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any().setValue(TIP, true));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(TIP);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return state.getValue(TIP) ? TIP_SHAPE : BODY_SHAPE;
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
        BlockPos abovePos = pos.above();
        if (level.isOutsideBuildHeight(abovePos)) {
            return false;
        }
        return LatexFloraSoils.canSupportHangingTendril(level.getBlockState(abovePos), level, abovePos);
    }

    @Nullable
    @Override
    public BlockState getStateForPlacement(BlockPlaceContext context) {
        BlockPos pos = context.getClickedPos();
        Level level = context.getLevel();
        BlockState candidate = this.defaultBlockState()
                .setValue(TIP, !level.getBlockState(pos.below()).is(this));
        return candidate.canSurvive(level, pos) ? candidate : null;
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
        if (direction == Direction.UP && !state.canSurvive(level, pos)) {
            return Blocks.AIR.defaultBlockState();
        }
        if (direction == Direction.DOWN) {
            boolean isTip = !neighborState.is(this);
            if (state.getValue(TIP) != isTip) {
                return state.setValue(TIP, isTip);
            }
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (state.getValue(TIP) && random.nextInt(16) == 0 && level.getBlockState(pos.below()).isAir()) {
            double x = pos.getX() + 0.35 + random.nextDouble() * 0.3;
            double y = pos.getY() + 0.12;
            double z = pos.getZ() + 0.35 + random.nextDouble() * 0.3;
            level.addParticle(DRIP_PARTICLE, x, y, z, 0.0, -0.05, 0.0);
        }
    }
}
