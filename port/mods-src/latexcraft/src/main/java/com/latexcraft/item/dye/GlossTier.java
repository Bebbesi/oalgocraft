package com.latexcraft.item.dye;

/**
 * The four discrete specular finish tiers supported by {@link LatexPolishRecipe} and
 * {@link LatexTooltipHelper}.
 *
 * <p>Pure Java (zero Minecraft runtime dependencies) so unit tests can exercise tier transitions
 * and threshold boundaries without game bootstrap.
 */
public enum GlossTier {
    MATTE(0, 0.25f, "matte", "Matte", 0x9E9E9E),
    GLOSSY(1, 0.60f, "glossy", "Glossy", 0xD0D8E0),
    HIGH_GLOSS(2, 0.85f, "high_gloss", "High-Gloss", 0x7CE8FF),
    MIRROR_WET(3, 1.00f, "mirror_wet", "Mirror Wet", 0xFFFFFF);

    private static final GlossTier[] VALUES = values();

    /** Midpoint boundaries separating the four gloss tiers cleanly (default 0.92f maps to HIGH_GLOSS). */
    public static final float MATTE_UPPER_BOUND = 0.425f;
    public static final float GLOSSY_UPPER_BOUND = 0.725f;
    public static final float HIGH_GLOSS_UPPER_BOUND = 0.925f;

    private final int index;
    private final float glossValue;
    private final String id;
    private final String translationKey;
    private final String fallbackLabel;
    private final int accentRgb;

    GlossTier(int index, float glossValue, String id, String fallbackLabel, int accentRgb) {
        this.index = index;
        this.glossValue = glossValue;
        this.id = id;
        this.translationKey = "tooltip.latexcraft.gloss_tier." + id;
        this.fallbackLabel = fallbackLabel;
        this.accentRgb = accentRgb & 0x00FFFFFF;
    }

    /** Zero-based tier index in {@code 0..3}. */
    public int index() {
        return index;
    }

    /** Canonical {@code LATEX_GLOSS} float value stored on the item stack. */
    public float glossValue() {
        return glossValue;
    }

    /** Stable lowercase identifier ({@code matte}, {@code glossy}, {@code high_gloss}, {@code mirror_wet}). */
    public String id() {
        return id;
    }

    /** Localization key for the tier display label. */
    public String translationKey() {
        return translationKey;
    }

    /** English fallback display label when language files are absent. */
    public String fallbackLabel() {
        return fallbackLabel;
    }

    /** RGB accent color (24-bit) used when rendering the tier name in tooltips. */
    public int accentRgb() {
        return accentRgb;
    }

    /** Rounded gloss percentage in {@code 0..100}. */
    public int percent() {
        return Math.round(glossValue * 100.0f);
    }

    /** Returns the next tier in the 4-tier polish cycle, wrapping {@link #MIRROR_WET} to {@link #MATTE}. */
    public GlossTier next() {
        return advance(1);
    }

    /** Advances {@code steps} tiers forward (or backward if negative) modulo 4. */
    public GlossTier advance(int steps) {
        return VALUES[Math.floorMod(this.index + steps, VALUES.length)];
    }

    /** Resolves a tier by index modulo 4. */
    public static GlossTier byIndex(int index) {
        return VALUES[Math.floorMod(index, VALUES.length)];
    }

    /**
     * Maps any float gloss intensity into its nearest canonical {@link GlossTier}.
     *
     * <p>Non-finite inputs fall back to {@link #HIGH_GLOSS} (matching the default {@code 0.92f}
     * finish so the first polish action boosts straight to {@link #MIRROR_WET}).
     */
    public static GlossTier fromGloss(float gloss) {
        if (!Float.isFinite(gloss)) {
            return HIGH_GLOSS;
        }
        float clamped = Math.max(0.0f, Math.min(1.0f, gloss));
        if (clamped < MATTE_UPPER_BOUND) {
            return MATTE;
        }
        if (clamped < GLOSSY_UPPER_BOUND) {
            return GLOSSY;
        }
        if (clamped < HIGH_GLOSS_UPPER_BOUND) {
            return HIGH_GLOSS;
        }
        return MIRROR_WET;
    }
}
