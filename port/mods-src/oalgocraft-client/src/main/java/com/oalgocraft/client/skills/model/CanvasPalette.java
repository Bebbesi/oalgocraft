package com.oalgocraft.client.skills.model;

/**
 * Immutable backdrop color palette parsed from {@code constellation_meta.json#canvas.bg_palette}.
 */
public record CanvasPalette(
        String skyCenterHex,
        int skyCenterRgb,
        String skyEdgeHex,
        int skyEdgeRgb,
        String ringStrokeHex,
        int ringStrokeRgb,
        String meridianStrokeHex,
        int meridianStrokeRgb,
        String nexusGoldHex,
        int nexusGoldRgb,
        String bridgeStarlightHex,
        int bridgeStarlightRgb) {

    public static final CanvasPalette DEFAULT = new CanvasPalette(
            "#12192E", 0x12192E,
            "#080B14", 0x080B14,
            "#334466", 0x334466,
            "#445577", 0x445577,
            "#FFE8A3", 0xFFE8A3,
            "#E8F0FF", 0xE8F0FF);

    public int skyCenterArgb() {
        return 0xFF000000 | (skyCenterRgb & 0x00FFFFFF);
    }

    public int skyEdgeArgb() {
        return 0xFF000000 | (skyEdgeRgb & 0x00FFFFFF);
    }

    public int ringStrokeArgb() {
        return 0xFF000000 | (ringStrokeRgb & 0x00FFFFFF);
    }

    public int meridianStrokeArgb() {
        return 0xFF000000 | (meridianStrokeRgb & 0x00FFFFFF);
    }

    public int nexusGoldArgb() {
        return 0xFF000000 | (nexusGoldRgb & 0x00FFFFFF);
    }

    public int bridgeStarlightArgb() {
        return 0xFF000000 | (bridgeStarlightRgb & 0x00FFFFFF);
    }
}
