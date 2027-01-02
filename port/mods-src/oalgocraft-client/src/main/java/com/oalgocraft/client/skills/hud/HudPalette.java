package com.oalgocraft.client.skills.hud;

import com.oalgocraft.client.skills.model.SkillNodeState;
import com.oalgocraft.client.skills.model.SkillTier;

/**
 * Shared celestial glassmorphic color palette and pure ARGB math helpers for the
 * animated skills HUD overlay. Pure Java with zero Minecraft or OpenGL dependencies.
 */
public final class HudPalette {
    // Glassmorphic translucent obsidian-indigo surfaces
    public static final int PANEL_BG = 0xCC0B1022;
    public static final int PANEL_BG_TOP = 0xD4101833;
    public static final int PANEL_BG_BOTTOM = 0xCC080C1B;
    public static final int PANEL_SHEEN_TOP = 0x18FFFFFF;
    public static final int PANEL_SHEEN_BOTTOM = 0x00FFFFFF;

    public static final int TOOLTIP_BG_TOP = 0xF0101730;
    public static final int TOOLTIP_BG_BOTTOM = 0xF2080C1A;
    public static final int MODAL_SCRIM = 0xA604060E;
    public static final int MODAL_BG_TOP = 0xF5121830;
    public static final int MODAL_BG_BOTTOM = 0xF50A0E1E;

    // Input, track, and pill fills
    public static final int PILL_BG = 0xB8111932;
    public static final int PILL_BG_HOVER = 0xD61B274C;
    public static final int PILL_BG_ACTIVE = 0xE021315E;
    public static final int PILL_BG_DISABLED = 0x770C101E;
    public static final int INPUT_BG = 0xCC070B18;
    public static final int INPUT_BG_FOCUSED = 0xE00B1228;
    public static final int XP_TRACK_BG = 0xCC060916;

    // Borders & dividers
    public static final int BORDER_SUBTLE = 0x664D6B99;
    public static final int BORDER_DEFAULT = 0x996385BD;
    public static final int BORDER_BRIGHT = 0xDD8FB6F0;
    public static final int DIVIDER = 0x445E7CAD;

    // Accent RGB (24-bit)
    public static final int ACCENT_CELESTIAL_RGB = 0x5DA9E9;
    public static final int ACCENT_STARLIGHT_RGB = 0xE8F0FF;
    public static final int ACCENT_GOLD_RGB = 0xFFE8A3;
    public static final int ACCENT_GOLD_WARM_RGB = 0xF2B138;
    public static final int ACCENT_CRIMSON_RGB = 0xE85D5D;
    public static final int ACCENT_EMERALD_RGB = 0x4CD495;
    public static final int ACCENT_VIOLET_RGB = 0xA77BF3;
    public static final int ACCENT_SLATE_RGB = 0x8A96B0;

    // Text ARGB
    public static final int TEXT_PRIMARY = 0xFFF2F6FF;
    public static final int TEXT_SECONDARY = 0xFFB8C6E0;
    public static final int TEXT_MUTED = 0xFF7D8DAA;
    public static final int TEXT_GOLD = 0xFFFFE8A3;
    public static final int TEXT_WARM = 0xFFF6C453;
    public static final int TEXT_EMERALD = 0xFF6BE5AE;
    public static final int TEXT_CRIMSON = 0xFFF27982;
    public static final int TEXT_DISABLED = 0xFF5D687E;

    // Danger / reset accents
    public static final int DANGER_BG = 0xD43A1420;
    public static final int DANGER_BG_HOVER = 0xEB571C2E;
    public static final int DANGER_BORDER = 0xDDE85D5D;

    private HudPalette() {}

    /** Packs 24-bit RGB with normalized alpha in {@code [0, 1]} into ARGB. */
    public static int withAlpha(int rgb, float alpha01) {
        int a = Math.round(clamp01(alpha01) * 255.0f);
        return (a << 24) | (rgb & 0x00FFFFFF);
    }

