package com.oalgocraft.mind.schematic;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.api.SchematicSpec.BlockEntry;
import java.io.ByteArrayInputStream;
import java.io.Closeable;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.io.UTFDataFormatException;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.AbstractList;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.NoSuchElementException;
import java.util.Objects;
import java.util.RandomAccess;
import java.util.Set;
import java.util.function.Consumer;
import java.util.zip.GZIPInputStream;

/**
 * Pure-Java parser for vanilla Minecraft StructureTemplate {@code .nbt} and Create {@code .nbt}
 * schematics. Includes a high-throughput streaming binary NBT reader, compact palette-indexed
 * primitive block storage ({@link CompactBlockList}), and single-buffer SNBT serializer so parsing
 * works offline (e.g. in JUnit 5 tests) without requiring Minecraft {@code Bootstrap.bootStrap()}.
 */
public final class NbtSchematicParser {
    private static final int MAX_DEPTH = 512;
    private static final int MAX_COLLECTION_LENGTH = 64_000_000;
    private static final int IO_BUFFER_SIZE = 65_536;
    private static final int GZIP_BUFFER_SIZE = 32_768;

    private static final byte TAG_END = 0;
    private static final byte TAG_BYTE = 1;
    private static final byte TAG_SHORT = 2;
    private static final byte TAG_INT = 3;
    private static final byte TAG_LONG = 4;
    private static final byte TAG_FLOAT = 5;
    private static final byte TAG_DOUBLE = 6;
    private static final byte TAG_BYTE_ARRAY = 7;
    private static final byte TAG_STRING = 8;
    private static final byte TAG_LIST = 9;
    private static final byte TAG_COMPOUND = 10;
    private static final byte TAG_INT_ARRAY = 11;
    private static final byte TAG_LONG_ARRAY = 12;

    private static final VarHandle SHORT_BE =
            MethodHandles.byteArrayViewVarHandle(short[].class, ByteOrder.BIG_ENDIAN);
    private static final VarHandle INT_BE =
            MethodHandles.byteArrayViewVarHandle(int[].class, ByteOrder.BIG_ENDIAN);
    private static final VarHandle LONG_BE =
            MethodHandles.byteArrayViewVarHandle(long[].class, ByteOrder.BIG_ENDIAN);

    private static final ByteTag[] BYTE_TAG_CACHE = new ByteTag[256];
    private static final int INT_CACHE_MIN = -16;
    private static final int INT_CACHE_MAX = 1023;
    private static final IntTag[] INT_TAG_CACHE = new IntTag[INT_CACHE_MAX - INT_CACHE_MIN + 1];

    static {
        for (int i = 0; i < 256; i++) {
            BYTE_TAG_CACHE[i] = new ByteTag((byte) (i - 128));
        }
        for (int i = INT_CACHE_MIN; i <= INT_CACHE_MAX; i++) {
            INT_TAG_CACHE[i - INT_CACHE_MIN] = new IntTag(i);
        }
    }

    // ASCII byte literals for zero-allocation key matching during streaming .nbt parsing.
    private static final byte[] KEY_PALETTE = ascii("palette");
    private static final byte[] KEY_PALETTES = ascii("palettes");
    private static final byte[] KEY_BLOCKS = ascii("blocks");
    private static final byte[] KEY_SIZE = ascii("size");
    private static final byte[] KEY_DATA_VERSION = ascii("DataVersion");
    private static final byte[] KEY_RAILWAYS_DATA_VERSION = ascii("Railways_DataVersion");
    private static final byte[] KEY_AUTHOR = ascii("author");
    private static final byte[] KEY_ENTITIES = ascii("entities");
    private static final byte[] KEY_POS = ascii("pos");
    private static final byte[] KEY_STATE = ascii("state");
    private static final byte[] KEY_NBT = ascii("nbt");
    private static final byte[] KEY_NAME = ascii("Name");
    private static final byte[] KEY_PROPERTIES = ascii("Properties");

    private static byte[] ascii(String s) {
        return s.getBytes(StandardCharsets.ISO_8859_1);
    }

    private NbtSchematicParser() {
    }

    /**
     * Parses a vanilla StructureTemplate or Create {@code .nbt} file (gzipped or uncompressed)
     * using the streaming direct-to-primitive-array parser (avoids materializing per-block NBT
     * maps and boxed {@link BlockEntry} lists).
     */
    public static SchematicSpec parse(Path path) throws IOException {
        if (path == null) {
            throw new IOException("Schematic path is null");
        }
        String name = SchematicData.baseName(path);
        String pathStr = path.toAbsolutePath().normalize().toString();
        try (InputStream fis = Files.newInputStream(path)) {
            return parseStream(fis, name, pathStr);
        }
    }

    /**
     * Parses a vanilla StructureTemplate or Create {@code .nbt} byte array (gzipped or uncompressed)
     * directly into a compact {@link SchematicSpec}.
     */
    public static SchematicSpec parseBytes(byte[] data, String name, String pathStr) throws IOException {
        if (data == null || data.length == 0) {
            throw new IOException("Empty NBT byte array");
        }
        try (FastNbtReader reader = FastNbtReader.fromBytes(data)) {
            return parseStreamingRoot(reader, name, pathStr);
        }
    }

    /**
     * Parses a vanilla StructureTemplate or Create {@code .nbt} stream (gzipped or uncompressed)
     * directly into a compact {@link SchematicSpec}.
     */
    public static SchematicSpec parseStream(InputStream raw, String name, String pathStr) throws IOException {
        try (FastNbtReader reader = FastNbtReader.fromStream(raw)) {
            return parseStreamingRoot(reader, name, pathStr);
        }
    }

