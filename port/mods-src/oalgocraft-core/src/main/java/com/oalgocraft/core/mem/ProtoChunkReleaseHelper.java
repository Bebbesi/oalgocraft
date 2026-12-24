package com.oalgocraft.core.mem;

import com.oalgocraft.core.mixin.GenerationChunkHolderAccessor;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.concurrent.atomic.AtomicReferenceArray;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import net.minecraft.server.level.ChunkLevel;
import net.minecraft.server.level.ChunkResult;
import net.minecraft.server.level.GenerationChunkHolder;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.ProtoChunk;
import net.minecraft.world.level.chunk.status.ChunkStatus;

/**
 * Releases idle border {@link ProtoChunk} references held by {@link GenerationChunkHolder}s whose
 * ticket level is above {@code FULL_CHUNK_LEVEL} (33) and therefore stay loaded in
 * {@code ChunkMap.updatingChunkMap} without ever being promoted to a {@code LevelChunk}.
 *
 * <p>Once all generation tasks referencing the holder have completed and the holder is idle for
 * {@link #IDLE_TICKS_BEFORE_RELEASE} ticks, any unsaved {@link ProtoChunk} is saved and the
 * holder's {@code startedWork} and {@code futures} slots are reset so the {@link ProtoChunk} can be
 * garbage-collected. If a neighbor later requires the chunk again, vanilla
 * {@link GenerationChunkHolder} transparently reloads it from disk.
 */
public final class ProtoChunkReleaseHelper {
    public static final int FULL_CHUNK_LEVEL = 33;
    public static final int IDLE_TICKS_BEFORE_RELEASE = 200;
    public static final int MAX_RELEASES_PER_TICK = 32;
    public static final int MAX_SCANS_PER_TICK = 256;

    private ProtoChunkReleaseHelper() {}

    public static boolean isProtoOnlyTicketLevel(int ticketLevel) {
        return ticketLevel > FULL_CHUNK_LEVEL && ChunkLevel.isLoaded(ticketLevel);
    }

    /**
     * Attempts to save and release the {@link ProtoChunk} held by {@code holder}.
     *
     * @return {@code true} if a {@link ProtoChunk} was released, {@code false} if skipped
     */
    public static boolean tryReleaseIdleProtoChunk(
            GenerationChunkHolder holder,
            BooleanSupplier isReadyForSaving,
            Consumer<ChunkAccess> saver) {
        if (holder == null || !isProtoOnlyTicketLevel(holder.getTicketLevel())) {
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
        saver.accept(latest);
        clearHolderState(accessor.oalgocraft$getStartedWork(), accessor.oalgocraft$getFutures());
        return true;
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
            boolean isProtoChunk) {
        return isProtoOnlyTicketLevel(ticketLevel)
                && readyForSaving
                && activeTask == null
                && generationRefCount.get() == 0
                && isProtoChunk;
    }
}
