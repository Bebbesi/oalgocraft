package com.techoptimizer.mixin.client;

import com.techoptimizer.TechOptimizerCore;
import com.techoptimizer.api.IRenderOptimizer;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Client-only Mixin for {@link ClientLevel#sendBlockUpdated} to invalidate cached render states
 * and occlusion entries immediately when blocks change on the client.
 */
@Mixin(ClientLevel.class)
public abstract class ClientLevelMixin {
    @Inject(method = "sendBlockUpdated", at = @At("TAIL"))
    private void techoptimizer$onSendBlockUpdated(
        BlockPos pos,
        BlockState oldState,
        BlockState newState,
        int flags,
        CallbackInfo ci
    ) {
        if (pos == null || oldState == newState) {
            return;
        }
        IRenderOptimizer optimizer = TechOptimizerCore.getActiveRenderOptimizer();
        if (optimizer != null) {
            optimizer.onBlockUpdated(pos, oldState, newState);
        }
    }
}
