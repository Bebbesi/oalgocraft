package com.oalgocraft.client.skills.render;

import com.oalgocraft.client.skills.anim.NodeGlowClock;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import org.joml.Matrix3x2fStack;

/**
 * Pure MC 26.4 {@link GuiGraphicsExtractor} 2D geometric drawing primitives for the
 * celestial constellation canvas.
 *
 * <p><strong>Strict Vulkan / KairaVK Compliance:</strong> Uses exclusively
 * {@link GuiGraphicsExtractor#fill}, {@link GuiGraphicsExtractor#fillGradient}, and the
 * 2D JOML {@link Matrix3x2fStack} returned by {@link GuiGraphicsExtractor#pose()}.
 * Zero OpenGL, GLFW, {@code GlStateManager}, {@code RenderSystem}, {@code BufferBuilder},
 * or {@code Tesselator} calls.
 */
public final class ConstellationDrawPrimitives {
    private static final float HALF_PI = (float) (Math.PI * 0.5);
    private static final float TWO_PI = (float) (Math.PI * 2.0);
    private static final float QUARTER_PI = (float) (Math.PI * 0.25);
    private static final float INV_SQRT2 = 0.70710678f;

    /**
     * Symmetric vertical band edges and normalized half-widths for a quantized 12-gon soft disk
     * (5 horizontal slab fills per layer — smooth silhouette, zero allocations, zero square corners).
     */
    private static final float[] DISK_BAND_Y0 = {-0.96f, -0.72f, -0.34f, 0.34f, 0.72f};
    private static final float[] DISK_BAND_Y1 = {-0.72f, -0.34f, 0.34f, 0.72f, 0.96f};
    private static final float[] DISK_BAND_HALF_W = {0.50f, 0.84f, 0.98f, 0.84f, 0.50f};

    private ConstellationDrawPrimitives() {}

    /**
     * Draws a crisp rotated gradient quad segment from {@code (x0, y0)} to {@code (x1, y1)}
     * with total width {@code thickness} using MC 26.4's native 2D {@link Matrix3x2fStack}.
     */
    public static void drawSegment(
            GuiGraphicsExtractor gui,
            float x0,
            float y0,
            float x1,
            float y1,
            float thickness,
            int argbStart,
            int argbEnd) {
        if (((argbStart >>> 24) == 0 && (argbEnd >>> 24) == 0) || thickness <= 0.05f) {
            return;
        }
        float dx = x1 - x0;
        float dy = y1 - y0;
        float lenSq = dx * dx + dy * dy;
        if (!Float.isFinite(lenSq) || lenSq < 0.0625f) {
            return;
        }
        float len = (float) Math.sqrt(lenSq);
        float angle = (float) Math.atan2(dy, dx);
        float halfWidth = Math.max(0.35f, thickness * 0.5f);

        Matrix3x2fStack pose = gui.pose();
        pose.pushMatrix();
        pose.translate(x0, y0);
        pose.rotate(angle - HALF_PI);
        pose.scale(halfWidth, len);
        gui.fillGradient(-1, 0, 1, 1, argbStart, argbEnd);
        pose.popMatrix();
    }

    /**
     * Draws an anti-aliased-looking luminous line segment consisting of a wider soft
     * translucent bloom quad beneath a crisp core gradient quad.
     */
    public static void drawGlowingSegment(
            GuiGraphicsExtractor gui,
            float x0,
            float y0,
            float x1,
            float y1,
            float coreWidth,
            float glowWidth,
            int argbStart,
            int argbEnd,
            float glowAlphaRatio) {
        if (glowWidth > coreWidth && glowAlphaRatio > 0.01f) {
            int glowStart = scaleAlpha(argbStart, glowAlphaRatio);
            int glowEnd = scaleAlpha(argbEnd, glowAlphaRatio);
            drawSegment(gui, x0, y0, x1, y1, glowWidth, glowStart, glowEnd);
        }
        drawSegment(gui, x0, y0, x1, y1, coreWidth, argbStart, argbEnd);
    }

