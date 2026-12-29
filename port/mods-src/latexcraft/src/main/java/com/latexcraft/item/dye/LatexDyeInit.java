package com.latexcraft.item.dye;

import com.latexcraft.ModRegistries;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Registry and event-bus entry point for LatexCraft dyeing, 4-tier gloss polishing, water-cauldron
 * washing, and enriched wearable tooltips.
 *
 * <p>Wire a single call to {@link #init()} inside {@code ModRegistries.registerAll(IEventBus)}.
 */
public final class LatexDyeInit {
    /** Canonical recipe serializer path for {@link LatexDyeRecipe} ({@code latexcraft:special_latex_dye}). */
    public static final String RECIPE_SPECIAL_LATEX_DYE = "special_latex_dye";

    /** Canonical recipe serializer path for {@link LatexPolishRecipe} ({@code latexcraft:special_latex_polish}). */
    public static final String RECIPE_SPECIAL_LATEX_POLISH = "special_latex_polish";

    /** Registered serializer for {@code data/latexcraft/recipe/special_latex_dye.json}. */
    public static final DeferredHolder<RecipeSerializer<?>, RecipeSerializer<LatexDyeRecipe>> SPECIAL_LATEX_DYE_SERIALIZER =
            ModRegistries.RECIPE_SERIALIZERS.register(
                    RECIPE_SPECIAL_LATEX_DYE,
                    () -> LatexDyeRecipe.SERIALIZER
            );

    /** Registered serializer for {@code data/latexcraft/recipe/special_latex_polish.json}. */
    public static final DeferredHolder<RecipeSerializer<?>, RecipeSerializer<LatexPolishRecipe>> SPECIAL_LATEX_POLISH_SERIALIZER =
            ModRegistries.RECIPE_SERIALIZERS.register(
                    RECIPE_SPECIAL_LATEX_POLISH,
                    () -> LatexPolishRecipe.SERIALIZER
            );

    private LatexDyeInit() {}

    /**
     * Triggers static serializer registrations on {@link ModRegistries#RECIPE_SERIALIZERS} and
     * idempotently attaches {@link LatexCauldronHandler} and {@link LatexTooltipHelper} to
     * {@link NeoForge#EVENT_BUS}. Safe to call repeatedly.
     */
    public static void init() {
        registerGameEvents(NeoForge.EVENT_BUS);
    }

    /**
     * Idempotently attaches cauldron washing and wearable tooltip listeners to the given game
     * event bus.
     */
    public static void registerGameEvents(IEventBus gameEventBus) {
        LatexCauldronHandler.register(gameEventBus);
        LatexTooltipHelper.register(gameEventBus);
    }
}
