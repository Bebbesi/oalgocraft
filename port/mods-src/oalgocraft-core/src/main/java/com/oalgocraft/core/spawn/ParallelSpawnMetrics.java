package com.oalgocraft.core.spawn;

import java.util.Locale;
import java.util.concurrent.atomic.LongAdder;

/**
 * Lock-free runtime telemetry counters for parallel natural spawning.
 */
public final class ParallelSpawnMetrics {
    private static final ParallelSpawnMetrics GLOBAL = new ParallelSpawnMetrics();

    private final LongAdder batchesRun = new LongAdder();
    private final LongAdder batchesBypassed = new LongAdder();
    private final LongAdder chunksEvaluated = new LongAdder();
    private final LongAdder categoryPairsEvaluated = new LongAdder();
    private final LongAdder categoryPairsPruned = new LongAdder();
    private final LongAdder proposalsGenerated = new LongAdder();
    private final LongAdder proposalsCommitted = new LongAdder();
    private final LongAdder fallbacks = new LongAdder();
    private final LongAdder proposeNanosTotal = new LongAdder();
    private final LongAdder commitNanosTotal = new LongAdder();

    public static ParallelSpawnMetrics global() {
        return GLOBAL;
    }

    public void recordBatchRun(int chunkCount, long proposeNanos, long commitNanos) {
        this.batchesRun.increment();
        this.chunksEvaluated.add(chunkCount);
        this.proposeNanosTotal.add(proposeNanos);
        this.commitNanosTotal.add(commitNanos);
    }

    public void recordBatchBypassed() {
        this.batchesBypassed.increment();
    }

    public void addCategoryPairsEvaluated(long count) {
        this.categoryPairsEvaluated.add(count);
    }

    public void addCategoryPairsPruned(long count) {
        this.categoryPairsPruned.add(count);
    }

    public void addProposalsGenerated(long count) {
        this.proposalsGenerated.add(count);
    }

    public void addProposalsCommitted(long count) {
        this.proposalsCommitted.add(count);
    }

    public void incrementFallbacks() {
        this.fallbacks.increment();
    }

    public Snapshot snapshot() {
        return new Snapshot(
                this.batchesRun.sum(),
                this.batchesBypassed.sum(),
                this.chunksEvaluated.sum(),
                this.categoryPairsEvaluated.sum(),
                this.categoryPairsPruned.sum(),
                this.proposalsGenerated.sum(),
                this.proposalsCommitted.sum(),
                this.fallbacks.sum(),
                this.proposeNanosTotal.sum(),
                this.commitNanosTotal.sum());
    }

    public void reset() {
        this.batchesRun.reset();
        this.batchesBypassed.reset();
        this.chunksEvaluated.reset();
        this.categoryPairsEvaluated.reset();
        this.categoryPairsPruned.reset();
        this.proposalsGenerated.reset();
        this.proposalsCommitted.reset();
        this.fallbacks.reset();
        this.proposeNanosTotal.reset();
        this.commitNanosTotal.reset();
    }

    public record Snapshot(
            long batchesRun,
            long batchesBypassed,
            long chunksEvaluated,
            long categoryPairsEvaluated,
            long categoryPairsPruned,
            long proposalsGenerated,
            long proposalsCommitted,
            long fallbacks,
            long proposeNanosTotal,
            long commitNanosTotal) {

        public double pruneRatePct() {
            if (categoryPairsEvaluated <= 0L) {
                return 0.0;
            }
            return (100.0 * categoryPairsPruned) / categoryPairsEvaluated;
        }

        public double avgProposeMicros() {
            if (batchesRun <= 0L) {
                return 0.0;
            }
            return (proposeNanosTotal / 1000.0) / batchesRun;
        }

        public double avgCommitMicros() {
            if (batchesRun <= 0L) {
                return 0.0;
            }
            return (commitNanosTotal / 1000.0) / batchesRun;
        }

        public String formatSummary() {
            return String.format(
                    Locale.ROOT,
                    "batches=%d bypassed=%d chunks=%d pairs=%d pruned=%d (%.1f%%) proposals=%d committed=%d fallbacks=%d avgPropose=%.1fus avgCommit=%.1fus",
                    batchesRun,
                    batchesBypassed,
                    chunksEvaluated,
                    categoryPairsEvaluated,
                    categoryPairsPruned,
                    pruneRatePct(),
                    proposalsGenerated,
                    proposalsCommitted,
                    fallbacks,
                    avgProposeMicros(),
                    avgCommitMicros());
        }
    }
}
