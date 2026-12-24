package com.oalgocraft.core.mixin;

import com.oalgocraft.core.mem.MemOptConfig;
import com.oalgocraft.core.mem.ProtoChunkReleaseHelper;
import it.unimi.dsi.fastutil.longs.Long2IntMap;
import it.unimi.dsi.fastutil.longs.Long2IntOpenHashMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectLinkedOpenHashMap;
import it.unimi.dsi.fastutil.objects.ObjectIterator;
import java.util.function.BooleanSupplier;
import net.minecraft.server.level.ChunkHolder;
import net.minecraft.server.level.ChunkMap;
import net.minecraft.server.level.GenerationChunkHolder;
import net.minecraft.world.level.chunk.ChunkAccess;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Tracks border {@link ChunkHolder}s whose ticket level keeps them loaded in
 * {@code updatingChunkMap} as {@code ProtoChunk}s without ever promoting them to
 * {@code LevelChunk}, and periodically saves and releases their idle {@code ProtoChunk} references
 * once no generation task depends on them.
 */
@Mixin(ChunkMap.class)
public abstract class ChunkMapProtoReleaseMixin {
    @Shadow
    @Final
    private Long2ObjectLinkedOpenHashMap<ChunkHolder> updatingChunkMap;

    @Shadow
    protected abstract boolean save(ChunkAccess chunk);

    @Unique
    private final Long2IntOpenHashMap oalgocraft$idleProtoCandidates = new Long2IntOpenHashMap();

    @Unique
    private int oalgocraft$protoReleaseTick;

    @Inject(
            method = "releaseGeneration(Lnet/minecraft/server/level/GenerationChunkHolder;)V",
            at = @At("RETURN")
    )
    private void oalgocraft$trackIdleProtoHolder(GenerationChunkHolder chunkHolder, CallbackInfo ci) {
        if (!MemOptConfig.RELEASE_PROTOCHUNKS || chunkHolder == null) {
            return;
        }
        if (ProtoChunkReleaseHelper.isProtoOnlyTicketLevel(chunkHolder.getTicketLevel())) {
            this.oalgocraft$idleProtoCandidates.put(
                    chunkHolder.getPos().pack(),
                    this.oalgocraft$protoReleaseTick);
        }
    }

    @Inject(method = "processUnloads(Ljava/util/function/BooleanSupplier;)V", at = @At("RETURN"))
    private void oalgocraft$releaseIdleProtoChunks(BooleanSupplier haveTime, CallbackInfo ci) {
        if (!MemOptConfig.RELEASE_PROTOCHUNKS || this.oalgocraft$idleProtoCandidates.isEmpty()) {
            return;
        }
        this.oalgocraft$protoReleaseTick++;
        int released = 0;
        int scanned = 0;
        ObjectIterator<Long2IntMap.Entry> it =
                this.oalgocraft$idleProtoCandidates.long2IntEntrySet().fastIterator();
        while (it.hasNext()
                && released < ProtoChunkReleaseHelper.MAX_RELEASES_PER_TICK
                && scanned < ProtoChunkReleaseHelper.MAX_SCANS_PER_TICK
                && (haveTime.getAsBoolean() || this.oalgocraft$idleProtoCandidates.size() > 1000)) {
            scanned++;
            Long2IntMap.Entry entry = it.next();
            long packedPos = entry.getLongKey();
            ChunkHolder holder = this.updatingChunkMap.get(packedPos);
            if (holder == null || !ProtoChunkReleaseHelper.isProtoOnlyTicketLevel(holder.getTicketLevel())) {
                it.remove();
                continue;
            }
            if (!holder.isReadyForSaving()) {
                entry.setValue(this.oalgocraft$protoReleaseTick);
                continue;
            }
            if ((this.oalgocraft$protoReleaseTick - entry.getIntValue())
                    < ProtoChunkReleaseHelper.IDLE_TICKS_BEFORE_RELEASE) {
                continue;
            }
            it.remove();
            if (ProtoChunkReleaseHelper.tryReleaseIdleProtoChunk(
                    holder,
                    holder::isReadyForSaving,
                    chunk -> {
                        if (chunk.isUnsaved()) {
                            this.save(chunk);
                        }
                    })) {
                released++;
            }
        }
    }
}
