package com.oalgocraft.client.skills.anim;

import java.util.Objects;

/**
 * Shared animation clock for constellation node glow rings, hover/focus halos,
 * screen open fade-in ({@code 0.28s}), tooltip fade/scale easing, and HUD shimmer/XP
 * smoothing, with full {@code reducedMotion} support.
 *
 * <p>Zero per-frame allocations and zero Minecraft/OpenGL dependencies.
 */
public final class NodeGlowClock {
    public static final double MAX_DT = 0.05;
    public static final double OPEN_FADE_DURATION = 0.28;
    public static final double HOVER_IN_DURATION = 0.14;
    public static final double HOVER_OUT_DURATION = 0.12;
    public static final double FOCUS_IN_DURATION = 0.14;
    public static final double FOCUS_OUT_DURATION = 0.12;
    public static final double TOOLTIP_IN_DURATION = 0.14;
    public static final double TOOLTIP_OUT_DURATION = 0.10;
    public static final float TOOLTIP_MIN_SCALE = 0.92f;
    public static final float TOOLTIP_MAX_OFFSET_Y = 4.0f;

    private static final float REDUCED_AFFORDABLE_BREATH = 0.75f;
    private static final float REDUCED_KEYSTONE_BREATH = 0.75f;
    private static final float REDUCED_NEXUS_BREATH = 0.80f;
    private static final float REDUCED_SEARCH_BEACON = 0.85f;

    private double time;
    private double openElapsed;
    private boolean reducedMotion;

    private String hoveredNodeId;
    private String previousHoveredNodeId;
    private float hoverRaw;
    private float previousHoverRaw;

    private String focusedNodeId;
    private String previousFocusedNodeId;
    private float focusRaw;
    private float previousFocusRaw;

    private boolean tooltipVisible;
    private float tooltipRaw;

    private float targetXpProgress;
    private float displayXpProgress;
    private boolean xpInitialized;

    public NodeGlowClock() {}

    /** Advances all animation timers by {@code dt} seconds (clamped to {@link #MAX_DT}). */
    public void update(double dt) {
        if (!Double.isFinite(dt) || dt <= 0.0) {
            return;
        }
        double clampedDt = Math.min(dt, MAX_DT);
        time += clampedDt;
        openElapsed = Math.min(OPEN_FADE_DURATION, openElapsed + clampedDt);

        if (reducedMotion) {
            hoverRaw = hoveredNodeId != null ? 1.0f : 0.0f;
            previousHoverRaw = 0.0f;
            previousHoveredNodeId = null;
            focusRaw = focusedNodeId != null ? 1.0f : 0.0f;
            previousFocusRaw = 0.0f;
            previousFocusedNodeId = null;
            tooltipRaw = tooltipVisible ? 1.0f : 0.0f;
            displayXpProgress = targetXpProgress;
            return;
        }

        // Hover halo ramp.
        if (hoveredNodeId != null) {
            hoverRaw = clamp01(hoverRaw + (float) (clampedDt / HOVER_IN_DURATION));
        } else {
            hoverRaw = clamp01(hoverRaw - (float) (clampedDt / HOVER_OUT_DURATION));
        }
        if (previousHoveredNodeId != null) {
            previousHoverRaw = clamp01(previousHoverRaw - (float) (clampedDt / HOVER_OUT_DURATION));
            if (previousHoverRaw <= 0.0f) {
                previousHoveredNodeId = null;
            }
        }

        // Keyboard focus halo ramp.
        if (focusedNodeId != null) {
            focusRaw = clamp01(focusRaw + (float) (clampedDt / FOCUS_IN_DURATION));
        } else {
            focusRaw = clamp01(focusRaw - (float) (clampedDt / FOCUS_OUT_DURATION));
        }
        if (previousFocusedNodeId != null) {
            previousFocusRaw = clamp01(previousFocusRaw - (float) (clampedDt / FOCUS_OUT_DURATION));
            if (previousFocusRaw <= 0.0f) {
                previousFocusedNodeId = null;
            }
        }

        // Tooltip fade/scale ramp.
        if (tooltipVisible) {
            tooltipRaw = clamp01(tooltipRaw + (float) (clampedDt / TOOLTIP_IN_DURATION));
        } else {
            tooltipRaw = clamp01(tooltipRaw - (float) (clampedDt / TOOLTIP_OUT_DURATION));
        }

        // Smooth XP progress bar interpolation.
        float xpDelta = targetXpProgress - displayXpProgress;
        if (Math.abs(xpDelta) < 1e-4f) {
            displayXpProgress = targetXpProgress;
        } else {
            float alpha = (float) (1.0 - Math.exp(-10.0 * clampedDt));
            displayXpProgress = clamp01(displayXpProgress + xpDelta * alpha);
        }
    }

    /** Resets the screen open fade-in timer back to {@code 0}. */
    public void resetOpenFade() {
        openElapsed = 0.0;
    }

