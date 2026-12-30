package com.latexcraft.v2.dim;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.ModIdsV2;
import java.io.BufferedInputStream;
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
 * Standalone MC 26.4 integrity, GZIP NBT topology, blockstate, biome-tag, template-pool,
 * structure JSON, and chest loot-table verification suite for the 5 Track-F Crimson Grotto
 * &amp; Abyss Canyon landmarks.
 */
class CrimsonAbyssLandmarksTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final int MAX_PIECE_EXTENT = 32;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final Map<String, List<String>> EXPECTED_BIOMES = new LinkedHashMap<>();

    static {
        EXPECTED_BIOMES.put("crimson_grotto_bell_tower", List.of("latexcraft:crimson_resin_grottos"));
        EXPECTED_BIOMES.put("abyss_canyon_suspension_bridge", List.of("latexcraft:bioluminescent_abyss_canyon"));
        EXPECTED_BIOMES.put("glowing_resin_alchemist_hut", List.of(
                "latexcraft:crimson_resin_grottos", "latexcraft:bioluminescent_abyss_canyon"));
        EXPECTED_BIOMES.put("rose_crystal_monolith_circle", List.of(
                "latexcraft:crimson_resin_grottos", "latexcraft:amethyst_crystal_savanna"));
        EXPECTED_BIOMES.put("abyssal_overlook_balcony", List.of(
                "latexcraft:bioluminescent_abyss_canyon", "latexcraft:obsidian_spire_highlands"));
    }

    private static final Set<String> CANONICAL_TEN_BIOMES = Set.of(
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

    private static final Set<String> VALID_SOILS = Set.of(
            "latexcraft:dim_rubber_grass",
            "latexcraft:glossy_obsidian_turf",
            "latexcraft:latex_basin_mud",
            "latexcraft:rubber_waste_rock",
            "latexcraft:crimson_resin_stone",
            "latexcraft:vulcanized_basalt",
            "latexcraft:metallic_rubber_shale",
            "latexcraft:citadel_slate_block"
    );

    private static final Set<String> VALID_LOTUS_LIQUIDS = Set.of(
            "latexcraft:liquid_goo_block",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block",
            "minecraft:water"
    );

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "latexcraft:cell_light_strip",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_latex_glass_pane",
            "latexcraft:vulcanized_basalt_wall",
            "minecraft:iron_chain",
            "latexcraft:hanging_goo_tendril"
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
    private static Map<String, Set<String>> allowedBlockstatePropKeys;
    private static Map<String, ParsedStructure> parsedStructures;

    @BeforeAll
    static void loadLandmarksAndSchemas() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");

        registeredLatexBlocks = new HashSet<>();
        allowedBlockstatePropKeys = new HashMap<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("blockstates"))) {
            for (Path p : walk.filter(f -> f.toString().endsWith(".json")).toList()) {
                String fn = p.getFileName().toString();
                String id = "latexcraft:" + fn.substring(0, fn.length() - 5);
                registeredLatexBlocks.add(id);
                allowedBlockstatePropKeys.put(id, extractBlockstatePropertyKeys(p));
            }
        }

        registeredLatexItems = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            walk.filter(f -> f.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                registeredLatexItems.add("latexcraft:" + fn.substring(0, fn.length() - 5));
            });
        }

        registeredLatexEntities = new HashSet<>();
        for (String id : ModIdsV2.ENTITY_IDS) {
            registeredLatexEntities.add("latexcraft:" + id);
        }

        parsedStructures = new LinkedHashMap<>();
        for (String id : EXPECTED_BIOMES.keySet()) {
            Path nbtPath = dataRoot.resolve("structure/" + id + ".nbt");
            assertTrue(Files.isRegularFile(nbtPath), "Missing structure NBT: " + nbtPath);
            parsedStructures.put(id, parseStructureNbt(id, nbtPath));
        }
    }

    @Test
    void allFiveLandmarksHaveValidDataVersionDimensionsAndMc264Blockstates() {
        assertEquals(5, parsedStructures.size());
        for (ParsedStructure s : parsedStructures.values()) {
            assertEquals(MC_26_4_DATA_VERSION, s.dataVersion, s.name + ": expected MC 26.4 DataVersion 5136");
            assertTrue(s.sx > 0 && s.sx <= MAX_PIECE_EXTENT, s.name + ": sx out of 1..32: " + s.sx);
            assertTrue(s.sy > 0 && s.sy <= MAX_PIECE_EXTENT, s.name + ": sy out of 1..32: " + s.sy);
            assertTrue(s.sz > 0 && s.sz <= MAX_PIECE_EXTENT, s.name + ": sz out of 1..32: " + s.sz);
            assertFalse(s.palette.isEmpty(), s.name + ": empty palette");
            assertFalse(s.grid.isEmpty(), s.name + ": empty block list");

            for (PaletteEntry pe : s.palette) {
                assertFalse("latexcraft:latex_tank_medium".equals(pe.name),
                        s.name + ": forbidden latex_tank_medium in structure");
                assertFalse("minecraft:chain".equals(pe.name),
                        s.name + ": legacy minecraft:chain must be minecraft:iron_chain in MC 26.4");
                assertFalse("latexcraft:latex_tree_seeds".equals(pe.name)
                                || "latexcraft:latex_tree_sapling".equals(pe.name)
                                || "latexcraft:latex_tree_fruit_block".equals(pe.name),
                        s.name + ": forbidden boss-exclusive tree block: " + pe.name);
                if ("latexcraft:vulcanized_basalt".equals(pe.name)) {
                    assertFalse(pe.props.containsKey("axis"),
                            s.name + ": plain vulcanized_basalt must NOT have 'axis' property");
                }

                if (pe.name.startsWith("latexcraft:")) {
                    assertTrue(registeredLatexBlocks.contains(pe.name),
                            s.name + ": unregistered latexcraft block in palette: " + pe.name);
                    Set<String> allowed = allowedBlockstatePropKeys.getOrDefault(pe.name, Set.of());
                    for (String propKey : pe.props.keySet()) {
                        // Waterlogged/powered/level/tank runtime state properties exist on Block classes even when
                        // omitted from visual blockstate variant keys; verify every other key explicitly.
                        if ("waterlogged".equals(propKey) || "powered".equals(propKey) || "level".equals(propKey)) {
                            continue;
                        }
                        if ("latexcraft:latex_tank_small".equals(pe.name)
                                && Set.of("facing", "liquid", "part", "controller").contains(propKey)) {
                            continue;
                        }
                        assertTrue(allowed.contains(propKey),
                                s.name + ": invalid property '" + propKey + "' on " + pe.name + " (allowed=" + allowed + ")");
                    }
                } else {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.name).matches(),
                            s.name + ": invalid vanilla block ID: " + pe.name);
                }
            }
        }
    }

    @Test
    void allFiveLandmarksHaveZeroFloatingBlocksValidSupportsAndAccessibleLootChests() {
        for (ParsedStructure s : parsedStructures.values()) {
            // 6-neighbor BFS from y=0 foundation skirt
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
            assertFalse(visited.isEmpty(), s.name + ": missing y=0 foundation skirt");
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
            assertTrue(floating.isEmpty(), s.name + ": floating blocks detected: " + floating.stream().limit(5).toList());

            int chests = 0;
            for (Map.Entry<BlockPosKey, PlacedBlock> e : s.grid.entrySet()) {
                BlockPosKey p = e.getKey();
                PaletteEntry pe = e.getValue().palette;
                Map<String, Object> be = e.getValue().beNbt;

                switch (pe.name) {
                    case "latexcraft:cell_light_strip" -> {
                        int[] d = OPPOSITE_DELTA.get(pe.props.get("facing"));
                        assertNotNull(d, s.name + ": invalid light facing at " + p);
                        String sup = s.blockId(p.x + d[0], p.y + d[1], p.z + d[2]);
                        assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                                s.name + ": weakly backed cell_light_strip at " + p + " by " + sup);
                    }
                    case "minecraft:chest" -> {
                        chests++;
                        String above = s.blockId(p.x, p.y + 1, p.z);
                        assertTrue("minecraft:air".equals(above) || "latexcraft:containment_glass".equals(above),
                                s.name + ": chest blocked above at " + p + " by " + above);
                        assertFalse("minecraft:air".equals(s.blockId(p.x, p.y - 1, p.z)),
                                s.name + ": floating chest at " + p);
                        assertNotNull(be, s.name + ": chest missing BlockEntity NBT at " + p);
                        String lootId = (String) be.get("LootTable");
                        assertNotNull(lootId, s.name + ": chest missing LootTable at " + p);
                        assertTrue(lootId.startsWith("latexcraft:chests/"),
                                s.name + ": unexpected chest loot table " + lootId);
                        Path lootPath = dataRoot.resolve("loot_table/" + lootId.substring("latexcraft:".length()) + ".json");
                        assertTrue(Files.isRegularFile(lootPath), s.name + ": missing loot table file " + lootPath);
                    }
                    case "latexcraft:hanging_goo_tendril" -> {
                        assertFalse("minecraft:air".equals(s.blockId(p.x, p.y + 1, p.z)),
                                s.name + ": floating hanging_goo_tendril at " + p);
                        String expectedTip = "latexcraft:hanging_goo_tendril".equals(s.blockId(p.x, p.y - 1, p.z))
                                ? "false" : "true";
                        assertEquals(expectedTip, pe.props.get("tip"), s.name + ": wrong tendril tip at " + p);
                    }
                    case "latexcraft:resin_lotus" -> assertTrue(
                            VALID_LOTUS_LIQUIDS.contains(s.blockId(p.x, p.y - 1, p.z)),
                            s.name + ": resin_lotus not above liquid at " + p);
                    case "latexcraft:glowing_resin_bush", "latexcraft:velvet_rubber_blossom", "latexcraft:luminous_goo_bell" ->
                            assertTrue(VALID_SOILS.contains(s.blockId(p.x, p.y - 1, p.z)),
                                    s.name + ": plant " + pe.name + " on invalid soil " + s.blockId(p.x, p.y - 1, p.z) + " at " + p);
                    case "latexcraft:latex_tank_small" -> {
                        assertNotNull(be, s.name + ": small tank missing BE at " + p);
                        assertEquals(0, ((Number) be.get("MasterOffsetX")).intValue());
                        assertEquals(0, ((Number) be.get("MasterOffsetZ")).intValue());
                        if ("bottom".equals(pe.props.get("part"))) {
                            assertEquals("latexcraft:latex_tank_small", s.blockId(p.x, p.y + 1, p.z));
                        } else {
                            assertEquals("latexcraft:latex_tank_small", s.blockId(p.x, p.y - 1, p.z));
                        }
                    }
                    case "latexcraft:reinforced_prison_door" -> {
                        if ("lower".equals(pe.props.get("half"))) {
                            assertEquals("latexcraft:reinforced_prison_door", s.blockId(p.x, p.y + 1, p.z));
                        } else {
                            assertEquals("latexcraft:reinforced_prison_door", s.blockId(p.x, p.y - 1, p.z));
                        }
                    }
                    case "minecraft:iron_chain" -> {
                        if ("y".equals(pe.props.get("axis"))) {
                            assertFalse("minecraft:air".equals(s.blockId(p.x, p.y + 1, p.z)),
                                    s.name + ": floating iron_chain at " + p);
                        }
                    }
                    case "minecraft:bell" -> {
                        if ("ceiling".equals(pe.props.get("attachment"))) {
                            assertFalse("minecraft:air".equals(s.blockId(p.x, p.y + 1, p.z)),
                                    s.name + ": floating ceiling bell at " + p);
                        }
                    }
                    default -> {
                        if (pe.name.endsWith("_stairs") && "bottom".equals(pe.props.getOrDefault("half", "bottom"))) {
                            for (int dy = 1; dy <= 2; dy++) {
                                if (p.y + dy < s.sy) {
                                    String above = s.blockId(p.x, p.y + dy, p.z);
                                    assertTrue("minecraft:air".equals(above) || "latexcraft:cell_light_strip".equals(above),
                                            s.name + ": stair headroom blocked at " + p + " y+" + dy + " by " + above);
                                }
                            }
                        }
                    }
                }
            }
            assertTrue(chests >= 2, s.name + ": expected >=2 loot chests, found " + chests);
        }
    }

    @Test
    void worldgenStructureTemplatePoolBiomeTagsAndLootTablesAreValidMc264AndBomFree() throws IOException {
        for (Map.Entry<String, List<String>> entry : EXPECTED_BIOMES.entrySet()) {
            String id = entry.getKey();
            List<String> expectedBiomes = entry.getValue();

            // 1. Template pool
            Path poolPath = dataRoot.resolve("worldgen/template_pool/" + id + ".json");
            JsonObject pool = readCleanJsonObject(poolPath);
            assertEquals("minecraft:empty", pool.get("fallback").getAsString());
            JsonArray elems = pool.getAsJsonArray("elements");
            assertEquals(1, elems.size());
            JsonObject elem = elems.get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("minecraft:single_pool_element", elem.get("element_type").getAsString());
            assertEquals("latexcraft:" + id, elem.get("location").getAsString());

            // 2. Biome tag
            Path tagPath = dataRoot.resolve("tags/worldgen/biome/has_structure/" + id + ".json");
            JsonObject tag = readCleanJsonObject(tagPath);
            assertFalse(tag.get("replace").getAsBoolean());
            List<String> actualBiomes = new ArrayList<>();
            for (JsonElement b : tag.getAsJsonArray("values")) {
                String bid = b.getAsString();
                assertTrue(CANONICAL_TEN_BIOMES.contains(bid), id + ": unknown biome in tag: " + bid);
                actualBiomes.add(bid);
            }
            assertEquals(expectedBiomes, actualBiomes, id + ": biome tag mismatch");

            // 3. Structure JSON
            Path structPath = dataRoot.resolve("worldgen/structure/" + id + ".json");
            JsonObject struct = readCleanJsonObject(structPath);
            assertEquals("minecraft:jigsaw", struct.get("type").getAsString());
            assertEquals("#latexcraft:has_structure/" + id, struct.get("biomes").getAsString());
            assertEquals("latexcraft:" + id, struct.get("start_pool").getAsString());
            assertEquals("surface_structures", struct.get("step").getAsString());
            assertEquals(1, struct.get("size").getAsInt());
            JsonArray spawns = struct.getAsJsonObject("spawn_overrides")
                    .getAsJsonObject("monster")
                    .getAsJsonArray("spawns");
            assertFalse(spawns.isEmpty(), id + ": empty monster spawns");
            for (JsonElement sp : spawns) {
                String ent = sp.getAsJsonObject().get("type").getAsString();
                assertTrue(registeredLatexEntities.contains(ent), id + ": unregistered spawn entity " + ent);
            }

            // 4. MC 26.4 Chest Loot Table
            Path lootPath = dataRoot.resolve("loot_table/chests/" + id + ".json");
            JsonObject loot = readCleanJsonObject(lootPath);
            assertEquals("minecraft:chest", loot.get("type").getAsString());
            assertEquals("latexcraft:chests/" + id, loot.get("random_sequence").getAsString());
            Set<String> seenItems = new HashSet<>();
            for (JsonElement pEl : loot.getAsJsonArray("pools")) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    JsonObject eo = eEl.getAsJsonObject();
                    assertFalse(eo.has("functions"), id + ": legacy 'functions' found in MC 26.4 loot table (use 'modifier')");
                    String item = eo.get("name").getAsString();
                    assertFalse("latexcraft:latex_tree_seeds".equals(item), id + ": forbidden boss-only latex_tree_seeds");
                    assertTrue(seenItems.add(item), id + ": duplicate loot item " + item);
                    if (item.startsWith("latexcraft:")) {
                        assertTrue(registeredLatexItems.contains(item), id + ": unregistered latexcraft loot item " + item);
                    } else {
                        assertTrue(VALID_MINECRAFT_ID.matcher(item).matches(), id + ": invalid vanilla loot item " + item);
                    }
                }
            }
            assertTrue(seenItems.size() >= 10, id + ": expected >=10 distinct loot items, got " + seenItems.size());
        }
    }

    // -------------------------------------------------------------------------
    // Helpers & Minimal Big-Endian GZIP NBT Reader
    // -------------------------------------------------------------------------

    private static JsonObject readCleanJsonObject(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM found in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }

    private static Set<String> extractBlockstatePropertyKeys(Path bsPath) throws IOException {
        JsonObject root = JsonParser.parseString(Files.readString(bsPath, StandardCharsets.UTF_8)).getAsJsonObject();
        Set<String> keys = new HashSet<>();
        if (root.has("variants")) {
            for (String variantKey : root.getAsJsonObject("variants").keySet()) {
                if (!variantKey.isEmpty()) {
                    for (String seg : variantKey.split(",")) {
                        keys.add(seg.split("=", 2)[0]);
                    }
                }
            }
        }
        if (root.has("multipart")) {
            for (JsonElement partEl : root.getAsJsonArray("multipart")) {
                JsonObject part = partEl.getAsJsonObject();
                if (part.has("when") && part.get("when").isJsonObject()) {
                    collectWhenKeys(part.getAsJsonObject("when"), keys);
                }
            }
        }
        return keys;
    }

    private static void collectWhenKeys(JsonObject when, Set<String> out) {
        for (Map.Entry<String, JsonElement> e : when.entrySet()) {
            if (("OR".equals(e.getKey()) || "AND".equals(e.getKey())) && e.getValue().isJsonArray()) {
                for (JsonElement sub : e.getValue().getAsJsonArray()) {
                    if (sub.isJsonObject()) {
                        collectWhenKeys(sub.getAsJsonObject(), out);
                    }
                }
            } else {
                out.add(e.getKey());
            }
        }
    }

    @SuppressWarnings("unchecked")
    private static ParsedStructure parseStructureNbt(String name, Path path) throws IOException {
        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(new GZIPInputStream(Files.newInputStream(path))))) {
            byte rootType = in.readByte();
            assertEquals(10, rootType, name + ": root NBT tag must be TAG_Compound");
            in.readUTF();
            root = (Map<String, Object>) readTagPayload(in, 10);
        }
        int dataVersion = ((Number) root.get("DataVersion")).intValue();
        List<Object> size = (List<Object>) root.get("size");
        int sx = ((Number) size.get(0)).intValue();
        int sy = ((Number) size.get(1)).intValue();
        int sz = ((Number) size.get(2)).intValue();

        List<PaletteEntry> palette = new ArrayList<>();
        for (Object pObj : (List<Object>) root.get("palette")) {
            Map<String, Object> pm = (Map<String, Object>) pObj;
            assertTrue(pm.containsKey("id"), name + ": MC 26.4 palette entry MUST use lowercase 'id'");
            assertFalse(pm.containsKey("Name"), name + ": forbidden legacy uppercase 'Name' in MC 26.4 palette");
            assertFalse(pm.containsKey("Properties"), name + ": forbidden legacy uppercase 'Properties' in MC 26.4 palette");
            String bname = (String) pm.get("id");
            assertNotNull(bname, name + ": null palette 'id'");
            Map<String, String> props = new HashMap<>();
            if (pm.containsKey("properties")) {
                Map<String, Object> rawProps = (Map<String, Object>) pm.get("properties");
                for (Map.Entry<String, Object> pe : rawProps.entrySet()) {
                    props.put(pe.getKey(), String.valueOf(pe.getValue()));
                }
            }
            palette.add(new PaletteEntry(bname, props));
        }

        Map<BlockPosKey, PlacedBlock> grid = new HashMap<>();
        for (Object bObj : (List<Object>) root.get("blocks")) {
            Map<String, Object> bm = (Map<String, Object>) bObj;
            List<Object> pos = (List<Object>) bm.get("pos");
            int x = ((Number) pos.get(0)).intValue();
            int y = ((Number) pos.get(1)).intValue();
            int z = ((Number) pos.get(2)).intValue();
            int state = ((Number) bm.get("state")).intValue();
            Map<String, Object> be = (Map<String, Object>) bm.get("nbt");
            grid.put(new BlockPosKey(x, y, z), new PlacedBlock(palette.get(state), be));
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
                    int t = in.readUnsignedByte();
                    if (t == 0) {
                        break;
                    }
                    String key = in.readUTF();
                    map.put(key, readTagPayload(in, t));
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

    private record BlockPosKey(int x, int y, int z) {}

    private record PaletteEntry(String name, Map<String, String> props) {}

    private record PlacedBlock(PaletteEntry palette, Map<String, Object> beNbt) {}

    private record ParsedStructure(
            String name,
            int dataVersion,
            int sx,
            int sy,
            int sz,
            List<PaletteEntry> palette,
            Map<BlockPosKey, PlacedBlock> grid
    ) {
        String blockId(int x, int y, int z) {
            PlacedBlock pb = grid.get(new BlockPosKey(x, y, z));
            return pb == null ? "minecraft:air" : pb.palette.name;
        }
    }
}
