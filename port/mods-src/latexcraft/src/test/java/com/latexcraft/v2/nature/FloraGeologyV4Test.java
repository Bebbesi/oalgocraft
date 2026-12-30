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
import java.util.List;
import javax.imageio.ImageIO;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Wave v1.0.62 Track L (@deep-9):
 * 8 Handcrafted Dimension Flora &amp; Geology blocks, waterloggability, Studio LabPBR 1.3 (zero
 * transparent-pixel emissive leaks), 3D model zero-overlap integrity, loot tables, recipes,
 * 3 inline MC 26.4 worldgen features, and EN/IT localization fragment parity.
 */
class FloraGeologyV4Test {

    private static final List<String> ALL_9_TEXTURE_STEMS = List.of(
            "iridescent_obsidian_pillar",
            "iridescent_obsidian_pillar_top",
            "cracked_rose_quartz_basalt",
            "luminous_crystal_lantern_post",
            "velvet_moss_carpet",
            "crimson_hanging_lantern_vine",
            "bioluminescent_lily_pad",
            "glowing_resin_geode_bud",
            "obsidian_crystal_step_stone"
    );

    private static final List<String> ALL_3_FEATURES = List.of(
            "v62_velvet_moss_carpets",
            "v62_crimson_lantern_vines",
            "v62_crystal_geode_buds"
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateModuleRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Failed to locate latexcraft module root");
        moduleRoot = cursor;
        assetsRoot = cursor.resolve("src/main/resources/assets/latexcraft");
        dataRoot = cursor.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void allEightBlocksHaveValidAssetsWaterloggedClassesLootTablesAndRecipes() throws IOException {
        assertEquals(8, ModFloraGeologyV4.REGISTERED_BLOCK_IDS.size());
        assertEquals(2, ModFloraGeologyV4.SOLID_FULL_BLOCK_IDS.size());
        assertEquals(6, ModFloraGeologyV4.WATERLOGGABLE_NON_FULL_IDS.size());

        // Verify every non-full block class implements SimpleWaterloggedBlock
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(GroundFormationBlock.class));
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(WeepingCrystalCurtainBlock.class));
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(BioluminescentLilyPadBlock.class));

        for (String id : ModFloraGeologyV4.REGISTERED_BLOCK_IDS) {
            JsonObject bs = parseNoBom(assetsRoot.resolve("blockstates/" + id + ".json"));
            assertTrue(bs.has("variants"), "Missing variants in blockstate: " + id);

            JsonObject blkModel = parseNoBom(assetsRoot.resolve("models/block/" + id + ".json"));
            assertTrue(blkModel.has("textures"), "Missing textures in block model: " + id);
            if (blkModel.has("elements")) {
                assertZeroAxisAlignedOverlaps(id, blkModel.getAsJsonArray("elements"));
            }

            JsonObject itmDef = parseNoBom(assetsRoot.resolve("items/" + id + ".json"));
            assertEquals("latexcraft:item/" + id, itmDef.getAsJsonObject("model").get("model").getAsString());

            JsonObject itmModel = parseNoBom(assetsRoot.resolve("models/item/" + id + ".json"));
            assertEquals("latexcraft:block/" + id, itmModel.get("parent").getAsString());

            JsonObject loot = parseNoBom(dataRoot.resolve("loot_table/blocks/" + id + ".json"));
            assertEquals("minecraft:block", loot.get("type").getAsString());

            JsonObject recipe = parseNoBom(dataRoot.resolve("recipe/v62_" + id + ".json"));
            assertEquals("latexcraft:" + id, recipe.getAsJsonObject("result").get("id").getAsString());
        }
    }

    @Test
    void allNineTextureSetsPassLabPbr13WithZeroTransparentEmissiveLeaks() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");
        for (String stem : ALL_9_TEXTURE_STEMS) {
            BufferedImage diff = ImageIO.read(texDir.resolve(stem + ".png").toFile());
            BufferedImage norm = ImageIO.read(texDir.resolve(stem + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(texDir.resolve(stem + "_s.png").toFile());
            assertNotNull(diff, "Missing diffuse: " + stem);
            assertNotNull(norm, "Missing _n: " + stem);
            assertNotNull(spec, "Missing _s: " + stem);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, spec.getWidth());

            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int da = (diff.getRGB(x, y) >>> 24) & 0xFF;
                    int sArgb = spec.getRGB(x, y);
                    int sr = (sArgb >>> 16) & 0xFF;
                    int sg = (sArgb >>> 8) & 0xFF;
                    int sa = (sArgb >>> 24) & 0xFF;

                    if (da < 255) {
                        assertEquals(255, sa, "Transparent-pixel emissive leak in " + stem + "_s at (" + x + "," + y + ")");
                    }
                    if (sg >= 230) {
                        assertTrue(sr <= 210, "Harsh metal smoothness >210 in " + stem + "_s: " + sr);
                    }
                    int nArgb = norm.getRGB(x, y);
                    int nr = (nArgb >>> 16) & 0xFF;
                    int ng = (nArgb >>> 8) & 0xFF;
                    int nb = nArgb & 0xFF;
                    int na = (nArgb >>> 24) & 0xFF;
                    assertTrue(nr >= 104 && nr <= 152 && ng >= 104 && ng <= 152,
                            "Normal out of calm Studio bounds in " + stem + "_n");
                    assertTrue(nb >= 215 && na >= 190, "Normal AO/POM too low in " + stem + "_n");
                }
            }
        }
    }

    @Test
    void worldgenFeaturesAndBilingualFragmentsAreValidMc264InlineFormatWithFullParity() throws IOException {
        JsonObject featSpec = parseNoBom(moduleRoot.resolve("src/test/resources/_fragments/_v62_flora_features.json"));
        JsonArray order = featSpec.getAsJsonArray("canonical_step_order");
        assertEquals(3, order.size());

        for (String fid : ALL_3_FEATURES) {
            JsonObject feat = parseNoBom(dataRoot.resolve("worldgen/feature/" + fid + ".json"));
            assertTrue(feat.has("type"));
            assertFalse(feat.has("config"), "MC 26.4 inline feature must NOT wrap fields in legacy 'config': " + fid);

            JsonObject placed = parseNoBom(dataRoot.resolve("worldgen/placed_feature/" + fid + ".json"));
            assertEquals("latexcraft:" + fid, placed.get("feature").getAsString());
            assertTrue(placed.getAsJsonArray("placement").size() >= 4);
        }

        JsonObject lang = parseNoBom(moduleRoot.resolve("src/test/resources/_fragments/_v62_flora_v4_lang.json"));
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(8, en.size());
        assertEquals(en.keySet(), it.keySet());
        for (String id : ModFloraGeologyV4.REGISTERED_BLOCK_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(en.has(key) && !en.get(key).getAsString().isBlank());
            assertTrue(it.has(key) && !it.get(key).getAsString().isBlank());
        }
    }

    private static void assertZeroAxisAlignedOverlaps(String modelName, JsonArray elements) {
        final double eps = 1.0e-5;
        for (int i = 0; i < elements.size(); i++) {
            JsonObject a = elements.get(i).getAsJsonObject();
            if (a.has("rotation")) {
                continue;
            }
            JsonArray af = a.getAsJsonArray("from");
            JsonArray at = a.getAsJsonArray("to");
            for (int j = i + 1; j < elements.size(); j++) {
                JsonObject b = elements.get(j).getAsJsonObject();
                if (b.has("rotation")) {
                    continue;
                }
                JsonArray bf = b.getAsJsonArray("from");
                JsonArray bt = b.getAsJsonArray("to");
                double ox = Math.min(at.get(0).getAsDouble(), bt.get(0).getAsDouble())
                        - Math.max(af.get(0).getAsDouble(), bf.get(0).getAsDouble());
                double oy = Math.min(at.get(1).getAsDouble(), bt.get(1).getAsDouble())
                        - Math.max(af.get(1).getAsDouble(), bf.get(1).getAsDouble());
                double oz = Math.min(at.get(2).getAsDouble(), bt.get(2).getAsDouble())
                        - Math.max(af.get(2).getAsDouble(), bf.get(2).getAsDouble());
                assertFalse(ox > eps && oy > eps && oz > eps,
                        modelName + " has overlapping elements " + i + " and " + j);
            }
        }
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3 && bytes[0] == (byte) 0xEF && bytes[1] == (byte) 0xBB && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
