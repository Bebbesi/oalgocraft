package com.oalgocraft.createcontrol.net;

import com.oalgocraft.createcontrol.model.MachineQuery;
import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;

/** Client to server: search, filter, sort or scroll. */
public record QueryPayload(MachineQuery query) implements CustomPacketPayload {
    public static final Type<QueryPayload> TYPE = new Type<>(ControlNetwork.id("query"));
    public static final StreamCodec<FriendlyByteBuf, QueryPayload> STREAM_CODEC =
            MachineQuery.STREAM_CODEC.map(QueryPayload::new, QueryPayload::query);

    @Override
    public Type<? extends CustomPacketPayload> type() {
        return TYPE;
    }
}
