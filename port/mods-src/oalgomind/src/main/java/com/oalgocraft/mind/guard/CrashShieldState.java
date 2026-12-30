package com.oalgocraft.mind.guard;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.IntSupplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Thread-safe Crash Shield registry and deduplicated ring buffer.
 * Captures UI / BlockEntityRenderer exceptions caught by guard mixins, logs throttled diagnostics,
 * publishes structured alerts to the {@code errors} SSE topic, and exposes {@code errors.*} RPCs.
 *
 * <p>Intentionally has zero Minecraft class imports so it stays unit-testable outside the game runtime.
 */
public final class CrashShieldState {
    public static final Logger LOG = LoggerFactory.getLogger("oalgomind.crash_shield");
    public static final String TOPIC_ERRORS = "errors";
    public static final String SYS_PROP_MAX_ENTRIES = "oalgomind.crashShield.maxEntries";
    public static final String SYS_PROP_SCREEN_CLOSE_THRESHOLD = "oalgomind.crashShield.screenCloseThreshold";

    private static final int DEFAULT_MAX_ENTRIES = 256;
    private static final int MIN_MAX_ENTRIES = 16;
    private static final int MAX_MAX_ENTRIES = 4096;
    private static final int DEFAULT_SCREEN_CLOSE_THRESHOLD = 3;
    private static final long SCREEN_FAIL_WINDOW_MS = 5_000L;
    private static final long PUBLISH_THROTTLE_MS = 5_000L;
    private static final int MAX_MESSAGE_CHARS = 512;
    private static final int MAX_STACKTRACE_CHARS = 4096;
    private static final int DEFAULT_RECENT_LIMIT = 50;
    private static final int MAX_RECENT_LIMIT = 500;
    private static final String REPORTED_EXCEPTION_CLASS = "net.minecraft.ReportedException";

    private static final Set<String> IGNORED_ROOT_PACKAGES = Set.of(
            "java", "javax", "jdk", "sun", "com.sun",
            "org.spongepowered", "com.llamalad7", "io.github.llamalad7",
            "net.minecraft", "com.mojang", "net.neoforged",
            "com.oalgocraft.mind", "com.oalgocraft.playtest", "org.slf4j",
            "org.apache", "com.google", "io.netty", "it.unimi", "org.lwjgl", "org.joml"
    );

    private static final Set<String> GENERIC_PACKAGE_SEGMENTS = Set.of(
            "com", "net", "org", "io", "dev", "me", "de", "fr", "uk", "gg", "tv", "cc",
            "github", "gitlab", "mod", "mods", "minecraft", "mc", "forge", "neoforge",
            "neoforged", "fabric", "client", "common", "server", "api", "core", "util",
            "utils", "gui", "screen", "screens", "render", "renderer", "renderers",
            "blockentity", "mixin", "mixins", "internal", "impl", "example"
    );

    private static final ThreadLocal<Boolean> IN_RECORD = new ThreadLocal<>();

    private static final CrashShieldState INSTANCE = new CrashShieldState(resolveMaxEntries(), resolveScreenCloseThreshold());

    public record ErrorRecord(
            long seq,
            String signature,
            String sourceClass,
            String sourceMethod,
            String modHint,
            String exceptionClass,
            String message,
            String stacktrace,
            String detail,
            long count,
            long firstTimestampMs,
            long timestampMs
    ) {
        public JsonObject toJson(boolean includeStacktrace) {
            JsonObject o = new JsonObject();
            o.addProperty("seq", seq);
            o.addProperty("signature", signature);
            o.addProperty("class", sourceClass);
            o.addProperty("method", sourceMethod);
            o.addProperty("modHint", modHint);
            o.addProperty("exception", exceptionClass);
            o.addProperty("message", message);
            if (includeStacktrace) {
                o.addProperty("stacktrace", stacktrace);
            }
            if (detail != null && !detail.isEmpty()) {
                o.addProperty("detail", detail);
            }
            o.addProperty("count", count);
            o.addProperty("firstTs", firstTimestampMs);
            o.addProperty("ts", timestampMs);
            return o;
        }
    }

    private static final class MutableEntry {
        final String signature;
        final String sourceClass;
        final String sourceMethod;
        final String modHint;
        final String exceptionClass;
        final String message;
        final String stacktrace;
        final String detail;
        final long firstTimestampMs;
        long seq;
        long count;
        long timestampMs;
        long lastPublishedMs;

