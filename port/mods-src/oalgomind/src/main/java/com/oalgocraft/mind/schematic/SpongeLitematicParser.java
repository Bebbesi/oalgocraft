package com.oalgocraft.mind.schematic;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.api.SchematicSpec.BlockEntry;
import com.oalgocraft.mind.schematic.NbtSchematicParser.CompoundTag;
import com.oalgocraft.mind.schematic.NbtSchematicParser.ListTag;
import com.oalgocraft.mind.schematic.NbtSchematicParser.NbtTag;
import com.oalgocraft.mind.schematic.NbtSchematicParser.StringTag;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/**
 * Pure-Java parser for Sponge Schematic ({@code .schem} v2/v3), Litematica ({@code .litematic}),
 * and simple JSON blueprint ({@code .json}) schematics.
 */
public final class SpongeLitematicParser {
    private SpongeLitematicParser() {
    }

    /**
     * Parses a Sponge Schematic ({@code .schem} v1/v2/v3) file.
     */
    public static SchematicSpec parseSponge(Path path) throws IOException {
        if (path == null) {
            throw new IOException("Sponge schematic path is null");
        }
        CompoundTag root = NbtSchematicParser.readNbtFile(path);
        return parseSpongeCompound(root, SchematicData.baseName(path),
                path.toAbsolutePath().normalize().toString());
    }

