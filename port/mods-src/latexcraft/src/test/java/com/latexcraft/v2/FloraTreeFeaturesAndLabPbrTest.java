package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.flora.CrimsonResinTreeFeature;
import com.latexcraft.v2.flora.GiantLatexSequoiaFeature;
import com.latexcraft.v2.flora.LatexFloraTreeMath;
import com.latexcraft.v2.flora.WeepingGooWillowFeature;
import com.mojang.serialization.DataResult;
import com.mojang.serialization.JsonOps;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import javax.imageio.ImageIO;
import net.minecraft.core.BlockPos;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Wave 2/5 verification suite for Latex Dimension hero tree features, all 21 worldgen features,
 * zero-seam flora/tree textures, and full LabPBR 1.3 {@code _s.png}/{@code _n.png} material maps.
 */
class FloraTreeFeaturesAndLabPbrTest {

    private static final List<String> ALL_34_FLORA_TEXTURES = List.of(
            "chrome_latex_leaves", "chrome_latex_log", "chrome_latex_log_top",
            "crimson_resin_leaves", "crimson_resin_log", "crimson_resin_log_top",
            "giant_latex_mushroom_cap_bottom", "giant_latex_mushroom_cap_side", "giant_latex_mushroom_cap_top",
            "giant_latex_mushroom_stem", "giant_latex_mushroom_stem_top",
            "glossy_tall_grass", "glowing_resin_berry", "glowing_resin_bush",
            "hanging_goo_tendril", "hanging_goo_tendril_tip", "metallic_fern",
            "resin_lotus_pad", "resin_lotus_petal", "rose_crystal_spire",
            "rubber_boulder", "rubber_bush",
            "latex_tree_log", "latex_tree_log_top", "latex_tree_leaves",
            "latex_tree_sapling_bb", "latex_tree_fruit_age0_bb", "latex_tree_fruit_age1_bb", "latex_tree_fruit_age2_bb",
            "black_latex_mushroom_bb", "goo_reed_bb", "latex_bulb_plant_bb",
            "obsidian_latex_crystal_bb", "rubber_fern_bb"
    );

    private static final List<String> SEAMLESS_25_TEXTURES = List.of(
            "chrome_latex_leaves", "chrome_latex_log", "chrome_latex_log_top",
            "crimson_resin_leaves", "crimson_resin_log", "crimson_resin_log_top",
            "giant_latex_mushroom_cap_bottom", "giant_latex_mushroom_cap_side", "giant_latex_mushroom_cap_top",
            "giant_latex_mushroom_stem", "giant_latex_mushroom_stem_top",
            "glowing_resin_berry", "rose_crystal_spire", "rubber_boulder",
            "latex_tree_log", "latex_tree_log_top", "latex_tree_leaves",
            "latex_tree_sapling_bb", "latex_tree_fruit_age0_bb", "latex_tree_fruit_age1_bb", "latex_tree_fruit_age2_bb",
            "black_latex_mushroom_bb", "goo_reed_bb", "latex_bulb_plant_bb",
            "obsidian_latex_crystal_bb", "rubber_fern_bb"
    );

