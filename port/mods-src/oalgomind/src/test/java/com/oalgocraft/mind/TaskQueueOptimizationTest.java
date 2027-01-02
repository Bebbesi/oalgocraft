package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.companion.ai.CompanionActionExecutor;
import com.oalgocraft.mind.companion.ai.CompanionAvatarBrainExecutor;
import com.oalgocraft.mind.companion.ai.CompanionGoals;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue.Status;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue.StepOutcome;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue.TaskExecutor;
import com.oalgocraft.mind.core.TaskManager;
import com.sun.management.ThreadMXBean;
import java.io.InputStream;
import java.lang.management.ManagementFactory;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.client.Minecraft;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 verification suite for Wave 13 Track 6 task queue &amp; scheduler optimizations:
 * O(1) priority bucket scheduling + overflow parity, instant preemption &amp; cancellation with
 * exact-once {@code onCancel()} teardown, zero-allocation idle &amp; steady-state ticking in
 * {@link CompanionTaskQueue} and {@link TaskManager}, and server-safety bytecode isolation.
 */
class TaskQueueOptimizationTest {

    @BeforeEach
    void setUp() {
        MindContext.get().resetForTests();
        CompanionTaskQueue.setCustomEventPublisher(null);
        CompanionTaskQueue.clearAll();
    }

    @AfterEach
    void tearDown() {
        CompanionTaskQueue.setCustomEventPublisher(null);
        CompanionTaskQueue.clearAll();
        MindContext.get().resetForTests();
    }

    // -------------------------------------------------------------------------
    // 1. CompanionTaskQueue: O(1) Priority Buckets + Overflow + Capacity Eviction
    // -------------------------------------------------------------------------

    @Test
    void hybridPriorityBucketsOrderFastAndOverflowPrioritiesWithStrictFifoAndJsonParity() {
        CompanionTaskQueue queue = new CompanionTaskQueue(UUID.randomUUID(), 32);
        List<String> executed = new ArrayList<>();

        // Mix negative overflow, fast buckets [0..63] including edges 0 and 63, and high overflow (>63).
        int[] priorities = {0, -5, 63, 20, 100, Integer.MIN_VALUE, 20, 64, Integer.MAX_VALUE, -5, 0, 63, 100};
        String[] labels = {
                "p0-a", "pNeg5-a", "p63-a", "p20-a", "p100-a", "pMin", "p20-b",
                "p64", "pMax", "pNeg5-b", "p0-b", "p63-b", "p100-b"
        };
        for (int i = 0; i < priorities.length; i++) {
            String label = labels[i];
            queue.enqueue(label, priorities[i], now -> {
                executed.add(label);
                return StepOutcome.completed(null, "ok");
            });
        }

        List<String> expectedOrder = List.of(
                "pMax", "p100-a", "p100-b", "p64",
                "p63-a", "p63-b", "p20-a", "p20-b", "p0-a", "p0-b",
                "pNeg5-a", "pNeg5-b", "pMin"
        );

        // statusJson & taskStatusJson pending lists must reflect exact scheduling order without copying/sorting.
        JsonObject status = queue.statusJson(32, 1_000L);
        JsonArray pendingArr = status.getAsJsonArray("pending");
        Assertions.assertEquals(expectedOrder.size(), pendingArr.size());
        for (int i = 0; i < expectedOrder.size(); i++) {
            Assertions.assertEquals(expectedOrder.get(i), pendingArr.get(i).getAsJsonObject().get("type").getAsString());
        }

        JsonObject taskStatus = queue.taskStatusJson("Azy", "minecraft:overworld", "IDLE", "Idle", "", 32, 1_000L);
        JsonArray queuedArr = taskStatus.getAsJsonArray("queued");
        Assertions.assertEquals(expectedOrder.size(), queuedArr.size());
        for (int i = 0; i < expectedOrder.size(); i++) {
            Assertions.assertEquals(expectedOrder.get(i), queuedArr.get(i).getAsJsonObject().get("type").getAsString());
        }

        // Drain all across ticks (maxStepsPerTick = 8, so 2 ticks drain 13 tasks).
        int steps1 = queue.tickBudget(50, 2_000L);
        int steps2 = queue.tickBudget(50, 2_100L);
        Assertions.assertEquals(13, steps1 + steps2);
        Assertions.assertEquals(expectedOrder, executed);
        Assertions.assertFalse(queue.hasActiveTask());
        Assertions.assertEquals(0, queue.pendingCount());
    }

