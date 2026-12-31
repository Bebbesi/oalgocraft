package com.oalgocraft.core.client.perf;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.client.resources.sounds.Sound;
import net.minecraft.client.resources.sounds.SoundInstance;
import net.minecraft.client.sounds.SoundManager;
import net.minecraft.client.sounds.WeighedSoundEvents;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.valueproviders.ConstantFloat;
import org.junit.jupiter.api.Test;

final class SoundBufferLruCacheTest {
    private static final long MIB = 1024L * 1024L;
    private static final long SEC = 1_000_000_000L;

    private record FakeBuf(String id, int size, boolean valid) {}

    @Test
    void resolvesBudgetAndGraceProperties() {
        assertEquals(64L * MIB, SoundBufferLruCache.resolveMaxBytes(null));
        assertEquals(64L * MIB, SoundBufferLruCache.resolveMaxBytes("  "));
        assertEquals(32L * MIB, SoundBufferLruCache.resolveMaxBytes("32"));
        assertEquals(16L * MIB, SoundBufferLruCache.resolveMaxBytes("4"));
        assertEquals(0L, SoundBufferLruCache.resolveMaxBytes("0"));
        assertEquals(0L, SoundBufferLruCache.resolveMaxBytes("off"));
        assertEquals(0L, SoundBufferLruCache.resolveMaxBytes("false"));
        assertEquals(0L, SoundBufferLruCache.resolveMaxBytes("-8"));
        assertEquals(64L * MIB, SoundBufferLruCache.resolveMaxBytes("invalid"));

        assertEquals(60L * SEC, SoundBufferLruCache.resolveGraceNanos(null));
        assertEquals(10L * SEC, SoundBufferLruCache.resolveGraceNanos("1"));
        assertEquals(90L * SEC, SoundBufferLruCache.resolveGraceNanos("90"));
        assertEquals(60L * SEC, SoundBufferLruCache.resolveGraceNanos("abc"));
    }

    @Test
    void evictsOldestIdleBuffersRespectingHysteresisActiveSetGraceAndIncompleteFutures() {
        var tracker = new SoundBufferLruCache.TrackerGeneric<String>();
        Map<String, CompletableFuture<FakeBuf>> cache = new HashMap<>();

        long t0 = 1_000L * SEC;
        // 5 buffers of 20 MiB each = 100 MiB total; cap = 64 MiB -> target = 51.2 MiB
        cache.put("a_active", CompletableFuture.completedFuture(new FakeBuf("a_active", 20 * 1024 * 1024, true)));
        cache.put("b_old_1", CompletableFuture.completedFuture(new FakeBuf("b_old_1", 20 * 1024 * 1024, true)));
        cache.put("c_inflight", new CompletableFuture<>()); // never completed -> skipped
        cache.put("d_old_2", CompletableFuture.completedFuture(new FakeBuf("d_old_2", 20 * 1024 * 1024, true)));
        cache.put("e_old_3", CompletableFuture.completedFuture(new FakeBuf("e_old_3", 20 * 1024 * 1024, true)));
        cache.put("f_recent", CompletableFuture.completedFuture(new FakeBuf("f_recent", 20 * 1024 * 1024, true)));

        tracker.touch("a_active", t0);
        tracker.touch("b_old_1", t0 + 1 * SEC);
        tracker.touch("c_inflight", t0 + 2 * SEC);
        tracker.touch("d_old_2", t0 + 3 * SEC);
        tracker.touch("e_old_3", t0 + 4 * SEC);
        tracker.touch("f_recent", t0 + 95 * SEC);
        // Re-touch d_old_2 recently so it moves to the MRU tail and must NOT be evicted
        tracker.touch("d_old_2", t0 + 96 * SEC);

        long now = t0 + 100 * SEC;
        long maxBytes = 64L * MIB;
        long graceNanos = 60L * SEC;
        Set<String> active = Set.of("a_active");

        var res = SoundBufferLruCache.collectEvictionsGeneric(
                tracker, cache, active, now, maxBytes, graceNanos, FakeBuf::size, FakeBuf::valid);

        // b_old_1 (20 MiB) and e_old_3 (20 MiB) are eligible old idle entries;
        // remaining drops 100 -> 80 -> 60 -> stops? Wait: 100 - 40 = 60 > 51.2, next entries are within grace (<60s).
        assertEquals(2, res.evicted().size());
        assertEquals("b_old_1", res.evicted().get(0).id());
        assertEquals("e_old_3", res.evicted().get(1).id());
        assertEquals(40L * MIB, res.evictedBytes());
        assertEquals(60L * MIB, res.remainingBytes());

        assertTrue(cache.containsKey("a_active"), "active playing sound must stay pinned");
        assertTrue(cache.containsKey("c_inflight"), "in-flight decode must not be evicted");
        assertTrue(cache.containsKey("d_old_2"), "recently re-touched sound must not be evicted");
        assertTrue(cache.containsKey("f_recent"), "sound within grace window must not be evicted");
        assertFalse(cache.containsKey("b_old_1"));
        assertFalse(cache.containsKey("e_old_3"));
    }

