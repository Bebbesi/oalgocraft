package com.latexcraft.v2.mob.v8.mount;

import net.minecraft.util.Mth;
import net.minecraft.world.phys.Vec3;

/**
 * Pure-Java zero-GC riding, jumping, aquatic propulsion, cliff-gliding, banking, and safe
 * dismount math for Wave {@code v1.0.66} (V8) Rideable Latex Dimension Mounts
 * ({@code obsidian_velvet_steed} and {@code abyssal_manta_mount}).
 *
 * <p>Pre-allocates quantized immutable {@link Vec3} input lookup tables once at class load so
 * ridden steering runs with literally zero heap allocations per tick. Strictly dedicated-server
 * safe (zero client imports).
 */
public final class MountPhysicsV8Math {

    /** Quantization half-steps per axis: indices {@code 0..8} map linearly to {@code [-1.0 .. +1.0]} in {@code 0.25} steps. */
    private static final int AXIS_STEPS = 9;
    private static final int AXIS_MID = 4;

    private static final Vec3[][] HORIZONTAL_LUT = buildHorizontalLut();
    private static final Vec3[][][] VOLUME_LUT = buildVolumeLut();

    /** Pre-allocated horizontal dismount probe offsets {@code {dx, dz}} prioritizing flanks and open space. */
    public static final int[][] DISMOUNT_OFFSETS = {
            {1, 0},
            {-1, 0},
            {0, 1},
            {0, -1},
            {1, 1},
            {-1, 1},
            {1, -1},
            {-1, -1}
    };

    public static final double STEED_SPRINT_MULT = 1.32;
    public static final double STEED_LATEX_STRIDE_MULT = 1.12;
    public static final float STEED_STRAFE_FACTOR = 0.52F;
    public static final float STEED_REVERSE_FACTOR = 0.35F;

    public static final double MANTA_AQUATIC_BASE_SPEED = 0.34;
    public static final double MANTA_AQUATIC_SPRINT_SPEED = 0.52;
    public static final double MANTA_GLIDE_BASE_SPEED = 0.38;
    public static final double MANTA_GLIDE_SPRINT_SPEED = 0.48;
    public static final double MANTA_GROUND_SKIM_SPEED = 0.24;

    public static final double MANTA_GLIDE_FLARE_DESCENT = -0.048;
    public static final double MANTA_GLIDE_LEVEL_DESCENT = -0.078;
    public static final double MANTA_GLIDE_MAX_DIVE_DESCENT = -0.22;

    public static final float MAX_BANK_ROLL = 0.58F;
    public static final float MAX_PITCH_TILT = 0.65F;

    private MountPhysicsV8Math() {}

    private static Vec3[][] buildHorizontalLut() {
        Vec3[][] table = new Vec3[AXIS_STEPS][AXIS_STEPS];
        for (int ix = 0; ix < AXIS_STEPS; ix++) {
            double x = (ix - AXIS_MID) * 0.25;
            for (int iz = 0; iz < AXIS_STEPS; iz++) {
                double z = (iz - AXIS_MID) * 0.25;
                table[ix][iz] = (ix == AXIS_MID && iz == AXIS_MID) ? Vec3.ZERO : new Vec3(x, 0.0, z);
            }
        }
        return table;
    }

    private static Vec3[][][] buildVolumeLut() {
        Vec3[][][] table = new Vec3[AXIS_STEPS][AXIS_STEPS][AXIS_STEPS];
        for (int ix = 0; ix < AXIS_STEPS; ix++) {
            double x = (ix - AXIS_MID) * 0.25;
            for (int iy = 0; iy < AXIS_STEPS; iy++) {
                double y = (iy - AXIS_MID) * 0.25;
                for (int iz = 0; iz < AXIS_STEPS; iz++) {
                    double z = (iz - AXIS_MID) * 0.25;
                    if (ix == AXIS_MID && iy == AXIS_MID && iz == AXIS_MID) {
                        table[ix][iy][iz] = Vec3.ZERO;
                    } else if (iy == AXIS_MID) {
                        table[ix][iy][iz] = HORIZONTAL_LUT[ix][iz];
                    } else {
                        table[ix][iy][iz] = new Vec3(x, y, z);
                    }
                }
            }
        }
        return table;
    }

    private static int quantizeAxis(float value) {
        if (!Float.isFinite(value)) {
            return AXIS_MID;
        }
        float clamped = Math.clamp(value, -1.0F, 1.0F);
        int idx = Math.round(clamped * AXIS_MID) + AXIS_MID;
        return Math.clamp(idx, 0, AXIS_STEPS - 1);
    }

