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
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.resources.Identifier;
import org.junit.jupiter.api.Test;

final class AtlasBaseImageReleaserTest {
    @Test
    void resolvesEnabledProperty() {
        assertTrue(AtlasBaseImageReleaser.resolveEnabled(null));
        assertTrue(AtlasBaseImageReleaser.resolveEnabled(""));
        assertTrue(AtlasBaseImageReleaser.resolveEnabled("true"));
        assertTrue(AtlasBaseImageReleaser.resolveEnabled("1"));
        assertFalse(AtlasBaseImageReleaser.resolveEnabled("false"));
        assertFalse(AtlasBaseImageReleaser.resolveEnabled("OFF"));
        assertFalse(AtlasBaseImageReleaser.resolveEnabled("0"));
    }

    @Test
    void allowlistCoversVerifiedNonReaderAtlasesAndStrictlyExcludesPixelReaderAtlases() {
        assertTrue(AtlasBaseImageReleaser.isSafeToReleaseBaseImages(
                Identifier.withDefaultNamespace("textures/atlas/gui.png")));
        assertTrue(AtlasBaseImageReleaser.isSafeToReleaseBaseImages(
                Identifier.withDefaultNamespace("textures/atlas/particles.png")));
        assertTrue(AtlasBaseImageReleaser.isSafeToReleaseBaseImages(
                Identifier.withDefaultNamespace("textures/atlas/shield_patterns.png")));
        assertTrue(AtlasBaseImageReleaser.isSafeToReleaseBaseImages(
                Identifier.withDefaultNamespace("textures/atlas/chest.png")));
        assertTrue(AtlasBaseImageReleaser.isSafeToReleaseBaseImages(
                Identifier.fromNamespaceAndPath("draconicevolution", "textures/atlas/gui.png")));

        // Strictly keep atlases with known runtime CPU pixel readers
        assertFalse(AtlasBaseImageReleaser.isSafeToReleaseBaseImages(
                Identifier.withDefaultNamespace("textures/atlas/blocks.png")));
        assertFalse(AtlasBaseImageReleaser.isSafeToReleaseBaseImages(
                Identifier.withDefaultNamespace("textures/atlas/items.png")));
        assertFalse(AtlasBaseImageReleaser.isSafeToReleaseBaseImages(
                Identifier.withDefaultNamespace("textures/atlas/paintings.png")));
        // Unknown modded atlases must not be released without explicit audit
        assertFalse(AtlasBaseImageReleaser.isSafeToReleaseBaseImages(
                Identifier.fromNamespaceAndPath("unknownmod", "textures/atlas/custom.png")));
        assertFalse(AtlasBaseImageReleaser.isSafeToReleaseBaseImages(null));
    }

    @Test
    void closeAllUniqueDeduplicatesAliasedBaseImage() {
        AtomicInteger baseCloses = new AtomicInteger();
        AtomicInteger mipCloses = new AtomicInteger();
        AutoCloseable base = baseCloses::incrementAndGet;
        AutoCloseable mip1 = mipCloses::incrementAndGet;

        int closed = AtlasBaseImageReleaser.closeAllUniqueForTest(new AutoCloseable[] {base, mip1, null}, base);
        assertEquals(2, closed);
        assertEquals(1, baseCloses.get());
        assertEquals(1, mipCloses.get());
    }

    @Test
    void mixinIsRegisteredClientOnly() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertNotNull(in, "oalgocraft_client.mixins.json must be on classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            assertNotNull(client);
            boolean found = false;
            for (var el : client) {
                if ("TextureAtlasBaseImageReleaseMixin".equals(el.getAsString())) {
                    found = true;
                    break;
                }
            }
            assertTrue(found, "TextureAtlasBaseImageReleaseMixin must be registered in client mixins");
        }
    }
}
