package com.oalgocraft.client.skills.hud;

/**
 * Per-frame UI interaction state supplied by {@code OalgoSkillsScreen} to {@link SkillsHudRenderer}.
 * Pure Java with zero Minecraft or OpenGL dependencies.
 */
public record HudRenderState(
        String activeBranchFilter,
        String searchQuery,
        boolean searchFocused,
        int searchMatchCount,
        double zoom,
        boolean resetConfirmOpen,
        String hoveredNodeId,
        int hoveredNodeScreenX,
        int hoveredNodeScreenY,
        int hoveredNodeRadiusPx,
        String focusedNodeId,
        int focusedNodeScreenX,
        int focusedNodeScreenY,
        int focusedNodeRadiusPx,
        boolean showTooltipForFocused,
        boolean reducedMotion,
        boolean vanillaFallbackAvailable) {

    public static final HudRenderState DEFAULT = new HudRenderState(
            "",
            "",
            false,
            -1,
            0.65,
            false,
            null,
            0,
            0,
            16,
            null,
            0,
            0,
            16,
            true,
            false,
            true);

    public HudRenderState {
        activeBranchFilter = activeBranchFilter == null ? "" : activeBranchFilter;
        searchQuery = searchQuery == null ? "" : searchQuery;
        if (!Double.isFinite(zoom) || zoom <= 0.0) {
            zoom = 1.0;
        }
        hoveredNodeRadiusPx = Math.max(4, hoveredNodeRadiusPx);
        focusedNodeRadiusPx = Math.max(4, focusedNodeRadiusPx);
    }

    public boolean hasSearchQuery() {
        return !searchQuery.isEmpty();
    }

    public boolean isAllBranchesActive() {
        return activeBranchFilter.isBlank() || "all".equalsIgnoreCase(activeBranchFilter);
    }

    public boolean isBranchActive(String branchId) {
        return branchId != null && !branchId.isBlank() && branchId.equalsIgnoreCase(activeBranchFilter);
    }

    /** Returns the node ID whose tooltip card should currently be displayed, or {@code null}. */
    public String activeTooltipNodeId() {
        if (resetConfirmOpen) {
            return null;
        }
        if (hoveredNodeId != null && !hoveredNodeId.isBlank()) {
            return hoveredNodeId;
        }
        if (showTooltipForFocused && focusedNodeId != null && !focusedNodeId.isBlank()) {
            return focusedNodeId;
        }
        return null;
    }

    public int activeTooltipAnchorX() {
        return (hoveredNodeId != null && !hoveredNodeId.isBlank()) ? hoveredNodeScreenX : focusedNodeScreenX;
    }

    public int activeTooltipAnchorY() {
        return (hoveredNodeId != null && !hoveredNodeId.isBlank()) ? hoveredNodeScreenY : focusedNodeScreenY;
    }

    public int activeTooltipAnchorRadius() {
        return (hoveredNodeId != null && !hoveredNodeId.isBlank()) ? hoveredNodeRadiusPx : focusedNodeRadiusPx;
    }

    public int zoomPercent() {
        return Math.max(1, (int) Math.round(zoom * 100.0));
    }

    public static Builder builder() {
        return new Builder();
    }

    public static final class Builder {
        private String activeBranchFilter = "";
        private String searchQuery = "";
        private boolean searchFocused;
        private int searchMatchCount = -1;
        private double zoom = 0.65;
        private boolean resetConfirmOpen;
        private String hoveredNodeId;
        private int hoveredNodeScreenX;
        private int hoveredNodeScreenY;
        private int hoveredNodeRadiusPx = 16;
        private String focusedNodeId;
        private int focusedNodeScreenX;
        private int focusedNodeScreenY;
        private int focusedNodeRadiusPx = 16;
        private boolean showTooltipForFocused = true;
        private boolean reducedMotion;
        private boolean vanillaFallbackAvailable = true;

        private Builder() {}

        public Builder activeBranchFilter(String activeBranchFilter) {
            this.activeBranchFilter = activeBranchFilter;
            return this;
        }

        public Builder searchQuery(String searchQuery) {
            this.searchQuery = searchQuery;
            return this;
        }

        public Builder searchFocused(boolean searchFocused) {
            this.searchFocused = searchFocused;
            return this;
        }

        public Builder searchMatchCount(int searchMatchCount) {
            this.searchMatchCount = searchMatchCount;
            return this;
        }

        public Builder zoom(double zoom) {
            this.zoom = zoom;
            return this;
        }

        public Builder resetConfirmOpen(boolean resetConfirmOpen) {
            this.resetConfirmOpen = resetConfirmOpen;
            return this;
        }

        public Builder hoveredNode(String nodeId, int screenX, int screenY, int radiusPx) {
            this.hoveredNodeId = nodeId;
            this.hoveredNodeScreenX = screenX;
            this.hoveredNodeScreenY = screenY;
            this.hoveredNodeRadiusPx = radiusPx;
            return this;
        }

        public Builder focusedNode(String nodeId, int screenX, int screenY, int radiusPx) {
            this.focusedNodeId = nodeId;
            this.focusedNodeScreenX = screenX;
            this.focusedNodeScreenY = screenY;
            this.focusedNodeRadiusPx = radiusPx;
            return this;
        }

        public Builder showTooltipForFocused(boolean showTooltipForFocused) {
            this.showTooltipForFocused = showTooltipForFocused;
            return this;
        }

        public Builder reducedMotion(boolean reducedMotion) {
            this.reducedMotion = reducedMotion;
            return this;
        }

        public Builder vanillaFallbackAvailable(boolean vanillaFallbackAvailable) {
            this.vanillaFallbackAvailable = vanillaFallbackAvailable;
            return this;
        }

        public HudRenderState build() {
            return new HudRenderState(
                    activeBranchFilter,
                    searchQuery,
                    searchFocused,
                    searchMatchCount,
                    zoom,
                    resetConfirmOpen,
                    hoveredNodeId,
                    hoveredNodeScreenX,
                    hoveredNodeScreenY,
                    hoveredNodeRadiusPx,
                    focusedNodeId,
                    focusedNodeScreenX,
                    focusedNodeScreenY,
                    focusedNodeRadiusPx,
                    showTooltipForFocused,
                    reducedMotion,
                    vanillaFallbackAvailable);
        }
    }
}