    @Test
    void capacityEvictionDropsLowestPriorityNewestAndInvokesOnCancel() {
        CompanionTaskQueue queue = new CompanionTaskQueue(UUID.randomUUID(), 16);
        AtomicInteger evictedCancels = new AtomicInteger();
        List<String> cancelledNames = new ArrayList<>();

        // Fill all 64 slots: two lowest-priority tasks (p=1: "low-first" then "low-newest") + 62 higher priority.
        queue.enqueue("low-first", 1, new TaskExecutor() {
            @Override
            public StepOutcome step(long nowMs) {
                return StepOutcome.completed(null, "ok");
            }

            @Override
            public void onCancel() {
                evictedCancels.incrementAndGet();
                cancelledNames.add("low-first");
            }
        });
        queue.enqueue("low-newest", 1, new TaskExecutor() {
            @Override
            public StepOutcome step(long nowMs) {
                return StepOutcome.completed(null, "ok");
            }

            @Override
            public void onCancel() {
                evictedCancels.incrementAndGet();
                cancelledNames.add("low-newest");
            }
        });
        for (int i = 0; i < 62; i++) {
            queue.enqueue("hi-" + i, 20, now -> StepOutcome.completed(null, "ok"));
        }
        Assertions.assertEquals(64, queue.pendingCount());

        // Enqueue 65th task -> must evict "low-newest" (lowest priority, highest sequence) and call onCancel().
        queue.enqueue("urgent", 50, now -> StepOutcome.completed(null, "ok"));
        Assertions.assertEquals(64, queue.pendingCount());
        Assertions.assertEquals(1, evictedCancels.get());
        Assertions.assertEquals(List.of("low-newest"), cancelledNames);

        // Enqueue 66th task -> must evict "low-first" next.
        queue.enqueue("urgent-2", 50, now -> StepOutcome.completed(null, "ok"));
        Assertions.assertEquals(64, queue.pendingCount());
        Assertions.assertEquals(2, evictedCancels.get());
        Assertions.assertEquals(List.of("low-newest", "low-first"), cancelledNames);
    }

    // -------------------------------------------------------------------------
    // 2. CompanionTaskQueue: Crisp Preemption, CancelById, CancelByType, Concurrency
    // -------------------------------------------------------------------------

