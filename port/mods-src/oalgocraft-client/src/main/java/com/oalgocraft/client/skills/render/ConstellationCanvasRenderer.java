package com.oalgocraft.client.skills.render;

import com.oalgocraft.client.skills.anim.EnergyPulseSystem;
import com.oalgocraft.client.skills.anim.NodeGlowClock;
import com.oalgocraft.client.skills.anim.SpringCamera;
import com.oalgocraft.client.skills.anim.StarfieldParallax;
import com.oalgocraft.client.skills.model.BranchMeta;
import com.oalgocraft.client.skills.model.BridgeMeta;
import com.oalgocraft.client.skills.model.CanvasPalette;
import com.oalgocraft.client.skills.model.ConstellationMeta;
import com.oalgocraft.client.skills.model.EdgeMeta;
import com.oalgocraft.client.skills.model.NodeMeta;
import com.oalgocraft.client.skills.model.SkillNodeState;
import com.oalgocraft.client.skills.model.SkillTier;
import com.oalgocraft.client.skills.model.SkillsStateSnapshot;
import com.oalgocraft.client.skills.model.TierMeta;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.resources.language.I18n;
import net.minecraft.resources.Identifier;
import net.minecraft.util.ARGB;

/**
 * Pure MC 26.4 {@link GuiGraphicsExtractor} Vulkan-safe constellation canvas renderer.
 *
 * <p>Renders all 7 layered visual passes back-to-front with zero OpenGL, GLFW,
 * {@code GlStateManager}, {@code RenderSystem}, {@code BufferBuilder}, or {@code Tesselator} calls:
 * <ol>
 *   <li>Deep celestial obsidian-indigo gradient backdrop ({@code #070914 -> #0D1226 -> #090B1A})
 *       with smooth radial edge vignette.</li>
 *   <li>Soft layered translucent nebula halos around all 10 branches in their W10 hex accents
 *       plus golden nexus core radiance.</li>
 *   <li>{@link StarfieldParallax} 3-layer twinkling starfield with foreground sparkle glints.</li>
 *   <li>Faint rotating astrolabe concentric rings, compass graduation ticks, central meridian,
 *       sector dividers, and outer star-ring bridge arcs.</li>
 *   <li>Constellation edges (dimmed locked, glowing frontier, vibrant unlocked) with curved
 *       outer bridge arcs, animated flowing energy pulses, and triggered edge surges.</li>
 *   <li>Subtle branch emblem labels when zoomed out ({@code zoom < 0.72}).</li>
 *   <li>Viewport frustum-culled 151 skill nodes: breathing halos ({@code AFFORDABLE}/{@code KEYSTONE}/
 *       {@code NEXUS}), search-match golden beacons, hover/focus highlight rings, W10 5-state
 *       {@code 48x48} frames + {@code 32x32} glyphs (with tinted gem-diamond fallback if absent),
 *       and unlock shockwaves + radial spark bursts on top.</li>
 * </ol>
 */
public final class ConstellationCanvasRenderer {
    public static final int BACKDROP_TOP_RGB = 0x070914;
    public static final int BACKDROP_MID_RGB = 0x0D1226;
    public static final int BACKDROP_BOTTOM_RGB = 0x090B1A;
    public static final int VIGNETTE_RGB = 0x03040A;
    public static final int LOCKED_SLATE_RGB = 0x354566;
    public static final int SEARCH_BEACON_GOLD_RGB = 0xFFD966;
    public static final int FOCUS_RING_RGB = 0x8BE9FD;
    public static final int MISSING_MOD_PIP_RGB = 0xE85D75;

    /** Zoom threshold below which faint branch emblem labels appear on the outer astrolabe ring. */
    public static final double BRANCH_LABEL_ZOOM_THRESHOLD = 0.72;

    private static final float MIN_FRAME_SCREEN_PX = 8.0f;
    private static final float MIN_ICON_SCREEN_PX = 5.0f;
    private static final float MIN_HIT_RADIUS_PX = 10.0f;
    private static final int BRIDGE_ARC_SUBDIVISIONS = 6;
    private static final float TWO_PI = (float) (Math.PI * 2.0);
    private static final float DEG_TO_RAD = (float) (Math.PI / 180.0);

    private final SkillTextureResolver textureResolver;

    private int lastRenderedNodeCount;
    private int lastCulledNodeCount;
    private int lastRenderedEdgeCount;
    private int lastCulledEdgeCount;

    public ConstellationCanvasRenderer() {
        this(new SkillTextureResolver());
    }

    public ConstellationCanvasRenderer(SkillTextureResolver textureResolver) {
        this.textureResolver = textureResolver != null ? textureResolver : new SkillTextureResolver();
    }

    /**
     * Synchronizes {@link StarfieldParallax} astrolabe rings and branch nebula positions/colors
     * with parsed {@code constellation_meta.json} data (call once on screen init/reload).
     */
    public static void syncStarfieldWithMeta(StarfieldParallax starfield, ConstellationMeta meta) {
        if (starfield == null || meta == null) {
            return;
        }
        List<Integer> rings = meta.canvas().astrolabeRings();
        if (!rings.isEmpty()) {
            float[] radii = new float[rings.size()];
            for (int i = 0; i < rings.size(); i++) {
                radii[i] = rings.get(i);
            }
            starfield.configureRingRadii(radii);
        }

        List<BranchMeta> branches = meta.branches();
        if (!branches.isEmpty()) {
            List<StarfieldParallax.NebulaSpec> specs = new ArrayList<>(branches.size());
            for (int i = 0; i < branches.size(); i++) {
                BranchMeta b = branches.get(i);
                float cx = (float) meta.branchCenterX(b.id());
                float cy = (float) meta.branchCenterY(b.id());
                float phase = i * (TWO_PI / Math.max(1, branches.size()));
                specs.add(new StarfieldParallax.NebulaSpec(
                        b.id(),
                        cx,
                        cy,
                        182.0f,
                        (float) b.angleDeg(),
                        b.accentRgb(),
                        b.nebulaRgb(),
                        phase,
                        0.15f));
            }
            starfield.configureNebulae(specs);
        }
    }

    /**
     * Renders the entire animated constellation canvas inside {@code context}'s viewport.
     */
    public void render(
            GuiGraphicsExtractor gui,
            Font font,
            ConstellationMeta meta,
            SkillsStateSnapshot snapshot,
            SpringCamera camera,
            StarfieldParallax starfield,
            EnergyPulseSystem pulses,
            NodeGlowClock clock,
            CanvasRenderContext context) {
        if (gui == null || camera == null || context == null) {
            return;
        }
        int vpX = context.viewportX();
        int vpY = context.viewportY();
        int vpW = context.viewportWidth();
        int vpH = context.viewportHeight();
        if (vpW <= 0 || vpH <= 0) {
            return;
        }

        ConstellationMeta safeMeta = meta != null ? meta : ConstellationMeta.EMPTY;
        SkillsStateSnapshot safeSnapshot = snapshot != null ? snapshot : SkillsStateSnapshot.EMPTY;
        float openFade = clock != null ? NodeGlowClock.clamp01(clock.getOpenFade()) : 1.0f;
        if (openFade <= 0.002f) {
            return;
        }

        lastRenderedNodeCount = 0;
        lastCulledNodeCount = 0;
        lastRenderedEdgeCount = 0;
        lastCulledEdgeCount = 0;

        gui.enableScissor(vpX, vpY, vpX + vpW, vpY + vpH);
        try {
            // 1. Deep celestial obsidian-indigo gradient backdrop + radial vignette.
            renderBackdropAndVignette(gui, vpX, vpY, vpW, vpH, openFade);

            // 2. Soft layered translucent branch nebulae + golden nexus ambient radiance.
            if (starfield != null) {
                renderBranchNebulae(gui, safeMeta, safeSnapshot, camera, starfield, context, vpX, vpY, vpW, vpH, openFade);
                // 3. Multi-layer twinkling stars with depth parallax.
                renderStarfield(gui, camera, starfield, vpX, vpY, vpW, vpH, openFade);
                // 4. Faint astrolabe concentric rings, ticks, meridian, sector spokes & outer star-ring bridge arcs.
                renderAstrolabeAndBridgeRing(gui, safeMeta, safeSnapshot, camera, starfield, context, vpX, vpY, vpW, vpH, openFade);
            }

            // 5. Constellation edges & animated flowing energy pulses + triggered edge surges.
            if (!safeMeta.isEmpty()) {
                renderEdgesAndPulses(gui, safeMeta, safeSnapshot, camera, pulses, clock, context, vpX, vpY, vpW, vpH, openFade);

                // 6. Subtle branch emblem labels when zoomed out (zoom < 0.72).
                if (font != null && shouldRenderBranchEmblemLabels(camera.getZoom())) {
                    renderBranchEmblemLabels(gui, font, safeMeta, camera, context, vpX, vpY, vpW, vpH, openFade);
                }

                // 7. All 151 nodes with viewport frustum culling, breathing halos, frames, icons & highlights.
                renderNodes(gui, safeMeta, safeSnapshot, camera, clock, context, vpX, vpY, vpW, vpH, openFade);
            }

            // 8. Unlock shockwaves & radial spark bursts layered cleanly on top of nodes.
            if (pulses != null && pulses.hasActiveEffects()) {
                renderShockwavesAndSparks(gui, camera, pulses, vpX, vpY, vpW, vpH, openFade);
            }
        } finally {
            gui.disableScissor();
        }
    }

