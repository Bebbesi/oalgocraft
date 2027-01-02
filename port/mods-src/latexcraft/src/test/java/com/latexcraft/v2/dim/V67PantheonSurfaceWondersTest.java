package com.latexcraft.v2.dim;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import java.io.BufferedInputStream;
import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import java.util.zip.GZIPInputStream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Exhaustive standalone verification suite for Wave v1.0.67 ("The Eternal Sovereign Masterpiece")
 * Batch 2/3 Surface, Aquatic &amp; Sky Wonders #134-#140 (reaching 140/140 Structures):
 * {@code velvet_royal_stables_pavilion}, {@code abyssal_manta_harbor_pier},
 * {@code obsidian_sky_citadel_gate}, {@code amethyst_crystal_botanical_dome},
 * {@code crimson_obsidian_bathhouse}, {@code pearlescent_grand_pagoda_bridge}, and Finale Monument
 * #140 {@code citadel_pantheon_hall_of_heroes} (with 10 Sovereign Honor Plinths!).
 *
 * <p>Strictly verifies Native MC 26.4 Option A NBT format ({@code DataVersion=5136}, lowercase
 * palette {@code "id"} / {@code "properties"}, forbidding legacy {@code "Name"} / {@code "Properties"}),
 * exact dimensions {@code <=32^3}, live block/item/entity registry parity, {@code float=0} 6-neighbor
 * BFS from {@code y=0}, 3D player walkability reaching all 21/21 chests, valid tank/spawner/light/stair
 * invariants, exact 10 Sovereign Plinths on Monument #140, {@code "replace": false} biome tags, and
 * MC 26.4 singular {@code modifier}/{@code condition} Age 9+ loot tables under {@code loot_table/chests/v67/}.
 */
class V67PantheonSurfaceWondersTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_VANILLA_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> ALL_7_WONDERS = List.of(
            "velvet_royal_stables_pavilion",
            "abyssal_manta_harbor_pier",
            "obsidian_sky_citadel_gate",
            "amethyst_crystal_botanical_dome",
            "crimson_obsidian_bathhouse",
            "pearlescent_grand_pagoda_bridge",
            "citadel_pantheon_hall_of_heroes"
    );

    private static final Map<String, int[]> EXPECTED_DIMS = Map.of(
            "velvet_royal_stables_pavilion", new int[]{27, 19, 23},
            "abyssal_manta_harbor_pier", new int[]{29, 23, 21},
            "obsidian_sky_citadel_gate", new int[]{29, 29, 19},
            "amethyst_crystal_botanical_dome", new int[]{25, 25, 25},
            "crimson_obsidian_bathhouse", new int[]{27, 20, 23},
            "pearlescent_grand_pagoda_bridge", new int[]{31, 27, 17},
            "citadel_pantheon_hall_of_heroes", new int[]{31, 27, 25}
    );

    private static final Map<String, int[]> WALK_STARTS = Map.of(
            "velvet_royal_stables_pavilion", new int[]{13, 6, 21},
            "abyssal_manta_harbor_pier", new int[]{1, 6, 10},
            "obsidian_sky_citadel_gate", new int[]{14, 6, 17},
            "amethyst_crystal_botanical_dome", new int[]{12, 6, 23},
            "crimson_obsidian_bathhouse", new int[]{13, 6, 21},
            "pearlescent_grand_pagoda_bridge", new int[]{1, 6, 8},
            "citadel_pantheon_hall_of_heroes", new int[]{15, 6, 23}
    );

    private static final Map<String, Set<String>> EXPECTED_BIOMES = Map.of(
            "velvet_royal_stables_pavilion", Set.of(
                    "latexcraft:velvet_rubber_forest",
                    "latexcraft:amethyst_crystal_savanna",
                    "latexcraft:containment_citadel_grounds"
            ),
            "abyssal_manta_harbor_pier", Set.of(
                    "latexcraft:latex_basin",
                    "latexcraft:pearlescent_latex_marsh",
                    "latexcraft:bioluminescent_abyss_canyon"
            ),
            "obsidian_sky_citadel_gate", Set.of(
                    "latexcraft:obsidian_spire_highlands",
                    "latexcraft:containment_citadel_grounds"
            ),
            "amethyst_crystal_botanical_dome", Set.of(
                    "latexcraft:amethyst_crystal_savanna",
                    "latexcraft:metallic_canopy_glades",
                    "latexcraft:velvet_rubber_forest"
            ),
            "crimson_obsidian_bathhouse", Set.of(
                    "latexcraft:crimson_resin_grottos",
                    "latexcraft:rubber_wastes",
                    "latexcraft:obsidian_spire_highlands"
            ),
            "pearlescent_grand_pagoda_bridge", Set.of(
                    "latexcraft:pearlescent_latex_marsh",
                    "latexcraft:latex_basin",
                    "latexcraft:metallic_canopy_glades"
            ),
            "citadel_pantheon_hall_of_heroes", Set.of(
                    "latexcraft:containment_citadel_grounds",
                    "latexcraft:obsidian_spire_highlands",
                    "latexcraft:amethyst_crystal_savanna"
            )
    );

    private static final Set<String> FORBIDDEN_BLOCKS = Set.of(
            "latexcraft:latex_tank_medium",
            "latexcraft:latex_tank_large",
            "latexcraft:latex_tank_giant",
            "latexcraft:latex_tree_seeds",
            "latexcraft:latex_tree_sapling",
            "latexcraft:latex_tree_fruit_block",
            "minecraft:chain"
    );

    private static final Set<String> VALID_TANK_LIQUIDS = Set.of("black_latex", "white_latex", "goo");

    private static final Set<String> PASSABLE_FOR_WALK = Set.of(
            "minecraft:air",
            "latexcraft:cell_light_strip",
            "latexcraft:hanging_goo_tendril",
            "latexcraft:weeping_crystal_curtain",
            "latexcraft:weeping_rose_willow_vines",
            "latexcraft:glowing_banyan_roots",
            "latexcraft:glowing_spore_blossom_hanging",
            "latexcraft:crimson_hanging_lantern_vine",
            "latexcraft:rose_crystal_spire",
            "latexcraft:crimson_velvet_cap_fungus",
            "latexcraft:abyssal_sea_fan_tall",
            "latexcraft:crystal_reed_stalk",
            "latexcraft:velvet_orchid_cluster",
            "latexcraft:bioluminescent_tall_fern",
            "latexcraft:luminous_jelly_cap_mushroom",
            "latexcraft:pearlescent_river_pebbles",
            "latexcraft:giant_crystal_anemone",
            "latexcraft:abyssal_tube_worm_colony",
            "latexcraft:resin_lotus",
            "latexcraft:floating_lotus_lantern",
            "latexcraft:glowing_latex_coral_fan",
            "latexcraft:latex_crystal_chandelier",
            "latexcraft:velvet_curtain_drape",
            "latexcraft:hanging_velvet_drape_arch",
            "latexcraft:bioluminescent_hanging_lantern",
            "latexcraft:velvet_royal_rug_carpet",
            "latexcraft:gilded_wall_sconce"
    );

    private static final Map<String, int[]> OPPOSITE_DELTA = Map.of(
            "north", new int[]{0, 0, 1},
            "south", new int[]{0, 0, -1},
            "east", new int[]{-1, 0, 0},
            "west", new int[]{1, 0, 0},
            "up", new int[]{0, -1, 0},
            "down", new int[]{0, 1, 0}
    );

    private static Path assetsRoot;
    private static Path dataRoot;
    private static Set<String> registeredLatexBlocks;
    private static Set<String> registeredLatexItems;
    private static Set<String> registeredLatexEntities;
    private static Map<String, ParsedTemplate> templates;

    @BeforeAll
    static void loadAllWondersAndRegistries() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");

        registeredLatexBlocks = new HashSet<>();
        for (String id : ModIds.BLOCK_IDS) {
            registeredLatexBlocks.add("latexcraft:" + id);
        }
        registeredLatexBlocks.add("latexcraft:" + ModIds.LIQUID_LATEX_BLOCK);
        for (String id : ModIdsV2.BLOCK_IDS) {
            registeredLatexBlocks.add("latexcraft:" + id);
        }

        registeredLatexItems = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            walk.filter(p -> p.toString().endsWith(".json"))
                    .forEach(p -> {
                        String fn = p.getFileName().toString();
                        registeredLatexItems.add("latexcraft:" + fn.substring(0, fn.length() - 5));
                    });
        }

        registeredLatexEntities = new HashSet<>();
        for (String id : ModIds.ENTITY_IDS) {
            registeredLatexEntities.add("latexcraft:" + id);
        }
        for (String id : ModIdsV2.ENTITY_IDS) {
            registeredLatexEntities.add("latexcraft:" + id);
        }

        templates = new LinkedHashMap<>();
        for (String id : ALL_7_WONDERS) {
            Path p = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(p), "Missing wonder NBT: " + p);
            templates.put(id, parseNbt(id, p));
        }
    }

    // -------------------------------------------------------------------------
    // 1. Native MC 26.4 Option A NBT Schema, Exact Bounds & V8 Showcase Parity
    // -------------------------------------------------------------------------

    @Test
    void allSevenWondersUseNativeMc264NbtSchemaValidBlocksAndShowcaseV66Content() {
        assertEquals(7, templates.size());
        Set<String> allUsedBlocks = new HashSet<>();
        for (ParsedTemplate t : templates.values()) {
            assertEquals(MC_26_4_DATA_VERSION, t.dataVersion, t.name + ": expected MC 26.4 DataVersion 5136");
            int[] exp = EXPECTED_DIMS.get(t.name);
            assertEquals(exp[0], t.sx, t.name + ": unexpected X dimension");
            assertEquals(exp[1], t.sy, t.name + ": unexpected Y dimension");
            assertEquals(exp[2], t.sz, t.name + ": unexpected Z dimension");
            assertTrue(t.sx <= 32 && t.sy <= 32 && t.sz <= 32, t.name + ": exceeds 32^3");
            assertFalse(t.palette.isEmpty(), t.name + ": empty palette");
            assertFalse(t.grid.isEmpty(), t.name + ": empty blocks");

            for (PaletteEntry pe : t.palette) {
                allUsedBlocks.add(pe.id);
                assertFalse(pe.hadLegacyKeys,
                        t.name + ": palette MUST use Native MC 26.4 lowercase 'id'/'properties', NOT 'Name'/'Properties': " + pe.id);
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.id),
                        t.name + ": forbidden block in palette: " + pe.id);
                if ("latexcraft:vulcanized_basalt".equals(pe.id)) {
                    assertFalse(pe.props.containsKey("axis"),
                            t.name + ": plain vulcanized_basalt must NEVER carry 'axis'");
                }
                if ("latexcraft:latex_tank_small".equals(pe.id)) {
                    assertTrue(VALID_TANK_LIQUIDS.contains(pe.props.get("liquid")),
                            t.name + ": invalid latex_tank_small liquid state: " + pe.props.get("liquid"));
                }
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredLatexBlocks.contains(pe.id),
                            t.name + ": unregistered latexcraft block in palette: " + pe.id);
                } else if (pe.id.startsWith("minecraft:")) {
                    assertTrue(VALID_VANILLA_ID.matcher(pe.id).matches(),
                            t.name + ": malformed vanilla block ID: " + pe.id);
                } else {
                    throw new AssertionError(t.name + ": unexpected block namespace: " + pe.id);
                }
            }
        }
        // Verify Batch 2/3 collectively showcases ALL 10 ModDecorV8 + ALL 8 ModNatureV8 blocks!
        for (String showcase : List.of(
                "latexcraft:obsidian_pipe_organ",
                "latexcraft:velvet_royal_rug_carpet",
                "latexcraft:amethyst_crystal_globe",
                "latexcraft:chrome_specimen_display_case",
                "latexcraft:gilded_wall_sconce",
                "latexcraft:obsidian_arched_window_frame",
                "latexcraft:bioluminescent_bonsai_pot",
                "latexcraft:velvet_cushion_ottoman",
                "latexcraft:chrome_control_console_desk",
                "latexcraft:rose_quartz_pedestal_table",
                "latexcraft:velvet_mossy_obsidian",
                "latexcraft:rose_quartz_veined_slate",
                "latexcraft:amethyst_geode_bricks",
                "latexcraft:glowing_spore_blossom_hanging",
                "latexcraft:abyssal_sea_fan_tall",
                "latexcraft:crystal_reed_stalk",
                "latexcraft:obsidian_crystal_cluster_tall",
                "latexcraft:crimson_velvet_cap_fungus"
        )) {
            assertTrue(allUsedBlocks.contains(showcase),
                    "Expected v1.0.67 wonders #134-#140 to showcase " + showcase);
        }
    }

    // -------------------------------------------------------------------------
    // 2. Zero Floating Blocks (float=0), 10 Pantheon Plinths & 3D Walkability
    // -------------------------------------------------------------------------

    @Test
    void allSevenWondersHaveZeroFloatingBlocksTenPantheonPlinthsAndReachableChests() {
        int totalChests = 0;
        int totalSpawners = 0;

        for (ParsedTemplate t : templates.values()) {
            Set<PosKey> nonAir = new HashSet<>();
            ArrayDeque<PosKey> q = new ArrayDeque<>();
            Set<PosKey> visited = new HashSet<>();
            for (Map.Entry<PosKey, PlacedBlock> e : t.grid.entrySet()) {
                String id = e.getValue().palette.id;
                if (!"minecraft:air".equals(id) && !"minecraft:structure_void".equals(id)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        visited.add(e.getKey());
                        q.add(e.getKey());
                    }
                }
            }
            assertFalse(visited.isEmpty(), t.name + ": missing y=0 foundation");
            while (!q.isEmpty()) {
                PosKey c = q.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    PosKey nb = new PosKey(c.x + d[0], c.y + d[1], c.z + d[2]);
                    if (nonAir.contains(nb) && visited.add(nb)) {
                        q.add(nb);
                    }
                }
            }
            Set<PosKey> floating = new HashSet<>(nonAir);
            floating.removeAll(visited);
            assertTrue(floating.isEmpty(),
                    t.name + ": found " + floating.size() + " floating blocks, sample=" + floating.stream().limit(5).toList());

            int chests = 0;
            int lights = 0;
            int sovereignPlinths = 0;
            boolean hasSummonAltar = false;
            List<PosKey> chestCoords = new ArrayList<>();
            for (Map.Entry<PosKey, PlacedBlock> e : t.grid.entrySet()) {
                PosKey p = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().beNbt;

                switch (pe.id) {
                    case "latexcraft:cell_light_strip" -> {
                        lights++;
                        int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                        assertNotNull(d, t.name + ": bad light facing at " + p);
                        String sup = t.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                        assertFalse("minecraft:air".equals(sup) || sup.endsWith("_stairs") || sup.endsWith("_window")
                                        || sup.contains("glass") || sup.endsWith("_window_frame"),
                                t.name + ": light at " + p + " lacks solid opaque support: " + sup);
                    }
                    case "latexcraft:latex_tank_small" -> {
                        assertNotNull(be, t.name + ": latex_tank_small missing BE NBT at " + p);
                        assertEquals("latexcraft:latex_tank_be", be.get("id"));
                        assertEquals((byte) 1, be.get("Assembled"));
                        assertEquals(0, ((Number) be.get("MasterOffsetX")).intValue());
                        assertEquals(0, ((Number) be.get("MasterOffsetZ")).intValue());
                    }
                    case "minecraft:spawner" -> {
                        totalSpawners++;
                        assertNotNull(be, t.name + ": spawner missing BE NBT at " + p);
                        assertEquals("minecraft:mob_spawner", be.get("id"));
                        assertTrue(((Number) be.get("SpawnCount")).intValue() <= 2);
                        assertTrue(((Number) be.get("MaxNearbyEntities")).intValue() <= 4);
                        assertTrue(((Number) be.get("MinSpawnDelay")).intValue() >= 200);
                        @SuppressWarnings("unchecked")
                        Map<String, Object> sd = (Map<String, Object>) be.get("SpawnData");
                        @SuppressWarnings("unchecked")
                        Map<String, Object> ent = (Map<String, Object>) sd.get("entity");
                        assertTrue(registeredLatexEntities.contains(String.valueOf(ent.get("id"))),
                                t.name + ": spawner references unregistered entity " + ent.get("id"));
                    }
                    case "minecraft:chest" -> {
                        chests++;
                        totalChests++;
                        chestCoords.add(p);
                        assertEquals("minecraft:air", t.blockId(p.x, p.y + 1, p.z),
                                t.name + ": chest blocked above at " + p);
                        assertNotNull(be, t.name + ": chest missing BE NBT at " + p);
                        assertEquals("latexcraft:chests/v67/" + t.name, be.get("LootTable"),
                                t.name + ": chest must reference latexcraft:chests/v67/" + t.name);
                    }
                    case "latexcraft:obsidian_relic_pedestal" -> sovereignPlinths++;
                    case "latexcraft:sovereign_summon_altar" -> hasSummonAltar = true;
                    default -> {
                        if (pe.id.endsWith("_stairs") && "bottom".equals(pe.props.get("half"))) {
                            for (int dy = 1; dy <= 2; dy++) {
                                String ab = t.blockId(p.x, p.y + dy, p.z);
                                assertTrue("minecraft:air".equals(ab) || "latexcraft:cell_light_strip".equals(ab),
                                        t.name + ": stair headroom blocked at " + p + " +" + dy + " by " + ab);
                            }
                        }
                    }
                }
            }
            assertEquals(3, chests, t.name + ": expected 3 loot chests");
            assertTrue(lights >= 6, t.name + ": expected >=6 wall-backed cell_light_strips, got " + lights);
            if ("citadel_pantheon_hall_of_heroes".equals(t.name)) {
                assertEquals(10, sovereignPlinths,
                        "Monument #140 citadel_pantheon_hall_of_heroes must have exact 10 Sovereign Honor Plinths");
                assertTrue(hasSummonAltar,
                        "Monument #140 citadel_pantheon_hall_of_heroes must feature latexcraft:sovereign_summon_altar");
            }

            // 3D Player Walkability BFS reaching all 3 chests
            int[] st = WALK_STARTS.get(t.name);
            PosKey start = new PosKey(st[0], st[1], st[2]);
            ArrayDeque<PosKey> wq = new ArrayDeque<>();
            Set<PosKey> walked = new HashSet<>();
            wq.add(start);
            walked.add(start);
            while (!wq.isEmpty()) {
                PosKey c = wq.poll();
                for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                    for (int dy = -1; dy <= 1; dy++) {
                        PosKey n = new PosKey(c.x + d[0], c.y + dy, c.z + d[1]);
                        if (walked.contains(n) || n.x < 0 || n.x >= t.sx || n.y < 1 || n.y >= t.sy - 1 || n.z < 0 || n.z >= t.sz) {
                            continue;
                        }
                        String below = t.blockId(n.x, n.y - 1, n.z);
                        String feet = t.blockId(n.x, n.y, n.z);
                        String head = t.blockId(n.x, n.y + 1, n.z);
                        boolean solidFloor = !PASSABLE_FOR_WALK.contains(below)
                                && !"latexcraft:liquid_goo_block".equals(below)
                                && !"latexcraft:white_liquid_latex_block".equals(below)
                                && !"latexcraft:black_liquid_latex_block".equals(below);
                        if (solidFloor && PASSABLE_FOR_WALK.contains(feet) && PASSABLE_FOR_WALK.contains(head)) {
                            if (dy == 1 && !PASSABLE_FOR_WALK.contains(t.blockId(c.x, c.y + 2, c.z))) {
                                continue;
                            }
                            walked.add(n);
                            wq.add(n);
                        }
                    }
                }
            }
            for (PosKey cp : chestCoords) {
                boolean adj = false;
                for (int dx = -1; dx <= 1 && !adj; dx++) {
                    for (int dz = -1; dz <= 1 && !adj; dz++) {
                        if (Math.abs(dx) + Math.abs(dz) > 1) continue;
                        for (int dy = -1; dy <= 1; dy++) {
                            if (walked.contains(new PosKey(cp.x + dx, cp.y + dy, cp.z + dz))) {
                                adj = true;
                                break;
                            }
                        }
                    }
                }
                assertTrue(adj, t.name + ": chest unreachable on foot at " + cp);
            }
        }
        assertEquals(21, totalChests, "Expected 21 chests across all 7 wonders");
        assertEquals(14, totalSpawners, "Expected 14 TPS-capped spawners across all 7 wonders");
    }

    // -------------------------------------------------------------------------
    // 3. Structure, Template Pool, Biome Tag ("replace": false) & v67 Loot Tables
    // -------------------------------------------------------------------------

    @Test
    void worldgenJsonsBiomeTagsAndV67LootTablesAreValidMc264NoBom() throws IOException {
        Set<String> allLootItems = new HashSet<>();
        for (String id : ALL_7_WONDERS) {
            // Structure JSON
            JsonObject struct = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            assertEquals("minecraft:jigsaw", struct.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, struct.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, struct.get("start_pool").getAsString());
            assertEquals("ignore_waterlogging", struct.get("liquid_settings").getAsString());
            assertEquals("surface_structures", struct.get("step").getAsString());
            assertEquals("WORLD_SURFACE_WG", struct.get("project_start_to_heightmap").getAsString());
            assertEquals("beard_thin", struct.get("terrain_adaptation").getAsString());
            assertEquals(-5, struct.getAsJsonObject("start_height").get("absolute").getAsInt(),
                    id + ": surface start_height must be -5");
            for (JsonElement spEl : struct.getAsJsonObject("spawn_overrides").getAsJsonObject("monster").getAsJsonArray("spawns")) {
                JsonObject sp = spEl.getAsJsonObject();
                assertTrue(registeredLatexEntities.contains(sp.get("type").getAsString()),
                        id + ": unregistered entity in spawn_overrides: " + sp.get("type").getAsString());
                assertTrue(sp.has("count") && !sp.has("minCount") && !sp.has("maxCount"));
            }

            // Template Pool JSON
            JsonObject pool = parseJsonNoBom(dataRoot.resolve("worldgen/template_pool/" + id + ".json"));
            JsonObject elem = pool.getAsJsonArray("elements").get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("latexcraft:" + id, elem.get("location").getAsString());
            assertEquals("rigid", elem.get("projection").getAsString());

            // Biome Tag JSON (strictly "replace": false!)
            JsonObject tag = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/has_structure/" + id + ".json"));
            assertFalse(tag.get("replace").getAsBoolean(), id + ": has_structure tag MUST have replace: false");
            Set<String> biomes = new HashSet<>();
            for (JsonElement el : tag.getAsJsonArray("values")) {
                biomes.add(el.isJsonPrimitive() ? el.getAsString() : el.getAsJsonObject().get("id").getAsString());
            }
            com.latexcraft.v3.V3TestRegistrySupport.assertValidExpandedBiomeTag(
                    EXPECTED_BIOMES.get(id), biomes, dataRoot, id);

            // Loot Table under loot_table/chests/v67/<id>.json
            Path ltPath = dataRoot.resolve("loot_table/chests/v67/" + id + ".json");
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("latex_tree_seeds"), id + ": forbidden latex_tree_seeds in chest loot");
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\"") || raw.contains("\"conditions\""),
                    id + ": plural/legacy functions/conditions forbidden in MC 26.4 loot table");
            JsonObject lt = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:chest", lt.get("type").getAsString());
            assertEquals("latexcraft:chests/v67/" + id, lt.get("random_sequence").getAsString());
            for (JsonElement poolEl : lt.getAsJsonArray("pools")) {
                Set<String> seen = new HashSet<>();
                for (JsonElement entryEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemId = entryEl.getAsJsonObject().get("name").getAsString();
                    allLootItems.add(itemId);
                    assertTrue(seen.add(itemId), id + ": duplicate loot entry " + itemId);
                    if (itemId.startsWith("latexcraft:")) {
                        assertTrue(registeredLatexItems.contains(itemId), id + ": unregistered item " + itemId);
                    } else {
                        assertTrue(VALID_VANILLA_ID.matcher(itemId).matches(), id + ": invalid vanilla item " + itemId);
                    }
                }
            }
        }
        // Verify Age 9+ v67 loot showcases Mount Whistles/Lures + ALL 6 Music Discs + V8 Luxury Decor!
        for (String showcaseLoot : List.of(
                "latexcraft:velvet_bridle_whistle",
                "latexcraft:abyssal_manta_lure",
                "latexcraft:music_disc_velvet_twilight",
                "latexcraft:music_disc_abyssal_depths",
                "latexcraft:music_disc_obsidian_citadel",
                "latexcraft:music_disc_boss_sovereigns",
                "latexcraft:music_disc_crystal_caverns",
                "latexcraft:music_disc_eclipse_pantheon",
                "latexcraft:obsidian_pipe_organ",
                "latexcraft:amethyst_crystal_globe"
        )) {
            assertTrue(allLootItems.contains(showcaseLoot),
                    "Expected v1.0.67 Age 9+ loot to feature " + showcaseLoot);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers & Minimal Pure-Java GZIP NBT Reader
    // -------------------------------------------------------------------------

    private record PosKey(int x, int y, int z) {}
    private record PaletteEntry(String id, Map<String, String> props, boolean hadLegacyKeys) {}
    private record PlacedBlock(PaletteEntry palette, Map<String, Object> beNbt) {}

    private static final class ParsedTemplate {
        final String name;
        final int dataVersion, sx, sy, sz;
        final List<PaletteEntry> palette;
        final Map<PosKey, PlacedBlock> grid;

        ParsedTemplate(String name, int dataVersion, int sx, int sy, int sz,
                       List<PaletteEntry> palette, Map<PosKey, PlacedBlock> grid) {
            this.name = name;
            this.dataVersion = dataVersion;
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.palette = palette;
            this.grid = grid;
        }

        String blockId(int x, int y, int z) {
            PlacedBlock b = grid.get(new PosKey(x, y, z));
            return b == null ? "minecraft:air" : b.palette.id;
        }
    }

    @SuppressWarnings("unchecked")
    private static ParsedTemplate parseNbt(String name, Path path) throws IOException {
        byte[] gz = Files.readAllBytes(path);
        assertTrue(gz.length >= 2 && (gz[0] & 0xFF) == 0x1F && (gz[1] & 0xFF) == 0x8B, name + ": invalid GZIP");
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(new GZIPInputStream(new ByteArrayInputStream(gz))))) {
            assertEquals(10, in.readByte());
            readNbtString(in);
            root = (Map<String, Object>) readTagPayload(in, 10);
        }
        int dv = ((Number) root.get("DataVersion")).intValue();
        List<Number> sz = (List<Number>) root.get("size");
        List<Map<String, Object>> rawPal = (List<Map<String, Object>>) root.get("palette");
        List<PaletteEntry> pal = new ArrayList<>(rawPal.size());
        for (Map<String, Object> rp : rawPal) {
            boolean legacy = rp.containsKey("Name") || rp.containsKey("Properties");
            String id = rp.containsKey("id") ? String.valueOf(rp.get("id")) : String.valueOf(rp.get("Name"));
            Map<String, String> props = new HashMap<>();
            Map<String, Object> rawProps = (Map<String, Object>) (rp.containsKey("properties") ? rp.get("properties") : rp.get("Properties"));
            if (rawProps != null) {
                rawProps.forEach((k, v) -> props.put(k, String.valueOf(v)));
            }
            pal.add(new PaletteEntry(id, props, legacy));
        }
        List<Map<String, Object>> rawBlocks = (List<Map<String, Object>>) root.get("blocks");
        Map<PosKey, PlacedBlock> grid = new HashMap<>(rawBlocks.size() * 2);
        for (Map<String, Object> rb : rawBlocks) {
            List<Number> pos = (List<Number>) rb.get("pos");
            PosKey pk = new PosKey(pos.get(0).intValue(), pos.get(1).intValue(), pos.get(2).intValue());
            int st = ((Number) rb.get("state")).intValue();
            Map<String, Object> be = (Map<String, Object>) rb.get("nbt");
            assertFalse(grid.containsKey(pk), name + ": duplicate coord " + pk);
            grid.put(pk, new PlacedBlock(pal.get(st), be));
        }
        return new ParsedTemplate(name, dv, sz.get(0).intValue(), sz.get(1).intValue(), sz.get(2).intValue(), pal, grid);
    }

    private static String readNbtString(DataInputStream in) throws IOException {
        int len = in.readUnsignedShort();
        return new String(in.readNBytes(len), StandardCharsets.UTF_8);
    }

    private static Object readTagPayload(DataInputStream in, int type) throws IOException {
        return switch (type) {
            case 1 -> in.readByte();
            case 2 -> in.readShort();
            case 3 -> in.readInt();
            case 4 -> in.readLong();
            case 5 -> in.readFloat();
            case 6 -> in.readDouble();
            case 7 -> in.readNBytes(in.readInt());
            case 8 -> readNbtString(in);
            case 9 -> {
                int et = in.readByte();
                int len = in.readInt();
                List<Object> list = new ArrayList<>(Math.max(0, len));
                for (int i = 0; i < len; i++) list.add(readTagPayload(in, et));
                yield list;
            }
            case 10 -> {
                Map<String, Object> m = new LinkedHashMap<>();
                while (true) {
                    int ct = in.readByte();
                    if (ct == 0) break;
                    m.put(readNbtString(in), readTagPayload(in, ct));
                }
                yield m;
            }
            case 11 -> {
                int len = in.readInt();
                int[] arr = new int[len];
                for (int i = 0; i < len; i++) arr[i] = in.readInt();
                yield arr;
            }
            case 12 -> {
                int len = in.readInt();
                long[] arr = new long[len];
                for (int i = 0; i < len; i++) arr[i] = in.readLong();
                yield arr;
            }
            default -> throw new IOException("Unknown NBT tag type: " + type);
        };
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3 && bytes[0] == (byte) 0xEF && bytes[1] == (byte) 0xBB && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }
}
