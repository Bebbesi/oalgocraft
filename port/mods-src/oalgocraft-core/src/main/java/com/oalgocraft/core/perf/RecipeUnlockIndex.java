package com.oalgocraft.core.perf;

import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.advancements.AdvancementHolder;
import net.minecraft.advancements.triggers.Criterion;
import net.minecraft.advancements.triggers.RecipeUnlockedTrigger;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.PlayerAdvancements.TriggerInstanceKey;
import net.minecraft.server.ServerAdvancementManager;
import net.minecraft.world.item.crafting.Recipe;

/**
 * Finds the advancements that wait for one recipe without asking all of them.
 *
 * <p>Nearly every recipe has an advancement that is also granted by unlocking the recipe, over 34,000 in this pack.
 * Minecraft asks each of them for each recipe that a player unlocks. A new player gets more than 500 recipes in the
 * first tick, which froze the server for many seconds.
 *
 * <p>The index belongs to one {@link ServerAdvancementManager}; {@code /reload} makes a new one.
 */
public final class RecipeUnlockIndex {
    private static WeakReference<ServerAdvancementManager> indexed = new WeakReference<>(null);
    private static RecipeUnlockIndex index;

    private final Map<ResourceKey<Recipe<?>>, List<TriggerInstanceKey>> byRecipe = new HashMap<>();
    /** Criteria that name a tag or no recipe: they can match any recipe. */
    private final List<TriggerInstanceKey> others = new ArrayList<>();

    RecipeUnlockIndex(Collection<AdvancementHolder> advancements) {
        for (AdvancementHolder advancement : advancements) {
            for (Map.Entry<String, Criterion<?>> criterion : advancement.value().criteria().entrySet()) {
                if (criterion.getValue().triggerInstance() instanceof RecipeUnlockedTrigger.TriggerInstance instance) {
                    add(new TriggerInstanceKey(advancement, criterion.getKey()), instance.recipes());
                }
            }
        }
    }

    private void add(TriggerInstanceKey key, HolderSet<Recipe<?>> recipes) {
        List<ResourceKey<Recipe<?>>> names = new ArrayList<>(1);
        if (recipes.unwrapKey().isEmpty()) {
            for (Holder<Recipe<?>> recipe : recipes) recipe.unwrapKey().ifPresent(names::add);
        }
        if (names.isEmpty() || names.size() != recipes.size()) {
            others.add(key);
        } else {
            for (ResourceKey<Recipe<?>> name : names) byRecipe.computeIfAbsent(name, n -> new ArrayList<>(1)).add(key);
        }
    }

    /** Every criterion that this recipe could fulfil. */
    public List<TriggerInstanceKey> candidates(ResourceKey<Recipe<?>> recipe) {
        List<TriggerInstanceKey> named = byRecipe.getOrDefault(recipe, List.of());
        if (others.isEmpty()) return named;
        List<TriggerInstanceKey> all = new ArrayList<>(named.size() + others.size());
        all.addAll(named);
        all.addAll(others);
        return all;
    }

    /** Only for the server thread, as the triggers are. */
    public static RecipeUnlockIndex of(ServerAdvancementManager advancements) {
        if (index == null || indexed.get() != advancements) {
            index = new RecipeUnlockIndex(advancements.getAllAdvancements());
            indexed = new WeakReference<>(advancements);
        }
        return index;
    }

    /** The server has stopped: do not keep its advancements. */
    public static void clear() {
        index = null;
        indexed = new WeakReference<>(null);
    }
}
