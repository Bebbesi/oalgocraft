package com.latexcraft.v3.machine.synthesis;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.machine.MachineRegistry;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.util.Util;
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
 * Vacuum Latex Condenser block ({@code latexcraft:vacuum_latex_condenser}).
 *
 * <p>3D atmospheric condenser tower that passively (or at 3x FE overclock) harvests latex mist in
 * the Latex Dimension and pumps adjacent Latex Trees and liquid latex pools into stored liquid
 * latex and Condensed Rubber Pearls.
 */
public final class VacuumLatexCondenserBlock extends BaseEntityBlock {
    public static final EnumProperty<Direction> FACING = HorizontalDirectionalBlock.FACING;
    public static final BooleanProperty LIT = BlockStateProperties.LIT;

    private static final VoxelShape TOWER_SHAPE = Shapes.or(
            Block.box(0.5, 0.0, 0.5, 15.5, 3.0, 15.5),
            Block.box(2.0, 3.0, 2.0, 14.0, 12.5, 14.0),
            Block.box(1.0, 12.5, 1.0, 15.0, 16.0, 15.0)
    );

    private static final long AMBIENT_COOLDOWN_MS = 4_000L;
    private static final Map<Long, Long> SOUND_COOLDOWNS = new ConcurrentHashMap<>();

    public VacuumLatexCondenserBlock(BlockBehaviour.Properties properties) {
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
        return TOWER_SHAPE;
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
        return new VacuumLatexCondenserBlockEntity(pos, state);
    }

    @Override
    public <T extends BlockEntity> @Nullable BlockEntityTicker<T> getTicker(
            Level level, BlockState state, BlockEntityType<T> blockEntityType
    ) {
        if (level instanceof ServerLevel serverLevel) {
            return createTickerHelper(
                    blockEntityType,
                    ModSynthesisMachinesV3.VACUUM_LATEX_CONDENSER_BE.get(),
                    (lvl, pos, blockState, be) ->
                            VacuumLatexCondenserBlockEntity.serverTick(serverLevel, pos, blockState, be)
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
        if (!(level.getBlockEntity(pos) instanceof VacuumLatexCondenserBlockEntity condenser)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }

        if (stack.is(Items.GLASS_BOTTLE) && condenser.getFluidAmountMb() >= VacuumCondenserLogic.BOTTLE_LATEX_MB) {
            if (!level.isClientSide() && condenser.tryExtractBottleLatex()) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    ItemStack filled = condenser.isInLatexDimension()
                            ? new ItemStack(ModSynthesisMachinesV3.VACUUM_CONDENSER_MIST_CANISTER.get())
                            : new ItemStack(MachineRegistry.RAW_LATEX_BOTTLE.get());
                    if (!player.getInventory().add(filled)) {
                        Containers.dropItemStack(level, player.getX(), player.getY(), player.getZ(), filled);
                    }
                }
                level.playSound(null, pos, SoundEvents.BOTTLE_FILL, SoundSource.BLOCKS, 0.55F, 1.05F);
                return InteractionResult.SUCCESS;
            }
            return level.isClientSide() ? InteractionResult.SUCCESS : InteractionResult.CONSUME;
        }

        if (!stack.isEmpty()
                && FluidUtil.interactWithFluidHandler(player, hand, level, pos, hitResult.getDirection(), null)) {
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
        if (!level.isClientSide() && level.getBlockEntity(pos) instanceof VacuumLatexCondenserBlockEntity condenser) {
            player.openMenu(condenser);
        }
        return InteractionResult.SUCCESS;
    }

    @Override
    protected void affectNeighborsAfterRemoval(
            BlockState state, ServerLevel level, BlockPos pos, boolean movedByPiston
    ) {
        SOUND_COOLDOWNS.remove(pos.asLong());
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

        // Subtle, cooldown-throttled vacuum intake whisper (zero sound spam)
        if (random.nextDouble() < 0.06) {
            long key = pos.asLong();
            long now = Util.getMillis();
            long last = SOUND_COOLDOWNS.getOrDefault(key, 0L);
            if (SynthesisMath.canPlayAmbientSound(now, last, AMBIENT_COOLDOWN_MS)) {
                if (SOUND_COOLDOWNS.size() > 256) {
                    SOUND_COOLDOWNS.clear();
                }
                SOUND_COOLDOWNS.put(key, now);
                level.playLocalSound(
                        cx, cy + 0.85, cz,
                        SoundEvents.BREEZE_IDLE_AIR,
                        SoundSource.BLOCKS,
                        0.18F,
                        0.85F + random.nextFloat() * 0.20F,
                        false
                );
            }
        }

        // Swirling atmospheric mist particles pulled down into the top vacuum collector funnel
        if (random.nextDouble() < 0.55) {
            double angle = random.nextDouble() * Math.PI * 2.0;
            double rad = 0.45 + random.nextDouble() * 0.25;
            double px = cx + Math.cos(angle) * rad;
            double pz = cz + Math.sin(angle) * rad;
            double py = cy + 1.15 + random.nextDouble() * 0.35;
            level.addParticle(
                    ParticleTypes.CLOUD,
                    px, py, pz,
                    (cx - px) * 0.06,
                    -0.025,
                    (cz - pz) * 0.06
            );
        }
    }
}
