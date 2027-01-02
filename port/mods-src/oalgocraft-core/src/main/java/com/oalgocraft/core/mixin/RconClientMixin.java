package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.core.safety.RconShutdownGuard;
import java.io.BufferedInputStream;
import java.io.IOException;
import java.net.Socket;
import net.minecraft.server.rcon.thread.GenericThread;
import net.minecraft.server.rcon.thread.RconClient;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyArg;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Hardens {@link RconClient} socket lifecycle against shutdown hangs:
 * <ul>
 *   <li>Replaces vanilla's infinite {@code setSoTimeout(0)} with a bounded read timeout while
 *       transparently retrying {@code SocketTimeoutException} so idle persistent RCON connections
 *       remain open until shutdown.</li>
 *   <li>Half-closes socket input ({@link Socket#shutdownInput()}) immediately before
 *       {@code closeSocket()} and {@code super.stop()} to reliably wake blocked socket reads.</li>
 * </ul>
 */
@Mixin(RconClient.class)
public abstract class RconClientMixin {
    @Shadow
    @Final
    private Socket client;

    @ModifyArg(
            method = "<init>(Lnet/minecraft/server/ServerInterface;Ljava/lang/String;Ljava/net/Socket;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Ljava/net/Socket;setSoTimeout(I)V"
            ),
            index = 0
    )
    private int oalgocraft$useBoundedSocketTimeout(int requestedTimeout) {
        return RconShutdownGuard.effectiveSocketTimeoutMs(requestedTimeout);
    }

    @WrapOperation(
            method = "run()V",
            at = @At(
                    value = "INVOKE",
                    target = "Ljava/io/BufferedInputStream;read([BII)I"
            )
    )
    private int oalgocraft$readWithTimeoutRetry(
            BufferedInputStream instance,
            byte[] buffer,
            int offset,
            int length,
            Operation<Integer> original
    ) throws IOException {
        if (!RconShutdownGuard.isEnabled()) {
            return original.call(instance, buffer, offset, length);
        }
        GenericThread self = (GenericThread) (Object) this;
        return RconShutdownGuard.readWhileRunning(
                self::isRunning,
                () -> original.call(instance, buffer, offset, length)
        );
    }

    @Inject(
            method = "stop()V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/server/rcon/thread/RconClient;closeSocket()V"
            )
    )
    private void oalgocraft$shutdownSocketInputBeforeClose(CallbackInfo ci) {
        if (RconShutdownGuard.isEnabled()) {
            RconShutdownGuard.shutdownSocketInput(this.client);
        }
    }
}
