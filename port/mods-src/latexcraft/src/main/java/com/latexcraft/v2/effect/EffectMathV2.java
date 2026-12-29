package com.latexcraft.v2.effect;

import com.latexcraft.v2.LatexV2Contracts;

/**
 * Pure-Java math and gameplay helpers for all LatexCraft v2.0 MobEffects.
 *
 * <p>Contains zero Minecraft registry or client-only references so it can be unit-tested directly
 * in JUnit without booting a game instance.
 */
public final class EffectMathV2 {
    public static final int MAX_COATING_DURATION_TICKS = 120 * LatexV2Contracts.TICKS_PER_SECOND;
    public static final int MAX_RUBBERSCREEN_DURATION_TICKS = 60 * LatexV2Contracts.TICKS_PER_SECOND;

    public static final double DEFAULT_BOUND_SLACK_RADIUS = 1.75;
    public static final double MAX_BOUND_PULL_SPEED = 0.65;
    public static final double BOUND_PULL_GAIN = 0.16;

    public static final float MIN_COMBINED_DAMAGE_MULTIPLIER = 0.15f;

    /** Logical damage categories used for pure-Java mitigation calculations. */
    public enum DamageCategory {
        GENERIC,
        FIRE,
        LIGHTNING,
        GOO_HAZARD,
        FALL,
        MAGIC
    }

    /** Lightweight immutable 3D vector for pure-Java pull/velocity calculations. */
    public record Vec3d(double x, double y, double z) {
        public static final Vec3d ZERO = new Vec3d(0.0, 0.0, 0.0);

        public double length() {
            return Math.sqrt(x * x + y * y + z * z);
        }

        public double lengthSquared() {
            return x * x + y * y + z * z;
        }
    }

    private EffectMathV2() {}

    /**
     * Stacks coating duration cleanly up to {@code maxTicks}, preventing negative durations or
     * integer overflow.
     */
    public static int stackCoatingDuration(int existingTicks, int addedTicks, int maxTicks) {
        int safeCap = Math.max(0, maxTicks);
        int safeExisting = Math.max(0, existingTicks);
        int safeAdded = Math.max(0, addedTicks);
        long combined = (long) safeExisting + (long) safeAdded;
        return (int) Math.min(safeCap, combined);
    }

    /**
     * Stacks coating duration using the default v2 cap ({@link #MAX_COATING_DURATION_TICKS}).
     */
    public static int stackCoatingDuration(int existingTicks, int addedTicks) {
        return stackCoatingDuration(existingTicks, addedTicks, MAX_COATING_DURATION_TICKS);
    }

    /**
     * Computes normalized coating opacity/intensity in {@code [0.0f, 1.0f]} for client coating
     * overlays, smoothly fading out during the final 25% of duration.
     */
    public static float coatingIntensity(int remainingTicks, int referenceDurationTicks) {
        if (remainingTicks <= 0 || referenceDurationTicks <= 0) {
            return 0.0f;
        }
        float ratio = (float) remainingTicks / (float) referenceDurationTicks;
        if (ratio >= 0.25f) {
            return 1.0f;
        }
        return clamp01(ratio / 0.25f);
    }

    /**
     * Mild damage multiplier granted by {@code goo_coated_black} (8%..20% mitigation).
     */
    public static float computeBlackGooDamageMultiplier(int amplifier) {
        int amp = clampAmplifier(amplifier);
        return Math.max(0.80f, 0.92f - 0.03f * amp);
    }

    /**
     * Mild armor/insulation damage multiplier granted by {@code goo_coated_white}. Offers extra
     * insulation against fire and lightning hazards.
     */
    public static float computeWhiteGooDamageMultiplier(int amplifier, DamageCategory category) {
        int amp = clampAmplifier(amplifier);
        if (category == DamageCategory.LIGHTNING || category == DamageCategory.FIRE) {
            return Math.max(0.70f, 0.82f - 0.03f * amp);
        }
        return Math.max(0.84f, 0.94f - 0.025f * amp);
    }

    /**
     * Protective rubber-film shield multiplier granted by {@code rubberscreen}. Strongly reduces
     * fire, lightning, and goo-hazard damage while providing solid general resistance.
     */
    public static float computeRubberscreenDamageMultiplier(int amplifier, DamageCategory category) {
        int amp = clampAmplifier(amplifier);
        if (category == DamageCategory.FIRE
                || category == DamageCategory.LIGHTNING
                || category == DamageCategory.GOO_HAZARD) {
            return Math.max(0.25f, 0.55f - 0.08f * amp);
        }
        return Math.max(0.60f, 0.82f - 0.05f * amp);
    }

    /**
     * Combines multiple independent damage multipliers and clamps them to
     * {@code [MIN_COMBINED_DAMAGE_MULTIPLIER, 1.0f]}.
     */
    public static float combineDamageMultipliers(float... multipliers) {
        if (multipliers == null || multipliers.length == 0) {
            return 1.0f;
        }
        float combined = 1.0f;
        for (float m : multipliers) {
            if (Float.isFinite(m) && m > 0.0f) {
                combined *= Math.min(1.0f, m);
            }
        }
        return Math.max(MIN_COMBINED_DAMAGE_MULTIPLIER, Math.min(1.0f, combined));
    }

