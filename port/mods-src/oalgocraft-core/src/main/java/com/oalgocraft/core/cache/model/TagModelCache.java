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
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.tags.TagEntry;
import net.minecraft.tags.TagLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Persistent fingerprint-validated binary disk cache for {@link TagLoader#load(ResourceManager)}.
 *
 * <p>Eliminates thousands of ZIP opens + Gson parses + DFU {@code TagFile.CODEC} decodes on warm
 * boots and world loads while preserving exact {@link TagLoader.EntryWithSource} semantics
 * (including NeoForge's {@code remove} flag, {@code isTag}, {@code isRequired}, and pack source order).
 */
public final class TagModelCache {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-cache");

    private static final AtomicInteger HITS = new AtomicInteger();
    private static final AtomicInteger MISSES = new AtomicInteger();
    private static final AtomicLong HIT_NANOS = new AtomicLong();
    private static final AtomicLong LAST_SUMMARY_MS = new AtomicLong();

    private TagModelCache() {
    }

    public static Map<Identifier, List<TagLoader.EntryWithSource>> tryLoad(
            String directory,
            ResourceManager resourceManager
    ) {
        if (!TagModelCacheConfig.isEnabled() || directory == null || resourceManager == null) {
            return null;
        }
        long start = System.nanoTime();
        try {
            String fp = TagPackFingerprint.forResourceManager(resourceManager);
            Path cacheFile = cacheFileFor(TagModelCacheConfig.getCacheDirectory(), directory, fp);
            Map<String, List<TagCacheCodec.CachedTagEntry>> raw =
                    TagCacheCodec.readOrDeleteCorrupt(cacheFile, directory, fp);
            if (raw == null) {
                MISSES.incrementAndGet();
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
            HIT_NANOS.addAndGet(System.nanoTime() - start);
            int hits = HITS.incrementAndGet();
            maybeLogSummary(hits, MISSES.get());
            return rebuilt;
        } catch (Throwable ex) {
            LOGGER.debug("[oalgocraft-cache] TagModelCache load fallback for {}: {}", directory, ex.getMessage());
            MISSES.incrementAndGet();
            return null;
        }
    }

    public static void store(
            String directory,
            ResourceManager resourceManager,
            Map<Identifier, List<TagLoader.EntryWithSource>> builders
    ) {
        if (!TagModelCacheConfig.isEnabled() || directory == null || resourceManager == null || builders == null) {
            return;
        }
        try {
            String fp = TagPackFingerprint.forResourceManager(resourceManager);
            Path cacheDir = TagModelCacheConfig.getCacheDirectory();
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
            maybeLogSummary(HITS.get(), MISSES.get());
        } catch (Throwable ex) {
            LOGGER.debug("[oalgocraft-cache] TagModelCache store skipped for {}: {}", directory, ex.getMessage());
        }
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

    private static void maybeLogSummary(int hits, int misses) {
        int total = hits + misses;
        if (total == 1 || total % 50 == 0) {
            long now = System.currentTimeMillis();
            long prev = LAST_SUMMARY_MS.get();
            if (now - prev >= 1000L && LAST_SUMMARY_MS.compareAndSet(prev, now)) {
                long hitMs = HIT_NANOS.get() / 1_000_000L;
                LOGGER.info("[oalgocraft-cache] TagModelCache: hits={} misses={} readTime={}ms", hits, misses, hitMs);
            }
        }
    }
}
