package com.oalgocraft.core.mem;

import com.oalgocraft.core.mixin.GenerationChunkHolderAccessor;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.concurrent.atomic.AtomicReferenceArray;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import java.util.function.LongFunction;
import java.util.function.LongPredicate;
import net.minecraft.server.level.ChunkLevel;
import net.minecraft.server.level.ChunkResult;
import net.minecraft.server.level.GenerationChunkHolder;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.ProtoChunk;
import net.minecraft.world.level.chunk.status.ChunkStatus;

/**
 * Releases idle border {@link ProtoChunk} references held by {@link GenerationChunkHolder}s whose
 * ticket level is above {@code FULL_CHUNK_LEVEL} (33) and therefore stay loaded in
 * {@code ChunkMap.updatingChunkMap} without ever being promoted to a {@code LevelChunk}.
 *
 * <p>Before releasing a border holder, verifies both that the holder itself has been idle for at
 * least {@link #IDLE_TICKS_BEFORE_RELEASE} ticks with no active task or generation ref-count, AND
 * that no neighbor holder within {@link #NEIGHBOR_GUARD_RADIUS} chunks (matching
 * {@code ChunkPyramid.GENERATION_PYRAMID}'s maximum 8-chunk dependency radius) has
 * {@code task != null || generationRefCount > 0 || ticketLevel <= 33}. Any unsaved
 * {@link ProtoChunk} is saved before resetting {@code startedWork} and {@code futures}.
 */
public final class ProtoChunkReleaseHelper {
    public static final int FULL_CHUNK_LEVEL = 33;
    public static final int IDLE_TICKS_BEFORE_RELEASE = 200;
    public static final int NEIGHBOR_GUARD_RADIUS = 8;
    public static final int MAX_RELEASES_PER_TICK = 32;
    public static final int MAX_SCANS_PER_TICK = 256;

    private ProtoChunkReleaseHelper() {}

    public static boolean isProtoOnlyTicketLevel(int ticketLevel) {
        return ticketLevel > FULL_CHUNK_LEVEL && ChunkLevel.isLoaded(ticketLevel);
    }

    public static boolean isIdleLongEnough(int idleTicks) {
        return idleTicks >= IDLE_TICKS_BEFORE_RELEASE;
    }

    /**
     * Attempts to save and release the {@link ProtoChunk} held by {@code holder} once idle for at
     * least {@link #IDLE_TICKS_BEFORE_RELEASE} ticks and no neighbor within
     * {@link #NEIGHBOR_GUARD_RADIUS} chunks is full or actively participating in generation.
     *
     * @return {@code true} if a {@link ProtoChunk} was released, {@code false} if skipped
     */
    public static boolean tryReleaseIdleProtoChunk(
            GenerationChunkHolder holder,
            int idleTicks,
            LongFunction<? extends GenerationChunkHolder> neighborLookup,
            BooleanSupplier isReadyForSaving,
            Consumer<ChunkAccess> saver) {
        if (holder == null || neighborLookup == null || !isProtoOnlyTicketLevel(holder.getTicketLevel())) {
            return false;
        }
        if (!isIdleLongEnough(idleTicks)) {
            return false;
        }
        if (!isReadyForSaving.getAsBoolean()) {
            return false;
        }
        if (!(holder instanceof GenerationChunkHolderAccessor accessor)) {
            return false;
        }
        if (accessor.oalgocraft$getTask().get() != null) {
            return false;
        }
        if (accessor.oalgocraft$getGenerationRefCount().get() != 0) {
            return false;
        }
        ChunkAccess latest = holder.getLatestChunk();
        if (!(latest instanceof ProtoChunk)) {
            return false;
        }
        if (hasBlockingNeighbor(holder.getPos(), neighborLookup)) {
            return false;
        }
        saver.accept(latest);
        clearHolderState(accessor.oalgocraft$getStartedWork(), accessor.oalgocraft$getFutures());
        return true;
    }

    /**
     * Returns {@code true} if any loaded neighbor holder within {@link #NEIGHBOR_GUARD_RADIUS}
     * chunks (Chebyshev distance {@code 1..8}) has {@code task != null},
     * {@code generationRefCount > 0}, or {@code ticketLevel <= 33}.
     */
    public static boolean hasBlockingNeighbor(
            ChunkPos centerPos,
            LongFunction<? extends GenerationChunkHolder> neighborLookup) {
        if (centerPos == null || neighborLookup == null) {
            return true;
        }
        return hasBlockingNeighbor(
                centerPos.x(),
                centerPos.z(),
                NEIGHBOR_GUARD_RADIUS,
                packedPos -> {
                    GenerationChunkHolder neighbor = neighborLookup.apply(packedPos);
                    return neighbor != null && isNeighborBlocking(neighbor);
                });
    }

    static boolean isNeighborBlocking(GenerationChunkHolder neighbor) {
        if (neighbor == null) {
            return false;
        }
        if (neighbor.getTicketLevel() <= FULL_CHUNK_LEVEL) {
            return true;
        }
        if (!(neighbor instanceof GenerationChunkHolderAccessor accessor)) {
            return true;
        }
        return isNeighborBlocking(
                neighbor.getTicketLevel(),
                accessor.oalgocraft$getTask().get(),
                accessor.oalgocraft$getGenerationRefCount().get());
    }

    static boolean isNeighborBlocking(int ticketLevel, Object activeTask, int generationRefCount) {
        return ticketLevel <= FULL_CHUNK_LEVEL || activeTask != null || generationRefCount > 0;
    }

    /**
     * Scans concentric Chebyshev rings {@code 1..radius} around {@code (centerX, centerZ)} so
     * nearby active/full chunks short-circuit immediately without scanning the full 17x17 square.
     */
    static boolean hasBlockingNeighbor(
            int centerX,
            int centerZ,
            int radius,
            LongPredicate isBlockingAtPackedPos) {
        if (isBlockingAtPackedPos == null) {
            return true;
        }
        for (int r = 1; r <= radius; r++) {
            int minX = centerX - r;
            int maxX = centerX + r;
            int minZ = centerZ - r;
            int maxZ = centerZ + r;
            for (int x = minX; x <= maxX; x++) {
                if (isBlockingAtPackedPos.test(ChunkPos.pack(x, minZ))
                        || isBlockingAtPackedPos.test(ChunkPos.pack(x, maxZ))) {
                    return true;
                }
            }
            for (int z = minZ + 1; z < maxZ; z++) {
                if (isBlockingAtPackedPos.test(ChunkPos.pack(minX, z))
                        || isBlockingAtPackedPos.test(ChunkPos.pack(maxX, z))) {
                    return true;
                }
            }
        }
        return false;
    }

    static void clearHolderState(
            AtomicReference<ChunkStatus> startedWork,
            AtomicReferenceArray<CompletableFuture<ChunkResult<ChunkAccess>>> futures) {
        // Clear startedWork first so concurrent getLatestChunk() readers immediately see null.
        startedWork.set(null);
        for (int i = futures.length() - 1; i >= 0; i--) {
            futures.set(i, null);
        }
    }

    static boolean canReleaseState(
            int ticketLevel,
            boolean readyForSaving,
            Object activeTask,
            AtomicInteger generationRefCount,
            boolean isProtoChunk,
            int idleTicks,
            boolean hasBlockingNeighbor) {
        return isProtoOnlyTicketLevel(ticketLevel)
                && isIdleLongEnough(idleTicks)
                && readyForSaving
                && activeTask == null
                && generationRefCount.get() == 0
                && isProtoChunk
                && !hasBlockingNeighbor;
    }
}
