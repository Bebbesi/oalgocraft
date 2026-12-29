package com.oalgocraft.client.util;

import java.util.Locale;

/**
 * Runtime detection for OalgoCraft's launcher-driven Extreme Potato Mode
 * ({@code -Doalgocraft.potato=true}).
 *
 * <p>When enabled, client hooks skip expensive cosmetic overlays, high-res parallax
 * title/loading textures, eager sound preloading, Vosk native preloading, extra Vulkan
 * swapchain images, animated VRC nameplates, and Ad Astra particles to keep RAM, VRAM,
 * and CPU overhead minimal on 4 GB / Intel UHD machines.
 */
public final class PotatoMode {
    public static final String PROPERTY_NAME = "oalgocraft.potato";

    private static volatile boolean enabled = parseEnabled(System.getProperty(PROPERTY_NAME));

    private PotatoMode() {}

    public static boolean isEnabled() {
        return enabled;
    }

    public static boolean parseEnabled(String raw) {
        if (raw == null || raw.isBlank()) {
            return false;
        }
        String norm = raw.trim().toLowerCase(Locale.ROOT);
        return "true".equals(norm) || "1".equals(norm) || "on".equals(norm);
    }

    public static void setEnabledForTest(boolean value) {
        enabled = value;
    }

    public static void resetForTest() {
        enabled = parseEnabled(System.getProperty(PROPERTY_NAME));
    }
}
