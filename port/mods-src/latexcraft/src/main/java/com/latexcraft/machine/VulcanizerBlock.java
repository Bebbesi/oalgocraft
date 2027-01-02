package com.latexcraft.machine;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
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
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.phys.BlockHitResult;
import net.neoforged.neoforge.transfer.fluid.FluidUtil;
import org.jspecify.annotations.Nullable;

/**
 * Standalone Vulcanizer workstation block.
 *
 * <p>Supports right-clicking with {@code raw_latex_bottle}, empty glass bottles, liquid latex
 * buckets (including Industrial Foregoing {@code industrialforegoing:latex_bucket}), or any
 * NeoForge fluid container to fill/drain the internal tank; otherwise opens the Vulcanizer menu.
 */
public final class VulcanizerBlock extends BaseEntityBlock {
    public static final EnumProperty<Direction> FACING = HorizontalDirectionalBlock.FACING;
    public static final BooleanProperty LIT = BlockStateProperties.LIT;

    private static final ThreadLocal<BlockPos.MutableBlockPos> ANIMATE_ABOVE_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    public VulcanizerBlock(BlockBehaviour.Properties properties) {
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
    public @Nullable BlockEntity newBlockEntity(BlockPos pos, BlockState state) {
        return new VulcanizerBlockEntity(pos, state);
    }

    @Override
    public <T extends BlockEntity> @Nullable BlockEntityTicker<T> getTicker(
            Level level, BlockState state, BlockEntityType<T> blockEntityType
    ) {
        if (level instanceof ServerLevel serverLevel) {
            return createTickerHelper(
                    blockEntityType,
                    MachineRegistry.VULCANIZER_BE.get(),
                    (lvl, pos, blockState, be) -> VulcanizerBlockEntity.serverTick(serverLevel, pos, blockState, be)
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
        if (!(level.getBlockEntity(pos) instanceof VulcanizerBlockEntity vulcanizer)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }

        // Direct bottle fill: raw_latex_bottle -> +250 mB internal latex tank
        if (stack.is(MachineRegistry.RAW_LATEX_BOTTLE.get())) {
            if (!level.isClientSide() && vulcanizer.tryInsertBottleLatex()) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    ItemStack glassBottle = new ItemStack(Items.GLASS_BOTTLE);
                    if (!player.getInventory().add(glassBottle)) {
                        Containers.dropItemStack(level, player.getX(), player.getY(), player.getZ(), glassBottle);
                    }
                }
                level.playSound(null, pos, SoundEvents.BOTTLE_EMPTY, SoundSource.BLOCKS, 0.9F, 1.0F);
                return InteractionResult.SUCCESS;
            }
            return InteractionResult.CONSUME;
        }

        // Direct bottle drain: empty glass bottle -> -250 mB -> raw_latex_bottle
        if (stack.is(Items.GLASS_BOTTLE) && vulcanizer.getFluidAmountMb() >= VulcanizerLogic.BOTTLE_LATEX_MB) {
            if (!level.isClientSide() && vulcanizer.tryExtractBottleLatex()) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    ItemStack filled = new ItemStack(MachineRegistry.RAW_LATEX_BOTTLE.get());
                    if (!player.getInventory().add(filled)) {
                        Containers.dropItemStack(level, player.getX(), player.getY(), player.getZ(), filled);
                    }
                }
                level.playSound(null, pos, SoundEvents.BOTTLE_FILL, SoundSource.BLOCKS, 0.9F, 1.0F);
                return InteractionResult.SUCCESS;
            }
            return level.isClientSide() ? InteractionResult.SUCCESS : InteractionResult.CONSUME;
        }

