package com.latexcraft.compat.jei;

import com.latexcraft.ModConfig;
import com.latexcraft.ModIds;
import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.machine.MachineRegistry;
import com.latexcraft.machine.VulcanizerLogic;
import com.latexcraft.machine.VulcanizerRecipe;
import java.util.Locale;
import mezz.jei.api.gui.builder.IRecipeLayoutBuilder;
import mezz.jei.api.gui.builder.IRecipeSlotBuilder;
import mezz.jei.api.gui.drawable.IDrawableAnimated;
import mezz.jei.api.gui.drawable.IDrawableStatic;
import mezz.jei.api.gui.placement.HorizontalAlignment;
import mezz.jei.api.gui.widgets.IRecipeExtrasBuilder;
import mezz.jei.api.helpers.IGuiHelper;
import mezz.jei.api.recipe.IFocusGroup;
import mezz.jei.api.recipe.category.AbstractRecipeCategory;
import mezz.jei.api.recipe.types.IRecipeType;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.material.Fluid;

/**
 * JEI 26.4 recipe category for the standalone Latex Vulcanizer ({@code latexcraft:vulcanizing}).
 *
 * <p>Uses bespoke dark-obsidian / gloss-latex V3 card &amp; widget drawables from
 * {@code textures/gui/v3/jei_cards.png} via pure {@link IGuiHelper} (zero client-only imports,
 * 100% dedicated-server safe) with generous bilingual EN/IT text bounds and zero text clipping.
 */
public final class VulcanizerRecipeCategory extends AbstractRecipeCategory<VulcanizerRecipe> {
    public static final IRecipeType<VulcanizerRecipe> RECIPE_TYPE =
            IRecipeType.create(ModIds.MOD_ID, ModIds.VULCANIZER_RECIPE, VulcanizerRecipe.class);

    public static final Identifier JEI_ATLAS = ModIds.id("textures/gui/v3/jei_cards.png");
    public static final int WIDTH = 164;
    public static final int HEIGHT = 70;

    private static final int COL_TEXT_PRIMARY = 0xFFE6EAF4;
    private static final int COL_TEXT_ACCENT = 0xFFFF9BD0;
    private static final int COL_TEXT_CYAN = 0xFF7CE8FF;
    private static final int COL_TEXT_MUTED = 0xFFB8C2D8;

    private final IGuiHelper guiHelper;
    private final IDrawableStatic cardBackdrop;
    private final IDrawableStatic darkSlotBg;
    private final IDrawableStatic outputSlotBg;
    private final IDrawableStatic fluidOverlay;
    private final IDrawableStatic arrowEmpty;
    private final IDrawableStatic flameEmpty;

    public VulcanizerRecipeCategory(IGuiHelper guiHelper) {
        super(
                RECIPE_TYPE,
                Component.translatable("jei.latexcraft.category.vulcanizer"),
                guiHelper.createDrawableItemLike(MachineRegistry.VULCANIZER_BLOCK.get()),
                WIDTH,
                HEIGHT
        );
        this.guiHelper = guiHelper;
        this.cardBackdrop = guiHelper.drawableBuilder(JEI_ATLAS, 0, 0, WIDTH, HEIGHT)
                .setTextureSize(256, 256).build();
        this.darkSlotBg = guiHelper.drawableBuilder(JEI_ATLAS, 192, 0, 18, 18)
                .setTextureSize(256, 256).build();
        this.outputSlotBg = guiHelper.drawableBuilder(JEI_ATLAS, 192, 20, 26, 26)
                .setTextureSize(256, 256).build();
        this.fluidOverlay = guiHelper.drawableBuilder(JEI_ATLAS, 192, 48, 16, 16)
                .setTextureSize(256, 256).build();
        this.arrowEmpty = guiHelper.drawableBuilder(JEI_ATLAS, 192, 68, 26, 16)
                .setTextureSize(256, 256).build();
        this.flameEmpty = guiHelper.drawableBuilder(JEI_ATLAS, 192, 106, 14, 14)
                .setTextureSize(256, 256).build();
    }

