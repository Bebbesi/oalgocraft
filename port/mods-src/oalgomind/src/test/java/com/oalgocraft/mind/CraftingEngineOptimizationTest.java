package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.autonomy.CraftingEngine;
import com.oalgocraft.mind.autonomy.CraftingEngine.CraftPlan;
import com.oalgocraft.mind.autonomy.CraftingEngine.CraftStep;
import com.oalgocraft.mind.autonomy.CraftingEngine.DetailedCraftPlan;
import com.oalgocraft.mind.autonomy.CraftingEngine.IngredientDeficit;
import com.oalgocraft.mind.autonomy.CraftingEngine.InventoryLockManager;
import com.oalgocraft.mind.autonomy.CraftingEngine.LockLease;
import com.oalgocraft.mind.autonomy.CraftingEngine.NearbyStation;
import com.oalgocraft.mind.autonomy.CraftingEngine.Recipe;
import com.oalgocraft.mind.autonomy.CraftingEngine.RecipeDagIndex;
import com.oalgocraft.mind.autonomy.CraftingEngine.StationCategory;
import com.oalgocraft.mind.autonomy.CraftingEngine.StationProfile;
import com.oalgocraft.mind.autonomy.CraftingEngine.StationRouteDecision;
import com.oalgocraft.mind.companion.ai.CompanionCraftingHelper;
import com.oalgocraft.mind.companion.ai.CompanionCraftingHelper.CompanionLockLease;
import com.oalgocraft.mind.companion.ai.CompanionCraftingHelper.DeficitEntry;
import com.oalgocraft.mind.companion.ai.CompanionCraftingHelper.SimpleRecipe;
import com.oalgocraft.mind.companion.ai.CompanionCraftingHelper.StationCandidate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Wave 16 crafting engine optimization & reliability unit tests covering:
 * <ul>
 *   <li>Memoized multi-step recipe dependency DAG solver (diamond DAG scaling, bitmask &amp; BitSet paths)</li>
 *   <li>O(1) array-indexed cycle detection &amp; Tarjan SCC analysis with acyclic fallback preservation</li>
 *   <li>Exact missing-ingredient deficit breakdown &amp; phantom-surplus regression verification</li>
 *   <li>Multi-station auto-routing across crafting table, furnace/blast/smoker, stonecutter, smithing,
 *       Create, Mekanism, and AE2 modded stations</li>
 *   <li>Zero stale inventory locks (fenced generation leases, heartbeat, TTL reaping, atomic stock validation)</li>
 * </ul>
 */
class CraftingEngineOptimizationTest {

    @BeforeEach
    void setUp() {
        CraftingEngine.inventoryLockManager().reset();
        CompanionCraftingHelper.resetInventoryLocksForTests();
    }

    @AfterEach
    void tearDown() {
        CraftingEngine.inventoryLockManager().reset();
        CompanionCraftingHelper.resetInventoryLocksForTests();
    }

    // -------------------------------------------------------------------------
    // 1. Memoized multi-step DAG solver & deep diamond DAG scaling
    // -------------------------------------------------------------------------