    private static SchematicSpec parseStreamingRoot(FastNbtReader reader, String name, String pathStr)
            throws IOException {
        byte rootType = reader.readByte();
        if (rootType != TAG_COMPOUND) {
            throw new IOException("Expected root TAG_Compound (10), got tag type " + rootType);
        }
        // Root compound name (often empty).
        reader.skipString();

        boolean hasPaletteKey = false;
        List<String> directPalette = null;
        boolean hasPalettesKey = false;
        List<String> firstFromPalettes = null;
        int palettesTagCount = 0;

        boolean hasPaletteReady = false;
        boolean[] paletteIsAir = null;
        int knownPaletteSize = 0;

        CompactBlockBuilder blocksBuilder = null;
        boolean blocksDeferred = false;
        int rawBlockCount = 0;
        int skippedAir = 0;
        int maxX = -1;
        int maxY = -1;
        int maxZ = -1;
        Map<String, String> blockEntities = null;
        // Deferred block entity metadata when "blocks" precedes "palette" in the NBT stream.
        int[] deferredBeIndices = null;
        String[] deferredBeSnbt = null;
        int deferredBeCount = 0;

        int sizeX = 0;
        int sizeY = 0;
        int sizeZ = 0;

        boolean hasDataVersion = false;
        int dataVersion = 0;
        boolean hasRailwaysDataVersion = false;
        int railwaysDataVersion = 0;
        String author = null;
        int entityCount = 0;

        StringBuilder snbtScratch = null;

        while (true) {
            byte tagType = reader.readByte();
            if (tagType == TAG_END) {
                break;
            }
            int keyLen = reader.readKeyIntoScratch();
            if (reader.scratchEquals(keyLen, KEY_PALETTE)) {
                hasPaletteKey = true;
                if (tagType == TAG_LIST) {
                    directPalette = readStreamingPaletteList(reader);
                    knownPaletteSize = directPalette.size();
                    paletteIsAir = buildAirMask(directPalette);
                    hasPaletteReady = true;
                } else {
                    directPalette = null;
                    hasPaletteReady = false;
                    reader.skipPayload(tagType, 0);
                }
            } else if (reader.scratchEquals(keyLen, KEY_PALETTES)) {
                hasPalettesKey = true;
                if (tagType == TAG_LIST) {
                    byte elemType = reader.readByte();
                    int len = checkLength(reader.readInt(), "TAG_List");
                    if (elemType == TAG_END && len > 0) {
                        throw new IOException("Non-empty TAG_List with element type TAG_End");
                    }
                    palettesTagCount = len;
                    firstFromPalettes = null;
                    if (len > 0) {
                        if (elemType == TAG_LIST) {
                            firstFromPalettes = readStreamingPaletteList(reader);
                        } else {
                            reader.skipPayload(elemType, 2);
                        }
                        for (int i = 1; i < len; i++) {
                            reader.skipPayload(elemType, 2);
                        }
                    }
                } else {
                    palettesTagCount = 0;
                    firstFromPalettes = null;
                    reader.skipPayload(tagType, 0);
                }
            } else if (reader.scratchEquals(keyLen, KEY_BLOCKS)) {
                if (tagType == TAG_LIST) {
                    byte elemType = reader.readByte();
                    int len = checkLength(reader.readInt(), "TAG_List");
                    if (elemType == TAG_END && len > 0) {
                        throw new IOException("Non-empty TAG_List with element type TAG_End");
                    }
                    rawBlockCount = len;
                    skippedAir = 0;
                    maxX = -1;
                    maxY = -1;
                    maxZ = -1;
                    blockEntities = null;
                    deferredBeCount = 0;

                    if (elemType != TAG_COMPOUND) {
                        blocksBuilder = null;
                        blocksDeferred = false;
                        for (int i = 0; i < len; i++) {
                            reader.skipPayload(elemType, 2);
                        }
                    } else {
                        int initCap = Math.min(Math.max(len, 16), 65_536);
                        blocksBuilder = new CompactBlockBuilder(initCap);
                        // Can filter immediately only if direct "palette" is already parsed.
                        // If only "palettes" was seen so far, a later "palette" tag could still override it,
                        // so wait unless direct "palette" was already present.
                        boolean filterNow = hasPaletteReady;
                        blocksDeferred = !filterNow;

                        for (int i = 0; i < len; i++) {
                            boolean hasPos = false;
                            int bx = 0;
                            int by = 0;
                            int bz = 0;
                            int bState = -1;
                            CompoundTag beTag = null;

                            while (true) {
                                byte fieldType = reader.readByte();
                                if (fieldType == TAG_END) {
                                    break;
                                }
                                int fKeyLen = reader.readKeyIntoScratch();
                                if (reader.scratchEquals(fKeyLen, KEY_POS)) {
                                    if (fieldType == TAG_LIST) {
                                        byte posElem = reader.readByte();
                                        int posLen = checkLength(reader.readInt(), "TAG_List");
                                        if (posElem == TAG_END && posLen > 0) {
                                            throw new IOException("Non-empty TAG_List with element type TAG_End");
                                        }
                                        if (posLen >= 3) {
                                            hasPos = true;
                                            bx = reader.readIntCoerced(posElem, 0, 3);
                                            by = reader.readIntCoerced(posElem, 0, 3);
                                            bz = reader.readIntCoerced(posElem, 0, 3);
                                            for (int p = 3; p < posLen; p++) {
                                                reader.skipPayload(posElem, 3);
                                            }
                                        } else {
                                            hasPos = false;
                                            for (int p = 0; p < posLen; p++) {
                                                reader.skipPayload(posElem, 3);
                                            }
                                        }
                                    } else {
                                        hasPos = false;
                                        reader.skipPayload(fieldType, 2);
                                    }
                                } else if (reader.scratchEquals(fKeyLen, KEY_STATE)) {
                                    bState = reader.readIntCoerced(fieldType, -1, 2);
                                } else if (reader.scratchEquals(fKeyLen, KEY_NBT)) {
                                    if (fieldType == TAG_COMPOUND) {
                                        beTag = reader.readCompound(3);
                                    } else {
                                        beTag = null;
                                        reader.skipPayload(fieldType, 2);
                                    }
                                } else {
                                    reader.skipPayload(fieldType, 2);
                                }
                            }

                            if (!hasPos) {
                                continue;
                            }
                            if (filterNow) {
                                if (bState < 0 || bState >= knownPaletteSize) {
                                    continue;
                                }
                                if (bx > maxX) maxX = bx;
                                if (by > maxY) maxY = by;
                                if (bz > maxZ) maxZ = bz;
                                if (paletteIsAir[bState]) {
                                    skippedAir++;
                                    continue;
                                }
                                blocksBuilder.add(bx, by, bz, bState);
                                if (beTag != null) {
                                    if (blockEntities == null) {
                                        blockEntities = new LinkedHashMap<>();
                                    }
                                    if (snbtScratch == null) {
                                        snbtScratch = new StringBuilder(128);
                                    }
                                    blockEntities.put(coordKey(bx, by, bz), toSnbtReuse(beTag, snbtScratch));
                                }
                            } else {
                                if (bState < 0) {
                                    continue;
                                }
                                int rawIdx = blocksBuilder.size();
                                blocksBuilder.add(bx, by, bz, bState);
                                if (beTag != null) {
                                    if (deferredBeIndices == null) {
                                        deferredBeIndices = new int[16];
                                        deferredBeSnbt = new String[16];
                                    } else if (deferredBeCount == deferredBeIndices.length) {
                                        int nextCap = deferredBeIndices.length << 1;
                                        deferredBeIndices = Arrays.copyOf(deferredBeIndices, nextCap);
                                        deferredBeSnbt = Arrays.copyOf(deferredBeSnbt, nextCap);
                                    }
                                    if (snbtScratch == null) {
                                        snbtScratch = new StringBuilder(128);
                                    }
                                    deferredBeIndices[deferredBeCount] = rawIdx;
                                    deferredBeSnbt[deferredBeCount] = toSnbtReuse(beTag, snbtScratch);
                                    deferredBeCount++;
                                }
                            }
                        }
                    }
                } else {
                    rawBlockCount = 0;
                    blocksBuilder = null;
                    blocksDeferred = false;
                    reader.skipPayload(tagType, 0);
                }
            } else if (reader.scratchEquals(keyLen, KEY_SIZE)) {
                if (tagType == TAG_LIST) {
                    byte elemType = reader.readByte();
                    int len = checkLength(reader.readInt(), "TAG_List");
                    if (elemType == TAG_END && len > 0) {
                        throw new IOException("Non-empty TAG_List with element type TAG_End");
                    }
                    if (len >= 3) {
                        sizeX = reader.readIntCoerced(elemType, 0, 2);
                        sizeY = reader.readIntCoerced(elemType, 0, 2);
                        sizeZ = reader.readIntCoerced(elemType, 0, 2);
                        for (int i = 3; i < len; i++) {
                            reader.skipPayload(elemType, 2);
                        }
                    } else {
                        sizeX = 0;
                        sizeY = 0;
                        sizeZ = 0;
                        for (int i = 0; i < len; i++) {
                            reader.skipPayload(elemType, 2);
                        }
                    }
                } else {
                    sizeX = 0;
                    sizeY = 0;
                    sizeZ = 0;
                    reader.skipPayload(tagType, 0);
                }
            } else if (reader.scratchEquals(keyLen, KEY_DATA_VERSION)) {
                hasDataVersion = true;
                dataVersion = reader.readIntCoerced(tagType, 0, 0);
            } else if (reader.scratchEquals(keyLen, KEY_RAILWAYS_DATA_VERSION)) {
                hasRailwaysDataVersion = true;
                railwaysDataVersion = reader.readIntCoerced(tagType, 0, 0);
            } else if (reader.scratchEquals(keyLen, KEY_AUTHOR)) {
                if (tagType == TAG_STRING) {
                    author = reader.readUtf();
                } else {
                    author = null;
                    reader.skipPayload(tagType, 0);
                }
            } else if (reader.scratchEquals(keyLen, KEY_ENTITIES)) {
                if (tagType == TAG_LIST) {
                    byte elemType = reader.readByte();
                    int len = checkLength(reader.readInt(), "TAG_List");
                    if (elemType == TAG_END && len > 0) {
                        throw new IOException("Non-empty TAG_List with element type TAG_End");
                    }
                    entityCount = len;
                    reader.skipListElements(elemType, len, 2);
                } else {
                    entityCount = 0;
                    reader.skipPayload(tagType, 0);
                }
            } else {
                reader.skipPayload(tagType, 0);
            }
        }

        // Resolve final palette matching parseCompound precedence ("palette" over "palettes").
        List<String> palette;
        int paletteCount = 1;
        if (hasPaletteKey) {
            palette = directPalette != null ? directPalette : Collections.emptyList();
        } else if (hasPalettesKey) {
            paletteCount = palettesTagCount;
            palette = firstFromPalettes != null ? firstFromPalettes : Collections.emptyList();
        } else {
            palette = Collections.emptyList();
        }

        if (paletteIsAir == null || paletteIsAir.length != palette.size()) {
            paletteIsAir = buildAirMask(palette);
        }

        if (blocksDeferred && blocksBuilder != null) {
            int[] maxOut = {-1, -1, -1};
            if (deferredBeCount > 0) {
                blockEntities = new LinkedHashMap<>(deferredBeCount * 2);
            }
            skippedAir = blocksBuilder.filterInPlace(
                    palette.size(), paletteIsAir, maxOut,
                    deferredBeIndices, deferredBeSnbt, deferredBeCount, blockEntities);
            maxX = maxOut[0];
            maxY = maxOut[1];
            maxZ = maxOut[2];
        }

        boolean hasCreateBlock = false;
        for (int i = 0; i < palette.size(); i++) {
            if (palette.get(i).startsWith("create:")) {
                hasCreateBlock = true;
                break;
            }
        }

        if ((sizeX <= 0 || sizeY <= 0 || sizeZ <= 0) && maxX >= 0 && maxY >= 0 && maxZ >= 0) {
            sizeX = Math.max(sizeX, maxX + 1);
            sizeY = Math.max(sizeY, maxY + 1);
            sizeZ = Math.max(sizeZ, maxZ + 1);
        }

        JsonObject metadata = new JsonObject();
        if (hasDataVersion) {
            metadata.addProperty("dataVersion", dataVersion);
        }
        if (hasRailwaysDataVersion) {
            metadata.addProperty("railwaysDataVersion", railwaysDataVersion);
        }
        if (author != null && !author.isEmpty()) {
            metadata.addProperty("author", author);
        }
        metadata.addProperty("entityCount", entityCount);
        metadata.addProperty("rawBlockCount", rawBlockCount);
        if (skippedAir > 0) {
            metadata.addProperty("skippedAirBlocks", skippedAir);
        }
        if (paletteCount > 1) {
            metadata.addProperty("paletteCount", paletteCount);
        }
        metadata.addProperty("volume", (long) sizeX * sizeY * sizeZ);
        if (hasRailwaysDataVersion || hasCreateBlock) {
            metadata.addProperty("createSchematic", true);
        }

        List<BlockEntry> compactBlocks = blocksBuilder != null ? blocksBuilder.build() : CompactBlockList.EMPTY;
        Map<String, String> finalBe = blockEntities != null
                ? Collections.unmodifiableMap(blockEntities)
                : Collections.emptyMap();

        return new SchematicSpec(
                name != null ? name : "",
                pathStr != null ? pathStr : "",
                "nbt",
                sizeX,
                sizeY,
                sizeZ,
                palette.isEmpty() ? Collections.emptyList() : Collections.unmodifiableList(palette),
                compactBlocks,
                finalBe,
                metadata
        );
    }

