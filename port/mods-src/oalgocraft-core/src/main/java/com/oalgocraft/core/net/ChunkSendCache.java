package com.oalgocraft.core.net;

import it.unimi.dsi.fastutil.longs.Long2LongOpenHashMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectLinkedOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongIterator;
import java.lang.ref.WeakReference;
import java.util.Collections;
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
    /**
     * Weak 1-slot fast cache for the actively ticking {@code ServerLevel}, eliminating global
     * {@code synchronized(LEVEL_CACHES)} acquisition on hot-path {@code markDirty}/{@code onChunkUnload}
     * calls without retaining unloaded worlds.
     */
    private static volatile WeakLevelEntry lastLevelEntry;

    private static final class WeakLevelEntry extends WeakReference<Object> {
        final LevelCache<?> cache;

        WeakLevelEntry(Object levelKey, LevelCache<?> cache) {
            super(levelKey);
            this.cache = cache;
        }
    }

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
    @SuppressWarnings("unchecked")
    public static ClientboundLevelChunkWithLightPacket getOrBuild(
            ServerLevel level,
            LevelChunk chunk,
            LevelLightEngine lightEngine) {
        if (!enabled || level == null || chunk == null) {
            return new ClientboundLevelChunkWithLightPacket(chunk, lightEngine, null, null);
        }
        long packedPos = chunk.getPos().pack();
        LevelCache<ClientboundLevelChunkWithLightPacket> cache =
                (LevelCache<ClientboundLevelChunkWithLightPacket>) getOrCreateLevelCache(level);
        long epochBefore;
        synchronized (cache) {
            ClientboundLevelChunkWithLightPacket hit = cache.get(packedPos);
            if (hit != null) {
                HITS.increment();
                return hit;
            }
            epochBefore = cache.getEpoch(packedPos);
            cache.beginInFlightBuild();
        }
        MISSES.increment();

        ClientboundLevelChunkWithLightPacket built;
        try {
            built = new ClientboundLevelChunkWithLightPacket(chunk, lightEngine, null, null);
        } catch (Throwable t) {
            synchronized (cache) {
                cache.endInFlightBuild();
            }
            throw t;
        }
        synchronized (cache) {
            if (!cache.closed && cache.getEpoch(packedPos) == epochBefore) {
                cache.put(packedPos, built);
            } else {
                STALE_BUILDS.increment();
            }
            cache.endInFlightBuild();
        }
        return built;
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
            cache.beginInFlightBuild();
        }
        MISSES.increment();

        // Build outside the cache lock so concurrent light/block invalidations are never blocked.
        T built;
        try {
            built = factory.get();
        } catch (Throwable t) {
            synchronized (cache) {
                cache.endInFlightBuild();
            }
            throw t;
        }
        if (built == null) {
            synchronized (cache) {
                cache.endInFlightBuild();
            }
            return null;
        }

        synchronized (cache) {
            if (!cache.closed && cache.getEpoch(packedPos) == epochBefore) {
                cache.put(packedPos, built);
            } else {
                STALE_BUILDS.increment();
            }
            cache.endInFlightBuild();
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
        LevelCache<?> cache = findLevelCache(levelKey);
        if (cache == null || cache.canSkipMarkDirtyLockFree(packedPos)) {
            return;
        }
        boolean affected;
        synchronized (cache) {
            affected = cache.invalidate(packedPos);
        }
        if (affected) {
            INVALIDATIONS.increment();
        }
    }

    /**
     * Removes a chunk from the cache and prunes its epoch tracking on chunk unload.
     */
    public static void onChunkUnload(Object levelKey, long packedPos) {
        if (levelKey == null) {
            return;
        }
        LevelCache<?> cache = findLevelCache(levelKey);
        if (cache == null || !cache.isActive()) {
            return;
        }
        boolean affected;
        synchronized (cache) {
            affected = cache.unload(packedPos);
        }
        if (affected) {
            INVALIDATIONS.increment();
        }
    }

    /**
     * Explicitly purges all cached packets for a level when it unloads/closes.
     */
    public static void onLevelUnload(Object levelKey) {
        if (levelKey == null) {
            return;
        }
        WeakLevelEntry fast = lastLevelEntry;
        if (fast != null && fast.get() == levelKey) {
            lastLevelEntry = null;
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
        lastLevelEntry = null;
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

    private static LevelCache<?> findLevelCache(Object levelKey) {
        WeakLevelEntry fast = lastLevelEntry;
        if (fast != null && fast.get() == levelKey) {
            LevelCache<?> cached = fast.cache;
            if (!cached.isClosed()) {
                return cached;
            }
        }
        LevelCache<?> existing = LEVEL_CACHES.get(levelKey);
        if (existing != null) {
            lastLevelEntry = new WeakLevelEntry(levelKey, existing);
        }
        return existing;
    }

    private static LevelCache<?> getOrCreateLevelCache(Object levelKey) {
        WeakLevelEntry fast = lastLevelEntry;
        if (fast != null && fast.get() == levelKey) {
            LevelCache<?> cached = fast.cache;
            if (!cached.isClosed()) {
                return cached;
            }
        }
        synchronized (LEVEL_CACHES) {
            LevelCache<?> existing = LEVEL_CACHES.get(levelKey);
            if (existing == null) {
                existing = new LevelCache<>(maxEntriesPerLevel);
                LEVEL_CACHES.put(levelKey, existing);
            }
            lastLevelEntry = new WeakLevelEntry(levelKey, existing);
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
        private static final long ABSENT_NONE = Long.MIN_VALUE;

        private final int maxEntries;
        private final Long2ObjectLinkedOpenHashMap<T> lru;
        private final Long2LongOpenHashMap epochs;
        private int inFlightBuilds;
        private volatile int inFlightBuildsVolatile;
        private volatile long buildEpoch;
        private volatile boolean active;
        private volatile long lastKnownAbsent = ABSENT_NONE;
        private volatile boolean closed;

        LevelCache(int maxEntries) {
            this.maxEntries = maxEntries;
            this.lru = new Long2ObjectLinkedOpenHashMap<>(64, 0.75f);
            this.epochs = new Long2LongOpenHashMap(64, 0.75f);
            this.epochs.defaultReturnValue(0L);
        }

        boolean isClosed() {
            return closed;
        }

        boolean isActive() {
            return active;
        }

        /**
         * Lock-free fast-path for repeated {@code markDirty} calls when either the level cache is
         * quiescent-empty or the same hot chunk was already observed absent with zero in-flight builds.
         * Volatile ordering guarantees linearizability with {@link #beginInFlightBuild()}.
         */
        boolean canSkipMarkDirtyLockFree(long packedPos) {
            if (!active) {
                return true;
            }
            if (packedPos == ABSENT_NONE) {
                return false;
            }
            // Bracket lastKnownAbsent and inFlightBuildsVolatile with buildEpoch to prevent ABA:
            // without this, a full beginInFlightBuild -> put -> endInFlightBuild cycle between
            // reading lastKnownAbsent and inFlightBuildsVolatile could drop a real invalidation.
            long epochBefore = buildEpoch;
            return inFlightBuildsVolatile == 0
                    && lastKnownAbsent == packedPos
                    && buildEpoch == epochBefore;
        }

        void beginInFlightBuild() {
            inFlightBuilds++;
            buildEpoch++;
            inFlightBuildsVolatile = inFlightBuilds;
            lastKnownAbsent = ABSENT_NONE;
            active = true;
        }

        void endInFlightBuild() {
            inFlightBuilds--;
            inFlightBuildsVolatile = inFlightBuilds;
            active = !closed && (!lru.isEmpty() || inFlightBuilds > 0);
        }

        T get(long packedPos) {
            if (closed || lru.isEmpty()) {
                return null;
            }
            return lru.getAndMoveToLast(packedPos);
        }

        long getEpoch(long packedPos) {
            return epochs.get(packedPos);
        }

        void put(long packedPos, T value) {
            if (closed) {
                return;
            }
            lastKnownAbsent = ABSENT_NONE;
            lru.putAndMoveToLast(packedPos, value);
            while (lru.size() > maxEntries) {
                lru.removeFirst();
                EVICTIONS.increment();
            }
            active = true;
        }

        boolean invalidate(long packedPos) {
            if (closed) {
                return false;
            }
            boolean removed = !lru.isEmpty() && lru.remove(packedPos) != null;
            if (removed || inFlightBuilds > 0) {
                epochs.addTo(packedPos, 1L);
                pruneEpochsIfOversized();
            }
            if (inFlightBuilds == 0 && packedPos != ABSENT_NONE) {
                lastKnownAbsent = packedPos;
            }
            active = !lru.isEmpty() || inFlightBuilds > 0;
            return removed || inFlightBuilds > 0;
        }

        boolean unload(long packedPos) {
            if (closed) {
                return false;
            }
            boolean removed = !lru.isEmpty() && lru.remove(packedPos) != null;
            if (removed || inFlightBuilds > 0) {
                epochs.addTo(packedPos, 1L);
                pruneEpochsIfOversized();
            } else {
                epochs.remove(packedPos);
            }
            if (inFlightBuilds == 0 && packedPos != ABSENT_NONE) {
                lastKnownAbsent = packedPos;
            }
            active = !lru.isEmpty() || inFlightBuilds > 0;
            return removed || inFlightBuilds > 0;
        }

        int size() {
            return lru.size();
        }

        void close() {
            closed = true;
            active = false;
            lastKnownAbsent = ABSENT_NONE;
            lru.clear();
            epochs.clear();
        }

        private void pruneEpochsIfOversized() {
            if (inFlightBuilds > 0) {
                return;
            }
            int limit = Math.max(256, maxEntries * 4);
            if (epochs.size() > limit) {
                LongIterator it = epochs.keySet().iterator();
                while (it.hasNext()) {
                    if (!lru.containsKey(it.nextLong())) {
                        it.remove();
                    }
                }
            }
        }
    }
}
