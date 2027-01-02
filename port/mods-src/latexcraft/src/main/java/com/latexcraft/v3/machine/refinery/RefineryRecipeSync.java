package com.latexcraft.v3.machine.refinery;

import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.OnDatapackSyncEvent;

/**
 * Dedicated-server-safe datapack recipe sync bridge ensuring both {@code latexcraft:centrifuging}
 * and {@code latexcraft:autoclaving} recipes are sent to clients for JEI and recipe display.
 *
 * <p>Deliberately contains ZERO {@code net.minecraft.client.*} or {@code mezz.jei.*} imports.
 */
@EventBusSubscriber(modid = RefineryIds.MOD_ID)
public final class RefineryRecipeSync {
    private RefineryRecipeSync() {}

    @SubscribeEvent
    public static void onDatapackSync(OnDatapackSyncEvent event) {
        if (RefineryMachinesV3.CENTRIFUGING_RECIPE_TYPE.isBound()) {
            event.sendRecipes(RefineryMachinesV3.CENTRIFUGING_RECIPE_TYPE.get());
        }
        if (RefineryMachinesV3.AUTOCLAVING_RECIPE_TYPE.isBound()) {
            event.sendRecipes(RefineryMachinesV3.AUTOCLAVING_RECIPE_TYPE.get());
        }
    }
}
