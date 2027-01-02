package com.oalgocraft.mind.autonomy;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.api.RpcHandler;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import com.oalgocraft.mind.core.TaskManager;
import it.unimi.dsi.fastutil.objects.Object2IntMap;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.NoSuchElementException;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.LongPredicate;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.MultiPlayerGameMode;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.tags.ItemTags;
import net.minecraft.util.Mth;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.enchantment.Enchantment;
import net.minecraft.world.item.enchantment.ItemEnchantments;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.FallingBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Ultra-safe autonomous mining {@link MindTask} ("scavare e non morire") for MC 26.4.
 *
 * <p>Features:
 * <ul>
 *   <li>Pre-break safety gate checking all 6 adjacent faces, 3 blocks overhead (lava/water/falling blocks),
 *       and 4 blocks underfoot (cave/void drop or open lava). Refuses lethal breaks unless {@code force=true}.</li>
 *   <li>Automatic fastest/correct tool selection across hotbar and main inventory
 *       (via {@link ContainerInput#SWAP}), respecting low-durability reserve thresholds.</li>
 *   <li>Modes: {@code SINGLE}, {@code VEIN} (flood-fill up to 64 matching blocks), {@code TUNNEL}
 *       ({@code 1x2} or {@code 3x3} with periodic torches), and {@code QUARRY} (top-down snake order).</li>
 *   <li>Genuine client mining via {@link MultiPlayerGameMode#startDestroyBlock} /
 *       {@link MultiPlayerGameMode#continueDestroyBlock}, aim lock, and swing animation.</li>
 *   <li>Unexpected lava/water breach auto-sealing using cobblestone/dirt/stone blocks.</li>
 *   <li>Nearby dropped item pickup sweep after breaking.</li>
 * </ul>
 */
public final class SafeMinerTask implements MindTask {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.miner");

    public static final String TASK_TYPE = "safe_mine";
    public static final int MAX_VEIN_BLOCKS = 64;
    public static final int MAX_QUARRY_BLOCKS = 4096;
    public static final int MAX_TUNNEL_LENGTH = 128;
    public static final int DEFAULT_OVERHEAD_CHECK = 3;
    public static final int DEFAULT_UNDERFOOT_CHECK = 4;
    public static final int DEFAULT_LOOKAHEAD_STEPS = 3;
    public static final int DEFAULT_MIN_DURABILITY_RESERVE = 10;
    public static final int DEFAULT_TORCH_INTERVAL = 8;
    public static final int DEFAULT_DARK_LIGHT_THRESHOLD = 7;
    public static final int CRITICAL_DARK_LIGHT_THRESHOLD = 4;
    public static final int DEFAULT_MAX_BLOCK_TICKS = 240;
    public static final int DEFAULT_APPROACH_TICKS = 60;
    public static final int DEFAULT_PICKUP_TICKS = 25;
    public static final int DEFAULT_MAX_TOTAL_TICKS = 36_000;
    private static final double DEFAULT_REACH_MARGIN = 0.25;
    private static final double ITEM_PICKUP_RADIUS = 4.5;
    private static final double ITEM_ARRIVAL_DIST_SQR = 1.1 * 1.1;

    /** Bitmask flags returned by {@link #evaluateSafetyMask} for zero-allocation hazard checks. */
    public static final int HAZARD_LAVA_ADJACENT   = 1 << 0;
    public static final int HAZARD_OVERHEAD_GRAVEL = 1 << 1;
    public static final int HAZARD_LAVA_ABOVE      = 1 << 2;
    public static final int HAZARD_VOID_BELOW      = 1 << 3;
    public static final int HAZARD_WATER_BREACH    = 1 << 4;
    public static final int HAZARD_LAVA_BELOW      = 1 << 5;
    public static final int HAZARD_FIRE_ADJACENT   = 1 << 6;
    public static final int HAZARD_UNBREAKABLE     = 1 << 7;
    public static final int HAZARD_OUT_OF_WORLD    = 1 << 8;

    private static final long[] EMPTY_LONG_ARRAY = new long[0];

    private static final int[] ADJ_DX = {1, -1, 0, 0, 0, 0};
    private static final int[] ADJ_DY = {0, 0, 1, -1, 0, 0};
    private static final int[] ADJ_DZ = {0, 0, 0, 0, 1, -1};

    /**
     * 26-neighbor offsets ordered face-adjacent (6), then edge-diagonal (12), then corner-diagonal (8)
     * so bounded vein BFS keeps the tightest Euclidean cluster around the seed.
     */
    private static final int[] DIAG_DX = {
            1, -1, 0, 0, 0, 0,
            1, 1, -1, -1, 1, 1, -1, -1, 0, 0, 0, 0,
            1, 1, 1, 1, -1, -1, -1, -1
    };
    private static final int[] DIAG_DY = {
            0, 0, 1, -1, 0, 0,
            1, -1, 1, -1, 0, 0, 0, 0, 1, 1, -1, -1,
            1, 1, -1, -1, 1, 1, -1, -1
    };
    private static final int[] DIAG_DZ = {
            0, 0, 0, 0, 1, -1,
            0, 0, 0, 0, 1, -1, 1, -1, 1, -1, 1, -1,
            1, -1, 1, -1, 1, -1, 1, -1
    };

    private static final Direction[] HORIZONTAL_DIRECTIONS = {
            Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST
    };

    private static final HazardReason[] PRIORITY_ORDER = {
            HazardReason.LAVA_ABOVE,
            HazardReason.LAVA_ADJACENT,
            HazardReason.LAVA_BELOW,
            HazardReason.OVERHEAD_GRAVEL,
            HazardReason.VOID_BELOW,
            HazardReason.WATER_BREACH,
            HazardReason.FIRE_ADJACENT,
            HazardReason.UNBREAKABLE,
            HazardReason.OUT_OF_WORLD
    };

    private static final HazardReport[] SAFE_REPORTS_BY_DROP = {
            new HazardReport(true, List.of(), "", 0, "Safe to break"),
            new HazardReport(true, List.of(), "", 1, "Safe to break"),
            new HazardReport(true, List.of(), "", 2, "Safe to break"),
            new HazardReport(true, List.of(), "", 3, "Safe to break")
    };

    private static final ThreadLocal<BlockPos.MutableBlockPos> SCRATCH_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);
    private static final ThreadLocal<VeinBfsScratch> VEIN_SCRATCH =
            ThreadLocal.withInitial(VeinBfsScratch::new);

    private static final AtomicLong ID_SEQ = new AtomicLong(1);

    private static final Direction[] ALL_DIRECTIONS = Direction.values();

    private static final Set<String> SEAL_ITEM_PRIORITY = Set.of(
            "minecraft:cobblestone",
            "minecraft:cobbled_deepslate",
            "minecraft:dirt",
            "minecraft:coarse_dirt",
            "minecraft:stone",
            "minecraft:deepslate",
            "minecraft:netherrack",
            "minecraft:blackstone",
            "minecraft:andesite",
            "minecraft:diorite",
            "minecraft:granite",
            "minecraft:tuff"
    );

    private static final List<String> SEAL_ITEM_ORDER = List.of(
            "minecraft:cobblestone",
            "minecraft:cobbled_deepslate",
            "minecraft:dirt",
            "minecraft:coarse_dirt",
            "minecraft:stone",
            "minecraft:deepslate",
            "minecraft:netherrack",
            "minecraft:blackstone",
            "minecraft:andesite",
            "minecraft:diorite",
            "minecraft:granite",
            "minecraft:tuff"
    );

    public enum Mode {
        SINGLE,
        VEIN,
        TUNNEL,
        QUARRY
    }

    public enum HazardReason {
        LAVA_ADJACENT,
        OVERHEAD_GRAVEL,
        LAVA_ABOVE,
        VOID_BELOW,
        WATER_BREACH,
        LAVA_BELOW,
        FIRE_ADJACENT,
        UNBREAKABLE,
        OUT_OF_WORLD
    }

    public enum ToolCategory {
        PICKAXE,
        SHOVEL,
        AXE,
        HOE,
        SHEARS,
        ANY
    }

    /** Enchantment selection strategy for smart tool choosing. */
    public enum ToolEnchantPreference {
        /** Fortune on fortune-benefiting ores, Silk Touch on fragile/silk blocks, conserve on bulk stone. */
        AUTO,
        /** Always prefer Fortune tools when eligible. */
        FORTUNE,
        /** Always prefer Silk Touch tools when eligible (e.g. collecting raw ore blocks / glass / ice). */
        SILK_TOUCH,
        /** Pure mining speed + durability without Fortune/Silk preference. */
        NONE
    }

    /** Pure-Java block lookup used by unit tests and offline safety evaluation. */
    @FunctionalInterface
    public interface BlockClassifier {
        /** Returns canonical block ID at {@code (x, y, z)}, e.g. {@code "minecraft:stone"}. */
        String blockIdAt(int x, int y, int z);
    }

    /**
     * Primitive circular ring queue for packed {@code long} block coordinates ({@link BlockPos#asLong}).
     * Zero boxing and zero per-element allocation; grows by doubling only if capacity is exceeded.
     */
    public static final class LongRingQueue {
        private long[] buffer;
        private int mask;
        private int head;
        private int tail;
        private int size;

        public LongRingQueue(int initialCapacity) {
            int cap = tableSizeFor(Math.max(16, initialCapacity));
            this.buffer = new long[cap];
            this.mask = cap - 1;
        }

        public void clear() {
            head = 0;
            tail = 0;
            size = 0;
        }

        public boolean isEmpty() {
            return size == 0;
        }

        public int size() {
            return size;
        }

        public int capacity() {
            return buffer.length;
        }

        public void push(long value) {
            if (size == buffer.length) {
                grow();
            }
            buffer[tail] = value;
            tail = (tail + 1) & mask;
            size++;
        }

        public long poll() {
            if (size == 0) {
                throw new NoSuchElementException("LongRingQueue is empty");
            }
            long value = buffer[head];
            head = (head + 1) & mask;
            size--;
            return value;
        }

        private void grow() {
            int oldCap = buffer.length;
            int newCap = oldCap << 1;
            if (newCap <= 0) {
                throw new IllegalStateException("LongRingQueue capacity overflow");
            }
            long[] next = new long[newCap];
            int rightLen = oldCap - head;
            System.arraycopy(buffer, head, next, 0, rightLen);
            if (head > 0) {
                System.arraycopy(buffer, 0, next, rightLen, head);
            }
            buffer = next;
            mask = newCap - 1;
            head = 0;
            tail = oldCap;
        }
    }

    /**
     * Generation-stamped open-addressing primitive {@code long} hash set for packed coordinates.
     * Supports O(1) {@link #clear()} with zero {@code Arrays.fill} and handles {@code 0L} natively.
     */
    public static final class PackedPosSet {
        private long[] keys;
        private int[] stamps;
        private int mask;
        private int maxLoad;
        private int size;
        private int generation;

        public PackedPosSet(int expectedElements) {
            int cap = tableSizeFor(Math.max(16, expectedElements * 2));
            this.keys = new long[cap];
            this.stamps = new int[cap];
            this.mask = cap - 1;
            this.maxLoad = cap >>> 1;
            this.size = 0;
            this.generation = 1;
        }

        public void clear() {
            size = 0;
            if (++generation == 0) {
                Arrays.fill(stamps, 0);
                generation = 1;
            }
        }

        public int size() {
            return size;
        }

        public boolean add(long key) {
            if (size >= maxLoad) {
                rehash(keys.length << 1);
            }
            int slot = mix64(key) & mask;
            int gen = generation;
            while (stamps[slot] == gen) {
                if (keys[slot] == key) {
                    return false;
                }
                slot = (slot + 1) & mask;
            }
            stamps[slot] = gen;
            keys[slot] = key;
            size++;
            return true;
        }

        public boolean contains(long key) {
            int slot = mix64(key) & mask;
            int gen = generation;
            while (stamps[slot] == gen) {
                if (keys[slot] == key) {
                    return true;
                }
                slot = (slot + 1) & mask;
            }
            return false;
        }

        private void rehash(int newCap) {
            if (newCap <= 0) {
                throw new IllegalStateException("PackedPosSet capacity overflow");
            }
            long[] oldKeys = keys;
            int[] oldStamps = stamps;
            int oldGen = generation;
            long[] newKeys = new long[newCap];
            int[] newStamps = new int[newCap];
            int newMask = newCap - 1;
            for (int i = 0; i < oldKeys.length; i++) {
                if (oldStamps[i] == oldGen) {
                    long k = oldKeys[i];
                    int slot = mix64(k) & newMask;
                    while (newStamps[slot] != 0) {
                        slot = (slot + 1) & newMask;
                    }
                    newStamps[slot] = 1;
                    newKeys[slot] = k;
                }
            }
            this.keys = newKeys;
            this.stamps = newStamps;
            this.mask = newMask;
            this.maxLoad = newCap >>> 1;
            this.generation = 1;
        }

        private static int mix64(long x) {
            x ^= (x >>> 33);
            x *= 0xff51afd7ed558ccdL;
            x ^= (x >>> 33);
            return (int) x;
        }
    }

    /** Reusable zero-GC scratch workspace for packed-long vein BFS. */
    private static final class VeinBfsScratch {
        final LongRingQueue queue = new LongRingQueue(128);
        final PackedPosSet visited = new PackedPosSet(256);
        final PackedPosSet membership = new PackedPosSet(128);
        final BlockPos.MutableBlockPos cursorPos = new BlockPos.MutableBlockPos();
        long[] results = new long[MAX_VEIN_BLOCKS];
        long[] distSqr = new long[MAX_VEIN_BLOCKS];
        int count = 0;
        boolean inUse = false;

        void reset() {
            queue.clear();
            visited.clear();
            count = 0;
        }

        void appendResult(long packed, long d2) {
            if (count == results.length) {
                int nextLen = results.length << 1;
                results = Arrays.copyOf(results, nextLen);
                distSqr = Arrays.copyOf(distSqr, nextLen);
            }
            results[count] = packed;
            distSqr[count] = d2;
            count++;
        }
    }

    private static int tableSizeFor(int cap) {
        int n = Integer.highestOneBit(Math.max(1, cap - 1)) << 1;
        return n > 0 ? n : (1 << 30);
    }

    /** Instant lookahead scan result along a tunnel or mining corridor. */
    public record LookaheadReport(
            boolean clear,
            int hazardStep,
            int hazardX,
            int hazardY,
            int hazardZ,
            HazardReport hazard
    ) {
        public static final LookaheadReport CLEAR =
                new LookaheadReport(true, 0, 0, 0, 0, SAFE_REPORTS_BY_DROP[0]);

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("clear", clear);
            o.addProperty("hazardStep", hazardStep);
            if (!clear && hazard != null) {
                o.addProperty("x", hazardX);
                o.addProperty("y", hazardY);
                o.addProperty("z", hazardZ);
                o.add("hazard", hazard.toJson());
            }
            return o;
        }
    }

    /** Structured pre-break safety evaluation result. */
    public record HazardReport(
            boolean safe,
            List<HazardReason> reasons,
            String primaryReason,
            int dropDepth,
            String detail
    ) {
        public HazardReport {
            reasons = reasons == null ? List.of() : List.copyOf(reasons);
            primaryReason = primaryReason == null ? "" : primaryReason;
            detail = detail == null ? "" : detail;
        }

        public static HazardReport safeReport() {
            return SAFE_REPORTS_BY_DROP[0];
        }

        public boolean hasReason(HazardReason reason) {
            return reason != null && reasons.contains(reason);
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("safe", safe);
            o.addProperty("primaryReason", primaryReason);
            o.addProperty("dropDepth", dropDepth);
            o.addProperty("detail", detail);
            JsonArray arr = new JsonArray();
            for (HazardReason r : reasons) {
                arr.add(r.name());
            }
            o.add("reasons", arr);
            return o;
        }
    }

    /** Immutable configuration for a {@link SafeMinerTask}. */
    public record Options(
            boolean force,
            boolean allowWater,
            boolean autoSeal,
            boolean collectDrops,
            boolean diagonalVein,
            boolean placeTorches,
            boolean threeByThree,
            int maxVeinBlocks,
            int tunnelLength,
            int torchInterval,
            int minDurabilityReserve,
            int maxBlockTicks,
            Direction tunnelDirection
    ) {
        public static Options defaults() {
            return new Options(
                    false,
                    false,
                    true,
                    true,
                    true,
                    true,
                    false,
                    MAX_VEIN_BLOCKS,
                    10,
                    DEFAULT_TORCH_INTERVAL,
                    DEFAULT_MIN_DURABILITY_RESERVE,
                    DEFAULT_MAX_BLOCK_TICKS,
                    Direction.NORTH
            );
        }
    }

    private enum Phase {
        INIT,
        MINING,
        WAIT_TOOL_SWAP,
        COLLECT_DROPS
    }

    private final String id;
    private final Mode mode;
    private final MindContext context;
    private final Options options;
    private final ToolEnchantPreference enchantPreference;
    private final BlockPos originPos;
    private final BlockPos cornerB;
    private long[] targetPacked = EMPTY_LONG_ARRAY;
    private int targetCount = 0;
    private final PackedPosSet torchAnchorsPacked = new PackedPosSet(32);
    private final BlockPos.MutableBlockPos tickCursorPos = new BlockPos.MutableBlockPos();
    private final Object stateLock = new Object();

    private final List<JsonObject> refusedBlocks = new ArrayList<>();
    private final List<JsonObject> skippedBlocks = new ArrayList<>();
    private final List<JsonObject> breachesSealed = new ArrayList<>();

    private volatile Status status = Status.PENDING;
    private volatile String errorMessage = "";
    private volatile boolean cancelRequested = false;
    private volatile int totalPlanned = 0;
    private volatile int cursor = 0;
    private volatile int blocksBroken = 0;
    private volatile int sealsPlaced = 0;
    private volatile int torchesPlaced = 0;
    private volatile int totalTicks = 0;
    private volatile int maxTotalTicks = DEFAULT_MAX_TOTAL_TICKS;

    private Phase phase = Phase.INIT;
    private BlockPos activeTarget = null;
    private Block activeOriginalBlock = null;
    private Direction activeFace = Direction.UP;
    private boolean destroyStarted = false;
    private volatile SavedDestroyState shieldedDestroy = null;
    private int activeBlockTicks = 0;
    private int approachTicks = 0;
    private int pickupTicks = 0;
    private int waitTicks = 0;
    private BlockPos lastPickupOrigin = null;
    private BlockPos lastStandingCheckPos = null;
    private int movementStuckTicks = 0;
    private int lastToolSwapHotbarSlot = -1;
    private int lastChosenToolSlot = -1;
    private Item lastChosenToolItem = null;
    private String lastToolName = "";
    private boolean movingVirtual = false;
    private Direction tunnelHeading = Direction.NORTH;
    private int tunnelFloorY = Integer.MIN_VALUE;
    private long lastTorchPosPacked = Long.MIN_VALUE;
    private long lastLookaheadWarnedPacked = Long.MIN_VALUE;
    private volatile LookaheadReport lastLookahead = LookaheadReport.CLEAR;

    public SafeMinerTask(
            String id,
            Mode mode,
            BlockPos originPos,
            BlockPos cornerB,
            Options options,
            MindContext context
    ) {
        this(id, mode, originPos, cornerB, options, ToolEnchantPreference.AUTO, context);
    }

    public SafeMinerTask(
            String id,
            Mode mode,
            BlockPos originPos,
            BlockPos cornerB,
            Options options,
            ToolEnchantPreference enchantPreference,
            MindContext context
    ) {
        this.id = (id == null || id.isBlank()) ? nextId(mode != null ? mode : Mode.SINGLE) : id;
        this.mode = mode != null ? mode : Mode.SINGLE;
        this.originPos = originPos != null ? originPos.immutable() : null;
        this.cornerB = cornerB != null ? cornerB.immutable() : null;
        this.options = options != null ? options : Options.defaults();
        this.enchantPreference = enchantPreference != null ? enchantPreference : ToolEnchantPreference.AUTO;
        this.context = context != null ? context : MindContext.get();
    }

    public static SafeMinerTask single(BlockPos pos, Options options, MindContext ctx) {
        return new SafeMinerTask(nextId(Mode.SINGLE), Mode.SINGLE, pos, null, options, ctx);
    }

    public static SafeMinerTask vein(BlockPos seedPos, Options options, MindContext ctx) {
        return new SafeMinerTask(nextId(Mode.VEIN), Mode.VEIN, seedPos, null, options, ctx);
    }

    public static SafeMinerTask tunnel(BlockPos startFeet, Options options, MindContext ctx) {
        return new SafeMinerTask(nextId(Mode.TUNNEL), Mode.TUNNEL, startFeet, null, options, ctx);
    }

    public static SafeMinerTask quarry(BlockPos cornerA, BlockPos cornerB, Options options, MindContext ctx) {
        return new SafeMinerTask(nextId(Mode.QUARRY), Mode.QUARRY, cornerA, cornerB, options, ctx);
    }

    private static String nextId(Mode mode) {
        return "mine-" + mode.name().toLowerCase(Locale.ROOT) + "-" + ID_SEQ.getAndIncrement();
    }

    // =========================================================================
    // RPC Registration
    // =========================================================================

    /** Registers all {@code mine.*} RPCs into the global {@link MindContext}. */
    public static void register() {
        register(MindContext.get());
    }

    /** Registers all {@code mine.*} RPCs into the given {@link MindContext}. */
    public static void register(MindContext ctx) {
        if (ctx == null) {
            return;
        }
        ctx.registerRpc("mine.block", params -> rpcStartMine(ctx, Mode.SINGLE, params));
        ctx.registerRpc("mine.vein", params -> rpcStartMine(ctx, Mode.VEIN, params));
        ctx.registerRpc("mine.tunnel", params -> rpcStartMine(ctx, Mode.TUNNEL, params));
        ctx.registerRpc("mine.quarry", params -> rpcStartMine(ctx, Mode.QUARRY, params));
        ctx.registerRpc("mine.check_safety", params -> rpcCheckSafety(ctx, params));
        ctx.registerRpc("mine.stop", params -> rpcStop(ctx));
    }

    private static JsonObject rpcStartMine(MindContext ctx, Mode mode, JsonObject params) {
        Optional<TaskManager> tmOpt = ctx.findService(TaskManager.class);
        if (tmOpt.isEmpty()) {
            return JsonUtil.err("NO_TASK_MANAGER", "TaskManager service is not registered");
        }
        boolean replace = JsonUtil.getBool(params, "replaceSameType", true);
        Options opts = parseOptions(params, mode);
        ToolEnchantPreference enchantPref = parseEnchantPreference(params);

        SafeMinerTask task;
        switch (mode) {
            case SINGLE -> {
                if (!hasCoords(params, "x", "y", "z")) {
                    return JsonUtil.err("INVALID_PARAMS", "mine.block requires integer x, y, z");
                }
                BlockPos pos = new BlockPos(
                        JsonUtil.getInt(params, "x", 0),
                        JsonUtil.getInt(params, "y", 0),
                        JsonUtil.getInt(params, "z", 0));
                task = new SafeMinerTask(nextId(Mode.SINGLE), Mode.SINGLE, pos, null, opts, enchantPref, ctx);
            }
            case VEIN -> {
                if (!hasCoords(params, "x", "y", "z")) {
                    return JsonUtil.err("INVALID_PARAMS", "mine.vein requires integer x, y, z");
                }
                BlockPos pos = new BlockPos(
                        JsonUtil.getInt(params, "x", 0),
                        JsonUtil.getInt(params, "y", 0),
                        JsonUtil.getInt(params, "z", 0));
                task = new SafeMinerTask(nextId(Mode.VEIN), Mode.VEIN, pos, null, opts, enchantPref, ctx);
            }
            case TUNNEL -> {
                BlockPos explicitStart = hasCoords(params, "x", "y", "z")
                        ? new BlockPos(
                                JsonUtil.getInt(params, "x", 0),
                                JsonUtil.getInt(params, "y", 0),
                                JsonUtil.getInt(params, "z", 0))
                        : null;
                task = new SafeMinerTask(nextId(Mode.TUNNEL), Mode.TUNNEL, explicitStart, null, opts, enchantPref, ctx);
            }
            case QUARRY -> {
                if (!hasCoords(params, "x1", "y1", "z1") || !hasCoords(params, "x2", "y2", "z2")) {
                    return JsonUtil.err("INVALID_PARAMS", "mine.quarry requires x1, y1, z1, x2, y2, z2");
                }
                BlockPos a = new BlockPos(
                        JsonUtil.getInt(params, "x1", 0),
                        JsonUtil.getInt(params, "y1", 0),
                        JsonUtil.getInt(params, "z1", 0));
                BlockPos b = new BlockPos(
                        JsonUtil.getInt(params, "x2", 0),
                        JsonUtil.getInt(params, "y2", 0),
                        JsonUtil.getInt(params, "z2", 0));
                task = new SafeMinerTask(nextId(Mode.QUARRY), Mode.QUARRY, a, b, opts, enchantPref, ctx);
            }
            default -> {
                return JsonUtil.err("INVALID_MODE", "Unsupported mode: " + mode);
            }
        }

        String taskId = tmOpt.get().submit(task, replace);
        JsonObject out = JsonUtil.ok();
        out.addProperty("taskId", taskId);
        out.addProperty("mode", mode.name());
        out.addProperty("force", opts.force());
        out.addProperty("allowWater", opts.allowWater());
        out.addProperty("autoSeal", opts.autoSeal());
        out.addProperty("collectDrops", opts.collectDrops());
        out.addProperty("minDurabilityReserve", opts.minDurabilityReserve());
        out.addProperty("enchantPreference", enchantPref.name());
        return out;
    }

    private static ToolEnchantPreference parseEnchantPreference(JsonObject params) {
        if (params == null) {
            return ToolEnchantPreference.AUTO;
        }
        String raw = JsonUtil.getString(params, "enchantPreference", "").trim().toLowerCase(Locale.ROOT);
        if (!raw.isEmpty()) {
            return switch (raw) {
                case "silk", "silk_touch", "silktouch" -> ToolEnchantPreference.SILK_TOUCH;
                case "fortune" -> ToolEnchantPreference.FORTUNE;
                case "none", "speed" -> ToolEnchantPreference.NONE;
                default -> ToolEnchantPreference.AUTO;
            };
        }
        if (JsonUtil.getBool(params, "silkTouch", JsonUtil.getBool(params, "preferSilkTouch", false))) {
            return ToolEnchantPreference.SILK_TOUCH;
        }
        if (JsonUtil.getBool(params, "preferFortune", false)) {
            return ToolEnchantPreference.FORTUNE;
        }
        return ToolEnchantPreference.AUTO;
    }

    private static JsonObject rpcCheckSafety(MindContext ctx, JsonObject params) {
        if (!hasCoords(params, "x", "y", "z")) {
            return JsonUtil.err("INVALID_PARAMS", "mine.check_safety requires integer x, y, z");
        }
        BlockPos pos = new BlockPos(
                JsonUtil.getInt(params, "x", 0),
                JsonUtil.getInt(params, "y", 0),
                JsonUtil.getInt(params, "z", 0));
        boolean allowWater = JsonUtil.getBool(params, "allowWater", false);
        int lookaheadSteps = Math.clamp(JsonUtil.getInt(params, "lookahead", 0), 0, 16);
        String dirName = JsonUtil.getString(params, "direction", "").trim().toLowerCase(Locale.ROOT);
        Direction lookaheadDir = !dirName.isEmpty() ? Direction.byName(dirName) : null;
        String size = JsonUtil.getString(params, "size", "1x2").trim().toLowerCase(Locale.ROOT);
        boolean threeByThree = "3x3".equals(size) || "3".equals(size);

        Optional<MindMainThreadExecutor> execOpt = ctx.findService(MindMainThreadExecutor.class);
        try {
            HazardReport report;
            LookaheadReport lookahead = null;
            if (execOpt.isPresent()) {
                final Direction fDir = lookaheadDir;
                if (lookaheadSteps > 0) {
                    var pair = execOpt.get().call(() -> {
                        Minecraft mc = Minecraft.getInstance();
                        HazardReport r = evaluateLiveSafety(mc, pos, allowWater);
                        LookaheadReport lr = (mc != null && mc.level != null)
                                ? checkTunnelLookahead(mc.level, pos,
                                        fDir != null && fDir.getAxis() != Direction.Axis.Y
                                                ? fDir
                                                : (mc.player != null ? Direction.fromYRot(mc.player.getYRot()) : Direction.NORTH),
                                        lookaheadSteps, threeByThree, allowWater)
                                : LookaheadReport.CLEAR;
                        return new Object[]{r, lr};
                    });
                    report = (HazardReport) pair[0];
                    lookahead = (LookaheadReport) pair[1];
                } else {
                    report = execOpt.get().call(() -> evaluateLiveSafety(Minecraft.getInstance(), pos, allowWater));
                }
            } else {
                Minecraft mc = Minecraft.getInstance();
                if (mc != null && !mc.isSameThread()) {
                    return JsonUtil.err("WRONG_THREAD", "MindMainThreadExecutor not registered for off-thread safety check");
                }
                report = evaluateLiveSafety(mc, pos, allowWater);
                if (lookaheadSteps > 0 && mc != null && mc.level != null) {
                    Direction resolvedDir = lookaheadDir != null && lookaheadDir.getAxis() != Direction.Axis.Y
                            ? lookaheadDir
                            : (mc.player != null ? Direction.fromYRot(mc.player.getYRot()) : Direction.NORTH);
                    lookahead = checkTunnelLookahead(mc.level, pos, resolvedDir, lookaheadSteps, threeByThree, allowWater);
                }
            }
            JsonObject out = report.toJson();
            out.addProperty("ok", true);
            out.addProperty("x", pos.getX());
            out.addProperty("y", pos.getY());
            out.addProperty("z", pos.getZ());
            out.addProperty("safeToBreak", isSafeToBreak(report));
            if (lookahead != null) {
                out.add("lookahead", lookahead.toJson());
            }
            return out;
        } catch (Exception e) {
            return JsonUtil.err("SAFETY_CHECK_FAILED", e.getMessage());
        }
    }

    private static JsonObject rpcStop(MindContext ctx) {
        int cancelled = ctx.findService(TaskManager.class)
                .map(tm -> tm.cancelByType(TASK_TYPE))
                .orElse(0);
        tryStopDestroyOnClient(ctx);
        stopMovementRpc(ctx);
        JsonObject out = JsonUtil.ok();
        out.addProperty("cancelledCount", cancelled);
        return out;
    }

    private static Options parseOptions(JsonObject params, Mode mode) {
        boolean force = JsonUtil.getBool(params, "force", false);
        boolean allowWater = JsonUtil.getBool(params, "allowWater", false);
        boolean autoSeal = JsonUtil.getBool(params, "autoSeal", true);
        boolean collectDrops = JsonUtil.getBool(params, "collectDrops", true);
        boolean diagonalVein = JsonUtil.getBool(params, "diagonal", true);
        boolean placeTorches = JsonUtil.getBool(params, "torches", JsonUtil.getBool(params, "placeTorches", true));
        String size = JsonUtil.getString(params, "size", "1x2").trim().toLowerCase(Locale.ROOT);
        boolean threeByThree = "3x3".equals(size) || "3".equals(size);
        int maxVein = Math.clamp(JsonUtil.getInt(params, "maxBlocks", MAX_VEIN_BLOCKS), 1, MAX_VEIN_BLOCKS);
        int tunnelLen = Math.clamp(JsonUtil.getInt(params, "length", 10), 1, MAX_TUNNEL_LENGTH);
        int torchInterval = Math.clamp(JsonUtil.getInt(params, "torchInterval", DEFAULT_TORCH_INTERVAL), 1, 64);
        int minDurability = Math.max(0, JsonUtil.getInt(params, "minDurability",
                JsonUtil.getInt(params, "durabilityReserve", DEFAULT_MIN_DURABILITY_RESERVE)));
        int maxBlockTicks = Math.clamp(JsonUtil.getInt(params, "maxBlockTicks", DEFAULT_MAX_BLOCK_TICKS), 20, 2400);

        Direction dir = null;
        if (mode == Mode.TUNNEL) {
            String dirName = JsonUtil.getString(params, "direction", "").trim().toLowerCase(Locale.ROOT);
            if (!dirName.isEmpty()) {
                Direction parsed = Direction.byName(dirName);
                if (parsed != null && parsed.getAxis() != Direction.Axis.Y) {
                    dir = parsed;
                }
            }
        }
        return new Options(
                force,
                allowWater,
                autoSeal,
                collectDrops,
                diagonalVein,
                placeTorches,
                threeByThree,
                maxVein,
                tunnelLen,
                torchInterval,
                minDurability,
                maxBlockTicks,
                dir
        );
    }

    private static boolean hasCoords(JsonObject params, String k1, String k2, String k3) {
        return params != null
                && params.has(k1) && !params.get(k1).isJsonNull()
                && params.has(k2) && !params.get(k2).isJsonNull()
                && params.has(k3) && !params.get(k3).isJsonNull();
    }

    // =========================================================================
    // Pure-Logic Safety Gate (Unit-Testable Without Booting Minecraft)
    // =========================================================================

    /**
     * Authoritative pre-break safety gate. Returns {@code true} only when the report indicates a safe
     * break and contains no lethal/blocking hazard reasons ({@link HazardReason#WATER_BREACH} is
     * tolerated only if the report itself explicitly marked {@code safe=true} via {@code allowWater}).
     */
    public static boolean isSafeToBreak(HazardReport report) {
        if (report == null || !report.safe()) {
            return false;
        }
        for (HazardReason reason : report.reasons()) {
            if (reason != HazardReason.WATER_BREACH) {
                return false;
            }
        }
        return true;
    }

    /** Evaluates safety at {@code (x, y, z)} using default world bounds ({@code -64..320}) and {@code allowWater=false}. */
    public static HazardReport evaluateSafetyAt(int x, int y, int z, BlockClassifier world) {
        return evaluateSafetyAt(x, y, z, world, -64, 320, false);
    }

    /** Returns {@code true} when a hazard bitmask from {@link #evaluateSafetyMask} is safe to break. */
    public static boolean isHazardMaskSafe(int hazardMask, boolean allowWater) {
        if (hazardMask == 0) {
            return true;
        }
        return allowWater && hazardMask == HAZARD_WATER_BREACH;
    }

    /**
     * Zero-allocation pre-break hazard bitmask evaluation over a {@link BlockClassifier}.
     * Checks target unbreakability, all 6 adjacent faces, 3-block overhead column (lava/water/falling),
     * and 4-block underfoot column (void/world-bottom/open lava).
     */
    public static int evaluateSafetyMask(
            int x,
            int y,
            int z,
            BlockClassifier world,
            int minY,
            int maxY
    ) {
        return scanSafetyMaskAndDrop(x, y, z, world, minY, maxY) & 0xFFFF;
    }

    /** Packs {@code (dropDepth << 16) | (hazardMask & 0xFFFF)} with zero heap allocations. */
    private static int scanSafetyMaskAndDrop(
            int x,
            int y,
            int z,
            BlockClassifier world,
            int minY,
            int maxY
    ) {
        if (world == null || y < minY || y > maxY) {
            return HAZARD_OUT_OF_WORLD;
        }
        int mask = 0;

        String targetId = world.blockIdAt(x, y, z);
        if (isUnbreakableId(targetId)) {
            mask |= HAZARD_UNBREAKABLE;
        }

        // 1. All 6 adjacent faces (static offset tables, zero allocation)
        for (int i = 0; i < 6; i++) {
            int ny = y + ADJ_DY[i];
            if (ny < minY || ny > maxY) {
                continue;
            }
            String nid = world.blockIdAt(x + ADJ_DX[i], ny, z + ADJ_DZ[i]);
            if (isLavaId(nid)) {
                mask |= HAZARD_LAVA_ADJACENT;
                if (ADJ_DY[i] == 1) {
                    mask |= HAZARD_LAVA_ABOVE;
                } else if (ADJ_DY[i] == -1) {
                    mask |= HAZARD_LAVA_BELOW;
                }
            } else if (isWaterId(nid)) {
                mask |= HAZARD_WATER_BREACH;
            } else if (isFireId(nid)) {
                mask |= HAZARD_FIRE_ADJACENT;
            }
        }

        // 2. Overhead column 3 blocks up (y+1..y+3)
        for (int dy = 1; dy <= DEFAULT_OVERHEAD_CHECK; dy++) {
            int oy = y + dy;
            if (oy > maxY) {
                break;
            }
            String oid = world.blockIdAt(x, oy, z);
            if (isLavaId(oid)) {
                mask |= HAZARD_LAVA_ABOVE;
            } else if (isWaterId(oid)) {
                mask |= HAZARD_WATER_BREACH;
            } else if (isFallingBlockId(oid)) {
                mask |= HAZARD_OVERHEAD_GRAVEL;
            }
        }

        // 3. Underfoot column 4 blocks down (y-1..y-4)
        int dropDepth = 0;
        boolean hitSolidFloor = false;
        for (int dy = 1; dy <= DEFAULT_UNDERFOOT_CHECK; dy++) {
            int by = y - dy;
            if (by < minY) {
                if (!hitSolidFloor) {
                    mask |= HAZARD_VOID_BELOW;
                }
                break;
            }
            String bid = world.blockIdAt(x, by, z);
            if (isLavaId(bid)) {
                if (!hitSolidFloor) {
                    mask |= HAZARD_LAVA_BELOW;
                }
                break;
            }
            if (isWaterId(bid)) {
                break;
            }
            if (isAirOrPassableId(bid) || isFireId(bid)) {
                if (!hitSolidFloor) {
                    dropDepth++;
                }
            } else {
                hitSolidFloor = true;
                break;
            }
        }
        if (!hitSolidFloor && dropDepth >= DEFAULT_UNDERFOOT_CHECK) {
            mask |= HAZARD_VOID_BELOW;
        }
        return (dropDepth << 16) | (mask & 0xFFFF);
    }

    /**
     * Evaluates pre-break safety in pure Java over any {@link BlockClassifier}:
     * <ul>
     *   <li>Target block bounds and unbreakable check.</li>
     *   <li>All 6 adjacent faces for lava, water, and fire.</li>
     *   <li>Overhead column 3 blocks up ({@code y+1..y+3}) for lava, water, gravel/sand/anvil/falling blocks.</li>
     *   <li>Underfoot column 4 blocks down ({@code y-1..y-4}) for open cave/void drop ({@code >= 4}) or open lava.</li>
     * </ul>
     * Uses a zero-allocation bitmask fast path whenever the block is completely safe.
     */
    public static HazardReport evaluateSafetyAt(
            int x,
            int y,
            int z,
            BlockClassifier world,
            int minY,
            int maxY,
            boolean allowWater
    ) {
        if (world == null) {
            return new HazardReport(
                    false,
                    List.of(HazardReason.OUT_OF_WORLD),
                    HazardReason.OUT_OF_WORLD.name(),
                    0,
                    "World classifier is null");
        }
        if (y < minY || y > maxY) {
            return new HazardReport(
                    false,
                    List.of(HazardReason.OUT_OF_WORLD),
                    HazardReason.OUT_OF_WORLD.name(),
                    0,
                    "Target Y=" + y + " outside world bounds [" + minY + ", " + maxY + "]");
        }

        // Fast zero-allocation pass first: 99% of safe blocks allocate 0 bytes.
        int packed = scanSafetyMaskAndDrop(x, y, z, world, minY, maxY);
        int mask = packed & 0xFFFF;
        int dropDepth = packed >>> 16;
        if (mask == 0) {
            return safeReportForDrop(dropDepth);
        }

        // Slow diagnostic path (only runs when at least one hazard bit is set).
        List<HazardReason> reasons = reasonsFromMask(mask);
        List<String> notes = new ArrayList<>(4);
        if ((mask & HAZARD_UNBREAKABLE) != 0) {
            notes.add("target is unbreakable (" + normalizeId(world.blockIdAt(x, y, z)) + ")");
        }
        if ((mask & (HAZARD_LAVA_ADJACENT | HAZARD_WATER_BREACH | HAZARD_FIRE_ADJACENT)) != 0) {
            for (int i = 0; i < 6; i++) {
                int nx = x + ADJ_DX[i];
                int ny = y + ADJ_DY[i];
                int nz = z + ADJ_DZ[i];
                if (ny < minY || ny > maxY) {
                    continue;
                }
                String nid = world.blockIdAt(nx, ny, nz);
                if (isLavaId(nid)) {
                    notes.add("lava adjacent at (" + nx + "," + ny + "," + nz + ")");
                } else if (isWaterId(nid)) {
                    notes.add("water adjacent at (" + nx + "," + ny + "," + nz + ")");
                } else if (isFireId(nid)) {
                    notes.add("fire adjacent at (" + nx + "," + ny + "," + nz + ")");
                }
            }
        }
        if ((mask & (HAZARD_LAVA_ABOVE | HAZARD_WATER_BREACH | HAZARD_OVERHEAD_GRAVEL)) != 0) {
            for (int dy = 1; dy <= DEFAULT_OVERHEAD_CHECK; dy++) {
                int oy = y + dy;
                if (oy > maxY) {
                    break;
                }
                String oid = world.blockIdAt(x, oy, z);
                if (isLavaId(oid)) {
                    notes.add("lava " + dy + " block(s) above (" + normalizeId(oid) + ")");
                } else if (isWaterId(oid)) {
                    notes.add("water " + dy + " block(s) above (" + normalizeId(oid) + ")");
                } else if (isFallingBlockId(oid)) {
                    notes.add("falling block " + dy + " block(s) above (" + normalizeId(oid) + ")");
                }
            }
        }
        if ((mask & (HAZARD_VOID_BELOW | HAZARD_LAVA_BELOW)) != 0) {
            if ((mask & HAZARD_VOID_BELOW) != 0) {
                if (dropDepth < DEFAULT_UNDERFOOT_CHECK && y - DEFAULT_UNDERFOOT_CHECK < minY) {
                    notes.add("world bottom below within " + DEFAULT_UNDERFOOT_CHECK + " blocks");
                } else {
                    notes.add("open drop of >= " + dropDepth + " blocks below");
                }
            }
            if ((mask & HAZARD_LAVA_BELOW) != 0) {
                notes.add("open lava below target");
            }
        }

        return buildReport(reasons, dropDepth, notes, allowWater);
    }

    /**
     * Instant pure-Java directional lookahead across the next {@code 1..lookaheadSteps} slices of a
     * tunnel ({@code 1x2} or {@code 3x3}) to detect lava, overhead gravel, or void drops early.
     * Allocates 0 bytes when the lookahead corridor is clear.
     */
    public static LookaheadReport evaluateTunnelLookahead(
            int startX,
            int startY,
            int startZ,
            Direction direction,
            int lookaheadSteps,
            boolean threeByThree,
            BlockClassifier world,
            int minY,
            int maxY,
            boolean allowWater
    ) {
        if (world == null || lookaheadSteps <= 0) {
            return LookaheadReport.CLEAR;
        }
        Direction fwd = (direction == null || direction.getAxis() == Direction.Axis.Y)
                ? Direction.NORTH
                : direction;
        int steps = Math.clamp(lookaheadSteps, 1, 16);
        int fx = fwd.getStepX();
        int fz = fwd.getStepZ();
        int rx = -fz;
        int rz = fx;

        for (int step = 1; step <= steps; step++) {
            int cx = startX + fx * step;
            int cz = startZ + fz * step;
            if (threeByThree) {
                for (int dy = 2; dy >= 0; dy--) {
                    for (int side = -1; side <= 1; side++) {
                        int bx = cx + rx * side;
                        int by = startY + dy;
                        int bz = cz + rz * side;
                        int mask = evaluateSafetyMask(bx, by, bz, world, minY, maxY);
                        if (!isHazardMaskSafe(mask, allowWater)) {
                            HazardReport report = evaluateSafetyAt(bx, by, bz, world, minY, maxY, allowWater);
                            return new LookaheadReport(false, step, bx, by, bz, report);
                        }
                    }
                }
            } else {
                for (int dy = 1; dy >= 0; dy--) {
                    int by = startY + dy;
                    int mask = evaluateSafetyMask(cx, by, cz, world, minY, maxY);
                    if (!isHazardMaskSafe(mask, allowWater)) {
                        HazardReport report = evaluateSafetyAt(cx, by, cz, world, minY, maxY, allowWater);
                        return new LookaheadReport(false, step, cx, by, cz, report);
                    }
                }
            }
        }
        return LookaheadReport.CLEAR;
    }

    private static HazardReport safeReportForDrop(int dropDepth) {
        if (dropDepth >= 0 && dropDepth < SAFE_REPORTS_BY_DROP.length) {
            return SAFE_REPORTS_BY_DROP[dropDepth];
        }
        return new HazardReport(true, List.of(), "", dropDepth, "Safe to break");
    }

    private static List<HazardReason> reasonsFromMask(int mask) {
        List<HazardReason> list = new ArrayList<>(Integer.bitCount(mask));
        if ((mask & HAZARD_UNBREAKABLE) != 0) list.add(HazardReason.UNBREAKABLE);
        if ((mask & HAZARD_OUT_OF_WORLD) != 0) list.add(HazardReason.OUT_OF_WORLD);
        if ((mask & HAZARD_LAVA_ADJACENT) != 0) list.add(HazardReason.LAVA_ADJACENT);
        if ((mask & HAZARD_LAVA_ABOVE) != 0) list.add(HazardReason.LAVA_ABOVE);
        if ((mask & HAZARD_LAVA_BELOW) != 0) list.add(HazardReason.LAVA_BELOW);
        if ((mask & HAZARD_OVERHEAD_GRAVEL) != 0) list.add(HazardReason.OVERHEAD_GRAVEL);
        if ((mask & HAZARD_VOID_BELOW) != 0) list.add(HazardReason.VOID_BELOW);
        if ((mask & HAZARD_WATER_BREACH) != 0) list.add(HazardReason.WATER_BREACH);
        if ((mask & HAZARD_FIRE_ADJACENT) != 0) list.add(HazardReason.FIRE_ADJACENT);
        return list;
    }

    private static HazardReport buildReport(
            List<HazardReason> reasons,
            int dropDepth,
            List<String> notes,
            boolean allowWater
    ) {
        if (reasons.isEmpty()) {
            return safeReportForDrop(dropDepth);
        }
        List<HazardReason> list = List.copyOf(reasons);
        boolean onlyWater = list.size() == 1 && list.get(0) == HazardReason.WATER_BREACH;
        boolean safe = allowWater && onlyWater;
        String primary = prioritizePrimaryReason(list).name();
        String detail = notes.isEmpty() ? primary : String.join("; ", notes);
        return new HazardReport(safe, list, primary, dropDepth, detail);
    }

    private static HazardReason prioritizePrimaryReason(List<HazardReason> reasons) {
        for (HazardReason p : PRIORITY_ORDER) {
            if (reasons.contains(p)) {
                return p;
            }
        }
        return reasons.get(0);
    }

    // -------------------------------------------------------------------------
    // Zero-Allocation Block / Item ID Classification Helpers
    // -------------------------------------------------------------------------

    private static int trimStart(String s) {
        int i = 0;
        int len = s.length();
        while (i < len && s.charAt(i) <= ' ') {
            i++;
        }
        return i;
    }

    private static int trimEndBeforeBracket(String s, int start) {
        int end = s.length();
        int bracket = s.indexOf('[', start);
        if (bracket >= 0) {
            end = bracket;
        }
        while (end > start && s.charAt(end - 1) <= ' ') {
            end--;
        }
        return end;
    }

    private static int findColon(String s, int start, int end) {
        for (int i = start; i < end; i++) {
            if (s.charAt(i) == ':') {
                return i;
            }
        }
        return -1;
    }

    private static boolean eqIgnoreCase(String s, int offset, int len, String literal) {
        return len == literal.length() && s.regionMatches(true, offset, literal, 0, len);
    }

    private static boolean endsWithIgnoreCase(String s, int offset, int len, String suffix) {
        int sl = suffix.length();
        return len >= sl && s.regionMatches(true, offset + len - sl, suffix, 0, sl);
    }

    private static boolean startsWithIgnoreCase(String s, int offset, int len, String prefix) {
        int pl = prefix.length();
        return len >= pl && s.regionMatches(true, offset, prefix, 0, pl);
    }

    private static boolean containsIgnoreCase(String s, int offset, int len, String needle) {
        int nl = needle.length();
        if (nl == 0) {
            return true;
        }
        int limit = offset + len - nl;
        for (int i = offset; i <= limit; i++) {
            if (s.regionMatches(true, i, needle, 0, nl)) {
                return true;
            }
        }
        return false;
    }

    public static String normalizeId(String raw) {
        if (raw == null || raw.isBlank()) {
            return "minecraft:air";
        }
        int len = raw.length();
        int start = trimStart(raw);
        int end = trimEndBeforeBracket(raw, start);
        if (start >= end) {
            return "minecraft:air";
        }
        // Zero-allocation fast path for already-normalized lowercase "ns:path" IDs.
        if (start == 0 && end == len) {
            boolean hasColon = false;
            boolean needsLower = false;
            for (int i = 0; i < len; i++) {
                char c = raw.charAt(i);
                if (c == ':') {
                    hasColon = true;
                } else if (c >= 'A' && c <= 'Z') {
                    needsLower = true;
                }
            }
            if (hasColon && !needsLower) {
                return raw;
            }
        }
        String s = raw.substring(start, end).toLowerCase(Locale.ROOT);
        return s.indexOf(':') >= 0 ? s : "minecraft:" + s;
    }

    public static boolean isLavaId(String raw) {
        if (raw == null || raw.isEmpty()) {
            return false;
        }
        int start = trimStart(raw);
        int end = trimEndBeforeBracket(raw, start);
        if (start >= end) {
            return false;
        }
        int colon = findColon(raw, start, end);
        int pStart = colon >= 0 ? colon + 1 : start;
        int pLen = end - pStart;
        return eqIgnoreCase(raw, pStart, pLen, "lava")
                || eqIgnoreCase(raw, pStart, pLen, "flowing_lava");
    }

    public static boolean isWaterId(String raw) {
        if (raw == null || raw.isEmpty()) {
            return false;
        }
        int start = trimStart(raw);
        int end = trimEndBeforeBracket(raw, start);
        if (start >= end) {
            return false;
        }
        int colon = findColon(raw, start, end);
        int pStart = colon >= 0 ? colon + 1 : start;
        int pLen = end - pStart;
        return eqIgnoreCase(raw, pStart, pLen, "water")
                || eqIgnoreCase(raw, pStart, pLen, "flowing_water");
    }

    public static boolean isFireId(String raw) {
        if (raw == null || raw.isEmpty()) {
            return false;
        }
        int start = trimStart(raw);
        int end = trimEndBeforeBracket(raw, start);
        if (start >= end) {
            return false;
        }
        int colon = findColon(raw, start, end);
        if (colon >= 0 && !eqIgnoreCase(raw, start, colon - start, "minecraft")) {
            return false;
        }
        int pStart = colon >= 0 ? colon + 1 : start;
        int pLen = end - pStart;
        return eqIgnoreCase(raw, pStart, pLen, "fire")
                || eqIgnoreCase(raw, pStart, pLen, "soul_fire");
    }

    public static boolean isFallingBlockId(String raw) {
        if (raw == null || raw.isEmpty()) {
            return false;
        }
        int start = trimStart(raw);
        int end = trimEndBeforeBracket(raw, start);
        if (start >= end) {
            return false;
        }
        int colon = findColon(raw, start, end);
        int pStart = colon >= 0 ? colon + 1 : start;
        int pLen = end - pStart;
        return isFallingPath(raw, pStart, pLen);
    }

    private static boolean isFallingPath(String s, int pStart, int pLen) {
        return eqIgnoreCase(s, pStart, pLen, "gravel")
                || eqIgnoreCase(s, pStart, pLen, "suspicious_gravel")
                || eqIgnoreCase(s, pStart, pLen, "sand")
                || eqIgnoreCase(s, pStart, pLen, "red_sand")
                || eqIgnoreCase(s, pStart, pLen, "suspicious_sand")
                || eqIgnoreCase(s, pStart, pLen, "anvil")
                || eqIgnoreCase(s, pStart, pLen, "chipped_anvil")
                || eqIgnoreCase(s, pStart, pLen, "damaged_anvil")
                || eqIgnoreCase(s, pStart, pLen, "pointed_dripstone")
                || eqIgnoreCase(s, pStart, pLen, "dragon_egg")
                || endsWithIgnoreCase(s, pStart, pLen, "_concrete_powder");
    }

    public static boolean isUnbreakableId(String raw) {
        if (raw == null || raw.isEmpty()) {
            return false;
        }
        int start = trimStart(raw);
        int end = trimEndBeforeBracket(raw, start);
        if (start >= end) {
            return false;
        }
        int colon = findColon(raw, start, end);
        int pStart = colon >= 0 ? colon + 1 : start;
        int pLen = end - pStart;
        return eqIgnoreCase(raw, pStart, pLen, "bedrock")
                || eqIgnoreCase(raw, pStart, pLen, "barrier")
                || eqIgnoreCase(raw, pStart, pLen, "command_block")
                || eqIgnoreCase(raw, pStart, pLen, "chain_command_block")
                || eqIgnoreCase(raw, pStart, pLen, "repeating_command_block")
                || eqIgnoreCase(raw, pStart, pLen, "structure_block")
                || eqIgnoreCase(raw, pStart, pLen, "structure_void")
                || eqIgnoreCase(raw, pStart, pLen, "jigsaw")
                || eqIgnoreCase(raw, pStart, pLen, "end_portal")
                || eqIgnoreCase(raw, pStart, pLen, "end_portal_frame")
                || eqIgnoreCase(raw, pStart, pLen, "end_gateway")
                || eqIgnoreCase(raw, pStart, pLen, "reinforced_deepslate");
    }

    public static boolean isAirOrPassableId(String raw) {
        if (raw == null || raw.isEmpty()) {
            return true;
        }
        int start = trimStart(raw);
        int end = trimEndBeforeBracket(raw, start);
        if (start >= end) {
            return true;
        }
        int colon = findColon(raw, start, end);
        int pStart = colon >= 0 ? colon + 1 : start;
        int pLen = end - pStart;
        return eqIgnoreCase(raw, pStart, pLen, "air")
                || eqIgnoreCase(raw, pStart, pLen, "cave_air")
                || eqIgnoreCase(raw, pStart, pLen, "void_air")
                || eqIgnoreCase(raw, pStart, pLen, "short_grass")
                || eqIgnoreCase(raw, pStart, pLen, "tall_grass")
                || eqIgnoreCase(raw, pStart, pLen, "snow")
                || eqIgnoreCase(raw, pStart, pLen, "torch")
                || eqIgnoreCase(raw, pStart, pLen, "wall_torch")
                || eqIgnoreCase(raw, pStart, pLen, "soul_torch")
                || eqIgnoreCase(raw, pStart, pLen, "soul_wall_torch")
                || eqIgnoreCase(raw, pStart, pLen, "copper_torch")
                || eqIgnoreCase(raw, pStart, pLen, "copper_wall_torch")
                || eqIgnoreCase(raw, pStart, pLen, "redstone_torch")
                || eqIgnoreCase(raw, pStart, pLen, "redstone_wall_torch")
                || eqIgnoreCase(raw, pStart, pLen, "vine")
                || eqIgnoreCase(raw, pStart, pLen, "glow_lichen")
                || eqIgnoreCase(raw, pStart, pLen, "light");
    }

    /**
     * Zero-allocation equivalence check for vein grouping: matches identical canonical block IDs
     * as well as paired stone/deepslate variants of the same ore (e.g. {@code minecraft:iron_ore}
     * and {@code minecraft:deepslate_iron_ore}).
     */
    public static boolean areSameVeinId(String idA, String idB) {
        if (idA == null || idB == null) {
            return false;
        }
        if (idA == idB) {
            return !idA.isBlank();
        }
        int sA = trimStart(idA);
        int eA = trimEndBeforeBracket(idA, sA);
        int sB = trimStart(idB);
        int eB = trimEndBeforeBracket(idB, sB);
        if (sA >= eA || sB >= eB) {
            return false;
        }
        int cA = findColon(idA, sA, eA);
        int cB = findColon(idB, sB, eB);

        // Compare namespaces (defaulting missing namespace to "minecraft").
        boolean sameNs;
        if (cA < 0 && cB < 0) {
            sameNs = true;
        } else if (cA < 0) {
            sameNs = eqIgnoreCase(idB, sB, cB - sB, "minecraft");
        } else if (cB < 0) {
            sameNs = eqIgnoreCase(idA, sA, cA - sA, "minecraft");
        } else {
            int nsLenA = cA - sA;
            int nsLenB = cB - sB;
            sameNs = nsLenA == nsLenB && idA.regionMatches(true, sA, idB, sB, nsLenA);
        }
        if (!sameNs) {
            return false;
        }

        int pA = cA >= 0 ? cA + 1 : sA;
        int lA = eA - pA;
        int pB = cB >= 0 ? cB + 1 : sB;
        int lB = eB - pB;

        if (lA == lB && idA.regionMatches(true, pA, idB, pB, lA)) {
            return true;
        }

        // Group paired stone/deepslate variants of the same ore (e.g. diamond_ore <-> deepslate_diamond_ore).
        if (endsWithIgnoreCase(idA, pA, lA, "_ore") && endsWithIgnoreCase(idB, pB, lB, "_ore")) {
            int baseA = startsWithIgnoreCase(idA, pA, lA, "deepslate_") ? pA + 10 : pA;
            int baseLenA = eA - baseA;
            int baseB = startsWithIgnoreCase(idB, pB, lB, "deepslate_") ? pB + 10 : pB;
            int baseLenB = eB - baseB;
            return baseLenA == baseLenB && idA.regionMatches(true, baseA, idB, baseB, baseLenA);
        }
        return false;
    }

    /** Returns {@code true} when the block yields multiplied drops with Fortune in {@link ToolEnchantPreference#AUTO}. */
    public static boolean benefitsFromFortune(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return false;
        }
        int start = trimStart(blockId);
        int end = trimEndBeforeBracket(blockId, start);
        if (start >= end) {
            return false;
        }
        int colon = findColon(blockId, start, end);
        int pStart = colon >= 0 ? colon + 1 : start;
        int pLen = end - pStart;
        return benefitsFromFortunePath(blockId, pStart, pLen);
    }

    private static boolean benefitsFromFortunePath(String s, int pStart, int pLen) {
        return endsWithIgnoreCase(s, pStart, pLen, "_ore")
                || eqIgnoreCase(s, pStart, pLen, "amethyst_cluster")
                || eqIgnoreCase(s, pStart, pLen, "gilded_blackstone")
                || eqIgnoreCase(s, pStart, pLen, "nether_wart")
                || eqIgnoreCase(s, pStart, pLen, "wheat")
                || eqIgnoreCase(s, pStart, pLen, "carrots")
                || eqIgnoreCase(s, pStart, pLen, "potatoes")
                || eqIgnoreCase(s, pStart, pLen, "beetroots");
    }

    /** Returns {@code true} when the block is fragile/lossy and benefits from Silk Touch in {@link ToolEnchantPreference#AUTO}. */
    public static boolean benefitsFromSilkTouch(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return false;
        }
        int start = trimStart(blockId);
        int end = trimEndBeforeBracket(blockId, start);
        if (start >= end) {
            return false;
        }
        int colon = findColon(blockId, start, end);
        int pStart = colon >= 0 ? colon + 1 : start;
        int pLen = end - pStart;
        return benefitsFromSilkTouchPath(blockId, pStart, pLen);
    }

    private static boolean benefitsFromSilkTouchPath(String s, int pStart, int pLen) {
        if (eqIgnoreCase(s, pStart, pLen, "glass")
                || eqIgnoreCase(s, pStart, pLen, "tinted_glass")
                || eqIgnoreCase(s, pStart, pLen, "glass_pane")
                || endsWithIgnoreCase(s, pStart, pLen, "_stained_glass")
                || endsWithIgnoreCase(s, pStart, pLen, "_stained_glass_pane")
                || eqIgnoreCase(s, pStart, pLen, "ice")
                || eqIgnoreCase(s, pStart, pLen, "packed_ice")
                || eqIgnoreCase(s, pStart, pLen, "blue_ice")
                || eqIgnoreCase(s, pStart, pLen, "sea_lantern")
                || eqIgnoreCase(s, pStart, pLen, "glowstone")
                || eqIgnoreCase(s, pStart, pLen, "bookshelf")
                || eqIgnoreCase(s, pStart, pLen, "chiseled_bookshelf")
                || eqIgnoreCase(s, pStart, pLen, "ender_chest")
                || eqIgnoreCase(s, pStart, pLen, "sculk")
                || eqIgnoreCase(s, pStart, pLen, "sculk_catalyst")
                || eqIgnoreCase(s, pStart, pLen, "sculk_sensor")
                || eqIgnoreCase(s, pStart, pLen, "calibrated_sculk_sensor")
                || eqIgnoreCase(s, pStart, pLen, "sculk_shrieker")
                || eqIgnoreCase(s, pStart, pLen, "sculk_vein")
                || eqIgnoreCase(s, pStart, pLen, "bee_nest")
                || eqIgnoreCase(s, pStart, pLen, "beehive")
                || eqIgnoreCase(s, pStart, pLen, "turtle_egg")
                || eqIgnoreCase(s, pStart, pLen, "campfire")
                || eqIgnoreCase(s, pStart, pLen, "soul_campfire")
                || eqIgnoreCase(s, pStart, pLen, "small_amethyst_bud")
                || eqIgnoreCase(s, pStart, pLen, "medium_amethyst_bud")
                || eqIgnoreCase(s, pStart, pLen, "large_amethyst_bud")
                || eqIgnoreCase(s, pStart, pLen, "budding_amethyst")
                || eqIgnoreCase(s, pStart, pLen, "grass_block")
                || eqIgnoreCase(s, pStart, pLen, "mycelium")
                || eqIgnoreCase(s, pStart, pLen, "podzol")
                || eqIgnoreCase(s, pStart, pLen, "crimson_nylium")
                || eqIgnoreCase(s, pStart, pLen, "warped_nylium")
                || eqIgnoreCase(s, pStart, pLen, "brown_mushroom_block")
                || eqIgnoreCase(s, pStart, pLen, "red_mushroom_block")
                || eqIgnoreCase(s, pStart, pLen, "mushroom_stem")
                || eqIgnoreCase(s, pStart, pLen, "melon")) {
            return true;
        }
        return !startsWithIgnoreCase(s, pStart, pLen, "dead_")
                && (endsWithIgnoreCase(s, pStart, pLen, "_coral")
                        || endsWithIgnoreCase(s, pStart, pLen, "_coral_block")
                        || endsWithIgnoreCase(s, pStart, pLen, "_coral_fan")
                        || endsWithIgnoreCase(s, pStart, pLen, "_coral_wall_fan"));
    }

    /** Pure-logic preferred tool category heuristic for a block ID. */
    public static ToolCategory selectBestToolCategory(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return ToolCategory.ANY;
        }
        int start = trimStart(blockId);
        int end = trimEndBeforeBracket(blockId, start);
        if (start >= end) {
            return ToolCategory.ANY;
        }
        int colon = findColon(blockId, start, end);
        int pStart = colon >= 0 ? colon + 1 : start;
        int pLen = end - pStart;
        if (containsIgnoreCase(blockId, pStart, pLen, "leaves")
                || containsIgnoreCase(blockId, pStart, pLen, "wool")
                || eqIgnoreCase(blockId, pStart, pLen, "cobweb")
                || eqIgnoreCase(blockId, pStart, pLen, "vine")
                || eqIgnoreCase(blockId, pStart, pLen, "glow_lichen")) {
            return ToolCategory.SHEARS;
        }
        if (containsIgnoreCase(blockId, pStart, pLen, "dirt")
                || containsIgnoreCase(blockId, pStart, pLen, "sand")
                || containsIgnoreCase(blockId, pStart, pLen, "gravel")
                || containsIgnoreCase(blockId, pStart, pLen, "clay")
                || containsIgnoreCase(blockId, pStart, pLen, "mud")
                || containsIgnoreCase(blockId, pStart, pLen, "snow")
                || eqIgnoreCase(blockId, pStart, pLen, "grass_block")
                || eqIgnoreCase(blockId, pStart, pLen, "podzol")
                || eqIgnoreCase(blockId, pStart, pLen, "mycelium")) {
            return ToolCategory.SHOVEL;
        }
        if (containsIgnoreCase(blockId, pStart, pLen, "log")
                || containsIgnoreCase(blockId, pStart, pLen, "wood")
                || containsIgnoreCase(blockId, pStart, pLen, "plank")
                || containsIgnoreCase(blockId, pStart, pLen, "chest")
                || containsIgnoreCase(blockId, pStart, pLen, "barrel")
                || containsIgnoreCase(blockId, pStart, pLen, "fence")
                || containsIgnoreCase(blockId, pStart, pLen, "door")
                || containsIgnoreCase(blockId, pStart, pLen, "trapdoor")
                || containsIgnoreCase(blockId, pStart, pLen, "crafting_table")) {
            return ToolCategory.AXE;
        }
        if (containsIgnoreCase(blockId, pStart, pLen, "hay_block")
                || containsIgnoreCase(blockId, pStart, pLen, "sponge")
                || containsIgnoreCase(blockId, pStart, pLen, "sculk")
                || containsIgnoreCase(blockId, pStart, pLen, "moss_block")
                || containsIgnoreCase(blockId, pStart, pLen, "target")
                || containsIgnoreCase(blockId, pStart, pLen, "wart_block")) {
            return ToolCategory.HOE;
        }
        if (containsIgnoreCase(blockId, pStart, pLen, "stone")
                || containsIgnoreCase(blockId, pStart, pLen, "ore")
                || containsIgnoreCase(blockId, pStart, pLen, "deepslate")
                || containsIgnoreCase(blockId, pStart, pLen, "obsidian")
                || containsIgnoreCase(blockId, pStart, pLen, "netherrack")
                || containsIgnoreCase(blockId, pStart, pLen, "blackstone")
                || containsIgnoreCase(blockId, pStart, pLen, "basalt")
                || containsIgnoreCase(blockId, pStart, pLen, "brick")
                || containsIgnoreCase(blockId, pStart, pLen, "concrete")
                || containsIgnoreCase(blockId, pStart, pLen, "iron_block")
                || containsIgnoreCase(blockId, pStart, pLen, "gold_block")
                || containsIgnoreCase(blockId, pStart, pLen, "copper")
                || containsIgnoreCase(blockId, pStart, pLen, "ancient_debris")
                || containsIgnoreCase(blockId, pStart, pLen, "terracotta")
                || containsIgnoreCase(blockId, pStart, pLen, "quartz")) {
            return ToolCategory.PICKAXE;
        }
        return ToolCategory.ANY;
    }

    // -------------------------------------------------------------------------
    // Packed-Long Coordinate Helpers & Fast Vein-Grouping BFS
    // -------------------------------------------------------------------------

    /** Packs {@code (x, y, z)} via {@link BlockPos#asLong(int, int, int)}. */
    public static long packPos(int x, int y, int z) {
        return BlockPos.asLong(x, y, z);
    }

    public static int unpackX(long packed) {
        return BlockPos.getX(packed);
    }

    public static int unpackY(long packed) {
        return BlockPos.getY(packed);
    }

    public static int unpackZ(long packed) {
        return BlockPos.getZ(packed);
    }

    private static int manhattanDistance(long packedA, long packedB) {
        return Math.abs(BlockPos.getX(packedA) - BlockPos.getX(packedB))
                + Math.abs(BlockPos.getY(packedA) - BlockPos.getY(packedB))
                + Math.abs(BlockPos.getZ(packedA) - BlockPos.getZ(packedB));
    }

    /**
     * Zero-GC packed-long vein BFS using {@link BlockPos#asLong}, {@link LongRingQueue}, and
     * {@link PackedPosSet}. Writes up to {@code min(maxBlocks, outBuffer.length)} matched packed
     * coordinates sorted nearest-first (with top-down Y tie-breaking) into {@code outBuffer} and
     * returns the number of matched blocks.
     */
    public static int findVeinPacked(
            int seedX,
            int seedY,
            int seedZ,
            int maxBlocks,
            boolean diagonal,
            int minY,
            int maxY,
            LongPredicate matches,
            long[] outBuffer
    ) {
        if (matches == null || outBuffer == null || outBuffer.length == 0 || maxBlocks <= 0) {
            return 0;
        }
        if (seedY < minY || seedY > maxY) {
            return 0;
        }
        int cap = Math.min(maxBlocks, outBuffer.length);
        long seedPacked = BlockPos.asLong(seedX, seedY, seedZ);
        if (!matches.test(seedPacked)) {
            return 0;
        }

        VeinBfsScratch scratch = VEIN_SCRATCH.get();
        boolean pooled = !scratch.inUse;
        if (pooled) {
            scratch.inUse = true;
        } else {
            scratch = new VeinBfsScratch();
        }
        try {
            scratch.reset();
            LongRingQueue queue = scratch.queue;
            PackedPosSet visited = scratch.visited;

            visited.add(seedPacked);
            scratch.appendResult(seedPacked, 0L);
            if (cap == 1) {
                outBuffer[0] = seedPacked;
                return 1;
            }
            queue.push(seedPacked);

            final int[] dxs = diagonal ? DIAG_DX : ADJ_DX;
            final int[] dys = diagonal ? DIAG_DY : ADJ_DY;
            final int[] dzs = diagonal ? DIAG_DZ : ADJ_DZ;
            final int dirCount = dxs.length;

            while (!queue.isEmpty() && scratch.count < cap) {
                long cur = queue.poll();
                int cx = BlockPos.getX(cur);
                int cy = BlockPos.getY(cur);
                int cz = BlockPos.getZ(cur);

                for (int i = 0; i < dirCount; i++) {
                    int ny = cy + dys[i];
                    if (ny < minY || ny > maxY) {
                        continue;
                    }
                    int nx = cx + dxs[i];
                    int nz = cz + dzs[i];
                    long np = BlockPos.asLong(nx, ny, nz);
                    if (!visited.add(np)) {
                        continue;
                    }
                    if (!matches.test(np)) {
                        continue;
                    }
                    long ddx = (long) nx - seedX;
                    long ddy = (long) ny - seedY;
                    long ddz = (long) nz - seedZ;
                    scratch.appendResult(np, ddx * ddx + ddy * ddy + ddz * ddz);
                    if (scratch.count >= cap) {
                        break;
                    }
                    queue.push(np);
                }
            }

            int found = scratch.count;
            sortPackedByDistanceAndTopDown(scratch.results, scratch.distSqr, found);
            System.arraycopy(scratch.results, 0, outBuffer, 0, found);
            return found;
        } finally {
            if (pooled) {
                scratch.inUse = false;
            }
        }
    }

    /**
     * Pure-Java vein-grouping BFS over a {@link BlockClassifier}, automatically grouping stone and
     * deepslate variants of the same ore (e.g. {@code iron_ore} + {@code deepslate_iron_ore}).
     */
    public static long[] findVeinPacked(
            int seedX,
            int seedY,
            int seedZ,
            int maxBlocks,
            boolean diagonal,
            int minY,
            int maxY,
            BlockClassifier world
    ) {
        if (world == null || maxBlocks <= 0 || seedY < minY || seedY > maxY) {
            return EMPTY_LONG_ARRAY;
        }
        String seedId = world.blockIdAt(seedX, seedY, seedZ);
        if (isAirOrPassableId(seedId) || isLavaId(seedId) || isWaterId(seedId)) {
            return EMPTY_LONG_ARRAY;
        }
        int cap = Math.clamp(maxBlocks, 1, MAX_VEIN_BLOCKS);
        long[] buf = new long[cap];
        int found = findVeinPacked(seedX, seedY, seedZ, cap, diagonal, minY, maxY,
                packed -> areSameVeinId(seedId, world.blockIdAt(
                        BlockPos.getX(packed), BlockPos.getY(packed), BlockPos.getZ(packed))),
                buf);
        return found == cap ? buf : Arrays.copyOf(buf, found);
    }

    /**
     * Partitions a set of packed block coordinates into connected vein clusters using
     * {@link LongRingQueue} and {@link PackedPosSet} without allocating any {@link BlockPos}.
     */
    public static List<long[]> groupConnectedVeinsPacked(long[] candidatePositions, boolean diagonal) {
        if (candidatePositions == null || candidatePositions.length == 0) {
            return List.of();
        }
        VeinBfsScratch scratch = VEIN_SCRATCH.get();
        boolean pooled = !scratch.inUse;
        if (pooled) {
            scratch.inUse = true;
        } else {
            scratch = new VeinBfsScratch();
        }
        try {
            scratch.reset();
            PackedPosSet membership = scratch.membership;
            membership.clear();
            for (long p : candidatePositions) {
                membership.add(p);
            }

            PackedPosSet visited = scratch.visited;
            LongRingQueue queue = scratch.queue;
            final int[] dxs = diagonal ? DIAG_DX : ADJ_DX;
            final int[] dys = diagonal ? DIAG_DY : ADJ_DY;
            final int[] dzs = diagonal ? DIAG_DZ : ADJ_DZ;
            final int dirCount = dxs.length;

            List<long[]> groups = new ArrayList<>();
            for (long seed : candidatePositions) {
                if (!visited.add(seed)) {
                    continue;
                }
                int sx = BlockPos.getX(seed);
                int sy = BlockPos.getY(seed);
                int sz = BlockPos.getZ(seed);
                scratch.count = 0;
                queue.clear();
                scratch.appendResult(seed, 0L);
                queue.push(seed);

                while (!queue.isEmpty()) {
                    long cur = queue.poll();
                    int cx = BlockPos.getX(cur);
                    int cy = BlockPos.getY(cur);
                    int cz = BlockPos.getZ(cur);
                    for (int i = 0; i < dirCount; i++) {
                        long np = BlockPos.asLong(cx + dxs[i], cy + dys[i], cz + dzs[i]);
                        if (!membership.contains(np) || !visited.add(np)) {
                            continue;
                        }
                        long ddx = (long) (cx + dxs[i]) - sx;
                        long ddy = (long) (cy + dys[i]) - sy;
                        long ddz = (long) (cz + dzs[i]) - sz;
                        scratch.appendResult(np, ddx * ddx + ddy * ddy + ddz * ddz);
                        queue.push(np);
                    }
                }
                sortPackedByDistanceAndTopDown(scratch.results, scratch.distSqr, scratch.count);
                groups.add(Arrays.copyOf(scratch.results, scratch.count));
            }
            return groups;
        } finally {
            if (pooled) {
                scratch.inUse = false;
            }
        }
    }

    /** Zero-allocation in-place sort by ascending {@code distSqr}, breaking ties top-down (higher Y first). */
    private static void sortPackedByDistanceAndTopDown(long[] packed, long[] dist, int len) {
        if (len <= 1) {
            return;
        }
        if (len <= 96) {
            insertionSortPacked(packed, dist, 0, len - 1);
        } else {
            quickSortPacked(packed, dist, 0, len - 1);
        }
    }

    private static boolean comesBefore(long distA, long packedA, long distB, long packedB) {
        if (distA != distB) {
            return distA < distB;
        }
        return BlockPos.getY(packedA) > BlockPos.getY(packedB);
    }

    private static void insertionSortPacked(long[] packed, long[] dist, int lo, int hi) {
        for (int i = lo + 1; i <= hi; i++) {
            long kp = packed[i];
            long kd = dist[i];
            int j = i - 1;
            while (j >= lo && comesBefore(kd, kp, dist[j], packed[j])) {
                packed[j + 1] = packed[j];
                dist[j + 1] = dist[j];
                j--;
            }
            packed[j + 1] = kp;
            dist[j + 1] = kd;
        }
    }

    private static void quickSortPacked(long[] packed, long[] dist, int lo, int hi) {
        while (hi - lo > 24) {
            int mid = (lo + hi) >>> 1;
            long pivotP = packed[mid];
            long pivotD = dist[mid];
            int i = lo;
            int j = hi;
            while (i <= j) {
                while (comesBefore(dist[i], packed[i], pivotD, pivotP)) {
                    i++;
                }
                while (comesBefore(pivotD, pivotP, dist[j], packed[j])) {
                    j--;
                }
                if (i <= j) {
                    long tp = packed[i]; packed[i] = packed[j]; packed[j] = tp;
                    long td = dist[i]; dist[i] = dist[j]; dist[j] = td;
                    i++;
                    j--;
                }
            }
            if (j - lo < hi - i) {
                if (lo < j) quickSortPacked(packed, dist, lo, j);
                lo = i;
            } else {
                if (i < hi) quickSortPacked(packed, dist, i, hi);
                hi = j;
            }
        }
        if (lo < hi) {
            insertionSortPacked(packed, dist, lo, hi);
        }
    }

    /**
     * Pure-logic policy deciding whether to place a torch in a dark tunnel.
     * Triggers at scheduled intervals when {@code blockLight < 8}, immediately in pitch-dark tunnels
     * ({@code blockLight <= CRITICAL_DARK_LIGHT_THRESHOLD}) once minimal spacing is met, or when
     * overdue after a skipped/air scheduled anchor.
     */
    public static boolean shouldPlaceTorch(
            boolean placeTorchesEnabled,
            int blockLight,
            boolean isScheduledAnchor,
            int blocksSinceLastTorch,
            int torchInterval,
            boolean hasTorches
    ) {
        if (!placeTorchesEnabled || !hasTorches || blockLight > DEFAULT_DARK_LIGHT_THRESHOLD) {
            return false;
        }
        int interval = Math.clamp(torchInterval, 1, 64);
        if (isScheduledAnchor) {
            return true;
        }
        int minDarkSpacing = Math.min(4, Math.max(2, interval / 2));
        if (blockLight <= CRITICAL_DARK_LIGHT_THRESHOLD && blocksSinceLastTorch >= minDarkSpacing) {
            return true;
        }
        return blocksSinceLastTorch >= interval;
    }

    /** Packed-long tunnel geometry helper ({@code 1x2} or {@code 3x3}) allocating a single {@code long[]}. */
    public static long[] computeTunnelPacked(
            BlockPos startFeet,
            Direction direction,
            int length,
            boolean threeByThree
    ) {
        if (startFeet == null) {
            return EMPTY_LONG_ARRAY;
        }
        Direction fwd = (direction == null || direction.getAxis() == Direction.Axis.Y)
                ? Direction.NORTH
                : direction;
        int clampedLen = Math.clamp(length, 1, MAX_TUNNEL_LENGTH);
        int fx = fwd.getStepX();
        int fz = fwd.getStepZ();
        int rx = -fz;
        int rz = fx;
        int sx = startFeet.getX();
        int sy = startFeet.getY();
        int sz = startFeet.getZ();

        int perStep = threeByThree ? 9 : 2;
        long[] out = new long[clampedLen * perStep];
        int idx = 0;
        for (int step = 1; step <= clampedLen; step++) {
            int cx = sx + fx * step;
            int cz = sz + fz * step;
            if (threeByThree) {
                for (int dy = 2; dy >= 0; dy--) {
                    int y = sy + dy;
                    out[idx++] = BlockPos.asLong(cx, y, cz);
                    out[idx++] = BlockPos.asLong(cx - rx, y, cz - rz);
                    out[idx++] = BlockPos.asLong(cx + rx, y, cz + rz);
                }
            } else {
                // Mine head block first so overhead lava/gravel checks fire before opening feet.
                out[idx++] = BlockPos.asLong(cx, sy + 1, cz);
                out[idx++] = BlockPos.asLong(cx, sy, cz);
            }
        }
        return out;
    }

    /** Pure geometry helper computing tunnel break coordinates ({@code 1x2} or {@code 3x3}). */
    public static List<BlockPos> computeTunnelPositions(
            BlockPos startFeet,
            Direction direction,
            int length,
            boolean threeByThree
    ) {
        long[] packed = computeTunnelPacked(startFeet, direction, length, threeByThree);
        if (packed.length == 0) {
            return List.of();
        }
        List<BlockPos> out = new ArrayList<>(packed.length);
        for (long p : packed) {
            out.add(BlockPos.of(p));
        }
        return out;
    }

    /** Packed-long quarry geometry helper in top-down boustrophedon (snake) order. */
    public static long[] computeQuarryPacked(BlockPos cornerA, BlockPos cornerB) {
        if (cornerA == null || cornerB == null) {
            return EMPTY_LONG_ARRAY;
        }
        int minX = Math.min(cornerA.getX(), cornerB.getX());
        int maxX = Math.max(cornerA.getX(), cornerB.getX());
        int minY = Math.min(cornerA.getY(), cornerB.getY());
        int maxY = Math.max(cornerA.getY(), cornerB.getY());
        int minZ = Math.min(cornerA.getZ(), cornerB.getZ());
        int maxZ = Math.max(cornerA.getZ(), cornerB.getZ());

        long vol = (long) (maxX - minX + 1) * (long) (maxY - minY + 1) * (long) (maxZ - minZ + 1);
        int cap = (int) Math.min(MAX_QUARRY_BLOCKS, Math.max(0L, vol));
        if (cap == 0) {
            return EMPTY_LONG_ARRAY;
        }
        long[] out = new long[cap];
        int idx = 0;
        for (int y = maxY; y >= minY && idx < cap; y--) {
            boolean forwardX = true;
            for (int z = minZ; z <= maxZ && idx < cap; z++) {
                if (forwardX) {
                    for (int x = minX; x <= maxX && idx < cap; x++) {
                        out[idx++] = BlockPos.asLong(x, y, z);
                    }
                } else {
                    for (int x = maxX; x >= minX && idx < cap; x--) {
                        out[idx++] = BlockPos.asLong(x, y, z);
                    }
                }
                forwardX = !forwardX;
            }
        }
        return idx == cap ? out : Arrays.copyOf(out, idx);
    }

    /** Pure geometry helper computing quarry coordinates in top-down boustrophedon (snake) order. */
    public static List<BlockPos> computeQuarryPositions(BlockPos cornerA, BlockPos cornerB) {
        long[] packed = computeQuarryPacked(cornerA, cornerB);
        if (packed.length == 0) {
            return List.of();
        }
        List<BlockPos> out = new ArrayList<>(packed.length);
        for (long p : packed) {
            out.add(BlockPos.of(p));
        }
        return out;
    }

    // =========================================================================
    // Live MC 26.4 Safety Evaluation
    // =========================================================================

    private static HazardReport evaluateLiveSafety(Minecraft mc, BlockPos pos, boolean allowWater) {
        if (mc == null || mc.level == null) {
            return new HazardReport(
                    false,
                    List.of(HazardReason.OUT_OF_WORLD),
                    HazardReason.OUT_OF_WORLD.name(),
                    0,
                    "Client level is not loaded");
        }
        return checkBlockSafety(mc.level, pos, allowWater);
    }

    /**
     * Evaluates pre-break safety directly against a live MC 26.4 {@link Level}.
     * Uses a zero-allocation {@link BlockPos.MutableBlockPos} + bitmask fast path on safe blocks.
     */
    public static HazardReport checkBlockSafety(Level level, BlockPos pos, boolean allowWater) {
        if (level == null || pos == null) {
            return new HazardReport(
                    false,
                    List.of(HazardReason.OUT_OF_WORLD),
                    HazardReason.OUT_OF_WORLD.name(),
                    0,
                    "Level or target position is null");
        }
        return checkBlockSafety(level, pos.getX(), pos.getY(), pos.getZ(), allowWater);
    }

    /** Zero-allocation live safety check taking raw block coordinates. */
    public static HazardReport checkBlockSafety(Level level, int x, int y, int z, boolean allowWater) {
        if (level == null) {
            return new HazardReport(
                    false,
                    List.of(HazardReason.OUT_OF_WORLD),
                    HazardReason.OUT_OF_WORLD.name(),
                    0,
                    "Level is null");
        }
        BlockPos.MutableBlockPos cursor = SCRATCH_POS.get();
        cursor.set(x, y, z);
        if (!level.isInWorldBounds(cursor) || !level.isLoaded(cursor)) {
            return new HazardReport(
                    false,
                    List.of(HazardReason.OUT_OF_WORLD),
                    HazardReason.OUT_OF_WORLD.name(),
                    0,
                    "Position is outside world bounds or chunk not loaded");
        }

        int mask = 0;
        BlockState targetState = level.getBlockState(cursor);
        if (targetState.getDestroySpeed(level, cursor) < 0.0f || isUnbreakableState(targetState)) {
            mask |= HAZARD_UNBREAKABLE;
        }

        // 1. All 6 adjacent faces (zero BlockPos allocation)
        for (int i = 0; i < 6; i++) {
            cursor.set(x + ADJ_DX[i], y + ADJ_DY[i], z + ADJ_DZ[i]);
            if (!level.isInWorldBounds(cursor)) {
                continue;
            }
            if (!level.isLoaded(cursor)) {
                mask |= HAZARD_OUT_OF_WORLD;
                continue;
            }
            BlockState ns = level.getBlockState(cursor);
            FluidState nf = ns.getFluidState();
            if (isLavaState(ns, nf)) {
                mask |= HAZARD_LAVA_ADJACENT;
                if (ADJ_DY[i] == 1) {
                    mask |= HAZARD_LAVA_ABOVE;
                } else if (ADJ_DY[i] == -1) {
                    mask |= HAZARD_LAVA_BELOW;
                }
            } else if (isWaterState(ns, nf)) {
                mask |= HAZARD_WATER_BREACH;
            } else if (ns.is(Blocks.FIRE) || ns.is(Blocks.SOUL_FIRE)) {
                mask |= HAZARD_FIRE_ADJACENT;
            }
        }

        // 2. Overhead column 3 blocks up
        for (int dy = 1; dy <= DEFAULT_OVERHEAD_CHECK; dy++) {
            cursor.set(x, y + dy, z);
            if (!level.isInWorldBounds(cursor)) {
                break;
            }
            if (!level.isLoaded(cursor)) {
                mask |= HAZARD_OUT_OF_WORLD;
                break;
            }
            BlockState as = level.getBlockState(cursor);
            FluidState af = as.getFluidState();
            if (isLavaState(as, af)) {
                mask |= HAZARD_LAVA_ABOVE;
            } else if (isWaterState(as, af)) {
                mask |= HAZARD_WATER_BREACH;
            } else if (isFallingState(as)) {
                mask |= HAZARD_OVERHEAD_GRAVEL;
            }
        }

        // 3. Underfoot column 4 blocks down
        int dropDepth = 0;
        boolean hitSolidFloor = false;
        for (int dy = 1; dy <= DEFAULT_UNDERFOOT_CHECK; dy++) {
            cursor.set(x, y - dy, z);
            if (!level.isInWorldBounds(cursor)) {
                if (!hitSolidFloor) {
                    mask |= HAZARD_VOID_BELOW;
                }
                break;
            }
            if (!level.isLoaded(cursor)) {
                mask |= HAZARD_OUT_OF_WORLD;
                break;
            }
            BlockState bs = level.getBlockState(cursor);
            FluidState bf = bs.getFluidState();
            if (isLavaState(bs, bf)) {
                if (!hitSolidFloor) {
                    mask |= HAZARD_LAVA_BELOW;
                }
                break;
            }
            if (isWaterState(bs, bf)) {
                break;
            }
            if (bs.isAir() || bs.canBeReplaced() || bs.is(Blocks.FIRE) || bs.is(Blocks.SOUL_FIRE)) {
                if (!hitSolidFloor) {
                    dropDepth++;
                }
            } else {
                hitSolidFloor = true;
                break;
            }
        }
        if (!hitSolidFloor && dropDepth >= DEFAULT_UNDERFOOT_CHECK) {
            mask |= HAZARD_VOID_BELOW;
        }

        if (mask == 0) {
            return safeReportForDrop(dropDepth);
        }

        // Detailed diagnostic path (only runs on actual hazards).
        List<HazardReason> reasons = reasonsFromMask(mask);
        List<String> notes = new ArrayList<>(4);
        if ((mask & HAZARD_UNBREAKABLE) != 0) {
            notes.add("unbreakable block (" + blockId(targetState.getBlock()) + ")");
        }
        if ((mask & (HAZARD_LAVA_ADJACENT | HAZARD_WATER_BREACH | HAZARD_FIRE_ADJACENT | HAZARD_OUT_OF_WORLD)) != 0) {
            for (int i = 0; i < 6; i++) {
                cursor.set(x + ADJ_DX[i], y + ADJ_DY[i], z + ADJ_DZ[i]);
                if (!level.isInWorldBounds(cursor)) {
                    continue;
                }
                if (!level.isLoaded(cursor)) {
                    notes.add("unloaded neighbor (" + ADJ_DX[i] + "," + ADJ_DY[i] + "," + ADJ_DZ[i] + ")");
                    continue;
                }
                BlockState ns = level.getBlockState(cursor);
                FluidState nf = ns.getFluidState();
                if (isLavaState(ns, nf)) {
                    notes.add("lava adjacent at (" + cursor.getX() + "," + cursor.getY() + "," + cursor.getZ() + ")");
                } else if (isWaterState(ns, nf)) {
                    notes.add("water adjacent at (" + cursor.getX() + "," + cursor.getY() + "," + cursor.getZ() + ")");
                } else if (ns.is(Blocks.FIRE) || ns.is(Blocks.SOUL_FIRE)) {
                    notes.add("fire adjacent at (" + cursor.getX() + "," + cursor.getY() + "," + cursor.getZ() + ")");
                }
            }
        }
        if ((mask & (HAZARD_LAVA_ABOVE | HAZARD_WATER_BREACH | HAZARD_OVERHEAD_GRAVEL)) != 0) {
            for (int dy = 1; dy <= DEFAULT_OVERHEAD_CHECK; dy++) {
                cursor.set(x, y + dy, z);
                if (!level.isInWorldBounds(cursor) || !level.isLoaded(cursor)) {
                    break;
                }
                BlockState as = level.getBlockState(cursor);
                FluidState af = as.getFluidState();
                if (isLavaState(as, af)) {
                    notes.add("lava " + dy + " block(s) above");
                } else if (isWaterState(as, af)) {
                    notes.add("water " + dy + " block(s) above");
                } else if (isFallingState(as)) {
                    notes.add("falling block " + dy + " block(s) above (" + blockId(as.getBlock()) + ")");
                }
            }
        }
        if ((mask & HAZARD_VOID_BELOW) != 0) {
            notes.add("open drop or world bottom >= " + Math.max(dropDepth, 1) + " block(s) below");
        }
        if ((mask & HAZARD_LAVA_BELOW) != 0) {
            notes.add("open lava below target");
        }

        return buildReport(reasons, dropDepth, notes, allowWater);
    }

    /**
     * Instant live lookahead across the next {@code 1..lookaheadSteps} slices of a tunnel.
     * Allocates 0 bytes when the upcoming corridor is clear.
     */
    public static LookaheadReport checkTunnelLookahead(
            Level level,
            BlockPos fromFeet,
            Direction direction,
            int lookaheadSteps,
            boolean threeByThree,
            boolean allowWater
    ) {
        if (level == null || fromFeet == null || lookaheadSteps <= 0) {
            return LookaheadReport.CLEAR;
        }
        Direction fwd = (direction == null || direction.getAxis() == Direction.Axis.Y)
                ? Direction.NORTH
                : direction;
        int steps = Math.clamp(lookaheadSteps, 1, 16);
        int fx = fwd.getStepX();
        int fz = fwd.getStepZ();
        int rx = -fz;
        int rz = fx;
        int sx = fromFeet.getX();
        int sy = fromFeet.getY();
        int sz = fromFeet.getZ();

        for (int step = 1; step <= steps; step++) {
            int cx = sx + fx * step;
            int cz = sz + fz * step;
            if (threeByThree) {
                for (int dy = 2; dy >= 0; dy--) {
                    for (int side = -1; side <= 1; side++) {
                        int bx = cx + rx * side;
                        int by = sy + dy;
                        int bz = cz + rz * side;
                        HazardReport r = checkBlockSafety(level, bx, by, bz, allowWater);
                        if (!isSafeToBreak(r)) {
                            return new LookaheadReport(false, step, bx, by, bz, r);
                        }
                    }
                }
            } else {
                for (int dy = 1; dy >= 0; dy--) {
                    int by = sy + dy;
                    HazardReport r = checkBlockSafety(level, cx, by, cz, allowWater);
                    if (!isSafeToBreak(r)) {
                        return new LookaheadReport(false, step, cx, by, cz, r);
                    }
                }
            }
        }
        return LookaheadReport.CLEAR;
    }

    private static boolean isUnbreakableState(BlockState state) {
        Block block = state.getBlock();
        if (block == Blocks.REINFORCED_DEEPSLATE
                || block == Blocks.BEDROCK
                || block == Blocks.BARRIER) {
            return true;
        }
        Identifier key = BuiltInRegistries.BLOCK.getKey(block);
        if (key == null) {
            return false;
        }
        String path = key.getPath();
        return isUnbreakableId(path);
    }

    @SuppressWarnings("deprecation")
    private static boolean isLavaState(BlockState state, FluidState fluid) {
        if (state.is(Blocks.LAVA)) {
            return true;
        }
        if (fluid.isEmpty()) {
            return false;
        }
        if (fluid.is(FluidTags.LAVA)) {
            return true;
        }
        Identifier key = BuiltInRegistries.FLUID.getKey(fluid.getType());
        if (key == null) {
            return false;
        }
        String path = key.getPath();
        return "lava".equals(path) || "flowing_lava".equals(path);
    }

    @SuppressWarnings("deprecation")
    private static boolean isWaterState(BlockState state, FluidState fluid) {
        if (state.is(Blocks.WATER)) {
            return true;
        }
        if (fluid.isEmpty()) {
            return false;
        }
        if (fluid.is(FluidTags.WATER)) {
            return true;
        }
        Identifier key = BuiltInRegistries.FLUID.getKey(fluid.getType());
        if (key == null) {
            return false;
        }
        String path = key.getPath();
        return "water".equals(path) || "flowing_water".equals(path);
    }

    private static boolean isFallingState(BlockState state) {
        Block block = state.getBlock();
        if (block instanceof FallingBlock || state.is(Blocks.POINTED_DRIPSTONE)) {
            return true;
        }
        Identifier key = BuiltInRegistries.BLOCK.getKey(block);
        if (key == null) {
            return false;
        }
        String path = key.getPath();
        return isFallingPath(path, 0, path.length());
    }

    /** Resolves paired stone/deepslate ore block once per vein BFS for O(1) reference comparison. */
    private static Block resolvePairedOreBlock(Block seedBlock) {
        Identifier key = BuiltInRegistries.BLOCK.getKey(seedBlock);
        if (key == null) {
            return null;
        }
        String path = key.getPath();
        if (!path.endsWith("_ore")) {
            return null;
        }
        String altPath = path.startsWith("deepslate_") ? path.substring(10) : "deepslate_" + path;
        Identifier altId = Identifier.tryBuild(key.getNamespace(), altPath);
        if (altId == null || !BuiltInRegistries.BLOCK.containsKey(altId)) {
            return null;
        }
        Block alt = BuiltInRegistries.BLOCK.getValue(altId);
        return (alt != null && alt != Blocks.AIR && alt != seedBlock) ? alt : null;
    }

    private static String blockId(Block block) {
        Identifier key = BuiltInRegistries.BLOCK.getKey(block);
        return key != null ? key.toString() : "minecraft:air";
    }

    private static String itemId(Item item) {
        Identifier key = BuiltInRegistries.ITEM.getKey(item);
        return key != null ? key.toString() : "minecraft:air";
    }

    // =========================================================================
    // MindTask Lifecycle
    // =========================================================================

    @Override
    public String id() {
        return id;
    }

    @Override
    public String type() {
        return TASK_TYPE;
    }

    @Override
    public Status status() {
        return status;
    }

    @Override
    public double progress() {
        int total = totalPlanned;
        if (status == Status.SUCCEEDED) {
            return 1.0;
        }
        if (total <= 0) {
            return 0.0;
        }
        return Math.max(0.0, Math.min(1.0, (double) cursor / total));
    }

    @Override
    public String errorMessage() {
        return errorMessage;
    }

    @Override
    public JsonObject resultJson() {
        JsonObject o = new JsonObject();
        o.addProperty("mode", mode.name());
        o.addProperty("totalPlanned", totalPlanned);
        o.addProperty("cursor", cursor);
        o.addProperty("blocksBroken", blocksBroken);
        o.addProperty("sealsPlaced", sealsPlaced);
        o.addProperty("torchesPlaced", torchesPlaced);
        o.addProperty("ticks", totalTicks);
        o.addProperty("force", options.force());
        o.addProperty("allowWater", options.allowWater());
        o.addProperty("autoSeal", options.autoSeal());
        o.addProperty("enchantPreference", enchantPreference.name());
        o.addProperty("lastTool", lastToolName);
        if (activeTarget != null) {
            o.addProperty("activeTarget", activeTarget.getX() + "," + activeTarget.getY() + "," + activeTarget.getZ());
        }
        LookaheadReport lr = lastLookahead;
        if (lr != null && !lr.clear()) {
            o.add("lastLookahead", lr.toJson());
        }
        synchronized (stateLock) {
            JsonArray ref = new JsonArray();
            for (JsonObject r : refusedBlocks) {
                ref.add(r.deepCopy());
            }
            o.add("refusedBlocks", ref);
            o.addProperty("refusedCount", refusedBlocks.size());

            JsonArray skip = new JsonArray();
            for (JsonObject s : skippedBlocks) {
                skip.add(s.deepCopy());
            }
            o.add("skippedBlocks", skip);

            JsonArray seals = new JsonArray();
            for (JsonObject s : breachesSealed) {
                seals.add(s.deepCopy());
            }
            o.add("breachesSealed", seals);
        }
        return o;
    }

    @Override
    public void cancel() {
        cancelRequested = true;
        if (status == Status.PENDING || status == Status.RUNNING) {
            status = Status.CANCELLED;
            if (errorMessage.isEmpty()) {
                errorMessage = "Cancelled";
            }
        }
        stopMovementInput();
        SavedDestroyState saved = shieldedDestroy;
        shieldedDestroy = null;
        tryStopDestroyOnClient(context, saved);
    }

    @Override
    public void tick(Minecraft mc) {
        if (cancelRequested || isDone()) {
            cleanup(mc);
            return;
        }
        if (mc == null || mc.player == null || mc.level == null || mc.gameMode == null) {
            fail("NOT_IN_WORLD", "Minecraft player, level, or gameMode is null", mc);
            return;
        }
        LocalPlayer player = mc.player;
        ClientLevel level = mc.level;
        MultiPlayerGameMode gameMode = mc.gameMode;

        if (player.isSpectator()) {
            fail("SPECTATOR_MODE", "Cannot mine while in spectator mode", mc);
            return;
        }

        if (status == Status.PENDING) {
            status = Status.RUNNING;
        }

        totalTicks++;
        if (totalTicks > maxTotalTicks) {
            fail("TASK_TIMEOUT", "SafeMinerTask exceeded max total ticks (" + maxTotalTicks + ")", mc);
            return;
        }

        switch (phase) {
            case INIT -> initTargets(mc, player, level);
            case WAIT_TOOL_SWAP -> {
                if (lastToolSwapHotbarSlot >= 0) {
                    player.getInventory().setSelectedSlot(lastToolSwapHotbarSlot);
                    lastToolSwapHotbarSlot = -1;
                }
                if (--waitTicks <= 0) {
                    phase = Phase.MINING;
                }
            }
            case COLLECT_DROPS -> tickCollectDrops(mc, player, level);
            case MINING -> tickMining(mc, player, level, gameMode);
        }
    }

    // =========================================================================
    // Initialization & Planning
    // =========================================================================

    private void initTargets(Minecraft mc, LocalPlayer player, ClientLevel level) {
        targetPacked = EMPTY_LONG_ARRAY;
        targetCount = 0;
        torchAnchorsPacked.clear();
        lastTorchPosPacked = Long.MIN_VALUE;
        lastLookaheadWarnedPacked = Long.MIN_VALUE;
        lastLookahead = LookaheadReport.CLEAR;

        switch (mode) {
            case SINGLE -> {
                if (originPos != null) {
                    targetPacked = new long[]{originPos.asLong()};
                    targetCount = 1;
                }
            }
            case VEIN -> {
                if (originPos != null) {
                    targetPacked = floodFillVeinPacked(level, originPos, options.maxVeinBlocks(), options.diagonalVein());
                    targetCount = targetPacked.length;
                }
            }
            case TUNNEL -> {
                BlockPos startFeet = originPos != null ? originPos : player.blockPosition();
                Direction dir = options.tunnelDirection() != null
                        ? options.tunnelDirection()
                        : Direction.fromYRot(player.getYRot());
                if (dir.getAxis() == Direction.Axis.Y) {
                    dir = Direction.NORTH;
                }
                tunnelHeading = dir;
                tunnelFloorY = startFeet.getY();
                targetPacked = computeTunnelPacked(startFeet, dir, options.tunnelLength(), options.threeByThree());
                targetCount = targetPacked.length;
                if (options.placeTorches()) {
                    int fx = dir.getStepX();
                    int fz = dir.getStepZ();
                    int sx = startFeet.getX();
                    int sy = startFeet.getY();
                    int sz = startFeet.getZ();
                    for (int step = options.torchInterval(); step <= options.tunnelLength(); step += options.torchInterval()) {
                        torchAnchorsPacked.add(BlockPos.asLong(sx + fx * step, sy, sz + fz * step));
                    }
                }
            }
            case QUARRY -> {
                if (originPos != null && cornerB != null) {
                    targetPacked = computeQuarryPacked(originPos, cornerB);
                    targetCount = targetPacked.length;
                }
            }
        }

        totalPlanned = targetCount;
        cursor = 0;
        maxTotalTicks = Math.clamp(Math.max(1200, totalPlanned * (options.maxBlockTicks() + 40)), 1200, DEFAULT_MAX_TOTAL_TICKS);

        if (targetCount == 0) {
            fail("NO_TARGETS", "No valid target blocks found for mode " + mode.name(), mc);
            return;
        }
        publishMineEvent("start", "INFO", buildProgressPayload("Started " + mode.name() + " with " + totalPlanned + " target(s)"));
        phase = Phase.MINING;
        tickMining(mc, player, level, mc.gameMode);
    }

    /**
     * Fast live vein-grouping BFS using packed {@code long} coordinates ({@link BlockPos#asLong}),
     * reusable {@link BlockPos.MutableBlockPos}, {@link LongRingQueue}, and {@link PackedPosSet}.
     * Automatically groups paired stone/deepslate ore variants (e.g. iron_ore + deepslate_iron_ore).
     */
    private static long[] floodFillVeinPacked(Level level, BlockPos seed, int maxBlocks, boolean diagonal) {
        if (level == null || seed == null || !level.isInWorldBounds(seed) || !level.isLoaded(seed)) {
            return EMPTY_LONG_ARRAY;
        }
        BlockState seedState = level.getBlockState(seed);
        FluidState seedFluid = seedState.getFluidState();
        if (seedState.isAir() || isLavaState(seedState, seedFluid) || isWaterState(seedState, seedFluid)) {
            return EMPTY_LONG_ARRAY;
        }
        final Block targetBlock = seedState.getBlock();
        final Block pairedOreBlock = resolvePairedOreBlock(targetBlock);
        final int cap = Math.clamp(maxBlocks, 1, MAX_VEIN_BLOCKS);
        final int seedX = seed.getX();
        final int seedY = seed.getY();
        final int seedZ = seed.getZ();

        VeinBfsScratch scratch = VEIN_SCRATCH.get();
        boolean pooled = !scratch.inUse;
        if (pooled) {
            scratch.inUse = true;
        } else {
            scratch = new VeinBfsScratch();
        }
        try {
            scratch.reset();
            LongRingQueue queue = scratch.queue;
            PackedPosSet visited = scratch.visited;
            BlockPos.MutableBlockPos probe = scratch.cursorPos;

            long seedPacked = BlockPos.asLong(seedX, seedY, seedZ);
            visited.add(seedPacked);
            scratch.appendResult(seedPacked, 0L);
            if (cap == 1) {
                return new long[]{seedPacked};
            }
            queue.push(seedPacked);

            final int[] dxs = diagonal ? DIAG_DX : ADJ_DX;
            final int[] dys = diagonal ? DIAG_DY : ADJ_DY;
            final int[] dzs = diagonal ? DIAG_DZ : ADJ_DZ;
            final int dirCount = dxs.length;

            while (!queue.isEmpty() && scratch.count < cap) {
                long cur = queue.poll();
                int cx = BlockPos.getX(cur);
                int cy = BlockPos.getY(cur);
                int cz = BlockPos.getZ(cur);

                for (int i = 0; i < dirCount; i++) {
                    int nx = cx + dxs[i];
                    int ny = cy + dys[i];
                    int nz = cz + dzs[i];
                    long np = BlockPos.asLong(nx, ny, nz);
                    if (!visited.add(np)) {
                        continue;
                    }
                    probe.set(nx, ny, nz);
                    if (!level.isInWorldBounds(probe) || !level.isLoaded(probe)) {
                        continue;
                    }
                    Block nb = level.getBlockState(probe).getBlock();
                    if (nb != targetBlock && nb != pairedOreBlock) {
                        continue;
                    }
                    long ddx = (long) nx - seedX;
                    long ddy = (long) ny - seedY;
                    long ddz = (long) nz - seedZ;
                    scratch.appendResult(np, ddx * ddx + ddy * ddy + ddz * ddz);
                    if (scratch.count >= cap) {
                        break;
                    }
                    queue.push(np);
                }
            }

            int found = scratch.count;
            sortPackedByDistanceAndTopDown(scratch.results, scratch.distSqr, found);
            return Arrays.copyOf(scratch.results, found);
        } finally {
            if (pooled) {
                scratch.inUse = false;
            }
        }
    }

    // =========================================================================
    // Active Mining Loop
    // =========================================================================

    private void tickMining(Minecraft mc, LocalPlayer player, ClientLevel level, MultiPlayerGameMode gameMode) {
        if (activeTarget == null) {
            while (cursor < targetCount) {
                long candidatePacked = targetPacked[cursor];
                int cx = BlockPos.getX(candidatePacked);
                int cy = BlockPos.getY(candidatePacked);
                int cz = BlockPos.getZ(candidatePacked);
                tickCursorPos.set(cx, cy, cz);

                if (!level.isInWorldBounds(tickCursorPos) || !level.isLoaded(tickCursorPos)) {
                    recordSkipped(tickCursorPos, "OUT_OF_WORLD");
                    cursor++;
                    continue;
                }
                BlockState cs = level.getBlockState(tickCursorPos);
                FluidState cf = cs.getFluidState();
                if (cs.isAir() || cs.canBeReplaced() || isLavaState(cs, cf) || isWaterState(cs, cf)) {
                    if (options.autoSeal() && (isLavaState(cs, cf) || (!options.allowWater() && isWaterState(cs, cf)))) {
                        trySealBreach(mc, player, level, gameMode, tickCursorPos.immutable(), isLavaState(cs, cf) ? "LAVA" : "WATER");
                    }
                    cursor++;
                    continue;
                }

                HazardReport report = checkBlockSafety(level, cx, cy, cz, options.allowWater());
                if (!options.force() && !isSafeToBreak(report)) {
                    recordRefused(tickCursorPos, report);
                    if (mode == Mode.SINGLE) {
                        fail("UNSAFE_BREAK:" + report.primaryReason(),
                                "Refused to break (" + cx + "," + cy + "," + cz
                                        + "): " + report.detail(),
                                mc);
                        return;
                    }
                    cursor++;
                    continue;
                }

                activeTarget = BlockPos.of(candidatePacked);
                activeOriginalBlock = cs.getBlock();
                activeFace = chooseMiningFace(player.getEyePosition(), activeTarget);
                destroyStarted = false;
                activeBlockTicks = 0;
                approachTicks = 0;
                movementStuckTicks = 0;
                lastStandingCheckPos = player.blockPosition();

                // Instant tunnel lookahead warning (zero-alloc when corridor ahead is clear).
                if (mode == Mode.TUNNEL && !options.force() && cy == tunnelFloorY) {
                    LookaheadReport lr = checkTunnelLookahead(
                            level, activeTarget, tunnelHeading, DEFAULT_LOOKAHEAD_STEPS,
                            options.threeByThree(), options.allowWater());
                    lastLookahead = lr;
                    if (!lr.clear()) {
                        long hazardKey = BlockPos.asLong(lr.hazardX(), lr.hazardY(), lr.hazardZ());
                        if (hazardKey != lastLookaheadWarnedPacked) {
                            lastLookaheadWarnedPacked = hazardKey;
                            publishMineEvent("lookahead_hazard", "WARN", lr.toJson());
                        }
                    }
                }
                break;
            }

            if (activeTarget == null) {
                finishAll(mc);
                return;
            }
        }

        // Target already broken/cleared externally or by creative instant break?
        BlockState currentState = level.getBlockState(activeTarget);
        FluidState currentFluid = currentState.getFluidState();
        if (currentState.isAir() || isLavaState(currentState, currentFluid)
                || isWaterState(currentState, currentFluid)
                || (destroyStarted && activeOriginalBlock != null && !currentState.is(activeOriginalBlock))) {
            onTargetBroken(mc, player, level, gameMode, activeTarget);
            return;
        }

        // Mid-mine hazard recheck (0 B/tick when safe; instant reaction to flowing lava/shifting gravel)
        if (!options.force()) {
            HazardReport midReport = checkBlockSafety(
                    level, activeTarget.getX(), activeTarget.getY(), activeTarget.getZ(), options.allowWater());
            if (!isSafeToBreak(midReport)) {
                abortDestroyCleanly(gameMode);
                stopMovementInput();
                recordRefused(activeTarget, midReport);
                if (mode == Mode.SINGLE) {
                    fail("UNSAFE_BREAK:" + midReport.primaryReason(),
                            "Aborted break due to emergent hazard: " + midReport.detail(), mc);
                    return;
                }
                resetActiveTarget();
                cursor++;
                return;
            }
        }

        // Reach check & approach
        if (!isWithinReach(player, activeTarget)) {
            if (destroyStarted || shieldedDestroy != null) {
                abortDestroyCleanly(gameMode);
                destroyStarted = false;
            }
            approachTicks++;
            if (approachTicks > DEFAULT_APPROACH_TICKS) {
                recordSkipped(activeTarget, "OUT_OF_REACH");
                stopMovementInput();
                if (mode == Mode.SINGLE) {
                    fail("OUT_OF_REACH", "Target block is out of reach and could not approach safely", mc);
                    return;
                }
                resetActiveTarget();
                cursor++;
                return;
            }
            moveToward(player, level, activeTarget.getX() + 0.5, activeTarget.getY(), activeTarget.getZ() + 0.5);
            return;
        }
        stopMovementInput();

        // Tool selection (smart fortune/silk/efficiency + durability guard + ContainerInput.SWAP)
        ToolSelection tool = selectAndEquipBestTool(mc, player, gameMode, currentState);
        if (tool.swappedFromInventory) {
            abortDestroyCleanly(gameMode);
            destroyStarted = false;
            lastToolSwapHotbarSlot = tool.hotbarSlot;
            waitTicks = 1;
            phase = Phase.WAIT_TOOL_SWAP;
            return;
        }
        if (tool.missingCorrectTool && !options.force()) {
            abortDestroyCleanly(gameMode);
            String detail = tool.missingDetail != null && !tool.missingDetail.isEmpty()
                    ? tool.missingDetail
                    : describeMissingTool(blockId(currentState.getBlock()), false, false, options.minDurabilityReserve());
            recordRefused(activeTarget, new HazardReport(
                    false,
                    List.of(),
                    "NO_SUITABLE_TOOL",
                    0,
                    detail));
            if (mode == Mode.SINGLE) {
                fail("NO_SUITABLE_TOOL", detail, mc);
                return;
            }
            resetActiveTarget();
            cursor++;
            return;
        }

        // Aim lock onto visible face center (zero Vec3 allocation)
        activeFace = chooseMiningFace(player.getEyePosition(), activeTarget);
        aimAt(player,
                activeTarget.getX() + 0.5 + activeFace.getStepX() * 0.5,
                activeTarget.getY() + 0.5 + activeFace.getStepY() * 0.5,
                activeTarget.getZ() + 0.5 + activeFace.getStepZ() * 0.5);

        // Restore shielded in-progress break before advancing so Minecraft.continueAttack(false)
        // (unheld keyAttack or unfocused/ungrabbed QA window) cannot abort & reset progress to 0.
        if (shieldedDestroy != null) {
            if (gameMode.isDestroying()) {
                // Another caller (e.g., user holding mouse attack) started breaking; yield cleanly.
                shieldedDestroy = null;
            } else {
                restoreShieldedDestroy(gameMode);
            }
        }

        // Genuine client mining calls
        SwingAnimation swingAnim = player.getItemInHand(InteractionHand.MAIN_HAND)
                .getOrDefault(DataComponents.ATTACK_ANIMATION, SwingAnimation.DEFAULT);
        if (!destroyStarted || !gameMode.isDestroying()) {
            destroyStarted = gameMode.startDestroyBlock(activeTarget, activeFace);
            player.swing(InteractionHand.MAIN_HAND, swingAnim, false);
        } else {
            gameMode.continueDestroyBlock(activeTarget, activeFace);
            player.swing(InteractionHand.MAIN_HAND, swingAnim, false);
        }

        activeBlockTicks++;

        // Re-check instant completion (creative / instamine) or survival completion
        BlockState afterState = level.getBlockState(activeTarget);
        FluidState afterFluid = afterState.getFluidState();
        if (afterState.isAir() || isLavaState(afterState, afterFluid)
                || isWaterState(afterState, afterFluid)
                || (activeOriginalBlock != null && !afterState.is(activeOriginalBlock))) {
            onTargetBroken(mc, player, level, gameMode, activeTarget);
            return;
        }

        if (activeBlockTicks >= options.maxBlockTicks()) {
            abortDestroyCleanly(gameMode);
            recordSkipped(activeTarget, "BLOCK_TIMEOUT");
            if (mode == Mode.SINGLE) {
                fail("BLOCK_TIMEOUT", "Timed out breaking block after " + activeBlockTicks + " ticks", mc);
                return;
            }
            resetActiveTarget();
            cursor++;
            return;
        }

        // Shield active survival break across Minecraft.handleKeybinds() -> continueAttack(false).
        if (gameMode.isDestroying()) {
            boolean screenOpen = mc.gui != null && mc.gui.screen() != null;
            boolean attackDown = mc.options != null && mc.options.keyAttack != null && mc.options.keyAttack.isDown();
            boolean mouseGrabbed = mc.mouseHandler != null && mc.mouseHandler.isMouseGrabbed();
            boolean sameHit = mc.hitResult instanceof BlockHitResult bhr && activeTarget.equals(bhr.getBlockPos());
            if (shouldShieldDestroyProgress(true, screenOpen, attackDown, mouseGrabbed, sameHit)) {
                shieldDestroyFromIdleContinueAttack(gameMode);
            }
        }
    }

    private void onTargetBroken(
            Minecraft mc,
            LocalPlayer player,
            ClientLevel level,
            MultiPlayerGameMode gameMode,
            BlockPos brokenPos
    ) {
        abortDestroyCleanly(gameMode);
        blocksBroken++;
        lastPickupOrigin = brokenPos;
        resetActiveTarget();
        cursor++;

        // Auto-seal unexpected lava or water breach
        if (options.autoSeal()) {
            sealAnyBreachAround(mc, player, level, gameMode, brokenPos);
        }

        // Automatic torch placement in dark tunnels (scheduled anchors + dark-light threshold + wall fallback)
        if (mode == Mode.TUNNEL && options.placeTorches()) {
            maybePlaceTunnelTorch(player, level, gameMode, brokenPos);
        }

        // Collect nearby dropped items if enabled
        if (options.collectDrops() && hasSafeNearbyDrop(player, level, brokenPos)) {
            pickupTicks = 0;
            phase = Phase.COLLECT_DROPS;
        } else if (cursor >= targetCount) {
            finishAll(mc);
        }
    }

    private void maybePlaceTunnelTorch(
            LocalPlayer player,
            ClientLevel level,
            MultiPlayerGameMode gameMode,
            BlockPos brokenPos
    ) {
        BlockPos candidatePos = brokenPos.getY() == tunnelFloorY ? brokenPos : player.blockPosition();
        if (!level.isInWorldBounds(candidatePos) || !level.isLoaded(candidatePos)) {
            return;
        }
        long candPacked = candidatePos.asLong();
        boolean isAnchor = torchAnchorsPacked.contains(candPacked);
        int distSinceLast = lastTorchPosPacked == Long.MIN_VALUE
                ? Integer.MAX_VALUE
                : manhattanDistance(lastTorchPosPacked, candPacked);
        int blockLight = level.getBrightness(LightLayer.BLOCK, candidatePos);
        if (shouldPlaceTorch(true, blockLight, isAnchor, distSinceLast, options.torchInterval(), hasTorchInInventory(player))) {
            tryPlaceTorch(player, level, gameMode, candidatePos);
        }
    }

    private void resetActiveTarget() {
        activeTarget = null;
        activeOriginalBlock = null;
        destroyStarted = false;
        shieldedDestroy = null;
        activeBlockTicks = 0;
        approachTicks = 0;
    }

    private void finishAll(Minecraft mc) {
        cleanup(mc);
        int refusedCount;
        String firstRefusedReason = "";
        synchronized (stateLock) {
            refusedCount = refusedBlocks.size();
            if (!refusedBlocks.isEmpty()) {
                firstRefusedReason = JsonUtil.getString(refusedBlocks.get(0), "primaryReason", "REFUSED");
            }
        }
        if (blocksBroken == 0 && refusedCount > 0) {
            status = Status.FAILED;
            errorMessage = "All target blocks refused (" + firstRefusedReason + ")";
            publishMineEvent("failed", "WARN", buildProgressPayload(errorMessage));
        } else {
            status = Status.SUCCEEDED;
            publishMineEvent("done", "INFO", buildProgressPayload(
                    "Completed " + mode.name() + ": broke " + blocksBroken
                            + ", refused " + refusedCount + ", sealed " + sealsPlaced
                            + ", torches " + torchesPlaced));
        }
    }

    private void fail(String code, String message, Minecraft mc) {
        cleanup(mc);
        status = Status.FAILED;
        errorMessage = code + ": " + message;
        publishMineEvent("failed", "ERROR", buildProgressPayload(errorMessage));
    }

    private void cleanup(Minecraft mc) {
        stopMovementInput();
        if (mc != null && mc.gameMode != null) {
            try {
                abortDestroyCleanly(mc.gameMode);
            } catch (Throwable ignored) {
                // Best-effort cleanup.
            }
        } else {
            shieldedDestroy = null;
        }
    }

    /**
     * Pure-logic predicate deciding whether to shield {@link MultiPlayerGameMode}'s in-progress break
     * across {@code Minecraft.handleKeybinds() -> continueAttack(false)}.
     *
     * <p>When no screen is open, attack key is held, mouse is grabbed, and the crosshair targets the
     * exact same block, vanilla {@code continueAttack(true)} maintains the break itself; otherwise
     * vanilla calls {@code stopDestroyBlock()} every tick and sends {@code ABORT_DESTROY_BLOCK}.
     */
    public static boolean shouldShieldDestroyProgress(
            boolean isDestroying,
            boolean screenOpen,
            boolean attackKeyDown,
            boolean mouseGrabbed,
            boolean targetingSameBlock
    ) {
        if (!isDestroying) {
            return false;
        }
        boolean vanillaWillContinue = !screenOpen && attackKeyDown && mouseGrabbed && targetingSameBlock;
        return !vanillaWillContinue;
    }

    private record SavedDestroyState(BlockPos pos, Direction face, ItemStack item, float progress) {
    }

    /** Lazy reflection holder for MC 26.4 {@link MultiPlayerGameMode} destroy state fields (JUnit-safe). */
    private static final class GameModeDestroyAccess {
        private static volatile boolean initialized = false;
        private static volatile boolean available = false;
        private static Field isDestroyingField;
        private static Field destroyBlockPosField;
        private static Field destroyDirectionField;
        private static Field destroyingItemField;
        private static Field destroyProgressField;

        private static boolean ensureReady() {
            if (initialized) {
                return available;
            }
            synchronized (GameModeDestroyAccess.class) {
                if (initialized) {
                    return available;
                }
                try {
                    Class<MultiPlayerGameMode> cls = MultiPlayerGameMode.class;
                    isDestroyingField = resolve(cls, "isDestroying");
                    destroyBlockPosField = resolve(cls, "destroyBlockPos");
                    destroyDirectionField = resolve(cls, "destroyDirection");
                    destroyingItemField = resolve(cls, "destroyingItem");
                    destroyProgressField = resolve(cls, "destroyProgress");
                    available = true;
                } catch (Throwable t) {
                    LOG.warn("[oalgomind.miner] Unable to access MultiPlayerGameMode destroy fields for continueAttack shielding: {}", t.toString());
                    available = false;
                }
                initialized = true;
                return available;
            }
        }

        private static Field resolve(Class<?> cls, String name) throws NoSuchFieldException {
            Field f = cls.getDeclaredField(name);
            f.setAccessible(true);
            return f;
        }

        static SavedDestroyState captureAndPause(MultiPlayerGameMode gameMode) {
            if (!ensureReady()) {
                return null;
            }
            try {
                if (!isDestroyingField.getBoolean(gameMode)) {
                    return null;
                }
                BlockPos pos = (BlockPos) destroyBlockPosField.get(gameMode);
                Direction face = (Direction) destroyDirectionField.get(gameMode);
                ItemStack item = (ItemStack) destroyingItemField.get(gameMode);
                float progress = destroyProgressField.getFloat(gameMode);
                isDestroyingField.setBoolean(gameMode, false);
                return new SavedDestroyState(pos, face, item, progress);
            } catch (Throwable t) {
                LOG.debug("[oalgomind.miner] Failed to pause destroy state: {}", t.toString());
                return null;
            }
        }

        static boolean restore(MultiPlayerGameMode gameMode, SavedDestroyState saved) {
            if (saved == null || !ensureReady()) {
                return false;
            }
            try {
                destroyBlockPosField.set(gameMode, saved.pos());
                destroyDirectionField.set(gameMode, saved.face());
                destroyingItemField.set(gameMode, saved.item());
                destroyProgressField.setFloat(gameMode, saved.progress());
                isDestroyingField.setBoolean(gameMode, true);
                return true;
            } catch (Throwable t) {
                LOG.debug("[oalgomind.miner] Failed to restore destroy state: {}", t.toString());
                return false;
            }
        }
    }

    private void shieldDestroyFromIdleContinueAttack(MultiPlayerGameMode gameMode) {
        shieldedDestroy = GameModeDestroyAccess.captureAndPause(gameMode);
    }

    private void restoreShieldedDestroy(MultiPlayerGameMode gameMode) {
        SavedDestroyState saved = shieldedDestroy;
        shieldedDestroy = null;
        if (saved != null) {
            GameModeDestroyAccess.restore(gameMode, saved);
        }
    }

    private void abortDestroyCleanly(MultiPlayerGameMode gameMode) {
        SavedDestroyState saved = shieldedDestroy;
        shieldedDestroy = null;
        if (saved != null) {
            GameModeDestroyAccess.restore(gameMode, saved);
        }
        gameMode.stopDestroyBlock();
    }

    // =========================================================================
    // Tool Selection & Inventory Swap (ContainerInput.SWAP)
    // =========================================================================

    private record ToolSelection(
            int hotbarSlot,
            boolean swappedFromInventory,
            boolean missingCorrectTool,
            String missingDetail
    ) {
    }

    /**
     * Pure-logic guard deciding whether to swap a tool from main inventory ({@code 9..35}) into the hotbar.
     * Prevents downgrading or pointless swaps when {@code requiresCorrect} is true and the main candidate
     * cannot harvest the target block.
     */
    public static boolean shouldSwapToolFromMain(
            boolean canSwap,
            boolean requiresCorrect,
            boolean bestHotbarCorrect,
            boolean bestMainCorrect,
            double bestMainScore,
            double bestHotbarScore
    ) {
        if (!canSwap) {
            return false;
        }
        if (requiresCorrect && !bestMainCorrect) {
            return false;
        }
        return (requiresCorrect && !bestHotbarCorrect && bestMainCorrect)
                || bestMainScore > bestHotbarScore + 1.0;
    }

    /**
     * Pure-logic diagnostic message distinguishing empty/missing tools, low-durability reserves,
     * and container-blocked main-inventory swaps for {@code NO_SUITABLE_TOOL}.
     */
    public static String describeMissingTool(
            String blockId,
            boolean lowDurabilityToolFound,
            boolean mainToolBlockedByMenu,
            int minDurabilityReserve
    ) {
        String id = normalizeId(blockId);
        if (mainToolBlockedByMenu) {
            return "Suitable tool for " + id + " is in main inventory, but an open container menu blocks swapping";
        }
        if (lowDurabilityToolFound) {
            return "Only low-durability tool (remaining <= " + minDurabilityReserve + ") can harvest " + id;
        }
        return "No suitable tool found in inventory to harvest " + id;
    }

    /**
     * Pure-logic durability guard: returns {@code false} when a damageable tool is at or below the
     * configured reserve threshold ({@code remaining <= minDurabilityReserve}), protecting valuable
     * tools from breaking mid-mine.
     */
    public static boolean isToolDurabilitySafe(
            boolean damageable,
            int maxDamage,
            int currentDamage,
            int minDurabilityReserve
    ) {
        if (!damageable || maxDamage <= 0) {
            return true;
        }
        int remaining = maxDamage - currentDamage;
        return minDurabilityReserve <= 0 || remaining > minDurabilityReserve;
    }

    /**
     * Pure-logic smart tool scoring combining correctness, tool category, base speed + Efficiency,
     * Fortune/Silk Touch affinity (respecting {@link ToolEnchantPreference}), and durability/Unbreaking/Mending
     * health. Returns {@link Double#NEGATIVE_INFINITY} when the hard durability guard rejects the tool.
     */
    public static double computeToolScore(
            String blockId,
            boolean empty,
            boolean requiresCorrectTool,
            boolean correctTool,
            boolean matchingCategory,
            boolean isBlockItem,
            float baseDestroySpeed,
            int efficiencyLevel,
            int fortuneLevel,
            int silkTouchLevel,
            int unbreakingLevel,
            boolean hasMending,
            boolean damageable,
            int maxDamage,
            int currentDamage,
            int minDurabilityReserve,
            boolean inHotbar,
            boolean currentlySelected,
            ToolEnchantPreference enchantPreference
    ) {
        if (empty) {
            return requiresCorrectTool
                    ? -600.0
                    : 10.0 + (inHotbar ? 0.5 : 0.0) + (currentlySelected ? 0.1 : 0.0);
        }
        if (!isToolDurabilitySafe(damageable, maxDamage, currentDamage, minDurabilityReserve)) {
            return Double.NEGATIVE_INFINITY;
        }

        double effectiveSpeed = Math.max(0.0f, baseDestroySpeed);
        if ((correctTool || matchingCategory || baseDestroySpeed > 1.5f) && efficiencyLevel > 0) {
            effectiveSpeed += (efficiencyLevel * efficiencyLevel + 1) * 0.5;
        }
        double score = effectiveSpeed * 10.0;

        if (requiresCorrectTool) {
            score += correctTool ? 1000.0 : -500.0;
        } else if (correctTool) {
            score += 50.0;
        }
        if (matchingCategory) {
            score += 50.0;
        }

        // Smart Fortune / Silk Touch selection (only when tool can harvest the block)
        boolean canHarvest = !requiresCorrectTool || correctTool;
        ToolEnchantPreference pref = enchantPreference != null ? enchantPreference : ToolEnchantPreference.AUTO;
        if (canHarvest && pref != ToolEnchantPreference.NONE) {
            boolean wantSilk = pref == ToolEnchantPreference.SILK_TOUCH
                    || (pref == ToolEnchantPreference.AUTO && benefitsFromSilkTouch(blockId));
            boolean wantFortune = !wantSilk && (pref == ToolEnchantPreference.FORTUNE
                    || (pref == ToolEnchantPreference.AUTO && benefitsFromFortune(blockId)));

            if (wantSilk) {
                if (silkTouchLevel > 0) {
                    score += 450.0;
                } else if (fortuneLevel > 0) {
                    score -= 20.0;
                }
            } else if (wantFortune) {
                if (fortuneLevel > 0) {
                    score += 220.0 + fortuneLevel * 120.0;
                } else if (silkTouchLevel > 0) {
                    score -= 60.0;
                }
            } else if (pref == ToolEnchantPreference.AUTO) {
                // Conserve Silk Touch / Fortune tools on mundane bulk stone/dirt when a workhorse exists.
                if (silkTouchLevel > 0) {
                    score -= 45.0;
                }
                if (fortuneLevel > 0) {
                    score -= 25.0;
                }
            }
        }

        // Soft durability health + Unbreaking / Mending preference above the hard reserve guard
        if (damageable && maxDamage > 0) {
            int remaining = Math.max(0, maxDamage - currentDamage);
            double ratio = (double) remaining / maxDamage;
            if (minDurabilityReserve > 0) {
                int warnSpan = Math.max(15, minDurabilityReserve);
                int warnCutoff = minDurabilityReserve + warnSpan;
                if (remaining <= warnCutoff) {
                    double closeness = 1.0 - (double) (remaining - minDurabilityReserve) / warnSpan;
                    score -= 30.0 * Math.clamp(closeness, 0.0, 1.0);
                }
            }
            score += ratio * 8.0 + Math.max(0, unbreakingLevel) * 4.0 + (hasMending ? 6.0 : 0.0);
        }

        // Avoid swinging blocks/torches/utility items when a hand or matching tool is equal.
        if (isBlockItem && baseDestroySpeed <= 1.0f) {
            score -= 2.0;
        }
        if (inHotbar) {
            score += 0.5;
        }
        if (currentlySelected) {
            score += 0.1;
        }
        return score;
    }

    /** Packs mining enchantment levels into a single zero-allocation {@code int} bitfield. */
    private static int readMiningEnchantBits(ItemStack stack) {
        ItemEnchantments ench = stack.get(DataComponents.ENCHANTMENTS);
        if (ench == null || ench.isEmpty()) {
            return 0;
        }
        int efficiency = 0;
        int fortune = 0;
        int silk = 0;
        int unbreaking = 0;
        int mending = 0;
        for (Object2IntMap.Entry<Holder<Enchantment>> entry : ench.entrySet()) {
            String key = entry.getKey().getRegisteredName();
            if (key == null || key.isEmpty()) {
                continue;
            }
            int lvl = Math.clamp(entry.getIntValue(), 0, 15);
            if (lvl <= 0) {
                continue;
            }
            int colon = key.indexOf(':');
            int pStart = colon >= 0 ? colon + 1 : 0;
            int pLen = key.length() - pStart;
            if (eqIgnoreCase(key, pStart, pLen, "efficiency")) {
                efficiency = Math.max(efficiency, lvl);
            } else if (eqIgnoreCase(key, pStart, pLen, "fortune")) {
                fortune = Math.max(fortune, lvl);
            } else if (eqIgnoreCase(key, pStart, pLen, "silk_touch")) {
                silk = Math.max(silk, lvl);
            } else if (eqIgnoreCase(key, pStart, pLen, "unbreaking")) {
                unbreaking = Math.max(unbreaking, lvl);
            } else if (eqIgnoreCase(key, pStart, pLen, "mending")) {
                mending = 1;
            }
        }
        return (efficiency & 0xF)
                | ((fortune & 0xF) << 4)
                | ((silk & 0xF) << 8)
                | ((unbreaking & 0xF) << 12)
                | (mending << 16);
    }

    private ToolSelection selectAndEquipBestTool(
            Minecraft mc,
            LocalPlayer player,
            MultiPlayerGameMode gameMode,
            BlockState targetState
    ) {
        Inventory inv = player.getInventory();
        int currentHotbar = inv.getSelectedSlot();
        if (player.isCreative()) {
            updateCachedToolName(currentHotbar, inv.getItem(currentHotbar).getItem());
            return new ToolSelection(currentHotbar, false, false, "");
        }

        boolean requiresCorrect = targetState.requiresCorrectToolForDrops();
        Identifier blockKey = BuiltInRegistries.BLOCK.getKey(targetState.getBlock());
        String targetBlockPath = blockKey != null ? blockKey.getPath() : "air";

        int bestHotbarSlot = -1;
        double bestHotbarScore = Double.NEGATIVE_INFINITY;
        boolean bestHotbarCorrect = false;

        int bestMainSlot = -1;
        double bestMainScore = Double.NEGATIVE_INFINITY;
        boolean bestMainCorrect = false;
        boolean lowDurabilityCorrect = false;

        int minReserve = options.minDurabilityReserve();

        for (int slot = 0; slot < 36; slot++) {
            ItemStack stack = inv.getItem(slot);
            boolean empty = stack.isEmpty();
            boolean correct = !empty && stack.isCorrectToolForDrops(targetState);
            boolean damageable = !empty && stack.isDamageableItem() && !stack.has(DataComponents.UNBREAKABLE);
            int maxDamage = damageable ? stack.getMaxDamage() : 0;
            int damage = damageable ? stack.getDamageValue() : 0;

            if (damageable && !isToolDurabilitySafe(true, maxDamage, damage, minReserve)) {
                if (correct) {
                    lowDurabilityCorrect = true;
                }
                continue;
            }

            double score = scoreToolStack(
                    stack, targetState, targetBlockPath, empty, requiresCorrect, correct,
                    damageable, maxDamage, damage, minReserve,
                    slot < 9, slot == currentHotbar, enchantPreference);

            if (slot < 9) {
                if (score > bestHotbarScore) {
                    bestHotbarScore = score;
                    bestHotbarSlot = slot;
                    bestHotbarCorrect = correct;
                }
            } else if (score > bestMainScore) {
                bestMainScore = score;
                bestMainSlot = slot;
                bestMainCorrect = correct;
            }
        }

        boolean canSwap = player.containerMenu == player.inventoryMenu && bestMainSlot >= 9;
        boolean shouldSwap = shouldSwapToolFromMain(
                canSwap, requiresCorrect, bestHotbarCorrect, bestMainCorrect, bestMainScore, bestHotbarScore);

        if (shouldSwap) {
            int dstHotbar = chooseSwapHotbarSlot(inv, currentHotbar);
            Item swappedItem = inv.getItem(bestMainSlot).getItem();
            gameMode.handleContainerInput(
                    player.inventoryMenu.containerId,
                    bestMainSlot,
                    dstHotbar,
                    ContainerInput.SWAP,
                    player);
            updateCachedToolName(dstHotbar, swappedItem);
            return new ToolSelection(dstHotbar, true, false, "");
        }

        if (requiresCorrect && !bestHotbarCorrect) {
            boolean mainBlockedByMenu = bestMainCorrect && player.containerMenu != player.inventoryMenu;
            String detail = describeMissingTool(
                    blockId(targetState.getBlock()),
                    lowDurabilityCorrect,
                    mainBlockedByMenu,
                    minReserve);
            return new ToolSelection(currentHotbar, false, true, detail);
        }

        int chosen = bestHotbarSlot >= 0 ? bestHotbarSlot : currentHotbar;
        if (chosen != currentHotbar) {
            inv.setSelectedSlot(chosen);
        }
        updateCachedToolName(chosen, inv.getItem(chosen).getItem());
        return new ToolSelection(chosen, false, false, "");
    }

    private void updateCachedToolName(int slot, Item item) {
        if (slot != lastChosenToolSlot || item != lastChosenToolItem) {
            lastChosenToolSlot = slot;
            lastChosenToolItem = item;
            lastToolName = itemId(item);
        }
    }

    private static double scoreToolStack(
            ItemStack stack,
            BlockState targetState,
            String targetBlockPath,
            boolean empty,
            boolean requiresCorrect,
            boolean correct,
            boolean damageable,
            int maxDamage,
            int currentDamage,
            int minReserve,
            boolean inHotbar,
            boolean currentlySelected,
            ToolEnchantPreference enchantPref
    ) {
        if (empty) {
            return computeToolScore(
                    targetBlockPath, true, requiresCorrect, false, false, false,
                    1.0f, 0, 0, 0, 0, false, false, 0, 0, minReserve,
                    inHotbar, currentlySelected, enchantPref);
        }
        float speed = stack.getDestroySpeed(targetState);
        boolean matchingCategory = (targetState.is(BlockTags.MINEABLE_WITH_PICKAXE) && stack.is(ItemTags.PICKAXES))
                || (targetState.is(BlockTags.MINEABLE_WITH_SHOVEL) && stack.is(ItemTags.SHOVELS))
                || (targetState.is(BlockTags.MINEABLE_WITH_AXE) && stack.is(ItemTags.AXES))
                || (targetState.is(BlockTags.MINEABLE_WITH_HOE) && stack.is(ItemTags.HOES))
                || (stack.is(Items.SHEARS) && speed > 1.5f);

        int enchBits = readMiningEnchantBits(stack);
        int efficiency = enchBits & 0xF;
        int fortune = (enchBits >>> 4) & 0xF;
        int silkTouch = (enchBits >>> 8) & 0xF;
        int unbreaking = (enchBits >>> 12) & 0xF;
        boolean hasMending = ((enchBits >>> 16) & 1) != 0;

        return computeToolScore(
                targetBlockPath,
                false,
                requiresCorrect,
                correct,
                matchingCategory,
                stack.getItem() instanceof BlockItem,
                speed,
                efficiency,
                fortune,
                silkTouch,
                unbreaking,
                hasMending,
                damageable,
                maxDamage,
                currentDamage,
                minReserve,
                inHotbar,
                currentlySelected,
                enchantPref);
    }

    private static int chooseSwapHotbarSlot(Inventory inv, int fallback) {
        for (int i = 0; i < 9; i++) {
            if (inv.getItem(i).isEmpty()) {
                return i;
            }
        }
        for (int i = 0; i < 9; i++) {
            ItemStack s = inv.getItem(i);
            if (!s.isDamageableItem() && !isTorchItem(s) && !isSealItem(s)) {
                return i;
            }
        }
        for (int i = 0; i < 9; i++) {
            ItemStack s = inv.getItem(i);
            if (!isTorchItem(s) && !isSealItem(s)) {
                return i;
            }
        }
        return Math.clamp(fallback, 0, 8);
    }

    // =========================================================================
    // Auto-Seal Unexpected Lava / Water Breaches
    // =========================================================================

    private void sealAnyBreachAround(
            Minecraft mc,
            LocalPlayer player,
            ClientLevel level,
            MultiPlayerGameMode gameMode,
            BlockPos brokenPos
    ) {
        // First check brokenPos itself if a fluid flowed right into it.
        BlockState centerState = level.getBlockState(brokenPos);
        FluidState centerFluid = centerState.getFluidState();
        if (isLavaState(centerState, centerFluid)) {
            trySealBreach(mc, player, level, gameMode, brokenPos, "LAVA");
            return;
        }
        if (!options.allowWater() && isWaterState(centerState, centerFluid)) {
            trySealBreach(mc, player, level, gameMode, brokenPos, "WATER");
            return;
        }

        // Check all 6 neighbors with zero BlockPos allocation; lava prioritized over water.
        BlockPos.MutableBlockPos probe = SCRATCH_POS.get();
        int bx = brokenPos.getX();
        int by = brokenPos.getY();
        int bz = brokenPos.getZ();
        long detectedPacked = Long.MIN_VALUE;
        String fluidKind = null;
        for (int i = 0; i < 6; i++) {
            probe.set(bx + ADJ_DX[i], by + ADJ_DY[i], bz + ADJ_DZ[i]);
            if (!level.isInWorldBounds(probe) || !level.isLoaded(probe)) {
                continue;
            }
            BlockState ns = level.getBlockState(probe);
            FluidState nf = ns.getFluidState();
            if (isLavaState(ns, nf)) {
                detectedPacked = BlockPos.asLong(probe.getX(), probe.getY(), probe.getZ());
                fluidKind = "LAVA";
                break;
            }
            if (!options.allowWater() && detectedPacked == Long.MIN_VALUE && isWaterState(ns, nf)) {
                detectedPacked = BlockPos.asLong(probe.getX(), probe.getY(), probe.getZ());
                fluidKind = "WATER";
            }
        }
        if (detectedPacked != Long.MIN_VALUE) {
            // Placing into brokenPos plugs the wall opening immediately without getting hit.
            if (centerState.isAir() || centerState.canBeReplaced()) {
                trySealBreach(mc, player, level, gameMode, brokenPos, fluidKind);
            } else {
                trySealBreach(mc, player, level, gameMode, BlockPos.of(detectedPacked), fluidKind);
            }
        }
    }

    private boolean trySealBreach(
            Minecraft mc,
            LocalPlayer player,
            ClientLevel level,
            MultiPlayerGameMode gameMode,
            BlockPos sealPos,
            String fluidKind
    ) {
        if (!isWithinReach(player, sealPos)) {
            return false;
        }
        int slot = findAndPrepareSealSlot(player, gameMode);
        if (slot < 0) {
            publishMineEvent("breach_unsealed", "CRITICAL", buildBreachPayload(sealPos, fluidKind, false));
            return false;
        }

        // Find a solid non-fluid neighbor block to click against so the block places into sealPos.
        BlockHitResult hit = findPlacementSupport(level, sealPos, player.getEyePosition());
        if (hit == null) {
            publishMineEvent("breach_unsealed", "CRITICAL", buildBreachPayload(sealPos, fluidKind, false));
            return false;
        }

        Inventory inv = player.getInventory();
        int prevSlot = inv.getSelectedSlot();
        inv.setSelectedSlot(slot);
        aimAt(player, hit.getLocation());
        InteractionResult res = gameMode.useItemOn(player, InteractionHand.MAIN_HAND, hit);
        SwingAnimation anim = player.getItemInHand(InteractionHand.MAIN_HAND)
                .getOrDefault(DataComponents.ATTACK_ANIMATION, SwingAnimation.DEFAULT);
        player.swing(InteractionHand.MAIN_HAND, anim, false);

        boolean placed = res.consumesAction();
        if (placed) {
            sealsPlaced++;
            synchronized (stateLock) {
                breachesSealed.add(buildBreachPayload(sealPos, fluidKind, true));
            }
            publishMineEvent("breach_sealed", "LAVA".equals(fluidKind) ? "WARN" : "INFO",
                    buildBreachPayload(sealPos, fluidKind, true));
        } else {
            inv.setSelectedSlot(prevSlot);
        }
        return placed;
    }

    private static int findAndPrepareSealSlot(LocalPlayer player, MultiPlayerGameMode gameMode) {
        Inventory inv = player.getInventory();
        for (String preferredId : SEAL_ITEM_ORDER) {
            for (int i = 0; i < 9; i++) {
                ItemStack s = inv.getItem(i);
                if (!s.isEmpty() && preferredId.equals(itemId(s.getItem()))) {
                    return i;
                }
            }
        }
        for (int i = 0; i < 9; i++) {
            if (isSealItem(inv.getItem(i))) {
                return i;
            }
        }
        if (player.containerMenu != player.inventoryMenu) {
            return -1;
        }
        for (String preferredId : SEAL_ITEM_ORDER) {
            for (int i = 9; i < 36; i++) {
                ItemStack s = inv.getItem(i);
                if (!s.isEmpty() && preferredId.equals(itemId(s.getItem()))) {
                    int dst = chooseSwapHotbarSlot(inv, inv.getSelectedSlot());
                    gameMode.handleContainerInput(player.inventoryMenu.containerId, i, dst, ContainerInput.SWAP, player);
                    return dst;
                }
            }
        }
        for (int i = 9; i < 36; i++) {
            if (isSealItem(inv.getItem(i))) {
                int dst = chooseSwapHotbarSlot(inv, inv.getSelectedSlot());
                gameMode.handleContainerInput(player.inventoryMenu.containerId, i, dst, ContainerInput.SWAP, player);
                return dst;
            }
        }
        return -1;
    }

    private static boolean isSealItem(ItemStack stack) {
        if (stack.isEmpty() || !(stack.getItem() instanceof BlockItem bi)) {
            return false;
        }
        String id = itemId(bi);
        if (SEAL_ITEM_PRIORITY.contains(id)) {
            return true;
        }
        Block block = bi.getBlock();
        if (block instanceof FallingBlock || isFallingBlockId(id)) {
            return false;
        }
        BlockState def = block.defaultBlockState();
        return !def.isAir() && !def.canBeReplaced();
    }

    private static BlockHitResult findPlacementSupport(Level level, BlockPos targetAir, Vec3 eyePos) {
        BlockPos.MutableBlockPos probe = SCRATCH_POS.get();
        int tx = targetAir.getX();
        int ty = targetAir.getY();
        int tz = targetAir.getZ();
        int bestX = 0;
        int bestY = 0;
        int bestZ = 0;
        Direction bestFace = null;
        double bestDist = Double.MAX_VALUE;
        for (Direction d : ALL_DIRECTIONS) {
            int sx = tx + d.getStepX();
            int sy = ty + d.getStepY();
            int sz = tz + d.getStepZ();
            probe.set(sx, sy, sz);
            if (!level.isInWorldBounds(probe) || !level.isLoaded(probe)) {
                continue;
            }
            BlockState ss = level.getBlockState(probe);
            FluidState sf = ss.getFluidState();
            if (ss.isAir() || ss.canBeReplaced() || isLavaState(ss, sf) || isWaterState(ss, sf)) {
                continue;
            }
            Direction faceTowardTarget = d.getOpposite();
            double hx = sx + 0.5 + faceTowardTarget.getStepX() * 0.5;
            double hy = sy + 0.5 + faceTowardTarget.getStepY() * 0.5;
            double hz = sz + 0.5 + faceTowardTarget.getStepZ() * 0.5;
            double dx = eyePos.x - hx;
            double dy = eyePos.y - hy;
            double dz = eyePos.z - hz;
            double dist = dx * dx + dy * dy + dz * dz;
            if (dist < bestDist) {
                bestDist = dist;
                bestX = sx;
                bestY = sy;
                bestZ = sz;
                bestFace = faceTowardTarget;
            }
        }
        if (bestFace == null) {
            return null;
        }
        BlockPos supportPos = new BlockPos(bestX, bestY, bestZ);
        return new BlockHitResult(faceCenter(supportPos, bestFace), bestFace, supportPos, false);
    }

    // =========================================================================
    // Automatic Dark-Tunnel Torch Placement (Floor + Wall Fallback)
    // =========================================================================

    private void tryPlaceTorch(
            LocalPlayer player,
            ClientLevel level,
            MultiPlayerGameMode gameMode,
            BlockPos floorAirPos
    ) {
        if (!level.isInWorldBounds(floorAirPos) || !level.isLoaded(floorAirPos)) {
            return;
        }
        BlockState airState = level.getBlockState(floorAirPos);
        if ((!airState.isAir() && !airState.canBeReplaced()) || !airState.getFluidState().isEmpty()
                || !isWithinReach(player, floorAirPos)) {
            return;
        }
        if (level.getBrightness(LightLayer.BLOCK, floorAirPos) > DEFAULT_DARK_LIGHT_THRESHOLD) {
            return;
        }
        BlockHitResult torchHit = findTorchPlacementSupport(level, floorAirPos, player.getEyePosition());
        if (torchHit == null) {
            return;
        }
        int torchSlot = findAndPrepareTorchSlot(player, gameMode);
        if (torchSlot < 0) {
            return;
        }
        Inventory inv = player.getInventory();
        int prevSlot = inv.getSelectedSlot();
        inv.setSelectedSlot(torchSlot);
        aimAt(player, torchHit.getLocation());
        InteractionResult res = gameMode.useItemOn(player, InteractionHand.MAIN_HAND, torchHit);
        if (res.consumesAction()) {
            torchesPlaced++;
            lastTorchPosPacked = floorAirPos.asLong();
            SwingAnimation anim = player.getItemInHand(InteractionHand.MAIN_HAND)
                    .getOrDefault(DataComponents.ATTACK_ANIMATION, SwingAnimation.DEFAULT);
            player.swing(InteractionHand.MAIN_HAND, anim, false);
        }
        inv.setSelectedSlot(prevSlot);
    }

    /**
     * Resolves valid torch placement support: prefers full-block floor ({@code DOWN -> UP}) and falls
     * back to sturdy horizontal tunnel walls ({@code WALL_TORCH}) when the floor is uneven/missing.
     */
    private static BlockHitResult findTorchPlacementSupport(Level level, BlockPos targetAir, Vec3 eyePos) {
        BlockPos.MutableBlockPos probe = SCRATCH_POS.get();
        int tx = targetAir.getX();
        int ty = targetAir.getY();
        int tz = targetAir.getZ();

        // 1. Floor torch (preferred)
        probe.set(tx, ty - 1, tz);
        if (level.isInWorldBounds(probe) && level.isLoaded(probe)) {
            BlockState floorState = level.getBlockState(probe);
            if (floorState.isCollisionShapeFullBlock(level, probe)) {
                BlockPos floorPos = probe.immutable();
                return new BlockHitResult(faceCenter(floorPos, Direction.UP), Direction.UP, floorPos, false);
            }
        }

        // 2. Wall torch fallback on sturdy horizontal side walls (at floor or eye level)
        BlockHitResult best = null;
        double bestDist = Double.MAX_VALUE;
        for (int dy = 0; dy <= 1; dy++) {
            int ay = ty + dy;
            probe.set(tx, ay, tz);
            if (!level.isInWorldBounds(probe) || !level.isLoaded(probe)) {
                continue;
            }
            BlockState airS = level.getBlockState(probe);
            if ((!airS.isAir() && !airS.canBeReplaced()) || !airS.getFluidState().isEmpty()) {
                continue;
            }
            for (Direction d : HORIZONTAL_DIRECTIONS) {
                int wx = tx + d.getStepX();
                int wz = tz + d.getStepZ();
                probe.set(wx, ay, wz);
                if (!level.isInWorldBounds(probe) || !level.isLoaded(probe)) {
                    continue;
                }
                Direction faceTowardAir = d.getOpposite();
                BlockState ws = level.getBlockState(probe);
                if (ws.isFaceSturdy(level, probe, faceTowardAir)) {
                    double hx = wx + 0.5 + faceTowardAir.getStepX() * 0.5;
                    double hy = ay + 0.5;
                    double hz = wz + 0.5 + faceTowardAir.getStepZ() * 0.5;
                    double dx = eyePos.x - hx;
                    double dyEye = eyePos.y - hy;
                    double dz = eyePos.z - hz;
                    double dist = dx * dx + dyEye * dyEye + dz * dz;
                    if (dist < bestDist) {
                        bestDist = dist;
                        best = new BlockHitResult(new Vec3(hx, hy, hz), faceTowardAir, probe.immutable(), false);
                    }
                }
            }
            if (best != null) {
                return best;
            }
        }
        return null;
    }

    private static boolean hasTorchInInventory(LocalPlayer player) {
        Inventory inv = player.getInventory();
        for (int i = 0; i < 36; i++) {
            if (isTorchItem(inv.getItem(i))) {
                return true;
            }
        }
        return false;
    }

    private static int findAndPrepareTorchSlot(LocalPlayer player, MultiPlayerGameMode gameMode) {
        Inventory inv = player.getInventory();
        // Prefer full-brightness torches (light 14: TORCH / COPPER_TORCH) over SOUL_TORCH (light 10).
        int soulFallbackHotbar = -1;
        for (int i = 0; i < 9; i++) {
            ItemStack s = inv.getItem(i);
            if (isBrightTorchItem(s)) {
                return i;
            }
            if (soulFallbackHotbar < 0 && isTorchItem(s)) {
                soulFallbackHotbar = i;
            }
        }
        if (soulFallbackHotbar >= 0) {
            return soulFallbackHotbar;
        }
        if (player.containerMenu != player.inventoryMenu) {
            return -1;
        }
        int soulFallbackMain = -1;
        for (int i = 9; i < 36; i++) {
            ItemStack s = inv.getItem(i);
            if (isBrightTorchItem(s)) {
                int dst = chooseSwapHotbarSlot(inv, inv.getSelectedSlot());
                gameMode.handleContainerInput(player.inventoryMenu.containerId, i, dst, ContainerInput.SWAP, player);
                return dst;
            }
            if (soulFallbackMain < 0 && isTorchItem(s)) {
                soulFallbackMain = i;
            }
        }
        if (soulFallbackMain >= 0) {
            int dst = chooseSwapHotbarSlot(inv, inv.getSelectedSlot());
            gameMode.handleContainerInput(player.inventoryMenu.containerId, soulFallbackMain, dst, ContainerInput.SWAP, player);
            return dst;
        }
        return -1;
    }

    private static boolean isBrightTorchItem(ItemStack stack) {
        return !stack.isEmpty() && (stack.is(Items.TORCH) || stack.is(Items.COPPER_TORCH));
    }

    private static boolean isTorchItem(ItemStack stack) {
        return !stack.isEmpty()
                && (stack.is(Items.TORCH) || stack.is(Items.SOUL_TORCH) || stack.is(Items.COPPER_TORCH));
    }

    // =========================================================================
    // Dropped Item Collection
    // =========================================================================

    private boolean hasSafeNearbyDrop(LocalPlayer player, ClientLevel level, BlockPos origin) {
        return findNearestSafeDrop(player, level, origin) != null;
    }

    private ItemEntity findNearestSafeDrop(LocalPlayer player, ClientLevel level, BlockPos origin) {
        BlockPos center = origin != null ? origin : player.blockPosition();
        AABB box = new AABB(center).inflate(ITEM_PICKUP_RADIUS, 2.5, ITEM_PICKUP_RADIUS);
        List<ItemEntity> items = level.getEntitiesOfClass(ItemEntity.class, box);
        ItemEntity best = null;
        double bestDist = Double.MAX_VALUE;
        double px = player.getX();
        double py = player.getY();
        double pz = player.getZ();
        for (ItemEntity item : items) {
            if (!item.isAlive() || item.getItem().isEmpty()) {
                continue;
            }
            int ix = Mth.floor(item.getX());
            int iy = Mth.floor(item.getY());
            int iz = Mth.floor(item.getZ());
            if (!isSafeToStandAt(level, ix, iy, iz)) {
                continue;
            }
            double dx = px - item.getX();
            double dy = py - item.getY();
            double dz = pz - item.getZ();
            double dist = dx * dx + dy * dy + dz * dz;
            if (dist < bestDist) {
                bestDist = dist;
                best = item;
            }
        }
        return best;
    }

    private void tickCollectDrops(Minecraft mc, LocalPlayer player, ClientLevel level) {
        pickupTicks++;
        ItemEntity target = findNearestSafeDrop(player, level, lastPickupOrigin);
        if (target == null || pickupTicks > DEFAULT_PICKUP_TICKS
                || player.position().distanceToSqr(target.position()) <= ITEM_ARRIVAL_DIST_SQR) {
            stopMovementInput();
            phase = Phase.MINING;
            if (cursor >= targetCount) {
                finishAll(mc);
            }
            return;
        }
        moveToward(player, level, target.getX(), target.getY(), target.getZ());
    }

    private boolean isSafeToStandAt(Level level, int fx, int fy, int fz) {
        BlockPos.MutableBlockPos probe = SCRATCH_POS.get();
        probe.set(fx, fy, fz);
        if (!level.isInWorldBounds(probe) || !level.isLoaded(probe)) {
            return false;
        }
        BlockState fs = level.getBlockState(probe);
        FluidState ff = fs.getFluidState();
        if (isLavaState(fs, ff) || fs.is(Blocks.FIRE) || fs.is(Blocks.SOUL_FIRE) || fs.is(Blocks.CACTUS)) {
            return false;
        }
        // Check drop depth below feet (never walk into a 4+ block drop or open lava)
        int drop = 0;
        for (int dy = 1; dy <= DEFAULT_UNDERFOOT_CHECK; dy++) {
            probe.set(fx, fy - dy, fz);
            if (!level.isInWorldBounds(probe) || !level.isLoaded(probe)) {
                return false;
            }
            BlockState bs = level.getBlockState(probe);
            FluidState bf = bs.getFluidState();
            if (isLavaState(bs, bf)) {
                return false;
            }
            if (bs.isAir() || bs.canBeReplaced() || bs.is(Blocks.FIRE) || bs.is(Blocks.SOUL_FIRE)) {
                drop++;
                if (drop >= DEFAULT_UNDERFOOT_CHECK) {
                    return false;
                }
            } else {
                return true;
            }
        }
        return false;
    }

    // =========================================================================
    // Movement, Reach, Aim, and Telemetry Helpers
    // =========================================================================

    private static boolean isWithinReach(LocalPlayer player, BlockPos pos) {
        double reach = player.blockInteractionRange();
        double maxDist = Math.max(2.0, reach - DEFAULT_REACH_MARGIN);
        Vec3 eye = player.getEyePosition();
        double dx = eye.x - (pos.getX() + 0.5);
        double dy = eye.y - (pos.getY() + 0.5);
        double dz = eye.z - (pos.getZ() + 0.5);
        return (dx * dx + dy * dy + dz * dz) <= maxDist * maxDist || player.isWithinBlockInteractionRange(pos, 0.0);
    }

    private static Direction chooseMiningFace(Vec3 eyePos, BlockPos pos) {
        double dx = eyePos.x - (pos.getX() + 0.5);
        double dy = eyePos.y - (pos.getY() + 0.5);
        double dz = eyePos.z - (pos.getZ() + 0.5);
        double ax = Math.abs(dx);
        double ay = Math.abs(dy);
        double az = Math.abs(dz);
        if (ay >= ax && ay >= az) {
            return dy >= 0 ? Direction.UP : Direction.DOWN;
        }
        if (ax >= az) {
            return dx >= 0 ? Direction.EAST : Direction.WEST;
        }
        return dz >= 0 ? Direction.SOUTH : Direction.NORTH;
    }

    private static Vec3 faceCenter(BlockPos pos, Direction face) {
        return new Vec3(
                pos.getX() + 0.5 + face.getStepX() * 0.5,
                pos.getY() + 0.5 + face.getStepY() * 0.5,
                pos.getZ() + 0.5 + face.getStepZ() * 0.5);
    }

    private static void aimAt(LocalPlayer player, Vec3 target) {
        aimAt(player, target.x, target.y, target.z);
    }

    private static void aimAt(LocalPlayer player, double tx, double ty, double tz) {
        Vec3 eye = player.getEyePosition();
        double dx = tx - eye.x;
        double dy = ty - eye.y;
        double dz = tz - eye.z;
        double horiz = Math.sqrt(dx * dx + dz * dz);
        float yaw = (float) (Mth.atan2(dz, dx) * (180.0 / Math.PI)) - 90.0f;
        float pitch = (float) (-(Mth.atan2(dy, horiz) * (180.0 / Math.PI)));
        player.setYRot(Mth.wrapDegrees(yaw));
        player.setXRot(Math.clamp(pitch, -90.0f, 90.0f));
    }

    private void moveToward(LocalPlayer player, ClientLevel level, double tx, double ty, double tz) {
        aimAt(player, tx, player.getEyePosition().y, tz);

        // Instant step-ahead lava/fire/void guard before advancing forward.
        double dx = tx - player.getX();
        double dz = tz - player.getZ();
        double hDist = Math.hypot(dx, dz);
        if (hDist > 0.25 && !options.force()) {
            double stepX = player.getX() + (dx / hDist) * 0.85;
            double stepZ = player.getZ() + (dz / hDist) * 0.85;
            int nextFx = Mth.floor(stepX);
            int nextFy = Mth.floor(player.getY());
            int nextFz = Mth.floor(stepZ);
            if (!isSafeToStandAt(level, nextFx, nextFy, nextFz)) {
                stopMovementInput();
                return;
            }
        }

        BlockPos feet = player.blockPosition();
        if (lastStandingCheckPos != null && lastStandingCheckPos.equals(feet)) {
            movementStuckTicks++;
        } else {
            lastStandingCheckPos = feet;
            movementStuckTicks = 0;
        }
        boolean jump = ty > player.getY() + 0.6 || movementStuckTicks >= 8;
        Optional<RpcHandler> moveRpc = context.getRpc("input.move");
        if (moveRpc.isPresent()) {
            JsonObject p = new JsonObject();
            p.addProperty("forward", true);
            p.addProperty("jump", jump);
            p.addProperty("sneak", false);
            p.addProperty("sprint", false);
            p.addProperty("ticks", 2);
            try {
                moveRpc.get().handle(p);
                movingVirtual = true;
            } catch (Exception ignored) {
                // Keep mining loop alive even if virtual input RPC rejects.
            }
        }
    }

    private void stopMovementInput() {
        if (!movingVirtual) {
            return;
        }
        movingVirtual = false;
        stopMovementRpc(context);
    }

    private static void stopMovementRpc(MindContext ctx) {
        ctx.getRpc("input.stop").ifPresent(rpc -> {
            try {
                rpc.handle(new JsonObject());
            } catch (Exception ignored) {
                // Best-effort cleanup.
            }
        });
    }

    private static void tryStopDestroyOnClient(MindContext ctx) {
        tryStopDestroyOnClient(ctx, null);
    }

    private static void tryStopDestroyOnClient(MindContext ctx, SavedDestroyState saved) {
        try {
            Optional<MindMainThreadExecutor> execOpt = ctx.findService(MindMainThreadExecutor.class);
            if (execOpt.isPresent()) {
                execOpt.get().execute(() -> {
                    Minecraft mc = Minecraft.getInstance();
                    if (mc != null && mc.gameMode != null) {
                        if (saved != null) {
                            GameModeDestroyAccess.restore(mc.gameMode, saved);
                        }
                        mc.gameMode.stopDestroyBlock();
                    }
                });
                return;
            }
            Minecraft mc = Minecraft.getInstance();
            if (mc != null && mc.gameMode != null) {
                if (mc.isSameThread()) {
                    if (saved != null) {
                        GameModeDestroyAccess.restore(mc.gameMode, saved);
                    }
                    mc.gameMode.stopDestroyBlock();
                } else {
                    mc.execute(() -> {
                        if (mc.gameMode != null) {
                            if (saved != null) {
                                GameModeDestroyAccess.restore(mc.gameMode, saved);
                            }
                            mc.gameMode.stopDestroyBlock();
                        }
                    });
                }
            }
        } catch (LinkageError | RuntimeException ignored) {
            // Safe when executed in headless unit tests without Minecraft client.
        }
    }

    private void recordRefused(BlockPos pos, HazardReport report) {
        JsonObject o = report.toJson();
        o.addProperty("x", pos.getX());
        o.addProperty("y", pos.getY());
        o.addProperty("z", pos.getZ());
        synchronized (stateLock) {
            if (refusedBlocks.size() < 256) {
                refusedBlocks.add(o);
            }
        }
        publishMineEvent("refused", "WARN", o.deepCopy());
    }

    private void recordSkipped(BlockPos pos, String reason) {
        JsonObject o = new JsonObject();
        o.addProperty("x", pos.getX());
        o.addProperty("y", pos.getY());
        o.addProperty("z", pos.getZ());
        o.addProperty("reason", reason);
        synchronized (stateLock) {
            if (skippedBlocks.size() < 256) {
                skippedBlocks.add(o);
            }
        }
    }

    private JsonObject buildProgressPayload(String message) {
        JsonObject o = new JsonObject();
        o.addProperty("taskId", id);
        o.addProperty("mode", mode.name());
        o.addProperty("message", message);
        o.addProperty("blocksBroken", blocksBroken);
        o.addProperty("sealsPlaced", sealsPlaced);
        o.addProperty("torchesPlaced", torchesPlaced);
        o.addProperty("totalPlanned", totalPlanned);
        return o;
    }

    private static JsonObject buildBreachPayload(BlockPos pos, String fluidKind, boolean sealed) {
        JsonObject o = new JsonObject();
        o.addProperty("x", pos.getX());
        o.addProperty("y", pos.getY());
        o.addProperty("z", pos.getZ());
        o.addProperty("fluid", fluidKind);
        o.addProperty("sealed", sealed);
        return o;
    }

    private void publishMineEvent(String eventName, String severity, JsonObject payload) {
        payload.addProperty("event", eventName);
        try {
            context.publish("mine", severity, payload);
        } catch (Throwable ignored) {
            // Event sink errors must not interrupt mining.
        }
    }
}
