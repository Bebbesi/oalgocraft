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
import com.latexcraft.v2.flora.LatexFloraSoils;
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
 * Standalone MC 26.4 native NBT, 3D structural topology, 4-rotation invariance, player
 * reachability, worldgen schema, biome tag, and chest loot verification suite for the 5 Track F
 * Aquatic, Basin &amp; Marsh Landmarks.
 */
class TrackFAquaticLandmarksTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final int MAX_PIECE_EXTENT = 32;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> AQUATIC_LANDMARK_IDS = List.of(
            "sunken_latex_lighthouse",
            "pearlescent_stilt_outpost",
            "flooded_resin_lockgate",
            "floating_goo_research_barge",
            "bioluminescent_tide_shrine"
    );

    private static final Set<String> CANONICAL_TEN_DIMENSION_BIOMES = Set.of(
            "latexcraft:velvet_rubber_forest",
            "latexcraft:metallic_canopy_glades",
            "latexcraft:latex_basin",
            "latexcraft:crimson_resin_grottos",
            "latexcraft:rubber_wastes",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:bioluminescent_abyss_canyon",
            "latexcraft:obsidian_spire_highlands",
            "latexcraft:amethyst_crystal_savanna",
            "latexcraft:pearlescent_latex_marsh"
    );

    private static final Map<String, Set<String>> EXPECTED_LANDMARK_BIOMES = Map.of(
            "sunken_latex_lighthouse", Set.of("latexcraft:latex_basin", "latexcraft:pearlescent_latex_marsh"),
            "pearlescent_stilt_outpost", Set.of("latexcraft:pearlescent_latex_marsh"),
            "flooded_resin_lockgate", Set.of("latexcraft:latex_basin"),
            "floating_goo_research_barge", Set.of("latexcraft:latex_basin", "latexcraft:pearlescent_latex_marsh"),
            "bioluminescent_tide_shrine", Set.of(
                    "latexcraft:pearlescent_latex_marsh",
                    "latexcraft:bioluminescent_abyss_canyon"
            )
    );

    private static final Map<String, List<BlockPosKey>> LANDMARK_ENTRANCES = Map.of(
            "sunken_latex_lighthouse", List.of(new BlockPosKey(8, 5, 16)),
            "pearlescent_stilt_outpost", List.of(new BlockPosKey(9, 5, 16)),
            "flooded_resin_lockgate", List.of(new BlockPosKey(1, 6, 13), new BlockPosKey(21, 6, 13)),
            "floating_goo_research_barge", List.of(new BlockPosKey(10, 5, 12)),
            "bioluminescent_tide_shrine", List.of(new BlockPosKey(9, 5, 18))
    );

    private static final Set<String> FORBIDDEN_BLOCKS = Set.of(
            "latexcraft:latex_tree_seeds",
            "latexcraft:latex_tree_sapling",
            "latexcraft:latex_tree_fruit_block",
            "latexcraft:latex_tank_medium",
            "latexcraft:latex_tank_large",
            "latexcraft:latex_tank_giant",
            "minecraft:chain"
    );

    private static final Set<String> BAR_BLOCKS = Set.of(
            "latexcraft:steel_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_latex_glass_pane"
    );

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "latexcraft:cell_light_strip",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:rubber_steel_grate",
            "latexcraft:steel_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_latex_glass_pane",
            "minecraft:iron_chain",
            "latexcraft:hanging_goo_tendril",
            "latexcraft:resin_lotus",
            "latexcraft:bioluminescent_shelf_fungus"
    );

    private static final Set<String> VALID_LOTUS_LIQUIDS = Set.of(
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:liquid_goo_block",
            "minecraft:water"
    );

    private static final Set<String> SOIL_FLORA = Set.of(
            "latexcraft:luminous_goo_bell",
            "latexcraft:chrome_orchid",
            "latexcraft:latex_pitcher_plant",
            "latexcraft:glowing_resin_bush",
            "latexcraft:velvet_rubber_blossom"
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
    static void loadAquaticLandmarksAndRegistries() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");

        registeredLatexBlockIds = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("blockstates"))) {
            walk.filter(p -> p.toString().endsWith(".json"))
                    .forEach(p -> {
                        String fn = p.getFileName().toString();
                        registeredLatexBlockIds.add("latexcraft:" + fn.substring(0, fn.length() - 5));
                    });
        }
        for (String id : ModIds.BLOCK_IDS) {
            registeredLatexBlockIds.add("latexcraft:" + id);
        }
        for (String id : ModIdsV2.BLOCK_IDS) {
            registeredLatexBlockIds.add("latexcraft:" + id);
        }

        registeredLatexItemIds = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            walk.filter(p -> p.toString().endsWith(".json"))
                    .forEach(p -> {
                        String fn = p.getFileName().toString();
                        registeredLatexItemIds.add("latexcraft:" + fn.substring(0, fn.length() - 5));
                    });
        }

        registeredLatexEntityIds = new HashSet<>();
        for (String id : ModIdsV2.ENTITY_IDS) {
            registeredLatexEntityIds.add("latexcraft:" + id);
        }

        structures = new LinkedHashMap<>();
        for (String id : AQUATIC_LANDMARK_IDS) {
            Path nbtPath = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(nbtPath), "Missing aquatic landmark NBT: " + nbtPath);
            structures.put(id, parseNativeMc264StructureNbt(id, nbtPath));
        }
    }

    @Test
    void allFiveAquaticLandmarksUseNativeMc264NbtFormatWithin32CubeAndValidBlocks() {
        assertEquals(5, structures.size());
        for (ParsedStructure s : structures.values()) {
            assertEquals(MC_26_4_DATA_VERSION, s.dataVersion,
                    s.name + ": must use native MC 26.4 DataVersion 5136");
            assertTrue(s.sx >= 1 && s.sx <= MAX_PIECE_EXTENT
                            && s.sy >= 1 && s.sy <= MAX_PIECE_EXTENT
                            && s.sz >= 1 && s.sz <= MAX_PIECE_EXTENT,
                    s.name + ": dimensions exceed 32x32x32: " + s.sx + "x" + s.sy + "x" + s.sz);
            assertFalse(s.palette.isEmpty(), s.name + ": empty palette");
            assertTrue(s.grid.size() >= 500, s.name + ": structure unexpectedly sparse (" + s.grid.size() + ")");

            for (PaletteEntry pe : s.palette) {
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.id),
                        s.name + ": forbidden block in structure: " + pe.id);
                if ("latexcraft:vulcanized_basalt".equals(pe.id)) {
                    assertFalse(pe.props.containsKey("axis"),
                            s.name + ": plain latexcraft:vulcanized_basalt must NOT carry 'axis' property");
                }
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredLatexBlockIds.contains(pe.id),
                            s.name + ": unregistered latexcraft block ID: " + pe.id);
                } else if (pe.id.startsWith("minecraft:")) {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.id).matches(),
                            s.name + ": malformed vanilla block ID: " + pe.id);
                } else {
                    throw new AssertionError(s.name + ": unexpected block namespace: " + pe.id);
                }
            }
        }
    }

    @Test
    void zeroFloatingBlocksValidFixturesFloraSmallTanksAndTpsCappedSpawners() {
        int totalSmallTanks = 0;
        int totalSpawners = 0;

        for (ParsedStructure s : structures.values()) {
            // 6-neighbor BFS from y=0 foundation -> 0 floating blocks
            Set<BlockPosKey> nonAir = new HashSet<>();
            ArrayDeque<BlockPosKey> queue = new ArrayDeque<>();
            Set<BlockPosKey> visited = new HashSet<>();
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                String bid = e.getValue().palette.id;
                if (!"minecraft:air".equals(bid) && !"minecraft:structure_void".equals(bid)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        visited.add(e.getKey());
                        queue.add(e.getKey());
                    }
                }
            }
            assertFalse(visited.isEmpty(), s.name + ": missing y=0 foundation blocks");
            while (!queue.isEmpty()) {
                BlockPosKey c = queue.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    BlockPosKey nb = new BlockPosKey(c.x + d[0], c.y + d[1], c.z + d[2]);
                    if (nonAir.contains(nb) && visited.add(nb)) {
                        queue.add(nb);
                    }
                }
            }
            Set<BlockPosKey> floating = new HashSet<>(nonAir);
            floating.removeAll(visited);
            assertTrue(floating.isEmpty(),
                    s.name + ": found " + floating.size() + " floating block(s), sample="
                            + floating.stream().limit(5).map(p -> p + "=" + s.blockId(p)).toList());

            int lightCount = 0;
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                BlockPosKey p = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().beNbt;

                if (BAR_BLOCKS.contains(pe.id)) {
                    boolean conn = "true".equals(pe.props.get("north"))
                            || "true".equals(pe.props.get("south"))
                            || "true".equals(pe.props.get("east"))
                            || "true".equals(pe.props.get("west"));
                    assertTrue(conn, s.name + ": isolated bar/railing " + pe.id + " at " + p);
                } else if ("latexcraft:cell_light_strip".equals(pe.id)
                        || "latexcraft:bioluminescent_shelf_fungus".equals(pe.id)) {
                    if ("latexcraft:cell_light_strip".equals(pe.id)) {
                        lightCount++;
                    }
                    int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d, s.name + ": missing facing on " + pe.id + " at " + p);
                    String sup = s.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            s.name + ": weakly backed " + pe.id + " at " + p + " (sup=" + sup + ")");
                } else if ("latexcraft:latex_valve_wheel".equals(pe.id)) {
                    int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d, s.name + ": missing facing on latex_valve_wheel at " + p);
                    assertFalse("minecraft:air".equals(s.blockId(p.x + d[0], p.y + d[1], p.z + d[2])),
                            s.name + ": floating latex_valve_wheel at " + p);
                } else if (pe.id.endsWith("_stairs") && "bottom".equals(pe.props.getOrDefault("half", "bottom"))) {
                    for (int dy = 1; dy <= 2; dy++) {
                        String above = s.blockId(p.x, p.y + dy, p.z);
                        assertTrue("minecraft:air".equals(above) || "latexcraft:cell_light_strip".equals(above),
                                s.name + ": stair headroom blocked at " + p + " y+" + dy + " by " + above);
                    }
                } else if ("latexcraft:hanging_goo_tendril".equals(pe.id)) {
                    assertFalse("minecraft:air".equals(s.blockId(p.x, p.y + 1, p.z)),
                            s.name + ": floating tendril at " + p);
                    String below = s.blockId(p.x, p.y - 1, p.z);
                    String expectedTip = "latexcraft:hanging_goo_tendril".equals(below) ? "false" : "true";
                    assertEquals(expectedTip, pe.props.get("tip"), s.name + ": bad tendril tip at " + p);
                } else if ("latexcraft:dripping_latex_stalactite".equals(pe.id)
                        && "true".equals(pe.props.get("hanging"))) {
                    assertFalse("minecraft:air".equals(s.blockId(p.x, p.y + 1, p.z)),
                            s.name + ": floating stalactite at " + p);
                } else if ("latexcraft:resin_lotus".equals(pe.id)) {
                    assertTrue(VALID_LOTUS_LIQUIDS.contains(s.blockId(p.x, p.y - 1, p.z)),
                            s.name + ": resin_lotus at " + p + " must float on liquid");
                } else if (SOIL_FLORA.contains(pe.id)) {
                    String below = s.blockId(p.x, p.y - 1, p.z);
                    assertTrue(below.startsWith("latexcraft:")
                                    && LatexFloraSoils.DIMENSION_SOIL_PATHS.contains(below.substring("latexcraft:".length())),
                            s.name + ": flora " + pe.id + " at " + p + " on non-soil " + below);
                } else if ("latexcraft:latex_tank_small".equals(pe.id)) {
                    assertNotNull(be, s.name + ": latex_tank_small missing BE NBT at " + p);
                    assertEquals("latexcraft:latex_tank_be", be.get("id"));
                    assertEquals((byte) 1, be.get("Assembled"));
                    assertEquals(0, be.get("MasterOffsetX"));
                    assertEquals(0, be.get("MasterOffsetZ"));
                    if ("bottom".equals(pe.props.get("part"))) {
                        totalSmallTanks++;
                        assertEquals("true", pe.props.get("controller"));
                        assertEquals(0, be.get("MasterOffsetY"));
                        assertEquals(0, be.get("LocalY"));
                        PlacedBlock top = s.grid.get(new BlockPosKey(p.x, p.y + 1, p.z));
                        assertNotNull(top, s.name + ": unpaired small tank bottom at " + p);
                        assertEquals("latexcraft:latex_tank_small", top.palette.id);
                        assertEquals("top", top.palette.props.get("part"));
                    } else {
                        assertEquals("top", pe.props.get("part"));
                        assertEquals("false", pe.props.get("controller"));
                        assertEquals(-1, be.get("MasterOffsetY"));
                        assertEquals(1, be.get("LocalY"));
                    }
                } else if ("minecraft:spawner".equals(pe.id)) {
                    totalSpawners++;
                    assertNotNull(be, s.name + ": spawner missing BE NBT at " + p);
                    assertEquals("minecraft:mob_spawner", be.get("id"));
                    int spawnCount = ((Number) be.get("SpawnCount")).intValue();
                    int maxNearby = ((Number) be.get("MaxNearbyEntities")).intValue();
                    int minDelay = ((Number) be.get("MinSpawnDelay")).intValue();
                    int maxDelay = ((Number) be.get("MaxSpawnDelay")).intValue();
                    assertTrue(spawnCount >= 1 && spawnCount <= 2, s.name + ": SpawnCount out of [1..2]");
                    assertTrue(maxNearby >= 1 && maxNearby <= 4, s.name + ": MaxNearbyEntities out of [1..4]");
                    assertTrue(minDelay >= 200 && maxDelay <= 600 && minDelay <= maxDelay,
                            s.name + ": spawner delay bounds unsafe");
                    @SuppressWarnings("unchecked")
                    Map<String, Object> spawnData = (Map<String, Object>) be.get("SpawnData");
                    @SuppressWarnings("unchecked")
                    Map<String, Object> ent = (Map<String, Object>) spawnData.get("entity");
                    String entId = String.valueOf(ent.get("id"));
                    assertTrue(registeredLatexEntityIds.contains(entId),
                            s.name + ": spawner references unknown entity " + entId);
                }
            }
            assertTrue(lightCount >= 5, s.name + ": expected >=5 wall-backed cell_light_strip lights, got " + lightCount);
        }

        assertTrue(totalSmallTanks >= 5, "Expected >=5 assembled small tanks across aquatic landmarks, got " + totalSmallTanks);
        assertTrue(totalSpawners >= 3, "Expected >=3 TPS-capped spawners across aquatic landmarks, got " + totalSpawners);
    }

    @Test
    void allFiveLandmarksSurviveFourRotationsAndKeepEveryChestReachable() {
        Set<String> passable = Set.of(
                "minecraft:air",
                "latexcraft:cell_light_strip",
                "latexcraft:hanging_goo_tendril",
                "latexcraft:resin_lotus",
                "latexcraft:rubber_lily_cluster",
                "latexcraft:luminous_goo_bell",
                "latexcraft:chrome_orchid",
                "latexcraft:latex_pitcher_plant",
                "latexcraft:glowing_resin_bush",
                "latexcraft:bioluminescent_shelf_fungus",
                "minecraft:ladder",
                "minecraft:iron_chain"
        );

        int totalChests = 0;
        for (ParsedStructure s : structures.values()) {
            // 1. 4-rotation horizontal invariance (0, 90, 180, 270 deg CW)
            for (int rot = 0; rot < 4; rot++) {
                int rsx = (rot % 2 == 0) ? s.sx : s.sz;
                int rsz = (rot % 2 == 0) ? s.sz : s.sx;
                Map<BlockPosKey, PlacedBlock> rotGrid = new HashMap<>(s.grid.size() * 2);
                for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                    BlockPosKey rp = rotateHorizontal(e.getKey(), s.sx, s.sz, rot);
                    assertTrue(rp.x >= 0 && rp.x < rsx && rp.y >= 0 && rp.y < s.sy && rp.z >= 0 && rp.z < rsz);
                    assertNull(rotGrid.put(rp, rotatePlacedBlock(e.getValue(), rot)),
                            s.name + " rot=" + (rot * 90) + ": collision at " + rp);
                }
                for (Map.Entry<BlockPosKey, PlacedBlock> e : rotGrid.entrySet()) {
                    BlockPosKey p = e.getKey();
                    PaletteEntry pe = e.getValue().palette;
                    if ("latexcraft:cell_light_strip".equals(pe.id)
                            || "latexcraft:bioluminescent_shelf_fungus".equals(pe.id)) {
                        int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                        PlacedBlock sup = rotGrid.get(new BlockPosKey(p.x + d[0], p.y + d[1], p.z + d[2]));
                        String supId = (sup == null) ? "minecraft:air" : sup.palette.id;
                        assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(supId) || supId.endsWith("_stairs"),
                                s.name + " rot=" + (rot * 90) + ": fixture lost solid support at " + p);
                    }
                }
            }

            // 2. 3D 2-block-tall player reachability from entrance to every chest & lectern
            Set<BlockPosKey> visited = new HashSet<>();
            ArrayDeque<BlockPosKey> queue = new ArrayDeque<>();
            for (BlockPosKey st : LANDMARK_ENTRANCES.get(s.name)) {
                assertTrue(canPlayerStand(s, st.x, st.y, st.z, passable),
                        s.name + ": entrance not standable at " + st);
                if (visited.add(st)) {
                    queue.add(st);
                }
            }
            while (!queue.isEmpty()) {
                BlockPosKey c = queue.poll();
                if ("minecraft:ladder".equals(s.blockId(c))) {
                    for (int dy : new int[]{-1, 1}) {
                        BlockPosKey nb = new BlockPosKey(c.x, c.y + dy, c.z);
                        if (!visited.contains(nb) && canPlayerStand(s, nb.x, nb.y, nb.z, passable)) {
                            visited.add(nb);
                            queue.add(nb);
                        }
                    }
                }
                for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                    for (int dy : new int[]{0, 1, -1, -2}) {
                        int nx = c.x + d[0];
                        int ny = c.y + dy;
                        int nz = c.z + d[1];
                        BlockPosKey nb = new BlockPosKey(nx, ny, nz);
                        if (visited.contains(nb)) {
                            continue;
                        }
                        if (dy == 1 && !passable.contains(s.blockId(c.x, c.y + 2, c.z))) {
                            continue;
                        }
                        if (canPlayerStand(s, nx, ny, nz, passable)) {
                            visited.add(nb);
                            queue.add(nb);
                        }
                    }
                }
            }

            int structChests = 0;
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                String bid = e.getValue().palette.id;
                if (!"minecraft:chest".equals(bid) && !"minecraft:lectern".equals(bid)) {
                    continue;
                }
                BlockPosKey t = e.getKey();
                if ("minecraft:chest".equals(bid)) {
                    structChests++;
                    totalChests++;
                    String above = s.blockId(t.x, t.y + 1, t.z);
                    assertTrue("minecraft:air".equals(above)
                                    || "latexcraft:containment_glass".equals(above)
                                    || "latexcraft:industrial_catwalk".equals(above)
                                    || "latexcraft:cell_light_strip".equals(above),
                            s.name + ": chest blocked above at " + t + " by " + above);
                }
                int[] fd = DIR_DELTA.get(e.getValue().palette.props.get("facing"));
                assertNotNull(fd);
                assertTrue(passable.contains(s.blockId(t.x + fd[0], t.y, t.z + fd[2])),
                        s.name + ": " + bid + " front blocked at " + t);
                assertTrue(passable.contains(s.blockId(t.x + fd[0], t.y + 1, t.z + fd[2])),
                        s.name + ": " + bid + " front headroom blocked at " + t);

                boolean reached = visited.stream().anyMatch(
                        v -> Math.abs(v.x - t.x) + Math.abs(v.z - t.z) <= 2 && Math.abs(v.y - t.y) <= 1
                );
                assertTrue(reached, s.name + ": unreachable " + bid + " at " + t);
            }
            assertTrue(structChests >= 2, s.name + ": expected >=2 loot chests, got " + structChests);
        }
        assertEquals(10, totalChests, "Expected 10 reachable loot chests across the 5 aquatic landmarks");
    }

    @Test
    void worldgenStructuresTemplatePoolsBiomeTagsAndLootTablesAreValidMc264() throws IOException {
        for (String id : AQUATIC_LANDMARK_IDS) {
            // 1. worldgen/structure/<id>.json
            JsonObject structJson = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            assertEquals("minecraft:jigsaw", structJson.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, structJson.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, structJson.get("start_pool").getAsString());
            assertEquals("surface_structures", structJson.get("step").getAsString());
            assertEquals("WORLD_SURFACE_WG", structJson.get("project_start_to_heightmap").getAsString());
            int startY = structJson.getAsJsonObject("start_height").get("absolute").getAsInt();
            assertTrue(startY <= -4, id + ": start_height must embed deep foundation <= -4");
            String adapt = structJson.get("terrain_adaptation").getAsString();
            assertTrue("beard_box".equals(adapt) || "beard_thin".equals(adapt), id + ": invalid terrain_adaptation");

            JsonArray spawns = structJson.getAsJsonObject("spawn_overrides")
                    .getAsJsonObject("monster")
                    .getAsJsonArray("spawns");
            assertTrue(spawns.size() >= 3, id + ": expected >=3 monster spawn_overrides");
            for (JsonElement spEl : spawns) {
                JsonObject sp = spEl.getAsJsonObject();
                String entId = sp.get("type").getAsString();
                assertTrue(registeredLatexEntityIds.contains(entId), id + ": unknown spawn_overrides mob " + entId);
                assertTrue(sp.has("count"), id + ": MC 26.4 spawn entry requires 'count'");
                assertFalse(sp.has("minCount") || sp.has("maxCount"), id + ": legacy minCount/maxCount forbidden");
            }

            // 2. worldgen/template_pool/<id>.json
            JsonObject poolJson = parseJsonNoBom(dataRoot.resolve("worldgen/template_pool/" + id + ".json"));
            JsonArray elems = poolJson.getAsJsonArray("elements");
            assertFalse(elems.isEmpty(), id + ": empty template_pool");
            String loc = elems.get(0).getAsJsonObject().getAsJsonObject("element").get("location").getAsString();
            assertEquals("latexcraft:" + id, loc, id + ": template_pool location mismatch");

            // 3. tags/worldgen/biome/has_structure/<id>.json
            JsonObject tagJson = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/has_structure/" + id + ".json"));
            assertFalse(tagJson.get("replace").getAsBoolean());
            Set<String> tagBiomes = new HashSet<>();
            for (JsonElement val : tagJson.getAsJsonArray("values")) {
                String bId = val.isJsonPrimitive()
                        ? val.getAsString()
                        : val.getAsJsonObject().get("id").getAsString();
                assertTrue(CANONICAL_TEN_DIMENSION_BIOMES.contains(bId),
                        id + ": unknown latex_dimension biome in tag: " + bId);
                tagBiomes.add(bId);
            }
            assertEquals(EXPECTED_LANDMARK_BIOMES.get(id), tagBiomes, id + ": biome tag mismatch");

            // 4. Referenced chest loot tables -> valid MC 26.4, registered items, zero boss seeds
            String expectedLootId = "latexcraft:chests/aquatic/" + id + "_loot";
            ParsedStructure s = structures.get(id);
            for (PlacedBlock pb : s.grid.values()) {
                if ("minecraft:chest".equals(pb.palette.id)) {
                    assertNotNull(pb.beNbt);
                    assertEquals("minecraft:chest", pb.beNbt.get("id"));
                    assertEquals(expectedLootId, pb.beNbt.get("LootTable"));
                }
            }

            Path ltPath = dataRoot.resolve("loot_table/chests/aquatic/" + id + "_loot.json");
            assertTrue(Files.isRegularFile(ltPath), "Missing chest loot table: " + ltPath);
            String rawLt = readUtf8NoBom(ltPath);
            assertFalse(rawLt.contains("latex_tree_seeds"), id + ": boss-exclusive latex_tree_seeds leaked");
            assertFalse(rawLt.contains("\"functions\"") || rawLt.contains("\"function\""),
                    id + ": legacy 'functions'/'function' forbidden in MC 26.4 loot tables");

            JsonObject ltObj = JsonParser.parseString(rawLt).getAsJsonObject();
            assertEquals("minecraft:chest", ltObj.get("type").getAsString());
            assertEquals(expectedLootId, ltObj.get("random_sequence").getAsString());
            JsonArray pools = ltObj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 2, id + ": expected >=2 loot pools");
            for (JsonElement pEl : pools) {
                Set<String> seenInPool = new HashSet<>();
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    JsonObject entry = eEl.getAsJsonObject();
                    String item = entry.get("name").getAsString();
                    assertTrue(seenInPool.add(item), id + ": duplicate item in loot pool: " + item);
                    assertTrue(entry.get("weight").getAsInt() > 0);
                    assertTrue(registeredLatexItemIds.contains(item),
                            id + ": unknown latexcraft item in chest loot: " + item);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers & Pure-Java Native MC 26.4 GZIP NBT Parser
    // -------------------------------------------------------------------------

    private static boolean canPlayerStand(ParsedStructure s, int x, int y, int z, Set<String> passable) {
        if (x < 0 || x >= s.sx || y < 1 || y >= s.sy - 1 || z < 0 || z >= s.sz) {
            return false;
        }
        String feet = s.blockId(x, y, z);
        String head = s.blockId(x, y + 1, z);
        String below = s.blockId(x, y - 1, z);
        if ("minecraft:ladder".equals(feet)) {
            return passable.contains(head);
        }
        if (feet.endsWith("_stairs")) {
            return passable.contains(head) && passable.contains(s.blockId(x, y + 2, z));
        }
        return passable.contains(feet) && passable.contains(head)
                && !"minecraft:air".equals(below)
                && !VALID_LOTUS_LIQUIDS.contains(below);
    }

    private static BlockPosKey rotateHorizontal(BlockPosKey p, int sx, int sz, int rotSteps) {
        return switch (rotSteps & 3) {
            case 0 -> p;
            case 1 -> new BlockPosKey(sz - 1 - p.z, p.y, p.x);
            case 2 -> new BlockPosKey(sx - 1 - p.x, p.y, sz - 1 - p.z);
            case 3 -> new BlockPosKey(p.z, p.y, sx - 1 - p.x);
            default -> p;
        };
    }

    private static String rotateFacingCw(String facing, int rotSteps) {
        List<String> ring = List.of("north", "east", "south", "west");
        int idx = ring.indexOf(facing);
        return idx < 0 ? facing : ring.get((idx + (rotSteps & 3)) & 3);
    }

    private static PlacedBlock rotatePlacedBlock(PlacedBlock pb, int rotSteps) {
        if ((rotSteps & 3) == 0 || pb.palette.props.isEmpty()) {
            return pb;
        }
        Map<String, String> np = new HashMap<>(pb.palette.props);
        if (np.containsKey("facing")) {
            np.put("facing", rotateFacingCw(np.get("facing"), rotSteps));
        }
        if (np.containsKey("axis") && (rotSteps & 1) == 1) {
            String ax = np.get("axis");
            if ("x".equals(ax)) {
                np.put("axis", "z");
            } else if ("z".equals(ax)) {
                np.put("axis", "x");
            }
        }
        if (np.containsKey("north") && np.containsKey("east") && np.containsKey("south") && np.containsKey("west")) {
            String n = pb.palette.props.get("north");
            String e = pb.palette.props.get("east");
            String s = pb.palette.props.get("south");
            String w = pb.palette.props.get("west");
            np.put(rotateFacingCw("north", rotSteps), n);
            np.put(rotateFacingCw("east", rotSteps), e);
            np.put(rotateFacingCw("south", rotSteps), s);
            np.put(rotateFacingCw("west", rotSteps), w);
        }
        return new PlacedBlock(new PaletteEntry(pb.palette.id, Collections.unmodifiableMap(np)), pb.beNbt);
    }

    private record BlockPosKey(int x, int y, int z) {
        @Override
        public String toString() {
            return "(" + x + "," + y + "," + z + ")";
        }
    }

    private record PaletteEntry(String id, Map<String, String> props) {}

    private record PlacedBlock(PaletteEntry palette, Map<String, Object> beNbt) {}

    private static final class ParsedStructure {
        final String name;
        final int dataVersion;
        final int sx;
        final int sy;
        final int sz;
        final List<PaletteEntry> palette;
        final Map<BlockPosKey, PlacedBlock> grid;

        ParsedStructure(
                String name,
                int dataVersion,
                int sx,
                int sy,
                int sz,
                List<PaletteEntry> palette,
                Map<BlockPosKey, PlacedBlock> grid
        ) {
            this.name = name;
            this.dataVersion = dataVersion;
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.palette = palette;
            this.grid = grid;
        }

        String blockId(BlockPosKey key) {
            PlacedBlock pb = grid.get(key);
            return pb == null ? "minecraft:air" : pb.palette.id;
        }

        String blockId(int x, int y, int z) {
            if (x < 0 || x >= sx || y < 0 || y >= sy || z < 0 || z >= sz) {
                return "minecraft:air";
            }
            return blockId(new BlockPosKey(x, y, z));
        }
    }

    @SuppressWarnings("unchecked")
    private static ParsedStructure parseNativeMc264StructureNbt(String name, Path path) throws IOException {
        byte[] gzBytes = Files.readAllBytes(path);
        assertTrue(gzBytes.length > 18 && gzBytes[0] == 0x1F && gzBytes[1] == (byte) 0x8B,
                name + ": invalid GZIP header");
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(
                new GZIPInputStream(new ByteArrayInputStream(gzBytes))))) {
            assertEquals(10, in.readByte(), name + ": NBT root must be TAG_Compound");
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
        for (int i = 0; i < rawPalette.size(); i++) {
            Map<String, Object> entry = rawPalette.get(i);
            assertTrue(entry.containsKey("id"),
                    name + " palette[" + i + "]: MC 26.4 requires lowercase 'id'");
            assertFalse(entry.containsKey("Name") || entry.containsKey("Properties"),
                    name + " palette[" + i + "]: legacy 'Name'/'Properties' forbidden at DataVersion 5136");
            String blockId = String.valueOf(entry.get("id"));
            Map<String, String> props = new HashMap<>();
            if (entry.containsKey("properties")) {
                Map<String, Object> rawProps = (Map<String, Object>) entry.get("properties");
                for (Map.Entry<String, Object> pe : rawProps.entrySet()) {
                    props.put(pe.getKey(), String.valueOf(pe.getValue()));
                }
            }
            palette.add(new PaletteEntry(blockId, Collections.unmodifiableMap(props)));
        }

        List<Map<String, Object>> rawBlocks = (List<Map<String, Object>>) root.get("blocks");
        Map<BlockPosKey, PlacedBlock> grid = new HashMap<>(rawBlocks.size() * 2);
        for (Map<String, Object> blk : rawBlocks) {
            List<Integer> pos = (List<Integer>) blk.get("pos");
            int x = pos.get(0);
            int y = pos.get(1);
            int z = pos.get(2);
            assertTrue(x >= 0 && x < sx && y >= 0 && y < sy && z >= 0 && z < sz,
                    name + ": out-of-bounds block pos (" + x + "," + y + "," + z + ")");
            int stateIdx = ((Number) blk.get("state")).intValue();
            assertTrue(stateIdx >= 0 && stateIdx < palette.size(),
                    name + ": palette index out of bounds: " + stateIdx);
            Map<String, Object> beNbt = (Map<String, Object>) blk.get("nbt");
            grid.put(new BlockPosKey(x, y, z), new PlacedBlock(palette.get(stateIdx), beNbt));
        }

        return new ParsedStructure(name, dataVersion, sx, sy, sz, palette, grid);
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
