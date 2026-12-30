package com.latexcraft.v2.nature;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.66 verification suite for {@link ModNatureV8}:
 * <ul>
 *   <li>All 8 Natural Flora &amp; Rock blocks (3 seamless full blocks + 5 waterlogged sculpted 3D blocks).</li>
 *   <li>All 8 Studio LabPBR 1.3 texture sets (24 opaque 64x64 PNGs): calm normals, satin metallic caps,
 *       strictly zero transparent-pixel emissive leaks, and full-cube seamless wrap + jump-ratio bounds.</li>
 *   <li>Zero axis-aligned AABB overlaps (0 Z-fighting) on all 5 sculpted 3D models, singular MC 26.4
 *       block loot tables ({@code condition} + {@code random_sequence}), 8 {@code v66_*} recipes.</li>
 *   <li>All 8 native MC 26.4 inline worldgen {@code feature} + {@code placed_feature} pairs (0 legacy
 *       {@code "config"} wrapper), {@code _v66_biome_features.json}, and 100% EN/IT parity in
 *       {@code _v66_nature_v8_lang.json}.</li>
 * </ul>
 */
final class NatureV8Test {

    private static final List<String> ALL_8_IDS = ModNatureV8.REGISTERED_BLOCK_IDS;
    private static final List<String> ALL_8_FEATURES = ModNatureV8.WORLDGEN_FEATURE_IDS;
    private static final Set<String> FULL_OPAQUE_STEMS = Set.copyOf(ModNatureV8.FULL_BLOCK_IDS);

    private static Path modRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path fragmentsRoot;

    @BeforeAll
    static void locateModule() {
        Path p = Path.of("").toAbsolutePath();
        while (p != null && !Files.isDirectory(p.resolve("src/main/resources/assets/latexcraft"))) {
            p = p.getParent();
        }
        assertNotNull(p, "Could not locate latexcraft module root");
        modRoot = p;
        assetsRoot = p.resolve("src/main/resources/assets/latexcraft");
        dataRoot = p.resolve("src/main/resources/data/latexcraft");
        fragmentsRoot = p.resolve("src/test/resources/_fragments");
    }

