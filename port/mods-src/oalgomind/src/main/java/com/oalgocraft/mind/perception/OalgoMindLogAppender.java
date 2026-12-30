package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.atomic.AtomicLong;
import java.util.regex.Pattern;
import org.apache.logging.log4j.Level;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.core.LogEvent;
import org.apache.logging.log4j.core.LoggerContext;
import org.apache.logging.log4j.core.appender.AbstractAppender;
import org.apache.logging.log4j.core.config.Configuration;
import org.apache.logging.log4j.core.config.LoggerConfig;
import org.apache.logging.log4j.core.config.Property;
import org.apache.logging.log4j.core.impl.ThrowableProxy;
import org.apache.logging.log4j.message.Message;

/**
 * Dynamic Log4j2 appender that captures INFO/WARN/ERROR/FATAL (and optional DEBUG) log events
 * into a bounded ring buffer and publishes them onto the OalgoMind event bus.
 *
 * <p>Guards against recursion by ignoring logs from {@code oalgomind.sse} (and child loggers)
 * and using a per-thread re-entrancy flag.
 */
public final class OalgoMindLogAppender extends AbstractAppender {
    public static final String APPENDER_NAME = "OalgoMindLogAppender";
    public static final String IGNORED_SSE_LOGGER = "oalgomind.sse";
    public static final int DEFAULT_CAPACITY = 10_000;
    public static final long DEFAULT_DEDUPE_WINDOW_MS = 5_000L;
    public static final int MAX_ACTIVE_BURSTS = 128;
    public static final int MAX_RAW_BUFFER = 512;
    public static final int MAX_STACKTRACE_BYTES = 8_192;
    public static final int DEFAULT_LIMIT = 200;
    private static final String TRUNCATION_SUFFIX = "\n... [truncated]";
    private static final byte[] TRUNCATION_SUFFIX_BYTES = TRUNCATION_SUFFIX.getBytes(StandardCharsets.UTF_8);

    private static final Pattern TS_ISO_PATTERN =
            Pattern.compile("\\b\\d{4}-\\d{2}-\\d{2}[T ]\\d{2}:\\d{2}:\\d{2}(?:[.,]\\d+)?Z?\\b");
    private static final Pattern TS_TIME_PATTERN =
            Pattern.compile("\\b\\d{2}:\\d{2}:\\d{2}(?:[.,]\\d+)?\\b");
    private static final Pattern UUID_PATTERN =
            Pattern.compile("\\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\\b");
    private static final Pattern BLOCKPOS_PATTERN = Pattern.compile("BlockPos\\{[^}]*\\}");
    private static final Pattern COORDS_PATTERN =
            Pattern.compile("\\(\\s*-?\\d+(?:\\.\\d+)?\\s*,\\s*-?\\d+(?:\\.\\d+)?\\s*,\\s*-?\\d+(?:\\.\\d+)?\\s*\\)");
    private static final Pattern THREAD_ID_PATTERN = Pattern.compile("Thread\\[#\\d+,");
    private static final Pattern HEX_PATTERN = Pattern.compile("(?:0x|@)[0-9a-fA-F]{4,}\\b");
    private static final Pattern DIGITS_PATTERN = Pattern.compile("-?\\d+(?:\\.\\d+)?");

    private static final ThreadLocal<Boolean> IN_APPEND = new ThreadLocal<>();
    private static volatile OalgoMindLogAppender instance;

    private final Object lock = new Object();
    private final int capacity;
    private final int rawCapacity;
    private final long dedupeWindowMs;
    private final Deque<LogEntry> buffer;
    private final Deque<LogEntry> rawBuffer;
    private final Map<String, BurstState> activeBursts = new LinkedHashMap<>();
    private final Map<String, Long> countsByNoiseTag = new HashMap<>();
    private final AtomicLong seqGen = new AtomicLong(0L);
    private final AtomicLong rawSeqGen = new AtomicLong(0L);
    private final AtomicLong totalCaptured = new AtomicLong(0L);
    private final AtomicLong totalEmitted = new AtomicLong(0L);
    private final AtomicLong totalSuppressed = new AtomicLong(0L);
    private final AtomicLong noiseTotal = new AtomicLong(0L);
    private final AtomicLong dropped = new AtomicLong(0L);

    private String lastEmittedSignature;
    private volatile boolean captureDebug;
    private volatile boolean attached;
    private volatile LogEntry lastError;
    private volatile LogEntry lastRealError;

    private static final class BurstState {
        final String signature;
        final LogEntry firstEntry;
        final long windowStartMs;
        long lastSeenMs;
        int suppressed;

        BurstState(String signature, LogEntry firstEntry, long windowStartMs) {
            this.signature = signature;
            this.firstEntry = firstEntry;
            this.windowStartMs = windowStartMs;
            this.lastSeenMs = windowStartMs;
            this.suppressed = 0;
        }
    }

