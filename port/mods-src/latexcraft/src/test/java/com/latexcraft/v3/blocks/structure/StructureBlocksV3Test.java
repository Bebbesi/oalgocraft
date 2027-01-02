package com.latexcraft.v3.blocks.structure;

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
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.TransparentBlock;
import net.minecraft.world.level.block.WaterloggedTransparentBlock;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 verification suite for V3 Architectural Building &amp; Structural Blocks
 * ({@link ModStructureBlocksV3} — 48 blocks across 4 architectural suites).
 */
final class StructureBlocksV3Test {

    private static final Set<String> NON_OPAQUE_STEMS = Set.of(
            ModStructureBlocksV3.ARMORED_BLAST_WINDOW_ID,
            ModStructureBlocksV3.ABYSSAL_DOME_GLASS_ID,
            ModStructureBlocksV3.SCORCHED_CHROME_GRATING_ID
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataLcRoot;
    private static Path fragmentPath;

    @BeforeAll
    static void locateRoots() {
        Path cur = Path.of("").toAbsolutePath();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        moduleRoot = cur;
        assetsRoot = cur.resolve("src/main/resources/assets/latexcraft");
        dataLcRoot = cur.resolve("src/main/resources/data/latexcraft");
        fragmentPath = cur.resolve("tools/v3_fragments/lc1_struct_40var.json");
    }

    @Test
    void registryCatalogBlockClassesAndDedicatedServerSideSafetyAreValid() throws Exception {
        assertEquals(48, ModStructureBlocksV3.REGISTERED_BLOCK_IDS.size(),
                "Expected 48 architectural structure blocks (>= 42 required)");
        assertEquals(48, new HashSet<>(ModStructureBlocksV3.REGISTERED_BLOCK_IDS).size(),
                "Duplicate structural block ID detected");
        assertEquals(16, ModStructureBlocksV3.TEMPLE_MASONRY_IDS.size());
        assertEquals(14, ModStructureBlocksV3.INDUSTRIAL_CITADEL_IDS.size());
        assertEquals(9, ModStructureBlocksV3.ABYSSAL_SANCTUARY_IDS.size());
        assertEquals(9, ModStructureBlocksV3.VOLCANIC_ARENA_IDS.size());
        assertEquals(6, ModStructureBlocksV3.STAIRS_IDS.size());
        assertEquals(6, ModStructureBlocksV3.SLAB_IDS.size());
        assertEquals(5, ModStructureBlocksV3.WALL_IDS.size());
        assertEquals(5, ModStructureBlocksV3.PILLAR_IDS.size());
        assertEquals(23, ModStructureBlocksV3.MULTI_TILE_VARIANT_COUNTS.size());

        for (String id : ModStructureBlocksV3.REGISTERED_BLOCK_IDS) {
            assertTrue(id.startsWith(ModStructureBlocksV3.PREFIX),
                    "All structural block IDs must carry v3_struct_ prefix: " + id);
            assertTrue(ModStructureBlocksV3.LIGHT_LEVELS.containsKey(id),
                    "Missing light level catalog entry: " + id);
        }

        // Custom block class hierarchy & boss-arena seal constants
        assertTrue(TransparentBlock.class.isAssignableFrom(BlastWindowGlassBlock.class));
        assertTrue(TransparentBlock.class.isAssignableFrom(AbyssalDomeGlassBlock.class));
        assertTrue(WaterloggedTransparentBlock.class.isAssignableFrom(ScorchedChromeGratingBlock.class));
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(ScorchedChromeGratingBlock.class));
        assertNotNull(ArenaSealedTrimBlock.class.getDeclaredField("SEALED"));
        assertTrue(net.minecraft.world.level.block.Block.class.isAssignableFrom(ArenaSealedTrimBlock.class));
        assertEquals(1_200.0F, ArenaSealedTrimBlock.UNSEALED_BLAST_RESISTANCE);
        assertEquals(3_600_000.0F, ArenaSealedTrimBlock.SEALED_BLAST_RESISTANCE);
        assertEquals(3, ArenaSealedTrimBlock.UNSEALED_LIGHT_LEVEL);
        assertEquals(10, ArenaSealedTrimBlock.SEALED_LIGHT_LEVEL);

        // Strictly dedicated-server safe (zero client imports, zero UTF-8 BOM)
        List<String> javaFiles = List.of(
                "ModStructureBlocksV3.java",
                "BlastWindowGlassBlock.java",
                "AbyssalDomeGlassBlock.java",
                "ScorchedChromeGratingBlock.java",
                "ArenaSealedTrimBlock.java"
        );
        for (String file : javaFiles) {
            Path p = moduleRoot.resolve("src/main/java/com/latexcraft/v3/blocks/structure/" + file);
            assertTrue(Files.isRegularFile(p), "Missing Java source: " + file);
            String src = readUtf8NoBom(p);
            assertFalse(src.contains("net.minecraft.client."), file + " must stay dedicated-server safe");
            assertFalse(src.contains("com.mojang.blaze3d."), file + " must not import Blaze3D");
        }
    }

