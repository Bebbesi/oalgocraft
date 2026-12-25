package com.oalgocraft.mind.core;

import java.util.Objects;
import java.util.Set;
import java.util.concurrent.Callable;
import java.util.concurrent.CancellationException;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionException;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BooleanSupplier;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;

/**
 * Thread-safe dispatcher onto the Minecraft client render thread.
 * <p>
 * Executes immediately inline when already on the target thread (preventing self-deadlocks),
 * tracks pending futures so {@link #shutdown()} cancels waiting callers promptly, and isolates
 * all {@link Minecraft} class references inside a lazy bridge class so loading this class on a
 * dedicated server never triggers client classloading.
 */
public final class MindMainThreadExecutor {
    private final long defaultTimeoutMs;
    private final Executor customDispatcher;
    private final BooleanSupplier customThreadCheck;
    private final AtomicBoolean shuttingDown = new AtomicBoolean(false);
    private final Set<CompletableFuture<?>> pending = ConcurrentHashMap.newKeySet();

    public MindMainThreadExecutor() {
        this(OalgoMindConfig.DEFAULT_MAIN_THREAD_TIMEOUT_MS);
    }

    public MindMainThreadExecutor(long defaultTimeoutMs) {
        this.defaultTimeoutMs = Math.max(100L, defaultTimeoutMs);
        this.customDispatcher = null;
        this.customThreadCheck = null;
    }

    /**
     * Test/custom constructor allowing pure JVM unit tests without a running Minecraft client.
     */
    public MindMainThreadExecutor(Executor dispatcher, BooleanSupplier isOnMainThread, long defaultTimeoutMs) {
        this.customDispatcher = Objects.requireNonNull(dispatcher, "dispatcher");
        this.customThreadCheck = Objects.requireNonNull(isOnMainThread, "isOnMainThread");
        this.defaultTimeoutMs = Math.max(100L, defaultTimeoutMs);
    }

    public long defaultTimeoutMs() {
        return defaultTimeoutMs;
    }

    public boolean isOnMainThread() {
        if (customThreadCheck != null) {
            return customThreadCheck.getAsBoolean();
        }
        try {
            return ClientMinecraftBridge.isSameThread();
        } catch (LinkageError | RuntimeException ignored) {
            return false;
        }
    }

    public boolean isShutdown() {
        return shuttingDown.get();
    }

    public int pendingCount() {
        return pending.size();
    }

    public <T> CompletableFuture<T> submit(Callable<T> task) {
        Objects.requireNonNull(task, "task");
        if (shuttingDown.get()) {
            return CompletableFuture.failedFuture(
                    new RejectedExecutionException("MindMainThreadExecutor is shutting down"));
        }
        if (isOnMainThread()) {
            CompletableFuture<T> immediate = new CompletableFuture<>();
            runTask(task, immediate);
            return immediate;
        }

        CompletableFuture<T> future = new CompletableFuture<>();
        pending.add(future);
        future.whenComplete((ignored, err) -> pending.remove(future));

        if (shuttingDown.get()) {
            future.completeExceptionally(
                    new CancellationException("MindMainThreadExecutor is shutting down"));
            return future;
        }

        try {
            dispatch(() -> {
                if (future.isCancelled() || shuttingDown.get()) {
                    future.cancel(false);
                    return;
                }
                runTask(task, future);
            });
        } catch (Throwable t) {
            future.completeExceptionally(t);
        }
        return future;
    }

    public <T> CompletableFuture<T> submitSupplier(Supplier<T> supplier) {
        Objects.requireNonNull(supplier, "supplier");
        return submit((Callable<T>) supplier::get);
    }

    public CompletableFuture<Void> submit(Runnable runnable) {
        Objects.requireNonNull(runnable, "runnable");
        return submit((Callable<Void>) () -> {
            runnable.run();
            return null;
        });
    }

    public <T> T call(Callable<T> task) throws Exception {
        return call(task, defaultTimeoutMs);
    }

    public <T> T call(Callable<T> task, long timeoutMs) throws Exception {
        Objects.requireNonNull(task, "task");
        if (isOnMainThread()) {
            if (shuttingDown.get()) {
                throw new RejectedExecutionException("MindMainThreadExecutor is shutting down");
            }
            return task.call();
        }
        CompletableFuture<T> future = submit(task);
        long effectiveTimeout = timeoutMs > 0L ? timeoutMs : defaultTimeoutMs;
        try {
            return future.get(effectiveTimeout, TimeUnit.MILLISECONDS);
        } catch (TimeoutException e) {
            future.cancel(false);
            throw new TimeoutException("Main-thread task timed out after " + effectiveTimeout + " ms");
        } catch (ExecutionException e) {
            Throwable cause = e.getCause();
            if (cause instanceof Exception ex) {
                throw ex;
            }
            if (cause instanceof Error err) {
                throw err;
            }
            throw e;
        } catch (InterruptedException e) {
            future.cancel(false);
            Thread.currentThread().interrupt();
            throw e;
        }
    }

    public <T> T callUnchecked(Supplier<T> supplier) {
        return callUnchecked(supplier, defaultTimeoutMs);
    }

    public <T> T callUnchecked(Supplier<T> supplier, long timeoutMs) {
        Objects.requireNonNull(supplier, "supplier");
        try {
            return call(supplier::get, timeoutMs);
        } catch (RuntimeException e) {
            throw e;
        } catch (Exception e) {
            throw new CompletionException(e);
        }
    }

    public void run(Runnable runnable) {
        run(runnable, defaultTimeoutMs);
    }

    public void run(Runnable runnable, long timeoutMs) {
        Objects.requireNonNull(runnable, "runnable");
        callUnchecked(() -> {
            runnable.run();
            return null;
        }, timeoutMs);
    }

    public void execute(Runnable runnable) {
        submit(runnable);
    }

    public void shutdown() {
        if (!shuttingDown.compareAndSet(false, true)) {
            return;
        }
        for (CompletableFuture<?> future : pending) {
            future.cancel(false);
        }
        pending.clear();
    }

    private void dispatch(Runnable task) {
        if (customDispatcher != null) {
            customDispatcher.execute(task);
        } else {
            ClientMinecraftBridge.execute(task);
        }
    }

    private static <T> void runTask(Callable<T> task, CompletableFuture<T> future) {
        try {
            future.complete(task.call());
        } catch (Throwable t) {
            future.completeExceptionally(t);
        }
    }

    /**
     * Lazy nested holder so {@code net.minecraft.client.Minecraft} is only resolved when a
     * client-side call actually executes.
     */
    private static final class ClientMinecraftBridge {
        private ClientMinecraftBridge() {
        }

        static boolean isSameThread() {
            Minecraft mc = Minecraft.getInstance();
            return mc != null && mc.isSameThread();
        }

        static void execute(Runnable task) {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null) {
                throw new IllegalStateException("Minecraft client instance is not available");
            }
            mc.execute(task);
        }
    }
}
