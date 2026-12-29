package com.oalgocraft.client.adastra;

import com.oalgocraft.client.OalgoCraftClient;
import java.util.Collection;
import java.util.List;
import java.util.concurrent.ConcurrentHashMap;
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
    private record CacheState(
            RecipeMap map,
            ConcurrentHashMap<RecipeType<?>, List<RecipeHolder<?>>> byType) {}

    private static final CacheState EMPTY_STATE = new CacheState(RecipeMap.EMPTY, new ConcurrentHashMap<>());
    private static volatile CacheState state = EMPTY_STATE;

    private AdAstraRecipes() {}

    @SuppressWarnings({"unchecked", "rawtypes"})
    public static List<RecipeHolder<?>> ofType(RecipeType<?> type) {
        CacheState current = state;
        if (type == null || current.map() == RecipeMap.EMPTY) {
            return List.of();
        }
        List<RecipeHolder<?>> cached = current.byType().get(type);
        if (cached != null) {
            return cached;
        }
        Collection<? extends RecipeHolder<?>> indexed = current.map().byType((RecipeType) type);
        List<RecipeHolder<?>> result = indexed.isEmpty() ? List.of() : List.copyOf(indexed);
        List<RecipeHolder<?>> prev = current.byType().putIfAbsent(type, result);
        return prev != null ? prev : result;
    }

    @SubscribeEvent
    static void keep(RecipesReceivedEvent event) {
        RecipeMap map = event.getRecipeMap();
        state = (map == null || map == RecipeMap.EMPTY) ? EMPTY_STATE : new CacheState(map, new ConcurrentHashMap<>());
    }

    @SubscribeEvent
    static void forget(ClientPlayerNetworkEvent.LoggingOut event) {
        state = EMPTY_STATE;
    }
}
