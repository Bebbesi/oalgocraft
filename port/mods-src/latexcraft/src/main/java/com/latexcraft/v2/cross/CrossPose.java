package com.latexcraft.v2.cross;

import com.latexcraft.v2.LatexV2Contracts;
import java.util.Locale;
import net.minecraft.util.StringRepresentable;

/**
 * The 4 preset restraint poses supported by {@link StAndrewsCrossBlock}.
 *
 * <p>Implements {@link StringRepresentable} for blockstate serialization ({@code pose=x_spread},
 * {@code high_suspend}, {@code kneel_restraint}, {@code side_lean}) while remaining free of
 * Minecraft registry static initialization for pure-Java unit tests.
 */
public enum CrossPose implements StringRepresentable {
    X_SPREAD("x_spread", "X-Spread"),
    HIGH_SUSPEND("high_suspend", "High Suspend"),
    KNEEL_RESTRAINT("kneel_restraint", "Kneel Restraint"),
    SIDE_LEAN("side_lean", "Side Lean");

    private final String serializedName;
    private final String fallbackLabel;

    CrossPose(String serializedName, String fallbackLabel) {
        this.serializedName = serializedName;
        this.fallbackLabel = fallbackLabel;
    }

    @Override
    public String getSerializedName() {
        return serializedName;
    }

    /** Translation key for action-bar pose feedback (synced in {@code en_us.json}/{@code it_it.json}). */
    public String translationKey() {
        return "block.latexcraft.st_andrews_cross.pose." + serializedName;
    }

    /** English fallback label for logs/tests. */
    public String fallbackLabel() {
        return fallbackLabel;
    }

    /** Cycles deterministically through all 4 preset poses in order. */
    public CrossPose next() {
        CrossPose[] all = values();
        return all[(ordinal() + 1) % all.length];
    }

    /** Parses a pose by serialized name or enum name, defaulting to {@link #X_SPREAD}. */
    public static CrossPose byName(String name) {
        if (name == null || name.isBlank()) {
            return X_SPREAD;
        }
        String norm = name.trim().toLowerCase(Locale.ROOT);
        for (CrossPose pose : values()) {
            if (pose.serializedName.equals(norm) || pose.name().equalsIgnoreCase(norm)) {
                return pose;
            }
        }
        return X_SPREAD;
    }

    /** Safely maps an ordinal back to a {@link CrossPose}, clamping invalid indices to {@link #X_SPREAD}. */
    public static CrossPose byOrdinal(int ordinal) {
        CrossPose[] all = values();
        if (ordinal < 0 || ordinal >= all.length) {
            return X_SPREAD;
        }
        return all[ordinal];
    }

    /** Maps to the corresponding shared {@link LatexV2Contracts.CrossPose} enum constant. */
    public LatexV2Contracts.CrossPose toContractPose() {
        return switch (this) {
            case X_SPREAD -> LatexV2Contracts.CrossPose.X_SPREAD;
            case HIGH_SUSPEND -> LatexV2Contracts.CrossPose.SUSPENDED;
            case KNEEL_RESTRAINT -> LatexV2Contracts.CrossPose.KNEELING;
            case SIDE_LEAN -> LatexV2Contracts.CrossPose.ARMS_RAISED;
        };
    }

    /** Maps from a shared {@link LatexV2Contracts.CrossPose} enum constant. */
    public static CrossPose fromContractPose(LatexV2Contracts.CrossPose contractPose) {
        if (contractPose == null) {
            return X_SPREAD;
        }
        return switch (contractPose) {
            case X_SPREAD -> X_SPREAD;
            case SUSPENDED -> HIGH_SUSPEND;
            case KNEELING -> KNEEL_RESTRAINT;
            case ARMS_RAISED -> SIDE_LEAN;
        };
    }
}
