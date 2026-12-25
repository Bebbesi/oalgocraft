package com.oalgocraft.mind.autonomy;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.api.RpcHandler;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import com.oalgocraft.mind.core.TaskManager;
import java.lang.reflect.Field;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.MultiPlayerGameMode;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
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
    public static final int DEFAULT_MIN_DURABILITY_RESERVE = 10;
    public static final int DEFAULT_TORCH_INTERVAL = 8;
    public static final int DEFAULT_MAX_BLOCK_TICKS = 240;
    public static final int DEFAULT_APPROACH_TICKS = 60;
    public static final int DEFAULT_PICKUP_TICKS = 25;
    public static final int DEFAULT_MAX_TOTAL_TICKS = 36_000;
    private static final double DEFAULT_REACH_MARGIN = 0.25;
    private static final double ITEM_PICKUP_RADIUS = 4.5;
    private static final double ITEM_ARRIVAL_DIST_SQR = 1.1 * 1.1;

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

    /** Pure-Java block lookup used by unit tests and offline safety evaluation. */
    @FunctionalInterface
    public interface BlockClassifier {
        /** Returns canonical block ID at {@code (x, y, z)}, e.g. {@code "minecraft:stone"}. */
        String blockIdAt(int x, int y, int z);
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
            return new HazardReport(true, List.of(), "", 0, "Safe to break");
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
    private final BlockPos originPos;
    private final BlockPos cornerB;
    private final List<BlockPos> targets = new ArrayList<>();
    private final Set<BlockPos> torchAnchors = new HashSet<>();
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
    private String lastToolName = "";
    private boolean movingVirtual = false;

    public SafeMinerTask(
            String id,
            Mode mode,
            BlockPos originPos,
            BlockPos cornerB,
            Options options,
            MindContext context
    ) {
        this.id = (id == null || id.isBlank()) ? nextId(mode != null ? mode : Mode.SINGLE) : id;
        this.mode = mode != null ? mode : Mode.SINGLE;
        this.originPos = originPos != null ? originPos.immutable() : null;
        this.cornerB = cornerB != null ? cornerB.immutable() : null;
        this.options = options != null ? options : Options.defaults();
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
                task = single(pos, opts, ctx);
            }
            case VEIN -> {
                if (!hasCoords(params, "x", "y", "z")) {
                    return JsonUtil.err("INVALID_PARAMS", "mine.vein requires integer x, y, z");
                }
                BlockPos pos = new BlockPos(
                        JsonUtil.getInt(params, "x", 0),
                        JsonUtil.getInt(params, "y", 0),
                        JsonUtil.getInt(params, "z", 0));
                task = vein(pos, opts, ctx);
            }
            case TUNNEL -> {
                BlockPos explicitStart = hasCoords(params, "x", "y", "z")
                        ? new BlockPos(
                                JsonUtil.getInt(params, "x", 0),
                                JsonUtil.getInt(params, "y", 0),
                                JsonUtil.getInt(params, "z", 0))
                        : null;
                task = tunnel(explicitStart, opts, ctx);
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
                task = quarry(a, b, opts, ctx);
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
        return out;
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

        Optional<MindMainThreadExecutor> execOpt = ctx.findService(MindMainThreadExecutor.class);
        try {
            HazardReport report;
            if (execOpt.isPresent()) {
                report = execOpt.get().call(() -> evaluateLiveSafety(Minecraft.getInstance(), pos, allowWater));
            } else {
                Minecraft mc = Minecraft.getInstance();
                if (mc != null && !mc.isSameThread()) {
                    return JsonUtil.err("WRONG_THREAD", "MindMainThreadExecutor not registered for off-thread safety check");
                }
                report = evaluateLiveSafety(mc, pos, allowWater);
            }
            JsonObject out = report.toJson();
            out.addProperty("ok", true);
            out.addProperty("x", pos.getX());
            out.addProperty("y", pos.getY());
            out.addProperty("z", pos.getZ());
            out.addProperty("safeToBreak", isSafeToBreak(report));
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

    /**
     * Evaluates pre-break safety in pure Java over any {@link BlockClassifier}:
     * <ul>
     *   <li>Target block bounds and unbreakable check.</li>
     *   <li>All 6 adjacent faces for lava, water, and fire.</li>
     *   <li>Overhead column 3 blocks up ({@code y+1..y+3}) for lava, water, gravel/sand/anvil/falling blocks.</li>
     *   <li>Underfoot column 4 blocks down ({@code y-1..y-4}) for open cave/void drop ({@code >= 4}) or open lava.</li>
     * </ul>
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

        Set<HazardReason> reasons = new LinkedHashSet<>();
        List<String> notes = new ArrayList<>();

        String targetId = normalizeId(world.blockIdAt(x, y, z));
        if (isUnbreakableId(targetId)) {
            reasons.add(HazardReason.UNBREAKABLE);
            notes.add("target is unbreakable (" + targetId + ")");
        }

        // 1. All 6 adjacent faces
        int[][] adj = {
                {1, 0, 0}, {-1, 0, 0},
                {0, 1, 0}, {0, -1, 0},
                {0, 0, 1}, {0, 0, -1}
        };
        for (int[] d : adj) {
            int nx = x + d[0];
            int ny = y + d[1];
            int nz = z + d[2];
            if (ny < minY || ny > maxY) {
                continue;
            }
            String nid = normalizeId(world.blockIdAt(nx, ny, nz));
            if (isLavaId(nid)) {
                reasons.add(HazardReason.LAVA_ADJACENT);
                if (d[1] == 1) {
                    reasons.add(HazardReason.LAVA_ABOVE);
                } else if (d[1] == -1) {
                    reasons.add(HazardReason.LAVA_BELOW);
                }
                notes.add("lava adjacent at (" + nx + "," + ny + "," + nz + ")");
            } else if (isWaterId(nid)) {
                reasons.add(HazardReason.WATER_BREACH);
                notes.add("water adjacent at (" + nx + "," + ny + "," + nz + ")");
            } else if (isFireId(nid)) {
                reasons.add(HazardReason.FIRE_ADJACENT);
                notes.add("fire adjacent at (" + nx + "," + ny + "," + nz + ")");
            }
        }

        // 2. Overhead column 3 blocks up (y+1..y+3)
        for (int dy = 1; dy <= DEFAULT_OVERHEAD_CHECK; dy++) {
            int oy = y + dy;
            if (oy > maxY) {
                break;
            }
            String oid = normalizeId(world.blockIdAt(x, oy, z));
            if (isLavaId(oid)) {
                reasons.add(HazardReason.LAVA_ABOVE);
                notes.add("lava " + dy + " block(s) above (" + oid + ")");
            } else if (isWaterId(oid)) {
                reasons.add(HazardReason.WATER_BREACH);
                notes.add("water " + dy + " block(s) above (" + oid + ")");
            } else if (isFallingBlockId(oid)) {
                reasons.add(HazardReason.OVERHEAD_GRAVEL);
                notes.add("falling block " + dy + " block(s) above (" + oid + ")");
            }
        }

        // 3. Underfoot column 4 blocks down (y-1..y-4)
        int dropDepth = 0;
        boolean hitSolidFloor = false;
        for (int dy = 1; dy <= DEFAULT_UNDERFOOT_CHECK; dy++) {
            int by = y - dy;
            if (by < minY) {
                if (!hitSolidFloor) {
                    reasons.add(HazardReason.VOID_BELOW);
                    notes.add("world bottom below within " + dy + " blocks");
                }
                break;
            }
            String bid = normalizeId(world.blockIdAt(x, by, z));
            if (isLavaId(bid)) {
                if (!hitSolidFloor) {
                    reasons.add(HazardReason.LAVA_BELOW);
                    notes.add("open lava " + dy + " block(s) below");
                }
                break;
            }
            if (isWaterId(bid)) {
                // Water cushions fall; adjacent water at dy=1 is already recorded above.
                break;
            }
            if (isAirOrPassableId(bid)) {
                if (!hitSolidFloor) {
                    dropDepth++;
                }
            } else {
                hitSolidFloor = true;
                break;
            }
        }
        if (!hitSolidFloor && dropDepth >= DEFAULT_UNDERFOOT_CHECK) {
            reasons.add(HazardReason.VOID_BELOW);
            notes.add("open drop of >= " + dropDepth + " blocks below");
        }

        return buildReport(reasons, dropDepth, notes, allowWater);
    }

    private static HazardReport buildReport(
            Set<HazardReason> reasons,
            int dropDepth,
            List<String> notes,
            boolean allowWater
    ) {
        if (reasons.isEmpty()) {
            return new HazardReport(true, List.of(), "", dropDepth, "Safe to break");
        }
        List<HazardReason> list = List.copyOf(reasons);
        boolean onlyWater = list.size() == 1 && list.get(0) == HazardReason.WATER_BREACH;
        boolean safe = allowWater && onlyWater;
        String primary = prioritizePrimaryReason(list).name();
        String detail = notes.isEmpty() ? primary : String.join("; ", notes);
        return new HazardReport(safe, list, primary, dropDepth, detail);
    }

    private static HazardReason prioritizePrimaryReason(List<HazardReason> reasons) {
        HazardReason[] priority = {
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
        for (HazardReason p : priority) {
            if (reasons.contains(p)) {
                return p;
            }
        }
        return reasons.get(0);
    }

    public static String normalizeId(String raw) {
        if (raw == null || raw.isBlank()) {
            return "minecraft:air";
        }
        String s = raw.trim().toLowerCase(Locale.ROOT);
        int bracket = s.indexOf('[');
        if (bracket >= 0) {
            s = s.substring(0, bracket);
        }
        return s.contains(":") ? s : "minecraft:" + s;
    }

    public static boolean isLavaId(String raw) {
        String id = normalizeId(raw);
        return id.equals("minecraft:lava")
                || id.equals("minecraft:flowing_lava")
                || id.endsWith(":lava")
                || id.endsWith(":flowing_lava");
    }

    public static boolean isWaterId(String raw) {
        String id = normalizeId(raw);
        return id.equals("minecraft:water")
                || id.equals("minecraft:flowing_water")
                || id.endsWith(":water")
                || id.endsWith(":flowing_water");
    }

    public static boolean isFireId(String raw) {
        String id = normalizeId(raw);
        return id.equals("minecraft:fire") || id.equals("minecraft:soul_fire");
    }

    public static boolean isFallingBlockId(String raw) {
        String id = normalizeId(raw);
        String path = id.substring(id.indexOf(':') + 1);
        return path.equals("gravel")
                || path.equals("suspicious_gravel")
                || path.equals("sand")
                || path.equals("red_sand")
                || path.equals("suspicious_sand")
                || path.equals("anvil")
                || path.equals("chipped_anvil")
                || path.equals("damaged_anvil")
                || path.equals("pointed_dripstone")
                || path.equals("dragon_egg")
                || path.endsWith("_concrete_powder");
    }

    public static boolean isUnbreakableId(String raw) {
        String id = normalizeId(raw);
        String path = id.substring(id.indexOf(':') + 1);
        return path.equals("bedrock")
                || path.equals("barrier")
                || path.equals("command_block")
                || path.equals("chain_command_block")
                || path.equals("repeating_command_block")
                || path.equals("structure_block")
                || path.equals("structure_void")
                || path.equals("jigsaw")
                || path.equals("end_portal")
                || path.equals("end_portal_frame")
                || path.equals("end_gateway")
                || path.equals("reinforced_deepslate");
    }

    public static boolean isAirOrPassableId(String raw) {
        String id = normalizeId(raw);
        String path = id.substring(id.indexOf(':') + 1);
        return path.equals("air")
                || path.equals("cave_air")
                || path.equals("void_air")
                || path.equals("short_grass")
                || path.equals("tall_grass")
                || path.equals("snow")
                || path.equals("torch")
                || path.equals("wall_torch")
                || path.equals("soul_torch")
                || path.equals("soul_wall_torch")
                || path.equals("copper_torch")
                || path.equals("copper_wall_torch")
                || path.equals("redstone_torch")
                || path.equals("redstone_wall_torch")
                || path.equals("vine")
                || path.equals("glow_lichen")
                || path.equals("light");
    }

    /** Pure-logic preferred tool category heuristic for a block ID. */
    public static ToolCategory selectBestToolCategory(String blockId) {
        String id = normalizeId(blockId);
        String path = id.substring(id.indexOf(':') + 1);
        if (path.contains("leaves") || path.contains("wool") || path.equals("cobweb")
                || path.equals("vine") || path.equals("glow_lichen")) {
            return ToolCategory.SHEARS;
        }
        if (path.contains("dirt") || path.contains("sand") || path.contains("gravel")
                || path.contains("clay") || path.contains("mud") || path.contains("snow")
                || path.equals("grass_block") || path.equals("podzol") || path.equals("mycelium")) {
            return ToolCategory.SHOVEL;
        }
        if (path.contains("log") || path.contains("wood") || path.contains("plank")
                || path.contains("chest") || path.contains("barrel") || path.contains("fence")
                || path.contains("door") || path.contains("trapdoor") || path.contains("crafting_table")) {
            return ToolCategory.AXE;
        }
        if (path.contains("hay_block") || path.contains("sponge") || path.contains("sculk")
                || path.contains("moss_block") || path.contains("target") || path.contains("wart_block")) {
            return ToolCategory.HOE;
        }
        if (path.contains("stone") || path.contains("ore") || path.contains("deepslate")
                || path.contains("obsidian") || path.contains("netherrack") || path.contains("blackstone")
                || path.contains("basalt") || path.contains("brick") || path.contains("concrete")
                || path.contains("iron_block") || path.contains("gold_block") || path.contains("copper")
                || path.contains("ancient_debris") || path.contains("terracotta") || path.contains("quartz")) {
            return ToolCategory.PICKAXE;
        }
        return ToolCategory.ANY;
    }

    /** Pure geometry helper computing tunnel break coordinates ({@code 1x2} or {@code 3x3}). */
    public static List<BlockPos> computeTunnelPositions(
            BlockPos startFeet,
            Direction direction,
            int length,
            boolean threeByThree
    ) {
        if (startFeet == null) {
            return List.of();
        }
        Direction fwd = (direction == null || direction.getAxis() == Direction.Axis.Y)
                ? Direction.NORTH
                : direction;
        int clampedLen = Math.clamp(length, 1, MAX_TUNNEL_LENGTH);
        int fx = fwd.getStepX();
        int fz = fwd.getStepZ();
        int rx = -fz;
        int rz = fx;

        List<BlockPos> out = new ArrayList<>();
        for (int step = 1; step <= clampedLen; step++) {
            int cx = startFeet.getX() + fx * step;
            int cy = startFeet.getY();
            int cz = startFeet.getZ() + fz * step;
            if (threeByThree) {
                int[] sideOrder = {0, -1, 1};
                for (int dy = 2; dy >= 0; dy--) {
                    for (int side : sideOrder) {
                        out.add(new BlockPos(cx + rx * side, cy + dy, cz + rz * side));
                    }
                }
            } else {
                // Mine head block first so overhead lava/gravel checks fire before opening feet.
                out.add(new BlockPos(cx, cy + 1, cz));
                out.add(new BlockPos(cx, cy, cz));
            }
        }
        return out;
    }

    /** Pure geometry helper computing quarry coordinates in top-down boustrophedon (snake) order. */
    public static List<BlockPos> computeQuarryPositions(BlockPos cornerA, BlockPos cornerB) {
        if (cornerA == null || cornerB == null) {
            return List.of();
        }
        int minX = Math.min(cornerA.getX(), cornerB.getX());
        int maxX = Math.max(cornerA.getX(), cornerB.getX());
        int minY = Math.min(cornerA.getY(), cornerB.getY());
        int maxY = Math.max(cornerA.getY(), cornerB.getY());
        int minZ = Math.min(cornerA.getZ(), cornerB.getZ());
        int maxZ = Math.max(cornerA.getZ(), cornerB.getZ());

        List<BlockPos> out = new ArrayList<>();
        for (int y = maxY; y >= minY && out.size() < MAX_QUARRY_BLOCKS; y--) {
            boolean forwardX = true;
            for (int z = minZ; z <= maxZ && out.size() < MAX_QUARRY_BLOCKS; z++) {
                if (forwardX) {
                    for (int x = minX; x <= maxX && out.size() < MAX_QUARRY_BLOCKS; x++) {
                        out.add(new BlockPos(x, y, z));
                    }
                } else {
                    for (int x = maxX; x >= minX && out.size() < MAX_QUARRY_BLOCKS; x--) {
                        out.add(new BlockPos(x, y, z));
                    }
                }
                forwardX = !forwardX;
            }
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

    /** Evaluates pre-break safety directly against a live MC 26.4 {@link Level}. */
    public static HazardReport checkBlockSafety(Level level, BlockPos pos, boolean allowWater) {
        if (level == null || pos == null) {
            return new HazardReport(
                    false,
                    List.of(HazardReason.OUT_OF_WORLD),
                    HazardReason.OUT_OF_WORLD.name(),
                    0,
                    "Level or target position is null");
        }
        if (!level.isInWorldBounds(pos) || !level.isLoaded(pos)) {
            return new HazardReport(
                    false,
                    List.of(HazardReason.OUT_OF_WORLD),
                    HazardReason.OUT_OF_WORLD.name(),
                    0,
                    "Position is outside world bounds or chunk not loaded");
        }

        Set<HazardReason> reasons = new LinkedHashSet<>();
        List<String> notes = new ArrayList<>();

        BlockState targetState = level.getBlockState(pos);
        String targetId = blockId(targetState.getBlock());
        if (targetState.getDestroySpeed(level, pos) < 0.0f || isUnbreakableId(targetId)) {
            reasons.add(HazardReason.UNBREAKABLE);
            notes.add("unbreakable block (" + targetId + ")");
        }

        // 1. All 6 adjacent faces
        for (Direction dir : ALL_DIRECTIONS) {
            BlockPos neighbor = pos.relative(dir);
            if (!level.isInWorldBounds(neighbor)) {
                continue;
            }
            if (!level.isLoaded(neighbor)) {
                reasons.add(HazardReason.OUT_OF_WORLD);
                notes.add("unloaded neighbor " + dir.name());
                continue;
            }
            BlockState ns = level.getBlockState(neighbor);
            FluidState nf = level.getFluidState(neighbor);
            if (isLavaState(ns, nf)) {
                reasons.add(HazardReason.LAVA_ADJACENT);
                if (dir == Direction.UP) {
                    reasons.add(HazardReason.LAVA_ABOVE);
                } else if (dir == Direction.DOWN) {
                    reasons.add(HazardReason.LAVA_BELOW);
                }
                notes.add("lava adjacent (" + dir.name() + ")");
            } else if (isWaterState(ns, nf)) {
                reasons.add(HazardReason.WATER_BREACH);
                notes.add("water adjacent (" + dir.name() + ")");
            } else if (ns.is(Blocks.FIRE) || ns.is(Blocks.SOUL_FIRE)) {
                reasons.add(HazardReason.FIRE_ADJACENT);
                notes.add("fire adjacent (" + dir.name() + ")");
            }
        }

        // 2. Overhead column 3 blocks up
        for (int dy = 1; dy <= DEFAULT_OVERHEAD_CHECK; dy++) {
            BlockPos above = pos.relative(Direction.UP, dy);
            if (!level.isInWorldBounds(above)) {
                break;
            }
            if (!level.isLoaded(above)) {
                reasons.add(HazardReason.OUT_OF_WORLD);
                notes.add("unloaded block " + dy + " above");
                break;
            }
            BlockState as = level.getBlockState(above);
            FluidState af = level.getFluidState(above);
            if (isLavaState(as, af)) {
                reasons.add(HazardReason.LAVA_ABOVE);
                notes.add("lava " + dy + " block(s) above");
            } else if (isWaterState(as, af)) {
                reasons.add(HazardReason.WATER_BREACH);
                notes.add("water " + dy + " block(s) above");
            } else if (isFallingState(as)) {
                reasons.add(HazardReason.OVERHEAD_GRAVEL);
                notes.add("falling block " + dy + " block(s) above (" + blockId(as.getBlock()) + ")");
            }
        }

        // 3. Underfoot column 4 blocks down
        int dropDepth = 0;
        boolean hitSolidFloor = false;
        for (int dy = 1; dy <= DEFAULT_UNDERFOOT_CHECK; dy++) {
            BlockPos below = pos.relative(Direction.DOWN, dy);
            if (!level.isInWorldBounds(below)) {
                if (!hitSolidFloor) {
                    reasons.add(HazardReason.VOID_BELOW);
                    notes.add("world bottom within " + dy + " blocks below");
                }
                break;
            }
            if (!level.isLoaded(below)) {
                reasons.add(HazardReason.OUT_OF_WORLD);
                notes.add("unloaded block " + dy + " below");
                break;
            }
            BlockState bs = level.getBlockState(below);
            FluidState bf = level.getFluidState(below);
            if (isLavaState(bs, bf)) {
                if (!hitSolidFloor) {
                    reasons.add(HazardReason.LAVA_BELOW);
                    notes.add("open lava " + dy + " block(s) below");
                }
                break;
            }
            if (isWaterState(bs, bf)) {
                break;
            }
            if (bs.isAir() || bs.canBeReplaced()) {
                if (!hitSolidFloor) {
                    dropDepth++;
                }
            } else {
                hitSolidFloor = true;
                break;
            }
        }
        if (!hitSolidFloor && dropDepth >= DEFAULT_UNDERFOOT_CHECK) {
            reasons.add(HazardReason.VOID_BELOW);
            notes.add("open drop of >= " + dropDepth + " blocks below");
        }

        return buildReport(reasons, dropDepth, notes, allowWater);
    }

    @SuppressWarnings("deprecation")
    private static boolean isLavaState(BlockState state, FluidState fluid) {
        if (state.is(Blocks.LAVA)) {
            return true;
        }
        if (fluid.isEmpty()) {
            return false;
        }
        return fluid.is(FluidTags.LAVA) || isLavaId(fluidId(fluid.getType()));
    }

    @SuppressWarnings("deprecation")
    private static boolean isWaterState(BlockState state, FluidState fluid) {
        if (state.is(Blocks.WATER)) {
            return true;
        }
        if (fluid.isEmpty()) {
            return false;
        }
        return fluid.is(FluidTags.WATER) || isWaterId(fluidId(fluid.getType()));
    }

    private static String fluidId(net.minecraft.world.level.material.Fluid fluid) {
        Identifier key = BuiltInRegistries.FLUID.getKey(fluid);
        return key != null ? key.toString() : "minecraft:empty";
    }

    private static boolean isFallingState(BlockState state) {
        Block block = state.getBlock();
        return block instanceof FallingBlock
                || state.is(Blocks.GRAVEL)
                || state.is(Blocks.SUSPICIOUS_GRAVEL)
                || state.is(Blocks.SAND)
                || state.is(Blocks.RED_SAND)
                || state.is(Blocks.SUSPICIOUS_SAND)
                || state.is(Blocks.ANVIL)
                || state.is(Blocks.CHIPPED_ANVIL)
                || state.is(Blocks.DAMAGED_ANVIL)
                || state.is(Blocks.POINTED_DRIPSTONE)
                || isFallingBlockId(blockId(block));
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
        o.addProperty("lastTool", lastToolName);
        if (activeTarget != null) {
            o.addProperty("activeTarget", activeTarget.getX() + "," + activeTarget.getY() + "," + activeTarget.getZ());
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
        targets.clear();
        torchAnchors.clear();

        switch (mode) {
            case SINGLE -> {
                if (originPos != null) {
                    targets.add(originPos);
                }
            }
            case VEIN -> {
                if (originPos != null) {
                    targets.addAll(floodFillVein(level, originPos, options.maxVeinBlocks(), options.diagonalVein()));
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
                targets.addAll(computeTunnelPositions(startFeet, dir, options.tunnelLength(), options.threeByThree()));
                if (options.placeTorches()) {
                    for (int step = options.torchInterval(); step <= options.tunnelLength(); step += options.torchInterval()) {
                        torchAnchors.add(startFeet.relative(dir, step));
                    }
                }
            }
            case QUARRY -> {
                if (originPos != null && cornerB != null) {
                    targets.addAll(computeQuarryPositions(originPos, cornerB));
                }
            }
        }

        totalPlanned = targets.size();
        cursor = 0;
        maxTotalTicks = Math.clamp(Math.max(1200, totalPlanned * (options.maxBlockTicks() + 40)), 1200, DEFAULT_MAX_TOTAL_TICKS);

        if (targets.isEmpty()) {
            fail("NO_TARGETS", "No valid target blocks found for mode " + mode.name(), mc);
            return;
        }
        publishMineEvent("start", "INFO", buildProgressPayload("Started " + mode.name() + " with " + totalPlanned + " target(s)"));
        phase = Phase.MINING;
        tickMining(mc, player, level, mc.gameMode);
    }

    private static List<BlockPos> floodFillVein(Level level, BlockPos seed, int maxBlocks, boolean diagonal) {
        if (!level.isInWorldBounds(seed) || !level.isLoaded(seed)) {
            return List.of();
        }
        BlockState seedState = level.getBlockState(seed);
        if (seedState.isAir() || isLavaState(seedState, level.getFluidState(seed))
                || isWaterState(seedState, level.getFluidState(seed))) {
            return List.of();
        }
        Block targetBlock = seedState.getBlock();
        int cap = Math.clamp(maxBlocks, 1, MAX_VEIN_BLOCKS);

        List<BlockPos> found = new ArrayList<>();
        Set<BlockPos> visited = new HashSet<>();
        Deque<BlockPos> queue = new ArrayDeque<>();
        visited.add(seed);
        queue.add(seed);

        while (!queue.isEmpty() && found.size() < cap) {
            BlockPos p = queue.poll();
            if (!level.isInWorldBounds(p) || !level.isLoaded(p)) {
                continue;
            }
            if (!level.getBlockState(p).is(targetBlock)) {
                continue;
            }
            found.add(p.immutable());

            if (diagonal) {
                for (int dx = -1; dx <= 1; dx++) {
                    for (int dy = -1; dy <= 1; dy++) {
                        for (int dz = -1; dz <= 1; dz++) {
                            if (dx == 0 && dy == 0 && dz == 0) {
                                continue;
                            }
                            BlockPos n = new BlockPos(p.getX() + dx, p.getY() + dy, p.getZ() + dz);
                            if (visited.add(n)) {
                                queue.add(n);
                            }
                        }
                    }
                }
            } else {
                for (Direction d : ALL_DIRECTIONS) {
                    BlockPos n = p.relative(d);
                    if (visited.add(n)) {
                        queue.add(n);
                    }
                }
            }
        }

        found.sort(Comparator.comparingDouble(p -> p.distSqr(seed)));
        return found;
    }

    // =========================================================================
    // Active Mining Loop
    // =========================================================================

    private void tickMining(Minecraft mc, LocalPlayer player, ClientLevel level, MultiPlayerGameMode gameMode) {
        if (activeTarget == null) {
            while (cursor < targets.size()) {
                BlockPos candidate = targets.get(cursor);
                if (!level.isInWorldBounds(candidate) || !level.isLoaded(candidate)) {
                    recordSkipped(candidate, "OUT_OF_WORLD");
                    cursor++;
                    continue;
                }
                BlockState cs = level.getBlockState(candidate);
                FluidState cf = level.getFluidState(candidate);
                if (cs.isAir() || cs.canBeReplaced() || isLavaState(cs, cf) || isWaterState(cs, cf)) {
                    if (options.autoSeal() && (isLavaState(cs, cf) || (!options.allowWater() && isWaterState(cs, cf)))) {
                        trySealBreach(mc, player, level, gameMode, candidate, isLavaState(cs, cf) ? "LAVA" : "WATER");
                    }
                    cursor++;
                    continue;
                }

                HazardReport report = checkBlockSafety(level, candidate, options.allowWater());
                if (!options.force() && !isSafeToBreak(report)) {
                    recordRefused(candidate, report);
                    if (mode == Mode.SINGLE) {
                        fail("UNSAFE_BREAK:" + report.primaryReason(),
                                "Refused to break (" + candidate.getX() + "," + candidate.getY() + "," + candidate.getZ()
                                        + "): " + report.detail(),
                                mc);
                        return;
                    }
                    cursor++;
                    continue;
                }

                activeTarget = candidate;
                activeOriginalBlock = cs.getBlock();
                activeFace = chooseMiningFace(player.getEyePosition(), candidate);
                destroyStarted = false;
                activeBlockTicks = 0;
                approachTicks = 0;
                movementStuckTicks = 0;
                lastStandingCheckPos = player.blockPosition();
                break;
            }

            if (activeTarget == null) {
                finishAll(mc);
                return;
            }
        }

        // Target already broken/cleared externally or by creative instant break?
        BlockState currentState = level.getBlockState(activeTarget);
        FluidState currentFluid = level.getFluidState(activeTarget);
        if (currentState.isAir() || isLavaState(currentState, currentFluid)
                || isWaterState(currentState, currentFluid)
                || (destroyStarted && activeOriginalBlock != null && !currentState.is(activeOriginalBlock))) {
            onTargetBroken(mc, player, level, gameMode, activeTarget);
            return;
        }

        // Mid-mine hazard recheck (e.g., water/lava flowed adjacent while mining!)
        if (!options.force()) {
            HazardReport midReport = checkBlockSafety(level, activeTarget, options.allowWater());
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

        // Tool selection (hotbar + ContainerInput.SWAP from main inventory)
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

        // Aim lock onto visible face center
        activeFace = chooseMiningFace(player.getEyePosition(), activeTarget);
        Vec3 hitPoint = faceCenter(activeTarget, activeFace);
        aimAt(player, hitPoint);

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
        FluidState afterFluid = level.getFluidState(activeTarget);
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

        // Periodic tunnel torch placement
        if (mode == Mode.TUNNEL && options.placeTorches() && torchAnchors.contains(brokenPos)) {
            tryPlaceTorch(player, level, gameMode, brokenPos);
        }

        // Collect nearby dropped items if enabled
        if (options.collectDrops() && hasSafeNearbyDrop(player, level, brokenPos)) {
            pickupTicks = 0;
            phase = Phase.COLLECT_DROPS;
        } else if (cursor >= targets.size()) {
            finishAll(mc);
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

    private ToolSelection selectAndEquipBestTool(
            Minecraft mc,
            LocalPlayer player,
            MultiPlayerGameMode gameMode,
            BlockState targetState
    ) {
        Inventory inv = player.getInventory();
        int currentHotbar = inv.getSelectedSlot();
        if (player.isCreative()) {
            lastToolName = itemId(inv.getItem(currentHotbar).getItem());
            return new ToolSelection(currentHotbar, false, false, "");
        }

        boolean requiresCorrect = targetState.requiresCorrectToolForDrops();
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
            boolean correct = !stack.isEmpty() && stack.isCorrectToolForDrops(targetState);
            if (!stack.isEmpty() && stack.isDamageableItem() && minReserve > 0) {
                int remaining = stack.getMaxDamage() - stack.getDamageValue();
                if (remaining <= minReserve) {
                    if (correct) {
                        lowDurabilityCorrect = true;
                    }
                    continue;
                }
            }

            double score = scoreToolStack(stack, targetState, correct, slot < 9, slot == currentHotbar);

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
            String swappedToolName = itemId(inv.getItem(bestMainSlot).getItem());
            gameMode.handleContainerInput(
                    player.inventoryMenu.containerId,
                    bestMainSlot,
                    dstHotbar,
                    ContainerInput.SWAP,
                    player);
            lastToolName = swappedToolName;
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
        lastToolName = itemId(inv.getItem(chosen).getItem());
        return new ToolSelection(chosen, false, false, "");
    }

    private static double scoreToolStack(
            ItemStack stack,
            BlockState targetState,
            boolean correct,
            boolean inHotbar,
            boolean currentlySelected
    ) {
        if (stack.isEmpty()) {
            return targetState.requiresCorrectToolForDrops() ? -600.0 : 10.0 + (inHotbar ? 0.5 : 0.0);
        }
        float speed = stack.getDestroySpeed(targetState);
        double score = speed * 10.0;

        if (targetState.requiresCorrectToolForDrops()) {
            score += correct ? 1000.0 : -500.0;
        } else if (correct) {
            score += 50.0;
        }

        if (targetState.is(BlockTags.MINEABLE_WITH_PICKAXE) && stack.is(ItemTags.PICKAXES)) {
            score += 50.0;
        } else if (targetState.is(BlockTags.MINEABLE_WITH_SHOVEL) && stack.is(ItemTags.SHOVELS)) {
            score += 50.0;
        } else if (targetState.is(BlockTags.MINEABLE_WITH_AXE) && stack.is(ItemTags.AXES)) {
            score += 50.0;
        } else if (targetState.is(BlockTags.MINEABLE_WITH_HOE) && stack.is(ItemTags.HOES)) {
            score += 50.0;
        } else if (stack.is(Items.SHEARS) && speed > 1.5f) {
            score += 50.0;
        }

        // Avoid swinging blocks/torches/utility items when a hand or matching tool is equal.
        if (stack.getItem() instanceof BlockItem && speed <= 1.0f) {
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
        FluidState centerFluid = level.getFluidState(brokenPos);
        BlockState centerState = level.getBlockState(brokenPos);
        if (isLavaState(centerState, centerFluid)) {
            trySealBreach(mc, player, level, gameMode, brokenPos, "LAVA");
            return;
        }
        if (!options.allowWater() && isWaterState(centerState, centerFluid)) {
            trySealBreach(mc, player, level, gameMode, brokenPos, "WATER");
            return;
        }

        // Check all 6 neighbors; lava prioritized over water.
        BlockPos detectedFluidPos = null;
        String fluidKind = null;
        for (Direction d : ALL_DIRECTIONS) {
            BlockPos n = brokenPos.relative(d);
            if (!level.isInWorldBounds(n) || !level.isLoaded(n)) {
                continue;
            }
            BlockState ns = level.getBlockState(n);
            FluidState nf = level.getFluidState(n);
            if (isLavaState(ns, nf)) {
                detectedFluidPos = n;
                fluidKind = "LAVA";
                break;
            }
            if (!options.allowWater() && detectedFluidPos == null && isWaterState(ns, nf)) {
                detectedFluidPos = n;
                fluidKind = "WATER";
            }
        }
        if (detectedFluidPos != null) {
            // Placing into brokenPos plugs the wall opening immediately without getting hit.
            if (centerState.isAir() || centerState.canBeReplaced()) {
                trySealBreach(mc, player, level, gameMode, brokenPos, fluidKind);
            } else {
                trySealBreach(mc, player, level, gameMode, detectedFluidPos, fluidKind);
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
        BlockHitResult best = null;
        double bestDist = Double.MAX_VALUE;
        for (Direction d : ALL_DIRECTIONS) {
            BlockPos support = targetAir.relative(d);
            if (!level.isInWorldBounds(support) || !level.isLoaded(support)) {
                continue;
            }
            BlockState ss = level.getBlockState(support);
            FluidState sf = level.getFluidState(support);
            if (ss.isAir() || ss.canBeReplaced() || isLavaState(ss, sf) || isWaterState(ss, sf)) {
                continue;
            }
            Direction faceTowardTarget = d.getOpposite();
            Vec3 hitVec = faceCenter(support, faceTowardTarget);
            double dist = eyePos.distanceToSqr(hitVec);
            if (dist < bestDist) {
                bestDist = dist;
                best = new BlockHitResult(hitVec, faceTowardTarget, support, false);
            }
        }
        return best;
    }

    // =========================================================================
    // Periodic Torch Placement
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
        if (!level.getBlockState(floorAirPos).isAir() || !isWithinReach(player, floorAirPos)) {
            return;
        }
        if (level.getBrightness(LightLayer.BLOCK, floorAirPos) >= 8) {
            return;
        }
        BlockPos support = floorAirPos.relative(Direction.DOWN);
        if (!level.isInWorldBounds(support) || !level.isLoaded(support)) {
            return;
        }
        BlockState supportState = level.getBlockState(support);
        if (!supportState.isCollisionShapeFullBlock(level, support)) {
            return;
        }
        int torchSlot = findAndPrepareTorchSlot(player, gameMode);
        if (torchSlot < 0) {
            return;
        }
        Inventory inv = player.getInventory();
        int prevSlot = inv.getSelectedSlot();
        inv.setSelectedSlot(torchSlot);
        Vec3 hitVec = faceCenter(support, Direction.UP);
        aimAt(player, hitVec);
        InteractionResult res = gameMode.useItemOn(
                player,
                InteractionHand.MAIN_HAND,
                new BlockHitResult(hitVec, Direction.UP, support, false));
        if (res.consumesAction()) {
            torchesPlaced++;
            SwingAnimation anim = player.getItemInHand(InteractionHand.MAIN_HAND)
                    .getOrDefault(DataComponents.ATTACK_ANIMATION, SwingAnimation.DEFAULT);
            player.swing(InteractionHand.MAIN_HAND, anim, false);
        }
        inv.setSelectedSlot(prevSlot);
    }

    private static int findAndPrepareTorchSlot(LocalPlayer player, MultiPlayerGameMode gameMode) {
        Inventory inv = player.getInventory();
        for (int i = 0; i < 9; i++) {
            if (isTorchItem(inv.getItem(i))) {
                return i;
            }
        }
        if (player.containerMenu != player.inventoryMenu) {
            return -1;
        }
        for (int i = 9; i < 36; i++) {
            if (isTorchItem(inv.getItem(i))) {
                int dst = chooseSwapHotbarSlot(inv, inv.getSelectedSlot());
                gameMode.handleContainerInput(player.inventoryMenu.containerId, i, dst, ContainerInput.SWAP, player);
                return dst;
            }
        }
        return -1;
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
        for (ItemEntity item : items) {
            if (!item.isAlive() || item.getItem().isEmpty()) {
                continue;
            }
            BlockPos ip = BlockPos.containing(item.position().x, item.position().y, item.position().z);
            if (!isSafeToStandAt(level, ip)) {
                continue;
            }
            double dist = player.position().distanceToSqr(item.position());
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
            if (cursor >= targets.size()) {
                finishAll(mc);
            }
            return;
        }
        moveToward(player, level, target.position().x, target.position().y, target.position().z);
    }

    private boolean isSafeToStandAt(Level level, BlockPos feet) {
        if (!level.isInWorldBounds(feet) || !level.isLoaded(feet)) {
            return false;
        }
        BlockState fs = level.getBlockState(feet);
        FluidState ff = level.getFluidState(feet);
        if (isLavaState(fs, ff) || fs.is(Blocks.FIRE) || fs.is(Blocks.SOUL_FIRE) || fs.is(Blocks.CACTUS)) {
            return false;
        }
        // Check drop depth below feet (never walk into a 4+ block drop or open lava)
        int drop = 0;
        for (int dy = 1; dy <= DEFAULT_UNDERFOOT_CHECK; dy++) {
            BlockPos below = feet.relative(Direction.DOWN, dy);
            if (!level.isInWorldBounds(below) || !level.isLoaded(below)) {
                return false;
            }
            BlockState bs = level.getBlockState(below);
            FluidState bf = level.getFluidState(below);
            if (isLavaState(bs, bf)) {
                return false;
            }
            if (bs.isAir() || bs.canBeReplaced()) {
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
        Vec3 center = Vec3.atCenterOf(pos);
        return eye.distanceToSqr(center) <= maxDist * maxDist || player.isWithinBlockInteractionRange(pos, 0.0);
    }

    private static Direction chooseMiningFace(Vec3 eyePos, BlockPos pos) {
        Vec3 center = Vec3.atCenterOf(pos);
        double dx = eyePos.x - center.x;
        double dy = eyePos.y - center.y;
        double dz = eyePos.z - center.z;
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
        Vec3 eye = player.getEyePosition();
        double dx = target.x - eye.x;
        double dy = target.y - eye.y;
        double dz = target.z - eye.z;
        double horiz = Math.sqrt(dx * dx + dz * dz);
        float yaw = (float) (Mth.atan2(dz, dx) * (180.0 / Math.PI)) - 90.0f;
        float pitch = (float) (-(Mth.atan2(dy, horiz) * (180.0 / Math.PI)));
        player.setYRot(Mth.wrapDegrees(yaw));
        player.setXRot(Math.clamp(pitch, -90.0f, 90.0f));
    }

    private void moveToward(LocalPlayer player, ClientLevel level, double tx, double ty, double tz) {
        aimAt(player, new Vec3(tx, player.getEyePosition().y, tz));
        BlockPos feet = player.blockPosition();
        if (lastStandingCheckPos != null && lastStandingCheckPos.equals(feet)) {
            movementStuckTicks++;
        } else {
            lastStandingCheckPos = feet;
            movementStuckTicks = 0;
        }
        boolean jump = ty > player.position().y + 0.6 || movementStuckTicks >= 8;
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
