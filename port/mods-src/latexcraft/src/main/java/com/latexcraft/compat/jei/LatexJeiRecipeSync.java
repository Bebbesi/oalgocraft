package com.latexcraft.compat.jei;

import com.latexcraft.ModIds;
import com.latexcraft.machine.MachineRegistry;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.OnDatapackSyncEvent;

/**
 * Server/common recipe-sync bridge ensuring custom {@code latexcraft:vulcanizing} recipes are
 * included in NeoForge 26.4's client datapack recipe sync packet.
 *
 * <p>Deliberately contains ZERO {@code mezz.jei.*} imports and ZERO {@code net.minecraft.client.*}
 * imports so it is 100% safe on dedicated servers and when JEI is absent.
 */
@EventBusSubscriber(modid = ModIds.MOD_ID)
public final class LatexJeiRecipeSync {
    private LatexJeiRecipeSync() {}

    @SubscribeEvent
    public static void onDatapackSync(OnDatapackSyncEvent event) {
        if (MachineRegistry.VULCANIZER_RECIPE_TYPE.isBound()) {
            event.sendRecipes(MachineRegistry.VULCANIZER_RECIPE_TYPE.get());
        }
    }
}
