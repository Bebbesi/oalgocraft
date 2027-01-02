package com.oalgocraft.client.skills.render;

import com.oalgocraft.client.skills.model.BranchMeta;
import com.oalgocraft.client.skills.model.ConstellationMeta;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.Locale;
import java.util.Set;

/**
 * Immutable per-frame visual context passed to {@link ConstellationCanvasRenderer}.
 * Encapsulates viewport bounds, hover/focus/selection IDs, active branch/search filters,
 * and accessibility motion settings without coupling the renderer to {@code Screen} state.
 */
public record CanvasRenderContext(
        int viewportX,
        int viewportY,
        int viewportWidth,
        int viewportHeight,
        String hoveredNodeId,
        String focusedNodeId,
        String selectedNodeId,
        String activeBranchFilter,
        String searchQuery,
        Set<String> matchedNodeIds,
        boolean reducedMotion) {

    public CanvasRenderContext {
        viewportWidth = Math.max(0, viewportWidth);
        viewportHeight = Math.max(0, viewportHeight);
        hoveredNodeId = normalizeNullable(hoveredNodeId);
        focusedNodeId = normalizeNullable(focusedNodeId);
        selectedNodeId = normalizeNullable(selectedNodeId);
        activeBranchFilter = normalizeBranchFilter(activeBranchFilter);
        searchQuery = searchQuery == null ? "" : searchQuery.trim();
        matchedNodeIds = matchedNodeIds == null
                ? null
                : (matchedNodeIds.isEmpty()
                        ? Set.of()
                        : Collections.unmodifiableSet(new LinkedHashSet<>(matchedNodeIds)));
    }

    /** Convenience factory for a full-screen canvas with no active hover, focus, or filters. */
    public static CanvasRenderContext fullViewport(int width, int height) {
        return new CanvasRenderContext(0, 0, width, height, null, null, null, "", "", null, false);
    }

    /** Creates a fluent builder initialized for a full viewport starting at {@code (0, 0)}. */
    public static Builder builder(int viewportWidth, int viewportHeight) {
        return new Builder(0, 0, viewportWidth, viewportHeight);
    }

    /** Creates a fluent builder initialized for a bounded sub-viewport rectangle. */
    public static Builder builder(int viewportX, int viewportY, int viewportWidth, int viewportHeight) {
        return new Builder(viewportX, viewportY, viewportWidth, viewportHeight);
    }

    public boolean hasSearchQuery() {
        return !searchQuery.isEmpty();
    }

    public boolean hasBranchFilter() {
        return !activeBranchFilter.isEmpty() && !"all".equals(activeBranchFilter);
    }

    public boolean isFilterActive() {
        return hasSearchQuery() || hasBranchFilter();
    }

    /**
     * Returns {@code true} if {@code nodeId} passes the active search/branch filter,
     * or if no filter is active.
     */
    public boolean isNodeMatched(String nodeId) {
        if (!isFilterActive()) {
            return true;
        }
        return nodeId != null && matchedNodeIds != null && matchedNodeIds.contains(nodeId);
    }

    /**
     * Returns {@code true} when a live search query is active and {@code nodeId} is a match
     * (used to render golden search-match beacon rings).
     */
    public boolean isSearchMatch(String nodeId) {
        return hasSearchQuery() && nodeId != null && matchedNodeIds != null && matchedNodeIds.contains(nodeId);
    }

    /**
     * Returns {@code true} when {@code branchId} is highlighted by the active branch/hemisphere filter
     * (or when no branch filter is active).
     */
    public boolean isBranchHighlighted(String branchId, ConstellationMeta meta) {
        if (!hasBranchFilter()) {
            return true;
        }
        if (branchId == null || branchId.isBlank()) {
            return false;
        }
        if (activeBranchFilter.equalsIgnoreCase(branchId)) {
            return true;
        }
        if ("combat".equals(activeBranchFilter) || "industry".equals(activeBranchFilter)) {
            if (meta != null) {
                BranchMeta branch = meta.branchOrNull(branchId);
                return branch != null && activeBranchFilter.equalsIgnoreCase(branch.group());
            }
        }
        return false;
    }

    public boolean isHovered(String nodeId) {
        return nodeId != null && nodeId.equals(hoveredNodeId);
    }

    public boolean isFocused(String nodeId) {
        return nodeId != null && nodeId.equals(focusedNodeId);
    }

    public boolean isSelected(String nodeId) {
        return nodeId != null && nodeId.equals(selectedNodeId);
    }

    private static String normalizeNullable(String value) {
        if (value == null) {
            return null;
        }
        String trimmed = value.trim();
        return trimmed.isEmpty() ? null : trimmed;
    }

    private static String normalizeBranchFilter(String value) {
        if (value == null) {
            return "";
        }
        String trimmed = value.trim().toLowerCase(Locale.ROOT);
        return "all".equals(trimmed) ? "" : trimmed;
    }

    public static final class Builder {
        private final int viewportX;
        private final int viewportY;
        private final int viewportWidth;
        private final int viewportHeight;
        private String hoveredNodeId;
        private String focusedNodeId;
        private String selectedNodeId;
        private String activeBranchFilter = "";
        private String searchQuery = "";
        private Set<String> matchedNodeIds;
        private boolean reducedMotion;

        private Builder(int viewportX, int viewportY, int viewportWidth, int viewportHeight) {
            this.viewportX = viewportX;
            this.viewportY = viewportY;
            this.viewportWidth = viewportWidth;
            this.viewportHeight = viewportHeight;
        }

        public Builder hoveredNodeId(String hoveredNodeId) {
            this.hoveredNodeId = hoveredNodeId;
            return this;
        }

        public Builder focusedNodeId(String focusedNodeId) {
            this.focusedNodeId = focusedNodeId;
            return this;
        }

        public Builder selectedNodeId(String selectedNodeId) {
            this.selectedNodeId = selectedNodeId;
            return this;
        }

        public Builder activeBranchFilter(String activeBranchFilter) {
            this.activeBranchFilter = activeBranchFilter;
            return this;
        }

        public Builder searchQuery(String searchQuery) {
            this.searchQuery = searchQuery;
            return this;
        }

        public Builder matchedNodeIds(Set<String> matchedNodeIds) {
            this.matchedNodeIds = matchedNodeIds;
            return this;
        }

        public Builder reducedMotion(boolean reducedMotion) {
            this.reducedMotion = reducedMotion;
            return this;
        }

        public CanvasRenderContext build() {
            return new CanvasRenderContext(
                    viewportX,
                    viewportY,
                    viewportWidth,
                    viewportHeight,
                    hoveredNodeId,
                    focusedNodeId,
                    selectedNodeId,
                    activeBranchFilter,
                    searchQuery,
                    matchedNodeIds,
                    reducedMotion);
        }
    }
}
