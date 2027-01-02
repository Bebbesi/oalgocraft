package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.SpatialSnapshot;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.PriorityQueue;
import java.util.Set;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicReferenceArray;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.SectionPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.tags.TagKey;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.AbstractFurnaceBlock;
import net.minecraft.world.level.block.BarrelBlock;
import net.minecraft.world.level.block.BaseFireBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CampfireBlock;
import net.minecraft.world.level.block.ChestBlock;
import net.minecraft.world.level.block.CropBlock;
import net.minecraft.world.level.block.DispenserBlock;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.DropperBlock;
import net.minecraft.world.level.block.EnderChestBlock;
import net.minecraft.world.level.block.Fallable;
import net.minecraft.world.level.block.FallingBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.HopperBlock;
import net.minecraft.world.level.block.LadderBlock;
import net.minecraft.world.level.block.ScaffoldingBlock;
import net.minecraft.world.level.block.ShulkerBoxBlock;
import net.minecraft.world.level.block.TrapDoorBlock;
import net.minecraft.world.level.block.VineBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.lighting.LayerLightEventListener;
import net.minecraft.world.level.lighting.LevelLightEngine;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.capabilities.Capabilities;

/**
 * High-speed 3D voxel spatial cognition around the player for MC 26.4.
 *
 * <p>Produces palette-compressed {@link SpatialSnapshot} volumes with semantic bitmasks,
 * light levels, hazard summaries, fast block search, 2D walkable heightmaps, and exact
 * blockstate inspection. Pure ID/math helpers avoid loading Minecraft classes so unit tests
 * can exercise them without bootstrapping MC.
 *
 * <p>Flat 3D array ordering is {@code y,z,x}: {@code ((ly * sizeZ) + lz) * sizeX + lx}.
 * Flat 2D heightmap ordering is {@code z,x}: {@code lz * sizeX + lx}.
 */
public final class SpatialGridScanner {
    public static final int DEFAULT_RADIUS_X = 12;
    public static final int DEFAULT_RADIUS_Y = 8;
    public static final int DEFAULT_RADIUS_Z = 12;
    public static final int MAX_RADIUS_X = 24;
    public static final int MAX_RADIUS_Y = 16;
    public static final int MAX_RADIUS_Z = 24;
    public static final int DEFAULT_HEIGHTMAP_RADIUS = 16;
    public static final int MAX_HEIGHTMAP_RADIUS = 24;
    public static final int DEFAULT_HEIGHTMAP_VERTICAL = 16;
    public static final int MAX_HEIGHTMAP_VERTICAL = 24;
    public static final int DEFAULT_FIND_LIMIT = 50;
    public static final int MAX_FIND_LIMIT = 500;
    public static final int VOID_DROP_THRESHOLD = 4;
    public static final int FALLING_OVERHEAD_RANGE = 3;

    private static final int COMPACT_POI_LIMIT = 16;
    private static final int FULL_POI_LIMIT = 8;
    private static final int MAX_BLOCK_COUNTS = 25;
    private static final int MAX_TAG_OUTPUT = 64;
    private static final long MAIN_THREAD_TIMEOUT_MS = 5000L;
    private static final int NO_FALLING = 999;
    private static final String AIR_ID = "minecraft:air";
    private static final String VOID_AIR_ID = "minecraft:void_air";
    private static final String UNLOADED_ID = "oalgomind:unloaded";

    // Heightmap legend codes for the Web Console radar canvas.
    public static final int HM_SAFE = 0;
    public static final int HM_WATER = 1;
    public static final int HM_DROP = 2;
    public static final int HM_FALLING = 3;
    public static final int HM_FIRE = 4;
    public static final int HM_LAVA = 5;
    public static final int HM_UNLOADED = 6;

    private static final Set<String> MACHINE_KEYWORDS = Set.of(
            "machine", "furnace", "smelter", "crusher", "macerator", "pulverizer",
            "assembler", "foundry", "compressor", "centrifuge", "extractor",
            "generator", "reactor", "turbine", "boiler", "dynamo", "solar",
            "energizer", "enrichment", "infuser", "refinery", "condenser",
            "press", "mixer", "drill", "harvester", "planter", "pump",
            "miner", "quarry", "alloy_smelter", "sag_mill", "sagmill", "conduit",
            "pipe", "cable", "controller", "interface", "terminal", "drive",
            "charger", "inscriber", "electrolyzer", "distillery", "distiller", "oven",
            "kiln", "burner", "engine", "motor", "gearbox", "crafter",
            "router", "laser", "beacon", "enchanting_table", "brewing_stand"
    );

    private static final Set<String> CONTAINER_KEYWORDS = Set.of(
            "chest", "barrel", "shulker_box", "hopper", "crate", "drawer",
            "storage_box", "cabinet", "locker", "bin", "vault", "silo",
            "depot", "dispenser", "dropper", "strongbox", "toolbox"
    );

    private static final Set<String> DECOR_BE_KEYWORDS = Set.of(
            "sign", "banner", "skull", "head", "flower_pot", "decorated_pot",
            "bed", "bell", "campfire", "jukebox", "lectern", "conduit_frame",
            "hanging_sign", "painting", "brushable"
    );

    private static final Set<String> WORKSTATION_KEYWORDS = Set.of(
            "crafting_table", "furnace", "blast_furnace", "smoker", "anvil",
            "smithing_table", "enchanting_table", "grindstone", "stonecutter",
            "loom", "cartography_table", "brewing_stand", "fletching_table",
            "lectern", "composter", "cauldron", "beacon", "workbench",
            "assembler", "part_builder", "tool_station", "tinker_station",
            "inscriber", "pattern_encoding_terminal", "arcane_workbench"
    );

    private static final Set<String> TECH_MOD_NAMESPACES = Set.of(
            "create", "mekanism", "ae2", "extendedae", "advanced_ae",
            "refinedstorage", "oritech", "enderio", "powah", "pneumaticcraft",
            "bigreactors", "immersiveengineering", "industrialforegoing",
            "tconstruct", "thermal", "pipez", "fluxnetworks", "sfm", "xnet",
            "rftools", "draconicevolution",
            "ironfurnaces", "botanypots", "mysticalagriculture", "computercraft"
    );

    private static final int ALL_FLAGS_MASK = SpatialSnapshot.ALL_FLAGS_MASK;
    private static final int META_HAZARD = 1 << 16;
    private static final int META_FALLING = 1 << 17;
    private static final int META_WORKSTATION = 1 << 18;
    private static final int META_DECOR_BE = 1 << 19;

    private static final byte KW_MACHINE = 1;
    private static final byte KW_CONTAINER = 1 << 1;
    private static final byte KW_DECOR_BE = 1 << 2;
    private static final byte KW_WORKSTATION = 1 << 3;

    private static final int KW_TABLE_SIZE = 512;
    private static final int KW_TABLE_MASK = KW_TABLE_SIZE - 1;
    private static final String[] KW_KEYS = new String[KW_TABLE_SIZE];
    private static final byte[] KW_VALS = new byte[KW_TABLE_SIZE];

    private static final int EXACT_TABLE_SIZE = 256;
    private static final int EXACT_TABLE_MASK = EXACT_TABLE_SIZE - 1;
    private static final String[] EXACT_KEYS = new String[EXACT_TABLE_SIZE];
    private static final int[] EXACT_VALS = new int[EXACT_TABLE_SIZE];

    private static final int[] POW31 = new int[33];

    private static final int ID_CACHE_SIZE = 2048;
    private static final int ID_CACHE_MASK = ID_CACHE_SIZE - 1;

    private record BlockIdMetaEntry(String id, int meta) {
    }

    private static final BlockIdMetaEntry[] ID_META_CACHE = new BlockIdMetaEntry[ID_CACHE_SIZE];

    private static final JsonPrimitive[] FLAG_NAME_PRIMITIVES = {
            new JsonPrimitive("SOLID"),
            new JsonPrimitive("WALKABLE"),
            new JsonPrimitive("CLIMBABLE"),
            new JsonPrimitive("WATER"),
            new JsonPrimitive("LAVA"),
            new JsonPrimitive("FIRE"),
            new JsonPrimitive("VOID_DROP"),
            new JsonPrimitive("FALLING_OVERHEAD"),
            new JsonPrimitive("MACHINE"),
            new JsonPrimitive("CONTAINER"),
            new JsonPrimitive("ORE"),
            new JsonPrimitive("CROP"),
            new JsonPrimitive("DOOR")
    };

    private static final AtomicReferenceArray<JsonArray> FLAG_NAMES_CACHE =
            new AtomicReferenceArray<>(ALL_FLAGS_MASK + 1);

    private static final Direction[] ALL_PROBE_SIDES = {
            null, Direction.UP, Direction.DOWN, Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST
    };

    static {
        POW31[0] = 1;
        for (int i = 1; i < POW31.length; i++) {
            POW31[i] = POW31[i - 1] * 31;
        }
        registerKeywords(MACHINE_KEYWORDS, KW_MACHINE);
        registerKeywords(CONTAINER_KEYWORDS, KW_CONTAINER);
        registerKeywords(DECOR_BE_KEYWORDS, KW_DECOR_BE);
        registerKeywords(WORKSTATION_KEYWORDS, KW_WORKSTATION);

        registerExactPath("water", SpatialSnapshot.FLAG_WATER);
        registerExactPath("flowing_water", SpatialSnapshot.FLAG_WATER);
        registerExactPath("bubble_column", SpatialSnapshot.FLAG_WATER);
        registerExactPath("lava", SpatialSnapshot.FLAG_LAVA | META_HAZARD);
        registerExactPath("flowing_lava", SpatialSnapshot.FLAG_LAVA | META_HAZARD);
        registerExactPath("fire", SpatialSnapshot.FLAG_FIRE | META_HAZARD);
        registerExactPath("soul_fire", SpatialSnapshot.FLAG_FIRE | META_HAZARD);
        registerExactPath("ladder", SpatialSnapshot.FLAG_CLIMBABLE);
        registerExactPath("vine", SpatialSnapshot.FLAG_CLIMBABLE);
        registerExactPath("weeping_vines", SpatialSnapshot.FLAG_CLIMBABLE);
        registerExactPath("weeping_vines_plant", SpatialSnapshot.FLAG_CLIMBABLE);
        registerExactPath("twisting_vines", SpatialSnapshot.FLAG_CLIMBABLE);
        registerExactPath("twisting_vines_plant", SpatialSnapshot.FLAG_CLIMBABLE);
        registerExactPath("cave_vines", SpatialSnapshot.FLAG_CLIMBABLE);
        registerExactPath("cave_vines_plant", SpatialSnapshot.FLAG_CLIMBABLE);
        registerExactPath("scaffolding", SpatialSnapshot.FLAG_CLIMBABLE);
        registerExactPath("ancient_debris", SpatialSnapshot.FLAG_ORE);
        registerExactPath("door", SpatialSnapshot.FLAG_DOOR);
        registerExactPath("trapdoor", SpatialSnapshot.FLAG_DOOR);
        registerExactPath("fence_gate", SpatialSnapshot.FLAG_DOOR);
        registerExactPath("wheat", SpatialSnapshot.FLAG_CROP);
        registerExactPath("carrots", SpatialSnapshot.FLAG_CROP);
        registerExactPath("potatoes", SpatialSnapshot.FLAG_CROP);
        registerExactPath("beetroots", SpatialSnapshot.FLAG_CROP);
        registerExactPath("nether_wart", SpatialSnapshot.FLAG_CROP);
        registerExactPath("torchflower_crop", SpatialSnapshot.FLAG_CROP);
        registerExactPath("pitcher_crop", SpatialSnapshot.FLAG_CROP);
        registerExactPath("cocoa", SpatialSnapshot.FLAG_CROP);

        registerExactPath("magma_block", META_HAZARD);
        registerExactPath("cactus", META_HAZARD);
        registerExactPath("powder_snow", META_HAZARD);
        registerExactPath("wither_rose", META_HAZARD);
        registerExactPath("sweet_berry_bush", META_HAZARD);
        registerExactPath("pointed_dripstone", META_HAZARD);
        registerExactPath("campfire", META_HAZARD);
        registerExactPath("soul_campfire", META_HAZARD);

        registerExactPath("sand", META_FALLING);
        registerExactPath("red_sand", META_FALLING);
        registerExactPath("gravel", META_FALLING);
        registerExactPath("anvil", META_FALLING);
        registerExactPath("chipped_anvil", META_FALLING);
        registerExactPath("damaged_anvil", META_FALLING);
        registerExactPath("dragon_egg", META_FALLING);
        registerExactPath("suspicious_sand", META_FALLING);
        registerExactPath("suspicious_gravel", META_FALLING);

        FLAG_NAMES_CACHE.setRelease(0, new JsonArray(0));
    }

    private static void registerKeywords(Set<String> words, byte bit) {
        for (String w : words) {
            int h = hashAsciiLower(w, 0, w.length());
            int slot = mixHash(h) & KW_TABLE_MASK;
            while (KW_KEYS[slot] != null && !KW_KEYS[slot].equals(w)) {
                slot = (slot + 1) & KW_TABLE_MASK;
            }
            KW_KEYS[slot] = w;
            KW_VALS[slot] = (byte) (KW_VALS[slot] | bit);
        }
    }

    private static void registerExactPath(String path, int bits) {
        int h = hashAsciiLower(path, 0, path.length());
        int slot = mixHash(h) & EXACT_TABLE_MASK;
        while (EXACT_KEYS[slot] != null && !EXACT_KEYS[slot].equals(path)) {
            slot = (slot + 1) & EXACT_TABLE_MASK;
        }
        EXACT_KEYS[slot] = path;
        EXACT_VALS[slot] |= bits;
    }

    private final MindContext context;

    /**
     * Lazy Minecraft tag holder so pure-Java static helpers can run in unit tests without
     * triggering Minecraft registry class initialization.
     */
    private static final class McTags {
        static final TagKey<Block> COMMON_ORES = TagKey.create(
                Registries.BLOCK, Identifier.fromNamespaceAndPath("c", "ores"));
        static final TagKey<Block> COMMON_CHESTS = TagKey.create(
                Registries.BLOCK, Identifier.fromNamespaceAndPath("c", "chests"));
        static final TagKey<Block> COMMON_BARRELS = TagKey.create(
                Registries.BLOCK, Identifier.fromNamespaceAndPath("c", "barrels"));

