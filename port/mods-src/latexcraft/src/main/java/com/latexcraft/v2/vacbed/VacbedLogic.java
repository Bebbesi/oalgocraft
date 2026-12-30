package com.latexcraft.v2.vacbed;

import com.latexcraft.v2.LatexV2Contracts;

/**
 * Pure-Java math and timing helper for {@link LatexVacbedBlock} and {@link VacbedSeatEntity}.
 *
 * <p>Kept completely free of Minecraft registry static initialization so JUnit tests can verify
 * partner block coordinates, prone mount center offsets, dismount safety candidate ordering, and
 * heal/feed/coating intervals directly.
 */
public final class VacbedLogic {

    /** Unsealed vacbed frame height in Blockbench pixels (0..16). */
    public static final double UNSEALED_HEIGHT_PX = 10.0;

    /** Vacuum-sealed vacbed contour peak height in Blockbench pixels (0..16). */
    public static final double SEALED_HEIGHT_PX = 12.0;

    /** Taut unsealed latex sheet height in block units (8.5 px / 16). */
    public static final double LATEX_SURFACE_Y = 8.5 / 16.0;

    /** Recessed body-contour pocket floor in block units (7.2 px / 16). */
    public static final double POCKET_FLOOR_Y = 7.2 / 16.0;

    /** Vertical offset from bed block Y to the prone passenger seat position. */
    public static final double MOUNT_Y_OFFSET = POCKET_FLOOR_Y;

    /** Safe vertical clearance above bed block Y when falling back to an overhead dismount. */
    public static final double DISMOUNT_Y_OFFSET = 0.85;

    /** Gentle healing interval in ticks while sealed inside the vacbed (1.5 s). */
    public static final int HEAL_INTERVAL_TICKS = LatexV2Contracts.VACBED_HEAL_INTERVAL_TICKS;

    /** Health restored per heal pulse while sealed inside the vacbed. */
    public static final float HEAL_AMOUNT = LatexV2Contracts.VACBED_HEAL_AMOUNT;

    /** Minor stamina/food restoration interval in ticks while sealed (3.0 s). */
    public static final int FEED_INTERVAL_TICKS = 60;

    /** Food points restored per stamina pulse if the player is hungry. */
    public static final int FEED_NUTRITION = 1;

    /** Saturation restored per stamina pulse if the player is hungry. */
    public static final float FEED_SATURATION = 0.25f;

    /** Rolling refresh interval for the glossy {@code goo_coated_black} sheen while sealed. */
    public static final int COATING_REFRESH_INTERVAL_TICKS = 40;

    /** Rolling duration of {@code goo_coated_black} applied while sealed inside the vacbed. */
    public static final int COATING_DURATION_TICKS = 100;

    /** Calm vacuum mist & glossy sheen particle interval in ticks while sealed. */
    public static final int PARTICLE_INTERVAL_TICKS = 8;

    /** Rhythmic ambient vacuum pump hum interval in ticks while sealed (4.0 s). */
    public static final int PUMP_SOUND_INTERVAL_TICKS = 80;

    /** Subtle emerald-teal pressure gauge LED pulse particle interval in ticks while sealed (0.8 s). */
    public static final int GAUGE_PULSE_INTERVAL_TICKS = 16;

    /** Active emerald-teal RGB color for the sealed vacuum pressure gauge pulse. */
    public static final int GAUGE_PULSE_COLOR_RGB = 0x3EF5A8;

    /** Standby cyan RGB color for the unsealed pressure gauge readout. */
    public static final int GAUGE_STANDBY_COLOR_RGB = 0x38D6F2;

    /** Initial server tick grace window for passenger attachment immediately after seat spawn. */
    public static final int SEAT_EMPTY_GRACE_TICKS = 3;

    private VacbedLogic() {}