    /**
     * Convenience backdrop-only render pass if a screen chooses to invoke backdrop rendering
     * from {@code extractBackground} separately.
     */
    public void renderBackdropOnly(
            GuiGraphicsExtractor gui,
            int vpX,
            int vpY,
            int vpW,
            int vpH,
            float openFade) {
        if (gui == null || vpW <= 0 || vpH <= 0) {
            return;
        }
        renderBackdropAndVignette(gui, vpX, vpY, vpW, vpH, NodeGlowClock.clamp01(openFade));
    }

    /** Releases cached texture lookups (call from {@code Screen.removed()}). */
    public void clearTextureCache() {
        textureResolver.clearCache();
    }

    public int getLastRenderedNodeCount() {
        return lastRenderedNodeCount;
    }

    public int getLastCulledNodeCount() {
        return lastCulledNodeCount;
    }

    public int getLastRenderedEdgeCount() {
        return lastRenderedEdgeCount;
    }

    public int getLastCulledEdgeCount() {
        return lastCulledEdgeCount;
    }

    // ---- Shared Pure Geometry, Frustum Culling & Hit-Testing Helpers ----

    /** Returns {@code true} when zoomed out enough to show subtle branch emblem labels ({@code zoom < 0.72}). */
    public static boolean shouldRenderBranchEmblemLabels(double zoom) {
        return Double.isFinite(zoom) && zoom < BRANCH_LABEL_ZOOM_THRESHOLD;
    }

    /** Computes the on-screen pixel width/height of a node's {@code 48x48} frame at {@code zoom}. */
    public static float nodeScreenFrameSize(ConstellationMeta meta, NodeMeta node, double zoom) {
        TierMeta tier = meta != null ? meta.tierMeta(node.tier()) : node.tier().defaultMeta();
        float safeZoom = (float) (Double.isFinite(zoom) && zoom > 0.0 ? zoom : SpringCamera.DEFAULT_ZOOM);
        return Math.max(MIN_FRAME_SCREEN_PX, tier.framePx() * safeZoom);
    }

    /** Computes the on-screen pixel width/height of a node's {@code 32x32} inner glyph at {@code zoom}. */
    public static float nodeScreenIconSize(ConstellationMeta meta, NodeMeta node, double zoom) {
        TierMeta tier = meta != null ? meta.tierMeta(node.tier()) : node.tier().defaultMeta();
        float safeZoom = (float) (Double.isFinite(zoom) && zoom > 0.0 ? zoom : SpringCamera.DEFAULT_ZOOM);
        return Math.max(MIN_ICON_SCREEN_PX, tier.iconPx() * safeZoom);
    }

    /** Returns the on-screen half-width radius of a node frame at {@code zoom}. */
    public static float nodeScreenRadius(ConstellationMeta meta, NodeMeta node, double zoom) {
        return nodeScreenFrameSize(meta, node, zoom) * 0.5f;
    }

    /**
     * Pure viewport frustum-culling predicate for a single node (including halo/beacon margin).
     */
    public static boolean isNodeVisible(
            ConstellationMeta meta,
            NodeMeta node,
            SpringCamera camera,
            int vpX,
            int vpY,
            int vpW,
            int vpH) {
        if (node == null || camera == null || vpW <= 0 || vpH <= 0) {
            return false;
        }
        double zoom = camera.getZoom();
        double sx = vpX + camera.worldToScreenX(node.x(), vpW);
        double sy = vpY + camera.worldToScreenY(node.y(), vpH);
        TierMeta tier = meta != null ? meta.tierMeta(node.tier()) : node.tier().defaultMeta();
        double halfSize = Math.max(MIN_FRAME_SCREEN_PX, tier.framePx() * zoom) * 0.5;
        double glowPad = (tier.glowRadius() + 12.0) * Math.max(0.5, zoom);
        double cullR = halfSize + glowPad;
        return sx + cullR >= vpX && sx - cullR <= vpX + vpW
                && sy + cullR >= vpY && sy - cullR <= vpY + vpH;
    }

    /** Hit-tests the constellation at screen coordinates {@code (mouseX, mouseY)} for a full viewport. */
    public static NodeMeta hitTestNode(
            ConstellationMeta meta,
            SpringCamera camera,
            double mouseX,
            double mouseY,
            int viewportWidth,
            int viewportHeight) {
        return hitTestNode(meta, camera, mouseX, mouseY, 0, 0, viewportWidth, viewportHeight);
    }

    /**
     * Hit-tests the constellation at screen coordinates {@code (mouseX, mouseY)} inside a bounded viewport,
     * picking the closest visible node within its screen hit radius.
     */
    public static NodeMeta hitTestNode(
            ConstellationMeta meta,
            SpringCamera camera,
            double mouseX,
            double mouseY,
            int vpX,
            int vpY,
            int vpW,
            int vpH) {
        if (meta == null || meta.isEmpty() || camera == null || vpW <= 0 || vpH <= 0) {
            return null;
        }
        if (mouseX < vpX || mouseX > vpX + vpW || mouseY < vpY || mouseY > vpY + vpH) {
            return null;
        }
        double zoom = camera.getZoom();
        NodeMeta best = null;
        double bestDistSq = Double.MAX_VALUE;
        List<NodeMeta> nodes = meta.nodeList();
        for (int i = 0; i < nodes.size(); i++) {
            NodeMeta node = nodes.get(i);
            double sx = vpX + camera.worldToScreenX(node.x(), vpW);
            double sy = vpY + camera.worldToScreenY(node.y(), vpH);
            double hitR = Math.max(MIN_HIT_RADIUS_PX, nodeScreenRadius(meta, node, zoom) + 2.5);
            double dx = mouseX - sx;
            double dy = mouseY - sy;
            double distSq = dx * dx + dy * dy;
            if (distSq <= hitR * hitR && distSq < bestDistSq) {
                bestDistSq = distSq;
                best = node;
            }
        }
        return best;
    }

    // ---- Pass 1: Obsidian-Indigo Gradient Backdrop & Radial Vignette ----

    private static void renderBackdropAndVignette(
            GuiGraphicsExtractor gui,
            int vpX,
            int vpY,
            int vpW,
            int vpH,
            float openFade) {
        int x1 = vpX + vpW;
        int y1 = vpY + vpH;
        int midY = vpY + (vpH / 2);

        float bgAlpha = 0.96f * openFade;
        int colTop = ConstellationDrawPrimitives.packArgb(BACKDROP_TOP_RGB, bgAlpha);
        int colMid = ConstellationDrawPrimitives.packArgb(BACKDROP_MID_RGB, bgAlpha);
        int colBot = ConstellationDrawPrimitives.packArgb(BACKDROP_BOTTOM_RGB, bgAlpha);

        if (midY > vpY) {
            gui.fillGradient(vpX, vpY, x1, midY, colTop, colMid);
        }
        if (y1 > midY) {
            gui.fillGradient(vpX, midY, x1, y1, colMid, colBot);
        }

        // Subtle radial vignette framing top, bottom, and side edges.
        int topBand = Math.max(12, Math.round(vpH * 0.20f));
        int botBand = Math.max(14, Math.round(vpH * 0.24f));
        int vigTop = ConstellationDrawPrimitives.packArgb(VIGNETTE_RGB, 0.52f * openFade);
        int vigBot = ConstellationDrawPrimitives.packArgb(VIGNETTE_RGB, 0.58f * openFade);
        int vigClear = VIGNETTE_RGB; // alpha 0

        gui.fillGradient(vpX, vpY, x1, Math.min(y1, vpY + topBand), vigTop, vigClear);
        gui.fillGradient(vpX, Math.max(vpY, y1 - botBand), x1, y1, vigClear, vigBot);

        int sideTotal = Math.max(16, Math.round(vpW * 0.13f));
        int strips = 4;
        for (int s = 0; s < strips; s++) {
            float t0 = (float) s / strips;
            float t1 = (float) (s + 1) / strips;
            float strength = (1.0f - (t0 + t1) * 0.5f);
            float stripAlpha = 0.36f * strength * strength * openFade;
            int col = ConstellationDrawPrimitives.packArgb(VIGNETTE_RGB, stripAlpha);
            if ((col >>> 24) <= 1) {
                continue;
            }
            int lx0 = vpX + Math.round(t0 * sideTotal);
            int lx1 = vpX + Math.round(t1 * sideTotal);
            if (lx1 > lx0) {
                gui.fill(lx0, vpY, lx1, y1, col);
            }
            int rx0 = x1 - Math.round(t1 * sideTotal);
            int rx1 = x1 - Math.round(t0 * sideTotal);
            if (rx1 > rx0) {
                gui.fill(rx0, vpY, rx1, y1, col);
            }
        }
    }

    // ---- Pass 2: Layered Translucent Branch Nebulae + Nexus Core Glow ----

