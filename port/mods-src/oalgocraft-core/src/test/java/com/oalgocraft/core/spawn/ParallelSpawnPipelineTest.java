package com.oalgocraft.core.spawn;

import static org.junit.jupiter.api.Assertions.*;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class ParallelSpawnPipelineTest {
    private ParallelSpawnPipeline pipeline;
    private ParallelSpawnMetrics metrics;

    @BeforeEach
    void setUp() {
        this.pipeline = new ParallelSpawnPipeline(4);
        this.metrics = new ParallelSpawnMetrics();
    }

    @AfterEach
    void tearDown() {
        this.pipeline.shutdown();
    }

    @Test
    void preservesShuffledCommitOrderAndServerThreadAffinity() {
        int n = 64;
        List<Integer> shuffledChunks = new ArrayList<>(n);
        for (int i = 0; i < n; i++) {
            shuffledChunks.add(i);
        }
        Collections.reverse(shuffledChunks); // Deterministic non-trivial order.

        Thread serverThread = Thread.currentThread();
        List<Integer> committedOrder = new ArrayList<>(n);
        List<Integer> fallbacks = new ArrayList<>();

        boolean ranParallel = this.pipeline.executeBatch(
                shuffledChunks,
                16,
                true,
                idx -> {
                    // Deliberately stagger earlier indices longer so workers finish out of order.
                    if (idx % 4 == 0) {
                        try {
                            Thread.sleep(2);
                        } catch (InterruptedException ignored) {
                            Thread.currentThread().interrupt();
                        }
                    }
                    return "proposal-" + shuffledChunks.get(idx);
                },
                (chunkId, proposal) -> {
                    assertSame(
                            serverThread,
                            Thread.currentThread(),
                            "Commit MUST execute strictly on the calling (Server) thread");
                    assertEquals("proposal-" + chunkId, proposal);
                    committedOrder.add(chunkId);
                },
                (chunkId, err) -> fallbacks.add(chunkId),
                this.metrics);

        assertTrue(ranParallel);
        assertEquals(shuffledChunks, committedOrder);
        assertTrue(fallbacks.isEmpty());

        ParallelSpawnMetrics.Snapshot snap = this.metrics.snapshot();
        assertEquals(1L, snap.batchesRun());
        assertEquals(0L, snap.batchesBypassed());
        assertEquals(n, snap.chunksEvaluated());
        assertEquals(0L, snap.fallbacks());
    }

    @Test
    void workerExceptionFallsBackOnlyForAffectedChunk() {
        int n = 32;
        List<Integer> chunks = new ArrayList<>(n);
        for (int i = 0; i < n; i++) {
            chunks.add(i);
        }

        List<Integer> committed = new ArrayList<>();
        List<Integer> fallbackChunks = new ArrayList<>();
        List<Throwable> fallbackErrors = new ArrayList<>();

        boolean ranParallel = this.pipeline.executeBatch(
                chunks,
                16,
                true,
                idx -> {
                    if (idx == 7 || idx == 23) {
                        throw new IllegalStateException("simulated mod failure at " + idx);
                    }
                    return idx * 10;
                },
                (chunkId, proposal) -> {
                    assertEquals(chunkId * 10, proposal);
                    committed.add(chunkId);
                },
                (chunkId, err) -> {
                    fallbackChunks.add(chunkId);
                    fallbackErrors.add(err);
                },
                this.metrics);

        assertTrue(ranParallel);
        assertEquals(n - 2, committed.size());
        assertEquals(List.of(7, 23), fallbackChunks);
        assertEquals(2, fallbackErrors.size());
        assertTrue(fallbackErrors.get(0) instanceof IllegalStateException);
        assertTrue(fallbackErrors.get(1) instanceof IllegalStateException);
        assertEquals(2L, this.metrics.snapshot().fallbacks());
    }

    @Test
    void serialCommitEnforcesDynamicMobCapsInChunkOrder() {
        int n = 40;
        List<Integer> chunks = new ArrayList<>(n);
        for (int i = 0; i < n; i++) {
            chunks.add(i);
        }

        final int mobCap = 5;
        AtomicInteger activeMobs = new AtomicInteger(0);
        List<Integer> spawnedFromChunks = new ArrayList<>();

        this.pipeline.executeBatch(
                chunks,
                16,
                true,
                idx -> 1, // every chunk proposes 1 mob
                (chunkId, proposedCount) -> {
                    if (activeMobs.get() < mobCap) {
                        activeMobs.addAndGet(proposedCount);
                        spawnedFromChunks.add(chunkId);
                    }
                },
                (chunkId, err) -> fail("Unexpected fallback for chunk " + chunkId),
                this.metrics);

        assertEquals(mobCap, activeMobs.get());
        assertEquals(List.of(0, 1, 2, 3, 4), spawnedFromChunks);
    }

    @Test
    void killSwitchAndThresholdBypassParallelPool() {
        List<Integer> smallBatch = List.of(1, 2, 3, 4, 5);
        List<Integer> serialCalls = new ArrayList<>();

        boolean ranSmall = this.pipeline.executeBatch(
                smallBatch,
                16,
                true,
                idx -> fail("Proposer must not run below threshold"),
                (c, p) -> fail("Committer must not run below threshold"),
                (c, err) -> {
                    assertNull(err);
                    serialCalls.add(c);
                },
                this.metrics);

        assertFalse(ranSmall);
        assertEquals(smallBatch, serialCalls);

        List<Integer> largeBatch = new ArrayList<>(32);
        for (int i = 0; i < 32; i++) {
            largeBatch.add(i);
        }
        serialCalls.clear();

        boolean ranDisabled = this.pipeline.executeBatch(
                largeBatch,
                16,
                false,
                idx -> fail("Proposer must not run when disabled"),
                (c, p) -> fail("Committer must not run when disabled"),
                (c, err) -> serialCalls.add(c),
                this.metrics);

        assertFalse(ranDisabled);
        assertEquals(largeBatch, serialCalls);
        assertEquals(0L, this.metrics.snapshot().batchesRun());
        assertEquals(2L, this.metrics.snapshot().batchesBypassed());
    }

    @Test
    void playerDistanceAndRespawnExclusionExactBoundaries() {
        assertEquals(
                Double.POSITIVE_INFINITY,
                ParallelSpawnPipeline.nearestPlayerDistSqr(new double[0], 0, 64, 0));

        double[] players = new double[] {0.0, 64.0, 0.0, 100.0, 64.0, 100.0};
        // Exactly 24 blocks away -> distSqr == 576.0 (vanilla requires > 576.0).
        assertEquals(576.0, ParallelSpawnPipeline.nearestPlayerDistSqr(players, 24.0, 64.0, 0.0), 1e-9);
        assertTrue(ParallelSpawnPipeline.nearestPlayerDistSqr(players, 24.5, 64.0, 0.0)
                > ParallelSpawnPipeline.MIN_PLAYER_DIST_SQR);
        assertTrue(ParallelSpawnPipeline.nearestPlayerDistSqr(players, 23.5, 64.0, 0.0)
                < ParallelSpawnPipeline.MIN_PLAYER_DIST_SQR);

        // Respawn exclusion: closerToCenterThan(..., 24.0) uses strict '< 576.0'.
        assertTrue(ParallelSpawnPipeline.isWithinRespawnExclusion(0.5, 64.5, 0.5, 24.49, 64.5, 0.5));
        assertFalse(ParallelSpawnPipeline.isWithinRespawnExclusion(0.5, 64.5, 0.5, 24.5, 64.5, 0.5));
    }

    @Test
    void concurrentStressTest100Batches() {
        final int batches = 100;
        final int chunkCount = 128;
        List<Integer> chunks = new ArrayList<>(chunkCount);
        for (int i = 0; i < chunkCount; i++) {
            chunks.add(i);
        }

        Thread serverThread = Thread.currentThread();
        for (int b = 0; b < batches; b++) {
            final long gameTime = b;
            List<Long> committedHashes = new ArrayList<>(chunkCount);
            boolean ran = this.pipeline.executeBatch(
                    chunks,
                    16,
                    true,
                    idx -> SplitMix64.forChunkCategory(idx, gameTime, 0).nextLong(),
                    (chunkId, hash) -> {
                        assertSame(serverThread, Thread.currentThread());
                        committedHashes.add(hash);
                    },
                    (chunkId, err) -> fail("Unexpected fallback in stress test: " + err),
                    this.metrics);
            assertTrue(ran);
            assertEquals(chunkCount, committedHashes.size());
            // Verify deterministic parity with serial computation.
            for (int i = 0; i < chunkCount; i++) {
                long expected = SplitMix64.forChunkCategory(i, gameTime, 0).nextLong();
                assertEquals(expected, committedHashes.get(i));
            }
        }

        ParallelSpawnMetrics.Snapshot snap = this.metrics.snapshot();
        assertEquals(batches, snap.batchesRun());
        assertEquals((long) batches * chunkCount, snap.chunksEvaluated());
        assertEquals(0L, snap.fallbacks());
        assertTrue(snap.formatSummary().contains("batches=100"));
    }

    @Test
    void spawnProposalMetaPackingAndLengthBoundedDistanceMatchExactly() {
        for (int attempt = 0; attempt < 8; attempt++) {
            for (boolean inChunk : new boolean[] {false, true}) {
                int packed = SpawnProposal.packMeta(attempt, inChunk);
                assertEquals(attempt, SpawnProposal.unpackAttemptIndex(packed));
                assertEquals(inChunk, SpawnProposal.unpackInChunk(packed));
            }
        }
        // Extra trailing coordinates beyond length=3 must be ignored (reusable buffer parity).
        double[] buffer = new double[] {100.0, 64.0, 100.0, 24.5, 64.0, 0.0};
        assertEquals(
                100.0 * 100.0 + 100.0 * 100.0,
                ParallelSpawnPipeline.nearestPlayerDistSqr(buffer, 3, 0.0, 64.0, 0.0),
                1e-9);
        assertEquals(
                24.5 * 24.5,
                ParallelSpawnPipeline.nearestPlayerDistSqr(buffer, 6, 0.0, 64.0, 0.0),
                1e-9);
    }

    @Test
    void activeChunkThresholdAvoidsWakeupsOnCappedOrSmallBatches() {
        assertFalse(ParallelSpawnCoordinator.shouldDispatchParallel(0, 48));
        assertFalse(ParallelSpawnCoordinator.shouldDispatchParallel(47, 48));
        assertTrue(ParallelSpawnCoordinator.shouldDispatchParallel(48, 48));
        assertTrue(ParallelSpawnConfig.DEFAULT_THRESHOLD >= 48);

        // With MIN_ITEMS_PER_SLICE=16, 20 items produces only 1 slice and runs inline without pool wakeup.
        List<Integer> tinyBatch = new ArrayList<>(20);
        for (int i = 0; i < 20; i++) {
            tinyBatch.add(i);
        }
        List<Integer> serial = new ArrayList<>();
        boolean ranParallel = this.pipeline.executeBatch(
                tinyBatch,
                16,
                true,
                idx -> fail("Single-slice batch must not dispatch to worker pool"),
                (c, p) -> fail("Single-slice batch must run fallback inline"),
                (c, err) -> serial.add(c),
                this.metrics);
        assertFalse(ranParallel);
        assertEquals(tinyBatch, serial);
    }

    @Test
    void executeIndexedPreservesOrderIsolatesErrorsAndBypassesBelowThreshold() {
        int n = 48;
        int[] values = new int[n];
        Throwable[] errs = new Throwable[n];
        Thread serverThread = Thread.currentThread();
        List<Integer> committed = new ArrayList<>(n);

        boolean ran = this.pipeline.executeIndexed(
                n,
                16,
                true,
                idx -> {
                    try {
                        if (idx == 5 || idx == 31) {
                            throw new IllegalStateException("idx=" + idx);
                        }
                        values[idx] = idx * 3;
                    } catch (Throwable t) {
                        errs[idx] = t;
                    }
                },
                idx -> {
                    assertSame(serverThread, Thread.currentThread());
                    if (errs[idx] == null) {
                        assertEquals(idx * 3, values[idx]);
                    }
                    committed.add(idx);
                },
                this.metrics);
        assertTrue(ran);
        assertEquals(n, committed.size());
        for (int i = 0; i < n; i++) {
            assertEquals(i, committed.get(i));
        }
        assertInstanceOf(IllegalStateException.class, errs[5]);
        assertInstanceOf(IllegalStateException.class, errs[31]);

        List<Integer> bypassed = new ArrayList<>();
        assertFalse(this.pipeline.executeIndexed(
                8,
                16,
                true,
                idx -> values[idx] = idx + 1,
                idx -> bypassed.add(values[idx]),
                this.metrics));
        assertEquals(List.of(1, 2, 3, 4, 5, 6, 7, 8), bypassed);
    }

    @Test
    void skipCapRecheckDisablesAfterAnySpawnOrFallback() {
        assertTrue(ParallelSpawnCoordinator.shouldSkipCapRecheck(true, 0L, 0L));
        assertFalse(ParallelSpawnCoordinator.shouldSkipCapRecheck(false, 0L, 0L));
        assertFalse(ParallelSpawnCoordinator.shouldSkipCapRecheck(true, 1L, 0L));
        assertFalse(ParallelSpawnCoordinator.shouldSkipCapRecheck(true, 0L, 1L));
        assertFalse(ParallelSpawnCoordinator.shouldSkipCapRecheck(true, 2L, 3L));
    }
}
