package com.latexcraft.v2.cross;

import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.phys.Vec3;

/**
 * Pure-Java math helper computing seat offsets, facing yaw, head pitch, body tilt, and safe
 * dismount locations for {@link StAndrewsCrossBlock} across all 4 {@link CrossPose} presets.
 *
 * <p>Coordinated with {@code st_andrews_cross.json} geometry (2-block tall X-frame spanning
 * {@code Y=0..32 px}, {@code X=-4..20 px}, {@code Z=2..14 px}, default {@code facing=north} with
 * padded front face &amp; 4 steel cuffs facing {@code -Z} / North).
 */
public final class CrossPoseMath {
    /**
     * Block-local forward distance from block center along facing direction so the player's back
     * sits flush against the padded lumbar surface ({@code Z=6.18 px} -> player center {@code Z=4.1 px}
     * = {@code 0.25625} blk, i.e. {@code 0.24375} blk forward from center {@code 0.5}).
     */
    public static final double FRONT_PAD_FORWARD_BLOCKS = 0.24375;

    /** Block-local X-hub lumbar center height from lower block base ({@code 15.00 px = 0.9375 blk}). */
    public static final double X_HUB_HEIGHT_BLOCKS = 0.9375;

    /** Block-local upper wrist cuff height ({@code 25.47 px = 1.5916 blk}). */
    public static final double UPPER_CUFF_HEIGHT_BLOCKS = 1.5916;

    /** Block-local lower ankle cuff height ({@code 5.81 px = 0.3630 blk}). */
    public static final double LOWER_CUFF_HEIGHT_BLOCKS = 0.3630;

    /** Block-local cuff plane forward distance from block center ({@code Z=5.10 px -> 0.1812 blk}). */
    public static final double CUFF_FORWARD_BLOCKS = 0.1812;

    /** Default safe dismount distance in front of the cross center (blocks). */
    public static final double DISMOUNT_FORWARD_BLOCKS = 0.95;

    /** Small vertical lift on dismount to avoid floor clipping. */
    public static final double DISMOUNT_LIFT_Y = 0.06;

    /** Initial server tick grace window for passenger attachment immediately after seat spawn. */
    public static final int SEAT_EMPTY_GRACE_TICKS = 3;

    /**
     * Immutable pose transform relative to the lower block origin {@code (pos.getX(), pos.getY(), pos.getZ())}.
     */
    public record PoseTransform(
            double offsetX,
            double offsetY,
            double offsetZ,
            float bodyYawDeg,
            float headPitchDeg,
            float bodyTiltPitchDeg,
            float bodyTiltRollDeg,
            boolean crouchingVisual,
            float armSpreadDeg
    ) {
        /** Converts the block-local offset into a world-space {@link Vec3} anchored at {@code lowerPos}. */
        public Vec3 toWorldPos(BlockPos lowerPos) {
            return new Vec3(
                    lowerPos.getX() + offsetX,
                    lowerPos.getY() + offsetY,
                    lowerPos.getZ() + offsetZ
            );
        }
    }

    /** Block-local dismount candidate offset relative to the lower block origin. */
    public record DismountOffset(double dx, double dy, double dz) {
        public Vec3 toWorldPos(BlockPos lowerPos) {
            return new Vec3(lowerPos.getX() + dx, lowerPos.getY() + dy, lowerPos.getZ() + dz);
        }
    }

    private CrossPoseMath() {}

    /**
     * Computes the exact seat/rider transform for the given {@link CrossPose} and horizontal
     * {@link Direction} facing.
     */
    public static PoseTransform computePoseTransform(CrossPose pose, Direction facing) {
        Direction horizontal = normalizeHorizontal(facing);
        return computePoseTransform(
                pose,
                horizontal.getStepX(),
                horizontal.getStepZ(),
                facingToYawDeg(horizontal)
        );
    }

