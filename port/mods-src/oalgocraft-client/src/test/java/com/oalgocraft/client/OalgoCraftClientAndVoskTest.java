package com.oalgocraft.client;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import net.minecraft.resources.Identifier;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.fml.common.Mod;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

final class OalgoCraftClientAndVoskTest {
    @Test
    void modMetadataAndStartupSoundConfigMatch() throws Exception {
        assertEquals("oalgocraft_client", OalgoCraftClient.MOD_ID);
        Mod modAnnotation = OalgoCraftClient.class.getAnnotation(Mod.class);
        assertNotNull(modAnnotation, "@Mod annotation must be present on OalgoCraftClient");
        assertArrayEquals(new Dist[] { Dist.CLIENT }, modAnnotation.dist(),
                "oalgocraft_client @Mod must be restricted to Dist.CLIENT");
        Identifier soundId = Identifier.fromNamespaceAndPath(OalgoCraftClient.MOD_ID, "pegi18");
        assertEquals("oalgocraft_client:pegi18", soundId.toString());

        ClassLoader cl = getClass().getClassLoader();
        try (var in = cl.getResourceAsStream("assets/oalgocraft_client/sounds.json")) {
            assertNotNull(in, "sounds.json must be on classpath");
            JsonObject sounds = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            assertTrue(sounds.has("pegi18"), "sounds.json must declare pegi18");
            JsonArray entries = sounds.getAsJsonObject("pegi18").getAsJsonArray("sounds");
            assertEquals(1, entries.size());
            assertEquals("oalgocraft_client:pegi18", entries.get(0).getAsJsonObject().get("name").getAsString());
        }

        try (var in = cl.getResourceAsStream("META-INF/neoforge.mods.toml")) {
            assertNotNull(in, "neoforge.mods.toml must be on classpath");
            String toml = new String(in.readAllBytes(), StandardCharsets.UTF_8);
            assertTrue(toml.contains("config = \"oalgocraft_client.mixins.json\""));
            assertTrue(toml.contains("side = \"CLIENT\""));
            assertTrue(toml.contains("[\"lithium:options\"]"));
            assertTrue(toml.contains("\"mixin.world.raycast\" = false"));
        }
    }

    @Test
    void mixinConfigListsValidClientMixinsAndGuardsOptionalMods() throws Exception {
        ClassLoader cl = getClass().getClassLoader();
        try (var in = cl.getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertNotNull(in, "oalgocraft_client.mixins.json must be on classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            assertEquals("JAVA_25", root.get("compatibilityLevel").getAsString());
            assertEquals("com.oalgocraft.client.mixin.OalgoClientMixinPlugin", root.get("plugin").getAsString());
            assertFalse(root.has("mixins"), "client-only mod must not declare common mixins");
            assertFalse(root.has("server"), "client-only mod must not declare server mixins");

            String pkg = root.get("package").getAsString();
            JsonArray client = root.getAsJsonArray("client");
            assertNotNull(client);
            assertTrue(client.size() > 0);
            for (var el : client) {
                String className = pkg + "." + el.getAsString();
                assertNotNull(cl.getResource(className.replace('.', '/') + ".class"),
                        "Missing compiled mixin class: " + className);
            }
        }

        // Optional mod mixins must return false when their target class is absent from the classpath.
        OalgoClientMixinPlugin plugin = new OalgoClientMixinPlugin();
        assertFalse(plugin.shouldApplyMixin(
                "com.example.absent.ModTarget",
                "com.oalgocraft.client.mixin.DhDynamicLoadedRadiusMixin"));
        assertFalse(plugin.shouldApplyMixin(
                "com.example.absent.ModTarget",
                "com.oalgocraft.client.mixin.AdAstraTooltipsMixin"));
        assertFalse(plugin.shouldApplyMixin(
                "com.example.absent.ModTarget",
                "com.oalgocraft.client.mixin.JeiCraftingStationsMixin"));
        assertFalse(plugin.shouldApplyMixin(
                "com.example.absent.ModTarget",
                "com.oalgocraft.client.mixin.JeiAnvilRecipeAbortMixin"));
        assertFalse(plugin.shouldApplyMixin(
                "com.example.absent.ModTarget",
                "com.oalgocraft.client.mixin.CpmVBuffersMixin"));
        assertTrue(plugin.shouldApplyMixin(
                "java.lang.Object",
                "com.oalgocraft.client.mixin.CpmVBuffersMixin"));
        assertFalse(plugin.shouldApplyMixin(
                "com.example.absent.ModTarget",
                "com.oalgocraft.client.mixin.VeilGpuShaderSourceMixin"));
        assertTrue(plugin.shouldApplyMixin(
                "java.lang.Object",
                "com.oalgocraft.client.mixin.VeilGpuShaderSourceMixin"));
        // Core MC/NeoForge mixins are always applied.
        assertTrue(plugin.shouldApplyMixin(
                "net.minecraft.client.sounds.SoundManager",
                "com.oalgocraft.client.mixin.SoundManagerMixin"));
    }

    @Test
    void voskNativeFileNamesAndDirectorySelection() {
        assertEquals(
                List.of("libwinpthread-1.dll", "libgcc_s_seh-1.dll", "libstdc++-6.dll", "libvosk.dll"),
                VoskNatives.nativeFileNames(true, false));
        assertEquals(
                List.of("libvosk.dylib"),
                VoskNatives.nativeFileNames(false, true));
        assertEquals(
                List.of("libvosk.so"),
                VoskNatives.nativeFileNames(false, false));

        Path gameDir = Path.of("instance");
        assertEquals(
                gameDir.resolve("natives").resolve("vosk").resolve("win32-x86-64"),
                VoskNatives.nativesDir(gameDir, "win32-x86-64"));
        assertEquals(
                gameDir.resolve("natives").resolve("vosk").resolve("linux-x86-64"),
                VoskNatives.nativesDir(gameDir, "linux-x86-64"));
    }

    @Test
    void voskNeedsExtractHandlesMissingSizeMismatchAndMatch(@TempDir Path tempDir) throws Exception {
        Path lib = tempDir.resolve("libvosk.dll");

        // Missing file always extracts.
        assertTrue(VoskNatives.needsExtract(lib, 5L));
        // Unknown or invalid expected size always extracts.
        Files.write(lib, new byte[] {1, 2, 3, 4, 5});
        assertTrue(VoskNatives.needsExtract(lib, 0L));
        assertTrue(VoskNatives.needsExtract(lib, -1L));
        // Size mismatch extracts.
        assertTrue(VoskNatives.needsExtract(lib, 6L));
        // Exact size match skips re-extraction.
        assertFalse(VoskNatives.needsExtract(lib, 5L));
        // Directory path is never treated as an extracted file.
        assertTrue(VoskNatives.needsExtract(tempDir, 5L));
    }
}
