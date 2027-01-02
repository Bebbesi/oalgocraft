package com.oalgocraft.mind.core;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.client.Minecraft;

/**
 * Tick-driven manager for active and completed {@link MindTask} instances.
 * Thread-safe for concurrent RPC calls while {@link #tick(Minecraft)} runs on the client thread.
 */
public final class TaskManager {
    public static final int DEFAULT_MAX_HISTORY = 200;
    private static final int MAX_ERROR_TRACE_CHARS = 1500;
    private static final ActiveEntry[] EMPTY_ACTIVE = new ActiveEntry[0];

    private final MindContext context;
    private final int maxHistory;
    private final ConcurrentHashMap<String, ActiveEntry> active = new ConcurrentHashMap<>();
    private final Object activeLock = new Object();
    private volatile ActiveEntry[] activeSnapshot = EMPTY_ACTIVE;
    private final Object historyLock = new Object();
    private final LinkedHashMap<String, HistoryEntry> history;
    private volatile int historySize = 0;
    private final AtomicBoolean ticking = new AtomicBoolean(false);

    public TaskManager() {
        this(MindContext.get(), DEFAULT_MAX_HISTORY, true);
    }

    public TaskManager(int maxHistory) {
        this(MindContext.get(), maxHistory, true);
    }

    public TaskManager(MindContext context, int maxHistory, boolean registerInContext) {
        if (context == null) {
            throw new IllegalArgumentException("MindContext must not be null");
        }
        this.context = context;
        this.maxHistory = Math.max(1, maxHistory);
        int boundedCap = this.maxHistory;
        this.history = new LinkedHashMap<>(Math.min(boundedCap + 1, 64), 0.75f, false) {
            @Override
            protected boolean removeEldestEntry(Map.Entry<String, HistoryEntry> eldest) {
                return size() > boundedCap;
            }
        };
        if (registerInContext) {
            register();
        }
    }

    /** Registers this service and all {@code task.*} RPC handlers in the bound {@link MindContext}. */
    public void register() {
        context.registerService(TaskManager.class, this);
        context.registerRpc("task.list", this::rpcList);
        context.registerRpc("task.status", this::rpcStatus);
        context.registerRpc("task.cancel", this::rpcCancel);
        context.registerRpc("task.cancel_all", this::rpcCancelAll);
        context.registerRpc("task.clear_history", this::rpcClearHistory);
    }

    /** Submits a task without replacing existing tasks of the same type. */
    public String submit(MindTask task) {
        return submit(task, false);
    }

    /**
     * Submits a task for execution. If {@code replaceSameType} is true, active tasks with the same
     * {@link MindTask#type()} are cancelled first.
     */
    public String submit(MindTask task, boolean replaceSameType) {
        if (task == null) {
            throw new IllegalArgumentException("task must not be null");
        }
        String id = safeId(task);
        String type = safeType(task);

        if (replaceSameType) {
            cancelByType(type, id);
        }

        // Cancel and finalize any existing active task sharing the exact same id so it is not orphaned.
        ActiveEntry existingSameId = active.get(id);
        if (existingSameId != null) {
            cancelEntry(existingSameId, "Replaced by new task submission");
            if (!existingSameId.finalized.get()) {
                finalizeEntry(existingSameId, MindTask.Status.CANCELLED,
                        existingSameId.overrideError, System.currentTimeMillis(), "cancel");
            }
        }

        long now = System.currentTimeMillis();
        MindTask.Status initialStatus = safeStatus(task);
        ActiveEntry entry = new ActiveEntry(task, id, type, now, initialStatus);

        if (isTerminal(initialStatus)) {
            finalizeEntry(entry, initialStatus, safeError(task), now, eventNameForStatus(initialStatus));
            return id;
        }

        ActiveEntry replaced = putActive(id, entry);
        if (replaced != null && replaced != entry) {
            cancelEntry(replaced, "Replaced by new task submission");
            if (!replaced.finalized.get()) {
                finalizeEntry(replaced, MindTask.Status.CANCELLED,
                        replaced.overrideError, now, "cancel");
            }
        }

        String submitEvent = initialStatus == MindTask.Status.RUNNING ? "start" : "submitted";
        if (initialStatus == MindTask.Status.RUNNING) {
            entry.startedAtMs = now;
            entry.startEventEmitted.set(true);
        }
        if (context.hasEventSink()) {
            publishEventOwned(submitEvent, "INFO", buildSnapshot(entry, initialStatus, safeError(task), now));
        }
        return id;
    }