    private static List<String> readStreamingPaletteList(FastNbtReader reader) throws IOException {
        byte elemType = reader.readByte();
        int len = checkLength(reader.readInt(), "TAG_List");
        if (elemType == TAG_END && len > 0) {
            throw new IOException("Non-empty TAG_List with element type TAG_End");
        }
        List<String> out = new ArrayList<>(Math.min(len, 4096));
        if (elemType == TAG_COMPOUND) {
            String[] propKeys = new String[8];
            String[] propVals = new String[8];
            StringBuilder sb = new StringBuilder(64);
            for (int i = 0; i < len; i++) {
                String blockName = "minecraft:air";
                int propCount = 0;
                while (true) {
                    byte fType = reader.readByte();
                    if (fType == TAG_END) {
                        break;
                    }
                    int fKeyLen = reader.readKeyIntoScratch();
                    if (reader.scratchEquals(fKeyLen, KEY_NAME)) {
                        if (fType == TAG_STRING) {
                            blockName = reader.readUtfCached();
                        } else {
                            blockName = "minecraft:air";
                            reader.skipPayload(fType, 3);
                        }
                    } else if (reader.scratchEquals(fKeyLen, KEY_PROPERTIES)) {
                        if (fType == TAG_COMPOUND) {
                            propCount = 0;
                            while (true) {
                                byte pType = reader.readByte();
                                if (pType == TAG_END) {
                                    break;
                                }
                                String pKey = reader.readUtfCached();
                                String pVal = readPropertyValueAsString(reader, pType);
                                // Upsert by key (matching CompoundTag + TreeMap semantics on duplicate keys).
                                int existing = -1;
                                for (int k = 0; k < propCount; k++) {
                                    if (propKeys[k].equals(pKey)) {
                                        existing = k;
                                        break;
                                    }
                                }
                                if (existing >= 0) {
                                    propVals[existing] = pVal;
                                } else {
                                    if (propCount == propKeys.length) {
                                        int next = propKeys.length << 1;
                                        propKeys = Arrays.copyOf(propKeys, next);
                                        propVals = Arrays.copyOf(propVals, next);
                                    }
                                    propKeys[propCount] = pKey;
                                    propVals[propCount] = pVal;
                                    propCount++;
                                }
                            }
                        } else {
                            propCount = 0;
                            reader.skipPayload(fType, 3);
                        }
                    } else {
                        reader.skipPayload(fType, 3);
                    }
                }
                out.add(formatBlockStateArrays(blockName, propKeys, propVals, propCount, sb));
            }
        } else if (elemType == TAG_STRING) {
            for (int i = 0; i < len; i++) {
                out.add(reader.readUtfCached());
            }
        } else {
            reader.skipListElements(elemType, len, 2);
            for (int i = 0; i < len; i++) {
                out.add("minecraft:air");
            }
        }
        return out;
    }

    private static String readPropertyValueAsString(FastNbtReader reader, byte pType) throws IOException {
        return switch (pType) {
            case TAG_STRING -> reader.readUtfCached();
            case TAG_BYTE -> Byte.toString(reader.readByte());
            case TAG_INT -> Integer.toString(reader.readInt());
            default -> reader.readPayload(pType, 4).toSnbt();
        };
    }

    /**
     * Parses an already-decoded StructureTemplate NBT root compound into a {@link SchematicSpec}.
     */
    public static SchematicSpec parseCompound(CompoundTag root, String name, String pathStr) throws IOException {
        if (root == null) {
            throw new IOException("NBT root compound is null");
        }

        List<String> palette = new ArrayList<>();
        int paletteCount = 1;
        if (root.contains("palette")) {
            readPaletteList(root.getList("palette"), palette);
        } else if (root.contains("palettes")) {
            ListTag palettes = root.getList("palettes");
            paletteCount = palettes != null ? palettes.size() : 0;
            if (palettes != null && palettes.size() > 0 && palettes.get(0) instanceof ListTag firstPalette) {
                readPaletteList(firstPalette, palette);
            }
        }

        int paletteSize = palette.size();
        boolean[] paletteIsAir = new boolean[paletteSize];
        boolean hasCreateBlock = false;
        for (int i = 0; i < paletteSize; i++) {
            String entry = palette.get(i);
            paletteIsAir[i] = SchematicData.isAir(entry);
            if (!hasCreateBlock && entry.startsWith("create:")) {
                hasCreateBlock = true;
            }
        }

        ListTag rawBlocks = root.getList("blocks");
        int rawBlockCount = rawBlocks != null ? rawBlocks.size() : 0;
        CompactBlockBuilder blocksBuilder = new CompactBlockBuilder(Math.min(Math.max(rawBlockCount, 16), 65_536));
        Map<String, String> blockEntities = null;
        StringBuilder snbtScratch = null;
        int skippedAir = 0;
        int maxX = -1;
        int maxY = -1;
        int maxZ = -1;

        if (rawBlocks != null) {
            List<NbtTag> rawList = rawBlocks.value();
            for (int i = 0; i < rawBlockCount; i++) {
                NbtTag elem = rawList.get(i);
                if (!(elem instanceof CompoundTag b)) {
                    continue;
                }
                ListTag pos = b.getList("pos");
                if (pos == null || pos.size() < 3) {
                    continue;
                }
                int x = pos.getInt(0, 0);
                int y = pos.getInt(1, 0);
                int z = pos.getInt(2, 0);
                int state = b.getInt("state", -1);
                if (state < 0 || state >= paletteSize) {
                    continue;
                }

                if (x > maxX) maxX = x;
                if (y > maxY) maxY = y;
                if (z > maxZ) maxZ = z;

                if (paletteIsAir[state]) {
                    skippedAir++;
                    continue;
                }

                blocksBuilder.add(x, y, z, state);
                CompoundTag nbt = b.getCompound("nbt");
                if (nbt != null) {
                    if (blockEntities == null) {
                        blockEntities = new LinkedHashMap<>();
                    }
                    if (snbtScratch == null) {
                        snbtScratch = new StringBuilder(128);
                    }
                    blockEntities.put(coordKey(x, y, z), toSnbtReuse(nbt, snbtScratch));
                }
            }
        }

        int sizeX = 0;
        int sizeY = 0;
        int sizeZ = 0;
        ListTag sizeTag = root.getList("size");
        if (sizeTag != null && sizeTag.size() >= 3) {
            sizeX = sizeTag.getInt(0, 0);
            sizeY = sizeTag.getInt(1, 0);
            sizeZ = sizeTag.getInt(2, 0);
        }
        if ((sizeX <= 0 || sizeY <= 0 || sizeZ <= 0) && maxX >= 0 && maxY >= 0 && maxZ >= 0) {
            sizeX = Math.max(sizeX, maxX + 1);
            sizeY = Math.max(sizeY, maxY + 1);
            sizeZ = Math.max(sizeZ, maxZ + 1);
        }

        JsonObject metadata = new JsonObject();
        if (root.contains("DataVersion")) {
            metadata.addProperty("dataVersion", root.getInt("DataVersion", 0));
        }
        boolean hasRailwaysDataVersion = root.contains("Railways_DataVersion");
        if (hasRailwaysDataVersion) {
            metadata.addProperty("railwaysDataVersion", root.getInt("Railways_DataVersion", 0));
        }
        String author = root.getString("author", null);
        if (author != null && !author.isEmpty()) {
            metadata.addProperty("author", author);
        }
        ListTag entities = root.getList("entities");
        metadata.addProperty("entityCount", entities != null ? entities.size() : 0);
        metadata.addProperty("rawBlockCount", rawBlockCount);
        if (skippedAir > 0) {
            metadata.addProperty("skippedAirBlocks", skippedAir);
        }
        if (paletteCount > 1) {
            metadata.addProperty("paletteCount", paletteCount);
        }
        metadata.addProperty("volume", (long) sizeX * sizeY * sizeZ);
        if (hasRailwaysDataVersion || hasCreateBlock) {
            metadata.addProperty("createSchematic", true);
        }

        return new SchematicSpec(
                name != null ? name : "",
                pathStr != null ? pathStr : "",
                "nbt",
                sizeX,
                sizeY,
                sizeZ,
                Collections.unmodifiableList(palette),
                blocksBuilder.build(),
                blockEntities != null ? Collections.unmodifiableMap(blockEntities) : Collections.emptyMap(),
                metadata
        );
    }

    /**
     * Reads a gzipped or uncompressed NBT file and returns the root compound tag.
     */
    public static CompoundTag readNbtFile(Path path) throws IOException {
        try (InputStream fis = Files.newInputStream(path)) {
            return readNbtStream(fis);
        }
    }

    /**
     * Reads a gzipped or uncompressed NBT byte array and returns the root compound tag.
     */
    public static CompoundTag readNbtBytes(byte[] data) throws IOException {
        if (data == null || data.length == 0) {
            throw new IOException("Empty NBT byte array");
        }
        try (FastNbtReader reader = FastNbtReader.fromBytes(data)) {
            return readRootCompound(reader);
        }
    }

    /**
     * Reads a gzipped or uncompressed NBT stream (auto-detects GZIP magic header {@code 1F 8B}).
     */
    public static CompoundTag readNbtStream(InputStream raw) throws IOException {
        try (FastNbtReader reader = FastNbtReader.fromStream(raw)) {
            return readRootCompound(reader);
        }
    }

    private static CompoundTag readRootCompound(FastNbtReader reader) throws IOException {
        byte rootType = reader.readByte();
        if (rootType != TAG_COMPOUND) {
            throw new IOException("Expected root TAG_Compound (10), got tag type " + rootType);
        }
        // Root compound always includes a UTF-8 name prefix (often empty).
        reader.skipString();
        return reader.readCompound(0);
    }

