package com.oalgocraft.client.mixin;

import com.oalgocraft.client.dh.DhHorizonPolicy;
import com.seibel.distanthorizons.core.multiplayer.client.AbstractFullDataNetworkRequestQueue;
import com.seibel.distanthorizons.core.pos.DhSectionPos;
import com.seibel.distanthorizons.core.pos.blockPos.DhBlockPos2D;
import java.util.Map;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Fixes Distant Horizons multiplayer download priority inversion in
 * {@code AbstractFullDataNetworkRequestQueue#sendNextRequest}.
 *
 * <p>Replaces signed Chebyshev edge distance (which gives large negative scores to coarse
 * {@code DL=5} sections covering the player) with non-negative center Chebyshev distance +
 * detail-level tie-breaking so crisp {@code DL=0} sections right outside vanilla render distance
 * download first instead of being flooded with coarse {@code DOWN_SAMPLED} placeholders.
 */
@Mixin(value = AbstractFullDataNetworkRequestQueue.class, remap = false)
public abstract class DhNetworkPriorityMixin {
    @Inject(
            method = "lambda$sendNextRequest$1(Lcom/seibel/distanthorizons/core/pos/blockPos/DhBlockPos2D;Ljava/util/Map$Entry;)I",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 0
    )
    private static void oalgocraft$prioritizeNearFineNetworkRequests(
            DhBlockPos2D playerPos,
            Map.Entry<Long, ?> entry,
            CallbackInfoReturnable<Integer> cir) {
        if (playerPos == null || entry == null) {
            return;
        }
        Long key = entry.getKey();
        if (key == null) {
            return;
        }
        long pos = key;
        cir.setReturnValue(DhHorizonPolicy.networkRequestPriorityKey(
                DhSectionPos.getCenterBlockPosX(pos),
                DhSectionPos.getCenterBlockPosZ(pos),
                DhSectionPos.getDetailLevel(pos),
                playerPos.x,
                playerPos.z));
    }
}