    /**
     * Advances all active tasks by one client tick. Each task executes inside an isolated
     * {@code try/catch (Throwable)} so a misbehaving task cannot crash the tick loop or starve others.
     * Zero-allocation when idle AND zero list/iterator copy when tasks are active.
     */
    public void tick(Minecraft mc) {
        ActiveEntry[] snapshot = activeSnapshot;
        if (snapshot.length == 0 || !ticking.compareAndSet(false, true)) {
            return;
        }
        try {
            snapshot = activeSnapshot;
            for (int i = 0, len = snapshot.length; i < len; i++) {
                ActiveEntry entry = snapshot[i];
                if (!entry.finalized.get()) {
                    tickSingle(entry, mc);
                }
            }
        } finally {
            ticking.set(false);
        }
    }

    private void tickSingle(ActiveEntry entry, Minecraft mc) {
        if (entry.cancelRequested.get()) {
            String reason = !entry.overrideError.isBlank() ? entry.overrideError : safeError(entry.task);
            finalizeEntry(entry, MindTask.Status.CANCELLED, reason, System.currentTimeMillis(), "cancel");
            return;
        }

        MindTask.Status before = safeStatus(entry.task);
        if (isTerminal(before)) {
            finalizeEntry(entry, before, safeError(entry.task), System.currentTimeMillis(), eventNameForStatus(before));
            return;
        }

        long startNow = 0L;
        if (entry.startedAtMs == 0L) {
            startNow = System.currentTimeMillis();
            entry.startedAtMs = startNow;
        }
        if (entry.startEventEmitted.compareAndSet(false, true) && context.hasEventSink()) {
            long ts = startNow != 0L ? startNow : System.currentTimeMillis();
            publishEventOwned("start", "INFO", buildSnapshot(entry, MindTask.Status.RUNNING, safeError(entry.task), ts));
        }

        entry.tickCount.incrementAndGet();
        try {
            entry.task.tick(mc);
        } catch (Throwable t) {
            String reason = formatThrowable(t);
            try {
                entry.task.cancel();
            } catch (Throwable ignored) {
                // Keep original failure reason.
            }
            finalizeEntry(entry, MindTask.Status.FAILED, reason, System.currentTimeMillis(), "fail");
            return;
        }

        // If cancelled and finalized concurrently during task.tick(mc), exit cleanly with zero work.
        if (entry.finalized.get()) {
            return;
        }

        MindTask.Status after = safeStatus(entry.task);
        entry.lastObservedStatus = after;

        if (entry.cancelRequested.get() || after == MindTask.Status.CANCELLED) {
            String reason = !entry.overrideError.isBlank() ? entry.overrideError : safeError(entry.task);
            finalizeEntry(entry, MindTask.Status.CANCELLED, reason, System.currentTimeMillis(), "cancel");
            return;
        }
        if (after == MindTask.Status.SUCCEEDED) {
            finalizeEntry(entry, MindTask.Status.SUCCEEDED, safeError(entry.task), System.currentTimeMillis(), "finish");
            return;
        }
        if (after == MindTask.Status.FAILED) {
            finalizeEntry(entry, MindTask.Status.FAILED, safeError(entry.task), System.currentTimeMillis(), "fail");
            return;
        }

        double progress = safeProgress(entry.task);
        int step = progressStep(progress);
        int prevStep = entry.lastProgressStep.get();
        if (step > prevStep && entry.lastProgressStep.compareAndSet(prevStep, step) && context.hasEventSink()) {
            JsonObject payload = buildSnapshot(entry, after, safeError(entry.task), System.currentTimeMillis());
            payload.addProperty("step", step);
            payload.addProperty("percent", step * 10);
            publishEventOwned("progress", "INFO", payload);
        }
    }

