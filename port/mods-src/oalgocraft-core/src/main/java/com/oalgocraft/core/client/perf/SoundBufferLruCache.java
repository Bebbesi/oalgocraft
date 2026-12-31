package com.oalgocraft.core.client.perf;

import com.mojang.blaze3d.audio.SoundBuffer;
import com.oalgocraft.core.OalgoCraft;
import java.util.ArrayList;
import java.util.Collections;
import java.util.ConcurrentModificationException;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.WeakHashMap;
import java.util.concurrent.CompletableFuture;
import java.util.function.Function;
import java.util.function.Predicate;
import java.util.function.ToIntFunction;
import net.minecraft.client.resources.sounds.Sound;
import net.minecraft.client.resources.sounds.SoundInstance;
import net.minecraft.client.sounds.SoundBufferLibrary;
import net.minecraft.resources.Identifier;

/**
 * Bounded LRU eviction policy for {@link SoundBufferLibrary}'s decoded static OpenAL PCM cache.
 *
 * <p>Even after large {@code >= 256 KiB} OGG assets are promoted to OpenAL streaming playback, a
 * large modpack still ships thousands of smaller non-streamed OGG clips that total over 1.8 GiB
 * when decoded to 16-bit PCM. Vanilla {@code SoundBufferLibrary.cache} is an unbounded
 * {@code HashMap} cleared only on resource reload or shutdown, so native OpenAL memory grows
 * monotonically across long sessions.
 *
 * <p>Safety invariants (including full coexistence with async sound mods such as RSLS that wrap
 * {@code SoundBufferLibrary.cache} and {@code SoundEngine.instanceToChannel} in
 * {@code Collections.synchronizedMap} and offload {@code SoundEngine.tick} onto
 * {@code SoundEngineExecutor}):
 * <ul>
 *   <li>Tracks access order with monotonic in-lock {@code System.nanoTime()} stamps whenever
 *       {@code getCompleteBuffer} runs.</li>
 *   <li>Snapshots {@code SoundEngine.instanceToChannel} and {@code SoundEngine.queuedSounds} under
 *       each map's monitor so concurrent mutation never throws
 *       {@link ConcurrentModificationException}, and never evicts any active or queued sound
 *       path.</li>
 *   <li>Snapshots {@code SoundBufferLibrary.cache} under {@code synchronized (cache)} without ever
 *       nesting {@code cache} and {@code tracker} locks (deadlock-free), uses 2-arg
 *       {@code cache.remove(key, expectedFuture)}, and linearizes against concurrent
 *       {@code getCompleteBuffer} re-touches and {@code SoundBufferLibrary.clear()} generations so
 *       a freshly re-requested or post-reload buffer can never be evicted or deleted.</li>
 *   <li>Never evicts an in-flight/incomplete decode or any buffer accessed within the grace window
 *       (default 60 seconds), guaranteeing no pending {@code Channel.attachStaticBuffer} callback
 *       or live OpenAL source can reference an evicted buffer.</li>
 *   <li>Schedules {@code SoundBuffer.discardAlBuffer()} at the tail of
 *       {@code SoundEngine.executor} via {@code schedule()} (never inline on {@code isSameThread})
 *       and verifies the reload generation before deleting any OpenAL buffer handle.</li>
 * </ul>
 *
 * <p>Configurable via {@code -Doalgocraft.perf.soundCacheMaxMiB=<N>} (default {@code 64},
 * {@code 0}/{@code off} disables) and {@code -Doalgocraft.perf.soundCacheGraceSeconds=<S>}
 * (default {@code 60}).
 */
public final class SoundBufferLruCache {
    public static final String PROP_MAX_MIB = "oalgocraft.perf.soundCacheMaxMiB";
    public static final String PROP_GRACE_SECONDS = "oalgocraft.perf.soundCacheGraceSeconds";