    /**
     * Pure-Java overload computing the exact seat/rider transform from horizontal unit step
     * {@code (stepX, stepZ)} and outward facing yaw in degrees.
     */
    public static PoseTransform computePoseTransform(
            CrossPose pose,
            int stepX,
            int stepZ,
            float baseFacingYawDeg
    ) {
        CrossPose safePose = pose != null ? pose : CrossPose.X_SPREAD;

        // Right-hand lateral unit vector relative to outward facing (stepX, stepZ):
        // NORTH (0, -1) -> right = (+1, 0) [East]
        // SOUTH (0, +1) -> right = (-1, 0) [West]
        // EAST  (+1, 0) -> right = (0, +1) [South]
        // WEST  (-1, 0) -> right = (0, -1) [North]
        int rightX = -stepZ;
        int rightZ = stepX;

        double forward;
        double lateral;
        double yOffset;
        float yawDelta;
        float headPitch;
        float tiltPitch;
        float tiltRoll;
        boolean crouching;
        float armSpread;

        switch (safePose) {
            case X_SPREAD -> {
                forward = FRONT_PAD_FORWARD_BLOCKS;
                lateral = 0.0;
                yOffset = 0.24;
                yawDelta = 0.0f;
                headPitch = 0.0f;
                tiltPitch = -6.0f;
                tiltRoll = 0.0f;
                crouching = false;
                armSpread = 45.0f;
            }
            case HIGH_SUSPEND -> {
                forward = FRONT_PAD_FORWARD_BLOCKS - 0.01875;
                lateral = 0.0;
                yOffset = 0.52;
                yawDelta = 0.0f;
                headPitch = 12.0f;
                tiltPitch = -4.0f;
                tiltRoll = 0.0f;
                crouching = false;
                armSpread = 145.0f;
            }
            case KNEEL_RESTRAINT -> {
                forward = FRONT_PAD_FORWARD_BLOCKS + 0.01875;
                lateral = 0.0;
                yOffset = 0.04;
                yawDelta = 0.0f;
                headPitch = -14.0f;
                tiltPitch = 8.0f;
                tiltRoll = 0.0f;
                crouching = true;
                armSpread = 30.0f;
            }
            case SIDE_LEAN -> {
                forward = FRONT_PAD_FORWARD_BLOCKS + 0.00625;
                lateral = 0.12;
                yOffset = 0.26;
                yawDelta = 18.0f;
                headPitch = 4.0f;
                tiltPitch = -5.0f;
                tiltRoll = 16.0f;
                crouching = false;
                armSpread = 55.0f;
            }
            default -> {
                forward = FRONT_PAD_FORWARD_BLOCKS;
                lateral = 0.0;
                yOffset = 0.24;
                yawDelta = 0.0f;
                headPitch = 0.0f;
                tiltPitch = -6.0f;
                tiltRoll = 0.0f;
                crouching = false;
                armSpread = 45.0f;
            }
        }

        double offsetX = 0.5 + (stepX * forward) + (rightX * lateral);
        double offsetZ = 0.5 + (stepZ * forward) + (rightZ * lateral);
        float bodyYaw = wrapDegrees(baseFacingYawDeg + yawDelta);

        return new PoseTransform(
                offsetX,
                yOffset,
                offsetZ,
                bodyYaw,
                headPitch,
                tiltPitch,
                tiltRoll,
                crouching,
                armSpread
        );
    }

    /**
     * Computes ordered safe dismount candidate offsets in front of the cross so a dismounting
     * player is released cleanly with zero collision trapping.
     */
    public static List<DismountOffset> computeDismountCandidates(Direction facing) {
        Direction horizontal = normalizeHorizontal(facing);
        return computeDismountCandidates(horizontal.getStepX(), horizontal.getStepZ());
    }