    /** Zero-GC cached horizontal WASD input vector for {@link ObsidianVelvetSteedEntity}. */
    public static Vec3 resolveSteedRiddenInput(float playerStrafe, float playerForward) {
        float safeStrafe = Float.isFinite(playerStrafe) ? playerStrafe * STEED_STRAFE_FACTOR : 0.0F;
        float safeForward = Float.isFinite(playerForward) ? playerForward : 0.0F;
        if (safeForward < 0.0F) {
            safeForward *= STEED_REVERSE_FACTOR;
        }
        return HORIZONTAL_LUT[quantizeAxis(safeStrafe)][quantizeAxis(safeForward)];
    }

    /** Zero-GC cached 3D aquatic swimming input vector for {@link AbyssalMantaMountEntity}. */
    public static Vec3 resolveMantaAquaticInput(
            float playerStrafe,
            float playerForward,
            float lookPitchDeg,
            boolean jumpHeld,
            boolean sneakHeld
    ) {
        float safeStrafe = Float.isFinite(playerStrafe) ? Math.clamp(playerStrafe * 0.65F, -1.0F, 1.0F) : 0.0F;
        float safeForward = Float.isFinite(playerForward) ? Math.clamp(playerForward, -1.0F, 1.0F) : 0.0F;
        float clampedPitch = Float.isFinite(lookPitchDeg) ? Math.clamp(lookPitchDeg, -55.0F, 55.0F) : 0.0F;
        float pitchRad = clampedPitch * Mth.DEG_TO_RAD;

        float horizForward = safeForward * Mth.cos(pitchRad);
        float vertical = -safeForward * Mth.sin(pitchRad);
        if (jumpHeld) {
            vertical += 0.60F;
        }
        if (sneakHeld) {
            vertical -= 0.55F;
        }
        if (safeForward < 0.0F) {
            horizForward *= 0.45F;
        }
        return VOLUME_LUT[quantizeAxis(safeStrafe)][quantizeAxis(vertical)][quantizeAxis(horizForward)];
    }

    /** Zero-GC cached aerodynamic cliff-glide input vector for {@link AbyssalMantaMountEntity}. */
    public static Vec3 resolveMantaGlideInput(float playerStrafe, float playerForward) {
        float safeStrafe = Float.isFinite(playerStrafe) ? Math.clamp(playerStrafe * 0.70F, -1.0F, 1.0F) : 0.0F;
        float safeForward = Float.isFinite(playerForward) ? Math.clamp(playerForward, -1.0F, 1.0F) : 0.0F;
        float glideForward = safeForward >= 0.0F ? Math.max(0.30F, safeForward) : safeForward * 0.25F;
        return HORIZONTAL_LUT[quantizeAxis(safeStrafe)][quantizeAxis(glideForward)];
    }

    /** Zero-GC cached shoreline ground-skim input vector for {@link AbyssalMantaMountEntity}. */
    public static Vec3 resolveMantaGroundInput(float playerStrafe, float playerForward) {
        float safeStrafe = Float.isFinite(playerStrafe) ? playerStrafe * 0.50F : 0.0F;
        float safeForward = Float.isFinite(playerForward) ? playerForward : 0.0F;
        if (safeForward < 0.0F) {
            safeForward *= 0.35F;
        }
        return HORIZONTAL_LUT[quantizeAxis(safeStrafe)][quantizeAxis(safeForward)];
    }

    /** Vanilla-compatible smooth jump charge curve mapping client power {@code 0..100} to {@code [0.40F..1.00F]}. */
    public static float computeSteedJumpScale(int jumpPower) {
        int clamped = Math.clamp(jumpPower, 0, 100);
        if (clamped >= 90) {
            return 1.0F;
        }
        return 0.40F + 0.40F * (clamped / 90.0F);
    }

    /** Computes vertical leap velocity for {@link ObsidianVelvetSteedEntity}. */
    public static double computeSteedJumpVelocity(float jumpScale, double baseJumpStrength, float jumpBoostPower) {
        double safeScale = Float.isFinite(jumpScale) ? Math.clamp(jumpScale, 0.0F, 1.0F) : 0.0;
        double safeBase = Double.isFinite(baseJumpStrength) ? Math.max(0.0, baseJumpStrength) : 0.0;
        double safeBoost = Float.isFinite(jumpBoostPower) ? Math.max(0.0F, jumpBoostPower) : 0.0;
        return safeBase * safeScale + safeBoost;
    }

    /** Computes ridden ground/liquid-stride speed for {@link ObsidianVelvetSteedEntity}. */
    public static float computeSteedRiddenSpeed(double baseSpeed, boolean sprinting, boolean stridingLatex) {
        double safeBase = Double.isFinite(baseSpeed) ? Math.max(0.05, baseSpeed) : 0.36;
        double speed = safeBase;
        if (sprinting) {
            speed *= STEED_SPRINT_MULT;
        }
        if (stridingLatex) {
            speed *= STEED_LATEX_STRIDE_MULT;
        }
        return (float) Math.clamp(speed, 0.05, 0.72);
    }

