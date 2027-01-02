package com.latexcraft.v3.blocks.flora;

import com.latexcraft.v2.flora.LatexFloraSoils;
import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v2.nature.SubmergedLatexFluid;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.tags.BlockTags;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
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
 * Multi-fluid-loggable ({@link LatexFluidLoggable}) ground flora block for LatexCraft V3 ferns,
 * grasses, bushes, spore caps, mushrooms, and surreal spire/volcanic flora.
 *
 * <p>Survives on all Latex Dimension soils ({@link LatexFloraSoils#isValidPlantingSoil}), vanilla
 * dirt/grass/moss, optional sturdy rock/volcanic substrates, and optional logs. Fluid-logs
 * seamlessly in water, Black Liquid Latex, White Liquid Latex, and Liquid Goo with zero air
 * pockets when placed along shorelines, marshes, or flooded caverns.
 */
public class V3GroundFloraBlock extends Block implements LatexFluidLoggable {
    public static final BooleanProperty WATERLOGGED = LatexFluidLoggable.WATERLOGGED;
    public static final EnumProperty<SubmergedLatexFluid> LATEX_FLUID = LatexFluidLoggable.LATEX_FLUID;

    private final VoxelShape shape;
    private final boolean allowSturdyRock;
    private final boolean allowLogs;
    private final @Nullable DustParticleOptions ambientParticle;
    private final int particleChance;

    public V3GroundFloraBlock(
            VoxelShape shape,
            boolean allowSturdyRock,
            boolean allowLogs,
            int particleRgb,
            int particleChance,
            BlockBehaviour.Properties properties
    ) {
        super(properties);
        this.shape = shape;
        this.allowSturdyRock = allowSturdyRock;
        this.allowLogs = allowLogs;
        this.ambientParticle = particleRgb > 0 ? new DustParticleOptions(particleRgb, 0.56F) : null;
        this.particleChance = Math.max(8, particleChance);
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
        return this.shape;
    }

    @Override
    protected VoxelShape getOcclusionShape(BlockState state) {
        return Shapes.empty();
    }

    @Override
    protected boolean useShapeForLightOcclusion(BlockState state) {
        return false;
    }

    protected boolean canSurviveOnSupport(BlockState below, LevelReader level, BlockPos belowPos) {
        if (below.isAir()) {
            return false;
        }
        if (LatexFloraSoils.isValidPlantingSoil(below)) {
            return true;
        }
        if (this.allowLogs && below.is(BlockTags.LOGS)) {
            return true;
        }
        if (this.allowSturdyRock) {
            if (below.is(Blocks.OBSIDIAN)
                    || below.is(Blocks.CRYING_OBSIDIAN)
                    || below.is(Blocks.BASALT)
                    || below.is(Blocks.BLACKSTONE)
                    || below.is(Blocks.MAGMA_BLOCK)
                    || below.is(Blocks.NETHERRACK)
                    || below.is(Blocks.DEEPSLATE)) {
                return true;
            }
            return LatexFloraSoils.isValidPropSupport(below, level, belowPos);
        }
        return false;
    }

    @Override
    protected boolean canSurvive(BlockState state, LevelReader level, BlockPos pos) {
        BlockPos belowPos = pos.below();
        if (level.isOutsideBuildHeight(belowPos)) {
            return false;
        }
        return canSurviveOnSupport(level.getBlockState(belowPos), level, belowPos);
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
        if (this.ambientParticle != null && random.nextInt(this.particleChance) == 0) {
            double x = pos.getX() + 0.22 + random.nextDouble() * 0.56;
            double y = pos.getY() + 0.24 + random.nextDouble() * 0.52;
            double z = pos.getZ() + 0.22 + random.nextDouble() * 0.56;
            level.addParticle(this.ambientParticle, x, y, z, 0.0, 0.015, 0.0);
        }
    }
}
