package com.latexcraft.v3.machine.vulcanizer;

import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.OnDatapackSyncEvent;

/**
 * Common/server recipe-sync bridge ensuring {@code latexcraft:industrial_vulcanizing} and
 * {@code latexcraft:extruding} recipes are synced to clients for JEI and client recipe inspection.
 *
 * <p>Dedicated-server safe: zero {@code net.minecraft.client.*} and zero {@code mezz.jei.*} imports.
 */
@EventBusSubscriber(modid = VulcanizerExtruderIds.MOD_ID)
public final class VulcanizerExtruderRecipeSync {
    private VulcanizerExtruderRecipeSync() {}

    @SubscribeEvent
    public static void onDatapackSync(OnDatapackSyncEvent event) {
        if (ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZING_RECIPE_TYPE.isBound()) {
            event.sendRecipes(ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZING_RECIPE_TYPE.get());
        }
        if (ModVulcanizerExtruderV3.EXTRUDING_RECIPE_TYPE.isBound()) {
            event.sendRecipes(ModVulcanizerExtruderV3.EXTRUDING_RECIPE_TYPE.get());
        }
    }
}