    private static void renderBranchNebulae(
            GuiGraphicsExtractor gui,
            ConstellationMeta meta,
            SkillsStateSnapshot snapshot,
            SpringCamera camera,
            StarfieldParallax starfield,
            CanvasRenderContext context,
            int vpX,
            int vpY,
            int vpW,
            int vpH,
            float openFade) {
        double zoom = camera.getZoom();

        // Warm golden ambient glow behind origin_nexus (0, 0).
        float nexusSx = (float) (vpX + camera.worldToScreenX(meta.canvas().centerX(), vpW));
        float nexusSy = (float) (vpY + camera.worldToScreenY(meta.canvas().centerY(), vpH));
        float nexusR = (float) (132.0 * zoom);
        int nexusGold = meta.canvas().bgPalette().nexusGoldRgb();
        float nexusDim = context.hasBranchFilter() ? 0.55f : 1.0f;
        ConstellationDrawPrimitives.drawSoftDisk(
                gui, nexusSx, nexusSy, nexusR, nexusGold, 0.11f * openFade * nexusDim, 4, vpX, vpY, vpW, vpH);

        // 10 radial branch nebulae tinted in their W10 hex accents.
        int nebulaCount = starfield.getNebulaCount();
        for (int i = 0; i < nebulaCount; i++) {
            float sx = (float) (vpX + camera.worldToScreenX(starfield.getNebulaWorldX(i), vpW));
            float sy = (float) (vpY + camera.worldToScreenY(starfield.getNebulaWorldY(i), vpH));
            float screenR = (float) (starfield.getNebulaRadius(i) * zoom);
            if (sx + screenR < vpX || sx - screenR > vpX + vpW || sy + screenR < vpY || sy - screenR > vpY + vpH) {
                continue;
            }

            String branchId = starfield.getNebulaBranchId(i);
            float filterScale = context.isBranchHighlighted(branchId, meta)
                    ? (context.hasBranchFilter() ? 1.35f : 1.0f)
                    : 0.28f;
            int unlocked = snapshot.branchUnlockedCount(branchId);
            float progressBoost = 1.0f + 0.35f * Math.min(1.0f, unlocked / 14.0f);
            float baseAlpha = starfield.getNebulaAlpha(i) * openFade * filterScale * progressBoost;

            // Outer atmospheric deep nebula cloud + inner luminous accent core.
            ConstellationDrawPrimitives.drawSoftDisk(
                    gui, sx, sy, screenR, starfield.getNebulaRgb(i), baseAlpha * 0.95f, 4, vpX, vpY, vpW, vpH);
            ConstellationDrawPrimitives.drawSoftDisk(
                    gui, sx, sy, screenR * 0.62f, starfield.getNebulaAccentRgb(i), baseAlpha * 0.68f, 3, vpX, vpY, vpW, vpH);
        }
    }

    // ---- Pass 3: Multi-Layer Parallax Twinkling Starfield ----

    private static void renderStarfield(
            GuiGraphicsExtractor gui,
            SpringCamera camera,
            StarfieldParallax starfield,
            int vpX,
            int vpY,
            int vpW,
            int vpH,
            float openFade) {
        double camX = camera.getX();
        double camY = camera.getY();
        int count = starfield.getStarCount();
        int vpMaxX = vpX + vpW;
        int vpMaxY = vpY + vpH;

        for (int i = 0; i < count; i++) {
            float alpha = starfield.getStarAlpha(i) * openFade;
            if (alpha <= 0.02f) {
                continue;
            }
            int ix = vpX + Math.round(starfield.getStarScreenX(i, camX, vpW));
            int iy = vpY + Math.round(starfield.getStarScreenY(i, camY, vpH));
            int size = starfield.getStarSize(i);
            if (ix + size < vpX || ix >= vpMaxX || iy + size < vpY || iy >= vpMaxY) {
                continue;
            }
            int rgb = starfield.getStarRgb(i);
            int argb = ConstellationDrawPrimitives.packArgb(rgb, alpha);
            gui.fill(ix, iy, ix + size, iy + size, argb);

            // Subtle cross sparkle on bright foreground stars.
            if (starfield.getStarLayer(i) >= 2 && alpha > 0.56f && size >= 2) {
                int glintArgb = ConstellationDrawPrimitives.packArgb(rgb, alpha * 0.34f);
                gui.fill(ix - 1, iy, ix, iy + size, glintArgb);
                gui.fill(ix + size, iy, ix + size + 1, iy + size, glintArgb);
                gui.fill(ix, iy - 1, ix + size, iy, glintArgb);
                gui.fill(ix, iy + size, ix + size, iy + size + 1, glintArgb);
            }
        }
    }

    // ---- Pass 4: Astrolabe Concentric Rings, Compass Ticks, Meridian & Bridge Star-Ring Arcs ----

    private static void renderAstrolabeAndBridgeRing(
            GuiGraphicsExtractor gui,
            ConstellationMeta meta,
            SkillsStateSnapshot snapshot,
            SpringCamera camera,
            StarfieldParallax starfield,
            CanvasRenderContext context,
            int vpX,
            int vpY,
            int vpW,
            int vpH,
            float openFade) {
        double zoom = camera.getZoom();
        float centerSx = (float) (vpX + camera.worldToScreenX(meta.canvas().centerX(), vpW));
        float centerSy = (float) (vpY + camera.worldToScreenY(meta.canvas().centerY(), vpH));
        CanvasPalette palette = meta.canvas().bgPalette();
        float filterDim = context.isFilterActive() ? 0.65f : 1.0f;

        // Subtle central celestial meridian separating Combat (left) and Industry (right).
        float meridianSx = (float) (vpX + camera.worldToScreenX(meta.canvas().meridianX(), vpW));
        if (meridianSx >= vpX - 4 && meridianSx <= vpX + vpW + 4) {
            float topSy = (float) (vpY + camera.worldToScreenY(-505.0, vpH));
            float botSy = (float) (vpY + camera.worldToScreenY(505.0, vpH));
            int merColEdge = ConstellationDrawPrimitives.packArgb(palette.meridianStrokeRgb(), 0.03f * openFade * filterDim);
            int merColMid = ConstellationDrawPrimitives.packArgb(palette.meridianStrokeRgb(), 0.16f * openFade * filterDim);
            ConstellationDrawPrimitives.drawSegment(gui, meridianSx, topSy, meridianSx, centerSy, 1.0f, merColEdge, merColMid);
            ConstellationDrawPrimitives.drawSegment(gui, meridianSx, centerSy, meridianSx, botSy, 1.0f, merColMid, merColEdge);
        }

        // Faint 10-sector radial astrolabe spokes between inner and outer rings.
        List<BranchMeta> branches = meta.branches();
        if (!branches.isEmpty()) {
            float innerR = (float) (108.0 * zoom);
            float outerR = (float) (480.0 * zoom);
            int spokeInner = ConstellationDrawPrimitives.packArgb(palette.ringStrokeRgb(), 0.09f * openFade * filterDim);
            int spokeOuter = ConstellationDrawPrimitives.packArgb(palette.ringStrokeRgb(), 0.04f * openFade * filterDim);
            int vpMaxX = vpX + vpW;
            int vpMaxY = vpY + vpH;
            for (int i = 0; i < branches.size(); i++) {
                BranchMeta b = branches.get(i);
                float boundaryRad = (float) ((b.angleDeg() + b.wedgeHalfDeg()) * DEG_TO_RAD);
                float cos = (float) Math.cos(boundaryRad);
                float sin = (float) Math.sin(boundaryRad);
                float x0 = centerSx + cos * innerR;
                float y0 = centerSy + sin * innerR;
                float x1 = centerSx + cos * outerR;
                float y1 = centerSy + sin * outerR;
                if (ConstellationDrawPrimitives.segmentIntersectsViewport(x0, y0, x1, y1, 2.0f, vpX, vpY, vpMaxX, vpMaxY)) {
                    ConstellationDrawPrimitives.drawSegment(gui, x0, y0, x1, y1, 1.0f, spokeInner, spokeOuter);
                }
            }
        }

        // Concentric astrolabe rings + rotating graduation ticks.
        int ringCount = starfield.getRingCount();
        int vpMaxX = vpX + vpW;
        int vpMaxY = vpY + vpH;
        for (int i = 0; i < ringCount; i++) {
            float screenR = (float) (starfield.getRingRadius(i) * zoom);
            if (screenR < 8.0f) {
                continue;
            }
            int segs = ConstellationDrawPrimitives.adaptiveRingSegments(screenR, 40, 144);
            int ringArgb = starfield.getRingArgb(i, openFade * filterDim);
            float ringThickness = Math.max(0.85f, Math.min(1.6f, (float) (1.15 * zoom)));
            ConstellationDrawPrimitives.drawRing(gui, centerSx, centerSy, screenR, ringThickness, segs, ringArgb, vpX, vpY, vpW, vpH);

            // Compass graduation ticks rotating slowly with StarfieldParallax.
            int ticks = starfield.getRingTickCount(i);
            if (ticks > 0 && screenR > 28.0f) {
                float baseAngle = starfield.getRingAngle(i);
                float tickLen = Math.max(2.5f, Math.min(7.0f, (float) (5.5 * zoom)));
                int tickArgb = ConstellationDrawPrimitives.packArgb(
                        starfield.getRingRgb(i), starfield.getRingAlpha(i) * 1.15f * openFade * filterDim);
                float angleStep = TWO_PI / ticks;
                for (int t = 0; t < ticks; t++) {
                    float a = baseAngle + t * angleStep;
                    float cos = (float) Math.cos(a);
                    float sin = (float) Math.sin(a);
                    float tx0 = centerSx + cos * (screenR - tickLen * 0.45f);
                    float ty0 = centerSy + sin * (screenR - tickLen * 0.45f);
                    float tx1 = centerSx + cos * (screenR + tickLen * 0.55f);
                    float ty1 = centerSy + sin * (screenR + tickLen * 0.55f);
                    if (ConstellationDrawPrimitives.segmentIntersectsViewport(tx0, ty0, tx1, ty1, 2.0f, vpX, vpY, vpMaxX, vpMaxY)) {
                        ConstellationDrawPrimitives.drawSegment(gui, tx0, ty0, tx1, ty1, 1.0f, tickArgb, tickArgb);
                    }
                }
            }
        }

        // Outer star-ring decorative bridge arcs linking consecutive bridge sectors along bridgeRingRadius.
        List<BridgeMeta> bridges = meta.bridges();
        float bridgeRingR = (float) (meta.canvas().bridgeRingRadius() * zoom);
        if (!bridges.isEmpty() && bridgeRingR >= 24.0f) {
            float arcHalfSpan = 14.0f * DEG_TO_RAD;
            float arcWidth = Math.max(1.0f, Math.min(2.2f, (float) (1.45 * zoom)));
            for (int i = 0; i < bridges.size(); i++) {
                BridgeMeta bridge = bridges.get(i);
                SkillNodeState bridgeState = snapshot.stateOf(bridge.id());
                float bridgeAlpha;
                if (bridgeState.isUnlocked()) {
                    bridgeAlpha = 0.44f;
                } else if (bridgeState.isFrontier()) {
                    bridgeAlpha = 0.28f;
                } else {
                    bridgeAlpha = 0.13f;
                }
                if (context.hasBranchFilter()
                        && !context.isBranchHighlighted(bridge.branchA(), meta)
                        && !context.isBranchHighlighted(bridge.branchB(), meta)) {
                    bridgeAlpha *= 0.30f;
                }
                float centerRad = (float) (bridge.angleDeg() * DEG_TO_RAD);
                ConstellationDrawPrimitives.drawArc(
                        gui,
                        centerSx,
                        centerSy,
                        bridgeRingR,
                        centerRad - arcHalfSpan,
                        centerRad + arcHalfSpan,
                        arcWidth,
                        8,
                        bridge.colorARgb(),
                        bridge.colorBRgb(),
                        bridgeAlpha * openFade,
                        vpX,
                        vpY,
                        vpW,
                        vpH);
            }
        }
    }

