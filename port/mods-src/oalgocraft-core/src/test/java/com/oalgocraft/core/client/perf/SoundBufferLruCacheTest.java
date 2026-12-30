package com.oalgocraft.core.client.perf;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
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
            assertTrue(names.contains("client.SoundBufferLibraryCacheAccessor"));
            assertTrue(names.contains("client.SoundBufferLibraryLruMixin"));
            assertTrue(names.contains("client.SoundEngineSoundCacheLruMixin"));
        }
    }
}
