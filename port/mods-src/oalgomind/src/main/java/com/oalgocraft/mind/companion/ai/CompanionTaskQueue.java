package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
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
    private static final int FAST_PRIORITY_BUCKETS = 64;
    private static final UUID ZERO_UUID = new UUID(0L, 0L);
    private static final String[] TRANSIENT_STATUS_PREFIXES = {
            "Running ", "Mining ", "Chopping ", "Moving ", "Going ",
            "Approaching ", "Building ", "Attacking ", "Shooting ",
            "Blocking vs ", "Flying to treetop", "Pillaring up",
            "Scanning next ", "Skipping unreachable ", "Rerouting to next ",
            "Next log "
    };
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
            return buildTaskJson(id, type, priority, status, progress, done, target, statusText,
                    startedAtMs, updatedAtMs, finishedAtMs, elapsedMs(nowMs), resultJson, error);
        }
    }

    private static JsonObject buildTaskJson(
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
            long elapsedMs,
            JsonObject resultJson,
            String error
    ) {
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
        o.addProperty("elapsedMs", elapsedMs);
        if (resultJson != null) {
            o.add("resultJson", resultJson.deepCopy());
        }
        if (error != null && !error.isEmpty()) {
            o.addProperty("error", error);
            o.addProperty("reason", error);
        }
        return o;
    }

    /**
     * Pure-Java structured lifecycle event emitted by the queue during {@link #tickBudget}.
     */
    public record TaskEvent(String topic, TaskSnapshot snapshot, boolean legacyTaskTopic) {
    }

    private static final class PriorityBucket {
        Entry head;
        Entry tail;
    }

    private static final class Entry {
        final String id;
        final String type;
        final int priority;
        final long sequence;
        final TaskExecutor executor;

        // Intrusive doubly-linked pending queue pointers (0 wrapper allocations, O(1) unlink)
        Entry prevInBucket;
        Entry nextInBucket;
        boolean inPending;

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

        // Cached formatted labels to eliminate per-tick string concat allocations
        int cachedLabelDone = Integer.MIN_VALUE;
        int cachedLabelTarget = Integer.MIN_VALUE;
        int cachedLabelPct = Integer.MIN_VALUE;
        String cachedActiveTaskLabel;
        String cachedPausedLabel;
        String cachedDefaultRunningStatus;

        Entry(String id, String type, int priority, long sequence, TaskExecutor executor) {
            this.id = id;
            this.type = (type == null || type.isBlank()) ? "task" : type.trim();
            this.priority = priority;
            this.sequence = sequence;
            this.executor = executor;
        }

        long elapsedMs(long nowMs) {
            if (startedAtMs <= 0L) {
                return 0L;
            }
            long end = finishedAtMs > 0L ? finishedAtMs : Math.max(nowMs, updatedAtMs);
            return Math.max(0L, end - startedAtMs);
        }

        JsonObject toJson(long nowMs) {
            return buildTaskJson(id, type, priority, status, progress, done, target, lastStatusText,
                    startedAtMs, updatedAtMs, finishedAtMs, elapsedMs(nowMs), resultJson, error);
        }

        String formatActiveTaskLabelLocked() {
            if (target > 0) {
                if (cachedActiveTaskLabel == null || cachedLabelDone != done || cachedLabelTarget != target) {
                    cachedLabelDone = done;
                    cachedLabelTarget = target;
                    cachedLabelPct = Integer.MIN_VALUE;
                    cachedActiveTaskLabel = type + " " + done + "/" + target;
                }
                return cachedActiveTaskLabel;
            }
            int pct = (int) Math.round(progress * 100.0);
            if (cachedActiveTaskLabel == null || cachedLabelTarget != 0 || cachedLabelPct != pct) {
                cachedLabelTarget = 0;
                cachedLabelPct = pct;
                cachedLabelDone = Integer.MIN_VALUE;
                cachedActiveTaskLabel = pct > 0 ? (type + " " + pct + "%") : type;
            }
            return cachedActiveTaskLabel;
        }

        String formatPausedLabelLocked() {
            if (cachedPausedLabel == null) {
                cachedPausedLabel = type + " (paused)";
            }
            return cachedPausedLabel;
        }

        String formatDefaultRunningStatusLocked() {
            if (cachedDefaultRunningStatus == null) {
                cachedDefaultRunningStatus = "Running " + type;
            }
            return cachedDefaultRunningStatus;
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

    private final UUID companionId;
    private final String companionIdStr;
    private final int maxHistory;
    private final Object lock = new Object();
    // Hybrid O(1) 64-level bitset-indexed intrusive priority buckets [0..63] + lazy TreeMap overflows
    private Entry[] fastHeads;
    private Entry[] fastTails;
    private long fastMask = 0L;
    private TreeMap<Integer, PriorityBucket> highOverflow;
    private TreeMap<Integer, PriorityBucket> lowOverflow;
    private volatile int pendingSize = 0;
    private final Deque<TaskSnapshot> history;
    private List<TaskEvent> pendingEvents = new ArrayList<>(4);
    private volatile boolean hasPendingEvents = false;
    private volatile Entry current = null;
    private TaskSnapshot lastCompleted = null;
    private TaskSnapshot lastFailed = null;
    private volatile boolean paused = false;

    public CompanionTaskQueue(UUID companionId) {
        this(companionId, DEFAULT_MAX_HISTORY);
    }

    public CompanionTaskQueue(UUID companionId, int maxHistory) {
        this.companionId = companionId != null ? companionId : ZERO_UUID;
        this.companionIdStr = this.companionId.toString();
        this.maxHistory = Math.max(1, maxHistory);
        this.history = new ArrayDeque<>(Math.min(this.maxHistory, 32));
    }

    public static CompanionTaskQueue get(UUID companionId) {
        UUID key = companionId != null ? companionId : ZERO_UUID;
        CompanionTaskQueue existing = QUEUES.get(key);
        return existing != null ? existing : QUEUES.computeIfAbsent(key, CompanionTaskQueue::new);
    }

    public static CompanionTaskQueue get(OalgoCompanionEntity companion) {
        return get(companion != null ? companion.getUUID() : null);
    }

    /**
     * Lock-free lookup that does not allocate a new queue when a companion has no tasks.
     */
    public static CompanionTaskQueue getIfPresent(UUID companionId) {
        return QUEUES.get(companionId != null ? companionId : ZERO_UUID);
    }

    /**
     * Lock-free lookup that does not allocate a new queue when a companion has no tasks.
     */
    public static CompanionTaskQueue getIfPresent(OalgoCompanionEntity companion) {
        return companion != null ? QUEUES.get(companion.getUUID()) : null;
    }

    /**
     * Returns {@code true} if {@code statusText} is a transient in-progress task label that should
     * revert to {@code "Idle"} once a task ends or is cancelled.
     */
    public static boolean isTransientTaskStatus(String statusText) {
        if (statusText == null || statusText.isEmpty()) {
            return false;
        }
        if ("Paused".equals(statusText) || "Avoided hazard".equals(statusText)) {
            return true;
        }
        for (int i = 0; i < TRANSIENT_STATUS_PREFIXES.length; i++) {
            if (statusText.startsWith(TRANSIENT_STATUS_PREFIXES[i])) {
                return true;
            }
        }
        return false;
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
        if (QUEUES.isEmpty()) {
            return;
        }
        List<CompanionTaskQueue> all = new ArrayList<>(QUEUES.values());
        QUEUES.clear();
        for (int i = 0, n = all.size(); i < n; i++) {
            all.get(i).cancelAll();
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
     * Enqueues a task ordered by descending priority, then FIFO sequence (O(1) for standard priorities 0..63).
     *
     * @return generated task ID
     */
    public String enqueue(String type, int priority, TaskExecutor executor) {
        if (executor == null) {
            throw new IllegalArgumentException("TaskExecutor must not be null");
        }
        Entry singleEvicted = null;
        List<Entry> multiEvicted = null;
        String id;
        synchronized (lock) {
            long seq = SEQ.getAndIncrement();
            id = "ct-" + seq;
            Entry entry = new Entry(id, type, priority, seq, executor);
            while (pendingSize >= MAX_PENDING_TASKS) {
                Entry evicted = dropLowestPriorityPendingLocked();
                if (evicted == null) {
                    break;
                }
                finishLocked(evicted, Status.CANCELLED, evicted.progress, null, "Queue capacity exceeded",
                        System.currentTimeMillis());
                if (claimCancelCallbackLocked(evicted)) {
                    if (singleEvicted == null && multiEvicted == null) {
                        singleEvicted = evicted;
                    } else {
                        if (multiEvicted == null) {
                            multiEvicted = new ArrayList<>(4);
                            multiEvicted.add(singleEvicted);
                            singleEvicted = null;
                        }
                        multiEvicted.add(evicted);
                    }
                }
            }
            addPendingLocked(entry);
        }
        invokeCancelCallbacks(singleEvicted, multiEvicted);
        return id;
    }

    /**
     * Immediately preempts the currently running task (if any) with clean {@code onCancel()} teardown
     * while preserving unrelated pending tasks, then schedules the supplied task in O(1).
     *
     * @return generated task ID
     */
    public String preempt(String type, int priority, TaskExecutor executor) {
        return preemptInternal(type, priority, executor, false);
    }

    /**
     * Priority-aware O(1) preemption: if a lower-priority task is currently running
     * ({@code priority > current.priority}), immediately cancels it with clean {@code onCancel()}
     * teardown and schedules the new task; otherwise enqueues normally without disturbing {@code current}.
     *
     * @return generated task ID
     */
    public String preemptIfHigherPriority(String type, int priority, TaskExecutor executor) {
        return preemptInternal(type, priority, executor, true);
    }

    private String preemptInternal(String type, int priority, TaskExecutor executor, boolean onlyIfHigher) {
        if (executor == null) {
            throw new IllegalArgumentException("TaskExecutor must not be null");
        }
        Entry singleCancelled = null;
        List<Entry> multiCancelled = null;
        String id;
        synchronized (lock) {
            long seq = SEQ.getAndIncrement();
            id = "ct-" + seq;
            Entry entry = new Entry(id, type, priority, seq, executor);
            Entry active = current;
            if (active != null && (!onlyIfHigher || priority > active.priority)) {
                current = null;
                finishLocked(active, Status.CANCELLED, active.progress, null, "Preempted by " + entry.type,
                        System.currentTimeMillis());
                if (claimCancelCallbackLocked(active)) {
                    singleCancelled = active;
                }
            }
            while (pendingSize >= MAX_PENDING_TASKS) {
                Entry evicted = dropLowestPriorityPendingLocked();
                if (evicted == null) {
                    break;
                }
                finishLocked(evicted, Status.CANCELLED, evicted.progress, null, "Queue capacity exceeded",
                        System.currentTimeMillis());
                if (claimCancelCallbackLocked(evicted)) {
                    if (singleCancelled == null && multiCancelled == null) {
                        singleCancelled = evicted;
                    } else {
                        if (multiCancelled == null) {
                            multiCancelled = new ArrayList<>(4);
                            multiCancelled.add(singleCancelled);
                            singleCancelled = null;
                        }
                        multiCancelled.add(evicted);
                    }
                }
            }
            addPendingLocked(entry);
        }
        invokeCancelCallbacks(singleCancelled, multiCancelled);
        return id;
    }

    /**
     * Cancels current and pending tasks, then enqueues the supplied replacement task.
     */
    public String replace(String type, int priority, TaskExecutor executor) {
        if (executor == null) {
            throw new IllegalArgumentException("TaskExecutor must not be null");
        }
        Entry singleCancelled = null;
        List<Entry> multiCancelled = null;
        String id;
        synchronized (lock) {
            long seq = SEQ.getAndIncrement();
            id = "ct-" + seq;
            Entry entry = new Entry(id, type, priority, seq, executor);
            boolean hadAny = current != null || pendingSize > 0;
            long now = hadAny ? System.currentTimeMillis() : 0L;
            String reason = hadAny ? ("Replaced by " + entry.type) : null;
            if (current != null) {
                Entry old = current;
                current = null;
                finishLocked(old, Status.CANCELLED, old.progress, null, reason, now);
                if (claimCancelCallbackLocked(old)) {
                    singleCancelled = old;
                }
            }
            if (pendingSize > 0) {
                while (pendingSize > 0) {
                    Entry old = pollHighestPendingLocked();
                    if (old == null) {
                        break;
                    }
                    finishLocked(old, Status.CANCELLED, old.progress, null, reason, now);
                    if (claimCancelCallbackLocked(old)) {
                        if (singleCancelled == null && multiCancelled == null) {
                            singleCancelled = old;
                        } else {
                            if (multiCancelled == null) {
                                multiCancelled = new ArrayList<>(Math.max(4, pendingSize + 2));
                                multiCancelled.add(singleCancelled);
                                singleCancelled = null;
                            }
                            multiCancelled.add(old);
                        }
                    }
                }
            }
            addPendingLocked(entry);
        }
        invokeCancelCallbacks(singleCancelled, multiCancelled);
        return id;
    }

    /**
     * Cancels the currently running task (or the next pending task if none is running).
     *
     * @return {@code true} if a task was cancelled
     */
    public boolean cancelCurrent() {
        if (current == null && pendingSize == 0) {
            return false;
        }
        Entry cancelled = null;
        boolean invokeCallback = false;
        synchronized (lock) {
            if (current != null) {
                cancelled = current;
                current = null;
                finishLocked(cancelled, Status.CANCELLED, cancelled.progress, null, "Cancelled",
                        System.currentTimeMillis());
                invokeCallback = claimCancelCallbackLocked(cancelled);
            } else if (pendingSize > 0) {
                cancelled = pollHighestPendingLocked();
                if (cancelled != null) {
                    finishLocked(cancelled, Status.CANCELLED, cancelled.progress, null, "Cancelled",
                            System.currentTimeMillis());
                    invokeCallback = claimCancelCallbackLocked(cancelled);
                }
            }
        }
        if (invokeCallback) {
            invokeCancelCallback(cancelled);
        }
        return cancelled != null;
    }

    /**
     * Cancels a specific active or pending task by ID with immediate O(1) unlink and clean teardown.
     *
     * @return {@code true} if a matching task was found and cancelled
     */
    public boolean cancelTask(String taskId) {
        if (taskId == null || taskId.isEmpty() || (current == null && pendingSize == 0)) {
            return false;
        }
        Entry cancelled = null;
        boolean invokeCallback = false;
        synchronized (lock) {
            if (current != null && taskId.equals(current.id)) {
                cancelled = current;
                current = null;
            } else if (pendingSize > 0) {
                cancelled = findPendingByIdLocked(taskId);
                if (cancelled != null) {
                    removePendingLocked(cancelled);
                }
            }
            if (cancelled != null) {
                finishLocked(cancelled, Status.CANCELLED, cancelled.progress, null, "Cancelled",
                        System.currentTimeMillis());
                invokeCallback = claimCancelCallbackLocked(cancelled);
            }
        }
        if (invokeCallback) {
            invokeCancelCallback(cancelled);
        }
        return cancelled != null;
    }

    /**
     * Cancels the currently running task and any pending tasks matching {@code type}.
     *
     * @return number of cancelled tasks
     */
    public int cancelByType(String type) {
        if (type == null || type.isBlank() || (current == null && pendingSize == 0)) {
            return 0;
        }
        String needle = type.trim();
        Entry singleCancelled = null;
        List<Entry> multiCancelled = null;
        int cancelledCount = 0;
        synchronized (lock) {
            long now = 0L;
            if (current != null && needle.equals(current.type)) {
                Entry old = current;
                current = null;
                now = System.currentTimeMillis();
                finishLocked(old, Status.CANCELLED, old.progress, null, "Cancelled", now);
                cancelledCount++;
                if (claimCancelCallbackLocked(old)) {
                    singleCancelled = old;
                }
            }
            if (pendingSize > 0) {
                List<Entry> matched = collectPendingByTypeLocked(needle);
                if (matched != null) {
                    if (now == 0L) {
                        now = System.currentTimeMillis();
                    }
                    for (int i = 0, n = matched.size(); i < n; i++) {
                        Entry old = matched.get(i);
                        if (!removePendingLocked(old)) {
                            continue;
                        }
                        finishLocked(old, Status.CANCELLED, old.progress, null, "Cancelled", now);
                        cancelledCount++;
                        if (claimCancelCallbackLocked(old)) {
                            if (singleCancelled == null && multiCancelled == null) {
                                singleCancelled = old;
                            } else {
                                if (multiCancelled == null) {
                                    multiCancelled = new ArrayList<>(n + 1);
                                    multiCancelled.add(singleCancelled);
                                    singleCancelled = null;
                                }
                                multiCancelled.add(old);
                            }
                        }
                    }
                }
            }
        }
        invokeCancelCallbacks(singleCancelled, multiCancelled);
        return cancelledCount;
    }

    /**
     * Cancels the running task and all pending tasks.
     *
     * @return number of cancelled tasks
     */
    public int cancelAll() {
        if (current == null && pendingSize == 0) {
            return 0;
        }
        Entry singleCancelled = null;
        List<Entry> multiCancelled = null;
        int cancelledCount = 0;
        synchronized (lock) {
            if (current == null && pendingSize == 0) {
                return 0;
            }
            long now = System.currentTimeMillis();
            if (current != null) {
                Entry old = current;
                current = null;
                finishLocked(old, Status.CANCELLED, old.progress, null, "Cancelled", now);
                cancelledCount++;
                if (claimCancelCallbackLocked(old)) {
                    singleCancelled = old;
                }
            }
            while (pendingSize > 0) {
                Entry old = pollHighestPendingLocked();
                if (old == null) {
                    break;
                }
                finishLocked(old, Status.CANCELLED, old.progress, null, "Cancelled", now);
                cancelledCount++;
                if (claimCancelCallbackLocked(old)) {
                    if (singleCancelled == null && multiCancelled == null) {
                        singleCancelled = old;
                    } else {
                        if (multiCancelled == null) {
                            multiCancelled = new ArrayList<>(Math.max(4, pendingSize + 2));
                            multiCancelled.add(singleCancelled);
                            singleCancelled = null;
                        }
                        multiCancelled.add(old);
                    }
                }
            }
        }
        invokeCancelCallbacks(singleCancelled, multiCancelled);
        return cancelledCount;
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
        return paused;
    }

    public boolean hasActiveTask() {
        return current != null || pendingSize > 0;
    }

    /**
     * Lock-free fast check used on every companion AI tick: {@code true} iff not paused and at
     * least one task is running or queued.
     */
    public boolean hasRunnableTask() {
        return !paused && (current != null || pendingSize > 0);
    }

    public int pendingCount() {
        return pendingSize;
    }

    /**
     * Returns the type of the currently running task without allocating a {@link TaskSnapshot},
     * or {@code null} if no task is currently running.
     */
    public String currentTaskType() {
        Entry active = current;
        return active != null ? active.type : null;
    }

    /**
     * Returns the type of the currently running task or the highest-priority pending task,
     * or {@code null} if the queue is empty.
     */
    public String currentOrNextTaskType() {
        Entry active = current;
        if (active != null) {
            return active.type;
        }
        if (pendingSize == 0) {
            return null;
        }
        synchronized (lock) {
            if (current != null) {
                return current.type;
            }
            Entry next = peekHighestPendingLocked();
            return next != null ? next.type : null;
        }
    }

    public TaskSnapshot currentTask() {
        if (current == null) {
            return null;
        }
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
            return history.isEmpty() ? List.of() : new ArrayList<>(history);
        }
    }

    /**
     * Drains all structured task events produced since the previous drain.
     */
    public List<TaskEvent> drainEvents() {
        if (!hasPendingEvents) {
            return List.of();
        }
        synchronized (lock) {
            int size = pendingEvents.size();
            if (size == 0) {
                hasPendingEvents = false;
                return List.of();
            }
            hasPendingEvents = false;
            if (size == 1) {
                TaskEvent single = pendingEvents.get(0);
                pendingEvents.clear();
                return List.of(single);
            }
            List<TaskEvent> drained = pendingEvents;
            pendingEvents = new ArrayList<>(4);
            return drained;
        }
    }

    /**
     * Advances the queue using up to {@code budgetMs} milliseconds of wall-clock time.
     * Pure-Java entry point suitable for JUnit tests.
     *
     * @return number of task step calls executed during this tick
     */
    public int tickBudget(int budgetMs, long nowMs) {
        if (paused || (current == null && pendingSize == 0)) {
            return 0;
        }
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
                    Entry next = pollHighestPendingLocked();
                    if (next == null) {
                        break;
                    }
                    next.status = Status.RUNNING;
                    next.startedAtMs = nowMs;
                    next.updatedAtMs = nowMs;
                    current = next;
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

            boolean shouldContinue;
            synchronized (lock) {
                if (current != active) {
                    // Task was cancelled, preempted, or replaced while executing -> seamlessly continue with next task.
                    shouldContinue = !paused && pendingSize > 0 && System.nanoTime() < deadlineNs;
                } else if (outcome == null) {
                    active.updatedAtMs = nowMs;
                    boolean emitProgress = shouldEmitProgressLocked(active, startedNow, nowMs);
                    if (startedNow || emitProgress) {
                        TaskSnapshot runningSnap = active.snapshot();
                        if (startedNow) {
                            addEventLocked(new TaskEvent("companion.task", runningSnap, true));
                        }
                        if (emitProgress) {
                            active.lastProgressEventMs = nowMs;
                            active.lastProgressEventVal = active.progress;
                            active.lastProgressEventDone = active.done;
                            addEventLocked(new TaskEvent("companion.task_progress", runningSnap, false));
                        }
                    }
                    shouldContinue = false;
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
                        addEventLocked(new TaskEvent("companion.task", finished, true));
                        String sseTopic = terminal == Status.COMPLETED
                                ? "companion.task_complete"
                                : "companion.task_failed";
                        addEventLocked(new TaskEvent(sseTopic, finished, false));
                        shouldContinue = !paused && pendingSize > 0 && System.nanoTime() < deadlineNs;
                    } else {
                        active.progress = outcome.progress();
                        boolean emitProgress = shouldEmitProgressLocked(active, startedNow, nowMs);
                        if (startedNow || emitProgress) {
                            TaskSnapshot runningSnap = active.snapshot();
                            if (startedNow) {
                                addEventLocked(new TaskEvent("companion.task", runningSnap, true));
                            }
                            if (emitProgress) {
                                active.lastProgressEventMs = nowMs;
                                active.lastProgressEventVal = active.progress;
                                active.lastProgressEventDone = active.done;
                                addEventLocked(new TaskEvent("companion.task_progress", runningSnap, false));
                            }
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
        boolean pausedBefore = paused;
        boolean hadCurrentBefore = current != null;
        if (!pausedBefore && !hadCurrentBefore && pendingSize == 0 && !hasPendingEvents) {
            return;
        }
        int effectiveBudget = budgetMs <= 0 ? DEFAULT_TICK_BUDGET_MS : Math.min(budgetMs, 10);
        long nowMs = System.currentTimeMillis();
        tickBudget(effectiveBudget, nowMs);

        boolean nowPaused;
        boolean hasAfter;
        String activeTaskLabel = "";
        String statusText = "";
        synchronized (lock) {
            nowPaused = paused;
            Entry after = current;
            hasAfter = after != null;
            if (nowPaused) {
                activeTaskLabel = after != null ? after.formatPausedLabelLocked() : "";
            } else if (after != null) {
                activeTaskLabel = after.formatActiveTaskLabelLocked();
                statusText = (after.lastStatusText != null && !after.lastStatusText.isEmpty())
                        ? after.lastStatusText
                        : after.formatDefaultRunningStatusLocked();
            }
        }

        if (nowPaused) {
            companion.setActiveTask(activeTaskLabel);
            companion.setStatusText("Paused");
        } else if (hasAfter) {
            companion.setActiveTask(activeTaskLabel);
            companion.setStatusText(statusText);
        } else if (hadCurrentBefore) {
            companion.setActiveTask("");
            if (isTransientTaskStatus(companion.getStatusText())) {
                companion.setStatusText("Idle");
            }
        }

        if (hasPendingEvents) {
            List<TaskEvent> events = drainEvents();
            for (int i = 0, n = events.size(); i < n; i++) {
                TaskEvent ev = events.get(i);
                emitTaskEvent(companion, ev.topic(), ev.snapshot(), nowMs);
                if (!ev.legacyTaskTopic() && "companion.task_complete".equals(ev.topic())) {
                    CompanionAutoEmoteController.notifyTaskCompleted(companion);
                }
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
        String name = companionName == null ? "Companion" : companionName;
        String owner = ownerUuid == null ? "" : ownerUuid;
        for (int i = 0, n = events.size(); i < n; i++) {
            TaskEvent ev = events.get(i);
            JsonObject payload = buildTaskEventPayload(companionIdStr, name, owner, ev.snapshot(), nowMs);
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
            o.addProperty("companionId", companionIdStr);
            o.addProperty("paused", paused);
            if (current != null) {
                o.add("current", current.toJson(nowMs));
            } else {
                o.add("current", null);
            }
            o.addProperty("pendingCount", pendingSize);
            o.add("pending", buildPendingJsonArrayLocked(nowMs));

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

            o.add("history", buildHistoryJsonArrayLocked(cappedHist, nowMs));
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
            o.addProperty("uuid", companionIdStr);
            o.addProperty("name", companionName == null ? "" : companionName);
            o.addProperty("dimension", dimension == null ? "" : dimension);
            o.addProperty("behaviorMode", behaviorMode == null ? "IDLE" : behaviorMode);
            o.addProperty("statusText", entityStatusText == null ? "" : entityStatusText);
            o.addProperty("activeTask", entityActiveTask == null ? "" : entityActiveTask);
            o.addProperty("paused", paused);
            boolean active = current != null || pendingSize > 0;
            o.addProperty("hasActiveTask", active);
            o.addProperty("idle", !active && ("IDLE".equalsIgnoreCase(behaviorMode) || "STAY".equalsIgnoreCase(behaviorMode)));

            if (current != null) {
                o.add("current", current.toJson(nowMs));
            } else {
                o.add("current", null);
            }

            o.addProperty("queuedCount", pendingSize);
            o.addProperty("pendingCount", pendingSize);
            o.add("queued", buildPendingJsonArrayLocked(nowMs));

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

            o.add("history", buildHistoryJsonArrayLocked(cappedHist, nowMs));
            return o;
        }
    }

    // ---- O(1) Priority Bucket Internals (all require synchronized (lock)) ----

    private void addPendingLocked(Entry e) {
        int p = e.priority;
        e.prevInBucket = null;
        e.nextInBucket = null;
        e.inPending = true;
        if (p >= 0 && p < FAST_PRIORITY_BUCKETS) {
            if (fastHeads == null) {
                fastHeads = new Entry[FAST_PRIORITY_BUCKETS];
                fastTails = new Entry[FAST_PRIORITY_BUCKETS];
            }
            Entry tail = fastTails[p];
            if (tail == null) {
                fastHeads[p] = e;
                fastTails[p] = e;
                fastMask |= (1L << p);
            } else {
                tail.nextInBucket = e;
                e.prevInBucket = tail;
                fastTails[p] = e;
            }
        } else if (p >= FAST_PRIORITY_BUCKETS) {
            if (highOverflow == null) {
                highOverflow = new TreeMap<>();
            }
            appendOverflowLocked(highOverflow, p, e);
        } else {
            if (lowOverflow == null) {
                lowOverflow = new TreeMap<>();
            }
            appendOverflowLocked(lowOverflow, p, e);
        }
        pendingSize++;
    }

    private static void appendOverflowLocked(TreeMap<Integer, PriorityBucket> map, int p, Entry e) {
        PriorityBucket b = map.get(p);
        if (b == null) {
            b = new PriorityBucket();
            b.head = e;
            b.tail = e;
            map.put(p, b);
        } else {
            b.tail.nextInBucket = e;
            e.prevInBucket = b.tail;
            b.tail = e;
        }
    }

    private Entry peekHighestPendingLocked() {
        if (pendingSize == 0) {
            return null;
        }
        if (highOverflow != null && !highOverflow.isEmpty()) {
            return highOverflow.lastEntry().getValue().head;
        }
        if (fastMask != 0L) {
            int p = 63 - Long.numberOfLeadingZeros(fastMask);
            return fastHeads[p];
        }
        if (lowOverflow != null && !lowOverflow.isEmpty()) {
            return lowOverflow.lastEntry().getValue().head;
        }
        return null;
    }

    private Entry pollHighestPendingLocked() {
        if (pendingSize == 0) {
            return null;
        }
        if (highOverflow != null && !highOverflow.isEmpty()) {
            Map.Entry<Integer, PriorityBucket> top = highOverflow.lastEntry();
            Entry e = unlinkHeadOverflowLocked(highOverflow, top.getKey(), top.getValue());
            pendingSize--;
            return e;
        }
        if (fastMask != 0L) {
            int p = 63 - Long.numberOfLeadingZeros(fastMask);
            Entry e = fastHeads[p];
            Entry next = e.nextInBucket;
            e.prevInBucket = null;
            e.nextInBucket = null;
            e.inPending = false;
            fastHeads[p] = next;
            if (next == null) {
                fastTails[p] = null;
                fastMask &= ~(1L << p);
            } else {
                next.prevInBucket = null;
            }
            pendingSize--;
            return e;
        }
        if (lowOverflow != null && !lowOverflow.isEmpty()) {
            Map.Entry<Integer, PriorityBucket> top = lowOverflow.lastEntry();
            Entry e = unlinkHeadOverflowLocked(lowOverflow, top.getKey(), top.getValue());
            pendingSize--;
            return e;
        }
        return null;
    }

    private Entry dropLowestPriorityPendingLocked() {
        if (pendingSize == 0) {
            return null;
        }
        if (lowOverflow != null && !lowOverflow.isEmpty()) {
            Map.Entry<Integer, PriorityBucket> bot = lowOverflow.firstEntry();
            Entry e = unlinkTailOverflowLocked(lowOverflow, bot.getKey(), bot.getValue());
            pendingSize--;
            return e;
        }
        if (fastMask != 0L) {
            int p = Long.numberOfTrailingZeros(fastMask);
            Entry e = fastTails[p];
            Entry prev = e.prevInBucket;
            e.prevInBucket = null;
            e.nextInBucket = null;
            e.inPending = false;
            fastTails[p] = prev;
            if (prev == null) {
                fastHeads[p] = null;
                fastMask &= ~(1L << p);
            } else {
                prev.nextInBucket = null;
            }
            pendingSize--;
            return e;
        }
        if (highOverflow != null && !highOverflow.isEmpty()) {
            Map.Entry<Integer, PriorityBucket> bot = highOverflow.firstEntry();
            Entry e = unlinkTailOverflowLocked(highOverflow, bot.getKey(), bot.getValue());
            pendingSize--;
            return e;
        }
        return null;
    }

    private static Entry unlinkHeadOverflowLocked(TreeMap<Integer, PriorityBucket> map, Integer key, PriorityBucket b) {
        Entry e = b.head;
        Entry next = e.nextInBucket;
        e.prevInBucket = null;
        e.nextInBucket = null;
        e.inPending = false;
        b.head = next;
        if (next == null) {
            b.tail = null;
            map.remove(key);
        } else {
            next.prevInBucket = null;
        }
        return e;
    }

    private static Entry unlinkTailOverflowLocked(TreeMap<Integer, PriorityBucket> map, Integer key, PriorityBucket b) {
        Entry e = b.tail;
        Entry prev = e.prevInBucket;
        e.prevInBucket = null;
        e.nextInBucket = null;
        e.inPending = false;
        b.tail = prev;
        if (prev == null) {
            b.head = null;
            map.remove(key);
        } else {
            prev.nextInBucket = null;
        }
        return e;
    }

    private boolean removePendingLocked(Entry e) {
        if (e == null || !e.inPending) {
            return false;
        }
        int p = e.priority;
        Entry prev = e.prevInBucket;
        Entry next = e.nextInBucket;
        e.prevInBucket = null;
        e.nextInBucket = null;
        e.inPending = false;
        if (p >= 0 && p < FAST_PRIORITY_BUCKETS) {
            if (prev != null) {
                prev.nextInBucket = next;
            } else {
                fastHeads[p] = next;
            }
            if (next != null) {
                next.prevInBucket = prev;
            } else {
                fastTails[p] = prev;
            }
            if (fastHeads[p] == null) {
                fastMask &= ~(1L << p);
            }
        } else {
            TreeMap<Integer, PriorityBucket> map = p >= FAST_PRIORITY_BUCKETS ? highOverflow : lowOverflow;
            PriorityBucket b = map != null ? map.get(p) : null;
            if (b != null) {
                if (prev != null) {
                    prev.nextInBucket = next;
                } else {
                    b.head = next;
                }
                if (next != null) {
                    next.prevInBucket = prev;
                } else {
                    b.tail = prev;
                }
                if (b.head == null) {
                    map.remove(p);
                }
            }
        }
        pendingSize--;
        return true;
    }

    private Entry findPendingByIdLocked(String taskId) {
        if (highOverflow != null && !highOverflow.isEmpty()) {
            for (PriorityBucket b : highOverflow.values()) {
                for (Entry e = b.head; e != null; e = e.nextInBucket) {
                    if (taskId.equals(e.id)) {
                        return e;
                    }
                }
            }
        }
        long mask = fastMask;
        while (mask != 0L) {
            int p = 63 - Long.numberOfLeadingZeros(mask);
            mask ^= (1L << p);
            for (Entry e = fastHeads[p]; e != null; e = e.nextInBucket) {
                if (taskId.equals(e.id)) {
                    return e;
                }
            }
        }
        if (lowOverflow != null && !lowOverflow.isEmpty()) {
            for (PriorityBucket b : lowOverflow.values()) {
                for (Entry e = b.head; e != null; e = e.nextInBucket) {
                    if (taskId.equals(e.id)) {
                        return e;
                    }
                }
            }
        }
        return null;
    }

    private List<Entry> collectPendingByTypeLocked(String needle) {
        List<Entry> matched = null;
        if (highOverflow != null && !highOverflow.isEmpty()) {
            for (PriorityBucket b : highOverflow.descendingMap().values()) {
                for (Entry e = b.head; e != null; e = e.nextInBucket) {
                    if (needle.equals(e.type)) {
                        if (matched == null) {
                            matched = new ArrayList<>(4);
                        }
                        matched.add(e);
                    }
                }
            }
        }
        long mask = fastMask;
        while (mask != 0L) {
            int p = 63 - Long.numberOfLeadingZeros(mask);
            mask ^= (1L << p);
            for (Entry e = fastHeads[p]; e != null; e = e.nextInBucket) {
                if (needle.equals(e.type)) {
                    if (matched == null) {
                        matched = new ArrayList<>(4);
                    }
                    matched.add(e);
                }
            }
        }
        if (lowOverflow != null && !lowOverflow.isEmpty()) {
            for (PriorityBucket b : lowOverflow.descendingMap().values()) {
                for (Entry e = b.head; e != null; e = e.nextInBucket) {
                    if (needle.equals(e.type)) {
                        if (matched == null) {
                            matched = new ArrayList<>(4);
                        }
                        matched.add(e);
                    }
                }
            }
        }
        return matched;
    }

    private JsonArray buildPendingJsonArrayLocked(long nowMs) {
        JsonArray arr = new JsonArray();
        if (pendingSize == 0) {
            return arr;
        }
        if (highOverflow != null && !highOverflow.isEmpty()) {
            for (PriorityBucket b : highOverflow.descendingMap().values()) {
                for (Entry e = b.head; e != null; e = e.nextInBucket) {
                    arr.add(e.toJson(nowMs));
                }
            }
        }
        long mask = fastMask;
        while (mask != 0L) {
            int p = 63 - Long.numberOfLeadingZeros(mask);
            mask ^= (1L << p);
            for (Entry e = fastHeads[p]; e != null; e = e.nextInBucket) {
                arr.add(e.toJson(nowMs));
            }
        }
        if (lowOverflow != null && !lowOverflow.isEmpty()) {
            for (PriorityBucket b : lowOverflow.descendingMap().values()) {
                for (Entry e = b.head; e != null; e = e.nextInBucket) {
                    arr.add(e.toJson(nowMs));
                }
            }
        }
        return arr;
    }

    private JsonArray buildHistoryJsonArrayLocked(int cappedHist, long nowMs) {
        JsonArray histArr = new JsonArray();
        int size = history.size();
        if (size == 0) {
            return histArr;
        }
        int skip = Math.max(0, size - cappedHist);
        int idx = 0;
        for (TaskSnapshot snap : history) {
            if (idx++ >= skip) {
                histArr.add(snap.toJson(nowMs));
            }
        }
        return histArr;
    }

    private void addEventLocked(TaskEvent event) {
        pendingEvents.add(event);
        hasPendingEvents = true;
    }

    private static boolean claimCancelCallbackLocked(Entry entry) {
        if (entry == null || entry.cancelInvoked) {
            return false;
        }
        entry.cancelInvoked = true;
        return true;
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

    private static void invokeCancelCallback(Entry entry) {
        if (entry == null) {
            return;
        }
        try {
            entry.executor.onCancel();
        } catch (Exception | LinkageError t) {
            LOG.warn("[oalgomind] Task onCancel failed for {}: {}", entry.id, t.toString());
        }
    }

    private static void invokeCancelCallbacks(Entry single, List<Entry> multiple) {
        if (single != null) {
            invokeCancelCallback(single);
        }
        if (multiple != null) {
            for (int i = 0, n = multiple.size(); i < n; i++) {
                invokeCancelCallback(multiple.get(i));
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