    private static final List<String> CANONICAL_21_PLACED_FEATURES = List.of(
            "giant_latex_sequoia", "weeping_goo_willow", "crimson_resin_tree", "latex_tree_wild",
            "rubber_bush_patch", "glowing_resin_bush_patch", "giant_latex_mushroom_patch",
            "hanging_goo_tendril_patch", "metallic_fern_patch", "glossy_tall_grass_patch",
            "resin_lotus_patch", "rubber_boulder_patch", "rose_crystal_spire_patch",
            "goo_reed_patch", "latex_bulb_patch", "rubber_fern_patch", "black_latex_mushroom_patch",
            "obsidian_crystal_cluster", "containment_spire_cluster", "liquid_goo_pool", "white_latex_spring"
    );

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateResources() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        projectRoot = candidate;
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void heroTreeFeatureCodecsRoundtripRealWorldgenJsons() throws IOException {
        JsonObject seqJson = parseObject(dataRoot.resolve("worldgen/feature/giant_latex_sequoia.json"));
        assertEquals("latexcraft:giant_latex_sequoia", seqJson.get("type").getAsString());
        DataResult<GiantLatexSequoiaFeature> seqRes = GiantLatexSequoiaFeature.CODEC.codec().parse(JsonOps.INSTANCE, seqJson);
        assertTrue(seqRes.result().isPresent(), "GiantLatexSequoiaFeature codec failed: " + seqRes.error());
        GiantLatexSequoiaFeature seq = seqRes.result().orElseThrow();
        assertTrue(seq.minHeight() >= 18 && seq.maxHeight() >= seq.minHeight() && seq.canopyTiers() >= 3);
        assertTrue(GiantLatexSequoiaFeature.CODEC.codec().encodeStart(JsonOps.INSTANCE, seq).result().isPresent());

        JsonObject wilJson = parseObject(dataRoot.resolve("worldgen/feature/weeping_goo_willow.json"));
        assertEquals("latexcraft:weeping_goo_willow", wilJson.get("type").getAsString());
        DataResult<WeepingGooWillowFeature> wilRes = WeepingGooWillowFeature.CODEC.codec().parse(JsonOps.INSTANCE, wilJson);
        assertTrue(wilRes.result().isPresent(), "WeepingGooWillowFeature codec failed: " + wilRes.error());
        WeepingGooWillowFeature wil = wilRes.result().orElseThrow();
        assertTrue(wil.boughCount() >= 5 && wil.maxTendrilLength() >= 4);
        assertTrue(WeepingGooWillowFeature.CODEC.codec().encodeStart(JsonOps.INSTANCE, wil).result().isPresent());

        JsonObject crmJson = parseObject(dataRoot.resolve("worldgen/feature/crimson_resin_tree.json"));
        assertEquals("latexcraft:crimson_resin_tree", crmJson.get("type").getAsString());
        DataResult<CrimsonResinTreeFeature> crmRes = CrimsonResinTreeFeature.CODEC.codec().parse(JsonOps.INSTANCE, crmJson);
        assertTrue(crmRes.result().isPresent(), "CrimsonResinTreeFeature codec failed: " + crmRes.error());
        CrimsonResinTreeFeature crm = crmRes.result().orElseThrow();
        assertTrue(crm.forkCount() >= 2 && crm.maxHeight() >= crm.minHeight());
        assertTrue(CrimsonResinTreeFeature.CODEC.codec().encodeStart(JsonOps.INSTANCE, crm).result().isPresent());
    }

    @Test
    void all21WorldgenFeaturesAndPlacedFeaturesParseCleanlyInMc264InlineFormat() throws IOException {
        for (String id : CANONICAL_21_PLACED_FEATURES) {
            Path placedPath = dataRoot.resolve("worldgen/placed_feature/" + id + ".json");
            assertTrue(Files.isRegularFile(placedPath), "Missing placed_feature: " + id);
            JsonObject placed = parseObject(placedPath);
            String featRef = placed.get("feature").getAsString();
            assertTrue(featRef.startsWith("latexcraft:"), "Expected latexcraft feature ref in " + id);
            assertTrue(placed.has("placement") && placed.getAsJsonArray("placement").size() >= 3);

            String featStem = featRef.substring("latexcraft:".length());
            Path featPath = dataRoot.resolve("worldgen/feature/" + featStem + ".json");
            assertTrue(Files.isRegularFile(featPath), "Missing configured feature: " + featStem);
            JsonObject feat = parseObject(featPath);
            assertTrue(feat.has("type"), "Feature missing 'type': " + featStem);
            assertFalse(feat.has("config"), "MC 26.4 inline feature must NOT wrap fields in legacy 'config': " + featStem);
        }
    }

