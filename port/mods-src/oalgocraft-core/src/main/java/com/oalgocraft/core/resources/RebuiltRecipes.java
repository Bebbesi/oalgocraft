package com.oalgocraft.core.resources;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.function.Function;
import java.util.function.Predicate;

/** Puts recipes back that a mod lost when it rebuilt the recipe list from the data packs alone. */
public final class RebuiltRecipes {
    private RebuiltRecipes() {}

    /**
     * Returns the recipes from before the rebuild, without the ones the mod hides, plus the ones it shows again.
     *
     * @param before the recipes before the rebuild, with everything other mods added, changed or removed
     * @param rebuilt the recipes from the data packs alone
     * @param id the id of a recipe
     * @param shown whether the mod shows the recipe in its current mode
     * @param shownInOtherMode whether the mod shows the recipe in its other mode
     */
    public static <T> List<T> merge(
            Collection<T> before,
            Collection<T> rebuilt,
            Function<T, String> id,
            Predicate<String> shown,
            Predicate<String> shownInOtherMode) {
        List<T> merged = new ArrayList<>(before.size());
        Set<String> known = HashSet.newHashSet(before.size());
        for (T recipe : before) {
            String recipeId = id.apply(recipe);
            if (shown.test(recipeId) && known.add(recipeId)) {
                merged.add(recipe);
            }
        }
        for (T recipe : rebuilt) {
            String recipeId = id.apply(recipe);
            if (!shownInOtherMode.test(recipeId) && known.add(recipeId)) {
                merged.add(recipe);
            }
        }
        return merged;
    }
}
