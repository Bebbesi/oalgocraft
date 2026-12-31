package com.latexcraft.v2.nature;

import com.latexcraft.v2.fluid.ModFluidsV2;
import java.util.Optional;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.util.StringRepresentable;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import org.jetbrains.annotations.Nullable;

/**
 * LatexCraft-native submerged fluid property values stored alongside vanilla
 * {@code waterlogged} on {@link LatexFluidLoggable} blocks so aquatic flora, hydrothermal
 * chimneys, and cave formations sit seamlessly inside {@code black_liquid_latex_block},
 * {@code white_liquid_latex_block}, and {@code liquid_goo_block} with zero air pockets while
 * keeping vanilla {@code waterlogged=true} saves 100% compatible.
 */
public enum SubmergedLatexFluid implements StringRepresentable {
    NONE("none"),
    BLACK_LATEX("black_latex"),
    WHITE_LATEX("white_latex"),
    LIQUID_GOO("liquid_goo");

    private final String serializedName;

    SubmergedLatexFluid(String serializedName) {
        this.serializedName = serializedName;
    }

    @Override
    public String getSerializedName() {
        return this.serializedName;
    }

    /** Returns {@code true} when this value represents an active LatexCraft liquid. */
    public boolean isSubmerged() {
        return this != NONE;
    }

    /** Returns the bound {@link ModFluidsV2} source {@link Fluid}, or {@link Fluids#EMPTY}. */
    public Fluid getSourceFluid() {
        return switch (this) {
            case NONE -> Fluids.EMPTY;
            case BLACK_LATEX -> ModFluidsV2.BLACK_LIQUID_LATEX.isBound()
                    ? ModFluidsV2.BLACK_LIQUID_LATEX.get()
                    : Fluids.EMPTY;
            case WHITE_LATEX -> ModFluidsV2.WHITE_LIQUID_LATEX.isBound()
                    ? ModFluidsV2.WHITE_LIQUID_LATEX.get()
                    : Fluids.EMPTY;
            case LIQUID_GOO -> ModFluidsV2.LIQUID_GOO.isBound()
                    ? ModFluidsV2.LIQUID_GOO.get()
                    : Fluids.EMPTY;
        };
    }

    /** Returns the bound source {@link FluidState} for this fluid, or empty fluid state. */
    public FluidState getSourceFluidState() {
        return switch (this) {
            case NONE -> Fluids.EMPTY.defaultFluidState();
            case BLACK_LATEX -> ModFluidsV2.BLACK_LIQUID_LATEX.isBound()
                    ? ModFluidsV2.BLACK_LIQUID_LATEX.get().getSource()
                    : Fluids.EMPTY.defaultFluidState();
            case WHITE_LATEX -> ModFluidsV2.WHITE_LIQUID_LATEX.isBound()
                    ? ModFluidsV2.WHITE_LIQUID_LATEX.get().getSource()
                    : Fluids.EMPTY.defaultFluidState();
            case LIQUID_GOO -> ModFluidsV2.LIQUID_GOO.isBound()
                    ? ModFluidsV2.LIQUID_GOO.get().getSource()
                    : Fluids.EMPTY.defaultFluidState();
        };
    }

    /**
     * Returns the full source liquid {@link BlockState} to restore when a submerged block loses
     * support and breaks, or {@link Blocks#AIR} for {@link #NONE}.
     */
    public BlockState getLiquidBlockState() {
        return switch (this) {
            case NONE -> Blocks.AIR.defaultBlockState();
            case BLACK_LATEX -> ModFluidsV2.BLACK_LIQUID_LATEX_BLOCK.isBound()
                    ? ModFluidsV2.BLACK_LIQUID_LATEX_BLOCK.get().defaultBlockState()
                    : Blocks.AIR.defaultBlockState();
            case WHITE_LATEX -> ModFluidsV2.WHITE_LIQUID_LATEX_BLOCK.isBound()
                    ? ModFluidsV2.WHITE_LIQUID_LATEX_BLOCK.get().defaultBlockState()
                    : Blocks.AIR.defaultBlockState();
            case LIQUID_GOO -> ModFluidsV2.LIQUID_GOO_BLOCK.isBound()
                    ? ModFluidsV2.LIQUID_GOO_BLOCK.get().defaultBlockState()
                    : Blocks.AIR.defaultBlockState();
        };
    }

