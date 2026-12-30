package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

final class OalgoLoadingAndLanguageTest {
    @Test
    void loadingScreenStyleKillSwitchAndFormatting() {
        assertTrue(OalgoLoadingScreenStyle.parseEnabled(null));
        assertTrue(OalgoLoadingScreenStyle.parseEnabled(""));
        assertTrue(OalgoLoadingScreenStyle.parseEnabled("true"));
        assertFalse(OalgoLoadingScreenStyle.parseEnabled("false"));
        assertFalse(OalgoLoadingScreenStyle.parseEnabled("0"));
        assertFalse(OalgoLoadingScreenStyle.parseEnabled("off"));

        assertEquals(0, OalgoLoadingScreenStyle.progressPercent(-0.2F));
        assertEquals(42, OalgoLoadingScreenStyle.progressPercent(0.424F));
        assertEquals(100, OalgoLoadingScreenStyle.progressPercent(1.5F));

        assertEquals("Loading OalgoCraft...  0%", OalgoLoadingScreenStyle.formatStatusLine(false, 0.0F));
        assertEquals("Loading OalgoCraft...  73%", OalgoLoadingScreenStyle.formatStatusLine(false, 0.73F));
        assertEquals("Reloading Resources...  100%", OalgoLoadingScreenStyle.formatStatusLine(true, 1.0F));
        assertEquals("0%", OalgoLoadingScreenStyle.formatPercentText(0.0F));
        assertEquals("42%", OalgoLoadingScreenStyle.formatPercentText(0.42F));
        assertEquals("100%", OalgoLoadingScreenStyle.formatPercentText(1.0F));
    }

    @Test
    void pixelArtPercentRendererAndFontReadinessGuard() {
        // Font must never be used while resource reload is still in progress (prevents tofu boxes)
        assertFalse(OalgoLoadingScreenStyle.shouldUseMinecraftFont(false));
        assertTrue(OalgoLoadingScreenStyle.shouldUseMinecraftFont(true));

        // All digits '0'..'9' and '%' have valid 7-row bitmaps
        for (char c = '0'; c <= '9'; c++) {
            byte[] rows = OalgoLoadingScreenStyle.pixelGlyphRows(c);
            assertNotNull(rows, "Missing pixel glyph for digit " + c);
            assertEquals(7, rows.length);
        }
        assertNotNull(OalgoLoadingScreenStyle.pixelGlyphRows('%'));
        assertEquals(7, OalgoLoadingScreenStyle.pixelGlyphRows('%').length);

        // Width calculation: "100%" = 4 glyphs * 5 + 3 gaps * 1 = 23px at scale 1
        assertEquals(23, OalgoLoadingScreenStyle.measurePixelTextWidth("100%", 1));
        assertEquals(46, OalgoLoadingScreenStyle.measurePixelTextWidth("100%", 2));

        // Verify shadow + foreground fills are emitted within centered bounds
        AtomicInteger fillCalls = new AtomicInteger();
        int centerX = 200;
        int topY = 100;
        OalgoLoadingScreenStyle.drawCenteredPixelText(
                "100%",
                centerX,
                topY,
                1,
                OalgoLoadingScreenStyle.GOLD_PERCENT,
                OalgoLoadingScreenStyle.PIXEL_SHADOW,
                (x0, y0, x1, y1, argb) -> {
                    assertTrue(x1 > x0 && y1 > y0);
                    assertTrue(x0 >= centerX - 15 && x1 <= centerX + 15);
                    assertTrue(y0 >= topY && y1 <= topY + 8);
                    fillCalls.incrementAndGet();
                });
        assertTrue(fillCalls.get() > 10, "Expected coalesced shadow + fg runs for '100%'");
    }

    @Test
    void runLengthPixelTextMatchesPixelByPixelAndCutsQuadCount() {
        String sample = "BETA TEST";
        int w = OalgoLoadingScreenStyle.measurePixelTextWidth(sample, 1) + 4;
        int h = OalgoLoadingScreenStyle.PIXEL_GLYPH_HEIGHT + 4;
        int[] coalescedFg = new int[w * h];
        int[] coalescedSh = new int[w * h];
        int[] refFg = new int[w * h];
        int[] refSh = new int[w * h];
        int fg = 0xFFE9C77A;
        int sh = 0xFF06080E;
        AtomicInteger coalescedCalls = new AtomicInteger();
        OalgoLoadingScreenStyle.drawPixelText(sample, 1, 1, 1, fg, sh, (x0, y0, x1, y1, argb) -> {
            coalescedCalls.incrementAndGet();
            int[] dst = argb == fg ? coalescedFg : coalescedSh;
            for (int y = y0; y < y1; y++) {
                for (int x = x0; x < x1; x++) {
                    dst[y * w + x] = argb;
                }
            }
        });
        int uncoalescedCalls = 0;
        int cursorX = 1;
        for (int i = 0; i < sample.length(); i++) {
            byte[] rows = OalgoLoadingScreenStyle.pixelGlyphRows(sample.charAt(i));
            if (rows != null) {
                for (int r = 0; r < OalgoLoadingScreenStyle.PIXEL_GLYPH_HEIGHT; r++) {
                    for (int c = 0; c < OalgoLoadingScreenStyle.PIXEL_GLYPH_WIDTH; c++) {
                        if ((rows[r] & (1 << (OalgoLoadingScreenStyle.PIXEL_GLYPH_WIDTH - 1 - c))) != 0) {
                            int px = cursorX + c;
                            int py = 1 + r;
                            refSh[(py + 1) * w + (px + 1)] = sh;
                            refFg[py * w + px] = fg;
                            uncoalescedCalls += 2;
                        }
                    }
                }
            }
            cursorX += OalgoLoadingScreenStyle.PIXEL_GLYPH_WIDTH + OalgoLoadingScreenStyle.PIXEL_GLYPH_SPACING;
        }
        org.junit.jupiter.api.Assertions.assertArrayEquals(refFg, coalescedFg);
        org.junit.jupiter.api.Assertions.assertArrayEquals(refSh, coalescedSh);
        assertTrue(coalescedCalls.get() <= (uncoalescedCalls * 6) / 10,
                "Expected >=40% quad reduction: coalesced=" + coalescedCalls.get() + " vs raw=" + uncoalescedCalls);
    }

