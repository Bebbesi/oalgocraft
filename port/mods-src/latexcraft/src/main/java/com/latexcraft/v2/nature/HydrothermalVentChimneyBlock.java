package com.latexcraft.v2.nature;

import com.latexcraft.v2.flora.LatexFloraSoils;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Waterloggable sculpted abyssal hydrothermal vent chimney
 * ({@code latexcraft:hydrothermal_vent_chimney}).
 *
 * <p>Stacks cleanly up to multi-block reef chimneys on submerged lagoon floors with
 * {@code waterlogged=true} (zero underwater air pockets!) and vents rising hydrothermal bubble
 * columns and bioluminescent cyan-amber thermal motes from its open chimney flue.
 */
public final class HydrothermalVentChimneyBlock extends Block implements LatexFluidLoggable {
    public static final BooleanProperty WATERLOGGED = LatexFluidLoggable.WATERLOGGED;
    public static final EnumProperty<SubmergedLatexFluid> LATEX_FLUID = LatexFluidLoggable.LATEX_FLUID;

    private static final VoxelShape SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 16.0, 14.0);

    private static final DustParticleOptions VENT_CYAN_PLUME =
            new DustParticleOptions(0x4CE4E8, 0.72F);
    private static final DustParticleOptions VENT_AMBER_HEAT =
            new DustParticleOptions(0xE8983C, 0.68F);

    private static final ThreadLocal<BlockPos.MutableBlockPos> ANIMATE_PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    public HydrothermalVentChimneyBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(WATERLOGGED, false)
                .setValue(LATEX_FLUID, SubmergedLatexFluid.NONE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(WATERLOGGED, LATEX_FLUID);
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
    protected boolean canSurvive(BlockState state, LevelReader level, BlockPos pos) {
        BlockPos belowPos = pos.below();
        if (level.isOutsideBuildHeight(belowPos)) {
            return false;
        }
        BlockState below = level.getBlockState(belowPos);
        if (below.is(this)) {
            return true;
        }
        return below.isFaceSturdy(level, belowPos, Direction.UP)
                || LatexFloraSoils.isValidPropSupport(below, level, belowPos)
                || LatexFloraSoils.isValidPlantingSoil(below);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        BlockState candidate = LatexFluidLoggable.applyFluidState(this.defaultBlockState(), level.getFluidState(pos));
        return candidate.canSurvive(level, pos) ? candidate : null;
    }

    @Override
    protected FluidState getFluidState(BlockState state) {
        return LatexFluidLoggable.resolveFluidState(state);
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
        LatexFluidLoggable.scheduleLoggedFluidTick(state, level, scheduledTickAccess, pos);
        if (direction == Direction.DOWN && !state.canSurvive(level, pos)) {
            return LatexFluidLoggable.getReplacementStateOnBreak(state);
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        // Only the open top chimney segment emits rising plumes (zero-GC MutableBlockPos probe)
        BlockPos.MutableBlockPos aboveProbe = ANIMATE_PROBE_POS.get();
        aboveProbe.set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (!level.isOutsideBuildHeight(aboveProbe)
                && level.isLoaded(aboveProbe)
                && level.getBlockState(aboveProbe).is(this)) {
            return;
        }
        double cx = pos.getX() + 0.5 + (random.nextDouble() - 0.5) * 0.24;
        double cy = pos.getY() + 1.04;
        double cz = pos.getZ() + 0.5 + (random.nextDouble() - 0.5) * 0.24;

        if (LatexFluidLoggable.isFluidLogged(state)) {
            if (random.nextInt(3) == 0) {
                level.addParticle(ParticleTypes.BUBBLE, cx, cy, cz, 0.0, 0.14, 0.0);
            }
            if (random.nextInt(5) == 0) {
                level.addParticle(ParticleTypes.BUBBLE_POP, cx, cy + 0.12, cz, 0.0, 0.08, 0.0);
            }
            if (random.nextInt(6) == 0) {
                level.addParticle(
                        random.nextBoolean() ? VENT_CYAN_PLUME : VENT_AMBER_HEAT,
                        cx,
                        cy + 0.06,
                        cz,
                        0.0,
                        0.045,
                        0.0
                );
            }
        } else if (random.nextInt(8) == 0) {
            level.addParticle(ParticleTypes.SMOKE, cx, cy, cz, 0.0, 0.05, 0.0);
            level.addParticle(VENT_AMBER_HEAT, cx, cy + 0.04, cz, 0.0, 0.03, 0.0);
        }
    }
}
