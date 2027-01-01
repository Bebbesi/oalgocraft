package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Unit tests for Azy's JEI-parity recipe scoring, storage-combined craft planning,
 * multi-station crafting/smelting helpers, terminal detection, and recursive craft tree builder.
 */
class CompanionJeiCraftingTest {

    @Test
    void oakPlanksPrefersCanonicalVanillaTagOverAquacultureDriftwoodWhenMissing() {
        CompanionCraftingHelper.SimpleRecipe driftwoodRecipe = new CompanionCraftingHelper.SimpleRecipe(
                "aquaculture:oak_planks_from_driftwood",
                "minecraft:oak_planks",
                4,
                Map.of("aquaculture:driftwood", 1),
                false
        );
        CompanionCraftingHelper.SimpleRecipe vanillaRecipe = new CompanionCraftingHelper.SimpleRecipe(
                "minecraft:oak_planks",
                "minecraft:oak_planks",
                4,
                Map.of("#minecraft:oak_logs", 1),
                false
        );

        // Intentionally put the obscure aquaculture recipe FIRST to verify scoring overrides insertion order.
        List<CompanionCraftingHelper.SimpleRecipe> catalog = List.of(driftwoodRecipe, vanillaRecipe);
        Map<String, Set<String>> tags = Map.of(
                "#minecraft:oak_logs", Set.of("minecraft:oak_log", "minecraft:oak_wood", "minecraft:stripped_oak_log")
        );

        // With empty inventory, missing ingredient MUST be #minecraft:oak_logs, NEVER aquaculture:driftwood!
        CompanionCraftingHelper.CraftPlan emptyPlan = CompanionCraftingHelper.planMultiStep(
                "minecraft:oak_planks", 4, Map.of(), catalog, tags);
        assertFalse(emptyPlan.feasible());
        assertTrue(emptyPlan.missing().containsKey("#minecraft:oak_logs"),
                "Expected missing #minecraft:oak_logs, got: " + emptyPlan.missing());
        assertFalse(emptyPlan.missing().containsKey("aquaculture:driftwood"),
                "Must NEVER suggest aquaculture:driftwood when canonical #minecraft:oak_logs recipe exists");

        // With oak_log in inventory, it must pick minecraft:oak_planks cleanly.
        CompanionCraftingHelper.CraftPlan oakPlan = CompanionCraftingHelper.planMultiStep(
                "minecraft:oak_planks", 4, Map.of("minecraft:oak_log", 1), catalog, tags);
        assertTrue(oakPlan.feasible());
        assertEquals(1, oakPlan.steps().size());
        assertEquals("minecraft:oak_planks", oakPlan.steps().get(0).recipeId());
        assertEquals(1, oakPlan.steps().get(0).consumedIngredients().get("minecraft:oak_log"));

        // If player ONLY has aquaculture:driftwood in stock, 100%-satisfiable rule allows crafting with it!
        CompanionCraftingHelper.CraftPlan driftPlan = CompanionCraftingHelper.planMultiStep(
                "minecraft:oak_planks", 4, Map.of("aquaculture:driftwood", 1), catalog, tags);
        assertTrue(driftPlan.feasible());
        assertEquals("aquaculture:oak_planks_from_driftwood", driftPlan.steps().get(0).recipeId());
    }

    @Test
    void rankCandidateRecipesOrdersSatisfiableThenCanonicalThenObscure() {
        CompanionCraftingHelper.SimpleRecipe obscure = new CompanionCraftingHelper.SimpleRecipe(
                "randommod:stick_from_twig", "minecraft:stick", 4, Map.of("randommod:twig", 2), false);
        CompanionCraftingHelper.SimpleRecipe canonicalTag = new CompanionCraftingHelper.SimpleRecipe(
                "minecraft:stick", "minecraft:stick", 4, Map.of("#minecraft:planks", 2), false);
        CompanionCraftingHelper.SimpleRecipe cTag = new CompanionCraftingHelper.SimpleRecipe(
                "compat:stick_from_c_planks", "minecraft:stick", 4, Map.of("#c:planks", 2), false);

        List<CompanionCraftingHelper.SimpleRecipe> rankedEmpty = CompanionCraftingHelper.rankCandidateRecipes(
                List.of(obscure, cTag, canonicalTag), Map.of(), Map.of());
        assertEquals("minecraft:stick", rankedEmpty.get(0).id());
        assertEquals("randommod:stick_from_twig", rankedEmpty.get(rankedEmpty.size() - 1).id());

        // When only randommod:twig is in stock, it becomes 100% satisfiable and ranks first.
        List<CompanionCraftingHelper.SimpleRecipe> rankedWithTwig = CompanionCraftingHelper.rankCandidateRecipes(
                List.of(canonicalTag, obscure), Map.of("randommod:twig", 4), Map.of());
        assertEquals("randommod:stick_from_twig", rankedWithTwig.get(0).id());
    }

