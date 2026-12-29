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
    public static final StreamCodec<RegistryFriendlyByteBuf, MachineEntry> STREAM_CODEC =
            StreamCodec.ofMember(MachineEntry::write, MachineEntry::read);

    private static MachineEntry read(RegistryFriendlyByteBuf buf) {
        return new MachineEntry(buf.readVarInt(), buf.readEnum(MachineCategory.class), buf.readIdentifier(),
                ComponentSerialization.STREAM_CODEC.decode(buf), buf.readUtf(64), buf.readIdentifier(),
                buf.readBoolean() ? Optional.of(buf.readBlockPos()) : Optional.empty(), buf.readFloat(), buf.readFloat(), buf.readFloat());
    }

    private void write(RegistryFriendlyByteBuf buf) {
        buf.writeVarInt(this.id);
        buf.writeEnum(this.category);
        buf.writeIdentifier(this.block);
        ComponentSerialization.STREAM_CODEC.encode(buf, this.name);
        buf.writeUtf(this.owner, 64);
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