    /**
     * Formats a block state ID and optional properties compound into canonical sorted SNBT blockstate
     * syntax, e.g. {@code minecraft:hopper[facing=east,enabled=true]}.
     */
    public static String formatBlockState(String name, CompoundTag properties) {
        String id = (name == null || name.isBlank()) ? "minecraft:air" : name.trim();
        if (properties == null || properties.size() == 0) {
            return id;
        }
        Map<String, NbtTag> entries = properties.entries();
        int propSize = entries.size();
        if (propSize == 1) {
            Map.Entry<String, NbtTag> only = entries.entrySet().iterator().next();
            NbtTag val = only.getValue();
            if (val == null) {
                return id;
            }
            String vs = nbtPropertyValue(val);
            String k = only.getKey();
            StringBuilder sb = new StringBuilder(id.length() + k.length() + vs.length() + 3);
            return sb.append(id).append('[').append(k).append('=').append(vs).append(']').toString();
        }
        String[] keys = new String[propSize];
        String[] vals = new String[propSize];
        int count = 0;
        for (Map.Entry<String, NbtTag> e : entries.entrySet()) {
            NbtTag val = e.getValue();
            if (val != null) {
                keys[count] = e.getKey();
                vals[count] = nbtPropertyValue(val);
                count++;
            }
        }
        return formatBlockStateArrays(id, keys, vals, count, new StringBuilder(id.length() + count * 16 + 2));
    }

    private static String nbtPropertyValue(NbtTag val) {
        if (val instanceof StringTag s) {
            return s.value();
        } else if (val instanceof ByteTag b) {
            return Byte.toString(b.value());
        } else if (val instanceof IntTag iv) {
            return Integer.toString(iv.value());
        } else {
            return val.toSnbt();
        }
    }

    static String formatBlockStateArrays(
            String rawName, String[] keys, String[] vals, int count, StringBuilder sb) {
        String id = (rawName == null || rawName.isBlank()) ? "minecraft:air" : rawName.trim();
        if (count <= 0) {
            return id;
        }
        if (count == 1) {
            sb.setLength(0);
            sb.append(id).append('[').append(keys[0]).append('=').append(vals[0]).append(']');
            return sb.toString();
        }
        // Insertion sort pairs by key (natural lexicographic order matching TreeMap<String, String>).
        for (int i = 1; i < count; i++) {
            String k = keys[i];
            String v = vals[i];
            int j = i - 1;
            while (j >= 0 && keys[j].compareTo(k) > 0) {
                keys[j + 1] = keys[j];
                vals[j + 1] = vals[j];
                j--;
            }
            keys[j + 1] = k;
            vals[j + 1] = v;
        }
        sb.setLength(0);
        sb.append(id).append('[');
        for (int i = 0; i < count; i++) {
            if (i > 0) {
                sb.append(',');
            }
            sb.append(keys[i]).append('=').append(vals[i]);
        }
        sb.append(']');
        return sb.toString();
    }

    static boolean[] buildAirMask(List<String> palette) {
        int n = palette.size();
        boolean[] mask = new boolean[n];
        for (int i = 0; i < n; i++) {
            mask[i] = SchematicData.isAir(palette.get(i));
        }
        return mask;
    }

    static String coordKey(int x, int y, int z) {
        return x + "," + y + "," + z;
    }

    static String toSnbtReuse(NbtTag tag, StringBuilder sb) {
        sb.setLength(0);
        tag.appendSnbt(sb);
        return sb.toString();
    }

    private static void readPaletteList(ListTag paletteTag, List<String> out) {
        if (paletteTag == null) {
            return;
        }
        int n = paletteTag.size();
        for (int i = 0; i < n; i++) {
            NbtTag entry = paletteTag.get(i);
            if (entry instanceof CompoundTag ct) {
                String blockName = ct.getString("Name", "minecraft:air");
                CompoundTag props = ct.getCompound("Properties");
                out.add(formatBlockState(blockName, props));
            } else if (entry instanceof StringTag st) {
                out.add(st.value());
            } else {
                out.add("minecraft:air");
            }
        }
    }

    private static int checkLength(int len, String label) throws IOException {
        if (len < 0 || len > MAX_COLLECTION_LENGTH) {
            throw new IOException("Invalid " + label + " length: " + len);
        }
        return len;
    }

    static String quoteSnbtKey(String key) {
        if (key != null && !key.isEmpty() && isSimpleSnbtKey(key)) {
            return key;
        }
        return quoteSnbtString(key != null ? key : "");
    }

    static void appendQuotedSnbtKey(StringBuilder sb, String key) {
        if (key != null && !key.isEmpty() && isSimpleSnbtKey(key)) {
            sb.append(key);
        } else {
            appendQuotedSnbtString(sb, key != null ? key : "");
        }
    }

    private static boolean isSimpleSnbtKey(String key) {
        for (int i = 0; i < key.length(); i++) {
            char c = key.charAt(i);
            boolean ok = (c >= 'a' && c <= 'z')
                    || (c >= 'A' && c <= 'Z')
                    || (c >= '0' && c <= '9')
                    || c == '_' || c == '-' || c == '.' || c == '+';
            if (!ok) {
                return false;
            }
        }
        return true;
    }

    static String quoteSnbtString(String s) {
        StringBuilder sb = new StringBuilder(s.length() + 2);
        appendQuotedSnbtString(sb, s);
        return sb.toString();
    }

    static void appendQuotedSnbtString(StringBuilder sb, String s) {
        sb.append('"');
        int len = s.length();
        int chunkStart = 0;
        for (int i = 0; i < len; i++) {
            char c = s.charAt(i);
            String esc = switch (c) {
                case '\\' -> "\\\\";
                case '"' -> "\\\"";
                case '\n' -> "\\n";
                case '\r' -> "\\r";
                case '\t' -> "\\t";
                default -> null;
            };
            if (esc != null) {
                if (i > chunkStart) {
                    sb.append(s, chunkStart, i);
                }
                sb.append(esc);
                chunkStart = i + 1;
            }
        }
        if (chunkStart < len) {
            sb.append(s, chunkStart, len);
        }
        sb.append('"');
    }

    // -------------------------------------------------------------------------
    // Compact palette-indexed primitive block storage (4B/8B/16B per block)
    // -------------------------------------------------------------------------

    /**
     * Immutable {@link RandomAccess} list of {@link BlockEntry} backed by compact primitive arrays
     * instead of boxed {@code BlockEntry} object graphs:
     * <ul>
     *   <li>Mode {@code PACKED_INT} (4 B/block): 0..255 coords &amp; 0..255 palette index (89% smaller than {@code ArrayList<BlockEntry>}).</li>
     *   <li>Mode {@code PACKED_LONG} (8 B/block): signed 16-bit coords &amp; unsigned 16-bit palette index (78% smaller).</li>
     *   <li>Mode {@code WIDE_INT} (16 B/block): arbitrary 32-bit coords &amp; palette index (56% smaller).</li>
     * </ul>
     */
    public static final class CompactBlockList extends AbstractList<BlockEntry> implements RandomAccess {
        public static final CompactBlockList EMPTY = new CompactBlockList(0, null, null, null);

        private final int size;
        private final int[] packedInts;   // 4 bytes/block: x | (y<<8) | (z<<16) | (p<<24)
        private final long[] packedLongs; // 8 bytes/block: x16 | (y16<<16) | (z16<<32) | (p16<<48)
        private final int[] wideInts;     // 16 bytes/block: interleaved [x, y, z, p]

        CompactBlockList(int size, int[] packedInts, long[] packedLongs, int[] wideInts) {
            this.size = size;
            this.packedInts = packedInts;
            this.packedLongs = packedLongs;
            this.wideInts = wideInts;
        }

        @Override
        public int size() {
            return size;
        }

        @Override
        public boolean isEmpty() {
            return size == 0;
        }

        @Override
        public BlockEntry get(int index) {
            Objects.checkIndex(index, size);
            if (packedInts != null) {
                int v = packedInts[index];
                return new BlockEntry(v & 0xFF, (v >>> 8) & 0xFF, (v >>> 16) & 0xFF, v >>> 24);
            }
            if (packedLongs != null) {
                long v = packedLongs[index];
                return new BlockEntry((short) v, (short) (v >>> 16), (short) (v >>> 32), (int) (v >>> 48));
            }
            int base = index << 2;
            return new BlockEntry(wideInts[base], wideInts[base + 1], wideInts[base + 2], wideInts[base + 3]);
        }

        public int xAt(int index) {
            Objects.checkIndex(index, size);
            if (packedInts != null) {
                return packedInts[index] & 0xFF;
            }
            if (packedLongs != null) {
                return (short) packedLongs[index];
            }
            return wideInts[index << 2];
        }

        public int yAt(int index) {
            Objects.checkIndex(index, size);
            if (packedInts != null) {
                return (packedInts[index] >>> 8) & 0xFF;
            }
            if (packedLongs != null) {
                return (short) (packedLongs[index] >>> 16);
            }
            return wideInts[(index << 2) + 1];
        }

        public int zAt(int index) {
            Objects.checkIndex(index, size);
            if (packedInts != null) {
                return (packedInts[index] >>> 16) & 0xFF;
            }
            if (packedLongs != null) {
                return (short) (packedLongs[index] >>> 32);
            }
            return wideInts[(index << 2) + 2];
        }

