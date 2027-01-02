package com.latexcraft.compat.jei;

import com.latexcraft.ModIds;
import com.latexcraft.fluid.FluidRegistry;
import mezz.jei.api.gui.builder.IRecipeLayoutBuilder;
import mezz.jei.api.gui.builder.IRecipeSlotBuilder;
import mezz.jei.api.gui.drawable.IDrawableAnimated;
import mezz.jei.api.gui.drawable.IDrawableStatic;
import mezz.jei.api.gui.placement.HorizontalAlignment;
import mezz.jei.api.gui.widgets.IRecipeExtrasBuilder;
import mezz.jei.api.helpers.IGuiHelper;
import mezz.jei.api.recipe.IFocusGroup;
import mezz.jei.api.recipe.RecipeIngredientRole;
import mezz.jei.api.recipe.category.AbstractRecipeCategory;
import mezz.jei.api.recipe.types.IRecipeType;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;

/**
 * JEI 26.4 recipe category documenting standalone tree-log latex tapping
 * ({@code #minecraft:logs} + {@code latex_tap} -&gt; {@code liquid_latex} / {@code raw_latex_bottle}).
 *
 * <p>Uses bespoke V3 dark-obsidian / neon-cyan card &amp; widget drawables from
 * {@code textures/gui/v3/jei_cards.png} sized {@code 176x76} so BOTH English and Italian rate lines
 * and multi-line mounting instructions fit cleanly inside the recessed info tray with zero text
 * overlap or bottom clipping.
 */
public final class LatexTapRecipeCategory extends AbstractRecipeCategory<LatexTapJeiRecipe> {
    public static final IRecipeType<LatexTapJeiRecipe> RECIPE_TYPE =
            IRecipeType.create(ModIds.MOD_ID, "latex_tapping", LatexTapJeiRecipe.class);

    public static final Identifier JEI_ATLAS = ModIds.id("textures/gui/v3/jei_cards.png");
    public static final int WIDTH = 186;
    public static final int HEIGHT = 76;

    private static final int COL_RATE = 0xFF7CE8FF;
    private static final int COL_HINT = 0xFFC2CADC;

    private final IGuiHelper guiHelper;
    private final IDrawableStatic cardBackdrop;
    private final IDrawableStatic darkSlotBg;
    private final IDrawableStatic outputSlotBg;
    private final IDrawableStatic fluidOverlay;
    private final IDrawableStatic arrowEmpty;
    private final IDrawableStatic plusSign;

