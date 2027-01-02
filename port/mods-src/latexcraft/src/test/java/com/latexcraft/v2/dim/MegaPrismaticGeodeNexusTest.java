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
 * Standalone integrity, Native MC 26.4 NBT schema ({@code DataVersion = 5136}, lowercase
 * {@code id}/{@code properties}), 3D structural topology, full 4-rotation 7-piece Jigsaw assembly
 * ({@code 65 x 32 x 65}), end-to-end 3D player walkability, embedded persistent Boss 8
 * ({@code latexcraft:prismatic_geode_matriarch}), subterranean 10-biome tag, and MC 26.4 Age 9+
 * chest loot table verification suite for Wave v1.0.64 Boss Mega-Dungeon #10:
 * {@code latexcraft:mega_prismatic_geode_nexus}.
 */
class MegaPrismaticGeodeNexusTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final String STRUCTURE_ID = "mega_prismatic_geode_nexus";
    private static final String BOSS_ENTITY_ID = "latexcraft:prismatic_geode_matriarch";
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> EXPECTED_PIECES = List.of(
            "core_prismatic_resonance",
            "south_crystal_antechamber",
            "north_matriarch_sanctum",
            "east_amethyst_gallery",
            "west_rose_quartz_gallery",
            "east_prismatic_observatory",
            "west_resonance_reliquary"
    );

    private static final List<String> EXPECTED_POOLS = List.of(
            "start",
            "south_antechamber",
            "north_sanctum",
            "east_gallery",
            "west_gallery",
            "east_observatory",
            "west_reliquary"
    );

    private static final Set<String> EXPECTED_10_BIOMES = Set.of(
            "latexcraft:velvet_rubber_forest",
            "latexcraft:metallic_canopy_glades",
            "latexcraft:latex_basin",
            "latexcraft:crimson_resin_grottos",
            "latexcraft:rubber_wastes",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:bioluminescent_abyss_canyon",
            "latexcraft:obsidian_spire_highlands",
            "latexcraft:amethyst_crystal_savanna",
            "latexcraft:pearlescent_latex_marsh",
            "latexcraft:bioluminescent_geode_caverns",
            "latexcraft:obsidian_magma_abyss"
    );

    private static final Set<String> FORBIDDEN_MULTI_COLUMN_TANKS = Set.of(
            "latexcraft:latex_tank_medium",
            "latexcraft:latex_tank_large",
            "latexcraft:latex_tank_giant"
    );

    private static final Set<String> FORBIDDEN_BOSS_TREE_BLOCKS = Set.of(
            "latexcraft:latex_tree_seeds",
            "latexcraft:latex_tree_sapling",
            "latexcraft:latex_tree_fruit_block"
    );

    private static final Set<String> FORBIDDEN_LOW_TIER_LOOT = Set.of(
            "minecraft:stick",
            "minecraft:torch",
            "minecraft:dirt",
            "minecraft:cobblestone",
            "minecraft:rotten_flesh",
            "minecraft:bone",
            "minecraft:string",
            "latexcraft:latex_tree_seeds"
    );

    private static final Set<String> BAR_BLOCKS = Set.of(
            "latexcraft:industrial_steel_railing",
            "latexcraft:steel_prison_bars",
            "latexcraft:latex_prison_bars",
            "latexcraft:rubber_prison_bars"
    );

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:jigsaw",
            "latexcraft:cell_light_strip",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:industrial_steel_railing",
            "latexcraft:steel_prison_bars",
            "latexcraft:tinted_containment_glass",
            "latexcraft:containment_glass",
            "latexcraft:rose_stained_glass_window",
            "latexcraft:violet_stained_glass_window",
            "latexcraft:glowing_goo_glass_tank_block",
            "latexcraft:obsidian_balustrade_railing"
    );

    private static final Set<String> VALID_LIQUIDS = Set.of(
            "latexcraft:liquid_goo_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:black_liquid_latex_block"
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

    private static final List<String> FACING_RING = List.of("north", "east", "south", "west");

    private static Path assetsRoot;
    private static Path dataRoot;
    private static Set<String> registeredLatexBlocks;
    private static Set<String> registeredLatexItems;
    private static Set<String> registeredLatexEntities;
    private static Map<String, ParsedTemplate> templates;
    private static Map<String, String> poolToTemplate;

    @BeforeAll
    static void loadAllGeodeNexusArtifacts() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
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

        templates = new LinkedHashMap<>();
        Path pieceDir = dataRoot.resolve("structure/" + STRUCTURE_ID);
        assertTrue(Files.isDirectory(pieceDir), "Missing structure piece directory: " + pieceDir);
        for (String pieceId : EXPECTED_PIECES) {
            Path nbtPath = pieceDir.resolve(pieceId + ".nbt");
            assertTrue(Files.isRegularFile(nbtPath), "Missing piece NBT: " + nbtPath);
            templates.put(pieceId, parseNativeMc264Nbt(pieceId, nbtPath));
        }

        poolToTemplate = new LinkedHashMap<>();
        Path poolDir = dataRoot.resolve("worldgen/template_pool/" + STRUCTURE_ID);
        assertTrue(Files.isDirectory(poolDir), "Missing template_pool directory: " + poolDir);
        for (String poolName : EXPECTED_POOLS) {
            Path poolPath = poolDir.resolve(poolName + ".json");
            assertTrue(Files.isRegularFile(poolPath), "Missing template pool JSON: " + poolPath);
            JsonObject obj = parseJsonNoBom(poolPath);
            assertEquals("minecraft:empty", obj.get("fallback").getAsString());
            JsonArray elements = obj.getAsJsonArray("elements");
            assertNotNull(elements);
            assertFalse(elements.isEmpty());
            JsonObject elem = elements.get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("minecraft:single_pool_element", elem.get("element_type").getAsString());
            assertEquals("rigid", elem.get("projection").getAsString());
            String loc = elem.get("location").getAsString();
            assertTrue(loc.startsWith("latexcraft:" + STRUCTURE_ID + "/"),
                    "Unexpected pool element location: " + loc);
            String targetPiece = loc.substring(("latexcraft:" + STRUCTURE_ID + "/").length());
            assertTrue(templates.containsKey(targetPiece),
                    "Template pool " + poolName + " references missing piece: " + loc);
            poolToTemplate.put("latexcraft:" + STRUCTURE_ID + "/" + poolName, targetPiece);
        }
    }

    // -------------------------------------------------------------------------
    // 1. Native MC 26.4 NBT Standard (DataVersion=5136, lowercase id/properties)
    // -------------------------------------------------------------------------

    @Test
    void allSevenPiecesUseNativeMc264SchemaWithin32CubeAndValidRegisteredBlocks() throws IOException {
        Path pieceDir = dataRoot.resolve("structure/" + STRUCTURE_ID);
        long actualNbtCount;
        try (Stream<Path> walk = Files.list(pieceDir)) {
            actualNbtCount = walk.filter(p -> p.toString().endsWith(".nbt")).count();
        }
        assertEquals(EXPECTED_PIECES.size(), actualNbtCount, "Unexpected number of .nbt pieces");

        for (ParsedTemplate t : templates.values()) {
            assertEquals(MC_26_4_DATA_VERSION, t.dataVersion, t.id + ": must use MC 26.4 DataVersion 5136");
            assertTrue(t.sx > 0 && t.sx <= 32 && t.sy > 0 && t.sy <= 32 && t.sz > 0 && t.sz <= 32,
                    t.id + ": piece dimensions exceed 32x32x32 (" + t.sx + "x" + t.sy + "x" + t.sz + ")");
            assertFalse(t.palette.isEmpty(), t.id + ": empty palette");
            assertFalse(t.grid.isEmpty(), t.id + ": empty blocks list");

            for (int i = 0; i < t.palette.size(); i++) {
                PaletteEntry pe = t.palette.get(i);
                assertFalse(pe.hasLegacyNameOrProps,
                        t.id + " palette[" + i + "]: legacy 'Name'/'Properties' forbidden in MC 26.4 (use 'id'/'properties')");
                assertNotNull(pe.id, t.id + " palette[" + i + "]: missing lowercase 'id'");
                assertFalse(FORBIDDEN_MULTI_COLUMN_TANKS.contains(pe.id),
                        t.id + ": multi-column tank forbidden in Jigsaw NBT: " + pe.id);
                assertFalse(FORBIDDEN_BOSS_TREE_BLOCKS.contains(pe.id),
                        t.id + ": boss-exclusive tree block forbidden: " + pe.id);
                if ("latexcraft:vulcanized_basalt".equals(pe.id)) {
                    assertFalse(pe.properties.containsKey("axis"),
                            t.id + ": plain vulcanized_basalt must never carry 'axis' property");
                }
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredLatexBlocks.contains(pe.id),
                            t.id + ": unregistered latexcraft block in palette: " + pe.id);
                    String blockName = pe.id.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("blockstates/" + blockName + ".json")),
                            t.id + ": missing blockstate JSON for " + pe.id);
                } else if (pe.id.startsWith("minecraft:")) {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.id).matches(),
                            t.id + ": malformed vanilla block ID: " + pe.id);
                    assertFalse("minecraft:chain".equals(pe.id),
                            t.id + ": MC 26.4 renamed minecraft:chain to minecraft:iron_chain");
                } else {
                    throw new AssertionError(t.id + ": unexpected namespace: " + pe.id);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 2. Zero Floating Blocks, Solid Supports, Tanks, Spawners & Embedded Boss 8
    // -------------------------------------------------------------------------

    @Test
    void allSevenPiecesHaveZeroFloatingBlocksValidBlockEntitiesAndEmbeddedPersistentMatriarchBoss() {
        int totalChests = 0;
        int totalSpawners = 0;
        int totalSmallTanks = 0;

        for (ParsedTemplate t : templates.values()) {
            Set<BlockPosKey> nonAir = new HashSet<>();
            ArrayDeque<BlockPosKey> q = new ArrayDeque<>();
            Set<BlockPosKey> vis = new HashSet<>();
            for (Map.Entry<BlockPosKey, PlacedBlock> e : t.grid.entrySet()) {
                if (!"minecraft:air".equals(e.getValue().palette.id)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        vis.add(e.getKey());
                        q.add(e.getKey());
                    }
                }
            }
            assertEquals(t.sx * t.sz, vis.size(), t.id + ": expected full solid y=0 foundation base");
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
                    t.id + ": found " + (nonAir.size() - vis.size()) + " floating/disconnected blocks");

            for (Map.Entry<BlockPosKey, PlacedBlock> e : t.grid.entrySet()) {
                BlockPosKey p = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().beNbt;

                if (BAR_BLOCKS.contains(pe.id)) {
                    boolean conn = "true".equals(pe.properties.get("north"))
                            || "true".equals(pe.properties.get("south"))
                            || "true".equals(pe.properties.get("east"))
                            || "true".equals(pe.properties.get("west"));
                    assertTrue(conn, t.id + ": isolated bar/railing at " + p);
                } else if ("latexcraft:cell_light_strip".equals(pe.id)) {
                    int[] d = OPPOSITE_DELTA.get(pe.properties.get("facing"));
                    assertNotNull(d, t.id + ": invalid cell_light_strip facing at " + p);
                    String sup = t.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            t.id + ": weak support for cell_light_strip at " + p + " (" + sup + ")");
                } else if (pe.id.endsWith("_stairs") && "bottom".equals(pe.properties.get("half"))) {
                    assertEquals("minecraft:air", t.blockId(p.x, p.y + 1, p.z), t.id + ": stair blocked at " + p + "+1");
                    assertEquals("minecraft:air", t.blockId(p.x, p.y + 2, p.z), t.id + ": stair blocked at " + p + "+2");
                } else if ("latexcraft:latex_tank_small".equals(pe.id)) {
                    assertNotNull(be, t.id + ": latex_tank_small missing BE NBT at " + p);
                    assertEquals("latexcraft:latex_tank_be", be.get("id"));
                    assertEquals((byte) 1, be.get("Assembled"));
                    assertEquals(0, be.get("MasterOffsetX"));
                    assertEquals(0, be.get("MasterOffsetZ"));
                    assertTrue(Set.of("goo", "white_latex", "black_latex").contains(pe.properties.get("liquid")),
                            t.id + ": invalid tank liquid at " + p);
                    if ("bottom".equals(pe.properties.get("part"))) {
                        totalSmallTanks++;
                        assertEquals("latexcraft:latex_tank_small", t.blockId(p.x, p.y + 1, p.z));
                    }
                } else if ("minecraft:spawner".equals(pe.id)) {
                    totalSpawners++;
                    assertNotNull(be, t.id + ": spawner missing BE NBT at " + p);
                    assertEquals("minecraft:mob_spawner", be.get("id"));
                    int spawnCount = ((Number) be.get("SpawnCount")).intValue();
                    int maxNearby = ((Number) be.get("MaxNearbyEntities")).intValue();
                    int minDelay = ((Number) be.get("MinSpawnDelay")).intValue();
                    assertTrue(spawnCount >= 1 && spawnCount <= 2, t.id + ": unsafe SpawnCount " + spawnCount);
                    assertTrue(maxNearby >= 1 && maxNearby <= 4, t.id + ": unsafe MaxNearbyEntities " + maxNearby);
                    assertTrue(minDelay >= 200, t.id + ": unsafe MinSpawnDelay " + minDelay);
                    @SuppressWarnings("unchecked")
                    Map<String, Object> sd = (Map<String, Object>) be.get("SpawnData");
                    @SuppressWarnings("unchecked")
                    Map<String, Object> ent = (Map<String, Object>) sd.get("entity");
                    String entId = String.valueOf(ent.get("id"));
                    assertTrue(registeredLatexEntities.contains(entId),
                            t.id + ": spawner references unregistered entity: " + entId);
                } else if ("minecraft:chest".equals(pe.id)) {
                    totalChests++;
                    assertEquals("minecraft:air", t.blockId(p.x, p.y + 1, p.z), t.id + ": chest blocked above at " + p);
                    int[] fd = DIR_DELTA.get(pe.properties.get("facing"));
                    assertNotNull(fd, t.id + ": invalid chest facing at " + p);
                    assertEquals("minecraft:air", t.blockId(p.x + fd[0], p.y, p.z + fd[2]),
                            t.id + ": chest front blocked at " + p);
                    assertNotNull(be, t.id + ": chest missing BE NBT at " + p);
                    assertEquals("minecraft:chest", be.get("id"));
                    String lt = String.valueOf(be.get("LootTable"));
                    assertTrue(lt.startsWith("latexcraft:chests/v64/" + STRUCTURE_ID + "_"),
                            t.id + ": unexpected chest LootTable: " + lt);
                } else if ("minecraft:jigsaw".equals(pe.id)) {
                    assertNotNull(be, t.id + ": jigsaw missing BE NBT at " + p);
                    assertEquals("minecraft:jigsaw", be.get("id"));
                    assertNotNull(be.get("name"));
                    assertNotNull(be.get("target"));
                    assertNotNull(be.get("pool"));
                    assertEquals("minecraft:air", be.get("final_state"));
                    assertEquals("aligned", be.get("joint"));
                }
            }
        }

        assertEquals(11, totalChests, "Expected 11 Age 9+ loot chests across the Geode Nexus wings");
        assertEquals(6, totalSpawners, "Expected 6 TPS-capped spawners across the 6 perimeter wings");
        assertEquals(6, totalSmallTanks, "Expected 6 pre-assembled rotation-invariant small tanks");

        // Embedded Dedicated Boss 8 (2.2x3.2 hovering crystal cave queen) in core_prismatic_resonance.nbt
        ParsedTemplate core = templates.get("core_prismatic_resonance");
        assertNotNull(core);
        assertEquals(1, core.entities.size(), "Central Prismatic Resonance Core must embed exactly 1 Boss 8 entity");
        ParsedEntity boss = core.entities.get(0);
        assertEquals(BOSS_ENTITY_ID, boss.nbt.get("id"), "Expected embedded prismatic_geode_matriarch boss");
        assertEquals((byte) 1, boss.nbt.get("PersistenceRequired"),
                "Embedded Boss 8 MUST set PersistenceRequired=1b so it never despawns");
        assertEquals(13, boss.blockPos.x);
        assertEquals(4, boss.blockPos.y);
        assertEquals(13, boss.blockPos.z);

        // Verify massive unobstructed 9x16x9 arena dome around Boss 8 (far exceeding 7x12x7 requirement!)
        for (int dx = -4; dx <= 4; dx++) {
            for (int dz = -4; dz <= 4; dz++) {
                assertFalse("minecraft:air".equals(core.blockId(13 + dx, 3, 13 + dz)),
                        "Missing solid resonance core floor under Matriarch at dx=" + dx + " dz=" + dz);
                for (int dy = 4; dy <= 19; dy++) {
                    assertEquals("minecraft:air", core.blockId(13 + dx, dy, 13 + dz),
                            "Matriarch Boss 8 spawn dome obstructed at (" + (13 + dx) + "," + dy + "," + (13 + dz) + ")");
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 3. Full 4-Rotation (0/90/180/270 deg) 7-Piece Jigsaw Assembly & 3D Walkability
    // -------------------------------------------------------------------------

    @Test
    void fullSevenPieceJigsawAssemblySpans65x32x65WithZeroOverlapsAndReachesAllElevenChestsOnAllRotations() {
        Set<String> passable = Set.of(
                "minecraft:air",
                "latexcraft:cell_light_strip",
                "latexcraft:reinforced_prison_door",
                "latexcraft:rose_neon_tube",
                "latexcraft:cyan_neon_tube",
                "latexcraft:violet_neon_tube",
                "latexcraft:weeping_crystal_curtain",
                "latexcraft:dripping_latex_stalactite"
        );
        Set<String> nonStandFloor = new HashSet<>(passable);
        nonStandFloor.addAll(VALID_LIQUIDS);

        for (int baseRot = 0; baseRot < 4; baseRot++) {
            List<int[]> placedBoxes = new ArrayList<>();
            Map<BlockPosKey, String> worldGrid = new HashMap<>(64000);
            List<BlockPosKey> worldChests = new ArrayList<>();
            List<BlockPosKey> bossPositions = new ArrayList<>();

            assembleRecursive("core_prismatic_resonance", 0, 0, 0, baseRot, 0, 2,
                    placedBoxes, worldGrid, worldChests, bossPositions);

            assertEquals(7, placedBoxes.size(), "rot=" + (baseRot * 90) + ": expected all 7 pieces assembled");
            assertEquals(11, worldChests.size(), "rot=" + (baseRot * 90) + ": expected 11 loot chests");
            assertEquals(1, bossPositions.size(), "rot=" + (baseRot * 90) + ": expected 1 embedded boss");
            assertFalse(worldGrid.containsValue("minecraft:jigsaw"),
                    "rot=" + (baseRot * 90) + ": leftover unreplaced minecraft:jigsaw block");

            int minX = placedBoxes.stream().mapToInt(b -> b[0]).min().orElseThrow();
            int minY = placedBoxes.stream().mapToInt(b -> b[1]).min().orElseThrow();
            int minZ = placedBoxes.stream().mapToInt(b -> b[2]).min().orElseThrow();
            int maxX = placedBoxes.stream().mapToInt(b -> b[3]).max().orElseThrow();
            int maxY = placedBoxes.stream().mapToInt(b -> b[4]).max().orElseThrow();
            int maxZ = placedBoxes.stream().mapToInt(b -> b[5]).max().orElseThrow();

            assertEquals(65, maxX - minX + 1, "rot=" + (baseRot * 90) + ": expected 65-block X span");
            assertEquals(32, maxY - minY + 1, "rot=" + (baseRot * 90) + ": expected 32-block Y span");
            assertEquals(65, maxZ - minZ + 1, "rot=" + (baseRot * 90) + ": expected 65-block Z span");

            BlockPosKey start = bossPositions.get(0);
            assertTrue(isStandable(worldGrid, start.x, start.y, start.z, passable, nonStandFloor),
                    "rot=" + (baseRot * 90) + ": boss resonance core center not standable");

            Set<BlockPosKey> visited = new HashSet<>();
            ArrayDeque<BlockPosKey> queue = new ArrayDeque<>();
            visited.add(start);
            queue.add(start);
            while (!queue.isEmpty()) {
                BlockPosKey c = queue.poll();
                for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                    for (int dy : new int[]{0, 1, -1}) {
                        int nx = c.x + d[0];
                        int ny = c.y + dy;
                        int nz = c.z + d[1];
                        BlockPosKey nb = new BlockPosKey(nx, ny, nz);
                        if (visited.contains(nb)) {
                            continue;
                        }
                        if (dy == 1 && !passable.contains(worldGrid.getOrDefault(
                                new BlockPosKey(c.x, c.y + 2, c.z), "minecraft:air"))) {
                            continue;
                        }
                        if (isStandable(worldGrid, nx, ny, nz, passable, nonStandFloor)) {
                            visited.add(nb);
                            queue.add(nb);
                        }
                    }
                }
            }

            assertTrue(visited.size() >= 1500,
                    "rot=" + (baseRot * 90) + ": unexpectedly small walkable area (" + visited.size() + ")");
            long upperGalleryAndDomeTiles = visited.stream().filter(v -> v.y >= 10).count();
            assertTrue(upperGalleryAndDomeTiles >= 250,
                    "rot=" + (baseRot * 90) + ": upper choir balcony & dome Story 2 decks unreachable ("
                            + upperGalleryAndDomeTiles + ")");

            for (BlockPosKey cp : worldChests) {
                boolean reached = visited.stream().anyMatch(
                        v -> Math.abs(v.x - cp.x) + Math.abs(v.z - cp.z) <= 2 && Math.abs(v.y - cp.y) <= 1
                );
                assertTrue(reached, "rot=" + (baseRot * 90) + ": unreachable loot chest at " + cp);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 4. Worldgen Structure JSON, 10-Biome Tag & 4 Age 9+ v64 Chest Loot Tables
    // -------------------------------------------------------------------------

    @Test
    void worldgenStructureTenBiomeTagAndAge9ChestLootTablesAreValidMc264() throws IOException {
        Path structPath = dataRoot.resolve("worldgen/structure/" + STRUCTURE_ID + ".json");
        assertTrue(Files.isRegularFile(structPath), "Missing structure JSON: " + structPath);
        JsonObject st = parseJsonNoBom(structPath);
        assertEquals("minecraft:jigsaw", st.get("type").getAsString());
        assertEquals("#latexcraft:has_structure/" + STRUCTURE_ID, st.get("biomes").getAsString());
        assertEquals("latexcraft:" + STRUCTURE_ID + "/start", st.get("start_pool").getAsString());
        assertEquals("underground_structures", st.get("step").getAsString());
        assertEquals("encapsulate", st.get("terrain_adaptation").getAsString());
        assertEquals("ignore_waterlogging", st.get("liquid_settings").getAsString());
        assertEquals(6, st.get("dimension_padding").getAsInt());
        assertEquals(2, st.get("size").getAsInt());
        int maxDist = st.get("max_distance_from_center").getAsInt();
        assertTrue(maxDist >= 48 && maxDist <= 128, "Invalid max_distance_from_center: " + maxDist);

        // Verify subterranean placement sits strictly inside latex_dimension (min_y=0, sea_level=64)
        JsonObject sh = st.getAsJsonObject("start_height");
        assertEquals("minecraft:uniform", sh.get("type").getAsString());
        int minY = sh.getAsJsonObject("min_inclusive").get("absolute").getAsInt();
        int maxY = sh.getAsJsonObject("max_inclusive").get("absolute").getAsInt();
        assertTrue(minY >= 6 && maxY + 32 <= 56,
                "Subterranean geode nexus Y span [" + minY + ".." + (maxY + 32)
                        + "] must sit safely above bedrock (Y>=6) and beneath sea_level=64");

        JsonArray spawns = st.getAsJsonObject("spawn_overrides").getAsJsonObject("monster").getAsJsonArray("spawns");
        assertTrue(spawns.size() >= 3);
        for (JsonElement el : spawns) {
            JsonObject sp = el.getAsJsonObject();
            String entId = sp.get("type").getAsString();
            assertTrue(registeredLatexEntities.contains(entId), "Unregistered spawn_override entity: " + entId);
            assertTrue(sp.has("count"), "MC 26.4 spawn_override must use 'count'");
            assertFalse(sp.has("minCount") || sp.has("maxCount"), "Legacy minCount/maxCount forbidden");
        }

        // 10-Biome Subterranean Tag JSON ("replace": false)
        Path tagPath = dataRoot.resolve("tags/worldgen/biome/has_structure/" + STRUCTURE_ID + ".json");
        assertTrue(Files.isRegularFile(tagPath), "Missing 10-biome tag JSON: " + tagPath);
        JsonObject tagObj = parseJsonNoBom(tagPath);
        assertFalse(tagObj.get("replace").getAsBoolean());
        Set<String> tagBiomes = new HashSet<>();
        for (JsonElement el : tagObj.getAsJsonArray("values")) {
            tagBiomes.add(el.getAsString());
        }
        com.latexcraft.v3.V3TestRegistrySupport.assertValidExpandedBiomeTag(
                EXPECTED_10_BIOMES, tagBiomes, dataRoot, STRUCTURE_ID);

        // 4 Age 9+ Curated Chest Loot Tables under chests/v64/
        List<String> stems = List.of(
                STRUCTURE_ID + "_vestibule",
                STRUCTURE_ID + "_gallery",
                STRUCTURE_ID + "_sanctum",
                STRUCTURE_ID + "_treasury"
        );
        for (String stem : stems) {
            Path ltPath = dataRoot.resolve("loot_table/chests/v64/" + stem + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing chest loot table: " + ltPath);
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss seeds leaked into " + stem);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""),
                    "Legacy functions/function found in MC 26.4 loot table: " + stem);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:chest", obj.get("type").getAsString());
            assertEquals("latexcraft:chests/v64/" + stem, obj.get("random_sequence").getAsString());
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 2);
            Set<String> seenAcrossTable = new HashSet<>();
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    JsonObject entry = eEl.getAsJsonObject();
                    String itemId = entry.get("name").getAsString();
                    assertFalse(FORBIDDEN_LOW_TIER_LOOT.contains(itemId),
                            stem + ": low-tier filler or forbidden item in Age 9+ boss loot: " + itemId);
                    assertTrue(seenAcrossTable.add(itemId),
                            stem + ": duplicate item across/within pools: " + itemId);
                    assertTrue(entry.get("weight").getAsInt() > 0, stem + ": non-positive weight for " + itemId);
                    if (itemId.startsWith("latexcraft:")) {
                        assertTrue(registeredLatexItems.contains(itemId),
                                stem + ": unregistered latexcraft item: " + itemId);
                    } else {
                        assertTrue(VALID_MINECRAFT_ID.matcher(itemId).matches(),
                                stem + ": malformed vanilla item: " + itemId);
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Jigsaw Assembly & Rotation Helpers
    // -------------------------------------------------------------------------

    private void assembleRecursive(
            String pieceId,
            int ox,
            int oy,
            int oz,
            int rot,
            int depth,
            int maxDepth,
            List<int[]> placedBoxes,
            Map<BlockPosKey, String> worldGrid,
            List<BlockPosKey> worldChests,
            List<BlockPosKey> bossPositions
    ) {
        ParsedTemplate t = templates.get(pieceId);
        assertNotNull(t);
        int rsx = (rot % 2 == 0) ? t.sx : t.sz;
        int rsz = (rot % 2 == 0) ? t.sz : t.sx;
        int[] bbox = new int[]{ox, oy, oz, ox + rsx - 1, oy + t.sy - 1, oz + rsz - 1};

        for (int[] ob : placedBoxes) {
            boolean ov = bbox[0] <= ob[3] && bbox[3] >= ob[0]
                    && bbox[1] <= ob[4] && bbox[4] >= ob[1]
                    && bbox[2] <= ob[5] && bbox[5] >= ob[2];
            assertFalse(ov, "Bounding-box overlap when placing " + pieceId);
        }
        placedBoxes.add(bbox);

        List<JigsawJoint> outgoing = new ArrayList<>();
        for (Map.Entry<BlockPosKey, PlacedBlock> e : t.grid.entrySet()) {
            BlockPosKey rp = rotateHorizontal(e.getKey(), t.sx, t.sz, rot);
            BlockPosKey wp = new BlockPosKey(ox + rp.x, oy + rp.y, oz + rp.z);
            PaletteEntry pe = e.getValue().palette;
            if ("minecraft:jigsaw".equals(pe.id)) {
                String orient = rotateOrientation(pe.properties.get("orientation"), rot);
                Map<String, Object> be = e.getValue().beNbt;
                worldGrid.put(wp, String.valueOf(be.get("final_state")));
                outgoing.add(new JigsawJoint(wp, orient,
                        String.valueOf(be.get("name")),
                        String.valueOf(be.get("target")),
                        String.valueOf(be.get("pool"))));
            } else {
                worldGrid.put(wp, pe.id);
                if ("minecraft:chest".equals(pe.id)) {
                    worldChests.add(wp);
                }
            }
        }
        for (ParsedEntity ent : t.entities) {
            BlockPosKey rp = rotateHorizontal(ent.blockPos, t.sx, t.sz, rot);
            bossPositions.add(new BlockPosKey(ox + rp.x, oy + rp.y, oz + rp.z));
        }

        if (depth >= maxDepth) {
            return;
        }

        for (JigsawJoint j : outgoing) {
            if ("minecraft:empty".equals(j.pool)) {
                continue;
            }
            String childPiece = poolToTemplate.get(j.pool);
            assertNotNull(childPiece, "Unresolved pool on jigsaw: " + j.pool);
            String front = j.orientation.split("_")[0];
            int[] fDelta = DIR_DELTA.get(front);
            int tx = j.pos.x + fDelta[0];
            int ty = j.pos.y + fDelta[1];
            int tz = j.pos.z + fDelta[2];
            String wantedOrient = rotateFacingCw(front, 2) + "_up";

            ParsedTemplate ct = templates.get(childPiece);
            boolean snapped = false;
            for (int crot = 0; crot < 4 && !snapped; crot++) {
                for (Map.Entry<BlockPosKey, PlacedBlock> ce : ct.grid.entrySet()) {
                    if (!"minecraft:jigsaw".equals(ce.getValue().palette.id)) {
                        continue;
                    }
                    Map<String, Object> cbe = ce.getValue().beNbt;
                    if (!j.target.equals(String.valueOf(cbe.get("name")))) {
                        continue;
                    }
                    String corient = rotateOrientation(ce.getValue().palette.properties.get("orientation"), crot);
                    if (wantedOrient.equals(corient)) {
                        BlockPosKey crp = rotateHorizontal(ce.getKey(), ct.sx, ct.sz, crot);
                        assembleRecursive(childPiece, tx - crp.x, ty - crp.y, tz - crp.z, crot,
                                depth + 1, maxDepth, placedBoxes, worldGrid, worldChests, bossPositions);
                        snapped = true;
                        break;
                    }
                }
            }
            assertTrue(snapped, "Failed to snap child piece " + childPiece + " onto " + pieceId + " at " + j.pos);
        }
    }

    private static boolean isStandable(
            Map<BlockPosKey, String> worldGrid,
            int x,
            int y,
            int z,
            Set<String> passable,
            Set<String> nonStandFloor
    ) {
        String feet = worldGrid.getOrDefault(new BlockPosKey(x, y, z), "minecraft:air");
        String head = worldGrid.getOrDefault(new BlockPosKey(x, y + 1, z), "minecraft:air");
        String below = worldGrid.getOrDefault(new BlockPosKey(x, y - 1, z), "minecraft:air");
        if (feet.endsWith("_stairs")) {
            String head2 = worldGrid.getOrDefault(new BlockPosKey(x, y + 2, z), "minecraft:air");
            return passable.contains(head) && passable.contains(head2);
        }
        return passable.contains(feet) && passable.contains(head) && !nonStandFloor.contains(below);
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
        int idx = FACING_RING.indexOf(facing);
        return idx < 0 ? facing : FACING_RING.get((idx + (rotSteps & 3)) & 3);
    }

    private static String rotateOrientation(String orient, int rotSteps) {
        String[] parts = orient.split("_");
        return rotateFacingCw(parts[0], rotSteps) + "_" + parts[1];
    }

    // -------------------------------------------------------------------------
    // Native MC 26.4 Pure-Java Big-Endian GZIP NBT Reader
    // -------------------------------------------------------------------------

    private record BlockPosKey(int x, int y, int z) {}

    private record PaletteEntry(String id, Map<String, String> properties, boolean hasLegacyNameOrProps) {}

    private record PlacedBlock(PaletteEntry palette, Map<String, Object> beNbt) {}

    private record ParsedEntity(List<Double> pos, BlockPosKey blockPos, Map<String, Object> nbt) {}

    private record JigsawJoint(BlockPosKey pos, String orientation, String name, String target, String pool) {}

    private static final class ParsedTemplate {
        final String id;
        final int dataVersion;
        final int sx;
        final int sy;
        final int sz;
        final List<PaletteEntry> palette;
        final Map<BlockPosKey, PlacedBlock> grid;
        final List<ParsedEntity> entities;

        ParsedTemplate(
                String id,
                int dataVersion,
                int sx,
                int sy,
                int sz,
                List<PaletteEntry> palette,
                Map<BlockPosKey, PlacedBlock> grid,
                List<ParsedEntity> entities
        ) {
            this.id = id;
            this.dataVersion = dataVersion;
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.palette = palette;
            this.grid = grid;
            this.entities = entities;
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
    private static ParsedTemplate parseNativeMc264Nbt(String id, Path path) throws IOException {
        byte[] gz = Files.readAllBytes(path);
        assertTrue(gz.length > 18 && gz[0] == 0x1F && gz[1] == (byte) 0x8B, id + ": invalid GZIP magic");
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(
                new GZIPInputStream(new ByteArrayInputStream(gz))))) {
            assertEquals(10, in.readUnsignedByte(), id + ": root tag must be TAG_Compound");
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
        for (Map<String, Object> pe : rawPalette) {
            boolean legacy = pe.containsKey("Name") || pe.containsKey("Properties");
            String bid = pe.get("id") instanceof String s ? s : null;
            Map<String, String> props = new HashMap<>();
            if (pe.get("properties") instanceof Map<?, ?> rawProps) {
                for (Map.Entry<?, ?> kv : rawProps.entrySet()) {
                    props.put(String.valueOf(kv.getKey()), String.valueOf(kv.getValue()));
                }
            }
            palette.add(new PaletteEntry(bid, Collections.unmodifiableMap(props), legacy));
        }

        List<Map<String, Object>> rawBlocks = (List<Map<String, Object>>) root.get("blocks");
        Map<BlockPosKey, PlacedBlock> grid = new HashMap<>(rawBlocks.size() * 2);
        for (Map<String, Object> blk : rawBlocks) {
            List<Integer> pos = (List<Integer>) blk.get("pos");
            BlockPosKey key = new BlockPosKey(pos.get(0), pos.get(1), pos.get(2));
            int state = ((Number) blk.get("state")).intValue();
            Map<String, Object> beNbt = (Map<String, Object>) blk.get("nbt");
            grid.put(key, new PlacedBlock(palette.get(state), beNbt));
        }

        List<ParsedEntity> entities = new ArrayList<>();
        if (root.get("entities") instanceof List<?> rawEnts) {
            for (Object o : rawEnts) {
                Map<String, Object> em = (Map<String, Object>) o;
                List<Double> pos = (List<Double>) em.get("pos");
                List<Integer> bpos = (List<Integer>) em.get("blockPos");
                Map<String, Object> nbt = (Map<String, Object>) em.get("nbt");
                entities.add(new ParsedEntity(pos, new BlockPosKey(bpos.get(0), bpos.get(1), bpos.get(2)), nbt));
            }
        }

        return new ParsedTemplate(id, dataVersion, sx, sy, sz, palette, grid, entities);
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
                byte[] arr = new byte[in.readInt()];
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
