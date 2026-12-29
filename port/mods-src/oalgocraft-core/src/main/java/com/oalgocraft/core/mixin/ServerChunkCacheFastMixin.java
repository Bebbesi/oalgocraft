package com.oalgocraft.core.mixin;

import com.oalgocraft.core.worldgen.fast.FastWorldgenConfig;
import java.util.Arrays;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * 64-slot direct-mapped main-thread cache for {@link ChunkStatus#FULL} lookups in
 * {@link ServerChunkCache} ({@code getChunk} and {@code getChunkNow}), sitting ahead of
 * vanilla/Lithium's 4-slot cache and cleared atomically on {@code clearCache()} (adapted from
 * TurboChunk, MIT; priority 1100 for Lithium compatibility).
 */
@Mixin(value = ServerChunkCache.class, priority = 1100)
public abstract class ServerChunkCacheFastMixin {
    @Unique
    private static final int OALGO$SLOTS = 64;
    @Unique
    private static final long OALGO$EMPTY = Long.MIN_VALUE;

    @Shadow
    @Final
    Thread mainThread;

    @Unique
    private final long[] oalgo$keys = oalgo$emptyKeys();
    @Unique
    private final ChunkAccess[] oalgo$chunks = new ChunkAccess[OALGO$SLOTS];
    @Unique
    private final boolean oalgo$enabled = FastWorldgenConfig.isFastChunkCacheEnabled();
    @Unique
    private boolean oalgo$cachePopulated;

    @Unique
    private static long[] oalgo$emptyKeys() {
        long[] keys = new long[OALGO$SLOTS];
        Arrays.fill(keys, OALGO$EMPTY);
        return keys;
    }

    @Unique
    private static int oalgo$slot(int x, int z) {
        return (x & 7) | ((z & 7) << 3);
    }

    @Inject(
            method = "getChunk(IILnet/minecraft/world/level/chunk/status/ChunkStatus;Z)Lnet/minecraft/world/level/chunk/ChunkAccess;",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgo$fastChunkLookup(
            int x,
            int z,
            ChunkStatus status,
            boolean create,
            CallbackInfoReturnable<ChunkAccess> cir
    ) {
        if (this.oalgo$cachePopulated
                && this.oalgo$enabled
                && status == ChunkStatus.FULL
                && Thread.currentThread() == this.mainThread) {
            int slot = oalgo$slot(x, z);
            if (this.oalgo$keys[slot] == ChunkPos.pack(x, z)) {
                cir.setReturnValue(this.oalgo$chunks[slot]);
            }
        }
    }

    @Inject(
            method = "getChunk(IILnet/minecraft/world/level/chunk/status/ChunkStatus;Z)Lnet/minecraft/world/level/chunk/ChunkAccess;",
            at = @At("RETURN")
    )
    private void oalgo$fastChunkStore(
            int x,
            int z,
            ChunkStatus status,
            boolean create,
            CallbackInfoReturnable<ChunkAccess> cir
    ) {
        ChunkAccess chunk = cir.getReturnValue();
        if (chunk != null
                && status == ChunkStatus.FULL
                && this.oalgo$enabled
                && Thread.currentThread() == this.mainThread) {
            int slot = oalgo$slot(x, z);
            this.oalgo$keys[slot] = ChunkPos.pack(x, z);
            this.oalgo$chunks[slot] = chunk;
            this.oalgo$cachePopulated = true;
        }
    }

    @Inject(
            method = "getChunkNow(II)Lnet/minecraft/world/level/chunk/LevelChunk;",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgo$fastChunkNowLookup(
            int x,
            int z,
            CallbackInfoReturnable<LevelChunk> cir
    ) {
        if (this.oalgo$cachePopulated
                && this.oalgo$enabled
                && Thread.currentThread() == this.mainThread) {
            int slot = oalgo$slot(x, z);
            if (this.oalgo$keys[slot] == ChunkPos.pack(x, z)) {
                ChunkAccess cached = this.oalgo$chunks[slot];
                if (cached instanceof LevelChunk levelChunk) {
                    cir.setReturnValue(levelChunk);
                }
            }
        }
    }

    @Inject(
            method = "storeInCache(JLnet/minecraft/world/level/chunk/ChunkAccess;Lnet/minecraft/world/level/chunk/status/ChunkStatus;)V",
            at = @At("HEAD")
    )
    private void oalgo$fastStoreInCache(long pos, ChunkAccess chunk, ChunkStatus status, CallbackInfo ci) {
        if (chunk != null
                && status == ChunkStatus.FULL
                && this.oalgo$enabled
                && Thread.currentThread() == this.mainThread) {
            int slot = oalgo$slot(ChunkPos.getX(pos), ChunkPos.getZ(pos));
            this.oalgo$keys[slot] = pos;
            this.oalgo$chunks[slot] = chunk;
            this.oalgo$cachePopulated = true;
        }
    }

    @Inject(method = "clearCache", at = @At("HEAD"))
    private void oalgo$fastChunkClear(CallbackInfo ci) {
        if (!this.oalgo$cachePopulated) {
            return;
        }
        this.oalgo$cachePopulated = false;
        Arrays.fill(this.oalgo$keys, OALGO$EMPTY);
        Arrays.fill(this.oalgo$chunks, null);
    }
}