        // Standard NeoForge 26.4 fluid container interaction (buckets, IF latex_bucket, portable tanks)
        if (!stack.isEmpty() && FluidUtil.interactWithFluidHandler(player, hand, level, pos, hitResult.getDirection(), null)) {
            return InteractionResult.SUCCESS;
        }
        // Prevent full-tank latex bucket clicks from falling through to BucketItem.use() and spilling on the floor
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
        if (!level.isClientSide() && level.getBlockEntity(pos) instanceof VulcanizerBlockEntity vulcanizer) {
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

        // Low-volume industrial curing sound: soft autoclave fire crackle + occasional gentle steam sizzle
        double soundRoll = random.nextDouble();
        if (soundRoll < 0.13
                && LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                        level, pos, 3,
                        LatexSoundThrottle.CHANNEL_MACHINE_AMBIENT,
                        LatexSoundThrottle.MACHINE_AMBIENT_COOLDOWN_TICKS)) {
            if (soundRoll < 0.07) {
                level.playLocalSound(
                        cx, cy + 0.45, cz,
                        SoundEvents.FURNACE_FIRE_CRACKLE,
                        SoundSource.BLOCKS,
                        0.42F,
                        0.88F + random.nextFloat() * 0.24F,
                        false
                );
            } else {
                level.playLocalSound(
                        cx, cy + 0.75, cz,
                        SoundEvents.FIRE_EXTINGUISH,
                        SoundSource.BLOCKS,
                        0.12F,
                        1.65F + random.nextFloat() * 0.35F,
                        false
                );
            }
        }

        Direction facing = state.getValue(FACING);
        Direction.Axis axis = facing.getAxis();
        double stepX = facing.getStepX();
        double stepZ = facing.getStepZ();

        // Subtle curing steam wisp exiting cleanly just above the recessed curing chamber face
        double lateral = (random.nextDouble() - 0.5) * 0.44;
        double frontDx = axis == Direction.Axis.X ? stepX * 0.53 : lateral;
        double frontDz = axis == Direction.Axis.Z ? stepZ * 0.53 : lateral;
        double ventY = cy + 0.62 + random.nextDouble() * 0.14;
        level.addParticle(
                ParticleTypes.SMOKE,
                cx + frontDx,
                ventY,
                cz + frontDz,
                stepX * 0.006,
                0.022 + random.nextDouble() * 0.012,
                stepZ * 0.006
        );

        // Soft rising pressurized curing steam puff (top pressure hatch when clear, else upper front vent)
        if (random.nextDouble() < 0.45) {
            BlockPos.MutableBlockPos above = ANIMATE_ABOVE_CURSOR.get().set(pos.getX(), pos.getY() + 1, pos.getZ());
            if (level.isEmptyBlock(above)) {
                double hatchDx = stepX * 0.18 + (random.nextDouble() - 0.5) * 0.22;
                double hatchDz = stepZ * 0.18 + (random.nextDouble() - 0.5) * 0.22;
                level.addParticle(
                        ParticleTypes.CAMPFIRE_COSY_SMOKE,
                        cx + hatchDx,
                        cy + 1.03,
                        cz + hatchDz,
                        stepX * 0.004,
                        0.032 + random.nextDouble() * 0.014,
                        stepZ * 0.004
                );
            } else {
                level.addParticle(
                        ParticleTypes.CAMPFIRE_COSY_SMOKE,
                        cx + frontDx,
                        cy + 0.72 + random.nextDouble() * 0.08,
                        cz + frontDz,
                        stepX * 0.010,
                        0.028 + random.nextDouble() * 0.010,
                        stepZ * 0.010
                );
            }
        }

        // Occasional warm ember spark escaping the glowing orange curing coils
        if (random.nextDouble() < 0.32) {
            double coilLateral = (random.nextDouble() - 0.5) * 0.42;
            double coilDx = axis == Direction.Axis.X ? stepX * 0.53 : coilLateral;
            double coilDz = axis == Direction.Axis.Z ? stepZ * 0.53 : coilLateral;
            double coilY = cy + 0.28 + random.nextDouble() * 0.24;
            level.addParticle(
                    ParticleTypes.SMALL_FLAME,
                    cx + coilDx,
                    coilY,
                    cz + coilDz,
                    stepX * 0.005,
                    0.010 + random.nextDouble() * 0.008,
                    stepZ * 0.005
            );
        }
    }
}
