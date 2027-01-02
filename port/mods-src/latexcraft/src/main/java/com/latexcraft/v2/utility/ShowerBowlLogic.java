package com.latexcraft.v2.utility;

import com.latexcraft.v2.LatexV2Contracts;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

/**
 * Pure-Java testable math and state-transition logic for {@code latex_shower} and {@code pet_bowl}.
 *
 * <p>Free of Minecraft registry or level dependencies so JUnit 5 tests can exercise tank search
 * ordering, shower heal/rubberscreen pacing, nozzle rotation, and pet bowl fill/sip transitions
 * directly.
 */
public final class ShowerBowlLogic {

    // -------------------------------------------------------------------------
    // Latex Shower Constants
    // -------------------------------------------------------------------------

    /** Maximum orthogonal/vertical search distance (in blocks) for a feeding tank or v1 vat. */
    public static final int TANK_SEARCH_RANGE = 4;

    /** Millibuckets drained from a connected tank/vat per active server tick. */
    public static final int SHOWER_DRAIN_MB_PER_TICK = 4;

    /** Ticks between gentle healing pulses ({@code goo_heal_pulse}) under active spray (~2s). */
    public static final int SHOWER_HEAL_INTERVAL_TICKS = LatexV2Contracts.GOO_COATED_HEAL_INTERVAL_TICKS;

    /** HP restored per gentle shower heal pulse. */
    public static final float SHOWER_HEAL_AMOUNT = LatexV2Contracts.GOO_COATED_HEAL_AMOUNT;

    /** Ticks between {@code shower_spray} ambient SFX loops while running (matches 2.65s clip without stacking). */
    public static final int SHOWER_SOUND_INTERVAL_TICKS = 52;

    /** Ticks between status effect refreshes for entities standing under the shower curtain. */
    public static final int SHOWER_EFFECT_REFRESH_TICKS = 10;

    /** Duration (ticks) of {@code goo_coated_black} / {@code goo_coated_white} applied by shower. */
    public static final int SHOWER_COATING_DURATION_TICKS = LatexV2Contracts.SHOWER_COATING_DURATION_TICKS;

    /** Duration (ticks) of {@code rubberscreen} boost applied by shower. */
    public static final int SHOWER_RUBBERSCREEN_DURATION_TICKS = LatexV2Contracts.RUBBERSCREEN_DURATION_TICKS;

    /** Vertical depth (in blocks below the shower block) affected by the active droplet curtain. */
    public static final int SHOWER_SPRAY_DEPTH_BLOCKS = 3;

    /** Nozzle plate center X in model pixels (0..16, default {@code facing=north}). */
    public static final double NOZZLE_PX_X = 8.0;

    /** Nozzle plate center Y in model pixels (0..16, default {@code facing=north}). */
    public static final double NOZZLE_PX_Y = 10.15;

    /** Nozzle plate center Z in model pixels (0..16, default {@code facing=north}). */
    public static final double NOZZLE_PX_Z = 5.5;

    /** Nozzle spray ring radius in model pixels (0..16) and block-space units. */
    public static final double NOZZLE_SPRAY_RADIUS_PX = 2.3;
    public static final double NOZZLE_SPRAY_RADIUS_BLOCKS = NOZZLE_SPRAY_RADIUS_PX / 16.0;

    /** Nozzle stream attachment Y in model pixels (tucked 0.04px inside {@code nozzle_spray_face} bottom 9.98). */
    public static final double NOZZLE_STREAM_TOP_PX_Y = 10.02;

    /** Maximum downward block scan depth from the showerhead to resolve the floor/drain/bowl/tank top Y. */
    public static final int SHOWER_MAX_STREAM_SCAN_BLOCKS = 6;

    /** Fallback vertical drop (blocks below nozzle) when spraying over open void. */
    public static final double SHOWER_FALLBACK_STREAM_DROP = 3.5;

    /** Minimum vertical stream length (blocks) to prevent inverted/degenerate geometry. */
    public static final double SHOWER_MIN_STREAM_DROP = 0.20;

    /** Vertical lift above resolved floor Y for the animated glossy puddle/splash disc. */
    public static final float SHOWER_PUDDLE_Y_OFFSET = 0.015f;

    /** Glossy shower droplet RGB colors (zero vanilla blue water!). */
    public static final int DROPLET_BLACK_RGB = 0x141418;
    public static final int DROPLET_WHITE_RGB = 0xEAEAEF;
    public static final int DROPLET_GOO_PRIMARY_RGB = 0xC83CFF;
    public static final int DROPLET_GOO_ACCENT_RGB = 0x3CE8FF;

