package com.latexcraft.v2.dim;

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
 * Data-driven MC 26.4 worldgen, 10-biome climate partition, cycle-free {@code FeatureSorter}
 * topological sort, density-function DAG, and heightmap validator for {@code latexcraft:latex_dimension}.
 *
 * <p>Scans live resources dynamically under {@code data/latexcraft/} and {@code data/minecraft/}
 * (ignoring underscore-prefixed {@code _*.json} spec/fragment files) so every invariant holds
 * identically across 6-biome baseline and full 10-biome + cave-feature + 20-structure merges.
 */
class LatexDimension10BiomeWorldgenTest {

    private static final String MOD_PREFIX = "latexcraft:";
    private static final int VANILLA_GENERATION_STEPS = 11;
    private static final Pattern NAMESPACED_ID = Pattern.compile("^[a-z0-9_.-]+:[a-z0-9_./-]+$");

    private static final Set<String> VALID_MC_26_4_HEIGHTMAPS = Set.of(
            "WORLD_SURFACE_WG",
            "WORLD_SURFACE",
            "OCEAN_FLOOR_WG",
            "OCEAN_FLOOR",
            "MOTION_BLOCKING",
            "MOTION_BLOCKING_NO_LEAVES"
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
            "latexcraft:liquid_goo_block"
    );

    private static Path resourcesRoot;
    private static Path latexDataDir;
    private static Path minecraftBlockTagsDir;

