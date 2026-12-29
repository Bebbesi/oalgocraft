package com.oalgocraft.createcontrol.net;

import com.oalgocraft.createcontrol.CreateControl;
import com.oalgocraft.createcontrol.client.ControlClient;
import com.oalgocraft.createcontrol.server.ControlServer;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerPlayer;
import net.neoforged.neoforge.network.event.RegisterPayloadHandlersEvent;

/** Handlers run on the main thread (the registrar's default). */
public final class ControlNetwork {
    private ControlNetwork() {
    }

    static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(CreateControl.MOD_ID, path);
    }

    public static void register(RegisterPayloadHandlersEvent event) {
        // Optional: a player without the mod can still join, and the command tells them what is missing.
        var registrar = event.registrar("1").optional();
        registrar.playToClient(MachinePagePayload.TYPE, MachinePagePayload.STREAM_CODEC, (payload, context) -> ControlClient.receive(payload));
        registrar.playToServer(QueryPayload.TYPE, QueryPayload.STREAM_CODEC,
                (payload, context) -> ControlServer.query((ServerPlayer) context.player(), payload.query()));
        registrar.playToServer(ActionPayload.TYPE, ActionPayload.STREAM_CODEC,
                (payload, context) -> ControlServer.act((ServerPlayer) context.player(), payload));
    }
}
