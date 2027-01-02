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
import java.util.IdentityHashMap;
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
 * Thread-safe Crash Shield registry, deduplicated ring buffer, and lock-free quarantine table.
 * Captures UI / BlockEntityRenderer exceptions caught by guard mixins, logs throttled diagnostics,
 * publishes structured alerts to the {@code errors} SSE topic, and exposes {@code errors.*} RPCs.
 *
 * <p>Hot-path design:
 * <ul>
 *   <li>A single {@code volatile boolean hasAnyQuarantined} gate short-circuits healthy render-loop
 *       checks in one branch ({@code < 5 ns}, {@code 0 B} allocated).</li>
 *   <li>When at least one target is quarantined, lookups hit an immutable, volatile-published
 *       open-addressed identity table (lock-free, {@code 0 B}, weak references for instances so
 *       closed screens and unloaded block entities are never pinned).</li>
 *   <li>Per-class and per-registry-key strings are cached via {@link ClassValue} and
 *       copy-on-write {@link IdentityHashMap} so render-loop and repeat-error paths avoid
 *       per-frame string/key allocations.</li>
 * </ul>
 *
 * <p>Intentionally has zero Minecraft class imports so it stays unit-testable outside the game runtime.
 */
public final class CrashShieldState {
    public static final Logger LOG = LoggerFactory.getLogger("oalgomind.crash_shield");
    public static final String TOPIC_ERRORS = "errors";
    public static final String SYS_PROP_MAX_ENTRIES = "oalgomind.crashShield.maxEntries";
    public static final String SYS_PROP_SCREEN_CLOSE_THRESHOLD = "oalgomind.crashShield.screenCloseThreshold";
    public static final String SYS_PROP_QUARANTINE_THRESHOLD = "oalgomind.crashShield.quarantineThreshold";
    public static final String SYS_PROP_QUARANTINE_DURATION_MS = "oalgomind.crashShield.quarantineDurationMs";

    /** Primitive stage discriminators for zero-allocation composite quarantine keys. */
    public static final long STAGE_SCREEN_BACKGROUND = 101L;
    public static final long STAGE_SCREEN_RENDER = 102L;
    public static final long STAGE_SCREEN_EVENT = 103L;
    public static final long STAGE_SCREEN_DEFERRED = 104L;
    public static final long STAGE_CONTAINER_LABELS = 201L;
    public static final long STAGE_CONTAINER_SLOTS = 202L;
    public static final long STAGE_CONTAINER_CONTENTS = 203L;
    public static final long STAGE_CONTAINER_EVENT = 204L;
    public static final long STAGE_CONTAINER_CARRIED = 205L;

    private static final int DEFAULT_MAX_ENTRIES = 256;
    private static final int MIN_MAX_ENTRIES = 16;
    private static final int MAX_MAX_ENTRIES = 4096;
    private static final int DEFAULT_SCREEN_CLOSE_THRESHOLD = 3;
    private static final int DEFAULT_QUARANTINE_THRESHOLD = 5;
    private static final long DEFAULT_QUARANTINE_DURATION_MS = 10_000L;
    private static final long QUARANTINE_FAIL_WINDOW_MS = 5_000L;
    private static final int MAX_QUARANTINED = 1024;
    private static final int MAX_FAILURE_STREAKS = 512;
    private static final long SCREEN_FAIL_WINDOW_MS = 5_000L;
    private static final long PUBLISH_THROTTLE_MS = 5_000L;
    private static final int MAX_MESSAGE_CHARS = 512;
    private static final int MAX_STACKTRACE_CHARS = 4096;
    private static final int DEFAULT_RECENT_LIMIT = 50;
    private static final int MAX_RECENT_LIMIT = 500;
    private static final String REPORTED_EXCEPTION_CLASS = "net.minecraft.ReportedException";
    private static final String DEFAULT_SCREEN_EVENT_STAGE = "screen.event.ScreenEvent";
    private static final String DEFAULT_CONTAINER_EVENT_STAGE = "container.event.ScreenEvent";
    private static final String NO_MOD_HINT = "";

    private static final String[] IGNORED_ROOT_PACKAGES = {
            "java", "javax", "jdk", "sun", "com.sun",
            "org.spongepowered", "com.llamalad7", "io.github.llamalad7",
            "net.minecraft", "com.mojang", "net.neoforged",
            "com.oalgocraft.mind", "com.oalgocraft.playtest", "org.slf4j",
            "org.apache", "com.google", "io.netty", "it.unimi", "org.lwjgl", "org.joml"
    };

