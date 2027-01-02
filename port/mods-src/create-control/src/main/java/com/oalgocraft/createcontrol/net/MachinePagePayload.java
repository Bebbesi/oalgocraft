package com.oalgocraft.createcontrol.net;

import com.oalgocraft.createcontrol.model.MachineEntry;
import com.oalgocraft.createcontrol.model.MachineQuery;
import java.util.List;
import java.util.Optional;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.ComponentSerialization;
import net.minecraft.network.codec.ByteBufCodecs;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;

/**
 * Server to client: the rows a viewer asked for.
 *
 * @param open        open the screen (answer to the command); otherwise only refresh an open one
 * @param admin       show the delete and teleport buttons; the server checks the name again on every action
 * @param measuring   no complete measurement yet, the times are still zero
 * @param matchMicros time per tick of everything that matches the search
 * @param totalMicros time per tick of all machines
 * @param mspt        average tick time of the whole server, in milliseconds
 * @param notice      result of the viewer's last action
 */
public record MachinePagePayload(boolean open, boolean admin, boolean measuring, List<MachineEntry> rows, int offset, int matchCount,
                                 float matchMicros, int totalCount, float totalMicros, float mspt,
                                 Optional<Component> notice) implements CustomPacketPayload {
    public static final Type<MachinePagePayload> TYPE = new Type<>(ControlNetwork.id("machine_page"));
    public static final StreamCodec<RegistryFriendlyByteBuf, MachinePagePayload> STREAM_CODEC =
            codec(ComponentSerialization.STREAM_CODEC);

    static StreamCodec<RegistryFriendlyByteBuf, MachinePagePayload> codec(
            StreamCodec<? super RegistryFriendlyByteBuf, Component> componentCodec) {
        StreamCodec<RegistryFriendlyByteBuf, List<MachineEntry>> rowsCodec =
                MachineEntry.codec(componentCodec).apply(ByteBufCodecs.list(MachineQuery.MAX_LIMIT));
        return StreamCodec.of(
                (buf, payload) -> payload.write(buf, rowsCodec, componentCodec),
                buf -> read(buf, rowsCodec, componentCodec));
    }

    private static MachinePagePayload read(RegistryFriendlyByteBuf buf,
                                           StreamCodec<RegistryFriendlyByteBuf, List<MachineEntry>> rowsCodec,
                                           StreamCodec<? super RegistryFriendlyByteBuf, Component> componentCodec) {
        return new MachinePagePayload(buf.readBoolean(), buf.readBoolean(), buf.readBoolean(), rowsCodec.decode(buf), buf.readVarInt(),
                buf.readVarInt(), buf.readFloat(), buf.readVarInt(), buf.readFloat(), buf.readFloat(),
                buf.readBoolean() ? Optional.of(componentCodec.decode(buf)) : Optional.empty());
    }

    private void write(RegistryFriendlyByteBuf buf,
                       StreamCodec<RegistryFriendlyByteBuf, List<MachineEntry>> rowsCodec,
                       StreamCodec<? super RegistryFriendlyByteBuf, Component> componentCodec) {
        buf.writeBoolean(this.open);
        buf.writeBoolean(this.admin);
        buf.writeBoolean(this.measuring);
        rowsCodec.encode(buf, this.rows);
        buf.writeVarInt(this.offset);
        buf.writeVarInt(this.matchCount);
        buf.writeFloat(this.matchMicros);
        buf.writeVarInt(this.totalCount);
        buf.writeFloat(this.totalMicros);
        buf.writeFloat(this.mspt);
        buf.writeBoolean(this.notice.isPresent());
        this.notice.ifPresent(notice -> componentCodec.encode(buf, notice));
    }

    @Override
    public Type<? extends CustomPacketPayload> type() {
        return TYPE;
    }
}
