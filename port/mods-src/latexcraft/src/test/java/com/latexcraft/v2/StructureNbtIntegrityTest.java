package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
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
 * Exhaustive automated GZIP NBT, 3D structural topology, Wave-1 biome/flora enrichment,
 * multi-block tank assembly, predator spawner, chest loot table, and worldgen schema integrity
 * test suite for all 8 LatexCraft v1.0.56 dimension structures.
 */
class StructureNbtIntegrityTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final Set<String> FORBIDDEN_BOSS_TREE_BLOCKS = Set.of(
            "latexcraft:latex_tree_seeds",
            "latexcraft:latex_tree_sapling",
            "latexcraft:latex_tree_fruit_block"
    );

    private static final Set<String> BAR_BLOCKS = Set.of(
            "latexcraft:steel_prison_bars",
            "latexcraft:rubber_prison_bars",
            "latexcraft:latex_prison_bars",
            "minecraft:iron_bars"
    );

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "latexcraft:cell_light_strip",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:rubber_steel_grate",
            "latexcraft:steel_prison_bars",
            "latexcraft:rubber_prison_bars",
            "latexcraft:latex_prison_bars",
            "minecraft:iron_bars",
            "minecraft:iron_chain",
            "latexcraft:hanging_goo_tendril",
            "latexcraft:resin_lotus"
    );

    private static final Set<String> VALID_LOTUS_LIQUIDS = Set.of(
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:liquid_goo_block",
            "minecraft:water"
    );

    private static final Set<String> VALID_DIMENSION_SOILS = Set.of(
            "latexcraft:dim_rubber_grass",
            "latexcraft:glossy_obsidian_turf",
            "latexcraft:latex_basin_mud",
            "latexcraft:rubber_waste_rock",
            "latexcraft:crimson_resin_stone",
            "latexcraft:vulcanized_basalt",
            "latexcraft:metallic_rubber_shale",
            "latexcraft:citadel_slate_block"
    );

    private static final Set<String> EXPECTED_WAVE1_ENRICHMENT_BLOCKS = Set.of(
            "latexcraft:vulcanized_basalt",
            "latexcraft:crimson_resin_stone",
            "latexcraft:metallic_rubber_shale",
            "latexcraft:glossy_obsidian_turf",
            "latexcraft:rose_crystal_spire",
            "latexcraft:glowing_resin_bush",
            "latexcraft:hanging_goo_tendril",
            "latexcraft:resin_lotus",
            "latexcraft:chrome_latex_log",
            "latexcraft:chrome_latex_leaves",
            "latexcraft:crimson_resin_log",
            "latexcraft:crimson_resin_leaves",
            "latexcraft:giant_latex_mushroom_stem",
            "latexcraft:giant_latex_mushroom_cap",
            "latexcraft:metallic_fern",
            "latexcraft:glossy_tall_grass",
            "latexcraft:rubber_bush",
            "latexcraft:rubber_boulder"
    );

    private static final Set<String> SIX_NEW_PREDATORS = Set.of(
            "latexcraft:latex_prowler",
            "latexcraft:rubber_weaver",
            "latexcraft:goo_swooper",
            "latexcraft:vulcanized_juggernaut",
            "latexcraft:spire_sentinel",
            "latexcraft:abyssal_goo_hound"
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

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Map<String, ParsedStructure> structures;
    private static Set<String> registeredLatexBlockIds;
    private static Set<String> registeredLatexItemIds;
    private static Set<String> registeredLatexEntityIds;

    @BeforeAll
    static void loadAllStructuresAndRegistries() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        moduleRoot = candidate;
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
        for (String id : ModIds.ALL_CANONICAL_IDS) {
            if (Files.isRegularFile(assetsRoot.resolve("blockstates/" + id + ".json"))) {
                registeredLatexBlockIds.add("latexcraft:" + id);
            }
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

        List<String> milestoneAStructures = ModIdsV2.STRUCTURE_IDS.subList(0, 20);
        assertEquals(140, ModIdsV2.STRUCTURE_IDS.size(), "Expected 140 canonical LatexCraft structures (125 v1.0.66 + 15 v1.0.67)");
        structures = new LinkedHashMap<>();
        for (String id : milestoneAStructures) {
            Path nbtPath = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(nbtPath), "Missing structure NBT: " + nbtPath);
            structures.put(id, parseStructureNbt(id, nbtPath));
        }
    }

    // -------------------------------------------------------------------------
    // 1. GZIP NBT Schema, MC 26.4 DataVersion & Valid Palette IDs
    // -------------------------------------------------------------------------

    @Test
    void allEightStructuresDecodeCleanlyWithValidDataVersionAndPalette() {
        assertEquals(20, structures.size());
        for (ParsedStructure s : structures.values()) {
            assertEquals(MC_26_4_DATA_VERSION, s.dataVersion, s.name + ": expected MC 26.4 DataVersion 5136");
            assertTrue(s.sx > 0 && s.sy > 0 && s.sz > 0, s.name + ": invalid dimensions");
            assertFalse(s.palette.isEmpty(), s.name + ": empty palette");
            assertFalse(s.grid.isEmpty(), s.name + ": empty blocks list");

            for (PaletteEntry pe : s.palette) {
                assertFalse(FORBIDDEN_BOSS_TREE_BLOCKS.contains(pe.name),
                        s.name + ": forbidden boss-exclusive tree block in structure: " + pe.name);
                if (pe.name.startsWith("latexcraft:")) {
                    assertTrue(registeredLatexBlockIds.contains(pe.name),
                            s.name + ": unknown latexcraft block ID in NBT palette: " + pe.name);
                } else if (pe.name.startsWith("minecraft:")) {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.name).matches(),
                            s.name + ": malformed vanilla block ID: " + pe.name);
                    assertFalse("minecraft:chain".equals(pe.name),
                            s.name + ": MC 26.4 renamed minecraft:chain to minecraft:iron_chain");
                } else {
                    throw new AssertionError(s.name + ": unexpected block namespace: " + pe.name);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 2. Zero Floating Blocks (float=0), Connected Bars, Wall-Backed Lights & Watertight Bio-Dome
    // -------------------------------------------------------------------------

    @Test
    void zeroFloatingBlocksAndStrict3DTopologyAcrossAllStructures() {
        for (ParsedStructure s : structures.values()) {
            // 6-neighbor BFS from y=0 foundation: ZERO floating/disconnected blocks allowed!
            Set<BlockPosKey> nonAir = new HashSet<>();
            ArrayDeque<BlockPosKey> queue = new ArrayDeque<>();
            Set<BlockPosKey> visited = new HashSet<>();
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                if (!"minecraft:air".equals(e.getValue().palette.name)
                        && !"minecraft:structure_void".equals(e.getValue().palette.name)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        visited.add(e.getKey());
                        queue.add(e.getKey());
                    }
                }
            }
            assertFalse(visited.isEmpty(), s.name + ": missing y=0 solid foundation skirt!");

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
                    s.name + ": found " + floating.size() + " floating/disconnected block(s), sample="
                            + floating.stream().limit(5).map(p -> p + "=" + s.blockId(p)).toList());

            // Check prison bars, lights, stairs
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                BlockPosKey p = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                if (BAR_BLOCKS.contains(pe.name)) {
                    boolean anyConn = "true".equals(pe.props.get("north"))
                            || "true".equals(pe.props.get("south"))
                            || "true".equals(pe.props.get("east"))
                            || "true".equals(pe.props.get("west"));
                    assertTrue(anyConn, s.name + ": isolated/unconnected prison bar at " + p);
                } else if ("latexcraft:cell_light_strip".equals(pe.name)) {
                    String facing = pe.props.get("facing");
                    int[] d = OPPOSITE_DELTA.get(facing);
                    assertNotNull(d, s.name + ": invalid cell_light_strip facing at " + p);
                    String supId = s.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(supId) || supId.endsWith("_stairs"),
                            s.name + ": floating/weakly-backed cell_light_strip at " + p + " (support=" + supId + ")");
                } else if (pe.name.endsWith("_stairs") && "bottom".equals(pe.props.getOrDefault("half", "bottom"))) {
                    for (int dy = 1; dy <= 2; dy++) {
                        String above = s.blockId(p.x, p.y + dy, p.z);
                        assertTrue("minecraft:air".equals(above)
                                        || "minecraft:structure_void".equals(above)
                                        || "latexcraft:cell_light_strip".equals(above)
                                        || "latexcraft:rose_neon_tube".equals(above)
                                        || "latexcraft:cyan_neon_tube".equals(above)
                                        || "latexcraft:violet_neon_tube".equals(above)
                                        || "latexcraft:latex_valve_wheel".equals(above),
                                s.name + ": stair headroom blocked at " + p + " y+" + dy + " by " + above);
                    }
                }
            }
        }

        // Every structure must also have >= 6 architectural light accents (cell_light_strip or neon tubes)
        for (ParsedStructure s : structures.values()) {
            long lightCount = s.grid.values().stream()
                    .filter(b -> "latexcraft:cell_light_strip".equals(b.palette.name)
                            || "latexcraft:rose_neon_tube".equals(b.palette.name)
                            || "latexcraft:cyan_neon_tube".equals(b.palette.name)
                            || "latexcraft:violet_neon_tube".equals(b.palette.name))
                    .count();
            assertTrue(lightCount >= 6, s.name + ": expected >=6 architectural light accents, got " + lightCount);
        }

        // Verify bio_dome_conservatory glass hemisphere is 100% watertight (no leaks to bounding-box exterior)
        ParsedStructure dome = structures.get("bio_dome_conservatory");
        assertNotNull(dome);
        BlockPosKey start = new BlockPosKey(10, 8, 10);
        assertEquals("minecraft:air", dome.blockId(start), "Expected open interior air at bio_dome center");
        Set<BlockPosKey> seenAir = new HashSet<>();
        ArrayDeque<BlockPosKey> aq = new ArrayDeque<>();
        seenAir.add(start);
        aq.add(start);
        while (!aq.isEmpty()) {
            BlockPosKey c = aq.poll();
            assertFalse(c.x == 0 || c.x == dome.sx - 1 || c.y == 0 || c.y == dome.sy - 1
                            || c.z == 0 || c.z == dome.sz - 1,
                    "bio_dome_conservatory glass dome leaked interior air at " + c);
            for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                BlockPosKey nb = new BlockPosKey(c.x + d[0], c.y + d[1], c.z + d[2]);
                if (!seenAir.contains(nb) && "minecraft:air".equals(dome.blockId(nb))) {
                    seenAir.add(nb);
                    aq.add(nb);
                }
            }
        }
        assertTrue(seenAir.size() > 1000, "bio_dome_conservatory interior air volume unexpectedly tiny: " + seenAir.size());
    }

    // -------------------------------------------------------------------------
    // 3. Wave-1 Biome Blocks, Flora, Fixtures & Rotation-Invariant Multiblock Tank Assembly
    // -------------------------------------------------------------------------

    @Test
    void wave1BiomeBlocksFloraFixturesAndMultiblockTanksAreValidlyAssembled() {
        Set<String> observedAcrossAllStructures = new HashSet<>();
        int totalSmallTanks = 0;
        int totalVacbeds = 0;
        int totalCrosses = 0;

        for (ParsedStructure s : structures.values()) {
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                BlockPosKey p = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().beNbt;
                observedAcrossAllStructures.add(pe.name);

                switch (pe.name) {
                    case "latexcraft:hanging_goo_tendril" -> {
                        String above = s.blockId(p.x, p.y + 1, p.z);
                        assertFalse("minecraft:air".equals(above), s.name + ": floating tendril at " + p);
                        String below = s.blockId(p.x, p.y - 1, p.z);
                        String expectedTip = "latexcraft:hanging_goo_tendril".equals(below) ? "false" : "true";
                        assertEquals(expectedTip, pe.props.get("tip"), s.name + ": wrong tendril tip state at " + p);
                    }
                    case "latexcraft:resin_lotus" -> {
                        String below = s.blockId(p.x, p.y - 1, p.z);
                        assertTrue(VALID_LOTUS_LIQUIDS.contains(below),
                                s.name + ": resin_lotus at " + p + " must float on liquid, found " + below);
                    }
                    case "latexcraft:chrome_latex_leaves", "latexcraft:crimson_resin_leaves" -> {
                        assertEquals("true", pe.props.get("persistent"),
                                s.name + ": leaves at " + p + " must be persistent=true to prevent decay");
                    }
                    case "latexcraft:rubber_bush", "latexcraft:glowing_resin_bush",
                         "latexcraft:metallic_fern", "latexcraft:glossy_tall_grass" -> {
                        String below = s.blockId(p.x, p.y - 1, p.z);
                        assertTrue(VALID_DIMENSION_SOILS.contains(below),
                                s.name + ": Wave-1 plant " + pe.name + " at " + p + " on invalid soil " + below);
                    }
                    case "latexcraft:latex_vacbed" -> {
                        if ("foot".equals(pe.props.get("part"))) {
                            totalVacbeds++;
                            int[] d = DIR_DELTA.get(pe.props.get("facing"));
                            assertNotNull(d);
                            PlacedBlock head = s.grid.get(new BlockPosKey(p.x + d[0], p.y, p.z + d[2]));
                            assertNotNull(head, s.name + ": unpaired vacbed foot at " + p);
                            assertEquals("latexcraft:latex_vacbed", head.palette.name);
                            assertEquals("head", head.palette.props.get("part"));
                        }
                    }
                    case "latexcraft:st_andrews_cross" -> {
                        if ("lower".equals(pe.props.get("half"))) {
                            totalCrosses++;
                            PlacedBlock up = s.grid.get(new BlockPosKey(p.x, p.y + 1, p.z));
                            assertNotNull(up, s.name + ": unpaired st_andrews_cross at " + p);
                            assertEquals("latexcraft:st_andrews_cross", up.palette.name);
                            assertEquals("upper", up.palette.props.get("half"));
                        }
                    }
                    case "latexcraft:latex_tank_small" -> {
                        assertNotNull(be, s.name + ": latex_tank_small missing BE NBT at " + p);
                        assertEquals("latexcraft:latex_tank_be", be.get("id"));
                        assertEquals((byte) 1, be.get("Assembled"), s.name + ": tank not assembled at " + p);
                        // Rotation-invariance check: Jigsaw randomly rotates structures 0/90/180/270 deg without rotating custom BE offsets
                        assertEquals(0, be.get("MasterOffsetX"), s.name + ": non-zero MasterOffsetX breaks Jigsaw rotation");
                        assertEquals(0, be.get("MasterOffsetZ"), s.name + ": non-zero MasterOffsetZ breaks Jigsaw rotation");
                        if ("bottom".equals(pe.props.get("part"))) {
                            totalSmallTanks++;
                            assertEquals("true", pe.props.get("controller"));
                            assertEquals(0, be.get("MasterOffsetY"));
                            assertEquals(0, be.get("LocalY"));
                            PlacedBlock top = s.grid.get(new BlockPosKey(p.x, p.y + 1, p.z));
                            assertNotNull(top, s.name + ": unpaired latex_tank_small bottom at " + p);
                            assertEquals("latexcraft:latex_tank_small", top.palette.name);
                            assertEquals("top", top.palette.props.get("part"));
                        } else {
                            assertEquals("top", pe.props.get("part"));
                            assertEquals("false", pe.props.get("controller"));
                            assertEquals(-1, be.get("MasterOffsetY"));
                            assertEquals(1, be.get("LocalY"));
                        }
                    }
                    case "latexcraft:latex_tank_medium", "latexcraft:latex_tank_large", "latexcraft:latex_tank_giant" -> {
                        throw new AssertionError(s.name + ": multi-column tank " + pe.name
                                + " cannot be placed in randomly rotated Jigsaw NBT without MasterOffsetX/Z desync; use latex_tank_small or glass vats");
                    }
                    default -> {
                        // Other blocks verified by palette & BFS checks
                    }
                }
            }
        }

        // Verify ALL 18 new Wave-1 terrain & flora blocks are showcased across the 8 structures!
        for (String expected : EXPECTED_WAVE1_ENRICHMENT_BLOCKS) {
            assertTrue(observedAcrossAllStructures.contains(expected),
                    "Wave-1 enrichment block missing from all 8 structures: " + expected);
        }
        assertTrue(totalSmallTanks >= 12, "Expected >=12 assembled cylindrical small tanks across structures, got " + totalSmallTanks);
        assertTrue(totalVacbeds >= 3, "Expected >=3 paired vacbeds across structures, got " + totalVacbeds);
        assertTrue(totalCrosses >= 4, "Expected >=4 paired restraint crosses across structures, got " + totalCrosses);
    }

    // -------------------------------------------------------------------------
    // 4. All 6 New Predators Present in Live Spawners & Worldgen Spawn Overrides
    // -------------------------------------------------------------------------

    @Test
    void allSixPredatorsAppearInSpawnersAndWorldgenOverrides() throws IOException {
        Set<String> spawnerEntities = new HashSet<>();
        int totalSpawners = 0;

        for (ParsedStructure s : structures.values()) {
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                if ("minecraft:spawner".equals(e.getValue().palette.name)) {
                    totalSpawners++;
                    Map<String, Object> be = e.getValue().beNbt;
                    assertNotNull(be, s.name + ": spawner missing BE NBT at " + e.getKey());
                    @SuppressWarnings("unchecked")
                    Map<String, Object> spawnData = (Map<String, Object>) be.get("SpawnData");
                    assertNotNull(spawnData, s.name + ": spawner missing SpawnData at " + e.getKey());
                    @SuppressWarnings("unchecked")
                    Map<String, Object> entity = (Map<String, Object>) spawnData.get("entity");
                    assertNotNull(entity, s.name + ": spawner missing SpawnData.entity at " + e.getKey());
                    String entId = String.valueOf(entity.get("id"));
                    assertTrue(registeredLatexEntityIds.contains(entId),
                            s.name + ": spawner references unregistered entity '" + entId + "' at " + e.getKey());
                    spawnerEntities.add(entId);
                }
            }
        }
        assertTrue(totalSpawners >= 12, "Expected >=12 monster spawners across 8 structures, got " + totalSpawners);

        // Every single one of the 6 new Wave-1 predators must appear in live structure spawners
        for (String pred : SIX_NEW_PREDATORS) {
            assertTrue(spawnerEntities.contains(pred),
                    "New Wave-1 predator missing from structure spawners: " + pred + " (found=" + spawnerEntities + ")");
        }

        // And all 6 new predators must appear in worldgen/structure/*.json spawn_overrides
        Set<String> overrideEntities = new HashSet<>();
        for (String id : structures.keySet()) {
            JsonObject structJson = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            JsonArray spawns = structJson.getAsJsonObject("spawn_overrides")
                    .getAsJsonObject("monster")
                    .getAsJsonArray("spawns");
            assertTrue(spawns.size() >= 3, id + ": expected >=3 spawn_overrides entries");
            for (JsonElement el : spawns) {
                JsonObject sp = el.getAsJsonObject();
                String entId = sp.get("type").getAsString();
                assertTrue(registeredLatexEntityIds.contains(entId),
                        id + ": spawn_overrides references unregistered entity: " + entId);
                assertTrue(sp.has("count"), id + ": MC 26.4 spawn entry must use 'count', not legacy minCount/maxCount");
                assertFalse(sp.has("minCount") || sp.has("maxCount"), id + ": legacy minCount/maxCount found");
                overrideEntities.add(entId);
            }
        }
        for (String pred : SIX_NEW_PREDATORS) {
            assertTrue(overrideEntities.contains(pred),
                    "New Wave-1 predator missing from worldgen structure spawn_overrides: " + pred);
        }
    }

    // -------------------------------------------------------------------------
    // 5. All Chests Reference Existing Valid MC 26.4 Loot Tables (Zero Boss Seeds)
    // -------------------------------------------------------------------------

    @Test
    void allReferencedChestLootTablesExistAreValidMc264AndExcludeBossSeeds() throws IOException {
        Set<String> referencedTables = new HashSet<>();
        int totalChests = 0;

        for (ParsedStructure s : structures.values()) {
            int structChests = 0;
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                if ("minecraft:chest".equals(e.getValue().palette.name)) {
                    totalChests++;
                    structChests++;
                    BlockPosKey p = e.getKey();
                    String above = s.blockId(p.x, p.y + 1, p.z);
                    assertTrue("minecraft:air".equals(above)
                                    || "latexcraft:containment_glass".equals(above)
                                    || "latexcraft:industrial_catwalk".equals(above)
                                    || "latexcraft:cell_light_strip".equals(above),
                            s.name + ": chest blocked from above at " + p + " by " + above);

                    Map<String, Object> be = e.getValue().beNbt;
                    assertNotNull(be, s.name + ": chest missing BE NBT at " + p);
                    String lt = String.valueOf(be.get("LootTable"));
                    assertTrue(lt.startsWith("latexcraft:chests/"),
                            s.name + ": unexpected chest LootTable '" + lt + "' at " + p);
                    referencedTables.add(lt);
                }
            }
            assertTrue(structChests >= 2, s.name + ": expected >=2 loot chests, got " + structChests);
        }
        assertEquals(20, referencedTables.size(), "Expected 20 distinct themed chest loot tables across the 20 structures");
        assertTrue(totalChests >= 46, "Expected >=46 total loot chests across 20 structures, got " + totalChests);

        for (String lt : referencedTables) {
            String rel = lt.substring("latexcraft:".length());
            Path ltPath = dataRoot.resolve("loot_table/" + rel + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing referenced chest loot table: " + ltPath);
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss-exclusive latex_tree_seeds leaked into " + lt);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""),
                    "Legacy 'functions'/'function' detected in MC 26.4 chest loot table: " + lt);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:chest", obj.get("type").getAsString());
            for (JsonElement poolEl : obj.getAsJsonArray("pools")) {
                for (JsonElement entryEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemId = entryEl.getAsJsonObject().get("name").getAsString();
                    if (itemId.startsWith("latexcraft:")) {
                        assertTrue(registeredLatexItemIds.contains(itemId),
                                lt + ": chest loot references unknown latexcraft item '" + itemId + "'");
                    } else {
                        assertTrue(VALID_MINECRAFT_ID.matcher(itemId).matches(),
                                lt + ": malformed vanilla item ID '" + itemId + "'");
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 6. Worldgen Structure Sets, Template Pools & 6-Biome Coverage Consistency
    // -------------------------------------------------------------------------

    @Test
    void worldgenStructureSetsTemplatePoolsAndBiomeCoverageAreConsistent() throws IOException {
        Set<String> validBiomes = new HashSet<>();
        for (String b : ModIdsV2.BIOME_IDS) {
            validBiomes.add("latexcraft:" + b);
        }
        Map<String, Integer> biomeCounts = new HashMap<>();
        validBiomes.forEach(b -> biomeCounts.put(b, 0));

        for (String id : structures.keySet()) {
            JsonObject structJson = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            assertEquals("latexcraft:" + id, structJson.get("start_pool").getAsString());
            JsonObject sh = structJson.getAsJsonObject("start_height");
            String adapt = structJson.get("terrain_adaptation").getAsString();
            String step = structJson.has("step") ? structJson.get("step").getAsString() : "surface_structures";
            if ("underground_structures".equals(step)) {
                assertEquals("minecraft:uniform", sh.get("type").getAsString(), id + ": underground structure must use uniform start_height");
                int minY = sh.getAsJsonObject("min_inclusive").get("absolute").getAsInt();
                int maxY = sh.getAsJsonObject("max_inclusive").get("absolute").getAsInt();
                assertTrue(minY >= 8 && maxY <= 48 && minY < maxY, id + ": underground start_height out of [8..48]");
                assertEquals("bury", adapt, id + ": underground structure must use bury terrain_adaptation");
            } else {
                int startY = sh.get("absolute").getAsInt();
                assertTrue(startY <= -3, id + ": start_height must be <= -3 for deep foundation skirt embed");
                assertTrue("beard_box".equals(adapt) || "beard_thin".equals(adapt), id + ": invalid terrain_adaptation");
            }

            for (JsonElement bEl : structJson.getAsJsonArray("biomes")) {
                String b = bEl.getAsString();
                assertTrue(validBiomes.contains(b), id + ": unknown biome '" + b + "'");
                biomeCounts.merge(b, 1, Integer::sum);
            }

            JsonObject poolJson = parseJsonNoBom(dataRoot.resolve("worldgen/template_pool/" + id + ".json"));
            JsonArray elements = poolJson.getAsJsonArray("elements");
            assertFalse(elements.isEmpty(), id + ": empty template_pool");
            String loc = elements.get(0).getAsJsonObject().getAsJsonObject("element").get("location").getAsString();
            assertEquals("latexcraft:" + id, loc, id + ": template_pool location mismatch");
        }

        // Also tally biome coverage across ALL 140 structures (resolving #latexcraft:has_structure/* biome tags)
        // so subterranean Wave v1.0.67 cavern biomes are verified to have >= 2 structures too.
        for (String id : ModIdsV2.STRUCTURE_IDS) {
            if (structures.containsKey(id)) {
                continue;
            }
            JsonObject structJson = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + id + ".json"));
            JsonElement biomesEl = structJson.get("biomes");
            if (biomesEl != null && biomesEl.isJsonArray()) {
                for (JsonElement bEl : biomesEl.getAsJsonArray()) {
                    String b = bEl.getAsString();
                    if (validBiomes.contains(b)) {
                        biomeCounts.merge(b, 1, Integer::sum);
                    }
                }
            } else if (biomesEl != null && biomesEl.isJsonPrimitive()) {
                String ref = biomesEl.getAsString();
                if (ref.startsWith("#latexcraft:")) {
                    Path tagPath = dataRoot.resolve("tags/worldgen/biome/" + ref.substring("#latexcraft:".length()) + ".json");
                    if (Files.isRegularFile(tagPath)) {
                        JsonObject tagJson = parseJsonNoBom(tagPath);
                        for (JsonElement vEl : tagJson.getAsJsonArray("values")) {
                            String b = vEl.isJsonObject()
                                    ? vEl.getAsJsonObject().get("id").getAsString()
                                    : vEl.getAsString();
                            if (validBiomes.contains(b)) {
                                biomeCounts.merge(b, 1, Integer::sum);
                            }
                        }
                    }
                } else if (validBiomes.contains(ref)) {
                    biomeCounts.merge(ref, 1, Integer::sum);
                }
            }
        }

        // Every one of the 12 biomes must have >= 2 structures
        for (Map.Entry<String, Integer> e : biomeCounts.entrySet()) {
            assertTrue(e.getValue() >= 2, "Biome " + e.getKey() + " covered by fewer than 2 structures: " + e.getValue());
        }

        // Structure sets: 23 calibrated sets covering all 88 structures
        Set<String> covered = new HashSet<>();
        Set<Integer> salts = new HashSet<>();
        Set<String> majorSets = Set.of(
                "latex_fortresses.json",
                "leviathan_citadel.json",
                "v61_village_outposts.json",
                "v61_scenic_wonders.json",
                "v62_grand_sanctuaries.json",
                "v62_industrial_complexes.json"
        );
        Set<String> megaSets = Set.of(
                "mega_boss_dungeons.json",
                "mega_complexes.json",
                "v63_apex_boss_palaces.json",
                "v64_primordial_mega_dungeons.json",
                "v65_imperial_grand_palace.json",
                "v66_apotheosis_mega_dungeons.json",
                "v67_grand_arena_and_basilica.json"
        );
        Set<String> allValidStructures = new HashSet<>(ModIdsV2.STRUCTURE_IDS);
        allValidStructures.addAll(com.latexcraft.v3.V3TestRegistrySupport.allDiskStructureIds(dataRoot));
        Path setDir = dataRoot.resolve("worldgen/structure_set");
        try (Stream<Path> walk = Files.list(setDir)) {
            List<Path> sets = walk.filter(p -> p.toString().endsWith(".json")).toList();
            assertEquals(54, sets.size(), "Expected 54 calibrated structure_set JSONs (35 legacy + 19 Wave 2 V3)");
            for (Path ss : sets) {
                String fn = ss.getFileName().toString();
                JsonObject obj = parseJsonNoBom(ss);
                JsonObject pl = obj.getAsJsonObject("placement");
                int spacing = pl.get("spacing").getAsInt();
                int separation = pl.get("separation").getAsInt();
                int salt = pl.get("salt").getAsInt();
                if (fn.startsWith("v3_boss_arenas_")) {
                    assertTrue(spacing >= 100 && spacing <= 116, fn + ": V3 boss arena spacing out of [100..116]: " + spacing);
                    assertTrue(separation >= 50 && separation <= 58 && separation < spacing,
                            fn + ": V3 boss arena separation out of [50..58]: " + separation);
                } else if (fn.startsWith("v3_str_col_")) {
                    assertTrue(spacing >= 86 && spacing <= 96, fn + ": V3 colossal spacing out of [86..96]: " + spacing);
                    assertTrue(separation >= 42 && separation <= 48 && separation < spacing,
                            fn + ": V3 colossal separation out of [42..48]: " + separation);
                } else if (fn.startsWith("v3_str_lg_")) {
                    assertTrue(spacing >= 52 && spacing <= 68, fn + ": V3 large spacing out of [52..68]: " + spacing);
                    assertTrue(separation >= 24 && separation <= 32 && separation < spacing,
                            fn + ": V3 large separation out of [24..32]: " + separation);
                } else if (fn.equals("v3_str_dungeons.json")) {
                    assertTrue(spacing >= 40 && spacing <= 48, fn + ": V3 dungeon spacing out of [40..48]: " + spacing);
                    assertTrue(separation >= 18 && separation <= 24 && separation < spacing,
                            fn + ": V3 dungeon separation out of [18..24]: " + separation);
                } else if (fn.startsWith("v3_str_md_")) {
                    assertTrue(spacing >= 34 && spacing <= 44, fn + ": V3 medium spacing out of [34..44]: " + spacing);
                    assertTrue(separation >= 16 && separation <= 22 && separation < spacing,
                            fn + ": V3 medium separation out of [16..22]: " + separation);
                } else if (fn.startsWith("v3_str_sm_")) {
                    assertTrue(spacing >= 22 && spacing <= 30, fn + ": V3 small spacing out of [22..30]: " + spacing);
                    assertTrue(separation >= 10 && separation <= 14 && separation < spacing,
                            fn + ": V3 small separation out of [10..14]: " + separation);
                } else if (megaSets.contains(fn)) {
                    assertTrue(spacing >= 36 && spacing <= 48, fn + ": mega spacing out of [36..48]: " + spacing);
                    assertTrue(separation >= 16 && separation <= 24 && separation < spacing,
                            fn + ": mega separation out of [16..24]: " + separation);
                } else if (majorSets.contains(fn)) {
                    assertTrue(spacing >= 26 && spacing <= 32, fn + ": major spacing out of [26..32]: " + spacing);
                    assertTrue(separation >= 12 && separation <= 16 && separation < spacing,
                            fn + ": major separation out of [12..16]: " + separation);
                } else {
                    assertTrue(spacing >= 16 && spacing <= 24, fn + ": mid-tier spacing out of [16..24]: " + spacing);
                    assertTrue(separation >= 7 && separation <= 11 && separation < spacing,
                            fn + ": mid-tier separation out of [7..11]: " + separation);
                }
                assertTrue(salts.add(salt), "Duplicate structure_set salt: " + salt);
                if (pl.has("exclusion_zone")) {
                    JsonObject ez = pl.getAsJsonObject("exclusion_zone");
                    String otherSet = ez.get("other_set").getAsString();
                    assertTrue(otherSet.startsWith("latexcraft:"), fn + ": invalid exclusion_zone.other_set: " + otherSet);
                    String otherId = otherSet.substring("latexcraft:".length());
                    assertFalse(fn.equals(otherId + ".json"), fn + ": self-referencing exclusion_zone");
                    assertTrue(Files.isRegularFile(setDir.resolve(otherId + ".json")),
                            fn + ": exclusion_zone references missing set " + otherSet);
                    int chunks = ez.get("chunk_count").getAsInt();
                    assertTrue(chunks >= 1 && chunks <= 16, fn + ": invalid exclusion_zone.chunk_count: " + chunks);
                }

                for (JsonElement stEl : obj.getAsJsonArray("structures")) {
                    String sRef = stEl.getAsJsonObject().get("structure").getAsString();
                    assertTrue(sRef.startsWith("latexcraft:"));
                    String sId = sRef.substring("latexcraft:".length());
                    assertTrue(allValidStructures.contains(sId), fn + ": references unknown structure " + sRef);
                    covered.add(sId);
                }
            }
        }
        assertEquals(allValidStructures, covered, "Structure sets must cover all 206 structures (140 legacy + 66 Wave 2 V3)");
    }

    // -------------------------------------------------------------------------
    // 7. Spawner TPS Cap Bounds Across All 15 Spawners
    // -------------------------------------------------------------------------

    @Test
    void allFifteenSpawnersEnforceTpsFriendlyCapsAndSafeBounds() {
        int totalSpawners = 0;
        for (ParsedStructure s : structures.values()) {
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                if (!"minecraft:spawner".equals(e.getValue().palette.name)) {
                    continue;
                }
                totalSpawners++;
                BlockPosKey p = e.getKey();
                Map<String, Object> be = e.getValue().beNbt;
                assertNotNull(be, s.name + ": spawner missing BE NBT at " + p);
                assertEquals("minecraft:mob_spawner", be.get("id"), s.name + ": bad spawner BE id at " + p);

                int spawnCount = ((Number) be.get("SpawnCount")).intValue();
                int maxNearby = ((Number) be.get("MaxNearbyEntities")).intValue();
                int reqRange = ((Number) be.get("RequiredPlayerRange")).intValue();
                int minDelay = ((Number) be.get("MinSpawnDelay")).intValue();
                int maxDelay = ((Number) be.get("MaxSpawnDelay")).intValue();
                int spawnRange = ((Number) be.get("SpawnRange")).intValue();
                int delay = ((Number) be.get("Delay")).intValue();

                assertTrue(spawnCount >= 1 && spawnCount <= 2,
                        s.name + ": SpawnCount out of [1..2] at " + p + ": " + spawnCount);
                assertTrue(maxNearby >= 1 && maxNearby <= 4,
                        s.name + ": MaxNearbyEntities must be <= 4 for TPS safety at " + p + ": " + maxNearby);
                assertTrue(reqRange >= 16 && reqRange <= 24,
                        s.name + ": RequiredPlayerRange out of [16..24] at " + p + ": " + reqRange);
                assertTrue(minDelay >= 200 && minDelay <= 400,
                        s.name + ": MinSpawnDelay must be >= 200 at " + p + ": " + minDelay);
                assertTrue(maxDelay >= minDelay && maxDelay <= 600,
                        s.name + ": MaxSpawnDelay out of [MinSpawnDelay..600] at " + p + ": " + maxDelay);
                assertTrue(spawnRange >= 3 && spawnRange <= 5,
                        s.name + ": SpawnRange out of [3..5] at " + p + ": " + spawnRange);
                assertTrue(delay >= 0 && delay <= maxDelay,
                        s.name + ": invalid initial Delay at " + p + ": " + delay);

                @SuppressWarnings("unchecked")
                List<Map<String, Object>> potentials = (List<Map<String, Object>>) be.get("SpawnPotentials");
                assertNotNull(potentials, s.name + ": spawner missing SpawnPotentials at " + p);
                assertFalse(potentials.isEmpty(), s.name + ": empty SpawnPotentials at " + p);
            }
        }
        assertTrue(totalSpawners >= 15, "Expected >=15 TPS-capped monster spawners across all 20 structures, got " + totalSpawners);
    }

    // -------------------------------------------------------------------------
    // 8. 4-Rotation (0/90/180/270 deg) Chunk Safety & CristelLib 4-Set Config Parity
    // -------------------------------------------------------------------------

    @Test
    void allEightStructuresAreFourRotationInvariantAndMatchCristelLibConfigs() throws IOException {
        // 1. Simulate all 4 Minecraft Jigsaw horizontal rotations (0, 90, 180, 270 deg CW) on every block of all 8 structures
        for (ParsedStructure s : structures.values()) {
            assertTrue(s.sx <= 32 && s.sz <= 32,
                    s.name + ": horizontal footprint exceeds 32x32 safe chunk envelope (" + s.sx + "x" + s.sz + ")");

            for (int rotSteps = 0; rotSteps < 4; rotSteps++) {
                int rsx = (rotSteps % 2 == 0) ? s.sx : s.sz;
                int rsz = (rotSteps % 2 == 0) ? s.sz : s.sx;
                Map<BlockPosKey, PlacedBlock> rotGrid = new HashMap<>(s.grid.size() * 2);

                for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                    BlockPosKey p = e.getKey();
                    BlockPosKey rp = rotateHorizontal(p, s.sx, s.sz, rotSteps);
                    assertTrue(rp.x >= 0 && rp.x < rsx && rp.y >= 0 && rp.y < s.sy && rp.z >= 0 && rp.z < rsz,
                            s.name + " rot=" + (rotSteps * 90) + ": rotated pos out of bounds " + rp);
                    PlacedBlock prev = rotGrid.put(rp, rotatePlacedBlock(e.getValue(), rotSteps));
                    assertEquals(null, prev, s.name + " rot=" + (rotSteps * 90) + ": coordinate collision at " + rp);
                }

                // Verify paired directional blocks & wall-backed lights survive all 4 rotations cleanly
                for (Map.Entry<BlockPosKey, PlacedBlock> e : rotGrid.entrySet()) {
                    BlockPosKey p = e.getKey();
                    PaletteEntry pe = e.getValue().palette;
                    if ("latexcraft:latex_vacbed".equals(pe.name) && "foot".equals(pe.props.get("part"))) {
                        int[] d = DIR_DELTA.get(pe.props.get("facing"));
                        assertNotNull(d);
                        PlacedBlock head = rotGrid.get(new BlockPosKey(p.x + d[0], p.y, p.z + d[2]));
                        assertNotNull(head, s.name + " rot=" + (rotSteps * 90) + ": broken vacbed pair at " + p);
                        assertEquals("head", head.palette.props.get("part"));
                        assertEquals(pe.props.get("facing"), head.palette.props.get("facing"));
                    } else if ("latexcraft:cell_light_strip".equals(pe.name)) {
                        int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                        assertNotNull(d);
                        PlacedBlock sup = rotGrid.get(new BlockPosKey(p.x + d[0], p.y + d[1], p.z + d[2]));
                        String supId = (sup == null) ? "minecraft:air" : sup.palette.name;
                        assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(supId) || supId.endsWith("_stairs"),
                                s.name + " rot=" + (rotSteps * 90) + ": light lost solid support at " + p + " (" + supId + ")");
                    } else if ("latexcraft:latex_tank_small".equals(pe.name) && "bottom".equals(pe.props.get("part"))) {
                        PlacedBlock top = rotGrid.get(new BlockPosKey(p.x, p.y + 1, p.z));
                        assertNotNull(top, s.name + " rot=" + (rotSteps * 90) + ": broken vertical tank pair at " + p);
                        assertEquals("top", top.palette.props.get("part"));
                        assertEquals(0, e.getValue().beNbt.get("MasterOffsetX"));
                        assertEquals(0, e.getValue().beNbt.get("MasterOffsetZ"));
                        assertEquals(0, top.beNbt.get("MasterOffsetX"));
                        assertEquals(0, top.beNbt.get("MasterOffsetZ"));
                    }
                }
            }
        }

        // 2. Verify repo-level config/cristellib/latexcraft/*.json5 stays 100% synced with all 4 structure_sets!
        Path repoRoot = moduleRoot.getParent() != null && moduleRoot.getParent().getParent() != null
                ? moduleRoot.getParent().getParent().getParent()
                : null;
        assertNotNull(repoRoot, "Could not resolve repo root from moduleRoot " + moduleRoot);
        Path cristelDir = repoRoot.resolve("config/cristellib/latexcraft");
        assertTrue(Files.isDirectory(cristelDir), "Missing CristelLib config directory: " + cristelDir);

        JsonObject placementCfg = parseJson5NoBom(cristelDir.resolve("structure_placement_config.json5"));
        JsonObject toggleCfg = parseJson5NoBom(cristelDir.resolve("structure_toggle_config.json5"));

        Path setDir = dataRoot.resolve("worldgen/structure_set");
        Set<String> expectedSetIds = new HashSet<>();
        try (Stream<Path> walk = Files.list(setDir)) {
            for (Path ss : walk.filter(p -> p.toString().endsWith(".json")).toList()) {
                String fn = ss.getFileName().toString();
                String setId = fn.substring(0, fn.length() - 5);
                expectedSetIds.add(setId);

                JsonObject ssObj = parseJsonNoBom(ss);
                JsonObject pl = ssObj.getAsJsonObject("placement");

                assertTrue(placementCfg.has(setId),
                        "CristelLib structure_placement_config.json5 missing set: " + setId);
                JsonObject cPl = placementCfg.getAsJsonObject(setId);
                assertEquals(pl.get("salt").getAsInt(), cPl.get("salt").getAsInt(),
                        "CristelLib salt mismatch for " + setId);
                assertEquals(pl.get("spacing").getAsInt(), cPl.get("spacing").getAsInt(),
                        "CristelLib spacing mismatch for " + setId);
                assertEquals(pl.get("separation").getAsInt(), cPl.get("separation").getAsInt(),
                        "CristelLib separation mismatch for " + setId);

                assertTrue(toggleCfg.has(setId),
                        "CristelLib structure_toggle_config.json5 missing set: " + setId);
                JsonObject cTog = toggleCfg.getAsJsonObject(setId);
                Set<String> expectedMembers = new HashSet<>();
                for (JsonElement stEl : ssObj.getAsJsonArray("structures")) {
                    String sId = stEl.getAsJsonObject().get("structure").getAsString().substring("latexcraft:".length());
                    expectedMembers.add(sId);
                    assertTrue(cTog.has(sId) && cTog.get(sId).getAsBoolean(),
                            "CristelLib toggle config missing or disabled structure " + sId + " in " + setId);
                }
                assertEquals(expectedMembers, cTog.keySet(),
                        "CristelLib toggle config member mismatch for " + setId);
            }
        }
        assertEquals(expectedSetIds, placementCfg.keySet(), "CristelLib placement config extra/missing sets");
        assertEquals(expectedSetIds, toggleCfg.keySet(), "CristelLib toggle config extra/missing sets");
    }

    // -------------------------------------------------------------------------
    // 9. UX Orientation, Door Walkability & 3D Player Reachability to Every Chest & Lectern
    // -------------------------------------------------------------------------

    @Test
    void everyChestLecternFixtureAndDoorFacesOpenWalkableAirAndIsReachable() {
        Set<String> walkableFront = Set.of(
                "minecraft:air",
                "minecraft:structure_void",
                "latexcraft:cell_light_strip",
                "latexcraft:rose_neon_tube",
                "latexcraft:cyan_neon_tube",
                "latexcraft:violet_neon_tube",
                "latexcraft:latex_valve_wheel",
                "latexcraft:latex_goo_trap",
                "latexcraft:pressure_goo_mine",
                "latexcraft:pet_bowl",
                "latexcraft:hanging_goo_tendril",
                "latexcraft:resin_lotus",
                "latexcraft:metallic_fern",
                "latexcraft:glossy_tall_grass",
                "latexcraft:rubber_fern",
                "latexcraft:latex_bulb_plant",
                "latexcraft:black_latex_mushroom"
        );
        Set<String> passableWalk = new HashSet<>(walkableFront);
        passableWalk.addAll(Set.of(
                "latexcraft:reinforced_prison_door",
                "latexcraft:padded_cell_door",
                "latexcraft:goo_reed",
                "latexcraft:latex_shower",
                "minecraft:ladder",
                "minecraft:iron_chain",
                "minecraft:soul_lantern",
                "minecraft:spore_blossom",
                "minecraft:black_banner",
                "minecraft:red_banner"
        ));

        Map<String, List<BlockPosKey>> entrances = Map.of(
                "latex_prison_fortress", List.of(new BlockPosKey(11, 4, 0), new BlockPosKey(13, 4, 0)),
                "latex_cult_outpost", List.of(new BlockPosKey(8, 4, 0)),
                "leviathan_citadel", List.of(new BlockPosKey(15, 4, 0)),
                "extraction_refinery_tower", List.of(new BlockPosKey(8, 4, 1)),
                "ruined_containment_lab", List.of(new BlockPosKey(10, 3, 0)),
                "resin_sanctuary_shrine", List.of(new BlockPosKey(9, 4, 0)),
                "bio_dome_conservatory", List.of(new BlockPosKey(9, 4, 20), new BlockPosKey(10, 4, 20)),
                "conduit_bridge_outpost", List.of(new BlockPosKey(0, 6, 6), new BlockPosKey(26, 6, 6)),
                "crimson_grotto_cathedral", List.of(new BlockPosKey(2, 6, 9)),
                "crystal_resonance_observatory", List.of(new BlockPosKey(9, 6, 17))
        );

        int totalChestsAndLecterns = 0;
        for (ParsedStructure s : structures.values()) {
            // 1. Facing & clearance checks for all directional fixtures & doors
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                BlockPosKey p = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                String bid = pe.name;

                if ("minecraft:chest".equals(bid)
                        || "minecraft:lectern".equals(bid)
                        || "latexcraft:vulcanizer".equals(bid)
                        || "latexcraft:latex_shower".equals(bid)
                        || ("latexcraft:st_andrews_cross".equals(bid) && "lower".equals(pe.props.get("half")))
                        || ("latexcraft:latex_tank_small".equals(bid) && "bottom".equals(pe.props.get("part")))) {
                    int[] d = DIR_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d, s.name + ": invalid facing on " + bid + " at " + p);
                    String front = s.blockId(p.x + d[0], p.y, p.z + d[2]);
                    assertTrue(walkableFront.contains(front),
                            s.name + ": " + bid + " at " + p + " facing=" + pe.props.get("facing") + " blocked by " + front);
                    if ("minecraft:chest".equals(bid) || "minecraft:lectern".equals(bid) || "latexcraft:vulcanizer".equals(bid)) {
                        String frontHead = s.blockId(p.x + d[0], p.y + 1, p.z + d[2]);
                        assertTrue(walkableFront.contains(frontHead),
                                s.name + ": " + bid + " at " + p + " front head-level blocked by " + frontHead);
                    }
                    if ("minecraft:lectern".equals(bid)) {
                        assertTrue(walkableFront.contains(s.blockId(p.x, p.y + 1, p.z)),
                                s.name + ": lectern blocked above at " + p);
                    }
                    if ("latexcraft:latex_shower".equals(bid)) {
                        String back = s.blockId(p.x - d[0], p.y, p.z - d[2]);
                        assertFalse(walkableFront.contains(back),
                                s.name + ": latex_shower at " + p + " has hollow back " + back);
                    }
                } else if (("latexcraft:reinforced_prison_door".equals(bid) || "latexcraft:padded_cell_door".equals(bid))
                        && "lower".equals(pe.props.get("half"))) {
                    int[] d = DIR_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d);
                    for (int mult : new int[]{1, -1}) {
                        for (int dy = 0; dy <= 1; dy++) {
                            String nb = s.blockId(p.x + d[0] * mult, p.y + dy, p.z + d[2] * mult);
                            assertTrue(walkableFront.contains(nb) || nb.endsWith("_stairs"),
                                    s.name + ": door at " + p + " blocked at side=" + mult + " y+" + dy + " by " + nb);
                        }
                    }
                }
            }

            // 2. 3D 2-block-tall player walkability BFS from entrance (or largest connected interior for Phase-4/Track-D structures) -> every chest & lectern must be reachable!
            Set<BlockPosKey> visited = new HashSet<>();
            ArrayDeque<BlockPosKey> queue = new ArrayDeque<>();
            List<BlockPosKey> explicitEntrances = entrances.get(s.name);
            if (explicitEntrances != null) {
                for (BlockPosKey st : explicitEntrances) {
                    assertTrue(canPlayerStand(s, st.x, st.y, st.z, passableWalk),
                            s.name + ": main entrance tile not standable at " + st);
                    if (visited.add(st)) {
                        queue.add(st);
                    }
                }
            } else {
                // Find the largest 3D walkable connected component (interior + approach) and verify all chests/lecterns lie inside it
                Set<BlockPosKey> seenAll = new HashSet<>();
                Set<BlockPosKey> bestComp = Set.of();
                for (int x = 0; x < s.sx; x++) {
                    for (int y = 1; y < s.sy - 1; y++) {
                        for (int z = 0; z < s.sz; z++) {
                            BlockPosKey seed = new BlockPosKey(x, y, z);
                            if (seenAll.contains(seed) || !canPlayerStand(s, x, y, z, passableWalk)) {
                                continue;
                            }
                            Set<BlockPosKey> comp = new HashSet<>();
                            ArrayDeque<BlockPosKey> q2 = new ArrayDeque<>();
                            comp.add(seed);
                            seenAll.add(seed);
                            q2.add(seed);
                            while (!q2.isEmpty()) {
                                BlockPosKey c = q2.poll();
                                if ("minecraft:ladder".equals(s.blockId(c))) {
                                    for (int dy : new int[]{-1, 1}) {
                                        BlockPosKey nb = new BlockPosKey(c.x, c.y + dy, c.z);
                                        if (!comp.contains(nb) && canPlayerStand(s, nb.x, nb.y, nb.z, passableWalk)) {
                                            comp.add(nb);
                                            seenAll.add(nb);
                                            q2.add(nb);
                                        }
                                    }
                                }
                                for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                                    for (int dy : new int[]{0, 1, -1, -2}) {
                                        int nx = c.x + d[0];
                                        int ny = c.y + dy;
                                        int nz = c.z + d[1];
                                        BlockPosKey nb = new BlockPosKey(nx, ny, nz);
                                        if (comp.contains(nb)) {
                                            continue;
                                        }
                                        if (dy == 1 && !passableWalk.contains(s.blockId(c.x, c.y + 2, c.z))) {
                                            continue;
                                        }
                                        if (canPlayerStand(s, nx, ny, nz, passableWalk)) {
                                            comp.add(nb);
                                            seenAll.add(nb);
                                            q2.add(nb);
                                        }
                                    }
                                }
                            }
                            if (comp.size() > bestComp.size()) {
                                bestComp = comp;
                            }
                        }
                    }
                }
                assertFalse(bestComp.isEmpty(), s.name + ": no walkable interior tiles found");
                visited.addAll(bestComp);
            }
            while (!queue.isEmpty()) {
                BlockPosKey c = queue.poll();
                if ("minecraft:ladder".equals(s.blockId(c))) {
                    for (int dy : new int[]{-1, 1}) {
                        BlockPosKey nb = new BlockPosKey(c.x, c.y + dy, c.z);
                        if (!visited.contains(nb) && canPlayerStand(s, nb.x, nb.y, nb.z, passableWalk)) {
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
                        if (dy == 1 && !passableWalk.contains(s.blockId(c.x, c.y + 2, c.z))) {
                            continue;
                        }
                        if (canPlayerStand(s, nx, ny, nz, passableWalk)) {
                            visited.add(nb);
                            queue.add(nb);
                        }
                    }
                }
            }

            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                String bid = e.getValue().palette.name;
                if (!"minecraft:chest".equals(bid) && !"minecraft:lectern".equals(bid)) {
                    continue;
                }
                totalChestsAndLecterns++;
                BlockPosKey t = e.getKey();
                boolean reached = visited.stream().anyMatch(
                        v -> Math.abs(v.x - t.x) + Math.abs(v.z - t.z) <= 2 && Math.abs(v.y - t.y) <= 1
                );
                assertTrue(reached, s.name + ": unreachable " + bid + " at " + t);
            }
        }
        assertTrue(totalChestsAndLecterns >= 57, "Expected >=57 reachable interactive chests/lecterns across 20 structures, got " + totalChestsAndLecterns);
    }

    private static boolean canPlayerStand(ParsedStructure s, int x, int y, int z, Set<String> passableWalk) {
        if (x < 0 || x >= s.sx || y < 1 || y >= s.sy - 1 || z < 0 || z >= s.sz) {
            return false;
        }
        String feet = s.blockId(x, y, z);
        String head = s.blockId(x, y + 1, z);
        String below = s.blockId(x, y - 1, z);
        if ("minecraft:ladder".equals(feet)) {
            return passableWalk.contains(head);
        }
        if (feet.endsWith("_stairs")) {
            return passableWalk.contains(head) && passableWalk.contains(s.blockId(x, y + 2, z));
        }
        return passableWalk.contains(feet) && passableWalk.contains(head) && !"minecraft:air".equals(below);
    }

    // -------------------------------------------------------------------------
    // 10. Chest Loot Table Uniqueness, Pool Hygiene & Roll/Weight Sanity
    // -------------------------------------------------------------------------

    @Test
    void allEightChestLootTablesHaveUniqueIdsWeightsAndZeroPoolDuplicates() throws IOException {
        Path chestsDir = dataRoot.resolve("loot_table/chests");
        Set<String> randomSequences = new HashSet<>();
        List<Path> tables;
        try (Stream<Path> walk = Files.list(chestsDir)) {
            tables = walk.filter(p -> p.toString().endsWith(".json")).sorted().toList();
        }
        assertTrue(tables.size() >= 20, "Expected >=20 top-level themed chest loot tables, got " + tables.size());

        for (Path ltPath : tables) {
            String fn = ltPath.getFileName().toString();
            String stem = fn.substring(0, fn.length() - 5);
            JsonObject obj = parseJsonNoBom(ltPath);

            String seq = obj.get("random_sequence").getAsString();
            assertEquals("latexcraft:chests/" + stem, seq, fn + ": random_sequence must match filename");
            assertTrue(randomSequences.add(seq), "Duplicate random_sequence: " + seq);

            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 2, fn + ": expected >=2 loot pools");
            for (int pi = 0; pi < pools.size(); pi++) {
                JsonObject pool = pools.get(pi).getAsJsonObject();
                JsonElement rollsEl = pool.get("rolls");
                assertNotNull(rollsEl, fn + " pool " + pi + ": missing rolls");
                int rMin;
                int rMax;
                if (rollsEl.isJsonPrimitive()) {
                    rMin = rollsEl.getAsInt();
                    rMax = rMin;
                } else {
                    JsonObject rolls = rollsEl.getAsJsonObject();
                    rMin = rolls.get("min").getAsInt();
                    rMax = rolls.get("max").getAsInt();
                }
                assertTrue(rMin >= 0 && rMax >= 1 && rMin <= rMax,
                        fn + " pool " + pi + ": invalid rolls [" + rMin + ".." + rMax + "]");

                Set<String> poolItems = new HashSet<>();
                for (JsonElement el : pool.getAsJsonArray("entries")) {
                    JsonObject entry = el.getAsJsonObject();
                    String itemName = entry.get("name").getAsString();
                    assertTrue(poolItems.add(itemName), fn + " pool " + pi + ": duplicate item " + itemName);
                    assertTrue(entry.get("weight").getAsInt() > 0, fn + " pool " + pi + ": non-positive weight on " + itemName);
                    assertFalse(itemName.contains("latex_tree_seeds"), fn + ": boss-exclusive seeds leaked");
                }
            }
        }
    }

    private static BlockPosKey rotateHorizontal(BlockPosKey p, int sx, int sz, int rotSteps) {
        return switch (rotSteps & 3) {
            case 0 -> p;
            case 1 -> new BlockPosKey(sz - 1 - p.z, p.y, p.x);          // 90 deg CW (E->S, N->E)
            case 2 -> new BlockPosKey(sx - 1 - p.x, p.y, sz - 1 - p.z); // 180 deg
            case 3 -> new BlockPosKey(p.z, p.y, sx - 1 - p.x);          // 270 deg CW (90 CCW)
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
        return new PlacedBlock(new PaletteEntry(pb.palette.name, Collections.unmodifiableMap(np)), pb.beNbt);
    }

    private static JsonObject parseJson5NoBom(Path path) throws IOException {
        String raw = readUtf8NoBom(path);
        String stripped = raw.replaceAll("(?s)/\\*.*?\\*/", "").replaceAll("(?m)//.*$", "");
        return JsonParser.parseString(stripped).getAsJsonObject();
    }

    // -------------------------------------------------------------------------
    // Minimal Pure-Java MC 26.4 Big-Endian GZIP NBT Reader & Helpers
    // -------------------------------------------------------------------------

    private record BlockPosKey(int x, int y, int z) {
        @Override
        public String toString() {
            return "(" + x + "," + y + "," + z + ")";
        }
    }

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
            return pb == null ? "minecraft:air" : pb.palette.name;
        }

        String blockId(int x, int y, int z) {
            if (x < 0 || x >= sx || y < 0 || y >= sy || z < 0 || z >= sz) {
                return "minecraft:air";
            }
            return blockId(new BlockPosKey(x, y, z));
        }
    }

    @SuppressWarnings("unchecked")
    private static ParsedStructure parseStructureNbt(String name, Path path) throws IOException {
        byte[] gzBytes = Files.readAllBytes(path);
        assertTrue(gzBytes.length > 18 && gzBytes[0] == 0x1F && gzBytes[1] == (byte) 0x8B,
                name + ": invalid GZIP magic bytes");
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(
                new GZIPInputStream(new ByteArrayInputStream(gzBytes))))) {
            byte rootType = in.readByte();
            assertEquals(10, rootType, name + ": NBT root tag must be TAG_Compound (10)");
            in.readUTF(); // root name
            root = (Map<String, Object>) readTagPayload(in, 10);
        }

        int dataVersion = ((Number) root.get("DataVersion")).intValue();
        List<Integer> size = (List<Integer>) root.get("size");
        int sx = size.get(0);
        int sy = size.get(1);
        int sz = size.get(2);

        List<Map<String, Object>> rawPalette = (List<Map<String, Object>>) root.get("palette");
        List<PaletteEntry> palette = new ArrayList<>(rawPalette.size());
        for (Map<String, Object> entry : rawPalette) {
            assertFalse(entry.containsKey("Name"),
                    name + ": legacy palette key 'Name' forbidden in MC 26.4 DataVersion 5136 (use lowercase 'id')");
            assertFalse(entry.containsKey("Properties"),
                    name + ": legacy palette key 'Properties' forbidden in MC 26.4 DataVersion 5136 (use lowercase 'properties')");
            assertTrue(entry.get("id") instanceof String,
                    name + ": MC 26.4 palette entry missing lowercase 'id'");
            String blockName = (String) entry.get("id");
            Map<String, String> props = new HashMap<>();
            if (entry.containsKey("properties")) {
                Map<String, Object> rawProps = (Map<String, Object>) entry.get("properties");
                for (Map.Entry<String, Object> pe : rawProps.entrySet()) {
                    props.put(pe.getKey(), String.valueOf(pe.getValue()));
                }
            }
            palette.add(new PaletteEntry(blockName, Collections.unmodifiableMap(props)));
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
