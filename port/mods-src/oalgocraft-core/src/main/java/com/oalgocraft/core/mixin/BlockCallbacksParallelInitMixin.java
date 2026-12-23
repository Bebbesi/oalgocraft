package com.oalgocraft.core.mixin;

import com.oalgocraft.core.perf.BlockCallbacksParallelInit;
import java.util.Set;
import net.minecraft.world.level.block.Block;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Parallelizes {@code NeoForgeRegistryCallbacks$BlockCallbacks.lambda$onBake$0()} across CPU cores
 * when thread-safe (turning the single-threaded 2.12M {@code BlockStateBase.initCache()} stall on
 * {@code modloading-sync-worker} into a parallel LPT work-stealing pass).
 */
@Mixin(targets = "net.neoforged.neoforge.registries.NeoForgeRegistryCallbacks$BlockCallbacks")
public abstract class BlockCallbacksParallelInitMixin {
    @Shadow
    @Final
    private Set<Block> addedBlocks;

    @Inject(method = "lambda$onBake$0()V", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$parallelInitCache(CallbackInfo ci) {
        if (BlockCallbacksParallelInit.initAllParallel(this.addedBlocks)) {
            ci.cancel();
        }
    }
}