        public int paletteIndexAt(int index) {
            Objects.checkIndex(index, size);
            if (packedInts != null) {
                return packedInts[index] >>> 24;
            }
            if (packedLongs != null) {
                return (int) (packedLongs[index] >>> 48);
            }
            return wideInts[(index << 2) + 3];
        }

        /**
         * Zero-boxing primitive histogram over palette indices {@code [0, paletteSize)}.
         */
        public int[] paletteHistogram(int paletteSize) {
            int[] counts = new int[Math.max(0, paletteSize)];
            if (size == 0 || paletteSize <= 0) {
                return counts;
            }
            if (packedInts != null) {
                int[] arr = packedInts;
                for (int i = 0; i < size; i++) {
                    int p = arr[i] >>> 24;
                    if (p < paletteSize) {
                        counts[p]++;
                    }
                }
            } else if (packedLongs != null) {
                long[] arr = packedLongs;
                for (int i = 0; i < size; i++) {
                    int p = (int) (arr[i] >>> 48);
                    if (p < paletteSize) {
                        counts[p]++;
                    }
                }
            } else {
                int[] arr = wideInts;
                for (int i = 0, limit = size << 2; i < limit; i += 4) {
                    int p = arr[i + 3];
                    if (p >= 0 && p < paletteSize) {
                        counts[p]++;
                    }
                }
            }
            return counts;
        }

        /** Bytes per stored block in the primitive backing array (0 when empty, else 4, 8, or 16). */
        public int storageBytesPerBlock() {
            if (size == 0) return 0;
            if (packedInts != null) return 4;
            if (packedLongs != null) return 8;
            return 16;
        }

        /** Exact backing array memory footprint in bytes (excluding fixed 32-byte wrapper header). */
        public long estimatedMemoryBytes() {
            if (packedInts != null) return (long) packedInts.length * 4L;
            if (packedLongs != null) return (long) packedLongs.length * 8L;
            if (wideInts != null) return (long) wideInts.length * 4L;
            return 0L;
        }

        @Override
        public void forEach(Consumer<? super BlockEntry> action) {
            Objects.requireNonNull(action);
            if (packedInts != null) {
                int[] arr = packedInts;
                for (int i = 0; i < size; i++) {
                    int v = arr[i];
                    action.accept(new BlockEntry(v & 0xFF, (v >>> 8) & 0xFF, (v >>> 16) & 0xFF, v >>> 24));
                }
            } else if (packedLongs != null) {
                long[] arr = packedLongs;
                for (int i = 0; i < size; i++) {
                    long v = arr[i];
                    action.accept(new BlockEntry((short) v, (short) (v >>> 16), (short) (v >>> 32), (int) (v >>> 48)));
                }
            } else if (wideInts != null) {
                int[] arr = wideInts;
                for (int i = 0, limit = size << 2; i < limit; i += 4) {
                    action.accept(new BlockEntry(arr[i], arr[i + 1], arr[i + 2], arr[i + 3]));
                }
            }
        }

        @Override
        public Iterator<BlockEntry> iterator() {
            return new Iterator<>() {
                private int cursor;

                @Override
                public boolean hasNext() {
                    return cursor < size;
                }

                @Override
                public BlockEntry next() {
                    int i = cursor;
                    if (i >= size) {
                        throw new NoSuchElementException();
                    }
                    cursor = i + 1;
                    return get(i);
                }
            };
        }

        @Override
        public boolean equals(Object o) {
            if (o == this) {
                return true;
            }
            if (o instanceof CompactBlockList other) {
                if (this.size != other.size) {
                    return false;
                }
                if (this.size == 0) {
                    return true;
                }
                if (this.packedInts != null && other.packedInts != null) {
                    return Arrays.equals(this.packedInts, 0, this.size, other.packedInts, 0, other.size);
                }
                if (this.packedLongs != null && other.packedLongs != null) {
                    return Arrays.equals(this.packedLongs, 0, this.size, other.packedLongs, 0, other.size);
                }
                if (this.wideInts != null && other.wideInts != null) {
                    return Arrays.equals(this.wideInts, 0, this.size << 2, other.wideInts, 0, other.size << 2);
                }
                for (int i = 0; i < size; i++) {
                    if (xAt(i) != other.xAt(i) || yAt(i) != other.yAt(i)
                            || zAt(i) != other.zAt(i) || paletteIndexAt(i) != other.paletteIndexAt(i)) {
                        return false;
                    }
                }
                return true;
            }
            return super.equals(o);
        }
    }

    /**
     * Growable primitive accumulator that starts in 4-byte {@code int[]} mode and widens seamlessly
     * to 8-byte {@code long[]} or 16-byte {@code int[4*n]} only when coordinates/palette indices require it.
     */
    static final class CompactBlockBuilder {
        private static final int MODE_INT = 0;
        private static final int MODE_LONG = 1;
        private static final int MODE_WIDE = 2;

        private int mode = MODE_INT;
        private int size;
        private int[] intBuf;
        private long[] longBuf;
        private int[] wideBuf;

        CompactBlockBuilder(int initialCapacity) {
            int cap = Math.max(16, initialCapacity);
            this.intBuf = new int[cap];
        }

        int size() {
            return size;
        }

        void add(int x, int y, int z, int paletteIndex) {
            int m = mode;
            if (m == MODE_INT) {
                if (((x | y | z | paletteIndex) & ~0xFF) == 0) {
                    int[] b = intBuf;
                    if (size == b.length) {
                        b = Arrays.copyOf(b, growCapacity(b.length));
                        intBuf = b;
                    }
                    b[size++] = x | (y << 8) | (z << 16) | (paletteIndex << 24);
                    return;
                }
                if (fitsPackedLong(x, y, z, paletteIndex)) {
                    promoteIntToLong();
                } else {
                    promoteIntToWide();
                }
                m = mode;
            }
            if (m == MODE_LONG) {
                if (fitsPackedLong(x, y, z, paletteIndex)) {
                    long[] b = longBuf;
                    if (size == b.length) {
                        b = Arrays.copyOf(b, growCapacity(b.length));
                        longBuf = b;
                    }
                    b[size++] = packLong(x, y, z, paletteIndex);
                    return;
                }
                promoteLongToWide();
            }
            int[] w = wideBuf;
            int needed = (size + 1) << 2;
            if (needed > w.length) {
                w = Arrays.copyOf(w, growCapacity(size) << 2);
                wideBuf = w;
            }
            int base = size << 2;
            w[base] = x;
            w[base + 1] = y;
            w[base + 2] = z;
            w[base + 3] = paletteIndex;
            size++;
        }

        /**
         * In-place filter used when NBT {@code blocks} precedes {@code palette}. Filters out invalid
         * states and air blocks directly on the primitive backing array, updates {@code maxOut}, and
         * resolves deferred block entities only for retained non-air blocks.
         */
        int filterInPlace(
                int paletteSize,
                boolean[] paletteIsAir,
                int[] maxOut,
                int[] beRawIndices,
                String[] beSnbt,
                int beCount,
                Map<String, String> outBlockEntities
        ) {
            int skippedAir = 0;
            int maxX = -1;
            int maxY = -1;
            int maxZ = -1;
            int write = 0;
            int beCursor = 0;

            if (mode == MODE_INT) {
                int[] b = intBuf;
                for (int i = 0; i < size; i++) {
                    int v = b[i];
                    int x = v & 0xFF;
                    int y = (v >>> 8) & 0xFF;
                    int z = (v >>> 16) & 0xFF;
                    int state = v >>> 24;
                    String snbt = null;
                    if (beCursor < beCount && beRawIndices[beCursor] == i) {
                        snbt = beSnbt[beCursor++];
                    }
                    if (state < 0 || state >= paletteSize) {
                        continue;
                    }
                    if (x > maxX) maxX = x;
                    if (y > maxY) maxY = y;
                    if (z > maxZ) maxZ = z;
                    if (paletteIsAir[state]) {
                        skippedAir++;
                        continue;
                    }
                    b[write++] = v;
                    if (snbt != null && outBlockEntities != null) {
                        outBlockEntities.put(coordKey(x, y, z), snbt);
                    }
                }
            } else if (mode == MODE_LONG) {
                long[] b = longBuf;
                for (int i = 0; i < size; i++) {
                    long v = b[i];
                    int x = (short) v;
                    int y = (short) (v >>> 16);
                    int z = (short) (v >>> 32);
                    int state = (int) (v >>> 48);
                    String snbt = null;
                    if (beCursor < beCount && beRawIndices[beCursor] == i) {
                        snbt = beSnbt[beCursor++];
                    }
                    if (state < 0 || state >= paletteSize) {
                        continue;
                    }
                    if (x > maxX) maxX = x;
                    if (y > maxY) maxY = y;
                    if (z > maxZ) maxZ = z;
                    if (paletteIsAir[state]) {
                        skippedAir++;
                        continue;
                    }
                    b[write++] = v;
                    if (snbt != null && outBlockEntities != null) {
                        outBlockEntities.put(coordKey(x, y, z), snbt);
                    }
                }
            } else {
                int[] w = wideBuf;
                for (int i = 0; i < size; i++) {
                    int base = i << 2;
                    int x = w[base];
                    int y = w[base + 1];
                    int z = w[base + 2];
                    int state = w[base + 3];
                    String snbt = null;
                    if (beCursor < beCount && beRawIndices[beCursor] == i) {
                        snbt = beSnbt[beCursor++];
                    }
                    if (state < 0 || state >= paletteSize) {
                        continue;
                    }
                    if (x > maxX) maxX = x;
                    if (y > maxY) maxY = y;
                    if (z > maxZ) maxZ = z;
                    if (paletteIsAir[state]) {
                        skippedAir++;
                        continue;
                    }
                    int dst = write << 2;
                    if (dst != base) {
                        w[dst] = x;
                        w[dst + 1] = y;
                        w[dst + 2] = z;
                        w[dst + 3] = state;
                    }
                    write++;
                    if (snbt != null && outBlockEntities != null) {
                        outBlockEntities.put(coordKey(x, y, z), snbt);
                    }
                }
            }
            size = write;
            maxOut[0] = maxX;
            maxOut[1] = maxY;
            maxOut[2] = maxZ;
            return skippedAir;
        }