    /**
     * Draws a closed concentric ring as frustum-culled chord segments with tiny endpoint
     * overlap so consecutive chords join cleanly without hairline seams.
     */
    public static void drawRing(
            GuiGraphicsExtractor gui,
            float cx,
            float cy,
            float radius,
            float thickness,
            int segments,
            int argb,
            int vpX,
            int vpY,
            int vpW,
            int vpH) {
        if ((argb >>> 24) == 0 || !Float.isFinite(radius) || radius < 1.0f || segments < 6) {
            return;
        }
        float pad = thickness + 2.0f;
        if (cx + radius + pad < vpX || cx - radius - pad > vpX + vpW
                || cy + radius + pad < vpY || cy - radius - pad > vpY + vpH) {
            return;
        }
        float step = TWO_PI / segments;
        float overlap = Math.min(step * 0.08f, 0.015f);
        int vpMaxX = vpX + vpW;
        int vpMaxY = vpY + vpH;

        for (int i = 0; i < segments; i++) {
            float a0 = i * step;
            float a1 = (i + 1) * step + overlap;
            float x0 = cx + (float) Math.cos(a0) * radius;
            float y0 = cy + (float) Math.sin(a0) * radius;
            float x1 = cx + (float) Math.cos(a1) * radius;
            float y1 = cy + (float) Math.sin(a1) * radius;
            if (!segmentIntersectsViewport(x0, y0, x1, y1, pad, vpX, vpY, vpMaxX, vpMaxY)) {
                continue;
            }
            drawSegment(gui, x0, y0, x1, y1, thickness, argb, argb);
        }
    }

    /**
     * Draws a smooth glowing circular arc between {@code startRad} and {@code endRad}
     * with gradient interpolation from {@code rgbStart} to {@code rgbEnd}.
     */
    public static void drawArc(
            GuiGraphicsExtractor gui,
            float cx,
            float cy,
            float radius,
            float startRad,
            float endRad,
            float thickness,
            int segments,
            int rgbStart,
            int rgbEnd,
            float alpha,
            int vpX,
            int vpY,
            int vpW,
            int vpH) {
        if (alpha <= 0.004f || !Float.isFinite(radius) || radius < 1.0f || segments < 1) {
            return;
        }
        float pad = thickness + 2.0f;
        if (cx + radius + pad < vpX || cx - radius - pad > vpX + vpW
                || cy + radius + pad < vpY || cy - radius - pad > vpY + vpH) {
            return;
        }
        float span = endRad - startRad;
        if (Math.abs(span) < 1e-4f) {
            return;
        }
        float step = span / segments;
        float overlap = step * 0.06f;
        int vpMaxX = vpX + vpW;
        int vpMaxY = vpY + vpH;

        for (int i = 0; i < segments; i++) {
            float t0 = (float) i / segments;
            float t1 = (float) (i + 1) / segments;
            float a0 = startRad + i * step;
            float a1 = startRad + (i + 1) * step + (i + 1 < segments ? overlap : 0.0f);
            float x0 = cx + (float) Math.cos(a0) * radius;
            float y0 = cy + (float) Math.sin(a0) * radius;
            float x1 = cx + (float) Math.cos(a1) * radius;
            float y1 = cy + (float) Math.sin(a1) * radius;
            if (!segmentIntersectsViewport(x0, y0, x1, y1, pad, vpX, vpY, vpMaxX, vpMaxY)) {
                continue;
            }
            int c0 = packArgb(blendRgb(rgbStart, rgbEnd, t0), alpha);
            int c1 = packArgb(blendRgb(rgbStart, rgbEnd, t1), alpha);
            drawSegment(gui, x0, y0, x1, y1, thickness, c0, c1);
        }
    }

    /**
     * Draws a luminous double-pass aura ring (soft outer halo + crisp inner core ring)
     * for breathing halos, hover/focus highlights, golden search beacons, and unlock shockwaves.
     */
    public static void drawAuraRing(
            GuiGraphicsExtractor gui,
            float cx,
            float cy,
            float radius,
            float coreThickness,
            float glowThickness,
            int rgb,
            float alpha,
            int segments,
            int vpX,
            int vpY,
            int vpW,
            int vpH) {
        if (alpha <= 0.005f || radius < 1.0f) {
            return;
        }
        int glowArgb = packArgb(rgb, alpha * 0.30f);
        if ((glowArgb >>> 24) > 0 && glowThickness > coreThickness) {
            drawRing(gui, cx, cy, radius, glowThickness, segments, glowArgb, vpX, vpY, vpW, vpH);
        }
        int coreArgb = packArgb(rgb, alpha);
        if ((coreArgb >>> 24) > 0) {
            drawRing(gui, cx, cy, radius, coreThickness, segments, coreArgb, vpX, vpY, vpW, vpH);
        }
    }

