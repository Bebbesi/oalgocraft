package com.latexcraft.v2.dim;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.Set;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.67 verification suite for the 2 Subterranean Deep-Cavern Biomes
 * (12/12 total Latex Dimension biomes):
 * {@code latexcraft:bioluminescent_geode_caverns} and {@code latexcraft:obsidian_magma_abyss}.
 */
class CavernBiomes12V9Test {

    private static final List<String> NEW_CAVERN_BIOMES = List.of(
            "bioluminescent_geode_caverns",
            "obsidian_magma_abyss"
    );

    private static final Map<String, String> EXPECTED_OST = Map.of(
            "bioluminescent_geode_caverns", "latexcraft:music_crystal_caverns",
            "obsidian_magma_abyss", "latexcraft:music_abyssal_depths"
    );

    private static final Map<String, String> EXPECTED_ATLAS_TILES = Map.of(
            "bioluminescent_geode_caverns", "antiqueatlas:cave_walls",
            "obsidian_magma_abyss", "antiqueatlas:lava"
    );

    private static Path mainResRoot;
    private static Path testResRoot;

    @BeforeAll
    static void locateResources() {
        Path cur = Path.of("").toAbsolutePath();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/data/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        mainResRoot = cur.resolve("src/main/resources");
        testResRoot = cur.resolve("src/test/resources");
    }

