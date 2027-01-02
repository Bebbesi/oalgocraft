package com.latexcraft.v3.machine.refinery.client.jei;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.machine.refinery.CentrifugeRecipe;
import com.latexcraft.v3.machine.refinery.RefineryIds;
import com.latexcraft.v3.machine.refinery.RefineryMachinesV3;
import com.latexcraft.v3.machine.refinery.client.PolymerCentrifugeScreen;
import java.util.ArrayList;
import java.util.List;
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
 * JEI 26.4 recipe category for the Polymer Centrifuge &amp; Ore Refinery ({@code latexcraft:centrifuging}).
 *
 * <p>Displays optional input fluid, solid input (with count tooltip), primary refined output,
 * optional chance-based byproduct output, optional separated output fluid, spin duration, FE/t, and XP.
 */
public final class PolymerCentrifugeJeiCategory extends AbstractRecipeCategory<CentrifugeRecipe> {
    public static final IRecipeType<CentrifugeRecipe> RECIPE_TYPE =
            IRecipeType.create(RefineryIds.MOD_ID, RefineryIds.CENTRIFUGING_RECIPE, CentrifugeRecipe.class);

    public static final int WIDTH = 166;
    public static final int HEIGHT = 68;
    private static final int TEXT_COLOR = 0xFF8896A8;

    public PolymerCentrifugeJeiCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.polymer_centrifuge"),
                guiHelper.createDrawableItemLike(RefineryMachinesV3.POLYMER_CENTRIFUGE_BLOCK.get()),
                WIDTH,
                HEIGHT
        );
    }

    @Override
    public void setRecipe(IRecipeLayoutBuilder builder, CentrifugeRecipe recipe, IFocusGroup focuses) {
        // 1. Optional input fluid slot (x=6, y=10)
        IRecipeSlotBuilder inFluidSlot = builder.addInputSlot(6, 10)
                .setStandardSlotBackground()
                .setSlotName("centrifuge_input_fluid");
        if (recipe.inputFluidAmount() > 0) {
            inFluidSlot.setFluidRenderer(Math.max(1L, recipe.inputFluidAmount()), false, 16, 16);
            for (Fluid fluid : resolveFluidsForSpec(recipe.inputFluid())) {
                inFluidSlot.add(fluid, recipe.inputFluidAmount());
            }
            inFluidSlot.addRichTooltipCallback((view, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.centrifuge.input_fluid", recipe.inputFluidAmount())
                            .withStyle(ChatFormatting.AQUA)));
        }

        // 2. Optional solid input slot (x=28, y=10)
        IRecipeSlotBuilder itemInSlot = builder.addInputSlot(28, 10)
                .setStandardSlotBackground()
                .setSlotName("centrifuge_item_input");
        recipe.input().ifPresent(ingredient -> {
            itemInSlot.add(ingredient);
            if (recipe.inputCount() > 1) {
                itemInSlot.addRichTooltipCallback((view, tooltip) ->
                        tooltip.add(Component.translatable("jei.latexcraft.centrifuge.input_count", recipe.inputCount())
                                .withStyle(ChatFormatting.YELLOW)));
            }
        });

        // 3. Primary output slot (x=92, y=10)
        builder.addOutputSlot(92, 10)
                .setOutputSlotBackground()
                .setSlotName("centrifuge_primary_output")
                .add(recipe.primaryOutput().create());

        // 4. Secondary byproduct slot (x=118, y=10)
        IRecipeSlotBuilder bpSlot = builder.addOutputSlot(118, 10)
                .setStandardSlotBackground()
                .setSlotName("centrifuge_byproduct_output");
        recipe.byproductOutput().ifPresent(bp -> {
            bpSlot.add(bp.create());
            int pct = Math.round(recipe.byproductChance() * 100.0F);
            bpSlot.addRichTooltipCallback((view, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.centrifuge.byproduct_chance", pct)
                            .withStyle(ChatFormatting.GOLD)));
        });

        // 5. Optional separated output fluid slot (x=142, y=10)
        IRecipeSlotBuilder outFluidSlot = builder.addOutputSlot(142, 10)
                .setStandardSlotBackground()
                .setSlotName("centrifuge_output_fluid");
        if (recipe.outputFluidAmount() > 0) {
            recipe.resolveOutputFluid().ifPresent(fluid -> {
                outFluidSlot.setFluidRenderer(Math.max(1L, recipe.outputFluidAmount()), false, 16, 16);
                outFluidSlot.add(fluid, recipe.outputFluidAmount());
                outFluidSlot.addRichTooltipCallback((view, tooltip) ->
                        tooltip.add(Component.translatable("jei.latexcraft.centrifuge.output_fluid", recipe.outputFluidAmount())
                                .withStyle(ChatFormatting.LIGHT_PURPLE)));
            });
        }
    }

    @Override
    public void createRecipeExtras(IRecipeExtrasBuilder builder, CentrifugeRecipe recipe, IFocusGroup focuses) {
        builder.addAnimatedRecipeArrowWidget(recipe.processTime())
                .setPosition(56, 10);

        builder.addAnimatedRecipeFlameWidget(300)
                .setPosition(30, 34)
                .setTooltip(Component.translatable("jei.latexcraft.refinery.power_tooltip", recipe.fePerTick()));

        if (recipe.byproductOutput().isPresent()) {
            int pct = Math.round(recipe.byproductChance() * 100.0F);
            builder.addText(Component.literal(pct + "%"), 26, 10)
                    .setPosition(113, 30)
                    .setColor(0xFFE0B44C)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }

        builder.addText(
                        Component.translatable("jei.latexcraft.refinery.time_fe",
                                PolymerCentrifugeScreen.formatTicksAsSeconds(recipe.processTime()),
                                recipe.fePerTick()),
                        108,
                        10
                )
                .setPosition(54, 42)
                .setColor(TEXT_COLOR)
                .setTextAlignment(HorizontalAlignment.CENTER);

        if (recipe.experience() > 0.0F) {
            builder.addText(
                            Component.translatable("jei.latexcraft.refinery.experience", formatXp(recipe.experience())),
                            108,
                            10
                    )
                    .setPosition(54, 54)
                    .setColor(TEXT_COLOR)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }
    }

    static List<Fluid> resolveFluidsForSpec(String spec) {
        List<Fluid> out = new ArrayList<>();
        if (spec == null || spec.isBlank()) {
            return out;
        }
        String norm = spec.trim().toLowerCase(Locale.ROOT);
        switch (norm) {
            case RefineryIds.SPEC_ANY_LATEX, RefineryIds.SPEC_TAG_LATEX -> {
                addIfPresent(out, FluidRegistry.LIQUID_LATEX.isBound() ? FluidRegistry.LIQUID_LATEX.get() : null);
                addIfPresent(out, ModFluidsV2.BLACK_LIQUID_LATEX.isBound() ? ModFluidsV2.BLACK_LIQUID_LATEX.get() : null);
                addIfPresent(out, ModFluidsV2.WHITE_LIQUID_LATEX.isBound() ? ModFluidsV2.WHITE_LIQUID_LATEX.get() : null);
                IndustrialForegoingCompat.getIfLatexFluid().ifPresent(f -> addIfPresent(out, f));
            }
            case RefineryIds.SPEC_ANY_GOO, "liquid_goo", RefineryIds.FLUID_LIQUID_GOO ->
                    addIfPresent(out, ModFluidsV2.LIQUID_GOO.isBound() ? ModFluidsV2.LIQUID_GOO.get() : null);
            case RefineryIds.SPEC_MOLTEN_LATEX, RefineryIds.FLUID_MOLTEN_LATEX, RefineryIds.FLUID_MOLTEN_LATEX_ALT -> {
                addById(out, RefineryIds.FLUID_MOLTEN_LATEX);
                addById(out, RefineryIds.FLUID_MOLTEN_LATEX_ALT);
            }
            case RefineryIds.SPEC_ANY_FLUID -> {
                addById(out, RefineryIds.FLUID_MOLTEN_LATEX);
                addIfPresent(out, ModFluidsV2.LIQUID_GOO.isBound() ? ModFluidsV2.LIQUID_GOO.get() : null);
                addIfPresent(out, FluidRegistry.LIQUID_LATEX.isBound() ? FluidRegistry.LIQUID_LATEX.get() : null);
            }
            default -> addById(out, norm);
        }
        return out;
    }

    private static void addById(List<Fluid> list, String idStr) {
        Identifier id = Identifier.tryParse(idStr);
        if (id != null) {
            BuiltInRegistries.FLUID.getOptional(id).ifPresent(f -> addIfPresent(list, f));
        }
    }

    private static void addIfPresent(List<Fluid> list, Fluid fluid) {
        if (fluid != null && fluid != Fluids.EMPTY && !list.contains(fluid)) {
            list.add(fluid);
        }
    }

    private static String formatXp(float xp) {
        if (Math.abs(xp - Math.rint(xp)) < 1.0e-4) {
            return String.format(Locale.ROOT, "%.0f", xp);
        }
        return String.format(Locale.ROOT, "%.2f", xp).replaceAll("0$", "");
    }
}
