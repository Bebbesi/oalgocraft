package com.oalgocraft.client.render;

import java.util.Locale;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import net.minecraft.client.Minecraft;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Reloads only {@code LanguageManager} (leveraging {@code LanguageDiskCache}) instead of
 * triggering a full 30-second {@code Minecraft.reloadResourcePacks()} when switching languages.
 *
 * <p>Adapted from {@code Jerozgen/LanguageReload} (MIT). Kill-switch:
 * {@code -Doalgocraft.fastLanguageReload=false}.
 */
public final class FastLanguageReloader {
    public static final String ENABLED_PROPERTY = "oalgocraft.fastLanguageReload";

    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-client");
    private static final boolean ENABLED = parseEnabled(System.getProperty(ENABLED_PROPERTY));

    private FastLanguageReloader() {}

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

    public static CompletableFuture<Void> reloadLanguageOrFull(Minecraft minecraft) {
        if (!ENABLED || minecraft == null) {
            return minecraft == null ? CompletableFuture.completedFuture(null) : minecraft.reloadResourcePacks();
        }
        long startNanos = System.nanoTime();
        try {
            minecraft.getLanguageManager().onResourceManagerReload(minecraft.getResourceManager());
            minecraft.options.save();
            minecraft.updateTitle();
            if (minecraft.gui != null && minecraft.gui.hud != null) {
                minecraft.gui.hud.getChat().rescaleChat();
            }
            long elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startNanos);
            LOGGER.info(
                    "[oalgocraft-client] Fast language switch to '{}' completed in {}ms (skipped full resource reload)",
                    minecraft.getLanguageManager().getSelected(),
                    elapsedMs);
            return CompletableFuture.completedFuture(null);
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-client] Fast language reload failed, falling back to full resource reload", t);
            return minecraft.reloadResourcePacks();
        }
    }
}
