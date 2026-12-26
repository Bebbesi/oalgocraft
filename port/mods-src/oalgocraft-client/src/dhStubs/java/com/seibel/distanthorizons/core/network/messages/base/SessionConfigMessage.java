package com.seibel.distanthorizons.core.network.messages.base;

import com.seibel.distanthorizons.core.multiplayer.config.SessionConfig;
import com.seibel.distanthorizons.core.network.messages.AbstractNetworkMessage;

public class SessionConfigMessage extends AbstractNetworkMessage {
    public SessionConfigMessage(SessionConfig config) {}
}
