package com.oalgocraft.client.skills.model;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.function.Function;

/**
 * Immutable point-in-time snapshot of live player skills state for the active category.
 * Pure Java with zero Minecraft/OpenGL/Puffish compile dependencies.
 */
public record SkillsStateSnapshot(
        String activeCategoryId,
        int pointsAvailable,
        int spentPoints,
        int totalPoints,
        int spentPointsLimit,
        int level,
        int levelLimit,
        int xp,
        int xpNeeded,
        float xpProgress,
        boolean hasExperience,
        boolean canReset,
        Map<String, SkillNodeState> nodeStates,
        Map<String, Integer> unlockedCountByBranch,
        Map<String, SkillDefinitionInfo> definitions,
        Set<String> missingModNodeIds,
        long capturedAtMs) {

    private static final Set<String> COMBAT_BRANCH_IDS = Set.of(
            "vanguard", "sentinel", "alchemist", "ranger", "arcanist");
    private static final Set<String> INDUSTRY_BRANCH_IDS = Set.of(
            "engineer", "miner", "explorer", "artisan", "scholar");

    public static final SkillsStateSnapshot EMPTY = new SkillsStateSnapshot(
            ConstellationMetaLoader.DEFAULT_CATEGORY_ID,
            0,
            0,
            0,
            -1,
            0,
            -1,
            0,
            0,
            0.0f,
            false,
            false,
            Map.of(),
            Map.of(),
            Map.of(),
            Set.of(),
            0L);

    public SkillsStateSnapshot {
        activeCategoryId = (activeCategoryId == null || activeCategoryId.isBlank())
                ? ConstellationMetaLoader.DEFAULT_CATEGORY_ID
                : activeCategoryId;
        pointsAvailable = Math.max(0, pointsAvailable);
        spentPoints = Math.max(0, spentPoints);
        totalPoints = Math.max(totalPoints, spentPoints + pointsAvailable);
        level = Math.max(0, level);
        xp = Math.max(0, xp);
        xpNeeded = Math.max(0, xpNeeded);
        if (!Float.isFinite(xpProgress)) {
            xpProgress = 0.0f;
        } else {
            xpProgress = Math.max(0.0f, Math.min(1.0f, xpProgress));
        }
        nodeStates = copyMap(nodeStates);
        unlockedCountByBranch = copyMap(unlockedCountByBranch);
        definitions = copyMap(definitions);
        missingModNodeIds = (missingModNodeIds == null || missingModNodeIds.isEmpty())
                ? Set.of()
                : Collections.unmodifiableSet(new LinkedHashSet<>(missingModNodeIds));
    }

    /**
     * Convenience factory that computes {@code unlockedCountByBranch} from {@code meta}
     * and {@code nodeStates}.
     */
    public static SkillsStateSnapshot create(
            String activeCategoryId,
            int pointsAvailable,
            int spentPoints,
            int totalPoints,
            int spentPointsLimit,
            int level,
            int levelLimit,
            int xp,
            int xpNeeded,
            float xpProgress,
            boolean hasExperience,
            boolean canReset,
            Map<String, SkillNodeState> nodeStates,
            ConstellationMeta meta,
            Map<String, SkillDefinitionInfo> definitions,
            Set<String> missingModNodeIds,
            long capturedAtMs) {
        Map<String, SkillNodeState> states = nodeStates == null ? Map.of() : nodeStates;
        Map<String, Integer> unlockedByBranch = computeBranchUnlockedCounts(meta, states);
        return new SkillsStateSnapshot(
                activeCategoryId,
                pointsAvailable,
                spentPoints,
                totalPoints,
                spentPointsLimit,
                level,
                levelLimit,
                xp,
                xpNeeded,
                xpProgress,
                hasExperience,
                canReset,
                states,
                unlockedByBranch,
                definitions,
                missingModNodeIds,
                capturedAtMs);
    }

    public SkillNodeState stateOf(String nodeId) {
        if (nodeId == null) {
            return SkillNodeState.LOCKED;
        }
        return nodeStates.getOrDefault(nodeId, SkillNodeState.LOCKED);
    }

    public boolean canUnlock(String nodeId) {
        return stateOf(nodeId) == SkillNodeState.AFFORDABLE;
    }

    public boolean isUnlocked(String nodeId) {
        return stateOf(nodeId) == SkillNodeState.UNLOCKED;
    }

    public boolean isModMissing(String nodeId) {
        return nodeId != null && missingModNodeIds.contains(nodeId);
    }

    public Optional<SkillDefinitionInfo> definitionOf(String nodeId) {
        return nodeId == null ? Optional.empty() : Optional.ofNullable(definitions.get(nodeId));
    }

    public int branchUnlockedCount(String branchId) {
        if (branchId == null || branchId.isBlank()) {
            return 0;
        }
        return unlockedCountByBranch.getOrDefault(branchId, 0);
    }

    public int totalUnlockedCount() {
        int count = 0;
        for (SkillNodeState state : nodeStates.values()) {
            if (state == SkillNodeState.UNLOCKED) {
                count++;
            }
        }
        return count;
    }

    public boolean isMaxLevel() {
        if (levelLimit > 0 && level >= levelLimit) {
            return true;
        }
        return hasExperience && xpNeeded <= 0 && xpProgress >= 1.0f;
    }

    /**
     * Effective denominator for {@code spent / limit} displays.
     */
    public int effectiveSpentLimit() {
        return spentPointsLimit > 0 ? spentPointsLimit : totalPoints;
    }

    /**
     * Returns all node IDs currently in {@link SkillNodeState#AFFORDABLE} state,
     * preserving snapshot map iteration order.
     */
    public List<String> affordableNodeIds() {
        List<String> out = new ArrayList<>();
        for (Map.Entry<String, SkillNodeState> entry : nodeStates.entrySet()) {
            if (entry.getValue() == SkillNodeState.AFFORDABLE) {
                out.add(entry.getKey());
            }
        }
        return Collections.unmodifiableList(out);
    }

    /**
     * Filters node IDs known to this snapshot by optional search query and branch/hemisphere filter.
     * Supports {@code null}/{@code ""}/{@code "all"} (no branch filter), hemisphere groups
     * ({@code "combat"}, {@code "industry"}), or a specific branch ID (e.g. {@code "engineer"}).
     */
    public Set<String> filterNodes(String query, String branchId) {
        String normalizedBranch = normalizeFilter(branchId);
        String[] tokens = tokenizeQuery(query);
        Set<String> result = new LinkedHashSet<>();

        for (String nodeId : nodeStates.keySet()) {
            if (!matchesBranchWithoutMeta(nodeId, normalizedBranch)) {
                continue;
            }
            if (tokens.length == 0 || matchesTokens(buildSnapshotSearchText(nodeId), tokens)) {
                result.add(nodeId);
            }
        }
        return Collections.unmodifiableSet(result);
    }

    /**
     * Filters {@link NodeMeta} entries from {@code meta} by optional search query and branch/group filter.
     */
    public List<NodeMeta> filterNodes(ConstellationMeta meta, String query, String branchId) {
        return filterNodes(meta, query, branchId, false, null);
    }

    /**
     * Filters {@link NodeMeta} entries with an optional extra localized text provider
     * (e.g., supplying {@code I18n.get(node.titleKey()) + " " + I18n.get(node.descriptionKey())}).
     */
    public List<NodeMeta> filterNodes(
            ConstellationMeta meta,
            String query,
            String branchId,
            Function<NodeMeta, String> extraSearchText) {
        return filterNodes(meta, query, branchId, false, extraSearchText);
    }

    /**
     * Full-control node filter supporting branch/hemisphere filtering, optional inclusion of
     * outer-ring bridges connected to the selected branch, and tokenized multi-word search.
     */
    public List<NodeMeta> filterNodes(
            ConstellationMeta meta,
            String query,
            String branchId,
            boolean includeConnectedBridges,
            Function<NodeMeta, String> extraSearchText) {
        if (meta == null || meta.isEmpty()) {
            return List.of();
        }
        String normalizedBranch = normalizeFilter(branchId);
        String[] tokens = tokenizeQuery(query);
        List<NodeMeta> matched = new ArrayList<>();

        for (NodeMeta node : meta.nodeList()) {
            if (!matchesBranchWithMeta(meta, node, normalizedBranch, includeConnectedBridges)) {
                continue;
            }
            if (tokens.length == 0
                    || matchesTokens(buildNodeSearchText(meta, node, extraSearchText), tokens)) {
                matched.add(node);
            }
        }
        return Collections.unmodifiableList(matched);
    }

    private boolean matchesBranchWithMeta(
            ConstellationMeta meta,
            NodeMeta node,
            String normalizedBranch,
            boolean includeConnectedBridges) {
        if (normalizedBranch.isEmpty() || "all".equals(normalizedBranch)) {
            return true;
        }
        if ("combat".equals(normalizedBranch) || "industry".equals(normalizedBranch)) {
            BranchMeta branch = meta.branchOrNull(node.branch());
            if (branch != null && normalizedBranch.equalsIgnoreCase(branch.group())) {
                return true;
            }
            if (includeConnectedBridges && node.isBridge()) {
                BridgeMeta bridge = meta.bridgeOrNull(node.id());
                if (bridge != null) {
                    BranchMeta a = meta.branchOrNull(bridge.branchA());
                    BranchMeta b = meta.branchOrNull(bridge.branchB());
                    return (a != null && normalizedBranch.equalsIgnoreCase(a.group()))
                            || (b != null && normalizedBranch.equalsIgnoreCase(b.group()));
                }
            }
            return false;
        }
        if (node.branch().equalsIgnoreCase(normalizedBranch)) {
            return true;
        }
        if (includeConnectedBridges && node.isBridge()) {
            BridgeMeta bridge = meta.bridgeOrNull(node.id());
            return bridge != null && bridge.connectsBranch(normalizedBranch);
        }
        return false;
    }

    private boolean matchesBranchWithoutMeta(String nodeId, String normalizedBranch) {
        if (normalizedBranch.isEmpty() || "all".equals(normalizedBranch)) {
            return true;
        }
        String lower = nodeId.toLowerCase(Locale.ROOT);
        if ("combat".equals(normalizedBranch)) {
            for (String b : COMBAT_BRANCH_IDS) {
                if (lower.startsWith(b + "_")) {
                    return true;
                }
            }
            return false;
        }
        if ("industry".equals(normalizedBranch)) {
            for (String b : INDUSTRY_BRANCH_IDS) {
                if (lower.startsWith(b + "_")) {
                    return true;
                }
            }
            return false;
        }
        if ("nexus".equals(normalizedBranch)) {
            return "origin_nexus".equals(lower) || lower.contains("nexus");
        }
        if ("bridge".equals(normalizedBranch)) {
            return lower.startsWith("bridge_");
        }
        return lower.startsWith(normalizedBranch + "_");
    }

    private String buildSnapshotSearchText(String nodeId) {
        StringBuilder sb = new StringBuilder(128);
        sb.append(nodeId).append(' ').append(nodeId.replace('_', ' '));
        SkillDefinitionInfo def = definitions.get(nodeId);
        if (def != null) {
            appendIfNonBlank(sb, def.title());
            appendIfNonBlank(sb, def.description());
            appendIfNonBlank(sb, def.extraDescription());
        }
        return sb.toString().toLowerCase(Locale.ROOT);
    }

    private String buildNodeSearchText(
            ConstellationMeta meta,
            NodeMeta node,
            Function<NodeMeta, String> extraSearchText) {
        StringBuilder sb = new StringBuilder(192);
        sb.append(node.id())
                .append(' ')
                .append(node.id().replace('_', ' '))
                .append(' ')
                .append(node.branch())
                .append(' ')
                .append(node.slot())
                .append(' ')
                .append(node.tier().id());

        BranchMeta branch = meta.branchOrNull(node.branch());
        if (branch != null) {
            appendIfNonBlank(sb, branch.constellationName());
            appendIfNonBlank(sb, branch.group());
        }
        if (node.isBridge()) {
            BridgeMeta bridge = meta.bridgeOrNull(node.id());
            if (bridge != null) {
                appendIfNonBlank(sb, bridge.branchA());
                appendIfNonBlank(sb, bridge.branchB());
            }
        }
        SkillDefinitionInfo def = definitions.get(node.id());
        if (def != null) {
            appendIfNonBlank(sb, def.title());
            appendIfNonBlank(sb, def.description());
            appendIfNonBlank(sb, def.extraDescription());
        }
        if (extraSearchText != null) {
            String extra = extraSearchText.apply(node);
            appendIfNonBlank(sb, extra);
        }
        return sb.toString().toLowerCase(Locale.ROOT);
    }

    private static void appendIfNonBlank(StringBuilder sb, String value) {
        if (value != null && !value.isBlank()) {
            sb.append(' ').append(value);
        }
    }

    private static String normalizeFilter(String branchId) {
        return branchId == null ? "" : branchId.trim().toLowerCase(Locale.ROOT);
    }

    private static String[] tokenizeQuery(String query) {
        if (query == null) {
            return new String[0];
        }
        String trimmed = query.trim().toLowerCase(Locale.ROOT);
        if (trimmed.isEmpty()) {
            return new String[0];
        }
        return trimmed.split("\\s+");
    }

    private static boolean matchesTokens(String haystackLower, String[] tokens) {
        for (String token : tokens) {
            if (!token.isEmpty() && !haystackLower.contains(token)) {
                return false;
            }
        }
        return true;
    }

    private static Map<String, Integer> computeBranchUnlockedCounts(
            ConstellationMeta meta,
            Map<String, SkillNodeState> nodeStates) {
        Map<String, Integer> counts = new LinkedHashMap<>();
        if (meta != null) {
            for (BranchMeta branch : meta.branches()) {
                counts.put(branch.id(), 0);
            }
        }
        for (Map.Entry<String, SkillNodeState> entry : nodeStates.entrySet()) {
            if (entry.getValue() != SkillNodeState.UNLOCKED) {
                continue;
            }
            String nodeId = entry.getKey();
            String branchKey = null;
            if (meta != null) {
                NodeMeta node = meta.nodeOrNull(nodeId);
                if (node != null && !node.branch().isBlank()) {
                    branchKey = node.branch();
                }
            }
            if (branchKey == null) {
                branchKey = inferBranchFromId(nodeId);
            }
            if (branchKey != null && !branchKey.isBlank()) {
                counts.merge(branchKey, 1, Integer::sum);
            }
        }
        return Collections.unmodifiableMap(counts);
    }

    private static String inferBranchFromId(String nodeId) {
        if (nodeId == null || nodeId.isBlank()) {
            return "";
        }
        if ("origin_nexus".equals(nodeId)) {
            return "nexus";
        }
        int underscore = nodeId.indexOf('_');
        return underscore > 0 ? nodeId.substring(0, underscore) : "";
    }

    private static <K, V> Map<K, V> copyMap(Map<K, V> source) {
        if (source == null || source.isEmpty()) {
            return Map.of();
        }
        return Collections.unmodifiableMap(new LinkedHashMap<>(source));
    }
}
