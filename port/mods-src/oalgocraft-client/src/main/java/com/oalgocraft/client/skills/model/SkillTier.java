package com.oalgocraft.client.skills.model;

import java.util.Locale;

/**
 * Tier classification for constellation nodes, matching {@code constellation_meta.json} tiers.
 */
public enum SkillTier {
    NEXUS("nexus", 1.45f, 38, 23, 0, 0, 10, 1.2f),
    MINOR("minor", 1.0f, 26, 16, 1, 0, 5, 0.6f),
    NOTABLE("notable", 1.18f, 31, 19, 2, 6, 7, 0.85f),
    BRIDGE("bridge", 1.15f, 30, 18, 1, 10, 8, 1.0f),
    KEYSTONE("keystone", 1.35f, 35, 22, 3, 16, 11, 1.4f);

    private final String id;
    private final float defaultSize;
    private final int defaultFramePx;
    private final int defaultIconPx;
    private final int defaultCost;
    private final int defaultRequiredSpentPoints;
    private final int defaultGlowRadius;
    private final float defaultPulseSpeed;

    SkillTier(
            String id,
            float defaultSize,
            int defaultFramePx,
            int defaultIconPx,
            int defaultCost,
            int defaultRequiredSpentPoints,
            int defaultGlowRadius,
            float defaultPulseSpeed) {
        this.id = id;
        this.defaultSize = defaultSize;
        this.defaultFramePx = defaultFramePx;
        this.defaultIconPx = defaultIconPx;
        this.defaultCost = defaultCost;
        this.defaultRequiredSpentPoints = defaultRequiredSpentPoints;
        this.defaultGlowRadius = defaultGlowRadius;
        this.defaultPulseSpeed = defaultPulseSpeed;
    }

    public String id() {
        return id;
    }

    public float defaultSize() {
        return defaultSize;
    }

    public int defaultFramePx() {
        return defaultFramePx;
    }

    public int defaultIconPx() {
        return defaultIconPx;
    }

    public int defaultCost() {
        return defaultCost;
    }

    public int defaultRequiredSpentPoints() {
        return defaultRequiredSpentPoints;
    }

    public int defaultGlowRadius() {
        return defaultGlowRadius;
    }

    public float defaultPulseSpeed() {
        return defaultPulseSpeed;
    }

    public String translationKey() {
        return "oalgocraft.skills_ui.tier_" + id;
    }

    public String neutralFrameTexturePath() {
        return "oalgocraft:textures/gui/skills/frame_" + id + ".png";
    }

    public String frameTexturePath(SkillNodeState state) {
        SkillNodeState effective = state == null ? SkillNodeState.LOCKED : state;
        return "oalgocraft:textures/gui/skills/frame_" + id + "_" + effective.frameSuffix() + ".png";
    }

    public TierMeta defaultMeta() {
        return new TierMeta(
                this,
                defaultSize,
                defaultFramePx,
                defaultIconPx,
                defaultCost,
                defaultRequiredSpentPoints,
                neutralFrameTexturePath(),
                defaultGlowRadius,
                defaultPulseSpeed);
    }

    public static SkillTier fromId(String raw) {
        if (raw == null || raw.isBlank()) {
            return MINOR;
        }
        return switch (raw.trim().toLowerCase(Locale.ROOT)) {
            case "nexus" -> NEXUS;
            case "notable" -> NOTABLE;
            case "bridge" -> BRIDGE;
            case "keystone" -> KEYSTONE;
            default -> MINOR;
        };
    }
}
