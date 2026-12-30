package com.oalgocraft.core.spawn;

import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.BiConsumer;
import java.util.function.IntConsumer;
import java.util.function.IntFunction;

/**
 * Pure-Java, Minecraft-agnostic parallel-propose -> serial-commit execution engine backed by a
 * bounded daemon worker pool.
 *
 * <p>Memory-visibility contract:
 * <ul>
 *   <li>Each parallel slice writes exclusively to its disjoint index range {@code [start, end)} of
 *       the per-batch {@code results} and {@code errors} arrays, then signals a
 *       {@link CountDownLatch}.</li>
 *   <li>The calling (Server) thread blocks on {@link CountDownLatch#await()} before reading any
 *       proposal or performing any world/state mutation, establishing a strict happens-before edge
 *       and guaranteeing the world is quiescent (read-only) throughout the Propose phase.</li>
 *   <li>The Commit phase executes strictly on the calling thread in exact original list order
 *       {@code 0 .. n-1}. Any per-item worker or commit failure routes solely that item to
 *       {@code fallbackCommitter}.</li>
 * </ul>
 */
public final class ParallelSpawnPipeline {
    public static final double MIN_PLAYER_DIST_SQR = 24.0 * 24.0;
    public static final double RESPAWN_EXCLUSION_DIST_SQR = 24.0 * 24.0;

    private static final int MIN_ITEMS_PER_SLICE = 16;
    private static final int MAX_RETAINED_BATCH = 4096;
    private static final ThreadLocal<BatchBuffers> BUFFERS = ThreadLocal.withInitial(BatchBuffers::new);

    private final ExecutorService executor;
    private final int workerThreads;
    private final boolean ownsExecutor;

    private static volatile ParallelSpawnPipeline sharedInstance;

    public ParallelSpawnPipeline(int workerThreads) {
        this(createBoundedPool(workerThreads), workerThreads, true);
    }

    public ParallelSpawnPipeline(ExecutorService executor, int workerThreads, boolean ownsExecutor) {
        this.executor = executor;
        this.workerThreads = Math.max(1, workerThreads);
        this.ownsExecutor = ownsExecutor;
    }

    public static ParallelSpawnPipeline shared() {
        ParallelSpawnPipeline instance = sharedInstance;
        if (instance == null) {
            synchronized (ParallelSpawnPipeline.class) {
                instance = sharedInstance;
                if (instance == null) {
                    instance = new ParallelSpawnPipeline(ParallelSpawnConfig.WORKER_THREADS);
                    sharedInstance = instance;
                }
            }
        }
        return instance;
    }

    private static ExecutorService createBoundedPool(int threads) {
        int clamped = Math.max(2, Math.min(16, threads));
        AtomicInteger id = new AtomicInteger(1);
        return Executors.newFixedThreadPool(clamped, runnable -> {
            Thread t = new Thread(runnable, "oalgocraft-parallel-spawn-" + id.getAndIncrement());
            t.setDaemon(true);
            t.setPriority(Math.max(Thread.MIN_PRIORITY, Thread.NORM_PRIORITY - 1));
            return t;
        });
    }

    public int workerThreads() {
        return this.workerThreads;
    }