    @Test
    void craftingEngineMemoizedDagSolverEliminatesDiamondExponentialBlowup() {
        // Build a 14-layer diamond DAG: tier_k requires 1x tier_{k-1}_a + 1x tier_{k-1}_b,
        // and both branches depend on tier_{k-1}. Unmemoized DFS visits > 2^14 = 16,384 nodes!
        List<Recipe> recipes = new ArrayList<>();
        int layers = 14;
        for (int i = 1; i <= layers; i++) {
            String prev = (i == 1) ? "test:raw_essence" : ("test:node_" + (i - 1));
            String left = "test:left_" + i;
            String right = "test:right_" + i;
            String node = "test:node_" + i;
            recipes.add(Recipe.shapeless(left, 1, Map.of(prev, 1)));
            recipes.add(Recipe.shapeless(right, 1, Map.of(prev, 1)));
            recipes.add(Recipe.shapeless(node, 1, Map.of(left, 1, right, 1)));
        }

        String target = "test:node_" + layers;
        DetailedCraftPlan emptyDetailed = CraftingEngine.planCraftingDetailed(
                target, 1, Map.of(), recipes, null, 64);
        assertFalse(emptyDetailed.plan().feasible());
        assertFalse(emptyDetailed.plan().cycleDetected());
        assertEquals(1 << layers, emptyDetailed.plan().missingRawMaterials().get("test:raw_essence"),
                "Exact raw essence deficit for 14-layer diamond DAG must be 2^14 = 16384");
        assertTrue(emptyDetailed.stats().memoHits() > 0,
                "Expected memo hits on diamond DAG, got stats=" + emptyDetailed.stats());
        assertTrue(emptyDetailed.stats().nodesVisited() < 500,
                "Memoized solver must avoid exponential blowup (visited=" + emptyDetailed.stats().nodesVisited() + ")");

        // Now verify full feasibility when supplying exact 16,384 raw_essence.
        DetailedCraftPlan feasibleDetailed = CraftingEngine.planCraftingDetailed(
                target, 1, Map.of("test:raw_essence", 1 << layers), recipes, null, 64);
        assertTrue(feasibleDetailed.plan().feasible(), "Exact stock must produce feasible diamond DAG plan");
        assertTrue(feasibleDetailed.plan().missingRawMaterials().isEmpty());
        assertEquals(0, feasibleDetailed.plan().remainingInventory().getOrDefault("test:raw_essence", 0));
        assertTrue(feasibleDetailed.deficitBreakdown().isEmpty());

        // Verify reusable RecipeDagIndex across >64 nodes (exercises BitSet closure path cleanly).
        List<Recipe> largeCatalog = new ArrayList<>(recipes);
        for (int i = 0; i < 40; i++) {
            largeCatalog.add(Recipe.shapeless("test:extra_" + i, 1,
                    Map.of(i == 0 ? "test:raw_essence" : "test:extra_" + (i - 1), 1)));
        }
        largeCatalog.add(Recipe.shapeless("test:mega_root", 1,
                Map.of(target, 1, "test:extra_39", 1)));

        RecipeDagIndex index = CraftingEngine.analyzeRecipeDag(largeCatalog, null);
        assertTrue(index.nodeCount() > 64, "Expected >64 nodes to exercise BitSet path, got " + index.nodeCount());
        assertFalse(index.isInCycleScc("test:mega_root"));
        assertFalse(index.topologicalOrder().isEmpty());

        DetailedCraftPlan megaMiss = CraftingEngine.planCraftingWithIndex(
                "test:mega_root", 1, Map.of("test:raw_essence", 100), index, 64);
        assertFalse(megaMiss.plan().feasible());
        assertEquals((1 << layers) + 1 - 100, megaMiss.plan().missingRawMaterials().get("test:raw_essence"));
        assertTrue(megaMiss.stats().memoHits() > 0);
    }

    @Test
    void companionDagSolverMemoizesDeepDiamondGraphWithExactDeficits() {
        List<SimpleRecipe> recipes = new ArrayList<>();
        int layers = 12;
        for (int i = 1; i <= layers; i++) {
            String prev = (i == 1) ? "test:raw_crystal" : ("test:tier_" + (i - 1));
            String a = "test:branch_a_" + i;
            String b = "test:branch_b_" + i;
            String t = "test:tier_" + i;
            recipes.add(new SimpleRecipe("r:" + a, a, 1, Map.of(prev, 1), false));
            recipes.add(new SimpleRecipe("r:" + b, b, 1, Map.of(prev, 1), false));
            recipes.add(new SimpleRecipe("r:" + t, t, 1, Map.of(a, 1, b, 1), false));
        }

        CompanionCraftingHelper.DetailedCraftPlan detailed = CompanionCraftingHelper.planMultiStepDetailed(
                "test:tier_" + layers, 1, Map.of(), recipes, Map.of(), 64);
        assertFalse(detailed.plan().feasible());
        assertFalse(detailed.cycleDetected());
        assertEquals(1 << layers, detailed.plan().missing().get("test:raw_crystal"));
        assertTrue(detailed.metrics().memoHits() > 0,
                "Expected memo hits on companion diamond DAG, got " + detailed.metrics());
        assertTrue(detailed.metrics().nodesVisited() < 400,
                "Memoized companion solver must avoid exponential blowup (visited="
                        + detailed.metrics().nodesVisited() + ")");

        // Feasible with exact stock
        CompanionCraftingHelper.DetailedCraftPlan ok = CompanionCraftingHelper.planMultiStepDetailed(
                "test:tier_" + layers, 1, Map.of("test:raw_crystal", 1 << layers), recipes, Map.of(), 64);
        assertTrue(ok.plan().feasible());
        assertTrue(ok.plan().missing().isEmpty());
    }

    // -------------------------------------------------------------------------
    // 2. O(1) Cycle Detection & Tarjan SCC Analysis
    // -------------------------------------------------------------------------

