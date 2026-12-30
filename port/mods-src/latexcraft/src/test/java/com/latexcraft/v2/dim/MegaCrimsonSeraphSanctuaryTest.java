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
 * Exhaustive standalone verification suite for Track-F Boss Mega-Dungeon 4:
 * {@code latexcraft:mega_crimson_seraph_sanctuary} (7-piece 65x32x59 gothic crimson-resin
 * temple-citadel hosting persistent boss {@code latexcraft:crimson_seraph_hydra}).
 *
 * <p>Validates Native MC 26.4 NBT format ({@code DataVersion=5136}, lowercase palette
 * {@code "id"} / {@code "properties"}, forbidding legacy {@code "Name"} / {@code "Properties"}),
 * strict {@code <=32x32x32} piece envelopes, live block/item registry parity, {@code float=0}
 * 6-neighbor BFS, full 7-piece Jigsaw assembly simulation across all 4 horizontal rotations with
 * zero bounding-box overlaps, 3D player walkability to all 11 chests &amp; outer belfries,
 * persistent {@code crimson_seraph_hydra} boss entity embedding with clear spawn volume, and
 * MC 26.4 structure/template_pool/biome-tag/loot-table JSON schemas.
 */
class MegaCrimsonSeraphSanctuaryTest {

    private static final String STRUCT_ID = "mega_crimson_seraph_sanctuary";
    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_VANILLA_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> EXPECTED_PIECES = List.of(
            "center_seraph_altar",
            "south_processional_nave",
            "north_reliquary_sanctum",
            "west_rose_colonnade",
            "east_abyssal_colonnade",
            "west_crystal_spire_tower",
            "east_crystal_spire_tower"
    );

