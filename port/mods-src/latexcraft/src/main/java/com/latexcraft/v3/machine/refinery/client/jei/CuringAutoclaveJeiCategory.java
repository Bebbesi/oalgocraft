package com.latexcraft.v3.machine.refinery.client.jei;

import com.latexcraft.v3.machine.refinery.AutoclaveRecipe;
import com.latexcraft.v3.machine.refinery.CuringAutoclaveLogic;
import com.latexcraft.v3.machine.refinery.RefineryIds;
import com.latexcraft.v3.machine.refinery.RefineryMachinesV3;
import com.latexcraft.v3.machine.refinery.client.PolymerCentrifugeScreen;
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
 * JEI 26.4 recipe category for the Pressurized Curing Autoclave ({@code latexcraft:autoclaving}).
 *
 * <p>Displays thermal fluid tank (molten latex / liquid goo / liquid latex), primary item, optional
 * reagent/seal, required chamber pressure in bars, enchantment preservation notice, curing time,
 * FE/t, XP, and autoclaved result.
 */
public final class CuringAutoclaveJeiCategory extends AbstractRecipeCategory<AutoclaveRecipe> {
    public static final IRecipeType<AutoclaveRecipe> RECIPE_TYPE =
            IRecipeType.create(RefineryIds.MOD_ID, RefineryIds.AUTOCLAVING_RECIPE, AutoclaveRecipe.class);

    public static final int WIDTH = 160;
    public static final int HEIGHT = 68;
    private static final int TEXT_COLOR = 0xFF968AA4;

    public CuringAutoclaveJeiCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.curing_autoclave"),
                guiHelper.createDrawableItemLike(RefineryMachinesV3.CURING_AUTOCLAVE_BLOCK.get()),
                WIDTH,
                HEIGHT
        );
    }

    @Override
    public void setRecipe(IRecipeLayoutBuilder builder, AutoclaveRecipe recipe, IFocusGroup focuses) {
        // 1. Pressurized fluid slot (x=8, y=10)
        IRecipeSlotBuilder fluidSlot = builder.addInputSlot(8, 10)
                .setStandardSlotBackground()
                .setSlotName("autoclave_fluid");
        if (recipe.fluidAmount() > 0) {
            fluidSlot.setFluidRenderer(Math.max(1L, recipe.fluidAmount()), false, 16, 16);
            for (Fluid fluid : PolymerCentrifugeJeiCategory.resolveFluidsForSpec(recipe.fluidType())) {
                fluidSlot.add(fluid, recipe.fluidAmount());
            }
            fluidSlot.addRichTooltipCallback((view, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.autoclave.fluid_tooltip", recipe.fluidAmount())
                            .withStyle(ChatFormatting.LIGHT_PURPLE)));
        }

        // 2. Primary input slot (x=34, y=10)
        builder.addInputSlot(34, 10)
                .setStandardSlotBackground()
                .setSlotName("autoclave_primary")
                .add(recipe.primary());

        // 3. Optional reagent/seal slot (x=56, y=10)
        IRecipeSlotBuilder reagentSlot = builder.addInputSlot(56, 10)
                .setStandardSlotBackground()
                .setSlotName("autoclave_reagent");
        recipe.reagent().ifPresent(reagentSlot::add);

        // 4. Autoclaved output slot (x=126, y=10)
        IRecipeSlotBuilder outSlot = builder.addOutputSlot(126, 10)
                .setOutputSlotBackground()
                .setSlotName("autoclave_output")
                .add(recipe.result().create());
        if (recipe.preserveComponents()) {
            outSlot.addRichTooltipCallback((view, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.autoclave.preserves_enchants")
                            .withStyle(ChatFormatting.AQUA)));
        }
    }

    @Override
    public void createRecipeExtras(IRecipeExtrasBuilder builder, AutoclaveRecipe recipe, IFocusGroup focuses) {
        builder.addAnimatedRecipeArrowWidget(recipe.curingTime())
                .setPosition(86, 10);

        builder.addAnimatedRecipeFlameWidget(300)
                .setPosition(47, 33)
                .setTooltip(Component.translatable("jei.latexcraft.refinery.power_tooltip", recipe.fePerTick()));

        // Required pressure readout
        builder.addText(
                        Component.translatable("jei.latexcraft.autoclave.pressure_req",
                                CuringAutoclaveLogic.formatPressureBar(recipe.requiredPressure())),
                        76,
                        10
                )
                .setPosition(4, 52)
                .setColor(0xFFE06896)
                .setTextAlignment(HorizontalAlignment.LEFT);

        builder.addText(
                        Component.translatable("jei.latexcraft.refinery.time_fe",
                                PolymerCentrifugeScreen.formatTicksAsSeconds(recipe.curingTime()),
                                recipe.fePerTick()),
                        82,
                        10
                )
                .setPosition(76, 39)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.CENTER);

        if (recipe.experience() > 0.0F) {
            builder.addText(
                            Component.translatable("jei.latexcraft.refinery.experience", formatXp(recipe.experience())),
                            82,
                            10
                    )
                    .setPosition(76, 52)
                    .setColor(TEXT_COLOR)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }
    }

    private static String formatXp(float xp) {
        if (Math.abs(xp - Math.rint(xp)) < 1.0e-4) {
            return String.format(Locale.ROOT, "%.0f", xp);
        }
        return String.format(Locale.ROOT, "%.2f", xp).replaceAll("0$", "");
    }
}