    /**
     * Parses an already-decoded Sponge Schematic NBT compound (v1/v2 root or v3 {@code Schematic} wrapper).
     */
    public static SchematicSpec parseSpongeCompound(CompoundTag root, String name, String pathStr)
            throws IOException {
        if (root == null) {
            throw new IOException("Sponge NBT root compound is null");
        }
        CompoundTag schem = root.contains("Schematic") ? root.getCompound("Schematic") : root;
        if (schem == null) {
            throw new IOException("Invalid Sponge schematic wrapper compound");
        }

        int version = schem.getInt("Version", 2);
        int width = schem.getInt("Width", 0);
        int height = schem.getInt("Height", 0);
        int length = schem.getInt("Length", 0);
        if (width < 0 || height < 0 || length < 0) {
            throw new IOException("Invalid Sponge dimensions: " + width + "x" + height + "x" + length);
        }

        CompoundTag paletteTag;
        byte[] blockData;
        ListTag blockEntityList;

        CompoundTag blocksContainer = schem.getCompound("Blocks");
        if (blocksContainer != null) {
            // Sponge v3 layout
            paletteTag = blocksContainer.getCompound("Palette");
            blockData = blocksContainer.getByteArray("Data");
            blockEntityList = blocksContainer.getList("BlockEntities");
        } else {
            // Sponge v1/v2 layout
            paletteTag = schem.getCompound("Palette");
            blockData = schem.getByteArray("BlockData");
            blockEntityList = schem.contains("BlockEntities")
                    ? schem.getList("BlockEntities")
                    : schem.getList("TileEntities");
        }

        if (paletteTag == null) {
            throw new IOException("Sponge schematic missing Palette compound");
        }
        if (blockData == null) {
            throw new IOException("Sponge schematic missing BlockData/Data byte array");
        }

        // Map raw Sponge palette IDs -> compact 0..N-1 list indices.
        List<String> palette = new ArrayList<>();
        Map<Integer, Integer> rawIdToIndex = new HashMap<>();
        for (Map.Entry<String, NbtTag> e : paletteTag.entries().entrySet()) {
            int rawId = asInt(e.getValue(), -1);
            if (rawId < 0) {
                continue;
            }
            int compact = palette.size();
            palette.add(e.getKey());
            rawIdToIndex.put(rawId, compact);
        }

        long expectedVolume = (long) width * height * length;
        List<BlockEntry> blocks = new ArrayList<>();
        int skippedAir = 0;
        int cursor = 0;
        long decoded = 0;

        for (int y = 0; y < height && cursor < blockData.length; y++) {
            for (int z = 0; z < length && cursor < blockData.length; z++) {
                for (int x = 0; x < width && cursor < blockData.length; x++) {
                    int varint = 0;
                    int shift = 0;
                    while (true) {
                        if (cursor >= blockData.length) {
                            throw new IOException("Unexpected end of Sponge BlockData varint stream at index " + decoded);
                        }
                        int b = blockData[cursor++] & 0xFF;
                        varint |= (b & 0x7F) << shift;
                        if ((b & 0x80) == 0) {
                            break;
                        }
                        shift += 7;
                        if (shift > 35) {
                            throw new IOException("Varint overflow in Sponge BlockData at index " + decoded);
                        }
                    }
                    decoded++;

                    Integer compactIdx = rawIdToIndex.get(varint);
                    if (compactIdx == null) {
                        continue;
                    }
                    String state = palette.get(compactIdx);
                    if (SchematicData.isAir(state)) {
                        skippedAir++;
                        continue;
                    }
                    blocks.add(new BlockEntry(x, y, z, compactIdx));
                }
            }
        }

        Map<String, String> blockEntities = new LinkedHashMap<>();
        if (blockEntityList != null) {
            for (int i = 0; i < blockEntityList.size(); i++) {
                CompoundTag be = blockEntityList.getCompound(i);
                if (be == null) {
                    continue;
                }
                int[] pos = be.getIntArray("Pos");
                if (pos == null || pos.length < 3) {
                    continue;
                }
                Map<String, NbtTag> normalized = new LinkedHashMap<>();
                CompoundTag data = be.getCompound("Data");
                if (data != null) {
                    String id = be.getString("Id", null);
                    if (id != null && !data.contains("id")) {
                        normalized.put("id", new StringTag(id));
                    }
                    normalized.putAll(data.entries());
                } else {
                    for (Map.Entry<String, NbtTag> e : be.entries().entrySet()) {
                        if ("Pos".equals(e.getKey())) {
                            continue;
                        }
                        String key = "Id".equals(e.getKey()) ? "id" : e.getKey();
                        normalized.put(key, e.getValue());
                    }
                }
                blockEntities.put(pos[0] + "," + pos[1] + "," + pos[2], new CompoundTag(normalized).toSnbt());
            }
        }

        JsonObject metadata = new JsonObject();
        metadata.addProperty("spongeVersion", version);
        metadata.addProperty("volume", expectedVolume);
        metadata.addProperty("decodedBlocks", decoded);
        if (skippedAir > 0) {
            metadata.addProperty("skippedAirBlocks", skippedAir);
        }
        if (schem.contains("DataVersion")) {
            metadata.addProperty("dataVersion", schem.getInt("DataVersion", 0));
        }
        JsonArray offset = schem.getIntArrayAsJson("Offset");
        if (offset != null) {
            metadata.add("offset", offset);
        }
        CompoundTag metaTag = schem.getCompound("Metadata");
        if (metaTag != null) {
            String author = metaTag.getString("Author", null);
            if (author != null && !author.isEmpty()) {
                metadata.addProperty("author", author);
            }
            String metaName = metaTag.getString("Name", null);
            if (metaName != null && !metaName.isEmpty()) {
                metadata.addProperty("schematicName", metaName);
            }
        }

        return new SchematicSpec(
                name != null ? name : "",
                pathStr != null ? pathStr : "",
                "schem",
                width,
                height,
                length,
                Collections.unmodifiableList(palette),
                Collections.unmodifiableList(blocks),
                Collections.unmodifiableMap(blockEntities),
                metadata
        );
    }

    /**
     * Parses a Litematica ({@code .litematic}) schematic file (multi-region + negative sizes supported).
     */
    public static SchematicSpec parseLitematic(Path path) throws IOException {
        if (path == null) {
            throw new IOException("Litematic path is null");
        }
        CompoundTag root = NbtSchematicParser.readNbtFile(path);
        return parseLitematicCompound(root, SchematicData.baseName(path),
                path.toAbsolutePath().normalize().toString());
    }

