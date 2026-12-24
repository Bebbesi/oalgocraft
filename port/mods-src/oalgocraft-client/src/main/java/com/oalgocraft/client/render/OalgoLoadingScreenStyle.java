package com.oalgocraft.client.render;

import java.util.Locale;

/**
 * Pure styling, layout, and toggle helpers for the OalgoCraft-themed loading overlay
 * ({@code OalgoLoadingOverlayMixin}).
 *
 * <p>Kill-switch: {@code -Doalgocraft.customLoadingScreen=false}.
 */
public final class OalgoLoadingScreenStyle {
    public static final String ENABLED_PROPERTY = "oalgocraft.customLoadingScreen";

    /** Deep obsidian-navy base background replacing Mojang's harsh red backdrop. */
    public static final int OBSIDIAN_TOP = 0xFF0A0D16;
    public static final int OBSIDIAN_BOTTOM = 0xFF151C2E;
    public static final int VIGNETTE_TINT = 0xFF070910;

    /** Signature OalgoCraft warm gold palette (matching TitleScreenEvents). */
    public static final int GOLD_BRIGHT = 0xFFFFE6A3;
    public static final int GOLD_MAIN = 0xFFE9C77A;
    public static final int GOLD_DEEP = 0xFFC28E36;
    public static final int BAR_TRACK = 0xFF0B0E17;
    public static final int BAR_BORDER = 0xFF6B562E;
    public static final int TEXT_MUTED = 0xFFB8C0D4;

    public static final String TAGLINE = "A JOURNEY THROUGH SIXTEEN AGES";

    private static final boolean ENABLED = parseEnabled(System.getProperty(ENABLED_PROPERTY));

    private OalgoLoadingScreenStyle() {}

    public static boolean isEnabled() {
        return ENABLED;
    }

    static boolean parseEnabled(String raw) {
        if (raw == null || raw.isBlank()) {
            return true;
        }
        String norm = raw.trim().toLowerCase(Locale.ROOT);
        return !("false".equals(norm) || "0".equals(norm) || "off".equals(norm));
    }

    public static int withAlpha(int argb, float alpha) {
        int a = Math.clamp(Math.round(alpha * 255.0F), 0, 255);
        return (argb & 0x00FFFFFF) | (a << 24);
    }

    public static int progressPercent(float progress) {
        return Math.clamp(Math.round(progress * 100.0F), 0, 100);
    }

    public static String formatStatusLine(boolean isReload, float progress) {
        int pct = progressPercent(progress);
        String label = isReload ? "Reloading Resources..." : "Loading OalgoCraft...";
        return label + "  " + pct + "%";
    }

    public static float computeParallaxU(int textureWidth, double parallax, double elapsedMs) {
        int maxU = Math.max(0, textureWidth - 1920);
        if (maxU == 0 || parallax == 0.0) {
            return 0.0F;
        }
        double phase = (elapsedMs * 0.000045 * parallax) % (Math.PI * 2.0);
        return (float) ((0.5 - Math.cos(phase) * 0.5) * maxU);
    }

    public static int computeBarWidth(int guiWidth) {
        int desired = Math.round(guiWidth * 0.46F);
        int maxAllowed = Math.max(120, guiWidth - 40);
        return Math.clamp(desired, Math.min(180, maxAllowed), Math.min(360, maxAllowed));
    }

    public static int computeLogoWidth(int guiWidth, int guiHeight) {
        int maxByWidth = Math.min(460, Math.max(180, guiWidth - 48));
        int maxByHeight = Math.max(180, (int) (guiHeight * 0.18 * (1300.0 / 180.0)));
        return Math.min(maxByWidth, maxByHeight);
    }
}
