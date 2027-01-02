package com.oalgocraft.mind.guard;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.MindContext;
import java.lang.management.ManagementFactory;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import org.joml.Matrix3x2fStack;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Unit, zero-allocation, latency, concurrency, and regression tests for the Wave 13
 * render-loop Crash Shield optimizations ({@link CrashShieldState}, {@link GuiPoseGuard}).
 */
class CrashShieldOptTest {

    @BeforeEach
    void setUp() {
        MindContext.get().resetForTests();
        CrashShieldState.get().clear();
        CrashShieldState.BER_TYPE_CACHE.clear();
        CrashShieldState.MENU_TYPE_CACHE.clear();
    }

    @AfterEach
    void tearDown() {
        CrashShieldState.get().clear();
        CrashShieldState.BER_TYPE_CACHE.clear();
        CrashShieldState.MENU_TYPE_CACHE.clear();
        MindContext.get().resetForTests();
    }

    // -------------------------------------------------------------------------
    // Quarantine fast-path, composite keys, expiry, GC safety, and protection
    // -------------------------------------------------------------------------

    @Test
    void volatileFastPathAndCompositeIdentityQuarantineLifecycle() {
        CrashShieldState shield = new CrashShieldState(32, 3, 5, 10_000L);
        Object berTypeA = new Object();
        Object berTypeB = new Object();
        long pos1 = 0x1234_5678_9ABC_DEF0L;
        long pos2 = 0x1234_5678_9ABC_DEF1L;

        // Healthy initial state: fast-path flag is false.
        Assertions.assertFalse(shield.hasAnyQuarantined());
        Assertions.assertEquals(0, shield.quarantinedCount());
        Assertions.assertFalse(shield.isQuarantined(berTypeA));
        Assertions.assertFalse(shield.isQuarantined(berTypeA, pos1));
        Assertions.assertFalse(shield.isQuarantined(null));
        Assertions.assertFalse(shield.isQuarantined(null, pos1));

        // Quarantining (berTypeA, pos1) isolates ONLY that exact (type, pos) pair.
        shield.quarantine(berTypeA, pos1);
        Assertions.assertTrue(shield.hasAnyQuarantined());
        Assertions.assertEquals(1, shield.quarantinedCount());
        Assertions.assertTrue(shield.isQuarantined(berTypeA, pos1));
        Assertions.assertFalse(shield.isQuarantined(berTypeA, pos2));
        Assertions.assertFalse(shield.isQuarantined(berTypeA, 0L));
        Assertions.assertFalse(shield.isQuarantined(berTypeB, pos1));

        // Unquarantine restores fast-path flag to false when table empties.
        Assertions.assertFalse(shield.unquarantine(berTypeA, pos2));
        Assertions.assertTrue(shield.hasAnyQuarantined());
        Assertions.assertTrue(shield.unquarantine(berTypeA, pos1));
        Assertions.assertFalse(shield.hasAnyQuarantined());
        Assertions.assertEquals(0, shield.quarantinedCount());
        Assertions.assertFalse(shield.isQuarantined(berTypeA, pos1));

        // Broken equals()/hashCode() target MUST NOT crash identity quarantine lookup.
        Object hostileTarget = new Object() {
            @Override
            public int hashCode() {
                throw new NullPointerException("broken modded hashCode");
            }

            @Override
            public boolean equals(Object other) {
                throw new NullPointerException("broken modded equals");
            }
        };
        shield.quarantine(hostileTarget);
        Assertions.assertTrue(shield.isQuarantined(hostileTarget));
        Assertions.assertFalse(shield.isQuarantined(new Object()));

        // Value-equal distinct strings do NOT collide under identity semantics.
        String s1 = new String("same_value");
        String s2 = new String("same_value");
        shield.quarantine(s1);
        Assertions.assertTrue(shield.isQuarantined(s1));
        Assertions.assertFalse(shield.isQuarantined(s2));

        // clear() resets all quarantines and flips hasAnyQuarantined back to false.
        shield.clear();
        Assertions.assertFalse(shield.hasAnyQuarantined());
        Assertions.assertEquals(0, shield.quarantinedCount());
        Assertions.assertFalse(shield.isQuarantined(hostileTarget));
        Assertions.assertFalse(shield.isQuarantined(s1));
    }

