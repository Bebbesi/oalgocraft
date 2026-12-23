package com.oalgocraft.core.resources;

import com.mojang.datafixers.DataFixer;
import com.oalgocraft.core.perf.DataFixerCaches;
import net.minecraft.util.datafix.DataFixTypes;

import java.lang.ref.WeakReference;
import java.util.Map;
import java.util.Set;
import java.util.WeakHashMap;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ForkJoinWorkerThread;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Function;
import java.util.function.Supplier;

/**
 * Prevents the "Loading terrain" {@link java.util.concurrent.ForkJoinPool} deadlock observed when
 * {@code Worker-Main-*} threads load legacy structure templates concurrently:
 * <ol>
 *   <li>{@code StructureTemplateManager.get} previously invoked {@link Map#computeIfAbsent},
 *       holding the backing {@code ConcurrentHashMap} bin lock or Guava {@code LocalCache$Segment}
 *       {@code ReentrantLock} (4 segments by default when replaced by Integrated API's expiry
 *       cache) across {@code tryLoad -> DataFixTypes.updateToCurrentVersion -> Type.rewrite}.</li>
 *   <li>DFU's {@code Type.rewrite} calls {@link java.util.concurrent.CompletableFuture#join()} on
 *       {@code PENDING_REWRITE_CACHE}. On a {@link ForkJoinWorkerThread}, {@code join()} enters
 *       {@code ForkJoinPool.helpAsyncBlocker()} and re-entrantly executes unrelated
 *       {@code ChunkGenerator.createStructures} tasks on the same stack while still holding both
 *       any caller cache lock AND any outer {@code PENDING_REWRITE_CACHE} future — deadlocking
 *       either across two workers or against itself.</li>
 * </ol>
 *
 * <p>{@link #getOrLoadLockFree} computes misses completely outside any map/segment lock and inserts
 * via {@link Map#putIfAbsent} only when the reload/remove epoch has not advanced.
 * {@link #updateDataFixSafely} executes cold ({@code fromVersion < toVersion}) DFU updates called
 * from a {@link ForkJoinWorkerThread} on a single dedicated non-ForkJoin daemon thread (parking the
 * caller on a plain {@link CountDownLatch} — never {@code CompletableFuture.join()}) until the
 * {@code (DataFixer, DataFixTypes, fromVersion, toVersion)} rule has been compiled into DFU's
 * {@code Type.REWRITE_CACHE}, after which all calls run inline at full concurrency until
 * {@link DataFixerCaches} empties that cache.
 */
public final class StructureTemplateLoading {
    private static final long DFU_THREAD_IDLE_TIMEOUT_SECONDS = 30L;

    private static final ThreadPoolExecutor DFU_COMPILER = createDfuCompiler();
    private static final WeakHashMap<DataFixer, Set<WarmKey>> WARMED_BY_FIXER = new WeakHashMap<>();
    private static volatile WarmEntry cachedEntry;

    private StructureTemplateLoading() {
    }

    private static ThreadPoolExecutor createDfuCompiler() {
        ThreadPoolExecutor executor = new ThreadPoolExecutor(
                1,
                1,
                DFU_THREAD_IDLE_TIMEOUT_SECONDS,
                TimeUnit.SECONDS,
                new LinkedBlockingQueue<>(),
                runnable -> {
                    Thread thread = new Thread(runnable, "OalgoCraft-DFU-Compiler");
                    thread.setDaemon(true);
                    return thread;
                }
        );
        executor.allowCoreThreadTimeOut(true);
        return executor;
    }

    /**
     * Looks up {@code key} in {@code repository} and, on miss, evaluates {@code loader} strictly
     * outside any map/segment lock. Uses {@link Map#putIfAbsent} so concurrent racers converge on
     * a single canonical cached value, and skips caching if {@code invalidationEpoch} changed while
     * {@code loader} was running (e.g. a concurrent {@code onResourceManagerReload} or
     * {@code remove}).
     */
    public static <K, V> V getOrLoadLockFree(
            Map<K, V> repository,
            K key,
            Function<? super K, ? extends V> loader,
            AtomicLong invalidationEpoch
    ) {
        V existing = repository.get(key);
        if (existing != null) {
            return existing;
        }
        long epochBefore = invalidationEpoch.get();
        V loaded = loader.apply(key);
        if (loaded == null) {
            return null;
        }
        if (invalidationEpoch.get() != epochBefore) {
            return loaded;
        }
        V raced = repository.putIfAbsent(key, loaded);
        return raced != null ? raced : loaded;
    }

