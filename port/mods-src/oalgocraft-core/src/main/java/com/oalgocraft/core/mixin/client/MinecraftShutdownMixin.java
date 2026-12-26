package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.resources.StripedZipFilePool;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Flags {@link StripedZipFilePool} as shutting down when the client stops or closes so in-flight
 * model reload workers exit cleanly instead of reopening stripes or logging {@code zip file closed}
 * storms against closed pack archives.
 */
@Mixin(Minecraft.class)
public abstract class MinecraftShutdownMixin {
    @Inject(method = {"stop", "close"}, at = @At("HEAD"))
    private void oalgocraft$markClientStopping(CallbackInfo ci) {
        StripedZipFilePool.markClientStopping();
    }
}