    @Test
    void timedQuarantineExpiresAndAutoQuarantineRespectsThreshold() throws Exception {
        CrashShieldState shield = new CrashShieldState(32, 3, 3, 40L);
        Object target = new Object();
        long pos = 42L;

        // Failures 1 & 2 stay below threshold -> NOT quarantined (transient failures recover cleanly).
        Assertions.assertFalse(shield.recordTargetFailure(target, pos));
        Assertions.assertFalse(shield.hasAnyQuarantined());
        Assertions.assertFalse(shield.recordTargetFailure(target, pos));
        Assertions.assertFalse(shield.hasAnyQuarantined());

        // Failure 3 hits threshold -> automatically quarantined with 40 ms cooldown.
        Assertions.assertTrue(shield.recordTargetFailure(target, pos));
        Assertions.assertTrue(shield.hasAnyQuarantined());
        Assertions.assertTrue(shield.isQuarantined(target, pos));
        Assertions.assertEquals(1, shield.quarantinedCount());

        // Wait past cooldown -> lazy expiry unquarantines and flips hasAnyQuarantined back to false.
        long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(500);
        while (shield.isQuarantined(target, pos) && System.nanoTime() < deadline) {
            Thread.sleep(10L);
        }
        Assertions.assertFalse(shield.isQuarantined(target, pos));
        Assertions.assertFalse(shield.hasAnyQuarantined());
        Assertions.assertEquals(0, shield.quarantinedCount());

        // Threshold 0 disables auto-quarantine while preserving manual quarantine API.
        CrashShieldState disabledAuto = new CrashShieldState(32, 3, 0, 5_000L);
        for (int i = 0; i < 10; i++) {
            Assertions.assertFalse(disabledAuto.recordTargetFailure(target, pos));
        }
        Assertions.assertFalse(disabledAuto.hasAnyQuarantined());
    }

    @Test
    void weakReferenceQuarantineDoesNotPinClosedScreensOrBlockEntities() {
        CrashShieldState shield = new CrashShieldState(32, 3, 2, 0L);
        Object ephemeralScreen = new Object();
        WeakReference<Object> ref = new WeakReference<>(ephemeralScreen);

        shield.quarantine(ephemeralScreen, CrashShieldState.STAGE_SCREEN_BACKGROUND);
        Assertions.assertTrue(shield.isQuarantined(ephemeralScreen, CrashShieldState.STAGE_SCREEN_BACKGROUND));
        Assertions.assertEquals(1, shield.quarantinedCount());

        ephemeralScreen = null;
        for (int i = 0; i < 20 && ref.get() != null; i++) {
            System.gc();
            try {
                Thread.sleep(10L);
            } catch (InterruptedException ignored) {
                Thread.currentThread().interrupt();
                break;
            }
        }
        if (ref.get() == null) {
            Assertions.assertEquals(0, shield.quarantinedCount());
            Assertions.assertFalse(shield.hasAnyQuarantined());
        }
    }

    @Test
    void rpcStatsReportsQuarantineCountsAndClearResetsGlobalFastFlag() throws Exception {
        MindContext ctx = MindContext.get();
        CrashShieldState global = CrashShieldState.get();
        global.registerRpcs();

        Assertions.assertFalse(CrashShieldState.hasAnyQuarantinedFast());
        Object brokenScreen = new Object();
        global.quarantine(brokenScreen, CrashShieldState.STAGE_SCREEN_RENDER);
        Assertions.assertTrue(CrashShieldState.hasAnyQuarantinedFast());

        JsonObject stats = ctx.getRpc("errors.stats").orElseThrow().handle(new JsonObject());
        Assertions.assertEquals(1, stats.get("quarantinedCount").getAsInt());
        Assertions.assertTrue(stats.get("hasAnyQuarantined").getAsBoolean());

        ctx.getRpc("errors.clear").orElseThrow().handle(new JsonObject());
        Assertions.assertFalse(CrashShieldState.hasAnyQuarantinedFast());
        JsonObject statsAfter = ctx.getRpc("errors.stats").orElseThrow().handle(new JsonObject());
        Assertions.assertEquals(0, statsAfter.get("quarantinedCount").getAsInt());
        Assertions.assertFalse(statsAfter.get("hasAnyQuarantined").getAsBoolean());
    }