    /**
     * Draws a soft painterly radial glow disk using concentric quantized 12-gon horizontal slabs.
     * Used for branch nebulae, nexus core radiance, breathing node glows, and energy pulse halos.
     */
    public static void drawSoftDisk(
            GuiGraphicsExtractor gui,
            float cx,
            float cy,
            float radius,
            int rgb,
            float totalCenterAlpha,
            int layers,
            int vpX,
            int vpY,
            int vpW,
            int vpH) {
        if (totalCenterAlpha <= 0.004f || !Float.isFinite(radius) || radius < 1.5f || layers <= 0) {
            return;
        }
        int vpMaxX = vpX + vpW;
        int vpMaxY = vpY + vpH;
        if (cx + radius < vpX || cx - radius > vpMaxX || cy + radius < vpY || cy - radius > vpMaxY) {
            return;
        }

        float perLayerBase = totalCenterAlpha / layers;
        for (int layer = 0; layer < layers; layer++) {
            float fraction = (float) (layers - layer) / layers;
            float r = radius * (0.28f + 0.72f * fraction);
            // Inner layers get slightly warmer/brighter tint while outer layers stay subtle.
            float layerWeight = 0.72f + 0.55f * (1.0f - fraction);
            int argb = packArgb(rgb, perLayerBase * layerWeight);
            if ((argb >>> 24) <= 1) {
                continue;
            }
            for (int b = 0; b < DISK_BAND_Y0.length; b++) {
                int y0 = Math.max(vpY, Math.round(cy + DISK_BAND_Y0[b] * r));
                int y1 = Math.min(vpMaxY, Math.round(cy + DISK_BAND_Y1[b] * r));
                if (y1 <= y0) {
                    continue;
                }
                float hw = DISK_BAND_HALF_W[b] * r;
                int x0 = Math.max(vpX, Math.round(cx - hw));
                int x1 = Math.min(vpMaxX, Math.round(cx + hw));
                if (x1 <= x0) {
                    continue;
                }
                gui.fill(x0, y0, x1, y1, argb);
            }
        }
    }

    /**
     * Draws a faceted celestial cut diamond centered at {@code (cx, cy)} with half-diagonal
     * {@code radius}. Used as the graceful fallback when a node frame or icon PNG is absent
     * in dev/test, and for crystalline pulse cores.
     */
    public static void drawDiamond(
            GuiGraphicsExtractor gui,
            float cx,
            float cy,
            float radius,
            int fillArgb,
            int borderArgb) {
        if (!Float.isFinite(radius) || radius < 1.0f) {
            return;
        }
        float outerHalfSide = radius * INV_SQRT2;
        if ((borderArgb >>> 24) > 0) {
            drawRotatedSquare(gui, cx, cy, outerHalfSide, borderArgb, borderArgb);
        }
        float innerHalfSide = Math.max(0.5f, outerHalfSide - Math.max(1.0f, radius * 0.16f));
        if ((fillArgb >>> 24) > 0) {
            int highlightArgb = packArgb(brightenRgb(fillArgb & 0x00FFFFFF, 0.32f), ((fillArgb >>> 24) & 0xFF) / 255.0f);
            drawRotatedSquare(gui, cx, cy, innerHalfSide, highlightArgb, fillArgb);
        }
    }

    /**
     * Draws a luminous unlock spark particle with a soft outer halo and hot crystalline core.
     */
    public static void drawSpark(
            GuiGraphicsExtractor gui,
            float sx,
            float sy,
            float sizePx,
            int rgb,
            float alpha) {
        if (alpha <= 0.01f || !Float.isFinite(sizePx) || sizePx < 0.5f) {
            return;
        }
        float haloRadius = sizePx * 1.55f;
        int haloArgb = packArgb(rgb, alpha * 0.32f);
        if ((haloArgb >>> 24) > 1) {
            int hx0 = Math.round(sx - haloRadius);
            int hy0 = Math.round(sy - haloRadius);
            int hx1 = Math.max(hx0 + 1, Math.round(sx + haloRadius));
            int hy1 = Math.max(hy0 + 1, Math.round(sy + haloRadius));
            gui.fill(hx0, hy0, hx1, hy1, haloArgb);
        }

        int coreRgb = brightenRgb(rgb, 0.45f);
        int coreArgb = packArgb(coreRgb, alpha);
        if ((coreArgb >>> 24) > 1) {
            if (sizePx >= 2.2f) {
                drawRotatedSquare(gui, sx, sy, sizePx * 0.52f, packArgb(0xFFFFFF, alpha), coreArgb);
            } else {
                int half = Math.max(1, Math.round(sizePx * 0.5f));
                int cx = Math.round(sx);
                int cy = Math.round(sy);
                gui.fill(cx - half, cy - half, cx + half, cy + half, coreArgb);
            }
        }
    }