    @Override
    public void setRecipe(IRecipeLayoutBuilder builder, VulcanizerRecipe recipe, IFocusGroup focuses) {
        int fluidMb = recipe.fluidAmount();

        // 1. Liquid Latex fluid tank slot (x=10, y=10; 18x18 recessed frame at 9,9)
        IRecipeSlotBuilder fluidSlot = builder.addInputSlot(10, 10)
                .setBackground(this.darkSlotBg, -1, -1)
                .setOverlay(this.fluidOverlay, 0, 0)
                .setSlotName("latex_fluid");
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
                    tooltip.add(Component.translatable("jei.latexcraft.vulcanizer.fluid_tooltip", fluidMb)
                            .withStyle(ChatFormatting.GRAY)));
        } else {
            fluidSlot.addRichTooltipCallback((slotView, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.vulcanizer.no_fluid_tooltip")
                            .withStyle(ChatFormatting.DARK_GRAY)));
        }

        // 2. Primary solid / bottle input slot (x=37, y=10; pipe connects 27..36)
        IRecipeSlotBuilder primarySlot = builder.addInputSlot(37, 10)
                .setBackground(this.darkSlotBg, -1, -1)
                .setSlotName("primary_input");
        recipe.primary().ifPresent(primarySlot::add);

        // 3. Optional curing catalyst slot (x=61, y=10; pipe connects 78..88)
        IRecipeSlotBuilder catalystSlot = builder.addInputSlot(61, 10)
                .setBackground(this.darkSlotBg, -1, -1)
                .setSlotName("catalyst_input");
        recipe.catalyst().ifPresent(ingredient -> {
            catalystSlot.add(ingredient);
            catalystSlot.addRichTooltipCallback((slotView, tooltip) ->
                    tooltip.add(Component.translatable("jei.latexcraft.vulcanizer.catalyst_tooltip")
                            .withStyle(ChatFormatting.GRAY)));
        });

        // 4. Output cured item slot (x=126, y=10; 26x26 brushed-steel pedestal at 121,5)
        builder.addOutputSlot(126, 10)
                .setBackground(this.outputSlotBg, -5, -5)
                .setSlotName("vulcanizer_output")
                .add(recipe.result().create());
    }

    @Override
    public void createRecipeExtras(IRecipeExtrasBuilder builder, VulcanizerRecipe recipe, IFocusGroup focuses) {
        int cookTime = VulcanizerLogic.computeEffectiveCookTime(recipe.cookingTime());
        int fluidMb = recipe.fluidAmount();
        float xp = recipe.experience();
        int fePerTick = ModConfig.vulcanizerFePerTick();

        // Dark-obsidian studio card backdrop with recessed readout tray
        builder.addDrawableWidget(this.cardBackdrop).setPosition(0, 0);

        // Empty + animated gloss-magenta curing arrow at (88, 10, 26x16)
        builder.addDrawableWidget(this.arrowEmpty).setPosition(88, 10);
        IDrawableAnimated animArrow = this.guiHelper
                .drawableBuilder(JEI_ATLAS, 220, 68, 26, 16)
                .setTextureSize(256, 256)
                .buildAnimated(Math.max(20, cookTime), IDrawableAnimated.StartDirection.LEFT, false);
        builder.addDrawableWidget(animArrow).setPosition(88, 10);

        // Empty + animated heat flame beneath input slots at (50, 30, 14x14) with power tooltip
        builder.addDrawableWidget(this.flameEmpty).setPosition(50, 30);
        IDrawableAnimated animFlame = this.guiHelper
                .drawableBuilder(JEI_ATLAS, 208, 106, 14, 14)
                .setTextureSize(256, 256)
                .buildAnimated(300, IDrawableAnimated.StartDirection.TOP, true);
        builder.addDrawableWidget(animFlame)
                .setPosition(50, 30)
                .setTooltip(Component.translatable("jei.latexcraft.vulcanizer.power_tooltip", fePerTick));

        // Fluid cost readout directly below fluid slot (w=44 fits "1000 mB" with zero wrap)
        if (fluidMb > 0) {
            builder.addText(
                            Component.translatable("jei.latexcraft.vulcanizer.fluid_cost", fluidMb),
                            44,
                            10
                    )
                    .setPosition(2, 31)
                    .setColor(COL_TEXT_PRIMARY)
                    .setTextAlignment(HorizontalAlignment.CENTER);
        }

        // Curing time readout (mid-right above readout tray)
        builder.addText(
                        Component.translatable("jei.latexcraft.vulcanizer.time", formatSeconds(cookTime)),
                        84,
                        10
                )
                .setPosition(74, 33)
                .setColor(COL_TEXT_ACCENT)
                .setTextAlignment(HorizontalAlignment.CENTER);

        // Recessed readout tray (y=46..66): power source (left) & XP (right)
        builder.addText(
                        Component.translatable("jei.latexcraft.vulcanizer.power_short"),
                        78,
                        10
                )
                .setPosition(8, 52)
                .setColor(COL_TEXT_CYAN)
                .setTextAlignment(HorizontalAlignment.LEFT);

        if (xp > 0.0F) {
            builder.addText(
                            Component.translatable("jei.latexcraft.vulcanizer.experience", formatExperience(xp)),
                            66,
                            10
                    )
                    .setPosition(90, 52)
                    .setColor(COL_TEXT_MUTED)
                    .setTextAlignment(HorizontalAlignment.RIGHT);
        }
    }

    private static String formatSeconds(int ticks) {
        return LatexTapJeiRecipe.formatSeconds(ticks) + "s";
    }

    private static String formatExperience(float xp) {
        if (Math.abs(xp - Math.rint(xp)) < 1e-4) {
            return String.format(Locale.ROOT, "%.0f", xp);
        }
        return String.format(Locale.ROOT, "%.2f", xp).replaceAll("0$", "");
    }
}