    public LatexTapRecipeCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.latex_tap"),
                guiHelper.createDrawableItemLike(FluidRegistry.LATEX_TAP.get()),
                WIDTH,
                HEIGHT
        );
        this.guiHelper = guiHelper;
        this.cardBackdrop = guiHelper.drawableBuilder(JEI_ATLAS, 0, 72, WIDTH, HEIGHT)
                .setTextureSize(256, 256).build();
        this.darkSlotBg = guiHelper.drawableBuilder(JEI_ATLAS, 192, 0, 18, 18)
                .setTextureSize(256, 256).build();
        this.outputSlotBg = guiHelper.drawableBuilder(JEI_ATLAS, 192, 20, 26, 26)
                .setTextureSize(256, 256).build();
        this.fluidOverlay = guiHelper.drawableBuilder(JEI_ATLAS, 192, 48, 16, 16)
                .setTextureSize(256, 256).build();
        this.arrowEmpty = guiHelper.drawableBuilder(JEI_ATLAS, 192, 86, 26, 16)
                .setTextureSize(256, 256).build();
        this.plusSign = guiHelper.drawableBuilder(JEI_ATLAS, 226, 106, 12, 12)
                .setTextureSize(256, 256).build();
    }

    @Override
    public void setRecipe(IRecipeLayoutBuilder builder, LatexTapJeiRecipe recipe, IFocusGroup focuses) {
        // 1. Target wooden log (#minecraft:logs) at (x=14, y=10)
        builder.addInputSlot(14, 10)
                .setBackground(this.darkSlotBg, -1, -1)
                .setSlotName("log_input")
                .addItemStacks(recipe.logInputs())
                .addRichTooltipCallback((slotView, tooltip) ->
                        tooltip.add(Component.translatable("jei.latexcraft.tap.log_tooltip")
                                .withStyle(ChatFormatting.GRAY)));

        // 2. Tree Latex Tap mounted on the log at (x=54, y=10)
        if (!recipe.tapStack().isEmpty()) {
            builder.addSlot(RecipeIngredientRole.CRAFTING_STATION, 54, 10)
                    .setBackground(this.darkSlotBg, -1, -1)
                    .setSlotName("latex_tap")
                    .add(recipe.tapStack());
        }

        // 3. Collection vessel: Latex Vat below (VAT_DRIP) OR Glass Bottle input (BOTTLE_FILL) at (x=78, y=10)
        if (!recipe.secondaryStack().isEmpty()) {
            RecipeIngredientRole role = recipe.mode() == LatexTapJeiRecipe.Mode.BOTTLE_FILL
                    ? RecipeIngredientRole.INPUT
                    : RecipeIngredientRole.CRAFTING_STATION;
            String tooltipKey = recipe.mode() == LatexTapJeiRecipe.Mode.BOTTLE_FILL
                    ? "jei.latexcraft.tap.bottle_tooltip"
                    : "jei.latexcraft.tap.vat_tooltip";
            builder.addSlot(role, 78, 10)
                    .setBackground(this.darkSlotBg, -1, -1)
                    .setSlotName("collection_vessel")
                    .add(recipe.secondaryStack())
                    .addRichTooltipCallback((slotView, tooltip) ->
                            tooltip.add(Component.translatable(tooltipKey).withStyle(ChatFormatting.GRAY)));
        }

        // 4. Output: Liquid Latex fluid (VAT_DRIP) OR Raw Latex Bottle item (BOTTLE_FILL) at (x=146, y=10)
        IRecipeSlotBuilder outputSlot = builder.addOutputSlot(146, 10)
                .setBackground(this.outputSlotBg, -5, -5)
                .setSlotName("tap_output");
        if (recipe.mode() == LatexTapJeiRecipe.Mode.VAT_DRIP) {
            outputSlot.setOverlay(this.fluidOverlay, 0, 0);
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
        // Dark-obsidian studio card backdrop with spacious 2-band info tray
        builder.addDrawableWidget(this.cardBackdrop).setPosition(0, 0);

        // Plus sign between log slot (13..31) and tap slot (53..71)
        builder.addDrawableWidget(this.plusSign).setPosition(36, 12);

        // Animated cyan extraction arrow between vessel slot (77..95) and output pedestal (141..167)
        builder.addDrawableWidget(this.arrowEmpty).setPosition(104, 10);
        IDrawableAnimated animArrow = this.guiHelper
                .drawableBuilder(JEI_ATLAS, 220, 86, 26, 16)
                .setTextureSize(256, 256)
                .buildAnimated(Math.max(20, recipe.totalCycleTicks()), IDrawableAnimated.StartDirection.LEFT, false);
        builder.addDrawableWidget(animArrow).setPosition(104, 10);

        // Rate / interaction summary line (width=174 gives clean padding around both EN 146px and IT 166px)
        Component rateLine = recipe.mode() == LatexTapJeiRecipe.Mode.VAT_DRIP
                ? Component.translatable(
                        "jei.latexcraft.tap.drip_rate",
                        recipe.dripAmountMb(),
                        LatexTapJeiRecipe.formatSeconds(recipe.dripIntervalTicks()) + "s")
                : Component.translatable(
                        "jei.latexcraft.tap.bottle_hint",
                        recipe.fluidOutputMb(),
                        LatexTapJeiRecipe.formatSeconds(recipe.totalCycleTicks()) + "s");

        builder.addText(rateLine, WIDTH - 12, 10)
                .setPosition(6, 39)
                .setColor(COL_RATE)
                .setTextAlignment(HorizontalAlignment.CENTER);

        // Mounting instruction line (generous 2-line height=20 inside y=51..71 -> zero overlap or bottom clipping)
        builder.addText(Component.translatable("jei.latexcraft.tap.log_hint"), WIDTH - 16, 20)
                .setPosition(8, 52)
                .setColor(COL_HINT)
                .setLineSpacing(1)
                .setTextAlignment(HorizontalAlignment.CENTER);
    }
}