        MutableEntry(
                long seq,
                String signature,
                String sourceClass,
                String sourceMethod,
                String modHint,
                String exceptionClass,
                String message,
                String stacktrace,
                String detail,
                long nowMs
        ) {
            this.seq = seq;
            this.signature = signature;
            this.sourceClass = sourceClass;
            this.sourceMethod = sourceMethod;
            this.modHint = modHint;
            this.exceptionClass = exceptionClass;
            this.message = message;
            this.stacktrace = stacktrace;
            this.detail = detail;
            this.firstTimestampMs = nowMs;
            this.timestampMs = nowMs;
            this.count = 1L;
            this.lastPublishedMs = 0L;
        }

        ErrorRecord snapshot() {
            return new ErrorRecord(
                    seq,
                    signature,
                    sourceClass,
                    sourceMethod,
                    modHint,
                    exceptionClass,
                    message,
                    stacktrace,
                    detail,
                    count,
                    firstTimestampMs,
                    timestampMs
            );
        }
    }

    private volatile int maxEntries;
    private final int screenCloseThreshold;
    private final Object bufferLock = new Object();
    private final LinkedHashMap<String, MutableEntry> entries = new LinkedHashMap<>();
    private final AtomicLong seqGen = new AtomicLong(0L);
    private final AtomicLong totalCaught = new AtomicLong(0L);
    private final AtomicLong totalUnique = new AtomicLong(0L);
    private final Map<String, AtomicLong> byMod = new ConcurrentHashMap<>();
    private final Map<String, AtomicLong> byMethod = new ConcurrentHashMap<>();

    private final Object screenFailLock = new Object();
    private WeakReference<Object> lastFailedScreen = new WeakReference<>(null);
    private int lastScreenFailCount;
    private long lastScreenFailMs;

    public CrashShieldState(int maxEntries, int screenCloseThreshold) {
        this.maxEntries = Math.max(MIN_MAX_ENTRIES, Math.min(MAX_MAX_ENTRIES, maxEntries));
        this.screenCloseThreshold = Math.max(0, screenCloseThreshold);
        registerRpcs();
    }

    public static CrashShieldState get() {
        return INSTANCE;
    }

    /**
     * Explicit idempotent bootstrap hook (safe to call from mod init or after {@code MindContext.resetForTests()}).
     */
    public CrashShieldState registerRpcs() {
        MindContext ctx = MindContext.get();
        ctx.registerService(CrashShieldState.class, this);
        ctx.registerRpc("errors.recent", this::rpcRecent);
        ctx.registerRpc("errors.stats", this::rpcStats);
        ctx.registerRpc("errors.clear", this::rpcClear);
        return this;
    }

    /** Updates the bounded entry capacity (clamped) and trims excess oldest entries if lowered. */
    public void setMaxEntries(int maxEntries) {
        int clamped = Math.max(MIN_MAX_ENTRIES, Math.min(MAX_MAX_ENTRIES, maxEntries));
        synchronized (bufferLock) {
            this.maxEntries = clamped;
            while (entries.size() > clamped) {
                var it = entries.entrySet().iterator();
                it.next();
                it.remove();
            }
        }
    }

    /**
     * Returns {@code true} for JVM-level {@link VirtualMachineError}s other than {@link StackOverflowError}.
     * Fatal errors must never be swallowed by Crash Shield catch blocks.
     */
    public static boolean isFatalError(Throwable t) {
        Throwable cur = t;
        for (int depth = 0; cur != null && depth < 16; depth++) {
            if (cur instanceof VirtualMachineError && !(cur instanceof StackOverflowError)) {
                return true;
            }
            cur = cur.getCause();
        }
        return false;
    }

    public static void rethrowIfFatal(Throwable t) {
        if (t instanceof VirtualMachineError vme && !(vme instanceof StackOverflowError)) {
            throw vme;
        }
        if (isFatalError(t)) {
            if (t instanceof Error err) {
                throw err;
            }
            if (t instanceof RuntimeException re) {
                throw re;
            }
            throw new Error("Wrapped fatal JVM error", t);
        }
    }

    /**
     * Unwinds any leaked pose stack frames pushed above {@code savedDepth} when a guarded render
     * call throws. Does nothing if {@code savedDepth < 0} or current depth is already at or below
     * {@code savedDepth}. Bounded by the initial excess so a faulty {@code popAction} cannot loop.
     *
     * @return number of pop actions executed
     */
    public static int unwindDepth(int savedDepth, IntSupplier currentDepth, Runnable popAction) {
        if (savedDepth < 0 || currentDepth == null || popAction == null) {
            return 0;
        }
        int initial = currentDepth.getAsInt();
        if (initial <= savedDepth) {
            return 0;
        }
        int maxPops = initial - savedDepth;
        int popped = 0;
        while (popped < maxPops && currentDepth.getAsInt() > savedDepth) {
            popAction.run();
            popped++;
        }
        return popped;
    }