    // -------------------------------------------------------------------------
    // Pet Bowl Constants
    // -------------------------------------------------------------------------

    /** Number of sips/laps contained in a freshly filled bowl. */
    public static final int PET_BOWL_MAX_USES = LatexV2Contracts.PET_BOWL_MAX_FILL_LEVEL;

    /** Default hunger restored when eating kibble from the bowl. */
    public static final int PET_BOWL_KIBBLE_FOOD = LatexV2Contracts.PET_BOWL_FOOD_RESTORE;

    /** Default saturation modifier when eating kibble from the bowl. */
    public static final float PET_BOWL_KIBBLE_SATURATION = LatexV2Contracts.PET_BOWL_SATURATION;

    /** Default HP healed on tamed pets lapping from the bowl. */
    public static final float PET_BOWL_PET_HEAL = LatexV2Contracts.PET_BOWL_HEAL_AMOUNT;

    /** Brief playful coating duration (ticks) when lapping black or white latex from a pet bowl. */
    public static final int PET_BOWL_LATEX_COATING_TICKS = 100;

    // -------------------------------------------------------------------------
    // Value Types
    // -------------------------------------------------------------------------

    /** Integer 3D block offset relative to the shower position. */
    public record IntOffset(int dx, int dy, int dz) {
        public int manhattanDistance() {
            return Math.abs(dx) + Math.abs(dy) + Math.abs(dz);
        }
    }

    /** Blockstate liquid enum mirror for {@code latex_shower} ({@code empty/black/white/goo}). */
    public enum ShowerLiquidType {
        EMPTY("empty", 0x00000000),
        BLACK("black", LatexV2Contracts.COLOR_BLACK_LATEX_RGB),
        WHITE("white", LatexV2Contracts.COLOR_WHITE_LATEX_RGB),
        GOO("goo", LatexV2Contracts.COLOR_LIQUID_GOO_RGB);

        private final String serializedName;
        private final int rgbColor;

        ShowerLiquidType(String serializedName, int rgbColor) {
            this.serializedName = serializedName;
            this.rgbColor = rgbColor;
        }

        public String serializedName() {
            return serializedName;
        }

        public int rgbColor() {
            return rgbColor;
        }

        public boolean hasLiquid() {
            return this != EMPTY;
        }

        public static ShowerLiquidType fromTankLiquid(LatexV2Contracts.TankLiquidType tankLiquid) {
            if (tankLiquid == null) {
                return EMPTY;
            }
            return switch (tankLiquid) {
                case EMPTY -> EMPTY;
                case BLACK_LATEX -> BLACK;
                case WHITE_LATEX -> WHITE;
                case GOO -> GOO;
            };
        }

        public static ShowerLiquidType fromName(String name) {
            if (name == null) {
                return EMPTY;
            }
            String norm = name.toLowerCase(Locale.ROOT);
            for (ShowerLiquidType t : values()) {
                if (t.serializedName.equals(norm) || t.name().equalsIgnoreCase(norm)) {
                    return t;
                }
            }
            return EMPTY;
        }
    }

    /** Blockstate fill enum mirror for {@code pet_bowl}. */
    public enum BowlFillType {
        EMPTY("empty", 0, 0.0f, 0.0f, false),
        WATER("water", 2, 0.25f, PET_BOWL_PET_HEAL, false),
        MILK("milk", 2, 0.35f, PET_BOWL_PET_HEAL + 1.0f, false),
        BLACK_LATEX("black_latex", 3, 0.4f, PET_BOWL_PET_HEAL, true),
        WHITE_LATEX("white_latex", 3, 0.4f, PET_BOWL_PET_HEAL, true),
        KIBBLE("kibble", PET_BOWL_KIBBLE_FOOD, PET_BOWL_KIBBLE_SATURATION, PET_BOWL_PET_HEAL * 2.0f, false);

        private final String serializedName;
        private final int foodRestore;
        private final float saturation;
        private final float petHeal;
        private final boolean latex;

        BowlFillType(String serializedName, int foodRestore, float saturation, float petHeal, boolean latex) {
            this.serializedName = serializedName;
            this.foodRestore = foodRestore;
            this.saturation = saturation;
            this.petHeal = petHeal;
            this.latex = latex;
        }

        public String serializedName() {
            return serializedName;
        }

        public int foodRestore() {
            return foodRestore;
        }

        public float saturation() {
            return saturation;
        }

