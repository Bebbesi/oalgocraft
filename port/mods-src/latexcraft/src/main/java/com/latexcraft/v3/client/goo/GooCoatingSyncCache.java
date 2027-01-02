package com.latexcraft.v3.client.goo;

import java.util.Iterator;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.jetbrains.annotations.Nullable;

/**
 * Thread-safe client cache storing multiplayer-synced {@link GooCoatingSyncPayload} entries keyed
 * by entity network ID.
 *
 * <p>Uses a volatile {@link #empty} fast-path flag so uncoated worlds/entities pay zero map lookup
 * overhead during render extraction. Contains ZERO {@code net.minecraft.client.*} imports so JUnit
 * tests can verify sync application, overwrite, detachment, and expiry directly.
 */
public final class GooCoatingSyncCache {
    /** Entries not refreshed by the server within 20 seconds (400 ticks) automatically expire. */
    public static final long STALE_EXPIRY_TICKS = 400L;

    public record Entry(
            GooCoatingVariant variant,
            float intensity,
            int amplifier,
            int flags,
            int remainingTicks,
            long updatedTick
    ) {
        public boolean isExpired(long currentTick) {
            return currentTick >= updatedTick && (currentTick - updatedTick) > STALE_EXPIRY_TICKS;
        }

        public GooCoatingProfile toProfile(float timeSeconds) {
            return GooCoatingProfile.fromSynced(variant, intensity, amplifier, flags, timeSeconds);
        }
    }

    private static final ConcurrentHashMap<Integer, Entry> ENTRIES = new ConcurrentHashMap<>();
    private static volatile boolean empty = true;
    private static volatile long currentClientTick = 0L;

    private GooCoatingSyncCache() {}

    /** Advances the client tick clock used for staleness tracking. */
    public static void setCurrentTick(long tick) {
        currentClientTick = Math.max(0L, tick);
    }

    public static long currentTick() {
        return currentClientTick;
    }

    /** Fast-path zero-alloc check returning {@code true} when no remote entities have synced goo. */
    public static boolean isEmpty() {
        return empty;
    }

    public static int size() {
        return ENTRIES.size();
    }

    /** Applies an incoming {@link GooCoatingSyncPayload} using the active client tick clock. */
    public static void applySync(@Nullable GooCoatingSyncPayload payload) {
        applySync(payload, currentClientTick);
    }

    /** Applies an incoming {@link GooCoatingSyncPayload} with an explicit tick timestamp. */
    public static void applySync(@Nullable GooCoatingSyncPayload payload, long tick) {
        if (payload == null) {
            return;
        }
        if (!payload.isActive()) {
            ENTRIES.remove(payload.entityId());
            empty = ENTRIES.isEmpty();
            return;
        }
        Entry entry = new Entry(
                payload.variant(),
                payload.normalizedIntensity(),
                payload.amplifier(),
                payload.unsignedFlags(),
                payload.remainingTicks(),
                Math.max(0L, tick)
        );
        ENTRIES.put(payload.entityId(), entry);
        empty = false;
    }

    /** Returns {@code true} iff {@code entityId} has a non-expired synced coating entry. */
    public static boolean hasActive(int entityId) {
        return get(entityId, currentClientTick) != null;
    }

    /** Looks up a non-expired synced coating entry for {@code entityId}, or {@code null}. */
    public static @Nullable Entry get(int entityId) {
        return get(entityId, currentClientTick);
    }

    /** Looks up a non-expired synced coating entry for {@code entityId} at {@code tick}. */
    public static @Nullable Entry get(int entityId, long tick) {
        if (empty) {
            return null;
        }
        Entry entry = ENTRIES.get(entityId);
        if (entry == null) {
            return null;
        }
        if (entry.isExpired(tick)) {
            ENTRIES.remove(entityId, entry);
            empty = ENTRIES.isEmpty();
            return null;
        }
        return entry;
    }

    /** Resolves an animated {@link GooCoatingProfile} for {@code entityId}, or {@code null}. */
    public static @Nullable GooCoatingProfile getProfile(int entityId, float timeSeconds) {
        Entry entry = get(entityId, currentClientTick);
        return entry != null ? entry.toProfile(timeSeconds) : null;
    }

    /** Removes a single entity entry (e.g. on {@code EntityLeaveLevelEvent}). */
    public static void remove(int entityId) {
        if (!empty) {
            ENTRIES.remove(entityId);
            empty = ENTRIES.isEmpty();
        }
    }

    /** Prunes any entries older than {@link #STALE_EXPIRY_TICKS} at {@code tick}. */
    public static int pruneExpired(long tick) {
        if (empty) {
            return 0;
        }
        int removed = 0;
        Iterator<Map.Entry<Integer, Entry>> it = ENTRIES.entrySet().iterator();
        while (it.hasNext()) {
            Map.Entry<Integer, Entry> e = it.next();
            if (e.getValue().isExpired(tick)) {
                it.remove();
                removed++;
            }
        }
        empty = ENTRIES.isEmpty();
        return removed;
    }

    /** Clears all cached entries (on disconnect / level unload / test teardown). */
    public static void clear() {
        ENTRIES.clear();
        empty = true;
        currentClientTick = 0L;
    }
}
