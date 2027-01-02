package com.oalgocraft.mind.schematic;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.api.SchematicSpec.BlockEntry;
import com.oalgocraft.mind.schematic.NbtSchematicParser.CompactBlockBuilder;
import com.oalgocraft.mind.schematic.NbtSchematicParser.CompactBlockList;
import com.oalgocraft.mind.schematic.NbtSchematicParser.CompoundTag;
import com.oalgocraft.mind.schematic.NbtSchematicParser.ListTag;
import com.oalgocraft.mind.schematic.NbtSchematicParser.NbtTag;
import com.oalgocraft.mind.schematic.NbtSchematicParser.OwnedLinkedMap;
import com.oalgocraft.mind.schematic.NbtSchematicParser.StringTag;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Pure-Java parser for Sponge Schematic ({@code .schem} v2/v3), Litematica ({@code .litematic}),
 * and simple JSON blueprint ({@code .json}) schematics.
 *
 * <p>Uses palette-indexed primitive lookup tables, incremental bit-stream decoding with 64-bit
 * zero-word air skipping, and compact primitive block storage ({@link CompactBlockList}) to
 * eliminate per-voxel boxing and cut retained heap by &gt;75% on large schematics.
 */
public final class SpongeLitematicParser {
    private static final int DIRECT_TABLE_MAX_ID = 65_536;
    private static final int MAPPED_UNKNOWN = -1;
    private static final int MAPPED_AIR = -2;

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

        // Map raw Sponge palette IDs -> compact 0..N-1 list indices or MAPPED_AIR (-2), zero boxing.
        Map<String, NbtTag> paletteEntries = paletteTag.entries();
        int palCap = paletteEntries.size();
        List<String> palette = new ArrayList<>(palCap);
        int[] rawIds = new int[palCap];
        int[] mappedVals = new int[palCap];
        int validPaletteCount = 0;
        int maxRawId = -1;

        for (Map.Entry<String, NbtTag> e : paletteEntries.entrySet()) {
            int rawId = asInt(e.getValue(), -1);
            if (rawId < 0) {
                continue;
            }
            String state = e.getKey();
            int compact = palette.size();
            palette.add(state);
            rawIds[validPaletteCount] = rawId;
            mappedVals[validPaletteCount] = SchematicData.isAir(state) ? MAPPED_AIR : compact;
            validPaletteCount++;
            if (rawId > maxRawId) {
                maxRawId = rawId;
            }
        }

        int[] directTable = null;
        PrimitiveIntMap sparseTable = null;
        if (maxRawId >= 0 && maxRawId <= DIRECT_TABLE_MAX_ID) {
            directTable = new int[maxRawId + 1];
            Arrays.fill(directTable, MAPPED_UNKNOWN);
            for (int i = 0; i < validPaletteCount; i++) {
                directTable[rawIds[i]] = mappedVals[i];
            }
        } else if (validPaletteCount > 0) {
            sparseTable = new PrimitiveIntMap(validPaletteCount);
            for (int i = 0; i < validPaletteCount; i++) {
                sparseTable.put(rawIds[i], mappedVals[i]);
            }
        }

        long expectedVolume = (long) width * height * length;
        int initCap = (int) Math.min(Math.max(16L, expectedVolume >>> 1), 65_536L);
        CompactBlockBuilder blocks = new CompactBlockBuilder(initCap);
        int skippedAir = 0;
        int cursor = 0;
        long decoded = 0;
        int dataLen = blockData.length;