    @Test
    void o1CycleDetectionAndTarjanSccDetectSelfMutualAndThreeWayCycles() {
        List<Recipe> cyclic = List.of(
                Recipe.shapeless("test:self_loop", 1, Map.of("test:self_loop", 1)),
                Recipe.shapeless("test:a", 1, Map.of("test:b", 1)),
                Recipe.shapeless("test:b", 1, Map.of("test:c", 1)),
                Recipe.shapeless("test:c", 1, Map.of("test:a", 1)),
                Recipe.shapeless("test:acyclic", 1, Map.of("minecraft:iron_ingot", 2))
        );

        RecipeDagIndex idx = CraftingEngine.analyzeRecipeDag(cyclic, null);
        assertTrue(idx.isInCycleScc("test:self_loop"));
        assertTrue(idx.isInCycleScc("test:a"));
        assertTrue(idx.isInCycleScc("test:b"));
        assertTrue(idx.isInCycleScc("test:c"));
        assertFalse(idx.isInCycleScc("test:acyclic"));
        assertFalse(idx.isInCycleScc("minecraft:iron_ingot"));
        assertEquals(4, idx.sccCycleNodeCount());

        DetailedCraftPlan selfPlan = CraftingEngine.planCraftingDetailed(
                "test:self_loop", 1, Map.of(), cyclic, null, 16);
        assertFalse(selfPlan.plan().feasible());
        assertTrue(selfPlan.plan().cycleDetected());
        assertTrue(selfPlan.stats().cyclesDetected() >= 1);
        assertTrue(selfPlan.deficitBreakdown().stream().anyMatch(IngredientDeficit::blockedByCycle));

        DetailedCraftPlan threeWay = CraftingEngine.planCraftingDetailed(
                "test:a", 2, Map.of(), cyclic, null, 16);
        assertFalse(threeWay.plan().feasible());
        assertTrue(threeWay.plan().cycleDetected());
        assertTrue(threeWay.deficitBreakdown().stream()
                .anyMatch(d -> d.itemId().equals("test:a") && d.blockedByCycle() && d.missing() == 2));

        // CompanionCraftingHelper cycle detection + acyclic fallback
        List<SimpleRecipe> compCyclic = List.of(
                new SimpleRecipe("c:ab", "test:alpha", 1, Map.of("test:beta", 1), false),
                new SimpleRecipe("c:ba", "test:beta", 1, Map.of("test:alpha", 1), false)
        );
        CompanionCraftingHelper.DetailedCraftPlan compCyclePlan = CompanionCraftingHelper.planMultiStepDetailed(
                "test:alpha", 1, Map.of(), compCyclic, Map.of());
        assertFalse(compCyclePlan.plan().feasible());
        assertTrue(compCyclePlan.cycleDetected());
        assertTrue(compCyclePlan.metrics().cyclesPruned() >= 1);
        assertTrue(compCyclePlan.metrics().sccCycleNodes() >= 2);
        assertTrue(compCyclePlan.deficitBreakdown().stream().anyMatch(DeficitEntry::blockedByCycle));

        // Acyclic alternative must succeed without setting cycleDetected
        List<SimpleRecipe> compWithFallback = new ArrayList<>(compCyclic);
        compWithFallback.add(new SimpleRecipe("c:ok", "test:alpha", 1, Map.of("minecraft:stone", 2), false));
        CompanionCraftingHelper.DetailedCraftPlan compFallback = CompanionCraftingHelper.planMultiStepDetailed(
                "test:alpha", 1, Map.of("minecraft:stone", 2), compWithFallback, Map.of());
        assertTrue(compFallback.plan().feasible());
        assertFalse(compFallback.cycleDetected());
    }

    // -------------------------------------------------------------------------
    // 3. Exact Missing-Ingredient Deficit Breakdown & Phantom-Surplus Regression
    // -------------------------------------------------------------------------

