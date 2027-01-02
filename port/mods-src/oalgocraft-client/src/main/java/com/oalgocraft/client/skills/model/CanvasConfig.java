package com.oalgocraft.client.skills.model;

import java.util.List;

/**
 * Immutable canvas geometry, zoom limits, astrolabe ring radii, and palette settings.
 */
public record CanvasConfig(
        int centerX,
        int centerY,
        CanvasBounds bounds,
        List<Integer> astrolabeRings,
        int bridgeRingRadius,
        int meridianX,
        float defaultZoom,
        float minZoom,
        float maxZoom,
        CanvasPalette bgPalette) {

    public static final CanvasConfig DEFAULT = new CanvasConfig(
            0,
            0,
            CanvasBounds.EMPTY,
            List.of(108, 250, 392, 480),
            392,
            0,
            0.65f,
            0.35f,
            2.0f,
            CanvasPalette.DEFAULT);

    public CanvasConfig {
        bounds = bounds == null ? CanvasBounds.EMPTY : bounds;
        astrolabeRings = astrolabeRings == null ? List.of() : List.copyOf(astrolabeRings);
        bgPalette = bgPalette == null ? CanvasPalette.DEFAULT : bgPalette;
        if (minZoom <= 0.0f || !Float.isFinite(minZoom)) {
            minZoom = 0.35f;
        }
        if (maxZoom < minZoom || !Float.isFinite(maxZoom)) {
            maxZoom = Math.max(minZoom, 2.0f);
        }
        if (!Float.isFinite(defaultZoom) || defaultZoom <= 0.0f) {
            defaultZoom = 0.65f;
        }
        defaultZoom = Math.max(minZoom, Math.min(maxZoom, defaultZoom));
    }
}