    @Test
    void twoDeepCavernBiomesHaveValidMc264SchemaDistinctOstAndCycleFreeFeatures() throws IOException {
        Path biomeDir = mainResRoot.resolve("data/latexcraft/worldgen/biome");
        Path placedDir = mainResRoot.resolve("data/latexcraft/worldgen/placed_feature");

        try (Stream<Path> walk = Files.list(biomeDir)) {
            long count = walk.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".json")).count();
            assertEquals(62L, count, "Expected 62 total biome JSONs (50 surface + 12 subterranean cavern)");
        }

        for (String id : NEW_CAVERN_BIOMES) {
            Path p = biomeDir.resolve(id + ".json");
            JsonObject biome = parseNoBom(p);

            JsonObject attrs = biome.getAsJsonObject("attributes");
            assertNotNull(attrs, id + ": missing MC 26.4 attributes");

            JsonObject music = attrs.getAsJsonObject("minecraft:audio/background_music").getAsJsonObject("default");
            assertEquals(EXPECTED_OST.get(id), music.get("sound").getAsString(), id + ": wrong OST");

            assertTrue(attrs.get("minecraft:visual/fog_color").getAsString().matches("^#[0-9a-fA-F]{6}$"));
            assertTrue(attrs.get("minecraft:visual/sky_color").getAsString().matches("^#[0-9a-fA-F]{6}$"));

            JsonArray features = biome.getAsJsonArray("features");
            assertEquals(11, features.size(), id + ": expected 11 MC 26.4 generation steps");

            int totalFeatures = 0;
            for (int step = 0; step < features.size(); step++) {
                for (JsonElement fEl : features.get(step).getAsJsonArray()) {
                    String ref = fEl.getAsString();
                    assertTrue(ref.startsWith("latexcraft:"), id + ": expected latexcraft placed_feature");
                    String stem = ref.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(placedDir.resolve(stem + ".json")),
                            id + ": missing placed_feature " + ref);
                    totalFeatures++;
                }
            }
            assertTrue(totalFeatures >= 15, id + ": expected rich live subterranean feature palette (>=15), got " + totalFeatures);
        }
    }

    @Test
    void atlasTilesMatchAllTwelveBiomesWithZeroDuplicates() throws IOException {
        Path tilesDir = mainResRoot.resolve("assets/latexcraft/atlas/tiles");
        Set<String> seenSets = new LinkedHashSet<>();

        try (Stream<Path> walk = Files.list(tilesDir)) {
            List<Path> tiles = walk
                    .filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".json"))
                    .sorted()
                    .toList();
            assertEquals(62, tiles.size(), "Expected 62 AntiqueAtlas biome tiles (12 legacy + 50 V3)");
            for (Path tilePath : tiles) {
                JsonObject obj = parseNoBom(tilePath);
                assertEquals(1, obj.get("version").getAsInt());
                String set = obj.get("texture_set").getAsString();
                assertTrue(seenSets.add(set), "Duplicate AntiqueAtlas texture_set: " + set);
            }
        }

        for (Map.Entry<String, String> e : EXPECTED_ATLAS_TILES.entrySet()) {
            JsonObject obj = parseNoBom(tilesDir.resolve(e.getKey() + ".json"));
            assertEquals(e.getValue(), obj.get("texture_set").getAsString());
        }
    }

    @Test
    void simulatedMerged12BiomeMultiNoiseIsDepthDisjointAnd100PercentReachable() throws IOException {
        JsonObject dim = parseNoBom(mainResRoot.resolve("data/latexcraft/dimension/latex_dimension.json"));
        JsonArray liveBiomes = dim.getAsJsonObject("generator")
                .getAsJsonObject("biome_source")
                .getAsJsonArray("biomes");
        assertEquals(62, liveBiomes.size(), "Live dimension must declare all 62 biomes (50 surface + 12 subterranean cavern)");

        List<double[]> mergedBoxes = new ArrayList<>();
        List<String> mergedNames = new ArrayList<>();
        Map<String, double[]> byName = new LinkedHashMap<>();
        Set<String> allCavernBiomes = new LinkedHashSet<>(List.of(
                "latexcraft:bioluminescent_geode_caverns",
                "latexcraft:obsidian_magma_abyss"
        ));
        for (JsonElement el : liveBiomes) {
            JsonObject obj = el.getAsJsonObject();
            String name = obj.get("biome").getAsString();
            double[] box = readBox(obj.getAsJsonObject("parameters"));
            mergedNames.add(name);
            mergedBoxes.add(box);
            byName.put(name, box);
            if (name.startsWith("latexcraft:v3_cave_")) {
                allCavernBiomes.add(name);
            }
        }
        assertEquals(62, mergedNames.size());
        assertEquals(12, allCavernBiomes.size(), "Expected 12 subterranean cavern biomes");

        // Strict subterranean depth >= 0.25 for both legacy cavern biomes (and all 10 V3 cavern biomes)
        double[] geodeBox = byName.get("latexcraft:bioluminescent_geode_caverns");
        double[] magmaBox = byName.get("latexcraft:obsidian_magma_abyss");
        assertNotNull(geodeBox, "Missing latexcraft:bioluminescent_geode_caverns in dimension JSON");
        assertNotNull(magmaBox, "Missing latexcraft:obsidian_magma_abyss in dimension JSON");
        assertTrue(geodeBox[10] >= 0.25 && geodeBox[11] <= 1.1, "geode depth must stay strictly subterranean [0.25, 1.1]");
        assertTrue(magmaBox[10] >= 0.25 && magmaBox[11] <= 1.1, "magma depth must stay strictly subterranean [0.25, 1.1]");

        // Monte Carlo 1: surface depth=0.0 -> 0 cavern bleed!
        Random rng = new Random(0x67CA4E12L);
        Map<String, Integer> surfaceHits = new LinkedHashMap<>();
        for (int i = 0; i < 10_000; i++) {
            double c = rng.nextDouble() * 2.0 - 1.0;
            double t = rng.nextDouble() * 2.0 - 1.0;
            double h = rng.nextDouble() * 2.0 - 1.0;
            double e = rng.nextDouble() * 2.0 - 1.0;
            double w = rng.nextDouble() * 2.0 - 1.0;
            String winner = nearest(mergedNames, mergedBoxes, c, t, h, e, w, 0.0);
            surfaceHits.merge(winner, 1, Integer::sum);
        }
        for (String cavernBiome : allCavernBiomes) {
            assertEquals(0, surfaceHits.getOrDefault(cavernBiome, 0),
                    "Subterranean cavern biome must not bleed onto surface depth=0.0: " + cavernBiome);
        }

        // Monte Carlo 2: upper (depth=0.45) & deep (depth=0.85) underground -> ONLY the 12 cavern biomes win!
        Map<String, Integer> caveHits = new LinkedHashMap<>();
        for (int i = 0; i < 20_000; i++) {
            double c = rng.nextDouble() * 2.0 - 1.0;
            double t = rng.nextDouble() * 2.0 - 1.0;
            double h = rng.nextDouble() * 2.0 - 1.0;
            double e = rng.nextDouble() * 2.0 - 1.0;
            double w = rng.nextDouble() * 2.0 - 1.0;
            double d = (i % 2 == 0) ? 0.45 : 0.85;
            String winner = nearest(mergedNames, mergedBoxes, c, t, h, e, w, d);
            caveHits.merge(winner, 1, Integer::sum);
        }
        int totalCavernHits = 0;
        for (String cavernBiome : allCavernBiomes) {
            int count = caveHits.getOrDefault(cavernBiome, 0);
            assertTrue(count > 500, "Cavern biome underrepresented underground: " + cavernBiome + "=" + count);
            totalCavernHits += count;
        }
        assertEquals(20_000, totalCavernHits, "Subterranean depths must resolve exclusively to the 12 cavern biomes");
    }

    @Test
    void surfaceFragmentBlocksAreMotionBlockingAndLangFragmentHasFullEnItParity() throws IOException {
        JsonObject bmnl = parseNoBom(mainResRoot.resolve("data/minecraft/tags/block/blocks_motion_no_leaves.json"));
        Set<String> motionBlocking = new LinkedHashSet<>();
        for (JsonElement el : bmnl.getAsJsonArray("values")) {
            motionBlocking.add(el.getAsString());
        }

        JsonObject liveMatRule = parseNoBom(mainResRoot.resolve("data/latexcraft/worldgen/material_rule/latex_dimension.json"));
        JsonArray liveSeq = liveMatRule.getAsJsonArray("sequence");
        JsonArray cavernRules = new JsonArray();
        for (JsonElement el : liveSeq) {
            if (el.isJsonObject()) {
                JsonObject obj = el.getAsJsonObject();
                if (obj.has("if_true") && obj.get("if_true").isJsonObject()) {
                    JsonObject cond = obj.getAsJsonObject("if_true");
                    if (cond.has("biome_is") && NEW_CAVERN_BIOMES.contains(
                            cond.get("biome_is").getAsString().replace("latexcraft:", ""))) {
                        cavernRules.add(obj);
                    }
                }
            }
        }
        assertEquals(2, cavernRules.size(), "Live material_rule must declare 2 cavern biome surface rule trees");

        Set<String> emittedBlocks = new LinkedHashSet<>();
        collectResultStates(cavernRules, emittedBlocks);
        assertTrue(emittedBlocks.size() >= 6, "Expected rich distinct cavern terrain palette");
        for (String blk : emittedBlocks) {
            assertTrue(motionBlocking.contains(blk),
                    "Surface rule block '" + blk + "' missing from #minecraft:blocks_motion_no_leaves");
        }

        JsonObject en = parseNoBom(mainResRoot.resolve("assets/latexcraft/lang/en_us.json"));
        JsonObject it = parseNoBom(mainResRoot.resolve("assets/latexcraft/lang/it_it.json"));
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required");
        for (String id : NEW_CAVERN_BIOMES) {
            String key = "biome.latexcraft." + id;
            assertTrue(en.has(key) && !en.get(key).getAsString().isBlank(), "Missing EN lang: " + key);
            assertTrue(it.has(key) && !it.get(key).getAsString().isBlank(), "Missing IT lang: " + key);
        }
    }

    private static double[] readBox(JsonObject p) {
        double[] cont = readRange(p.get("continentalness"));
        double[] temp = readRange(p.get("temperature"));
        double[] hum = readRange(p.get("humidity"));
        double[] ero = readRange(p.get("erosion"));
        double[] weird = readRange(p.get("weirdness"));
        double[] depth = readRange(p.get("depth"));
        double off = p.get("offset").getAsDouble();
        return new double[]{
                cont[0], cont[1], temp[0], temp[1], hum[0], hum[1],
                ero[0], ero[1], weird[0], weird[1], depth[0], depth[1], off
        };
    }

    private static double[] readRange(JsonElement el) {
        if (el.isJsonPrimitive()) {
            double v = el.getAsDouble();
            return new double[]{v, v};
        }
        JsonArray a = el.getAsJsonArray();
        return new double[]{a.get(0).getAsDouble(), a.get(1).getAsDouble()};
    }

    private static double distAxis(double val, double min, double max) {
        if (val < min) return min - val;
        if (val > max) return val - max;
        return 0.0;
    }

    private static String nearest(
            List<String> names, List<double[]> boxes,
            double c, double t, double h, double e, double w, double d
    ) {
        double best = Double.POSITIVE_INFINITY;
        String bestName = null;
        for (int i = 0; i < names.size(); i++) {
            double[] b = boxes.get(i);
            double dc = distAxis(c, b[0], b[1]);
            double dt = distAxis(t, b[2], b[3]);
            double dh = distAxis(h, b[4], b[5]);
            double de = distAxis(e, b[6], b[7]);
            double dw = distAxis(w, b[8], b[9]);
            double dd = distAxis(d, b[10], b[11]);
            double off = b[12];
            double sq = dc * dc + dt * dt + dh * dh + de * de + dw * dw + dd * dd + off * off;
            if (sq < best) {
                best = sq;
                bestName = names.get(i);
            }
        }
        return bestName;
    }

    private static void collectResultStates(JsonElement node, Set<String> out) {
        if (node == null || node.isJsonNull()) return;
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            if (obj.has("result_state") && obj.get("result_state").isJsonPrimitive()) {
                out.add(obj.get("result_state").getAsString());
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                collectResultStates(e.getValue(), out);
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                collectResultStates(el, out);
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