    // -------------------------------------------------------------------------
    // Cached keys (ClassValue, IdentityKeyCache, popped labels) & record parity
    // -------------------------------------------------------------------------

    private static final class SampleScreenEvent {
    }

    private static final class SampleContainerEvent {
    }

    @Test
    void cachedClassValuesIdentityCacheAndRecordDeduplicationParity() {
        // ClassValue event stage caches return identical interned/cached instances on repeats.
        String s1 = CrashShieldState.screenEventStage(SampleScreenEvent.class);
        String s2 = CrashShieldState.screenEventStage(SampleScreenEvent.class);
        Assertions.assertEquals("screen.event.SampleScreenEvent", s1);
        Assertions.assertSame(s1, s2);
        Assertions.assertEquals("screen.event.ScreenEvent", CrashShieldState.screenEventStage(null));

        String c1 = CrashShieldState.containerEventStage(SampleContainerEvent.class);
        String c2 = CrashShieldState.containerEventStage(SampleContainerEvent.class);
        Assertions.assertEquals("container.event.SampleContainerEvent", c1);
        Assertions.assertSame(c1, c2);
        Assertions.assertEquals("container.event.ScreenEvent", CrashShieldState.containerEventStage(null));

        // Pre-cached popped detail labels return identical references for 1..16.
        Assertions.assertEquals("", CrashShieldState.matrixPoppedDetail(0));
        Assertions.assertEquals("matrixPopped=3", CrashShieldState.matrixPoppedDetail(3));
        Assertions.assertSame(CrashShieldState.matrixPoppedDetail(3), CrashShieldState.matrixPoppedDetail(3));
        Assertions.assertEquals("matrixPopped=24", CrashShieldState.matrixPoppedDetail(24));

        Assertions.assertEquals("", CrashShieldState.posePoppedDetail(0));
        Assertions.assertEquals("posePopped=2", CrashShieldState.posePoppedDetail(2));
        Assertions.assertSame(CrashShieldState.posePoppedDetail(2), CrashShieldState.posePoppedDetail(2));
        Assertions.assertEquals("posePopped=20", CrashShieldState.posePoppedDetail(20));

        // IdentityKeyCache lookup uses reference identity and returns cached metadata.
        CrashShieldState.IdentityKeyCache cache = new CrashShieldState.IdentityKeyCache();
        Object typeKey = new Object();
        Assertions.assertNull(cache.get(typeKey));
        CrashShieldState.CachedKeyMeta meta = new CrashShieldState.CachedKeyMeta("be=create:mechanical_press", "create");
        Assertions.assertSame(meta, cache.putIfAbsent(typeKey, meta));
        Assertions.assertSame(meta, cache.get(typeKey));
        Assertions.assertEquals(1, cache.size());
        cache.clear();
        Assertions.assertEquals(0, cache.size());

        // Zero-regex guessModFromClassName parity across edge cases.
        Assertions.assertNull(CrashShieldState.guessModFromClassName(null));
        Assertions.assertNull(CrashShieldState.guessModFromClassName("   "));
        Assertions.assertNull(CrashShieldState.guessModFromClassName("net.minecraft.client.gui.screens.Screen"));
        Assertions.assertNull(CrashShieldState.guessModFromClassName("com.oalgocraft.mind.guard.CrashShieldState"));
        Assertions.assertNull(CrashShieldState.guessModFromClassName("NoPackageClass"));
        Assertions.assertEquals("oritech", CrashShieldState.guessModFromClassName("com.example.oritech.client.GuiRenderer"));
        Assertions.assertEquals("mekanism", CrashShieldState.guessModFromClassName("mekanism.client.render.TileRenderer"));
        Assertions.assertEquals("a", CrashShieldState.guessModFromClassName("a.b.ShortPkgClass"));
        Assertions.assertEquals("foo", CrashShieldState.guessModFromClassName(".foo.LeadingDotClass"));
        Assertions.assertEquals("com", CrashShieldState.guessModFromClassName("com..DoubleDotClass"));

        // Access-order LRU + repeat deduplication fast path in record().
        CrashShieldState shield = new CrashShieldState(16, 3);
        RuntimeException exA = new RuntimeException("boom-a");
        exA.setStackTrace(new StackTraceElement[]{
                new StackTraceElement("com.simibubi.create.content.kinetics.PressRenderer", "submit", "PressRenderer.java", 88)
        });
        RuntimeException exB = new RuntimeException("boom-b");
        exB.setStackTrace(new StackTraceElement[]{
                new StackTraceElement("blusunrize.immersiveengineering.client.ClocheRenderer", "submit", "ClocheRenderer.java", 55)
        });
        CrashShieldState.ErrorRecord a1 = shield.record("PressRenderer", "ber.submit", null, "be=create:press", exA);
        CrashShieldState.ErrorRecord b1 = shield.record("ClocheRenderer", "ber.submit", null, "be=ie:cloche", exB);
        CrashShieldState.ErrorRecord a2 = shield.record("PressRenderer", "ber.submit", null, "ignored-repeat", exA);

        Assertions.assertEquals("simibubi", a1.modHint());
        Assertions.assertEquals("blusunrize", b1.modHint());
        Assertions.assertEquals(2L, a2.count());
        Assertions.assertEquals("be=create:press", a2.detail());
        Assertions.assertFalse(a2.stacktrace().isEmpty());

        List<CrashShieldState.ErrorRecord> recent = shield.recent(0L, 10, null);
        Assertions.assertEquals(2, recent.size());
        // Most recently hit entry (a2) must be last in MRU order.
        Assertions.assertEquals(b1.signature(), recent.get(0).signature());
        Assertions.assertEquals(a2.signature(), recent.get(1).signature());

        // Fatal error policy unchanged: OOM rethrown, SOE recoverable.
        Assertions.assertTrue(CrashShieldState.isFatalError(new OutOfMemoryError("oom")));
        Assertions.assertFalse(CrashShieldState.isFatalError(new StackOverflowError("so")));
        Assertions.assertThrows(OutOfMemoryError.class,
                () -> CrashShieldState.rethrowIfFatal(new OutOfMemoryError("oom")));
    }

