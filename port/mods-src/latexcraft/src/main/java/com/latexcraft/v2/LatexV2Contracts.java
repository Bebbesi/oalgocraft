package com.latexcraft.v2;

import java.util.Locale;

/**
 * Pure-Java shared gameplay constants, enums, and helpers for LatexCraft v2.0.
 *
 * <p>Free of Minecraft registry static initialization so unit tests and cross-module contracts
 * can depend on it safely.
 */
public final class LatexV2Contracts {

    // -------------------------------------------------------------------------
    // Cylindrical Glass Latex Tank Capacities (mB)
    // -------------------------------------------------------------------------
    public static final int TANK_CAPACITY_SMALL_MB = 4_000;
    public static final int TANK_CAPACITY_MEDIUM_MB = 16_000;
    public static final int TANK_CAPACITY_LARGE_MB = 64_000;
    public static final int TANK_CAPACITY_GIANT_MB = 256_000;
    public static final int BUCKET_VOLUME_MB = 1_000;

    // -------------------------------------------------------------------------
    // Latex Tree Tap Multiplier
    // -------------------------------------------------------------------------
    /** Tapping {@code latex_tree_log} yields 30x liquid latex compared to standard logs. */
    public static final int LATEX_TREE_TAP_MULTIPLIER = 30;
    public static final int LATEX_TREE_FRUIT_LATEX_MB = 500;

    // -------------------------------------------------------------------------
    // Liquid ARGB & RGB Colors
    // -------------------------------------------------------------------------
    public static final int COLOR_BLACK_LATEX_ARGB = 0xFF14161A;
    public static final int COLOR_WHITE_LATEX_ARGB = 0xFFF2F4F8;
    public static final int COLOR_LIQUID_GOO_ARGB = 0xE69820D8;

    public static final int COLOR_BLACK_LATEX_RGB = COLOR_BLACK_LATEX_ARGB & 0x00FFFFFF;
    public static final int COLOR_WHITE_LATEX_RGB = COLOR_WHITE_LATEX_ARGB & 0x00FFFFFF;
    public static final int COLOR_LIQUID_GOO_RGB = COLOR_LIQUID_GOO_ARGB & 0x00FFFFFF;

    // -------------------------------------------------------------------------
    // Coating, Rubberscreen, Restraint & Apparatus Durations / Heals (ticks)
    // -------------------------------------------------------------------------
    public static final int TICKS_PER_SECOND = 20;

    public static final int GOO_COATED_DURATION_TICKS = 45 * TICKS_PER_SECOND;
    public static final int GOO_COATED_HEAL_INTERVAL_TICKS = 40;
    public static final float GOO_COATED_HEAL_AMOUNT = 1.0f;

    public static final int RUBBERSCREEN_DURATION_TICKS = 20 * TICKS_PER_SECOND;
    public static final float RUBBERSCREEN_MAX_OVERLAY_ALPHA = 0.65f;

    public static final int RUBBER_BOUND_DURATION_TICKS = 15 * TICKS_PER_SECOND;
    public static final int RUBBER_CAGED_DURATION_TICKS = 12 * TICKS_PER_SECOND;

    public static final int VACBED_HEAL_INTERVAL_TICKS = 30;
    public static final float VACBED_HEAL_AMOUNT = 1.0f;

    public static final int SHOWER_COATING_DURATION_TICKS = 30 * TICKS_PER_SECOND;
    public static final int SHOWER_FLUID_COST_PER_CYCLE_MB = 250;

    public static final int PET_BOWL_FOOD_RESTORE = 6;
    public static final float PET_BOWL_SATURATION = 0.6f;
    public static final float PET_BOWL_HEAL_AMOUNT = 2.0f;
    public static final int PET_BOWL_MAX_FILL_LEVEL = 4;

    // -------------------------------------------------------------------------
    // Rubber Rope Launcher & Chain Bolas Constants
    // -------------------------------------------------------------------------
    public static final int ROPE_STAKE_MIN_COUNT = 4;
    public static final int ROPE_STAKE_MAX_COUNT = 6;
    public static final double ROPE_STAKE_RING_RADIUS = 2.5;
    public static final float ROPE_ESCAPE_STRUGGLE_PROGRESS = 0.25f;

    // -------------------------------------------------------------------------
    // Shared Enums
    // -------------------------------------------------------------------------

    /** Pose options for the St. Andrew's Cross apparatus. */
    public enum CrossPose {
        X_SPREAD("x_spread", 0.0f, 38.0f),
        ARMS_RAISED("arms_raised", 0.0f, 155.0f),
        KNEELING("kneeling", -0.35f, 22.0f),
        SUSPENDED("suspended", 0.25f, 130.0f);

        private final String serializedName;
        private final float yOffset;
        private final float armSpreadDegrees;

        CrossPose(String serializedName, float yOffset, float armSpreadDegrees) {
            this.serializedName = serializedName;
            this.yOffset = yOffset;
            this.armSpreadDegrees = armSpreadDegrees;
        }

        public String serializedName() {
            return serializedName;
        }

        public float yOffset() {
            return yOffset;
        }

        public float armSpreadDegrees() {
            return armSpreadDegrees;
        }

        public CrossPose next() {
            CrossPose[] all = values();
            return all[(ordinal() + 1) % all.length];
        }

