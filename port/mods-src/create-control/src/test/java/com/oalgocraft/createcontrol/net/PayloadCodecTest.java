package com.oalgocraft.createcontrol.net;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.createcontrol.model.MachineCategory;
import com.oalgocraft.createcontrol.model.MachineEntry;
import com.oalgocraft.createcontrol.model.MachineQuery;
import com.oalgocraft.createcontrol.model.MachineSort;
import io.netty.buffer.Unpooled;
import java.util.Collections;
import java.util.List;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.RegistryAccess;
import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.chat.Component;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.network.connection.ConnectionType;
import org.junit.jupiter.api.Test;

class PayloadCodecTest {
    private static final StreamCodec<FriendlyByteBuf, Component> TEST_COMPONENT_CODEC =
            StreamCodec.of((buf, text) -> buf.writeUtf(text.getString()), buf -> Component.literal(buf.readUtf()));
    private static final StreamCodec<RegistryFriendlyByteBuf, MachineEntry> TEST_ENTRY_CODEC =
            MachineEntry.codec(TEST_COMPONENT_CODEC);
    private static final StreamCodec<RegistryFriendlyByteBuf, MachinePagePayload> TEST_PAGE_CODEC =
            MachinePagePayload.codec(TEST_COMPONENT_CODEC);

    private static RegistryFriendlyByteBuf newRegistryBuf() {
        return new RegistryFriendlyByteBuf(Unpooled.buffer(), RegistryAccess.EMPTY, ConnectionType.NEOFORGE);
    }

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

    @Test
    void machineEntryRoundTripAndOwnerTruncation() {
        String longOwner = "A".repeat(100);
        MachineEntry entry = new MachineEntry(42, MachineCategory.GENERATOR,
                Identifier.fromNamespaceAndPath("create", "water_wheel"),
                Component.literal("Water Wheel"), longOwner,
                Identifier.fromNamespaceAndPath("minecraft", "overworld"),
                Optional.of(new BlockPos(12, 64, -99)), 17.5F, 16.0F, 512.0F);
        assertEquals(64, entry.owner().length());

        RegistryFriendlyByteBuf buf = newRegistryBuf();
        TEST_ENTRY_CODEC.encode(buf, entry);
        assertEquals(entry, TEST_ENTRY_CODEC.decode(buf));
        assertEquals(0, buf.readableBytes());

        MachineEntry hidden = entry.withoutPosition();
        assertTrue(hidden.pos().isEmpty());
        RegistryFriendlyByteBuf hiddenBuf = newRegistryBuf();
        TEST_ENTRY_CODEC.encode(hiddenBuf, hidden);
        assertEquals(hidden, TEST_ENTRY_CODEC.decode(hiddenBuf));
        assertEquals(0, hiddenBuf.readableBytes());
    }

    @Test
    void machinePagePayloadRoundTripWithAndWithoutNotice() {
        MachineEntry row = new MachineEntry(7, MachineCategory.MACHINE,
                Identifier.fromNamespaceAndPath("create", "mechanical_press"),
                Component.literal("Mechanical Press"), "Alice",
                Identifier.fromNamespaceAndPath("minecraft", "the_nether"),
                Optional.of(new BlockPos(-4, 80, 19)), 33.25F, 64.0F, -512.0F);
        MachinePagePayload withNotice = new MachinePagePayload(true, true, false, List.of(row),
                0, 1, 33.25F, 5, 120.5F, 14.2F, Optional.of(Component.literal("Deleted: 1")));

        RegistryFriendlyByteBuf buf1 = newRegistryBuf();
        TEST_PAGE_CODEC.encode(buf1, withNotice);
        assertEquals(withNotice, TEST_PAGE_CODEC.decode(buf1));
        assertEquals(0, buf1.readableBytes());

        MachinePagePayload withoutNotice = new MachinePagePayload(false, false, true, List.of(),
                0, 0, 0F, 0, 0F, 9.5F, Optional.empty());
        RegistryFriendlyByteBuf buf2 = newRegistryBuf();
        TEST_PAGE_CODEC.encode(buf2, withoutNotice);
        assertEquals(withoutNotice, TEST_PAGE_CODEC.decode(buf2));
        assertEquals(0, buf2.readableBytes());
    }

    @Test
    void machinePagePayloadRefusesTooManyRows() {
        RegistryFriendlyByteBuf buf = newRegistryBuf();
        buf.writeBoolean(true);
        buf.writeBoolean(false);
        buf.writeBoolean(false);
        buf.writeVarInt(MachineQuery.MAX_LIMIT + 1);
        assertThrows(RuntimeException.class, () -> TEST_PAGE_CODEC.decode(buf));
    }
}