    /**
     * Computes the horizontal (dx, dz) offset from one vacbed half to its partner half.
     *
     * <p>Convention matches vanilla {@code BedBlock} and {@code w5-bb-vacbed}:
     * {@code facing} points from {@code foot} toward {@code head}. Therefore:
     * <ul>
     *   <li>From {@code foot} ({@code isHead == false}): partner ({@code head}) is at {@code (+dirX, +dirZ)}.</li>
     *   <li>From {@code head} ({@code isHead == true}): partner ({@code foot}) is at {@code (-dirX, -dirZ)}.</li>
     * </ul>
     */
    public static int[] partnerOffset(int dirX, int dirZ, boolean isHead) {
        return isHead ? new int[]{-dirX, -dirZ} : new int[]{dirX, dirZ};
    }

    /** Resolves the {@code head} block coordinates {@code [x, y, z]} from either half. */
    public static int[] headPos(int x, int y, int z, int dirX, int dirZ, boolean isHead) {
        if (isHead) {
            return new int[]{x, y, z};
        }
        return new int[]{x + dirX, y, z + dirZ};
    }

    /** Resolves the {@code foot} block coordinates {@code [x, y, z]} from either half. */
    public static int[] footPos(int x, int y, int z, int dirX, int dirZ, boolean isHead) {
        if (!isHead) {
            return new int[]{x, y, z};
        }
        return new int[]{x - dirX, y, z - dirZ};
    }

    /**
     * Computes the exact world-space mount center {@code [mx, my, mz]} spanning the 2-block vacbed
     * contour between {@code head} and {@code foot}.
     */
    public static double[] mountCenter(
            int headX, int headY, int headZ,
            int footX, int footY, int footZ
    ) {
        double mx = (headX + footX) * 0.5 + 0.5;
        double my = Math.min(headY, footY) + MOUNT_Y_OFFSET;
        double mz = (headZ + footZ) * 0.5 + 0.5;
        return new double[]{mx, my, mz};
    }

    /**
     * Returns the yaw angle (degrees) aligned with the vacbed facing vector {@code (dirX, dirZ)}
     * so a prone passenger lies along the bed contour toward the head breathing port.
     */
    public static float facingYawDegrees(int dirX, int dirZ) {
        if (dirZ < 0) {
            return 180.0f; // NORTH (-Z)
        }
        if (dirZ > 0) {
            return 0.0f;   // SOUTH (+Z)
        }
        if (dirX > 0) {
            return -90.0f; // EAST (+X)
        }
        if (dirX < 0) {
            return 90.0f;  // WEST (-X)
        }
        return 0.0f;
    }

    /**
     * Returns an ordered list of {@code [dx, dz]} offsets relative to the {@code head} block for
     * safely dismounting a passenger around the 2-block vacbed without suffocation or wall clipping.
     *
     * <p>Order: left of head, right of head, left of foot, right of foot, beyond foot, beyond head.
     */
    public static int[][] dismountCandidateOffsets(int dirX, int dirZ) {
        // Perpendicular side vectors for cardinal (dirX, dirZ)
        int leftX = dirZ;
        int leftZ = -dirX;
        int rightX = -dirZ;
        int rightZ = dirX;
        int footDx = -dirX;
        int footDz = -dirZ;

        return new int[][]{
                {leftX, leftZ},
                {rightX, rightZ},
                {footDx + leftX, footDz + leftZ},
                {footDx + rightX, footDz + rightZ},
                {footDx * 2, footDz * 2},
                {dirX, dirZ}
        };
    }

    /** Fallback safe Y coordinate directly above the sealed vacbed contour. */
    public static double computeSafeDismountY(double bedBlockY) {
        return bedBlockY + DISMOUNT_Y_OFFSET;
    }

    /** Returns {@code true} on ticks where the vacbed should gently heal its sealed occupant. */
    public static boolean shouldHealThisTick(int ticksSealed) {
        return ticksSealed > 0 && (ticksSealed % HEAL_INTERVAL_TICKS) == 0;
    }

