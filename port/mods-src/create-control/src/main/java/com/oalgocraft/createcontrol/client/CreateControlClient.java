package com.oalgocraft.createcontrol.client;

import com.oalgocraft.createcontrol.CreateControl;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.fml.common.Mod;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.common.NeoForge;

/** Registers client-only lifecycle hooks so screen state is released on disconnect. */
@Mod(value = CreateControl.MOD_ID, dist = Dist.CLIENT)
public final class CreateControlClient {
    public CreateControlClient() {
        NeoForge.EVENT_BUS.addListener(CreateControlClient::onLoggingOut);
    }

    private static void onLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        ControlClient.onDisconnect();
    }
}