    /** Cooperatively cancels the active task matching {@code id}. Returns true if an active task was cancelled. */
    public boolean cancel(String id) {
        if (id == null || id.isBlank() || activeSnapshot.length == 0) {
            return false;
        }
        ActiveEntry entry = active.get(id);
        if (entry == null) {
            return false;
        }
        return cancelEntry(entry, "");
    }

    /** Cancels all active tasks and returns how many active tasks were signalled. */
    public int cancelAll() {
        return cancelByType(null, null);
    }

    /** Cancels all active tasks matching {@code type} (or all active tasks when {@code type} is null/blank). */
    public int cancelByType(String type) {
        return cancelByType(type, null);
    }

    private int cancelByType(String type, String excludeId) {
        ActiveEntry[] snap = activeSnapshot;
        if (snap.length == 0) {
            return 0;
        }
        boolean filterType = type != null && !type.isBlank();
        String reason = filterType ? ("Replaced or cancelled by type: " + type) : "";
        int count = 0;
        for (int i = 0, len = snap.length; i < len; i++) {
            ActiveEntry entry = snap[i];
            if (excludeId != null && excludeId.equals(entry.id)) {
                continue;
            }
            if (filterType && !type.equals(entry.type)) {
                continue;
            }
            if (cancelEntry(entry, reason)) {
                count++;
            }
        }
        return count;
    }

    private boolean cancelEntry(ActiveEntry entry, String reason) {
        if (entry.finalized.get()) {
            return false;
        }
        if (reason != null && !reason.isBlank() && entry.overrideError.isBlank()) {
            entry.overrideError = reason;
        }
        boolean firstRequest = entry.cancelRequested.compareAndSet(false, true);
        if (!firstRequest) {
            if (!entry.finalized.get()) {
                String err = !entry.overrideError.isBlank() ? entry.overrideError : safeError(entry.task);
                finalizeEntry(entry, MindTask.Status.CANCELLED, err, System.currentTimeMillis(), "cancel");
            }
            return false;
        }
        try {
            entry.task.cancel();
        } catch (Throwable t) {
            if (entry.overrideError.isBlank()) {
                entry.overrideError = "Cancel error: " + formatThrowable(t);
            }
        }

        // Crisp instant cancellation: immediately evict from active & finalize into history even
        // if a task implementation did not flip its own status() inside cancel().
        String err = !entry.overrideError.isBlank() ? entry.overrideError : safeError(entry.task);
        finalizeEntry(entry, MindTask.Status.CANCELLED, err, System.currentTimeMillis(), "cancel");
        return true;
    }

    /** Returns an active task or an immutable snapshot view of a completed task in bounded history. */
    public Optional<MindTask> get(String id) {
        if (id == null || id.isBlank()) {
            return Optional.empty();
        }
        ActiveEntry activeEntry = active.get(id);
        if (activeEntry != null) {
            return Optional.of(activeEntry.task);
        }
        synchronized (historyLock) {
            HistoryEntry hist = history.get(id);
            return hist != null ? Optional.of(hist.view) : Optional.empty();
        }
    }