        CompactBlockList build() {
            if (size == 0) {
                return CompactBlockList.EMPTY;
            }
            if (mode == MODE_INT) {
                int[] trimmed = (intBuf.length == size) ? intBuf : Arrays.copyOf(intBuf, size);
                return new CompactBlockList(size, trimmed, null, null);
            }
            if (mode == MODE_LONG) {
                long[] trimmed = (longBuf.length == size) ? longBuf : Arrays.copyOf(longBuf, size);
                return new CompactBlockList(size, null, trimmed, null);
            }
            int needed = size << 2;
            int[] trimmed = (wideBuf.length == needed) ? wideBuf : Arrays.copyOf(wideBuf, needed);
            return new CompactBlockList(size, null, null, trimmed);
        }

        private static boolean fitsPackedLong(int x, int y, int z, int paletteIndex) {
            return ((x << 16) >> 16) == x
                    && ((y << 16) >> 16) == y
                    && ((z << 16) >> 16) == z
                    && (paletteIndex & ~0xFFFF) == 0;
        }

        private static long packLong(int x, int y, int z, int paletteIndex) {
            return ((long) (x & 0xFFFF))
                    | (((long) (y & 0xFFFF)) << 16)
                    | (((long) (z & 0xFFFF)) << 32)
                    | (((long) (paletteIndex & 0xFFFF)) << 48);
        }

        private static int growCapacity(int cur) {
            int next = cur + (cur >>> 1) + 16;
            return next > cur ? next : Integer.MAX_VALUE - 8;
        }

        private void promoteIntToLong() {
            int cap = Math.max(intBuf.length, size + 1);
            long[] next = new long[cap];
            int[] src = intBuf;
            for (int i = 0; i < size; i++) {
                int v = src[i];
                next[i] = packLong(v & 0xFF, (v >>> 8) & 0xFF, (v >>> 16) & 0xFF, v >>> 24);
            }
            longBuf = next;
            intBuf = null;
            mode = MODE_LONG;
        }

        private void promoteIntToWide() {
            int cap = Math.max(intBuf.length, size + 1);
            int[] next = new int[cap << 2];
            int[] src = intBuf;
            for (int i = 0; i < size; i++) {
                int v = src[i];
                int base = i << 2;
                next[base] = v & 0xFF;
                next[base + 1] = (v >>> 8) & 0xFF;
                next[base + 2] = (v >>> 16) & 0xFF;
                next[base + 3] = v >>> 24;
            }
            wideBuf = next;
            intBuf = null;
            mode = MODE_WIDE;
        }

        private void promoteLongToWide() {
            int cap = Math.max(longBuf.length, size + 1);
            int[] next = new int[cap << 2];
            long[] src = longBuf;
            for (int i = 0; i < size; i++) {
                long v = src[i];
                int base = i << 2;
                next[base] = (short) v;
                next[base + 1] = (short) (v >>> 16);
                next[base + 2] = (short) (v >>> 32);
                next[base + 3] = (int) (v >>> 48);
            }
            wideBuf = next;
            longBuf = null;
            mode = MODE_WIDE;
        }
    }

    // -------------------------------------------------------------------------
    // High-throughput unsynchronized binary NBT reader
    // -------------------------------------------------------------------------

    private static final class PrebufferedInputStream extends InputStream {
        private final byte[] prefix;
        private int prefixPos;
        private final int prefixLimit;
        private final InputStream tail;

        PrebufferedInputStream(byte[] prefix, int prefixLimit, InputStream tail) {
            this.prefix = prefix;
            this.prefixLimit = prefixLimit;
            this.tail = tail;
        }

        @Override
        public int read() throws IOException {
            if (prefixPos < prefixLimit) {
                return prefix[prefixPos++] & 0xFF;
            }
            return tail.read();
        }

        @Override
        public int read(byte[] b, int off, int len) throws IOException {
            if (len == 0) {
                return 0;
            }
            if (prefixPos < prefixLimit) {
                int n = Math.min(len, prefixLimit - prefixPos);
                System.arraycopy(prefix, prefixPos, b, off, n);
                prefixPos += n;
                return n;
            }
            return tail.read(b, off, len);
        }

        @Override
        public void close() throws IOException {
            tail.close();
        }
    }

    private static final class FastNbtReader implements Closeable {
        private final InputStream in;
        private final byte[] buf;
        private int pos;
        private int limit;

        private byte[] keyScratch = new byte[64];
        private char[] utfChars;
        private final String[] stringCache = new String[256];

        private FastNbtReader(InputStream in, byte[] buf, int pos, int limit) {
            this.in = in;
            this.buf = buf;
            this.pos = pos;
            this.limit = limit;
        }

        static FastNbtReader fromBytes(byte[] data) throws IOException {
            if (data.length < 2) {
                throw new EOFException("Truncated NBT header");
            }
            if ((data[0] & 0xFF) == 0x1F && (data[1] & 0xFF) == 0x8B) {
                InputStream gz = new GZIPInputStream(new ByteArrayInputStream(data), GZIP_BUFFER_SIZE);
                return new FastNbtReader(gz, new byte[IO_BUFFER_SIZE], 0, 0);
            }
            return new FastNbtReader(null, data, 0, data.length);
        }

        static FastNbtReader fromStream(InputStream raw) throws IOException {
            byte[] initial = new byte[IO_BUFFER_SIZE];
            int filled = 0;
            while (filled < 2) {
                int n = raw.read(initial, filled, initial.length - filled);
                if (n < 0) {
                    throw new EOFException("Truncated NBT header");
                }
                filled += n;
            }
            if ((initial[0] & 0xFF) == 0x1F && (initial[1] & 0xFF) == 0x8B) {
                InputStream pre = new PrebufferedInputStream(initial, filled, raw);
                InputStream gz = new GZIPInputStream(pre, GZIP_BUFFER_SIZE);
                return new FastNbtReader(gz, new byte[IO_BUFFER_SIZE], 0, 0);
            }
            return new FastNbtReader(raw, initial, 0, filled);
        }

        @Override
        public void close() throws IOException {
            if (in != null) {
                in.close();
            }
        }

        private void ensureBytes(int needed) throws IOException {
            int rem = limit - pos;
            if (rem >= needed) {
                return;
            }
            if (in == null) {
                throw new EOFException("Unexpected end of NBT data");
            }
            if (rem > 0) {
                System.arraycopy(buf, pos, buf, 0, rem);
            }
            pos = 0;
            limit = rem;
            while (limit < needed) {
                int n = in.read(buf, limit, buf.length - limit);
                if (n < 0) {
                    throw new EOFException("Unexpected end of NBT stream");
                }
                limit += n;
            }
        }

        byte readByte() throws IOException {
            if (pos >= limit) {
                ensureBytes(1);
            }
            return buf[pos++];
        }

        short readShort() throws IOException {
            if (limit - pos < 2) {
                ensureBytes(2);
            }
            int p = pos;
            pos = p + 2;
            return (short) SHORT_BE.get(buf, p);
        }

        int readUnsignedShort() throws IOException {
            return readShort() & 0xFFFF;
        }

        int readInt() throws IOException {
            if (limit - pos < 4) {
                ensureBytes(4);
            }
            int p = pos;
            pos = p + 4;
            return (int) INT_BE.get(buf, p);
        }

        long readLong() throws IOException {
            if (limit - pos < 8) {
                ensureBytes(8);
            }
            int p = pos;
            pos = p + 8;
            return (long) LONG_BE.get(buf, p);
        }

        float readFloat() throws IOException {
            return Float.intBitsToFloat(readInt());
        }

        double readDouble() throws IOException {
            return Double.longBitsToDouble(readLong());
        }

        void readFully(byte[] dst, int off, int len) throws IOException {
            int remaining = len;
            int outPos = off;
            while (remaining > 0) {
                int avail = limit - pos;
                if (avail > 0) {
                    int take = Math.min(avail, remaining);
                    System.arraycopy(buf, pos, dst, outPos, take);
                    pos += take;
                    outPos += take;
                    remaining -= take;
                } else {
                    if (in == null) {
                        throw new EOFException("Unexpected end of NBT byte array");
                    }
                    if (remaining >= buf.length) {
                        int n = in.read(dst, outPos, remaining);
                        if (n < 0) {
                            throw new EOFException("Unexpected end of NBT byte array");
                        }
                        outPos += n;
                        remaining -= n;
                    } else {
                        int n = in.read(buf, 0, buf.length);
                        if (n < 0) {
                            throw new EOFException("Unexpected end of NBT byte array");
                        }
                        pos = 0;
                        limit = n;
                    }
                }
            }
        }

        void skipBytes(long count) throws IOException {
            long remaining = count;
            while (remaining > 0) {
                int avail = limit - pos;
                if (avail > 0) {
                    long take = Math.min(avail, remaining);
                    pos += (int) take;
                    remaining -= take;
                } else {
                    if (in == null) {
                        throw new EOFException("Unexpected end of NBT stream while skipping");
                    }
                    int n = in.read(buf, 0, buf.length);
                    if (n < 0) {
                        throw new EOFException("Unexpected end of NBT stream while skipping");
                    }
                    pos = 0;
                    limit = n;
                }
            }
        }

