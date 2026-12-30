package com.latexcraft.block;

import java.util.function.BiConsumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelAccessor;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Polished steel-and-latex anchor post topped with a heavy D-ring for tethering leashed players or mobs.
 *
 * <p>Exposes {@link #getAnchorPosition(BlockPos)} for {@code LatexLeashRenderer} and optional
 * interaction/removal hooks for {@code com.latexcraft.leash} while always allowing
 * {@code LatexLeashItem.useOn} to receive right-click interactions cleanly.
 */
public class TetherPostBlock extends Block implements SimpleWaterloggedBlock {
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    /** World-space offset from block origin to the center of the top steel D-ring. */
    public static final double ANCHOR_OFFSET_X = BlockTrapMath.TETHER_ANCHOR_OFFSET_X;
    public static final double ANCHOR_OFFSET_Y = BlockTrapMath.TETHER_ANCHOR_OFFSET_Y;
    public static final double ANCHOR_OFFSET_Z = BlockTrapMath.TETHER_ANCHOR_OFFSET_Z;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(4.0, 0.0, 4.0, 12.0, 2.0, 12.0),   // Weighted floor flange
            Block.box(6.0, 2.0, 6.0, 10.0, 13.0, 10.0),  // Glossy latex-wrapped steel shaft
            Block.box(5.0, 13.0, 5.0, 11.0, 16.0, 11.0)  // Top cap & steel D-ring housing
    );
    private static final VoxelShape COLLISION_SHAPE = Block.box(5.0, 0.0, 5.0, 11.0, 16.0, 11.0);

    private static volatile TetherInteractHandler interactHandler;
    private static volatile BiConsumer<LevelAccessor, BlockPos> removedHandler;

    public TetherPostBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any().setValue(WATERLOGGED, false));
    }

    /**
     * Optional callback interface wired by {@code com.latexcraft.leash} for empty-hand or item
     * interactions on a {@link TetherPostBlock}.
     */
    @FunctionalInterface
    public interface TetherInteractHandler {
        InteractionResult onInteract(
                BlockState state,
                Level level,
                BlockPos pos,
                Player player,
                InteractionHand hand,
                ItemStack heldStack,
                BlockHitResult hitResult
        );
    }

    /** Registers an optional interaction handler from {@code com.latexcraft.leash}. */
    public static void setInteractHandler(TetherInteractHandler handler) {
        interactHandler = handler;
    }

    /** Registers an optional block-break listener from {@code com.latexcraft.leash}. */
    public static void setRemovedHandler(BiConsumer<LevelAccessor, BlockPos> handler) {
        removedHandler = handler;
    }

    /**
     * Returns the exact world-space coordinate of this post's top D-ring anchor for leash physics and rendering.
     */
    public static Vec3 getAnchorPosition(BlockPos pos) {
        return new Vec3(
                pos.getX() + ANCHOR_OFFSET_X,
                pos.getY() + ANCHOR_OFFSET_Y,
                pos.getZ() + ANCHOR_OFFSET_Z
        );
    }

    /** Returns {@code true} if the given block state is a {@link TetherPostBlock}. */
    public static boolean isTetherPost(BlockState state) {
        return state != null && state.getBlock() instanceof TetherPostBlock;
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(WATERLOGGED);
    }

    @Override
    public BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluidState = context.getClickedFluidState();
        return this.defaultBlockState().setValue(WATERLOGGED, fluidState.isSourceOfType(Fluids.WATER));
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
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
    }

    @Override
    protected VoxelShape getCollisionShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return COLLISION_SHAPE;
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
    protected InteractionResult useItemOn(
            ItemStack stack,
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            InteractionHand hand,
            BlockHitResult hitResult
    ) {
        TetherInteractHandler handler = interactHandler;
        if (handler != null) {
            InteractionResult result = handler.onInteract(state, level, pos, player, hand, stack, hitResult);
            if (result != null && result != InteractionResult.PASS) {
                return result;
            }
        }
        // Always defer so LatexLeashItem.useOn receives the click cleanly.
        return InteractionResult.TRY_WITH_EMPTY_HAND;
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        TetherInteractHandler handler = interactHandler;
        if (handler != null) {
            InteractionResult result = handler.onInteract(
                    state,
                    level,
                    pos,
                    player,
                    InteractionHand.MAIN_HAND,
                    ItemStack.EMPTY,
                    hitResult
            );
            if (result != null && result != InteractionResult.PASS) {
                return result;
            }
        }
        return InteractionResult.PASS;
    }

    @Override
    public void destroy(LevelAccessor level, BlockPos pos, BlockState state) {
        super.destroy(level, pos, state);
        BiConsumer<LevelAccessor, BlockPos> listener = removedHandler;
        if (listener != null) {
            listener.accept(level, pos);
        }
    }

    @Override
    protected void affectNeighborsAfterRemoval(
            BlockState state,
            ServerLevel level,
            BlockPos pos,
            boolean movedByPiston
    ) {
        BiConsumer<LevelAccessor, BlockPos> listener = removedHandler;
        if (listener != null) {
            listener.accept(level, pos);
        }
        super.affectNeighborsAfterRemoval(state, level, pos, movedByPiston);
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType pathComputationType) {
        return false;
    }
}