    /**
     * Parses an already-decoded Litematica NBT root compound into a {@link SchematicSpec}.
     */
    public static SchematicSpec parseLitematicCompound(CompoundTag root, String name, String pathStr)
            throws IOException {
        if (root == null) {
            throw new IOException("Litematic NBT root compound is null");
        }
        CompoundTag regions = root.getCompound("Regions");
        if (regions == null || regions.size() == 0) {
            throw new IOException("Litematic file contains no Regions");
        }

        // First pass: compute global bounding box across all regions (handles negative region sizes).
        int globalMinX = Integer.MAX_VALUE;
        int globalMinY = Integer.MAX_VALUE;
        int globalMinZ = Integer.MAX_VALUE;
        int globalMaxX = Integer.MIN_VALUE;
        int globalMaxY = Integer.MIN_VALUE;
        int globalMaxZ = Integer.MIN_VALUE;

        record RegionBounds(String name, CompoundTag tag, int minX, int minY, int minZ,
                            int sizeX, int sizeY, int sizeZ) {
        }
        List<RegionBounds> regionList = new ArrayList<>();
        for (Map.Entry<String, NbtTag> e : regions.entries().entrySet()) {
            if (!(e.getValue() instanceof CompoundTag reg)) {
                continue;
            }
            CompoundTag pos = reg.getCompound("Position");
            CompoundTag size = reg.getCompound("Size");
            if (size == null) {
                continue;
            }
            int px = pos != null ? pos.getInt("x", 0) : 0;
            int py = pos != null ? pos.getInt("y", 0) : 0;
            int pz = pos != null ? pos.getInt("z", 0) : 0;
            int sx = size.getInt("x", 0);
            int sy = size.getInt("y", 0);
            int sz = size.getInt("z", 0);
            int absX = Math.abs(sx);
            int absY = Math.abs(sy);
            int absZ = Math.abs(sz);
            if (absX == 0 || absY == 0 || absZ == 0) {
                continue;
            }
            int minX = sx < 0 ? px + sx + 1 : px;
            int minY = sy < 0 ? py + sy + 1 : py;
            int minZ = sz < 0 ? pz + sz + 1 : pz;
            globalMinX = Math.min(globalMinX, minX);
            globalMinY = Math.min(globalMinY, minY);
            globalMinZ = Math.min(globalMinZ, minZ);
            globalMaxX = Math.max(globalMaxX, minX + absX - 1);
            globalMaxY = Math.max(globalMaxY, minY + absY - 1);
            globalMaxZ = Math.max(globalMaxZ, minZ + absZ - 1);
            regionList.add(new RegionBounds(e.getKey(), reg, minX, minY, minZ, absX, absY, absZ));
        }

        if (regionList.isEmpty()) {
            throw new IOException("Litematic Regions have zero volume");
        }

        int totalSizeX = globalMaxX - globalMinX + 1;
        int totalSizeY = globalMaxY - globalMinY + 1;
        int totalSizeZ = globalMaxZ - globalMinZ + 1;

        List<String> unifiedPalette = new ArrayList<>();
        Map<String, Integer> paletteLookup = new LinkedHashMap<>();
        List<BlockEntry> blocks = new ArrayList<>();
        Map<String, String> blockEntities = new LinkedHashMap<>();
        int skippedAir = 0;

        for (RegionBounds rb : regionList) {
            ListTag regPaletteTag = rb.tag().getList("BlockStatePalette");
            long[] packed = rb.tag().getLongArray("BlockStates");
            if (regPaletteTag == null || regPaletteTag.size() == 0 || packed == null) {
                continue;
            }

            List<Integer> localToGlobal = new ArrayList<>(regPaletteTag.size());
            List<Boolean> localIsAir = new ArrayList<>(regPaletteTag.size());
            for (int i = 0; i < regPaletteTag.size(); i++) {
                CompoundTag stTag = regPaletteTag.getCompound(i);
                String state = stTag != null
                        ? NbtSchematicParser.formatBlockState(
                                stTag.getString("Name", "minecraft:air"),
                                stTag.getCompound("Properties"))
                        : "minecraft:air";
                int globalIdx = paletteLookup.computeIfAbsent(state, k -> {
                    int next = unifiedPalette.size();
                    unifiedPalette.add(k);
                    return next;
                });
                localToGlobal.add(globalIdx);
                localIsAir.add(SchematicData.isAir(state));
            }

            int bits = Math.max(2, 32 - Integer.numberOfLeadingZeros(Math.max(1, regPaletteTag.size() - 1)));
            long mask = (1L << bits) - 1L;
            int offX = rb.minX() - globalMinX;
            int offY = rb.minY() - globalMinY;
            int offZ = rb.minZ() - globalMinZ;

            for (int y = 0; y < rb.sizeY(); y++) {
                for (int z = 0; z < rb.sizeZ(); z++) {
                    for (int x = 0; x < rb.sizeX(); x++) {
                        long linearIndex = ((long) y * rb.sizeZ() + z) * rb.sizeX() + x;
                        long startBit = linearIndex * bits;
                        int startLong = (int) (startBit >>> 6);
                        int startOffset = (int) (startBit & 63);
                        if (startLong < 0 || startLong >= packed.length) {
                            continue;
                        }
                        long rawVal;
                        if (startOffset + bits <= 64) {
                            rawVal = (packed[startLong] >>> startOffset) & mask;
                        } else {
                            long lo = packed[startLong] >>> startOffset;
                            long hi = (startLong + 1 < packed.length)
                                    ? (packed[startLong + 1] << (64 - startOffset))
                                    : 0L;
                            rawVal = (lo | hi) & mask;
                        }
                        int localIdx = (int) rawVal;
                        if (localIdx < 0 || localIdx >= localToGlobal.size()) {
                            continue;
                        }
                        if (localIsAir.get(localIdx)) {
                            skippedAir++;
                            continue;
                        }
                        blocks.add(new BlockEntry(offX + x, offY + y, offZ + z, localToGlobal.get(localIdx)));
                    }
                }
            }

            ListTag tileEntities = rb.tag().getList("TileEntities");
            if (tileEntities != null) {
                for (int i = 0; i < tileEntities.size(); i++) {
                    CompoundTag te = tileEntities.getCompound(i);
                    if (te == null) {
                        continue;
                    }
                    int tx = offX + te.getInt("x", 0);
                    int ty = offY + te.getInt("y", 0);
                    int tz = offZ + te.getInt("z", 0);
                    blockEntities.put(tx + "," + ty + "," + tz, te.toSnbt());
                }
            }
        }

        JsonObject metadata = new JsonObject();
        if (root.contains("Version")) {
            metadata.addProperty("litematicVersion", root.getInt("Version", 0));
        }
        if (root.contains("SubVersion")) {
            metadata.addProperty("subVersion", root.getInt("SubVersion", 0));
        }
        if (root.contains("MinecraftDataVersion")) {
            metadata.addProperty("dataVersion", root.getInt("MinecraftDataVersion", 0));
        }
        metadata.addProperty("regionCount", regionList.size());
        if (skippedAir > 0) {
            metadata.addProperty("skippedAirBlocks", skippedAir);
        }
        CompoundTag metaTag = root.getCompound("Metadata");
        if (metaTag != null) {
            String author = metaTag.getString("Author", null);
            if (author != null && !author.isEmpty()) {
                metadata.addProperty("author", author);
            }
            String desc = metaTag.getString("Description", null);
            if (desc != null && !desc.isEmpty()) {
                metadata.addProperty("description", desc);
            }
            String metaName = metaTag.getString("Name", null);
            if (metaName != null && !metaName.isEmpty()) {
                metadata.addProperty("schematicName", metaName);
            }
        }

        return new SchematicSpec(
                name != null ? name : "",
                pathStr != null ? pathStr : "",
                "litematic",
                totalSizeX,
                totalSizeY,
                totalSizeZ,
                Collections.unmodifiableList(unifiedPalette),
                Collections.unmodifiableList(blocks),
                Collections.unmodifiableMap(blockEntities),
                metadata
        );
    }

