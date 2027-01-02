package com.oalgocraft.core.cache.packindex;

import com.mojang.logging.LogUtils;
import com.oalgocraft.core.resources.ArchivePackIndex;
import java.io.IOException;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.attribute.FileTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import net.neoforged.fml.loading.FMLPaths;
import org.slf4j.Logger;

/**
 * Persistent two-tier (process-lifetime in-memory + disk) cache for archive-backed resource pack
 * directory indexes ({@code pack_index_<fp>.bin} under {@code <gameDir>/.oalgocraft-cache/}).
 *
 * <p>Eliminates walking ~250,000+ ZIP entries across ~180 mod JARs on warm client/server boots AND
 * eliminates all ~181 redundant disk reads + CRC checks on world join, disconnect/reconnect, and
 * resource reloads within the same JVM process.
 *
 * <p>Safety invariants:
 * <ul>
 *   <li>Strict {@code (filename, size, mtime)} verification on every read, with lazy ZIP Central
 *       Directory + EOCD SHA-256 fallback when only {@code mtime} changed on an identical archive.</li>
 *   <li>Atomic temp-file + move writes ({@code ATOMIC_MOVE} with {@code REPLACE_EXISTING} fallback).</li>
 *   <li>Automatic silent fallback + delete on corrupt, truncated, stale, or version-mismatched files.</li>
 *   <li>Async post-boot orphan {@code pack_index_*.bin} pruning (bounded to {@value #DEFAULT_MAX_CACHE_FILES}
 *       files / {@value #DEFAULT_MAX_ORPHAN_AGE_DAYS} days).</li>
 *   <li>Kill-switch via {@code -Doalgocraft.cache.pack_index=false}.</li>
 * </ul>
 */
public final class PackIndexDiskCache {
    public static final String ENABLED_PROPERTY = "oalgocraft.cache.pack_index";
    public static final String CACHE_DIR_PROPERTY = "oalgocraft.cache.dir";
    public static final String CACHE_SUBDIR = ".oalgocraft-cache";
    public static final int DEFAULT_MAX_CACHE_FILES = 450;
    public static final long DEFAULT_MAX_ORPHAN_AGE_DAYS = 14L;

    private static final Logger LOGGER = LogUtils.getLogger();
    private static final long SUMMARY_QUIET_MS = 1_500L;
    private static final int MAX_MEMORY_ENTRIES = 1024;
    private static final long TOUCH_INTERVAL_MS = TimeUnit.DAYS.toMillis(1L);
    private static final long STALE_TMP_AGE_MS = TimeUnit.HOURS.toMillis(1L);
    private static final AtomicLong TEMP_SEQ = new AtomicLong();
    private static final long PROCESS_PID = ProcessHandle.current().pid();
    private static final ThreadLocal<PendingMiss> PENDING_MISS = new ThreadLocal<>();

    private record PendingMiss(PackIndexFingerprint fingerprint, long startNanos) {}

    private static final class MemoryEntry {
        final PackIndexFingerprint fingerprint;
        final PackIndexData data;
        volatile long lastAccessNanos;

        MemoryEntry(PackIndexFingerprint fingerprint, PackIndexData data, long nowNanos) {
            this.fingerprint = fingerprint;
            this.data = data;
            this.lastAccessNanos = nowNanos;
        }
    }

    private static volatile PackIndexDiskCache defaultInstance;

    private final Path cacheDir;
    private final boolean enabled;
    private final boolean emitSummaryLogs;
    private final ConcurrentHashMap<String, MemoryEntry> memoryCache = new ConcurrentHashMap<>(256);

    private final AtomicInteger batchHits = new AtomicInteger();
    private final AtomicInteger batchMemHits = new AtomicInteger();
    private final AtomicInteger batchDiskHits = new AtomicInteger();
    private final AtomicInteger batchMisses = new AtomicInteger();
    private final AtomicLong batchNanos = new AtomicLong();
    private final AtomicBoolean summaryScheduled = new AtomicBoolean();
    private final AtomicBoolean orphanPruneScheduled = new AtomicBoolean();
    private volatile long lastActivityNanos;

    private final AtomicLong totalHits = new AtomicLong();
    private final AtomicLong totalMemoryHits = new AtomicLong();
    private final AtomicLong totalDiskHits = new AtomicLong();
    private final AtomicLong totalEocdHits = new AtomicLong();
    private final AtomicLong totalMisses = new AtomicLong();
    private final AtomicLong totalCorruptDeletes = new AtomicLong();
    private final AtomicLong totalOrphanPrunes = new AtomicLong();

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

    public long totalMemoryHits() {
        return this.totalMemoryHits.get();
    }

    public long totalDiskHits() {
        return this.totalDiskHits.get();
    }

    public long totalEocdHits() {
        return this.totalEocdHits.get();
    }

    public long totalMisses() {
        return this.totalMisses.get();
    }

    public long totalCorruptDeletes() {
        return this.totalCorruptDeletes.get();
    }

    public long totalOrphanPrunes() {
        return this.totalOrphanPrunes.get();
    }

    public int memoryCacheSize() {
        return this.memoryCache.size();
    }