    @Test
    void preemptPreemptIfHigherCancelTaskAndCancelByTypeTeardownCleanly() {
        CompanionTaskQueue queue = new CompanionTaskQueue(UUID.randomUUID(), 16);
        AtomicInteger mineCancels = new AtomicInteger();
        AtomicInteger chopCancels = new AtomicInteger();
        AtomicInteger midCancels = new AtomicInteger();
        List<String> executed = new ArrayList<>();

        queue.enqueue("mine", 20, new TaskExecutor() {
            @Override
            public StepOutcome step(long nowMs) {
                executed.add("mine-step");
                return StepOutcome.running(0.2, "Mining");
            }

            @Override
            public void onCancel() {
                mineCancels.incrementAndGet();
            }
        });
        String chopId = queue.enqueue("chop", 15, new TaskExecutor() {
            @Override
            public StepOutcome step(long nowMs) {
                executed.add("chop-step");
                return StepOutcome.completed(null, "done");
            }

            @Override
            public void onCancel() {
                chopCancels.incrementAndGet();
            }
        });
        String midId = queue.enqueue("goto", 10, new TaskExecutor() {
            @Override
            public StepOutcome step(long nowMs) {
                executed.add("goto-step");
                return StepOutcome.completed(null, "done");
            }

            @Override
            public void onCancel() {
                midCancels.incrementAndGet();
            }
        });

        // Start "mine" (priority 20).
        queue.tickBudget(10, 1_000L);
        Assertions.assertEquals("mine", queue.currentTaskType());

        // preemptIfHigherPriority with equal priority (20) does NOT disturb running "mine".
        queue.preemptIfHigherPriority("equal-task", 20, now -> {
            executed.add("equal-step");
            return StepOutcome.completed(null, "ok");
        });
        Assertions.assertEquals(0, mineCancels.get());
        Assertions.assertEquals("mine", queue.currentTaskType());

        // preemptIfHigherPriority with higher priority (30) IMMEDIATELY cancels "mine" & keeps pending intact.
        queue.preemptIfHigherPriority("attack", 30, now -> {
            executed.add("attack-step");
            return StepOutcome.completed(null, "defeated");
        });
        Assertions.assertEquals(1, mineCancels.get());
        Assertions.assertNull(queue.currentTaskType());
        Assertions.assertEquals("attack", queue.currentOrNextTaskType());
        Assertions.assertEquals(4, queue.pendingCount());

        // cancelTask unlinks a specific pending task in O(1) and calls onCancel() once.
        Assertions.assertTrue(queue.cancelTask(midId));
        Assertions.assertFalse(queue.cancelTask(midId));
        Assertions.assertEquals(1, midCancels.get());
        Assertions.assertEquals(3, queue.pendingCount());

        // cancelByType cancels pending "chop" while leaving "attack" and "equal-task".
        Assertions.assertEquals(1, queue.cancelByType("chop"));
        Assertions.assertEquals(1, chopCancels.get());
        Assertions.assertEquals(2, queue.pendingCount());

        // Remaining tasks execute in exact priority order: attack (30) -> equal-task (20).
        queue.tickBudget(50, 1_100L);
        Assertions.assertEquals(List.of("mine-step", "attack-step", "equal-step"), executed);
        Assertions.assertFalse(queue.hasActiveTask());
        Assertions.assertFalse(queue.cancelTask(chopId));
    }

    @Test
    void reentrantReplaceInsideStepContinuesImmediatelyAndCancelsOldExactlyOnce() {
        CompanionTaskQueue queue = new CompanionTaskQueue(UUID.randomUUID(), 8);
        AtomicInteger oldCancels = new AtomicInteger();
        AtomicBoolean newRan = new AtomicBoolean();

        queue.enqueue("self-replace", 10, new TaskExecutor() {
            @Override
            public StepOutcome step(long nowMs) {
                queue.replace("replacement", 25, t -> {
                    newRan.set(true);
                    return StepOutcome.completed(null, "swapped");
                });
                return StepOutcome.running(0.5, "stale");
            }

            @Override
            public void onCancel() {
                oldCancels.incrementAndGet();
            }
        });

        int steps = queue.tickBudget(50, 5_000L);
        Assertions.assertEquals(2, steps, "Replacement should run immediately within the same tick budget");
        Assertions.assertTrue(newRan.get());
        Assertions.assertEquals(1, oldCancels.get());
        Assertions.assertEquals("replacement", queue.lastCompletedTask().type());
    }

