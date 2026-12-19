package com.oalgocraft.playtest;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.io.BufferedWriter;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.ReportedException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Thread-safe logger and crash-resumable checkpoint writer for the playtest harness and startup profiler.
 */
public final class PlaytestLogger {
    public static final Logger LOG = LoggerFactory.getLogger("oalgocraft_playtest");

    public record Checkpoint(String phase, int index, String id) {
    }

    public record FailureRecord(String phase, String id, String step, String exception, String message) {
    }

    private static volatile PlaytestLogger instance;

    private final Path logsDir;
    private final Path progressFile;
    private final Path checkpointFile;
    private final Path failuresFile;
    private final Path reportFile;
    private final Path startupProfileFile;

    private final Object progressLock = new Object();
    private final Object failureLock = new Object();
    private final Object profileLock = new Object();
    private BufferedWriter progressWriter;
    private BufferedWriter failureWriter;
    private BufferedWriter profileWriter;
    private int progressSinceFlush;

    private final Set<String> seenFailures = ConcurrentHashMap.newKeySet();
    private final Map<String, AtomicInteger> passedByPhase = new LinkedHashMap<>();
    private final Map<String, AtomicInteger> failedByPhase = new LinkedHashMap<>();
    private final Map<String, AtomicInteger> skippedByPhase = new LinkedHashMap<>();
    private final Map<String, AtomicInteger> failedByMod = new ConcurrentHashMap<>();
    private final List<FailureRecord> recentFailures = new ArrayList<>();

    private final AtomicInteger totalPassed = new AtomicInteger();
    private final AtomicInteger totalFailed = new AtomicInteger();
    private final AtomicInteger totalSkipped = new AtomicInteger();

    public PlaytestLogger(Path logsDir) {
        this.logsDir = logsDir;
        this.progressFile = logsDir.resolve("playtest_progress.log");
        this.checkpointFile = logsDir.resolve("playtest_checkpoint.txt");
        this.failuresFile = logsDir.resolve("playtest_failures.jsonl");
        this.reportFile = logsDir.resolve("playtest_report.md");
        this.startupProfileFile = logsDir.resolve("startup_profile.log");
        try {
            Files.createDirectories(logsDir);
        } catch (IOException ignored) {
        }
    }

    public static PlaytestLogger get() {
        PlaytestLogger current = instance;
        if (current != null) {
            return current;
        }
        synchronized (PlaytestLogger.class) {
            current = instance;
            if (current == null) {
                current = new PlaytestLogger(resolveDefaultLogsDir());
                instance = current;
            }
            return current;
        }
    }

    private static Path resolveDefaultLogsDir() {
        try {
            Path gameDir = net.neoforged.fml.loading.FMLPaths.GAMEDIR.get();
            if (gameDir != null) {
                return gameDir.resolve("logs");
            }
        } catch (Throwable ignored) {
        }
        return Path.of("logs");
    }

    public Checkpoint loadCheckpoint() {
        if (!Files.isRegularFile(checkpointFile)) {
            return null;
        }
        try {
            String raw = Files.readString(checkpointFile, StandardCharsets.UTF_8).trim();
            if (raw.isEmpty()) {
                return null;
            }
            int c1 = raw.indexOf(':');
            if (c1 <= 0) {
                return null;
            }
            int c2 = raw.indexOf(':', c1 + 1);
            if (c2 <= c1 + 1) {
                return null;
            }
            String phase = raw.substring(0, c1);
            int index = Integer.parseInt(raw.substring(c1 + 1, c2));
            String id = raw.substring(c2 + 1);
            return new Checkpoint(phase, index, id);
        } catch (Exception e) {
            LOG.warn("[playtest] failed to parse checkpoint {}", checkpointFile, e);
            return null;
        }
    }

