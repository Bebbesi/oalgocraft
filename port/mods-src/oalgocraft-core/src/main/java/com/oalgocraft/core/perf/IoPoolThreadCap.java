package com.oalgocraft.core.perf;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;

/**
 * Bounds {@code net.minecraft.util.Util.makeIoExecutor}'s thread pools ({@code IO-Worker-*} and
 * {@code Download-*}) so bursty pack/resource/region I/O does not spawn hundreds of long-lived
 * idle OS threads via {@code Executors.newCachedThreadPool}.
 *
 * <p>Uses a bounded {@link ThreadPoolExecutor} with {@code allowCoreThreadTimeOut(true)} and a
 * 30-second keep-alive so idle worker stacks are reclaimed promptly while an unbounded
 * {@link LinkedBlockingQueue} prevents {@code RejectedExecutionException}.
 *
 * <p>Property: {@code -Doalgocraft.ioPool.maxThreads}: {@code 0} restores vanilla's unbounded
 * cached pool; any positive integer overrides the cap; unset defaults to
 * {@code clamp(availableProcessors * 2, 16, 64)}.
 */
public final class IoPoolThreadCap {
    public static final String PROP_MAX_THREADS = "oalgocraft.ioPool.maxThreads";
    static final int MIN_THREADS = 16;
    static final int MAX_THREADS = 64;
    static final long KEEP_ALIVE_SECONDS = 30L;

    private IoPoolThreadCap() {}

    public static int resolveMaxThreads() {
        return resolveMaxThreads(
                System.getProperty(PROP_MAX_THREADS),
                Runtime.getRuntime().availableProcessors());
    }

    static int resolveMaxThreads(String rawProp, int availableProcessors) {
        if (rawProp != null && !rawProp.isBlank()) {
            try {
                int parsed = Integer.parseInt(rawProp.trim());
                if (parsed == 0) {
                    return 0;
                }
                if (parsed > 0) {
                    return parsed;
                }
            } catch (NumberFormatException ignored) {
                // Fall through to safe default.
            }
        }
        int cpus = Math.max(1, availableProcessors);
        return Math.clamp(cpus * 2, MIN_THREADS, MAX_THREADS);
    }

    public static ExecutorService createIoExecutor(
            ThreadFactory factory, Supplier<ExecutorService> vanillaFallback) {
        return createIoExecutor(resolveMaxThreads(), factory, vanillaFallback);
    }

    static ExecutorService createIoExecutor(
            int maxThreads, ThreadFactory factory, Supplier<ExecutorService> vanillaFallback) {
        if (maxThreads <= 0) {
            return vanillaFallback.get();
        }
        ThreadPoolExecutor executor = new ThreadPoolExecutor(
                maxThreads,
                maxThreads,
                KEEP_ALIVE_SECONDS,
                TimeUnit.SECONDS,
                new LinkedBlockingQueue<>(),
                factory);
        executor.allowCoreThreadTimeOut(true);
        return executor;
    }
}