    @Test
    void heroTreeGeometryMathStaysWithinSafeChunkMarginAndMonotonic() {
        int prevRadius = Integer.MAX_VALUE;
        int prevY = -1;
        for (int tier = 0; tier < 4; tier++) {
            int r = LatexFloraTreeMath.computeSequoiaTierRadius(tier, 4);
            int y = LatexFloraTreeMath.computeSequoiaTierY(tier, 4, 24);
            assertTrue(r <= prevRadius && r >= 2 && r <= 5, "Expected tapering sequoia radius");
            assertTrue(y > prevY && y < 24, "Expected strictly ascending sequoia canopy tiers");
            prevRadius = r;
            prevY = y;
        }

        int prevButtress = Integer.MAX_VALUE;
        for (int step = 1; step <= 4; step++) {
            int h = LatexFloraTreeMath.computeButtressHeight(5, step, 4);
            assertTrue(h <= prevButtress && h >= 0, "Buttress root must taper downward outward");
            prevButtress = h;
        }

        for (int i = 0; i < 16; i++) {
            LatexFloraTreeMath.Offset3i tip = LatexFloraTreeMath.computeBranchTip(
                    i * LatexFloraTreeMath.GOLDEN_ANGLE_RAD, 12, 2);
            assertTrue(Math.abs(tip.dx()) <= LatexFloraTreeMath.MAX_SAFE_TREE_REACH);
            assertTrue(Math.abs(tip.dz()) <= LatexFloraTreeMath.MAX_SAFE_TREE_REACH);
        }

        assertEquals(1, LatexFloraTreeMath.clampTendrilLength(-5, 6));
        assertEquals(6, LatexFloraTreeMath.clampTendrilLength(99, 6));
    }

    @Test
    void everyHeroTreeFeatureRespectsStrictSevenBlockChunkBorderReach() {
        assertEquals(7, LatexFloraTreeMath.MAX_SAFE_TREE_REACH);

        // Giant Chrome-Latex Sequoia across every valid tier count (2..6): strictly <= 7 blocks from origin
        for (int tiers = 2; tiers <= 6; tiers++) {
            int maxReach = LatexFloraTreeMath.computeMaxSequoiaHorizontalReach(tiers);
            assertTrue(maxReach <= LatexFloraTreeMath.MAX_SAFE_TREE_REACH,
                    "GiantLatexSequoia reach (" + maxReach + ") exceeded 7-block safe chunk-border limit for tiers=" + tiers);
        }

        // Weeping Goo Willow & Crimson Resin Tree worst-case horizontal bounds: strictly <= 7 blocks
        assertTrue(LatexFloraTreeMath.computeMaxWillowHorizontalReach() <= LatexFloraTreeMath.MAX_SAFE_TREE_REACH,
                "WeepingGooWillow reach exceeded 7-block safe chunk-border limit");
        assertTrue(LatexFloraTreeMath.computeMaxCrimsonHorizontalReach() <= LatexFloraTreeMath.MAX_SAFE_TREE_REACH,
                "CrimsonResinTree reach exceeded 7-block safe chunk-border limit");

        // Exhaustive 360-degree branch + leaf-pad sweep verifying fence guard on all 3 archetypes
        BlockPos origin = new BlockPos(15, 72, 15); // chunk corner stress case
        for (int deg = 0; deg < 360; deg += 5) {
            double rad = Math.toRadians(deg);
            // Sequoia: anchor in {0,1}, bough <= 4, pad = 2 -> every corner strictly <= 7!
            LatexFloraTreeMath.Offset3i seqTip = LatexFloraTreeMath.computeBranchTip(rad, 4, 1);
            int anchorX = seqTip.dx() >= 0 ? 1 : 0;
            int anchorZ = seqTip.dz() >= 0 ? 1 : 0;
            for (int px = -2; px <= 2; px++) {
                for (int pz = -2; pz <= 2; pz++) {
                    BlockPos p = origin.offset(anchorX + seqTip.dx() + px, 10, anchorZ + seqTip.dz() + pz);
                    assertTrue(LatexFloraTreeMath.isWithinSafeReach(origin, p),
                            "Sequoia canopy exceeded 7-block fence at deg=" + deg + " pos=" + p);
                }
            }
            // Willow: lean <= 1, bough <= 4, pad = 2 -> every corner strictly <= 7!
            LatexFloraTreeMath.Offset3i wilTip = LatexFloraTreeMath.computeBranchTip(rad, 4, 0);
            for (int px = -2; px <= 2; px++) {
                for (int pz = -2; pz <= 2; pz++) {
                    BlockPos p = origin.offset(1 + wilTip.dx() + px, 8, wilTip.dz() + pz);
                    assertTrue(LatexFloraTreeMath.isWithinSafeReach(origin, p),
                            "Willow canopy exceeded 7-block fence at deg=" + deg + " pos=" + p);
                }
            }
            // Crimson: fork <= 3, umbrella = 3 -> every corner strictly <= 6 <= 7!
            LatexFloraTreeMath.Offset3i crmTip = LatexFloraTreeMath.computeBranchTip(rad, 3, 4);
            for (int px = -3; px <= 3; px++) {
                for (int pz = -3; pz <= 3; pz++) {
                    BlockPos p = origin.offset(crmTip.dx() + px, 9, crmTip.dz() + pz);
                    assertTrue(LatexFloraTreeMath.isWithinSafeReach(origin, p),
                            "Crimson canopy exceeded 7-block fence at deg=" + deg + " pos=" + p);
                }
            }
        }

        // Fence must explicitly reject any target at distance >= 8
        assertFalse(LatexFloraTreeMath.isWithinSafeReach(origin, origin.offset(8, 0, 0)));
        assertFalse(LatexFloraTreeMath.isWithinSafeReach(origin, origin.offset(0, 0, -8)));
        assertTrue(LatexFloraTreeMath.isWithinSafeReach(origin, origin.offset(7, 0, -7)));
    }

