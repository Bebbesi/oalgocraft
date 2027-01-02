package com.oalgocraft.mind.api;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import java.util.List;

/**
 * Palette-compressed 3D voxel snapshot around the player.
 */
public record SpatialSnapshot(
        int originX,
        int originY,
        int originZ,
        int radiusX,
        int radiusY,
        int radiusZ,
        List<String> palette,
        int[] indices,
        int[] flags,
        byte[] blockLight,
        byte[] skyLight,
        List<String> hazardSummaries
) {
    public static final int FLAG_SOLID = 1;
    public static final int FLAG_WALKABLE = 1 << 1;
    public static final int FLAG_CLIMBABLE = 1 << 2;
    public static final int FLAG_WATER = 1 << 3;
    public static final int FLAG_LAVA = 1 << 4;
    public static final int FLAG_FIRE = 1 << 5;
    public static final int FLAG_VOID_DROP = 1 << 6;
    public static final int FLAG_FALLING_OVERHEAD = 1 << 7;
    public static final int FLAG_MACHINE = 1 << 8;
    public static final int FLAG_CONTAINER = 1 << 9;
    public static final int FLAG_ORE = 1 << 10;
    public static final int FLAG_CROP = 1 << 11;
    public static final int FLAG_DOOR = 1 << 12;

    /** Mask covering all 13 semantic voxel flags ({@code 0x1FFF}). */
    public static final int ALL_FLAGS_MASK = (1 << 13) - 1;

    private static final int INT_CACHE_SIZE = 1 << 13; // Covers 0..8191 (all light, palette, and 13-bit flag values)
    private static final int INT_CACHE_MASK = INT_CACHE_SIZE - 1;

    /**
     * Shared immutable {@link JsonPrimitive} cache for non-negative ints {@code 0..8191}.
     * Pre-populated at class load so hot serialization loops avoid null checks and allocations.
     */
    private static final JsonPrimitive[] CACHED_INTS = new JsonPrimitive[INT_CACHE_SIZE];
    private static final String[] BYTE_DECIMALS = new String[256];
    private static final String[] COMMA_BYTE_DECIMALS = new String[256];

    static {
        for (int i = 0; i < INT_CACHE_SIZE; i++) {
            CACHED_INTS[i] = new JsonPrimitive(i);
        }
        for (int i = 0; i < 256; i++) {
            String s = Integer.toString(i);
            BYTE_DECIMALS[i] = s;
            COMMA_BYTE_DECIMALS[i] = "," + s;
        }
    }

    /**
     * Returns a shared immutable {@link JsonPrimitive} for integers in {@code [0, 8191]},
     * eliminating per-voxel boxing and wrapper allocations during JSON serialization.
     */
    public static JsonPrimitive cachedInt(int value) {
        return (value & ~INT_CACHE_MASK) == 0 ? CACHED_INTS[value] : newPrimitiveSlow(value);
    }

    private static JsonPrimitive newPrimitiveSlow(int value) {
        return new JsonPrimitive(value);
    }

    public JsonObject toJson() {
        JsonObject o = new JsonObject();
        o.add("originX", cachedInt(originX));
        o.add("originY", cachedInt(originY));
        o.add("originZ", cachedInt(originZ));
        o.add("radiusX", cachedInt(radiusX));
        o.add("radiusY", cachedInt(radiusY));
        o.add("radiusZ", cachedInt(radiusZ));
        int sizeX = radiusX * 2 + 1;
        int sizeY = radiusY * 2 + 1;
        int sizeZ = radiusZ * 2 + 1;
        o.add("sizeX", cachedInt(sizeX));
        o.add("sizeY", cachedInt(sizeY));
        o.add("sizeZ", cachedInt(sizeZ));

        int palLen = palette != null ? palette.size() : 0;
        JsonArray pal = new JsonArray(palLen);
        for (int i = 0; i < palLen; i++) {
            pal.add(palette.get(i));
        }
        o.add("palette", pal);

        o.add("indices", toIntJsonArray(indices));
        o.add("flags", toIntJsonArray(flags));
        o.add("blockLight", toUnsignedByteJsonArray(blockLight));
        o.add("skyLight", toUnsignedByteJsonArray(skyLight));

        int hazLen = hazardSummaries != null ? hazardSummaries.size() : 0;
        JsonArray haz = new JsonArray(hazLen);
        for (int i = 0; i < hazLen; i++) {
            haz.add(hazardSummaries.get(i));
        }
        o.add("hazards", haz);
        return o;
    }

    private static JsonArray toIntJsonArray(int[] src) {
        if (src == null || src.length == 0) {
            return new JsonArray(0);
        }
        final int len = src.length;
        final JsonPrimitive[] ints = CACHED_INTS;
        final JsonArray arr = new JsonArray(len);
        for (int i = 0; i < len; i++) {
            int v = src[i];
            arr.add((v & ~INT_CACHE_MASK) == 0 ? ints[v] : newPrimitiveSlow(v));
        }
        return arr;
    }

    private static JsonArray toUnsignedByteJsonArray(byte[] src) {
        if (src == null || src.length == 0) {
            return new JsonArray(0);
        }
        final int len = src.length;
        final JsonPrimitive[] ints = CACHED_INTS;
        final JsonArray arr = new JsonArray(len);
        for (int i = 0; i < len; i++) {
            arr.add(ints[src[i] & 0xFF]);
        }
        return arr;
    }

    /**
     * Streams this snapshot directly to a pre-sized JSON string without allocating intermediate
     * Gson DOM nodes. Produces the exact same schema and values as {@code toJson().toString()}.
     */
    public String toJsonString() {
        int nIdx = indices != null ? indices.length : 0;
        int nFlg = flags != null ? flags.length : 0;
        int nBl = blockLight != null ? blockLight.length : 0;
        int nSl = skyLight != null ? skyLight.length : 0;
        int estimatedChars = 192
                + estimateStringListChars(palette)
                + estimateStringListChars(hazardSummaries)
                + (nIdx << 1)
                + (nFlg << 2)
                + (nBl * 3)
                + (nSl * 3);
        StringBuilder sb = new StringBuilder(estimatedChars);
        appendJson(sb);
        return sb.toString();
    }

    /**
     * Appends this snapshot as a compact JSON object into {@code sb}.
     */
    public void appendJson(StringBuilder sb) {
        int sizeX = radiusX * 2 + 1;
        int sizeY = radiusY * 2 + 1;
        int sizeZ = radiusZ * 2 + 1;

        sb.append("{\"originX\":").append(originX)
                .append(",\"originY\":").append(originY)
                .append(",\"originZ\":").append(originZ)
                .append(",\"radiusX\":").append(radiusX)
                .append(",\"radiusY\":").append(radiusY)
                .append(",\"radiusZ\":").append(radiusZ)
                .append(",\"sizeX\":").append(sizeX)
                .append(",\"sizeY\":").append(sizeY)
                .append(",\"sizeZ\":").append(sizeZ)
                .append(",\"palette\":[");
        appendStringArray(sb, palette);
        sb.append("],\"indices\":[");
        appendIntArray(sb, indices);
        sb.append("],\"flags\":[");
        appendIntArray(sb, flags);
        sb.append("],\"blockLight\":[");
        appendUnsignedByteArray(sb, blockLight);
        sb.append("],\"skyLight\":[");
        appendUnsignedByteArray(sb, skyLight);
        sb.append("],\"hazards\":[");
        appendStringArray(sb, hazardSummaries);
        sb.append("]}");
    }

    private static int estimateStringListChars(List<String> list) {
        if (list == null || list.isEmpty()) {
            return 0;
        }
        int total = 0;
        for (int i = 0, n = list.size(); i < n; i++) {
            String s = list.get(i);
            total += (s != null ? s.length() : 4) + 3;
        }
        return total;
    }

    private static void appendIntArray(StringBuilder sb, int[] arr) {
        if (arr == null || arr.length == 0) {
            return;
        }
        final String[] first = BYTE_DECIMALS;
        final String[] next = COMMA_BYTE_DECIMALS;
        int v0 = arr[0];
        if ((v0 & ~0xFF) == 0) {
            sb.append(first[v0]);
        } else {
            sb.append(v0);
        }
        for (int i = 1, len = arr.length; i < len; i++) {
            int v = arr[i];
            if ((v & ~0xFF) == 0) {
                sb.append(next[v]);
            } else {
                sb.append(',').append(v);
            }
        }
    }

    private static void appendUnsignedByteArray(StringBuilder sb, byte[] arr) {
        if (arr == null || arr.length == 0) {
            return;
        }
        final String[] next = COMMA_BYTE_DECIMALS;
        sb.append(BYTE_DECIMALS[arr[0] & 0xFF]);
        for (int i = 1, len = arr.length; i < len; i++) {
            sb.append(next[arr[i] & 0xFF]);
        }
    }

    private static void appendStringArray(StringBuilder sb, List<String> list) {
        if (list == null || list.isEmpty()) {
            return;
        }
        for (int i = 0, n = list.size(); i < n; i++) {
            if (i > 0) {
                sb.append(',');
            }
            appendJsonString(sb, list.get(i));
        }
    }

    private static void appendJsonString(StringBuilder sb, String s) {
        if (s == null) {
            sb.append("null");
            return;
        }
        sb.append('"');
        int len = s.length();
        int chunkStart = 0;
        for (int i = 0; i < len; i++) {
            char c = s.charAt(i);
            if (c == '"' || c == '\\' || c < 0x20) {
                if (i > chunkStart) {
                    sb.append(s, chunkStart, i);
                }
                switch (c) {
                    case '"' -> sb.append("\\\"");
                    case '\\' -> sb.append("\\\\");
                    case '\b' -> sb.append("\\b");
                    case '\f' -> sb.append("\\f");
                    case '\n' -> sb.append("\\n");
                    case '\r' -> sb.append("\\r");
                    case '\t' -> sb.append("\\t");
                    default -> {
                        sb.append("\\u00");
                        sb.append(Character.forDigit((c >>> 4) & 0xF, 16));
                        sb.append(Character.forDigit(c & 0xF, 16));
                    }
                }
                chunkStart = i + 1;
            }
        }
        if (chunkStart < len) {
            sb.append(s, chunkStart, len);
        }
        sb.append('"');
    }
}