    public static Throwable unwrapReported(Throwable throwable) {
        Throwable cur = throwable;
        for (int depth = 0; cur != null && depth < 8; depth++) {
            if (REPORTED_EXCEPTION_CLASS.equals(cur.getClass().getName()) && cur.getCause() != null) {
                cur = cur.getCause();
            } else {
                break;
            }
        }
        return cur;
    }

    /**
     * Records a caught exception, deduplicated by {@code sourceClass|sourceMethod|exceptionClass|topFrame}.
     * Publishes to {@code MindContext.get().publish("errors", "ERROR", ...)} on first hit and throttled repeats.
     */
    public ErrorRecord record(
            String sourceClass,
            String sourceMethod,
            String explicitModHint,
            String detail,
            Throwable throwable
    ) {
        if (Boolean.TRUE.equals(IN_RECORD.get())) {
            return null;
        }
        IN_RECORD.set(Boolean.TRUE);
        try {
            Throwable effective = unwrapReported(throwable);
            String safeClass = sanitize(sourceClass, "unknown");
            String safeMethod = sanitize(sourceMethod, "unknown");
            String excClass = effective != null ? effective.getClass().getName() : "UnknownThrowable";
            String message = truncate(effective != null && effective.getMessage() != null ? effective.getMessage() : "", MAX_MESSAGE_CHARS);
            String stacktrace = formatStacktrace(effective);
            String topFrame = extractTopFrame(effective);
            String modHint = inferModHint(explicitModHint, safeClass, effective);
            String safeDetail = truncate(detail != null ? detail : "", 256);
            String signature = safeClass + "|" + safeMethod + "|" + excClass + "|" + topFrame;
            long nowMs = System.currentTimeMillis();
            long seq = seqGen.incrementAndGet();

            ErrorRecord snapshot;
            boolean shouldPublish;
            boolean isFirst;
            synchronized (bufferLock) {
                MutableEntry existing = entries.remove(signature);
                if (existing != null) {
                    existing.count++;
                    existing.seq = seq;
                    existing.timestampMs = nowMs;
                    isFirst = false;
                    shouldPublish = shouldNotify(existing.count, existing.lastPublishedMs, nowMs);
                    if (shouldPublish) {
                        existing.lastPublishedMs = nowMs;
                    }
                    entries.put(signature, existing);
                    snapshot = existing.snapshot();
                } else {
                    MutableEntry created = new MutableEntry(
                            seq,
                            signature,
                            safeClass,
                            safeMethod,
                            modHint,
                            excClass,
                            message,
                            stacktrace,
                            safeDetail,
                            nowMs
                    );
                    created.lastPublishedMs = nowMs;
                    isFirst = true;
                    shouldPublish = true;
                    entries.put(signature, created);
                    totalUnique.incrementAndGet();
                    while (entries.size() > maxEntries) {
                        var it = entries.entrySet().iterator();
                        it.next();
                        it.remove();
                    }
                    snapshot = created.snapshot();
                }
            }

            totalCaught.incrementAndGet();
            byMod.computeIfAbsent(modHint, k -> new AtomicLong()).incrementAndGet();
            byMethod.computeIfAbsent(safeMethod, k -> new AtomicLong()).incrementAndGet();

            if (shouldPublish) {
                emitLogAndEvent(snapshot, isFirst);
            }
            return snapshot;
        } catch (Throwable internal) {
            rethrowIfFatal(internal);
            return null;
        } finally {
            IN_RECORD.remove();
        }
    }

    /**
     * Tracks repeated failures on the same {@code Screen} instance inside a short time window.
     * Returns {@code true} once the threshold is reached so the caller can dismiss the broken screen
     * and keep the autonomous loop moving.
     */
    public boolean shouldCloseScreen(Object screen) {
        if (screen == null || screenCloseThreshold <= 0) {
            return false;
        }
        long nowMs = System.currentTimeMillis();
        synchronized (screenFailLock) {
            Object prev = lastFailedScreen.get();
            if (prev == screen && (nowMs - lastScreenFailMs) <= SCREEN_FAIL_WINDOW_MS) {
                lastScreenFailCount++;
            } else {
                lastFailedScreen = new WeakReference<>(screen);
                lastScreenFailCount = 1;
            }
            lastScreenFailMs = nowMs;
            if (lastScreenFailCount >= screenCloseThreshold) {
                lastFailedScreen = new WeakReference<>(null);
                lastScreenFailCount = 0;
                return true;
            }
            return false;
        }
    }