    /** Returns a rich JSON snapshot of an active or historical task, if present. */
    public Optional<JsonObject> getSummary(String id) {
        if (id == null || id.isBlank()) {
            return Optional.empty();
        }
        ActiveEntry activeEntry = active.get(id);
        if (activeEntry != null) {
            long now = System.currentTimeMillis();
            MindTask.Status st = activeEntry.cancelRequested.get()
                    ? MindTask.Status.CANCELLED
                    : safeStatus(activeEntry.task);
            String err = !activeEntry.overrideError.isBlank()
                    ? activeEntry.overrideError
                    : safeError(activeEntry.task);
            return Optional.of(buildSnapshot(activeEntry, st, err, now));
        }
        synchronized (historyLock) {
            HistoryEntry hist = history.get(id);
            return hist != null ? Optional.of(hist.summary.deepCopy()) : Optional.empty();
        }
    }

    /** Lists active tasks and optionally completed history tasks (most recent completed last). */
    public List<MindTask> list(boolean includeDone) {
        ActiveEntry[] snap = activeSnapshot;
        int histEst = includeDone ? historySize : 0;
        if (snap.length == 0 && histEst == 0) {
            return List.of();
        }
        List<MindTask> out = new ArrayList<>(snap.length + histEst);
        for (int i = 0, len = snap.length; i < len; i++) {
            out.add(snap[i].task);
        }
        if (includeDone) {
            synchronized (historyLock) {
                for (HistoryEntry hist : history.values()) {
                    out.add(hist.view);
                }
            }
        }
        return out;
    }

    /** Lists rich JSON summaries for active tasks and optionally completed history tasks. */
    public List<JsonObject> listSummaries(boolean includeDone) {
        ActiveEntry[] snap = activeSnapshot;
        int histEst = includeDone ? historySize : 0;
        if (snap.length == 0 && histEst == 0) {
            return List.of();
        }
        long now = snap.length > 0 ? System.currentTimeMillis() : 0L;
        List<JsonObject> out = new ArrayList<>(snap.length + histEst);
        for (int i = 0, len = snap.length; i < len; i++) {
            ActiveEntry entry = snap[i];
            MindTask.Status st = entry.cancelRequested.get()
                    ? MindTask.Status.CANCELLED
                    : safeStatus(entry.task);
            String err = !entry.overrideError.isBlank()
                    ? entry.overrideError
                    : safeError(entry.task);
            out.add(buildSnapshot(entry, st, err, now));
        }
        if (includeDone) {
            synchronized (historyLock) {
                for (HistoryEntry hist : history.values()) {
                    out.add(hist.summary.deepCopy());
                }
            }
        }
        return out;
    }

    /** Removes all completed tasks from history without affecting active tasks. */
    public int clearHistory() {
        synchronized (historyLock) {
            int removed = history.size();
            history.clear();
            historySize = 0;
            return removed;
        }
    }

    public int activeCount() {
        return activeSnapshot.length;
    }

    public int historyCount() {
        return historySize;
    }

    public int maxHistory() {
        return maxHistory;
    }

    private ActiveEntry putActive(String id, ActiveEntry entry) {
        synchronized (activeLock) {
            ActiveEntry prev = active.put(id, entry);
            rebuildActiveSnapshotLocked();
            return prev;
        }
    }

    private boolean removeActive(String id, ActiveEntry entry) {
        synchronized (activeLock) {
            boolean removed = active.remove(id, entry);
            if (removed) {
                rebuildActiveSnapshotLocked();
            }
            return removed;
        }
    }

    private void rebuildActiveSnapshotLocked() {
        int size = active.size();
        activeSnapshot = size == 0 ? EMPTY_ACTIVE : active.values().toArray(new ActiveEntry[size]);
    }