    /** Pure-Java overload computing ordered safe dismount candidate offsets. */
    public static List<DismountOffset> computeDismountCandidates(int stepX, int stepZ) {
        int rightX = -stepZ;
        int rightZ = stepX;
        double frontX = 0.5 + stepX * DISMOUNT_FORWARD_BLOCKS;
        double frontZ = 0.5 + stepZ * DISMOUNT_FORWARD_BLOCKS;

        return List.of(
                // 1. Directly in front of the cross at floor level
                new DismountOffset(frontX, DISMOUNT_LIFT_Y, frontZ),
                // 2. Slightly further forward if right-in-front has a low obstacle
                new DismountOffset(0.5 + stepX * 1.25, DISMOUNT_LIFT_Y, 0.5 + stepZ * 1.25),
                // 3. Front-right diagonal
                new DismountOffset(frontX + rightX * 0.75, DISMOUNT_LIFT_Y, frontZ + rightZ * 0.75),
                // 4. Front-left diagonal
                new DismountOffset(frontX - rightX * 0.75, DISMOUNT_LIFT_Y, frontZ - rightZ * 0.75),
                // 5. Elevated in front (e.g. if a floor slab/carpet sits directly in front)
                new DismountOffset(frontX, 1.0 + DISMOUNT_LIFT_Y, frontZ),
                // 6. Fallback directly above the 2-block cross
                new DismountOffset(0.5, 2.0 + DISMOUNT_LIFT_Y, 0.5)
        );
    }

    /** Returns the primary dismount offset directly in front of the cross. */
    public static DismountOffset primaryDismountOffset(Direction facing) {
        return computeDismountCandidates(facing).get(0);
    }

    /**
     * Guaranteed wall-free fallback directly above the 2-block cross when every side around the
     * cross is obstructed by walls or terrain.
     */
    public static DismountOffset overheadFallbackOffset() {
        return new DismountOffset(0.5, 2.0 + DISMOUNT_LIFT_Y, 0.5);
    }

    /** Cycles to the next {@link CrossPose} preset. */
    public static CrossPose nextPose(CrossPose current) {
        return (current != null ? current : CrossPose.X_SPREAD).next();
    }

    /** Converts a horizontal {@link Direction} to standard Minecraft entity yaw degrees. */
    public static float facingToYawDeg(Direction facing) {
        return switch (normalizeHorizontal(facing)) {
            case SOUTH -> 0.0f;
            case WEST -> 90.0f;
            case NORTH -> 180.0f;
            case EAST -> -90.0f;
            default -> 180.0f;
        };
    }

    /** Ensures any non-horizontal direction falls back safely to {@link Direction#NORTH}. */
    public static Direction normalizeHorizontal(Direction facing) {
        if (facing == null || !facing.getAxis().isHorizontal()) {
            return Direction.NORTH;
        }
        return facing;
    }

    /** Wraps an angle in degrees into {@code [-180, 180)}. */
    public static float wrapDegrees(float degrees) {
        float wrapped = degrees % 360.0f;
        if (wrapped >= 180.0f) {
            wrapped -= 360.0f;
        }
        if (wrapped < -180.0f) {
            wrapped += 360.0f;
        }
        return wrapped;
    }

    /**
     * Pure-Java passenger eligibility check ensuring dead, removed, spectator, or disconnected
     * players are never treated as active St. Andrew's Cross occupants.
     */
    public static boolean isCrossPassengerValid(
            boolean isPlayer,
            boolean isAlive,
            boolean isRemoved,
            boolean isSpectator,
            boolean isDisconnected
    ) {
        return isPlayer && isAlive && !isRemoved && !isSpectator && !isDisconnected;
    }

    /**
     * Pure-Java seat lifecycle predicate: returns {@code true} when a cross seat must release its
     * occupant, reset {@code OCCUPIED}, and discard itself.
     */
    public static boolean shouldReleaseCrossSeat(
            boolean crossIntact,
            boolean passengerPresent,
            boolean passengerValid,
            boolean hadPassenger,
            int emptyTicks,
            int maxGraceTicks
    ) {
        if (!crossIntact) {
            return true;
        }
        if (passengerPresent) {
            return !passengerValid;
        }
        return hadPassenger || emptyTicks > Math.max(0, maxGraceTicks);
    }

    /**
     * Pure-Java chunk-unload guard ensuring blockstate resets never force-load an unloaded chunk.
     */
    public static boolean shouldClearOccupiedOnRemoval(boolean chunkLoaded, boolean crossHalfPresent) {
        return chunkLoaded && crossHalfPresent;
    }
}
