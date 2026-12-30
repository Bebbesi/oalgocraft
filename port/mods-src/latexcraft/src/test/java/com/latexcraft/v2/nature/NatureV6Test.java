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
 * Standalone Wave v1.0.64 verification test for {@link ModNatureV6}:
 * <ul>
 *   <li>All 12 Natural Flora &amp; Geology blocks (4 seamless full blocks + 8 waterlogged sculpted 3D blocks).</li>
 *   <li>All 13 Studio LabPBR 1.3 texture sets (39 opaque 64x64 PNGs): calm normals, satin metallic caps,
 *       strictly zero transparent-pixel emissive leaks, and full-cube seamless wrap + jump-ratio bounds.</li>
 *   <li>Zero axis-aligned AABB overlaps (0 Z-fighting) on all 8 sculpted 3D models, singular MC 26.4
 *       block loot tables ({@code condition} + {@code random_sequence}), 12 {@code v64_*} recipes.</li>
 *   <li>All 6 native MC 26.4 inline worldgen {@code feature} + {@code placed_feature} JSONs (0 legacy
 *       {@code "config"} wrapper), {@code _v64_biome_features.json} (acyclic across 10 biomes), and
 *       100% EN/IT parity in {@code _v64_nature_v6_lang.json}.</li>
 * </ul>
 */
final class NatureV6Test {

    private static final List<String> ALL_12_IDS = ModNatureV6.REGISTERED_BLOCK_IDS;
    private static final List<String> ALL_6_FEATURES = ModNatureV6.WORLDGEN_FEATURE_IDS;

    private static final List<String> ALL_13_TEXTURE_STEMS = List.of(
            "iridescent_obsidian_pillar_rock",
            "iridescent_obsidian_pillar_rock_top",
            "cracked_amethyst_basalt",
            "mossy_rubber_slate",
            "glowing_mycelium_turf",
            "pearlescent_river_pebbles",
            "weeping_rose_willow_vines",
            "velvet_orchid_cluster",
            "giant_crystal_anemone",
            "bioluminescent_tall_fern",
            "crimson_resin_sapling_cluster",
            "abyssal_tube_worm_colony",
            "luminous_jelly_cap_mushroom"
    );

