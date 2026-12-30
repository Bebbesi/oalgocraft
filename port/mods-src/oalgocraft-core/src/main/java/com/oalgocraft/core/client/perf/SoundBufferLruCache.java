package com.oalgocraft.core.client.perf;

import com.mojang.blaze3d.audio.SoundBuffer;
import com.oalgocraft.core.OalgoCraft;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.WeakHashMap;
import java.util.concurrent.CompletableFuture;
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
 * <p>Safety invariants:
 * <ul>
 *   <li>Tracks access order on the client thread whenever {@code getCompleteBuffer} runs.</li>
 *   <li>Never evicts any sound path currently referenced by {@code SoundEngine.instanceToChannel}
 *       or {@code SoundEngine.queuedSounds}.</li>
 *   <li>Never evicts an in-flight/incomplete decode or any buffer accessed within the grace window
 *       (default 60 seconds), guaranteeing no pending {@code Channel.attachStaticBuffer} callback
 *       or live OpenAL source can reference an evicted buffer.</li>
 *   <li>Evicted entries are removed from {@code SoundBufferLibrary.cache} on the client thread and
 *       their OpenAL handles are deleted via {@code SoundBuffer.discardAlBuffer()} exclusively on
 *       {@code SoundEngine.executor} (the OpenAL thread), after {@code ChannelAccess.scheduleTick}
 *       has destroyed stopped sources.</li>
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
        trackerFor(library).touch(location, System.nanoTime());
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

    public static Set<Identifier> collectActivePaths(
            Iterable<SoundInstance> activeInstances, Iterable<SoundInstance> queuedInstances) {
        Set<Identifier> active = new HashSet<>();
        addPaths(active, activeInstances);
        addPaths(active, queuedInstances);
        return active;
    }

    private static void addPaths(Set<Identifier> out, Iterable<SoundInstance> instances) {
        if (instances == null) {
            return;
        }
        for (SoundInstance instance : instances) {
            if (instance == null) {
                continue;
            }
            Sound sound = instance.getSound();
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
        if (!isEnabled() || library == null || cache == null || cache.isEmpty()) {
            return List.of();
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
        return result.evicted();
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
        if (maxBytes <= 0L || tracker == null || cache == null || cache.isEmpty()) {
            return new EvictionResult<>(List.of(), 0L, 0L);
        }
        long totalBytes = 0L;
        for (Map.Entry<K, CompletableFuture<V>> entry : cache.entrySet()) {
            K key = entry.getKey();
            CompletableFuture<V> fut = entry.getValue();
            if (key != null) {
                tracker.touchIfAbsent(key, nowNanos);
            }
            V val = completedValueOrNull(fut);
            if (val != null && validFn.test(val)) {
                totalBytes += Math.max(0, sizeFn.applyAsInt(val));
            }
        }
        if (totalBytes <= maxBytes) {
            return new EvictionResult<>(List.of(), 0L, totalBytes);
        }
        long targetBytes = (long) (maxBytes * HYSTERESIS_TARGET_RATIO);
        List<V> evicted = new ArrayList<>();
        long evictedBytes = 0L;
        List<Map.Entry<K, Long>> oldestFirst = tracker.snapshotOldestFirst();
        for (int i = 0, n = oldestFirst.size(); i < n && totalBytes > targetBytes; i++) {
            Map.Entry<K, Long> item = oldestFirst.get(i);
            K key = item.getKey();
            long lastAccess = item.getValue();
            CompletableFuture<V> fut = cache.get(key);
            if (fut == null) {
                tracker.remove(key);
                continue;
            }
            if ((nowNanos - lastAccess) < graceNanos) {
                // Access-ordered map: every subsequent entry is at least as recent.
                break;
            }
            if (activeKeys != null && activeKeys.contains(key)) {
                continue;
            }
            if (!fut.isDone() || fut.isCompletedExceptionally() || fut.isCancelled()) {
                continue;
            }
            V val = completedValueOrNull(fut);
            cache.remove(key);
            tracker.remove(key);
            if (val != null) {
                int sz = Math.max(0, sizeFn.applyAsInt(val));
                if (validFn.test(val)) {
                    totalBytes = Math.max(0L, totalBytes - sz);
                    evictedBytes += sz;
                    evicted.add(val);
                }
            }
        }
        return new EvictionResult<>(evicted, evictedBytes, totalBytes);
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

    record EvictionResult<V>(List<V> evicted, long evictedBytes, long remainingBytes) {}

    static final class Tracker extends TrackerGeneric<Identifier> {}

    static class TrackerGeneric<K> {
        private final LinkedHashMap<K, Long> lru = new LinkedHashMap<>(256, 0.75f, true);

        synchronized void touch(K key, long nowNanos) {
            lru.put(key, nowNanos);
        }

        synchronized void touchIfAbsent(K key, long nowNanos) {
            lru.putIfAbsent(key, nowNanos);
        }

        synchronized void remove(K key) {
            lru.remove(key);
        }

        synchronized void clear() {
            lru.clear();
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