    @Test
    void allBlockstatesMultiTileVariantsModelsAndMc264ItemDefinitionsAreValid() throws IOException {
        Set<String> referencedTextures = new HashSet<>();

        for (String id : ModStructureBlocksV3.REGISTERED_BLOCK_IDS) {
            Path bsPath = assetsRoot.resolve("blockstates/" + id + ".json");
            Path itemDefPath = assetsRoot.resolve("items/" + id + ".json");
            Path itemModelPath = assetsRoot.resolve("models/item/" + id + ".json");
            assertTrue(Files.isRegularFile(bsPath), "Missing blockstate: " + id);
            assertTrue(Files.isRegularFile(itemDefPath), "Missing MC 26.4 item def: " + id);
            assertTrue(Files.isRegularFile(itemModelPath), "Missing item model: " + id);

            JsonObject itemDef = JsonParser.parseString(readUtf8NoBom(itemDefPath)).getAsJsonObject();
            assertEquals("latexcraft:item/" + id,
                    itemDef.getAsJsonObject("model").get("model").getAsString());

            JsonObject itemModel = JsonParser.parseString(readUtf8NoBom(itemModelPath)).getAsJsonObject();
            String imParent = itemModel.get("parent").getAsString();
            assertTrue(imParent.startsWith("latexcraft:block/"), "Unexpected item model parent: " + imParent);
            assertTrue(Files.isRegularFile(
                    assetsRoot.resolve("models/block/" + imParent.substring("latexcraft:block/".length()) + ".json")),
                    "Missing block model referenced by item model: " + imParent);

            JsonObject bs = JsonParser.parseString(readUtf8NoBom(bsPath)).getAsJsonObject();
            Set<String> modelRefs = new HashSet<>();
            if (bs.has("variants")) {
                JsonObject variants = bs.getAsJsonObject("variants");
                if (ModStructureBlocksV3.STAIRS_IDS.contains(id)) {
                    assertEquals(40, variants.size(), "Stairs must declare all 40 facing/half/shape variants: " + id);
                } else if (ModStructureBlocksV3.SLAB_IDS.contains(id)) {
                    assertEquals(Set.of("type=bottom", "type=top", "type=double"), variants.keySet());
                } else if (ModStructureBlocksV3.PILLAR_IDS.contains(id)) {
                    assertEquals(Set.of("axis=x", "axis=y", "axis=z"), variants.keySet());
                } else if (id.equals(ModStructureBlocksV3.ARENA_SEALED_TRIM_ID)) {
                    assertEquals(Set.of("sealed=false", "sealed=true"), variants.keySet());
                } else if (id.equals(ModStructureBlocksV3.SCORCHED_CHROME_GRATING_ID)) {
                    assertEquals(Set.of("waterlogged=false", "waterlogged=true"), variants.keySet());
                }

                // Verify multi-tile variant arrays (2-4 subtle variations) on all broad wall/floor materials
                if (ModStructureBlocksV3.MULTI_TILE_VARIANT_COUNTS.containsKey(id)) {
                    int expectedCount = ModStructureBlocksV3.MULTI_TILE_VARIANT_COUNTS.get(id);
                    String checkKey = ModStructureBlocksV3.PILLAR_IDS.contains(id) ? "axis=y" : "";
                    JsonElement apply = variants.get(checkKey);
                    assertTrue(apply != null && apply.isJsonArray(),
                            id + " must declare weighted multi-tile variant array for anti-repetition");
                    assertEquals(expectedCount, apply.getAsJsonArray().size(),
                            id + " multi-tile variant count mismatch");
                }

                for (Map.Entry<String, JsonElement> e : variants.entrySet()) {
                    collectModelRefs(e.getValue(), modelRefs);
                }
            } else if (bs.has("multipart")) {
                assertTrue(ModStructureBlocksV3.WALL_IDS.contains(id), "Unexpected multipart blockstate: " + id);
                JsonArray mp = bs.getAsJsonArray("multipart");
                assertEquals(9, mp.size(), "Wall multipart must declare 9 post/low/tall rules: " + id);
                for (JsonElement part : mp) {
                    collectModelRefs(part.getAsJsonObject().get("apply"), modelRefs);
                }
            }
            assertFalse(modelRefs.isEmpty(), "No block models referenced by blockstate: " + id);

            for (String mRef : modelRefs) {
                assertTrue(mRef.startsWith("latexcraft:block/"), "Unexpected block model ref: " + mRef);
                String mName = mRef.substring("latexcraft:block/".length());
                Path mPath = assetsRoot.resolve("models/block/" + mName + ".json");
                assertTrue(Files.isRegularFile(mPath), "Missing block model: " + mName);
                JsonObject mObj = JsonParser.parseString(readUtf8NoBom(mPath)).getAsJsonObject();
                if (mObj.has("textures")) {
                    for (Map.Entry<String, JsonElement> te : mObj.getAsJsonObject("textures").entrySet()) {
                        String tRef = te.getValue().getAsString();
                        if (tRef.startsWith("latexcraft:block/")) {
                            referencedTextures.add(tRef.substring("latexcraft:block/".length()));
                        }
                    }
                }
            }
        }

        // Verify glass translucent render_type and cutout grating render_type
        for (String glassId : List.of(
                ModStructureBlocksV3.ARMORED_BLAST_WINDOW_ID,
                ModStructureBlocksV3.ABYSSAL_DOME_GLASS_ID)) {
            JsonObject m = JsonParser.parseString(
                    readUtf8NoBom(assetsRoot.resolve("models/block/" + glassId + ".json"))).getAsJsonObject();
            assertEquals("translucent", m.get("render_type").getAsString(),
                    glassId + " must declare render_type=translucent");
        }
        JsonObject grateM = JsonParser.parseString(readUtf8NoBom(
                assetsRoot.resolve("models/block/" + ModStructureBlocksV3.SCORCHED_CHROME_GRATING_ID + ".json")))
                .getAsJsonObject();
        assertEquals("minecraft:cutout", grateM.get("render_type").getAsString(),
                "scorched_chrome_grating must declare render_type=minecraft:cutout");

        assertEquals(90, referencedTextures.size(), "Expected 90 unique v3_struct_* diffuse texture stems");
    }

