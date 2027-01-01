package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Deque;
import java.util.List;
import java.util.PriorityQueue;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.BiConsumer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Priority + FIFO per-companion task queue with wall-clock tick budgeting so server TPS stays
 * locked at 20.0. Core queue mechanics ({@link #enqueue}, {@link #replace}, {@link #cancelCurrent},
 * {@link #cancelAll}, {@link #pause}, {@link #resume}, {@link #tickBudget}, {@link #statusJson},
 * {@link #taskStatusJson}) and structured SSE task event emission ({@code companion.task_progress},
 * {@code companion.task_complete}, {@code companion.task_failed}, plus legacy {@code companion.task})
 * are pure Java and unit-testable without booting Minecraft.
 */
public final class CompanionTaskQueue {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");
    private static final int DEFAULT_MAX_HISTORY = 16;
    private static final int DEFAULT_TICK_BUDGET_MS = 2;
    private static final int MAX_PENDING_TASKS = 64;
    public static final long PROGRESS_EVENT_MIN_INTERVAL_MS = 2_500L;
    public static final double PROGRESS_EVENT_MIN_DELTA = 0.15;

    private static final ConcurrentHashMap<UUID, CompanionTaskQueue> QUEUES = new ConcurrentHashMap<>();
    private static final AtomicLong SEQ = new AtomicLong(1);
    private static volatile BiConsumer<String, JsonObject> customEventPublisher;

    public enum Status {
        PENDING,
        RUNNING,
        COMPLETED,
        FAILED,
        CANCELLED
    }

    /**
     * Outcome returned by a single step invocation of a queued task.
     */
    public record StepOutcome(
            boolean done,
            boolean success,
            double progress,
            int doneCount,
            int targetCount,
            JsonObject resultJson,
            String error,
            String statusText
    ) {
        public StepOutcome(
                boolean done,
                boolean success,
                double progress,
                JsonObject resultJson,
                String error,
                String statusText
        ) {
            this(done, success, progress, -1, -1, resultJson, error, statusText);
        }

        public StepOutcome {
            progress = Double.isFinite(progress) ? Math.max(0.0, Math.min(1.0, progress)) : 0.0;
            error = error == null ? "" : error;
            statusText = statusText == null ? "" : statusText;
            resultJson = resultJson == null ? null : resultJson.deepCopy();
        }

        public static StepOutcome running(double progress, String statusText) {
            return new StepOutcome(false, false, progress, -1, -1, null, "", statusText);
        }

        public static StepOutcome running(double progress, int doneCount, int targetCount, String statusText) {
            double computed = progress;
            if (targetCount > 0 && (!Double.isFinite(computed) || computed <= 0.0)) {
                computed = Math.max(0.0, Math.min(1.0, (double) Math.max(0, doneCount) / targetCount));
            }
            return new StepOutcome(false, false, computed, Math.max(0, doneCount), Math.max(0, targetCount),
                    null, "", statusText);
        }

        public static StepOutcome completed(JsonObject resultJson, String statusText) {
            return new StepOutcome(true, true, 1.0, -1, -1, resultJson, "", statusText);
        }

        public static StepOutcome completed(JsonObject resultJson, int doneCount, int targetCount, String statusText) {
            return new StepOutcome(true, true, 1.0, Math.max(0, doneCount), Math.max(0, targetCount),
                    resultJson, "", statusText);
        }

        public static StepOutcome failed(String error, String statusText) {
            return new StepOutcome(true, false, 0.0, -1, -1, null, error, statusText);
        }

        public static StepOutcome failed(String error, int doneCount, int targetCount, String statusText) {
            return failed(error, null, doneCount, targetCount, statusText);
        }

        public static StepOutcome failed(
                String error,
                JsonObject resultJson,
                int doneCount,
                int targetCount,
                String statusText
        ) {
            double prog = targetCount > 0 ? Math.max(0.0, Math.min(1.0, (double) Math.max(0, doneCount) / targetCount)) : 0.0;
            return new StepOutcome(true, false, prog, Math.max(0, doneCount), Math.max(0, targetCount),
                    resultJson, error, statusText);
        }
    }

    /**
     * Functional unit of work executed incrementally across ticks.
     */
    @FunctionalInterface
    public interface TaskExecutor {
        StepOutcome step(long nowMs);

        default void onCancel() {
        }
    }

    /**
     * Immutable snapshot of a task entry.
     */
    public record TaskSnapshot(
            String id,
            String type,
            int priority,
            Status status,
            double progress,
            int done,
            int target,
            String statusText,
            long startedAtMs,
            long updatedAtMs,
            long finishedAtMs,
            JsonObject resultJson,
            String error
    ) {
        public TaskSnapshot(
                String id,
                String type,
                int priority,
                Status status,
                double progress,
                long startedAtMs,
                long finishedAtMs,
                JsonObject resultJson,
                String error
        ) {
            this(id, type, priority, status, progress, 0, 0, "", startedAtMs,
                    finishedAtMs > 0L ? finishedAtMs : startedAtMs, finishedAtMs, resultJson, error);
        }

        public long elapsedMs(long nowMs) {
            if (startedAtMs <= 0L) {
                return 0L;
            }
            long end = finishedAtMs > 0L ? finishedAtMs : Math.max(nowMs, updatedAtMs);
            return Math.max(0L, end - startedAtMs);
        }

        public JsonObject toJson() {
            return toJson(finishedAtMs > 0L ? finishedAtMs : Math.max(updatedAtMs, System.currentTimeMillis()));
        }

        public JsonObject toJson(long nowMs) {
            JsonObject o = new JsonObject();
            o.addProperty("id", id);
            o.addProperty("type", type);
            o.addProperty("priority", priority);
            o.addProperty("status", status.name());
            o.addProperty("progress", Math.round(progress * 1000.0) / 1000.0);
            o.addProperty("done", Math.max(0, done));
            o.addProperty("target", Math.max(0, target));
            o.addProperty("statusText", statusText == null ? "" : statusText);
            o.addProperty("startedAtMs", startedAtMs);
            o.addProperty("updatedAtMs", updatedAtMs);
            o.addProperty("finishedAtMs", finishedAtMs);
            o.addProperty("elapsedMs", elapsedMs(nowMs));
            if (resultJson != null) {
                o.add("resultJson", resultJson.deepCopy());
            }
            if (error != null && !error.isEmpty()) {
                o.addProperty("error", error);
                o.addProperty("reason", error);
            }
            return o;
        }
    }

    /**
     * Pure-Java structured lifecycle event emitted by the queue during {@link #tickBudget}.
     */
    public record TaskEvent(String topic, TaskSnapshot snapshot, boolean legacyTaskTopic) {
    }

    private static final class Entry {
        final String id;
        final String type;
        final int priority;
        final long sequence;
        final TaskExecutor executor;

        Status status = Status.PENDING;
        double progress = 0.0;
        int done = 0;
        int target = 0;
        long startedAtMs = 0L;
        long updatedAtMs = 0L;
        long finishedAtMs = 0L;
        JsonObject resultJson = null;
        String error = "";
        String lastStatusText = "";
        boolean cancelInvoked = false;

        // Progress SSE throttling state
        long lastProgressEventMs = 0L;
        double lastProgressEventVal = -1.0;
        int lastProgressEventDone = -1;

        Entry(String id, String type, int priority, long sequence, TaskExecutor executor) {
            this.id = id;
            this.type = (type == null || type.isBlank()) ? "task" : type.trim();
            this.priority = priority;
            this.sequence = sequence;
            this.executor = executor;
        }

        TaskSnapshot snapshot() {
            return new TaskSnapshot(
                    id,
                    type,
                    priority,
                    status,
                    progress,
                    done,
                    target,
                    lastStatusText,
                    startedAtMs,
                    updatedAtMs,
                    finishedAtMs,
                    resultJson != null ? resultJson.deepCopy() : null,
                    error
            );
        }
    }

    private static final Comparator<Entry> ENTRY_ORDER =
            Comparator.<Entry>comparingInt(e -> e.priority).reversed()
                    .thenComparingLong(e -> e.sequence);

    private final UUID companionId;
    private final int maxHistory;
    private final Object lock = new Object();
    private final PriorityQueue<Entry> pending = new PriorityQueue<>(ENTRY_ORDER);
    private final Deque<TaskSnapshot> history = new ArrayDeque<>();
    private final List<TaskEvent> pendingEvents = new ArrayList<>();
    private Entry current = null;
    private TaskSnapshot lastCompleted = null;
    private TaskSnapshot lastFailed = null;
    private boolean paused = false;

    public CompanionTaskQueue(UUID companionId) {
        this(companionId, DEFAULT_MAX_HISTORY);
    }

    public CompanionTaskQueue(UUID companionId, int maxHistory) {
        this.companionId = companionId != null ? companionId : new UUID(0L, 0L);
        this.maxHistory = Math.max(1, maxHistory);
    }

    public static CompanionTaskQueue get(UUID companionId) {
        UUID key = companionId != null ? companionId : new UUID(0L, 0L);
        return QUEUES.computeIfAbsent(key, CompanionTaskQueue::new);
    }

    public static CompanionTaskQueue get(OalgoCompanionEntity companion) {
        return get(companion != null ? companion.getUUID() : null);
    }

    public static void remove(UUID companionId) {
        if (companionId == null) {
            return;
        }
        CompanionTaskQueue removed = QUEUES.remove(companionId);
        CompanionAutoEmoteController.clearState(companionId);
        if (removed != null) {
            removed.cancelAll();
        }
    }

    public static void clearAll() {
        List<CompanionTaskQueue> all = new ArrayList<>(QUEUES.values());
        QUEUES.clear();
        for (CompanionTaskQueue q : all) {
            q.cancelAll();
        }
    }

    /**
     * Optional pure-Java event sink override for deterministic JUnit verification of SSE task events.
     */
    public static void setCustomEventPublisher(BiConsumer<String, JsonObject> publisher) {
        customEventPublisher = publisher;
    }

    public UUID companionId() {
        return companionId;
    }

    /**
     * Enqueues a task ordered by descending priority, then FIFO sequence.
     *
     * @return generated task ID
     */
    public String enqueue(String type, int priority, TaskExecutor executor) {
        if (executor == null) {
            throw new IllegalArgumentException("TaskExecutor must not be null");
        }
        long seq = SEQ.getAndIncrement();
        String id = "ct-" + seq;
        Entry entry = new Entry(id, type, priority, seq, executor);
        synchronized (lock) {
            while (pending.size() >= MAX_PENDING_TASKS) {
                Entry evicted = dropLowestPriorityPendingLocked();
                if (evicted == null) {
                    break;
                }
                finishLocked(evicted, Status.CANCELLED, evicted.progress, null, "Queue capacity exceeded",
                        System.currentTimeMillis());
            }
            pending.add(entry);
        }
        return id;
    }

    /**
     * Cancels current and pending tasks, then enqueues the supplied replacement task.
     */
    public String replace(String type, int priority, TaskExecutor executor) {
        if (executor == null) {
            throw new IllegalArgumentException("TaskExecutor must not be null");
        }
        List<Entry> cancelled = new ArrayList<>();
        long seq = SEQ.getAndIncrement();
        String id = "ct-" + seq;
        Entry entry = new Entry(id, type, priority, seq, executor);
        long now = System.currentTimeMillis();
        synchronized (lock) {
            if (current != null) {
                Entry old = current;
                current = null;
                finishLocked(old, Status.CANCELLED, old.progress, null, "Replaced by " + entry.type, now);
                cancelled.add(old);
            }
            while (!pending.isEmpty()) {
                Entry old = pending.poll();
                finishLocked(old, Status.CANCELLED, old.progress, null, "Replaced by " + entry.type, now);
                cancelled.add(old);
            }
            pending.add(entry);
        }
        invokeCancelCallbacks(cancelled);
        return id;
    }

    /**
     * Cancels the currently running task (or the next pending task if none is running).
     *
     * @return {@code true} if a task was cancelled
     */
    public boolean cancelCurrent() {
        Entry cancelled = null;
        long now = System.currentTimeMillis();
        synchronized (lock) {
            if (current != null) {
                cancelled = current;
                current = null;
                finishLocked(cancelled, Status.CANCELLED, cancelled.progress, null, "Cancelled", now);
            } else if (!pending.isEmpty()) {
                cancelled = pending.poll();
                finishLocked(cancelled, Status.CANCELLED, cancelled.progress, null, "Cancelled", now);
            }
        }
        if (cancelled != null) {
            invokeCancelCallbacks(List.of(cancelled));
            return true;
        }
        return false;
    }

    /**
     * Cancels the running task and all pending tasks.
     *
     * @return number of cancelled tasks
     */
    public int cancelAll() {
        List<Entry> cancelled = new ArrayList<>();
        long now = System.currentTimeMillis();
        synchronized (lock) {
            if (current != null) {
                Entry old = current;
                current = null;
                finishLocked(old, Status.CANCELLED, old.progress, null, "Cancelled", now);
                cancelled.add(old);
            }
            while (!pending.isEmpty()) {
                Entry old = pending.poll();
                finishLocked(old, Status.CANCELLED, old.progress, null, "Cancelled", now);
                cancelled.add(old);
            }
        }
        invokeCancelCallbacks(cancelled);
        return cancelled.size();
    }

    public void pause() {
        synchronized (lock) {
            this.paused = true;
        }
    }

    public void resume() {
        synchronized (lock) {
            this.paused = false;
        }
    }

    public boolean isPaused() {
        synchronized (lock) {
            return paused;
        }
    }

    public boolean hasActiveTask() {
        synchronized (lock) {
            return current != null || !pending.isEmpty();
        }
    }

    public int pendingCount() {
        synchronized (lock) {
            return pending.size();
        }
    }

    public TaskSnapshot currentTask() {
        synchronized (lock) {
            return current != null ? current.snapshot() : null;
        }
    }

    public TaskSnapshot lastCompletedTask() {
        synchronized (lock) {
            return lastCompleted;
        }
    }

    public TaskSnapshot lastFailedTask() {
        synchronized (lock) {
            return lastFailed;
        }
    }

    public List<TaskSnapshot> history() {
        synchronized (lock) {
            return new ArrayList<>(history);
        }
    }

    /**
     * Drains all structured task events produced since the previous drain.
     */
    public List<TaskEvent> drainEvents() {
        synchronized (lock) {
            if (pendingEvents.isEmpty()) {
                return List.of();
            }
            List<TaskEvent> copy = new ArrayList<>(pendingEvents);
            pendingEvents.clear();
            return copy;
        }
    }

    /**
     * Advances the queue using up to {@code budgetMs} milliseconds of wall-clock time.
     * Pure-Java entry point suitable for JUnit tests.
     *
     * @return number of task step calls executed during this tick
     */
    public int tickBudget(int budgetMs, long nowMs) {
        int clampedBudgetMs = Math.max(0, budgetMs);
        long deadlineNs = System.nanoTime() + (long) clampedBudgetMs * 1_000_000L;
        int stepsExecuted = 0;
        int maxStepsPerTick = 8;

        while (stepsExecuted < maxStepsPerTick) {
            if (stepsExecuted > 0 && System.nanoTime() >= deadlineNs) {
                break;
            }
            Entry active;
            boolean startedNow = false;
            synchronized (lock) {
                if (paused) {
                    break;
                }
                if (current == null) {
                    current = pending.poll();
                    if (current == null) {
                        break;
                    }
                    current.status = Status.RUNNING;
                    current.startedAtMs = nowMs;
                    current.updatedAtMs = nowMs;
                    startedNow = true;
                }
                active = current;
            }

            stepsExecuted++;
            StepOutcome outcome;
            try {
                outcome = active.executor.step(nowMs);
            } catch (Exception | LinkageError t) {
                LOG.warn("[oalgomind] Companion task {} ({}) threw: {}", active.id, active.type, t.toString());
                String msg = t.getClass().getSimpleName()
                        + (t.getMessage() != null && !t.getMessage().isBlank() ? ": " + t.getMessage() : "");
                outcome = StepOutcome.failed(msg, "Task error");
            }
            if (outcome == null) {
                outcome = StepOutcome.running(active.progress, active.done, active.target, active.lastStatusText);
            }

            boolean shouldContinue;
            synchronized (lock) {
                if (current != active) {
                    // Task was cancelled or replaced while executing.
                    shouldContinue = !paused && !pending.isEmpty() && System.nanoTime() < deadlineNs;
                } else {
                    if (!outcome.statusText().isEmpty()) {
                        active.lastStatusText = outcome.statusText();
                    }
                    if (outcome.doneCount() >= 0) {
                        active.done = outcome.doneCount();
                    }
                    if (outcome.targetCount() >= 0) {
                        active.target = outcome.targetCount();
                    }
                    active.updatedAtMs = nowMs;

                    if (outcome.done()) {
                        current = null;
                        Status terminal = outcome.success() ? Status.COMPLETED : Status.FAILED;
                        double finalProg = outcome.success() ? 1.0 : outcome.progress();
                        if (outcome.success() && active.target > 0 && active.done < active.target
                                && outcome.doneCount() < 0) {
                            active.done = active.target;
                        }
                        TaskSnapshot finished = finishLocked(active, terminal, finalProg, outcome.resultJson(),
                                outcome.error(), nowMs);
                        if (startedNow) {
                            pendingEvents.add(new TaskEvent("companion.task", finished, true));
                        } else {
                            pendingEvents.add(new TaskEvent("companion.task", finished, true));
                        }
                        String sseTopic = terminal == Status.COMPLETED
                                ? "companion.task_complete"
                                : "companion.task_failed";
                        pendingEvents.add(new TaskEvent(sseTopic, finished, false));
                        shouldContinue = !paused && !pending.isEmpty() && System.nanoTime() < deadlineNs;
                    } else {
                        active.progress = outcome.progress();
                        TaskSnapshot runningSnap = active.snapshot();
                        if (startedNow) {
                            pendingEvents.add(new TaskEvent("companion.task", runningSnap, true));
                        }
                        if (shouldEmitProgressLocked(active, startedNow, nowMs)) {
                            active.lastProgressEventMs = nowMs;
                            active.lastProgressEventVal = active.progress;
                            active.lastProgressEventDone = active.done;
                            pendingEvents.add(new TaskEvent("companion.task_progress", runningSnap, false));
                        }
                        // Yield after one running step so the companion progresses smoothly per tick.
                        shouldContinue = false;
                    }
                }
            }
            if (!shouldContinue) {
                break;
            }
        }
        return stepsExecuted;
    }

    private static boolean shouldEmitProgressLocked(Entry active, boolean startedNow, long nowMs) {
        if (startedNow) {
            return true;
        }
        if (active.done != active.lastProgressEventDone && active.done > 0) {
            return true;
        }
        if (Math.abs(active.progress - active.lastProgressEventVal) >= PROGRESS_EVENT_MIN_DELTA) {
            return true;
        }
        return (nowMs - active.lastProgressEventMs) >= PROGRESS_EVENT_MIN_INTERVAL_MS;
    }

    /**
     * Minecraft server tick wrapper: advances queue within {@code budgetMs}, updates synced entity
     * task/status fields, and publishes {@code companion.task}, {@code companion.task_progress},
     * {@code companion.task_complete}, and {@code companion.task_failed} SSE events reliably
     * (including 1-tick tasks!).
     */
    public void tick(OalgoCompanionEntity companion, int budgetMs) {
        if (companion == null || companion.isRemoved() || !companion.isAlive()) {
            return;
        }
        int effectiveBudget = budgetMs <= 0 ? DEFAULT_TICK_BUDGET_MS : Math.min(budgetMs, 10);
        long nowMs = System.currentTimeMillis();
        TaskSnapshot before = currentTask();
        tickBudget(effectiveBudget, nowMs);

        TaskSnapshot after = currentTask();
        if (isPaused()) {
            companion.setActiveTask(after != null ? after.type() + " (paused)" : "");
            companion.setStatusText("Paused");
        } else if (after != null) {
            String progressSuffix;
            if (after.target() > 0) {
                progressSuffix = " " + after.done() + "/" + after.target();
            } else {
                int pct = (int) Math.round(after.progress() * 100.0);
                progressSuffix = pct > 0 ? (" " + pct + "%") : "";
            }
            companion.setActiveTask(after.type() + progressSuffix);
            String statusText = (after.statusText() != null && !after.statusText().isEmpty())
                    ? after.statusText()
                    : ("Running " + after.type());
            companion.setStatusText(statusText);
        } else if (before != null) {
            companion.setActiveTask("");
            String st = companion.getStatusText();
            if (st.startsWith("Running ") || st.equals("Paused") || st.startsWith("Mining ")
                    || st.startsWith("Chopping ") || st.startsWith("Moving ") || st.startsWith("Going ")
                    || st.startsWith("Approaching ") || st.startsWith("Building ") || st.startsWith("Attacking ")) {
                companion.setStatusText("Idle");
            }
        }

        List<TaskEvent> events = drainEvents();
        for (TaskEvent ev : events) {
            emitTaskEvent(companion, ev.topic(), ev.snapshot(), nowMs);
            if (!ev.legacyTaskTopic() && "companion.task_complete".equals(ev.topic())) {
                CompanionAutoEmoteController.notifyTaskCompleted(companion);
            }
        }
    }

    /**
     * Pure-Java helper that flushes any queued events to {@link #customEventPublisher} (for unit tests).
     */
    public int dispatchDrainedEventsForTest(String companionName, String ownerUuid, long nowMs) {
        BiConsumer<String, JsonObject> pub = customEventPublisher;
        List<TaskEvent> events = drainEvents();
        if (pub == null) {
            return events.size();
        }
        for (TaskEvent ev : events) {
            JsonObject payload = buildTaskEventPayload(
                    companionId.toString(),
                    companionName == null ? "Companion" : companionName,
                    ownerUuid == null ? "" : ownerUuid,
                    ev.snapshot(),
                    nowMs
            );
            pub.accept(ev.topic(), payload);
        }
        return events.size();
    }

    /**
     * Serializes full queue state (active task, pending tasks, last completed/failed, and recent history)
     * into JSON (backwards-compatible with {@code companion.status}'s {@code taskQueue} field).
     */
    public JsonObject statusJson() {
        return statusJson(maxHistory, System.currentTimeMillis());
    }

    public JsonObject statusJson(int historyLimit, long nowMs) {
        int cappedHist = Math.max(1, Math.min(maxHistory, historyLimit > 0 ? historyLimit : maxHistory));
        synchronized (lock) {
            JsonObject o = new JsonObject();
            o.addProperty("companionId", companionId.toString());
            o.addProperty("paused", paused);
            if (current != null) {
                o.add("current", current.snapshot().toJson(nowMs));
            } else {
                o.add("current", null);
            }
            List<Entry> sortedPending = new ArrayList<>(pending);
            sortedPending.sort(ENTRY_ORDER);
            o.addProperty("pendingCount", sortedPending.size());
            JsonArray pendingArr = new JsonArray();
            for (Entry e : sortedPending) {
                pendingArr.add(e.snapshot().toJson(nowMs));
            }
            o.add("pending", pendingArr);

            if (lastCompleted != null) {
                o.add("lastCompleted", lastCompleted.toJson(nowMs));
            } else {
                o.add("lastCompleted", null);
            }
            if (lastFailed != null) {
                o.add("lastFailed", lastFailed.toJson(nowMs));
            } else {
                o.add("lastFailed", null);
            }

            List<TaskSnapshot> histList = new ArrayList<>(history);
            int start = Math.max(0, histList.size() - cappedHist);
            JsonArray histArr = new JsonArray();
            for (int i = start; i < histList.size(); i++) {
                histArr.add(histList.get(i).toJson(nowMs));
            }
            o.add("history", histArr);
            return o;
        }
    }

    /**
     * Builds the locked {@code companion.task_status} RPC payload (pure-Java testable).
     */
    public JsonObject taskStatusJson(
            String companionName,
            String dimension,
            String behaviorMode,
            String entityStatusText,
            String entityActiveTask,
            int historyLimit,
            long nowMs
    ) {
        int cappedHist = Math.max(1, Math.min(maxHistory, historyLimit > 0 ? historyLimit : 8));
        synchronized (lock) {
            JsonObject o = new JsonObject();
            o.addProperty("ok", true);
            o.addProperty("uuid", companionId.toString());
            o.addProperty("name", companionName == null ? "" : companionName);
            o.addProperty("dimension", dimension == null ? "" : dimension);
            o.addProperty("behaviorMode", behaviorMode == null ? "IDLE" : behaviorMode);
            o.addProperty("statusText", entityStatusText == null ? "" : entityStatusText);
            o.addProperty("activeTask", entityActiveTask == null ? "" : entityActiveTask);
            o.addProperty("paused", paused);
            boolean active = current != null || !pending.isEmpty();
            o.addProperty("hasActiveTask", active);
            o.addProperty("idle", !active && ("IDLE".equalsIgnoreCase(behaviorMode) || "STAY".equalsIgnoreCase(behaviorMode)));

            if (current != null) {
                o.add("current", current.snapshot().toJson(nowMs));
            } else {
                o.add("current", null);
            }

            List<Entry> sortedPending = new ArrayList<>(pending);
            sortedPending.sort(ENTRY_ORDER);
            o.addProperty("queuedCount", sortedPending.size());
            o.addProperty("pendingCount", sortedPending.size());
            JsonArray queuedArr = new JsonArray();
            for (Entry e : sortedPending) {
                queuedArr.add(e.snapshot().toJson(nowMs));
            }
            o.add("queued", queuedArr);

            if (lastCompleted != null) {
                o.add("lastCompleted", lastCompleted.toJson(nowMs));
            } else {
                o.add("lastCompleted", null);
            }
            if (lastFailed != null) {
                o.add("lastFailed", lastFailed.toJson(nowMs));
            } else {
                o.add("lastFailed", null);
            }

            List<TaskSnapshot> histList = new ArrayList<>(history);
            int start = Math.max(0, histList.size() - cappedHist);
            JsonArray histArr = new JsonArray();
            for (int i = start; i < histList.size(); i++) {
                histArr.add(histList.get(i).toJson(nowMs));
            }
            o.add("history", histArr);
            return o;
        }
    }

    private Entry dropLowestPriorityPendingLocked() {
        if (pending.isEmpty()) {
            return null;
        }
        Entry worst = null;
        for (Entry e : pending) {
            if (worst == null || ENTRY_ORDER.compare(e, worst) > 0) {
                worst = e;
            }
        }
        if (worst != null) {
            pending.remove(worst);
        }
        return worst;
    }

    private TaskSnapshot finishLocked(
            Entry entry,
            Status status,
            double progress,
            JsonObject resultJson,
            String error,
            long finishedAtMs
    ) {
        entry.status = status;
        entry.progress = progress;
        entry.resultJson = resultJson != null ? resultJson.deepCopy() : null;
        entry.error = error == null ? "" : error;
        entry.finishedAtMs = finishedAtMs;
        entry.updatedAtMs = finishedAtMs;
        TaskSnapshot snap = entry.snapshot();
        history.addLast(snap);
        while (history.size() > maxHistory) {
            history.removeFirst();
        }
        if (status == Status.COMPLETED) {
            lastCompleted = snap;
        } else if (status == Status.FAILED) {
            lastFailed = snap;
        }
        return snap;
    }

    private static void invokeCancelCallbacks(List<Entry> entries) {
        for (Entry entry : entries) {
            if (entry.cancelInvoked) {
                continue;
            }
            entry.cancelInvoked = true;
            try {
                entry.executor.onCancel();
            } catch (Exception | LinkageError t) {
                LOG.warn("[oalgomind] Task onCancel failed for {}: {}", entry.id, t.toString());
            }
        }
    }

    public static JsonObject buildTaskEventPayload(
            String companionUuid,
            String companionName,
            String ownerUuid,
            TaskSnapshot task,
            long nowMs
    ) {
        JsonObject payload = task.toJson(nowMs);
        payload.addProperty("taskId", task.id());
        payload.addProperty("companionUuid", companionUuid);
        payload.addProperty("companionName", companionName);
        payload.addProperty("ownerUuid", ownerUuid);
        return payload;
    }

    private static void emitTaskEvent(OalgoCompanionEntity companion, String topic, TaskSnapshot task, long nowMs) {
        JsonObject payload = buildTaskEventPayload(
                companion.getStringUUID(),
                companion.getCompanionName(),
                companion.getOwnerUuidStr(),
                task,
                nowMs
        );
        BiConsumer<String, JsonObject> custom = customEventPublisher;
        if (custom != null) {
            custom.accept(topic, payload);
        }
        CompanionManager.publishEvent(topic, payload);
    }
}
