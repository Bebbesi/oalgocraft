package com.oalgocraft.client.skills.model;

/**
 * Immutable styled constellation edge connecting two nodes in canonical outward order.
 */
public record EdgeMeta(
        String from,
        String to,
        String style,
        String branch,
        String colorFromHex,
        int colorFromRgb,
        String colorToHex,
        int colorToRgb) {

    public static final String STYLE_NEXUS_RAY = "nexus_ray";
    public static final String STYLE_CONSTELLATION = "constellation";
    public static final String STYLE_BRIDGE_RING = "bridge_ring";

    public EdgeMeta {
        from = from == null ? "" : from;
        to = to == null ? "" : to;
        style = (style == null || style.isBlank()) ? STYLE_CONSTELLATION : style;
        branch = branch == null ? "" : branch;
        colorFromHex = colorFromHex == null ? "#FFFFFF" : colorFromHex;
        colorToHex = colorToHex == null ? "#FFFFFF" : colorToHex;
    }

    public int colorFromArgb() {
        return 0xFF000000 | (colorFromRgb & 0x00FFFFFF);
    }

    public int colorToArgb() {
        return 0xFF000000 | (colorToRgb & 0x00FFFFFF);
    }

    public boolean isNexusRay() {
        return STYLE_NEXUS_RAY.equalsIgnoreCase(style);
    }

    public boolean isBridgeRing() {
        return STYLE_BRIDGE_RING.equalsIgnoreCase(style);
    }

    public boolean isConstellation() {
        return STYLE_CONSTELLATION.equalsIgnoreCase(style);
    }

    public boolean connects(String nodeId) {
        if (nodeId == null) {
            return false;
        }
        return from.equals(nodeId) || to.equals(nodeId);
    }
}