    /**
     * Parses a simple JSON blueprint file ({@code size}, {@code palette}, {@code blocks},
     * optional {@code blockEntities} and {@code metadata}).
     */
    public static SchematicSpec parseJson(Path path) throws IOException {
        if (path == null) {
            throw new IOException("JSON blueprint path is null");
        }
        String text = Files.readString(path, StandardCharsets.UTF_8);
        return parseJsonString(text, SchematicData.baseName(path),
                path.toAbsolutePath().normalize().toString());
    }

    /**
     * Parses a JSON blueprint string into a {@link SchematicSpec}.
     */
    public static SchematicSpec parseJsonString(String json, String name, String pathStr) throws IOException {
        if (json == null || json.isBlank()) {
            throw new IOException("Empty JSON blueprint");
        }
        JsonElement parsed;
        try {
            parsed = JsonParser.parseString(json);
        } catch (Exception e) {
            throw new IOException("Invalid JSON blueprint: " + e.getMessage(), e);
        }
        if (!parsed.isJsonObject()) {
            throw new IOException("JSON blueprint root must be an object");
        }
        JsonObject root = parsed.getAsJsonObject();

        String resolvedName = (root.has("name") && root.get("name").isJsonPrimitive())
                ? root.get("name").getAsString()
                : (name != null ? name : "");

        List<String> palette = new ArrayList<>();
        Map<String, Integer> paletteLookup = new LinkedHashMap<>();
        Map<Integer, Integer> spongePaletteMap = new HashMap<>();

        if (root.has("palette")) {
            JsonElement palElem = root.get("palette");
            if (palElem.isJsonArray()) {
                for (JsonElement pe : palElem.getAsJsonArray()) {
                    String state = parseJsonPaletteEntry(pe);
                    int idx = palette.size();
                    palette.add(state);
                    paletteLookup.putIfAbsent(state, idx);
                }
            } else if (palElem.isJsonObject()) {
                for (Map.Entry<String, JsonElement> e : palElem.getAsJsonObject().entrySet()) {
                    if (e.getValue().isJsonPrimitive()) {
                        int rawId = e.getValue().getAsInt();
                        int idx = palette.size();
                        palette.add(e.getKey());
                        paletteLookup.putIfAbsent(e.getKey(), idx);
                        spongePaletteMap.put(rawId, idx);
                    }
                }
            }
        }

        List<BlockEntry> blocks = new ArrayList<>();
        Map<String, String> blockEntities = new LinkedHashMap<>();
        int skippedAir = 0;
        int maxX = -1;
        int maxY = -1;
        int maxZ = -1;

        if (root.has("blocks") && root.get("blocks").isJsonArray()) {
            for (JsonElement be : root.getAsJsonArray("blocks")) {
                int x;
                int y;
                int z;
                int pIdx;
                String nbtStr = null;

                if (be.isJsonArray()) {
                    JsonArray arr = be.getAsJsonArray();
                    if (arr.size() < 4) {
                        continue;
                    }
                    x = arr.get(0).getAsInt();
                    y = arr.get(1).getAsInt();
                    z = arr.get(2).getAsInt();
                    JsonElement ref = arr.get(3);
                    pIdx = resolveJsonPaletteRef(ref, palette, paletteLookup, spongePaletteMap);
                } else if (be.isJsonObject()) {
                    JsonObject bo = be.getAsJsonObject();
                    if (bo.has("pos") && bo.get("pos").isJsonArray() && bo.getAsJsonArray("pos").size() >= 3) {
                        JsonArray pos = bo.getAsJsonArray("pos");
                        x = pos.get(0).getAsInt();
                        y = pos.get(1).getAsInt();
                        z = pos.get(2).getAsInt();
                    } else {
                        x = bo.has("x") ? bo.get("x").getAsInt() : 0;
                        y = bo.has("y") ? bo.get("y").getAsInt() : 0;
                        z = bo.has("z") ? bo.get("z").getAsInt() : 0;
                    }

                    JsonElement ref = firstPresent(bo, "p", "paletteIndex", "state", "block", "id", "name");
                    pIdx = resolveJsonPaletteRef(ref, palette, paletteLookup, spongePaletteMap);
                    if (bo.has("nbt") && !bo.get("nbt").isJsonNull()) {
                        JsonElement nbtEl = bo.get("nbt");
                        nbtStr = nbtEl.isJsonPrimitive() ? nbtEl.getAsString() : nbtEl.toString();
                    }
                } else {
                    continue;
                }

                if (pIdx < 0 || pIdx >= palette.size()) {
                    continue;
                }
                maxX = Math.max(maxX, x);
                maxY = Math.max(maxY, y);
                maxZ = Math.max(maxZ, z);

                if (SchematicData.isAir(palette.get(pIdx))) {
                    skippedAir++;
                    continue;
                }
                blocks.add(new BlockEntry(x, y, z, pIdx));
                if (nbtStr != null && !nbtStr.isEmpty()) {
                    blockEntities.put(x + "," + y + "," + z, nbtStr);
                }
            }
        }

        if (root.has("blockEntities")) {
            JsonElement bes = root.get("blockEntities");
            if (bes.isJsonObject()) {
                for (Map.Entry<String, JsonElement> e : bes.getAsJsonObject().entrySet()) {
                    JsonElement v = e.getValue();
                    if (!v.isJsonNull()) {
                        blockEntities.put(e.getKey(), v.isJsonPrimitive() ? v.getAsString() : v.toString());
                    }
                }
            } else if (bes.isJsonArray()) {
                for (JsonElement item : bes.getAsJsonArray()) {
                    if (!item.isJsonObject()) {
                        continue;
                    }
                    JsonObject o = item.getAsJsonObject();
                    int x;
                    int y;
                    int z;
                    if (o.has("pos") && o.get("pos").isJsonArray() && o.getAsJsonArray("pos").size() >= 3) {
                        JsonArray p = o.getAsJsonArray("pos");
                        x = p.get(0).getAsInt();
                        y = p.get(1).getAsInt();
                        z = p.get(2).getAsInt();
                    } else if (o.has("x") && o.has("y") && o.has("z")) {
                        x = o.get("x").getAsInt();
                        y = o.get("y").getAsInt();
                        z = o.get("z").getAsInt();
                    } else {
                        continue;
                    }
                    if (o.has("nbt") && !o.get("nbt").isJsonNull()) {
                        JsonElement v = o.get("nbt");
                        blockEntities.put(x + "," + y + "," + z,
                                v.isJsonPrimitive() ? v.getAsString() : v.toString());
                    }
                }
            }
        }

        int sizeX = 0;
        int sizeY = 0;
        int sizeZ = 0;
        if (root.has("size")) {
            JsonElement sz = root.get("size");
            if (sz.isJsonArray() && sz.getAsJsonArray().size() >= 3) {
                JsonArray a = sz.getAsJsonArray();
                sizeX = a.get(0).getAsInt();
                sizeY = a.get(1).getAsInt();
                sizeZ = a.get(2).getAsInt();
            } else if (sz.isJsonObject()) {
                JsonObject so = sz.getAsJsonObject();
                sizeX = so.has("x") ? so.get("x").getAsInt() : 0;
                sizeY = so.has("y") ? so.get("y").getAsInt() : 0;
                sizeZ = so.has("z") ? so.get("z").getAsInt() : 0;
            }
        } else {
            if (root.has("sizeX")) sizeX = root.get("sizeX").getAsInt();
            if (root.has("sizeY")) sizeY = root.get("sizeY").getAsInt();
            if (root.has("sizeZ")) sizeZ = root.get("sizeZ").getAsInt();
        }
        if ((sizeX <= 0 || sizeY <= 0 || sizeZ <= 0) && maxX >= 0 && maxY >= 0 && maxZ >= 0) {
            sizeX = Math.max(sizeX, maxX + 1);
            sizeY = Math.max(sizeY, maxY + 1);
            sizeZ = Math.max(sizeZ, maxZ + 1);
        }

        JsonObject metadata = (root.has("metadata") && root.get("metadata").isJsonObject())
                ? root.getAsJsonObject("metadata").deepCopy()
                : new JsonObject();
        if (skippedAir > 0) {
            metadata.addProperty("skippedAirBlocks", skippedAir);
        }

        return new SchematicSpec(
                resolvedName,
                pathStr != null ? pathStr : "",
                "json",
                sizeX,
                sizeY,
                sizeZ,
                Collections.unmodifiableList(palette),
                Collections.unmodifiableList(blocks),
                Collections.unmodifiableMap(blockEntities),
                metadata
        );
    }

