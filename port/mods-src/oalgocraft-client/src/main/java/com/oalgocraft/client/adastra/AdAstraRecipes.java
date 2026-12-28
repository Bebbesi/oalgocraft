package com.oalgocraft.client.adastra;

import com.oalgocraft.client.OalgoCraftClient;
import java.util.Collection;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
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
    private static final Map<RecipeType<?>, List<RecipeHolder<?>>> BY_TYPE_CACHE = new IdentityHashMap<>();

    private AdAstraRecipes() {}

    @SuppressWarnings({"unchecked", "rawtypes"})
    public static List<RecipeHolder<?>> ofType(RecipeType<?> type) {
        if (type == null || received == RecipeMap.EMPTY) {
            return List.of();
        }
        List<RecipeHolder<?>> cached = BY_TYPE_CACHE.get(type);
        if (cached != null) {
            return cached;
        }
        Collection<? extends RecipeHolder<?>> indexed = received.byType((RecipeType) type);
        List<RecipeHolder<?>> result = indexed.isEmpty() ? List.of() : List.copyOf(indexed);
        BY_TYPE_CACHE.put(type, result);
        return result;
    }

    @SubscribeEvent
    static void keep(RecipesReceivedEvent event) {
        received = event.getRecipeMap();
        BY_TYPE_CACHE.clear();
    }

    @SubscribeEvent
    static void forget(ClientPlayerNetworkEvent.LoggingOut event) {
        received = RecipeMap.EMPTY;
        BY_TYPE_CACHE.clear();
    }
}
