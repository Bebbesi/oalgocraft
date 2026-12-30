package com.oalgocraft.createcontrol.model;

import io.netty.buffer.ByteBuf;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.Set;
import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.network.codec.ByteBufCodecs;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.resources.Identifier;

/**
 * What a viewer wants to see. The server filters, sorts and cuts the list, so a big server never sends all of it.
 *
 * @param nameMatches blocks whose name in the viewer's language matches the search (the server only knows English)
 */
public record MachineQuery(String search, List<Identifier> nameMatches, Optional<MachineCategory> category, MachineSort sort,
                           boolean descending, int offset, int limit) {
    public static final int MAX_SEARCH = 64;
    public static final int MAX_NAME_MATCHES = 512;
    public static final int MAX_LIMIT = 64;
    public static final MachineQuery DEFAULT = new MachineQuery("", List.of(), Optional.empty(), MachineSort.COST, true, 0, 20);

    private static final StreamCodec<ByteBuf, List<Identifier>> BLOCKS = Identifier.STREAM_CODEC.apply(ByteBufCodecs.list(MAX_NAME_MATCHES));
    public static final StreamCodec<FriendlyByteBuf, MachineQuery> STREAM_CODEC = StreamCodec.ofMember(MachineQuery::write, MachineQuery::read);

    public MachineQuery {
        search = search.strip().toLowerCase(Locale.ROOT);
        // Some letters become two in lower case.
        search = search.length() > MAX_SEARCH ? search.substring(0, MAX_SEARCH) : search;
        nameMatches = List.copyOf(nameMatches);
        offset = Math.max(0, offset);
        limit = Math.clamp(limit, 1, MAX_LIMIT);
    }

    private static MachineQuery read(FriendlyByteBuf buf) {
        return new MachineQuery(buf.readUtf(MAX_SEARCH),
                BLOCKS.decode(buf),
                buf.readBoolean() ? Optional.of(buf.readEnum(MachineCategory.class)) : Optional.empty(),
                buf.readEnum(MachineSort.class), buf.readBoolean(), buf.readVarInt(), buf.readVarInt());
    }

    private void write(FriendlyByteBuf buf) {
        buf.writeUtf(this.search, MAX_SEARCH);
        BLOCKS.encode(buf, this.nameMatches);
        buf.writeBoolean(this.category.isPresent());
        this.category.ifPresent(buf::writeEnum);
        buf.writeEnum(this.sort);
        buf.writeBoolean(this.descending);
        buf.writeVarInt(this.offset);
        buf.writeVarInt(this.limit);
    }

    /** The rows to send, and totals over everything that matches. */
    public Result apply(List<MachineEntry> machines) {
        Set<Identifier> blocks = this.nameMatches.isEmpty() ? Set.of() : Set.copyOf(this.nameMatches);
        List<MachineEntry> matching = new ArrayList<>();
        double micros = 0;
        for (int i = 0, n = machines.size(); i < n; i++) {
            MachineEntry machine = machines.get(i);
            if (this.matches(machine, blocks)) {
                matching.add(machine);
                micros += machine.micros();
            }
        }
        matching.sort(this.sort.comparator(this.descending));
        int from = Math.min(this.offset, Math.max(0, matching.size() - this.limit));
        int to = Math.min(matching.size(), from + this.limit);
        return new Result(List.copyOf(matching.subList(from, to)), from, matching.size(), (float) micros);
    }

    private boolean matches(MachineEntry machine, Set<Identifier> blocks) {
        if (this.category.isPresent() && this.category.get() != machine.category()) {
            return false;
        }
        return this.search.isEmpty()
                || blocks.contains(machine.block())
                || machine.owner().toLowerCase(Locale.ROOT).contains(this.search)
                || machine.block().toString().contains(this.search)
                || machine.name().getString().toLowerCase(Locale.ROOT).contains(this.search);
    }

    /** @param offset index of the first row, moved back when the list became shorter than the asked offset */
    public record Result(List<MachineEntry> rows, int offset, int count, float micros) {
    }
}
