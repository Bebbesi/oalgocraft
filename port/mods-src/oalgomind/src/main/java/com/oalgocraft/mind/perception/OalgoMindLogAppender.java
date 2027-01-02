package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.locks.StampedLock;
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
 * into fixed-capacity circular ring buffers and publishes them onto the OalgoMind event bus.
 *
 * <p>Optimized for low per-log-line overhead and minimal lock contention:
 * <ul>
 *   <li>Uses {@link StampedLock} with concurrent read-lock queries, O(log N) sequence binary
 *       search, and O(1) incremental per-level/per-logger/per-burst counters.</li>
 *   <li>Uses char-screened fast paths and linear token normalizers in {@link #normalizeSignature}
 *       before falling back to compiled regexes only when matching delimiters exist.</li>
 *   <li>Uses zero-allocation {@link OalgoMindLogNoiseFilter} Trie/DFA classification and
 *       ThreadLocal re-entrancy guards without per-event {@code ThreadLocalMap.remove()} churn.</li>
 * </ul>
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
    private static final String IGNORED_SSE_PREFIX = IGNORED_SSE_LOGGER + ".";
    private static final String TRUNCATION_SUFFIX = "\n... [truncated]";
    private static final byte[] TRUNCATION_SUFFIX_BYTES = TRUNCATION_SUFFIX.getBytes(StandardCharsets.UTF_8);
    private static final LogEntry[] EMPTY_ENTRIES = new LogEntry[0];

    private static final Pattern TS_ISO_PATTERN =
            Pattern.compile("\\b\\d{4}-\\d{2}-\\d{2}[T ]\\d{2}:\\d{2}:\\d{2}(?:[.,]\\d+)?Z?\\b");
    private static final Pattern TS_TIME_PATTERN =
            Pattern.compile("\\b\\d{2}:\\d{2}:\\d{2}(?:[.,]\\d+)?\\b");
    private static final Pattern UUID_PATTERN =
            Pattern.compile("\\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\\b");
    private static final Pattern HEX_PATTERN = Pattern.compile("(?:0x|@)[0-9a-fA-F]{4,}\\b");

    private static final ThreadLocal<boolean[]> IN_APPEND = ThreadLocal.withInitial(() -> new boolean[1]);
    private static volatile OalgoMindLogAppender instance;

    private final StampedLock lock = new StampedLock();
    private final int capacity;
    private final int rawCapacity;
    private final long dedupeWindowMs;
    private final BoundedLogRing buffer;
    private final BoundedLogRing rawBuffer;
    private final Map<String, BurstState> activeBursts = new LinkedHashMap<>();
    private final Map<String, long[]> countsByNoiseTag = new HashMap<>();
    private final Map<String, int[]> bufByLogger = new HashMap<>();

    // Counters mutated exclusively under writeLock, mirrored to volatile fields for lock-free getters.
    private long seqCounter;
    private long rawSeqCounter;
    private long totalCapturedCounter;
    private long totalEmittedCounter;
    private long totalSuppressedCounter;
    private long noiseTotalCounter;
    private long droppedCounter;

    // Incremental in-buffer level counts for O(1) stats() without copying the ring buffer.
    private int bufDebug;
    private int bufInfo;
    private int bufWarn;
    private int bufError;
    private int bufFatal;
    private Map<String, int[]> extraBufLevels;

    private int activePendingBursts;
    private String lastEmittedSignature;
    private volatile long earliestBurstExpiryMs = Long.MAX_VALUE;
    private volatile boolean captureDebug;
    private volatile boolean attached;
    private volatile int currentSize;
    private volatile long currentSeq;
    private volatile long currentTotalCaptured;
    private volatile long currentTotalEmitted;
    private volatile long currentTotalSuppressed;
    private volatile long currentNoiseTotal;
    private volatile long currentDropped;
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

    /** Fixed-capacity circular array ring buffer with O(1) push/evict and O(log N) seq lookup. */
    private static final class BoundedLogRing {
        final LogEntry[] slots;
        final int capacity;
        int head;
        int size;

        BoundedLogRing(int capacity) {
            this.capacity = capacity;
            this.slots = new LogEntry[capacity];
        }

        LogEntry push(LogEntry entry) {
            if (size == capacity) {
                LogEntry evicted = slots[head];
                slots[head] = entry;
                int next = head + 1;
                head = next == capacity ? 0 : next;
                return evicted;
            }
            int tail = head + size;
            if (tail >= capacity) {
                tail -= capacity;
            }
            slots[tail] = entry;
            size++;
            return null;
        }

        LogEntry get(int logicalOffset) {
            int idx = head + logicalOffset;
            if (idx >= capacity) {
                idx -= capacity;
            }
            return slots[idx];
        }

        LogEntry peekFirst() {
            return size > 0 ? slots[head] : null;
        }

        int firstOffsetAfterSeq(long sinceSeq) {
            int n = size;
            if (n == 0 || sinceSeq <= 0L) {
                return 0;
            }
            if (get(0).seq() > sinceSeq) {
                return 0;
            }
            if (get(n - 1).seq() <= sinceSeq) {
                return n;
            }
            int lo = 1;
            int hi = n - 1;
            while (lo < hi) {
                int mid = (lo + hi) >>> 1;
                if (get(mid).seq() <= sinceSeq) {
                    lo = mid + 1;
                } else {
                    hi = mid;
                }
            }
            return lo;
        }

        LogEntry[] copyRange(int startOffset, int len) {
            if (len <= 0) {
                return EMPTY_ENTRIES;
            }
            LogEntry[] out = new LogEntry[len];
            int phys = head + startOffset;
            if (phys >= capacity) {
                phys -= capacity;
            }
            int firstPart = Math.min(len, capacity - phys);
            System.arraycopy(slots, phys, out, 0, firstPart);
            int rem = len - firstPart;
            if (rem > 0) {
                System.arraycopy(slots, 0, out, firstPart, rem);
            }
            return out;
        }

        int clear() {
            int cleared = size;
            if (cleared > 0) {
                if (cleared == capacity) {
                    Arrays.fill(slots, null);
                } else {
                    int firstPart = Math.min(cleared, capacity - head);
                    Arrays.fill(slots, head, head + firstPart, null);
                    int rem = cleared - firstPart;
                    if (rem > 0) {
                        Arrays.fill(slots, 0, rem, null);
                    }
                }
            }
            head = 0;
            size = 0;
            return cleared;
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
        this.buffer = new BoundedLogRing(capacity);
        this.rawBuffer = this.dedupeWindowMs > 0L ? new BoundedLogRing(this.rawCapacity) : null;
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
        return currentSize;
    }

    public long getTotalCaptured() {
        return currentTotalCaptured;
    }

    public long getTotalEmitted() {
        return currentTotalEmitted;
    }

    public long getTotalSuppressed() {
        return currentTotalSuppressed;
    }

    public long getNoiseTotal() {
        return currentNoiseTotal;
    }

    public long getDedupeWindowMs() {
        return dedupeWindowMs;
    }

    public long getDropped() {
        return currentDropped;
    }

    public long getLastSeq() {
        return currentSeq;
    }

    @Override
    public void append(LogEvent event) {
        if (event == null) {
            return;
        }
        boolean[] guard = IN_APPEND.get();
        if (guard[0]) {
            return;
        }
        guard[0] = true;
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
            guard[0] = false;
        }
    }

    /**
     * Records a log entry directly (useful for unit tests and synthetic diagnostics) and publishes
     * it to {@link MindContext} while respecting the re-entrancy guard.
     */
    public LogEntry record(String levelName, String loggerName, String threadName, String message, Throwable thrown) {
        boolean[] guard = IN_APPEND.get();
        if (guard[0]) {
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
        guard[0] = true;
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
            guard[0] = false;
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

        // Avoid ArrayList allocation on the 99%+ 0-publish (suppressed) and 1-publish paths.
        LogEntry singlePublish = null;
        List<LogEntry> multiPublish = null;
        LogEntry result;

        long stamp = lock.writeLock();
        try {
            currentTotalCaptured = ++totalCapturedCounter;
            if (noiseTag != null && !noiseTag.isEmpty()) {
                currentNoiseTotal = ++noiseTotalCounter;
                long[] nc = countsByNoiseTag.get(noiseTag);
                if (nc == null) {
                    countsByNoiseTag.put(noiseTag, new long[]{1L});
                } else {
                    nc[0]++;
                }
            }

            if (dedupeWindowMs > 0L) {
                rawBuffer.push(new LogEntry(
                        ++rawSeqCounter, ts, levelName, intLevel, loggerName, threadName, message, stacktrace, noiseTag, 0
                ));

                // Flush the previous active burst summary when a brand-new signature arrives
                // (consecutive A,A,A,B emits [x2 suppressed] right before B), while letting
                // already-active alternating bursts (A,B,A,B,A,B) batch until window expiry/flush.
                BurstState existing = activeBursts.get(signature);
                if (existing == null && lastEmittedSignature != null && !lastEmittedSignature.equals(signature)) {
                    BurstState prev = activeBursts.get(lastEmittedSignature);
                    if (prev != null && prev.suppressed > 0) {
                        LogEntry summary = emitSummaryLocked(prev, ts);
                        singlePublish = summary;
                    }
                }

                if (ts >= earliestBurstExpiryMs) {
                    if (multiPublish == null && singlePublish != null) {
                        multiPublish = new ArrayList<>(4);
                        multiPublish.add(singlePublish);
                        singlePublish = null;
                    }
                    multiPublish = flushExpiredBurstsLocked(ts, multiPublish, signature);
                }

                if (existing != null && (ts - existing.windowStartMs) < dedupeWindowMs) {
                    if (existing.suppressed++ == 0) {
                        activePendingBursts++;
                    }
                    existing.lastSeenMs = ts;
                    currentTotalSuppressed = ++totalSuppressedCounter;
                    lastEmittedSignature = signature;
                    updateEarliestExpiryLocked(existing.windowStartMs);
                    result = existing.firstEntry;
                } else {
                    if (existing != null) {
                        if (existing.suppressed > 0) {
                            LogEntry summary = emitSummaryLocked(existing, ts);
                            if (multiPublish != null) {
                                multiPublish.add(summary);
                            } else if (singlePublish != null) {
                                multiPublish = new ArrayList<>(3);
                                multiPublish.add(singlePublish);
                                multiPublish.add(summary);
                                singlePublish = null;
                            } else {
                                singlePublish = summary;
                            }
                        }
                        activeBursts.remove(signature);
                    }
                    if (activeBursts.size() >= MAX_ACTIVE_BURSTS) {
                        if (multiPublish == null && singlePublish != null) {
                            multiPublish = new ArrayList<>(4);
                            multiPublish.add(singlePublish);
                            singlePublish = null;
                        }
                        multiPublish = evictOverflowBurstsLocked(ts, multiPublish);
                    }
                    LogEntry entry = appendEntryLocked(ts, levelName, intLevel, loggerName, threadName, message, stacktrace, noiseTag, 0);
                    activeBursts.put(signature, new BurstState(signature, entry, ts));
                    updateEarliestExpiryLocked(ts);
                    lastEmittedSignature = signature;
                    if (multiPublish != null) {
                        multiPublish.add(entry);
                    } else if (singlePublish != null) {
                        multiPublish = new ArrayList<>(2);
                        multiPublish.add(singlePublish);
                        multiPublish.add(entry);
                        singlePublish = null;
                    } else {
                        singlePublish = entry;
                    }
                    result = entry;
                }
            } else {
                LogEntry entry = appendEntryLocked(ts, levelName, intLevel, loggerName, threadName, message, stacktrace, noiseTag, 0);
                rawSeqCounter = entry.seq();
                singlePublish = entry;
                result = entry;
            }
        } finally {
            lock.unlockWrite(stamp);
        }

        // Publish outside lock to avoid lock-order deadlocks with event subscribers.
        if (multiPublish != null) {
            publishEntries(multiPublish);
        } else if (singlePublish != null) {
            publishSingle(singlePublish);
        }
        return result;
    }

    private void updateEarliestExpiryLocked(long windowStartMs) {
        long expiry = saturatingAdd(windowStartMs, dedupeWindowMs);
        if (expiry < earliestBurstExpiryMs) {
            earliestBurstExpiryMs = expiry;
        }
    }

    private static long saturatingAdd(long a, long b) {
        long r = a + b;
        return ((a ^ r) & (b ^ r)) < 0 ? Long.MAX_VALUE : r;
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
        long seq = ++seqCounter;
        LogEntry entry = new LogEntry(seq, ts, levelName, intLevel, loggerName, threadName, message, stacktrace, noiseTag, suppressedCount);
        LogEntry evicted = buffer.push(entry);
        if (evicted != null) {
            currentDropped = ++droppedCounter;
            adjustBufStatsLocked(evicted.level(), evicted.logger(), -1);
        }
        adjustBufStatsLocked(levelName, loggerName, 1);
        currentSize = buffer.size;
        currentSeq = seq;
        currentTotalEmitted = ++totalEmittedCounter;
        if (intLevel <= Level.ERROR.intLevel()) {
            lastError = entry;
            if (noiseTag == null || noiseTag.isEmpty()) {
                lastRealError = entry;
            }
        }
        return entry;
    }

    private void adjustBufStatsLocked(String levelName, String loggerName, int delta) {
        if ("INFO".equals(levelName)) {
            bufInfo += delta;
        } else if ("WARN".equals(levelName)) {
            bufWarn += delta;
        } else if ("ERROR".equals(levelName)) {
            bufError += delta;
        } else if ("DEBUG".equals(levelName)) {
            bufDebug += delta;
        } else if ("FATAL".equals(levelName)) {
            bufFatal += delta;
        } else if (levelName != null) {
            if (delta > 0) {
                if (extraBufLevels == null) {
                    extraBufLevels = new LinkedHashMap<>(4);
                }
                int[] c = extraBufLevels.get(levelName);
                if (c == null) {
                    extraBufLevels.put(levelName, new int[]{delta});
                } else {
                    c[0] += delta;
                }
            } else if (extraBufLevels != null) {
                int[] c = extraBufLevels.get(levelName);
                if (c != null) {
                    c[0] += delta;
                    if (c[0] <= 0) {
                        extraBufLevels.remove(levelName);
                        if (extraBufLevels.isEmpty()) {
                            extraBufLevels = null;
                        }
                    }
                }
            }
        }

        if (loggerName != null) {
            if (delta > 0) {
                int[] lc = bufByLogger.get(loggerName);
                if (lc == null) {
                    bufByLogger.put(loggerName, new int[]{delta});
                } else {
                    lc[0] += delta;
                }
            } else {
                int[] lc = bufByLogger.get(loggerName);
                if (lc != null) {
                    lc[0] += delta;
                    if (lc[0] <= 0) {
                        bufByLogger.remove(loggerName);
                    }
                }
            }
        }
    }

    private LogEntry emitSummaryLocked(BurstState state, long nowMs) {
        int suppressed = state.suppressed;
        if (suppressed > 0) {
            state.suppressed = 0;
            activePendingBursts = Math.max(0, activePendingBursts - 1);
        }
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

    private List<LogEntry> flushExpiredBurstsLocked(long nowMs, List<LogEntry> toPublish, String keepSignature) {
        if (dedupeWindowMs <= 0L || activeBursts.isEmpty()) {
            earliestBurstExpiryMs = Long.MAX_VALUE;
            return toPublish;
        }
        long minExpiry = Long.MAX_VALUE;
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
                    if (toPublish == null) {
                        toPublish = new ArrayList<>(4);
                    }
                    toPublish.add(emitSummaryLocked(st, nowMs));
                }
                it.remove();
                if (sig.equals(lastEmittedSignature)) {
                    lastEmittedSignature = null;
                }
            } else {
                long exp = saturatingAdd(st.windowStartMs, dedupeWindowMs);
                if (exp < minExpiry) {
                    minExpiry = exp;
                }
            }
        }
        earliestBurstExpiryMs = minExpiry;
        return toPublish;
    }

    private List<LogEntry> evictOverflowBurstsLocked(long nowMs, List<LogEntry> toPublish) {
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
                if (toPublish == null) {
                    toPublish = new ArrayList<>(4);
                }
                toPublish.add(emitSummaryLocked(removed, nowMs));
            }
            if (oldestKey.equals(lastEmittedSignature)) {
                lastEmittedSignature = null;
            }
        }
        return toPublish;
    }

    /**
     * Flushes any pending burst summary counts into the ring buffer and event bus.
     */
    public int flushPendingBursts() {
        List<LogEntry> toPublish = null;
        long now = System.currentTimeMillis();
        long stamp = lock.writeLock();
        try {
            if (!activeBursts.isEmpty()) {
                for (BurstState st : activeBursts.values()) {
                    if (st.suppressed > 0) {
                        if (toPublish == null) {
                            toPublish = new ArrayList<>(4);
                        }
                        toPublish.add(emitSummaryLocked(st, now));
                    }
                }
                activeBursts.clear();
            }
            activePendingBursts = 0;
            lastEmittedSignature = null;
            earliestBurstExpiryMs = Long.MAX_VALUE;
        } finally {
            lock.unlockWrite(stamp);
        }
        if (toPublish == null) {
            return 0;
        }
        publishEntries(toPublish);
        return toPublish.size();
    }

    private void publishSingle(LogEntry entry) {
        MindContext ctx = MindContext.get();
        if (!ctx.hasEventSink()) {
            return;
        }
        com.oalgocraft.mind.bridge.EventBusStream bus =
                ctx.events() instanceof com.oalgocraft.mind.bridge.EventBusStream e ? e : null;
        publishOne(ctx, bus, entry);
    }

    private void publishEntries(List<LogEntry> entries) {
        if (entries == null || entries.isEmpty()) {
            return;
        }
        MindContext ctx = MindContext.get();
        if (!ctx.hasEventSink()) {
            return;
        }
        com.oalgocraft.mind.bridge.EventBusStream bus =
                ctx.events() instanceof com.oalgocraft.mind.bridge.EventBusStream e ? e : null;
        for (int i = 0, n = entries.size(); i < n; i++) {
            publishOne(ctx, bus, entries.get(i));
        }
    }

    private static void publishOne(
            MindContext ctx,
            com.oalgocraft.mind.bridge.EventBusStream bus,
            LogEntry entry
    ) {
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

    public int clear() {
        long stamp = lock.writeLock();
        try {
            int cleared = buffer.clear();
            if (rawBuffer != null) {
                rawBuffer.clear();
            }
            activeBursts.clear();
            countsByNoiseTag.clear();
            bufByLogger.clear();
            bufDebug = 0;
            bufInfo = 0;
            bufWarn = 0;
            bufError = 0;
            bufFatal = 0;
            extraBufLevels = null;
            activePendingBursts = 0;
            lastEmittedSignature = null;
            earliestBurstExpiryMs = Long.MAX_VALUE;
            currentSize = 0;
            lastError = null;
            lastRealError = null;
            noiseTotalCounter = 0L;
            currentNoiseTotal = 0L;
            return cleared;
        } finally {
            lock.unlockWrite(stamp);
        }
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
        boolean unfiltered = includeNoise && minLevel == null && needle == null && loggerNeedle == null;

        List<LogEntry> flushed = null;
        LogEntry[] slice;
        boolean fastHasMore = false;
        long currentLastSeq;
        long rawCapturedSnap;
        long suppressedSnap;
        long noiseSnap;
        long now = System.currentTimeMillis();
        boolean needsFlush = dedupeWindowMs > 0L && now >= earliestBurstExpiryMs;
        long stamp = needsFlush ? lock.writeLock() : lock.readLock();
        try {
            if (needsFlush && now >= earliestBurstExpiryMs) {
                flushed = flushExpiredBurstsLocked(now, null, null);
            }
            boolean useRaw = !dedupe && rawBuffer != null;
            BoundedLogRing source = useRaw ? rawBuffer : buffer;
            currentLastSeq = useRaw ? rawSeqCounter : seqCounter;
            rawCapturedSnap = totalCapturedCounter;
            suppressedSnap = totalSuppressedCounter;
            noiseSnap = noiseTotalCounter;
            int startOffset = since > 0L ? source.firstOffsetAfterSeq(since) : 0;
            int available = source.size - startOffset;
            if (available <= 0) {
                slice = EMPTY_ENTRIES;
            } else if (unfiltered) {
                fastHasMore = available > clampedLimit;
                int toCopy = Math.min(available, clampedLimit);
                int copyStart = since > 0L ? startOffset : (source.size - toCopy);
                slice = source.copyRange(copyStart, toCopy);
            } else {
                slice = source.copyRange(startOffset, available);
            }
        } finally {
            if (needsFlush) {
                lock.unlockWrite(stamp);
            } else {
                lock.unlockRead(stamp);
            }
        }
        if (flushed != null) {
            publishEntries(flushed);
        }

        boolean hasMore;
        JsonArray arr = new JsonArray();
        long nextSince = since > 0L ? since : currentLastSeq;

        if (unfiltered) {
            hasMore = fastHasMore;
            for (LogEntry e : slice) {
                arr.add(e.toJson());
                if (e.seq() > nextSince) {
                    nextSince = e.seq();
                }
            }
        } else {
            int minLevelInt = minLevel != null ? minLevel.intLevel() : 0;
            List<LogEntry> matches = new ArrayList<>(Math.min(slice.length, clampedLimit));
            for (LogEntry entry : slice) {
                if (!includeNoise && entry.noiseTag() != null && !entry.noiseTag().isEmpty()) {
                    continue;
                }
                if (minLevel != null) {
                    if (exactLevel) {
                        if (entry.levelInt() != minLevelInt) {
                            continue;
                        }
                    } else if (entry.levelInt() > minLevelInt) {
                        continue;
                    }
                }
                if (loggerNeedle != null
                        && !OalgoMindLogNoiseFilter.containsIgnoreCaseAscii(entry.logger(), loggerNeedle)) {
                    continue;
                }
                if (needle != null && !matchesSearch(entry, needle)) {
                    continue;
                }
                matches.add(entry);
            }

            hasMore = matches.size() > clampedLimit;
            int from;
            int to;
            if (since > 0L) {
                from = 0;
                to = Math.min(matches.size(), clampedLimit);
            } else {
                // Without a cursor, return the most recent entries in ascending seq order.
                to = matches.size();
                from = hasMore ? to - clampedLimit : 0;
            }
            for (int i = from; i < to; i++) {
                LogEntry e = matches.get(i);
                arr.add(e.toJson());
                if (e.seq() > nextSince) {
                    nextSince = e.seq();
                }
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
        out.addProperty("rawCaptured", rawCapturedSnap);
        out.addProperty("suppressedCount", suppressedSnap);
        out.addProperty("noiseTotal", noiseSnap);
        return out;
    }

    public JsonObject stats() {
        List<LogEntry> flushed = null;
        int size;
        int pendingBursts;
        long oldestSeq = 0L;
        long currentLastSeq;
        long totCaptured;
        long totEmitted;
        long totSuppressed;
        long totNoise;
        long totDropped;
        int dbg;
        int inf;
        int wrn;
        int err;
        int fat;
        LogEntry latestErr;
        LogEntry latestRealErr;
        Map<String, Integer> extraLevelsCopy = null;
        Map<String, Long> byNoise;
        List<Map.Entry<String, Integer>> loggerCounts;

        long now = System.currentTimeMillis();
        boolean needsFlush = dedupeWindowMs > 0L && now >= earliestBurstExpiryMs;

        long stamp = needsFlush ? lock.writeLock() : lock.readLock();
        try {
            if (needsFlush && now >= earliestBurstExpiryMs) {
                flushed = flushExpiredBurstsLocked(now, null, null);
            }
            size = buffer.size;
            currentLastSeq = seqCounter;
            totCaptured = totalCapturedCounter;
            totEmitted = totalEmittedCounter;
            totSuppressed = totalSuppressedCounter;
            totNoise = noiseTotalCounter;
            totDropped = droppedCounter;
            dbg = bufDebug;
            inf = bufInfo;
            wrn = bufWarn;
            err = bufError;
            fat = bufFatal;
            pendingBursts = activePendingBursts;
            latestErr = lastError;
            latestRealErr = lastRealError;

            LogEntry first = buffer.peekFirst();
            if (first != null) {
                oldestSeq = first.seq();
            }
            if (extraBufLevels != null && !extraBufLevels.isEmpty()) {
                extraLevelsCopy = new LinkedHashMap<>(extraBufLevels.size());
                for (Map.Entry<String, int[]> en : extraBufLevels.entrySet()) {
                    if (en.getValue()[0] > 0) {
                        extraLevelsCopy.put(en.getKey(), en.getValue()[0]);
                    }
                }
            }
            byNoise = new LinkedHashMap<>(countsByNoiseTag.size());
            for (Map.Entry<String, long[]> en : countsByNoiseTag.entrySet()) {
                byNoise.put(en.getKey(), en.getValue()[0]);
            }
            loggerCounts = new ArrayList<>(bufByLogger.size());
            for (Map.Entry<String, int[]> en : bufByLogger.entrySet()) {
                if (en.getValue()[0] > 0) {
                    loggerCounts.add(Map.entry(en.getKey(), en.getValue()[0]));
                }
            }
        } finally {
            if (needsFlush) {
                lock.unlockWrite(stamp);
            } else {
                lock.unlockRead(stamp);
            }
        }

        if (flushed != null) {
            publishEntries(flushed);
        }

        JsonObject levelObj = new JsonObject();
        levelObj.addProperty("DEBUG", dbg);
        levelObj.addProperty("INFO", inf);
        levelObj.addProperty("WARN", wrn);
        levelObj.addProperty("ERROR", err);
        levelObj.addProperty("FATAL", fat);
        if (extraLevelsCopy != null) {
            for (Map.Entry<String, Integer> en : extraLevelsCopy.entrySet()) {
                levelObj.addProperty(en.getKey(), en.getValue());
            }
        }

        JsonObject noiseObj = new JsonObject();
        for (Map.Entry<String, Long> en : byNoise.entrySet()) {
            noiseObj.addProperty(en.getKey(), en.getValue());
        }

        loggerCounts.sort(Map.Entry.<String, Integer>comparingByValue(Comparator.reverseOrder())
                .thenComparing(Map.Entry::getKey));
        JsonArray topLoggers = new JsonArray();
        int topN = Math.min(10, loggerCounts.size());
        for (int i = 0; i < topN; i++) {
            Map.Entry<String, Integer> en = loggerCounts.get(i);
            JsonObject item = new JsonObject();
            item.addProperty("logger", en.getKey());
            item.addProperty("count", en.getValue());
            topLoggers.add(item);
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("attached", attached);
        out.addProperty("captureDebug", captureDebug);
        out.addProperty("capacity", capacity);
        out.addProperty("size", size);
        out.addProperty("totalCaptured", totCaptured);
        out.addProperty("rawCaptured", totCaptured);
        out.addProperty("emittedCount", totEmitted);
        out.addProperty("dedupedCaptured", totEmitted);
        out.addProperty("suppressedCount", totSuppressed);
        out.addProperty("activeBurstCount", pendingBursts);
        out.addProperty("dedupeWindowMs", dedupeWindowMs);
        out.addProperty("noiseTotal", totNoise);
        out.add("countsByNoiseTag", noiseObj);
        out.addProperty("dropped", totDropped);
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
        out.addProperty("lastSeq", getLastSeq());
        return out;
    }

    public static boolean isIgnoredLogger(String loggerName) {
        if (loggerName == null || loggerName.isEmpty()) {
            return false;
        }
        return loggerName.equals(IGNORED_SSE_LOGGER) || loggerName.startsWith(IGNORED_SSE_PREFIX);
    }

    /**
     * Truncates a string safely at {@code maxBytes} UTF-8 bytes without splitting code points or
     * surrogate pairs, appending a truncation marker when shortened.
     */
    public static String truncateUtf8(String text, int maxBytes) {
        if (text == null || text.isEmpty() || maxBytes <= 0) {
            return "";
        }
        if (text.length() * 3L <= maxBytes) {
            return text;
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
        if (OalgoMindLogNoiseFilter.containsIgnoreCaseAscii(entry.message(), needle)) {
            return true;
        }
        if (OalgoMindLogNoiseFilter.containsIgnoreCaseAscii(entry.logger(), needle)) {
            return true;
        }
        if (OalgoMindLogNoiseFilter.containsIgnoreCaseAscii(entry.thread(), needle)) {
            return true;
        }
        return entry.stacktrace() != null
                && OalgoMindLogNoiseFilter.containsIgnoreCaseAscii(entry.stacktrace(), needle);
    }

    private static Level parseLevelOrNull(String levelStr) {
        if (levelStr == null || levelStr.isEmpty()) {
            return null;
        }
        switch (levelStr) {
            case "INFO":
                return Level.INFO;
            case "WARN":
                return Level.WARN;
            case "ERROR":
                return Level.ERROR;
            case "FATAL":
                return Level.FATAL;
            case "DEBUG":
                return Level.DEBUG;
            case "ALL":
                return null;
            default:
                break;
        }
        if (levelStr.isBlank()) {
            return null;
        }
        String upper = levelStr.trim().toUpperCase(Locale.ROOT);
        if ("ALL".equals(upper)) {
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
     * cleanly. Uses fast single-pass char screening and linear token replacement before falling
     * back to compiled regexes only when matching delimiters are present. For INFO/DEBUG, digits
     * are preserved so distinct numbered entries remain separate.
     */
    public static String normalizeSignature(String levelName, int intLevel, String loggerName, String message) {
        String lvl = safeString(levelName, "INFO");
        String log = safeString(loggerName, "root");
        String raw = safeString(message, "");

        StringBuilder out = new StringBuilder(lvl.length() + log.length() + Math.min(raw.length(), 180) + 2);
        appendUpperAsciiFast(out, lvl);
        out.append('|');
        appendLowerAsciiFast(out, log);
        out.append('|');

        if (raw.isEmpty()) {
            return out.toString();
        }
        if (intLevel > Level.WARN.intLevel()) {
            appendCollapsedLower(out, raw, 180);
            return out.toString();
        }

        // Single-pass char screen so compiled regexes only run when their delimiters actually appear.
        int rawLen = raw.length();
        boolean hasCrLf = false;
        int digitCount = 0;
        int dashCount = 0;
        int colonCount = 0;
        int commaCount = 0;
        boolean hasOpenParen = false;
        boolean hasCloseParen = false;
        boolean hasOpenBrace = false;
        boolean hasCloseBrace = false;
        boolean hasOpenBracket = false;
        boolean hasHash = false;
        boolean hasAt = false;
        boolean hasZeroX = false;
        char prev = 0;

        for (int i = 0; i < rawLen; i++) {
            char c = raw.charAt(i);
            if (c >= '0' && c <= '9') {
                digitCount++;
            } else {
                switch (c) {
                    case '\r', '\n' -> hasCrLf = true;
                    case '-' -> dashCount++;
                    case ':' -> colonCount++;
                    case ',' -> commaCount++;
                    case '(' -> hasOpenParen = true;
                    case ')' -> hasCloseParen = true;
                    case '{' -> hasOpenBrace = true;
                    case '}' -> hasCloseBrace = true;
                    case '[' -> hasOpenBracket = true;
                    case '#' -> hasHash = true;
                    case '@' -> hasAt = true;
                    case 'x' -> {
                        if (prev == '0') {
                            hasZeroX = true;
                        }
                    }
                    default -> {
                    }
                }
            }
            prev = c;
        }

        String base = hasCrLf ? raw.replace('\r', ' ').replace('\n', ' ') : raw;
        if (digitCount >= 6 && colonCount >= 2) {
            if (dashCount >= 2 && base.length() >= 19) {
                base = TS_ISO_PATTERN.matcher(base).replaceAll("<ts>");
            }
            if (base.length() >= 8) {
                base = TS_TIME_PATTERN.matcher(base).replaceAll("<ts>");
            }
        }
        if (dashCount >= 4 && base.length() >= 36) {
            base = UUID_PATTERN.matcher(base).replaceAll("<uuid>");
        }
        if (hasOpenBrace && hasCloseBrace) {
            base = replaceBlockPosFast(base);
        }
        if (hasOpenParen && hasCloseParen && digitCount >= 3 && commaCount >= 2) {
            base = replaceCoordsFast(base);
        }
        if (hasOpenBracket && hasHash && digitCount >= 1 && commaCount >= 1) {
            base = replaceThreadIdFast(base);
        }
        if (hasAt || hasZeroX) {
            base = HEX_PATTERN.matcher(base).replaceAll("<hex>");
        }

        if (digitCount > 0) {
            appendDigitsReplacedCollapsedLower(out, base, 180);
        } else {
            appendCollapsedLower(out, base, 180);
        }
        return out.toString();
    }

    private static String replaceBlockPosFast(String s) {
        int idx = s.indexOf("BlockPos{");
        if (idx < 0) {
            return s;
        }
        StringBuilder sb = null;
        int copied = 0;
        while (idx >= 0) {
            int close = s.indexOf('}', idx + 9);
            if (close < 0) {
                break;
            }
            if (sb == null) {
                sb = new StringBuilder(s.length());
            }
            sb.append(s, copied, idx).append("BlockPos{*}");
            copied = close + 1;
            idx = s.indexOf("BlockPos{", copied);
        }
        if (sb == null) {
            return s;
        }
        sb.append(s, copied, s.length());
        return sb.toString();
    }

    private static String replaceCoordsFast(String s) {
        int len = s.length();
        int idx = s.indexOf('(');
        StringBuilder sb = null;
        int copied = 0;
        while (idx >= 0) {
            int end = matchCoordsEnd(s, idx + 1, len);
            if (end >= 0) {
                if (sb == null) {
                    sb = new StringBuilder(len);
                }
                sb.append(s, copied, idx).append("(*,*,*)");
                copied = end;
                idx = s.indexOf('(', end);
            } else {
                idx = s.indexOf('(', idx + 1);
            }
        }
        if (sb == null) {
            return s;
        }
        sb.append(s, copied, len);
        return sb.toString();
    }

    private static int matchCoordsEnd(String s, int p, int len) {
        p = skipRegexSpace(s, p, len);
        p = matchSignedNumber(s, p, len);
        if (p < 0) {
            return -1;
        }
        p = skipRegexSpace(s, p, len);
        if (p >= len || s.charAt(p) != ',') {
            return -1;
        }
        p = skipRegexSpace(s, p + 1, len);
        p = matchSignedNumber(s, p, len);
        if (p < 0) {
            return -1;
        }
        p = skipRegexSpace(s, p, len);
        if (p >= len || s.charAt(p) != ',') {
            return -1;
        }
        p = skipRegexSpace(s, p + 1, len);
        p = matchSignedNumber(s, p, len);
        if (p < 0) {
            return -1;
        }
        p = skipRegexSpace(s, p, len);
        if (p >= len || s.charAt(p) != ')') {
            return -1;
        }
        return p + 1;
    }

    private static int skipRegexSpace(String s, int p, int len) {
        while (p < len) {
            char c = s.charAt(p);
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\u000B') {
                p++;
            } else {
                break;
            }
        }
        return p;
    }

    private static int matchSignedNumber(String s, int p, int len) {
        if (p < len && s.charAt(p) == '-') {
            p++;
        }
        int startDigits = p;
        while (p < len && isAsciiDigit(s.charAt(p))) {
            p++;
        }
        if (p == startDigits) {
            return -1;
        }
        if (p + 1 < len && s.charAt(p) == '.' && isAsciiDigit(s.charAt(p + 1))) {
            p += 2;
            while (p < len && isAsciiDigit(s.charAt(p))) {
                p++;
            }
        }
        return p;
    }

    private static String replaceThreadIdFast(String s) {
        int len = s.length();
        int idx = s.indexOf("Thread[#");
        if (idx < 0) {
            return s;
        }
        StringBuilder sb = null;
        int copied = 0;
        while (idx >= 0) {
            int p = idx + 8;
            int digitStart = p;
            while (p < len && isAsciiDigit(s.charAt(p))) {
                p++;
            }
            if (p > digitStart && p < len && s.charAt(p) == ',') {
                if (sb == null) {
                    sb = new StringBuilder(len);
                }
                sb.append(s, copied, idx).append("Thread[#N,");
                copied = p + 1;
                idx = s.indexOf("Thread[#", copied);
            } else {
                idx = s.indexOf("Thread[#", idx + 8);
            }
        }
        if (sb == null) {
            return s;
        }
        sb.append(s, copied, len);
        return sb.toString();
    }

    private static void appendDigitsReplacedCollapsedLower(StringBuilder sb, String input, int maxLen) {
        int len = input.length();
        int written = 0;
        boolean pendingSpace = false;
        int i = 0;
        while (i < len && written < maxLen) {
            char c = input.charAt(i);
            if (Character.isWhitespace(c)) {
                pendingSpace = written > 0;
                i++;
                continue;
            }
            if (pendingSpace) {
                sb.append(' ');
                written++;
                pendingSpace = false;
                if (written >= maxLen) {
                    break;
                }
            }
            if (isAsciiDigit(c) || (c == '-' && i + 1 < len && isAsciiDigit(input.charAt(i + 1)))) {
                if (c == '-') {
                    i++;
                }
                while (i < len && isAsciiDigit(input.charAt(i))) {
                    i++;
                }
                if (i + 1 < len && input.charAt(i) == '.' && isAsciiDigit(input.charAt(i + 1))) {
                    i += 2;
                    while (i < len && isAsciiDigit(input.charAt(i))) {
                        i++;
                    }
                }
                sb.append('#');
                written++;
            } else {
                sb.append(OalgoMindLogNoiseFilter.toLowerAsciiFast(c));
                written++;
                i++;
            }
        }
    }

    private static void appendCollapsedLower(StringBuilder sb, String input, int maxLen) {
        int len = input.length();
        int written = 0;
        boolean pendingSpace = false;
        for (int i = 0; i < len && written < maxLen; i++) {
            char c = input.charAt(i);
            if (Character.isWhitespace(c)) {
                pendingSpace = written > 0;
            } else {
                if (pendingSpace) {
                    sb.append(' ');
                    written++;
                    pendingSpace = false;
                    if (written >= maxLen) {
                        break;
                    }
                }
                sb.append(OalgoMindLogNoiseFilter.toLowerAsciiFast(c));
                written++;
            }
        }
    }

    private static void appendUpperAsciiFast(StringBuilder sb, String s) {
        for (int i = 0, n = s.length(); i < n; i++) {
            char c = s.charAt(i);
            if (c <= 0x7F) {
                sb.append((c >= 'a' && c <= 'z') ? (char) (c - 32) : c);
            } else {
                sb.append(Character.toUpperCase(c));
            }
        }
    }

    private static void appendLowerAsciiFast(StringBuilder sb, String s) {
        for (int i = 0, n = s.length(); i < n; i++) {
            sb.append(OalgoMindLogNoiseFilter.toLowerAsciiFast(s.charAt(i)));
        }
    }

    private static boolean isAsciiDigit(char c) {
        return c >= '0' && c <= '9';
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
        String tag = OalgoMindLogNoiseFilter.classifyNoise(
                safeString(loggerName, ""),
                threadName,
                safeString(levelName, ""),
                message,
                stacktrace
        );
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
