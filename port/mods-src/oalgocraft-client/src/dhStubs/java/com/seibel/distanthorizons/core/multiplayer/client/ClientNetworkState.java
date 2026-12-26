package com.seibel.distanthorizons.core.multiplayer.client;

import com.seibel.distanthorizons.core.network.session.NetworkSession;

public class ClientNetworkState {
    private volatile boolean configReceived;

    public NetworkSession getSession() {
        return null;
    }

    public void sendConfigMessage(boolean resetConfigReceived) {}
}