    private static final Set<String> GENERIC_PACKAGE_SEGMENTS = Set.of(
            "com", "net", "org", "io", "dev", "me", "de", "fr", "uk", "gg", "tv", "cc",
            "github", "gitlab", "mod", "mods", "minecraft", "mc", "forge", "neoforge",
            "neoforged", "fabric", "client", "common", "server", "api", "core", "util",
            "utils", "gui", "screen", "screens", "render", "renderer", "renderers",
            "blockentity", "mixin", "mixins", "internal", "impl", "example"
    );

    private static final String[] MATRIX_POPPED_LABELS = buildPoppedLabels("matrixPopped=", 16);
    private static final String[] POSE_POPPED_LABELS = buildPoppedLabels("posePopped=", 16);

    private static final ClassValue<String> SCREEN_EVENT_STAGE_CACHE = new ClassValue<>() {
        @Override
        protected String computeValue(Class<?> type) {
            return "screen.event." + type.getSimpleName();
        }
    };

    private static final ClassValue<String> CONTAINER_EVENT_STAGE_CACHE = new ClassValue<>() {
        @Override
        protected String computeValue(Class<?> type) {
            return "container.event." + type.getSimpleName();
        }
    };

    private static final ClassValue<String> MOD_HINT_CLASS_CACHE = new ClassValue<>() {
        @Override
        protected String computeValue(Class<?> type) {
            String guess = guessModFromClassName(type.getName());
            return guess != null ? guess : NO_MOD_HINT;
        }
    };

    /**
     * Pre-cached registry metadata ({@code "be=ns:path"} / {@code "menu=ns:path"} + {@code modHint})
     * keyed by singleton registry object identity ({@code BlockEntityType}, {@code MenuType}) so
     * guard mixins never re-query registries or re-format {@code Identifier.toString()} on repeats.
     */
    public record CachedKeyMeta(String detailPrefix, String modHint) {
        public static final CachedKeyMeta EMPTY = new CachedKeyMeta("", null);
    }

    /**
     * Lock-free read, copy-on-write {@link IdentityHashMap} cache for small bounded singleton key
     * sets (e.g. {@code BlockEntityType} and {@code MenuType}). Readers never allocate or lock.
     */
    public static final class IdentityKeyCache {
        private static final int MAX_CACHED_KEYS = 1024;
        private final Object writeLock = new Object();
        private volatile IdentityHashMap<Object, CachedKeyMeta> snapshot = new IdentityHashMap<>(0);

        public CachedKeyMeta get(Object key) {
            if (key == null) {
                return null;
            }
            return snapshot.get(key);
        }

        public CachedKeyMeta putIfAbsent(Object key, CachedKeyMeta meta) {
            if (key == null || meta == null) {
                return meta;
            }
            CachedKeyMeta existing = snapshot.get(key);
            if (existing != null) {
                return existing;
            }
            synchronized (writeLock) {
                IdentityHashMap<Object, CachedKeyMeta> cur = snapshot;
                existing = cur.get(key);
                if (existing != null) {
                    return existing;
                }
                if (cur.size() >= MAX_CACHED_KEYS) {
                    return meta;
                }
                IdentityHashMap<Object, CachedKeyMeta> next = new IdentityHashMap<>(cur.size() + 4);
                next.putAll(cur);
                next.put(key, meta);
                snapshot = next;
                return meta;
            }
        }

        public void clear() {
            synchronized (writeLock) {
                snapshot = new IdentityHashMap<>(0);
            }
        }

        public int size() {
            return snapshot.size();
        }
    }

    public static final IdentityKeyCache BER_TYPE_CACHE = new IdentityKeyCache();
    public static final IdentityKeyCache MENU_TYPE_CACHE = new IdentityKeyCache();

    private static final ThreadLocal<Boolean> IN_RECORD = new ThreadLocal<>();

    private static final CrashShieldState INSTANCE = new CrashShieldState(
            resolveMaxEntries(),
            resolveScreenCloseThreshold(),
            resolveQuarantineThreshold(),
            resolveQuarantineDurationMs()
    );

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

    /** Immutable open-addressed identity hash table published via a single volatile field. */
    private static final class QuarantineTable {
        static final QuarantineTable EMPTY = new QuarantineTable(
                new Object[0], new long[0], new boolean[0], new long[0], 0
        );