    public static final int DEFAULT_MAX_MIB = 64;
    public static final int MIN_MAX_MIB = 16;
    public static final int DEFAULT_GRACE_SECONDS = 60;
    public static final int MIN_GRACE_SECONDS = 10;
    public static final int EVICT_CHECK_INTERVAL_TICKS = 100;
    static final double HYSTERESIS_TARGET_RATIO = 0.80;

    private static final long BYTES_PER_MIB = 1024L * 1024L;
    private static final long NANOS_PER_SECOND = 1_000_000_000L;

    private static final long CONFIGURED_MAX_BYTES =
            resolveMaxBytes(System.getProperty(PROP_MAX_MIB));
    private static final long CONFIGURED_GRACE_NANOS =
            resolveGraceNanos(System.getProperty(PROP_GRACE_SECONDS));

    private static final Map<Object, Tracker> TRACKERS =
            Collections.synchronizedMap(new WeakHashMap<>());

    private SoundBufferLruCache() {}

    static long resolveMaxBytes(String rawProperty) {
        if (rawProperty == null || rawProperty.isBlank()) {
            return DEFAULT_MAX_MIB * BYTES_PER_MIB;
        }
        String trimmed = rawProperty.trim();
        if ("0".equals(trimmed)
                || "false".equalsIgnoreCase(trimmed)
                || "off".equalsIgnoreCase(trimmed)) {
            return 0L;
        }
        try {
            int mib = Integer.parseInt(trimmed);
            if (mib <= 0) {
                return 0L;
            }
            return Math.max(MIN_MAX_MIB, mib) * BYTES_PER_MIB;
        } catch (NumberFormatException ignored) {
            return DEFAULT_MAX_MIB * BYTES_PER_MIB;
        }
    }

    static long resolveGraceNanos(String rawProperty) {
        if (rawProperty == null || rawProperty.isBlank()) {
            return DEFAULT_GRACE_SECONDS * NANOS_PER_SECOND;
        }
        try {
            int sec = Integer.parseInt(rawProperty.trim());
            return Math.max(MIN_GRACE_SECONDS, sec) * NANOS_PER_SECOND;
        } catch (NumberFormatException ignored) {
            return DEFAULT_GRACE_SECONDS * NANOS_PER_SECOND;
        }
    }

    public static boolean isEnabled() {
        return CONFIGURED_MAX_BYTES > 0L;
    }

    public static long configuredMaxBytes() {
        return CONFIGURED_MAX_BYTES;
    }

    public static long configuredGraceNanos() {
        return CONFIGURED_GRACE_NANOS;
    }

    public static void recordAccess(SoundBufferLibrary library, Identifier location) {
        if (!isEnabled() || library == null || location == null) {
            return;
        }
        trackerFor(library).touchNow(location);
    }

    public static void onClear(SoundBufferLibrary library) {
        if (library == null) {
            return;
        }
        Tracker tracker;
        synchronized (TRACKERS) {
            tracker = TRACKERS.get(library);
        }
        if (tracker != null) {
            tracker.clear();
        }
    }

    public static boolean isCurrentGeneration(SoundBufferLibrary library, long expectedGeneration) {
        if (library == null) {
            return false;
        }
        Tracker tracker;
        synchronized (TRACKERS) {
            tracker = TRACKERS.get(library);
        }
        return tracker != null && tracker.isCurrentGeneration(expectedGeneration);
    }

    /**
     * Safely snapshots active and queued sound paths from maps that may be wrapped in
     * {@link Collections#synchronizedMap(Map)} (e.g. under RSLS).
     *
     * <p>Returns {@code null} if an unwrapped map is mutated concurrently and throws
     * {@link ConcurrentModificationException}, signaling the caller to skip this sweep rather than
     * evict a potentially active sound.
     */
    public static Set<Identifier> collectActivePathsFromMaps(
            Map<SoundInstance, ?> activeMap, Map<SoundInstance, ?> queuedMap) {
        return collectActivePathsFromMaps(activeMap, queuedMap, SoundBufferLruCache::resolveSoundOrNull);
    }