        private McTags() {
        }
    }

    public SpatialGridScanner() {
        this(MindContext.get());
    }

    public SpatialGridScanner(MindContext context) {
        this.context = Objects.requireNonNull(context, "context");
        this.context.registerService(SpatialGridScanner.class, this);
        registerRpcs();
    }

    public void registerRpcs() {
        context.registerRpc("spatial.scan", this::handleScanRpc);
        context.registerRpc("spatial.find_blocks", this::handleFindBlocksRpc);
        context.registerRpc("spatial.heightmap", this::handleHeightmapRpc);
        context.registerRpc("spatial.block_at", this::handleBlockAtRpc);
    }

    // -------------------------------------------------------------------------
    // Pure static helpers (safe to call without booting Minecraft)
    // -------------------------------------------------------------------------

    /**
     * Computes flat 3D index in {@code y,z,x} order for a {@link SpatialSnapshot}.
     */
    public static int indexOf(int localX, int localY, int localZ, int sizeX, int sizeY, int sizeZ) {
        if (localX < 0 || localX >= sizeX || localY < 0 || localY >= sizeY || localZ < 0 || localZ >= sizeZ) {
            throw new IndexOutOfBoundsException(
                    "Local voxel out of bounds: (" + localX + "," + localY + "," + localZ
                            + ") for size (" + sizeX + "," + sizeY + "," + sizeZ + ")");
        }
        return (localY * sizeZ + localZ) * sizeX + localX;
    }

    /**
     * Clamps a radius parameter to {@code [0, max]}, using {@code fallback} when negative.
     */
    public static int clampRadius(int value, int fallback, int max) {
        int raw = value < 0 ? fallback : value;
        if (raw < 0) {
            return 0;
        }
        return Math.min(raw, max);
    }

    /**
     * Pure ID-based semantic flag classifier (no Minecraft runtime dependency).
     * Does not include context-dependent flags such as {@code FLAG_WALKABLE},
     * {@code FLAG_VOID_DROP}, {@code FLAG_FALLING_OVERHEAD}, or {@code FLAG_SOLID}.
     */
    public static int classifyIntrinsicFlags(String blockId) {
        return classifyBlockIdMeta(blockId) & ALL_FLAGS_MASK;
    }

    public static boolean isHazardBlockId(String blockId) {
        return (classifyBlockIdMeta(blockId) & META_HAZARD) != 0;
    }

    public static boolean isFallingBlockId(String blockId) {
        return (classifyBlockIdMeta(blockId) & META_FALLING) != 0;
    }

    public static boolean isWorkstationId(String blockId) {
        return (classifyBlockIdMeta(blockId) & META_WORKSTATION) != 0;
    }

    /**
     * Returns a pre-cached, read-only {@link JsonArray} listing every active semantic flag name
     * in canonical bit order ({@code SOLID} through {@code DOOR}).
     */
    public static JsonArray flagNames(int flags) {
        int mask = flags & ALL_FLAGS_MASK;
        JsonArray cached = FLAG_NAMES_CACHE.getAcquire(mask);
        if (cached != null) {
            return cached;
        }
        JsonArray built = buildFlagNamesArray(mask);
        if (FLAG_NAMES_CACHE.compareAndSet(mask, null, built)) {
            return built;
        }
        JsonArray winner = FLAG_NAMES_CACHE.getAcquire(mask);
        return winner != null ? winner : built;
    }

    private static JsonArray buildFlagNamesArray(int mask) {
        int count = Integer.bitCount(mask);
        JsonArray arr = new JsonArray(count);
        int m = mask;
        while (m != 0) {
            int bit = Integer.numberOfTrailingZeros(m);
            arr.add(FLAG_NAME_PRIMITIVES[bit]);
            m &= m - 1;
        }
        return arr;
    }

