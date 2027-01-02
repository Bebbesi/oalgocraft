package com.latexcraft.v3.trees;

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
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for LatexCraft V3 Trees ({@code com.latexcraft.v3.trees}):
 * <ul>
 *   <li>All 10 distinct tree species &amp; complete 13-block wood/foliage sets + 3 organic tree
 *       attachment blocks (133 blocks + 133 items total, zero duplicates, 100% server-safe).</li>
 *   <li>All 4 custom MC 26.4 tree placers &amp; pure geometry/anti-floating invariants.</li>
 *   <li>All 40 morphological worldgen tree features ({@code v3_tree_*}, &gt;= 30 required!) with
 *       native MC 26.4 inline schema and strict PR #1319 solid-ground heightmap predicates.</li>
 *   <li>All 103 LabPBR 1.3 64x64 texture triplets (309 block PNGs + 10 door icons): seamless 2D
 *       wrap, Studio-calm normals, metallic/dielectric specular caps, zero transparent emissive
 *       leaks, and Bliss-safe emissive RGB &lt;= 232.</li>
 *   <li>All 133 blockstates/models/items/singular loot tables, 100 wood recipes, and
 *       {@code tools/v3_fragments/lc1_trees_30var.json} schema &amp; EN/IT parity.</li>
 * </ul>
 */
final class TreesV3Test {

    private static final List<String> EXPECTED_SPECIES = List.of(
            "banyan_rubber",
            "weeping_white_latex",
            "obsidian_spirewood",
            "biolum_coralwood",
            "chrome_ironwood",
            "cinnabar_canopy",
            "hollow_root_giant",
            "tendril_mangrove",
            "crystal_blossom",
            "ash_rubber_pine"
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
        fragmentPath = p.resolve("tools/v3_fragments/lc1_trees_30var.json");
    }

    @Test
    void allTenSpeciesWoodSetsPlacersAndDedicatedServerSafetyHold() throws Exception {
        assertEquals(10, TreeSpeciesV3.values().length, "Expected exactly 10 V3 tree species");
        assertEquals(EXPECTED_SPECIES, List.of(TreeSpeciesV3.values()).stream().map(TreeSpeciesV3::slug).toList());
        assertEquals(10, ModTreesV3.woodSets().size());

        List<String> allBlockIds = ModTreesV3.allRegisteredBlockIds();
        assertEquals(133, allBlockIds.size(), "Expected 10*13 + 3 = 133 registered V3 tree blocks");
        assertEquals(allBlockIds.size(), new HashSet<>(allBlockIds).size(), "Duplicate V3 tree block ID detected");

        List<String> allFeatureIds = ModTreesV3.allWorldgenFeatureIds();
        assertTrue(allFeatureIds.size() >= 30, "Requirement demands >= 30 tree variations, found " + allFeatureIds.size());
        assertEquals(40, allFeatureIds.size(), "Expected 40 morphological tree variations (4 per species)");
        assertEquals(allFeatureIds.size(), new HashSet<>(allFeatureIds).size(), "Duplicate V3 tree feature ID");

        for (TreeSpeciesV3 sp : TreeSpeciesV3.values()) {
            ModTreesV3.WoodSetV3 set = ModTreesV3.woodSet(sp);
            assertEquals(13, set.blocks().size(), sp.slug() + " must expose 13 wood/foliage blocks");
            assertEquals(13, set.items().size(), sp.slug() + " must expose 13 wood/foliage items");
            assertNotNull(V3TreeSaplingBlock.createSpeciesGrower(sp));
        }

        // Verify fluid-loggable & climbable tree attachments (PR #1380)
        assertTrue(LatexFluidLoggable.class.isAssignableFrom(V3TreeVineBlock.class));
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(V3TreeVineBlock.class));
        assertTrue(LatexFluidLoggable.class.isAssignableFrom(V3MangroveRootBlock.class));
        var isLadder = V3TreeVineBlock.class.getDeclaredMethod(
                "isLadder",
                net.minecraft.world.level.block.state.BlockState.class,
                net.minecraft.world.level.LevelReader.class,
                net.minecraft.core.BlockPos.class,
                net.minecraft.world.entity.LivingEntity.class
        );
        assertEquals(boolean.class, isLadder.getReturnType());

