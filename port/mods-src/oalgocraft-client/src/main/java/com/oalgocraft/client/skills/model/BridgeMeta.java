package com.oalgocraft.client.skills.model;

/**
 * Immutable metadata for one of the 10 Outer Star-Ring cross-branch bridge nodes.
 */
public record BridgeMeta(
        String id,
        String slot,
        String branchA,
        String branchB,
        double angleDeg,
        int x,
        int y,
        String anchorANodeId,
        String anchorBNodeId,
        String colorAHex,
        int colorARgb,
        String colorBHex,
        int colorBRgb,
        String accentHex,
        int accentRgb,
        String icon) {

    public BridgeMeta {
        id = id == null ? "" : id;
        slot = slot == null ? "" : slot;
        branchA = branchA == null ? "" : branchA;
        branchB = branchB == null ? "" : branchB;
        anchorANodeId = anchorANodeId == null ? "" : anchorANodeId;
        anchorBNodeId = anchorBNodeId == null ? "" : anchorBNodeId;
        colorAHex = colorAHex == null ? "#E8F0FF" : colorAHex;
        colorBHex = colorBHex == null ? "#E8F0FF" : colorBHex;
        accentHex = accentHex == null ? "#E8F0FF" : accentHex;
        icon = icon == null ? "" : icon;
    }

    public boolean connectsBranch(String branchId) {
        if (branchId == null || branchId.isBlank()) {
            return false;
        }
        return branchA.equalsIgnoreCase(branchId) || branchB.equalsIgnoreCase(branchId);
    }

    public int colorAArgb() {
        return 0xFF000000 | (colorARgb & 0x00FFFFFF);
    }

    public int colorBArgb() {
        return 0xFF000000 | (colorBRgb & 0x00FFFFFF);
    }

    public int accentArgb() {
        return 0xFF000000 | (accentRgb & 0x00FFFFFF);
    }
}
