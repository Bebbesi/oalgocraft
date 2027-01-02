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
import java.util.Comparator;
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
 * Exhaustive standalone pure-Java JUnit 5 verification suite for Track-F Mega-Structure 6:
 * {@code latexcraft:mega_abyssal_labyrinth_vault} (10 sculpted Jigsaw {@code .nbt} pieces,
 * 5 template pools, underground {@code Y=12..38} structure definition, 10-biome tag, and
 * 3 MC 26.4 native chest loot tables).
 */
class MegaAbyssalLabyrinthVaultTest {

    private static final String STRUCT_ID = "mega_abyssal_labyrinth_vault";
    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final Map<String, int[]> EXPECTED_PIECE_DIMS = Map.of(
            "vault_central_treasury", new int[]{21, 22, 21},
            "corridor_goo_trap_gauntlet", new int[]{11, 14, 11},
            "corridor_lever_lock_puzzle", new int[]{11, 14, 11},
            "corridor_bouncer_chasm", new int[]{11, 14, 11},
            "shrine_amethyst_crystal_sanctum", new int[]{13, 18, 15},
            "shrine_crimson_amber_reliquary", new int[]{13, 18, 15},
            "chamber_obsidian_puzzle_vault", new int[]{13, 18, 15},
            "side_trap_crypt_alcove", new int[]{9, 13, 9},
            "side_crystal_meditation_niche", new int[]{9, 13, 9},
            "cap_sealed_obsidian_reliquary", new int[]{7, 11, 9}
    );

    private static final List<String> EXPECTED_TEN_BIOMES = List.of(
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

    private static final Set<String> FORBIDDEN_BLOCKS = Set.of(
            "latexcraft:latex_tank_medium",
            "latexcraft:latex_tank_large",
            "latexcraft:latex_tank_giant",
            "latexcraft:latex_tree_seeds",
            "latexcraft:latex_tree_sapling",
            "latexcraft:latex_tree_fruit_block",
            "minecraft:chain"
    );

    private static final Set<String> NON_STRUCTURAL = Set.of(
            "minecraft:air",
            "minecraft:cave_air",
            "minecraft:void_air",
            "minecraft:structure_void"
    );

    private static final Set<String> FLUID_BLOCKS = Set.of(
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:liquid_goo_block"
    );

    private static final Set<String> VALID_PLANTING_SOILS = Set.of(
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

    private static final Set<String> EXOTIC_PLANTS = Set.of(
            "latexcraft:velvet_rubber_blossom",
            "latexcraft:chrome_orchid",
            "latexcraft:luminous_goo_bell",
            "latexcraft:rubber_clover_carpet",
            "latexcraft:metallic_bramble",
            "latexcraft:crimson_spore_cap",
            "latexcraft:latex_pitcher_plant"
    );

    private static final Set<String> NON_STURDY_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "minecraft:jigsaw",
            "minecraft:iron_chain",
            "minecraft:soul_lantern",
            "minecraft:lever",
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
            "latexcraft:hanging_goo_tendril",
            "latexcraft:dripping_latex_stalactite",
            "latexcraft:bioluminescent_shelf_fungus",
            "latexcraft:resin_lotus",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:liquid_goo_block"
    );

    private static final Map<String, int[]> DIR_DELTA = Map.of(
            "north", new int[]{0, 0, -1},
            "south", new int[]{0, 0, 1},
            "east", new int[]{1, 0, 0},
            "west", new int[]{-1, 0, 0}
    );

    private static final Map<String, String> OPPOSITE_DIR = Map.of(
            "north", "south",
            "south", "north",
            "east", "west",
            "west", "east"
    );

    private static final Map<String, String> CW_DIR = Map.of(
            "north", "east",
            "east", "south",
            "south", "west",
            "west", "north"
    );

    private static Path dataRoot;
    private static Path assetsRoot;
    private static Set<String> registeredLatexBlocks;
    private static Set<String> registeredLatexItems;
    private static Set<String> registeredLatexEntities;
    private static Map<String, ParsedPiece> pieces;

    @BeforeAll
    static void loadAllArtifacts() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");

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

        Path structDir = dataRoot.resolve("structure/" + STRUCT_ID);
        assertTrue(Files.isDirectory(structDir), "Missing structure directory: " + structDir);

        pieces = new LinkedHashMap<>();
        try (Stream<Path> walk = Files.list(structDir)) {
            List<Path> nbts = walk.filter(p -> p.toString().endsWith(".nbt")).sorted().toList();
            assertEquals(EXPECTED_PIECE_DIMS.size(), nbts.size(),
                    "Expected exact 10 sculpted .nbt pieces for " + STRUCT_ID);
            for (Path nbtPath : nbts) {
                String fn = nbtPath.getFileName().toString();
                String pieceName = fn.substring(0, fn.length() - 4);
                pieces.put(pieceName, parseNbtPiece(pieceName, nbtPath));
            }
        }
    }

