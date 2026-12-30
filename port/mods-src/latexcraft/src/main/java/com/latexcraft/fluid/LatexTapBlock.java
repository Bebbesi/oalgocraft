package com.latexcraft.fluid;

import com.latexcraft.ModSounds;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.BlockTags;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemUtils;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.EntityBlock;
import net.minecraft.world.level.block.HorizontalDirectionalBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityTicker;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.IntegerProperty;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jspecify.annotations.Nullable;

/**
 * Horizontal tree-tapping spout ({@code latexcraft:latex_tap}) that mounts on any
 * {@code #minecraft:logs} block.
 *
 * <p>Slowly extracts liquid latex into a {@link LatexVatBlock} (or compatible fluid handler) below,
 * or fills its own 250 mB spout cup so players can collect {@code latexcraft:raw_latex_bottle} with
 * an empty glass bottle.
 */
public class LatexTapBlock extends HorizontalDirectionalBlock implements EntityBlock {
    public static final IntegerProperty FILL = IntegerProperty.create("fill", 0, FluidMath.MAX_TAP_FILL_STAGE);
    public static final BooleanProperty DRIPPING = BooleanProperty.create("dripping");

    private static final VoxelShape SHAPE_NORTH = Block.box(5.0, 4.0, 7.0, 11.0, 11.0, 16.0);
    private static final VoxelShape SHAPE_SOUTH = Block.box(5.0, 4.0, 0.0, 11.0, 11.0, 9.0);
    private static final VoxelShape SHAPE_WEST = Block.box(7.0, 4.0, 5.0, 16.0, 11.0, 11.0);
    private static final VoxelShape SHAPE_EAST = Block.box(0.0, 4.0, 5.0, 9.0, 11.0, 11.0);

    private static final DustParticleOptions DRIP_PARTICLE =
            new DustParticleOptions(LiquidLatexFluidType.CREAMY_TINT_RGB, 0.7f);

    public LatexTapBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(
                this.stateDefinition.any()
                        .setValue(FACING, Direction.NORTH)
                        .setValue(FILL, 0)
                        .setValue(DRIPPING, false)
        );
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, FILL, DRIPPING);
    }

    @Override
    protected boolean canSurvive(BlockState state, LevelReader level, BlockPos pos) {
        Direction facing = state.getValue(FACING);
        BlockPos attachedPos = pos.relative(facing.getOpposite());
        return isValidLog(level.getBlockState(attachedPos));
    }

    @Nullable
    @Override
    public BlockState getStateForPlacement(BlockPlaceContext context) {
        LevelReader level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        Direction clicked = context.getClickedFace();

        if (clicked.getAxis().isHorizontal()) {
            BlockState candidate = this.defaultBlockState().setValue(FACING, clicked);
            if (canSurvive(candidate, level, pos)) {
                return candidate;
            }
        }

        // Fallback: attach to whichever horizontal neighbor is a valid log (preferring facing player).
        Direction preferred = context.getHorizontalDirection().getOpposite();
        BlockState preferredState = this.defaultBlockState().setValue(FACING, preferred);
        if (canSurvive(preferredState, level, pos)) {
            return preferredState;
        }
        for (Direction dir : Direction.Plane.HORIZONTAL) {
            BlockState candidate = this.defaultBlockState().setValue(FACING, dir);
            if (canSurvive(candidate, level, pos)) {
                return candidate;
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
        if (direction == state.getValue(FACING).getOpposite() && !canSurvive(state, level, pos)) {
            return Blocks.AIR.defaultBlockState();
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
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
    protected InteractionResult useItemOn(
            ItemStack stack,
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            InteractionHand hand,
            BlockHitResult hitResult
    ) {
        if (!stack.is(Items.GLASS_BOTTLE)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }

        if (!(level.getBlockEntity(pos) instanceof LatexTapBlockEntity tap)) {
            return InteractionResult.PASS;
        }

        Optional<Item> rawBottleOpt = BuiltInRegistries.ITEM.getOptional(FluidRegistry.RAW_LATEX_BOTTLE_ID);
        if (rawBottleOpt.isEmpty()) {
            return InteractionResult.PASS;
        }

        if (level.isClientSide()) {
            return state.getValue(FILL) >= FluidMath.MAX_TAP_FILL_STAGE
                    ? InteractionResult.SUCCESS
                    : InteractionResult.PASS;
        }

        if (!tap.canFillBottle()) {
            return InteractionResult.PASS;
        }

        int drained = tap.extractFromBuffer(FluidMath.BOTTLE_VOLUME_MB, false);
        if (drained < FluidMath.BOTTLE_VOLUME_MB) {
            return InteractionResult.PASS;
        }

        ItemStack filled = new ItemStack(rawBottleOpt.get());
        player.setItemInHand(hand, ItemUtils.createFilledResult(stack, player, filled));
        level.playSound(null, pos, SoundEvents.BOTTLE_FILL, SoundSource.BLOCKS, 0.85f, 0.95f);
        level.playSound(null, pos, ModSounds.GOO_SQUELCH.get(), SoundSource.BLOCKS, 0.35f, 1.25f);
        return InteractionResult.SUCCESS_SERVER;
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        boolean dripping = state.getValue(DRIPPING);
        int fill = state.getValue(FILL);
        if (!dripping && fill <= 0) {
            return;
        }

        // Drip more frequently when ready to bottle or actively flowing.
        int chance = fill >= FluidMath.MAX_TAP_FILL_STAGE ? 4 : (dripping ? 7 : 12);
        if (random.nextInt(chance) != 0) {
            return;
        }

        double tipX = pos.getX() + 0.5 + (random.nextDouble() - 0.5) * 0.025;
        double tipY = pos.getY() + 0.24;
        double tipZ = pos.getZ() + 0.5 + (random.nextDouble() - 0.5) * 0.025;
        level.addParticle(DRIP_PARTICLE, tipX, tipY, tipZ, 0.0, -0.08, 0.0);
    }

    @Override
    protected void affectNeighborsAfterRemoval(
            BlockState state, ServerLevel level, BlockPos pos, boolean movedByPiston
    ) {
        super.affectNeighborsAfterRemoval(state, level, pos, movedByPiston);
        level.updateNeighbourForOutputSignal(pos, state.getBlock());
    }

    @Override
    protected boolean hasAnalogOutputSignal(BlockState state) {
        return true;
    }

    @Override
    protected int getAnalogOutputSignal(BlockState state, Level level, BlockPos pos, Direction direction) {
        if (level.getBlockEntity(pos) instanceof LatexTapBlockEntity tap) {
            return tap.getComparatorSignal();
        }
        return 0;
    }

    @Nullable
    @Override
    public BlockEntity newBlockEntity(BlockPos pos, BlockState state) {
        return new LatexTapBlockEntity(pos, state);
    }

    @Nullable
    @Override
    public <T extends BlockEntity> BlockEntityTicker<T> getTicker(
            Level level,
            BlockState state,
            BlockEntityType<T> blockEntityType
    ) {
        if (level.isClientSide() || blockEntityType != FluidRegistry.LATEX_TAP_BE.get()) {
            return null;
        }
        return (lvl, pos, blockState, be) -> {
            if (be instanceof LatexTapBlockEntity tap) {
                LatexTapBlockEntity.serverTick(lvl, pos, blockState, tap);
            }
        };
    }

    /** Returns {@code true} if {@code state} is a valid log block that a tap can extract from. */
    public static boolean isValidLog(BlockState state) {
        return state.is(BlockTags.LOGS);
    }
}