    // ---- Pass 5: Constellation Edges, Curved Bridge Arcs & Flowing Energy Pulses ----

    private void renderEdgesAndPulses(
            GuiGraphicsExtractor gui,
            ConstellationMeta meta,
            SkillsStateSnapshot snapshot,
            SpringCamera camera,
            EnergyPulseSystem pulses,
            NodeGlowClock clock,
            CanvasRenderContext context,
            int vpX,
            int vpY,
            int vpW,
            int vpH,
            float openFade) {
        List<EdgeMeta> edges = meta.edges();
        double zoom = camera.getZoom();
        int vpMaxX = vpX + vpW;
        int vpMaxY = vpY + vpH;
        float affordableBreath = clock != null ? clock.getAffordableBreath() : 0.75f;
        boolean filterActive = context.isFilterActive();

        for (int i = 0; i < edges.size(); i++) {
            EdgeMeta edge = edges.get(i);
            NodeMeta fromNode = meta.nodeOrNull(edge.from());
            NodeMeta toNode = meta.nodeOrNull(edge.to());
            if (fromNode == null || toNode == null) {
                continue;
            }

            float sx0 = (float) (vpX + camera.worldToScreenX(fromNode.x(), vpW));
            float sy0 = (float) (vpY + camera.worldToScreenY(fromNode.y(), vpH));
            float sx1 = (float) (vpX + camera.worldToScreenX(toNode.x(), vpW));
            float sy1 = (float) (vpY + camera.worldToScreenY(toNode.y(), vpH));

            boolean bridgeArc = edge.isBridgeRing();
            float cullPad = bridgeArc ? (float) (18.0 * Math.max(0.6, zoom)) : 10.0f;
            if (!ConstellationDrawPrimitives.segmentIntersectsViewport(sx0, sy0, sx1, sy1, cullPad, vpX, vpY, vpMaxX, vpMaxY)) {
                lastCulledEdgeCount++;
                continue;
            }
            lastRenderedEdgeCount++;

            SkillNodeState fromState = snapshot.stateOf(edge.from());
            SkillNodeState toState = snapshot.stateOf(edge.to());
            boolean bothUnlocked = fromState.isUnlocked() && toState.isUnlocked();
            boolean frontierAffordable = !bothUnlocked && ((fromState.isUnlocked() && toState.isAffordable())
                    || (toState.isUnlocked() && fromState.isAffordable()));
            boolean frontierAvailable = !bothUnlocked && !frontierAffordable
                    && ((fromState.isUnlocked() && toState.isFrontier())
                    || (toState.isUnlocked() && fromState.isFrontier()));

            boolean hoveredIncident = context.isHovered(edge.from()) || context.isHovered(edge.to())
                    || context.isFocused(edge.from()) || context.isFocused(edge.to());

            float filterScale = 1.0f;
            if (filterActive) {
                boolean fromMatch = context.isNodeMatched(edge.from());
                boolean toMatch = context.isNodeMatched(edge.to());
                if (!fromMatch && !toMatch) {
                    filterScale = 0.22f;
                } else if (!fromMatch || !toMatch) {
                    filterScale = 0.55f;
                }
            }

            int rgbFrom;
            int rgbTo;
            float alpha;
            float coreWidth;
            float glowWidth;
            float glowRatio;
            EnergyPulseSystem.EdgeFlowKind flowKind = null;

            if (bothUnlocked) {
                rgbFrom = ConstellationDrawPrimitives.brightenRgb(edge.colorFromRgb(), 0.14f);
                rgbTo = ConstellationDrawPrimitives.brightenRgb(edge.colorToRgb(), 0.14f);
                alpha = 0.90f;
                coreWidth = clamp((float) (2.35 * zoom), 1.35f, 4.2f);
                glowWidth = coreWidth + clamp((float) (3.2 * zoom), 2.0f, 6.0f);
                glowRatio = 0.28f;
                flowKind = bridgeArc ? EnergyPulseSystem.EdgeFlowKind.BRIDGE_RING : EnergyPulseSystem.EdgeFlowKind.UNLOCKED;
            } else if (frontierAffordable) {
                rgbFrom = edge.colorFromRgb();
                rgbTo = ConstellationDrawPrimitives.blendRgb(edge.colorToRgb(), 0xFFF4D0, 0.22f * affordableBreath);
                alpha = 0.56f + 0.18f * affordableBreath;
                coreWidth = clamp((float) (1.90 * zoom), 1.15f, 3.4f);
                glowWidth = coreWidth + clamp((float) (2.6 * zoom), 1.6f, 4.8f);
                glowRatio = 0.24f;
                flowKind = EnergyPulseSystem.EdgeFlowKind.FRONTIER;
            } else if (frontierAvailable) {
                rgbFrom = ConstellationDrawPrimitives.blendRgb(LOCKED_SLATE_RGB, edge.colorFromRgb(), 0.65f);
                rgbTo = ConstellationDrawPrimitives.blendRgb(LOCKED_SLATE_RGB, edge.colorToRgb(), 0.65f);
                alpha = 0.44f;
                coreWidth = clamp((float) (1.55 * zoom), 1.0f, 2.8f);
                glowWidth = coreWidth + 1.8f;
                glowRatio = 0.16f;
                flowKind = EnergyPulseSystem.EdgeFlowKind.FRONTIER;
            } else {
                rgbFrom = ConstellationDrawPrimitives.blendRgb(LOCKED_SLATE_RGB, edge.colorFromRgb(), 0.28f);
                rgbTo = ConstellationDrawPrimitives.blendRgb(LOCKED_SLATE_RGB, edge.colorToRgb(), 0.28f);
                alpha = (fromState.isExcluded() || toState.isExcluded()) ? 0.12f : 0.22f;
                coreWidth = clamp((float) (1.15 * zoom), 0.85f, 2.0f);
                glowWidth = 0.0f;
                glowRatio = 0.0f;
            }

            if (hoveredIncident) {
                alpha = Math.min(1.0f, alpha + 0.26f);
                coreWidth += 0.45f;
                if (glowWidth <= coreWidth) {
                    glowWidth = coreWidth + 2.2f;
                    glowRatio = 0.20f;
                }
            }

            float finalAlpha = alpha * openFade * filterScale;
            if (bridgeArc) {
                drawBridgeEdgeCurve(
                        gui, camera, fromNode, toNode, rgbFrom, rgbTo, finalAlpha,
                        coreWidth, glowWidth, glowRatio, vpX, vpY, vpW, vpH);
            } else {
                int argbFrom = ConstellationDrawPrimitives.packArgb(rgbFrom, finalAlpha);
                int argbTo = ConstellationDrawPrimitives.packArgb(rgbTo, finalAlpha);
                if (glowWidth > coreWidth) {
                    ConstellationDrawPrimitives.drawGlowingSegment(
                            gui, sx0, sy0, sx1, sy1, coreWidth, glowWidth, argbFrom, argbTo, glowRatio);
                } else {
                    ConstellationDrawPrimitives.drawSegment(gui, sx0, sy0, sx1, sy1, coreWidth, argbFrom, argbTo);
                }
            }

            // Animated flowing energy pulses along active unlocked & frontier edges.
            if (pulses != null && flowKind != null && finalAlpha > 0.08f) {
                renderEdgePulses(
                        gui, camera, pulses, i, fromNode, toNode, edge, bridgeArc,
                        flowKind, openFade * filterScale, vpX, vpY, vpW, vpH);
            }
        }

        // Triggered high-energy unlock edge surges from EnergyPulseSystem.
        if (pulses != null && pulses.getActiveEdgeSurgeCount() > 0) {
            int cap = pulses.getEdgeSurgeCapacity();
            float surgeRadius = clamp((float) (5.2 * zoom), 2.5f, 9.5f);
            for (int slot = 0; slot < cap; slot++) {
                if (!pulses.isEdgeSurgeActive(slot)) {
                    continue;
                }
                float sx = (float) (vpX + camera.worldToScreenX(pulses.getEdgeSurgeX(slot), vpW));
                float sy = (float) (vpY + camera.worldToScreenY(pulses.getEdgeSurgeY(slot), vpH));
                if (sx + surgeRadius * 2 < vpX || sx - surgeRadius * 2 > vpMaxX
                        || sy + surgeRadius * 2 < vpY || sy - surgeRadius * 2 > vpMaxY) {
                    continue;
                }
                float alpha = pulses.getEdgeSurgeAlpha(slot) * openFade;
                int rgb = pulses.getEdgeSurgeRgb(slot);
                ConstellationDrawPrimitives.drawSoftDisk(
                        gui, sx, sy, surgeRadius * 2.1f, rgb, alpha * 0.55f, 2, vpX, vpY, vpW, vpH);
                ConstellationDrawPrimitives.drawDiamond(
                        gui, sx, sy, surgeRadius * 0.65f,
                        ConstellationDrawPrimitives.packArgb(0xFFFFFF, alpha),
                        ConstellationDrawPrimitives.packArgb(rgb, alpha * 0.85f));
            }
        }
    }

