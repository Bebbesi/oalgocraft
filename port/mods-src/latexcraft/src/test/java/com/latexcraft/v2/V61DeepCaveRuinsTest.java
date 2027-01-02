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
 * `id`/`properties`), 3D structural topology, 4-rotation invariance, player walkability,
 * underground Y=14..46 placement, 10-biome coverage, and MC 26.4 chest loot schema test
 * for Wave v1.0.61 Track I: 4 Subterranean Deep-Cave Ruins.
 */
class V61DeepCaveRuinsTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> RUIN_IDS = List.of(
            "cave_sunken_aqueduct_chamber",
            "cave_bioluminescent_arboretum",
            "cave_ancient_relic_forge",
            "cave_crystalline_catacomb_hall"
    );

    private static final Map<String, int[]> EXPECTED_DIMS = Map.of(
            "cave_sunken_aqueduct_chamber", new int[]{25, 15, 21},
            "cave_bioluminescent_arboretum", new int[]{23, 15, 23},
            "cave_ancient_relic_forge", new int[]{23, 15, 21},
            "cave_crystalline_catacomb_hall", new int[]{25, 15, 23}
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

    private static final Set<String> VALID_LIQUIDS = Set.of(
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
            "latexcraft:cell_light_strip",
            "latexcraft:bioluminescent_shelf_fungus",
            "latexcraft:dripping_latex_stalactite",
            "latexcraft:hanging_goo_tendril",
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
        PASSABLE_WALK.addAll(SOIL_FLORA);
    }

    private static Path assetsRoot;
    private static Path dataRoot;
    private static Set<String> registeredBlocks;
    private static Set<String> registeredItems;
    private static Set<String> registeredEntities;
    private static Map<String, ParsedRuin> ruins;

    private record Pos(int x, int y, int z) {}

    private record PaletteEntry(String id, Map<String, String> props) {}

    private record BlockCell(PaletteEntry state, CompoundTag beNbt) {}

    private record ParsedRuin(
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

        ruins = new LinkedHashMap<>();
        for (String id : RUIN_IDS) {
            Path p = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(p), "Missing deep-cave ruin NBT: " + p);
            ruins.put(id, parseNativeMc264(id, p));
        }
    }

    @Test
    void allFourDeepCaveRuinsUseNativeMc264OptionAAndValidBlockstates() {
        assertEquals(4, ruins.size());
        for (ParsedRuin r : ruins.values()) {
            assertEquals(MC_26_4_DATA_VERSION, r.dataVersion, r.name + ": expected DataVersion 5136");
            int[] exp = EXPECTED_DIMS.get(r.name);
            assertEquals(exp[0], r.sx);
            assertEquals(exp[1], r.sy);
            assertEquals(exp[2], r.sz);
            assertTrue(r.sx <= 32 && r.sy <= 16 && r.sz <= 32, r.name + ": exceeds deep-cave size budget");

            ListTag rawPal = r.rawRoot.getListOrEmpty("palette");
            assertEquals(r.palette.size(), rawPal.size());
            for (int i = 0; i < rawPal.size(); i++) {
                CompoundTag entry = rawPal.getCompoundOrEmpty(i);
                assertTrue(entry.contains("id"), r.name + ": palette[" + i + "] missing lowercase 'id'");
                assertFalse(entry.contains("Name"), r.name + ": legacy 'Name' forbidden");
                assertFalse(entry.contains("Properties"), r.name + ": legacy 'Properties' forbidden");
            }

            for (PaletteEntry pe : r.palette) {
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.id), r.name + ": forbidden block " + pe.id);
                assertFalse("latexcraft:vulcanized_basalt".equals(pe.id) && pe.props.containsKey("axis"),
                        r.name + ": plain vulcanized_basalt must never carry 'axis'");
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredBlocks.contains(pe.id), r.name + ": unregistered block " + pe.id);
                } else {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.id).matches(), r.name + ": invalid vanilla block " + pe.id);
                }
            }
        }
    }

    @Test
    void allFourDeepCaveRuinsPass3DTopologyFloraTanksSpawnersAnd4RotationSafety() {
        int totalChests = 0;
        int totalSpawners = 0;
        int totalTanks = 0;
        Set<String> spawnerMobs = new HashSet<>();

        for (ParsedRuin r : ruins.values()) {
            // 1. 6-neighbor BFS from y=0 foundation: ZERO floating blocks
            Set<Pos> nonAir = new HashSet<>();
            ArrayDeque<Pos> q = new ArrayDeque<>();
            Set<Pos> visited = new HashSet<>();
            for (Map.Entry<Pos, BlockCell> e : r.grid.entrySet()) {
                String id = e.getValue().state.id;
                if (!"minecraft:air".equals(id) && !"minecraft:structure_void".equals(id)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        visited.add(e.getKey());
                        q.add(e.getKey());
                    }
                }
            }
            assertFalse(visited.isEmpty(), r.name + ": missing y=0 foundation");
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
            assertTrue(floating.isEmpty(), r.name + ": floating blocks: " + floating.stream().limit(5).toList());

            int lights = 0;
            int chests = 0;
            List<Pos> chestPositions = new ArrayList<>();
            for (Map.Entry<Pos, BlockCell> e : r.grid.entrySet()) {
                Pos p = e.getKey();
                PaletteEntry st = e.getValue().state;
                CompoundTag be = e.getValue().beNbt;

                if ("latexcraft:cell_light_strip".equals(st.id)) {
                    lights++;
                    int[] d = OPPOSITE_DELTA.get(st.props.get("facing"));
                    assertNotNull(d);
                    String sup = r.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            r.name + ": unsupported light at " + p + " sup=" + sup);
                } else if ("latexcraft:bioluminescent_shelf_fungus".equals(st.id)) {
                    int[] d = OPPOSITE_DELTA.get(st.props.get("facing"));
                    assertNotNull(d);
                    String sup = r.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            r.name + ": unsupported shelf fungus at " + p);
                } else if ("latexcraft:dripping_latex_stalactite".equals(st.id)) {
                    if ("true".equals(st.props.get("hanging"))) {
                        assertFalse("minecraft:air".equals(r.blockId(p.x, p.y + 1, p.z)), r.name + ": floating stalactite " + p);
                    } else {
                        assertFalse("minecraft:air".equals(r.blockId(p.x, p.y - 1, p.z)), r.name + ": floating stalagmite " + p);
                    }
                } else if ("latexcraft:hanging_goo_tendril".equals(st.id)) {
                    assertFalse("minecraft:air".equals(r.blockId(p.x, p.y + 1, p.z)), r.name + ": floating tendril " + p);
                    String expTip = "latexcraft:hanging_goo_tendril".equals(r.blockId(p.x, p.y - 1, p.z)) ? "false" : "true";
                    assertEquals(expTip, st.props.get("tip"), r.name + ": wrong tendril tip at " + p);
                } else if ("latexcraft:resin_lotus".equals(st.id) || "latexcraft:rubber_lily_cluster".equals(st.id)) {
                    assertTrue(VALID_LIQUIDS.contains(r.blockId(p.x, p.y - 1, p.z)), r.name + ": lotus/lily not on liquid at " + p);
                } else if (SOIL_FLORA.contains(st.id)) {
                    assertTrue(VALID_SOILS.contains(r.blockId(p.x, p.y - 1, p.z)),
                            r.name + ": flora " + st.id + " on bad soil " + r.blockId(p.x, p.y - 1, p.z));
                } else if ("latexcraft:chrome_latex_leaves".equals(st.id) || "latexcraft:crimson_resin_leaves".equals(st.id)) {
                    assertEquals("true", st.props.get("persistent"), r.name + ": leaves must be persistent=true");
                } else if (BAR_BLOCKS.contains(st.id)) {
                    boolean conn = "true".equals(st.props.get("north")) || "true".equals(st.props.get("south"))
                            || "true".equals(st.props.get("east")) || "true".equals(st.props.get("west"));
                    assertTrue(conn, r.name + ": isolated bar/railing at " + p);
                } else if (st.id.endsWith("_stairs") && "bottom".equals(st.props.getOrDefault("half", "bottom"))) {
                    for (int dy = 1; dy <= 2; dy++) {
                        String ab = r.blockId(p.x, p.y + dy, p.z);
                        assertTrue("minecraft:air".equals(ab) || "latexcraft:cell_light_strip".equals(ab),
                                r.name + ": stair headroom blocked at " + p + " y+" + dy + "=" + ab);
                    }
                } else if ("latexcraft:reinforced_prison_door".equals(st.id) && "lower".equals(st.props.get("half"))) {
                    assertEquals("latexcraft:reinforced_prison_door", r.blockId(p.x, p.y + 1, p.z));
                } else if ("latexcraft:latex_tank_small".equals(st.id)) {
                    assertNotNull(be);
                    assertEquals("latexcraft:latex_tank_be", be.getStringOr("id", ""));
                    assertEquals((byte) 1, be.getByteOr("Assembled", (byte) 0));
                    assertEquals(0, be.getIntOr("MasterOffsetX", -99));
                    assertEquals(0, be.getIntOr("MasterOffsetZ", -99));
                    String liq = st.props.get("liquid");
                    assertTrue("black_latex".equals(liq) || "white_latex".equals(liq) || "goo".equals(liq),
                            r.name + ": invalid small tank liquid " + liq);
                    if ("bottom".equals(st.props.get("part"))) {
                        totalTanks++;
                        assertEquals("true", st.props.get("controller"));
                        assertEquals(0, be.getIntOr("MasterOffsetY", -99));
                        assertEquals(0, be.getIntOr("LocalY", -99));
                        assertEquals("latexcraft:latex_tank_small", r.blockId(p.x, p.y + 1, p.z));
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
                    assertEquals("minecraft:air", r.blockId(p.x, p.y + 1, p.z));
                    assertNotNull(be);
                    assertEquals("minecraft:chest", be.getStringOr("id", ""));
                    assertEquals("latexcraft:chests/v61/" + r.name, be.getStringOr("LootTable", ""));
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
                    assertTrue(registeredEntities.contains(entId), r.name + ": unregistered spawner mob " + entId);
                    spawnerMobs.add(entId);
                }
            }
            assertTrue(lights >= 8, r.name + ": expected >=8 lights, got " + lights);
            assertEquals(3, chests, r.name + ": expected 3 loot chests");

            // 2. 3D Player walkability from North portal (cx, 3, 0) reaching ALL 3 chests!
            Pos entry = new Pos(r.sx / 2, 3, 0);
            assertTrue(isStandable(r, entry), r.name + ": North portal entry not standable");
            Set<Pos> walkable = new HashSet<>();
            ArrayDeque<Pos> wq = new ArrayDeque<>();
            walkable.add(entry);
            wq.add(entry);
            while (!wq.isEmpty()) {
                Pos c = wq.poll();
                for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                    for (int dy : new int[]{0, 1, -1}) {
                        Pos nb = new Pos(c.x + d[0], c.y + dy, c.z + d[1]);
                        if (walkable.contains(nb) || !isStandable(r, nb)) {
                            continue;
                        }
                        if (dy == 1 && !PASSABLE_WALK.contains(r.blockId(c.x, c.y + 2, c.z))) {
                            continue;
                        }
                        walkable.add(nb);
                        wq.add(nb);
                    }
                }
            }
            assertTrue(walkable.size() >= 120, r.name + ": unexpectedly low walkable floor area: " + walkable.size());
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
                assertTrue(reached, r.name + ": chest at " + ch + " unreachable from portal");
            }
        }

        assertEquals(12, totalChests, "Expected 12 total loot chests across 4 deep-cave ruins");
        assertEquals(8, totalSpawners, "Expected 8 TPS-capped cave spawners across 4 ruins");
        assertEquals(6, totalTanks, "Expected 6 rotation-invariant small tanks across ruins");
        // Verify all 4 Track-E Y<56 cave monsters appear in live spawners!
        for (String caveMob : List.of(
                "latexcraft:stalactite_lurker",
                "latexcraft:cavern_spore_stalker",
                "latexcraft:basalt_burrower",
                "latexcraft:crystal_golem_crawler"
        )) {
            assertTrue(spawnerMobs.contains(caveMob), "Track-E cave monster missing from spawners: " + caveMob);
        }
    }

    @Test
    void worldgenUndergroundY14To46TenBiomeTagsPoolsAndV61LootTablesAreValidMc264NoBom() throws IOException {
        for (String id : RUIN_IDS) {
            ParsedRuin r = ruins.get(id);

            // 1. Structure JSON (underground Y=14..46, encapsulate, MC 26.4 count spawn_overrides)
            JsonObject st = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            assertEquals("minecraft:jigsaw", st.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, st.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, st.get("start_pool").getAsString());
            assertEquals("underground_structures", st.get("step").getAsString());
            assertEquals("encapsulate", st.get("terrain_adaptation").getAsString());
            assertEquals("ignore_waterlogging", st.get("liquid_settings").getAsString());
            assertFalse(st.has("project_start_to_heightmap"), id + ": underground structure must not project to surface");

            JsonObject sh = st.getAsJsonObject("start_height");
            assertEquals("minecraft:uniform", sh.get("type").getAsString());
            int minY = sh.getAsJsonObject("min_inclusive").get("absolute").getAsInt();
            int maxY = sh.getAsJsonObject("max_inclusive").get("absolute").getAsInt();
            assertTrue(minY >= 14, id + ": min start_height < 14");
            assertTrue(maxY + r.sy <= 46, id + ": maxY + height exceeds 46 (" + (maxY + r.sy) + ")");

            JsonArray spawns = st.getAsJsonObject("spawn_overrides").getAsJsonObject("monster").getAsJsonArray("spawns");
            assertTrue(spawns.size() >= 3);
            for (JsonElement el : spawns) {
                JsonObject sp = el.getAsJsonObject();
                assertTrue(registeredEntities.contains(sp.get("type").getAsString()));
                assertTrue(sp.has("count"));
                assertFalse(sp.has("minCount") || sp.has("maxCount"));
            }

            // 2. Template Pool JSON
            JsonObject pool = parseJsonNoBom(dataRoot.resolve("worldgen/template_pool/" + id + ".json"));
            assertEquals("minecraft:empty", pool.get("fallback").getAsString());
            JsonObject elem = pool.getAsJsonArray("elements").get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("minecraft:single_pool_element", elem.get("element_type").getAsString());
            assertEquals("latexcraft:" + id, elem.get("location").getAsString());
            assertEquals("rigid", elem.get("projection").getAsString());

            // 3. 10-Biome Tag JSON
            JsonObject tag = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/has_structure/" + id + ".json"));
            Set<String> biomes = new HashSet<>();
            for (JsonElement el : tag.getAsJsonArray("values")) {
                biomes.add(el.getAsString());
            }
            com.latexcraft.v3.V3TestRegistrySupport.assertValidExpandedBiomeTag(
                    ALL_TEN_BIOMES, biomes, dataRoot, id);

            // 4. V61 Chest Loot Table JSON
            Path ltPath = dataRoot.resolve("loot_table/chests/v61/" + id + ".json");
            String ltRaw = readUtf8NoBom(ltPath);
            assertFalse(ltRaw.contains("latex_tree_seeds"));
            assertFalse(ltRaw.contains("latex_tree_sapling"));
            assertFalse(ltRaw.contains("latex_tree_fruit_block"));
            assertFalse(ltRaw.contains("\"functions\"") || ltRaw.contains("\"function\""));
            JsonObject lt = JsonParser.parseString(ltRaw).getAsJsonObject();
            assertEquals("minecraft:chest", lt.get("type").getAsString());
            assertEquals("latexcraft:chests/v61/" + id, lt.get("random_sequence").getAsString());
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

    private static boolean isStandable(ParsedRuin r, Pos p) {
        if (p.x < 0 || p.x >= r.sx || p.y < 1 || p.y + 1 >= r.sy || p.z < 0 || p.z >= r.sz) {
            return false;
        }
        String feet = r.blockId(p.x, p.y, p.z);
        String head = r.blockId(p.x, p.y + 1, p.z);
        String below = r.blockId(p.x, p.y - 1, p.z);
        boolean feetOk = PASSABLE_WALK.contains(feet) || feet.endsWith("_stairs") || feet.endsWith("_slab");
        boolean headOk = PASSABLE_WALK.contains(head);
        boolean supportOk = !PASSABLE_WALK.contains(below)
                && !VALID_LIQUIDS.contains(below)
                && !BAR_BLOCKS.contains(below);
        return feetOk && headOk && supportOk;
    }

    private static ParsedRuin parseNativeMc264(String name, Path path) throws IOException {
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

        return new ParsedRuin(name, dv, sx, sy, szVal, palette, grid, root);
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