    // -------------------------------------------------------------------------
    // 1. GZIP NBT Schema, MC 26.4 Dual Palette Keys, Dimensions & Block Validity
    // -------------------------------------------------------------------------

    @Test
    void allTenNbtPiecesDecodeWithNativeMc264PaletteKeysAndValidDimensions() {
        assertEquals(EXPECTED_PIECE_DIMS.keySet(), pieces.keySet());

        for (ParsedPiece p : pieces.values()) {
            assertEquals(MC_26_4_DATA_VERSION, p.dataVersion, p.name + ": expected MC 26.4 DataVersion 5136");
            int[] exp = EXPECTED_PIECE_DIMS.get(p.name);
            assertEquals(exp[0], p.sx, p.name + ": sx mismatch");
            assertEquals(exp[1], p.sy, p.name + ": sy mismatch");
            assertEquals(exp[2], p.sz, p.name + ": sz mismatch");
            assertTrue(p.sx <= 32 && p.sy <= 32 && p.sz <= 32, p.name + ": piece exceeds 32x32x32 limit");
            assertFalse(p.palette.isEmpty(), p.name + ": empty palette");
            assertFalse(p.blocks.isEmpty(), p.name + ": empty blocks");

            for (int i = 0; i < p.palette.size(); i++) {
                PaletteEntry pe = p.palette.get(i);
                assertNotNull(pe.id, p.name + " palette[" + i + "]: missing MC 26.4 'id'");
                assertFalse(pe.id.isBlank(), p.name + " palette[" + i + "]: blank MC 26.4 'id'");
                assertFalse(pe.hasLegacyName, p.name + " palette[" + i + "]: forbidden legacy 'Name' key (#1104 Option A)");
                assertFalse(pe.hasLegacyProperties, p.name + " palette[" + i + "]: forbidden legacy 'Properties' key (#1104 Option A)");

                assertFalse(FORBIDDEN_BLOCKS.contains(pe.id),
                        p.name + ": forbidden block in NBT palette: " + pe.id);
                if ("latexcraft:vulcanized_basalt".equals(pe.id)) {
                    assertFalse(pe.properties.containsKey("axis"),
                            p.name + ": plain vulcanized_basalt MUST NOT carry 'axis' property");
                }
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredLatexBlocks.contains(pe.id),
                            p.name + ": unregistered latexcraft block: " + pe.id);
                } else {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.id).matches(),
                            p.name + ": invalid vanilla block ID: " + pe.id);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 2. Solid Foundation Skirt, Zero Floating Blocks, Survival & Spawner Caps
    // -------------------------------------------------------------------------

