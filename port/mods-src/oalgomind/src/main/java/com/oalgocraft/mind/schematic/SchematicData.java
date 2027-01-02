package com.oalgocraft.mind.schematic;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.api.SchematicSpec.BlockEntry;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.stream.Stream;

/**
 * Unified pure-Java schematic facade for {@code .nbt}, {@code .schem}, {@code .litematic}, and
 * {@code .json} blueprints, plus BOM computation and RPC registration ({@code schematic.list},
 * {@code schematic.inspect}, {@code schematic.bom}).
 */
public final class SchematicData {
    private static final int MAX_WALK_DEPTH = 6;
    private static final int MAX_CACHE_ENTRIES = 64;

    private record CachedSpec(FileTime mtime, long size, SchematicSpec spec) {
    }

    private final List<Path> searchDirs = new CopyOnWriteArrayList<>();
    private final Map<Path, CachedSpec> cache = Collections.synchronizedMap(
            new LinkedHashMap<>(16, 0.75f, true) {
                @Override
                protected boolean removeEldestEntry(Map.Entry<Path, CachedSpec> eldest) {
                    return size() > MAX_CACHE_ENTRIES;
                }
            }
    );

    public SchematicData() {
        searchDirs.add(Path.of("schematics"));
    }

    /**
     * Registers {@link SchematicData} in {@link MindContext#get()} and registers the
     * {@code schematic.list}, {@code schematic.inspect}, and {@code schematic.bom} RPCs.
     */
    public static SchematicData register() {
        return register(MindContext.get());
    }

    /**
     * Registers {@link SchematicData} and its RPCs against the provided {@link MindContext}.
     */
    public static SchematicData register(MindContext ctx) {
        SchematicData service = new SchematicData();
        ctx.registerService(SchematicData.class, service);
        ctx.registerRpc("schematic.list", service::handleList);
        ctx.registerRpc("schematic.inspect", service::handleInspect);
        ctx.registerRpc("schematic.bom", service::handleBom);
        return service;
    }

    /**
     * Adds an extra directory scanned by {@code schematic.list} and {@link #resolve(String)}.
     */
    public void addSearchDir(Path dir) {
        if (dir != null) {
            Path normalized = dir.toAbsolutePath().normalize();
            if (!searchDirs.contains(normalized)) {
                searchDirs.add(normalized);
            }
        }
    }

    public List<Path> getSearchDirs() {
        return List.copyOf(searchDirs);
    }

    /**
     * Parses any supported schematic format by inspecting its file extension:
     * {@code .nbt}, {@code .schem}, {@code .litematic}, or {@code .json}.
     */
    public static SchematicSpec parse(Path path) throws IOException {
        if (path == null) {
            throw new IOException("Schematic path is null");
        }
        if (!Files.isRegularFile(path)) {
            throw new FileNotFoundException("Schematic file not found: " + path);
        }
        String fileName = path.getFileName() != null
                ? path.getFileName().toString().toLowerCase(Locale.ROOT)
                : "";
        if (fileName.endsWith(".nbt")) {
            return NbtSchematicParser.parse(path);
        }
        if (fileName.endsWith(".schem")) {
            return SpongeLitematicParser.parseSponge(path);
        }
        if (fileName.endsWith(".litematic")) {
            return SpongeLitematicParser.parseLitematic(path);
        }
        if (fileName.endsWith(".json")) {
            return SpongeLitematicParser.parseJson(path);
        }
        throw new IOException("Unsupported schematic extension for file: " + fileName);
    }

    /**
     * Parses a schematic using an mtime- and size-validated LRU cache.
     */
    public SchematicSpec parseCached(Path path) throws IOException {
        Path normalized = path.toAbsolutePath().normalize();
        FileTime mtime = Files.getLastModifiedTime(normalized);
        long size = Files.size(normalized);
        CachedSpec hit = cache.get(normalized);
        if (hit != null && hit.size() == size && hit.mtime().equals(mtime)) {
            return hit.spec();
        }
        SchematicSpec spec = parse(normalized);
        cache.put(normalized, new CachedSpec(mtime, size, spec));
        return spec;
    }

