package com.latexcraft.v3.machine.foundry;

import com.latexcraft.ModIds;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.OnDatapackSyncEvent;

/**
 * Common/server datapack recipe sync bridge ensuring {@code latexcraft:molten_alloying} and
 * {@code latexcraft:laminating} recipes are included in NeoForge 26.4 client recipe sync packets.
 *
 * <p>Dedicated-server safe and soft-compat safe: ZERO {@code net.minecraft.client.*} imports and
 * ZERO {@code mezz.jei.*} imports.
 */
@EventBusSubscriber(modid = ModIds.MOD_ID)
public final class FoundryLaminatorRecipeSync {
    private FoundryLaminatorRecipeSync() {}

    @SubscribeEvent
    public static void onDatapackSync(OnDatapackSyncEvent event) {
        if (ModFoundryLaminatorV3.MOLTEN_ALLOYING_RECIPE_TYPE.isBound()) {
            event.sendRecipes(ModFoundryLaminatorV3.MOLTEN_ALLOYING_RECIPE_TYPE.get());
        }
        if (ModFoundryLaminatorV3.LAMINATING_RECIPE_TYPE.isBound()) {
            event.sendRecipes(ModFoundryLaminatorV3.LAMINATING_RECIPE_TYPE.get());
        }
    }
}