        public static CrossPose fromName(String name) {
            if (name == null) {
                return X_SPREAD;
            }
            String norm = name.toLowerCase(Locale.ROOT);
            for (CrossPose p : values()) {
                if (p.serializedName.equals(norm) || p.name().equalsIgnoreCase(norm)) {
                    return p;
                }
            }
            return X_SPREAD;
        }
    }

    /** Liquid contents supported by v2 cylindrical latex tanks, pet bowls, and showers. */
    public enum TankLiquidType {
        EMPTY("empty", 0x00000000, ""),
        BLACK_LATEX("black_latex", COLOR_BLACK_LATEX_ARGB, ModIdsV2.BLACK_LIQUID_LATEX),
        WHITE_LATEX("white_latex", COLOR_WHITE_LATEX_ARGB, ModIdsV2.WHITE_LIQUID_LATEX),
        GOO("goo", COLOR_LIQUID_GOO_ARGB, ModIdsV2.LIQUID_GOO);

        private final String serializedName;
        private final int argbColor;
        private final String fluidId;

        TankLiquidType(String serializedName, int argbColor, String fluidId) {
            this.serializedName = serializedName;
            this.argbColor = argbColor;
            this.fluidId = fluidId;
        }

        public String serializedName() {
            return serializedName;
        }

        public int argbColor() {
            return argbColor;
        }

        public int rgbColor() {
            return argbColor & 0x00FFFFFF;
        }

        public String fluidId() {
            return fluidId;
        }

        public boolean isFilled() {
            return this != EMPTY;
        }

        public static TankLiquidType fromName(String name) {
            if (name == null) {
                return EMPTY;
            }
            String norm = name.toLowerCase(Locale.ROOT);
            for (TankLiquidType t : values()) {
                if (t.serializedName.equals(norm) || t.name().equalsIgnoreCase(norm) || t.fluidId.equals(norm)) {
                    return t;
                }
            }
            return EMPTY;
        }
    }

    /** Tank size tiers (Small / Medium / Large / Giant). */
    public enum TankSize {
        SMALL(ModIdsV2.LATEX_TANK_SMALL, TANK_CAPACITY_SMALL_MB, 1, 2),
        MEDIUM(ModIdsV2.LATEX_TANK_MEDIUM, TANK_CAPACITY_MEDIUM_MB, 2, 3),
        LARGE(ModIdsV2.LATEX_TANK_LARGE, TANK_CAPACITY_LARGE_MB, 3, 4),
        GIANT(ModIdsV2.LATEX_TANK_GIANT, TANK_CAPACITY_GIANT_MB, 5, 6);

        private final String blockId;
        private final int capacityMb;
        private final int widthBlocks;
        private final int heightBlocks;

        TankSize(String blockId, int capacityMb, int widthBlocks, int heightBlocks) {
            this.blockId = blockId;
            this.capacityMb = capacityMb;
            this.widthBlocks = widthBlocks;
            this.heightBlocks = heightBlocks;
        }

        public String blockId() {
            return blockId;
        }

        public int capacityMb() {
            return capacityMb;
        }

        public int widthBlocks() {
            return widthBlocks;
        }

        public int heightBlocks() {
            return heightBlocks;
        }
    }

    /** Combat phases for the Latex Leviathan boss. */
    public enum BossPhase {
        PHASE_1_AWAKENED(1, 1.0f, 0.66f, 1.0f),
        PHASE_2_SURGE(2, 0.66f, 0.33f, 1.25f),
        PHASE_3_ABYSSAL_APEX(3, 0.33f, 0.0f, 1.55f);

        private final int index;
        private final float upperThreshold;
        private final float lowerThreshold;
        private final float attackSpeedMultiplier;

        BossPhase(int index, float upperThreshold, float lowerThreshold, float attackSpeedMultiplier) {
            this.index = index;
            this.upperThreshold = upperThreshold;
            this.lowerThreshold = lowerThreshold;
            this.attackSpeedMultiplier = attackSpeedMultiplier;
        }

        public int index() {
            return index;
        }

        public float upperThreshold() {
            return upperThreshold;
        }

        public float lowerThreshold() {
            return lowerThreshold;
        }

        public float attackSpeedMultiplier() {
            return attackSpeedMultiplier;
        }

        public static BossPhase fromHealthFraction(float fraction) {
            if (fraction <= PHASE_2_SURGE.lowerThreshold) {
                return PHASE_3_ABYSSAL_APEX;
            }
            if (fraction <= PHASE_1_AWAKENED.lowerThreshold) {
                return PHASE_2_SURGE;
            }
            return PHASE_1_AWAKENED;
        }
    }

    private LatexV2Contracts() {}

    /** Clamps rope stake count into the canonical [4..6] range. */
    public static int clampRopeStakeCount(int count) {
        return Math.max(ROPE_STAKE_MIN_COUNT, Math.min(ROPE_STAKE_MAX_COUNT, count));
    }

    /** Computes normalized tank fill fraction in [0.0, 1.0]. */
    public static float tankFillFraction(int storedMb, int capacityMb) {
        if (capacityMb <= 0 || storedMb <= 0) {
            return 0.0f;
        }
        return Math.min(1.0f, (float) storedMb / (float) capacityMb);
    }

    /** Computes discrete 0..4 visual fill stage for blockstates/models. */
    public static int tankFillStage4(int storedMb, int capacityMb) {
        float frac = tankFillFraction(storedMb, capacityMb);
        if (frac <= 0.0f) {
            return 0;
        }
        return Math.max(1, Math.min(4, (int) Math.ceil(frac * 4.0f)));
    }
}