    @Test
    void allTenPiecesHaveSolidFoundationSkirtZeroFloatingBlocksAndValidSupports() {
        int totalChests = 0;
        int totalSpawners = 0;
        int totalJigsaws = 0;

        for (ParsedPiece p : pieces.values()) {
            Set<BlockPos> structural = new HashSet<>();
            ArrayDeque<BlockPos> q = new ArrayDeque<>();
            Set<BlockPos> visited = new HashSet<>();
            int y0Solid = 0;

            for (BlockEntry b : p.blocks) {
                String bid = p.palette.get(b.state).id;
                if (!NON_STRUCTURAL.contains(bid)) {
                    structural.add(b.pos);
                    if (b.pos.y == 0) {
                        y0Solid++;
                        visited.add(b.pos);
                        q.add(b.pos);
                    }
                }
            }
            assertTrue(y0Solid >= Math.max(4, Math.min(p.sx, p.sz)),
                    p.name + ": weak y=0 foundation skirt (" + y0Solid + ")");

            while (!q.isEmpty()) {
                BlockPos c = q.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    BlockPos nb = new BlockPos(c.x + d[0], c.y + d[1], c.z + d[2]);
                    if (structural.contains(nb) && visited.add(nb)) {
                        q.add(nb);
                    }
                }
            }
            assertEquals(structural.size(), visited.size(),
                    p.name + ": found " + (structural.size() - visited.size()) + " floating block(s)");

            for (BlockEntry b : p.blocks) {
                PaletteEntry pe = p.palette.get(b.state);
                Map<String, String> props = pe.properties;
                BlockPos pos = b.pos;

                switch (pe.id) {
                    case "minecraft:jigsaw" -> {
                        totalJigsaws++;
                        assertNotNull(b.nbt, p.name + ": jigsaw missing BE NBT at " + pos);
                        assertEquals("minecraft:jigsaw", b.nbt.get("id"));
                        assertNotNull(b.nbt.get("name"));
                        assertNotNull(b.nbt.get("target"));
                        assertNotNull(b.nbt.get("pool"));
                        assertNotNull(b.nbt.get("final_state"));
                        assertEquals("aligned", b.nbt.get("joint"));
                    }
                    case "minecraft:chest" -> {
                        totalChests++;
                        String above = p.blockIdAt(pos.x, pos.y + 1, pos.z);
                        assertTrue("minecraft:air".equals(above) || "latexcraft:industrial_catwalk".equals(above),
                                p.name + ": chest blocked above at " + pos + " by " + above);
                        assertNotNull(b.nbt, p.name + ": chest missing BE NBT at " + pos);
                        String lt = String.valueOf(b.nbt.get("LootTable"));
                        assertTrue(lt.startsWith("latexcraft:chests/" + STRUCT_ID + "/"),
                                p.name + ": unexpected LootTable " + lt);
                    }
                    case "minecraft:spawner" -> {
                        totalSpawners++;
                        assertNotNull(b.nbt, p.name + ": spawner missing BE NBT at " + pos);
                        int sc = ((Number) b.nbt.get("SpawnCount")).intValue();
                        int maxN = ((Number) b.nbt.get("MaxNearbyEntities")).intValue();
                        int minD = ((Number) b.nbt.get("MinSpawnDelay")).intValue();
                        assertTrue(sc >= 1 && sc <= 2, p.name + ": SpawnCount out of [1..2]: " + sc);
                        assertTrue(maxN >= 1 && maxN <= 4, p.name + ": MaxNearbyEntities out of [1..4]: " + maxN);
                        assertTrue(minD >= 200, p.name + ": MinSpawnDelay < 200: " + minD);
                        @SuppressWarnings("unchecked")
                        Map<String, Object> sd = (Map<String, Object>) b.nbt.get("SpawnData");
                        @SuppressWarnings("unchecked")
                        Map<String, Object> ent = (Map<String, Object>) sd.get("entity");
                        String eid = String.valueOf(ent.get("id"));
                        assertTrue(registeredLatexEntities.contains(eid),
                                p.name + ": unregistered spawner entity " + eid);
                    }
                    case "latexcraft:cell_light_strip", "latexcraft:bioluminescent_shelf_fungus" -> {
                        int[] d = DIR_DELTA.get(OPPOSITE_DIR.get(props.get("facing")));
                        assertNotNull(d, p.name + ": invalid facing on " + pe.id + " at " + pos);
                        String sup = p.blockIdAt(pos.x + d[0], pos.y + d[1], pos.z + d[2]);
                        assertFalse(NON_STURDY_SUPPORTS.contains(sup) || sup.endsWith("_stairs") || sup.endsWith("_slab"),
                                p.name + ": weak/floating " + pe.id + " at " + pos + " support=" + sup);
                    }
                    case "minecraft:lever" -> {
                        if ("wall".equals(props.get("face"))) {
                            int[] d = DIR_DELTA.get(OPPOSITE_DIR.get(props.get("facing")));
                            assertNotNull(d);
                            String sup = p.blockIdAt(pos.x + d[0], pos.y + d[1], pos.z + d[2]);
                            assertFalse(NON_STURDY_SUPPORTS.contains(sup),
                                    p.name + ": floating wall lever at " + pos + " support=" + sup);
                        }
                    }
                    case "latexcraft:dripping_latex_stalactite" -> {
                        if ("true".equals(props.get("hanging"))) {
                            String above = p.blockIdAt(pos.x, pos.y + 1, pos.z);
                            assertTrue(pe.id.equals(above) || !NON_STURDY_SUPPORTS.contains(above),
                                    p.name + ": floating hanging stalactite at " + pos + " above=" + above);
                        } else {
                            String below = p.blockIdAt(pos.x, pos.y - 1, pos.z);
                            assertTrue(pe.id.equals(below) || !NON_STURDY_SUPPORTS.contains(below),
                                    p.name + ": floating standing stalagmite at " + pos + " below=" + below);
                        }
                    }
                    case "latexcraft:hanging_goo_tendril" -> {
                        String above = p.blockIdAt(pos.x, pos.y + 1, pos.z);
                        assertFalse("minecraft:air".equals(above), p.name + ": floating tendril at " + pos);
                        String below = p.blockIdAt(pos.x, pos.y - 1, pos.z);
                        String expTip = pe.id.equals(below) ? "false" : "true";
                        assertEquals(expTip, props.get("tip"), p.name + ": bad tendril tip at " + pos);
                    }
                    case "latexcraft:resin_lotus" -> {
                        String below = p.blockIdAt(pos.x, pos.y - 1, pos.z);
                        assertTrue(FLUID_BLOCKS.contains(below),
                                p.name + ": resin_lotus at " + pos + " must sit on liquid (found " + below + ")");
                    }
                    case "latexcraft:latex_goo_trap", "latexcraft:pressure_goo_mine" -> {
                        String below = p.blockIdAt(pos.x, pos.y - 1, pos.z);
                        assertFalse(NON_STURDY_SUPPORTS.contains(below) || below.endsWith("_stairs") || below.endsWith("_slab"),
                                p.name + ": trap " + pe.id + " at " + pos + " lacks sturdy floor (" + below + ")");
                    }
                    case "latexcraft:latex_tank_small" -> {
                        assertNotNull(b.nbt, p.name + ": latex_tank_small missing BE NBT at " + pos);
                        assertEquals(0, ((Number) b.nbt.get("MasterOffsetX")).intValue());
                        assertEquals(0, ((Number) b.nbt.get("MasterOffsetZ")).intValue());
                        if ("bottom".equals(props.get("part"))) {
                            assertEquals("latexcraft:latex_tank_small", p.blockIdAt(pos.x, pos.y + 1, pos.z));
                        } else {
                            assertEquals("latexcraft:latex_tank_small", p.blockIdAt(pos.x, pos.y - 1, pos.z));
                        }
                    }
                    default -> {
                        if (EXOTIC_PLANTS.contains(pe.id)) {
                            String below = p.blockIdAt(pos.x, pos.y - 1, pos.z);
                            assertTrue(VALID_PLANTING_SOILS.contains(below),
                                    p.name + ": exotic plant " + pe.id + " at " + pos + " on non-soil " + below);
                        }
                    }
                }
            }
        }

