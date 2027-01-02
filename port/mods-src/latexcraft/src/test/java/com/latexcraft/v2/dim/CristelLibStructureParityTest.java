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
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Verifies 100% 1:1 parity across all 35 LatexCraft {@code worldgen/structure_set/*.json} files
 * (covering all 140 structures: 8 legacy + 12 Milestone-A Phase-4 + 6 Track-F Mega-Dungeons +
 * 26 Track-F variety landmarks + 12 Track-I v1.0.61 villages/wonders/deep-cave ruins +
 * 12 Track-M v1.0.62 sanctuaries/industrial/aquatic-cave wonders + 2 v1.0.63 apex boss palaces +
 * 10 v1.0.63 sky/highland/marsh/cave landmarks + 2 v1.0.64 primordial boss mega-dungeons +
 * 10 v1.0.64 centennial surface/abyss/cave wonders + 1 v1.0.65 imperial grand palace +
 * 11 v1.0.65 surface/sky/cavern/abyss wonders + 2 v1.0.66 apotheosis boss mega-dungeons +
 * 11 v1.0.66 grand surface/deep-cavern/abyss monuments + 2 v1.0.67 grand arena & basilica +
 * 13 v1.0.67 deep-cavern & pantheon surface wonders), their {@code config/cristellib/latexcraft/*.json5}
 * configs ({@code CRISTEL_E=0}), global salt uniqueness across all modpack CristelLib configs, and
 * {@code tags/worldgen/biome/has_structure/} biome tag validity.
 */
class CristelLibStructureParityTest {

    private static final Map<String, Set<String>> EXPECTED_STRUCTURE_SETS = Map.ofEntries(
            // 4 Legacy sets (8 structures)
            Map.entry("latex_fortresses", Set.of("latex_prison_fortress")),
            Map.entry("latex_landmarks", Set.of("bio_dome_conservatory", "resin_sanctuary_shrine")),
            Map.entry("latex_structures", Set.of(
                    "extraction_refinery_tower",
                    "ruined_containment_lab",
                    "conduit_bridge_outpost",
                    "latex_cult_outpost"
            )),
            Map.entry("leviathan_citadel", Set.of("leviathan_citadel")),
            // 3 Milestone-A Phase-4 sets (12 structures)
            Map.entry("latex_dimension_monuments", Set.of(
                    "chrome_botanical_atrium",
                    "sunken_resin_temple",
                    "crimson_grotto_cathedral",
                    "obsidian_obelisk_monolith",
                    "crystal_resonance_observatory"
            )),
            Map.entry("latex_dimension_industrial", Set.of(
                    "vulcanized_watchtower",
                    "subterranean_vulcanizer_bunker",
                    "abandoned_pipeline_pumpstation",
                    "skybridge_monorail_ruin",
                    "collapsed_goo_aqueduct"
            )),
            Map.entry("latex_dimension_caverns", Set.of(
                    "deep_cavern_extraction_vault",
                    "abyssal_goo_sanctum"
            )),
            // 7 Track-F sets (32 structures: 6 mega-dungeons + 26 landmarks)
            Map.entry("mega_boss_dungeons", Set.of(
                    "mega_sunken_sovereign_basilica",
                    "mega_abyssal_brood_hive",
                    "mega_prime_containment_nexus",
                    "mega_crimson_seraph_sanctuary"
            )),
            Map.entry("mega_complexes", Set.of(
                    "mega_grand_latex_refinery_complex",
                    "mega_abyssal_labyrinth_vault"
            )),
            Map.entry("forest_glade_landmarks", Set.of(
                    "velvet_canopy_treehouse",
                    "chrome_arbor_gazebo",
                    "resin_sap_collector_shrine",
                    "overgrown_botanical_greenhouse",
                    "mossy_latex_waystone_arch"
            )),
            Map.entry("aquatic_marsh_landmarks", Set.of(
                    "sunken_latex_lighthouse",
                    "pearlescent_stilt_outpost",
                    "flooded_resin_lockgate",
                    "floating_goo_research_barge",
                    "bioluminescent_tide_shrine"
            )),
            Map.entry("highlands_wastes_landmarks", Set.of(
                    "obsidian_spire_beacon_tower",
                    "amethyst_crystal_observatory_dome",
                    "vulcanized_smelter_foundry",
                    "shattered_citadel_gatehouse",
                    "chrome_wind_turbine_pylon",
                    "rubber_wastes_supply_bunker"
            )),
            Map.entry("crimson_abyss_landmarks", Set.of(
                    "crimson_grotto_bell_tower",
                    "abyss_canyon_suspension_bridge",
                    "glowing_resin_alchemist_hut",
                    "rose_crystal_monolith_circle",
                    "abyssal_overlook_balcony"
            )),
            Map.entry("deep_cave_landmarks", Set.of(
                    "cave_subterranean_pump_room",
                    "cave_crystal_geode_chapel",
                    "cave_abandoned_drill_camp",
                    "cave_underground_resin_cistern",
                    "cave_obsidian_guardian_crypt"
            )),
            // 3 Track-I v1.0.61 sets (12 structures: 4 villages + 4 scenic wonders + 4 deep cave ruins)
            Map.entry("v61_village_outposts", Set.of(
                    "rubber_harvester_hamlet",
                    "chrome_alchemist_guildhall",
                    "obsidian_monastery_cloister",
                    "marsh_lantern_pier_village"
            )),
            Map.entry("v61_scenic_wonders", Set.of(
                    "grand_obsidian_viaduct_bridge",
                    "floating_amethyst_obelisk_spire",
                    "sunken_amphitheater_ruins",
                    "volcanic_geyser_coliseum"
            )),
            Map.entry("v61_deep_cave_ruins", Set.of(
                    "cave_sunken_aqueduct_chamber",
                    "cave_bioluminescent_arboretum",
                    "cave_ancient_relic_forge",
                    "cave_crystalline_catacomb_hall"
            )),
            // 3 Track-M v1.0.62 sets (12 structures: 4 sanctuaries + 4 industrial + 4 aquatic/cave wonders)
            Map.entry("v62_grand_sanctuaries", Set.of(
                    "velvet_moonlight_pagoda",
                    "chrome_clockwork_belltower",
                    "crimson_rose_basilica_ruin",
                    "amethyst_astral_orrery"
            )),
            Map.entry("v62_industrial_complexes", Set.of(
                    "rubber_hydro_dam_spillway",
                    "obsidian_rail_depot_station",
                    "citadel_research_observatory",
                    "latex_filtration_tower"
            )),
            Map.entry("v62_aquatic_cave_wonders", Set.of(
                    "sunken_coral_atlantis_arch",
                    "abyssal_trench_listening_post",
                    "cave_glowing_mushroom_grotto",
                    "cave_subterranean_obsidian_palace"
            )),
            // 3 v1.0.63 sets (12 structures: 2 apex boss palaces + 5 sky/highland + 5 marsh/cave)
            Map.entry("v63_apex_boss_palaces", Set.of(
                    "mega_obsidian_empress_palace",
                    "mega_vulcanized_titan_foundry"
            )),
            Map.entry("v63_sky_highland_landmarks", Set.of(
                    "amethyst_sky_sanctum",
                    "obsidian_wyvern_roost",
                    "crimson_archway_viaduct",
                    "chrome_mirror_pavilion",
                    "rose_crystal_wind_chime_tower"
            )),
            Map.entry("v63_marsh_cave_landmarks", Set.of(
                    "pearlescent_lotus_monastery",
                    "abyssal_canyon_watch_bridge",
                    "cave_obsidian_empress_crypt",
                    "cave_molten_resin_crucible",
                    "cave_luminous_coral_vault"
            )),
            // 3 v1.0.64 sets (12 structures: 2 primordial boss mega-dungeons + 5 surface + 5 abyss/cave wonders)
            Map.entry("v64_primordial_mega_dungeons", Set.of(
                    "mega_abyssal_trench_cathedral",
                    "mega_prismatic_geode_nexus"
            )),
            Map.entry("v64_centennial_surface_wonders", Set.of(
                    "velvet_royal_conservatory",
                    "obsidian_lighthouse_beacon",
                    "chrome_airship_dockyard",
                    "crimson_resin_aqueduct",
                    "amethyst_crystal_amphitheater"
            )),
            Map.entry("v64_centennial_abyss_cave_wonders", Set.of(
                    "cave_subterranean_fungus_village",
                    "cave_obsidian_catacomb_vault",
                    "abyssal_coral_shipwreck_titan",
                    "wastes_vulcanized_drill_rig",
                    "citadel_grand_observatory_dome"
            )),
            // 3 v1.0.65 sets (12 structures: 1 imperial grand palace + 5 surface/sky + 6 cavern/abyss wonders)
            Map.entry("v65_imperial_grand_palace", Set.of(
                    "mega_velvet_imperial_palace"
            )),
            Map.entry("v65_surface_sky_wonders", Set.of(
                    "obsidian_sky_colossus_statue",
                    "crimson_alchemist_greenhouse",
                    "pearlescent_floating_market",
                    "amethyst_bell_tower_monastery",
                    "rubber_wastes_monorail_viaduct"
            )),
            Map.entry("v65_cavern_abyss_wonders", Set.of(
                    "cave_subterranean_crystal_harbor",
                    "cave_molten_vulcan_smithy",
                    "cave_bioluminescent_library",
                    "abyssal_sunken_aquarium_dome",
                    "abyssal_leviathan_ribcage_shrine",
                    "marsh_weeping_willow_pagoda"
            )),
            // 3 v1.0.66 sets (13 structures: 2 apotheosis boss mega-dungeons + 5 grand surface + 6 deep-cavern/abyss monuments)
            Map.entry("v66_apotheosis_mega_dungeons", Set.of(
                    "mega_obsidian_eclipse_citadel",
                    "mega_velvet_abyss_sanctum"
            )),
            Map.entry("v66_grand_surface_monuments", Set.of(
                    "obsidian_eclipse_bridge_fortress",
                    "velvet_opera_pavilion",
                    "amethyst_sky_wind_spire",
                    "crimson_resin_distillery_tower",
                    "citadel_hover_pad_complex"
            )),
            Map.entry("v66_deep_cavern_abyss_monuments", Set.of(
                    "cave_prismatic_organ_cathedral",
                    "cave_obsidian_alchemy_laboratory",
                    "cave_subterranean_aqueduct_nexus",
                    "abyssal_hydrothermal_research_pod",
                    "abyssal_sunken_bell_sanctuary",
                    "marsh_bioluminescent_lantern_bridge"
            )),
            // 3 v1.0.67 sets (15 structures: 2 grand arena & basilica + 6 deep-cavern + 7 pantheon surface wonders)
            Map.entry("v67_grand_arena_and_basilica", Set.of(
                    "mega_bioluminescent_geode_basilica",
                    "mega_obsidian_sovereign_colosseum"
            )),
            Map.entry("v67_deep_cavern_biome_wonders", Set.of(
                    "cave_bioluminescent_mushroom_sanctum",
                    "cave_magma_abyss_forge_bridge",
                    "cave_obsidian_geode_vault",
                    "cave_subterranean_waterfall_shrine",
                    "cave_crystal_organ_cloister",
                    "cave_abyssal_bathhouse_oasis"
            )),
            Map.entry("v67_pantheon_surface_wonders", Set.of(
                    "velvet_royal_stables_pavilion",
                    "abyssal_manta_harbor_pier",
                    "obsidian_sky_citadel_gate",
                    "amethyst_crystal_botanical_dome",
                    "crimson_obsidian_bathhouse",
                    "pearlescent_grand_pagoda_bridge",
                    "citadel_pantheon_hall_of_heroes"
            ))
    );

    private static final Map<String, int[]> EXPECTED_CALIBRATED_SPACING_SEP = Map.ofEntries(
            Map.entry("latex_dimension_monuments", new int[]{24, 10}),
            Map.entry("latex_dimension_industrial", new int[]{22, 9}),
            Map.entry("latex_dimension_caverns", new int[]{18, 7}),
            Map.entry("mega_boss_dungeons", new int[]{44, 22}),
            Map.entry("mega_complexes", new int[]{40, 20}),
            Map.entry("forest_glade_landmarks", new int[]{22, 10}),
            Map.entry("aquatic_marsh_landmarks", new int[]{22, 10}),
            Map.entry("highlands_wastes_landmarks", new int[]{22, 10}),
            Map.entry("crimson_abyss_landmarks", new int[]{22, 10}),
            Map.entry("deep_cave_landmarks", new int[]{18, 8}),
            Map.entry("v61_village_outposts", new int[]{26, 12}),
            Map.entry("v61_scenic_wonders", new int[]{28, 14}),
            Map.entry("v61_deep_cave_ruins", new int[]{20, 9}),
            Map.entry("v62_grand_sanctuaries", new int[]{28, 14}),
            Map.entry("v62_industrial_complexes", new int[]{26, 12}),
            Map.entry("v62_aquatic_cave_wonders", new int[]{22, 10}),
            Map.entry("v63_apex_boss_palaces", new int[]{48, 24}),
            Map.entry("v63_sky_highland_landmarks", new int[]{24, 11}),
            Map.entry("v63_marsh_cave_landmarks", new int[]{22, 10}),
            Map.entry("v64_primordial_mega_dungeons", new int[]{48, 24}),
            Map.entry("v64_centennial_surface_wonders", new int[]{24, 11}),
            Map.entry("v64_centennial_abyss_cave_wonders", new int[]{22, 10}),
            Map.entry("v65_imperial_grand_palace", new int[]{48, 24}),
            Map.entry("v65_surface_sky_wonders", new int[]{24, 11}),
            Map.entry("v65_cavern_abyss_wonders", new int[]{22, 10}),
            Map.entry("v66_apotheosis_mega_dungeons", new int[]{48, 24}),
            Map.entry("v66_grand_surface_monuments", new int[]{24, 11}),
            Map.entry("v66_deep_cavern_abyss_monuments", new int[]{22, 10}),
            Map.entry("v67_grand_arena_and_basilica", new int[]{48, 24}),
            Map.entry("v67_deep_cavern_biome_wonders", new int[]{22, 10}),
            Map.entry("v67_pantheon_surface_wonders", new int[]{24, 11})
    );

    private static final Set<String> MEGA_SETS = Set.of(
            "mega_boss_dungeons",
            "mega_complexes",
            "v63_apex_boss_palaces",
            "v64_primordial_mega_dungeons",
            "v65_imperial_grand_palace",
            "v66_apotheosis_mega_dungeons",
            "v67_grand_arena_and_basilica"
    );
    private static final Set<String> MAJOR_SETS = Set.of(
            "latex_fortresses",
            "leviathan_citadel",
            "v61_village_outposts",
            "v61_scenic_wonders",
            "v62_grand_sanctuaries",
            "v62_industrial_complexes"
    );

    private static final Set<String> TRACK_D_BIOMES = Set.of(
            "latexcraft:obsidian_spire_highlands",
            "latexcraft:amethyst_crystal_savanna",
            "latexcraft:bioluminescent_abyss_canyon",
            "latexcraft:pearlescent_latex_marsh",
            "latexcraft:bioluminescent_geode_caverns",
            "latexcraft:obsidian_magma_abyss"
    );

    private static final Pattern BLOCK_COMMENT = Pattern.compile("/\\*.*?\\*/", Pattern.DOTALL);
    private static final Pattern LINE_COMMENT = Pattern.compile("(?m)^\\s*//.*$");
    private static final Pattern SALT_ENTRY = Pattern.compile("\"salt\"\\s*:\\s*(\\d+)");

    private static Path moduleRoot;
    private static Path repoRoot;
    private static Path dataRoot;
    private static Path structureSetDir;
    private static Path cristelDir;

    @BeforeAll
    static void locatePaths() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        moduleRoot = candidate;
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
        structureSetDir = dataRoot.resolve("worldgen/structure_set");

        Path repo = moduleRoot;
        while (repo != null && !Files.isDirectory(repo.resolve("config/cristellib/latexcraft"))) {
            repo = repo.getParent();
        }
        assertNotNull(repo, "Could not locate repo root containing config/cristellib/latexcraft");
        repoRoot = repo;
        cristelDir = repoRoot.resolve("config/cristellib/latexcraft");
    }

    @Test
    void allThirtyFiveStructureSetsCoverAllOneHundredFortyStructuresWithUniqueSaltsAndCalibratedSpacing() throws IOException {
        assertTrue(Files.isDirectory(structureSetDir), "Missing structure_set directory: " + structureSetDir);

        List<Path> setFiles;
        try (Stream<Path> walk = Files.list(structureSetDir)) {
            setFiles = walk.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList();
        }

        assertEquals(54, setFiles.size(), "Expected 54 LatexCraft structure_set JSONs (35 legacy + 19 Wave 2 V3)");

        Set<String> foundSetIds = new HashSet<>();
        Set<Integer> salts = new HashSet<>();
        Set<String> coveredStructures = new HashSet<>();
        Set<String> allDiskStructures = com.latexcraft.v3.V3TestRegistrySupport.allDiskStructureIds(dataRoot);

        for (Path ssPath : setFiles) {
            String fn = ssPath.getFileName().toString();
            String setId = fn.substring(0, fn.length() - ".json".length());
            assertTrue(foundSetIds.add(setId), "Duplicate structure_set id: " + setId);
            boolean isLegacySet = EXPECTED_STRUCTURE_SETS.containsKey(setId);
            assertTrue(isLegacySet || setId.startsWith("v3_"), "Unexpected non-V3 structure_set: " + setId);

            JsonObject obj = parseJsonNoBom(ssPath);
            JsonObject pl = obj.getAsJsonObject("placement");
            assertNotNull(pl, setId + ": missing placement object");
            assertEquals("minecraft:random_spread", pl.get("type").getAsString(),
                    setId + ": placement.type must be minecraft:random_spread");

            int spacing = pl.get("spacing").getAsInt();
            int separation = pl.get("separation").getAsInt();
            int salt = pl.get("salt").getAsInt();

            assertTrue(salt > 0, setId + ": salt must be positive: " + salt);
            assertTrue(salts.add(salt), setId + ": duplicate structure_set salt: " + salt);
            assertTrue(separation >= 1 && separation < spacing,
                    setId + ": separation (" + separation + ") must satisfy 1 <= separation < spacing (" + spacing + ")");

            if (EXPECTED_CALIBRATED_SPACING_SEP.containsKey(setId)) {
                int[] expected = EXPECTED_CALIBRATED_SPACING_SEP.get(setId);
                assertEquals(expected[0], spacing, setId + ": spacing mismatch");
                assertEquals(expected[1], separation, setId + ": separation mismatch");
            }

            if (setId.startsWith("v3_boss_arenas_")) {
                assertTrue(spacing >= 100 && spacing <= 116, setId + ": V3 boss arena spacing out of [100..116]: " + spacing);
                assertTrue(separation >= 50 && separation <= 58, setId + ": V3 boss arena separation out of [50..58]: " + separation);
            } else if (setId.startsWith("v3_str_col_")) {
                assertTrue(spacing >= 86 && spacing <= 96, setId + ": V3 colossal spacing out of [86..96]: " + spacing);
                assertTrue(separation >= 42 && separation <= 48, setId + ": V3 colossal separation out of [42..48]: " + separation);
            } else if (setId.startsWith("v3_str_lg_")) {
                assertTrue(spacing >= 52 && spacing <= 68, setId + ": V3 large spacing out of [52..68]: " + spacing);
                assertTrue(separation >= 24 && separation <= 32, setId + ": V3 large separation out of [24..32]: " + separation);
            } else if (setId.equals("v3_str_dungeons")) {
                assertTrue(spacing >= 40 && spacing <= 48, setId + ": V3 dungeon spacing out of [40..48]: " + spacing);
                assertTrue(separation >= 18 && separation <= 24, setId + ": V3 dungeon separation out of [18..24]: " + separation);
            } else if (setId.startsWith("v3_str_md_")) {
                assertTrue(spacing >= 34 && spacing <= 44, setId + ": V3 medium spacing out of [34..44]: " + spacing);
                assertTrue(separation >= 16 && separation <= 22, setId + ": V3 medium separation out of [16..22]: " + separation);
            } else if (setId.startsWith("v3_str_sm_")) {
                assertTrue(spacing >= 22 && spacing <= 30, setId + ": V3 small spacing out of [22..30]: " + spacing);
                assertTrue(separation >= 10 && separation <= 14, setId + ": V3 small separation out of [10..14]: " + separation);
            } else if (MEGA_SETS.contains(setId)) {
                assertTrue(spacing >= 36 && spacing <= 52, setId + ": mega spacing out of [36..52]: " + spacing);
                assertTrue(separation >= 18 && separation <= 26, setId + ": mega separation out of [18..26]: " + separation);
            } else if (MAJOR_SETS.contains(setId)) {
                assertTrue(spacing >= 26 && spacing <= 32, setId + ": major spacing out of [26..32]: " + spacing);
                assertTrue(separation >= 12 && separation <= 16, setId + ": major separation out of [12..16]: " + separation);
            } else {
                assertTrue(spacing >= 16 && spacing <= 24, setId + ": mid-tier spacing out of [16..24]: " + spacing);
                assertTrue(separation >= 7 && separation <= 11, setId + ": mid-tier separation out of [7..11]: " + separation);
            }

            if (pl.has("exclusion_zone")) {
                JsonObject ez = pl.getAsJsonObject("exclusion_zone");
                String otherSet = ez.get("other_set").getAsString();
                assertTrue(otherSet.startsWith("latexcraft:"), setId + ": invalid exclusion_zone.other_set: " + otherSet);
                String otherId = otherSet.substring("latexcraft:".length());
                assertFalse(setId.equals(otherId), setId + ": self-referencing exclusion_zone");
                assertTrue(Files.isRegularFile(structureSetDir.resolve(otherId + ".json")),
                        setId + ": exclusion_zone references missing set " + otherSet);
                int chunkCount = ez.get("chunk_count").getAsInt();
                assertTrue(chunkCount >= 1 && chunkCount <= 16,
                        setId + ": invalid exclusion_zone.chunk_count: " + chunkCount);
            }

            JsonArray entries = obj.getAsJsonArray("structures");
            assertNotNull(entries, setId + ": missing structures array");
            assertFalse(entries.isEmpty(), setId + ": empty structures array");

            Set<String> setMembers = new HashSet<>();
            for (JsonElement el : entries) {
                JsonObject entry = el.getAsJsonObject();
                String ref = entry.get("structure").getAsString();
                assertTrue(ref.startsWith("latexcraft:"), setId + ": expected latexcraft: structure ref, got " + ref);
                int weight = entry.get("weight").getAsInt();
                assertTrue(weight >= 1, setId + ": weight must be >= 1 for " + ref);
                String structId = ref.substring("latexcraft:".length());
                assertTrue(allDiskStructures.contains(structId), setId + ": references missing structure " + ref);
                assertTrue(setMembers.add(structId), setId + ": duplicate structure in set: " + structId);
                assertTrue(coveredStructures.add(structId), "Structure assigned to multiple sets: " + structId);
            }

            if (isLegacySet) {
                assertEquals(EXPECTED_STRUCTURE_SETS.get(setId), setMembers,
                        setId + ": legacy structure membership mismatch");
            }
        }

        assertTrue(foundSetIds.containsAll(EXPECTED_STRUCTURE_SETS.keySet()), "Missing legacy structure set ID(s)");
        assertEquals(206, coveredStructures.size(), "Expected all 206 structures across all 54 sets (140 legacy + 66 Wave 2 V3)");
        assertEquals(allDiskStructures, coveredStructures, "Every worldgen/structure/*.json on disk must be covered by a structure_set");

        // Verify zero salt collisions against every other mod's CristelLib placement config in the repo
        Path cristelRoot = repoRoot.resolve("config/cristellib");
        Map<Integer, String> otherModSalts = new HashMap<>();
        try (Stream<Path> walk = Files.walk(cristelRoot, 2)) {
            for (Path cfg : walk.filter(p -> p.getFileName().toString().equals("structure_placement_config.json5")).toList()) {
                String modDir = cfg.getParent().getFileName().toString();
                if ("latexcraft".equals(modDir)) {
                    continue;
                }
                String raw = Files.readString(cfg, StandardCharsets.UTF_8);
                Matcher m = SALT_ENTRY.matcher(raw);
                while (m.find()) {
                    otherModSalts.put(Integer.parseInt(m.group(1)), modDir);
                }
            }
        }
        for (int salt : salts) {
            assertFalse(otherModSalts.containsKey(salt),
                    "LatexCraft structure_set salt " + salt + " collides with CristelLib config for mod '"
                            + otherModSalts.get(salt) + "'");
        }
    }

    @Test
    void cristelLibConfigsMaintainOneToOneParityWithAllThirtyFiveStructureSetsAndOneHundredFortyStructures() throws IOException {
        Path placementPath = cristelDir.resolve("structure_placement_config.json5");
        Path togglePath = cristelDir.resolve("structure_toggle_config.json5");

        assertTrue(Files.isRegularFile(placementPath), "Missing " + placementPath);
        assertTrue(Files.isRegularFile(togglePath), "Missing " + togglePath);

        String placementRaw = readUtf8NoBom(placementPath);
        String toggleRaw = readUtf8NoBom(togglePath);
        assertTrue(placementRaw.contains("Automatically generated by Cristel Lib"),
                "structure_placement_config.json5 missing CristelLib header");
        assertTrue(toggleRaw.contains("Automatically generated by Cristel Lib"),
                "structure_toggle_config.json5 missing CristelLib header");

        JsonObject placementCfg = parseJson5Object(placementRaw, placementPath);
        JsonObject toggleCfg = parseJson5Object(toggleRaw, togglePath);

        Set<String> expectedSetIds = new HashSet<>();
        int totalEnabledStructures = 0;
        try (Stream<Path> walk = Files.list(structureSetDir)) {
            for (Path ssPath : walk.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList()) {
                String fn = ssPath.getFileName().toString();
                String setId = fn.substring(0, fn.length() - ".json".length());
                expectedSetIds.add(setId);

                JsonObject ssObj = parseJsonNoBom(ssPath);
                JsonObject pl = ssObj.getAsJsonObject("placement");

                assertTrue(placementCfg.has(setId),
                        "CristelLib structure_placement_config.json5 missing set: " + setId);
                JsonObject cPl = placementCfg.getAsJsonObject(setId);
                assertEquals(Set.of("salt", "separation", "spacing"), cPl.keySet(),
                        "Unexpected placement keys in CristelLib config for " + setId);
                assertEquals(pl.get("salt").getAsInt(), cPl.get("salt").getAsInt(),
                        "CristelLib salt mismatch for " + setId);
                assertEquals(pl.get("spacing").getAsInt(), cPl.get("spacing").getAsInt(),
                        "CristelLib spacing mismatch for " + setId);
                assertEquals(pl.get("separation").getAsInt(), cPl.get("separation").getAsInt(),
                        "CristelLib separation mismatch for " + setId);

                assertTrue(toggleCfg.has(setId),
                        "CristelLib structure_toggle_config.json5 missing set: " + setId);
                JsonObject cTog = toggleCfg.getAsJsonObject(setId);
                Set<String> expectedMembers = new HashSet<>();
                for (JsonElement stEl : ssObj.getAsJsonArray("structures")) {
                    String sId = stEl.getAsJsonObject().get("structure").getAsString().substring("latexcraft:".length());
                    expectedMembers.add(sId);
                    assertTrue(cTog.has(sId) && cTog.get(sId).isJsonPrimitive() && cTog.get(sId).getAsBoolean(),
                            "CristelLib toggle config missing or disabled structure '" + sId + "' in set '" + setId + "'");
                    totalEnabledStructures++;
                }
                assertEquals(expectedMembers, cTog.keySet(),
                        "CristelLib toggle config member mismatch for " + setId);
            }
        }

        assertEquals(54, expectedSetIds.size(), "Expected 54 structure sets (35 legacy + 19 Wave 2 V3)");
        assertEquals(206, totalEnabledStructures, "Expected 206 enabled structures in CristelLib toggle config (140 legacy + 66 Wave 2 V3)");
        assertEquals(expectedSetIds, placementCfg.keySet(),
                "CristelLib structure_placement_config.json5 has extra or missing structure sets");
        assertEquals(expectedSetIds, toggleCfg.keySet(),
                "CristelLib structure_toggle_config.json5 has extra or missing structure sets");
    }

    @Test
    void existingStructuresAndAnyHasStructureBiomeTagsOnDiskAreValidAndCovered() throws IOException {
        Path biomeDir = dataRoot.resolve("worldgen/biome");
        assertTrue(Files.isDirectory(biomeDir), "Missing biome dir: " + biomeDir);
        Set<String> diskBiomes = new HashSet<>();
        try (Stream<Path> walk = Files.list(biomeDir)) {
            for (Path bp : walk.filter(p -> p.getFileName().toString().endsWith(".json")).toList()) {
                String fn = bp.getFileName().toString();
                diskBiomes.add("latexcraft:" + fn.substring(0, fn.length() - ".json".length()));
            }
        }
        assertTrue(diskBiomes.size() >= 10, "Expected at least 10 Latex Dimension biomes on disk, found " + diskBiomes.size());

        Set<String> validBiomes = new HashSet<>(diskBiomes);
        validBiomes.addAll(TRACK_D_BIOMES);

        Path hasStructureDir = dataRoot.resolve("tags/worldgen/biome/has_structure");
        if (Files.isDirectory(hasStructureDir)) {
            try (Stream<Path> walk = Files.list(hasStructureDir)) {
                for (Path tagPath : walk.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList()) {
                    String fn = tagPath.getFileName().toString();
                    String tagId = fn.substring(0, fn.length() - ".json".length());
                    JsonObject tagObj = parseJsonNoBom(tagPath);
                    assertTrue(tagObj.has("replace") && !tagObj.get("replace").getAsBoolean(),
                            tagId + ": biome tag must set \"replace\": false");
                    JsonArray values = tagObj.getAsJsonArray("values");
                    assertNotNull(values, tagId + ": missing values array");
                    assertFalse(values.isEmpty(), tagId + ": values array must not be empty");
                    Set<String> seen = new HashSet<>();
                    for (JsonElement el : values) {
                        String biomeId = el.isJsonPrimitive()
                                ? el.getAsString()
                                : el.getAsJsonObject().get("id").getAsString();
                        assertTrue(validBiomes.contains(biomeId),
                                tagId + ": references unknown biome '" + biomeId + "'");
                        assertTrue(seen.add(biomeId), tagId + ": duplicate biome '" + biomeId + "'");
                    }
                }
            }
        }

        // Verify every worldgen/structure/*.json currently present on disk is covered by one of the 54 sets
        Set<String> allSetMembers = new HashSet<>();
        try (Stream<Path> walk = Files.list(structureSetDir)) {
            for (Path ssPath : walk.filter(p -> p.getFileName().toString().endsWith(".json")).toList()) {
                JsonObject ssObj = parseJsonNoBom(ssPath);
                for (JsonElement stEl : ssObj.getAsJsonArray("structures")) {
                    allSetMembers.add(stEl.getAsJsonObject().get("structure").getAsString().substring("latexcraft:".length()));
                }
            }
        }
        for (Set<String> legacyMembers : EXPECTED_STRUCTURE_SETS.values()) {
            assertTrue(allSetMembers.containsAll(legacyMembers), "Missing legacy structure(s) from structure_sets");
        }
        Path structuresDir = dataRoot.resolve("worldgen/structure");
        assertTrue(Files.isDirectory(structuresDir), "Missing structures dir: " + structuresDir);
        try (Stream<Path> walk = Files.list(structuresDir)) {
            for (Path sp : walk.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList()) {
                String fn = sp.getFileName().toString();
                String structId = fn.substring(0, fn.length() - ".json".length());
                assertTrue(allSetMembers.contains(structId),
                        "Structure on disk is not wired into any of the 54 structure_sets: " + structId);

                JsonObject sObj = parseJsonNoBom(sp);
                JsonElement biomesEl = sObj.get("biomes");
                assertNotNull(biomesEl, structId + ": missing biomes field");
                if (biomesEl.isJsonPrimitive()) {
                    String ref = biomesEl.getAsString();
                    if (ref.startsWith("#latexcraft:")) {
                        String rel = ref.substring("#latexcraft:".length()) + ".json";
                        Path tagFile = dataRoot.resolve("tags/worldgen/biome").resolve(rel);
                        assertTrue(Files.isRegularFile(tagFile),
                                structId + ": references missing biome tag " + ref + " (" + tagFile + ")");
                    } else {
                        assertTrue(validBiomes.contains(ref), structId + ": unknown biome " + ref);
                    }
                } else if (biomesEl.isJsonArray()) {
                    for (JsonElement bEl : biomesEl.getAsJsonArray()) {
                        assertTrue(validBiomes.contains(bEl.getAsString()),
                                structId + ": unknown biome in array: " + bEl.getAsString());
                    }
                }
            }
        }
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && raw[0] == (byte) 0xEF
                        && raw[1] == (byte) 0xBB
                        && raw[2] == (byte) 0xBF,
                "File must not have UTF-8 BOM: " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        String text = readUtf8NoBom(path);
        JsonElement el = JsonParser.parseString(text);
        assertTrue(el.isJsonObject(), "Expected JSON object in " + path);
        return el.getAsJsonObject();
    }

    private static JsonObject parseJson5Object(String raw, Path path) {
        String cleaned = BLOCK_COMMENT.matcher(raw).replaceAll("");
        cleaned = LINE_COMMENT.matcher(cleaned).replaceAll("");
        JsonElement el = JsonParser.parseString(cleaned);
        assertTrue(el.isJsonObject(), "Expected JSON5 object in " + path);
        return el.getAsJsonObject();
    }
}
