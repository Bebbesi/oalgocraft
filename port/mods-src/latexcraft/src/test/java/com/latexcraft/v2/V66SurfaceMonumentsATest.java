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
 * `id`/`properties`), 3D structural topology, paired door/lantern/root/vent support, player
 * walkability, full ModArchFamilyV7 (12/12) + ModMachinesV7 (4/4) + ModTreesV7 (4/4) showcase,
 * `"replace": false` biome tags, and Age 9+ `loot_table/chests/v66/` schema verification for
 * Wave v1.0.66 Surface/Highland/Forest Monuments #115-#119.
 */
class V66SurfaceMonumentsATest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> MONUMENT_IDS = List.of(
            "obsidian_eclipse_bridge_fortress",
            "velvet_opera_pavilion",
            "amethyst_sky_wind_spire",
            "crimson_resin_distillery_tower",
            "citadel_hover_pad_complex"
    );

    private static final Map<String, int[]> EXPECTED_DIMS = Map.of(
            "obsidian_eclipse_bridge_fortress", new int[]{31, 25, 17},
            "velvet_opera_pavilion", new int[]{27, 23, 25},
            "amethyst_sky_wind_spire", new int[]{21, 32, 21},
            "crimson_resin_distillery_tower", new int[]{23, 29, 23},
            "citadel_hover_pad_complex", new int[]{29, 24, 25}
    );

    private static final Map<String, Pos> ENTRY_POSITIONS = Map.of(
            "obsidian_eclipse_bridge_fortress", new Pos(15, 5, 0),
            "velvet_opera_pavilion", new Pos(13, 5, 0),
            "amethyst_sky_wind_spire", new Pos(10, 5, 0),
            "crimson_resin_distillery_tower", new Pos(11, 5, 0),
            "citadel_hover_pad_complex", new Pos(18, 5, 0)
    );

    private static final Map<String, Set<String>> EXPECTED_BIOMES = Map.of(
            "obsidian_eclipse_bridge_fortress", Set.of("latexcraft:obsidian_spire_highlands", "latexcraft:containment_citadel_grounds"),
            "velvet_opera_pavilion", Set.of("latexcraft:velvet_rubber_forest", "latexcraft:pearlescent_latex_marsh"),
            "amethyst_sky_wind_spire", Set.of("latexcraft:amethyst_crystal_savanna", "latexcraft:obsidian_spire_highlands"),
            "crimson_resin_distillery_tower", Set.of("latexcraft:crimson_resin_grottos", "latexcraft:rubber_wastes"),
            "citadel_hover_pad_complex", Set.of("latexcraft:containment_citadel_grounds", "latexcraft:metallic_canopy_glades")
    );

    private static final List<String> REQUIRED_V7_ARCH_FAMILY = List.of(
            "latexcraft:gilded_obsidian_stairs",
            "latexcraft:gilded_obsidian_slab",
            "latexcraft:gilded_obsidian_wall",
            "latexcraft:amethyst_crystal_stairs",
            "latexcraft:amethyst_crystal_slab",
            "latexcraft:amethyst_crystal_wall",
            "latexcraft:velvet_obsidian_stairs",
            "latexcraft:velvet_obsidian_slab",
            "latexcraft:gilded_obsidian_door",
            "latexcraft:chrome_airlock_door",
            "latexcraft:gilded_obsidian_trapdoor",
            "latexcraft:bioluminescent_hanging_lantern"
    );

    private static final List<String> REQUIRED_V7_MACHINES = List.of(
            "latexcraft:latex_resonance_beacon",
            "latexcraft:amethyst_crystal_anvil",
            "latexcraft:obsidian_portal_waystone",
            "latexcraft:velvet_alchemy_cauldron"
    );

    private static final List<String> REQUIRED_V7_TREES = List.of(
            "latexcraft:amethyst_bark_log",
            "latexcraft:amethyst_crystal_leaves",
            "latexcraft:glowing_banyan_roots",
            "latexcraft:hydrothermal_vent_chimney"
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

    private static final Set<String> V6_GROUND_FLORA = Set.of(
            "latexcraft:velvet_orchid_cluster",
            "latexcraft:bioluminescent_tall_fern",
            "latexcraft:crimson_resin_sapling_cluster",
            "latexcraft:luminous_jelly_cap_mushroom"
    );

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "minecraft:chest",
            "minecraft:water",
            "latexcraft:cell_light_strip",
            "latexcraft:weeping_crystal_curtain",
            "latexcraft:weeping_rose_willow_vines",
            "latexcraft:glowing_banyan_roots",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:rubber_steel_grate",
            "latexcraft:steel_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:latex_tank_small",
            "latexcraft:chrome_latex_leaves",
            "latexcraft:crimson_resin_leaves",
            "latexcraft:amethyst_crystal_leaves",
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
        PASSABLE_WALK.add("latexcraft:glowing_banyan_roots");
        PASSABLE_WALK.add("latexcraft:velvet_moss_carpet");
        PASSABLE_WALK.add("latexcraft:obsidian_crystal_step_stone");
        PASSABLE_WALK.add("latexcraft:neon_containment_sign");
        PASSABLE_WALK.addAll(V6_GROUND_FLORA);
        PASSABLE_WALK.addAll(DOOR_BLOCKS);
    }

    private static Path assetsRoot;
    private static Path dataRoot;
    private static Set<String> registeredBlocks;
    private static Set<String> registeredItems;
    private static Set<String> registeredEntities;
    private static Map<String, ParsedMonument> monuments;

    private record Pos(int x, int y, int z) {}

    private record PaletteEntry(String id, Map<String, String> props) {}

    private record BlockCell(PaletteEntry state, CompoundTag beNbt) {}

    private record ParsedMonument(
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

        monuments = new LinkedHashMap<>();
        for (String id : MONUMENT_IDS) {
            Path p = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(p), "Missing v66 monument NBT: " + p);
            monuments.put(id, parseNativeMc264(id, p));
        }
    }

    @Test
    void allFiveSurfaceMonumentsUseNativeMc264OptionAAndValidBlockstates() {
        assertEquals(5, monuments.size());
        for (ParsedMonument m : monuments.values()) {
            assertEquals(MC_26_4_DATA_VERSION, m.dataVersion, m.name + ": expected DataVersion 5136");
            int[] exp = EXPECTED_DIMS.get(m.name);
            assertEquals(exp[0], m.sx);
            assertEquals(exp[1], m.sy);
            assertEquals(exp[2], m.sz);
            assertTrue(m.sx <= 32 && m.sy <= 32 && m.sz <= 32, m.name + ": exceeds 32^3");

            ListTag rawPal = m.rawRoot.getListOrEmpty("palette");
            assertEquals(m.palette.size(), rawPal.size());
            for (int i = 0; i < rawPal.size(); i++) {
                CompoundTag entry = rawPal.getCompoundOrEmpty(i);
                assertTrue(entry.contains("id"), m.name + ": palette[" + i + "] missing lowercase 'id'");
                assertFalse(entry.contains("Name"), m.name + ": legacy 'Name' forbidden");
                assertFalse(entry.contains("Properties"), m.name + ": legacy 'Properties' forbidden");
            }

            for (PaletteEntry pe : m.palette) {
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.id), m.name + ": forbidden block " + pe.id);
                assertFalse("latexcraft:vulcanized_basalt".equals(pe.id) && pe.props.containsKey("axis"),
                        m.name + ": plain vulcanized_basalt must never carry 'axis'");
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredBlocks.contains(pe.id), m.name + ": unregistered block " + pe.id);
                } else {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.id).matches(), m.name + ": invalid vanilla block " + pe.id);
                }
            }
        }
    }

    @Test
    void allFiveMonumentsPass3DTopologyV7ShowcaseDoorsLanternsMachinesTanksSpawnersAndWalkability() {
        int totalChests = 0;
        int totalSpawners = 0;
        int totalTanks = 0;
        Set<String> showcased = new HashSet<>();

        for (ParsedMonument m : monuments.values()) {
            // 1. 6-neighbor BFS from y=0 foundation: ZERO floating blocks
            Set<Pos> nonAir = new HashSet<>();
            ArrayDeque<Pos> q = new ArrayDeque<>();
            Set<Pos> visited = new HashSet<>();
            for (Map.Entry<Pos, BlockCell> e : m.grid.entrySet()) {
                String id = e.getValue().state.id;
                if (!"minecraft:air".equals(id) && !"minecraft:structure_void".equals(id)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        visited.add(e.getKey());
                        q.add(e.getKey());
                    }
                }
            }
            assertFalse(visited.isEmpty(), m.name + ": missing y=0 foundation");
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
            assertTrue(floating.isEmpty(), m.name + ": floating blocks: " + floating.stream().limit(5).toList());

            int lights = 0;
            int chests = 0;
            List<Pos> chestPositions = new ArrayList<>();
            for (Map.Entry<Pos, BlockCell> e : m.grid.entrySet()) {
                Pos p = e.getKey();
                PaletteEntry st = e.getValue().state;
                CompoundTag be = e.getValue().beNbt;
                showcased.add(st.id);

                if ("latexcraft:cell_light_strip".equals(st.id)) {
                    lights++;
                    int[] d = OPPOSITE_DELTA.get(st.props.get("facing"));
                    assertNotNull(d);
                    String sup = m.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs") || sup.endsWith("_slab"),
                            m.name + ": unsupported light at " + p + " sup=" + sup);
                } else if ("latexcraft:bioluminescent_hanging_lantern".equals(st.id)) {
                    lights++;
                    if ("true".equals(st.props.get("hanging"))) {
                        assertFalse("minecraft:air".equals(m.blockId(p.x, p.y + 1, p.z)),
                                m.name + ": hanging lantern unsupported above at " + p);
                    } else {
                        assertFalse("minecraft:air".equals(m.blockId(p.x, p.y - 1, p.z)),
                                m.name + ": standing lantern unsupported below at " + p);
                    }
                } else if ("latexcraft:glowing_banyan_roots".equals(st.id)) {
                    String above = m.blockId(p.x, p.y + 1, p.z);
                    assertTrue(st.id.equals(above) || above.endsWith("_leaves") || above.endsWith("_log")
                            || (!NON_SOLID_LIGHT_SUPPORTS.contains(above) && !above.endsWith("_stairs") && !above.endsWith("_slab")),
                            m.name + ": unsupported glowing_banyan_roots at " + p + " above=" + above);
                } else if ("latexcraft:hydrothermal_vent_chimney".equals(st.id)) {
                    String below = m.blockId(p.x, p.y - 1, p.z);
                    assertTrue(st.id.equals(below)
                            || (!NON_SOLID_LIGHT_SUPPORTS.contains(below) && !below.endsWith("_stairs") && !below.endsWith("_slab")),
                            m.name + ": unsupported hydrothermal_vent_chimney at " + p + " below=" + below);
                } else if (DOOR_BLOCKS.contains(st.id)) {
                    if ("lower".equals(st.props.get("half"))) {
                        assertEquals(st.id, m.blockId(p.x, p.y + 1, p.z), m.name + ": unpaired lower door at " + p);
                        assertEquals("upper", m.blockProps(p.x, p.y + 1, p.z).get("half"));
                        String below = m.blockId(p.x, p.y - 1, p.z);
                        assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(below) || below.endsWith("_stairs") || below.endsWith("_slab"),
                                m.name + ": door on non-solid floor at " + p + " below=" + below);
                    } else {
                        assertEquals("upper", st.props.get("half"));
                        assertEquals(st.id, m.blockId(p.x, p.y - 1, p.z), m.name + ": unpaired upper door at " + p);
                        assertEquals("lower", m.blockProps(p.x, p.y - 1, p.z).get("half"));
                    }
                } else if ("latexcraft:latex_crystal_chandelier".equals(st.id)) {
                    assertFalse("minecraft:air".equals(m.blockId(p.x, p.y + 1, p.z)),
                            m.name + ": floating chandelier at " + p);
                } else if (V6_GROUND_FLORA.contains(st.id)) {
                    assertTrue(VALID_SOILS.contains(m.blockId(p.x, p.y - 1, p.z)),
                            m.name + ": V6 flora on non-soil at " + p);
                } else if ("latexcraft:chrome_latex_leaves".equals(st.id)
                        || "latexcraft:crimson_resin_leaves".equals(st.id)
                        || "latexcraft:amethyst_crystal_leaves".equals(st.id)) {
                    assertEquals("true", st.props.get("persistent"));
                } else if (BAR_BLOCKS.contains(st.id)) {
                    boolean conn = "true".equals(st.props.get("north")) || "true".equals(st.props.get("south"))
                            || "true".equals(st.props.get("east")) || "true".equals(st.props.get("west"));
                    assertTrue(conn, m.name + ": isolated bar/railing at " + p);
                } else if (st.id.endsWith("_stairs") && "bottom".equals(st.props.getOrDefault("half", "bottom"))) {
                    for (int dy = 1; dy <= 2; dy++) {
                        String ab = m.blockId(p.x, p.y + dy, p.z);
                        assertTrue("minecraft:air".equals(ab)
                                || "latexcraft:cell_light_strip".equals(ab)
                                || "latexcraft:bioluminescent_hanging_lantern".equals(ab),
                                m.name + ": stair headroom blocked at " + p + " y+" + dy + "=" + ab);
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
                        assertEquals("latexcraft:latex_tank_small", m.blockId(p.x, p.y + 1, p.z));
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
                    assertEquals("minecraft:air", m.blockId(p.x, p.y + 1, p.z));
                    assertNotNull(be);
                    assertEquals("minecraft:chest", be.getStringOr("id", ""));
                    assertEquals("latexcraft:chests/v66/" + m.name, be.getStringOr("LootTable", ""));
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
                    assertTrue(registeredEntities.contains(entId), m.name + ": unregistered mob " + entId);
                }
            }
            assertTrue(lights >= 12, m.name + ": expected >=12 lights/lanterns, got " + lights);
            assertEquals(3, chests, m.name + ": expected 3 loot chests");

            // 2. 3D Player walkability reaching ALL 3/3 chests!
            Pos entry = ENTRY_POSITIONS.get(m.name);
            assertTrue(isStandable(m, entry), m.name + ": entry not standable: " + entry);
            Set<Pos> walkable = new HashSet<>();
            ArrayDeque<Pos> wq = new ArrayDeque<>();
            walkable.add(entry);
            wq.add(entry);
            while (!wq.isEmpty()) {
                Pos c = wq.poll();
                for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                    for (int dy : new int[]{0, 1, -1}) {
                        Pos nb = new Pos(c.x + d[0], c.y + dy, c.z + d[1]);
                        if (walkable.contains(nb) || !isStandable(m, nb)) {
                            continue;
                        }
                        if (dy == 1 && !isPassableAt(m, c.x, c.y + 2, c.z)) {
                            continue;
                        }
                        walkable.add(nb);
                        wq.add(nb);
                    }
                }
            }
            assertTrue(walkable.size() >= 300, m.name + ": low walkable tiles " + walkable.size());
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
                assertTrue(reached, m.name + ": chest at " + ch + " unreachable!");
            }
        }

        assertEquals(15, totalChests);
        assertEquals(10, totalSpawners);
        assertEquals(8, totalTanks);
        // Verify ALL 12/12 ModArchFamilyV7 + 4/4 ModMachinesV7 + 4/4 ModTreesV7 blocks are showcased!
        for (String expected : REQUIRED_V7_ARCH_FAMILY) {
            assertTrue(showcased.contains(expected), "Expected ModArchFamilyV7 block showcased: " + expected);
        }
        for (String expected : REQUIRED_V7_MACHINES) {
            assertTrue(showcased.contains(expected), "Expected ModMachinesV7 block showcased: " + expected);
        }
        for (String expected : REQUIRED_V7_TREES) {
            assertTrue(showcased.contains(expected), "Expected ModTreesV7 block showcased: " + expected);
        }
    }

    @Test
    void worldgenPlacementReplaceFalseBiomeTagsPoolsAndV66LootTablesAreValidMc264NoBom() throws IOException {
        for (String id : MONUMENT_IDS) {
            JsonObject st = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            assertEquals("minecraft:jigsaw", st.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, st.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, st.get("start_pool").getAsString());
            assertEquals("surface_structures", st.get("step").getAsString());
            assertEquals("WORLD_SURFACE_WG", st.get("project_start_to_heightmap").getAsString());
            assertEquals("ignore_waterlogging", st.get("liquid_settings").getAsString());
            assertTrue(st.getAsJsonObject("start_height").get("absolute").getAsInt() <= -4);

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

            Path ltPath = dataRoot.resolve("loot_table/chests/v66/" + id + ".json");
            String ltRaw = readUtf8NoBom(ltPath);
            assertFalse(ltRaw.contains("latex_tree_seeds"));
            assertFalse(ltRaw.contains("latex_tree_sapling"));
            assertFalse(ltRaw.contains("latex_tree_fruit_block"));
            assertFalse(ltRaw.contains("\"functions\"") || ltRaw.contains("\"function\"")
                    || ltRaw.contains("\"conditions\""));
            JsonObject lt = JsonParser.parseString(ltRaw).getAsJsonObject();
            assertEquals("minecraft:chest", lt.get("type").getAsString());
            assertEquals("latexcraft:chests/v66/" + id, lt.get("random_sequence").getAsString());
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

    private static boolean isPassableAt(ParsedMonument m, int x, int y, int z) {
        String id = m.blockId(x, y, z);
        if (PASSABLE_WALK.contains(id)) {
            return true;
        }
        if ("latexcraft:hanging_velvet_drape_arch".equals(id)) {
            String mode = m.blockProps(x, y, z).getOrDefault("mode", "0");
            return (Integer.parseInt(mode) & 1) == 0;
        }
        if ("latexcraft:gilded_obsidian_trapdoor".equals(id)) {
            return "true".equals(m.blockProps(x, y, z).get("open"));
        }
        return false;
    }

    private static boolean isStandable(ParsedMonument m, Pos p) {
        if (p.x < 0 || p.x >= m.sx || p.y < 1 || p.y + 1 >= m.sy || p.z < 0 || p.z >= m.sz) {
            return false;
        }
        String feet = m.blockId(p.x, p.y, p.z);
        String below = m.blockId(p.x, p.y - 1, p.z);
        boolean feetOk = isPassableAt(m, p.x, p.y, p.z) || feet.endsWith("_stairs") || feet.endsWith("_slab");
        boolean headOk = isPassableAt(m, p.x, p.y + 1, p.z);
        boolean supportOk = !isPassableAt(m, p.x, p.y - 1, p.z)
                && !LIQUIDS.contains(below)
                && !BAR_BLOCKS.contains(below)
                && !WALL_BLOCKS.contains(below);
        return feetOk && headOk && supportOk;
    }

    private static ParsedMonument parseNativeMc264(String name, Path path) throws IOException {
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

        return new ParsedMonument(name, dv, sx, sy, szVal, palette, grid, root);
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
