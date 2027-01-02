package com.latexcraft.v2;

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
 * Standalone MC 26.4 verification suite for Track M (v1.0.62) Grand Dimension Sanctuaries &amp; Temples:
 * <ol>
 *   <li>{@code velvet_moonlight_pagoda} (23x31x23)</li>
 *   <li>{@code chrome_clockwork_belltower} (21x32x21)</li>
 *   <li>{@code crimson_rose_basilica_ruin} (2-piece Jigsaw gothic ruin, 41x26x23 assembled)</li>
 *   <li>{@code amethyst_astral_orrery} (25x28x25)</li>
 * </ol>
 */
class V62SanctuariesStructuresTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> STRUCTURE_IDS = List.of(
            "velvet_moonlight_pagoda",
            "chrome_clockwork_belltower",
            "crimson_rose_basilica_ruin",
            "amethyst_astral_orrery"
    );

    private static final List<String> ALL_NBT_REL_PATHS = List.of(
            "velvet_moonlight_pagoda",
            "chrome_clockwork_belltower",
            "crimson_rose_basilica_ruin/sanctuary_nave",
            "crimson_rose_basilica_ruin/shattered_chancel",
            "amethyst_astral_orrery"
    );

    private static final Map<String, Set<String>> EXPECTED_BIOMES = Map.of(
            "velvet_moonlight_pagoda", Set.of("latexcraft:velvet_rubber_forest", "latexcraft:metallic_canopy_glades"),
            "chrome_clockwork_belltower", Set.of("latexcraft:metallic_canopy_glades", "latexcraft:containment_citadel_grounds"),
            "crimson_rose_basilica_ruin", Set.of("latexcraft:crimson_resin_grottos", "latexcraft:obsidian_spire_highlands"),
            "amethyst_astral_orrery", Set.of("latexcraft:amethyst_crystal_savanna", "latexcraft:bioluminescent_abyss_canyon")
    );

    private static final Map<String, String> EXPECTED_TEMPLATE_POOLS = Map.of(
            "velvet_moonlight_pagoda", "latexcraft:velvet_moonlight_pagoda",
            "chrome_clockwork_belltower", "latexcraft:chrome_clockwork_belltower",
            "crimson_rose_basilica_ruin/nave", "latexcraft:crimson_rose_basilica_ruin/sanctuary_nave",
            "crimson_rose_basilica_ruin/chancel", "latexcraft:crimson_rose_basilica_ruin/shattered_chancel",
            "amethyst_astral_orrery", "latexcraft:amethyst_astral_orrery"
    );

    private static final Set<String> VALID_TANK_LIQUIDS = Set.of("empty", "black_latex", "white_latex", "goo");

    private static final Set<String> FORBIDDEN_BLOCKS = Set.of(
            "latexcraft:latex_tank_medium",
            "latexcraft:latex_tank_large",
            "latexcraft:latex_tank_giant",
            "latexcraft:latex_tree_seeds",
            "latexcraft:latex_tree_sapling",
            "latexcraft:latex_tree_fruit_block",
            "minecraft:chain"
    );

    private static final Set<String> LIQUID_BLOCKS = Set.of(
            "latexcraft:liquid_goo_block",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block"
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
            "latexcraft:bioluminescent_shelf_fungus",
            "latexcraft:hanging_goo_tendril",
            "latexcraft:resin_lotus",
            "latexcraft:rubber_lily_cluster",
            "latexcraft:floating_lotus_lantern",
            "latexcraft:steel_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_latex_glass_pane",
            "latexcraft:rose_stained_glass_window",
            "latexcraft:violet_stained_glass_window",
            "minecraft:iron_chain",
            "minecraft:soul_lantern",
            "minecraft:ladder"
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
    private static Set<String> registeredLatexBlocks;
    private static Set<String> registeredLatexItems;
    private static Set<String> registeredLatexEntities;
    private static Map<String, ParsedPiece> pieces;

    @BeforeAll
    static void loadAssetsAndRegistries() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");

        registeredLatexBlocks = new HashSet<>();
        for (String id : ModIds.BLOCK_IDS) {
            registeredLatexBlocks.add("latexcraft:" + id);
        }
        registeredLatexBlocks.add("latexcraft:" + ModIds.LIQUID_LATEX_BLOCK);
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
        for (String id : ModIds.ENTITY_IDS) {
            registeredLatexEntities.add("latexcraft:" + id);
        }
        for (String id : ModIdsV2.ENTITY_IDS) {
            registeredLatexEntities.add("latexcraft:" + id);
        }

        pieces = new LinkedHashMap<>();
        for (String rel : ALL_NBT_REL_PATHS) {
            Path p = dataRoot.resolve("structure/" + rel + ".nbt");
            assertTrue(Files.isRegularFile(p), "Missing NBT template: " + p);
            pieces.put(rel, parsePieceNbt(rel, p));
        }
    }

    // -------------------------------------------------------------------------
    // 1. Native MC 26.4 Option A Format (DataVersion=5136, lowercase id/properties)
    // -------------------------------------------------------------------------

    @Test
    void allFiveNbtTemplatesUseNativeMc264FormatWithin32CubeAndValidRegisteredPalette() {
        assertEquals(5, pieces.size());

        for (ParsedPiece p : pieces.values()) {
            assertEquals(MC_26_4_DATA_VERSION, p.dataVersion, p.name + ": must use DataVersion 5136");
            assertTrue(p.sx > 0 && p.sx <= 32 && p.sy > 0 && p.sy <= 32 && p.sz > 0 && p.sz <= 32,
                    p.name + ": piece exceeds 32x32x32: " + p.sx + "x" + p.sy + "x" + p.sz);
            assertFalse(p.palette.isEmpty());
            assertFalse(p.grid.isEmpty());

            for (int i = 0; i < p.palette.size(); i++) {
                PaletteEntry pe = p.palette.get(i);
                assertFalse(pe.hadLegacyName, p.name + " palette[" + i + "]: legacy 'Name' forbidden");
                assertFalse(pe.hadLegacyProps, p.name + " palette[" + i + "]: legacy 'Properties' forbidden");
                assertNotNull(pe.id, p.name + " palette[" + i + "]: missing lowercase 'id'");
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.id), p.name + ": forbidden block " + pe.id);
                assertFalse("latexcraft:vulcanized_basalt".equals(pe.id) && pe.props.containsKey("axis"),
                        p.name + ": plain vulcanized_basalt must never carry 'axis'");

                if ("latexcraft:latex_tank_small".equals(pe.id)) {
                    assertTrue(VALID_TANK_LIQUIDS.contains(pe.props.get("liquid")),
                            p.name + ": invalid tank liquid " + pe.props.get("liquid"));
                }
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredLatexBlocks.contains(pe.id),
                            p.name + ": unregistered block ID " + pe.id);
                } else if (pe.id.startsWith("minecraft:")) {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.id).matches());
                } else {
                    throw new AssertionError(p.name + ": unexpected namespace " + pe.id);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 2. Zero Floating Blocks, Solid Foundations, Liquids, Spawners & Fixtures
    // -------------------------------------------------------------------------

    @Test
    void allFiveTemplatesHaveZeroFloatingBlocksSolidFoundationsAndValidFixtures() {
        int totalChests = 0;
        int totalSpawners = 0;
        int totalSmallTanks = 0;

        for (ParsedPiece p : pieces.values()) {
            Set<BlockPosKey> nonAir = new HashSet<>();
            ArrayDeque<BlockPosKey> q = new ArrayDeque<>();
            Set<BlockPosKey> vis = new HashSet<>();
            for (Map.Entry<BlockPosKey, PlacedBlock> e : p.grid.entrySet()) {
                if (!"minecraft:air".equals(e.getValue().palette.id)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        vis.add(e.getKey());
                        q.add(e.getKey());
                    }
                }
            }
            assertTrue(vis.size() >= Math.min(p.sx, p.sz) * 4, p.name + ": weak y=0 skirt");
            while (!q.isEmpty()) {
                BlockPosKey c = q.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    BlockPosKey nb = new BlockPosKey(c.x + d[0], c.y + d[1], c.z + d[2]);
                    if (nonAir.contains(nb) && vis.add(nb)) {
                        q.add(nb);
                    }
                }
            }
            assertEquals(nonAir.size(), vis.size(),
                    p.name + ": found " + (nonAir.size() - vis.size()) + " floating block(s)");

            for (Map.Entry<BlockPosKey, PlacedBlock> e : p.grid.entrySet()) {
                BlockPosKey pos = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().beNbt;

                if (BAR_BLOCKS.contains(pe.id)) {
                    boolean conn = "true".equals(pe.props.get("north"))
                            || "true".equals(pe.props.get("south"))
                            || "true".equals(pe.props.get("east"))
                            || "true".equals(pe.props.get("west"));
                    assertTrue(conn, p.name + ": isolated bar/railing at " + pos);
                } else if ("latexcraft:cell_light_strip".equals(pe.id)
                        || "latexcraft:bioluminescent_shelf_fungus".equals(pe.id)
                        || "minecraft:ladder".equals(pe.id)) {
                    int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d);
                    String sup = p.blockId(pos.x + d[0], pos.y + d[1], pos.z + d[2]);
                    assertFalse(NON_SOLID_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            p.name + ": weakly backed " + pe.id + " at " + pos + " (" + sup + ")");
                } else if ("latexcraft:resin_lotus".equals(pe.id)
                        || "latexcraft:rubber_lily_cluster".equals(pe.id)
                        || "latexcraft:floating_lotus_lantern".equals(pe.id)) {
                    assertTrue(LIQUID_BLOCKS.contains(p.blockId(pos.x, pos.y - 1, pos.z)),
                            p.name + ": " + pe.id + " not floating on liquid at " + pos);
                } else if ("latexcraft:weeping_crystal_curtain".equals(pe.id)) {
                    String ab = p.blockId(pos.x, pos.y + 1, pos.z);
                    assertTrue("latexcraft:weeping_crystal_curtain".equals(ab) || !NON_SOLID_SUPPORTS.contains(ab),
                            p.name + ": unsupported weeping_crystal_curtain at " + pos);
                } else if (LIQUID_BLOCKS.contains(pe.id)) {
                    assertFalse("minecraft:air".equals(p.blockId(pos.x, pos.y - 1, pos.z)));
                    for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                        assertFalse("minecraft:air".equals(p.blockId(pos.x + d[0], pos.y, pos.z + d[1])),
                                p.name + ": liquid spill at " + pos);
                    }
                } else if ("minecraft:chest".equals(pe.id)) {
                    totalChests++;
                    assertEquals("minecraft:air", p.blockId(pos.x, pos.y + 1, pos.z));
                    assertNotNull(be);
                    assertEquals("minecraft:chest", be.get("id"));
                    assertTrue(String.valueOf(be.get("LootTable")).startsWith("latexcraft:chests/v62/"));
                } else if ("minecraft:spawner".equals(pe.id)) {
                    totalSpawners++;
                    assertNotNull(be);
                    assertEquals("minecraft:mob_spawner", be.get("id"));
                    int sc = ((Number) be.get("SpawnCount")).intValue();
                    int mn = ((Number) be.get("MaxNearbyEntities")).intValue();
                    int md = ((Number) be.get("MinSpawnDelay")).intValue();
                    assertTrue(sc >= 1 && sc <= 2 && mn >= 1 && mn <= 4 && md >= 200);
                    @SuppressWarnings("unchecked")
                    Map<String, Object> sd = (Map<String, Object>) be.get("SpawnData");
                    @SuppressWarnings("unchecked")
                    Map<String, Object> ent = (Map<String, Object>) sd.get("entity");
                    assertTrue(registeredLatexEntities.contains(String.valueOf(ent.get("id"))));
                } else if ("latexcraft:latex_tank_small".equals(pe.id)) {
                    assertNotNull(be);
                    assertEquals("latexcraft:latex_tank_be", be.get("id"));
                    assertEquals((byte) 1, be.get("Assembled"));
                    assertEquals(0, be.get("MasterOffsetX"));
                    assertEquals(0, be.get("MasterOffsetZ"));
                    assertTrue(VALID_TANK_LIQUIDS.contains(String.valueOf(be.get("LiquidType"))));
                    if ("bottom".equals(pe.props.get("part"))) {
                        totalSmallTanks++;
                        PlacedBlock top = p.grid.get(new BlockPosKey(pos.x, pos.y + 1, pos.z));
                        assertNotNull(top);
                        assertEquals("latexcraft:latex_tank_small", top.palette.id);
                    }
                }
            }
        }

        assertEquals(14, totalChests, "Expected 14 reachable chests across all 4 sanctuaries");
        assertEquals(4, totalSpawners, "Expected 4 TPS-capped spawners (1 per sanctuary)");
        assertTrue(totalSmallTanks >= 3);
    }

    // -------------------------------------------------------------------------
    // 3. Assembled Jigsaw Disjointness, 4-Rotation Safety & 3D Walkability BFS
    // -------------------------------------------------------------------------

    @Test
    void allFourSanctuariesAreDisjointWalkableAndFourRotationInvariant() {
        verifyAssembled("velvet_moonlight_pagoda", Map.of("velvet_moonlight_pagoda", new int[]{0, 0, 0}), new BlockPosKey(11, 5, 21), 23, 23, 4);
        verifyAssembled("chrome_clockwork_belltower", Map.of("chrome_clockwork_belltower", new int[]{0, 0, 0}), new BlockPosKey(10, 5, 19), 21, 21, 3);
        verifyAssembled(
                "crimson_rose_basilica_ruin",
                Map.of(
                        "crimson_rose_basilica_ruin/sanctuary_nave", new int[]{0, 0, 0},
                        "crimson_rose_basilica_ruin/shattered_chancel", new int[]{23, 0, 1}
                ),
                new BlockPosKey(2, 6, 11),
                41, 23, 4
        );
        verifyAssembled("amethyst_astral_orrery", Map.of("amethyst_astral_orrery", new int[]{0, 0, 0}), new BlockPosKey(12, 6, 23), 25, 25, 3);

        for (ParsedPiece p : pieces.values()) {
            for (int rot = 0; rot < 4; rot++) {
                int rsx = (rot % 2 == 0) ? p.sx : p.sz;
                int rsz = (rot % 2 == 0) ? p.sz : p.sx;
                Set<BlockPosKey> seen = new HashSet<>(p.grid.size() * 2);
                for (BlockPosKey pos : p.grid.keySet()) {
                    BlockPosKey rp = rotateHorizontal(pos, p.sx, p.sz, rot);
                    assertTrue(rp.x >= 0 && rp.x < rsx && rp.y >= 0 && rp.y < p.sy && rp.z >= 0 && rp.z < rsz);
                    assertTrue(seen.add(rp));
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 4. Worldgen Structure, Template Pools, Biome Tags (`replace: false`) & v62 Loot
    // -------------------------------------------------------------------------

    @Test
    void worldgenStructuresTemplatePoolsReplaceFalseBiomeTagsAndV62LootTablesAreValidMc264() throws IOException {
        for (String id : STRUCTURE_IDS) {
            JsonObject sj = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            assertEquals("minecraft:jigsaw", sj.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, sj.get("biomes").getAsString());
            assertEquals("WORLD_SURFACE_WG", sj.get("project_start_to_heightmap").getAsString());
            assertEquals("ignore_waterlogging", sj.get("liquid_settings").getAsString());
            assertEquals("surface_structures", sj.get("step").getAsString());
            assertTrue(sj.getAsJsonObject("start_height").get("absolute").getAsInt() <= -4);

            String startPool = sj.get("start_pool").getAsString();
            assertTrue(startPool.startsWith("latexcraft:"));
            String poolRel = startPool.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(dataRoot.resolve("worldgen/template_pool/" + poolRel + ".json")));

            JsonArray spawns = sj.getAsJsonObject("spawn_overrides").getAsJsonObject("monster").getAsJsonArray("spawns");
            assertTrue(spawns.size() >= 3);
            for (JsonElement el : spawns) {
                JsonObject sp = el.getAsJsonObject();
                assertTrue(registeredLatexEntities.contains(sp.get("type").getAsString()));
                assertTrue(sp.has("count"));
                assertFalse(sp.has("minCount") || sp.has("maxCount"));
            }

            // Strictly verify `"replace": false` on every v62 has_structure biome tag!
            JsonObject tag = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/has_structure/" + id + ".json"));
            assertTrue(tag.has("replace"), id + ": biome tag must declare 'replace': false");
            assertFalse(tag.get("replace").getAsBoolean(), id + ": biome tag 'replace' must be false");
            Set<String> actualBiomes = new HashSet<>();
            for (JsonElement bEl : tag.getAsJsonArray("values")) {
                actualBiomes.add(bEl.getAsString());
            }
            com.latexcraft.v3.V3TestRegistrySupport.assertValidExpandedBiomeTag(
                    EXPECTED_BIOMES.get(id), actualBiomes, dataRoot, id);

            Path ltPath = dataRoot.resolve("loot_table/chests/v62/" + id + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing v62 loot table: " + ltPath);
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("latex_tree_seeds"));
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""));
            JsonObject ltObj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:chest", ltObj.get("type").getAsString());
            assertEquals("latexcraft:chests/v62/" + id, ltObj.get("random_sequence").getAsString());
            for (JsonElement poolEl : ltObj.getAsJsonArray("pools")) {
                Set<String> seenItems = new HashSet<>();
                for (JsonElement entEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                    JsonObject ent = entEl.getAsJsonObject();
                    String itemId = ent.get("name").getAsString();
                    assertTrue(seenItems.add(itemId), id + ": duplicate loot item " + itemId);
                    assertTrue(ent.get("weight").getAsInt() > 0);
                    if (itemId.startsWith("latexcraft:")) {
                        assertTrue(registeredLatexItems.contains(itemId), id + ": unregistered loot item " + itemId);
                    } else {
                        assertTrue(VALID_MINECRAFT_ID.matcher(itemId).matches());
                    }
                }
            }
        }

        for (Map.Entry<String, String> pe : EXPECTED_TEMPLATE_POOLS.entrySet()) {
            JsonObject pj = parseJsonNoBom(dataRoot.resolve("worldgen/template_pool/" + pe.getKey() + ".json"));
            assertEquals("minecraft:empty", pj.get("fallback").getAsString());
            String loc = pj.getAsJsonArray("elements").get(0).getAsJsonObject()
                    .getAsJsonObject("element").get("location").getAsString();
            assertEquals(pe.getValue(), loc);
            assertTrue(pieces.containsKey(loc.substring("latexcraft:".length())));
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static void verifyAssembled(
            String title,
            Map<String, int[]> offsets,
            BlockPosKey start,
            int expectedSpanX,
            int expectedSpanZ,
            int expectedChests
    ) {
        List<String> keys = new ArrayList<>(offsets.keySet());
        for (int i = 0; i < keys.size(); i++) {
            for (int j = i + 1; j < keys.size(); j++) {
                ParsedPiece a = pieces.get(keys.get(i));
                ParsedPiece b = pieces.get(keys.get(j));
                int[] oa = offsets.get(keys.get(i));
                int[] ob = offsets.get(keys.get(j));
                boolean ov = oa[0] <= ob[0] + b.sx - 1 && oa[0] + a.sx - 1 >= ob[0]
                        && oa[1] <= ob[1] + b.sy - 1 && oa[1] + a.sy - 1 >= ob[1]
                        && oa[2] <= ob[2] + b.sz - 1 && oa[2] + a.sz - 1 >= ob[2];
                assertFalse(ov, title + ": bounding-box overlap");
            }
        }

        Map<BlockPosKey, String> world = new HashMap<>(20000);
        List<BlockPosKey> chests = new ArrayList<>();
        int minX = Integer.MAX_VALUE;
        int maxX = Integer.MIN_VALUE;
        int minZ = Integer.MAX_VALUE;
        int maxZ = Integer.MIN_VALUE;

        for (Map.Entry<String, int[]> oe : offsets.entrySet()) {
            ParsedPiece p = pieces.get(oe.getKey());
            int[] o = oe.getValue();
            for (Map.Entry<BlockPosKey, PlacedBlock> be : p.grid.entrySet()) {
                BlockPosKey lp = be.getKey();
                PlacedBlock pb = be.getValue();
                String bid = "minecraft:jigsaw".equals(pb.palette.id)
                        ? String.valueOf(pb.beNbt.get("final_state"))
                        : pb.palette.id;
                BlockPosKey wp = new BlockPosKey(o[0] + lp.x, o[1] + lp.y, o[2] + lp.z);
                assertNull(world.put(wp, bid));
                if (!"minecraft:air".equals(bid)) {
                    minX = Math.min(minX, wp.x);
                    maxX = Math.max(maxX, wp.x);
                    minZ = Math.min(minZ, wp.z);
                    maxZ = Math.max(maxZ, wp.z);
                }
                if ("minecraft:chest".equals(bid)) {
                    chests.add(wp);
                }
            }
        }

        assertEquals(expectedSpanX, maxX - minX + 1, title + ": X span mismatch");
        assertEquals(expectedSpanZ, maxZ - minZ + 1, title + ": Z span mismatch");
        assertEquals(expectedChests, chests.size(), title + ": chest count mismatch");

        Set<String> passable = Set.of(
                "minecraft:air",
                "latexcraft:cell_light_strip",
                "latexcraft:bioluminescent_shelf_fungus",
                "latexcraft:resin_lotus",
                "latexcraft:rubber_lily_cluster",
                "latexcraft:floating_lotus_lantern",
                "latexcraft:latex_crystal_chandelier",
                "minecraft:ladder",
                "minecraft:soul_lantern",
                "minecraft:iron_chain"
        );
        Set<String> nonStand = Set.of(
                "minecraft:air",
                "latexcraft:liquid_goo_block",
                "latexcraft:black_liquid_latex_block",
                "latexcraft:white_liquid_latex_block",
                "latexcraft:cell_light_strip",
                "latexcraft:bioluminescent_shelf_fungus"
        );

        assertTrue(canStand(world, start, passable, nonStand), title + ": start not standable");
        Set<BlockPosKey> vis = new HashSet<>();
        ArrayDeque<BlockPosKey> q = new ArrayDeque<>();
        vis.add(start);
        q.add(start);
        while (!q.isEmpty()) {
            BlockPosKey c = q.poll();
            if ("minecraft:ladder".equals(world.getOrDefault(c, "minecraft:air"))) {
                for (int dy : new int[]{-1, 1}) {
                    BlockPosKey nb = new BlockPosKey(c.x, c.y + dy, c.z);
                    if (!vis.contains(nb) && canStand(world, nb, passable, nonStand)) {
                        vis.add(nb);
                        q.add(nb);
                    }
                }
            }
            for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                for (int dy : new int[]{0, 1, -1, -2}) {
                    BlockPosKey nb = new BlockPosKey(c.x + d[0], c.y + dy, c.z + d[1]);
                    if (vis.contains(nb)) {
                        continue;
                    }
                    if (dy == 1 && !passable.contains(world.getOrDefault(new BlockPosKey(c.x, c.y + 2, c.z), "minecraft:air"))) {
                        continue;
                    }
                    if (canStand(world, nb, passable, nonStand)) {
                        vis.add(nb);
                        q.add(nb);
                    }
                }
            }
        }
        for (BlockPosKey c : chests) {
            boolean ok = vis.stream().anyMatch(
                    v -> Math.abs(v.x - c.x) + Math.abs(v.z - c.z) <= 2 && Math.abs(v.y - c.y) <= 1
            );
            assertTrue(ok, title + ": unreachable chest at " + c);
        }
    }

    private static boolean canStand(
            Map<BlockPosKey, String> world,
            BlockPosKey p,
            Set<String> passable,
            Set<String> nonStand
    ) {
        String feet = world.getOrDefault(p, "minecraft:air");
        String head = world.getOrDefault(new BlockPosKey(p.x, p.y + 1, p.z), "minecraft:air");
        String below = world.getOrDefault(new BlockPosKey(p.x, p.y - 1, p.z), "minecraft:air");
        if ("minecraft:ladder".equals(feet)) {
            return passable.contains(head);
        }
        if (feet.endsWith("_stairs")) {
            return passable.contains(head)
                    && passable.contains(world.getOrDefault(new BlockPosKey(p.x, p.y + 2, p.z), "minecraft:air"));
        }
        return passable.contains(feet) && passable.contains(head) && !nonStand.contains(below);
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

    private record BlockPosKey(int x, int y, int z) {
        @Override
        public String toString() {
            return "(" + x + "," + y + "," + z + ")";
        }
    }

    private record PaletteEntry(String id, Map<String, String> props, boolean hadLegacyName, boolean hadLegacyProps) {}

    private record PlacedBlock(PaletteEntry palette, Map<String, Object> beNbt) {}

    private static final class ParsedPiece {
        final String name;
        final int dataVersion;
        final int sx;
        final int sy;
        final int sz;
        final List<PaletteEntry> palette;
        final Map<BlockPosKey, PlacedBlock> grid;

        ParsedPiece(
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

        String blockId(int x, int y, int z) {
            if (x < 0 || x >= sx || y < 0 || y >= sy || z < 0 || z >= sz) {
                return "minecraft:air";
            }
            PlacedBlock pb = grid.get(new BlockPosKey(x, y, z));
            return pb == null ? "minecraft:air" : pb.palette.id;
        }
    }

    @SuppressWarnings("unchecked")
    private static ParsedPiece parsePieceNbt(String name, Path path) throws IOException {
        byte[] gz = Files.readAllBytes(path);
        assertTrue(gz.length > 18 && gz[0] == 0x1F && gz[1] == (byte) 0x8B);
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(
                new GZIPInputStream(new ByteArrayInputStream(gz))))) {
            assertEquals(10, in.readUnsignedByte());
            in.readUTF();
            root = (Map<String, Object>) readTagPayload(in, 10);
        }

        int dv = ((Number) root.get("DataVersion")).intValue();
        List<Integer> size = (List<Integer>) root.get("size");
        int sx = size.get(0);
        int sy = size.get(1);
        int sz = size.get(2);

        List<Map<String, Object>> rawPal = (List<Map<String, Object>>) root.get("palette");
        List<PaletteEntry> palette = new ArrayList<>(rawPal.size());
        for (Map<String, Object> entry : rawPal) {
            boolean hadName = entry.containsKey("Name");
            boolean hadProps = entry.containsKey("Properties");
            String id = entry.get("id") instanceof String s ? s : null;
            Map<String, String> props = new HashMap<>();
            if (entry.get("properties") instanceof Map<?, ?> rawProps) {
                for (Map.Entry<?, ?> pe : rawProps.entrySet()) {
                    props.put(String.valueOf(pe.getKey()), String.valueOf(pe.getValue()));
                }
            }
            palette.add(new PaletteEntry(id, Collections.unmodifiableMap(props), hadName, hadProps));
        }

        List<Map<String, Object>> rawBlocks = (List<Map<String, Object>>) root.get("blocks");
        Map<BlockPosKey, PlacedBlock> grid = new HashMap<>(rawBlocks.size() * 2);
        for (Map<String, Object> blk : rawBlocks) {
            List<Integer> pos = (List<Integer>) blk.get("pos");
            BlockPosKey key = new BlockPosKey(pos.get(0), pos.get(1), pos.get(2));
            assertTrue(key.x >= 0 && key.x < sx && key.y >= 0 && key.y < sy && key.z >= 0 && key.z < sz);
            int st = ((Number) blk.get("state")).intValue();
            assertTrue(st >= 0 && st < palette.size());
            Map<String, Object> beNbt = (Map<String, Object>) blk.get("nbt");
            assertNull(grid.put(key, new PlacedBlock(palette.get(st), beNbt)));
        }

        return new ParsedPiece(name, dv, sx, sy, sz, palette, grid);
    }

    private static Object readTagPayload(DataInputStream in, int tagType) throws IOException {
        return switch (tagType) {
            case 0 -> null;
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