    private static String parseJsonPaletteEntry(JsonElement pe) {
        if (pe.isJsonPrimitive()) {
            return pe.getAsString();
        }
        if (pe.isJsonObject()) {
            JsonObject po = pe.getAsJsonObject();
            String id = po.has("Name") ? po.get("Name").getAsString()
                    : (po.has("name") ? po.get("name").getAsString()
                    : (po.has("id") ? po.get("id").getAsString() : "minecraft:air"));
            JsonObject props = po.has("Properties") && po.get("Properties").isJsonObject()
                    ? po.getAsJsonObject("Properties")
                    : (po.has("properties") && po.get("properties").isJsonObject()
                    ? po.getAsJsonObject("properties") : null);
            if (props != null && props.size() > 0) {
                TreeMap<String, String> sorted = new TreeMap<>();
                for (Map.Entry<String, JsonElement> e : props.entrySet()) {
                    if (e.getValue().isJsonPrimitive()) {
                        sorted.put(e.getKey(), e.getValue().getAsString());
                    }
                }
                if (!sorted.isEmpty()) {
                    StringBuilder sb = new StringBuilder(id).append('[');
                    boolean first = true;
                    for (Map.Entry<String, String> e : sorted.entrySet()) {
                        if (!first) sb.append(',');
                        first = false;
                        sb.append(e.getKey()).append('=').append(e.getValue());
                    }
                    return sb.append(']').toString();
                }
            }
            return id;
        }
        return "minecraft:air";
    }