    @Test
    void buttressRootGroundingNeverFloatsOnSlopesCliffsOrAbysses() {
        // Flat terrain: immediate solid ground at depth 0
        assertEquals(0, LatexFloraTreeMath.computeRootColumnExtension(new boolean[]{true, true, true}, 12));

        // Steep slopes (1..11 blocks down): root extends exact distance and ALWAYS terminates on solid ground
        for (int slopeDrop = 1; slopeDrop < LatexFloraTreeMath.MAX_ROOT_GROUND_DEPTH; slopeDrop++) {
            boolean[] col = new boolean[LatexFloraTreeMath.MAX_ROOT_GROUND_DEPTH];
            col[slopeDrop] = true;
            int ext = LatexFloraTreeMath.computeRootColumnExtension(col, LatexFloraTreeMath.MAX_ROOT_GROUND_DEPTH);
            assertEquals(slopeDrop, ext, "Expected exact root extension for slopeDrop=" + slopeDrop);
            assertTrue(col[ext], "Buttress root must terminate strictly on solid anchor at depth " + ext);
        }

        // Abyss / cliff overhang / deep fluid drop-off (no solid ground within maxDepth): MUST reject (-1)!
        boolean[] abyss = new boolean[16];
        assertEquals(-1, LatexFloraTreeMath.computeRootColumnExtension(abyss, LatexFloraTreeMath.MAX_ROOT_GROUND_DEPTH));
        assertEquals(-1, LatexFloraTreeMath.computeRootColumnExtension(null, 8));
        assertEquals(-1, LatexFloraTreeMath.computeRootColumnExtension(new boolean[]{false, false, false, true}, 3));
    }

