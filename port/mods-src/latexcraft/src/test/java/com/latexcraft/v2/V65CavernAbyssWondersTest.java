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
 * `id`/`properties`), 3D structural topology, player walkability, ModInteractiveDecorV6 (8/8) &
 * ModNatureV6 (12/12) support, underground `Y=12..30` height safety, `"replace": false` biome
 * tags, and Age 9+ `loot_table/chests/v65/` schema verification for Wave v1.0.65 Deep-Cavern &
 * Aquatic Wonders #107-#112.
 */
class V65CavernAbyssWondersTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> WONDER_IDS = List.of(
            "cave_subterranean_crystal_harbor",
            "cave_molten_vulcan_smithy",
            "cave_bioluminescent_library",
            "abyssal_sunken_aquarium_dome",
            "abyssal_leviathan_ribcage_shrine",
            "marsh_weeping_willow_pagoda"
    );

    private static final Set<String> UNDERGROUND_IDS = Set.of(
            "cave_subterranean_crystal_harbor",
            "cave_molten_vulcan_smithy",
            "cave_bioluminescent_library"
    );

    private static final Map<String, int[]> EXPECTED_DIMS = Map.of(
            "cave_subterranean_crystal_harbor", new int[]{27, 15, 23},
            "cave_molten_vulcan_smithy", new int[]{25, 15, 23},
            "cave_bioluminescent_library", new int[]{25, 15, 23},
            "abyssal_sunken_aquarium_dome", new int[]{25, 23, 25},
            "abyssal_leviathan_ribcage_shrine", new int[]{27, 23, 21},
            "marsh_weeping_willow_pagoda", new int[]{23, 27, 23}
    );

    private static final Map<String, Integer> EXPECTED_CHESTS = Map.of(
            "cave_subterranean_crystal_harbor", 3,
            "cave_molten_vulcan_smithy", 3,
            "cave_bioluminescent_library", 3,
            "abyssal_sunken_aquarium_dome", 2,
            "abyssal_leviathan_ribcage_shrine", 2,
            "marsh_weeping_willow_pagoda", 2
    );

    private static final Map<String, Pos> ENTRY_POSITIONS = Map.of(
            "cave_subterranean_crystal_harbor", new Pos(13, 4, 0),
            "cave_molten_vulcan_smithy", new Pos(12, 4, 0),
            "cave_bioluminescent_library", new Pos(12, 4, 0),
            "abyssal_sunken_aquarium_dome", new Pos(12, 5, 0),
            "abyssal_leviathan_ribcage_shrine", new Pos(13, 5, 0),
            "marsh_weeping_willow_pagoda", new Pos(11, 5, 0)
    );

    private static final Set<String> ALL_10_BIOMES = Set.of(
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
            "cave_subterranean_crystal_harbor", ALL_10_BIOMES,
            "cave_molten_vulcan_smithy", ALL_10_BIOMES,
            "cave_bioluminescent_library", ALL_10_BIOMES,
            "abyssal_sunken_aquarium_dome", Set.of("latexcraft:latex_basin", "latexcraft:bioluminescent_abyss_canyon"),
            "abyssal_leviathan_ribcage_shrine", Set.of("latexcraft:bioluminescent_abyss_canyon", "latexcraft:latex_basin"),
            "marsh_weeping_willow_pagoda", Set.of("latexcraft:pearlescent_latex_marsh", "latexcraft:velvet_rubber_forest")
    );

    private static final List<String> REQUIRED_V6_INTERACTIVE_DECOR = List.of(
            "latexcraft:velvet_canopy_bed",
            "latexcraft:chrome_jukebox_console",
            "latexcraft:obsidian_fireplace_hearth",
            "latexcraft:crystal_prism_lamp",
            "latexcraft:latex_fountain_basin",
            "latexcraft:chrome_observation_monitor",
            "latexcraft:gilded_bookshelf_archive",
            "latexcraft:hanging_velvet_drape_arch"
    );

    private static final List<String> REQUIRED_V6_NATURE = List.of(
            "latexcraft:iridescent_obsidian_pillar_rock",
            "latexcraft:cracked_amethyst_basalt",
            "latexcraft:mossy_rubber_slate",
            "latexcraft:glowing_mycelium_turf",
            "latexcraft:pearlescent_river_pebbles",
            "latexcraft:giant_crystal_anemone",
            "latexcraft:abyssal_tube_worm_colony",
            "latexcraft:weeping_rose_willow_vines",
            "latexcraft:velvet_orchid_cluster",
            "latexcraft:bioluminescent_tall_fern",
            "latexcraft:crimson_resin_sapling_cluster",
            "latexcraft:luminous_jelly_cap_mushroom"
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

    private static final Set<String> WALL_BLOCKS = Set.of("latexcraft:vulcanized_basalt_wall");

    private static final Set<String> LIQUIDS = Set.of(
            "minecraft:water",
            "latexcraft:liquid_goo_block",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block"
    );

    private static final Set<String> FLOATING_PLANTS = Set.of(
            "latexcraft:resin_lotus",
            "latexcraft:rubber_lily_cluster",
            "latexcraft:floating_lotus_lantern",
            "latexcraft:bioluminescent_lily_pad"
    );

    private static final Set<String> AQUATIC_FLOOR_FLORA = Set.of(
            "latexcraft:glowing_latex_coral_fan",
            "latexcraft:bioluminescent_sea_anemone",
            "latexcraft:abyssal_kelp_frond",
            "latexcraft:pearlescent_shell_cluster",
            "latexcraft:pearlescent_river_pebbles",
            "latexcraft:giant_crystal_anemone",
            "latexcraft:abyssal_tube_worm_colony"
    );

    private static final Set<String> V6_GROUND_FLORA = Set.of(
            "latexcraft:velvet_orchid_cluster",
            "latexcraft:bioluminescent_tall_fern",
            "latexcraft:crimson_resin_sapling_cluster",
            "latexcraft:luminous_jelly_cap_mushroom"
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
            "latexcraft:pearlescent_latex_shale",
            "latexcraft:glowing_mycelium_turf",
            "latexcraft:mossy_rubber_slate",
            "latexcraft:cracked_amethyst_basalt",
            "latexcraft:iridescent_obsidian_pillar_rock"
    );

    private static final Set<String> SOIL_FLORA = Set.of(
            "latexcraft:luminous_goo_bell",
            "latexcraft:chrome_orchid",
            "latexcraft:velvet_rubber_blossom",
            "latexcraft:latex_bulb_plant",
            "latexcraft:glowing_resin_bush",
            "latexcraft:metallic_fern",
            "latexcraft:glossy_tall_grass",
            "latexcraft:black_latex_mushroom",
            "latexcraft:crimson_spore_cap"
    );

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "minecraft:chest",
            "minecraft:water",
            "latexcraft:cell_light_strip",
            "latexcraft:weeping_crystal_curtain",
            "latexcraft:weeping_rose_willow_vines",
            "latexcraft:crimson_hanging_lantern_vine",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:rubber_steel_grate",
            "latexcraft:steel_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:latex_tank_small",
            "latexcraft:chrome_latex_leaves",
            "latexcraft:crimson_resin_leaves",
            "latexcraft:containment_glass",
            "latexcraft:tinted_containment_glass",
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
        PASSABLE_WALK.add("latexcraft:weeping_crystal_curtain");
        PASSABLE_WALK.add("latexcraft:weeping_rose_willow_vines");
        PASSABLE_WALK.add("latexcraft:crimson_hanging_lantern_vine");
        PASSABLE_WALK.add("latexcraft:velvet_moss_carpet");
        PASSABLE_WALK.add("latexcraft:obsidian_crystal_step_stone");
        PASSABLE_WALK.add("latexcraft:neon_containment_sign");
        PASSABLE_WALK.add("latexcraft:pearlescent_river_pebbles");
        PASSABLE_WALK.addAll(SOIL_FLORA);
        PASSABLE_WALK.addAll(V6_GROUND_FLORA);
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

        Map<String, String> blockProps(int x, int y, int z) {
            BlockCell c = grid.get(new Pos(x, y, z));
            return c == null ? Map.of() : c.state.props;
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
        for (String id : WONDER_IDS) {
            Path p = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(p), "Missing v65 wonder NBT: " + p);
            wonders.put(id, parseNativeMc264(id, p));
        }
    }

    @Test
    void allSixCavernAbyssWondersUseNativeMc264OptionAAndValidBlockstates() {
        assertEquals(6, wonders.size());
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
    void allSixWondersPass3DTopologyV6ShowcaseDecorNatureTanksSpawnersAndWalkability() {
        int totalChests = 0;
        int totalSpawners = 0;
        int totalTanks = 0;
        Set<String> showcased = new HashSet<>();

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
                showcased.add(st.id);

                if ("latexcraft:cell_light_strip".equals(st.id)) {
                    lights++;
                    int[] d = OPPOSITE_DELTA.get(st.props.get("facing"));
                    assertNotNull(d);
                    String sup = w.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs") || sup.endsWith("_slab"),
                            w.name + ": unsupported light at " + p + " sup=" + sup);
                } else if ("latexcraft:weeping_crystal_curtain".equals(st.id)
                        || "latexcraft:weeping_rose_willow_vines".equals(st.id)) {
                    String above = w.blockId(p.x, p.y + 1, p.z);
                    assertTrue(st.id.equals(above) || (!NON_SOLID_LIGHT_SUPPORTS.contains(above)
                                    && !above.endsWith("_stairs") && !above.endsWith("_slab")),
                            w.name + ": unsupported hanging vine " + st.id + " at " + p + " above=" + above);
                } else if ("latexcraft:crimson_hanging_lantern_vine".equals(st.id)
                        || "latexcraft:latex_crystal_chandelier".equals(st.id)) {
                    assertFalse("minecraft:air".equals(w.blockId(p.x, p.y + 1, p.z)),
                            w.name + ": floating hanging block " + st.id + " at " + p);
                } else if (FLOATING_PLANTS.contains(st.id)) {
                    assertTrue(LIQUIDS.contains(w.blockId(p.x, p.y - 1, p.z)),
                            w.name + ": floating plant not over liquid at " + p);
                } else if (AQUATIC_FLOOR_FLORA.contains(st.id)) {
                    String below = w.blockId(p.x, p.y - 1, p.z);
                    assertTrue(VALID_SOILS.contains(below) || ("latexcraft:abyssal_kelp_frond".equals(st.id) && st.id.equals(below)),
                            w.name + ": aquatic flora " + st.id + " on " + below + " at " + p);
                } else if (V6_GROUND_FLORA.contains(st.id) || SOIL_FLORA.contains(st.id)) {
                    assertTrue(VALID_SOILS.contains(w.blockId(p.x, p.y - 1, p.z)),
                            w.name + ": ground flora " + st.id + " on non-soil at " + p);
                } else if ("latexcraft:chrome_latex_leaves".equals(st.id) || "latexcraft:crimson_resin_leaves".equals(st.id)) {
                    assertEquals("true", st.props.get("persistent"));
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
                    assertEquals("latexcraft:chests/v65/" + w.name, be.getStringOr("LootTable", ""));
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
            assertTrue(lights >= 10, w.name + ": expected >=10 lights, got " + lights);
            assertEquals(EXPECTED_CHESTS.get(w.name), chests, w.name + ": unexpected chest count");

            // 2. 3D Player walkability reaching ALL chests!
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
                        if (dy == 1 && !isPassableAt(w, c.x, c.y + 2, c.z)) {
                            continue;
                        }
                        walkable.add(nb);
                        wq.add(nb);
                    }
                }
            }
            assertTrue(walkable.size() >= 200, w.name + ": low walkable tiles " + walkable.size());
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

        assertEquals(15, totalChests);
        assertEquals(12, totalSpawners);
        assertEquals(6, totalTanks);
        // Verify ALL 8/8 ModInteractiveDecorV6 and ALL 12/12 ModNatureV6 blocks are showcased!
        for (String expected : REQUIRED_V6_INTERACTIVE_DECOR) {
            assertTrue(showcased.contains(expected), "Expected ModInteractiveDecorV6 block showcased: " + expected);
        }
        for (String expected : REQUIRED_V6_NATURE) {
            assertTrue(showcased.contains(expected), "Expected ModNatureV6 block showcased: " + expected);
        }
    }

    @Test
    void worldgenPlacementUndergroundSafeHeightsReplaceFalseBiomeTagsPoolsAndV65LootTablesAreValidMc264NoBom()
            throws IOException {
        for (String id : WONDER_IDS) {
            JsonObject st = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            assertEquals("minecraft:jigsaw", st.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, st.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, st.get("start_pool").getAsString());
            assertEquals("ignore_waterlogging", st.get("liquid_settings").getAsString());

            if (UNDERGROUND_IDS.contains(id)) {
                assertEquals("underground_structures", st.get("step").getAsString());
                assertEquals("encapsulate", st.get("terrain_adaptation").getAsString());
                assertTrue(st.get("dimension_padding").getAsInt() >= 6);
                JsonObject sh = st.getAsJsonObject("start_height");
                assertEquals("minecraft:uniform", sh.get("type").getAsString());
                int minY = sh.getAsJsonObject("min_inclusive").get("absolute").getAsInt();
                int maxY = sh.getAsJsonObject("max_inclusive").get("absolute").getAsInt();
                assertTrue(minY >= 12, id + ": underground minY must be >= 12 for min_y=0 safety");
                assertTrue(maxY <= 30, id + ": underground maxY must be <= 30");
                int sy = EXPECTED_DIMS.get(id)[1];
                assertTrue(maxY + sy <= 46, id + ": maxY + sy exceeds safe cavern ceiling band");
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

            JsonObject pool = parseJsonNoBom(dataRoot.resolve("worldgen/template_pool/" + id + ".json"));
            assertEquals("minecraft:empty", pool.get("fallback").getAsString());
            JsonObject elem = pool.getAsJsonArray("elements").get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("minecraft:single_pool_element", elem.get("element_type").getAsString());
            assertEquals("latexcraft:" + id, elem.get("location").getAsString());
            assertEquals("rigid", elem.get("projection").getAsString());

            JsonObject tag = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/has_structure/" + id + ".json"));
            assertTrue(tag.has("replace") && !tag.get("replace").getAsBoolean(),
                    id + ": has_structure tag must set \"replace\": false");
            Set<String> biomes = new HashSet<>();
            for (JsonElement el : tag.getAsJsonArray("values")) {
                biomes.add(el.getAsString());
            }
            com.latexcraft.v3.V3TestRegistrySupport.assertValidExpandedBiomeTag(
                    EXPECTED_BIOMES.get(id), biomes, dataRoot, id);

            Path ltPath = dataRoot.resolve("loot_table/chests/v65/" + id + ".json");
            String ltRaw = readUtf8NoBom(ltPath);
            assertFalse(ltRaw.contains("latex_tree_seeds"));
            assertFalse(ltRaw.contains("latex_tree_sapling"));
            assertFalse(ltRaw.contains("latex_tree_fruit_block"));
            assertFalse(ltRaw.contains("\"functions\"") || ltRaw.contains("\"function\"")
                    || ltRaw.contains("\"conditions\""));
            JsonObject lt = JsonParser.parseString(ltRaw).getAsJsonObject();
            assertEquals("minecraft:chest", lt.get("type").getAsString());
            assertEquals("latexcraft:chests/v65/" + id, lt.get("random_sequence").getAsString());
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

    private static boolean isPassableAt(ParsedWonder w, int x, int y, int z) {
        String id = w.blockId(x, y, z);
        if (PASSABLE_WALK.contains(id)) {
            return true;
        }
        if ("latexcraft:hanging_velvet_drape_arch".equals(id)) {
            String mode = w.blockProps(x, y, z).getOrDefault("mode", "0");
            return (Integer.parseInt(mode) & 1) == 0;
        }
        return false;
    }

    private static boolean isStandable(ParsedWonder w, Pos p) {
        if (p.x < 0 || p.x >= w.sx || p.y < 1 || p.y + 1 >= w.sy || p.z < 0 || p.z >= w.sz) {
            return false;
        }
        String feet = w.blockId(p.x, p.y, p.z);
        String below = w.blockId(p.x, p.y - 1, p.z);
        boolean feetOk = isPassableAt(w, p.x, p.y, p.z) || feet.endsWith("_stairs") || feet.endsWith("_slab");
        boolean headOk = isPassableAt(w, p.x, p.y + 1, p.z);
        boolean supportOk = !isPassableAt(w, p.x, p.y - 1, p.z)
                && !LIQUIDS.contains(below)
                && !BAR_BLOCKS.contains(below)
                && !WALL_BLOCKS.contains(below);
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
