package com.oalgocraft.core.mem;

import com.oalgocraft.core.OalgoCraft;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;

/**
 * Client-side lifecycle hook that clears {@link EncoderCacheRegistry} and invalidates
 * {@link CreativeTabMemoCache} when disconnecting from a server or singleplayer world.
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID, value = Dist.CLIENT)
public final class ClientMemOptEvents {
    private ClientMemOptEvents() {}

    @SubscribeEvent
    public static void onClientLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        EncoderCacheRegistry.clearAll("client-disconnect");
    }
}
