package com.oalgocraft.core.net;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.WeakHashMap;
import java.util.concurrent.atomic.LongAdder;
import java.util.function.Supplier;
import net.minecraft.network.protocol.game.ClientboundLevelChunkWithLightPacket;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.lighting.LevelLightEngine;

/**
 * Shared per-(ServerLevel, ChunkPos) cache for immutable {@link ClientboundLevelChunkWithLightPacket}
 * instances sent by {@code PlayerChunkSender.sendChunk}.
 *
 * <p>Safety invariants:
 * <ul>
 *   <li>Stores ONLY immutable packet records (heap {@code byte[]} / {@code BitSet}) — NEVER retains
 *       any mutable Netty {@code ByteBuf} or direct buffer.</li>
 *   <li>Per-level caches are held in a {@link WeakHashMap} AND explicitly purged on
 *       {@link #onLevelUnload(Object)} so old-world {@link ServerLevel}s are never retained.</li>
 *   <li>Bounded access-order LRU per level (default 512 entries, configurable via
 *       {@code -Doalgocraft.chunk_send_cache.max_entries}).</li>
 *   <li>Per-chunk dirty epoch bumped on every block change, light update, block-entity update,
 *       and chunk unload; packet construction happens outside the cache lock and is discarded from
 *       caching if the chunk epoch changed concurrently during serialization.</li>
 *   <li>Kill-switch: {@code -Doalgocraft.chunk_send_cache=false}.</li>
 * </ul>
 */
public final class ChunkSendCache {
    public static final int DEFAULT_MAX_ENTRIES_PER_LEVEL = 512;
    private static final int MIN_ENTRIES = 16;
    private static final int MAX_ENTRIES = 4096;

    private static volatile boolean enabled =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.chunk_send_cache", "true"));
    private static volatile int maxEntriesPerLevel = parseMaxEntries();

    private static final Map<Object, LevelCache<?>> LEVEL_CACHES =
            Collections.synchronizedMap(new WeakHashMap<>());

    private static final LongAdder HITS = new LongAdder();
    private static final LongAdder MISSES = new LongAdder();
    private static final LongAdder INVALIDATIONS = new LongAdder();
    private static final LongAdder EVICTIONS = new LongAdder();
    private static final LongAdder STALE_BUILDS = new LongAdder();
    private static final LongAdder LEVEL_PURGES = new LongAdder();

    private ChunkSendCache() {
    }

    private static int parseMaxEntries() {
        String raw = System.getProperty("oalgocraft.chunk_send_cache.max_entries");
        if (raw == null || raw.isBlank()) {
            return DEFAULT_MAX_ENTRIES_PER_LEVEL;
        }
        try {
            int parsed = Integer.parseInt(raw.trim());
            return Math.max(MIN_ENTRIES, Math.min(MAX_ENTRIES, parsed));
        } catch (NumberFormatException ignored) {
            return DEFAULT_MAX_ENTRIES_PER_LEVEL;
        }
    }

    public static boolean isEnabled() {
        return enabled;
    }

    public static int getMaxEntriesPerLevel() {
        return maxEntriesPerLevel;
    }

    /**
     * Gets or builds a cached {@link ClientboundLevelChunkWithLightPacket} for {@code (level, chunk)}.
     */
    public static ClientboundLevelChunkWithLightPacket getOrBuild(
            ServerLevel level,
            LevelChunk chunk,
            LevelLightEngine lightEngine) {
        if (!enabled || level == null || chunk == null) {
            return new ClientboundLevelChunkWithLightPacket(chunk, lightEngine, null, null);
        }
        long packedPos = chunk.getPos().pack();
        return getOrCompute(
                level,
                packedPos,
                () -> new ClientboundLevelChunkWithLightPacket(chunk, lightEngine, null, null));
    }

    /**
     * Generic core lookup/build used by both production Minecraft packets and pure-Java unit tests.
     */
    @SuppressWarnings("unchecked")
    public static <T> T getOrCompute(Object levelKey, long packedPos, Supplier<T> factory) {
        if (!enabled || levelKey == null) {
            return factory.get();
        }
        LevelCache<T> cache = (LevelCache<T>) getOrCreateLevelCache(levelKey);
        long epochBefore;
        synchronized (cache) {
            T hit = cache.get(packedPos);
            if (hit != null) {
                HITS.increment();
                return hit;
            }
            epochBefore = cache.getEpoch(packedPos);
        }
        MISSES.increment();

        // Build outside the cache lock so concurrent light/block invalidations are never blocked.
        T built = factory.get();
        if (built == null) {
            return null;
        }

        synchronized (cache) {
            if (!cache.closed && cache.getEpoch(packedPos) == epochBefore) {
                cache.put(packedPos, built);
            } else {
                STALE_BUILDS.increment();
            }
        }
        return built;
    }

    /**
     * Marks a chunk dirty (block change, light change, block-entity update), bumping its epoch
     * and evicting any cached packet immediately.
     */
    public static void markDirty(Object levelKey, long packedPos) {
        if (!enabled || levelKey == null) {
            return;
        }
        LevelCache<?> cache = LEVEL_CACHES.get(levelKey);
        if (cache == null) {
            return;
        }
        synchronized (cache) {
            cache.invalidate(packedPos);
        }
        INVALIDATIONS.increment();
    }