    @Test
    void concurrentEnqueueCancelPreemptAndTickMaintainsExactOnceOnCancelInvariant() throws Exception {
        CompanionTaskQueue queue = new CompanionTaskQueue(UUID.randomUUID(), 16);
        int totalTasks = 200;
        AtomicInteger[] cancelCounts = new AtomicInteger[totalTasks];
        for (int i = 0; i < totalTasks; i++) {
            cancelCounts[i] = new AtomicInteger();
        }
        List<Throwable> errors = new CopyOnWriteArrayList<>();
        ExecutorService pool = Executors.newFixedThreadPool(4);
        CountDownLatch start = new CountDownLatch(1);
        CountDownLatch done = new CountDownLatch(4);

        // Producer thread
        pool.submit(() -> {
            try {
                start.await(5, TimeUnit.SECONDS);
                for (int i = 0; i < totalTasks; i++) {
                    int idx = i;
                    int prio = (i % 70) - 3; // hits negative, fast [0..63], and >63 overflow
                    TaskExecutor exec = new TaskExecutor() {
                        @Override
                        public StepOutcome step(long nowMs) {
                            return StepOutcome.running(0.1, "work");
                        }

                        @Override
                        public void onCancel() {
                            cancelCounts[idx].incrementAndGet();
                        }
                    };
                    if (i % 15 == 0) {
                        queue.preempt("t-" + i, prio, exec);
                    } else {
                        queue.enqueue("t-" + i, prio, exec);
                    }
                }
            } catch (Throwable t) {
                errors.add(t);
            } finally {
                done.countDown();
            }
        });

        // Ticker thread
        pool.submit(() -> {
            try {
                start.await(5, TimeUnit.SECONDS);
                for (int t = 0; t < 200; t++) {
                    queue.tickBudget(1, 1_000L + t * 50L);
                }
            } catch (Throwable t) {
                errors.add(t);
            } finally {
                done.countDown();
            }
        });

        // Canceller thread
        pool.submit(() -> {
            try {
                start.await(5, TimeUnit.SECONDS);
                for (int i = 0; i < 80; i++) {
                    if (i % 5 == 0) {
                        queue.cancelAll();
                    } else {
                        queue.cancelCurrent();
                    }
                }
            } catch (Throwable t) {
                errors.add(t);
            } finally {
                done.countDown();
            }
        });

        // Reader thread
        pool.submit(() -> {
            try {
                start.await(5, TimeUnit.SECONDS);
                for (int i = 0; i < 80; i++) {
                    queue.statusJson(8, 2_000L + i);
                    queue.hasRunnableTask();
                    queue.pendingCount();
                }
            } catch (Throwable t) {
                errors.add(t);
            } finally {
                done.countDown();
            }
        });

        start.countDown();
        Assertions.assertTrue(done.await(15, TimeUnit.SECONDS));
        pool.shutdownNow();
        queue.cancelAll();

        Assertions.assertTrue(errors.isEmpty(), "Unexpected concurrent errors: " + errors);
        for (int i = 0; i < totalTasks; i++) {
            Assertions.assertTrue(cancelCounts[i].get() <= 1,
                    "onCancel invoked more than once for task " + i + ": " + cancelCounts[i].get());
        }
    }

    // -------------------------------------------------------------------------
    // 3. Zero-Allocation Idle Polling & Steady-State Ticking Assertions
    // -------------------------------------------------------------------------

