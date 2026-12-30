package com.latexcraft.v2.dim;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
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
 * Standalone MC 26.4 native NBT (DataVersion 5136, lowercase {@code id}/{@code properties}),
 * 6-piece Jigsaw assembly, 3D topology/foundation, walkability, loot-table, and worldgen schema
 * integrity suite for {@code latexcraft:mega_grand_latex_refinery_complex}.
 */
class MegaGrandLatexRefineryComplexTest {

    private static final String STRUCT_ID = "mega_grand_latex_refinery_complex";
    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> EXPECTED_PIECES = List.of(
            "center_reactor_hall",
            "north_pipe_bridge",
            "north_cracking_tower",
            "east_storage_silos",
            "west_control_wing",
            "south_loading_bay"
    );

    private static final List<String> EXPECTED_POOLS = List.of(
            "start",
            "north_pipe_bridge",
            "north_cracking_tower",
            "east_storage_silos",
            "west_control_wing",
            "south_loading_bay"
    );

    private static final Set<String> EXPECTED_BIOMES = Set.of(
            "latexcraft:rubber_wastes",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:metallic_canopy_glades"
    );

    private static final Set<String> FORBIDDEN_BOSS_TREE_IDS = Set.of(
            "latexcraft:latex_tree_seeds",
            "latexcraft:latex_tree_sapling",
            "latexcraft:latex_tree_fruit_block"
    );

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "latexcraft:cell_light_strip",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:rubber_steel_grate",
            "latexcraft:industrial_steel_railing",
            "latexcraft:steel_prison_bars",
            "latexcraft:rubber_prison_bars",
            "latexcraft:latex_prison_bars",
            "minecraft:iron_chain"
    );

    private static final Map<String, int[]> DIR_VEC = Map.of(
            "north", new int[]{0, 0, -1},
            "south", new int[]{0, 0, 1},
            "east", new int[]{1, 0, 0},
            "west", new int[]{-1, 0, 0},
            "up", new int[]{0, 1, 0},
            "down", new int[]{0, -1, 0}
    );

    private static final Map<String, String> OPPOSITE = Map.of(
            "north", "south",
            "south", "north",
            "east", "west",
            "west", "east",
            "up", "down",
            "down", "up"
    );

    private static Path dataRoot;
    private static Path assetsRoot;
    private static Set<String> registeredBlocks;
    private static Set<String> registeredItems;
    private static Set<String> registeredEntities;
    private static Map<String, ParsedPiece> pieces;

    @BeforeAll
    static void loadPiecesAndRegistries() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");

        registeredBlocks = new HashSet<>();
        for (String id : ModIds.BLOCK_IDS) {
            registeredBlocks.add("latexcraft:" + id);
        }
        registeredBlocks.add("latexcraft:" + ModIds.LIQUID_LATEX_BLOCK);
        for (String id : ModIdsV2.BLOCK_IDS) {
            registeredBlocks.add("latexcraft:" + id);
        }
        try (Stream<Path> s = Files.list(assetsRoot.resolve("blockstates"))) {
            s.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                registeredBlocks.add("latexcraft:" + fn.substring(0, fn.length() - 5));
            });
        }

        registeredItems = new HashSet<>();
        try (Stream<Path> s = Files.list(assetsRoot.resolve("items"))) {
            s.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                registeredItems.add("latexcraft:" + fn.substring(0, fn.length() - 5));
            });
        }

        registeredEntities = new HashSet<>();
        for (String id : ModIds.ENTITY_IDS) {
            registeredEntities.add("latexcraft:" + id);
        }
        for (String id : ModIdsV2.ENTITY_IDS) {
            registeredEntities.add("latexcraft:" + id);
        }

        pieces = new LinkedHashMap<>();
        for (String name : EXPECTED_PIECES) {
            Path nbtPath = dataRoot.resolve("structure/" + STRUCT_ID + "/" + name + ".nbt");
            assertTrue(Files.isRegularFile(nbtPath), "Missing Jigsaw piece NBT: " + nbtPath);
            pieces.put(name, parseGzipNbt(name, nbtPath));
        }
    }

    @Test
    void allSixPiecesUseNativeMc264NbtSchemaValidBlocksAndSafeDimensions() {
        assertEquals(6, pieces.size());
        for (ParsedPiece p : pieces.values()) {
            assertEquals(MC_26_4_DATA_VERSION, p.dataVersion, p.name + ": expected MC 26.4 DataVersion 5136");
            assertTrue(p.sx > 0 && p.sx <= 32, p.name + ": sx out of [1..32]: " + p.sx);
            assertTrue(p.sy > 0 && p.sy <= 32, p.name + ": sy out of [1..32]: " + p.sy);
            assertTrue(p.sz > 0 && p.sz <= 32, p.name + ": sz out of [1..32]: " + p.sz);
            assertFalse(p.palette.isEmpty(), p.name + ": empty palette");
            assertFalse(p.grid.isEmpty(), p.name + ": empty blocks");

            for (PaletteEntry pe : p.palette) {
                assertNotNull(pe.id, p.name + ": palette entry missing native MC 26.4 lowercase 'id'");
                assertFalse(pe.hadLegacyNameOrProperties,
                        p.name + ": forbidden legacy 'Name'/'Properties' key in palette for " + pe.id);
                assertFalse(FORBIDDEN_BOSS_TREE_IDS.contains(pe.id),
                        p.name + ": forbidden boss tree block: " + pe.id);
                assertFalse("latexcraft:latex_tank_medium".equals(pe.id)
                                || "latexcraft:latex_tank_large".equals(pe.id)
                                || "latexcraft:latex_tank_giant".equals(pe.id),
                        p.name + ": multi-column tank forbidden in Jigsaw NBT: " + pe.id);
                if ("latexcraft:vulcanized_basalt".equals(pe.id)) {
                    assertFalse(pe.properties.containsKey("axis"),
                            p.name + ": plain latexcraft:vulcanized_basalt must NOT have 'axis' property");
                }
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredBlocks.contains(pe.id),
                            p.name + ": unregistered latexcraft block ID in palette: " + pe.id);
                } else if (pe.id.startsWith("minecraft:")) {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.id).matches(),
                            p.name + ": malformed vanilla block ID: " + pe.id);
                    assertFalse("minecraft:chain".equals(pe.id),
                            p.name + ": MC 26.4 uses minecraft:iron_chain, not minecraft:chain");
                } else {
                    throw new AssertionError(p.name + ": unexpected namespace in palette: " + pe.id);
                }
            }
        }
    }

    @Test
    void everyPieceHasSolidFoundationZeroFloatingBlocksValidLightsTanksAndSpawners() {
        int totalSmallTanks = 0;
        int totalSpawners = 0;
        int totalChests = 0;

        for (ParsedPiece p : pieces.values()) {
            Set<PosKey> nonAir = new HashSet<>();
            ArrayDeque<PosKey> queue = new ArrayDeque<>();
            Set<PosKey> visited = new HashSet<>();

            for (Map.Entry<PosKey, PlacedBlock> e : p.grid.entrySet()) {
                String id = e.getValue().palette.id;
                if (!"minecraft:air".equals(id) && !"minecraft:structure_void".equals(id)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        visited.add(e.getKey());
                        queue.add(e.getKey());
                    }
                }
            }
            int minPerimeter = 2 * (p.sx + p.sz) - 4;
            assertTrue(visited.size() >= minPerimeter,
                    p.name + ": weak y=0 foundation skirt (" + visited.size() + " < " + minPerimeter + ")");

            while (!queue.isEmpty()) {
                PosKey c = queue.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    PosKey nb = new PosKey(c.x + d[0], c.y + d[1], c.z + d[2]);
                    if (nonAir.contains(nb) && visited.add(nb)) {
                        queue.add(nb);
                    }
                }
            }
            Set<PosKey> floating = new HashSet<>(nonAir);
            floating.removeAll(visited);
            assertTrue(floating.isEmpty(),
                    p.name + ": found " + floating.size() + " floating blocks, sample="
                            + floating.stream().limit(5).toList());

            for (Map.Entry<PosKey, PlacedBlock> e : p.grid.entrySet()) {
                PosKey pos = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().be;

                if ("latexcraft:cell_light_strip".equals(pe.id)) {
                    String opp = OPPOSITE.get(pe.properties.get("facing"));
                    assertNotNull(opp, p.name + ": invalid light facing at " + pos);
                    int[] d = DIR_VEC.get(opp);
                    String sup = p.blockId(pos.x + d[0], pos.y + d[1], pos.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            p.name + ": weakly backed cell_light_strip at " + pos + " -> " + sup);
                } else if (pe.id.endsWith("_stairs") && "bottom".equals(pe.properties.getOrDefault("half", "bottom"))) {
                    for (int dy = 1; dy <= 2; dy++) {
                        String above = p.blockId(pos.x, pos.y + dy, pos.z);
                        assertTrue("minecraft:air".equals(above) || "latexcraft:cell_light_strip".equals(above),
                                p.name + ": stair headroom blocked at " + pos + " y+" + dy + " by " + above);
                    }
                } else if ("latexcraft:latex_tank_small".equals(pe.id)) {
                    assertNotNull(be, p.name + ": latex_tank_small missing BE NBT at " + pos);
                    assertEquals("latexcraft:latex_tank_be", be.get("id"));
                    assertEquals((byte) 1, be.get("Assembled"));
                    assertEquals(0, be.get("MasterOffsetX"));
                    assertEquals(0, be.get("MasterOffsetZ"));
                    if ("bottom".equals(pe.properties.get("part"))) {
                        totalSmallTanks++;
                        assertEquals("true", pe.properties.get("controller"));
                        assertEquals(0, be.get("MasterOffsetY"));
                        PlacedBlock top = p.grid.get(new PosKey(pos.x, pos.y + 1, pos.z));
                        assertNotNull(top, p.name + ": unpaired latex_tank_small bottom at " + pos);
                        assertEquals("latexcraft:latex_tank_small", top.palette.id);
                        assertEquals("top", top.palette.properties.get("part"));
                    }
                } else if ("minecraft:spawner".equals(pe.id)) {
                    totalSpawners++;
                    assertNotNull(be, p.name + ": spawner missing BE NBT");
                    @SuppressWarnings("unchecked")
                    Map<String, Object> spawnData = (Map<String, Object>) be.get("SpawnData");
                    assertNotNull(spawnData);
                    @SuppressWarnings("unchecked")
                    Map<String, Object> entity = (Map<String, Object>) spawnData.get("entity");
                    String entId = String.valueOf(entity.get("id"));
                    assertTrue(registeredEntities.contains(entId),
                            p.name + ": unregistered spawner entity " + entId);
                } else if ("minecraft:chest".equals(pe.id)) {
                    totalChests++;
                    assertNotNull(be, p.name + ": chest missing BE NBT at " + pos);
                    assertEquals("minecraft:chest", be.get("id"));
                    String lt = String.valueOf(be.get("LootTable"));
                    assertTrue(lt.startsWith("latexcraft:chests/" + STRUCT_ID),
                            p.name + ": unexpected chest loot table " + lt);
                }
            }
        }

        assertTrue(totalSmallTanks >= 10, "Expected >=10 assembled small tanks, got " + totalSmallTanks);
        assertTrue(totalSpawners >= 6, "Expected >=6 spawners across 6 wings, got " + totalSpawners);
        assertTrue(totalChests >= 10, "Expected >=10 loot chests across 6 wings, got " + totalChests);
    }

    @Test
    void sixJigsawPiecesAssembleCleanlyWithoutOverlapIntoImmenseWalkableComplex() {
        Map<String, int[]> offsets = new LinkedHashMap<>();
        Map<String, int[]> bboxes = new LinkedHashMap<>();
        offsets.put("center_reactor_hall", new int[]{0, 0, 0});

        ArrayDeque<String> queue = new ArrayDeque<>();
        queue.add("center_reactor_hall");

        while (!queue.isEmpty()) {
            String cur = queue.poll();
            int[] off = offsets.get(cur);
            ParsedPiece pb = pieces.get(cur);
            bboxes.put(cur, new int[]{off[0], off[1], off[2], off[0] + pb.sx - 1, off[1] + pb.sy - 1, off[2] + pb.sz - 1});

            for (JigsawNode j : pb.jigsaws) {
                assertEquals("minecraft:jigsaw", j.beId);
                assertEquals("aligned", j.joint);
                assertNotNull(j.finalState);
                if ("minecraft:empty".equals(j.pool)) {
                    continue;
                }
                assertTrue(j.pool.startsWith("latexcraft:" + STRUCT_ID + "/"),
                        cur + ": unexpected pool " + j.pool);
                String childName = j.pool.substring(("latexcraft:" + STRUCT_ID + "/").length());
                ParsedPiece child = pieces.get(childName);
                assertNotNull(child, cur + ": unknown child piece " + childName);

                int[] dv = DIR_VEC.get(j.facing);
                int adjX = off[0] + j.pos.x + dv[0];
                int adjY = off[1] + j.pos.y + dv[1];
                int adjZ = off[2] + j.pos.z + dv[2];

                String neededFacing = OPPOSITE.get(j.facing);
                List<JigsawNode> matches = child.jigsaws.stream()
                        .filter(cj -> cj.name.equals(j.target) && cj.facing.equals(neededFacing))
                        .toList();
                assertEquals(1, matches.size(),
                        cur + "->" + childName + ": expected 1 matching incoming jigsaw for target=" + j.target);
                JigsawNode cj = matches.get(0);
                assertNull(offsets.put(childName, new int[]{adjX - cj.pos.x, adjY - cj.pos.y, adjZ - cj.pos.z}),
                        "Duplicate placement of " + childName);
                queue.add(childName);
            }
        }

        assertEquals(Set.copyOf(EXPECTED_PIECES), offsets.keySet(),
                "All 6 Jigsaw pieces must assemble cleanly from center_reactor_hall");

        // Verify 0 pairwise bounding-box overlaps across all 6 assembled pieces
        List<String> names = new ArrayList<>(bboxes.keySet());
        for (int i = 0; i < names.size(); i++) {
            for (int j = i + 1; j < names.size(); j++) {
                int[] a = bboxes.get(names.get(i));
                int[] b = bboxes.get(names.get(j));
                boolean overlap = a[0] <= b[3] && a[3] >= b[0]
                        && a[1] <= b[4] && a[4] >= b[1]
                        && a[2] <= b[5] && a[5] >= b[2];
                assertFalse(overlap, "Bounding-box overlap between " + names.get(i) + " and " + names.get(j));
            }
        }

        // Assemble full voxel world & check overall span >= 60 x 28 x 60 + 3D player walkability to all chests
        Map<PosKey, String> world = new HashMap<>();
        List<PosKey> chests = new ArrayList<>();
        int minX = Integer.MAX_VALUE, maxX = Integer.MIN_VALUE;
        int minY = Integer.MAX_VALUE, maxY = Integer.MIN_VALUE;
        int minZ = Integer.MAX_VALUE, maxZ = Integer.MIN_VALUE;

        for (Map.Entry<String, int[]> entry : offsets.entrySet()) {
            ParsedPiece pb = pieces.get(entry.getKey());
            int[] off = entry.getValue();
            for (Map.Entry<PosKey, PlacedBlock> be : pb.grid.entrySet()) {
                PosKey wp = new PosKey(off[0] + be.getKey().x, off[1] + be.getKey().y, off[2] + be.getKey().z);
                String id = be.getValue().palette.id;
                if ("minecraft:jigsaw".equals(id)) {
                    id = String.valueOf(be.getValue().be.get("final_state"));
                }
                world.put(wp, id);
                if (!"minecraft:air".equals(id)) {
                    minX = Math.min(minX, wp.x);
                    maxX = Math.max(maxX, wp.x);
                    minY = Math.min(minY, wp.y);
                    maxY = Math.max(maxY, wp.y);
                    minZ = Math.min(minZ, wp.z);
                    maxZ = Math.max(maxZ, wp.z);
                }
                if ("minecraft:chest".equals(id)) {
                    chests.add(wp);
                }
            }
        }

        int spanX = maxX - minX + 1;
        int spanY = maxY - minY + 1;
        int spanZ = maxZ - minZ + 1;
        assertTrue(spanX >= 60 && spanY >= 28 && spanZ >= 60,
                "Expected immense >= 60x28x60 assembled complex, got " + spanX + "x" + spanY + "x" + spanZ);

        // 3D walkability BFS from South Main Gate entrance (14, 6, 44)
        PosKey start = new PosKey(14, 6, 44);
        assertTrue(isWalkable(world, start), "Main south entrance " + start + " must be walkable");
        Set<PosKey> visited = new HashSet<>();
        ArrayDeque<PosKey> wq = new ArrayDeque<>();
        visited.add(start);
        wq.add(start);
        while (!wq.isEmpty()) {
            PosKey c = wq.poll();
            for (int[] h : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                for (int dy : new int[]{0, 1, -1}) {
                    PosKey nb = new PosKey(c.x + h[0], c.y + dy, c.z + h[1]);
                    if (!visited.contains(nb) && isWalkable(world, nb)) {
                        visited.add(nb);
                        wq.add(nb);
                    }
                }
            }
        }
        assertTrue(visited.size() >= 1500, "Expected >=1500 walkable tiles across all 6 wings, got " + visited.size());
        for (PosKey chest : chests) {
            boolean reachable = false;
            for (int[] h : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                for (int dy : new int[]{0, -1}) {
                    if (visited.contains(new PosKey(chest.x + h[0], chest.y + dy, chest.z + h[1]))) {
                        reachable = true;
                    }
                }
            }
            assertTrue(reachable, "Chest at " + chest + " is unreachable from South Main Gate!");
        }
    }

    @Test
    void worldgenStructureTemplatePoolsBiomeTagAndLootTablesAreValidMc264() throws IOException {
        // 1. worldgen/structure JSON
        JsonObject struct = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + STRUCT_ID + ".json"));
        assertEquals("minecraft:jigsaw", struct.get("type").getAsString());
        assertEquals("#latexcraft:has_structure/" + STRUCT_ID, struct.get("biomes").getAsString());
        assertEquals("latexcraft:" + STRUCT_ID + "/start", struct.get("start_pool").getAsString());
        assertEquals("WORLD_SURFACE_WG", struct.get("project_start_to_heightmap").getAsString());
        assertEquals("surface_structures", struct.get("step").getAsString());
        assertTrue(struct.get("size").getAsInt() >= 2 && struct.get("size").getAsInt() <= 7);
        assertTrue(struct.get("max_distance_from_center").getAsInt() >= 64);

        JsonArray spawns = struct.getAsJsonObject("spawn_overrides")
                .getAsJsonObject("monster")
                .getAsJsonArray("spawns");
        assertTrue(spawns.size() >= 4);
        for (JsonElement el : spawns) {
            JsonObject sp = el.getAsJsonObject();
            String type = sp.get("type").getAsString();
            assertTrue(registeredEntities.contains(type), "Unregistered spawn_overrides entity: " + type);
            assertTrue(sp.has("count"), "MC 26.4 spawn_overrides must use 'count'");
            assertFalse(sp.has("minCount") || sp.has("maxCount"), "Legacy minCount/maxCount forbidden");
        }

        // 2. All 6 template_pool JSONs resolve 1:1 to existing .nbt files
        for (String poolName : EXPECTED_POOLS) {
            JsonObject pool = parseJsonNoBom(
                    dataRoot.resolve("worldgen/template_pool/" + STRUCT_ID + "/" + poolName + ".json"));
            assertEquals("minecraft:empty", pool.get("fallback").getAsString());
            JsonArray elements = pool.getAsJsonArray("elements");
            assertEquals(1, elements.size());
            JsonObject elem = elements.get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("minecraft:single_pool_element", elem.get("element_type").getAsString());
            assertEquals("rigid", elem.get("projection").getAsString());
            String loc = elem.get("location").getAsString();
            assertTrue(loc.startsWith("latexcraft:" + STRUCT_ID + "/"));
            String pieceName = loc.substring(("latexcraft:" + STRUCT_ID + "/").length());
            assertTrue(pieces.containsKey(pieceName), "Template pool references missing NBT: " + loc);
        }

        // 3. Biome tag JSON
        JsonObject tag = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/has_structure/" + STRUCT_ID + ".json"));
        assertFalse(tag.get("replace").getAsBoolean());
        Set<String> tagBiomes = new HashSet<>();
        for (JsonElement el : tag.getAsJsonArray("values")) {
            tagBiomes.add(el.getAsString());
        }
        assertEquals(EXPECTED_BIOMES, tagBiomes);

        // 4. Both chest loot tables (MC 26.4 singular 'modifier', valid items, 0 boss seeds, 0 duplicate entries/pool)
        for (String suffix : List.of("_supply", "_vault")) {
            Path ltPath = dataRoot.resolve("loot_table/chests/" + STRUCT_ID + suffix + ".json");
            JsonObject lt = parseJsonNoBom(ltPath);
            assertEquals("minecraft:chest", lt.get("type").getAsString());
            JsonArray pools = lt.getAsJsonArray("pools");
            assertTrue(pools.size() >= 2);
            for (JsonElement pEl : pools) {
                Set<String> seenInPool = new HashSet<>();
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    JsonObject entry = eEl.getAsJsonObject();
                    assertFalse(entry.has("functions"), "Legacy 'functions' array forbidden in MC 26.4 loot table");
                    String item = entry.get("name").getAsString();
                    assertFalse(FORBIDDEN_BOSS_TREE_IDS.contains(item), "Forbidden boss seed/tree item in loot: " + item);
                    assertTrue(seenInPool.add(item), "Duplicate item in loot pool: " + item);
                    if (item.startsWith("latexcraft:")) {
                        assertTrue(registeredItems.contains(item), "Unregistered latexcraft loot item: " + item);
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers: Pure-Java GZIP NBT Reader & Walkability Check
    // -------------------------------------------------------------------------

    private static boolean isWalkable(Map<PosKey, String> world, PosKey p) {
        String below = world.getOrDefault(new PosKey(p.x, p.y - 1, p.z), "minecraft:air");
        if ("minecraft:air".equals(below)
                || "latexcraft:cell_light_strip".equals(below)
                || "latexcraft:reinforced_prison_door".equals(below)
                || below.endsWith("_railing")
                || below.contains("liquid")) {
            return false;
        }
        String at = world.getOrDefault(p, "minecraft:air");
        String above = world.getOrDefault(new PosKey(p.x, p.y + 1, p.z), "minecraft:air");
        boolean atOk = "minecraft:air".equals(at)
                || "latexcraft:cell_light_strip".equals(at)
                || "latexcraft:reinforced_prison_door".equals(at)
                || at.endsWith("_stairs");
        boolean aboveOk = "minecraft:air".equals(above)
                || "latexcraft:cell_light_strip".equals(above)
                || "latexcraft:reinforced_prison_door".equals(above);
        return atOk && aboveOk;
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }

    @SuppressWarnings("unchecked")
    private static ParsedPiece parseGzipNbt(String name, Path nbtPath) throws IOException {
        byte[] raw = Files.readAllBytes(nbtPath);
        assertTrue(raw.length >= 2 && raw[0] == (byte) 0x1F && raw[1] == (byte) 0x8B,
                name + ": invalid GZIP header");
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(
                new GZIPInputStream(new ByteArrayInputStream(raw))))) {
            assertEquals(10, in.readUnsignedByte(), name + ": root must be TAG_Compound");
            readNbtString(in);
            root = readCompound(in);
        }

        int dv = ((Number) root.get("DataVersion")).intValue();
        List<Object> size = (List<Object>) root.get("size");
        int sx = ((Number) size.get(0)).intValue();
        int sy = ((Number) size.get(1)).intValue();
        int sz = ((Number) size.get(2)).intValue();

        List<PaletteEntry> palette = new ArrayList<>();
        for (Object obj : (List<Object>) root.get("palette")) {
            Map<String, Object> pe = (Map<String, Object>) obj;
            boolean legacy = pe.containsKey("Name") || pe.containsKey("Properties");
            String id = pe.get("id") instanceof String s ? s : null;
            Map<String, String> props = new LinkedHashMap<>();
            if (pe.get("properties") instanceof Map<?, ?> pm) {
                for (Map.Entry<?, ?> e : pm.entrySet()) {
                    props.put(String.valueOf(e.getKey()), String.valueOf(e.getValue()));
                }
            }
            palette.add(new PaletteEntry(id, Collections.unmodifiableMap(props), legacy));
        }

        Map<PosKey, PlacedBlock> grid = new HashMap<>();
        List<JigsawNode> jigsaws = new ArrayList<>();
        for (Object obj : (List<Object>) root.get("blocks")) {
            Map<String, Object> blk = (Map<String, Object>) obj;
            List<Object> pos = (List<Object>) blk.get("pos");
            int x = ((Number) pos.get(0)).intValue();
            int y = ((Number) pos.get(1)).intValue();
            int z = ((Number) pos.get(2)).intValue();
            assertTrue(x >= 0 && x < sx && y >= 0 && y < sy && z >= 0 && z < sz, name + ": OOB pos");
            int state = ((Number) blk.get("state")).intValue();
            PaletteEntry pe = palette.get(state);
            Map<String, Object> be = blk.get("nbt") instanceof Map<?, ?> m ? (Map<String, Object>) m : null;
            PosKey pk = new PosKey(x, y, z);
            assertNull(grid.put(pk, new PlacedBlock(pe, be)), name + ": duplicate block at " + pk);
            if ("minecraft:jigsaw".equals(pe.id)) {
                assertNotNull(be, name + ": jigsaw missing BE NBT at " + pk);
                String orient = pe.properties.get("orientation");
                assertNotNull(orient, name + ": jigsaw missing orientation at " + pk);
                String facing = orient.split("_")[0];
                jigsaws.add(new JigsawNode(
                        pk,
                        facing,
                        String.valueOf(be.get("id")),
                        String.valueOf(be.get("name")),
                        String.valueOf(be.get("target")),
                        String.valueOf(be.get("pool")),
                        String.valueOf(be.get("final_state")),
                        String.valueOf(be.get("joint"))
                ));
            }
        }
        return new ParsedPiece(name, dv, sx, sy, sz, palette, grid, jigsaws);
    }

    private static String readNbtString(DataInputStream in) throws IOException {
        int len = in.readUnsignedShort();
        byte[] buf = in.readNBytes(len);
        return new String(buf, StandardCharsets.UTF_8);
    }

    private static Map<String, Object> readCompound(DataInputStream in) throws IOException {
        Map<String, Object> map = new LinkedHashMap<>();
        while (true) {
            int type = in.readUnsignedByte();
            if (type == 0) {
                return map;
            }
            String key = readNbtString(in);
            map.put(key, readTagPayload(in, type));
        }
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
                int elemType = in.readUnsignedByte();
                int count = in.readInt();
                List<Object> list = new ArrayList<>(Math.max(0, count));
                for (int i = 0; i < count; i++) {
                    list.add(readTagPayload(in, elemType));
                }
                yield list;
            }
            case 10 -> readCompound(in);
            case 11 -> {
                int n = in.readInt();
                int[] arr = new int[n];
                for (int i = 0; i < n; i++) {
                    arr[i] = in.readInt();
                }
                yield arr;
            }
            case 12 -> {
                int n = in.readInt();
                long[] arr = new long[n];
                for (int i = 0; i < n; i++) {
                    arr[i] = in.readLong();
                }
                yield arr;
            }
            default -> throw new IOException("Unknown NBT tag type: " + type);
        };
    }

    private record PosKey(int x, int y, int z) {}

    private record PaletteEntry(String id, Map<String, String> properties, boolean hadLegacyNameOrProperties) {}

    private record PlacedBlock(PaletteEntry palette, Map<String, Object> be) {}

    private record JigsawNode(
            PosKey pos,
            String facing,
            String beId,
            String name,
            String target,
            String pool,
            String finalState,
            String joint
    ) {}

    private static final class ParsedPiece {
        final String name;
        final int dataVersion;
        final int sx, sy, sz;
        final List<PaletteEntry> palette;
        final Map<PosKey, PlacedBlock> grid;
        final List<JigsawNode> jigsaws;

        ParsedPiece(
                String name,
                int dataVersion,
                int sx,
                int sy,
                int sz,
                List<PaletteEntry> palette,
                Map<PosKey, PlacedBlock> grid,
                List<JigsawNode> jigsaws
        ) {
            this.name = name;
            this.dataVersion = dataVersion;
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.palette = palette;
            this.grid = grid;
            this.jigsaws = jigsaws;
        }

        String blockId(int x, int y, int z) {
            PlacedBlock b = grid.get(new PosKey(x, y, z));
            return b == null ? "minecraft:air" : b.palette.id;
        }
    }
}
