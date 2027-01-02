package com.latexcraft.v3.machine.foundry;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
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
 * High-pressure hydraulic roller press block for the <strong>Steel-Rubber Laminator</strong>
 * ({@code latexcraft:steel_rubber_laminator}).
 *
 * <p>Supports direct right-click filling/draining of the 4,000 mB liquid-latex bonding adhesive
 * tank via {@code raw_latex_bottle}, empty bottles, liquid latex buckets, or NeoForge fluid
 * containers; otherwise opens the hydraulic press menu.
 */
public final class SteelLaminatorBlock extends BaseEntityBlock {
    public static final EnumProperty<Direction> FACING = HorizontalDirectionalBlock.FACING;
    public static final BooleanProperty LIT = BlockStateProperties.LIT;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(0.0, 0.0, 0.0, 16.0, 2.5, 16.0),
            Block.box(0.5, 2.5, 1.0, 15.5, 13.5, 15.0),
            Block.box(2.0, 13.5, 3.0, 14.0, 16.0, 13.0)
    );

    public SteelLaminatorBlock(BlockBehaviour.Properties properties) {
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
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
    }

    @Override
    public @Nullable BlockEntity newBlockEntity(BlockPos pos, BlockState state) {
        return new SteelLaminatorBlockEntity(pos, state);
    }

    @Override
    public <T extends BlockEntity> @Nullable BlockEntityTicker<T> getTicker(
            Level level, BlockState state, BlockEntityType<T> blockEntityType
    ) {
        if (level instanceof ServerLevel serverLevel) {
            return createTickerHelper(
                    blockEntityType,
                    ModFoundryLaminatorV3.STEEL_RUBBER_LAMINATOR_BE.get(),
                    (lvl, pos, blockState, be) -> SteelLaminatorBlockEntity.serverTick(serverLevel, pos, blockState, be)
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
        if (!(level.getBlockEntity(pos) instanceof SteelLaminatorBlockEntity laminator)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }

        // Direct bottle fill: raw_latex_bottle -> +250 mB bonding adhesive tank
        if (stack.is(MachineRegistry.RAW_LATEX_BOTTLE.get())) {
            if (!level.isClientSide() && laminator.tryInsertBottleLatex()) {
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

        // Direct bottle drain: empty glass bottle -> -250 mB -> raw_latex_bottle
        if (stack.is(Items.GLASS_BOTTLE) && laminator.getFluidAmountMb() >= SteelLaminatorLogic.BOTTLE_LATEX_MB) {
            if (!level.isClientSide() && laminator.tryExtractBottleLatex()) {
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

        // Standard NeoForge 26.4 fluid container interaction
        if (!stack.isEmpty() && FluidUtil.interactWithFluidHandler(player, hand, level, pos, hitResult.getDirection(), null)) {
            return InteractionResult.SUCCESS;
        }
        if (stack.getItem() instanceof BucketItem bucketItem
                && IndustrialForegoingCompat.isLatexFluid(bucketItem.getContent())) {
            return InteractionResult.CONSUME;
        }

        return InteractionResult.TRY_WITH_EMPTY_HAND;
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state, Level level, BlockPos pos, Player player, BlockHitResult hitResult
    ) {
        if (!level.isClientSide() && level.getBlockEntity(pos) instanceof SteelLaminatorBlockEntity laminator) {
            player.openMenu(laminator);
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

        // Subtle, low-volume hydraulic valve hiss (strictly rare so zero audio spam)
        if (random.nextDouble() < 0.045
                && LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                        level, pos, 3,
                        LatexSoundThrottle.CHANNEL_MACHINE_AMBIENT,
                        LatexSoundThrottle.MACHINE_AMBIENT_COOLDOWN_TICKS)) {
            level.playLocalSound(
                    cx, cy + 0.65, cz,
                    SoundEvents.PISTON_EXTEND,
                    SoundSource.BLOCKS,
                    0.18F,
                    1.35F + random.nextFloat() * 0.20F,
                    false
            );
        }

        Direction facing = state.getValue(FACING);
        double stepX = facing.getStepX();
        double stepZ = facing.getStepZ();

        // Crisp pneumatic exhaust mist from the twin hydraulic rams
        if (random.nextDouble() < 0.30) {
            double sideOff = (random.nextBoolean() ? 0.24 : -0.24);
            double px = cx + (facing.getAxis() == Direction.Axis.Z ? sideOff : stepX * 0.15);
            double pz = cz + (facing.getAxis() == Direction.Axis.X ? sideOff : stepZ * 0.15);
            level.addParticle(
                    ParticleTypes.CLOUD,
                    px,
                    cy + 0.96,
                    pz,
                    (random.nextDouble() - 0.5) * 0.008,
                    0.022 + random.nextDouble() * 0.010,
                    (random.nextDouble() - 0.5) * 0.008
            );
        }

        // Occasional hot friction spark from the high-pressure steel rollers
        if (random.nextDouble() < 0.14) {
            double lateral = (random.nextDouble() - 0.5) * 0.34;
            double frontDx = facing.getAxis() == Direction.Axis.X ? stepX * 0.52 : lateral;
            double frontDz = facing.getAxis() == Direction.Axis.Z ? stepZ * 0.52 : lateral;
            level.addParticle(
                    ParticleTypes.CRIT,
                    cx + frontDx,
                    cy + 0.48,
                    cz + frontDz,
                    stepX * 0.02,
                    0.015,
                    stepZ * 0.02
            );
        }
    }
}
