package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.resources.StripedZipFilePool;
import com.oalgocraft.core.safety.ClientShutdownWatchdogGuard;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Flags {@link StripedZipFilePool} as shutting down and eagerly preloads
 * {@code ClientShutdownWatchdog}'s crash-report classes when the client stops or closes, while
 * {@code Module minecraft} is still open, preventing both {@code zip file closed} storms and
 * post-{@code FMLLoader.close()} {@code NoClassDefFoundError: ServerWatchdog} races.
 */
@Mixin(Minecraft.class)
public abstract class MinecraftShutdownMixin {
    @Inject(method = {"stop", "close"}, at = @At("HEAD"))
    private void oalgocraft$markClientStopping(CallbackInfo ci) {
        StripedZipFilePool.markClientStopping();
        ClientShutdownWatchdogGuard.preloadForShutdown(Minecraft.class.getClassLoader());
    }
}
