package com.oalgocraft.core.safety;

import java.io.IOException;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.util.concurrent.CancellationException;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionException;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.function.BooleanSupplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Prevents dedicated-server shutdown deadlocks caused by vanilla Minecraft's RCON / {@code GenericThread}
 * lifecycle:
 * <ol>
 *   <li>{@code DedicatedServer#runCommand} calls {@code executeBlocking} ({@code submitAsync(...).join()}),
 *       which ignores thread interruption and blocks forever in {@link Thread.State#WAITING} if an RCON
 *       client sends a command after the server exits its tick loop ({@code handleServerStopping} /
 *       {@code stopServer} / {@code onServerExit}).</li>
 *   <li>{@code RconClient} initializes its socket with {@code setSoTimeout(0)} (infinite read wait) and
 *       closes the socket without first calling {@code shutdownInput()}.</li>
 *   <li>{@code GenericThread#stop} loops indefinitely on {@code while (this.thread.isAlive())} even after
 *       reaching {@code MAX_STOP_WAIT} (5 seconds), spinning forever logging {@code Waited N seconds
 *       attempting force stop!} while holding up {@code DedicatedServer#onServerExit}, and starts
 *       non-daemon threads that can keep the JVM alive past server exit.</li>
 * </ol>
 *
 * <p>Kill-switch: {@code -Doalgocraft.rcon.shutdownGuard=false}.
 */
public final class RconShutdownGuard {
    public static final int DEFAULT_SOCKET_SO_TIMEOUT_MS = 500;
    public static final long DEFAULT_MAX_STOP_WAIT_MS = 5_000L;
    public static final long DEFAULT_STOP_GRACE_JOIN_MS = 50L;
    public static final long DEFAULT_STOP_POLL_SLICE_MS = 200L;
    public static final long DEFAULT_COMMAND_POLL_MS = 200L;
    public static final long DEFAULT_STOPPING_GRACE_MS = 750L;
    public static final String SHUTTING_DOWN_RESPONSE = "Server is stopping.";

    private static final int MAX_REPORTED_STACK_FRAMES = 10;
    private static final Logger LOGGER = LoggerFactory.getLogger(RconShutdownGuard.class);
    private static final boolean ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.rcon.shutdownGuard", "true"));

    @FunctionalInterface
    public interface IoIntSupplier {
        int read() throws IOException;
    }

    private RconShutdownGuard() {}

    public static boolean isEnabled() {
        return ENABLED;
    }

    /**
     * Replaces an unbounded socket read timeout ({@code <= 0}) with {@link #DEFAULT_SOCKET_SO_TIMEOUT_MS}
     * when the guard is enabled so {@code RconClient#run} wakes up promptly on shutdown even if socket
     * closure races with an OS read call.
     */
    public static int effectiveSocketTimeoutMs(int requestedTimeoutMs) {
        if (!ENABLED) {
            return requestedTimeoutMs;
        }
        return requestedTimeoutMs > 0 ? requestedTimeoutMs : DEFAULT_SOCKET_SO_TIMEOUT_MS;
    }

    /**
     * Returns {@code true} when an off-thread RCON command should be rejected immediately because the
     * server is already stopping or stopped and will no longer drain main-thread tasks.
     */
    public static boolean shouldRejectCommand(boolean isRunning, boolean isStopped) {
        return !isRunning || isStopped;
    }

    public static boolean isThreadAlive(Thread thread) {
        return thread != null && thread.isAlive();
    }

    public static void logRejectedDuringShutdown() {
        LOGGER.info("[oalgocraft] Rejected RCON command because server is shutting down");
    }

    /**
     * Marks a {@code GenericThread} worker as daemon prior to {@link Thread#start()} so a wedged
     * auxiliary RCON/Query thread can never keep the JVM alive after {@code Server thread} exits.
     */
    public static void markDaemonBeforeStart(Thread thread) {
        if (thread != null && !thread.isDaemon() && !thread.isAlive()) {
            try {
                thread.setDaemon(true);
            } catch (IllegalThreadStateException | SecurityException ignored) {
                // Already started or restricted by security manager; leave unchanged.
            }
        }
    }

    /**
     * Half-closes the input side of an RCON client socket before closing the socket itself so any
     * blocked {@code InputStream#read} wakes up cleanly on Windows and POSIX stacks.
     */
    public static void shutdownSocketInput(Socket socket) {
        if (socket == null || socket.isClosed()) {
            return;
        }
        try {
            if (!socket.isInputShutdown()) {
                socket.shutdownInput();
            }
        } catch (IOException | UnsupportedOperationException | SecurityException ignored) {
            // Socket may already be disconnected, closed, or a non-shutdown-capable mock.
        }
    }

    /**
     * Reads from an RCON client input stream while transparently retrying {@link SocketTimeoutException}
     * as long as the client remains running and un-interrupted. Persistent idle RCON connections stay
     * open indefinitely while shutdown stops the loop within at most one {@code SO_TIMEOUT} window.
     */
    public static int readWhileRunning(BooleanSupplier isRunning, IoIntSupplier readCall) throws IOException {
        while (isRunning.getAsBoolean() && !Thread.currentThread().isInterrupted()) {
            try {
                return readCall.read();
            } catch (SocketTimeoutException ignored) {
                // Periodic wakeup to observe running=false or interruption without dropping idle clients.
            }
        }
        return -1;
    }

    /**
     * Interruptible, shutdown-aware replacement for {@code BlockableEventLoop#executeBlocking} when
     * invoked by RCON off the server thread.
     *
     * <p>Normal and slow commands while the server is running wait until completion. If the server
     * stops draining tasks (exits the tick loop / sets {@code stopped=true} / server thread dies) or
     * the calling RCON thread is interrupted during shutdown, the future is cancelled and this method
     * returns {@code false} instead of deadlocking forever.
     */
    public static boolean awaitServerCommand(
            CompletableFuture<Void> future,
            BooleanSupplier isRunning,
            BooleanSupplier isStopped,
            BooleanSupplier isServerThreadAlive
    ) {
        return awaitServerCommand(
                future,
                isRunning,
                isStopped,
                isServerThreadAlive,
                DEFAULT_COMMAND_POLL_MS,
                DEFAULT_STOPPING_GRACE_MS
        );
    }

    static boolean awaitServerCommand(
            CompletableFuture<Void> future,
            BooleanSupplier isRunning,
            BooleanSupplier isStopped,
            BooleanSupplier isServerThreadAlive,
            long pollIntervalMs,
            long stoppingGraceMs
    ) {
        if (future == null) {
            return true;
        }
        long safePollMs = Math.max(1L, pollIntervalMs);
        long safeGraceNanos = TimeUnit.MILLISECONDS.toNanos(Math.max(0L, stoppingGraceMs));
        long stoppingSinceNanos = 0L;

        while (true) {
            try {
                future.get(safePollMs, TimeUnit.MILLISECONDS);
                return true;
            } catch (TimeoutException ignored) {
                if (future.isDone()) {
                    return awaitDoneQuietly(future);
                }
                if (isStopped.getAsBoolean() || !isServerThreadAlive.getAsBoolean()) {
                    future.cancel(false);
                    LOGGER.warn("[oalgocraft] Aborted pending RCON command because server has stopped");
                    return false;
                }
                if (!isRunning.getAsBoolean()) {
                    long now = System.nanoTime();
                    if (stoppingSinceNanos == 0L) {
                        stoppingSinceNanos = now;
                    } else if (now - stoppingSinceNanos >= safeGraceNanos) {
                        future.cancel(false);
                        LOGGER.warn("[oalgocraft] Aborted pending RCON command during server shutdown");
                        return false;
                    }
                } else {
                    stoppingSinceNanos = 0L;
                }
            } catch (InterruptedException e) {
                future.cancel(false);
                Thread.currentThread().interrupt();
                return false;
            } catch (CancellationException e) {
                return false;
            } catch (ExecutionException e) {
                Throwable cause = e.getCause();
                if (cause instanceof Error err) {
                    throw err;
                }
                throw new CompletionException(cause != null ? cause : e);
            }
        }
    }

    private static boolean awaitDoneQuietly(CompletableFuture<Void> future) {
        try {
            future.join();
            return true;
        } catch (CancellationException e) {
            return false;
        }
    }

    /**
     * Bounded replacement for {@code GenericThread#stop()}'s unbounded {@code while (thread.isAlive())}
     * join loop. Interrupts the worker promptly, caps total wall-clock wait at
     * {@link #DEFAULT_MAX_STOP_WAIT_MS}, and logs the worker's actual stack trace once if it still
     * refuses to exit so server shutdown can never hang indefinitely.
     *
     * @return {@code true} if the target thread terminated within the budget; {@code false} if it was
     *         still alive (or self-stop was requested) and shutdown proceeded without waiting further.
     */
    public static boolean stopThreadBounded(String threadName, Thread target) {
        return stopThreadBounded(
                threadName,
                target,
                DEFAULT_MAX_STOP_WAIT_MS,
                DEFAULT_STOP_GRACE_JOIN_MS,
                DEFAULT_STOP_POLL_SLICE_MS
        );
    }

    static boolean stopThreadBounded(
            String threadName,
            Thread target,
            long maxWaitMs,
            long graceJoinMs,
            long pollSliceMs
    ) {
        String safeName = threadName != null ? threadName : "GenericThread";
        if (target == null || !target.isAlive()) {
            return true;
        }
        if (Thread.currentThread() == target) {
            LOGGER.warn("[oalgocraft] Thread {} invoked stop() on itself; skipping self-join", safeName);
            return false;
        }

        long safeMaxWaitMs = Math.max(1L, maxWaitMs);
        long safeGraceMs = Math.min(Math.max(0L, graceJoinMs), safeMaxWaitMs);
        long safeSliceMs = Math.max(1L, pollSliceMs);
        long startNanos = System.nanoTime();
        long deadlineNanos = startNanos + TimeUnit.MILLISECONDS.toNanos(safeMaxWaitMs);
        boolean callerInterrupted = false;

        try {
            if (safeGraceMs > 0L) {
                try {
                    target.join(safeGraceMs);
                } catch (InterruptedException e) {
                    callerInterrupted = true;
                }
                if (!target.isAlive()) {
                    return true;
                }
            }

            target.interrupt();
            long lastInterruptNanos = System.nanoTime();

            while (target.isAlive()) {
                long remainingNanos = deadlineNanos - System.nanoTime();
                if (remainingNanos <= 0L) {
                    break;
                }
                long remainingMs = Math.max(1L, TimeUnit.NANOSECONDS.toMillis(remainingNanos));
                long joinMs = Math.min(safeSliceMs, remainingMs);
                try {
                    target.join(joinMs);
                } catch (InterruptedException e) {
                    callerInterrupted = true;
                }
                if (!target.isAlive()) {
                    return true;
                }
                long now = System.nanoTime();
                if (now - lastInterruptNanos >= TimeUnit.SECONDS.toNanos(1L)) {
                    target.interrupt();
                    lastInterruptNanos = now;
                }
            }

            if (!target.isAlive()) {
                return true;
            }

            long waitedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startNanos);
            LOGGER.warn(
                    "[oalgocraft] Thread {} ({}, state={}) did not exit after {}ms; abandoning join to prevent shutdown deadlock (daemon={}, stack=[{}])",
                    safeName,
                    target.getName(),
                    target.getState(),
                    waitedMs,
                    target.isDaemon(),
                    formatTopStack(target.getStackTrace())
            );
            return false;
        } finally {
            if (callerInterrupted) {
                Thread.currentThread().interrupt();
            }
        }
    }

    static String formatTopStack(StackTraceElement[] stack) {
        if (stack == null || stack.length == 0) {
            return "empty";
        }
        int limit = Math.min(stack.length, MAX_REPORTED_STACK_FRAMES);
        StringBuilder sb = new StringBuilder(limit * 48);
        for (int i = 0; i < limit; i++) {
            if (i > 0) {
                sb.append(" <- ");
            }
            sb.append(stack[i]);
        }
        if (stack.length > limit) {
            sb.append(" (+").append(stack.length - limit).append(" more)");
        }
        return sb.toString();
    }
}