    @Test
    void companionTaskQueueIdlePollingAndSteadyStateTickAllocateZeroBytes() {
        UUID missingId = UUID.randomUUID();
        UUID activeId = UUID.randomUUID();
        CompanionTaskQueue queue = new CompanionTaskQueue(activeId, 8);
        StepOutcome steadyOutcome = StepOutcome.running(0.1, 0, 0, "Working");

        // Warm up JIT for idle polling paths.
        for (int i = 0; i < 20_000; i++) {
            CompanionTaskQueue.getIfPresent(missingId);
            CompanionActionExecutor.getBehaviorIfPresent(missingId);
            queue.hasActiveTask();
            queue.hasRunnableTask();
            queue.isPaused();
            queue.pendingCount();
            queue.currentTaskType();
            queue.tickBudget(2, 1_000L + i);
            queue.drainEvents();
            queue.cancelAll();
        }

        // Idle lookup must NOT insert empty entries into global registries.
        Assertions.assertNull(CompanionTaskQueue.getIfPresent(missingId));
        Assertions.assertNull(CompanionActionExecutor.getBehaviorIfPresent(missingId));

        long allocIdle = measureCurrentThreadAllocBytes(() -> {
            for (int i = 0; i < 10_000; i++) {
                CompanionTaskQueue.getIfPresent(missingId);
                CompanionActionExecutor.getBehaviorIfPresent(missingId);
                queue.hasActiveTask();
                queue.hasRunnableTask();
                queue.isPaused();
                queue.pendingCount();
                queue.currentTaskType();
                queue.tickBudget(2, 10_000L + i);
                queue.drainEvents();
                queue.cancelAll();
            }
        });
        if (allocIdle >= 0L) {
            Assertions.assertEquals(0L, allocIdle,
                    "Idle polling on CompanionTaskQueue must allocate 0 bytes across 10k ticks, got " + allocIdle);
        }

        // Steady-state running step (no progress event triggered within PROGRESS_EVENT_MIN_INTERVAL_MS).
        queue.enqueue("steady", 20, now -> steadyOutcome);
        queue.tickBudget(2, 100_000L); // emits initial start + progress event
        queue.drainEvents();

        // Warm up steady-state running step.
        for (int i = 0; i < 10_000; i++) {
            queue.tickBudget(2, 100_000L);
        }
        long allocSteady = measureCurrentThreadAllocBytes(() -> {
            for (int i = 0; i < 5_000; i++) {
                queue.tickBudget(2, 100_000L);
            }
        });
        if (allocSteady >= 0L) {
            Assertions.assertEquals(0L, allocSteady,
                    "Steady-state running step without progress event must allocate 0 bytes, got " + allocSteady);
        }
        queue.cancelAll();
    }

    @Test
    void taskManagerIdleAndActiveTickAllocateZeroBytesAndCancelIsInstant() throws Exception {
        MindContext ctx = MindContext.get();
        TaskManager tm = new TaskManager(ctx, 4, true);

        // Warm up idle tick.
        for (int i = 0; i < 20_000; i++) {
            tm.tick(null);
            tm.activeCount();
            tm.historyCount();
        }
        long allocIdle = measureCurrentThreadAllocBytes(() -> {
            for (int i = 0; i < 10_000; i++) {
                tm.tick(null);
                tm.activeCount();
                tm.historyCount();
            }
        });
        if (allocIdle >= 0L) {
            Assertions.assertEquals(0L, allocIdle,
                    "Idle TaskManager.tick() must allocate 0 bytes across 10k ticks, got " + allocIdle);
        }

        // Submit 3 steady-state active tasks with NO event sink attached -> active tick must allocate 0 bytes!
        StubbornTask a = new StubbornTask("a", "move");
        StubbornTask b = new StubbornTask("b", "scan");
        StubbornTask c = new StubbornTask("c", "wait");
        tm.submit(a);
        tm.submit(b);
        tm.submit(c);
        // First tick initializes startedAtMs & startEventEmitted.
        tm.tick(null);

        for (int i = 0; i < 10_000; i++) {
            tm.tick(null);
        }
        long allocActive = measureCurrentThreadAllocBytes(() -> {
            for (int i = 0; i < 5_000; i++) {
                tm.tick(null);
            }
        });
        if (allocActive >= 0L) {
            Assertions.assertEquals(0L, allocActive,
                    "Active TaskManager.tick() must allocate 0 bytes (no ArrayList/Iterator copy), got " + allocActive);
        }

        // Crisp instant cancellation even for a stubborn task whose cancel() does NOT change status()!
        int ticksBeforeCancel = a.ticks;
        Assertions.assertTrue(tm.cancel("a"));
        Assertions.assertFalse(tm.cancel("a"), "Second cancel must be a clean idempotent false");
        Assertions.assertEquals(1, a.cancelCalls, "task.cancel() must be called exactly once");
        Assertions.assertEquals(2, tm.activeCount(), "Cancelled task must be evicted from active immediately");
        Assertions.assertEquals(MindTask.Status.CANCELLED, tm.get("a").orElseThrow().status());

        // Subsequent tick must NOT invoke tick() on cancelled task "a".
        tm.tick(null);
        Assertions.assertEquals(ticksBeforeCancel, a.ticks);

        // replaceSameType immediately evicts previous task of same type ("scan").
        StubbornTask b2 = new StubbornTask("b2", "scan");
        tm.submit(b2, true);
        Assertions.assertEquals(1, b.cancelCalls);
        Assertions.assertEquals(2, tm.activeCount());
        Assertions.assertEquals(MindTask.Status.CANCELLED, tm.get("b").orElseThrow().status());

        // Filtered task.list RPC respects type, status, and limit accurately.
        JsonObject filterReq = new JsonObject();
        filterReq.addProperty("type", "scan");
        filterReq.addProperty("status", "CANCELLED");
        filterReq.addProperty("limit", 1);
        JsonObject listRes = ctx.getRpc("task.list").orElseThrow().handle(filterReq);
        Assertions.assertEquals(1, listRes.get("count").getAsInt());
        Assertions.assertEquals("b", listRes.getAsJsonArray("tasks").get(0).getAsJsonObject().get("id").getAsString());

        // cancelAll cleans remaining active tasks instantly.
        Assertions.assertEquals(2, tm.cancelAll());
        Assertions.assertEquals(0, tm.activeCount());
        Assertions.assertEquals(4, tm.historyCount());
    }

