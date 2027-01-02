package com.latexcraft.v3.blocks.geology;

import com.latexcraft.v2.flora.LatexFloraSoils;
import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v2.nature.SubmergedLatexFluid;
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
 * Tapered volcanic thermal chimney vent spire ({@code latexcraft:v3_geo_spire_thermal_chimney_vent}).
 *
 * <p>Stacks into volcanic fumaroles on land and hydrothermal vents underwater via
 * {@link LatexFluidLoggable}, emitting rising smoke and molten amber embers in air or glowing
 * bubbles when submerged.
 */
public class ThermalVentSpireBlock extends Block implements LatexFluidLoggable {

    public static final BooleanProperty WATERLOGGED = LatexFluidLoggable.WATERLOGGED;
    public static final EnumProperty<SubmergedLatexFluid> LATEX_FLUID = LatexFluidLoggable.LATEX_FLUID;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(1.5, 0.0, 1.5, 14.5, 6.0, 14.5),
            Block.box(3.0, 6.0, 3.0, 13.0, 12.0, 13.0),
            Block.box(4.5, 12.0, 4.5, 11.5, 16.0, 11.5)
    );

    private static final DustParticleOptions EMBER_PLUME = new DustParticleOptions(0xFF7B28, 0.72F);
    private static final DustParticleOptions HYDRO_PLUME = new DustParticleOptions(0x3CF2E8, 0.68F);

    private static final ThreadLocal<BlockPos.MutableBlockPos> ABOVE_PROBE =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    public ThermalVentSpireBlock(BlockBehaviour.Properties properties) {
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
        if (below.is(this) || below.getBlock() instanceof TaperedSpireBlock) {
            return true;
        }
        return LatexFloraSoils.isValidPropSupport(below, level, belowPos)
                || below.isFaceSturdy(level, belowPos, Direction.UP);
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
        BlockPos.MutableBlockPos above = ABOVE_PROBE.get();
        above.set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (!level.isOutsideBuildHeight(above)
                && level.isLoaded(above)
                && level.getBlockState(above).is(this)) {
            return;
        }
        double cx = pos.getX() + 0.5 + (random.nextDouble() - 0.5) * 0.22;
        double cy = pos.getY() + 1.04;
        double cz = pos.getZ() + 0.5 + (random.nextDouble() - 0.5) * 0.22;
        if (LatexFluidLoggable.isFluidLogged(state)) {
            if (random.nextInt(3) == 0) {
                level.addParticle(ParticleTypes.BUBBLE, cx, cy, cz, 0.0, 0.13, 0.0);
            }
            if (random.nextInt(5) == 0) {
                level.addParticle(
                        random.nextBoolean() ? HYDRO_PLUME : EMBER_PLUME,
                        cx, cy + 0.05, cz, 0.0, 0.045, 0.0
                );
            }
        } else if (random.nextInt(6) == 0) {
            level.addParticle(ParticleTypes.SMOKE, cx, cy, cz, 0.0, 0.055, 0.0);
            level.addParticle(EMBER_PLUME, cx, cy + 0.04, cz, 0.0, 0.032, 0.0);
        }
    }
}
