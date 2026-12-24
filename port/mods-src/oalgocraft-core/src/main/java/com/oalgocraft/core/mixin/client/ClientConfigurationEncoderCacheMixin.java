package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.mem.EncoderCacheRegistry;
import net.minecraft.client.multiplayer.ClientConfigurationPacketListenerImpl;
import net.minecraft.network.protocol.configuration.ClientboundFinishConfigurationPacket;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Clears all tracked {@code EncoderCache} instances when client configuration finishes and the
 * client transitions to freshly synchronized registries.
 */
@Mixin(ClientConfigurationPacketListenerImpl.class)
public abstract class ClientConfigurationEncoderCacheMixin {
    @Inject(
            method = "handleConfigurationFinished(Lnet/minecraft/network/protocol/configuration/ClientboundFinishConfigurationPacket;)V",
            at = @At("RETURN")
    )
    private void oalgocraft$clearEncoderCachesOnConfigFinish(
            ClientboundFinishConfigurationPacket packet,
            CallbackInfo ci) {
        EncoderCacheRegistry.clearAll("client-configuration-finished");
    }
}
