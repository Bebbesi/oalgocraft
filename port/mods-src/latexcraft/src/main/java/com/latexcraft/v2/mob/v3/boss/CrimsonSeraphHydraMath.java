package com.latexcraft.v2.mob.v3.boss;

/**
 * Pure-Java combat math, attribute constants, 2-phase thresholds, and safe hover/dive envelope
 * helpers for Boss 4: {@code latexcraft:crimson_seraph_hydra}.
 *
 * <p>Zero Minecraft client/server class dependencies so headless JUnit tests verify every
 * threshold, cooldown, damage falloff, and anti-stunlock invariant directly.
 */
public final class CrimsonSeraphHydraMath {

    public static final String ENTITY_ID = "crimson_seraph_hydra";
    public static final String TROPHY_ITEM_ID = "latexcraft:crimson_seraph_halo";

    // Core boss attributes
    public static final double MAX_HEALTH = 350.0;
    public static final double ARMOR = 8.0;
    public static final double KNOCKBACK_RESISTANCE = 0.85;
    public static final double ATTACK_DAMAGE = 11.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FOLLOW_RANGE = 48.0;
    public static final double STEP_HEIGHT = 1.5;
    public static final int EXPERIENCE_REWARD = 350;

    /** Phase 2 triggers strictly below 50% HP. */
    public static final float PHASE_2_THRESHOLD = 0.50F;

    // Synced action state IDs (shared between entity & client model/renderer)
    public static final int ACTION_IDLE = 0;
    public static final int ACTION_WING_GUST = 1;
    public static final int ACTION_TRIPLE_BITE = 2;
    public static final int ACTION_CRIMSON_NOVA = 3;
    public static final int ACTION_HOVER_ASCENT = 4;
    public static final int ACTION_DIVE_STRIKE = 5;

    // Phase 1+ : Sweeping Wing Gust
    public static final int WING_GUST_TELEGRAPH_TICKS = 14;
    public static final int WING_GUST_DURATION_TICKS = 22;
    public static final int WING_GUST_COOLDOWN_P1 = 105;
    public static final int WING_GUST_COOLDOWN_P2 = 82;
    public static final double WING_GUST_RADIUS_P1 = 8.0;
    public static final double WING_GUST_RADIUS_P2 = 9.5;
    public static final float WING_GUST_DAMAGE_P1 = 9.0F;
    public static final float WING_GUST_DAMAGE_P2 = 12.0F;
    public static final double WING_GUST_KNOCKBACK_P1 = 1.65;
    public static final double WING_GUST_KNOCKBACK_P2 = 2.10;

    // Phase 1+ : Triple-Bite Lunges (3 sequential head strikes: left -> right -> center)
    public static final int TRIPLE_BITE_STAGE_TICKS = 7;
    public static final int TRIPLE_BITE_TOTAL_TICKS = TRIPLE_BITE_STAGE_TICKS * 3;
    public static final int TRIPLE_BITE_COOLDOWN_P1 = 78;
    public static final int TRIPLE_BITE_COOLDOWN_P2 = 58;
    public static final double TRIPLE_BITE_REACH = 5.75;
    public static final float TRIPLE_BITE_SIDE_DAMAGE_P1 = 8.0F;
    public static final float TRIPLE_BITE_CENTER_DAMAGE_P1 = 12.0F;
    public static final float TRIPLE_BITE_SIDE_DAMAGE_P2 = 10.0F;
    public static final float TRIPLE_BITE_CENTER_DAMAGE_P2 = 15.0F;

    // Phase 2 (< 50% HP): Crimson Nova Burst
    public static final int CRIMSON_NOVA_TELEGRAPH_TICKS = 18;
    public static final int CRIMSON_NOVA_DURATION_TICKS = 26;
    public static final int CRIMSON_NOVA_COOLDOWN = 128;
    public static final double CRIMSON_NOVA_RADIUS = 10.5;
    public static final float CRIMSON_NOVA_DAMAGE = 15.0F;

    // Phase 2 (< 50% HP): Levitating / Hovering Dive Strike
    public static final int HOVER_ASCENT_TICKS = 20;
    public static final int DIVE_MAX_TICKS = 24;
    public static final int HOVER_DIVE_COOLDOWN = 136;
    public static final double HOVER_ALTITUDE_ABOVE_TARGET = 5.5;
    public static final double HOVER_MAX_ALTITUDE_OFFSET = 10.0;
    public static final double DIVE_SPEED = 1.32;
    public static final double DIVE_IMPACT_RADIUS = 5.5;
    public static final float DIVE_IMPACT_DAMAGE = 16.0F;

