package com.latexcraft.v2.tree;

import com.latexcraft.v2.LatexV2Contracts;

/**
 * Pure-Java, Minecraft-free testable math helpers for the unique Latex Tree system:
 * 30x tap multiplier, canopy detection, aura charge accumulation/decay, and fruit maturation.
 */
public final class LatexTreeMath {
    public static final int TAP_MULTIPLIER = LatexV2Contracts.LATEX_TREE_TAP_MULTIPLIER;
    public static final int FRUIT_MAX_AGE = 2;

    private LatexTreeMath() {}

    /** Returns {@code 30} for a Latex Tree log and {@code 1} for any normal log. */
    public static int tapMultiplierFor(boolean isLatexTreeLog) {
        return isLatexTreeLog ? TAP_MULTIPLIER : 1;
    }

    /**
     * Computes the tapped mB output for a single drip cycle, guarding against negative input
     * and integer overflow.
     */
    public static int computeTapYieldMb(int baseDripMb, boolean isLatexTreeLog) {
        if (baseDripMb <= 0) {
            return 0;
        }
        long scaled = (long) baseDripMb * (long) tapMultiplierFor(isLatexTreeLog);
        return scaled > Integer.MAX_VALUE ? Integer.MAX_VALUE : (int) scaled;
    }

    /**
     * Returns {@code true} when a player stands under an active Latex Tree canopy
     * (at least one {@code latex_tree_leaves} overhead AND at least one {@code latex_tree_log} nearby).
     */
    public static boolean isUnderLatexCanopy(int overheadLeavesCount, int nearbyLogCount) {
        return overheadLeavesCount > 0 && nearbyLogCount > 0;
    }

    /**
     * Advances (when under canopy) or smoothly decays (when outside canopy) the player's
     * canopy aura charge in ticks, clamped to {@code [0, requiredTicks]}.
     */
    public static int advanceAuraProgress(
            int currentTicks,
            boolean underCanopy,
            int deltaTicks,
            int requiredTicks
    ) {
        if (requiredTicks <= 0) {
            return underCanopy ? 0 : 0;
        }
        int safeCurrent = Math.max(0, Math.min(currentTicks, requiredTicks));
        int safeDelta = Math.max(0, deltaTicks);
        if (underCanopy) {
            long next = (long) safeCurrent + safeDelta;
            return (int) Math.min(requiredTicks, next);
        }
        // Decay at 2x speed when stepping out from under the canopy so partial progress resets cleanly.
        long decayed = (long) safeCurrent - ((long) safeDelta * 2L);
        return (int) Math.max(0L, decayed);
    }

    /** Returns {@code true} once the player has stood under the canopy for the full required duration. */
    public static boolean isAuraCharged(int currentTicks, int requiredTicks) {
        return requiredTicks > 0 && currentTicks >= requiredTicks;
    }

    /** Returns normalized aura charge progress in {@code [0.0f, 1.0f]}. */
    public static float auraProgressFraction(int currentTicks, int requiredTicks) {
        if (requiredTicks <= 0 || currentTicks <= 0) {
            return 0.0f;
        }
        return Math.min(1.0f, (float) currentTicks / (float) requiredTicks);
    }

    /**
     * Returns {@code true} when the canopy aura is fully charged and enough ticks have elapsed
     * since the last heal/feed/coating pulse.
     */
    public static boolean shouldTriggerAuraPulse(
            int currentTicks,
            int requiredTicks,
            int ticksSinceLastPulse,
            int pulseIntervalTicks
    ) {
        return isAuraCharged(currentTicks, requiredTicks)
                && pulseIntervalTicks > 0
                && ticksSinceLastPulse >= pulseIntervalTicks;
    }

    /**
     * Pure maturation helper for {@code latex_tree_fruit_block} (`age=0..2`).
     * Advances age by 1 when {@code currentAge < maxAge} and {@code randomRoll01 < matureChance}.
     */
    public static int computeNextFruitAge(
            int currentAge,
            int maxAge,
            double randomRoll01,
            double matureChance
    ) {
        int clamped = Math.max(0, Math.min(currentAge, maxAge));
        if (clamped >= maxAge || matureChance <= 0.0) {
            return clamped;
        }
        if (randomRoll01 >= 0.0 && randomRoll01 < matureChance) {
            return clamped + 1;
        }
        return clamped;
    }

    /**
     * Returns {@code true} when a natural (non-persistent) canopy leaf should spawn a hanging
     * {@code latex_tree_fruit_block} into an air gap directly beneath it.
     */
    public static boolean shouldSpawnFruitUnderLeaf(
            boolean blockBelowIsAir,
            boolean isPersistentLeaf,
            double randomRoll01,
            double spawnChance
    ) {
        if (!blockBelowIsAir || isPersistentLeaf || spawnChance <= 0.0) {
            return false;
        }
        return randomRoll01 >= 0.0 && randomRoll01 < spawnChance;
    }

    /** Returns {@code true} when the hanging latex fruit is ripe and ready to harvest. */
    public static boolean isFruitRipe(int age) {
        return age >= FRUIT_MAX_AGE;
    }
}
