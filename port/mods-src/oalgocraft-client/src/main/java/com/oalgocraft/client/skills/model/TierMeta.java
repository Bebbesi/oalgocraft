package com.oalgocraft.client.skills.model;

/**
 * Immutable visual and economy styling parameters for a {@link SkillTier}.
 */
public record TierMeta(
        SkillTier tier,
        float size,
        int framePx,
        int iconPx,
        int cost,
        int requiredSpentPoints,
        String frameTint,
        int glowRadius,
        float pulseSpeed) {

    public TierMeta {
        tier = tier == null ? SkillTier.MINOR : tier;
        size = (!Float.isFinite(size) || size <= 0.0f) ? tier.defaultSize() : size;
        framePx = framePx > 0 ? framePx : tier.defaultFramePx();
        iconPx = iconPx > 0 ? iconPx : tier.defaultIconPx();
        cost = Math.max(0, cost);
        requiredSpentPoints = Math.max(0, requiredSpentPoints);
        frameTint = (frameTint == null || frameTint.isBlank()) ? tier.neutralFrameTexturePath() : frameTint;
        glowRadius = Math.max(0, glowRadius);
        pulseSpeed = (!Float.isFinite(pulseSpeed) || pulseSpeed < 0.0f) ? tier.defaultPulseSpeed() : pulseSpeed;
    }
}
