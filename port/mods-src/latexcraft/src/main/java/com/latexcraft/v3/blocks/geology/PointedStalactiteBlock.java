package com.latexcraft.v3.blocks.geology;

import com.latexcraft.v2.flora.LatexFloraSoils;
import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v2.nature.SubmergedLatexFluid;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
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
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Bidirectional ceiling-hanging or floor-standing tapered stalactite, stalagmite, emissive-tipped
 * obsidian needle, or abyssal bioluminescent fang.
 *
 * <p>Uses {@link BlockStateProperties#HANGING} alongside {@link LatexFluidLoggable} so formations
 * attach naturally to cavern ceilings, spire shafts, or underwater trenches without air pockets.
 */
public class PointedStalactiteBlock extends Block implements LatexFluidLoggable {

    public static final BooleanProperty HANGING = BlockStateProperties.HANGING;
    public static final BooleanProperty WATERLOGGED = LatexFluidLoggable.WATERLOGGED;
    public static final EnumProperty<SubmergedLatexFluid> LATEX_FLUID = LatexFluidLoggable.LATEX_FLUID;

    private final VoxelShape standingShape;
    private final VoxelShape hangingShape;
    private final @Nullable DustParticleOptions ambientParticle;
    private final boolean dripDownward;
    private final int particleRarity;

    public PointedStalactiteBlock(
            boolean defaultHanging,
            VoxelShape standingShape,
            VoxelShape hangingShape,
            int particleRgb,
            boolean dripDownward,
            int particleRarity,
            BlockBehaviour.Properties properties
    ) {
        super(properties);
        this.standingShape = standingShape;
        this.hangingShape = hangingShape;
        this.ambientParticle = particleRgb > 0 ? new DustParticleOptions(particleRgb, 0.58F) : null;
        this.dripDownward = dripDownward;
        this.particleRarity = Math.max(4, particleRarity);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(HANGING, defaultHanging)
                .setValue(WATERLOGGED, false)
                .setValue(LATEX_FLUID, SubmergedLatexFluid.NONE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(HANGING, WATERLOGGED, LATEX_FLUID);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return state.getValue(HANGING) ? this.hangingShape : this.standingShape;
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
        if (state.getValue(HANGING)) {
            BlockPos abovePos = pos.above();
            if (level.isOutsideBuildHeight(abovePos)) {
                return false;
            }
            BlockState above = level.getBlockState(abovePos);
            return (above.getBlock() instanceof PointedStalactiteBlock && above.getValue(HANGING))
                    || above.isFaceSturdy(level, abovePos, Direction.DOWN);
        }
        BlockPos belowPos = pos.below();
        if (level.isOutsideBuildHeight(belowPos)) {
            return false;
        }
        BlockState below = level.getBlockState(belowPos);
        return (below.getBlock() instanceof PointedStalactiteBlock && !below.getValue(HANGING))
                || below.getBlock() instanceof TaperedSpireBlock
                || LatexFloraSoils.isValidPropSupport(below, level, belowPos)
                || below.isFaceSturdy(level, belowPos, Direction.UP);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        Direction clicked = context.getClickedFace();

        BlockState base = LatexFluidLoggable.applyFluidState(this.defaultBlockState(), level.getFluidState(pos));
        boolean preferHanging;
        if (clicked == Direction.DOWN) {
            preferHanging = true;
        } else if (clicked == Direction.UP) {
            preferHanging = false;
        } else {
            preferHanging = context.getClickLocation().y - pos.getY() > 0.5;
        }

        BlockState primary = base.setValue(HANGING, preferHanging);
        if (primary.canSurvive(level, pos)) {
            return primary;
        }
        BlockState fallback = base.setValue(HANGING, !preferHanging);
        return fallback.canSurvive(level, pos) ? fallback : null;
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
        Direction supportDir = state.getValue(HANGING) ? Direction.UP : Direction.DOWN;
        if (direction == supportDir && !state.canSurvive(level, pos)) {
            return LatexFluidLoggable.getReplacementStateOnBreak(state);
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    private static final ThreadLocal<BlockPos.MutableBlockPos> ANIMATE_BELOW_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (this.ambientParticle == null || random.nextInt(this.particleRarity) != 0) {
            return;
        }
        if (state.getValue(HANGING) && this.dripDownward) {
            BlockPos.MutableBlockPos belowPos = ANIMATE_BELOW_CURSOR.get().set(pos.getX(), pos.getY() - 1, pos.getZ());
            if (!LatexFluidLoggable.isFluidLogged(state) && level.getBlockState(belowPos).isAir()) {
                double x = pos.getX() + 0.43 + random.nextDouble() * 0.14;
                double y = pos.getY() + 0.10;
                double z = pos.getZ() + 0.43 + random.nextDouble() * 0.14;
                level.addParticle(this.ambientParticle, x, y, z, 0.0, -0.055, 0.0);
            }
            return;
        }
        double x = pos.getX() + 0.36 + random.nextDouble() * 0.28;
        double y = state.getValue(HANGING)
                ? pos.getY() + 0.12 + random.nextDouble() * 0.25
                : pos.getY() + 0.68 + random.nextDouble() * 0.30;
        double z = pos.getZ() + 0.36 + random.nextDouble() * 0.28;
        double vy = state.getValue(HANGING) ? -0.015 : 0.022;
        level.addParticle(this.ambientParticle, x, y, z, 0.0, vy, 0.0);
    }
}
