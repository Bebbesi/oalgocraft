package com.latexcraft.v3.machine.synthesis;

import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.OnDatapackSyncEvent;

/**
 * Common datapack recipe-sync subscriber ensuring custom {@code latexcraft:bio_synthesis} and
 * {@code latexcraft:latex_infusion} recipes are transmitted to clients in NeoForge 26.4.
 *
 * <p>Deliberately free of {@code net.minecraft.client.*} and {@code mezz.jei.*} imports.
 */
@EventBusSubscriber(modid = SynthesisIdsV3.MOD_ID)
public final class SynthesisRecipeSyncV3 {
    private SynthesisRecipeSyncV3() {}

    @SubscribeEvent
    public static void onDatapackSync(OnDatapackSyncEvent event) {
        if (ModSynthesisMachinesV3.BIO_SYNTHESIS_RECIPE_TYPE.isBound()) {
            event.sendRecipes(ModSynthesisMachinesV3.BIO_SYNTHESIS_RECIPE_TYPE.get());
        }
        if (ModSynthesisMachinesV3.LATEX_INFUSION_RECIPE_TYPE.isBound()) {
            event.sendRecipes(ModSynthesisMachinesV3.LATEX_INFUSION_RECIPE_TYPE.get());
        }
    }
}
