package com.oalgocraft.core.cache.model;

import java.io.IOException;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.tags.TagEntry;
import net.minecraft.tags.TagLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Persistent fingerprint-validated binary disk cache for server-data {@link TagLoader#load(ResourceManager)}.
 *
 * <p>Eliminates thousands of ZIP opens + Gson parses + DFU {@code TagFile.CODEC} decodes on warm
 * server boots and world loads while preserving exact {@link TagLoader.EntryWithSource} semantics
 * (including NeoForge's {@code remove} flag, {@code isTag}, {@code isRequired}, and pack source order).
 *
 * <p>{@link PackType#CLIENT_RESOURCES} {@code TagLoader} calls (such as Veil's empty client flare/quasar
 * tag directories) and non-{@code tags/} directories are intentionally bypassed so client boots never
 * spend 1–4 seconds computing server-data pack fingerprints for empty client directories.
 */
public final class TagModelCache {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-cache");
    private static final long SUMMARY_QUIET_MS = 1_500L;

    private static final AtomicInteger BATCH_HITS = new AtomicInteger();
    private static final AtomicInteger BATCH_MISSES = new AtomicInteger();
    private static final AtomicLong BATCH_HIT_NANOS = new AtomicLong();
    private static final AtomicBoolean SUMMARY_SCHEDULED = new AtomicBoolean();
    private static volatile long lastActivityNanos;

    private static final AtomicLong TOTAL_HITS = new AtomicLong();
    private static final AtomicLong TOTAL_MISSES = new AtomicLong();
    private static volatile Path cacheDirOverrideForTests;

    private TagModelCache() {
    }

    /**
     * Returns {@code true} only for server-data {@code tags/...} directories when the cache is
     * enabled. Skips {@link PackType#CLIENT_RESOURCES} managers and non-{@code tags/} directories
     * so client boots incur zero wasted fingerprint work and server tag fingerprints stay sound.
     */
    public static boolean isCacheable(String directory, ResourceManager resourceManager) {
        if (!TagModelCacheConfig.isEnabled() || directory == null || resourceManager == null) {
            return false;
        }
        if (!"tags".equals(directory) && !directory.startsWith("tags/")) {
            return false;
        }
        return TagPackFingerprint.resolvePackType(resourceManager) != PackType.CLIENT_RESOURCES;
    }

    public static Map<Identifier, List<TagLoader.EntryWithSource>> tryLoad(
            String directory,
            ResourceManager resourceManager
    ) {
        if (!isCacheable(directory, resourceManager)) {
            return null;
        }
        long start = System.nanoTime();
        try {
            String fp = TagPackFingerprint.forResourceManager(resourceManager);
            Path cacheFile = cacheFileFor(resolveCacheDir(), directory, fp);
            Map<String, List<TagCacheCodec.CachedTagEntry>> raw =
                    TagCacheCodec.readOrDeleteCorrupt(cacheFile, directory, fp);
            if (raw == null) {
                recordMiss();
                return null;
            }
            Map<Identifier, List<TagLoader.EntryWithSource>> rebuilt =
                    new HashMap<>(Math.max(16, (int) (raw.size() / 0.75f) + 1));
            for (Map.Entry<String, List<TagCacheCodec.CachedTagEntry>> e : raw.entrySet()) {
                Identifier tagId = Identifier.parse(e.getKey());
                List<TagCacheCodec.CachedTagEntry> srcList = e.getValue();
                List<TagLoader.EntryWithSource> dstList = new ArrayList<>(srcList.size());
                for (TagCacheCodec.CachedTagEntry ce : srcList) {
                    Identifier entryId = Identifier.parse(ce.id());
                    TagEntry tagEntry = makeTagEntry(entryId, ce.isTag(), ce.isRequired());
                    dstList.add(new TagLoader.EntryWithSource(tagEntry, ce.source(), ce.remove()));
                }
                rebuilt.put(tagId, dstList);
            }
            recordHit(System.nanoTime() - start);
            return rebuilt;
        } catch (Throwable ex) {
            LOGGER.debug("[oalgocraft-cache] TagModelCache load fallback for {}: {}", directory, ex.getMessage());
            recordMiss();
            return null;
        }
    }

    public static void store(
            String directory,
            ResourceManager resourceManager,
            Map<Identifier, List<TagLoader.EntryWithSource>> builders
    ) {
        if (!isCacheable(directory, resourceManager) || builders == null) {
            return;
        }
        try {
            String fp = TagPackFingerprint.forResourceManager(resourceManager);
            Path cacheDir = resolveCacheDir();
            Path cacheFile = cacheFileFor(cacheDir, directory, fp);

            Map<String, List<TagCacheCodec.CachedTagEntry>> encoded =
                    new LinkedHashMap<>(Math.max(16, (int) (builders.size() / 0.75f) + 1));
            for (Map.Entry<Identifier, List<TagLoader.EntryWithSource>> e : builders.entrySet()) {
                List<TagLoader.EntryWithSource> srcList = e.getValue();
                List<TagCacheCodec.CachedTagEntry> dstList = new ArrayList<>(srcList.size());
                for (TagLoader.EntryWithSource ews : srcList) {
                    TagEntry te = ews.entry();
                    dstList.add(new TagCacheCodec.CachedTagEntry(
                            te.getId().toString(),
                            te.isTag(),
                            te.isRequired(),
                            ews.source(),
                            ews.remove()
                    ));
                }
                encoded.put(e.getKey().toString(), dstList);
            }

            TagCacheCodec.writeAtomic(cacheFile, directory, fp, encoded);
            pruneStaleForDirectory(cacheDir, directoryPrefix(directory), cacheFile.getFileName().toString());
            scheduleSummaryLog();
        } catch (Throwable ex) {
            LOGGER.debug("[oalgocraft-cache] TagModelCache store skipped for {}: {}", directory, ex.getMessage());
        }
    }

    public static long totalHits() {
        return TOTAL_HITS.get();
    }

    public static long totalMisses() {
        return TOTAL_MISSES.get();
    }

    static void setCacheDirForTests(Path dir) {
        cacheDirOverrideForTests = dir;
    }

    static void resetCountersForTests() {
        TOTAL_HITS.set(0);
        TOTAL_MISSES.set(0);
        BATCH_HITS.set(0);
        BATCH_MISSES.set(0);
        BATCH_HIT_NANOS.set(0L);
        SUMMARY_SCHEDULED.set(false);
    }

    static String flushSummaryNowForTests() {
        int hits = BATCH_HITS.getAndSet(0);
        int misses = BATCH_MISSES.getAndSet(0);
        long nanos = BATCH_HIT_NANOS.getAndSet(0L);
        SUMMARY_SCHEDULED.set(false);
        if (hits == 0 && misses == 0) {
            return null;
        }
        long hitMs = TimeUnit.NANOSECONDS.toMillis(nanos);
        String msg = "[oalgocraft-cache] TagModelCache: hits=" + hits + " misses=" + misses + " readTime=" + hitMs + "ms";
        LOGGER.info(msg);
        return msg;
    }

    private static Path resolveCacheDir() {
        Path override = cacheDirOverrideForTests;
        return override != null ? override : TagModelCacheConfig.getCacheDirectory();
    }

    private static void recordHit(long elapsedNanos) {
        TOTAL_HITS.incrementAndGet();
        BATCH_HITS.incrementAndGet();
        BATCH_HIT_NANOS.addAndGet(Math.max(0L, elapsedNanos));
        scheduleSummaryLog();
    }

    private static void recordMiss() {
        TOTAL_MISSES.incrementAndGet();
        BATCH_MISSES.incrementAndGet();
        scheduleSummaryLog();
    }

    private static TagEntry makeTagEntry(Identifier id, boolean isTag, boolean isRequired) {
        if (isTag) {
            return isRequired ? TagEntry.tag(id) : TagEntry.optionalTag(id);
        }
        return isRequired ? TagEntry.element(id) : TagEntry.optionalElement(id);
    }

    public static Path cacheFileFor(Path cacheDir, String directory, String fingerprint) {
        return cacheDir.resolve(directoryPrefix(directory) + fingerprint + ".bin");
    }

    private static String directoryPrefix(String directory) {
        return "tag_" + TagPackFingerprint.hashString(directory) + "_";
    }

    private static void pruneStaleForDirectory(Path cacheDir, String prefix, String keepFileName) {
        if (!Files.isDirectory(cacheDir)) {
            return;
        }
        try (DirectoryStream<Path> stream = Files.newDirectoryStream(cacheDir, prefix + "*.bin")) {
            for (Path p : stream) {
                if (!p.getFileName().toString().equals(keepFileName)) {
                    try {
                        Files.deleteIfExists(p);
                    } catch (IOException ignored) {
                        // Best-effort stale prune
                    }
                }
            }
        } catch (IOException ignored) {
            // Best-effort stale prune
        }
    }

    private static void scheduleSummaryLog() {
        lastActivityNanos = System.nanoTime();
        if (SUMMARY_SCHEDULED.compareAndSet(false, true)) {
            scheduleFlushAfter(TimeUnit.MILLISECONDS.toNanos(SUMMARY_QUIET_MS));
        }
    }

    private static void scheduleFlushAfter(long delayNanos) {
        Executor delayed = CompletableFuture.delayedExecutor(Math.max(1L, delayNanos), TimeUnit.NANOSECONDS);
        delayed.execute(TagModelCache::flushSummaryIfQuiet);
    }

    private static void flushSummaryIfQuiet() {
        long quietNanos = TimeUnit.MILLISECONDS.toNanos(SUMMARY_QUIET_MS);
        long remaining = quietNanos - (System.nanoTime() - lastActivityNanos);
        if (remaining > 0L) {
            scheduleFlushAfter(remaining);
            return;
        }
        SUMMARY_SCHEDULED.set(false);
        if ((System.nanoTime() - lastActivityNanos) < quietNanos
                && SUMMARY_SCHEDULED.compareAndSet(false, true)) {
            scheduleFlushAfter(quietNanos - (System.nanoTime() - lastActivityNanos));
            return;
        }
        int hits = BATCH_HITS.getAndSet(0);
        int misses = BATCH_MISSES.getAndSet(0);
        long nanos = BATCH_HIT_NANOS.getAndSet(0L);
        if (hits == 0 && misses == 0) {
            return;
        }
        long hitMs = TimeUnit.NANOSECONDS.toMillis(nanos);
        LOGGER.info("[oalgocraft-cache] TagModelCache: hits={} misses={} readTime={}ms", hits, misses, hitMs);
    }
}