        final Object[] keys;
        final long[] subKeys;
        final boolean[] hasExpiry;
        final long[] expireNs;
        final int mask;
        final int size;

        QuarantineTable(Object[] keys, long[] subKeys, boolean[] hasExpiry, long[] expireNs, int size) {
            this.keys = keys;
            this.subKeys = subKeys;
            this.hasExpiry = hasExpiry;
            this.expireNs = expireNs;
            this.mask = keys.length == 0 ? 0 : keys.length - 1;
            this.size = size;
        }
    }

    private static final class QuarantineEntry {
        final Object keyRef;
        final long subKey;
        boolean hasExpiry;
        long expireNs;

        QuarantineEntry(Object keyRef, long subKey, boolean hasExpiry, long expireNs) {
            this.keyRef = keyRef;
            this.subKey = subKey;
            this.hasExpiry = hasExpiry;
            this.expireNs = expireNs;
        }
    }

    private static final class FailureStreak {
        final Object keyRef;
        final long subKey;
        int count;
        long windowStartMs;

        FailureStreak(Object keyRef, long subKey, long nowMs) {
            this.keyRef = keyRef;
            this.subKey = subKey;
            this.count = 1;
            this.windowStartMs = nowMs;
        }
    }

    private volatile int maxEntries;
    private final int screenCloseThreshold;
    private final int quarantineThreshold;
    private final long quarantineDurationMs;
    private final Object bufferLock = new Object();
    private final LinkedHashMap<String, MutableEntry> entries = new LinkedHashMap<>(32, 0.75f, true);
    private final AtomicLong seqGen = new AtomicLong(0L);
    private final AtomicLong totalCaught = new AtomicLong(0L);
    private final AtomicLong totalUnique = new AtomicLong(0L);
    private final Map<String, AtomicLong> byMod = new ConcurrentHashMap<>();
    private final Map<String, AtomicLong> byMethod = new ConcurrentHashMap<>();

    private final Object screenFailLock = new Object();
    private WeakReference<Object> lastFailedScreen = new WeakReference<>(null);
    private int lastScreenFailCount;
    private long lastScreenFailMs;

    private volatile boolean hasAnyQuarantined;
    private volatile QuarantineTable quarantineTable = QuarantineTable.EMPTY;
    private final Object quarantineLock = new Object();
    private final List<QuarantineEntry> quarantineEntries = new ArrayList<>();
    private final List<FailureStreak> failureStreaks = new ArrayList<>();

    public CrashShieldState(int maxEntries, int screenCloseThreshold) {
        this(maxEntries, screenCloseThreshold, resolveQuarantineThreshold(), resolveQuarantineDurationMs());
    }

    public CrashShieldState(
            int maxEntries,
            int screenCloseThreshold,
            int quarantineThreshold,
            long quarantineDurationMs
    ) {
        this.maxEntries = Math.max(MIN_MAX_ENTRIES, Math.min(MAX_MAX_ENTRIES, maxEntries));
        this.screenCloseThreshold = Math.max(0, screenCloseThreshold);
        this.quarantineThreshold = Math.max(0, quarantineThreshold);
        this.quarantineDurationMs = Math.max(0L, quarantineDurationMs);
        registerRpcs();
    }

    public static CrashShieldState get() {
        return INSTANCE;
    }

    /**
     * Ultra-fast single-volatile-branch check against the global Crash Shield singleton.
     * Healthy render loops see {@code false} and return in one branch ({@code < 5 ns}, {@code 0 B}).
     */
    public static boolean hasAnyQuarantinedFast() {
        return INSTANCE.hasAnyQuarantined;
    }

    /** Returns {@code true} if at least one target is currently quarantined on this state instance. */
    public boolean hasAnyQuarantined() {
        return hasAnyQuarantined;
    }

    /**
     * Checks whether {@code target} (with default sub-key {@code 0L}) is currently quarantined.
     * Fast-paths to a single volatile boolean branch when no targets are quarantined.
     */
    public boolean isQuarantined(Object target) {
        if (!hasAnyQuarantined || target == null) {
            return false;
        }
        return isQuarantinedSlow(target, 0L);
    }