    @Test
    void exactDeficitBreakdownFixesPhantomSurplusUndercountingInBothSolvers() {
        // target requires 3x mid + 2x branch; branch requires 2x mid; mid crafts 4x mid from 1x raw.
        // Total mid needed = 3 + 4 = 7 -> requires 2x raw (8x mid), NEVER 1x raw (4x mid)!
        List<Recipe> engineRecipes = List.of(
                Recipe.shapeless("test:mid", 4, Map.of("test:raw", 1)),
                Recipe.shapeless("test:branch", 1, Map.of("test:mid", 2)),
                Recipe.shapeless("test:target", 1, Map.of("test:mid", 3, "test:branch", 2))
        );
        List<SimpleRecipe> compRecipes = List.of(
                new SimpleRecipe("r:mid", "test:mid", 4, Map.of("test:raw", 1), false),
                new SimpleRecipe("r:branch", "test:branch", 1, Map.of("test:mid", 2), false),
                new SimpleRecipe("r:target", "test:target", 1, Map.of("test:mid", 3, "test:branch", 2), true)
        );

        // Case A: Empty inventory -> exact missing raw MUST be 2 in BOTH solvers
        DetailedCraftPlan engEmpty = CraftingEngine.planCraftingDetailed("test:target", 1, Map.of(), engineRecipes, null, 16);
        assertFalse(engEmpty.plan().feasible());
        assertEquals(2, engEmpty.plan().missingRawMaterials().get("test:raw"));

        CompanionCraftingHelper.DetailedCraftPlan compEmpty =
                CompanionCraftingHelper.planMultiStepDetailed("test:target", 1, Map.of(), compRecipes, Map.of());
        assertFalse(compEmpty.plan().feasible());
        assertEquals(2, compEmpty.plan().missing().get("test:raw"),
                "CompanionCraftingHelper must not phantom-reuse parent-consumed mid items");

        // Case B: Partial inventory {mid: 2, raw: 1} -> 2 + 4 = 6 mid, still short 1 mid -> exact missing raw = 1!
        DetailedCraftPlan engPartial = CraftingEngine.planCraftingDetailed(
                "test:target", 1, Map.of("test:mid", 2, "test:raw", 1), engineRecipes, null, 16);
        assertFalse(engPartial.plan().feasible());
        assertEquals(1, engPartial.plan().missingRawMaterials().get("test:raw"));
        assertEquals(1, engPartial.deficitBreakdown().size());
        IngredientDeficit engDef = engPartial.deficitBreakdown().get(0);
        assertEquals("test:raw", engDef.itemId());
        assertEquals(2, engDef.required());
        assertEquals(1, engDef.available());
        assertEquals(1, engDef.missing());
        assertEquals(engDef.required() - engDef.available(), engDef.missing());
        assertTrue(engDef.isRawLeaf());
        assertFalse(engDef.blockedByCycle());

        // Verify JSON serialization carries deficitBreakdown & solverStats
        JsonObject engJson = engPartial.toJson();
        assertTrue(engJson.has("deficitBreakdown"));
        assertEquals(1, engJson.getAsJsonArray("deficitBreakdown").size());
        assertTrue(engJson.has("solverStats"));
        assertTrue(engJson.has("directMissingIngredients"));

        CompanionCraftingHelper.DetailedCraftPlan compPartial = CompanionCraftingHelper.planMultiStepDetailed(
                "test:target", 1, Map.of("test:mid", 2, "test:raw", 1), compRecipes, Map.of());
        assertFalse(compPartial.plan().feasible());
        assertEquals(1, compPartial.plan().missing().get("test:raw"));
        assertEquals(1, compPartial.deficitBreakdown().size());
        DeficitEntry compDef = compPartial.deficitBreakdown().get(0);
        assertEquals("test:raw", compDef.itemId());
        assertEquals(2, compDef.required());
        assertEquals(1, compDef.available());
        assertEquals(1, compDef.missing());
        assertTrue(compDef.isRawLeaf());

        // Case C: Exact stock {mid: 3, raw: 1} -> 3 + 4 = 7 mid -> 100% feasible with 0 leftover!
        assertTrue(CraftingEngine.planCrafting("test:target", 1, Map.of("test:mid", 3, "test:raw", 1), engineRecipes).feasible());
        assertTrue(CompanionCraftingHelper.planMultiStep("test:target", 1, Map.of("test:mid", 3, "test:raw", 1), compRecipes).feasible());
    }

    @Test
    void craftingEngineSupportsTagIngredientsInDagPlanner() {
        List<Recipe> tagRecipes = List.of(
                Recipe.shapeless("minecraft:oak_planks", 4, Map.of("#minecraft:oak_logs", 1)),
                Recipe.shaped("minecraft:stick", 4, 1, 2, List.of("#minecraft:planks", "#minecraft:planks")),
                Recipe.shaped("minecraft:chest", 1, 3, 3, List.of(
                        "#minecraft:planks", "#minecraft:planks", "#minecraft:planks",
                        "#minecraft:planks", "", "#minecraft:planks",
                        "#minecraft:planks", "#minecraft:planks", "#minecraft:planks"))
        );

        DetailedCraftPlan fromLogs = CraftingEngine.planCraftingDetailed(
                "minecraft:chest", 1, Map.of("minecraft:stripped_oak_log", 2), tagRecipes, null, 16);
        assertTrue(fromLogs.plan().feasible(), "2 stripped_oak_logs should craft 1 chest via #minecraft:oak_logs -> #minecraft:planks");
        assertTrue(fromLogs.requiredStations().contains(CraftingEngine.STATION_CRAFTING_TABLE));

        DetailedCraftPlan missingLogs = CraftingEngine.planCraftingDetailed(
                "minecraft:chest", 1, Map.of("minecraft:oak_planks", 4), tagRecipes, null, 16);
        assertFalse(missingLogs.plan().feasible());
        assertEquals(1, missingLogs.plan().missingRawMaterials().get("#minecraft:oak_logs"));
    }

    // -------------------------------------------------------------------------
    // 4. Multi-Station Auto-Routing (Vanilla + Create + Mekanism + AE2)
    // -------------------------------------------------------------------------