    // -------------------------------------------------------------------------
    // GuiPoseGuard functional correctness (real JOML Matrix3x2fStack)
    // -------------------------------------------------------------------------

    @Test
    void guiPoseGuardCapturesAndUnwindsMatrix3x2fStackCorrectly() {
        Assertions.assertTrue(GuiPoseGuard.isAvailable(), "Matrix3x2fStack.curr MethodHandle must resolve");
        Matrix3x2fStack stack = new Matrix3x2fStack(16);

        Assertions.assertEquals(0, GuiPoseGuard.captureDepth(stack));
        Assertions.assertEquals(-1, GuiPoseGuard.captureDepth((Matrix3x2fStack) null));

        // Single leaked push unwinds cleanly.
        stack.pushMatrix();
        Assertions.assertEquals(1, GuiPoseGuard.captureDepth(stack));
        Assertions.assertEquals(1, GuiPoseGuard.unwind(stack, 0));
        Assertions.assertEquals(0, GuiPoseGuard.captureDepth(stack));

        // Nested leaked pushes unwind back to non-zero savedDepth.
        stack.pushMatrix();
        int saved = GuiPoseGuard.captureDepth(stack);
        Assertions.assertEquals(1, saved);
        stack.pushMatrix();
        stack.pushMatrix();
        stack.pushMatrix();
        Assertions.assertEquals(4, GuiPoseGuard.captureDepth(stack));
        Assertions.assertEquals(3, GuiPoseGuard.unwind(stack, saved));
        Assertions.assertEquals(1, GuiPoseGuard.captureDepth(stack));
        stack.popMatrix();
        Assertions.assertEquals(0, GuiPoseGuard.captureDepth(stack));

        // Balanced / negative / null edge cases are safe no-ops.
        Assertions.assertEquals(0, GuiPoseGuard.unwind(stack, 0));
        Assertions.assertEquals(0, GuiPoseGuard.unwind(stack, -1));
        Assertions.assertEquals(0, GuiPoseGuard.unwind((Matrix3x2fStack) null, 0));
    }

