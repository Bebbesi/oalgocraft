package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.perf.ModelDedupPools;
import com.oalgocraft.core.perf.ValueInterner;
import com.oalgocraft.core.resources.StripedZipFilePool;
import net.minecraft.client.resources.model.ModelManager;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Opens temporary value-interning windows at the start of {@code ModelManager.reload} and clears
 * all model/identifier dedup pools immediately at the end of {@code ModelManager.apply} so zero
 * temporary map memory lingers in steady-state gameplay.
 */
@Mixin(ModelManager.class)
public abstract class ModelManagerDedupCleanupMixin {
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

    @Inject(method = "apply", at = @At("TAIL"))
    private void oalgocraft$clearModelDedupPools(CallbackInfo ci) {
        ModelDedupPools.clearAfterModelReload();
        ValueInterner.clearBootTables();
        StripedZipFilePool.closeAll();
    }
}
