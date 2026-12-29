package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.perf.ClientReloadPerfHelper;
import com.oalgocraft.core.client.perf.ModelDedupPools;
import com.oalgocraft.core.perf.OalgoPerfFlags;
import com.oalgocraft.core.perf.ValueInterner;
import com.oalgocraft.core.resources.StripedZipFilePool;
import java.util.Map;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.resources.model.ModelManager;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.util.profiling.Profiler;
import net.minecraft.util.profiling.Zone;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Opens temporary value-interning windows at the start of {@code ModelManager.reload}, optimizes
 * {@code createBlockStateToModelDispatch} to reuse an existing {@link java.util.IdentityHashMap}
 * without a duplicate 2M-entry copy, and clears all model/identifier dedup pools immediately at
 * the end of {@code ModelManager.apply} so zero temporary map memory lingers in steady-state
 * gameplay.
 */
@Mixin(ModelManager.class)
public abstract class ModelManagerDedupCleanupMixin {
    @Shadow
    @Final
    private static Logger LOGGER;

    @Inject(method = "reload", at = @At("HEAD"))
    private void oalgocraft$beginModelReloadInternWindow(CallbackInfoReturnable<?> cir) {
        ValueInterner.beginResourceReloadWindow();
    }

    @Inject(method = "lambda$loadBlockModels$2", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$skipBlockModelLoadOnShutdown(
            java.util.Map.Entry<?, ?> entry,
            CallbackInfoReturnable<?> cir) {
        if (StripedZipFilePool.isClientStopping()) {
            cir.setReturnValue(null);
        }
    }

    @Inject(method = "createBlockStateToModelDispatch", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$fastCreateBlockStateDispatch(
            Map<BlockState, BlockStateModel> bakedModels,
            BlockStateModel missingModel,
            CallbackInfoReturnable<Map<BlockState, BlockStateModel>> cir) {
        if (!OalgoPerfFlags.FAST_MODEL_DISPATCH || bakedModels == null) {
            return;
        }
        try (Zone ignored = Profiler.get().zone("block state dispatch")) {
            Map<BlockState, BlockStateModel> dispatch = ClientReloadPerfHelper.buildBlockStateDispatch(
                    bakedModels,
                    missingModel,
                    () -> {
                        var it = BuiltInRegistries.BLOCK.iterator();
                        return new java.util.Iterator<Iterable<BlockState>>() {
                            @Override
                            public boolean hasNext() {
                                return it.hasNext();
                            }

                            @Override
                            public Iterable<BlockState> next() {
                                Block block = it.next();
                                return block.getStateDefinition().getPossibleStates();
                            }
                        };
                    },
                    state -> LOGGER.warn("Missing model for variant: '{}'", state));
            cir.setReturnValue(dispatch);
        }
    }

    @Inject(method = "apply", at = @At("TAIL"))
    private void oalgocraft$clearModelDedupPools(CallbackInfo ci) {
        ModelDedupPools.clearAfterModelReload();
        ValueInterner.clearBootTables();
        StripedZipFilePool.closeAll();
    }
}