        public float petHeal() {
            return petHeal;
        }

        public boolean isLatex() {
            return latex;
        }

        public boolean isFilled() {
            return this != EMPTY;
        }

        public static BowlFillType fromName(String name) {
            if (name == null) {
                return EMPTY;
            }
            String norm = name.toLowerCase(Locale.ROOT);
            for (BowlFillType t : values()) {
                if (t.serializedName.equals(norm) || t.name().equalsIgnoreCase(norm)) {
                    return t;
                }
            }
            return EMPTY;
        }
    }

    /** Result of a bowl fill or sip/lap transition. */
    public record BowlTransition(BowlFillType fill, int usesRemaining, boolean changed) {}

    private static final List<IntOffset> DEFAULT_TANK_SEARCH_OFFSETS =
            Collections.unmodifiableList(buildTankSearchOffsets(TANK_SEARCH_RANGE));

    private ShowerBowlLogic() {}

    // -------------------------------------------------------------------------
    // Tank Search Offsets
    // -------------------------------------------------------------------------

    /**
     * Returns the canonical nearest-first orthogonal/vertical search offsets up to
     * {@link #TANK_SEARCH_RANGE} (4 blocks).
     */
    public static List<IntOffset> defaultTankSearchOffsets() {
        return DEFAULT_TANK_SEARCH_OFFSETS;
    }

    /**
     * Computes deterministic orthogonal and vertical offsets for distances {@code 1..maxRange},
     * prioritizing directly above/below and cardinal neighbors before farther pipe-range positions.
     */
    public static List<IntOffset> buildTankSearchOffsets(int maxRange) {
        if (maxRange <= 0) {
            return List.of();
        }
        List<IntOffset> offsets = new ArrayList<>(maxRange * 6);
        for (int dist = 1; dist <= maxRange; dist++) {
            offsets.add(new IntOffset(0, dist, 0));
            offsets.add(new IntOffset(0, -dist, 0));
            offsets.add(new IntOffset(0, 0, -dist));
            offsets.add(new IntOffset(0, 0, dist));
            offsets.add(new IntOffset(dist, 0, 0));
            offsets.add(new IntOffset(-dist, 0, 0));
        }
        return offsets;
    }

    // -------------------------------------------------------------------------
    // Shower Activation, Pacing & Nozzle Math
    // -------------------------------------------------------------------------

    /** Shower is enabled when toggled ON by right-click OR powered by redstone. */
    public static boolean isShowerEnabled(boolean toggledOn, boolean redstonePowered) {
        return toggledOn || redstonePowered;
    }

    /** Shower actively sprays only when enabled and supplied with non-empty liquid. */
    public static boolean isActivelySpraying(boolean enabled, ShowerLiquidType liquid) {
        return enabled && liquid != null && liquid.hasLiquid();
    }

    /** Returns {@code true} on ticks where entities under the shower receive a gentle heal pulse. */
    public static boolean shouldPulseHeal(long activeTickCount) {
        return activeTickCount > 0 && (activeTickCount % SHOWER_HEAL_INTERVAL_TICKS) == 0;
    }

    /** Returns {@code true} on ticks where the periodic {@code shower_spray} SFX should trigger. */
    public static boolean shouldPlaySpraySound(long activeTickCount) {
        return activeTickCount >= 0 && (activeTickCount % SHOWER_SOUND_INTERVAL_TICKS) == 0;
    }

    /** Returns {@code true} on ticks where coating + rubberscreen effects should be refreshed. */
    public static boolean shouldRefreshEffects(long activeTickCount) {
        return activeTickCount >= 0 && (activeTickCount % SHOWER_EFFECT_REFRESH_TICKS) == 0;
    }

    /** Maps a shower liquid to whether it applies {@code goo_coated_white} vs {@code goo_coated_black}. */
    public static boolean usesWhiteCoating(ShowerLiquidType liquid) {
        return liquid == ShowerLiquidType.WHITE;
    }

    /**
     * Rotates a block-model pixel coordinate {@code (px, py, pz)} authored for {@code facing=north}
     * into block-local {@code [0..1]} world offsets for {@code north/south/east/west}.
     */
    public static double[] rotateNozzlePxToBlockLocal(double px, double py, double pz, String facing) {
        double nx = px / 16.0;
        double ny = py / 16.0;
        double nz = pz / 16.0;
        String dir = facing == null ? "north" : facing.toLowerCase(Locale.ROOT);
        return switch (dir) {
            case "south" -> new double[]{1.0 - nx, ny, 1.0 - nz};
            case "east" -> new double[]{1.0 - nz, ny, nx};
            case "west" -> new double[]{nz, ny, 1.0 - nx};
            default -> new double[]{nx, ny, nz};
        };
    }