    /**
     * Counts non-air blocks in {@code spec} in O(N) using a palette-indexed air lookup array
     * so {@link #isAir(String)} is evaluated at most once per unique palette entry.
     */
    public static int countNonAir(SchematicSpec spec) {
        if (spec == null || spec.palette() == null || spec.blocks() == null) {
            return 0;
        }
        List<String> palette = spec.palette();
        int paletteSize = palette.size();
        if (paletteSize == 0) {
            return 0;
        }
        boolean[] paletteAir = new boolean[paletteSize];
        for (int i = 0; i < paletteSize; i++) {
            paletteAir[i] = isAir(palette.get(i));
        }
        int count = 0;
        for (BlockEntry entry : spec.blocks()) {
            if (entry == null) {
                continue;
            }
            int idx = entry.paletteIndex();
            if (idx >= 0 && idx < paletteSize && !paletteAir[idx]) {
                count++;
            }
        }
        return count;
    }

    /**
     * Computes a Bill of Materials ({@code blockId -> count}) excluding air/void blocks and
     * stripping blockstate {@code [...]} properties, sorted descending by count (ties alphabetical).
     * Uses a palette-indexed primitive counter so string stripping and map aggregation run O(P)
     * over unique palette entries rather than O(N) over every block.
     */
    public static Map<String, Integer> computeBom(SchematicSpec spec) {
        if (spec == null || spec.palette() == null || spec.blocks() == null) {
            return Collections.emptyMap();
        }
        List<String> palette = spec.palette();
        int paletteSize = palette.size();
        if (paletteSize == 0) {
            return Collections.emptyMap();
        }
        int[] paletteCounts = new int[paletteSize];
        for (BlockEntry entry : spec.blocks()) {
            if (entry == null) {
                continue;
            }
            int idx = entry.paletteIndex();
            if (idx >= 0 && idx < paletteSize) {
                paletteCounts[idx]++;
            }
        }
        Map<String, Integer> counts = new HashMap<>(Math.min(paletteSize * 2, 256));
        for (int i = 0; i < paletteSize; i++) {
            int c = paletteCounts[i];
            if (c <= 0) {
                continue;
            }
            String baseId = stripProperties(palette.get(i));
            if (isAir(baseId)) {
                continue;
            }
            counts.merge(baseId, c, Integer::sum);
        }
        if (counts.isEmpty()) {
            return Collections.emptyMap();
        }
        List<Map.Entry<String, Integer>> sorted = new ArrayList<>(counts.entrySet());
        sorted.sort(Comparator.comparingInt(Map.Entry<String, Integer>::getValue)
                .reversed()
                .thenComparing(Map.Entry::getKey));
        Map<String, Integer> out = new LinkedHashMap<>(sorted.size());
        for (Map.Entry<String, Integer> e : sorted) {
            out.put(e.getKey(), e.getValue());
        }
        return out;
    }

    /**
     * Lists all supported schematic files under the provided directories (recursively up to depth 6),
     * skipping manifest metadata JSON files and deduplicating normalized paths.
     */
    public static List<Path> listAvailable(Path... dirs) {
        if (dirs == null || dirs.length == 0) {
            return Collections.emptyList();
        }
        Set<Path> found = new LinkedHashSet<>();
        for (Path dir : dirs) {
            if (dir == null || !Files.isDirectory(dir)) {
                continue;
            }
            try (Stream<Path> walk = Files.walk(dir, MAX_WALK_DEPTH)) {
                walk.filter(Files::isRegularFile)
                        .filter(SchematicData::isSupportedSchematicFile)
                        .map(p -> p.toAbsolutePath().normalize())
                        .forEach(found::add);
            } catch (IOException ignored) {
                // Ignore unreadable directories so other valid directories still list cleanly.
            }
        }
        List<Path> sorted = new ArrayList<>(found);
        sorted.sort(Comparator.comparing(p -> p.toString().toLowerCase(Locale.ROOT)));
        return sorted;
    }

    /**
     * Resolves either an explicit filesystem path or a schematic name/stem against configured dirs.
     */
    public Path resolve(String nameOrPath, Path... extraDirs) throws IOException {
        if (nameOrPath == null || nameOrPath.isBlank()) {
            throw new IOException("Missing 'path' or 'name' parameter");
        }
        String trimmed = nameOrPath.trim();
        Path direct = Path.of(trimmed);
        if (Files.isRegularFile(direct)) {
            return direct.toAbsolutePath().normalize();
        }
        List<Path> allDirs = new ArrayList<>(searchDirs);
        if (extraDirs != null) {
            for (Path d : extraDirs) {
                if (d != null) {
                    allDirs.add(d);
                }
            }
        }
        String targetLower = trimmed.replace('\\', '/').toLowerCase(Locale.ROOT);
        for (Path candidate : listAvailable(allDirs.toArray(Path[]::new))) {
            String normalized = candidate.toString().replace('\\', '/').toLowerCase(Locale.ROOT);
            String fileName = candidate.getFileName().toString().toLowerCase(Locale.ROOT);
            String stem = baseName(candidate).toLowerCase(Locale.ROOT);
            if (fileName.equals(targetLower) || stem.equals(targetLower)
                    || normalized.endsWith("/" + targetLower)) {
                return candidate;
            }
        }
        throw new FileNotFoundException("Schematic not found: " + trimmed);
    }

