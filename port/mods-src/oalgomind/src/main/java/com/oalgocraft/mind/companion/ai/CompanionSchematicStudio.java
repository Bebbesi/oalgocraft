package com.oalgocraft.mind.companion.ai;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.api.SchematicSpec.BlockEntry;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.schematic.SchematicData;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeMap;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.Container;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.level.block.AbstractBedBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.ChestBlock;
import net.minecraft.world.level.block.CrossCollisionBlock;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.HorizontalDirectionalBlock;
import net.minecraft.world.level.block.LanternBlock;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.TrapDoorBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.WallTorchBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.sounds.BlockSoundSet;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BedPart;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.ChestType;
import net.minecraft.world.level.block.state.properties.DoorHingeSide;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.block.state.properties.SlabType;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Pure server-safe schematic studio and master oriented-block builder for {@link OalgoCompanionEntity}.
 * <p>
 * Zero client-side imports ({@code net.minecraft.client.*}), zero optional mod bytecode imports
 * ({@code dev.fbxskins.*}, {@code com.tacz.*}). Capabilities:
 * <ul>
 *   <li>{@link #createSchematic}: captures any in-world 3D region (clamped safely up to 32x32x32),
 *       skips air, preserves full blockstate properties with {@code waterlogged=false}, computes
 *       survival material BOM, and writes dual-compatible JSON under
 *       {@code <serverDir>/config/oalgomind/schematics/<safeName>.json}.</li>
 *   <li>{@link #listSchematics}: scans {@code .json}, {@code .nbt}, {@code .schem}, and
 *       {@code .litematic} schematics returning dimensions and BOM summaries.</li>
 *   <li>{@link #placeOrientedBlock}: accurately places stairs, slabs (bottom/top/double), 2-block
 *       doors (lower+upper with facing &amp; hinge), 2-block beds (foot+head with facing),
 *       chests/furnaces/barrels/crafting tables, torches/wall torches/lanterns, logs/pillars (axis),
 *       and auto-connecting glass panes/fences/walls/trapdoors.</li>
 *   <li>{@link #buildSchematic}: drives Azy smoothly layer-by-layer (bottom-up, outside-in) from
 *       safe dry perimeter stand positions so she never traps herself inside walls, clears foliage
 *       in the build footprint first, triggers {@code work_place_block} animation, and supports
 *       optional palette substitution and {@code autoSupplyFromInventory}.</li>
 * </ul>
 */
public final class CompanionSchematicStudio {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.schematic");
    private static final Gson PRETTY_GSON = new GsonBuilder().setPrettyPrinting().disableHtmlEscaping().create();

    public static final int MAX_CAPTURE_DIM = 32;
    public static final int MAX_CAPTURE_VOLUME = MAX_CAPTURE_DIM * MAX_CAPTURE_DIM * MAX_CAPTURE_DIM;
    public static final int MAX_SAFE_NAME_LEN = 64;
    public static final int MAX_LIST_MATERIALS_SUMMARY = 64;
    public static final int MAX_FOLIAGE_CLEAR_VOLUME = 32_768;
    public static final double BUILD_REACH = 5.2;
    public static final double BUILD_REACH_SQ = BUILD_REACH * BUILD_REACH;
    public static final int NEARBY_CONTAINER_SUPPLY_RADIUS = 8;
    public static final String ANIM_PLACE_BLOCK = "work_place_block";
    public static final String DEFAULT_SCHEMATICS_REL_DIR = "config/oalgomind/schematics";

    private static final Map<String, String> WALL_TORCH_TO_ITEM = Map.of(
            "minecraft:wall_torch", "minecraft:torch",
            "minecraft:soul_wall_torch", "minecraft:soul_torch",
            "minecraft:redstone_wall_torch", "minecraft:redstone_torch",
            "minecraft:copper_wall_torch", "minecraft:copper_torch"
    );
    private static final Map<String, String> FLOOR_TORCH_TO_WALL = Map.of(
            "minecraft:torch", "minecraft:wall_torch",
            "minecraft:soul_torch", "minecraft:soul_wall_torch",
            "minecraft:redstone_torch", "minecraft:redstone_wall_torch",
            "minecraft:copper_torch", "minecraft:copper_wall_torch"
    );

    /**
     * Placement behavior classification for oriented and multi-part blocks.
     */
    public enum BlockPlacementKind {
        STANDARD,
        STAIR,
        SLAB,
        DOOR,
        BED,
        CONTAINER_OR_WORKSTATION,
        TORCH_OR_LANTERN,
        PILLAR_LOG,
        PANE_OR_FENCE,
        TRAPDOOR
    }

    /**
     * Pure-Java captured block entry with normalized ID and sorted properties.
     */
    public record CapturedBlock(int x, int y, int z, String blockId, Map<String, String> properties) {
        public CapturedBlock {
            blockId = normalizeBlockId(blockId);
            Map<String, String> clean = new TreeMap<>();
            if (properties != null) {
                for (Map.Entry<String, String> e : properties.entrySet()) {
                    if (e.getKey() != null && !e.getKey().isBlank() && e.getValue() != null) {
                        String k = e.getKey().trim().toLowerCase(Locale.ROOT);
                        String v = "waterlogged".equals(k)
                                ? "false"
                                : e.getValue().trim().toLowerCase(Locale.ROOT);
                        clean.put(k, v);
                    }
                }
            }
            properties = Collections.unmodifiableMap(clean);
        }

        public String stateString() {
            return formatBlockState(blockId, properties);
        }
    }

    /**
     * Pure-Java parsed oriented block specification (100% unit-testable offline).
     */
    public record OrientedBlockSpec(
            String rawState,
            String blockId,
            Map<String, String> properties,
            BlockPlacementKind kind,
            String itemId,
            int itemCost
    ) {
        public String canonicalState() {
            return formatBlockState(blockId, properties);
        }
    }

    /**
     * Structured outcome returned by {@link #placeOrientedBlock}.
     */
    public record PlacementResult(
            boolean ok,
            boolean alreadyMatching,
            boolean placedSecondaryHalf,
            String blockId,
            String placedState,
            BlockPos primaryPos,
            BlockPos secondaryPos,
            int itemsConsumed,
            String error
    ) {
        public static PlacementResult success(
                String blockId,
                String placedState,
                BlockPos primaryPos,
                BlockPos secondaryPos,
                int itemsConsumed
        ) {
            return new PlacementResult(true, false, secondaryPos != null,
                    blockId, placedState, primaryPos, secondaryPos, Math.max(0, itemsConsumed), "");
        }

        public static PlacementResult matching(String blockId, String placedState, BlockPos primaryPos) {
            return new PlacementResult(true, true, false, blockId, placedState, primaryPos, null, 0, "");
        }

        public static PlacementResult failure(String blockId, BlockPos primaryPos, String error) {
            return new PlacementResult(false, false, false,
                    blockId != null ? blockId : "", "", primaryPos, null, 0, error != null ? error : "FAILED");
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("ok", ok);
            o.addProperty("alreadyMatching", alreadyMatching);
            o.addProperty("placedSecondaryHalf", placedSecondaryHalf);
            o.addProperty("blockId", blockId != null ? blockId : "");
            o.addProperty("placedState", placedState != null ? placedState : "");
            o.addProperty("itemsConsumed", itemsConsumed);
            if (primaryPos != null) {
                o.addProperty("x", primaryPos.getX());
                o.addProperty("y", primaryPos.getY());
                o.addProperty("z", primaryPos.getZ());
            }
            if (secondaryPos != null) {
                JsonArray sec = new JsonArray();
                sec.add(secondaryPos.getX());
                sec.add(secondaryPos.getY());
                sec.add(secondaryPos.getZ());
                o.add("secondaryPos", sec);
            }
            if (error != null && !error.isEmpty()) {
                o.addProperty("error", error);
            }
            return o;
        }
    }

    private record BuildStep(
            int localX,
            int localY,
            int localZ,
            BlockPos worldPos,
            String stateStr,
            OrientedBlockSpec spec
    ) {
    }

    private CompanionSchematicStudio() {
    }

    // =========================================================================
    // 1. Schematic Capture: createSchematic
    // =========================================================================

    /**
     * Captures a live 3D region from {@code level} (clamped safely up to 32x32x32), skips air,
     * preserves full {@link BlockState} properties (forcing {@code waterlogged=false}), computes
     * the material BOM, saves clean dual-compatible JSON under
     * {@code <saveDir>/<safeName>.json}, and returns
     * {@code {ok, name, path, width, height, length, blockCount, materials}}.
     */
    public static JsonObject createSchematic(
            ServerLevel level,
            BlockPos min,
            BlockPos max,
            String name,
            Path saveDir
    ) {
        if (level == null || min == null || max == null) {
            return JsonUtil.err("INVALID_ARG", "ServerLevel, min, and max coordinates are required");
        }

        int rawMinX = Math.min(min.getX(), max.getX());
        int rawMaxX = Math.max(min.getX(), max.getX());
        int rawMinY = Math.max(level.getMinY(), Math.min(min.getY(), max.getY()));
        int rawMaxY = Math.min(level.getMaxY() - 1, Math.max(min.getY(), max.getY()));
        int rawMinZ = Math.min(min.getZ(), max.getZ());
        int rawMaxZ = Math.max(min.getZ(), max.getZ());

        if (rawMaxY < rawMinY) {
            return JsonUtil.err("INVALID_BOUNDS", "Selected Y bounds are outside world build height");
        }

        int[] clampedBounds = clampCaptureBounds(rawMinX, rawMinY, rawMinZ, rawMaxX, rawMaxY, rawMaxZ);
        int minX = clampedBounds[0];
        int minY = clampedBounds[1];
        int minZ = clampedBounds[2];
        int maxX = clampedBounds[3];
        int maxY = clampedBounds[4];
        int maxZ = clampedBounds[5];
        boolean clamped = (maxX != rawMaxX || maxY != rawMaxY || maxZ != rawMaxZ);

        int width = maxX - minX + 1;
        int height = maxY - minY + 1;
        int length = maxZ - minZ + 1;

        List<CapturedBlock> captured = new ArrayList<>();
        int unloadedSkipped = 0;
        BlockPos.MutableBlockPos mpos = new BlockPos.MutableBlockPos();

        for (int y = 0; y < height; y++) {
            for (int z = 0; z < length; z++) {
                for (int x = 0; x < width; x++) {
                    mpos.set(minX + x, minY + y, minZ + z);
                    if (!level.isLoaded(mpos)) {
                        unloadedSkipped++;
                        continue;
                    }
                    BlockState state = level.getBlockState(mpos);
                    if (state.isAir()) {
                        continue;
                    }
                    Identifier blockKey = BuiltInRegistries.BLOCK.getKey(state.getBlock());
                    String blockId = blockKey != null ? blockKey.toString().toLowerCase(Locale.ROOT) : "minecraft:air";
                    if (SchematicData.isAir(blockId)) {
                        continue;
                    }
                    Map<String, String> props = extractBlockStateProperties(state);
                    captured.add(new CapturedBlock(x, y, z, blockId, props));
                }
            }
        }

        if (captured.isEmpty()) {
            return JsonUtil.err("EMPTY_REGION", "No non-air blocks found in region ("
                    + minX + "," + minY + "," + minZ + ")..(" + maxX + "," + maxY + "," + maxZ + ")");
        }

        JsonObject meta = new JsonObject();
        meta.addProperty("source", "oalgomind_studio");
        meta.addProperty("dimension", level.dimension().identifier().toString());
        meta.addProperty("clamped", clamped);
        if (unloadedSkipped > 0) {
            meta.addProperty("unloadedSkipped", unloadedSkipped);
        }
        JsonArray minArr = new JsonArray();
        minArr.add(minX);
        minArr.add(minY);
        minArr.add(minZ);
        meta.add("capturedMin", minArr);
        JsonArray maxArr = new JsonArray();
        maxArr.add(maxX);
        maxArr.add(maxY);
        maxArr.add(maxZ);
        meta.add("capturedMax", maxArr);
        meta.addProperty("capturedAtMs", System.currentTimeMillis());

        Path targetDir = saveDir != null ? saveDir : resolveDefaultSaveDir(level);
        JsonObject res = writeCapturedSchematic(name, width, height, length, captured, targetDir, meta);
        if (JsonUtil.getBool(res, "ok", false)) {
            res.addProperty("clamped", clamped);
            res.add("originMin", minArr.deepCopy());
            res.add("originMax", maxArr.deepCopy());
        }
        return res;
    }

    /**
     * Convenience overload saving into {@code <serverDir>/config/oalgomind/schematics/<safeName>.json}.
     */
    public static JsonObject createSchematic(ServerLevel level, BlockPos min, BlockPos max, String name) {
        return createSchematic(level, min, max, name, resolveDefaultSaveDir(level));
    }

    /**
     * Pure-Java serializer + file writer for captured schematics (100% unit-testable without MC).
     */
    public static JsonObject writeCapturedSchematic(
            String name,
            int width,
            int height,
            int length,
            List<CapturedBlock> blocks,
            Path saveDir,
            JsonObject extraMetadata
    ) {
        if (blocks == null || blocks.isEmpty()) {
            return JsonUtil.err("EMPTY_REGION", "No non-air blocks to save");
        }
        int safeW = Math.max(1, Math.min(MAX_CAPTURE_DIM, width));
        int safeH = Math.max(1, Math.min(MAX_CAPTURE_DIM, height));
        int safeL = Math.max(1, Math.min(MAX_CAPTURE_DIM, length));
        String safeName = sanitizeSchematicName(name);
        Path dir = (saveDir != null ? saveDir : Path.of(DEFAULT_SCHEMATICS_REL_DIR))
                .toAbsolutePath().normalize();

        JsonObject doc = buildSchematicJson(safeName, safeW, safeH, safeL, blocks, extraMetadata);
        Path outFile = dir.resolve(safeName + ".json").toAbsolutePath().normalize();
        if (!outFile.startsWith(dir)) {
            return JsonUtil.err("INVALID_PATH", "Resolved schematic path escapes save directory");
        }

        try {
            Files.createDirectories(dir);
            Path tmp = dir.resolve("." + safeName + ".json.tmp");
            Files.writeString(tmp, PRETTY_GSON.toJson(doc), StandardCharsets.UTF_8);
            try {
                Files.move(tmp, outFile, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (IOException atomicUnsupported) {
                Files.move(tmp, outFile, StandardCopyOption.REPLACE_EXISTING);
            }
        } catch (IOException e) {
            LOG.warn("[oalgomind] Failed saving schematic '{}' to {}: {}", safeName, outFile, e.getMessage());
            return JsonUtil.err("IO_ERROR", "Failed to save schematic file: " + e.getMessage());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("name", safeName);
        out.addProperty("path", outFile.toString().replace('\\', '/'));
        out.addProperty("width", safeW);
        out.addProperty("height", safeH);
        out.addProperty("length", safeL);
        out.addProperty("blockCount", doc.get("blockCount").getAsInt());
        out.add("materials", doc.getAsJsonObject("materials").deepCopy());
        out.addProperty("message", "Saved schematic '" + safeName + "' ("
                + safeW + "x" + safeH + "x" + safeL + ", "
                + doc.get("blockCount").getAsInt() + " blocks)");
        return out;
    }

    /**
     * Pure-Java JSON schematic serializer producing dual-compatible JSON readable by
     * {@link #parseJsonBlueprint}, {@link SchematicData#parse(Path)}, and Python blueprint tools.
     */
    public static JsonObject buildSchematicJson(
            String name,
            int width,
            int height,
            int length,
            List<CapturedBlock> blocks,
            JsonObject extraMetadata
    ) {
        String safeName = sanitizeSchematicName(name);
        List<String> palette = new ArrayList<>();
        Map<String, Integer> paletteIndex = new LinkedHashMap<>();
        List<BlockEntry> entries = new ArrayList<>();
        JsonArray blocksArr = new JsonArray();

        if (blocks != null) {
            for (CapturedBlock cb : blocks) {
                if (cb == null || SchematicData.isAir(cb.blockId())) {
                    continue;
                }
                String fullState = cb.stateString();
                int pIdx = paletteIndex.computeIfAbsent(fullState, s -> {
                    int idx = palette.size();
                    palette.add(s);
                    return idx;
                });
                entries.add(new BlockEntry(cb.x(), cb.y(), cb.z(), pIdx));

                JsonObject bo = new JsonObject();
                bo.addProperty("x", cb.x());
                bo.addProperty("y", cb.y());
                bo.addProperty("z", cb.z());
                bo.addProperty("p", pIdx);
                bo.addProperty("state", fullState);
                bo.addProperty("block", cb.blockId());
                if (!cb.properties().isEmpty()) {
                    JsonObject propsObj = new JsonObject();
                    for (Map.Entry<String, String> pe : cb.properties().entrySet()) {
                        propsObj.addProperty(pe.getKey(), pe.getValue());
                    }
                    bo.add("props", propsObj);
                }
                blocksArr.add(bo);
            }
        }

        SchematicSpec tempSpec = new SchematicSpec(
                safeName, "", "json", width, height, length,
                Collections.unmodifiableList(palette),
                Collections.unmodifiableList(entries),
                Collections.emptyMap(),
                new JsonObject()
        );
        Map<String, Integer> materials = computeMaterialBom(tempSpec);

        JsonObject doc = new JsonObject();
        doc.addProperty("formatVersion", 2);
        doc.addProperty("name", safeName);
        doc.addProperty("width", width);
        doc.addProperty("height", height);
        doc.addProperty("length", length);
        doc.addProperty("depth", length);
        JsonArray sizeArr = new JsonArray();
        sizeArr.add(width);
        sizeArr.add(height);
        sizeArr.add(length);
        doc.add("size", sizeArr);
        doc.addProperty("sizeX", width);
        doc.addProperty("sizeY", height);
        doc.addProperty("sizeZ", length);
        doc.addProperty("blockCount", entries.size());

        JsonArray palArr = new JsonArray();
        for (String p : palette) {
            palArr.add(p);
        }
        doc.add("palette", palArr);
        doc.add("blocks", blocksArr);
        doc.add("materials", toJsonIntMap(materials, 0));

        JsonObject meta = extraMetadata != null ? extraMetadata.deepCopy() : new JsonObject();
        if (!meta.has("source")) {
            meta.addProperty("source", "oalgomind_studio");
        }
        doc.add("metadata", meta);
        return doc;
    }

    // =========================================================================
    // 2. Schematic Listing & Unified Blueprint Loading
    // =========================================================================

    /**
     * Lists all available {@code .json}, {@code .nbt}, {@code .schem}, and {@code .litematic}
     * schematics under {@code saveDir} (or default schematic directories when {@code null}),
     * including dimensions and BOM summaries.
     */
    public static JsonObject listSchematics(Path saveDir) {
        if (saveDir == null) {
            return listSchematics(
                    Path.of(DEFAULT_SCHEMATICS_REL_DIR),
                    Path.of("schematics"));
        }
        return listSchematics(new Path[]{saveDir});
    }

    /**
     * Lists all available schematics across one or more search directories with dimensions &amp; BOM.
     */
    public static JsonObject listSchematics(Path... searchDirs) {
        List<Path> dirs = new ArrayList<>();
        if (searchDirs != null) {
            for (Path d : searchDirs) {
                if (d != null) {
                    dirs.add(d.toAbsolutePath().normalize());
                }
            }
        }
        if (dirs.isEmpty()) {
            dirs.add(Path.of(DEFAULT_SCHEMATICS_REL_DIR).toAbsolutePath().normalize());
        }

        List<Path> files = SchematicData.listAvailable(dirs.toArray(Path[]::new));
        JsonArray arr = new JsonArray();

        for (Path file : files) {
            String fmt = SchematicData.detectFormat(file);
            String fileName = file.getFileName() != null ? file.getFileName().toString() : "";
            String normPath = file.toString().replace('\\', '/');
            JsonObject item = new JsonObject();
            item.addProperty("name", SchematicData.baseName(file));
            item.addProperty("fileName", fileName);
            item.addProperty("path", normPath);
            item.addProperty("format", fmt);
            try {
                item.addProperty("sizeBytes", Files.size(file));
            } catch (IOException ignored) {
                item.addProperty("sizeBytes", 0L);
            }

            try {
                SchematicSpec spec = loadSchematic(file);
                if (spec.name() != null && !spec.name().isBlank()) {
                    item.addProperty("name", spec.name());
                }
                item.addProperty("width", spec.sizeX());
                item.addProperty("height", spec.sizeY());
                item.addProperty("length", spec.sizeZ());
                item.addProperty("sizeX", spec.sizeX());
                item.addProperty("sizeY", spec.sizeY());
                item.addProperty("sizeZ", spec.sizeZ());
                item.addProperty("blockCount", spec.blocks() != null ? spec.blocks().size() : 0);

                Map<String, Integer> bom = computeMaterialBom(spec);
                item.addProperty("uniqueMaterials", bom.size());
                item.add("materials", toJsonIntMap(bom, MAX_LIST_MATERIALS_SUMMARY));
                if (bom.size() > MAX_LIST_MATERIALS_SUMMARY) {
                    item.addProperty("materialsTruncated", true);
                }

                if (spec.metadata() != null) {
                    copyOptionalString(spec.metadata(), item, "title_it");
                    copyOptionalString(spec.metadata(), item, "category");
                    copyOptionalString(spec.metadata(), item, "description_it");
                }
            } catch (IOException e) {
                item.addProperty("parseError", e.getMessage() != null ? e.getMessage() : "parse failed");
            }
            arr.add(item);
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("count", arr.size());
        out.addProperty("dir", dirs.getFirst().toString().replace('\\', '/'));
        out.add("schematics", arr);
        return out;
    }

    /**
     * Resolves {@code <serverDir>/config/oalgomind/schematics} safely when a {@link ServerLevel}
     * is available, falling back to {@code config/oalgomind/schematics} relative to cwd.
     */
    public static Path resolveDefaultSaveDir(ServerLevel level) {
        if (level != null) {
            MinecraftServer server = level.getServer();
            if (server != null) {
                Path serverDir = server.getServerDirectory();
                if (serverDir != null) {
                    return serverDir.resolve("config").resolve("oalgomind").resolve("schematics")
                            .toAbsolutePath().normalize();
                }
            }
        }
        return Path.of(DEFAULT_SCHEMATICS_REL_DIR).toAbsolutePath().normalize();
    }

    /**
     * Resolves a schematic reference (absolute path, relative path, filename, or stem) across
     * configured server schematic directories and optional extra search dirs.
     */
    public static Path resolveSchematicPath(String nameOrPath, Path... extraDirs) throws IOException {
        if (nameOrPath == null || nameOrPath.isBlank()) {
            throw new IOException("Missing schematic name or path");
        }
        String trimmed = nameOrPath.trim();
        Path direct = Path.of(trimmed);
        if (Files.isRegularFile(direct)) {
            return direct.toAbsolutePath().normalize();
        }
        SchematicData data = new SchematicData();
        if (extraDirs != null) {
            for (Path d : extraDirs) {
                if (d != null) {
                    data.addSearchDir(d);
                }
            }
        }
        data.addSearchDir(Path.of(DEFAULT_SCHEMATICS_REL_DIR));
        data.addSearchDir(Path.of("schematics"));
        return data.resolve(trimmed);
    }

    /**
     * Unified schematic loader supporting {@code .json} (both palette-indexed JSON and blueprint
     * JSON with per-block {@code block} + {@code props}), {@code .nbt}, {@code .schem}, and
     * {@code .litematic}.
     */
    public static SchematicSpec loadSchematic(Path path) throws IOException {
        if (path == null) {
            throw new IOException("Schematic path is null");
        }
        if (!Files.isRegularFile(path)) {
            throw new FileNotFoundException("Schematic file not found: " + path);
        }
        String lower = path.getFileName() != null
                ? path.getFileName().toString().toLowerCase(Locale.ROOT)
                : "";
        if (lower.endsWith(".json")) {
            String text = Files.readString(path, StandardCharsets.UTF_8);
            return parseJsonBlueprint(text, SchematicData.baseName(path),
                    path.toAbsolutePath().normalize().toString());
        }
        return SchematicData.parse(path);
    }

    /**
     * Pure-Java JSON schematic parser supporting BOTH standard palette+blocks JSON
     * ({@code palette}, {@code p}/{@code state}, {@code size}) AND Python architectural blueprint
     * JSON ({@code blocks: [{x, y, z, block, props}]}, {@code width}/{@code height}/{@code depth}).
     */
    public static SchematicSpec parseJsonBlueprint(String json, String fallbackName, String pathStr)
            throws IOException {
        if (json == null || json.isBlank()) {
            throw new IOException("Empty JSON schematic");
        }
        JsonElement parsed;
        try {
            parsed = JsonParser.parseString(json);
        } catch (Exception e) {
            throw new IOException("Invalid JSON schematic: " + e.getMessage(), e);
        }
        if (!parsed.isJsonObject()) {
            throw new IOException("JSON schematic root must be an object");
        }
        JsonObject root = parsed.getAsJsonObject();

        String resolvedName = (root.has("name") && root.get("name").isJsonPrimitive())
                ? root.get("name").getAsString()
                : (fallbackName != null ? fallbackName : "");

        List<String> palette = new ArrayList<>();
        Map<String, Integer> paletteLookup = new LinkedHashMap<>();
        Map<Integer, Integer> spongePaletteMap = new HashMap<>();

        if (root.has("palette")) {
            JsonElement palEl = root.get("palette");
            if (palEl.isJsonArray()) {
                for (JsonElement pe : palEl.getAsJsonArray()) {
                    String st = parseJsonPaletteEntry(pe);
                    int idx = palette.size();
                    palette.add(st);
                    paletteLookup.putIfAbsent(st, idx);
                }
            } else if (palEl.isJsonObject()) {
                for (Map.Entry<String, JsonElement> e : palEl.getAsJsonObject().entrySet()) {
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
                    pIdx = resolveJsonPaletteRef(arr.get(3), null, palette, paletteLookup, spongePaletteMap);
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

                    JsonObject inlineProps = readInlinePropsObject(bo);
                    JsonElement ref = firstPresent(bo, "p", "paletteIndex", "state", "block", "id", "name");
                    pIdx = resolveJsonPaletteRef(ref, inlineProps, palette, paletteLookup, spongePaletteMap);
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

        if (root.has("blockEntities") && root.get("blockEntities").isJsonObject()) {
            for (Map.Entry<String, JsonElement> e : root.getAsJsonObject("blockEntities").entrySet()) {
                if (!e.getValue().isJsonNull()) {
                    blockEntities.put(e.getKey(),
                            e.getValue().isJsonPrimitive() ? e.getValue().getAsString() : e.getValue().toString());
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
                sizeX = JsonUtil.getInt(so, "x", 0);
                sizeY = JsonUtil.getInt(so, "y", 0);
                sizeZ = JsonUtil.getInt(so, "z", 0);
            }
        }
        if (sizeX <= 0) {
            sizeX = JsonUtil.getInt(root, "sizeX", JsonUtil.getInt(root, "width", 0));
        }
        if (sizeY <= 0) {
            sizeY = JsonUtil.getInt(root, "sizeY", JsonUtil.getInt(root, "height", 0));
        }
        if (sizeZ <= 0) {
            sizeZ = JsonUtil.getInt(root, "sizeZ",
                    JsonUtil.getInt(root, "length", JsonUtil.getInt(root, "depth", 0)));
        }
        if ((sizeX <= 0 || sizeY <= 0 || sizeZ <= 0) && maxX >= 0 && maxY >= 0 && maxZ >= 0) {
            sizeX = Math.max(sizeX, maxX + 1);
            sizeY = Math.max(sizeY, maxY + 1);
            sizeZ = Math.max(sizeZ, maxZ + 1);
        }

        JsonObject metadata = (root.has("metadata") && root.get("metadata").isJsonObject())
                ? root.getAsJsonObject("metadata").deepCopy()
                : new JsonObject();
        copyOptionalString(root, metadata, "title_it");
        copyOptionalString(root, metadata, "category");
        copyOptionalString(root, metadata, "description_it");
        copyOptionalString(root, metadata, "door_facing");
        if (root.has("bed_slots") && root.get("bed_slots").isJsonArray()) {
            metadata.add("bed_slots", root.getAsJsonArray("bed_slots").deepCopy());
        }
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

    // =========================================================================
    // 3. Master Block-State & Orientation Placement (placeOrientedBlock)
    // =========================================================================

    /**
     * Convenience server-level oriented block placement (no rotation/mirror, replaces fragile foliage).
     */
    public static PlacementResult placeOrientedBlock(
            ServerLevel level,
            BlockPos pos,
            String blockStateSpec
    ) {
        return placeOrientedBlock(level, pos, blockStateSpec, null, Rotation.NONE, Mirror.NONE, true);
    }

    /**
     * Master server-level block-state &amp; orientation placer supporting:
     * <ul>
     *   <li><b>Stairs</b>: {@code facing}, {@code half}, {@code shape}, {@code waterlogged=false}</li>
     *   <li><b>Slabs</b>: {@code type=bottom|top|double} (also maps shorthand {@code half}), {@code waterlogged=false}</li>
     *   <li><b>Doors</b>: atomic {@code half=lower} + {@code half=upper} with {@code facing}, {@code hinge}, {@code open}</li>
     *   <li><b>Beds</b>: atomic {@code part=foot} + {@code part=head} with {@code facing} (works regardless of which end is placed first!)</li>
     *   <li><b>Chests / Furnaces / Barrels / Crafting Tables</b>: {@code facing}, {@code type}, {@code waterlogged=false}</li>
     *   <li><b>Torches / Wall Torches / Lanterns</b>: wall-torch promotion &amp; sturdy support fallback, {@code hanging}</li>
     *   <li><b>Logs / Pillars</b>: {@code axis=x|y|z}</li>
     *   <li><b>Glass Panes / Fences / Walls / Trapdoors</b>: live neighbor connections &amp; exact {@code facing}/{@code half}/{@code open}</li>
     * </ul>
     */
    public static PlacementResult placeOrientedBlock(
            ServerLevel level,
            BlockPos pos,
            String blockStateSpec,
            Map<String, String> extraProps,
            Rotation rotation,
            Mirror mirror,
            boolean allowReplaceFoliage
    ) {
        if (level == null || pos == null || blockStateSpec == null || blockStateSpec.isBlank()) {
            return PlacementResult.failure(blockStateSpec, pos, "INVALID_ARG");
        }
        if (!level.isLoaded(pos)) {
            return PlacementResult.failure(blockStateSpec, pos, "CHUNK_UNLOADED");
        }

        OrientedBlockSpec spec = parseOrientedBlock(blockStateSpec, extraProps);
        if (SchematicData.isAir(spec.blockId())) {
            return PlacementResult.matching("minecraft:air", "minecraft:air", pos);
        }

        Rotation safeRot = rotation != null ? rotation : Rotation.NONE;
        Mirror safeMir = mirror != null ? mirror : Mirror.NONE;

        BlockState resolved = buildTargetBlockState(level, pos, spec, safeRot, safeMir);
        if (resolved == null || resolved.isAir()) {
            return PlacementResult.failure(spec.blockId(), pos, "UNKNOWN_BLOCK");
        }

        // Handle 2-block Doors (atomic lower + upper halves).
        if (resolved.getBlock() instanceof DoorBlock) {
            return placeDoorAtomically(level, pos, spec, resolved, allowReplaceFoliage);
        }

        // Handle 2-block Beds (atomic foot + head parts).
        if (resolved.getBlock() instanceof AbstractBedBlock) {
            return placeBedAtomically(level, pos, spec, resolved, allowReplaceFoliage);
        }

        // Handle Wall Torches / Floor Torches with sturdy support verification.
        if (spec.kind() == BlockPlacementKind.TORCH_OR_LANTERN) {
            resolved = adjustTorchOrLanternSupport(level, pos, spec, resolved);
        }

        // Check if target already matches desired state.
        BlockState existing = level.getBlockState(pos);
        if (existing.equals(resolved)) {
            return PlacementResult.matching(spec.blockId(), serializeBlockState(existing), pos);
        }

        // Clear replaceable foliage if allowed.
        if (!existing.isAir() && allowReplaceFoliage && isClearableFoliage(level, pos, existing)) {
            level.setBlock(pos, Blocks.AIR.defaultBlockState(), Block.UPDATE_CLIENTS);
        }

        // Auto-connect panes, iron bars, fences, walls, and unshaped stairs to live neighbors.
        boolean hasExplicitShapeOrConn = hasExplicitConnectionProps(spec.properties());
        BlockState toPlace = resolved;
        if (shouldAutoConnectToNeighbors(toPlace, hasExplicitShapeOrConn)) {
            BlockState updated = Block.updateFromNeighbourShapes(toPlace, level, pos);
            if (updated != null && !updated.isAir()) {
                toPlace = forceDryIfWaterloggable(updated);
            }
        }

        int flags = hasExplicitShapeOrConn
                ? (Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE)
                : Block.UPDATE_ALL;
        boolean ok = level.setBlock(pos, toPlace, flags);
        BlockState actual = level.getBlockState(pos);
        if (!ok && actual.getBlock() != toPlace.getBlock()) {
            return PlacementResult.failure(spec.blockId(), pos, "SETBLOCK_REJECTED");
        }
        level.sendBlockUpdated(pos, existing, actual, Block.UPDATE_CLIENTS);
        return PlacementResult.success(spec.blockId(), serializeBlockState(actual), pos, null, spec.itemCost());
    }

    /**
     * Companion-embodied oriented placement: checks &amp; pulls required items from Azy's inventory
     * (and nearby containers within 8 blocks when {@code autoSupplyFromInventory == true}), swaps
     * the item into her hotbar, faces {@code pos}, steps clear if overlapping, places the oriented
     * block, consumes the exact survival item cost, plays MC 26.4 block place sound, and triggers
     * the {@code work_place_block} animation!
     */
    public static PlacementResult placeOrientedBlock(
            OalgoCompanionEntity companion,
            ServerLevel level,
            BlockPos pos,
            String blockStateSpec,
            Map<String, String> extraProps,
            boolean autoSupplyFromInventory
    ) {
        return placeOrientedBlock(
                companion, level, pos, blockStateSpec, extraProps,
                Rotation.NONE, Mirror.NONE, autoSupplyFromInventory, null);
    }

    /**
     * Full companion-embodied oriented placement with rotation, mirror, and container-supply anchor.
     */
    public static PlacementResult placeOrientedBlock(
            OalgoCompanionEntity companion,
            ServerLevel level,
            BlockPos pos,
            String blockStateSpec,
            Map<String, String> extraProps,
            Rotation rotation,
            Mirror mirror,
            boolean autoSupplyFromInventory,
            BlockPos supplyAnchor
    ) {
        if (companion == null || level == null || pos == null) {
            return PlacementResult.failure(blockStateSpec, pos, "INVALID_ARG");
        }
        OrientedBlockSpec spec = parseOrientedBlock(blockStateSpec, extraProps);
        if (SchematicData.isAir(spec.blockId())) {
            return PlacementResult.matching("minecraft:air", "minecraft:air", pos);
        }

        // Fast-path: if exact block or secondary half is already placed, skip without consuming items!
        BlockState preResolved = buildTargetBlockState(level, pos, spec,
                rotation != null ? rotation : Rotation.NONE,
                mirror != null ? mirror : Mirror.NONE);
        if (preResolved == null || preResolved.isAir()) {
            return PlacementResult.failure(spec.blockId(), pos, "UNKNOWN_BLOCK");
        }
        if (isAlreadyPlacedMatching(level, pos, spec, preResolved)) {
            return PlacementResult.matching(spec.blockId(), serializeBlockState(level.getBlockState(pos)), pos);
        }

        int cost = computeRequiredItemCostForPlacement(level, pos, spec, preResolved);
        if (autoSupplyFromInventory && cost > 0) {
            boolean prepared = prepareInventoryForPlacement(
                    companion, level, spec.itemId(), spec.blockId(), cost,
                    supplyAnchor != null ? supplyAnchor : pos);
            if (!prepared) {
                return PlacementResult.failure(spec.blockId(), pos, "MISSING_MATERIAL:" + spec.itemId());
            }
        } else {
            // Even in non-consuming mode, visually hold matching item if Azy happens to carry it.
            int visualSlot = findInventorySlotForBlockOrItem(companion.getInventory(), spec.itemId(), spec.blockId());
            if (visualSlot >= 0) {
                swapToSelectedHotbar(companion, visualSlot);
                companion.syncEquipmentFromInventory();
            }
        }

        // Anti-self-trap guard: nudge companion clear if she physically overlaps targetPos (or 2nd half of door/bed).
        nudgeCompanionClearOfPos(companion, level, pos);
        if (preResolved.getBlock() instanceof DoorBlock) {
            BlockPos lowerPos = preResolved.getValue(DoorBlock.HALF) == DoubleBlockHalf.UPPER ? pos.below() : pos;
            nudgeCompanionClearOfPos(companion, level, lowerPos);
            nudgeCompanionClearOfPos(companion, level, lowerPos.above());
        } else if (preResolved.getBlock() instanceof AbstractBedBlock) {
            Direction facing = preResolved.getValue(HorizontalDirectionalBlock.FACING);
            BlockPos footPos = preResolved.getValue(AbstractBedBlock.PART) == BedPart.HEAD
                    ? pos.relative(facing.getOpposite()) : pos;
            nudgeCompanionClearOfPos(companion, level, footPos);
            nudgeCompanionClearOfPos(companion, level, footPos.relative(facing));
        }
        companion.getLookControl().setLookAt(pos.getX() + 0.5, pos.getY() + 0.5, pos.getZ() + 0.5);

        PlacementResult placed = placeOrientedBlock(
                level, pos, blockStateSpec, extraProps, rotation, mirror, true);
        if (!placed.ok()) {
            return placed;
        }

        int consumed = 0;
        if (!placed.alreadyMatching() && autoSupplyFromInventory && cost > 0) {
            consumed = consumeFromCompanionInventory(companion, spec.itemId(), spec.blockId(), cost);
            companion.syncEquipmentFromInventory();
        }

        if (!placed.alreadyMatching()) {
            playPlaceSound(level, pos, level.getBlockState(pos));
            triggerPlaceBlockAnimation(companion);
        }

        return new PlacementResult(
                placed.ok(),
                placed.alreadyMatching(),
                placed.placedSecondaryHalf(),
                placed.blockId(),
                placed.placedState(),
                placed.primaryPos(),
                placed.secondaryPos(),
                consumed,
                placed.error()
        );
    }

    // =========================================================================
    // 4. Companion Master Schematic Builder (buildSchematic)
    // =========================================================================

    /**
     * Drop-in replacement for {@code CompanionActionExecutor.buildSchematic} with default survival
     * inventory supply ({@code autoSupplyFromInventory=true}) and no palette overrides.
     */
    public static JsonObject buildSchematic(
            OalgoCompanionEntity companion,
            String nameOrPath,
            BlockPos originPos,
            boolean dryRun
    ) {
        return buildSchematic(companion, nameOrPath, originPos, dryRun, null, true, "NONE", "NONE");
    }

    /**
     * Companion master schematic builder with optional {@code paletteOverrides} and
     * {@code autoSupplyFromInventory}.
     */
    public static JsonObject buildSchematic(
            OalgoCompanionEntity companion,
            String nameOrPath,
            BlockPos originPos,
            boolean dryRun,
            Map<String, String> paletteOverrides,
            boolean autoSupplyFromInventory
    ) {
        return buildSchematic(
                companion, nameOrPath, originPos, dryRun, paletteOverrides, autoSupplyFromInventory, "NONE", "NONE");
    }

    /**
     * Full companion master schematic builder with bottom-up outside-in layer ordering, pre-build
     * footprint foliage clearing, safe dry perimeter stand positioning, oriented block placement,
     * {@code work_place_block} animation, optional palette substitution, rotation/mirror, and
     * {@code autoSupplyFromInventory}.
     */
    public static JsonObject buildSchematic(
            OalgoCompanionEntity companion,
            String nameOrPath,
            BlockPos originPos,
            boolean dryRun,
            Map<String, String> paletteOverrides,
            boolean autoSupplyFromInventory,
            String rotationName,
            String mirrorName
    ) {
        return buildSchematic(
                companion, nameOrPath, originPos, dryRun,
                paletteOverrides, autoSupplyFromInventory, rotationName, mirrorName, true);
    }

    public static JsonObject buildSchematic(
            OalgoCompanionEntity companion,
            String nameOrPath,
            BlockPos originPos,
            boolean dryRun,
            Map<String, String> paletteOverrides,
            boolean autoSupplyFromInventory,
            String rotationName,
            String mirrorName,
            boolean allowMaterialSubstitution
    ) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return err("build_schematic", "Missing companion or server level");
        }
        if (nameOrPath == null || nameOrPath.isBlank()) {
            return err("build_schematic", "Missing schematic name or path");
        }

        SchematicSpec rawSpec;
        Path resolved;
        try {
            Path serverSchemDir = resolveDefaultSaveDir(level);
            resolved = resolveSchematicPath(nameOrPath.trim(), serverSchemDir);
            rawSpec = loadSchematic(resolved);
        } catch (IOException e) {
            return err("build_schematic", "Failed to load schematic '" + nameOrPath + "': " + e.getMessage());
        }

        SchematicSpec spec = (paletteOverrides != null && !paletteOverrides.isEmpty())
                ? applyPaletteOverrides(rawSpec, paletteOverrides)
                : rawSpec;

        String normRot = normalizeRotationKey(rotationName);
        String normMir = normalizeMirrorKey(mirrorName);
        Rotation mcRot = toMcRotation(normRot);
        Mirror mcMir = toMcMirror(normMir);

        BlockPos origin = originPos != null ? originPos : companion.blockPosition().offset(2, 0, 2);
        Map<String, Integer> bom = computeMaterialBom(spec);
        Map<String, Integer> missing = autoSupplyFromInventory
                ? computeMissingBomWithNearbyContainers(companion, level, origin, bom)
                : Collections.emptyMap();

        List<BlockEntry> orderedEntries = orderBuildLayersOutsideIn(spec);
        List<String> palette = spec.palette() != null ? spec.palette() : Collections.emptyList();
        List<BuildStep> steps = new ArrayList<>(orderedEntries.size());
        int minX = Integer.MAX_VALUE;
        int minY = Integer.MAX_VALUE;
        int minZ = Integer.MAX_VALUE;
        int maxX = Integer.MIN_VALUE;
        int maxY = Integer.MIN_VALUE;
        int maxZ = Integer.MIN_VALUE;

        for (BlockEntry entry : orderedEntries) {
            String stateStr = palette.get(entry.paletteIndex());
            OrientedBlockSpec obSpec = parseOrientedBlock(stateStr, null);
            int[] rel = transformRelativePos(entry.x(), entry.y(), entry.z(), normRot, normMir);
            BlockPos worldPos = origin.offset(rel[0], rel[1], rel[2]);
            minX = Math.min(minX, worldPos.getX());
            minY = Math.min(minY, worldPos.getY());
            minZ = Math.min(minZ, worldPos.getZ());
            maxX = Math.max(maxX, worldPos.getX());
            maxY = Math.max(maxY, worldPos.getY());
            maxZ = Math.max(maxZ, worldPos.getZ());
            steps.add(new BuildStep(entry.x(), entry.y(), entry.z(), worldPos, stateStr, obSpec));
        }

        BlockPos boundsMin = steps.isEmpty() ? origin : new BlockPos(minX, minY, minZ);
        BlockPos boundsMax = steps.isEmpty() ? origin : new BlockPos(maxX, maxY, maxZ);

        JsonObject summary = ok("build_schematic", dryRun
                ? "Dry-run plan ready (" + steps.size() + " blocks, bottom-up outside-in)"
                : "Queued schematic build (" + steps.size() + " blocks, bottom-up outside-in)");
        summary.addProperty("name", spec.name());
        summary.addProperty("path", resolved.toString().replace('\\', '/'));
        summary.addProperty("dryRun", dryRun);
        summary.addProperty("width", spec.sizeX());
        summary.addProperty("height", spec.sizeY());
        summary.addProperty("length", spec.sizeZ());
        summary.addProperty("totalBlocks", steps.size());
        summary.addProperty("originX", origin.getX());
        summary.addProperty("originY", origin.getY());
        summary.addProperty("originZ", origin.getZ());
        summary.addProperty("rotation", normRot);
        summary.addProperty("mirror", normMir);
        summary.addProperty("autoSupplyFromInventory", autoSupplyFromInventory);
        summary.addProperty("allowMaterialSubstitution", allowMaterialSubstitution);
        summary.addProperty("ordering", "bottom_up_outside_in");
        summary.add("bom", toJsonIntMap(bom, 0));
        summary.add("materials", toJsonIntMap(bom, 0));
        summary.add("missing", toJsonIntMap(missing, 0));
        if (dryRun) {
            return summary;
        }

        if (steps.isEmpty()) {
            summary.addProperty("placed", 0);
            summary.addProperty("skipped", 0);
            return summary;
        }

        int[] cursor = {0};
        int[] placed = {0};
        int[] skippedMatching = {0};
        int[] skippedMissing = {0};
        int[] failed = {0};
        int[] foliageCleared = {0};
        int[] placeCooldown = {0};
        int[] lastCursorForTimer = {-1};
        boolean[] footprintCleared = {false};
        long[] blockStartMs = {System.currentTimeMillis()};
        BlockPos[] standSpot = {null};
        Map<String, Integer> missingRuntime = new LinkedHashMap<>();
        Map<String, String> substitutionsUsed = new LinkedHashMap<>();
        Map<String, Integer> remainingNeededByItem = new HashMap<>(bom);
        Set<String> storageEmptyCache = new HashSet<>();
        int total = steps.size();

        String taskId = CompanionTaskQueue.get(companion).replace("build_schematic", 15, nowMs -> {
            if (companion.isRemoved() || !companion.isAlive()) {
                return CompanionTaskQueue.StepOutcome.failed("Companion removed or dead", cursor[0], total, "Idle");
            }

            // First tick: clear replaceable foliage in the schematic footprint so foundations sit cleanly.
            if (!footprintCleared[0]) {
                footprintCleared[0] = true;
                foliageCleared[0] = clearFootprintFoliage(level, boundsMin, boundsMax);
            }

            if (cursor[0] >= total) {
                CompanionPathNavigator.stop(companion);
                return buildCompletionOutcome(
                        spec.name(),
                        placed[0],
                        skippedMatching[0],
                        skippedMissing[0],
                        failed[0],
                        foliageCleared[0],
                        total,
                        missingRuntime
                );
            }

            if (placeCooldown[0] > 0) {
                placeCooldown[0]--;
                return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                        "Building " + spec.name() + " (" + cursor[0] + "/" + total + ")");
            }

            // Fast-skip up to 16 already-matching or unloaded steps per tick without walking.
            int skippedFast = 0;
            while (cursor[0] < total && skippedFast < 16) {
                BuildStep step = steps.get(cursor[0]);
                if (!level.isLoaded(step.worldPos())) {
                    cursor[0]++;
                    failed[0]++;
                    skippedFast++;
                    continue;
                }
                BlockState targetState = buildTargetBlockState(level, step.worldPos(), step.spec(), mcRot, mcMir);
                if (targetState == null || targetState.isAir()) {
                    cursor[0]++;
                    failed[0]++;
                    skippedFast++;
                    continue;
                }
                if (isAlreadyPlacedMatching(level, step.worldPos(), step.spec(), targetState)) {
                    remainingNeededByItem.computeIfPresent(step.spec().itemId(),
                            (k, v) -> Math.max(0, v - Math.max(1, step.spec().itemCost())));
                    cursor[0]++;
                    skippedMatching[0]++;
                    skippedFast++;
                    continue;
                }
                break;
            }
            if (cursor[0] >= total) {
                return CompanionTaskQueue.StepOutcome.running(0.99, total, total,
                        "Finishing " + spec.name());
            }

            BuildStep step = steps.get(cursor[0]);
            BlockPos targetPos = step.worldPos();
            String effectiveStateStr = step.stateStr();

            // Check inventory/nearby-storage availability before walking across the build site.
            if (autoSupplyFromInventory) {
                BlockState preview = buildTargetBlockState(level, targetPos, step.spec(), mcRot, mcMir);
                int need = computeRequiredItemCostForPlacement(level, targetPos, step.spec(), preview);
                if (need > 0) {
                    String itemId = step.spec().itemId();
                    String blockId = step.spec().blockId();
                    int have = countInCompanionInventory(companion.getInventory(), itemId, blockId);
                    if (have < need && !storageEmptyCache.contains(itemId)) {
                        int remainingNeededForItem = Math.max(need, remainingNeededByItem.getOrDefault(itemId, need));
                        int moved = 0;
                        try {
                            JsonObject w = CompanionStorageNetworkBridge.withdrawFromNearbyStorage(
                                    companion, itemId, Math.min(64, remainingNeededForItem), 16, null);
                            moved = (w != null && w.has("moved")) ? w.get("moved").getAsInt() : 0;
                        } catch (Throwable ignored) {
                            moved = 0;
                        }
                        have = countInCompanionInventory(companion.getInventory(), itemId, blockId);
                        if (moved <= 0 && have < need) {
                            storageEmptyCache.add(itemId);
                        }
                    }
                    if (have < need && allowMaterialSubstitution) {
                        String subBlockId = findBestSubstituteBlockId(companion.getInventory(), blockId, true);
                        if (subBlockId != null) {
                            effectiveStateStr = adaptStateForSubstitute(step.spec(), subBlockId);
                            substitutionsUsed.putIfAbsent(blockId, subBlockId);
                            have = countInCompanionInventory(companion.getInventory(), subBlockId, subBlockId);
                        }
                    }
                    if (have < need) {
                        remainingNeededByItem.computeIfPresent(itemId, (k, v) -> Math.max(0, v - need));
                        missingRuntime.merge(itemId, need, Integer::sum);
                        skippedMissing[0]++;
                        cursor[0]++;
                        return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                                "Missing " + itemId + " (" + cursor[0] + "/" + total + ")");
                    }
                }
            }

            if (lastCursorForTimer[0] != cursor[0]) {
                lastCursorForTimer[0] = cursor[0];
                blockStartMs[0] = nowMs;
                standSpot[0] = findPerimeterStandPos(
                        level, targetPos, boundsMin, boundsMax, companion.blockPosition(), BUILD_REACH);
            }

            double eyeDistSq = companion.getEyePosition().distanceToSqr(Vec3.atCenterOf(targetPos));
            boolean timedOut = (nowMs - blockStartMs[0]) > 14_000L;
            if (timedOut && eyeDistSq > (BUILD_REACH + 1.5) * (BUILD_REACH + 1.5)) {
                failed[0]++;
                cursor[0]++;
                return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                        "Skipping unreachable block (" + cursor[0] + "/" + total + ")");
            }

            if (!timedOut && eyeDistSq > BUILD_REACH_SQ) {
                BlockPos navGoal = standSpot[0] != null ? standSpot[0] : targetPos;
                CompanionPathNavigator.NavResult navRes = CompanionPathNavigator.moveTo(
                        companion, navGoal.getX() + 0.5, navGoal.getY(), navGoal.getZ() + 0.5, 1.28, 1.5);
                if (navRes == CompanionPathNavigator.NavResult.FAILED) {
                    // Recompute perimeter stand spot once from current location; if still unreachable, skip.
                    BlockPos alt = CompanionPathNavigator.findBestStandPosNear(
                            level, targetPos, companion.blockPosition(), BUILD_REACH);
                    if (alt != null && !alt.equals(standSpot[0])) {
                        standSpot[0] = alt;
                        return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                                "Rerouting perimeter y=" + step.localY() + " (" + cursor[0] + "/" + total + ")");
                    }
                    failed[0]++;
                    cursor[0]++;
                    return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                            "Skipping blocked spot (" + cursor[0] + "/" + total + ")");
                }
                return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                        "Moving to layer y=" + step.localY() + " (" + cursor[0] + "/" + total + ")");
            }

            CompanionPathNavigator.stop(companion);
            PlacementResult res = placeOrientedBlock(
                    companion, level, targetPos, effectiveStateStr, null,
                    mcRot, mcMir, autoSupplyFromInventory, origin);
            if (res.ok()) {
                remainingNeededByItem.computeIfPresent(step.spec().itemId(),
                        (k, v) -> Math.max(0, v - Math.max(1, step.spec().itemCost())));
                if (res.alreadyMatching()) {
                    skippedMatching[0]++;
                } else {
                    placed[0]++;
                    placeCooldown[0] = 2;
                }
            } else if (res.error() != null && res.error().startsWith("MISSING_MATERIAL:")) {
                remainingNeededByItem.computeIfPresent(step.spec().itemId(),
                        (k, v) -> Math.max(0, v - Math.max(1, step.spec().itemCost())));
                missingRuntime.merge(step.spec().itemId(), Math.max(1, step.spec().itemCost()), Integer::sum);
                skippedMissing[0]++;
            } else {
                failed[0]++;
            }
            cursor[0]++;
            return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                    "Building " + spec.name() + " y=" + step.localY() + " (" + cursor[0] + "/" + total + ")");
        });

        summary.addProperty("taskId", taskId);
        return summary;
    }

    // =========================================================================
    // 5. Pure-Java Helpers (100% Unit-Testable Offline Without Booting MC)
    // =========================================================================

    private static final Set<String> INTERCHANGEABLE_STONE_PATHS = Set.of(
            "cobblestone", "stone", "stone_bricks", "mossy_stone_bricks", "cracked_stone_bricks",
            "smooth_stone", "cobbled_deepslate", "deepslate", "deepslate_bricks", "deepslate_tiles",
            "polished_deepslate", "basalt", "smooth_basalt", "polished_basalt", "vulcanized_basalt",
            "citadel_slate_block", "citadel_slate_tiles", "andesite", "polished_andesite",
            "diorite", "polished_diorite", "granite", "polished_granite", "tuff",
            "blackstone", "polished_blackstone", "polished_blackstone_bricks",
            "sandstone", "smooth_sandstone", "cut_sandstone", "bricks", "mud_bricks",
            "quartz_block", "smooth_quartz", "quartz_bricks", "quartz_pillar",
            "black_latex_block", "glossy_latex_tile", "latex_tiles", "latex_panel",
            "basalt_casing", "hyperflux_alloy_casing", "obsidianic_steel_block",
            "andesite_casing", "brass_casing", "copper_casing"
    );

    private static final Set<String> INTERCHANGEABLE_LIGHT_PATHS = Set.of(
            "torch", "wall_torch", "soul_torch", "soul_wall_torch",
            "lantern", "soul_lantern", "sea_lantern", "glowstone", "shroomlight", "redstone_lamp"
    );

    private static final Set<String> DOWNGRADE_STRIP_PROPS = Set.of(
            "facing", "half", "shape", "type", "axis", "north", "south", "east", "west",
            "open", "hinge", "in_wall", "up"
    );

    /**
     * Classifies a block ID into its interchangeable architectural material family,
     * or {@code null} for non-interchangeable / air / mushroom blocks.
     */
    public static String classifyMaterialFamily(String rawBlockId) {
        String bid = normalizeBlockId(rawBlockId);
        if (bid.isEmpty() || SchematicData.isAir(bid)) {
            return null;
        }
        int colon = bid.indexOf(':');
        String path = colon >= 0 ? bid.substring(colon + 1) : bid;
        if (path.contains("mushroom") || path.contains("fungus")) {
            return null;
        }
        if (path.endsWith("_planks") || path.equals("planks")) {
            return "planks";
        }
        if (path.endsWith("_log") || path.endsWith("_stem") || path.endsWith("_wood") || path.endsWith("_hyphae")) {
            return "log";
        }
        if (path.endsWith("_stairs")) {
            return "stairs";
        }
        if (path.endsWith("_slab")) {
            return "slab";
        }
        if (path.endsWith("_fence_gate")) {
            return "fence_gate";
        }
        if (path.endsWith("_fence")) {
            return "fence";
        }
        if (path.endsWith("_wall")) {
            return "wall";
        }
        if (path.endsWith("_trapdoor")) {
            return "trapdoor";
        }
        if (path.endsWith("_door")) {
            return "door";
        }
        if (path.contains("glass_pane")) {
            return "glass_pane";
        }
        if (path.contains("glass") && !path.contains("bottle")) {
            return "glass_full";
        }
        if (path.endsWith("_bed")) {
            return "bed";
        }
        if (path.endsWith("_carpet")) {
            return "carpet";
        }
        if (INTERCHANGEABLE_LIGHT_PATHS.contains(path) || path.endsWith("_lamp")) {
            return "light";
        }
        if (INTERCHANGEABLE_STONE_PATHS.contains(path)
                || path.endsWith("_bricks") || path.endsWith("_tiles")
                || path.endsWith("_basalt") || path.endsWith("_stone")
                || path.endsWith("_concrete") || path.endsWith("_terracotta")
                || path.endsWith("_casing")) {
            return "stone_solid";
        }
        return null;
    }

    /**
     * Returns {@code true} if {@code candidateBlockId} can cleanly substitute {@code requiredBlockId}.
     */
    public static boolean areMaterialsInterchangeable(
            String requiredBlockId,
            String candidateBlockId,
            boolean allowStructuralFallback
    ) {
        String reqFam = classifyMaterialFamily(requiredBlockId);
        String candFam = classifyMaterialFamily(candidateBlockId);
        if (reqFam == null || candFam == null) {
            return false;
        }
        if (reqFam.equals(candFam)) {
            return true;
        }
        if (!allowStructuralFallback) {
            return false;
        }
        return switch (reqFam) {
            case "stone_solid" -> candFam.equals("planks") || candFam.equals("log");
            case "planks" -> candFam.equals("stone_solid") || candFam.equals("log");
            case "log" -> candFam.equals("planks") || candFam.equals("stone_solid");
            case "stairs", "slab", "wall", "fence" -> candFam.equals("planks") || candFam.equals("stone_solid");
            case "glass_pane" -> candFam.equals("glass_full");
            default -> false;
        };
    }

    private static String findBestSubstituteBlockId(
            CompanionInventory inv,
            String requiredBlockId,
            boolean allowStructuralFallback
    ) {
        if (inv == null) {
            return null;
        }
        String reqFam = classifyMaterialFamily(requiredBlockId);
        if (reqFam == null) {
            return null;
        }
        Map<String, Integer> sameFamilyCounts = new HashMap<>();
        Map<String, Integer> fallbackCounts = new HashMap<>();
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (st.isEmpty() || !(st.getItem() instanceof net.minecraft.world.item.BlockItem bi)) {
                continue;
            }
            if (bi.getBlock() == Blocks.AIR) {
                continue;
            }
            Identifier bidKey = BuiltInRegistries.BLOCK.getKey(bi.getBlock());
            if (bidKey == null) {
                continue;
            }
            String candId = bidKey.toString();
            String candFam = classifyMaterialFamily(candId);
            if (candFam == null) {
                continue;
            }
            if (reqFam.equals(candFam)) {
                sameFamilyCounts.merge(candId, st.getCount(), Integer::sum);
            } else if (allowStructuralFallback && areMaterialsInterchangeable(requiredBlockId, candId, true)) {
                fallbackCounts.merge(candId, st.getCount(), Integer::sum);
            }
        }
        Map<String, Integer> chosen = !sameFamilyCounts.isEmpty() ? sameFamilyCounts : fallbackCounts;
        String bestId = null;
        int bestCount = 0;
        for (Map.Entry<String, Integer> e : chosen.entrySet()) {
            if (e.getValue() > bestCount) {
                bestCount = e.getValue();
                bestId = e.getKey();
            }
        }
        return bestId;
    }

    private static String adaptStateForSubstitute(OrientedBlockSpec origSpec, String subBlockId) {
        String reqFam = classifyMaterialFamily(origSpec.blockId());
        String subFam = classifyMaterialFamily(subBlockId);
        Map<String, String> props = new TreeMap<>(origSpec.properties());
        props.remove("waterlogged");
        if (reqFam == null || !reqFam.equals(subFam)) {
            for (String strip : DOWNGRADE_STRIP_PROPS) {
                props.remove(strip);
            }
        }
        return formatBlockState(subBlockId, props);
    }

    /**
     * Sanitizes a schematic name into a safe lowercase filename stem (no traversal or OS-illegal chars).
     */
    public static String sanitizeSchematicName(String rawName) {
        if (rawName == null || rawName.isBlank()) {
            return "captured_schematic";
        }
        String trimmed = rawName.trim().toLowerCase(Locale.ROOT);
        if (trimmed.endsWith(".json") || trimmed.endsWith(".nbt")
                || trimmed.endsWith(".schem") || trimmed.endsWith(".litematic")) {
            int dot = trimmed.lastIndexOf('.');
            if (dot > 0) {
                trimmed = trimmed.substring(0, dot);
            }
        }
        StringBuilder sb = new StringBuilder(trimmed.length());
        boolean lastUnderscore = false;
        for (int i = 0; i < trimmed.length(); i++) {
            char c = trimmed.charAt(i);
            boolean valid = (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-' || c == '_';
            if (valid) {
                sb.append(c);
                lastUnderscore = (c == '_');
            } else if (!lastUnderscore && sb.length() > 0) {
                sb.append('_');
                lastUnderscore = true;
            }
        }
        String cleaned = sb.toString().replaceAll("^[_-]+|[_-]+$", "");
        if (cleaned.isEmpty()) {
            return "captured_schematic";
        }
        return cleaned.length() > MAX_SAFE_NAME_LEN ? cleaned.substring(0, MAX_SAFE_NAME_LEN) : cleaned;
    }

    /**
     * Clamps a 3D region safely up to {@value #MAX_CAPTURE_DIM}x{@value #MAX_CAPTURE_DIM}x{@value #MAX_CAPTURE_DIM}.
     * Returns {@code [minX, minY, minZ, clampedMaxX, clampedMaxY, clampedMaxZ]}.
     */
    public static int[] clampCaptureBounds(int x1, int y1, int z1, int x2, int y2, int z2) {
        int minX = Math.min(x1, x2);
        int minY = Math.min(y1, y2);
        int minZ = Math.min(z1, z2);
        int maxX = Math.min(Math.max(x1, x2), minX + MAX_CAPTURE_DIM - 1);
        int maxY = Math.min(Math.max(y1, y2), minY + MAX_CAPTURE_DIM - 1);
        int maxZ = Math.min(Math.max(z1, z2), minZ + MAX_CAPTURE_DIM - 1);
        return new int[]{minX, minY, minZ, maxX, maxY, maxZ};
    }

    /**
     * Normalizes a block ID or blockstate string to lowercase {@code namespace:path}, stripping
     * {@code [...]} properties and prefixing {@code minecraft:} when no namespace is present.
     */
    public static String normalizeBlockId(String raw) {
        String stripped = SchematicData.stripProperties(raw);
        if (stripped.isEmpty()) {
            return "";
        }
        String lower = stripped.toLowerCase(Locale.ROOT);
        return lower.indexOf(':') >= 0 ? lower : "minecraft:" + lower;
    }

    /**
     * Parses blockstate properties from {@code block[k1=v1,k2=v2]} into a sorted lowercase map.
     */
    public static Map<String, String> parseBlockStateProperties(String state) {
        if (state == null || state.isEmpty()) {
            return Collections.emptyMap();
        }
        int open = state.indexOf('[');
        int close = state.indexOf(']', open + 1);
        if (open < 0 || close <= open + 1) {
            return Collections.emptyMap();
        }
        String body = state.substring(open + 1, close);
        Map<String, String> props = new TreeMap<>();
        for (String pair : body.split(",")) {
            String trimmed = pair.trim();
            int eq = trimmed.indexOf('=');
            if (eq > 0 && eq < trimmed.length() - 1) {
                props.put(
                        trimmed.substring(0, eq).trim().toLowerCase(Locale.ROOT),
                        trimmed.substring(eq + 1).trim().toLowerCase(Locale.ROOT)
                );
            }
        }
        return props;
    }

    /**
     * Formats a canonical {@code namespace:path[k1=v1,k2=v2]} blockstate string with sorted keys.
     */
    public static String formatBlockState(String blockId, Map<String, String> properties) {
        String id = normalizeBlockId(blockId);
        if (id.isEmpty()) {
            return "minecraft:air";
        }
        if (properties == null || properties.isEmpty()) {
            return id;
        }
        TreeMap<String, String> sorted = new TreeMap<>();
        for (Map.Entry<String, String> e : properties.entrySet()) {
            if (e.getKey() != null && !e.getKey().isBlank() && e.getValue() != null && !e.getValue().isBlank()) {
                sorted.put(
                        e.getKey().trim().toLowerCase(Locale.ROOT),
                        e.getValue().trim().toLowerCase(Locale.ROOT));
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

    /**
     * Classifies a normalized block ID into its oriented placement category.
     */
    public static BlockPlacementKind classifyBlock(String rawBlockId) {
        String id = normalizeBlockId(rawBlockId);
        int colon = id.indexOf(':');
        String path = colon >= 0 ? id.substring(colon + 1) : id;

        if (path.endsWith("_stairs") || path.equals("stairs")) {
            return BlockPlacementKind.STAIR;
        }
        if (path.endsWith("_slab") || path.equals("slab")) {
            return BlockPlacementKind.SLAB;
        }
        if (path.endsWith("_trapdoor") || path.equals("trapdoor")) {
            return BlockPlacementKind.TRAPDOOR;
        }
        if (path.endsWith("_door") || path.equals("door")) {
            return BlockPlacementKind.DOOR;
        }
        if (path.endsWith("_bed") || path.equals("bed")) {
            return BlockPlacementKind.BED;
        }
        if (path.endsWith("_torch") || path.equals("torch")
                || path.endsWith("_lantern") || path.equals("lantern")) {
            return BlockPlacementKind.TORCH_OR_LANTERN;
        }
        if (path.equals("chest") || path.equals("trapped_chest") || path.equals("ender_chest")
                || path.endsWith("_chest") || path.equals("barrel") || path.endsWith("_barrel")
                || path.equals("furnace") || path.equals("blast_furnace") || path.equals("smoker")
                || path.endsWith("_furnace") || path.equals("crafting_table")
                || path.equals("smithing_table") || path.equals("cartography_table")
                || path.equals("fletching_table") || path.equals("loom") || path.equals("stonecutter")
                || path.equals("grindstone") || path.equals("lectern") || path.equals("enchanting_table")
                || path.contains("anvil") || path.contains("shulker_box") || path.equals("dispenser")
                || path.equals("dropper") || path.equals("hopper") || path.equals("crafter")) {
            return BlockPlacementKind.CONTAINER_OR_WORKSTATION;
        }
        if (path.endsWith("_log") || path.endsWith("_wood") || path.endsWith("_stem")
                || path.endsWith("_hyphae") || path.endsWith("_pillar") || path.equals("basalt")
                || path.equals("polished_basalt") || path.equals("deepslate") || path.equals("hay_block")
                || path.equals("bone_block") || path.equals("ochre_froglight")
                || path.equals("verdant_froglight") || path.equals("pearlescent_froglight")
                || path.equals("chain") || path.endsWith("_chain")) {
            return BlockPlacementKind.PILLAR_LOG;
        }
        if (path.endsWith("_pane") || path.equals("glass_pane") || path.equals("iron_bars")
                || path.endsWith("_bars") || path.endsWith("_fence") || path.endsWith("_fence_gate")
                || path.endsWith("_wall") || path.equals("fence") || path.equals("fence_gate")) {
            return BlockPlacementKind.PANE_OR_FENCE;
        }
        return BlockPlacementKind.STANDARD;
    }

    /**
     * Maps a block ID to its corresponding survival inventory item ID (e.g., {@code wall_torch}
     * -&gt; {@code torch}).
     */
    public static String mapBlockIdToItemId(String rawBlockId) {
        String id = normalizeBlockId(rawBlockId);
        String mapped = WALL_TORCH_TO_ITEM.get(id);
        if (mapped != null) {
            return mapped;
        }
        if (id.contains(":wall_")) {
            return id.replace(":wall_", ":");
        }
        if (id.contains("_wall_torch")) {
            return id.replace("_wall_torch", "_torch");
        }
        return id;
    }

    /**
     * Parses a raw blockstate string plus optional extra property map into a normalized
     * {@link OrientedBlockSpec} with slab {@code half->type} normalization, torch wall-promotion
     * awareness, {@code waterlogged=false} default, and accurate survival {@code itemCost}.
     */
    public static OrientedBlockSpec parseOrientedBlock(String rawState, Map<String, String> extraProps) {
        String baseId = normalizeBlockId(rawState);
        TreeMap<String, String> props = new TreeMap<>(parseBlockStateProperties(rawState));
        if (extraProps != null) {
            for (Map.Entry<String, String> e : extraProps.entrySet()) {
                if (e.getKey() != null && !e.getKey().isBlank() && e.getValue() != null && !e.getValue().isBlank()) {
                    props.put(
                            e.getKey().trim().toLowerCase(Locale.ROOT),
                            e.getValue().trim().toLowerCase(Locale.ROOT));
                }
            }
        }

        BlockPlacementKind kind = classifyBlock(baseId);

        // Normalize shorthand slab "half": "top"|"bottom" -> "type": "top"|"bottom".
        if (kind == BlockPlacementKind.SLAB && !props.containsKey("type") && props.containsKey("half")) {
            String half = props.remove("half");
            if ("top".equals(half) || "bottom".equals(half) || "double".equals(half)) {
                props.put("type", half);
            }
        }

        // Promote floor torch with explicit horizontal facing -> wall_torch for accurate placement!
        if (kind == BlockPlacementKind.TORCH_OR_LANTERN && FLOOR_TORCH_TO_WALL.containsKey(baseId)) {
            String facing = props.get("facing");
            if (isHorizontalDirection(facing)) {
                baseId = FLOOR_TORCH_TO_WALL.get(baseId);
            }
        }

        // Always keep waterlogged=false if specified or inherited so builds stay dry.
        if (props.containsKey("waterlogged")) {
            props.put("waterlogged", "false");
        }

        // Ensure sensible defaults for doors and beds if partially specified.
        if (kind == BlockPlacementKind.DOOR) {
            props.putIfAbsent("half", "lower");
            props.putIfAbsent("facing", "north");
            props.putIfAbsent("hinge", "left");
            props.putIfAbsent("open", "false");
        } else if (kind == BlockPlacementKind.BED) {
            props.putIfAbsent("part", "foot");
            props.putIfAbsent("facing", "north");
        }

        String itemId = mapBlockIdToItemId(baseId);
        int itemCost = (kind == BlockPlacementKind.SLAB && "double".equals(props.get("type"))) ? 2 : 1;
        return new OrientedBlockSpec(
                rawState != null ? rawState : baseId,
                baseId,
                Collections.unmodifiableMap(props),
                kind,
                itemId,
                itemCost
        );
    }

    /**
     * Computes the horizontal offset {@code [dx, 0, dz]} from a bed's {@code foot} block to its
     * {@code head} block (matching vanilla {@link AbstractBedBlock} where {@code facing} points
     * from foot toward head).
     */
    public static int[] computeBedHeadOffset(String facing) {
        String f = facing != null ? facing.trim().toLowerCase(Locale.ROOT) : "north";
        return switch (f) {
            case "south" -> new int[]{0, 0, 1};
            case "west" -> new int[]{-1, 0, 0};
            case "east" -> new int[]{1, 0, 0};
            default -> new int[]{0, 0, -1}; // north
        };
    }

    /**
     * Computes the horizontal offset {@code [dx, 0, dz]} from a bed's {@code head} block back to
     * its {@code foot} block.
     */
    public static int[] computeBedFootOffset(String facing) {
        int[] head = computeBedHeadOffset(facing);
        return new int[]{-head[0], 0, -head[2]};
    }

    /**
     * Offset {@code [0, 1, 0]} from a door's {@code lower} half to its {@code upper} half.
     */
    public static int[] computeDoorUpperOffset() {
        return new int[]{0, 1, 0};
    }

    /**
     * Computes a survival-accurate Bill of Materials ({@code itemId -> count}) sorted descending
     * by count (ties alphabetical). Skips air, deduplicates paired upper door halves and paired
     * bed head parts so 1 door = 1 item and 1 bed = 1 item, counts double slabs as 2 items, and
     * maps wall torches to their floor torch item IDs.
     */
    public static Map<String, Integer> computeMaterialBom(SchematicSpec spec) {
        if (spec == null || spec.palette() == null || spec.blocks() == null) {
            return Collections.emptyMap();
        }
        List<String> palette = spec.palette();
        // Index all non-air blocks by coordinate to detect paired 2-block doors & beds.
        Map<String, OrientedBlockSpec> byCoord = new HashMap<>(spec.blocks().size() * 2);
        List<BlockEntry> valid = new ArrayList<>(spec.blocks().size());
        for (BlockEntry entry : spec.blocks()) {
            if (entry == null) {
                continue;
            }
            int idx = entry.paletteIndex();
            if (idx < 0 || idx >= palette.size()) {
                continue;
            }
            String rawState = palette.get(idx);
            if (SchematicData.isAir(rawState)) {
                continue;
            }
            OrientedBlockSpec parsed = parseOrientedBlock(rawState, null);
            byCoord.put(coordKey(entry.x(), entry.y(), entry.z()), parsed);
            valid.add(entry);
        }

        Map<String, Integer> counts = new HashMap<>();
        for (BlockEntry entry : valid) {
            OrientedBlockSpec parsed = byCoord.get(coordKey(entry.x(), entry.y(), entry.z()));
            if (parsed == null) {
                continue;
            }
            // Skip upper door half if its paired lower half is present at (x, y-1, z).
            if (parsed.kind() == BlockPlacementKind.DOOR && "upper".equals(parsed.properties().get("half"))) {
                OrientedBlockSpec below = byCoord.get(coordKey(entry.x(), entry.y() - 1, entry.z()));
                if (below != null && below.kind() == BlockPlacementKind.DOOR
                        && below.blockId().equals(parsed.blockId())
                        && !"upper".equals(below.properties().get("half"))) {
                    continue;
                }
            }
            // Skip bed head part if its paired foot part is present at head + footOffset.
            if (parsed.kind() == BlockPlacementKind.BED && "head".equals(parsed.properties().get("part"))) {
                int[] footOff = computeBedFootOffset(parsed.properties().get("facing"));
                OrientedBlockSpec foot = byCoord.get(
                        coordKey(entry.x() + footOff[0], entry.y(), entry.z() + footOff[2]));
                if (foot != null && foot.kind() == BlockPlacementKind.BED
                        && foot.blockId().equals(parsed.blockId())
                        && !"head".equals(foot.properties().get("part"))) {
                    continue;
                }
            }
            counts.merge(parsed.itemId(), parsed.itemCost(), Integer::sum);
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
     * Applies optional palette substitutions to {@code spec}, preserving blockstate orientation
     * properties (e.g. substituting {@code minecraft:oak_stairs} -&gt; {@code minecraft:spruce_stairs}
     * preserves {@code [facing=east,half=top]}!). Returns a new {@link SchematicSpec}.
     */
    public static SchematicSpec applyPaletteOverrides(
            SchematicSpec spec,
            Map<String, String> paletteOverrides
    ) {
        if (spec == null || paletteOverrides == null || paletteOverrides.isEmpty() || spec.palette() == null) {
            return spec;
        }
        Map<String, String> normalizedMap = new HashMap<>(paletteOverrides.size() * 2);
        for (Map.Entry<String, String> e : paletteOverrides.entrySet()) {
            if (e.getKey() == null || e.getKey().isBlank() || e.getValue() == null || e.getValue().isBlank()) {
                continue;
            }
            String kNorm = normalizeBlockId(e.getKey());
            normalizedMap.put(kNorm, e.getValue().trim());
            int colon = kNorm.indexOf(':');
            if (colon >= 0) {
                normalizedMap.putIfAbsent(kNorm.substring(colon + 1), e.getValue().trim());
            }
            normalizedMap.putIfAbsent(e.getKey().trim().toLowerCase(Locale.ROOT), e.getValue().trim());
        }
        if (normalizedMap.isEmpty()) {
            return spec;
        }

        List<String> newPalette = new ArrayList<>(spec.palette().size());
        for (String entry : spec.palette()) {
            if (SchematicData.isAir(entry)) {
                newPalette.add(entry);
                continue;
            }
            String baseId = normalizeBlockId(entry);
            int colon = baseId.indexOf(':');
            String shortPath = colon >= 0 ? baseId.substring(colon + 1) : baseId;
            String replacement = normalizedMap.get(entry.trim().toLowerCase(Locale.ROOT));
            if (replacement == null) {
                replacement = normalizedMap.get(baseId);
            }
            if (replacement == null) {
                replacement = normalizedMap.get(shortPath);
            }
            if (replacement == null || replacement.isBlank()) {
                newPalette.add(entry);
                continue;
            }
            if (replacement.indexOf('[') >= 0) {
                // Replacement includes explicit properties: normalize base ID + keep its properties.
                String repId = normalizeBlockId(replacement);
                Map<String, String> repProps = parseBlockStateProperties(replacement);
                newPalette.add(formatBlockState(repId, repProps));
            } else {
                // Replacement is a base block ID: preserve original orientation properties!
                Map<String, String> origProps = parseBlockStateProperties(entry);
                newPalette.add(formatBlockState(normalizeBlockId(replacement), origProps));
            }
        }

        return new SchematicSpec(
                spec.name(),
                spec.path(),
                spec.format(),
                spec.sizeX(),
                spec.sizeY(),
                spec.sizeZ(),
                Collections.unmodifiableList(newPalette),
                spec.blocks(),
                spec.blockEntities(),
                spec.metadata()
        );
    }

    /**
     * Computes perimeter ring depth ({@code 0} = outermost perimeter edge, increasing inward)
     * for bottom-up outside-in layer ordering.
     */
    public static int computePerimeterDepth(int x, int z, int sizeX, int sizeZ) {
        int maxX = Math.max(0, sizeX - 1);
        int maxZ = Math.max(0, sizeZ - 1);
        int dx = Math.min(Math.max(0, x), Math.max(0, maxX - x));
        int dz = Math.min(Math.max(0, z), Math.max(0, maxZ - z));
        return Math.min(dx, dz);
    }

    /**
     * Computes intra-ring dependency pass for a blockstate:
     * {@code 0} = structural solids/stairs/slabs/logs/containers,
     * {@code 1} = doors/beds/panes/fences/trapdoors (need adjacent frame),
     * {@code 2} = torches/wall torches/lanterns/carpets/buttons/signs/flowers (need solid wall/floor).
     */
    public static int computeAttachmentPass(String stateStr) {
        String id = normalizeBlockId(stateStr);
        BlockPlacementKind kind = classifyBlock(id);
        if (kind == BlockPlacementKind.TORCH_OR_LANTERN) {
            return 2;
        }
        int colon = id.indexOf(':');
        String path = colon >= 0 ? id.substring(colon + 1) : id;
        if (path.endsWith("_carpet") || path.equals("carpet") || path.endsWith("_button")
                || path.endsWith("_pressure_plate") || path.equals("lever") || path.endsWith("_sign")
                || path.endsWith("_banner") || path.equals("ladder") || path.equals("redstone_wire")
                || path.equals("repeater") || path.equals("comparator") || path.equals("tripwire_hook")
                || path.equals("flower_pot") || path.startsWith("potted_") || path.endsWith("_candle")
                || path.equals("candle") || path.equals("painting") || path.equals("item_frame")) {
            return 2;
        }
        if (kind == BlockPlacementKind.DOOR || kind == BlockPlacementKind.BED
                || kind == BlockPlacementKind.PANE_OR_FENCE || kind == BlockPlacementKind.TRAPDOOR) {
            return 1;
        }
        return 0;
    }

    /**
     * Orders all non-air blocks strictly <b>bottom-up</b> ({@code y} ascending) and
     * <b>outside-in</b> ({@link #computePerimeterDepth} ascending: perimeter ring 0 first, then
     * ring 1, etc.), with structural blocks before doors/panes before torches/decor on each ring,
     * sweeping smoothly clockwise around each ring so Azy builds from outside the perimeter and
     * never traps herself inside walls!
     */
    public static List<BlockEntry> orderBuildLayersOutsideIn(SchematicSpec spec) {
        if (spec == null || spec.palette() == null || spec.blocks() == null) {
            return Collections.emptyList();
        }
        List<String> palette = spec.palette();
        List<BlockEntry> filtered = new ArrayList<>();
        int inferredMaxX = Math.max(0, spec.sizeX() - 1);
        int inferredMaxZ = Math.max(0, spec.sizeZ() - 1);
        for (BlockEntry entry : spec.blocks()) {
            if (entry == null) {
                continue;
            }
            int idx = entry.paletteIndex();
            if (idx < 0 || idx >= palette.size()) {
                continue;
            }
            if (SchematicData.isAir(palette.get(idx))) {
                continue;
            }
            inferredMaxX = Math.max(inferredMaxX, entry.x());
            inferredMaxZ = Math.max(inferredMaxZ, entry.z());
            filtered.add(entry);
        }
        final int effectiveSizeX = inferredMaxX + 1;
        final int effectiveSizeZ = inferredMaxZ + 1;
        final double centerX = (effectiveSizeX - 1) * 0.5;
        final double centerZ = (effectiveSizeZ - 1) * 0.5;

        // Precompute sort keys once to avoid repeated string classification inside Comparator.
        record SortItem(BlockEntry entry, int depth, int pass, double angle) {
        }
        List<SortItem> items = new ArrayList<>(filtered.size());
        for (BlockEntry e : filtered) {
            int depth = computePerimeterDepth(e.x(), e.z(), effectiveSizeX, effectiveSizeZ);
            int pass = computeAttachmentPass(palette.get(e.paletteIndex()));
            double angle = Math.atan2(e.z() - centerZ, e.x() - centerX);
            items.add(new SortItem(e, depth, pass, angle));
        }
        items.sort((a, b) -> {
            int cy = Integer.compare(a.entry().y(), b.entry().y());
            if (cy != 0) {
                return cy;
            }
            int cd = Integer.compare(a.depth(), b.depth());
            if (cd != 0) {
                return cd;
            }
            int cp = Integer.compare(a.pass(), b.pass());
            if (cp != 0) {
                return cp;
            }
            int ca = Double.compare(a.angle(), b.angle());
            if (ca != 0) {
                return ca;
            }
            int cz = Integer.compare(a.entry().z(), b.entry().z());
            return cz != 0 ? cz : Integer.compare(a.entry().x(), b.entry().x());
        });

        List<BlockEntry> ordered = new ArrayList<>(items.size());
        for (SortItem item : items) {
            ordered.add(item.entry());
        }
        return ordered;
    }

    /**
     * Clears replaceable fragile foliage (grass, ferns, flowers, vines, snow layers, dead bushes)
     * inside {@code [minBounds..maxBounds]} so schematic foundations sit cleanly on dry terrain.
     * Never breaks solid terrain, fluids, or player-placed structures.
     */
    public static int clearFootprintFoliage(ServerLevel level, BlockPos minBounds, BlockPos maxBounds) {
        if (level == null || minBounds == null || maxBounds == null) {
            return 0;
        }
        int minX = Math.min(minBounds.getX(), maxBounds.getX());
        int minY = Math.max(level.getMinY(), Math.min(minBounds.getY(), maxBounds.getY()));
        int minZ = Math.min(minBounds.getZ(), maxBounds.getZ());
        int maxX = Math.max(minBounds.getX(), maxBounds.getX());
        int maxY = Math.min(level.getMaxY() - 1, Math.max(minBounds.getY(), maxBounds.getY()) + 1);
        int maxZ = Math.max(minBounds.getZ(), maxBounds.getZ());

        long vol = (long) (maxX - minX + 1) * (maxY - minY + 1) * (maxZ - minZ + 1);
        if (vol <= 0 || vol > MAX_FOLIAGE_CLEAR_VOLUME) {
            return 0;
        }

        int cleared = 0;
        BlockPos.MutableBlockPos mpos = new BlockPos.MutableBlockPos();
        for (int y = maxY; y >= minY; y--) {
            for (int z = minZ; z <= maxZ; z++) {
                for (int x = minX; x <= maxX; x++) {
                    mpos.set(x, y, z);
                    if (!level.isLoaded(mpos)) {
                        continue;
                    }
                    BlockState st = level.getBlockState(mpos);
                    if (isClearableFoliage(level, mpos, st)) {
                        level.setBlock(mpos, Blocks.AIR.defaultBlockState(), Block.UPDATE_CLIENTS);
                        cleared++;
                    }
                }
            }
        }
        return cleared;
    }

    /**
     * Finds a safe, dry stand position preferentially <b>outside</b> the build footprint
     * {@code [minBounds..maxBounds]} within {@code maxReach} of {@code targetPos} so Azy never
     * walks into walls or traps herself inside the structure.
     */
    public static BlockPos findPerimeterStandPos(
            ServerLevel level,
            BlockPos targetPos,
            BlockPos minBounds,
            BlockPos maxBounds,
            BlockPos fromPos,
            double maxReach
    ) {
        if (level == null || targetPos == null) {
            return targetPos;
        }
        int r = Math.max(1, Math.min(5, (int) Math.ceil(maxReach)));
        double maxReachSq = maxReach * maxReach;
        BlockPos ref = fromPos != null ? fromPos : targetPos;

        int bMinX = minBounds != null ? Math.min(minBounds.getX(), maxBounds.getX()) : Integer.MAX_VALUE;
        int bMaxX = maxBounds != null ? Math.max(minBounds.getX(), maxBounds.getX()) : Integer.MIN_VALUE;
        int bMinZ = minBounds != null ? Math.min(minBounds.getZ(), maxBounds.getZ()) : Integer.MAX_VALUE;
        int bMaxZ = maxBounds != null ? Math.max(minBounds.getZ(), maxBounds.getZ()) : Integer.MIN_VALUE;

        BlockPos bestOutside = null;
        double bestOutsideScore = Double.MAX_VALUE;
        BlockPos bestInside = null;
        double bestInsideScore = Double.MAX_VALUE;

        for (int dx = -r; dx <= r; dx++) {
            for (int dz = -r; dz <= r; dz++) {
                for (int dy = -4; dy <= 2; dy++) {
                    BlockPos cand = targetPos.offset(dx, dy, dz);
                    if (cand.equals(targetPos) || cand.above().equals(targetPos)) {
                        continue;
                    }
                    double eyeDistSq = CompanionPathNavigator.distanceSq3D(
                            cand.getX() + 0.5, cand.getY() + OalgoCompanionEntity.EYE_HEIGHT, cand.getZ() + 0.5,
                            targetPos.getX() + 0.5, targetPos.getY() + 0.5, targetPos.getZ() + 0.5);
                    if (eyeDistSq > maxReachSq) {
                        continue;
                    }
                    if (!CompanionPathNavigator.isSafeStandPos(level, cand)) {
                        continue;
                    }
                    boolean insideFootprint = minBounds != null && maxBounds != null
                            && cand.getX() >= bMinX && cand.getX() <= bMaxX
                            && cand.getZ() >= bMinZ && cand.getZ() <= bMaxZ;
                    double score = cand.distSqr(ref) + eyeDistSq * 0.25;
                    if (!insideFootprint) {
                        if (score < bestOutsideScore) {
                            bestOutsideScore = score;
                            bestOutside = cand;
                        }
                    } else {
                        // Prefer spots closer to the perimeter if forced to reach deep interior blocks.
                        int edgeDist = Math.min(
                                Math.min(cand.getX() - bMinX, bMaxX - cand.getX()),
                                Math.min(cand.getZ() - bMinZ, bMaxZ - cand.getZ()));
                        double insideScore = score + edgeDist * 6.0;
                        if (insideScore < bestInsideScore) {
                            bestInsideScore = insideScore;
                            bestInside = cand;
                        }
                    }
                }
            }
        }
        if (bestOutside != null) {
            return bestOutside;
        }
        if (bestInside != null) {
            return bestInside;
        }
        return CompanionPathNavigator.findBestStandPosNear(level, targetPos, fromPos, maxReach);
    }

    /**
     * Triggers Azy's {@value #ANIM_PLACE_BLOCK} animation cleanly through
     * {@link CompanionAnimationController#triggerActionAnimation} (respecting manual/social locks
     * and timed auto-expiry) plus an authentic main-hand arm swing. Strictly server-safe.
     */
    public static void triggerPlaceBlockAnimation(OalgoCompanionEntity companion) {
        if (companion == null || companion.level().isClientSide()) {
            return;
        }
        try {
            companion.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
        } catch (Throwable ignored) {
        }
        try {
            CompanionAnimationController.triggerActionAnimation(
                    companion,
                    ANIM_PLACE_BLOCK,
                    1.15F,
                    0.15F,
                    false,
                    CompanionAnimationController.LAYER_UPPER_BODY,
                    0.55F
            );
        } catch (Throwable t) {
            LOG.debug("[oalgomind] triggerActionAnimation skipped: {}", t.getMessage());
        }
    }

    /**
     * Transforms relative coordinates {@code (rx, ry, rz)} matching vanilla
     * {@code StructureTemplate} rotation and mirror conventions.
     */
    public static int[] transformRelativePos(int rx, int ry, int rz, String rotationName, String mirrorName) {
        int x = rx;
        int z = rz;
        String mirror = normalizeMirrorKey(mirrorName);
        if ("LEFT_RIGHT".equals(mirror)) {
            z = -z;
        } else if ("FRONT_BACK".equals(mirror)) {
            x = -x;
        }
        String rot = normalizeRotationKey(rotationName);
        return switch (rot) {
            case "CLOCKWISE_90" -> new int[]{-z, ry, x};
            case "CLOCKWISE_180" -> new int[]{-x, ry, -z};
            case "COUNTERCLOCKWISE_90" -> new int[]{z, ry, -x};
            default -> new int[]{x, ry, z};
        };
    }

    public static String normalizeRotationKey(String raw) {
        if (raw == null || raw.isBlank()) {
            return "NONE";
        }
        String u = raw.trim().toUpperCase(Locale.ROOT);
        return switch (u) {
            case "90", "CW90", "CW_90", "CLOCKWISE_90" -> "CLOCKWISE_90";
            case "180", "CW180", "CW_180", "CLOCKWISE_180" -> "CLOCKWISE_180";
            case "270", "-90", "CCW90", "CCW_90", "COUNTERCLOCKWISE_90" -> "COUNTERCLOCKWISE_90";
            default -> "NONE";
        };
    }

    public static String normalizeMirrorKey(String raw) {
        if (raw == null || raw.isBlank()) {
            return "NONE";
        }
        String u = raw.trim().toUpperCase(Locale.ROOT);
        return switch (u) {
            case "LEFT_RIGHT", "LR", "Z", "FLIP_Z" -> "LEFT_RIGHT";
            case "FRONT_BACK", "FB", "X", "FLIP_X" -> "FRONT_BACK";
            default -> "NONE";
        };
    }

    // =========================================================================
    // Internal Server Placement & Block-State Helpers
    // =========================================================================

    @SuppressWarnings("deprecation")
    private static BlockState buildTargetBlockState(
            ServerLevel level,
            BlockPos pos,
            OrientedBlockSpec spec,
            Rotation rotation,
            Mirror mirror
    ) {
        HolderLookup<Block> blockLookup = level.holderLookup(Registries.BLOCK);
        BlockState state = null;
        String canonical = spec.canonicalState();

        // First attempt vanilla BlockStateParser for exact block + properties.
        try {
            BlockStateParser.BlockResult parsed = BlockStateParser.parseForBlock(blockLookup, canonical, false);
            state = parsed.blockState();
        } catch (CommandSyntaxException ignored) {
            // Fall back to base block resolution + tolerant per-property application.
            Identifier id = Identifier.tryParse(spec.blockId());
            if (id == null) {
                return null;
            }
            Block block = BuiltInRegistries.BLOCK.getValue(id);
            if (block == null || block == Blocks.AIR) {
                return null;
            }
            state = block.defaultBlockState();
            for (Map.Entry<String, String> pe : spec.properties().entrySet()) {
                state = applyPropertyByName(state, pe.getKey(), pe.getValue());
            }
        }

        if (state == null || state.isAir()) {
            return null;
        }

        // Apply category-specific orientation guarantees cleanly.
        state = applyCategoryDefaults(state, spec);
        state = forceDryIfWaterloggable(state);

        if (mirror != null && mirror != Mirror.NONE) {
            state = state.mirror(mirror);
        }
        if (rotation != null && rotation != Rotation.NONE) {
            state = state.rotate(rotation);
        }
        return state;
    }

    private static BlockState applyCategoryDefaults(BlockState state, OrientedBlockSpec spec) {
        Map<String, String> props = spec.properties();
        Block block = state.getBlock();

        if (block instanceof StairBlock) {
            Direction facing = parseDirection(props.get("facing"));
            if (facing != null && facing.getAxis().isHorizontal()) {
                state = state.setValue(StairBlock.FACING, facing);
            }
            String half = props.get("half");
            if ("top".equals(half)) {
                state = state.setValue(StairBlock.HALF, Half.TOP);
            } else if ("bottom".equals(half)) {
                state = state.setValue(StairBlock.HALF, Half.BOTTOM);
            }
        } else if (block instanceof SlabBlock) {
            String type = props.get("type");
            if ("top".equals(type)) {
                state = state.setValue(SlabBlock.TYPE, SlabType.TOP);
            } else if ("double".equals(type)) {
                state = state.setValue(SlabBlock.TYPE, SlabType.DOUBLE);
            } else if ("bottom".equals(type)) {
                state = state.setValue(SlabBlock.TYPE, SlabType.BOTTOM);
            }
        } else if (block instanceof DoorBlock) {
            Direction facing = parseDirection(props.get("facing"));
            if (facing != null && facing.getAxis().isHorizontal()) {
                state = state.setValue(DoorBlock.FACING, facing);
            }
            String half = props.get("half");
            state = state.setValue(DoorBlock.HALF,
                    "upper".equals(half) ? DoubleBlockHalf.UPPER : DoubleBlockHalf.LOWER);
            String hinge = props.get("hinge");
            state = state.setValue(DoorBlock.HINGE,
                    "right".equals(hinge) ? DoorHingeSide.RIGHT : DoorHingeSide.LEFT);
            state = state.setValue(DoorBlock.OPEN, "true".equals(props.get("open")));
            state = state.setValue(DoorBlock.POWERED, false);
        } else if (block instanceof AbstractBedBlock) {
            Direction facing = parseDirection(props.get("facing"));
            if (facing != null && facing.getAxis().isHorizontal()) {
                state = state.setValue(HorizontalDirectionalBlock.FACING, facing);
            }
            String part = props.get("part");
            state = state.setValue(AbstractBedBlock.PART,
                    "head".equals(part) ? BedPart.HEAD : BedPart.FOOT);
            state = state.setValue(AbstractBedBlock.OCCUPIED, false);
        } else if (block instanceof ChestBlock) {
            Direction facing = parseDirection(props.get("facing"));
            if (facing != null && facing.getAxis().isHorizontal()) {
                state = state.setValue(ChestBlock.FACING, facing);
            }
            String type = props.get("type");
            if ("left".equals(type)) {
                state = state.setValue(ChestBlock.TYPE, ChestType.LEFT);
            } else if ("right".equals(type)) {
                state = state.setValue(ChestBlock.TYPE, ChestType.RIGHT);
            } else {
                state = state.setValue(ChestBlock.TYPE, ChestType.SINGLE);
            }
        } else if (block instanceof TrapDoorBlock) {
            Direction facing = parseDirection(props.get("facing"));
            if (facing != null && facing.getAxis().isHorizontal()) {
                state = state.setValue(TrapDoorBlock.FACING, facing);
            }
            if ("top".equals(props.get("half"))) {
                state = state.setValue(TrapDoorBlock.HALF, Half.TOP);
            } else if ("bottom".equals(props.get("half"))) {
                state = state.setValue(TrapDoorBlock.HALF, Half.BOTTOM);
            }
            if (props.containsKey("open")) {
                state = state.setValue(TrapDoorBlock.OPEN, "true".equals(props.get("open")));
            }
            state = state.setValue(TrapDoorBlock.POWERED, false);
        } else if (block instanceof RotatedPillarBlock && props.containsKey("axis")) {
            Direction.Axis axis = parseAxis(props.get("axis"));
            if (axis != null) {
                state = state.setValue(RotatedPillarBlock.AXIS, axis);
            }
        } else if (block instanceof LanternBlock && props.containsKey("hanging")) {
            state = state.setValue(LanternBlock.HANGING, "true".equals(props.get("hanging")));
        }

        // Apply any additional declared properties generically (barrels, furnaces, fences, modded blocks).
        for (Map.Entry<String, String> pe : props.entrySet()) {
            if (!"waterlogged".equals(pe.getKey())) {
                state = applyPropertyByName(state, pe.getKey(), pe.getValue());
            }
        }
        return state;
    }

    private static PlacementResult placeDoorAtomically(
            ServerLevel level,
            BlockPos pos,
            OrientedBlockSpec spec,
            BlockState resolved,
            boolean allowReplaceFoliage
    ) {
        DoubleBlockHalf half = resolved.getValue(DoorBlock.HALF);
        BlockPos lowerPos = (half == DoubleBlockHalf.UPPER) ? pos.below() : pos;
        BlockPos upperPos = lowerPos.above();

        if (!level.isLoaded(lowerPos) || !level.isLoaded(upperPos)) {
            return PlacementResult.failure(spec.blockId(), pos, "CHUNK_UNLOADED");
        }

        BlockState lowerState = resolved.setValue(DoorBlock.HALF, DoubleBlockHalf.LOWER);
        BlockState upperState = resolved.setValue(DoorBlock.HALF, DoubleBlockHalf.UPPER);

        BlockState existingLower = level.getBlockState(lowerPos);
        BlockState existingUpper = level.getBlockState(upperPos);
        if (existingLower.equals(lowerState) && existingUpper.equals(upperState)) {
            return PlacementResult.matching(spec.blockId(), serializeBlockState(level.getBlockState(pos)), pos);
        }

        // If cursor is on upper half and lower half of the same door already exists, just sync upper half.
        if (half == DoubleBlockHalf.UPPER && existingLower.getBlock() == resolved.getBlock()
                && existingLower.getValue(DoorBlock.HALF) == DoubleBlockHalf.LOWER) {
            level.setBlock(upperPos, upperState, Block.UPDATE_ALL);
            level.sendBlockUpdated(upperPos, existingUpper, upperState, Block.UPDATE_CLIENTS);
            return PlacementResult.matching(spec.blockId(), serializeBlockState(upperState), pos);
        }

        if (allowReplaceFoliage) {
            if (!existingLower.isAir() && isClearableFoliage(level, lowerPos, existingLower)) {
                level.setBlock(lowerPos, Blocks.AIR.defaultBlockState(), Block.UPDATE_CLIENTS);
            }
            if (!existingUpper.isAir() && isClearableFoliage(level, upperPos, existingUpper)) {
                level.setBlock(upperPos, Blocks.AIR.defaultBlockState(), Block.UPDATE_CLIENTS);
            }
        }

        // Place lower with UPDATE_KNOWN_SHAPE first so it does not pop off before upper is placed!
        level.setBlock(lowerPos, lowerState, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        level.setBlock(upperPos, upperState, Block.UPDATE_ALL);
        level.sendBlockUpdated(lowerPos, existingLower, lowerState, Block.UPDATE_CLIENTS);
        level.sendBlockUpdated(upperPos, existingUpper, upperState, Block.UPDATE_CLIENTS);
        return PlacementResult.success(spec.blockId(), serializeBlockState(lowerState), lowerPos, upperPos, 1);
    }

    private static PlacementResult placeBedAtomically(
            ServerLevel level,
            BlockPos pos,
            OrientedBlockSpec spec,
            BlockState resolved,
            boolean allowReplaceFoliage
    ) {
        Direction facing = resolved.getValue(HorizontalDirectionalBlock.FACING);
        BedPart part = resolved.getValue(AbstractBedBlock.PART);
        BlockPos footPos = (part == BedPart.HEAD) ? pos.relative(facing.getOpposite()) : pos;
        BlockPos headPos = footPos.relative(facing);

        if (!level.isLoaded(footPos) || !level.isLoaded(headPos)) {
            return PlacementResult.failure(spec.blockId(), pos, "CHUNK_UNLOADED");
        }

        BlockState footState = resolved
                .setValue(AbstractBedBlock.PART, BedPart.FOOT)
                .setValue(AbstractBedBlock.OCCUPIED, false);
        BlockState headState = resolved
                .setValue(AbstractBedBlock.PART, BedPart.HEAD)
                .setValue(AbstractBedBlock.OCCUPIED, false);

        BlockState existingFoot = level.getBlockState(footPos);
        BlockState existingHead = level.getBlockState(headPos);
        if (existingFoot.equals(footState) && existingHead.equals(headState)) {
            return PlacementResult.matching(spec.blockId(), serializeBlockState(level.getBlockState(pos)), pos);
        }

        if (allowReplaceFoliage) {
            if (!existingFoot.isAir() && isClearableFoliage(level, footPos, existingFoot)) {
                level.setBlock(footPos, Blocks.AIR.defaultBlockState(), Block.UPDATE_CLIENTS);
            }
            if (!existingHead.isAir() && isClearableFoliage(level, headPos, existingHead)) {
                level.setBlock(headPos, Blocks.AIR.defaultBlockState(), Block.UPDATE_CLIENTS);
            }
        }

        // Place foot with UPDATE_KNOWN_SHAPE first, then head with UPDATE_ALL so bed never drops!
        level.setBlock(footPos, footState, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
        level.setBlock(headPos, headState, Block.UPDATE_ALL);
        level.sendBlockUpdated(footPos, existingFoot, footState, Block.UPDATE_CLIENTS);
        level.sendBlockUpdated(headPos, existingHead, headState, Block.UPDATE_CLIENTS);
        return PlacementResult.success(spec.blockId(), serializeBlockState(footState), footPos, headPos, 1);
    }

    private static BlockState adjustTorchOrLanternSupport(
            ServerLevel level,
            BlockPos pos,
            OrientedBlockSpec spec,
            BlockState state
    ) {
        Block block = state.getBlock();
        if (block instanceof LanternBlock) {
            if (!spec.properties().containsKey("hanging")) {
                boolean canFloor = Block.canSupportCenter(level, pos.below(), Direction.UP);
                boolean canHang = Block.canSupportCenter(level, pos.above(), Direction.DOWN);
                if (!canFloor && canHang) {
                    return state.setValue(LanternBlock.HANGING, true);
                }
            }
            return state;
        }
        if (state.hasProperty(BlockStateProperties.HORIZONTAL_FACING)
                && (block instanceof WallTorchBlock || spec.blockId().contains("wall_torch"))) {
            Direction facing = state.getValue(BlockStateProperties.HORIZONTAL_FACING);
            if (WallTorchBlock.canSurvive(level, pos, facing)) {
                return state;
            }
            // Try any adjacent sturdy wall before falling back to floor torch so it never pops off.
            for (Direction alt : Direction.Plane.HORIZONTAL) {
                if (WallTorchBlock.canSurvive(level, pos, alt)) {
                    return state.setValue(BlockStateProperties.HORIZONTAL_FACING, alt);
                }
            }
            // Fall back to matching floor torch if ground below is sturdy.
            String floorId = mapBlockIdToItemId(spec.blockId());
            Identifier fid = Identifier.tryParse(floorId);
            if (fid != null) {
                Block floorBlock = BuiltInRegistries.BLOCK.getValue(fid);
                if (floorBlock != null && floorBlock != Blocks.AIR) {
                    BlockState floorState = floorBlock.defaultBlockState();
                    if (floorState.canSurvive(level, pos)) {
                        return floorState;
                    }
                }
            }
        }
        return state;
    }

    private static boolean isAlreadyPlacedMatching(
            ServerLevel level,
            BlockPos pos,
            OrientedBlockSpec spec,
            BlockState targetState
    ) {
        if (targetState == null || !level.isLoaded(pos)) {
            return false;
        }
        BlockState existing = level.getBlockState(pos);
        if (existing.equals(targetState)) {
            return true;
        }
        if (targetState.getBlock() instanceof DoorBlock) {
            DoubleBlockHalf half = targetState.getValue(DoorBlock.HALF);
            BlockPos lowerPos = half == DoubleBlockHalf.UPPER ? pos.below() : pos;
            BlockPos upperPos = lowerPos.above();
            if (level.isLoaded(lowerPos) && level.isLoaded(upperPos)) {
                BlockState lo = level.getBlockState(lowerPos);
                BlockState up = level.getBlockState(upperPos);
                return lo.getBlock() == targetState.getBlock()
                        && up.getBlock() == targetState.getBlock()
                        && lo.getValue(DoorBlock.FACING) == targetState.getValue(DoorBlock.FACING)
                        && lo.getValue(DoorBlock.HINGE) == targetState.getValue(DoorBlock.HINGE);
            }
        }
        if (targetState.getBlock() instanceof AbstractBedBlock) {
            Direction facing = targetState.getValue(HorizontalDirectionalBlock.FACING);
            BedPart part = targetState.getValue(AbstractBedBlock.PART);
            BlockPos footPos = part == BedPart.HEAD ? pos.relative(facing.getOpposite()) : pos;
            BlockPos headPos = footPos.relative(facing);
            if (level.isLoaded(footPos) && level.isLoaded(headPos)) {
                BlockState ft = level.getBlockState(footPos);
                BlockState hd = level.getBlockState(headPos);
                return ft.getBlock() == targetState.getBlock()
                        && hd.getBlock() == targetState.getBlock()
                        && ft.getValue(HorizontalDirectionalBlock.FACING) == facing;
            }
        }
        // For auto-connecting blocks (panes, fences, walls) without explicit connection props, match by block type.
        if (shouldAutoConnectToNeighbors(targetState, hasExplicitConnectionProps(spec.properties()))) {
            return existing.getBlock() == targetState.getBlock();
        }
        return false;
    }

    private static int computeRequiredItemCostForPlacement(
            ServerLevel level,
            BlockPos pos,
            OrientedBlockSpec spec,
            BlockState targetState
    ) {
        if (targetState == null) {
            return spec.itemCost();
        }
        if (targetState.getBlock() instanceof DoorBlock
                && targetState.getValue(DoorBlock.HALF) == DoubleBlockHalf.UPPER) {
            BlockPos lowerPos = pos.below();
            if (level.isLoaded(lowerPos) && level.getBlockState(lowerPos).getBlock() == targetState.getBlock()) {
                return 0;
            }
        }
        if (targetState.getBlock() instanceof AbstractBedBlock) {
            Direction facing = targetState.getValue(HorizontalDirectionalBlock.FACING);
            BedPart part = targetState.getValue(AbstractBedBlock.PART);
            BlockPos partnerPos = part == BedPart.HEAD ? pos.relative(facing.getOpposite()) : pos.relative(facing);
            if (level.isLoaded(partnerPos) && level.getBlockState(partnerPos).getBlock() == targetState.getBlock()) {
                return 0;
            }
        }
        // If upgrading an existing single slab at pos to a double slab, only 1 extra slab is needed!
        if (targetState.getBlock() instanceof SlabBlock
                && targetState.getValue(SlabBlock.TYPE) == SlabType.DOUBLE
                && level.isLoaded(pos)) {
            BlockState existing = level.getBlockState(pos);
            if (existing.getBlock() == targetState.getBlock()
                    && existing.getValue(SlabBlock.TYPE) != SlabType.DOUBLE) {
                return 1;
            }
        }
        return spec.itemCost();
    }

    private static boolean shouldAutoConnectToNeighbors(BlockState state, boolean hasExplicitConn) {
        if (hasExplicitConn || state == null) {
            return false;
        }
        Block b = state.getBlock();
        return b instanceof CrossCollisionBlock || b instanceof FenceBlock
                || b instanceof WallBlock || b instanceof StairBlock || b instanceof FenceGateBlock;
    }

    private static boolean hasExplicitConnectionProps(Map<String, String> props) {
        if (props == null || props.isEmpty()) {
            return false;
        }
        return props.containsKey("shape")
                || props.containsKey("north")
                || props.containsKey("south")
                || props.containsKey("east")
                || props.containsKey("west")
                || props.containsKey("up");
    }

    private static BlockState forceDryIfWaterloggable(BlockState state) {
        if (state != null && state.hasProperty(BlockStateProperties.WATERLOGGED)
                && Boolean.TRUE.equals(state.getValue(BlockStateProperties.WATERLOGGED))) {
            return state.setValue(BlockStateProperties.WATERLOGGED, false);
        }
        return state;
    }

    private static Map<String, String> extractBlockStateProperties(BlockState state) {
        Map<String, String> props = new TreeMap<>();
        if (state == null) {
            return props;
        }
        for (Property<?> prop : state.getProperties()) {
            String key = prop.getName().toLowerCase(Locale.ROOT);
            if ("waterlogged".equals(key)) {
                props.put(key, "false");
            } else {
                props.put(key, formatPropertyValue(state, prop));
            }
        }
        return props;
    }

    private static <T extends Comparable<T>> String formatPropertyValue(BlockState state, Property<T> prop) {
        return prop.getName(state.getValue(prop)).toLowerCase(Locale.ROOT);
    }

    private static BlockState applyPropertyByName(BlockState state, String propName, String rawValue) {
        if (state == null || propName == null || rawValue == null) {
            return state;
        }
        Property<?> prop = state.getBlock().getStateDefinition().getProperty(propName);
        if (prop == null) {
            return state;
        }
        return applyPropertyTyped(state, prop, rawValue);
    }

    private static <T extends Comparable<T>> BlockState applyPropertyTyped(
            BlockState state,
            Property<T> prop,
            String rawValue
    ) {
        Optional<T> parsed = prop.getValue(rawValue);
        return parsed.map(t -> state.setValue(prop, t)).orElse(state);
    }

    private static boolean isClearableFoliage(ServerLevel level, BlockPos pos, BlockState state) {
        if (state == null || state.isAir() || !state.getFluidState().isEmpty()) {
            return false;
        }
        return (state.canBeReplaced() && state.getCollisionShape(level, pos).isEmpty())
                || state.is(BlockTags.FLOWERS)
                || state.is(Blocks.SHORT_GRASS)
                || state.is(Blocks.TALL_GRASS)
                || state.is(Blocks.FERN)
                || state.is(Blocks.LARGE_FERN)
                || state.is(Blocks.DEAD_BUSH)
                || state.is(Blocks.VINE)
                || state.is(Blocks.SNOW);
    }

    private static void playPlaceSound(ServerLevel level, BlockPos pos, BlockState state) {
        if (level == null || pos == null || state == null) {
            return;
        }
        try {
            BlockSoundSet sounds = state.getSounds(level);
            sounds.placeSound().ifPresent(holder -> level.playSound(
                    null, pos, holder.value(), SoundSource.BLOCKS,
                    (sounds.volume() + 1.0F) * 0.5F, sounds.pitch() * 0.8F));
        } catch (Throwable ignored) {
        }
    }

    private static void nudgeCompanionClearOfPos(OalgoCompanionEntity companion, ServerLevel level, BlockPos pos) {
        if (companion == null || level == null || pos == null) {
            return;
        }
        AABB blockBox = new AABB(pos);
        if (!companion.getBoundingBox().intersects(blockBox)) {
            return;
        }
        // Prefer stepping onto a dry spot beside pos, or directly on top of pos if clear.
        for (Direction dir : Direction.Plane.HORIZONTAL) {
            BlockPos side = pos.relative(dir);
            if (CompanionPathNavigator.isSafeStandPos(level, side)) {
                companion.setPos(side.getX() + 0.5, side.getY(), side.getZ() + 0.5);
                return;
            }
        }
        BlockPos above = pos.above();
        if (level.isLoaded(above)
                && level.getBlockState(above).getCollisionShape(level, above).isEmpty()
                && level.getBlockState(above.above()).getCollisionShape(level, above.above()).isEmpty()) {
            companion.setPos(above.getX() + 0.5, above.getY(), above.getZ() + 0.5);
        }
    }

    // =========================================================================
    // Inventory & Nearby Container Auto-Supply Helpers
    // =========================================================================

    private static boolean hasOrCanSupplyItem(
            OalgoCompanionEntity companion,
            ServerLevel level,
            String itemId,
            String blockId,
            int needed,
            BlockPos supplyAnchor
    ) {
        if (needed <= 0) {
            return true;
        }
        int have = countInCompanionInventory(companion.getInventory(), itemId, blockId);
        if (have >= needed) {
            return true;
        }
        int pulled = pullItemFromNearbyContainers(companion, level, supplyAnchor, itemId, blockId, Math.max(needed - have, 16));
        return (have + pulled) >= needed;
    }

    private static boolean prepareInventoryForPlacement(
            OalgoCompanionEntity companion,
            ServerLevel level,
            String itemId,
            String blockId,
            int needed,
            BlockPos supplyAnchor
    ) {
        if (!hasOrCanSupplyItem(companion, level, itemId, blockId, needed, supplyAnchor)) {
            return false;
        }
        int slot = findInventorySlotForBlockOrItem(companion.getInventory(), itemId, blockId);
        if (slot < 0) {
            return false;
        }
        swapToSelectedHotbar(companion, slot);
        companion.syncEquipmentFromInventory();
        return true;
    }

    private static int countInCompanionInventory(CompanionInventory inv, String itemId, String blockId) {
        if (inv == null) {
            return 0;
        }
        String normItem = normalizeBlockId(itemId);
        Item blockAsItem = resolveBlockAsItem(blockId);
        int total = 0;
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && matchesTargetItem(st, normItem, blockAsItem)) {
                total += st.getCount();
            }
        }
        ItemStack off = inv.getOffHand();
        if (!off.isEmpty() && matchesTargetItem(off, normItem, blockAsItem)) {
            total += off.getCount();
        }
        return total;
    }

    private static int findInventorySlotForBlockOrItem(CompanionInventory inv, String itemId, String blockId) {
        if (inv == null) {
            return -1;
        }
        String normItem = normalizeBlockId(itemId);
        Item blockAsItem = resolveBlockAsItem(blockId);
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && matchesTargetItem(st, normItem, blockAsItem)) {
                return i;
            }
        }
        return -1;
    }

    private static int consumeFromCompanionInventory(
            OalgoCompanionEntity companion,
            String itemId,
            String blockId,
            int count
    ) {
        if (companion == null || count <= 0) {
            return 0;
        }
        CompanionInventory inv = companion.getInventory();
        String normItem = normalizeBlockId(itemId);
        Item blockAsItem = resolveBlockAsItem(blockId);
        int remaining = count;
        int removed = 0;
        // Consume from selected hotbar slot first so held stack shrinks naturally.
        int sel = inv.getSelectedHotbar();
        ItemStack selStack = inv.getItem(sel);
        if (!selStack.isEmpty() && matchesTargetItem(selStack, normItem, blockAsItem)) {
            int take = Math.min(remaining, selStack.getCount());
            removed += inv.removeItem(sel, take).getCount();
            remaining = count - removed;
        }
        for (int i = 0; i < CompanionInventory.MAIN_SIZE && remaining > 0; i++) {
            if (i == sel) {
                continue;
            }
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && matchesTargetItem(st, normItem, blockAsItem)) {
                int take = Math.min(remaining, st.getCount());
                removed += inv.removeItem(i, take).getCount();
                remaining = count - removed;
            }
        }
        if (remaining > 0) {
            ItemStack off = inv.getOffHand();
            if (!off.isEmpty() && matchesTargetItem(off, normItem, blockAsItem)) {
                int take = Math.min(remaining, off.getCount());
                ItemStack copy = off.copy();
                copy.shrink(take);
                inv.setOffHand(copy.isEmpty() ? ItemStack.EMPTY : copy);
                removed += take;
            }
        }
        return removed;
    }

    private static int pullItemFromNearbyContainers(
            OalgoCompanionEntity companion,
            ServerLevel level,
            BlockPos anchor,
            String itemId,
            String blockId,
            int maxToPull
    ) {
        if (companion == null || level == null || anchor == null || maxToPull <= 0) {
            return 0;
        }
        String normItem = normalizeBlockId(itemId);
        Item blockAsItem = resolveBlockAsItem(blockId);
        CompanionInventory inv = companion.getInventory();
        int remaining = Math.min(64, maxToPull);
        int pulled = 0;

        int r = NEARBY_CONTAINER_SUPPLY_RADIUS;
        BlockPos.MutableBlockPos mpos = new BlockPos.MutableBlockPos();
        for (int dy = -3; dy <= 4 && remaining > 0; dy++) {
            for (int dx = -r; dx <= r && remaining > 0; dx++) {
                for (int dz = -r; dz <= r && remaining > 0; dz++) {
                    mpos.set(anchor.getX() + dx, anchor.getY() + dy, anchor.getZ() + dz);
                    if (!level.isLoaded(mpos)) {
                        continue;
                    }
                    BlockEntity be = level.getBlockEntity(mpos);
                    if (!(be instanceof Container container)) {
                        continue;
                    }
                    boolean changed = false;
                    for (int i = 0; i < container.getContainerSize() && remaining > 0; i++) {
                        ItemStack stack = container.getItem(i);
                        if (stack.isEmpty() || !matchesTargetItem(stack, normItem, blockAsItem)) {
                            continue;
                        }
                        int want = Math.min(remaining, stack.getCount());
                        ItemStack leftover = inv.addItem(stack.copyWithCount(want));
                        int accepted = want - leftover.getCount();
                        if (accepted > 0) {
                            stack.shrink(accepted);
                            container.setItem(i, stack.isEmpty() ? ItemStack.EMPTY : stack);
                            pulled += accepted;
                            remaining -= accepted;
                            changed = true;
                        }
                    }
                    if (changed) {
                        container.setChanged();
                    }
                }
            }
        }
        if (pulled > 0) {
            companion.syncEquipmentFromInventory();
        }
        return pulled;
    }

    private static Map<String, Integer> computeMissingBomWithNearbyContainers(
            OalgoCompanionEntity companion,
            ServerLevel level,
            BlockPos anchor,
            Map<String, Integer> bom
    ) {
        if (bom == null || bom.isEmpty()) {
            return Collections.emptyMap();
        }
        Map<String, Integer> available = new HashMap<>();
        CompanionInventory inv = companion.getInventory();
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty()) {
                String id = itemIdOf(st);
                if (!id.isEmpty()) {
                    available.merge(id, st.getCount(), Integer::sum);
                }
            }
        }
        ItemStack off = inv.getOffHand();
        if (!off.isEmpty()) {
            String id = itemIdOf(off);
            if (!id.isEmpty()) {
                available.merge(id, off.getCount(), Integer::sum);
            }
        }
        if (level != null && anchor != null) {
            int r = NEARBY_CONTAINER_SUPPLY_RADIUS;
            BlockPos.MutableBlockPos mpos = new BlockPos.MutableBlockPos();
            for (int dy = -3; dy <= 4; dy++) {
                for (int dx = -r; dx <= r; dx++) {
                    for (int dz = -r; dz <= r; dz++) {
                        mpos.set(anchor.getX() + dx, anchor.getY() + dy, anchor.getZ() + dz);
                        if (!level.isLoaded(mpos)) {
                            continue;
                        }
                        BlockEntity be = level.getBlockEntity(mpos);
                        if (be instanceof Container container) {
                            for (int i = 0; i < container.getContainerSize(); i++) {
                                ItemStack st = container.getItem(i);
                                if (!st.isEmpty()) {
                                    String id = itemIdOf(st);
                                    if (!id.isEmpty()) {
                                        available.merge(id, st.getCount(), Integer::sum);
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        Map<String, Integer> missing = new LinkedHashMap<>();
        for (Map.Entry<String, Integer> e : bom.entrySet()) {
            int have = available.getOrDefault(e.getKey(), 0);
            int diff = e.getValue() - have;
            if (diff > 0) {
                missing.put(e.getKey(), diff);
            }
        }
        return missing;
    }

    private static boolean matchesTargetItem(ItemStack stack, String normItemId, Item blockAsItem) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        String sid = itemIdOf(stack);
        if (!normItemId.isEmpty() && sid.equals(normItemId)) {
            return true;
        }
        return blockAsItem != null && stack.getItem() == blockAsItem;
    }

    private static Item resolveBlockAsItem(String blockId) {
        String norm = normalizeBlockId(blockId);
        Identifier key = Identifier.tryParse(norm);
        if (key == null) {
            return null;
        }
        Block block = BuiltInRegistries.BLOCK.getValue(key);
        if (block == null || block == Blocks.AIR) {
            return null;
        }
        Item item = block.asItem();
        return item != null && item != Blocks.AIR.asItem() ? item : null;
    }

    private static String itemIdOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key != null ? key.toString().toLowerCase(Locale.ROOT) : "";
    }

    private static int swapToSelectedHotbar(OalgoCompanionEntity companion, int slot) {
        CompanionInventory inv = companion.getInventory();
        if (slot < CompanionInventory.HOTBAR_SIZE) {
            inv.setSelectedHotbar(slot);
            return slot;
        }
        int hotbar = inv.getSelectedHotbar();
        ItemStack target = inv.getItem(slot);
        ItemStack prev = inv.getItem(hotbar);
        inv.setItem(hotbar, target);
        inv.setItem(slot, prev);
        return hotbar;
    }

    // =========================================================================
    // JSON & Small Utilities
    // =========================================================================

    private static JsonObject readInlinePropsObject(JsonObject bo) {
        if (bo == null) {
            return null;
        }
        if (bo.has("props") && bo.get("props").isJsonObject()) {
            return bo.getAsJsonObject("props");
        }
        if (bo.has("properties") && bo.get("properties").isJsonObject()) {
            return bo.getAsJsonObject("properties");
        }
        return null;
    }

    private static String parseJsonPaletteEntry(JsonElement pe) {
        if (pe == null || pe.isJsonNull()) {
            return "minecraft:air";
        }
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
                    ? po.getAsJsonObject("properties")
                    : (po.has("props") && po.get("props").isJsonObject()
                    ? po.getAsJsonObject("props") : null));
            if (props != null && props.size() > 0) {
                return mergeStateWithProps(id, props);
            }
            return id;
        }
        return "minecraft:air";
    }

    private static int resolveJsonPaletteRef(
            JsonElement ref,
            JsonObject inlineProps,
            List<String> palette,
            Map<String, Integer> paletteLookup,
            Map<Integer, Integer> spongePaletteMap
    ) {
        if (ref == null || ref.isJsonNull() || !ref.isJsonPrimitive()) {
            return -1;
        }
        if (ref.getAsJsonPrimitive().isNumber()) {
            int raw = ref.getAsInt();
            int idx = !spongePaletteMap.isEmpty()
                    ? spongePaletteMap.getOrDefault(raw, -1)
                    : ((raw >= 0 && raw < palette.size()) ? raw : -1);
            if (idx < 0 || inlineProps == null || inlineProps.size() == 0) {
                return idx;
            }
            String merged = mergeStateWithProps(palette.get(idx), inlineProps);
            return paletteLookup.computeIfAbsent(merged, k -> {
                int next = palette.size();
                palette.add(k);
                return next;
            });
        }
        String rawState = ref.getAsString();
        String merged = (inlineProps != null && inlineProps.size() > 0)
                ? mergeStateWithProps(rawState, inlineProps)
                : rawState;
        return paletteLookup.computeIfAbsent(merged, k -> {
            int next = palette.size();
            palette.add(k);
            return next;
        });
    }

    private static String mergeStateWithProps(String rawState, JsonObject propsObj) {
        String baseId = normalizeBlockId(rawState);
        TreeMap<String, String> merged = new TreeMap<>(parseBlockStateProperties(rawState));
        if (propsObj != null) {
            for (Map.Entry<String, JsonElement> e : propsObj.entrySet()) {
                if (e.getKey() != null && !e.getKey().isBlank()
                        && e.getValue() != null && e.getValue().isJsonPrimitive()) {
                    merged.put(
                            e.getKey().trim().toLowerCase(Locale.ROOT),
                            e.getValue().getAsString().trim().toLowerCase(Locale.ROOT));
                }
            }
        }
        return formatBlockState(baseId, merged);
    }

    private static JsonElement firstPresent(JsonObject obj, String... keys) {
        for (String key : keys) {
            if (obj.has(key) && !obj.get(key).isJsonNull()) {
                return obj.get(key);
            }
        }
        return null;
    }

    private static void copyOptionalString(JsonObject from, JsonObject to, String key) {
        if (from != null && to != null && from.has(key) && from.get(key).isJsonPrimitive()) {
            to.addProperty(key, from.get(key).getAsString());
        }
    }

    private static Direction parseDirection(String raw) {
        if (raw == null || raw.isBlank()) {
            return null;
        }
        return Direction.byName(raw.trim().toLowerCase(Locale.ROOT));
    }

    private static Direction.Axis parseAxis(String raw) {
        if (raw == null || raw.isBlank()) {
            return null;
        }
        return switch (raw.trim().toLowerCase(Locale.ROOT)) {
            case "x" -> Direction.Axis.X;
            case "y" -> Direction.Axis.Y;
            case "z" -> Direction.Axis.Z;
            default -> null;
        };
    }

    private static boolean isHorizontalDirection(String raw) {
        if (raw == null) {
            return false;
        }
        return switch (raw.trim().toLowerCase(Locale.ROOT)) {
            case "north", "south", "east", "west" -> true;
            default -> false;
        };
    }

    private static Rotation toMcRotation(String key) {
        return switch (normalizeRotationKey(key)) {
            case "CLOCKWISE_90" -> Rotation.CLOCKWISE_90;
            case "CLOCKWISE_180" -> Rotation.CLOCKWISE_180;
            case "COUNTERCLOCKWISE_90" -> Rotation.COUNTERCLOCKWISE_90;
            default -> Rotation.NONE;
        };
    }

    private static Mirror toMcMirror(String key) {
        return switch (normalizeMirrorKey(key)) {
            case "LEFT_RIGHT" -> Mirror.LEFT_RIGHT;
            case "FRONT_BACK" -> Mirror.FRONT_BACK;
            default -> Mirror.NONE;
        };
    }

    private static String serializeBlockState(BlockState state) {
        if (state == null) {
            return "minecraft:air";
        }
        try {
            return BlockStateParser.serialize(state);
        } catch (Throwable ignored) {
            Identifier key = BuiltInRegistries.BLOCK.getKey(state.getBlock());
            return key != null ? key.toString() : "minecraft:air";
        }
    }

    private static String coordKey(int x, int y, int z) {
        return x + "," + y + "," + z;
    }

    private static JsonObject toJsonIntMap(Map<String, Integer> map, int limit) {
        JsonObject o = new JsonObject();
        if (map == null) {
            return o;
        }
        int added = 0;
        for (Map.Entry<String, Integer> e : map.entrySet()) {
            if (limit > 0 && added >= limit) {
                break;
            }
            o.addProperty(e.getKey(), e.getValue());
            added++;
        }
        return o;
    }

    static CompanionTaskQueue.StepOutcome buildCompletionOutcome(
            String schematicName,
            int placed,
            int skippedMatching,
            int skippedMissing,
            int failed,
            int foliageCleared,
            int total,
            Map<String, Integer> missingRuntime
    ) {
        boolean missingAll = placed == 0 && skippedMissing > 0 && skippedMatching == 0;
        if (missingAll) {
            String errMsg = "MISSING_MATERIALS: placed=0, missing=" + skippedMissing + " for " + schematicName;
            JsonObject r = err("build_schematic", errMsg);
            r.addProperty("code", "MISSING_MATERIALS");
            r.addProperty("name", schematicName);
            r.addProperty("placed", 0);
            r.addProperty("skipped", skippedMissing);
            r.addProperty("skippedMatching", 0);
            r.addProperty("skippedMissing", skippedMissing);
            r.addProperty("failed", failed);
            r.addProperty("foliageCleared", foliageCleared);
            r.addProperty("total", total);
            if (missingRuntime != null && !missingRuntime.isEmpty()) {
                r.add("missingMaterials", toJsonIntMap(missingRuntime, 0));
            }
            return CompanionTaskQueue.StepOutcome.failed(errMsg, r, total, total, "Missing materials");
        }
        JsonObject r = ok("build_schematic",
                "Built " + schematicName + " (placed=" + placed
                        + ", matching=" + skippedMatching
                        + ", missing=" + skippedMissing
                        + ", failed=" + failed + ")");
        r.addProperty("name", schematicName);
        r.addProperty("placed", placed);
        r.addProperty("skipped", skippedMatching + skippedMissing);
        r.addProperty("skippedMatching", skippedMatching);
        r.addProperty("skippedMissing", skippedMissing);
        r.addProperty("failed", failed);
        r.addProperty("foliageCleared", foliageCleared);
        r.addProperty("total", total);
        if (missingRuntime != null && !missingRuntime.isEmpty()) {
            r.add("missingMaterials", toJsonIntMap(missingRuntime, 0));
        }
        return CompanionTaskQueue.StepOutcome.completed(r, total, total, "Build complete");
    }

    private static JsonObject ok(String action, String message) {
        JsonObject o = JsonUtil.ok();
        o.addProperty("action", action);
        o.addProperty("message", message);
        return o;
    }

    private static JsonObject err(String action, String message) {
        JsonObject o = JsonUtil.err(message);
        o.addProperty("action", action);
        return o;
    }
}
