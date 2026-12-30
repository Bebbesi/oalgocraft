package com.latexcraft.v2.worldgen;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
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
 * Standalone MC 26.4 integrity suite for the 6 Track-F Highlands, Savanna &amp; Wastes landmarks
 * ({@code trackf/mf-land-highlands}):
 * <ol>
 *   <li>{@code obsidian_spire_beacon_tower}</li>
 *   <li>{@code amethyst_crystal_observatory_dome}</li>
 *   <li>{@code vulcanized_smelter_foundry}</li>
 *   <li>{@code shattered_citadel_gatehouse}</li>
 *   <li>{@code chrome_wind_turbine_pylon}</li>
 *   <li>{@code rubber_wastes_supply_bunker}</li>
 * </ol>
 */
class TrackFHighlandsLandmarksTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final Map<String, List<String>> EXPECTED_LANDMARK_BIOMES = new LinkedHashMap<>();

    static {
        EXPECTED_LANDMARK_BIOMES.put("obsidian_spire_beacon_tower",
                List.of("latexcraft:obsidian_spire_highlands"));
        EXPECTED_LANDMARK_BIOMES.put("amethyst_crystal_observatory_dome",
                List.of("latexcraft:amethyst_crystal_savanna"));
        EXPECTED_LANDMARK_BIOMES.put("vulcanized_smelter_foundry",
                List.of("latexcraft:rubber_wastes", "latexcraft:obsidian_spire_highlands"));
        EXPECTED_LANDMARK_BIOMES.put("shattered_citadel_gatehouse",
                List.of("latexcraft:containment_citadel_grounds", "latexcraft:rubber_wastes"));
        EXPECTED_LANDMARK_BIOMES.put("chrome_wind_turbine_pylon",
                List.of("latexcraft:obsidian_spire_highlands", "latexcraft:amethyst_crystal_savanna"));
        EXPECTED_LANDMARK_BIOMES.put("rubber_wastes_supply_bunker",
                List.of("latexcraft:rubber_wastes", "latexcraft:containment_citadel_grounds"));
    }

    private static final Set<String> CANONICAL_10_BIOMES = Set.of(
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

    private static final Set<String> FORBIDDEN_BLOCKS = Set.of(
            "latexcraft:latex_tank_medium",
            "latexcraft:latex_tank_large",
            "latexcraft:latex_tank_giant",
            "latexcraft:latex_tree_seeds",
            "latexcraft:latex_tree_sapling",
            "latexcraft:latex_tree_fruit_block",
            "minecraft:chain"
    );

    private static final Set<String> BAR_AND_RAILING_BLOCKS = Set.of(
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
            "latexcraft:rubber_steel_grate",
            "latexcraft:steel_prison_bars",
            "latexcraft:rubber_prison_bars",
            "latexcraft:latex_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_latex_glass_pane",
            "latexcraft:vulcanized_basalt_wall",
            "minecraft:iron_bars",
            "minecraft:iron_chain",
            "latexcraft:hanging_goo_tendril"
    );

    private static final Set<String> FLUID_BLOCKS = Set.of(
            "latexcraft:liquid_goo_block",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:liquid_latex_block",
            "minecraft:water"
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
    private static Map<String, ParsedStructure> structures;

    @BeforeAll
    static void loadLandmarksAndRegistries() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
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
        for (String id : ModIdsV2.ENTITY_IDS) {
            registeredLatexEntities.add("latexcraft:" + id);
        }

        structures = new LinkedHashMap<>();
        for (String id : EXPECTED_LANDMARK_BIOMES.keySet()) {
            Path nbtPath = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(nbtPath), "Missing landmark NBT: " + nbtPath);
            structures.put(id, parseStructureNbt(id, nbtPath));
        }
    }

    @Test
    void allSixLandmarksDecodeWithMc264DataVersionValidBoundsAndBlockstates() {
        assertEquals(6, structures.size());
        for (ParsedStructure s : structures.values()) {
            assertEquals(MC_26_4_DATA_VERSION, s.dataVersion, s.name + ": expected MC 26.4 DataVersion 5136");
            assertTrue(s.sx >= 9 && s.sx <= 32, s.name + ": width out of [9..32]: " + s.sx);
            assertTrue(s.sy >= 9 && s.sy <= 32, s.name + ": height out of [9..32]: " + s.sy);
            assertTrue(s.sz >= 9 && s.sz <= 32, s.name + ": depth out of [9..32]: " + s.sz);
            assertFalse(s.palette.isEmpty(), s.name + ": empty palette");
            assertTrue(s.grid.size() >= 1000, s.name + ": unexpectedly sparse structure (" + s.grid.size() + " blocks)");

            for (PaletteEntry pe : s.palette) {
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.name),
                        s.name + ": forbidden block in structure NBT: " + pe.name);
                if ("latexcraft:vulcanized_basalt".equals(pe.name)) {
                    assertFalse(pe.props.containsKey("axis"),
                            s.name + ": plain latexcraft:vulcanized_basalt must NOT have 'axis' property");
                }
                if (pe.name.startsWith("latexcraft:")) {
                    assertTrue(registeredLatexBlocks.contains(pe.name),
                            s.name + ": unregistered latexcraft block ID: " + pe.name);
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
    void allSixLandmarksHaveZeroFloatingBlocksValidFixturesAndFourRotationSafety() {
        for (ParsedStructure s : structures.values()) {
            // 1. 6-neighbor BFS from y=0 foundation skirt: 0 floating blocks allowed
            Set<BlockPosKey> nonAir = new HashSet<>();
            ArrayDeque<BlockPosKey> q = new ArrayDeque<>();
            Set<BlockPosKey> visited = new HashSet<>();
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                String bid = e.getValue().palette.name;
                if (!"minecraft:air".equals(bid) && !"minecraft:structure_void".equals(bid)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        visited.add(e.getKey());
                        q.add(e.getKey());
                    }
                }
            }
            assertTrue(visited.size() >= 40, s.name + ": weak y=0 foundation skirt (" + visited.size() + " blocks)");
            while (!q.isEmpty()) {
                BlockPosKey c = q.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    BlockPosKey nb = new BlockPosKey(c.x + d[0], c.y + d[1], c.z + d[2]);
                    if (nonAir.contains(nb) && visited.add(nb)) {
                        q.add(nb);
                    }
                }
            }
            Set<BlockPosKey> floating = new HashSet<>(nonAir);
            floating.removeAll(visited);
            assertTrue(floating.isEmpty(), s.name + ": floating blocks detected: "
                    + floating.stream().limit(5).map(p -> p + "=" + s.blockId(p)).toList());

            // 2. Fixture, lighting, bar/railing, stair, tank, vacbed, cross, tendril & fluid containment checks
            int lightCount = 0;
            int chestCount = 0;
            int spawnerCount = 0;
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                BlockPosKey p = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().beNbt;

                if ("latexcraft:cell_light_strip".equals(pe.name)) {
                    lightCount++;
                    int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d, s.name + ": invalid cell_light_strip facing at " + p);
                    String sup = s.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_SUPPORTS.contains(sup) || sup.endsWith("_stairs") || sup.endsWith("_slab"),
                            s.name + ": weakly backed cell_light_strip at " + p + " (support=" + sup + ")");
                } else if ("latexcraft:latex_valve_wheel".equals(pe.name) || "minecraft:ladder".equals(pe.name)) {
                    int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d, s.name + ": invalid facing on " + pe.name + " at " + p);
                    String sup = s.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            s.name + ": unbacked " + pe.name + " at " + p + " (support=" + sup + ")");
                } else if (BAR_AND_RAILING_BLOCKS.contains(pe.name)) {
                    boolean conn = "true".equals(pe.props.get("north"))
                            || "true".equals(pe.props.get("south"))
                            || "true".equals(pe.props.get("east"))
                            || "true".equals(pe.props.get("west"));
                    assertTrue(conn, s.name + ": isolated bar/railing " + pe.name + " at " + p);
                } else if (pe.name.endsWith("_stairs") && "bottom".equals(pe.props.getOrDefault("half", "bottom"))) {
                    for (int dy = 1; dy <= 2; dy++) {
                        String above = s.blockId(p.x, p.y + dy, p.z);
                        assertTrue("minecraft:air".equals(above) || "latexcraft:cell_light_strip".equals(above),
                                s.name + ": blocked stair headroom at " + p + " y+" + dy + " (" + above + ")");
                    }
                } else if ("latexcraft:hanging_goo_tendril".equals(pe.name)) {
                    assertFalse("minecraft:air".equals(s.blockId(p.x, p.y + 1, p.z)),
                            s.name + ": floating tendril at " + p);
                    String expTip = "latexcraft:hanging_goo_tendril".equals(s.blockId(p.x, p.y - 1, p.z))
                            ? "false" : "true";
                    assertEquals(expTip, pe.props.get("tip"), s.name + ": wrong tendril tip at " + p);
                } else if (FLUID_BLOCKS.contains(pe.name)) {
                    assertFalse("minecraft:air".equals(s.blockId(p.x, p.y - 1, p.z)),
                            s.name + ": uncontained fluid below " + p);
                    for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                        assertFalse("minecraft:air".equals(s.blockId(p.x + d[0], p.y, p.z + d[1])),
                                s.name + ": uncontained fluid side near " + p);
                    }
                } else if ("latexcraft:chrome_mineral_cluster".equals(pe.name)
                        || "latexcraft:glossy_pebble_cluster".equals(pe.name)
                        || "latexcraft:chrome_orchid".equals(pe.name)) {
                    assertTrue(VALID_SOILS.contains(s.blockId(p.x, p.y - 1, p.z)),
                            s.name + ": invalid soil below " + pe.name + " at " + p);
                } else if ("latexcraft:latex_vacbed".equals(pe.name) && "foot".equals(pe.props.get("part"))) {
                    int[] d = DIR_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d);
                    PlacedBlock head = s.grid.get(new BlockPosKey(p.x + d[0], p.y, p.z + d[2]));
                    assertNotNull(head, s.name + ": unpaired vacbed at " + p);
                    assertEquals("head", head.palette.props.get("part"));
                } else if ("latexcraft:st_andrews_cross".equals(pe.name) && "lower".equals(pe.props.get("half"))) {
                    PlacedBlock up = s.grid.get(new BlockPosKey(p.x, p.y + 1, p.z));
                    assertNotNull(up, s.name + ": unpaired st_andrews_cross at " + p);
                    assertEquals("upper", up.palette.props.get("half"));
                } else if ("latexcraft:latex_tank_small".equals(pe.name)) {
                    assertNotNull(be, s.name + ": latex_tank_small missing BE NBT at " + p);
                    assertEquals("latexcraft:latex_tank_be", be.get("id"));
                    assertEquals((byte) 1, be.get("Assembled"));
                    assertEquals(0, be.get("MasterOffsetX"));
                    assertEquals(0, be.get("MasterOffsetZ"));
                    if ("bottom".equals(pe.props.get("part"))) {
                        PlacedBlock top = s.grid.get(new BlockPosKey(p.x, p.y + 1, p.z));
                        assertNotNull(top, s.name + ": unpaired latex_tank_small at " + p);
                        assertEquals("top", top.palette.props.get("part"));
                    }
                } else if ("minecraft:chest".equals(pe.name)) {
                    chestCount++;
                    assertNotNull(be, s.name + ": chest missing BE NBT at " + p);
                    assertEquals("latexcraft:chests/highlands/" + s.name, be.get("LootTable"),
                            s.name + ": chest LootTable mismatch at " + p);
                    assertEquals("minecraft:air", s.blockId(p.x, p.y + 1, p.z),
                            s.name + ": chest blocked above at " + p);
                } else if ("minecraft:spawner".equals(pe.name)) {
                    spawnerCount++;
                    assertNotNull(be, s.name + ": spawner missing BE NBT at " + p);
                    assertEquals("minecraft:mob_spawner", be.get("id"));
                    int spawnCount = ((Number) be.get("SpawnCount")).intValue();
                    int maxNearby = ((Number) be.get("MaxNearbyEntities")).intValue();
                    int minDelay = ((Number) be.get("MinSpawnDelay")).intValue();
                    int maxDelay = ((Number) be.get("MaxSpawnDelay")).intValue();
                    assertTrue(spawnCount >= 1 && spawnCount <= 2, s.name + ": bad SpawnCount " + spawnCount);
                    assertTrue(maxNearby >= 1 && maxNearby <= 4, s.name + ": bad MaxNearbyEntities " + maxNearby);
                    assertTrue(minDelay >= 200 && maxDelay >= minDelay && maxDelay <= 600, s.name + ": bad delays");
                    @SuppressWarnings("unchecked")
                    Map<String, Object> spawnData = (Map<String, Object>) be.get("SpawnData");
                    @SuppressWarnings("unchecked")
                    Map<String, Object> ent = (Map<String, Object>) spawnData.get("entity");
                    String entId = String.valueOf(ent.get("id"));
                    assertTrue(registeredLatexEntities.contains(entId),
                            s.name + ": spawner references unregistered entity " + entId);
                }
            }
            assertTrue(lightCount >= 6, s.name + ": expected >=6 cell_light_strips, got " + lightCount);
            assertTrue(chestCount >= 2, s.name + ": expected >=2 loot chests, got " + chestCount);
            assertTrue(spawnerCount >= 1, s.name + ": expected >=1 predator spawner, got " + spawnerCount);

            // 3. 4-rotation (0/90/180/270 deg CW) coordinate & light-backing invariance
            for (int rot = 0; rot < 4; rot++) {
                int rsx = (rot % 2 == 0) ? s.sx : s.sz;
                int rsz = (rot % 2 == 0) ? s.sz : s.sx;
                Map<BlockPosKey, PlacedBlock> rgrid = new HashMap<>(s.grid.size() * 2);
                for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                    BlockPosKey rp = rotateHorizontal(e.getKey(), s.sx, s.sz, rot);
                    assertTrue(rp.x >= 0 && rp.x < rsx && rp.y >= 0 && rp.y < s.sy && rp.z >= 0 && rp.z < rsz);
                    assertNull(rgrid.put(rp, rotatePlacedBlock(e.getValue(), rot)),
                            s.name + " rot=" + (rot * 90) + ": coordinate collision at " + rp);
                }
                for (Map.Entry<BlockPosKey, PlacedBlock> e : rgrid.entrySet()) {
                    PaletteEntry pe = e.getValue().palette;
                    if ("latexcraft:cell_light_strip".equals(pe.name)) {
                        int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                        PlacedBlock sup = rgrid.get(new BlockPosKey(e.getKey().x + d[0], e.getKey().y + d[1], e.getKey().z + d[2]));
                        String supId = (sup == null) ? "minecraft:air" : sup.palette.name;
                        assertFalse(NON_SOLID_SUPPORTS.contains(supId) || supId.endsWith("_stairs") || supId.endsWith("_slab"),
                                s.name + " rot=" + (rot * 90) + ": light lost backing at " + e.getKey());
                    }
                }
            }
        }
    }

    @Test
    void allSixWorldgenStructuresTemplatePoolsBiomeTagsAndLootTablesAreValidMc264() throws IOException {
        for (Map.Entry<String, List<String>> entry : EXPECTED_LANDMARK_BIOMES.entrySet()) {
            String id = entry.getKey();
            List<String> expectedBiomes = entry.getValue();

            // 1. worldgen/structure/<id>.json
            Path structPath = dataRoot.resolve("worldgen/structure/" + id + ".json");
            assertTrue(Files.isRegularFile(structPath), "Missing worldgen/structure JSON: " + structPath);
            JsonObject structJson = parseJsonNoBom(structPath);
            assertEquals("minecraft:jigsaw", structJson.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, structJson.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, structJson.get("start_pool").getAsString());
            assertEquals("WORLD_SURFACE_WG", structJson.get("project_start_to_heightmap").getAsString());
            assertEquals("surface_structures", structJson.get("step").getAsString());
            int startY = structJson.getAsJsonObject("start_height").get("absolute").getAsInt();
            assertTrue(startY <= -3 && startY >= -8, id + ": invalid foundation embed start_height " + startY);
            String adapt = structJson.get("terrain_adaptation").getAsString();
            assertTrue("beard_thin".equals(adapt) || "beard_box".equals(adapt), id + ": bad terrain_adaptation");

            JsonArray spawns = structJson.getAsJsonObject("spawn_overrides")
                    .getAsJsonObject("monster")
                    .getAsJsonArray("spawns");
            assertTrue(spawns.size() >= 3, id + ": expected >=3 monster spawn_overrides");
            for (JsonElement el : spawns) {
                JsonObject sp = el.getAsJsonObject();
                assertTrue(registeredLatexEntities.contains(sp.get("type").getAsString()),
                        id + ": unregistered spawn_override entity " + sp.get("type"));
                assertTrue(sp.has("count") && !sp.has("minCount") && !sp.has("maxCount"),
                        id + ": spawn_overrides must use MC 26.4 'count'");
            }

            // 2. worldgen/template_pool/<id>.json
            Path poolPath = dataRoot.resolve("worldgen/template_pool/" + id + ".json");
            assertTrue(Files.isRegularFile(poolPath), "Missing template_pool JSON: " + poolPath);
            JsonObject poolJson = parseJsonNoBom(poolPath);
            assertEquals("minecraft:empty", poolJson.get("fallback").getAsString());
            JsonArray elements = poolJson.getAsJsonArray("elements");
            assertFalse(elements.isEmpty(), id + ": empty template_pool elements");
            JsonObject elem = elements.get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("minecraft:single_pool_element", elem.get("element_type").getAsString());
            assertEquals("latexcraft:" + id, elem.get("location").getAsString());
            assertEquals("rigid", elem.get("projection").getAsString());

            // 3. tags/worldgen/biome/has_structure/<id>.json
            Path tagPath = dataRoot.resolve("tags/worldgen/biome/has_structure/" + id + ".json");
            assertTrue(Files.isRegularFile(tagPath), "Missing biome has_structure tag: " + tagPath);
            JsonObject tagJson = parseJsonNoBom(tagPath);
            assertFalse(tagJson.get("replace").getAsBoolean(), id + ": biome tag replace must be false");
            List<String> actualBiomes = new ArrayList<>();
            for (JsonElement bEl : tagJson.getAsJsonArray("values")) {
                String b = bEl.getAsString();
                assertTrue(CANONICAL_10_BIOMES.contains(b), id + ": unknown biome in has_structure tag: " + b);
                actualBiomes.add(b);
            }
            assertEquals(expectedBiomes, actualBiomes, id + ": biome list mismatch");

            // 4. loot_table/chests/highlands/<id>.json (MC 26.4 singular 'modifier', zero boss seeds, zero pool dupes)
            Path ltPath = dataRoot.resolve("loot_table/chests/highlands/" + id + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing chest loot table: " + ltPath);
            String ltRaw = readUtf8NoBom(ltPath);
            assertFalse(ltRaw.contains("latex_tree_seeds"), id + ": boss-exclusive latex_tree_seeds leaked into loot");
            assertFalse(ltRaw.contains("\"functions\"") || ltRaw.contains("\"function\""),
                    id + ": legacy 'functions'/'function' detected in MC 26.4 loot table");
            JsonObject ltJson = JsonParser.parseString(ltRaw).getAsJsonObject();
            assertEquals("minecraft:chest", ltJson.get("type").getAsString());
            assertEquals("latexcraft:chests/highlands/" + id, ltJson.get("random_sequence").getAsString());
            JsonArray pools = ltJson.getAsJsonArray("pools");
            assertTrue(pools.size() >= 2, id + ": expected >=2 loot pools");
            for (JsonElement pEl : pools) {
                Set<String> seenItems = new HashSet<>();
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    JsonObject eo = eEl.getAsJsonObject();
                    String itemId = eo.get("name").getAsString();
                    assertTrue(seenItems.add(itemId), id + ": duplicate loot entry in pool: " + itemId);
                    assertTrue(eo.get("weight").getAsInt() > 0, id + ": non-positive weight on " + itemId);
                    if (itemId.startsWith("latexcraft:")) {
                        assertTrue(registeredLatexItems.contains(itemId),
                                id + ": unregistered latexcraft item in loot: " + itemId);
                    } else {
                        assertTrue(VALID_MINECRAFT_ID.matcher(itemId).matches(),
                                id + ": invalid minecraft item in loot: " + itemId);
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers: Pure-Java GZIP NBT Decoder & Rotation Math
    // -------------------------------------------------------------------------

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && (bytes[0] & 0xFF) == 0xEF
                        && (bytes[1] & 0xFF) == 0xBB
                        && (bytes[2] & 0xFF) == 0xBF,
                "UTF-8 BOM prohibited in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }

    private static BlockPosKey rotateHorizontal(BlockPosKey p, int sx, int sz, int steps) {
        int rx = p.x;
        int rz = p.z;
        int csx = sx;
        int csz = sz;
        for (int i = 0; i < (steps & 3); i++) {
            int nx = csz - 1 - rz;
            int nz = rx;
            rx = nx;
            rz = nz;
            int tmp = csx;
            csx = csz;
            csz = tmp;
        }
        return new BlockPosKey(rx, p.y, rz);
    }

    private static PlacedBlock rotatePlacedBlock(PlacedBlock pb, int steps) {
        Map<String, String> props = new HashMap<>(pb.palette.props);
        for (int i = 0; i < (steps & 3); i++) {
            if (props.containsKey("facing")) {
                props.put("facing", switch (props.get("facing")) {
                    case "north" -> "east";
                    case "east" -> "south";
                    case "south" -> "west";
                    case "west" -> "north";
                    default -> props.get("facing");
                });
            }
            if (props.containsKey("axis")) {
                props.put("axis", switch (props.get("axis")) {
                    case "x" -> "z";
                    case "z" -> "x";
                    default -> props.get("axis");
                });
            }
            if (props.containsKey("north") || props.containsKey("south")
                    || props.containsKey("east") || props.containsKey("west")) {
                String n = props.get("north");
                String e = props.get("east");
                String s = props.get("south");
                String w = props.get("west");
                if (n != null) props.put("east", n);
                if (e != null) props.put("south", e);
                if (s != null) props.put("west", s);
                if (w != null) props.put("north", w);
            }
        }
        return new PlacedBlock(new PaletteEntry(pb.palette.name, props), pb.beNbt);
    }

    private static ParsedStructure parseStructureNbt(String name, Path nbtPath) throws IOException {
        byte[] gz = Files.readAllBytes(nbtPath);
        assertTrue(gz.length >= 2 && (gz[0] & 0xFF) == 0x1F && (gz[1] & 0xFF) == 0x8B,
                name + ": NBT must be GZIP compressed");
        try (DataInputStream in = new DataInputStream(
                new BufferedInputStream(new GZIPInputStream(new ByteArrayInputStream(gz))))) {
            byte rootType = in.readByte();
            assertEquals(10, rootType, name + ": root NBT tag must be TAG_Compound");
            in.readUTF();
            Map<String, Object> root = readCompound(in);
            int dv = ((Number) root.get("DataVersion")).intValue();
            @SuppressWarnings("unchecked")
            List<Integer> size = (List<Integer>) root.get("size");
            int sx = size.get(0);
            int sy = size.get(1);
            int sz = size.get(2);

            @SuppressWarnings("unchecked")
            List<Map<String, Object>> rawPalette = (List<Map<String, Object>>) root.get("palette");
            List<PaletteEntry> palette = new ArrayList<>(rawPalette.size());
            for (Map<String, Object> pe : rawPalette) {
                assertTrue(pe.containsKey("id"),
                        name + ": Native MC 26.4 Option A palette entry MUST use lowercase 'id'");
                assertFalse(pe.containsKey("Name") || pe.containsKey("Properties"),
                        name + ": Legacy 'Name'/'Properties' forbidden in MC 26.4 Option A palette");
                String bname = String.valueOf(pe.get("id"));
                Map<String, String> props = new HashMap<>();
                if (pe.containsKey("properties")) {
                    @SuppressWarnings("unchecked")
                    Map<String, Object> rawProps = (Map<String, Object>) pe.get("properties");
                    rawProps.forEach((k, v) -> props.put(k, String.valueOf(v)));
                }
                palette.add(new PaletteEntry(bname, Collections.unmodifiableMap(props)));
            }

            @SuppressWarnings("unchecked")
            List<Map<String, Object>> rawBlocks = (List<Map<String, Object>>) root.get("blocks");
            Map<BlockPosKey, PlacedBlock> grid = new HashMap<>(rawBlocks.size() * 2);
            for (Map<String, Object> b : rawBlocks) {
                @SuppressWarnings("unchecked")
                List<Integer> pos = (List<Integer>) b.get("pos");
                int state = ((Number) b.get("state")).intValue();
                @SuppressWarnings("unchecked")
                Map<String, Object> be = (Map<String, Object>) b.get("nbt");
                grid.put(new BlockPosKey(pos.get(0), pos.get(1), pos.get(2)),
                        new PlacedBlock(palette.get(state), be));
            }
            return new ParsedStructure(name, dv, sx, sy, sz, palette, grid);
        }
    }

    private static Map<String, Object> readCompound(DataInputStream in) throws IOException {
        Map<String, Object> map = new LinkedHashMap<>();
        while (true) {
            byte tag = in.readByte();
            if (tag == 0) {
                break;
            }
            String key = in.readUTF();
            map.put(key, readTagPayload(in, tag));
        }
        return map;
    }

    private static Object readTagPayload(DataInputStream in, byte tag) throws IOException {
        return switch (tag) {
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
                byte elemType = in.readByte();
                int len = in.readInt();
                List<Object> list = new ArrayList<>(len);
                for (int i = 0; i < len; i++) {
                    list.add(readTagPayload(in, elemType));
                }
                yield list;
            }
            case 10 -> readCompound(in);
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
            default -> throw new IOException("Unsupported NBT tag type: " + tag);
        };
    }

    private record BlockPosKey(int x, int y, int z) {}

    private record PaletteEntry(String name, Map<String, String> props) {}

    private record PlacedBlock(PaletteEntry palette, Map<String, Object> beNbt) {}

    private static final class ParsedStructure {
        final String name;
        final int dataVersion;
        final int sx;
        final int sy;
        final int sz;
        final List<PaletteEntry> palette;
        final Map<BlockPosKey, PlacedBlock> grid;

        ParsedStructure(String name, int dataVersion, int sx, int sy, int sz,
                        List<PaletteEntry> palette, Map<BlockPosKey, PlacedBlock> grid) {
            this.name = name;
            this.dataVersion = dataVersion;
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.palette = palette;
            this.grid = grid;
        }

        String blockId(BlockPosKey p) {
            PlacedBlock pb = grid.get(p);
            return pb == null ? "minecraft:air" : pb.palette.name;
        }

        String blockId(int x, int y, int z) {
            return blockId(new BlockPosKey(x, y, z));
        }
    }
}
