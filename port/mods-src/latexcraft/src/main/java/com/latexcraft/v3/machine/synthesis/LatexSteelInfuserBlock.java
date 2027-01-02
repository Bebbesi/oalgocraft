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
 * Latex-Steel Infusion Chamber block ({@code latexcraft:latex_steel_infuser}).
 *
 * <p>3D vertical pressurized induction chamber with glowing coils that bonds weapon blanks, boss
 * cores, and aether-elastomer under pressurized latex streams into ultimate weapons and relics.
 */
public final class LatexSteelInfuserBlock extends BaseEntityBlock {
    public static final EnumProperty<Direction> FACING = HorizontalDirectionalBlock.FACING;
    public static final BooleanProperty LIT = BlockStateProperties.LIT;

    private static final VoxelShape CHAMBER_SHAPE = Shapes.or(
            Block.box(0.0, 0.0, 0.0, 16.0, 3.0, 16.0),
            Block.box(1.0, 3.0, 1.0, 15.0, 13.5, 15.0),
            Block.box(2.0, 13.5, 2.0, 14.0, 16.0, 14.0)
    );

    private static final long AMBIENT_COOLDOWN_MS = 3_800L;
    private static final Map<Long, Long> SOUND_COOLDOWNS = new ConcurrentHashMap<>();

    public LatexSteelInfuserBlock(BlockBehaviour.Properties properties) {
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
        return CHAMBER_SHAPE;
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
        return new LatexSteelInfuserBlockEntity(pos, state);
    }

    @Override
    public <T extends BlockEntity> @Nullable BlockEntityTicker<T> getTicker(
            Level level, BlockState state, BlockEntityType<T> blockEntityType
    ) {
        if (level instanceof ServerLevel serverLevel) {
            return createTickerHelper(
                    blockEntityType,
                    ModSynthesisMachinesV3.LATEX_STEEL_INFUSER_BE.get(),
                    (lvl, pos, blockState, be) ->
                            LatexSteelInfuserBlockEntity.serverTick(serverLevel, pos, blockState, be)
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
        if (!(level.getBlockEntity(pos) instanceof LatexSteelInfuserBlockEntity chamber)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }

        if (stack.is(MachineRegistry.RAW_LATEX_BOTTLE.get())) {
            if (!level.isClientSide() && chamber.tryInsertBottleLatex()) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    ItemStack glassBottle = new ItemStack(Items.GLASS_BOTTLE);
                    if (!player.getInventory().add(glassBottle)) {
                        Containers.dropItemStack(level, player.getX(), player.getY(), player.getZ(), glassBottle);
                    }
                }
                level.playSound(null, pos, SoundEvents.BOTTLE_EMPTY, SoundSource.BLOCKS, 0.55F, 0.95F);
                return InteractionResult.SUCCESS;
            }
            return InteractionResult.CONSUME;
        }

        if (stack.is(Items.GLASS_BOTTLE) && chamber.getFluidAmountMb() >= InfusionChamberLogic.BOTTLE_LATEX_MB) {
            if (!level.isClientSide() && chamber.tryExtractBottleLatex()) {
                if (!player.getAbilities().instabuild) {
                    stack.shrink(1);
                    ItemStack filled = new ItemStack(MachineRegistry.RAW_LATEX_BOTTLE.get());
                    if (!player.getInventory().add(filled)) {
                        Containers.dropItemStack(level, player.getX(), player.getY(), player.getZ(), filled);
                    }
                }
                level.playSound(null, pos, SoundEvents.BOTTLE_FILL, SoundSource.BLOCKS, 0.55F, 0.95F);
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
        if (!level.isClientSide() && level.getBlockEntity(pos) instanceof LatexSteelInfuserBlockEntity chamber) {
            player.openMenu(chamber);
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

        // Subtle, cooldown-throttled high-voltage coil hum (zero audio spam)
        if (random.nextDouble() < 0.08) {
            long key = pos.asLong();
            long now = Util.getMillis();
            long last = SOUND_COOLDOWNS.getOrDefault(key, 0L);
            if (SynthesisMath.canPlayAmbientSound(now, last, AMBIENT_COOLDOWN_MS)) {
                if (SOUND_COOLDOWNS.size() > 256) {
                    SOUND_COOLDOWNS.clear();
                }
                SOUND_COOLDOWNS.put(key, now);
                level.playLocalSound(
                        cx, cy + 0.6, cz,
                        SoundEvents.BEACON_AMBIENT,
                        SoundSource.BLOCKS,
                        0.24F,
                        1.35F + random.nextFloat() * 0.2F,
                        false
                );
            }
        }

        // Pressurized induction coil sparks & portal-violet energy tendrils
        if (random.nextDouble() < 0.55) {
            double angle = random.nextDouble() * Math.PI * 2.0;
            double rad = 0.42;
            level.addParticle(
                    ParticleTypes.ELECTRIC_SPARK,
                    cx + Math.cos(angle) * rad,
                    cy + 0.30 + random.nextDouble() * 0.55,
                    cz + Math.sin(angle) * rad,
                    0.0,
                    0.02,
                    0.0
            );
        }
        if (random.nextDouble() < 0.35) {
            level.addParticle(
                    ParticleTypes.WITCH,
                    cx + (random.nextDouble() - 0.5) * 0.35,
                    cy + 0.85,
                    cz + (random.nextDouble() - 0.5) * 0.35,
                    0.0,
                    0.03,
                    0.0
            );
        }
    }
}