    public record LogEntry(
            long seq,
            long timestampMs,
            String level,
            int levelInt,
            String logger,
            String thread,
            String message,
            String stacktrace,
            String noiseTag,
            int suppressedCount
    ) {
        public LogEntry(
                long seq,
                long timestampMs,
                String level,
                int levelInt,
                String logger,
                String thread,
                String message,
                String stacktrace
        ) {
            this(seq, timestampMs, level, levelInt, logger, thread, message, stacktrace, null, 0);
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("seq", seq);
            o.addProperty("ts", timestampMs);
            o.addProperty("level", level);
            o.addProperty("logger", logger);
            o.addProperty("thread", thread);
            o.addProperty("message", message);
            if (stacktrace != null && !stacktrace.isEmpty()) {
                o.addProperty("stacktrace", stacktrace);
            }
            if (noiseTag != null && !noiseTag.isEmpty()) {
                o.addProperty("noiseTag", noiseTag);
            }
            if (suppressedCount > 0) {
                o.addProperty("suppressedCount", suppressedCount);
                o.addProperty("repeatCount", suppressedCount + 1);
                o.addProperty("isBurstSummary", true);
            }
            return o;
        }
    }

    public OalgoMindLogAppender() {
        this(DEFAULT_CAPACITY, Boolean.getBoolean("oalgomind.logs.debug"), DEFAULT_DEDUPE_WINDOW_MS);
    }

    public OalgoMindLogAppender(int capacity, boolean captureDebug) {
        this(capacity, captureDebug, DEFAULT_DEDUPE_WINDOW_MS);
    }

    public OalgoMindLogAppender(int capacity, boolean captureDebug, long dedupeWindowMs) {
        super(APPENDER_NAME, null, null, true, Property.EMPTY_ARRAY);
        if (capacity <= 0) {
            throw new IllegalArgumentException("capacity must be > 0, got " + capacity);
        }
        this.capacity = capacity;
        this.rawCapacity = Math.max(1, Math.min(capacity, MAX_RAW_BUFFER));
        this.dedupeWindowMs = Math.max(0L, dedupeWindowMs);
        this.captureDebug = captureDebug;
        this.buffer = new ArrayDeque<>(Math.min(capacity, 1024));
        this.rawBuffer = new ArrayDeque<>(Math.min(this.rawCapacity, 256));
    }

    /**
     * Installs (or re-attaches) the singleton appender on the active Log4j2 root logger,
     * registers it in {@link MindContext}, and binds {@code logs.recent}, {@code logs.stats},
     * and {@code logs.clear}.
     */
    public static synchronized OalgoMindLogAppender install() {
        return install(DEFAULT_CAPACITY);
    }

    public static synchronized OalgoMindLogAppender install(int capacity) {
        OalgoMindLogAppender current = instance;
        if (current == null || (capacity > 0 && current.capacity != capacity)) {
            if (current != null) {
                current.detach();
                current.clear();
            }
            current = new OalgoMindLogAppender(
                    capacity > 0 ? capacity : DEFAULT_CAPACITY,
                    Boolean.getBoolean("oalgomind.logs.debug"),
                    DEFAULT_DEDUPE_WINDOW_MS);
            instance = current;
        }
        current.register();
        current.attach();
        return current;
    }

    /**
     * Detaches, stops, and clears the singleton appender if installed.
     */
    public static synchronized void uninstall() {
        OalgoMindLogAppender current = instance;
        if (current != null) {
            current.detach();
            current.clear();
        }
    }

    public static OalgoMindLogAppender getInstance() {
        return instance;
    }

    public void register() {
        MindContext ctx = MindContext.get();
        ctx.registerService(OalgoMindLogAppender.class, this);
        ctx.registerRpc("logs.recent", this::rpcRecent);
        ctx.registerRpc("logs.stats", this::rpcStats);
        ctx.registerRpc("logs.clear", this::rpcClear);
    }

    public synchronized void attach() {
        try {
            org.apache.logging.log4j.spi.LoggerContext spiCtx = LogManager.getContext(false);
            if (!(spiCtx instanceof LoggerContext ctx)) {
                return;
            }
            if (!isStarted()) {
                start();
            }
            Configuration config = ctx.getConfiguration();
            if (config == null) {
                return;
            }
            config.addAppender(this);
            LoggerConfig root = config.getRootLogger();
            root.removeAppender(getName());
            root.addAppender(this, null, null);
            ctx.updateLoggers();
            attached = true;
        } catch (Throwable ignored) {
            attached = false;
        }
    }

