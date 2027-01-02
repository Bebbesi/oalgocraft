package com.latexcraft.v3.machine.foundry;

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
 * Heavy crucible smelter block for the <strong>Molten Latex Foundry</strong>
 * ({@code latexcraft:molten_latex_foundry}).
 *
 * <p>Supports direct right-click filling/draining with {@code latexcraft:molten_latex_bucket},
 * empty buckets, or any NeoForge fluid container holding Molten Black Latex Lava; otherwise opens
 * the dark-crimson crucible menu.
 */
public final class MoltenFoundryBlock extends BaseEntityBlock {
    public static final EnumProperty<Direction> FACING = HorizontalDirectionalBlock.FACING;
    public static final BooleanProperty LIT = BlockStateProperties.LIT;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(0.0, 0.0, 0.0, 16.0, 2.0, 16.0),
            Block.box(0.5, 2.0, 0.5, 15.5, 14.0, 15.5),
            Block.box(1.5, 14.0, 1.5, 14.5, 16.0, 14.5)
    );

    private static final ThreadLocal<BlockPos.MutableBlockPos> ANIMATE_ABOVE =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    public MoltenFoundryBlock(BlockBehaviour.Properties properties) {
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
        return new MoltenFoundryBlockEntity(pos, state);
    }

    @Override
    public <T extends BlockEntity> @Nullable BlockEntityTicker<T> getTicker(
            Level level, BlockState state, BlockEntityType<T> blockEntityType
    ) {
        if (level instanceof ServerLevel serverLevel) {
            return createTickerHelper(
                    blockEntityType,
                    ModFoundryLaminatorV3.MOLTEN_LATEX_FOUNDRY_BE.get(),
                    (lvl, pos, blockState, be) -> MoltenFoundryBlockEntity.serverTick(serverLevel, pos, blockState, be)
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
        if (!(level.getBlockEntity(pos) instanceof MoltenFoundryBlockEntity foundry)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }

        // Direct molten latex bucket insertion into the 8,000 mB crucible reservoir
        if (stack.getItem() instanceof BucketItem bucketItem
                && ModFoundryLaminatorV3.isMoltenLatexFluid(bucketItem.getContent())) {
            if (!level.isClientSide() && foundry.tryInsertMoltenBucket(bucketItem.getContent())) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    ItemStack emptyBucket = new ItemStack(Items.BUCKET);
                    if (!player.getInventory().add(emptyBucket)) {
                        Containers.dropItemStack(level, player.getX(), player.getY(), player.getZ(), emptyBucket);
                    }
                }
                level.playSound(null, pos, SoundEvents.BUCKET_EMPTY_LAVA, SoundSource.BLOCKS, 0.55F, 0.92F);
                return InteractionResult.SUCCESS;
            }
            // Prevent spilling molten black latex lava onto the floor when tank is full
            return InteractionResult.CONSUME;
        }

        // Direct empty bucket extraction from reservoir (>= 1000 mB)
        if (stack.is(Items.BUCKET) && foundry.getFluidAmountMb() >= MoltenFoundryLogic.BUCKET_VOLUME_MB) {
            var moltenBucketOpt = ModFoundryLaminatorV3.getMoltenLatexBucketItem();
            if (moltenBucketOpt.isPresent()) {
                if (!level.isClientSide() && foundry.tryExtractMoltenBucket()) {
                    if (!player.getAbilities().instabuild) {
                        stack.shrink(1);
                        ItemStack filled = new ItemStack(moltenBucketOpt.get());
                        if (!player.getInventory().add(filled)) {
                            Containers.dropItemStack(level, player.getX(), player.getY(), player.getZ(), filled);
                        }
                    }
                    level.playSound(null, pos, SoundEvents.BUCKET_FILL_LAVA, SoundSource.BLOCKS, 0.55F, 0.95F);
                    return InteractionResult.SUCCESS;
                }
                return level.isClientSide() ? InteractionResult.SUCCESS : InteractionResult.CONSUME;
            }
        }

        // Standard NeoForge 26.4 fluid container interaction (portable tanks/drums)
        if (!stack.isEmpty() && FluidUtil.interactWithFluidHandler(player, hand, level, pos, hitResult.getDirection(), null)) {
            return InteractionResult.SUCCESS;
        }

        return InteractionResult.TRY_WITH_EMPTY_HAND;
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state, Level level, BlockPos pos, Player player, BlockHitResult hitResult
    ) {
        if (!level.isClientSide() && level.getBlockEntity(pos) instanceof MoltenFoundryBlockEntity foundry) {
            player.openMenu(foundry);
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

        // Gentle, low-volume non-spammy volcanic crucible crackle
        if (random.nextDouble() < 0.05
                && LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                        level, pos, 3,
                        LatexSoundThrottle.CHANNEL_MACHINE_AMBIENT,
                        LatexSoundThrottle.MACHINE_AMBIENT_COOLDOWN_TICKS)) {
            level.playLocalSound(
                    cx, cy + 0.45, cz,
                    SoundEvents.BLASTFURNACE_FIRE_CRACKLE,
                    SoundSource.BLOCKS,
                    0.30F,
                    0.78F + random.nextFloat() * 0.22F,
                    false
            );
        }

        Direction facing = state.getValue(FACING);
        double stepX = facing.getStepX();
        double stepZ = facing.getStepZ();
        double lateral = (random.nextDouble() - 0.5) * 0.42;
        double frontDx = facing.getAxis() == Direction.Axis.X ? stepX * 0.53 : lateral;
        double frontDz = facing.getAxis() == Direction.Axis.Z ? stepZ * 0.53 : lateral;

        // Glowing crimson hearth flame embers escaping the crucible grate
        if (random.nextDouble() < 0.35) {
            level.addParticle(
                    ParticleTypes.SMALL_FLAME,
                    cx + frontDx,
                    cy + 0.30 + random.nextDouble() * 0.28,
                    cz + frontDz,
                    stepX * 0.008,
                    0.012 + random.nextDouble() * 0.008,
                    stepZ * 0.008
            );
        }

        // Rising dark exhaust smoke from the top rear crucible chimney
        BlockPos.MutableBlockPos above = ANIMATE_ABOVE.get().set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (level.isEmptyBlock(above)) {
            double chimX = cx - stepX * 0.22 + (random.nextDouble() - 0.5) * 0.14;
            double chimZ = cz - stepZ * 0.22 + (random.nextDouble() - 0.5) * 0.14;
            level.addParticle(
                    ParticleTypes.SMOKE,
                    chimX,
                    cy + 1.04,
                    chimZ,
                    0.0,
                    0.032 + random.nextDouble() * 0.014,
                    0.0
            );
            if (random.nextDouble() < 0.08) {
                level.addParticle(
                        ParticleTypes.LAVA,
                        cx + (random.nextDouble() - 0.5) * 0.22,
                        cy + 0.96,
                        cz + (random.nextDouble() - 0.5) * 0.22,
                        0.0,
                        0.04,
                        0.0
                );
            }
        }
    }
}
