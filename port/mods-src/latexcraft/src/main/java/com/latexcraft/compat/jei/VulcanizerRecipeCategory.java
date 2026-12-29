package com.latexcraft.compat.jei;

import com.latexcraft.ModConfig;
import com.latexcraft.ModIds;
import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.machine.MachineRegistry;
import com.latexcraft.machine.VulcanizerLogic;
import com.latexcraft.machine.VulcanizerRecipe;
import java.util.Locale;
import mezz.jei.api.gui.builder.IRecipeLayoutBuilder;
import mezz.jei.api.gui.builder.IRecipeSlotBuilder;
import mezz.jei.api.gui.placement.HorizontalAlignment;
import mezz.jei.api.gui.widgets.IRecipeExtrasBuilder;
import mezz.jei.api.helpers.IGuiHelper;
import mezz.jei.api.recipe.IFocusGroup;
import mezz.jei.api.recipe.category.AbstractRecipeCategory;
import mezz.jei.api.recipe.types.IRecipeType;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.world.level.material.Fluid;

/**
 * JEI 26.4 recipe category for the standalone Latex Vulcanizer ({@code latexcraft:vulcanizing}).
 *
 * <p>Displays liquid latex fluid cost (mB, supporting both {@code latexcraft:liquid_latex} and
 * optional {@code industrialforegoing:latex}), primary input slot, optional catalyst slot,
 * furnace-fuel / FE power indicator, curing time, XP reward, and output stack.
 */
public final class VulcanizerRecipeCategory extends AbstractRecipeCategory<VulcanizerRecipe> {
    public static final IRecipeType<VulcanizerRecipe> RECIPE_TYPE =
            IRecipeType.create(ModIds.MOD_ID, ModIds.VULCANIZER_RECIPE, VulcanizerRecipe.class);

    public static final int WIDTH = 152;
    public static final int HEIGHT = 64;

    private static final int TEXT_COLOR = 0xFF808080;

    public VulcanizerRecipeCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.vulcanizer"),
                guiHelper.createDrawableItemLike(MachineRegistry.VULCANIZER_BLOCK.get()),
                WIDTH,
                HEIGHT
        );
    }

    @Override
    public void setRecipe(IRecipeLayoutBuilder builder, VulcanizerRecipe recipe, IFocusGroup focuses) {
        int fluidMb = recipe.fluidAmount();

        // 1. Liquid Latex fluid tank slot (x=8, y=10)
        IRecipeSlotBuilder fluidSlot = builder.addInputSlot(8, 10)
                .setStandardSlotBackground()
                .setSlotName("latex_fluid");
        if (fluidMb > 0) {
            fluidSlot.setFluidRenderer(Math.max(1L, fluidMb), false, 16, 16);
            Fluid ownLatex = FluidRegistry.LIQUID_LATEX.isBound() ? FluidRegistry.LIQUID_LATEX.get() : null;
            if (ownLatex != null) {
                fluidSlot.add(ownLatex, fluidMb);
            }
            Fluid ifLatex = IndustrialForegoingCompat.getIfLatexFluid().orElse(null);
            if (ifLatex != null && ifLatex != ownLatex) {
                fluidSlot.add(ifLatex, fluidMb);
            }
            fluidSlot.addRichTooltipCallback((slotView, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.vulcanizer.fluid_tooltip", fluidMb)
                            .withStyle(ChatFormatting.GRAY)));
        } else {
            fluidSlot.addRichTooltipCallback((slotView, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.vulcanizer.no_fluid_tooltip")
                            .withStyle(ChatFormatting.DARK_GRAY)));
        }

        // 2. Primary solid / bottle input slot (x=32, y=10)
        IRecipeSlotBuilder primarySlot = builder.addInputSlot(32, 10)
                .setStandardSlotBackground()
                .setSlotName("primary_input");
        recipe.primary().ifPresent(primarySlot::add);

        // 3. Optional curing catalyst slot (x=56, y=10)
        IRecipeSlotBuilder catalystSlot = builder.addInputSlot(56, 10)
                .setStandardSlotBackground()
                .setSlotName("catalyst_input");
        recipe.catalyst().ifPresent(ingredient -> {
            catalystSlot.add(ingredient);
            catalystSlot.addRichTooltipCallback((slotView, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.vulcanizer.catalyst_tooltip")
                            .withStyle(ChatFormatting.GRAY)));
        });

        // 4. Output cured item slot (x=120, y=10)
        builder.addOutputSlot(120, 10)
                .setOutputSlotBackground()
                .setSlotName("vulcanizer_output")
                .add(recipe.result().create());
    }

    @Override
    public void createRecipeExtras(IRecipeExtrasBuilder builder, VulcanizerRecipe recipe, IFocusGroup focuses) {
        int cookTime = VulcanizerLogic.computeEffectiveCookTime(recipe.cookingTime());
        int fluidMb = recipe.fluidAmount();
        float xp = recipe.experience();
        int fePerTick = ModConfig.vulcanizerFePerTick();

        // Animated curing arrow between catalyst slot (x=56..73) and output slot (x=115..141)
        builder.addAnimatedRecipeArrowWidget(cookTime)
                .setPosition(82, 10);

        // Animated heat flame beneath input slots with furnace-fuel / FE tooltip
        builder.addAnimatedRecipeFlameWidget(300)
                .setPosition(45, 33)
                .setTooltip(Component.translatable("jei.latexcraft.vulcanizer.power_tooltip", fePerTick));

        // Fluid cost readout directly below the fluid tank slot
        if (fluidMb > 0) {
            builder.addText(
                            Component.translatable("jei.latexcraft.vulcanizer.fluid_cost", fluidMb),
                            36,
                            10
                    )
                    .setPosition(2, 31)
                    .setColor(TEXT_COLOR)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }

        // Compact power source label (bottom-left)
        builder.addText(
                        Component.translatable("jei.latexcraft.vulcanizer.power_short"),
                        68,
                        10
                )
                .setPosition(4, 51)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.LEFT);

        // Curing time readout (bottom-right, upper line)
        builder.addText(
                        Component.translatable("jei.latexcraft.vulcanizer.time", formatSeconds(cookTime)),
                        74,
                        10
                )
                .setPosition(74, 36)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.CENTER);

        // Experience readout (bottom-right, lower line)
        if (xp > 0.0F) {
            builder.addText(
                            Component.translatable("jei.latexcraft.vulcanizer.experience", formatExperience(xp)),
                            74,
                            10
                    )
                    .setPosition(74, 49)
                    .setColor(TEXT_COLOR)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }
    }

    private static String formatSeconds(int ticks) {
        return LatexTapJeiRecipe.formatSeconds(ticks);
    }

    private static String formatExperience(float xp) {
        if (Math.abs(xp - Math.rint(xp)) < 1e-4) {
            return String.format(Locale.ROOT, "%.0f", xp);
        }
        return String.format(Locale.ROOT, "%.2f", xp).replaceAll("0$", "");
    }
}
