package com.oalgocraft.client.skills.model;

import java.util.Collection;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Pure-Java in-memory {@link PuffishUiAdapter} implementing Puffish's zero-lockout
 * constellation unlock/reset rules. Used by headless JUnit tests and offline UI preview/smoke
 * screenshots without requiring live {@code puffish_skills} classes.
 */
public final class MockPuffishUiAdapter implements PuffishUiAdapter {
    private final ConstellationMeta meta;
    private final String categoryId;
    private final int spentPointsLimit;
    private final int level;
    private final int levelLimit;
    private final int xp;
    private final int xpNeeded;
    private final boolean canReset;
    private final Set<String> unlocked = new LinkedHashSet<>();
    private final Set<String> excluded = new LinkedHashSet<>();
    private final Map<String, SkillDefinitionInfo> definitions = new LinkedHashMap<>();

    private int pointsAvailable;
    private int spentPoints;
    private boolean enabled = true;
    private boolean vanillaFallbackRequested = false;

    public MockPuffishUiAdapter(
            ConstellationMeta meta,
            int startingPoints,
            int spentPointsLimit,
            int level,
            int levelLimit,
            int xp,
            int xpNeeded,
            boolean canReset) {
        this.meta = meta == null ? ConstellationMeta.EMPTY : meta;
        this.categoryId = this.meta.categoryId();
        this.pointsAvailable = Math.max(0, startingPoints);
        this.spentPoints = 0;
        this.spentPointsLimit = spentPointsLimit;
        this.level = Math.max(0, level);
        this.levelLimit = levelLimit;
        this.xp = Math.max(0, xp);
        this.xpNeeded = Math.max(0, xpNeeded);
        this.canReset = canReset;
    }

    /**
     * Creates a fresh zero-unlocked mock state starting with {@code startingPoints}.
     * {@code origin_nexus} (cost 0) is immediately {@link SkillNodeState#AFFORDABLE}.
     */
    public static MockPuffishUiAdapter fresh(ConstellationMeta meta, int startingPoints) {
        return new MockPuffishUiAdapter(meta, startingPoints, 110, 0, 76, 0, 45, true);
    }

    /**
     * Creates a populated multi-branch preview state for offline visual smoke screenshots.
     */
    public static MockPuffishUiAdapter demo(ConstellationMeta meta) {
        MockPuffishUiAdapter adapter = new MockPuffishUiAdapter(meta, 18, 110, 14, 76, 128, 223, true);
        if (meta != null && !meta.isEmpty()) {
            adapter.requestUnlock("origin_nexus");
            adapter.requestUnlock("vanguard_t1_pommel");
            adapter.requestUnlock("engineer_t1_drive_axle");
            adapter.requestUnlock("arcanist_t1_ley_seed");
            adapter.requestUnlock("scholar_t1_spine_clasp");
        }
        return adapter;
    }

    public MockPuffishUiAdapter withEnabled(boolean enabled) {
        this.enabled = enabled;
        return this;
    }

    public MockPuffishUiAdapter withExcludedNodes(Collection<String> excludedIds) {
        excluded.clear();
        if (excludedIds != null) {
            excluded.addAll(excludedIds);
        }
        return this;
    }

    public MockPuffishUiAdapter withDefinition(SkillDefinitionInfo def) {
        if (def != null && !def.nodeId().isBlank()) {
            definitions.put(def.nodeId(), def);
        }
        return this;
    }

    public boolean wasVanillaFallbackRequested() {
        return vanillaFallbackRequested;
    }

    @Override
    public boolean isEnabled() {
        return enabled;
    }

    @Override
    public String categoryId() {
        return categoryId;
    }

    @Override
    public SkillsStateSnapshot readSnapshot(ConstellationMeta currentMeta) {
        ConstellationMeta activeMeta = (currentMeta != null && !currentMeta.isEmpty()) ? currentMeta : meta;
        Map<String, SkillNodeState> states = new LinkedHashMap<>(activeMeta.nodeCount());
        for (NodeMeta node : activeMeta.nodeList()) {
            states.put(node.id(), computeNodeState(activeMeta, node));
        }

        float progress;
        if (levelLimit > 0 && level >= levelLimit) {
            progress = 1.0f;
        } else if (xpNeeded > 0) {
            progress = Math.max(0.0f, Math.min(1.0f, (float) xp / (float) xpNeeded));
        } else {
            progress = 0.0f;
        }

        return SkillsStateSnapshot.create(
                categoryId,
                pointsAvailable,
                spentPoints,
                spentPoints + pointsAvailable,
                spentPointsLimit,
                level,
                levelLimit,
                xp,
                xpNeeded,
                progress,
                true,
                canReset && spentPoints > 0,
                states,
                activeMeta,
                Collections.unmodifiableMap(new LinkedHashMap<>(definitions)),
                excluded,
                System.currentTimeMillis());
    }

    @Override
    public boolean requestUnlock(String skillId) {
        if (skillId == null || skillId.isBlank()) {
            return false;
        }
        NodeMeta node = meta.nodeOrNull(skillId);
        if (node == null) {
            return false;
        }
        if (computeNodeState(meta, node) != SkillNodeState.AFFORDABLE) {
            return false;
        }
        int cost = effectiveCost(node);
        unlocked.add(skillId);
        pointsAvailable = Math.max(0, pointsAvailable - cost);
        spentPoints += cost;
        return true;
    }

    @Override
    public boolean requestReset() {
        if (!canReset || spentPoints <= 0) {
            return false;
        }
        pointsAvailable += spentPoints;
        spentPoints = 0;
        unlocked.clear();
        return true;
    }

    @Override
    public boolean openVanillaFallback() {
        vanillaFallbackRequested = true;
        return false;
    }

    private SkillNodeState computeNodeState(ConstellationMeta activeMeta, NodeMeta node) {
        String id = node.id();
        if (excluded.contains(id)) {
            return SkillNodeState.EXCLUDED;
        }
        if (unlocked.contains(id)) {
            return SkillNodeState.UNLOCKED;
        }

        boolean isRoot = node.isNexus() || node.depth() == 0;
        boolean connected = isRoot;
        if (!connected) {
            List<String> neighbors = activeMeta.neighbors(id);
            for (String neighbor : neighbors) {
                if (unlocked.contains(neighbor)) {
                    connected = true;
                    break;
                }
            }
        }
        if (!connected) {
            return SkillNodeState.LOCKED;
        }

        int reqSpent = effectiveRequiredSpent(node);
        if (spentPoints < reqSpent) {
            return SkillNodeState.LOCKED;
        }

        int cost = effectiveCost(node);
        if (spentPointsLimit > 0 && spentPoints + cost > spentPointsLimit) {
            return SkillNodeState.AVAILABLE;
        }
        return pointsAvailable >= cost ? SkillNodeState.AFFORDABLE : SkillNodeState.AVAILABLE;
    }

    private int effectiveCost(NodeMeta node) {
        SkillDefinitionInfo def = definitions.get(node.id());
        return def != null ? def.cost() : node.cost();
    }

    private int effectiveRequiredSpent(NodeMeta node) {
        SkillDefinitionInfo def = definitions.get(node.id());
        return def != null ? def.requiredSpentPoints() : node.requiredSpentPoints();
    }
}
