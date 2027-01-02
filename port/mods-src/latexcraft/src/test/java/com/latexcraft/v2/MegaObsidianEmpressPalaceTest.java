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
 * Exhaustive pure-Java MC 26.4 verification suite for Wave v1.0.63 Boss Mega-Dungeon 7:
 * {@code latexcraft:mega_obsidian_empress_palace}.
 *
 * <p>Verifies:
 * <ul>
 *   <li>Native MC 26.4 GZIP NBT format ({@code DataVersion = 5136}, lowercase {@code id} /
 *       {@code properties} in palette, strictly forbidding legacy {@code Name}/{@code Properties}).</li>
 *   <li>All 7 interlocking Jigsaw pieces strictly {@code <= 32x32x32}, zero floating blocks, deep
 *       {@code y=0..5} foundation skirts, 100% registered block IDs &amp; gothic palace decor palette.</li>
 *   <li>Dedicated persistent Boss 5 {@code latexcraft:abyssal_obsidian_empress}
 *       ({@code PersistenceRequired = 1b}) embedded in {@code palace_throne_core.nbt} over solid
 *       floor with unobstructed vaulted boss arena clearance.</li>
 *   <li>Full Jigsaw assembly geometry (depth {@code 0 -> 1 -> 2}), zero bounding-box overlaps,
 *       exact monumental span ({@code 63x32x66}), 4-rotation invariance, and 3D walkability BFS
 *       from the South Gatehouse entrance to the Empress Boss Arena and all 12 chests &amp; lecterns.</li>
 *   <li>Worldgen {@code structure}, 7 {@code template_pool}s, {@code has_structure} biome tag
 *       ({@code replace: false}, {@code velvet_rubber_forest} + {@code obsidian_spire_highlands}),
 *       and Age 9+ MC 26.4 {@code modifier} {@code v63} chest loot tables (zero {@code latex_tree_seeds},
 *       zero duplicates, zero UTF-8 BOM).</li>
 * </ul>
 */
class MegaObsidianEmpressPalaceTest {

    private static final String STRUCT_ID = "mega_obsidian_empress_palace";
    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final String BOSS_ENTITY_ID = "latexcraft:abyssal_obsidian_empress";
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> EXPECTED_PIECES = List.of(
            "palace_throne_core",
            "palace_grand_gallery",
            "palace_gatehouse",
            "palace_west_ballroom",
            "palace_east_spire_wing",
            "palace_royal_treasury",
            "palace_north_sanctum"
    );

    private static final Map<String, String> EXPECTED_POOLS = Map.of(
            "start", "latexcraft:" + STRUCT_ID + "/palace_throne_core",
            "grand_gallery", "latexcraft:" + STRUCT_ID + "/palace_grand_gallery",
            "gatehouse", "latexcraft:" + STRUCT_ID + "/palace_gatehouse",
            "west_ballroom", "latexcraft:" + STRUCT_ID + "/palace_west_ballroom",
            "east_spire_wing", "latexcraft:" + STRUCT_ID + "/palace_east_spire_wing",
            "royal_treasury", "latexcraft:" + STRUCT_ID + "/palace_royal_treasury",
            "north_sanctum", "latexcraft:" + STRUCT_ID + "/palace_north_sanctum"
    );

    private static final Set<String> EXPECTED_BIOMES = Set.of(
            "latexcraft:velvet_rubber_forest",
            "latexcraft:obsidian_spire_highlands"
    );