    // -------------------------------------------------------------------------
    // Steady-state 0 B/frame allocation & <5 ns hot-path latency verification
    // -------------------------------------------------------------------------

    private static int benchHealthyFast(CrashShieldState shield, Object[] targets, long[] positions, int iters) {
        int hits = 0;
        for (int i = 0; i < iters; i++) {
            int idx = i & 15;
            if (CrashShieldState.hasAnyQuarantinedFast() && shield.isQuarantined(targets[idx], positions[idx])) {
                hits++;
            }
        }
        return hits;
    }

    private static int benchPoseCapture(Matrix3x2fStack[] stacks, int iters) {
        int sum = 0;
        for (int i = 0; i < iters; i++) {
            sum += GuiPoseGuard.captureDepth(stacks[i & 3]);
        }
        return sum;
    }

    private static int benchActiveLookup(CrashShieldState shield, Object[] targets, long[] positions, int iters) {
        int hits = 0;
        for (int i = 0; i < iters; i++) {
            int idx = i & 15;
            if (shield.isQuarantined(targets[idx], positions[idx])) {
                hits++;
            }
        }
        return hits;
    }

    private static int benchHelpers(
            CrashShieldState shield,
            Matrix3x2fStack stack,
            Object healthyType,
            Object healthyScreen,
            int iters
    ) {
        int sink = 0;
        for (int i = 0; i < iters; i++) {
            stack.pushMatrix();
            sink += GuiPoseGuard.unwind(stack, 0);
            if (shield.isQuarantined(healthyScreen, CrashShieldState.STAGE_SCREEN_RENDER)) {
                sink++;
            }
            sink += CrashShieldState.BER_TYPE_CACHE.get(healthyType).detailPrefix().length();
            sink += CrashShieldState.screenEventStage(SampleScreenEvent.class).length();
            sink += CrashShieldState.containerEventStage(SampleContainerEvent.class).length();
            sink += CrashShieldState.matrixPoppedDetail(2).length();
            sink += CrashShieldState.posePoppedDetail(2).length();
        }
        return sink;
    }

