package com.oalgocraft.mind.companion.debug;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.perception.OalgoMindLogNoiseFilter;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.atomic.AtomicLong;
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
 * <p>Cleanly installs and uninstalls on the active Log4j2 root logger, ignores
 * {@code oalgomind.sse}, guards against thread re-entrancy, bounds both entry count
 * and stacktrace size, and never writes to disk or references client-only classes.
 */
public final class OalgoServerLogAppender extends AbstractAppender {
    public static final String APPENDER_NAME = "OalgoServerLogAppender";
    public static final String IGNORED_SSE_LOGGER = "oalgomind.sse";
    public static final int DEFAULT_CAPACITY = 2_048;
    public static final int MAX_STACKTRACE_BYTES = 8_192;
    public static final int DEFAULT_QUERY_LIMIT = 100;
    private static final String TRUNCATION_SUFFIX = "\n... [truncated]";
    private static final byte[] TRUNCATION_SUFFIX_BYTES = TRUNCATION_SUFFIX.getBytes(StandardCharsets.UTF_8);

    private static final ThreadLocal<Boolean> IN_APPEND = new ThreadLocal<>();
    private static volatile OalgoServerLogAppender instance;

    private final Object lock = new Object();
    private final int capacity;
    private final Deque<LogEntry> buffer;
    private final AtomicLong seqGen = new AtomicLong(0L);
    private final AtomicLong totalWarn = new AtomicLong(0L);
    private final AtomicLong totalError = new AtomicLong(0L);
    private final AtomicLong totalFatal = new AtomicLong(0L);
    private final AtomicLong dropped = new AtomicLong(0L);