    public void saveCheckpoint(String phase, int index, String id) {
        String line = phase + ":" + index + ":" + (id != null ? id : "unknown") + "\n";
        try {
            Files.writeString(
                    checkpointFile,
                    line,
                    StandardCharsets.UTF_8,
                    StandardOpenOption.CREATE,
                    StandardOpenOption.TRUNCATE_EXISTING,
                    StandardOpenOption.WRITE,
                    StandardOpenOption.SYNC
            );
        } catch (IOException e) {
            try {
                Files.writeString(checkpointFile, line, StandardCharsets.UTF_8);
            } catch (IOException ignored) {
            }
        }
    }

    public void clearCheckpoint() {
        try {
            Files.deleteIfExists(checkpointFile);
        } catch (IOException ignored) {
        }
    }

    public void resetRunFiles() {
        synchronized (progressLock) {
            closeQuietly(progressWriter);
            progressWriter = null;
            progressSinceFlush = 0;
            try {
                Files.deleteIfExists(progressFile);
            } catch (IOException ignored) {
            }
        }
        synchronized (failureLock) {
            closeQuietly(failureWriter);
            failureWriter = null;
            seenFailures.clear();
            recentFailures.clear();
            try {
                Files.deleteIfExists(failuresFile);
            } catch (IOException ignored) {
            }
        }
        clearCheckpoint();
    }

    public static String heapTelemetry() {
        Runtime rt = Runtime.getRuntime();
        long usedMb = Math.max(0L, rt.totalMemory() - rt.freeMemory()) / (1024L * 1024L);
        long maxMb = rt.maxMemory() / (1024L * 1024L);
        return "heap=" + usedMb + "/" + maxMb + "MB";
    }