    @Test
    void registryContractWaterloggingLightLevelsAndServerSafetyAreValid() throws IOException {
        assertEquals(8, ALL_8_IDS.size());
        assertEquals(3, ModNatureV8.FULL_BLOCK_IDS.size());
        assertEquals(5, ModNatureV8.WATERLOGGED_NON_FULL_IDS.size());
        assertEquals(8, ALL_8_FEATURES.size());

        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(AquaticFloraBlock.class));
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(GroundFormationBlock.class));
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(WeepingCrystalCurtainBlock.class));

        assertEquals(11, ModNatureV8.LIGHT_LEVELS.get(ModNatureV8.GLOWING_SPORE_BLOSSOM_HANGING_ID));
        assertEquals(10, ModNatureV8.LIGHT_LEVELS.get(ModNatureV8.ABYSSAL_SEA_FAN_TALL_ID));
        assertEquals(7, ModNatureV8.LIGHT_LEVELS.get(ModNatureV8.CRYSTAL_REED_STALK_ID));
        assertEquals(12, ModNatureV8.LIGHT_LEVELS.get(ModNatureV8.OBSIDIAN_CRYSTAL_CLUSTER_TALL_ID));
        assertEquals(9, ModNatureV8.LIGHT_LEVELS.get(ModNatureV8.CRIMSON_VELVET_CAP_FUNGUS_ID));

        String src = readUtf8NoBom(modRoot.resolve("src/main/java/com/latexcraft/v2/nature/ModNatureV8.java"));
        assertFalse(src.contains("import net.minecraft.client."), "ModNatureV8 must stay strictly server-safe");
    }

    @Test
    void allEightLabPbrTextureSetsPassStudioQualitySeamlessnessAndZeroTransparentEmissiveLeaks() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");

        for (String stem : ALL_8_IDS) {
            BufferedImage diff = ImageIO.read(texDir.resolve(stem + ".png").toFile());
            BufferedImage norm = ImageIO.read(texDir.resolve(stem + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(texDir.resolve(stem + "_s.png").toFile());
            assertNotNull(diff, "Missing diffuse: " + stem);
            assertNotNull(norm, "Missing normal: " + stem);
            assertNotNull(spec, "Missing specular: " + stem);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());

            int count = 64 * 64;
            double sumR = 0.0, sumG = 0.0, sumR2 = 0.0, sumG2 = 0.0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int dA = (diff.getRGB(x, y) >>> 24) & 0xFF;
                    int sArgb = spec.getRGB(x, y);
                    int sA = (sArgb >>> 24) & 0xFF;
                    int sR = (sArgb >>> 16) & 0xFF;
                    int sG = (sArgb >>> 8) & 0xFF;
                    if (dA < 255) {
                        assertEquals(255, sA, stem + " transparent emissive leak");
                    }
                    assertTrue(sA >= 1 && sG != 255);
                    if (sG >= 230) {
                        assertTrue(sR <= 190, stem + " harsh metal: " + sR);
                    } else {
                        assertTrue(sR <= 240, stem + " high dielectric: " + sR);
                    }

                    int nArgb = norm.getRGB(x, y);
                    int nA = (nArgb >>> 24) & 0xFF;
                    int nR = (nArgb >>> 16) & 0xFF;
                    int nG = (nArgb >>> 8) & 0xFF;
                    int nB = nArgb & 0xFF;
                    assertTrue(nR >= 100 && nR <= 156 && nG >= 100 && nG <= 156);
                    assertTrue(nB >= 200 && nA >= 180);
                    sumR += nR;
                    sumG += nG;
                    sumR2 += (double) nR * nR;
                    sumG2 += (double) nG * nG;
                }
            }
            double meanR = sumR / count;
            double meanG = sumG / count;
            double stdR = Math.sqrt(Math.max(0.0, (sumR2 / count) - meanR * meanR));
            double stdG = Math.sqrt(Math.max(0.0, (sumG2 / count) - meanG * meanG));
            assertTrue(stdR <= 10.5 && stdG <= 10.5);
            assertTrue(Math.abs(meanR - 128.0) <= 3.0 && Math.abs(meanG - 128.0) <= 3.0);

            if (FULL_OPAQUE_STEMS.contains(stem)) {
                double seamX = 0.0, adjX0 = 0.0, adjX1 = 0.0;
                double seamY = 0.0, adjY0 = 0.0, adjY1 = 0.0;
                for (int i = 0; i < 64; i++) {
                    seamX += rgbDiff(diff.getRGB(0, i), diff.getRGB(63, i));
                    adjX0 += rgbDiff(diff.getRGB(0, i), diff.getRGB(1, i));
                    adjX1 += rgbDiff(diff.getRGB(62, i), diff.getRGB(63, i));
                    seamY += rgbDiff(diff.getRGB(i, 0), diff.getRGB(i, 63));
                    adjY0 += rgbDiff(diff.getRGB(i, 0), diff.getRGB(i, 1));
                    adjY1 += rgbDiff(diff.getRGB(i, 62), diff.getRGB(i, 63));
                }
                double dx = seamX / 64.0;
                double dy = seamY / 64.0;
                double jumpX = dx / (0.5 * ((adjX0 + adjX1) / 64.0) + 0.5);
                double jumpY = dy / (0.5 * ((adjY0 + adjY1) / 64.0) + 0.5);
                assertTrue(dx < 8.0 && dy < 8.0, stem + " wrap seam too high: " + dx + "," + dy);
                assertTrue(jumpX <= 1.35 && jumpY <= 1.35, stem + " jump ratio too high: " + jumpX + "," + jumpY);
            }
        }
    }

    @Test
    void allModelsSingularLootTablesRecipesWorldgenFeaturesAndFragmentsAreValid() throws IOException {
        for (String id : ALL_8_IDS) {
            assertTrue(Files.isRegularFile(assetsRoot.resolve("blockstates/" + id + ".json")));
            assertTrue(Files.isRegularFile(assetsRoot.resolve("models/item/" + id + ".json")));
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + id + ".json")));

            Path blkModelPath = assetsRoot.resolve("models/block/" + id + ".json");
            assertTrue(Files.isRegularFile(blkModelPath));
            if (ModNatureV8.WATERLOGGED_NON_FULL_IDS.contains(id)) {
                JsonObject m = JsonParser.parseString(readUtf8NoBom(blkModelPath)).getAsJsonObject();
                JsonArray elems = m.getAsJsonArray("elements");
                assertNotNull(elems);
                assertTrue(elems.size() >= 8);
                assertZeroAxisAlignedOverlaps(id, elems);
            }

            String lootRaw = readUtf8NoBom(dataRoot.resolve("loot_table/blocks/" + id + ".json"));
            assertFalse(lootRaw.contains("\"conditions\"") || lootRaw.contains("\"functions\""));
            JsonObject loot = JsonParser.parseString(lootRaw).getAsJsonObject();
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, loot.get("random_sequence").getAsString());
            assertEquals("minecraft:survives_explosion",
                    loot.getAsJsonArray("pools").get(0).getAsJsonObject()
                            .getAsJsonObject("condition").get("type").getAsString());

            JsonObject recipe = JsonParser.parseString(
                    readUtf8NoBom(dataRoot.resolve("recipe/v66_" + id + ".json"))).getAsJsonObject();
            assertEquals("latexcraft:" + id, recipe.getAsJsonObject("result").get("id").getAsString());
        }

        for (String fid : ALL_8_FEATURES) {
            String fRaw = readUtf8NoBom(dataRoot.resolve("worldgen/feature/" + fid + ".json"));
            assertFalse(fRaw.contains("\"config\""), fid + " must use inline MC 26.4 feature schema");
            assertTrue(JsonParser.parseString(fRaw).getAsJsonObject().has("type"));

            String pfRaw = readUtf8NoBom(dataRoot.resolve("worldgen/placed_feature/" + fid + ".json"));
            JsonObject pfObj = JsonParser.parseString(pfRaw).getAsJsonObject();
            assertEquals("latexcraft:" + fid, pfObj.get("feature").getAsString());
            assertTrue(pfObj.getAsJsonArray("placement").size() >= 3);
        }

        // Underwater sea-fan garden must place waterlogged=true blocks
        String fanRaw = readUtf8NoBom(dataRoot.resolve("worldgen/feature/v66_abyssal_sea_fan_garden.json"));
        assertTrue(fanRaw.contains("\"waterlogged\": \"true\""));

        // Verify _v66_biome_features.json covers all 8 features cleanly across real biomes
        JsonObject bf = JsonParser.parseString(
                readUtf8NoBom(fragmentsRoot.resolve("_v66_biome_features.json"))).getAsJsonObject();
        assertEquals("vegetal_decoration", bf.get("decoration_step").getAsString());
        JsonArray canonical = bf.getAsJsonArray("canonical_step_order");
        assertEquals(8, canonical.size());
        Set<String> canonicalSet = new LinkedHashSet<>();
        for (JsonElement el : canonical) {
            canonicalSet.add(el.getAsString());
        }
        for (String fid : ALL_8_FEATURES) {
            assertTrue(canonicalSet.contains("latexcraft:" + fid));
        }
        JsonObject biomes = bf.getAsJsonObject("biomes");
        assertEquals(10, biomes.size(), "Expected V8 worldgen features distributed across all 10 biomes");
        Set<String> referenced = new LinkedHashSet<>();
        for (String biomeId : biomes.keySet()) {
            String slug = biomeId.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(dataRoot.resolve("worldgen/biome/" + slug + ".json")));
            for (JsonElement el : biomes.getAsJsonArray(biomeId)) {
                referenced.add(el.getAsString());
            }
        }
        assertEquals(canonicalSet, referenced);

        // Verify _v66_nature_v8_lang.json 100% EN/IT parity
        JsonObject lang = JsonParser.parseString(
                readUtf8NoBom(fragmentsRoot.resolve("_v66_nature_v8_lang.json"))).getAsJsonObject();
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(8, en.size());
        assertEquals(8, it.size());
        for (String id : ALL_8_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(en.has(key) && !en.get(key).getAsString().isBlank());
            assertTrue(it.has(key) && !it.get(key).getAsString().isBlank());
            assertFalse(en.get(key).getAsString().contains("%"));
            assertFalse(it.get(key).getAsString().contains("%"));
        }
    }

    private static void assertZeroAxisAlignedOverlaps(String modelName, JsonArray elems) {
        List<double[]> boxes = new ArrayList<>();
        for (int i = 0; i < elems.size(); i++) {
            JsonObject e = elems.get(i).getAsJsonObject();
            JsonArray f = e.getAsJsonArray("from");
            JsonArray t = e.getAsJsonArray("to");
            double[] b = {
                    f.get(0).getAsDouble(), f.get(1).getAsDouble(), f.get(2).getAsDouble(),
                    t.get(0).getAsDouble(), t.get(1).getAsDouble(), t.get(2).getAsDouble()
            };
            for (int c = 0; c < 3; c++) {
                assertTrue(b[c] >= 0.0 && b[c] < b[c + 3] && b[c + 3] <= 16.0);
            }
            if (!e.has("rotation")) {
                boxes.add(b);
            }
        }
        double eps = 1e-5;
        for (int i = 0; i < boxes.size(); i++) {
            for (int j = i + 1; j < boxes.size(); j++) {
                double[] a = boxes.get(i);
                double[] b = boxes.get(j);
                double ox = Math.min(a[3], b[3]) - Math.max(a[0], b[0]);
                double oy = Math.min(a[4], b[4]) - Math.max(a[1], b[1]);
                double oz = Math.min(a[5], b[5]) - Math.max(a[2], b[2]);
                assertFalse(ox > eps && oy > eps && oz > eps,
                        modelName + " overlap between elements " + i + " & " + j);
            }
        }
    }

    private static double rgbDiff(int argb1, int argb2) {
        int r1 = (argb1 >>> 16) & 0xFF, g1 = (argb1 >>> 8) & 0xFF, b1 = argb1 & 0xFF;
        int r2 = (argb2 >>> 16) & 0xFF, g2 = (argb2 >>> 8) & 0xFF, b2 = argb2 & 0xFF;
        return (Math.abs(r1 - r2) + Math.abs(g1 - g2) + Math.abs(b1 - b2)) / 3.0;
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && (bytes[0] & 0xFF) == 0xEF
                        && (bytes[1] & 0xFF) == 0xBB
                        && (bytes[2] & 0xFF) == 0xBF,
                "UTF-8 BOM forbidden in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }
}
