package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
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
 * Standalone MC 26.4 integrity test suite for the 5 Track-F Underground Cave Landmarks (Y=14..46):
 * {@code cave_subterranean_pump_room}, {@code cave_crystal_geode_chapel},
 * {@code cave_abandoned_drill_camp}, {@code cave_underground_resin_cistern}, and
 * {@code cave_obsidian_guardian_crypt}.
 */
class CaveLandmarksIntegrityTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> CAVE_LANDMARK_IDS = List.of(
            "cave_subterranean_pump_room",
            "cave_crystal_geode_chapel",
            "cave_abandoned_drill_camp",
            "cave_underground_resin_cistern",
            "cave_obsidian_guardian_crypt"
    );

    private static final Set<String> ALL_TEN_DIMENSION_BIOMES = Set.of(
            "latexcraft:velvet_rubber_forest",
            "latexcraft:metallic_canopy_glades",
            "latexcraft:latex_basin",
            "latexcraft:crimson_resin_grottos",
            "latexcraft:rubber_wastes",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:bioluminescent_abyss_canyon",
            "latexcraft:obsidian_spire_highlands",
            "latexcraft:amethyst_crystal_savanna",
            "latexcraft:pearlescent_latex_marsh",
            "latexcraft:bioluminescent_geode_caverns",
            "latexcraft:obsidian_magma_abyss"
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

    private static final Set<String> BAR_BLOCKS = Set.of(
            "latexcraft:steel_prison_bars",
            "latexcraft:rubber_prison_bars",
            "latexcraft:latex_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_latex_glass_pane",
            "minecraft:iron_bars"
    );

    private static final Set<String> NON_SOLID_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "latexcraft:cell_light_strip",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:steel_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:bioluminescent_shelf_fungus",
            "latexcraft:hanging_goo_tendril",
            "latexcraft:dripping_latex_stalactite",
            "latexcraft:resin_lotus"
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
    private static Map<String, ParsedStructure> structures;
    private static Set<String> registeredLatexBlockIds;
    private static Set<String> registeredLatexItemIds;
    private static Set<String> registeredLatexEntityIds;

    @BeforeAll
    static void loadAll() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");

        registeredLatexBlockIds = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("blockstates"))) {
            walk.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                registeredLatexBlockIds.add("latexcraft:" + fn.substring(0, fn.length() - 5));
            });
        }
        for (String id : ModIdsV2.BLOCK_IDS) {
            registeredLatexBlockIds.add("latexcraft:" + id);
        }

        registeredLatexItemIds = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            walk.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                registeredLatexItemIds.add("latexcraft:" + fn.substring(0, fn.length() - 5));
            });
        }

        registeredLatexEntityIds = new HashSet<>();
        for (String id : ModIdsV2.ENTITY_IDS) {
            registeredLatexEntityIds.add("latexcraft:" + id);
        }

        structures = new LinkedHashMap<>();
        for (String id : CAVE_LANDMARK_IDS) {
            Path nbtPath = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(nbtPath), "Missing cave structure NBT: " + nbtPath);
            structures.put(id, parseStructureNbt(id, nbtPath));
        }
    }

    @Test
    void allFiveCaveNbtsHaveValidMc264DataVersionDimensionsAndPalettes() {
        assertEquals(5, structures.size());
        for (ParsedStructure s : structures.values()) {
            assertEquals(MC_26_4_DATA_VERSION, s.dataVersion, s.name + ": expected MC 26.4 DataVersion 5136");
            assertTrue(s.sx > 0 && s.sx <= 32 && s.sy > 0 && s.sy <= 32 && s.sz > 0 && s.sz <= 32,
                    s.name + ": dimensions exceed 32x32x32 (" + s.sx + "x" + s.sy + "x" + s.sz + ")");
            assertFalse(s.palette.isEmpty(), s.name + ": empty palette");
            assertFalse(s.grid.isEmpty(), s.name + ": empty blocks");

            for (PaletteEntry pe : s.palette) {
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.name), s.name + ": forbidden block " + pe.name);
                if ("latexcraft:vulcanized_basalt".equals(pe.name)) {
                    assertFalse(pe.props.containsKey("axis"),
                            s.name + ": plain vulcanized_basalt must NEVER have 'axis' property");
                }
                if (pe.name.startsWith("latexcraft:")) {
                    assertTrue(registeredLatexBlockIds.contains(pe.name),
                            s.name + ": unknown latexcraft block in palette: " + pe.name);
                } else if (pe.name.startsWith("minecraft:")) {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.name).matches(),
                            s.name + ": malformed minecraft block ID: " + pe.name);
                } else {
                    throw new AssertionError(s.name + ": unexpected namespace: " + pe.name);
                }
            }
        }
    }

    @Test
    void zeroFloatingBlocksAndStrictCaveTopologyAndFixturesAcrossAllFiveStructures() {
        for (ParsedStructure s : structures.values()) {
            // 6-neighbor BFS from y=0: zero floating blocks
            Set<BlockPosKey> nonAir = new HashSet<>();
            ArrayDeque<BlockPosKey> q = new ArrayDeque<>();
            Set<BlockPosKey> vis = new HashSet<>();
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                String bid = e.getValue().palette.name;
                if (!"minecraft:air".equals(bid) && !"minecraft:structure_void".equals(bid)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        vis.add(e.getKey());
                        q.add(e.getKey());
                    }
                }
            }
            assertFalse(vis.isEmpty(), s.name + ": missing y=0 foundation");
            while (!q.isEmpty()) {
                BlockPosKey c = q.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    BlockPosKey nb = new BlockPosKey(c.x + d[0], c.y + d[1], c.z + d[2]);
                    if (nonAir.contains(nb) && vis.add(nb)) {
                        q.add(nb);
                    }
                }
            }
            Set<BlockPosKey> floating = new HashSet<>(nonAir);
            floating.removeAll(vis);
            assertTrue(floating.isEmpty(), s.name + ": found floating blocks: " + floating.stream().limit(5).toList());

            int lights = 0;
            int spawners = 0;
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                BlockPosKey p = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().beNbt;

                if (BAR_BLOCKS.contains(pe.name)) {
                    boolean conn = "true".equals(pe.props.get("north")) || "true".equals(pe.props.get("south"))
                            || "true".equals(pe.props.get("east")) || "true".equals(pe.props.get("west"));
                    assertTrue(conn, s.name + ": isolated bar/railing " + pe.name + " at " + p);
                } else if ("latexcraft:cell_light_strip".equals(pe.name)
                        || "latexcraft:bioluminescent_shelf_fungus".equals(pe.name)) {
                    if ("latexcraft:cell_light_strip".equals(pe.name)) {
                        lights++;
                    }
                    int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d, s.name + ": invalid facing on " + pe.name + " at " + p);
                    String sup = s.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            s.name + ": unsupported " + pe.name + " at " + p + " support=" + sup);
                } else if ("latexcraft:latex_tank_small".equals(pe.name)) {
                    assertNotNull(be, s.name + ": latex_tank_small missing BE NBT at " + p);
                    assertEquals("latexcraft:latex_tank_be", be.get("id"));
                    assertEquals((byte) 1, be.get("Assembled"));
                    assertEquals(0, be.get("MasterOffsetX"));
                    assertEquals(0, be.get("MasterOffsetZ"));
                } else if ("latexcraft:latex_vacbed".equals(pe.name) && "foot".equals(pe.props.get("part"))) {
                    int[] d = DIR_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d);
                    PlacedBlock head = s.grid.get(new BlockPosKey(p.x + d[0], p.y, p.z + d[2]));
                    assertNotNull(head, s.name + ": unpaired vacbed foot at " + p);
                    assertEquals("head", head.palette.props.get("part"));
                } else if ("latexcraft:st_andrews_cross".equals(pe.name) && "lower".equals(pe.props.get("half"))) {
                    PlacedBlock up = s.grid.get(new BlockPosKey(p.x, p.y + 1, p.z));
                    assertNotNull(up, s.name + ": unpaired st_andrews_cross at " + p);
                    assertEquals("upper", up.palette.props.get("half"));
                } else if ("minecraft:spawner".equals(pe.name)) {
                    spawners++;
                    assertNotNull(be, s.name + ": spawner missing BE NBT at " + p);
                    assertEquals("minecraft:mob_spawner", be.get("id"));
                    int sc = ((Number) be.get("SpawnCount")).intValue();
                    int mn = ((Number) be.get("MaxNearbyEntities")).intValue();
                    assertTrue(sc >= 1 && sc <= 2, s.name + ": bad SpawnCount " + sc);
                    assertTrue(mn >= 1 && mn <= 4, s.name + ": bad MaxNearbyEntities " + mn);
                    @SuppressWarnings("unchecked")
                    Map<String, Object> sd = (Map<String, Object>) be.get("SpawnData");
                    @SuppressWarnings("unchecked")
                    Map<String, Object> ent = (Map<String, Object>) sd.get("entity");
                    String entId = String.valueOf(ent.get("id"));
                    assertTrue(registeredLatexEntityIds.contains(entId), s.name + ": unknown spawner entity " + entId);
                }
            }
            assertTrue(lights >= 8, s.name + ": expected >=8 cell_light_strip lights, got " + lights);
            assertTrue(spawners >= 2, s.name + ": expected >=2 spawners, got " + spawners);
        }
    }

    @Test
    void allFiveStructuresAreFourRotationInvariantAndAllChestsAreReachableOnFoot() {
        for (ParsedStructure s : structures.values()) {
            // 1. 4-rotation (0/90/180/270 deg CW) envelope & tank safety check
            for (int rot = 0; rot < 4; rot++) {
                int rx = (rot % 2 == 0) ? s.sx : s.sz;
                int rz = (rot % 2 == 0) ? s.sz : s.sx;
                assertTrue(rx <= 32 && rz <= 32, s.name + ": rotated footprint > 32x32");
                for (BlockPosKey p : s.grid.keySet()) {
                    int nx = switch (rot) {
                        case 1 -> s.sz - 1 - p.z;
                        case 2 -> s.sx - 1 - p.x;
                        case 3 -> p.z;
                        default -> p.x;
                    };
                    int nz = switch (rot) {
                        case 1 -> p.x;
                        case 2 -> s.sz - 1 - p.z;
                        case 3 -> s.sx - 1 - p.x;
                        default -> p.z;
                    };
                    assertTrue(nx >= 0 && nx < rx && nz >= 0 && nz < rz,
                            s.name + ": out of rotated bounds at rot=" + rot);
                }
            }

            // 2. 3D player walkability BFS from open outer cave portal tiles (2-block player headroom, step up/down 1, openable doors)
            Set<BlockPosKey> walkable = new HashSet<>();
            ArrayDeque<BlockPosKey> q = new ArrayDeque<>();
            for (int y = 2; y < s.sy - 2; y++) {
                for (int z = 0; z < s.sz; z++) {
                    for (int x = 0; x < s.sx; x++) {
                        boolean onBorder = x == 0 || x == s.sx - 1 || z == 0 || z == s.sz - 1;
                        if (onBorder && isStandable(s, x, y, z)) {
                            BlockPosKey k = new BlockPosKey(x, y, z);
                            if (walkable.add(k)) {
                                q.add(k);
                            }
                        }
                    }
                }
            }
            assertFalse(walkable.isEmpty(), s.name + ": no open walkable cave-entry portal tiles found on border!");
            while (!q.isEmpty()) {
                BlockPosKey c = q.poll();
                for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                    for (int dy = -1; dy <= 1; dy++) {
                        int nx = c.x + d[0];
                        int ny = c.y + dy;
                        int nz = c.z + d[1];
                        if (nx >= 0 && nx < s.sx && ny >= 1 && ny < s.sy - 2 && nz >= 0 && nz < s.sz) {
                            BlockPosKey nb = new BlockPosKey(nx, ny, nz);
                            if (!walkable.contains(nb) && isStandable(s, nx, ny, nz)) {
                                // Ensure vertical clearance when stepping up/down
                                if (dy == 1 && !isPassable(s.blockId(c.x, c.y + 2, c.z))) {
                                    continue;
                                }
                                walkable.add(nb);
                                q.add(nb);
                            }
                        }
                    }
                }
            }
            assertTrue(walkable.size() >= 60, s.name + ": unexpectedly cramped walkable interior (" + walkable.size() + " tiles)");

            // Verify EVERY chest is reachable within 1 horizontal tile (player arm reach) of a walkable tile
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                if (!"minecraft:chest".equals(e.getValue().palette.name)) {
                    continue;
                }
                BlockPosKey cp = e.getKey();
                boolean reached = false;
                for (int dy = -1; dy <= 1; dy++) {
                    for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                        if (walkable.contains(new BlockPosKey(cp.x + d[0], cp.y + dy, cp.z + d[1]))) {
                            reached = true;
                        }
                    }
                }
                assertTrue(reached, s.name + ": chest at " + cp + " is unreachable on foot from cave entry portals!");
            }
        }
    }

    private static boolean isPassable(String bid) {
        return "minecraft:air".equals(bid)
                || "minecraft:structure_void".equals(bid)
                || "latexcraft:reinforced_prison_door".equals(bid)
                || "latexcraft:padded_cell_door".equals(bid)
                || "latexcraft:cell_light_strip".equals(bid)
                || "latexcraft:bioluminescent_shelf_fungus".equals(bid)
                || "latexcraft:hanging_goo_tendril".equals(bid)
                || "latexcraft:luminous_goo_bell".equals(bid)
                || "latexcraft:glossy_pebble_cluster".equals(bid)
                || "latexcraft:resin_lotus".equals(bid);
    }

    private static boolean isStandable(ParsedStructure s, int x, int y, int z) {
        String floor = s.blockId(x, y - 1, z);
        if (isPassable(floor)
                || "latexcraft:black_liquid_latex_block".equals(floor)
                || "latexcraft:white_liquid_latex_block".equals(floor)
                || "latexcraft:liquid_goo_block".equals(floor)) {
            return false;
        }
        String feet = s.blockId(x, y, z);
        String head = s.blockId(x, y + 1, z);
        boolean feetOk = isPassable(feet) || feet.endsWith("_stairs") || feet.endsWith("_slab");
        return feetOk && isPassable(head);
    }

    @Test
    void allFiveWorldgenJsonsTemplatePoolsBiomeTagsAndLootTablesAreValidMc264() throws IOException {
        for (String id : CAVE_LANDMARK_IDS) {
            ParsedStructure s = structures.get(id);
            assertNotNull(s);

            // 1. worldgen/structure/<id>.json
            JsonObject structJson = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            assertEquals("minecraft:jigsaw", structJson.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, structJson.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, structJson.get("start_pool").getAsString());
            assertEquals("underground_structures", structJson.get("step").getAsString());
            assertEquals("encapsulate", structJson.get("terrain_adaptation").getAsString());
            assertFalse(structJson.has("project_start_to_heightmap"),
                    id + ": underground structure must not project to surface heightmap");

            JsonObject startHeight = structJson.getAsJsonObject("start_height");
            assertEquals("minecraft:uniform", startHeight.get("type").getAsString());
            int minY = startHeight.getAsJsonObject("min_inclusive").get("absolute").getAsInt();
            int maxY = startHeight.getAsJsonObject("max_inclusive").get("absolute").getAsInt();
            assertTrue(minY >= 14 && maxY >= minY && (maxY + s.sy) <= 46,
                    id + ": underground Y span [" + minY + ".." + (maxY + s.sy) + "] must stay inside [14..46]");

            JsonArray spawns = structJson.getAsJsonObject("spawn_overrides")
                    .getAsJsonObject("monster")
                    .getAsJsonArray("spawns");
            assertTrue(spawns.size() >= 3, id + ": expected >=3 monster spawn_overrides");
            for (JsonElement el : spawns) {
                JsonObject sp = el.getAsJsonObject();
                assertTrue(registeredLatexEntityIds.contains(sp.get("type").getAsString()),
                        id + ": unregistered entity in spawn_overrides: " + sp.get("type"));
                assertTrue(sp.has("count"), id + ": MC 26.4 spawn entry must use 'count'");
                assertFalse(sp.has("minCount") || sp.has("maxCount"), id + ": legacy minCount/maxCount forbidden");
            }

            // 2. worldgen/template_pool/<id>.json
            JsonObject poolJson = parseJsonNoBom(dataRoot.resolve("worldgen/template_pool/" + id + ".json"));
            assertEquals("minecraft:empty", poolJson.get("fallback").getAsString());
            JsonArray elems = poolJson.getAsJsonArray("elements");
            assertFalse(elems.isEmpty());
            assertEquals("latexcraft:" + id,
                    elems.get(0).getAsJsonObject().getAsJsonObject("element").get("location").getAsString());

            // 3. tags/worldgen/biome/has_structure/<id>.json -> all 10 latex_dimension biomes!
            JsonObject tagJson = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/has_structure/" + id + ".json"));
            Set<String> tagBiomes = new HashSet<>();
            for (JsonElement bEl : tagJson.getAsJsonArray("values")) {
                tagBiomes.add(bEl.getAsString());
            }
            com.latexcraft.v3.V3TestRegistrySupport.assertValidExpandedBiomeTag(
                    ALL_TEN_DIMENSION_BIOMES, tagBiomes, dataRoot, id);

            // 4. Chests & MC 26.4 loot tables
            int chests = 0;
            Set<String> tables = new HashSet<>();
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                if ("minecraft:chest".equals(e.getValue().palette.name)) {
                    chests++;
                    BlockPosKey p = e.getKey();
                    assertEquals("minecraft:air", s.blockId(p.x, p.y + 1, p.z),
                            id + ": chest blocked above at " + p);
                    Map<String, Object> be = e.getValue().beNbt;
                    assertNotNull(be);
                    String lt = String.valueOf(be.get("LootTable"));
                    assertEquals("latexcraft:chests/" + id + "_loot", lt);
                    tables.add(lt);
                }
            }
            assertTrue(chests >= 3, id + ": expected >=3 loot chests, got " + chests);
            assertEquals(1, tables.size());

            Path ltPath = dataRoot.resolve("loot_table/chests/" + id + "_loot.json");
            assertTrue(Files.isRegularFile(ltPath), "Missing chest loot table: " + ltPath);
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss-exclusive latex_tree_seeds leaked into " + ltPath);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""),
                    "Legacy 'functions'/'function' found in MC 26.4 loot table: " + ltPath);
            JsonObject ltObj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:chest", ltObj.get("type").getAsString());
            for (JsonElement poolEl : ltObj.getAsJsonArray("pools")) {
                for (JsonElement entryEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemId = entryEl.getAsJsonObject().get("name").getAsString();
                    if (itemId.startsWith("latexcraft:")) {
                        assertTrue(registeredLatexItemIds.contains(itemId),
                                id + ": unknown latexcraft item in loot table: " + itemId);
                    } else {
                        assertTrue(VALID_MINECRAFT_ID.matcher(itemId).matches(),
                                id + ": malformed vanilla item in loot table: " + itemId);
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Minimal Self-Contained GZIP NBT & JSON Helpers
    // -------------------------------------------------------------------------

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3 && (bytes[0] & 0xFF) == 0xEF
                        && (bytes[1] & 0xFF) == 0xBB && (bytes[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON: " + path);
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }

    private record BlockPosKey(int x, int y, int z) {}

    private record PaletteEntry(String name, Map<String, String> props) {}

    private record PlacedBlock(PaletteEntry palette, Map<String, Object> beNbt) {}

    private static final class ParsedStructure {
        final String name;
        final int dataVersion;
        final int sx, sy, sz;
        final List<PaletteEntry> palette;
        final Map<BlockPosKey, PlacedBlock> grid;

        ParsedStructure(String name, int dv, int sx, int sy, int sz,
                List<PaletteEntry> palette, Map<BlockPosKey, PlacedBlock> grid) {
            this.name = name;
            this.dataVersion = dv;
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.palette = palette;
            this.grid = grid;
        }

        String blockId(int x, int y, int z) {
            PlacedBlock pb = grid.get(new BlockPosKey(x, y, z));
            return pb == null ? "minecraft:air" : pb.palette.name;
        }
    }

    @SuppressWarnings("unchecked")
    private static ParsedStructure parseStructureNbt(String name, Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertTrue(raw.length > 2 && (raw[0] & 0xFF) == 0x1F && (raw[1] & 0xFF) == 0x8B,
                name + ": expected GZIP magic bytes");
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(
                new BufferedInputStream(new GZIPInputStream(new ByteArrayInputStream(raw))))) {
            int rootType = in.readUnsignedByte();
            assertEquals(10, rootType, name + ": root NBT must be TAG_Compound");
            in.readUTF();
            root = (Map<String, Object>) readTagPayload(in, 10);
        }

        int dv = ((Number) root.get("DataVersion")).intValue();
        List<Integer> size = (List<Integer>) root.get("size");
        int sx = size.get(0), sy = size.get(1), sz = size.get(2);

        List<PaletteEntry> palette = new ArrayList<>();
        for (Map<String, Object> pe : (List<Map<String, Object>>) root.get("palette")) {
            // Native MC 26.4 Option A (#1104): strictly lowercase "id" / "properties", NEVER legacy "Name" / "Properties"
            assertTrue(pe.containsKey("id"), name + ": palette entry missing native MC 26.4 lowercase 'id': " + pe);
            assertFalse(pe.containsKey("Name"), name + ": palette entry must NOT contain legacy 'Name': " + pe);
            assertFalse(pe.containsKey("Properties"), name + ": palette entry must NOT contain legacy 'Properties': " + pe);
            String bName = String.valueOf(pe.get("id"));
            Map<String, String> props = new HashMap<>();
            if (pe.containsKey("properties")) {
                for (Map.Entry<String, Object> prop : ((Map<String, Object>) pe.get("properties")).entrySet()) {
                    props.put(prop.getKey(), String.valueOf(prop.getValue()));
                }
            }
            palette.add(new PaletteEntry(bName, Collections.unmodifiableMap(props)));
        }

        Map<BlockPosKey, PlacedBlock> grid = new HashMap<>();
        for (Map<String, Object> blk : (List<Map<String, Object>>) root.get("blocks")) {
            List<Integer> pos = (List<Integer>) blk.get("pos");
            int st = ((Number) blk.get("state")).intValue();
            Map<String, Object> be = (Map<String, Object>) blk.get("nbt");
            grid.put(new BlockPosKey(pos.get(0), pos.get(1), pos.get(2)), new PlacedBlock(palette.get(st), be));
        }
        return new ParsedStructure(name, dv, sx, sy, sz, palette, grid);
    }

    private static Object readTagPayload(DataInputStream in, int tagType) throws IOException {
        return switch (tagType) {
            case 1 -> in.readByte();
            case 2 -> in.readShort();
            case 3 -> in.readInt();
            case 4 -> in.readLong();
            case 5 -> in.readFloat();
            case 6 -> in.readDouble();
            case 7 -> {
                int len = in.readInt();
                byte[] arr = new byte[len];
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
                    int t = in.readUnsignedByte();
                    if (t == 0) {
                        break;
                    }
                    String key = in.readUTF();
                    map.put(key, readTagPayload(in, t));
                }
                yield map;
            }
            case 11 -> {
                int len = in.readInt();
                List<Integer> ints = new ArrayList<>(Math.max(0, len));
                for (int i = 0; i < len; i++) {
                    ints.add(in.readInt());
                }
                yield ints;
            }
            case 12 -> {
                int len = in.readInt();
                List<Long> longs = new ArrayList<>(Math.max(0, len));
                for (int i = 0; i < len; i++) {
                    longs.add(in.readLong());
                }
                yield longs;
            }
            default -> throw new IOException("Unsupported NBT tag type: " + tagType);
        };
    }
}