    /**
     * Strips blockstate properties ({@code [facing=north,...]}) returning the base block ID.
     * Avoids allocating a new {@link String} when no bracket or surrounding whitespace is present.
     */
    public static String stripProperties(String state) {
        if (state == null || state.isEmpty()) {
            return "";
        }
        int bracket = state.indexOf('[');
        int end = bracket >= 0 ? bracket : state.length();
        int start = 0;
        while (start < end && state.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && state.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start == 0 && end == state.length()) {
            return state;
        }
        return start >= end ? "" : state.substring(start, end);
    }

    /**
     * Returns {@code true} for blank, air, cave_air, void_air, or structure_void blockstates.
     * Zero-allocation fast path without intermediate {@code substring}/{@code trim} objects.
     */
    public static boolean isAir(String state) {
        if (state == null || state.isEmpty()) {
            return true;
        }
        int bracket = state.indexOf('[');
        int end = bracket >= 0 ? bracket : state.length();
        int start = 0;
        while (start < end && state.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && state.charAt(end - 1) <= ' ') {
            end--;
        }
        int len = end - start;
        if (len <= 0) {
            return true;
        }
        if (len == 13) {
            return state.regionMatches(start, "minecraft:air", 0, 13);
        }
        if (len == 18) {
            return state.regionMatches(start, "minecraft:cave_air", 0, 18)
                    || state.regionMatches(start, "minecraft:void_air", 0, 18);
        }
        if (len == 24) {
            return state.regionMatches(start, "minecraft:structure_void", 0, 24);
        }
        return false;
    }

    /**
     * Returns the filename without its final extension.
     */
    public static String baseName(Path path) {
        if (path == null || path.getFileName() == null) {
            return "";
        }
        String file = path.getFileName().toString();
        int dot = file.lastIndexOf('.');
        return dot > 0 ? file.substring(0, dot) : file;
    }

    public static String detectFormat(Path path) {
        if (path == null || path.getFileName() == null) {
            return "unknown";
        }
        String lower = path.getFileName().toString().toLowerCase(Locale.ROOT);
        if (lower.endsWith(".nbt")) return "nbt";
        if (lower.endsWith(".schem")) return "schem";
        if (lower.endsWith(".litematic")) return "litematic";
        if (lower.endsWith(".json")) return "json";
        return "unknown";
    }

    private static boolean isSupportedSchematicFile(Path path) {
        if (path == null || path.getFileName() == null) {
            return false;
        }
        String lower = path.getFileName().toString().toLowerCase(Locale.ROOT);
        if (lower.endsWith(".nbt") || lower.endsWith(".schem") || lower.endsWith(".litematic")) {
            return true;
        }
        if (lower.endsWith(".json")) {
            return !lower.startsWith("manifest_") && !lower.endsWith("_manifest.json")
                    && !lower.equals("manifest.json");
        }
        return false;
    }

