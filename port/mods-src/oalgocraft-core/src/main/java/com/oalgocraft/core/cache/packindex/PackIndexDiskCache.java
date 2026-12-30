package com.oalgocraft.core.cache.packindex;

import com.mojang.logging.LogUtils;
import com.oalgocraft.core.resources.ArchivePackIndex;
import java.io.IOException;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import net.neoforged.fml.loading.FMLPaths;
import org.slf4j.Logger;

/**
 * Persistent disk cache for archive-backed resource pack directory indexes
 * ({@code pack_index_<fp>.bin} under {@code <gameDir>/.oalgocraft-cache/}).
 *
 * <p>Eliminates walking ~250,000+ ZIP entries across ~130 mod JARs on warm client/server boots.
 *
 * <p>Safety invariants:
 * <ul>
 *   <li>Strict {@code (filename, size, mtime)} fingerprint verification on every read.</li>
 *   <li>Atomic temp-file + move writes ({@code ATOMIC_MOVE} with {@code REPLACE_EXISTING} fallback).</li>
 *   <li>Automatic silent fallback + delete on corrupt, truncated, stale, or version-mismatched files.</li>
 *   <li>Kill-switch via {@code -Doalgocraft.cache.pack_index=false}.</li>
 * </ul>
 */
public final class PackIndexDiskCache {
    public static final String ENABLED_PROPERTY = "oalgocraft.cache.pack_index";
    public static final String CACHE_DIR_PROPERTY = "oalgocraft.cache.dir";
    public static final String CACHE_SUBDIR = ".oalgocraft-cache";

    private static final Logger LOGGER = LogUtils.getLogger();
    private static final long SUMMARY_QUIET_MS = 1_500L;
    private static final AtomicLong TEMP_SEQ = new AtomicLong();
    private static final long PROCESS_PID = ProcessHandle.current().pid();
    private static final ThreadLocal<PendingMiss> PENDING_MISS = new ThreadLocal<>();

    private record PendingMiss(PackIndexFingerprint fingerprint, long startNanos) {}

    private static volatile PackIndexDiskCache defaultInstance;

    private final Path cacheDir;
    private final boolean enabled;
    private final boolean emitSummaryLogs;

    private final AtomicInteger batchHits = new AtomicInteger();
    private final AtomicInteger batchMisses = new AtomicInteger();
    private final AtomicLong batchNanos = new AtomicLong();
    private final AtomicBoolean summaryScheduled = new AtomicBoolean();
    private volatile long lastActivityNanos;

    private final AtomicLong totalHits = new AtomicLong();
    private final AtomicLong totalMisses = new AtomicLong();
    private final AtomicLong totalCorruptDeletes = new AtomicLong();

    public PackIndexDiskCache(Path cacheDir, boolean enabled, boolean emitSummaryLogs) {
        this.cacheDir = cacheDir;
        this.enabled = enabled;
        this.emitSummaryLogs = emitSummaryLogs;
    }

    public static PackIndexDiskCache defaultInstance() {
        PackIndexDiskCache inst = defaultInstance;
        if (inst != null) {
            return inst;
        }
        synchronized (PackIndexDiskCache.class) {
            inst = defaultInstance;
            if (inst == null) {
                inst = new PackIndexDiskCache(resolveDefaultCacheDir(), isEnabledBySystemProperty(), true);
                defaultInstance = inst;
            }
            return inst;
        }
    }

    /**
     * Replaces the default singleton (package-private test hook).
     */
    static void setDefaultInstanceForTests(PackIndexDiskCache instance) {
        defaultInstance = instance;
    }

    public static boolean isEnabledBySystemProperty() {
        String raw = System.getProperty(ENABLED_PROPERTY);
        if (raw == null || raw.isBlank()) {
            return true;
        }
        String norm = raw.trim().toLowerCase(Locale.ROOT);
        return !("false".equals(norm) || "0".equals(norm) || "off".equals(norm));
    }