    /**
     * Returns true for JVM-level {@link VirtualMachineError}s such as {@link OutOfMemoryError},
     * {@link InternalError}, and {@link UnknownError} that must never be swallowed by harness
     * catch blocks. {@link StackOverflowError}, linkage errors, and assertions stay non-fatal so
     * a single infinitely recursing entity/block or broken mod entry is recorded and discarded
     * without aborting the sweep.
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

    static Throwable unwrapReported(Throwable throwable) {
        Throwable cur = throwable;
        for (int depth = 0; cur instanceof ReportedException re && re.getCause() != null && depth < 8; depth++) {
            cur = re.getCause();
        }
        return cur;
    }

    public void recordFatalAndFlush(String phase, String id, String step, Throwable t) {
        Throwable effective = unwrapReported(t);
        try {
            recordFailure(phase, id, step, effective);
        } catch (VirtualMachineError ignored) {
        }
        try {
            String exc = effective != null ? effective.getClass().getName() : "VirtualMachineError";
            String msg = effective != null && effective.getMessage() != null ? effective.getMessage() : "";
            String heap = heapTelemetry();
            LOG.error("[playtest] FATAL {} phase={} id={} step={} {} msg={}",
                    exc, phase, id, step, heap, msg);
            progress("FATAL " + exc + " phase=" + phase + " id=" + id + " step=" + step
                    + " " + heap + " msg=" + msg, true);
        } catch (VirtualMachineError ignored) {
            try {
                LOG.error("[playtest] FATAL OutOfMemoryError (secondary OOM while logging)");
            } catch (VirtualMachineError ignored2) {
            }
        }
        try {
            flushAll();
        } catch (VirtualMachineError ignored) {
        }
    }

    public void progress(String message, boolean flushNow) {
        String line = "[" + Instant.now() + "] " + message;
        synchronized (progressLock) {
            try {
                if (progressWriter == null) {
                    progressWriter = Files.newBufferedWriter(
                            progressFile,
                            StandardCharsets.UTF_8,
                            StandardOpenOption.CREATE,
                            StandardOpenOption.APPEND
                    );
                }
                progressWriter.write(line);
                progressWriter.newLine();
                progressSinceFlush++;
                if (flushNow || progressSinceFlush >= PlaytestConfig.PROGRESS_FLUSH_INTERVAL) {
                    progressWriter.flush();
                    progressSinceFlush = 0;
                }
            } catch (IOException ignored) {
            }
        }
    }

    public void recordPass(String phase) {
        totalPassed.incrementAndGet();
        counterFor(passedByPhase, phase).incrementAndGet();
    }

    public void recordSkip(String phase) {
        totalSkipped.incrementAndGet();
        counterFor(skippedByPhase, phase).incrementAndGet();
    }

    public boolean recordFailure(String phase, String id, String step, Throwable throwable) {
        Throwable effective = unwrapReported(throwable);
        String excName = effective != null ? effective.getClass().getName() : "Failure";
        String msg = effective != null && effective.getMessage() != null ? effective.getMessage() : "";
        StackTraceElement[] stack = effective != null ? effective.getStackTrace() : new StackTraceElement[0];
        return recordFailure(phase, id, step, excName, msg, stack);
    }

    public boolean recordFailure(String phase, String id, String step, String excName, String message) {
        return recordFailure(phase, id, step, excName, message, new StackTraceElement[0]);
    }

    private boolean recordFailure(
            String phase,
            String id,
            String step,
            String excName,
            String message,
            StackTraceElement[] stack
    ) {
        String safePhase = phase != null ? phase : "unknown";
        String safeId = id != null ? id : "unknown";
        String safeStep = step != null ? step : "unknown";
        String key = safePhase + "|" + safeId + "|" + safeStep;
        if (!seenFailures.add(key)) {
            return false;
        }
        totalFailed.incrementAndGet();
        counterFor(failedByPhase, safePhase).incrementAndGet();
        failedByMod.computeIfAbsent(extractModId(safeId), k -> new AtomicInteger()).incrementAndGet();

        String shortMsg = message != null && message.length() > 400 ? message.substring(0, 400) : (message != null ? message : "");
        JsonObject obj = new JsonObject();
        obj.addProperty("ts", Instant.now().toString());
        obj.addProperty("phase", safePhase);
        obj.addProperty("id", safeId);
        obj.addProperty("step", safeStep);
        obj.addProperty("exception", excName != null ? excName : "");
        obj.addProperty("message", shortMsg);
        JsonArray top = new JsonArray();
        int limit = Math.min(5, stack.length);
        for (int i = 0; i < limit; i++) {
            top.add(stack[i].toString());
        }
        obj.add("stackTop5", top);

        synchronized (failureLock) {
            if (recentFailures.size() < 500) {
                recentFailures.add(new FailureRecord(safePhase, safeId, safeStep, excName, shortMsg));
            }
            try {
                if (failureWriter == null) {
                    failureWriter = Files.newBufferedWriter(
                            failuresFile,
                            StandardCharsets.UTF_8,
                            StandardOpenOption.CREATE,
                            StandardOpenOption.APPEND
                    );
                }
                failureWriter.write(obj.toString());
                failureWriter.newLine();
                failureWriter.flush();
            } catch (IOException ignored) {
            }
        }
        LOG.warn("[playtest] FAIL phase={} id={} step={} exc={} msg={}", safePhase, safeId, safeStep, excName, shortMsg);
        return true;
    }

    public void profileLine(String message) {
        String line = "[" + Instant.now() + "] " + message;
        LOG.info("[playtest-profile] {}", message);
        synchronized (profileLock) {
            try {
                if (profileWriter == null) {
                    profileWriter = Files.newBufferedWriter(
                            startupProfileFile,
                            StandardCharsets.UTF_8,
                            StandardOpenOption.CREATE,
                            StandardOpenOption.APPEND
                    );
                }
                profileWriter.write(line);
                profileWriter.newLine();
                profileWriter.flush();
            } catch (IOException ignored) {
            }
        }
    }

    public void writeReport(List<String> phaseOrder, long elapsedMillis) {
        StringBuilder sb = new StringBuilder();
        sb.append("# OalgoCraft Automated Playtest Report\n\n");
        sb.append("- **Completed:** ").append(Instant.now()).append('\n');
        sb.append("- **Elapsed:** ").append(String.format(java.util.Locale.ROOT, "%.1fs", elapsedMillis / 1000.0)).append('\n');
        sb.append("- **Totals:** passed=`").append(totalPassed.get())
                .append("`, failed=`").append(totalFailed.get())
                .append("`, skipped=`").append(totalSkipped.get()).append("`\n\n");

        sb.append("## Results by Phase\n\n");
        sb.append("| Phase | Passed | Failed | Skipped |\n| --- | ---: | ---: | ---: |\n");
        for (String phase : phaseOrder) {
            int p = getCount(passedByPhase, phase);
            int f = getCount(failedByPhase, phase);
            int s = getCount(skippedByPhase, phase);
            sb.append("| `").append(phase).append("` | ").append(p).append(" | ").append(f).append(" | ").append(s).append(" |\n");
        }

        sb.append("\n## Failures by Mod ID\n\n");
        List<Map.Entry<String, AtomicInteger>> mods = new ArrayList<>(failedByMod.entrySet());
        mods.sort(Comparator.<Map.Entry<String, AtomicInteger>>comparingInt(e -> e.getValue().get()).reversed()
                .thenComparing(Map.Entry::getKey));
        if (mods.isEmpty()) {
            sb.append("None.\n");
        } else {
            sb.append("| Mod ID | Failures |\n| --- | ---: |\n");
            for (Map.Entry<String, AtomicInteger> e : mods) {
                sb.append("| `").append(e.getKey()).append("` | ").append(e.getValue().get()).append(" |\n");
            }
        }

        sb.append("\n## Recorded Failures (up to 500; full JSONL in `logs/playtest_failures.jsonl`)\n\n");
        synchronized (failureLock) {
            if (recentFailures.isEmpty()) {
                sb.append("None.\n");
            } else {
                sb.append("| Phase | ID | Step | Exception | Message |\n| --- | --- | --- | --- | --- |\n");
                for (FailureRecord r : recentFailures) {
                    sb.append("| `").append(esc(r.phase()))
                            .append("` | `").append(esc(r.id()))
                            .append("` | `").append(esc(r.step()))
                            .append("` | `").append(esc(r.exception()))
                            .append("` | ").append(esc(r.message())).append(" |\n");
                }
            }
        }

        try {
            Files.writeString(reportFile, sb.toString(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            LOG.warn("[playtest] failed to write report {}", reportFile, e);
        }
        flushAll();
    }

    public void flushAll() {
        synchronized (progressLock) {
            flushQuietly(progressWriter);
            progressSinceFlush = 0;
        }
        synchronized (failureLock) {
            flushQuietly(failureWriter);
        }
        synchronized (profileLock) {
            flushQuietly(profileWriter);
        }
    }

    public int totalPassed() {
        return totalPassed.get();
    }

    public int totalFailed() {
        return totalFailed.get();
    }

    public int totalSkipped() {
        return totalSkipped.get();
    }

    public Path logsDir() {
        return logsDir;
    }

    private AtomicInteger counterFor(Map<String, AtomicInteger> map, String phase) {
        synchronized (map) {
            return map.computeIfAbsent(phase, k -> new AtomicInteger());
        }
    }

    private int getCount(Map<String, AtomicInteger> map, String phase) {
        synchronized (map) {
            AtomicInteger c = map.get(phase);
            return c != null ? c.get() : 0;
        }
    }

    private static String extractModId(String id) {
        int colon = id.indexOf(':');
        return colon > 0 ? id.substring(0, colon) : "unknown";
    }

    private static String esc(String s) {
        if (s == null) return "";
        return s.replace("|", "\\|").replace("\r", " ").replace("\n", " ");
    }

    private static void flushQuietly(BufferedWriter w) {
        if (w != null) {
            try {
                w.flush();
            } catch (IOException ignored) {
            }
        }
    }

    private static void closeQuietly(BufferedWriter w) {
        if (w != null) {
            try {
                w.close();
            } catch (IOException ignored) {
            }
        }
    }
}