    @Test
    void nonGridAndModdedStationsNeverMisrouteTo2x2InventoryGrid() {
        Recipe stonecut = Recipe.stonecutting("minecraft:stone_brick_stairs", 1, "minecraft:stone_bricks");
        Recipe smithing = Recipe.smithing("minecraft:netherite_pickaxe",
                "minecraft:netherite_upgrade_smithing_template",
                "minecraft:diamond_pickaxe",
                "minecraft:netherite_ingot");
        Recipe createPress = Recipe.modded("create:pressing/iron_sheet", "create:iron_sheet", 1,
                Map.of("minecraft:iron_ingot", 1), "create:pressing");
        Recipe mekInfuse = Recipe.modded("mekanism:infusing/infused_alloy", "mekanism:alloy_infused", 1,
                Map.of("minecraft:iron_ingot", 1, "minecraft:redstone", 1), "mekanism:metallurgic_infusing");
        Recipe ae2Inscribe = Recipe.modded("ae2:inscriber/printed_silicon", "ae2:printed_silicon", 1,
                Map.of("ae2:silicon", 1), "ae2:inscriber");
        Recipe hand2x2 = Recipe.shapeless("minecraft:oak_planks", 4, Map.of("minecraft:oak_log", 1));

        assertTrue(hand2x2.fits2x2());
        assertFalse(stonecut.fits2x2(), "Stonecutter recipe must NEVER fit 2x2 inventory grid");
        assertTrue(stonecut.isStonecutting());
        assertFalse(smithing.fits2x2(), "Smithing recipe must NEVER fit 2x2 inventory grid");
        assertTrue(smithing.isSmithing());
        assertFalse(createPress.fits2x2(), "Create press recipe must NEVER fit 2x2 inventory grid");
        assertTrue(createPress.isModdedMachine());
        assertEquals(CraftingEngine.STATION_CREATE_PRESS, createPress.station());
        assertFalse(mekInfuse.fits2x2(), "Mekanism infuser recipe must NEVER fit 2x2 inventory grid");
        assertEquals(CraftingEngine.STATION_MEK_METALLURGIC_INFUSER, mekInfuse.station());
        assertFalse(ae2Inscribe.fits2x2(), "AE2 inscriber recipe must NEVER fit 2x2 inventory grid");
        assertEquals(CraftingEngine.STATION_AE2_INSCRIBER, ae2Inscribe.station());

        // End-to-end multi-station dependency plan spanning blast_furnace -> Create -> Mekanism -> AE2 -> smithing!
        List<Recipe> megaChain = List.of(
                Recipe.smelting("minecraft:iron_ingot", 1, "minecraft:raw_iron", CraftingEngine.STATION_BLAST_FURNACE),
                createPress,
                Recipe.modded("mekanism:infuse_sheet", "mekanism:alloy_infused", 1,
                        Map.of("create:iron_sheet", 1, "minecraft:redstone", 1), "mekanism:metallurgic_infusing"),
                Recipe.modded("ae2:circuit", "ae2:logic_processor", 1,
                        Map.of("mekanism:alloy_infused", 1, "ae2:silicon", 1), "ae2:inscriber"),
                Recipe.smithing("test:quantum_pickaxe", "test:quantum_template",
                        "minecraft:diamond_pickaxe", "ae2:logic_processor")
        );
        DetailedCraftPlan chainPlan = CraftingEngine.planCraftingDetailed(
                "test:quantum_pickaxe", 1,
                Map.of("minecraft:raw_iron", 1, "minecraft:redstone", 1, "ae2:silicon", 1,
                        "test:quantum_template", 1, "minecraft:diamond_pickaxe", 1),
                megaChain, null, 16);
        assertTrue(chainPlan.plan().feasible(), "Full modded multi-station chain must be feasible");
        assertEquals(5, chainPlan.plan().steps().size());
        assertTrue(chainPlan.requiredStations().contains(CraftingEngine.STATION_BLAST_FURNACE));
        assertTrue(chainPlan.requiredStations().contains(CraftingEngine.STATION_CREATE_PRESS));
        assertTrue(chainPlan.requiredStations().contains(CraftingEngine.STATION_MEK_METALLURGIC_INFUSER));
        assertTrue(chainPlan.requiredStations().contains(CraftingEngine.STATION_AE2_INSCRIBER));
        assertTrue(chainPlan.requiredStations().contains(CraftingEngine.STATION_SMITHING_TABLE));
        for (CraftStep step : chainPlan.plan().steps()) {
            assertFalse(step.fits2x2());
        }
    }

