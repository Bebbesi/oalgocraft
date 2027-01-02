package com.oalgocraft.client.skills.model;

import java.util.Locale;

/**
 * Live unlock state of a single skill node, matching Puffish Skills' five-state model
 * without introducing any compile-time dependency on {@code puffish_skills}.
 */
public enum SkillNodeState {
    LOCKED("locked"),
    AVAILABLE("available"),
    AFFORDABLE("affordable"),
    UNLOCKED("unlocked"),
    EXCLUDED("locked");

    private final String frameSuffix;

    SkillNodeState(String frameSuffix) {
        this.frameSuffix = frameSuffix;
    }

    public boolean isUnlocked() {
        return this == UNLOCKED;
    }

    public boolean isAffordable() {
        return this == AFFORDABLE;
    }

    public boolean isUnlockable() {
        return this == AFFORDABLE;
    }

    public boolean isFrontier() {
        return this == AVAILABLE || this == AFFORDABLE;
    }

    public boolean isExcluded() {
        return this == EXCLUDED;
    }

    /**
     * Suffix for W10 48x48 state frame textures ({@code frame_<tier>_<suffix>.png}).
     * {@link #EXCLUDED} maps to {@code "locked"} since no dedicated excluded frame exists.
     */
    public String frameSuffix() {
        return frameSuffix;
    }

    /**
     * Translation key in {@code oalgocraft.skills_ui.state_*}.
     */
    public String translationKey() {
        return "oalgocraft.skills_ui.state_" + name().toLowerCase(Locale.ROOT);
    }

    /**
     * Safely maps a Puffish {@code Skill$State} enum name to {@link SkillNodeState}.
     * Unknown or null values fall back to {@link #LOCKED}.
     */
    public static SkillNodeState fromName(String name) {
        if (name == null || name.isBlank()) {
            return LOCKED;
        }
        return switch (name.trim().toUpperCase(Locale.ROOT)) {
            case "AVAILABLE" -> AVAILABLE;
            case "AFFORDABLE" -> AFFORDABLE;
            case "UNLOCKED" -> UNLOCKED;
            case "EXCLUDED" -> EXCLUDED;
            default -> LOCKED;
        };
    }
}