    /** Returns a filled bucket {@link ItemStack} matching this submerged fluid, or empty. */
    public ItemStack createBucketStack() {
        return switch (this) {
            case NONE -> ItemStack.EMPTY;
            case BLACK_LATEX -> ModFluidsV2.BLACK_LIQUID_LATEX_BUCKET.isBound()
                    ? new ItemStack(ModFluidsV2.BLACK_LIQUID_LATEX_BUCKET.get())
                    : ItemStack.EMPTY;
            case WHITE_LATEX -> ModFluidsV2.WHITE_LIQUID_LATEX_BUCKET.isBound()
                    ? new ItemStack(ModFluidsV2.WHITE_LIQUID_LATEX_BUCKET.get())
                    : ItemStack.EMPTY;
            case LIQUID_GOO -> ModFluidsV2.LIQUID_GOO_BUCKET.isBound()
                    ? new ItemStack(ModFluidsV2.LIQUID_GOO_BUCKET.get())
                    : ItemStack.EMPTY;
        };
    }

    /** Returns the bucket pickup sound for this submerged fluid, if present. */
    public Optional<SoundEvent> getPickupSound() {
        if (this == NONE) {
            return Optional.empty();
        }
        Fluid fluid = getSourceFluid();
        if (fluid != Fluids.EMPTY) {
            Optional<SoundEvent> sound = fluid.getPickupSound();
            if (sound.isPresent()) {
                return sound;
            }
        }
        return Optional.of(SoundEvents.BUCKET_FILL);
    }

    /** Maps a {@link Fluid} instance to its {@link SubmergedLatexFluid} constant (or {@link #NONE}). */
    public static SubmergedLatexFluid fromFluid(@Nullable Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return NONE;
        }
        if (ModFluidsV2.isBlackLatexFluid(fluid)) {
            return BLACK_LATEX;
        }
        if (ModFluidsV2.isWhiteLatexFluid(fluid)) {
            return WHITE_LATEX;
        }
        if (ModFluidsV2.isLiquidGooFluid(fluid)) {
            return LIQUID_GOO;
        }
        return NONE;
    }

    /** Maps a source {@link FluidState} to its {@link SubmergedLatexFluid} constant (or {@link #NONE}). */
    public static SubmergedLatexFluid fromSourceFluidState(@Nullable FluidState fluidState) {
        if (fluidState == null || fluidState.isEmpty() || !fluidState.isSource()) {
            return NONE;
        }
        return fromFluid(fluidState.getType());
    }

    /** Maps a placed LatexCraft liquid {@link Block} to its {@link SubmergedLatexFluid} constant. */
    public static SubmergedLatexFluid fromLiquidBlock(@Nullable Block block) {
        if (block == null) {
            return NONE;
        }
        if (ModFluidsV2.BLACK_LIQUID_LATEX_BLOCK.isBound() && block == ModFluidsV2.BLACK_LIQUID_LATEX_BLOCK.get()) {
            return BLACK_LATEX;
        }
        if (ModFluidsV2.WHITE_LIQUID_LATEX_BLOCK.isBound() && block == ModFluidsV2.WHITE_LIQUID_LATEX_BLOCK.get()) {
            return WHITE_LATEX;
        }
        if (ModFluidsV2.LIQUID_GOO_BLOCK.isBound() && block == ModFluidsV2.LIQUID_GOO_BLOCK.get()) {
            return LIQUID_GOO;
        }
        return NONE;
    }
}