    @Test
    void doesNothingBelowBudgetOrWhenDisabled() {
        var tracker = new SoundBufferLruCache.TrackerGeneric<String>();
        Map<String, CompletableFuture<FakeBuf>> cache = new HashMap<>();
        cache.put("small", CompletableFuture.completedFuture(new FakeBuf("small", 4 * 1024 * 1024, true)));
        tracker.touch("small", 0L);

        var under = SoundBufferLruCache.collectEvictionsGeneric(
                tracker, cache, Set.of(), 120L * SEC, 64L * MIB, 60L * SEC, FakeBuf::size, FakeBuf::valid);
        assertTrue(under.evicted().isEmpty());
        assertEquals(4L * MIB, under.remainingBytes());
        assertTrue(cache.containsKey("small"));

        var disabled = SoundBufferLruCache.collectEvictionsGeneric(
                tracker, cache, Set.of(), 120L * SEC, 0L, 60L * SEC, FakeBuf::size, FakeBuf::valid);
        assertTrue(disabled.evicted().isEmpty());
        assertTrue(cache.containsKey("small"));
    }

    @Test
    void mixinsAreRegisteredClientOnly() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft.mixins.json")) {
            assertNotNull(in, "oalgocraft.mixins.json must be on classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            assertNotNull(client);
            Set<String> names = new HashSet<>();
            for (var el : client) {
                names.add(el.getAsString());
            }
            assertTrue(names.contains("client.AbstractSoundInstanceSoundAccessor"));
            assertTrue(names.contains("client.ChannelAccessLifecycleMixin"));
            assertTrue(names.contains("client.ChannelHandleReleaseMixin"));
            assertTrue(names.contains("client.LibraryLifecycleMixin"));
            assertTrue(names.contains("client.SoundBufferLibraryCacheAccessor"));
            assertTrue(names.contains("client.SoundBufferLibraryLruMixin"));
            assertTrue(names.contains("client.SoundEngineSoundCacheLruMixin"));

            JsonArray common = root.getAsJsonArray("mixins");
            assertNotNull(common);
            Set<String> commonNames = new HashSet<>();
            for (var el : common) {
                commonNames.add(el.getAsString());
            }
            assertFalse(commonNames.contains("client.AbstractSoundInstanceSoundAccessor"));
            assertFalse(commonNames.contains("client.ChannelAccessLifecycleMixin"));
            assertFalse(commonNames.contains("client.ChannelHandleReleaseMixin"));
            assertFalse(commonNames.contains("client.LibraryLifecycleMixin"));
        }
    }

    @Test
    void collectActivePathsSkipsUnresolvedSoundInstancesWithoutAbortingSweep() {
        assertNull(SoundBufferLruCache.resolveSoundOrNull(null));

        Identifier soundLoc = Identifier.fromNamespaceAndPath("minecraft", "mob/cat/meow");
        Sound resolvedSound =
                new Sound(
                        soundLoc,
                        ConstantFloat.of(1.0f),
                        ConstantFloat.of(1.0f),
                        1,
                        Sound.Type.FILE,
                        false,
                        false,
                        16);
        Identifier expectedPath = resolvedSound.getPath();

        SoundInstance unresolvedThrowing = stubSoundInstance(() -> {
            throw new NullPointerException("Not resolved");
        });
        SoundInstance unresolvedNull = stubSoundInstance(() -> null);
        SoundInstance resolved = stubSoundInstance(() -> resolvedSound);

        Map<SoundInstance, Object> activeMap = new HashMap<>();
        activeMap.put(unresolvedNull, Boolean.TRUE);
        activeMap.put(resolved, Boolean.TRUE);

        Map<SoundInstance, Integer> queuedMap = new HashMap<>();
        queuedMap.put(unresolvedThrowing, 42);

        Set<Identifier> paths = SoundBufferLruCache.collectActivePathsFromMaps(activeMap, queuedMap);
        assertNotNull(paths);
        assertEquals(Set.of(expectedPath), paths);
    }

    private static SoundInstance stubSoundInstance(java.util.function.Supplier<Sound> soundSupplier) {
        return new SoundInstance() {
            @Override
            public Identifier getIdentifier() {
                return Identifier.fromNamespaceAndPath("minecraft", "test");
            }

            @Override
            public boolean resolveAndSelectSound(SoundManager soundManager) {
                return false;
            }

            @Override
            public Sound getSound() {
                return soundSupplier.get();
            }

            @Override
            public WeighedSoundEvents getSoundEvent() {
                return null;
            }

            @Override
            public SoundSource getSource() {
                return SoundSource.MASTER;
            }

            @Override
            public boolean isLooping() {
                return false;
            }

            @Override
            public boolean isRelative() {
                return false;
            }

            @Override
            public int getDelay() {
                return 0;
            }

            @Override
            public float getVolume() {
                return 1.0f;
            }

            @Override
            public float getPitch() {
                return 1.0f;
            }

            @Override
            public double getX() {
                return 0.0;
            }

            @Override
            public double getY() {
                return 0.0;
            }

            @Override
            public double getZ() {
                return 0.0;
            }

            @Override
            public Attenuation getAttenuation() {
                return Attenuation.LINEAR;
            }
        };
    }

    @Test
    void concurrentClearIncrementsGenerationAndBlocksStaleEviction() {
        var tracker = new SoundBufferLruCache.TrackerGeneric<String>();
        long gen0 = tracker.generation();
        tracker.touch("s1", 10L);
        assertTrue(tracker.isCurrentGeneration(gen0));
        assertTrue(tracker.matches("s1", 10L, gen0));

        tracker.clear();
        assertFalse(tracker.isCurrentGeneration(gen0));
        assertEquals(gen0 + 1, tracker.generation());
        assertFalse(tracker.matches("s1", 10L, gen0));
        assertEquals(
                SoundBufferLruCache.TrackerGeneric.RemoveStatus.CLEARED,
                tracker.removeIfUnchanged("s1", 10L, gen0));
    }

    @Test
    void concurrentRetouchReportsRetouchedInsteadOfRemoved() {
        var tracker = new SoundBufferLruCache.TrackerGeneric<String>();
        long gen0 = tracker.generation();
        tracker.touch("s1", 100L);
        tracker.touch("s1", 250L);

        assertFalse(tracker.matches("s1", 100L, gen0));
        assertEquals(
                SoundBufferLruCache.TrackerGeneric.RemoveStatus.RETOUCHED,
                tracker.removeIfUnchanged("s1", 100L, gen0));
        assertEquals(1, tracker.size());
        assertEquals(
                SoundBufferLruCache.TrackerGeneric.RemoveStatus.REMOVED,
                tracker.removeIfUnchanged("s1", 250L, gen0));
        assertEquals(0, tracker.size());
    }

    @Test
    void snapshotKeysSafeHandlesSynchronizedMapAndUnwrappedCme() {
        Map<String, Integer> syncMap = Collections.synchronizedMap(new HashMap<>());
        syncMap.put("a", 1);
        syncMap.put("b", 2);
        List<String> snap = SoundBufferLruCache.snapshotKeysSafe(syncMap);
        assertNotNull(snap);
        assertEquals(Set.of("a", "b"), Set.copyOf(snap));

        Map<String, Integer> throwingMap = new HashMap<>() {
            @Override
            public Set<String> keySet() {
                throw new java.util.ConcurrentModificationException("simulated concurrent write");
            }
        };
        throwingMap.put("x", 1);
        assertEquals(null, SoundBufferLruCache.snapshotKeysSafe(throwingMap));
    }

    @Test
    void rslsSynchronizedMapConcurrentStressHasZeroCmeAndZeroDeadlock() throws Exception {
        var tracker = new SoundBufferLruCache.TrackerGeneric<String>();
        // Mirrors RSLS MixinSoundLoader + MixinSoundSystem wrapping both maps in Collections.synchronizedMap.
        Map<String, CompletableFuture<FakeBuf>> cache = Collections.synchronizedMap(new HashMap<>());
        Map<String, Object> activeMap = Collections.synchronizedMap(new HashMap<>());

        AtomicBoolean stop = new AtomicBoolean(false);
        AtomicReference<Throwable> failure = new AtomicReference<>();
        CountDownLatch start = new CountDownLatch(1);
        ExecutorService pool = Executors.newFixedThreadPool(4);
        try {
            // Thread 1 & 2: concurrent SoundBufferLibrary.getCompleteBuffer + instanceToChannel churn
            for (int t = 0; t < 2; t++) {
                final int tid = t;
                pool.submit(() -> {
                    try {
                        start.await();
                        int i = 0;
                        while (!stop.get()) {
                            String key = "sfx_" + tid + "_" + (i++ % 160);
                            tracker.touchNow(key);
                            cache.computeIfAbsent(
                                    key,
                                    k -> CompletableFuture.completedFuture(
                                            new FakeBuf(k, 1024 * 1024, true)));
                            if ((i & 3) == 0) {
                                activeMap.put(key, Boolean.TRUE);
                            } else {
                                activeMap.remove(key);
                            }
                        }
                    } catch (Throwable ex) {
                        failure.compareAndSet(null, ex);
                    }
                });
            }

            // Thread 3: periodic reload clear()
            pool.submit(() -> {
                try {
                    start.await();
                    for (int c = 0; c < 12 && !stop.get(); c++) {
                        Thread.sleep(15);
                        tracker.clear();
                        cache.clear();
                        activeMap.clear();
                    }
                } catch (Throwable ex) {
                    failure.compareAndSet(null, ex);
                }
            });

            // Thread 4: sweeper (SoundEngine.tick on SoundEngineExecutor under RSLS)
            Future<?> sweeper = pool.submit(() -> {
                try {
                    start.await();
                    for (int s = 0; s < 300; s++) {
                        List<String> activeSnap = SoundBufferLruCache.snapshotKeysSafe(activeMap);
                        assertNotNull(activeSnap, "synchronizedMap snapshot must never throw CME");
                        Set<String> activeSet = Set.copyOf(activeSnap);
                        long now = System.nanoTime() + 120L * SEC;
                        SoundBufferLruCache.collectEvictionsGeneric(
                                tracker,
                                cache,
                                activeSet,
                                now,
                                16L * MIB,
                                60L * SEC,
                                FakeBuf::size,
                                FakeBuf::valid);
                    }
                } catch (Throwable ex) {
                    failure.compareAndSet(null, ex);
                } finally {
                    stop.set(true);
                }
            });

            start.countDown();
            sweeper.get(15, TimeUnit.SECONDS);
            stop.set(true);
            pool.shutdown();
            assertTrue(pool.awaitTermination(10, TimeUnit.SECONDS), "pool must terminate without deadlock");
            if (failure.get() != null) {
                throw new AssertionError("Concurrent RSLS stress test failed", failure.get());
            }
        } finally {
            stop.set(true);
            pool.shutdownNow();
        }
    }
}
