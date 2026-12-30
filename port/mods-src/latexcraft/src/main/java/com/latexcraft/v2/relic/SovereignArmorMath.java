package com.latexcraft.v2.relic;

/**
 * Pure-Java balance constants, full-set threshold logic, and zero-GC passive refresh helpers for
 * the 4-piece {@code Sovereign Abyssal Armor} set ({@link ModSovereignArmorV5}).
 *
 * <p>Kept completely free of Minecraft registry bootstrap so unit tests can validate every stat
 * and steady-state throttle rule directly.
 */
public final class SovereignArmorMath {

    public static final int FULL_SET_PIECES = 4;

    // Netherite+ Armor Material stats
    public static final int DURABILITY_MULTIPLIER = 42;
    public static final int ENCHANTABILITY = 20;
    public static final int HELMET_DEFENSE = 4;
    public static final int CHESTPLATE_DEFENSE = 9;
    public static final int LEGGINGS_DEFENSE = 7;
    public static final int BOOTS_DEFENSE = 4;
    public static final int BODY_DEFENSE = 18;
    public static final int TOTAL_DEFENSE = HELMET_DEFENSE + CHESTPLATE_DEFENSE + LEGGINGS_DEFENSE + BOOTS_DEFENSE;

    public static final float TOUGHNESS_PER_PIECE = 3.5F;
    public static final float TOTAL_TOUGHNESS = TOUGHNESS_PER_PIECE * FULL_SET_PIECES;

    public static final float KNOCKBACK_RESISTANCE_PER_PIECE = 0.15F;
    public static final float TOTAL_KNOCKBACK_RESISTANCE = KNOCKBACK_RESISTANCE_PER_PIECE * FULL_SET_PIECES;

    // Throttled 20-tick zero-GC full-set passive timings
    public static final int PASSIVE_TICK_INTERVAL = 20;
    public static final int SET_BUFF_DURATION_TICKS = 80;
    public static final int SET_BUFF_REFRESH_THRESHOLD_TICKS = 35;

    private SovereignArmorMath() {}

    /** Returns {@code true} when all 4 armor slots hold Sovereign Abyssal pieces. */
    public static boolean isFullSet(int equippedPieces) {
        return equippedPieces >= FULL_SET_PIECES;
    }

    /**
     * Staggered 20-tick passive cadence distributing server checks evenly across players by entity ID.
     */
    public static boolean shouldTickPassive(long gameTime, int entityId) {
        return Math.floorMod(gameTime + (long) entityId, PASSIVE_TICK_INTERVAL) == 0L;
    }

    /**
     * Zero-GC steady-state refresh guard: skips allocating a new {@code MobEffectInstance} while a
     * stronger effect is already active or sufficient duration remains.
     */
    public static boolean shouldRefreshEffect(
            int currentDurationTicks,
            int currentAmplifier,
            int targetAmplifier,
            int refreshThresholdTicks
    ) {
        if (currentDurationTicks < 0) {
            return true;
        }
        if (currentAmplifier > targetAmplifier) {
            return false;
        }
        if (currentAmplifier < targetAmplifier) {
            return true;
        }
        return currentDurationTicks <= refreshThresholdTicks;
    }
}