    /** Computes adaptive ring chord count proportional to on-screen radius, clamped to {@code [minSegs, maxSegs]}. */
    public static int adaptiveRingSegments(float screenRadius, int minSegs, int maxSegs) {
        if (!Float.isFinite(screenRadius) || screenRadius <= 0.0f) {
            return minSegs;
        }
        int est = Math.round(screenRadius * 0.32f);
        return Math.max(minSegs, Math.min(maxSegs, est));
    }

    /** Returns {@code true} if the axis-aligned bounding box of a segment overlaps the viewport. */
    public static boolean segmentIntersectsViewport(
            float x0,
            float y0,
            float x1,
            float y1,
            float margin,
            int vpMinX,
            int vpMinY,
            int vpMaxX,
            int vpMaxY) {
        float minX = Math.min(x0, x1) - margin;
        float maxX = Math.max(x0, x1) + margin;
        if (maxX < vpMinX || minX > vpMaxX) {
            return false;
        }
        float minY = Math.min(y0, y1) - margin;
        float maxY = Math.max(y0, y1) + margin;
        return maxY >= vpMinY && minY <= vpMaxY;
    }

    // ---- Pure Color Utilities (zero allocations) ----

    public static int packArgb(int rgb, float alpha01) {
        int a = Math.round(NodeGlowClock.clamp01(alpha01) * 255.0f);
        return (a << 24) | (rgb & 0x00FFFFFF);
    }

    public static int scaleAlpha(int argb, float factor) {
        int origA = (argb >>> 24) & 0xFF;
        int nextA = Math.round(origA * NodeGlowClock.clamp01(factor));
        return (nextA << 24) | (argb & 0x00FFFFFF);
    }

    public static int blendRgb(int rgb0, int rgb1, float t) {
        float u = NodeGlowClock.clamp01(t);
        int r0 = (rgb0 >>> 16) & 0xFF;
        int g0 = (rgb0 >>> 8) & 0xFF;
        int b0 = rgb0 & 0xFF;
        int r1 = (rgb1 >>> 16) & 0xFF;
        int g1 = (rgb1 >>> 8) & 0xFF;
        int b1 = rgb1 & 0xFF;
        int r = Math.round(r0 + (r1 - r0) * u);
        int g = Math.round(g0 + (g1 - g0) * u);
        int b = Math.round(b0 + (b1 - b0) * u);
        return (r << 16) | (g << 8) | b;
    }

    public static int brightenRgb(int rgb, float amount) {
        return blendRgb(rgb, 0xFFFFFF, amount);
    }

    public static int dimRgb(int rgb, float factor) {
        float f = NodeGlowClock.clamp01(factor);
        int r = Math.round(((rgb >>> 16) & 0xFF) * f);
        int g = Math.round(((rgb >>> 8) & 0xFF) * f);
        int b = Math.round((rgb & 0xFF) * f);
        return (r << 16) | (g << 8) | b;
    }

    private static void drawRotatedSquare(
            GuiGraphicsExtractor gui,
            float cx,
            float cy,
            float halfSide,
            int colTop,
            int colBottom) {
        if (!Float.isFinite(halfSide) || halfSide < 0.35f) {
            return;
        }
        Matrix3x2fStack pose = gui.pose();
        pose.pushMatrix();
        pose.translate(cx, cy);
        pose.rotate(QUARTER_PI);
        pose.scale(halfSide, halfSide);
        gui.fillGradient(-1, -1, 1, 1, colTop, colBottom);
        pose.popMatrix();
    }
}
