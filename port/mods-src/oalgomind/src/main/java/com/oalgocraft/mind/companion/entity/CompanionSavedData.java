package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.serialization.Codec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import com.oalgocraft.mind.api.JsonUtil;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.datafix.DataFixTypes;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.saveddata.SavedData;
import net.minecraft.world.level.saveddata.SavedDataType;
import org.jetbrains.annotations.Nullable;

/**
 * Overworld {@link SavedData} index persisting living {@link OalgoCompanionEntity} metadata
 * (last-known dimension, coordinates, owner, profile, and outfit snapshot) across chunk unloads,
 * dimension transfers, and server restarts.
 * <p>
 * Records are preserved on non-destructive removals ({@code UNLOADED_TO_CHUNK},
 * {@code CHANGED_DIMENSION}) and removed only on destructive removals ({@code KILLED},
 * {@code DISCARDED}), enabling automatic chunk-reclaim and respawn recovery.
 */
public final class CompanionSavedData extends SavedData {
    private static final int MAX_RECORDS = 512;

    public static final Identifier STORAGE_ID =
            Identifier.fromNamespaceAndPath("oalgomind", "companions");

    /**
     * Immutable persistent record for a single living companion.
     */
    public record SavedCompanionRecord(
            UUID uuid,
            String profileId,
            String name,
            String ownerUuid,
            String ownerName,
            String dimensionId,
            double x,
            double y,
            double z,
            long lastSeenMs,
            String outfitJson,
            CompanionInventory.SavedSnapshot inventory
    ) {
        public SavedCompanionRecord(
                UUID uuid,
                String profileId,
                String name,
                String ownerUuid,
                String ownerName,
                String dimensionId,
                double x,
                double y,
                double z,
                long lastSeenMs,
                String outfitJson
        ) {
            this(uuid, profileId, name, ownerUuid, ownerName, dimensionId, x, y, z, lastSeenMs, outfitJson,
                    CompanionInventory.SavedSnapshot.EMPTY);
        }

        public SavedCompanionRecord {
            profileId = profileId == null ? CompanionProfile.defaultPreset().id() : profileId;
            name = (name == null || name.isBlank()) ? "Companion" : name.trim();
            ownerUuid = ownerUuid == null ? "" : ownerUuid.trim();
            ownerName = ownerName == null ? "" : ownerName.trim();
            dimensionId = (dimensionId == null || dimensionId.isBlank())
                    ? "minecraft:overworld" : dimensionId.trim();
            x = Double.isFinite(x) ? x : 0.0;
            y = Double.isFinite(y) ? y : 64.0;
            z = Double.isFinite(z) ? z : 0.0;
            lastSeenMs = Math.max(0L, lastSeenMs);
            outfitJson = outfitJson == null ? "{}" : outfitJson;
            inventory = inventory == null ? CompanionInventory.SavedSnapshot.EMPTY : inventory;
        }

        public static final Codec<SavedCompanionRecord> CODEC = RecordCodecBuilder.create(inst -> inst.group(
                Codec.STRING.fieldOf("uuid").forGetter(r -> r.uuid().toString()),
                Codec.STRING.optionalFieldOf("profile_id", CompanionProfile.defaultPreset().id())
                        .forGetter(SavedCompanionRecord::profileId),
                Codec.STRING.optionalFieldOf("name", "Companion").forGetter(SavedCompanionRecord::name),
                Codec.STRING.optionalFieldOf("owner_uuid", "").forGetter(SavedCompanionRecord::ownerUuid),
                Codec.STRING.optionalFieldOf("owner_name", "").forGetter(SavedCompanionRecord::ownerName),
                Codec.STRING.optionalFieldOf("dimension_id", "minecraft:overworld")
                        .forGetter(SavedCompanionRecord::dimensionId),
                Codec.DOUBLE.optionalFieldOf("x", 0.0).forGetter(SavedCompanionRecord::x),
                Codec.DOUBLE.optionalFieldOf("y", 64.0).forGetter(SavedCompanionRecord::y),
                Codec.DOUBLE.optionalFieldOf("z", 0.0).forGetter(SavedCompanionRecord::z),
                Codec.LONG.optionalFieldOf("last_seen_ms", 0L).forGetter(SavedCompanionRecord::lastSeenMs),
                Codec.STRING.optionalFieldOf("outfit_json", "{}").forGetter(SavedCompanionRecord::outfitJson),
                CompanionInventory.SavedSnapshot.CODEC
                        .optionalFieldOf("inventory", CompanionInventory.SavedSnapshot.EMPTY)
                        .forGetter(SavedCompanionRecord::inventory)
        ).apply(inst, (uuidStr, profileId, name, ownerUuid, ownerName, dimId, x, y, z, lastSeenMs, outfitJson, inv) -> {
            UUID parsed;
            try {
                parsed = UUID.fromString(uuidStr);
            } catch (IllegalArgumentException e) {
                parsed = UUID.randomUUID();
            }
            return new SavedCompanionRecord(
                    parsed, profileId, name, ownerUuid, ownerName, dimId, x, y, z, lastSeenMs, outfitJson, inv);
        }));

        public Optional<UUID> ownerUuidParsed() {
            return CompanionProfile.parseOwnerUuid(ownerUuid);
        }

        public boolean isOwnedBy(@Nullable UUID candidateOwner) {
            if (candidateOwner == null) {
                return false;
            }
            return ownerUuidParsed().map(candidateOwner::equals).orElse(false);
        }

        public int chunkX() {
            return Math.floorDiv((int) Math.floor(x), 16);
        }

        public int chunkZ() {
            return Math.floorDiv((int) Math.floor(z), 16);
        }

        public SavedCompanionRecord withLocation(String nextDim, double nx, double ny, double nz, long nowMs) {
            return new SavedCompanionRecord(
                    uuid, profileId, name, ownerUuid, ownerName, nextDim, nx, ny, nz, nowMs, outfitJson, inventory);
        }

        /**
         * Captures a persistent record from a live {@link OalgoCompanionEntity}, including its
         * full 36-slot main + 4-slot armor + offhand inventory snapshot.
         */
        public static SavedCompanionRecord fromEntity(OalgoCompanionEntity entity) {
            CompanionProfile p = entity.getProfile();
            String dim = entity.level() != null
                    ? entity.level().dimension().identifier().toString()
                    : "minecraft:overworld";
            return new SavedCompanionRecord(
                    entity.getUUID(),
                    p.id(),
                    entity.getCompanionName(),
                    entity.getOwnerUuidStr(),
                    p.ownerName(),
                    dim,
                    entity.getX(),
                    entity.getY(),
                    entity.getZ(),
                    System.currentTimeMillis(),
                    serializeOutfitJson(p, entity.getCombatStyle()),
                    entity.getInventory().toSavedSnapshot()
            );
        }

        /**
         * Serializes full profile/outfit attributes into compact JSON for respawn restoration.
         */
        public static String serializeOutfitJson(CompanionProfile p, @Nullable String combatStyle) {
            CompanionProfile safe = p != null ? p : CompanionProfile.defaultPreset();
            JsonObject o = new JsonObject();
            o.addProperty("role", safe.role());
            o.addProperty("skinId", safe.skinId());
            o.addProperty("slim", safe.slim());
            o.addProperty("personality", safe.personality());
            o.addProperty("aiMode", safe.aiMode());
            o.addProperty("autoChat", safe.autoChat());
            o.addProperty("voiceEnabled", safe.voiceEnabled());
            o.addProperty("fbxModel", safe.fbxModel());
            o.addProperty("fbxPose", safe.fbxPose());
            o.addProperty("fbxMenuJson", safe.fbxMenuJson());
            o.addProperty("fbxGoGoLocoJson", safe.fbxGoGoLocoJson());
            o.addProperty("autoEmotes", safe.autoEmotes());
            o.addProperty("autoIdlePose", safe.autoIdlePose());
            o.addProperty("idleDelaySec", safe.idleDelaySec());
            o.addProperty("favoriteOutfitsJson", CompanionProfile.serializeFavoriteOutfitsJson(safe.favoriteOutfits()));
            o.addProperty("voiceProfileJson", safe.voiceProfile().toJsonString());
            o.addProperty("combatStyle", OalgoCompanionEntity.normalizeCombatStyle(combatStyle));
            return o.toString();
        }

        /**
         * Rebuilds a {@link CompanionProfile} from this saved record for respawn fallback.
         */
        public CompanionProfile toRestoredProfile() {
            CompanionProfile base = CompanionProfile.findPreset(profileId)
                    .orElseGet(CompanionProfile::defaultPreset);
            JsonObject o = parseOutfitObject(outfitJson);
            String role = JsonUtil.getString(o, "role", base.role());
            String skinId = JsonUtil.getString(o, "skinId", base.skinId());
            boolean slim = JsonUtil.getBool(o, "slim", base.slim());
            String personality = JsonUtil.getString(o, "personality", base.personality());
            String aiMode = JsonUtil.getString(o, "aiMode", base.aiMode());
            boolean autoChat = JsonUtil.getBool(o, "autoChat", base.autoChat());
            boolean voiceEnabled = JsonUtil.getBool(o, "voiceEnabled", base.voiceEnabled());
            String fbxModel = JsonUtil.getString(o, "fbxModel", base.fbxModel());
            String fbxPose = JsonUtil.getString(o, "fbxPose", base.fbxPose());
            String fbxMenuJson = JsonUtil.getString(o, "fbxMenuJson", base.fbxMenuJson());
            String fbxGoGoLocoJson = JsonUtil.getString(o, "fbxGoGoLocoJson", base.fbxGoGoLocoJson());
            boolean autoEmotes = JsonUtil.getBool(o, "autoEmotes", base.autoEmotes());
            boolean autoIdlePose = JsonUtil.getBool(o, "autoIdlePose", base.autoIdlePose());
            int idleDelaySec = JsonUtil.getInt(o, "idleDelaySec", base.idleDelaySec());
            Map<String, String> favs = o.has("favoriteOutfitsJson")
                    ? CompanionProfile.parseFavoriteOutfitsJson(JsonUtil.getString(o, "favoriteOutfitsJson", "{}"))
                    : base.favoriteOutfits();
            CompanionProfile.VoiceProfile vp = o.has("voiceProfileJson")
                    ? CompanionProfile.VoiceProfile.parse(JsonUtil.getString(o, "voiceProfileJson", ""))
                    : base.voiceProfile();
            return new CompanionProfile(
                    profileId,
                    name,
                    role,
                    skinId,
                    slim,
                    personality,
                    aiMode,
                    autoChat,
                    voiceEnabled,
                    ownerUuid,
                    ownerName,
                    fbxModel,
                    fbxPose,
                    fbxMenuJson,
                    fbxGoGoLocoJson,
                    autoEmotes,
                    autoIdlePose,
                    idleDelaySec,
                    favs,
                    vp
            );
        }

        public String restoredCombatStyle() {
            JsonObject o = parseOutfitObject(outfitJson);
            return OalgoCompanionEntity.normalizeCombatStyle(
                    JsonUtil.getString(o, "combatStyle", OalgoCompanionEntity.COMBAT_STYLE_AUTO));
        }

        private static JsonObject parseOutfitObject(String raw) {
            if (raw == null || raw.isBlank()) {
                return new JsonObject();
            }
            try {
                JsonElement el = JsonParser.parseString(raw);
                return el != null && el.isJsonObject() ? el.getAsJsonObject() : new JsonObject();
            } catch (Throwable ignored) {
                return new JsonObject();
            }
        }
    }

