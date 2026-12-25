package com.oalgocraft.mind.schematic;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.api.SchematicSpec.BlockEntry;
import java.io.BufferedInputStream;
import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.zip.GZIPInputStream;

/**
 * Pure-Java parser for vanilla Minecraft StructureTemplate {@code .nbt} and Create {@code .nbt}
 * schematics. Includes a self-contained binary NBT reader and SNBT serializer so parsing works
 * offline (e.g. in JUnit 5 tests) without requiring Minecraft {@code Bootstrap.bootStrap()}.
 */
public final class NbtSchematicParser {
    private static final int MAX_DEPTH = 512;
    private static final int MAX_COLLECTION_LENGTH = 64_000_000;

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

    private NbtSchematicParser() {
    }

    /**
     * Parses a vanilla StructureTemplate or Create {@code .nbt} file (gzipped or uncompressed).
     */
    public static SchematicSpec parse(Path path) throws IOException {
        if (path == null) {
            throw new IOException("Schematic path is null");
        }
        CompoundTag root = readNbtFile(path);
        String name = SchematicData.baseName(path);
        return parseCompound(root, name, path.toAbsolutePath().normalize().toString());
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

        boolean hasCreateBlock = false;
        for (String entry : palette) {
            if (entry.startsWith("create:")) {
                hasCreateBlock = true;
                break;
            }
        }

        ListTag rawBlocks = root.getList("blocks");
        int rawBlockCount = rawBlocks != null ? rawBlocks.size() : 0;
        List<BlockEntry> blocks = new ArrayList<>(rawBlockCount);
        Map<String, String> blockEntities = new LinkedHashMap<>();
        int skippedAir = 0;
        int maxX = -1;
        int maxY = -1;
        int maxZ = -1;

        if (rawBlocks != null) {
            for (int i = 0; i < rawBlocks.size(); i++) {
                CompoundTag b = rawBlocks.getCompound(i);
                if (b == null) {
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
                if (state < 0 || state >= palette.size()) {
                    continue;
                }

                maxX = Math.max(maxX, x);
                maxY = Math.max(maxY, y);
                maxZ = Math.max(maxZ, z);

                String blockState = palette.get(state);
                if (SchematicData.isAir(blockState)) {
                    skippedAir++;
                    continue;
                }

                blocks.add(new BlockEntry(x, y, z, state));
                CompoundTag nbt = b.getCompound("nbt");
                if (nbt != null) {
                    blockEntities.put(x + "," + y + "," + z, nbt.toSnbt());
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
                Collections.unmodifiableList(blocks),
                Collections.unmodifiableMap(blockEntities),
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
        return readNbtStream(new ByteArrayInputStream(data));
    }

    /**
     * Reads a gzipped or uncompressed NBT stream (auto-detects GZIP magic header {@code 1F 8B}).
     */
    public static CompoundTag readNbtStream(InputStream raw) throws IOException {
        BufferedInputStream bis = new BufferedInputStream(raw);
        bis.mark(2);
        int b0 = bis.read();
        int b1 = bis.read();
        if (b0 < 0 || b1 < 0) {
            throw new EOFException("Truncated NBT header");
        }
        bis.reset();

        InputStream decoded = (b0 == 0x1F && b1 == 0x8B) ? new GZIPInputStream(bis) : bis;
        try (DataInputStream dis = new DataInputStream(decoded)) {
            byte rootType = dis.readByte();
            if (rootType != TAG_COMPOUND) {
                throw new IOException("Expected root TAG_Compound (10), got tag type " + rootType);
            }
            // Root compound always includes a UTF-8 name prefix (often empty).
            dis.readUTF();
            return readCompound(dis, 0);
        }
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
        TreeMap<String, String> sorted = new TreeMap<>();
        for (Map.Entry<String, NbtTag> e : properties.entries().entrySet()) {
            String key = e.getKey();
            NbtTag val = e.getValue();
            if (val instanceof StringTag s) {
                sorted.put(key, s.value());
            } else if (val instanceof ByteTag b) {
                sorted.put(key, Byte.toString(b.value()));
            } else if (val instanceof IntTag iv) {
                sorted.put(key, Integer.toString(iv.value()));
            } else if (val != null) {
                sorted.put(key, val.toSnbt());
            }
        }
        if (sorted.isEmpty()) {
            return id;
        }
        StringBuilder sb = new StringBuilder(id).append('[');
        boolean first = true;
        for (Map.Entry<String, String> e : sorted.entrySet()) {
            if (!first) {
                sb.append(',');
            }
            first = false;
            sb.append(e.getKey()).append('=').append(e.getValue());
        }
        return sb.append(']').toString();
    }

    private static void readPaletteList(ListTag paletteTag, List<String> out) {
        if (paletteTag == null) {
            return;
        }
        for (int i = 0; i < paletteTag.size(); i++) {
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

    private static NbtTag readPayload(DataInputStream dis, byte type, int depth) throws IOException {
        if (depth > MAX_DEPTH) {
            throw new IOException("NBT nesting depth exceeded " + MAX_DEPTH);
        }
        return switch (type) {
            case TAG_BYTE -> new ByteTag(dis.readByte());
            case TAG_SHORT -> new ShortTag(dis.readShort());
            case TAG_INT -> new IntTag(dis.readInt());
            case TAG_LONG -> new LongTag(dis.readLong());
            case TAG_FLOAT -> new FloatTag(dis.readFloat());
            case TAG_DOUBLE -> new DoubleTag(dis.readDouble());
            case TAG_BYTE_ARRAY -> {
                int len = checkLength(dis.readInt(), "TAG_Byte_Array");
                byte[] arr = new byte[len];
                dis.readFully(arr);
                yield new ByteArrayTag(arr);
            }
            case TAG_STRING -> new StringTag(dis.readUTF());
            case TAG_LIST -> readList(dis, depth + 1);
            case TAG_COMPOUND -> readCompound(dis, depth + 1);
            case TAG_INT_ARRAY -> {
                int len = checkLength(dis.readInt(), "TAG_Int_Array");
                int[] arr = new int[len];
                for (int i = 0; i < len; i++) {
                    arr[i] = dis.readInt();
                }
                yield new IntArrayTag(arr);
            }
            case TAG_LONG_ARRAY -> {
                int len = checkLength(dis.readInt(), "TAG_Long_Array");
                long[] arr = new long[len];
                for (int i = 0; i < len; i++) {
                    arr[i] = dis.readLong();
                }
                yield new LongArrayTag(arr);
            }
            default -> throw new IOException("Unknown NBT tag type: " + type);
        };
    }

    private static ListTag readList(DataInputStream dis, int depth) throws IOException {
        byte elemType = dis.readByte();
        int len = checkLength(dis.readInt(), "TAG_List");
        if (elemType == TAG_END && len > 0) {
            throw new IOException("Non-empty TAG_List with element type TAG_End");
        }
        List<NbtTag> values = new ArrayList<>(Math.min(len, 1024));
        for (int i = 0; i < len; i++) {
            values.add(readPayload(dis, elemType, depth));
        }
        return new ListTag(elemType, Collections.unmodifiableList(values));
    }

    private static CompoundTag readCompound(DataInputStream dis, int depth) throws IOException {
        if (depth > MAX_DEPTH) {
            throw new IOException("NBT nesting depth exceeded " + MAX_DEPTH);
        }
        Map<String, NbtTag> map = new LinkedHashMap<>();
        while (true) {
            byte tagType = dis.readByte();
            if (tagType == TAG_END) {
                break;
            }
            String key = dis.readUTF();
            NbtTag val = readPayload(dis, tagType, depth);
            map.put(key, val);
        }
        return new CompoundTag(map);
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
        StringBuilder sb = new StringBuilder(s.length() + 2).append('"');
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            switch (c) {
                case '\\' -> sb.append("\\\\");
                case '"' -> sb.append("\\\"");
                case '\n' -> sb.append("\\n");
                case '\r' -> sb.append("\\r");
                case '\t' -> sb.append("\\t");
                default -> sb.append(c);
            }
        }
        return sb.append('"').toString();
    }

    /**
     * Pure-Java immutable NBT tag hierarchy with SNBT serialization.
     */
    public sealed interface NbtTag permits ByteTag, ShortTag, IntTag, LongTag, FloatTag, DoubleTag,
            ByteArrayTag, StringTag, ListTag, CompoundTag, IntArrayTag, LongArrayTag {
        String toSnbt();
    }

    public record ByteTag(byte value) implements NbtTag {
        @Override
        public String toSnbt() {
            return value + "b";
        }
    }

    public record ShortTag(short value) implements NbtTag {
        @Override
        public String toSnbt() {
            return value + "s";
        }
    }

    public record IntTag(int value) implements NbtTag {
        @Override
        public String toSnbt() {
            return Integer.toString(value);
        }
    }

    public record LongTag(long value) implements NbtTag {
        @Override
        public String toSnbt() {
            return value + "L";
        }
    }

    public record FloatTag(float value) implements NbtTag {
        @Override
        public String toSnbt() {
            return Float.isFinite(value) ? (value + "f") : quoteSnbtString(Float.toString(value));
        }
    }

    public record DoubleTag(double value) implements NbtTag {
        @Override
        public String toSnbt() {
            return Double.isFinite(value) ? (value + "d") : quoteSnbtString(Double.toString(value));
        }
    }

    public record ByteArrayTag(byte[] value) implements NbtTag {
        @Override
        public String toSnbt() {
            StringBuilder sb = new StringBuilder("[B;");
            for (int i = 0; i < value.length; i++) {
                if (i > 0) sb.append(',');
                sb.append(value[i]).append('b');
            }
            return sb.append(']').toString();
        }
    }

    public record StringTag(String value) implements NbtTag {
        @Override
        public String toSnbt() {
            return quoteSnbtString(value != null ? value : "");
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
            StringBuilder sb = new StringBuilder("[");
            for (int i = 0; i < value.size(); i++) {
                if (i > 0) sb.append(',');
                sb.append(value.get(i).toSnbt());
            }
            return sb.append(']').toString();
        }
    }

    public record CompoundTag(Map<String, NbtTag> entries) implements NbtTag {
        public CompoundTag(Map<String, NbtTag> entries) {
            this.entries = Collections.unmodifiableMap(new LinkedHashMap<>(entries));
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
            StringBuilder sb = new StringBuilder("{");
            boolean first = true;
            for (Map.Entry<String, NbtTag> e : entries.entrySet()) {
                if (!first) sb.append(',');
                first = false;
                sb.append(quoteSnbtKey(e.getKey())).append(':').append(e.getValue().toSnbt());
            }
            return sb.append('}').toString();
        }
    }

    public record IntArrayTag(int[] value) implements NbtTag {
        @Override
        public String toSnbt() {
            StringBuilder sb = new StringBuilder("[I;");
            for (int i = 0; i < value.length; i++) {
                if (i > 0) sb.append(',');
                sb.append(value[i]);
            }
            return sb.append(']').toString();
        }
    }

    public record LongArrayTag(long[] value) implements NbtTag {
        @Override
        public String toSnbt() {
            StringBuilder sb = new StringBuilder("[L;");
            for (int i = 0; i < value.length; i++) {
                if (i > 0) sb.append(',');
                sb.append(value[i]).append('L');
            }
            return sb.append(']').toString();
        }
    }
}
