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
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Priority + FIFO per-companion task queue with wall-clock tick budgeting so server TPS stays
 * locked at 20.0. Core queue mechanics ({@link #enqueue}, {@link #replace}, {@link #cancelCurrent},
 * {@link #cancelAll}, {@link #pause}, {@link #resume}, {@link #tickBudget}, {@link #statusJson})
 * are pure Java and unit-testable without booting Minecraft.
 */
public final class CompanionTaskQueue {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");
    private static final int DEFAULT_MAX_HISTORY = 16;
    private static final int DEFAULT_TICK_BUDGET_MS = 2;
    private static final int MAX_PENDING_TASKS = 64;

    private static final ConcurrentHashMap<UUID, CompanionTaskQueue> QUEUES = new ConcurrentHashMap<>();
    private static final AtomicLong SEQ = new AtomicLong(1);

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
            JsonObject resultJson,
            String error,
            String statusText
    ) {
        public StepOutcome {
            progress = Double.isFinite(progress) ? Math.max(0.0, Math.min(1.0, progress)) : 0.0;
            error = error == null ? "" : error;
            statusText = statusText == null ? "" : statusText;
            resultJson = resultJson == null ? null : resultJson.deepCopy();
        }

        public static StepOutcome running(double progress, String statusText) {
            return new StepOutcome(false, false, progress, null, "", statusText);
        }

        public static StepOutcome completed(JsonObject resultJson, String statusText) {
            return new StepOutcome(true, true, 1.0, resultJson, "", statusText);
        }

        public static StepOutcome failed(String error, String statusText) {
            return new StepOutcome(true, false, 0.0, null, error, statusText);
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
            long startedAtMs,
            long finishedAtMs,
            JsonObject resultJson,
            String error
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("id", id);
            o.addProperty("type", type);
            o.addProperty("priority", priority);
            o.addProperty("status", status.name());
            o.addProperty("progress", Math.round(progress * 1000.0) / 1000.0);
            o.addProperty("startedAtMs", startedAtMs);
            o.addProperty("finishedAtMs", finishedAtMs);
            if (resultJson != null) {
                o.add("resultJson", resultJson.deepCopy());
            }
            if (error != null && !error.isEmpty()) {
                o.addProperty("error", error);
            }
            return o;
        }
    }

    private static final class Entry {
        final String id;
        final String type;
        final int priority;
        final long sequence;
        final TaskExecutor executor;

        Status status = Status.PENDING;
        double progress = 0.0;
        long startedAtMs = 0L;
        long finishedAtMs = 0L;
        JsonObject resultJson = null;
        String error = "";
        String lastStatusText = "";
        boolean cancelInvoked = false;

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
                    startedAtMs,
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
    private Entry current = null;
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

    public List<TaskSnapshot> history() {
        synchronized (lock) {
            return new ArrayList<>(history);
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
                outcome = StepOutcome.running(active.progress, active.lastStatusText);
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
                    if (outcome.done()) {
                        current = null;
                        Status terminal = outcome.success() ? Status.COMPLETED : Status.FAILED;
                        double finalProg = outcome.success() ? 1.0 : outcome.progress();
                        finishLocked(active, terminal, finalProg, outcome.resultJson(), outcome.error(), nowMs);
                        shouldContinue = !paused && !pending.isEmpty() && System.nanoTime() < deadlineNs;
                    } else {
                        active.progress = outcome.progress();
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

    /**
     * Minecraft server tick wrapper: advances queue within {@code budgetMs}, updates synced entity
     * task/status fields, and publishes {@code companion.task} events on completion/failure.
     */
    public void tick(OalgoCompanionEntity companion, int budgetMs) {
        if (companion == null || companion.isRemoved() || !companion.isAlive()) {
            return;
        }
        int effectiveBudget = budgetMs <= 0 ? DEFAULT_TICK_BUDGET_MS : Math.min(budgetMs, 10);
        TaskSnapshot before = currentTask();
        int historyBefore;
        synchronized (lock) {
            historyBefore = history.size();
        }
        tickBudget(effectiveBudget, System.currentTimeMillis());

        TaskSnapshot after = currentTask();
        if (isPaused()) {
            companion.setActiveTask(after != null ? after.type() + " (paused)" : "");
            companion.setStatusText("Paused");
        } else if (after != null) {
            int pct = (int) Math.round(after.progress() * 100.0);
            companion.setActiveTask(after.type() + (pct > 0 ? " " + pct + "%" : ""));
            String statusText;
            synchronized (lock) {
                statusText = (current != null && !current.lastStatusText.isEmpty())
                        ? current.lastStatusText
                        : ("Running " + after.type());
            }
            companion.setStatusText(statusText);
        } else if (before != null) {
            companion.setActiveTask("");
            if (companion.getStatusText().startsWith("Running ") || companion.getStatusText().equals("Paused")) {
                companion.setStatusText("Idle");
            }
        }

        // Emit companion.task event for newly started or newly finished tasks.
        if (after != null && (before == null || !before.id().equals(after.id()))) {
            emitTaskEvent(companion, after);
        }
        TaskSnapshot latestFinished = null;
        synchronized (lock) {
            if (!history.isEmpty() && (history.size() != historyBefore || (before != null && after == null))) {
                TaskSnapshot candidate = history.peekLast();
                if (candidate != null && (before == null || candidate.finishedAtMs() >= before.startedAtMs())) {
                    latestFinished = candidate;
                }
            }
        }
        if (latestFinished != null && (before != null && before.id().equals(latestFinished.id()))) {
            emitTaskEvent(companion, latestFinished);
            if (latestFinished.status() == Status.COMPLETED) {
                CompanionAutoEmoteController.notifyTaskCompleted(companion);
            }
        }
    }

    /**
     * Serializes full queue state (active task, pending tasks, and recent history) into JSON.
     */
    public JsonObject statusJson() {
        synchronized (lock) {
            JsonObject o = new JsonObject();
            o.addProperty("companionId", companionId.toString());
            o.addProperty("paused", paused);
            if (current != null) {
                o.add("current", current.snapshot().toJson());
            } else {
                o.add("current", null);
            }
            List<Entry> sortedPending = new ArrayList<>(pending);
            sortedPending.sort(ENTRY_ORDER);
            o.addProperty("pendingCount", sortedPending.size());
            JsonArray pendingArr = new JsonArray();
            for (Entry e : sortedPending) {
                pendingArr.add(e.snapshot().toJson());
            }
            o.add("pending", pendingArr);

            JsonArray histArr = new JsonArray();
            for (TaskSnapshot snap : history) {
                histArr.add(snap.toJson());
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

    private void finishLocked(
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
        history.addLast(entry.snapshot());
        while (history.size() > maxHistory) {
            history.removeFirst();
        }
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

    private static void emitTaskEvent(OalgoCompanionEntity companion, TaskSnapshot task) {
        JsonObject payload = task.toJson();
        payload.addProperty("companionUuid", companion.getStringUUID());
        payload.addProperty("companionName", companion.getCompanionName());
        payload.addProperty("ownerUuid", companion.getOwnerUuidStr());
        CompanionManager.publishEvent("companion.task", payload);
    }
}