    /**
     * Computes absorption shield HP granted by {@code rubberscreen} (4 HP at amp 0, +2 HP per level,
     * capped at amp 4 = 12 HP).
     */
    public static float computeRubberscreenAbsorption(int amplifier) {
        int amp = clampAmplifier(amplifier);
        return 4.0f + 2.0f * amp;
    }

    /**
     * Computes armor bonus granted by {@code rubberscreen} (2.0 at amp 0, +1.0 per level).
     */
    public static double computeRubberscreenArmorBonus(int amplifier) {
        int amp = clampAmplifier(amplifier);
        return 2.0 + 1.0 * amp;
    }

    /**
     * Computes mild movement speed bonus fraction granted by {@code rubberscreen}.
     */
    public static double computeRubberscreenSpeedBonus(int amplifier) {
        int amp = clampAmplifier(amplifier);
        return 0.08 + 0.03 * amp;
    }

    /**
     * Computes crisp pulsing HUD border shimmer alpha in
     * {@code [0.0f, LatexV2Contracts.RUBBERSCREEN_MAX_OVERLAY_ALPHA]} for client overlays.
     */
    public static float computeRubberscreenShimmerAlpha(
            int remainingTicks, int referenceDurationTicks, float timeSeconds) {
        float fade = coatingIntensity(remainingTicks, referenceDurationTicks);
        if (fade <= 0.0f) {
            return 0.0f;
        }
        float pulse = 0.78f + 0.22f * (float) Math.sin(timeSeconds * 3.5);
        return clamp01(fade * pulse * LatexV2Contracts.RUBBERSCREEN_MAX_OVERLAY_ALPHA);
    }

    /**
     * Computes the periodic regen tick interval for goo coating effects.
     */
    public static int computeCoatingHealIntervalTicks(int amplifier) {
        int amp = clampAmplifier(amplifier);
        return Math.max(15, LatexV2Contracts.GOO_COATED_HEAL_INTERVAL_TICKS - amp * 5);
    }

    /**
     * Computes the inward elastic pull velocity vector for {@code rubber_bound} when an entity
     * moves farther than {@code slackRadius} from its anchor coordinates.
     */
    public static Vec3d computeBoundPullVector(
            double entityX,
            double entityY,
            double entityZ,
            double anchorX,
            double anchorY,
            double anchorZ,
            double slackRadius,
            int amplifier) {
        double dx = anchorX - entityX;
        double dy = anchorY - entityY;
        double dz = anchorZ - entityZ;
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
        double safeSlack = Math.max(0.0, slackRadius);
        if (!Double.isFinite(dist) || dist <= safeSlack || dist < 1.0e-6) {
            return Vec3d.ZERO;
        }
        int amp = clampAmplifier(amplifier);
        double stretch = dist - safeSlack;
        double speed = Math.min(MAX_BOUND_PULL_SPEED, stretch * BOUND_PULL_GAIN * (1.0 + 0.25 * amp));
        double invDist = 1.0 / dist;
        return new Vec3d(dx * invDist * speed, dy * invDist * speed * 0.65, dz * invDist * speed);
    }

    /**
     * Computes periodic tension damage dealt by {@code rubber_bound} when straining against the
     * anchor rope.
     */
    public static float computeBoundTensionDamage(
            double distanceFromAnchor, double slackRadius, int amplifier) {
        int amp = clampAmplifier(amplifier);
        double safeSlack = Math.max(0.0, slackRadius);
        double stretch = Math.max(0.0, distanceFromAnchor - safeSlack);
        if (stretch <= 0.05) {
            return 0.0f;
        }
        float raw = 1.0f + 0.5f * amp + (float) (stretch * 0.35);
        return Math.min(4.0f, raw);
    }

    /**
     * Returns whether {@code rubber_bound} should apply a tension damage pulse on this tick.
     */
    public static boolean shouldTickBoundTension(int tickCounter, int amplifier) {
        int amp = clampAmplifier(amplifier);
        int interval = Math.max(15, 40 - 5 * amp);
        return tickCounter > 0 && (tickCounter % interval == 0);
    }

    /**
     * Computes the locked velocity for {@code rubber_caged}: zeroes horizontal movement and upward
     * jump velocity while allowing gentle downward gravity settle.
     */
    public static Vec3d computeCagedVelocity(double currentYVelocity) {
        double safeY = Double.isFinite(currentYVelocity) ? Math.min(0.0, currentYVelocity) : 0.0;
        return new Vec3d(0.0, safeY, 0.0);
    }

    /**
     * Returns whether a teleport attempt should be blocked by {@code rubber_caged}.
     */
    public static boolean shouldBlockTeleport(boolean hasRubberCaged, boolean isAdminCommand) {
        return hasRubberCaged && !isAdminCommand;
    }

    private static int clampAmplifier(int amplifier) {
        return Math.max(0, Math.min(4, amplifier));
    }

    private static float clamp01(float v) {
        return Math.max(0.0f, Math.min(1.0f, v));
    }
}
