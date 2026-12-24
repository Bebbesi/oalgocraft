package com.oalgocraft.core.spawn;

import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.level.ChunkPos;

/**
 * Immutable spawn proposals emitted by parallel read-only workers and consumed serially on the
 * Server thread during the commit phase.
 */
public final class SpawnProposal {
    private SpawnProposal() {}

    /**
     * A single candidate spawn position that passed parallel player-distance, respawn-exclusion,
     * and read-only chunk block checks.
     */
    public record CandidatePos(
            int x,
            int y,
            int z,
            double nearestPlayerDistSqr,
            boolean inChunk,
            int attemptIndex) {}

    /**
     * One pack-group proposal (up to 3 per chunk/category, matching vanilla {@code NaturalSpawner}).
     * Carries the post-walk {@link SplitMix64} state and last {@code (x, z)} coordinates so the
     * Server-thread commit phase can extend the deterministic walk if the selected
     * {@code SpawnerData.count()} exceeds {@code initialAttempts}.
     */
    public record GroupProposal(
            int initialAttempts,
            long postWalkRngState,
            int lastX,
            int lastZ,
            List<CandidatePos> candidates) {}

    /**
     * Viable pack proposals for one {@link MobCategory} in a chunk.
     */
    public record CategoryProposal(
            MobCategory category,
            BlockPos startPos,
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
