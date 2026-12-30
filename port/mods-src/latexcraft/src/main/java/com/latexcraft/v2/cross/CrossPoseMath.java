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
 * {@code Y=0..30.4 px}, {@code X=-6.8..22.8 px}, {@code Z=3.6..14.2 px}, default {@code facing=north}
 * with padded front face, flush tufted lumbar pad, &amp; 4 chunky steel cuffs facing {@code -Z} / North).
 */
public final class CrossPoseMath {
    /**
     * Block-local forward distance from block center along facing direction so the player's back
     * sits flush against the padded lumbar surface ({@code Z=5.35 px} -&gt; player center {@code Z=4.0 px}
     * = {@code 0.25} blk, i.e. {@code 0.25} blk forward from center {@code 0.5}).
     */
    public static final double FRONT_PAD_FORWARD_BLOCKS = 0.25;

    /** Block-local X-hub lumbar center height from lower block base ({@code 15.80 px = 0.9875 blk}). */
    public static final double X_HUB_HEIGHT_BLOCKS = 0.9875;

    /** Block-local upper wrist cuff height ({@code 25.56 px = 1.5975 blk}). */
    public static final double UPPER_CUFF_HEIGHT_BLOCKS = 1.5975;

    /** Block-local lower ankle cuff height ({@code 7.31 px = 0.4569 blk}). */
    public static final double LOWER_CUFF_HEIGHT_BLOCKS = 0.4569;

    /** Block-local cuff plane forward distance from block center ({@code Z=4.96 px -> 0.19 blk}). */
    public static final double CUFF_FORWARD_BLOCKS = 0.19;

    /** Default safe dismount distance in front of the cross center (blocks). */
    public static final double DISMOUNT_FORWARD_BLOCKS = 0.95;

    /** Small vertical lift on dismount to avoid floor clipping. */
    public static final double DISMOUNT_LIFT_Y = 0.06;

    /** Initial server tick grace window for passenger attachment immediately after seat spawn. */
    public static final int SEAT_EMPTY_GRACE_TICKS = 3;

    private static final float DEG_TO_RAD = (float) (Math.PI / 180.0);