    // -------------------------------------------------------------------------
    // 4. Helper Parity & Server-Safe Bytecode Isolation Audit
    // -------------------------------------------------------------------------

    @Test
    void transientStatusClassifierAndAvatarParserHelpersPreserveExactSemantics() {
        Assertions.assertTrue(CompanionTaskQueue.isTransientTaskStatus("Running mine"));
        Assertions.assertTrue(CompanionTaskQueue.isTransientTaskStatus("Mining ore (2/8)"));
        Assertions.assertTrue(CompanionTaskQueue.isTransientTaskStatus("Chopping wood (1/4)"));
        Assertions.assertTrue(CompanionTaskQueue.isTransientTaskStatus("Attacking Zombie"));
        Assertions.assertTrue(CompanionTaskQueue.isTransientTaskStatus("Shooting Skeleton"));
        Assertions.assertTrue(CompanionTaskQueue.isTransientTaskStatus("Blocking vs Creeper"));
        Assertions.assertTrue(CompanionTaskQueue.isTransientTaskStatus("Paused"));
        Assertions.assertFalse(CompanionTaskQueue.isTransientTaskStatus("Idle"));
        Assertions.assertFalse(CompanionTaskQueue.isTransientTaskStatus("Following owner"));
        Assertions.assertFalse(CompanionTaskQueue.isTransientTaskStatus("Staying here"));
        Assertions.assertFalse(CompanionTaskQueue.isTransientTaskStatus("Guarding owner"));
        Assertions.assertFalse(CompanionTaskQueue.isTransientTaskStatus("Patrolling (10m)"));
        Assertions.assertFalse(CompanionTaskQueue.isTransientTaskStatus("Mined 4"));
        Assertions.assertFalse(CompanionTaskQueue.isTransientTaskStatus(""));
        Assertions.assertFalse(CompanionTaskQueue.isTransientTaskStatus(null));

        Assertions.assertEquals("default", CompanionAvatarBrainExecutor.normalizeFavoriteSlot(""));
        Assertions.assertEquals("cyber_rave", CompanionAvatarBrainExecutor.normalizeFavoriteSlot("  Cyber Rave!! "));
        Assertions.assertEquals(CompanionAvatarBrainExecutor.AvatarActionKind.SET_EXPRESSION,
                CompanionAvatarBrainExecutor.parseAvatarAction("ridi!").kind());
        Assertions.assertEquals("laugh", CompanionAvatarBrainExecutor.parseAvatarAction("ridi!").target());
    }