    @Test
    void hangingTendrilsNeverOverwriteFluidsOrSolidFloors() {
        // Open sky / tall canopy: full desired length allowed
        boolean[] openAir = {true, true, true, true, true, true, true};
        assertEquals(5, LatexFloraTreeMath.computeSafeTendrilDropLength(openAir, 5));

        // Liquid pool or solid floor at depth 3 (indices 0,1,2 air; index 3 fluid/solid): stops at 2 (1-block gap!)
        boolean[] abovePool = {true, true, true, false, false};
        int drop = LatexFloraTreeMath.computeSafeTendrilDropLength(abovePool, 6);
        assertEquals(2, drop, "Tendril must leave 1-block breathing gap above floor/liquid pool");
        for (int i = 0; i < drop; i++) {
            assertTrue(abovePool[i], "Tendril block at depth " + i + " must strictly occupy dry air");
        }

        // Immediately blocked by liquid/solid directly beneath leaf: places 0 blocks!
        assertEquals(0, LatexFloraTreeMath.computeSafeTendrilDropLength(new boolean[]{false, false}, 4));

        // Single-block air gap above obstacle: allowed to place single glowing tip (never touches obstacle at [1])
        assertEquals(1, LatexFloraTreeMath.computeSafeTendrilDropLength(new boolean[]{true, false}, 4));

        // Zero-allocation scalar solver parity across all edge cases
        assertEquals(5, LatexFloraTreeMath.computeSafeTendrilDropLengthScalar(6, false, 5));
        assertEquals(2, LatexFloraTreeMath.computeSafeTendrilDropLengthScalar(3, true, 6));
        assertEquals(0, LatexFloraTreeMath.computeSafeTendrilDropLengthScalar(0, true, 4));
        assertEquals(1, LatexFloraTreeMath.computeSafeTendrilDropLengthScalar(1, true, 4));
    }

    @Test
    void zeroGcMutableBlockPosRefactorInAllHeroTreeGenerators() throws IOException {
        Path floraJavaDir = projectRoot.resolve("src/main/java/com/latexcraft/v2/flora");
        List<String> heroTrees = List.of(
                "GiantLatexSequoiaFeature.java",
                "WeepingGooWillowFeature.java",
                "CrimsonResinTreeFeature.java"
        );
        for (String fileName : heroTrees) {
            String src = Files.readString(floraJavaDir.resolve(fileName), StandardCharsets.UTF_8);
            assertTrue(src.contains("BlockPos.MutableBlockPos"),
                    fileName + " must reuse BlockPos.MutableBlockPos for zero-GC worldgen");
            assertFalse(src.contains("new BlockPos("),
                    fileName + " must NOT allocate immutable new BlockPos(...) inside feature placement");
            assertFalse(src.contains(".offset("),
                    fileName + " must NOT allocate via BlockPos.offset(...) inside loops");
            assertFalse(src.contains(".above("),
                    fileName + " must NOT allocate via BlockPos.above(...) inside loops");
            assertFalse(src.contains(".below("),
                    fileName + " must NOT allocate via BlockPos.below(...) inside loops");
            assertFalse(src.contains(".relative("),
                    fileName + " must NOT allocate via BlockPos.relative(...) inside loops");
            assertFalse(src.contains(".mutable()"),
                    fileName + " must reuse top-level MutableBlockPos rather than calling .mutable() per loop");
        }

        String mathSrc = Files.readString(floraJavaDir.resolve("LatexFloraTreeMath.java"), StandardCharsets.UTF_8);
        assertFalse(mathSrc.contains("new BlockPos("),
                "LatexFloraTreeMath must NOT allocate new BlockPos(...)");
        assertTrue(mathSrc.contains("BlockPos.MutableBlockPos cursor"),
                "LatexFloraTreeMath placement helpers must accept caller-owned MutableBlockPos");
    }

