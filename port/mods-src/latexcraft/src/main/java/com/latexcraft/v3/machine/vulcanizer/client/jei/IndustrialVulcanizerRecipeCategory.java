package com.latexcraft.v3.machine.vulcanizer.client.jei;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.compat.jei.LatexTapJeiRecipe;
import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v3.machine.vulcanizer.IndustrialVulcanizerLogic;
import com.latexcraft.v3.machine.vulcanizer.IndustrialVulcanizerRecipe;
import com.latexcraft.v3.machine.vulcanizer.ModVulcanizerExtruderV3;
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
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.Fluids;

/**
 * JEI 26.4 recipe category for the V3 Industrial Vulcanizer ({@code latexcraft:industrial_vulcanizing}).
 */
public final class IndustrialVulcanizerRecipeCategory extends AbstractRecipeCategory<IndustrialVulcanizerRecipe> {
    public static final IRecipeType<IndustrialVulcanizerRecipe> RECIPE_TYPE =
            IRecipeType.create(
                    VulcanizerExtruderIds.MOD_ID,
                    VulcanizerExtruderIds.INDUSTRIAL_VULCANIZING_RECIPE,
                    IndustrialVulcanizerRecipe.class
            );

    public static final int WIDTH = 166;
    public static final int HEIGHT = 68;

    private static final int TEXT_COLOR = 0xFF808080;

    public IndustrialVulcanizerRecipeCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.industrial_vulcanizer"),
                guiHelper.createDrawableItemLike(ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZER_BLOCK.get()),
                WIDTH,
                HEIGHT
        );
    }

    @Override
    public void setRecipe(
            IRecipeLayoutBuilder builder, IndustrialVulcanizerRecipe recipe, IFocusGroup focuses
    ) {
        int fluidMb = recipe.fluidAmount();
        String req = recipe.fluidKind();

        IRecipeSlotBuilder fluidSlot = builder.addInputSlot(6, 10)
                .setStandardSlotBackground()
                .setSlotName("industrial_latex_fluid");
        if (fluidMb > 0) {
            fluidSlot.setFluidRenderer(Math.max(1L, fluidMb), false, 16, 16);
            boolean moltenOnly = IndustrialVulcanizerLogic.FLUID_REQ_MOLTEN_LATEX.equals(req);
            boolean liquidOnly = IndustrialVulcanizerLogic.FLUID_REQ_LIQUID_LATEX.equals(req);

            if (!liquidOnly) {
                BuiltInRegistries.FLUID.getOptional(Identifier.parse(VulcanizerExtruderIds.FLUID_MOLTEN_LATEX))
                        .filter(f -> f != Fluids.EMPTY)
                        .ifPresent(f -> fluidSlot.add(f, fluidMb));
            }
            if (!moltenOnly) {
                Fluid ownLatex = FluidRegistry.LIQUID_LATEX.isBound() ? FluidRegistry.LIQUID_LATEX.get() : null;
                if (ownLatex != null) {
                    fluidSlot.add(ownLatex, fluidMb);
                }
                Fluid ifLatex = IndustrialForegoingCompat.getIfLatexFluid().orElse(null);
                if (ifLatex != null && ifLatex != ownLatex) {
                    fluidSlot.add(ifLatex, fluidMb);
                }
            }

            fluidSlot.addRichTooltipCallback((slotView, tooltip) ->
                    tooltip.add(Component.translatable(
                            moltenOnly
                                    ? "jei.latexcraft.industrial_vulcanizer.molten_tooltip"
                                    : "jei.latexcraft.industrial_vulcanizer.fluid_tooltip",
                            fluidMb
                    ).withStyle(moltenOnly ? ChatFormatting.RED : ChatFormatting.GRAY)));
        }

        IRecipeSlotBuilder primarySlot = builder.addInputSlot(28, 10)
                .setStandardSlotBackground()
                .setSlotName("primary_input");
        recipe.primary().ifPresent(primarySlot::add);

        IRecipeSlotBuilder catalystSlot = builder.addInputSlot(50, 10)
                .setStandardSlotBackground()
                .setSlotName("catalyst_input");
        recipe.catalyst().ifPresent(catalystSlot::add);

        builder.addOutputSlot(114, 10)
                .setOutputSlotBackground()
                .setSlotName("industrial_vulcanizer_output")
                .add(recipe.result().create());

        IRecipeSlotBuilder bpSlot = builder.addOutputSlot(140, 10)
                .setStandardSlotBackground()
                .setSlotName("industrial_vulcanizer_byproduct");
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
            IRecipeExtrasBuilder builder, IndustrialVulcanizerRecipe recipe, IFocusGroup focuses
    ) {
        int cookTime = recipe.cookingTime();
        int fluidMb = recipe.fluidAmount();
        int minHeat = recipe.minHeat();
        float xp = recipe.experience();

        builder.addAnimatedRecipeArrowWidget(cookTime).setPosition(78, 10);
        builder.addAnimatedRecipeFlameWidget(300)
                .setPosition(39, 34)
                .setTooltip(Component.translatable(
                        "jei.latexcraft.industrial_vulcanizer.power_tooltip", recipe.fePerTick()));

        if (fluidMb > 0) {
            builder.addText(Component.literal(fluidMb + " mB"), 34, 10)
                    .setPosition(0, 32)
                    .setColor(TEXT_COLOR)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }

        builder.addText(
                        Component.translatable("jei.latexcraft.industrial_vulcanizer.min_heat", minHeat),
                        76,
                        10
                )
                .setPosition(4, 52)
                .setColor(minHeat >= 450 ? 0xFFCC4444 : TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.LEFT);

        builder.addText(
                        Component.translatable(
                                "jei.latexcraft.vulcanizer.time", LatexTapJeiRecipe.formatSeconds(cookTime) + "s"),
                        80,
                        10
                )
                .setPosition(84, 38)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.CENTER);

        if (xp > 0.0F) {
            builder.addText(
                            Component.translatable("jei.latexcraft.vulcanizer.experience", formatXp(xp)),
                            80,
                            10
                    )
                    .setPosition(84, 52)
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