    @BeforeAll
    static void locateResources() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root containing src/main/resources/data/latexcraft");
        resourcesRoot = candidate.resolve("src/main/resources");
        latexDataDir = resourcesRoot.resolve("data/latexcraft");
        minecraftBlockTagsDir = resourcesRoot.resolve("data/minecraft/tags/block");
    }

    // -------------------------------------------------------------------------
    // 1. Dimension Biomes, Climate Partition & Zero Duplicate Parameter Points
    // -------------------------------------------------------------------------

    @Test
    void dimensionMultiNoiseBiomesResolveAndHaveNoDuplicateClimatePoints() throws IOException {
        JsonObject dim = parseJsonNoBom(latexDataDir.resolve("dimension/latex_dimension.json"));
        assertEquals("latexcraft:latex_dimension", requireString(dim, "type", "dimension/latex_dimension.json"));

        JsonObject generator = requireObject(dim, "generator", "dimension/latex_dimension.json");
        assertEquals("minecraft:noise", requireString(generator, "type", "generator"));
        assertEquals("latexcraft:latex_dimension", requireString(generator, "settings", "generator"));

        JsonObject biomeSource = requireObject(generator, "biome_source", "generator");
        assertEquals("minecraft:multi_noise", requireString(biomeSource, "type", "biome_source"));
        JsonArray entries = requireArray(biomeSource, "biomes", "biome_source");
        assertTrue(entries.size() >= 6,
                "Expected at least 6 biomes in multi_noise biome_source, found " + entries.size());

        Path biomeDir = latexDataDir.resolve("worldgen/biome");
        Set<String> diskBiomeIds = listActiveJsonStems(biomeDir);
        assertFalse(diskBiomeIds.isEmpty(), "Expected active biome JSON files under worldgen/biome/");

        List<ClimatePoint> climatePoints = new ArrayList<>();
        Map<ClimateKey, String> seenClimateKeys = new LinkedHashMap<>();
        Set<String> referencedBiomeIds = new LinkedHashSet<>();

        for (int i = 0; i < entries.size(); i++) {
            String ctx = "dimension/latex_dimension.json biomes[" + i + "]";
            JsonElement el = entries.get(i);
            assertTrue(el.isJsonObject(), ctx + ": entry must be a JSON object");
            JsonObject entry = el.getAsJsonObject();

            String biomeRef = requireString(entry, "biome", ctx);
            assertTrue(biomeRef.startsWith(MOD_PREFIX),
                    ctx + ": expected latexcraft:* biome reference, got '" + biomeRef + "'");
            String biomeId = biomeRef.substring(MOD_PREFIX.length());

            Path biomePath = biomeDir.resolve(biomeId + ".json");
            assertTrue(Files.isRegularFile(biomePath),
                    ctx + ": references missing biome JSON worldgen/biome/" + biomeId + ".json");
            JsonObject biomeJson = parseJsonNoBom(biomePath);
            assertTrue(biomeJson.has("features") && biomeJson.get("features").isJsonArray(),
                    "worldgen/biome/" + biomeId + ".json missing 'features' array");
            assertTrue(biomeJson.has("effects") && biomeJson.get("effects").isJsonObject(),
                    "worldgen/biome/" + biomeId + ".json missing 'effects' object");
            referencedBiomeIds.add(biomeId);

            JsonObject params = requireObject(entry, "parameters", ctx);
            double[] cont = parseClimateRange(ctx + " (" + biomeId + ")", "continentalness", params.get("continentalness"));
            double[] temp = parseClimateRange(ctx + " (" + biomeId + ")", "temperature", params.get("temperature"));
            double[] hum = parseClimateRange(ctx + " (" + biomeId + ")", "humidity", params.get("humidity"));
            double[] ero = parseClimateRange(ctx + " (" + biomeId + ")", "erosion", params.get("erosion"));
            double[] weird = parseClimateRange(ctx + " (" + biomeId + ")", "weirdness", params.get("weirdness"));
            double[] depth = parseClimateRange(ctx + " (" + biomeId + ")", "depth", params.get("depth"));

            assertTrue(params.has("offset") && params.get("offset").isJsonPrimitive(),
                    ctx + " (" + biomeId + "): missing numeric 'offset'");
            double offset = params.get("offset").getAsDouble();
            assertTrue(Double.isFinite(offset) && offset >= 0.0 && offset <= 1.0,
                    ctx + " (" + biomeId + "): offset out of [0.0, 1.0]: " + offset);

            ClimateKey key = ClimateKey.of(cont, temp, hum, ero, weird, depth, offset);
            String priorBiome = seenClimateKeys.putIfAbsent(key, biomeRef);
            if (priorBiome != null) {
                fail("Duplicate climate parameter point in dimension/latex_dimension.json: '"
                        + biomeRef + "' collides with '" + priorBiome + "' at " + key);
            }
            climatePoints.add(new ClimatePoint(biomeId, cont, temp, hum, ero, weird, depth, offset));
        }

        // Every active biome JSON on disk must be referenced by the dimension so no biome is orphaned.
        Set<String> orphanBiomes = new LinkedHashSet<>(diskBiomeIds);
        orphanBiomes.removeAll(referencedBiomeIds);
        assertTrue(orphanBiomes.isEmpty(),
                "Orphaned worldgen/biome/*.json files not referenced in dimension/latex_dimension.json: " + orphanBiomes);

        // Reachability proof 1: every biome must win at least one of its own climate box midpoints
        // (prevents a biome from being 100% shadowed by an overlapping entry with a smaller offset).
        Set<String> midpointReachable = new HashSet<>();
        for (ClimatePoint pt : climatePoints) {
            ClimatePoint winner = nearestBiome(
                    climatePoints,
                    pt.mid(pt.cont), pt.mid(pt.temp), pt.mid(pt.hum),
                    pt.mid(pt.ero), pt.mid(pt.weird), pt.mid(pt.depth));
            assertNotNull(winner);
            midpointReachable.add(winner.biomeId);
        }
        Set<String> shadowedBiomes = new LinkedHashSet<>(referencedBiomeIds);
        shadowedBiomes.removeAll(midpointReachable);
        assertTrue(shadowedBiomes.isEmpty(),
                "Completely shadowed/unreachable biomes at their own climate midpoints: " + shadowedBiomes);

        // Reachability proof 2: deterministic Monte Carlo over [-1, 1]^5 at surface depth=0.0
        // verifies every surface-depth biome actually spawns across climate space.
        Set<String> surfaceBiomes = new LinkedHashSet<>();
        for (ClimatePoint pt : climatePoints) {
            if (pt.depth[0] <= 0.0 && pt.depth[1] >= 0.0) {
                surfaceBiomes.add(pt.biomeId);
            }
        }
        Random rng = new Random(0x10B10BE5L);
        Map<String, Integer> surfaceHits = new LinkedHashMap<>();
        for (String b : surfaceBiomes) {
            surfaceHits.put(b, 0);
        }
        final int totalSamples = 20_000;
        for (int s = 0; s < totalSamples; s++) {
            double c = rng.nextDouble() * 2.0 - 1.0;
            double t = rng.nextDouble() * 2.0 - 1.0;
            double h = rng.nextDouble() * 2.0 - 1.0;
            double e = rng.nextDouble() * 2.0 - 1.0;
            double w = rng.nextDouble() * 2.0 - 1.0;
            ClimatePoint winner = nearestBiome(climatePoints, c, t, h, e, w, 0.0);
            assertNotNull(winner);
            surfaceHits.merge(winner.biomeId, 1, Integer::sum);
        }
        for (String sb : surfaceBiomes) {
            int count = surfaceHits.getOrDefault(sb, 0);
            assertTrue(count > 0,
                    "Surface biome '" + sb + "' received 0/" + totalSamples
                            + " Monte Carlo hits at depth=0.0 (all=" + surfaceHits + ")");
        }
    }

    // -------------------------------------------------------------------------
    // 2. Cycle-Free FeatureSorter (Kahn Topological Sort Across All 11 Steps)
    // -------------------------------------------------------------------------

    @Test
    void allBiomesFeatureStepsAreCycleFreeUnderKahnFeatureSorter() throws IOException {
        Path biomeDir = latexDataDir.resolve("worldgen/biome");
        Set<String> biomeIds = listActiveJsonStems(biomeDir);
        assertFalse(biomeIds.isEmpty(), "Expected active biome JSON files under worldgen/biome/");

        List<Map<String, Set<String>>> perStepGraphs = new ArrayList<>(VANILLA_GENERATION_STEPS);
        for (int s = 0; s < VANILLA_GENERATION_STEPS; s++) {
            perStepGraphs.add(new LinkedHashMap<>());
        }
        // Global cross-step graph mirroring net.minecraft.world.level.biome.FeatureSorter.buildFeaturesPerStep
        Map<String, Set<String>> globalFeatureSorterGraph = new LinkedHashMap<>();
        Map<String, Integer> featureStepOwner = new LinkedHashMap<>();
        Map<String, String> featureFirstBiome = new LinkedHashMap<>();

        for (String biomeId : biomeIds) {
            JsonObject biome = parseJsonNoBom(biomeDir.resolve(biomeId + ".json"));
            JsonArray steps = requireArray(biome, "features", "worldgen/biome/" + biomeId + ".json");
            assertTrue(steps.size() >= 1 && steps.size() <= VANILLA_GENERATION_STEPS,
                    "worldgen/biome/" + biomeId + ".json features step count must be in [1, "
                            + VANILLA_GENERATION_STEPS + "], got " + steps.size());

            String prevGlobalKey = null;

            for (int stepIdx = 0; stepIdx < steps.size(); stepIdx++) {
                JsonElement stepEl = steps.get(stepIdx);
                assertTrue(stepEl.isJsonArray(),
                        biomeId + ": features[" + stepIdx + "] must be an array");
                JsonArray stepFeatures = stepEl.getAsJsonArray();

                Map<String, Set<String>> stepGraph = perStepGraphs.get(stepIdx);
                Set<String> seenInBiomeStep = new HashSet<>();
                String prevInStep = null;

                for (int fIdx = 0; fIdx < stepFeatures.size(); fIdx++) {
                    JsonElement fEl = stepFeatures.get(fIdx);
                    assertTrue(fEl.isJsonPrimitive() && fEl.getAsJsonPrimitive().isString(),
                            biomeId + " step " + stepIdx + "[" + fIdx + "]: placed_feature ref must be a string");
                    String featRef = fEl.getAsString();
                    assertTrue(NAMESPACED_ID.matcher(featRef).matches(),
                            biomeId + " step " + stepIdx + ": invalid placed_feature ID '" + featRef + "'");
                    assertTrue(seenInBiomeStep.add(featRef),
                            biomeId + " step " + stepIdx + ": duplicate placed_feature '" + featRef
                                    + "' (causes immediate FeatureSorter self-cycle)");

                    Integer priorStep = featureStepOwner.putIfAbsent(featRef, stepIdx);
                    if (priorStep != null) {
                        assertEquals(priorStep.intValue(), stepIdx,
                                "Placed feature '" + featRef + "' placed in conflicting generation steps: step "
                                        + priorStep + " (e.g. " + featureFirstBiome.get(featRef)
                                        + ") vs step " + stepIdx + " (" + biomeId + ")");
                    } else {
                        featureFirstBiome.put(featRef, biomeId);
                    }

                    // Per-step Kahn edge
                    stepGraph.computeIfAbsent(featRef, k -> new LinkedHashSet<>());
                    if (prevInStep != null) {
                        stepGraph.get(prevInStep).add(featRef);
                    }
                    prevInStep = featRef;

                    // Global cross-step FeatureSorter edge
                    String globalKey = "step" + stepIdx + ":" + featRef;
                    globalFeatureSorterGraph.computeIfAbsent(globalKey, k -> new LinkedHashSet<>());
                    if (prevGlobalKey != null) {
                        globalFeatureSorterGraph.get(prevGlobalKey).add(globalKey);
                    }
                    prevGlobalKey = globalKey;
                }
            }
        }

        // Kahn topological sort on EVERY generation step 0..10
        for (int stepIdx = 0; stepIdx < VANILLA_GENERATION_STEPS; stepIdx++) {
            Map<String, Set<String>> graph = perStepGraphs.get(stepIdx);
            List<String> cycleNodes = findKahnCycleNodes(graph);
            assertTrue(cycleNodes.isEmpty(),
                    "FeatureSorter cycle detected in generation step " + stepIdx
                            + " (Kahn topological sort stuck on nodes): " + cycleNodes);
        }

        // Kahn topological sort on full cross-step FeatureSorter graph
        List<String> globalCycleNodes = findKahnCycleNodes(globalFeatureSorterGraph);
        assertTrue(globalCycleNodes.isEmpty(),
                "Cross-step FeatureSorter cycle detected across biome feature lists: " + globalCycleNodes);
    }

    @Test
    void kahnTopologicalSortRejectsSyntheticFeatureCyclesAndAcceptsValidDags() {
        // Direct 2-node swap cycle: A -> B, B -> A
        Map<String, Set<String>> swapCycle = new LinkedHashMap<>();
        swapCycle.put("latexcraft:a", Set.of("latexcraft:b"));
        swapCycle.put("latexcraft:b", Set.of("latexcraft:a"));
        List<String> swapStuck = findKahnCycleNodes(swapCycle);
        assertEquals(Set.of("latexcraft:a", "latexcraft:b"), Set.copyOf(swapStuck));

        // 3-node cycle with lead-in node: root -> A -> B -> C -> A
        Map<String, Set<String>> triCycle = new LinkedHashMap<>();
        triCycle.put("latexcraft:root", Set.of("latexcraft:a"));
        triCycle.put("latexcraft:a", Set.of("latexcraft:b"));
        triCycle.put("latexcraft:b", Set.of("latexcraft:c"));
        triCycle.put("latexcraft:c", Set.of("latexcraft:a"));
        List<String> triStuck = findKahnCycleNodes(triCycle);
        assertEquals(Set.of("latexcraft:a", "latexcraft:b", "latexcraft:c"), Set.copyOf(triStuck));

        // Valid diamond DAG: A -> {B, C} -> D
        Map<String, Set<String>> validDag = new LinkedHashMap<>();
        validDag.put("latexcraft:a", Set.of("latexcraft:b", "latexcraft:c"));
        validDag.put("latexcraft:b", Set.of("latexcraft:d"));
        validDag.put("latexcraft:c", Set.of("latexcraft:d"));
        validDag.put("latexcraft:d", Set.of());
        assertTrue(findKahnCycleNodes(validDag).isEmpty());
    }

    // -------------------------------------------------------------------------
    // 3. Placed Features -> Configured Features & MC 26.4 Inline Codecs (Zero "config" Wrappers)
    // -------------------------------------------------------------------------

    @Test
    void allBiomePlacedFeaturesExistAndPointToMc264InlineCodecFeatures() throws IOException {
        Path biomeDir = latexDataDir.resolve("worldgen/biome");
        Path placedDir = latexDataDir.resolve("worldgen/placed_feature");
        Path featureDir = latexDataDir.resolve("worldgen/feature");

        Set<String> biomeReferencedPlaced = new LinkedHashSet<>();
        for (String biomeId : listActiveJsonStems(biomeDir)) {
            JsonObject biome = parseJsonNoBom(biomeDir.resolve(biomeId + ".json"));
            JsonArray steps = requireArray(biome, "features", "worldgen/biome/" + biomeId + ".json");
            for (int stepIdx = 0; stepIdx < steps.size(); stepIdx++) {
                for (JsonElement fEl : steps.get(stepIdx).getAsJsonArray()) {
                    String featRef = fEl.getAsString();
                    if (featRef.startsWith(MOD_PREFIX)) {
                        String stem = featRef.substring(MOD_PREFIX.length());
                        Path placedPath = placedDir.resolve(stem + ".json");
                        assertTrue(Files.isRegularFile(placedPath),
                                "Biome '" + biomeId + "' step " + stepIdx
                                        + " references missing placed_feature: " + featRef);
                        biomeReferencedPlaced.add(stem);
                    }
                }
            }
        }
        assertFalse(biomeReferencedPlaced.isEmpty(), "Expected biomes to reference at least one placed_feature");

        // Validate EVERY active placed_feature/*.json on disk (covers both wired and newly-added p3w_* features)
        Set<String> allPlacedStems = listActiveJsonStems(placedDir);
        assertFalse(allPlacedStems.isEmpty(), "Expected active placed_feature JSON files");
        for (String placedStem : allPlacedStems) {
            String ctx = "worldgen/placed_feature/" + placedStem + ".json";
            JsonObject placed = parseJsonNoBom(placedDir.resolve(placedStem + ".json"));
            assertFalse(placed.has("config"), ctx + ": unexpected legacy 'config' wrapper on placed_feature");

            JsonElement featureEl = placed.get("feature");
            assertNotNull(featureEl, ctx + ": missing 'feature' target");
            if (featureEl.isJsonPrimitive() && featureEl.getAsJsonPrimitive().isString()) {
                String targetRef = featureEl.getAsString();
                assertTrue(NAMESPACED_ID.matcher(targetRef).matches(),
                        ctx + ": invalid feature reference '" + targetRef + "'");
                if (targetRef.startsWith(MOD_PREFIX)) {
                    String targetStem = targetRef.substring(MOD_PREFIX.length());
                    Path featurePath = featureDir.resolve(targetStem + ".json");
                    assertTrue(Files.isRegularFile(featurePath),
                            ctx + ": points to missing worldgen/feature/" + targetStem + ".json");
                }
            } else if (featureEl.isJsonObject()) {
                validateInlineConfiguredFeature(featureEl.getAsJsonObject(), ctx + ".feature");
            } else {
                fail(ctx + ": 'feature' must be a namespaced string ID or inline configured feature object");
            }

            JsonArray placement = requireArray(placed, "placement", ctx);
            for (int i = 0; i < placement.size(); i++) {
                String pCtx = ctx + ".placement[" + i + "]";
                JsonElement pEl = placement.get(i);
                assertTrue(pEl.isJsonObject(), pCtx + ": placement modifier must be a JSON object");
                JsonObject mod = pEl.getAsJsonObject();
                String pType = requireString(mod, "type", pCtx);
                assertTrue(NAMESPACED_ID.matcher(pType).matches(),
                        pCtx + ": invalid placement modifier type '" + pType + "'");
                if (mod.has("heightmap")) {
                    String hm = requireString(mod, "heightmap", pCtx);
                    assertTrue(VALID_MC_26_4_HEIGHTMAPS.contains(hm),
                            pCtx + ": invalid MC 26.4 Heightmap.Types '" + hm + "'");
                }
            }
        }

        // Validate EVERY active worldgen/feature/*.json on disk uses MC 26.4 inline codecs (ZERO legacy "config" wrappers)
        Set<String> allFeatureStems = listActiveJsonStems(featureDir);
        assertFalse(allFeatureStems.isEmpty(), "Expected active worldgen/feature JSON files");
        for (String featStem : allFeatureStems) {
            String ctx = "worldgen/feature/" + featStem + ".json";
            JsonObject feat = parseJsonNoBom(featureDir.resolve(featStem + ".json"));
            validateInlineConfiguredFeature(feat, ctx);
        }
    }

    // -------------------------------------------------------------------------
    // 4. Noise Settings & Density Function Resolution + Acyclicity + Spline Monotonicity
    // -------------------------------------------------------------------------

    @Test
    void noiseSettingsAndDensityFunctionsResolveCleanlyWithZeroCycles() throws IOException {
        JsonObject ns = parseJsonNoBom(latexDataDir.resolve("worldgen/noise_settings/latex_dimension.json"));
        Path dfDir = latexDataDir.resolve("worldgen/density_function");
        Path noiseDir = latexDataDir.resolve("worldgen/noise");
        Path matRuleDir = latexDataDir.resolve("worldgen/material_rule");

        // Validate noise_settings material_rule target exists
        String matRuleRef = requireString(ns, "material_rule", "noise_settings/latex_dimension.json");
        if (matRuleRef.startsWith(MOD_PREFIX)) {
            String mrStem = matRuleRef.substring(MOD_PREFIX.length());
            assertTrue(Files.isRegularFile(matRuleDir.resolve(mrStem + ".json")),
                    "noise_settings/latex_dimension.json references missing material_rule: " + matRuleRef);
        }

        Set<String> existingDfs = listActiveJsonStems(dfDir);
        assertFalse(existingDfs.isEmpty(), "Expected active density_function JSON files");

        // Collect all density_function & noise refs from noise_settings
        Set<String> nsDfRefs = new LinkedHashSet<>();
        Set<String> nsNoiseRefs = new LinkedHashSet<>();
        JsonObject router = requireObject(ns, "noise_router", "noise_settings/latex_dimension.json");
        collectDensityAndNoiseRefs(router, null, nsDfRefs, nsNoiseRefs);
        validateDensityFunctionAst(router, "noise_settings.noise_router");

        if (ns.has("aquifers")) {
            collectDensityAndNoiseRefs(ns.get("aquifers"), null, nsDfRefs, nsNoiseRefs);
            validateDensityFunctionAst(ns.get("aquifers"), "noise_settings.aquifers");
        }
        if (ns.has("debug_functions")) {
            collectDensityAndNoiseRefs(ns.get("debug_functions"), null, nsDfRefs, nsNoiseRefs);
        }
        if (ns.has("spawn_target") && ns.get("spawn_target").isJsonArray()) {
            for (JsonElement stEl : ns.getAsJsonArray("spawn_target")) {
                if (stEl.isJsonObject()) {
                    for (String key : stEl.getAsJsonObject().keySet()) {
                        if (key.startsWith(MOD_PREFIX)) {
                            nsDfRefs.add(key);
                        }
                    }
                }
            }
        }

        assertFalse(nsDfRefs.isEmpty(), "Expected noise_settings to reference at least one latexcraft density_function");
        for (String ref : nsDfRefs) {
            String stem = ref.substring(MOD_PREFIX.length());
            assertTrue(existingDfs.contains(stem),
                    "noise_settings/latex_dimension.json references missing density_function: " + ref);
        }
        for (String nRef : nsNoiseRefs) {
            String stem = nRef.substring(MOD_PREFIX.length());
            assertTrue(Files.isRegularFile(noiseDir.resolve(stem + ".json")),
                    "noise_settings/latex_dimension.json references missing worldgen/noise/" + stem + ".json");
        }

        // Parse every active density_function/*.json, resolve all references, validate AST, and build DAG
        Map<String, Set<String>> dfGraph = new LinkedHashMap<>();
        for (String stem : existingDfs) {
            String ctx = "worldgen/density_function/" + stem + ".json";
            JsonObject df = parseJsonNoBom(dfDir.resolve(stem + ".json"));
            validateDensityFunctionAst(df, ctx);

            Set<String> childDfRefs = new LinkedHashSet<>();
            Set<String> childNoiseRefs = new LinkedHashSet<>();
            collectDensityAndNoiseRefs(df, null, childDfRefs, childNoiseRefs);

            Set<String> deps = new LinkedHashSet<>();
            for (String ref : childDfRefs) {
                String depStem = ref.substring(MOD_PREFIX.length());
                assertTrue(existingDfs.contains(depStem),
                        ctx + " references missing density_function: " + ref);
                deps.add(depStem);
            }
            for (String nRef : childNoiseRefs) {
                String noiseStem = nRef.substring(MOD_PREFIX.length());
                assertTrue(Files.isRegularFile(noiseDir.resolve(noiseStem + ".json")),
                        ctx + " references missing worldgen/noise/" + noiseStem + ".json");
            }
            dfGraph.put(stem, deps);
        }

        // Kahn topological sort across the entire density_function DAG -> 0 cycles!
        List<String> cycleDfs = findKahnCycleNodes(dfGraph);
        assertTrue(cycleDfs.isEmpty(),
                "Cycle detected in density_function dependency graph (Kahn sort stuck on): " + cycleDfs);
    }

    // -------------------------------------------------------------------------
    // 5. Heightmap Envelope, Terrain Motion-Blocking Tag & Structure Heightmaps
    // -------------------------------------------------------------------------

    @Test
    void heightmapEnvelopeTerrainBlocksAndStructureHeightmapsAreCoherent() throws IOException {
        JsonObject dimType = parseJsonNoBom(latexDataDir.resolve("dimension_type/latex_dimension.json"));
        JsonObject ns = parseJsonNoBom(latexDataDir.resolve("worldgen/noise_settings/latex_dimension.json"));
        JsonObject noise = requireObject(ns, "noise", "noise_settings/latex_dimension.json");

        int dimMinY = dimType.get("min_y").getAsInt();
        int dimHeight = dimType.get("height").getAsInt();
        int logicalHeight = dimType.get("logical_height").getAsInt();
        int noiseMinY = noise.get("min_y").getAsInt();
        int noiseHeight = noise.get("height").getAsInt();
        int seaLevel = ns.get("sea_level").getAsInt();

        assertEquals(dimMinY, noiseMinY, "dimension_type min_y must match noise_settings noise.min_y");
        assertEquals(dimHeight, noiseHeight, "dimension_type height must match noise_settings noise.height");
        assertEquals(-64, dimMinY, "V3 cavern vertical envelope: min_y must be -64");
        assertEquals(384, dimHeight, "V3 cavern vertical envelope: height must be 384 (-64..320)");
        assertTrue(logicalHeight > 0 && logicalHeight <= dimHeight,
                "logical_height must lie in (0, height], got " + logicalHeight);
        assertTrue(seaLevel > dimMinY && seaLevel < dimMinY + dimHeight,
                "sea_level must lie strictly within [min_y, min_y + height), got " + seaLevel);

        // Validate MC 26.4 heightmap tag data/minecraft/tags/block/blocks_motion_no_leaves.json
        Path bmnlPath = minecraftBlockTagsDir.resolve("blocks_motion_no_leaves.json");
        JsonObject bmnl = parseJsonNoBom(bmnlPath);
        assertTrue(bmnl.has("replace") && !bmnl.get("replace").getAsBoolean(),
                "blocks_motion_no_leaves.json must set \"replace\": false");
        Set<String> motionBlockingBlocks = new LinkedHashSet<>();
        for (JsonElement el : requireArray(bmnl, "values", "blocks_motion_no_leaves.json")) {
            String id = el.getAsString();
            assertTrue(motionBlockingBlocks.add(id),
                    "Duplicate entry in blocks_motion_no_leaves.json: " + id);
        }
        assertFalse(motionBlockingBlocks.isEmpty(), "blocks_motion_no_leaves.json must not be empty");

        // Every non-fluid latexcraft:* terrain block emitted by material_rule/latex_dimension.json
        // MUST be in #minecraft:blocks_motion_no_leaves so OCEAN_FLOOR & MOTION_BLOCKING_NO_LEAVES detect it.
        JsonObject matRule = parseJsonNoBom(latexDataDir.resolve("worldgen/material_rule/latex_dimension.json"));
        Set<String> materialBlocks = new LinkedHashSet<>();
        collectMaterialResultStates(matRule, materialBlocks);
        assertFalse(materialBlocks.isEmpty(), "material_rule/latex_dimension.json must emit at least one block");
        for (String blk : materialBlocks) {
            if (blk.startsWith(MOD_PREFIX) && !isFluidBlock(blk)) {
                assertTrue(motionBlockingBlocks.contains(blk),
                        "Terrain block '" + blk + "' used in material_rule/latex_dimension.json is missing from "
                                + "data/minecraft/tags/block/blocks_motion_no_leaves.json (breaks OCEAN_FLOOR heightmap!)");
            }
        }

        // Every heightmap-placed feature checking downward soil blocks [0, -1, 0] must only expect
        // non-fluid solid latexcraft:* blocks that are backed by blocks_motion_no_leaves.json.
        Path placedDir = latexDataDir.resolve("worldgen/placed_feature");
        for (String stem : listActiveJsonStems(placedDir)) {
            JsonObject placed = parseJsonNoBom(placedDir.resolve(stem + ".json"));
            JsonArray placement = requireArray(placed, "placement", "placed_feature/" + stem + ".json");
            boolean usesHeightmap = false;
            for (JsonElement el : placement) {
                if (el.isJsonObject() && "minecraft:heightmap".equals(getOptString(el.getAsJsonObject(), "type"))) {
                    usesHeightmap = true;
                    break;
                }
            }
            if (!usesHeightmap) {
                continue;
            }
            Set<String> soilBlocks = new LinkedHashSet<>();
            collectDownwardMatchingBlocks(placement, soilBlocks);
            for (String blk : soilBlocks) {
                if (blk.startsWith(MOD_PREFIX) && !isFluidBlock(blk)) {
                    assertTrue(motionBlockingBlocks.contains(blk),
                            "Heightmap-placed feature '" + stem + "' requires ground block '" + blk
                                    + "' missing from blocks_motion_no_leaves.json");
                }
            }
        }

        // Every active structure JSON must declare valid MC 26.4 Heightmap.Types & sane start_height bounds
        Path structureDir = latexDataDir.resolve("worldgen/structure");
        if (Files.isDirectory(structureDir)) {
            for (String stem : listActiveJsonStems(structureDir)) {
                String ctx = "worldgen/structure/" + stem + ".json";
                JsonObject struct = parseJsonNoBom(structureDir.resolve(stem + ".json"));
                if (struct.has("project_start_to_heightmap")) {
                    String hm = requireString(struct, "project_start_to_heightmap", ctx);
                    assertTrue(VALID_MC_26_4_HEIGHTMAPS.contains(hm),
                            ctx + ": invalid project_start_to_heightmap '" + hm + "'");
                }
                if (struct.has("start_height") && struct.get("start_height").isJsonObject()) {
                    JsonObject sh = struct.getAsJsonObject("start_height");
                    if (sh.has("absolute") && sh.get("absolute").isJsonPrimitive()) {
                        int absY = sh.get("absolute").getAsInt();
                        // Relative offsets when project_start_to_heightmap is set can be negative (e.g. -3..-8 skirts)
                        assertTrue(absY >= -32 && absY < dimMinY + dimHeight,
                                ctx + ": start_height.absolute out of safe range [-32, "
                                        + (dimMinY + dimHeight) + "): " + absY);
                    } else if ("minecraft:uniform".equals(getOptString(sh, "type"))) {
                        JsonObject minObj = requireObject(sh, "min_inclusive", ctx + ".start_height");
                        JsonObject maxObj = requireObject(sh, "max_inclusive", ctx + ".start_height");
                        if (minObj.has("absolute") && maxObj.has("absolute")) {
                            int minY = minObj.get("absolute").getAsInt();
                            int maxY = maxObj.get("absolute").getAsInt();
                            assertTrue(minY <= maxY,
                                    ctx + ": uniform start_height min_inclusive (" + minY
                                            + ") > max_inclusive (" + maxY + ")");
                            assertTrue(minY >= dimMinY && maxY < dimMinY + dimHeight,
                                    ctx + ": uniform start_height [" + minY + ", " + maxY
                                            + "] outside dimension envelope [" + dimMinY + ", "
                                            + (dimMinY + dimHeight) + ")");
                        }
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    /**
     * Runs Kahn's topological sort over a directed adjacency map ({@code u -> {v...}}) and returns
     * all nodes that remain with positive in-degree (empty iff the graph is a DAG with zero cycles).
     */
    static List<String> findKahnCycleNodes(Map<String, Set<String>> graph) {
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

        ArrayDeque<String> queue = new ArrayDeque<>();
        for (Map.Entry<String, Integer> e : inDegree.entrySet()) {
            if (e.getValue() == 0) {
                queue.add(e.getKey());
            }
        }

        int visited = 0;
        while (!queue.isEmpty()) {
            String cur = queue.poll();
            visited++;
            for (String next : graph.getOrDefault(cur, Set.of())) {
                int remaining = inDegree.merge(next, -1, Integer::sum);
                if (remaining == 0) {
                    queue.add(next);
                }
            }
        }

        if (visited == inDegree.size()) {
            return List.of();
        }
        List<String> stuck = new ArrayList<>();
        for (Map.Entry<String, Integer> e : inDegree.entrySet()) {
            if (e.getValue() > 0) {
                stuck.add(e.getKey());
            }
        }
        return stuck;
    }

    private static void validateInlineConfiguredFeature(JsonObject feat, String ctx) {
        String type = requireString(feat, "type", ctx);
        assertTrue(NAMESPACED_ID.matcher(type).matches(),
                ctx + ": invalid configured_feature type '" + type + "'");
        assertFalse(feat.has("config"),
                ctx + ": legacy MC 1.21.1 '\"config\": {...}' wrapper detected — MC 26.4 requires inline feature codecs");
        // Recursively check nested inline configured/placed features (e.g. random_patch, random_selector)
        scanNestedFeaturesForLegacyConfig(feat, ctx);
    }

    private static void scanNestedFeaturesForLegacyConfig(JsonElement node, String ctx) {
        if (node == null || node.isJsonNull()) {
            return;
        }
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                String k = e.getKey();
                JsonElement v = e.getValue();
                if (("feature".equals(k) || "default".equals(k)) && v.isJsonObject()) {
                    JsonObject child = v.getAsJsonObject();
                    // Could be an inline PlacedFeature ({feature, placement}) or inline ConfiguredFeature ({type, ...})
                    if (child.has("type")) {
                        validateInlineConfiguredFeature(child, ctx + "." + k);
                    } else if (child.has("feature") && child.get("feature").isJsonObject()) {
                        validateInlineConfiguredFeature(child.getAsJsonObject("feature"), ctx + "." + k + ".feature");
                    }
                    assertFalse(child.has("config"),
                            ctx + "." + k + ": legacy '\"config\": {...}' wrapper detected");
                } else {
                    scanNestedFeaturesForLegacyConfig(v, ctx + "." + k);
                }
            }
        } else if (node.isJsonArray()) {
            JsonArray arr = node.getAsJsonArray();
            for (int i = 0; i < arr.size(); i++) {
                scanNestedFeaturesForLegacyConfig(arr.get(i), ctx + "[" + i + "]");
            }
        }
    }

    private static void collectDensityAndNoiseRefs(
            JsonElement node,
            String parentKey,
            Set<String> dfRefsOut,
            Set<String> noiseRefsOut
    ) {
        if (node == null || node.isJsonNull()) {
            return;
        }
        if (node.isJsonPrimitive() && node.getAsJsonPrimitive().isString()) {
            String s = node.getAsString();
            if (s.startsWith(MOD_PREFIX)) {
                if ("noise".equals(parentKey)) {
                    noiseRefsOut.add(s);
                } else {
                    dfRefsOut.add(s);
                }
            }
        } else if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            String nodeType = getOptString(obj, "type");
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                String k = e.getKey();
                if ("type".equals(k) || "label".equals(k) || "axis".equals(k) || "mode".equals(k)) {
                    continue;
                }
                String childKey = ("noise".equals(k) && nodeType != null && NOISE_SAMPLING_DENSITY_TYPES.contains(nodeType))
                        ? "noise"
                        : k;
                collectDensityAndNoiseRefs(e.getValue(), childKey, dfRefsOut, noiseRefsOut);
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                collectDensityAndNoiseRefs(el, parentKey, dfRefsOut, noiseRefsOut);
            }
        }
    }

    private static void validateDensityFunctionAst(JsonElement node, String ctx) {
        if (node == null || node.isJsonNull()) {
            return;
        }
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            String type = getOptString(obj, "type");
            if ("minecraft:spline".equals(type)) {
                JsonObject spline = requireObject(obj, "spline", ctx);
                validateCubicSpline(spline, ctx + ".spline");
            } else if ("minecraft:clamp".equals(type)) {
                assertTrue(obj.has("min") && obj.has("max"), ctx + ": clamp missing 'min'/'max'");
                double min = obj.get("min").getAsDouble();
                double max = obj.get("max").getAsDouble();
                assertTrue(Double.isFinite(min) && Double.isFinite(max) && min <= max,
                        ctx + ": invalid clamp bounds [" + min + ", " + max + "]");
            } else if ("minecraft:gradient".equals(type)) {
                assertTrue(obj.has("from_coordinate") && obj.has("to_coordinate")
                                && obj.has("from_value") && obj.has("to_value"),
                        ctx + ": gradient missing required numeric fields");
                double fromCoord = obj.get("from_coordinate").getAsDouble();
                double toCoord = obj.get("to_coordinate").getAsDouble();
                double fromVal = obj.get("from_value").getAsDouble();
                double toVal = obj.get("to_value").getAsDouble();
                assertTrue(Double.isFinite(fromCoord) && Double.isFinite(toCoord)
                                && Double.isFinite(fromVal) && Double.isFinite(toVal),
                        ctx + ": non-finite gradient parameters");
                assertTrue(fromCoord != toCoord,
                        ctx + ": gradient from_coordinate == to_coordinate (" + fromCoord + ")");
            } else if ("minecraft:y_clamped_gradient".equals(type)) {
                assertTrue(obj.has("from_y") && obj.has("to_y")
                                && obj.has("from_value") && obj.has("to_value"),
                        ctx + ": y_clamped_gradient missing required numeric fields");
                double fromY = obj.get("from_y").getAsDouble();
                double toY = obj.get("to_y").getAsDouble();
                double fromVal = obj.get("from_value").getAsDouble();
                double toVal = obj.get("to_value").getAsDouble();
                assertTrue(Double.isFinite(fromY) && Double.isFinite(toY)
                                && Double.isFinite(fromVal) && Double.isFinite(toVal),
                        ctx + ": non-finite y_clamped_gradient parameters");
                assertTrue(fromY != toY,
                        ctx + ": y_clamped_gradient from_y == to_y (" + fromY + ")");
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                validateDensityFunctionAst(e.getValue(), ctx + "." + e.getKey());
            }
        } else if (node.isJsonArray()) {
            JsonArray arr = node.getAsJsonArray();
            for (int i = 0; i < arr.size(); i++) {
                validateDensityFunctionAst(arr.get(i), ctx + "[" + i + "]");
            }
        }
    }

    private static void validateCubicSpline(JsonObject spline, String ctx) {
        assertTrue(spline.has("coordinate"), ctx + ": spline missing 'coordinate'");
        JsonArray points = requireArray(spline, "points", ctx);
        assertFalse(points.isEmpty(), ctx + ": spline 'points' must not be empty");
        double prevLoc = Double.NEGATIVE_INFINITY;
        for (int i = 0; i < points.size(); i++) {
            String pCtx = ctx + ".points[" + i + "]";
            JsonObject pt = points.get(i).getAsJsonObject();
            double loc = pt.get("location").getAsDouble();
            double deriv = pt.get("derivative").getAsDouble();
            assertTrue(Double.isFinite(loc), pCtx + ": non-finite spline location");
            assertTrue(Double.isFinite(deriv), pCtx + ": non-finite spline derivative");
            assertTrue(loc > prevLoc,
                    pCtx + ": spline locations must be strictly increasing (" + loc + " <= " + prevLoc + ")");
            prevLoc = loc;

            JsonElement val = pt.get("value");
            assertNotNull(val, pCtx + ": missing spline point 'value'");
            if (val.isJsonPrimitive()) {
                assertTrue(Double.isFinite(val.getAsDouble()), pCtx + ": non-finite spline value");
            } else if (val.isJsonObject()) {
                validateCubicSpline(val.getAsJsonObject(), pCtx + ".value");
            } else {
                fail(pCtx + ": spline value must be numeric or nested spline object");
            }
        }
    }

    private static void collectMaterialResultStates(JsonElement node, Set<String> out) {
        if (node == null || node.isJsonNull()) {
            return;
        }
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            if (obj.has("result_state")) {
                JsonElement rs = obj.get("result_state");
                if (rs.isJsonPrimitive() && rs.getAsJsonPrimitive().isString()) {
                    out.add(rs.getAsString());
                } else if (rs.isJsonObject() && rs.getAsJsonObject().has("Name")) {
                    out.add(rs.getAsJsonObject().get("Name").getAsString());
                }
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                collectMaterialResultStates(e.getValue(), out);
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                collectMaterialResultStates(el, out);
            }
        }
    }

    private static void collectDownwardMatchingBlocks(JsonElement node, Set<String> out) {
        if (node == null || node.isJsonNull()) {
            return;
        }
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            if ("minecraft:matching_blocks".equals(getOptString(obj, "type"))
                    && isDownwardOneOffset(obj.get("offset"))
                    && obj.has("blocks")) {
                JsonElement blocksEl = obj.get("blocks");
                if (blocksEl.isJsonPrimitive() && blocksEl.getAsJsonPrimitive().isString()) {
                    out.add(blocksEl.getAsString());
                } else if (blocksEl.isJsonArray()) {
                    for (JsonElement b : blocksEl.getAsJsonArray()) {
                        if (b.isJsonPrimitive() && b.getAsJsonPrimitive().isString()) {
                            out.add(b.getAsString());
                        }
                    }
                }
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                collectDownwardMatchingBlocks(e.getValue(), out);
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                collectDownwardMatchingBlocks(el, out);
            }
        }
    }

    private static boolean isDownwardOneOffset(JsonElement el) {
        if (el == null || !el.isJsonArray()) {
            return false;
        }
        JsonArray arr = el.getAsJsonArray();
        return arr.size() == 3
                && arr.get(0).getAsInt() == 0
                && arr.get(1).getAsInt() == -1
                && arr.get(2).getAsInt() == 0;
    }

    private static boolean isFluidBlock(String blockId) {
        if (KNOWN_FLUID_BLOCKS.contains(blockId)) {
            return true;
        }
        String lower = blockId.toLowerCase(Locale.ROOT);
        return lower.contains(":liquid_") || lower.contains("_liquid_");
    }

    private static double[] parseClimateRange(String ctx, String axis, JsonElement el) {
        assertNotNull(el, ctx + ": missing multi_noise axis '" + axis + "'");
        double min;
        double max;
        if (el.isJsonPrimitive()) {
            min = el.getAsDouble();
            max = min;
        } else {
            assertTrue(el.isJsonArray(), ctx + ": axis '" + axis + "' must be number or [min, max]");
            JsonArray arr = el.getAsJsonArray();
            assertEquals(2, arr.size(), ctx + ": axis '" + axis + "' array must have length 2");
            min = arr.get(0).getAsDouble();
            max = arr.get(1).getAsDouble();
        }
        assertTrue(Double.isFinite(min) && Double.isFinite(max),
                ctx + ": non-finite climate bounds on '" + axis + "'");
        assertTrue(min <= max,
                ctx + ": inverted climate bounds on '" + axis + "': [" + min + ", " + max + "]");
        assertTrue(min >= -2.0 && max <= 2.0,
                ctx + ": climate bounds out of [-2.0, 2.0] on '" + axis + "': [" + min + ", " + max + "]");
        return new double[]{normalizeZero(min), normalizeZero(max)};
    }

    private static double normalizeZero(double v) {
        return v == 0.0 ? 0.0 : v;
    }

    private static ClimatePoint nearestBiome(
            List<ClimatePoint> points,
            double c, double t, double h, double e, double w, double d
    ) {
        ClimatePoint best = null;
        double bestDistSq = Double.POSITIVE_INFINITY;
        for (ClimatePoint pt : points) {
            double distSq = pt.distanceSquared(c, t, h, e, w, d);
            if (distSq < bestDistSq) {
                bestDistSq = distSq;
                best = pt;
            }
        }
        return best;
    }

    private record ClimateKey(
            long cMin, long cMax,
            long tMin, long tMax,
            long hMin, long hMax,
            long eMin, long eMax,
            long wMin, long wMax,
            long dMin, long dMax,
            long offset
    ) {
        static ClimateKey of(
                double[] cont, double[] temp, double[] hum,
                double[] ero, double[] weird, double[] depth, double offset
        ) {
            return new ClimateKey(
                    quantize(cont[0]), quantize(cont[1]),
                    quantize(temp[0]), quantize(temp[1]),
                    quantize(hum[0]), quantize(hum[1]),
                    quantize(ero[0]), quantize(ero[1]),
                    quantize(weird[0]), quantize(weird[1]),
                    quantize(depth[0]), quantize(depth[1]),
                    quantize(offset)
            );
        }

        private static long quantize(double v) {
            return Math.round(normalizeZero(v) * 10_000.0);
        }
    }

    private record ClimatePoint(
            String biomeId,
            double[] cont,
            double[] temp,
            double[] hum,
            double[] ero,
            double[] weird,
            double[] depth,
            double offset
    ) {
        double mid(double[] range) {
            return (range[0] + range[1]) * 0.5;
        }

        double distanceSquared(double c, double t, double h, double e, double w, double d) {
            double dc = axisDist(c, cont);
            double dt = axisDist(t, temp);
            double dh = axisDist(h, hum);
            double de = axisDist(e, ero);
            double dw = axisDist(w, weird);
            double dd = axisDist(d, depth);
            return dc * dc + dt * dt + dh * dh + de * de + dw * dw + dd * dd + offset * offset;
        }

        private static double axisDist(double v, double[] range) {
            if (v < range[0]) {
                return range[0] - v;
            }
            if (v > range[1]) {
                return v - range[1];
            }
            return 0.0;
        }
    }

    private static Set<String> listActiveJsonStems(Path dir) throws IOException {
        assertTrue(Files.isDirectory(dir), "Missing directory: " + dir);
        Set<String> stems = new LinkedHashSet<>();
        try (Stream<Path> stream = Files.walk(dir)) {
            stream.filter(Files::isRegularFile)
                    .map(p -> dir.relativize(p).toString().replace('\\', '/'))
                    .filter(rel -> rel.endsWith(".json") && !hasUnderscoreSegment(rel))
                    .sorted()
                    .forEach(rel -> stems.add(rel.substring(0, rel.length() - 5)));
        }
        return stems;
    }

    private static boolean hasUnderscoreSegment(String relPath) {
        for (String segment : relPath.split("/")) {
            if (segment.startsWith("_")) {
                return true;
            }
        }
        return false;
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
        assertTrue(el.isJsonObject(), "Expected root JSON object in: " + path);
        return el.getAsJsonObject();
    }

    private static String requireString(JsonObject obj, String key, String ctx) {
        assertTrue(obj.has(key) && obj.get(key).isJsonPrimitive() && obj.get(key).getAsJsonPrimitive().isString(),
                ctx + ": missing string field '" + key + "'");
        String value = obj.get(key).getAsString();
        assertFalse(value.isBlank(), ctx + ": blank string field '" + key + "'");
        return value;
    }

    private static String getOptString(JsonObject obj, String key) {
        if (obj.has(key) && obj.get(key).isJsonPrimitive() && obj.get(key).getAsJsonPrimitive().isString()) {
            return obj.get(key).getAsString();
        }
        return null;
    }

    private static JsonObject requireObject(JsonObject obj, String key, String ctx) {
        assertTrue(obj.has(key) && obj.get(key).isJsonObject(),
                ctx + ": missing object field '" + key + "'");
        return obj.getAsJsonObject(key);
    }

    private static JsonArray requireArray(JsonObject obj, String key, String ctx) {
        assertTrue(obj.has(key) && obj.get(key).isJsonArray(),
                ctx + ": missing array field '" + key + "'");
        return obj.getAsJsonArray(key);
    }
}