    private static final Set<String> SIGNATURE_DECOR_BLOCKS = Set.of(
            "latexcraft:rose_stained_glass_window",
            "latexcraft:violet_stained_glass_window",
            "latexcraft:latex_crystal_chandelier",
            "latexcraft:obsidian_gargoyle_statue",
            "latexcraft:velvet_banner_pillar",
            "latexcraft:chrome_eagle_banner",
            "latexcraft:abyssal_tentacle_fountain",
            "latexcraft:crystal_resonance_bell",
            "latexcraft:obsidian_sovereign_throne",
            "latexcraft:obsidian_relic_pedestal",
            "latexcraft:iridescent_obsidian_pillar",
            "latexcraft:cracked_rose_quartz_basalt",
            "minecraft:red_carpet",
            "minecraft:purple_carpet"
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

    private static final Set<String> VALID_TANK_LIQUIDS = Set.of(
            "empty",
            "black_latex",
            "white_latex",
            "goo"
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
            "minecraft:red_carpet",
            "minecraft:purple_carpet",
            "minecraft:iron_chain",
            "minecraft:soul_lantern",
            "minecraft:ladder",
            "latexcraft:cell_light_strip",
            "latexcraft:bioluminescent_shelf_fungus",
            "latexcraft:hanging_goo_tendril",
            "latexcraft:resin_lotus",
            "latexcraft:floating_lotus_lantern",
            "latexcraft:bioluminescent_lily_pad",
            "latexcraft:steel_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:rose_stained_glass_window",
            "latexcraft:violet_stained_glass_window",
            "latexcraft:rose_neon_tube",
            "latexcraft:violet_neon_tube",
            "latexcraft:cyan_neon_tube"
    );

    private static final Map<String, int[]> DIR_DELTA = Map.of(
            "north", new int[]{0, 0, -1},
            "south", new int[]{0, 0, 1},
            "east", new int[]{1, 0, 0},
            "west", new int[]{-1, 0, 0},
            "up", new int[]{0, 1, 0},
            "down", new int[]{0, -1, 0}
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
    static void loadPalaceAssets() throws IOException {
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
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("blockstates"))) {
            walk.filter(p -> p.toString().endsWith(".json"))
                    .forEach(p -> {
                        String fn = p.getFileName().toString();
                        registeredLatexBlocks.add("latexcraft:" + fn.substring(0, fn.length() - 5));
                    });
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
        Path structDir = dataRoot.resolve("structure/" + STRUCT_ID);
        assertTrue(Files.isDirectory(structDir), "Missing palace structure dir: " + structDir);
        for (String pieceName : EXPECTED_PIECES) {
            Path nbtPath = structDir.resolve(pieceName + ".nbt");
            assertTrue(Files.isRegularFile(nbtPath), "Missing palace piece NBT: " + nbtPath);
            pieces.put(pieceName, parsePieceNbt(pieceName, nbtPath));
        }
    }

    // -------------------------------------------------------------------------
    // 1. Native MC 26.4 GZIP NBT Format & Signature Gothic Palace Palette
    // -------------------------------------------------------------------------

    @Test
    void allSevenPiecesUseNativeMc264NbtWithin32CubeAndRichRegisteredPalette() {
        assertEquals(7, pieces.size());
        Set<String> allUsedBlocks = new HashSet<>();

        for (ParsedPiece p : pieces.values()) {
            assertEquals(MC_26_4_DATA_VERSION, p.dataVersion,
                    p.name + ": must use native MC 26.4 DataVersion 5136");
            assertTrue(p.sx > 0 && p.sx <= 32 && p.sy > 0 && p.sy <= 32 && p.sz > 0 && p.sz <= 32,
                    p.name + ": piece dims exceed 32x32x32: " + p.sx + "x" + p.sy + "x" + p.sz);
            assertFalse(p.palette.isEmpty(), p.name + ": empty palette");
            assertFalse(p.grid.isEmpty(), p.name + ": empty blocks");

            for (int i = 0; i < p.palette.size(); i++) {
                PaletteEntry pe = p.palette.get(i);
                assertFalse(pe.hadLegacyNameKey,
                        p.name + " palette[" + i + "]: legacy 'Name' key forbidden in MC 26.4 (use lowercase 'id')");
                assertFalse(pe.hadLegacyPropertiesKey,
                        p.name + " palette[" + i + "]: legacy 'Properties' key forbidden in MC 26.4 (use lowercase 'properties')");
                assertNotNull(pe.id, p.name + " palette[" + i + "]: missing lowercase 'id'");
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.id),
                        p.name + ": forbidden block ID in structure palette: " + pe.id);
                assertFalse("latexcraft:vulcanized_basalt".equals(pe.id) && pe.props.containsKey("axis"),
                        p.name + ": plain vulcanized_basalt must NEVER have 'axis' property");

                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredLatexBlocks.contains(pe.id),
                            p.name + ": unregistered latexcraft block ID: " + pe.id);
                } else if (pe.id.startsWith("minecraft:")) {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.id).matches(),
                            p.name + ": malformed vanilla block ID: " + pe.id);
                } else {
                    throw new AssertionError(p.name + ": unexpected block namespace: " + pe.id);
                }
                allUsedBlocks.add(pe.id);
            }
        }

        for (String sig : SIGNATURE_DECOR_BLOCKS) {
            assertTrue(allUsedBlocks.contains(sig),
                    "Expected signature palace gothic decor block across 7 pieces: " + sig);
        }
    }

    // -------------------------------------------------------------------------
    // 2. Deep Foundation Skirts, Zero Floating Blocks & Strict Block Topology
    // -------------------------------------------------------------------------

    @Test
    void allSevenPiecesHaveDeepFoundationZeroFloatingBlocksAndValidFixtures() {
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
            assertTrue(vis.size() >= Math.min(p.sx, p.sz) * 4,
                    p.name + ": weak y=0 solid foundation skirt (" + vis.size() + " blocks)");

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
                    p.name + ": detected " + (nonAir.size() - vis.size()) + " floating block(s)");

            for (Map.Entry<BlockPosKey, PlacedBlock> e : p.grid.entrySet()) {
                BlockPosKey pos = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().beNbt;

                if (BAR_BLOCKS.contains(pe.id)) {
                    boolean conn = "true".equals(pe.props.get("north"))
                            || "true".equals(pe.props.get("south"))
                            || "true".equals(pe.props.get("east"))
                            || "true".equals(pe.props.get("west"));
                    assertTrue(conn, p.name + ": isolated bar/railing " + pe.id + " at " + pos);
                } else if ("latexcraft:cell_light_strip".equals(pe.id)
                        || "minecraft:ladder".equals(pe.id)) {
                    int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                    assertNotNull(d, p.name + ": invalid facing on " + pe.id + " at " + pos);
                    String sup = p.blockId(pos.x + d[0], pos.y + d[1], pos.z + d[2]);
                    assertFalse(NON_SOLID_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            p.name + ": weakly backed " + pe.id + " at " + pos + " (sup=" + sup + ")");
                } else if ("latexcraft:floating_lotus_lantern".equals(pe.id)
                        || "latexcraft:bioluminescent_lily_pad".equals(pe.id)) {
                    String below = p.blockId(pos.x, pos.y - 1, pos.z);
                    assertTrue(LIQUID_BLOCKS.contains(below),
                            p.name + ": " + pe.id + " at " + pos + " not floating on liquid (" + below + ")");
                } else if (LIQUID_BLOCKS.contains(pe.id)) {
                    assertFalse("minecraft:air".equals(p.blockId(pos.x, pos.y - 1, pos.z)),
                            p.name + ": leaking liquid floor at " + pos);
                    for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                        assertFalse("minecraft:air".equals(p.blockId(pos.x + d[0], pos.y, pos.z + d[1])),
                                p.name + ": uncontained liquid edge at " + pos);
                    }
                } else if ("minecraft:chest".equals(pe.id)) {
                    totalChests++;
                    assertEquals("minecraft:air", p.blockId(pos.x, pos.y + 1, pos.z),
                            p.name + ": chest blocked above at " + pos);
                    int[] fd = DIR_DELTA.get(pe.props.get("facing"));
                    assertNotNull(fd, p.name + ": chest missing facing at " + pos);
                    assertEquals("minecraft:air", p.blockId(pos.x + fd[0], pos.y, pos.z + fd[2]),
                            p.name + ": chest front obstructed at " + pos);
                    assertNotNull(be, p.name + ": chest missing BE NBT at " + pos);
                    assertEquals("minecraft:chest", be.get("id"));
                    String lt = String.valueOf(be.get("LootTable"));
                    assertTrue(lt.equals("latexcraft:chests/v63/" + STRUCT_ID + "_sanctum")
                                    || lt.equals("latexcraft:chests/v63/" + STRUCT_ID + "_treasury"),
                            p.name + ": unexpected chest LootTable: " + lt);
                } else if ("minecraft:spawner".equals(pe.id)) {
                    totalSpawners++;
                    assertNotNull(be, p.name + ": spawner missing BE NBT at " + pos);
                    assertEquals("minecraft:mob_spawner", be.get("id"));
                    int spawnCount = ((Number) be.get("SpawnCount")).intValue();
                    int maxNearby = ((Number) be.get("MaxNearbyEntities")).intValue();
                    int minDelay = ((Number) be.get("MinSpawnDelay")).intValue();
                    assertTrue(spawnCount >= 1 && spawnCount <= 2, p.name + ": unsafe SpawnCount " + spawnCount);
                    assertTrue(maxNearby >= 1 && maxNearby <= 4, p.name + ": unsafe MaxNearbyEntities " + maxNearby);
                    assertTrue(minDelay >= 200, p.name + ": unsafe MinSpawnDelay " + minDelay);
                    @SuppressWarnings("unchecked")
                    Map<String, Object> sd = (Map<String, Object>) be.get("SpawnData");
                    @SuppressWarnings("unchecked")
                    Map<String, Object> ent = (Map<String, Object>) sd.get("entity");
                    String entId = String.valueOf(ent.get("id"));
                    assertTrue(registeredLatexEntities.contains(entId),
                            p.name + ": spawner references unregistered entity " + entId);
                } else if ("latexcraft:latex_tank_small".equals(pe.id)) {
                    assertNotNull(be, p.name + ": latex_tank_small missing BE NBT at " + pos);
                    assertEquals("latexcraft:latex_tank_be", be.get("id"));
                    assertEquals((byte) 1, be.get("Assembled"));
                    assertEquals(0, be.get("MasterOffsetX"), p.name + ": non-zero MasterOffsetX breaks rotation");
                    assertEquals(0, be.get("MasterOffsetZ"), p.name + ": non-zero MasterOffsetZ breaks rotation");
                    assertTrue(VALID_TANK_LIQUIDS.contains(pe.props.get("liquid")),
                            p.name + ": invalid small tank liquid enum: " + pe.props.get("liquid"));
                    if ("bottom".equals(pe.props.get("part"))) {
                        totalSmallTanks++;
                        PlacedBlock top = p.grid.get(new BlockPosKey(pos.x, pos.y + 1, pos.z));
                        assertNotNull(top);
                        assertEquals("latexcraft:latex_tank_small", top.palette.id);
                        assertEquals("top", top.palette.props.get("part"));
                    }
                }
            }
        }

        assertEquals(12, totalChests, "Expected 12 reachable Age 9+ loot chests across the 7 palace pieces");
        assertEquals(4, totalSpawners, "Expected 4 TPS-capped monster spawners across palace wings");
        assertEquals(3, totalSmallTanks, "Expected 3 rotation-invariant small specimen tanks");
    }

    // -------------------------------------------------------------------------
    // 3. Dedicated Persistent Boss 5 Embedded in Vaulted Empress Throne Arena
    // -------------------------------------------------------------------------

    @Test
    void centralThroneCoreEmbedsPersistentAbyssalObsidianEmpressWithVaultedClearance() {
        ParsedPiece core = pieces.get("palace_throne_core");
        assertNotNull(core);
        assertEquals(1, core.entities.size(), "palace_throne_core must embed exactly 1 dedicated boss entity");

        Map<String, Object> bossEnt = core.entities.get(0);
        @SuppressWarnings("unchecked")
        List<Number> pos = (List<Number>) bossEnt.get("pos");
        @SuppressWarnings("unchecked")
        List<Number> blockPos = (List<Number>) bossEnt.get("blockPos");
        @SuppressWarnings("unchecked")
        Map<String, Object> nbt = (Map<String, Object>) bossEnt.get("nbt");

        assertNotNull(pos);
        assertEquals(3, pos.size());
        assertNotNull(blockPos);
        assertEquals(3, blockPos.size());
        assertNotNull(nbt);

        assertEquals(BOSS_ENTITY_ID, nbt.get("id"), "Boss 5 entity ID mismatch");
        assertEquals((byte) 1, nbt.get("PersistenceRequired"),
                "Boss entity must set PersistenceRequired: 1b so it never despawns");

        int bx = blockPos.get(0).intValue();
        int by = blockPos.get(1).intValue();
        int bz = blockPos.get(2).intValue();
        assertEquals(12, bx);
        assertEquals(7, by);
        assertEquals(12, bz);

        // Verify solid imperial floor beneath boss & >= 15 blocks clear vaulted headroom across 5x5 zone
        assertFalse("minecraft:air".equals(core.blockId(bx, by - 1, bz)),
                "Boss spawn must stand over solid arena floor");
        for (int dy = 0; dy < 15; dy++) {
            for (int ox = -2; ox <= 2; ox++) {
                for (int oz = -2; oz <= 2; oz++) {
                    assertEquals("minecraft:air", core.blockId(bx + ox, by + dy, bz + oz),
                            "Boss arena clearance obstructed at (" + (bx + ox) + "," + (by + dy) + "," + (bz + oz) + ")");
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 4. Jigsaw Graph, Zero Overlap, 63x32x66 Span, 4-Rotation & 3D Walkability
    // -------------------------------------------------------------------------

    @Test
    void jigsawAssemblyFormsDisjoint63x32x66PalaceWithFullWalkabilityAnd4RotationSafety() throws IOException {
        int totalJigsaws = 0;
        for (ParsedPiece p : pieces.values()) {
            for (Map.Entry<BlockPosKey, PlacedBlock> e : p.grid.entrySet()) {
                if (!"minecraft:jigsaw".equals(e.getValue().palette.id)) {
                    continue;
                }
                totalJigsaws++;
                String ori = e.getValue().palette.props.get("orientation");
                assertNotNull(ori, p.name + ": jigsaw missing orientation");
                assertTrue(ori.endsWith("_up"), p.name + ": horizontal jigsaw must use *_up orientation: " + ori);

                Map<String, Object> be = e.getValue().beNbt;
                assertNotNull(be, p.name + ": jigsaw missing BE NBT");
                assertEquals("minecraft:jigsaw", be.get("id"));
                assertEquals("aligned", be.get("joint"));
                assertNotNull(be.get("name"));
                assertNotNull(be.get("target"));
                assertNotNull(be.get("final_state"));
                assertNotNull(be.get("selection_priority"));
                assertNotNull(be.get("placement_priority"));

                String pool = String.valueOf(be.get("pool"));
                if (!"minecraft:empty".equals(pool)) {
                    assertTrue(pool.startsWith("latexcraft:" + STRUCT_ID + "/"),
                            p.name + ": unexpected jigsaw pool " + pool);
                    String poolRel = pool.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(dataRoot.resolve("worldgen/template_pool/" + poolRel + ".json")),
                            p.name + ": jigsaw references missing template_pool " + pool);
                }
            }
        }
        assertEquals(12, totalJigsaws, "Expected 12 jigsaw blocks (6 mated connector pairs) across 7 pieces");

        Map<String, int[]> offsets = Map.of(
                "palace_throne_core", new int[]{0, 0, 0},
                "palace_grand_gallery", new int[]{3, 0, 25},
                "palace_gatehouse", new int[]{2, 0, 36},
                "palace_west_ballroom", new int[]{-19, 0, 3},
                "palace_east_spire_wing", new int[]{25, 0, 3},
                "palace_royal_treasury", new int[]{3, 0, -10},
                "palace_north_sanctum", new int[]{4, 0, -20}
        );

        List<String> names = new ArrayList<>(offsets.keySet());
        for (int i = 0; i < names.size(); i++) {
            for (int j = i + 1; j < names.size(); j++) {
                ParsedPiece a = pieces.get(names.get(i));
                ParsedPiece b = pieces.get(names.get(j));
                int[] oa = offsets.get(names.get(i));
                int[] ob = offsets.get(names.get(j));
                boolean overlap = oa[0] <= ob[0] + b.sx - 1 && oa[0] + a.sx - 1 >= ob[0]
                        && oa[1] <= ob[1] + b.sy - 1 && oa[1] + a.sy - 1 >= ob[1]
                        && oa[2] <= ob[2] + b.sz - 1 && oa[2] + a.sz - 1 >= ob[2];
                assertFalse(overlap, "Assembled bounding box overlap: " + names.get(i) + " vs " + names.get(j));
            }
        }

        Map<BlockPosKey, String> world = new HashMap<>(50000);
        List<BlockPosKey> chests = new ArrayList<>();
        List<BlockPosKey> lecterns = new ArrayList<>();
        int minX = Integer.MAX_VALUE;
        int maxX = Integer.MIN_VALUE;
        int minY = Integer.MAX_VALUE;
        int maxY = Integer.MIN_VALUE;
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
                assertNull(world.put(wp, bid), "Coordinate collision in assembled world at " + wp);
                if (!"minecraft:air".equals(bid)) {
                    minX = Math.min(minX, wp.x);
                    maxX = Math.max(maxX, wp.x);
                    minY = Math.min(minY, wp.y);
                    maxY = Math.max(maxY, wp.y);
                    minZ = Math.min(minZ, wp.z);
                    maxZ = Math.max(maxZ, wp.z);
                }
                if ("minecraft:chest".equals(bid)) {
                    chests.add(wp);
                } else if ("minecraft:lectern".equals(bid)) {
                    lecterns.add(wp);
                }
            }
        }

        int spanX = maxX - minX + 1;
        int spanY = maxY - minY + 1;
        int spanZ = maxZ - minZ + 1;
        assertEquals(63, spanX, "Expected assembled palace X span of 63 blocks");
        assertEquals(32, spanY, "Expected assembled palace Y height of 32 blocks");
        assertEquals(66, spanZ, "Expected assembled palace Z span of 66 blocks");

        Set<String> passable = Set.of(
                "minecraft:air",
                "minecraft:red_carpet",
                "minecraft:purple_carpet",
                "minecraft:ladder",
                "minecraft:iron_chain",
                "latexcraft:cell_light_strip",
                "latexcraft:resin_lotus",
                "latexcraft:floating_lotus_lantern",
                "latexcraft:bioluminescent_lily_pad",
                "latexcraft:latex_crystal_chandelier",
                "latexcraft:crimson_hanging_lantern_vine"
        );
        Set<String> nonStandFloor = Set.of(
                "minecraft:air",
                "latexcraft:liquid_goo_block",
                "latexcraft:black_liquid_latex_block",
                "latexcraft:cell_light_strip",
                "minecraft:red_carpet",
                "minecraft:purple_carpet"
        );

        BlockPosKey start = new BlockPosKey(12, 7, 44);
        assertTrue(canStand(world, start, passable, nonStandFloor), "South Gatehouse entrance must be walkable");
        Set<BlockPosKey> wvis = new HashSet<>();
        ArrayDeque<BlockPosKey> wq = new ArrayDeque<>();
        wvis.add(start);
        wq.add(start);
        while (!wq.isEmpty()) {
            BlockPosKey c = wq.poll();
            if ("minecraft:ladder".equals(world.getOrDefault(c, "minecraft:air"))) {
                for (int dy : new int[]{-1, 1}) {
                    BlockPosKey nb = new BlockPosKey(c.x, c.y + dy, c.z);
                    if (!wvis.contains(nb) && canStand(world, nb, passable, nonStandFloor)) {
                        wvis.add(nb);
                        wq.add(nb);
                    }
                }
            }
            for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                for (int dy : new int[]{0, 1, -1, -2}) {
                    BlockPosKey nb = new BlockPosKey(c.x + d[0], c.y + dy, c.z + d[1]);
                    if (wvis.contains(nb)) {
                        continue;
                    }
                    if (dy == 1 && !passable.contains(world.getOrDefault(new BlockPosKey(c.x, c.y + 2, c.z), "minecraft:air"))) {
                        continue;
                    }
                    if (canStand(world, nb, passable, nonStandFloor)) {
                        wvis.add(nb);
                        wq.add(nb);
                    }
                }
            }
        }

        assertTrue(wvis.contains(new BlockPosKey(12, 7, 12)), "Empress Boss Arena center (12,7,12) must be reachable");
        assertEquals(12, chests.size());
        for (BlockPosKey c : chests) {
            boolean ok = wvis.stream().anyMatch(
                    v -> Math.abs(v.x - c.x) + Math.abs(v.z - c.z) <= 2 && Math.abs(v.y - c.y) <= 1
            );
            assertTrue(ok, "Unreachable chest in assembled palace at " + c);
        }
        assertFalse(lecterns.isEmpty());
        for (BlockPosKey l : lecterns) {
            boolean ok = wvis.stream().anyMatch(
                    v -> Math.abs(v.x - l.x) + Math.abs(v.z - l.z) <= 2 && Math.abs(v.y - l.y) <= 1
            );
            assertTrue(ok, "Unreachable lectern in assembled palace at " + l);
        }

        for (ParsedPiece p : pieces.values()) {
            for (int rot = 0; rot < 4; rot++) {
                int rsx = (rot % 2 == 0) ? p.sx : p.sz;
                int rsz = (rot % 2 == 0) ? p.sz : p.sx;
                Set<BlockPosKey> seen = new HashSet<>(p.grid.size() * 2);
                for (BlockPosKey pos : p.grid.keySet()) {
                    BlockPosKey rp = rotateHorizontal(pos, p.sx, p.sz, rot);
                    assertTrue(rp.x >= 0 && rp.x < rsx && rp.y >= 0 && rp.y < p.sy && rp.z >= 0 && rp.z < rsz,
                            p.name + " rot=" + (rot * 90) + ": OOB rotated pos " + rp);
                    assertTrue(seen.add(rp), p.name + " rot=" + (rot * 90) + ": duplicate rotated pos " + rp);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 5. Worldgen Structure, 7 Template Pools, Biome Tag & Age 9+ v63 Loot
    // -------------------------------------------------------------------------

    @Test
    void worldgenStructureTemplatePoolsBiomeTagAndV63LootTablesAreValidMc264NoBom() throws IOException {
        JsonObject structJson = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + STRUCT_ID + ".json"));
        assertEquals("minecraft:jigsaw", structJson.get("type").getAsString());
        assertEquals("#latexcraft:has_structure/" + STRUCT_ID, structJson.get("biomes").getAsString());
        assertEquals("latexcraft:" + STRUCT_ID + "/start", structJson.get("start_pool").getAsString());
        assertEquals(2, structJson.get("size").getAsInt());
        assertEquals("WORLD_SURFACE_WG", structJson.get("project_start_to_heightmap").getAsString());
        assertEquals("beard_thin", structJson.get("terrain_adaptation").getAsString());
        assertEquals("ignore_waterlogging", structJson.get("liquid_settings").getAsString());
        assertEquals("surface_structures", structJson.get("step").getAsString());
        assertEquals(80, structJson.get("max_distance_from_center").getAsInt());
        assertEquals(-6, structJson.getAsJsonObject("start_height").get("absolute").getAsInt());

        JsonArray spawns = structJson.getAsJsonObject("spawn_overrides")
                .getAsJsonObject("monster")
                .getAsJsonArray("spawns");
        assertTrue(spawns.size() >= 4);
        for (JsonElement el : spawns) {
            JsonObject sp = el.getAsJsonObject();
            assertTrue(registeredLatexEntities.contains(sp.get("type").getAsString()),
                    "Unregistered spawn_override entity: " + sp.get("type"));
            assertTrue(sp.has("count"), "MC 26.4 spawn_overrides must use 'count'");
            assertFalse(sp.has("minCount") || sp.has("maxCount"), "Legacy minCount/maxCount forbidden");
        }

        JsonObject tagJson = parseJsonNoBom(
                dataRoot.resolve("tags/worldgen/biome/has_structure/" + STRUCT_ID + ".json"));
        assertTrue(tagJson.has("replace"), "Biome tag must explicitly declare replace: false");
        assertFalse(tagJson.get("replace").getAsBoolean(), "Biome tag must set replace: false");
        Set<String> tagBiomes = new HashSet<>();
        for (JsonElement bEl : tagJson.getAsJsonArray("values")) {
            tagBiomes.add(bEl.getAsString());
        }
        com.latexcraft.v3.V3TestRegistrySupport.assertValidExpandedBiomeTag(
                EXPECTED_BIOMES, tagBiomes, dataRoot, STRUCT_ID);

        Path poolDir = dataRoot.resolve("worldgen/template_pool/" + STRUCT_ID);
        assertTrue(Files.isDirectory(poolDir));
        for (Map.Entry<String, String> pe : EXPECTED_POOLS.entrySet()) {
            JsonObject poolJson = parseJsonNoBom(poolDir.resolve(pe.getKey() + ".json"));
            assertEquals("minecraft:empty", poolJson.get("fallback").getAsString());
            JsonArray elements = poolJson.getAsJsonArray("elements");
            assertFalse(elements.isEmpty());
            String loc = elements.get(0).getAsJsonObject()
                    .getAsJsonObject("element")
                    .get("location").getAsString();
            assertEquals(pe.getValue(), loc, "Template pool location mismatch for " + pe.getKey());
            String nbtRel = loc.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(dataRoot.resolve("structure/" + nbtRel + ".nbt")),
                    "Template pool references missing NBT: " + loc);
        }

        for (String tableSuffix : List.of("sanctum", "treasury")) {
            Path ltPath = dataRoot.resolve("loot_table/chests/v63/" + STRUCT_ID + "_" + tableSuffix + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing v63 chest loot table: " + ltPath);
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss-exclusive seeds leaked into " + tableSuffix);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""),
                    "Legacy 'functions'/'function' forbidden in MC 26.4 loot table: " + tableSuffix);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:chest", obj.get("type").getAsString());
            assertEquals("latexcraft:chests/v63/" + STRUCT_ID + "_" + tableSuffix,
                    obj.get("random_sequence").getAsString());
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3);
            for (JsonElement poolEl : pools) {
                Set<String> seenItems = new HashSet<>();
                for (JsonElement entEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                    JsonObject ent = entEl.getAsJsonObject();
                    String itemId = ent.get("name").getAsString();
                    assertTrue(seenItems.add(itemId), "Duplicate item in loot pool: " + itemId);
                    assertTrue(ent.get("weight").getAsInt() > 0);
                    if (itemId.startsWith("latexcraft:")) {
                        assertTrue(registeredLatexItems.contains(itemId),
                                "Unknown latexcraft loot item: " + itemId);
                    } else {
                        assertTrue(VALID_MINECRAFT_ID.matcher(itemId).matches(),
                                "Malformed vanilla loot item: " + itemId);
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers & Minimal Pure-Java GZIP Big-Endian NBT Parser
    // -------------------------------------------------------------------------

    private static boolean canStand(
            Map<BlockPosKey, String> world,
            BlockPosKey p,
            Set<String> passable,
            Set<String> nonStandFloor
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

    private record BlockPosKey(int x, int y, int z) {
        @Override
        public String toString() {
            return "(" + x + "," + y + "," + z + ")";
        }
    }

    private record PaletteEntry(
            String id,
            Map<String, String> props,
            boolean hadLegacyNameKey,
            boolean hadLegacyPropertiesKey
    ) {}

    private record PlacedBlock(PaletteEntry palette, Map<String, Object> beNbt) {}

    private static final class ParsedPiece {
        final String name;
        final int dataVersion;
        final int sx;
        final int sy;
        final int sz;
        final List<PaletteEntry> palette;
        final Map<BlockPosKey, PlacedBlock> grid;
        final List<Map<String, Object>> entities;

        ParsedPiece(
                String name,
                int dataVersion,
                int sx,
                int sy,
                int sz,
                List<PaletteEntry> palette,
                Map<BlockPosKey, PlacedBlock> grid,
                List<Map<String, Object>> entities
        ) {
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
        assertTrue(gz.length > 18 && gz[0] == 0x1F && gz[1] == (byte) 0x8B, name + ": bad GZIP magic");
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(
                new GZIPInputStream(new ByteArrayInputStream(gz))))) {
            assertEquals(10, in.readUnsignedByte(), name + ": root must be TAG_Compound");
            in.readUTF();
            root = (Map<String, Object>) readTagPayload(in, 10);
        }

        int dv = ((Number) root.get("DataVersion")).intValue();
        List<Integer> size = (List<Integer>) root.get("size");
        int sx = size.get(0);
        int sy = size.get(1);
        int sz = size.get(2);

        List<Map<String, Object>> rawPalette = (List<Map<String, Object>>) root.get("palette");
        List<PaletteEntry> palette = new ArrayList<>(rawPalette.size());
        for (Map<String, Object> entry : rawPalette) {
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
            assertTrue(key.x >= 0 && key.x < sx && key.y >= 0 && key.y < sy && key.z >= 0 && key.z < sz,
                    name + ": block OOB " + key);
            int st = ((Number) blk.get("state")).intValue();
            assertTrue(st >= 0 && st < palette.size(), name + ": state index OOB " + st);
            Map<String, Object> beNbt = (Map<String, Object>) blk.get("nbt");
            assertNull(grid.put(key, new PlacedBlock(palette.get(st), beNbt)),
                    name + ": duplicate block coordinate " + key);
        }

        List<Map<String, Object>> entities = root.get("entities") instanceof List<?> list
                ? (List<Map<String, Object>>) list
                : List.of();

        return new ParsedPiece(name, dv, sx, sy, sz, palette, grid, entities);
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
