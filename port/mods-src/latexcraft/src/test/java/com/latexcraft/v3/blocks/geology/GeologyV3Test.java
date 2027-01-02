package com.latexcraft.v3.blocks.geology;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.nature.LatexFluidLoggable;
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
 * Comprehensive Wave 1 V3 verification suite for {@link ModGeologyV3}:
 * <ul>
 *   <li>48 distinct blocks: 12 natural vulcanized/volcanic rocks, 12 sculpted tapered spires &amp;
 *       stalactites, and 24 gem/crystal clusters &amp; budding cores across 6 mineral families.</li>
 *   <li>102 seamless 64x64 LabPBR 1.3 texture trios (306 PNGs): calm normals, calibrated speculars,
 *       active emissive channels on glowing veins/needles/gems, zero transparent emissive leaks,
 *       and strict 3x3 wrap jump-ratio bounds.</li>
 *   <li>4-variant weighted random rotation blockstates on all 18 full/slab rocks &amp; budding
 *       cores; 6-directional placement blockstates on all 18 gem clusters; reversible floor/ceiling
 *       states on stalactites/needles.</li>
 *   <li>Zero axis-aligned AABB overlaps (0 Z-fighting) across all 34 custom sculpted 3D models.</li>
 *   <li>MC 26.4 singular loot tables, inline worldgen feature/placed_feature pairs, 24 recipes,
 *       strictly server-safe Java sources, and valid {@code tools/v3_fragments/lc1_gems_36var.json}.</li>
 * </ul>
 */
final class GeologyV3Test {

    private static final List<String> VARIANT_SUFFIXES = List.of("", "_v2", "_v3", "_v4");
    private static final Set<String> REVERSIBLE_SPIRES = Set.of(
            ModGeologyV3.SPIRE_EMISSIVE_OBSIDIAN_NEEDLE_ID,
            ModGeologyV3.SPIRE_RUBBER_STALACTITE_ID,
            ModGeologyV3.SPIRE_RUBBER_STALAGMITE_ID,
            ModGeologyV3.SPIRE_ABYSSAL_GLOW_FANG_ID
    );
    private static final Set<String> EMISSIVE_TEXTURES = Set.of(
            ModGeologyV3.ROCK_MOLTEN_VEINED_ID,
            ModGeologyV3.ROCK_EMISSIVE_CRACKED_ID,
            ModGeologyV3.SPIRE_EMISSIVE_OBSIDIAN_NEEDLE_ID,
            ModGeologyV3.SPIRE_MOLTEN_VEIN_SPIKE_ID,
            ModGeologyV3.SPIRE_CRYSTAL_CROWNED_PINNACLE_ID,
            ModGeologyV3.SPIRE_THERMAL_CHIMNEY_VENT_ID,
            ModGeologyV3.SPIRE_EMISSIVE_VEIN_SHAFT_ID,
            ModGeologyV3.SPIRE_ABYSSAL_GLOW_FANG_ID
    );

