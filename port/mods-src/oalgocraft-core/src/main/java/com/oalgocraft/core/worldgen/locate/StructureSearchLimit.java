package com.oalgocraft.core.worldgen.locate;

import com.oalgocraft.core.OalgoCraft;
import java.util.concurrent.TimeUnit;
import java.util.function.LongSupplier;
import java.util.function.Supplier;

/**
 * Ends a search for the nearest structure after {@link #LIMIT_NANOS}, as if there was none.
 *
 * <p>Explorer maps, villager trades, eyes of ender and {@code /locate} look at up to 40,000 places on the server
 * thread. If the structure never generates, for example because a mod replaces it, the search looks at all of them,
 * and the server stands still for more than ten minutes.
 */
public final class StructureSearchLimit {
    static final long DEFAULT_LIMIT_MS = 2_500L;
    static final long LIMIT_NANOS = TimeUnit.MILLISECONDS.toNanos(readLimitMs());
    private static final long SLOW_NANOS = TimeUnit.SECONDS.toNanos(1);

    private static long readLimitMs() {
        String raw = System.getProperty("oalgocraft.structure_search_limit_ms");
        if (raw == null || raw.isBlank()) {
            return DEFAULT_LIMIT_MS;
        }
        try {
            return Math.max(500L, Math.min(30_000L, Long.parseLong(raw.trim())));
        } catch (NumberFormatException ignored) {
            return DEFAULT_LIMIT_MS;
        }
    }

    /** The search that runs on this thread, or null. */
    private static final ThreadLocal<StructureSearchLimit> CURRENT = new ThreadLocal<>();

    private final LongSupplier clock;
    private final long start;
    private boolean ended;

    private StructureSearchLimit(LongSupplier clock) {
        this.clock = clock;
        this.start = clock.getAsLong();
    }

    /** Runs a search with the limit. A search inside another one shares the limit of the outer one. */
    public static <T> T run(Supplier<String> description, Supplier<T> search) {
        return run(description, search, System::nanoTime);
    }

    static <T> T run(Supplier<String> description, Supplier<T> search, LongSupplier clock) {
        if (CURRENT.get() != null) return search.get();
        StructureSearchLimit limit = new StructureSearchLimit(clock);
        CURRENT.set(limit);
        try {
            return search.get();
        } finally {
            CURRENT.remove();
            limit.report(description);
        }
    }

    /** True if the search on this thread has no time left. */
    public static boolean isOver() {
        StructureSearchLimit limit = CURRENT.get();
        if (limit == null) return false;
        if (!limit.ended) limit.ended = limit.elapsed() >= LIMIT_NANOS;
        return limit.ended;
    }

    private long elapsed() {
        return clock.getAsLong() - start;
    }

    private void report(Supplier<String> description) {
        long elapsed = elapsed();
        if (elapsed < SLOW_NANOS) return;
        OalgoCraft.LOG.warn("[oalgocraft] The search for {} took {} ms{}", description.get(),
                TimeUnit.NANOSECONDS.toMillis(elapsed), ended ? " and was ended without a result" : "");
    }
}
