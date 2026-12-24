package com.oalgocraft.client.jei;

import java.util.function.Consumer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Lowers {@code JEI-AsyncStart} worker thread priority to {@link Thread#MIN_PRIORITY}
 * and paces heavy plugin indexing callbacks on low-core PCs (&lt;= 8 logical cores)
 * so world-join chunk meshing and the integrated server thread are never starved.
 */
public final class JeiAsyncPacer {
    private static final Logger LOGGER = LoggerFactory.getLogger(JeiAsyncPacer.class);
    public static final String ASYNC_THREAD_NAME = "JEI-AsyncStart";
    private static final int DEFAULT_PACE_CORES = 8;
    private static final long DEFAULT_PACE_MS = 25L;
    private static final long DEFAULT_SLOW_PLUGIN_MS = 50L;

    private JeiAsyncPacer() {}

    public static boolean isAsyncJeiThread(Thread thread) {
        return thread != null && ASYNC_THREAD_NAME.equals(thread.getName());
    }

    public static void lowerCurrentThreadPriorityIfAsync() {
        Thread cur = Thread.currentThread();
        if (isAsyncJeiThread(cur) && cur.getPriority() != Thread.MIN_PRIORITY) {
            cur.setPriority(Thread.MIN_PRIORITY);
            LOGGER.info("[OalgoCraft] Lowered {} worker thread priority to Thread.MIN_PRIORITY ({})",
                    cur.getName(), Thread.MIN_PRIORITY);
        }
    }

    public static boolean shouldPace(int availableProcessors, int paceCoreThreshold, boolean isAsyncThread) {
        return isAsyncThread && availableProcessors <= paceCoreThreshold && paceCoreThreshold > 0;
    }

    public static int configuredPaceCores() {
        return Integer.getInteger("oalgocraft.jei.paceCores", DEFAULT_PACE_CORES);
    }

    public static long configuredPaceMs() {
        return Math.max(0L, Long.getLong("oalgocraft.jei.paceMs", DEFAULT_PACE_MS));
    }

    public static long configuredSlowPluginMs() {
        return Math.max(0L, Long.getLong("oalgocraft.jei.slowPluginMs", DEFAULT_SLOW_PLUGIN_MS));
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    public static Consumer wrapPluginConsumer(String title, Consumer delegate) {
        if (delegate == null) {
            return null;
        }
        Thread cur = Thread.currentThread();
        if (!shouldPace(Runtime.getRuntime().availableProcessors(), configuredPaceCores(), isAsyncJeiThread(cur))) {
            return delegate;
        }
        final long paceMs = configuredPaceMs();
        final long slowThresholdNs = configuredSlowPluginMs() * 1_000_000L;
        return plugin -> {
            long startNs = System.nanoTime();
            try {
                delegate.accept(plugin);
            } finally {
                if (isAsyncJeiThread(Thread.currentThread())) {
                    long elapsedNs = System.nanoTime() - startNs;
                    if (elapsedNs >= slowThresholdNs) {
                        paceOnce(paceMs);
                    } else {
                        Thread.yield();
                    }
                }
            }
        };
    }

    public static void paceBetweenPhasesIfAsync() {
        Thread cur = Thread.currentThread();
        if (shouldPace(Runtime.getRuntime().availableProcessors(), configuredPaceCores(), isAsyncJeiThread(cur))) {
            paceOnce(configuredPaceMs());
        }
    }

    static void paceOnce(long paceMs) {
        Thread.yield();
        if (paceMs > 0L) {
            try {
                Thread.sleep(paceMs);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
            }
        }
    }
}