    private static Path modRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path fragmentPath;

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
        fragmentPath = p.resolve("tools/v3_fragments/lc1_gems_36var.json");
    }

    @Test
    void registryContractBlockCountsFluidLoggingLightLevelsAndServerSafetyAreValid() throws IOException {
        assertEquals(12, ModGeologyV3.ROCK_BLOCK_IDS.size());
        assertEquals(12, ModGeologyV3.SPIRE_BLOCK_IDS.size());
        assertEquals(18, ModGeologyV3.GEM_CLUSTER_IDS.size());
        assertEquals(6, ModGeologyV3.BUDDING_CORE_IDS.size());
        assertEquals(24, ModGeologyV3.GEM_BLOCK_IDS.size());
        assertEquals(48, ModGeologyV3.ALL_BLOCK_IDS.size());
        assertEquals(18, ModGeologyV3.SEAMLESS_4VAR_BLOCK_IDS.size());
        assertEquals(10, ModGeologyV3.WORLDGEN_FEATURE_IDS.size());
        assertEquals(6, ModGeologyV3.GEM_FAMILIES.size());

        Set<String> uniqueIds = new LinkedHashSet<>(ModGeologyV3.ALL_BLOCK_IDS);
        assertEquals(48, uniqueIds.size(), "All 48 geology block IDs must be unique");
        for (String id : ModGeologyV3.ALL_BLOCK_IDS) {
            assertTrue(id.startsWith("v3_geo_"), "Block ID must use v3_geo_ prefix: " + id);
            assertTrue(ModGeologyV3.LIGHT_LEVELS.containsKey(id), "Missing light level entry for: " + id);
        }

        // Verify fluid-logging contracts for all non-full 3D geology classes
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(TaperedSpireBlock.class));
        assertTrue(LatexFluidLoggable.class.isAssignableFrom(TaperedSpireBlock.class));
        assertTrue(LatexFluidLoggable.class.isAssignableFrom(PointedStalactiteBlock.class));
        assertTrue(LatexFluidLoggable.class.isAssignableFrom(ThermalVentSpireBlock.class));
        assertTrue(LatexFluidLoggable.class.isAssignableFrom(DirectionalCrystalClusterBlock.class));

        // Verify ascending gem light levels across all 6 families
        assertEquals(13, ModGeologyV3.LIGHT_LEVELS.get(ModGeologyV3.SPIRE_EMISSIVE_OBSIDIAN_NEEDLE_ID));
        assertEquals(9, ModGeologyV3.LIGHT_LEVELS.get(ModGeologyV3.ROCK_MOLTEN_VEINED_ID));
        assertEquals(10, ModGeologyV3.LIGHT_LEVELS.get(ModGeologyV3.ROCK_EMISSIVE_CRACKED_ID));
        for (String fam : ModGeologyV3.GEM_FAMILIES) {
            int lSmall = ModGeologyV3.LIGHT_LEVELS.get("v3_geo_gem_" + fam + "_bud_small");
            int lMed = ModGeologyV3.LIGHT_LEVELS.get("v3_geo_gem_" + fam + "_cluster_medium");
            int lLarge = ModGeologyV3.LIGHT_LEVELS.get("v3_geo_gem_" + fam + "_cluster_large");
            int lCore = ModGeologyV3.LIGHT_LEVELS.get("v3_geo_gem_" + fam + "_budding_core");
            assertTrue(lSmall > 0 && lSmall < lMed && lMed < lLarge && lLarge <= 15,
                    "Ascending crystal light levels required for family " + fam);
            assertTrue(lCore >= 7 && lCore <= 12, "Budding core light out of range for " + fam);
        }

        // Verify zero client imports and zero UTF-8 BOM across all Java files in geology package
        Path javaDir = modRoot.resolve("src/main/java/com/latexcraft/v3/blocks/geology");
        List<Path> javaFiles = Files.list(javaDir).filter(p -> p.toString().endsWith(".java")).toList();
        assertEquals(7, javaFiles.size(), "Expected 7 Java classes in v3.blocks.geology");
        for (Path jf : javaFiles) {
            String src = readUtf8NoBom(jf);
            assertFalse(src.contains("import net.minecraft.client."), "Client import forbidden in " + jf.getFileName());
            assertFalse(src.contains("com.mojang.blaze3d"), "Blaze3D import forbidden in " + jf.getFileName());
        }
    }

    @Test
    void all102LabPbrTextureTriosPassSeamlessnessCalmNormalsAndEmissiveRules() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");
        List<String> stems = new ArrayList<>();
        for (String id : ModGeologyV3.SEAMLESS_4VAR_BLOCK_IDS) {
            for (String suf : VARIANT_SUFFIXES) {
                stems.add(id + suf);
            }
        }
        stems.addAll(ModGeologyV3.SPIRE_BLOCK_IDS);
        stems.addAll(ModGeologyV3.GEM_CLUSTER_IDS);
        assertEquals(102, stems.size(), "Expected 102 seamless LabPBR 1.3 texture sets");

        for (String stem : stems) {
            BufferedImage diff = ImageIO.read(texDir.resolve(stem + ".png").toFile());
            BufferedImage norm = ImageIO.read(texDir.resolve(stem + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(texDir.resolve(stem + "_s.png").toFile());
            assertNotNull(diff, "Missing diffuse: " + stem);
            assertNotNull(norm, "Missing normal: " + stem);
            assertNotNull(spec, "Missing specular: " + stem);
            assertEquals(64, diff.getWidth(), stem + " width");
            assertEquals(64, diff.getHeight(), stem + " height");
            assertEquals(64, norm.getWidth(), stem + "_n width");
            assertEquals(64, spec.getWidth(), stem + "_s width");

            int count = 64 * 64;
            int emissivePixels = 0;
            double sumR = 0.0, sumG = 0.0, sumR2 = 0.0, sumG2 = 0.0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int dA = (diff.getRGB(x, y) >>> 24) & 0xFF;
                    assertEquals(255, dA, stem + " must be opaque 64x64 RGBA");

                    int sArgb = spec.getRGB(x, y);
                    int sA = (sArgb >>> 24) & 0xFF;
                    int sR = (sArgb >>> 16) & 0xFF;
                    int sG = (sArgb >>> 8) & 0xFF;
                    assertTrue(sA >= 1, stem + " invalid specular alpha 0");
                    assertTrue(sG != 255 && sG <= 229, stem + " invalid dielectric F0: " + sG);
                    assertTrue(sR <= 240, stem + " dielectric smoothness too high: " + sR);
                    if (sA < 255) {
                        emissivePixels++;
                    }

                    int nArgb = norm.getRGB(x, y);
                    int nA = (nArgb >>> 24) & 0xFF;
                    int nR = (nArgb >>> 16) & 0xFF;
                    int nG = (nArgb >>> 8) & 0xFF;
                    int nB = nArgb & 0xFF;
                    assertTrue(nR >= 100 && nR <= 156 && nG >= 100 && nG <= 156, stem + " harsh normal");
                    assertTrue(nB >= 200 && nA >= 180, stem + " low AO or POM height");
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
            assertTrue(stdR <= 10.5 && stdG <= 10.5, stem + " noisy normal std: " + stdR + "," + stdG);
            assertTrue(Math.abs(meanR - 128.0) <= 3.0 && Math.abs(meanG - 128.0) <= 3.0, stem + " tilted normal mean");

            boolean expectsEmissive = EMISSIVE_TEXTURES.contains(stem) || stem.startsWith("v3_geo_gem_");
            if (expectsEmissive) {
                assertTrue(emissivePixels >= 120, stem + " must have active LabPBR emissive pixels, found " + emissivePixels);
            }

            // 3x3 wrap-edge seamlessness ratio + strict < 8.0 full-cube diffuse & _s RGBA wrap bounds
            double seamX = 0.0, adjX0 = 0.0, adjX1 = 0.0;
            double seamY = 0.0, adjY0 = 0.0, adjY1 = 0.0;
            double specSeamX = 0.0, specSeamY = 0.0;
            for (int i = 0; i < 64; i++) {
                seamX += rgbDiff(diff.getRGB(0, i), diff.getRGB(63, i));
                adjX0 += rgbDiff(diff.getRGB(0, i), diff.getRGB(1, i));
                adjX1 += rgbDiff(diff.getRGB(62, i), diff.getRGB(63, i));
                seamY += rgbDiff(diff.getRGB(i, 0), diff.getRGB(i, 63));
                adjY0 += rgbDiff(diff.getRGB(i, 0), diff.getRGB(i, 1));
                adjY1 += rgbDiff(diff.getRGB(i, 62), diff.getRGB(i, 63));
                specSeamX += rgbaDiff(spec.getRGB(0, i), spec.getRGB(63, i));
                specSeamY += rgbaDiff(spec.getRGB(i, 0), spec.getRGB(i, 63));
            }
            double dx = seamX / 64.0;
            double dy = seamY / 64.0;
            double jumpX = dx / (0.5 * ((adjX0 + adjX1) / 64.0) + 0.5);
            double jumpY = dy / (0.5 * ((adjY0 + adjY1) / 64.0) + 0.5);
            assertTrue(jumpX <= 1.35 && jumpY <= 1.35,
                    stem + " wrap jump ratio too high: jumpX=" + jumpX + ", jumpY=" + jumpY);

            boolean isFullCube = stem.startsWith("v3_geo_rock_") || stem.contains("_budding_core");
            if (isFullCube) {
                assertTrue(dx < 8.0 && dy < 8.0,
                        stem + " diffuse wrap seam >= 8.0: dx=" + dx + ", dy=" + dy);
                double sdx = specSeamX / 64.0;
                double sdy = specSeamY / 64.0;
                assertTrue(sdx < 8.0 && sdy < 8.0,
                        stem + "_s.png RGBA wrap seam >= 8.0: dx=" + sdx + ", dy=" + sdy);
            }
        }
    }

    @Test
    void allBlockstatesSculpted3dModelsItemsLootTablesRecipesWorldgenAndFragmentAreValid() throws IOException {
        Set<String> validBlockIds = Set.copyOf(ModGeologyV3.ALL_BLOCK_IDS);

        for (String id : ModGeologyV3.ALL_BLOCK_IDS) {
            Path bsPath = assetsRoot.resolve("blockstates/" + id + ".json");
            assertTrue(Files.isRegularFile(bsPath), "Missing blockstate: " + id);
            JsonObject bs = JsonParser.parseString(readUtf8NoBom(bsPath)).getAsJsonObject();
            JsonObject variants = bs.getAsJsonObject("variants");
            assertNotNull(variants, "Missing variants in blockstate: " + id);

            // Verify 4-variant weighted random rotations on all rocks & budding cores
            if (ModGeologyV3.SEAMLESS_4VAR_BLOCK_IDS.contains(id)) {
                if (ModGeologyV3.ROCK_CINDER_SLAB_ID.equals(id)) {
                    assertTrue(variants.has("type=bottom") && variants.has("type=top") && variants.has("type=double"));
                    assertEquals(16, variants.getAsJsonArray("type=bottom").size());
                    assertEquals(16, variants.getAsJsonArray("type=top").size());
                    assertEquals(16, variants.getAsJsonArray("type=double").size());
                } else {
                    JsonArray arr = variants.getAsJsonArray("");
                    assertEquals(16, arr.size(), id + " must have 4 variants x 4 weighted rotations");
                    String rawBs = arr.toString();
                    for (String suf : VARIANT_SUFFIXES) {
                        assertTrue(rawBs.contains("latexcraft:block/" + id + suf), id + " missing variant " + suf);
                    }
                }
            }

            // Verify reversible ceiling/floor states on stalactites/needles
            if (REVERSIBLE_SPIRES.contains(id)) {
                assertTrue(variants.has("hanging=false") && variants.has("hanging=true"),
                        id + " must support both hanging=false and hanging=true");
                Path hangModel = assetsRoot.resolve("models/block/" + id + "_hanging.json");
                assertTrue(Files.isRegularFile(hangModel), "Missing inverted hanging model for " + id);
                validateSculpted3dModel(id + "_hanging", hangModel);
            }

            // Verify 6-directional floor/ceiling/wall placement on all 18 crystal buds & clusters
            if (ModGeologyV3.GEM_CLUSTER_IDS.contains(id)) {
                for (String dir : List.of("up", "down", "north", "south", "east", "west")) {
                    assertTrue(variants.has("facing=" + dir), id + " missing facing=" + dir);
                }
            }

            // Verify sculpted non-box 3D models on all spires & gem clusters
            Path modelPath = assetsRoot.resolve("models/block/" + id + ".json");
            assertTrue(Files.isRegularFile(modelPath), "Missing block model: " + id);
            if (ModGeologyV3.SPIRE_BLOCK_IDS.contains(id) || ModGeologyV3.GEM_CLUSTER_IDS.contains(id)) {
                validateSculpted3dModel(id, modelPath);
            }

            // Verify MC 26.4 item model + client item definition
            assertTrue(Files.isRegularFile(assetsRoot.resolve("models/item/" + id + ".json")));
            JsonObject itemDef = JsonParser.parseString(
                    readUtf8NoBom(assetsRoot.resolve("items/" + id + ".json"))).getAsJsonObject();
            assertEquals("latexcraft:item/" + id, itemDef.getAsJsonObject("model").get("model").getAsString());

            // Verify MC 26.4 singular loot table schema
            String lootRaw = readUtf8NoBom(dataRoot.resolve("loot_table/blocks/" + id + ".json"));
            assertFalse(lootRaw.contains("\"conditions\"") || lootRaw.contains("\"functions\""),
                    "Legacy plural loot keys forbidden in " + id);
            JsonObject loot = JsonParser.parseString(lootRaw).getAsJsonObject();
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, loot.get("random_sequence").getAsString());
        }

        // Verify all 10 MC 26.4 inline worldgen features & placed features (0 legacy config, 0 vanilla stone)
        for (String fid : ModGeologyV3.WORLDGEN_FEATURE_IDS) {
            String fRaw = readUtf8NoBom(dataRoot.resolve("worldgen/feature/" + fid + ".json"));
            assertFalse(fRaw.contains("\"config\""), fid + " must use MC 26.4 inline feature schema");
            assertFalse(fRaw.contains("minecraft:stone") || fRaw.contains("minecraft:deepslate"),
                    fid + " must never reference vanilla stone/deepslate");
            JsonObject fObj = JsonParser.parseString(fRaw).getAsJsonObject();
            assertTrue(fObj.has("type"), fid + " missing type");

            String pfRaw = readUtf8NoBom(dataRoot.resolve("worldgen/placed_feature/" + fid + ".json"));
            JsonObject pfObj = JsonParser.parseString(pfRaw).getAsJsonObject();
            assertEquals("latexcraft:" + fid, pfObj.get("feature").getAsString());
            assertTrue(pfObj.getAsJsonArray("placement").size() >= 4, fid + " placed_feature incomplete");
        }

        // Verify all 24 crafting recipes
        List<Path> recipeFiles = Files.list(dataRoot.resolve("recipe"))
                .filter(p -> p.getFileName().toString().startsWith("v3_geo_") && p.toString().endsWith(".json"))
                .toList();
        assertEquals(24, recipeFiles.size(), "Expected 24 v3_geo_* survival recipes");
        for (Path rf : recipeFiles) {
            JsonObject rec = JsonParser.parseString(readUtf8NoBom(rf)).getAsJsonObject();
            String resId = rec.getAsJsonObject("result").get("id").getAsString();
            assertTrue(resId.startsWith("latexcraft:v3_geo_"), "Unexpected recipe result in " + rf.getFileName());
            assertTrue(validBlockIds.contains(resId.substring("latexcraft:".length())), "Unregistered recipe result: " + resId);
        }

        // Verify V3 merger fragment compliance & 48/48 EN/IT parity
        assertTrue(Files.isRegularFile(fragmentPath), "Missing tools/v3_fragments/lc1_gems_36var.json");
        JsonObject frag = JsonParser.parseString(readUtf8NoBom(fragmentPath)).getAsJsonObject();
        assertEquals("lc1-gems-36var", frag.get("worker").getAsString());
        JsonArray boot = frag.getAsJsonArray("bootstrap_modules");
        assertEquals(1, boot.size());
        assertEquals("com.latexcraft.v3.blocks.geology.ModGeologyV3",
                boot.get(0).getAsJsonObject().get("class").getAsString());

        JsonArray creative = frag.getAsJsonObject("creative_tab_items").getAsJsonArray("geology");
        assertEquals(48, creative.size());

        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(48, langEn.size());
        assertEquals(48, langIt.size());
        assertEquals(langEn.keySet(), langIt.keySet());
        for (String id : ModGeologyV3.ALL_BLOCK_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(langEn.has(key) && !langEn.get(key).getAsString().isBlank(), "Missing EN lang: " + key);
            assertTrue(langIt.has(key) && !langIt.get(key).getAsString().isBlank(), "Missing IT lang: " + key);
        }

        JsonObject tags = frag.getAsJsonObject("tags");
        for (String tagKey : tags.keySet()) {
            assertFalse(tagKey.contains("/blocks/") || tagKey.contains("/items/"),
                    "Tag key must use MC 26.4 singular folder: " + tagKey);
        }
        assertEquals(48, tags.getAsJsonArray("minecraft:block/mineable/pickaxe").size());
    }

    private static void validateSculpted3dModel(String modelName, Path modelPath) throws IOException {
        JsonObject m = JsonParser.parseString(readUtf8NoBom(modelPath)).getAsJsonObject();
        JsonObject textures = m.getAsJsonObject("textures");
        assertNotNull(textures, modelName + " missing textures");
        for (String k : textures.keySet()) {
            String ref = textures.get(k).getAsString();
            if (ref.startsWith("latexcraft:block/")) {
                String stem = ref.substring("latexcraft:block/".length());
                assertTrue(Files.isRegularFile(assetsRoot.resolve("textures/block/" + stem + ".png")),
                        modelName + " references missing texture: " + ref);
            }
        }
        JsonArray elems = m.getAsJsonArray("elements");
        assertNotNull(elems, modelName + " missing elements");
        assertTrue(elems.size() >= 7, modelName + " must be sculpted multi-element non-box model (>=7 elems)");

        List<double[]> axisAligned = new ArrayList<>();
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
                        modelName + " elem " + i + " out of [0,16] bounds");
            }
            if (!e.has("rotation")) {
                axisAligned.add(b);
            }
        }
        double eps = 1e-5;
        for (int i = 0; i < axisAligned.size(); i++) {
            for (int j = i + 1; j < axisAligned.size(); j++) {
                double[] a = axisAligned.get(i);
                double[] b = axisAligned.get(j);
                double ox = Math.min(a[3], b[3]) - Math.max(a[0], b[0]);
                double oy = Math.min(a[4], b[4]) - Math.max(a[1], b[1]);
                double oz = Math.min(a[5], b[5]) - Math.max(a[2], b[2]);
                assertFalse(ox > eps && oy > eps && oz > eps,
                        modelName + " axis-aligned Z-fighting overlap between elements " + i + " & " + j);
            }
        }
    }

    private static double rgbDiff(int argb1, int argb2) {
        int r1 = (argb1 >>> 16) & 0xFF, g1 = (argb1 >>> 8) & 0xFF, b1 = argb1 & 0xFF;
        int r2 = (argb2 >>> 16) & 0xFF, g2 = (argb2 >>> 8) & 0xFF, b2 = argb2 & 0xFF;
        return (Math.abs(r1 - r2) + Math.abs(g1 - g2) + Math.abs(b1 - b2)) / 3.0;
    }

    private static double rgbaDiff(int argb1, int argb2) {
        int a1 = (argb1 >>> 24) & 0xFF, r1 = (argb1 >>> 16) & 0xFF, g1 = (argb1 >>> 8) & 0xFF, b1 = argb1 & 0xFF;
        int a2 = (argb2 >>> 24) & 0xFF, r2 = (argb2 >>> 16) & 0xFF, g2 = (argb2 >>> 8) & 0xFF, b2 = argb2 & 0xFF;
        return (Math.abs(a1 - a2) + Math.abs(r1 - r2) + Math.abs(g1 - g2) + Math.abs(b1 - b2)) / 4.0;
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
