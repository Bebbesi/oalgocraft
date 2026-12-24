package com.oalgocraft.core.mixin;

import com.google.common.collect.ImmutableList;
import net.minecraft.world.level.chunk.status.ChunkDependencies;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Copies {@link ChunkDependencies}'s {@code ImmutableList} to a plain {@code ChunkStatus[]} array
 * for O(1) bounds-checked array loads during feature/neighbor chunk reads (adapted from TurboChunk, MIT).
 */
@Mixin(ChunkDependencies.class)
public abstract class ChunkDependenciesFastMixin {
    @Unique
    private ChunkStatus[] oalgo$byRadius;

    @Inject(method = "<init>", at = @At("RETURN"))
    private void oalgo$copyDependencyList(ImmutableList<ChunkStatus> dependencyByRadius, CallbackInfo ci) {
        this.oalgo$byRadius = dependencyByRadius.toArray(new ChunkStatus[0]);
    }

    @Inject(method = "get", at = @At("HEAD"), cancellable = true)
    private void oalgo$fastGet(int radius, CallbackInfoReturnable<ChunkStatus> cir) {
        ChunkStatus[] arr = this.oalgo$byRadius;
        if (arr != null) {
            cir.setReturnValue(arr[radius]);
        }
    }
}
