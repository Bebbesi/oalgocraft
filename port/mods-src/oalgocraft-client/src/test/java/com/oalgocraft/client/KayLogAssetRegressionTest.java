package com.oalgocraft.client;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import org.junit.jupiter.api.Test;

import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Regression guards for KAY client log issues:
 * <ul>
 *   <li>All 7 {@code creatingspace} biomes have AntiqueAtlas tile definitions (fixes 7 client ERRORs).</li>
 *   <li>Both {@code simulated} item textures referenced by block models are included in {@code blocks.json}
 *       (fixes 9 rejected block model WARNs).</li>
 * </ul>
 */
class KayLogAssetRegressionTest {
    private static final String[] CREATINGSPACE_BIOMES = {
            "venus", "venus_hellground", "moon_cave", "moon_plains",
            "mars_cave", "mars_plains", "space"
    };

    @Test
    void creatingSpaceBiomesHaveValidAntiqueAtlasTileMappings() throws Exception {
        for (String biome : CREATINGSPACE_BIOMES) {
            String path = "/assets/creatingspace/atlas/tiles/" + biome + ".json";
            try (InputStream is = getClass().getResourceAsStream(path)) {
                assertNotNull(is, "Missing AntiqueAtlas tile mapping: " + path);
                JsonObject obj = JsonParser.parseReader(new InputStreamReader(is, StandardCharsets.UTF_8)).getAsJsonObject();
                assertEquals(1, obj.get("version").getAsInt(), "Invalid version in " + path);
                String texSet = obj.get("texture_set").getAsString();
                assertTrue(texSet.startsWith("antiqueatlas:"), "Unexpected texture_set in " + path + ": " + texSet);
            }
        }
    }

    @Test
    void blocksAtlasIncludesSimulatedBlockModelSprites() throws Exception {
        String path = "/assets/minecraft/atlases/blocks.json";
        try (InputStream is = getClass().getResourceAsStream(path)) {
            assertNotNull(is, "Missing blocks atlas config: " + path);
            JsonObject obj = JsonParser.parseReader(new InputStreamReader(is, StandardCharsets.UTF_8)).getAsJsonObject();
            JsonArray sources = obj.getAsJsonArray("sources");
            Set<String> singles = new HashSet<>();
            for (JsonElement el : sources) {
                JsonObject s = el.getAsJsonObject();
                if ("minecraft:single".equals(s.get("type").getAsString())) {
                    singles.add(s.get("resource").getAsString());
                }
            }
            assertTrue(singles.contains("simulated:item/zapper_staff"), "Missing simulated:item/zapper_staff");
            assertTrue(singles.contains("simulated:item/plungerlauncher"), "Missing simulated:item/plungerlauncher");
        }
    }
}