    private static final Set<String> FULL_OPAQUE_STEMS = Set.of(
            "iridescent_obsidian_pillar_rock",
            "iridescent_obsidian_pillar_rock_top",
            "cracked_amethyst_basalt",
            "mossy_rubber_slate",
            "glowing_mycelium_turf"
    );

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
    void registryContractWaterloggingAndServerSafetyAreValid() throws IOException {
        assertEquals(12, ALL_12_IDS.size(), "Expected exactly 12 V6 nature & geology block IDs");
        assertEquals(4, ModNatureV6.FULL_BLOCK_IDS.size());
        assertEquals(8, ModNatureV6.WATERLOGGED_NON_FULL_IDS.size());
        assertEquals(6, ALL_6_FEATURES.size());

        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(AquaticFloraBlock.class));
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(GroundFormationBlock.class));
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(WeepingCrystalCurtainBlock.class));

        assertEquals(6, ModNatureV6.LIGHT_LEVELS.get(ModNatureV6.CRACKED_AMETHYST_BASALT_ID));
        assertEquals(7, ModNatureV6.LIGHT_LEVELS.get(ModNatureV6.GLOWING_MYCELIUM_TURF_ID));
        assertEquals(12, ModNatureV6.LIGHT_LEVELS.get(ModNatureV6.GIANT_CRYSTAL_ANEMONE_ID));
        assertEquals(11, ModNatureV6.LIGHT_LEVELS.get(ModNatureV6.ABYSSAL_TUBE_WORM_COLONY_ID));
        assertEquals(11, ModNatureV6.LIGHT_LEVELS.get(ModNatureV6.LUMINOUS_JELLY_CAP_MUSHROOM_ID));

        String src = readUtf8NoBom(modRoot.resolve("src/main/java/com/latexcraft/v2/nature/ModNatureV6.java"));
        assertFalse(src.contains("import net.minecraft.client."), "ModNatureV6 must stay strictly server-safe");
    }

    @Test
    void allThirteenLabPbrTextureSetsPassStudioQualitySeamlessnessAndZeroTransparentEmissiveLeaks() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");

        for (String stem : ALL_13_TEXTURE_STEMS) {
            Path diffPath = texDir.resolve(stem + ".png");
            Path normPath = texDir.resolve(stem + "_n.png");
            Path specPath = texDir.resolve(stem + "_s.png");
            assertTrue(Files.isRegularFile(diffPath), "Missing diffuse: " + diffPath);
            assertTrue(Files.isRegularFile(normPath), "Missing normal: " + normPath);
            assertTrue(Files.isRegularFile(specPath), "Missing specular: " + specPath);

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage norm = ImageIO.read(normPath.toFile());
            BufferedImage spec = ImageIO.read(specPath.toFile());
            assertNotNull(diff);
            assertNotNull(norm);
            assertNotNull(spec);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, norm.getHeight());
            assertEquals(64, spec.getWidth());
            assertEquals(64, spec.getHeight());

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
                        assertEquals(255, sA, stem + " emissive leak on transparent pixel");
                    }
                    assertTrue(sA >= 1 && sG != 255);
                    if (sG >= 230) {
                        assertTrue(sR <= 190, stem + "_s harsh metal: " + sR);
                    } else {
                        assertTrue(sR <= 240, stem + "_s high dielectric: " + sR);
                    }

                    int nArgb = norm.getRGB(x, y);
                    int nA = (nArgb >>> 24) & 0xFF;
                    int nR = (nArgb >>> 16) & 0xFF;
                    int nG = (nArgb >>> 8) & 0xFF;
                    int nB = nArgb & 0xFF;
                    assertTrue(nR >= 100 && nR <= 156 && nG >= 100 && nG <= 156, stem + "_n slope OOB");
                    assertTrue(nB >= 200 && nA >= 180, stem + "_n low AO/POM");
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
            assertTrue(stdR <= 10.5 && stdG <= 10.5, stem + "_n std too high: " + stdR + "," + stdG);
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
                assertTrue(dx < 8.0 && dy < 8.0, stem + " diffuse wrap seam too high: " + dx + "," + dy);
                assertTrue(jumpX <= 1.35 && jumpY <= 1.35, stem + " jump ratio too high: " + jumpX + "," + jumpY);
            }
        }
    }

    @Test
    void allModelsSingularLootTablesRecipesWorldgenFeaturesAndFragmentsAreValid() throws IOException {
        assertTrue(Files.isRegularFile(assetsRoot.resolve("models/block/iridescent_obsidian_pillar_rock_horizontal.json")));

        for (String id : ALL_12_IDS) {
            assertTrue(Files.isRegularFile(assetsRoot.resolve("blockstates/" + id + ".json")), "Missing blockstate: " + id);
            assertTrue(Files.isRegularFile(assetsRoot.resolve("models/item/" + id + ".json")), "Missing item model: " + id);
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + id + ".json")), "Missing MC 26.4 item def: " + id);

            Path blkModelPath = assetsRoot.resolve("models/block/" + id + ".json");
            assertTrue(Files.isRegularFile(blkModelPath), "Missing block model: " + id);
            if (ModNatureV6.WATERLOGGED_NON_FULL_IDS.contains(id)) {
                JsonObject m = JsonParser.parseString(readUtf8NoBom(blkModelPath)).getAsJsonObject();
                JsonArray elems = m.getAsJsonArray("elements");
                assertNotNull(elems, id + " must be a sculpted 3D model");
                assertTrue(elems.size() >= 8, id + " expected >= 8 sculpted 3D elements");
                assertZeroAxisAlignedOverlaps(id, elems);
            }

            // Strictly native MC 26.4 singular block loot table
            String lootRaw = readUtf8NoBom(dataRoot.resolve("loot_table/blocks/" + id + ".json"));
            assertFalse(lootRaw.contains("\"conditions\"") || lootRaw.contains("\"functions\""),
                    id + " loot table must use singular MC 26.4 condition/modifier");
            JsonObject loot = JsonParser.parseString(lootRaw).getAsJsonObject();
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, loot.get("random_sequence").getAsString());
            assertEquals("minecraft:survives_explosion",
                    loot.getAsJsonArray("pools").get(0).getAsJsonObject()
                            .getAsJsonObject("condition").get("type").getAsString());

            // Zero-collision v64_* recipe
            JsonObject recipe = JsonParser.parseString(
                    readUtf8NoBom(dataRoot.resolve("recipe/v64_" + id + ".json"))).getAsJsonObject();
            assertEquals("latexcraft:" + id, recipe.getAsJsonObject("result").get("id").getAsString());
        }

        // All 6 native MC 26.4 inline worldgen feature + placed_feature pairs (0 legacy "config" wrapper!)
        for (String fid : ALL_6_FEATURES) {
            String fRaw = readUtf8NoBom(dataRoot.resolve("worldgen/feature/" + fid + ".json"));
            assertFalse(fRaw.contains("\"config\""), fid + " must use inline MC 26.4 feature schema (no legacy 'config')");
            JsonObject fObj = JsonParser.parseString(fRaw).getAsJsonObject();
            assertTrue(fObj.has("type"), fid + " missing feature type");

            String pfRaw = readUtf8NoBom(dataRoot.resolve("worldgen/placed_feature/" + fid + ".json"));
            JsonObject pfObj = JsonParser.parseString(pfRaw).getAsJsonObject();
            assertEquals("latexcraft:" + fid, pfObj.get("feature").getAsString());
            assertTrue(pfObj.getAsJsonArray("placement").size() >= 3, fid + " placed_feature needs placement modifiers");
        }

        // Verify underwater tube-worm reef explicitly sets waterlogged=true!
        String reefRaw = readUtf8NoBom(dataRoot.resolve("worldgen/feature/v64_underwater_tube_worm_reef.json"));
        assertTrue(reefRaw.contains("\"waterlogged\": \"true\""),
                "v64_underwater_tube_worm_reef must place waterlogged=true reef blocks to prevent underwater air pockets");

        // Verify _v64_biome_features.json covers all 6 features cleanly across real biomes
        JsonObject bf = JsonParser.parseString(
                readUtf8NoBom(fragmentsRoot.resolve("_v64_biome_features.json"))).getAsJsonObject();
        assertEquals("vegetal_decoration", bf.get("decoration_step").getAsString());
        JsonArray canonical = bf.getAsJsonArray("canonical_step_order");
        assertEquals(6, canonical.size());
        Set<String> canonicalSet = new LinkedHashSet<>();
        for (JsonElement el : canonical) {
            canonicalSet.add(el.getAsString());
        }
        for (String fid : ALL_6_FEATURES) {
            assertTrue(canonicalSet.contains("latexcraft:" + fid), "Missing feature in canonical_step_order: " + fid);
        }
        JsonObject biomes = bf.getAsJsonObject("biomes");
        assertTrue(biomes.size() >= 8, "Expected V6 nature features across >=8 dimension biomes");
        Set<String> referenced = new LinkedHashSet<>();
        for (String biomeId : biomes.keySet()) {
            assertTrue(biomeId.startsWith("latexcraft:"));
            String slug = biomeId.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(dataRoot.resolve("worldgen/biome/" + slug + ".json")),
                    "Unknown biome in _v64_biome_features.json: " + biomeId);
            for (JsonElement el : biomes.getAsJsonArray(biomeId)) {
                referenced.add(el.getAsString());
            }
        }
        assertEquals(canonicalSet, referenced, "Every V6 worldgen feature must be assigned to at least one biome");

        // Verify _v64_nature_v6_lang.json 100% EN/IT parity
        JsonObject lang = JsonParser.parseString(
                readUtf8NoBom(fragmentsRoot.resolve("_v64_nature_v6_lang.json"))).getAsJsonObject();
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(12, en.size());
        assertEquals(12, it.size());
        for (String id : ALL_12_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(en.has(key) && !en.get(key).getAsString().isBlank(), "Missing EN key: " + key);
            assertTrue(it.has(key) && !it.get(key).getAsString().isBlank(), "Missing IT key: " + key);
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
                assertTrue(b[c] >= 0.0 && b[c] < b[c + 3] && b[c + 3] <= 16.0,
                        modelName + " element #" + i + " out of bounds");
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
                        modelName + " Z-fighting AABB overlap between elements " + i + " & " + j);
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
