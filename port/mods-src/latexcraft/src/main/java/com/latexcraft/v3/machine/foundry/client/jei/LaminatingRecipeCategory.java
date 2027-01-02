package com.latexcraft.v3.machine.foundry.client.jei;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v3.machine.foundry.FoundryLaminatorIds;
import com.latexcraft.v3.machine.foundry.LaminatingRecipe;
import com.latexcraft.v3.machine.foundry.ModFoundryLaminatorV3;
import com.latexcraft.v3.machine.foundry.SteelLaminatorLogic;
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
 * JEI 26.4 recipe category for the <strong>Steel-Rubber Laminator</strong>
 * ({@code latexcraft:laminating}).
 */
public final class LaminatingRecipeCategory extends AbstractRecipeCategory<LaminatingRecipe> {
    public static final IRecipeType<LaminatingRecipe> RECIPE_TYPE = IRecipeType.create(
            FoundryLaminatorIds.MOD_ID,
            FoundryLaminatorIds.LAMINATING_RECIPE,
            LaminatingRecipe.class
    );

    public static final int WIDTH = 156;
    public static final int HEIGHT = 66;
    private static final int TEXT_COLOR = 0xFF8B96A4;

    public LaminatingRecipeCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.laminating"),
                guiHelper.createDrawableItemLike(ModFoundryLaminatorV3.STEEL_RUBBER_LAMINATOR_BLOCK.get()),
                WIDTH,
                HEIGHT
        );
    }

    @Override
    public void setRecipe(IRecipeLayoutBuilder builder, LaminatingRecipe recipe, IFocusGroup focuses) {
        int fluidMb = recipe.fluidAmount();

        // 1. Optional liquid latex bonding adhesive tank slot
        IRecipeSlotBuilder fluidSlot = builder.addInputSlot(8, 10)
                .setStandardSlotBackground()
                .setSlotName("bonding_latex_fluid");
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
                    tooltip.add(Component.translatable("jei.latexcraft.steel_laminator.fluid_tooltip", fluidMb)
                            .withStyle(ChatFormatting.GRAY)));
        } else {
            fluidSlot.addRichTooltipCallback((slotView, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.steel_laminator.dry_bond_tooltip")
                            .withStyle(ChatFormatting.DARK_GRAY)));
        }

        // 2. Structural plate/metal substrate slot
        builder.addInputSlot(32, 10)
                .setStandardSlotBackground()
                .setSlotName("base_substrate")
                .add(recipe.base());

        // 3. Vulcanized elastomer/latex layer slot
        builder.addInputSlot(56, 10)
                .setStandardSlotBackground()
                .setSlotName("elastomer_layer")
                .add(recipe.layer());

        // 4. Laminated output slot
        builder.addOutputSlot(124, 10)
                .setOutputSlotBackground()
                .setSlotName("laminator_output")
                .add(recipe.result().create());
    }

    @Override
    public void createRecipeExtras(IRecipeExtrasBuilder builder, LaminatingRecipe recipe, IFocusGroup focuses) {
        int pressTime = recipe.pressingTime();
        int fluidMb = recipe.fluidAmount();
        float xp = recipe.experience();

        builder.addAnimatedRecipeArrowWidget(pressTime)
                .setPosition(84, 10);

        builder.addAnimatedRecipeFlameWidget(300)
                .setPosition(45, 33)
                .setTooltip(Component.translatable(
                        "jei.latexcraft.steel_laminator.power_tooltip",
                        SteelLaminatorLogic.DEFAULT_FE_PER_TICK
                ));

        if (fluidMb > 0) {
            builder.addText(
                            Component.translatable("jei.latexcraft.steel_laminator.fluid_cost", fluidMb),
                            38,
                            10
                    )
                    .setPosition(2, 31)
                    .setColor(TEXT_COLOR)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }

        builder.addText(
                        Component.translatable("jei.latexcraft.steel_laminator.power_short"),
                        96,
                        10
                )
                .setPosition(4, 52)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.LEFT);

        builder.addText(
                        Component.translatable("jei.latexcraft.steel_laminator.time",
                                MoltenFoundryScreen.formatTicksAsSeconds(pressTime)),
                        74,
                        10
                )
                .setPosition(78, 36)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.CENTER);

        if (xp > 0.0F) {
            builder.addText(
                            Component.translatable("jei.latexcraft.steel_laminator.experience", formatXp(xp)),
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
