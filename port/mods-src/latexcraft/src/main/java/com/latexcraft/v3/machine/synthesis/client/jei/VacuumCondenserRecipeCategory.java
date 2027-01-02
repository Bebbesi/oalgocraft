package com.latexcraft.v3.machine.synthesis.client.jei;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v3.machine.synthesis.ModSynthesisMachinesV3;
import com.latexcraft.v3.machine.synthesis.SynthesisIdsV3;
import mezz.jei.api.gui.builder.IRecipeLayoutBuilder;
import mezz.jei.api.gui.builder.IRecipeSlotBuilder;
import mezz.jei.api.gui.placement.HorizontalAlignment;
import mezz.jei.api.gui.widgets.IRecipeExtrasBuilder;
import mezz.jei.api.helpers.IGuiHelper;
import mezz.jei.api.recipe.IFocusGroup;
import mezz.jei.api.recipe.RecipeIngredientRole;
import mezz.jei.api.recipe.category.AbstractRecipeCategory;
import mezz.jei.api.recipe.types.IRecipeType;
import net.minecraft.network.chat.Component;

/**
 * JEI 26.4 recipe category documenting all harvesting, tree/liquid pumping, and pearl condensation
 * workflows of the <strong>Vacuum Latex Condenser</strong>.
 */
public final class VacuumCondenserRecipeCategory extends AbstractRecipeCategory<VacuumCondenserJeiRecipe> {
    public static final IRecipeType<VacuumCondenserJeiRecipe> RECIPE_TYPE =
            IRecipeType.create(
                    SynthesisIdsV3.MOD_ID,
                    SynthesisIdsV3.JEI_VACUUM_CONDENSING,
                    VacuumCondenserJeiRecipe.class
            );

    public static final int WIDTH = 186;
    public static final int HEIGHT = 76;

    public VacuumCondenserRecipeCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.vacuum_condenser"),
                guiHelper.createDrawableItemLike(ModSynthesisMachinesV3.VACUUM_LATEX_CONDENSER_BLOCK.get()),
                WIDTH,
                HEIGHT
        );
    }

    @Override
    public void setRecipe(IRecipeLayoutBuilder builder, VacuumCondenserJeiRecipe recipe, IFocusGroup focuses) {
        if (!recipe.sourceIcon().isEmpty()) {
            builder.addSlot(RecipeIngredientRole.CRAFTING_STATION, 14, 10)
                    .setStandardSlotBackground()
                    .setSlotName("condenser_source")
                    .add(recipe.sourceIcon());
        }
        if (!recipe.containerInput().isEmpty()) {
            builder.addInputSlot(42, 10)
                    .setStandardSlotBackground()
                    .setSlotName("condenser_container")
                    .add(recipe.containerInput());
        }

        IRecipeSlotBuilder fluidOut = builder.addOutputSlot(118, 10)
                .setStandardSlotBackground()
                .setSlotName("condenser_fluid_out");
        if (recipe.fluidOutputMb() > 0 && FluidRegistry.LIQUID_LATEX.isBound()) {
            fluidOut.setFluidRenderer(recipe.fluidOutputMb(), false, 16, 16);
            fluidOut.add(FluidRegistry.LIQUID_LATEX.get(), recipe.fluidOutputMb());
        }

        if (!recipe.itemOutput().isEmpty()) {
            builder.addOutputSlot(148, 10)
                    .setOutputSlotBackground()
                    .setSlotName("condenser_item_out")
                    .add(recipe.itemOutput());
        }
    }

    @Override
    public void createRecipeExtras(IRecipeExtrasBuilder builder, VacuumCondenserJeiRecipe recipe, IFocusGroup focuses) {
        builder.addAnimatedRecipeArrowWidget(80)
                .setPosition(76, 10);

        builder.addText(Component.translatable(recipe.labelKey()), WIDTH - 12, 10)
                .setPosition(6, 34)
                .setColor(0xFF9DF8E0)
                .setTextAlignment(HorizontalAlignment.CENTER);

        builder.addText(Component.translatable(recipe.detailKey()), WIDTH - 12, 22)
                .setPosition(6, 48)
                .setColor(0xFFA0B0B0)
                .setLineSpacing(1)
                .setTextAlignment(HorizontalAlignment.CENTER);
    }
}
