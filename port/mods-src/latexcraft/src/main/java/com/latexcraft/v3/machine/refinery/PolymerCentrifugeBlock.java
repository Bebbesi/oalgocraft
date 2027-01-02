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
 * Block for the Polymer Centrifuge &amp; Ore Refinery ({@code latexcraft:polymer_centrifuge}).
 *
 * <p>Supports direct bucket/bottle fluid fill (into input tank) &amp; drain (from output tank,
 * falling back to input tank), NeoForge fluid-item transfer, comparator output, and subtle spinning
 * turbine audio/visual effects while {@link #ACTIVE}.
 */
public final class PolymerCentrifugeBlock extends BaseEntityBlock {
    public static final EnumProperty<Direction> FACING = HorizontalDirectionalBlock.FACING;
    public static final BooleanProperty ACTIVE = BooleanProperty.create("active");

    public PolymerCentrifugeBlock(BlockBehaviour.Properties properties) {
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
        return new PolymerCentrifugeBlockEntity(pos, state);
    }

    @Override
    public <T extends BlockEntity> @Nullable BlockEntityTicker<T> getTicker(
            Level level, BlockState state, BlockEntityType<T> blockEntityType
    ) {
        if (level instanceof ServerLevel serverLevel) {
            return createTickerHelper(
                    blockEntityType,
                    RefineryMachinesV3.POLYMER_CENTRIFUGE_BE.get(),
                    (lvl, pos, blockState, be) -> PolymerCentrifugeBlockEntity.serverTick(serverLevel, pos, blockState, be)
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
        if (!(level.getBlockEntity(pos) instanceof PolymerCentrifugeBlockEntity centrifuge)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }

        // Direct raw_latex_bottle insert into input tank (+250 mB)
        if (stack.is(MachineRegistry.RAW_LATEX_BOTTLE.get())) {
            if (!level.isClientSide() && centrifuge.tryInsertLatexBottle()) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    giveOrDrop(level, player, new ItemStack(Items.GLASS_BOTTLE));
                }
                level.playSound(null, pos, SoundEvents.BOTTLE_EMPTY, SoundSource.BLOCKS, 0.85F, 1.05F);
                return InteractionResult.SUCCESS;
            }
            return InteractionResult.CONSUME;
        }

        // Direct empty glass bottle drain from output tank (or input tank)
        if (stack.is(Items.GLASS_BOTTLE)) {
            if (!level.isClientSide() && centrifuge.tryExtractLatexBottle()) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    giveOrDrop(level, player, new ItemStack(MachineRegistry.RAW_LATEX_BOTTLE.get()));
                }
                level.playSound(null, pos, SoundEvents.BOTTLE_FILL, SoundSource.BLOCKS, 0.85F, 1.05F);
                return InteractionResult.SUCCESS;
            }
            if (centrifuge.canExtractLatexBottle()) {
                return InteractionResult.SUCCESS;
            }
        }

        // Direct empty bucket drain (prefers output tank first, then input tank)
        if (stack.is(Items.BUCKET)) {
            if (!level.isClientSide()) {
                ItemStack filled = centrifuge.tryExtractBucket();
                if (!filled.isEmpty()) {
                    if (!player.getAbilities().instabuild) {
                        stack.shrink(1);
                        giveOrDrop(level, player, filled);
                    }
                    level.playSound(null, pos, SoundEvents.BUCKET_FILL, SoundSource.BLOCKS, 0.85F, 1.0F);
                    return InteractionResult.SUCCESS;
                }
            } else if (centrifuge.canExtractAnyBucket()) {
                return InteractionResult.SUCCESS;
            }
        }

        // Direct filled bucket insert into input tank (prevents spilling fluid on block face)
        if (stack.getItem() instanceof BucketItem bucketItem
                && PolymerCentrifugeBlockEntity.isAcceptedInputFluid(bucketItem.getContent())) {
            if (!level.isClientSide() && centrifuge.tryInsertBucket(bucketItem.getContent())) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    giveOrDrop(level, player, new ItemStack(Items.BUCKET));
                }
                level.playSound(null, pos, SoundEvents.BUCKET_EMPTY, SoundSource.BLOCKS, 0.85F, 1.0F);
                return InteractionResult.SUCCESS;
            }
            return InteractionResult.CONSUME;
        }

        // Standard NeoForge 26.4 portable tank / fluid drum interaction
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
        if (!level.isClientSide() && level.getBlockEntity(pos) instanceof PolymerCentrifugeBlockEntity centrifuge) {
            player.openMenu(centrifuge);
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

        // Gentle non-spammy high-RPM turbine hum
        if (random.nextDouble() < 0.08
                && LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                        level, pos, 3,
                        LatexSoundThrottle.CHANNEL_MACHINE_AMBIENT,
                        LatexSoundThrottle.MACHINE_AMBIENT_COOLDOWN_TICKS)) {
            level.playLocalSound(
                    cx, cy + 0.65, cz,
                    SoundEvents.BEACON_AMBIENT,
                    SoundSource.BLOCKS,
                    0.18F,
                    1.65F + random.nextFloat() * 0.20F,
                    false
            );
        }

        // Subtle mist/vapor swirling above the spinning separation drum
        if (random.nextDouble() < 0.45) {
            double angle = random.nextDouble() * Math.PI * 2.0;
            double radius = 0.20 + random.nextDouble() * 0.14;
            level.addParticle(
                    ParticleTypes.ELECTRIC_SPARK,
                    cx + Math.cos(angle) * radius,
                    cy + 0.72 + random.nextDouble() * 0.18,
                    cz + Math.sin(angle) * radius,
                    -Math.sin(angle) * 0.015,
                    0.018,
                    Math.cos(angle) * 0.015
            );
        }

        if (random.nextDouble() < 0.30) {
            level.addParticle(
                    ParticleTypes.SMOKE,
                    cx + (random.nextDouble() - 0.5) * 0.25,
                    cy + 0.96,
                    cz + (random.nextDouble() - 0.5) * 0.25,
                    0.0,
                    0.024,
                    0.0
            );
        }
    }
}
