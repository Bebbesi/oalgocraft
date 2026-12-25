package com.oalgocraft.mind.api;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.List;
import java.util.Map;

/**
 * Parsed schematic blueprint (.nbt, .schem, .litematic, or JSON).
 */
public record SchematicSpec(
        String name,
        String path,
        String format,
        int sizeX,
        int sizeY,
        int sizeZ,
        List<String> palette,
        List<BlockEntry> blocks,
        Map<String, String> blockEntities,
        JsonObject metadata
) {
    public record BlockEntry(int x, int y, int z, int paletteIndex) {
    }

    public JsonObject toJson(boolean includeBlocks) {
        JsonObject o = new JsonObject();
        o.addProperty("name", name != null ? name : "");
        o.addProperty("path", path != null ? path : "");
        o.addProperty("format", format != null ? format : "unknown");
        o.addProperty("sizeX", sizeX);
        o.addProperty("sizeY", sizeY);
        o.addProperty("sizeZ", sizeZ);
        o.addProperty("paletteSize", palette != null ? palette.size() : 0);
        o.addProperty("blockCount", blocks != null ? blocks.size() : 0);
        o.addProperty("blockEntityCount", blockEntities != null ? blockEntities.size() : 0);
        JsonArray pal = new JsonArray();
        if (palette != null) {
            for (String p : palette) pal.add(p);
        }
        o.add("palette", pal);
        if (includeBlocks && blocks != null) {
            JsonArray arr = new JsonArray();
            for (BlockEntry b : blocks) {
                JsonObject bo = new JsonObject();
                bo.addProperty("x", b.x());
                bo.addProperty("y", b.y());
                bo.addProperty("z", b.z());
                bo.addProperty("p", b.paletteIndex());
                arr.add(bo);
            }
            o.add("blocks", arr);
        }
        if (metadata != null) {
            o.add("metadata", metadata.deepCopy());
        }
        return o;
    }
}