    /**
     * Checks whether the composite identity key {@code (target, subKey)} is currently quarantined.
     * Fast-paths to a single volatile boolean branch when no targets are quarantined, and uses a
     * lock-free, zero-allocation identity probe when any quarantine is active.
     */
    public boolean isQuarantined(Object target, long subKey) {
        if (!hasAnyQuarantined || target == null) {
            return false;
        }
        return isQuarantinedSlow(target, subKey);
    }

    /** Quarantines {@code target} (sub-key {@code 0L}) indefinitely until cleared or unquarantined. */
    public void quarantine(Object target) {
        quarantine(target, 0L, 0L);
    }

    /** Quarantines {@code (target, subKey)} indefinitely until cleared or unquarantined. */
    public void quarantine(Object target, long subKey) {
        quarantine(target, subKey, 0L);
    }

    /**
     * Quarantines {@code (target, subKey)} for {@code durationMs} milliseconds ({@code <= 0L} means
     * indefinite until {@link #unquarantine} or {@link #clear}). Non-{@link Class} targets are held
     * via {@link WeakReference} so closed screens and unloaded block entities are never retained.
     */
    public void quarantine(Object target, long subKey, long durationMs) {
        if (target == null) {
            return;
        }
        synchronized (quarantineLock) {
            quarantineLocked(target, subKey, durationMs);
        }
    }

    /** Removes {@code target} (sub-key {@code 0L}) from quarantine. */
    public boolean unquarantine(Object target) {
        return unquarantine(target, 0L);
    }

    /** Removes {@code (target, subKey)} from quarantine and resets the fast-path flag when empty. */
    public boolean unquarantine(Object target, long subKey) {
        if (!hasAnyQuarantined || target == null) {
            return false;
        }
        synchronized (quarantineLock) {
            long nowNs = System.nanoTime();
            boolean removed = false;
            boolean dirty = false;
            for (int i = quarantineEntries.size() - 1; i >= 0; i--) {
                QuarantineEntry entry = quarantineEntries.get(i);
                Object live = unwrapKey(entry.keyRef);
                if (live == null || (entry.hasExpiry && (entry.expireNs - nowNs) <= 0L)) {
                    quarantineEntries.remove(i);
                    dirty = true;
                } else if (live == target && entry.subKey == subKey) {
                    quarantineEntries.remove(i);
                    removed = true;
                    dirty = true;
                }
            }
            if (dirty) {
                rebuildQuarantineTableLocked(nowNs);
            }
            return removed;
        }
    }

    /**
     * Tracks a caught render failure for {@code (target, subKey)} inside a sliding time window.
     * Once the failure count reaches {@code quarantineThreshold}, the target is automatically
     * quarantined for {@code quarantineDurationMs} and {@code true} is returned.
     *
     * <p>Only called from exception catch blocks, never on the healthy render path.
     */
    public boolean recordTargetFailure(Object target, long subKey) {
        if (target == null || quarantineThreshold <= 0) {
            return false;
        }
        long nowMs = System.currentTimeMillis();
        synchronized (quarantineLock) {
            FailureStreak matched = null;
            int matchedIndex = -1;
            for (int i = failureStreaks.size() - 1; i >= 0; i--) {
                FailureStreak streak = failureStreaks.get(i);
                Object live = unwrapKey(streak.keyRef);
                if (live == null || (nowMs - streak.windowStartMs) > QUARANTINE_FAIL_WINDOW_MS) {
                    failureStreaks.remove(i);
                } else if (live == target && streak.subKey == subKey) {
                    matched = streak;
                    matchedIndex = i;
                }
            }
            if (matched != null) {
                matched.count++;
                if (matched.count >= quarantineThreshold) {
                    failureStreaks.remove(matchedIndex);
                    quarantineLocked(target, subKey, quarantineDurationMs);
                    return true;
                }
                return false;
            }
            if (quarantineThreshold <= 1) {
                quarantineLocked(target, subKey, quarantineDurationMs);
                return true;
            }
            if (failureStreaks.size() >= MAX_FAILURE_STREAKS) {
                failureStreaks.remove(0);
            }
            failureStreaks.add(new FailureStreak(wrapKey(target), subKey, nowMs));
            return false;
        }
    }

    /** Returns the number of currently active (non-expired, non-GC'd) quarantined entries. */
    public int quarantinedCount() {
        if (!hasAnyQuarantined) {
            return 0;
        }
        synchronized (quarantineLock) {
            long nowNs = System.nanoTime();
            if (pruneQuarantineLocked(nowNs)) {
                rebuildQuarantineTableLocked(nowNs);
            }
            return quarantineTable.size;
        }
    }