    public static Set<Identifier> collectActivePathsFromMaps(
            Map<SoundInstance, ?> activeMap,
            Map<SoundInstance, ?> queuedMap,
            Function<SoundInstance, Sound> soundReader) {
        List<SoundInstance> activeSnapshot = snapshotKeysSafe(activeMap);
        if (activeSnapshot == null) {
            return null;
        }
        List<SoundInstance> queuedSnapshot = snapshotKeysSafe(queuedMap);
        if (queuedSnapshot == null) {
            return null;
        }
        Function<SoundInstance, Sound> reader =
                soundReader != null ? soundReader : SoundBufferLruCache::resolveSoundOrNull;
        Set<Identifier> active = new HashSet<>(activeSnapshot.size() + queuedSnapshot.size());
        addPaths(active, activeSnapshot, reader);
        addPaths(active, queuedSnapshot, reader);
        return active;
    }

    static <K> List<K> snapshotKeysSafe(Map<K, ?> map) {
        if (map == null) {
            return List.of();
        }
        try {
            synchronized (map) {
                if (map.isEmpty()) {
                    return List.of();
                }
                return new ArrayList<>(map.keySet());
            }
        } catch (ConcurrentModificationException ignored) {
            return null;
        }
    }

    public static Set<Identifier> collectActivePaths(
            Iterable<SoundInstance> activeInstances, Iterable<SoundInstance> queuedInstances) {
        Set<Identifier> active = new HashSet<>();
        addPaths(active, activeInstances, SoundBufferLruCache::resolveSoundOrNull);
        addPaths(active, queuedInstances, SoundBufferLruCache::resolveSoundOrNull);
        return active;
    }

    public static Sound resolveSoundOrNull(SoundInstance instance) {
        if (instance == null) {
            return null;
        }
        try {
            return instance.getSound();
        } catch (NullPointerException ignored) {
            // Unresolved SoundInstance whose getSound() requires prior resolveAndSelectSound().
            return null;
        }
    }

    private static void addPaths(
            Set<Identifier> out,
            Iterable<SoundInstance> instances,
            Function<SoundInstance, Sound> soundReader) {
        if (instances == null) {
            return;
        }
        for (SoundInstance instance : instances) {
            Sound sound = instance == null ? null : soundReader.apply(instance);
            if (sound != null) {
                Identifier path = sound.getPath();
                if (path != null) {
                    out.add(path);
                }
            }
        }
    }

    public static List<SoundBuffer> collectEvictions(
            SoundBufferLibrary library,
            Map<Identifier, CompletableFuture<SoundBuffer>> cache,
            Set<Identifier> activePaths) {
        return collectEvictionPlan(library, cache, activePaths).evicted();
    }

    public static EvictionPlan collectEvictionPlan(
            SoundBufferLibrary library,
            Map<Identifier, CompletableFuture<SoundBuffer>> cache,
            Set<Identifier> activePaths) {
        if (!isEnabled() || library == null || cache == null) {
            return new EvictionPlan(List.of(), 0L);
        }
        Tracker tracker = trackerFor(library);
        long nowNanos = System.nanoTime();
        EvictionResult<SoundBuffer> result = collectEvictionsGeneric(
                tracker,
                cache,
                activePaths,
                nowNanos,
                CONFIGURED_MAX_BYTES,
                CONFIGURED_GRACE_NANOS,
                SoundBuffer::size,
                SoundBuffer::isValid);
        if (!result.evicted().isEmpty()) {
            OalgoCraft.LOG.info(
                    "[oalgocraft-perf] Evicted {} idle SoundBuffers ({} MiB PCM) from SoundBufferLibrary cache (remaining={} MiB / cap={} MiB)",
                    result.evicted().size(),
                    formatMiB(result.evictedBytes()),
                    formatMiB(result.remainingBytes()),
                    CONFIGURED_MAX_BYTES / BYTES_PER_MIB);
        }
        return new EvictionPlan(result.evicted(), result.generation());
    }