    @Test
    void serverSafeTaskClassesContainZeroClientOrFbxSkinsBytecodeReferences() throws Exception {
        Class<?>[] serverSafe = {
                CompanionTaskQueue.class,
                CompanionActionExecutor.class,
                CompanionAvatarBrainExecutor.class,
                CompanionGoals.class
        };
        for (Class<?> cls : serverSafe) {
            byte[] bytes = readClassBytes(cls);
            String latin1 = new String(bytes, StandardCharsets.ISO_8859_1);
            Assertions.assertFalse(latin1.contains("dev/fbxskins/"),
                    cls.getName() + " must contain ZERO dev/fbxskins bytecode references");
            Assertions.assertFalse(latin1.contains("net/minecraft/client/"),
                    cls.getName() + " must contain ZERO net/minecraft/client bytecode references");
        }
        // TaskManager is client-side (takes Minecraft) but must still have ZERO dev/fbxskins refs.
        String tmLatin1 = new String(readClassBytes(TaskManager.class), StandardCharsets.ISO_8859_1);
        Assertions.assertFalse(tmLatin1.contains("dev/fbxskins/"),
                "TaskManager must contain ZERO dev/fbxskins bytecode references");
    }

    private static byte[] readClassBytes(Class<?> cls) throws Exception {
        String resource = cls.getName().replace('.', '/') + ".class";
        try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
            Assertions.assertNotNull(in, "Could not locate class bytes for " + cls.getName());
            return in.readAllBytes();
        }
    }

    private static long measureCurrentThreadAllocBytes(Runnable action) {
        if (!(ManagementFactory.getThreadMXBean() instanceof ThreadMXBean bean)
                || !bean.isThreadAllocatedMemorySupported()) {
            return -1L;
        }
        if (!bean.isThreadAllocatedMemoryEnabled()) {
            bean.setThreadAllocatedMemoryEnabled(true);
        }
        // Warm up the Runnable lambda itself once before measuring so one-time
        // JIT/OSR or LambdaForm bootstrap allocations do not pollute steady-state bytes.
        action.run();
        long minAlloc = Long.MAX_VALUE;
        for (int trial = 0; trial < 3; trial++) {
            long before = bean.getCurrentThreadAllocatedBytes();
            action.run();
            long after = bean.getCurrentThreadAllocatedBytes();
            minAlloc = Math.min(minAlloc, Math.max(0L, after - before));
            if (minAlloc == 0L) {
                return 0L;
            }
        }
        return minAlloc;
    }

    /**
     * Task whose {@link #cancel()} intentionally does NOT mutate {@link #status()}, verifying that
     * {@link TaskManager} still evicts and finalizes it instantaneously on cancellation.
     */
    private static final class StubbornTask implements MindTask {
        private final String id;
        private final String type;
        private final JsonObject emptyResult = new JsonObject();
        int ticks;
        int cancelCalls;

        StubbornTask(String id, String type) {
            this.id = id;
            this.type = type;
        }

        @Override
        public String id() {
            return id;
        }

        @Override
        public String type() {
            return type;
        }

        @Override
        public Status status() {
            return Status.RUNNING;
        }

        @Override
        public double progress() {
            return 0.0;
        }

        @Override
        public void tick(Minecraft mc) {
            ticks++;
        }

        @Override
        public void cancel() {
            cancelCalls++;
            // Intentionally leave status() == RUNNING to prove TaskManager instant eviction.
        }

        @Override
        public JsonObject resultJson() {
            return emptyResult;
        }

        @Override
        public String errorMessage() {
            return "";
        }
    }
}