    /** Returns {@code true} on ticks where the vacbed should restore minor stamina/hunger. */
    public static boolean shouldFeedThisTick(int ticksSealed) {
        return ticksSealed > 0 && (ticksSealed % FEED_INTERVAL_TICKS) == 0;
    }

    /** Returns {@code true} on ticks where the glossy {@code goo_coated_black} sheen should refresh. */
    public static boolean shouldRefreshCoatingThisTick(int ticksSealed) {
        return ticksSealed == 1 || (ticksSealed > 0 && (ticksSealed % COATING_REFRESH_INTERVAL_TICKS) == 0);
    }

    /** Returns {@code true} on ticks where calm vacuum mist particles should spawn. */
    public static boolean shouldSpawnParticlesThisTick(int ticksSealed) {
        return ticksSealed > 0 && (ticksSealed % PARTICLE_INTERVAL_TICKS) == 0;
    }

    /** Returns {@code true} on ticks where the rhythmic ambient vacuum pump hum should play. */
    public static boolean shouldPlayPumpHumThisTick(int ticksSealed) {
        return ticksSealed > 0 && (ticksSealed % PUMP_SOUND_INTERVAL_TICKS) == 0;
    }

    /** Returns {@code true} on ticks where the subtle sealed vacuum pressure gauge pulse should emit. */
    public static boolean shouldEmitGaugePulseThisTick(int ticksSealed) {
        return ticksSealed > 0 && (ticksSealed % GAUGE_PULSE_INTERVAL_TICKS) == 0;
    }

    /**
     * Computes world-space coordinates {@code [gx, gy, gz]} directly above the headboard respirator
     * pressure gauge ({@code headEnd == true}) or footboard vacuum pump gauge ({@code headEnd == false}).
     */
    public static double[] gaugeParticlePosition(
            int headX, int headY, int headZ,
            int footX, int footY, int footZ,
            boolean headEnd
    ) {
        int dirX = headX - footX;
        int dirZ = headZ - footZ;
        if (headEnd) {
            return new double[]{
                    headX + 0.5 + dirX * 0.44,
                    headY + 9.4 / 16.0,
                    headZ + 0.5 + dirZ * 0.44
            };
        }
        return new double[]{
                footX + 0.5 - dirX * 0.42,
                footY + 4.4 / 16.0,
                footZ + 0.5 - dirZ * 0.42
        };
    }

    /**
     * Pure-Java passenger eligibility check ensuring dead, removed, spectator, or disconnected
     * players are never considered active vacbed occupants.
     */
    public static boolean isSeatPassengerValid(
            boolean isPlayer,
            boolean isAlive,
            boolean isRemoved,
            boolean isSpectator,
            boolean isDisconnected
    ) {
        return isPlayer && isAlive && !isRemoved && !isSpectator && !isDisconnected;
    }

    /**
     * Pure-Java seat lifecycle predicate: returns {@code true} when a vacbed seat must immediately
     * release any occupant, clear {@code OCCUPIED}/{@code SEALED}, and discard itself.
     */
    public static boolean shouldReleaseSeat(
            boolean vacbedIntact,
            boolean passengerPresent,
            boolean passengerValid,
            boolean hadPassenger,
            int emptyTicks,
            int maxGraceTicks
    ) {
        if (!vacbedIntact) {
            return true;
        }
        if (passengerPresent) {
            return !passengerValid;
        }
        return hadPassenger || emptyTicks > Math.max(0, maxGraceTicks);
    }

    /**
     * Pure-Java chunk-unload guard: blockstate cleanup on seat removal must ONLY touch blocks
     * whose chunk is currently loaded so unloading chunks are never force-reloaded.
     */
    public static boolean shouldClearOccupiedOnRemoval(boolean chunkLoaded, boolean vacbedHalfPresent) {
        return chunkLoaded && vacbedHalfPresent;
    }
}