    @Test
    void naturalLeafDecayAndZeroPersistentTrueLeaksAcrossTreesAndSapling() throws IOException {
        Path floraJavaDir = projectRoot.resolve("src/main/java/com/latexcraft/v2/flora");
        for (String fileName : List.of(
                "LatexFloraTreeMath.java",
                "GiantLatexSequoiaFeature.java",
                "WeepingGooWillowFeature.java",
                "CrimsonResinTreeFeature.java"
        )) {
            String src = Files.readString(floraJavaDir.resolve(fileName), StandardCharsets.UTF_8);
            assertFalse(src.contains("PERSISTENT, true"),
                    fileName + " must NEVER leak PERSISTENT=true leaves (breaks natural survival leaf decay!)");
        }

        String mathSrc = Files.readString(floraJavaDir.resolve("LatexFloraTreeMath.java"), StandardCharsets.UTF_8);
        assertTrue(mathSrc.contains("LeavesBlock.PERSISTENT, false"),
                "LatexFloraTreeMath.placeLeaf must explicitly set LeavesBlock.PERSISTENT=false");

        // Every leaf inside a radius <= 3 cushion stays strictly inside alive L1 distance [1..6]
        for (int dx = -3; dx <= 3; dx++) {
            for (int dz = -3; dz <= 3; dz++) {
                for (int dy = 0; dy <= 2; dy++) {
                    int dist = LatexFloraTreeMath.computeLeafDistance(dx, dy, dz);
                    assertTrue(dist >= 1 && dist <= LatexFloraTreeMath.MAX_ALIVE_LEAF_DISTANCE,
                            "Leaf distance out of valid alive range [1..6]: " + dist);
                }
            }
        }

        // Verify sapling grower feature (latex_tree.json) matches polished latex_tree_wild.json silhouette + fruit + persistent=false
        JsonObject saplingTree = parseObject(dataRoot.resolve("worldgen/feature/latex_tree.json"));
        JsonObject wildTree = parseObject(dataRoot.resolve("worldgen/feature/latex_tree_wild.json"));
        assertEquals("false", saplingTree.getAsJsonObject("foliage_provider")
                .getAsJsonObject("properties").get("persistent").getAsString());
        assertEquals("false", wildTree.getAsJsonObject("foliage_provider")
                .getAsJsonObject("properties").get("persistent").getAsString());
        assertEquals(wildTree.getAsJsonObject("trunk_placer"), saplingTree.getAsJsonObject("trunk_placer"),
                "Sapling latex_tree trunk silhouette must match latex_tree_wild");
        assertEquals(wildTree.getAsJsonObject("foliage_placer"), saplingTree.getAsJsonObject("foliage_placer"),
                "Sapling latex_tree foliage silhouette must match latex_tree_wild");
        assertTrue(saplingTree.getAsJsonArray("decorators").size() >= 1,
                "Sapling latex_tree should include starter hanging latex_tree_fruit_block decorator");

        // Verify all 3 dimension log types are tagged in #minecraft:logs for authentic vanilla leaf decay
        JsonObject logsTag = parseObject(projectRoot.resolve("src/main/resources/data/minecraft/tags/block/logs.json"));
        String logsRaw = logsTag.toString();
        assertTrue(logsRaw.contains("latexcraft:latex_tree_log"));
        assertTrue(logsRaw.contains("latexcraft:chrome_latex_log"));
        assertTrue(logsRaw.contains("latexcraft:crimson_resin_log"));
    }

