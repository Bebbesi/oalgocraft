package com.oalgocraft.createcontrol.model;

import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.ComponentSerialization;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.resources.Identifier;

/**
 * One row of the list.
 *
 * @param id     server-side handle, the only thing a client sends back to act on a machine
 * @param block  block used for the icon and the search
 * @param owner  name of the player who placed it, empty when unknown
 * @param pos    empty when the viewer may not see it, or when a train has no position
 * @param micros server-thread time in microseconds per tick
 * @param stress stress units: negative when used, positive when produced
 */
public record MachineEntry(int id, MachineCategory category, Identifier block, Component name, String owner, Identifier dimension,
                           Optional<BlockPos> pos, float micros, float rpm, float stress) {
    private static final int MAX_OWNER = 64;
    public static final StreamCodec<RegistryFriendlyByteBuf, MachineEntry> STREAM_CODEC =
            codec(ComponentSerialization.STREAM_CODEC);

    public MachineEntry {
        // Fake players of other mods can have any name, and one that is too long would disconnect the viewer.
        owner = owner.length() > MAX_OWNER ? owner.substring(0, MAX_OWNER) : owner;
    }

    public static StreamCodec<RegistryFriendlyByteBuf, MachineEntry> codec(
            StreamCodec<? super RegistryFriendlyByteBuf, Component> componentCodec) {
        return StreamCodec.of(
                (buf, entry) -> entry.write(buf, componentCodec),
                buf -> read(buf, componentCodec));
    }

    private static MachineEntry read(RegistryFriendlyByteBuf buf,
                                     StreamCodec<? super RegistryFriendlyByteBuf, Component> componentCodec) {
        return new MachineEntry(buf.readVarInt(), buf.readEnum(MachineCategory.class), buf.readIdentifier(),
                componentCodec.decode(buf), buf.readUtf(MAX_OWNER), buf.readIdentifier(),
                buf.readBoolean() ? Optional.of(buf.readBlockPos()) : Optional.empty(), buf.readFloat(), buf.readFloat(), buf.readFloat());
    }

    private void write(RegistryFriendlyByteBuf buf,
                       StreamCodec<? super RegistryFriendlyByteBuf, Component> componentCodec) {
        buf.writeVarInt(this.id);
        buf.writeEnum(this.category);
        buf.writeIdentifier(this.block);
        componentCodec.encode(buf, this.name);
        buf.writeUtf(this.owner, MAX_OWNER);
        buf.writeIdentifier(this.dimension);
        buf.writeBoolean(this.pos.isPresent());
        this.pos.ifPresent(buf::writeBlockPos);
        buf.writeFloat(this.micros);
        buf.writeFloat(this.rpm);
        buf.writeFloat(this.stress);
    }

    public MachineEntry withoutPosition() {
        return new MachineEntry(this.id, this.category, this.block, this.name, this.owner, this.dimension, Optional.empty(),
                this.micros, this.rpm, this.stress);
    }
}