    public static final Codec<CompanionSavedData> CODEC = RecordCodecBuilder.create(inst -> inst.group(
            SavedCompanionRecord.CODEC.listOf()
                    .optionalFieldOf("companions", List.of())
                    .forGetter(CompanionSavedData::toRecordList)
    ).apply(inst, CompanionSavedData::fromRecordList));

    public static final SavedDataType<CompanionSavedData> TYPE = new SavedDataType<>(
            STORAGE_ID,
            CompanionSavedData::new,
            CODEC,
            DataFixTypes.SAVED_DATA_COMMAND_STORAGE
    );

    private final LinkedHashMap<UUID, SavedCompanionRecord> records = new LinkedHashMap<>();

    public CompanionSavedData() {
    }

    private static CompanionSavedData fromRecordList(List<SavedCompanionRecord> list) {
        CompanionSavedData data = new CompanionSavedData();
        if (list != null) {
            for (SavedCompanionRecord rec : list) {
                if (rec != null && rec.uuid() != null) {
                    data.records.put(rec.uuid(), rec);
                }
            }
        }
        return data;
    }

    private synchronized List<SavedCompanionRecord> toRecordList() {
        return new ArrayList<>(records.values());
    }

    /**
     * Pure-Java lifecycle predicate: returns {@code true} when a removal reason is non-destructive
     * ({@code UNLOADED_TO_CHUNK}, {@code CHANGED_DIMENSION}) and the persistent record MUST be
     * preserved, and {@code false} for destructive removals ({@code KILLED}, {@code DISCARDED}).
     */
    public static boolean shouldPreserveOnRemoval(@Nullable Entity.RemovalReason reason) {
        return reason == null || !reason.shouldDestroy();
    }