    static <K, V> EvictionResult<V> collectEvictionsGeneric(
            TrackerGeneric<K> tracker,
            Map<K, CompletableFuture<V>> cache,
            Set<K> activeKeys,
            long nowNanos,
            long maxBytes,
            long graceNanos,
            ToIntFunction<V> sizeFn,
            Predicate<V> validFn) {
        if (maxBytes <= 0L || tracker == null || cache == null) {
            return new EvictionResult<>(List.of(), 0L, 0L, tracker != null ? tracker.generation() : 0L);
        }
        long startGen = tracker.generation();
        // Step 1: Copy cache entries under synchronized(cache) to satisfy Collections.synchronizedMap
        // iteration contracts (e.g. RSLS MixinSoundLoader) without ever nesting tracker locks.
        List<Map.Entry<K, CompletableFuture<V>>> cacheSnapshot;
        try {
            synchronized (cache) {
                if (cache.isEmpty()) {
                    return new EvictionResult<>(List.of(), 0L, 0L, startGen);
                }
                cacheSnapshot = new ArrayList<>(cache.size());
                for (Map.Entry<K, CompletableFuture<V>> entry : cache.entrySet()) {
                    K key = entry.getKey();
                    CompletableFuture<V> fut = entry.getValue();
                    if (key != null && fut != null) {
                        cacheSnapshot.add(Map.entry(key, fut));
                    }
                }
            }
        } catch (ConcurrentModificationException ignored) {
            return new EvictionResult<>(List.of(), 0L, 0L, startGen);
        }
        if (!tracker.isCurrentGeneration(startGen)) {
            return new EvictionResult<>(List.of(), 0L, 0L, startGen);
        }

        // Step 2: Compute resident PCM byte footprint outside synchronized(cache).
        long totalBytes = 0L;
        for (int i = 0, n = cacheSnapshot.size(); i < n; i++) {
            Map.Entry<K, CompletableFuture<V>> entry = cacheSnapshot.get(i);
            K key = entry.getKey();
            CompletableFuture<V> fut = entry.getValue();
            tracker.touchIfAbsent(key, nowNanos);
            V val = completedValueOrNull(fut);
            if (val != null && validFn.test(val)) {
                totalBytes += Math.max(0, sizeFn.applyAsInt(val));
            }
        }
        if (totalBytes <= maxBytes || !tracker.isCurrentGeneration(startGen)) {
            return new EvictionResult<>(List.of(), 0L, totalBytes, startGen);
        }

        // Step 3: Evict oldest idle entries past the grace window with atomic 2-arg removal and
        // generation/timestamp linearization against concurrent getCompleteBuffer() and clear().
        long targetBytes = (long) (maxBytes * HYSTERESIS_TARGET_RATIO);
        List<V> evicted = new ArrayList<>();
        long evictedBytes = 0L;
        List<Map.Entry<K, Long>> oldestFirst = tracker.snapshotOldestFirst();
        for (int i = 0, n = oldestFirst.size(); i < n && totalBytes > targetBytes; i++) {
            if (!tracker.isCurrentGeneration(startGen)) {
                break;
            }
            Map.Entry<K, Long> item = oldestFirst.get(i);
            K key = item.getKey();
            long lastAccess = item.getValue();
            if ((nowNanos - lastAccess) < graceNanos) {
                // Access-ordered map: every subsequent entry is at least as recent.
                break;
            }
            if (activeKeys != null && activeKeys.contains(key)) {
                continue;
            }
            CompletableFuture<V> fut;
            synchronized (cache) {
                fut = cache.get(key);
            }
            if (fut == null) {
                tracker.removeIfUnchanged(key, lastAccess, startGen);
                continue;
            }
            if (!fut.isDone() || fut.isCompletedExceptionally() || fut.isCancelled()) {
                continue;
            }
            V val = completedValueOrNull(fut);
            if (!tracker.matches(key, lastAccess, startGen)) {
                continue;
            }
            boolean removed;
            synchronized (cache) {
                removed = cache.remove(key, fut);
            }
            if (!removed) {
                continue;
            }
            TrackerGeneric.RemoveStatus status =
                    tracker.removeIfUnchanged(key, lastAccess, startGen);
            if (status == TrackerGeneric.RemoveStatus.CLEARED) {
                // SoundBufferLibrary.clear() ran concurrently: never resurrect or discard.
                break;
            }
            if (status == TrackerGeneric.RemoveStatus.RETOUCHED) {
                // Concurrent getCompleteBuffer(key) touched key before we finalized eviction:
                // restore if generation is still current and never discard its OpenAL buffer.
                synchronized (cache) {
                    if (tracker.isCurrentGeneration(startGen)) {
                        cache.putIfAbsent(key, fut);
                    }
                }
                continue;
            }
            if (val != null) {
                int sz = Math.max(0, sizeFn.applyAsInt(val));
                if (validFn.test(val)) {
                    totalBytes = Math.max(0L, totalBytes - sz);
                    evictedBytes += sz;
                    evicted.add(val);
                }
            }
        }
        return new EvictionResult<>(evicted, evictedBytes, totalBytes, startGen);
    }

