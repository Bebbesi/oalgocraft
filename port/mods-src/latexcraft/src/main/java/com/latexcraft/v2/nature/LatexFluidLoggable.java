package com.latexcraft.v2.nature;

import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.LevelAccessor;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import org.jetbrains.annotations.Nullable;

/**
 * Multi-fluid logging contract extending vanilla {@link SimpleWaterloggedBlock}.
 *
 * <p>Blocks implementing {@code LatexFluidLoggable} declare BOTH {@link #WATERLOGGED}
 * ({@code waterlogged=false|true}) and {@link #LATEX_FLUID}
 * ({@code latex_fluid=none|black_latex|white_latex|liquid_goo}) so existing vanilla
 * {@code waterlogged=true} saves remain 100% compatible while allowing aquatic flora,
 * hydrothermal chimneys, and formations to sit natively inside Black Liquid Latex, White Liquid
 * Latex, and Liquid Goo with full bucket place/pickup and fluid-preserving break/update semantics.
 */
public interface LatexFluidLoggable extends SimpleWaterloggedBlock {

    BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;
    EnumProperty<SubmergedLatexFluid> LATEX_FLUID =
            EnumProperty.create("latex_fluid", SubmergedLatexFluid.class);

    /** Returns {@code true} if {@code state} holds either water or any LatexCraft liquid. */
    static boolean isFluidLogged(BlockState state) {
        return state.getValue(WATERLOGGED) || state.getValue(LATEX_FLUID).isSubmerged();
    }

    /** Returns {@code true} if {@code fluidState} is a source water or LatexCraft v2 fluid. */
    static boolean isSupportedSourceFluid(@Nullable FluidState fluidState) {
        if (fluidState == null || fluidState.isEmpty() || !fluidState.isSource()) {
            return false;
        }
        return fluidState.isSourceOfType(Fluids.WATER)
                || SubmergedLatexFluid.fromFluid(fluidState.getType()).isSubmerged();
    }

    /**
     * Resolves the active {@link FluidState} for a {@link LatexFluidLoggable} block:
     * {@link Fluids#WATER} if {@code waterlogged=true}, otherwise the bound {@code ModFluidsV2}
     * source fluid for {@code latex_fluid}, otherwise empty.
     */
    static FluidState resolveFluidState(BlockState state) {
        if (state.getValue(WATERLOGGED)) {
            return Fluids.WATER.getSource();
        }
        SubmergedLatexFluid latex = state.getValue(LATEX_FLUID);
        if (latex.isSubmerged()) {
            return latex.getSourceFluidState();
        }
        return Fluids.EMPTY.defaultFluidState();
    }

    /**
     * Applies a detected world {@link FluidState} onto a {@link LatexFluidLoggable} block state,
     * keeping {@code waterlogged} and {@code latex_fluid} mutually exclusive.
     */
    static BlockState applyFluidState(BlockState state, @Nullable FluidState fluidState) {
        if (fluidState == null || fluidState.isEmpty() || !fluidState.isSource()) {
            return state.setValue(WATERLOGGED, false).setValue(LATEX_FLUID, SubmergedLatexFluid.NONE);
        }
        if (fluidState.isSourceOfType(Fluids.WATER)) {
            return state.setValue(WATERLOGGED, true).setValue(LATEX_FLUID, SubmergedLatexFluid.NONE);
        }
        SubmergedLatexFluid latex = SubmergedLatexFluid.fromFluid(fluidState.getType());
        if (latex.isSubmerged()) {
            return state.setValue(WATERLOGGED, false).setValue(LATEX_FLUID, latex);
        }
        return state.setValue(WATERLOGGED, false).setValue(LATEX_FLUID, SubmergedLatexFluid.NONE);
    }

    /** Schedules a fluid tick for whichever fluid (water or latex/goo) is logged in {@code state}. */
    static void scheduleLoggedFluidTick(
            BlockState state,
            LevelReader level,
            ScheduledTickAccess scheduledTickAccess,
            BlockPos pos
    ) {
        if (state.getValue(WATERLOGGED)) {
            scheduledTickAccess.scheduleTick(pos, Fluids.WATER, Fluids.WATER.getTickDelay(level));
            return;
        }
        SubmergedLatexFluid latex = state.getValue(LATEX_FLUID);
        if (latex.isSubmerged()) {
            Fluid fluid = latex.getSourceFluid();
            if (fluid != Fluids.EMPTY) {
                scheduledTickAccess.scheduleTick(pos, fluid, fluid.getTickDelay(level));
            }
        }
    }

    /**
     * Returns the exact liquid block state to restore when {@code !canSurvive} triggers in
     * {@code updateShape}, or {@link Blocks#AIR} when the block was dry.
     */
    static BlockState getReplacementStateOnBreak(BlockState state) {
        if (state.getValue(WATERLOGGED)) {
            return Blocks.WATER.defaultBlockState();
        }
        SubmergedLatexFluid latex = state.getValue(LATEX_FLUID);
        if (latex.isSubmerged()) {
            return latex.getLiquidBlockState();
        }
        return Blocks.AIR.defaultBlockState();
    }

    @Override
    default boolean canPlaceLiquid(
            @Nullable LivingEntity user,
            BlockGetter level,
            BlockPos pos,
            BlockState state,
            FluidState fluidState
    ) {
        return !isFluidLogged(state) && isSupportedSourceFluid(fluidState);
    }

    @Override
    default boolean placeLiquid(
            LevelAccessor level,
            BlockPos pos,
            BlockState state,
            FluidState fluidState
    ) {
        if (!isFluidLogged(state) && isSupportedSourceFluid(fluidState)) {
            if (!level.isClientSide()) {
                level.setBlockAndUpdate(pos, applyFluidState(state, fluidState));
                Fluid fluid = fluidState.getType();
                level.scheduleTick(pos, fluid, fluid.getTickDelay(level));
            }
            return true;
        }
        return false;
    }

    @Override
    default ItemStack pickupBlock(
            @Nullable LivingEntity user,
            LevelAccessor level,
            BlockPos pos,
            BlockState state
    ) {
        if (state.getValue(WATERLOGGED)) {
            BlockState drained = state
                    .setValue(WATERLOGGED, false)
                    .setValue(LATEX_FLUID, SubmergedLatexFluid.NONE);
            level.setBlockAndUpdate(pos, drained);
            if (!drained.canSurvive(level, pos)) {
                level.destroyBlock(pos, true);
            }
            return new ItemStack(Items.WATER_BUCKET);
        }
        SubmergedLatexFluid latex = state.getValue(LATEX_FLUID);
        if (latex.isSubmerged()) {
            BlockState drained = state.setValue(LATEX_FLUID, SubmergedLatexFluid.NONE);
            level.setBlockAndUpdate(pos, drained);
            if (!drained.canSurvive(level, pos)) {
                level.destroyBlock(pos, true);
            }
            return latex.createBucketStack();
        }
        return ItemStack.EMPTY;
    }

    @Override
    default Optional<SoundEvent> getPickupSound(BlockState state) {
        if (state.getValue(WATERLOGGED)) {
            return Fluids.WATER.getPickupSound();
        }
        SubmergedLatexFluid latex = state.getValue(LATEX_FLUID);
        if (latex.isSubmerged()) {
            return latex.getPickupSound();
        }
        return SimpleWaterloggedBlock.super.getPickupSound();
    }
}