    /**
     * Retrieves (or creates) the Overworld {@link CompanionSavedData} instance for {@code server}.
     */
    public static @Nullable CompanionSavedData get(@Nullable MinecraftServer server) {
        if (server == null) {
            return null;
        }
        ServerLevel overworld = server.overworld();
        if (overworld == null) {
            return null;
        }
        return overworld.getDataStorage().computeIfAbsent(TYPE);
    }

    public synchronized void upsert(@Nullable SavedCompanionRecord record) {
        if (record == null || record.uuid() == null) {
            return;
        }
        records.remove(record.uuid());
        records.put(record.uuid(), record);
        while (records.size() > MAX_RECORDS) {
            UUID oldest = records.keySet().iterator().next();
            records.remove(oldest);
        }
        setDirty();
    }

    public synchronized boolean remove(@Nullable UUID uuid) {
        if (uuid == null) {
            return false;
        }
        SavedCompanionRecord removed = records.remove(uuid);
        if (removed != null) {
            setDirty();
            return true;
        }
        return false;
    }

    /**
     * Applies removal-reason semantics directly: preserves/updates {@code latestSnapshot} when
     * {@link #shouldPreserveOnRemoval(Entity.RemovalReason)} is true, or deletes {@code uuid}
     * when destructive.
     *
     * @return {@code true} if the record was preserved, {@code false} if it was removed
     */
    public synchronized boolean applyRemovalSemantics(
            @Nullable UUID uuid,
            @Nullable Entity.RemovalReason reason,
            @Nullable SavedCompanionRecord latestSnapshot
    ) {
        if (shouldPreserveOnRemoval(reason)) {
            if (latestSnapshot != null) {
                upsert(latestSnapshot);
            }
            return true;
        }
        remove(uuid);
        return false;
    }

