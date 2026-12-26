package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.resources.StripedZipFilePool;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.resources.model.BlockStateModelLoader;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;

/**
 * Pre-sizes the {@link IdentityHashMap} in {@code BlockStateModelLoader.loadBlockStates} before
 * merging all partial blockstate model maps, eliminating ~15+ table resizes across 1M+ modded
 * block states during Phase 2 cold boot (#2924 / #2930).
 */
@Mixin(BlockStateModelLoader.class)
public abstract class BlockStateModelLoaderMixin {
    @Inject(method = "lambda$loadBlockStates$2", at = @At("HEAD"), cancellable = true)
    private static void oalgo$skipBlockStateLoadOnShutdown(
            Map.Entry<?, ?> entry,
            Function<?, ?> stateDefinitionLookup,
            CallbackInfoReturnable<BlockStateModelLoader.LoadedModels> cir
    ) {
        if (StripedZipFilePool.isClientStopping()) {
            cir.setReturnValue(null);
        }
    }

    @Inject(
            method = "lambda$loadBlockStates$3(Ljava/util/List;)Lnet/minecraft/client/resources/model/BlockStateModelLoader$LoadedModels;",
            at = @At("HEAD"),
            cancellable = true
    )
    private static void oalgo$presizeFullBlockStateMap(
            List<BlockStateModelLoader.LoadedModels> partialMaps,
            CallbackInfoReturnable<BlockStateModelLoader.LoadedModels> cir
    ) {
        int totalSize = 0;
        for (int i = 0, n = partialMaps.size(); i < n; i++) {
            BlockStateModelLoader.LoadedModels partial = partialMaps.get(i);
            if (partial != null) {
                totalSize += partial.models().size();
            }
        }
        Map<BlockState, BlockStateModel.UnbakedRoot> fullMap = new IdentityHashMap<>(Math.max(16, totalSize));
        for (int i = 0, n = partialMaps.size(); i < n; i++) {
            BlockStateModelLoader.LoadedModels partial = partialMaps.get(i);
            if (partial != null) {
                fullMap.putAll(partial.models());
            }
        }
        cir.setReturnValue(new BlockStateModelLoader.LoadedModels(fullMap));
    }
}
