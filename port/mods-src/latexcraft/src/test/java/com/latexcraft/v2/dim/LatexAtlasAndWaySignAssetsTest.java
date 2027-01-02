package com.latexcraft.v2.dim;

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
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Client-log zero-error regression guard for {@code latexcraft} cross-mod client assets:
 * <ul>
 *   <li>Every active {@code latexcraft} biome has a valid, verified {@code antiqueatlas} tile mapping
 *       under {@code assets/latexcraft/atlas/tiles/<biome>.json} (eliminates {@code antiqueatlas}
 *       "Failed to auto-register a standard texture set" client ERRORs).</li>
 *   <li>Every {@code latexcraft} wood plank type tagged in {@code #minecraft:planks} ships complete
 *       self-contained {@code supplementaries:latexcraft/way_sign_<wood>} item definitions, item/block
 *       models, and miplevel-4 safe {@code 16x16} textures (eliminates {@code ModelManager}
 *       "Missing item model" client WARNs even when Supplementaries' dynamic pack cache is stale).</li>
 * </ul>
 */
class LatexAtlasAndWaySignAssetsTest {

    private static final String MOD_PREFIX = "latexcraft:";
    private static final String ATLAS_PREFIX = "antiqueatlas:";

    /**
     * Verified standard biome texture sets shipped in {@code assets/antiqueatlas/atlas/texture_sets/*.json}.
     */
    private static final Set<String> VERIFIED_ANTIQUE_ATLAS_TEXTURE_SETS = Set.of(
            "basalt_deltas",
            "birch",
            "birch_hills",
            "bryce",
            "cave_walls",
            "dense_birch",
            "dense_forest",
            "dense_forest_hills",
            "desert",
            "desert_hills",
            "end_island",
            "end_island_plants",
            "end_void",
            "forest",
            "forest_flowers",
            "forest_hills",
            "hills",
            "ice",
            "ice_spikes",
            "jungle",
            "jungle_cliffs",
            "jungle_edge",
            "jungle_edge_hills",
            "jungle_hills",
            "lava",
            "lava_shore",
            "mega_spruce",
            "mega_spruce_hills",
            "mega_taiga",
            "mega_taiga_hills",
            "mesa",
            "mountains",
            "mountains_all",
            "mountains_naked",
            "mountains_snow_caps",
            "mushroom",
            "pines",
            "pines_hills",
            "plains",
            "plateau_mesa",
            "plateau_mesa_low",
            "plateau_mesa_trees",
            "plateau_mesa_trees_low",
            "plateau_savanna",
            "plateau_savanna_m",
            "ravine",
            "rock_shore",
            "ruined_portal",
            "savanna",
            "savanna_cliffs",
            "shore",
            "snow",
            "snow_hills",
            "snow_pines",
            "snow_pines_hills",
            "soul_sand_valley",
            "sparse_forest",
            "sparse_forest_hills",
            "sunflowers",
            "swamp",
            "swamp_hills",
            "swamp_water",
            "tall_birch",
            "tall_birch_hills",
            "water"
    );

    private static Path resourcesRoot;

    @BeforeAll
    static void locateResources() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root containing src/main/resources/data/latexcraft");
        resourcesRoot = candidate.resolve("src/main/resources");
    }

    @Test
    void allLatexDimensionBiomesHaveValidUniqueAntiqueAtlasTileMappings() throws IOException {
        Path biomeDir = resourcesRoot.resolve("data/latexcraft/worldgen/biome");
        Path atlasTilesDir = resourcesRoot.resolve("assets/latexcraft/atlas/tiles");

        Set<String> diskBiomes = listActiveJsonStems(biomeDir);
        assertTrue(diskBiomes.size() >= 12,
                "Expected at least 12 latexcraft biomes, found " + diskBiomes.size() + ": " + diskBiomes);

        // Also cross-check every biome referenced by dimension/latex_dimension.json
        JsonObject dimJson = parseJsonNoBom(resourcesRoot.resolve("data/latexcraft/dimension/latex_dimension.json"));
        JsonArray biomeEntries = dimJson.getAsJsonObject("generator")
                .getAsJsonObject("biome_source")
                .getAsJsonArray("biomes");
        Set<String> allExpectedBiomes = new LinkedHashSet<>(diskBiomes);
        for (JsonElement entry : biomeEntries) {
            String ref = entry.getAsJsonObject().get("biome").getAsString();
            if (ref.startsWith(MOD_PREFIX)) {
                allExpectedBiomes.add(ref.substring(MOD_PREFIX.length()));
            }
        }

        Map<String, String> textureSetToBiome = new LinkedHashMap<>();
        for (String biomeId : allExpectedBiomes) {
            Path tilePath = atlasTilesDir.resolve(biomeId + ".json");
            assertTrue(Files.isRegularFile(tilePath),
                    "Missing AntiqueAtlas tile mapping for biome latexcraft:" + biomeId + " at " + tilePath);

            JsonObject tile = parseJsonNoBom(tilePath);
            assertTrue(tile.has("version") && tile.get("version").isJsonPrimitive(),
                    tilePath + ": missing numeric 'version'");
            assertEquals(1, tile.get("version").getAsInt(), tilePath + ": expected version=1");

            assertTrue(tile.has("texture_set") && tile.get("texture_set").isJsonPrimitive(),
                    tilePath + ": missing string 'texture_set'");
            String textureSet = tile.get("texture_set").getAsString();
            assertTrue(textureSet.startsWith(ATLAS_PREFIX),
                    tilePath + ": texture_set must start with 'antiqueatlas:', got '" + textureSet + "'");

            String setName = textureSet.substring(ATLAS_PREFIX.length());
            assertTrue(VERIFIED_ANTIQUE_ATLAS_TEXTURE_SETS.contains(setName),
                    tilePath + ": unverified AntiqueAtlas texture_set '" + textureSet + "'");

            String priorBiome = textureSetToBiome.putIfAbsent(textureSet, biomeId);
            assertEquals(null, priorBiome,
                    "Duplicate AntiqueAtlas texture_set '" + textureSet + "' shared by '"
                            + priorBiome + "' and '" + biomeId + "'");
        }

        // Guard against stale/orphaned atlas tile mappings
        Set<String> diskTiles = listActiveJsonStems(atlasTilesDir);
        Set<String> orphans = new LinkedHashSet<>(diskTiles);
        orphans.removeAll(allExpectedBiomes);
        assertTrue(orphans.isEmpty(), "Orphaned AntiqueAtlas tile mappings with no biome JSON: " + orphans);
    }

    @Test
    void allLatexCraftWoodsHaveCompleteSupplementariesWaySignAssets() throws IOException {
        Path planksTagPath = resourcesRoot.resolve("data/minecraft/tags/block/planks.json");
        JsonObject planksTag = parseJsonNoBom(planksTagPath);
        JsonArray values = planksTag.getAsJsonArray("values");
        assertNotNull(values, "Missing 'values' array in data/minecraft/tags/block/planks.json");

        Set<String> woodTypes = new LinkedHashSet<>();
        for (JsonElement el : values) {
            String id = el.getAsString();
            if (id.startsWith(MOD_PREFIX) && id.endsWith("_planks")) {
                woodTypes.add(id.substring(MOD_PREFIX.length(), id.length() - "_planks".length()));
            }
        }
        assertEquals(13, woodTypes.size(),
                "Expected all 13 LatexCraft wood plank types (3 v2 + 10 v3) in #minecraft:planks, got: " + woodTypes);
        assertTrue(woodTypes.containsAll(Set.of("chrome_latex", "crimson_resin", "latex_tree")),
                "Expected all 3 legacy LatexCraft wood plank types in #minecraft:planks");

        Path suppAssets = resourcesRoot.resolve("assets/supplementaries");
        for (String wood : woodTypes) {
            String signId = "latexcraft/way_sign_" + wood;

            // 1. MC 26.4 client item definition: assets/supplementaries/items/latexcraft/way_sign_<wood>.json
            Path itemDefPath = suppAssets.resolve("items/" + signId + ".json");
            JsonObject itemDef = parseJsonNoBom(itemDefPath);
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertNotNull(modelObj, itemDefPath + ": missing 'model' object");
            assertEquals("minecraft:model", modelObj.get("type").getAsString(), itemDefPath + ": unexpected model.type");
            assertEquals("supplementaries:item/" + signId, modelObj.get("model").getAsString(),
                    itemDefPath + ": unexpected model.model target");

            // 2. Item model: assets/supplementaries/models/item/latexcraft/way_sign_<wood>.json
            Path itemModelPath = suppAssets.resolve("models/item/" + signId + ".json");
            JsonObject itemModel = parseJsonNoBom(itemModelPath);
            assertEquals("minecraft:item/generated", itemModel.get("parent").getAsString(),
                    itemModelPath + ": expected minecraft:item/generated parent");
            assertEquals("supplementaries:item/way_signs/" + signId,
                    itemModel.getAsJsonObject("textures").get("layer0").getAsString(),
                    itemModelPath + ": unexpected layer0 texture");

            // 3. Special placed block model: assets/supplementaries/models/special_models/block/way_signs/...
            Path blockModelPath = suppAssets.resolve("models/special_models/block/way_signs/" + signId + ".json");
            JsonObject blockModel = parseJsonNoBom(blockModelPath);
            assertEquals("minecraft:block/cube", blockModel.get("parent").getAsString(),
                    blockModelPath + ": must use self-contained minecraft:block/cube parent");
            JsonObject blkTextures = blockModel.getAsJsonObject("textures");
            assertEquals("supplementaries:block/way_signs/" + signId, blkTextures.get("particle").getAsString(),
                    blockModelPath + ": unexpected particle texture");
            assertEquals("supplementaries:block/way_signs/" + signId, blkTextures.get("sign").getAsString(),
                    blockModelPath + ": unexpected sign texture");
            JsonArray elements = blockModel.getAsJsonArray("elements");
            assertNotNull(elements, blockModelPath + ": missing inline 'elements'");
            assertEquals(3, elements.size(), blockModelPath + ": expected 3 way-sign geometry elements");

            // 4 & 5. Miplevel-4 safe 16x16 block & item PNG textures with opaque content
            assertValidWaySignPng(suppAssets.resolve("textures/block/way_signs/" + signId + ".png"));
            assertValidWaySignPng(suppAssets.resolve("textures/item/way_signs/" + signId + ".png"));
        }
    }

    private static void assertValidWaySignPng(Path pngPath) throws IOException {
        assertTrue(Files.isRegularFile(pngPath), "Missing way_sign PNG texture: " + pngPath);
        BufferedImage img = ImageIO.read(pngPath.toFile());
        assertNotNull(img, "Unreadable PNG texture: " + pngPath);
        assertTrue(img.getWidth() >= 16 && img.getHeight() >= 16,
                pngPath + ": dimensions must be >= 16x16, got " + img.getWidth() + "x" + img.getHeight());
        assertEquals(0, img.getWidth() % 16,
                pngPath + ": width must be divisible by 16 for miplevel-4 safety, got " + img.getWidth());
        assertEquals(0, img.getHeight() % 16,
                pngPath + ": height must be divisible by 16 for miplevel-4 safety, got " + img.getHeight());

        int opaqueCount = 0;
        for (int y = 0; y < img.getHeight(); y++) {
            for (int x = 0; x < img.getWidth(); x++) {
                if (((img.getRGB(x, y) >>> 24) & 0xFF) > 0) {
                    opaqueCount++;
                }
            }
        }
        assertTrue(opaqueCount >= 32,
                pngPath + ": texture appears blank/transparent (opaquePixels=" + opaqueCount + ")");
    }

    private static Set<String> listActiveJsonStems(Path dir) throws IOException {
        assertTrue(Files.isDirectory(dir), "Missing directory: " + dir);
        Set<String> stems = new LinkedHashSet<>();
        try (Stream<Path> stream = Files.list(dir)) {
            stream.filter(Files::isRegularFile)
                    .map(p -> p.getFileName().toString())
                    .filter(fn -> fn.endsWith(".json") && !fn.startsWith("_"))
                    .sorted()
                    .forEach(fn -> stems.add(fn.substring(0, fn.length() - 5)));
        }
        return stems;
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in JSON file: " + path);
        JsonElement el = JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8));
        assertTrue(el.isJsonObject(), "Expected JSON object root in: " + path);
        return el.getAsJsonObject();
    }
}