    /** Linear screen-open progress {@code [0, 1]} over {@link #OPEN_FADE_DURATION} ({@code 1.0f} when reduced motion). */
    public float getOpenFadeProgress() {
        if (reducedMotion) {
            return 1.0f;
        }
        return clamp01((float) (openElapsed / OPEN_FADE_DURATION));
    }

    /** Ease-out screen-open opacity {@code [0, 1]} over {@code 0.28s} ({@code 1.0f} when reduced motion). */
    public float getOpenFade() {
        if (reducedMotion) {
            return 1.0f;
        }
        return easeOutCubic(getOpenFadeProgress());
    }

    public boolean isOpenFadeComplete() {
        return reducedMotion || openElapsed >= OPEN_FADE_DURATION;
    }

    // ---- Sinusoidal Breathing Phases ([0, 1]) ----

    /** Smooth breathing intensity {@code [0, 1]} for {@code AFFORDABLE} node rings and available-points pill. */
    public float getAffordableBreath() {
        return reducedMotion ? REDUCED_AFFORDABLE_BREATH : wave(2.6, 0.0);
    }

    /** Smooth breathing intensity {@code [0, 1]} for {@code KEYSTONE} node rings. */
    public float getKeystoneBreath() {
        return reducedMotion ? REDUCED_KEYSTONE_BREATH : wave(1.8, 0.7);
    }

    /** Smooth breathing intensity {@code [0, 1]} for the central {@code NEXUS} ring. */
    public float getNexusBreath() {
        return reducedMotion ? REDUCED_NEXUS_BREATH : wave(1.4, 1.4);
    }

    /** Crisp golden beacon pulse {@code [0, 1]} for search-matching nodes. */
    public float getSearchBeaconPulse() {
        return reducedMotion ? REDUCED_SEARCH_BEACON : wave(3.8, 0.0);
    }

    /** Generic per-tier breathing phase matching {@code constellation_meta.json} {@code pulse_speed}. */
    public float getNodeBreath(float pulseSpeed, float phaseOffset) {
        if (reducedMotion) {
            return REDUCED_AFFORDABLE_BREATH;
        }
        double speed = Float.isFinite(pulseSpeed) && pulseSpeed > 0.0f ? pulseSpeed : 0.6;
        double offset = Float.isFinite(phaseOffset) ? phaseOffset : 0.0;
        return wave(speed * 2.2, offset);
    }

    /** Continuous {@code [0, 1)} sweep phase for HUD XP bar shimmer highlight. */
    public float getShimmerPhase() {
        if (reducedMotion) {
            return 0.5f;
        }
        return (float) ((time * 0.45) % 1.0);
    }

    /** Search input caret blink state (always visible under reduced motion). */
    public boolean isCaretVisible() {
        if (reducedMotion) {
            return true;
        }
        return (((long) (time / 0.53)) & 1L) == 0L;
    }

    // ---- Hover & Keyboard Focus Halos (0..1 ease-out) ----

    /** Updates the currently hovered node ID (pass {@code null} when cursor is over empty space). */
    public void setHoveredNode(String nodeId) {
        if (Objects.equals(this.hoveredNodeId, nodeId)) {
            return;
        }
        if (this.hoveredNodeId != null && hoverRaw > 0.0f && !reducedMotion) {
            previousHoveredNodeId = this.hoveredNodeId;
            previousHoverRaw = hoverRaw;
        }
        this.hoveredNodeId = nodeId;
        if (nodeId != null) {
            if (Objects.equals(nodeId, previousHoveredNodeId)) {
                hoverRaw = previousHoverRaw;
                previousHoveredNodeId = null;
                previousHoverRaw = 0.0f;
            } else {
                hoverRaw = reducedMotion ? 1.0f : 0.0f;
            }
        } else if (reducedMotion) {
            hoverRaw = 0.0f;
            previousHoveredNodeId = null;
            previousHoverRaw = 0.0f;
        }
    }

    public String getHoveredNodeId() {
        return hoveredNodeId;
    }

    /** Ease-out hover halo strength {@code [0, 1]} for the active hover state. */
    public float getHoverHalo() {
        return easeOutCubic(hoverRaw);
    }

    /** Ease-out hover halo strength {@code [0, 1]} for a specific node (including smooth fade-out when leaving). */
    public float getHoverHaloFor(String nodeId) {
        if (nodeId == null) {
            return 0.0f;
        }
        if (nodeId.equals(hoveredNodeId)) {
            return easeOutCubic(hoverRaw);
        }
        if (nodeId.equals(previousHoveredNodeId)) {
            return easeOutCubic(previousHoverRaw);
        }
        return 0.0f;
    }