    public synchronized Optional<SavedCompanionRecord> get(@Nullable UUID uuid) {
        if (uuid == null) {
            return Optional.empty();
        }
        return Optional.ofNullable(records.get(uuid));
    }

    public synchronized int size() {
        return records.size();
    }

    public synchronized List<SavedCompanionRecord> allRecords() {
        List<SavedCompanionRecord> out = new ArrayList<>(records.values());
        out.sort(Comparator.comparingLong(SavedCompanionRecord::lastSeenMs).reversed());
        return out;
    }

    public synchronized List<SavedCompanionRecord> findForOwner(@Nullable UUID ownerUuid) {
        if (ownerUuid == null) {
            return List.of();
        }
        List<SavedCompanionRecord> out = new ArrayList<>();
        for (SavedCompanionRecord r : records.values()) {
            if (r.isOwnedBy(ownerUuid)) {
                out.add(r);
            }
        }
        out.sort(Comparator.comparingLong(SavedCompanionRecord::lastSeenMs).reversed());
        return out;
    }

    /**
     * Finds the best matching saved companion record by UUID, exact/prefix name, or owner.
     * When {@code restrictToOwner} is {@code true}, only records owned by {@code ownerUuid} are eligible.
     */
    public synchronized Optional<SavedCompanionRecord> findMatching(
            @Nullable UUID ownerUuid,
            @Nullable String nameOrUuid,
            boolean restrictToOwner
    ) {
        if (records.isEmpty()) {
            return Optional.empty();
        }
        String query = nameOrUuid == null ? "" : nameOrUuid.trim();
        if (!query.isEmpty()) {
            Optional<UUID> parsed = CompanionProfile.parseOwnerUuid(query);
            if (parsed.isPresent()) {
                SavedCompanionRecord byId = records.get(parsed.get());
                if (byId != null && (!restrictToOwner || byId.isOwnedBy(ownerUuid))) {
                    return Optional.of(byId);
                }
                return Optional.empty();
            }

            String lower = query.toLowerCase(Locale.ROOT);
            SavedCompanionRecord ownedExact = null;
            SavedCompanionRecord globalExact = null;
            SavedCompanionRecord ownedPrefix = null;
            SavedCompanionRecord globalPrefix = null;

            for (SavedCompanionRecord r : allRecords()) {
                boolean owned = ownerUuid != null && r.isOwnedBy(ownerUuid);
                if (restrictToOwner && !owned) {
                    continue;
                }
                String nameLower = r.name().toLowerCase(Locale.ROOT);
                if (nameLower.equals(lower)) {
                    if (owned && ownedExact == null) {
                        ownedExact = r;
                    } else if (globalExact == null) {
                        globalExact = r;
                    }
                } else if (nameLower.startsWith(lower)) {
                    if (owned && ownedPrefix == null) {
                        ownedPrefix = r;
                    } else if (globalPrefix == null) {
                        globalPrefix = r;
                    }
                }
            }
            if (ownedExact != null) {
                return Optional.of(ownedExact);
            }
            if (globalExact != null) {
                return Optional.of(globalExact);
            }
            if (ownedPrefix != null) {
                return Optional.of(ownedPrefix);
            }
            return Optional.ofNullable(globalPrefix);
        }

        // Blank query: prefer owner's most-recently-seen companion, else any most-recently-seen if unrestricted.
        if (ownerUuid != null) {
            List<SavedCompanionRecord> owned = findForOwner(ownerUuid);
            if (!owned.isEmpty()) {
                return Optional.of(owned.getFirst());
            }
            if (restrictToOwner) {
                return Optional.empty();
            }
        }
        List<SavedCompanionRecord> all = allRecords();
        return all.isEmpty() ? Optional.empty() : Optional.of(all.getFirst());
    }
}