    public synchronized void detach() {
        flushPendingBursts();
        attached = false;
        try {
            org.apache.logging.log4j.spi.LoggerContext spiCtx = LogManager.getContext(false);
            if (spiCtx instanceof LoggerContext ctx) {
                Configuration config = ctx.getConfiguration();
                if (config != null) {
                    LoggerConfig root = config.getRootLogger();
                    root.removeAppender(getName());
                    ctx.updateLoggers();
                }
            }
        } catch (Throwable ignored) {
        }
        try {
            if (isStarted()) {
                stop();
            }
        } catch (Throwable ignored) {
        }
    }

    public boolean isAttached() {
        return attached;
    }

    public boolean isCaptureDebug() {
        return captureDebug;
    }

    public void setCaptureDebug(boolean captureDebug) {
        this.captureDebug = captureDebug;
    }

    public int getCapacity() {
        return capacity;
    }

    public int size() {
        synchronized (lock) {
            return buffer.size();
        }
    }

    public long getTotalCaptured() {
        return totalCaptured.get();
    }

    public long getTotalEmitted() {
        return totalEmitted.get();
    }

    public long getTotalSuppressed() {
        return totalSuppressed.get();
    }

    public long getNoiseTotal() {
        return noiseTotal.get();
    }

    public long getDedupeWindowMs() {
        return dedupeWindowMs;
    }

    public long getDropped() {
        return dropped.get();
    }

    public long getLastSeq() {
        return seqGen.get();
    }

    @Override
    public void append(LogEvent event) {
        if (event == null || Boolean.TRUE.equals(IN_APPEND.get())) {
            return;
        }
        IN_APPEND.set(Boolean.TRUE);
        try {
            Level level = event.getLevel();
            if (level == null) {
                return;
            }
            int intLevel = level.intLevel();
            if (intLevel <= 0) {
                // Skip OFF
                return;
            }
            if (intLevel > Level.INFO.intLevel()) {
                if (!captureDebug || intLevel > Level.DEBUG.intLevel()) {
                    return;
                }
            }

            String loggerName = safeString(event.getLoggerName(), "root");
            if (isIgnoredLogger(loggerName)) {
                return;
            }

            Message msg = event.getMessage();
            String formatted = msg != null ? safeString(msg.getFormattedMessage(), "") : "";
            String threadName = safeString(event.getThreadName(), Thread.currentThread().getName());
            long ts = event.getTimeMillis() > 0L ? event.getTimeMillis() : System.currentTimeMillis();
            String stacktrace = extractStacktrace(event);

            recordInternal(ts, level.name(), intLevel, loggerName, threadName, formatted, stacktrace);
        } catch (Throwable ignored) {
            // Never allow telemetry capture errors to propagate back into Log4j2.
        } finally {
            IN_APPEND.remove();
        }
    }

    /**
     * Records a log entry directly (useful for unit tests and synthetic diagnostics) and publishes
     * it to {@link MindContext} while respecting the re-entrancy guard.
     */
    public LogEntry record(String levelName, String loggerName, String threadName, String message, Throwable thrown) {
        if (Boolean.TRUE.equals(IN_APPEND.get())) {
            return null;
        }
        String safeLogger = safeString(loggerName, "root");
        if (isIgnoredLogger(safeLogger)) {
            return null;
        }
        Level level = Level.toLevel(levelName, Level.INFO);
        int intLevel = level.intLevel();
        if (intLevel <= 0 || (intLevel > Level.INFO.intLevel() && (!captureDebug || intLevel > Level.DEBUG.intLevel()))) {
            return null;
        }
        IN_APPEND.set(Boolean.TRUE);
        try {
            String stacktrace = thrown != null ? formatThrowable(thrown) : null;
            return recordInternal(
                    System.currentTimeMillis(),
                    level.name(),
                    intLevel,
                    safeLogger,
                    safeString(threadName, Thread.currentThread().getName()),
                    safeString(message, ""),
                    stacktrace
            );
        } finally {
            IN_APPEND.remove();
        }
    }

