package com.latexcraft.v2.mob.v3;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v3.tentacle.AbyssalKrakenSpawnEntity;
import com.latexcraft.v2.mob.v3.tentacle.client.AbyssalKrakenSpawnModel;
import com.latexcraft.v2.mob.v3.tentacle.client.AbyssalKrakenSpawnRenderState;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Track-E verification suite for {@code latexcraft:abyssal_kraken_spawn}:
 * validates model layer baking (all 8 articulated 3-segment tentacles = 24 tentacle bones),
 * 200-tick finite amphibious/grasp/attack/death animation sweep + hostile NaN resilience,
 * strict non-overlapping 64x64 Box-UV coverage with Bliss-calibrated emissive overlay,
 * MC 26.4 entity loot table integrity, and server-side safety hygiene.
 */
class AbyssalKrakenSpawnTest {

    private static Path modRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locatePaths() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        modRoot = cursor;
        assetsRoot = modRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = modRoot.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void modelLayerBakesAll24TentacleBonesAndAnimatesFinitelyAcross200Ticks() {
        assertEquals("latexcraft:abyssal_kraken_spawn",
                AbyssalKrakenSpawnModel.LAYER_LOCATION.model().toString());
        assertEquals("main", AbyssalKrakenSpawnModel.LAYER_LOCATION.layer());

        ModelPart root = AbyssalKrakenSpawnModel.createBodyLayer().bakeRoot();
        assertNotNull(root);
        AbyssalKrakenSpawnModel model = new AbyssalKrakenSpawnModel(root);

        // Confirm all 8 tentacles x 3 articulated segments = 24 distinct tentacle bones exist
        Set<ModelPart> tentacleBones = new HashSet<>();
        for (int i = 0; i < AbyssalKrakenSpawnModel.TENTACLE_COUNT; i++) {
            assertTrue(tentacleBones.add(model.getTentacleBase(i)), "Duplicate base bone " + i);
            assertTrue(tentacleBones.add(model.getTentacleMid(i)), "Duplicate mid bone " + i);
            assertTrue(tentacleBones.add(model.getTentacleTip(i)), "Duplicate tip bone " + i);
        }
        assertEquals(24, tentacleBones.size(), "Expected exactly 24 articulated tentacle bones (8x3)");

        // Distinct land vs liquid swim posture check
        AbyssalKrakenSpawnRenderState landState = new AbyssalKrakenSpawnRenderState();
        landState.ageInTicks = 25.0F;
        landState.swimBlend = 0.0F;
        model.setupAnim(landState);
        float landPitch = model.getBody().xRot;

        AbyssalKrakenSpawnRenderState swimState = new AbyssalKrakenSpawnRenderState();
        swimState.ageInTicks = 25.0F;
        swimState.swimBlend = 1.0F;
        model.setupAnim(swimState);
        float swimPitch = model.getBody().xRot;
        assertTrue(swimPitch > landPitch + 0.90F,
                "Liquid swimming posture must pitch body horizontally into squid glide (land="
                        + landPitch + ", swim=" + swimPitch + ")");

        // Full 200-tick continuous animation sweep across land, swimming, grasp wind-up, lash, and death
        float minTentacleXRot = Float.POSITIVE_INFINITY;
        float maxTentacleXRot = Float.NEGATIVE_INFINITY;
        for (int tick = 0; tick < 200; tick++) {
            AbyssalKrakenSpawnRenderState st = new AbyssalKrakenSpawnRenderState();
            st.ageInTicks = tick;
            st.walkAnimationPos = tick * 0.45F;
            st.walkAnimationSpeed = (tick % 60 < 40) ? 0.75F : 0.0F;
            st.yRot = -40.0F + (tick % 80);
            st.xRot = -20.0F + (tick % 40);
            st.swimBlend = tick >= 80 && tick < 150 ? Math.min(1.0F, (tick - 80) / 15.0F) : 0.0F;
            st.graspCharge = (tick >= 40 && tick < 55) ? ((tick - 40) / 14.0F) : 0.0F;
            st.attackProgress = (tick >= 55 && tick < 70) ? ((tick - 55) / 14.0F) : 0.0F;
            st.deathTime = tick >= 180 ? (tick - 180) : 0.0F;

            model.setupAnim(st);
            assertAllPartsFinite("tick=" + tick, model.allParts());
            float rx = model.getTentacleTip(0).xRot;
            minTentacleXRot = Math.min(minTentacleXRot, rx);
            maxTentacleXRot = Math.max(maxTentacleXRot, rx);
        }
        assertTrue(maxTentacleXRot - minTentacleXRot > 0.35F,
                "Tentacles must visibly undulate across 200 ticks");

        // Hostile NaN / Infinity resilience
        AbyssalKrakenSpawnRenderState nanState = new AbyssalKrakenSpawnRenderState();
        nanState.ageInTicks = Float.NaN;
        nanState.walkAnimationPos = Float.POSITIVE_INFINITY;
        nanState.walkAnimationSpeed = Float.NEGATIVE_INFINITY;
        nanState.yRot = Float.NaN;
        nanState.xRot = Float.NaN;
        nanState.swimBlend = Float.NaN;
        nanState.graspCharge = Float.POSITIVE_INFINITY;
        nanState.attackProgress = Float.NaN;
        nanState.deathTime = Float.NaN;
        model.setupAnim(nanState);
        assertAllPartsFinite("hostile-NaN", model.allParts());
    }