    @Test
    void allNinetyLabPbrTripletsPassSeamlessWrapCrossVariantCompatibilityAndBlissCaps() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");
        List<Path> diffuseFiles;
        try (var stream = Files.list(texDir)) {
            diffuseFiles = stream
                    .filter(p -> {
                        String n = p.getFileName().toString();
                        return n.startsWith(ModStructureBlocksV3.PREFIX)
                                && n.endsWith(".png")
                                && !n.endsWith("_n.png")
                                && !n.endsWith("_s.png");
                    })
                    .sorted()
                    .toList();
        }
        assertEquals(90, diffuseFiles.size(), "Expected 90 v3_struct_* diffuse textures (270 LabPBR PNGs)");

        boolean sawBlastGlassAlpha = false;
        boolean sawDomeGlassAlpha = false;
        boolean sawGrateCutoutAlpha = false;

        for (Path dPath : diffuseFiles) {
            String fileName = dPath.getFileName().toString();
            String stem = fileName.substring(0, fileName.length() - 4);
            Path nPath = texDir.resolve(stem + "_n.png");
            Path sPath = texDir.resolve(stem + "_s.png");
            assertTrue(Files.isRegularFile(nPath), "Missing LabPBR _n map: " + stem);
            assertTrue(Files.isRegularFile(sPath), "Missing LabPBR _s map: " + stem);

            BufferedImage diff = ImageIO.read(dPath.toFile());
            BufferedImage norm = ImageIO.read(nPath.toFile());
            BufferedImage spec = ImageIO.read(sPath.toFile());
            assertEquals(64, diff.getWidth(), stem + " must be 64x64");
            assertEquals(64, diff.getHeight(), stem + " must be 64x64");
            assertEquals(64, norm.getWidth());
            assertEquals(64, norm.getHeight());
            assertEquals(64, spec.getWidth());
            assertEquals(64, spec.getHeight());

            double sumR = 0.0, sumG = 0.0, sumR2 = 0.0, sumG2 = 0.0;
            double sumSR = 0.0, sumSG = 0.0, sumSR2 = 0.0, sumSG2 = 0.0;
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

                    if (dA == 0) {
                        assertEquals(0, dR | dG | dB, stem + ": transparent pixel must have R=G=B=0");
                    }
                    if (stem.equals(ModStructureBlocksV3.ARMORED_BLAST_WINDOW_ID) && dA > 0 && dA < 255) {
                        sawBlastGlassAlpha = true;
                    }
                    if (stem.equals(ModStructureBlocksV3.ABYSSAL_DOME_GLASS_ID) && dA > 0 && dA < 255) {
                        sawDomeGlassAlpha = true;
                    }
                    if (stem.equals(ModStructureBlocksV3.SCORCHED_CHROME_GRATING_ID) && dA == 0) {
                        sawGrateCutoutAlpha = true;
                    }
                    if (dA < 255) {
                        assertEquals(255, sA, stem + ": emissive leak on transparent/translucent pixel");
                    }
                    if (sA < 255) {
                        int maxRgb = Math.max(dR, Math.max(dG, dB));
                        assertTrue(maxRgb <= 232, stem + ": emissive diffuse exceeds Bliss 232 cap: " + maxRgb);
                    }
                    assertTrue(sA >= 1, stem + "_s alpha must be >= 1");
                    assertTrue(sG != 255, stem + "_s G=255 forbidden");
                    if (sG >= 230) {
                        assertTrue(sR <= 190, stem + "_s metallic smoothness exceeds 190: " + sR);
                    } else {
                        assertTrue(sR <= 240, stem + "_s dielectric smoothness exceeds 240: " + sR);
                    }
                    sumSR += sR;
                    sumSG += sG;
                    sumSR2 += (double) sR * sR;
                    sumSG2 += (double) sG * sG;

                    int nArgb = norm.getRGB(x, y);
                    int nA = (nArgb >>> 24) & 0xFF;
                    int nR = (nArgb >>> 16) & 0xFF;
                    int nG = (nArgb >>> 8) & 0xFF;
                    int nB = nArgb & 0xFF;
                    assertTrue(nR >= 100 && nR <= 156 && nG >= 100 && nG <= 156,
                            stem + "_n harsh slope at " + x + "," + y);
                    assertTrue(nB >= 200 && nA >= 180, stem + "_n low AO/POM");
                    sumR += nR;
                    sumG += nG;
                    sumR2 += (double) nR * nR;
                    sumG2 += (double) nG * nG;
                }
            }
            double meanR = sumR / 4096.0;
            double meanG = sumG / 4096.0;
            double stdR = Math.sqrt(Math.max(0.0, (sumR2 / 4096.0) - meanR * meanR));
            double stdG = Math.sqrt(Math.max(0.0, (sumG2 / 4096.0) - meanG * meanG));
            assertTrue(stdR <= 10.5 && stdG <= 10.5, stem + "_n high std: " + stdR + "," + stdG);
            assertTrue(stdR >= 0.8 || stdG >= 0.8, stem + "_n flat normal: " + stdR + "," + stdG);
            assertTrue(Math.abs(meanR - 128.0) <= 3.0 && Math.abs(meanG - 128.0) <= 3.0,
                    stem + "_n mean drift: " + meanR + "," + meanG);
            double meanSR = sumSR / 4096.0;
            double meanSG = sumSG / 4096.0;
            double stdSR = Math.sqrt(Math.max(0.0, (sumSR2 / 4096.0) - meanSR * meanSR));
            double stdSG = Math.sqrt(Math.max(0.0, (sumSG2 / 4096.0) - meanSG * meanSG));
            assertTrue(stdSR >= 0.5 || stdSG >= 0.5, stem + "_s flat specular: " + stdSR + "," + stdSG);

            // Strict toroidal wrap check on every tiling opaque building surface
            if (!NON_OPAQUE_STEMS.contains(stem) && !stem.endsWith("_top")) {
                double seamX = 0.0, adjX = 0.0, seamY = 0.0, adjY = 0.0;
                for (int i = 0; i < 64; i++) {
                    seamX += rgbDiff(diff.getRGB(0, i), diff.getRGB(63, i));
                    adjX += 0.5 * (rgbDiff(diff.getRGB(0, i), diff.getRGB(1, i))
                            + rgbDiff(diff.getRGB(62, i), diff.getRGB(63, i)));
                    seamY += rgbDiff(diff.getRGB(i, 0), diff.getRGB(i, 63));
                    adjY += 0.5 * (rgbDiff(diff.getRGB(i, 0), diff.getRGB(i, 1))
                            + rgbDiff(diff.getRGB(i, 62), diff.getRGB(i, 63)));
                }
                double dx = seamX / 64.0;
                double dy = seamY / 64.0;
                double jx = dx / (adjX / 64.0 + 0.5);
                double jy = dy / (adjY / 64.0 + 0.5);
                assertTrue(dx < 8.0 && dy < 8.0, stem + " wrap seam too high: dx=" + dx + " dy=" + dy);
                assertTrue(jx <= 1.35 && jy <= 1.35, stem + " jump ratio too high: jx=" + jx + " jy=" + jy);
            }
        }

        assertTrue(sawBlastGlassAlpha, "armored_blast_window must have semi-translucent glass pixels");
        assertTrue(sawDomeGlassAlpha, "abyssal_dome_glass must have semi-translucent glass pixels");
        assertTrue(sawGrateCutoutAlpha, "scorched_chrome_grating must have cutout transparent grate slots");

        // Cross-variant seamless edge compatibility check: any variant_i next to variant_j must tile seamlessly!
        for (Map.Entry<String, Integer> entry : ModStructureBlocksV3.MULTI_TILE_VARIANT_COUNTS.entrySet()) {
            String base = entry.getKey();
            int count = entry.getValue();
            BufferedImage[] imgs = new BufferedImage[count];
            for (int v = 0; v < count; v++) {
                imgs[v] = ImageIO.read(texDir.resolve(base + "_" + v + ".png").toFile());
            }
            for (int i = 0; i < count; i++) {
                for (int j = 0; j < count; j++) {
                    if (i == j) {
                        continue;
                    }
                    double cdx = 0.0, cdy = 0.0;
                    for (int k = 0; k < 64; k++) {
                        cdx += rgbDiff(imgs[i].getRGB(63, k), imgs[j].getRGB(0, k));
                        cdy += rgbDiff(imgs[i].getRGB(k, 63), imgs[j].getRGB(k, 0));
                    }
                    assertTrue(cdx / 64.0 < 8.0 && cdy / 64.0 < 8.0,
                            base + " cross-variant seam (" + i + "->" + j + ") too high");
                }
            }
        }
    }

    @Test
    void allFortyEightSingularLootTablesAndEightyFourRecipesAreValid() throws IOException {
        for (String id : ModStructureBlocksV3.REGISTERED_BLOCK_IDS) {
            Path ltPath = dataLcRoot.resolve("loot_table/blocks/" + id + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing block loot table: " + id);
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("\"conditions\"") || raw.contains("\"functions\""),
                    id + " loot table must use singular MC 26.4 condition/modifier");
            JsonObject lt = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:block", lt.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, lt.get("random_sequence").getAsString());
            if (ModStructureBlocksV3.SLAB_IDS.contains(id)) {
                assertTrue(raw.contains("\"type\": \"minecraft:match_block\""),
                        "Slab must use MC 26.4 match_block: " + id);
                assertTrue(raw.contains("\"type\": \"double\""),
                        "Slab must drop 2 when type=double: " + id);
            }

            // Every block must have a survival crafting recipe
            Path craftPath = dataLcRoot.resolve("recipe/" + id + ".json");
            assertTrue(Files.isRegularFile(craftPath), "Missing crafting recipe: " + id);
            JsonObject craft = JsonParser.parseString(readUtf8NoBom(craftPath)).getAsJsonObject();
            assertEquals("latexcraft:" + id, craft.getAsJsonObject("result").get("id").getAsString());
        }

        // All stairs, slabs, walls must also have stonecutting recipes
        for (List<String> group : List.of(
                ModStructureBlocksV3.STAIRS_IDS,
                ModStructureBlocksV3.SLAB_IDS,
                ModStructureBlocksV3.WALL_IDS)) {
            for (String id : group) {
                Path scPath = dataLcRoot.resolve("recipe/" + id + "_stonecutting.json");
                assertTrue(Files.isRegularFile(scPath), "Missing stonecutting recipe: " + id);
                JsonObject sc = JsonParser.parseString(readUtf8NoBom(scPath)).getAsJsonObject();
                assertEquals("minecraft:stonecutting", sc.get("type").getAsString());
                assertEquals("latexcraft:" + id, sc.getAsJsonObject("result").get("id").getAsString());
            }
        }

        long totalRecipes;
        try (var stream = Files.list(dataLcRoot.resolve("recipe"))) {
            totalRecipes = stream
                    .filter(p -> p.getFileName().toString().startsWith(ModStructureBlocksV3.PREFIX))
                    .count();
        }
        assertEquals(84L, totalRecipes, "Expected 84 v3_struct_* crafting + stonecutting recipes");
    }

    @Test
    void v3FragmentSchemaBilingualParityAndSingularTagsAreValid() throws IOException {
        assertTrue(Files.isRegularFile(fragmentPath), "Missing V3 fragment: " + fragmentPath);
        JsonObject frag = JsonParser.parseString(readUtf8NoBom(fragmentPath)).getAsJsonObject();
        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc1-struct-40var", frag.get("worker").getAsString());

        JsonArray mods = frag.getAsJsonArray("bootstrap_modules");
        assertEquals(1, mods.size());
        assertEquals("com.latexcraft.v3.blocks.structure.ModStructureBlocksV3",
                mods.get(0).getAsJsonObject().get("class").getAsString());

        JsonArray tabItems = frag.getAsJsonObject("creative_tab_items").getAsJsonArray("structure");
        assertEquals(48, tabItems.size());

        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(48, en.size());
        assertEquals(en.keySet(), it.keySet(), "lang_en and lang_it must have 100% key parity");
        for (String id : ModStructureBlocksV3.REGISTERED_BLOCK_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(en.has(key) && !en.get(key).getAsString().isBlank(), "Missing EN key: " + key);
            assertTrue(it.has(key) && !it.get(key).getAsString().isBlank(), "Missing IT key: " + key);
            assertFalse(en.get(key).getAsString().contains("%"), "Unexpected bare % in EN: " + key);
            assertFalse(it.get(key).getAsString().contains("%"), "Unexpected bare % in IT: " + key);
        }

        JsonObject tags = frag.getAsJsonObject("tags");
        for (String tagKey : tags.keySet()) {
            assertFalse(tagKey.contains(":blocks/") || tagKey.contains(":items/"),
                    "Legacy plural tag folder forbidden in MC 26.4: " + tagKey);
        }
        assertTagContainsAll(tags, "minecraft:block/stairs", ModStructureBlocksV3.STAIRS_IDS);
        assertTagContainsAll(tags, "minecraft:item/stairs", ModStructureBlocksV3.STAIRS_IDS);
        assertTagContainsAll(tags, "minecraft:block/slabs", ModStructureBlocksV3.SLAB_IDS);
        assertTagContainsAll(tags, "minecraft:item/slabs", ModStructureBlocksV3.SLAB_IDS);
        assertTagContainsAll(tags, "minecraft:block/walls", ModStructureBlocksV3.WALL_IDS);
        assertTagContainsAll(tags, "minecraft:item/walls", ModStructureBlocksV3.WALL_IDS);
        assertTagContainsAll(tags, "minecraft:block/blocks_motion_no_leaves", ModStructureBlocksV3.REGISTERED_BLOCK_IDS);
        assertTagContainsAll(tags, "latexcraft:block/v3_structure_blocks", ModStructureBlocksV3.REGISTERED_BLOCK_IDS);
        assertTagContainsAll(tags, "latexcraft:block/v3_boss_arena_blocks", ModStructureBlocksV3.VOLCANIC_ARENA_IDS);
    }

    private static void assertTagContainsAll(JsonObject tags, String tagKey, List<String> expectedIds) {
        assertTrue(tags.has(tagKey), "Fragment missing tag: " + tagKey);
        Set<String> actual = new HashSet<>();
        for (JsonElement el : tags.getAsJsonArray(tagKey)) {
            actual.add(el.getAsString());
        }
        for (String id : expectedIds) {
            assertTrue(actual.contains("latexcraft:" + id), tagKey + " missing latexcraft:" + id);
        }
    }

    private static void collectModelRefs(JsonElement apply, Set<String> out) {
        if (apply.isJsonObject()) {
            out.add(apply.getAsJsonObject().get("model").getAsString());
        } else if (apply.isJsonArray()) {
            for (JsonElement el : apply.getAsJsonArray()) {
                out.add(el.getAsJsonObject().get("model").getAsString());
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
