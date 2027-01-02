package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.core.safety.RconShutdownGuard;
import net.minecraft.server.rcon.thread.GenericThread;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Fixes the vanilla {@link GenericThread#stop()} infinite-wait deadlock bug where the stop loop
 * continues spinning forever once {@code waited >= MAX_STOP_WAIT} (5 seconds), and marks
 * {@code GenericThread} worker threads as daemon before start so an abandoned RCON/Query thread can
 * never prevent JVM exit.
 */
@Mixin(GenericThread.class)
public abstract class GenericThreadMixin {
    @Shadow
    @Final
    private static Logger LOGGER;

    @Shadow
    protected volatile boolean running;

    @Shadow
    @Final
    protected String name;

    @Shadow
    protected Thread thread;

    @Inject(
            method = "start()Z",
            at = @At(
                    value = "INVOKE",
                    target = "Ljava/lang/Thread;start()V"
            )
    )
    private void oalgocraft$markGenericThreadDaemon(CallbackInfoReturnable<Boolean> cir) {
        if (RconShutdownGuard.isEnabled()) {
            RconShutdownGuard.markDaemonBeforeStart(this.thread);
        }
    }

    @WrapMethod(method = "stop()V")
    private void oalgocraft$boundedStop(Operation<Void> original) {
        if (!RconShutdownGuard.isEnabled()) {
            original.call();
            return;
        }
        this.running = false;
        Thread target = this.thread;
        if (target == null) {
            return;
        }
        boolean stoppedCleanly = RconShutdownGuard.stopThreadBounded(this.name, target);
        this.thread = null;
        if (stoppedCleanly) {
            LOGGER.info("Thread {} stopped", this.name);
        }
    }
}