    /**
     * Computes smooth cliff-glide vertical velocity for {@link AbyssalMantaMountEntity}:
     * flaring or sprinting holds a shallow soaring descent, while pitching downward accelerates
     * into a sleek dive without ever exceeding terminal glide bounds.
     */
    public static double computeMantaGlideVerticalVelocity(
            double currentVy,
            float lookPitchDeg,
            boolean sprinting,
            boolean forwardPressed
    ) {
        double safeVy = Double.isFinite(currentVy) ? currentVy : 0.0;
        float clampedPitch = Float.isFinite(lookPitchDeg) ? Math.clamp(lookPitchDeg, -45.0F, 60.0F) : 0.0F;

        double targetTerminal;
        if (clampedPitch > 12.0F) {
            double diveFrac = (clampedPitch - 12.0F) / 48.0;
            targetTerminal = Mth.lerp(diveFrac, MANTA_GLIDE_LEVEL_DESCENT, MANTA_GLIDE_MAX_DIVE_DESCENT);
        } else if (sprinting && forwardPressed) {
            targetTerminal = MANTA_GLIDE_FLARE_DESCENT;
        } else {
            targetTerminal = MANTA_GLIDE_LEVEL_DESCENT;
        }

        if (safeVy < targetTerminal) {
            return Mth.lerp(0.32, safeVy, targetTerminal);
        }
        if (safeVy > 0.0) {
            return safeVy * 0.90;
        }
        return Math.max(targetTerminal, safeVy - 0.014);
    }

    /** Smooth angle interpolation wrapping across {@code [-180, +180]} degrees. */
    public static float computeSmoothYawStep(float currentYaw, float targetYaw, float turnFactor) {
        if (!Float.isFinite(currentYaw) || !Float.isFinite(targetYaw)) {
            return 0.0F;
        }
        float alpha = Float.isFinite(turnFactor) ? Math.clamp(turnFactor, 0.0F, 1.0F) : 0.25F;
        float delta = Mth.wrapDegrees(targetYaw - currentYaw);
        return Mth.wrapDegrees(currentYaw + delta * alpha);
    }

    /** Computes aerodynamic banking roll angle (radians) from yaw turn rate and lateral strafe. */
    public static float computeMantaBankRoll(float prevYawDeg, float currentYawDeg, float strafeInput) {
        float yawDelta = (Float.isFinite(prevYawDeg) && Float.isFinite(currentYawDeg))
                ? Mth.wrapDegrees(currentYawDeg - prevYawDeg)
                : 0.0F;
        float safeStrafe = Float.isFinite(strafeInput) ? Math.clamp(strafeInput, -1.0F, 1.0F) : 0.0F;
        float raw = (yawDelta * 0.032F) - (safeStrafe * 0.28F);
        return Math.clamp(raw, -MAX_BANK_ROLL, MAX_BANK_ROLL);
    }

    /** Clamps visual model pitch tilt (radians) for diving/climbing mantas. */
    public static float computeMantaPitchTilt(float pitchDeg) {
        if (!Float.isFinite(pitchDeg)) {
            return 0.0F;
        }
        return Math.clamp(pitchDeg * Mth.DEG_TO_RAD * 0.72F, -MAX_PITCH_TILT, MAX_PITCH_TILT);
    }

    /** Pure-Java altitude clamp for wild manta lagoon patrolling. */
    public static double clampPatrolAltitude(double desiredY, double surfaceY, double minBuildY, double maxBuildY) {
        double safeSurface = Double.isFinite(surfaceY) ? surfaceY : 64.0;
        double lo = Math.max(minBuildY + 4.0, safeSurface - 3.5);
        double hi = Math.min(maxBuildY - 8.0, safeSurface + 2.5);
        if (hi < lo) {
            return lo;
        }
        double safeDesired = Double.isFinite(desiredY) ? desiredY : safeSurface;
        return Math.clamp(safeDesired, lo, hi);
    }

    /** Computes forward X offset in front of a player facing {@code yawDeg}. */
    public static double computeSummonOffsetX(float yawDeg, double distance) {
        if (!Float.isFinite(yawDeg) || !Double.isFinite(distance)) {
            return 0.0;
        }
        return -Mth.sin(yawDeg * Mth.DEG_TO_RAD) * Math.clamp(distance, 0.5, 6.0);
    }

    /** Computes forward Z offset in front of a player facing {@code yawDeg}. */
    public static double computeSummonOffsetZ(float yawDeg, double distance) {
        if (!Float.isFinite(yawDeg) || !Double.isFinite(distance)) {
            return 0.0;
        }
        return Mth.cos(yawDeg * Mth.DEG_TO_RAD) * Math.clamp(distance, 0.5, 6.0);
    }
}
