package com.latexcraft.v3.worldgen;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Random;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * LatexCraft V3 Worldgen, Multi-Layer Cavern, Material Rule, and 62-Biome 6D Multi-Noise
 * Router verification suite.
 *
 * <p>Validates:
 * <ul>
 *   <li>Extended vertical range ({@code min_y = -64}, {@code height = 384}, top {@code Y = 320})</li>
 *   <li>Active non-excluded local aquifers with {@code lava == 0.0} (zero vanilla orange lava leaks)</li>
 *   <li>Acyclic MC 26.4 {@code density_function/v3/**} DAG, monotonic cubic splines, bedrock &amp;
 *       {@code Y=-54} vanilla-lava safety shield proof</li>
 *   <li>Complete 62-biome {@code material_rule/latex_dimension.json} with zero vanilla grey stone,
 *       100% {@code #minecraft:blocks_motion_no_leaves} heightmap discipline, and deep-cave surface cutoffs</li>
 *   <li>62-biome 6D multi-noise router: zero overlaps, zero shadowed midpoints, zero holes,
 *       zero cavern-to-surface bleed, and Monte Carlo reachability/balance (&gt;0% and &lt;10% cap)</li>
 * </ul>
 */
class NoiseAndBiomeRouterV3Test {

    private static final String MOD_PREFIX = "latexcraft:";
    private static final Pattern HEX_RGB_6 = Pattern.compile("^#[0-9a-fA-F]{6}$");
    private static final Pattern HEX_ARGB_8 = Pattern.compile("^#[0-9a-fA-F]{8}$");

    private static final Set<String> FORBIDDEN_VANILLA_MATERIAL_BLOCKS = Set.of(
            "minecraft:stone",
            "minecraft:deepslate",
            "minecraft:dirt",
            "minecraft:grass_block",
            "minecraft:gravel",
            "minecraft:sand",
            "minecraft:cobblestone",
            "minecraft:netherrack",
            "minecraft:lava",
            "minecraft:water"
    );

    private static final Set<String> NOISE_SAMPLING_DENSITY_TYPES = Set.of(
            "minecraft:noise",
            "minecraft:shifted_noise",
            "minecraft:weird_scaled_sampler",
            "minecraft:shift_a",
            "minecraft:shift_b",
            "minecraft:shift"
    );

    private static final Set<String> KNOWN_FLUID_BLOCKS = Set.of(
            "latexcraft:liquid_latex_block",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:liquid_goo_block",
            "latexcraft:molten_latex_block"
    );

    private static Path resourcesRoot;
    private static Path dataRoot;
    private static Path minecraftBlockTagsDir;

    @BeforeAll
    static void locateResources() {
        Path candidate = Path.of("").toAbsolutePath().normalize();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root containing src/main/resources/data/latexcraft");
        resourcesRoot = candidate.resolve("src/main/resources");
        dataRoot = resourcesRoot.resolve("data/latexcraft");
        minecraftBlockTagsDir = resourcesRoot.resolve("data/minecraft/tags/block");
    }

    // -------------------------------------------------------------------------
    // 1. Dimension Type: -64..320 (height 384), Raised Clouds, Valid Palette
    // -------------------------------------------------------------------------

    @Test
    void dimensionTypeHasExtended384VerticalRangeCloudHeightAndValidPalette() throws IOException {
        JsonObject dimType = parseNoBom(dataRoot.resolve("dimension_type/latex_dimension.json"));

        assertEquals(-64, dimType.get("min_y").getAsInt(), "V3 dimension_type min_y must be -64");
        assertEquals(384, dimType.get("height").getAsInt(), "V3 dimension_type height must be 384");
        assertEquals(384, dimType.get("logical_height").getAsInt(), "V3 dimension_type logical_height must be 384");
        assertFalse(dimType.get("has_ceiling").getAsBoolean(), "dimension_type must be open-sky");
        assertTrue(dimType.get("has_skylight").getAsBoolean(), "dimension_type must enable skylight");
        assertFalse(dimType.get("has_fixed_time").getAsBoolean(), "dimension_type must preserve day/night cycle");
        assertTrue(dimType.get("ambient_light").getAsDouble() >= 0.2, "dimension_type ambient_light must stay >= 0.2");

        JsonObject attrs = dimType.getAsJsonObject("attributes");
        assertNotNull(attrs, "dimension_type missing attributes");
        assertTrue(HEX_ARGB_8.matcher(attrs.get("minecraft:visual/cloud_color").getAsString()).matches(),
                "minecraft:visual/cloud_color must be 8-digit #AARRGGBB hex");
        for (String key : List.of(
                "minecraft:visual/sky_color",
                "minecraft:visual/fog_color",
                "minecraft:visual/sky_light_color",
                "minecraft:visual/ambient_light_color")) {
            assertTrue(HEX_RGB_6.matcher(attrs.get(key).getAsString()).matches(),
                    key + " must be 6-digit #RRGGBB hex");
        }
        assertTrue(attrs.get("minecraft:visual/cloud_height").getAsDouble() >= 220.0,
                "cloud_height should be >= 220.0 to clear towering obsidian spire peaks");

        JsonObject audio = attrs.getAsJsonObject("minecraft:audio/ambient_sounds");
        assertNotNull(audio, "Missing ambient_sounds block");
        assertTrue(audio.getAsJsonObject("additions").get("tick_chance").getAsDouble() <= 0.005,
                "Ambient addition tick_chance must stay gentle (<= 0.005)");
        assertTrue(audio.getAsJsonObject("mood").get("tick_delay").getAsInt() >= 4500,
                "Ambient mood tick_delay must stay non-spammy (>= 4500)");
    }

    // -------------------------------------------------------------------------
    // 2. Noise Settings: -64..320, Active Aquifers, Zero Vanilla Lava, 3D Depth
    // -------------------------------------------------------------------------

    @Test
    void noiseSettingsUsesV3DensityFunctionsActiveAquifersZeroVanillaLavaAndDepthRouting() throws IOException {
        JsonObject ns = parseNoBom(dataRoot.resolve("worldgen/noise_settings/latex_dimension.json"));

        JsonObject noise = ns.getAsJsonObject("noise");
        assertEquals(-64, noise.get("min_y").getAsInt(), "noise_settings noise.min_y must be -64");
        assertEquals(384, noise.get("height").getAsInt(), "noise_settings noise.height must be 384");
        assertEquals(64, ns.get("sea_level").getAsInt(), "noise_settings sea_level must remain 64");
        assertEquals("latexcraft:black_liquid_latex_block", ns.get("default_fluid").getAsString(),
                "default_fluid must be latexcraft:black_liquid_latex_block");
        assertEquals("latexcraft:latex_dimension", ns.get("material_rule").getAsString());

        // Aquifers: active local aquifer exclusion function (NOT legacy constant 1.0) & zero vanilla orange lava!
        JsonObject aquifers = ns.getAsJsonObject("aquifers");
        assertNotNull(aquifers, "noise_settings missing aquifers config");
        assertTrue(aquifers.get("exclusion").isJsonObject(),
                "aquifers.exclusion must be an active density_function (not legacy constant 1.0 disabling aquifers)");
        assertTrue(aquifers.get("lava").isJsonPrimitive(),
                "aquifers.lava must be clamped constant 0.0 so vanilla orange Blocks.LAVA never spawns");
        assertTrue(Math.abs(aquifers.get("lava").getAsDouble()) <= 0.3,
                "aquifers.lava magnitude must stay <= 0.3 to block hardcoded vanilla Blocks.LAVA aquifers");
        assertEquals("latexcraft:v3/preliminary_surface_level", aquifers.get("surface_level").getAsString());

        // Noise router must wire all 7 V3 functions cleanly
        JsonObject router = ns.getAsJsonObject("noise_router");
        assertEquals("latexcraft:v3/continents", router.get("continents").getAsString());
        assertEquals("latexcraft:v3/erosion", router.get("erosion").getAsString());
        assertEquals("latexcraft:v3/temperature", router.get("temperature").getAsString());
        assertEquals("latexcraft:v3/vegetation", router.get("vegetation").getAsString());
        assertEquals("latexcraft:v3/ridges", router.get("ridges").getAsString());
        assertEquals("latexcraft:v3/depth", router.get("depth").getAsString());
        assertEquals("latexcraft:v3/final_density", router.get("final_density").getAsString());

        // Verify v3/depth.json Y-to-depth routing separates surface/seabed from upper & deep caverns
        JsonObject depthDf = parseNoBom(dataRoot.resolve("worldgen/density_function/v3/depth.json"));
        assertEquals("minecraft:gradient", depthDf.get("type").getAsString());
        assertEquals("y", depthDf.get("axis").getAsString());
        double dFromY = depthDf.get("from_coordinate").getAsDouble();
        double dToY = depthDf.get("to_coordinate").getAsDouble();
        double dFromV = depthDf.get("from_value").getAsDouble();
        double dToV = depthDf.get("to_value").getAsDouble();
        assertTrue(dFromY <= -50 && dToY >= 20 && dToY <= 36,
                "v3/depth Y bounds should cover deep caverns through seabed cutoff, got [" + dFromY + ", " + dToY + "]");
        assertEquals(0.0, evalGradient(64, dFromY, dFromV, dToY, dToV), 1e-6, "Surface Y=64 must clamp to depth=0.0");
        assertEquals(0.0, evalGradient(28, dFromY, dFromV, dToY, dToV), 1e-6, "Deep ocean trench Y=28 must stay depth=0.0");
        double depthAt0 = evalGradient(0, dFromY, dFromV, dToY, dToV);
        assertTrue(depthAt0 >= 0.25 && depthAt0 < 0.65,
                "Y=0 must map into upper cavern band [0.25, 0.65), got " + depthAt0);
        double depthAtMinus40 = evalGradient(-40, dFromY, dFromV, dToY, dToV);
        assertTrue(depthAtMinus40 >= 0.65 && depthAtMinus40 <= 1.1,
                "Y=-40 must map into deep abyssal cavern band [0.65, 1.1], got " + depthAtMinus40);

        // Spawn target targets habitable inland terrain (not deep oceans C < -0.32)
        JsonArray spawnTargets = ns.getAsJsonArray("spawn_target");
        assertNotNull(spawnTargets);
        assertFalse(spawnTargets.isEmpty());
        JsonObject st0 = spawnTargets.get(0).getAsJsonObject();
        double spawnMinC = st0.getAsJsonArray("latexcraft:v3/continents").get(0).getAsDouble();
        assertTrue(spawnMinC >= -0.30, "spawn_target continentalness min must stay inland (>= -0.30), got " + spawnMinC);
    }

    // -------------------------------------------------------------------------
    // 3. Density Function V3 DAG: Acyclic, MC 26.4 AST, Bedrock + Y=-54 Shield
    // -------------------------------------------------------------------------

    @Test
    void densityFunctionV3GraphIsAcyclicValidMc264AstWithBedrockAndVanillaLavaShield() throws IOException {
        Path dfRoot = dataRoot.resolve("worldgen/density_function");
        Path v3Dir = dfRoot.resolve("v3");
        assertTrue(Files.isDirectory(v3Dir), "Missing worldgen/density_function/v3 directory");

        Set<String> allDfIds = listRecursiveJsonIds(dfRoot);
        Set<String> v3Ids = listRecursiveJsonIds(v3Dir);
        assertTrue(v3Ids.size() >= 16, "Expected >= 16 modular V3 density functions, found " + v3Ids.size());

        // Validate every density_function ref in noise_settings resolves
        JsonObject ns = parseNoBom(dataRoot.resolve("worldgen/noise_settings/latex_dimension.json"));
        validateDensityAst(ns.get("noise_router"), "noise_settings.noise_router");
        validateDensityAst(ns.get("aquifers"), "noise_settings.aquifers");

        Set<String> nsRefs = new LinkedHashSet<>();
        collectDensityRefs(ns.get("noise_router"), null, nsRefs);
        collectDensityRefs(ns.get("aquifers"), null, nsRefs);
        collectDensityRefs(ns.get("debug_functions"), null, nsRefs);
        for (JsonElement stEl : ns.getAsJsonArray("spawn_target")) {
            for (String key : stEl.getAsJsonObject().keySet()) {
                if (key.startsWith(MOD_PREFIX)) {
                    nsRefs.add(key);
                }
            }
        }
        assertFalse(nsRefs.isEmpty());
        for (String ref : nsRefs) {
            String relId = ref.substring(MOD_PREFIX.length());
            assertTrue(allDfIds.contains(relId), "noise_settings references missing density_function: " + ref);
        }

        // Parse every v3/*.json, validate MC 26.4 AST, and build dependency DAG
        Map<String, JsonObject> v3Jsons = new LinkedHashMap<>();
        Map<String, Set<String>> dag = new LinkedHashMap<>();
        for (String localId : v3Ids) {
            String fullRelId = "v3/" + localId;
            String ctx = "worldgen/density_function/" + fullRelId + ".json";
            JsonObject df = parseNoBom(v3Dir.resolve(localId + ".json"));
            validateDensityAst(df, ctx);
            v3Jsons.put(localId, df);

            Set<String> childRefs = new LinkedHashSet<>();
            collectDensityRefs(df, null, childRefs);
            Set<String> deps = new LinkedHashSet<>();
            for (String ref : childRefs) {
                String depRel = ref.substring(MOD_PREFIX.length());
                assertTrue(allDfIds.contains(depRel), ctx + " references missing density_function: " + ref);
                deps.add(depRel);
            }
            dag.put(fullRelId, deps);
        }

        List<String> cycles = findKahnCycleNodes(dag);
        assertTrue(cycles.isEmpty(), "Cycle detected in density_function/v3 DAG: " + cycles);

        // Calibrated climate noise scales (prevents massive empty biomes or tiny confetti noise)
        assertClimateNoiseScale(v3Jsons.get("temperature"), "v3/temperature", 1.20, 2.20);
        assertClimateNoiseScale(v3Jsons.get("continents"), "v3/continents", 0.60, 1.40);
        assertClimateNoiseScale(v3Jsons.get("erosion"), "v3/erosion", 0.60, 1.40);
        assertClimateNoiseScale(v3Jsons.get("vegetation"), "v3/vegetation", 0.45, 1.20);
        assertClimateNoiseScale(v3Jsons.get("ridges"), "v3/ridges", 0.40, 1.00);

        // Mathematical worst-case proof: bedrock (-64..-60) AND hardcoded MC Y=-54 vanilla lava level
        // stay 100% sealed behind solid rock even if caves reach their minimum (-1.0)
        JsonObject finalDf = v3Jsons.get("final_density");
        assertNotNull(finalDf, "Missing v3/final_density.json");
        JsonObject lerp = findFirstNodeByType(finalDf, "minecraft:lerp");
        assertNotNull(lerp, "v3/final_density.json must contain a minecraft:lerp bedrock safety shield");
        double solidFloor = lerp.get("first").getAsDouble();
        assertTrue(solidFloor >= 1.5, "Bedrock shield 'first' density must be >= 1.5, got " + solidFloor);

        JsonObject alpha = lerp.getAsJsonObject("alpha");
        assertEquals("minecraft:gradient", alpha.get("type").getAsString());
        assertEquals("y", alpha.get("axis").getAsString());
        int fromY = alpha.get("from_coordinate").getAsInt();
        int toY = alpha.get("to_coordinate").getAsInt();
        assertTrue(fromY >= -53 && toY > fromY,
                "Bedrock/lava shield must stay 100% solid through Y=-54 (from_coordinate >= -53), got ["
                        + fromY + ", " + toY + "]");

        for (int y : new int[]{-64, -60, -54, -52, -50}) {
            double t = evalGradient(y, fromY, alpha.get("from_value").getAsDouble(), toY, alpha.get("to_value").getAsDouble());
            double worstCase = (1.0 - t) * solidFloor + t * (-1.0);
            assertTrue(worstCase > 0.5,
                    "Worst-case density at Y=" + y + " must stay solidly positive (> 0.5), got " + worstCase);
        }

        // High-mountain cave taper guard
        JsonObject cavesDf = v3Jsons.get("caves");
        assertNotNull(cavesDf, "Missing v3/caves.json");
        JsonObject upperTaper = findFirstNodeByType(cavesDf, "minecraft:gradient");
        assertNotNull(upperTaper, "v3/caves.json missing upper mountain taper gradient");
        assertTrue(upperTaper.get("to_value").getAsDouble() >= 1.2,
                "v3/caves.json upper taper must reach >= 1.2 solid to protect towering peaks");
    }

    // -------------------------------------------------------------------------
    // 4. Material Rule: All 62 Biomes, Zero Vanilla Stone, Heightmap Compliance
    // -------------------------------------------------------------------------

    @Test
    void materialRuleCoversAll62BiomesWithZeroVanillaGreyStoneAndHeightmapCompliance() throws IOException {
        Path matPath = dataRoot.resolve("worldgen/material_rule/latex_dimension.json");
        String rawMat = readNoBom(matPath);
        for (String forbidden : FORBIDDEN_VANILLA_MATERIAL_BLOCKS) {
            assertFalse(rawMat.contains("\"" + forbidden + "\""),
                    "material_rule/latex_dimension.json must NEVER reference vanilla block: " + forbidden);
        }

        JsonObject rule = JsonParser.parseString(rawMat).getAsJsonObject();
        assertEquals("minecraft:sequence", rule.get("type").getAsString());
        JsonArray seq = rule.getAsJsonArray("sequence");
        assertTrue(seq.size() >= 64, "Expected bedrock + obsidian crust + 62 biome branches + deep strata + fallback");
        assertEquals("minecraft:bedrock_floor", seq.get(0).getAsString(),
                "material_rule must start with minecraft:bedrock_floor");

        JsonObject fallback = seq.get(seq.size() - 1).getAsJsonObject();
        assertEquals("minecraft:block", fallback.get("type").getAsString(),
                "material_rule must terminate with an unconditional solid fallback minecraft:block");
        String fallbackBlock = fallback.get("result_state").getAsString();
        assertTrue(fallbackBlock.startsWith(MOD_PREFIX),
                "Fallback rock must be a latexcraft:* vulcanized rock, got: " + fallbackBlock);

        // Load #minecraft:blocks_motion_no_leaves (PR #1319 heightmap discipline)
        JsonObject bmnl = parseNoBom(minecraftBlockTagsDir.resolve("blocks_motion_no_leaves.json"));
        assertFalse(bmnl.get("replace").getAsBoolean(), "blocks_motion_no_leaves.json must set replace=false");
        Set<String> motionBlocking = new HashSet<>();
        for (JsonElement el : bmnl.getAsJsonArray("values")) {
            String blk = el.getAsString();
            assertFalse(KNOWN_FLUID_BLOCKS.contains(blk), "Fluid block must NEVER be in blocks_motion_no_leaves: " + blk);
            motionBlocking.add(blk);
        }

        // Collect all covered biomes, their branches, and every result_state emitted
        Map<String, JsonObject> biomeBranches = new LinkedHashMap<>();
        Set<String> emittedBlocks = new LinkedHashSet<>();
        collectMaterialRuleMetadata(rule, biomeBranches, emittedBlocks);

        // Verify all 62 biomes from dimension/latex_dimension.json are covered 1:1
        JsonObject dim = parseNoBom(dataRoot.resolve("dimension/latex_dimension.json"));
        Set<String> dimBiomes = new LinkedHashSet<>();
        Set<String> cavernBiomes = new LinkedHashSet<>();
        for (JsonElement el : dim.getAsJsonObject("generator").getAsJsonObject("biome_source").getAsJsonArray("biomes")) {
            JsonObject entry = el.getAsJsonObject();
            String id = entry.get("biome").getAsString();
            dimBiomes.add(id);
            double[] dRange = parseRange(entry.getAsJsonObject("parameters").get("depth"));
            if (dRange[0] >= 0.25) {
                cavernBiomes.add(id);
            }
        }
        assertEquals(62, dimBiomes.size(), "Expected 62 biomes in dimension/latex_dimension.json");
        assertEquals(dimBiomes, biomeBranches.keySet(),
                "material_rule/latex_dimension.json must explicitly cover all 62 dimension biomes");

        // Every non-fluid latexcraft:* result_state must be in #minecraft:blocks_motion_no_leaves
        assertTrue(emittedBlocks.size() >= 14, "Expected rich diverse terrain palette (>= 14 blocks), got " + emittedBlocks.size());
        for (String blk : emittedBlocks) {
            if (blk.startsWith(MOD_PREFIX) && !KNOWN_FLUID_BLOCKS.contains(blk)) {
                assertTrue(motionBlocking.contains(blk),
                        "material_rule emits solid block '" + blk + "' missing from #minecraft:blocks_motion_no_leaves!");
            }
        }

        // Every surface biome must guard on_floor behind y_above cutoff in [20..50] so surface grass/mud never leaks into deep caverns
        for (Map.Entry<String, JsonObject> entry : biomeBranches.entrySet()) {
            String biomeId = entry.getKey();
            JsonObject onFloorThen = findOnFloorThenRun(entry.getValue());
            assertNotNull(onFloorThen, biomeId + ": missing minecraft:on_floor rule");
            if (cavernBiomes.contains(biomeId)) {
                continue;
            }
            assertEquals("minecraft:condition", onFloorThen.get("type").getAsString(),
                    biomeId + ": surface on_floor must be guarded by a deep-cave y_above cutoff");
            JsonObject guard = onFloorThen.getAsJsonObject("if_true");
            assertEquals("minecraft:y_above", guard.get("type").getAsString(),
                    biomeId + ": surface on_floor guard must be minecraft:y_above");
            int cutoff = guard.getAsJsonObject("anchor").get("absolute").getAsInt();
            assertTrue(cutoff >= 20 && cutoff <= 50,
                    biomeId + ": on_floor deep-cave y_above cutoff must be in [20..50], got " + cutoff);
        }
    }

    // -------------------------------------------------------------------------
    // 5. 62-Biome 6D Multi-Noise Router: Zero Overlap, Zero Holes, Balanced Weights
    // -------------------------------------------------------------------------

    @Test
    void sixtyTwoBiomeRouterIsNonOverlappingZeroHoleBalancedAndDepthIsolated() throws IOException {
        JsonObject dim = parseNoBom(dataRoot.resolve("dimension/latex_dimension.json"));
        assertEquals("latexcraft:latex_dimension", dim.get("type").getAsString());

        JsonObject gen = dim.getAsJsonObject("generator");
        assertEquals("minecraft:noise", gen.get("type").getAsString());
        assertEquals("latexcraft:latex_dimension", gen.get("settings").getAsString());

        JsonObject bs = gen.getAsJsonObject("biome_source");
        assertEquals("minecraft:multi_noise", bs.get("type").getAsString());
        JsonArray entries = bs.getAsJsonArray("biomes");
        assertEquals(62, entries.size(), "Expected exactly 62 biomes (12 existing + 50 V3) in latex_dimension.json");

        List<ClimateBox> boxes = new ArrayList<>(62);
        Set<String> seenIds = new LinkedHashSet<>();
        Set<String> surfaceIds = new LinkedHashSet<>();
        Set<String> upperCaveIds = new LinkedHashSet<>();
        Set<String> deepCaveIds = new LinkedHashSet<>();

        for (JsonElement el : entries) {
            JsonObject obj = el.getAsJsonObject();
            String biomeId = obj.get("biome").getAsString();
            assertTrue(biomeId.startsWith(MOD_PREFIX), "Expected latexcraft:* biome, got " + biomeId);
            assertTrue(seenIds.add(biomeId), "Duplicate biome in dimension/latex_dimension.json: " + biomeId);

            JsonObject p = obj.getAsJsonObject("parameters");
            double[] c = parseRange(p.get("continentalness"));
            double[] e = parseRange(p.get("erosion"));
            double[] t = parseRange(p.get("temperature"));
            double[] h = parseRange(p.get("humidity"));
            double[] w = parseRange(p.get("weirdness"));
            double[] d = parseRange(p.get("depth"));
            double off = p.get("offset").getAsDouble();
            assertTrue(Double.isFinite(off) && off >= 0.0 && off <= 1.0, biomeId + ": invalid offset " + off);

            ClimateBox box = new ClimateBox(biomeId, c, e, t, h, w, d, off);
            boxes.add(box);
            if (d[0] <= 0.0 && d[1] >= 0.0) {
                surfaceIds.add(biomeId);
            } else if (d[0] <= 0.45 && d[1] >= 0.45) {
                upperCaveIds.add(biomeId);
            } else if (d[0] <= 0.85 && d[1] >= 0.85) {
                deepCaveIds.add(biomeId);
            }
        }

        assertEquals(50, surfaceIds.size(), "Expected 50 surface biomes at depth=0.0");
        assertEquals(6, upperCaveIds.size(), "Expected 6 upper cavern biomes at depth=[0.25, 0.65]");
        assertEquals(6, deepCaveIds.size(), "Expected 6 deep abyssal cavern biomes at depth=[0.65, 1.1]");

        // Proof 1: Zero pairwise interior overlaps across all 1,891 pairs
        for (int i = 0; i < boxes.size(); i++) {
            for (int j = i + 1; j < boxes.size(); j++) {
                assertFalse(boxes.get(i).overlapsInterior(boxes.get(j)),
                        "Overlapping 6D parameter boxes: " + boxes.get(i).id + " <-> " + boxes.get(j).id);
            }
        }

        // Proof 2: 62/62 midpoint ownership (zero shadowed biomes)
        for (ClimateBox box : boxes) {
            NearestResult res = nearest(boxes,
                    mid(box.c), mid(box.e), mid(box.t), mid(box.h), mid(box.w), mid(box.d));
            assertEquals(box.id, res.biomeId, "Biome shadowed at its own climate midpoint: " + box.id);
            assertEquals(0.0, res.distSq, 1e-12, "Non-zero distance at own midpoint: " + box.id);
        }

        Random rng = new Random(0x62B10E33L);

        // Proof 3: Surface Gaussian (sigma = 0.45, 50k samples) — 50/50 active, 0 holes, 0 cave bleed, max < 10%
        MonteCarloSummary surfGauss = sample(rng, boxes, 50_000, 0.45, 0.0, false);
        assertEquals(0, surfGauss.holes, "Uncovered surface climate holes (Gaussian 0.45)");
        for (String id : surfaceIds) {
            double pct = surfGauss.pct(id);
            assertTrue(pct >= 0.8 && pct <= 5.0,
                    "Surface biome " + id + " out of balanced [0.8%, 5.0%] Gaussian band: "
                            + String.format(Locale.ROOT, "%.2f%%", pct));
        }
        for (String id : upperCaveIds) {
            assertEquals(0, surfGauss.hits.getOrDefault(id, 0), "Upper cavern biome bled onto surface: " + id);
        }
        for (String id : deepCaveIds) {
            assertEquals(0, surfGauss.hits.getOrDefault(id, 0), "Deep cavern biome bled onto surface: " + id);
        }

        // Proof 4: Surface Uniform [-1, 1]^5 (50k samples) — 50/50 active, 0 holes, 0 cave bleed, max < 10%
        MonteCarloSummary surfUni = sample(rng, boxes, 50_000, -1.0, 0.0, false);
        assertEquals(0, surfUni.holes, "Uncovered surface climate holes (Uniform)");
        for (String id : surfaceIds) {
            double pct = surfUni.pct(id);
            assertTrue(pct > 0.2 && pct < 10.0,
                    "Surface biome " + id + " out of (0.2%, 10.0%) Uniform band: "
                            + String.format(Locale.ROOT, "%.2f%%", pct));
        }

        // Proof 5: Upper Cavern (depth=0.45) & Deep Cavern (depth=0.85) — 0 surface bleed, 6/6 each
        MonteCarloSummary upperRes = sample(rng, boxes, 20_000, 0.45, 0.45, false);
        assertEquals(0, upperRes.holes, "Uncovered holes at upper cavern depth=0.45");
        for (String id : upperCaveIds) {
            double pct = upperRes.pct(id);
            assertTrue(pct >= 10.0 && pct <= 25.0,
                    "Upper cavern biome " + id + " unbalanced at depth=0.45: " + String.format(Locale.ROOT, "%.2f%%", pct));
        }
        for (String id : surfaceIds) {
            assertEquals(0, upperRes.hits.getOrDefault(id, 0), "Surface biome bled into upper cavern: " + id);
        }

        MonteCarloSummary deepRes = sample(rng, boxes, 20_000, 0.45, 0.85, false);
        assertEquals(0, deepRes.holes, "Uncovered holes at deep cavern depth=0.85");
        for (String id : deepCaveIds) {
            double pct = deepRes.pct(id);
            assertTrue(pct >= 10.0 && pct <= 25.0,
                    "Deep cavern biome " + id + " unbalanced at depth=0.85: " + String.format(Locale.ROOT, "%.2f%%", pct));
        }
        for (String id : surfaceIds) {
            assertEquals(0, deepRes.hits.getOrDefault(id, 0), "Surface biome bled into deep cavern: " + id);
        }

        // Proof 6: Full 3D World Vertical Profile (50k samples) — ALL 62/62 reachable, NO biome > 10.0%!
        MonteCarloSummary world3d = sample(rng, boxes, 50_000, 0.45, 0.0, true);
        assertEquals(0, world3d.holes, "Uncovered holes in full 3D mixed world sampling");
        for (String id : seenIds) {
            double pct = world3d.pct(id);
            assertTrue(pct > 0.5 && pct < 10.0,
                    "Biome " + id + " failed full-3D balance (must be >0.5% and <10.0%): "
                            + String.format(Locale.ROOT, "%.2f%%", pct));
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private record ClimateBox(
            String id,
            double[] c, double[] e, double[] t, double[] h, double[] w, double[] d,
            double offset
    ) {
        double distSq(double vc, double ve, double vt, double vh, double vw, double vd) {
            double dc = axisDist(vc, c);
            double de = axisDist(ve, e);
            double dt = axisDist(vt, t);
            double dh = axisDist(vh, h);
            double dw = axisDist(vw, w);
            double dd = axisDist(vd, d);
            return dc * dc + de * de + dt * dt + dh * dh + dw * dw + dd * dd + offset * offset;
        }

        boolean overlapsInterior(ClimateBox o) {
            double[][] a = {c, e, t, h, w, d};
            double[][] b = {o.c, o.e, o.t, o.h, o.w, o.d};
            final double eps = 1e-9;
            for (int k = 0; k < 6; k++) {
                if (a[k][0] == a[k][1] && b[k][0] == b[k][1]) {
                    if (Math.abs(a[k][0] - b[k][0]) > eps) {
                        return false;
                    }
                } else if (Math.max(a[k][0], b[k][0]) + eps >= Math.min(a[k][1], b[k][1])) {
                    return false;
                }
            }
            return true;
        }
    }

    private record NearestResult(String biomeId, double distSq) {}

    private record MonteCarloSummary(int samples, int holes, Map<String, Integer> hits) {
        double pct(String id) {
            return hits.getOrDefault(id, 0) * 100.0 / samples;
        }
    }

    private static MonteCarloSummary sample(
            Random rng, List<ClimateBox> boxes, int n, double sigma, double fixedDepth, boolean mixed3d
    ) {
        Map<String, Integer> hits = new HashMap<>();
        int holes = 0;
        for (int i = 0; i < n; i++) {
            double c = sigma < 0 ? rng.nextDouble() * 2.0 - 1.0 : clampUnit(rng.nextGaussian() * sigma);
            double e = sigma < 0 ? rng.nextDouble() * 2.0 - 1.0 : clampUnit(rng.nextGaussian() * sigma);
            double t = sigma < 0 ? rng.nextDouble() * 2.0 - 1.0 : clampUnit(rng.nextGaussian() * sigma);
            double h = sigma < 0 ? rng.nextDouble() * 2.0 - 1.0 : clampUnit(rng.nextGaussian() * sigma);
            double w = sigma < 0 ? rng.nextDouble() * 2.0 - 1.0 : clampUnit(rng.nextGaussian() * sigma);
            double d;
            if (!mixed3d) {
                d = fixedDepth;
            } else {
                double u = rng.nextDouble();
                if (u < 0.65) {
                    d = 0.0;
                } else if (u < 0.825) {
                    d = 0.25 + rng.nextDouble() * 0.3999;
                } else {
                    d = 0.6501 + rng.nextDouble() * 0.4499;
                }
            }
            NearestResult res = nearest(boxes, c, e, t, h, w, d);
            if (res.distSq > 0.0) {
                holes++;
            }
            hits.merge(res.biomeId, 1, Integer::sum);
        }
        return new MonteCarloSummary(n, holes, hits);
    }

    private static NearestResult nearest(
            List<ClimateBox> boxes, double c, double e, double t, double h, double w, double d
    ) {
        String bestId = null;
        double bestSq = Double.POSITIVE_INFINITY;
        for (ClimateBox box : boxes) {
            double sq = box.distSq(c, e, t, h, w, d);
            if (sq < bestSq) {
                bestSq = sq;
                bestId = box.id;
                if (sq == 0.0) {
                    break;
                }
            }
        }
        assertNotNull(bestId);
        return new NearestResult(bestId, bestSq);
    }

    private static double axisDist(double v, double[] r) {
        if (v < r[0]) return r[0] - v;
        if (v > r[1]) return v - r[1];
        return 0.0;
    }

    private static double mid(double[] r) {
        return 0.5 * (r[0] + r[1]);
    }

    private static double clampUnit(double v) {
        return Math.max(-1.0, Math.min(1.0, v));
    }

    private static double evalGradient(double y, double fromY, double fromVal, double toY, double toVal) {
        double t = Math.max(0.0, Math.min(1.0, (y - fromY) / (toY - fromY)));
        return fromVal + t * (toVal - fromVal);
    }

    private static double[] parseRange(JsonElement el) {
        assertNotNull(el, "Missing climate range");
        if (el.isJsonPrimitive()) {
            double v = el.getAsDouble();
            assertTrue(Double.isFinite(v));
            return new double[]{v, v};
        }
        JsonArray arr = el.getAsJsonArray();
        assertEquals(2, arr.size());
        double lo = arr.get(0).getAsDouble();
        double hi = arr.get(1).getAsDouble();
        assertTrue(Double.isFinite(lo) && Double.isFinite(hi) && lo <= hi,
                "Invalid climate range [" + lo + ", " + hi + "]");
        return new double[]{lo, hi};
    }

    private static Set<String> listRecursiveJsonIds(Path root) throws IOException {
        Set<String> out = new LinkedHashSet<>();
        try (Stream<Path> walk = Files.walk(root)) {
            walk.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".json"))
                    .sorted()
                    .forEach(p -> {
                        String rel = root.relativize(p).toString().replace('\\', '/');
                        out.add(rel.substring(0, rel.length() - 5));
                    });
        }
        return out;
    }

    private static void collectDensityRefs(JsonElement node, String parentKey, Set<String> out) {
        if (node == null || node.isJsonNull()) return;
        if (node.isJsonPrimitive() && node.getAsJsonPrimitive().isString()) {
            String s = node.getAsString();
            if (s.startsWith(MOD_PREFIX) && !"noise".equals(parentKey)) {
                out.add(s);
            }
        } else if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            String type = obj.has("type") && obj.get("type").isJsonPrimitive() ? obj.get("type").getAsString() : null;
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                String k = e.getKey();
                if ("type".equals(k) || "label".equals(k) || "axis".equals(k) || "mode".equals(k)) continue;
                String ck = ("noise".equals(k) && type != null && NOISE_SAMPLING_DENSITY_TYPES.contains(type)) ? "noise" : k;
                collectDensityRefs(e.getValue(), ck, out);
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                collectDensityRefs(el, parentKey, out);
            }
        }
    }

    private static void validateDensityAst(JsonElement node, String ctx) {
        if (node == null || node.isJsonNull()) return;
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            assertFalse(obj.has("argument1") || obj.has("argument2"),
                    ctx + ": legacy 1.21 argument1/argument2 forbidden in MC 26.4 (use left/right)");
            String type = obj.has("type") && obj.get("type").isJsonPrimitive() ? obj.get("type").getAsString() : null;
            assertFalse("minecraft:y_clamped_gradient".equals(type),
                    ctx + ": legacy minecraft:y_clamped_gradient forbidden in MC 26.4 (use minecraft:gradient)");
            if ("minecraft:spline".equals(type)) {
                validateSpline(obj.getAsJsonObject("spline"), ctx + ".spline");
            } else if ("minecraft:clamp".equals(type)) {
                double mn = obj.get("min").getAsDouble();
                double mx = obj.get("max").getAsDouble();
                assertTrue(Double.isFinite(mn) && Double.isFinite(mx) && mn <= mx,
                        ctx + ": invalid clamp [" + mn + ", " + mx + "]");
            } else if ("minecraft:gradient".equals(type)) {
                double f = obj.get("from_coordinate").getAsDouble();
                double t = obj.get("to_coordinate").getAsDouble();
                assertTrue(Double.isFinite(f) && Double.isFinite(t) && f != t,
                        ctx + ": invalid gradient coordinates [" + f + ", " + t + "]");
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                validateDensityAst(e.getValue(), ctx + "." + e.getKey());
            }
        } else if (node.isJsonArray()) {
            JsonArray arr = node.getAsJsonArray();
            for (int i = 0; i < arr.size(); i++) {
                validateDensityAst(arr.get(i), ctx + "[" + i + "]");
            }
        }
    }

    private static void validateSpline(JsonObject spline, String ctx) {
        JsonArray points = spline.getAsJsonArray("points");
        assertNotNull(points, ctx + ": missing points");
        assertFalse(points.isEmpty(), ctx + ": empty spline");
        double prev = Double.NEGATIVE_INFINITY;
        for (int i = 0; i < points.size(); i++) {
            JsonObject pt = points.get(i).getAsJsonObject();
            double loc = pt.get("location").getAsDouble();
            assertTrue(Double.isFinite(loc) && loc > prev,
                    ctx + ".points[" + i + "]: non-ascending spline location " + loc + " <= " + prev);
            prev = loc;
            JsonElement val = pt.get("value");
            if (val.isJsonObject()) {
                validateSpline(val.getAsJsonObject(), ctx + ".points[" + i + "].value");
            }
        }
    }

    private static void assertClimateNoiseScale(JsonObject df, String label, double minScale, double maxScale) {
        assertNotNull(df, "Missing climate density function: " + label);
        JsonObject noiseNode = findFirstNodeByType(df, "minecraft:noise");
        assertNotNull(noiseNode, label + ": missing minecraft:noise node");
        double scale = noiseNode.get("xz_scale").getAsDouble();
        assertTrue(scale >= minScale && scale <= maxScale,
                label + ": xz_scale " + scale + " out of calibrated [" + minScale + ", " + maxScale + "]");
    }

    private static JsonObject findFirstNodeByType(JsonElement node, String targetType) {
        if (node == null || node.isJsonNull()) return null;
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            if (obj.has("type") && obj.get("type").isJsonPrimitive()
                    && targetType.equals(obj.get("type").getAsString())) {
                return obj;
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                JsonObject found = findFirstNodeByType(e.getValue(), targetType);
                if (found != null) return found;
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                JsonObject found = findFirstNodeByType(el, targetType);
                if (found != null) return found;
            }
        }
        return null;
    }

    private static List<String> findKahnCycleNodes(Map<String, Set<String>> graph) {
        Map<String, Integer> inDegree = new LinkedHashMap<>();
        for (String node : graph.keySet()) {
            inDegree.putIfAbsent(node, 0);
        }
        for (Map.Entry<String, Set<String>> e : graph.entrySet()) {
            for (String target : e.getValue()) {
                inDegree.putIfAbsent(target, 0);
                inDegree.merge(target, 1, Integer::sum);
            }
        }
        ArrayDeque<String> q = new ArrayDeque<>();
        for (Map.Entry<String, Integer> e : inDegree.entrySet()) {
            if (e.getValue() == 0) q.add(e.getKey());
        }
        int visited = 0;
        while (!q.isEmpty()) {
            String cur = q.poll();
            visited++;
            for (String nxt : graph.getOrDefault(cur, Set.of())) {
                if (inDegree.merge(nxt, -1, Integer::sum) == 0) {
                    q.add(nxt);
                }
            }
        }
        if (visited == inDegree.size()) return List.of();
        List<String> stuck = new ArrayList<>();
        for (Map.Entry<String, Integer> e : inDegree.entrySet()) {
            if (e.getValue() > 0) stuck.add(e.getKey());
        }
        return stuck;
    }

    private static void collectMaterialRuleMetadata(
            JsonElement node,
            Map<String, JsonObject> biomeBranches,
            Set<String> emittedBlocks
    ) {
        if (node == null || node.isJsonNull()) return;
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            if ("minecraft:block".equals(optString(obj, "type")) && obj.has("result_state")) {
                emittedBlocks.add(obj.get("result_state").getAsString());
            }
            if ("minecraft:condition".equals(optString(obj, "type"))
                    && obj.has("if_true") && obj.get("if_true").isJsonObject()) {
                JsonObject cond = obj.getAsJsonObject("if_true");
                if ("minecraft:biome".equals(optString(cond, "type")) && cond.has("biome_is")) {
                    JsonElement bi = cond.get("biome_is");
                    JsonObject thenRun = obj.getAsJsonObject("then_run");
                    if (bi.isJsonPrimitive()) {
                        biomeBranches.put(bi.getAsString(), thenRun);
                    } else if (bi.isJsonArray()) {
                        for (JsonElement el : bi.getAsJsonArray()) {
                            biomeBranches.put(el.getAsString(), thenRun);
                        }
                    }
                }
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                collectMaterialRuleMetadata(e.getValue(), biomeBranches, emittedBlocks);
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                collectMaterialRuleMetadata(el, biomeBranches, emittedBlocks);
            }
        }
    }

    private static JsonObject findOnFloorThenRun(JsonElement node) {
        if (node == null || node.isJsonNull()) return null;
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            if ("minecraft:condition".equals(optString(obj, "type"))
                    && obj.has("if_true")
                    && obj.get("if_true").isJsonPrimitive()
                    && "minecraft:on_floor".equals(obj.get("if_true").getAsString())) {
                return obj.getAsJsonObject("then_run");
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                JsonObject found = findOnFloorThenRun(e.getValue());
                if (found != null) return found;
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                JsonObject found = findOnFloorThenRun(el);
                if (found != null) return found;
            }
        }
        return null;
    }

    private static String optString(JsonObject obj, String key) {
        if (!obj.has(key) || !obj.get(key).isJsonPrimitive()) return null;
        return obj.get(key).getAsString();
    }

    private static String readNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing required file: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        JsonElement el = JsonParser.parseString(readNoBom(path));
        if (!el.isJsonObject()) {
            fail("Expected JSON object in " + path);
        }
        return el.getAsJsonObject();
    }
}