    @Test
    void craftingEngineAutoRoutesAcrossVanillaAndModdedStationsAvoidingOccupiedBlocks() {
        // Verify ore vs food classifier safety
        assertTrue(CraftingEngine.isBlastableItem("minecraft:raw_iron"));
        assertFalse(CraftingEngine.isSmokableItem("minecraft:raw_iron"));
        assertTrue(CraftingEngine.isSmokableItem("minecraft:beef"));
        assertFalse(CraftingEngine.isBlastableItem("minecraft:beef"));

        // 1. Blastable ore prefers blast_furnace over closer standard furnace
        List<NearbyStation> kitchen = List.of(
                new NearbyStation(0, 64, 1, "minecraft:furnace", 1.0, false, false, false, true),
                new NearbyStation(2, 64, 0, "minecraft:blast_furnace", 2.0, false, false, true, true),
                new NearbyStation(3, 64, 0, "minecraft:smoker", 3.0, false, false, false, true)
        );
        StationRouteDecision oreRoute = CraftingEngine.routeStation("furnace", "minecraft:raw_iron", kitchen, Map.of());
        assertTrue(oreRoute.found());
        assertEquals(CraftingEngine.STATION_BLAST_FURNACE, oreRoute.resolvedStation());
        assertEquals(StationCategory.BLAST_FURNACE, oreRoute.category());

        // 2. Food prefers smoker over closer standard furnace
        StationRouteDecision foodRoute = CraftingEngine.routeStation("furnace", "minecraft:beef", kitchen, Map.of());
        assertTrue(foodRoute.found());
        assertEquals(CraftingEngine.STATION_SMOKER, foodRoute.resolvedStation());
        assertEquals(StationCategory.SMOKER, foodRoute.category());

        // 3. When blast_furnace is occupied by another item, falls back automatically to idle standard furnace!
        List<NearbyStation> occupiedBlast = List.of(
                new NearbyStation(1, 64, 0, "minecraft:blast_furnace", 1.0, true, true, true, true),
                new NearbyStation(3, 64, 0, "minecraft:furnace", 3.0, false, false, false, true)
        );
        StationRouteDecision fallbackFurnace = CraftingEngine.routeStation(
                "blast_furnace", "minecraft:raw_iron", occupiedBlast, Map.of());
        assertTrue(fallbackFurnace.found());
        assertEquals(CraftingEngine.STATION_FURNACE, fallbackFurnace.resolvedStation());
        assertTrue(fallbackFurnace.usedFallback());
        assertEquals(3, fallbackFurnace.selectedStation().x());

        // 4. Crafting table routes to AE2 crafting terminal when no vanilla bench is present
        List<NearbyStation> ae2Base = List.of(
                new NearbyStation(2, 64, 2, "ae2:crafting_terminal", 2.8, false, false, true, false),
                new NearbyStation(4, 64, 2, "ae2:inscriber", 4.4, false, false, true, false),
                new NearbyStation(5, 64, 2, "mekanism:elite_infusing_factory", 5.3, false, false, true, false),
                new NearbyStation(6, 64, 2, "create:mechanical_press", 6.3, false, false, true, false)
        );
        StationRouteDecision tableViaAe2 = CraftingEngine.routeStation("crafting_table", "", ae2Base, Map.of());
        assertTrue(tableViaAe2.found());
        assertEquals("ae2:crafting_terminal", tableViaAe2.selectedStation().blockId());

        // 5. Mekanism tiered factory auto-routes for metallurgic_infusing recipe type
        StationRouteDecision mekRoute = CraftingEngine.routeStation(
                "mekanism:metallurgic_infusing", "minecraft:iron_ingot", ae2Base, Map.of());
        assertTrue(mekRoute.found());
        assertEquals(CraftingEngine.STATION_MEK_METALLURGIC_INFUSER, mekRoute.resolvedStation());
        assertEquals(StationCategory.MEKANISM_MACHINE, mekRoute.category());
        assertEquals("mekanism:elite_infusing_factory", mekRoute.selectedStation().blockId());
        assertFalse(mekRoute.inWorldMachine());

        // 6. AE2 inscriber auto-routes with exact container slot profile
        StationRouteDecision ae2Route = CraftingEngine.routeStation("ae2:inscribing", "ae2:silicon", ae2Base, Map.of());
        assertTrue(ae2Route.found());
        assertEquals(CraftingEngine.STATION_AE2_INSCRIBER, ae2Route.resolvedStation());
        assertEquals(StationCategory.AE2_STATION, ae2Route.category());
        StationProfile inscriberProfile = CraftingEngine.getStationProfile("ae2:inscriber");
        assertEquals(3, inscriberProfile.defaultInputSlotsCopy().length);
        assertEquals(3, inscriberProfile.defaultOutputSlotsCopy()[0]);

        // 7. Create mechanical_press routes and flags in-world processor cleanly
        StationRouteDecision createRoute = CraftingEngine.routeStation(
                "create:pressing", "minecraft:iron_ingot", ae2Base, Map.of());
        assertTrue(createRoute.found());
        assertEquals(CraftingEngine.STATION_CREATE_PRESS, createRoute.resolvedStation());
        assertEquals(StationCategory.CREATE_MACHINE, createRoute.category());
        assertTrue(createRoute.inWorldMachine());

        // 8. Auto-place recommendation for stonecutter & smithing_table from inventory when none in world
        StationRouteDecision cutPlace = CraftingEngine.routeStation(
                "minecraft:stonecutting", "minecraft:stone", List.of(), Map.of("minecraft:stonecutter", 1));
        assertTrue(cutPlace.found());
        assertTrue(cutPlace.shouldAutoPlace());
        assertEquals("minecraft:stonecutter", cutPlace.autoPlaceItemId());

        StationRouteDecision smithPlace = CraftingEngine.routeStation(
                "smithing", "minecraft:diamond_pickaxe", List.of(), Map.of("minecraft:smithing_table", 1));
        assertTrue(smithPlace.found());
        assertTrue(smithPlace.shouldAutoPlace());
        assertEquals("minecraft:smithing_table", smithPlace.autoPlaceItemId());
    }