        // Verify all 4 custom MC 26.4 tree placer types are declared
        assertNotNull(ModTreesV3.BUTTRESS_HOLLOW_TRUNK_PLACER);
        assertNotNull(ModTreesV3.CASCADING_CANOPY_FOLIAGE_PLACER);
        assertNotNull(ModTreesV3.STILT_ARCH_ROOT_PLACER);
        assertNotNull(ModTreesV3.CANOPY_VINE_SAP_DECORATOR);

        // 100% dedicated-server safety across src/main/java/com/latexcraft/v3/trees/
        Path pkgDir = modRoot.resolve("src/main/java/com/latexcraft/v3/trees");
        try (Stream<Path> walk = Files.list(pkgDir)) {
            List<Path> javaFiles = walk.filter(f -> f.getFileName().toString().endsWith(".java")).toList();
            assertTrue(javaFiles.size() >= 10, "Expected >= 10 V3 tree source files");
            for (Path jf : javaFiles) {
                String src = readUtf8NoBom(jf);
                assertFalse(src.contains("net.minecraft.client.") || src.contains("com.mojang.blaze3d."),
                        jf.getFileName() + " must remain 100% dedicated-server safe");
            }
        }
    }

    @Test
    void geometryAndAntiFloatingMathInvariantsHold() {
        // Strict <= 7 Chebyshev chunk-border fence
        assertTrue(TreeV3GeometryMath.isWithinSafeReach(100, -50, 107, -43));
        assertFalse(TreeV3GeometryMath.isWithinSafeReach(100, -50, 108, -50));

        // Walkable 3x3 hollow ancient trunk perimeter & arched doorway checks
        assertFalse(TreeV3GeometryMath.isHollowRingPerimeter(0, 0), "Center of hollow trunk must be walkable air");
        int ringCount = 0;
        for (int dx = -1; dx <= 1; dx++) {
            for (int dz = -1; dz <= 1; dz++) {
                if (TreeV3GeometryMath.isHollowRingPerimeter(dx, dz)) {
                    ringCount++;
                }
            }
        }
        assertEquals(8, ringCount);
        assertTrue(TreeV3GeometryMath.isHollowTrunkDoorway(0, -1, 0, 1 | 2));
        assertTrue(TreeV3GeometryMath.isHollowTrunkDoorway(0, -1, 2, 1 | 2));
        assertFalse(TreeV3GeometryMath.isHollowTrunkDoorway(0, -1, 3, 1 | 2));
        assertFalse(TreeV3GeometryMath.isHollowTrunkDoorway(1, 1, 1, 15), "Corners must stay structural pillars");

        // Buttress taper & conifer spire apex
        assertTrue(TreeV3GeometryMath.computeButtressRidgeHeight(4, 1, 3) >= TreeV3GeometryMath.computeButtressRidgeHeight(4, 3, 3));
        assertEquals(0, TreeV3GeometryMath.computeConiferLayerRadius(0, 8, 3));
        assertEquals(1, TreeV3GeometryMath.computeConiferLayerRadius(1, 8, 3));
        assertTrue(TreeV3GeometryMath.computeConiferLayerRadius(7, 8, 3) >= 2);

        // Anti-floating ground depth solver returns -1 over void
        assertEquals(0, TreeV3GeometryMath.solveGroundExtensionDepth(new boolean[]{true, true}, 6));
        assertEquals(2, TreeV3GeometryMath.solveGroundExtensionDepth(new boolean[]{false, false, true}, 6));
        assertEquals(-1, TreeV3GeometryMath.solveGroundExtensionDepth(new boolean[]{false, false, false, false}, 6));

        // Hanging vine clearance above floor/liquid
        assertEquals(3, TreeV3GeometryMath.computeSafeHangingVineLength(4, true, 5));
        assertEquals(5, TreeV3GeometryMath.computeSafeHangingVineLength(8, false, 5));
        assertEquals(0, TreeV3GeometryMath.computeSafeHangingVineLength(0, true, 4));
    }

    @Test
    void allFortyWorldgenTreeFeaturesUseNativeMc264SchemaAndStrictAntiFloatingGroundChecks() throws IOException {
        List<String> featureIds = ModTreesV3.allWorldgenFeatureIds();
        assertEquals(40, featureIds.size());

        int hollowGiantCount = 0;
        int stiltRootCount = 0;
        int customVineDecCount = 0;

        for (String fid : featureIds) {
            Path fPath = dataRoot.resolve("worldgen/feature/" + fid + ".json");
            Path pfPath = dataRoot.resolve("worldgen/placed_feature/" + fid + ".json");
            assertTrue(Files.isRegularFile(fPath), "Missing worldgen feature: " + fPath);
            assertTrue(Files.isRegularFile(pfPath), "Missing placed_feature: " + pfPath);

            String fRaw = readUtf8NoBom(fPath);
            assertFalse(fRaw.contains("\"config\""), fid + " must use native MC 26.4 inline schema (0 legacy 'config' wrapper)");
            JsonObject fObj = JsonParser.parseString(fRaw).getAsJsonObject();
            assertEquals("minecraft:tree", fObj.get("type").getAsString(), fid + " must be minecraft:tree");
            assertTrue(fObj.has("trunk_provider") && fObj.has("foliage_provider"), fid + " missing providers");
            assertTrue(fObj.has("trunk_placer") && fObj.has("foliage_placer"), fid + " missing placers");
            assertTrue(fObj.has("below_trunk_provider"), fid + " missing below_trunk_provider");

            JsonObject tp = fObj.getAsJsonObject("trunk_placer");
            if (tp.has("style") && "hollow_giant".equals(tp.get("style").getAsString())) {
                hollowGiantCount++;
            }
            if (fObj.has("root_placer")) {
                stiltRootCount++;
            }
            for (JsonElement d : fObj.getAsJsonArray("decorators")) {
                if ("latexcraft:v3_canopy_vine_sap_decorator".equals(d.getAsJsonObject().get("type").getAsString())) {
                    customVineDecCount++;
                }
            }

            // Strict PR #1319 anti-floating placement validation
            String pfRaw = readUtf8NoBom(pfPath);
            JsonObject pfObj = JsonParser.parseString(pfRaw).getAsJsonObject();
            assertEquals("latexcraft:" + fid, pfObj.get("feature").getAsString());
            JsonArray placement = pfObj.getAsJsonArray("placement");
            assertTrue(placement.size() >= 6, fid + " placed_feature expected >= 6 modifiers");

            boolean hasWaterFilter = false;
            boolean hasValidHeightmap = false;
            boolean hasGroundBelowCheck = false;
            for (JsonElement mEl : placement) {
                JsonObject m = mEl.getAsJsonObject();
                String t = m.get("type").getAsString();
                if ("minecraft:surface_water_depth_filter".equals(t)) {
                    int maxDepth = m.get("max_water_depth").getAsInt();
                    assertTrue(maxDepth >= 0 && maxDepth <= 2, fid + " unsafe water depth: " + maxDepth);
                    hasWaterFilter = true;
                } else if ("minecraft:heightmap".equals(t)) {
                    String hm = m.get("heightmap").getAsString();
                    assertTrue("MOTION_BLOCKING_NO_LEAVES".equals(hm) || "OCEAN_FLOOR".equals(hm),
                            fid + " must use MOTION_BLOCKING_NO_LEAVES or OCEAN_FLOOR, got " + hm);
                    hasValidHeightmap = true;
                } else if ("minecraft:block_predicate_filter".equals(t)) {
                    String predStr = m.toString();
                    if (predStr.contains("[0,-1,0]") && predStr.contains("latexcraft:dim_rubber_grass")) {
                        hasGroundBelowCheck = true;
                    }
                }
            }
            assertTrue(hasWaterFilter, fid + " missing surface_water_depth_filter");
            assertTrue(hasValidHeightmap, fid + " missing strict solid-ground heightmap");
            assertTrue(hasGroundBelowCheck, fid + " missing [0,-1,0] solid-soil predicate (anti-floating check)");
        }

        assertTrue(hollowGiantCount >= 3, "Expected >= 3 walkable hollow_giant variants");
        assertTrue(stiltRootCount >= 5, "Expected >= 5 stilt-root variants");
        assertTrue(customVineDecCount >= 20, "Expected >= 20 vine/sap decorated variants");
    }

    @Test
    void all133BlockAssetsModelsItemsSingularLootTablesAnd100RecipesExist() throws IOException {
        for (String id : ModTreesV3.allRegisteredBlockIds()) {
            assertTrue(Files.isRegularFile(assetsRoot.resolve("blockstates/" + id + ".json")), "Missing blockstate: " + id);
            assertTrue(Files.isRegularFile(assetsRoot.resolve("models/item/" + id + ".json")), "Missing item model: " + id);
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + id + ".json")), "Missing MC 26.4 item def: " + id);

            Path lootPath = dataRoot.resolve("loot_table/blocks/" + id + ".json");
            assertTrue(Files.isRegularFile(lootPath), "Missing loot table: " + id);
            String lootRaw = readUtf8NoBom(lootPath);
            assertFalse(lootRaw.contains("\"conditions\"") || lootRaw.contains("\"functions\""),
                    id + " loot table must use singular MC 26.4 condition/modifier");
            JsonObject loot = JsonParser.parseString(lootRaw).getAsJsonObject();
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, loot.get("random_sequence").getAsString());
        }

        // Verify all 100 recipes (10 per species)
        for (TreeSpeciesV3 sp : TreeSpeciesV3.values()) {
            String s = sp.slug();
            for (String recipeId : List.of(
                    "v3_tree_" + s + "_planks",
                    "v3_tree_" + s + "_wood",
                    "v3_tree_stripped_" + s + "_wood",
                    "v3_tree_" + s + "_stairs",
                    "v3_tree_" + s + "_slab",
                    "v3_tree_" + s + "_fence",
                    "v3_tree_" + s + "_fence_gate",
                    "v3_tree_" + s + "_door",
                    "v3_tree_" + s + "_trapdoor",
                    "v3_tree_" + s + "_charcoal"
            )) {
                Path rp = dataRoot.resolve("recipe/" + recipeId + ".json");
                assertTrue(Files.isRegularFile(rp), "Missing recipe: " + recipeId);
                JsonObject rObj = JsonParser.parseString(readUtf8NoBom(rp)).getAsJsonObject();
                assertTrue(rObj.has("type") && rObj.has("result"), "Invalid recipe JSON: " + recipeId);
            }
        }
    }

    @Test
    void all103TreeTextureTripletsPassStrictSeamlessTilingAndStudioLabPbr13Invariants() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");
        Path itemTexDir = assetsRoot.resolve("textures/item");

        List<String> allStems = new ArrayList<>();
        Set<String> fullOpaqueStems = new HashSet<>();
        List<String> violations = new ArrayList<>();

        for (TreeSpeciesV3 sp : TreeSpeciesV3.values()) {
            String s = sp.slug();
            List<String> opaque = List.of(
                    s + "_log",
                    s + "_log_top",
                    "stripped_" + s + "_log",
                    "stripped_" + s + "_log_top",
                    s + "_planks"
            );
            fullOpaqueStems.addAll(opaque);
            allStems.addAll(opaque);
            allStems.add(s + "_leaves");
            allStems.add(s + "_sapling");
            allStems.add(s + "_door_top");
            allStems.add(s + "_door_bottom");
            allStems.add(s + "_trapdoor");

            Path doorIconPath = itemTexDir.resolve(s + "_door.png");
            assertTrue(Files.isRegularFile(doorIconPath), "Missing door item icon: " + s);
            BufferedImage doorIcon = ImageIO.read(doorIconPath.toFile());
            for (int y = 0; y < doorIcon.getHeight(); y++) {
                for (int x = 0; x < doorIcon.getWidth(); x++) {
                    int argb = doorIcon.getRGB(x, y);
                    if (((argb >>> 24) & 0xFF) == 0 && (argb & 0x00FFFFFF) != 0) {
                        violations.add(s + "_door item icon transparent RGB leak at " + x + "," + y);
                    }
                }
            }
        }
        allStems.addAll(ModTreesV3.EXTRA_ORGANIC_BLOCK_IDS);
        assertEquals(103, allStems.size());

        for (String stem : allStems) {
            Path diffPath = texDir.resolve(stem + ".png");
            Path normPath = texDir.resolve(stem + "_n.png");
            Path specPath = texDir.resolve(stem + "_s.png");
            assertTrue(Files.isRegularFile(diffPath), "Missing diffuse: " + stem);
            assertTrue(Files.isRegularFile(normPath), "Missing _n: " + stem);
            assertTrue(Files.isRegularFile(specPath), "Missing _s: " + stem);

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage norm = ImageIO.read(normPath.toFile());
            BufferedImage spec = ImageIO.read(specPath.toFile());
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, norm.getHeight());
            assertEquals(64, spec.getWidth());
            assertEquals(64, spec.getHeight());

            // Check LabPBR _n & _s studio physics + zero transparent RGB leaks + non-flat maps
            double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
            double sSumR = 0, sSumG = 0, sSumR2 = 0, sSumG2 = 0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int d = diff.getRGB(x, y);
                    int dA = (d >>> 24) & 0xFF;
                    int dR = (d >>> 16) & 0xFF;
                    int dG = (d >>> 8) & 0xFF;
                    int dB = d & 0xFF;
                    if (dA == 0 && (dR != 0 || dG != 0 || dB != 0)) {
                        violations.add(stem + " diffuse transparent RGB leak at " + x + "," + y);
                    }

                    int s = spec.getRGB(x, y);
                    int sA = (s >>> 24) & 0xFF;
                    int sR = (s >>> 16) & 0xFF;
                    int sG = (s >>> 8) & 0xFF;
                    sSumR += sR;
                    sSumG += sG;
                    sSumR2 += (double) sR * sR;
                    sSumG2 += (double) sG * sG;
                    if (sA < 1 || sG == 255) {
                        violations.add(stem + "_s invalid sA/sG at " + x + "," + y);
                    }
                    if (dA < 255 && sA < 255) {
                        violations.add(stem + "_s transparent emissive leak at " + x + "," + y);
                    }
                    if (dA == 255 && sA < 255 && Math.max(dR, Math.max(dG, dB)) > 232) {
                        violations.add(stem + " Bliss emissive RGB > 232");
                    }
                    if (sG >= 230 && sR > 210) {
                        violations.add(stem + "_s harsh metal R=" + sR);
                    }
                    if (sG < 230 && sR > 245) {
                        violations.add(stem + "_s harsh dielectric R=" + sR);
                    }

                    int n = norm.getRGB(x, y);
                    int nA = (n >>> 24) & 0xFF;
                    int nR = (n >>> 16) & 0xFF;
                    int nG = (n >>> 8) & 0xFF;
                    int nB = n & 0xFF;
                    if (nR < 90 || nR > 166 || nG < 90 || nG > 166 || nB < 128 || nA < 1) {
                        violations.add(stem + "_n Studio bounds violation at " + x + "," + y);
                    }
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
            if (stdR > 16.0 || stdG > 16.0 || (stdR < 0.8 && stdG < 0.8) || Math.abs(meanR - 127.5) > 4.0 || Math.abs(meanG - 127.5) > 4.0) {
                violations.add(String.format(Locale.ROOT, "%s_n stats std=(%.2f,%.2f) mean=(%.1f,%.1f)", stem, stdR, stdG, meanR, meanG));
            }
            double sMeanR = sSumR / 4096.0;
            double sMeanG = sSumG / 4096.0;
            double sStdR = Math.sqrt(Math.max(0.0, (sSumR2 / 4096.0) - sMeanR * sMeanR));
            double sStdG = Math.sqrt(Math.max(0.0, (sSumG2 / 4096.0) - sMeanG * sMeanG));
            if (sStdR < 0.5 && sStdG < 0.5) {
                violations.add(String.format(Locale.ROOT, "%s_s flat specular map std=(%.2f,%.2f)", stem, sStdR, sStdG));
            }

            // Seamless wrap check on all 50 opaque tiling bark/end/plank textures
            if (fullOpaqueStems.contains(stem)) {
                double seamX = 0, adjX0 = 0, adjX1 = 0, seamY = 0, adjY0 = 0, adjY1 = 0;
                double specX = 0, specY = 0;
                for (int i = 0; i < 64; i++) {
                    seamX += rgbDiff(diff.getRGB(0, i), diff.getRGB(63, i));
                    adjX0 += rgbDiff(diff.getRGB(0, i), diff.getRGB(1, i));
                    adjX1 += rgbDiff(diff.getRGB(62, i), diff.getRGB(63, i));
                    seamY += rgbDiff(diff.getRGB(i, 0), diff.getRGB(i, 63));
                    adjY0 += rgbDiff(diff.getRGB(i, 0), diff.getRGB(i, 1));
                    adjY1 += rgbDiff(diff.getRGB(i, 62), diff.getRGB(i, 63));
                    specX += rgbaDiff(spec.getRGB(0, i), spec.getRGB(63, i));
                    specY += rgbaDiff(spec.getRGB(i, 0), spec.getRGB(i, 63));
                }
                double dx = seamX / 64.0;
                double dy = seamY / 64.0;
                double jumpX = dx / (0.5 * ((adjX0 + adjX1) / 64.0) + 0.5);
                double jumpY = dy / (0.5 * ((adjY0 + adjY1) / 64.0) + 0.5);
                if (dx >= 8.0 || dy >= 8.0 || jumpX > 1.35 || jumpY > 1.35) {
                    violations.add(String.format(Locale.ROOT,
                            "%s diffuse seam dx=%.2f dy=%.2f jumpX=%.2f jumpY=%.2f", stem, dx, dy, jumpX, jumpY));
                }
                if (specX / 64.0 >= 8.0 || specY / 64.0 >= 8.0) {
                    violations.add(String.format(Locale.ROOT,
                            "%s_s specular seam dx=%.2f dy=%.2f", stem, specX / 64.0, specY / 64.0));
                }
            }
        }

        assertTrue(violations.isEmpty(),
                "V3 Tree texture/LabPBR violations (" + violations.size() + "):\n  "
                        + String.join("\n  ", violations.subList(0, Math.min(20, violations.size()))));
    }

    @Test
    void v3FragmentSchemaLangParityAndPr1319HeightmapTagsAreValid() throws IOException {
        assertTrue(Files.isRegularFile(fragmentPath), "Missing fragment: " + fragmentPath);
        JsonObject frag = JsonParser.parseString(readUtf8NoBom(fragmentPath)).getAsJsonObject();

        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc1-trees-30var", frag.get("worker").getAsString());

        JsonArray boots = frag.getAsJsonArray("bootstrap_modules");
        assertEquals(1, boots.size());
        assertEquals("com.latexcraft.v3.trees.ModTreesV3", boots.get(0).getAsJsonObject().get("class").getAsString());

        JsonArray tabItems = frag.getAsJsonObject("creative_tab_items").getAsJsonArray("trees");
        assertEquals(133, tabItems.size());

        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(133, en.size());
        assertEquals(en.keySet(), it.keySet(), "lang_en and lang_it must have identical keys");
        for (String k : en.keySet()) {
            assertFalse(en.get(k).getAsString().isBlank());
            assertFalse(it.get(k).getAsString().isBlank());
            assertFalse(en.get(k).getAsString().equals(it.get(k).getAsString()),
                    "Expected distinct Italian localization for " + k);
        }

        // PR #1319 blocks_motion_no_leaves check: every solid wood block + mangrove roots included; 0 leaves/saplings/vines
        JsonObject tags = frag.getAsJsonObject("tags");
        Set<String> motionBlocking = new HashSet<>();
        for (JsonElement e : tags.getAsJsonArray("minecraft:block/blocks_motion_no_leaves")) {
            motionBlocking.add(e.getAsString());
        }
        for (TreeSpeciesV3 sp : TreeSpeciesV3.values()) {
            for (String solidId : sp.motionBlockingBlockIds()) {
                assertTrue(motionBlocking.contains("latexcraft:" + solidId),
                        "Solid wood block missing from blocks_motion_no_leaves: " + solidId);
            }
            assertFalse(motionBlocking.contains("latexcraft:" + sp.leavesId()), "Leaves must NOT be in blocks_motion_no_leaves");
            assertFalse(motionBlocking.contains("latexcraft:" + sp.saplingId()), "Saplings must NOT be in blocks_motion_no_leaves");
        }
        assertTrue(motionBlocking.contains("latexcraft:tendril_mangrove_roots"));
        assertFalse(motionBlocking.contains("latexcraft:banyan_rubber_aerial_root"));
        assertFalse(motionBlocking.contains("latexcraft:weeping_white_latex_vine"));

        // Exact 1:1 block/item vanilla wood tag parity (Audit68TagsLootAndObtainabilityTest)
        for (String tagName : List.of(
                "logs", "logs_that_burn", "planks", "stairs", "wooden_stairs",
                "slabs", "wooden_slabs", "fences", "wooden_fences", "fence_gates",
                "doors", "wooden_doors", "trapdoors", "wooden_trapdoors", "leaves", "saplings"
        )) {
            assertTrue(tags.has("minecraft:block/" + tagName), "Missing block tag: " + tagName);
            assertTrue(tags.has("minecraft:item/" + tagName), "Missing item tag: " + tagName);
            assertEquals(tags.getAsJsonArray("minecraft:block/" + tagName),
                    tags.getAsJsonArray("minecraft:item/" + tagName),
                    "Block/Item tag mismatch for " + tagName);
        }
    }

    private static double rgbDiff(int a, int b) {
        return (Math.abs(((a >>> 16) & 0xFF) - ((b >>> 16) & 0xFF))
                + Math.abs(((a >>> 8) & 0xFF) - ((b >>> 8) & 0xFF))
                + Math.abs((a & 0xFF) - (b & 0xFF))) / 3.0;
    }

    private static double rgbaDiff(int a, int b) {
        return (Math.abs(((a >>> 24) & 0xFF) - ((b >>> 24) & 0xFF))
                + Math.abs(((a >>> 16) & 0xFF) - ((b >>> 16) & 0xFF))
                + Math.abs(((a >>> 8) & 0xFF) - ((b >>> 8) & 0xFF))
                + Math.abs((a & 0xFF) - (b & 0xFF))) / 4.0;
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                path + " must not contain UTF-8 BOM");
        return new String(raw, StandardCharsets.UTF_8);
    }
}
