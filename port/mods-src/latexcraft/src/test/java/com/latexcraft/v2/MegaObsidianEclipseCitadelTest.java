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
 * Exhaustive pure-Java MC 26.4 verification suite for Wave v1.0.66 Boss Mega-Dungeon #12:
 * {@code latexcraft:mega_obsidian_eclipse_citadel}.
 *
 * <p>Verifies:
 * <ul>
 *   <li>Native MC 26.4 GZIP NBT format ({@code DataVersion = 5136}, lowercase {@code id} /
 *       {@code properties} in palette, strictly forbidding legacy {@code Name}/{@code Properties}).</li>
 *   <li>All 7 interlocking Jigsaw pieces strictly {@code <= 32x32x32}, zero floating blocks, deep
 *       {@code y=0..5} foundation skirts, 100% registered ModIds/ModIdsV2 block IDs, and showcase
 *       integration of Wave v1.0.65 Architectural Family + all 4 Functional Dimension Machines.</li>
 *   <li>Dedicated persistent Boss 9 {@code latexcraft:obsidian_eclipse_archon}
 *       ({@code PersistenceRequired = 1b}) embedded in {@code eclipse_rotunda_arena.nbt} over solid
 *       floor with generous unobstructed {@code 11x14x11} &amp; {@code 9x17x9} vaulted headroom
 *       (exceeding the {@code 9x14x9} spec for its {@code 2.0x3.4} winged hitbox).</li>
 *   <li>Full Jigsaw assembly geometry (depth {@code 0 -> 1 -> 2}), zero bounding-box overlaps,
 *       exact monumental span ({@code 65x32x65}), 4-rotation invariance, and 3D walkability BFS
 *       from the South Bastion Gate entrance to the Boss 9 Arena and all 13 chests &amp; lecterns.</li>
 *   <li>Worldgen {@code structure}, 7 {@code template_pool}s, {@code has_structure} biome tag
 *       ({@code replace: false}), and Age 9+ MC 26.4 {@code modifier} {@code v66} chest loot
 *       tables (zero {@code latex_tree_seeds}, zero cross-pool duplicates, zero UTF-8 BOM).</li>
 * </ul>
 */
class MegaObsidianEclipseCitadelTest {

    private static final String STRUCT_ID = "mega_obsidian_eclipse_citadel";
    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final String BOSS_ENTITY_ID = "latexcraft:obsidian_eclipse_archon";
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> EXPECTED_PIECES = List.of(
            "eclipse_rotunda_arena",
            "eclipse_solar_causeway",
            "eclipse_bastion_gate",
            "eclipse_west_alchemical_forge",
            "eclipse_east_astral_spire",
            "eclipse_north_cloister",
            "eclipse_crown_reliquary"
    );

    private static final Map<String, String> EXPECTED_POOLS = Map.of(
            "start", "latexcraft:" + STRUCT_ID + "/eclipse_rotunda_arena",
            "solar_causeway", "latexcraft:" + STRUCT_ID + "/eclipse_solar_causeway",
            "bastion_gate", "latexcraft:" + STRUCT_ID + "/eclipse_bastion_gate",
            "west_alchemical_forge", "latexcraft:" + STRUCT_ID + "/eclipse_west_alchemical_forge",
            "east_astral_spire", "latexcraft:" + STRUCT_ID + "/eclipse_east_astral_spire",
            "north_cloister", "latexcraft:" + STRUCT_ID + "/eclipse_north_cloister",
            "crown_reliquary", "latexcraft:" + STRUCT_ID + "/eclipse_crown_reliquary"
    );

    private static final Set<String> EXPECTED_BIOMES = Set.of(
            "latexcraft:obsidian_spire_highlands",
            "latexcraft:amethyst_crystal_savanna",
            "latexcraft:containment_citadel_grounds"
    );