        if (directTable != null) {
            int tableLen = directTable.length;
            outerDirect:
            for (int y = 0; y < height; y++) {
                for (int z = 0; z < length; z++) {
                    for (int x = 0; x < width; x++) {
                        if (cursor >= dataLen) {
                            break outerDirect;
                        }
                        int b0 = blockData[cursor++];
                        int varint;
                        if (b0 >= 0) {
                            varint = b0;
                        } else {
                            varint = b0 & 0x7F;
                            int shift = 7;
                            while (true) {
                                if (cursor >= dataLen) {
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
                        }
                        decoded++;

                        int mapped = (varint >= 0 && varint < tableLen) ? directTable[varint] : MAPPED_UNKNOWN;
                        if (mapped == MAPPED_AIR) {
                            skippedAir++;
                        } else if (mapped >= 0) {
                            blocks.add(x, y, z, mapped);
                        }
                    }
                }
            }
        } else {
            outerSparse:
            for (int y = 0; y < height; y++) {
                for (int z = 0; z < length; z++) {
                    for (int x = 0; x < width; x++) {
                        if (cursor >= dataLen) {
                            break outerSparse;
                        }
                        int b0 = blockData[cursor++];
                        int varint;
                        if (b0 >= 0) {
                            varint = b0;
                        } else {
                            varint = b0 & 0x7F;
                            int shift = 7;
                            while (true) {
                                if (cursor >= dataLen) {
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
                        }
                        decoded++;

                        int mapped = (sparseTable != null && varint >= 0)
                                ? sparseTable.getOrDefault(varint, MAPPED_UNKNOWN)
                                : MAPPED_UNKNOWN;
                        if (mapped == MAPPED_AIR) {
                            skippedAir++;
                        } else if (mapped >= 0) {
                            blocks.add(x, y, z, mapped);
                        }
                    }
                }
            }
        }

        Map<String, String> blockEntities = null;
        if (blockEntityList != null && blockEntityList.size() > 0) {
            blockEntities = new LinkedHashMap<>(blockEntityList.size() * 2);
            StringBuilder snbtScratch = new StringBuilder(128);
            for (int i = 0; i < blockEntityList.size(); i++) {
                CompoundTag be = blockEntityList.getCompound(i);
                if (be == null) {
                    continue;
                }
                int[] pos = be.getIntArray("Pos");
                if (pos == null || pos.length < 3) {
                    continue;
                }
                OwnedLinkedMap normalized = new OwnedLinkedMap(be.size() + 2);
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
                blockEntities.put(
                        NbtSchematicParser.coordKey(pos[0], pos[1], pos[2]),
                        NbtSchematicParser.toSnbtReuse(new CompoundTag(normalized), snbtScratch));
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
                blocks.build(),
                blockEntities != null ? Collections.unmodifiableMap(blockEntities) : Collections.emptyMap(),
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
        long totalRegionVolume = 0L;

        record RegionBounds(String name, CompoundTag tag, int minX, int minY, int minZ,
                            int sizeX, int sizeY, int sizeZ) {
        }
        List<RegionBounds> regionList = new ArrayList<>(regions.size());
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
            if (minX < globalMinX) globalMinX = minX;
            if (minY < globalMinY) globalMinY = minY;
            if (minZ < globalMinZ) globalMinZ = minZ;
            int rMaxX = minX + absX - 1;
            int rMaxY = minY + absY - 1;
            int rMaxZ = minZ + absZ - 1;
            if (rMaxX > globalMaxX) globalMaxX = rMaxX;
            if (rMaxY > globalMaxY) globalMaxY = rMaxY;
            if (rMaxZ > globalMaxZ) globalMaxZ = rMaxZ;
            totalRegionVolume += (long) absX * absY * absZ;
            regionList.add(new RegionBounds(e.getKey(), reg, minX, minY, minZ, absX, absY, absZ));
        }

        if (regionList.isEmpty()) {
            throw new IOException("Litematic Regions have zero volume");
        }

        int totalSizeX = globalMaxX - globalMinX + 1;
        int totalSizeY = globalMaxY - globalMinY + 1;
        int totalSizeZ = globalMaxZ - globalMinZ + 1;

        List<String> unifiedPalette = new ArrayList<>();
        Map<String, Integer> paletteLookup = new HashMap<>();
        int initCap = (int) Math.min(Math.max(16L, totalRegionVolume >>> 1), 65_536L);
        CompactBlockBuilder blocks = new CompactBlockBuilder(initCap);
        Map<String, String> blockEntities = null;
        StringBuilder snbtScratch = null;
        int skippedAir = 0;

        for (RegionBounds rb : regionList) {
            ListTag regPaletteTag = rb.tag().getList("BlockStatePalette");
            long[] packed = rb.tag().getLongArray("BlockStates");
            if (regPaletteTag == null || regPaletteTag.size() == 0 || packed == null) {
                continue;
            }

            int paletteSize = regPaletteTag.size();
            // Primitive local palette index -> global palette index (>=0) or MAPPED_AIR (-2).
            int[] localMapped = new int[paletteSize];
            for (int i = 0; i < paletteSize; i++) {
                CompoundTag stTag = regPaletteTag.getCompound(i);
                String state = stTag != null
                        ? NbtSchematicParser.formatBlockState(
                                stTag.getString("Name", "minecraft:air"),
                                stTag.getCompound("Properties"))
                        : "minecraft:air";
                Integer existing = paletteLookup.get(state);
                int globalIdx;
                if (existing != null) {
                    globalIdx = existing;
                } else {
                    globalIdx = unifiedPalette.size();
                    unifiedPalette.add(state);
                    paletteLookup.put(state, globalIdx);
                }
                localMapped[i] = SchematicData.isAir(state) ? MAPPED_AIR : globalIdx;
            }

            int bits = Math.max(2, 32 - Integer.numberOfLeadingZeros(Math.max(1, paletteSize - 1)));
            long mask = (1L << bits) - 1L;
            int offX = rb.minX() - globalMinX;
            int offY = rb.minY() - globalMinY;
            int offZ = rb.minZ() - globalMinZ;
            int rSizeX = rb.sizeX();
            int rSizeY = rb.sizeY();
            int rSizeZ = rb.sizeZ();
            int packedLen = packed.length;

            if (packedLen > 0) {
                boolean canSkipZeroWord = localMapped[0] == MAPPED_AIR && (64 % bits) == 0;
                int entriesPerWord = canSkipZeroWord ? (64 / bits) : 0;
                int startLong = 0;
                int startOffset = 0;
                long curWord = packed[0];

                regionLoop:
                for (int y = 0; y < rSizeY; y++) {
                    int wy = offY + y;
                    for (int z = 0; z < rSizeZ; z++) {
                        int wz = offZ + z;
                        int x = 0;
                        while (x < rSizeX) {
                            if (startLong >= packedLen) {
                                break regionLoop;
                            }
                            if (canSkipZeroWord && startOffset == 0 && curWord == 0L && x + entriesPerWord <= rSizeX) {
                                skippedAir += entriesPerWord;
                                x += entriesPerWord;
                                startLong++;
                                if (startLong < packedLen) {
                                    curWord = packed[startLong];
                                }
                                continue;
                            }

                            long rawVal;
                            int endBit = startOffset + bits;
                            if (endBit <= 64) {
                                rawVal = (curWord >>> startOffset) & mask;
                                if (endBit == 64) {
                                    startOffset = 0;
                                    startLong++;
                                    if (startLong < packedLen) {
                                        curWord = packed[startLong];
                                    }
                                } else {
                                    startOffset = endBit;
                                }
                            } else {
                                long lo = curWord >>> startOffset;
                                int nextLong = startLong + 1;
                                long nextWord = (nextLong < packedLen) ? packed[nextLong] : 0L;
                                rawVal = (lo | (nextWord << (64 - startOffset))) & mask;
                                startLong = nextLong;
                                startOffset = endBit - 64;
                                curWord = nextWord;
                            }

                            int localIdx = (int) rawVal;
                            if (localIdx >= 0 && localIdx < paletteSize) {
                                int mapped = localMapped[localIdx];
                                if (mapped == MAPPED_AIR) {
                                    skippedAir++;
                                } else {
                                    blocks.add(offX + x, wy, wz, mapped);
                                }
                            }
                            x++;
                        }
                    }
                }
            }

            ListTag tileEntities = rb.tag().getList("TileEntities");
            if (tileEntities != null && tileEntities.size() > 0) {
                if (blockEntities == null) {
                    blockEntities = new LinkedHashMap<>(tileEntities.size() * 2);
                }
                if (snbtScratch == null) {
                    snbtScratch = new StringBuilder(128);
                }
                for (int i = 0; i < tileEntities.size(); i++) {
                    CompoundTag te = tileEntities.getCompound(i);
                    if (te == null) {
                        continue;
                    }
                    int tx = offX + te.getInt("x", 0);
                    int ty = offY + te.getInt("y", 0);
                    int tz = offZ + te.getInt("z", 0);
                    blockEntities.put(
                            NbtSchematicParser.coordKey(tx, ty, tz),
                            NbtSchematicParser.toSnbtReuse(te, snbtScratch));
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
                blocks.build(),
                blockEntities != null ? Collections.unmodifiableMap(blockEntities) : Collections.emptyMap(),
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
        Map<String, Integer> paletteLookup = new HashMap<>();
        PrimitiveIntMap spongePaletteMap = null;
        StringBuilder stateScratch = new StringBuilder(64);

        if (root.has("palette")) {
            JsonElement palElem = root.get("palette");
            if (palElem.isJsonArray()) {
                JsonArray palArr = palElem.getAsJsonArray();
                for (int i = 0; i < palArr.size(); i++) {
                    String state = parseJsonPaletteEntry(palArr.get(i), stateScratch);
                    int idx = palette.size();
                    palette.add(state);
                    paletteLookup.putIfAbsent(state, idx);
                }
            } else if (palElem.isJsonObject()) {
                JsonObject palObj = palElem.getAsJsonObject();
                spongePaletteMap = new PrimitiveIntMap(Math.max(4, palObj.size()));
                for (Map.Entry<String, JsonElement> e : palObj.entrySet()) {
                    if (e.getValue().isJsonPrimitive()) {
                        int rawId = e.getValue().getAsInt();
                        int idx = palette.size();
                        palette.add(e.getKey());
                        paletteLookup.putIfAbsent(e.getKey(), idx);
                        if (rawId >= 0) {
                            spongePaletteMap.put(rawId, idx);
                        }
                    }
                }
            }
        }

        boolean[] paletteIsAir = new boolean[Math.max(16, palette.size() + 8)];
        for (int i = 0; i < palette.size(); i++) {
            paletteIsAir[i] = SchematicData.isAir(palette.get(i));
        }

        JsonArray blocksArr = (root.has("blocks") && root.get("blocks").isJsonArray())
                ? root.getAsJsonArray("blocks")
                : null;
        int rawBlockCount = blocksArr != null ? blocksArr.size() : 0;
        CompactBlockBuilder blocks = new CompactBlockBuilder(Math.min(Math.max(rawBlockCount, 16), 65_536));
        Map<String, String> blockEntities = null;
        int skippedAir = 0;
        int maxX = -1;
        int maxY = -1;
        int maxZ = -1;

        if (blocksArr != null) {
            for (int i = 0; i < rawBlockCount; i++) {
                JsonElement be = blocksArr.get(i);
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
                    int prevSize = palette.size();
                    pIdx = resolveJsonPaletteRef(ref, palette, paletteLookup, spongePaletteMap);
                    if (palette.size() > prevSize) {
                        paletteIsAir = ensureAirMaskEntry(paletteIsAir, pIdx, palette.get(pIdx));
                    }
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

                    JsonElement ref = firstPresentBlockRef(bo);
                    int prevSize = palette.size();
                    pIdx = resolveJsonPaletteRef(ref, palette, paletteLookup, spongePaletteMap);
                    if (palette.size() > prevSize) {
                        paletteIsAir = ensureAirMaskEntry(paletteIsAir, pIdx, palette.get(pIdx));
                    }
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
                if (x > maxX) maxX = x;
                if (y > maxY) maxY = y;
                if (z > maxZ) maxZ = z;

                if (paletteIsAir[pIdx]) {
                    skippedAir++;
                    continue;
                }
                blocks.add(x, y, z, pIdx);
                if (nbtStr != null && !nbtStr.isEmpty()) {
                    if (blockEntities == null) {
                        blockEntities = new LinkedHashMap<>();
                    }
                    blockEntities.put(NbtSchematicParser.coordKey(x, y, z), nbtStr);
                }
            }
        }

        if (root.has("blockEntities")) {
            JsonElement bes = root.get("blockEntities");
            if (bes.isJsonObject()) {
                for (Map.Entry<String, JsonElement> e : bes.getAsJsonObject().entrySet()) {
                    JsonElement v = e.getValue();
                    if (!v.isJsonNull()) {
                        if (blockEntities == null) {
                            blockEntities = new LinkedHashMap<>();
                        }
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
                        if (blockEntities == null) {
                            blockEntities = new LinkedHashMap<>();
                        }
                        blockEntities.put(NbtSchematicParser.coordKey(x, y, z),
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
                blocks.build(),
                blockEntities != null ? Collections.unmodifiableMap(blockEntities) : Collections.emptyMap(),
                metadata
        );
    }

    private static boolean[] ensureAirMaskEntry(boolean[] mask, int idx, String state) {
        if (idx >= mask.length) {
            mask = Arrays.copyOf(mask, Math.max(idx + 1, mask.length << 1));
        }
        mask[idx] = SchematicData.isAir(state);
        return mask;
    }

    private static String parseJsonPaletteEntry(JsonElement pe, StringBuilder scratch) {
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
                int n = props.size();
                String[] keys = new String[n];
                String[] vals = new String[n];
                int count = 0;
                for (Map.Entry<String, JsonElement> e : props.entrySet()) {
                    if (e.getValue().isJsonPrimitive()) {
                        keys[count] = e.getKey();
                        vals[count] = e.getValue().getAsString();
                        count++;
                    }
                }
                if (count > 0) {
                    return NbtSchematicParser.formatBlockStateArrays(id, keys, vals, count, scratch);
                }
            }
            return id;
        }
        return "minecraft:air";
    }

    private static int resolveJsonPaletteRef(JsonElement ref, List<String> palette,
                                             Map<String, Integer> paletteLookup,
                                             PrimitiveIntMap spongePaletteMap) {
        if (ref == null || ref.isJsonNull() || !ref.isJsonPrimitive()) {
            return -1;
        }
        if (ref.getAsJsonPrimitive().isNumber()) {
            int raw = ref.getAsInt();
            if (spongePaletteMap != null && !spongePaletteMap.isEmpty()) {
                return raw >= 0 ? spongePaletteMap.getOrDefault(raw, -1) : -1;
            }
            return (raw >= 0 && raw < palette.size()) ? raw : -1;
        }
        String blockState = ref.getAsString();
        Integer existing = paletteLookup.get(blockState);
        if (existing != null) {
            return existing;
        }
        int next = palette.size();
        palette.add(blockState);
        paletteLookup.put(blockState, next);
        return next;
    }

    private static JsonElement firstPresentBlockRef(JsonObject obj) {
        JsonElement el = obj.get("p");
        if (el != null && !el.isJsonNull()) return el;
        el = obj.get("paletteIndex");
        if (el != null && !el.isJsonNull()) return el;
        el = obj.get("state");
        if (el != null && !el.isJsonNull()) return el;
        el = obj.get("block");
        if (el != null && !el.isJsonNull()) return el;
        el = obj.get("id");
        if (el != null && !el.isJsonNull()) return el;
        el = obj.get("name");
        return (el != null && !el.isJsonNull()) ? el : null;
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

    /**
     * Zero-boxing open-addressed primitive {@code int -> int} hash map for non-negative keys
     * ({@code rawKey >= 0}). Stores {@code rawKey + 1} in {@code keys[]} so {@code 0} marks empty slots.
     */
    private static final class PrimitiveIntMap {
        private int[] keys;
        private int[] values;
        private int mask;
        private int size;
        private int threshold;

        PrimitiveIntMap(int expectedEntries) {
            int cap = 16;
            int target = Math.max(16, (int) ((expectedEntries / 0.65f) + 1));
            while (cap < target && cap < (1 << 29)) {
                cap <<= 1;
            }
            this.keys = new int[cap];
            this.values = new int[cap];
            this.mask = cap - 1;
            this.threshold = (int) (cap * 0.65f);
        }

        boolean isEmpty() {
            return size == 0;
        }

        void put(int key, int value) {
            if (key < 0) {
                return;
            }
            int storedKey = key + 1;
            if (storedKey == 0) {
                // key == Integer.MAX_VALUE edge case (overflows +1) — cannot occur for valid palette IDs
                return;
            }
            if (size >= threshold) {
                rehash();
            }
            int slot = mix(key) & mask;
            while (true) {
                int existing = keys[slot];
                if (existing == 0) {
                    keys[slot] = storedKey;
                    values[slot] = value;
                    size++;
                    return;
                }
                if (existing == storedKey) {
                    values[slot] = value;
                    return;
                }
                slot = (slot + 1) & mask;
            }
        }

        int getOrDefault(int key, int fallback) {
            if (key < 0 || size == 0) {
                return fallback;
            }
            int storedKey = key + 1;
            if (storedKey == 0) {
                return fallback;
            }
            int slot = mix(key) & mask;
            while (true) {
                int existing = keys[slot];
                if (existing == 0) {
                    return fallback;
                }
                if (existing == storedKey) {
                    return values[slot];
                }
                slot = (slot + 1) & mask;
            }
        }

        private void rehash() {
            int[] oldKeys = keys;
            int[] oldVals = values;
            int newCap = oldKeys.length << 1;
            int[] newKeys = new int[newCap];
            int[] newVals = new int[newCap];
            int newMask = newCap - 1;
            for (int i = 0; i < oldKeys.length; i++) {
                int sk = oldKeys[i];
                if (sk != 0) {
                    int slot = mix(sk - 1) & newMask;
                    while (newKeys[slot] != 0) {
                        slot = (slot + 1) & newMask;
                    }
                    newKeys[slot] = sk;
                    newVals[slot] = oldVals[i];
                }
            }
            keys = newKeys;
            values = newVals;
            mask = newMask;
            threshold = (int) (newCap * 0.65f);
        }

        private static int mix(int x) {
            int h = x * 0x9E3779B9;
            return h ^ (h >>> 16);
        }
    }
}