    @Test
    void storageCombinedPlanWithdrawsOnlyMissingBaseIngredients() {
        // Companion has 1 oak_log and 1 iron_ingot; storage has 2 more iron_ingots.
        // Crafting an iron_pickaxe needs 3 iron_ingot + 2 sticks (from 2 planks from 1 oak_log).
        Map<String, Integer> inv = Map.of(
                "minecraft:oak_log", 1,
                "minecraft:iron_ingot", 1
        );
        Map<String, Integer> combined = new LinkedHashMap<>(inv);
        combined.put("minecraft:iron_ingot", 3);

        List<CompanionCraftingHelper.SimpleRecipe> catalog = CompanionCraftingHelper.defaultBasicRecipes();
        CompanionCraftingHelper.CraftPlan invOnly = CompanionCraftingHelper.planMultiStep(
                "minecraft:iron_pickaxe", 1, inv, catalog);
        assertFalse(invOnly.feasible());

        CompanionCraftingHelper.CraftPlan combinedPlan = CompanionCraftingHelper.planMultiStep(
                "minecraft:iron_pickaxe", 1, combined, catalog);
        assertTrue(combinedPlan.feasible());
        assertTrue(combinedPlan.requiresTable());

        // Must withdraw ONLY 2 iron_ingots (NOT planks, NOT sticks, NOT the 1 iron_ingot already in inventory!).
        Map<String, Integer> toWithdraw = CompanionCraftingHelper.computeMissingBaseIngredients(combinedPlan, inv);
        assertEquals(Map.of("minecraft:iron_ingot", 2), toWithdraw);
    }

    @Test
    void multiStationStonecuttingAndSmithingPlansTrackRequiredStations() {
        CompanionCraftingHelper.SimpleRecipe stonecutStairs = new CompanionCraftingHelper.SimpleRecipe(
                "minecraft:stone_brick_stairs_from_stone_bricks_stonecutting",
                "minecraft:stone_brick_stairs",
                1,
                Map.of("minecraft:stone_bricks", 1),
                false,
                "stonecutter"
        );
        CompanionCraftingHelper.SimpleRecipe netheritePick = new CompanionCraftingHelper.SimpleRecipe(
                "minecraft:netherite_pickaxe_smithing",
                "minecraft:netherite_pickaxe",
                1,
                Map.of(
                        "minecraft:netherite_upgrade_smithing_template", 1,
                        "minecraft:diamond_pickaxe", 1,
                        "minecraft:netherite_ingot", 1
                ),
                false,
                "smithing_table"
        );

        CompanionCraftingHelper.CraftPlan cutPlan = CompanionCraftingHelper.planMultiStep(
                "minecraft:stone_brick_stairs", 4,
                Map.of("minecraft:stone_bricks", 4),
                List.of(stonecutStairs));
        assertTrue(cutPlan.feasible());
        assertFalse(cutPlan.requiresTable());
        assertTrue(cutPlan.requiredStations().contains("stonecutter"));
        assertEquals("stonecutter", cutPlan.steps().get(0).station());

        CompanionCraftingHelper.CraftPlan smithPlan = CompanionCraftingHelper.planMultiStep(
                "minecraft:netherite_pickaxe", 1,
                Map.of(
                        "minecraft:netherite_upgrade_smithing_template", 1,
                        "minecraft:diamond_pickaxe", 1,
                        "minecraft:netherite_ingot", 1
                ),
                List.of(netheritePick));
        assertTrue(smithPlan.feasible());
        assertFalse(smithPlan.requiresTable());
        assertTrue(smithPlan.requiredStations().contains("smithing_table"));
    }