    @Test
    void companionStationAutoRouterSkipsOccupiedFurnacesAndSupportsModdedStations() {
        // Nearest blast_furnace is occupied with raw_gold; second furnace is idle; third has raw_iron (same item!).
        List<StationCandidate> furnaces = List.of(
                new StationCandidate(0, 64, 1, "minecraft:blast_furnace", 1.0, "minecraft:raw_gold", 16, 64, true, true),
                new StationCandidate(2, 64, 0, "minecraft:furnace", 4.0, "", 0, 64, false, false),
                new StationCandidate(3, 64, 0, "minecraft:blast_furnace", 9.0, "minecraft:raw_iron", 8, 64, true, true)
        );
        // Must pick the compatible blast_furnace at x=3 (matching raw_iron with space), skipping occupied x=0!
        StationCandidate forIron = CompanionCraftingHelper.selectBestStation("furnace", "minecraft:raw_iron", furnaces);
        assertNotNull(forIron);
        assertEquals(3, forIron.x());
        assertEquals("minecraft:blast_furnace", forIron.blockId());

        // For raw_copper: both blast_furnaces are occupied by other ores -> automatically falls back to idle furnace at x=2!
        StationCandidate forCopper = CompanionCraftingHelper.selectBestStation("blast_furnace", "minecraft:raw_copper", furnaces);
        assertNotNull(forCopper);
        assertEquals(2, forCopper.x());
        assertEquals("minecraft:furnace", forCopper.blockId());

        // Full furnace stack (64/64) must be skipped
        List<StationCandidate> fullOnly = List.of(
                new StationCandidate(0, 64, 1, "minecraft:furnace", 1.0, "minecraft:raw_iron", 64, 64, true, true)
        );
        assertNull(CompanionCraftingHelper.selectBestStation("furnace", "minecraft:raw_iron", fullOnly));

        // Modded stations (Create, Mekanism tiered factory, AE2)
        assertEquals("create", CompanionCraftingHelper.stationFamily("create:pressing"));
        assertEquals("mekanism", CompanionCraftingHelper.stationFamily("mekanism:metallurgic_infusing"));
        assertEquals("ae2", CompanionCraftingHelper.stationFamily("ae2:inscriber"));
        assertTrue(CompanionCraftingHelper.isCompatibleStationBlock(
                "mekanism:metallurgic_infuser", "mekanism:ultimate_infusing_factory"));
        assertTrue(CompanionCraftingHelper.isCompatibleStationBlock(
                "create:pressing", "create:mechanical_press"));
        assertTrue(CompanionCraftingHelper.isCompatibleStationBlock(
                "ae2:inscribing", "ae2:inscriber"));
        assertTrue(CompanionCraftingHelper.isCompatibleStationBlock(
                "crafting_table", "ae2:crafting_terminal"));
    }

    // -------------------------------------------------------------------------
    // 5. Zero Stale Inventory Locks & Atomic Step Validation
    // -------------------------------------------------------------------------

