package com.oalgocraft.mind.companion.debug;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.perception.OalgoMindLogNoiseFilter;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.locks.StampedLock;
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
 * Dedicated-server-safe Log4j2 WARN/ERROR/FATAL ring buffer for live mod smoke tests
 * and server diagnostics.
 *
 * <p>Uses a fixed-capacity circular array ring buffer with {@link StampedLock} (lock-free
 * optimistic reads for stats/counters, O(log N) sequence binary search for cursor queries, and
 * ultra-short O(1) writes), ignores {@code oalgomind.sse}, guards against thread re-entrancy
 * without per-event ThreadLocal churn, bounds stacktrace size, and never writes to disk or
 * references client-only classes.
 */
public final class OalgoServerLogAppender extends AbstractAppender {
    public static final String APPENDER_NAME = "OalgoServerLogAppender";
    public static final String IGNORED_SSE_LOGGER = "oalgomind.sse";
    public static final int DEFAULT_CAPACITY = 2_048;
    public static final int MAX_STACKTRACE_BYTES = 8_192;
    public static final int DEFAULT_QUERY_LIMIT = 100;
    private static final String IGNORED_SSE_PREFIX = IGNORED_SSE_LOGGER + ".";
    private static final String TRUNCATION_SUFFIX = "\n... [truncated]";
    private static final byte[] TRUNCATION_SUFFIX_BYTES = TRUNCATION_SUFFIX.getBytes(StandardCharsets.UTF_8);
    private static final LogEntry[] EMPTY_ENTRIES = new LogEntry[0];

    private static final ThreadLocal<boolean[]> IN_APPEND = ThreadLocal.withInitial(() -> new boolean[1]);
    private static volatile OalgoServerLogAppender instance;

    private final StampedLock lock = new StampedLock();
    private final int capacity;
    private final LogEntry[] ring;
    private int head;
    private int count;

    // Monotonic counters guarded by writeLock (published via volatile mirrors for lock-free getters).
    private long seqCounter;
    private long totalWarnCounter;
    private long totalErrorCounter;
    private long totalFatalCounter;
    private long droppedCounter;

    // Incremental in-buffer level counts for O(1) lock-free stats().
    private int bufWarn;
    private int bufError;
    private int bufFatal;
    private Map<String, int[]> extraBufLevels;

    private volatile boolean attached;
    private volatile int currentSize;
    private volatile long currentSeq;
    private volatile long currentDropped;
    private volatile LogEntry lastError;

