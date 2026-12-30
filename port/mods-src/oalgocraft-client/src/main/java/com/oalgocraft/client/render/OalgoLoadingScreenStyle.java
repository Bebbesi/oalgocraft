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
    public static final int GOLD_PERCENT = 0xFFF2C96B;
    public static final int GOLD_DEEP = 0xFFC28E36;
    public static final int BAR_TRACK = 0xFF0B0E17;
    public static final int BAR_BORDER = 0xFF6B562E;
    public static final int PIXEL_SHADOW = 0xFF06080E;
    public static final int TEXT_MUTED = 0xFFB8C0D4;

    public static final int PIXEL_GLYPH_WIDTH = 5;
    public static final int PIXEL_GLYPH_HEIGHT = 7;
    public static final int PIXEL_GLYPH_SPACING = 1;

    /**
     * Crisp 5x7 bitmap glyphs for '0'..'9' and '%' (bits 4..0 = columns 0..4), rendered directly
     * via {@code GuiGraphicsExtractor.fill} so live loading percentage is always sharp even before
     * {@code FontManager} finishes loading the font atlas.
     */
    private static final byte[][] PIXEL_DIGITS = {
            // '0'
            {0b01110, 0b10001, 0b10011, 0b10101, 0b11001, 0b10001, 0b01110},
            // '1'
            {0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110},
            // '2'
            {0b01110, 0b10001, 0b00001, 0b00110, 0b01000, 0b10000, 0b11111},
            // '3'
            {0b01110, 0b10001, 0b00001, 0b00110, 0b00001, 0b10001, 0b01110},
            // '4'
            {0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010},
            // '5'
            {0b11111, 0b10000, 0b11110, 0b00001, 0b00001, 0b10001, 0b01110},
            // '6'
            {0b00110, 0b01000, 0b10000, 0b11110, 0b10001, 0b10001, 0b01110},
            // '7'
            {0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b01000, 0b01000},
            // '8'
            {0b01110, 0b10001, 0b10001, 0b01110, 0b10001, 0b10001, 0b01110},
            // '9'
            {0b01110, 0b10001, 0b10001, 0b01111, 0b00001, 0b00010, 0b01100},
    };
    private static final byte[] PIXEL_PERCENT = {
            0b11001, 0b11010, 0b00100, 0b00100, 0b01011, 0b10011, 0b00000
    };
    private static final byte[] PIXEL_SPACE = {
            0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b00000
    };
    private static final byte[] PIXEL_A = {
            0b01110, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001
    };
    private static final byte[] PIXEL_B = {
            0b11110, 0b10001, 0b10001, 0b11110, 0b10001, 0b10001, 0b11110
    };
    private static final byte[] PIXEL_E = {
            0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b11111
    };
    private static final byte[] PIXEL_S = {
            0b01111, 0b10000, 0b10000, 0b01110, 0b00001, 0b00001, 0b11110
    };
    private static final byte[] PIXEL_T = {
            0b11111, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100
    };

    public static final String TAGLINE = "A JOURNEY THROUGH SIXTEEN AGES";
    public static final String WATERMARK_TEXT = "BETA TEST";
    public static final double TITLE_PARALLAX_SPEED = 0.000035;
    public static final double LOADING_PARALLAX_SPEED = 0.000045;

    private static final boolean ENABLED = parseEnabled(System.getProperty(ENABLED_PROPERTY));

    private OalgoLoadingScreenStyle() {}

    public static boolean isEnabled() {
        return ENABLED;
    }

    /**
     * Title/loading artwork ({@code sky.png}, {@code far.png}, {@code near.png}, {@code logo.png},
     * ~36.5 MiB RGBA) must only be released once the player enters a world and no loading overlay
     * is drawing them, avoiding re-decode/re-upload stalls when opening Options or Singleplayer.
     */
    public static boolean shouldReleaseTitleTextures(boolean hasLevel, boolean overlayActive) {
        return hasLevel && !overlayActive;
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

    public static String formatPercentText(float progress) {
        return progressPercent(progress) + "%";
    }

    /**
     * {@code Minecraft.font} glyphs are only guaranteed to be loaded after {@code reload.isDone()}.
     * Drawing font strings earlier during Phase 2 produces missing-glyph tofu boxes.
     */
    public static boolean shouldUseMinecraftFont(boolean reloadDone) {
        return reloadDone;
    }

    /**
     * Returns the 7-row 5-bit bitmap for {@code '0'..'9'}, {@code '%'}, {@code ' '}, or supported
     * watermark letters ({@code A, B, E, S, T}), or {@code null} for unsupported characters.
     */
    public static byte[] pixelGlyphRows(char c) {
        if (c >= '0' && c <= '9') {
            return PIXEL_DIGITS[c - '0'];
        }
        return switch (Character.toUpperCase(c)) {
            case '%' -> PIXEL_PERCENT;
            case ' ' -> PIXEL_SPACE;
            case 'A' -> PIXEL_A;
            case 'B' -> PIXEL_B;
            case 'E' -> PIXEL_E;
            case 'S' -> PIXEL_S;
            case 'T' -> PIXEL_T;
            default -> null;
        };
    }

    public static int measurePixelTextWidth(String text, int scale) {
        if (text == null || text.isEmpty() || scale <= 0) {
            return 0;
        }
        int len = text.length();
        return (len * PIXEL_GLYPH_WIDTH + (len - 1) * PIXEL_GLYPH_SPACING) * scale;
    }

    @FunctionalInterface
    public interface PixelFillSink {
        void fill(int x0, int y0, int x1, int y1, int argb);
    }

    /**
     * Renders a centered 5x7 pixel-art string with a 1px dark drop shadow using {@code sink} —
     * zero {@code FontManager} dependency.
     */
    public static void drawCenteredPixelText(
            String text, int centerX, int topY, int scale, int fgColor, int shadowColor, PixelFillSink sink) {
        if (text == null || text.isEmpty() || scale <= 0 || sink == null) {
            return;
        }
        int totalWidth = measurePixelTextWidth(text, scale);
        drawPixelText(text, centerX - totalWidth / 2, topY, scale, fgColor, shadowColor, sink);
    }

    /**
     * Renders a right-aligned 5x7 pixel-art string with a 1px dark drop shadow using {@code sink}
     * — zero {@code FontManager} dependency.
     */
    public static void drawRightAlignedPixelText(
            String text, int rightX, int topY, int scale, int fgColor, int shadowColor, PixelFillSink sink) {
        if (text == null || text.isEmpty() || scale <= 0 || sink == null) {
            return;
        }
        int totalWidth = measurePixelTextWidth(text, scale);
        drawPixelText(text, rightX - totalWidth, topY, scale, fgColor, shadowColor, sink);
    }

    /**
     * Renders a left-aligned 5x7 pixel-art string with a 1px dark drop shadow using {@code sink}
     * — zero {@code FontManager} dependency.
     */
    public static void drawPixelText(
            String text, int leftX, int topY, int scale, int fgColor, int shadowColor, PixelFillSink sink) {
        if (text == null || text.isEmpty() || scale <= 0 || sink == null) {
            return;
        }
        // Coalesce contiguous horizontal lit bits per row (all shadow runs first, then all fg runs),
        // producing identical pixel coverage with ~3-4x fewer fill quads per frame.
        drawPixelTextPass(text, leftX + scale, topY + scale, scale, shadowColor, sink);
        drawPixelTextPass(text, leftX, topY, scale, fgColor, sink);
    }

    private static void drawPixelTextPass(
            String text, int leftX, int topY, int scale, int color, PixelFillSink sink) {
        int cursorX = leftX;
        int stepX = (PIXEL_GLYPH_WIDTH + PIXEL_GLYPH_SPACING) * scale;
        int len = text.length();

        for (int idx = 0; idx < len; idx++) {
            byte[] rows = pixelGlyphRows(text.charAt(idx));
            if (rows != null) {
                for (int row = 0; row < PIXEL_GLYPH_HEIGHT; row++) {
                    int bits = rows[row];
                    if (bits == 0) {
                        continue;
                    }
                    int py = topY + row * scale;
                    int py1 = py + scale;
                    int col = 0;
                    while (col < PIXEL_GLYPH_WIDTH) {
                        while (col < PIXEL_GLYPH_WIDTH
                                && (bits & (1 << (PIXEL_GLYPH_WIDTH - 1 - col))) == 0) {
                            col++;
                        }
                        if (col >= PIXEL_GLYPH_WIDTH) {
                            break;
                        }
                        int runStart = col;
                        while (col < PIXEL_GLYPH_WIDTH
                                && (bits & (1 << (PIXEL_GLYPH_WIDTH - 1 - col))) != 0) {
                            col++;
                        }
                        sink.fill(
                                cursorX + runStart * scale,
                                py,
                                cursorX + col * scale,
                                py1,
                                color);
                    }
                }
            }
            cursorX += stepX;
        }
    }

    public static float computeParallaxU(int textureWidth, double parallax, double elapsedMs) {
        return computeParallaxU(textureWidth, parallax, elapsedMs, LOADING_PARALLAX_SPEED);
    }

    public static float computeParallaxU(int textureWidth, double parallax, double elapsedMs, double speed) {
        int maxU = Math.max(0, textureWidth - 1920);
        if (maxU == 0 || parallax == 0.0 || speed == 0.0) {
            return 0.0F;
        }
        double phase = (elapsedMs * speed * parallax) % (Math.PI * 2.0);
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
