package com.oalgocraft.core.safety;

import com.oalgocraft.core.OalgoCraft;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Defense-in-depth guard for leaked NeoForge 26.4 root {@code Transaction}s.
 *
 * <p>If a third-party mod calls {@code Transaction.open(null)} / {@code Transaction.openRoot()}
 * and forgets to close it (missing try-with-resources or early return), the thread's
 * {@code TransactionManager} stays stuck at {@code currentDepth >= 0} and the next unrelated mod
 * calling {@code Transaction.openRoot()} on the Server thread hard-crashes the server with
 * {@code IllegalStateException: A root transaction of ... is already active on this thread}.
 *
 * <p>When enabled (default {@code true}; disable with {@code -Doalgocraft.tx.leakGuard=false}),
 * {@link com.oalgocraft.core.mixin.TransactionManagerLeakGuardMixin} auto-aborts any leaked
 * transaction frames before opening the new root transaction and logs a rate-limited diagnostic
 * naming both the leaking class and the caller.
 */
public final class TransactionLeakGuard {
    public static final String PROP_ENABLED = "oalgocraft.tx.leakGuard";
    private static final int MAX_LOGGED_PER_PAIR = 5;
    private static final int MAX_LOGGED_PAIRS = 256;
    private static final ConcurrentHashMap<String, AtomicInteger> LOG_COUNTS = new ConcurrentHashMap<>();
    private static final AtomicInteger TOTAL_RECOVERED = new AtomicInteger();

    private TransactionLeakGuard() {}

    public static boolean isEnabled() {
        String val = System.getProperty(PROP_ENABLED);
        return val == null || !"false".equalsIgnoreCase(val.trim());
    }

    public static int totalRecovered() {
        return TOTAL_RECOVERED.get();
    }

    public static void recordRecovery(String leakedOwner, int leakedDepth, Class<?> newCaller, Thread thread) {
        TOTAL_RECOVERED.incrementAndGet();
        String callerName = newCaller != null ? newCaller.getName() : "unknown";
        String key = leakedOwner + "->" + callerName;
        AtomicInteger counter = LOG_COUNTS.get(key);
        if (counter == null) {
            if (LOG_COUNTS.size() >= MAX_LOGGED_PAIRS) {
                return;
            }
            counter = LOG_COUNTS.computeIfAbsent(key, k -> new AtomicInteger());
        }
        int count = counter.incrementAndGet();
        if (count <= MAX_LOGGED_PER_PAIR || (count % 100) == 0) {
            OalgoCraft.LOG.error(
                    "[oalgocraft] Auto-aborted leaked NeoForge root Transaction from {} (depth={}, occurrence={}) on thread {} before {} opened a new root transaction",
                    leakedOwner, leakedDepth, count, thread != null ? thread.getName() : "unknown", callerName
            );
        }
    }
}