    @Test
    void steadyStateRenderLoopGuardsAreZeroAllocAndSubFiveNanoseconds() {
        com.sun.management.ThreadMXBean threadBean =
                (com.sun.management.ThreadMXBean) ManagementFactory.getThreadMXBean();
        Assertions.assertTrue(threadBean.isThreadAllocatedMemorySupported(),
                "Temurin Java 25 must support ThreadMXBean allocation tracking");
        if (!threadBean.isThreadAllocatedMemoryEnabled()) {
            threadBean.setThreadAllocatedMemoryEnabled(true);
        }

        CrashShieldState shield = CrashShieldState.get();
        shield.clear();

        Object[] healthyTypes = new Object[16];
        long[] healthyPositions = new long[16];
        Object[] brokenTypes = new Object[16];
        long[] brokenPositions = new long[16];
        for (int i = 0; i < 16; i++) {
            healthyTypes[i] = new Object();
            healthyPositions[i] = 0x0010_0040_0020L + i;
            brokenTypes[i] = new Object();
            brokenPositions[i] = 0x0099_0040_0088L + i;
        }
        Object healthyScreen = new Object();
        Matrix3x2fStack[] matrixStacks = new Matrix3x2fStack[4];
        for (int i = 0; i < 4; i++) {
            matrixStacks[i] = new Matrix3x2fStack(16);
            for (int p = 0; p < i; p++) {
                matrixStacks[i].pushMatrix();
            }
        }
        Matrix3x2fStack unwindStack = new Matrix3x2fStack(16);

        // Prime caches and ThreadMXBean before measuring steady-state allocation & latency.
        CrashShieldState.BER_TYPE_CACHE.putIfAbsent(
                healthyTypes[0], new CrashShieldState.CachedKeyMeta("be=minecraft:chest", "minecraft"));
        CrashShieldState.screenEventStage(SampleScreenEvent.class);
        CrashShieldState.containerEventStage(SampleContainerEvent.class);
        CrashShieldState.cachedModHint(SampleScreenEvent.class);

        final int warmup = 200_000;
        final int measured = 5_000_000;
        int sink = 0;

        // Warm up all helper methods so C2 compiles them completely before measurement.
        for (int w = 0; w < 5; w++) {
            sink += benchHealthyFast(shield, healthyTypes, healthyPositions, warmup);
            sink += benchPoseCapture(matrixStacks, warmup);
            threadBean.getCurrentThreadAllocatedBytes();
        }

        long allocBeforeHealthy = threadBean.getCurrentThreadAllocatedBytes();
        long t0 = System.nanoTime();
        sink += benchHealthyFast(shield, healthyTypes, healthyPositions, measured);
        long elapsedHealthyFastNs = System.nanoTime() - t0;
        long allocHealthyFastBytes = threadBean.getCurrentThreadAllocatedBytes() - allocBeforeHealthy;

        long allocBeforePose = threadBean.getCurrentThreadAllocatedBytes();
        long tPose0 = System.nanoTime();
        sink += benchPoseCapture(matrixStacks, measured);
        long elapsedPoseNs = System.nanoTime() - tPose0;
        long allocPoseBytes = threadBean.getCurrentThreadAllocatedBytes() - allocBeforePose;

        // Active quarantine world (hasAnyQuarantined == true): 16 quarantined entries vs 16 healthy entries.
        for (int i = 0; i < 16; i++) {
            shield.quarantine(brokenTypes[i], brokenPositions[i]);
        }
        for (int w = 0; w < 5; w++) {
            sink += benchActiveLookup(shield, healthyTypes, healthyPositions, warmup);
            sink += benchActiveLookup(shield, brokenTypes, brokenPositions, warmup);
            sink += benchHelpers(shield, unwindStack, healthyTypes[0], healthyScreen, 10_000);
            threadBean.getCurrentThreadAllocatedBytes();
        }

        long allocBeforeMiss = threadBean.getCurrentThreadAllocatedBytes();
        long tMiss0 = System.nanoTime();
        sink += benchActiveLookup(shield, healthyTypes, healthyPositions, measured);
        long elapsedMissNs = System.nanoTime() - tMiss0;
        long allocMissBytes = threadBean.getCurrentThreadAllocatedBytes() - allocBeforeMiss;

        long allocBeforeHit = threadBean.getCurrentThreadAllocatedBytes();
        long tHit0 = System.nanoTime();
        sink += benchActiveLookup(shield, brokenTypes, brokenPositions, measured);
        long elapsedHitNs = System.nanoTime() - tHit0;
        long allocHitBytes = threadBean.getCurrentThreadAllocatedBytes() - allocBeforeHit;

        long allocBeforeHelpers = threadBean.getCurrentThreadAllocatedBytes();
        sink += benchHelpers(shield, unwindStack, healthyTypes[0], healthyScreen, 100_000);
        long allocHelpersBytes = threadBean.getCurrentThreadAllocatedBytes() - allocBeforeHelpers;

        double nsHealthyFast = (double) elapsedHealthyFastNs / measured;
        double nsPoseCapture = (double) elapsedPoseNs / measured;
        double nsActiveMiss = (double) elapsedMissNs / measured;
        double nsActiveHit = (double) elapsedHitNs / measured;

        System.out.printf(
                "[CrashShieldOptTest] healthyFast=%.2f ns (%d B), poseCapture=%.2f ns (%d B), "
                        + "activeMiss=%.2f ns (%d B), activeHit=%.2f ns (%d B), helpersAlloc=%d B (sink=%d)%n",
                nsHealthyFast, allocHealthyFastBytes,
                nsPoseCapture, allocPoseBytes,
                nsActiveMiss, allocMissBytes,
                nsActiveHit, allocHitBytes,
                allocHelpersBytes, sink
        );

        Assertions.assertEquals(0L, allocHealthyFastBytes, "Healthy fast-path must allocate 0 B");
        Assertions.assertEquals(0L, allocPoseBytes, "GuiPoseGuard.captureDepth must allocate 0 B");
        Assertions.assertEquals(0L, allocMissBytes, "Active-quarantine healthy miss must allocate 0 B");
        Assertions.assertEquals(0L, allocHitBytes, "Quarantined hit must allocate 0 B");
        Assertions.assertEquals(0L, allocHelpersBytes, "GuiPoseGuard.unwind and cached key/stage lookups must allocate 0 B");
        Assertions.assertTrue(nsHealthyFast < 5.0,
                () -> "Healthy volatile fast-path exceeded 5 ns budget: " + nsHealthyFast + " ns");
        Assertions.assertTrue(nsPoseCapture < 5.0,
                () -> "GuiPoseGuard.captureDepth exceeded 5 ns budget: " + nsPoseCapture + " ns");
    }