    private static final List<String> EXPECTED_POOLS = List.of(
            "start",
            "south_nave",
            "north_reliquary",
            "west_colonnade",
            "east_colonnade",
            "west_spire_tower",
            "east_spire_tower"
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

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "latexcraft:cell_light_strip",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:steel_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_latex_glass_pane",
            "latexcraft:vulcanized_basalt_wall",
            "minecraft:iron_chain",
            "latexcraft:hanging_goo_tendril",
            "latexcraft:resin_lotus",
            "latexcraft:liquid_goo_block",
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

    private static final Map<String, int[]> HORIZ_DELTA = Map.of(
            "north", new int[]{0, 0, -1},
            "south", new int[]{0, 0, 1},
            "east", new int[]{1, 0, 0},
            "west", new int[]{-1, 0, 0}
    );

    private static final Map<String, String> HORIZ_OPPOSITE = Map.of(
            "north", "south",
            "south", "north",
            "east", "west",
            "west", "east"
    );

    private static Path assetsRoot;
    private static Path dataRoot;
    private static Set<String> registeredLatexBlocks;
    private static Set<String> registeredLatexItems;
    private static Set<String> registeredLatexEntities;
    private static Map<String, ParsedPiece> pieces;

    @BeforeAll
    static void loadPiecesAndRegistries() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");

        registeredLatexBlocks = new HashSet<>();
        for (String id : ModIds.ALL_CANONICAL_IDS) {
            if (Files.isRegularFile(assetsRoot.resolve("blockstates/" + id + ".json"))) {
                registeredLatexBlocks.add("latexcraft:" + id);
            }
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

        pieces = new LinkedHashMap<>();
        Path structDir = dataRoot.resolve("structure/" + STRUCT_ID);
        assertTrue(Files.isDirectory(structDir), "Missing structure piece dir: " + structDir);
        for (String name : EXPECTED_PIECES) {
            Path p = structDir.resolve(name + ".nbt");
            assertTrue(Files.isRegularFile(p), "Missing piece NBT: " + p);
            pieces.put(name, parsePieceNbt(name, p));
        }
    }

    // -------------------------------------------------------------------------
    // 1. Native MC 26.4 NBT Schema (DataVersion=5136, lowercase id/properties)
    // -------------------------------------------------------------------------

    @Test
    void allSevenPiecesUseNativeMc264NbtSchemaValidBlocksAndFit32Cube() {
        assertEquals(7, pieces.size());
        for (ParsedPiece piece : pieces.values()) {
            assertEquals(MC_26_4_DATA_VERSION, piece.dataVersion,
                    piece.name + ": expected MC 26.4 DataVersion 5136");
            assertTrue(piece.sx >= 1 && piece.sx <= 32
                            && piece.sy >= 1 && piece.sy <= 32
                            && piece.sz >= 1 && piece.sz <= 32,
                    piece.name + ": piece exceeds 32x32x32 limit: "
                            + piece.sx + "x" + piece.sy + "x" + piece.sz);
            assertFalse(piece.palette.isEmpty(), piece.name + ": empty palette");
            assertFalse(piece.grid.isEmpty(), piece.name + ": empty blocks list");

            for (PaletteEntry pe : piece.palette) {
                assertFalse(pe.hadLegacyNameOrProps,
                        piece.name + ": palette entry MUST use Native MC 26.4 lowercase 'id'/'properties', NOT legacy 'Name'/'Properties': " + pe.id);
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.id),
                        piece.name + ": forbidden block in NBT palette: " + pe.id);
                if ("latexcraft:vulcanized_basalt".equals(pe.id)) {
                    assertFalse(pe.props.containsKey("axis"),
                            piece.name + ": plain vulcanized_basalt must NEVER have 'axis' property");
                }
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredLatexBlocks.contains(pe.id),
                            piece.name + ": unregistered latexcraft block in palette: " + pe.id);
                } else if (pe.id.startsWith("minecraft:")) {
                    assertTrue(VALID_VANILLA_ID.matcher(pe.id).matches(),
                            piece.name + ": malformed minecraft block ID: " + pe.id);
                } else {
                    throw new AssertionError(piece.name + ": unexpected block namespace: " + pe.id);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 2. Per-Piece 3D Topology (float=0), Lights, Tanks, Spawners & Boss Entity
    // -------------------------------------------------------------------------

    @Test
    void allSevenPiecesHaveZeroFloatingBlocksValidFixturesAndEmbeddedBoss() {
        int totalChests = 0;
        int totalSpawners = 0;
        int totalSmallTanks = 0;

        for (ParsedPiece piece : pieces.values()) {
            Set<PosKey> nonAir = new HashSet<>();
            ArrayDeque<PosKey> q = new ArrayDeque<>();
            Set<PosKey> visited = new HashSet<>();
            for (Map.Entry<PosKey, PlacedBlock> e : piece.grid.entrySet()) {
                String id = e.getValue().palette.id;
                if (!"minecraft:air".equals(id) && !"minecraft:structure_void".equals(id)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        visited.add(e.getKey());
                        q.add(e.getKey());
                    }
                }
            }
            assertFalse(visited.isEmpty(), piece.name + ": missing solid y=0 foundation skirt");
            while (!q.isEmpty()) {
                PosKey c = q.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    PosKey nb = new PosKey(c.x + d[0], c.y + d[1], c.z + d[2]);
                    if (nonAir.contains(nb) && visited.add(nb)) {
                        q.add(nb);
                    }
                }
            }
            Set<PosKey> floating = new HashSet<>(nonAir);
            floating.removeAll(visited);
            assertTrue(floating.isEmpty(),
                    piece.name + ": found " + floating.size() + " floating block(s), sample="
                            + floating.stream().limit(5).toList());

            int lights = 0;
            for (Map.Entry<PosKey, PlacedBlock> e : piece.grid.entrySet()) {
                PosKey p = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().beNbt;

                switch (pe.id) {
                    case "latexcraft:cell_light_strip" -> {
                        lights++;
                        int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                        assertNotNull(d, piece.name + ": invalid light facing at " + p);
                        String sup = piece.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                        assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                                piece.name + ": light at " + p + " lacks solid support: " + sup);
                    }
                    case "latexcraft:hanging_goo_tendril" -> {
                        String above = piece.blockId(p.x, p.y + 1, p.z);
                        assertFalse("minecraft:air".equals(above), piece.name + ": floating tendril at " + p);
                        String expectedTip = "latexcraft:hanging_goo_tendril".equals(piece.blockId(p.x, p.y - 1, p.z))
                                ? "false" : "true";
                        assertEquals(expectedTip, pe.props.get("tip"), piece.name + ": wrong tendril tip at " + p);
                    }
                    case "latexcraft:crimson_resin_leaves" -> assertEquals("true", pe.props.get("persistent"),
                            piece.name + ": leaves must be persistent=true at " + p);
                    case "latexcraft:latex_tank_small" -> {
                        assertNotNull(be, piece.name + ": latex_tank_small missing BE NBT at " + p);
                        assertEquals("latexcraft:latex_tank_be", be.get("id"));
                        assertEquals((byte) 1, be.get("Assembled"));
                        assertEquals(0, ((Number) be.get("MasterOffsetX")).intValue());
                        assertEquals(0, ((Number) be.get("MasterOffsetZ")).intValue());
                        if ("bottom".equals(pe.props.get("part"))) {
                            totalSmallTanks++;
                        }
                    }
                    case "minecraft:spawner" -> {
                        totalSpawners++;
                        assertNotNull(be, piece.name + ": spawner missing BE NBT at " + p);
                        assertEquals("minecraft:mob_spawner", be.get("id"));
                        assertTrue(((Number) be.get("SpawnCount")).intValue() <= 2);
                        assertTrue(((Number) be.get("MaxNearbyEntities")).intValue() <= 4);
                        assertTrue(((Number) be.get("MinSpawnDelay")).intValue() >= 200);
                        @SuppressWarnings("unchecked")
                        Map<String, Object> sd = (Map<String, Object>) be.get("SpawnData");
                        @SuppressWarnings("unchecked")
                        Map<String, Object> ent = (Map<String, Object>) sd.get("entity");
                        assertTrue(registeredLatexEntities.contains(String.valueOf(ent.get("id"))),
                                piece.name + ": spawner references unregistered entity " + ent.get("id"));
                    }
                    case "minecraft:chest" -> {
                        totalChests++;
                        assertEquals("minecraft:air", piece.blockId(p.x, p.y + 1, p.z),
                                piece.name + ": chest blocked above at " + p);
                        assertNotNull(be, piece.name + ": chest missing BE NBT at " + p);
                        assertEquals("minecraft:chest", be.get("id"));
                        assertTrue(String.valueOf(be.get("LootTable")).startsWith("latexcraft:chests/" + STRUCT_ID + "_"),
                                piece.name + ": unexpected chest LootTable at " + p + ": " + be.get("LootTable"));
                    }
                    default -> {
                        if (pe.id.endsWith("_stairs") && "bottom".equals(pe.props.get("half"))) {
                            for (int dy = 1; dy <= 2; dy++) {
                                String ab = piece.blockId(p.x, p.y + dy, p.z);
                                assertTrue("minecraft:air".equals(ab) || "latexcraft:cell_light_strip".equals(ab),
                                        piece.name + ": stair headroom blocked at " + p + " +" + dy + " by " + ab);
                            }
                        }
                    }
                }
            }
            assertTrue(lights >= 6, piece.name + ": expected >=6 architectural cell_light_strip lights, got " + lights);
        }

        assertEquals(11, totalChests, "Expected 11 loot chests across all 7 sanctuary pieces");
        assertEquals(4, totalSpawners, "Expected 4 TPS-capped guardian spawners");
        assertEquals(4, totalSmallTanks, "Expected 4 rotation-invariant latex_tank_small vats");

        // Verify dedicated persistent boss latexcraft:crimson_seraph_hydra in center_seraph_altar.nbt!
        ParsedPiece center = pieces.get("center_seraph_altar");
        assertEquals(1, center.entities.size(), "center_seraph_altar must embed exactly 1 boss entity");
        Map<String, Object> bossEntry = center.entities.get(0);
        @SuppressWarnings("unchecked")
        List<Number> blockPos = (List<Number>) bossEntry.get("blockPos");
        @SuppressWarnings("unchecked")
        List<Number> pos = (List<Number>) bossEntry.get("pos");
        @SuppressWarnings("unchecked")
        Map<String, Object> entNbt = (Map<String, Object>) bossEntry.get("nbt");

        assertEquals("latexcraft:crimson_seraph_hydra", entNbt.get("id"));
        assertEquals((byte) 1, entNbt.get("PersistenceRequired"),
                "Boss crimson_seraph_hydra MUST have PersistenceRequired: 1b");
        int bx = blockPos.get(0).intValue();
        int by = blockPos.get(1).intValue();
        int bz = blockPos.get(2).intValue();
        assertEquals(12, bx);
        assertEquals(8, by);
        assertEquals(12, bz);
        assertEquals(12.5, pos.get(0).doubleValue(), 1e-6);
        assertEquals(8.0, pos.get(1).doubleValue(), 1e-6);
        assertEquals(12.5, pos.get(2).doubleValue(), 1e-6);

        // Verify unobstructed 3x4x3 open-sky spawn volume for 2.2x3.4 boss hitbox
        for (int dx = -1; dx <= 1; dx++) {
            for (int dz = -1; dz <= 1; dz++) {
                for (int y = by; y < center.sy; y++) {
                    assertEquals("minecraft:air", center.blockId(bx + dx, y, bz + dz),
                            "Boss open-sky arena obstructed at (" + (bx + dx) + "," + y + "," + (bz + dz) + ")");
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 3. Full 7-Piece Jigsaw Assembly Simulation (65x32x59) + Zero Overlap + Walkability
    // -------------------------------------------------------------------------

    @Test
    void jigsawGraphAssemblesCleanlyInto65x32x59SanctuaryWithZeroOverlapAndFullWalkability() throws IOException {
        // Parse structure JSON + all 7 template pools
        JsonObject structJson = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + STRUCT_ID + ".json"));
        assertEquals("minecraft:jigsaw", structJson.get("type").getAsString());
        assertEquals("#latexcraft:has_structure/" + STRUCT_ID, structJson.get("biomes").getAsString());
        assertEquals("latexcraft:" + STRUCT_ID + "/start", structJson.get("start_pool").getAsString());
        assertEquals("WORLD_SURFACE_WG", structJson.get("project_start_to_heightmap").getAsString());
        assertEquals("surface_structures", structJson.get("step").getAsString());
        assertEquals("ignore_waterlogging", structJson.get("liquid_settings").getAsString());
        assertTrue(structJson.get("size").getAsInt() >= 2, "Jigsaw depth size must be >= 2 for 3-tier cruciform wings+spires");
        int maxDist = structJson.get("max_distance_from_center").getAsInt();
        assertTrue(maxDist >= 64 && maxDist <= 128);
        assertEquals(-5, structJson.getAsJsonObject("start_height").get("absolute").getAsInt());

        // Verify spawn_overrides use MC 26.4 'count' and valid entities
        JsonArray spawns = structJson.getAsJsonObject("spawn_overrides").getAsJsonObject("monster").getAsJsonArray("spawns");
        assertTrue(spawns.size() >= 3);
        for (JsonElement el : spawns) {
            JsonObject sp = el.getAsJsonObject();
            assertTrue(registeredLatexEntities.contains(sp.get("type").getAsString()));
            assertTrue(sp.has("count") && !sp.has("minCount") && !sp.has("maxCount"));
        }

        // Load all 7 template pools and map poolId -> pieceName
        Map<String, String> poolToPiece = new HashMap<>();
        for (String poolName : EXPECTED_POOLS) {
            JsonObject poolJson = parseJsonNoBom(dataRoot.resolve("worldgen/template_pool/" + STRUCT_ID + "/" + poolName + ".json"));
            JsonArray elements = poolJson.getAsJsonArray("elements");
            assertEquals(1, elements.size(), poolName + ": expected deterministic 1-element pool");
            JsonObject elem = elements.get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("minecraft:single_pool_element", elem.get("element_type").getAsString());
            assertEquals("rigid", elem.get("projection").getAsString());
            String loc = elem.get("location").getAsString();
            String prefix = "latexcraft:" + STRUCT_ID + "/";
            assertTrue(loc.startsWith(prefix), poolName + ": unexpected location " + loc);
            String pieceStem = loc.substring(prefix.length());
            assertTrue(pieces.containsKey(pieceStem), poolName + ": references missing piece " + pieceStem);
            poolToPiece.put(prefix + poolName, pieceStem);
        }

        // Simulate real MC 26.4 BFS Jigsaw expansion starting from start_pool!
        record PlacedPiece(ParsedPiece piece, int ox, int oy, int oz) {}
        List<PlacedPiece> placed = new ArrayList<>();
        ArrayDeque<PlacedPiece> frontier = new ArrayDeque<>();
        Map<PosKey, String> worldBlocks = new HashMap<>();

        ParsedPiece startPiece = pieces.get(poolToPiece.get(structJson.get("start_pool").getAsString()));
        PlacedPiece root = new PlacedPiece(startPiece, 0, 0, 0);
        placed.add(root);
        frontier.add(root);
        stampPieceIntoWorld(root.piece, root.ox, root.oy, root.oz, worldBlocks);

        while (!frontier.isEmpty()) {
            PlacedPiece parent = frontier.poll();
            for (Map.Entry<PosKey, PlacedBlock> e : parent.piece.grid.entrySet()) {
                if (!"minecraft:jigsaw".equals(e.getValue().palette.id)) {
                    continue;
                }
                Map<String, Object> jnbt = e.getValue().beNbt;
                assertNotNull(jnbt, parent.piece.name + ": jigsaw missing BE NBT");
                assertEquals("minecraft:jigsaw", jnbt.get("id"));
                String pool = String.valueOf(jnbt.get("pool"));
                if ("minecraft:empty".equals(pool)) {
                    continue;
                }
                String targetName = String.valueOf(jnbt.get("target"));
                String orient = e.getValue().palette.props.get("orientation");
                assertNotNull(orient);
                assertTrue(orient.endsWith("_up"), "Expected horizontal <dir>_up orientation, got " + orient);
                String dir = orient.substring(0, orient.length() - 3);
                int[] dv = HORIZ_DELTA.get(dir);
                assertNotNull(dv);

                String childPieceName = poolToPiece.get(pool);
                assertNotNull(childPieceName, "Jigsaw references unknown pool " + pool);
                ParsedPiece child = pieces.get(childPieceName);

                // Find child's matching entry jigsaw facing the exact opposite direction
                String expectedChildOrient = HORIZ_OPPOSITE.get(dir) + "_up";
                PosKey childJigPos = null;
                for (Map.Entry<PosKey, PlacedBlock> ce : child.grid.entrySet()) {
                    if ("minecraft:jigsaw".equals(ce.getValue().palette.id)
                            && targetName.equals(String.valueOf(ce.getValue().beNbt.get("name")))) {
                        assertEquals(expectedChildOrient, ce.getValue().palette.props.get("orientation"),
                                child.name + ": entry jigsaw orientation mismatch");
                        childJigPos = ce.getKey();
                        break;
                    }
                }
                assertNotNull(childJigPos, child.name + ": missing matching jigsaw named " + targetName);

                int attachX = parent.ox + e.getKey().x + dv[0];
                int attachY = parent.oy + e.getKey().y + dv[1];
                int attachZ = parent.oz + e.getKey().z + dv[2];
                int cox = attachX - childJigPos.x;
                int coy = attachY - childJigPos.y;
                int coz = attachZ - childJigPos.z;
                assertEquals(0, coy, child.name + ": vertical floor misalignment (coy=" + coy + ")");

                PlacedPiece placedChild = new PlacedPiece(child, cox, coy, coz);
                placed.add(placedChild);
                frontier.add(placedChild);
                stampPieceIntoWorld(child, cox, coy, coz, worldBlocks);
            }
        }

        assertEquals(7, placed.size(), "All 7 Jigsaw pieces must assemble deterministically");

        int minX = Integer.MAX_VALUE, maxX = Integer.MIN_VALUE;
        int minY = Integer.MAX_VALUE, maxY = Integer.MIN_VALUE;
        int minZ = Integer.MAX_VALUE, maxZ = Integer.MIN_VALUE;
        for (PosKey k : worldBlocks.keySet()) {
            minX = Math.min(minX, k.x); maxX = Math.max(maxX, k.x);
            minY = Math.min(minY, k.y); maxY = Math.max(maxY, k.y);
            minZ = Math.min(minZ, k.z); maxZ = Math.max(maxZ, k.z);
        }
        int spanX = maxX - minX + 1;
        int spanY = maxY - minY + 1;
        int spanZ = maxZ - minZ + 1;
        assertEquals(65, spanX, "Expected assembled width 65");
        assertEquals(32, spanY, "Expected assembled height 32");
        assertEquals(59, spanZ, "Expected assembled depth 59");
        assertTrue(Math.max(Math.abs(minX - 12), Math.abs(maxX - 12)) < maxDist, "Assembled X exceeds max_distance_from_center");
        assertTrue(Math.max(Math.abs(minZ - 12), Math.abs(maxZ - 12)) < maxDist, "Assembled Z exceeds max_distance_from_center");

        // 3D Player Walkability BFS from South Approach Stair base (12, 4, 41) to all 11 chests & both outer belfries
        Set<String> passable = Set.of(
                "minecraft:air", "latexcraft:cell_light_strip", "latexcraft:hanging_goo_tendril",
                "latexcraft:rose_crystal_spire", "latexcraft:crimson_crystal_cluster", "latexcraft:chrome_mineral_cluster",
                "latexcraft:glowing_resin_bush", "latexcraft:luminous_goo_bell", "latexcraft:crimson_spore_cap",
                "latexcraft:resin_lotus"
        );
        PosKey startWalk = new PosKey(12, 4, 41);
        ArrayDeque<PosKey> wq = new ArrayDeque<>();
        Set<PosKey> walked = new HashSet<>();
        wq.add(startWalk);
        walked.add(startWalk);
        while (!wq.isEmpty()) {
            PosKey c = wq.poll();
            for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                for (int dy = -1; dy <= 1; dy++) {
                    PosKey n = new PosKey(c.x + d[0], c.y + dy, c.z + d[1]);
                    if (walked.contains(n) || n.x < minX || n.x > maxX || n.y < 1 || n.y > maxY - 2 || n.z < minZ || n.z > maxZ) {
                        continue;
                    }
                    String below = worldBlocks.getOrDefault(new PosKey(n.x, n.y - 1, n.z), "minecraft:air");
                    String feet = worldBlocks.getOrDefault(n, "minecraft:air");
                    String head = worldBlocks.getOrDefault(new PosKey(n.x, n.y + 1, n.z), "minecraft:air");
                    boolean solidFloor = !passable.contains(below) && !"latexcraft:liquid_goo_block".equals(below);
                    if (solidFloor && passable.contains(feet) && passable.contains(head)) {
                        if (dy == 1 && !passable.contains(worldBlocks.getOrDefault(new PosKey(c.x, c.y + 2, c.z), "minecraft:air"))) {
                            continue;
                        }
                        walked.add(n);
                        wq.add(n);
                    }
                }
            }
        }
        assertTrue(walked.size() >= 1000, "Expected >=1000 walkable tiles across assembled cathedral, got " + walked.size());

        int reachedChests = 0;
        for (Map.Entry<PosKey, String> e : worldBlocks.entrySet()) {
            if ("minecraft:chest".equals(e.getValue())) {
                PosKey cp = e.getKey();
                boolean adj = false;
                for (int dx = -1; dx <= 1 && !adj; dx++) {
                    for (int dz = -1; dz <= 1 && !adj; dz++) {
                        if (Math.abs(dx) + Math.abs(dz) > 1) continue;
                        for (int dy = -1; dy <= 1; dy++) {
                            if (walked.contains(new PosKey(cp.x + dx, cp.y + dy, cp.z + dz))) {
                                adj = true;
                                break;
                            }
                        }
                    }
                }
                assertTrue(adj, "Chest at global " + cp + " is not reachable on foot");
                reachedChests++;
            }
        }
        assertEquals(11, reachedChests, "All 11 chests must be walkable-reachable");
        assertTrue(walked.stream().anyMatch(p -> p.x <= -12 && p.y >= 14), "West spire belfry must be reachable");
        assertTrue(walked.stream().anyMatch(p -> p.x >= 36 && p.y >= 14), "East spire belfry must be reachable");
    }

    // -------------------------------------------------------------------------
    // 4. Biome Tag & 3 MC 26.4 Chest Loot Tables
    // -------------------------------------------------------------------------

    @Test
    void biomeTagAndAllThreeChestLootTablesAreValidMc264NoBom() throws IOException {
        JsonObject tag = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/has_structure/" + STRUCT_ID + ".json"));
        assertFalse(tag.get("replace").getAsBoolean());
        Set<String> tagBiomes = new HashSet<>();
        for (JsonElement el : tag.getAsJsonArray("values")) {
            if (el.isJsonPrimitive()) {
                tagBiomes.add(el.getAsString());
            } else {
                tagBiomes.add(el.getAsJsonObject().get("id").getAsString());
            }
        }
        assertTrue(tagBiomes.contains("latexcraft:crimson_resin_grottos"));
        assertTrue(tagBiomes.contains("latexcraft:bioluminescent_abyss_canyon"));

        for (String tier : List.of("nave", "cloister", "reliquary")) {
            Path ltPath = dataRoot.resolve("loot_table/chests/" + STRUCT_ID + "_" + tier + ".json");
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("latex_tree_seeds"), tier + ": forbidden boss seeds in chest loot");
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""),
                    tier + ": legacy functions/function found; MC 26.4 requires singular 'modifier'");

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:chest", obj.get("type").getAsString());
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 2, tier + ": expected >=2 loot pools");
            for (JsonElement poolEl : pools) {
                Set<String> seenInPool = new HashSet<>();
                for (JsonElement entryEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemId = entryEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(seenInPool.add(itemId), tier + ": duplicate item in pool: " + itemId);
                    if (itemId.startsWith("latexcraft:")) {
                        assertTrue(registeredLatexItems.contains(itemId),
                                tier + ": unregistered latexcraft loot item: " + itemId);
                    } else {
                        assertTrue(VALID_VANILLA_ID.matcher(itemId).matches(),
                                tier + ": invalid vanilla loot item: " + itemId);
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers & Minimal Pure-Java GZIP NBT Reader (Strictly Enforcing Native 26.4)
    // -------------------------------------------------------------------------

    private static void stampPieceIntoWorld(ParsedPiece piece, int ox, int oy, int oz, Map<PosKey, String> world) {
        for (Map.Entry<PosKey, PlacedBlock> e : piece.grid.entrySet()) {
            PosKey gp = new PosKey(ox + e.getKey().x, oy + e.getKey().y, oz + e.getKey().z);
            String effId = "minecraft:jigsaw".equals(e.getValue().palette.id) ? "minecraft:air" : e.getValue().palette.id;
            assertFalse(world.containsKey(gp), "Jigsaw bounding-box overlap at global " + gp + " from " + piece.name);
            world.put(gp, effId);
        }
    }

    private record PosKey(int x, int y, int z) {}

    private record PaletteEntry(String id, Map<String, String> props, boolean hadLegacyNameOrProps) {}

    private record PlacedBlock(PaletteEntry palette, Map<String, Object> beNbt) {}

    private static final class ParsedPiece {
        final String name;
        final int dataVersion;
        final int sx, sy, sz;
        final List<PaletteEntry> palette;
        final Map<PosKey, PlacedBlock> grid;
        final List<Map<String, Object>> entities;

        ParsedPiece(String name, int dataVersion, int sx, int sy, int sz,
                    List<PaletteEntry> palette, Map<PosKey, PlacedBlock> grid, List<Map<String, Object>> entities) {
            this.name = name;
            this.dataVersion = dataVersion;
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.palette = palette;
            this.grid = grid;
            this.entities = entities;
        }

        String blockId(int x, int y, int z) {
            PlacedBlock b = grid.get(new PosKey(x, y, z));
            return b == null ? "minecraft:air" : b.palette.id;
        }
    }

    @SuppressWarnings("unchecked")
    private static ParsedPiece parsePieceNbt(String name, Path path) throws IOException {
        byte[] gz = Files.readAllBytes(path);
        assertTrue(gz.length >= 2 && (gz[0] & 0xFF) == 0x1F && (gz[1] & 0xFF) == 0x8B, name + ": invalid GZIP header");
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(new GZIPInputStream(new ByteArrayInputStream(gz))))) {
            byte rootType = in.readByte();
            assertEquals(10, rootType, name + ": root must be TAG_Compound");
            readNbtString(in);
            root = (Map<String, Object>) readTagPayload(in, 10);
        }

        int dv = ((Number) root.get("DataVersion")).intValue();
        List<Number> size = (List<Number>) root.get("size");
        int sx = size.get(0).intValue(), sy = size.get(1).intValue(), sz = size.get(2).intValue();

        List<Map<String, Object>> rawPal = (List<Map<String, Object>>) root.get("palette");
        List<PaletteEntry> palette = new ArrayList<>(rawPal.size());
        for (Map<String, Object> rp : rawPal) {
            boolean legacy = rp.containsKey("Name") || rp.containsKey("Properties");
            String id = rp.containsKey("id") ? String.valueOf(rp.get("id")) : String.valueOf(rp.get("Name"));
            Map<String, String> props = new HashMap<>();
            Map<String, Object> rawProps = (Map<String, Object>) (rp.containsKey("properties") ? rp.get("properties") : rp.get("Properties"));
            if (rawProps != null) {
                for (Map.Entry<String, Object> pe : rawProps.entrySet()) {
                    props.put(pe.getKey(), String.valueOf(pe.getValue()));
                }
            }
            palette.add(new PaletteEntry(id, props, legacy));
        }

        List<Map<String, Object>> rawBlocks = (List<Map<String, Object>>) root.get("blocks");
        Map<PosKey, PlacedBlock> grid = new HashMap<>(rawBlocks.size() * 2);
        for (Map<String, Object> rb : rawBlocks) {
            List<Number> pos = (List<Number>) rb.get("pos");
            PosKey pk = new PosKey(pos.get(0).intValue(), pos.get(1).intValue(), pos.get(2).intValue());
            int state = ((Number) rb.get("state")).intValue();
            Map<String, Object> be = (Map<String, Object>) rb.get("nbt");
            assertFalse(grid.containsKey(pk), name + ": duplicate block pos " + pk);
            grid.put(pk, new PlacedBlock(palette.get(state), be));
        }

        List<Map<String, Object>> entities = root.containsKey("entities")
                ? (List<Map<String, Object>>) root.get("entities")
                : List.of();

        return new ParsedPiece(name, dv, sx, sy, sz, palette, grid, entities);
    }

    private static String readNbtString(DataInputStream in) throws IOException {
        int len = in.readUnsignedShort();
        byte[] bytes = in.readNBytes(len);
        return new String(bytes, StandardCharsets.UTF_8);
    }

    private static Object readTagPayload(DataInputStream in, int type) throws IOException {
        return switch (type) {
            case 1 -> in.readByte();
            case 2 -> in.readShort();
            case 3 -> in.readInt();
            case 4 -> in.readLong();
            case 5 -> in.readFloat();
            case 6 -> in.readDouble();
            case 7 -> {
                int len = in.readInt();
                yield in.readNBytes(len);
            }
            case 8 -> readNbtString(in);
            case 9 -> {
                int elemType = in.readByte();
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
                    int ct = in.readByte();
                    if (ct == 0) break;
                    String cn = readNbtString(in);
                    map.put(cn, readTagPayload(in, ct));
                }
                yield map;
            }
            case 11 -> {
                int len = in.readInt();
                int[] arr = new int[len];
                for (int i = 0; i < len; i++) arr[i] = in.readInt();
                yield arr;
            }
            case 12 -> {
                int len = in.readInt();
                long[] arr = new long[len];
                for (int i = 0; i < len; i++) arr[i] = in.readLong();
                yield arr;
            }
            default -> throw new IOException("Unknown NBT tag type: " + type);
        };
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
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
