package com.latexcraft.leash;

import net.minecraft.core.BlockPos;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Thread-safe client-side cache of active leash edges synced from the server.
 * <p>
 * Intentionally contains ZERO {@code net.minecraft.client.*} imports so dedicated servers
 * can safely reference it from shared network handlers without triggering client class loading.
 */
public final class LeashClientCache {

    /**
     * Renderable active leash edge tracked on the client.
     *
     * @param entityId       network entity ID of the leashed target (collared player or mob)
     * @param holderEntityId network entity ID of the holder entity, or {@code -1} when anchored to a block
     * @param tetherPos      anchored {@link BlockPos} (tether post or fence), empty when held by an entity
     * @param colorArgb      ARGB gloss tint of the leash cord
     */
    public record LeashEdge(
            int entityId,
            int holderEntityId,
            Optional<BlockPos> tetherPos,
            int colorArgb
    ) {
        public LeashEdge {
            if (holderEntityId < 0 || holderEntityId == entityId) {
                holderEntityId = -1;
            }
            if (holderEntityId >= 0) {
                tetherPos = Optional.empty();
            } else if (tetherPos != null && tetherPos.isPresent() && LeashNetwork.isValidTetherPos(tetherPos.get())) {
                tetherPos = Optional.of(tetherPos.get().immutable());
            } else {
                tetherPos = Optional.empty();
            }
        }

        public boolean isHeldByEntity() {
            return holderEntityId >= 0;
        }

        public boolean isTetheredToBlock() {
            return tetherPos.isPresent();
        }

        public boolean isActive() {
            return isHeldByEntity() || isTetheredToBlock();
        }
    }

    private static final ConcurrentHashMap<Integer, LeashEdge> ACTIVE_EDGES = new ConcurrentHashMap<>();

    private static final Collection<LeashEdge> ACTIVE_VIEW =
            Collections.unmodifiableCollection(ACTIVE_EDGES.values());

    private LeashClientCache() {
    }

    public static void put(LeashEdge edge) {
        if (edge == null || edge.entityId() < 0) {
            return;
        }
        if (!edge.isActive()) {
            ACTIVE_EDGES.remove(edge.entityId());
        } else {
            ACTIVE_EDGES.put(edge.entityId(), edge);
        }
    }

    public static void put(int entityId, int holderEntityId, Optional<BlockPos> tetherPos, int colorArgb) {
        put(new LeashEdge(entityId, holderEntityId, tetherPos, colorArgb));
    }

    public static void applySync(LeashNetwork.LeashSyncPayload payload) {
        if (payload == null) {
            return;
        }
        put(payload.toEdge());
    }

    public static Optional<LeashEdge> get(int entityId) {
        return Optional.ofNullable(ACTIVE_EDGES.get(entityId));
    }

    public static LeashEdge getOrNull(int entityId) {
        return ACTIVE_EDGES.get(entityId);
    }

    public static boolean isLeashed(int entityId) {
        return ACTIVE_EDGES.containsKey(entityId);
    }

    /** Returns {@code true} iff {@code entityId} is either a leashed target or an active holder. */
    public static boolean isParticipant(int entityId) {
        if (ACTIVE_EDGES.isEmpty()) {
            return false;
        }
        if (ACTIVE_EDGES.containsKey(entityId)) {
            return true;
        }
        for (LeashEdge edge : ACTIVE_EDGES.values()) {
            if (edge.holderEntityId() == entityId) {
                return true;
            }
        }
        return false;
    }

    /** Fast O(1) check returning {@code true} when zero active leashes exist on the client. */
    public static boolean isEmpty() {
        return ACTIVE_EDGES.isEmpty();
    }

    /**
     * Returns an unmodifiable, weakly-consistent view of all active leash edges with zero per-frame allocation.
     */
    public static Collection<LeashEdge> getAllActive() {
        return ACTIVE_VIEW;
    }

    public static List<LeashEdge> getEdgesForHolder(int holderEntityId) {
        if (holderEntityId < 0) {
            return List.of();
        }
        List<LeashEdge> result = new ArrayList<>();
        for (LeashEdge edge : ACTIVE_EDGES.values()) {
            if (edge.holderEntityId() == holderEntityId) {
                result.add(edge);
            }
        }
        return List.copyOf(result);
    }

    public static List<LeashEdge> getEdgesForTether(BlockPos pos) {
        if (pos == null) {
            return List.of();
        }
        List<LeashEdge> result = new ArrayList<>();
        for (LeashEdge edge : ACTIVE_EDGES.values()) {
            if (edge.tetherPos().map(pos::equals).orElse(false)) {
                result.add(edge);
            }
        }
        return List.copyOf(result);
    }

    public static void remove(int entityId) {
        ACTIVE_EDGES.remove(entityId);
    }

    public static void clear() {
        ACTIVE_EDGES.clear();
    }

    public static int size() {
        return ACTIVE_EDGES.size();
    }
}
