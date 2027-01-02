package com.oalgocraft.client.skills.model;

/**
 * Immutable layout and visual metadata for a single node in the constellation graph.
 */
public record NodeMeta(
        String id,
        String branch,
        String slot,
        SkillTier tier,
        int x,
        int y,
        float size,
        String accentHex,
        int accentRgb,
        String icon,
        int depth,
        int cost,
        int requiredSpentPoints) {

    public NodeMeta {
        id = id == null ? "" : id;
        branch = branch == null ? "" : branch;
        slot = slot == null ? "" : slot;
        tier = tier == null ? SkillTier.MINOR : tier;
        size = (!Float.isFinite(size) || size <= 0.0f) ? tier.defaultSize() : size;
        accentHex = accentHex == null ? "#FFFFFF" : accentHex;
        icon = icon == null ? "" : icon;
        depth = Math.max(0, depth);
        cost = Math.max(0, cost);
        requiredSpentPoints = Math.max(0, requiredSpentPoints);
    }

    public int accentArgb() {
        return 0xFF000000 | (accentRgb & 0x00FFFFFF);
    }

    public boolean isNexus() {
        return tier == SkillTier.NEXUS;
    }

    public boolean isBridge() {
        return tier == SkillTier.BRIDGE;
    }

    public boolean isKeystone() {
        return tier == SkillTier.KEYSTONE;
    }

    public String titleKey() {
        return "oalgocraft.skill." + id + ".title";
    }

    public String descriptionKey() {
        return "oalgocraft.skill." + id + ".desc";
    }

    public String frameTexture(SkillNodeState state) {
        return tier.frameTexturePath(state);
    }

    public String neutralFrameTexture() {
        return tier.neutralFrameTexturePath();
    }
}
