package com.oalgocraft.client.skills.model;

import java.util.ArrayList;
import java.util.Collections;
import java.util.EnumMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

/**
 * Immutable aggregate metadata parsed from {@code constellation_meta.json}.
 * Precomputes branch indexes, bridge indexes, and undirected adjacency lists for
 * zero-allocation rendering, filtering, and keyboard navigation.
 */
public record ConstellationMeta(
        int schemaVersion,
        String categoryId,
        CanvasConfig canvas,
        Map<SkillTier, TierMeta> tiers,
        List<BranchMeta> branches,
        Map<String, BranchMeta> branchesById,
        List<BridgeMeta> bridges,
        Map<String, BridgeMeta> bridgesById,
        Map<String, NodeMeta> nodes,
        List<NodeMeta> nodeList,
        List<EdgeMeta> edges,
        Map<String, List<String>> adjacency,
        Map<String, List<NodeMeta>> nodesByBranch) {

    public static final ConstellationMeta EMPTY = of(
            ConstellationMetaLoader.SUPPORTED_SCHEMA_VERSION,
            ConstellationMetaLoader.DEFAULT_CATEGORY_ID,
            CanvasConfig.DEFAULT,
            Map.of(),
            List.of(),
            List.of(),
            Map.of(),
            List.of());

    public ConstellationMeta {
        categoryId = (categoryId == null || categoryId.isBlank())
                ? ConstellationMetaLoader.DEFAULT_CATEGORY_ID
                : categoryId;
        canvas = canvas == null ? CanvasConfig.DEFAULT : canvas;

        EnumMap<SkillTier, TierMeta> tierCopy = new EnumMap<>(SkillTier.class);
        for (SkillTier tier : SkillTier.values()) {
            TierMeta provided = tiers == null ? null : tiers.get(tier);
            tierCopy.put(tier, provided != null ? provided : tier.defaultMeta());
        }
        tiers = Collections.unmodifiableMap(tierCopy);

        branches = branches == null ? List.of() : List.copyOf(branches);
        branchesById = immutableLinkedMap(branchesById);
        bridges = bridges == null ? List.of() : List.copyOf(bridges);
        bridgesById = immutableLinkedMap(bridgesById);
        nodes = immutableLinkedMap(nodes);
        nodeList = nodeList == null ? List.copyOf(nodes.values()) : List.copyOf(nodeList);
        edges = edges == null ? List.of() : List.copyOf(edges);
        adjacency = immutableListValueMap(adjacency);
        nodesByBranch = immutableListValueMap(nodesByBranch);
    }

    /**
     * Constructs a fully indexed {@link ConstellationMeta} from raw parsed sections.
     */
    public static ConstellationMeta of(
            int schemaVersion,
            String categoryId,
            CanvasConfig canvas,
            Map<SkillTier, TierMeta> tiers,
            List<BranchMeta> branches,
            List<BridgeMeta> bridges,
            Map<String, NodeMeta> nodes,
            List<EdgeMeta> edges) {
        List<BranchMeta> safeBranches = branches == null ? List.of() : List.copyOf(branches);
        Map<String, BranchMeta> byBranchId = new LinkedHashMap<>();
        for (BranchMeta branch : safeBranches) {
            if (branch != null && !branch.id().isBlank()) {
                byBranchId.put(branch.id(), branch);
            }
        }

        List<BridgeMeta> safeBridges = bridges == null ? List.of() : List.copyOf(bridges);
        Map<String, BridgeMeta> byBridgeId = new LinkedHashMap<>();
        for (BridgeMeta bridge : safeBridges) {
            if (bridge != null && !bridge.id().isBlank()) {
                byBridgeId.put(bridge.id(), bridge);
            }
        }

        Map<String, NodeMeta> safeNodes = new LinkedHashMap<>();
        if (nodes != null) {
            for (Map.Entry<String, NodeMeta> entry : nodes.entrySet()) {
                if (entry.getKey() != null && !entry.getKey().isBlank() && entry.getValue() != null) {
                    safeNodes.put(entry.getKey(), entry.getValue());
                }
            }
        }
        List<NodeMeta> orderedNodes = List.copyOf(safeNodes.values());

        List<EdgeMeta> safeEdges = edges == null ? List.of() : List.copyOf(edges);

        Map<String, Set<String>> adjBuilder = new LinkedHashMap<>();
        for (String nodeId : safeNodes.keySet()) {
            adjBuilder.put(nodeId, new LinkedHashSet<>());
        }
        for (EdgeMeta edge : safeEdges) {
            if (edge == null || edge.from().isBlank() || edge.to().isBlank()) {
                continue;
            }
            adjBuilder.computeIfAbsent(edge.from(), k -> new LinkedHashSet<>()).add(edge.to());
            adjBuilder.computeIfAbsent(edge.to(), k -> new LinkedHashSet<>()).add(edge.from());
        }
        Map<String, List<String>> adj = new LinkedHashMap<>(adjBuilder.size());
        for (Map.Entry<String, Set<String>> entry : adjBuilder.entrySet()) {
            adj.put(entry.getKey(), List.copyOf(entry.getValue()));
        }

        Map<String, List<NodeMeta>> byBranchBuilder = new LinkedHashMap<>();
        for (BranchMeta branch : safeBranches) {
            byBranchBuilder.put(branch.id(), new ArrayList<>());
        }
        for (NodeMeta node : orderedNodes) {
            byBranchBuilder.computeIfAbsent(node.branch(), k -> new ArrayList<>()).add(node);
        }
        Map<String, List<NodeMeta>> groupedNodes = new LinkedHashMap<>(byBranchBuilder.size());
        for (Map.Entry<String, List<NodeMeta>> entry : byBranchBuilder.entrySet()) {
            groupedNodes.put(entry.getKey(), List.copyOf(entry.getValue()));
        }

        return new ConstellationMeta(
                schemaVersion,
                categoryId,
                canvas,
                tiers,
                safeBranches,
                byBranchId,
                safeBridges,
                byBridgeId,
                safeNodes,
                orderedNodes,
                safeEdges,
                adj,
                groupedNodes);
    }

    public boolean isEmpty() {
        return nodes.isEmpty();
    }

    public CanvasBounds bounds() {
        return canvas.bounds();
    }

    public int nodeCount() {
        return nodes.size();
    }

    public int edgeCount() {
        return edges.size();
    }

    public int branchCount() {
        return branches.size();
    }

    public int bridgeCount() {
        return bridges.size();
    }

    public Optional<NodeMeta> node(String nodeId) {
        return nodeId == null ? Optional.empty() : Optional.ofNullable(nodes.get(nodeId));
    }

    public NodeMeta nodeOrNull(String nodeId) {
        return nodeId == null ? null : nodes.get(nodeId);
    }

    public Optional<BranchMeta> branch(String branchId) {
        return branchId == null ? Optional.empty() : Optional.ofNullable(branchesById.get(branchId));
    }

    public BranchMeta branchOrNull(String branchId) {
        return branchId == null ? null : branchesById.get(branchId);
    }

    public Optional<BridgeMeta> bridge(String bridgeId) {
        return bridgeId == null ? Optional.empty() : Optional.ofNullable(bridgesById.get(bridgeId));
    }

    public BridgeMeta bridgeOrNull(String bridgeId) {
        return bridgeId == null ? null : bridgesById.get(bridgeId);
    }

    public TierMeta tierMeta(SkillTier tier) {
        SkillTier key = tier == null ? SkillTier.MINOR : tier;
        TierMeta meta = tiers.get(key);
        return meta != null ? meta : key.defaultMeta();
    }

    public List<String> neighbors(String nodeId) {
        if (nodeId == null) {
            return List.of();
        }
        return adjacency.getOrDefault(nodeId, List.of());
    }

    public List<NodeMeta> branchNodes(String branchId) {
        if (branchId == null) {
            return List.of();
        }
        return nodesByBranch.getOrDefault(branchId, List.of());
    }

    public int branchNodeCount(String branchId) {
        return branchNodes(branchId).size();
    }

    public List<EdgeMeta> incidentEdges(String nodeId) {
        if (nodeId == null || nodeId.isBlank()) {
            return List.of();
        }
        List<EdgeMeta> result = new ArrayList<>();
        for (EdgeMeta edge : edges) {
            if (edge.connects(nodeId)) {
                result.add(edge);
            }
        }
        return Collections.unmodifiableList(result);
    }

    /**
     * Returns all nodes belonging to {@code branchId} plus any outer-ring bridge nodes
     * connected directly to {@code branchId}.
     */
    public List<NodeMeta> nodesForBranchIncludingBridges(String branchId) {
        if (branchId == null || branchId.isBlank()) {
            return List.of();
        }
        List<NodeMeta> base = branchNodes(branchId);
        List<NodeMeta> out = new ArrayList<>(base.size() + 2);
        out.addAll(base);
        for (BridgeMeta bridge : bridges) {
            if (bridge.connectsBranch(branchId)) {
                NodeMeta bridgeNode = nodes.get(bridge.id());
                if (bridgeNode != null) {
                    out.add(bridgeNode);
                }
            }
        }
        return Collections.unmodifiableList(out);
    }

    public List<BranchMeta> branchesInGroup(String group) {
        if (group == null || group.isBlank()) {
            return List.of();
        }
        List<BranchMeta> out = new ArrayList<>();
        for (BranchMeta branch : branches) {
            if (group.equalsIgnoreCase(branch.group())) {
                out.add(branch);
            }
        }
        return Collections.unmodifiableList(out);
    }

    /**
     * Computes the centroid X coordinate of a branch's nodes (for smooth camera focusing).
     */
    public double branchCenterX(String branchId) {
        List<NodeMeta> list = branchNodes(branchId);
        if (list.isEmpty()) {
            BranchMeta branch = branchOrNull(branchId);
            return branch != null ? branch.labelAnchorX() * 0.55 : canvas.centerX();
        }
        double sum = 0.0;
        for (NodeMeta node : list) {
            sum += node.x();
        }
        return sum / list.size();
    }

    /**
     * Computes the centroid Y coordinate of a branch's nodes (for smooth camera focusing).
     */
    public double branchCenterY(String branchId) {
        List<NodeMeta> list = branchNodes(branchId);
        if (list.isEmpty()) {
            BranchMeta branch = branchOrNull(branchId);
            return branch != null ? branch.labelAnchorY() * 0.55 : canvas.centerY();
        }
        double sum = 0.0;
        for (NodeMeta node : list) {
            sum += node.y();
        }
        return sum / list.size();
    }

    private static <K, V> Map<K, V> immutableLinkedMap(Map<K, V> source) {
        if (source == null || source.isEmpty()) {
            return Map.of();
        }
        return Collections.unmodifiableMap(new LinkedHashMap<>(source));
    }

    private static <K, V> Map<K, List<V>> immutableListValueMap(Map<K, List<V>> source) {
        if (source == null || source.isEmpty()) {
            return Map.of();
        }
        Map<K, List<V>> copy = new LinkedHashMap<>(source.size());
        for (Map.Entry<K, List<V>> entry : source.entrySet()) {
            copy.put(entry.getKey(), entry.getValue() == null ? List.of() : List.copyOf(entry.getValue()));
        }
        return Collections.unmodifiableMap(copy);
    }
}
