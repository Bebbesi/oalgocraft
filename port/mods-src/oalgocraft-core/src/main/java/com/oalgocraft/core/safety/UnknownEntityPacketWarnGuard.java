package com.oalgocraft.core.safety;

import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Guards against stale/out-of-order entity packet warnings during login, respawn, dimension
 * switches, and entity despawns without hiding persistent mod bugs.
 *
 * <p>Policy:
 * <ul>
 *   <li>Server-side pairing skips emitting {@code ClientboundSetPassengersPacket(vehicle)} when the
 *       vehicle is removed or not yet watched by the target player (the vehicle's own pairing sends
 *       its passengers once it enters tracking range).</li>
 *   <li>Server-side attachment sync skips removed entities and disconnected/unconnected players.</li>
 *   <li>Client-side handlers keep full diagnostics at {@code DEBUG} for one-shot despawn and
 *       transition races (5-second level-change window or first two hits per entity ID), and still
 *       escalate to {@code WARN} when the same unknown entity ID repeats (persistent bug signal).</li>
 * </ul>
 */
public final class UnknownEntityPacketWarnGuard {
    public static final String UNKNOWN_PASSENGERS_MSG = "Received passengers for unknown entity";
    public static final String UNKNOWN_ATTACHMENTS_MSG = "Received synced attachments from unknown entity";

    static final int MAX_TRACKED_IDS = 128;
    static final int TRANSITION_PLAYER_TICKS = 100;
    static final long TRANSITION_WINDOW_NANOS = 5_000_000_000L;
    static final int STEADY_WARN_FIRST_HIT = 3;
    static final int TRANSITION_WARN_FIRST_HIT = 8;
    static final int REPEAT_WARN_INTERVAL = 10;

    private static final Tracker PASSENGER_TRACKER = new Tracker();
    private static final Tracker ATTACHMENT_TRACKER = new Tracker();

    private UnknownEntityPacketWarnGuard() {
    }

    public static boolean shouldEmitPairingPassengers(
            boolean isPassenger,
            boolean vehicleExists,
            boolean vehicleRemoved,
            boolean vehicleIsTargetPlayer,
            boolean vehicleWatchedByPlayer
    ) {
        if (!isPassenger || !vehicleExists || vehicleRemoved) {
            return false;
        }
        return vehicleIsTargetPlayer || vehicleWatchedByPlayer;
    }

    public static boolean shouldSkipEntityAttachmentSync(
            boolean entityExists,
            boolean entityRemoved,
            boolean isServerPlayer,
            boolean playerDisconnected,
            boolean playerHasConnection
    ) {
        if (!entityExists || entityRemoved) {
            return true;
        }
        return isServerPlayer && (playerDisconnected || !playerHasConnection);
    }

    public static boolean shouldWarnUnknownPassengers(
            int vehicleId,
            int playerTickCount,
            boolean playerAlive,
            int levelIdentityHash,
            long nowNanos
    ) {
        return PASSENGER_TRACKER.shouldWarn(vehicleId, playerTickCount, playerAlive, levelIdentityHash, nowNanos);
    }

    public static boolean shouldWarnUnknownAttachments(
            int entityId,
            int playerTickCount,
            boolean playerAlive,
            int levelIdentityHash,
            long nowNanos
    ) {
        return ATTACHMENT_TRACKER.shouldWarn(entityId, playerTickCount, playerAlive, levelIdentityHash, nowNanos);
    }

    public static void resetAll() {
        PASSENGER_TRACKER.reset();
        ATTACHMENT_TRACKER.reset();
    }

    static final class Tracker {
        private final LinkedHashMap<Integer, Integer> counts = new LinkedHashMap<>(32, 0.75f, true);
        private boolean initialized;
        private int lastLevelHash;
        private long lastLevelChangeNanos;

        synchronized boolean shouldWarn(
                int entityId,
                int playerTickCount,
                boolean playerAlive,
                int levelIdentityHash,
                long nowNanos
        ) {
            if (!initialized || lastLevelHash != levelIdentityHash) {
                initialized = true;
                lastLevelHash = levelIdentityHash;
                lastLevelChangeNanos = nowNanos;
                counts.clear();
            }

            int nextCount = counts.getOrDefault(entityId, 0) + 1;
            counts.put(entityId, nextCount);
            if (counts.size() > MAX_TRACKED_IDS) {
                Iterator<Map.Entry<Integer, Integer>> it = counts.entrySet().iterator();
                if (it.hasNext()) {
                    it.next();
                    it.remove();
                }
            }

            boolean inTransition = !playerAlive
                    || playerTickCount < TRANSITION_PLAYER_TICKS
                    || (nowNanos - lastLevelChangeNanos) < TRANSITION_WINDOW_NANOS;

            if (inTransition) {
                return nextCount >= TRANSITION_WARN_FIRST_HIT
                        && ((nextCount - TRANSITION_WARN_FIRST_HIT) % REPEAT_WARN_INTERVAL == 0);
            }
            return nextCount >= STEADY_WARN_FIRST_HIT
                    && ((nextCount - STEADY_WARN_FIRST_HIT) % REPEAT_WARN_INTERVAL == 0);
        }

        synchronized void reset() {
            initialized = false;
            lastLevelHash = 0;
            lastLevelChangeNanos = 0L;
            counts.clear();
        }
    }
}