    @Test
    void betaTestWatermarkRendersBottomRight() {
        assertEquals("BETA TEST", OalgoLoadingScreenStyle.WATERMARK_TEXT);
        for (char c : "BETA TESTbeta test".toCharArray()) {
            byte[] rows = OalgoLoadingScreenStyle.pixelGlyphRows(c);
            assertNotNull(rows, "Missing pixel glyph for '" + c + "'");
            assertEquals(7, rows.length);
        }
        assertEquals(53, OalgoLoadingScreenStyle.measurePixelTextWidth("BETA TEST", 1));

        AtomicInteger fillCalls = new AtomicInteger();
        int rightX = 400;
        int topY = 200;
        OalgoLoadingScreenStyle.drawRightAlignedPixelText(
                OalgoLoadingScreenStyle.WATERMARK_TEXT,
                rightX,
                topY,
                1,
                OalgoLoadingScreenStyle.GOLD_MAIN,
                OalgoLoadingScreenStyle.PIXEL_SHADOW,
                (x0, y0, x1, y1, argb) -> {
                    assertTrue(x1 > x0 && y1 > y0);
                    assertTrue(x0 >= rightX - 53 && x1 <= rightX + 1);
                    assertTrue(y0 >= topY && y1 <= topY + 8);
                    fillCalls.incrementAndGet();
                });
        assertTrue(fillCalls.get() > 30, "Expected coalesced shadow + fg runs for 'BETA TEST'");
    }

    @Test
    void titleTextureReleaseAndParallaxSpeedHelpers() {
        assertFalse(OalgoLoadingScreenStyle.shouldReleaseTitleTextures(false, false));
        assertFalse(OalgoLoadingScreenStyle.shouldReleaseTitleTextures(false, true));
        assertFalse(OalgoLoadingScreenStyle.shouldReleaseTitleTextures(true, true));
        assertTrue(OalgoLoadingScreenStyle.shouldReleaseTitleTextures(true, false));

        float loadingU = OalgoLoadingScreenStyle.computeParallaxU(3840, 0.32, 25_000.0);
        float titleU = OalgoLoadingScreenStyle.computeParallaxU(
                3840, 0.32, 25_000.0, OalgoLoadingScreenStyle.TITLE_PARALLAX_SPEED);
        assertTrue(loadingU >= 0.0F && loadingU <= 1920.0F);
        assertTrue(titleU >= 0.0F && titleU <= 1920.0F);
        assertTrue(titleU != loadingU);
        assertEquals(0.0F, OalgoLoadingScreenStyle.computeParallaxU(3840, 0.32, 25_000.0, 0.0));
    }

    @Test
    void loadingScreenLayoutAndColorHelpersStayBounded() {
        assertEquals(0x80E9C77A, OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.GOLD_MAIN, 0.5F));
        assertEquals(0x00E9C77A, OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.GOLD_MAIN, -1.0F));
        assertEquals(0xFFE9C77A, OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.GOLD_MAIN, 2.0F));

        assertEquals(0.0F, OalgoLoadingScreenStyle.computeParallaxU(1920, 0.32, 10_000.0));
        float u = OalgoLoadingScreenStyle.computeParallaxU(3840, 0.32, 25_000.0);
        assertTrue(u >= 0.0F && u <= 1920.0F);

        int bar720p = OalgoLoadingScreenStyle.computeBarWidth(640);
        int bar4k = OalgoLoadingScreenStyle.computeBarWidth(1920);
        assertTrue(bar720p >= 180 && bar720p <= 360);
        assertEquals(360, bar4k);

        int logoWidth = OalgoLoadingScreenStyle.computeLogoWidth(640, 360);
        assertTrue(logoWidth >= 180 && logoWidth <= 460);
    }

    @Test
    void fastLanguageReloaderKillSwitchDefaultsEnabled() {
        assertTrue(FastLanguageReloader.isEnabled());
        assertTrue(FastLanguageReloader.parseEnabled(null));
        assertTrue(FastLanguageReloader.parseEnabled("true"));
        assertFalse(FastLanguageReloader.parseEnabled("false"));
        assertFalse(FastLanguageReloader.parseEnabled("0"));
        assertFalse(FastLanguageReloader.parseEnabled("off"));
    }

    @Test
    void mixinsAreRegisteredClientOnly() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertNotNull(in);
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            Set<String> names = new HashSet<>();
            for (var el : client) {
                names.add(el.getAsString());
            }
            assertTrue(names.contains("OalgoLoadingOverlayMixin"));
            assertTrue(names.contains("LanguageSelectScreenMixin"));
        }
    }
}