    @Test
    void allFloraNonFullBlocksDisableOcclusionAndStayLeanWithZeroStaleMarkers() throws IOException {
        Path floraJavaDir = projectRoot.resolve("src/main/java/com/latexcraft/v2/flora");
        for (String blockFile : List.of(
                "SculptedNaturalPropBlock.java",
                "RubberBushBlock.java",
                "LatexPlantBlock.java",
                "HangingGooTendrilBlock.java",
                "ResinLotusBlock.java"
        )) {
            String src = Files.readString(floraJavaDir.resolve(blockFile), StandardCharsets.UTF_8);
            assertTrue(src.contains("getOcclusionShape") && src.contains("Shapes.empty()"),
                    blockFile + " must return Shapes.empty() from getOcclusionShape");
            assertTrue(src.contains("useShapeForLightOcclusion") && src.contains("return false"),
                    blockFile + " must return false from useShapeForLightOcclusion");
        }

        // Zero stale TODO/FIXME/debug prints or dead resolveLatexBlock helper across all v2/flora/*.java
        try (var stream = Files.list(floraJavaDir)) {
            for (Path javaFile : stream.filter(p -> p.toString().endsWith(".java")).toList()) {
                String src = Files.readString(javaFile, StandardCharsets.UTF_8);
                assertFalse(src.contains("TODO") || src.contains("FIXME") || src.contains("System.out"),
                        "Stale marker found in " + javaFile.getFileName());
            }
        }
        String mathSrc = Files.readString(floraJavaDir.resolve("LatexFloraTreeMath.java"), StandardCharsets.UTF_8);
        assertFalse(mathSrc.contains("resolveLatexBlock"), "Dead helper resolveLatexBlock must remain removed");

        // All 28 flora/tree/prop block models stay strictly <= 36 elements
        Path mbDir = assetsRoot.resolve("models/block");
        for (String stem : List.of(
                "chrome_latex_log", "chrome_latex_log_horizontal", "chrome_latex_leaves",
                "crimson_resin_log", "crimson_resin_log_horizontal", "crimson_resin_leaves",
                "giant_latex_mushroom_stem", "giant_latex_mushroom_stem_horizontal", "giant_latex_mushroom_cap",
                "rubber_bush", "glowing_resin_bush", "hanging_goo_tendril", "hanging_goo_tendril_tip",
                "metallic_fern", "glossy_tall_grass", "resin_lotus", "rose_crystal_spire", "rubber_boulder",
                "latex_tree_sapling", "latex_tree_fruit_block", "latex_tree_fruit_block_age0",
                "latex_tree_fruit_block_age1", "latex_tree_fruit_block_age2",
                "black_latex_mushroom", "goo_reed", "latex_bulb_plant", "obsidian_latex_crystal", "rubber_fern"
        )) {
            JsonObject m = parseObject(mbDir.resolve(stem + ".json"));
            int elems = m.has("elements") ? m.getAsJsonArray("elements").size() : 0;
            assertTrue(elems <= 36, stem + ".json exceeded 36-element ceiling: " + elems);
        }
    }