    public List<ErrorRecord> recent(long sinceSeq, int limit, String modFilter) {
        int clampedLimit = Math.max(1, Math.min(MAX_RECENT_LIMIT, limit <= 0 ? DEFAULT_RECENT_LIMIT : limit));
        String normMod = modFilter != null && !modFilter.isBlank() ? modFilter.trim().toLowerCase(Locale.ROOT) : null;
        List<ErrorRecord> result = new ArrayList<>();
        synchronized (bufferLock) {
            for (MutableEntry entry : entries.values()) {
                if (entry.seq <= sinceSeq) {
                    continue;
                }
                if (normMod != null && !entry.modHint.toLowerCase(Locale.ROOT).equals(normMod)) {
                    continue;
                }
                result.add(entry.snapshot());
            }
        }
        if (result.size() > clampedLimit) {
            return new ArrayList<>(result.subList(result.size() - clampedLimit, result.size()));
        }
        return result;
    }

    public int clear() {
        int removed;
        synchronized (bufferLock) {
            removed = entries.size();
            entries.clear();
        }
        totalCaught.set(0L);
        totalUnique.set(0L);
        byMod.clear();
        byMethod.clear();
        synchronized (screenFailLock) {
            lastFailedScreen = new WeakReference<>(null);
            lastScreenFailCount = 0;
            lastScreenFailMs = 0L;
        }
        return removed;
    }

    public long totalCaught() {
        return totalCaught.get();
    }

    public long totalUnique() {
        return totalUnique.get();
    }

    public int bufferedCount() {
        synchronized (bufferLock) {
            return entries.size();
        }
    }

    public long latestSeq() {
        return seqGen.get();
    }

    private void emitLogAndEvent(ErrorRecord record, boolean isFirst) {
        try {
            if (isFirst) {
                LOG.error("[crash-shield] Caught {} in {}.{} (mod={}, detail={}): {}",
                        record.exceptionClass(),
                        record.sourceClass(),
                        record.sourceMethod(),
                        record.modHint(),
                        record.detail(),
                        record.message());
            } else {
                LOG.warn("[crash-shield] Repeated ({}x) {} in {}.{} (mod={}): {}",
                        record.count(),
                        record.exceptionClass(),
                        record.sourceClass(),
                        record.sourceMethod(),
                        record.modHint(),
                        record.message());
            }
        } catch (Throwable ignored) {
            rethrowIfFatal(ignored);
        }
        try {
            MindContext.get().publish(TOPIC_ERRORS, "ERROR", record.toJson(true));
        } catch (Throwable ignored) {
            rethrowIfFatal(ignored);
        }
    }

    private JsonObject rpcRecent(JsonObject params) {
        long since = JsonUtil.getLong(params, "since", 0L);
        int limit = JsonUtil.getInt(params, "limit", DEFAULT_RECENT_LIMIT);
        String mod = JsonUtil.getString(params, "mod", null);
        boolean includeStack = JsonUtil.getBool(params, "includeStacktrace", true);

        List<ErrorRecord> rows = recent(since, limit, mod);
        JsonArray arr = new JsonArray();
        for (ErrorRecord r : rows) {
            arr.add(r.toJson(includeStack));
        }

        JsonObject out = JsonUtil.ok();
        out.add("errors", arr);
        out.addProperty("returned", rows.size());
        out.addProperty("bufferedCount", bufferedCount());
        out.addProperty("totalCaught", totalCaught.get());
        out.addProperty("uniqueCount", totalUnique.get());
        out.addProperty("latestSeq", seqGen.get());
        return out;
    }

    private JsonObject rpcStats(JsonObject params) {
        JsonObject out = JsonUtil.ok();
        out.addProperty("enabled", MindMixinPlugin.isCrashShieldEnabled());
        out.addProperty("totalCaught", totalCaught.get());
        out.addProperty("uniqueCount", totalUnique.get());
        out.addProperty("bufferedCount", bufferedCount());
        out.addProperty("maxEntries", maxEntries);
        out.addProperty("screenCloseThreshold", screenCloseThreshold);
        out.addProperty("latestSeq", seqGen.get());
        out.add("byMod", sortedCounts(byMod));
        out.add("byMethod", sortedCounts(byMethod));
        return out;
    }

