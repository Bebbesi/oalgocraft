package com.latexcraft.v3.machine.synthesis.client.jei;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v3.machine.synthesis.LatexInfusionRecipe;
import com.latexcraft.v3.machine.synthesis.ModSynthesisMachinesV3;
import com.latexcraft.v3.machine.synthesis.SynthesisIdsV3;
import com.latexcraft.v3.machine.synthesis.SynthesisMath;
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
 * JEI 26.4 recipe category for the Latex-Steel Infusion Chamber ({@code latexcraft:latex_infusion}).
 */
public final class LatexInfusionRecipeCategory extends AbstractRecipeCategory<LatexInfusionRecipe> {
    public static final IRecipeType<LatexInfusionRecipe> RECIPE_TYPE =
            IRecipeType.create(SynthesisIdsV3.MOD_ID, SynthesisIdsV3.RECIPE_LATEX_INFUSION, LatexInfusionRecipe.class);

    public static final int WIDTH = 164;
    public static final int HEIGHT = 64;

    private static final int TEXT_COLOR = 0xFFD2A4EB;

    public LatexInfusionRecipeCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.latex_infusion"),
                guiHelper.createDrawableItemLike(ModSynthesisMachinesV3.LATEX_STEEL_INFUSER_BLOCK.get()),
                WIDTH,
                HEIGHT
        );
    }

    @Override
    public void setRecipe(IRecipeLayoutBuilder builder, LatexInfusionRecipe recipe, IFocusGroup focuses) {
        int fluidMb = recipe.fluidAmount();

        IRecipeSlotBuilder fluidSlot = builder.addInputSlot(6, 10)
                .setStandardSlotBackground()
                .setSlotName("infusion_fluid");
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
                    tooltip.add(Component.translatable("jei.latexcraft.latex_infusion.fluid_tooltip", fluidMb)
                            .withStyle(ChatFormatting.LIGHT_PURPLE)));
        }

        builder.addInputSlot(28, 10)
                .setStandardSlotBackground()
                .setSlotName("infusion_base")
                .add(recipe.base());

        builder.addInputSlot(48, 10)
                .setStandardSlotBackground()
                .setSlotName("infusion_core")
                .add(recipe.core());

        IRecipeSlotBuilder catSlot = builder.addInputSlot(68, 10)
                .setStandardSlotBackground()
                .setSlotName("infusion_catalyst");
        recipe.catalyst().ifPresent(catSlot::add);

        builder.addOutputSlot(132, 10)
                .setOutputSlotBackground()
                .setSlotName("infusion_output")
                .add(recipe.result().create());
    }

    @Override
    public void createRecipeExtras(IRecipeExtrasBuilder builder, LatexInfusionRecipe recipe, IFocusGroup focuses) {
        builder.addAnimatedRecipeArrowWidget(recipe.processingTime())
                .setPosition(94, 10);

        if (recipe.fluidAmount() > 0) {
            builder.addText(Component.literal(recipe.fluidAmount() + " mB"), 40, 10)
                    .setPosition(2, 34)
                    .setColor(TEXT_COLOR)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }

        builder.addText(
                        Component.translatable("jei.latexcraft.latex_infusion.pressure", recipe.minPressure()),
                        84, 10
                )
                .setPosition(2, 49)
                .setColor(recipe.minPressure() >= 500 ? 0xFFFFB86C : TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.LEFT);

        builder.addText(
                        Component.translatable("jei.latexcraft.latex_infusion.time",
                                SynthesisMath.formatTicksAsSeconds(recipe.processingTime())),
                        74, 10
                )
                .setPosition(88, 36)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.CENTER);
    }
}
