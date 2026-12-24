package com.oalgocraft.core.mixin;

import java.util.concurrent.CompletableFuture;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.concurrent.atomic.AtomicReferenceArray;
import net.minecraft.server.level.ChunkGenerationTask;
import net.minecraft.server.level.ChunkResult;
import net.minecraft.server.level.GenerationChunkHolder;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes {@link GenerationChunkHolder}'s atomic generation-tracking fields so
 * {@link com.oalgocraft.core.mem.ProtoChunkReleaseHelper} can safely release idle border
 * {@code ProtoChunk} instances once no generation task depends on them.
 */
@Mixin(GenerationChunkHolder.class)
public interface GenerationChunkHolderAccessor {
    @Accessor("futures")
    AtomicReferenceArray<CompletableFuture<ChunkResult<ChunkAccess>>> oalgocraft$getFutures();

    @Accessor("startedWork")
    AtomicReference<ChunkStatus> oalgocraft$getStartedWork();

    @Accessor("task")
    AtomicReference<ChunkGenerationTask> oalgocraft$getTask();

    @Accessor("generationRefCount")
    AtomicInteger oalgocraft$getGenerationRefCount();
}
