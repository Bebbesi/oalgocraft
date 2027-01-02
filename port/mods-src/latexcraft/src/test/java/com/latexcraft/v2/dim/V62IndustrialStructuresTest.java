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
 * 3D topology, 4-rotation invariance, multi-story 3D player walkability BFS, {@code "replace": false}
 * biome-tag, and {@code loot_table/chests/v62/} verification suite for Track M Industrial & Containment
 * Complexes:
 * <ul>
 *   <li>{@code rubber_hydro_dam_spillway} (29x23x21)</li>
 *   <li>{@code obsidian_rail_depot_station} (29x20x21)</li>
 *   <li>{@code citadel_research_observatory} (25x30x25)</li>
 *   <li>{@code latex_filtration_tower} (21x31x21)</li>
 * </ul>
 */
class V62IndustrialStructuresTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> COMPLEX_IDS = List.of(
            "rubber_hydro_dam_spillway",
            "obsidian_rail_depot_station",
            "citadel_research_observatory",
            "latex_filtration_tower"
    );

    private static final Map<String, Set<String>> EXPECTED_BIOMES = Map.of(
            "rubber_hydro_dam_spillway",
            Set.of("latexcraft:latex_basin", "latexcraft:bioluminescent_abyss_canyon"),
            "obsidian_rail_depot_station",
            Set.of("latexcraft:rubber_wastes", "latexcraft:containment_citadel_grounds"),
            "citadel_research_observatory",
            Set.of("latexcraft:containment_citadel_grounds", "latexcraft:obsidian_spire_highlands"),
            "latex_filtration_tower",
            Set.of("latexcraft:rubber_wastes", "latexcraft:pearlescent_latex_marsh")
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
            "latexcraft:rose_stained_glass_window",
            "latexcraft:violet_stained_glass_window"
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
    static void loadComplexes() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");

        registeredLatexBlocks = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("blockstates"))) {
            walk.filter(p -> p.toString().endsWith(".json"))
                    .forEach(p -> {
                        String fn = p.getFileName().toString();
                        registeredLatexBlocks.add("latexcraft:" + fn.substring(0, fn.length() - 5));
                    });
        }
        for (String id : ModIds.BLOCK_IDS) {
            registeredLatexBlocks.add("latexcraft:" + id);
        }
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
        for (String id : COMPLEX_IDS) {
            Path p = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(p), "Missing complex NBT: " + p);
            templates.put(id, parseNativeMc264Nbt(id, p));
        }
    }

    // -------------------------------------------------------------------------
    // 1. Native MC 26.4 Option A Schema (DataVersion=5136, lowercase id/properties)
    // -------------------------------------------------------------------------

    @Test
    void allFourIndustrialNbtsUseNativeMc264SchemaWithin32CubeAndValidBlocks() {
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
                            t.id + ": plain vulcanized_basalt must never have 'axis'");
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
    void allFourComplexesHaveZeroFloatingBlocksValidSupportsAndBlockEntities() {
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
            assertFalse(vis.isEmpty(), t.id + ": missing y=0 foundation skirt");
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
                    assertTrue(lt.startsWith("latexcraft:chests/v62/"),
                            t.id + ": v62 chest must reference latexcraft:chests/v62/*, got " + lt);
                }
            }
        }

        assertEquals(12, totalChests, "Expected 12 accessible loot chests across the 4 complexes (3 each)");
        assertEquals(5, totalSpawners, "Expected 5 TPS-capped spawners across the 4 complexes");
        assertEquals(10, totalTanks, "Expected 10 rotation-invariant small tanks across the 4 complexes");
    }

    // -------------------------------------------------------------------------
    // 3. Multi-Story 3D Walkability BFS Reaching All 12/12 Chests & Upper Decks
    // -------------------------------------------------------------------------

    @Test
    void allTwelveChestsAndMultiStoryUpperDecksAreReachableByPlayerWalkabilityBfs() {
        Set<String> passable = Set.of(
                "minecraft:air",
                "latexcraft:cell_light_strip",
                "latexcraft:reinforced_prison_door",
                "latexcraft:resin_lotus",
                "latexcraft:floating_lotus_lantern",
                "latexcraft:hanging_goo_tendril"
        );
        Set<String> nonStandFloor = new HashSet<>(passable);
        nonStandFloor.addAll(VALID_LIQUIDS);

        verifyWalkability("rubber_hydro_dam_spillway", new BlockPosKey(14, 7, 18), 3, 300, 16, passable, nonStandFloor);
        verifyWalkability("obsidian_rail_depot_station", new BlockPosKey(14, 7, 19), 3, 600, 12, passable, nonStandFloor);
        verifyWalkability("citadel_research_observatory", new BlockPosKey(12, 6, 22), 3, 750, 19, passable, nonStandFloor);
        verifyWalkability("latex_filtration_tower", new BlockPosKey(10, 6, 19), 3, 750, 24, passable, nonStandFloor);
    }

    // -------------------------------------------------------------------------
    // 4. Structures, Template Pools, Biome Tags ("replace": false) & v62 Loot
    // -------------------------------------------------------------------------

    @Test
    void worldgenStructuresTemplatePoolsBiomeTagsAndV62LootTablesAreValidMc264() throws IOException {
        for (String id : COMPLEX_IDS) {
            JsonObject st = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            assertEquals("minecraft:jigsaw", st.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, st.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, st.get("start_pool").getAsString());
            assertEquals("surface_structures", st.get("step").getAsString());
            assertEquals("WORLD_SURFACE_WG", st.get("project_start_to_heightmap").getAsString());
            assertEquals("ignore_waterlogging", st.get("liquid_settings").getAsString());
            assertTrue(st.getAsJsonObject("start_height").get("absolute").getAsInt() <= -4);

            JsonArray spawns = st.getAsJsonObject("spawn_overrides").getAsJsonObject("monster").getAsJsonArray("spawns");
            assertTrue(spawns.size() >= 3);
            for (JsonElement el : spawns) {
                JsonObject sp = el.getAsJsonObject();
                assertTrue(registeredLatexEntities.contains(sp.get("type").getAsString()));
                assertTrue(sp.has("count"));
                assertFalse(sp.has("minCount") || sp.has("maxCount"));
            }

            // Template Pool JSON
            JsonObject pool = parseJsonNoBom(dataRoot.resolve("worldgen/template_pool/" + id + ".json"));
            assertEquals("minecraft:empty", pool.get("fallback").getAsString());
            JsonObject elem = pool.getAsJsonArray("elements").get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("minecraft:single_pool_element", elem.get("element_type").getAsString());
            assertEquals("latexcraft:" + id, elem.get("location").getAsString());

            // Biome Tag JSON (strictly "replace": false)
            JsonObject tagObj = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/has_structure/" + id + ".json"));
            assertTrue(tagObj.has("replace"), id + ": biome tag must explicitly declare 'replace': false");
            assertFalse(tagObj.get("replace").getAsBoolean(), id + ": biome tag 'replace' must be false");
            Set<String> actualBiomes = new HashSet<>();
            for (JsonElement el : tagObj.getAsJsonArray("values")) {
                actualBiomes.add(el.getAsString());
            }
            com.latexcraft.v3.V3TestRegistrySupport.assertValidExpandedBiomeTag(
                    EXPECTED_BIOMES.get(id), actualBiomes, dataRoot, id);

            // v62 Chest Loot Table
            Path ltPath = dataRoot.resolve("loot_table/chests/v62/" + id + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing v62 chest loot table: " + ltPath);
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss seeds leaked into " + id);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""),
                    "Legacy functions/function in MC 26.4 loot table: " + id);
            JsonObject lt = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:chest", lt.get("type").getAsString());
            assertEquals("latexcraft:chests/v62/" + id, lt.get("random_sequence").getAsString());
            for (JsonElement pEl : lt.getAsJsonArray("pools")) {
                Set<String> seen = new HashSet<>();
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    JsonObject entry = eEl.getAsJsonObject();
                    String item = entry.get("name").getAsString();
                    assertTrue(seen.add(item), id + ": duplicate loot entry " + item);
                    assertTrue(entry.get("weight").getAsInt() > 0);
                    if (item.startsWith("latexcraft:")) {
                        assertTrue(registeredLatexItems.contains(item), id + ": unknown item " + item);
                    } else {
                        assertTrue(VALID_MINECRAFT_ID.matcher(item).matches());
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
            int minMaxY,
            Set<String> passable,
            Set<String> nonStandFloor
    ) {
        ParsedTemplate t = templates.get(id);
        Map<BlockPosKey, String> wg = new HashMap<>(t.grid.size() * 2);
        List<BlockPosKey> chests = new ArrayList<>();
        for (Map.Entry<BlockPosKey, PlacedBlock> e : t.grid.entrySet()) {
            wg.put(e.getKey(), e.getValue().palette.id);
            if ("minecraft:chest".equals(e.getValue().palette.id)) {
                chests.add(e.getKey());
            }
        }
        assertEquals(expectedChests, chests.size(), id + ": unexpected chest count");
        assertTrue(isStandable(wg, start.x, start.y, start.z, passable, nonStandFloor),
                id + ": start tile not standable at " + start);

        Set<BlockPosKey> vis = new HashSet<>();
        ArrayDeque<BlockPosKey> q = new ArrayDeque<>();
        vis.add(start);
        q.add(start);
        while (!q.isEmpty()) {
            BlockPosKey c = q.poll();
            for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                for (int dy : new int[]{0, 1, -1}) {
                    int nx = c.x + d[0];
                    int ny = c.y + dy;
                    int nz = c.z + d[1];
                    BlockPosKey nb = new BlockPosKey(nx, ny, nz);
                    if (vis.contains(nb)) {
                        continue;
                    }
                    if (dy == 1 && !passable.contains(wg.getOrDefault(
                            new BlockPosKey(c.x, c.y + 2, c.z), "minecraft:air"))) {
                        continue;
                    }
                    if (isStandable(wg, nx, ny, nz, passable, nonStandFloor)) {
                        vis.add(nb);
                        q.add(nb);
                    }
                }
            }
        }

        assertTrue(vis.size() >= minWalkable, id + ": walkable area too small (" + vis.size() + ")");
        int maxY = vis.stream().mapToInt(v -> v.y).max().orElse(0);
        assertTrue(maxY >= minMaxY, id + ": upper decks unreachable (maxWalkY=" + maxY + " < " + minMaxY + ")");
        for (BlockPosKey cp : chests) {
            boolean ok = vis.stream().anyMatch(
                    v -> Math.abs(v.x - cp.x) + Math.abs(v.z - cp.z) <= 2 && Math.abs(v.y - cp.y) <= 1
            );
            assertTrue(ok, id + ": unreachable chest at " + cp);
        }
    }

    private static boolean isStandable(
            Map<BlockPosKey, String> wg,
            int x,
            int y,
            int z,
            Set<String> passable,
            Set<String> nonStandFloor
    ) {
        String feet = wg.getOrDefault(new BlockPosKey(x, y, z), "minecraft:air");
        String head = wg.getOrDefault(new BlockPosKey(x, y + 1, z), "minecraft:air");
        String below = wg.getOrDefault(new BlockPosKey(x, y - 1, z), "minecraft:air");
        if (feet.endsWith("_stairs")) {
            String head2 = wg.getOrDefault(new BlockPosKey(x, y + 2, z), "minecraft:air");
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

        ParsedTemplate(String id, int dv, int sx, int sy, int sz,
                       List<PaletteEntry> palette, Map<BlockPosKey, PlacedBlock> grid) {
            this.id = id;
            this.dataVersion = dv;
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
            assertEquals(10, in.readUnsignedByte(), id + ": root must be TAG_Compound");
            in.readUTF();
            root = (Map<String, Object>) readTagPayload(in, 10);
        }
        int dv = ((Number) root.get("DataVersion")).intValue();
        List<Integer> size = (List<Integer>) root.get("size");
        List<Map<String, Object>> rawPal = (List<Map<String, Object>>) root.get("palette");
        List<PaletteEntry> pal = new ArrayList<>(rawPal.size());
        for (Map<String, Object> pe : rawPal) {
            boolean legacy = pe.containsKey("Name") || pe.containsKey("Properties");
            String bid = pe.get("id") instanceof String s ? s : null;
            Map<String, String> props = new HashMap<>();
            if (pe.get("properties") instanceof Map<?, ?> rawProps) {
                for (Map.Entry<?, ?> kv : rawProps.entrySet()) {
                    props.put(String.valueOf(kv.getKey()), String.valueOf(kv.getValue()));
                }
            }
            pal.add(new PaletteEntry(bid, Collections.unmodifiableMap(props), legacy));
        }
        List<Map<String, Object>> rawBlocks = (List<Map<String, Object>>) root.get("blocks");
        Map<BlockPosKey, PlacedBlock> grid = new HashMap<>(rawBlocks.size() * 2);
        for (Map<String, Object> blk : rawBlocks) {
            List<Integer> pos = (List<Integer>) blk.get("pos");
            BlockPosKey key = new BlockPosKey(pos.get(0), pos.get(1), pos.get(2));
            int state = ((Number) blk.get("state")).intValue();
            Map<String, Object> be = (Map<String, Object>) blk.get("nbt");
            grid.put(key, new PlacedBlock(pal.get(state), be));
        }
        return new ParsedTemplate(id, dv, size.get(0), size.get(1), size.get(2), pal, grid);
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
                int et = in.readUnsignedByte();
                int len = in.readInt();
                List<Object> list = new ArrayList<>(Math.max(0, len));
                for (int i = 0; i < len; i++) {
                    list.add(readTagPayload(in, et));
                }
                yield list;
            }
            case 10 -> {
                Map<String, Object> map = new LinkedHashMap<>();
                while (true) {
                    int ct = in.readUnsignedByte();
                    if (ct == 0) {
                        break;
                    }
                    String k = in.readUTF();
                    map.put(k, readTagPayload(in, ct));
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