    private LogEntry recordInternal(
            long ts,
            String levelName,
            int intLevel,
            String loggerName,
            String threadName,
            String message,
            String stacktrace
    ) {
        String noiseTag = classifyNoiseTag(loggerName, threadName, levelName, message, stacktrace);
        String signature = dedupeWindowMs > 0L ? normalizeSignature(levelName, intLevel, loggerName, message) : null;
        List<LogEntry> toPublish = new ArrayList<>(2);
        LogEntry result;

        synchronized (lock) {
            totalCaptured.incrementAndGet();
            if (noiseTag != null && !noiseTag.isEmpty()) {
                noiseTotal.incrementAndGet();
                countsByNoiseTag.merge(noiseTag, 1L, Long::sum);
            }

            if (dedupeWindowMs > 0L) {
                if (rawBuffer.size() >= rawCapacity) {
                    rawBuffer.pollFirst();
                }
                rawBuffer.addLast(new LogEntry(
                        rawSeqGen.incrementAndGet(), ts, levelName, intLevel, loggerName, threadName, message, stacktrace, noiseTag, 0
                ));

                // Flush the previous active burst summary when a brand-new signature arrives
                // (consecutive A,A,A,B emits [x2 suppressed] right before B), while letting
                // already-active alternating bursts (A,B,A,B,A,B) batch until window expiry/flush.
                boolean isAlreadyActive = activeBursts.containsKey(signature);
                if (!isAlreadyActive && lastEmittedSignature != null && !lastEmittedSignature.equals(signature)) {
                    BurstState prev = activeBursts.get(lastEmittedSignature);
                    if (prev != null && prev.suppressed > 0) {
                        toPublish.add(emitSummaryLocked(prev, ts));
                    }
                }

                flushExpiredBurstsLocked(ts, toPublish, signature);

                BurstState existing = activeBursts.get(signature);
                if (existing != null && (ts - existing.windowStartMs) < dedupeWindowMs) {
                    existing.suppressed++;
                    existing.lastSeenMs = ts;
                    totalSuppressed.incrementAndGet();
                    lastEmittedSignature = signature;
                    result = existing.firstEntry;
                } else {
                    if (existing != null) {
                        if (existing.suppressed > 0) {
                            toPublish.add(emitSummaryLocked(existing, ts));
                        }
                        activeBursts.remove(signature);
                    }
                    evictOverflowBurstsLocked(ts, toPublish);
                    LogEntry entry = appendEntryLocked(ts, levelName, intLevel, loggerName, threadName, message, stacktrace, noiseTag, 0);
                    activeBursts.put(signature, new BurstState(signature, entry, ts));
                    lastEmittedSignature = signature;
                    toPublish.add(entry);
                    result = entry;
                }
            } else {
                LogEntry entry = appendEntryLocked(ts, levelName, intLevel, loggerName, threadName, message, stacktrace, noiseTag, 0);
                rawSeqGen.set(entry.seq());
                toPublish.add(entry);
                result = entry;
            }
        }

        // Publish outside lock to avoid lock-order deadlocks with event subscribers.
        publishEntries(toPublish);
        return result;
    }

    private LogEntry appendEntryLocked(
            long ts,
            String levelName,
            int intLevel,
            String loggerName,
            String threadName,
            String message,
            String stacktrace,
            String noiseTag,
            int suppressedCount
    ) {
        long seq = seqGen.incrementAndGet();
        LogEntry entry = new LogEntry(seq, ts, levelName, intLevel, loggerName, threadName, message, stacktrace, noiseTag, suppressedCount);
        if (buffer.size() >= capacity) {
            buffer.pollFirst();
            dropped.incrementAndGet();
        }
        buffer.addLast(entry);
        totalEmitted.incrementAndGet();
        if (intLevel <= Level.ERROR.intLevel()) {
            lastError = entry;
            if (noiseTag == null || noiseTag.isEmpty()) {
                lastRealError = entry;
            }
        }
        return entry;
    }

    private LogEntry emitSummaryLocked(BurstState state, long nowMs) {
        int suppressed = state.suppressed;
        state.suppressed = 0;
        LogEntry first = state.firstEntry;
        String summaryMsg = "[x" + suppressed + " suppressed] " + first.message();
        long summaryTs = Math.max(state.lastSeenMs, nowMs);
        return appendEntryLocked(
                summaryTs,
                first.level(),
                first.levelInt(),
                first.logger(),
                first.thread(),
                summaryMsg,
                null,
                first.noiseTag(),
                suppressed
        );
    }

    private void flushExpiredBurstsLocked(long nowMs, List<LogEntry> toPublish, String keepSignature) {
        if (dedupeWindowMs <= 0L || activeBursts.isEmpty()) {
            return;
        }
        Iterator<Map.Entry<String, BurstState>> it = activeBursts.entrySet().iterator();
        while (it.hasNext()) {
            Map.Entry<String, BurstState> en = it.next();
            String sig = en.getKey();
            BurstState st = en.getValue();
            if (sig.equals(keepSignature)) {
                continue;
            }
            if ((nowMs - st.windowStartMs) >= dedupeWindowMs) {
                if (st.suppressed > 0) {
                    toPublish.add(emitSummaryLocked(st, nowMs));
                }
                it.remove();
                if (sig.equals(lastEmittedSignature)) {
                    lastEmittedSignature = null;
                }
            }
        }
    }