        void skipString() throws IOException {
            int utflen = readUnsignedShort();
            if (utflen > 0) {
                skipBytes(utflen);
            }
        }

        int readKeyIntoScratch() throws IOException {
            int utflen = readUnsignedShort();
            if (utflen > keyScratch.length) {
                keyScratch = new byte[Math.max(utflen, keyScratch.length << 1)];
            }
            if (utflen > 0) {
                readFully(keyScratch, 0, utflen);
            }
            return utflen;
        }

        boolean scratchEquals(int len, byte[] expected) {
            if (len != expected.length) {
                return false;
            }
            return Arrays.equals(keyScratch, 0, len, expected, 0, len);
        }

        String readUtf() throws IOException {
            int utflen = readUnsignedShort();
            if (utflen == 0) {
                return "";
            }
            if (utflen <= buf.length) {
                if (limit - pos < utflen) {
                    ensureBytes(utflen);
                }
                int start = pos;
                pos += utflen;
                return decodeModifiedUtf8(buf, start, utflen, false);
            }
            byte[] tmp = new byte[utflen];
            readFully(tmp, 0, utflen);
            return decodeModifiedUtf8(tmp, 0, utflen, false);
        }

        String readUtfCached() throws IOException {
            int utflen = readUnsignedShort();
            if (utflen == 0) {
                return "";
            }
            if (utflen <= buf.length) {
                if (limit - pos < utflen) {
                    ensureBytes(utflen);
                }
                int start = pos;
                pos += utflen;
                return decodeModifiedUtf8(buf, start, utflen, utflen <= 96);
            }
            byte[] tmp = new byte[utflen];
            readFully(tmp, 0, utflen);
            return decodeModifiedUtf8(tmp, 0, utflen, false);
        }

        private String decodeModifiedUtf8(byte[] data, int off, int len, boolean useCache) throws IOException {
            // Fast ASCII scan + optional hash for direct-mapped string cache.
            int end = off + len;
            int hash = len;
            boolean ascii = true;
            for (int i = off; i < end; i++) {
                byte b = data[i];
                if (b < 0) {
                    ascii = false;
                    break;
                }
                hash = hash * 31 + b;
            }
            if (ascii) {
                if (useCache) {
                    int slot = (hash ^ (hash >>> 8)) & 0xFF;
                    String cached = stringCache[slot];
                    if (cached != null && cached.length() == len && equalsAscii(cached, data, off, len)) {
                        return cached;
                    }
                    String fresh = new String(data, off, len, StandardCharsets.ISO_8859_1);
                    stringCache[slot] = fresh;
                    return fresh;
                }
                return new String(data, off, len, StandardCharsets.ISO_8859_1);
            }

            // Full Modified UTF-8 decode matching DataInputStream.readUTF().
            char[] chars = (utfChars != null && utfChars.length >= len) ? utfChars : (utfChars = new char[Math.max(len, 128)]);
            int charCount = 0;
            int i = off;
            while (i < end) {
                int c = data[i] & 0xFF;
                if (c < 0x80) {
                    i++;
                    chars[charCount++] = (char) c;
                } else {
                    int top = c >> 4;
                    if (top == 12 || top == 13) {
                        i += 2;
                        if (i > end) {
                            throw new UTFDataFormatException("malformed input: partial character at end");
                        }
                        int c2 = data[i - 1];
                        if ((c2 & 0xC0) != 0x80) {
                            throw new UTFDataFormatException("malformed input around byte " + (i - off));
                        }
                        chars[charCount++] = (char) (((c & 0x1F) << 6) | (c2 & 0x3F));
                    } else if (top == 14) {
                        i += 3;
                        if (i > end) {
                            throw new UTFDataFormatException("malformed input: partial character at end");
                        }
                        int c2 = data[i - 2];
                        int c3 = data[i - 1];
                        if (((c2 & 0xC0) != 0x80) || ((c3 & 0xC0) != 0x80)) {
                            throw new UTFDataFormatException("malformed input around byte " + (i - off - 1));
                        }
                        chars[charCount++] = (char) (((c & 0x0F) << 12) | ((c2 & 0x3F) << 6) | (c3 & 0x3F));
                    } else {
                        throw new UTFDataFormatException("malformed input around byte " + (i - off));
                    }
                }
            }
            return new String(chars, 0, charCount);
        }

        private static boolean equalsAscii(String s, byte[] data, int off, int len) {
            for (int i = 0; i < len; i++) {
                if (s.charAt(i) != (data[off + i] & 0xFF)) {
                    return false;
                }
            }
            return true;
        }

        int readIntCoerced(byte type, int fallback, int depth) throws IOException {
            return switch (type) {
                case TAG_INT -> readInt();
                case TAG_SHORT -> readShort();
                case TAG_BYTE -> readByte();
                case TAG_LONG -> (int) readLong();
                default -> {
                    skipPayload(type, depth);
                    yield fallback;
                }
            };
        }

        int[] readIntArray(int len) throws IOException {
            int[] arr = new int[len];
            int i = 0;
            while (i < len) {
                int availInts = (limit - pos) >>> 2;
                if (availInts > 0) {
                    int take = Math.min(availInts, len - i);
                    int p = pos;
                    for (int k = 0; k < take; k++, p += 4) {
                        arr[i + k] = (int) INT_BE.get(buf, p);
                    }
                    pos = p;
                    i += take;
                } else {
                    arr[i++] = readInt();
                }
            }
            return arr;
        }

        long[] readLongArray(int len) throws IOException {
            long[] arr = new long[len];
            int i = 0;
            while (i < len) {
                int availLongs = (limit - pos) >>> 3;
                if (availLongs > 0) {
                    int take = Math.min(availLongs, len - i);
                    int p = pos;
                    for (int k = 0; k < take; k++, p += 8) {
                        arr[i + k] = (long) LONG_BE.get(buf, p);
                    }
                    pos = p;
                    i += take;
                } else {
                    arr[i++] = readLong();
                }
            }
            return arr;
        }

        void skipListElements(byte elemType, int len, int depth) throws IOException {
            if (len <= 0) {
                return;
            }
            switch (elemType) {
                case TAG_BYTE -> skipBytes(len);
                case TAG_SHORT -> skipBytes((long) len * 2L);
                case TAG_INT, TAG_FLOAT -> skipBytes((long) len * 4L);
                case TAG_LONG, TAG_DOUBLE -> skipBytes((long) len * 8L);
                default -> {
                    for (int i = 0; i < len; i++) {
                        skipPayload(elemType, depth);
                    }
                }
            }
        }

        void skipPayload(byte type, int depth) throws IOException {
            if (depth > MAX_DEPTH) {
                throw new IOException("NBT nesting depth exceeded " + MAX_DEPTH);
            }
            switch (type) {
                case TAG_BYTE -> skipBytes(1);
                case TAG_SHORT -> skipBytes(2);
                case TAG_INT, TAG_FLOAT -> skipBytes(4);
                case TAG_LONG, TAG_DOUBLE -> skipBytes(8);
                case TAG_BYTE_ARRAY -> {
                    int len = checkLength(readInt(), "TAG_Byte_Array");
                    skipBytes(len);
                }
                case TAG_STRING -> skipString();
                case TAG_LIST -> {
                    byte elemType = readByte();
                    int len = checkLength(readInt(), "TAG_List");
                    if (elemType == TAG_END && len > 0) {
                        throw new IOException("Non-empty TAG_List with element type TAG_End");
                    }
                    skipListElements(elemType, len, depth + 1);
                }
                case TAG_COMPOUND -> {
                    int nextDepth = depth + 1;
                    if (nextDepth > MAX_DEPTH) {
                        throw new IOException("NBT nesting depth exceeded " + MAX_DEPTH);
                    }
                    while (true) {
                        byte tagType = readByte();
                        if (tagType == TAG_END) {
                            break;
                        }
                        skipString();
                        skipPayload(tagType, nextDepth);
                    }
                }
                case TAG_INT_ARRAY -> {
                    int len = checkLength(readInt(), "TAG_Int_Array");
                    skipBytes((long) len * 4L);
                }
                case TAG_LONG_ARRAY -> {
                    int len = checkLength(readInt(), "TAG_Long_Array");
                    skipBytes((long) len * 8L);
                }
                default -> throw new IOException("Unknown NBT tag type: " + type);
            }
        }

        NbtTag readPayload(byte type, int depth) throws IOException {
            if (depth > MAX_DEPTH) {
                throw new IOException("NBT nesting depth exceeded " + MAX_DEPTH);
            }
            return switch (type) {
                case TAG_BYTE -> BYTE_TAG_CACHE[readByte() + 128];
                case TAG_SHORT -> new ShortTag(readShort());
                case TAG_INT -> {
                    int v = readInt();
                    yield (v >= INT_CACHE_MIN && v <= INT_CACHE_MAX)
                            ? INT_TAG_CACHE[v - INT_CACHE_MIN]
                            : new IntTag(v);
                }
                case TAG_LONG -> new LongTag(readLong());
                case TAG_FLOAT -> new FloatTag(readFloat());
                case TAG_DOUBLE -> new DoubleTag(readDouble());
                case TAG_BYTE_ARRAY -> {
                    int len = checkLength(readInt(), "TAG_Byte_Array");
                    byte[] arr = new byte[len];
                    readFully(arr, 0, len);
                    yield new ByteArrayTag(arr);
                }
                case TAG_STRING -> new StringTag(readUtfCached());
                case TAG_LIST -> readList(depth + 1);
                case TAG_COMPOUND -> readCompound(depth + 1);
                case TAG_INT_ARRAY -> {
                    int len = checkLength(readInt(), "TAG_Int_Array");
                    yield new IntArrayTag(readIntArray(len));
                }
                case TAG_LONG_ARRAY -> {
                    int len = checkLength(readInt(), "TAG_Long_Array");
                    yield new LongArrayTag(readLongArray(len));
                }
                default -> throw new IOException("Unknown NBT tag type: " + type);
            };
        }

