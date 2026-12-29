package com.oalgocraft.core.spawn;

import java.util.List;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.level.ChunkPos;

/**
 * Immutable spawn proposals emitted by parallel read-only workers and consumed serially on the
 * Server thread during the commit phase.
 *
 * <p>Uses primitive parallel arrays in {@link GroupProposal} and {@code int startY} in
 * {@link CategoryProposal} to eliminate hundreds of millions of {@code BlockPos},
 * {@code CandidatePos}, and {@code ArrayList} allocations per hour on busy servers.
 */
public final class SpawnProposal {
    private static final int IN_CHUNK_BIT = 1;

    private SpawnProposal() {}

    public static int packMeta(int attemptIndex, boolean inChunk) {
        return (attemptIndex << 1) | (inChunk ? IN_CHUNK_BIT : 0);
    }

    public static int unpackAttemptIndex(int meta) {
        return meta >>> 1;
    }

    public static boolean unpackInChunk(int meta) {
        return (meta & IN_CHUNK_BIT) != 0;
    }

    /**
     * One pack-group proposal (up to 3 per chunk/category, matching vanilla {@code NaturalSpawner}).
     * Carries primitive candidate arrays plus the post-walk {@link SplitMix64} state and last
     * {@code (x, z)} coordinates so the Server-thread commit phase can extend the deterministic walk
     * if the selected {@code SpawnerData.count()} exceeds {@code initialAttempts}.
     */
    public record GroupProposal(
            int initialAttempts,
            long postWalkRngState,
            int lastX,
            int lastZ,
            int candidateCount,
            int[] xs,
            int[] zs,
            int[] meta,
            double[] nearestPlayerDistSqrs) {}

    /**
     * Viable pack proposals for one {@link MobCategory} in a chunk.
     */
    public record CategoryProposal(
            MobCategory category,
            int startY,
            List<GroupProposal> groups) {}

    /**
     * Per-chunk proposal output. When {@code fallback} is {@code true}, the Server thread executes
     * vanilla {@code NaturalSpawner.spawnForChunk} for this chunk.
     */
    public record ChunkSpawnProposal(
            int chunkIndex,
            ChunkPos chunkPos,
            List<CategoryProposal> categories,
            int pairsEvaluated,
            int pairsPruned,
            int candidateCount,
            boolean fallback) {

        public static ChunkSpawnProposal empty(
                int chunkIndex, ChunkPos chunkPos, int pairsEvaluated, int pairsPruned) {
            return new ChunkSpawnProposal(
                    chunkIndex, chunkPos, List.of(), pairsEvaluated, pairsPruned, 0, false);
        }

        public static ChunkSpawnProposal fallback(int chunkIndex, ChunkPos chunkPos) {
            return new ChunkSpawnProposal(chunkIndex, chunkPos, List.of(), 0, 0, 0, true);
        }
    }
}
