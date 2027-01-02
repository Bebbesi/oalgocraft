package com.oalgocraft.mind;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.companion.debug.CompanionDebugEngine;
import com.oalgocraft.mind.companion.debug.OalgoServerLogAppender;
import com.oalgocraft.mind.companion.debug.ServerPerfWatchdog;
import com.oalgocraft.mind.companion.debug.ServerPerfWatchdog.PerfStats;
import com.oalgocraft.mind.perception.OalgoMindLogAppender;
import com.oalgocraft.mind.perception.OalgoMindLogNoiseFilter;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;
import org.apache.logging.log4j.Level;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Unit, differential-equivalence, and concurrency regression tests for Wave 13 Track 8
 * log capture, noise filter Trie/DFA, and zero-alloc ServerPerfWatchdog optimizations.
 */
class DebugAndLogOptimizationTest {
    // Original 8-regex reference implementation for differential verification of normalizeSignature.
    private static final Pattern REF_TS_ISO =
            Pattern.compile("\\b\\d{4}-\\d{2}-\\d{2}[T ]\\d{2}:\\d{2}:\\d{2}(?:[.,]\\d+)?Z?\\b");
    private static final Pattern REF_TS_TIME =
            Pattern.compile("\\b\\d{2}:\\d{2}:\\d{2}(?:[.,]\\d+)?\\b");
    private static final Pattern REF_UUID =
            Pattern.compile("\\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\\b");
    private static final Pattern REF_BLOCKPOS = Pattern.compile("BlockPos\\{[^}]*\\}");
    private static final Pattern REF_COORDS =
            Pattern.compile("\\(\\s*-?\\d+(?:\\.\\d+)?\\s*,\\s*-?\\d+(?:\\.\\d+)?\\s*,\\s*-?\\d+(?:\\.\\d+)?\\s*\\)");
    private static final Pattern REF_THREAD_ID = Pattern.compile("Thread\\[#\\d+,");
    private static final Pattern REF_HEX = Pattern.compile("(?:0x|@)[0-9a-fA-F]{4,}\\b");
    private static final Pattern REF_DIGITS = Pattern.compile("-?\\d+(?:\\.\\d+)?");

    @BeforeEach
    void setUp() {
        MindContext.get().resetForTests();
    }

    @AfterEach
    void tearDown() {
        MindContext.get().resetForTests();
    }

    // -------------------------------------------------------------------------
    // 1. OalgoMindLogNoiseFilter Trie + Aho-Corasick DFA exact fidelity
    // -------------------------------------------------------------------------