    /**
     * Removes a chunk from the cache and prunes its epoch tracking on chunk unload.
     */
    public static void onChunkUnload(Object levelKey, long packedPos) {
        if (levelKey == null) {
            return;
        }
        LevelCache<?> cache = LEVEL_CACHES.get(levelKey);
        if (cache == null) {
            return;
        }
        synchronized (cache) {
            cache.unload(packedPos);
        }
        INVALIDATIONS.increment();
    }

    /**
     * Explicitly purges all cached packets for a level when it unloads/closes.
     */
    public static void onLevelUnload(Object levelKey) {
        if (levelKey == null) {
            return;
        }
        LevelCache<?> removed = LEVEL_CACHES.remove(levelKey);
        if (removed != null) {
            synchronized (removed) {
                removed.close();
            }
            LEVEL_PURGES.increment();
        }
    }

    public static int cachedEntryCount(Object levelKey) {
        if (levelKey == null) {
            return 0;
        }
        LevelCache<?> cache = LEVEL_CACHES.get(levelKey);
        if (cache == null) {
            return 0;
        }
        synchronized (cache) {
            return cache.size();
        }
    }

    public static int trackedLevelCount() {
        return LEVEL_CACHES.size();
    }

    public static MetricsSnapshot snapshot() {
        return new MetricsSnapshot(
                HITS.sum(),
                MISSES.sum(),
                INVALIDATIONS.sum(),
                EVICTIONS.sum(),
                STALE_BUILDS.sum(),
                LEVEL_PURGES.sum(),
                LEVEL_CACHES.size());
    }

    public static String formatSummary() {
        MetricsSnapshot s = snapshot();
        long total = s.hits() + s.misses();
        double hitRate = total > 0 ? (100.0 * s.hits()) / total : 0.0;
        return String.format(
                "ChunkSendCache[enabled=%s, levels=%d, hits=%d, misses=%d (%.1f%%), invalidations=%d, evictions=%d, staleBuilds=%d, levelPurges=%d]",
                enabled,
                s.trackedLevels(),
                s.hits(),
                s.misses(),
                hitRate,
                s.invalidations(),
                s.evictions(),
                s.staleBuilds(),
                s.levelPurges());
    }

    // Package-private test helpers
    static void setEnabledForTest(boolean value) {
        enabled = value;
    }

    static void setMaxEntriesForTest(int maxEntries) {
        maxEntriesPerLevel = Math.max(1, maxEntries);
    }

    static void resetForTest() {
        synchronized (LEVEL_CACHES) {
            for (LevelCache<?> c : LEVEL_CACHES.values()) {
                synchronized (c) {
                    c.close();
                }
            }
            LEVEL_CACHES.clear();
        }
        HITS.reset();
        MISSES.reset();
        INVALIDATIONS.reset();
        EVICTIONS.reset();
        STALE_BUILDS.reset();
        LEVEL_PURGES.reset();
        enabled = true;
        maxEntriesPerLevel = DEFAULT_MAX_ENTRIES_PER_LEVEL;
    }

    private static LevelCache<?> getOrCreateLevelCache(Object levelKey) {
        synchronized (LEVEL_CACHES) {
            LevelCache<?> existing = LEVEL_CACHES.get(levelKey);
            if (existing == null) {
                existing = new LevelCache<>(maxEntriesPerLevel);
                LEVEL_CACHES.put(levelKey, existing);
            }
            return existing;
        }
    }

    public record MetricsSnapshot(
            long hits,
            long misses,
            long invalidations,
            long evictions,
            long staleBuilds,
            long levelPurges,
            int trackedLevels) {
    }

    private static final class LevelCache<T> {
        private final int maxEntries;
        private final LinkedHashMap<Long, T> lru;
        private final LinkedHashMap<Long, Long> epochs;
        private boolean closed;

        LevelCache(int maxEntries) {
            this.maxEntries = maxEntries;
            this.lru = new LinkedHashMap<>(64, 0.75f, true) {
                @Override
                protected boolean removeEldestEntry(Map.Entry<Long, T> eldest) {
                    if (size() > LevelCache.this.maxEntries) {
                        EVICTIONS.increment();
                        return true;
                    }
                    return false;
                }
            };
            this.epochs = new LinkedHashMap<>(64, 0.75f, false);
        }

        T get(long packedPos) {
            if (closed) {
                return null;
            }
            return lru.get(packedPos);
        }

        long getEpoch(long packedPos) {
            Long e = epochs.get(packedPos);
            return e != null ? e : 0L;
        }

        void put(long packedPos, T value) {
            if (closed) {
                return;
            }
            lru.put(packedPos, value);
        }

        void invalidate(long packedPos) {
            if (closed) {
                return;
            }
            lru.remove(packedPos);
            long next = getEpoch(packedPos) + 1L;
            epochs.put(packedPos, next);
            pruneEpochsIfOversized();
        }

        void unload(long packedPos) {
            if (closed) {
                return;
            }
            lru.remove(packedPos);
            long next = getEpoch(packedPos) + 1L;
            epochs.put(packedPos, next);
            pruneEpochsIfOversized();
        }

        int size() {
            return lru.size();
        }

        void close() {
            closed = true;
            lru.clear();
            epochs.clear();
        }

        private void pruneEpochsIfOversized() {
            int limit = Math.max(256, maxEntries * 4);
            if (epochs.size() > limit) {
                epochs.keySet().removeIf(k -> !lru.containsKey(k));
            }
        }
    }
}
