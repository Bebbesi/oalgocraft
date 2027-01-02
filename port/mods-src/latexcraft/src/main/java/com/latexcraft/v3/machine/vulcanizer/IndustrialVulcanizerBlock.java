package com.latexcraft.v3.machine.vulcanizer;

import com.latexcraft.machine.MachineRegistry;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Containers;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.item.BucketItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.BaseEntityBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.HorizontalDirectionalBlock;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityTicker;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.transfer.fluid.FluidUtil;
import org.jspecify.annotations.Nullable;

/**
 * V3 Industrial Vulcanizer block ({@code latexcraft:industrial_vulcanizer}).
 *
 * <p>Heavy pressurized autoclave workstation supporting right-click liquid/molten latex container
 * fill &amp; drain, subtle non-spammy curing steam wisps, and comparator output.
 */
public final class IndustrialVulcanizerBlock extends BaseEntityBlock {
    public static final EnumProperty<Direction> FACING = HorizontalDirectionalBlock.FACING;
    public static final BooleanProperty LIT = BlockStateProperties.LIT;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(0.0, 0.0, 0.0, 16.0, 2.0, 16.0),
            Block.box(0.5, 2.0, 0.5, 15.5, 14.0, 15.5),
            Block.box(1.5, 14.0, 1.5, 14.5, 16.0, 14.5)
    );

    private static final ThreadLocal<BlockPos.MutableBlockPos> ANIMATE_ABOVE_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    public IndustrialVulcanizerBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(LIT, false));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, LIT);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
    }

    @Override
    public BlockState getStateForPlacement(BlockPlaceContext context) {
        return this.defaultBlockState().setValue(FACING, context.getHorizontalDirection().getOpposite());
    }

    @Override
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return state.setValue(FACING, rotation.rotate(state.getValue(FACING)));
    }

    @Override
    protected BlockState mirror(BlockState state, Mirror mirror) {
        return this.rotate(state, mirror.getRotation(state.getValue(FACING)));
    }

    @Override
    public @Nullable BlockEntity newBlockEntity(BlockPos pos, BlockState state) {
        return new IndustrialVulcanizerBlockEntity(pos, state);
    }

    @Override
    public <T extends BlockEntity> @Nullable BlockEntityTicker<T> getTicker(
            Level level, BlockState state, BlockEntityType<T> blockEntityType
    ) {
        if (level instanceof ServerLevel serverLevel) {
            return createTickerHelper(
                    blockEntityType,
                    ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZER_BE.get(),
                    (lvl, pos, blockState, be) ->
                            IndustrialVulcanizerBlockEntity.serverTick(serverLevel, pos, blockState, be)
            );
        }
        return null;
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
        if (!(level.getBlockEntity(pos) instanceof IndustrialVulcanizerBlockEntity vulcanizer)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }

        // Direct raw latex bottle fill (+250 mB)
        if (MachineRegistry.RAW_LATEX_BOTTLE.isBound() && stack.is(MachineRegistry.RAW_LATEX_BOTTLE.get())) {
            if (!level.isClientSide() && vulcanizer.tryInsertBottleLatex()) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    ItemStack glassBottle = new ItemStack(Items.GLASS_BOTTLE);
                    if (!player.getInventory().add(glassBottle)) {
                        Containers.dropItemStack(level, player.getX(), player.getY(), player.getZ(), glassBottle);
                    }
                }
                level.playSound(null, pos, SoundEvents.BOTTLE_EMPTY, SoundSource.BLOCKS, 0.55F, 1.0F);
                return InteractionResult.SUCCESS;
            }
            return InteractionResult.CONSUME;
        }

        // Direct glass bottle drain (-250 mB cold latex)
        if (stack.is(Items.GLASS_BOTTLE)
                && vulcanizer.getFluidAmountMb() >= IndustrialVulcanizerLogic.BOTTLE_LATEX_MB
                && vulcanizer.getFluidKind() != IndustrialVulcanizerLogic.FLUID_KIND_MOLTEN_LATEX
                && MachineRegistry.RAW_LATEX_BOTTLE.isBound()) {
            if (!level.isClientSide() && vulcanizer.tryExtractBottleLatex()) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    ItemStack filled = new ItemStack(MachineRegistry.RAW_LATEX_BOTTLE.get());
                    if (!player.getInventory().add(filled)) {
                        Containers.dropItemStack(level, player.getX(), player.getY(), player.getZ(), filled);
                    }
                }
                level.playSound(null, pos, SoundEvents.BOTTLE_FILL, SoundSource.BLOCKS, 0.55F, 1.0F);
                return InteractionResult.SUCCESS;
            }
            return level.isClientSide() ? InteractionResult.SUCCESS : InteractionResult.CONSUME;
        }

        // Standard NeoForge 26.4 fluid container interaction (liquid latex, molten latex, IF latex buckets/tanks)
        if (!stack.isEmpty()
                && FluidUtil.interactWithFluidHandler(player, hand, level, pos, hitResult.getDirection(), null)) {
            return InteractionResult.SUCCESS;
        }
        if (stack.getItem() instanceof BucketItem bucketItem
                && IndustrialVulcanizerBlockEntity.isAcceptedFluid(bucketItem.getContent())) {
            return InteractionResult.CONSUME;
        }

        return InteractionResult.TRY_WITH_EMPTY_HAND;
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state, Level level, BlockPos pos, Player player, BlockHitResult hitResult
    ) {
        if (!level.isClientSide() && level.getBlockEntity(pos) instanceof IndustrialVulcanizerBlockEntity vulcanizer) {
            player.openMenu(vulcanizer);
        }
        return InteractionResult.SUCCESS;
    }

    @Override
    protected void affectNeighborsAfterRemoval(
            BlockState state, ServerLevel level, BlockPos pos, boolean movedByPiston
    ) {
        Containers.updateNeighboursAfterDestroy(state, level, pos);
    }

    @Override
    protected boolean hasAnalogOutputSignal(BlockState state) {
        return true;
    }

    @Override
    protected int getAnalogOutputSignal(BlockState state, Level level, BlockPos pos, Direction direction) {
        return AbstractContainerMenu.getRedstoneSignalFromBlockEntity(level.getBlockEntity(pos));
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (!state.getValue(LIT)) {
            return;
        }
        double cx = pos.getX() + 0.5;
        double cy = pos.getY();
        double cz = pos.getZ() + 0.5;

        // Subtle, non-spammy steam release puff from top pressure relief manifold
        Direction facing = state.getValue(FACING);
        double stepX = facing.getStepX();
        double stepZ = facing.getStepZ();

        if (random.nextDouble() < 0.35) {
            BlockPos.MutableBlockPos above = ANIMATE_ABOVE_CURSOR.get().set(pos.getX(), pos.getY() + 1, pos.getZ());
            if (level.isEmptyBlock(above)) {
                double ventX = cx - stepX * 0.18 + (random.nextDouble() - 0.5) * 0.18;
                double ventZ = cz - stepZ * 0.18 + (random.nextDouble() - 0.5) * 0.18;
                level.addParticle(
                        ParticleTypes.CAMPFIRE_COSY_SMOKE,
                        ventX,
                        cy + 1.04,
                        ventZ,
                        0.0,
                        0.026 + random.nextDouble() * 0.010,
                        0.0
                );
            }
        }

        // Gentle front autoclave heat shimmer / curing ember spark
        if (random.nextDouble() < 0.25) {
            Direction.Axis axis = facing.getAxis();
            double lateral = (random.nextDouble() - 0.5) * 0.38;
            double frontDx = axis == Direction.Axis.X ? stepX * 0.52 : lateral;
            double frontDz = axis == Direction.Axis.Z ? stepZ * 0.52 : lateral;
            level.addParticle(
                    ParticleTypes.SMALL_FLAME,
                    cx + frontDx,
                    cy + 0.34 + random.nextDouble() * 0.22,
                    cz + frontDz,
                    stepX * 0.004,
                    0.008 + random.nextDouble() * 0.006,
                    stepZ * 0.004
            );
        }

        // Rare subtle steam whisper (never loud or spammy)
        if (random.nextDouble() < 0.04
                && LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                        level, pos, 3,
                        LatexSoundThrottle.CHANNEL_MACHINE_AMBIENT,
                        LatexSoundThrottle.MACHINE_AMBIENT_COOLDOWN_TICKS)) {
            level.playLocalSound(
                    cx, cy + 0.85, cz,
                    SoundEvents.FIRE_EXTINGUISH,
                    SoundSource.BLOCKS,
                    0.08F,
                    1.55F + random.nextFloat() * 0.25F,
                    false
            );
        }
    }
}