    /**
     * Runs a DFU update inline when already at/above target version, when the
     * {@code (fixer, fixType, fromVersion, toVersion)} rule is already warm in DFU's permanent
     * {@code Type.REWRITE_CACHE}, or when called on a non-{@link ForkJoinWorkerThread}. Cold calls
     * from a {@link ForkJoinWorkerThread} are executed on the dedicated non-ForkJoin daemon thread
     * so {@code Type.rewrite}'s {@code CompletableFuture.join()} can never invoke
     * {@code ForkJoinPool.helpAsyncBlocker()}.
     */
    public static <T> T updateDataFixSafely(
            DataFixer fixer,
            DataFixTypes fixType,
            int fromVersion,
            int toVersion,
            Supplier<T> updateCall
    ) {
        if (fixer == null || fixType == null || fromVersion >= toVersion) {
            return updateCall.get();
        }
        return DataFixerCaches.whileInUse(() -> updateOldData(fixer, fixType, fromVersion, toVersion, updateCall));
    }

    private static <T> T updateOldData(
            DataFixer fixer,
            DataFixTypes fixType,
            int fromVersion,
            int toVersion,
            Supplier<T> updateCall
    ) {
        Set<WarmKey> warmed = warmedSetFor(fixer);
        WarmKey key = new WarmKey(fixType, fromVersion, toVersion);
        if (warmed.contains(key)) {
            return updateCall.get();
        }
        if (!(Thread.currentThread() instanceof ForkJoinWorkerThread)) {
            T result = updateCall.get();
            warmed.add(key);
            return result;
        }
        return runOnDfuCompiler(updateCall, warmed, key);
    }

    private static <T> T runOnDfuCompiler(
            Supplier<T> updateCall,
            Set<WarmKey> warmed,
            WarmKey key
    ) {
        AtomicReference<T> resultRef = new AtomicReference<>();
        AtomicReference<Throwable> errorRef = new AtomicReference<>();
        CountDownLatch latch = new CountDownLatch(1);
        DFU_COMPILER.execute(() -> {
            try {
                T result = updateCall.get();
                resultRef.set(result);
                warmed.add(key);
            } catch (Throwable t) {
                errorRef.set(t);
            } finally {
                latch.countDown();
            }
        });
        awaitUninterruptibly(latch);
        Throwable error = errorRef.get();
        if (error != null) {
            if (error instanceof Error err) {
                throw err;
            }
            if (error instanceof RuntimeException runtime) {
                throw runtime;
            }
            throw new RuntimeException(error);
        }
        return resultRef.get();
    }

    private static void awaitUninterruptibly(CountDownLatch latch) {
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
    }

    /** For {@link DataFixerCaches}, when it empties {@code Type.REWRITE_CACHE}: every rule is cold again. */
    public static void forgetWarmedRules() {
        synchronized (WARMED_BY_FIXER) {
            WARMED_BY_FIXER.clear();
            cachedEntry = null;
        }
    }

    private static Set<WarmKey> warmedSetFor(DataFixer fixer) {
        WarmEntry entry = cachedEntry;
        if (entry != null && entry.fixerRef.get() == fixer) {
            return entry.keys;
        }
        synchronized (WARMED_BY_FIXER) {
            Set<WarmKey> keys = WARMED_BY_FIXER.computeIfAbsent(fixer, ignored -> ConcurrentHashMap.newKeySet());
            cachedEntry = new WarmEntry(new WeakReference<>(fixer), keys);
            return keys;
        }
    }

    private record WarmKey(DataFixTypes fixType, int fromVersion, int toVersion) {
    }

    private record WarmEntry(WeakReference<DataFixer> fixerRef, Set<WarmKey> keys) {
    }
}