    private void evictOverflowBurstsLocked(long nowMs, List<LogEntry> toPublish) {
        while (activeBursts.size() >= MAX_ACTIVE_BURSTS) {
            String oldestKey = null;
            long oldestSeen = Long.MAX_VALUE;
            for (Map.Entry<String, BurstState> en : activeBursts.entrySet()) {
                if (en.getValue().lastSeenMs < oldestSeen) {
                    oldestSeen = en.getValue().lastSeenMs;
                    oldestKey = en.getKey();
                }
            }
            if (oldestKey == null) {
                break;
            }
            BurstState removed = activeBursts.remove(oldestKey);
            if (removed != null && removed.suppressed > 0) {
                toPublish.add(emitSummaryLocked(removed, nowMs));
            }
            if (oldestKey.equals(lastEmittedSignature)) {
                lastEmittedSignature = null;
            }
        }
    }

    /**
     * Flushes any pending burst summary counts into the ring buffer and event bus.
     */
    public int flushPendingBursts() {
        List<LogEntry> toPublish = new ArrayList<>();
        long now = System.currentTimeMillis();
        synchronized (lock) {
            for (BurstState st : activeBursts.values()) {
                if (st.suppressed > 0) {
                    toPublish.add(emitSummaryLocked(st, now));
                }
            }
            activeBursts.clear();
            lastEmittedSignature = null;
        }
        publishEntries(toPublish);
        return toPublish.size();
    }

    private void publishEntries(List<LogEntry> entries) {
        if (entries.isEmpty()) {
            return;
        }
        MindContext ctx = MindContext.get();
        if (!ctx.hasEventSink()) {
            return;
        }
        com.oalgocraft.mind.bridge.EventBusStream bus = ctx.events() instanceof com.oalgocraft.mind.bridge.EventBusStream e ? e : null;
        for (LogEntry entry : entries) {
            JsonObject payload = entry.toJson();
            if (bus != null) {
                bus.publishOwned("log", entry.level(), payload);
                if (entry.levelInt() <= Level.ERROR.intLevel()) {
                    bus.publishOwned("error", entry.level(), payload.deepCopy());
                }
            } else {
                ctx.publish("log", entry.level(), payload);
                if (entry.levelInt() <= Level.ERROR.intLevel()) {
                    ctx.publish("error", entry.level(), payload);
                }
            }
        }
    }

    public int clear() {
        int cleared;
        synchronized (lock) {
            cleared = buffer.size();
            buffer.clear();
            rawBuffer.clear();
            activeBursts.clear();
            countsByNoiseTag.clear();
            lastEmittedSignature = null;
            lastError = null;
            lastRealError = null;
            noiseTotal.set(0L);
        }
        return cleared;
    }

    public JsonObject queryRecent(long since, int limit, String levelFilter, String search, String loggerFilter) {
        return queryRecent(since, limit, levelFilter, false, search, loggerFilter, true, true);
    }

    public JsonObject queryRecent(
            long since,
            int limit,
            String levelFilter,
            boolean exactLevel,
            String search,
            String loggerFilter
    ) {
        return queryRecent(since, limit, levelFilter, exactLevel, search, loggerFilter, true, true);
    }

    public JsonObject queryRecent(
            long since,
            int limit,
            String levelFilter,
            boolean exactLevel,
            String search,
            String loggerFilter,
            boolean includeNoise,
            boolean dedupe
    ) {
        int clampedLimit = Math.max(1, Math.min(capacity, limit <= 0 ? DEFAULT_LIMIT : limit));
        Level minLevel = parseLevelOrNull(levelFilter);
        String needle = normalizeLower(search);
        String loggerNeedle = normalizeLower(loggerFilter);

        List<LogEntry> flushed = new ArrayList<>();
        List<LogEntry> snapshot;
        long currentLastSeq;
        long now = System.currentTimeMillis();
        synchronized (lock) {
            flushExpiredBurstsLocked(now, flushed, null);
            boolean useRaw = !dedupe && dedupeWindowMs > 0L;
            currentLastSeq = useRaw ? rawSeqGen.get() : seqGen.get();
            Deque<LogEntry> source = useRaw ? rawBuffer : buffer;
            snapshot = new ArrayList<>(source);
        }
        publishEntries(flushed);

        List<LogEntry> matches = new ArrayList<>(Math.min(snapshot.size(), clampedLimit));
        for (LogEntry entry : snapshot) {
            if (since > 0L && entry.seq() <= since) {
                continue;
            }
            if (!includeNoise && entry.noiseTag() != null && !entry.noiseTag().isEmpty()) {
                continue;
            }
            if (minLevel != null) {
                if (exactLevel) {
                    if (entry.levelInt() != minLevel.intLevel()) {
                        continue;
                    }
                } else if (entry.levelInt() > minLevel.intLevel()) {
                    continue;
                }
            }
            if (loggerNeedle != null && !entry.logger().toLowerCase(Locale.ROOT).contains(loggerNeedle)) {
                continue;
            }
            if (needle != null && !matchesSearch(entry, needle)) {
                continue;
            }
            matches.add(entry);
        }

        boolean hasMore = false;
        List<LogEntry> page;
        if (since > 0L) {
            if (matches.size() > clampedLimit) {
                page = matches.subList(0, clampedLimit);
                hasMore = true;
            } else {
                page = matches;
            }
        } else {
            // Without a cursor, return the most recent entries in ascending seq order.
            if (matches.size() > clampedLimit) {
                page = matches.subList(matches.size() - clampedLimit, matches.size());
                hasMore = true;
            } else {
                page = matches;
            }
        }

        JsonArray arr = new JsonArray();
        long nextSince = since > 0L ? since : currentLastSeq;
        for (LogEntry e : page) {
            arr.add(e.toJson());
            if (e.seq() > nextSince) {
                nextSince = e.seq();
            }
        }
        if (since <= 0L && currentLastSeq > nextSince) {
            nextSince = currentLastSeq;
        }

        JsonObject out = JsonUtil.ok();
        out.add("entries", arr);
        out.addProperty("count", arr.size());
        out.addProperty("lastSeq", currentLastSeq);
        out.addProperty("nextSince", nextSince);
        out.addProperty("hasMore", hasMore);
        out.addProperty("deduped", dedupe);
        out.addProperty("includeNoise", includeNoise);
        out.addProperty("rawCaptured", totalCaptured.get());
        out.addProperty("suppressedCount", totalSuppressed.get());
        out.addProperty("noiseTotal", noiseTotal.get());
        return out;
    }