    private static int classifyBlockIdMeta(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return 0;
        }
        int s0 = mixHash(blockId.hashCode()) & ID_CACHE_MASK;
        BlockIdMetaEntry e0 = ID_META_CACHE[s0];
        if (e0 != null && (e0.id == blockId || e0.id.equals(blockId))) {
            return e0.meta;
        }
        int s1 = s0 ^ 1;
        BlockIdMetaEntry e1 = ID_META_CACHE[s1];
        if (e1 != null && (e1.id == blockId || e1.id.equals(blockId))) {
            return e1.meta;
        }
        return computeAndCacheBlockIdMeta(blockId, s0, s1, e0);
    }

    private static int computeAndCacheBlockIdMeta(String blockId, int s0, int s1, BlockIdMetaEntry prev0) {
        int meta = computeBlockIdMeta(blockId);
        if (blockId.length() <= 160) {
            BlockIdMetaEntry created = new BlockIdMetaEntry(blockId, meta);
            if (prev0 != null) {
                ID_META_CACHE[s1] = prev0;
            }
            ID_META_CACHE[s0] = created;
        }
        return meta;
    }

    /**
     * Zero-allocation single-pass classifier computing all 13 intrinsic {@code FLAG_*} bits plus
     * {@code META_HAZARD}, {@code META_FALLING}, {@code META_WORKSTATION}, and {@code META_DECOR_BE}.
     */
    private static int computeBlockIdMeta(String blockId) {
        int len = blockId.length();
        boolean nonBlank = false;
        int colon = -1;
        for (int i = 0; i < len; i++) {
            char c = blockId.charAt(i);
            if (!Character.isWhitespace(c)) {
                nonBlank = true;
            }
            if (c == ':' && colon < 0) {
                colon = i;
            }
        }
        if (!nonBlank) {
            return 0;
        }

        int pathStart = colon >= 0 ? colon + 1 : 0;
        int pathLen = len - pathStart;
        if (pathLen <= 0) {
            return 0;
        }

        // Fast-exit common air / unloaded IDs.
        if (pathLen == 3 && equalsAsciiLower(blockId, pathStart, len, "air")) {
            return 0;
        }
        if (pathLen == 8 && (equalsAsciiLower(blockId, pathStart, len, "cave_air")
                || equalsAsciiLower(blockId, pathStart, len, "void_air")
                || equalsAsciiLower(blockId, pathStart, len, "unloaded"))) {
            return 0;
        }

        // Single pass over path: compute full path hash + 1/2/3-token keyword masks.
        int fullHash = 0;
        int kwMask = 0;
        int t0Start = pathStart;
        int t0Hash = 0;
        int t1Start = -1;
        int t1Hash = 0;
        int t2Start = -1;
        int t21Hash = 0;

        for (int i = pathStart; i <= len; i++) {
            char raw = i < len ? blockId.charAt(i) : '_';
            char lc = toLowerAscii(raw);
            if (i < len) {
                fullHash = 31 * fullHash + lc;
            }
            if (raw == '_' || i == len) {
                int t0Len = i - t0Start;
                if (t0Len > 0) {
                    kwMask |= lookupKeyword(blockId, t0Start, i, t0Hash);
                    int cur21Hash = 0;
                    if (t1Start >= 0) {
                        cur21Hash = combineTokenHash(blockId, t1Start, i, t1Hash, t0Hash, t0Len);
                        kwMask |= lookupKeyword(blockId, t1Start, i, cur21Hash);
                        if (t2Start >= 0) {
                            int h3 = combineTokenHash(blockId, t2Start, i, t21Hash, t0Hash, t0Len);
                            kwMask |= lookupKeyword(blockId, t2Start, i, h3);
                        }
                        t2Start = t1Start;
                        t21Hash = cur21Hash;
                    } else {
                        t2Start = -1;
                    }
                    t1Start = t0Start;
                    t1Hash = t0Hash;
                } else {
                    t1Start = -1;
                    t2Start = -1;
                }
                t0Start = i + 1;
                t0Hash = 0;
            } else {
                t0Hash = 31 * t0Hash + lc;
            }
        }

        int meta = lookupExactPath(blockId, pathStart, len, fullHash);

        // Suffix / substring intrinsic rules (zero allocation).
        if (endsWithAsciiLower(blockId, pathStart, len, "_ladder")) {
            meta |= SpatialSnapshot.FLAG_CLIMBABLE;
        }
        if (containsAsciiLower(blockId, pathStart, len, "_ore")
                || containsAsciiLower(blockId, pathStart, len, "ancient_debris")) {
            meta |= SpatialSnapshot.FLAG_ORE;
        }
        if (endsWithAsciiLower(blockId, pathStart, len, "_door")
                || endsWithAsciiLower(blockId, pathStart, len, "_trapdoor")
                || endsWithAsciiLower(blockId, pathStart, len, "_fence_gate")) {
            meta |= SpatialSnapshot.FLAG_DOOR;
        }
        if (endsWithAsciiLower(blockId, pathStart, len, "_crop")
                || endsWithAsciiLower(blockId, pathStart, len, "_crops")) {
            meta |= SpatialSnapshot.FLAG_CROP;
        }
        if (endsWithAsciiLower(blockId, pathStart, len, "_concrete_powder")) {
            meta |= META_FALLING;
        }

        if ((kwMask & KW_CONTAINER) != 0) {
            meta |= SpatialSnapshot.FLAG_CONTAINER;
        }
        if ((kwMask & KW_DECOR_BE) != 0) {
            meta |= META_DECOR_BE;
        } else if ((kwMask & KW_MACHINE) != 0) {
            meta |= SpatialSnapshot.FLAG_MACHINE;
        }
        if ((kwMask & KW_WORKSTATION) != 0) {
            meta |= META_WORKSTATION;
        }
        return meta;
    }

    private static int combineTokenHash(String s, int spanStart, int spanEnd, int prefixHash, int suffixHash, int suffixLen) {
        if (suffixLen < POW31.length) {
            return (prefixHash * 31 + '_') * POW31[suffixLen] + suffixHash;
        }
        return hashAsciiLower(s, spanStart, spanEnd);
    }

    private static byte lookupKeyword(String s, int start, int end, int hash) {
        int slot = mixHash(hash) & KW_TABLE_MASK;
        while (true) {
            String key = KW_KEYS[slot];
            if (key == null) {
                return 0;
            }
            if (equalsAsciiLower(s, start, end, key)) {
                return KW_VALS[slot];
            }
            slot = (slot + 1) & KW_TABLE_MASK;
        }
    }

    private static int lookupExactPath(String s, int start, int end, int hash) {
        int slot = mixHash(hash) & EXACT_TABLE_MASK;
        while (true) {
            String key = EXACT_KEYS[slot];
            if (key == null) {
                return 0;
            }
            if (equalsAsciiLower(s, start, end, key)) {
                return EXACT_VALS[slot];
            }
            slot = (slot + 1) & EXACT_TABLE_MASK;
        }
    }

    private static char toLowerAscii(char c) {
        if (c >= 'A' && c <= 'Z') {
            return (char) (c + 32);
        }
        return c <= 127 ? c : Character.toLowerCase(c);
    }

    private static int hashAsciiLower(String s, int start, int end) {
        int h = 0;
        for (int i = start; i < end; i++) {
            h = 31 * h + toLowerAscii(s.charAt(i));
        }
        return h;
    }

    private static int mixHash(int h) {
        h ^= (h >>> 16);
        h *= 0x7feb352d;
        h ^= (h >>> 15);
        return h;
    }

    private static boolean equalsAsciiLower(String s, int start, int end, String lowerLiteral) {
        int len = end - start;
        if (len != lowerLiteral.length()) {
            return false;
        }
        for (int i = 0; i < len; i++) {
            if (toLowerAscii(s.charAt(start + i)) != lowerLiteral.charAt(i)) {
                return false;
            }
        }
        return true;
    }

    private static boolean endsWithAsciiLower(String s, int start, int end, String lowerSuffix) {
        int sLen = lowerSuffix.length();
        if (end - start < sLen) {
            return false;
        }
        int base = end - sLen;
        for (int i = 0; i < sLen; i++) {
            if (toLowerAscii(s.charAt(base + i)) != lowerSuffix.charAt(i)) {
                return false;
            }
        }
        return true;
    }

    private static boolean containsAsciiLower(String s, int start, int end, String lowerNeedle) {
        int nLen = lowerNeedle.length();
        int limit = end - nLen;
        if (limit < start) {
            return false;
        }
        char first = lowerNeedle.charAt(0);
        for (int i = start; i <= limit; i++) {
            if (toLowerAscii(s.charAt(i)) == first) {
                boolean match = true;
                for (int j = 1; j < nLen; j++) {
                    if (toLowerAscii(s.charAt(i + j)) != lowerNeedle.charAt(j)) {
                        match = false;
                        break;
                    }
                }
                if (match) {
                    return true;
                }
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // Reusable MC 26.4 block classification helpers (for Pathfinder3D / SafeMinerTask)
    // -------------------------------------------------------------------------

    /**
     * Classifies a single world position into its full {@link SpatialSnapshot} {@code FLAG_*}
     * bitmask. Safe to call with {@code null} arguments or unloaded chunks (returns {@code 0}).
     */
    public static int classifyBlock(Level level, BlockPos pos) {
        if (level == null || pos == null || !level.hasChunk(pos.getX() >> 4, pos.getZ() >> 4)) {
            return 0;
        }
        int minY = level.getMinY();
        int maxY = level.getMaxY();
        if (pos.getY() < minY || pos.getY() > maxY) {
            return pos.getY() < minY ? SpatialSnapshot.FLAG_VOID_DROP : 0;
        }

        BlockState state = level.getBlockState(pos);
        String id = blockIdOf(state.getBlock());
        int flags = computeBaseFlags(level, pos, state, id, classifyIntrinsicFlags(id), true);
        boolean solid = (flags & SpatialSnapshot.FLAG_SOLID) != 0;
        boolean water = (flags & SpatialSnapshot.FLAG_WATER) != 0;
        boolean climbable = (flags & SpatialSnapshot.FLAG_CLIMBABLE) != 0;

        BlockPos.MutableBlockPos probe = new BlockPos.MutableBlockPos();

        // Check FLAG_WALKABLE (feet passable + head passable + solid non-hazard floor).
        if (isPassableState(level, pos, state, solid, flags)) {
            probe.set(pos.getX(), pos.getY() + 1, pos.getZ());
            boolean headOk = probe.getY() > maxY || isPassableAt(level, probe);
            if (headOk) {
                probe.set(pos.getX(), pos.getY() - 1, pos.getZ());
                if (probe.getY() >= minY && isFloorSupportAt(level, probe)) {
                    flags |= SpatialSnapshot.FLAG_WALKABLE;
                }
            }
        }

        // Check FLAG_VOID_DROP (open voxel with >= 4 blocks drop below before solid/water/climbable).
        if (!solid && !water && !climbable) {
            int openBelow = 0;
            for (int d = 1; d <= VOID_DROP_THRESHOLD; d++) {
                int py = pos.getY() - d;
                if (py < minY) {
                    openBelow++;
                    continue;
                }
                probe.set(pos.getX(), py, pos.getZ());
                BlockState below = level.getBlockState(probe);
                if (isSupportForDrop(level, probe, below)) {
                    break;
                }
                openBelow++;
            }
            if (openBelow >= VOID_DROP_THRESHOLD) {
                flags |= SpatialSnapshot.FLAG_VOID_DROP;
            }
        }

        // Check FLAG_FALLING_OVERHEAD (falling block 1..3 blocks above before a solid barrier).
        for (int d = 1; d <= FALLING_OVERHEAD_RANGE; d++) {
            int py = pos.getY() + d;
            if (py > maxY) {
                break;
            }
            probe.set(pos.getX(), py, pos.getZ());
            BlockState above = level.getBlockState(probe);
            if (isFallingState(above)) {
                flags |= SpatialSnapshot.FLAG_FALLING_OVERHEAD;
                break;
            }
            if (isSolidState(level, probe, above)) {
                break;
            }
        }

        return flags;
    }

    public static boolean isHazardState(BlockState state) {
        if (state == null || state.isAir()) {
            return false;
        }
        Block block = state.getBlock();
        if (block instanceof BaseFireBlock || state.is(Blocks.LAVA) || state.is(Blocks.FIRE)
                || state.is(Blocks.SOUL_FIRE) || state.is(Blocks.MAGMA_BLOCK)
                || state.is(Blocks.CACTUS) || state.is(Blocks.POWDER_SNOW)
                || state.is(Blocks.WITHER_ROSE) || state.is(Blocks.SWEET_BERRY_BUSH)
                || state.is(Blocks.POINTED_DRIPSTONE) || state.is(BlockTags.FIRE)) {
            return true;
        }
        if (block instanceof CampfireBlock && CampfireBlock.isLitCampfire(state)) {
            return true;
        }
        FluidState fluid = state.getFluidState();
        return !fluid.isEmpty() && fluid.is(FluidTags.LAVA);
    }

    public static boolean isFallingState(BlockState state) {
        if (state == null || state.isAir()) {
            return false;
        }
        Block block = state.getBlock();
        if (block instanceof FallingBlock || block instanceof Fallable) {
            return true;
        }
        return isFallingBlockId(blockIdOf(block));
    }

    // -------------------------------------------------------------------------
    // Core scanning operations
    // -------------------------------------------------------------------------

    public SpatialSnapshot scan(Level level, int cx, int cy, int cz, int rx, int ry, int rz) {
        return scan(level, cx, cy, cz, rx, ry, rz, true);
    }

    public SpatialSnapshot scan(Level level, int cx, int cy, int cz, int rx, int ry, int rz, boolean includeLight) {
        ScanResult result = executeScan(level, cx, cy, cz, rx, ry, rz, includeLight, false, FULL_POI_LIMIT);
        return result.snapshot;
    }

    public JsonObject scanToJson(Level level, int cx, int cy, int cz, int rx, int ry, int rz, boolean compact) {
        return scanToJson(level, cx, cy, cz, rx, ry, rz, true, compact);
    }

    public JsonObject scanToJson(
            Level level, int cx, int cy, int cz, int rx, int ry, int rz, boolean includeLight, boolean compact) {
        if (level == null) {
            return JsonUtil.err("NOT_IN_WORLD", "No active level");
        }
        long startNs = System.nanoTime();
        int poiLimit = compact ? COMPACT_POI_LIMIT : FULL_POI_LIMIT;
        ScanResult res = executeScan(level, cx, cy, cz, rx, ry, rz, includeLight, true, poiLimit);
        double elapsedMs = round2((System.nanoTime() - startNs) / 1_000_000.0);

        JsonObject out = compact ? new JsonObject() : res.snapshot.toJson();
        out.addProperty("ok", true);
        out.addProperty("compact", compact);
        out.addProperty("dimension", dimensionId(level));
        out.addProperty("indexOrder", "y,z,x");
        if (compact) {
            out.addProperty("originX", res.snapshot.originX());
            out.addProperty("originY", res.snapshot.originY());
            out.addProperty("originZ", res.snapshot.originZ());
            out.addProperty("radiusX", res.snapshot.radiusX());
            out.addProperty("radiusY", res.snapshot.radiusY());
            out.addProperty("radiusZ", res.snapshot.radiusZ());
            out.addProperty("sizeX", res.sizeX);
            out.addProperty("sizeY", res.sizeY);
            out.addProperty("sizeZ", res.sizeZ);
            List<String> palList = res.snapshot.palette();
            JsonArray pal = new JsonArray(palList.size());
            for (int i = 0, n = palList.size(); i < n; i++) {
                pal.add(palList.get(i));
            }
            out.add("palette", pal);
            List<String> hazList = res.snapshot.hazardSummaries();
            JsonArray haz = new JsonArray(hazList.size());
            for (int i = 0, n = hazList.size(); i < n; i++) {
                haz.add(hazList.get(i));
            }
            out.add("hazards", haz);
        }
        out.addProperty("voxelCount", res.voxelCount);
        out.addProperty("paletteSize", res.snapshot.palette().size());
        out.addProperty("airCount", res.airCount);
        out.addProperty("unloadedCount", res.unloadedCount);
        out.add("flagCounts", res.flagCountsJson());
        out.add("lightSummary", res.lightSummaryJson(includeLight));
        out.add("pointsOfInterest", res.poisJson());
        if (compact) {
            out.add("blockCounts", res.topBlockCountsJson(MAX_BLOCK_COUNTS));
        }
        out.addProperty("scanTimeMs", elapsedMs);
        return out;
    }

    public JsonObject findBlocks(
            Level level, int cx, int cy, int cz, int rx, int ry, int rz,
            String query, String category, String tag, int limit) {
        if (level == null) {
            return JsonUtil.err("NOT_IN_WORLD", "No active level");
        }
        String normQuery = (query != null && !query.isBlank()) ? query.trim().toLowerCase(Locale.ROOT) : null;
        String normCategory = (category != null && !category.isBlank()) ? category.trim().toLowerCase(Locale.ROOT) : null;
        TagKey<Block> customTag = null;
        if (tag != null && !tag.isBlank()) {
            String rawTag = tag.trim();
            if (rawTag.startsWith("#")) {
                rawTag = rawTag.substring(1);
            }
            Identifier parsed = Identifier.tryParse(rawTag);
            if (parsed == null) {
                return JsonUtil.err("INVALID_TAG", "Invalid block tag identifier: " + tag);
            }
            customTag = TagKey.create(Registries.BLOCK, parsed);
        }
        if (normQuery == null && normCategory == null && customTag == null) {
            return JsonUtil.err("INVALID_PARAMS", "Provide at least one of 'query', 'category', or 'tag'");
        }
        if (normCategory != null && !isSupportedCategory(normCategory)) {
            return JsonUtil.err("INVALID_CATEGORY",
                    "Unsupported category '" + category + "'. Valid: ores, machines, containers, "
                            + "workstations, lava, water, fire, crops, doors, climbables, falling, hazards, walkable");
        }

        int crx = clampRadius(rx, DEFAULT_RADIUS_X, MAX_RADIUS_X);
        int cry = clampRadius(ry, DEFAULT_RADIUS_Y, MAX_RADIUS_Y);
        int crz = clampRadius(rz, DEFAULT_RADIUS_Z, MAX_RADIUS_Z);
        int cappedLimit = Math.max(1, Math.min(limit <= 0 ? DEFAULT_FIND_LIMIT : limit, MAX_FIND_LIMIT));

        long startNs = System.nanoTime();
        int worldMinY = level.getMinY();
        int worldMaxY = level.getMaxY();
        int minX = cx - crx;
        int maxX = cx + crx;
        int minY = cy - cry;
        int maxY = cy + cry;
        int minZ = cz - crz;
        int maxZ = cz + crz;

        boolean needWalkable = "walkable".equals(normCategory);
        boolean needCaps = "containers".equals(normCategory) || "container".equals(normCategory)
                || "machines".equals(normCategory) || "machine".equals(normCategory);
        boolean airCanMatch = needWalkable
                || (customTag != null && Blocks.AIR.defaultBlockState().is(customTag))
                || (normCategory == null && normQuery != null
                && (AIR_ID.contains(normQuery) || "minecraft:cave_air".contains(normQuery) || VOID_AIR_ID.contains(normQuery)));

        Map<Block, CachedBlock> blockCache = new IdentityHashMap<>(128);
        PriorityQueue<BlockMatch> farthestFirst = new PriorityQueue<>(
                cappedLimit + 1, (a, b) -> Double.compare(b.distSq, a.distSq));
        int totalMatched = 0;

        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        int lastChunkX = Integer.MIN_VALUE;
        int lastChunkZ = Integer.MIN_VALUE;
        LevelChunk chunk = null;
        LevelChunkSection[] chunkSections = null;
        int minSectionY = level.getMinSectionY();

        int yLoopStart = Math.max(minY, worldMinY);
        int yLoopEnd = Math.min(maxY, worldMaxY);

        for (int z = minZ; z <= maxZ; z++) {
            int chunkZ = z >> 4;
            int lz16 = z & 15;
            for (int x = minX; x <= maxX; x++) {
                int chunkX = x >> 4;
                if (chunkX != lastChunkX || chunkZ != lastChunkZ) {
                    lastChunkX = chunkX;
                    lastChunkZ = chunkZ;
                    chunk = level.hasChunk(chunkX, chunkZ) ? level.getChunk(chunkX, chunkZ) : null;
                    chunkSections = chunk != null ? chunk.getSections() : null;
                }
                if (chunk == null) {
                    continue;
                }
                int lx16 = x & 15;
                int dx = x - cx;
                int dz = z - cz;
                int lastSecY = Integer.MIN_VALUE;
                LevelChunkSection curSec = null;

                for (int y = yLoopStart; y <= yLoopEnd; y++) {
                    int secY = y >> 4;
                    if (secY != lastSecY) {
                        lastSecY = secY;
                        int sIdx = secY - minSectionY;
                        curSec = (chunkSections != null && sIdx >= 0 && sIdx < chunkSections.length)
                                ? chunkSections[sIdx] : null;
                        if (!airCanMatch && (curSec == null || curSec.hasOnlyAir())) {
                            y = ((secY + 1) << 4) - 1;
                            continue;
                        }
                    }

                    BlockState state = (curSec == null || curSec.hasOnlyAir())
                            ? Blocks.AIR.defaultBlockState()
                            : curSec.getBlockState(lx16, y & 15, lz16);
                    CachedBlock cached = getCachedBlock(blockCache, state.getBlock());

                    if (normQuery != null && !cached.idLower.contains(normQuery)) {
                        continue;
                    }
                    if (customTag != null && !state.is(customTag)) {
                        continue;
                    }

                    int flags = cached.intrinsicFlags;
                    if (state.hasBlockEntity()) {
                        if (needCaps) {
                            pos.set(x, y, z);
                            flags |= probeCapabilityFlags(level, pos, state);
                        }
                        if ((flags & (SpatialSnapshot.FLAG_CONTAINER | SpatialSnapshot.FLAG_MACHINE)) == 0) {
                            flags |= cached.beDefaultFlags;
                        }
                    }

                    if (normCategory != null) {
                        if (needWalkable) {
                            pos.set(x, y, z);
                            flags = classifyBlock(level, pos);
                            if ((flags & SpatialSnapshot.FLAG_WALKABLE) == 0) {
                                continue;
                            }
                        } else if (!matchesCategory(normCategory, state, cached, flags)) {
                            continue;
                        }
                    }

                    totalMatched++;
                    int dy = y - cy;
                    double distSq = (double) dx * dx + (double) dy * dy + (double) dz * dz;
                    if (farthestFirst.size() < cappedLimit || distSq < farthestFirst.peek().distSq) {
                        if (farthestFirst.size() >= cappedLimit) {
                            farthestFirst.poll();
                        }
                        farthestFirst.add(new BlockMatch(cached.id, x, y, z, distSq, flags, 0, 0));
                    }
                }
            }
        }

        List<BlockMatch> sorted = new ArrayList<>(farthestFirst);
        sorted.sort(Comparator.comparingDouble(m -> m.distSq));

        JsonArray matchesArr = new JsonArray(sorted.size());
        for (BlockMatch m : sorted) {
            pos.set(m.x, m.y, m.z);
            int fullFlags = needWalkable ? m.flags : classifyBlock(level, pos);
            int bl = level.getBrightness(LightLayer.BLOCK, pos);
            int sl = level.getBrightness(LightLayer.SKY, pos);
            JsonObject item = new JsonObject();
            item.addProperty("id", m.id);
            item.addProperty("x", m.x);
            item.addProperty("y", m.y);
            item.addProperty("z", m.z);
            item.addProperty("dx", m.x - cx);
            item.addProperty("dy", m.y - cy);
            item.addProperty("dz", m.z - cz);
            item.addProperty("distance", round2(Math.sqrt(m.distSq)));
            item.addProperty("flags", fullFlags);
            item.add("flagNames", flagNames(fullFlags));
            item.addProperty("blockLight", bl);
            item.addProperty("skyLight", sl);
            matchesArr.add(item);
        }

        double elapsedMs = round2((System.nanoTime() - startNs) / 1_000_000.0);
        JsonObject out = JsonUtil.ok();
        out.addProperty("originX", cx);
        out.addProperty("originY", cy);
        out.addProperty("originZ", cz);
        out.addProperty("radiusX", crx);
        out.addProperty("radiusY", cry);
        out.addProperty("radiusZ", crz);
        out.addProperty("dimension", dimensionId(level));
        if (normQuery != null) out.addProperty("query", normQuery);
        if (normCategory != null) out.addProperty("category", normCategory);
        if (customTag != null) out.addProperty("tag", customTag.location().toString());
        out.addProperty("totalMatched", totalMatched);
        out.addProperty("count", sorted.size());
        out.addProperty("truncated", totalMatched > sorted.size());
        out.add("matches", matchesArr);
        out.addProperty("scanTimeMs", elapsedMs);
        return out;
    }

    public JsonObject heightmap(Level level, int cx, int cy, int cz, int rx, int rz, int verticalRange) {
        if (level == null) {
            return JsonUtil.err("NOT_IN_WORLD", "No active level");
        }
        int crx = clampRadius(rx, DEFAULT_HEIGHTMAP_RADIUS, MAX_HEIGHTMAP_RADIUS);
        int crz = clampRadius(rz, DEFAULT_HEIGHTMAP_RADIUS, MAX_HEIGHTMAP_RADIUS);
        int cv = clampRadius(verticalRange, DEFAULT_HEIGHTMAP_VERTICAL, MAX_HEIGHTMAP_VERTICAL);
        if (cv < 4) {
            cv = 4;
        }

        long startNs = System.nanoTime();
        int sizeX = crx * 2 + 1;
        int sizeZ = crz * 2 + 1;
        int worldMinY = level.getMinY();
        int worldMaxY = level.getMaxY();
        int scanMinY = Math.max(worldMinY, cy - cv);
        int scanMaxY = Math.min(worldMaxY, cy + cv);
        int minX = cx - crx;
        int minZ = cz - crz;

        List<String> palette = new ArrayList<>();
        Map<String, Integer> paletteIndex = new HashMap<>();
        palette.add(AIR_ID);
        paletteIndex.put(AIR_ID, 0);
        Map<Block, CachedBlock> blockCache = new IdentityHashMap<>(128);

        int totalCells = sizeX * sizeZ;
        JsonArray heights = new JsonArray(totalCells);
        JsonArray surfaceFlags = new JsonArray(totalCells);
        JsonArray surfaceBlocks = new JsonArray(totalCells);
        JsonArray walkable = new JsonArray(totalCells);
        JsonArray hazards = new JsonArray(totalCells);
        JsonArray blockLights = new JsonArray(totalCells);
        JsonArray skyLights = new JsonArray(totalCells);

        int minFoundY = Integer.MAX_VALUE;
        int maxFoundY = Integer.MIN_VALUE;
        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        BlockPos.MutableBlockPos probe = new BlockPos.MutableBlockPos();

        int lastChunkX = Integer.MIN_VALUE;
        int lastChunkZ = Integer.MIN_VALUE;
        LevelChunk chunk = null;
        LevelChunkSection[] chunkSections = null;
        int minSectionY = level.getMinSectionY();

        for (int lz = 0; lz < sizeZ; lz++) {
            int z = minZ + lz;
            int chunkZ = z >> 4;
            int lz16 = z & 15;
            for (int lx = 0; lx < sizeX; lx++) {
                int x = minX + lx;
                int chunkX = x >> 4;
                if (chunkX != lastChunkX || chunkZ != lastChunkZ) {
                    lastChunkX = chunkX;
                    lastChunkZ = chunkZ;
                    chunk = level.hasChunk(chunkX, chunkZ) ? level.getChunk(chunkX, chunkZ) : null;
                    chunkSections = chunk != null ? chunk.getSections() : null;
                }
                if (chunk == null) {
                    heights.add(JsonNull.INSTANCE);
                    surfaceFlags.add(SpatialSnapshot.cachedInt(0));
                    surfaceBlocks.add(SpatialSnapshot.cachedInt(internPalette(palette, paletteIndex, UNLOADED_ID)));
                    walkable.add(SpatialSnapshot.cachedInt(0));
                    hazards.add(SpatialSnapshot.cachedInt(HM_UNLOADED));
                    blockLights.add(SpatialSnapshot.cachedInt(0));
                    skyLights.add(SpatialSnapshot.cachedInt(0));
                    continue;
                }

                // Prefer walkable position closest to cy so caves/bases show player-level floor.
                int lx16 = x & 15;
                int bestWalkY = Integer.MIN_VALUE;
                int bestWalkDist = Integer.MAX_VALUE;
                int fallbackY = Integer.MIN_VALUE;
                BlockState fallbackState = null;
                int lastSecY = Integer.MIN_VALUE;
                LevelChunkSection curSec = null;

                for (int y = scanMaxY; y >= scanMinY; y--) {
                    int secY = y >> 4;
                    if (secY != lastSecY) {
                        lastSecY = secY;
                        int sIdx = secY - minSectionY;
                        curSec = (chunkSections != null && sIdx >= 0 && sIdx < chunkSections.length)
                                ? chunkSections[sIdx] : null;
                        if (curSec == null || curSec.hasOnlyAir()) {
                            y = secY << 4;
                            continue;
                        }
                    }
                    BlockState state = curSec.getBlockState(lx16, y & 15, lz16);
                    if (state.isAir()) {
                        continue;
                    }
                    if (fallbackY == Integer.MIN_VALUE) {
                        fallbackY = y;
                        fallbackState = state;
                    }
                    pos.set(x, y, z);
                    if (isFloorSupportFromState(level, pos, state, blockCache)) {
                        int standY = y + 1;
                        if (standY <= worldMaxY) {
                            probe.set(x, standY, z);
                            boolean feetOk = isPassableInChunk(level, chunkSections, minSectionY, probe, blockCache);
                            if (feetOk) {
                                probe.set(x, standY + 1, z);
                                boolean headOk = probe.getY() > worldMaxY
                                        || isPassableInChunk(level, chunkSections, minSectionY, probe, blockCache);
                                if (headOk) {
                                    int dist = Math.abs(standY - cy);
                                    if (dist < bestWalkDist) {
                                        bestWalkDist = dist;
                                        bestWalkY = standY;
                                        if (dist == 0) {
                                            break;
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                if (bestWalkY != Integer.MIN_VALUE) {
                    int floorY = bestWalkY - 1;
                    pos.set(x, floorY, z);
                    BlockState floorState = blockStateFromSections(chunkSections, minSectionY, lx16, floorY, lz16);
                    CachedBlock cached = getCachedBlock(blockCache, floorState.getBlock());
                    int colFlags = computeBaseFlags(level, pos, floorState, cached.id, cached.intrinsicFlags, false)
                            | SpatialSnapshot.FLAG_WALKABLE;

                    int hazardCode = HM_SAFE;
                    if (hasFallingAboveInChunk(level, chunkSections, minSectionY, x, bestWalkY, z, worldMaxY, probe)) {
                        colFlags |= SpatialSnapshot.FLAG_FALLING_OVERHEAD;
                        hazardCode = HM_FALLING;
                    }
                    if (isHazardState(floorState)) {
                        hazardCode = (colFlags & SpatialSnapshot.FLAG_LAVA) != 0 ? HM_LAVA : HM_FIRE;
                    }

                    probe.set(x, bestWalkY, z);
                    int bl = level.getBrightness(LightLayer.BLOCK, probe);
                    int sl = level.getBrightness(LightLayer.SKY, probe);

                    heights.add(SpatialSnapshot.cachedInt(floorY));
                    surfaceFlags.add(SpatialSnapshot.cachedInt(colFlags));
                    surfaceBlocks.add(SpatialSnapshot.cachedInt(internPalette(palette, paletteIndex, cached.id)));
                    walkable.add(SpatialSnapshot.cachedInt(1));
                    hazards.add(SpatialSnapshot.cachedInt(hazardCode));
                    blockLights.add(SpatialSnapshot.cachedInt(bl));
                    skyLights.add(SpatialSnapshot.cachedInt(sl));
                    if (floorY < minFoundY) minFoundY = floorY;
                    if (floorY > maxFoundY) maxFoundY = floorY;
                } else if (fallbackY != Integer.MIN_VALUE && fallbackState != null) {
                    pos.set(x, fallbackY, z);
                    CachedBlock cached = getCachedBlock(blockCache, fallbackState.getBlock());
                    int colFlags = computeBaseFlags(level, pos, fallbackState, cached.id, cached.intrinsicFlags, false);
                    int hazardCode = HM_SAFE;
                    if ((colFlags & SpatialSnapshot.FLAG_LAVA) != 0) {
                        hazardCode = HM_LAVA;
                    } else if ((colFlags & SpatialSnapshot.FLAG_FIRE) != 0 || isHazardState(fallbackState)) {
                        hazardCode = HM_FIRE;
                    } else if ((colFlags & SpatialSnapshot.FLAG_WATER) != 0) {
                        hazardCode = HM_WATER;
                    } else if (hasFallingAboveInChunk(level, chunkSections, minSectionY, x, fallbackY + 1, z, worldMaxY, probe)) {
                        colFlags |= SpatialSnapshot.FLAG_FALLING_OVERHEAD;
                        hazardCode = HM_FALLING;
                    }
                    probe.set(x, Math.min(worldMaxY, fallbackY + 1), z);
                    int bl = level.getBrightness(LightLayer.BLOCK, probe);
                    int sl = level.getBrightness(LightLayer.SKY, probe);

                    heights.add(SpatialSnapshot.cachedInt(fallbackY));
                    surfaceFlags.add(SpatialSnapshot.cachedInt(colFlags));
                    surfaceBlocks.add(SpatialSnapshot.cachedInt(internPalette(palette, paletteIndex, cached.id)));
                    walkable.add(SpatialSnapshot.cachedInt(0));
                    hazards.add(SpatialSnapshot.cachedInt(hazardCode));
                    blockLights.add(SpatialSnapshot.cachedInt(bl));
                    skyLights.add(SpatialSnapshot.cachedInt(sl));
                    if (fallbackY < minFoundY) minFoundY = fallbackY;
                    if (fallbackY > maxFoundY) maxFoundY = fallbackY;
                } else {
                    heights.add(JsonNull.INSTANCE);
                    surfaceFlags.add(SpatialSnapshot.cachedInt(SpatialSnapshot.FLAG_VOID_DROP));
                    surfaceBlocks.add(SpatialSnapshot.cachedInt(0));
                    walkable.add(SpatialSnapshot.cachedInt(0));
                    hazards.add(SpatialSnapshot.cachedInt(HM_DROP));
                    blockLights.add(SpatialSnapshot.cachedInt(0));
                    skyLights.add(SpatialSnapshot.cachedInt(0));
                }
            }
        }

        JsonObject legend = new JsonObject();
        legend.addProperty(String.valueOf(HM_SAFE), "safe");
        legend.addProperty(String.valueOf(HM_WATER), "water");
        legend.addProperty(String.valueOf(HM_DROP), "drop");
        legend.addProperty(String.valueOf(HM_FALLING), "falling");
        legend.addProperty(String.valueOf(HM_FIRE), "fire");
        legend.addProperty(String.valueOf(HM_LAVA), "lava");
        legend.addProperty(String.valueOf(HM_UNLOADED), "unloaded");

        double elapsedMs = round2((System.nanoTime() - startNs) / 1_000_000.0);
        JsonObject out = JsonUtil.ok();
        out.addProperty("originX", cx);
        out.addProperty("originY", cy);
        out.addProperty("originZ", cz);
        out.addProperty("radiusX", crx);
        out.addProperty("radiusZ", crz);
        out.addProperty("verticalRange", cv);
        out.addProperty("sizeX", sizeX);
        out.addProperty("sizeZ", sizeZ);
        out.addProperty("scanMinY", scanMinY);
        out.addProperty("scanMaxY", scanMaxY);
        if (minFoundY != Integer.MAX_VALUE) {
            out.addProperty("minHeight", minFoundY);
            out.addProperty("maxHeight", maxFoundY);
        } else {
            out.add("minHeight", JsonNull.INSTANCE);
            out.add("maxHeight", JsonNull.INSTANCE);
        }
        out.addProperty("dimension", dimensionId(level));
        out.addProperty("indexOrder", "z,x");
        JsonArray palArr = new JsonArray(palette.size());
        for (int i = 0, n = palette.size(); i < n; i++) {
            palArr.add(palette.get(i));
        }
        out.add("palette", palArr);
        out.add("legend", legend);
        out.add("heights", heights);
        out.add("surfaceBlocks", surfaceBlocks);
        out.add("surfaceFlags", surfaceFlags);
        out.add("walkable", walkable);
        out.add("hazard", hazards);
        out.add("blockLight", blockLights);
        out.add("skyLight", skyLights);
        out.addProperty("scanTimeMs", elapsedMs);
        return out;
    }

    public JsonObject inspectBlockAt(Level level, int x, int y, int z) {
        if (level == null) {
            return JsonUtil.err("NOT_IN_WORLD", "No active level");
        }
        if (!level.hasChunk(x >> 4, z >> 4)) {
            return JsonUtil.err("CHUNK_UNLOADED", "Chunk not loaded at " + x + "," + y + "," + z);
        }
        if (y < level.getMinY() || y > level.getMaxY()) {
            return JsonUtil.err("OUT_OF_BOUNDS", "Y=" + y + " outside [" + level.getMinY() + "," + level.getMaxY() + "]");
        }

        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos(x, y, z);
        BlockState state = level.getBlockState(pos);
        Block block = state.getBlock();
        Identifier idObj = BuiltInRegistries.BLOCK.getKey(block);
        String id = idObj != null ? idObj.toString() : AIR_ID;
        int flags = classifyBlock(level, pos);

        JsonObject props = new JsonObject();
        state.getValues().forEach((Property.Value<?> pv) -> props.addProperty(pv.property().getName(), pv.valueName()));

        JsonArray tags = new JsonArray();
        int tagCount = 0;
        for (var it = state.tags().iterator(); it.hasNext() && tagCount < MAX_TAG_OUTPUT; tagCount++) {
            tags.add(it.next().location().toString());
        }

        FluidState fluid = state.getFluidState();
        String fluidId = null;
        if (!fluid.isEmpty()) {
            Identifier fid = BuiltInRegistries.FLUID.getKey(fluid.getType());
            fluidId = fid != null ? fid.toString() : null;
        }

        boolean hasBe = state.hasBlockEntity();
        String beTypeId = null;
        boolean hasItemCap = false;
        boolean hasFluidCap = false;
        boolean hasEnergyCap = false;
        if (hasBe) {
            BlockEntity be = level.getBlockEntity(pos);
            if (be != null) {
                Identifier bet = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(be.getType());
                beTypeId = bet != null ? bet.toString() : null;
            }
            CapPresence caps = probeCapabilitiesAllSides(level, pos, state, be);
            hasItemCap = caps.item;
            hasFluidCap = caps.fluid;
            hasEnergyCap = caps.energy;
        }

        float destroySpeed = state.getDestroySpeed(level, pos);
        JsonObject capsObj = new JsonObject();
        capsObj.addProperty("item", hasItemCap);
        capsObj.addProperty("fluid", hasFluidCap);
        capsObj.addProperty("energy", hasEnergyCap);

        JsonObject out = JsonUtil.ok();
        out.addProperty("x", x);
        out.addProperty("y", y);
        out.addProperty("z", z);
        out.addProperty("id", id);
        out.addProperty("namespace", idObj != null ? idObj.getNamespace() : "minecraft");
        out.addProperty("path", idObj != null ? idObj.getPath() : "air");
        out.addProperty("dimension", dimensionId(level));
        out.add("properties", props);
        out.addProperty("flags", flags);
        out.add("flagNames", flagNames(flags));
        out.addProperty("blockLight", level.getBrightness(LightLayer.BLOCK, pos));
        out.addProperty("skyLight", level.getBrightness(LightLayer.SKY, pos));
        out.addProperty("lightEmission", state.getLightEmission(level, pos));
        out.addProperty("lightDampening", state.getLightDampening());
        out.addProperty("isAir", state.isAir());
        out.addProperty("isSolid", (flags & SpatialSnapshot.FLAG_SOLID) != 0);
        out.addProperty("isSolidRender", state.isSolidRender());
        out.addProperty("isFluid", !fluid.isEmpty());
        if (fluidId != null) {
            out.addProperty("fluidId", fluidId);
            out.addProperty("fluidAmount", fluid.getAmount());
            out.addProperty("fluidSource", fluid.isSource());
        }
        out.addProperty("hardness", Float.isFinite(destroySpeed) ? destroySpeed : -1.0f);
        out.addProperty("requiresCorrectTool", state.requiresCorrectToolForDrops());
        out.addProperty("hasBlockEntity", hasBe);
        if (beTypeId != null) {
            out.addProperty("blockEntityType", beTypeId);
        }
        out.add("capabilities", capsObj);
        out.add("tags", tags);
        out.addProperty("isHazard", isHazardState(state));
        out.addProperty("isFalling", isFallingState(state));
        out.addProperty("isWorkstation", isWorkstationId(id));
        return out;
    }

    // -------------------------------------------------------------------------
    // RPC handlers
    // -------------------------------------------------------------------------

    private JsonObject handleScanRpc(JsonObject params) {
        return callOnClientThread(() -> {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null || mc.level == null) {
                return JsonUtil.err("NOT_IN_WORLD", "No active level");
            }
            int[] center = resolveCenter(mc, params);
            if (center == null) {
                return JsonUtil.err("NOT_IN_WORLD", "No player position available; provide cx, cy, cz");
            }
            int sharedRadius = JsonUtil.getInt(params, "radius", -1);
            int rx = readRadius(params, "rx", "radiusX", sharedRadius, DEFAULT_RADIUS_X, MAX_RADIUS_X);
            int ry = readRadius(params, "ry", "radiusY", sharedRadius >= 0 ? Math.min(sharedRadius, MAX_RADIUS_Y) : -1, DEFAULT_RADIUS_Y, MAX_RADIUS_Y);
            int rz = readRadius(params, "rz", "radiusZ", sharedRadius, DEFAULT_RADIUS_Z, MAX_RADIUS_Z);
            boolean compact = JsonUtil.getBool(params, "compact", false);
            boolean includeLight = JsonUtil.getBool(params, "includeLight", true);
            return scanToJson(mc.level, center[0], center[1], center[2], rx, ry, rz, includeLight, compact);
        });
    }

    private JsonObject handleFindBlocksRpc(JsonObject params) {
        return callOnClientThread(() -> {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null || mc.level == null) {
                return JsonUtil.err("NOT_IN_WORLD", "No active level");
            }
            int[] center = resolveCenter(mc, params);
            if (center == null) {
                return JsonUtil.err("NOT_IN_WORLD", "No player position available; provide cx, cy, cz");
            }
            int sharedRadius = JsonUtil.getInt(params, "radius", -1);
            int rx = readRadius(params, "rx", "radiusX", sharedRadius, DEFAULT_RADIUS_X, MAX_RADIUS_X);
            int ry = readRadius(params, "ry", "radiusY", sharedRadius >= 0 ? Math.min(sharedRadius, MAX_RADIUS_Y) : -1, DEFAULT_RADIUS_Y, MAX_RADIUS_Y);
            int rz = readRadius(params, "rz", "radiusZ", sharedRadius, DEFAULT_RADIUS_Z, MAX_RADIUS_Z);
            String query = JsonUtil.getString(params, "query", null);
            String category = JsonUtil.getString(params, "category", null);
            String tag = JsonUtil.getString(params, "tag", null);
            int limit = JsonUtil.getInt(params, "limit", JsonUtil.getInt(params, "maxResults", DEFAULT_FIND_LIMIT));
            return findBlocks(mc.level, center[0], center[1], center[2], rx, ry, rz, query, category, tag, limit);
        });
    }

    private JsonObject handleHeightmapRpc(JsonObject params) {
        return callOnClientThread(() -> {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null || mc.level == null) {
                return JsonUtil.err("NOT_IN_WORLD", "No active level");
            }
            int[] center = resolveCenter(mc, params);
            if (center == null) {
                return JsonUtil.err("NOT_IN_WORLD", "No player position available; provide cx, cy, cz");
            }
            int sharedRadius = JsonUtil.getInt(params, "radius", -1);
            int rx = readRadius(params, "rx", "radiusX", sharedRadius, DEFAULT_HEIGHTMAP_RADIUS, MAX_HEIGHTMAP_RADIUS);
            int rz = readRadius(params, "rz", "radiusZ", sharedRadius, DEFAULT_HEIGHTMAP_RADIUS, MAX_HEIGHTMAP_RADIUS);
            int verticalRange = JsonUtil.getInt(params, "verticalRange",
                    JsonUtil.getInt(params, "ry", DEFAULT_HEIGHTMAP_VERTICAL));
            return heightmap(mc.level, center[0], center[1], center[2], rx, rz, verticalRange);
        });
    }

    private JsonObject handleBlockAtRpc(JsonObject params) {
        if (params == null || !params.has("x") || !params.has("y") || !params.has("z")) {
            return JsonUtil.err("INVALID_PARAMS", "Required integer parameters: x, y, z");
        }
        int x = JsonUtil.getInt(params, "x", 0);
        int y = JsonUtil.getInt(params, "y", 0);
        int z = JsonUtil.getInt(params, "z", 0);
        return callOnClientThread(() -> {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null || mc.level == null) {
                return JsonUtil.err("NOT_IN_WORLD", "No active level");
            }
            return inspectBlockAt(mc.level, x, y, z);
        });
    }

    // -------------------------------------------------------------------------
    // Internal scan implementation
    // -------------------------------------------------------------------------

    private ScanResult executeScan(
            Level level, int cx, int cy, int cz, int rx, int ry, int rz,
            boolean includeLight, boolean collectDetails, int poiLimit) {
        int crx = clampRadius(rx, DEFAULT_RADIUS_X, MAX_RADIUS_X);
        int cry = clampRadius(ry, DEFAULT_RADIUS_Y, MAX_RADIUS_Y);
        int crz = clampRadius(rz, DEFAULT_RADIUS_Z, MAX_RADIUS_Z);

        int sizeX = crx * 2 + 1;
        int sizeY = cry * 2 + 1;
        int sizeZ = crz * 2 + 1;
        int voxelCount = sizeX * sizeY * sizeZ;
        int minX = cx - crx;
        int minY = cy - cry;
        int maxY = cy + cry;
        int minZ = cz - crz;
        int worldMinY = level.getMinY();
        int worldMaxY = level.getMaxY();
        int minSectionY = level.getMinSectionY();

        List<String> palette = new ArrayList<>(32);
        Map<String, Integer> paletteIndex = new HashMap<>(64);
        palette.add(AIR_ID);
        paletteIndex.put(AIR_ID, 0);
        int[] paletteCounts = collectDetails ? new int[64] : null;
        boolean[] paletteWorkstation = new boolean[64];

        int[] indices = new int[voxelCount];
        int[] flags = new int[voxelCount];
        byte[] blockLight = new byte[voxelCount];
        byte[] skyLight = new byte[voxelCount];

        // Column scratch: single int[] + 6 long primitive bitsets (sizeY <= 33 <= 64).
        int[] colFlags = new int[sizeY];

        Map<BlockState, CachedScanState> stateCache = new IdentityHashMap<>(128);
        Map<Block, CachedBlock> blockCache = new IdentityHashMap<>(128);
        int[] flagTotals = new int[13];
        long sumBlockLight = 0L;
        int minBL = 15;
        int maxBL = 0;
        int minSL = 15;
        int maxSL = 0;
        int darkCount = 0;
        int litSamples = 0;
        int airCount = 0;
        int unloadedCount = 0;

        HazardTracker lavaHaz = new HazardTracker("lava");
        HazardTracker fireHaz = new HazardTracker("fire");
        HazardTracker voidHaz = new HazardTracker("void_drop");
        HazardTracker fallHaz = new HazardTracker("falling_overhead");

        PoiCollector pois = collectDetails ? new PoiCollector(poiLimit) : null;

        LayerLightEventListener blockLightListener = null;
        LayerLightEventListener skyLightListener = null;
        if (includeLight) {
            LevelLightEngine lightEngine = level.getLightEngine();
            if (lightEngine != null) {
                blockLightListener = lightEngine.getLayerListener(LightLayer.BLOCK);
                skyLightListener = lightEngine.getLayerListener(LightLayer.SKY);
            }
        }

        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        int lastChunkX = Integer.MIN_VALUE;
        int lastChunkZ = Integer.MIN_VALUE;
        LevelChunk chunk = null;
        LevelChunkSection[] chunkSections = null;

        for (int lz = 0; lz < sizeZ; lz++) {
            int z = minZ + lz;
            int dz = z - cz;
            int chunkZ = z >> 4;
            int lz16 = z & 15;
            for (int lx = 0; lx < sizeX; lx++) {
                int x = minX + lx;
                int dx = x - cx;
                int chunkX = x >> 4;
                int lx16 = x & 15;
                if (chunkX != lastChunkX || chunkZ != lastChunkZ) {
                    lastChunkX = chunkX;
                    lastChunkZ = chunkZ;
                    chunk = level.hasChunk(chunkX, chunkZ) ? level.getChunk(chunkX, chunkZ) : null;
                    chunkSections = chunk != null ? chunk.getSections() : null;
                }

                if (chunk == null) {
                    int unloadedPal = internPalette(palette, paletteIndex, UNLOADED_ID);
                    for (int ly = 0; ly < sizeY; ly++) {
                        int idx = (ly * sizeZ + lz) * sizeX + lx;
                        indices[idx] = unloadedPal;
                        flags[idx] = 0;
                    }
                    unloadedCount += sizeY;
                    continue;
                }

                // Seed void-drop counter with up to 4 blocks below scan box bottom.
                int belowOpen = 0;
                for (int d = 1; d <= VOID_DROP_THRESHOLD; d++) {
                    int py = minY - d;
                    if (py < worldMinY) {
                        belowOpen++;
                        continue;
                    }
                    if (py > worldMaxY) {
                        break;
                    }
                    BlockState belowState = blockStateFromSections(chunkSections, minSectionY, lx16, py, lz16);
                    pos.set(x, py, z);
                    if (isSupportForDrop(level, pos, belowState)) {
                        break;
                    }
                    belowOpen++;
                }

                // Seed floor support directly below minY and head passability directly above maxY.
                boolean floorBelowOk = false;
                if (minY - 1 >= worldMinY && minY - 1 <= worldMaxY) {
                    pos.set(x, minY - 1, z);
                    BlockState belowFloor = blockStateFromSections(chunkSections, minSectionY, lx16, minY - 1, lz16);
                    floorBelowOk = isFloorSupportFromState(level, pos, belowFloor, blockCache);
                }
                boolean headAboveOk = true;
                if (maxY + 1 >= worldMinY && maxY + 1 <= worldMaxY) {
                    pos.set(x, maxY + 1, z);
                    headAboveOk = isPassableInChunk(level, chunkSections, minSectionY, pos, blockCache);
                }

                // Seed falling-overhead distance from 3 blocks above maxY down to maxY + 1.
                int fallingDist = NO_FALLING;
                for (int py = Math.min(worldMaxY, maxY + FALLING_OVERHEAD_RANGE); py > maxY; py--) {
                    BlockState aboveState = blockStateFromSections(chunkSections, minSectionY, lx16, py, lz16);
                    if (aboveState.isAir()) {
                        if (fallingDist < NO_FALLING) {
                            fallingDist++;
                        }
                        continue;
                    }
                    if (isFallingState(aboveState)) {
                        fallingDist = 1;
                    } else {
                        pos.set(x, py, z);
                        if (isSolidState(level, pos, aboveState)) {
                            fallingDist = NO_FALLING;
                        } else if (fallingDist < NO_FALLING) {
                            fallingDist++;
                        }
                    }
                }

                // Primitive bitsets for this vertical column (sizeY <= 33 <= 64).
                long solidBits = 0L;
                long fallingBits = 0L;
                long passableBits = 0L;
                long floorOkBits = 0L;

                int lastSecY = Integer.MIN_VALUE;
                LevelChunkSection curSec = null;
                boolean curSecOnlyAir = true;
                DataLayer curBlockLayer = null;
                DataLayer curSkyLayer = null;

                // Bottom-to-top pass: direct chunk-section reads, cached state flags, section light layers.
                for (int ly = 0; ly < sizeY; ly++) {
                    int y = minY + ly;
                    int idx = (ly * sizeZ + lz) * sizeX + lx;
                    long bit = 1L << ly;
                    if (y < worldMinY || y > worldMaxY) {
                        indices[idx] = internPalette(palette, paletteIndex, y < worldMinY ? VOID_AIR_ID : AIR_ID);
                        colFlags[ly] = y < worldMinY ? SpatialSnapshot.FLAG_VOID_DROP : 0;
                        passableBits |= bit;
                        belowOpen++;
                        airCount++;
                        continue;
                    }

                    int secY = y >> 4;
                    int ly16 = y & 15;
                    if (secY != lastSecY) {
                        lastSecY = secY;
                        int sIdx = secY - minSectionY;
                        curSec = (chunkSections != null && sIdx >= 0 && sIdx < chunkSections.length)
                                ? chunkSections[sIdx] : null;
                        curSecOnlyAir = (curSec == null || curSec.hasOnlyAir());
                        if (includeLight) {
                            SectionPos sp = SectionPos.of(chunkX, secY, chunkZ);
                            curBlockLayer = blockLightListener != null ? blockLightListener.getDataLayerData(sp) : null;
                            curSkyLayer = skyLightListener != null ? skyLightListener.getDataLayerData(sp) : null;
                        }
                    }

                    if (curSecOnlyAir) {
                        indices[idx] = 0;
                        colFlags[ly] = belowOpen >= VOID_DROP_THRESHOLD ? SpatialSnapshot.FLAG_VOID_DROP : 0;
                        passableBits |= bit;
                        belowOpen++;
                        airCount++;
                    } else {
                        BlockState state = curSec.getBlockState(lx16, ly16, lz16);
                        if (state.isAir()) {
                            indices[idx] = 0;
                            colFlags[ly] = belowOpen >= VOID_DROP_THRESHOLD ? SpatialSnapshot.FLAG_VOID_DROP : 0;
                            passableBits |= bit;
                            belowOpen++;
                            airCount++;
                        } else {
                            CachedScanState cs = stateCache.get(state);
                            if (cs == null) {
                                CachedBlock cb = getCachedBlock(blockCache, state.getBlock());
                                int palIdx = internPalette(palette, paletteIndex, cb.id);
                                if (palIdx >= paletteWorkstation.length) {
                                    int newCap = Math.max(palIdx + 1, paletteWorkstation.length << 1);
                                    paletteWorkstation = Arrays.copyOf(paletteWorkstation, newCap);
                                    if (paletteCounts != null) {
                                        paletteCounts = Arrays.copyOf(paletteCounts, newCap);
                                    }
                                }
                                paletteWorkstation[palIdx] = cb.workstation;
                                cs = buildCachedScanState(state, cb, palIdx);
                                stateCache.put(state, cs);
                            }
                            indices[idx] = cs.paletteIdx;
                            if (paletteCounts != null) {
                                paletteCounts[cs.paletteIdx]++;
                            }

                            int bf = cs.staticFlags;
                            boolean solid = cs.solidRender;
                            VoxelShape nonSolidRenderShape = null;
                            if (!solid) {
                                pos.set(x, y, z);
                                nonSolidRenderShape = state.getCollisionShape(level, pos);
                                if (!nonSolidRenderShape.isEmpty()) {
                                    solid = true;
                                    bf |= SpatialSnapshot.FLAG_SOLID;
                                }
                            }
                            if (cs.hasBlockEntity) {
                                pos.set(x, y, z);
                                bf |= probeCapabilityFlags(level, pos, state);
                                if ((bf & (SpatialSnapshot.FLAG_CONTAINER | SpatialSnapshot.FLAG_MACHINE)) == 0
                                        && !cs.decorBe) {
                                    bf |= SpatialSnapshot.FLAG_MACHINE;
                                }
                            }

                            boolean water = (bf & SpatialSnapshot.FLAG_WATER) != 0;
                            boolean climb = (bf & SpatialSnapshot.FLAG_CLIMBABLE) != 0;
                            if (solid || water || climb) {
                                belowOpen = 0;
                            } else {
                                if (belowOpen >= VOID_DROP_THRESHOLD) {
                                    bf |= SpatialSnapshot.FLAG_VOID_DROP;
                                }
                                belowOpen++;
                            }
                            colFlags[ly] = bf;
                            if (solid) {
                                solidBits |= bit;
                            }
                            if (cs.falling) {
                                fallingBits |= bit;
                            }
                            if (!cs.hazard
                                    && (bf & (SpatialSnapshot.FLAG_LAVA | SpatialSnapshot.FLAG_FIRE | SpatialSnapshot.FLAG_WATER)) == 0
                                    && (cs.openDoorLike || !solid)) {
                                passableBits |= bit;
                            }
                            if (!cs.hazard && (bf & (SpatialSnapshot.FLAG_LAVA | SpatialSnapshot.FLAG_FIRE)) == 0) {
                                if (cs.scaffolding || cs.solidRender) {
                                    floorOkBits |= bit;
                                } else if (solid && nonSolidRenderShape != null) {
                                    double shapeMaxY = nonSolidRenderShape.max(Direction.Axis.Y);
                                    if (shapeMaxY >= 0.5 && shapeMaxY <= 1.05) {
                                        floorOkBits |= bit;
                                    }
                                }
                            }
                        }
                    }

                    if (includeLight) {
                        int bl;
                        int sl;
                        if (curBlockLayer != null) {
                            bl = curBlockLayer.get(lx16, ly16, lz16);
                        } else {
                            pos.set(x, y, z);
                            bl = level.getBrightness(LightLayer.BLOCK, pos);
                        }
                        if (curSkyLayer != null) {
                            sl = curSkyLayer.get(lx16, ly16, lz16);
                        } else {
                            pos.set(x, y, z);
                            sl = level.getBrightness(LightLayer.SKY, pos);
                        }
                        blockLight[idx] = (byte) bl;
                        skyLight[idx] = (byte) sl;
                        sumBlockLight += bl;
                        litSamples++;
                        if (bl < minBL) minBL = bl;
                        if (bl > maxBL) maxBL = bl;
                        if (sl < minSL) minSL = sl;
                        if (sl > maxSL) maxSL = sl;
                        if (bl == 0 && (passableBits & bit) != 0L) darkCount++;
                    }
                }

                // Top-to-bottom pass: falling-overhead propagation using primitive bitsets.
                if (fallingDist < NO_FALLING || fallingBits != 0L) {
                    for (int ly = sizeY - 1; ly >= 0; ly--) {
                        long bit = 1L << ly;
                        if (fallingDist <= FALLING_OVERHEAD_RANGE) {
                            colFlags[ly] |= SpatialSnapshot.FLAG_FALLING_OVERHEAD;
                        }
                        if ((fallingBits & bit) != 0L) {
                            fallingDist = 1;
                        } else if ((solidBits & bit) != 0L) {
                            fallingDist = NO_FALLING;
                        } else if (fallingDist < NO_FALLING) {
                            fallingDist++;
                        }
                    }
                }

                // Final pass: walkability bitset check, store flags, update summaries & POIs.
                long headOkBits = (passableBits >>> 1) | (headAboveOk ? (1L << (sizeY - 1)) : 0L);
                long floorSupportBits = (floorOkBits << 1) | (floorBelowOk ? 1L : 0L);
                long walkableBits = passableBits & headOkBits & floorSupportBits;

                int colBaseIdx = lz * sizeX + lx;
                int yStride = sizeZ * sizeX;
                for (int ly = 0, idx = colBaseIdx; ly < sizeY; ly++, idx += yStride) {
                    int f = colFlags[ly];
                    if ((walkableBits & (1L << ly)) != 0L) {
                        f |= SpatialSnapshot.FLAG_WALKABLE;
                    }
                    flags[idx] = f;

                    if (f != 0) {
                        tallyFlags(flagTotals, f);
                        int y = minY + ly;
                        int dy = y - cy;
                        if ((f & SpatialSnapshot.FLAG_LAVA) != 0) {
                            lavaHaz.record(x, y, z, dx, dy, dz);
                        }
                        if ((f & SpatialSnapshot.FLAG_FIRE) != 0) {
                            fireHaz.record(x, y, z, dx, dy, dz);
                        }
                        if ((f & SpatialSnapshot.FLAG_VOID_DROP) != 0) {
                            voidHaz.record(x, y, z, dx, dy, dz);
                        }
                        if ((f & SpatialSnapshot.FLAG_FALLING_OVERHEAD) != 0) {
                            fallHaz.record(x, y, z, dx, dy, dz);
                        }
                    }

                    if (pois != null) {
                        int palIdx = indices[idx];
                        if (palIdx != 0) {
                            boolean isWs = palIdx < paletteWorkstation.length && paletteWorkstation[palIdx];
                            if (isWs || (f & PoiCollector.POI_FLAG_MASK) != 0) {
                                int y = minY + ly;
                                int dy = y - cy;
                                String id = palette.get(palIdx);
                                double distSq = (double) dx * dx + (double) dy * dy + (double) dz * dz;
                                int bl = includeLight ? (blockLight[idx] & 0xFF) : 0;
                                int sl = includeLight ? (skyLight[idx] & 0xFF) : 0;
                                pois.consider(id, isWs, x, y, z, distSq, f, bl, sl);
                            }
                        }
                    }
                }
            }
        }

        List<String> hazards = new ArrayList<>(4);
        lavaHaz.appendSummary(hazards);
        fireHaz.appendSummary(hazards);
        voidHaz.appendSummary(hazards);
        fallHaz.appendSummary(hazards);

        SpatialSnapshot snapshot = new SpatialSnapshot(
                cx, cy, cz, crx, cry, crz,
                palette, indices, flags, blockLight, skyLight, hazards);
        return new ScanResult(
                snapshot, sizeX, sizeY, sizeZ, voxelCount, airCount, unloadedCount,
                flagTotals, paletteCounts, pois,
                litSamples, sumBlockLight, litSamples > 0 ? minBL : 0, maxBL,
                litSamples > 0 ? minSL : 0, maxSL, darkCount);
    }

    private static BlockState blockStateFromSections(
            LevelChunkSection[] sections, int minSectionY, int lx16, int y, int lz16) {
        if (sections == null) {
            return Blocks.AIR.defaultBlockState();
        }
        int sIdx = (y >> 4) - minSectionY;
        if (sIdx < 0 || sIdx >= sections.length) {
            return Blocks.AIR.defaultBlockState();
        }
        LevelChunkSection sec = sections[sIdx];
        if (sec == null || sec.hasOnlyAir()) {
            return Blocks.AIR.defaultBlockState();
        }
        return sec.getBlockState(lx16, y & 15, lz16);
    }

    private static CachedScanState buildCachedScanState(BlockState state, CachedBlock cb, int palIdx) {
        Block block = state.getBlock();
        FluidState fluid = state.getFluidState();
        int flags = cb.intrinsicFlags;
        boolean solidRender = state.isSolidRender();
        if (solidRender) {
            flags |= SpatialSnapshot.FLAG_SOLID;
        }
        if (block instanceof LadderBlock || block instanceof VineBlock
                || block instanceof ScaffoldingBlock || state.is(BlockTags.CLIMBABLE)) {
            flags |= SpatialSnapshot.FLAG_CLIMBABLE;
        }
        if (state.is(Blocks.WATER) || (!fluid.isEmpty() && fluid.is(FluidTags.WATER))) {
            flags |= SpatialSnapshot.FLAG_WATER;
        }
        if (state.is(Blocks.LAVA) || (!fluid.isEmpty() && fluid.is(FluidTags.LAVA))) {
            flags |= SpatialSnapshot.FLAG_LAVA;
        }
        if (block instanceof BaseFireBlock || state.is(Blocks.FIRE) || state.is(Blocks.SOUL_FIRE)
                || state.is(BlockTags.FIRE)
                || (block instanceof CampfireBlock && CampfireBlock.isLitCampfire(state))) {
            flags |= SpatialSnapshot.FLAG_FIRE;
        }
        if (state.is(BlockTags.ORES) || state.is(McTags.COMMON_ORES)) {
            flags |= SpatialSnapshot.FLAG_ORE;
        }
        if (block instanceof CropBlock || state.is(BlockTags.CROPS)) {
            flags |= SpatialSnapshot.FLAG_CROP;
        }
        if (block instanceof DoorBlock || block instanceof TrapDoorBlock || block instanceof FenceGateBlock
                || state.is(BlockTags.DOORS) || state.is(BlockTags.TRAPDOORS) || state.is(BlockTags.FENCE_GATES)) {
            flags |= SpatialSnapshot.FLAG_DOOR;
        }
        if (block instanceof ChestBlock || block instanceof BarrelBlock || block instanceof ShulkerBoxBlock
                || block instanceof HopperBlock || block instanceof EnderChestBlock
                || block instanceof DispenserBlock || block instanceof DropperBlock
                || state.is(McTags.COMMON_CHESTS) || state.is(McTags.COMMON_BARRELS)) {
            flags |= SpatialSnapshot.FLAG_CONTAINER;
        }
        if (block instanceof AbstractFurnaceBlock) {
            flags |= SpatialSnapshot.FLAG_MACHINE;
        }
        return new CachedScanState(
                palIdx,
                flags,
                solidRender,
                isFallingState(state),
                isHazardState(state),
                block instanceof ScaffoldingBlock,
                isOpenDoorLike(state),
                state.hasBlockEntity(),
                cb.decorBe
        );
    }

    private static boolean isPassableInChunk(
            Level level, LevelChunkSection[] sections, int minSectionY,
            BlockPos pos, Map<Block, CachedBlock> blockCache) {
        BlockState state = blockStateFromSections(sections, minSectionY, pos.getX() & 15, pos.getY(), pos.getZ() & 15);
        if (state.isAir()) {
            return true;
        }
        FluidState fluid = state.getFluidState();
        if (!fluid.isEmpty() && (fluid.is(FluidTags.LAVA) || fluid.is(FluidTags.WATER))) {
            return false;
        }
        int base = getCachedBlock(blockCache, state.getBlock()).intrinsicFlags;
        boolean solid = isSolidState(level, pos, state);
        return isPassableState(level, pos, state, solid, base);
    }

    private static boolean isFloorSupportFromState(
            Level level, BlockPos pos, BlockState state, Map<Block, CachedBlock> blockCache) {
        if (state.isAir()) {
            return false;
        }
        boolean solid = isSolidState(level, pos, state);
        FluidState fluid = state.getFluidState();
        if (!fluid.isEmpty()) {
            if (fluid.is(FluidTags.LAVA)) {
                return false;
            }
            if (fluid.is(FluidTags.WATER) && !solid) {
                return false;
            }
        }
        int base = getCachedBlock(blockCache, state.getBlock()).intrinsicFlags;
        return isFloorSupportState(level, pos, state, solid, base);
    }

    private static boolean hasFallingAboveInChunk(
            Level level, LevelChunkSection[] sections, int minSectionY,
            int x, int baseY, int z, int worldMaxY, BlockPos.MutableBlockPos probe) {
        int lx16 = x & 15;
        int lz16 = z & 15;
        for (int d = 1; d <= FALLING_OVERHEAD_RANGE; d++) {
            int py = baseY + d;
            if (py > worldMaxY) {
                return false;
            }
            BlockState above = blockStateFromSections(sections, minSectionY, lx16, py, lz16);
            if (above.isAir()) {
                continue;
            }
            if (isFallingState(above)) {
                return true;
            }
            probe.set(x, py, z);
            if (isSolidState(level, probe, above)) {
                return false;
            }
        }
        return false;
    }

    private static int computeBaseFlags(
            Level level, BlockPos pos, BlockState state, String id, int intrinsicFlags, boolean checkCaps) {
        if (state.isAir()) {
            return 0;
        }
        int flags = intrinsicFlags;
        Block block = state.getBlock();
        FluidState fluid = state.getFluidState();

        if (isSolidState(level, pos, state)) {
            flags |= SpatialSnapshot.FLAG_SOLID;
        }
        if (block instanceof LadderBlock || block instanceof VineBlock
                || block instanceof ScaffoldingBlock || state.is(BlockTags.CLIMBABLE)) {
            flags |= SpatialSnapshot.FLAG_CLIMBABLE;
        }
        if (state.is(Blocks.WATER) || (!fluid.isEmpty() && fluid.is(FluidTags.WATER))) {
            flags |= SpatialSnapshot.FLAG_WATER;
        }
        if (state.is(Blocks.LAVA) || (!fluid.isEmpty() && fluid.is(FluidTags.LAVA))) {
            flags |= SpatialSnapshot.FLAG_LAVA;
        }
        if (block instanceof BaseFireBlock || state.is(Blocks.FIRE) || state.is(Blocks.SOUL_FIRE)
                || state.is(BlockTags.FIRE)
                || (block instanceof CampfireBlock && CampfireBlock.isLitCampfire(state))) {
            flags |= SpatialSnapshot.FLAG_FIRE;
        }
        if (state.is(BlockTags.ORES) || state.is(McTags.COMMON_ORES)) {
            flags |= SpatialSnapshot.FLAG_ORE;
        }
        if (block instanceof CropBlock || state.is(BlockTags.CROPS)) {
            flags |= SpatialSnapshot.FLAG_CROP;
        }
        if (block instanceof DoorBlock || block instanceof TrapDoorBlock || block instanceof FenceGateBlock
                || state.is(BlockTags.DOORS) || state.is(BlockTags.TRAPDOORS) || state.is(BlockTags.FENCE_GATES)) {
            flags |= SpatialSnapshot.FLAG_DOOR;
        }
        if (block instanceof ChestBlock || block instanceof BarrelBlock || block instanceof ShulkerBoxBlock
                || block instanceof HopperBlock || block instanceof EnderChestBlock
                || block instanceof DispenserBlock || block instanceof DropperBlock
                || state.is(McTags.COMMON_CHESTS) || state.is(McTags.COMMON_BARRELS)) {
            flags |= SpatialSnapshot.FLAG_CONTAINER;
        }
        if (block instanceof AbstractFurnaceBlock) {
            flags |= SpatialSnapshot.FLAG_MACHINE;
        }
        if (state.hasBlockEntity()) {
            if (checkCaps) {
                flags |= probeCapabilityFlags(level, pos, state);
            }
            if ((flags & (SpatialSnapshot.FLAG_CONTAINER | SpatialSnapshot.FLAG_MACHINE)) == 0
                    && !isDecorBlockEntityId(id)) {
                flags |= SpatialSnapshot.FLAG_MACHINE;
            }
        }
        return flags;
    }

    private static int probeCapabilityFlags(Level level, BlockPos pos, BlockState state) {
        int extra = 0;
        try {
            BlockEntity be = level.getBlockEntity(pos);
            if (level.getCapability(Capabilities.Item.BLOCK, pos, state, be, null) != null
                    || level.getCapability(Capabilities.Item.BLOCK, pos, state, be, Direction.UP) != null) {
                extra |= SpatialSnapshot.FLAG_CONTAINER;
            }
            if (level.getCapability(Capabilities.Energy.BLOCK, pos, state, be, null) != null
                    || level.getCapability(Capabilities.Energy.BLOCK, pos, state, be, Direction.UP) != null
                    || level.getCapability(Capabilities.Fluid.BLOCK, pos, state, be, null) != null
                    || level.getCapability(Capabilities.Fluid.BLOCK, pos, state, be, Direction.UP) != null) {
                extra |= SpatialSnapshot.FLAG_MACHINE;
            }
        } catch (Throwable ignored) {
            // Modded block entities occasionally throw when probed client-side.
        }
        return extra;
    }

    private static CapPresence probeCapabilitiesAllSides(Level level, BlockPos pos, BlockState state, BlockEntity be) {
        boolean item = false;
        boolean fluid = false;
        boolean energy = false;
        for (Direction side : ALL_PROBE_SIDES) {
            if (item && fluid && energy) {
                break;
            }
            try {
                if (!item && level.getCapability(Capabilities.Item.BLOCK, pos, state, be, side) != null) {
                    item = true;
                }
                if (!fluid && level.getCapability(Capabilities.Fluid.BLOCK, pos, state, be, side) != null) {
                    fluid = true;
                }
                if (!energy && level.getCapability(Capabilities.Energy.BLOCK, pos, state, be, side) != null) {
                    energy = true;
                }
            } catch (Throwable ignored) {
                // Keep scanning other capabilities/sides safely.
            }
        }
        return new CapPresence(item, fluid, energy);
    }

    private static boolean isSolidState(Level level, BlockPos pos, BlockState state) {
        if (state.isAir()) {
            return false;
        }
        if (state.isSolidRender()) {
            return true;
        }
        VoxelShape shape = state.getCollisionShape(level, pos);
        return !shape.isEmpty();
    }

    private static boolean isPassableAt(Level level, BlockPos pos) {
        if (!level.hasChunk(pos.getX() >> 4, pos.getZ() >> 4)) {
            return false;
        }
        BlockState state = level.getBlockState(pos);
        if (state.isAir()) {
            return true;
        }
        int base = classifyIntrinsicFlags(blockIdOf(state.getBlock()));
        FluidState fluid = state.getFluidState();
        if (!fluid.isEmpty() && (fluid.is(FluidTags.LAVA) || fluid.is(FluidTags.WATER))) {
            return false;
        }
        boolean solid = isSolidState(level, pos, state);
        return isPassableState(level, pos, state, solid, base);
    }

    private static boolean isPassableState(Level level, BlockPos pos, BlockState state, boolean solid, int flags) {
        if (state.isAir()) {
            return true;
        }
        if ((flags & (SpatialSnapshot.FLAG_LAVA | SpatialSnapshot.FLAG_FIRE | SpatialSnapshot.FLAG_WATER)) != 0) {
            return false;
        }
        if (isHazardState(state)) {
            return false;
        }
        if (isOpenDoorLike(state)) {
            return true;
        }
        return !solid;
    }

    private static boolean isFloorSupportAt(Level level, BlockPos pos) {
        if (!level.hasChunk(pos.getX() >> 4, pos.getZ() >> 4)) {
            return false;
        }
        BlockState state = level.getBlockState(pos);
        if (state.isAir()) {
            return false;
        }
        boolean solid = isSolidState(level, pos, state);
        int flags = classifyIntrinsicFlags(blockIdOf(state.getBlock()));
        FluidState fluid = state.getFluidState();
        if (!fluid.isEmpty()) {
            if (fluid.is(FluidTags.LAVA)) {
                return false;
            }
            if (fluid.is(FluidTags.WATER) && !solid) {
                return false;
            }
        }
        return isFloorSupportState(level, pos, state, solid, flags);
    }

    private static boolean isFloorSupportState(Level level, BlockPos pos, BlockState state, boolean solid, int flags) {
        if (state.isAir() || isHazardState(state)) {
            return false;
        }
        if ((flags & (SpatialSnapshot.FLAG_LAVA | SpatialSnapshot.FLAG_FIRE)) != 0) {
            return false;
        }
        if (state.getBlock() instanceof ScaffoldingBlock) {
            return true;
        }
        if (!solid) {
            return false;
        }
        if (state.isSolidRender()) {
            return true;
        }
        VoxelShape shape = state.getCollisionShape(level, pos);
        if (shape.isEmpty()) {
            return false;
        }
        double maxY = shape.max(Direction.Axis.Y);
        return maxY >= 0.5 && maxY <= 1.05;
    }

    private static boolean isSupportForDrop(Level level, BlockPos pos, BlockState state) {
        if (state.isAir()) {
            return false;
        }
        Block block = state.getBlock();
        if (block instanceof LadderBlock || block instanceof VineBlock
                || block instanceof ScaffoldingBlock || state.is(BlockTags.CLIMBABLE)) {
            return true;
        }
        FluidState fluid = state.getFluidState();
        if (state.is(Blocks.WATER) || (!fluid.isEmpty() && fluid.is(FluidTags.WATER))) {
            return true;
        }
        return isSolidState(level, pos, state);
    }

    private static boolean hasFallingAbove(
            Level level, int x, int baseY, int z, int worldMaxY, BlockPos.MutableBlockPos probe) {
        for (int d = 1; d <= FALLING_OVERHEAD_RANGE; d++) {
            int py = baseY + d;
            if (py > worldMaxY) {
                return false;
            }
            probe.set(x, py, z);
            BlockState above = level.getBlockState(probe);
            if (isFallingState(above)) {
                return true;
            }
            if (isSolidState(level, probe, above)) {
                return false;
            }
        }
        return false;
    }

    private static boolean isOpenDoorLike(BlockState state) {
        Block block = state.getBlock();
        if (block instanceof DoorBlock || block instanceof FenceGateBlock) {
            return state.hasProperty(BlockStateProperties.OPEN)
                    && Boolean.TRUE.equals(state.getValue(BlockStateProperties.OPEN));
        }
        return false;
    }

    private static boolean isSupportedCategory(String cat) {
        return switch (cat) {
            case "ore", "ores", "machine", "machines", "container", "containers",
                 "workstation", "workstations", "lava", "water", "fire",
                 "crop", "crops", "door", "doors", "climbable", "climbables",
                 "falling", "hazard", "hazards", "walkable" -> true;
            default -> false;
        };
    }

    private static boolean matchesCategory(String cat, BlockState state, CachedBlock cached, int flags) {
        return switch (cat) {
            case "ore", "ores" -> (flags & SpatialSnapshot.FLAG_ORE) != 0 || state.is(BlockTags.ORES) || state.is(McTags.COMMON_ORES);
            case "machine", "machines" -> (flags & SpatialSnapshot.FLAG_MACHINE) != 0 || state.getBlock() instanceof AbstractFurnaceBlock;
            case "container", "containers" -> (flags & SpatialSnapshot.FLAG_CONTAINER) != 0
                    || state.getBlock() instanceof ChestBlock || state.getBlock() instanceof BarrelBlock
                    || state.getBlock() instanceof ShulkerBoxBlock || state.getBlock() instanceof HopperBlock
                    || state.getBlock() instanceof EnderChestBlock || state.getBlock() instanceof DispenserBlock
                    || state.getBlock() instanceof DropperBlock
                    || state.is(McTags.COMMON_CHESTS) || state.is(McTags.COMMON_BARRELS);
            case "workstation", "workstations" -> cached.workstation;
            case "lava" -> (flags & SpatialSnapshot.FLAG_LAVA) != 0 || state.is(Blocks.LAVA)
                    || (!state.getFluidState().isEmpty() && state.getFluidState().is(FluidTags.LAVA));
            case "water" -> (flags & SpatialSnapshot.FLAG_WATER) != 0 || state.is(Blocks.WATER)
                    || (!state.getFluidState().isEmpty() && state.getFluidState().is(FluidTags.WATER));
            case "fire" -> (flags & SpatialSnapshot.FLAG_FIRE) != 0 || state.getBlock() instanceof BaseFireBlock
                    || state.is(BlockTags.FIRE)
                    || (state.getBlock() instanceof CampfireBlock && CampfireBlock.isLitCampfire(state));
            case "crop", "crops" -> (flags & SpatialSnapshot.FLAG_CROP) != 0
                    || state.getBlock() instanceof CropBlock || state.is(BlockTags.CROPS);
            case "door", "doors" -> (flags & SpatialSnapshot.FLAG_DOOR) != 0
                    || state.getBlock() instanceof DoorBlock || state.getBlock() instanceof TrapDoorBlock
                    || state.getBlock() instanceof FenceGateBlock
                    || state.is(BlockTags.DOORS) || state.is(BlockTags.TRAPDOORS) || state.is(BlockTags.FENCE_GATES);
            case "climbable", "climbables" -> (flags & SpatialSnapshot.FLAG_CLIMBABLE) != 0
                    || state.getBlock() instanceof LadderBlock || state.getBlock() instanceof VineBlock
                    || state.getBlock() instanceof ScaffoldingBlock || state.is(BlockTags.CLIMBABLE);
            case "falling" -> isFallingState(state);
            case "hazard", "hazards" -> (flags & (SpatialSnapshot.FLAG_LAVA | SpatialSnapshot.FLAG_FIRE)) != 0
                    || isHazardState(state);
            default -> false;
        };
    }

    private static void tallyFlags(int[] totals, int f) {
        int m = f & ALL_FLAGS_MASK;
        while (m != 0) {
            totals[Integer.numberOfTrailingZeros(m)]++;
            m &= m - 1;
        }
    }

    private static boolean isDecorBlockEntityId(String id) {
        return (classifyBlockIdMeta(id) & META_DECOR_BE) != 0;
    }

    private static String blockIdOf(Block block) {
        Identifier id = BuiltInRegistries.BLOCK.getKey(block);
        return id != null ? id.toString() : AIR_ID;
    }

    private static String dimensionId(Level level) {
        return level.dimension() != null ? level.dimension().identifier().toString() : "unknown";
    }

    private static CachedBlock getCachedBlock(Map<Block, CachedBlock> cache, Block block) {
        CachedBlock cached = cache.get(block);
        if (cached != null) {
            return cached;
        }
        String id = blockIdOf(block);
        int meta = classifyBlockIdMeta(id);
        int intrinsic = meta & ALL_FLAGS_MASK;
        boolean decorBe = (meta & META_DECOR_BE) != 0;
        int beDefault = ((intrinsic & (SpatialSnapshot.FLAG_CONTAINER | SpatialSnapshot.FLAG_MACHINE)) == 0
                && !decorBe) ? SpatialSnapshot.FLAG_MACHINE : 0;
        cached = new CachedBlock(id, id.toLowerCase(Locale.ROOT), intrinsic, beDefault,
                (meta & META_WORKSTATION) != 0, decorBe);
        cache.put(block, cached);
        return cached;
    }

    private static int internPalette(List<String> palette, Map<String, Integer> paletteIndex, String id) {
        Integer existing = paletteIndex.get(id);
        if (existing != null) {
            return existing;
        }
        int idx = palette.size();
        palette.add(id);
        paletteIndex.put(id, idx);
        return idx;
    }

    private static int readRadius(JsonObject params, String shortKey, String longKey, int shared, int fallback, int max) {
        if (params != null && params.has(shortKey) && !params.get(shortKey).isJsonNull()) {
            return clampRadius(JsonUtil.getInt(params, shortKey, fallback), fallback, max);
        }
        if (params != null && params.has(longKey) && !params.get(longKey).isJsonNull()) {
            return clampRadius(JsonUtil.getInt(params, longKey, fallback), fallback, max);
        }
        if (shared >= 0) {
            return clampRadius(shared, fallback, max);
        }
        return fallback;
    }

    private static int[] resolveCenter(Minecraft mc, JsonObject params) {
        boolean hasExplicit = params != null && params.has("cx") && params.has("cy") && params.has("cz");
        if (hasExplicit) {
            return new int[]{
                    JsonUtil.getInt(params, "cx", 0),
                    JsonUtil.getInt(params, "cy", 0),
                    JsonUtil.getInt(params, "cz", 0)
            };
        }
        if (mc.player == null) {
            return null;
        }
        BlockPos feet = mc.player.blockPosition();
        return new int[]{
                JsonUtil.getInt(params, "cx", feet.getX()),
                JsonUtil.getInt(params, "cy", feet.getY()),
                JsonUtil.getInt(params, "cz", feet.getZ())
        };
    }

    private static JsonObject callOnClientThread(Supplier<JsonObject> supplier) {
        Minecraft mc;
        try {
            mc = Minecraft.getInstance();
        } catch (Throwable t) {
            return JsonUtil.err("CLIENT_UNAVAILABLE", "Minecraft client not available: " + t.getMessage());
        }
        if (mc == null) {
            return JsonUtil.err("CLIENT_UNAVAILABLE", "Minecraft instance is null");
        }
        if (mc.isSameThread()) {
            return supplier.get();
        }
        try {
            return mc.submit(supplier).get(MAIN_THREAD_TIMEOUT_MS, TimeUnit.MILLISECONDS);
        } catch (TimeoutException e) {
            return JsonUtil.err("TIMEOUT", "Timed out waiting for Minecraft client thread");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return JsonUtil.err("INTERRUPTED", "Interrupted waiting for Minecraft client thread");
        } catch (ExecutionException e) {
            Throwable cause = e.getCause() != null ? e.getCause() : e;
            return JsonUtil.err("INTERNAL_ERROR", "Spatial scan failed: " + cause.getMessage());
        }
    }

    private static double round2(double value) {
        if (!Double.isFinite(value)) {
            return 0.0;
        }
        return Math.rint(value * 100.0) / 100.0;
    }

    // -------------------------------------------------------------------------
    // Internal value & summary helpers
    // -------------------------------------------------------------------------

    private record CachedBlock(
            String id, String idLower, int intrinsicFlags, int beDefaultFlags, boolean workstation, boolean decorBe) {
    }

    private record CachedScanState(
            int paletteIdx,
            int staticFlags,
            boolean solidRender,
            boolean falling,
            boolean hazard,
            boolean scaffolding,
            boolean openDoorLike,
            boolean hasBlockEntity,
            boolean decorBe
    ) {
    }

    private record CapPresence(boolean item, boolean fluid, boolean energy) {
    }

    private record BlockMatch(String id, int x, int y, int z, double distSq, int flags, int blockLight, int skyLight) {
        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("id", id);
            o.addProperty("x", x);
            o.addProperty("y", y);
            o.addProperty("z", z);
            o.addProperty("distance", round2(Math.sqrt(distSq)));
            o.addProperty("flags", flags);
            o.addProperty("blockLight", blockLight);
            o.addProperty("skyLight", skyLight);
            return o;
        }
    }

    private static final class HazardTracker {
        private final String label;
        private int count;
        private double nearestDistSq = Double.MAX_VALUE;
        private int nx;
        private int ny;
        private int nz;

        HazardTracker(String label) {
            this.label = label;
        }

        void record(int x, int y, int z, int dx, int dy, int dz) {
            count++;
            double dSq = (double) dx * dx + (double) dy * dy + (double) dz * dz;
            if (dSq < nearestDistSq) {
                nearestDistSq = dSq;
                nx = x;
                ny = y;
                nz = z;
            }
        }

        void appendSummary(List<String> out) {
            if (count <= 0) {
                return;
            }
            out.add(String.format(Locale.ROOT, "%s: %d voxels (nearest %.1fm at %d,%d,%d)",
                    label, count, Math.sqrt(nearestDistSq), nx, ny, nz));
        }
    }

    private static final class PoiBucket {
        private final int max;
        private final PriorityQueue<BlockMatch> pq;

        PoiBucket(int max) {
            this.max = Math.max(1, max);
            this.pq = new PriorityQueue<>(this.max + 1, (a, b) -> Double.compare(b.distSq, a.distSq));
        }

        void add(String id, int x, int y, int z, double distSq, int flags, int bl, int sl) {
            if (pq.size() < max || distSq < pq.peek().distSq) {
                if (pq.size() >= max) {
                    pq.poll();
                }
                pq.add(new BlockMatch(id, x, y, z, distSq, flags, bl, sl));
            }
        }

        JsonArray toJsonArray() {
            List<BlockMatch> list = new ArrayList<>(pq);
            list.sort(Comparator.comparingDouble(m -> m.distSq));
            JsonArray arr = new JsonArray();
            for (BlockMatch m : list) {
                arr.add(m.toJson());
            }
            return arr;
        }
    }

    private static final class PoiCollector {
        static final int POI_FLAG_MASK = SpatialSnapshot.FLAG_ORE
                | SpatialSnapshot.FLAG_MACHINE
                | SpatialSnapshot.FLAG_CONTAINER
                | SpatialSnapshot.FLAG_DOOR
                | SpatialSnapshot.FLAG_CROP
                | SpatialSnapshot.FLAG_CLIMBABLE
                | SpatialSnapshot.FLAG_LAVA
                | SpatialSnapshot.FLAG_WATER
                | SpatialSnapshot.FLAG_FIRE;

        private final PoiBucket ores;
        private final PoiBucket machines;
        private final PoiBucket containers;
        private final PoiBucket workstations;
        private final PoiBucket doors;
        private final PoiBucket crops;
        private final PoiBucket climbables;
        private final PoiBucket lava;
        private final PoiBucket water;
        private final PoiBucket fire;

        PoiCollector(int limit) {
            ores = new PoiBucket(limit);
            machines = new PoiBucket(limit);
            containers = new PoiBucket(limit);
            workstations = new PoiBucket(limit);
            doors = new PoiBucket(limit);
            crops = new PoiBucket(limit);
            climbables = new PoiBucket(limit);
            lava = new PoiBucket(limit);
            water = new PoiBucket(limit);
            fire = new PoiBucket(limit);
        }

        void consider(String id, boolean workstation, int x, int y, int z, double distSq, int flags, int bl, int sl) {
            if ((flags & SpatialSnapshot.FLAG_ORE) != 0) ores.add(id, x, y, z, distSq, flags, bl, sl);
            if ((flags & SpatialSnapshot.FLAG_MACHINE) != 0) machines.add(id, x, y, z, distSq, flags, bl, sl);
            if ((flags & SpatialSnapshot.FLAG_CONTAINER) != 0) containers.add(id, x, y, z, distSq, flags, bl, sl);
            if (workstation) workstations.add(id, x, y, z, distSq, flags, bl, sl);
            if ((flags & SpatialSnapshot.FLAG_DOOR) != 0) doors.add(id, x, y, z, distSq, flags, bl, sl);
            if ((flags & SpatialSnapshot.FLAG_CROP) != 0) crops.add(id, x, y, z, distSq, flags, bl, sl);
            if ((flags & SpatialSnapshot.FLAG_CLIMBABLE) != 0) climbables.add(id, x, y, z, distSq, flags, bl, sl);
            if ((flags & SpatialSnapshot.FLAG_LAVA) != 0) lava.add(id, x, y, z, distSq, flags, bl, sl);
            if ((flags & SpatialSnapshot.FLAG_WATER) != 0) water.add(id, x, y, z, distSq, flags, bl, sl);
            if ((flags & SpatialSnapshot.FLAG_FIRE) != 0) fire.add(id, x, y, z, distSq, flags, bl, sl);
        }

        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.add("ores", ores.toJsonArray());
            o.add("machines", machines.toJsonArray());
            o.add("containers", containers.toJsonArray());
            o.add("workstations", workstations.toJsonArray());
            o.add("doors", doors.toJsonArray());
            o.add("crops", crops.toJsonArray());
            o.add("climbables", climbables.toJsonArray());
            o.add("lava", lava.toJsonArray());
            o.add("water", water.toJsonArray());
            o.add("fire", fire.toJsonArray());
            return o;
        }
    }

    private record ScanResult(
            SpatialSnapshot snapshot,
            int sizeX,
            int sizeY,
            int sizeZ,
            int voxelCount,
            int airCount,
            int unloadedCount,
            int[] flagTotals,
            int[] paletteCounts,
            PoiCollector pois,
            int litSamples,
            long sumBlockLight,
            int minBlockLight,
            int maxBlockLight,
            int minSkyLight,
            int maxSkyLight,
            int darkVoxelCount
    ) {
        JsonObject flagCountsJson() {
            JsonObject o = new JsonObject();
            o.addProperty("solid", flagTotals[0]);
            o.addProperty("walkable", flagTotals[1]);
            o.addProperty("climbable", flagTotals[2]);
            o.addProperty("water", flagTotals[3]);
            o.addProperty("lava", flagTotals[4]);
            o.addProperty("fire", flagTotals[5]);
            o.addProperty("voidDrop", flagTotals[6]);
            o.addProperty("fallingOverhead", flagTotals[7]);
            o.addProperty("machine", flagTotals[8]);
            o.addProperty("container", flagTotals[9]);
            o.addProperty("ore", flagTotals[10]);
            o.addProperty("crop", flagTotals[11]);
            o.addProperty("door", flagTotals[12]);
            return o;
        }

        JsonObject lightSummaryJson(boolean includeLight) {
            JsonObject o = new JsonObject();
            o.addProperty("included", includeLight);
            o.addProperty("minBlockLight", includeLight ? minBlockLight : 0);
            o.addProperty("maxBlockLight", includeLight ? maxBlockLight : 0);
            o.addProperty("avgBlockLight", (includeLight && litSamples > 0)
                    ? round2((double) sumBlockLight / litSamples) : 0.0);
            o.addProperty("darkVoxelCount", includeLight ? darkVoxelCount : 0);
            o.addProperty("minSkyLight", includeLight ? minSkyLight : 0);
            o.addProperty("maxSkyLight", includeLight ? maxSkyLight : 0);
            return o;
        }

        JsonObject poisJson() {
            return pois != null ? pois.toJson() : new JsonObject();
        }

        JsonArray topBlockCountsJson(int maxItems) {
            if (paletteCounts == null) {
                return new JsonArray(0);
            }
            List<String> pal = snapshot.palette();
            int palSize = Math.min(pal.size(), paletteCounts.length);
            int nonZero = 0;
            for (int i = 0; i < palSize; i++) {
                if (paletteCounts[i] > 0) {
                    nonZero++;
                }
            }
            int[] order = new int[nonZero];
            int p = 0;
            for (int i = 0; i < palSize; i++) {
                if (paletteCounts[i] > 0) {
                    order[p++] = i;
                }
            }
            // Partial selection/insertion sort for top maxItems descending by count.
            int n = Math.min(maxItems, nonZero);
            for (int i = 0; i < n; i++) {
                int bestIdx = i;
                int bestCount = paletteCounts[order[i]];
                for (int j = i + 1; j < nonZero; j++) {
                    int c = paletteCounts[order[j]];
                    if (c > bestCount) {
                        bestCount = c;
                        bestIdx = j;
                    }
                }
                if (bestIdx != i) {
                    int tmp = order[i];
                    order[i] = order[bestIdx];
                    order[bestIdx] = tmp;
                }
            }
            JsonArray arr = new JsonArray(n);
            for (int i = 0; i < n; i++) {
                int palIdx = order[i];
                JsonObject e = new JsonObject();
                e.addProperty("id", pal.get(palIdx));
                e.addProperty("count", paletteCounts[palIdx]);
                arr.add(e);
            }
            return arr;
        }
    }
}
