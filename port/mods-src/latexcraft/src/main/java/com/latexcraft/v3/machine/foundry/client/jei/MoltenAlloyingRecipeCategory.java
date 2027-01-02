package com.latexcraft.v3.machine.foundry.client.jei;

import com.latexcraft.v3.machine.foundry.FoundryLaminatorIds;
import com.latexcraft.v3.machine.foundry.ModFoundryLaminatorV3;
import com.latexcraft.v3.machine.foundry.MoltenAlloyingRecipe;
import com.latexcraft.v3.machine.foundry.MoltenFoundryLogic;
import com.latexcraft.v3.machine.foundry.client.MoltenFoundryScreen;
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
 * JEI 26.4 recipe category for the <strong>Molten Latex Foundry</strong>
 * ({@code latexcraft:molten_alloying}).
 */
public final class MoltenAlloyingRecipeCategory extends AbstractRecipeCategory<MoltenAlloyingRecipe> {
    public static final IRecipeType<MoltenAlloyingRecipe> RECIPE_TYPE = IRecipeType.create(
            FoundryLaminatorIds.MOD_ID,
            FoundryLaminatorIds.MOLTEN_ALLOYING_RECIPE,
            MoltenAlloyingRecipe.class
    );

    public static final int WIDTH = 156;
    public static final int HEIGHT = 66;
    private static final int TEXT_COLOR = 0xFF9A8B92;

    public MoltenAlloyingRecipeCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.molten_alloying"),
                guiHelper.createDrawableItemLike(ModFoundryLaminatorV3.MOLTEN_LATEX_FOUNDRY_BLOCK.get()),
                WIDTH,
                HEIGHT
        );
    }

    @Override
    public void setRecipe(IRecipeLayoutBuilder builder, MoltenAlloyingRecipe recipe, IFocusGroup focuses) {
        int fluidMb = recipe.fluidAmount();

        // 1. Molten Black Latex Lava reservoir slot
        IRecipeSlotBuilder fluidSlot = builder.addInputSlot(8, 10)
                .setStandardSlotBackground()
                .setSlotName("molten_latex_fluid");
        if (fluidMb > 0) {
            fluidSlot.setFluidRenderer(Math.max(1L, fluidMb), false, 16, 16);
            Fluid molten = ModFoundryLaminatorV3.getPreferredMoltenLatexFluid().orElse(null);
            if (molten != null) {
                fluidSlot.add(molten, fluidMb);
            }
            fluidSlot.addRichTooltipCallback((slotView, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.molten_foundry.fluid_tooltip", fluidMb)
                            .withStyle(ChatFormatting.RED)));
        }

        // 2. Primary solid alloy material slot
        builder.addInputSlot(32, 10)
                .setStandardSlotBackground()
                .setSlotName("primary_alloy")
                .add(recipe.primary());

        // 3. Optional secondary alloying flux slot
        IRecipeSlotBuilder secondarySlot = builder.addInputSlot(56, 10)
                .setStandardSlotBackground()
                .setSlotName("secondary_alloy");
        recipe.secondary().ifPresent(secondarySlot::add);

        // 4. Forged output slot
        builder.addOutputSlot(124, 10)
                .setOutputSlotBackground()
                .setSlotName("foundry_output")
                .add(recipe.result().create());
    }

    @Override
    public void createRecipeExtras(IRecipeExtrasBuilder builder, MoltenAlloyingRecipe recipe, IFocusGroup focuses) {
        int cookTime = recipe.cookingTime();
        int fluidMb = recipe.fluidAmount();
        float xp = recipe.experience();

        builder.addAnimatedRecipeArrowWidget(cookTime)
                .setPosition(84, 10);

        builder.addAnimatedRecipeFlameWidget(300)
                .setPosition(45, 33)
                .setTooltip(Component.translatable(
                        "jei.latexcraft.molten_foundry.power_tooltip",
                        MoltenFoundryLogic.DEFAULT_FE_PER_TICK,
                        MoltenFoundryLogic.MOLTEN_FUEL_COST_MB
                ));

        if (fluidMb > 0) {
            builder.addText(
                            Component.translatable("jei.latexcraft.molten_foundry.fluid_cost", fluidMb),
                            38,
                            10
                    )
                    .setPosition(2, 31)
                    .setColor(TEXT_COLOR)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }

        builder.addText(
                        Component.translatable("jei.latexcraft.molten_foundry.power_short"),
                        96,
                        10
                )
                .setPosition(4, 52)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.LEFT);

        builder.addText(
                        Component.translatable("jei.latexcraft.molten_foundry.time",
                                MoltenFoundryScreen.formatTicksAsSeconds(cookTime)),
                        74,
                        10
                )
                .setPosition(78, 36)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.CENTER);

        if (xp > 0.0F) {
            builder.addText(
                            Component.translatable("jei.latexcraft.molten_foundry.experience", formatXp(xp)),
                            52,
                            10
                    )
                    .setPosition(100, 52)
                    .setColor(TEXT_COLOR)
                    .setTextAlignment(HorizontalAlignment.RIGHT);
        }
    }

    private static String formatXp(float xp) {
        if (Math.abs(xp - Math.rint(xp)) < 1e-4) {
            return String.format(Locale.ROOT, "%.0f", xp);
        }
        return String.format(Locale.ROOT, "%.2f", xp).replaceAll("0$", "");
    }
}
