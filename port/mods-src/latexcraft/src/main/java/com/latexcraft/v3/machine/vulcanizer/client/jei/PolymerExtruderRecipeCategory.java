package com.latexcraft.v3.machine.vulcanizer.client.jei;

import com.latexcraft.compat.jei.LatexTapJeiRecipe;
import com.latexcraft.v3.machine.vulcanizer.ModVulcanizerExtruderV3;
import com.latexcraft.v3.machine.vulcanizer.PolymerExtruderRecipe;
import com.latexcraft.v3.machine.vulcanizer.VulcanizerExtruderIds;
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

/**
 * JEI 26.4 recipe category for the V3 High-Pressure Polymer Extruder ({@code latexcraft:extruding}).
 */
public final class PolymerExtruderRecipeCategory extends AbstractRecipeCategory<PolymerExtruderRecipe> {
    public static final IRecipeType<PolymerExtruderRecipe> RECIPE_TYPE =
            IRecipeType.create(
                    VulcanizerExtruderIds.MOD_ID,
                    VulcanizerExtruderIds.EXTRUDING_RECIPE,
                    PolymerExtruderRecipe.class
            );

    public static final int WIDTH = 160;
    public static final int HEIGHT = 64;

    private static final int TEXT_COLOR = 0xFF808080;

    public PolymerExtruderRecipeCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.polymer_extruder"),
                guiHelper.createDrawableItemLike(ModVulcanizerExtruderV3.POLYMER_EXTRUDER_BLOCK.get()),
                WIDTH,
                HEIGHT
        );
    }

    @Override
    public void setRecipe(
            IRecipeLayoutBuilder builder, PolymerExtruderRecipe recipe, IFocusGroup focuses
    ) {
        builder.addInputSlot(14, 10)
                .setStandardSlotBackground()
                .setSlotName("polymer_input")
                .add(recipe.polymer());

        IRecipeSlotBuilder coreSlot = builder.addInputSlot(38, 10)
                .setStandardSlotBackground()
                .setSlotName("core_input");
        recipe.core().ifPresent(coreSlot::add);

        builder.addOutputSlot(104, 10)
                .setOutputSlotBackground()
                .setSlotName("extruder_output")
                .add(recipe.result().create());

        IRecipeSlotBuilder bpSlot = builder.addOutputSlot(132, 10)
                .setStandardSlotBackground()
                .setSlotName("extruder_byproduct");
        if (recipe.byproduct().isPresent() && recipe.byproductChance() > 0.0F) {
            int chancePct = Math.round(recipe.byproductChance() * 100.0F);
            bpSlot.add(recipe.byproduct().get().create());
            bpSlot.addRichTooltipCallback((slotView, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.byproduct_chance", chancePct)
                            .withStyle(ChatFormatting.YELLOW)));
        }
    }

    @Override
    public void createRecipeExtras(
            IRecipeExtrasBuilder builder, PolymerExtruderRecipe recipe, IFocusGroup focuses
    ) {
        int time = recipe.extrusionTime();
        int minPressure = recipe.minPressure();
        float xp = recipe.experience();

        builder.addAnimatedRecipeArrowWidget(time).setPosition(66, 10);
        builder.addAnimatedRecipeFlameWidget(300)
                .setPosition(27, 33)
                .setTooltip(Component.translatable(
                        "jei.latexcraft.polymer_extruder.power_tooltip", recipe.fePerTick()));

        builder.addText(
                        Component.translatable("jei.latexcraft.polymer_extruder.min_pressure", minPressure),
                        78,
                        10
                )
                .setPosition(4, 50)
                .setColor(minPressure >= 500 ? 0xFF9955DD : TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.LEFT);

        builder.addText(
                        Component.translatable(
                                "jei.latexcraft.vulcanizer.time", LatexTapJeiRecipe.formatSeconds(time) + "s"),
                        76,
                        10
                )
                .setPosition(82, 36)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.CENTER);

        if (xp > 0.0F) {
            builder.addText(
                            Component.translatable("jei.latexcraft.vulcanizer.experience", formatXp(xp)),
                            76,
                            10
                    )
                    .setPosition(82, 50)
                    .setColor(TEXT_COLOR)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }
    }

    private static String formatXp(float xp) {
        if (Math.abs(xp - Math.rint(xp)) < 1e-4) {
            return String.format(Locale.ROOT, "%.0f", xp);
        }
        return String.format(Locale.ROOT, "%.2f", xp).replaceAll("0$", "");
    }
}
