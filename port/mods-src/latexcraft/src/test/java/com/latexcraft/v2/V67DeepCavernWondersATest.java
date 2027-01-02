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
 * `id`/`properties`), 3D structural topology, player walkability, ModDecorV8 (10/10) &
 * ModNatureV8 (8/8) showcase, underground `Y=12..30` height safety, 12-biome coverage (incl.
 * `bioluminescent_geode_caverns` & `obsidian_magma_abyss`) with `"replace": false`, and Age 9+
 * `loot_table/chests/v67/` schema verification for Wave v1.0.67 Deep-Cavern Wonders #128-#133.
 */
class V67DeepCavernWondersATest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> WONDER_IDS = List.of(
            "cave_bioluminescent_mushroom_sanctum",
            "cave_magma_abyss_forge_bridge",
            "cave_obsidian_geode_vault",
            "cave_subterranean_waterfall_shrine",
            "cave_crystal_organ_cloister",
            "cave_abyssal_bathhouse_oasis"
    );

    private static final Map<String, int[]> EXPECTED_DIMS = Map.of(
            "cave_bioluminescent_mushroom_sanctum", new int[]{25, 15, 23},
            "cave_magma_abyss_forge_bridge", new int[]{27, 15, 21},
            "cave_obsidian_geode_vault", new int[]{25, 15, 23},
            "cave_subterranean_waterfall_shrine", new int[]{25, 15, 23},
            "cave_crystal_organ_cloister", new int[]{25, 15, 23},
            "cave_abyssal_bathhouse_oasis", new int[]{25, 15, 23}
    );

    private static final Map<String, Pos> ENTRY_POSITIONS = Map.of(
            "cave_bioluminescent_mushroom_sanctum", new Pos(12, 4, 0),
            "cave_magma_abyss_forge_bridge", new Pos(13, 4, 0),
            "cave_obsidian_geode_vault", new Pos(12, 4, 0),
            "cave_subterranean_waterfall_shrine", new Pos(12, 4, 0),
            "cave_crystal_organ_cloister", new Pos(12, 4, 0),
            "cave_abyssal_bathhouse_oasis", new Pos(12, 4, 0)
    );

    private static final Set<String> ALL_12_BIOMES = Set.of(
            "latexcraft:amethyst_crystal_savanna",
            "latexcraft:bioluminescent_abyss_canyon",
            "latexcraft:bioluminescent_geode_caverns",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:crimson_resin_grottos",
            "latexcraft:latex_basin",
            "latexcraft:metallic_canopy_glades",
            "latexcraft:obsidian_magma_abyss",
            "latexcraft:obsidian_spire_highlands",
            "latexcraft:pearlescent_latex_marsh",
            "latexcraft:rubber_wastes",
            "latexcraft:velvet_rubber_forest"
    );

    private static final List<String> REQUIRED_V8_DECOR = List.of(
            "latexcraft:obsidian_pipe_organ",
            "latexcraft:velvet_royal_rug_carpet",
            "latexcraft:amethyst_crystal_globe",
            "latexcraft:chrome_specimen_display_case",
            "latexcraft:gilded_wall_sconce",
            "latexcraft:obsidian_arched_window_frame",
            "latexcraft:bioluminescent_bonsai_pot",
            "latexcraft:velvet_cushion_ottoman",
            "latexcraft:chrome_control_console_desk",
            "latexcraft:rose_quartz_pedestal_table"
    );

    private static final List<String> REQUIRED_V8_NATURE = List.of(
            "latexcraft:velvet_mossy_obsidian",
            "latexcraft:rose_quartz_veined_slate",
            "latexcraft:amethyst_geode_bricks",
            "latexcraft:glowing_spore_blossom_hanging",
            "latexcraft:abyssal_sea_fan_tall",
            "latexcraft:crystal_reed_stalk",
            "latexcraft:obsidian_crystal_cluster_tall",
            "latexcraft:crimson_velvet_cap_fungus"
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

    private static final Set<String> DOOR_BLOCKS = Set.of(
            "latexcraft:gilded_obsidian_door",
            "latexcraft:chrome_airlock_door",
            "latexcraft:reinforced_prison_door"
    );

    private static final Set<String> BAR_BLOCKS = Set.of(
            "latexcraft:steel_prison_bars",
            "latexcraft:latex_prison_bars",
            "latexcraft:rubber_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_latex_glass_pane"
    );

    private static final Set<String> WALL_BLOCKS = Set.of(
            "latexcraft:vulcanized_basalt_wall",
            "latexcraft:gilded_obsidian_wall",
            "latexcraft:amethyst_crystal_wall"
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
            "latexcraft:abyssal_tube_worm_colony",
            "latexcraft:abyssal_sea_fan_tall",
            "latexcraft:crystal_reed_stalk"
    );

    private static final Set<String> STACKABLE_AQUATIC = Set.of(
            "latexcraft:abyssal_kelp_frond",
            "latexcraft:abyssal_sea_fan_tall",
            "latexcraft:crystal_reed_stalk"
    );

    private static final Set<String> GROUND_FLORA = Set.of(
            "latexcraft:velvet_orchid_cluster",
            "latexcraft:bioluminescent_tall_fern",
            "latexcraft:crimson_resin_sapling_cluster",
            "latexcraft:luminous_jelly_cap_mushroom",
            "latexcraft:obsidian_crystal_cluster_tall",
            "latexcraft:crimson_velvet_cap_fungus"
    );

    private static final Set<String> HANGING_CURTAINS = Set.of(
            "latexcraft:weeping_crystal_curtain",
            "latexcraft:weeping_rose_willow_vines",
            "latexcraft:glowing_spore_blossom_hanging"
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
            "latexcraft:iridescent_obsidian_pillar_rock",
            "latexcraft:velvet_mossy_obsidian",
            "latexcraft:rose_quartz_veined_slate",
            "latexcraft:amethyst_geode_bricks"
    );

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "minecraft:chest",
            "minecraft:water",
            "latexcraft:cell_light_strip",
            "latexcraft:weeping_crystal_curtain",
            "latexcraft:weeping_rose_willow_vines",
            "latexcraft:glowing_spore_blossom_hanging",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:rubber_steel_grate",
            "latexcraft:steel_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:latex_tank_small",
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
        PASSABLE_WALK.add("latexcraft:velvet_royal_rug_carpet");
        PASSABLE_WALK.add("latexcraft:velvet_moss_carpet");
        PASSABLE_WALK.add("latexcraft:obsidian_crystal_step_stone");
        PASSABLE_WALK.add("latexcraft:neon_containment_sign");
        PASSABLE_WALK.add("latexcraft:velvet_orchid_cluster");
        PASSABLE_WALK.add("latexcraft:bioluminescent_tall_fern");
        PASSABLE_WALK.add("latexcraft:crimson_resin_sapling_cluster");
        PASSABLE_WALK.add("latexcraft:luminous_jelly_cap_mushroom");
        PASSABLE_WALK.add("latexcraft:crimson_velvet_cap_fungus");
        PASSABLE_WALK.addAll(HANGING_CURTAINS);
        PASSABLE_WALK.addAll(DOOR_BLOCKS);
    }

    private static Path assetsRoot;
    private static Path dataRoot;
    private static Set<String> registeredBlocks;
    private static Set<String> registeredItems;
    private static Set<String> registeredEntities;
    private static Map<String, ParsedCavern> caverns;

    private record Pos(int x, int y, int z) {}

    private record PaletteEntry(String id, Map<String, String> props) {}

    private record BlockCell(PaletteEntry state, CompoundTag beNbt) {}

    private record ParsedCavern(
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

        caverns = new LinkedHashMap<>();
        for (String id : WONDER_IDS) {
            Path p = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(p), "Missing v67 deep-cavern NBT: " + p);
            caverns.put(id, parseNativeMc264(id, p));
        }
    }

    @Test
    void allSixDeepCavernWondersUseNativeMc264OptionAAndValidBlockstates() {
        assertEquals(6, caverns.size());
        for (ParsedCavern c : caverns.values()) {
            assertEquals(MC_26_4_DATA_VERSION, c.dataVersion, c.name + ": expected DataVersion 5136");
            int[] exp = EXPECTED_DIMS.get(c.name);
            assertEquals(exp[0], c.sx);
            assertEquals(exp[1], c.sy);
            assertEquals(exp[2], c.sz);
            assertTrue(c.sx <= 32 && c.sy <= 15 && c.sz <= 32, c.name + ": exceeds underground 32x15x32");

            ListTag rawPal = c.rawRoot.getListOrEmpty("palette");
            assertEquals(c.palette.size(), rawPal.size());
            for (int i = 0; i < rawPal.size(); i++) {
                CompoundTag entry = rawPal.getCompoundOrEmpty(i);
                assertTrue(entry.contains("id"), c.name + ": palette[" + i + "] missing lowercase 'id'");
                assertFalse(entry.contains("Name"), c.name + ": legacy 'Name' forbidden");
                assertFalse(entry.contains("Properties"), c.name + ": legacy 'Properties' forbidden");
            }

            for (PaletteEntry pe : c.palette) {
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.id), c.name + ": forbidden block " + pe.id);
                assertFalse("latexcraft:vulcanized_basalt".equals(pe.id) && pe.props.containsKey("axis"),
                        c.name + ": plain vulcanized_basalt must never carry 'axis'");
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredBlocks.contains(pe.id), c.name + ": unregistered block " + pe.id);
                } else {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.id).matches(), c.name + ": invalid vanilla block " + pe.id);
                }
            }
        }
    }

    @Test
    void allSixWondersPass3DTopologyV8ShowcaseDecorNatureTanksSpawnersAndWalkability() {
        int totalChests = 0;
        int totalSpawners = 0;
        int totalTanks = 0;
        Set<String> showcased = new HashSet<>();

        for (ParsedCavern c : caverns.values()) {
            Set<Pos> nonAir = new HashSet<>();
            ArrayDeque<Pos> q = new ArrayDeque<>();
            Set<Pos> visited = new HashSet<>();
            for (Map.Entry<Pos, BlockCell> e : c.grid.entrySet()) {
                String id = e.getValue().state.id;
                if (!"minecraft:air".equals(id) && !"minecraft:structure_void".equals(id)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        visited.add(e.getKey());
                        q.add(e.getKey());
                    }
                }
            }
            assertFalse(visited.isEmpty(), c.name + ": missing y=0 foundation");
            while (!q.isEmpty()) {
                Pos cur = q.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    Pos nb = new Pos(cur.x + d[0], cur.y + d[1], cur.z + d[2]);
                    if (nonAir.contains(nb) && visited.add(nb)) {
                        q.add(nb);
                    }
                }
            }
            Set<Pos> floating = new HashSet<>(nonAir);
            floating.removeAll(visited);
            assertTrue(floating.isEmpty(), c.name + ": floating blocks: " + floating.stream().limit(5).toList());

            int lights = 0;
            int chests = 0;
            List<Pos> chestPositions = new ArrayList<>();
            for (Map.Entry<Pos, BlockCell> e : c.grid.entrySet()) {
                Pos p = e.getKey();
                PaletteEntry st = e.getValue().state;
                CompoundTag be = e.getValue().beNbt;
                showcased.add(st.id);

                if ("latexcraft:cell_light_strip".equals(st.id)) {
                    lights++;
                    int[] d = OPPOSITE_DELTA.get(st.props.get("facing"));
                    assertNotNull(d);
                    String sup = c.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs") || sup.endsWith("_slab"),
                            c.name + ": unsupported light at " + p + " sup=" + sup);
                } else if ("latexcraft:gilded_wall_sconce".equals(st.id)) {
                    lights++;
                } else if ("latexcraft:bioluminescent_hanging_lantern".equals(st.id)) {
                    lights++;
                    if ("true".equals(st.props.get("hanging"))) {
                        assertFalse("minecraft:air".equals(c.blockId(p.x, p.y + 1, p.z)));
                    } else {
                        assertFalse("minecraft:air".equals(c.blockId(p.x, p.y - 1, p.z)));
                    }
                } else if (HANGING_CURTAINS.contains(st.id)) {
                    String above = c.blockId(p.x, p.y + 1, p.z);
                    assertTrue(st.id.equals(above) || (!NON_SOLID_LIGHT_SUPPORTS.contains(above)
                                    && !above.endsWith("_stairs") && !above.endsWith("_slab")),
                            c.name + ": unsupported hanging " + st.id + " at " + p + " above=" + above);
                } else if (FLOATING_PLANTS.contains(st.id)) {
                    assertTrue(LIQUIDS.contains(c.blockId(p.x, p.y - 1, p.z)));
                } else if (AQUATIC_FLOOR_FLORA.contains(st.id)) {
                    String below = c.blockId(p.x, p.y - 1, p.z);
                    assertTrue(VALID_SOILS.contains(below) || (STACKABLE_AQUATIC.contains(st.id) && st.id.equals(below)),
                            c.name + ": aquatic flora " + st.id + " on " + below + " at " + p);
                } else if (GROUND_FLORA.contains(st.id)) {
                    assertTrue(VALID_SOILS.contains(c.blockId(p.x, p.y - 1, p.z)),
                            c.name + ": ground flora " + st.id + " on non-soil at " + p);
                } else if (DOOR_BLOCKS.contains(st.id)) {
                    if ("lower".equals(st.props.get("half"))) {
                        assertEquals(st.id, c.blockId(p.x, p.y + 1, p.z));
                        assertEquals("upper", c.blockProps(p.x, p.y + 1, p.z).get("half"));
                    } else {
                        assertEquals(st.id, c.blockId(p.x, p.y - 1, p.z));
                        assertEquals("lower", c.blockProps(p.x, p.y - 1, p.z).get("half"));
                    }
                } else if (BAR_BLOCKS.contains(st.id)) {
                    boolean conn = "true".equals(st.props.get("north")) || "true".equals(st.props.get("south"))
                            || "true".equals(st.props.get("east")) || "true".equals(st.props.get("west"));
                    assertTrue(conn, c.name + ": isolated bar at " + p);
                } else if (st.id.endsWith("_stairs") && "bottom".equals(st.props.getOrDefault("half", "bottom"))) {
                    for (int dy = 1; dy <= 2; dy++) {
                        String ab = c.blockId(p.x, p.y + dy, p.z);
                        assertTrue("minecraft:air".equals(ab)
                                || "latexcraft:cell_light_strip".equals(ab)
                                || "latexcraft:bioluminescent_hanging_lantern".equals(ab),
                                c.name + ": stair headroom blocked at " + p + " y+" + dy + "=" + ab);
                    }
                } else if ("latexcraft:latex_tank_small".equals(st.id)) {
                    assertNotNull(be);
                    assertEquals("latexcraft:latex_tank_be", be.getStringOr("id", ""));
                    assertEquals((byte) 1, be.getByteOr("Assembled", (byte) 0));
                    assertEquals(0, be.getIntOr("MasterOffsetX", -99));
                    assertEquals(0, be.getIntOr("MasterOffsetZ", -99));
                    if ("bottom".equals(st.props.get("part"))) {
                        totalTanks++;
                        assertEquals("true", st.props.get("controller"));
                        assertEquals("latexcraft:latex_tank_small", c.blockId(p.x, p.y + 1, p.z));
                    } else {
                        assertEquals("top", st.props.get("part"));
                        assertEquals("false", st.props.get("controller"));
                    }
                } else if ("minecraft:chest".equals(st.id)) {
                    chests++;
                    totalChests++;
                    chestPositions.add(p);
                    assertEquals("minecraft:air", c.blockId(p.x, p.y + 1, p.z));
                    assertNotNull(be);
                    assertEquals("minecraft:chest", be.getStringOr("id", ""));
                    assertEquals("latexcraft:chests/v67/" + c.name, be.getStringOr("LootTable", ""));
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
                    assertTrue(registeredEntities.contains(entId), c.name + ": unregistered mob " + entId);
                }
            }
            assertTrue(lights >= 10, c.name + ": expected >=10 lights/sconces/lanterns, got " + lights);
            assertEquals(3, chests, c.name + ": expected 3 loot chests");

            Pos entry = ENTRY_POSITIONS.get(c.name);
            assertTrue(isStandable(c, entry), c.name + ": entry not standable: " + entry);
            Set<Pos> walkable = new HashSet<>();
            ArrayDeque<Pos> wq = new ArrayDeque<>();
            walkable.add(entry);
            wq.add(entry);
            while (!wq.isEmpty()) {
                Pos cur = wq.poll();
                for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                    for (int dy : new int[]{0, 1, -1}) {
                        Pos nb = new Pos(cur.x + d[0], cur.y + dy, cur.z + d[1]);
                        if (walkable.contains(nb) || !isStandable(c, nb)) {
                            continue;
                        }
                        if (dy == 1 && !isPassableAt(c, cur.x, cur.y + 2, cur.z)) {
                            continue;
                        }
                        walkable.add(nb);
                        wq.add(nb);
                    }
                }
            }
            assertTrue(walkable.size() >= 300, c.name + ": low walkable tiles " + walkable.size());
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
                assertTrue(reached, c.name + ": chest at " + ch + " unreachable!");
            }
        }

        assertEquals(18, totalChests);
        assertEquals(12, totalSpawners);
        assertEquals(4, totalTanks);
        for (String expected : REQUIRED_V8_DECOR) {
            assertTrue(showcased.contains(expected), "Expected ModDecorV8 block showcased: " + expected);
        }
        for (String expected : REQUIRED_V8_NATURE) {
            assertTrue(showcased.contains(expected), "Expected ModNatureV8 block showcased: " + expected);
        }
    }

    @Test
    void worldgenUndergroundSafeHeightsTwelveBiomesReplaceFalsePoolsAndV67LootTablesAreValidMc264NoBom()
            throws IOException {
        for (String id : WONDER_IDS) {
            JsonObject st = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            assertEquals("minecraft:jigsaw", st.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, st.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, st.get("start_pool").getAsString());
            assertEquals("underground_structures", st.get("step").getAsString());
            assertEquals("encapsulate", st.get("terrain_adaptation").getAsString());
            assertEquals("ignore_waterlogging", st.get("liquid_settings").getAsString());
            assertTrue(st.get("dimension_padding").getAsInt() >= 6);

            JsonObject sh = st.getAsJsonObject("start_height");
            assertEquals("minecraft:uniform", sh.get("type").getAsString());
            int minY = sh.getAsJsonObject("min_inclusive").get("absolute").getAsInt();
            int maxY = sh.getAsJsonObject("max_inclusive").get("absolute").getAsInt();
            assertTrue(minY >= 12, id + ": minY must be >= 12 for min_y=0 safety");
            assertTrue(maxY <= 30, id + ": maxY must be <= 30");
            assertTrue(maxY + EXPECTED_DIMS.get(id)[1] <= 46, id + ": maxY + sy exceeds safe cavern band");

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
            assertTrue(biomes.containsAll(ALL_12_BIOMES),
                    id + ": expected all 12 legacy latex_dimension biomes incl. 2 deep cavern biomes, got " + biomes);

            Path ltPath = dataRoot.resolve("loot_table/chests/v67/" + id + ".json");
            String ltRaw = readUtf8NoBom(ltPath);
            assertFalse(ltRaw.contains("latex_tree_seeds"));
            assertFalse(ltRaw.contains("latex_tree_sapling"));
            assertFalse(ltRaw.contains("latex_tree_fruit_block"));
            assertFalse(ltRaw.contains("\"functions\"") || ltRaw.contains("\"function\"")
                    || ltRaw.contains("\"conditions\""));
            JsonObject lt = JsonParser.parseString(ltRaw).getAsJsonObject();
            assertEquals("minecraft:chest", lt.get("type").getAsString());
            assertEquals("latexcraft:chests/v67/" + id, lt.get("random_sequence").getAsString());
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

    private static boolean isPassableAt(ParsedCavern c, int x, int y, int z) {
        String id = c.blockId(x, y, z);
        if (PASSABLE_WALK.contains(id)) {
            return true;
        }
        if ("latexcraft:hanging_velvet_drape_arch".equals(id)) {
            String mode = c.blockProps(x, y, z).getOrDefault("mode", "0");
            return (Integer.parseInt(mode) & 1) == 0;
        }
        return false;
    }

    private static boolean isStandable(ParsedCavern c, Pos p) {
        if (p.x < 0 || p.x >= c.sx || p.y < 1 || p.y + 1 >= c.sy || p.z < 0 || p.z >= c.sz) {
            return false;
        }
        String feet = c.blockId(p.x, p.y, p.z);
        String below = c.blockId(p.x, p.y - 1, p.z);
        boolean feetOk = isPassableAt(c, p.x, p.y, p.z) || feet.endsWith("_stairs") || feet.endsWith("_slab");
        boolean headOk = isPassableAt(c, p.x, p.y + 1, p.z);
        boolean supportOk = !isPassableAt(c, p.x, p.y - 1, p.z)
                && !LIQUIDS.contains(below)
                && !BAR_BLOCKS.contains(below)
                && !WALL_BLOCKS.contains(below);
        return feetOk && headOk && supportOk;
    }

    private static ParsedCavern parseNativeMc264(String name, Path path) throws IOException {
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

        return new ParsedCavern(name, dv, sx, sy, szVal, palette, grid, root);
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
