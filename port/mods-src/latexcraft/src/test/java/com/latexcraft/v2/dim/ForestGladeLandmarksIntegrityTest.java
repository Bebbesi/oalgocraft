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
 * Standalone pure-Java JUnit 5 integrity suite for the 5 Track-F Forest &amp; Glade Landmarks:
 * {@code velvet_canopy_treehouse}, {@code chrome_arbor_gazebo}, {@code resin_sap_collector_shrine},
 * {@code overgrown_botanical_greenhouse}, and {@code mossy_latex_waystone_arch}.
 */
class ForestGladeLandmarksIntegrityTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> FOREST_LANDMARK_IDS = List.of(
            "velvet_canopy_treehouse",
            "chrome_arbor_gazebo",
            "resin_sap_collector_shrine",
            "overgrown_botanical_greenhouse",
            "mossy_latex_waystone_arch"
    );

    private static final Map<String, List<String>> EXPECTED_BIOMES = Map.of(
            "velvet_canopy_treehouse", List.of("latexcraft:velvet_rubber_forest"),
            "chrome_arbor_gazebo", List.of("latexcraft:metallic_canopy_glades"),
            "resin_sap_collector_shrine", List.of(
                    "latexcraft:velvet_rubber_forest",
                    "latexcraft:metallic_canopy_glades"
            ),
            "overgrown_botanical_greenhouse", List.of(
                    "latexcraft:velvet_rubber_forest",
                    "latexcraft:metallic_canopy_glades"
            ),
            "mossy_latex_waystone_arch", List.of(
                    "latexcraft:velvet_rubber_forest",
                    "latexcraft:metallic_canopy_glades",
                    "latexcraft:amethyst_crystal_savanna"
            )
    );

    private static final Set<String> VALID_TEN_DIMENSION_BIOMES = Set.of(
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
            "latexcraft:latex_tree_seeds",
            "latexcraft:latex_tree_sapling",
            "latexcraft:latex_tree_fruit_block",
            "latexcraft:latex_tank_medium",
            "latexcraft:latex_tank_large",
            "latexcraft:latex_tank_giant"
    );

    private static final Set<String> VALID_LOGS = Set.of(
            "latexcraft:latex_tree_log",
            "latexcraft:chrome_latex_log",
            "latexcraft:crimson_resin_log"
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

    private static final Set<String> VALID_LIQUIDS = Set.of(
            "latexcraft:white_liquid_latex_block",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:liquid_goo_block",
            "minecraft:water"
    );

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "latexcraft:cell_light_strip",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:rubber_steel_grate",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_latex_glass_pane",
            "latexcraft:vulcanized_basalt_wall",
            "latexcraft:hanging_goo_tendril",
            "latexcraft:spiral_latex_vine",
            "latexcraft:resin_lotus",
            "latexcraft:rubber_lily_cluster"
    );

    private static final Map<String, int[]> OPPOSITE_DELTA = Map.of(
            "north", new int[]{0, 0, 1},
            "south", new int[]{0, 0, -1},
            "east", new int[]{-1, 0, 0},
            "west", new int[]{1, 0, 0},
            "up", new int[]{0, -1, 0},
            "down", new int[]{0, 1, 0}
    );

    private static Path assetsRoot;
    private static Path dataRoot;
    private static Set<String> registeredBlocks;
    private static Set<String> registeredItems;
    private static Set<String> registeredEntities;
    private static Map<String, ParsedTemplate> templates;

    @BeforeAll
    static void loadTemplatesAndRegistries() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");

        registeredBlocks = new HashSet<>();
        for (String id : ModIds.BLOCK_IDS) {
            registeredBlocks.add("latexcraft:" + id);
        }
        for (String id : ModIdsV2.BLOCK_IDS) {
            registeredBlocks.add("latexcraft:" + id);
        }
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("blockstates"))) {
            walk.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                registeredBlocks.add("latexcraft:" + fn.substring(0, fn.length() - 5));
            });
        }

        registeredItems = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            walk.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                registeredItems.add("latexcraft:" + fn.substring(0, fn.length() - 5));
            });
        }

        registeredEntities = new HashSet<>();
        for (String id : ModIdsV2.ENTITY_IDS) {
            registeredEntities.add("latexcraft:" + id);
        }

        templates = new LinkedHashMap<>();
        for (String id : FOREST_LANDMARK_IDS) {
            Path nbtPath = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(nbtPath), "Missing structure NBT: " + nbtPath);
            templates.put(id, parseNbt(id, nbtPath));
        }
    }

    @Test
    void allFiveNbtTemplatesDecodeCleanlyWithinBoundsWithValidPalettes() {
        assertEquals(5, templates.size());
        for (ParsedTemplate t : templates.values()) {
            assertEquals(MC_26_4_DATA_VERSION, t.dataVersion, t.id + ": expected MC 26.4 DataVersion 5136");
            assertTrue(t.sx >= 1 && t.sx <= 32, t.id + ": sx out of [1..32]: " + t.sx);
            assertTrue(t.sy >= 1 && t.sy <= 32, t.id + ": sy out of [1..32]: " + t.sy);
            assertTrue(t.sz >= 1 && t.sz <= 32, t.id + ": sz out of [1..32]: " + t.sz);
            assertFalse(t.palette.isEmpty(), t.id + ": empty palette");
            assertFalse(t.grid.isEmpty(), t.id + ": empty blocks");

            for (PaletteEntry pe : t.palette) {
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.name), t.id + ": forbidden block in palette: " + pe.name);
                if ("latexcraft:vulcanized_basalt".equals(pe.name)) {
                    assertTrue(pe.props.isEmpty(), t.id + ": plain vulcanized_basalt must not carry properties: " + pe.props);
                }
                if (pe.name.startsWith("latexcraft:")) {
                    assertTrue(registeredBlocks.contains(pe.name), t.id + ": unregistered latexcraft block: " + pe.name);
                } else {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.name).matches(), t.id + ": invalid vanilla block: " + pe.name);
                }
            }
        }
    }

    @Test
    void zeroFloatingBlocksSolidFoundationSkirtAndValidAttachmentsAcrossFourRotations() {
        for (ParsedTemplate t : templates.values()) {
            // 1. Foundation skirt & 6-neighbor connectivity from y=0
            Set<Pos> nonAir = new HashSet<>();
            ArrayDeque<Pos> q = new ArrayDeque<>();
            Set<Pos> visited = new HashSet<>();
            int y0 = 0;
            int y1 = 0;
            int y2 = 0;
            for (Map.Entry<Pos, PlacedBlock> e : t.grid.entrySet()) {
                String nm = e.getValue().palette.name;
                if ("minecraft:air".equals(nm) || "minecraft:structure_void".equals(nm)) {
                    continue;
                }
                Pos p = e.getKey();
                nonAir.add(p);
                if (p.y == 0) {
                    y0++;
                    visited.add(p);
                    q.add(p);
                } else if (p.y == 1) {
                    y1++;
                } else if (p.y == 2) {
                    y2++;
                }
            }
            int minY0 = Math.max(4, Math.min(t.sx, t.sz));
            assertTrue(y0 >= minY0 && y1 > 0 && y2 > 0,
                    t.id + ": weak foundation skirt (y0=" + y0 + ", y1=" + y1 + ", y2=" + y2 + ")");

            while (!q.isEmpty()) {
                Pos c = q.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    Pos nb = new Pos(c.x + d[0], c.y + d[1], c.z + d[2]);
                    if (nonAir.contains(nb) && visited.add(nb)) {
                        q.add(nb);
                    }
                }
            }
            assertEquals(nonAir.size(), visited.size(),
                    t.id + ": found " + (nonAir.size() - visited.size()) + " floating block(s)");

            // 2. Semantic block checks (lights, taps, shelf fungus, tendrils, leaves, small tanks, stairs, aquatics)
            int lights = 0;
            for (Map.Entry<Pos, PlacedBlock> e : t.grid.entrySet()) {
                Pos p = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().beNbt;

                if ("latexcraft:cell_light_strip".equals(pe.name)) {
                    lights++;
                    int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d, t.id + ": invalid cell_light_strip facing at " + p);
                    String sup = t.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            t.id + ": unbacked cell_light_strip at " + p + " (support=" + sup + ")");
                } else if ("latexcraft:latex_tap".equals(pe.name)) {
                    int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d, t.id + ": invalid latex_tap facing at " + p);
                    String sup = t.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertTrue(VALID_LOGS.contains(sup),
                            t.id + ": latex_tap at " + p + " must attach to a valid log, got " + sup);
                } else if ("latexcraft:bioluminescent_shelf_fungus".equals(pe.name)) {
                    int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d, t.id + ": invalid shelf_fungus facing at " + p);
                    String sup = t.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup),
                            t.id + ": unbacked bioluminescent_shelf_fungus at " + p + " (support=" + sup + ")");
                } else if ("latexcraft:hanging_goo_tendril".equals(pe.name)) {
                    assertFalse("minecraft:air".equals(t.blockId(p.x, p.y + 1, p.z)),
                            t.id + ": floating hanging_goo_tendril at " + p);
                    String expectedTip = "latexcraft:hanging_goo_tendril".equals(t.blockId(p.x, p.y - 1, p.z)) ? "false" : "true";
                    assertEquals(expectedTip, pe.props.get("tip"), t.id + ": wrong tendril tip at " + p);
                } else if (pe.name.endsWith("_leaves")) {
                    assertEquals("true", pe.props.get("persistent"),
                            t.id + ": leaves at " + p + " must set persistent=true");
                } else if ("latexcraft:resin_lotus".equals(pe.name) || "latexcraft:rubber_lily_cluster".equals(pe.name)) {
                    assertTrue(VALID_LIQUIDS.contains(t.blockId(p.x, p.y - 1, p.z)),
                            t.id + ": aquatic flora " + pe.name + " at " + p + " not over liquid");
                } else if ("latexcraft:velvet_rubber_blossom".equals(pe.name)
                        || "latexcraft:chrome_orchid".equals(pe.name)
                        || "latexcraft:luminous_goo_bell".equals(pe.name)
                        || "latexcraft:latex_pitcher_plant".equals(pe.name)
                        || "latexcraft:rose_crystal_spire".equals(pe.name)
                        || "latexcraft:obsidian_latex_crystal".equals(pe.name)) {
                    assertTrue(VALID_SOILS.contains(t.blockId(p.x, p.y - 1, p.z)),
                            t.id + ": plant/crystal " + pe.name + " at " + p + " on invalid soil " + t.blockId(p.x, p.y - 1, p.z));
                } else if ("latexcraft:latex_tank_small".equals(pe.name)) {
                    assertNotNull(be, t.id + ": latex_tank_small missing BE NBT at " + p);
                    assertEquals("latexcraft:latex_tank_be", be.get("id"));
                    assertEquals((byte) 1, be.get("Assembled"));
                    assertEquals(0, be.get("MasterOffsetX"));
                    assertEquals(0, be.get("MasterOffsetZ"));
                } else if (pe.name.endsWith("_stairs") && "bottom".equals(pe.props.get("half"))) {
                    for (int dy = 1; dy <= 2; dy++) {
                        String above = t.blockId(p.x, p.y + dy, p.z);
                        assertTrue("minecraft:air".equals(above) || "latexcraft:cell_light_strip".equals(above),
                                t.id + ": bottom stair headroom blocked at " + p + " y+" + dy + " by " + above);
                    }
                }
            }
            assertTrue(lights >= 6, t.id + ": expected >=6 cell_light_strip lights, got " + lights);

            // 3. 4-rotation (0/90/180/270 deg CW) coordinate uniqueness & light-backing invariance
            for (int rot = 0; rot < 4; rot++) {
                int rsx = (rot % 2 == 0) ? t.sx : t.sz;
                int rsz = (rot % 2 == 0) ? t.sz : t.sx;
                Map<Pos, PlacedBlock> rotGrid = new HashMap<>(t.grid.size() * 2);
                for (Map.Entry<Pos, PlacedBlock> e : t.grid.entrySet()) {
                    Pos rp = rotatePos(e.getKey(), t.sx, t.sz, rot);
                    assertTrue(rp.x >= 0 && rp.x < rsx && rp.y >= 0 && rp.y < t.sy && rp.z >= 0 && rp.z < rsz);
                    assertEquals(null, rotGrid.put(rp, rotateBlock(e.getValue(), rot)),
                            t.id + " rot=" + (rot * 90) + ": collision at " + rp);
                }
                for (Map.Entry<Pos, PlacedBlock> e : rotGrid.entrySet()) {
                    PaletteEntry pe = e.getValue().palette;
                    if ("latexcraft:cell_light_strip".equals(pe.name)) {
                        int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                        PlacedBlock sup = rotGrid.get(new Pos(e.getKey().x + d[0], e.getKey().y + d[1], e.getKey().z + d[2]));
                        String supId = sup == null ? "minecraft:air" : sup.palette.name;
                        assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(supId) || supId.endsWith("_stairs"),
                                t.id + " rot=" + (rot * 90) + ": light lost support at " + e.getKey());
                    }
                }
            }
        }
    }

    @Test
    void structureTemplatePoolBiomeTagAndLootTableChainIsValidMc264() throws IOException {
        for (String id : FOREST_LANDMARK_IDS) {
            // 1. worldgen/structure/<id>.json
            JsonObject structJson = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            assertEquals("minecraft:jigsaw", structJson.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, structJson.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, structJson.get("start_pool").getAsString());
            assertEquals("surface_structures", structJson.get("step").getAsString());
            assertEquals("WORLD_SURFACE_WG", structJson.get("project_start_to_heightmap").getAsString());
            assertTrue(structJson.getAsJsonObject("start_height").get("absolute").getAsInt() <= -4);
            String adapt = structJson.get("terrain_adaptation").getAsString();
            assertTrue("beard_thin".equals(adapt) || "beard_box".equals(adapt));

            JsonArray spawns = structJson.getAsJsonObject("spawn_overrides")
                    .getAsJsonObject("monster")
                    .getAsJsonArray("spawns");
            assertTrue(spawns.size() >= 3, id + ": expected >=3 spawn_overrides");
            for (JsonElement el : spawns) {
                JsonObject sp = el.getAsJsonObject();
                assertTrue(registeredEntities.contains(sp.get("type").getAsString()),
                        id + ": unknown entity in spawn_overrides: " + sp.get("type"));
                assertTrue(sp.has("count"), id + ": missing MC 26.4 count");
                assertFalse(sp.has("minCount") || sp.has("maxCount"), id + ": legacy minCount/maxCount forbidden");
            }

            // 2. tags/worldgen/biome/has_structure/<id>.json
            JsonObject tagJson = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/has_structure/" + id + ".json"));
            assertFalse(tagJson.get("replace").getAsBoolean());
            List<String> actualBiomes = new ArrayList<>();
            for (JsonElement el : tagJson.getAsJsonArray("values")) {
                String b = el.getAsString();
                assertTrue(VALID_TEN_DIMENSION_BIOMES.contains(b), id + ": invalid biome in tag: " + b);
                actualBiomes.add(b);
            }
            assertEquals(EXPECTED_BIOMES.get(id), actualBiomes, id + ": biome tag mismatch");

            // 3. worldgen/template_pool/<id>.json
            JsonObject poolJson = parseJsonNoBom(dataRoot.resolve("worldgen/template_pool/" + id + ".json"));
            JsonArray elements = poolJson.getAsJsonArray("elements");
            assertFalse(elements.isEmpty());
            JsonObject elem = elements.get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("minecraft:single_pool_element", elem.get("element_type").getAsString());
            assertEquals("latexcraft:" + id, elem.get("location").getAsString());
            assertEquals("rigid", elem.get("projection").getAsString());

            // 4. Chests inside NBT -> loot_table/chests/<id>.json
            ParsedTemplate t = templates.get(id);
            int chests = 0;
            for (Map.Entry<Pos, PlacedBlock> e : t.grid.entrySet()) {
                if ("minecraft:chest".equals(e.getValue().palette.name)) {
                    chests++;
                    Pos p = e.getKey();
                    String above = t.blockId(p.x, p.y + 1, p.z);
                    assertTrue("minecraft:air".equals(above) || above.endsWith("_slab") || above.contains("glass"),
                            id + ": chest blocked from above at " + p + " by " + above);
                    assertNotNull(e.getValue().beNbt);
                    assertEquals("latexcraft:chests/" + id, e.getValue().beNbt.get("LootTable"));
                }
            }
            assertTrue(chests >= 2, id + ": expected >=2 loot chests, got " + chests);

            Path ltPath = dataRoot.resolve("loot_table/chests/" + id + ".json");
            String rawLt = readUtf8NoBom(ltPath);
            assertFalse(rawLt.contains("latex_tree_seeds"), id + ": boss-exclusive latex_tree_seeds leaked");
            assertFalse(rawLt.contains("\"functions\"") || rawLt.contains("\"function\""),
                    id + ": legacy 'functions' detected in MC 26.4 loot table");
            JsonObject ltObj = JsonParser.parseString(rawLt).getAsJsonObject();
            assertEquals("minecraft:chest", ltObj.get("type").getAsString());
            assertEquals("latexcraft:chests/" + id, ltObj.get("random_sequence").getAsString());
            JsonArray pools = ltObj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 2);
            for (JsonElement pEl : pools) {
                Set<String> seen = new HashSet<>();
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemId = eEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(seen.add(itemId), id + ": duplicate item in loot pool: " + itemId);
                    if (itemId.startsWith("latexcraft:")) {
                        assertTrue(registeredItems.contains(itemId), id + ": unregistered loot item: " + itemId);
                    } else {
                        assertTrue(VALID_MINECRAFT_ID.matcher(itemId).matches(), id + ": invalid vanilla item: " + itemId);
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Rotation & IO Helpers
    // -------------------------------------------------------------------------

    private static Pos rotatePos(Pos p, int sx, int sz, int rotSteps) {
        return switch (rotSteps & 3) {
            case 0 -> p;
            case 1 -> new Pos(sz - 1 - p.z, p.y, p.x);
            case 2 -> new Pos(sx - 1 - p.x, p.y, sz - 1 - p.z);
            case 3 -> new Pos(p.z, p.y, sx - 1 - p.x);
            default -> throw new IllegalStateException();
        };
    }

    private static PlacedBlock rotateBlock(PlacedBlock pb, int rotSteps) {
        if ((rotSteps & 3) == 0 || pb.palette.props.isEmpty()) {
            return pb;
        }
        Map<String, String> out = new LinkedHashMap<>(pb.palette.props);
        if (out.containsKey("facing")) {
            out.put("facing", rotateDir(out.get("facing"), rotSteps));
        }
        if (out.containsKey("axis") && (rotSteps & 1) == 1) {
            String ax = out.get("axis");
            if ("x".equals(ax)) {
                out.put("axis", "z");
            } else if ("z".equals(ax)) {
                out.put("axis", "x");
            }
        }
        return new PlacedBlock(new PaletteEntry(pb.palette.name, out), pb.beNbt);
    }

    private static String rotateDir(String dir, int steps) {
        List<String> ring = List.of("north", "east", "south", "west");
        int idx = ring.indexOf(dir);
        if (idx < 0) {
            return dir;
        }
        return ring.get((idx + steps) & 3);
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

    // -------------------------------------------------------------------------
    // Minimal Pure-Java GZIP Big-Endian NBT Parser
    // -------------------------------------------------------------------------

    private record Pos(int x, int y, int z) {}

    private record PaletteEntry(String name, Map<String, String> props) {}

    private record PlacedBlock(PaletteEntry palette, Map<String, Object> beNbt) {}

    private static final class ParsedTemplate {
        final String id;
        final int dataVersion;
        final int sx;
        final int sy;
        final int sz;
        final List<PaletteEntry> palette;
        final Map<Pos, PlacedBlock> grid;

        ParsedTemplate(String id, int dv, int sx, int sy, int sz, List<PaletteEntry> palette, Map<Pos, PlacedBlock> grid) {
            this.id = id;
            this.dataVersion = dv;
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.palette = palette;
            this.grid = grid;
        }

        String blockId(int x, int y, int z) {
            PlacedBlock b = grid.get(new Pos(x, y, z));
            return b == null ? "minecraft:air" : b.palette.name;
        }
    }

    @SuppressWarnings("unchecked")
    private static ParsedTemplate parseNbt(String id, Path path) throws IOException {
        byte[] gz = Files.readAllBytes(path);
        assertTrue(gz.length > 64 && gz[0] == (byte) 0x1F && gz[1] == (byte) 0x8B, id + ": not GZIP");
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(new GZIPInputStream(new ByteArrayInputStream(gz))))) {
            assertEquals(10, in.readUnsignedByte(), id + ": root must be TAG_Compound");
            in.readUTF();
            root = readCompound(in);
        }
        int dv = ((Number) root.get("DataVersion")).intValue();
        List<Number> size = (List<Number>) root.get("size");
        int sx = size.get(0).intValue();
        int sy = size.get(1).intValue();
        int sz = size.get(2).intValue();

        List<PaletteEntry> palette = new ArrayList<>();
        for (Map<String, Object> pe : (List<Map<String, Object>>) root.get("palette")) {
            assertFalse(pe.containsKey("Name"), id + ": legacy palette key 'Name' forbidden in Native MC 26.4 Option A");
            assertFalse(pe.containsKey("Properties"), id + ": legacy palette key 'Properties' forbidden in Native MC 26.4 Option A");
            assertTrue(pe.get("id") instanceof String, id + ": missing lowercase 'id' string in Native MC 26.4 palette");
            String name = (String) pe.get("id");
            assertFalse(name.isBlank(), id + ": blank palette 'id'");
            Map<String, String> props = new LinkedHashMap<>();
            if (pe.get("properties") instanceof Map<?, ?> rawProps) {
                for (Map.Entry<?, ?> entry : rawProps.entrySet()) {
                    props.put(String.valueOf(entry.getKey()), String.valueOf(entry.getValue()));
                }
            }
            palette.add(new PaletteEntry(name, Collections.unmodifiableMap(props)));
        }

        Map<Pos, PlacedBlock> grid = new HashMap<>();
        for (Map<String, Object> b : (List<Map<String, Object>>) root.get("blocks")) {
            List<Number> bp = (List<Number>) b.get("pos");
            Pos pos = new Pos(bp.get(0).intValue(), bp.get(1).intValue(), bp.get(2).intValue());
            assertTrue(pos.x >= 0 && pos.x < sx && pos.y >= 0 && pos.y < sy && pos.z >= 0 && pos.z < sz,
                    id + ": out of bounds pos " + pos);
            int stateIdx = ((Number) b.get("state")).intValue();
            Map<String, Object> beNbt = (Map<String, Object>) b.get("nbt");
            PlacedBlock prev = grid.put(pos, new PlacedBlock(palette.get(stateIdx), beNbt));
            assertEquals(null, prev, id + ": duplicate block coordinate " + pos);
        }
        return new ParsedTemplate(id, dv, sx, sy, sz, palette, grid);
    }

    private static Map<String, Object> readCompound(DataInputStream in) throws IOException {
        Map<String, Object> map = new LinkedHashMap<>();
        while (true) {
            int type = in.readUnsignedByte();
            if (type == 0) {
                return map;
            }
            String key = in.readUTF();
            map.put(key, readPayload(in, type));
        }
    }

    private static Object readPayload(DataInputStream in, int type) throws IOException {
        return switch (type) {
            case 1 -> in.readByte();
            case 2 -> in.readShort();
            case 3 -> in.readInt();
            case 4 -> in.readLong();
            case 5 -> in.readFloat();
            case 6 -> in.readDouble();
            case 7 -> {
                byte[] a = new byte[in.readInt()];
                in.readFully(a);
                yield a;
            }
            case 8 -> in.readUTF();
            case 9 -> {
                int elemType = in.readUnsignedByte();
                int len = in.readInt();
                List<Object> list = new ArrayList<>(len);
                for (int i = 0; i < len; i++) {
                    list.add(readPayload(in, elemType));
                }
                yield list;
            }
            case 10 -> readCompound(in);
            case 11 -> {
                int n = in.readInt();
                int[] a = new int[n];
                for (int i = 0; i < n; i++) {
                    a[i] = in.readInt();
                }
                yield a;
            }
            case 12 -> {
                int n = in.readInt();
                long[] a = new long[n];
                for (int i = 0; i < n; i++) {
                    a[i] = in.readLong();
                }
                yield a;
            }
            default -> throw new IOException("Unknown NBT tag type: " + type);
        };
    }
}
