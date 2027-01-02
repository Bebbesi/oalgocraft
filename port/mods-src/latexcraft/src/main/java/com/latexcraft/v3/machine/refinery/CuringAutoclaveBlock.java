package com.latexcraft.v3.machine.refinery;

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
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.phys.BlockHitResult;
import net.neoforged.neoforge.transfer.fluid.FluidUtil;
import org.jspecify.annotations.Nullable;

/**
 * Block for the Pressurized Curing Autoclave ({@code latexcraft:curing_autoclave}).
 *
 * <p>Supports direct bucket/bottle filling with molten black latex, liquid goo, or liquid latex,
 * empty bucket/bottle draining, NeoForge fluid container transfers, comparator output, and subtle
 * pressurized thermal steam venting while {@link #ACTIVE}.
 */
public final class CuringAutoclaveBlock extends BaseEntityBlock {
    public static final EnumProperty<Direction> FACING = HorizontalDirectionalBlock.FACING;
    public static final BooleanProperty ACTIVE = BooleanProperty.create("active");

    public CuringAutoclaveBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(ACTIVE, false));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, ACTIVE);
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
        return new CuringAutoclaveBlockEntity(pos, state);
    }

    @Override
    public <T extends BlockEntity> @Nullable BlockEntityTicker<T> getTicker(
            Level level, BlockState state, BlockEntityType<T> blockEntityType
    ) {
        if (level instanceof ServerLevel serverLevel) {
            return createTickerHelper(
                    blockEntityType,
                    RefineryMachinesV3.CURING_AUTOCLAVE_BE.get(),
                    (lvl, pos, blockState, be) -> CuringAutoclaveBlockEntity.serverTick(serverLevel, pos, blockState, be)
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
        if (!(level.getBlockEntity(pos) instanceof CuringAutoclaveBlockEntity autoclave)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }

        // Direct raw_latex_bottle insert (+250 mB)
        if (stack.is(MachineRegistry.RAW_LATEX_BOTTLE.get())) {
            if (!level.isClientSide() && autoclave.tryInsertLatexBottle()) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    giveOrDrop(level, player, new ItemStack(Items.GLASS_BOTTLE));
                }
                level.playSound(null, pos, SoundEvents.BOTTLE_EMPTY, SoundSource.BLOCKS, 0.85F, 0.95F);
                return InteractionResult.SUCCESS;
            }
            return InteractionResult.CONSUME;
        }

        // Direct empty glass bottle drain (-250 mB latex)
        if (stack.is(Items.GLASS_BOTTLE) && autoclave.canExtractLatexBottle()) {
            if (!level.isClientSide() && autoclave.tryExtractLatexBottle()) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    giveOrDrop(level, player, new ItemStack(MachineRegistry.RAW_LATEX_BOTTLE.get()));
                }
                level.playSound(null, pos, SoundEvents.BOTTLE_FILL, SoundSource.BLOCKS, 0.85F, 0.95F);
                return InteractionResult.SUCCESS;
            }
            return InteractionResult.SUCCESS;
        }

        // Direct empty bucket drain (-1000 mB)
        if (stack.is(Items.BUCKET)) {
            if (!level.isClientSide()) {
                ItemStack filled = autoclave.tryExtractBucket();
                if (!filled.isEmpty()) {
                    if (!player.getAbilities().instabuild) {
                        stack.shrink(1);
                        giveOrDrop(level, player, filled);
                    }
                    level.playSound(null, pos, SoundEvents.BUCKET_FILL, SoundSource.BLOCKS, 0.85F, 0.95F);
                    return InteractionResult.SUCCESS;
                }
            } else if (autoclave.canExtractBucket()) {
                return InteractionResult.SUCCESS;
            }
        }

        // Direct filled bucket insert (molten latex / liquid goo / liquid latex)
        if (stack.getItem() instanceof BucketItem bucketItem
                && CuringAutoclaveBlockEntity.isAcceptedAutoclaveFluid(bucketItem.getContent())) {
            if (!level.isClientSide() && autoclave.tryInsertBucket(bucketItem.getContent())) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    giveOrDrop(level, player, new ItemStack(Items.BUCKET));
                }
                level.playSound(null, pos, SoundEvents.BUCKET_EMPTY, SoundSource.BLOCKS, 0.85F, 0.90F);
                return InteractionResult.SUCCESS;
            }
            return InteractionResult.CONSUME;
        }

        if (!stack.isEmpty() && FluidUtil.interactWithFluidHandler(player, hand, level, pos, hitResult.getDirection(), null)) {
            return InteractionResult.SUCCESS;
        }

        return InteractionResult.TRY_WITH_EMPTY_HAND;
    }

    private static void giveOrDrop(Level level, Player player, ItemStack stack) {
        if (!player.getInventory().add(stack)) {
            Containers.dropItemStack(level, player.getX(), player.getY(), player.getZ(), stack);
        }
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state, Level level, BlockPos pos, Player player, BlockHitResult hitResult
    ) {
        if (!level.isClientSide() && level.getBlockEntity(pos) instanceof CuringAutoclaveBlockEntity autoclave) {
            player.openMenu(autoclave);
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
        if (!state.getValue(ACTIVE)) {
            return;
        }
        double cx = pos.getX() + 0.5;
        double cy = pos.getY();
        double cz = pos.getZ() + 0.5;

        // Subtle pressurized relief hiss & deep chamber warmth (strictly low volume & rate)
        double roll = random.nextDouble();
        if (roll < 0.11
                && LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                        level, pos, 3,
                        LatexSoundThrottle.CHANNEL_MACHINE_AMBIENT,
                        LatexSoundThrottle.MACHINE_AMBIENT_COOLDOWN_TICKS)) {
            if (roll < 0.06) {
                level.playLocalSound(
                        cx, cy + 0.85, cz,
                        SoundEvents.FIRE_EXTINGUISH,
                        SoundSource.BLOCKS,
                        0.11F,
                        1.55F + random.nextFloat() * 0.25F,
                        false
                );
            } else {
                level.playLocalSound(
                        cx, cy + 0.50, cz,
                        SoundEvents.BLASTFURNACE_FIRE_CRACKLE,
                        SoundSource.BLOCKS,
                        0.28F,
                        0.85F + random.nextFloat() * 0.20F,
                        false
                );
            }
        }

        // Steam puff exiting top pressure relief valve
        if (random.nextDouble() < 0.50) {
            level.addParticle(
                    ParticleTypes.CAMPFIRE_COSY_SMOKE,
                    cx + (random.nextDouble() - 0.5) * 0.14,
                    cy + 1.04,
                    cz + (random.nextDouble() - 0.5) * 0.14,
                    (random.nextDouble() - 0.5) * 0.006,
                    0.030 + random.nextDouble() * 0.014,
                    (random.nextDouble() - 0.5) * 0.006
            );
        }

        // Subtle thermal shimmer near viewport
        Direction facing = state.getValue(FACING);
        if (random.nextDouble() < 0.28) {
            level.addParticle(
                    ParticleTypes.SMALL_FLAME,
                    cx + facing.getStepX() * 0.54 + (random.nextDouble() - 0.5) * 0.18,
                    cy + 0.42 + random.nextDouble() * 0.24,
                    cz + facing.getStepZ() * 0.54 + (random.nextDouble() - 0.5) * 0.18,
                    facing.getStepX() * 0.005,
                    0.010,
                    facing.getStepZ() * 0.005
            );
        }
    }
}
