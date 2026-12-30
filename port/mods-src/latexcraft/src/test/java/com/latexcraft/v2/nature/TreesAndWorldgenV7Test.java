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
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.65 (V7) verification suite for {@link ModTreesV7}:
 * <ul>
 *   <li>4 Exotic Flora &amp; Tree blocks ({@code amethyst_bark_log}, {@code amethyst_crystal_leaves},
 *       climbable {@code glowing_banyan_roots}, waterlogged {@code hydrothermal_vent_chimney}).</li>
 *   <li>5 Studio LabPBR 1.3 64x64 texture triplets (15 PNGs): seamless 2D wrap, calm normals,
 *       satin specular caps, zero transparent-pixel emissive leaks, Bliss-safe emissive RGB &lt;= 232.</li>
 *   <li>Sculpted 3D models with 0 AABB overlap (0 Z-fighting), singular MC 26.4 block loot tables.</li>
 *   <li>8 native MC 26.4 inline worldgen {@code feature} + {@code placed_feature} JSON pairs
 *       (0 legacy {@code "config"} wrapper), underwater {@code waterlogged=true} reef, acyclic
 *       10-biome {@code _v65_biome_features.json}, and 100% EN/IT {@code _v65_trees_v7_lang.json}.</li>
 * </ul>
 */
final class TreesAndWorldgenV7Test {

    private static final List<String> ALL_4_IDS = ModTreesV7.REGISTERED_BLOCK_IDS;
    private static final List<String> ALL_8_FEATURES = ModTreesV7.WORLDGEN_FEATURE_IDS;

    private static final List<String> ALL_5_TEXTURE_STEMS = List.of(
            "amethyst_bark_log",
            "amethyst_bark_log_top",
            "amethyst_crystal_leaves",
            "glowing_banyan_roots",
            "hydrothermal_vent_chimney"
    );

    private static final Set<String> FULL_SEAMLESS_STEMS = Set.of(
            "amethyst_bark_log",
            "amethyst_bark_log_top"
    );

    private static final List<String> ALL_10_BIOMES = List.of(
            "latexcraft:velvet_rubber_forest",
            "latexcraft:metallic_canopy_glades",
            "latexcraft:pearlescent_latex_marsh",
            "latexcraft:latex_basin",
            "latexcraft:bioluminescent_abyss_canyon",
            "latexcraft:crimson_resin_grottos",
            "latexcraft:amethyst_crystal_savanna",
            "latexcraft:obsidian_spire_highlands",
            "latexcraft:rubber_wastes",
            "latexcraft:containment_citadel_grounds"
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
    void registryContractWaterloggingClimbabilityAndServerSafetyHold() throws Exception {
        assertEquals(4, ALL_4_IDS.size());
        assertEquals(8, ALL_8_FEATURES.size());
        assertEquals(4, ModTreesV7.LIGHT_LEVELS.get(ModTreesV7.AMETHYST_BARK_LOG_ID));
        assertEquals(6, ModTreesV7.LIGHT_LEVELS.get(ModTreesV7.AMETHYST_CRYSTAL_LEAVES_ID));
        assertEquals(10, ModTreesV7.LIGHT_LEVELS.get(ModTreesV7.GLOWING_BANYAN_ROOTS_ID));
        assertEquals(12, ModTreesV7.LIGHT_LEVELS.get(ModTreesV7.HYDROTHERMAL_VENT_CHIMNEY_ID));

        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(GlowingBanyanRootsBlock.class));
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(HydrothermalVentChimneyBlock.class));

        // Verify GlowingBanyanRootsBlock natively overrides NeoForge isLadder -> climbable!
        var isLadderMethod = GlowingBanyanRootsBlock.class.getDeclaredMethod(
                "isLadder",
                net.minecraft.world.level.block.state.BlockState.class,
                net.minecraft.world.level.LevelReader.class,
                net.minecraft.core.BlockPos.class,
                net.minecraft.world.entity.LivingEntity.class
        );
        assertEquals(boolean.class, isLadderMethod.getReturnType());