    public static Path resolveDefaultCacheDir() {
        String override = System.getProperty(CACHE_DIR_PROPERTY);
        if (override != null && !override.isBlank()) {
            return Path.of(override.trim());
        }
        try {
            Path gameDir = FMLPaths.GAMEDIR.get();
            if (gameDir != null) {
                return gameDir.resolve(CACHE_SUBDIR);
            }
        } catch (Throwable ignored) {
            // FMLPaths may not be initialized in standalone unit tests.
        }
        return Path.of(System.getProperty("user.dir", ".")).resolve(CACHE_SUBDIR);
    }

    public boolean isEnabled() {
        return this.enabled;
    }

    public Path cacheDir() {
        return this.cacheDir;
    }

    public Path cacheFileFor(PackIndexFingerprint fingerprint) {
        return this.cacheDir.resolve(fingerprint.cacheFileName());
    }

    public long totalHits() {
        return this.totalHits.get();
    }

    public long totalMisses() {
        return this.totalMisses.get();
    }

    public long totalCorruptDeletes() {
        return this.totalCorruptDeletes.get();
    }

    /**
     * Attempts to load a validated {@link PackIndexData} from disk.
     *
     * <p>Returns {@code null} on disabled cache, missing file, stale fingerprint, or corrupt file.
     * Corrupt or stale files are silently deleted.
     */
    public PackIndexData get(PackIndexFingerprint fingerprint) {
        if (!this.enabled || fingerprint == null) {
            return null;
        }
        long start = System.nanoTime();
        Path file = cacheFileFor(fingerprint);
        byte[] bytes;
        try {
            bytes = Files.readAllBytes(file);
        } catch (NoSuchFileException ignored) {
            return null;
        } catch (IOException | SecurityException ignored) {
            silentDelete(file);
            this.totalCorruptDeletes.incrementAndGet();
            return null;
        }

        try {
            PackIndexData decoded = PackIndexCodec.decode(bytes, fingerprint);
            if (decoded == null) {
                // Valid file, but stale (filename/size/mtime/prefix changed).
                silentDelete(file);
                return null;
            }
            long elapsed = System.nanoTime() - start;
            this.totalHits.incrementAndGet();
            this.batchHits.incrementAndGet();
            this.batchNanos.addAndGet(elapsed);
            scheduleSummaryLog();
            return decoded;
        } catch (PackIndexCodec.CorruptCacheException ignored) {
            silentDelete(file);
            this.totalCorruptDeletes.incrementAndGet();
            return null;
        }
    }

    /**
     * Atomically writes {@code data} for {@code fingerprint} to disk and records a cache miss.
     * Errors are swallowed silently so disk-cache I/O can never break pack loading.
     */
    public void put(PackIndexFingerprint fingerprint, PackIndexData data, long buildNanos) {
        if (!this.enabled || fingerprint == null || data == null) {
            return;
        }
        long start = System.nanoTime();
        Path target = cacheFileFor(fingerprint);
        Path tmp = null;
        try {
            byte[] encoded = PackIndexCodec.encode(fingerprint, data);
            Files.createDirectories(this.cacheDir);
            String tmpName = fingerprint.cacheFileName()
                    + "." + PROCESS_PID
                    + "." + Thread.currentThread().threadId()
                    + "." + TEMP_SEQ.incrementAndGet()
                    + ".tmp";
            tmp = this.cacheDir.resolve(tmpName);
            Files.write(tmp, encoded);
            try {
                Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException ignored) {
                Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING);
            }
            tmp = null;
        } catch (IOException | SecurityException ignored) {
            // Best-effort disk cache: never fail resource loading on I/O errors.
        } finally {
            if (tmp != null) {
                silentDelete(tmp);
            }
        }

