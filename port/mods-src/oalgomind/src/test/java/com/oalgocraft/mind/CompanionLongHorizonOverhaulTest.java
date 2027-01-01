package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.bridge.CommandRegistry;
import com.oalgocraft.mind.companion.ai.CompanionActionExecutor;
import com.oalgocraft.mind.companion.ai.CompanionCraftingHelper;
import com.oalgocraft.mind.companion.ai.CompanionCraftingHelper.CraftPlan;
import com.oalgocraft.mind.companion.ai.CompanionCraftingHelper.SimpleRecipe;
import com.oalgocraft.mind.companion.ai.CompanionPathNavigator;
import com.oalgocraft.mind.companion.ai.CompanionPathNavigator.RecoveryAction;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue.Status;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue.StepOutcome;
import com.oalgocraft.mind.companion.ai.CompanionWorldQuery;
import com.oalgocraft.mind.companion.ai.CompanionWorldQuery.BlockCategory;
import com.oalgocraft.mind.companion.ai.CompanionWorldQuery.BuildPad;
import com.oalgocraft.mind.companion.ai.CompanionWorldQuery.GroupedIngredient;
import com.oalgocraft.mind.companion.ai.CompanionWorldQuery.IngredientSlot;
import com.oalgocraft.mind.companion.ai.CompanionWorldQuery.OutputItem;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for the Azy v5 long-horizon overhaul:
 * <ul>
 *   <li>{@link CompanionTaskQueue}: {@code done}/{@code target}, {@code lastCompleted}/{@code lastFailed},
 *       1-tick + multi-tick SSE events ({@code companion.task_progress}, {@code companion.task_complete},
 *       {@code companion.task_failed}), and {@code companion.task_status} JSON schema.</li>
 *   <li>{@link CompanionPathNavigator}: multi-tier stuck recovery across cycles, target-change reset,
 *       long-distance stepped/flanking waypoints, and cross-dimension teleport triggers.</li>
 *   <li>{@link OalgoCompanionEntity#shouldTriggerHazardRescue}: anti-drown, lava, and void rescue.</li>
 *   <li>{@link CompanionActionExecutor} &amp; {@link CompanionInventory}: modded log/ore classification
 *       ({@code latexcraft:latex_tree_log}, {@code latexcraft:crimson_resin_log}, {@code *_stem}),
 *       bilingual queries, and modded block tool hints.</li>
 *   <li>{@link CompanionCraftingHelper}: recursive multi-step vanilla + modded log crafting chains,
 *       dynamic tag/alternative expansion, doors/beds/tools/torches/chests/furnaces, and cycle safety.</li>
 *   <li>{@link CompanionWorldQuery}: dry flat build-pad detection (5x5 / 7x7), block categorization,
 *       and grouped recipe lookup matching (output/input/both).</li>
 *   <li>{@link CompanionRpcHandler} &amp; {@link CommandRegistry}: 65-method parity, read-only &amp;
 *       OP-only permission gates for {@code companion.task_status}, {@code companion.scan_area},
 *       and {@code companion.lookup_recipe}.</li>
 * </ul>
 */
class CompanionLongHorizonOverhaulTest {

    @AfterEach
    void tearDown() {
        CompanionTaskQueue.setCustomEventPublisher(null);
        CompanionTaskQueue.clearAll();
    }

    // -------------------------------------------------------------------------
    // 1. CompanionTaskQueue: task_status schema + progress/complete/failed SSE
    // -------------------------------------------------------------------------

    @Test
    void taskQueueEmitsProgressCompleteFailedSseIncludingOneTickTasksAndTaskStatusJson() {
        UUID cid = UUID.randomUUID();
        CompanionTaskQueue queue = new CompanionTaskQueue(cid, 8);
        List<String> topics = new ArrayList<>();
        List<JsonObject> payloads = new ArrayList<>();
        CompanionTaskQueue.setCustomEventPublisher((topic, payload) -> {
            topics.add(topic);
            payloads.add(payload);
        });

        // Multi-step sustained task (12 logs) with done/target counts.
        AtomicInteger done = new AtomicInteger(0);
        String chopId = queue.enqueue("chop", 20, now -> {
            int cur = done.incrementAndGet();
            if (cur < 4) {
                return StepOutcome.running(cur / 4.0, cur, 4, "Chopping wood (" + cur + "/4)");
            }
            JsonObject res = new JsonObject();
            res.addProperty("chopped", 4);
            return StepOutcome.completed(res, 4, 4, "Chopped 4");
        });

        // Tick 1 -> started + progress (1/4)
        queue.tickBudget(10, 1_000L);
        queue.dispatchDrainedEventsForTest("Azy", "owner-1", 1_000L);
        Assertions.assertTrue(topics.contains("companion.task"));
        Assertions.assertTrue(topics.contains("companion.task_progress"));
        JsonObject statusRunning = queue.taskStatusJson(
                "Azy", "minecraft:overworld", "IDLE", "Chopping wood (1/4)", "chop 1/4", 8, 1_500L);
        Assertions.assertTrue(statusRunning.get("ok").getAsBoolean());
        Assertions.assertFalse(statusRunning.get("idle").getAsBoolean());
        Assertions.assertTrue(statusRunning.get("hasActiveTask").getAsBoolean());
        JsonObject curObj = statusRunning.getAsJsonObject("current");
        Assertions.assertEquals(chopId, curObj.get("id").getAsString());
        Assertions.assertEquals(1, curObj.get("done").getAsInt());
        Assertions.assertEquals(4, curObj.get("target").getAsInt());
        Assertions.assertEquals("Chopping wood (1/4)", curObj.get("statusText").getAsString());
        Assertions.assertEquals(500L, curObj.get("elapsedMs").getAsLong());
        Assertions.assertTrue(statusRunning.get("lastCompleted").isJsonNull());
        Assertions.assertTrue(statusRunning.get("lastFailed").isJsonNull());

        // Complete steps 2, 3, 4.
        topics.clear();
        queue.tickBudget(10, 2_000L);
        queue.tickBudget(10, 3_000L);
        queue.tickBudget(10, 4_000L);
        queue.dispatchDrainedEventsForTest("Azy", "owner-1", 4_000L);
        Assertions.assertTrue(topics.contains("companion.task_complete"),
                "Expected companion.task_complete SSE event on task completion");
        Assertions.assertNotNull(queue.lastCompletedTask());
        Assertions.assertEquals(4, queue.lastCompletedTask().done());
        Assertions.assertEquals(4, queue.lastCompletedTask().target());
        Assertions.assertEquals(Status.COMPLETED, queue.lastCompletedTask().status());

        // 1-tick instant failure MUST still emit companion.task_failed!
        topics.clear();
        payloads.clear();
        queue.enqueue("mine", 20, now -> StepOutcome.failed("No iron ore found", 0, 8, "No blocks found"));
        queue.tickBudget(10, 5_000L);
        queue.dispatchDrainedEventsForTest("Azy", "owner-1", 5_000L);
        Assertions.assertTrue(topics.contains("companion.task_failed"),
                "1-tick instant failure must emit companion.task_failed SSE event");
        JsonObject failPayload = payloads.get(topics.indexOf("companion.task_failed"));
        Assertions.assertEquals("No iron ore found", failPayload.get("error").getAsString());
        Assertions.assertEquals("No iron ore found", failPayload.get("reason").getAsString());
        Assertions.assertEquals(0, failPayload.get("done").getAsInt());
        Assertions.assertEquals(8, failPayload.get("target").getAsInt());

        JsonObject finalStatus = queue.taskStatusJson(
                "Azy", "minecraft:overworld", "IDLE", "Idle", "", 8, 5_500L);
        Assertions.assertTrue(finalStatus.get("idle").getAsBoolean());
        Assertions.assertFalse(finalStatus.get("hasActiveTask").getAsBoolean());
        Assertions.assertTrue(finalStatus.get("current").isJsonNull());
        Assertions.assertEquals("chop", finalStatus.getAsJsonObject("lastCompleted").get("type").getAsString());
        Assertions.assertEquals("mine", finalStatus.getAsJsonObject("lastFailed").get("type").getAsString());
        Assertions.assertEquals("No iron ore found", finalStatus.getAsJsonObject("lastFailed").get("reason").getAsString());
        Assertions.assertEquals(2, finalStatus.getAsJsonArray("history").size());
    }

    // -------------------------------------------------------------------------
    // 2. CompanionPathNavigator: stuck recovery tiers, waypoints, cross-dim
    // -------------------------------------------------------------------------

    @Test
    void pathNavigatorMultiTierStuckRecoverySteppedWaypointsAndCrossDimFollow() {
        // Multi-tier recovery escalates cleanly through 3 cycles before GIVE_UP.
        Assertions.assertEquals(RecoveryAction.NONE, CompanionPathNavigator.evaluateStuckRecovery(5, 0));
        Assertions.assertEquals(RecoveryAction.JUMP_AND_CLEAR_FOLIAGE,
                CompanionPathNavigator.evaluateStuckRecovery(CompanionPathNavigator.STUCK_TIER1_TICKS, 0));
        Assertions.assertEquals(RecoveryAction.STRAFE_AND_REPATH,
                CompanionPathNavigator.evaluateStuckRecovery(CompanionPathNavigator.STUCK_TIER2_TICKS, 0));
        Assertions.assertEquals(RecoveryAction.FLANK_WAYPOINT,
                CompanionPathNavigator.evaluateStuckRecovery(CompanionPathNavigator.STUCK_TIER3_TICKS, 0));
        Assertions.assertEquals(RecoveryAction.NEXT_CYCLE_FLANK,
                CompanionPathNavigator.evaluateStuckRecovery(CompanionPathNavigator.STUCK_CYCLE_LIMIT_TICKS, 0));
        Assertions.assertEquals(RecoveryAction.NEXT_CYCLE_FLANK,
                CompanionPathNavigator.evaluateStuckRecovery(CompanionPathNavigator.STUCK_CYCLE_LIMIT_TICKS, 1));
        Assertions.assertEquals(RecoveryAction.GIVE_UP,
                CompanionPathNavigator.evaluateStuckRecovery(
                        CompanionPathNavigator.STUCK_CYCLE_LIMIT_TICKS,
                        CompanionPathNavigator.MAX_RECOVERY_CYCLES - 1));

        // Target change detector resets stale stuck state when moving to a new block.
        Assertions.assertFalse(CompanionPathNavigator.isTargetChanged(10, 64, 10, 10.5, 64, 10.5, 1.5));
        Assertions.assertTrue(CompanionPathNavigator.isTargetChanged(10, 64, 10, 13, 64, 10, 1.5));

        // Long-distance stepped waypoint (40 blocks away -> steps 11 blocks forward, or rotated by 45 deg).
        double[] straight = CompanionPathNavigator.computeSteppedWaypoint(0, 64, 0, 40, 68, 0, 11.0, 0.0);
        Assertions.assertEquals(11.0, straight[0], 1e-4);
        Assertions.assertEquals(65.1, straight[1], 1e-4);
        Assertions.assertEquals(0.0, straight[2], 1e-4);

        double[] flanked = CompanionPathNavigator.computeSteppedWaypoint(0, 64, 0, 40, 64, 0, 10.0, 90.0);
        Assertions.assertEquals(0.0, flanked[0], 1e-4);
        Assertions.assertEquals(10.0, flanked[2], 1e-4);

        // Cross-dimension owner follow ALWAYS triggers teleport even at distance 0.
        Assertions.assertTrue(CompanionPathNavigator.shouldTeleportFollow(0.0, 48.0, false));
        Assertions.assertFalse(CompanionPathNavigator.shouldTeleportFollow(12.0, 48.0, true));
        Assertions.assertTrue(CompanionPathNavigator.shouldTeleportFollow(60.0, 48.0, true));
    }

    // -------------------------------------------------------------------------
    // 3. OalgoCompanionEntity: anti-drown, lava, and void rescue predicate
    // -------------------------------------------------------------------------

    @Test
    void hazardRescuePredicateTriggersOnLavaLowAirAndVoid() {
        Assertions.assertTrue(OalgoCompanionEntity.shouldTriggerHazardRescue(true, false, 300, 64.0, -64));
        Assertions.assertTrue(OalgoCompanionEntity.shouldTriggerHazardRescue(false, true, 50, 64.0, -64));
        Assertions.assertTrue(OalgoCompanionEntity.shouldTriggerHazardRescue(false, false, 300, -63.0, -64));
        Assertions.assertFalse(OalgoCompanionEntity.shouldTriggerHazardRescue(false, true, 240, 64.0, -64));
        Assertions.assertFalse(OalgoCompanionEntity.shouldTriggerHazardRescue(false, false, 40, 64.0, -64));
    }

    // -------------------------------------------------------------------------
    // 4. Modded logs, ores, bilingual queries & tool hints
    // -------------------------------------------------------------------------

    @Test
    void moddedLogsOresBilingualQueriesAndToolHintsWorkCleanly() {
        // Modded logs (including LatexCraft & Nether stems) detected without requiring #minecraft:logs.
        Assertions.assertTrue(CompanionActionExecutor.isModdedLogId("latexcraft:latex_tree_log"));
        Assertions.assertTrue(CompanionActionExecutor.isModdedLogId("latexcraft:crimson_resin_log"));
        Assertions.assertTrue(CompanionActionExecutor.isModdedLogId("minecraft:oak_log"));
        Assertions.assertTrue(CompanionActionExecutor.isModdedLogId("minecraft:warped_stem"));
        Assertions.assertTrue(CompanionActionExecutor.isModdedLogId("twilightforest:twilight_oak_wood"));
        Assertions.assertFalse(CompanionActionExecutor.isModdedLogId("mod:catalog_block"));
        Assertions.assertFalse(CompanionActionExecutor.isModdedLogId("create:analog_lever"));
        Assertions.assertFalse(CompanionActionExecutor.isModdedLogId("latexcraft:latex_planks"));
        Assertions.assertFalse(CompanionActionExecutor.isModdedLogId("latexcraft:latex_leaves"));

        // Modded ores detected without requiring #minecraft:ores.
        Assertions.assertTrue(CompanionActionExecutor.isModdedOreId("mekanism:osmium_ore"));
        Assertions.assertTrue(CompanionActionExecutor.isModdedOreId("xenoflux:deepslate_xenoflux_ore"));
        Assertions.assertTrue(CompanionActionExecutor.isModdedOreId("minecraft:ancient_debris"));
        Assertions.assertFalse(CompanionActionExecutor.isModdedOreId("minecraft:stone"));
        Assertions.assertFalse(CompanionActionExecutor.isModdedOreId("mod:energy_core"));

        // Bilingual + tag matching.
        Assertions.assertTrue(CompanionActionExecutor.matchesBlockQuery(
                "latexcraft:latex_tree_log", false, false, Set.of(), "wood"));
        Assertions.assertTrue(CompanionActionExecutor.matchesBlockQuery(
                "latexcraft:crimson_resin_log", false, false, Set.of(), "legno"));
        Assertions.assertTrue(CompanionActionExecutor.matchesBlockQuery(
                "latexcraft:latex_tree_log", false, false, Set.of(), "#minecraft:logs"));
        Assertions.assertTrue(CompanionActionExecutor.matchesBlockQuery(
                "mekanism:osmium_ore", false, false, Set.of(), "ore"));
        Assertions.assertTrue(CompanionActionExecutor.matchesBlockQuery(
                "minecraft:deepslate", false, false, Set.of(), "pietra"));
        Assertions.assertTrue(CompanionActionExecutor.matchesBlockQuery(
                "create:zinc_ore", false, false, Set.of("c:ores/zinc"), "#c:ores/zinc"));

        // Tool hints for untagged modded blocks.
        Assertions.assertEquals("axe", CompanionInventory.classifyBlockToolHint("latexcraft:latex_tree_log"));
        Assertions.assertEquals("pickaxe", CompanionInventory.classifyBlockToolHint("xenoflux:basalt_machine_casing"));
        Assertions.assertEquals("shovel", CompanionInventory.classifyBlockToolHint("minecraft:gravel"));
        Assertions.assertTrue(CompanionInventory.matchesToolHint("minecraft:iron_axe", "axe"));
        Assertions.assertFalse(CompanionInventory.matchesToolHint("minecraft:iron_pickaxe", "axe"));
        Assertions.assertTrue(CompanionInventory.matchesToolHint("minecraft:diamond_pickaxe", "pickaxe"));
    }

    // -------------------------------------------------------------------------
    // 5. CompanionCraftingHelper: recursive multi-step + modded log chains
    // -------------------------------------------------------------------------

    @Test
    void recursiveCraftingHandlesFullSurvivalChainsAndModdedLogs() {
        List<SimpleRecipe> baseline = CompanionCraftingHelper.defaultBasicRecipes();

        // Raw oak logs -> planks -> sticks -> wooden_pickaxe.
        CraftPlan pickaxe = CompanionCraftingHelper.planMultiStep(
                "wooden_pickaxe", 1, Map.of("minecraft:oak_log", 3), baseline);
        Assertions.assertTrue(pickaxe.feasible(), "Expected feasible pickaxe plan from 3 oak logs");
        Assertions.assertTrue(pickaxe.requiresTable());
        Assertions.assertTrue(pickaxe.steps().size() >= 3);

        // Raw logs -> planks -> door & chest & bed (with wool) & torches (with coal).
        CraftPlan door = CompanionCraftingHelper.planMultiStep(
                "door", 1, Map.of("minecraft:spruce_log", 2), baseline);
        Assertions.assertTrue(door.feasible(), "Expected feasible door plan from 2 spruce logs");
        Assertions.assertEquals("minecraft:oak_door", door.targetItem());

        CraftPlan bed = CompanionCraftingHelper.planMultiStep(
                "bed", 1, Map.of("minecraft:birch_log", 1, "minecraft:red_wool", 3), baseline);
        Assertions.assertTrue(bed.feasible(), "Expected feasible bed plan from 1 birch log + 3 red wool");
        Assertions.assertEquals("minecraft:white_bed", bed.targetItem());

        CraftPlan torches = CompanionCraftingHelper.planMultiStep(
                "torch", 8, Map.of("minecraft:oak_log", 1, "minecraft:charcoal", 2), baseline);
        Assertions.assertTrue(torches.feasible());

        CraftPlan furnace = CompanionCraftingHelper.planMultiStep(
                "furnace", 1, Map.of("minecraft:cobbled_deepslate", 8), baseline);
        Assertions.assertTrue(furnace.feasible());

        // Modded logs (latexcraft:latex_tree_log -> latexcraft:latex_planks -> sticks -> chest / pickaxe)!
        List<SimpleRecipe> moddedCatalog = new ArrayList<>(baseline);
        moddedCatalog.add(0, new SimpleRecipe(
                "latexcraft:latex_planks",
                "latexcraft:latex_planks",
                4,
                Map.of("latexcraft:latex_tree_log", 1),
                false));
        CraftPlan moddedChest = CompanionCraftingHelper.planMultiStep(
                "minecraft:chest",
                1,
                Map.of("latexcraft:latex_tree_log", 2),
                moddedCatalog,
                Map.of("#minecraft:planks", Set.of("latexcraft:latex_planks")));
        Assertions.assertTrue(moddedChest.feasible(),
                "Modded latex_tree_log must chain through latex_planks into minecraft:chest");
        Assertions.assertTrue(moddedChest.steps().stream()
                .anyMatch(s -> s.outputItem().equals("latexcraft:latex_planks")));

        // Missing ingredients reported accurately without crashing.
        CraftPlan impossible = CompanionCraftingHelper.planMultiStep(
                "minecraft:diamond_pickaxe", 1, Map.of("minecraft:oak_log", 2), baseline);
        Assertions.assertFalse(impossible.feasible());
        Assertions.assertEquals(3, impossible.missing().get("minecraft:diamond"));
    }

    // -------------------------------------------------------------------------
    // 6. CompanionWorldQuery: build pad finder, categorizer, recipe grouper
    // -------------------------------------------------------------------------

    @Test
    void worldQueryBuildPadsCategorizerAndRecipeGrouping() {
        // 13x13 grid centered at (0, 64, 0) (origin -6, -6).
        // Put a water pond on the left (gx 0..4) and a dry flat meadow on the right (gx 5..12).
        int n = 13;
        int[][] groundY = new int[n][n];
        boolean[][] drySolid = new boolean[n][n];
        int[][] foliage = new int[n][n];
        boolean[][] headroom = new boolean[n][n];

        for (int gx = 0; gx < n; gx++) {
            for (int gz = 0; gz < n; gz++) {
                groundY[gx][gz] = 64;
                drySolid[gx][gz] = gx >= 5; // gx 0..4 is wet/water!
                headroom[gx][gz] = true;
                foliage[gx][gz] = (gx == 6 && gz == 6) ? 1 : 0;
            }
        }
        List<BuildPad> pads = CompanionWorldQuery.findFlatBuildPads(
                groundY, drySolid, foliage, headroom, -6, -6, 0, 64, 0, List.of(5, 7), 2);
        Assertions.assertFalse(pads.isEmpty(), "Expected both 5x5 and 7x7 dry flat build pads");
        boolean has5 = pads.stream().anyMatch(p -> p.size() == 5 && p.dry() && p.originX() >= -1);
        boolean has7 = pads.stream().anyMatch(p -> p.size() == 7 && p.dry() && p.originX() >= -1);
        Assertions.assertTrue(has5, "Expected 5x5 dry pad on dry half");
        Assertions.assertTrue(has7, "Expected 7x7 dry pad on dry half");
        for (BuildPad pad : pads) {
            Assertions.assertTrue(pad.originX() >= -1, "Pad must NEVER overlap wet gx < 5 (world x < -1)");
            Assertions.assertEquals(64, pad.originY());
            Assertions.assertEquals(1.0, pad.flatnessScore(), 1e-6);
            JsonObject j = pad.toJson();
            Assertions.assertTrue(j.get("dry").getAsBoolean());
            Assertions.assertEquals(64, j.get("originY").getAsInt());
            Assertions.assertEquals(63, j.get("groundY").getAsInt());
            Assertions.assertEquals(pad.originX() + pad.size() / 2, j.get("centerX").getAsInt());
        }

        // Categorizer checks.
        Assertions.assertEquals(BlockCategory.TREE,
                CompanionWorldQuery.categorizeBlockId("latexcraft:crimson_resin_log", false, false, false));
        Assertions.assertEquals(BlockCategory.ORE,
                CompanionWorldQuery.categorizeBlockId("create:zinc_ore", false, false, false));
        Assertions.assertEquals(BlockCategory.CRAFTING_TABLE,
                CompanionWorldQuery.categorizeBlockId("minecraft:crafting_table", false, false, false));
        Assertions.assertEquals(BlockCategory.CHEST,
                CompanionWorldQuery.categorizeBlockId("minecraft:barrel", false, false, true));
        Assertions.assertEquals(BlockCategory.WORKSTATION,
                CompanionWorldQuery.categorizeBlockId("xenoflux:alloy_foundry", false, false, false));

        // Ingredient grouping collapses 8 plank slots into one entry {key:"#minecraft:planks", count:8}.
        List<IngredientSlot> chestSlots = new ArrayList<>();
        for (int i = 0; i < 8; i++) {
            chestSlots.add(new IngredientSlot("#minecraft:planks",
                    List.of("minecraft:oak_planks", "minecraft:spruce_planks")));
        }
        List<GroupedIngredient> grouped = CompanionWorldQuery.groupIngredients(chestSlots);
        Assertions.assertEquals(1, grouped.size());
        Assertions.assertEquals("#minecraft:planks", grouped.get(0).key());
        Assertions.assertEquals(8, grouped.get(0).count());

        // Recipe relevance scoring for output, input, and both modes.
        List<OutputItem> chestOut = List.of(new OutputItem("minecraft:chest", 1));
        Assertions.assertTrue(CompanionWorldQuery.matchesRecipeQuery(
                "minecraft:chest", chestOut, grouped, "chest", "output") >= 90);
        Assertions.assertEquals(0, CompanionWorldQuery.matchesRecipeQuery(
                "minecraft:chest", chestOut, grouped, "oak_planks", "output"));
        Assertions.assertTrue(CompanionWorldQuery.matchesRecipeQuery(
                "minecraft:chest", chestOut, grouped, "oak_planks", "input") >= 75);
        Assertions.assertTrue(CompanionWorldQuery.matchesRecipeQuery(
                "minecraft:chest", chestOut, grouped, "oak_planks", "both") >= 75);
    }

    // -------------------------------------------------------------------------
    // 7. New RPC registration, read-only & OP-only gates, CommandRegistry parity
    // -------------------------------------------------------------------------

    @Test
    void newRpcsRegisteredReadOnlyOpGatedAndDescribedInCommandRegistry() {
        Assertions.assertEquals(85, CompanionRpcHandler.ALL_METHODS.size());
        List<String> newRpcs = List.of(
                "companion.task_status",
                "companion.scan_area",
                "companion.look_around",
                "companion.lookup_recipe"
        );
        CommandRegistry registry = new CommandRegistry(MindContext.get());
        UUID owner = UUID.randomUUID();

        for (String method : newRpcs) {
            Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains(method),
                    "Missing in ALL_METHODS: " + method);
            Assertions.assertFalse(CompanionRpcHandler.isMutating(method),
                    "Must be classified as read-only: " + method);
            Assertions.assertFalse(CompanionRpcHandler.requiresOp(method),
                    "Should not be OP-only outside global opOnly mode: " + method);
            Assertions.assertTrue(registry.getDescriptor(method).isPresent(),
                    "Missing CommandRegistry descriptor: " + method);

            // Global opOnly=true denies non-OP, allows OP and singleplayer.
            var denied = CompanionRpcHandler.checkPermission(false, false, owner, owner, false, false, true);
            Assertions.assertFalse(denied.allowed());
            Assertions.assertEquals("OP_REQUIRED", denied.code());
            Assertions.assertTrue(CompanionRpcHandler.checkPermission(false, true, owner, owner, false, false, true).allowed());
            Assertions.assertTrue(CompanionRpcHandler.checkPermission(true, false, owner, owner, false, false, true).allowed());
        }
        Assertions.assertTrue(registry.getDescriptor("companion.drop").isPresent(),
                "companion.drop descriptor should also be documented in CommandRegistry");
    }

    @Test
    void teleportToPlayerAndFollowGuardTargetParsingHandlesStringBoolAndAbsence() {
        JsonObject byName = new JsonObject();
        byName.addProperty("toPlayer", "Kaira666");
        CompanionRpcHandler.ToPlayerSpec sName = CompanionRpcHandler.parseToPlayerSpec(byName);
        Assertions.assertTrue(sName.requested());
        Assertions.assertEquals("Kaira666", sName.playerName());

        JsonObject bySnake = new JsonObject();
        bySnake.addProperty("to_player", "Kaira666");
        CompanionRpcHandler.ToPlayerSpec sSnake = CompanionRpcHandler.parseToPlayerSpec(bySnake);
        Assertions.assertTrue(sSnake.requested());
        Assertions.assertEquals("Kaira666", sSnake.playerName());

        JsonObject byBoolTrue = new JsonObject();
        byBoolTrue.addProperty("toPlayer", true);
        CompanionRpcHandler.ToPlayerSpec sTrue = CompanionRpcHandler.parseToPlayerSpec(byBoolTrue);
        Assertions.assertTrue(sTrue.requested());
        Assertions.assertEquals("", sTrue.playerName());

        JsonObject byBoolFalse = new JsonObject();
        byBoolFalse.addProperty("toPlayer", false);
        Assertions.assertFalse(CompanionRpcHandler.parseToPlayerSpec(byBoolFalse).requested());
        Assertions.assertFalse(CompanionRpcHandler.parseToPlayerSpec(new JsonObject()).requested());
        Assertions.assertFalse(CompanionRpcHandler.parseToPlayerSpec(null).requested());

        JsonObject followParams = new JsonObject();
        followParams.addProperty("target", "Kaira666");
        Assertions.assertEquals("Kaira666",
                CompanionRpcHandler.extractExplicitPlayerName(followParams, "target", "player"));
        Assertions.assertNull(
                CompanionRpcHandler.extractExplicitPlayerName(new JsonObject(), "target", "player"));
    }
}
