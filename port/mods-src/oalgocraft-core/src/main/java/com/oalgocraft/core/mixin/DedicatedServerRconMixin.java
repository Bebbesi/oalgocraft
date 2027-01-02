package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.core.safety.RconShutdownGuard;
import java.util.concurrent.CompletableFuture;
import net.minecraft.server.dedicated.DedicatedServer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Eliminates the AB-BA shutdown deadlock between {@code Server thread} (waiting in
 * {@code DedicatedServer#onServerExit -> RconThread#stop -> RconClient#stop -> GenericThread#stop})
 * and an {@code RconClient} worker parked forever in {@code DedicatedServer#runCommand ->
 * BlockableEventLoop#executeBlocking -> CompletableFuture#join} after the server has exited its
 * tick loop and will never drain {@code pendingRunnables} again.
 */
@Mixin(DedicatedServer.class)
public abstract class DedicatedServerRconMixin {
    @Inject(
            method = "runCommand(Ljava/lang/String;)Ljava/lang/String;",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgocraft$rejectRconDuringShutdown(
            String command,
            CallbackInfoReturnable<String> cir
    ) {
        if (!RconShutdownGuard.isEnabled()) {
            return;
        }
        DedicatedServer self = (DedicatedServer) (Object) this;
        if (!self.isSameThread()
                && RconShutdownGuard.shouldRejectCommand(self.isRunning(), self.isStopped())) {
            RconShutdownGuard.logRejectedDuringShutdown();
            cir.setReturnValue(RconShutdownGuard.SHUTTING_DOWN_RESPONSE);
        }
    }

    @WrapOperation(
            method = "runCommand(Ljava/lang/String;)Ljava/lang/String;",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/server/dedicated/DedicatedServer;executeBlocking(Ljava/lang/Runnable;)V"
            )
    )
    private void oalgocraft$interruptibleExecuteBlocking(
            DedicatedServer instance,
            Runnable task,
            Operation<Void> original
    ) {
        if (!RconShutdownGuard.isEnabled() || instance.isSameThread()) {
            original.call(instance, task);
            return;
        }
        CompletableFuture<Void> future = instance.submitAsync(task);
        RconShutdownGuard.awaitServerCommand(
                future,
                instance::isRunning,
                instance::isStopped,
                () -> RconShutdownGuard.isThreadAlive(instance.getRunningThread())
        );
    }
}