    private volatile boolean attached;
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
        this.buffer = new ArrayDeque<>(Math.min(capacity, 512));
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
        synchronized (lock) {
            return buffer.size();
        }
    }

    public long getLastSeq() {
        return seqGen.get();
    }

    public long snapshotCursor() {
        return seqGen.get();
    }

    public long getDropped() {
        return dropped.get();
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
            IN_APPEND.remove();
        }
    }

    /**
     * Records a WARN/ERROR/FATAL entry directly (useful for unit tests and synthetic smoke tests).
     * Returns {@code null} for levels below WARN or ignored loggers.
     */
    public LogEntry record(String levelName, String loggerName, String threadName, String message, Throwable thrown) {
        if (Boolean.TRUE.equals(IN_APPEND.get())) {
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
        String noiseTag = null;
        try {
            noiseTag = OalgoMindLogNoiseFilter.classifyNoise(loggerName, levelName, message, stacktrace);
        } catch (Throwable ignored) {
        }
        LogEntry entry;
        synchronized (lock) {
            long seq = seqGen.incrementAndGet();
            entry = new LogEntry(seq, ts, levelName, intLevel, loggerName, threadName, message, stacktrace, noiseTag);
            if (buffer.size() >= capacity) {
                buffer.pollFirst();
                dropped.incrementAndGet();
            }
            buffer.addLast(entry);
            if (intLevel <= Level.FATAL.intLevel()) {
                totalFatal.incrementAndGet();
                lastError = entry;
            } else if (intLevel <= Level.ERROR.intLevel()) {
                totalError.incrementAndGet();
                lastError = entry;
            } else {
                totalWarn.incrementAndGet();
            }
        }
        return entry;
    }

    public int clear() {
        int cleared;
        synchronized (lock) {
            cleared = buffer.size();
            buffer.clear();
            lastError = null;
        }
        return cleared;
    }

    /**
     * Returns entries recorded strictly after {@code sinceSeq}, capped at {@code limit}.
     */
    public List<LogEntry> entriesSince(long sinceSeq, int limit) {
        int clamped = Math.max(1, Math.min(capacity, limit <= 0 ? DEFAULT_QUERY_LIMIT : limit));
        List<LogEntry> out = new ArrayList<>();
        synchronized (lock) {
            for (LogEntry entry : buffer) {
                if (entry.seq() > sinceSeq) {
                    out.add(entry);
                }
            }
        }
        if (out.size() > clamped) {
            return List.copyOf(out.subList(out.size() - clamped, out.size()));
        }
        return List.copyOf(out);
    }

    public JsonObject queryRecent(long sinceSeq, int limit, String levelFilter, String search) {
        int clamped = Math.max(1, Math.min(capacity, limit <= 0 ? DEFAULT_QUERY_LIMIT : limit));
        Level minLevel = parseLevelOrNull(levelFilter);
        String needle = (search == null || search.isBlank()) ? null : search.trim().toLowerCase(Locale.ROOT);

        List<LogEntry> snapshot;
        long currentLastSeq;
        synchronized (lock) {
            snapshot = new ArrayList<>(buffer);
            currentLastSeq = seqGen.get();
        }

        List<LogEntry> matched = new ArrayList<>();
        int warnCount = 0;
        int errorCount = 0;
        int fatalCount = 0;
        for (LogEntry e : snapshot) {
            if (sinceSeq > 0L && e.seq() <= sinceSeq) {
                continue;
            }
            if (minLevel != null && e.levelInt() > minLevel.intLevel()) {
                continue;
            }
            if (needle != null && !matches(e, needle)) {
                continue;
            }
            matched.add(e);
            if (e.levelInt() <= Level.FATAL.intLevel()) {
                fatalCount++;
            } else if (e.levelInt() <= Level.ERROR.intLevel()) {
                errorCount++;
            } else {
                warnCount++;
            }
        }

        boolean hasMore = matched.size() > clamped;
        List<LogEntry> page = hasMore
                ? matched.subList(matched.size() - clamped, matched.size())
                : matched;

        JsonArray entries = new JsonArray();
        for (LogEntry e : page) {
            entries.add(e.toJson());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("reportType", "server_logs");
        out.addProperty("attached", attached);
        out.addProperty("capacity", capacity);
        out.addProperty("bufferSize", snapshot.size());
        out.addProperty("lastSeq", currentLastSeq);
        out.addProperty("dropped", dropped.get());
        out.addProperty("count", entries.size());
        out.addProperty("hasMore", hasMore);
        out.addProperty("warnCount", warnCount);
        out.addProperty("errorCount", errorCount);
        out.addProperty("fatalCount", fatalCount);
        out.add("entries", entries);
        return out;
    }

    public JsonObject stats() {
        Map<String, Integer> byLevel = new LinkedHashMap<>();
        byLevel.put("WARN", 0);
        byLevel.put("ERROR", 0);
        byLevel.put("FATAL", 0);
        int size;
        LogEntry latest;
        synchronized (lock) {
            size = buffer.size();
            latest = lastError;
            for (LogEntry e : buffer) {
                byLevel.merge(e.level(), 1, Integer::sum);
            }
        }
        JsonObject levels = new JsonObject();
        for (Map.Entry<String, Integer> en : byLevel.entrySet()) {
            levels.addProperty(en.getKey(), en.getValue());
        }
        JsonObject out = JsonUtil.ok();
        out.addProperty("reportType", "server_logs");
        out.addProperty("attached", attached);
        out.addProperty("capacity", capacity);
        out.addProperty("size", size);
        out.addProperty("lastSeq", seqGen.get());
        out.addProperty("dropped", dropped.get());
        out.addProperty("totalWarn", totalWarn.get());
        out.addProperty("totalError", totalError.get());
        out.addProperty("totalFatal", totalFatal.get());
        out.add("byLevel", levels);
        if (latest != null) {
            out.add("lastError", latest.toJson());
        }
        return out;
    }

    private static boolean isIgnoredLogger(String loggerName) {
        return loggerName.equals(IGNORED_SSE_LOGGER) || loggerName.startsWith(IGNORED_SSE_LOGGER + ".");
    }

    private static boolean matches(LogEntry e, String needleLower) {
        if (e.message().toLowerCase(Locale.ROOT).contains(needleLower)) {
            return true;
        }
        if (e.logger().toLowerCase(Locale.ROOT).contains(needleLower)) {
            return true;
        }
        return e.stacktrace() != null && e.stacktrace().toLowerCase(Locale.ROOT).contains(needleLower);
    }

    private static Level parseLevelOrNull(String raw) {
        if (raw == null || raw.isBlank()) {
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
