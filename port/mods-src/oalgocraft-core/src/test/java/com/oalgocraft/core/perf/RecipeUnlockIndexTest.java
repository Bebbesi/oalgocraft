package com.oalgocraft.core.perf;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertNull;

import java.util.List;
import java.util.Map;
import java.util.Optional;
import net.minecraft.advancements.Advancement;
import net.minecraft.advancements.AdvancementHolder;
import net.minecraft.advancements.AdvancementRequirements;
import net.minecraft.advancements.AdvancementRewards;
import net.minecraft.advancements.triggers.Criterion;
import net.minecraft.advancements.triggers.RecipeUnlockedTrigger;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderOwner;
import net.minecraft.core.HolderSet;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.crafting.Recipe;
import org.junit.jupiter.api.Test;

final class RecipeUnlockIndexTest {
    private static final HolderOwner<Recipe<?>> OWNER = new HolderOwner<>() { };

    private static ResourceKey<Recipe<?>> recipe(String name) {
        return ResourceKey.create(Registries.RECIPE, Identifier.fromNamespaceAndPath("test", name));
    }

    @SafeVarargs
    private static AdvancementHolder waitingFor(String name, ResourceKey<Recipe<?>>... recipes) {
        List<Holder<Recipe<?>>> holders = java.util.Arrays.stream(recipes)
                .<Holder<Recipe<?>>>map(key -> Holder.Reference.createStandAlone(OWNER, key)).toList();
        Map<String, Criterion<?>> criteria = Map.of("has_the_recipe", RecipeUnlockedTrigger.unlocked(HolderSet.direct(holders)));
        return new AdvancementHolder(Identifier.fromNamespaceAndPath("test", name), new Advancement(Optional.empty(),
                Optional.empty(), AdvancementRewards.EMPTY, criteria, AdvancementRequirements.allOf(criteria.keySet()), false));
    }

    private static List<String> found(RecipeUnlockIndex index, String recipe) {
        return index.candidates(recipe(recipe)).stream().map(key -> key.advancement().id().getPath()).toList();
    }

    @Test
    void findsOnlyTheAdvancementsOfTheRecipe() {
        RecipeUnlockIndex index = new RecipeUnlockIndex(List.of(waitingFor("one", recipe("a")),
                waitingFor("two", recipe("b")), waitingFor("both", recipe("a"), recipe("b"))));
        assertEquals(List.of("one", "both"), found(index, "a"));
        assertEquals(List.of("two", "both"), found(index, "b"));
        assertEquals(List.of(), found(index, "c"));
    }

    @Test
    void criteriaWithoutARecipeStayCandidatesForAll() {
        RecipeUnlockIndex index = new RecipeUnlockIndex(List.of(waitingFor("one", recipe("a")), waitingFor("unknown")));
        assertEquals(List.of("one", "unknown"), found(index, "a"));
        assertEquals(List.of("unknown"), found(index, "c"));
    }

    @Test
    void namedEntryStoresSingletonsDirectlyAndMatchesCandidates() {
        RecipeUnlockIndex index = new RecipeUnlockIndex(List.of(
                waitingFor("single", recipe("s")),
                waitingFor("m1", recipe("m")),
                waitingFor("m2", recipe("m")),
                waitingFor("wild")));
        assertInstanceOf(net.minecraft.server.PlayerAdvancements.TriggerInstanceKey.class, index.namedEntry(recipe("s")));
        assertInstanceOf(List.class, index.namedEntry(recipe("m")));
        assertNull(index.namedEntry(recipe("missing")));
        assertEquals(1, index.others().size());
        assertEquals(List.of("single", "wild"), found(index, "s"));
        assertEquals(List.of("m1", "m2", "wild"), found(index, "m"));
        assertEquals(List.of("wild"), found(index, "missing"));
    }
}
