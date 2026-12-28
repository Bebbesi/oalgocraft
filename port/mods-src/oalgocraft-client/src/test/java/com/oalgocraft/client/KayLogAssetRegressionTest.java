package com.oalgocraft.client;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import org.junit.jupiter.api.Test;

import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Regression guards for KAY client log issues:
 * <ul>
 *   <li>All 7 {@code creatingspace} biomes have AntiqueAtlas tile definitions (fixes 7 client ERRORs).</li>
 *   <li>All 9 {@code simulated} partial models reference {@code simulated:block/*} textures instead of
 *       {@code simulated:item/*} (fixes all 9 rejected block model WARNs with ZERO duplicate-sprite WARNs).</li>
 * </ul>
 */
class KayLogAssetRegressionTest {
    private static final String[] CREATINGSPACE_BIOMES = {
            "venus", "venus_hellground", "moon_cave", "moon_plains",
            "mars_cave", "mars_plains", "space"
    };

    private static final String[] SIMULATED_PARTIAL_MODELS = {
            "/assets/simulated/models/item/creative_physics_staff/core.json",
            "/assets/simulated/models/item/creative_physics_staff/core_glow.json",
            "/assets/simulated/models/item/creative_physics_staff/inner_cube.json",
            "/assets/simulated/models/item/creative_physics_staff/outer_cube.json",
            "/assets/simulated/models/item/creative_physics_staff/ring.json",
            "/assets/simulated/models/item/creative_physics_staff/sigma.json",
            "/assets/simulated/models/item/plunger_launcher/plunger_tether.json",
            "/assets/simulated/models/item/plunger_launcher/spool_joint.json",
            "/assets/simulated/models/item/plunger_launcher/tether_spool.json"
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
    void simulatedPartialModelsUseBlockAtlasWithoutDuplicateSprites() throws Exception {
        assertNotNull(getClass().getResourceAsStream("/assets/simulated/textures/block/zapper_staff.png"),
                "Missing block-atlas texture simulated:block/zapper_staff.png");
        assertNotNull(getClass().getResourceAsStream("/assets/simulated/textures/block/plungerlauncher.png"),
                "Missing block-atlas texture simulated:block/plungerlauncher.png");

        for (String modelPath : SIMULATED_PARTIAL_MODELS) {
            try (InputStream is = getClass().getResourceAsStream(modelPath)) {
                assertNotNull(is, "Missing simulated partial model override: " + modelPath);
                String raw = new String(is.readAllBytes(), StandardCharsets.UTF_8);
                assertFalse(raw.contains("simulated:item/"),
                        "Model " + modelPath + " still references items.png atlas texture!");
                assertTrue(raw.contains("simulated:block/"),
                        "Model " + modelPath + " must reference simulated:block/* texture!");
            }
        }

        // Verify blocks.json does NOT declare duplicate simulated:item/* sprites
        try (InputStream is = getClass().getResourceAsStream("/assets/minecraft/atlases/blocks.json")) {
            assertNotNull(is, "Missing blocks atlas config");
            JsonObject obj = JsonParser.parseReader(new InputStreamReader(is, StandardCharsets.UTF_8)).getAsJsonObject();
            JsonArray sources = obj.getAsJsonArray("sources");
            for (JsonElement el : sources) {
                JsonObject s = el.getAsJsonObject();
                if ("minecraft:single".equals(s.get("type").getAsString())) {
                    String res = s.get("resource").getAsString();
                    assertFalse(res.startsWith("simulated:item/"),
                            "blocks.json must not duplicate item-atlas sprite: " + res);
                }
            }
        }
    }
}
