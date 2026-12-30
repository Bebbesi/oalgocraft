package com.latexcraft.v2.nature;

import net.minecraft.util.StringRepresentable;

/**
 * Vertical connectivity segment state for stacked upward plants, reeds, kelp, sea fans, vines,
 * and hanging curtains.
 *
 * <p>Default value MUST remain {@link #SINGLE} so bare-ID blockstate references, existing saved
 * worlds, and legacy {@code .nbt} structures load cleanly without missing variants.
 */
public enum VerticalPart implements StringRepresentable {
    SINGLE("single"),
    BOTTOM("bottom"),
    MIDDLE("middle"),
    TOP("top");

    private final String serializedName;

    VerticalPart(String serializedName) {
        this.serializedName = serializedName;
    }

    @Override
    public String getSerializedName() {
        return this.serializedName;
    }

    /** Computes the vertical segment part from matching neighbors directly below and above. */
    public static VerticalPart fromNeighbors(boolean hasSameBelow, boolean hasSameAbove) {
        if (hasSameBelow && hasSameAbove) {
            return MIDDLE;
        }
        if (hasSameBelow) {
            return TOP;
        }
        if (hasSameAbove) {
            return BOTTOM;
        }
        return SINGLE;
    }
}
