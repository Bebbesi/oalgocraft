package com.oalgocraft.client.mixin;

import com.oalgocraft.client.net.DisconnectPayloadGuard;
import java.util.concurrent.CompletableFuture;
import java.util.function.Supplier;
import net.minecraft.network.protocol.common.ClientCommonPacketListener;
import net.neoforged.neoforge.client.network.handling.ClientPayloadContext;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyVariable;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Prevents stale play-phase tasks scheduled via {@link ClientPayloadContext#enqueueWork} from
 * queueing or executing after {@code ClientPacketListener.close()} or channel disconnection.
 * Configuration-phase and active play payloads are never skipped.
 */
@Mixin(value = ClientPayloadContext.class, remap = false)
public abstract class ClientPayloadContextMixin {
    @Shadow(remap = false)
    @Final
    private ClientCommonPacketListener listener;

    @Inject(
            method = "enqueueWork(Ljava/lang/Runnable;)Ljava/util/concurrent/CompletableFuture;",
            at = @At("HEAD"),
            cancellable = true,
            remap = false)
    private void oalgocraft$skipStalePlayRunnable(
            Runnable task, CallbackInfoReturnable<CompletableFuture<Void>> cir) {
        if (DisconnectPayloadGuard.isStalePlayListener(this.listener)) {
            cir.setReturnValue(CompletableFuture.completedFuture(null));
        }
    }

    @ModifyVariable(
            method = "enqueueWork(Ljava/lang/Runnable;)Ljava/util/concurrent/CompletableFuture;",
            at = @At("HEAD"),
            argsOnly = true,
            ordinal = 0,
            remap = false)
    private Runnable oalgocraft$guardStalePlayRunnable(Runnable task) {
        return DisconnectPayloadGuard.wrapPlayTask(this.listener, task);
    }

    @Inject(
            method = "enqueueWork(Ljava/util/function/Supplier;)Ljava/util/concurrent/CompletableFuture;",
            at = @At("HEAD"),
            cancellable = true,
            remap = false)
    private <T> void oalgocraft$skipStalePlaySupplier(
            Supplier<T> task, CallbackInfoReturnable<CompletableFuture<T>> cir) {
        if (DisconnectPayloadGuard.isStalePlayListener(this.listener)) {
            cir.setReturnValue(CompletableFuture.completedFuture(null));
        }
    }

    @ModifyVariable(
            method = "enqueueWork(Ljava/util/function/Supplier;)Ljava/util/concurrent/CompletableFuture;",
            at = @At("HEAD"),
            argsOnly = true,
            ordinal = 0,
            remap = false)
    private <T> Supplier<T> oalgocraft$guardStalePlaySupplier(Supplier<T> task) {
        return DisconnectPayloadGuard.wrapPlayTask(this.listener, task);
    }
}