    public JsonObject stats() {
        Map<String, Integer> byLevel = new LinkedHashMap<>();
        byLevel.put("DEBUG", 0);
        byLevel.put("INFO", 0);
        byLevel.put("WARN", 0);
        byLevel.put("ERROR", 0);
        byLevel.put("FATAL", 0);

        Map<String, Integer> byLogger = new HashMap<>();
        Map<String, Long> byNoise;
        List<LogEntry> flushed = new ArrayList<>();
        int size;
        int activePendingBursts = 0;
        long oldestSeq = 0L;
        long currentLastSeq;
        LogEntry latestErr;
        LogEntry latestRealErr;
        long now = System.currentTimeMillis();

        List<LogEntry> snapshot;
        synchronized (lock) {
            flushExpiredBurstsLocked(now, flushed, null);
            size = buffer.size();
            currentLastSeq = seqGen.get();
            latestErr = lastError;
            latestRealErr = lastRealError;
            byNoise = new LinkedHashMap<>(countsByNoiseTag);
            for (BurstState st : activeBursts.values()) {
                if (st.suppressed > 0) {
                    activePendingBursts++;
                }
            }
            if (!buffer.isEmpty()) {
                oldestSeq = buffer.peekFirst().seq();
            }
            snapshot = new ArrayList<>(buffer);
        }
        publishEntries(flushed);
        for (LogEntry e : snapshot) {
            byLevel.merge(e.level(), 1, Integer::sum);
            byLogger.merge(e.logger(), 1, Integer::sum);
        }

        JsonObject levelObj = new JsonObject();
        for (Map.Entry<String, Integer> en : byLevel.entrySet()) {
            levelObj.addProperty(en.getKey(), en.getValue());
        }

        JsonObject noiseObj = new JsonObject();
        for (Map.Entry<String, Long> en : byNoise.entrySet()) {
            noiseObj.addProperty(en.getKey(), en.getValue());
        }

        JsonArray topLoggers = new JsonArray();
        byLogger.entrySet().stream()
                .sorted(Map.Entry.<String, Integer>comparingByValue(Comparator.reverseOrder())
                        .thenComparing(Map.Entry::getKey))
                .limit(10)
                .forEach(en -> {
                    JsonObject item = new JsonObject();
                    item.addProperty("logger", en.getKey());
                    item.addProperty("count", en.getValue());
                    topLoggers.add(item);
                });

        JsonObject out = JsonUtil.ok();
        out.addProperty("attached", attached);
        out.addProperty("captureDebug", captureDebug);
        out.addProperty("capacity", capacity);
        out.addProperty("size", size);
        out.addProperty("totalCaptured", totalCaptured.get());
        out.addProperty("rawCaptured", totalCaptured.get());
        out.addProperty("emittedCount", totalEmitted.get());
        out.addProperty("dedupedCaptured", totalEmitted.get());
        out.addProperty("suppressedCount", totalSuppressed.get());
        out.addProperty("activeBurstCount", activePendingBursts);
        out.addProperty("dedupeWindowMs", dedupeWindowMs);
        out.addProperty("noiseTotal", noiseTotal.get());
        out.add("countsByNoiseTag", noiseObj);
        out.addProperty("dropped", dropped.get());
        out.addProperty("oldestSeq", oldestSeq);
        out.addProperty("lastSeq", currentLastSeq);
        out.add("countsByLevel", levelObj);
        out.add("topLoggers", topLoggers);
        if (latestErr != null) {
            out.add("lastError", latestErr.toJson());
        }
        if (latestRealErr != null) {
            out.add("lastRealError", latestRealErr.toJson());
        }
        return out;
    }

