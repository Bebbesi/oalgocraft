package com.oalgocraft.client.skills.model;

/**
 * Immutable live skill definition metadata read from Puffish's synced
 * {@code ClientSkillDefinitionConfig} (or fallback defaults when offline/mod-missing).
 * Uses plain {@link String} text fields so unit tests and headless filters require no
 * Minecraft registry initialization.
 */
public record SkillDefinitionInfo(
        String nodeId,
        String title,
        String description,
        String extraDescription,
        int cost,
        int requiredSkills,
        int requiredPoints,
        int requiredSpentPoints,
        int requiredExclusions,
        boolean presentInServerConfig) {

    public SkillDefinitionInfo {
        nodeId = nodeId == null ? "" : nodeId;
        title = title == null ? "" : title;
        description = description == null ? "" : description;
        extraDescription = extraDescription == null ? "" : extraDescription;
        cost = Math.max(0, cost);
        requiredSkills = Math.max(0, requiredSkills);
        requiredPoints = Math.max(0, requiredPoints);
        requiredSpentPoints = Math.max(0, requiredSpentPoints);
        requiredExclusions = Math.max(0, requiredExclusions);
    }

    public static SkillDefinitionInfo missingMod(NodeMeta node) {
        if (node == null) {
            return new SkillDefinitionInfo("", "", "", "", 0, 0, 0, 0, 0, false);
        }
        return new SkillDefinitionInfo(
                node.id(),
                "",
                "",
                "",
                node.cost(),
                0,
                0,
                node.requiredSpentPoints(),
                0,
                false);
    }
}
