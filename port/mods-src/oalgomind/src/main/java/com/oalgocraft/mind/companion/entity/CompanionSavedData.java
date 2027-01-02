package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.serialization.Codec;
import com.mojang.serialization.DynamicOps;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import com.oalgocraft.mind.api.JsonUtil;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.nbt.NbtOps;
import net.minecraft.nbt.Tag;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.datafix.DataFixTypes;
import net.minecraft.world.ItemStackWithSlot;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.item.ItemStack;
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
            return CompanionProfile.uuidEqualsString(ownerUuid, candidateOwner);
        }

        /**
         * Returns {@code true} if {@code other} represents the exact same persistent companion
         * state (ignoring {@code lastSeenMs}), including exact value equality of inventory slots.
         */
        public boolean hasSamePersistentState(@Nullable SavedCompanionRecord other) {
            if (this == other) {
                return true;
            }
            if (other == null) {
                return false;
            }
            return Objects.equals(uuid, other.uuid)
                    && Objects.equals(profileId, other.profileId)
                    && Objects.equals(name, other.name)
                    && Objects.equals(ownerUuid, other.ownerUuid)
                    && Objects.equals(ownerName, other.ownerName)
                    && Objects.equals(dimensionId, other.dimensionId)
                    && Double.compare(x, other.x) == 0
                    && Double.compare(y, other.y) == 0
                    && Double.compare(z, other.z) == 0
                    && Objects.equals(outfitJson, other.outfitJson)
                    && savedSnapshotsEqual(inventory, other.inventory);
        }

        /**
         * Exact value equality for two {@link CompanionInventory.SavedSnapshot}s (because MC
         * {@link ItemStack} uses reference equality in {@link Object#equals(Object)}).
         */
        public static boolean savedSnapshotsEqual(
                @Nullable CompanionInventory.SavedSnapshot a,
                @Nullable CompanionInventory.SavedSnapshot b
        ) {
            if (a == b) {
                return true;
            }
            if (a == null || b == null) {
                return false;
            }
            if (a.selectedHotbar() != b.selectedHotbar()) {
                return false;
            }
            return stackSlotListsEqual(a.main(), b.main())
                    && stackSlotListsEqual(a.armor(), b.armor())
                    && stackSlotListsEqual(a.offhand(), b.offhand());
        }

        private static boolean stackSlotListsEqual(
                List<ItemStackWithSlot> a,
                List<ItemStackWithSlot> b
        ) {
            int size = a.size();
            if (size != b.size()) {
                return false;
            }
            for (int i = 0; i < size; i++) {
                ItemStackWithSlot ea = a.get(i);
                ItemStackWithSlot eb = b.get(i);
                if (ea == eb) {
                    continue;
                }
                if (ea == null || eb == null || ea.slot() != eb.slot()) {
                    return false;
                }
                ItemStack sa = ea.stack();
                ItemStack sb = eb.stack();
                if (sa == sb) {
                    continue;
                }
                if (sa.getCount() != sb.getCount() || !ItemStack.isSameItemSameComponents(sa, sb)) {
                    return false;
                }
            }
            return true;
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
         * Captures a persistent record from a live {@link OalgoCompanionEntity}, reusing cached
         * outfit JSON and dirty-checked inventory snapshots when unchanged.
         */
        public static SavedCompanionRecord fromEntity(OalgoCompanionEntity entity) {
            CompanionProfile p = entity.getProfile();
            String dim = entity.getCachedDimensionId();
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
                    entity.getCachedOutfitJson(),
                    entity.getOrRefreshInventorySnapshot()
            );
        }

        /**
         * Serializes full profile/outfit attributes into compact JSON for respawn restoration,
         * reusing the cached JSON string on the immutable {@link CompanionProfile}.
         */
        public static String serializeOutfitJson(CompanionProfile p, @Nullable String combatStyle) {
            CompanionProfile safe = p != null ? p : CompanionProfile.defaultPreset();
            return safe.serializeOutfitJsonCached(combatStyle);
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

    private static final Comparator<SavedCompanionRecord> BY_LAST_SEEN_DESC =
            (a, b) -> Long.compare(b.lastSeenMs(), a.lastSeenMs());

    private final LinkedHashMap<UUID, SavedCompanionRecord> records = new LinkedHashMap<>();
    private long stateVersion = 0L;
    private boolean serializationDirty = false;
    private @Nullable List<SavedCompanionRecord> cachedRecordList;
    private @Nullable List<SavedCompanionRecord> cachedSortedRecords;
    private @Nullable Tag cachedEncodedNbt;
    private @Nullable DynamicOps<Tag> cachedEncodedNbtOps;
    private long cachedEncodedNbtVersion = -1L;
    private int nbtEncodeCount = 0;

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
        List<SavedCompanionRecord> cached = this.cachedRecordList;
        if (cached != null) {
            return cached;
        }
        List<SavedCompanionRecord> built = records.isEmpty() ? List.of() : List.copyOf(records.values());
        this.cachedRecordList = built;
        return built;
    }

    private void invalidateCachesAndMarkDirty() {
        this.stateVersion++;
        this.serializationDirty = true;
        this.cachedRecordList = null;
        this.cachedSortedRecords = null;
        this.cachedEncodedNbt = null;
        this.cachedEncodedNbtOps = null;
        this.cachedEncodedNbtVersion = -1L;
        setDirty();
    }

    public synchronized long stateVersion() {
        return stateVersion;
    }

    public synchronized boolean isSerializationDirty() {
        return serializationDirty || isDirty();
    }

    public synchronized void markClean() {
        this.serializationDirty = false;
        setDirty(false);
    }

    public synchronized int nbtEncodeCount() {
        return nbtEncodeCount;
    }

    /**
     * Dirty-flagged NBT encoding via {@link #CODEC}: returns the cached {@link Tag} without
     * re-encoding when {@code records} have not changed since the last encode with the same ops.
     */
    public synchronized Tag encodeNbtIfDirty(DynamicOps<Tag> ops) {
        DynamicOps<Tag> effectiveOps = ops != null ? ops : NbtOps.INSTANCE;
        if (cachedEncodedNbt != null && cachedEncodedNbtVersion == stateVersion
                && cachedEncodedNbtOps == effectiveOps) {
            return cachedEncodedNbt;
        }
        Tag encoded = CODEC.encodeStart(effectiveOps, this).getOrThrow(IllegalStateException::new);
        this.cachedEncodedNbt = encoded;
        this.cachedEncodedNbtOps = effectiveOps;
        this.cachedEncodedNbtVersion = stateVersion;
        this.serializationDirty = false;
        this.nbtEncodeCount++;
        return encoded;
    }

    /**
     * Convenience overload using {@link NbtOps#INSTANCE} (safe for headless tests &amp; empty inventories).
     */
    public synchronized Tag encodeNbtIfDirty() {
        return encodeNbtIfDirty(NbtOps.INSTANCE);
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

    public synchronized boolean contains(@Nullable UUID uuid) {
        return uuid != null && records.containsKey(uuid);
    }

    public synchronized void upsert(@Nullable SavedCompanionRecord record) {
        if (record == null || record.uuid() == null) {
            return;
        }
        SavedCompanionRecord existing = records.get(record.uuid());
        if (existing != null
                && existing.lastSeenMs() == record.lastSeenMs()
                && existing.hasSamePersistentState(record)) {
            return;
        }
        records.remove(record.uuid());
        records.put(record.uuid(), record);
        while (records.size() > MAX_RECORDS) {
            UUID oldest = records.keySet().iterator().next();
            records.remove(oldest);
        }
        invalidateCachesAndMarkDirty();
    }

    /**
     * Upserts {@code record} ONLY if no existing record matches its persistent state (ignoring
     * {@code lastSeenMs}), avoiding redundant {@link #setDirty()} disk flushes when idle.
     *
     * @return {@code true} if the record was inserted/updated and marked dirty, {@code false} if skipped
     */
    public synchronized boolean upsertIfChanged(@Nullable SavedCompanionRecord record) {
        if (record == null || record.uuid() == null) {
            return false;
        }
        SavedCompanionRecord existing = records.get(record.uuid());
        if (existing != null && existing.hasSamePersistentState(record)) {
            return false;
        }
        records.remove(record.uuid());
        records.put(record.uuid(), record);
        while (records.size() > MAX_RECORDS) {
            UUID oldest = records.keySet().iterator().next();
            records.remove(oldest);
        }
        invalidateCachesAndMarkDirty();
        return true;
    }

    public synchronized boolean remove(@Nullable UUID uuid) {
        if (uuid == null) {
            return false;
        }
        SavedCompanionRecord removed = records.remove(uuid);
        if (removed != null) {
            invalidateCachesAndMarkDirty();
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

    private List<SavedCompanionRecord> sortedRecordsInternal() {
        List<SavedCompanionRecord> cached = this.cachedSortedRecords;
        if (cached != null) {
            return cached;
        }
        if (records.isEmpty()) {
            this.cachedSortedRecords = List.of();
            return List.of();
        }
        List<SavedCompanionRecord> out = new ArrayList<>(records.values());
        if (out.size() > 1) {
            out.sort(BY_LAST_SEEN_DESC);
        }
        List<SavedCompanionRecord> immutable = List.copyOf(out);
        this.cachedSortedRecords = immutable;
        return immutable;
    }

    public synchronized List<SavedCompanionRecord> allRecords() {
        return sortedRecordsInternal();
    }

    public synchronized List<SavedCompanionRecord> findForOwner(@Nullable UUID ownerUuid) {
        if (ownerUuid == null || records.isEmpty()) {
            return List.of();
        }
        List<SavedCompanionRecord> sorted = sortedRecordsInternal();
        List<SavedCompanionRecord> out = null;
        for (int i = 0; i < sorted.size(); i++) {
            SavedCompanionRecord r = sorted.get(i);
            if (r.isOwnedBy(ownerUuid)) {
                if (out == null) {
                    out = new ArrayList<>(2);
                }
                out.add(r);
            }
        }
        return out == null ? List.of() : out;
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
            UUID parsed = CompanionProfile.parseUuidFast(query);
            if (parsed != null) {
                SavedCompanionRecord byId = records.get(parsed);
                if (byId != null && (!restrictToOwner || byId.isOwnedBy(ownerUuid))) {
                    return Optional.of(byId);
                }
                return Optional.empty();
            }

            int queryLen = query.length();
            SavedCompanionRecord ownedExact = null;
            SavedCompanionRecord globalExact = null;
            SavedCompanionRecord ownedPrefix = null;
            SavedCompanionRecord globalPrefix = null;

            List<SavedCompanionRecord> sorted = sortedRecordsInternal();
            for (int i = 0; i < sorted.size(); i++) {
                SavedCompanionRecord r = sorted.get(i);
                boolean owned = ownerUuid != null && r.isOwnedBy(ownerUuid);
                if (restrictToOwner && !owned) {
                    continue;
                }
                String recName = r.name();
                if (recName.length() == queryLen && recName.equalsIgnoreCase(query)) {
                    if (owned && ownedExact == null) {
                        ownedExact = r;
                        break;
                    } else if (globalExact == null) {
                        globalExact = r;
                    }
                } else if (recName.length() >= queryLen
                        && recName.regionMatches(true, 0, query, 0, queryLen)) {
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
        List<SavedCompanionRecord> sorted = sortedRecordsInternal();
        if (ownerUuid != null) {
            for (int i = 0; i < sorted.size(); i++) {
                SavedCompanionRecord r = sorted.get(i);
                if (r.isOwnedBy(ownerUuid)) {
                    return Optional.of(r);
                }
            }
            if (restrictToOwner) {
                return Optional.empty();
            }
        }
        return sorted.isEmpty() ? Optional.empty() : Optional.of(sorted.getFirst());
    }
}
