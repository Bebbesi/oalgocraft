package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.resources.StripedZipFilePool;
import net.minecraft.client.resources.model.ClientItemInfoLoader;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Stops scheduling new client item model reads and suppresses {@code zip file closed} ERROR noise
 * from in-flight workers once the client has entered shutdown.
 */
@Mixin(ClientItemInfoLoader.class)
public abstract class ClientItemInfoLoaderMixin {
    @Inject(method = "lambda$scheduleLoad$2", at = @At("HEAD"), cancellable = true)
    private static void oalgo$skipSchedulingItemModelOnShutdown(CallbackInfo ci) {
        if (StripedZipFilePool.isClientStopping()) {
            ci.cancel();
        }
    }

    @Redirect(
            method = "lambda$scheduleLoad$3",
            at = @At(
                    value = "INVOKE",
                    target = "Lorg/slf4j/Logger;error(Ljava/lang/String;[Ljava/lang/Object;)V",
                    remap = false
            )
    )
    private static void oalgo$suppressZipClosedErrorOnShutdown(Logger logger, String format, Object[] args) {
        if (StripedZipFilePool.isClientStopping()
                && args != null
                && args.length > 0
                && args[args.length - 1] instanceof Throwable error
                && StripedZipFilePool.isZipFileClosedException(error)) {
            return;
        }
        logger.error(format, args);
    }
}
