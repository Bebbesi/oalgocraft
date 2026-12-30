package com.latexcraft.v2.decor;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.TransparentBlock;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.63 verification test for all 10 Grand Architectural &amp; Natural Blocks
 * in {@link ModGrandArchV5}:
 * <ul>
 *   <li>Registry contract, light levels, translucent {@link GlowingGooGlassTankBlock}, and
 *       {@link SimpleWaterloggedBlock} compliance across all 4 non-full 3D blocks.</li>
 *   <li>All 11 Studio LabPBR 1.3 texture sets (33 PNGs): calm normals, satin metallic caps,
 *       strictly zero emissive-on-transparent leaks (including semi-translucent glass pixels),
 *       and tight seamless wrap &amp; jump-ratio bounds on all full-block textures.</li>
 *   <li>Zero axis-aligned AABB overlaps (0 Z-fighting) on all 4 sculpted 3D models, translucent
 *       {@code render_type} on {@code glowing_goo_glass_tank_block}, MC 26.4 {@code items/*.json},
 *       singular MC 26.4 block loot tables ({@code condition} + {@code random_sequence}),
 *       10 {@code v63_*} crafting recipes, and 100% EN/IT parity in {@code _v63_arch_v5_lang.json}.</li>
 * </ul>
 */
final class GrandArchV5Test {

    private static final List<String> ALL_10_IDS = ModGrandArchV5.REGISTERED_BLOCK_IDS;

    private static final List<String> ALL_11_TEXTURE_STEMS = List.of(
            "gilded_obsidian_bricks",
            "gilded_obsidian_pillar",
            "gilded_obsidian_pillar_top",
            "chiseled_sovereign_basalt",
            "rose_crystal_mosaic_tile",
            "cyan_circuit_panel_block",
            "glowing_goo_glass_tank_block",
            "velvet_curtain_drape",
            "obsidian_balustrade_railing",
            "sculpted_rose_urn",
            "obsidian_brazier_obelisk"
    );

    private static final Set<String> FULL_OPAQUE_STEMS = Set.of(
            "gilded_obsidian_bricks",
            "gilded_obsidian_pillar",
            "gilded_obsidian_pillar_top",
            "chiseled_sovereign_basalt",
            "rose_crystal_mosaic_tile",
            "cyan_circuit_panel_block"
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
    void registryContractClassesLightLevelsAndServerSafetyAreValid() throws IOException {
        assertEquals(10, ALL_10_IDS.size(), "Expected exactly 10 Grand Architectural block IDs");
        assertEquals(6, ModGrandArchV5.FULL_BLOCK_IDS.size());
        assertEquals(4, ModGrandArchV5.WATERLOGGED_NON_FULL_IDS.size());

        assertEquals(6, ModGrandArchV5.LIGHT_LEVELS.get(ModGrandArchV5.CYAN_CIRCUIT_PANEL_BLOCK_ID));
        assertEquals(12, ModGrandArchV5.LIGHT_LEVELS.get(ModGrandArchV5.GLOWING_GOO_GLASS_TANK_BLOCK_ID));
        assertEquals(6, ModGrandArchV5.LIGHT_LEVELS.get(ModGrandArchV5.SCULPTED_ROSE_URN_ID));
        assertEquals(14, ModGrandArchV5.LIGHT_LEVELS.get(ModGrandArchV5.OBSIDIAN_BRAZIER_OBELISK_ID));

        assertTrue(TransparentBlock.class.isAssignableFrom(GlowingGooGlassTankBlock.class),
                "GlowingGooGlassTankBlock must extend TransparentBlock");
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(GothicFacingDecorBlock.class),
                "GothicFacingDecorBlock must implement SimpleWaterloggedBlock");
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(GothicCrystalFixtureBlock.class),
                "GothicCrystalFixtureBlock must implement SimpleWaterloggedBlock");

        for (String cls : List.of("ModGrandArchV5.java", "GlowingGooGlassTankBlock.java")) {
            String src = readUtf8NoBom(modRoot.resolve("src/main/java/com/latexcraft/v2/decor/" + cls));
            assertFalse(src.contains("import net.minecraft.client."), cls + " must stay strictly dedicated-server safe");
        }
    }

    @Test
    void allElevenLabPbrTextureSetsPassStudioQualitySeamlessnessAndZeroTransparentEmissiveLeaks() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");
        boolean sawTranslucentGlassAlpha = false;

        for (String stem : ALL_11_TEXTURE_STEMS) {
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
            assertEquals(64, diff.getWidth(), stem + " must be 64px wide");
            assertEquals(64, diff.getHeight(), stem + " must be 64px tall");
            assertEquals(64, norm.getWidth());
            assertEquals(64, norm.getHeight());
            assertEquals(64, spec.getWidth());
            assertEquals(64, spec.getHeight());

            // 1. Zero transparent-pixel emissive leaks (even on semi-translucent glass pixels!)
            int count = 64 * 64;
            double sumR = 0.0, sumG = 0.0, sumR2 = 0.0, sumG2 = 0.0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int dA = (diff.getRGB(x, y) >>> 24) & 0xFF;
                    int sArgb = spec.getRGB(x, y);
                    int sA = (sArgb >>> 24) & 0xFF;
                    int sR = (sArgb >>> 16) & 0xFF;
                    int sG = (sArgb >>> 8) & 0xFF;

                    if (stem.equals(ModGrandArchV5.GLOWING_GOO_GLASS_TANK_BLOCK_ID) && dA > 0 && dA < 255) {
                        sawTranslucentGlassAlpha = true;
                    }
                    if (dA < 255) {
                        assertEquals(255, sA, stem + " emissive leak on translucent/transparent pixel at " + x + "," + y);
                    }
                    assertTrue(sA >= 1, stem + "_s alpha must be >= 1");
                    assertTrue(sG != 255, stem + "_s G=255 forbidden");
                    if (sG >= 230) {
                        assertTrue(sR <= 190, stem + "_s metallic smoothness too harsh: " + sR);
                    } else {
                        assertTrue(sR <= 240, stem + "_s dielectric smoothness too high: " + sR);
                    }

                    int nArgb = norm.getRGB(x, y);
                    int nA = (nArgb >>> 24) & 0xFF;
                    int nR = (nArgb >>> 16) & 0xFF;
                    int nG = (nArgb >>> 8) & 0xFF;
                    int nB = nArgb & 0xFF;
                    assertTrue(nR >= 100 && nR <= 156 && nG >= 100 && nG <= 156,
                            stem + "_n harsh slope at " + x + "," + y + ": (" + nR + "," + nG + ")");
                    assertTrue(nB >= 200 && nA >= 180, stem + "_n low AO/POM at " + x + "," + y);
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
            assertTrue(stdR <= 10.5 && stdG <= 10.5, stem + "_n high std: " + stdR + "," + stdG);
            assertTrue(Math.abs(meanR - 128.0) <= 3.0 && Math.abs(meanG - 128.0) <= 3.0,
                    stem + "_n mean drift: " + meanR + "," + meanG);

            // 2. Seamless wrap + jump ratio bounds on full-block opaque textures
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
        assertTrue(sawTranslucentGlassAlpha,
                "glowing_goo_glass_tank_block.png must contain genuine semi-translucent glass pixels (0 < alpha < 255)");
    }

    @Test
    void allModelsBlockstatesSingularLootTablesRecipesAndLangFragmentAreValid() throws IOException {
        // Verify glowing_goo_glass_tank_block uses translucent render_type
        JsonObject glassModel = JsonParser.parseString(
                readUtf8NoBom(assetsRoot.resolve("models/block/glowing_goo_glass_tank_block.json"))).getAsJsonObject();
        assertEquals("translucent", glassModel.get("render_type").getAsString(),
                "glowing_goo_glass_tank_block model must declare render_type=translucent");

        // Verify horizontal pillar model exists
        assertTrue(Files.isRegularFile(assetsRoot.resolve("models/block/gilded_obsidian_pillar_horizontal.json")));

        for (String id : ALL_10_IDS) {
            assertTrue(Files.isRegularFile(assetsRoot.resolve("blockstates/" + id + ".json")), "Missing blockstate: " + id);
            assertTrue(Files.isRegularFile(assetsRoot.resolve("models/item/" + id + ".json")), "Missing item model: " + id);
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + id + ".json")), "Missing MC 26.4 item def: " + id);

            // Model zero-overlap verification on sculpted 3D non-full blocks
            Path blkModelPath = assetsRoot.resolve("models/block/" + id + ".json");
            assertTrue(Files.isRegularFile(blkModelPath), "Missing block model: " + id);
            if (ModGrandArchV5.WATERLOGGED_NON_FULL_IDS.contains(id)) {
                JsonObject m = JsonParser.parseString(readUtf8NoBom(blkModelPath)).getAsJsonObject();
                JsonArray elems = m.getAsJsonArray("elements");
                assertNotNull(elems, id + " must be a sculpted 3D model with elements");
                assertTrue(elems.size() >= 8, id + " expected rich sculpted 3D geometry (>=8 elements)");
                assertZeroAxisAlignedOverlaps(id, elems);
            }

            // Strictly native MC 26.4 singular block loot table ("condition" + "random_sequence", 0 plural)
            Path lootPath = dataRoot.resolve("loot_table/blocks/" + id + ".json");
            String lootRaw = readUtf8NoBom(lootPath);
            assertFalse(lootRaw.contains("\"conditions\"") || lootRaw.contains("\"functions\""),
                    id + " loot table must use singular MC 26.4 condition/modifier");
            JsonObject loot = JsonParser.parseString(lootRaw).getAsJsonObject();
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, loot.get("random_sequence").getAsString());
            JsonObject pool = loot.getAsJsonArray("pools").get(0).getAsJsonObject();
            assertEquals("minecraft:survives_explosion",
                    pool.getAsJsonObject("condition").get("type").getAsString());

            // Zero-collision v63_* recipe
            Path recipePath = dataRoot.resolve("recipe/v63_" + id + ".json");
            JsonObject recipe = JsonParser.parseString(readUtf8NoBom(recipePath)).getAsJsonObject();
            assertEquals("latexcraft:" + id, recipe.getAsJsonObject("result").get("id").getAsString());
        }

        // Bilingual fragment 100% EN/IT parity, 0 BOM, 0 bare %
        JsonObject lang = JsonParser.parseString(
                readUtf8NoBom(fragmentsRoot.resolve("_v63_arch_v5_lang.json"))).getAsJsonObject();
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(10, en.size(), "Expected 10 EN keys");
        assertEquals(10, it.size(), "Expected 10 IT keys");
        for (String id : ALL_10_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(en.has(key) && !en.get(key).getAsString().isBlank(), "Missing EN key: " + key);
            assertTrue(it.has(key) && !it.get(key).getAsString().isBlank(), "Missing IT key: " + key);
            assertFalse(en.get(key).getAsString().contains("%"), "Unexpected % in EN key: " + key);
            assertFalse(it.get(key).getAsString().contains("%"), "Unexpected % in IT key: " + key);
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
