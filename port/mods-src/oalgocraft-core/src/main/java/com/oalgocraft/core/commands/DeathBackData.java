package com.oalgocraft.core.commands;

import com.mojang.serialization.Codec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.saveddata.SavedData;
import net.minecraft.world.level.saveddata.SavedDataType;

/**
 * Persists each player's latest {@code /back} death record across server restarts in Overworld
 * {@code DataStorage} under {@code oalgocraft_death_back}, including whether the entry was
 * already consumed so vanilla {@code getLastDeathLocation()} cannot spuriously re-arm after a restart.
 */
public final class DeathBackData extends SavedData {
    private static final int MAX_ENTRIES = 1024;

    public record DeathRecord(
            String dimension,
            int x,
            int y,
            int z,
            float yRot,
            float xRot,
            long epochMs,
            boolean gravePlaced,
            boolean used,
            String rawDimension,
            int rawX,
            int rawY,
            int rawZ,
            String deathId) {
        public static final Codec<DeathRecord> CODEC = RecordCodecBuilder.create(inst -> inst.group(
                Codec.STRING.fieldOf("dimension").forGetter(DeathRecord::dimension),
                Codec.INT.fieldOf("x").forGetter(DeathRecord::x),
                Codec.INT.fieldOf("y").forGetter(DeathRecord::y),
                Codec.INT.fieldOf("z").forGetter(DeathRecord::z),
                Codec.FLOAT.optionalFieldOf("y_rot", 0.0f).forGetter(DeathRecord::yRot),
                Codec.FLOAT.optionalFieldOf("x_rot", 0.0f).forGetter(DeathRecord::xRot),
                Codec.LONG.optionalFieldOf("epoch_ms", 0L).forGetter(DeathRecord::epochMs),
                Codec.BOOL.optionalFieldOf("grave_placed", false).forGetter(DeathRecord::gravePlaced),
                Codec.BOOL.optionalFieldOf("used", false).forGetter(DeathRecord::used),
                Codec.STRING.optionalFieldOf("raw_dimension", "").forGetter(DeathRecord::rawDimension),
                Codec.INT.optionalFieldOf("raw_x", 0).forGetter(DeathRecord::rawX),
                Codec.INT.optionalFieldOf("raw_y", 0).forGetter(DeathRecord::rawY),
                Codec.INT.optionalFieldOf("raw_z", 0).forGetter(DeathRecord::rawZ),
                Codec.STRING.optionalFieldOf("death_id", "").forGetter(DeathRecord::deathId)
        ).apply(inst, DeathRecord::new));

        public DeathRecord markUsed() {
            return new DeathRecord(
                    dimension, x, y, z, yRot, xRot, epochMs, gravePlaced, true,
                    rawDimension, rawX, rawY, rawZ, deathId);
        }

        public boolean matchesPos(String dimId, int px, int py, int pz) {
            if (dimId == null) return false;
            if (dimId.equals(dimension) && px == x && py == y && pz == z) {
                return true;
            }
            return !rawDimension.isEmpty()
                    && dimId.equals(rawDimension)
                    && px == rawX && py == rawY && pz == rawZ;
        }
    }

    private record PlayerEntry(String playerId, DeathRecord record) {
        static final Codec<PlayerEntry> CODEC = RecordCodecBuilder.create(inst -> inst.group(
                Codec.STRING.fieldOf("player_id").forGetter(PlayerEntry::playerId),
                DeathRecord.CODEC.fieldOf("record").forGetter(PlayerEntry::record)
        ).apply(inst, PlayerEntry::new));
    }

    public static final Codec<DeathBackData> CODEC = RecordCodecBuilder.create(inst -> inst.group(
            PlayerEntry.CODEC.listOf().optionalFieldOf("players", List.of()).forGetter(DeathBackData::toEntryList)
    ).apply(inst, DeathBackData::fromEntryList));

    public static final SavedDataType<DeathBackData> TYPE = new SavedDataType<>(
            Identifier.fromNamespaceAndPath("oalgocraft", "oalgocraft_death_back"),
            DeathBackData::new,
            CODEC);

    private final LinkedHashMap<UUID, DeathRecord> byPlayerId = new LinkedHashMap<>();

    public DeathBackData() {}

    private static DeathBackData fromEntryList(List<PlayerEntry> entries) {
        DeathBackData data = new DeathBackData();
        for (PlayerEntry entry : entries) {
            try {
                UUID id = UUID.fromString(entry.playerId());
                if (entry.record() != null) {
                    data.byPlayerId.put(id, entry.record());
                }
            } catch (IllegalArgumentException ignored) {
                // Ignore malformed UUIDs
            }
        }
        return data;
    }

    private synchronized List<PlayerEntry> toEntryList() {
        List<PlayerEntry> out = new ArrayList<>(byPlayerId.size());
        for (Map.Entry<UUID, DeathRecord> e : byPlayerId.entrySet()) {
            out.add(new PlayerEntry(e.getKey().toString(), e.getValue()));
        }
        return out;
    }

    public static DeathBackData get(MinecraftServer server) {
        if (server == null) return null;
        ServerLevel overworld = server.overworld();
        if (overworld == null) return null;
        return overworld.getDataStorage().computeIfAbsent(TYPE);
    }

    public synchronized Optional<DeathRecord> get(UUID playerId) {
        if (playerId == null) return Optional.empty();
        return Optional.ofNullable(byPlayerId.get(playerId));
    }

    public synchronized void put(UUID playerId, DeathRecord record) {
        if (playerId == null || record == null) return;
        byPlayerId.remove(playerId);
        byPlayerId.put(playerId, record);
        while (byPlayerId.size() > MAX_ENTRIES) {
            Iterator<UUID> it = byPlayerId.keySet().iterator();
            if (!it.hasNext()) break;
            it.next();
            it.remove();
        }
        setDirty();
    }

    public synchronized boolean remove(UUID playerId) {
        if (playerId == null) return false;
        DeathRecord removed = byPlayerId.remove(playerId);
        if (removed != null) {
            setDirty();
            return true;
        }
        return false;
    }

    public synchronized void clearAll() {
        if (!byPlayerId.isEmpty()) {
            byPlayerId.clear();
            setDirty();
        }
    }

    public synchronized int size() {
        return byPlayerId.size();
    }
}