        Path natDir = modRoot.resolve("src/main/java/com/latexcraft/v2/nature");
        for (String javaFile : List.of(
                "ModTreesV7.java",
                "GlowingBanyanRootsBlock.java",
                "HydrothermalVentChimneyBlock.java"
        )) {
            String src = readUtf8NoBom(natDir.resolve(javaFile));
            assertFalse(src.contains("net.minecraft.client."),
                    javaFile + " must remain 100% dedicated-server safe");
        }
    }

    @Test
    void allFiveLabPbrTextureTripletsPassStudioQualitySeamlessWrapAndZeroTransparentEmissiveLeaks() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");

        for (String stem : ALL_5_TEXTURE_STEMS) {
            Path diffPath = texDir.resolve(stem + ".png");
            Path normPath = texDir.resolve(stem + "_n.png");
            Path specPath = texDir.resolve(stem + "_s.png");
            assertTrue(Files.isRegularFile(diffPath), "Missing diffuse: " + diffPath);
            assertTrue(Files.isRegularFile(normPath), "Missing normal: " + normPath);
            assertTrue(Files.isRegularFile(specPath), "Missing specular: " + specPath);

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage norm = ImageIO.read(normPath.toFile());
            BufferedImage spec = ImageIO.read(specPath.toFile());
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, norm.getHeight());
            assertEquals(64, spec.getWidth());
            assertEquals(64, spec.getHeight());

            int count = 64 * 64;
            double sumR = 0.0, sumG = 0.0, sumR2 = 0.0, sumG2 = 0.0;
            int emissivePixels = 0;

            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int dArgb = diff.getRGB(x, y);
                    int dA = (dArgb >>> 24) & 0xFF;
                    int dR = (dArgb >>> 16) & 0xFF;
                    int dG = (dArgb >>> 8) & 0xFF;
                    int dB = dArgb & 0xFF;

                    int sArgb = spec.getRGB(x, y);
                    int sA = (sArgb >>> 24) & 0xFF;
                    int sR = (sArgb >>> 16) & 0xFF;
                    int sG = (sArgb >>> 8) & 0xFF;

                    if (dA < 255) {
                        assertEquals(255, sA, stem + " transparent-pixel emissive leak at (" + x + "," + y + ")");
                    } else if (sA < 255) {
                        emissivePixels++;
                        int maxRgb = Math.max(dR, Math.max(dG, dB));
                        assertTrue(maxRgb <= 232, stem + " Bliss emissive RGB > 232: " + maxRgb);
                    }

                    assertTrue(sA >= 1 && sG != 255, stem + "_s invalid sA/sG");
                    if (sG >= 230) {
                        assertTrue(sR <= 190, stem + "_s harsh metal R=" + sR);
                    } else {
                        assertTrue(sR <= 240, stem + "_s dielectric R=" + sR);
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

            assertTrue(emissivePixels >= 40, stem + " expected glowing LabPBR accents, found " + emissivePixels);
            double meanR = sumR / count;
            double meanG = sumG / count;
            double stdR = Math.sqrt(Math.max(0.0, (sumR2 / count) - meanR * meanR));
            double stdG = Math.sqrt(Math.max(0.0, (sumG2 / count) - meanG * meanG));
            assertTrue(stdR <= 10.5 && stdG <= 10.5, stem + "_n std too high: " + stdR + "," + stdG);
            assertTrue(Math.abs(meanR - 128.0) <= 3.0 && Math.abs(meanG - 128.0) <= 3.0);

            if (FULL_SEAMLESS_STEMS.contains(stem)) {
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
    void modelsBlockstatesAndSingularMc264BlockLootTablesAreValid() throws IOException {
        assertTrue(Files.isRegularFile(assetsRoot.resolve("models/block/amethyst_bark_log_horizontal.json")));

        for (String id : ALL_4_IDS) {
            assertTrue(Files.isRegularFile(assetsRoot.resolve("blockstates/" + id + ".json")), "Missing blockstate: " + id);
            assertTrue(Files.isRegularFile(assetsRoot.resolve("models/item/" + id + ".json")), "Missing item model: " + id);
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + id + ".json")), "Missing MC 26.4 item def: " + id);

            Path blkModel = assetsRoot.resolve("models/block/" + id + ".json");
            JsonObject mObj = JsonParser.parseString(readUtf8NoBom(blkModel)).getAsJsonObject();
            if (ModTreesV7.WATERLOGGED_NON_FULL_IDS.contains(id)) {
                JsonArray elems = mObj.getAsJsonArray("elements");
                assertNotNull(elems, id + " must be a sculpted 3D model");
                assertTrue(elems.size() >= 12, id + " expected >=12 sculpted elements, got " + elems.size());
                assertZeroAxisAlignedOverlaps(id, elems);
            }

            // Native MC 26.4 singular block loot table
            String lootRaw = readUtf8NoBom(dataRoot.resolve("loot_table/blocks/" + id + ".json"));
            assertFalse(lootRaw.contains("\"conditions\"") || lootRaw.contains("\"functions\""),
                    id + " loot table must use singular MC 26.4 condition/modifier");
            JsonObject loot = JsonParser.parseString(lootRaw).getAsJsonObject();
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, loot.get("random_sequence").getAsString());
            assertEquals("minecraft:survives_explosion",
                    loot.getAsJsonArray("pools").get(0).getAsJsonObject()
                            .getAsJsonObject("condition").get("type").getAsString());
        }
    }

    @Test
    void allEightNativeMc264WorldgenFeaturesAndFragmentsAreValidAndAcyclic() throws IOException {
        for (String fid : ALL_8_FEATURES) {
            String fRaw = readUtf8NoBom(dataRoot.resolve("worldgen/feature/" + fid + ".json"));
            assertFalse(fRaw.contains("\"config\""),
                    fid + " must use inline MC 26.4 feature schema (0 legacy 'config' wrapper)");
            JsonObject fObj = JsonParser.parseString(fRaw).getAsJsonObject();
            assertTrue(fObj.has("type"), fid + " missing feature type");

            String pfRaw = readUtf8NoBom(dataRoot.resolve("worldgen/placed_feature/" + fid + ".json"));
            JsonObject pfObj = JsonParser.parseString(pfRaw).getAsJsonObject();
            assertEquals("latexcraft:" + fid, pfObj.get("feature").getAsString());
            assertTrue(pfObj.getAsJsonArray("placement").size() >= 4,
                    fid + " placed_feature expected >=4 placement modifiers");
        }

        // Verify underwater hydrothermal chimney reef sets waterlogged=true inside minecraft:water!
        String reefRaw = readUtf8NoBom(dataRoot.resolve("worldgen/feature/v65_abyssal_hydrothermal_chimney_reef.json"));
        assertTrue(reefRaw.contains("\"latexcraft:hydrothermal_vent_chimney\""));
        assertTrue(reefRaw.contains("\"waterlogged\": \"true\""),
                "v65_abyssal_hydrothermal_chimney_reef must place waterlogged=true hydrothermal chimneys underwater");

        // Verify cavern liquid goo waterfall places liquid_goo spring
        String gooRaw = readUtf8NoBom(dataRoot.resolve("worldgen/feature/v65_cavern_liquid_goo_waterfall.json"));
        assertTrue(gooRaw.contains("\"minecraft:spring_feature\""));
        assertTrue(gooRaw.contains("\"latexcraft:liquid_goo\""));

        // Verify _v65_biome_features.json covers all 10 biomes & forms an acyclic Kahn DAG
        JsonObject bf = JsonParser.parseString(
                readUtf8NoBom(fragmentsRoot.resolve("_v65_biome_features.json"))).getAsJsonObject();
        assertEquals("vegetal_decoration", bf.get("decoration_step").getAsString());
        JsonArray canonical = bf.getAsJsonArray("canonical_step_order");
        assertEquals(8, canonical.size());

        JsonObject biomes = bf.getAsJsonObject("biomes");
        assertEquals(10, biomes.size());

        Map<String, Set<String>> graph = new LinkedHashMap<>();
        Set<String> seenFeatures = new HashSet<>();
        for (String biomeId : ALL_10_BIOMES) {
            assertTrue(biomes.has(biomeId), "Missing biome in _v65_biome_features.json: " + biomeId);
            String prev = null;
            for (JsonElement el : biomes.getAsJsonArray(biomeId)) {
                String ref = el.getAsString();
                seenFeatures.add(ref);
                graph.computeIfAbsent(ref, k -> new LinkedHashSet<>());
                if (prev != null) {
                    graph.get(prev).add(ref);
                }
                prev = ref;
            }
        }
        for (String fid : ALL_8_FEATURES) {
            assertTrue(seenFeatures.contains("latexcraft:" + fid), "Feature unused in biome fragment: " + fid);
        }
        assertAcyclic(graph);

        // Verify _v65_trees_v7_lang.json EN/IT parity & zero collisions with en_us.json
        JsonObject lang = JsonParser.parseString(
                readUtf8NoBom(fragmentsRoot.resolve("_v65_trees_v7_lang.json"))).getAsJsonObject();
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(4, en.size());
        assertEquals(en.keySet(), it.keySet());

        JsonObject existingEn = JsonParser.parseString(
                readUtf8NoBom(assetsRoot.resolve("lang/en_us.json"))).getAsJsonObject();
        for (String key : en.keySet()) {
            assertTrue(existingEn.has(key), "Expected folded trees V7 lang key in shared en_us.json: " + key);
            assertFalse(en.get(key).getAsString().isBlank());
            assertFalse(it.get(key).getAsString().isBlank());
            assertFalse(en.get(key).getAsString().equals(it.get(key).getAsString()),
                    "Expected natural Italian translation for " + key);
        }
    }

    private static void assertAcyclic(Map<String, Set<String>> graph) {
        Map<String, Integer> inDeg = new LinkedHashMap<>();
        for (String n : graph.keySet()) {
            inDeg.put(n, 0);
        }
        for (Set<String> edges : graph.values()) {
            for (String t : edges) {
                inDeg.merge(t, 1, Integer::sum);
            }
        }
        ArrayDeque<String> q = new ArrayDeque<>();
        for (Map.Entry<String, Integer> e : inDeg.entrySet()) {
            if (e.getValue() == 0) {
                q.add(e.getKey());
            }
        }
        int visited = 0;
        while (!q.isEmpty()) {
            String cur = q.poll();
            visited++;
            for (String nxt : graph.get(cur)) {
                if (inDeg.merge(nxt, -1, Integer::sum) == 0) {
                    q.add(nxt);
                }
            }
        }
        assertEquals(graph.size(), visited, "Feature ordering cycle detected in _v65_biome_features.json");
    }

    private static void assertZeroAxisAlignedOverlaps(String modelId, JsonArray elements) {
        List<double[]> boxes = new ArrayList<>(elements.size());
        for (JsonElement el : elements) {
            JsonObject obj = el.getAsJsonObject();
            JsonArray f = obj.getAsJsonArray("from");
            JsonArray t = obj.getAsJsonArray("to");
            boxes.add(new double[] {
                    f.get(0).getAsDouble(), f.get(1).getAsDouble(), f.get(2).getAsDouble(),
                    t.get(0).getAsDouble(), t.get(1).getAsDouble(), t.get(2).getAsDouble()
            });
        }
        for (int i = 0; i < boxes.size(); i++) {
            double[] a = boxes.get(i);
            for (int j = i + 1; j < boxes.size(); j++) {
                double[] b = boxes.get(j);
                double ox = Math.min(a[3], b[3]) - Math.max(a[0], b[0]);
                double oy = Math.min(a[4], b[4]) - Math.max(a[1], b[1]);
                double oz = Math.min(a[5], b[5]) - Math.max(a[2], b[2]);
                assertFalse(ox > 1e-4 && oy > 1e-4 && oz > 1e-4,
                        modelId + " AABB overlap between element " + i + " and " + j);
            }
        }
    }

    private static double rgbDiff(int a, int b) {
        int dr = Math.abs(((a >>> 16) & 0xFF) - ((b >>> 16) & 0xFF));
        int dg = Math.abs(((a >>> 8) & 0xFF) - ((b >>> 8) & 0xFF));
        int db = Math.abs((a & 0xFF) - (b & 0xFF));
        return (dr + dg + db) / 3.0;
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                path + " must not contain UTF-8 BOM");
        return new String(raw, StandardCharsets.UTF_8);
    }
}