        ListTag readList(int depth) throws IOException {
            byte elemType = readByte();
            int len = checkLength(readInt(), "TAG_List");
            if (elemType == TAG_END && len > 0) {
                throw new IOException("Non-empty TAG_List with element type TAG_End");
            }
            if (len == 0) {
                return new ListTag(elemType, Collections.emptyList());
            }
            List<NbtTag> values = new ArrayList<>(Math.min(len, 4096));
            for (int i = 0; i < len; i++) {
                values.add(readPayload(elemType, depth));
            }
            return new ListTag(elemType, Collections.unmodifiableList(values));
        }

        CompoundTag readCompound(int depth) throws IOException {
            if (depth > MAX_DEPTH) {
                throw new IOException("NBT nesting depth exceeded " + MAX_DEPTH);
            }
            OwnedLinkedMap map = new OwnedLinkedMap();
            while (true) {
                byte tagType = readByte();
                if (tagType == TAG_END) {
                    break;
                }
                String key = readUtfCached();
                NbtTag val = readPayload(tagType, depth);
                map.put(key, val);
            }
            return new CompoundTag(map);
        }
    }

    /**
     * Package-private marker map so {@link CompoundTag}'s canonical constructor skips a redundant
     * defensive {@link LinkedHashMap} copy for internally constructed maps while preserving defensive
     * copying for all external callers.
     */
    static final class OwnedLinkedMap extends LinkedHashMap<String, NbtTag> {
        OwnedLinkedMap() {
            super(8);
        }

        OwnedLinkedMap(int initialCapacity) {
            super(initialCapacity);
        }
    }

    /**
     * Pure-Java immutable NBT tag hierarchy with single-buffer SNBT serialization.
     */
    public sealed interface NbtTag permits ByteTag, ShortTag, IntTag, LongTag, FloatTag, DoubleTag,
            ByteArrayTag, StringTag, ListTag, CompoundTag, IntArrayTag, LongArrayTag {
        String toSnbt();

        default void appendSnbt(StringBuilder sb) {
            sb.append(toSnbt());
        }
    }

    public record ByteTag(byte value) implements NbtTag {
        @Override
        public String toSnbt() {
            return value + "b";
        }

        @Override
        public void appendSnbt(StringBuilder sb) {
            sb.append(value).append('b');
        }
    }

    public record ShortTag(short value) implements NbtTag {
        @Override
        public String toSnbt() {
            return value + "s";
        }

        @Override
        public void appendSnbt(StringBuilder sb) {
            sb.append(value).append('s');
        }
    }

    public record IntTag(int value) implements NbtTag {
        @Override
        public String toSnbt() {
            return Integer.toString(value);
        }

        @Override
        public void appendSnbt(StringBuilder sb) {
            sb.append(value);
        }
    }

    public record LongTag(long value) implements NbtTag {
        @Override
        public String toSnbt() {
            return value + "L";
        }

        @Override
        public void appendSnbt(StringBuilder sb) {
            sb.append(value).append('L');
        }
    }

    public record FloatTag(float value) implements NbtTag {
        @Override
        public String toSnbt() {
            return Float.isFinite(value) ? (value + "f") : quoteSnbtString(Float.toString(value));
        }

        @Override
        public void appendSnbt(StringBuilder sb) {
            if (Float.isFinite(value)) {
                sb.append(value).append('f');
            } else {
                appendQuotedSnbtString(sb, Float.toString(value));
            }
        }
    }

    public record DoubleTag(double value) implements NbtTag {
        @Override
        public String toSnbt() {
            return Double.isFinite(value) ? (value + "d") : quoteSnbtString(Double.toString(value));
        }

        @Override
        public void appendSnbt(StringBuilder sb) {
            if (Double.isFinite(value)) {
                sb.append(value).append('d');
            } else {
                appendQuotedSnbtString(sb, Double.toString(value));
            }
        }
    }

    public record ByteArrayTag(byte[] value) implements NbtTag {
        @Override
        public String toSnbt() {
            StringBuilder sb = new StringBuilder(value.length * 4 + 4);
            appendSnbt(sb);
            return sb.toString();
        }

        @Override
        public void appendSnbt(StringBuilder sb) {
            sb.append("[B;");
            for (int i = 0; i < value.length; i++) {
                if (i > 0) sb.append(',');
                sb.append(value[i]).append('b');
            }
            sb.append(']');
        }
    }

    public record StringTag(String value) implements NbtTag {
        @Override
        public String toSnbt() {
            return quoteSnbtString(value != null ? value : "");
        }

        @Override
        public void appendSnbt(StringBuilder sb) {
            appendQuotedSnbtString(sb, value != null ? value : "");
        }
    }

    public record ListTag(byte elementType, List<NbtTag> value) implements NbtTag {
        public int size() {
            return value.size();
        }

        public NbtTag get(int index) {
            return value.get(index);
        }

        public CompoundTag getCompound(int index) {
            return (index >= 0 && index < value.size() && value.get(index) instanceof CompoundTag ct) ? ct : null;
        }

        public int getInt(int index, int fallback) {
            if (index < 0 || index >= value.size()) {
                return fallback;
            }
            return switch (value.get(index)) {
                case IntTag t -> t.value();
                case ShortTag t -> t.value();
                case ByteTag t -> t.value();
                case LongTag t -> (int) t.value();
                default -> fallback;
            };
        }

        @Override
        public String toSnbt() {
            StringBuilder sb = new StringBuilder(value.size() * 8 + 2);
            appendSnbt(sb);
            return sb.toString();
        }

        @Override
        public void appendSnbt(StringBuilder sb) {
            sb.append('[');
            for (int i = 0; i < value.size(); i++) {
                if (i > 0) sb.append(',');
                value.get(i).appendSnbt(sb);
            }
            sb.append(']');
        }
    }

    public record CompoundTag(Map<String, NbtTag> entries) implements NbtTag {
        public CompoundTag(Map<String, NbtTag> entries) {
            if (entries instanceof OwnedLinkedMap) {
                this.entries = Collections.unmodifiableMap(entries);
            } else {
                this.entries = Collections.unmodifiableMap(new LinkedHashMap<>(entries));
            }
        }

        public boolean contains(String key) {
            return entries.containsKey(key);
        }

        public Set<String> keys() {
            return entries.keySet();
        }

        public int size() {
            return entries.size();
        }

        public NbtTag get(String key) {
            return entries.get(key);
        }

        public CompoundTag getCompound(String key) {
            return entries.get(key) instanceof CompoundTag ct ? ct : null;
        }

        public ListTag getList(String key) {
            return entries.get(key) instanceof ListTag lt ? lt : null;
        }

        public String getString(String key, String fallback) {
            return entries.get(key) instanceof StringTag st ? st.value() : fallback;
        }

        public int getInt(String key, int fallback) {
            NbtTag tag = entries.get(key);
            if (tag == null) {
                return fallback;
            }
            return switch (tag) {
                case IntTag t -> t.value();
                case ShortTag t -> t.value();
                case ByteTag t -> t.value();
                case LongTag t -> (int) t.value();
                default -> fallback;
            };
        }

        public byte[] getByteArray(String key) {
            return entries.get(key) instanceof ByteArrayTag bt ? bt.value() : null;
        }

        public int[] getIntArray(String key) {
            return entries.get(key) instanceof IntArrayTag it ? it.value() : null;
        }

        public long[] getLongArray(String key) {
            return entries.get(key) instanceof LongArrayTag lt ? lt.value() : null;
        }

        public JsonArray getIntArrayAsJson(String key) {
            int[] arr = getIntArray(key);
            if (arr == null) {
                return null;
            }
            JsonArray ja = new JsonArray();
            for (int v : arr) {
                ja.add(v);
            }
            return ja;
        }

        @Override
        public String toSnbt() {
            StringBuilder sb = new StringBuilder(Math.max(16, entries.size() * 24));
            appendSnbt(sb);
            return sb.toString();
        }

        @Override
        public void appendSnbt(StringBuilder sb) {
            sb.append('{');
            boolean first = true;
            for (Map.Entry<String, NbtTag> e : entries.entrySet()) {
                if (!first) sb.append(',');
                first = false;
                appendQuotedSnbtKey(sb, e.getKey());
                sb.append(':');
                e.getValue().appendSnbt(sb);
            }
            sb.append('}');
        }
    }

    public record IntArrayTag(int[] value) implements NbtTag {
        @Override
        public String toSnbt() {
            StringBuilder sb = new StringBuilder(value.length * 6 + 4);
            appendSnbt(sb);
            return sb.toString();
        }

        @Override
        public void appendSnbt(StringBuilder sb) {
            sb.append("[I;");
            for (int i = 0; i < value.length; i++) {
                if (i > 0) sb.append(',');
                sb.append(value[i]);
            }
            sb.append(']');
        }
    }

    public record LongArrayTag(long[] value) implements NbtTag {
        @Override
        public String toSnbt() {
            StringBuilder sb = new StringBuilder(value.length * 10 + 4);
            appendSnbt(sb);
            return sb.toString();
        }

        @Override
        public void appendSnbt(StringBuilder sb) {
            sb.append("[L;");
            for (int i = 0; i < value.length; i++) {
                if (i > 0) sb.append(',');
                sb.append(value[i]).append('L');
            }
            sb.append(']');
        }
    }
}
