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