    @Test
    void texturesAreCrisp64x64WithZeroEmptyUvTexelsAndBlissCalibratedEmissive() throws IOException {
        Path diffPath = assetsRoot.resolve("textures/entity/v3/abyssal_kraken_spawn.png");
        Path emisPath = assetsRoot.resolve("textures/entity/v3/abyssal_kraken_spawn_eyes.png");
        assertTrue(Files.isRegularFile(diffPath), "Missing diffuse texture: " + diffPath);
        assertTrue(Files.isRegularFile(emisPath), "Missing emissive texture: " + emisPath);

        BufferedImage diff = ImageIO.read(diffPath.toFile());
        BufferedImage emis = ImageIO.read(emisPath.toFile());
        assertNotNull(diff);
        assertNotNull(emis);
        assertEquals(64, diff.getWidth());
        assertEquals(64, diff.getHeight());
        assertEquals(64, emis.getWidth());
        assertEquals(64, emis.getHeight());

        // Verify all 16 distinct Box-UV boxes are inside 64x64, non-overlapping, and 100% painted
        int[][] uvBoxes = {
                {0, 0, 10, 7, 10},   // lower mantle
                {0, 17, 8, 6, 8},    // mid mantle
                {40, 0, 4, 5, 4},    // spear crown
                {56, 0, 2, 10, 2},   // dorsal ridge
                {32, 17, 5, 6, 4},   // lateral fins
                {0, 31, 8, 5, 8},    // head core
                {50, 17, 1, 3, 3},   // violet eyes
                {32, 27, 9, 1, 2},   // brow crest
                {32, 31, 3, 2, 3},   // beak upper
                {44, 31, 3, 2, 2},   // beak lower
                {0, 44, 3, 6, 3},    // tentacle base std
                {12, 44, 2, 6, 2},   // tentacle mid std
                {20, 44, 1, 5, 1},   // tentacle tip std
                {24, 44, 3, 6, 3},   // tentacle base accent
                {36, 44, 2, 6, 2},   // tentacle mid accent
                {44, 44, 1, 5, 1},   // tentacle tip accent
        };

        Map<Integer, Integer> occupied = new HashMap<>();
        for (int b = 0; b < uvBoxes.length; b++) {
            int u = uvBoxes[b][0], v = uvBoxes[b][1], w = uvBoxes[b][2], h = uvBoxes[b][3], d = uvBoxes[b][4];
            int[][] rects = {
                    {u + d, v, w, d},
                    {u + d + w, v, w, d},
                    {u, v + d, d, h},
                    {u + d, v + d, w, h},
                    {u + d + w, v + d, d, h},
                    {u + 2 * d + w, v + d, w, h}
            };
            for (int[] rect : rects) {
                assertTrue(rect[0] >= 0 && rect[1] >= 0 && rect[0] + rect[2] <= 64 && rect[1] + rect[3] <= 64,
                        "UV rect out of 64x64 bounds for box " + b);
                for (int py = rect[1]; py < rect[1] + rect[3]; py++) {
                    for (int px = rect[0]; px < rect[0] + rect[2]; px++) {
                        int key = (py << 8) | px;
                        assertFalse(occupied.containsKey(key),
                                "Box-UV overlap at (" + px + "," + py + ") between box " + occupied.get(key) + " and " + b);
                        occupied.put(key, b);
                        int alpha = (diff.getRGB(px, py) >>> 24) & 0xFF;
                        assertEquals(255, alpha, "Unpainted transparent texel at (" + px + "," + py + ") in box " + b);
                    }
                }
            }
        }

        // Verify Bliss HDR-safe emissive eye/bioluminescence calibration
        int litPixels = 0;
        for (int y = 0; y < 64; y++) {
            for (int x = 0; x < 64; x++) {
                int argb = emis.getRGB(x, y);
                int a = (argb >>> 24) & 0xFF;
                if (a == 0) {
                    continue;
                }
                litPixels++;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                int b = argb & 0xFF;
                assertTrue(Math.max(r, Math.max(g, b)) <= 235, "Emissive RGB exceeds Bliss cap 235");
                double luma = 0.2126 * r + 0.7152 * g + 0.0722 * b;
                assertTrue(luma <= 210.0, "Emissive over-bloom pixel detected (luma=" + luma + ")");
            }
        }
        assertTrue(litPixels >= 16 && litPixels <= 120,
                "Expected crisp emissive glow pixel budget [16..120], got " + litPixels);
    }