    private static void drawBridgeEdgeCurve(
            GuiGraphicsExtractor gui,
            SpringCamera camera,
            NodeMeta fromNode,
            NodeMeta toNode,
            int rgbFrom,
            int rgbTo,
            float alpha,
            float coreWidth,
            float glowWidth,
            float glowRatio,
            int vpX,
            int vpY,
            int vpW,
            int vpH) {
        float prevSx = (float) (vpX + camera.worldToScreenX(fromNode.x(), vpW));
        float prevSy = (float) (vpY + camera.worldToScreenY(fromNode.y(), vpH));
        for (int s = 1; s <= BRIDGE_ARC_SUBDIVISIONS; s++) {
            float t0 = (float) (s - 1) / BRIDGE_ARC_SUBDIVISIONS;
            float t1 = (float) s / BRIDGE_ARC_SUBDIVISIONS;
            float wx = EnergyPulseSystem.evaluateEdgeX(fromNode.x(), fromNode.y(), toNode.x(), toNode.y(), t1, true);
            float wy = EnergyPulseSystem.evaluateEdgeY(fromNode.x(), fromNode.y(), toNode.x(), toNode.y(), t1, true);
            float nextSx = (float) (vpX + camera.worldToScreenX(wx, vpW));
            float nextSy = (float) (vpY + camera.worldToScreenY(wy, vpH));

            int c0 = ConstellationDrawPrimitives.packArgb(ConstellationDrawPrimitives.blendRgb(rgbFrom, rgbTo, t0), alpha);
            int c1 = ConstellationDrawPrimitives.packArgb(ConstellationDrawPrimitives.blendRgb(rgbFrom, rgbTo, t1), alpha);
            if (glowWidth > coreWidth) {
                ConstellationDrawPrimitives.drawGlowingSegment(
                        gui, prevSx, prevSy, nextSx, nextSy, coreWidth, glowWidth, c0, c1, glowRatio);
            } else {
                ConstellationDrawPrimitives.drawSegment(gui, prevSx, prevSy, nextSx, nextSy, coreWidth, c0, c1);
            }
            prevSx = nextSx;
            prevSy = nextSy;
        }
    }

    private static void renderEdgePulses(
            GuiGraphicsExtractor gui,
            SpringCamera camera,
            EnergyPulseSystem pulses,
            int edgeIndex,
            NodeMeta fromNode,
            NodeMeta toNode,
            EdgeMeta edge,
            boolean bridgeArc,
            EnergyPulseSystem.EdgeFlowKind flowKind,
            float alphaMultiplier,
            int vpX,
            int vpY,
            int vpW,
            int vpH) {
        // Ensure pulses travel strictly outward away from origin_nexus (0, 0).
        boolean outward = EnergyPulseSystem.isOutwardDirection(fromNode.x(), fromNode.y(), toNode.x(), toNode.y());
        float ax = outward ? fromNode.x() : toNode.x();
        float ay = outward ? fromNode.y() : toNode.y();
        float bx = outward ? toNode.x() : fromNode.x();
        float by = outward ? toNode.y() : fromNode.y();
        int cStart = outward ? edge.colorFromRgb() : edge.colorToRgb();
        int cEnd = outward ? edge.colorToRgb() : edge.colorFromRgb();

        float tPrimary = pulses.sampleEdgePulseT(edgeIndex, flowKind);
        drawSingleEdgePulse(gui, camera, pulses, ax, ay, bx, by, cStart, cEnd, bridgeArc, flowKind, tPrimary, alphaMultiplier, vpX, vpY, vpW, vpH);

        if (flowKind != EnergyPulseSystem.EdgeFlowKind.FRONTIER) {
            float tSecondary = pulses.sampleEdgePulseSecondaryT(edgeIndex, flowKind);
            if (tSecondary >= 0.0f) {
                drawSingleEdgePulse(gui, camera, pulses, ax, ay, bx, by, cStart, cEnd, bridgeArc, flowKind, tSecondary, alphaMultiplier * 0.78f, vpX, vpY, vpW, vpH);
            }
        }
    }

    private static void drawSingleEdgePulse(
            GuiGraphicsExtractor gui,
            SpringCamera camera,
            EnergyPulseSystem pulses,
            float ax,
            float ay,
            float bx,
            float by,
            int cStart,
            int cEnd,
            boolean bridgeArc,
            EnergyPulseSystem.EdgeFlowKind flowKind,
            float t,
            float alphaMultiplier,
            int vpX,
            int vpY,
            int vpW,
            int vpH) {
        float pulseAlpha = pulses.sampleEdgePulseAlpha(t, flowKind) * alphaMultiplier;
        if (pulseAlpha <= 0.03f) {
            return;
        }
        double zoom = camera.getZoom();
        float wx = EnergyPulseSystem.evaluateEdgeX(ax, ay, bx, by, t, bridgeArc);
        float wy = EnergyPulseSystem.evaluateEdgeY(ax, ay, bx, by, t, bridgeArc);
        float sx = (float) (vpX + camera.worldToScreenX(wx, vpW));
        float sy = (float) (vpY + camera.worldToScreenY(wy, vpH));

        float orbRadius = clamp((float) (4.6 * zoom), 2.2f, 7.5f);
        if (sx + orbRadius * 2 < vpX || sx - orbRadius * 2 > vpX + vpW
                || sy + orbRadius * 2 < vpY || sy - orbRadius * 2 > vpY + vpH) {
            return;
        }

        int pulseRgb = ConstellationDrawPrimitives.blendRgb(cStart, cEnd, t);
        // Comet tail slightly behind t.
        float tailT = Math.max(0.0f, t - 0.14f);
        if (t - tailT > 0.02f) {
            float twx = EnergyPulseSystem.evaluateEdgeX(ax, ay, bx, by, tailT, bridgeArc);
            float twy = EnergyPulseSystem.evaluateEdgeY(ax, ay, bx, by, tailT, bridgeArc);
            float tsx = (float) (vpX + camera.worldToScreenX(twx, vpW));
            float tsy = (float) (vpY + camera.worldToScreenY(twy, vpH));
            ConstellationDrawPrimitives.drawSegment(
                    gui,
                    tsx,
                    tsy,
                    sx,
                    sy,
                    clamp((float) (2.6 * zoom), 1.4f, 4.4f),
                    ConstellationDrawPrimitives.packArgb(pulseRgb, 0.0f),
                    ConstellationDrawPrimitives.packArgb(ConstellationDrawPrimitives.brightenRgb(pulseRgb, 0.35f), pulseAlpha * 0.72f));
        }

        // Luminous halo + crisp starlight core diamond.
        ConstellationDrawPrimitives.drawSoftDisk(
                gui, sx, sy, orbRadius * 1.65f, pulseRgb, pulseAlpha * 0.42f, 2, vpX, vpY, vpW, vpH);
        ConstellationDrawPrimitives.drawDiamond(
                gui,
                sx,
                sy,
                orbRadius * 0.56f,
                ConstellationDrawPrimitives.packArgb(0xFFFFFF, pulseAlpha),
                ConstellationDrawPrimitives.packArgb(pulseRgb, pulseAlpha * 0.85f));
    }

