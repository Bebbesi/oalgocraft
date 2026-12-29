package com.oalgocraft.createcontrol.net;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import com.oalgocraft.createcontrol.model.MachineCategory;
import com.oalgocraft.createcontrol.model.MachineQuery;
import com.oalgocraft.createcontrol.model.MachineSort;
import io.netty.buffer.Unpooled;
import java.util.Collections;
import java.util.List;
import java.util.Optional;
import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.resources.Identifier;
import org.junit.jupiter.api.Test;

class PayloadCodecTest {
    @Test
    void queryRoundTrip() {
        MachineQuery query = new MachineQuery("press", List.of(Identifier.fromNamespaceAndPath("create", "mechanical_press")),
                Optional.of(MachineCategory.MACHINE), MachineSort.OWNER, false, 12, 20);
        FriendlyByteBuf buf = new FriendlyByteBuf(Unpooled.buffer());
        QueryPayload.STREAM_CODEC.encode(buf, new QueryPayload(query));
        assertEquals(query, QueryPayload.STREAM_CODEC.decode(buf).query());
        assertEquals(0, buf.readableBytes());
    }

    @Test
    void actionRoundTrip() {
        ActionPayload payload = new ActionPayload(ActionPayload.Action.DELETE, List.of(3, 700, 12), true);
        FriendlyByteBuf buf = new FriendlyByteBuf(Unpooled.buffer());
        ActionPayload.STREAM_CODEC.encode(buf, payload);
        assertEquals(payload, ActionPayload.STREAM_CODEC.decode(buf));
        assertEquals(0, buf.readableBytes());
    }

    @Test
    void tooManyIdsAreRefused() {
        FriendlyByteBuf buf = new FriendlyByteBuf(Unpooled.buffer());
        buf.writeEnum(ActionPayload.Action.DELETE);
        buf.writeVarInt(ActionPayload.MAX_IDS + 1);
        Collections.nCopies(ActionPayload.MAX_IDS + 1, 1).forEach(buf::writeVarInt);
        buf.writeBoolean(false);
        assertThrows(RuntimeException.class, () -> ActionPayload.STREAM_CODEC.decode(buf));
    }
}
