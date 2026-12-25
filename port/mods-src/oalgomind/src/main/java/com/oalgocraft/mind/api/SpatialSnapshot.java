package com.oalgocraft.mind.api;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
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

    public JsonObject toJson() {
        JsonObject o = new JsonObject();
        o.addProperty("originX", originX);
        o.addProperty("originY", originY);
        o.addProperty("originZ", originZ);
        o.addProperty("radiusX", radiusX);
        o.addProperty("radiusY", radiusY);
        o.addProperty("radiusZ", radiusZ);
        int sizeX = radiusX * 2 + 1;
        int sizeY = radiusY * 2 + 1;
        int sizeZ = radiusZ * 2 + 1;
        o.addProperty("sizeX", sizeX);
        o.addProperty("sizeY", sizeY);
        o.addProperty("sizeZ", sizeZ);

        JsonArray pal = new JsonArray();
        if (palette != null) {
            for (String p : palette) pal.add(p);
        }
        o.add("palette", pal);

        JsonArray idxArr = new JsonArray();
        if (indices != null) {
            for (int v : indices) idxArr.add(v);
        }
        o.add("indices", idxArr);

        JsonArray flgArr = new JsonArray();
        if (flags != null) {
            for (int f : flags) flgArr.add(f);
        }
        o.add("flags", flgArr);

        JsonArray blArr = new JsonArray();
        if (blockLight != null) {
            for (byte b : blockLight) blArr.add(b & 0xFF);
        }
        o.add("blockLight", blArr);

        JsonArray slArr = new JsonArray();
        if (skyLight != null) {
            for (byte b : skyLight) slArr.add(b & 0xFF);
        }
        o.add("skyLight", slArr);

        JsonArray haz = new JsonArray();
        if (hazardSummaries != null) {
            for (String h : hazardSummaries) haz.add(h);
        }
        o.add("hazards", haz);
        return o;
    }
}