    private void finalizeEntry(
            ActiveEntry entry,
            MindTask.Status finalStatus,
            String errorMessage,
            long now,
            String eventName) {
        if (!entry.finalized.compareAndSet(false, true)) {
            return;
        }
        removeActive(entry.id, entry);
        entry.finishedAtMs = now;
        entry.lastObservedStatus = finalStatus;
        String err = errorMessage != null ? errorMessage : "";
        double progress = finalStatus == MindTask.Status.SUCCEEDED ? 1.0 : safeProgress(entry.task);
        JsonObject resultCopy = safeResult(entry.task).deepCopy();

        JsonObject summary = buildSnapshot(entry, finalStatus, err, now, progress, resultCopy);
        SnapshotTaskView view = new SnapshotTaskView(entry.id, entry.type, finalStatus, progress, err, resultCopy);
        HistoryEntry hist = new HistoryEntry(entry.id, entry.type, finalStatus, summary, view);

        synchronized (historyLock) {
            history.remove(entry.id);
            history.put(entry.id, hist);
            historySize = history.size();
        }

        if (context.hasEventSink()) {
            String severity = switch (finalStatus) {
                case FAILED -> "ERROR";
                case CANCELLED -> "WARN";
                default -> "INFO";
            };
            publishEventOwned(eventName, severity, summary.deepCopy());
        }
    }

    private JsonObject buildSnapshot(ActiveEntry entry, MindTask.Status status, String error, long now) {
        return buildSnapshot(entry, status, error, now, safeProgress(entry.task), safeResult(entry.task));
    }

    private JsonObject buildSnapshot(
            ActiveEntry entry,
            MindTask.Status status,
            String error,
            long now,
            double progress,
            JsonObject result) {
        JsonObject o = new JsonObject();
        o.addProperty("id", entry.id);
        o.addProperty("type", entry.type);
        o.addProperty("status", status.name());
        o.addProperty("progress", progress);
        o.addProperty("ticks", entry.tickCount.get());
        o.addProperty("submittedAtMs", entry.submittedAtMs);
        o.addProperty("startedAtMs", entry.startedAtMs);
        o.addProperty("finishedAtMs", entry.finishedAtMs);
        long refEnd = entry.finishedAtMs > 0L ? entry.finishedAtMs : now;
        long refStart = entry.startedAtMs > 0L ? entry.startedAtMs : entry.submittedAtMs;
        o.addProperty("durationMs", Math.max(0L, refEnd - refStart));
        o.addProperty("error", error != null ? error : "");
        o.add("result", result != null ? result : new JsonObject());
        return o;
    }

    private void publishEventOwned(String eventName, String severity, JsonObject ownedPayload) {
        ownedPayload.addProperty("event", eventName);
        try {
            context.publish("task", severity, ownedPayload);
        } catch (Throwable ignored) {
            // Event sink failures must never break task scheduling.
        }
    }