    @Test
    void craftingTerminalAndFuelHelpersWorkCorrectly() {
        assertTrue(CompanionCraftingHelper.isCraftingTerminalOrTableBlockId("minecraft:crafting_table"));
        assertTrue(CompanionCraftingHelper.isCraftingTerminalOrTableBlockId("ae2:crafting_terminal"));
        assertTrue(CompanionCraftingHelper.isCraftingTerminalOrTableBlockId("ae2:cable_bus"));
        assertTrue(CompanionCraftingHelper.isCraftingTerminalOrTableBlockId("refinedstorage:crafting_grid"));
        assertTrue(CompanionCraftingHelper.isCraftingTerminalOrTableBlockId("storagenetwork:request"));
        assertFalse(CompanionCraftingHelper.isCraftingTerminalOrTableBlockId("minecraft:furnace"));
        assertFalse(CompanionCraftingHelper.isCraftingTerminalOrTableBlockId("minecraft:chest"));

        assertEquals("minecraft:coal", CompanionCraftingHelper.selectPreferredFuelItem(
                Map.of("minecraft:oak_planks", 32, "minecraft:coal", 4, "minecraft:charcoal", 8)));
        assertEquals("minecraft:charcoal", CompanionCraftingHelper.selectPreferredFuelItem(
                Map.of("minecraft:oak_planks", 32, "minecraft:charcoal", 8)));
        assertEquals("minecraft:blaze_rod", CompanionCraftingHelper.selectPreferredFuelItem(
                Map.of("minecraft:oak_log", 16, "minecraft:blaze_rod", 2)));
        assertEquals("minecraft:oak_planks", CompanionCraftingHelper.selectPreferredFuelItem(
                Map.of("minecraft:oak_planks", 10)));

        assertEquals(1, CompanionCraftingHelper.estimateFuelNeeded("minecraft:coal", 8));
        assertEquals(2, CompanionCraftingHelper.estimateFuelNeeded("minecraft:coal", 9));
        assertEquals(1, CompanionCraftingHelper.estimateFuelNeeded("minecraft:blaze_rod", 12));
        assertEquals(2, CompanionCraftingHelper.estimateFuelNeeded("minecraft:oak_planks", 3));
    }

    @Test
    void jeiCatalystAndTerminalDetectionCoverVanillaAndModdedStations() {
        assertEquals("minecraft:crafting_table",
                CompanionWorldQuery.resolveJeiCatalyst("minecraft:crafting", "", true));
        assertEquals("minecraft:furnace",
                CompanionWorldQuery.resolveJeiCatalyst("minecraft:smelting", "", false));
        assertEquals("minecraft:blast_furnace",
                CompanionWorldQuery.resolveJeiCatalyst("minecraft:blasting", "", false));
        assertEquals("minecraft:smoker",
                CompanionWorldQuery.resolveJeiCatalyst("minecraft:smoking", "", false));
        assertEquals("minecraft:stonecutter",
                CompanionWorldQuery.resolveJeiCatalyst("minecraft:stonecutting", "", false));
        assertEquals("minecraft:smithing_table",
                CompanionWorldQuery.resolveJeiCatalyst("minecraft:smithing", "", false));
        assertEquals("create:mechanical_mixer",
                CompanionWorldQuery.resolveJeiCatalyst("create:mixing", "", false));
        assertEquals("xenoflux:alloy_foundry",
                CompanionWorldQuery.resolveJeiCatalyst("xenoflux:alloying", "", false));
        assertEquals("mekanism:metallurgic_infuser",
                CompanionWorldQuery.resolveJeiCatalyst("mekanism:metallurgic_infusing", "", false));
        assertEquals("enderio:alloy_smelter",
                CompanionWorldQuery.resolveJeiCatalyst("enderio:alloy_smelting", "", false));
        assertEquals("ae2:inscriber",
                CompanionWorldQuery.resolveJeiCatalyst("ae2:inscriber", "", false));

        assertTrue(CompanionWorldQuery.isStorageTerminalBlockId("ae2:controller"));
        assertTrue(CompanionWorldQuery.isStorageTerminalBlockId("ae2:cable_bus"));
        assertTrue(CompanionWorldQuery.isStorageTerminalBlockId("refinedstorage:crafting_grid"));
        assertTrue(CompanionWorldQuery.isStorageTerminalBlockId("storagenetwork:master"));
        assertTrue(CompanionWorldQuery.isStorageTerminalBlockId("sophisticatedstorage:controller"));
        assertTrue(CompanionWorldQuery.isStorageTerminalBlockId("storagedrawers:controller"));
        assertTrue(CompanionWorldQuery.isStorageTerminalBlockId("create:stock_ticker"));
        assertFalse(CompanionWorldQuery.isStorageTerminalBlockId("minecraft:stone"));
        assertFalse(CompanionWorldQuery.isStorageTerminalBlockId("minecraft:oak_planks"));

        assertEquals("output", CompanionWorldQuery.normalizeLookupMode("output"));
        assertEquals("input", CompanionWorldQuery.normalizeLookupMode("uses"));
        assertEquals("input", CompanionWorldQuery.normalizeLookupMode("input"));
        assertEquals("both", CompanionWorldQuery.normalizeLookupMode("both"));
    }

