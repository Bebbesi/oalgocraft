package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.ByteArrayInputStream;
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
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.NbtAccounter;
import net.minecraft.nbt.NbtIo;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Exhaustive standalone MC 26.4 Native Option-A NBT (`DataVersion=5136`, lowercase
 * `id`/`properties`), 3D structural topology, player walkability, aquatic/gothic/lab decor
 * support, underground Y=14..46 & surface placement, `"replace": false` biome tags, and
 * `loot_table/chests/v62/` schema test for Wave v1.0.62 Track M: 4 Aquatic & Deep-Cave Wonders.
 */
class V62AquaticCaveStructuresTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> STRUCTURE_IDS = List.of(
            "sunken_coral_atlantis_arch",
            "abyssal_trench_listening_post",
            "cave_glowing_mushroom_grotto",
            "cave_subterranean_obsidian_palace"
    );

    private static final Map<String, int[]> EXPECTED_DIMS = Map.of(
            "sunken_coral_atlantis_arch", new int[]{25, 23, 21},
            "abyssal_trench_listening_post", new int[]{21, 27, 21},
            "cave_glowing_mushroom_grotto", new int[]{25, 15, 23},
            "cave_subterranean_obsidian_palace", new int[]{27, 15, 25}
    );

    private static final Map<String, Pos> ENTRY_POSITIONS = Map.of(
            "sunken_coral_atlantis_arch", new Pos(12, 5, 0),
            "abyssal_trench_listening_post", new Pos(10, 5, 0),
            "cave_glowing_mushroom_grotto", new Pos(12, 3, 0),
            "cave_subterranean_obsidian_palace", new Pos(13, 3, 0)
    );

    private static final Set<String> UNDERGROUND_IDS = Set.of(
            "cave_glowing_mushroom_grotto",
            "cave_subterranean_obsidian_palace"
    );

    private static final Set<String> ALL_TEN_BIOMES = Set.of(
            "latexcraft:amethyst_crystal_savanna",
            "latexcraft:bioluminescent_abyss_canyon",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:crimson_resin_grottos",
            "latexcraft:latex_basin",
            "latexcraft:metallic_canopy_glades",
            "latexcraft:obsidian_spire_highlands",
            "latexcraft:pearlescent_latex_marsh",
            "latexcraft:rubber_wastes",
            "latexcraft:velvet_rubber_forest",
            "latexcraft:bioluminescent_geode_caverns",
            "latexcraft:obsidian_magma_abyss"
    );

    private static final Map<String, Set<String>> EXPECTED_BIOMES = Map.of(
            "sunken_coral_atlantis_arch", Set.of("latexcraft:latex_basin", "latexcraft:pearlescent_latex_marsh"),
            "abyssal_trench_listening_post", Set.of("latexcraft:bioluminescent_abyss_canyon", "latexcraft:latex_basin"),
            "cave_glowing_mushroom_grotto", ALL_TEN_BIOMES,
            "cave_subterranean_obsidian_palace", ALL_TEN_BIOMES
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
            "latexcraft:latex_prison_bars",
            "latexcraft:rubber_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_latex_glass_pane"
    );

    private static final Set<String> LIQUIDS = Set.of(
            "minecraft:water",
            "latexcraft:liquid_goo_block",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block"
    );

    private static final Set<String> FLOATING_PLANTS = Set.of(
            "latexcraft:resin_lotus",
            "latexcraft:rubber_lily_cluster",
            "latexcraft:floating_lotus_lantern"
    );

    private static final Set<String> AQUATIC_FLOOR_FLORA = Set.of(
            "latexcraft:glowing_latex_coral_fan",
            "latexcraft:bioluminescent_sea_anemone",
            "latexcraft:abyssal_kelp_frond",
            "latexcraft:pearlescent_shell_cluster"
    );

    private static final Set<String> VALID_SOILS = Set.of(
            "latexcraft:dim_rubber_grass",
            "latexcraft:glossy_obsidian_turf",
            "latexcraft:latex_basin_mud",
            "latexcraft:vulcanized_cobble",
            "latexcraft:rubber_waste_rock",
            "latexcraft:citadel_slate_block",
            "latexcraft:crimson_resin_stone",
            "latexcraft:vulcanized_basalt",
            "latexcraft:metallic_rubber_shale",
            "latexcraft:striated_rubber_strata",
            "latexcraft:mossy_vulcanized_cobble",
            "latexcraft:resin_veined_slate",
            "latexcraft:pearlescent_latex_shale"
    );

    private static final Set<String> SOIL_FLORA = Set.of(
            "latexcraft:luminous_goo_bell",
            "latexcraft:chrome_orchid",
            "latexcraft:velvet_rubber_blossom",
            "latexcraft:latex_bulb_plant",
            "latexcraft:latex_pitcher_plant",
            "latexcraft:glowing_resin_bush",
            "latexcraft:metallic_fern",
            "latexcraft:glossy_tall_grass",
            "latexcraft:black_latex_mushroom",
            "latexcraft:crimson_spore_cap",
            "latexcraft:rubber_bush",
            "latexcraft:rubber_fern"
    );

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "minecraft:chest",
            "minecraft:water",
            "latexcraft:cell_light_strip",
            "latexcraft:bioluminescent_shelf_fungus",
            "latexcraft:dripping_latex_stalactite",
            "latexcraft:hanging_goo_tendril",
            "latexcraft:weeping_crystal_curtain",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:rubber_steel_grate",
            "latexcraft:steel_prison_bars",
            "latexcraft:latex_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_prison_door",
            "latexcraft:latex_tank_small",
            "latexcraft:liquid_goo_block",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block"
    );

    private static final Map<String, int[]> OPPOSITE_DELTA = Map.of(
            "north", new int[]{0, 0, 1},
            "south", new int[]{0, 0, -1},
            "east", new int[]{-1, 0, 0},
            "west", new int[]{1, 0, 0},
            "up", new int[]{0, -1, 0},
            "down", new int[]{0, 1, 0}
    );

    private static final Set<String> PASSABLE_WALK = new HashSet<>();

    static {
        PASSABLE_WALK.add("minecraft:air");
        PASSABLE_WALK.add("latexcraft:cell_light_strip");
        PASSABLE_WALK.add("latexcraft:reinforced_prison_door");
        PASSABLE_WALK.add("latexcraft:bioluminescent_shelf_fungus");
        PASSABLE_WALK.add("latexcraft:weeping_crystal_curtain");
        PASSABLE_WALK.add("latexcraft:neon_containment_sign");
        PASSABLE_WALK.addAll(SOIL_FLORA);
    }

    private static Path assetsRoot;
    private static Path dataRoot;
    private static Set<String> registeredBlocks;
    private static Set<String> registeredItems;
    private static Set<String> registeredEntities;
    private static Map<String, ParsedWonder> wonders;

    private record Pos(int x, int y, int z) {}

    private record PaletteEntry(String id, Map<String, String> props) {}

    private record BlockCell(PaletteEntry state, CompoundTag beNbt) {}

    private record ParsedWonder(
            String name,
            int dataVersion,
            int sx,
            int sy,
            int sz,
            List<PaletteEntry> palette,
            Map<Pos, BlockCell> grid,
            CompoundTag rawRoot
    ) {
        String blockId(int x, int y, int z) {
            BlockCell c = grid.get(new Pos(x, y, z));
            return c == null ? "minecraft:air" : c.state.id;
        }
    }

    @BeforeAll
    static void loadAll() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");

        registeredBlocks = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("blockstates"))) {
            walk.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                registeredBlocks.add("latexcraft:" + fn.substring(0, fn.length() - 5));
            });
        }
        for (String id : ModIdsV2.BLOCK_IDS) {
            registeredBlocks.add("latexcraft:" + id);
        }

        registeredItems = new HashSet<>();
        registeredEntities = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            walk.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                String stem = fn.substring(0, fn.length() - 5);
                registeredItems.add("latexcraft:" + stem);
                if (stem.endsWith("_spawn_egg")) {
                    registeredEntities.add("latexcraft:" + stem.substring(0, stem.length() - "_spawn_egg".length()));
                }
            });
        }
        for (String id : ModIdsV2.ENTITY_IDS) {
            registeredEntities.add("latexcraft:" + id);
        }

        wonders = new LinkedHashMap<>();
        for (String id : STRUCTURE_IDS) {
            Path p = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(p), "Missing v62 wonder NBT: " + p);
            wonders.put(id, parseNativeMc264(id, p));
        }
    }

    @Test
    void allFourWondersUseNativeMc264OptionAAndValidBlockstates() {
        assertEquals(4, wonders.size());
        for (ParsedWonder w : wonders.values()) {
            assertEquals(MC_26_4_DATA_VERSION, w.dataVersion, w.name + ": expected DataVersion 5136");
            int[] exp = EXPECTED_DIMS.get(w.name);
            assertEquals(exp[0], w.sx);
            assertEquals(exp[1], w.sy);
            assertEquals(exp[2], w.sz);
            assertTrue(w.sx <= 32 && w.sy <= 32 && w.sz <= 32, w.name + ": exceeds 32^3");

            ListTag rawPal = w.rawRoot.getListOrEmpty("palette");
            assertEquals(w.palette.size(), rawPal.size());
            for (int i = 0; i < rawPal.size(); i++) {
                CompoundTag entry = rawPal.getCompoundOrEmpty(i);
                assertTrue(entry.contains("id"), w.name + ": palette[" + i + "] missing lowercase 'id'");
                assertFalse(entry.contains("Name"), w.name + ": legacy 'Name' forbidden");
                assertFalse(entry.contains("Properties"), w.name + ": legacy 'Properties' forbidden");
            }

            for (PaletteEntry pe : w.palette) {
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.id), w.name + ": forbidden block " + pe.id);
                assertFalse("latexcraft:vulcanized_basalt".equals(pe.id) && pe.props.containsKey("axis"),
                        w.name + ": plain vulcanized_basalt must never carry 'axis'");
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredBlocks.contains(pe.id), w.name + ": unregistered block " + pe.id);
                } else {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.id).matches(), w.name + ": invalid vanilla block " + pe.id);
                }
            }
        }
    }

    @Test
    void allFourWondersPass3DTopologyDecorFloraTanksSpawnersAndPlayerWalkability() {
        int totalChests = 0;
        int totalSpawners = 0;
        int totalTanks = 0;
        Set<String> showcasedV61Blocks = new HashSet<>();

        for (ParsedWonder w : wonders.values()) {
            // 1. 6-neighbor BFS from y=0 foundation: ZERO floating blocks
            Set<Pos> nonAir = new HashSet<>();
            ArrayDeque<Pos> q = new ArrayDeque<>();
            Set<Pos> visited = new HashSet<>();
            for (Map.Entry<Pos, BlockCell> e : w.grid.entrySet()) {
                String id = e.getValue().state.id;
                if (!"minecraft:air".equals(id) && !"minecraft:structure_void".equals(id)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        visited.add(e.getKey());
                        q.add(e.getKey());
                    }
                }
            }
            assertFalse(visited.isEmpty(), w.name + ": missing y=0 foundation");
            while (!q.isEmpty()) {
                Pos c = q.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    Pos nb = new Pos(c.x + d[0], c.y + d[1], c.z + d[2]);
                    if (nonAir.contains(nb) && visited.add(nb)) {
                        q.add(nb);
                    }
                }
            }
            Set<Pos> floating = new HashSet<>(nonAir);
            floating.removeAll(visited);
            assertTrue(floating.isEmpty(), w.name + ": floating blocks: " + floating.stream().limit(5).toList());

            int lights = 0;
            int chests = 0;
            List<Pos> chestPositions = new ArrayList<>();
            for (Map.Entry<Pos, BlockCell> e : w.grid.entrySet()) {
                Pos p = e.getKey();
                PaletteEntry st = e.getValue().state;
                CompoundTag be = e.getValue().beNbt;
                showcasedV61Blocks.add(st.id);

                if ("latexcraft:cell_light_strip".equals(st.id)) {
                    lights++;
                    int[] d = OPPOSITE_DELTA.get(st.props.get("facing"));
                    assertNotNull(d);
                    String sup = w.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            w.name + ": unsupported light at " + p + " sup=" + sup);
                } else if ("latexcraft:bioluminescent_shelf_fungus".equals(st.id)) {
                    int[] d = OPPOSITE_DELTA.get(st.props.get("facing"));
                    assertNotNull(d);
                    String sup = w.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs"));
                } else if ("latexcraft:dripping_latex_stalactite".equals(st.id)) {
                    if ("true".equals(st.props.get("hanging"))) {
                        assertFalse("minecraft:air".equals(w.blockId(p.x, p.y + 1, p.z)));
                    } else {
                        assertFalse("minecraft:air".equals(w.blockId(p.x, p.y - 1, p.z)));
                    }
                } else if ("latexcraft:hanging_goo_tendril".equals(st.id)) {
                    assertFalse("minecraft:air".equals(w.blockId(p.x, p.y + 1, p.z)));
                    String expTip = "latexcraft:hanging_goo_tendril".equals(w.blockId(p.x, p.y - 1, p.z)) ? "false" : "true";
                    assertEquals(expTip, st.props.get("tip"));
                } else if ("latexcraft:weeping_crystal_curtain".equals(st.id) || "latexcraft:latex_crystal_chandelier".equals(st.id)) {
                    assertFalse("minecraft:air".equals(w.blockId(p.x, p.y + 1, p.z)), w.name + ": floating hanging decor " + p);
                } else if (FLOATING_PLANTS.contains(st.id)) {
                    assertTrue(LIQUIDS.contains(w.blockId(p.x, p.y - 1, p.z)), w.name + ": floating plant not over liquid at " + p);
                } else if (AQUATIC_FLOOR_FLORA.contains(st.id)) {
                    String below = w.blockId(p.x, p.y - 1, p.z);
                    assertTrue(VALID_SOILS.contains(below) || st.id.equals(below),
                            w.name + ": aquatic flora " + st.id + " on " + below);
                } else if (SOIL_FLORA.contains(st.id)) {
                    assertTrue(VALID_SOILS.contains(w.blockId(p.x, p.y - 1, p.z)));
                } else if (BAR_BLOCKS.contains(st.id)) {
                    boolean conn = "true".equals(st.props.get("north")) || "true".equals(st.props.get("south"))
                            || "true".equals(st.props.get("east")) || "true".equals(st.props.get("west"));
                    assertTrue(conn, w.name + ": isolated bar/railing at " + p);
                } else if (st.id.endsWith("_stairs") && "bottom".equals(st.props.getOrDefault("half", "bottom"))) {
                    for (int dy = 1; dy <= 2; dy++) {
                        String ab = w.blockId(p.x, p.y + dy, p.z);
                        assertTrue("minecraft:air".equals(ab) || "latexcraft:cell_light_strip".equals(ab),
                                w.name + ": stair headroom blocked at " + p + " y+" + dy + "=" + ab);
                    }
                } else if ("latexcraft:reinforced_prison_door".equals(st.id) && "lower".equals(st.props.get("half"))) {
                    assertEquals("latexcraft:reinforced_prison_door", w.blockId(p.x, p.y + 1, p.z));
                } else if ("latexcraft:latex_tank_small".equals(st.id)) {
                    assertNotNull(be);
                    assertEquals("latexcraft:latex_tank_be", be.getStringOr("id", ""));
                    assertEquals((byte) 1, be.getByteOr("Assembled", (byte) 0));
                    assertEquals(0, be.getIntOr("MasterOffsetX", -99));
                    assertEquals(0, be.getIntOr("MasterOffsetZ", -99));
                    String liq = st.props.get("liquid");
                    assertTrue("black_latex".equals(liq) || "white_latex".equals(liq) || "goo".equals(liq));
                    if ("bottom".equals(st.props.get("part"))) {
                        totalTanks++;
                        assertEquals("true", st.props.get("controller"));
                        assertEquals(0, be.getIntOr("MasterOffsetY", -99));
                        assertEquals(0, be.getIntOr("LocalY", -99));
                        assertEquals("latexcraft:latex_tank_small", w.blockId(p.x, p.y + 1, p.z));
                    } else {
                        assertEquals("top", st.props.get("part"));
                        assertEquals("false", st.props.get("controller"));
                        assertEquals(-1, be.getIntOr("MasterOffsetY", -99));
                        assertEquals(1, be.getIntOr("LocalY", -99));
                    }
                } else if ("minecraft:chest".equals(st.id)) {
                    chests++;
                    totalChests++;
                    chestPositions.add(p);
                    assertEquals("minecraft:air", w.blockId(p.x, p.y + 1, p.z));
                    assertNotNull(be);
                    assertEquals("minecraft:chest", be.getStringOr("id", ""));
                    assertEquals("latexcraft:chests/v62/" + w.name, be.getStringOr("LootTable", ""));
                } else if ("minecraft:spawner".equals(st.id)) {
                    totalSpawners++;
                    assertNotNull(be);
                    assertEquals("minecraft:mob_spawner", be.getStringOr("id", ""));
                    assertTrue(be.getShortOr("SpawnCount", (short) 99) <= 2);
                    assertTrue(be.getShortOr("MaxNearbyEntities", (short) 99) <= 4);
                    int req = be.getShortOr("RequiredPlayerRange", (short) 0);
                    assertTrue(req >= 16 && req <= 24);
                    int minD = be.getShortOr("MinSpawnDelay", (short) 0);
                    int maxD = be.getShortOr("MaxSpawnDelay", (short) 9999);
                    assertTrue(minD >= 200 && maxD <= 600 && maxD >= minD);
                    String entId = be.getCompoundOrEmpty("SpawnData").getCompoundOrEmpty("entity").getStringOr("id", "");
                    assertTrue(registeredEntities.contains(entId), w.name + ": unregistered mob " + entId);
                }
            }
            assertTrue(lights >= 8, w.name + ": expected >=8 lights, got " + lights);
            assertEquals(3, chests, w.name + ": expected 3 loot chests");

            // 2. 3D Player Walkability from entry reaching ALL 3/3 chests!
            Pos entry = ENTRY_POSITIONS.get(w.name);
            assertTrue(isStandable(w, entry), w.name + ": entry not standable: " + entry);
            Set<Pos> walkable = new HashSet<>();
            ArrayDeque<Pos> wq = new ArrayDeque<>();
            walkable.add(entry);
            wq.add(entry);
            while (!wq.isEmpty()) {
                Pos c = wq.poll();
                for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                    for (int dy : new int[]{0, 1, -1}) {
                        Pos nb = new Pos(c.x + d[0], c.y + dy, c.z + d[1]);
                        if (walkable.contains(nb) || !isStandable(w, nb)) {
                            continue;
                        }
                        if (dy == 1 && !PASSABLE_WALK.contains(w.blockId(c.x, c.y + 2, c.z))) {
                            continue;
                        }
                        walkable.add(nb);
                        wq.add(nb);
                    }
                }
            }
            assertTrue(walkable.size() >= 100, w.name + ": low walkable tiles " + walkable.size());
            for (Pos ch : chestPositions) {
                boolean reached = false;
                for (int dx = -2; dx <= 2 && !reached; dx++) {
                    for (int dy = -2; dy <= 1 && !reached; dy++) {
                        for (int dz = -2; dz <= 2 && !reached; dz++) {
                            if (walkable.contains(new Pos(ch.x + dx, ch.y + dy, ch.z + dz))) {
                                reached = true;
                            }
                        }
                    }
                }
                assertTrue(reached, w.name + ": chest at " + ch + " unreachable!");
            }
        }

        assertEquals(12, totalChests);
        assertEquals(8, totalSpawners);
        assertEquals(4, totalTanks);
        // Verify rich showcase of v1.0.61 aquatic flora + gothic & lab 3D decor across the 4 wonders!
        for (String expected : List.of(
                "latexcraft:glowing_latex_coral_fan",
                "latexcraft:abyssal_kelp_frond",
                "latexcraft:bioluminescent_sea_anemone",
                "latexcraft:floating_lotus_lantern",
                "latexcraft:weeping_crystal_curtain",
                "latexcraft:latex_crystal_chandelier",
                "latexcraft:obsidian_sovereign_throne",
                "latexcraft:latex_holo_projector",
                "latexcraft:obsidian_relic_pedestal"
        )) {
            assertTrue(showcasedV61Blocks.contains(expected), "Expected v1.0.61 signature block showcased: " + expected);
        }
    }

    @Test
    void worldgenPlacementReplaceFalseBiomeTagsPoolsAndV62LootTablesAreValidMc264NoBom() throws IOException {
        for (String id : STRUCTURE_IDS) {
            ParsedWonder w = wonders.get(id);
            boolean ug = UNDERGROUND_IDS.contains(id);

            // 1. Structure JSON
            JsonObject st = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            assertEquals("minecraft:jigsaw", st.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, st.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, st.get("start_pool").getAsString());
            assertEquals("ignore_waterlogging", st.get("liquid_settings").getAsString());
            if (ug) {
                assertEquals("underground_structures", st.get("step").getAsString());
                assertEquals("encapsulate", st.get("terrain_adaptation").getAsString());
                assertFalse(st.has("project_start_to_heightmap"));
                JsonObject sh = st.getAsJsonObject("start_height");
                assertEquals("minecraft:uniform", sh.get("type").getAsString());
                int minY = sh.getAsJsonObject("min_inclusive").get("absolute").getAsInt();
                int maxY = sh.getAsJsonObject("max_inclusive").get("absolute").getAsInt();
                assertTrue(minY >= 14 && maxY + w.sy <= 46, id + ": underground Y out of 14..46");
            } else {
                assertEquals("surface_structures", st.get("step").getAsString());
                assertEquals("WORLD_SURFACE_WG", st.get("project_start_to_heightmap").getAsString());
                assertTrue(st.getAsJsonObject("start_height").get("absolute").getAsInt() <= -4);
            }

            JsonObject spawnOverrides = st.getAsJsonObject("spawn_overrides");
            int totalOverrideSpawns = 0;
            for (String cat : spawnOverrides.keySet()) {
                JsonArray spawns = spawnOverrides.getAsJsonObject(cat).getAsJsonArray("spawns");
                totalOverrideSpawns += spawns.size();
                for (JsonElement el : spawns) {
                    JsonObject sp = el.getAsJsonObject();
                    assertTrue(registeredEntities.contains(sp.get("type").getAsString()));
                    assertTrue(sp.has("count"));
                    assertFalse(sp.has("minCount") || sp.has("maxCount"));
                }
            }
            assertTrue(totalOverrideSpawns >= 3, id + ": expected >= 3 total spawn_overrides across categories");

            // 2. Template Pool JSON
            JsonObject pool = parseJsonNoBom(dataRoot.resolve("worldgen/template_pool/" + id + ".json"));
            assertEquals("minecraft:empty", pool.get("fallback").getAsString());
            JsonObject elem = pool.getAsJsonArray("elements").get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("minecraft:single_pool_element", elem.get("element_type").getAsString());
            assertEquals("latexcraft:" + id, elem.get("location").getAsString());
            assertEquals("rigid", elem.get("projection").getAsString());

            // 3. Biome Tag JSON (MUST have explicit `"replace": false`!)
            JsonObject tag = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/has_structure/" + id + ".json"));
            assertTrue(tag.has("replace") && !tag.get("replace").getAsBoolean(),
                    id + ": has_structure biome tag must set \"replace\": false");
            Set<String> biomes = new HashSet<>();
            for (JsonElement el : tag.getAsJsonArray("values")) {
                biomes.add(el.getAsString());
            }
            com.latexcraft.v3.V3TestRegistrySupport.assertValidExpandedBiomeTag(
                    EXPECTED_BIOMES.get(id), biomes, dataRoot, id);

            // 4. V62 Chest Loot Table JSON
            Path ltPath = dataRoot.resolve("loot_table/chests/v62/" + id + ".json");
            String ltRaw = readUtf8NoBom(ltPath);
            assertFalse(ltRaw.contains("latex_tree_seeds"));
            assertFalse(ltRaw.contains("latex_tree_sapling"));
            assertFalse(ltRaw.contains("latex_tree_fruit_block"));
            assertFalse(ltRaw.contains("\"functions\"") || ltRaw.contains("\"function\""));
            JsonObject lt = JsonParser.parseString(ltRaw).getAsJsonObject();
            assertEquals("minecraft:chest", lt.get("type").getAsString());
            assertEquals("latexcraft:chests/v62/" + id, lt.get("random_sequence").getAsString());
            JsonArray pools = lt.getAsJsonArray("pools");
            assertTrue(pools.size() >= 2);
            for (JsonElement pe : pools) {
                Set<String> seen = new HashSet<>();
                for (JsonElement ee : pe.getAsJsonObject().getAsJsonArray("entries")) {
                    String iid = ee.getAsJsonObject().get("name").getAsString();
                    assertTrue(seen.add(iid), id + ": duplicate loot entry " + iid);
                    if (iid.startsWith("latexcraft:")) {
                        assertTrue(registeredItems.contains(iid), id + ": unknown item " + iid);
                    } else {
                        assertTrue(VALID_MINECRAFT_ID.matcher(iid).matches());
                    }
                }
            }
        }
    }

    private static boolean isStandable(ParsedWonder w, Pos p) {
        if (p.x < 0 || p.x >= w.sx || p.y < 1 || p.y + 1 >= w.sy || p.z < 0 || p.z >= w.sz) {
            return false;
        }
        String feet = w.blockId(p.x, p.y, p.z);
        String head = w.blockId(p.x, p.y + 1, p.z);
        String below = w.blockId(p.x, p.y - 1, p.z);
        boolean feetOk = PASSABLE_WALK.contains(feet) || feet.endsWith("_stairs") || feet.endsWith("_slab");
        boolean headOk = PASSABLE_WALK.contains(head);
        boolean supportOk = !PASSABLE_WALK.contains(below)
                && !LIQUIDS.contains(below)
                && !BAR_BLOCKS.contains(below)
                && !AQUATIC_FLOOR_FLORA.contains(below);
        return feetOk && headOk && supportOk;
    }

    private static ParsedWonder parseNativeMc264(String name, Path path) throws IOException {
        byte[] gz = Files.readAllBytes(path);
        assertTrue(gz.length > 18 && gz[0] == 0x1F && gz[1] == (byte) 0x8B, name + ": invalid GZIP header");
        CompoundTag root = NbtIo.readCompressed(new ByteArrayInputStream(gz), NbtAccounter.unlimitedHeap());
        int dv = root.getIntOr("DataVersion", -1);
        ListTag sz = root.getListOrEmpty("size");
        int sx = sz.getIntOr(0, 0);
        int sy = sz.getIntOr(1, 0);
        int szVal = sz.getIntOr(2, 0);

        ListTag palTag = root.getListOrEmpty("palette");
        List<PaletteEntry> palette = new ArrayList<>(palTag.size());
        for (int i = 0; i < palTag.size(); i++) {
            CompoundTag pe = palTag.getCompoundOrEmpty(i);
            String id = pe.getStringOr("id", "");
            Map<String, String> props = new HashMap<>();
            CompoundTag pt = pe.getCompoundOrEmpty("properties");
            for (String k : pt.keySet()) {
                props.put(k, pt.getStringOr(k, ""));
            }
            palette.add(new PaletteEntry(id, Map.copyOf(props)));
        }

        ListTag blocksTag = root.getListOrEmpty("blocks");
        Map<Pos, BlockCell> grid = new HashMap<>(blocksTag.size() * 2);
        for (int i = 0; i < blocksTag.size(); i++) {
            CompoundTag blk = blocksTag.getCompoundOrEmpty(i);
            ListTag pt = blk.getListOrEmpty("pos");
            int x = pt.getIntOr(0, -1);
            int y = pt.getIntOr(1, -1);
            int z = pt.getIntOr(2, -1);
            assertTrue(x >= 0 && x < sx && y >= 0 && y < sy && z >= 0 && z < szVal);
            int idx = blk.getIntOr("state", -1);
            assertTrue(idx >= 0 && idx < palette.size());
            CompoundTag be = blk.contains("nbt") ? blk.getCompoundOrEmpty("nbt") : null;
            grid.put(new Pos(x, y, z), new BlockCell(palette.get(idx), be));
        }

        return new ParsedWonder(name, dv, sx, sy, szVal, palette, grid, root);
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3 && bytes[0] == (byte) 0xEF && bytes[1] == (byte) 0xBB && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }
}