    /**
     * Pure-Java limb pose angles (in radians) targeting Minecraft {@code PlayerModel} {@code ModelPart}
     * fields ({@code xRot}, {@code yRot}, {@code zRot}) in MC's standard {@code rotationZYX(zRot, yRot, xRot)}
     * convention (shared identically by vanilla {@code PlayerModel} and {@code fbxskins} {@code SkinRenderer.read}):
     * <ul>
     *   <li>{@code +zRot} raises {@code rightArm} / spreads {@code rightLeg} outward (toward {@code -X}).</li>
     *   <li>{@code -zRot} raises {@code leftArm} / spreads {@code leftLeg} outward (toward {@code +X}).</li>
     *   <li>{@code -xRot} swings arms/legs forward ({@code -Z}); {@code +xRot} pulls them backward ({@code +Z}).</li>
     *   <li>{@code headXRot > 0} tilts the head downward; {@code headXRot < 0} tilts the head upward.</li>
     * </ul>
     */
    public record LimbPose(
            float headXRot,
            float headYRot,
            float headZRot,
            float bodyXRot,
            float bodyYRot,
            float bodyZRot,
            float leftArmXRot,
            float leftArmYRot,
            float leftArmZRot,
            float rightArmXRot,
            float rightArmYRot,
            float rightArmZRot,
            float leftLegXRot,
            float leftLegYRot,
            float leftLegZRot,
            float rightLegXRot,
            float rightLegYRot,
            float rightLegZRot,
            float verticalModelDropPx
    ) {}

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
                yOffset = 0.22;
                yawDelta = 0.0f;
                headPitch = 0.0f;
                tiltPitch = -5.0f;
                tiltRoll = 0.0f;
                crouching = false;
                armSpread = 122.0f;
            }
            case HIGH_SUSPEND -> {
                forward = FRONT_PAD_FORWARD_BLOCKS - 0.015;
                lateral = 0.0;
                yOffset = 0.48;
                yawDelta = 0.0f;
                headPitch = 18.0f;
                tiltPitch = -4.0f;
                tiltRoll = 0.0f;
                crouching = false;
                armSpread = 158.0f;
            }
            case KNEEL_RESTRAINT -> {
                forward = FRONT_PAD_FORWARD_BLOCKS + 0.02;
                lateral = 0.0;
                yOffset = 0.04;
                yawDelta = 0.0f;
                headPitch = -14.0f;
                tiltPitch = 6.0f;
                tiltRoll = 0.0f;
                crouching = true;
                armSpread = 142.0f;
            }
            case SIDE_LEAN -> {
                forward = FRONT_PAD_FORWARD_BLOCKS + 0.005;
                lateral = 0.12;
                yOffset = 0.24;
                yawDelta = 18.0f;
                headPitch = 6.0f;
                tiltPitch = -4.0f;
                tiltRoll = 16.0f;
                crouching = false;
                armSpread = 111.0f;
            }
            default -> {
                forward = FRONT_PAD_FORWARD_BLOCKS;
                lateral = 0.0;
                yOffset = 0.22;
                yawDelta = 0.0f;
                headPitch = 0.0f;
                tiltPitch = -5.0f;
                tiltRoll = 0.0f;
                crouching = false;
                armSpread = 122.0f;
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
     * Computes distinct, unmistakable Minecraft {@code PlayerModel} limb pose angles (in radians)
     * for all 4 {@link CrossPose} presets, aligned to the 4 steel cuffs on the St. Andrew's Cross
     * and read identically by both vanilla {@code PlayerModel} and {@code fbxskins} avatars.
     */
    public static LimbPose computeLimbPose(CrossPose pose) {
        CrossPose safePose = pose != null ? pose : CrossPose.X_SPREAD;
        return switch (safePose) {
            // Classic symmetrical star X-spread: arms raised diagonally (+122° right / -122° left)
            // into upper wrist cuffs, legs spread wide (+32° right / -32° left) into lower ankle cuffs.
            case X_SPREAD -> new LimbPose(
                    rad(0.0f), rad(0.0f), rad(0.0f),
                    rad(-4.0f), rad(0.0f), rad(0.0f),
                    rad(10.0f), rad(8.0f), rad(-122.0f),
                    rad(10.0f), rad(-8.0f), rad(122.0f),
                    rad(6.0f), rad(-8.0f), rad(-32.0f),
                    rad(6.0f), rad(8.0f), rad(32.0f),
                    0.0f
            );
            // High overhead suspension: arms pulled steeply overhead (+158° right / -158° left),
            // head tipped gently down (+18°), legs hanging closer together off the floor.
            case HIGH_SUSPEND -> new LimbPose(
                    rad(18.0f), rad(0.0f), rad(0.0f),
                    rad(-6.0f), rad(0.0f), rad(0.0f),
                    rad(8.0f), rad(12.0f), rad(-158.0f),
                    rad(8.0f), rad(-12.0f), rad(158.0f),
                    rad(6.0f), rad(-4.0f), rad(-8.0f),
                    rad(12.0f), rad(4.0f), rad(8.0f),
                    0.0f
            );
            // Low kneeling restraint: body dropped low & bowed slightly forward, legs folded back
            // (+54°), head tilted up (-14°), arms pulled high upward & outward (+142° / -142°).
            case KNEEL_RESTRAINT -> new LimbPose(
                    rad(-14.0f), rad(0.0f), rad(0.0f),
                    rad(12.5f), rad(0.0f), rad(0.0f),
                    rad(20.0f), rad(10.0f), rad(-142.0f),
                    rad(20.0f), rad(-10.0f), rad(142.0f),
                    rad(54.0f), rad(-6.0f), rad(-24.0f),
                    rad(54.0f), rad(6.0f), rad(24.0f),
                    3.2f
            );
            // Asymmetric dramatic side lean: torso twisted & canted right (-10° model zRot),
            // head glanced & canted (-14°), right arm stretched high (+140°), left arm wide (-82°),
            // right leg braced wide (+38°), left leg relaxed contrapposto (-14°, -16° forward).
            case SIDE_LEAN -> new LimbPose(
                    rad(6.0f), rad(-22.0f), rad(-14.0f),
                    rad(-3.0f), rad(14.0f), rad(-10.0f),
                    rad(14.0f), rad(12.0f), rad(-82.0f),
                    rad(12.0f), rad(-10.0f), rad(140.0f),
                    rad(-16.0f), rad(-6.0f), rad(-14.0f),
                    rad(8.0f), rad(10.0f), rad(38.0f),
                    0.0f
            );
        };
    }

    /**
     * Clamps and scales live player camera pitch (degrees) into a subtle bounded head-pitch delta
     * (radians) layered onto {@link LimbPose#headXRot()} so mounted players stay alive without
     * breaking the preset silhouette.
     */
    public static float clampLookPitchRad(float headPitchDeg) {
        if (!Float.isFinite(headPitchDeg)) {
            return 0.0f;
        }
        float rad = headPitchDeg * DEG_TO_RAD;
        return Math.clamp(rad, -0.45f, 0.45f) * 0.40f;
    }

    /**
     * Clamps and scales live player relative head yaw (degrees) into a subtle bounded head-yaw
     * delta (radians) layered onto {@link LimbPose#headYRot()}.
     */
    public static float clampLookYawRad(float headYawDeg) {
        if (!Float.isFinite(headYawDeg)) {
            return 0.0f;
        }
        float rad = headYawDeg * DEG_TO_RAD;
        return Math.clamp(rad, -0.75f, 0.75f) * 0.50f;
    }

    private static float rad(float degrees) {
        return degrees * DEG_TO_RAD;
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