    @Test
    void craftingEngineInventoryLockManagerPreventsStaleLocksAndClobbering() {
        InventoryLockManager lock = CraftingEngine.inventoryLockManager();
        assertFalse(lock.isLocked(100L));

        // Task 1 acquires lease at tick 100 with TTL 40
        Optional<LockLease> lease1Opt = lock.tryAcquire("craft-1", "craft.execute", 100L, 40L);
        assertTrue(lease1Opt.isPresent());
        LockLease lease1 = lease1Opt.get();
        assertTrue(lock.isLocked(110L));

        // Competing Task 2 is blocked while Task 1 is active
        assertTrue(lock.tryAcquire("craft-2", "craft.smelt", 110L, 40L).isEmpty());

        // Task 1 renews via heartbeat at tick 130 (new expiry = 170)
        assertTrue(lock.heartbeat("craft-1", lease1.generation(), 130L));
        assertTrue(lock.tryAcquire("craft-2", "craft.smelt", 150L, 40L).isEmpty());

        // Wrong generation or wrong owner cannot release or heartbeat
        assertFalse(lock.heartbeat("craft-1", lease1.generation() + 99, 155L));
        assertFalse(lock.release("craft-2", lease1.generation()));
        assertFalse(lock.release("craft-1", lease1.generation() + 1));

        // Simulate Task 1 crash/hang past TTL (tick 170 >= 130 + 40): Task 2 automatically reaps stale lock!
        Optional<LockLease> lease2Opt = lock.tryAcquire("craft-2", "craft.smelt", 170L, 40L);
        assertTrue(lease2Opt.isPresent(), "Stale lock past TTL must be automatically reaped");
        LockLease lease2 = lease2Opt.get();
        assertTrue(lease2.generation() > lease1.generation(), "Generation fencing token must strictly increase");
        assertEquals(1L, lock.staleReapCount());

        // Delayed cleanup from crashed Task 1 MUST NOT clobber Task 2's active lease!
        assertFalse(lock.release("craft-1", lease1.generation()));
        assertFalse(lock.forceReleaseOwner("craft-1"));
        assertTrue(lock.isLocked(175L));

        // Task 2 cleanly releases its own lease
        assertTrue(lock.release("craft-2", lease2.generation()));
        assertFalse(lock.isLocked(176L));
    }

    @Test
    void companionFencedLocksIsolateCompanionsReapStaleLeasesAndValidateStepsAtomically() {
        UUID azy = UUID.randomUUID();
        UUID ally = UUID.randomUUID();

        Optional<CompanionLockLease> l1 = CompanionCraftingHelper.tryAcquireInventoryLock(azy, "craft:chest", 1_000L, 5_000L);
        assertTrue(l1.isPresent());
        // Separate companion is never blocked by Azy's lock
        Optional<CompanionLockLease> lAlly = CompanionCraftingHelper.tryAcquireInventoryLock(ally, "craft:torch", 1_000L, 5_000L);
        assertTrue(lAlly.isPresent());

        // Concurrent call on same companion blocked until released or expired
        assertTrue(CompanionCraftingHelper.tryAcquireInventoryLock(azy, "smelt:iron", 2_000L, 5_000L).isEmpty());
        assertTrue(CompanionCraftingHelper.isInventoryLocked(azy, 2_000L));

        // Stale lock past TTL (now=7000 >= 1000+5000) is reaped automatically on acquire
        Optional<CompanionLockLease> l2 = CompanionCraftingHelper.tryAcquireInventoryLock(azy, "smelt:iron", 7_000L, 5_000L);
        assertTrue(l2.isPresent(), "Expired companion lock must be reaped cleanly");
        assertTrue(l2.get().generation() > l1.get().generation());
        assertTrue(CompanionCraftingHelper.staleLockReapCount() >= 1L);

        // Old lease release cannot clobber newer lease
        assertFalse(CompanionCraftingHelper.releaseInventoryLock(azy, l1.get().generation()));
        assertTrue(CompanionCraftingHelper.isInventoryLocked(azy, 7_500L));

        // Explicit stale lock reaper cleans up ally's expired lock at t=10_000
        assertEquals(1, CompanionCraftingHelper.reapStaleInventoryLocks(10_000L));
        assertFalse(CompanionCraftingHelper.isInventoryLocked(ally, 10_000L));
        assertTrue(CompanionCraftingHelper.releaseInventoryLock(azy, l2.get().generation()));
        assertFalse(CompanionCraftingHelper.isInventoryLocked(azy, 10_000L));

        // Atomic step validator catches stale-inventory races before mutating slots
        CompanionCraftingHelper.CraftPlan pickPlan = CompanionCraftingHelper.planMultiStep(
                "minecraft:wooden_pickaxe", 1, Map.of("minecraft:oak_log", 2),
                CompanionCraftingHelper.defaultBasicRecipes());
        assertTrue(pickPlan.feasible());
        assertTrue(CompanionCraftingHelper.validateStepsAgainstStock(
                pickPlan.steps(), Map.of("minecraft:oak_log", 2)));
        assertFalse(CompanionCraftingHelper.validateStepsAgainstStock(
                pickPlan.steps(), Map.of("minecraft:oak_log", 1)),
                "Stale inventory with only 1 oak_log must fail pre-execution atomic validation");
    }
}