    @Test
    void entityAttributesLootTableAndServerSafetyContractsHold() throws IOException {
        AttributeSupplier.Builder attrs = AbyssalKrakenSpawnEntity.createAttributes();
        assertNotNull(attrs, "createAttributes() must return a non-null AttributeSupplier.Builder");
        assertEquals(44.0, AbyssalKrakenSpawnEntity.MAX_HEALTH, 1e-6);

        // Verify entity class is strictly server-safe (zero client imports, zero vanilla SoundEvents)
        Path entitySrc = modRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v3/tentacle/AbyssalKrakenSpawnEntity.java");
        String src = Files.readString(entitySrc, StandardCharsets.UTF_8);
        assertFalse(src.contains("net.minecraft.client"), "Entity must contain zero client imports");
        assertFalse(src.contains("SoundEvents."), "Entity must use ModSoundsV2/ModSounds, not vanilla placeholders");
        assertTrue(src.contains("removeWhenFarAway"), "Entity must implement despawn hygiene");

        // Validate MC 26.4 loot table
        Path lootPath = dataRoot.resolve("loot_table/entities/abyssal_kraken_spawn.json");
        assertTrue(Files.isRegularFile(lootPath), "Missing loot table: " + lootPath);
        byte[] rawBytes = Files.readAllBytes(lootPath);
        assertFalse(rawBytes.length >= 3
                        && rawBytes[0] == (byte) 0xEF
                        && rawBytes[1] == (byte) 0xBB
                        && rawBytes[2] == (byte) 0xBF,
                "UTF-8 BOM in loot table");
        String raw = new String(rawBytes, StandardCharsets.UTF_8);
        assertFalse(raw.contains("latex_tree_seeds"), "Non-boss mob must never drop latex_tree_seeds");
        assertFalse(raw.contains("\"functions\""), "MC 26.4 loot tables use singular 'modifier', not 'functions'");

        JsonObject loot = JsonParser.parseString(raw).getAsJsonObject();
        assertEquals("minecraft:entity", loot.get("type").getAsString());
        assertEquals("latexcraft:entities/abyssal_kraken_spawn", loot.get("random_sequence").getAsString());

        Set<String> validLatexItems = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        validLatexItems.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);
        JsonArray pools = loot.getAsJsonArray("pools");
        assertTrue(pools.size() >= 4, "Expected >=4 rewarding loot pools");
        for (JsonElement pEl : pools) {
            for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                String name = eEl.getAsJsonObject().get("name").getAsString();
                if (name.startsWith("latexcraft:")) {
                    assertTrue(validLatexItems.contains(name.substring("latexcraft:".length())),
                            "Unknown latexcraft item in loot table: " + name);
                } else {
                    assertTrue(name.startsWith("minecraft:"), "Unexpected item namespace: " + name);
                }
            }
        }
    }

    private static void assertAllPartsFinite(String label, List<ModelPart> parts) {
        assertFalse(parts.isEmpty(), label + " model has no parts");
        for (ModelPart part : parts) {
            assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                    label + " non-finite part position");
            assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                    label + " non-finite part rotation");
            assertTrue(Float.isFinite(part.xScale) && Float.isFinite(part.yScale) && Float.isFinite(part.zScale),
                    label + " non-finite part scale");
        }
    }
}
