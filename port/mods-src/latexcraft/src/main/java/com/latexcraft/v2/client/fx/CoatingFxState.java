package com.latexcraft.v2.client.fx;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.effect.EffectMathV2;

/**
 * Pure-Java immutable visual state descriptor mapping active LatexCraft v2.0 coating &amp; restraint
 * effects ({@code goo_coated_black}, {@code goo_coated_white}, {@code rubberscreen},
 * {@code rubber_caged}) to shell tint ARGB, specular highlight ARGB, glossiness alpha, HUD vignette
 * alpha, and client particle drip intervals.
 *
 * <p>Contains ZERO Minecraft or NeoForge client imports so JUnit tests can verify all visual
 * mappings directly without booting a Minecraft client.
 */
public record CoatingFxState(
        CoatingKind primaryKind,
        boolean blackGooActive,
        boolean whiteGooActive,
        boolean rubberscreenActive,
        boolean rubberCagedActive,
        int shellColorArgb,
        int specularColorArgb,
        float glossAlpha,
        float sheenAlpha,
        float hudVignetteAlpha,
        int dripIntervalTicks,
        int dripRgbColor
) {
    /** Canonical visual category resolved from active v2 effects. */
    public enum CoatingKind {
        NONE,
        BLACK_LATEX,
        WHITE_LATEX,
        IRIDESCENT_RUBBERSCREEN,
        CAGED_RUBBER
    }

    /** Shared empty singleton (zero allocation for unaffected entities). */
    public static final CoatingFxState NONE = new CoatingFxState(
            CoatingKind.NONE,
            false,
            false,
            false,
            false,
            0x00000000,
            0x00000000,
            0.0f,
            0.0f,
            0.0f,
            0,
            0x000000
    );

    // Base RGB colors for the glossy shell overlays
    public static final int BLACK_SHELL_RGB = 0x151820;
    public static final int WHITE_SHELL_RGB = 0xF0F4FA;
    public static final int CAGED_BORDER_RGB = 0x241630;
    public static final int RUBBERSCREEN_CYAN_RGB = 0x74F2FF;
    public static final int RUBBERSCREEN_VIOLET_RGB = 0xC68CFF;

    // Drip particle RGB colors (24-bit)
    public static final int BLACK_DRIP_RGB = LatexV2Contracts.COLOR_BLACK_LATEX_RGB;
    public static final int WHITE_DRIP_RGB = LatexV2Contracts.COLOR_WHITE_LATEX_RGB;
    public static final int GOO_DRIP_RGB = LatexV2Contracts.COLOR_LIQUID_GOO_RGB;

    // Default shell & specular opacities
    public static final float BLACK_SHELL_MAX_ALPHA = 0.84f;
    public static final float WHITE_SHELL_MAX_ALPHA = 0.80f;
    public static final float BLACK_GLOSS_MAX_ALPHA = 0.78f;
    public static final float WHITE_GLOSS_MAX_ALPHA = 0.62f;
    public static final float RUBBERSCREEN_SHEEN_MAX_ALPHA = 0.42f;

    // Drip cadence bounds (ticks)
    public static final int MIN_DRIP_INTERVAL_TICKS = 6;
    public static final int MAX_DRIP_INTERVAL_TICKS = 16;

    /**
     * Convenience overload resolving full-intensity visual state from active effect flags alone.
     */
    public static CoatingFxState resolve(
            boolean blackGoo,
            boolean whiteGoo,
            boolean rubberscreen,
            boolean rubberCaged
    ) {
        return resolve(
                blackGoo,
                blackGoo ? LatexV2Contracts.GOO_COATED_DURATION_TICKS : 0,
                whiteGoo,
                whiteGoo ? LatexV2Contracts.GOO_COATED_DURATION_TICKS : 0,
                rubberscreen,
                rubberscreen ? LatexV2Contracts.RUBBERSCREEN_DURATION_TICKS : 0,
                rubberCaged,
                0.0f
        );
    }

    /**
     * Resolves complete coating, sheen, HUD vignette, and drip parameters from active v2 effects,
     * remaining durations, and animation clock {@code timeSeconds}.
     */
    public static CoatingFxState resolve(
            boolean blackGoo,
            int blackRemainingTicks,
            boolean whiteGoo,
            int whiteRemainingTicks,
            boolean rubberscreen,
            int rubberscreenRemainingTicks,
            boolean rubberCaged,
            float timeSeconds
    ) {
        if (!blackGoo && !whiteGoo && !rubberscreen && !rubberCaged) {
            return NONE;
        }

        float safeTime = Float.isFinite(timeSeconds) ? timeSeconds : 0.0f;

        float blackIntensity = blackGoo
                ? Math.max(0.20f, EffectMathV2.coatingIntensity(
                        Math.max(1, blackRemainingTicks),
                        LatexV2Contracts.GOO_COATED_DURATION_TICKS))
                : 0.0f;

        float whiteIntensity = whiteGoo
                ? Math.max(0.20f, EffectMathV2.coatingIntensity(
                        Math.max(1, whiteRemainingTicks),
                        LatexV2Contracts.GOO_COATED_DURATION_TICKS))
                : 0.0f;

        // Primary shell coating: black takes visual priority over white when both are present
        CoatingKind primary;
        int shellArgb = 0x00000000;
        int specArgb = 0x00000000;
        float glossAlpha = 0.0f;
        int dripInterval = 0;
        int dripRgb = 0x000000;

        if (blackGoo) {
            primary = CoatingKind.BLACK_LATEX;
            float shellA = clamp01(BLACK_SHELL_MAX_ALPHA * blackIntensity);
            glossAlpha = clamp01(BLACK_GLOSS_MAX_ALPHA * blackIntensity);
            shellArgb = withAlpha(BLACK_SHELL_RGB, shellA);
            specArgb = withAlpha(0xDCE8FF, glossAlpha);
            dripInterval = computeDripIntervalTicks(true, false, blackIntensity);
            dripRgb = BLACK_DRIP_RGB;
        } else if (whiteGoo) {
            primary = CoatingKind.WHITE_LATEX;
            float shellA = clamp01(WHITE_SHELL_MAX_ALPHA * whiteIntensity);
            glossAlpha = clamp01(WHITE_GLOSS_MAX_ALPHA * whiteIntensity);
            shellArgb = withAlpha(WHITE_SHELL_RGB, shellA);
            specArgb = withAlpha(0xFFFFFF, glossAlpha);
            dripInterval = computeDripIntervalTicks(false, true, whiteIntensity);
            dripRgb = WHITE_DRIP_RGB;
        } else if (rubberscreen) {
            primary = CoatingKind.IRIDESCENT_RUBBERSCREEN;
            glossAlpha = 0.35f;
        } else {
            primary = CoatingKind.CAGED_RUBBER;
        }

        // Iridescent rubberscreen sheen (can layer cleanly on top of black/white latex shell!)
        float sheenAlpha = 0.0f;
        if (rubberscreen) {
            float shimmer = EffectMathV2.computeRubberscreenShimmerAlpha(
                    Math.max(1, rubberscreenRemainingTicks),
                    LatexV2Contracts.RUBBERSCREEN_DURATION_TICKS,
                    safeTime);
            float normalized = LatexV2Contracts.RUBBERSCREEN_MAX_OVERLAY_ALPHA > 0.0f
                    ? clamp01(shimmer / LatexV2Contracts.RUBBERSCREEN_MAX_OVERLAY_ALPHA)
                    : 0.0f;
            sheenAlpha = clamp01(RUBBERSCREEN_SHEEN_MAX_ALPHA * (0.45f + 0.55f * normalized));
            if (!blackGoo && !whiteGoo) {
                specArgb = computeIridescentArgb(safeTime, sheenAlpha);
            }
        }

        // Non-intrusive HUD vignette alpha (strictly capped by RUBBERSCREEN_MAX_OVERLAY_ALPHA)
        float hudAlpha = computeHudVignetteAlpha(
                blackGoo, blackIntensity,
                whiteGoo, whiteIntensity,
                rubberscreen, rubberscreenRemainingTicks,
                rubberCaged,
                safeTime);

        return new CoatingFxState(
                primary,
                blackGoo,
                whiteGoo,
                rubberscreen,
                rubberCaged,
                shellArgb,
                specArgb,
                glossAlpha,
                sheenAlpha,
                hudAlpha,
                dripInterval,
                dripRgb
        );
    }

    /** Returns {@code true} iff any 3D shell, iridescent sheen, or HUD overlay should render. */
    public boolean hasAnyVisual() {
        return primaryKind != CoatingKind.NONE
                || blackGooActive
                || whiteGooActive
                || rubberscreenActive
                || rubberCagedActive;
    }

    /** Returns {@code true} iff the 3D glossy black or pearl-white latex shell should render. */
    public boolean hasShellOverlay() {
        return (blackGooActive || whiteGooActive) && ((shellColorArgb >>> 24) > 0);
    }

    /** Returns {@code true} iff the iridescent rubberscreen shimmer pass should render. */
    public boolean hasIridescentSheen() {
        return rubberscreenActive && sheenAlpha > 0.01f;
    }

    /** Returns {@code true} iff the subtle HUD membrane vignette should render. */
    public boolean hasHudOverlay() {
        return hudVignetteAlpha > 0.01f;
    }

    /** Returns {@code true} iff this entity should emit a dripping goo droplet on {@code tickCount}. */
    public boolean shouldDrip(int tickCount) {
        return shouldSpawnDrip(tickCount, dripIntervalTicks);
    }

    /**
     * Computes a smooth iridescent cyan-violet-pearl ARGB color cycling softly over time.
     */
    public static int computeIridescentArgb(float timeSeconds, float alpha) {
        float safeTime = Float.isFinite(timeSeconds) ? timeSeconds : 0.0f;
        float t = 0.5f + 0.5f * (float) Math.sin(safeTime * 2.2);
        int r = lerpChannel(0x68, 0xD2, t);
        int g = lerpChannel(0xF0, 0x98, t);
        int b = lerpChannel(0xFF, 0xFF, t * 0.5f);
        int a = clampByte(Math.round(clamp01(alpha) * 255.0f));
        return (a << 24) | (r << 16) | (g << 8) | b;
    }

    /**
     * Computes the subtle HUD vignette border ARGB color for a resolved coating state.
     */
    public static int computeHudBorderArgb(CoatingKind kind, float alpha, float timeSeconds) {
        float clampedA = clamp01(alpha);
        return switch (kind) {
            case BLACK_LATEX -> withAlpha(0x0B0E16, clampedA);
            case WHITE_LATEX -> withAlpha(0xE8EEF8, clampedA * 0.72f);
            case IRIDESCENT_RUBBERSCREEN -> computeIridescentArgb(timeSeconds, clampedA * 0.78f);
            case CAGED_RUBBER -> withAlpha(CAGED_BORDER_RGB, clampedA);
            case NONE -> 0x00000000;
        };
    }

    /**
     * Computes the drip particle cadence (in ticks) for coated entities: fresher coatings drip
     * slightly faster than fading coatings.
     */
    public static int computeDripIntervalTicks(boolean blackGoo, boolean whiteGoo, float intensity) {
        if (!blackGoo && !whiteGoo) {
            return 0;
        }
        float clamped = clamp01(intensity);
        int span = MAX_DRIP_INTERVAL_TICKS - MIN_DRIP_INTERVAL_TICKS;
        int interval = MAX_DRIP_INTERVAL_TICKS - Math.round(clamped * span);
        return Math.max(MIN_DRIP_INTERVAL_TICKS, Math.min(MAX_DRIP_INTERVAL_TICKS, interval));
    }

    /**
     * Pure-Java tick gate deciding whether a drip particle spawns on {@code entityTickCount}.
     */
    public static boolean shouldSpawnDrip(int entityTickCount, int dripIntervalTicks) {
        return dripIntervalTicks > 0 && entityTickCount > 0 && (entityTickCount % dripIntervalTicks == 0);
    }

    private static float computeHudVignetteAlpha(
            boolean blackGoo,
            float blackIntensity,
            boolean whiteGoo,
            float whiteIntensity,
            boolean rubberscreen,
            int rubberscreenRemainingTicks,
            boolean rubberCaged,
            float timeSeconds
    ) {
        float alpha = 0.0f;
        if (rubberscreen) {
            // Subtle crisp shimmer (keep well below obscuring levels)
            float shimmer = EffectMathV2.computeRubberscreenShimmerAlpha(
                    Math.max(1, rubberscreenRemainingTicks),
                    LatexV2Contracts.RUBBERSCREEN_DURATION_TICKS,
                    timeSeconds);
            alpha = Math.max(alpha, shimmer * 0.55f);
        }
        if (blackGoo) {
            alpha = Math.max(alpha, 0.34f * blackIntensity);
        }
        if (whiteGoo) {
            alpha = Math.max(alpha, 0.28f * whiteIntensity);
        }
        if (rubberCaged) {
            float pulse = 0.85f + 0.15f * (float) Math.sin(timeSeconds * 4.5);
            alpha = Math.max(alpha, 0.48f * pulse);
        }
        return Math.min(LatexV2Contracts.RUBBERSCREEN_MAX_OVERLAY_ALPHA, clamp01(alpha));
    }

    public static int withAlpha(int rgb, float alpha) {
        int a = clampByte(Math.round(clamp01(alpha) * 255.0f));
        return (a << 24) | (rgb & 0x00FFFFFF);
    }

    private static int lerpChannel(int c0, int c1, float t) {
        return clampByte(Math.round(c0 + (c1 - c0) * clamp01(t)));
    }

    private static int clampByte(int v) {
        return Math.max(0, Math.min(255, v));
    }

    private static float clamp01(float v) {
        if (!Float.isFinite(v)) {
            return 0.0f;
        }
        return Math.max(0.0f, Math.min(1.0f, v));
    }
}
