package com.latexcraft.v2.dim;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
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
import java.util.Collections;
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
 * Standalone Native MC 26.4 ({@code DataVersion = 5136}, lowercase {@code id}/{@code properties}),
 * 3D topology ({@code float = 0}), multi-story 3D player walkability BFS, {@code "replace": false}
 * biome-tag, and {@code loot_table/chests/v65/} Age 9+ verification suite for Wave v1.0.65
 * Surface &amp; Sky Landmarks (#102-#106):
 * <ul>
 *   <li>{@code obsidian_sky_colossus_statue} (23x32x23)</li>
 *   <li>{@code crimson_alchemist_greenhouse} (25x22x21)</li>
 *   <li>{@code pearlescent_floating_market} (27x21x23)</li>
 *   <li>{@code amethyst_bell_tower_monastery} (21x32x21)</li>
 *   <li>{@code rubber_wastes_monorail_viaduct} (31x23x19)</li>
 * </ul>
 */
class V65SurfaceSkyLandmarksTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> LANDMARK_IDS = List.of(
            "obsidian_sky_colossus_statue",
            "crimson_alchemist_greenhouse",
            "pearlescent_floating_market",
            "amethyst_bell_tower_monastery",
            "rubber_wastes_monorail_viaduct"
    );

    private static final Map<String, Set<String>> EXPECTED_BIOMES = Map.of(
            "obsidian_sky_colossus_statue",
            Set.of("latexcraft:obsidian_spire_highlands", "latexcraft:containment_citadel_grounds"),
            "crimson_alchemist_greenhouse",
            Set.of("latexcraft:crimson_resin_grottos", "latexcraft:velvet_rubber_forest"),
            "pearlescent_floating_market",
            Set.of("latexcraft:pearlescent_latex_marsh", "latexcraft:latex_basin"),
            "amethyst_bell_tower_monastery",
            Set.of("latexcraft:amethyst_crystal_savanna", "latexcraft:obsidian_spire_highlands"),
            "rubber_wastes_monorail_viaduct",
            Set.of("latexcraft:rubber_wastes", "latexcraft:containment_citadel_grounds")
    );

    private static final Set<String> FORBIDDEN_MULTI_COLUMN_TANKS = Set.of(
            "latexcraft:latex_tank_medium",
            "latexcraft:latex_tank_large",
            "latexcraft:latex_tank_giant"
    );

    private static final Set<String> FORBIDDEN_BOSS_TREE_BLOCKS = Set.of(
            "latexcraft:latex_tree_seeds",
            "latexcraft:latex_tree_sapling",
            "latexcraft:latex_tree_fruit_block"
    );

    private static final Set<String> FORBIDDEN_LOW_TIER_LOOT = Set.of(
            "minecraft:stick",
            "minecraft:torch",
            "minecraft:dirt",
            "minecraft:cobblestone",
            "minecraft:rotten_flesh",
            "minecraft:bone",
            "minecraft:string",
            "latexcraft:latex_tree_seeds"
    );

    private static final Set<String> BAR_BLOCKS = Set.of(
            "latexcraft:industrial_steel_railing",
            "latexcraft:steel_prison_bars",
            "latexcraft:latex_prison_bars",
            "latexcraft:rubber_prison_bars"
    );

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "latexcraft:cell_light_strip",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:industrial_steel_railing",
            "latexcraft:steel_prison_bars",
            "latexcraft:tinted_containment_glass",
            "latexcraft:containment_glass",
            "latexcraft:rose_stained_glass_window",
            "latexcraft:violet_stained_glass_window",
            "latexcraft:glowing_goo_glass_tank_block",
            "latexcraft:obsidian_balustrade_railing"
    );

    private static final Set<String> VALID_LIQUIDS = Set.of(
            "latexcraft:liquid_goo_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:black_liquid_latex_block"
    );

    private static final Map<String, int[]> OPPOSITE_DELTA = Map.of(
            "north", new int[]{0, 0, 1},
            "south", new int[]{0, 0, -1},
            "east", new int[]{-1, 0, 0},
            "west", new int[]{1, 0, 0},
            "up", new int[]{0, -1, 0},
            "down", new int[]{0, 1, 0}
    );

    private static final Map<String, int[]> DIR_DELTA = Map.of(
            "north", new int[]{0, 0, -1},
            "south", new int[]{0, 0, 1},
            "east", new int[]{1, 0, 0},
            "west", new int[]{-1, 0, 0}
    );

    private static Path assetsRoot;
    private static Path dataRoot;
    private static Set<String> registeredLatexBlocks;
    private static Set<String> registeredLatexItems;
    private static Set<String> registeredLatexEntities;
    private static Map<String, ParsedTemplate> templates;

    @BeforeAll
    static void loadLandmarks() throws IOException {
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
        for (String id : LANDMARK_IDS) {
            Path p = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(p), "Missing landmark NBT: " + p);
            templates.put(id, parseNativeMc264Nbt(id, p));
        }
    }

    // -------------------------------------------------------------------------
    // 1. Native MC 26.4 Option A Schema (DataVersion=5136, lowercase id/properties)
    // -------------------------------------------------------------------------

    @Test
    void allFiveLandmarksUseNativeMc264SchemaWithin32CubeAndValidRegisteredBlocks() {
        for (ParsedTemplate t : templates.values()) {
            assertEquals(MC_26_4_DATA_VERSION, t.dataVersion, t.id + ": expected DataVersion 5136");
            assertTrue(t.sx > 0 && t.sx <= 32 && t.sy > 0 && t.sy <= 32 && t.sz > 0 && t.sz <= 32,
                    t.id + ": exceeds 32x32x32 (" + t.sx + "x" + t.sy + "x" + t.sz + ")");
            assertFalse(t.palette.isEmpty(), t.id + ": empty palette");
            assertFalse(t.grid.isEmpty(), t.id + ": empty blocks");

            for (int i = 0; i < t.palette.size(); i++) {
                PaletteEntry pe = t.palette.get(i);
                assertFalse(pe.hasLegacyKeys,
                        t.id + " palette[" + i + "]: legacy Name/Properties forbidden in MC 26.4");
                assertNotNull(pe.id, t.id + " palette[" + i + "]: missing lowercase 'id'");
                assertFalse(FORBIDDEN_MULTI_COLUMN_TANKS.contains(pe.id),
                        t.id + ": forbidden multi-column tank " + pe.id);
                assertFalse(FORBIDDEN_BOSS_TREE_BLOCKS.contains(pe.id),
                        t.id + ": forbidden boss tree block " + pe.id);
                if ("latexcraft:vulcanized_basalt".equals(pe.id)) {
                    assertFalse(pe.properties.containsKey("axis"),
                            t.id + ": plain vulcanized_basalt must never carry 'axis'");
                }
                if ("latexcraft:latex_tank_small".equals(pe.id)) {
                    String liq = pe.properties.get("liquid");
                    assertTrue("black_latex".equals(liq) || "white_latex".equals(liq) || "goo".equals(liq),
                            t.id + ": invalid latex_tank_small liquid property: " + liq);
                }
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredLatexBlocks.contains(pe.id), t.id + ": unregistered block " + pe.id);
                    String name = pe.id.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("blockstates/" + name + ".json")),
                            t.id + ": missing blockstate JSON for " + pe.id);
                } else if (pe.id.startsWith("minecraft:")) {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.id).matches(), t.id + ": malformed vanilla ID " + pe.id);
                    assertFalse("minecraft:chain".equals(pe.id), t.id + ": use minecraft:iron_chain in MC 26.4");
                } else {
                    throw new AssertionError(t.id + ": unexpected namespace " + pe.id);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 2. Zero Floating Blocks (float=0), Connected Bars, Lights, Tanks & Spawners
    // -------------------------------------------------------------------------

    @Test
    void allFiveLandmarksHaveZeroFloatingBlocksValidSupportsAndBlockEntities() {
        int totalChests = 0;
        int totalSpawners = 0;
        int totalTanks = 0;

        for (ParsedTemplate t : templates.values()) {
            Set<BlockPosKey> nonAir = new HashSet<>();
            ArrayDeque<BlockPosKey> q = new ArrayDeque<>();
            Set<BlockPosKey> vis = new HashSet<>();
            for (Map.Entry<BlockPosKey, PlacedBlock> e : t.grid.entrySet()) {
                if (!"minecraft:air".equals(e.getValue().palette.id)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        vis.add(e.getKey());
                        q.add(e.getKey());
                    }
                }
            }
            assertEquals(t.sx * t.sz, vis.size(), t.id + ": expected full solid y=0 foundation base");
            while (!q.isEmpty()) {
                BlockPosKey c = q.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    BlockPosKey nb = new BlockPosKey(c.x + d[0], c.y + d[1], c.z + d[2]);
                    if (nonAir.contains(nb) && vis.add(nb)) {
                        q.add(nb);
                    }
                }
            }
            assertEquals(nonAir.size(), vis.size(),
                    t.id + ": found " + (nonAir.size() - vis.size()) + " floating blocks");

            for (Map.Entry<BlockPosKey, PlacedBlock> e : t.grid.entrySet()) {
                BlockPosKey p = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().beNbt;

                if (BAR_BLOCKS.contains(pe.id)) {
                    boolean conn = "true".equals(pe.properties.get("north"))
                            || "true".equals(pe.properties.get("south"))
                            || "true".equals(pe.properties.get("east"))
                            || "true".equals(pe.properties.get("west"));
                    assertTrue(conn, t.id + ": isolated bar/railing at " + p);
                } else if ("latexcraft:cell_light_strip".equals(pe.id)) {
                    int[] d = OPPOSITE_DELTA.get(pe.properties.get("facing"));
                    assertNotNull(d, t.id + ": invalid cell_light_strip facing at " + p);
                    String sup = t.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            t.id + ": weak light support at " + p + " (" + sup + ")");
                } else if (pe.id.endsWith("_stairs") && "bottom".equals(pe.properties.get("half"))) {
                    assertEquals("minecraft:air", t.blockId(p.x, p.y + 1, p.z), t.id + ": stair blocked at " + p + "+1");
                    assertEquals("minecraft:air", t.blockId(p.x, p.y + 2, p.z), t.id + ": stair blocked at " + p + "+2");
                } else if ("latexcraft:latex_tank_small".equals(pe.id)) {
                    assertNotNull(be, t.id + ": latex_tank_small missing BE NBT at " + p);
                    assertEquals("latexcraft:latex_tank_be", be.get("id"));
                    assertEquals((byte) 1, be.get("Assembled"));
                    assertEquals(0, be.get("MasterOffsetX"));
                    assertEquals(0, be.get("MasterOffsetZ"));
                    if ("bottom".equals(pe.properties.get("part"))) {
                        totalTanks++;
                        assertEquals("latexcraft:latex_tank_small", t.blockId(p.x, p.y + 1, p.z));
                    }
                } else if ("minecraft:spawner".equals(pe.id)) {
                    totalSpawners++;
                    assertNotNull(be, t.id + ": spawner missing BE NBT at " + p);
                    assertEquals("minecraft:mob_spawner", be.get("id"));
                    assertTrue(((Number) be.get("SpawnCount")).intValue() <= 2);
                    assertTrue(((Number) be.get("MaxNearbyEntities")).intValue() <= 4);
                    assertTrue(((Number) be.get("MinSpawnDelay")).intValue() >= 200);
                    @SuppressWarnings("unchecked")
                    Map<String, Object> sd = (Map<String, Object>) be.get("SpawnData");
                    @SuppressWarnings("unchecked")
                    Map<String, Object> ent = (Map<String, Object>) sd.get("entity");
                    String entId = String.valueOf(ent.get("id"));
                    assertTrue(registeredLatexEntities.contains(entId),
                            t.id + ": spawner references unregistered entity " + entId);
                } else if ("minecraft:chest".equals(pe.id)) {
                    totalChests++;
                    assertEquals("minecraft:air", t.blockId(p.x, p.y + 1, p.z), t.id + ": chest blocked above at " + p);
                    int[] fd = DIR_DELTA.get(pe.properties.get("facing"));
                    assertNotNull(fd, t.id + ": invalid chest facing at " + p);
                    assertEquals("minecraft:air", t.blockId(p.x + fd[0], p.y, p.z + fd[2]),
                            t.id + ": chest front blocked at " + p);
                    assertEquals("minecraft:air", t.blockId(p.x + fd[0], p.y + 1, p.z + fd[2]),
                            t.id + ": chest front head blocked at " + p);
                    assertNotNull(be, t.id + ": chest missing BE NBT at " + p);
                    assertEquals("minecraft:chest", be.get("id"));
                    String lt = String.valueOf(be.get("LootTable"));
                    assertEquals("latexcraft:chests/v65/" + t.id, lt,
                            t.id + ": chest must reference latexcraft:chests/v65/" + t.id);
                }
            }
        }

        assertEquals(15, totalChests, "Expected 15 accessible Age 9+ loot chests across the 5 landmarks (3 each)");
        assertEquals(5, totalSpawners, "Expected 5 TPS-capped spawners across the 5 landmarks");
        assertEquals(4, totalTanks, "Expected 4 rotation-invariant small tanks across greenhouse & viaduct");
    }

    // -------------------------------------------------------------------------
    // 3. Multi-Story 3D Walkability BFS Reaching All 15/15 Chests & Upper Decks
    // -------------------------------------------------------------------------

    @Test
    void allFifteenChestsAndMultiStoryUpperDecksAreReachableByPlayerWalkabilityBfs() {
        Set<String> passable = Set.of(
                "minecraft:air",
                "latexcraft:cell_light_strip",
                "latexcraft:reinforced_prison_door",
                "latexcraft:hanging_velvet_drape_arch",
                "latexcraft:weeping_rose_willow_vines",
                "latexcraft:velvet_orchid_cluster",
                "latexcraft:giant_crystal_anemone",
                "latexcraft:bioluminescent_tall_fern",
                "latexcraft:crimson_resin_sapling_cluster",
                "latexcraft:luminous_jelly_cap_mushroom",
                "latexcraft:pearlescent_river_pebbles",
                "latexcraft:floating_lotus_lantern",
                "latexcraft:bioluminescent_lily_pad",
                "latexcraft:resin_lotus",
                "latexcraft:neon_containment_sign"
        );
        Set<String> nonStandFloor = new HashSet<>(passable);
        nonStandFloor.addAll(VALID_LIQUIDS);

        verifyWalkability("obsidian_sky_colossus_statue", new BlockPosKey(11, 6, 20), 3, 600, 23, passable, nonStandFloor);
        verifyWalkability("crimson_alchemist_greenhouse", new BlockPosKey(12, 6, 19), 3, 450, 11, passable, nonStandFloor);
        verifyWalkability("pearlescent_floating_market", new BlockPosKey(13, 6, 21), 3, 500, 11, passable, nonStandFloor);
        verifyWalkability("amethyst_bell_tower_monastery", new BlockPosKey(10, 6, 19), 3, 500, 19, passable, nonStandFloor);
        verifyWalkability("rubber_wastes_monorail_viaduct", new BlockPosKey(15, 6, 17), 3, 650, 14, passable, nonStandFloor);
    }

    // -------------------------------------------------------------------------
    // 4. Structures, Template Pools, Biome Tags ("replace": false) & v65 Loot
    // -------------------------------------------------------------------------

    @Test
    void worldgenStructuresPoolsBiomeTagsAndAge9V65LootTablesAreValidMc264() throws IOException {
        for (String id : LANDMARK_IDS) {
            // Template pool
            Path poolPath = dataRoot.resolve("worldgen/template_pool/" + id + ".json");
            assertTrue(Files.isRegularFile(poolPath), "Missing template_pool: " + poolPath);
            JsonObject pool = parseJsonNoBom(poolPath);
            assertEquals("minecraft:empty", pool.get("fallback").getAsString());
            JsonObject elem = pool.getAsJsonArray("elements").get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("minecraft:single_pool_element", elem.get("element_type").getAsString());
            assertEquals("latexcraft:" + id, elem.get("location").getAsString());
            assertEquals("rigid", elem.get("projection").getAsString());

            // Structure JSON
            Path structPath = dataRoot.resolve("worldgen/structure/" + id + ".json");
            assertTrue(Files.isRegularFile(structPath), "Missing structure JSON: " + structPath);
            JsonObject st = parseJsonNoBom(structPath);
            assertEquals("minecraft:jigsaw", st.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, st.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, st.get("start_pool").getAsString());
            assertEquals("surface_structures", st.get("step").getAsString());
            assertEquals("beard_thin", st.get("terrain_adaptation").getAsString());
            assertEquals("ignore_waterlogging", st.get("liquid_settings").getAsString());
            assertEquals("WORLD_SURFACE_WG", st.get("project_start_to_heightmap").getAsString());
            assertEquals(-5, st.getAsJsonObject("start_height").get("absolute").getAsInt());

            JsonArray spawns = st.getAsJsonObject("spawn_overrides").getAsJsonObject("monster").getAsJsonArray("spawns");
            assertTrue(spawns.size() >= 2);
            for (JsonElement el : spawns) {
                JsonObject sp = el.getAsJsonObject();
                String entId = sp.get("type").getAsString();
                assertTrue(registeredLatexEntities.contains(entId), id + ": unregistered spawn_override entity " + entId);
                assertTrue(sp.has("count"), id + ": MC 26.4 spawn_override must use 'count'");
                assertFalse(sp.has("minCount") || sp.has("maxCount"), id + ": legacy minCount/maxCount forbidden");
            }

            // Biome tag ("replace": false)
            Path tagPath = dataRoot.resolve("tags/worldgen/biome/has_structure/" + id + ".json");
            assertTrue(Files.isRegularFile(tagPath), "Missing biome tag: " + tagPath);
            JsonObject tag = parseJsonNoBom(tagPath);
            assertFalse(tag.get("replace").getAsBoolean(), id + ": biome tag must set replace=false");
            Set<String> biomes = new HashSet<>();
            for (JsonElement el : tag.getAsJsonArray("values")) {
                biomes.add(el.getAsString());
            }
            com.latexcraft.v3.V3TestRegistrySupport.assertValidExpandedBiomeTag(
                    EXPECTED_BIOMES.get(id), biomes, dataRoot, id);

            // Age 9+ v65 chest loot table
            Path ltPath = dataRoot.resolve("loot_table/chests/v65/" + id + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing v65 chest loot table: " + ltPath);
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("latex_tree_seeds"), id + ": boss seeds leaked into loot table");
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""),
                    id + ": legacy functions/function forbidden in MC 26.4");
            JsonObject lt = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:chest", lt.get("type").getAsString());
            assertEquals("latexcraft:chests/v65/" + id, lt.get("random_sequence").getAsString());
            JsonArray pools = lt.getAsJsonArray("pools");
            assertTrue(pools.size() >= 2);
            Set<String> seenAcross = new HashSet<>();
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    JsonObject entry = eEl.getAsJsonObject();
                    String itemId = entry.get("name").getAsString();
                    assertFalse(FORBIDDEN_LOW_TIER_LOOT.contains(itemId), id + ": low-tier filler " + itemId);
                    assertTrue(seenAcross.add(itemId), id + ": duplicate item across/within pools: " + itemId);
                    assertTrue(entry.get("weight").getAsInt() > 0, id + ": non-positive weight for " + itemId);
                    if (itemId.startsWith("latexcraft:")) {
                        assertTrue(registeredLatexItems.contains(itemId), id + ": unregistered item " + itemId);
                    } else {
                        assertTrue(VALID_MINECRAFT_ID.matcher(itemId).matches(), id + ": malformed vanilla item " + itemId);
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private void verifyWalkability(
            String id,
            BlockPosKey start,
            int expectedChests,
            int minWalkable,
            int minUpperY,
            Set<String> passable,
            Set<String> nonStandFloor
    ) {
        ParsedTemplate t = templates.get(id);
        assertNotNull(t);
        assertTrue(isStandable(t, start.x, start.y, start.z, passable, nonStandFloor),
                id + ": start position not standable " + start);

        Set<BlockPosKey> visited = new HashSet<>();
        ArrayDeque<BlockPosKey> queue = new ArrayDeque<>();
        visited.add(start);
        queue.add(start);
        while (!queue.isEmpty()) {
            BlockPosKey c = queue.poll();
            for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                for (int dy : new int[]{0, 1, -1}) {
                    int nx = c.x + d[0];
                    int ny = c.y + dy;
                    int nz = c.z + d[1];
                    BlockPosKey nb = new BlockPosKey(nx, ny, nz);
                    if (visited.contains(nb)) {
                        continue;
                    }
                    if (dy == 1 && !passable.contains(t.blockId(c.x, c.y + 2, c.z))) {
                        continue;
                    }
                    if (isStandable(t, nx, ny, nz, passable, nonStandFloor)) {
                        visited.add(nb);
                        queue.add(nb);
                    }
                }
            }
        }

        assertTrue(visited.size() >= minWalkable,
                id + ": walkable volume too small (" + visited.size() + " < " + minWalkable + ")");
        int maxY = visited.stream().mapToInt(BlockPosKey::y).max().orElse(0);
        assertTrue(maxY >= minUpperY,
                id + ": upper deck y>=" + minUpperY + " unreachable (maxY=" + maxY + ")");

        List<BlockPosKey> chests = t.grid.entrySet().stream()
                .filter(e -> "minecraft:chest".equals(e.getValue().palette.id))
                .map(Map.Entry::getKey)
                .toList();
        assertEquals(expectedChests, chests.size(), id + ": unexpected chest count");
        for (BlockPosKey cp : chests) {
            boolean ok = visited.stream().anyMatch(
                    v -> Math.abs(v.x - cp.x) + Math.abs(v.z - cp.z) <= 2 && Math.abs(v.y - cp.y) <= 1
            );
            assertTrue(ok, id + ": unreachable chest at " + cp);
        }
    }

    private static boolean isStandable(
            ParsedTemplate t,
            int x,
            int y,
            int z,
            Set<String> passable,
            Set<String> nonStandFloor
    ) {
        if (x < 0 || x >= t.sx || y <= 0 || y >= t.sy - 1 || z < 0 || z >= t.sz) {
            return false;
        }
        String feet = t.blockId(x, y, z);
        String head = t.blockId(x, y + 1, z);
        String below = t.blockId(x, y - 1, z);
        if (feet.endsWith("_stairs")) {
            String head2 = t.blockId(x, y + 2, z);
            return passable.contains(head) && passable.contains(head2);
        }
        return passable.contains(feet) && passable.contains(head) && !nonStandFloor.contains(below);
    }

    private record BlockPosKey(int x, int y, int z) {}

    private record PaletteEntry(String id, Map<String, String> properties, boolean hasLegacyKeys) {}

    private record PlacedBlock(PaletteEntry palette, Map<String, Object> beNbt) {}

    private static final class ParsedTemplate {
        final String id;
        final int dataVersion;
        final int sx;
        final int sy;
        final int sz;
        final List<PaletteEntry> palette;
        final Map<BlockPosKey, PlacedBlock> grid;

        ParsedTemplate(
                String id,
                int dataVersion,
                int sx,
                int sy,
                int sz,
                List<PaletteEntry> palette,
                Map<BlockPosKey, PlacedBlock> grid
        ) {
            this.id = id;
            this.dataVersion = dataVersion;
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.palette = palette;
            this.grid = grid;
        }

        String blockId(int x, int y, int z) {
            if (x < 0 || x >= sx || y < 0 || y >= sy || z < 0 || z >= sz) {
                return "minecraft:air";
            }
            PlacedBlock pb = grid.get(new BlockPosKey(x, y, z));
            return pb == null ? "minecraft:air" : pb.palette.id;
        }
    }

    @SuppressWarnings("unchecked")
    private static ParsedTemplate parseNativeMc264Nbt(String id, Path path) throws IOException {
        byte[] gz = Files.readAllBytes(path);
        assertTrue(gz.length > 18 && gz[0] == 0x1F && gz[1] == (byte) 0x8B, id + ": invalid GZIP magic");
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(
                new GZIPInputStream(new ByteArrayInputStream(gz))))) {
            assertEquals(10, in.readUnsignedByte(), id + ": root tag must be TAG_Compound");
            in.readUTF();
            root = (Map<String, Object>) readTagPayload(in, 10);
        }

        int dataVersion = ((Number) root.get("DataVersion")).intValue();
        List<Integer> size = (List<Integer>) root.get("size");
        int sx = size.get(0);
        int sy = size.get(1);
        int sz = size.get(2);

        List<Map<String, Object>> rawPalette = (List<Map<String, Object>>) root.get("palette");
        List<PaletteEntry> palette = new ArrayList<>(rawPalette.size());
        for (Map<String, Object> pe : rawPalette) {
            boolean legacy = pe.containsKey("Name") || pe.containsKey("Properties");
            String bid = pe.get("id") instanceof String s ? s : null;
            Map<String, String> props = new HashMap<>();
            if (pe.get("properties") instanceof Map<?, ?> rawProps) {
                for (Map.Entry<?, ?> kv : rawProps.entrySet()) {
                    props.put(String.valueOf(kv.getKey()), String.valueOf(kv.getValue()));
                }
            }
            palette.add(new PaletteEntry(bid, Collections.unmodifiableMap(props), legacy));
        }

        List<Map<String, Object>> rawBlocks = (List<Map<String, Object>>) root.get("blocks");
        Map<BlockPosKey, PlacedBlock> grid = new HashMap<>(rawBlocks.size() * 2);
        for (Map<String, Object> blk : rawBlocks) {
            List<Integer> pos = (List<Integer>) blk.get("pos");
            BlockPosKey key = new BlockPosKey(pos.get(0), pos.get(1), pos.get(2));
            int state = ((Number) blk.get("state")).intValue();
            Map<String, Object> beNbt = (Map<String, Object>) blk.get("nbt");
            grid.put(key, new PlacedBlock(palette.get(state), beNbt));
        }

        return new ParsedTemplate(id, dataVersion, sx, sy, sz, palette, grid);
    }

    private static Object readTagPayload(DataInputStream in, int tagType) throws IOException {
        return switch (tagType) {
            case 0 -> null;
            case 1 -> in.readByte();
            case 2 -> in.readShort();
            case 3 -> in.readInt();
            case 4 -> in.readLong();
            case 5 -> in.readFloat();
            case 6 -> in.readDouble();
            case 7 -> {
                byte[] arr = new byte[in.readInt()];
                in.readFully(arr);
                yield arr;
            }
            case 8 -> in.readUTF();
            case 9 -> {
                int elemType = in.readUnsignedByte();
                int len = in.readInt();
                List<Object> list = new ArrayList<>(Math.max(0, len));
                for (int i = 0; i < len; i++) {
                    list.add(readTagPayload(in, elemType));
                }
                yield list;
            }
            case 10 -> {
                Map<String, Object> map = new LinkedHashMap<>();
                while (true) {
                    int childType = in.readUnsignedByte();
                    if (childType == 0) {
                        break;
                    }
                    String key = in.readUTF();
                    map.put(key, readTagPayload(in, childType));
                }
                yield map;
            }
            case 11 -> {
                int len = in.readInt();
                int[] arr = new int[len];
                for (int i = 0; i < len; i++) {
                    arr[i] = in.readInt();
                }
                yield arr;
            }
            case 12 -> {
                int len = in.readInt();
                long[] arr = new long[len];
                for (int i = 0; i < len; i++) {
                    arr[i] = in.readLong();
                }
                yield arr;
            }
            default -> throw new IOException("Unsupported NBT tag type: " + tagType);
        };
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }
}
