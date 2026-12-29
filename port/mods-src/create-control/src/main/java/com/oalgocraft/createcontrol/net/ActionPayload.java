package com.oalgocraft.createcontrol.net;

import io.netty.buffer.ByteBuf;
import java.util.List;
import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.network.codec.ByteBufCodecs;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;

/**
 * Client to server: act on machines, by the ids of their rows.
 *
 * @param dropItems DELETE only: drop the block and its content instead of destroying them
 */
public record ActionPayload(Action action, List<Integer> ids, boolean dropItems) implements CustomPacketPayload {
    public static final int MAX_IDS = 256;
    public static final Type<ActionPayload> TYPE = new Type<>(ControlNetwork.id("action"));
    private static final StreamCodec<ByteBuf, List<Integer>> IDS = ByteBufCodecs.VAR_INT.apply(ByteBufCodecs.list(MAX_IDS));
    public static final StreamCodec<FriendlyByteBuf, ActionPayload> STREAM_CODEC = StreamCodec.of(
            (buf, payload) -> {
                buf.writeEnum(payload.action);
                IDS.encode(buf, payload.ids);
                buf.writeBoolean(payload.dropItems);
            },
            buf -> new ActionPayload(buf.readEnum(Action.class),
                    IDS.decode(buf),
                    buf.readBoolean()));

    @Override
    public Type<? extends CustomPacketPayload> type() {
        return TYPE;
    }

    public enum Action {
        DELETE,
        TELEPORT,
        /** The viewer closed the screen: stop measuring for them. */
        CLOSE
    }
}