    // Anti-stunlock global recovery windows & roar timing
    public static final int ROAR_DURATION_TICKS = 30;
    public static final int GLOBAL_SPECIAL_RECOVERY_TICKS = 24;
    public static final int POST_NOVA_RECOVERY_TICKS = 34;
    public static final int POST_DIVE_RECOVERY_TICKS = 30;
    public static final int POST_PHASE_SHIFT_RECOVERY_TICKS = 36;

    private CrimsonSeraphHydraMath() {}

    /** Computes clamped HP fraction in {@code [0..1]}. */
    public static float computeHealthFraction(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(health / maxHealth, 0.0F, 1.0F);
    }

    /** Returns {@code 0} for Phase 1 ({@code >= 50% HP}) or {@code 1} for Phase 2 ({@code < 50% HP}). */
    public static int phaseIndexForHealth(float health, float maxHealth) {
        return computeHealthFraction(health, maxHealth) < PHASE_2_THRESHOLD ? 1 : 0;
    }

    /** True strictly when boss escalates from Phase 1 (0) to Phase 2 (1). */
    public static boolean didEscalateToPhase2(int currentPhaseIndex, int nextPhaseIndex) {
        return currentPhaseIndex == 0 && nextPhaseIndex >= 1;
    }

    public static double wingGustRadius(int phaseIndex) {
        return phaseIndex >= 1 ? WING_GUST_RADIUS_P2 : WING_GUST_RADIUS_P1;
    }

    public static float wingGustDamage(int phaseIndex) {
        return phaseIndex >= 1 ? WING_GUST_DAMAGE_P2 : WING_GUST_DAMAGE_P1;
    }

    public static double wingGustKnockback(int phaseIndex) {
        return phaseIndex >= 1 ? WING_GUST_KNOCKBACK_P2 : WING_GUST_KNOCKBACK_P1;
    }

    public static int wingGustCooldown(int phaseIndex) {
        return phaseIndex >= 1 ? WING_GUST_COOLDOWN_P2 : WING_GUST_COOLDOWN_P1;
    }

    public static int tripleBiteCooldown(int phaseIndex) {
        return phaseIndex >= 1 ? TRIPLE_BITE_COOLDOWN_P2 : TRIPLE_BITE_COOLDOWN_P1;
    }

    /** Damage for triple-bite head index: {@code 1} = left, {@code 3} = right, {@code 2} = heavy center bite. */
    public static float tripleBiteDamage(int phaseIndex, int headSlot) {
        boolean center = (headSlot == 2);
        if (phaseIndex >= 1) {
            return center ? TRIPLE_BITE_CENTER_DAMAGE_P2 : TRIPLE_BITE_SIDE_DAMAGE_P2;
        }
        return center ? TRIPLE_BITE_CENTER_DAMAGE_P1 : TRIPLE_BITE_SIDE_DAMAGE_P1;
    }

    /** Maps elapsed triple-bite tick {@code [0..20]} to active lunging head ({@code 1=L, 3=R, 2=C}). */
    public static int activeHeadForTripleBiteTick(int elapsedTicks) {
        int stage = Math.clamp(elapsedTicks / TRIPLE_BITE_STAGE_TICKS, 0, 2);
        return switch (stage) {
            case 0 -> 1; // Left head lunge
            case 1 -> 3; // Right head lunge
            default -> 2; // Center alpha head crushing bite
        };
    }

    /** Radial falloff damage: 100% at center, smoothly tapering down to 35% at outer edge, 0 outside. */
    public static float radialFalloffDamage(float baseDamage, double distance, double radius) {
        if (!Float.isFinite(baseDamage) || baseDamage <= 0.0F
                || !Double.isFinite(distance) || !Double.isFinite(radius) || radius <= 0.0) {
            return 0.0F;
        }
        if (distance > radius) {
            return 0.0F;
        }
        double norm = Math.clamp(distance / radius, 0.0, 1.0);
        double factor = 1.0 - 0.65 * norm;
        return (float) (baseDamage * factor);
    }

    /** Safely clamps hovering target Y inside world build height and below any ceiling margin. */
    public static double clampHoverTargetY(double targetY, double minBuildY, double maxBuildY) {
        double desired = targetY + HOVER_ALTITUDE_ABOVE_TARGET;
        double safeMin = Math.max(minBuildY + 4.0, targetY + 2.5);
        double safeMax = Math.min(maxBuildY - 8.0, targetY + HOVER_MAX_ALTITUDE_OFFSET);
        if (safeMax < safeMin) {
            return Math.min(maxBuildY - 4.0, Math.max(minBuildY + 4.0, targetY + 2.0));
        }
        return Math.clamp(desired, safeMin, safeMax);
    }
}