    private JsonObject handleList(JsonObject params) {
        List<Path> dirs = new ArrayList<>();
        String singleDir = JsonUtil.getString(params, "dir", null);
        if (singleDir != null && !singleDir.isBlank()) {
            dirs.add(Path.of(singleDir.trim()));
        }
        if (params != null && params.has("dirs") && params.get("dirs").isJsonArray()) {
            for (JsonElement el : params.getAsJsonArray("dirs")) {
                if (el.isJsonPrimitive()) {
                    String s = el.getAsString().trim();
                    if (!s.isEmpty()) {
                        dirs.add(Path.of(s));
                    }
                }
            }
        }
        if (dirs.isEmpty()) {
            dirs.addAll(searchDirs);
        }

        String formatFilter = JsonUtil.getString(params, "format", "").trim().toLowerCase(Locale.ROOT);
        String query = JsonUtil.getString(params, "query", "").trim().toLowerCase(Locale.ROOT);
        int limit = Math.max(1, JsonUtil.getInt(params, "limit", 200));

        List<Path> files = listAvailable(dirs.toArray(Path[]::new));
        JsonArray arr = new JsonArray();
        int totalMatched = 0;

        for (Path file : files) {
            String fmt = detectFormat(file);
            if (!formatFilter.isEmpty() && !fmt.equals(formatFilter)) {
                continue;
            }
            String name = baseName(file);
            String fullPath = file.toString().replace('\\', '/');
            if (!query.isEmpty() && !name.toLowerCase(Locale.ROOT).contains(query)
                    && !fullPath.toLowerCase(Locale.ROOT).contains(query)) {
                continue;
            }
            totalMatched++;
            if (arr.size() >= limit) {
                continue;
            }
            JsonObject item = new JsonObject();
            item.addProperty("name", name);
            item.addProperty("fileName", file.getFileName().toString());
            item.addProperty("path", fullPath);
            item.addProperty("format", fmt);
            item.addProperty("category", file.getParent() != null && file.getParent().getFileName() != null
                    ? file.getParent().getFileName().toString() : "");
            try {
                item.addProperty("sizeBytes", Files.size(file));
            } catch (IOException ignored) {
                item.addProperty("sizeBytes", 0L);
            }
            arr.add(item);
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("count", totalMatched);
        out.addProperty("returned", arr.size());
        out.add("schematics", arr);
        return out;
    }

    private JsonObject handleInspect(JsonObject params) {
        String ref = JsonUtil.getString(params, "path", null);
        if (ref == null || ref.isBlank()) {
            ref = JsonUtil.getString(params, "name", null);
        }
        boolean includeBlocks = JsonUtil.getBool(params, "includeBlocks", false);
        boolean includeBlockEntities = JsonUtil.getBool(params, "includeBlockEntities", false);
        try {
            Path resolved = resolve(ref);
            SchematicSpec spec = parseCached(resolved);
            JsonObject out = spec.toJson(includeBlocks);
            out.addProperty("ok", true);
            if (includeBlockEntities && spec.blockEntities() != null) {
                JsonObject bes = new JsonObject();
                for (Map.Entry<String, String> e : spec.blockEntities().entrySet()) {
                    bes.addProperty(e.getKey(), e.getValue());
                }
                out.add("blockEntities", bes);
            }
            return out;
        } catch (FileNotFoundException e) {
            return JsonUtil.err("NOT_FOUND", e.getMessage());
        } catch (IOException e) {
            return JsonUtil.err("PARSE_ERROR", e.getMessage());
        }
    }

    private JsonObject handleBom(JsonObject params) {
        String ref = JsonUtil.getString(params, "path", null);
        if (ref == null || ref.isBlank()) {
            ref = JsonUtil.getString(params, "name", null);
        }
        int limit = Math.max(0, JsonUtil.getInt(params, "limit", 0));
        try {
            Path resolved = resolve(ref);
            SchematicSpec spec = parseCached(resolved);
            Map<String, Integer> bom = computeBom(spec);
            int totalBlocks = 0;
            JsonObject bomObj = new JsonObject();
            JsonArray items = new JsonArray();
            for (Map.Entry<String, Integer> e : bom.entrySet()) {
                totalBlocks += e.getValue();
                if (limit == 0 || items.size() < limit) {
                    bomObj.addProperty(e.getKey(), e.getValue());
                    JsonObject entry = new JsonObject();
                    entry.addProperty("id", e.getKey());
                    entry.addProperty("count", e.getValue());
                    items.add(entry);
                }
            }
            JsonObject out = JsonUtil.ok();
            out.addProperty("name", spec.name());
            out.addProperty("path", spec.path());
            out.addProperty("format", spec.format());
            out.addProperty("sizeX", spec.sizeX());
            out.addProperty("sizeY", spec.sizeY());
            out.addProperty("sizeZ", spec.sizeZ());
            out.addProperty("uniqueBlocks", bom.size());
            out.addProperty("totalBlocks", totalBlocks);
            out.add("bom", bomObj);
            out.add("items", items);
            return out;
        } catch (FileNotFoundException e) {
            return JsonUtil.err("NOT_FOUND", e.getMessage());
        } catch (IOException e) {
            return JsonUtil.err("PARSE_ERROR", e.getMessage());
        }
    }
}
