package com.oalgocraft.core.mixin.client;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.mojang.blaze3d.platform.ClientShutdownWatchdog;
import com.oalgocraft.core.safety.ClientShutdownWatchdogGuard;
import net.minecraft.client.Minecraft;
import net.minecraft.client.main.GameConfig;
import org.spongepowered.asm.mixin.Mixin;

/**
 * Guards {@link ClientShutdownWatchdog}'s post-shutdown daemon lambda against closed-module
 * {@link NoClassDefFoundError} failures after {@code FMLLoader.close()} so exit never logs an
 * uncaught exception or skips {@code System.exit(-8)} when {@code forceShutdown} is set.
 */
@Mixin(ClientShutdownWatchdog.class)
public abstract class ClientShutdownWatchdogMixin {
    @WrapMethod(
            method = "lambda$startShutdownWatchdog$0(ILjava/lang/String;JLnet/minecraft/client/Minecraft;Lnet/minecraft/client/main/GameConfig;Z)V"
    )
    private static void oalgocraft$guardShutdownWatchdogLambda(
            int id,
            String callsite,
            long mainThreadId,
            Minecraft minecraft,
            GameConfig gameConfig,
            boolean forceShutdown,
            Operation<Void> original
    ) {
        if (!ClientShutdownWatchdogGuard.isEnabled()) {
            original.call(id, callsite, mainThreadId, minecraft, gameConfig, forceShutdown);
            return;
        }
        try {
            original.call(id, callsite, mainThreadId, minecraft, gameConfig, forceShutdown);
        } catch (Throwable error) {
            ClientShutdownWatchdogGuard.handleWatchdogThrowable(
                    callsite, mainThreadId, forceShutdown, error);
        }
    }
}
