package com.oalgocraft.mind.companion.debug;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import java.lang.reflect.Field;
import java.util.Arrays;
import java.util.List;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.TickingBlockEntity;
import net.neoforged.neoforge.event.tick.ServerTickEvent;

/**
 * Server-side rolling tick-time ring buffer and live JVM / per-dimension performance watchdog.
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
    private static final Field BLOCK_ENTITY_TICKERS_FIELD = resolveBlockEntityTickersField();
    private static volatile ServerPerfWatchdog instance;

    private final Object lock = new Object();
    private final double[] samplesMs;
    private int writeIndex;
    private int count;
    private long totalTicks;
    private long lastTickStartNanos;
    private long lastServerTickIndex = -1L;

    private volatile JsonObject lastDimensionSnapshot;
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

    public ServerPerfWatchdog() {
        this(DEFAULT_WINDOW_SIZE);
    }

    public ServerPerfWatchdog(int windowSize) {
        if (windowSize <= 0) {
            throw new IllegalArgumentException("windowSize must be > 0, got " + windowSize);
        }
        this.samplesMs = new double[windowSize];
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
        double clamped = Math.max(0.0, Math.min(100.0, p));
        if (sorted.length == 1) {
            return sorted[0];
        }
        double rank = (clamped / 100.0) * (sorted.length - 1);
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
            return new PerfStats(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, MAX_TPS, "HEALTHY");
        }
        double[] valid = new double[tickSamplesMs.length];
        int n = 0;
        double sum = 0.0;
        for (double v : tickSamplesMs) {
            if (Double.isFinite(v) && v >= 0.0) {
                valid[n++] = v;
                sum += v;
            }
        }
        if (n == 0) {
            return new PerfStats(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, MAX_TPS, "HEALTHY");
        }
        double[] sorted = Arrays.copyOf(valid, n);
        Arrays.sort(sorted);
        double min = sorted[0];
        double max = sorted[n - 1];
        double mean = sum / n;
        double p50 = percentile(sorted, 50.0);
        double p95 = percentile(sorted, 95.0);
        double p99 = percentile(sorted, 99.0);
        double tps = computeTps(mean);
        return new PerfStats(n, min, mean, p50, p95, p99, max, tps, classifyHealth(tps, p95));
    }

    // -------------------------------------------------------------------------
    // Rolling ring buffer API
    // -------------------------------------------------------------------------

    public int getWindowSize() {
        return samplesMs.length;
    }

    public int sampleCount() {
        synchronized (lock) {
            return count;
        }
    }

    public long totalTicks() {
        synchronized (lock) {
            return totalTicks;
        }
    }

    public void recordSampleMs(double mspt) {
        if (!Double.isFinite(mspt) || mspt < 0.0) {
            return;
        }
        synchronized (lock) {
            samplesMs[writeIndex] = mspt;
            writeIndex = (writeIndex + 1) % samplesMs.length;
            if (count < samplesMs.length) {
                count++;
            }
            totalTicks++;
        }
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
        synchronized (lock) {
            lastTickStartNanos = System.nanoTime();
        }
    }

    /**
     * Records elapsed time since {@link #onTickStart()} if armed.
     */
    public void onTickEnd() {
        long start;
        long now = System.nanoTime();
        synchronized (lock) {
            start = lastTickStartNanos;
            lastTickStartNanos = 0L;
        }
        if (start > 0L && now >= start) {
            recordSampleNanos(now - start);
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
            if (tick - lastDimCaptureTick >= DIM_SNAPSHOT_INTERVAL_TICKS || lastDimensionSnapshot == null) {
                lastDimensionSnapshot = captureDimensions(server);
                lastDimensionCaptureMs = System.currentTimeMillis();
                lastDimCaptureTick = tick;
            }
        } catch (Throwable ignored) {
            // Diagnostics must never crash the server tick loop.
        }
    }

    private void recordFromServer(MinecraftServer server) {
        long[] tickTimes = server.getTickTimesNanos();
        int tickCount = server.getTickCount();
        if (tickTimes != null && tickTimes.length > 0 && tickCount > 0) {
            int idx = (tickCount - 1) % tickTimes.length;
            long nanos = tickTimes[idx];
            boolean shouldRecord;
            synchronized (lock) {
                shouldRecord = tickCount != lastServerTickIndex;
                lastServerTickIndex = tickCount;
            }
            if (shouldRecord && nanos >= 0L) {
                recordSampleNanos(nanos);
                return;
            }
        }
        long start;
        synchronized (lock) {
            start = lastTickStartNanos;
            lastTickStartNanos = 0L;
        }
        if (start > 0L) {
            long elapsed = System.nanoTime() - start;
            if (elapsed >= 0L) {
                recordSampleNanos(elapsed);
            }
        }
    }

    public double[] snapshotSamplesMs() {
        synchronized (lock) {
            if (count == 0) {
                return new double[0];
            }
            double[] copy = new double[count];
            int start = (writeIndex - count + samplesMs.length) % samplesMs.length;
            for (int i = 0; i < count; i++) {
                copy[i] = samplesMs[(start + i) % samplesMs.length];
            }
            return copy;
        }
    }

    public PerfStats computeCurrentStats() {
        return computeStats(snapshotSamplesMs());
    }

    public void clear() {
        synchronized (lock) {
            Arrays.fill(samplesMs, 0.0);
            writeIndex = 0;
            count = 0;
            totalTicks = 0L;
            lastTickStartNanos = 0L;
            lastServerTickIndex = -1L;
            lastDimCaptureTick = -DIM_SNAPSHOT_INTERVAL_TICKS;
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
                    stats = computeStats(new double[]{smoothed});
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

        JsonObject dimSnap = server != null ? captureDimensionsSafe(server) : lastDimensionSnapshot;
        if (dimSnap != null) {
            out.add("dimensions", dimSnap.has("list") ? dimSnap.getAsJsonArray("list").deepCopy() : new JsonArray());
            out.addProperty("totalLoadedChunks", JsonUtil.getInt(dimSnap, "totalLoadedChunks", 0));
            out.addProperty("totalEntities", JsonUtil.getInt(dimSnap, "totalEntities", 0));
            out.addProperty("totalBlockEntities", JsonUtil.getInt(dimSnap, "totalBlockEntities", 0));
            out.addProperty("dimensionsCapturedAtMs", JsonUtil.getLong(dimSnap, "capturedAtMs", lastDimensionCaptureMs));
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

    private JsonObject captureDimensionsSafe(MinecraftServer server) {
        JsonObject snap = captureDimensions(server);
        lastDimensionSnapshot = snap;
        lastDimensionCaptureMs = System.currentTimeMillis();
        return snap;
    }

    private static JsonObject captureDimensions(MinecraftServer server) {
        JsonArray list = new JsonArray();
        int totalChunks = 0;
        int totalEntities = 0;
        int totalBlockEntities = 0;

        Iterable<ServerLevel> levels;
        try {
            levels = server.getAllLevels();
        } catch (Throwable t) {
            JsonObject empty = new JsonObject();
            empty.add("list", list);
            empty.addProperty("capturedAtMs", System.currentTimeMillis());
            return empty;
        }

        for (ServerLevel level : levels) {
            if (level == null) {
                continue;
            }
            String dimId = "unknown";
            int chunks = 0;
            int entities = 0;
            int tickingBes = -1;
            int players = 0;
            try {
                dimId = level.dimension().identifier().toString();
            } catch (Throwable ignored) {
            }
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
            tickingBes = countTickingBlockEntities(level);

            totalChunks += Math.max(0, chunks);
            totalEntities += Math.max(0, entities);
            if (tickingBes > 0) {
                totalBlockEntities += tickingBes;
            }

            JsonObject dim = new JsonObject();
            dim.addProperty("dimension", dimId);
            dim.addProperty("loadedChunks", chunks);
            dim.addProperty("entities", entities);
            dim.addProperty("tickingBlockEntities", tickingBes);
            dim.addProperty("players", players);
            list.add(dim);
        }

        JsonObject snap = new JsonObject();
        snap.add("list", list);
        snap.addProperty("totalLoadedChunks", totalChunks);
        snap.addProperty("totalEntities", totalEntities);
        snap.addProperty("totalBlockEntities", totalBlockEntities);
        snap.addProperty("capturedAtMs", System.currentTimeMillis());
        return snap;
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
                for (Object item : list) {
                    if (item instanceof TickingBlockEntity tbe && !tbe.isRemoved()) {
                        alive++;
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
