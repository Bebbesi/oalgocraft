package com.oalgocraft.mind.core;

import java.util.Objects;
import java.util.concurrent.Callable;
import java.util.concurrent.CancellationException;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionException;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.LongAdder;
import java.util.function.BooleanSupplier;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;

/**
 * Thread-safe, lock-free coalesced dispatcher onto the Minecraft client render thread.
 * <p>
 * Executes immediately inline when already on the target thread (preventing self-deadlocks),
 * coalesces off-thread burst submissions through a lock-free {@link ConcurrentLinkedQueue} with a
 * single-flight drainer (avoiding {@code ConcurrentHashMap} bucket locks, {@code whenComplete}
 * callback allocations, and redundant executor wakeups under burst RPC traffic), tracks pending
 * futures accurately so {@link #shutdown()} cancels waiting callers promptly, and isolates all
 * {@link Minecraft} class references inside a lazy bridge class so loading this class on a
 * dedicated server never triggers client classloading.
 */
public final class MindMainThreadExecutor {
    /** Cap per drain slice so sustained RPC floods never starve rendering or network ticks. */
    private static final int MAX_DRAIN_PER_SLICE = 256;

    private final long defaultTimeoutMs;
    private final Executor customDispatcher;
    private final BooleanSupplier customThreadCheck;
    private final AtomicBoolean shuttingDown = new AtomicBoolean(false);
    private final ConcurrentLinkedQueue<PendingTask<?>> queue = new ConcurrentLinkedQueue<>();
    private final AtomicBoolean drainScheduled = new AtomicBoolean(false);
    private final LongAdder pendingCount = new LongAdder();
    private final Runnable drainRunnable = this::drainOnMainThread;
    private volatile PendingTask<?> activeTask;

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
        long sum = pendingCount.sum();
        return sum <= 0L ? 0 : (sum > Integer.MAX_VALUE ? Integer.MAX_VALUE : (int) sum);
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
        return enqueueOffThread(new PendingTask<>(task, null, pendingCount));
    }

    public <T> CompletableFuture<T> submitSupplier(Supplier<T> supplier) {
        Objects.requireNonNull(supplier, "supplier");
        if (shuttingDown.get()) {
            return CompletableFuture.failedFuture(
                    new RejectedExecutionException("MindMainThreadExecutor is shutting down"));
        }
        if (isOnMainThread()) {
            CompletableFuture<T> immediate = new CompletableFuture<>();
            try {
                immediate.complete(supplier.get());
            } catch (Throwable t) {
                immediate.completeExceptionally(t);
            }
            return immediate;
        }
        return enqueueOffThread(new PendingTask<>(supplier::get, null, pendingCount));
    }

    public CompletableFuture<Void> submit(Runnable runnable) {
        Objects.requireNonNull(runnable, "runnable");
        if (shuttingDown.get()) {
            return CompletableFuture.failedFuture(
                    new RejectedExecutionException("MindMainThreadExecutor is shutting down"));
        }
        if (isOnMainThread()) {
            CompletableFuture<Void> immediate = new CompletableFuture<>();
            try {
                runnable.run();
                immediate.complete(null);
            } catch (Throwable t) {
                immediate.completeExceptionally(t);
            }
            return immediate;
        }
        return enqueueOffThread(new PendingTask<>(null, runnable, pendingCount));
    }

    private <T> CompletableFuture<T> enqueueOffThread(PendingTask<T> node) {
        pendingCount.increment();
        queue.offer(node);

        if (shuttingDown.get()) {
            node.completeExceptionally(
                    new CancellationException("MindMainThreadExecutor is shutting down"));
            drainCancelledOnShutdown();
            return node;
        }

        if (!drainScheduled.get() && drainScheduled.compareAndSet(false, true)) {
            try {
                dispatch(drainRunnable);
            } catch (Throwable t) {
                drainScheduled.set(false);
                failQueuedTasks(t);
                node.completeExceptionally(t);
            }
        }
        return node;
    }

    private void drainOnMainThread() {
        while (true) {
            int processed = 0;
            PendingTask<?> node;
            while (processed < MAX_DRAIN_PER_SLICE && (node = queue.poll()) != null) {
                processed++;
                if (node.isCancelled() || shuttingDown.get()) {
                    node.cancel(false);
                    continue;
                }
                activeTask = node;
                try {
                    node.execute();
                } finally {
                    activeTask = null;
                }
            }

            if (processed >= MAX_DRAIN_PER_SLICE && !queue.isEmpty()) {
                if (shuttingDown.get()) {
                    drainScheduled.set(false);
                    drainCancelledOnShutdown();
                    return;
                }
                // Yield fairly to other main-thread work while keeping the drain token held.
                try {
                    dispatch(drainRunnable);
                } catch (Throwable t) {
                    drainScheduled.set(false);
                    failQueuedTasks(t);
                }
                return;
            }

            // Dekker StoreLoad barrier: clear drain token, then re-check queue for concurrent offers.
            drainScheduled.set(false);
            if (queue.isEmpty()) {
                return;
            }
            if (!drainScheduled.compareAndSet(false, true)) {
                return;
            }
        }
    }

    private void failQueuedTasks(Throwable t) {
        PendingTask<?> node;
        while ((node = queue.poll()) != null) {
            node.completeExceptionally(t);
        }
    }

    private void drainCancelledOnShutdown() {
        PendingTask<?> node;
        while ((node = queue.poll()) != null) {
            node.cancel(false);
        }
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
        if (isOnMainThread()) {
            if (shuttingDown.get()) {
                throw new RejectedExecutionException("MindMainThreadExecutor is shutting down");
            }
            return supplier.get();
        }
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
        if (isOnMainThread()) {
            if (shuttingDown.get()) {
                throw new RejectedExecutionException("MindMainThreadExecutor is shutting down");
            }
            runnable.run();
            return;
        }
        CompletableFuture<Void> future = submit(runnable);
        long effectiveTimeout = timeoutMs > 0L ? timeoutMs : defaultTimeoutMs;
        try {
            future.get(effectiveTimeout, TimeUnit.MILLISECONDS);
        } catch (TimeoutException e) {
            future.cancel(false);
            throw new CompletionException(
                    new TimeoutException("Main-thread task timed out after " + effectiveTimeout + " ms"));
        } catch (ExecutionException e) {
            Throwable cause = e.getCause();
            if (cause instanceof RuntimeException re) {
                throw re;
            }
            if (cause instanceof Error err) {
                throw err;
            }
            throw new CompletionException(cause != null ? cause : e);
        } catch (InterruptedException e) {
            future.cancel(false);
            Thread.currentThread().interrupt();
            throw new CompletionException(e);
        }
    }

    public void execute(Runnable runnable) {
        submit(runnable);
    }

    public void shutdown() {
        if (!shuttingDown.compareAndSet(false, true)) {
            return;
        }
        PendingTask<?> active = activeTask;
        if (active != null) {
            active.cancel(false);
        }
        drainCancelledOnShutdown();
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
     * Combined future + queued task node eliminating separate {@code ConcurrentHashMap.Node},
     * {@code whenComplete} completion chain, and per-task {@code Runnable} wrapper allocations.
     */
    private static final class PendingTask<T> extends CompletableFuture<T> {
        private Callable<T> callable;
        private Runnable runnable;
        private final LongAdder pendingCounter;
        private final AtomicBoolean counted = new AtomicBoolean(true);

        PendingTask(Callable<T> callable, Runnable runnable, LongAdder pendingCounter) {
            this.callable = callable;
            this.runnable = runnable;
            this.pendingCounter = pendingCounter;
        }

        void execute() {
            Callable<T> c = this.callable;
            Runnable r = this.runnable;
            this.callable = null;
            this.runnable = null;
            try {
                if (c != null) {
                    complete(c.call());
                } else if (r != null) {
                    r.run();
                    complete(null);
                } else {
                    complete(null);
                }
            } catch (Throwable t) {
                completeExceptionally(t);
            }
        }

        private void markUntracked() {
            if (counted.compareAndSet(true, false)) {
                pendingCounter.decrement();
            }
            this.callable = null;
            this.runnable = null;
        }

        @Override
        public boolean complete(T value) {
            boolean ok = super.complete(value);
            markUntracked();
            return ok;
        }

        @Override
        public boolean completeExceptionally(Throwable ex) {
            boolean ok = super.completeExceptionally(ex);
            markUntracked();
            return ok;
        }

        @Override
        public boolean cancel(boolean mayInterruptIfRunning) {
            boolean ok = super.cancel(mayInterruptIfRunning);
            markUntracked();
            return ok;
        }

        @Override
        public void obtrudeValue(T value) {
            super.obtrudeValue(value);
            markUntracked();
        }

        @Override
        public void obtrudeException(Throwable ex) {
            super.obtrudeException(ex);
            markUntracked();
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
