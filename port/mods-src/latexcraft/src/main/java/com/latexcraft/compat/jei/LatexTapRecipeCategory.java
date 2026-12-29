package com.latexcraft.compat.jei;

import com.latexcraft.ModIds;
import com.latexcraft.fluid.FluidRegistry;
import mezz.jei.api.gui.builder.IRecipeLayoutBuilder;
import mezz.jei.api.gui.builder.IRecipeSlotBuilder;
import mezz.jei.api.gui.placement.HorizontalAlignment;
import mezz.jei.api.gui.widgets.IRecipeExtrasBuilder;
import mezz.jei.api.helpers.IGuiHelper;
import mezz.jei.api.recipe.IFocusGroup;
import mezz.jei.api.recipe.RecipeIngredientRole;
import mezz.jei.api.recipe.category.AbstractRecipeCategory;
import mezz.jei.api.recipe.types.IRecipeType;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;

/**
 * JEI 26.4 recipe category documenting standalone tree-log latex tapping
 * ({@code #minecraft:logs} + {@code latex_tap} -&gt; {@code liquid_latex} / {@code raw_latex_bottle}).
 */
public final class LatexTapRecipeCategory extends AbstractRecipeCategory<LatexTapJeiRecipe> {
    public static final IRecipeType<LatexTapJeiRecipe> RECIPE_TYPE =
            IRecipeType.create(ModIds.MOD_ID, "latex_tapping", LatexTapJeiRecipe.class);

    public static final int WIDTH = 152;
    public static final int HEIGHT = 60;

    private static final int TEXT_COLOR = 0xFF808080;

    public LatexTapRecipeCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.latex_tap"),
                guiHelper.createDrawableItemLike(FluidRegistry.LATEX_TAP.get()),
                WIDTH,
                HEIGHT
        );
    }

    @Override
    public void setRecipe(IRecipeLayoutBuilder builder, LatexTapJeiRecipe recipe, IFocusGroup focuses) {
        // 1. Target wooden log (#minecraft:logs) at (x=8, y=10)
        builder.addInputSlot(8, 10)
                .setStandardSlotBackground()
                .setSlotName("log_input")
                .addItemStacks(recipe.logInputs())
                .addRichTooltipCallback((slotView, tooltip) ->
                        tooltip.add(Component.translatable("jei.latexcraft.tap.log_tooltip")
                                .withStyle(ChatFormatting.GRAY)));

        // 2. Tree Latex Tap mounted on the log at (x=46, y=10)
        if (!recipe.tapStack().isEmpty()) {
            builder.addSlot(RecipeIngredientRole.CRAFTING_STATION, 46, 10)
                    .setStandardSlotBackground()
                    .setSlotName("latex_tap")
                    .add(recipe.tapStack());
        }

        // 3. Collection vessel: Latex Vat below (VAT_DRIP) OR Glass Bottle input (BOTTLE_FILL) at (x=68, y=10)
        if (!recipe.secondaryStack().isEmpty()) {
            RecipeIngredientRole role = recipe.mode() == LatexTapJeiRecipe.Mode.BOTTLE_FILL
                    ? RecipeIngredientRole.INPUT
                    : RecipeIngredientRole.CRAFTING_STATION;
            String tooltipKey = recipe.mode() == LatexTapJeiRecipe.Mode.BOTTLE_FILL
                    ? "jei.latexcraft.tap.bottle_tooltip"
                    : "jei.latexcraft.tap.vat_tooltip";
            builder.addSlot(role, 68, 10)
                    .setStandardSlotBackground()
                    .setSlotName("collection_vessel")
                    .add(recipe.secondaryStack())
                    .addRichTooltipCallback((slotView, tooltip) ->
                            tooltip.add(Component.translatable(tooltipKey).withStyle(ChatFormatting.GRAY)));
        }

        // 4. Output: Liquid Latex fluid (VAT_DRIP) OR Raw Latex Bottle item (BOTTLE_FILL) at (x=124, y=10)
        IRecipeSlotBuilder outputSlot = builder.addOutputSlot(124, 10)
                .setOutputSlotBackground()
                .setSlotName("tap_output");
        if (recipe.mode() == LatexTapJeiRecipe.Mode.VAT_DRIP) {
            outputSlot.setFluidRenderer(recipe.fluidOutputMb(), false, 16, 16);
            if (FluidRegistry.LIQUID_LATEX.isBound()) {
                outputSlot.add(FluidRegistry.LIQUID_LATEX.get(), recipe.fluidOutputMb());
            }
        } else if (!recipe.itemOutput().isEmpty()) {
            outputSlot.add(recipe.itemOutput());
        }
    }

    @Override
    public void createRecipeExtras(IRecipeExtrasBuilder builder, LatexTapJeiRecipe recipe, IFocusGroup focuses) {
        // Plus sign between log slot (x=8..25) and tap slot (x=46..63)
        builder.addRecipePlusSignWidget()
                .setPosition(29, 12);

        // Animated extraction arrow between vessel slot (x=68..85) and output slot (x=119..145)
        builder.addAnimatedRecipeArrowWidget(recipe.totalCycleTicks())
                .setPosition(90, 10);

        // Rate / interaction summary line
        Component rateLine = recipe.mode() == LatexTapJeiRecipe.Mode.VAT_DRIP
                ? Component.translatable(
                        "jei.latexcraft.tap.drip_rate",
                        recipe.dripAmountMb(),
                        LatexTapJeiRecipe.formatSeconds(recipe.dripIntervalTicks()))
                : Component.translatable(
                        "jei.latexcraft.tap.bottle_hint",
                        recipe.fluidOutputMb(),
                        LatexTapJeiRecipe.formatSeconds(recipe.totalCycleTicks()));

        builder.addText(rateLine, WIDTH - 8, 10)
                .setPosition(4, 36)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.CENTER);

        // Mounting instruction line
        builder.addText(Component.translatable("jei.latexcraft.tap.log_hint"), WIDTH - 8, 10)
                .setPosition(4, 48)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.CENTER);
    }
}
