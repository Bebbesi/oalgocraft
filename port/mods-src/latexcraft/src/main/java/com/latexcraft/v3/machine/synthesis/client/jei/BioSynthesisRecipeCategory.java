package com.latexcraft.v3.machine.synthesis.client.jei;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v3.machine.synthesis.BioSynthesisRecipe;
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
 * JEI 26.4 recipe category for the Bioluminescent Resin Synthesizer ({@code latexcraft:bio_synthesis}).
 */
public final class BioSynthesisRecipeCategory extends AbstractRecipeCategory<BioSynthesisRecipe> {
    public static final IRecipeType<BioSynthesisRecipe> RECIPE_TYPE =
            IRecipeType.create(SynthesisIdsV3.MOD_ID, SynthesisIdsV3.RECIPE_BIO_SYNTHESIS, BioSynthesisRecipe.class);

    public static final int WIDTH = 160;
    public static final int HEIGHT = 64;

    private static final int TEXT_COLOR = 0xFF7AD6DE;

    public BioSynthesisRecipeCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.bio_synthesis"),
                guiHelper.createDrawableItemLike(ModSynthesisMachinesV3.BIO_RESIN_SYNTHESIZER_BLOCK.get()),
                WIDTH,
                HEIGHT
        );
    }

    @Override
    public void setRecipe(IRecipeLayoutBuilder builder, BioSynthesisRecipe recipe, IFocusGroup focuses) {
        int fluidMb = recipe.fluidAmount();

        IRecipeSlotBuilder fluidSlot = builder.addInputSlot(6, 10)
                .setStandardSlotBackground()
                .setSlotName("bio_fluid");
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
                    tooltip.add(Component.translatable("jei.latexcraft.bio_synthesis.fluid_tooltip", fluidMb)
                            .withStyle(ChatFormatting.AQUA)));
        }

        builder.addInputSlot(30, 10)
                .setStandardSlotBackground()
                .setSlotName("bio_primary")
                .add(recipe.primary());

        IRecipeSlotBuilder secSlot = builder.addInputSlot(52, 10)
                .setStandardSlotBackground()
                .setSlotName("bio_secondary");
        recipe.secondary().ifPresent(secSlot::add);

        builder.addOutputSlot(112, 10)
                .setOutputSlotBackground()
                .setSlotName("bio_output")
                .add(recipe.result().create());

        IRecipeSlotBuilder bypSlot = builder.addOutputSlot(136, 10)
                .setStandardSlotBackground()
                .setSlotName("bio_byproduct");
        recipe.byproduct().ifPresent(template -> {
            int pct = Math.round(recipe.byproductChance() * 100.0F);
            bypSlot.add(template.create());
            bypSlot.addRichTooltipCallback((slotView, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.bio_synthesis.byproduct_chance", pct)
                            .withStyle(ChatFormatting.AQUA)));
        });
    }

    @Override
    public void createRecipeExtras(IRecipeExtrasBuilder builder, BioSynthesisRecipe recipe, IFocusGroup focuses) {
        builder.addAnimatedRecipeArrowWidget(recipe.processingTime())
                .setPosition(76, 10);

        if (recipe.fluidAmount() > 0) {
            builder.addText(Component.literal(recipe.fluidAmount() + " mB"), 40, 10)
                    .setPosition(2, 32)
                    .setColor(TEXT_COLOR)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }

        builder.addText(
                        Component.translatable("jei.latexcraft.bio_synthesis.time",
                                SynthesisMath.formatTicksAsSeconds(recipe.processingTime())),
                        78, 10
                )
                .setPosition(76, 36)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.CENTER);

        if (recipe.byproduct().isPresent() && recipe.byproductChance() > 0.0F) {
            int pct = Math.round(recipe.byproductChance() * 100.0F);
            builder.addText(
                            Component.translatable("jei.latexcraft.bio_synthesis.byproduct_short", pct),
                            78, 10
                    )
                    .setPosition(76, 49)
                    .setColor(0xFF9DECF5)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }
    }
}