    // ---- Pass 6: Subtle Branch Emblem Labels When Zoomed Out (zoom < 0.72) ----

    private void renderBranchEmblemLabels(
            GuiGraphicsExtractor gui,
            Font font,
            ConstellationMeta meta,
            SpringCamera camera,
            CanvasRenderContext context,
            int vpX,
            int vpY,
            int vpW,
            int vpH,
            float openFade) {
        double zoom = camera.getZoom();
        // Smooth fade-in as zoom drops from 0.72 -> 0.58.
        float zoomFade = NodeGlowClock.clamp01((float) ((BRANCH_LABEL_ZOOM_THRESHOLD - zoom) / 0.14));
        float baseAlpha = (0.28f + 0.54f * zoomFade) * openFade;
        if (baseAlpha <= 0.03f) {
            return;
        }

        List<BranchMeta> branches = meta.branches();
        int vpMaxX = vpX + vpW;
        int vpMaxY = vpY + vpH;
        for (int i = 0; i < branches.size(); i++) {
            BranchMeta branch = branches.get(i);
            float sx = (float) (vpX + camera.worldToScreenX(branch.labelAnchorX(), vpW));
            float sy = (float) (vpY + camera.worldToScreenY(branch.labelAnchorY(), vpH));
            if (sx + 72 < vpX || sx - 72 > vpMaxX || sy + 24 < vpY || sy - 24 > vpMaxY) {
                continue;
            }

            boolean highlighted = context.isBranchHighlighted(branch.id(), meta);
            float alpha = baseAlpha * (highlighted ? 1.0f : 0.25f);
            if (alpha <= 0.03f) {
                continue;
            }

            String label = resolveLocalized(branch.shortKey(), branch.constellationName().isEmpty() ? branch.id() : branch.constellationName());
            int textW = font.width(label);
            int iconSize = 10;
            int gap = 4;
            int totalW = iconSize + gap + textW;
            int startX = Math.round(sx - totalW * 0.5f);
            int centerY = Math.round(sy);

            // Subtle dark starlight pill behind emblem + label for effortless contrast.
            int pillBg = ConstellationDrawPrimitives.packArgb(0x090D1C, alpha * 0.56f);
            int pillBorder = ConstellationDrawPrimitives.packArgb(branch.accentRgb(), alpha * 0.34f);
            int px0 = startX - 5;
            int py0 = centerY - 7;
            int pillW = totalW + 10;
            int pillH = 14;
            gui.fill(px0, py0, px0 + pillW, py0 + pillH, pillBg);
            gui.outline(px0, py0, pillW, pillH, pillBorder);

            Identifier emblemId = textureResolver.resolveBranchEmblem(branch);
            if (emblemId != null) {
                gui.blit(
                        GuiPipeline.TEXTURED,
                        emblemId,
                        startX,
                        centerY - iconSize / 2,
                        0.0f,
                        0.0f,
                        iconSize,
                        iconSize,
                        32,
                        32,
                        32,
                        32,
                        ARGB.white(alpha));
            } else {
                ConstellationDrawPrimitives.drawDiamond(
                        gui,
                        startX + iconSize * 0.5f,
                        centerY,
                        4.2f,
                        ConstellationDrawPrimitives.packArgb(branch.accentRgb(), alpha),
                        ConstellationDrawPrimitives.packArgb(0xFFFFFF, alpha * 0.55f));
            }

            int titleArgb = ConstellationDrawPrimitives.packArgb(
                    ConstellationDrawPrimitives.brightenRgb(branch.accentRgb(), 0.32f), alpha);
            gui.text(font, label, startX + iconSize + gap, centerY - 4, titleArgb, false);

            // Subtle Latin constellation subtitle beneath when room allows.
            if (!branch.constellationName().isBlank() && !branch.constellationName().equalsIgnoreCase(label)) {
                int subArgb = ConstellationDrawPrimitives.packArgb(0xAAB8D4, alpha * 0.58f);
                gui.centeredText(font, branch.constellationName(), Math.round(sx), centerY + 8, subArgb);
            }
        }
    }

    // ---- Pass 7: Frustum-Culled 151 Nodes (Halos, Beacons, Highlights, 48x48 Frames & 32x32 Icons) ----

    private void renderNodes(
            GuiGraphicsExtractor gui,
            ConstellationMeta meta,
            SkillsStateSnapshot snapshot,
            SpringCamera camera,
            NodeGlowClock clock,
            CanvasRenderContext context,
            int vpX,
            int vpY,
            int vpW,
            int vpH,
            float openFade) {
        List<NodeMeta> nodes = meta.nodeList();
        double zoom = camera.getZoom();
        boolean filterActive = context.isFilterActive();
        float affordableBreath = clock != null ? clock.getAffordableBreath() : 0.75f;
        float keystoneBreath = clock != null ? clock.getKeystoneBreath() : 0.75f;
        float nexusBreath = clock != null ? clock.getNexusBreath() : 0.80f;
        float searchPulse = clock != null ? clock.getSearchBeaconPulse() : 0.85f;

        for (int i = 0; i < nodes.size(); i++) {
            NodeMeta node = nodes.get(i);
            if (!isNodeVisible(meta, node, camera, vpX, vpY, vpW, vpH)) {
                lastCulledNodeCount++;
                continue;
            }
            lastRenderedNodeCount++;

            float sx = (float) (vpX + camera.worldToScreenX(node.x(), vpW));
            float sy = (float) (vpY + camera.worldToScreenY(node.y(), vpH));
            TierMeta tierMeta = meta.tierMeta(node.tier());
            float frameSize = nodeScreenFrameSize(meta, node, zoom);
            float iconSize = nodeScreenIconSize(meta, node, zoom);
            float frameRadius = frameSize * 0.5f;

            SkillNodeState state = snapshot.stateOf(node.id());
            boolean modMissing = snapshot.isModMissing(node.id());
            boolean matched = context.isNodeMatched(node.id());
            boolean searchMatch = context.isSearchMatch(node.id());
            float filterAlpha = (filterActive && !matched) ? 0.24f : 1.0f;
            float nodeAlpha = openFade * filterAlpha;

            int accentRgb = node.accentRgb();
            int auraSegments = ConstellationDrawPrimitives.adaptiveRingSegments(frameRadius + 6.0f, 18, 36);

            // 7a. Animated breathing halo on AFFORDABLE, KEYSTONE, and NEXUS nodes (+ calm glow on UNLOCKED).
            renderNodeBreathingHalo(
                    gui, node, tierMeta, state, sx, sy, frameRadius, (float) zoom,
                    affordableBreath, keystoneBreath, nexusBreath, nodeAlpha, auraSegments, vpX, vpY, vpW, vpH);

            // 7b. Golden search-match beacon ring when search query matches this node.
            if (searchMatch) {
                float beaconR = frameRadius + clamp((float) (4.5 * zoom), 2.5f, 8.0f) + 3.5f * searchPulse;
                float beaconAlpha = (0.55f + 0.42f * searchPulse) * openFade;
                ConstellationDrawPrimitives.drawAuraRing(
                        gui, sx, sy, beaconR,
                        clamp((float) (2.0 * zoom), 1.2f, 3.2f),
                        clamp((float) (5.0 * zoom), 3.0f, 8.0f),
                        SEARCH_BEACON_GOLD_RGB, beaconAlpha, auraSegments, vpX, vpY, vpW, vpH);
                // Secondary expanding golden radar pulse.
                float outerBeaconR = frameRadius + clamp((float) (7.0 * zoom), 4.0f, 12.0f) + 7.5f * searchPulse;
                float outerAlpha = (1.0f - searchPulse) * 0.45f * openFade;
                if (outerAlpha > 0.03f) {
                    ConstellationDrawPrimitives.drawRing(
                            gui, sx, sy, outerBeaconR, 1.2f, auraSegments,
                            ConstellationDrawPrimitives.packArgb(SEARCH_BEACON_GOLD_RGB, outerAlpha),
                            vpX, vpY, vpW, vpH);
                }
            }

            // 7c. Smooth hover & keyboard-focus highlight rings.
            float hoverHalo = resolveHoverHalo(clock, context, node.id());
            if (hoverHalo > 0.01f) {
                float hoverR = frameRadius + 2.5f + 3.0f * hoverHalo;
                int hoverRgb = ConstellationDrawPrimitives.brightenRgb(accentRgb, 0.50f);
                ConstellationDrawPrimitives.drawSoftDisk(
                        gui, sx, sy, frameRadius + 7.0f * hoverHalo, accentRgb, 0.20f * hoverHalo * openFade, 2, vpX, vpY, vpW, vpH);
                ConstellationDrawPrimitives.drawAuraRing(
                        gui, sx, sy, hoverR,
                        clamp((float) (1.8 * zoom), 1.15f, 2.8f),
                        clamp((float) (4.4 * zoom), 2.5f, 6.5f),
                        hoverRgb, 0.88f * hoverHalo * openFade, auraSegments, vpX, vpY, vpW, vpH);
            }

            float focusHalo = resolveFocusHalo(clock, context, node.id());
            if (focusHalo > 0.01f) {
                float focusR = frameRadius + 4.0f + 2.0f * focusHalo;
                int focusRgb = ConstellationDrawPrimitives.blendRgb(FOCUS_RING_RGB, SEARCH_BEACON_GOLD_RGB, 0.35f);
                ConstellationDrawPrimitives.drawAuraRing(
                        gui, sx, sy, focusR,
                        clamp((float) (1.7 * zoom), 1.1f, 2.6f),
                        clamp((float) (3.8 * zoom), 2.2f, 5.5f),
                        focusRgb, 0.90f * focusHalo * openFade, auraSegments, vpX, vpY, vpW, vpH);
                // Four crisp cardinal reticle ticks to distinguish keyboard focus from mouse hover.
                drawFocusCardinalTicks(gui, sx, sy, focusR, clamp((float) (4.0 * zoom), 2.5f, 6.5f), focusRgb, 0.85f * focusHalo * openFade);
            }

            // 7d. W10 5-state 48x48 frame (with graceful tinted diamond fallback if missing).
            int frameDrawSize = Math.max(8, Math.round(frameSize));
            int fx = Math.round(sx - frameDrawSize * 0.5f);
            int fy = Math.round(sy - frameDrawSize * 0.5f);
            SkillTextureResolver.ResolvedFrame resolvedFrame = textureResolver.resolveFrame(node, state);
            if (resolvedFrame != null) {
                int frameArgb = computeFrameTintArgb(state, modMissing, resolvedFrame.neutralTintMask(), accentRgb, nodeAlpha);
                gui.blit(
                        GuiPipeline.TEXTURED,
                        resolvedFrame.textureId(),
                        fx,
                        fy,
                        0.0f,
                        0.0f,
                        frameDrawSize,
                        frameDrawSize,
                        48,
                        48,
                        48,
                        48,
                        frameArgb);
            } else {
                drawFallbackFrameDiamond(gui, sx, sy, frameRadius, state, modMissing, accentRgb, nodeAlpha);
            }

            // 7e. W10 32x32 glyph/branch icon (with graceful tinted gem diamond fallback if missing).
            int iconDrawSize = Math.max(5, Math.round(iconSize));
            int ix = Math.round(sx - iconDrawSize * 0.5f);
            int iy = Math.round(sy - iconDrawSize * 0.5f);
            Identifier iconId = textureResolver.resolveIcon(node.icon());
            if (iconId != null) {
                int iconArgb = computeIconTintArgb(state, modMissing, nodeAlpha);
                gui.blit(
                        GuiPipeline.TEXTURED,
                        iconId,
                        ix,
                        iy,
                        0.0f,
                        0.0f,
                        iconDrawSize,
                        iconDrawSize,
                        32,
                        32,
                        32,
                        32,
                        iconArgb);
            } else {
                drawFallbackIconGem(gui, sx, sy, iconDrawSize * 0.44f, state, modMissing, accentRgb, nodeAlpha);
            }

            // 7f. Subtle crimson pip indicator on mod-missing (e.g. ISS-gated) nodes.
            if (modMissing && frameDrawSize >= 14) {
                int pip = Math.max(3, frameDrawSize / 6);
                int px = fx + frameDrawSize - pip - 1;
                int py = fy + 1;
                gui.fill(px, py, px + pip, py + pip, ConstellationDrawPrimitives.packArgb(MISSING_MOD_PIP_RGB, 0.90f * nodeAlpha));
            }
        }
    }