    private JsonObject rpcClear(JsonObject params) {
        int cleared = clear();
        JsonObject out = JsonUtil.ok();
        out.addProperty("cleared", cleared);
        out.addProperty("latestSeq", seqGen.get());
        return out;
    }

    private static JsonObject sortedCounts(Map<String, AtomicLong> counts) {
        List<Map.Entry<String, AtomicLong>> list = new ArrayList<>(counts.entrySet());
        list.sort(Comparator.<Map.Entry<String, AtomicLong>>comparingLong(e -> e.getValue().get()).reversed()
                .thenComparing(Map.Entry::getKey));
        JsonObject obj = new JsonObject();
        for (Map.Entry<String, AtomicLong> e : list) {
            obj.addProperty(e.getKey(), e.getValue().get());
        }
        return obj;
    }

    static boolean shouldNotify(long count, long lastPublishedMs, long nowMs) {
        if (count <= 1L) {
            return true;
        }
        if ((nowMs - lastPublishedMs) >= PUBLISH_THROTTLE_MS) {
            return true;
        }
        return count == 10L || count == 100L || count == 1_000L || count == 10_000L || count == 100_000L;
    }

    public static String inferModHint(String explicitModHint, String className, Throwable throwable) {
        if (explicitModHint != null && !explicitModHint.isBlank()
                && !"minecraft".equals(explicitModHint) && !"unknown".equals(explicitModHint)) {
            return explicitModHint.trim();
        }
        if (throwable != null) {
            for (StackTraceElement el : throwable.getStackTrace()) {
                String guess = guessModFromClassName(el.getClassName());
                if (guess != null) {
                    return guess;
                }
            }
        }
        String fromClass = guessModFromClassName(className);
        if (fromClass != null) {
            return fromClass;
        }
        if (explicitModHint != null && !explicitModHint.isBlank()) {
            return explicitModHint.trim();
        }
        return "unknown";
    }

    static String guessModFromClassName(String className) {
        if (className == null || className.isBlank()) {
            return null;
        }
        for (String ignored : IGNORED_ROOT_PACKAGES) {
            if (className.equals(ignored) || className.startsWith(ignored + ".")) {
                return null;
            }
        }
        int lastDot = className.lastIndexOf('.');
        if (lastDot <= 0) {
            return null;
        }
        String[] parts = className.substring(0, lastDot).split("\\.");
        for (String part : parts) {
            String lower = part.toLowerCase(Locale.ROOT);
            if (lower.length() >= 3 && !GENERIC_PACKAGE_SEGMENTS.contains(lower)) {
                return lower;
            }
        }
        return parts[0].toLowerCase(Locale.ROOT);
    }

    private static String extractTopFrame(Throwable t) {
        if (t == null) {
            return "none";
        }
        StackTraceElement[] trace = t.getStackTrace();
        if (trace == null || trace.length == 0) {
            return "none";
        }
        StackTraceElement top = trace[0];
        return top.getClassName() + "." + top.getMethodName() + ":" + top.getLineNumber();
    }

    private static String formatStacktrace(Throwable t) {
        if (t == null) {
            return "";
        }
        StringWriter sw = new StringWriter(512);
        try (PrintWriter pw = new PrintWriter(sw)) {
            t.printStackTrace(pw);
        }
        return truncate(sw.toString(), MAX_STACKTRACE_CHARS);
    }

    private static String sanitize(String s, String fallback) {
        return (s == null || s.isBlank()) ? fallback : s.trim();
    }

    private static String truncate(String s, int maxChars) {
        if (s == null) {
            return "";
        }
        return s.length() <= maxChars ? s : s.substring(0, maxChars) + "...[truncated]";
    }

    private static int resolveMaxEntries() {
        String raw = System.getProperty(SYS_PROP_MAX_ENTRIES);
        if (raw == null || raw.isBlank()) {
            return DEFAULT_MAX_ENTRIES;
        }
        try {
            return Integer.parseInt(raw.trim());
        } catch (NumberFormatException e) {
            return DEFAULT_MAX_ENTRIES;
        }
    }

    private static int resolveScreenCloseThreshold() {
        String raw = System.getProperty(SYS_PROP_SCREEN_CLOSE_THRESHOLD);
        if (raw == null || raw.isBlank()) {
            return DEFAULT_SCREEN_CLOSE_THRESHOLD;
        }
        try {
            return Integer.parseInt(raw.trim());
        } catch (NumberFormatException e) {
            return DEFAULT_SCREEN_CLOSE_THRESHOLD;
        }
    }
}
