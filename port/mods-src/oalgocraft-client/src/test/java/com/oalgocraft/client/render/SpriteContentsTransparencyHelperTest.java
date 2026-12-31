package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.blaze3d.platform.Transparency;
import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

final class SpriteContentsTransparencyHelperTest {
    @Test
    void captureBeforeClosePrefersExistingCacheThenCtorTransparencyThenLiveCompute() {
        AtomicInteger liveCalls = new AtomicInteger();

        // 1. Existing cached value wins without invoking liveCompute.
        assertEquals(
                Transparency.TRANSLUCENT,
                SpriteContentsTransparencyHelper.captureBeforeClose(
                        Transparency.TRANSLUCENT,
                        Transparency.NONE,
                        () -> false,
                        () -> {
                            liveCalls.incrementAndGet();
                            return Transparency.TRANSPARENT;
                        }));
        assertEquals(0, liveCalls.get());

        // 2. Constructor-computed real Transparency is preserved without re-scanning pixels.
        assertEquals(
                Transparency.TRANSPARENT_AND_TRANSLUCENT,
                SpriteContentsTransparencyHelper.captureBeforeClose(
                        null,
                        Transparency.TRANSPARENT_AND_TRANSLUCENT,
                        () -> false,
                        () -> {
                            liveCalls.incrementAndGet();
                            return Transparency.NONE;
                        }));
        assertEquals(0, liveCalls.get());

        // 3. When ctorTransparency is absent and image is still allocated, computes live Transparency.
        assertEquals(
                Transparency.TRANSLUCENT,
                SpriteContentsTransparencyHelper.captureBeforeClose(
                        null,
                        null,
                        () -> false,
                        () -> {
                            liveCalls.incrementAndGet();
                            return Transparency.TRANSLUCENT;
                        }));
        assertEquals(1, liveCalls.get());
    }

    @Test
    void captureBeforeCloseHandlesClosedOrConcurrentCloseSafely() {
        AtomicBoolean closed = new AtomicBoolean(true);
        assertEquals(
                Transparency.TRANSPARENT,
                SpriteContentsTransparencyHelper.captureBeforeClose(
                        null,
                        null,
                        closed::get,
                        () -> {
                            throw new AssertionError("must not read closed image");
                        }));

        // Concurrent close throws IllegalStateException -> falls back cleanly without crashing.
        assertEquals(
                Transparency.TRANSPARENT,
                SpriteContentsTransparencyHelper.captureBeforeClose(
                        null,
                        null,
                        () -> false,
                        () -> {
                            throw new IllegalStateException("Image is not allocated.");
                        }));
    }

    @Test
    void resolveFallbackReturnsRealSpriteTransparencyWhenUnallocated() {
        assertTrue(SpriteContentsTransparencyHelper.isUnallocated(null));
        assertEquals(
                Transparency.NONE,
                SpriteContentsTransparencyHelper.resolveFallback(Transparency.NONE, Transparency.TRANSLUCENT));
        assertEquals(
                Transparency.TRANSPARENT_AND_TRANSLUCENT,
                SpriteContentsTransparencyHelper.resolveFallback(null, Transparency.TRANSPARENT_AND_TRANSLUCENT));
        assertEquals(
                Transparency.TRANSPARENT,
                SpriteContentsTransparencyHelper.resolveFallback(null, null));
    }

    @Test
    void mixinIsRegisteredClientOnlyAndAppliesToSpriteContents() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertNotNull(in, "oalgocraft_client.mixins.json must be on classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            assertNotNull(client);
            boolean found = false;
            for (var el : client) {
                if ("SpriteContentsTransparencyMixin".equals(el.getAsString())) {
                    found = true;
                    break;
                }
            }
            assertTrue(found, "SpriteContentsTransparencyMixin must be registered in client mixins");
        }
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(
                "net.minecraft.client.renderer.texture.SpriteContents",
                "com.oalgocraft.client.mixin.SpriteContentsTransparencyMixin",
                cls -> false));
        assertFalse(SpriteContentsTransparencyHelper.resolveFallback(Transparency.TRANSLUCENT, null).isOpaque());
    }
}
