package com.oalgocraft.mind.companion.debug;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import java.lang.reflect.Field;
import java.util.Arrays;
import java.util.List;
import java.util.RandomAccess;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.locks.StampedLock;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.TickingBlockEntity;
import net.neoforged.neoforge.event.tick.ServerTickEvent;

/**
 * Server-side rolling tick-time ring buffer and live JVM / per-dimension performance watchdog.
 *
 * <p>Uses a fixed-size primitive ring buffer with zero-allocation per-tick recording, incremental
 * rolling sum/extrema, a reusable sort scratch array for zero-array-allocation percentile
 * snapshots, lock-free optimistic reads via {@link StampedLock}, and lazy JSON materialization
 * for cached per-dimension counts.
 *
 * <p>Core math helpers ({@link #computeStats}, {@link #computeTps}, {@link #percentile},
 * {@link #classifyHealth}) are pure Java and unit-testable without a running Minecraft server.
 * Zero client-only imports; safe on dedicated servers and integrated singleplayer servers.
 */
public final class ServerPerfWatchdog {
    public static final int DEFAULT_WINDOW_SIZE = 1_200; // 60 seconds at 20 TPS
    public static final double TARGET_TICK_MS = 50.0;
    public static final double MAX_TPS = 20.0;

    private static final int DIM_SNAPSHOT_INTERVAL_TICKS = 20;
    private static final int MAX_CACHED_DIM_IDS = 128;
    private static final double[] EMPTY_DOUBLE_ARRAY = new double[0];
    private static final PerfStats EMPTY_STATS =
            new PerfStats(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, MAX_TPS, "HEALTHY");
    private static final Field BLOCK_ENTITY_TICKERS_FIELD = resolveBlockEntityTickersField();
    private static final ConcurrentHashMap<Object, String> DIM_ID_CACHE = new ConcurrentHashMap<>(16);
    private static volatile ServerPerfWatchdog instance;

    private final StampedLock ringLock = new StampedLock();
    private final Object statsLock = new Object();
    private final double[] samplesMs;
    private final double[] sortScratch;
    private int writeIndex;
    private int count;
    private long totalTicks;
    private long stateVersion;
    private double rollingSum;
    private double rollingMin = Double.POSITIVE_INFINITY;
    private double rollingMax = Double.NEGATIVE_INFINITY;
    private boolean extremaDirty;
    private long lastTickStartNanos;
    private long lastServerTickIndex = -1L;

    // Cached percentile snapshot reused atomically on repeated queries at the same stateVersion.
    private record CachedStats(long version, PerfStats stats) {}
    private volatile CachedStats cachedStats = new CachedStats(0L, EMPTY_STATS);

    // Lightweight non-JSON dimension snapshot updated at most once per second on server tick.
    private volatile DimensionSnapshot lastDimensionSnapshot;
    private volatile long lastDimensionCaptureMs;
    private volatile long lastDimCaptureTick = -DIM_SNAPSHOT_INTERVAL_TICKS;

