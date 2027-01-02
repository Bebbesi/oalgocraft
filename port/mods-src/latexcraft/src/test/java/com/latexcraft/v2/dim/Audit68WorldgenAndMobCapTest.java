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
import java.util.ArrayDeque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Queue;
import java.util.Set;
import java.util.stream.Stream;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.NbtAccounter;
import net.minecraft.nbt.NbtIo;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Phase-2 Audit v68 regression suite locking all worldgen, structure, NBT, and MobCategory fixes
 * from {@code #1388} (P0-1, P1-1..3, P2-1..3) and {@code #1384} (P0-2).
 */
class Audit68WorldgenAndMobCapTest {

    private static final String GEODE_CAVERNS = "latexcraft:bioluminescent_geode_caverns";
    private static final String MAGMA_ABYSS = "latexcraft:obsidian_magma_abyss";
    private static final Set<String> CAVE_BIOME_SLUGS = Set.of(
            "bioluminescent_geode_caverns",
            "obsidian_magma_abyss"
    );

    private static final Map<String, String> NON_MONSTER_EXPECTED_CATEGORY = Map.of(
            "latexcraft:abyssal_angler_leviathan", "water_creature",
            "latexcraft:abyssal_seahorse_drake", "water_creature",
            "latexcraft:pearlescent_jelly_leviathan", "water_creature",
            "latexcraft:latex_manta_ray", "water_creature",
            "latexcraft:obsidian_eel_serpent", "water_creature",
            "latexcraft:velvet_manta_glider", "ambient"
    );

    private static final List<String> ALL_FOUR_FLUIDS = List.of(
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:liquid_goo_block",
            "minecraft:water"
    );

    private static Path dataRoot;

    @BeforeAll
    static void locateDataRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/data/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        dataRoot = cur.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void allUndergroundStructuresIncludeBothSubterraneanCavernBiomes() throws IOException {
        Path structDir = dataRoot.resolve("worldgen/structure");
        Path tagDir = dataRoot.resolve("tags/worldgen/biome/has_structure");

        int undergroundCount = 0;
        try (Stream<Path> walk = Files.list(structDir)) {
            for (Path sp : walk.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList()) {
                JsonObject obj = parseNoBom(sp);
                if (obj.has("project_start_to_heightmap")) {
                    continue;
                }
                int maxStartY = extractMaxStartY(obj);
                if (maxStartY > 43) {
                    continue;
                }
                undergroundCount++;

                Set<String> resolvedBiomes = resolveStructureBiomes(obj.get("biomes"), tagDir);
                String fileName = sp.getFileName().toString();
                if (fileName.startsWith("v3_")) {
                    boolean hasSubterraneanBiome = resolvedBiomes.stream().anyMatch(
                            b -> b.startsWith("latexcraft:v3_cave_")
                                    || GEODE_CAVERNS.equals(b)
                                    || MAGMA_ABYSS.equals(b));
                    assertTrue(hasSubterraneanBiome,
                            fileName + " (Y<=" + maxStartY + ") must include at least one subterranean cavern biome, got " + resolvedBiomes);
                } else {
                    assertTrue(resolvedBiomes.contains(GEODE_CAVERNS),
                            fileName + " (Y<=" + maxStartY + ") missing " + GEODE_CAVERNS);
                    assertTrue(resolvedBiomes.contains(MAGMA_ABYSS),
                            fileName + " (Y<=" + maxStartY + ") missing " + MAGMA_ABYSS);
                }
            }
        }
        assertTrue(undergroundCount >= 34,
                "Expected >= 34 underground structures audited, got " + undergroundCount);
    }

    @Test
    void mobCategoryBucketsMatchRegisteredCategoriesAcrossAll12BiomesAnd140Structures() throws IOException {
        // 1. All 12 biomes: bioluminescent_cave_axolotl strictly under underground_water_creature
        Path biomeDir = dataRoot.resolve("worldgen/biome");
        int biomeCount = 0;
        try (Stream<Path> walk = Files.list(biomeDir)) {
            for (Path bp : walk.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList()) {
                biomeCount++;
                JsonObject b = parseNoBom(bp);
                JsonObject sbc = b.getAsJsonObject("attributes")
                        .getAsJsonObject("minecraft:gameplay/natural_mob_spawns")
                        .getAsJsonObject("argument")
                        .getAsJsonObject("spawns_by_category");

                if (sbc.has("water_creature")) {
                    JsonArray wc = sbc.getAsJsonArray("water_creature");
                    assertFalse(wc.isEmpty(), bp.getFileName() + " must not keep empty water_creature bucket");
                    for (JsonElement el : wc) {
                        assertFalse("latexcraft:bioluminescent_cave_axolotl".equals(
                                        el.getAsJsonObject().get("type").getAsString()),
                                bp.getFileName() + " still has axolotl in water_creature");
                    }
                }
                assertTrue(sbc.has("underground_water_creature"),
                        bp.getFileName() + " missing underground_water_creature bucket");
                boolean foundAxo = false;
                for (JsonElement el : sbc.getAsJsonArray("underground_water_creature")) {
                    if ("latexcraft:bioluminescent_cave_axolotl".equals(el.getAsJsonObject().get("type").getAsString())) {
                        foundAxo = true;
                    }
                }
                assertTrue(foundAxo, bp.getFileName() + " missing axolotl in underground_water_creature");
            }
        }
        assertEquals(62, biomeCount, "Expected all 62 Latex Dimension biomes audited");

        // 2. All 206 structures: ZERO non-MONSTER species under spawn_overrides.monster
        Path structDir = dataRoot.resolve("worldgen/structure");
        int structCount = 0;
        int legacyRelocatedFound = 0;
        int totalRelocatedFound = 0;
        try (Stream<Path> walk = Files.list(structDir)) {
            for (Path sp : walk.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList()) {
                structCount++;
                boolean isV3 = sp.getFileName().toString().startsWith("v3_");
                JsonObject obj = parseNoBom(sp);
                if (!obj.has("spawn_overrides")) {
                    continue;
                }
                JsonObject so = obj.getAsJsonObject("spawn_overrides");
                if (so.has("monster")) {
                    for (JsonElement el : so.getAsJsonObject("monster").getAsJsonArray("spawns")) {
                        String t = el.getAsJsonObject().get("type").getAsString();
                        assertFalse(NON_MONSTER_EXPECTED_CATEGORY.containsKey(t),
                                sp.getFileName() + " still has non-MONSTER " + t + " under spawn_overrides.monster");
                    }
                }
                for (Map.Entry<String, JsonElement> catEntry : so.entrySet()) {
                    String cat = catEntry.getKey();
                    for (JsonElement el : catEntry.getValue().getAsJsonObject().getAsJsonArray("spawns")) {
                        String t = el.getAsJsonObject().get("type").getAsString();
                        if (NON_MONSTER_EXPECTED_CATEGORY.containsKey(t)) {
                            assertEquals(NON_MONSTER_EXPECTED_CATEGORY.get(t), cat,
                                    sp.getFileName() + ": wrong spawn_overrides category for " + t);
                            totalRelocatedFound++;
                            if (!isV3) {
                                legacyRelocatedFound++;
                            }
                        }
                    }
                }
            }
        }
        assertEquals(206, structCount, "Expected all 206 structures audited (140 legacy + 66 Wave 2 V3)");
        assertEquals(16, legacyRelocatedFound, "Expected all 16 legacy relocated non-MONSTER override entries intact");
        assertTrue(totalRelocatedFound >= 16, "Expected >= 16 total non-MONSTER override entries, got " + totalRelocatedFound);
    }

    @Test
    void underwaterFeaturesAcceptAllFourLiquidsAndWeightedSelectorsCheckBiomeAfterHeight() throws IOException {
        Path pfDir = dataRoot.resolve("worldgen/placed_feature");
        Path fDir = dataRoot.resolve("worldgen/feature");

        // P1-1: all 5 underwater features accept black/white/goo latex + water, with exact latex_fluid inside latex
        for (String fid : List.of(
                "v64_underwater_tube_worm_reef",
                "v65_abyssal_hydrothermal_chimney_reef",
                "v66_abyssal_sea_fan_garden"
        )) {
            String pfRaw = readNoBom(pfDir.resolve(fid + ".json"));
            String fRaw = readNoBom(fDir.resolve(fid + ".json"));
            for (String fluid : ALL_FOUR_FLUIDS) {
                assertTrue(pfRaw.contains(fluid), fid + " placed_feature missing fluid " + fluid);
            }
            assertTrue(fRaw.contains("\"waterlogged\": \"false\""),
                    fid + " feature must place waterlogged=false inside latex fluids");
            assertTrue(fRaw.contains("\"waterlogged\": \"true\""),
                    fid + " feature must preserve waterlogged=true inside minecraft:water");
            for (String lf : List.of("black_latex", "white_latex", "liquid_goo")) {
                assertTrue(fRaw.contains("\"latex_fluid\": \"" + lf + "\""),
                        fid + " feature must set latex_fluid=" + lf + " for its matching fluid branch");
            }
        }

        for (String fid : List.of("v61_aquatic_coral_anemone_bed", "v61_abyssal_kelp_vent_grove")) {
            String fRaw = readNoBom(fDir.resolve(fid + ".json"));
            for (String fluid : ALL_FOUR_FLUIDS) {
                assertTrue(fRaw.contains(fluid), fid + " underwater branch missing fluid " + fluid);
            }
            assertTrue(fRaw.contains("\"waterlogged\": \"false\""),
                    fid + " underwater branch must support waterlogged=false inside latex fluids");
            for (String lf : List.of("black_latex", "white_latex", "liquid_goo")) {
                assertTrue(fRaw.contains("\"latex_fluid\": \"" + lf + "\""),
                        fid + " underwater branch must set latex_fluid=" + lf);
            }
        }

        // P1-2 + BiomeFilter crash guard:
        // (a) ZERO worldgen/feature/*.json files may embed minecraft:biome (WeightedRandomSelectorFeature calls
        //     PlacedFeature.place without topFeature bound -> BiomeFilter throws IllegalStateException!).
        // (b) Every outer placed_feature using minecraft:biome MUST place heightmap/height_range BEFORE minecraft:biome
        //     so surface features never evaluate biome at Y=0 (deep cavern layer).
        try (Stream<Path> walk = Files.list(fDir)) {
            for (Path fp : walk.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList()) {
                String raw = readNoBom(fp);
                assertFalse(raw.contains("\"minecraft:biome\""),
                        fp.getFileName() + " must NEVER contain inner minecraft:biome (crashes WeightedRandomSelectorFeature)");
            }
        }
        try (Stream<Path> walk = Files.list(pfDir)) {
            for (Path pfp : walk.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList()) {
                JsonObject pf = parseNoBom(pfp);
                JsonArray pl = pf.getAsJsonArray("placement");
                int heightIdx = -1;
                int biomeIdx = -1;
                for (int i = 0; i < pl.size(); i++) {
                    String t = pl.get(i).getAsJsonObject().get("type").getAsString();
                    if (heightIdx < 0 && ("minecraft:heightmap".equals(t) || "minecraft:height_range".equals(t))) {
                        heightIdx = i;
                    }
                    if ("minecraft:biome".equals(t)) {
                        biomeIdx = i;
                    }
                }
                if (biomeIdx >= 0) {
                    assertTrue(heightIdx >= 0 && biomeIdx > heightIdx,
                            pfp.getFileName() + " must run heightmap/height_range strictly BEFORE minecraft:biome");
                }
            }
        }
        for (String fid : List.of(
                "v61_aquatic_coral_anemone_bed",
                "v61_abyssal_kelp_vent_grove",
                "crystal_outcrop_patch"
        )) {
            JsonObject pf = parseNoBom(pfDir.resolve(fid + ".json"));
            JsonArray pl = pf.getAsJsonArray("placement");
            int heightIdx = -1;
            int biomeIdx = -1;
            for (int i = 0; i < pl.size(); i++) {
                String t = pl.get(i).getAsJsonObject().get("type").getAsString();
                if ("minecraft:heightmap".equals(t)) {
                    heightIdx = i;
                }
                if ("minecraft:biome".equals(t)) {
                    biomeIdx = i;
                }
            }
            assertTrue(heightIdx >= 0 && biomeIdx > heightIdx,
                    fid + " outer placed_feature must lift Y via heightmap strictly BEFORE minecraft:biome");
        }
    }

    @Test
    void verticalFeatureSeparationAndCycleFreeDagHoldAcrossAllTwelveBiomes() throws IOException {
        Path biomeDir = dataRoot.resolve("worldgen/biome");
        Path pfDir = dataRoot.resolve("worldgen/placed_feature");

        Map<String, String> pfHeightmap = new HashMap<>();
        Map<String, int[]> pfHeightRange = new HashMap<>();
        try (Stream<Path> walk = Files.list(pfDir)) {
            for (Path p : walk.filter(f -> f.getFileName().toString().endsWith(".json")).toList()) {
                String stem = p.getFileName().toString().replace(".json", "");
                JsonObject obj = parseNoBom(p);
                for (JsonElement mod : obj.getAsJsonArray("placement")) {
                    JsonObject m = mod.getAsJsonObject();
                    String t = m.get("type").getAsString();
                    if ("minecraft:heightmap".equals(t)) {
                        pfHeightmap.put(stem, m.get("heightmap").getAsString());
                    } else if ("minecraft:height_range".equals(t)) {
                        JsonObject h = m.getAsJsonObject("height");
                        if (h.has("min_inclusive") && h.has("max_inclusive")
                                && h.getAsJsonObject("min_inclusive").has("absolute")
                                && h.getAsJsonObject("max_inclusive").has("absolute")) {
                            pfHeightRange.put(stem, new int[]{
                                    h.getAsJsonObject("min_inclusive").get("absolute").getAsInt(),
                                    h.getAsJsonObject("max_inclusive").get("absolute").getAsInt()
                            });
                        }
                    }
                }
            }
        }

        // Check both cave biomes (0 dead heightmap or min_y>=44 features) & 10 surface biomes (0 deep max_y<=48 features)
        List<Path> biomePaths;
        try (Stream<Path> walk = Files.list(biomeDir)) {
            biomePaths = walk.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList();
        }
        assertEquals(62, biomePaths.size(), "Expected all 62 Latex Dimension biomes");

        for (Path bp : biomePaths) {
            String slug = bp.getFileName().toString().replace(".json", "");
            boolean isCave = CAVE_BIOME_SLUGS.contains(slug) || slug.startsWith("v3_cave_");
            JsonArray steps = parseNoBom(bp).getAsJsonArray("features");
            for (JsonElement stepEl : steps) {
                for (JsonElement fEl : stepEl.getAsJsonArray()) {
                    String stem = fEl.getAsString().replace("latexcraft:", "");
                    if (isCave) {
                        assertFalse(pfHeightmap.containsKey(stem),
                                slug + " still has dead surface heightmap feature: " + stem);
                        assertFalse("crystal_outcrop_patch".equals(stem),
                                slug + " must not contain crystal_outcrop_patch");
                        int[] hr = pfHeightRange.get(stem);
                        if (hr != null) {
                            assertTrue(hr[0] < 44,
                                    slug + " still has dead Y>=44 feature " + stem + " (min=" + hr[0] + ")");
                        }
                    } else {
                        int[] hr = pfHeightRange.get(stem);
                        if (!pfHeightmap.containsKey(stem) && hr != null) {
                            assertTrue(hr[1] > 48,
                                    slug + " still has deep-cavern-only feature " + stem + " (max=" + hr[1] + ")");
                        }
                    }
                }
            }
        }

        // Verify zero Kahn DAG cycles across all 11 steps
        for (int stepIdx = 0; stepIdx < 11; stepIdx++) {
            Map<String, Set<String>> adj = new HashMap<>();
            Map<String, Integer> indeg = new HashMap<>();
            for (Path bp : biomePaths) {
                JsonArray step = parseNoBom(bp).getAsJsonArray("features").get(stepIdx).getAsJsonArray();
                String prev = null;
                for (JsonElement el : step) {
                    String cur = el.getAsString();
                    indeg.putIfAbsent(cur, 0);
                    adj.computeIfAbsent(cur, k -> new HashSet<>());
                    if (prev != null && adj.get(prev).add(cur)) {
                        indeg.merge(cur, 1, Integer::sum);
                    }
                    prev = cur;
                }
            }
            Queue<String> q = new ArrayDeque<>();
            for (Map.Entry<String, Integer> e : indeg.entrySet()) {
                if (e.getValue() == 0) {
                    q.add(e.getKey());
                }
            }
            int visited = 0;
            while (!q.isEmpty()) {
                String u = q.poll();
                visited++;
                for (String v : adj.getOrDefault(u, Set.of())) {
                    int rem = indeg.merge(v, -1, Integer::sum);
                    if (rem == 0) {
                        q.add(v);
                    }
                }
            }
            assertEquals(indeg.size(), visited, "Feature-order cycle detected in generation step " + stepIdx);
        }
    }

    @Test
    void structureNbtsHaveZeroInvalidPropertiesAndBasilicaHeightStaysBelowSeabed() throws IOException {
        // P2-1: Verify both NBTs keep DataVersion=5136 & lowercase id, with 0 invalid properties
        verifyNbtNoPropsOn(
                dataRoot.resolve("structure/abyssal_leviathan_ribcage_shrine.nbt"),
                "latexcraft:pearlescent_latex_shale");
        verifyNbtNoPropsOn(
                dataRoot.resolve("structure/pearlescent_floating_market.nbt"),
                "latexcraft:resin_lotus");

        // P2-3: mega_bioluminescent_geode_basilica start_height max <= 16 (roof <= 48 < seabed Y=51)
        JsonObject bas = parseNoBom(dataRoot.resolve("worldgen/structure/mega_bioluminescent_geode_basilica.json"));
        int maxY = bas.getAsJsonObject("start_height").getAsJsonObject("max_inclusive").get("absolute").getAsInt();
        assertTrue(maxY <= 16, "mega_bioluminescent_geode_basilica max start_height must be <= 16, got " + maxY);
    }

    private static void verifyNbtNoPropsOn(Path nbtPath, String blockId) throws IOException {
        CompoundTag root = NbtIo.readCompressed(nbtPath, NbtAccounter.unlimitedHeap());
        assertEquals(5136, root.getIntOr("DataVersion", -1), nbtPath.getFileName() + " DataVersion");
        ListTag palette = root.getListOrEmpty("palette");
        boolean foundBlock = false;
        for (int i = 0; i < palette.size(); i++) {
            CompoundTag entry = palette.getCompoundOrEmpty(i);
            String id = entry.getStringOr("id", "");
            assertFalse(id.isBlank(), nbtPath.getFileName() + " palette entry missing lowercase 'id'");
            if (blockId.equals(id)) {
                foundBlock = true;
                assertFalse(entry.contains("properties"),
                        nbtPath.getFileName() + " palette[" + i + "] still has invalid properties on " + blockId);
            }
        }
        assertTrue(foundBlock, nbtPath.getFileName() + " missing expected block " + blockId);
    }

    private static int extractMaxStartY(JsonObject structObj) {
        JsonObject sh = structObj.getAsJsonObject("start_height");
        if (sh == null) {
            return Integer.MAX_VALUE;
        }
        if (sh.has("absolute")) {
            return sh.get("absolute").getAsInt();
        }
        if (sh.has("max_inclusive") && sh.getAsJsonObject("max_inclusive").has("absolute")) {
            return sh.getAsJsonObject("max_inclusive").get("absolute").getAsInt();
        }
        return Integer.MAX_VALUE;
    }

    private static Set<String> resolveStructureBiomes(JsonElement biomesEl, Path tagDir) throws IOException {
        Set<String> out = new LinkedHashSet<>();
        if (biomesEl.isJsonPrimitive()) {
            String raw = biomesEl.getAsString();
            if (raw.startsWith("#latexcraft:has_structure/")) {
                String tagName = raw.substring("#latexcraft:has_structure/".length());
                JsonObject tag = parseNoBom(tagDir.resolve(tagName + ".json"));
                for (JsonElement el : tag.getAsJsonArray("values")) {
                    out.add(el.getAsString());
                }
            } else {
                out.add(raw);
            }
        } else if (biomesEl.isJsonArray()) {
            for (JsonElement el : biomesEl.getAsJsonArray()) {
                out.add(el.getAsString());
            }
        }
        return out;
    }

    private static String readNoBom(Path p) throws IOException {
        byte[] b = Files.readAllBytes(p);
        assertFalse(b.length >= 3 && b[0] == (byte) 0xEF && b[1] == (byte) 0xBB && b[2] == (byte) 0xBF,
                "UTF-8 BOM in " + p);
        return new String(b, StandardCharsets.UTF_8);
    }

    private static JsonObject parseNoBom(Path p) throws IOException {
        return JsonParser.parseString(readNoBom(p)).getAsJsonObject();
    }
}