    private static void renderNodeBreathingHalo(
            GuiGraphicsExtractor gui,
            NodeMeta node,
            TierMeta tierMeta,
            SkillNodeState state,
            float sx,
            float sy,
            float frameRadius,
            float zoom,
            float affordableBreath,
            float keystoneBreath,
            float nexusBreath,
            float nodeAlpha,
            int segments,
            int vpX,
            int vpY,
            int vpW,
            int vpH) {
        if (nodeAlpha <= 0.03f) {
            return;
        }
        int accentRgb = node.accentRgb();
        float glowPad = Math.max(4.0f, tierMeta.glowRadius() * zoom);

        if (node.tier() == SkillTier.NEXUS) {
            int goldRgb = 0xFFE8A3;
            float diskR = frameRadius + glowPad * (1.15f + 0.35f * nexusBreath);
            ConstellationDrawPrimitives.drawSoftDisk(
                    gui, sx, sy, diskR, goldRgb, (0.24f + 0.16f * nexusBreath) * nodeAlpha, 3, vpX, vpY, vpW, vpH);
            float ringR = frameRadius + 3.0f + 4.0f * nexusBreath;
            ConstellationDrawPrimitives.drawAuraRing(
                    gui, sx, sy, ringR,
                    clamp(1.7f * zoom, 1.0f, 2.8f),
                    clamp(4.4f * zoom, 2.4f, 6.8f),
                    goldRgb, (0.45f + 0.38f * nexusBreath) * nodeAlpha, segments, vpX, vpY, vpW, vpH);
            return;
        }

        if (state == SkillNodeState.AFFORDABLE) {
            int haloRgb = ConstellationDrawPrimitives.blendRgb(accentRgb, 0xFFF2BD, 0.30f);
            float diskR = frameRadius + glowPad * (1.05f + 0.40f * affordableBreath);
            ConstellationDrawPrimitives.drawSoftDisk(
                    gui, sx, sy, diskR, haloRgb, (0.22f + 0.18f * affordableBreath) * nodeAlpha, 3, vpX, vpY, vpW, vpH);
            float ringR = frameRadius + 2.2f + 4.2f * affordableBreath;
            ConstellationDrawPrimitives.drawAuraRing(
                    gui, sx, sy, ringR,
                    clamp(1.65f * zoom, 1.0f, 2.6f),
                    clamp(4.2f * zoom, 2.2f, 6.2f),
                    haloRgb, (0.42f + 0.46f * affordableBreath) * nodeAlpha, segments, vpX, vpY, vpW, vpH);
            return;
        }

        if (node.tier() == SkillTier.KEYSTONE) {
            float tierStrength = state.isUnlocked() ? 1.0f : (state.isFrontier() ? 0.68f : 0.34f);
            float diskR = frameRadius + glowPad * (1.0f + 0.30f * keystoneBreath);
            ConstellationDrawPrimitives.drawSoftDisk(
                    gui, sx, sy, diskR, accentRgb, (0.18f + 0.14f * keystoneBreath) * tierStrength * nodeAlpha, 3, vpX, vpY, vpW, vpH);
            float ringR = frameRadius + 2.5f + 3.2f * keystoneBreath;
            ConstellationDrawPrimitives.drawAuraRing(
                    gui, sx, sy, ringR,
                    clamp(1.5f * zoom, 0.95f, 2.4f),
                    clamp(3.8f * zoom, 2.0f, 5.6f),
                    ConstellationDrawPrimitives.brightenRgb(accentRgb, 0.22f),
                    (0.32f + 0.34f * keystoneBreath) * tierStrength * nodeAlpha,
                    segments, vpX, vpY, vpW, vpH);
            return;
        }

        if (state == SkillNodeState.UNLOCKED) {
            float diskR = frameRadius + glowPad * 0.85f;
            ConstellationDrawPrimitives.drawSoftDisk(
                    gui, sx, sy, diskR, accentRgb, 0.20f * nodeAlpha, 2, vpX, vpY, vpW, vpH);
        }
    }

    private static void drawFocusCardinalTicks(
            GuiGraphicsExtractor gui,
            float cx,
            float cy,
            float radius,
            float tickLen,
            int rgb,
            float alpha) {
        int argb = ConstellationDrawPrimitives.packArgb(rgb, alpha);
        float inner = radius + 1.0f;
        float outer = radius + 1.0f + tickLen;
        ConstellationDrawPrimitives.drawSegment(gui, cx, cy - inner, cx, cy - outer, 1.5f, argb, argb);
        ConstellationDrawPrimitives.drawSegment(gui, cx, cy + inner, cx, cy + outer, 1.5f, argb, argb);
        ConstellationDrawPrimitives.drawSegment(gui, cx - inner, cy, cx - outer, cy, 1.5f, argb, argb);
        ConstellationDrawPrimitives.drawSegment(gui, cx + inner, cy, cx + outer, cy, 1.5f, argb, argb);
    }

    private static float resolveHoverHalo(NodeGlowClock clock, CanvasRenderContext context, String nodeId) {
        float fromClock = clock != null ? clock.getHoverHaloFor(nodeId) : 0.0f;
        if (fromClock > 0.01f) {
            return fromClock;
        }
        return (clock == null && context.isHovered(nodeId)) ? 1.0f : 0.0f;
    }