    /** Updates the currently keyboard-focused node ID (pass {@code null} to clear). */
    public void setFocusedNode(String nodeId) {
        if (Objects.equals(this.focusedNodeId, nodeId)) {
            return;
        }
        if (this.focusedNodeId != null && focusRaw > 0.0f && !reducedMotion) {
            previousFocusedNodeId = this.focusedNodeId;
            previousFocusRaw = focusRaw;
        }
        this.focusedNodeId = nodeId;
        if (nodeId != null) {
            if (Objects.equals(nodeId, previousFocusedNodeId)) {
                focusRaw = previousFocusRaw;
                previousFocusedNodeId = null;
                previousFocusRaw = 0.0f;
            } else {
                focusRaw = reducedMotion ? 1.0f : 0.0f;
            }
        } else if (reducedMotion) {
            focusRaw = 0.0f;
            previousFocusedNodeId = null;
            previousFocusRaw = 0.0f;
        }
    }

    public String getFocusedNodeId() {
        return focusedNodeId;
    }

    /** Ease-out focus halo strength {@code [0, 1]} for the active keyboard focus. */
    public float getFocusHalo() {
        return easeOutCubic(focusRaw);
    }

    /** Ease-out focus halo strength {@code [0, 1]} for a specific node. */
    public float getFocusHaloFor(String nodeId) {
        if (nodeId == null) {
            return 0.0f;
        }
        if (nodeId.equals(focusedNodeId)) {
            return easeOutCubic(focusRaw);
        }
        if (nodeId.equals(previousFocusedNodeId)) {
            return easeOutCubic(previousFocusRaw);
        }
        return 0.0f;
    }

    // ---- Tooltip Fade & Scale Easing ----

    public void setTooltipVisible(boolean visible) {
        this.tooltipVisible = visible;
        if (reducedMotion) {
            this.tooltipRaw = visible ? 1.0f : 0.0f;
        }
    }

    public boolean isTooltipVisible() {
        return tooltipVisible;
    }

    /** Eased tooltip opacity {@code [0, 1]}. */
    public float getTooltipAlpha() {
        if (reducedMotion) {
            return tooltipVisible ? 1.0f : 0.0f;
        }
        return easeOutCubic(tooltipRaw);
    }

    /** Monotonic ease-out tooltip scale in {@code [0.92, 1.0]} ({@code 1.0f} when reduced motion). */
    public float getTooltipScale() {
        if (reducedMotion) {
            return 1.0f;
        }
        return TOOLTIP_MIN_SCALE + (1.0f - TOOLTIP_MIN_SCALE) * easeOutCubic(tooltipRaw);
    }

    /** Subtle vertical slide-in offset in pixels ({@code 4 -> 0}, {@code 0.0f} when reduced motion). */
    public float getTooltipOffsetY() {
        if (reducedMotion) {
            return 0.0f;
        }
        return TOOLTIP_MAX_OFFSET_Y * (1.0f - easeOutCubic(tooltipRaw));
    }

    // ---- Smooth XP Progress Interpolation ----

    public void setTargetXpProgress(float progress01) {
        float clamped = clamp01(progress01);
        targetXpProgress = clamped;
        if (!xpInitialized || reducedMotion) {
            displayXpProgress = clamped;
            xpInitialized = true;
        }
    }

    public float getDisplayXpProgress() {
        return displayXpProgress;
    }

    // ---- Global Control ----

    public void setReducedMotion(boolean reducedMotion) {
        this.reducedMotion = reducedMotion;
        if (reducedMotion) {
            hoverRaw = hoveredNodeId != null ? 1.0f : 0.0f;
            previousHoveredNodeId = null;
            previousHoverRaw = 0.0f;
            focusRaw = focusedNodeId != null ? 1.0f : 0.0f;
            previousFocusedNodeId = null;
            previousFocusRaw = 0.0f;
            tooltipRaw = tooltipVisible ? 1.0f : 0.0f;
            displayXpProgress = targetXpProgress;
        }
    }

    public boolean isReducedMotion() {
        return reducedMotion;
    }

    public double getTime() {
        return time;
    }

    // ---- Pure Easing & Color Packing Utilities ----

    public static float easeOutCubic(float t) {
        float c = clamp01(t);
        float inv = 1.0f - c;
        return 1.0f - inv * inv * inv;
    }

    public static float easeInOutSine(float t) {
        float c = clamp01(t);
        return 0.5f - 0.5f * (float) Math.cos(Math.PI * c);
    }

    public static float clamp01(float value) {
        if (!Float.isFinite(value)) {
            return 0.0f;
        }
        return value < 0.0f ? 0.0f : (value > 1.0f ? 1.0f : value);
    }

    public static float lerp(float a, float b, float t) {
        return a + (b - a) * t;
    }

    /** Packs 24-bit {@code rgb} with normalized {@code alpha01 in [0, 1]} into ARGB int. */
    public static int withAlpha(int rgb, float alpha01) {
        int a = Math.round(clamp01(alpha01) * 255.0f);
        return (a << 24) | (rgb & 0x00FFFFFF);
    }

    private float wave(double omega, double phase) {
        return 0.5f + 0.5f * (float) Math.sin(time * omega + phase);
    }
}
