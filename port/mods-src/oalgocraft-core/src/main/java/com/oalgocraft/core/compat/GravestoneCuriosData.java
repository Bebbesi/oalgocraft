package com.oalgocraft.core.compat;

import com.mojang.serialization.Codec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.saveddata.SavedData;
import net.minecraft.world.level.saveddata.SavedDataType;

/**
 * Persists lightweight Curios slot placement hints per Gravestone {@code Death.getId()} UUID across server restarts.
 *
 * <p>Only stores primitive slot metadata ({@code slotId}, {@code slotIndex}, {@code cosmetic}, {@code itemId},
 * {@code count}); the actual {@code ItemStack}s remain safely owned and serialized by Gravestone itself in
 * {@code Death.getAdditionalItems()}, eliminating any possibility of item loss or duplication.
 */
public final class GravestoneCuriosData extends SavedData {
    private static final int MAX_ENTRIES = 512;

    public record SlotHint(String slotId, int slotIndex, boolean cosmetic, String itemId, int count) {
        public static final Codec<SlotHint> CODEC = RecordCodecBuilder.create(inst -> inst.group(
                Codec.STRING.fieldOf("slot").forGetter(SlotHint::slotId),
                Codec.INT.fieldOf("index").forGetter(SlotHint::slotIndex),
                Codec.BOOL.optionalFieldOf("cosmetic", false).forGetter(SlotHint::cosmetic),
                Codec.STRING.fieldOf("item").forGetter(SlotHint::itemId),
                Codec.INT.optionalFieldOf("count", 1).forGetter(SlotHint::count)
        ).apply(inst, SlotHint::new));
    }

    private record DeathEntry(String deathId, List<SlotHint> hints) {
        static final Codec<DeathEntry> CODEC = RecordCodecBuilder.create(inst -> inst.group(
                Codec.STRING.fieldOf("death_id").forGetter(DeathEntry::deathId),
                SlotHint.CODEC.listOf().fieldOf("hints").forGetter(DeathEntry::hints)
        ).apply(inst, DeathEntry::new));
    }

    public static final Codec<GravestoneCuriosData> CODEC = RecordCodecBuilder.create(inst -> inst.group(
            DeathEntry.CODEC.listOf().optionalFieldOf("deaths", List.of()).forGetter(GravestoneCuriosData::toEntryList)
    ).apply(inst, GravestoneCuriosData::fromEntryList));

    public static final SavedDataType<GravestoneCuriosData> TYPE = new SavedDataType<>(
            Identifier.fromNamespaceAndPath("oalgocraft", "gravestone_curios"),
            GravestoneCuriosData::new,
            CODEC);

    private final LinkedHashMap<UUID, List<SlotHint>> byDeathId = new LinkedHashMap<>();

    public GravestoneCuriosData() {
    }

    private static GravestoneCuriosData fromEntryList(List<DeathEntry> entries) {
        GravestoneCuriosData data = new GravestoneCuriosData();
        for (DeathEntry entry : entries) {
            try {
                UUID id = UUID.fromString(entry.deathId());
                if (!entry.hints().isEmpty()) {
                    data.byDeathId.put(id, List.copyOf(entry.hints()));
                }
            } catch (IllegalArgumentException ignored) {
                // Ignore malformed UUIDs
            }
        }
        return data;
    }

    private synchronized List<DeathEntry> toEntryList() {
        List<DeathEntry> out = new ArrayList<>(byDeathId.size());
        for (Map.Entry<UUID, List<SlotHint>> e : byDeathId.entrySet()) {
            out.add(new DeathEntry(e.getKey().toString(), e.getValue()));
        }
        return out;
    }

    public static GravestoneCuriosData get(MinecraftServer server) {
        if (server == null) return null;
        ServerLevel overworld = server.overworld();
        if (overworld == null) return null;
        return overworld.getDataStorage().computeIfAbsent(TYPE);
    }

    public synchronized void put(UUID deathId, List<SlotHint> hints) {
        if (deathId == null || hints == null || hints.isEmpty()) return;
        byDeathId.remove(deathId);
        byDeathId.put(deathId, List.copyOf(hints));
        while (byDeathId.size() > MAX_ENTRIES) {
            Iterator<UUID> it = byDeathId.keySet().iterator();
            if (!it.hasNext()) break;
            it.next();
            it.remove();
        }
        setDirty();
    }

    public synchronized List<SlotHint> remove(UUID deathId) {
        if (deathId == null) return List.of();
        List<SlotHint> removed = byDeathId.remove(deathId);
        if (removed != null) {
            setDirty();
            return removed;
        }
        return List.of();
    }

    public synchronized int size() {
        return byDeathId.size();
    }
}