    private static float resolveFocusHalo(NodeGlowClock clock, CanvasRenderContext context, String nodeId) {
        float fromClock = clock != null ? clock.getFocusHaloFor(nodeId) : 0.0f;
        if (fromClock > 0.01f) {
            return fromClock;
        }
        if (context.isSelected(nodeId)) {
            return 0.72f;
        }
        return (clock == null && context.isFocused(nodeId)) ? 1.0f : 0.0f;
    }

    private static int computeFrameTintArgb(
            SkillNodeState state,
            boolean modMissing,
            boolean neutralTintMask,
            int accentRgb,
            float alpha) {
        if (modMissing || state == SkillNodeState.EXCLUDED) {
            return ARGB.color(alpha * 0.74f, 0xA86B7D);
        }
        if (neutralTintMask) {
            return switch (state) {
                case UNLOCKED -> ARGB.color(alpha, ConstellationDrawPrimitives.brightenRgb(accentRgb, 0.20f));
                case AFFORDABLE -> ARGB.color(alpha, ConstellationDrawPrimitives.blendRgb(accentRgb, 0xFFE8A3, 0.35f));
                case AVAILABLE -> ARGB.color(alpha * 0.90f, ConstellationDrawPrimitives.blendRgb(LOCKED_SLATE_RGB, accentRgb, 0.55f));
                default -> ARGB.color(alpha * 0.72f, ConstellationDrawPrimitives.blendRgb(LOCKED_SLATE_RGB, accentRgb, 0.20f));
            };
        }
        return switch (state) {
            case UNLOCKED, AFFORDABLE -> ARGB.white(alpha);
            case AVAILABLE -> ARGB.color(alpha * 0.94f, 0xE6EEFF);
            default -> ARGB.color(alpha * 0.78f, 0xC4CEE3);
        };
    }

    private static int computeIconTintArgb(SkillNodeState state, boolean modMissing, float alpha) {
        if (modMissing || state == SkillNodeState.EXCLUDED) {
            return ARGB.color(alpha * 0.40f, 0x8F5A6B);
        }
        return switch (state) {
            case UNLOCKED, AFFORDABLE -> ARGB.white(alpha);
            case AVAILABLE -> ARGB.color(alpha * 0.88f, 0xDCE5F7);
            default -> ARGB.color(alpha * 0.52f, 0x8B99B8);
        };
    }

    private static void drawFallbackFrameDiamond(
            GuiGraphicsExtractor gui,
            float sx,
            float sy,
            float radius,
            SkillNodeState state,
            boolean modMissing,
            int accentRgb,
            float alpha) {
        int fillRgb;
        int borderRgb;
        if (modMissing || state == SkillNodeState.EXCLUDED) {
            fillRgb = 0x1A1118;
            borderRgb = 0x8C4B5E;
        } else if (state == SkillNodeState.UNLOCKED) {
            fillRgb = ConstellationDrawPrimitives.blendRgb(0x141B30, accentRgb, 0.35f);
            borderRgb = ConstellationDrawPrimitives.brightenRgb(accentRgb, 0.25f);
        } else if (state == SkillNodeState.AFFORDABLE) {
            fillRgb = ConstellationDrawPrimitives.blendRgb(0x141B30, accentRgb, 0.22f);
            borderRgb = ConstellationDrawPrimitives.blendRgb(accentRgb, 0xFFE8A3, 0.45f);
        } else if (state == SkillNodeState.AVAILABLE) {
            fillRgb = 0x12182B;
            borderRgb = ConstellationDrawPrimitives.blendRgb(LOCKED_SLATE_RGB, accentRgb, 0.55f);
        } else {
            fillRgb = 0x0C101E;
            borderRgb = LOCKED_SLATE_RGB;
        }
        ConstellationDrawPrimitives.drawDiamond(
                gui,
                sx,
                sy,
                radius,
                ConstellationDrawPrimitives.packArgb(fillRgb, 0.92f * alpha),
                ConstellationDrawPrimitives.packArgb(borderRgb, 0.95f * alpha));
    }

    private static void drawFallbackIconGem(
            GuiGraphicsExtractor gui,
            float sx,
            float sy,
            float radius,
            SkillNodeState state,
            boolean modMissing,
            int accentRgb,
            float alpha) {
        int gemRgb;
        float gemAlpha;
        if (modMissing || state == SkillNodeState.EXCLUDED) {
            gemRgb = 0x7A4254;
            gemAlpha = 0.50f * alpha;
        } else if (state == SkillNodeState.UNLOCKED || state == SkillNodeState.AFFORDABLE) {
            gemRgb = ConstellationDrawPrimitives.brightenRgb(accentRgb, 0.18f);
            gemAlpha = 0.95f * alpha;
        } else if (state == SkillNodeState.AVAILABLE) {
            gemRgb = accentRgb;
            gemAlpha = 0.78f * alpha;
        } else {
            gemRgb = ConstellationDrawPrimitives.dimRgb(accentRgb, 0.55f);
            gemAlpha = 0.52f * alpha;
        }
        ConstellationDrawPrimitives.drawDiamond(
                gui,
                sx,
                sy,
                Math.max(2.5f, radius),
                ConstellationDrawPrimitives.packArgb(gemRgb, gemAlpha),
                ConstellationDrawPrimitives.packArgb(0xFFFFFF, gemAlpha * 0.45f));
    }

    // ---- Pass 8: Unlock Shockwaves & Radial Spark Bursts ----

    private static void renderShockwavesAndSparks(
            GuiGraphicsExtractor gui,
            SpringCamera camera,
            EnergyPulseSystem pulses,
            int vpX,
            int vpY,
            int vpW,
            int vpH,
            float openFade) {
        double zoom = camera.getZoom();
        int vpMaxX = vpX + vpW;
        int vpMaxY = vpY + vpH;

        // Expanding shockwave rings.
        if (pulses.getActiveShockwaveCount() > 0) {
            int swCap = pulses.getShockwaveCapacity();
            for (int slot = 0; slot < swCap; slot++) {
                if (!pulses.isShockwaveActive(slot)) {
                    continue;
                }
                float alpha = pulses.getShockwaveAlpha(slot) * openFade;
                if (alpha <= 0.01f) {
                    continue;
                }
                float sx = (float) (vpX + camera.worldToScreenX(pulses.getShockwaveX(slot), vpW));
                float sy = (float) (vpY + camera.worldToScreenY(pulses.getShockwaveY(slot), vpH));
                float radius = (float) (pulses.getShockwaveRadius(slot) * zoom);
                if (sx + radius + 12 < vpX || sx - radius - 12 > vpMaxX
                        || sy + radius + 12 < vpY || sy - radius - 12 > vpMaxY) {
                    continue;
                }
                float progress = pulses.getShockwaveProgress(slot);
                int rgb = pulses.getShockwaveRgb(slot);
                int brightRgb = ConstellationDrawPrimitives.brightenRgb(rgb, 0.35f);
                float coreW = clamp((float) ((2.6 - 1.2 * progress) * zoom), 1.0f, 4.0f);
                float glowW = coreW + clamp((float) ((4.8 - 2.0 * progress) * zoom), 2.0f, 7.5f);
                int segs = ConstellationDrawPrimitives.adaptiveRingSegments(radius, 24, 64);
                ConstellationDrawPrimitives.drawAuraRing(
                        gui, sx, sy, radius, coreW, glowW, brightRgb, alpha, segs, vpX, vpY, vpW, vpH);
            }
        }

        // Radial spark burst particles.
        if (pulses.getActiveParticleCount() > 0) {
            int pCap = pulses.getParticleCapacity();
            for (int slot = 0; slot < pCap; slot++) {
                if (!pulses.isParticleActive(slot)) {
                    continue;
                }
                float alpha = pulses.getParticleAlpha(slot) * openFade;
                if (alpha <= 0.015f) {
                    continue;
                }
                float sx = (float) (vpX + camera.worldToScreenX(pulses.getParticleX(slot), vpW));
                float sy = (float) (vpY + camera.worldToScreenY(pulses.getParticleY(slot), vpH));
                float size = clamp((float) (pulses.getParticleSize(slot) * (0.65 + 0.50 * zoom)), 1.5f, 6.0f);
                if (sx + size * 2 < vpX || sx - size * 2 > vpMaxX
                        || sy + size * 2 < vpY || sy - size * 2 > vpMaxY) {
                    continue;
                }
                ConstellationDrawPrimitives.drawSpark(gui, sx, sy, size, pulses.getParticleRgb(slot), alpha);
            }
        }
    }

    private static String resolveLocalized(String key, String fallback) {
        if (key == null || key.isBlank()) {
            return fallback;
        }
        try {
            String value = I18n.get(key);
            if (value != null && !value.isBlank() && !value.equals(key)) {
                return value;
            }
        } catch (Throwable ignored) {
            // Headless unit test without initialized language table.
        }
        return fallback;
    }

    private static float clamp(float value, float min, float max) {
        if (!Float.isFinite(value)) {
            return min;
        }
        return value < min ? min : (value > max ? max : value);
    }
}