    @Test
    void allSeamlessFloraTreeAndAtlasTexturesPassZeroSeamThreshold() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");
        for (String name : SEAMLESS_25_TEXTURES) {
            Path p = texDir.resolve(name + ".png");
            assertTrue(Files.isRegularFile(p), "Missing diffuse texture: " + name);
            BufferedImage img = ImageIO.read(p.toFile());
            assertNotNull(img, "Unreadable PNG: " + name);
            int w = img.getWidth();
            int h = img.getHeight();
            assertTrue(isPowerOfTwo(w) && isPowerOfTwo(h), "Non-PoT texture " + name + ": " + w + "x" + h);

            double dxSum = 0.0;
            for (int y = 0; y < h; y++) {
                dxSum += rgbDiff(img.getRGB(0, y), img.getRGB(w - 1, y));
            }
            double dySum = 0.0;
            for (int x = 0; x < w; x++) {
                dySum += rgbDiff(img.getRGB(x, 0), img.getRGB(x, h - 1));
            }
            double dxMean = dxSum / (h * 3.0);
            double dyMean = dySum / (w * 3.0);
            assertTrue(dxMean < 8.0, name + " horizontal seam delta too high: " + dxMean);
            assertTrue(dyMean < 8.0, name + " vertical seam delta too high: " + dyMean);
        }
    }

    @Test
    void all34FloraTexturesHaveValidMatchingLabPbrSpecularAndNormalMaps() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");
        assertEquals(34, ALL_34_FLORA_TEXTURES.size());

        for (String name : ALL_34_FLORA_TEXTURES) {
            BufferedImage diff = ImageIO.read(texDir.resolve(name + ".png").toFile());
            Path sPath = texDir.resolve(name + "_s.png");
            Path nPath = texDir.resolve(name + "_n.png");
            assertTrue(Files.isRegularFile(sPath), "Missing LabPBR _s map: " + sPath.getFileName());
            assertTrue(Files.isRegularFile(nPath), "Missing LabPBR _n map: " + nPath.getFileName());

            BufferedImage spec = ImageIO.read(sPath.toFile());
            BufferedImage norm = ImageIO.read(nPath.toFile());
            assertEquals(diff.getWidth(), spec.getWidth(), "_s width mismatch for " + name);
            assertEquals(diff.getHeight(), spec.getHeight(), "_s height mismatch for " + name);
            assertEquals(diff.getWidth(), norm.getWidth(), "_n width mismatch for " + name);
            assertEquals(diff.getHeight(), norm.getHeight(), "_n height mismatch for " + name);

            // Every _n texel must carry valid POM height (>0) and valid AO blue channel (>=150)
            for (int y = 0; y < norm.getHeight(); y++) {
                for (int x = 0; x < norm.getWidth(); x++) {
                    int argb = norm.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    int b = argb & 0xFF;
                    assertTrue(a >= 16, "_n height alpha must be >=16 in " + name + " at (" + x + "," + y + ")");
                    assertTrue(b >= 150, "_n AO blue channel must be >=150 in " + name);
                }
            }
        }

        // Verify LabPBR 1.3 channel semantics on hero material classes
        for (String metalTex : List.of("chrome_latex_log", "chrome_latex_log_top", "metallic_fern")) {
            assertTrue(hasPixelMatching(texDir.resolve(metalTex + "_s.png"), (r, g, b, a) -> g >= 230 && g <= 254),
                    metalTex + "_s must encode LabPBR metallic F0 (G in 230..254)");
        }
        for (String sssTex : List.of("chrome_latex_leaves", "crimson_resin_leaves", "latex_tree_leaves",
                "rubber_bush", "glowing_resin_bush", "resin_lotus_pad", "resin_lotus_petal", "hanging_goo_tendril")) {
            assertTrue(hasPixelMatching(texDir.resolve(sssTex + "_s.png"), (r, g, b, a) -> b >= 65 && b <= 200),
                    sssTex + "_s must encode LabPBR subsurface scattering (B >= 65)");
        }
        for (String emitTex : List.of("rose_crystal_spire", "glowing_resin_berry", "glowing_resin_bush",
                "crimson_resin_log", "giant_latex_mushroom_cap_bottom", "hanging_goo_tendril_tip",
                "obsidian_latex_crystal_bb")) {
            assertTrue(hasPixelMatching(texDir.resolve(emitTex + "_s.png"), (r, g, b, a) -> a >= 140 && a <= 250),
                    emitTex + "_s must encode LabPBR emissive bloom (A in 140..250)");
        }
    }

    @FunctionalInterface
    private interface RgbaPredicate {
        boolean test(int r, int g, int b, int a);
    }

    private static boolean hasPixelMatching(Path png, RgbaPredicate pred) throws IOException {
        BufferedImage img = ImageIO.read(png.toFile());
        for (int y = 0; y < img.getHeight(); y++) {
            for (int x = 0; x < img.getWidth(); x++) {
                int argb = img.getRGB(x, y);
                int a = (argb >>> 24) & 0xFF;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                int b = argb & 0xFF;
                if (pred.test(r, g, b, a)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static double rgbDiff(int argb1, int argb2) {
        int r1 = (argb1 >>> 16) & 0xFF, g1 = (argb1 >>> 8) & 0xFF, b1 = argb1 & 0xFF;
        int r2 = (argb2 >>> 16) & 0xFF, g2 = (argb2 >>> 8) & 0xFF, b2 = argb2 & 0xFF;
        return Math.abs(r1 - r2) + Math.abs(g1 - g2) + Math.abs(b1 - b2);
    }

    private static boolean isPowerOfTwo(int v) {
        return v > 0 && (v & (v - 1)) == 0;
    }

    private static JsonObject parseObject(Path path) throws IOException {
        JsonElement el = JsonParser.parseString(Files.readString(path, StandardCharsets.UTF_8));
        assertTrue(el.isJsonObject(), "Expected JSON object in " + path);
        return el.getAsJsonObject();
    }
}