    /**
     * Clamps a resolved floor surface Y below {@code nozzleWorldY} so the falling shower jet always
     * spans a valid positive drop in {@code [SHOWER_MIN_STREAM_DROP, SHOWER_MAX_STREAM_SCAN_BLOCKS + 1.0]}.
     */
    public static double clampShowerFloorY(double nozzleWorldY, double candidateFloorY) {
        if (!Double.isFinite(nozzleWorldY)) {
            return 0.0;
        }
        double fallback = nozzleWorldY - SHOWER_FALLBACK_STREAM_DROP;
        if (!Double.isFinite(candidateFloorY)) {
            return fallback;
        }
        double maxFloor = nozzleWorldY - SHOWER_MIN_STREAM_DROP;
        double minFloor = nozzleWorldY - (SHOWER_MAX_STREAM_SCAN_BLOCKS + 1.0);
        if (candidateFloorY > maxFloor) {
            return maxFloor;
        }
        if (candidateFloorY < minFloor) {
            return minFloor;
        }
        return candidateFloorY;
    }

    /** Returns the primary glossy droplet RGB color for a shower liquid (never blue water). */
    public static int dropletColorRgb(ShowerLiquidType liquid, boolean accentVariant) {
        if (liquid == null) {
            return DROPLET_BLACK_RGB;
        }
        return switch (liquid) {
            case WHITE -> DROPLET_WHITE_RGB;
            case GOO -> accentVariant ? DROPLET_GOO_ACCENT_RGB : DROPLET_GOO_PRIMARY_RGB;
            default -> DROPLET_BLACK_RGB;
        };
    }

    /** Returns the canonical entity liquid texture path shared with {@code LatexTankBlockEntityRenderer}. */
    public static String showerLiquidTexturePath(ShowerLiquidType liquid) {
        if (liquid == ShowerLiquidType.WHITE) {
            return "textures/entity/tank_liquid_white.png";
        }
        if (liquid == ShowerLiquidType.GOO) {
            return "textures/entity/tank_liquid_goo.png";
        }
        return "textures/entity/tank_liquid_black.png";
    }

    // -------------------------------------------------------------------------
    // Pet Bowl Transitions
    // -------------------------------------------------------------------------

    /** Returns {@code true} if the bowl can accept {@code incoming} fill. */
    public static boolean canFillBowl(BowlFillType current, int currentUses, BowlFillType incoming) {
        if (incoming == null || !incoming.isFilled()) {
            return false;
        }
        if (current == null || !current.isFilled() || currentUses <= 0) {
            return true;
        }
        return current == incoming && currentUses < PET_BOWL_MAX_USES;
    }

    /** Attempts to fill/top-up the bowl with {@code incoming}, returning the next bowl state. */
    public static BowlTransition tryFillBowl(BowlFillType current, int currentUses, BowlFillType incoming) {
        BowlFillType safeCurrent = current == null ? BowlFillType.EMPTY : current;
        int safeUses = clampBowlUses(safeCurrent, currentUses);
        if (!canFillBowl(safeCurrent, safeUses, incoming)) {
            return new BowlTransition(safeCurrent, safeUses, false);
        }
        return new BowlTransition(incoming, PET_BOWL_MAX_USES, true);
    }

    /** Attempts one sip/lap from the bowl, emptying it when the last charge is consumed. */
    public static BowlTransition trySipBowl(BowlFillType current, int currentUses) {
        BowlFillType safeCurrent = current == null ? BowlFillType.EMPTY : current;
        int safeUses = clampBowlUses(safeCurrent, currentUses);
        if (!safeCurrent.isFilled() || safeUses <= 0) {
            return new BowlTransition(BowlFillType.EMPTY, 0, false);
        }
        int nextUses = safeUses - 1;
        if (nextUses <= 0) {
            return new BowlTransition(BowlFillType.EMPTY, 0, true);
        }
        return new BowlTransition(safeCurrent, nextUses, true);
    }

    /** Clamps stored bowl uses cleanly into {@code [0..PET_BOWL_MAX_USES]}. */
    public static int clampBowlUses(BowlFillType fill, int uses) {
        if (fill == null || !fill.isFilled() || uses <= 0) {
            return 0;
        }
        return Math.min(PET_BOWL_MAX_USES, uses);
    }
}