    /** Clears only the in-memory tier (test hook to simulate a fresh JVM cold-memory warm-disk boot). */
    public void clearMemoryCache() {
        this.memoryCache.clear();
    }

    /**
     * Attempts to load a validated {@link PackIndexData} from the process-lifetime in-memory cache
     * first (0 disk reads on reconnect/reload!), then from disk with strict header verification and
     * lazy ZIP EOCD fallback when only {@code mtime} changed on an identical archive.
     *
     * <p>Returns {@code null} on disabled cache, missing file, stale fingerprint, or corrupt file.
     * Corrupt or stale files are silently deleted.
     */
    public PackIndexData get(PackIndexFingerprint fingerprint) {
        if (!this.enabled || fingerprint == null) {
            return null;
        }
        long start = System.nanoTime();
        String key = fingerprint.cacheKeyHex();

        // Tier 1: process-lifetime in-memory cross-reload cache (zero disk I/O).
        MemoryEntry mem = this.memoryCache.get(key);
        if (mem != null) {
            if (fingerprint.matchesHeader(mem.fingerprint)) {
                mem.lastAccessNanos = start;
                recordMemoryHit(System.nanoTime() - start);
                return mem.data;
            }
            if (fingerprint.matchesLiveEocdAgainst(mem.fingerprint)) {
                PackIndexFingerprint refreshed = fingerprint.withEocdSignaturesFrom(mem.fingerprint);
                putMemoryEntry(key, refreshed, mem.data, start);
                writeDiskFileBestEffort(refreshed, mem.data);
                this.totalEocdHits.incrementAndGet();
                recordMemoryHit(System.nanoTime() - start);
                return mem.data;
            }
            this.memoryCache.remove(key, mem);
        }

        // Tier 2: persistent disk cache.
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
            PackIndexCodec.DecodedEntry decoded = PackIndexCodec.decodeWithFallback(bytes, fingerprint, true);
            if (decoded == null) {
                // Valid file, but stale (filename/size/content/prefix changed).
                silentDelete(file);
                return null;
            }
            PackIndexFingerprint effectiveFp = decoded.matchedByEocd()
                    ? fingerprint.withEocdSignaturesFrom(decoded.storedFingerprint())
                    : decoded.storedFingerprint();
            putMemoryEntry(key, effectiveFp, decoded.data(), System.nanoTime());
            if (decoded.matchedByEocd()) {
                this.totalEocdHits.incrementAndGet();
                writeDiskFileBestEffort(effectiveFp, decoded.data());
            } else {
                touchIfAged(file);
            }
            long elapsed = System.nanoTime() - start;
            this.totalHits.incrementAndGet();
            this.totalDiskHits.incrementAndGet();
            this.batchHits.incrementAndGet();
            this.batchDiskHits.incrementAndGet();
            this.batchNanos.addAndGet(elapsed);
            scheduleSummaryLog();
            return decoded.data();
        } catch (PackIndexCodec.CorruptCacheException ignored) {
            silentDelete(file);
            this.totalCorruptDeletes.incrementAndGet();
            return null;
        }
    }

    /**
     * Atomically writes {@code data} for {@code fingerprint} to both memory and disk and records a
     * cache miss. Errors are swallowed silently so disk-cache I/O can never break pack loading.
     */
    public void put(PackIndexFingerprint fingerprint, PackIndexData data, long buildNanos) {
        if (!this.enabled || fingerprint == null || data == null) {
            return;
        }
        long start = System.nanoTime();
        PackIndexFingerprint enriched = fingerprint.withComputedEocdSignatures();
        putMemoryEntry(enriched.cacheKeyHex(), enriched, data, start);
        writeDiskFileBestEffort(enriched, data);

        long totalElapsed = Math.max(0L, buildNanos) + (System.nanoTime() - start);
        this.totalMisses.incrementAndGet();
        this.batchMisses.incrementAndGet();
        this.batchNanos.addAndGet(totalElapsed);
        scheduleSummaryLog();
    }

    private void recordMemoryHit(long elapsedNanos) {
        this.totalHits.incrementAndGet();
        this.totalMemoryHits.incrementAndGet();
        this.batchHits.incrementAndGet();
        this.batchMemHits.incrementAndGet();
        this.batchNanos.addAndGet(elapsedNanos);
        scheduleSummaryLog();
    }

    private void putMemoryEntry(String key, PackIndexFingerprint fp, PackIndexData data, long nowNanos) {
        this.memoryCache.put(key, new MemoryEntry(fp, data, nowNanos));
        if (this.memoryCache.size() > MAX_MEMORY_ENTRIES) {
            evictOldestMemoryEntries();
        }
    }

    private void evictOldestMemoryEntries() {
        int excess = this.memoryCache.size() - (MAX_MEMORY_ENTRIES - 64);
        if (excess <= 0) {
            return;
        }
        List<Map.Entry<String, MemoryEntry>> snapshot = new ArrayList<>(this.memoryCache.entrySet());
        snapshot.sort(Comparator.comparingLong(e -> e.getValue().lastAccessNanos));
        int limit = Math.min(excess, snapshot.size());
        for (int i = 0; i < limit; i++) {
            Map.Entry<String, MemoryEntry> victim = snapshot.get(i);
            this.memoryCache.remove(victim.getKey(), victim.getValue());
        }
    }

    private void writeDiskFileBestEffort(PackIndexFingerprint fingerprint, PackIndexData data) {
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
    }

    /**
     * Prunes orphaned {@code pack_index_*.bin} files older than {@code maxAgeMillis} or exceeding
     * {@code maxFiles}, plus stale {@code pack_index_*.tmp} files older than 1 hour. Active files
     * referenced by the current session's in-memory cache are never deleted.
     *
     * @return number of deleted orphan {@code .bin} files
     */
    public int pruneOrphans(int maxFiles, long maxAgeMillis) {
        if (!this.enabled || this.cacheDir == null || !Files.isDirectory(this.cacheDir)) {
            return 0;
        }
        long nowMs = System.currentTimeMillis();
        Set<String> activeNames = new HashSet<>(this.memoryCache.size() * 2 + 1);
        for (String key : this.memoryCache.keySet()) {
            activeNames.add("pack_index_" + key + ".bin");
        }

        record DiskFile(Path path, String name, long mtimeMs, boolean active) {}
        List<DiskFile> allBins = new ArrayList<>();
        try (DirectoryStream<Path> stream = Files.newDirectoryStream(this.cacheDir, "pack_index_*")) {
            for (Path p : stream) {
                String name = p.getFileName().toString();
                try {
                    if (!Files.isRegularFile(p)) {
                        continue;
                    }
                    long mtimeMs = Files.getLastModifiedTime(p).toMillis();
                    if (name.endsWith(".tmp")) {
                        if (nowMs - mtimeMs > STALE_TMP_AGE_MS) {
                            silentDelete(p);
                        }
                        continue;
                    }
                    if (!name.endsWith(".bin")) {
                        continue;
                    }
                    allBins.add(new DiskFile(p, name, mtimeMs, activeNames.contains(name)));
                } catch (IOException | SecurityException ignored) {
                    // Best-effort scan
                }
            }
        } catch (IOException | SecurityException ignored) {
            return 0;
        }

        int deleted = 0;
        List<DiskFile> keptInactive = new ArrayList<>();
        int remainingTotal = allBins.size();
        for (DiskFile f : allBins) {
            if (!f.active() && maxAgeMillis >= 0L && (nowMs - f.mtimeMs()) > maxAgeMillis) {
                if (deleteReturningResult(f.path())) {
                    deleted++;
                    remainingTotal--;
                }
            } else if (!f.active()) {
                keptInactive.add(f);
            }
        }

        if (maxFiles > 0 && remainingTotal > maxFiles && !keptInactive.isEmpty()) {
            keptInactive.sort(Comparator.comparingLong(DiskFile::mtimeMs));
            int toEvict = remainingTotal - maxFiles;
            for (int i = 0; i < keptInactive.size() && toEvict > 0; i++) {
                if (deleteReturningResult(keptInactive.get(i).path())) {
                    deleted++;
                    toEvict--;
                }
            }
        }

        if (deleted > 0) {
            this.totalOrphanPrunes.addAndGet(deleted);
            if (this.emitSummaryLogs) {
                LOGGER.info("[oalgocraft-cache] PackIndexCache: pruned {} orphan cache files (maxFiles={})",
                        deleted, maxFiles);
            }
        }
        return deleted;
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
        int memHits = this.batchMemHits.getAndSet(0);
        int diskHits = this.batchDiskHits.getAndSet(0);
        int misses = this.batchMisses.getAndSet(0);
        long nanos = this.batchNanos.getAndSet(0L);
        if (hits == 0 && misses == 0) {
            return;
        }
        long ms = TimeUnit.NANOSECONDS.toMillis(nanos);
        LOGGER.info("[oalgocraft-cache] PackIndexCache: hits={} (mem={} disk={}) misses={} in {}ms",
                hits, memHits, diskHits, misses, ms);
        if (this.orphanPruneScheduled.compareAndSet(false, true)) {
            CompletableFuture.runAsync(() ->
                    pruneOrphans(DEFAULT_MAX_CACHE_FILES, TimeUnit.DAYS.toMillis(DEFAULT_MAX_ORPHAN_AGE_DAYS)));
        }
    }

    private static void touchIfAged(Path file) {
        try {
            long now = System.currentTimeMillis();
            long mtime = Files.getLastModifiedTime(file).toMillis();
            if (now - mtime > TOUCH_INTERVAL_MS) {
                Files.setLastModifiedTime(file, FileTime.fromMillis(now));
            }
        } catch (IOException | SecurityException ignored) {
            // Best-effort LRU refresh.
        }
    }

    private static void silentDelete(Path file) {
        try {
            Files.deleteIfExists(file);
        } catch (IOException | SecurityException ignored) {
            // Best-effort cleanup.
        }
    }

    private static boolean deleteReturningResult(Path file) {
        try {
            return Files.deleteIfExists(file);
        } catch (IOException | SecurityException ignored) {
            return false;
        }
    }
}