    private JsonObject rpcList(JsonObject params) {
        boolean includeDone = JsonUtil.getBool(params, "includeDone", true);
        String typeFilter = JsonUtil.getString(params, "type", "").trim();
        String statusFilter = JsonUtil.getString(params, "status", "").trim().toUpperCase(Locale.ROOT);
        int limit = Math.max(0, JsonUtil.getInt(params, "limit", 0));

        boolean filterType = !typeFilter.isEmpty();
        boolean filterStatus = !statusFilter.isEmpty();
        JsonArray arr = new JsonArray();

        ActiveEntry[] snap = activeSnapshot;
        long now = snap.length > 0 ? System.currentTimeMillis() : 0L;
        for (int i = 0, len = snap.length; i < len; i++) {
            if (limit > 0 && arr.size() >= limit) {
                break;
            }
            ActiveEntry entry = snap[i];
            if (filterType && !typeFilter.equals(entry.type)) {
                continue;
            }
            MindTask.Status st = entry.cancelRequested.get()
                    ? MindTask.Status.CANCELLED
                    : safeStatus(entry.task);
            if (filterStatus && !statusFilter.equals(st.name())) {
                continue;
            }
            String err = !entry.overrideError.isBlank()
                    ? entry.overrideError
                    : safeError(entry.task);
            arr.add(buildSnapshot(entry, st, err, now));
        }
        if (includeDone && (limit == 0 || arr.size() < limit)) {
            synchronized (historyLock) {
                for (HistoryEntry hist : history.values()) {
                    if (limit > 0 && arr.size() >= limit) {
                        break;
                    }
                    if (filterType && !typeFilter.equals(hist.type)) {
                        continue;
                    }
                    if (filterStatus && !statusFilter.equals(hist.status.name())) {
                        continue;
                    }
                    arr.add(hist.summary.deepCopy());
                }
            }
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("activeCount", activeCount());
        out.addProperty("historyCount", historyCount());
        out.addProperty("count", arr.size());
        out.add("tasks", arr);
        return out;
    }

    private JsonObject rpcStatus(JsonObject params) {
        String id = JsonUtil.getString(params, "id", "").trim();
        if (id.isEmpty()) {
            return JsonUtil.err("INVALID_PARAMS", "Missing required parameter: id");
        }
        Optional<JsonObject> summary = getSummary(id);
        if (summary.isEmpty()) {
            return JsonUtil.err("NOT_FOUND", "Task not found: " + id);
        }
        JsonObject out = JsonUtil.ok();
        out.add("task", summary.get());
        return out;
    }

    private JsonObject rpcCancel(JsonObject params) {
        String id = JsonUtil.getString(params, "id", "").trim();
        if (id.isEmpty()) {
            return JsonUtil.err("INVALID_PARAMS", "Missing required parameter: id");
        }
        boolean cancelled = cancel(id);
        Optional<JsonObject> summary = getSummary(id);
        if (summary.isEmpty() && !cancelled) {
            return JsonUtil.err("NOT_FOUND", "Task not found: " + id);
        }
        JsonObject out = JsonUtil.ok();
        out.addProperty("id", id);
        out.addProperty("cancelled", cancelled);
        out.addProperty("status", summary.map(s -> JsonUtil.getString(s, "status", "")).orElse("CANCELLED"));
        if (summary.isPresent()) {
            out.addProperty("alreadyDone", !cancelled);
            out.add("task", summary.get());
        }
        return out;
    }

    private JsonObject rpcCancelAll(JsonObject params) {
        String typeFilter = JsonUtil.getString(params, "type", "").trim();
        JsonArray ids = new JsonArray();
        boolean filterType = !typeFilter.isEmpty();
        ActiveEntry[] snap = activeSnapshot;
        String reason = filterType
                ? ("Cancelled by task.cancel_all (type=" + typeFilter + ")")
                : "Cancelled by task.cancel_all";
        for (int i = 0, len = snap.length; i < len; i++) {
            ActiveEntry entry = snap[i];
            if (filterType && !typeFilter.equals(entry.type)) {
                continue;
            }
            if (cancelEntry(entry, reason)) {
                ids.add(entry.id);
            }
        }
        JsonObject out = JsonUtil.ok();
        out.addProperty("cancelledCount", ids.size());
        out.add("cancelledIds", ids);
        if (filterType) {
            out.addProperty("type", typeFilter);
        }
        return out;
    }

    private JsonObject rpcClearHistory(JsonObject params) {
        int cleared = clearHistory();
        JsonObject out = JsonUtil.ok();
        out.addProperty("cleared", cleared);
        out.addProperty("historyCount", historyCount());
        return out;
    }

    private static boolean isTerminal(MindTask.Status status) {
        return status == MindTask.Status.SUCCEEDED
                || status == MindTask.Status.FAILED
                || status == MindTask.Status.CANCELLED;
    }

    private static String eventNameForStatus(MindTask.Status status) {
        return switch (status) {
            case SUCCEEDED -> "finish";
            case FAILED -> "fail";
            case CANCELLED -> "cancel";
            case RUNNING -> "start";
            case PENDING -> "submitted";
        };
    }

    private static String safeId(MindTask task) {
        String id = task.id();
        if (id == null || id.isBlank()) {
            throw new IllegalArgumentException("task.id() must not be null or blank");
        }
        return id;
    }

    private static String safeType(MindTask task) {
        try {
            String type = task.type();
            return (type == null || type.isBlank()) ? "unknown" : type;
        } catch (Throwable ignored) {
            return "unknown";
        }
    }

    private static MindTask.Status safeStatus(MindTask task) {
        try {
            MindTask.Status s = task.status();
            return s != null ? s : MindTask.Status.RUNNING;
        } catch (Throwable ignored) {
            return MindTask.Status.FAILED;
        }
    }

    private static double safeProgress(MindTask task) {
        try {
            double p = task.progress();
            if (Double.isNaN(p) || Double.isInfinite(p)) {
                return 0.0;
            }
            return Math.max(0.0, Math.min(1.0, p));
        } catch (Throwable ignored) {
            return 0.0;
        }
    }

    private static int progressStep(double progress) {
        return Math.max(0, Math.min(10, (int) Math.floor(progress * 10.0)));
    }

    private static String safeError(MindTask task) {
        try {
            String err = task.errorMessage();
            return err != null ? err : "";
        } catch (Throwable t) {
            return formatThrowable(t);
        }
    }

    private static JsonObject safeResult(MindTask task) {
        try {
            JsonObject res = task.resultJson();
            return res != null ? res : new JsonObject();
        } catch (Throwable t) {
            JsonObject fallback = new JsonObject();
            fallback.addProperty("resultError", formatThrowable(t));
            return fallback;
        }
    }

    private static String formatThrowable(Throwable t) {
        String msg = t.getMessage();
        String header = t.getClass().getSimpleName() + (msg != null && !msg.isBlank() ? ": " + msg : "");
        StringWriter sw = new StringWriter();
        t.printStackTrace(new PrintWriter(sw));
        String trace = sw.toString();
        if (trace.length() > MAX_ERROR_TRACE_CHARS) {
            trace = trace.substring(0, MAX_ERROR_TRACE_CHARS) + "...";
        }
        return header + "\n" + trace;
    }

    private static final class ActiveEntry {
        final MindTask task;
        final String id;
        final String type;
        final long submittedAtMs;
        final AtomicInteger tickCount = new AtomicInteger(0);
        final AtomicInteger lastProgressStep = new AtomicInteger(0);
        final AtomicBoolean startEventEmitted = new AtomicBoolean(false);
        final AtomicBoolean cancelRequested = new AtomicBoolean(false);
        final AtomicBoolean finalized = new AtomicBoolean(false);
        volatile long startedAtMs;
        volatile long finishedAtMs;
        volatile MindTask.Status lastObservedStatus;
        volatile String overrideError = "";

        ActiveEntry(MindTask task, String id, String type, long submittedAtMs, MindTask.Status initialStatus) {
            this.task = task;
            this.id = id;
            this.type = type;
            this.submittedAtMs = submittedAtMs;
            this.lastObservedStatus = initialStatus;
        }
    }

    private record HistoryEntry(
            String id,
            String type,
            MindTask.Status status,
            JsonObject summary,
            SnapshotTaskView view) {
    }

    /** Lightweight immutable view stored in bounded history to avoid retaining live task object graphs. */
    private static final class SnapshotTaskView implements MindTask {
        private final String id;
        private final String type;
        private final Status status;
        private final double progress;
        private final String error;
        private final JsonObject result;

        SnapshotTaskView(String id, String type, Status status, double progress, String error, JsonObject result) {
            this.id = id;
            this.type = type;
            this.status = status;
            this.progress = progress;
            this.error = error;
            this.result = result;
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
            return status;
        }

        @Override
        public double progress() {
            return progress;
        }

        @Override
        public void tick(Minecraft mc) {
            // Completed snapshot; no-op.
        }

        @Override
        public void cancel() {
            // Completed snapshot; no-op.
        }

        @Override
        public JsonObject resultJson() {
            return result.deepCopy();
        }

        @Override
        public String errorMessage() {
            return error;
        }
    }
}
