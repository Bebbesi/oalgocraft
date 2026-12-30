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

    /** Values are either a single {@link TriggerInstanceKey} (common case) or a {@code List<TriggerInstanceKey>}. */
    private final Map<ResourceKey<Recipe<?>>, Object> byRecipe;
    /** Criteria that name a tag or no recipe: they can match any recipe. */
    private final List<TriggerInstanceKey> others = new ArrayList<>();

    RecipeUnlockIndex(Collection<AdvancementHolder> advancements) {
        this.byRecipe = new HashMap<>(Math.max(16, (int) (advancements.size() / 0.75f) + 1));
        List<ResourceKey<Recipe<?>>> names = new ArrayList<>(1);
        for (AdvancementHolder advancement : advancements) {
            for (Map.Entry<String, Criterion<?>> criterion : advancement.value().criteria().entrySet()) {
                if (criterion.getValue().triggerInstance() instanceof RecipeUnlockedTrigger.TriggerInstance instance) {
                    add(new TriggerInstanceKey(advancement, criterion.getKey()), instance.recipes(), names);
                }
            }
        }
    }

    @SuppressWarnings("unchecked")
    private void add(TriggerInstanceKey key, HolderSet<Recipe<?>> recipes, List<ResourceKey<Recipe<?>>> names) {
        names.clear();
        if (recipes.unwrapKey().isEmpty()) {
            for (Holder<Recipe<?>> recipe : recipes) recipe.unwrapKey().ifPresent(names::add);
        }
        if (names.isEmpty() || names.size() != recipes.size()) {
            others.add(key);
        } else {
            for (int i = 0, n = names.size(); i < n; i++) {
                ResourceKey<Recipe<?>> name = names.get(i);
                Object prev = byRecipe.get(name);
                if (prev == null) {
                    byRecipe.put(name, key);
                } else if (prev instanceof TriggerInstanceKey first) {
                    List<TriggerInstanceKey> list = new ArrayList<>(2);
                    list.add(first);
                    list.add(key);
                    byRecipe.put(name, list);
                } else {
                    ((List<TriggerInstanceKey>) prev).add(key);
                }
            }
        }
    }

    /** Raw named entry ({@code null}, {@link TriggerInstanceKey}, or {@code List<TriggerInstanceKey>}) for zero-alloc callers. */
    public Object namedEntry(ResourceKey<Recipe<?>> recipe) {
        return byRecipe.get(recipe);
    }

    /** Wildcard criteria that may match any recipe (tag-based or empty recipe sets). */
    public List<TriggerInstanceKey> others() {
        return others;
    }

    /** Every criterion that this recipe could fulfil. */
    @SuppressWarnings("unchecked")
    public List<TriggerInstanceKey> candidates(ResourceKey<Recipe<?>> recipe) {
        Object named = byRecipe.get(recipe);
        if (others.isEmpty()) {
            if (named == null) return List.of();
            if (named instanceof TriggerInstanceKey single) return List.of(single);
            return (List<TriggerInstanceKey>) named;
        }
        if (named == null) return others;
        if (named instanceof TriggerInstanceKey single) {
            List<TriggerInstanceKey> all = new ArrayList<>(1 + others.size());
            all.add(single);
            all.addAll(others);
            return all;
        }
        List<TriggerInstanceKey> list = (List<TriggerInstanceKey>) named;
        List<TriggerInstanceKey> all = new ArrayList<>(list.size() + others.size());
        all.addAll(list);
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