    public record LogEntry(
            long seq,
            long timestampMs,
            String level,
            int levelInt,
            String logger,
            String thread,
            String message,
            String stacktrace,
            String noiseTag
    ) {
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
            return o;
        }
    }

    public OalgoServerLogAppender() {
        this(DEFAULT_CAPACITY);
    }

    public OalgoServerLogAppender(int capacity) {
        super(APPENDER_NAME, null, null, true, Property.EMPTY_ARRAY);
        if (capacity <= 0) {
            throw new IllegalArgumentException("capacity must be > 0, got " + capacity);
        }
        this.capacity = capacity;
        this.ring = new LogEntry[capacity];
    }

    /**
     * Installs (or re-attaches) the singleton appender on the active Log4j2 root logger.
     */
    public static synchronized OalgoServerLogAppender install() {
        return install(DEFAULT_CAPACITY);
    }

    public static synchronized OalgoServerLogAppender install(int capacity) {
        int safeCap = capacity > 0 ? capacity : DEFAULT_CAPACITY;
        OalgoServerLogAppender current = instance;
        if (current == null || current.capacity != safeCap) {
            if (current != null) {
                current.detach();
                current.clear();
            }
            current = new OalgoServerLogAppender(safeCap);
            instance = current;
        }
        current.attach();
        return current;
    }

    /**
     * Detaches, stops, clears, and releases the singleton appender.
     */
    public static synchronized void uninstall() {
        OalgoServerLogAppender current = instance;
        instance = null;
        if (current != null) {
            current.detach();
            current.clear();
        }
    }

    public static OalgoServerLogAppender getInstance() {
        return instance;
    }

    public synchronized void attach() {
        try {
            org.apache.logging.log4j.spi.LoggerContext spiCtx = LogManager.getContext(false);
            if (!(spiCtx instanceof LoggerContext ctx)) {
                attached = false;
                return;
            }
            if (!isStarted()) {
                start();
            }
            Configuration config = ctx.getConfiguration();
            if (config == null) {
                attached = false;
                return;
            }
            config.addAppender(this);
            LoggerConfig root = config.getRootLogger();
            root.removeAppender(getName());
            root.addAppender(this, Level.WARN, null);
            ctx.updateLoggers();
            attached = true;
        } catch (Throwable ignored) {
            attached = false;
        }
    }

    public synchronized void detach() {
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

    public int getCapacity() {
        return capacity;
    }

    public int size() {
        return currentSize;
    }

    public long getLastSeq() {
        return currentSeq;
    }

    public long snapshotCursor() {
        return currentSeq;
    }

    public long getDropped() {
        return currentDropped;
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
            if (intLevel <= 0 || intLevel > Level.WARN.intLevel()) {
                return;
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
            // Never propagate logging failures back into Log4j2.
        } finally {
            guard[0] = false;
        }
    }

    /**
     * Records a WARN/ERROR/FATAL entry directly (useful for unit tests and synthetic smoke tests).
     * Returns {@code null} for levels below WARN or ignored loggers.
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
        Level level = Level.toLevel(levelName, Level.WARN);
        int intLevel = level.intLevel();
        if (intLevel <= 0 || intLevel > Level.WARN.intLevel()) {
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
        String noiseTag = null;
        try {
            noiseTag = OalgoMindLogNoiseFilter.classifyNoise(loggerName, levelName, message, stacktrace);
        } catch (Throwable ignored) {
        }
        long stamp = lock.writeLock();
        try {
            long seq = ++seqCounter;
            LogEntry entry = new LogEntry(seq, ts, levelName, intLevel, loggerName, threadName, message, stacktrace, noiseTag);
            if (count == capacity) {
                LogEntry evicted = ring[head];
                if (evicted != null) {
                    adjustBufLevelLocked(evicted.level(), -1);
                }
                ring[head] = entry;
                int nextHead = head + 1;
                head = nextHead == capacity ? 0 : nextHead;
                droppedCounter++;
                currentDropped = droppedCounter;
            } else {
                int tail = head + count;
                if (tail >= capacity) {
                    tail -= capacity;
                }
                ring[tail] = entry;
                count++;
                currentSize = count;
            }
            adjustBufLevelLocked(levelName, 1);
            if (intLevel <= Level.FATAL.intLevel()) {
                totalFatalCounter++;
                lastError = entry;
            } else if (intLevel <= Level.ERROR.intLevel()) {
                totalErrorCounter++;
                lastError = entry;
            } else {
                totalWarnCounter++;
            }
            currentSeq = seq;
            return entry;
        } finally {
            lock.unlockWrite(stamp);
        }
    }

    public int clear() {
        long stamp = lock.writeLock();
        try {
            int cleared = count;
            if (cleared > 0) {
                if (cleared == capacity) {
                    Arrays.fill(ring, null);
                } else {
                    int firstPart = Math.min(cleared, capacity - head);
                    Arrays.fill(ring, head, head + firstPart, null);
                    int rem = cleared - firstPart;
                    if (rem > 0) {
                        Arrays.fill(ring, 0, rem, null);
                    }
                }
            }
            head = 0;
            count = 0;
            bufWarn = 0;
            bufError = 0;
            bufFatal = 0;
            extraBufLevels = null;
            currentSize = 0;
            lastError = null;
            return cleared;
        } finally {
            lock.unlockWrite(stamp);
        }
    }

    /**
     * Returns entries recorded strictly after {@code sinceSeq}, capped at {@code limit}.
     */
    public List<LogEntry> entriesSince(long sinceSeq, int limit) {
        int clamped = Math.max(1, Math.min(capacity, limit <= 0 ? DEFAULT_QUERY_LIMIT : limit));
        long optStamp = lock.tryOptimisticRead();
        int optCount = count;
        long optSeq = seqCounter;
        if ((optCount == 0 || sinceSeq >= optSeq) && lock.validate(optStamp)) {
            return List.of();
        }
        LogEntry[] slice;
        long stamp = lock.readLock();
        try {
            int n = count;
            if (n == 0 || sinceSeq >= seqCounter) {
                return List.of();
            }
            int firstOffset = sinceSeq > 0L ? firstOffsetAfterSeqLocked(sinceSeq) : 0;
            int available = n - firstOffset;
            if (available <= 0) {
                return List.of();
            }
            int toCopy = Math.min(available, clamped);
            int copyStart = n - toCopy;
            slice = copyRangeLocked(copyStart, toCopy);
        } finally {
            lock.unlockRead(stamp);
        }
        return List.of(slice);
    }

    public JsonObject queryRecent(long sinceSeq, int limit, String levelFilter, String search) {
        int clamped = Math.max(1, Math.min(capacity, limit <= 0 ? DEFAULT_QUERY_LIMIT : limit));
        Level minLevel = parseLevelOrNull(levelFilter);
        int minLevelInt = minLevel != null ? minLevel.intLevel() : Integer.MAX_VALUE;
        String needle = (search == null || search.isBlank()) ? null : search.trim().toLowerCase(Locale.ROOT);

        LogEntry[] suffix;
        int bufferSize;
        long currentLastSeq;
        long currentDrop;
        long stamp = lock.readLock();
        try {
            bufferSize = count;
            currentLastSeq = seqCounter;
            currentDrop = droppedCounter;
            if (bufferSize == 0 || (sinceSeq > 0L && sinceSeq >= currentLastSeq)) {
                suffix = EMPTY_ENTRIES;
            } else {
                int startOffset = sinceSeq > 0L ? firstOffsetAfterSeqLocked(sinceSeq) : 0;
                int len = bufferSize - startOffset;
                suffix = len > 0 ? copyRangeLocked(startOffset, len) : EMPTY_ENTRIES;
            }
        } finally {
            lock.unlockRead(stamp);
        }

        List<LogEntry> matched = new ArrayList<>(Math.min(suffix.length, clamped));
        int warnCount = 0;
        int errorCount = 0;
        int fatalCount = 0;
        int fatalInt = Level.FATAL.intLevel();
        int errorInt = Level.ERROR.intLevel();

        for (LogEntry e : suffix) {
            if (e.levelInt() > minLevelInt) {
                continue;
            }
            if (needle != null && !matches(e, needle)) {
                continue;
            }
            matched.add(e);
            if (e.levelInt() <= fatalInt) {
                fatalCount++;
            } else if (e.levelInt() <= errorInt) {
                errorCount++;
            } else {
                warnCount++;
            }
        }

        boolean hasMore = matched.size() > clamped;
        int startIdx = hasMore ? matched.size() - clamped : 0;

        JsonArray entries = new JsonArray();
        for (int i = startIdx; i < matched.size(); i++) {
            entries.add(matched.get(i).toJson());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("reportType", "server_logs");
        out.addProperty("attached", attached);
        out.addProperty("capacity", capacity);
        out.addProperty("bufferSize", bufferSize);
        out.addProperty("lastSeq", currentLastSeq);
        out.addProperty("dropped", currentDrop);
        out.addProperty("count", entries.size());
        out.addProperty("hasMore", hasMore);
        out.addProperty("warnCount", warnCount);
        out.addProperty("errorCount", errorCount);
        out.addProperty("fatalCount", fatalCount);
        out.add("entries", entries);
        return out;
    }

    public JsonObject stats() {
        int size;
        long lastSeq;
        long drop;
        long totWarn;
        long totError;
        long totFatal;
        int w;
        int e;
        int f;
        LogEntry latest;
        Map<String, Integer> extraCopy = null;

        long stamp = lock.tryOptimisticRead();
        size = count;
        lastSeq = seqCounter;
        drop = droppedCounter;
        totWarn = totalWarnCounter;
        totError = totalErrorCounter;
        totFatal = totalFatalCounter;
        w = bufWarn;
        e = bufError;
        f = bufFatal;
        latest = lastError;
        boolean hasExtra = extraBufLevels != null;
        if (hasExtra || !lock.validate(stamp)) {
            stamp = lock.readLock();
            try {
                size = count;
                lastSeq = seqCounter;
                drop = droppedCounter;
                totWarn = totalWarnCounter;
                totError = totalErrorCounter;
                totFatal = totalFatalCounter;
                w = bufWarn;
                e = bufError;
                f = bufFatal;
                latest = lastError;
                if (extraBufLevels != null && !extraBufLevels.isEmpty()) {
                    extraCopy = new LinkedHashMap<>(extraBufLevels.size());
                    for (Map.Entry<String, int[]> en : extraBufLevels.entrySet()) {
                        if (en.getValue()[0] > 0) {
                            extraCopy.put(en.getKey(), en.getValue()[0]);
                        }
                    }
                }
            } finally {
                lock.unlockRead(stamp);
            }
        }

        JsonObject levels = new JsonObject();
        levels.addProperty("WARN", w);
        levels.addProperty("ERROR", e);
        levels.addProperty("FATAL", f);
        if (extraCopy != null) {
            for (Map.Entry<String, Integer> en : extraCopy.entrySet()) {
                levels.addProperty(en.getKey(), en.getValue());
            }
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("reportType", "server_logs");
        out.addProperty("attached", attached);
        out.addProperty("capacity", capacity);
        out.addProperty("size", size);
        out.addProperty("lastSeq", lastSeq);
        out.addProperty("dropped", drop);
        out.addProperty("totalWarn", totWarn);
        out.addProperty("totalError", totError);
        out.addProperty("totalFatal", totFatal);
        out.add("byLevel", levels);
        if (latest != null) {
            out.add("lastError", latest.toJson());
        }
        return out;
    }

    private void adjustBufLevelLocked(String levelName, int delta) {
        if ("WARN".equals(levelName)) {
            bufWarn += delta;
        } else if ("ERROR".equals(levelName)) {
            bufError += delta;
        } else if ("FATAL".equals(levelName)) {
            bufFatal += delta;
        } else if (levelName != null) {
            if (delta > 0) {
                if (extraBufLevels == null) {
                    extraBufLevels = new LinkedHashMap<>(4);
                }
                int[] counter = extraBufLevels.get(levelName);
                if (counter == null) {
                    extraBufLevels.put(levelName, new int[]{delta});
                } else {
                    counter[0] += delta;
                }
            } else if (extraBufLevels != null) {
                int[] counter = extraBufLevels.get(levelName);
                if (counter != null) {
                    counter[0] += delta;
                    if (counter[0] <= 0) {
                        extraBufLevels.remove(levelName);
                        if (extraBufLevels.isEmpty()) {
                            extraBufLevels = null;
                        }
                    }
                }
            }
        }
    }

    private LogEntry entryAtLocked(int logicalOffset) {
        int idx = head + logicalOffset;
        if (idx >= capacity) {
            idx -= capacity;
        }
        return ring[idx];
    }

    private int firstOffsetAfterSeqLocked(long sinceSeq) {
        int n = count;
        if (n == 0) {
            return 0;
        }
        if (entryAtLocked(0).seq() > sinceSeq) {
            return 0;
        }
        if (entryAtLocked(n - 1).seq() <= sinceSeq) {
            return n;
        }
        int lo = 1;
        int hi = n - 1;
        while (lo < hi) {
            int mid = (lo + hi) >>> 1;
            if (entryAtLocked(mid).seq() <= sinceSeq) {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        return lo;
    }

    private LogEntry[] copyRangeLocked(int startOffset, int len) {
        LogEntry[] out = new LogEntry[len];
        int physStart = head + startOffset;
        if (physStart >= capacity) {
            physStart -= capacity;
        }
        int firstPart = Math.min(len, capacity - physStart);
        System.arraycopy(ring, physStart, out, 0, firstPart);
        int rem = len - firstPart;
        if (rem > 0) {
            System.arraycopy(ring, 0, out, firstPart, rem);
        }
        return out;
    }

    private static boolean isIgnoredLogger(String loggerName) {
        return loggerName.equals(IGNORED_SSE_LOGGER) || loggerName.startsWith(IGNORED_SSE_PREFIX);
    }

    private static boolean matches(LogEntry e, String needleLower) {
        if (OalgoMindLogNoiseFilter.containsIgnoreCaseAscii(e.message(), needleLower)) {
            return true;
        }
        if (OalgoMindLogNoiseFilter.containsIgnoreCaseAscii(e.logger(), needleLower)) {
            return true;
        }
        return e.stacktrace() != null
                && OalgoMindLogNoiseFilter.containsIgnoreCaseAscii(e.stacktrace(), needleLower);
    }

    private static Level parseLevelOrNull(String raw) {
        if (raw == null || raw.isEmpty()) {
            return null;
        }
        switch (raw) {
            case "WARN":
                return Level.WARN;
            case "ERROR":
                return Level.ERROR;
            case "FATAL":
                return Level.FATAL;
            case "ALL":
            case "ANY":
                return null;
            default:
                break;
        }
        if (raw.isBlank()) {
            return null;
        }
        String norm = raw.trim().toUpperCase(Locale.ROOT);
        if ("ALL".equals(norm) || "ANY".equals(norm)) {
            return null;
        }
        return switch (norm) {
            case "WARN", "WARNING" -> Level.WARN;
            case "ERROR", "ERR" -> Level.ERROR;
            case "FATAL" -> Level.FATAL;
            default -> null;
        };
    }

    @SuppressWarnings("deprecation")
    private static String extractStacktrace(LogEvent event) {
        Throwable thrown = event.getThrown();
        if (thrown != null) {
            return formatThrowable(thrown);
        }
        ThrowableProxy proxy = event.getThrownProxy();
        if (proxy != null) {
            try {
                return truncateUtf8(proxy.getExtendedStackTraceAsString(), MAX_STACKTRACE_BYTES);
            } catch (Throwable ignored) {
                return proxy.getName() + ": " + safeString(proxy.getMessage(), "");
            }
        }
        return null;
    }

    static String formatThrowable(Throwable thrown) {
        try {
            StringWriter sw = new StringWriter(512);
            try (PrintWriter pw = new PrintWriter(sw)) {
                thrown.printStackTrace(pw);
            }
            return truncateUtf8(sw.toString(), MAX_STACKTRACE_BYTES);
        } catch (Throwable ignored) {
            return thrown.getClass().getName() + ": " + safeString(thrown.getMessage(), "");
        }
    }

    private static String truncateUtf8(String text, int maxBytes) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        // Every UTF-16 code unit encodes to at most 3 UTF-8 bytes (surrogate pairs: 2 chars -> 4 bytes <= 6).
        if (text.length() * 3L <= maxBytes) {
            return text;
        }
        byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
        if (bytes.length <= maxBytes) {
            return text;
        }
        int cut = Math.max(0, maxBytes - TRUNCATION_SUFFIX_BYTES.length);
        while (cut > 0 && (bytes[cut] & 0xC0) == 0x80) {
            cut--;
        }
        return new String(bytes, 0, cut, StandardCharsets.UTF_8) + TRUNCATION_SUFFIX;
    }

    private static String safeString(String value, String fallback) {
        return value != null ? value : fallback;
    }
}