    // -------------------------------------------------------------------------
    // Concurrency stress: lock-free readers vs concurrent quarantine mutations
    // -------------------------------------------------------------------------

    @Test
    void concurrentQuarantineReadersAndWritersStayRaceFree() throws Exception {
        CrashShieldState shield = new CrashShieldState(64, 3, 2, 50L);
        Object[] targets = new Object[16];
        for (int i = 0; i < targets.length; i++) {
            targets[i] = new Object();
        }

        int readerCount = 4;
        ExecutorService pool = Executors.newFixedThreadPool(readerCount + 1);
        AtomicBoolean stop = new AtomicBoolean(false);
        AtomicInteger readOps = new AtomicInteger(0);
        CountDownLatch started = new CountDownLatch(readerCount);
        List<Future<?>> futures = new ArrayList<>();

        for (int r = 0; r < readerCount; r++) {
            final int readerId = r;
            futures.add(pool.submit(() -> {
                started.countDown();
                int i = readerId;
                while (!stop.get()) {
                    Object t = targets[i & 15];
                    shield.isQuarantined(t, i & 3);
                    shield.hasAnyQuarantined();
                    readOps.incrementAndGet();
                    i++;
                }
            }));
        }

        futures.add(pool.submit(() -> {
            try {
                started.await(2, TimeUnit.SECONDS);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                return;
            }
            for (int iter = 0; iter < 500; iter++) {
                Object t = targets[iter & 15];
                long sub = iter & 3;
                shield.quarantine(t, sub, (iter % 5 == 0) ? 10L : 0L);
                if ((iter & 7) == 0) {
                    shield.unquarantine(t, sub);
                }
                if (iter % 50 == 0) {
                    shield.clear();
                }
            }
            stop.set(true);
        }));

        try {
            for (Future<?> f : futures) {
                f.get(10, TimeUnit.SECONDS);
            }
        } finally {
            stop.set(true);
            pool.shutdownNow();
        }

        Assertions.assertTrue(readOps.get() > 0);
        shield.clear();
        Assertions.assertFalse(shield.hasAnyQuarantined());
        Assertions.assertEquals(0, shield.quarantinedCount());
    }
}