    private JsonObject rpcRecent(JsonObject params) {
        long since = JsonUtil.getLong(params, "since", 0L);
        int limit = JsonUtil.getInt(params, "limit", DEFAULT_LIMIT);
        String level = JsonUtil.getString(params, "level", null);
        boolean exactLevel = getBoolFlexible(params, "exactLevel", false);
        String search = JsonUtil.getString(params, "search", null);
        String logger = JsonUtil.getString(params, "logger", null);
        boolean includeNoise = getBoolFlexible(params, "includeNoise", true);
        boolean dedupe = getBoolFlexible(params, "dedupe", true);
        return queryRecent(since, limit, level, exactLevel, search, logger, includeNoise, dedupe);
    }

    private JsonObject rpcStats(JsonObject params) {
        return stats();
    }

    private JsonObject rpcClear(JsonObject params) {
        int cleared = clear();
        JsonObject out = JsonUtil.ok();
        out.addProperty("cleared", cleared);
        out.addProperty("lastSeq", seqGen.get());
        return out;
    }

    public static boolean isIgnoredLogger(String loggerName) {
        if (loggerName == null || loggerName.isEmpty()) {
            return false;
        }
        return loggerName.equals(IGNORED_SSE_LOGGER) || loggerName.startsWith(IGNORED_SSE_LOGGER + ".");
    }

    /**
     * Truncates a string safely at {@code maxBytes} UTF-8 bytes without splitting code points or
     * surrogate pairs, appending a truncation marker when shortened.
     */
    public static String truncateUtf8(String text, int maxBytes) {
        if (text == null || text.isEmpty() || maxBytes <= 0) {
            return text == null ? "" : "";
        }
        byte[] full = text.getBytes(StandardCharsets.UTF_8);
        if (full.length <= maxBytes) {
            return text;
        }
        boolean appendSuffix = maxBytes > TRUNCATION_SUFFIX_BYTES.length + 4;
        int budget = appendSuffix ? maxBytes - TRUNCATION_SUFFIX_BYTES.length : maxBytes;
        StringBuilder sb = new StringBuilder(Math.min(text.length(), budget));
        int used = 0;
        int i = 0;
        while (i < text.length()) {
            int cp = text.codePointAt(i);
            int charBytes = utf8Length(cp);
            if (used + charBytes > budget) {
                break;
            }
            sb.appendCodePoint(cp);
            used += charBytes;
            i += Character.charCount(cp);
        }
        if (appendSuffix) {
            sb.append(TRUNCATION_SUFFIX);
        }
        return sb.toString();
    }

    private static int utf8Length(int codePoint) {
        if (codePoint <= 0x7F) {
            return 1;
        }
        if (codePoint <= 0x7FF) {
            return 2;
        }
        if (codePoint <= 0xFFFF) {
            return 3;
        }
        return 4;
    }

    private static String extractStacktrace(LogEvent event) {
        Throwable thrown = event.getThrown();
        if (thrown != null) {
            return formatThrowable(thrown);
        }
        ThrowableProxy proxy = event.getThrownProxy();
        if (proxy != null) {
            String raw = proxy.getExtendedStackTraceAsString();
            return raw != null && !raw.isEmpty() ? truncateUtf8(raw, MAX_STACKTRACE_BYTES) : null;
        }
        return null;
    }

    private static String formatThrowable(Throwable thrown) {
        StringWriter sw = new StringWriter(512);
        try (PrintWriter pw = new PrintWriter(sw)) {
            thrown.printStackTrace(pw);
        }
        return truncateUtf8(sw.toString(), MAX_STACKTRACE_BYTES);
    }

    private static boolean matchesSearch(LogEntry entry, String needle) {
        if (entry.message().toLowerCase(Locale.ROOT).contains(needle)) {
            return true;
        }
        if (entry.logger().toLowerCase(Locale.ROOT).contains(needle)) {
            return true;
        }
        if (entry.thread().toLowerCase(Locale.ROOT).contains(needle)) {
            return true;
        }
        return entry.stacktrace() != null && entry.stacktrace().toLowerCase(Locale.ROOT).contains(needle);
    }

    private static Level parseLevelOrNull(String levelStr) {
        if (levelStr == null || levelStr.isBlank()) {
            return null;
        }
        String upper = levelStr.trim().toUpperCase(Locale.ROOT);
        if (upper.equals("ALL")) {
            return null;
        }
        return Level.getLevel(upper);
    }

