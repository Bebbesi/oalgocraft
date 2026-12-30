package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModSoundsV2;
import java.util.List;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jspecify.annotations.Nullable;

/**
 * Interactive Functional Dimension Machine 1: {@code latexcraft:latex_resonance_beacon}.
 *
 * <p>Sculpted 3D glowing resonance beacon ({@code light=15} active, {@code 8} standby,
 * {@link SimpleWaterloggedBlock}). Right-clicking toggles its Sanctuary Aura granting nearby
 * players within 24 blocks Speed I, Night Vision, and Regeneration I alongside pulsing rose-cyan
 * sky beam particles — implemented via zero-BE scheduled ticks (zero static caches, zero leaks).
 */
public final class LatexResonanceBeaconBlock extends Block implements SimpleWaterloggedBlock {

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;
    public static final BooleanProperty ACTIVE = BooleanProperty.create("active");

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(1.0, 0.0, 1.0, 15.0, 3.0, 15.0),
            Block.box(2.5, 3.0, 2.5, 13.5, 11.5, 13.5),
            Block.box(4.5, 11.5, 4.5, 11.5, 16.0, 11.5)
    );

    /** Lazy bootstrap-safe particle cache (0 per-tick allocations). */
    private static final class BeaconParticles {
        static final DustParticleOptions ROSE_BEAM = new DustParticleOptions(0xF252AE, 1.15F);
        static final DustParticleOptions CYAN_BEAM = new DustParticleOptions(0x42F0FF, 1.05F);
    }

    public LatexResonanceBeaconBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false)
                .setValue(ACTIVE, true));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, WATERLOGGED, ACTIVE);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(WATERLOGGED, fluid.isSourceOfType(Fluids.WATER))
                .setValue(ACTIVE, true);
    }

    @Override
    protected void onPlace(BlockState state, Level level, BlockPos pos, BlockState oldState, boolean movedByPiston) {
        super.onPlace(state, level, pos, oldState, movedByPiston);
        if (!level.isClientSide() && state.getValue(ACTIVE)) {
            level.scheduleTick(pos, this, FunctionalMachineV7Math.BEACON_PULSE_INTERVAL_TICKS);
        }
    }

    @Override
    protected boolean isRandomlyTicking(BlockState state) {
        return state.getValue(ACTIVE);
    }

    @Override
    protected void randomTick(BlockState state, ServerLevel level, BlockPos pos, RandomSource random) {
        if (state.getValue(ACTIVE) && !level.getBlockTicks().hasScheduledTick(pos, this)) {
            level.scheduleTick(pos, this, FunctionalMachineV7Math.BEACON_PULSE_INTERVAL_TICKS);
        }
    }

    @Override
    protected void tick(BlockState state, ServerLevel level, BlockPos pos, RandomSource random) {
        if (!state.getValue(ACTIVE)) {
            return;
        }
        pulseSanctuaryAura(level, pos);
        level.scheduleTick(pos, this, FunctionalMachineV7Math.BEACON_PULSE_INTERVAL_TICKS);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.PASS;
        }
        boolean nextActive = !state.getValue(ACTIVE);
        level.setBlock(pos, state.setValue(ACTIVE, nextActive), Block.UPDATE_ALL);
        if (nextActive) {
            pulseSanctuaryAura(serverLevel, pos);
            serverLevel.scheduleTick(pos, this, FunctionalMachineV7Math.BEACON_PULSE_INTERVAL_TICKS);
            serverLevel.playSound(null, pos.getX() + 0.5, pos.getY() + 0.8, pos.getZ() + 0.5,
                    ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.85F, 1.18F);
            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.latex_resonance_beacon.enabled",
                    "Sanctuary Aura Activated: Speed I, Night Vision & Regeneration I within 24 blocks."
            ).withStyle(ChatFormatting.AQUA, ChatFormatting.BOLD));
        } else {
            serverLevel.playSound(null, pos.getX() + 0.5, pos.getY() + 0.8, pos.getZ() + 0.5,
                    ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(), SoundSource.BLOCKS, 0.72F, 0.74F);
            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.latex_resonance_beacon.disabled",
                    "Sanctuary Aura set to Standby."
            ).withStyle(ChatFormatting.GRAY));
        }
        return InteractionResult.SUCCESS;
    }

    private static void pulseSanctuaryAura(ServerLevel level, BlockPos pos) {
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 0.5;
        double cz = pos.getZ() + 0.5;
        List<ServerPlayer> players = level.players();
        boolean anyNearby = false;
        for (int i = 0, n = players.size(); i < n; i++) {
            ServerPlayer sp = players.get(i);
            if (!sp.isAlive() || sp.isSpectator()) {
                continue;
            }
            if (FunctionalMachineV7Math.isWithinBeaconAura(sp.getX() - cx, sp.getY() - cy, sp.getZ() - cz)) {
                anyNearby = true;
                refreshAuraEffect(sp, MobEffects.SPEED,
                        FunctionalMachineV7Math.BEACON_SPEED_DURATION_TICKS, 0,
                        FunctionalMachineV7Math.BEACON_SPEED_REFRESH_THRESHOLD);
                refreshAuraEffect(sp, MobEffects.NIGHT_VISION,
                        FunctionalMachineV7Math.BEACON_NIGHT_VISION_DURATION_TICKS, 0,
                        FunctionalMachineV7Math.BEACON_NIGHT_VISION_REFRESH_THRESHOLD);
                refreshAuraEffect(sp, MobEffects.REGENERATION,
                        FunctionalMachineV7Math.BEACON_REGEN_DURATION_TICKS, 0,
                        FunctionalMachineV7Math.BEACON_REGEN_REFRESH_THRESHOLD);
            }
        }
        if (anyNearby) {
            for (int step = 1; step <= 10; step++) {
                double py = pos.getY() + 0.95 + step * 1.15;
                DustParticleOptions beam = (step & 1) == 0 ? BeaconParticles.CYAN_BEAM : BeaconParticles.ROSE_BEAM;
                level.sendParticles(beam, cx, py, cz, 1, 0.08, 0.12, 0.08, 0.01);
            }
            level.sendParticles(ParticleTypes.END_ROD, cx, pos.getY() + 1.2, cz, 2, 0.25, 0.45, 0.25, 0.02);
        }
    }

    private static void refreshAuraEffect(
            Player player,
            Holder<MobEffect> effect,
            int durationTicks,
            int amplifier,
            int refreshThreshold
    ) {
        MobEffectInstance existing = player.getEffect(effect);
        int curDur = existing != null ? existing.getDuration() : -1;
        int curAmp = existing != null ? existing.getAmplifier() : -1;
        if (FunctionalMachineV7Math.shouldRefreshAuraEffect(curDur, curAmp, amplifier, refreshThreshold)) {
            player.addEffect(new MobEffectInstance(effect, durationTicks, amplifier, true, false, true));
        }
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (!state.getValue(ACTIVE)) {
            return;
        }
        double cx = pos.getX() + 0.5;
        double cz = pos.getZ() + 0.5;
        if (random.nextInt(2) == 0) {
            double h = 1.0 + random.nextDouble() * 6.5;
            DustParticleOptions dust = random.nextBoolean() ? BeaconParticles.ROSE_BEAM : BeaconParticles.CYAN_BEAM;
            level.addParticle(dust, cx + (random.nextDouble() - 0.5) * 0.16, pos.getY() + h,
                    cz + (random.nextDouble() - 0.5) * 0.16, 0.0, 0.06, 0.0);
        }
        if (random.nextInt(4) == 0) {
            level.addParticle(ParticleTypes.END_ROD, cx, pos.getY() + 1.05, cz,
                    (random.nextDouble() - 0.5) * 0.02, 0.08, (random.nextDouble() - 0.5) * 0.02);
        }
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
        return state.getValue(ACTIVE) ? 15 : 0;
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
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
    protected FluidState getFluidState(BlockState state) {
        return state.getValue(WATERLOGGED) ? Fluids.WATER.getSource() : super.getFluidState(state);
    }

    @Override
    protected BlockState updateShape(
            BlockState state, LevelReader level, ScheduledTickAccess scheduledTickAccess,
            BlockPos pos, Direction direction, BlockPos neighborPos, BlockState neighborState, RandomSource random
    ) {
        if (state.getValue(WATERLOGGED)) {
            scheduledTickAccess.scheduleTick(pos, Fluids.WATER, Fluids.WATER.getTickDelay(level));
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return state.setValue(FACING, rotation.rotate(state.getValue(FACING)));
    }

    @Override
    protected BlockState mirror(BlockState state, Mirror mirror) {
        return state.rotate(mirror.getRotation(state.getValue(FACING)));
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType type) {
        return false;
    }
}
