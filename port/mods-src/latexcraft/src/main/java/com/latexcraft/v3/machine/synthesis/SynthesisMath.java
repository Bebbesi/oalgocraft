package com.latexcraft.v3.machine.synthesis;

/**
 * Shared pure-Java numeric, 32-bit {@code ContainerData} encoding, clamping, scaling, and
 * sound-cooldown utilities for all three V3 synthesis machines.
 *
 * <p>Deliberately free of Minecraft static registry initialization so JUnit 5 tests can run
 * headless with zero MC bootstrap overhead.
 */
public final class SynthesisMath {
    /** Maximum signed 16-bit value transmitted losslessly by a single MC {@code ContainerData} slot. */
    public static final int MAX_SHORT_SYNC = Short.MAX_VALUE;

    /** Minimum cooldown in milliseconds between ambient block sound plays per machine position. */
    public static final long MIN_AMBIENT_SOUND_COOLDOWN_MS = 2_400L;

    private SynthesisMath() {}

    // --- 32-bit lossless split/merge across two 16-bit ContainerData slots ---

    /** Encodes the lower 16 bits of a non-negative 32-bit integer into a signed 16-bit short value. */
    public static int packLow16(int value) {
        return (short) (Math.max(0, value) & 0xFFFF);
    }

    /** Encodes the upper 16 bits of a non-negative 32-bit integer into a signed 16-bit short value. */
    public static int packHigh16(int value) {
        return (short) ((Math.max(0, value) >>> 16) & 0xFFFF);
    }

    /** Reconstructs a non-negative 32-bit integer from its low and high 16-bit {@code ContainerData} halves. */
    public static int unpackInt32(int low16, int high16) {
        int value = ((high16 & 0xFFFF) << 16) | (low16 & 0xFFFF);
        return Math.max(0, value);
    }

    // --- Clamping & sanitization ---

    public static int clampFluid(int amountMb, int capacityMb) {
        int safeCap = Math.max(0, capacityMb);
        return Math.max(0, Math.min(amountMb, safeCap));
    }

    public static int clampEnergy(int energyFe, int capacityFe) {
        int safeCap = Math.max(0, capacityFe);
        return Math.max(0, Math.min(energyFe, safeCap));
    }

    public static int clampTicks(int ticks, int defaultTicks) {
        int safeDefault = Math.max(1, Math.min(defaultTicks, MAX_SHORT_SYNC));
        if (ticks <= 0) {
            return safeDefault;
        }
        return Math.min(ticks, MAX_SHORT_SYNC);
    }

    public static int clampProgress(int progress, int maxProgress) {
        int safeMax = Math.max(1, Math.min(maxProgress, MAX_SHORT_SYNC));
        return Math.max(0, Math.min(progress, safeMax));
    }

    public static int clampBurnTime(int burnTime) {
        return Math.max(0, Math.min(burnTime, MAX_SHORT_SYNC));
    }

    public static int clampBurnDuration(int burnDuration, int burnTime) {
        int safeBurn = clampBurnTime(burnTime);
        int clamped = Math.max(0, Math.min(burnDuration, MAX_SHORT_SYNC));
        return Math.max(clamped, safeBurn);
    }

    public static int clampPressure(int pressureKpa, int maxPressureKpa) {
        int safeMax = Math.max(1, Math.min(maxPressureKpa, MAX_SHORT_SYNC));
        return Math.max(0, Math.min(pressureKpa, safeMax));
    }

    public static float sanitizeExperience(float xp) {
        return Float.isFinite(xp) ? Math.max(0.0F, Math.min(xp, 100.0F)) : 0.0F;
    }

    public static float sanitizeChance(float chance) {
        if (!Float.isFinite(chance)) {
            return 0.0F;
        }
        return Math.max(0.0F, Math.min(1.0F, chance));
    }

    // --- Progress & GUI bar scaling ---

    public static float computeRatio(int value, int max) {
        if (value <= 0 || max <= 0) {
            return 0.0F;
        }
        return Math.min(1.0F, (float) value / (float) max);
    }

    public static int computeScaledPixels(int value, int max, int maxPixels) {
        if (value <= 0 || max <= 0 || maxPixels <= 0) {
            return 0;
        }
        if (value >= max) {
            return maxPixels;
        }
        return Math.max(1, (int) Math.ceil((double) value * maxPixels / (double) max));
    }

    /** Formats a Minecraft tick duration as {@code "X.Y"} seconds (locale-independent). */
    public static String formatTicksAsSeconds(int ticks) {
        if (ticks <= 0) {
            return "0.0";
        }
        int tenths = (ticks * 10 + 10) / 20;
        return (tenths / 10) + "." + (tenths % 10);
    }

    // --- Power & output acceptance helpers ---

    public static boolean shouldConsumeFe(int burnTimeRemaining, int storedEnergy, int fePerTick) {
        return burnTimeRemaining <= 0 && fePerTick > 0 && storedEnergy >= fePerTick;
    }

    public static boolean canAcceptOutput(
            String currentOutputId,
            int currentOutputCount,
            int maxStackSize,
            String recipeOutputId,
            int recipeOutputCount
    ) {
        if (recipeOutputId == null || recipeOutputId.isEmpty() || recipeOutputCount <= 0 || maxStackSize <= 0) {
            return false;
        }
        if (currentOutputId == null || currentOutputId.isEmpty() || currentOutputCount <= 0) {
            return recipeOutputCount <= maxStackSize;
        }
        return currentOutputId.equals(recipeOutputId)
                && (currentOutputCount + recipeOutputCount) <= maxStackSize;
    }

    /**
     * Pure-Java anti-spam gate ensuring machine ambient sounds never fire more frequently than
     * {@code cooldownMs}.
     */
    public static boolean canPlayAmbientSound(long nowMs, long lastPlayedMs, long cooldownMs) {
        long safeCooldown = Math.max(MIN_AMBIENT_SOUND_COOLDOWN_MS, cooldownMs);
        return lastPlayedMs <= 0L || nowMs < lastPlayedMs || (nowMs - lastPlayedMs) >= safeCooldown;
    }
}