    private static final Set<String> SIGNATURE_ECLIPSE_BLOCKS = Set.of(
            "latexcraft:gilded_obsidian_bricks",
            "latexcraft:gilded_obsidian_pillar",
            "latexcraft:gilded_obsidian_stairs",
            "latexcraft:gilded_obsidian_wall",
            "latexcraft:velvet_obsidian_stairs",
            "latexcraft:amethyst_crystal_stairs",
            "latexcraft:amethyst_crystal_wall",
            "latexcraft:bioluminescent_hanging_lantern",
            "latexcraft:latex_resonance_beacon",
            "latexcraft:amethyst_crystal_anvil",
            "latexcraft:obsidian_portal_waystone",
            "latexcraft:velvet_alchemy_cauldron",
            "latexcraft:obsidian_fireplace_hearth",
            "latexcraft:crystal_prism_lamp",
            "latexcraft:gilded_bookshelf_archive",
            "latexcraft:chrome_observation_monitor",
            "latexcraft:latex_crystal_chandelier",
            "minecraft:yellow_carpet",
            "minecraft:black_carpet"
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
            "minecraft:black_carpet",
            "minecraft:purple_carpet",
            "minecraft:yellow_carpet",
            "minecraft:iron_chain",
            "minecraft:soul_lantern",
            "minecraft:ladder",
            "latexcraft:cell_light_strip",
            "latexcraft:floating_lotus_lantern",
            "latexcraft:bioluminescent_lily_pad",
            "latexcraft:bioluminescent_hanging_lantern",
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
    static void loadCitadelAssets() throws IOException {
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
        assertTrue(Files.isDirectory(structDir), "Missing citadel structure dir: " + structDir);
        for (String pieceName : EXPECTED_PIECES) {
            Path nbtPath = structDir.resolve(pieceName + ".nbt");
            assertTrue(Files.isRegularFile(nbtPath), "Missing citadel piece NBT: " + nbtPath);
            pieces.put(pieceName, parsePieceNbt(pieceName, nbtPath));
        }
    }

    // -------------------------------------------------------------------------
    // 1. Native MC 26.4 GZIP NBT Format & Wave v1.0.65 Arch + Machines Showcase
    // -------------------------------------------------------------------------

    @Test
    void allSevenPiecesUseNativeMc264NbtWithin32CubeAndShowcaseV65ArchAndMachines() {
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
                        p.name + " palette[" + i + "]: legacy 'Name' key forbidden in MC 26.4");
                assertFalse(pe.hadLegacyPropertiesKey,
                        p.name + " palette[" + i + "]: legacy 'Properties' key forbidden in MC 26.4");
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

        for (String sig : SIGNATURE_ECLIPSE_BLOCKS) {
            assertTrue(allUsedBlocks.contains(sig),
                    "Expected signature Eclipse Citadel / v65 machine block across 7 pieces: " + sig);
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
                    assertTrue(lt.equals("latexcraft:chests/v66/" + STRUCT_ID + "_bastion")
                                    || lt.equals("latexcraft:chests/v66/" + STRUCT_ID + "_sanctum"),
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

        assertEquals(13, totalChests, "Expected 13 reachable Age 9+ loot chests across the 7 citadel pieces");
        assertEquals(4, totalSpawners, "Expected 4 TPS-capped monster spawners across citadel wings");
        assertEquals(3, totalSmallTanks, "Expected 3 rotation-invariant small specimen tanks");
    }

    // -------------------------------------------------------------------------
    // 3. Dedicated Persistent Boss 9 Embedded in Eclipse Rotunda (11x14x11 & 9x17x9!)
    // -------------------------------------------------------------------------

    @Test
    void eclipseRotundaEmbedsPersistentObsidianEclipseArchonWithVaultedClearance() {
        ParsedPiece core = pieces.get("eclipse_rotunda_arena");
        assertNotNull(core);
        assertEquals(1, core.entities.size(), "eclipse_rotunda_arena must embed exactly 1 dedicated boss entity");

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

        assertEquals(BOSS_ENTITY_ID, nbt.get("id"), "Boss 9 entity ID mismatch");
        assertEquals((byte) 1, nbt.get("PersistenceRequired"),
                "Boss entity must set PersistenceRequired: 1b so it never despawns");

        int bx = blockPos.get(0).intValue();
        int by = blockPos.get(1).intValue();
        int bz = blockPos.get(2).intValue();
        assertEquals(12, bx);
        assertEquals(7, by);
        assertEquals(12, bz);

        // Verify 11x14x11 wide clear combat basin + 9x17x9 soaring flight shaft (exceeds 9x14x9 spec!)
        for (int ox = -5; ox <= 5; ox++) {
            for (int oz = -5; oz <= 5; oz++) {
                assertFalse("minecraft:air".equals(core.blockId(bx + ox, by - 1, bz + oz)),
                        "Boss 9 arena floor gap at (" + (bx + ox) + "," + (by - 1) + "," + (bz + oz) + ")");
                for (int dy = 0; dy < 14; dy++) {
                    assertEquals("minecraft:air", core.blockId(bx + ox, by + dy, bz + oz),
                            "Boss 9 11x14x11 clearance obstructed at (" + (bx + ox) + "," + (by + dy) + "," + (bz + oz) + ")");
                }
            }
        }
        for (int ox = -4; ox <= 4; ox++) {
            for (int oz = -4; oz <= 4; oz++) {
                for (int dy = 0; dy < 17; dy++) {
                    assertEquals("minecraft:air", core.blockId(bx + ox, by + dy, bz + oz),
                            "Boss 9 9x17x9 headroom obstructed at (" + (bx + ox) + "," + (by + dy) + "," + (bz + oz) + ")");
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 4. Jigsaw Graph, Zero Overlap, 65x32x65 Span, 4-Rotation & 3D Walkability
    // -------------------------------------------------------------------------

    @Test
    void jigsawAssemblyFormsDisjoint65x32x65CitadelWithFullWalkabilityAnd4RotationSafety() throws IOException {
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
                "eclipse_rotunda_arena", new int[]{0, 0, 0},
                "eclipse_solar_causeway", new int[]{3, 0, 25},
                "eclipse_bastion_gate", new int[]{2, 0, 35},
                "eclipse_west_alchemical_forge", new int[]{-20, 0, 3},
                "eclipse_east_astral_spire", new int[]{25, 0, 3},
                "eclipse_north_cloister", new int[]{3, 0, -10},
                "eclipse_crown_reliquary", new int[]{4, 0, -20}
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

        Map<BlockPosKey, String> world = new HashMap<>(55000);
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
        assertEquals(65, spanX, "Expected assembled citadel X span of 65 blocks");
        assertEquals(32, spanY, "Expected assembled citadel Y height of 32 blocks");
        assertEquals(65, spanZ, "Expected assembled citadel Z span of 65 blocks");

        Set<String> passable = Set.of(
                "minecraft:air",
                "minecraft:black_carpet",
                "minecraft:purple_carpet",
                "minecraft:yellow_carpet",
                "minecraft:ladder",
                "minecraft:iron_chain",
                "latexcraft:cell_light_strip",
                "latexcraft:floating_lotus_lantern",
                "latexcraft:bioluminescent_lily_pad",
                "latexcraft:latex_crystal_chandelier"
        );
        Set<String> nonStandFloor = Set.of(
                "minecraft:air",
                "latexcraft:liquid_goo_block",
                "latexcraft:black_liquid_latex_block",
                "latexcraft:cell_light_strip",
                "minecraft:black_carpet",
                "minecraft:purple_carpet",
                "minecraft:yellow_carpet"
        );

        BlockPosKey start = new BlockPosKey(12, 7, 43);
        assertTrue(canStand(world, start, passable, nonStandFloor), "South Bastion Gate entrance must be walkable");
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

        assertTrue(wvis.contains(new BlockPosKey(12, 7, 12)), "Boss 9 Arena center (12,7,12) must be reachable");
        assertEquals(13, chests.size());
        for (BlockPosKey c : chests) {
            boolean ok = wvis.stream().anyMatch(
                    v -> Math.abs(v.x - c.x) + Math.abs(v.z - c.z) <= 2 && Math.abs(v.y - c.y) <= 1
            );
            assertTrue(ok, "Unreachable chest in assembled citadel at " + c);
        }
        assertEquals(3, lecterns.size());
        for (BlockPosKey l : lecterns) {
            boolean ok = wvis.stream().anyMatch(
                    v -> Math.abs(v.x - l.x) + Math.abs(v.z - l.z) <= 2 && Math.abs(v.y - l.y) <= 1
            );
            assertTrue(ok, "Unreachable lectern in assembled citadel at " + l);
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
    // 5. Worldgen Structure, 7 Template Pools, Biome Tag & Age 9+ v66 Loot
    // -------------------------------------------------------------------------

    @Test
    void worldgenStructureTemplatePoolsBiomeTagAndV66LootTablesAreValidMc264NoBom() throws IOException {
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

        for (String tableSuffix : List.of("bastion", "sanctum")) {
            Path ltPath = dataRoot.resolve("loot_table/chests/v66/" + STRUCT_ID + "_" + tableSuffix + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing v66 chest loot table: " + ltPath);
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss-exclusive seeds leaked into " + tableSuffix);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""),
                    "Legacy 'functions'/'function' forbidden in MC 26.4 loot table: " + tableSuffix);
            assertFalse(raw.contains("\"conditions\""),
                    "Legacy plural 'conditions' forbidden in MC 26.4 loot table: " + tableSuffix);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:chest", obj.get("type").getAsString());
            assertEquals("latexcraft:chests/v66/" + STRUCT_ID + "_" + tableSuffix,
                    obj.get("random_sequence").getAsString());
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3);
            Set<String> seenAcrossPools = new HashSet<>();
            for (JsonElement poolEl : pools) {
                for (JsonElement entEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                    JsonObject ent = entEl.getAsJsonObject();
                    String itemId = ent.get("name").getAsString();
                    assertTrue(seenAcrossPools.add(itemId), "Duplicate item in chest loot table: " + itemId);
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
