package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.ai.CompanionActionExecutor;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter;
import com.oalgocraft.mind.companion.ai.CompanionSchematicStudio;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter.Intent;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter.ParsedIntent;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue.Status;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue.StepOutcome;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue.TaskSnapshot;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for {@link CompanionTaskQueue} and bilingual Italian/English
 * {@link CompanionChatRouter#parseIntent(String)}.
 */
class CompanionActionsAndChatTest {

    @AfterEach
    void tearDown() {
        CompanionTaskQueue.clearAll();
        CompanionChatRouter.clearPending();
    }

    // -------------------------------------------------------------------------
    // CompanionTaskQueue
    // -------------------------------------------------------------------------

    @Test
    void taskQueuePriorityAndFifoOrdering() {
        CompanionTaskQueue queue = new CompanionTaskQueue(UUID.randomUUID(), 10);
        List<String> order = new ArrayList<>();

        queue.enqueue("low-1", 1, now -> {
            order.add("low-1");
            return StepOutcome.completed(null, "done");
        });
        queue.enqueue("high-1", 10, now -> {
            order.add("high-1");
            return StepOutcome.completed(null, "done");
        });
        queue.enqueue("mid-1", 5, now -> {
            order.add("mid-1");
            return StepOutcome.completed(null, "done");
        });
        queue.enqueue("high-2", 10, now -> {
            order.add("high-2");
            return StepOutcome.completed(null, "done");
        });
        queue.enqueue("mid-2", 5, now -> {
            order.add("mid-2");
            return StepOutcome.completed(null, "done");
        });

        Assertions.assertEquals(5, queue.pendingCount());
        int executed = queue.tickBudget(50, 1_000L);
        Assertions.assertEquals(5, executed);
        Assertions.assertEquals(List.of("high-1", "high-2", "mid-1", "mid-2", "low-1"), order);
        Assertions.assertFalse(queue.hasActiveTask());
        Assertions.assertEquals(5, queue.history().size());
    }

    @Test
    void taskQueueLifecycleMultiStepFailureExceptionAndStatusJson() {
        UUID cid = UUID.randomUUID();
        CompanionTaskQueue queue = new CompanionTaskQueue(cid, 3);

        // Multi-step running -> completed task.
        AtomicInteger steps = new AtomicInteger();
        JsonObject payload = new JsonObject();
        payload.addProperty("mined", 4);
        String id1 = queue.enqueue("mine", 5, now -> {
            int n = steps.incrementAndGet();
            if (n < 3) {
                return StepOutcome.running(n / 3.0, "Mining " + n);
            }
            return StepOutcome.completed(payload, "Mined 4");
        });

        Assertions.assertEquals(1, queue.tickBudget(20, 100L));
        TaskSnapshot running = queue.currentTask();
        Assertions.assertNotNull(running);
        Assertions.assertEquals(id1, running.id());
        Assertions.assertEquals(Status.RUNNING, running.status());
        Assertions.assertEquals(100L, running.startedAtMs());
        Assertions.assertTrue(running.progress() > 0.3 && running.progress() < 0.4);

        JsonObject statusRunning = queue.statusJson();
        Assertions.assertEquals(cid.toString(), statusRunning.get("companionId").getAsString());
        Assertions.assertFalse(statusRunning.get("paused").getAsBoolean());
        Assertions.assertEquals("mine", statusRunning.getAsJsonObject("current").get("type").getAsString());
        Assertions.assertEquals(0, statusRunning.get("pendingCount").getAsInt());

        // Complete step 2 and 3.
        Assertions.assertEquals(1, queue.tickBudget(20, 150L));
        Assertions.assertEquals(1, queue.tickBudget(20, 200L));
        Assertions.assertNull(queue.currentTask());
        TaskSnapshot doneSnap = queue.history().get(0);
        Assertions.assertEquals(Status.COMPLETED, doneSnap.status());
        Assertions.assertEquals(1.0, doneSnap.progress());
        Assertions.assertEquals(4, doneSnap.resultJson().get("mined").getAsInt());

        // Throwing task transitions cleanly to FAILED.
        queue.enqueue("boom", 5, now -> {
            throw new IllegalStateException("bad block");
        });
        // Explicit failure outcome.
        queue.enqueue("explicit_fail", 4, now -> StepOutcome.failed("no pickaxe", "Failed"));
        queue.enqueue("ok_after", 3, now -> StepOutcome.completed(null, "Recovered"));
        queue.enqueue("overflow_trim", 2, now -> StepOutcome.completed(null, "Trim"));

        queue.tickBudget(50, 300L);
        List<TaskSnapshot> hist = queue.history();
        // maxHistory = 3 -> newest 3 retained (explicit_fail, ok_after, overflow_trim).
        Assertions.assertEquals(3, hist.size());
        Assertions.assertEquals(Status.FAILED, hist.get(0).status());
        Assertions.assertEquals("no pickaxe", hist.get(0).error());
        Assertions.assertEquals(Status.COMPLETED, hist.get(1).status());
        Assertions.assertEquals(Status.COMPLETED, hist.get(2).status());

        JsonObject statusDone = queue.statusJson();
        Assertions.assertTrue(statusDone.get("current").isJsonNull());
        JsonArray histArr = statusDone.getAsJsonArray("history");
        Assertions.assertEquals(3, histArr.size());
    }

    @Test
    void taskQueueCancelReplacePauseResumeAndTickBudgetCap() {
        CompanionTaskQueue queue = new CompanionTaskQueue(UUID.randomUUID(), 10);
        AtomicBoolean cancelled1 = new AtomicBoolean();
        AtomicBoolean cancelled2 = new AtomicBoolean();

        queue.enqueue("long", 5, new CompanionTaskQueue.TaskExecutor() {
            @Override
            public StepOutcome step(long nowMs) {
                return StepOutcome.running(0.5, "Working");
            }

            @Override
            public void onCancel() {
                cancelled1.set(true);
            }
        });
        queue.enqueue("queued", 4, new CompanionTaskQueue.TaskExecutor() {
            @Override
            public StepOutcome step(long nowMs) {
                return StepOutcome.completed(null, "Queued");
            }

            @Override
            public void onCancel() {
                cancelled2.set(true);
            }
        });

        // Start "long".
        queue.tickBudget(10, 1_000L);
        Assertions.assertEquals("long", queue.currentTask().type());

        // cancelCurrent cancels only active task, leaves pending intact.
        Assertions.assertTrue(queue.cancelCurrent());
        Assertions.assertTrue(cancelled1.get());
        Assertions.assertFalse(cancelled2.get());
        Assertions.assertNull(queue.currentTask());
        Assertions.assertEquals(1, queue.pendingCount());

        // replace cancels pending and starts new task.
        String replacedId = queue.replace("follow", 9, now -> StepOutcome.running(0.1, "Following"));
        Assertions.assertTrue(cancelled2.get());
        Assertions.assertEquals(1, queue.pendingCount());

        // Pause prevents execution; resume re-enables.
        queue.pause();
        Assertions.assertTrue(queue.isPaused());
        Assertions.assertEquals(0, queue.tickBudget(20, 1_100L));
        queue.resume();
        Assertions.assertFalse(queue.isPaused());
        Assertions.assertEquals(1, queue.tickBudget(20, 1_200L));
        Assertions.assertEquals(replacedId, queue.currentTask().id());

        // cancelAll clears active and pending.
        queue.enqueue("extra", 1, now -> StepOutcome.completed(null, "ok"));
        int cancelledCount = queue.cancelAll();
        Assertions.assertEquals(2, cancelledCount);
        Assertions.assertFalse(queue.hasActiveTask());
        Assertions.assertEquals(0, queue.pendingCount());

        // Tick budget cap: budgetMs=0 stops after 1 executed step (never starves server tick).
        for (int i = 0; i < 6; i++) {
            queue.enqueue("quick-" + i, 5, now -> StepOutcome.completed(null, "ok"));
        }
        int capSteps = queue.tickBudget(0, 2_000L);
        Assertions.assertEquals(1, capSteps);
        Assertions.assertEquals(5, queue.pendingCount());

        // Even with huge budget, single tick caps at maxStepsPerTick (8).
        for (int i = 0; i < 12; i++) {
            queue.enqueue("burst-" + i, 5, now -> StepOutcome.completed(null, "ok"));
        }
        int burstSteps = queue.tickBudget(100, 2_100L);
        Assertions.assertEquals(8, burstSteps);
    }

    // -------------------------------------------------------------------------
    // CompanionChatRouter.parseIntent (bilingual IT + EN)
    // -------------------------------------------------------------------------

    @Test
    void chatRouterParsesItalianAndEnglishIntentsAndMentions() {
        // Mentions & stripping.
        Assertions.assertEquals("kaira", CompanionChatRouter.extractMention("@kaira seguimi"));
        Assertions.assertEquals("seguimi", CompanionChatRouter.stripMentions("@kaira   seguimi"));
        Assertions.assertEquals("", CompanionChatRouter.extractMention("hello world"));

        // Follow / STAY / COME.
        assertIntent("@kaira seguimi", Intent.FOLLOW, "kaira", "it");
        assertIntent("follow me please", Intent.FOLLOW, "", "en");
        assertIntent("@antigravity fermati qui", Intent.STAY, "antigravity", "it");
        assertIntent("stay right there", Intent.STAY, "", "en");
        assertIntent("vieni qui", Intent.COME, "", "it");
        assertIntent("come here", Intent.COME, "", "en");

        // Mine / Chop (with counts & targets).
        ParsedIntent mineIt = CompanionChatRouter.parseIntent("@scout scava 16 ferro");
        Assertions.assertEquals(Intent.MINE, mineIt.intent());
        Assertions.assertEquals("scout", mineIt.mention());
        Assertions.assertEquals("it", mineIt.language());
        Assertions.assertEquals(16, mineIt.count());
        Assertions.assertTrue(mineIt.target().contains("iron") || mineIt.target().contains("ferro"));

        ParsedIntent mineEn = CompanionChatRouter.parseIntent("mine 12 diamond ore");
        Assertions.assertEquals(Intent.MINE, mineEn.intent());
        Assertions.assertEquals("en", mineEn.language());
        Assertions.assertEquals(12, mineEn.count());

        ParsedIntent chopIt = CompanionChatRouter.parseIntent("taglia legna 20");
        Assertions.assertEquals(Intent.CHOP, chopIt.intent());
        Assertions.assertEquals("it", chopIt.language());
        Assertions.assertEquals(20, chopIt.count());

        ParsedIntent chopEn = CompanionChatRouter.parseIntent("chop 10 logs");
        Assertions.assertEquals(Intent.CHOP, chopEn.intent());
        Assertions.assertEquals("en", chopEn.language());
        Assertions.assertEquals(10, chopEn.count());

        // Guard / Attack / Craft / Give.
        assertIntent("difendimi", Intent.GUARD, "", "it");
        assertIntent("guard me", Intent.GUARD, "", "en");
        assertIntent("attacca zombie", Intent.ATTACK, "", "it");
        assertIntent("attack skeleton", Intent.ATTACK, "", "en");
        assertIntent("crafta 8 torce", Intent.CRAFT, "", "it");
        assertIntent("craft 4 torches", Intent.CRAFT, "", "en");
        assertIntent("dammi 5 pane", Intent.GIVE, "", "it");
        assertIntent("give me 3 bread", Intent.GIVE, "", "en");

        // Debug / Inspect / Test / Audit / Lag.
        assertIntent("ispeziona questo blocco", Intent.INSPECT, "", "it");
        assertIntent("inspect furnace", Intent.INSPECT, "", "en");
        assertIntent("testa mekanism:pipe", Intent.TEST, "", "it");
        assertIntent("smoke test pipe", Intent.TEST, "", "en");
        assertIntent("audit lag area", Intent.AUDIT, "", "en");
        assertIntent("controlla prestazioni tps", Intent.AUDIT, "", "it");
        assertIntent("check tps", Intent.AUDIT, "", "en");
        assertIntent("controlla chest", Intent.INSPECT, "", "en");

        // Status / Inventory / Stop / Mute / Unmute / Unknown.
        assertIntent("come stai", Intent.STATUS, "", "it");
        assertIntent("stato", Intent.STATUS, "", "it");
        assertIntent("status", Intent.STATUS, "", "en");
        assertIntent("inventario", Intent.INVENTORY, "", "it");
        assertIntent("inv", Intent.INVENTORY, "", "en");
        assertIntent("basta!", Intent.STOP, "", "it");
        assertIntent("stop", Intent.STOP, "", "en");
        assertIntent("zitto", Intent.MUTE, "", "it");
        assertIntent("mute", Intent.MUTE, "", "en");
        assertIntent("parla", Intent.UNMUTE, "", "it");
        assertIntent("unmute", Intent.UNMUTE, "", "en");

        // Empty / null / unknown.
        Assertions.assertEquals(Intent.UNKNOWN, CompanionChatRouter.parseIntent(null).intent());
        Assertions.assertEquals(Intent.UNKNOWN, CompanionChatRouter.parseIntent("   ").intent());
        Assertions.assertEquals(Intent.UNKNOWN, CompanionChatRouter.parseIntent("xyzzy gibberish").intent());

        // JSON serialization of ParsedIntent.
        JsonObject json = mineIt.toJson();
        Assertions.assertEquals("MINE", json.get("intent").getAsString());
        Assertions.assertEquals("scout", json.get("mention").getAsString());
        Assertions.assertEquals(16, json.get("count").getAsInt());
        Assertions.assertEquals("it", json.get("language").getAsString());
    }

    @Test
    void moddedLogIdRejectsMushroomsAndAcceptsWoodLogs() {
        Assertions.assertFalse(CompanionActionExecutor.isModdedLogId("latexcraft:giant_rose_mushroom_stem"));
        Assertions.assertFalse(CompanionActionExecutor.isModdedLogId("minecraft:mushroom_stem"));
        Assertions.assertFalse(CompanionActionExecutor.isModdedLogId("biomesoplenty:glowshroom_fungus"));
        Assertions.assertTrue(CompanionActionExecutor.isModdedLogId("latexcraft:crimson_resin_log"));
        Assertions.assertTrue(CompanionActionExecutor.isModdedLogId("minecraft:crimson_stem"));
        Assertions.assertTrue(CompanionActionExecutor.isModdedLogId("minecraft:oak_log"));
    }

    @Test
    void interchangeableSchematicMaterialsClassifyAndMatchCrossMod() {
        Assertions.assertEquals("planks", CompanionSchematicStudio.classifyMaterialFamily("latexcraft:crimson_resin_planks"));
        Assertions.assertEquals("stone_solid", CompanionSchematicStudio.classifyMaterialFamily("latexcraft:vulcanized_basalt"));
        Assertions.assertEquals("stairs", CompanionSchematicStudio.classifyMaterialFamily("minecraft:deepslate_brick_stairs"));
        Assertions.assertNull(CompanionSchematicStudio.classifyMaterialFamily("latexcraft:giant_rose_mushroom_stem"));

        Assertions.assertTrue(CompanionSchematicStudio.areMaterialsInterchangeable(
                "minecraft:spruce_planks", "latexcraft:crimson_resin_planks", false));
        Assertions.assertTrue(CompanionSchematicStudio.areMaterialsInterchangeable(
                "minecraft:cobblestone", "latexcraft:vulcanized_basalt", false));
        Assertions.assertTrue(CompanionSchematicStudio.areMaterialsInterchangeable(
                "minecraft:deepslate_brick_stairs", "latexcraft:crimson_resin_planks", true));
        Assertions.assertFalse(CompanionSchematicStudio.areMaterialsInterchangeable(
                "minecraft:deepslate_brick_stairs", "latexcraft:crimson_resin_planks", false));
        Assertions.assertFalse(CompanionSchematicStudio.areMaterialsInterchangeable(
                "minecraft:oak_door", "latexcraft:crimson_resin_planks", true));
    }

    private static void assertIntent(String input, Intent expected, String expectedMention, String expectedLang) {
        ParsedIntent parsed = CompanionChatRouter.parseIntent(input);
        Assertions.assertEquals(expected, parsed.intent(), "Wrong intent for: " + input);
        Assertions.assertEquals(expectedMention, parsed.mention(), "Wrong mention for: " + input);
        Assertions.assertEquals(expectedLang, parsed.language(), "Wrong language for: " + input);
    }
}