    public int quarantineThreshold() {
        return quarantineThreshold;
    }

    public long quarantineDurationMs() {
        return quarantineDurationMs;
    }

    /** Returns the pre-cached {@code "screen.event.<SimpleName>"} stage string via {@link ClassValue}. */
    public static String screenEventStage(Class<?> eventClass) {
        return eventClass != null ? SCREEN_EVENT_STAGE_CACHE.get(eventClass) : DEFAULT_SCREEN_EVENT_STAGE;
    }

    /** Returns the pre-cached {@code "container.event.<SimpleName>"} stage string via {@link ClassValue}. */
    public static String containerEventStage(Class<?> eventClass) {
        return eventClass != null ? CONTAINER_EVENT_STAGE_CACHE.get(eventClass) : DEFAULT_CONTAINER_EVENT_STAGE;
    }

    /** Returns the pre-cached guessed mod hint for {@code type} via {@link ClassValue}, or {@code null}. */
    public static String cachedModHint(Class<?> type) {
        if (type == null) {
            return null;
        }
        String hint = MOD_HINT_CLASS_CACHE.get(type);
        return hint.isEmpty() ? null : hint;
    }

    /** Returns a pre-cached {@code "matrixPopped=<n>"} detail string for common unwind depths. */
    public static String matrixPoppedDetail(int popped) {
        if (popped <= 0) {
            return "";
        }
        return popped < MATRIX_POPPED_LABELS.length ? MATRIX_POPPED_LABELS[popped] : "matrixPopped=" + popped;
    }

