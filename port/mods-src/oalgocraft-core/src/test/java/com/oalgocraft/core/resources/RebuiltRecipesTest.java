package com.oalgocraft.core.resources;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import java.util.function.Function;
import java.util.function.Predicate;
import org.junit.jupiter.api.Test;

class RebuiltRecipesTest {
    private static final Predicate<String> MAGAZINES_ON = id -> !id.equals("jeg:extended_mag");
    private static final Predicate<String> MAGAZINES_OFF = id -> !id.equals("jeg:pistol_magazine");

    @Test
    void keepsAddedRecipesAndHidesTheOnesOfTheOtherMode() {
        List<String> before = List.of("a:pack", "jeg:extended_mag", "jeg:pistol_magazine", "mystical:coal_seeds");
        List<String> rebuilt = List.of("a:pack", "jeg:pistol_magazine");
        assertEquals(
                List.of("a:pack", "jeg:pistol_magazine", "mystical:coal_seeds"),
                RebuiltRecipes.merge(before, rebuilt, Function.identity(), MAGAZINES_ON, MAGAZINES_OFF));
    }

    @Test
    void bringsBackRecipesOfTheNewMode() {
        List<String> before = List.of("a:pack", "jeg:pistol_magazine", "mystical:coal_seeds");
        List<String> rebuilt = List.of("a:pack", "jeg:extended_mag");
        assertEquals(
                List.of("a:pack", "mystical:coal_seeds", "jeg:extended_mag"),
                RebuiltRecipes.merge(before, rebuilt, Function.identity(), MAGAZINES_OFF, MAGAZINES_ON));
    }

    @Test
    void doesNotBringBackRecipesThatAnotherModRemoved() {
        List<String> before = List.of("a:pack");
        List<String> rebuilt = List.of("a:pack", "b:removed");
        assertEquals(
                List.of("a:pack"),
                RebuiltRecipes.merge(before, rebuilt, Function.identity(), MAGAZINES_ON, MAGAZINES_OFF));
    }
}