    /** Multiplies the alpha channel of an ARGB color by {@code factor} in {@code [0, 1]}. */
    public static int scaleAlpha(int argb, float factor) {
        float f = clamp01(factor);
        int origA = (argb >>> 24) & 0xFF;
        int scaledA = Math.round(origA * f);
        return (scaledA << 24) | (argb & 0x00FFFFFF);
    }

    /** Ensures full opacity on a 24-bit RGB value. */
    public static int opaque(int rgb) {
        return 0xFF000000 | (rgb & 0x00FFFFFF);
    }

    /** Linearly interpolates between two ARGB colors channel-by-channel. */
    public static int lerpArgb(int c0, int c1, float t) {
        float u = clamp01(t);
        int a0 = (c0 >>> 24) & 0xFF;
        int r0 = (c0 >>> 16) & 0xFF;
        int g0 = (c0 >>> 8) & 0xFF;
        int b0 = c0 & 0xFF;

        int a1 = (c1 >>> 24) & 0xFF;
        int r1 = (c1 >>> 16) & 0xFF;
        int g1 = (c1 >>> 8) & 0xFF;
        int b1 = c1 & 0xFF;

        int a = Math.round(a0 + (a1 - a0) * u);
        int r = Math.round(r0 + (r1 - r0) * u);
        int g = Math.round(g0 + (g1 - g0) * u);
        int b = Math.round(b0 + (b1 - b0) * u);
        return (a << 24) | (r << 16) | (g << 8) | b;
    }

    /** Darkens a 24-bit RGB value by {@code brightnessFactor} in {@code [0, 1]}. */
    public static int shadeRgb(int rgb, float brightnessFactor) {
        float f = clamp01(brightnessFactor);
        int r = Math.round(((rgb >>> 16) & 0xFF) * f);
        int g = Math.round(((rgb >>> 8) & 0xFF) * f);
        int b = Math.round((rgb & 0xFF) * f);
        return (r << 16) | (g << 8) | b;
    }

    /** Brightens a 24-bit RGB value toward white by {@code amount} in {@code [0, 1]}. */
    public static int tintTowardWhite(int rgb, float amount) {
        float f = clamp01(amount);
        int r = (rgb >>> 16) & 0xFF;
        int g = (rgb >>> 8) & 0xFF;
        int b = rgb & 0xFF;
        int nr = Math.min(255, Math.round(r + (255 - r) * f));
        int ng = Math.min(255, Math.round(g + (255 - g) * f));
        int nb = Math.min(255, Math.round(b + (255 - b) * f));
        return (nr << 16) | (ng << 8) | nb;
    }

    /** Returns the semantic 24-bit RGB accent color for a skill node state. */
    public static int stateRgb(SkillNodeState state, boolean modMissing) {
        if (modMissing) {
            return ACCENT_CRIMSON_RGB;
        }
        if (state == null) {
            return ACCENT_SLATE_RGB;
        }
        return switch (state) {
            case UNLOCKED -> ACCENT_EMERALD_RGB;
            case AFFORDABLE -> ACCENT_GOLD_RGB;
            case AVAILABLE -> ACCENT_GOLD_WARM_RGB;
            case EXCLUDED -> ACCENT_CRIMSON_RGB;
            case LOCKED -> ACCENT_SLATE_RGB;
        };
    }

    /** Returns the semantic 24-bit RGB accent color for a skill tier chip. */
    public static int tierRgb(SkillTier tier) {
        if (tier == null) {
            return ACCENT_SLATE_RGB;
        }
        return switch (tier) {
            case NEXUS -> ACCENT_GOLD_RGB;
            case KEYSTONE -> ACCENT_GOLD_WARM_RGB;
            case BRIDGE -> ACCENT_STARLIGHT_RGB;
            case NOTABLE -> ACCENT_VIOLET_RGB;
            case MINOR -> ACCENT_CELESTIAL_RGB;
        };
    }

    public static float clamp01(float value) {
        if (!Float.isFinite(value)) {
            return 0.0f;
        }
        return value < 0.0f ? 0.0f : (value > 1.0f ? 1.0f : value);
    }
}