    private static int resolveJsonPaletteRef(JsonElement ref, List<String> palette,
                                             Map<String, Integer> paletteLookup,
                                             Map<Integer, Integer> spongePaletteMap) {
        if (ref == null || ref.isJsonNull() || !ref.isJsonPrimitive()) {
            return -1;
        }
        if (ref.getAsJsonPrimitive().isNumber()) {
            int raw = ref.getAsInt();
            if (!spongePaletteMap.isEmpty()) {
                return spongePaletteMap.getOrDefault(raw, -1);
            }
            return (raw >= 0 && raw < palette.size()) ? raw : -1;
        }
        String blockState = ref.getAsString();
        return paletteLookup.computeIfAbsent(blockState, k -> {
            int next = palette.size();
            palette.add(k);
            return next;
        });
    }

    private static JsonElement firstPresent(JsonObject obj, String... keys) {
        for (String key : keys) {
            if (obj.has(key) && !obj.get(key).isJsonNull()) {
                return obj.get(key);
            }
        }
        return null;
    }

    private static int asInt(NbtTag tag, int fallback) {
        if (tag == null) {
            return fallback;
        }
        return switch (tag) {
            case NbtSchematicParser.IntTag t -> t.value();
            case NbtSchematicParser.ShortTag t -> t.value();
            case NbtSchematicParser.ByteTag t -> t.value();
            case NbtSchematicParser.LongTag t -> (int) t.value();
            default -> fallback;
        };
    }
}