    /**
     * Executes a batch using the Propose-in-Parallel -> Commit-Serially pattern.
     *
     * @return {@code true} if the batch ran through the parallel pipeline, {@code false} if
     *         bypassed (disabled or below threshold) and executed serially via
     *         {@code fallbackCommitter}.
     */
    @SuppressWarnings("unchecked")
    public <T, P> boolean executeBatch(
            List<T> items,
            int threshold,
            boolean enabled,
            IntFunction<P> proposer,
            BiConsumer<T, P> committer,
            BiConsumer<T, Throwable> fallbackCommitter,
            ParallelSpawnMetrics metrics) {
        int n = items.size();
        if (n == 0) {
            return false;
        }
        if (!enabled || n < threshold || this.workerThreads <= 1) {
            if (metrics != null) {
                metrics.recordBatchBypassed();
            }
            for (int i = 0; i < n; i++) {
                fallbackCommitter.accept(items.get(i), null);
            }
            return false;
        }

        BatchBuffers buffers = BUFFERS.get();
        buffers.ensure(n);
        Object[] results = buffers.results;
        Throwable[] errors = buffers.errors;

        int maxSlices = Math.max(1, n / MIN_ITEMS_PER_SLICE);
        int sliceCount = Math.min(this.workerThreads, maxSlices);
        if (sliceCount <= 1) {
            if (metrics != null) {
                metrics.recordBatchBypassed();
            }
            for (int i = 0; i < n; i++) {
                fallbackCommitter.accept(items.get(i), null);
            }
            return false;
        }

        long proposeStart = System.nanoTime();
        int workerSlices = sliceCount - 1;
        CountDownLatch latch = new CountDownLatch(workerSlices);

        int baseSize = n / sliceCount;
        int remainder = n % sliceCount;

        // Submit slices 1 .. sliceCount-1 to bounded worker pool; calling thread runs slice 0 inline.
        int offset = baseSize + (0 < remainder ? 1 : 0);
        int slice0End = offset;

        for (int s = 1; s < sliceCount; s++) {
            int start = offset;
            int end = start + baseSize + (s < remainder ? 1 : 0);
            offset = end;
            try {
                this.executor.execute(() -> {
                    try {
                        runSlice(start, end, proposer, results, errors);
                    } finally {
                        latch.countDown();
                    }
                });
            } catch (RejectedExecutionException rejected) {
                // Pool shut down or saturated: run slice inline on calling thread so no item is lost.
                try {
                    runSlice(start, end, proposer, results, errors);
                } finally {
                    latch.countDown();
                }
            }
        }

        // Calling thread participates in read-only Propose for slice 0 while workers run.
        runSlice(0, slice0End, proposer, results, errors);

        boolean interrupted = false;
        while (true) {
            try {
                latch.await();
                break;
            } catch (InterruptedException e) {
                interrupted = true;
            }
        }
        if (interrupted) {
            Thread.currentThread().interrupt();
        }
        long proposeNanos = System.nanoTime() - proposeStart;

        // Strictly serial Commit phase on calling thread in exact original (shuffled) order.
        long commitStart = System.nanoTime();
        try {
            for (int i = 0; i < n; i++) {
                T item = items.get(i);
                Throwable err = errors[i];
                P proposal = (P) results[i];
                if (err != null || proposal == null) {
                    if (metrics != null) {
                        metrics.incrementFallbacks();
                    }
                    fallbackCommitter.accept(item, err);
                } else {
                    try {
                        committer.accept(item, proposal);
                    } catch (Throwable commitErr) {
                        if (metrics != null) {
                            metrics.incrementFallbacks();
                        }
                        fallbackCommitter.accept(item, commitErr);
                    }
                }
            }
        } finally {
            buffers.clear(n);
        }
        long commitNanos = System.nanoTime() - commitStart;

        if (metrics != null) {
            metrics.recordBatchRun(n, proposeNanos, commitNanos);
        }
        return true;
    }

    private static <P> void runSlice(
            int start,
            int end,
            IntFunction<P> proposer,
            Object[] results,
            Throwable[] errors) {
        for (int i = start; i < end; i++) {
            try {
                results[i] = proposer.apply(i);
            } catch (Throwable t) {
                errors[i] = t;
            }
        }
    }