        assertTrue(totalChests >= 20, "Expected >=20 chests across templates, got " + totalChests);
        assertTrue(totalSpawners >= 5, "Expected >=5 TPS-capped spawners across templates, got " + totalSpawners);
        assertTrue(totalJigsaws >= 20, "Expected >=20 Jigsaw connectors across templates, got " + totalJigsaws);
    }

    // -------------------------------------------------------------------------
    // 3. Full 3D MC 26.4 Jigsaw Assembly Simulator (All 72 Variants x 4 Rotations)
    // -------------------------------------------------------------------------

    @Test
    void fullThreeDimensionalJigsawAssemblyProducesSeventeenNonOverlappingRoomsSpanning69x22x69() {
        List<String> corridors = List.of(
                "corridor_goo_trap_gauntlet",
                "corridor_lever_lock_puzzle",
                "corridor_bouncer_chasm"
        );
        List<String> chambers = List.of(
                "shrine_amethyst_crystal_sanctum",
                "shrine_crimson_amber_reliquary",
                "chamber_obsidian_puzzle_vault"
        );
        List<String> sides = List.of(
                "side_trap_crypt_alcove",
                "side_crystal_meditation_niche"
        );

        int tested = 0;
        for (int startRot = 0; startRot < 4; startRot++) {
            for (String cor : corridors) {
                for (String ch : chambers) {
                    for (String side : sides) {
                        AssemblyResult res = simulateJigsawAssembly(startRot, cor, ch, side);
                        assertEquals(17, res.roomCount, "Expected 17 assembled rooms");
                        assertEquals(69, res.spanX, "Expected assembled X span 69");
                        assertEquals(22, res.spanY, "Expected assembled Y span 22 (fits inside Y=12..38)");
                        assertEquals(69, res.spanZ, "Expected assembled Z span 69");
                        assertEquals(30, res.totalChests, "Expected 30 total loot chests in assembled mega-labyrinth");
                        assertEquals(res.totalChests, res.reachableChests,
                                "All 30 chests must be 3D player-walkable from Central Treasury Vault");
                        tested++;
                    }
                }
            }
        }
        assertEquals(72, tested);
    }

    // -------------------------------------------------------------------------
    // 4. Worldgen Structure, 5 Template Pools, 10-Biome Tag & 3 MC 26.4 Loot Tables
    // -------------------------------------------------------------------------

    @Test
    void worldgenStructureTemplatePoolsTenBiomeTagAndLootTablesAreValidMc264() throws IOException {
        // 4a. Structure JSON
        Path structPath = dataRoot.resolve("worldgen/structure/" + STRUCT_ID + ".json");
        assertTrue(Files.isRegularFile(structPath), "Missing structure JSON: " + structPath);
        JsonObject structJson = parseJsonNoBomNoCrlf(structPath);
        assertEquals("minecraft:jigsaw", structJson.get("type").getAsString());
        assertEquals("#latexcraft:has_structure/" + STRUCT_ID, structJson.get("biomes").getAsString());
        assertEquals("latexcraft:" + STRUCT_ID + "/start", structJson.get("start_pool").getAsString());
        assertEquals("underground_structures", structJson.get("step").getAsString());
        assertEquals("encapsulate", structJson.get("terrain_adaptation").getAsString());
        assertEquals("ignore_waterlogging", structJson.get("liquid_settings").getAsString());
        assertEquals(3, structJson.get("size").getAsInt());
        assertTrue(structJson.get("max_distance_from_center").getAsInt() >= 64);
        assertFalse(structJson.has("project_start_to_heightmap"),
                "Underground structure must NOT project start_height to surface heightmap");

        JsonObject sh = structJson.getAsJsonObject("start_height");
        int minY = sh.getAsJsonObject("min_inclusive").get("absolute").getAsInt();
        int maxY = sh.getAsJsonObject("max_inclusive").get("absolute").getAsInt();
        assertTrue(minY >= 12 && maxY + 21 <= 38,
                "Underground vertical span [" + minY + ".." + (maxY + 21) + "] must sit cleanly inside Y=12..38");

        JsonArray spawns = structJson.getAsJsonObject("spawn_overrides")
                .getAsJsonObject("monster")
                .getAsJsonArray("spawns");
        assertTrue(spawns.size() >= 3);
        for (JsonElement el : spawns) {
            JsonObject sp = el.getAsJsonObject();
            assertTrue(registeredLatexEntities.contains(sp.get("type").getAsString()));
            assertTrue(sp.has("count"));
            assertFalse(sp.has("minCount") || sp.has("maxCount"));
        }

        // 4b. 10-Biome Tag JSON
        Path tagPath = dataRoot.resolve("tags/worldgen/biome/has_structure/" + STRUCT_ID + ".json");
        assertTrue(Files.isRegularFile(tagPath), "Missing biome tag JSON: " + tagPath);
        JsonObject tagJson = parseJsonNoBomNoCrlf(tagPath);
        JsonArray vals = tagJson.getAsJsonArray("values");
        assertTrue(vals.size() >= 12, "Expected >= 12 latex_dimension biomes in has_structure tag");
        Set<String> actualBiomes = new HashSet<>();
        for (JsonElement el : vals) {
            actualBiomes.add(el.getAsString());
        }
        assertTrue(actualBiomes.containsAll(EXPECTED_TEN_BIOMES),
                "has_structure tag must retain all 12 legacy latex_dimension biomes");

        // 4c. All 5 Template Pool JSONs -> zero orphan .nbt templates!
        List<String> poolNames = List.of("start", "corridors", "chambers", "side_rooms", "caps");
        Set<String> referencedPieces = new HashSet<>();
        for (String pn : poolNames) {
            Path poolPath = dataRoot.resolve("worldgen/template_pool/" + STRUCT_ID + "/" + pn + ".json");
            assertTrue(Files.isRegularFile(poolPath), "Missing template_pool: " + poolPath);
            JsonObject poolJson = parseJsonNoBomNoCrlf(poolPath);
            String fb = poolJson.get("fallback").getAsString();
            assertTrue("minecraft:empty".equals(fb) || ("latexcraft:" + STRUCT_ID + "/caps").equals(fb),
                    pn + ": unexpected fallback " + fb);
            JsonArray elements = poolJson.getAsJsonArray("elements");
            assertFalse(elements.isEmpty(), pn + ": empty elements");
            for (JsonElement el : elements) {
                JsonObject wrap = el.getAsJsonObject();
                assertTrue(wrap.get("weight").getAsInt() > 0);
                JsonObject elem = wrap.getAsJsonObject("element");
                assertEquals("minecraft:single_pool_element", elem.get("element_type").getAsString());
                assertEquals("rigid", elem.get("projection").getAsString());
                String loc = elem.get("location").getAsString();
                String prefix = "latexcraft:" + STRUCT_ID + "/";
                assertTrue(loc.startsWith(prefix), pn + ": bad location " + loc);
                String pieceKey = loc.substring(prefix.length());
                assertTrue(pieces.containsKey(pieceKey), pn + ": missing .nbt for location " + loc);
                referencedPieces.add(pieceKey);
            }
        }
        assertEquals(pieces.keySet(), referencedPieces, "Every .nbt piece must be referenced by a template_pool");

        // 4d. All 3 Dedicated MC 26.4 Chest Loot Tables
        for (String ltName : List.of("treasury", "shrine", "reliquary")) {
            Path ltPath = dataRoot.resolve("loot_table/chests/" + STRUCT_ID + "/" + ltName + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing chest loot table: " + ltPath);
            String raw = readUtf8NoBomNoCrlf(ltPath);
            assertFalse(raw.contains("latex_tree_seeds"), ltName + ": forbidden boss seeds leaked into loot table");
            assertFalse(raw.contains("\"function\"") || raw.contains("\"functions\""),
                    ltName + ": legacy 'function'/'functions' detected in MC 26.4 loot table");
            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:chest", obj.get("type").getAsString());
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 2, ltName + ": expected >=2 loot pools");
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemId = eEl.getAsJsonObject().get("name").getAsString();
                    if (itemId.startsWith("latexcraft:")) {
                        assertTrue(registeredLatexItems.contains(itemId),
                                ltName + ": unregistered latexcraft item " + itemId);
                    } else {
                        assertTrue(VALID_MINECRAFT_ID.matcher(itemId).matches(),
                                ltName + ": malformed vanilla item " + itemId);
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Jigsaw 3D Placement Simulator & Helpers
    // -------------------------------------------------------------------------

    private record BlockPos(int x, int y, int z) {}

    private record BBox(int minX, int minY, int minZ, int maxX, int maxY, int maxZ) {
        boolean overlaps(BBox o) {
            return !(maxX < o.minX || o.maxX < minX || maxY < o.minY || o.maxY < minY || maxZ < o.minZ || o.maxZ < minZ);
        }
    }

    private record PlacedPiece(ParsedPiece piece, int rot, int ox, int oy, int oz, BBox box) {}

    private record JigsawNode(BlockPos wpos, String dir, String name, String target, String pool, int priority) {}

    private record AssemblyResult(int roomCount, int spanX, int spanY, int spanZ, int reachableChests, int totalChests) {}

    private static BlockPos rotatePosCw(int x, int y, int z, int sx, int sz, int rot) {
        return switch (rot & 3) {
            case 0 -> new BlockPos(x, y, z);
            case 1 -> new BlockPos(sz - 1 - z, y, x);
            case 2 -> new BlockPos(sx - 1 - x, y, sz - 1 - z);
            default -> new BlockPos(z, y, sx - 1 - x);
        };
    }

    private static String rotateDirCw(String dir, int rot) {
        String cur = dir;
        for (int i = 0; i < (rot & 3); i++) {
            cur = CW_DIR.getOrDefault(cur, cur);
        }
        return cur;
    }

    private static BBox pieceBBox(ParsedPiece p, int rot, int ox, int oy, int oz) {
        int rsx = (rot % 2 == 0) ? p.sx : p.sz;
        int rsz = (rot % 2 == 0) ? p.sz : p.sx;
        return new BBox(ox, oy, oz, ox + rsx - 1, oy + p.sy - 1, oz + rsz - 1);
    }

    private static List<JigsawNode> extractJigsaws(ParsedPiece p, int rot, int ox, int oy, int oz) {
        List<JigsawNode> list = new ArrayList<>();
        for (BlockEntry b : p.blocks) {
            PaletteEntry pe = p.palette.get(b.state);
            if (!"minecraft:jigsaw".equals(pe.id) || b.nbt == null) {
                continue;
            }
            BlockPos rp = rotatePosCw(b.pos.x, b.pos.y, b.pos.z, p.sx, p.sz, rot);
            String orient = pe.properties.get("orientation");
            String baseDir = orient.substring(0, orient.indexOf('_'));
            String wdir = rotateDirCw(baseDir, rot);
            int prio = ((Number) b.nbt.getOrDefault("selection_priority", 0)).intValue();
            list.add(new JigsawNode(
                    new BlockPos(ox + rp.x, oy + rp.y, oz + rp.z),
                    wdir,
                    String.valueOf(b.nbt.get("name")),
                    String.valueOf(b.nbt.get("target")),
                    String.valueOf(b.nbt.get("pool")),
                    prio
            ));
        }
        list.sort(Comparator.comparingInt(JigsawNode::priority).reversed());
        return list;
    }

    private static AssemblyResult simulateJigsawAssembly(int startRot, String corName, String chName, String sideName) {
        Map<String, String> poolMap = Map.of(
                "latexcraft:" + STRUCT_ID + "/corridors", corName,
                "latexcraft:" + STRUCT_ID + "/chambers", chName,
                "latexcraft:" + STRUCT_ID + "/side_rooms", sideName,
                "latexcraft:" + STRUCT_ID + "/caps", "cap_sealed_obsidian_reliquary"
        );

        ParsedPiece start = pieces.get("vault_central_treasury");
        List<PlacedPiece> placed = new ArrayList<>();
        placed.add(new PlacedPiece(start, startRot, 0, 0, 0, pieceBBox(start, startRot, 0, 0, 0)));
        ArrayDeque<int[]> q = new ArrayDeque<>();
        q.add(new int[]{0, 0});

        while (!q.isEmpty()) {
            int[] item = q.poll();
            int pidx = item[0];
            int depth = item[1];
            if (depth >= 3) {
                continue;
            }
            PlacedPiece parent = placed.get(pidx);
            for (JigsawNode j : extractJigsaws(parent.piece, parent.rot, parent.ox, parent.oy, parent.oz)) {
                if ("minecraft:empty".equals(j.pool)) {
                    continue;
                }
                String childKey = poolMap.get(j.pool);
                assertNotNull(childKey, "Unknown jigsaw pool " + j.pool);
                ParsedPiece child = pieces.get(childKey);
                int[] d = DIR_DELTA.get(j.dir);
                BlockPos attachWorld = new BlockPos(j.wpos.x + d[0], j.wpos.y + d[1], j.wpos.z + d[2]);
                String needDir = OPPOSITE_DIR.get(j.dir);

                boolean attached = false;
                for (int crot = 0; crot < 4 && !attached; crot++) {
                    for (JigsawNode cj : extractJigsaws(child, crot, 0, 0, 0)) {
                        if (cj.name.equals(j.target) && cj.dir.equals(needDir)) {
                            int cox = attachWorld.x - cj.wpos.x;
                            int coy = attachWorld.y - cj.wpos.y;
                            int coz = attachWorld.z - cj.wpos.z;
                            BBox cbox = pieceBBox(child, crot, cox, coy, coz);
                            for (PlacedPiece other : placed) {
                                assertFalse(cbox.overlaps(other.box),
                                        "Jigsaw collision: " + child.name + " " + cbox + " overlaps " + other.piece.name + " " + other.box);
                            }
                            placed.add(new PlacedPiece(child, crot, cox, coy, coz, cbox));
                            q.add(new int[]{placed.size() - 1, depth + 1});
                            attached = true;
                            break;
                        }
                    }
                }
                assertTrue(attached, "Failed to attach " + childKey + " to " + parent.piece.name);
            }
        }

        // Build combined voxel grid & run 3D player reachability BFS to all chests
        Map<BlockPos, String> world = new HashMap<>(40000);
        List<BlockPos> chests = new ArrayList<>();
        int minX = Integer.MAX_VALUE, minY = Integer.MAX_VALUE, minZ = Integer.MAX_VALUE;
        int maxX = Integer.MIN_VALUE, maxY = Integer.MIN_VALUE, maxZ = Integer.MIN_VALUE;

        for (PlacedPiece pp : placed) {
            minX = Math.min(minX, pp.box.minX); minY = Math.min(minY, pp.box.minY); minZ = Math.min(minZ, pp.box.minZ);
            maxX = Math.max(maxX, pp.box.maxX); maxY = Math.max(maxY, pp.box.maxY); maxZ = Math.max(maxZ, pp.box.maxZ);
            for (BlockEntry b : pp.piece.blocks) {
                BlockPos rp = rotatePosCw(b.pos.x, b.pos.y, b.pos.z, pp.piece.sx, pp.piece.sz, pp.rot);
                BlockPos wp = new BlockPos(pp.ox + rp.x, pp.oy + rp.y, pp.oz + rp.z);
                String bid = pp.piece.palette.get(b.state).id;
                String eff = "minecraft:jigsaw".equals(bid) ? "minecraft:air" : bid;
                world.put(wp, eff);
                if ("minecraft:chest".equals(eff)) {
                    chests.add(wp);
                }
            }
        }

        Set<String> passable = new HashSet<>(EXOTIC_PLANTS);
        passable.addAll(List.of(
                "minecraft:air",
                "minecraft:lever",
                "latexcraft:cell_light_strip",
                "latexcraft:reinforced_prison_door",
                "latexcraft:latex_goo_trap",
                "latexcraft:pressure_goo_mine",
                "latexcraft:hanging_goo_tendril",
                "latexcraft:bioluminescent_shelf_fungus",
                "latexcraft:resin_lotus"
        ));

        Set<String> thinBlocking = Set.of(
                "latexcraft:steel_prison_bars",
                "latexcraft:rubber_prison_bars",
                "latexcraft:latex_prison_bars",
                "latexcraft:industrial_steel_railing",
                "latexcraft:reinforced_latex_glass_pane",
                "latexcraft:vulcanized_basalt_wall",
                "minecraft:iron_bars"
        );

        BlockPos startPos = rotatePosCw(10, 2, 5, start.sx, start.sz, startRot);
        Set<BlockPos> visited = new HashSet<>();
        ArrayDeque<BlockPos> bfs = new ArrayDeque<>();
        visited.add(startPos);
        bfs.add(startPos);

        while (!bfs.isEmpty()) {
            BlockPos c = bfs.poll();
            for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                for (int dy : new int[]{0, 1, -1, -2}) {
                    BlockPos nb = new BlockPos(c.x + d[0], c.y + dy, c.z + d[1]);
                    if (visited.contains(nb)) {
                        continue;
                    }
                    String below = world.getOrDefault(new BlockPos(nb.x, nb.y - 1, nb.z), "minecraft:air");
                    if (passable.contains(below) || FLUID_BLOCKS.contains(below) || thinBlocking.contains(below)) {
                        continue;
                    }
                    String feet = world.getOrDefault(nb, "minecraft:air");
                    String head = world.getOrDefault(new BlockPos(nb.x, nb.y + 1, nb.z), "minecraft:air");
                    if (!passable.contains(feet) || !passable.contains(head)) {
                        continue;
                    }
                    if (dy == 1 && !passable.contains(world.getOrDefault(new BlockPos(c.x, c.y + 2, c.z), "minecraft:air"))) {
                        continue;
                    }
                    visited.add(nb);
                    bfs.add(nb);
                }
            }
        }

        int reachable = 0;
        for (BlockPos ch : chests) {
            boolean ok = false;
            for (int dx = -2; dx <= 2 && !ok; dx++) {
                for (int dz = -2; dz <= 2 && !ok; dz++) {
                    if (Math.abs(dx) + Math.abs(dz) > 2) {
                        continue;
                    }
                    for (int dy = -1; dy <= 1; dy++) {
                        if (visited.contains(new BlockPos(ch.x + dx, ch.y + dy, ch.z + dz))) {
                            ok = true;
                            break;
                        }
                    }
                }
            }
            if (ok) {
                reachable++;
            }
        }

        return new AssemblyResult(
                placed.size(),
                maxX - minX + 1,
                maxY - minY + 1,
                maxZ - minZ + 1,
                reachable,
                chests.size()
        );
    }

    // -------------------------------------------------------------------------
    // Pure-Java Big-Endian GZIP NBT & UTF-8 JSON Readers
    // -------------------------------------------------------------------------

    private record PaletteEntry(
            String id,
            Map<String, String> properties,
            boolean hasLegacyName,
            boolean hasLegacyProperties
    ) {}

    private record BlockEntry(BlockPos pos, int state, Map<String, Object> nbt) {}

    private static final class ParsedPiece {
        final String name;
        final int dataVersion;
        final int sx, sy, sz;
        final List<PaletteEntry> palette;
        final List<BlockEntry> blocks;
        final Map<BlockPos, BlockEntry> grid;

        ParsedPiece(String name, int dataVersion, int sx, int sy, int sz,
                    List<PaletteEntry> palette, List<BlockEntry> blocks) {
            this.name = name;
            this.dataVersion = dataVersion;
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.palette = palette;
            this.blocks = blocks;
            Map<BlockPos, BlockEntry> m = new HashMap<>(blocks.size() * 2);
            for (BlockEntry b : blocks) {
                assertTrue(b.pos.x >= 0 && b.pos.x < sx && b.pos.y >= 0 && b.pos.y < sy && b.pos.z >= 0 && b.pos.z < sz,
                        name + ": block out of bounds " + b.pos);
                assertTrue(b.state >= 0 && b.state < palette.size(), name + ": invalid palette index " + b.state);
                assertEquals(null, m.put(b.pos, b), name + ": duplicate block coordinate " + b.pos);
            }
            this.grid = m;
        }

        String blockIdAt(int x, int y, int z) {
            BlockEntry b = grid.get(new BlockPos(x, y, z));
            return b == null ? "minecraft:air" : palette.get(b.state).id;
        }
    }

    @SuppressWarnings("unchecked")
    private static ParsedPiece parseNbtPiece(String name, Path nbtPath) throws IOException {
        byte[] raw = Files.readAllBytes(nbtPath);
        assertTrue(raw.length > 18 && raw[0] == (byte) 0x1F && raw[1] == (byte) 0x8B,
                name + ": invalid GZIP header");
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(
                new GZIPInputStream(new ByteArrayInputStream(raw))))) {
            assertEquals(10, in.readUnsignedByte(), name + ": root must be TAG_Compound");
            in.readUTF();
            root = (Map<String, Object>) readTagPayload(in, 10);
        }

        int dv = ((Number) root.get("DataVersion")).intValue();
        List<Number> size = (List<Number>) root.get("size");
        assertEquals(3, size.size());
        int sx = size.get(0).intValue();
        int sy = size.get(1).intValue();
        int sz = size.get(2).intValue();

        List<Map<String, Object>> rawPal = (List<Map<String, Object>>) root.get("palette");
        List<PaletteEntry> palette = new ArrayList<>(rawPal.size());
        for (Map<String, Object> pe : rawPal) {
            String id = pe.get("id") instanceof String s ? s : null;
            Map<String, String> props = readStringMap(pe.get("properties"));
            boolean hasLegacyName = pe.containsKey("Name");
            boolean hasLegacyProps = pe.containsKey("Properties");
            palette.add(new PaletteEntry(id, props, hasLegacyName, hasLegacyProps));
        }

        List<Map<String, Object>> rawBlocks = (List<Map<String, Object>>) root.get("blocks");
        List<BlockEntry> blocks = new ArrayList<>(rawBlocks.size());
        for (Map<String, Object> be : rawBlocks) {
            List<Number> pos = (List<Number>) be.get("pos");
            int state = ((Number) be.get("state")).intValue();
            Map<String, Object> nbt = be.get("nbt") instanceof Map<?, ?> m ? (Map<String, Object>) m : null;
            blocks.add(new BlockEntry(new BlockPos(pos.get(0).intValue(), pos.get(1).intValue(), pos.get(2).intValue()), state, nbt));
        }
        return new ParsedPiece(name, dv, sx, sy, sz, palette, blocks);
    }

    @SuppressWarnings("unchecked")
    private static Map<String, String> readStringMap(Object raw) {
        if (!(raw instanceof Map<?, ?> m)) {
            return Collections.emptyMap();
        }
        Map<String, String> out = new HashMap<>();
        for (Map.Entry<?, ?> e : ((Map<Object, Object>) m).entrySet()) {
            out.put(String.valueOf(e.getKey()), String.valueOf(e.getValue()));
        }
        return Collections.unmodifiableMap(out);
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
                byte[] b = new byte[len];
                in.readFully(b);
                yield b;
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
                    int t = in.readUnsignedByte();
                    if (t == 0) {
                        break;
                    }
                    String k = in.readUTF();
                    map.put(k, readTagPayload(in, t));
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

    private static String readUtf8NoBomNoCrlf(Path p) throws IOException {
        byte[] raw = Files.readAllBytes(p);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + p);
        String text = new String(raw, StandardCharsets.UTF_8);
        assertFalse(text.contains("\r"), "CRLF line ending detected in " + p);
        return text;
    }

    private static JsonObject parseJsonNoBomNoCrlf(Path p) throws IOException {
        return JsonParser.parseString(readUtf8NoBomNoCrlf(p)).getAsJsonObject();
    }
}
