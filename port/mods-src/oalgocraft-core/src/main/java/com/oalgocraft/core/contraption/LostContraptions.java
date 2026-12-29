package com.oalgocraft.core.contraption;

import com.mojang.serialization.Codec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import net.minecraft.core.UUIDUtil;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.saveddata.SavedData;
import net.minecraft.world.level.saveddata.SavedDataType;

/** Lost contraptions of one dimension that left the loaded chunks, with the chunk to load to find them again. */
final class LostContraptions extends SavedData {
    private static final int MAX_ENTRIES = 256;

    record Entry(UUID id, double restX, double restY, double restZ, int chunkX, int chunkZ) {
        static final Codec<Entry> CODEC = RecordCodecBuilder.create(inst -> inst.group(
                UUIDUtil.STRING_CODEC.fieldOf("id").forGetter(Entry::id),
                Codec.DOUBLE.fieldOf("rest_x").forGetter(Entry::restX),
                Codec.DOUBLE.fieldOf("rest_y").forGetter(Entry::restY),
                Codec.DOUBLE.fieldOf("rest_z").forGetter(Entry::restZ),
                Codec.INT.fieldOf("chunk_x").forGetter(Entry::chunkX),
                Codec.INT.fieldOf("chunk_z").forGetter(Entry::chunkZ)
        ).apply(inst, Entry::new));
    }

    private static final Codec<LostContraptions> CODEC = RecordCodecBuilder.create(inst -> inst.group(
            Entry.CODEC.listOf().optionalFieldOf("contraptions", List.of()).forGetter(LostContraptions::entries)
    ).apply(inst, LostContraptions::new));

    static final SavedDataType<LostContraptions> TYPE = new SavedDataType<>(
            Identifier.fromNamespaceAndPath("oalgocraft", "oalgocraft_lost_contraptions"),
            LostContraptions::new,
            CODEC);

    private final Map<UUID, Entry> byId = new LinkedHashMap<>();

    LostContraptions() {}

    private LostContraptions(List<Entry> entries) {
        entries.forEach(entry -> byId.put(entry.id(), entry));
    }

    static LostContraptions get(ServerLevel level) {
        return level.getDataStorage().computeIfAbsent(TYPE);
    }

    List<Entry> entries() {
        return new ArrayList<>(byId.values());
    }

    boolean contains(UUID id) {
        return byId.containsKey(id);
    }

    void put(Entry entry) {
        byId.remove(entry.id());
        byId.put(entry.id(), entry);
        if (byId.size() > MAX_ENTRIES) {
            byId.remove(byId.keySet().iterator().next());
        }
        setDirty();
    }

    void remove(UUID id) {
        if (byId.remove(id) != null) {
            setDirty();
        }
    }
}
