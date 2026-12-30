package com.latexcraft.v2.mob.v8.mount;

import com.latexcraft.v2.ModIdsV2;
import com.mojang.serialization.Codec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.datafix.DataFixTypes;
import net.minecraft.world.level.saveddata.SavedData;
import net.minecraft.world.level.saveddata.SavedDataType;
import org.jetbrains.annotations.Nullable;

/**
 * World-level persistent {@link SavedData} tracking the single authoritative summoned mount UUID
 * per {@code (ownerUuid, MountKind)} across all dimensions.
 *
 * <p>Prevents unloaded-chunk duplication and orphaned persistent mounts:
 * <ul>
 *   <li>Summoning a fresh mount records its UUID, superseding any older unloaded instance.</li>
 *   <li>Dismissing while the mount is in an unloaded chunk records {@link #DISMISSED_SENTINEL},
 *       ensuring the old mount immediately discards itself on reload.</li>
 *   <li>Legacy summoned mounts saved before this registry existed have no entry yet and
 *       auto-register themselves once on load via {@link #reconcileOnLoad} without data loss.</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe (zero client imports, zero static Entity/Level caches).
 */
public final class SummonedMountRegistryV8SavedData extends SavedData {

    public static final Identifier STORAGE_ID =
            Identifier.fromNamespaceAndPath(ModIdsV2.MOD_ID, "v8_summoned_mounts");

    public static final String DISMISSED_SENTINEL = "dismissed";

    public static final Codec<SummonedMountRegistryV8SavedData> CODEC =
            RecordCodecBuilder.create(instance -> instance.group(
                    Codec.unboundedMap(Codec.STRING, Codec.STRING)
                            .optionalFieldOf("active_mounts", Map.of())
                            .forGetter(SummonedMountRegistryV8SavedData::snapshotEntries)
            ).apply(instance, SummonedMountRegistryV8SavedData::new));

    public static final SavedDataType<SummonedMountRegistryV8SavedData> TYPE =
            new SavedDataType<>(
                    STORAGE_ID,
                    SummonedMountRegistryV8SavedData::new,
                    CODEC,
                    DataFixTypes.SAVED_DATA_COMMAND_STORAGE
            );

    private final Map<String, String> activeMounts;

    public SummonedMountRegistryV8SavedData() {
        this.activeMounts = new HashMap<>();
    }

    public SummonedMountRegistryV8SavedData(Map<String, String> initialEntries) {
        this.activeMounts = new HashMap<>();
        if (initialEntries != null) {
            this.activeMounts.putAll(initialEntries);
        }
    }

    /** Retrieves (or creates) the authoritative Overworld mount registry for any loaded {@link ServerLevel}. */
    public static @Nullable SummonedMountRegistryV8SavedData get(@Nullable ServerLevel anyLevel) {
        if (anyLevel == null) {
            return null;
        }
        MinecraftServer server = anyLevel.getServer();
        if (server == null) {
            return null;
        }
        ServerLevel overworld = server.overworld();
        if (overworld == null) {
            return null;
        }
        return overworld.getDataStorage().computeIfAbsent(TYPE);
    }

    /** Canonical composite map key {@code "<ownerUuid>:<mountEntityId>"}. */
    public static String makeKey(UUID ownerUuid, MountSummonItem.MountKind kind) {
        Objects.requireNonNull(ownerUuid, "ownerUuid must not be null");
        Objects.requireNonNull(kind, "mount kind must not be null");
        return ownerUuid + ":" + kind.entityId();
    }

    /** Immutable snapshot used by {@link #CODEC} serialization. */
    public Map<String, String> snapshotEntries() {
        return Collections.unmodifiableMap(new HashMap<>(this.activeMounts));
    }

    /** Records {@code mountUuid} as the single active summoned mount for {@code (ownerUuid, kind)}. */
    public void setActiveMount(UUID ownerUuid, MountSummonItem.MountKind kind, UUID mountUuid) {
        Objects.requireNonNull(mountUuid, "mountUuid must not be null");
        String key = makeKey(ownerUuid, kind);
        String nextVal = mountUuid.toString();
        if (!nextVal.equals(this.activeMounts.get(key))) {
            this.activeMounts.put(key, nextVal);
            this.setDirty();
        }
    }

    /** Marks {@code (ownerUuid, kind)} as explicitly dismissed so unloaded copies discard on reload. */
    public void markDismissed(UUID ownerUuid, MountSummonItem.MountKind kind) {
        String key = makeKey(ownerUuid, kind);
        if (!DISMISSED_SENTINEL.equals(this.activeMounts.get(key))) {
            this.activeMounts.put(key, DISMISSED_SENTINEL);
            this.setDirty();
        }
    }

    /** Returns the active mount UUID for {@code (ownerUuid, kind)}, or {@code null} if none/dismissed. */
    public @Nullable UUID getActiveMount(@Nullable UUID ownerUuid, @Nullable MountSummonItem.MountKind kind) {
        if (ownerUuid == null || kind == null) {
            return null;
        }
        String raw = this.activeMounts.get(makeKey(ownerUuid, kind));
        if (raw == null || raw.isEmpty() || DISMISSED_SENTINEL.equals(raw)) {
            return null;
        }
        try {
            return UUID.fromString(raw);
        } catch (IllegalArgumentException ignored) {
            return null;
        }
    }

    /**
     * Reconciles a loaded summoned mount against this registry:
     * <ul>
     *   <li>If no entry exists yet (pre-registry legacy save), adopts {@code candidateMountUuid}
     *       and returns {@code false} (keep alive).</li>
     *   <li>If the entry matches {@code candidateMountUuid}, returns {@code false} (keep alive).</li>
     *   <li>If the entry is {@link #DISMISSED_SENTINEL} or points to a newer mount UUID, returns
     *       {@code true} so the orphaned older mount discards itself immediately.</li>
     * </ul>
     */
    public boolean reconcileOnLoad(
            @Nullable UUID ownerUuid,
            @Nullable MountSummonItem.MountKind kind,
            @Nullable UUID candidateMountUuid
    ) {
        if (ownerUuid == null || kind == null || candidateMountUuid == null) {
            return false;
        }
        String key = makeKey(ownerUuid, kind);
        String recorded = this.activeMounts.get(key);
        if (recorded == null || recorded.isEmpty()) {
            this.activeMounts.put(key, candidateMountUuid.toString());
            this.setDirty();
            return false;
        }
        if (DISMISSED_SENTINEL.equals(recorded)) {
            return true;
        }
        return !recorded.equals(candidateMountUuid.toString());
    }

    /** Pure query returning {@code true} if {@code candidateMountUuid} is superseded or dismissed. */
    public boolean isSuperseded(
            @Nullable UUID ownerUuid,
            @Nullable MountSummonItem.MountKind kind,
            @Nullable UUID candidateMountUuid
    ) {
        if (ownerUuid == null || kind == null || candidateMountUuid == null) {
            return false;
        }
        String recorded = this.activeMounts.get(makeKey(ownerUuid, kind));
        if (recorded == null || recorded.isEmpty()) {
            return false;
        }
        return DISMISSED_SENTINEL.equals(recorded) || !recorded.equals(candidateMountUuid.toString());
    }
}