    @Test
    void buildCraftTreePureAggregatesRawMaterialsAndStorageFeasibility() {
        List<CompanionCraftingHelper.SimpleRecipe> catalog = CompanionCraftingHelper.defaultBasicRecipes();
        Map<String, Set<String>> tags = Map.of(
                "#minecraft:planks", Set.of("minecraft:oak_planks"),
                "#minecraft:logs", Set.of("minecraft:oak_log")
        );

        // 1 iron_pickaxe needs 3 iron_ingot + 2 stick (1 craft = 4 sticks from 2 planks from 1 oak_log).
        // Inventory has 1 oak_log + 1 iron_ingot; storage has 2 iron_ingots -> 100% feasible with storage!
        JsonObject tree = CompanionWorldQuery.buildCraftTreePure(
                "minecraft:iron_pickaxe",
                1,
                4,
                Map.of("minecraft:oak_log", 1, "minecraft:iron_ingot", 1),
                Map.of("minecraft:iron_ingot", 2),
                Set.of("minecraft:iron_pickaxe"),
                catalog,
                tags
        );

        assertTrue(tree.get("ok").getAsBoolean());
        assertEquals("minecraft:iron_pickaxe", tree.get("item").getAsString());
        assertTrue(tree.get("feasibleWithStorage").getAsBoolean(), "Expected feasible with storage: " + tree);
        assertTrue(tree.get("terminalAutocraftable").getAsBoolean());
        assertTrue(tree.getAsJsonObject("missing").isEmpty());
        assertEquals(1, tree.getAsJsonObject("haveInInventory").get("minecraft:iron_ingot").getAsInt());
        assertEquals(2, tree.getAsJsonObject("haveInStorage").get("minecraft:iron_ingot").getAsInt());
        assertEquals(1, tree.getAsJsonObject("haveInInventory").get("minecraft:oak_log").getAsInt());

        JsonObject root = tree.getAsJsonObject("tree");
        assertNotNull(root);
        assertEquals("minecraft:crafting_table", root.get("catalyst").getAsString());
        JsonArray children = root.getAsJsonArray("children");
        assertEquals(2, children.size());
    }

    @Test
    void describeBlockColorItClassifiesRealModdedAndVanillaTreeColorsAccurately() {
        // Pink cherry / sakura
        assertEquals("rosa/ciliegio",
                CompanionWorldQuery.describeBlockColorIt("minecraft:cherry_leaves", 0xF27FA5));
        assertEquals("rosa/ciliegio",
                CompanionWorldQuery.describeBlockColorIt("biomesoplenty:sakura_leaves", 0xFF99CC));

        // Purple jacaranda / latex
        assertEquals("viola/lavanda",
                CompanionWorldQuery.describeBlockColorIt("biomesoplenty:jacaranda_leaves", 0x8F63C4));
        assertEquals("viola/lavanda",
                CompanionWorldQuery.describeBlockColorIt("latexcraft:latex_tree_leaves", 0x7A4FA0));

        // Orange / red autumn maple
        assertEquals("arancione/autunnale",
                CompanionWorldQuery.describeBlockColorIt("autumnity:orange_maple_leaves", 0xD87F33));
        assertEquals("rosso/cremisi",
                CompanionWorldQuery.describeBlockColorIt("biomesoplenty:red_maple_leaves", 0x993333));

        // Blue magic trees
        assertEquals("blu/azzurro",
                CompanionWorldQuery.describeBlockColorIt("biomesoplenty:magic_leaves", 0x3366CC));

        // White birch
        assertEquals("bianco/neve",
                CompanionWorldQuery.describeBlockColorIt("minecraft:birch_log", 0xF7F7F7));

        // Green oak & dark green spruce
        assertEquals("verde chiaro",
                CompanionWorldQuery.describeBlockColorIt("minecraft:oak_leaves", 0x007C00));
        assertEquals("verde scuro",
                CompanionWorldQuery.describeBlockColorIt("minecraft:spruce_leaves", 0x1E4D2B));

        // Pure RGB MapColor fallback for generic modded block IDs without color keywords
        assertEquals("rosa/ciliegio",
                CompanionWorldQuery.describeBlockColorIt("custommod:mystery_canopy", 0xF27FA5));
        assertEquals("viola/lavanda",
                CompanionWorldQuery.describeBlockColorIt("custommod:mystery_canopy", 0x7F3FB2));
        assertEquals("blu/azzurro",
                CompanionWorldQuery.describeBlockColorIt("custommod:mystery_canopy", 0x334CB2));
        assertEquals("arancione/autunnale",
                CompanionWorldQuery.describeBlockColorIt("custommod:mystery_canopy", 0xD87F33));
        assertEquals("bianco/neve",
                CompanionWorldQuery.describeBlockColorIt("custommod:mystery_block", 0xF5F5F5));
    }
}