    @Test
    void noiseFilterTrieAndAutomatonMatchEveryEdgeCaseAndExactBoundaries() {
        // Exact vs prefix logger boundary checks.
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise("  net.minecraft.client.Minecraft  ", " warn ",
                        "Failed to fetch user properties", null));
        // Non-exact extension of exact-only Minecraft logger must NOT match.
        assertNull(OalgoMindLogNoiseFilter.classifyNoise("net.minecraft.client.MinecraftExtra", "WARN",
                "Failed to fetch user properties", null));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise("MinecraftClient", "WARN",
                "Failed to fetch user properties", null));
        // Exact "minecraft" matches.
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise("Minecraft", "ERROR",
                        "Failed to fetch user properties", "Status 401"));

        // Exact "realms" vs non-matching "realmsclient".
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise("Realms", "WARN",
                        "Couldn't connect to realms", "SignedJWT: 0"));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise("realmsclient", "WARN",
                "Couldn't connect to realms", "SignedJWT: 0"));

        // Signaling exact + slash prefix vs non-matching suffix.
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise("Signaling", "WARN",
                        "Signaling authentication rejected", "status=401"));
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise("Signaling/worker-2", "ERROR",
                        "Signaling authentication rejected", "InvalidCredentialsException"));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise("SignalingService", "WARN",
                "Signaling authentication rejected", "status=401"));

        // Empty/blank logger & empty/blank level semantics preserved.
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise("", "", "Failed to fetch user properties", null));
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise("   ", null, "Failed to fetch Realms feature flags", null));

        // Split-across-message-and-stacktrace Rule 4 & Rule 6 (without concatenating strings).
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise("com.mojang.realmsclient.RealmsClient", "INFO",
                        "Could not authorize you against Realms server: Realms authentication error",
                        "Caused by: invalid SignedJWT token"));
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise("com.mojang.authlib.HttpClient", "ERROR",
                        "Caught InvalidCredentialsException during refresh",
                        "HTTP Status: 401 Unauthorized"));

        // INFO level must NOT match WARN/ERROR-only rules, only Rule 4.
        assertNull(OalgoMindLogNoiseFilter.classifyNoise("Download-1", "INFO",
                "Failed to fetch user properties", "Status: 401"));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise("Download-1", "DEBUG",
                "Failed to fetch user properties", "Status: 401"));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise("Download-1", "TRACE",
                "Failed to fetch user properties", "Status: 401"));

        // OalgoCraft / OalgoMind loggers are NEVER tagged even when thread is Download-1.
        assertTrue(OalgoMindLogNoiseFilter.isOalgoLogger("com.oalgocraft.mind.Core"));
        assertTrue(OalgoMindLogNoiseFilter.isOalgoLogger("oalgomind.http"));
        assertTrue(OalgoMindLogNoiseFilter.isOalgoLogger("oalgocraft.core"));
        assertFalse(OalgoMindLogNoiseFilter.isOalgoLogger("com.mojang.authlib"));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise(
                "com.oalgocraft.mind.Test", "Download-1", "ERROR",
                "Failed to fetch user properties", "InvalidCredentialsException: Status: 401"));

        // Combined logger + thread classification matches via thread when logger is neutral.
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise(
                        "net.minecraft.client.OtherClass", "Download-3", "ERROR",
                        "Failed to fetch user properties", "Status: 401"));
        // Blank thread must NOT act as MASK_EMPTY wildcard when logger is non-matching!
        assertNull(OalgoMindLogNoiseFilter.classifyNoise(
                "mezz.jei.library.load", "   ", "ERROR",
                "Failed to fetch user properties", "Status: 401"));

        // Unexpected failure keywords block Rule 1 when stacktrace is absent, but not when valid stacktrace exists.
        assertNull(OalgoMindLogNoiseFilter.classifyNoise("Download-1", "ERROR",
                "Failed to fetch user properties: OutOfMemoryError", null));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise("Download-1", "ERROR",
                "Failed to fetch user properties: StackOverflowError", null));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise("Download-1", "ERROR",
                "Failed to fetch user properties: ClassCastException", null));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise("Download-1", "ERROR",
                "Failed to fetch user properties: NoSuchMethodError", null));

        // Overlapping Aho-Corasick failure-link backtrack test.
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise("Download-1", "WARN",
                        "failed to failed to fetch user properties", null));
    }

    // -------------------------------------------------------------------------
    // 2. OalgoMindLogAppender.normalizeSignature differential equivalence
    // -------------------------------------------------------------------------

    @Test
    void normalizeSignatureMatchesReferenceRegexImplementationBitForBit() {
        String[] samples = {
                "",
                "   \t\r\n  ",
                "Simple warning without numbers or delimiters",
                "Error at BlockPos{x=1, y=-64, z=200} and BlockPos{a=b} code 99",
                "Unclosed BlockPos{x=1, y=2 without brace",
                "Nested BlockPos{foo BlockPos{bar} tail 42",
                "Found a broken recipe on Thread[#604,JEI-AsyncStart] at (123, -60.5, -232.25): ChemicalStack",
                "Nested parens ((1, 2, 3)) and non-coords (1., 2, 3) and (1, 2, a) and ( 10 , -20 , 30 )",
                "Thread[#12,Netty] and Thread[#abc,bad] and Thread[#99 missing comma",
                "ISO 2026-12-31T23:59:59.123Z and space 2026-01-02 03:04:05,456 and time 08:15:30.5",
                "UUID 12345678-90ab-cdef-1234-567890abcdef and upper AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE",
                "Hex ptr 0x1a2B3c and object@7f4a12e8 and short 0x12 and uppercase 0XABCD",
                "Digits edge cases: -42.5 --5 0-5 123. 123.45.67 foo-9 a - 5",
                "Multiline\r\nwith\t\ttabs   and\nspaces   42",
                "Long message boundary " + "word123 ".repeat(40) + "end",
                "Exact 179 boundary " + "a".repeat(160) + "   z",
                "Exact 180 boundary " + "a".repeat(161) + "   z",
                "Mixed everything 2026-01-02T03:04:05Z 12345678-1234-1234-1234-1234567890ab BlockPos{x=1} (1,2,3) Thread[#7,w] 0xDEAD @BEEF -9.5"
        };

        for (String msg : samples) {
            assertEquals(
                    referenceNormalizeSignature("WARN", Level.WARN.intLevel(), "Mod.Alpha", msg),
                    OalgoMindLogAppender.normalizeSignature("WARN", Level.WARN.intLevel(), "Mod.Alpha", msg),
                    "WARN mismatch for: " + msg
            );
            assertEquals(
                    referenceNormalizeSignature("ERROR", Level.ERROR.intLevel(), "Mod.Beta", msg),
                    OalgoMindLogAppender.normalizeSignature("ERROR", Level.ERROR.intLevel(), "Mod.Beta", msg),
                    "ERROR mismatch for: " + msg
            );
            assertEquals(
                    referenceNormalizeSignature("INFO", Level.INFO.intLevel(), "Mod.Gamma", msg),
                    OalgoMindLogAppender.normalizeSignature("INFO", Level.INFO.intLevel(), "Mod.Gamma", msg),
                    "INFO mismatch for: " + msg
            );
        }
    }

    private static String referenceNormalizeSignature(String levelName, int intLevel, String loggerName, String message) {
        String raw = message != null ? message : "";
        String base;
        if (intLevel <= Level.WARN.intLevel()) {
            base = raw.replace('\r', ' ').replace('\n', ' ');
            base = REF_TS_ISO.matcher(base).replaceAll("<ts>");
            base = REF_TS_TIME.matcher(base).replaceAll("<ts>");
            base = REF_UUID.matcher(base).replaceAll("<uuid>");
            base = REF_BLOCKPOS.matcher(base).replaceAll("BlockPos{*}");
            base = REF_COORDS.matcher(base).replaceAll("(*,*,*)");
            base = REF_THREAD_ID.matcher(base).replaceAll("Thread[#N,");
            base = REF_HEX.matcher(base).replaceAll("<hex>");
            base = REF_DIGITS.matcher(base).replaceAll("#");
            base = refCollapseAndLower(base, 180);
        } else {
            base = refCollapseAndLower(raw, 180);
        }
        return (levelName != null ? levelName : "INFO").toUpperCase(Locale.ROOT)
                + "|" + (loggerName != null ? loggerName : "root").toLowerCase(Locale.ROOT)
                + "|" + base;
    }

    private static String refCollapseAndLower(String input, int maxLen) {
        int len = input.length();
        StringBuilder sb = new StringBuilder(Math.min(len, maxLen));
        boolean pendingSpace = false;
        for (int i = 0; i < len && sb.length() < maxLen; i++) {
            char c = input.charAt(i);
            if (Character.isWhitespace(c)) {
                pendingSpace = !sb.isEmpty();
            } else {
                if (pendingSpace) {
                    sb.append(' ');
                    pendingSpace = false;
                    if (sb.length() >= maxLen) {
                        break;
                    }
                }
                sb.append(Character.toLowerCase(c));
            }
        }
        return sb.toString();
    }

    // -------------------------------------------------------------------------
    // 3. OalgoServerLogAppender ring buffer, binary search, stats & concurrency
    // -------------------------------------------------------------------------

    @Test
    void serverLogAppenderRingBufferBinarySearchStatsAndConcurrency() throws Exception {
        OalgoServerLogAppender appender = new OalgoServerLogAppender(32);

        // INFO/DEBUG and oalgomind.sse are ignored.
        assertNull(appender.record("INFO", "mod.a", "main", "ignored info", null));
        assertNull(appender.record("ERROR", "oalgomind.sse.stream", "main", "ignored sse", null));

        // Wrap around ring buffer multiple times (100 entries in capacity 32).
        for (int i = 1; i <= 100; i++) {
            String lvl = (i % 10 == 0) ? "FATAL" : (i % 3 == 0 ? "ERROR" : "WARN");
            appender.record(lvl, "mod.srv." + (i % 4), "Server thread", "event #" + i, null);
        }

        assertEquals(32, appender.size());
        assertEquals(100L, appender.getLastSeq());
        assertEquals(68L, appender.getDropped());

        // Binary-search cursor queries across wrapped ring.
        List<OalgoServerLogAppender.LogEntry> emptyTail = appender.entriesSince(100L, 10);
        assertTrue(emptyTail.isEmpty());

        List<OalgoServerLogAppender.LogEntry> last5 = appender.entriesSince(95L, 20);
        assertEquals(5, last5.size());
        assertEquals(96L, last5.get(0).seq());
        assertEquals(100L, last5.get(4).seq());

        // Limit clamps to newest matching entries.
        List<OalgoServerLogAppender.LogEntry> clamped = appender.entriesSince(70L, 3);
        assertEquals(3, clamped.size());
        assertEquals(98L, clamped.get(0).seq());
        assertEquals(100L, clamped.get(2).seq());

        // queryRecent filters + case-insensitive search + counts.
        JsonObject recent = appender.queryRecent(80L, 5, "ERROR", "EVENT #9");
        assertTrue(recent.get("ok").getAsBoolean());
        assertEquals(32, recent.get("bufferSize").getAsInt());
        assertEquals(100L, recent.get("lastSeq").getAsLong());
        JsonArray entries = recent.getAsJsonArray("entries");
        assertTrue(entries.size() > 0);
        for (int i = 0; i < entries.size(); i++) {
            String msg = entries.get(i).getAsJsonObject().get("message").getAsString();
            assertTrue(msg.toLowerCase(Locale.ROOT).contains("event #9"));
        }

        // Optimistic-read stats() matches exact in-buffer level counts.
        JsonObject stats = appender.stats();
        assertEquals(32, stats.get("size").getAsInt());
        assertEquals(100L, stats.get("lastSeq").getAsLong());
        assertEquals(68L, stats.get("dropped").getAsLong());
        JsonObject byLevel = stats.getAsJsonObject("byLevel");
        int sumLevels = byLevel.get("WARN").getAsInt()
                + byLevel.get("ERROR").getAsInt()
                + byLevel.get("FATAL").getAsInt();
        assertEquals(32, sumLevels);
        assertTrue(stats.has("lastError"));

        // Concurrent writers + readers stress test (no races, monotonic sequences, bounded size).
        OalgoServerLogAppender concurrent = new OalgoServerLogAppender(64);
        int writers = 4;
        int perWriter = 500;
        ExecutorService pool = Executors.newFixedThreadPool(writers + 2);
        try {
            CountDownLatch start = new CountDownLatch(1);
            List<Future<?>> futures = new ArrayList<>();
            for (int w = 0; w < writers; w++) {
                final int wid = w;
                futures.add(pool.submit(() -> {
                    start.await();
                    for (int i = 0; i < perWriter; i++) {
                        concurrent.record((i & 1) == 0 ? "WARN" : "ERROR",
                                "worker." + wid, "t-" + wid, "msg-" + wid + "-" + i, null);
                    }
                    return null;
                }));
            }
            for (int r = 0; r < 2; r++) {
                futures.add(pool.submit((Callable<Void>) () -> {
                    start.await();
                    for (int i = 0; i < 400; i++) {
                        JsonObject s = concurrent.stats();
                        assertTrue(s.get("size").getAsInt() <= 64);
                        List<OalgoServerLogAppender.LogEntry> es = concurrent.entriesSince(0L, 16);
                        long prev = 0L;
                        for (OalgoServerLogAppender.LogEntry e : es) {
                            assertTrue(e.seq() > prev);
                            prev = e.seq();
                        }
                    }
                    return null;
                }));
            }
            start.countDown();
            for (Future<?> f : futures) {
                f.get(15, TimeUnit.SECONDS);
            }
        } finally {
            pool.shutdownNow();
        }
        assertEquals(writers * perWriter, concurrent.getLastSeq());
        assertEquals(64, concurrent.size());
        assertEquals(writers * perWriter - 64, concurrent.getDropped());
        assertEquals(64, concurrent.clear());
        assertEquals(0, concurrent.size());
    }

    // -------------------------------------------------------------------------
    // 4. OalgoMindLogAppender incremental stats, ring eviction & concurrency
    // -------------------------------------------------------------------------

    @Test
    void mindLogAppenderRingBufferIncrementalStatsCursorAndConcurrency() throws Exception {
        OalgoMindLogAppender appender = new OalgoMindLogAppender(16, true, 0L);

        for (int i = 1; i <= 40; i++) {
            String lvl = switch (i % 5) {
                case 0 -> "FATAL";
                case 1 -> "DEBUG";
                case 2 -> "INFO";
                case 3 -> "WARN";
                default -> "ERROR";
            };
            appender.record(lvl, "logger." + (i % 3), "main", "line-" + i, null);
        }

        assertEquals(16, appender.size());
        assertEquals(40L, appender.getLastSeq());
        assertEquals(24L, appender.getDropped());

        // Unfiltered fast-path pagination: since=0 returns last N; since>0 returns first N after cursor.
        JsonObject tail = appender.queryRecent(0L, 5, null, false, null, null, true, true);
        assertEquals(5, tail.get("count").getAsInt());
        assertTrue(tail.get("hasMore").getAsBoolean());
        assertEquals(36L, tail.getAsJsonArray("entries").get(0).getAsJsonObject().get("seq").getAsLong());
        assertEquals(40L, tail.getAsJsonArray("entries").get(4).getAsJsonObject().get("seq").getAsLong());

        JsonObject page = appender.queryRecent(30L, 4, null, false, null, null, true, true);
        assertEquals(4, page.get("count").getAsInt());
        assertTrue(page.get("hasMore").getAsBoolean());
        assertEquals(31L, page.getAsJsonArray("entries").get(0).getAsJsonObject().get("seq").getAsLong());
        assertEquals(34L, page.getAsJsonArray("entries").get(3).getAsJsonObject().get("seq").getAsLong());
        assertEquals(34L, page.get("nextSince").getAsLong());

        // Incremental stats match ring buffer contents exactly after wraparound eviction.
        JsonObject stats = appender.stats();
        assertEquals(16, stats.get("size").getAsInt());
        assertEquals(25L, stats.get("oldestSeq").getAsLong());
        assertEquals(40L, stats.get("lastSeq").getAsLong());
        JsonObject byLevel = stats.getAsJsonObject("countsByLevel");
        int totalByLevel = byLevel.get("DEBUG").getAsInt()
                + byLevel.get("INFO").getAsInt()
                + byLevel.get("WARN").getAsInt()
                + byLevel.get("ERROR").getAsInt()
                + byLevel.get("FATAL").getAsInt();
        assertEquals(16, totalByLevel);

        JsonArray topLoggers = stats.getAsJsonArray("topLoggers");
        int totalByLogger = 0;
        for (int i = 0; i < topLoggers.size(); i++) {
            totalByLogger += topLoggers.get(i).getAsJsonObject().get("count").getAsInt();
        }
        assertEquals(16, totalByLogger);

        // Concurrent writers + readers with dedupe active.
        OalgoMindLogAppender dedupeApp = new OalgoMindLogAppender(128, false, 5_000L);
        ExecutorService pool = Executors.newFixedThreadPool(6);
        try {
            CountDownLatch start = new CountDownLatch(1);
            List<Future<?>> futures = new ArrayList<>();
            for (int w = 0; w < 4; w++) {
                final int wid = w;
                futures.add(pool.submit(() -> {
                    start.await();
                    for (int i = 0; i < 400; i++) {
                        dedupeApp.record("WARN", "mod.burst." + wid, "Worker-" + wid,
                                "Spam at (" + i + ", 64, " + (-i) + ") code " + i, null);
                    }
                    return null;
                }));
            }
            for (int r = 0; r < 2; r++) {
                futures.add(pool.submit((Callable<Void>) () -> {
                    start.await();
                    for (int i = 0; i < 300; i++) {
                        JsonObject q = dedupeApp.queryRecent(0L, 20, null, false, null, null, true, true);
                        assertTrue(q.get("ok").getAsBoolean());
                        JsonObject s = dedupeApp.stats();
                        assertTrue(s.get("ok").getAsBoolean());
                    }
                    return null;
                }));
            }
            start.countDown();
            for (Future<?> f : futures) {
                f.get(15, TimeUnit.SECONDS);
            }
        } finally {
            pool.shutdownNow();
        }
        assertEquals(1600L, dedupeApp.getTotalCaptured());
        dedupeApp.flushPendingBursts();
        assertTrue(dedupeApp.getTotalSuppressed() > 1500L);
    }

    // -------------------------------------------------------------------------
    // 5. ServerPerfWatchdog zero-alloc rolling stats, cache reuse & concurrency
    // -------------------------------------------------------------------------

    @Test
    void perfWatchdogZeroAllocRollingStatsCacheReuseAndWraparoundAccuracy() throws Exception {
        ServerPerfWatchdog wd = new ServerPerfWatchdog(8);
        assertEquals(0.0, wd.currentMeanMspt(), 1e-9);
        assertEquals(20.0, wd.currentTps(), 1e-9);
        assertEquals(0.0, wd.currentMinMspt(), 1e-9);
        assertEquals(0.0, wd.currentMaxMspt(), 1e-9);
        assertEquals(0, wd.snapshotSamplesMs().length);

        // Record > 3 full windows including an extreme spike that later evicts to test drift & extrema resync.
        wd.recordSampleMs(500.0);
        for (int i = 1; i <= 25; i++) {
            wd.recordSampleMs(10.0 + (i % 5) * 5.0);
        }

        // Compare rolling primitives + cached computeCurrentStats() against reference computeStats(snapshotSamplesMs()).
        double[] snap = wd.snapshotSamplesMs();
        assertEquals(8, snap.length);
        double[] copied = new double[8];
        assertEquals(8, wd.copySamplesMs(copied));
        assertArrayEquals(snap, copied, 1e-9);

        PerfStats expected = ServerPerfWatchdog.computeStats(snap);
        PerfStats actual1 = wd.computeCurrentStats();
        PerfStats actual2 = wd.computeCurrentStats();

        // Repeated call with no intervening ticks returns the exact cached instance (zero allocation).
        assertSame(actual1, actual2);
        assertEquals(expected.sampleCount(), actual1.sampleCount());
        assertEquals(expected.minMspt(), actual1.minMspt(), 1e-9);
        assertEquals(expected.meanMspt(), actual1.meanMspt(), 1e-9);
        assertEquals(expected.p50Mspt(), actual1.p50Mspt(), 1e-9);
        assertEquals(expected.p95Mspt(), actual1.p95Mspt(), 1e-9);
        assertEquals(expected.p99Mspt(), actual1.p99Mspt(), 1e-9);
        assertEquals(expected.maxMspt(), actual1.maxMspt(), 1e-9);
        assertEquals(expected.tps(), actual1.tps(), 1e-9);
        assertEquals(expected.health(), actual1.health());

        // Rolling O(1) getters match exact snapshot stats even after extreme spike eviction.
        assertEquals(expected.meanMspt(), wd.currentMeanMspt(), 1e-6);
        assertEquals(expected.tps(), wd.currentTps(), 1e-6);
        assertEquals(expected.minMspt(), wd.currentMinMspt(), 1e-9);
        assertEquals(expected.maxMspt(), wd.currentMaxMspt(), 1e-9);

        // Concurrent tick writer + snapshot readers.
        ExecutorService pool = Executors.newFixedThreadPool(4);
        try {
            CountDownLatch start = new CountDownLatch(1);
            Future<?> writer = pool.submit(() -> {
                start.await();
                for (int i = 0; i < 5_000; i++) {
                    wd.recordSampleMs(12.0 + (i % 40));
                }
                return null;
            });
            List<Future<?>> readers = new ArrayList<>();
            for (int r = 0; r < 3; r++) {
                readers.add(pool.submit(() -> {
                    start.await();
                    for (int i = 0; i < 1_000; i++) {
                        PerfStats s = wd.computeCurrentStats();
                        assertTrue(s.sampleCount() >= 0 && s.sampleCount() <= 8);
                        assertTrue(s.minMspt() <= s.maxMspt() + 1e-9);
                        assertTrue(wd.currentTps() > 0.0 && wd.currentTps() <= 20.0);
                    }
                    return null;
                }));
            }
            start.countDown();
            writer.get(15, TimeUnit.SECONDS);
            for (Future<?> f : readers) {
                f.get(15, TimeUnit.SECONDS);
            }
        } finally {
            pool.shutdownNow();
        }

        wd.clear();
        assertEquals(0, wd.sampleCount());
        assertEquals(0.0, wd.currentMeanMspt(), 1e-9);
        assertEquals(0.0, wd.currentMinMspt(), 1e-9);
        assertEquals(0.0, wd.currentMaxMspt(), 1e-9);
    }

    // -------------------------------------------------------------------------
    // 6. CompanionDebugEngine null-safe chat command & facade smoke check
    // -------------------------------------------------------------------------

    @Test
    void debugEngineChatCommandNullSafetyAndItalianHint() {
        ServerPerfWatchdog wd = new ServerPerfWatchdog(16);
        wd.recordSampleMs(20.0);
        CompanionDebugEngine engine = new CompanionDebugEngine(wd);

        assertEquals(20.0, engine.serverPerf(null).get("tps").getAsDouble(), 1e-6);
        assertTrue(engine.handleChatDebugCommand(null, "ispeziona blocco").contains("Companion non attivo"));
        assertTrue(engine.handleChatDebugCommand(null, "perf").contains("not in a server level"));
        assertTrue(engine.handleChatDebugCommand(null, "ERRORI recenti").contains("Companion non attivo"));
        assertNotNull(engine.serverPerfChat(null, "it"));
        assertNotNull(engine.serverPerfChat(null, "en"));
    }
}
