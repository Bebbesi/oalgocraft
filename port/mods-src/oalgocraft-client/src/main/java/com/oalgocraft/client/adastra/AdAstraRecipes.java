package com.oalgocraft.client.adastra;

import com.oalgocraft.client.OalgoCraftClient;
import java.util.List;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeMap;
import net.minecraft.world.item.crafting.RecipeType;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.RecipesReceivedEvent;

/** Keeps the recipes that the server sent, for the screens of Ad Astra. */
@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class AdAstraRecipes {
    private static RecipeMap received = RecipeMap.EMPTY;

    private AdAstraRecipes() {}

    public static List<RecipeHolder<?>> ofType(RecipeType<?> type) {
        return received.values().stream().filter(recipe -> recipe.value().getType() == type)
                .<RecipeHolder<?>>map(recipe -> recipe).toList();
    }

    @SubscribeEvent
    static void keep(RecipesReceivedEvent event) {
        received = event.getRecipeMap();
    }

    @SubscribeEvent
    static void forget(ClientPlayerNetworkEvent.LoggingOut event) {
        received = RecipeMap.EMPTY;
    }
}