        long totalElapsed = Math.max(0L, buildNanos) + (System.nanoTime() - start);
        this.totalMisses.incrementAndGet();
        this.batchMisses.incrementAndGet();
        this.batchNanos.addAndGet(totalElapsed);
        scheduleSummaryLog();
    }

    /**
     * Extracts {@link PackIndexData} from an existing {@link ArchivePackIndex} using only its
     * public API.
     */
    public static PackIndexData extractData(ArchivePackIndex index) {
        if (index == null) {
            return null;
        }
        Set<String> namespaces = index.namespaces();
        if (namespaces == null || namespaces.isEmpty()) {
            return PackIndexData.EMPTY;
        }
        Map<String, String[]> entriesByNs = HashMap.newHashMap(namespaces.size());
        for (String ns : namespaces) {
            String[] entries = index.entriesForNamespace(ns);
            if (entries != null && entries.length > 0) {
                entriesByNs.put(ns, entries);
            }
        }
        return new PackIndexData(namespaces, entriesByNs);
    }

    /**
     * Mixin hook helper: looks up {@code fp} in the default cache; on miss, records a pending
     * build on the current thread so {@link #finishBuild(ArchivePackIndex)} persists it.
     */
    public static PackIndexData beginLookup(PackIndexFingerprint fp) {
        PENDING_MISS.remove();
        PackIndexDiskCache cache = defaultInstance();
        if (!cache.isEnabled() || fp == null) {
            return null;
        }
        PackIndexData cached = cache.get(fp);
        if (cached != null) {
            return cached;
        }
        PENDING_MISS.set(new PendingMiss(fp, System.nanoTime()));
        return null;
    }

    /**
     * Mixin hook helper: persists a freshly scanned {@link ArchivePackIndex} if a miss was
     * recorded by {@link #beginLookup(PackIndexFingerprint)} on the current thread.
     */
    public static void finishBuild(ArchivePackIndex built) {
        PendingMiss pending = PENDING_MISS.get();
        if (pending == null) {
            return;
        }
        PENDING_MISS.remove();
        if (built != null) {
            long buildNanos = System.nanoTime() - pending.startNanos();
            defaultInstance().put(pending.fingerprint(), extractData(built), buildNanos);
        }
    }

    private void scheduleSummaryLog() {
        if (!this.emitSummaryLogs) {
            return;
        }
        this.lastActivityNanos = System.nanoTime();
        if (this.summaryScheduled.compareAndSet(false, true)) {
            scheduleFlushAfter(TimeUnit.MILLISECONDS.toNanos(SUMMARY_QUIET_MS));
        }
    }

    private void scheduleFlushAfter(long delayNanos) {
        Executor delayed = CompletableFuture.delayedExecutor(Math.max(1L, delayNanos), TimeUnit.NANOSECONDS);
        delayed.execute(this::flushSummaryIfQuiet);
    }

    private void flushSummaryIfQuiet() {
        long quietNanos = TimeUnit.MILLISECONDS.toNanos(SUMMARY_QUIET_MS);
        long remaining = quietNanos - (System.nanoTime() - this.lastActivityNanos);
        if (remaining > 0L) {
            scheduleFlushAfter(remaining);
            return;
        }
        this.summaryScheduled.set(false);
        // Re-check once after releasing the latch so a concurrent activity update is never dropped.
        if ((System.nanoTime() - this.lastActivityNanos) < quietNanos
                && this.summaryScheduled.compareAndSet(false, true)) {
            scheduleFlushAfter(quietNanos - (System.nanoTime() - this.lastActivityNanos));
            return;
        }
        int hits = this.batchHits.getAndSet(0);
        int misses = this.batchMisses.getAndSet(0);
        long nanos = this.batchNanos.getAndSet(0L);
        if (hits == 0 && misses == 0) {
            return;
        }
        long ms = TimeUnit.NANOSECONDS.toMillis(nanos);
        LOGGER.info("[oalgocraft-cache] PackIndexCache: hits={} misses={} in {}ms", hits, misses, ms);
    }

    private static void silentDelete(Path file) {
        try {
            Files.deleteIfExists(file);
        } catch (IOException | SecurityException ignored) {
            // Best-effort cleanup.
        }
    }
}
