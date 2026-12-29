package com.oalgocraft.core.perf;

import com.oalgocraft.core.OalgoCraft;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.ForkJoinPool;
import java.util.concurrent.ForkJoinTask;
import java.util.concurrent.RecursiveAction;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Consumer;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Parallelizes NeoForge {@code NeoForgeRegistryCallbacks$BlockCallbacks.lambda$onBake$0()}
 * ({@code BlockStateBase::initCache}) across all available CPU cores.
 *
 * <p>Blocks are partitioned by the root package of their highest non-vanilla {@link Block}
 * superclass (e.g. {@code ca.teamdman} for all SFM blocks, {@code com.simibubi} for Create and
 * addons extending Create base blocks) so every block belonging to the same mod or shared library
 * executes sequentially on a single worker thread — preventing concurrent access to mod-level
 * static {@code HashMap} shape caches (such as SFM's {@code ShapeCache}) — while independent mods
 * execute in parallel across cores in LPT (largest-state-count-first) order.
 *
 * <p>Safety guard: if FerriteCore's {@code BlockStateCacheImpl} is present on the classpath and
 * its {@code CACHE_COLLIDE} or {@code CACHE_FACE_STURDY} maps are NOT synchronized/concurrent,
 * falls back cleanly to sequential execution.
 */
public final class BlockCallbacksParallelInit {
    static final int MIN_PARALLEL_BLOCKS = 256;
    static final int DEFAULT_MAX_WORKERS = 6;
    static final String WORKERS_PROPERTY = "oalgocraft.perf.blockStateInitWorkers";
    static final String WORKERS_ALIAS_PROPERTY = "oalgocraft.perf.blockstate_init_threads";

    private BlockCallbacksParallelInit() {}

    /**
     * Computes a GC-friendly worker count so parallel {@code BlockStateBase.initCache()} leaves
     * ample CPU cores for ZGC/G1 concurrent GC threads and avoids 100%-heap allocation stalls
     * during the 2M+ block-state boot burst.
     */
    static int resolveWorkerCount(int availableProcessors, int bucketCount) {
        int cpus = Math.max(1, availableProcessors);
        int defaultCap = cpus <= 2 ? 1 : Math.min(DEFAULT_MAX_WORKERS, Math.max(2, cpus / 2));
        int cap = defaultCap;
        String override = System.getProperty(WORKERS_PROPERTY);
        if (override == null || override.isBlank()) {
            override = System.getProperty(WORKERS_ALIAS_PROPERTY);
        }
        if (override != null && !override.isBlank()) {
            try {
                cap = Math.max(1, Math.min(cpus, Integer.parseInt(override.trim())));
            } catch (NumberFormatException ignored) {
                cap = defaultCap;
            }
        }
        return Math.max(1, Math.min(cap, bucketCount));
    }

    /**
     * Checks whether it is safe to run {@code BlockStateBase.initCache()} concurrently across
     * distinct mod buckets.
     */
    public static boolean isSafeToParallelize() {
        if (!OalgoPerfFlags.PARALLEL_BLOCKSTATE_INIT) {
            return false;
        }
        if (Runtime.getRuntime().availableProcessors() <= 1) {
            return false;
        }
        return isFerriteCoreThreadSafe();
    }

    static boolean isFerriteCoreThreadSafe() {
        try {
            Class<?> impl = Class.forName(
                    "malte0811.ferritecore.impl.BlockStateCacheImpl",
                    false,
                    BlockCallbacksParallelInit.class.getClassLoader());
            return isThreadSafeMapField(impl, "CACHE_COLLIDE")
                    && isThreadSafeMapField(impl, "CACHE_FACE_STURDY");
        } catch (ClassNotFoundException ignored) {
            return true;
        } catch (Throwable t) {
            OalgoCraft.LOG.warn(
                    "[oalgocraft-perf] Unable to verify FerriteCore thread-safety; using sequential initCache: {}",
                    t.toString());
            return false;
        }
    }

    static boolean isThreadSafeMapField(Class<?> owner, String fieldName) throws Exception {
        Field f = owner.getDeclaredField(fieldName);
        f.setAccessible(true);
        Object value = f.get(null);
        return isThreadSafeMapInstance(value);
    }

    static boolean isThreadSafeMapInstance(Object value) {
        if (value == null) {
            return true;
        }
        if (value instanceof ConcurrentMap<?, ?>) {
            return true;
        }
        String className = value.getClass().getName();
        return className.contains("SynchronizedMap") || className.contains("Concurrent");
    }

    /**
     * Computes a concurrency-isolation bucket key for a {@link Block} class by walking up to its
     * highest non-vanilla {@link Block} superclass and taking the first two package segments
     * (e.g. {@code ca.teamdman.sfm.common.block.FancyCableBlock} -> {@code ca.teamdman}).
     * Vanilla {@code net.minecraft.*} blocks are thread-safe and grouped per class.
     */
    static String bucketKeyForClass(Class<?> blockClass) {
        Class<?> highestModded = null;
        for (Class<?> c = blockClass; c != null && c != Object.class; c = c.getSuperclass()) {
            String name = c.getName();
            if (name.startsWith("net.minecraft.") || name.startsWith("net.neoforged.")) {
                break;
            }
            highestModded = c;
        }
        if (highestModded == null) {
            return blockClass.getName();
        }
        return rootPackage(highestModded.getPackageName());
    }

    static String rootPackage(String pkg) {
        if (pkg == null || pkg.isEmpty()) {
            return "";
        }
        int firstDot = pkg.indexOf('.');
        if (firstDot < 0) {
            return pkg;
        }
        int secondDot = pkg.indexOf('.', firstDot + 1);
        return secondDot < 0 ? pkg : pkg.substring(0, secondDot);
    }

    /**
     * Runs {@code BlockStateBase::initCache} across all {@code addedBlocks} in parallel (partitioned
     * by mod root package) and clears {@code addedBlocks}. Returns {@code true} if handled in
     * parallel; {@code false} to let vanilla sequential loop run.
     */
    public static boolean initAllParallel(Set<Block> addedBlocks) {
        if (addedBlocks == null || addedBlocks.size() < MIN_PARALLEL_BLOCKS) {
            return false;
        }
        if (!isSafeToParallelize()) {
            OalgoCraft.LOG.info(
                    "[oalgocraft-perf] Parallel BlockState.initCache skipped (FerriteCore maps unsynchronized or disabled); using sequential init");
            return false;
        }

        long t0 = System.nanoTime();
        int totalBlocks = addedBlocks.size();
        Map<String, Bucket> byKey = new HashMap<>(256);
        int totalStates = 0;
        for (Block block : addedBlocks) {
            int stateCount = block.getStateDefinition().getPossibleStates().size();
            totalStates += stateCount;
            String key = bucketKeyForClass(block.getClass());
            Bucket bucket = byKey.computeIfAbsent(key, ignored -> new Bucket());
            bucket.blocks.add(block);
            bucket.totalStates += stateCount;
        }

        List<Bucket> buckets = new ArrayList<>(byKey.values());
        // LPT scheduling: largest state-count mod buckets first so no large mod straggles at the end.
        buckets.sort(Comparator.comparingInt((Bucket b) -> b.totalStates).reversed());

        int workers = resolveWorkerCount(Runtime.getRuntime().availableProcessors(), buckets.size());
        ConcurrentLinkedQueue<BlockState> serialRetries = new ConcurrentLinkedQueue<>();

        // Pre-warm a single BlockState sequentially before parallel fan-out so global one-time
        // static initializers (such as Lithium's synchronized BlockInfoInitializer) complete once
        // without all worker threads blocking on the same monitor (~425ms JFR contention).
        BlockState prewarmedState = prewarmOneState(buckets, serialRetries);

        runWorkStealing(buckets, workers, bucket -> {
            List<Block> blocks = bucket.blocks;
            for (int bi = 0, bn = blocks.size(); bi < bn; bi++) {
                List<BlockState> states = blocks.get(bi).getStateDefinition().getPossibleStates();
                for (int si = 0, sn = states.size(); si < sn; si++) {
                    BlockState state = states.get(si);
                    if (state == prewarmedState) {
                        continue;
                    }
                    try {
                        state.initCache();
                    } catch (Throwable t) {
                        serialRetries.add(state);
                    }
                }
            }
        });
        int retried = drainSerialRetries(serialRetries, BlockState::initCache);
        addedBlocks.clear();

        long elapsedMs = (System.nanoTime() - t0) / 1_000_000L;
        if (retried > 0) {
            OalgoCraft.LOG.warn(
                    "[oalgocraft-perf] Parallel BlockState.initCache recovered {} state(s) via serial main-thread retry",
                    retried);
        }
        OalgoCraft.LOG.info(
                "[oalgocraft-perf] Parallel BlockState.initCache completed: {} states across {} blocks ({} buckets) in {} ms ({} workers)",
                totalStates,
                totalBlocks,
                buckets.size(),
                elapsedMs,
                workers);
        return true;
    }

    private static BlockState prewarmOneState(
            List<Bucket> buckets, ConcurrentLinkedQueue<BlockState> serialRetries) {
        for (int i = 0, bn = buckets.size(); i < bn; i++) {
            List<Block> blocks = buckets.get(i).blocks;
            for (int bi = 0, k = blocks.size(); bi < k; bi++) {
                List<BlockState> states = blocks.get(bi).getStateDefinition().getPossibleStates();
                if (!states.isEmpty()) {
                    BlockState first = states.get(0);
                    try {
                        first.initCache();
                    } catch (Throwable t) {
                        serialRetries.add(first);
                    }
                    return first;
                }
            }
        }
        return null;
    }

    static <T> int drainSerialRetries(ConcurrentLinkedQueue<T> retries, Consumer<T> action) {
        int count = 0;
        T item;
        while ((item = retries.poll()) != null) {
            count++;
            try {
                action.accept(item);
            } catch (Throwable t) {
                OalgoCraft.LOG.warn(
                        "[oalgocraft-perf] BlockState.initCache failed on serial retry for {}: {}",
                        item,
                        t.toString());
            }
        }
        return count;
    }

    private static final class Bucket {
        final List<Block> blocks = new ArrayList<>();
        int totalStates;
    }

    static <T> void runWorkStealing(List<T> items, int workers, Consumer<T> action) {
        int count = items.size();
        if (count == 0) {
            return;
        }
        if (workers <= 1 || count == 1) {
            for (int i = 0; i < count; i++) {
                action.accept(items.get(i));
            }
            return;
        }
        AtomicInteger nextIndex = new AtomicInteger(0);
        List<RecursiveAction> tasks = new ArrayList<>(workers);
        for (int w = 0; w < workers; w++) {
            tasks.add(new RecursiveAction() {
                @Override
                protected void compute() {
                    while (true) {
                        int idx = nextIndex.getAndIncrement();
                        if (idx >= count) {
                            return;
                        }
                        action.accept(items.get(idx));
                    }
                }
            });
        }
        if (ForkJoinTask.inForkJoinPool()) {
            ForkJoinTask.invokeAll(tasks);
        } else {
            ForkJoinPool.commonPool().invoke(new RecursiveAction() {
                @Override
                protected void compute() {
                    ForkJoinTask.invokeAll(tasks);
                }
            });
        }
    }
}
