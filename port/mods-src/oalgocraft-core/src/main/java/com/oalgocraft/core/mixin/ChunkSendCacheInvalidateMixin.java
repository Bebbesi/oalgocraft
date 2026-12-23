package com.oalgocraft.core.mixin;

import com.oalgocraft.core.net.ChunkSendCache;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.LightLayer;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Invalidates {@link ChunkSendCache} entries on block changes and light section updates.
 */
@Mixin(ServerChunkCache.class)
public abstract class ChunkSendCacheInvalidateMixin {
    @Shadow
    @Final
    public ServerLevel level;

    @Inject(method = "blockChanged(Lnet/minecraft/core/BlockPos;)V", at = @At("HEAD"))
    private void oalgo$onBlockChanged(BlockPos pos, CallbackInfo ci) {
        ChunkSendCache.markDirty(this.level, ChunkPos.pack(pos));
    }

    @Inject(
            method = "onLightUpdate(Lnet/minecraft/world/level/LightLayer;Lnet/minecraft/core/SectionPos;)V",
            at = @At("HEAD"))
    private void oalgo$onLightUpdate(LightLayer layer, SectionPos pos, CallbackInfo ci) {
        ChunkSendCache.markDirty(this.level, ChunkPos.pack(pos.x(), pos.z()));
    }
}