    private static String normalizeLower(String s) {
        if (s == null || s.isBlank()) {
            return null;
        }
        return s.trim().toLowerCase(Locale.ROOT);
    }

    /**
     * Normalizes a log event into a burst-deduplication signature.
     *
     * <p>For WARN/ERROR/FATAL, timestamps, UUIDs, {@code BlockPos{...}}, coordinates, thread IDs,
     * hex addresses, and numeric literals are replaced with placeholders so burst repeats collapse
     * cleanly. For INFO/DEBUG, digits are preserved so distinct numbered entries remain separate.
     */
    public static String normalizeSignature(String levelName, int intLevel, String loggerName, String message) {
        String raw = safeString(message, "");
        String base;
        if (intLevel <= Level.WARN.intLevel()) {
            base = raw.replace('\r', ' ').replace('\n', ' ');
            base = TS_ISO_PATTERN.matcher(base).replaceAll("<ts>");
            base = TS_TIME_PATTERN.matcher(base).replaceAll("<ts>");
            base = UUID_PATTERN.matcher(base).replaceAll("<uuid>");
            base = BLOCKPOS_PATTERN.matcher(base).replaceAll("BlockPos{*}");
            base = COORDS_PATTERN.matcher(base).replaceAll("(*,*,*)");
            base = THREAD_ID_PATTERN.matcher(base).replaceAll("Thread[#N,");
            base = HEX_PATTERN.matcher(base).replaceAll("<hex>");
            base = DIGITS_PATTERN.matcher(base).replaceAll("#");
            base = collapseAndLower(base, 180);
        } else {
            base = collapseAndLower(raw, 180);
        }
        return safeString(levelName, "INFO").toUpperCase(Locale.ROOT)
                + "|" + safeString(loggerName, "root").toLowerCase(Locale.ROOT)
                + "|" + base;
    }

    private static String collapseAndLower(String input, int maxLen) {
        int len = input.length();
        StringBuilder sb = new StringBuilder(Math.min(len, maxLen));
        boolean pendingSpace = false;
        for (int i = 0; i < len && sb.length() < maxLen; i++) {
            char c = input.charAt(i);
            if (Character.isWhitespace(c)) {
                pendingSpace = !sb.isEmpty();
            } else {
                if (pendingSpace) {
                    sb.append(' ');
                    pendingSpace = false;
                    if (sb.length() >= maxLen) {
                        break;
                    }
                }
                sb.append(Character.toLowerCase(c));
            }
        }
        return sb.toString();
    }

    /**
     * Delegates to {@link OalgoMindLogNoiseFilter#classifyNoise(String, String, String, String)}
     * so known offline-auth failures are tagged without ever hiding real errors.
     */
    public static String classifyNoiseTag(String loggerName, String levelName, String message, String stacktrace) {
        return classifyNoiseTag(loggerName, null, levelName, message, stacktrace);
    }

    /**
     * Classifies noise using both logger name and thread name while guaranteeing
     * {@code oalgomind}/{@code com.oalgocraft} loggers are never tagged as noise.
     */
    public static String classifyNoiseTag(
            String loggerName,
            String threadName,
            String levelName,
            String message,
            String stacktrace
    ) {
        String safeLogger = safeString(loggerName, "");
        String lowerLogger = safeLogger.trim().toLowerCase(Locale.ROOT);
        if (lowerLogger.startsWith("com.oalgocraft")
                || lowerLogger.startsWith("oalgomind")
                || lowerLogger.startsWith("oalgocraft")) {
            return null;
        }
        String safeLevel = safeString(levelName, "");
        String tag = OalgoMindLogNoiseFilter.classifyNoise(safeLogger, safeLevel, message, stacktrace);
        if (tag == null && threadName != null && !threadName.isBlank()) {
            tag = OalgoMindLogNoiseFilter.classifyNoise(threadName, safeLevel, message, stacktrace);
        }
        return (tag != null && !tag.isBlank()) ? tag.trim() : null;
    }

    private static boolean getBoolFlexible(JsonObject params, String key, boolean fallback) {
        if (params == null || !params.has(key) || params.get(key).isJsonNull()) {
            return fallback;
        }
        try {
            var el = params.get(key);
            if (el.isJsonPrimitive()) {
                if (el.getAsJsonPrimitive().isBoolean()) {
                    return el.getAsBoolean();
                }
                if (el.getAsJsonPrimitive().isString()) {
                    String s = el.getAsString().trim().toLowerCase(Locale.ROOT);
                    if (s.equals("true") || s.equals("1") || s.equals("yes") || s.equals("on")) {
                        return true;
                    }
                    if (s.equals("false") || s.equals("0") || s.equals("no") || s.equals("off")) {
                        return false;
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        return fallback;
    }

    private static String safeString(String s, String fallback) {
        return s != null ? s : fallback;
    }
}
