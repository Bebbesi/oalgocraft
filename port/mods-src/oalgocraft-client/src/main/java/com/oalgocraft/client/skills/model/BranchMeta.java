package com.oalgocraft.client.skills.model;

import java.util.List;

/**
 * Immutable metadata for one of the constellation's 10 branches.
 */
public record BranchMeta(
        String id,
        String group,
        String constellationName,
        double angleDeg,
        double wedgeHalfDeg,
        String accentHex,
        int accentRgb,
        String nebulaHex,
        int nebulaRgb,
        String emblemIcon,
        String titleKey,
        String shortKey,
        String taglineKey,
        String entryNodeId,
        List<String> keystoneNodeIds,
        int labelAnchorX,
        int labelAnchorY) {

    public BranchMeta {
        id = id == null ? "" : id;
        group = group == null ? "" : group;
        constellationName = constellationName == null ? "" : constellationName;
        accentHex = accentHex == null ? "#FFFFFF" : accentHex;
        nebulaHex = nebulaHex == null ? "#223355" : nebulaHex;
        emblemIcon = emblemIcon == null ? "" : emblemIcon;
        titleKey = titleKey == null ? "oalgocraft.skill.branch." + id + ".title" : titleKey;
        shortKey = shortKey == null ? "oalgocraft.skill.branch." + id + ".short" : shortKey;
        taglineKey = taglineKey == null ? "oalgocraft.skill.branch." + id + ".tagline" : taglineKey;
        entryNodeId = entryNodeId == null ? "" : entryNodeId;
        keystoneNodeIds = keystoneNodeIds == null ? List.of() : List.copyOf(keystoneNodeIds);
    }

    public int accentArgb() {
        return 0xFF000000 | (accentRgb & 0x00FFFFFF);
    }

    public int nebulaArgb() {
        return 0xFF000000 | (nebulaRgb & 0x00FFFFFF);
    }

    public boolean isCombat() {
        return "combat".equalsIgnoreCase(group);
    }

    public boolean isIndustry() {
        return "industry".equalsIgnoreCase(group);
    }

    public double angleRad() {
        return Math.toRadians(angleDeg);
    }
}