    private static <V> V completedValueOrNull(CompletableFuture<V> future) {
        if (future == null || !future.isDone() || future.isCompletedExceptionally() || future.isCancelled()) {
            return null;
        }
        try {
            return future.getNow(null);
        } catch (RuntimeException ignored) {
            return null;
        }
    }

    private static Tracker trackerFor(SoundBufferLibrary library) {
        synchronized (TRACKERS) {
            return TRACKERS.computeIfAbsent(library, ignored -> new Tracker());
        }
    }

    private static String formatMiB(long bytes) {
        return String.format(Locale.ROOT, "%.2f", bytes / (double) BYTES_PER_MIB);
    }

    public record EvictionPlan(List<SoundBuffer> evicted, long generation) {}

    record EvictionResult<V>(List<V> evicted, long evictedBytes, long remainingBytes, long generation) {}

    static final class Tracker extends TrackerGeneric<Identifier> {}

    static class TrackerGeneric<K> {
        enum RemoveStatus {
            REMOVED,
            RETOUCHED,
            CLEARED
        }

        private final LinkedHashMap<K, Long> lru = new LinkedHashMap<>(256, 0.75f, true);
        private volatile long generation;

        synchronized void touchNow(K key) {
            lru.put(key, System.nanoTime());
        }

        synchronized void touch(K key, long nowNanos) {
            lru.put(key, nowNanos);
        }

        synchronized void touchIfAbsent(K key, long nowNanos) {
            lru.putIfAbsent(key, nowNanos);
        }

        synchronized void remove(K key) {
            lru.remove(key);
        }

        synchronized boolean matches(K key, long expectedLastAccess, long expectedGen) {
            if (generation != expectedGen) {
                return false;
            }
            Long cur = lru.get(key);
            return cur != null && cur.longValue() == expectedLastAccess;
        }

        synchronized RemoveStatus removeIfUnchanged(K key, long expectedLastAccess, long expectedGen) {
            if (generation != expectedGen) {
                return RemoveStatus.CLEARED;
            }
            Long cur = lru.get(key);
            if (cur == null || cur.longValue() != expectedLastAccess) {
                return RemoveStatus.RETOUCHED;
            }
            lru.remove(key);
            return RemoveStatus.REMOVED;
        }

        long generation() {
            return generation;
        }

        boolean isCurrentGeneration(long expectedGen) {
            return generation == expectedGen;
        }

        synchronized void clear() {
            lru.clear();
            generation++;
        }

        synchronized int size() {
            return lru.size();
        }

        synchronized List<Map.Entry<K, Long>> snapshotOldestFirst() {
            List<Map.Entry<K, Long>> out = new ArrayList<>(lru.size());
            Iterator<Map.Entry<K, Long>> it = lru.entrySet().iterator();
            while (it.hasNext()) {
                Map.Entry<K, Long> e = it.next();
                out.add(Map.entry(e.getKey(), e.getValue()));
            }
            return out;
        }
    }
}
