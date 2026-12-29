package com.oalgocraft.core.contraption;

import org.joml.Quaterniond;
import org.joml.Quaterniondc;
import org.joml.Vector3d;
import org.joml.Vector3dc;

/** The limits of {@code /unstuck}, kept free of Sable and Minecraft classes so they can be unit tested. */
final class ContraptionRules {
    /** How far the player may be from the place the contraption goes back to. */
    static final double PLAYER_RANGE = 32.0;
    /** A contraption that is not lost may only be moved back this far, so it cannot be called from afar. */
    static final double STUCK_RANGE = 24.0;
    /** Highest lift used to clear the blocks around a contraption. */
    static final double MAX_LIFT = 24.0;
    /** How far next to a hole, besides its own width, a contraption may be put down. */
    static final double LANDING_RANGE = 8.0;
    /** Blocks above the build limit from which a contraption counts as lost. */
    static final double LOST_ABOVE = 512.0;
    /** Blocks below the world from which a contraption counts as lost. */
    static final double LOST_BELOW = 64.0;
    /** Blocks per second that only a physics glitch reaches. */
    static final double FLUNG_SPEED = 100.0;
    /** Movement and turn between two samples, one second apart, that still count as standing still. */
    static final double STILL_DISTANCE = 0.05;
    static final double STILL_ANGLE = Math.toRadians(1.0);
    static final int STILL_SAMPLES = 3;
    static final long PLAYER_COOLDOWN_MS = 60_000L;
    static final long CONTRAPTION_COOLDOWN_MS = 300_000L;
    /** Time to choose after a contraption was thrown away and stopped somewhere else with players aboard. */
    static final long FLUNG_GRACE_MS = 30_000L;
    static final long HINT_INTERVAL_MS = 120_000L;
    /** Below this height of the "up" vector the contraption is put back level. */
    private static final double LEVEL_ENOUGH = 0.9;

    private ContraptionRules() {}

    static boolean isOutOfWorld(double y, int minY, int maxY) {
        return y > maxY + LOST_ABOVE || y < minY - LOST_BELOW;
    }

    static boolean isStill(Vector3dc from, Quaterniondc fromTurn, Vector3dc to, Quaterniondc toTurn) {
        return from.distance(to) <= STILL_DISTANCE && angleBetween(fromTurn, toTurn) <= STILL_ANGLE;
    }

    static double angleBetween(Quaterniondc a, Quaterniondc b) {
        double dot = Math.abs(a.x() * b.x() + a.y() * b.y() + a.z() * b.z() + a.w() * b.w());
        return 2.0 * Math.acos(Math.min(1.0, dot));
    }

    /** Whether the player stands close enough to the place the contraption goes back to. */
    static boolean isInRange(double playerX, double playerY, double playerZ, Vector3dc place, boolean anyHeight) {
        return Math.hypot(place.x() - playerX, place.z() - playerZ) <= PLAYER_RANGE
                && (anyHeight || Math.abs(place.y() - playerY) <= PLAYER_RANGE);
    }

    /** Returns the same turn if it is roughly level, otherwise only its heading. */
    static Quaterniond levelled(Quaterniondc turn) {
        if (turn.transform(new Vector3d(0, 1, 0)).y >= LEVEL_ENOUGH) {
            return new Quaterniond(turn);
        }
        Vector3d ahead = turn.transform(new Vector3d(0, 0, 1));
        if (Math.hypot(ahead.x, ahead.z) < 1.0e-3) {
            return new Quaterniond();
        }
        return new Quaterniond().rotationY(Math.atan2(ahead.x, ahead.z));
    }

    static int secondsLeft(Long lastUseMs, long nowMs, long cooldownMs) {
        if (lastUseMs == null || nowMs - lastUseMs >= cooldownMs) {
            return 0;
        }
        return (int) Math.ceilDiv(cooldownMs - (nowMs - lastUseMs), 1000L);
    }
}
