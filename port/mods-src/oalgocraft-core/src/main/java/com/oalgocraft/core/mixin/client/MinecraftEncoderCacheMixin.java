package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.mem.EncoderCacheRegistry;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Clears all tracked {@code EncoderCache} instances on client level teardown and disconnect
 * (covering aborted joins, dimension transitions, and progress-screen disconnects that bypass
 * {@code ClientPlayerNetworkEvent.LoggingOut}).
 */
@Mixin(Minecraft.class)
public abstract class MinecraftEncoderCacheMixin {
    @Inject(
            method = {
                    "clearClientLevel(Lnet/minecraft/client/gui/screens/Screen;)V",
                    "disconnect(Lnet/minecraft/client/gui/screens/Screen;ZZ)V"
            },
            at = @At("RETURN")
    )
    private void oalgocraft$clearEncoderCachesOnClientLevelTeardown(CallbackInfo ci) {
        EncoderCacheRegistry.clearAll("client-clear-level");
    }
}
