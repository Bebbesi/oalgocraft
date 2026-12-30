package com.oalgocraft.core.perf;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.resources.StructureTemplateLoading;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.locks.ReentrantReadWriteLock;
import java.util.function.Supplier;

/**
 * Gives the memory of the data fixer back once nothing has been converted for a while.
 *
 * <p>DFU remembers every compiled rule in static maps that it never empties. They hold the types and
 * rules of the fixer, so after the first old structure template {@link LazyDataFixer} could drop its
 * reference without freeing anything. The maps only save time: a missing entry is computed again.
 */
public final class DataFixerCaches {
    static final long DEFAULT_IDLE_SECONDS = 60L;
    static final long IDLE_NANOS = TimeUnit.SECONDS.toNanos(readIdleSeconds());

    /** Held for reading while converting. The release only tries to write: conversions never queue behind it. */
    private static final ReentrantReadWriteLock IN_USE = new ReentrantReadWriteLock();
    private static final AtomicBoolean CHECK_SCHEDULED = new AtomicBoolean();
    private static final List<Map<?, ?>> CACHES = findCaches();
    private static volatile long lastUse;

    private DataFixerCaches() {}

    @FunctionalInterface
    public interface CheckedSupplier<T, E extends Throwable> {
        T get() throws E;
    }

    static long readIdleSeconds() {
        String raw = System.getProperty("oalgocraft.dfu.idleSeconds");
        if (raw == null || raw.isBlank()) {
            return DEFAULT_IDLE_SECONDS;
        }
        try {
            return Math.clamp(Long.parseLong(raw.trim()), 5L, 3600L);
        } catch (NumberFormatException ignored) {
            return DEFAULT_IDLE_SECONDS;
        }
    }

    /** Runs a conversion; the caches stay until it is over. Can be nested. */
    public static <T> T whileInUse(Supplier<T> conversion) {
        IN_USE.readLock().lock();
        try {
            return conversion.get();
        } finally {
            lastUse = System.nanoTime();
            IN_USE.readLock().unlock();
            if (CHECK_SCHEDULED.compareAndSet(false, true)) {
                checkAfter(IDLE_NANOS);
            }
        }
    }

    /** Checked-exception variant for {@link net.minecraft.util.filefix.FileFixerUpper} calls. */
    public static <T, E extends Throwable> T whileInUseChecked(CheckedSupplier<T, E> conversion) throws E {
        IN_USE.readLock().lock();
        try {
            return conversion.get();
        } finally {
            lastUse = System.nanoTime();
            IN_USE.readLock().unlock();
            if (CHECK_SCHEDULED.compareAndSet(false, true)) {
                checkAfter(IDLE_NANOS);
            }
        }
    }

    private static void checkAfter(long nanos) {
        CompletableFuture.delayedExecutor(nanos, TimeUnit.NANOSECONDS).execute(() -> {
            long left = remainingIdleNanos(System.nanoTime());
            if (left > 0) {
                checkAfter(left);
                return;
            }
            CHECK_SCHEDULED.set(false);
            long retryDelay = releaseIfIdle();
            if (retryDelay > 0 && CHECK_SCHEDULED.compareAndSet(false, true)) {
                checkAfter(retryDelay);
            }
        });
    }

    static long remainingIdleNanos(long nowNanos) {
        return IDLE_NANOS - (nowNanos - lastUse);
    }

    /**
     * Releases caches only if no conversion is running and at least {@link #IDLE_NANOS} have
     * elapsed since {@link #lastUse}, re-checked while holding the write lock so a delayed timer
     * never evicts freshly used caches.
     *
     * @return {@code 0} if released, or a positive delay in nanoseconds to check again
     */
    static long releaseIfIdle() {
        if (!IN_USE.writeLock().tryLock()) {
            return IDLE_NANOS;
        }
        try {
            long left = remainingIdleNanos(System.nanoTime());
            if (left > 0) {
                return left;
            }
            releaseLocked();
            return 0L;
        } finally {
            IN_USE.writeLock().unlock();
        }
    }

    /** Frees the fixer and what DFU remembers of it, unless a conversion is running. */
    static boolean release() {
        if (!IN_USE.writeLock().tryLock()) {
            return false;
        }
        try {
            releaseLocked();
            return true;
        } finally {
            IN_USE.writeLock().unlock();
        }
    }

    private static void releaseLocked() {
        LazyDataFixer.clearSoftCache();
        CACHES.forEach(Map::clear);
        // The next conversion compiles its rules again, so it must take the safe path for cold rules again.
        StructureTemplateLoading.forgetWarmedRules();
    }

    static int cachedEntries() {
        return CACHES.stream().mapToInt(Map::size).sum();
    }

    private static List<Map<?, ?>> findCaches() {
        List<Map<?, ?>> caches = new ArrayList<>();
        if (!OalgoPerfFlags.LAZY_DFU) {
            return caches;
        }
        addCache(caches, "com.mojang.datafixers.types.Type", "REWRITE_CACHE");
        addCache(caches, "com.mojang.datafixers.functions.Fold", "HMAP_CACHE");
        addCache(caches, "com.mojang.datafixers.functions.Fold", "HMAP_APPLY_CACHE");
        addCache(caches, "com.mojang.datafixers.DSL$Instances", "TAGGED_CHOICE_TYPE_CACHE");
        return caches;
    }

    private static void addCache(List<Map<?, ?>> caches, String owner, String name) {
        try {
            Field field = Class.forName(owner).getDeclaredField(name);
            field.setAccessible(true);
            caches.add((Map<?, ?>) field.get(null));
        } catch (ReflectiveOperationException | RuntimeException e) {
            OalgoCraft.LOG.warn("[oalgocraft-perf] Data fixer cache {}.{} cannot be freed", owner, name, e);
        }
    }
}
