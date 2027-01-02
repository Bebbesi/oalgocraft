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
 * Dynamic, pure-Java GZIP NBT structure template, palette registry, foundation-skirt,
 * chest loot-table, and worldgen {@code structure -> template_pool -> .nbt} auditor.
 *
 * <p>Unlike fixed-list audits, this suite dynamically discovers EVERY {@code .nbt} file under
 * {@code data/latexcraft/structure/}, every {@code worldgen/structure/*.json}, every
 * {@code worldgen/template_pool/*.json}, and every {@code worldgen/structure_set/*.json}, so
 * newly added structures (up to 20/20+ templates) are automatically verified without modifying
 * test constants.
 */
class LatexStructureTemplatesIntegrityTest {

    private static final String NAMESPACE_PREFIX = ModIds.MOD_ID + ":";
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");
    private static final Pattern VALID_LATEX_PATH = Pattern.compile("^[a-z0-9_]+(/[a-z0-9_]+)*$");

    private static final Set<String> NON_STRUCTURAL_BLOCKS = Set.of(
            "minecraft:air",
            "minecraft:cave_air",
            "minecraft:void_air",
            "minecraft:structure_void"
    );

    private static final Set<String> SUPPORTED_TERRAIN_ADAPTATIONS = Set.of(
            "beard_box",
            "beard_thin",
            "bury",
            "encapsulate",
            "none"
    );

    private static Path dataRoot;
    private static Path structureDir;
    private static Path worldgenStructureDir;
    private static Path templatePoolDir;
    private static Path structureSetDir;
    private static Path lootTableDir;

    private static Set<String> registeredLatexBlockIds;
    private static Set<String> registeredLatexEntityIds;
    private static Map<String, ParsedTemplate> discoveredTemplates;

    @BeforeAll
    static void discoverAllTemplatesAndRegistries() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root containing src/main/resources/data/latexcraft");

        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");
        structureDir = dataRoot.resolve("structure");
        worldgenStructureDir = dataRoot.resolve("worldgen/structure");
        templatePoolDir = dataRoot.resolve("worldgen/template_pool");
        structureSetDir = dataRoot.resolve("worldgen/structure_set");
        lootTableDir = dataRoot.resolve("loot_table");

        assertTrue(Files.isDirectory(structureDir), "Missing structure directory: " + structureDir);
        assertTrue(Files.isDirectory(worldgenStructureDir), "Missing worldgen/structure directory: " + worldgenStructureDir);
        assertTrue(Files.isDirectory(templatePoolDir), "Missing worldgen/template_pool directory: " + templatePoolDir);
        assertTrue(Files.isDirectory(lootTableDir), "Missing loot_table directory: " + lootTableDir);

        // Build authoritative registered latexcraft:* block ID set strictly from ModIds + ModIdsV2 + V3.
        registeredLatexBlockIds = new HashSet<>();
        for (String id : ModIds.BLOCK_IDS) {
            registeredLatexBlockIds.add(NAMESPACE_PREFIX + id);
        }
        registeredLatexBlockIds.add(NAMESPACE_PREFIX + ModIds.LIQUID_LATEX_BLOCK);
        for (String id : ModIdsV2.BLOCK_IDS) {
            registeredLatexBlockIds.add(NAMESPACE_PREFIX + id);
        }
        for (String id : com.latexcraft.v3.V3TestRegistrySupport.allV3BlockIds()) {
            registeredLatexBlockIds.add(NAMESPACE_PREFIX + id);
        }

        registeredLatexEntityIds = new HashSet<>();
        for (String id : ModIds.ENTITY_IDS) {
            registeredLatexEntityIds.add(NAMESPACE_PREFIX + id);
        }
        for (String id : ModIdsV2.ENTITY_IDS) {
            registeredLatexEntityIds.add(NAMESPACE_PREFIX + id);
        }
        for (String id : com.latexcraft.v3.V3TestRegistrySupport.allV3EntityIds()) {
            registeredLatexEntityIds.add(NAMESPACE_PREFIX + id);
        }

        // Dynamically discover and parse EVERY .nbt under data/latexcraft/structure/ (including subdirectories).
        List<Path> nbtFiles;
        try (Stream<Path> walk = Files.walk(structureDir)) {
            nbtFiles = walk
                    .filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".nbt"))
                    .sorted()
                    .toList();
        }
        assertFalse(nbtFiles.isEmpty(), "Expected at least one .nbt template under " + structureDir);

        discoveredTemplates = new LinkedHashMap<>();
        for (Path nbtPath : nbtFiles) {
            String rel = toRelativeResourceId(structureDir, nbtPath, ".nbt");
            discoveredTemplates.put(rel, parseGzipNbtTemplate(rel, nbtPath));
        }
    }

    // -------------------------------------------------------------------------
    // 1. Valid GZIP NBT Structure Format: Non-Empty size, palette, and blocks
    // -------------------------------------------------------------------------

    @Test
    void everyNbtTemplateIsValidGzipNbtWithNonEmptySizePaletteAndBlocks() {
        assertFalse(discoveredTemplates.isEmpty(), "No .nbt templates discovered");

        for (ParsedTemplate t : discoveredTemplates.values()) {
            assertTrue(t.dataVersion > 0, t.id + ": missing or non-positive DataVersion");
            assertTrue(t.sx > 0 && t.sy > 0 && t.sz > 0,
                    t.id + ": invalid non-positive size [" + t.sx + ", " + t.sy + ", " + t.sz + "]");
            assertFalse(t.palette.isEmpty(), t.id + ": empty palette");
            assertFalse(t.blocks.isEmpty(), t.id + ": empty blocks list");

            // Ensure every block references an in-bounds palette entry and in-bounds coordinates,
            // and no duplicate block coordinates exist in the same template.
            Set<BlockPos> seenCoords = new HashSet<>(t.blocks.size() * 2);
            for (BlockEntry b : t.blocks) {
                assertTrue(b.pos.x >= 0 && b.pos.x < t.sx
                                && b.pos.y >= 0 && b.pos.y < t.sy
                                && b.pos.z >= 0 && b.pos.z < t.sz,
                        t.id + ": block pos out of bounds " + b.pos
                                + " for size [" + t.sx + "," + t.sy + "," + t.sz + "]");
                assertTrue(b.state >= 0 && b.state < t.palette.size(),
                        t.id + ": block state index " + b.state
                                + " out of palette range [0.." + (t.palette.size() - 1) + "]");
                assertTrue(seenCoords.add(b.pos),
                        t.id + ": duplicate block entry at coordinate " + b.pos);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 2. Every latexcraft:* Palette Block ID Exists in ModIds / ModIdsV2
    // -------------------------------------------------------------------------

    @Test
    void everyLatexCraftPaletteBlockIdIsRegisteredInModIdsOrModIdsV2() {
        List<String> failures = new ArrayList<>();

        for (ParsedTemplate t : discoveredTemplates.values()) {
            for (int idx = 0; idx < t.palette.size(); idx++) {
                PaletteEntry entry = t.palette.get(idx);
                String blockName = entry.name;
                assertNotNull(blockName, t.id + ": palette[" + idx + "] missing Name");
                assertFalse(blockName.isBlank(), t.id + ": palette[" + idx + "] has blank Name");

                if (blockName.startsWith(NAMESPACE_PREFIX)) {
                    if (!registeredLatexBlockIds.contains(blockName)) {
                        failures.add(t.id + " palette[" + idx + "] -> unregistered block '" + blockName + "'");
                    }
                } else if (blockName.startsWith("minecraft:")) {
                    if (!VALID_MINECRAFT_ID.matcher(blockName).matches()) {
                        failures.add(t.id + " palette[" + idx + "] -> malformed vanilla block '" + blockName + "'");
                    } else if ("minecraft:chain".equals(blockName)) {
                        failures.add(t.id + " palette[" + idx + "] -> legacy minecraft:chain (use minecraft:iron_chain in MC 26.4)");
                    }
                } else {
                    failures.add(t.id + " palette[" + idx + "] -> unexpected external namespace '" + blockName + "'");
                }
            }
        }

        assertTrue(failures.isEmpty(),
                "Unregistered or invalid block IDs in structure .nbt palettes:\n - "
                        + String.join("\n - ", failures));
    }

    // -------------------------------------------------------------------------
    // 3. Every Chest / Container Block-Entity LootTable Resolves to a Real JSON
    // -------------------------------------------------------------------------

    @Test
    void everyBlockEntityLootTableInNbtTemplatesResolvesToExistingValidJson() throws IOException {
        List<String> failures = new ArrayList<>();
        Set<String> verifiedTables = new HashSet<>();
        int totalLootHolders = 0;

        for (ParsedTemplate t : discoveredTemplates.values()) {
            for (BlockEntry b : t.blocks) {
                if (b.nbt == null) {
                    continue;
                }
                Object rawLootTable = b.nbt.get("LootTable");
                if (rawLootTable == null) {
                    continue;
                }

                totalLootHolders++;
                String blockName = t.palette.get(b.state).name;
                if (!(rawLootTable instanceof String lootTableId) || lootTableId.isBlank()) {
                    failures.add(t.id + " " + b.pos + " (" + blockName + "): non-string or blank LootTable");
                    continue;
                }

                if (lootTableId.startsWith(NAMESPACE_PREFIX)) {
                    String relPath = lootTableId.substring(NAMESPACE_PREFIX.length());
                    if (!VALID_LATEX_PATH.matcher(relPath).matches()) {
                        failures.add(t.id + " " + b.pos + ": invalid LootTable path '" + lootTableId + "'");
                        continue;
                    }
                    Path ltFile = lootTableDir.resolve(relPath + ".json");
                    if (!Files.isRegularFile(ltFile)) {
                        failures.add(t.id + " " + b.pos + " (" + blockName + "): missing loot table file "
                                + "data/latexcraft/loot_table/" + relPath + ".json for '" + lootTableId + "'");
                        continue;
                    }

                    if (verifiedTables.add(lootTableId)) {
                        JsonObject ltJson = parseJsonNoBom(ltFile);
                        if (!ltJson.has("pools") || !ltJson.get("pools").isJsonArray()
                                || ltJson.getAsJsonArray("pools").isEmpty()) {
                            failures.add("Loot table " + lootTableId + " has missing or empty 'pools' array");
                        }
                        String rawText = readUtf8NoBom(ltFile);
                        if (rawText.contains("\"functions\"") || rawText.contains("\"function\"")) {
                            failures.add("Loot table " + lootTableId
                                    + " uses legacy 'functions'/'function' instead of MC 26.4 'modifiers'/'modifier'");
                        }
                    }
                } else if (!lootTableId.startsWith("minecraft:")) {
                    failures.add(t.id + " " + b.pos + ": unexpected LootTable namespace '" + lootTableId + "'");
                }
            }
        }

        assertTrue(totalLootHolders > 0, "Expected at least one block entity with a LootTable across .nbt templates");
        assertTrue(failures.isEmpty(),
                "Broken LootTable references in structure .nbt templates:\n - "
                        + String.join("\n - ", failures));
    }

    // -------------------------------------------------------------------------
    // 4. Foundation-Skirt & Zero-Floating-Block Structural Integrity Audit
    // -------------------------------------------------------------------------

    @Test
    void everyNbtTemplateHasSolidFoundationSkirtAndZeroFloatingBlocks() {
        List<String> failures = new ArrayList<>();

        for (ParsedTemplate t : discoveredTemplates.values()) {
            Set<BlockPos> structuralBlocks = new HashSet<>();
            ArrayDeque<BlockPos> queue = new ArrayDeque<>();
            Set<BlockPos> anchored = new HashSet<>();

            int y0Solid = 0;
            for (BlockEntry b : t.blocks) {
                String blockName = t.palette.get(b.state).name;
                if (!NON_STRUCTURAL_BLOCKS.contains(blockName)) {
                    structuralBlocks.add(b.pos);
                    if (b.pos.y == 0) {
                        y0Solid++;
                        anchored.add(b.pos);
                        queue.add(b.pos);
                    }
                }
            }

            if (y0Solid == 0) {
                failures.add(t.id + ": missing y=0 foundation skirt (0 solid blocks on base layer)");
                continue;
            }

            // Verify every non-air structural block is 6-neighbor connected to the y=0 foundation skirt.
            while (!queue.isEmpty()) {
                BlockPos cur = queue.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    BlockPos nb = new BlockPos(cur.x + d[0], cur.y + d[1], cur.z + d[2]);
                    if (structuralBlocks.contains(nb) && anchored.add(nb)) {
                        queue.add(nb);
                    }
                }
            }

            if (anchored.size() != structuralBlocks.size()) {
                List<String> sample = structuralBlocks.stream()
                        .filter(p -> !anchored.contains(p))
                        .limit(5)
                        .map(p -> p + "=" + t.blockNameAt(p))
                        .toList();
                failures.add(t.id + ": found " + (structuralBlocks.size() - anchored.size())
                        + " floating/disconnected block(s), sample=" + sample);
            }

            // Verify foundation skirt integrity: y=0 must anchor a substantial non-trivial base
            // layer (supporting interior/vaulted basements like watchtowers & bunkers too) and
            // y=1 must remain connected without collapsing to zero.
            if (t.sy >= 3) {
                int y1Solid = countSolidAtY(t, 1);
                int y2Solid = countSolidAtY(t, 2);
                int minPerimeterSupport = Math.max(4, Math.min(t.sx, t.sz));
                if (y0Solid < minPerimeterSupport || y1Solid == 0 || y2Solid == 0) {
                    failures.add(t.id + ": weak foundation skirt profile (y0=" + y0Solid
                            + ", y1=" + y1Solid + ", y2=" + y2Solid + ", minY0=" + minPerimeterSupport + ")");
                }
            }
        }

        assertTrue(failures.isEmpty(),
                "Foundation-skirt / connectivity failures in structure .nbt templates:\n - "
                        + String.join("\n - ", failures));
    }

    // -------------------------------------------------------------------------
    // 5. Every worldgen/structure/*.json -> template_pool/*.json -> .nbt Chain
    // -------------------------------------------------------------------------

    @Test
    void everyWorldgenStructureResolvesToValidTemplatePoolAndExistingNbt() throws IOException {
        List<Path> structureJsons = listJsonFilesRecursive(worldgenStructureDir);
        assertFalse(structureJsons.isEmpty(), "Expected at least one worldgen/structure/*.json");

        List<Path> poolJsons = listJsonFilesRecursive(templatePoolDir);
        assertFalse(poolJsons.isEmpty(), "Expected at least one worldgen/template_pool/*.json");

        Map<String, JsonObject> allPools = new LinkedHashMap<>();
        for (Path poolPath : poolJsons) {
            String poolId = toRelativeResourceId(templatePoolDir, poolPath, ".json");
            allPools.put(poolId, parseJsonNoBom(poolPath));
        }

        List<String> failures = new ArrayList<>();
        Set<String> referencedTemplates = new HashSet<>();
        Set<String> structureIds = new HashSet<>();

        // 5a. Validate every worldgen/structure/*.json and follow start_pool -> elements -> .nbt
        for (Path structPath : structureJsons) {
            String structId = toRelativeResourceId(worldgenStructureDir, structPath, ".json");
            structureIds.add(structId);
            JsonObject structJson = parseJsonNoBom(structPath);

            String type = getStringOrNull(structJson, "type");
            if (type == null || type.isBlank()) {
                failures.add("worldgen/structure/" + structId + ".json: missing 'type'");
                continue;
            }

            if (structJson.has("terrain_adaptation")) {
                String adapt = getStringOrNull(structJson, "terrain_adaptation");
                if (adapt == null || !SUPPORTED_TERRAIN_ADAPTATIONS.contains(adapt)) {
                    failures.add("worldgen/structure/" + structId + ".json: invalid terrain_adaptation '" + adapt + "'");
                }
            }

            // Validate spawn_overrides entities if present
            if (structJson.has("spawn_overrides") && structJson.get("spawn_overrides").isJsonObject()) {
                validateStructureSpawnOverrides(structId, structJson.getAsJsonObject("spawn_overrides"), failures);
            }

            // For Jigsaw structures, start_pool is mandatory and must resolve to a real template_pool
            if ("minecraft:jigsaw".equals(type) || structJson.has("start_pool")) {
                String startPool = getStringOrNull(structJson, "start_pool");
                if (startPool == null || !startPool.startsWith(NAMESPACE_PREFIX)) {
                    failures.add("worldgen/structure/" + structId + ".json: invalid or missing start_pool '" + startPool + "'");
                    continue;
                }
                String poolKey = startPool.substring(NAMESPACE_PREFIX.length());
                JsonObject poolJson = allPools.get(poolKey);
                if (poolJson == null) {
                    failures.add("worldgen/structure/" + structId + ".json: start_pool '" + startPool
                            + "' does not resolve to data/latexcraft/worldgen/template_pool/" + poolKey + ".json");
                    continue;
                }

                // Follow pool elements (and check fallback pool if latexcraft:*)
                validateTemplatePoolElements(poolKey, poolJson, allPools, referencedTemplates, failures);
            }
        }

        // 5b. Validate EVERY template_pool/*.json (including secondary/sub-pools not directly used as start_pool)
        for (Map.Entry<String, JsonObject> entry : allPools.entrySet()) {
            validateTemplatePoolElements(entry.getKey(), entry.getValue(), allPools, referencedTemplates, failures);
        }

        // 5c. Validate every worldgen/structure_set/*.json references real worldgen/structure/*.json entries
        if (Files.isDirectory(structureSetDir)) {
            for (Path setPath : listJsonFilesRecursive(structureSetDir)) {
                String setId = toRelativeResourceId(structureSetDir, setPath, ".json");
                JsonObject setJson = parseJsonNoBom(setPath);
                JsonArray entries = setJson.getAsJsonArray("structures");
                if (entries == null || entries.isEmpty()) {
                    failures.add("worldgen/structure_set/" + setId + ".json: missing or empty 'structures' array");
                    continue;
                }
                for (JsonElement el : entries) {
                    String ref = getStringOrNull(el.getAsJsonObject(), "structure");
                    if (ref == null || !ref.startsWith(NAMESPACE_PREFIX)) {
                        failures.add("worldgen/structure_set/" + setId + ".json: invalid structure ref '" + ref + "'");
                        continue;
                    }
                    String target = ref.substring(NAMESPACE_PREFIX.length());
                    if (!structureIds.contains(target)) {
                        failures.add("worldgen/structure_set/" + setId + ".json: references missing structure '" + ref + "'");
                    }
                }
            }
        }

        // 5d. Verify no orphan .nbt templates sit unused outside template_pools
        for (String nbtId : discoveredTemplates.keySet()) {
            if (!referencedTemplates.contains(nbtId)) {
                failures.add("Orphan .nbt template not referenced by any template_pool: data/latexcraft/structure/"
                        + nbtId + ".nbt");
            }
        }

        assertTrue(failures.isEmpty(),
                "Worldgen structure -> template_pool -> .nbt integrity failures:\n - "
                        + String.join("\n - ", failures));
    }

    // -------------------------------------------------------------------------
    // Helpers: Template Pool & Spawn Override Validation
    // -------------------------------------------------------------------------

    private static void validateTemplatePoolElements(
            String poolId,
            JsonObject poolJson,
            Map<String, JsonObject> allPools,
            Set<String> referencedTemplates,
            List<String> failures
    ) {
        String fallback = getStringOrNull(poolJson, "fallback");
        if (fallback == null || fallback.isBlank()) {
            failures.add("worldgen/template_pool/" + poolId + ".json: missing 'fallback'");
        } else if (fallback.startsWith(NAMESPACE_PREFIX)) {
            String fbKey = fallback.substring(NAMESPACE_PREFIX.length());
            if (!allPools.containsKey(fbKey)) {
                failures.add("worldgen/template_pool/" + poolId + ".json: fallback pool '" + fallback + "' missing");
            }
        }

        JsonArray elements = poolJson.getAsJsonArray("elements");
        if (elements == null || elements.isEmpty()) {
            failures.add("worldgen/template_pool/" + poolId + ".json: missing or empty 'elements' array");
            return;
        }

        int resolvedLocations = 0;
        for (int i = 0; i < elements.size(); i++) {
            JsonObject wrapper = elements.get(i).getAsJsonObject();
            if (!wrapper.has("weight") || wrapper.get("weight").getAsInt() <= 0) {
                failures.add("worldgen/template_pool/" + poolId + ".json elements[" + i + "]: non-positive weight");
            }
            JsonObject element = wrapper.getAsJsonObject("element");
            if (element == null) {
                failures.add("worldgen/template_pool/" + poolId + ".json elements[" + i + "]: missing 'element'");
                continue;
            }
            String elemType = getStringOrNull(element, "element_type");
            if ("minecraft:empty_pool_element".equals(elemType)) {
                continue;
            }
            if ("minecraft:list_pool_element".equals(elemType) && element.has("elements")) {
                for (JsonElement subEl : element.getAsJsonArray("elements")) {
                    resolvedLocations += validateSinglePoolElementLocation(
                            poolId, i, subEl.getAsJsonObject(), referencedTemplates, failures);
                }
            } else {
                resolvedLocations += validateSinglePoolElementLocation(
                        poolId, i, element, referencedTemplates, failures);
            }
        }

        if (resolvedLocations == 0) {
            failures.add("worldgen/template_pool/" + poolId + ".json: contains zero .nbt location elements");
        }
    }

    private static int validateSinglePoolElementLocation(
            String poolId,
            int index,
            JsonObject element,
            Set<String> referencedTemplates,
            List<String> failures
    ) {
        String location = getStringOrNull(element, "location");
        if (location == null || location.isBlank()) {
            failures.add("worldgen/template_pool/" + poolId + ".json elements[" + index + "]: missing 'location'");
            return 0;
        }
        if (location.startsWith(NAMESPACE_PREFIX)) {
            String nbtKey = location.substring(NAMESPACE_PREFIX.length());
            if (!discoveredTemplates.containsKey(nbtKey)) {
                failures.add("worldgen/template_pool/" + poolId + ".json elements[" + index + "]: location '"
                        + location + "' does not resolve to data/latexcraft/structure/" + nbtKey + ".nbt");
                return 0;
            }
            referencedTemplates.add(nbtKey);
            return 1;
        }
        if (!location.startsWith("minecraft:")) {
            failures.add("worldgen/template_pool/" + poolId + ".json elements[" + index
                    + "]: unexpected namespace in location '" + location + "'");
            return 0;
        }
        return 1;
    }

    private static void validateStructureSpawnOverrides(
            String structId,
            JsonObject spawnOverrides,
            List<String> failures
    ) {
        for (String category : spawnOverrides.keySet()) {
            JsonObject catObj = spawnOverrides.getAsJsonObject(category);
            JsonArray spawns = catObj.getAsJsonArray("spawns");
            if (spawns == null) {
                continue;
            }
            for (JsonElement spEl : spawns) {
                JsonObject sp = spEl.getAsJsonObject();
                String entId = getStringOrNull(sp, "type");
                if (entId != null && entId.startsWith(NAMESPACE_PREFIX) && !registeredLatexEntityIds.contains(entId)) {
                    failures.add("worldgen/structure/" + structId + ".json: spawn_overrides references unregistered entity '"
                            + entId + "'");
                }
                if (sp.has("minCount") || sp.has("maxCount")) {
                    failures.add("worldgen/structure/" + structId
                            + ".json: legacy minCount/maxCount in spawn_overrides (use MC 26.4 'count')");
                }
            }
        }
    }

    private static int countSolidAtY(ParsedTemplate t, int y) {
        int count = 0;
        for (BlockEntry b : t.blocks) {
            if (b.pos.y == y && !NON_STRUCTURAL_BLOCKS.contains(t.palette.get(b.state).name)) {
                count++;
            }
        }
        return count;
    }

    // -------------------------------------------------------------------------
    // Pure-Java Big-Endian GZIP NBT Parser (java.util.zip.GZIPInputStream + DataInputStream)
    // -------------------------------------------------------------------------

    private record BlockPos(int x, int y, int z) {
        @Override
        public String toString() {
            return "(" + x + "," + y + "," + z + ")";
        }
    }

    private record PaletteEntry(String name, Map<String, String> properties) {}

    private record BlockEntry(BlockPos pos, int state, Map<String, Object> nbt) {}

    private static final class ParsedTemplate {
        final String id;
        final int dataVersion;
        final int sx;
        final int sy;
        final int sz;
        final List<PaletteEntry> palette;
        final List<BlockEntry> blocks;
        final Map<BlockPos, BlockEntry> grid;

        ParsedTemplate(
                String id,
                int dataVersion,
                int sx,
                int sy,
                int sz,
                List<PaletteEntry> palette,
                List<BlockEntry> blocks
        ) {
            this.id = id;
            this.dataVersion = dataVersion;
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.palette = palette;
            this.blocks = blocks;
            Map<BlockPos, BlockEntry> map = new HashMap<>(blocks.size() * 2);
            for (BlockEntry b : blocks) {
                map.put(b.pos, b);
            }
            this.grid = map;
        }

        String blockNameAt(BlockPos pos) {
            BlockEntry entry = grid.get(pos);
            return entry == null ? "minecraft:air" : palette.get(entry.state).name;
        }
    }

    @SuppressWarnings("unchecked")
    private static ParsedTemplate parseGzipNbtTemplate(String id, Path nbtPath) throws IOException {
        byte[] raw = Files.readAllBytes(nbtPath);
        assertTrue(raw.length > 18 && raw[0] == (byte) 0x1F && raw[1] == (byte) 0x8B,
                id + ": invalid GZIP header magic bytes in " + nbtPath);

        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(
                new GZIPInputStream(new ByteArrayInputStream(raw))))) {
            int rootTagType = in.readUnsignedByte();
            assertEquals(10, rootTagType, id + ": NBT root tag must be TAG_Compound (10)");
            in.readUTF(); // root compound name
            root = (Map<String, Object>) readTagPayload(in, 10);
        }

        Object dvObj = root.get("DataVersion");
        assertTrue(dvObj instanceof Number, id + ": missing integer DataVersion tag");
        int dataVersion = ((Number) dvObj).intValue();
        assertEquals(5136, dataVersion, id + ": expected native MC 26.4 DataVersion 5136");

        Object sizeObj = root.get("size");
        assertTrue(sizeObj instanceof List<?> sizeList && sizeList.size() == 3,
                id + ": missing 3-element 'size' TAG_List");
        List<Integer> size = (List<Integer>) sizeObj;
        int sx = size.get(0);
        int sy = size.get(1);
        int sz = size.get(2);

        // Support standard 'palette' as well as multi-variant 'palettes' templates
        List<Map<String, Object>> rawPalette = null;
        if (root.get("palette") instanceof List<?> palList) {
            rawPalette = (List<Map<String, Object>>) palList;
        } else if (root.get("palettes") instanceof List<?> palettesList && !palettesList.isEmpty()) {
            rawPalette = (List<Map<String, Object>>) palettesList.get(0);
        }
        assertNotNull(rawPalette, id + ": missing 'palette' TAG_List");

        List<PaletteEntry> palette = new ArrayList<>(rawPalette.size());
        for (Map<String, Object> pEntry : rawPalette) {
            assertFalse(pEntry.containsKey("Name"),
                    id + ": legacy palette key 'Name' forbidden in MC 26.4 (use lowercase 'id')");
            assertFalse(pEntry.containsKey("Properties"),
                    id + ": legacy palette key 'Properties' forbidden in MC 26.4 (use lowercase 'properties')");
            String blockName = pEntry.get("id") instanceof String s ? s : null;
            assertNotNull(blockName, id + ": palette entry missing lowercase 'id'");
            Map<String, String> props = new HashMap<>();
            if (pEntry.get("properties") instanceof Map<?, ?> rawProps) {
                for (Map.Entry<?, ?> pe : rawProps.entrySet()) {
                    props.put(String.valueOf(pe.getKey()), String.valueOf(pe.getValue()));
                }
            }
            palette.add(new PaletteEntry(blockName, Collections.unmodifiableMap(props)));
        }

        Object blocksObj = root.get("blocks");
        assertTrue(blocksObj instanceof List<?>, id + ": missing 'blocks' TAG_List");
        List<Map<String, Object>> rawBlocks = (List<Map<String, Object>>) blocksObj;

        List<BlockEntry> blocks = new ArrayList<>(rawBlocks.size());
        for (Map<String, Object> bMap : rawBlocks) {
            List<Integer> posList = (List<Integer>) bMap.get("pos");
            assertTrue(posList != null && posList.size() == 3, id + ": block entry missing 3-int 'pos'");
            BlockPos pos = new BlockPos(posList.get(0), posList.get(1), posList.get(2));
            int state = ((Number) bMap.get("state")).intValue();
            Map<String, Object> beNbt = (Map<String, Object>) bMap.get("nbt");
            blocks.add(new BlockEntry(pos, state, beNbt));
        }

        return new ParsedTemplate(id, dataVersion, sx, sy, sz, palette, blocks);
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

    // -------------------------------------------------------------------------
    // Helpers: JSON & Path Discovery (UTF-8 No BOM)
    // -------------------------------------------------------------------------

    private static List<Path> listJsonFilesRecursive(Path root) throws IOException {
        try (Stream<Path> walk = Files.walk(root)) {
            return walk
                    .filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }
    }

    private static String toRelativeResourceId(Path baseDir, Path file, String suffix) {
        String rel = baseDir.relativize(file).toString().replace('\\', '/');
        assertTrue(rel.endsWith(suffix), "Expected suffix " + suffix + " on " + rel);
        return rel.substring(0, rel.length() - suffix.length());
    }

    private static String getStringOrNull(JsonObject obj, String key) {
        if (obj == null || !obj.has(key) || !obj.get(key).isJsonPrimitive()) {
            return null;
        }
        return obj.get(key).getAsString();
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
        JsonElement el = JsonParser.parseString(readUtf8NoBom(path));
        assertTrue(el.isJsonObject(), "Expected JSON object in " + path);
        return el.getAsJsonObject();
    }
}