    public record PerfStats(
            int sampleCount,
            double minMspt,
            double meanMspt,
            double p50Mspt,
            double p95Mspt,
            double p99Mspt,
            double maxMspt,
            double tps,
            String health
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("sampleCount", sampleCount);
            o.addProperty("minMspt", round2(minMspt));
            o.addProperty("meanMspt", round2(meanMspt));
            o.addProperty("p50Mspt", round2(p50Mspt));
            o.addProperty("p95Mspt", round2(p95Mspt));
            o.addProperty("p99Mspt", round2(p99Mspt));
            o.addProperty("maxMspt", round2(maxMspt));
            o.addProperty("tps", round2(tps));
            o.addProperty("health", health);
            return o;
        }
    }

    private record DimEntry(
            String dimension,
            int loadedChunks,
            int entities,
            int tickingBlockEntities,
            int players
    ) {}

    private record DimensionSnapshot(
            DimEntry[] entries,
            int totalLoadedChunks,
            int totalEntities,
            int totalBlockEntities,
            long capturedAtMs
    ) {
        JsonArray toDimensionsJsonArray() {
            JsonArray arr = new JsonArray(entries.length);
            for (DimEntry e : entries) {
                JsonObject dim = new JsonObject();
                dim.addProperty("dimension", e.dimension());
                dim.addProperty("loadedChunks", e.loadedChunks());
                dim.addProperty("entities", e.entities());
                dim.addProperty("tickingBlockEntities", e.tickingBlockEntities());
                dim.addProperty("players", e.players());
                arr.add(dim);
            }
            return arr;
        }
    }

    public ServerPerfWatchdog() {
        this(DEFAULT_WINDOW_SIZE);
    }

    public ServerPerfWatchdog(int windowSize) {
        if (windowSize <= 0) {
            throw new IllegalArgumentException("windowSize must be > 0, got " + windowSize);
        }
        this.samplesMs = new double[windowSize];
        this.sortScratch = new double[windowSize];
    }

    public static ServerPerfWatchdog getInstance() {
        ServerPerfWatchdog current = instance;
        if (current == null) {
            synchronized (ServerPerfWatchdog.class) {
                current = instance;
                if (current == null) {
                    current = new ServerPerfWatchdog(DEFAULT_WINDOW_SIZE);
                    instance = current;
                }
            }
        }
        return current;
    }

    // -------------------------------------------------------------------------
    // Pure-Java statistical helpers (unit-testable without Minecraft)
    // -------------------------------------------------------------------------

    /**
     * Computes exact TPS from mean tick duration in milliseconds.
     * Minecraft targets 50 ms/tick (20.0 TPS); values at or below 50 ms yield 20.0 TPS.
     */
    public static double computeTps(double meanMspt) {
        if (!Double.isFinite(meanMspt) || meanMspt <= 0.0) {
            return MAX_TPS;
        }
        return Math.max(0.0, Math.min(MAX_TPS, 1000.0 / Math.max(meanMspt, TARGET_TICK_MS)));
    }

    /**
     * Linear-interpolated percentile over an already-sorted ascending array.
     *
     * @param sorted ascending finite values
     * @param p      percentile in {@code [0.0, 100.0]}
     */
    public static double percentile(double[] sorted, double p) {
        if (sorted == null || sorted.length == 0) {
            return 0.0;
        }
        return percentileRange(sorted, sorted.length, p);
    }

    private static double percentileRange(double[] sorted, int length, double p) {
        if (length <= 0) {
            return 0.0;
        }
        double clamped = Math.max(0.0, Math.min(100.0, p));
        if (length == 1) {
            return sorted[0];
        }
        double rank = (clamped / 100.0) * (length - 1);
        int lo = (int) Math.floor(rank);
        int hi = (int) Math.ceil(rank);
        if (lo == hi) {
            return sorted[lo];
        }
        double frac = rank - lo;
        return sorted[lo] + frac * (sorted[hi] - sorted[lo]);
    }

    public static String classifyHealth(double tps, double p95Mspt) {
        if (tps < 12.0 || p95Mspt >= 85.0) {
            return "CRITICAL";
        }
        if (tps < 17.5 || p95Mspt >= 50.0) {
            return "LAGGING";
        }
        if (p95Mspt >= 35.0) {
            return "BUSY";
        }
        return "HEALTHY";
    }

    public static PerfStats computeStats(double[] tickSamplesMs) {
        if (tickSamplesMs == null || tickSamplesMs.length == 0) {
            return EMPTY_STATS;
        }
        int n = 0;
        double sum = 0.0;
        for (double v : tickSamplesMs) {
            if (Double.isFinite(v) && v >= 0.0) {
                n++;
                sum += v;
            }
        }
        if (n == 0) {
            return EMPTY_STATS;
        }
        double[] sorted = new double[n];
        if (n == tickSamplesMs.length) {
            System.arraycopy(tickSamplesMs, 0, sorted, 0, n);
        } else {
            int pos = 0;
            for (double v : tickSamplesMs) {
                if (Double.isFinite(v) && v >= 0.0) {
                    sorted[pos++] = v;
                }
            }
        }
        return computeFromScratchInPlace(sorted, n, sum);
    }

    private static PerfStats computeFromScratchInPlace(double[] scratch, int n, double sum) {
        if (n <= 0) {
            return EMPTY_STATS;
        }
        Arrays.sort(scratch, 0, n);
        double min = scratch[0];
        double max = scratch[n - 1];
        double mean = sum / n;
        double p50 = percentileRange(scratch, n, 50.0);
        double p95 = percentileRange(scratch, n, 95.0);
        double p99 = percentileRange(scratch, n, 99.0);
        double tps = computeTps(mean);
        return new PerfStats(n, min, mean, p50, p95, p99, max, tps, classifyHealth(tps, p95));
    }

    // -------------------------------------------------------------------------
    // Rolling ring buffer API (zero-allocation per-tick recording & O(1) reads)
    // -------------------------------------------------------------------------

    public int getWindowSize() {
        return samplesMs.length;
    }

    public int sampleCount() {
        long stamp = ringLock.tryOptimisticRead();
        int c = count;
        if (!ringLock.validate(stamp)) {
            stamp = ringLock.readLock();
            try {
                c = count;
            } finally {
                ringLock.unlockRead(stamp);
            }
        }
        return c;
    }

    public long totalTicks() {
        long stamp = ringLock.tryOptimisticRead();
        long t = totalTicks;
        if (!ringLock.validate(stamp)) {
            stamp = ringLock.readLock();
            try {
                t = totalTicks;
            } finally {
                ringLock.unlockRead(stamp);
            }
        }
        return t;
    }

    /** Zero-allocation O(1) rolling mean MSPT across the active window. */
    public double currentMeanMspt() {
        long stamp = ringLock.tryOptimisticRead();
        int c = count;
        double s = rollingSum;
        if (!ringLock.validate(stamp)) {
            stamp = ringLock.readLock();
            try {
                c = count;
                s = rollingSum;
            } finally {
                ringLock.unlockRead(stamp);
            }
        }
        return c > 0 ? Math.max(0.0, s / c) : 0.0;
    }

    /** Zero-allocation O(1) rolling TPS derived from the current rolling mean MSPT. */
    public double currentTps() {
        return computeTps(currentMeanMspt());
    }

    /** Zero-allocation rolling minimum MSPT across the active window. */
    public double currentMinMspt() {
        long stamp = ringLock.tryOptimisticRead();
        int c = count;
        double mn = rollingMin;
        boolean dirty = extremaDirty;
        if (!dirty && ringLock.validate(stamp)) {
            return c > 0 ? mn : 0.0;
        }
        stamp = ringLock.readLock();
        try {
            if (count == 0) {
                return 0.0;
            }
            if (!extremaDirty) {
                return rollingMin;
            }
            double exactMin = samplesMs[0];
            for (int i = 1; i < count; i++) {
                double v = samplesMs[i];
                if (v < exactMin) {
                    exactMin = v;
                }
            }
            return exactMin;
        } finally {
            ringLock.unlockRead(stamp);
        }
    }

    /** Zero-allocation rolling maximum MSPT across the active window. */
    public double currentMaxMspt() {
        long stamp = ringLock.tryOptimisticRead();
        int c = count;
        double mx = rollingMax;
        boolean dirty = extremaDirty;
        if (!dirty && ringLock.validate(stamp)) {
            return c > 0 ? mx : 0.0;
        }
        stamp = ringLock.readLock();
        try {
            if (count == 0) {
                return 0.0;
            }
            if (!extremaDirty) {
                return rollingMax;
            }
            double exactMax = samplesMs[0];
            for (int i = 1; i < count; i++) {
                double v = samplesMs[i];
                if (v > exactMax) {
                    exactMax = v;
                }
            }
            return exactMax;
        } finally {
            ringLock.unlockRead(stamp);
        }
    }

    public void recordSampleMs(double mspt) {
        if (!Double.isFinite(mspt) || mspt < 0.0) {
            return;
        }
        long stamp = ringLock.writeLock();
        try {
            recordSampleMsLocked(mspt);
        } finally {
            ringLock.unlockWrite(stamp);
        }
    }

    private void recordSampleMsLocked(double mspt) {
        int len = samplesMs.length;
        int wIdx = writeIndex;
        if (count < len) {
            samplesMs[wIdx] = mspt;
            writeIndex = (wIdx + 1 == len) ? 0 : wIdx + 1;
            count++;
            rollingSum += mspt;
            if (count == 1) {
                rollingMin = mspt;
                rollingMax = mspt;
                extremaDirty = false;
            } else {
                if (mspt < rollingMin) {
                    rollingMin = mspt;
                }
                if (mspt > rollingMax) {
                    rollingMax = mspt;
                }
            }
        } else {
            double evicted = samplesMs[wIdx];
            samplesMs[wIdx] = mspt;
            int nextW = (wIdx + 1 == len) ? 0 : wIdx + 1;
            writeIndex = nextW;
            if (nextW == 0) {
                // Periodic exact resync once per full window eliminates FP drift and refreshes extrema.
                double exactSum = 0.0;
                double mn = Double.POSITIVE_INFINITY;
                double mx = Double.NEGATIVE_INFINITY;
                for (int i = 0; i < len; i++) {
                    double v = samplesMs[i];
                    exactSum += v;
                    if (v < mn) {
                        mn = v;
                    }
                    if (v > mx) {
                        mx = v;
                    }
                }
                rollingSum = exactSum;
                rollingMin = mn;
                rollingMax = mx;
                extremaDirty = false;
            } else {
                rollingSum += mspt - evicted;
                if (rollingSum < 0.0) {
                    rollingSum = 0.0;
                }
                if (mspt < rollingMin) {
                    rollingMin = mspt;
                }
                if (mspt > rollingMax) {
                    rollingMax = mspt;
                }
                if (!extremaDirty && (evicted <= rollingMin || evicted >= rollingMax)) {
                    extremaDirty = true;
                }
            }
        }
        totalTicks++;
        stateVersion++;
    }

    public void recordSampleNanos(long nanos) {
        if (nanos >= 0L) {
            recordSampleMs(nanos / 1_000_000.0);
        }
    }

    /**
     * Marks the start of a server tick (optional; pairs with {@link #onTickEnd()}).
     */
    public void onTickStart() {
        long now = System.nanoTime();
        long stamp = ringLock.writeLock();
        try {
            lastTickStartNanos = now;
        } finally {
            ringLock.unlockWrite(stamp);
        }
    }

    /**
     * Records elapsed time since {@link #onTickStart()} if armed.
     */
    public void onTickEnd() {
        long now = System.nanoTime();
        long stamp = ringLock.writeLock();
        try {
            long start = lastTickStartNanos;
            lastTickStartNanos = 0L;
            if (start > 0L && now >= start) {
                recordSampleMsLocked((now - start) / 1_000_000.0);
            }
        } finally {
            ringLock.unlockWrite(stamp);
        }
    }

    /**
     * NeoForge {@code ServerTickEvent.Post} handler. Reads the server's internal tick-time
     * ring buffer when available and refreshes cached per-dimension counts once per second.
     */
    public void onServerTick(ServerTickEvent.Post event) {
        if (event == null) {
            return;
        }
        MinecraftServer server = event.getServer();
        if (server == null) {
            return;
        }
        try {
            recordFromServer(server);
            long tick = server.getTickCount();
            long prevDimTick = lastDimCaptureTick;
            if (tick < prevDimTick || (tick - prevDimTick) >= DIM_SNAPSHOT_INTERVAL_TICKS || lastDimensionSnapshot == null) {
                DimensionSnapshot snap = captureDimensions(server);
                lastDimensionSnapshot = snap;
                lastDimensionCaptureMs = snap.capturedAtMs();
                lastDimCaptureTick = tick;
            }
        } catch (Throwable ignored) {
            // Diagnostics must never crash the server tick loop.
        }
    }

    private void recordFromServer(MinecraftServer server) {
        long[] tickTimes = server.getTickTimesNanos();
        int tickCount = server.getTickCount();
        long stamp = ringLock.writeLock();
        try {
            if (tickTimes != null && tickTimes.length > 0 && tickCount > 0) {
                boolean shouldRecord = tickCount != lastServerTickIndex;
                lastServerTickIndex = tickCount;
                if (shouldRecord) {
                    int idx = (tickCount - 1) % tickTimes.length;
                    long nanos = tickTimes[idx];
                    if (nanos >= 0L) {
                        recordSampleMsLocked(nanos / 1_000_000.0);
                        return;
                    }
                }
            }
            long start = lastTickStartNanos;
            lastTickStartNanos = 0L;
            if (start > 0L) {
                long elapsed = System.nanoTime() - start;
                if (elapsed >= 0L) {
                    recordSampleMsLocked(elapsed / 1_000_000.0);
                }
            }
        } finally {
            ringLock.unlockWrite(stamp);
        }
    }

    /**
     * Zero-allocation copy of chronological tick samples into a caller-supplied array.
     *
     * @return number of samples copied into {@code dest}
     */
    public int copySamplesMs(double[] dest) {
        if (dest == null || dest.length == 0) {
            return 0;
        }
        long stamp = ringLock.readLock();
        try {
            int n = Math.min(count, dest.length);
            if (n == 0) {
                return 0;
            }
            copyChronologicalLocked(dest, n);
            return n;
        } finally {
            ringLock.unlockRead(stamp);
        }
    }

    public double[] snapshotSamplesMs() {
        long stamp = ringLock.readLock();
        try {
            int n = count;
            if (n == 0) {
                return EMPTY_DOUBLE_ARRAY;
            }
            double[] copy = new double[n];
            copyChronologicalLocked(copy, n);
            return copy;
        } finally {
            ringLock.unlockRead(stamp);
        }
    }

    private void copyChronologicalLocked(double[] dest, int n) {
        int len = samplesMs.length;
        if (count < len) {
            // Buffer has not wrapped: valid samples live contiguously at [0 .. count).
            int start = count - n;
            System.arraycopy(samplesMs, start, dest, 0, n);
            return;
        }
        // Full buffer: oldest sample is at writeIndex.
        int start = writeIndex + (count - n);
        if (start >= len) {
            start -= len;
        }
        int firstPart = Math.min(n, len - start);
        System.arraycopy(samplesMs, start, dest, 0, firstPart);
        int rem = n - firstPart;
        if (rem > 0) {
            System.arraycopy(samplesMs, 0, dest, firstPart, rem);
        }
    }

    public PerfStats computeCurrentStats() {
        // Fast lock-free cache check when no new ticks have been recorded since last snapshot.
        long optStamp = ringLock.tryOptimisticRead();
        long ver = stateVersion;
        int c = count;
        if (ringLock.validate(optStamp)) {
            if (c == 0) {
                return EMPTY_STATS;
            }
            CachedStats cached = cachedStats;
            if (cached.version() == ver) {
                return cached.stats();
            }
        }

        synchronized (statsLock) {
            int n;
            long snapVersion;
            long rStamp = ringLock.readLock();
            try {
                snapVersion = stateVersion;
                n = count;
                if (n == 0) {
                    if (snapVersion >= cachedStats.version()) {
                        cachedStats = new CachedStats(snapVersion, EMPTY_STATS);
                    }
                    return EMPTY_STATS;
                }
                CachedStats cached = cachedStats;
                if (cached.version() == snapVersion) {
                    return cached.stats();
                }
                // Order does not affect sorting; active elements always occupy [0 .. n).
                System.arraycopy(samplesMs, 0, sortScratch, 0, n);
            } finally {
                ringLock.unlockRead(rStamp);
            }

            // Sort and summarize in-place on pre-allocated sortScratch outside ringLock (zero array allocations).
            double exactSum = 0.0;
            for (int i = 0; i < n; i++) {
                exactSum += sortScratch[i];
            }
            PerfStats stats = computeFromScratchInPlace(sortScratch, n, exactSum);
            if (snapVersion >= cachedStats.version()) {
                cachedStats = new CachedStats(snapVersion, stats);
            }
            return stats;
        }
    }

    public void clear() {
        long stamp = ringLock.writeLock();
        try {
            Arrays.fill(samplesMs, 0.0);
            writeIndex = 0;
            count = 0;
            totalTicks = 0L;
            stateVersion++;
            rollingSum = 0.0;
            rollingMin = Double.POSITIVE_INFINITY;
            rollingMax = Double.NEGATIVE_INFINITY;
            extremaDirty = false;
            lastTickStartNanos = 0L;
            lastServerTickIndex = -1L;
            lastDimCaptureTick = -DIM_SNAPSHOT_INTERVAL_TICKS;
            cachedStats = new CachedStats(stateVersion, EMPTY_STATS);
        } finally {
            ringLock.unlockWrite(stamp);
        }
        lastDimensionSnapshot = null;
        lastDimensionCaptureMs = 0L;
    }

    /**
     * Builds a live server performance snapshot JSON. Call on the server thread when passing a
     * non-null {@code server}; passing {@code null} returns rolling tick stats + JVM metrics +
     * the last cached dimension snapshot safely from any thread.
     */
    public JsonObject captureSnapshot(MinecraftServer server) {
        PerfStats stats = computeCurrentStats();
        if (stats.sampleCount() == 0 && server != null) {
            try {
                float smoothed = server.getCurrentSmoothedTickTime();
                if (Float.isFinite(smoothed) && smoothed > 0.0f) {
                    double tps = computeTps(smoothed);
                    stats = new PerfStats(1, smoothed, smoothed, smoothed, smoothed, smoothed, smoothed,
                            tps, classifyHealth(tps, smoothed));
                }
            } catch (Throwable ignored) {
            }
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("reportType", "server_perf");
        out.addProperty("timestampMs", System.currentTimeMillis());
        out.addProperty("windowSize", samplesMs.length);
        out.addProperty("totalTicksObserved", totalTicks());
        out.addProperty("tps", round2(stats.tps()));
        out.addProperty("meanMspt", round2(stats.meanMspt()));
        out.addProperty("minMspt", round2(stats.minMspt()));
        out.addProperty("p50Mspt", round2(stats.p50Mspt()));
        out.addProperty("p95Mspt", round2(stats.p95Mspt()));
        out.addProperty("p99Mspt", round2(stats.p99Mspt()));
        out.addProperty("maxMspt", round2(stats.maxMspt()));
        out.addProperty("sampleCount", stats.sampleCount());
        out.addProperty("health", stats.health());

        if (server != null) {
            try {
                out.addProperty("serverSmoothedMspt", round2(server.getCurrentSmoothedTickTime()));
                out.addProperty("serverAvgTickMs", round2(server.getAverageTickTimeNanos() / 1_000_000.0));
                out.addProperty("serverTickCount", server.getTickCount());
                out.addProperty("dedicatedServer", server.isDedicatedServer());
                out.addProperty("singleplayer", server.isSingleplayer());
                out.addProperty("playerCount", server.getPlayerList() != null ? server.getPlayerList().getPlayerCount() : 0);
            } catch (Throwable ignored) {
            }
        }

        Runtime rt = Runtime.getRuntime();
        long maxBytes = rt.maxMemory();
        long totalBytes = rt.totalMemory();
        long freeBytes = rt.freeMemory();
        long usedBytes = Math.max(0L, totalBytes - freeBytes);
        double usedMb = usedBytes / (1024.0 * 1024.0);
        double allocatedMb = totalBytes / (1024.0 * 1024.0);
        double maxMb = maxBytes / (1024.0 * 1024.0);
        double heapPct = maxBytes > 0L ? (usedBytes * 100.0) / maxBytes : 0.0;

        JsonObject jvm = new JsonObject();
        jvm.addProperty("heapUsedMb", round1(usedMb));
        jvm.addProperty("heapAllocatedMb", round1(allocatedMb));
        jvm.addProperty("heapMaxMb", round1(maxMb));
        jvm.addProperty("heapUsedPct", round1(heapPct));
        jvm.addProperty("threadCount", Thread.activeCount());
        jvm.addProperty("availableProcessors", rt.availableProcessors());
        out.add("jvm", jvm);

        DimensionSnapshot dimSnap = server != null ? captureDimensionsSafe(server) : lastDimensionSnapshot;
        if (dimSnap != null) {
            out.add("dimensions", dimSnap.toDimensionsJsonArray());
            out.addProperty("totalLoadedChunks", dimSnap.totalLoadedChunks());
            out.addProperty("totalEntities", dimSnap.totalEntities());
            out.addProperty("totalBlockEntities", dimSnap.totalBlockEntities());
            out.addProperty("dimensionsCapturedAtMs",
                    dimSnap.capturedAtMs() > 0L ? dimSnap.capturedAtMs() : lastDimensionCaptureMs);
        } else {
            out.add("dimensions", new JsonArray());
            out.addProperty("totalLoadedChunks", 0);
            out.addProperty("totalEntities", 0);
            out.addProperty("totalBlockEntities", 0);
        }

        return out;
    }

    public JsonObject lastCachedSnapshot() {
        return captureSnapshot(null);
    }

    private DimensionSnapshot captureDimensionsSafe(MinecraftServer server) {
        DimensionSnapshot snap = captureDimensions(server);
        lastDimensionSnapshot = snap;
        lastDimensionCaptureMs = snap.capturedAtMs();
        return snap;
    }

    private static DimensionSnapshot captureDimensions(MinecraftServer server) {
        long nowMs = System.currentTimeMillis();
        Iterable<ServerLevel> levels;
        try {
            levels = server.getAllLevels();
        } catch (Throwable t) {
            return new DimensionSnapshot(new DimEntry[0], 0, 0, 0, nowMs);
        }

        int totalChunks = 0;
        int totalEntities = 0;
        int totalBlockEntities = 0;
        DimEntry[] buffer = new DimEntry[8];
        int entryCount = 0;

        for (ServerLevel level : levels) {
            if (level == null) {
                continue;
            }
            String dimId = resolveDimensionId(level);
            int chunks = 0;
            int entities = 0;
            int players = 0;
            try {
                chunks = level.getChunkSource().getLoadedChunksCount();
            } catch (Throwable ignored) {
            }
            try {
                for (Entity e : level.getAllEntities()) {
                    if (e != null && !e.isRemoved()) {
                        entities++;
                    }
                }
            } catch (Throwable ignored) {
            }
            try {
                players = level.players().size();
            } catch (Throwable ignored) {
            }
            int tickingBes = countTickingBlockEntities(level);

            totalChunks += Math.max(0, chunks);
            totalEntities += Math.max(0, entities);
            if (tickingBes > 0) {
                totalBlockEntities += tickingBes;
            }

            if (entryCount == buffer.length) {
                buffer = Arrays.copyOf(buffer, buffer.length << 1);
            }
            buffer[entryCount++] = new DimEntry(dimId, chunks, entities, tickingBes, players);
        }

        DimEntry[] trimmed = entryCount == buffer.length ? buffer : Arrays.copyOf(buffer, entryCount);
        return new DimensionSnapshot(trimmed, totalChunks, totalEntities, totalBlockEntities, nowMs);
    }

    private static String resolveDimensionId(ServerLevel level) {
        try {
            Object key = level.dimension();
            if (key == null) {
                return "unknown";
            }
            String cached = DIM_ID_CACHE.get(key);
            if (cached != null) {
                return cached;
            }
            String id = level.dimension().identifier().toString();
            if (DIM_ID_CACHE.size() < MAX_CACHED_DIM_IDS) {
                DIM_ID_CACHE.putIfAbsent(key, id);
            }
            return id;
        } catch (Throwable ignored) {
            return "unknown";
        }
    }

    @SuppressWarnings("unchecked")
    static int countTickingBlockEntities(ServerLevel level) {
        if (level == null || BLOCK_ENTITY_TICKERS_FIELD == null) {
            return -1;
        }
        try {
            Object raw = BLOCK_ENTITY_TICKERS_FIELD.get(level);
            if (raw instanceof List<?> list) {
                int alive = 0;
                if (list instanceof RandomAccess) {
                    for (int i = 0, n = list.size(); i < n; i++) {
                        if (list.get(i) instanceof TickingBlockEntity tbe && !tbe.isRemoved()) {
                            alive++;
                        }
                    }
                } else {
                    for (Object item : list) {
                        if (item instanceof TickingBlockEntity tbe && !tbe.isRemoved()) {
                            alive++;
                        }
                    }
                }
                return alive;
            }
        } catch (Throwable ignored) {
        }
        return -1;
    }

    private static Field resolveBlockEntityTickersField() {
        try {
            Field f = Level.class.getDeclaredField("blockEntityTickers");
            f.setAccessible(true);
            return f;
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static double round1(double v) {
        return Double.isFinite(v) ? Math.round(v * 10.0) / 10.0 : 0.0;
    }

    private static double round2(double v) {
        return Double.isFinite(v) ? Math.round(v * 100.0) / 100.0 : 0.0;
    }
}