    /**
     * Zero-object-array variant of {@link #executeBatch} for callers that write read-only
     * proposals into disjoint pre-allocated primitive slots indexed {@code 0 .. count-1}.
     *
     * <p>Preserves the exact same {@link CountDownLatch} happens-before contract and strictly
     * serial calling-thread commit order {@code 0 .. count-1}. Callers must capture per-index
     * failures inside {@code proposer} and handle fallback inside {@code committer}.
     */
    public boolean executeIndexed(
            int count,
            int threshold,
            boolean enabled,
            IntConsumer proposer,
            IntConsumer committer,
            ParallelSpawnMetrics metrics) {
        if (count <= 0) {
            return false;
        }
        if (!enabled || count < threshold || this.workerThreads <= 1) {
            if (metrics != null) {
                metrics.recordBatchBypassed();
            }
            for (int i = 0; i < count; i++) {
                proposer.accept(i);
                committer.accept(i);
            }
            return false;
        }

        int maxSlices = Math.max(1, count / MIN_ITEMS_PER_SLICE);
        int sliceCount = Math.min(this.workerThreads, maxSlices);
        if (sliceCount <= 1) {
            if (metrics != null) {
                metrics.recordBatchBypassed();
            }
            for (int i = 0; i < count; i++) {
                proposer.accept(i);
                committer.accept(i);
            }
            return false;
        }

        long proposeStart = System.nanoTime();
        int workerSlices = sliceCount - 1;
        CountDownLatch latch = new CountDownLatch(workerSlices);

        int baseSize = count / sliceCount;
        int remainder = count % sliceCount;
        int offset = baseSize + (0 < remainder ? 1 : 0);
        int slice0End = offset;

        for (int s = 1; s < sliceCount; s++) {
            int start = offset;
            int end = start + baseSize + (s < remainder ? 1 : 0);
            offset = end;
            try {
                this.executor.execute(() -> {
                    try {
                        runSliceIndexed(start, end, proposer);
                    } finally {
                        latch.countDown();
                    }
                });
            } catch (RejectedExecutionException rejected) {
                try {
                    runSliceIndexed(start, end, proposer);
                } finally {
                    latch.countDown();
                }
            }
        }

        runSliceIndexed(0, slice0End, proposer);

        boolean interrupted = false;
        while (true) {
            try {
                latch.await();
                break;
            } catch (InterruptedException e) {
                interrupted = true;
            }
        }
        if (interrupted) {
            Thread.currentThread().interrupt();
        }
        long proposeNanos = System.nanoTime() - proposeStart;

        long commitStart = System.nanoTime();
        for (int i = 0; i < count; i++) {
            committer.accept(i);
        }
        long commitNanos = System.nanoTime() - commitStart;

        if (metrics != null) {
            metrics.recordBatchRun(count, proposeNanos, commitNanos);
        }
        return true;
    }

    private static void runSliceIndexed(int start, int end, IntConsumer proposer) {
        for (int i = start; i < end; i++) {
            proposer.accept(i);
        }
    }

    /**
     * Computes squared Euclidean distance from {@code (x, y, z)} to the nearest player in a flat
     * {@code [x0, y0, z0, x1, y1, z1, ...]} coordinate snapshot. Returns
     * {@link Double#POSITIVE_INFINITY} if no players are present.
     */
    public static double nearestPlayerDistSqr(double[] playerCoords, double x, double y, double z) {
        return nearestPlayerDistSqr(playerCoords, playerCoords.length, x, y, z);
    }

    public static double nearestPlayerDistSqr(
            double[] playerCoords, int length, double x, double y, double z) {
        int len = Math.min(length, playerCoords.length);
        if (len < 3) {
            return Double.POSITIVE_INFINITY;
        }
        double best = Double.POSITIVE_INFINITY;
        for (int i = 0; i + 2 < len; i += 3) {
            double dx = playerCoords[i] - x;
            double dy = playerCoords[i + 1] - y;
            double dz = playerCoords[i + 2] - z;
            double d2 = dx * dx + dy * dy + dz * dz;
            if (d2 < best) {
                best = d2;
            }
        }
        return best;
    }

    /**
     * Exact parity check with {@code BlockPos.closerToCenterThan(new Vec3(x, y, z), 24.0)}.
     *
     * @param respawnCenterX {@code respawnPos.getX() + 0.5}
     * @param respawnCenterY {@code respawnPos.getY() + 0.5}
     * @param respawnCenterZ {@code respawnPos.getZ() + 0.5}
     */
    public static boolean isWithinRespawnExclusion(
            double respawnCenterX,
            double respawnCenterY,
            double respawnCenterZ,
            double x,
            double y,
            double z) {
        double dx = respawnCenterX - x;
        double dy = respawnCenterY - y;
        double dz = respawnCenterZ - z;
        return (dx * dx + dy * dy + dz * dz) < RESPAWN_EXCLUSION_DIST_SQR;
    }

    public void shutdown() {
        if (this.ownsExecutor) {
            this.executor.shutdownNow();
        }
    }

    private static final class BatchBuffers {
        Object[] results = new Object[0];
        Throwable[] errors = new Throwable[0];

        void ensure(int size) {
            if (results.length < size) {
                int next = Math.max(size, results.length * 2);
                results = new Object[next];
                errors = new Throwable[next];
            }
        }

        void clear(int usedCount) {
            if (results.length > MAX_RETAINED_BATCH) {
                results = new Object[0];
                errors = new Throwable[0];
                return;
            }
            int limit = Math.min(usedCount, results.length);
            java.util.Arrays.fill(results, 0, limit, null);
            java.util.Arrays.fill(errors, 0, limit, null);
        }
    }
}