    /** Returns a pre-cached {@code "posePopped=<n>"} detail string for common unwind depths. */
    public static String posePoppedDetail(int popped) {
        if (popped <= 0) {
            return "";
        }
        return popped < POSE_POPPED_LABELS.length ? POSE_POPPED_LABELS[popped] : "posePopped=" + popped;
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
            StackTraceElement[] trace = effective != null ? effective.getStackTrace() : null;
            String topFrame = extractTopFrame(trace);
            String signature = buildSignature(safeClass, safeMethod, excClass, topFrame);
            long nowMs = System.currentTimeMillis();
            long seq = seqGen.incrementAndGet();

            ErrorRecord snapshot = null;
            boolean shouldPublish = false;
            boolean isFirst = false;
            String resolvedModHint = null;

            // Fast deduplication path: skip stacktrace formatting and mod inference on repeats.
            synchronized (bufferLock) {
                MutableEntry existing = entries.get(signature);
                if (existing != null) {
                    existing.count++;
                    existing.seq = seq;
                    existing.timestampMs = nowMs;
                    shouldPublish = shouldNotify(existing.count, existing.lastPublishedMs, nowMs);
                    if (shouldPublish) {
                        existing.lastPublishedMs = nowMs;
                    }
                    resolvedModHint = existing.modHint;
                    snapshot = existing.snapshot();
                }
            }

            if (snapshot == null) {
                String message = truncate(
                        effective != null && effective.getMessage() != null ? effective.getMessage() : "",
                        MAX_MESSAGE_CHARS
                );
                String stacktrace = formatStacktrace(effective);
                String modHint = inferModHint(explicitModHint, safeClass, trace);
                String safeDetail = truncate(detail != null ? detail : "", 256);

                synchronized (bufferLock) {
                    MutableEntry existing = entries.get(signature);
                    if (existing != null) {
                        existing.count++;
                        existing.seq = seq;
                        existing.timestampMs = nowMs;
                        shouldPublish = shouldNotify(existing.count, existing.lastPublishedMs, nowMs);
                        if (shouldPublish) {
                            existing.lastPublishedMs = nowMs;
                        }
                        resolvedModHint = existing.modHint;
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
                        resolvedModHint = modHint;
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
            }

            totalCaught.incrementAndGet();
            incrementCounter(byMod, resolvedModHint);
            incrementCounter(byMethod, safeMethod);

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
        synchronized (quarantineLock) {
            quarantineEntries.clear();
            failureStreaks.clear();
            this.hasAnyQuarantined = false;
            this.quarantineTable = QuarantineTable.EMPTY;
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

    private boolean isQuarantinedSlow(Object target, long subKey) {
        QuarantineTable table = this.quarantineTable;
        Object[] keys = table.keys;
        int len = keys.length;
        if (len == 0) {
            return false;
        }
        int mask = table.mask;
        long[] subKeys = table.subKeys;
        int idx = mixKeyHash(target, subKey) & mask;
        for (int probes = 0; probes < len; probes++) {
            Object slot = keys[idx];
            if (slot == null) {
                return false;
            }
            if (subKeys[idx] == subKey) {
                Object candidate = (slot instanceof WeakReference<?> wr) ? wr.get() : slot;
                if (candidate == target) {
                    if (!table.hasExpiry[idx]) {
                        return true;
                    }
                    if ((table.expireNs[idx] - System.nanoTime()) > 0L) {
                        return true;
                    }
                    unquarantine(target, subKey);
                    return false;
                }
            }
            idx = (idx + 1) & mask;
        }
        return false;
    }

    private void quarantineLocked(Object target, long subKey, long durationMs) {
        long nowNs = System.nanoTime();
        boolean hasExpiry = durationMs > 0L;
        long clampedDurationMs = Math.min(durationMs, Long.MAX_VALUE / 1_000_000L);
        long expireNs = hasExpiry ? nowNs + clampedDurationMs * 1_000_000L : 0L;

        pruneQuarantineLocked(nowNs);

        for (QuarantineEntry entry : quarantineEntries) {
            if (entry.subKey == subKey && unwrapKey(entry.keyRef) == target) {
                entry.hasExpiry = hasExpiry;
                entry.expireNs = expireNs;
                rebuildQuarantineTableLocked(nowNs);
                return;
            }
        }
        if (quarantineEntries.size() >= MAX_QUARANTINED) {
            quarantineEntries.remove(0);
        }
        quarantineEntries.add(new QuarantineEntry(wrapKey(target), subKey, hasExpiry, expireNs));
        rebuildQuarantineTableLocked(nowNs);
    }

    private boolean pruneQuarantineLocked(long nowNs) {
        boolean changed = false;
        for (int i = quarantineEntries.size() - 1; i >= 0; i--) {
            QuarantineEntry entry = quarantineEntries.get(i);
            if (unwrapKey(entry.keyRef) == null || (entry.hasExpiry && (entry.expireNs - nowNs) <= 0L)) {
                quarantineEntries.remove(i);
                changed = true;
            }
        }
        return changed;
    }

    private void rebuildQuarantineTableLocked(long nowNs) {
        int n = quarantineEntries.size();
        if (n == 0) {
            this.hasAnyQuarantined = false;
            this.quarantineTable = QuarantineTable.EMPTY;
            return;
        }
        int cap = 16;
        while (cap < n * 2) {
            cap <<= 1;
        }
        int mask = cap - 1;
        Object[] keys = new Object[cap];
        long[] subKeys = new long[cap];
        boolean[] hasExpiry = new boolean[cap];
        long[] expireNs = new long[cap];
        int inserted = 0;

        for (int i = 0; i < n; i++) {
            QuarantineEntry entry = quarantineEntries.get(i);
            Object live = unwrapKey(entry.keyRef);
            if (live == null || (entry.hasExpiry && (entry.expireNs - nowNs) <= 0L)) {
                continue;
            }
            int idx = mixKeyHash(live, entry.subKey) & mask;
            while (keys[idx] != null) {
                idx = (idx + 1) & mask;
            }
            keys[idx] = entry.keyRef;
            subKeys[idx] = entry.subKey;
            hasExpiry[idx] = entry.hasExpiry;
            expireNs[idx] = entry.expireNs;
            inserted++;
        }

        if (inserted == 0) {
            quarantineEntries.clear();
            this.hasAnyQuarantined = false;
            this.quarantineTable = QuarantineTable.EMPTY;
            return;
        }
        // Publish table BEFORE raising hasAnyQuarantined so lock-free readers always see a live table.
        this.quarantineTable = new QuarantineTable(keys, subKeys, hasExpiry, expireNs, inserted);
        this.hasAnyQuarantined = true;
    }

    private static int mixKeyHash(Object target, long subKey) {
        int h = System.identityHashCode(target);
        int s = (int) (subKey ^ (subKey >>> 32));
        h ^= s * 0x9E3779B9;
        h ^= (h >>> 16);
        return h;
    }

    private static Object wrapKey(Object target) {
        return (target instanceof Class<?>) ? target : new WeakReference<>(target);
    }

    private static Object unwrapKey(Object keyRef) {
        return (keyRef instanceof WeakReference<?> wr) ? wr.get() : keyRef;
    }

    private static void incrementCounter(Map<String, AtomicLong> map, String key) {
        AtomicLong counter = map.get(key);
        if (counter == null) {
            counter = map.computeIfAbsent(key, k -> new AtomicLong());
        }
        counter.incrementAndGet();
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
        out.addProperty("quarantineThreshold", quarantineThreshold);
        out.addProperty("quarantinedCount", quarantinedCount());
        out.addProperty("hasAnyQuarantined", hasAnyQuarantined);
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
        StackTraceElement[] trace = throwable != null ? throwable.getStackTrace() : null;
        return inferModHint(explicitModHint, className, trace);
    }

    private static String inferModHint(String explicitModHint, String className, StackTraceElement[] trace) {
        if (explicitModHint != null && !explicitModHint.isBlank()
                && !"minecraft".equals(explicitModHint) && !"unknown".equals(explicitModHint)) {
            return explicitModHint.trim();
        }
        if (trace != null) {
            for (StackTraceElement el : trace) {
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
            int len = ignored.length();
            if (className.length() >= len
                    && className.startsWith(ignored)
                    && (className.length() == len || className.charAt(len) == '.')) {
                return null;
            }
        }
        int lastDot = className.lastIndexOf('.');
        if (lastDot <= 0) {
            return null;
        }
        int start = 0;
        int firstEnd = -1;
        while (start <= lastDot) {
            int dot = className.indexOf('.', start);
            if (dot < 0 || dot > lastDot) {
                dot = lastDot;
            }
            if (firstEnd < 0) {
                firstEnd = dot;
            }
            if ((dot - start) >= 3) {
                String lower = lowercaseSegment(className, start, dot);
                if (!GENERIC_PACKAGE_SEGMENTS.contains(lower)) {
                    return lower;
                }
            }
            if (dot == lastDot) {
                break;
            }
            start = dot + 1;
        }
        return firstEnd > 0 ? lowercaseSegment(className, 0, firstEnd) : "";
    }

    private static String lowercaseSegment(String s, int start, int end) {
        for (int i = start; i < end; i++) {
            char c = s.charAt(i);
            if ((c >= 'A' && c <= 'Z') || c > 127) {
                return s.substring(start, end).toLowerCase(Locale.ROOT);
            }
        }
        return s.substring(start, end);
    }

    private static String buildSignature(String safeClass, String safeMethod, String excClass, String topFrame) {
        StringBuilder sb = new StringBuilder(
                safeClass.length() + safeMethod.length() + excClass.length() + topFrame.length() + 3
        );
        sb.append(safeClass).append('|').append(safeMethod).append('|').append(excClass).append('|').append(topFrame);
        return sb.toString();
    }

    private static String extractTopFrame(StackTraceElement[] trace) {
        if (trace == null || trace.length == 0) {
            return "none";
        }
        StackTraceElement top = trace[0];
        String cls = top.getClassName();
        String method = top.getMethodName();
        StringBuilder sb = new StringBuilder(cls.length() + method.length() + 12);
        sb.append(cls).append('.').append(method).append(':').append(top.getLineNumber());
        return sb.toString();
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

    private static String[] buildPoppedLabels(String prefix, int maxCached) {
        String[] labels = new String[maxCached + 1];
        labels[0] = "";
        for (int i = 1; i <= maxCached; i++) {
            labels[i] = prefix + i;
        }
        return labels;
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

    private static int resolveQuarantineThreshold() {
        String raw = System.getProperty(SYS_PROP_QUARANTINE_THRESHOLD);
        if (raw == null || raw.isBlank()) {
            return DEFAULT_QUARANTINE_THRESHOLD;
        }
        try {
            return Integer.parseInt(raw.trim());
        } catch (NumberFormatException e) {
            return DEFAULT_QUARANTINE_THRESHOLD;
        }
    }

    private static long resolveQuarantineDurationMs() {
        String raw = System.getProperty(SYS_PROP_QUARANTINE_DURATION_MS);
        if (raw == null || raw.isBlank()) {
            return DEFAULT_QUARANTINE_DURATION_MS;
        }
        try {
            return Long.parseLong(raw.trim());
        } catch (NumberFormatException e) {
            return DEFAULT_QUARANTINE_DURATION_MS;
        }
    }
}
