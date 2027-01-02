package com.oalgocraft.mind.motor;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.MultiPlayerGameMode;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.protocol.game.ServerboundMovePlayerPacket;
import net.minecraft.network.protocol.game.ServerboundPlayerInputPacket;
import net.minecraft.network.protocol.game.ServerboundPunchPacket;
import net.minecraft.network.protocol.game.ServerboundSetCarriedItemPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.player.Input;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.inventory.InventoryMenu;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Reach-checked block placement, machine/multiblock interaction, block breaking,
 * held item use (buckets, wrenches, food, spawn eggs), and entity interaction engine
 * targeting Minecraft 26.4 / NeoForge 26.4.0.32-beta.
 */
public final class BlockInteractionEngine {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.block");
    private static final BlockInteractionEngine INSTANCE = new BlockInteractionEngine();

    public static final double DEFAULT_REACH = 4.5;
    public static final double MAX_ALLOWED_REACH = 5.0;
    private static final long DEFAULT_TIMEOUT_MS = 15_000L;

    /** Face-relative (u, v) samples prioritizing center, floor-safe low point (ty + 0.2), and edges. */
    private static final double[][] FACE_SAMPLES = {
            {0.5, 0.5},
            {0.5, 0.2},
            {0.5, 0.8},
            {0.25, 0.5},
            {0.75, 0.5}
    };

    private static final Direction[] ALL_DIRECTIONS = Direction.values();
    private static final Direction[] STANDING_DIRECTIONS = {
            Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST, Direction.UP
    };
    private static final double[] STANDING_BACKOFFS = {1.5, 2.0, 1.0, 2.5};
    private static final String[] APPROACH_FACE_KEYS = {"approach_faces", "approachFaces"};
    private static final String[] BLOCKING_ITEM_KEYWORDS = {
            "wrench", "hammer", "screwdriver", "wand", "crowbar", "multitool", "configurator",
            "creative_motor", "bucket", "shears", "brush", "flint_and_steel", "fire_charge",
            "sponge", "name_tag", "saddle"
    };

    private final AtomicBoolean eventBusRegistered = new AtomicBoolean(false);
    private final CopyOnWriteArrayList<TickTask> activeTasks = new CopyOnWriteArrayList<>();

    public BlockInteractionEngine() {
    }

    public static BlockInteractionEngine get() {
        return INSTANCE;
    }

    /** Registers this service and all {@code block.*} + {@code entity.interact} RPCs. */
    public synchronized void register(MindContext ctx) {
        if (ctx == null) {
            return;
        }
        ctx.registerService(BlockInteractionEngine.class, this);
        ctx.registerRpc("block.place", this::rpcBlockPlace);
        ctx.registerRpc("block.interact", this::rpcBlockInteract);
        ctx.registerRpc("block.break", this::rpcBlockBreak);
        ctx.registerRpc("block.use_item", this::rpcBlockUseItem);
        ctx.registerRpc("entity.interact", this::rpcEntityInteract);
        ensureTickListener();
        LOG.info("[oalgomind] Registered BlockInteractionEngine RPCs (block.place, block.interact, block.break, block.use_item, entity.interact)");
    }

    public static void registerAll() {
        INSTANCE.register(MindContext.get());
    }

    private void ensureTickListener() {
        if (eventBusRegistered.compareAndSet(false, true)) {
            NeoForge.EVENT_BUS.register(this);
        }
    }

    /** Fails pending interaction futures and detaches the client tick listener during shutdown. */
    public void shutdown() {
        List<TickTask> pending = new ArrayList<>(activeTasks);
        activeTasks.clear();
        for (TickTask task : pending) {
            task.complete(JsonUtil.err("SHUTTING_DOWN", "BlockInteractionEngine is shutting down"));
        }
        if (eventBusRegistered.compareAndSet(true, false)) {
            try {
                NeoForge.EVENT_BUS.unregister(this);
            } catch (LinkageError | RuntimeException ignored) {
                // Safe shutdown if event bus is unavailable or already torn down.
            }
        }
    }

    @SubscribeEvent
    public void onClientTick(ClientTickEvent.Post event) {
        if (activeTasks.isEmpty()) {
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.level == null || mc.player == null || mc.gameMode == null) {
            for (TickTask task : activeTasks) {
                task.complete(JsonUtil.err("NOT_IN_WORLD", "World or player unloaded while executing interaction"));
            }
            activeTasks.clear();
            return;
        }
        for (TickTask task : activeTasks) {
            try {
                if (task.tick(mc)) {
                    activeTasks.remove(task);
                }
            } catch (Throwable t) {
                LOG.warn("[oalgomind] BlockInteractionEngine tick task failed", t);
                task.complete(JsonUtil.err("INTERNAL_ERROR", t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName()));
                activeTasks.remove(task);
            }
        }
    }

    // -------------------------------------------------------------------------
    // RPC Handlers
    // -------------------------------------------------------------------------

    private JsonObject rpcBlockPlace(JsonObject params) {
        if (!hasCoords(params)) {
            return JsonUtil.err("BAD_PARAMS", "block.place requires integer x, y, z");
        }
        int verifyTicks = clampInt(JsonUtil.getInt(params, "verifyTicks",
                JsonUtil.getInt(params, "verify_ticks", 2)), 0, 20);
        long timeoutMs = Math.max(DEFAULT_TIMEOUT_MS, verifyTicks * 200L + 5000L);
        return executeMultiTick(mc -> startBlockPlace(mc, params, verifyTicks), timeoutMs);
    }

    private JsonObject rpcBlockInteract(JsonObject params) {
        if (!hasCoords(params)) {
            return JsonUtil.err("BAD_PARAMS", "block.interact requires integer x, y, z");
        }
        int assembleClicks = clampInt(JsonUtil.getInt(params, "assemble_clicks",
                JsonUtil.getInt(params, "assembleClicks",
                        JsonUtil.getInt(params, "clicks", 1))), 1, 32);
        int clickIntervalTicks = clampInt(JsonUtil.getInt(params, "click_interval_ticks",
                JsonUtil.getInt(params, "clickIntervalTicks", 3)), 0, 40);
        int waitTicks = clampInt(JsonUtil.getInt(params, "wait_ticks",
                JsonUtil.getInt(params, "waitTicks",
                        JsonUtil.getInt(params, "waitScreenTicks", 15))), 0, 100);
        long timeoutMs = Math.max(DEFAULT_TIMEOUT_MS,
                (assembleClicks * clickIntervalTicks + waitTicks) * 150L + 8000L);
        return executeMultiTick(mc -> startBlockInteract(mc, params, assembleClicks, clickIntervalTicks, waitTicks), timeoutMs);
    }

    private JsonObject rpcBlockBreak(JsonObject params) {
        if (!hasCoords(params)) {
            return JsonUtil.err("BAD_PARAMS", "block.break requires integer x, y, z");
        }
        int maxTicks = clampInt(JsonUtil.getInt(params, "maxTicks",
                JsonUtil.getInt(params, "max_ticks", 120)), 1, 600);
        long timeoutMs = Math.max(DEFAULT_TIMEOUT_MS, maxTicks * 100L + 8000L);
        return executeMultiTick(mc -> startBlockBreak(mc, params, maxTicks), timeoutMs);
    }

    private JsonObject rpcBlockUseItem(JsonObject params) {
        int waitTicks = clampInt(JsonUtil.getInt(params, "waitTicks",
                JsonUtil.getInt(params, "wait_ticks", 1)), 0, 20);
        long timeoutMs = Math.max(DEFAULT_TIMEOUT_MS, waitTicks * 200L + 5000L);
        return executeMultiTick(mc -> startUseItem(mc, params, waitTicks), timeoutMs);
    }

    private JsonObject rpcEntityInteract(JsonObject params) {
        int waitTicks = clampInt(JsonUtil.getInt(params, "waitTicks",
                JsonUtil.getInt(params, "wait_ticks", 6)), 0, 60);
        long timeoutMs = Math.max(DEFAULT_TIMEOUT_MS, waitTicks * 200L + 5000L);
        return executeMultiTick(mc -> startEntityInteract(mc, params, waitTicks), timeoutMs);
    }

    // -------------------------------------------------------------------------
    // Direct main-thread convenience helpers (for sibling autonomy tasks)
    // -------------------------------------------------------------------------

    /** Places a block immediately on the caller's client thread without blocking for future ticks. */
    public JsonObject placeBlockImmediate(Minecraft mc, JsonObject params) {
        if (mc == null || mc.level == null || mc.player == null || mc.gameMode == null) {
            return JsonUtil.err("NOT_IN_WORLD", "No active world/player");
        }
        return runImmediateTask(startBlockPlace(mc, params, 0), mc);
    }

    /** Right-clicks a block immediately on the caller's client thread (single click, zero wait). */
    public JsonObject interactBlockImmediate(Minecraft mc, JsonObject params) {
        if (mc == null || mc.level == null || mc.player == null || mc.gameMode == null) {
            return JsonUtil.err("NOT_IN_WORLD", "No active world/player");
        }
        return runImmediateTask(startBlockInteract(mc, params, 1, 0, 0), mc);
    }

    private JsonObject runImmediateTask(TickTask task, Minecraft mc) {
        task.tick(mc);
        if (task.future.isDone()) {
            try {
                return task.future.getNow(JsonUtil.err("INTERNAL_ERROR", "Empty task result"));
            } catch (Exception e) {
                return JsonUtil.err("INTERNAL_ERROR", e.getMessage());
            }
        }
        JsonObject o = JsonUtil.ok();
        o.addProperty("pending", true);
        return o;
    }

    // -------------------------------------------------------------------------
    // 1. block.place
    // -------------------------------------------------------------------------

    private TickTask startBlockPlace(Minecraft mc, JsonObject params, int verifyTicks) {
        return new TickTask() {
            private boolean executed;
            private int waited;
            private BlockPos targetPos;
            private BlockPos supportPos;
            private Direction clickFace;
            private Vec3 hitVec;
            private double distance;
            private boolean sneak;
            private InteractionHand hand;
            private int selectedSlot;
            private int swappedFromSlot;
            private BlockState beforeState;
            private String beforeBlockId;
            private Block expectedBlock = Blocks.AIR;
            private String expectedBlockId = "";
            private String heldItemId = "";
            private InteractionResult interactionResult;

            @Override
            boolean tick(Minecraft mc) {
                ClientLevel level = mc.level;
                LocalPlayer player = mc.player;
                MultiPlayerGameMode gameMode = mc.gameMode;
                if (level == null || player == null || gameMode == null) {
                    complete(JsonUtil.err("NOT_IN_WORLD", "World or player not available"));
                    return true;
                }

                if (!executed) {
                    executed = true;
                    targetPos = new BlockPos(
                            JsonUtil.getInt(params, "x", 0),
                            JsonUtil.getInt(params, "y", 0),
                            JsonUtil.getInt(params, "z", 0));
                    if (!level.isInWorldBounds(targetPos) || !level.isLoaded(targetPos)) {
                        complete(JsonUtil.err("OUT_OF_BOUNDS", "Target position is not loaded or outside world bounds: " + formatPos(targetPos)));
                        return true;
                    }

                    boolean allowReplace = JsonUtil.getBool(params, "allowReplace",
                            JsonUtil.getBool(params, "allow_replace", true));
                    BlockState targetState = level.getBlockState(targetPos);
                    if (!targetState.isAir() && !(allowReplace && targetState.canBeReplaced())) {
                        JsonObject err = JsonUtil.err("TARGET_OCCUPIED", "Target block is occupied: " + blockId(targetState));
                        err.addProperty("existingBlock", blockId(targetState));
                        complete(err);
                        return true;
                    }

                    hand = parseHand(JsonUtil.getString(params, "hand", "main_hand"));
                    boolean explicitSneakParam = params.has("sneak") || params.has("shift")
                            || params.has("shiftClick") || params.has("shift_click");
                    boolean requestedSneak = JsonUtil.getBool(params, "sneak",
                            JsonUtil.getBool(params, "shift",
                                    JsonUtil.getBool(params, "shiftClick",
                                            JsonUtil.getBool(params, "shift_click", false))));
                    sneak = requestedSneak;
                    boolean swapFromInventory = JsonUtil.getBool(params, "swapFromInventory",
                            JsonUtil.getBool(params, "swap_from_inventory", true));
                    boolean doAim = JsonUtil.getBool(params, "aim", true);
                    double effectiveReach = computeEffectiveReach(
                            params, player.blockInteractionRange(), DEFAULT_REACH);

                    String requestedItem = JsonUtil.getString(params, "item", "");
                    SelectionOutcome sel = ensureItemSelected(mc, player, gameMode, hand, requestedItem, swapFromInventory);
                    if (!sel.ok) {
                        complete(sel.error);
                        return true;
                    }
                    selectedSlot = sel.hotbarSlot;
                    swappedFromSlot = sel.swappedFromSlot;

                    ItemStack held = player.getItemInHand(hand);
                    if (held.isEmpty()) {
                        complete(JsonUtil.err("EMPTY_HAND", "No item held in " + hand.name() + " to place"));
                        return true;
                    }
                    heldItemId = itemId(held);
                    if (held.getItem() instanceof BlockItem blockItem) {
                        expectedBlock = blockItem.getBlock();
                        expectedBlockId = blockId(expectedBlock);
                    } else {
                        Block byItem = Block.byItem(held.getItem());
                        expectedBlock = byItem;
                        expectedBlockId = byItem != Blocks.AIR ? blockId(byItem) : "";
                    }

                    Vec3 eye = player.getEyePosition();
                    PlacementTarget pt = resolvePlacementTarget(level, player, targetPos, eye, params, effectiveReach, sneak);
                    if (pt == null) {
                        complete(JsonUtil.err("NO_SUPPORT_FACE",
                                "No valid in-reach support block face found around " + formatPos(targetPos)
                                        + " (maxReach=" + round3(effectiveReach) + ")"));
                        return true;
                    }
                    supportPos = pt.supportPos;
                    clickFace = pt.clickFace;
                    hitVec = pt.hitVec;
                    distance = eye.distanceTo(hitVec);
                    if (!isWithinReach(eye.x, eye.y, eye.z, hitVec.x, hitVec.y, hitVec.z, effectiveReach)) {
                        JsonObject err = JsonUtil.err("OUT_OF_REACH",
                                "Support face exceeds reach: " + round3(distance) + " > " + round3(effectiveReach));
                        err.addProperty("distance", round3(distance));
                        err.addProperty("maxReach", round3(effectiveReach));
                        complete(err);
                        return true;
                    }

                    // Auto-sneak when placing against a tile entity (chest/furnace/machine) unless caller explicitly set sneak.
                    if (shouldAutoSneakForPlacement(explicitSneakParam, sneak, level.getBlockState(supportPos).hasBlockEntity())) {
                        sneak = true;
                    }

                    if (doAim) {
                        aimAt(player, hitVec.x, hitVec.y, hitVec.z, true);
                    }

                    beforeState = targetState;
                    beforeBlockId = blockId(targetState);
                    BlockHitResult hitResult = new BlockHitResult(hitVec, clickFace, supportPos, false);
                    int oldCount = held.getCount();
                    SwingAnimation swingAnim = held.getInteractAnimation();

                    interactionResult = withOptionalSneak(player, sneak, () ->
                            gameMode.useItemOn(player, hand, hitResult));

                    if (interactionResult instanceof InteractionResult.Success success) {
                        if (success.swingSource() == InteractionResult.SwingSource.PREDICTED) {
                            player.swing(hand, swingAnim, false);
                            if (!held.isEmpty() && (held.getCount() != oldCount || player.hasInfiniteMaterials())) {
                                player.itemUsed(hand);
                            }
                        }
                    }

                    if (verifyTicks <= 0) {
                        complete(buildPlaceResponse(level, 0));
                        return true;
                    }
                    return false;
                }

                waited++;
                BlockState after = level.getBlockState(targetPos);
                boolean appearedNow = isPlacementVerified(after, beforeState, expectedBlock);
                if (appearedNow || waited >= verifyTicks) {
                    complete(buildPlaceResponse(level, waited));
                    return true;
                }
                return false;
            }

            private JsonObject buildPlaceResponse(ClientLevel level, int waitedTicks) {
                BlockState after = level.getBlockState(targetPos);
                String afterBlockId = blockId(after);
                boolean appeared = isPlacementVerified(after, beforeState, expectedBlock);
                boolean exactMatch = expectedBlock != Blocks.AIR && after.getBlock() == expectedBlock;
                boolean consumed = interactionResult != null && interactionResult.consumesAction();

                JsonObject out = appeared
                        ? JsonUtil.ok()
                        : JsonUtil.err("PLACE_NOT_VERIFIED",
                                "Block did not appear at " + formatPos(targetPos)
                                        + " after " + waitedTicks + " ticks (result=" + formatInteractionResult(interactionResult)
                                        + ", after=" + afterBlockId + ")");
                out.addProperty("placed", appeared);
                out.addProperty("verified", waitedTicks > 0 || appeared);
                out.addProperty("exactMatch", exactMatch);
                out.addProperty("consumed", consumed);
                out.addProperty("interactionResult", formatInteractionResult(interactionResult));
                out.add("target", posJson(targetPos));
                out.add("support", posJson(supportPos));
                out.addProperty("face", clickFace != null ? clickFace.getName() : "");
                out.add("hit", vecJson(hitVec));
                out.addProperty("distance", round3(distance));
                out.addProperty("sneak", sneak);
                out.addProperty("hand", hand.name());
                out.addProperty("slot", selectedSlot);
                out.addProperty("swappedFromSlot", swappedFromSlot);
                out.addProperty("item", heldItemId);
                out.addProperty("expectedBlock", expectedBlockId);
                out.addProperty("beforeBlock", beforeBlockId);
                out.addProperty("afterBlock", afterBlockId);
                out.addProperty("waitedTicks", waitedTicks);
                return out;
            }
        };
    }

    private boolean isPlacementVerified(BlockState after, BlockState beforeState, Block expectedBlock) {
        if (expectedBlock != Blocks.AIR && after.getBlock() == expectedBlock) {
            return true;
        }
        return !after.isAir() && after != beforeState;
    }

    private PlacementTarget resolvePlacementTarget(
            ClientLevel level,
            LocalPlayer player,
            BlockPos targetPos,
            Vec3 eye,
            JsonObject params,
            double effectiveReach,
            boolean sneak
    ) {
        String explicitFaceStr = JsonUtil.getString(params, "face",
                JsonUtil.getString(params, "supportFace",
                        JsonUtil.getString(params, "support_face", "")));
        Direction explicitClickFace = parseDirection(explicitFaceStr);
        boolean hasSupportCoords = params.has("supportX") && params.has("supportY") && params.has("supportZ");
        boolean hasHitOverride = params.has("hitX") && params.has("hitY") && params.has("hitZ");
        double hitOverrideX = hasHitOverride ? JsonUtil.getDouble(params, "hitX", 0) : 0.0;
        double hitOverrideY = hasHitOverride ? JsonUtil.getDouble(params, "hitY", 0) : 0.0;
        double hitOverrideZ = hasHitOverride ? JsonUtil.getDouble(params, "hitZ", 0) : 0.0;

        if (hasSupportCoords) {
            BlockPos sp = new BlockPos(
                    JsonUtil.getInt(params, "supportX", targetPos.getX()),
                    JsonUtil.getInt(params, "supportY", targetPos.getY() - 1),
                    JsonUtil.getInt(params, "supportZ", targetPos.getZ()));
            if (!level.isLoaded(sp)) {
                return null;
            }
            Direction face = explicitClickFace != null ? explicitClickFace : directionBetween(sp, targetPos);
            Vec3 hit = hasHitOverride
                    ? new Vec3(hitOverrideX, hitOverrideY, hitOverrideZ)
                    : faceHitPoint(sp, face, 0.5, 0.5);
            return new PlacementTarget(sp, face, hit, true);
        }

        if (explicitClickFace != null) {
            BlockPos sp = targetPos.relative(explicitClickFace.getOpposite());
            if (!level.isLoaded(sp)) {
                return null;
            }
            Vec3 hit = hasHitOverride
                    ? new Vec3(hitOverrideX, hitOverrideY, hitOverrideZ)
                    : faceHitPoint(sp, explicitClickFace, 0.5, 0.5);
            return new PlacementTarget(sp, explicitClickFace, hit, checkLineOfSight(level, player, eye, hit, sp));
        }

        // Single-pass scalar best selection (zero ArrayList/Comparator/Direction.values() allocations).
        BlockPos bestNeighbor = null;
        Direction bestFace = null;
        Vec3 bestHit = null;
        boolean bestLos = false;
        double bestScore = Double.POSITIVE_INFINITY;
        double ex = eye.x;
        double ey = eye.y;
        double ez = eye.z;

        for (Direction offsetDir : ALL_DIRECTIONS) {
            BlockPos neighbor = targetPos.relative(offsetDir);
            if (!level.isLoaded(neighbor)) {
                continue;
            }
            BlockState nState = level.getBlockState(neighbor);
            if (nState.isAir()) {
                continue;
            }
            VoxelShape shape = nState.getShape(level, neighbor);
            if (shape.isEmpty()) {
                continue;
            }
            Direction faceOnNeighbor = offsetDir.getOpposite();
            double hx;
            double hy;
            double hz;
            if (hasHitOverride) {
                hx = hitOverrideX;
                hy = hitOverrideY;
                hz = hitOverrideZ;
            } else {
                hx = faceHitX(neighbor.getX(), faceOnNeighbor, 0.5, 0.5);
                hy = faceHitY(neighbor.getY(), faceOnNeighbor, 0.5, 0.5);
                hz = faceHitZ(neighbor.getZ(), faceOnNeighbor, 0.5, 0.5);
            }
            if (!isWithinReach(ex, ey, ez, hx, hy, hz, effectiveReach)) {
                continue;
            }
            double dx = hx - ex;
            double dy = hy - ey;
            double dz = hz - ez;
            double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
            double minPossibleScore = dist
                    + (!sneak && nState.hasBlockEntity() ? 5.0 : 0.0)
                    + (offsetDir == Direction.DOWN ? -0.2 : 0.0);
            if (minPossibleScore >= bestScore) {
                continue;
            }
            Vec3 hit = new Vec3(hx, hy, hz);
            boolean los = checkLineOfSight(level, player, eye, hit, neighbor);
            double score = minPossibleScore + (los ? 0.0 : 2.0);
            if (score < bestScore) {
                bestScore = score;
                bestNeighbor = neighbor;
                bestFace = faceOnNeighbor;
                bestHit = hit;
                bestLos = los;
            }
        }

        if (bestNeighbor == null) {
            return null;
        }
        return new PlacementTarget(bestNeighbor, bestFace, bestHit, bestLos, bestScore);
    }

    // -------------------------------------------------------------------------
    // 2. block.interact (with floor-safe unobstructed approach camera + assemble_clicks)
    // -------------------------------------------------------------------------

    private TickTask startBlockInteract(
            Minecraft mc,
            JsonObject params,
            int assembleClicks,
            int clickIntervalTicks,
            int waitScreenTicks
    ) {
        return new TickTask() {
            private boolean initialized;
            private BlockPos targetPos;
            private Direction chosenFace;
            private Vec3 hitVec;
            private double distance;
            private boolean unobstructed;
            private JsonObject cameraJson;
            private InteractionHand hand;
            private boolean sneak;
            private boolean wasSneaking;
            private boolean sneakSuppressed;
            private boolean expectScreen;
            private boolean stopOnScreen;
            private boolean repositioned;
            private List<Direction> preferredFaces = List.of();
            private double effectiveReach = DEFAULT_REACH;
            private String initialScreenClass = "";
            private String beforeBlockId = "";
            private String beforeBlockState = "";
            private String initialHeldItem = "";
            private String lastHeldItem = "";
            private String offHandItem = "";
            private boolean handCleared;
            private String handClearMethod = "none";
            private int originalSlot = -1;
            private int selectedSlot = -1;
            private int swappedFromSlot = -1;
            private int clicksDone;
            private int cooldown;
            private int screenWaitElapsed;
            private boolean anyConsumed;
            private InteractionResult lastInteractionResult;
            private BlockHitResult lastHitResult;
            private HitResult lastRaycastHit;
            private final JsonArray clickResults = new JsonArray();
            private final JsonArray clickDetails = new JsonArray();

            @Override
            boolean tick(Minecraft mc) {
                ClientLevel level = mc.level;
                LocalPlayer player = mc.player;
                MultiPlayerGameMode gameMode = mc.gameMode;
                if (level == null || player == null || gameMode == null) {
                    complete(JsonUtil.err("NOT_IN_WORLD", "World or player not available"));
                    return true;
                }

                if (!initialized) {
                    initialized = true;
                    targetPos = new BlockPos(
                            JsonUtil.getInt(params, "x", 0),
                            JsonUtil.getInt(params, "y", 0),
                            JsonUtil.getInt(params, "z", 0));
                    if (!level.isInWorldBounds(targetPos) || !level.isLoaded(targetPos)) {
                        complete(JsonUtil.err("OUT_OF_BOUNDS", "Target block not loaded: " + formatPos(targetPos)));
                        return true;
                    }

                    BlockState targetState = level.getBlockState(targetPos);
                    beforeBlockId = blockId(targetState);
                    beforeBlockState = targetState.toString();
                    hand = parseHand(JsonUtil.getString(params, "hand", "main_hand"));
                    boolean shiftClickRequested = JsonUtil.getBool(params, "shiftClick",
                            JsonUtil.getBool(params, "shift_click", false));
                    boolean requestedSneak = shiftClickRequested || JsonUtil.getBool(params, "sneak",
                            JsonUtil.getBool(params, "shift", false));
                    boolean expectScreenExplicit = params.has("expectScreen") || params.has("expect_screen");
                    expectScreen = JsonUtil.getBool(params, "expectScreen",
                            JsonUtil.getBool(params, "expect_screen", !shiftClickRequested));
                    boolean allowSneakExplicit = params.has("allowSneak") || params.has("allow_sneak");
                    boolean allowSneak = JsonUtil.getBool(params, "allowSneak",
                            JsonUtil.getBool(params, "allow_sneak", shiftClickRequested));
                    boolean keepHeldItem = JsonUtil.getBool(params, "keepHeldItem",
                            JsonUtil.getBool(params, "keep_held_item", false));
                    boolean hasExplicitClearHand = params.has("clearHand") || params.has("clear_hand");
                    boolean clearHandParam = JsonUtil.getBool(params, "clearHand",
                            JsonUtil.getBool(params, "clear_hand", true));
                    sneak = resolveInteractSneak(
                            requestedSneak, shiftClickRequested,
                            expectScreenExplicit, expectScreen,
                            allowSneakExplicit, allowSneak);
                    wasSneaking = (player.input != null && player.input.keyPresses != null && player.input.keyPresses.shift())
                            || player.isShiftKeyDown();
                    sneakSuppressed = (requestedSneak && !sneak) || (wasSneaking && !sneak);

                    stopOnScreen = JsonUtil.getBool(params, "stopOnScreen",
                            JsonUtil.getBool(params, "stop_on_screen", true));
                    boolean allowApproach = JsonUtil.getBool(params, "approach", false);
                    effectiveReach = computeEffectiveReach(
                            params, player.blockInteractionRange(), DEFAULT_REACH);

                    Inventory inv = player.getInventory();
                    originalSlot = inv.getSelectedSlot();
                    selectedSlot = originalSlot;
                    initialHeldItem = itemId(player.getItemInHand(hand));
                    offHandItem = itemId(player.getItemInHand(InteractionHand.OFF_HAND));

                    String requestedItem = JsonUtil.getString(params, "item", "");
                    if (!requestedItem.isBlank()) {
                        SelectionOutcome sel = ensureItemSelected(mc, player, gameMode, hand, requestedItem, true);
                        if (!sel.ok) {
                            complete(sel.error);
                            return true;
                        }
                        selectedSlot = sel.hotbarSlot;
                        swappedFromSlot = sel.swappedFromSlot;
                        handClearMethod = "kept_explicit_item";
                    } else if (shouldClearHandForInteract(keepHeldItem, requestedItem, hasExplicitClearHand, clearHandParam, expectScreen)) {
                        HandClearOutcome cleared = ensureClearHandForGui(player, gameMode, hand);
                        handCleared = cleared.cleared;
                        handClearMethod = cleared.method;
                        selectedSlot = cleared.selectedSlot;
                        swappedFromSlot = cleared.swappedFromSlot;
                    } else if (keepHeldItem) {
                        handClearMethod = "kept_param";
                    } else if (!expectScreen) {
                        handClearMethod = "kept_expect_screen_false";
                    } else {
                        handClearMethod = "kept_clear_hand_false";
                    }
                    lastHeldItem = itemId(player.getItemInHand(hand));

                    preferredFaces = parsePreferredFaces(params);
                    Vec3 eye = player.getEyePosition();
                    CameraSolution cam = solveApproachCamera(level, player, targetPos, eye, preferredFaces, effectiveReach);
                    repositioned = false;

                    if (allowApproach && (!cam.unobstructed || cam.distance > effectiveReach)
                            && (player.isCreative() || mc.hasSingleplayerServer())) {
                        Vec3 safePos = findFloorSafeStandingPos(level, player, targetPos, cam.face, effectiveReach);
                        if (safePos != null) {
                            player.setPos(safePos.x, safePos.y, safePos.z);
                            eye = player.getEyePosition();
                            cam = solveApproachCamera(level, player, targetPos, eye, preferredFaces, effectiveReach);
                            float[] yp = computeYawPitch(eye.x, eye.y, eye.z, cam.hitVec.x, cam.hitVec.y, cam.hitVec.z);
                            if (player.connection != null) {
                                player.connection.send(new ServerboundMovePlayerPacket.PosRot(
                                        safePos.x, safePos.y, safePos.z,
                                        yp[0], yp[1], player.onGround(), player.horizontalCollision));
                            }
                            repositioned = true;
                        }
                    }

                    chosenFace = cam.face;
                    hitVec = cam.hitVec;
                    distance = cam.distance;
                    unobstructed = cam.unobstructed;

                    if (!isWithinReach(eye.x, eye.y, eye.z, hitVec.x, hitVec.y, hitVec.z, effectiveReach)) {
                        JsonObject err = JsonUtil.err("OUT_OF_REACH",
                                "Block is out of reach: " + round3(distance) + " > " + round3(effectiveReach));
                        err.addProperty("distance", round3(distance));
                        err.addProperty("maxReach", round3(effectiveReach));
                        err.addProperty("face", chosenFace != null ? chosenFace.getName() : "");
                        err.addProperty("heldItem", lastHeldItem);
                        err.add("camera", buildCameraJson(cam, repositioned));
                        complete(err);
                        return true;
                    }

                    float[] yp = aimAt(player, hitVec.x, hitVec.y, hitVec.z, true);
                    cameraJson = buildCameraJson(cam, repositioned);
                    cameraJson.addProperty("aimYaw", round3(yp[0]));
                    cameraJson.addProperty("aimPitch", round3(yp[1]));

                    Screen cur = mc.gui != null ? mc.gui.screen() : null;
                    initialScreenClass = cur != null ? cur.getClass().getName() : "";
                }

                // Perform clicks (spaced by clickIntervalTicks)
                if (clicksDone < assembleClicks) {
                    if (clicksDone > 0 && stopOnScreen && hasNewScreen(mc, initialScreenClass)) {
                        complete(buildInteractResponse(mc, level, true));
                        return true;
                    }
                    if (cooldown > 0) {
                        cooldown--;
                        return false;
                    }
                    if (!level.isLoaded(targetPos)) {
                        complete(JsonUtil.err("OUT_OF_BOUNDS", "Target block unloaded during multi-click: " + formatPos(targetPos)));
                        return true;
                    }

                    // Re-solve face/LOS on subsequent multiblock assembly clicks if blocked or shape shifted.
                    if (clicksDone > 0) {
                        Vec3 eye = player.getEyePosition();
                        BlockHitResult curRay = raycastToBlock(level, player, eye, hitVec, targetPos);
                        if (curRay == null || !isWithinReach(eye.x, eye.y, eye.z, hitVec.x, hitVec.y, hitVec.z, effectiveReach)) {
                            CameraSolution refreshed = solveApproachCamera(level, player, targetPos, eye, preferredFaces, effectiveReach);
                            if (isWithinReach(eye.x, eye.y, eye.z, refreshed.hitVec.x, refreshed.hitVec.y, refreshed.hitVec.z, effectiveReach)) {
                                chosenFace = refreshed.face;
                                hitVec = refreshed.hitVec;
                                distance = refreshed.distance;
                                unobstructed = refreshed.unobstructed;
                                cameraJson = buildCameraJson(refreshed, repositioned);
                            }
                        }
                    }

                    float[] yp = aimAt(player, hitVec.x, hitVec.y, hitVec.z, true);
                    if (cameraJson != null) {
                        cameraJson.addProperty("aimYaw", round3(yp[0]));
                        cameraJson.addProperty("aimPitch", round3(yp[1]));
                    }
                    Vec3 eyeNow = player.getEyePosition();
                    distance = eyeNow.distanceTo(hitVec);
                    lastRaycastHit = clipTowardPoint(level, player, eyeNow, hitVec);
                    BlockHitResult hitResult = new BlockHitResult(hitVec, chosenFace, targetPos, false);
                    lastHitResult = hitResult;

                    ItemStack held = player.getItemInHand(hand);
                    lastHeldItem = itemId(held);
                    int oldCount = held.getCount();
                    SwingAnimation swingAnim = held.getInteractAnimation();

                    InteractionResult res = withOptionalSneak(player, sneak, () ->
                            gameMode.useItemOn(player, hand, hitResult));
                    lastInteractionResult = res;
                    clicksDone++;
                    String resStr = formatInteractionResult(res);
                    clickResults.add(resStr);
                    if (res != null && res.consumesAction()) {
                        anyConsumed = true;
                    }
                    if (res instanceof InteractionResult.Success success
                            && success.swingSource() == InteractionResult.SwingSource.PREDICTED) {
                        player.swing(hand, swingAnim, false);
                        if (!held.isEmpty() && (held.getCount() != oldCount || player.hasInfiniteMaterials())) {
                            player.itemUsed(hand);
                        }
                    }

                    Screen screenNow = mc.gui != null ? mc.gui.screen() : null;
                    JsonObject detail = new JsonObject();
                    detail.addProperty("click", clicksDone);
                    detail.addProperty("interactionResult", resStr);
                    detail.addProperty("consumed", res != null && res.consumesAction());
                    detail.addProperty("face", chosenFace != null ? chosenFace.getName() : "");
                    detail.add("hit", vecJson(hitVec));
                    detail.addProperty("distance", round3(distance));
                    detail.addProperty("heldItem", lastHeldItem);
                    detail.addProperty("blockIdAfter", blockId(level.getBlockState(targetPos)));
                    detail.addProperty("screenOpened", hasNewScreen(mc, initialScreenClass));
                    detail.addProperty("screenClass", screenNow != null ? screenNow.getClass().getName() : "");
                    clickDetails.add(detail);

                    if (clicksDone < assembleClicks) {
                        cooldown = clickIntervalTicks;
                        return false;
                    }
                    if (waitScreenTicks <= 0 || hasNewScreen(mc, initialScreenClass)) {
                        complete(buildInteractResponse(mc, level, hasNewScreen(mc, initialScreenClass)));
                        return true;
                    }
                    return false;
                }

                // Waiting for Screen to open after final click
                screenWaitElapsed++;
                boolean opened = hasNewScreen(mc, initialScreenClass);
                if (opened || screenWaitElapsed >= waitScreenTicks) {
                    complete(buildInteractResponse(mc, level, opened));
                    return true;
                }
                return false;
            }

            private JsonObject buildInteractResponse(Minecraft mc, ClientLevel level, boolean screenOpened) {
                Screen screen = mc.gui != null ? mc.gui.screen() : null;
                String screenClass = screen != null ? screen.getClass().getName() : "";
                String screenSimpleName = screen != null ? screen.getClass().getSimpleName() : "";
                String screenTitle = screen != null && screen.getTitle() != null ? screen.getTitle().getString() : "";
                BlockState afterState = level.getBlockState(targetPos);

                JsonObject out = JsonUtil.ok();
                out.add("target", posJson(targetPos));
                out.addProperty("blockId", beforeBlockId);
                out.addProperty("blockIdAfter", blockId(afterState));
                out.addProperty("blockStateBefore", beforeBlockState);
                out.addProperty("blockStateAfter", afterState.toString());
                out.addProperty("face", chosenFace != null ? chosenFace.getName() : "");
                out.add("hit", vecJson(hitVec));
                out.add("hitResult", buildHitResultJson(level, lastHitResult, lastRaycastHit, targetPos));
                out.addProperty("distance", round3(distance));
                out.addProperty("unobstructed", unobstructed);
                out.add("camera", cameraJson != null ? cameraJson : new JsonObject());
                out.addProperty("sneak", sneak);
                out.addProperty("wasSneaking", wasSneaking);
                out.addProperty("sneakSuppressed", sneakSuppressed);
                out.addProperty("expectScreen", expectScreen);
                out.addProperty("hand", hand.name());
                out.addProperty("heldItem", lastHeldItem);
                out.addProperty("initialHeldItem", initialHeldItem);
                out.addProperty("offHandItem", offHandItem);
                out.addProperty("handCleared", handCleared);
                out.addProperty("handClearMethod", handClearMethod);
                out.addProperty("originalSlot", originalSlot);
                out.addProperty("selectedSlot", selectedSlot);
                out.addProperty("swappedFromSlot", swappedFromSlot);
                out.addProperty("clicksRequested", assembleClicks);
                out.addProperty("clicksPerformed", clicksDone);
                out.add("results", clickResults);
                out.add("clickDetails", clickDetails);
                out.addProperty("interactionResult", formatInteractionResult(lastInteractionResult));
                out.addProperty("consumed", anyConsumed);
                out.addProperty("screenOpen", screen != null);
                out.addProperty("screenOpened", screenOpened);
                out.addProperty("initialScreenClass", initialScreenClass);
                out.addProperty("screenClass", screenClass);
                out.addProperty("screenSimpleName", screenSimpleName);
                out.addProperty("screenTitle", screenTitle);
                out.addProperty("waitedTicks", screenWaitElapsed);
                return out;
            }
        };
    }

    /**
     * Resolves an unobstructed hit vector and floor-safe approach camera viewpoint
     * (never dipping below {@code ty + 0.2} or clipping into walls/floor).
     */
    private CameraSolution solveApproachCamera(
            ClientLevel level,
            LocalPlayer player,
            BlockPos targetPos,
            Vec3 eye,
            Direction preferredFace,
            double maxReach
    ) {
        List<Direction> preferred = preferredFace != null ? List.of(preferredFace) : List.of();
        return solveApproachCamera(level, player, targetPos, eye, preferred, maxReach);
    }

    private CameraSolution solveApproachCamera(
            ClientLevel level,
            LocalPlayer player,
            BlockPos targetPos,
            Vec3 eye,
            List<Direction> preferredFaces,
            double maxReach
    ) {
        double tx = targetPos.getX();
        double ty = targetPos.getY();
        double tz = targetPos.getZ();
        double ex = eye.x;
        double ey = eye.y;
        double ez = eye.z;
        double toEyeX = ex - (tx + 0.5);
        double toEyeY = ey - (ty + 0.5);
        double toEyeZ = ez - (tz + 0.5);

        // Zero-list 6-element direction ordering: preferred faces first, then remaining sorted by dot product.
        Direction[] faces = new Direction[6];
        int faceCount = 0;
        int usedMask = 0;
        if (preferredFaces != null) {
            for (int i = 0, n = preferredFaces.size(); i < n; i++) {
                Direction d = preferredFaces.get(i);
                if (d != null) {
                    int bit = 1 << d.ordinal();
                    if ((usedMask & bit) == 0) {
                        usedMask |= bit;
                        faces[faceCount++] = d;
                    }
                }
            }
        }
        int prefCount = faceCount;
        double[] dots = new double[6];
        for (Direction d : ALL_DIRECTIONS) {
            int bit = 1 << d.ordinal();
            if ((usedMask & bit) != 0) {
                continue;
            }
            double dp = dot(d.getStepX(), d.getStepY(), d.getStepZ(), toEyeX, toEyeY, toEyeZ);
            int pos = faceCount;
            while (pos > prefCount && dp > dots[pos - 1]) {
                faces[pos] = faces[pos - 1];
                dots[pos] = dots[pos - 1];
                pos--;
            }
            faces[pos] = d;
            dots[pos] = dp;
            faceCount++;
        }

        // Read actual outline shape bounds once so recessed/non-full modded machines (chests, slabs,
        // buttons, Create depots/funnels/shafts/valves, pipes) hit cleanly on the very first raycast.
        boolean hasCustomBounds = false;
        double bMinX = 0.0;
        double bMinY = 0.0;
        double bMinZ = 0.0;
        double bMaxX = 1.0;
        double bMaxY = 1.0;
        double bMaxZ = 1.0;
        boolean hasShape = false;
        if (level.isLoaded(targetPos)) {
            VoxelShape shape = level.getBlockState(targetPos).getShape(level, targetPos);
            if (!shape.isEmpty()) {
                hasShape = true;
                AABB b = shape.bounds();
                bMinX = b.minX;
                bMinY = b.minY;
                bMinZ = b.minZ;
                bMaxX = b.maxX;
                bMaxY = b.maxY;
                bMaxZ = b.maxZ;
                hasCustomBounds = bMinX > 1e-4 || bMaxX < 1.0 - 1e-4
                        || bMinY > 1e-4 || bMaxY < 1.0 - 1e-4
                        || bMinZ > 1e-4 || bMaxZ < 1.0 - 1e-4;
            }
        }

        Direction bestFbFace = null;
        double bestFbHitX = 0.0;
        double bestFbHitY = 0.0;
        double bestFbHitZ = 0.0;
        double bestFbDist = Double.POSITIVE_INFINITY;
        boolean bestInReach = false;
        boolean bestFrontClear = false;
        double minFloorY = ty + 0.2;

        for (int fi = 0; fi < faceCount; fi++) {
            Direction face = faces[fi];
            BlockPos front = targetPos.relative(face);
            boolean frontClear = !level.isLoaded(front)
                    || level.getBlockState(front).getCollisionShape(level, front).isEmpty();
            for (double[] uv : FACE_SAMPLES) {
                double u = uv[0];
                double v = uv[1];
                double px;
                double py;
                double pz;
                if (hasCustomBounds) {
                    px = boundedFaceX(tx, face, u, v, bMinX, bMaxX);
                    py = boundedFaceY(ty, face, u, v, bMinY, bMaxY);
                    pz = boundedFaceZ(tz, face, u, v, bMinZ, bMaxZ);
                } else {
                    px = faceHitX(tx, face, u, v);
                    py = faceHitY(ty, face, u, v);
                    pz = faceHitZ(tz, face, u, v);
                }
                double dx = px - ex;
                double dy = py - ey;
                double dz = pz - ez;
                double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
                boolean inReach = isWithinReach(ex, ey, ez, px, py, pz, maxReach);
                if (inReach) {
                    Vec3 pt = new Vec3(px, py, pz);
                    BlockHitResult ray = raycastToBlock(level, player, eye, pt, targetPos);
                    if (ray != null) {
                        Vec3 hitLoc = ray.getLocation();
                        Direction hitFace = ray.getDirection() != null ? ray.getDirection() : face;
                        double hitDist = eye.distanceTo(hitLoc);
                        if (isWithinReach(ex, ey, ez, hitLoc.x, hitLoc.y, hitLoc.z, maxReach)) {
                            double camX = tx + 0.5 + hitFace.getStepX() * 2.0;
                            double camY = Math.max(minFloorY, ty + 0.5 + hitFace.getStepY() * 2.0);
                            double camZ = tz + 0.5 + hitFace.getStepZ() * 2.0;
                            return new CameraSolution(hitFace, hitLoc, camX, camY, camZ, hitDist, true);
                        }
                    }
                }
                if (bestFbFace == null
                        || isBetterCameraFallback(inReach, frontClear, dist, bestInReach, bestFrontClear, bestFbDist)) {
                    bestFbFace = face;
                    bestFbHitX = px;
                    bestFbHitY = py;
                    bestFbHitZ = pz;
                    bestFbDist = dist;
                    bestInReach = inReach;
                    bestFrontClear = frontClear;
                }
            }
        }

        // Secondary check for recessed/irregular shapes: raycast directly toward shape bounds center.
        if (hasShape) {
            double scx = tx + (bMinX + bMaxX) * 0.5;
            double scy = ty + (bMinY + bMaxY) * 0.5;
            double scz = tz + (bMinZ + bMaxZ) * 0.5;
            if (isWithinReach(ex, ey, ez, scx, scy, scz, maxReach)) {
                Vec3 shapeCenter = new Vec3(scx, scy, scz);
                BlockHitResult centerRay = raycastToBlock(level, player, eye, shapeCenter, targetPos);
                if (centerRay != null) {
                    Vec3 hitLoc = centerRay.getLocation();
                    Direction hitFace = centerRay.getDirection() != null ? centerRay.getDirection() : faces[0];
                    double hitDist = eye.distanceTo(hitLoc);
                    if (isWithinReach(ex, ey, ez, hitLoc.x, hitLoc.y, hitLoc.z, maxReach)) {
                        double camX = tx + 0.5 + hitFace.getStepX() * 2.0;
                        double camY = Math.max(minFloorY, ty + 0.5 + hitFace.getStepY() * 2.0);
                        double camZ = tz + 0.5 + hitFace.getStepZ() * 2.0;
                        return new CameraSolution(hitFace, hitLoc, camX, camY, camZ, hitDist, true);
                    }
                }
            }
        }

        if (bestFbFace != null) {
            double camX = tx + 0.5 + bestFbFace.getStepX() * 2.0;
            double camY = Math.max(minFloorY, ty + 0.5 + bestFbFace.getStepY() * 2.0);
            double camZ = tz + 0.5 + bestFbFace.getStepZ() * 2.0;
            return new CameraSolution(bestFbFace, new Vec3(bestFbHitX, bestFbHitY, bestFbHitZ), camX, camY, camZ, bestFbDist, false);
        }

        Direction fallbackFace = faceCount > 0 ? faces[0] : Direction.UP;
        Vec3 fallbackHit = fallbackFace.getAxis().isHorizontal()
                ? faceHitPoint(targetPos, fallbackFace, 0.5, 0.2)
                : faceHitPoint(targetPos, fallbackFace, 0.5, 0.5);
        double camX = tx + 0.5 + fallbackFace.getStepX() * 2.0;
        double camY = Math.max(minFloorY, ty + 0.5 + fallbackFace.getStepY() * 2.0);
        double camZ = tz + 0.5 + fallbackFace.getStepZ() * 2.0;
        return new CameraSolution(fallbackFace, fallbackHit, camX, camY, camZ, eye.distanceTo(fallbackHit), false);
    }

    /** Finds a floor-safe unobstructed standing position in front of {@code face} within reach. */
    private Vec3 findFloorSafeStandingPos(ClientLevel level, LocalPlayer player, BlockPos targetPos, Direction face, double maxReach) {
        double tx = targetPos.getX();
        double ty = targetPos.getY();
        double tz = targetPos.getZ();
        Direction[] tryDirs = new Direction[6];
        int dirCount = 0;
        if (face != null) {
            tryDirs[dirCount++] = face;
        }
        for (Direction d : STANDING_DIRECTIONS) {
            if (d != face) {
                tryDirs[dirCount++] = d;
            }
        }
        double eyeHeight = player != null ? player.getEyeHeight() : 1.62;
        Vec3 firstPassable = null;
        double[] cam = new double[3];
        for (int di = 0; di < dirCount; di++) {
            Direction d = tryDirs[di];
            for (double backoff : STANDING_BACKOFFS) {
                if (backoff > maxReach) {
                    continue;
                }
                computeFloorSafeCameraPosInto(tx, ty, tz, d.getStepX(), d.getStepY(), d.getStepZ(), backoff, ty + 0.2, cam);
                BlockPos feet = BlockPos.containing(cam[0], cam[1], cam[2]);
                BlockPos head = feet.above();
                if (!level.isLoaded(feet) || !level.isLoaded(head)) {
                    continue;
                }
                if (level.getBlockState(feet).getCollisionShape(level, feet).isEmpty()
                        && level.getBlockState(head).getCollisionShape(level, head).isEmpty()) {
                    Vec3 candidate = new Vec3(cam[0], Math.max(feet.getY(), ty + 0.2), cam[2]);
                    if (firstPassable == null) {
                        firstPassable = candidate;
                    }
                    Vec3 candidateEye = candidate.add(0.0, eyeHeight, 0.0);
                    Vec3 aimPt = faceHitPoint(targetPos, d, 0.5, 0.5);
                    if (player == null || raycastToBlock(level, player, candidateEye, aimPt, targetPos) != null) {
                        return candidate;
                    }
                }
            }
        }
        return firstPassable;
    }

    // -------------------------------------------------------------------------
    // 3. block.break
    // -------------------------------------------------------------------------

    private TickTask startBlockBreak(Minecraft mc, JsonObject params, int maxTicks) {
        return new TickTask() {
            private boolean started;
            private boolean destroying;
            private BlockPos targetPos;
            private Direction face;
            private Vec3 hitVec;
            private double distance;
            private double maxReach;
            private Block beforeBlock;
            private String beforeBlockId = "";
            private boolean creative;
            private int ticks;

            @Override
            boolean tick(Minecraft mc) {
                ClientLevel level = mc.level;
                LocalPlayer player = mc.player;
                MultiPlayerGameMode gameMode = mc.gameMode;
                if (level == null || player == null || gameMode == null) {
                    complete(JsonUtil.err("NOT_IN_WORLD", "World or player not available"));
                    return true;
                }

                if (!started) {
                    started = true;
                    targetPos = new BlockPos(
                            JsonUtil.getInt(params, "x", 0),
                            JsonUtil.getInt(params, "y", 0),
                            JsonUtil.getInt(params, "z", 0));
                    if (!level.isInWorldBounds(targetPos) || !level.isLoaded(targetPos)) {
                        complete(JsonUtil.err("OUT_OF_BOUNDS", "Target block not loaded: " + formatPos(targetPos)));
                        return true;
                    }

                    BlockState state = level.getBlockState(targetPos);
                    beforeBlock = state.getBlock();
                    beforeBlockId = blockId(beforeBlock);
                    creative = player.isCreative();
                    if (state.isAir()) {
                        JsonObject out = JsonUtil.ok();
                        out.addProperty("broken", true);
                        out.addProperty("alreadyAir", true);
                        out.add("target", posJson(targetPos));
                        out.addProperty("beforeBlock", beforeBlockId);
                        out.addProperty("afterBlock", beforeBlockId);
                        out.addProperty("ticks", 0);
                        complete(out);
                        return true;
                    }
                    if (!creative && state.getDestroySpeed(level, targetPos) < 0.0f) {
                        JsonObject err = JsonUtil.err("UNBREAKABLE", "Block is unbreakable in survival: " + beforeBlockId);
                        err.add("target", posJson(targetPos));
                        err.addProperty("beforeBlock", beforeBlockId);
                        complete(err);
                        return true;
                    }

                    String toolItem = JsonUtil.getString(params, "tool", JsonUtil.getString(params, "item", ""));
                    if (!toolItem.isBlank()) {
                        SelectionOutcome sel = ensureItemSelected(mc, player, gameMode, InteractionHand.MAIN_HAND, toolItem, true);
                        if (!sel.ok) {
                            complete(sel.error);
                            return true;
                        }
                    }

                    maxReach = computeEffectiveReach(params, player.blockInteractionRange(), DEFAULT_REACH);
                    Direction pref = parseDirection(JsonUtil.getString(params, "face", ""));
                    CameraSolution cam = solveApproachCamera(level, player, targetPos, player.getEyePosition(), pref, maxReach);
                    face = cam.face;
                    hitVec = cam.hitVec;
                    distance = cam.distance;
                    if (!isWithinReach(player.getX(), player.getEyeY(), player.getZ(),
                            hitVec.x, hitVec.y, hitVec.z, maxReach)) {
                        JsonObject err = JsonUtil.err("OUT_OF_REACH",
                                "Block exceeds reach: " + round3(distance) + " > " + round3(maxReach));
                        err.addProperty("distance", round3(distance));
                        err.addProperty("maxReach", round3(maxReach));
                        complete(err);
                        return true;
                    }

                    aimAt(player, hitVec.x, hitVec.y, hitVec.z, true);
                    ItemStack held = player.getMainHandItem();
                    SwingAnimation anim = held.getAttackAnimation();
                    gameMode.startDestroyBlock(targetPos, face);
                    destroying = true;
                    player.swing(InteractionHand.MAIN_HAND, anim, false);
                    if (player.connection != null) {
                        player.connection.send(ServerboundPunchPacket.INSTANCE);
                    }
                    ticks = 1;

                    BlockState after = level.getBlockState(targetPos);
                    if (after.isAir() || after.getBlock() != beforeBlock) {
                        complete(buildBreakResponse(level, gameMode, true, "BROKEN"));
                        return true;
                    }
                    return false;
                }

                // Continuation ticks (0 B block comparison)
                BlockState cur = level.getBlockState(targetPos);
                if (cur.isAir() || cur.getBlock() != beforeBlock) {
                    complete(buildBreakResponse(level, gameMode, true, "BROKEN"));
                    return true;
                }

                double ex = player.getX();
                double ey = player.getEyeY();
                double ez = player.getZ();
                double ddx = hitVec.x - ex;
                double ddy = hitVec.y - ey;
                double ddz = hitVec.z - ez;
                distance = Math.sqrt(ddx * ddx + ddy * ddy + ddz * ddz);
                if (!isWithinReach(ex, ey, ez, hitVec.x, hitVec.y, hitVec.z, maxReach)) {
                    if (destroying) {
                        gameMode.stopDestroyBlock();
                    }
                    complete(buildBreakResponse(level, gameMode, false, "OUT_OF_REACH"));
                    return true;
                }

                if (ticks >= maxTicks) {
                    if (destroying) {
                        gameMode.stopDestroyBlock();
                    }
                    complete(buildBreakResponse(level, gameMode, false, "TIMEOUT"));
                    return true;
                }

                aimAt(player, hitVec.x, hitVec.y, hitVec.z, true);
                ItemStack held = player.getMainHandItem();
                SwingAnimation anim = held.getAttackAnimation();
                boolean cont = gameMode.continueDestroyBlock(targetPos, face);
                ticks++;
                if (cont) {
                    player.swing(InteractionHand.MAIN_HAND, anim, false);
                    if (player.connection != null) {
                        player.connection.send(ServerboundPunchPacket.INSTANCE);
                    }
                }
                BlockState after = level.getBlockState(targetPos);
                if (after.isAir() || after.getBlock() != beforeBlock) {
                    complete(buildBreakResponse(level, gameMode, true, "BROKEN"));
                    return true;
                }
                return false;
            }

            @Override
            void cancel(Minecraft mc) {
                if (destroying && mc != null && mc.gameMode != null) {
                    mc.gameMode.stopDestroyBlock();
                    destroying = false;
                }
            }

            private JsonObject buildBreakResponse(ClientLevel level, MultiPlayerGameMode gameMode, boolean broken, String reason) {
                String afterBlockId = blockId(level.getBlockState(targetPos));
                JsonObject out = broken
                        ? JsonUtil.ok()
                        : JsonUtil.err(reason, "Failed to break " + formatPos(targetPos) + ": " + reason);
                out.addProperty("broken", broken);
                out.addProperty("reason", reason);
                out.add("target", posJson(targetPos));
                out.addProperty("beforeBlock", beforeBlockId);
                out.addProperty("afterBlock", afterBlockId);
                out.addProperty("face", face != null ? face.getName() : "");
                out.addProperty("ticks", ticks);
                out.addProperty("creative", creative);
                out.addProperty("destroyStage", gameMode.getDestroyStage());
                out.addProperty("distance", round3(distance));
                return out;
            }
        };
    }

    // -------------------------------------------------------------------------
    // 4. block.use_item (buckets, wrenches, screwdrivers, food, spawn eggs)
    // -------------------------------------------------------------------------

    private TickTask startUseItem(Minecraft mc, JsonObject params, int waitTicks) {
        return new TickTask() {
            private boolean executed;
            private int waited;
            private InteractionHand hand;
            private int slot;
            private int swappedFromSlot;
            private String itemBefore = "";
            private int countBefore;
            private String mode = "useItem";
            private InteractionResult res;
            private float usedYaw;
            private float usedPitch;
            private String initialScreenClass = "";

            @Override
            boolean tick(Minecraft mc) {
                ClientLevel level = mc.level;
                LocalPlayer player = mc.player;
                MultiPlayerGameMode gameMode = mc.gameMode;
                if (level == null || player == null || gameMode == null) {
                    complete(JsonUtil.err("NOT_IN_WORLD", "World or player not available"));
                    return true;
                }

                if (!executed) {
                    executed = true;
                    hand = parseHand(JsonUtil.getString(params, "hand", "main_hand"));
                    boolean sneak = JsonUtil.getBool(params, "sneak",
                            JsonUtil.getBool(params, "shift",
                                    JsonUtil.getBool(params, "shiftClick",
                                            JsonUtil.getBool(params, "shift_click", false))));
                    boolean blockMode = JsonUtil.getBool(params, "blockMode",
                            JsonUtil.getBool(params, "block_mode", false));
                    String requestedItem = JsonUtil.getString(params, "item", "");

                    SelectionOutcome sel = ensureItemSelected(mc, player, gameMode, hand, requestedItem, true);
                    if (!sel.ok) {
                        complete(sel.error);
                        return true;
                    }
                    slot = sel.hotbarSlot;
                    swappedFromSlot = sel.swappedFromSlot;

                    ItemStack held = player.getItemInHand(hand);
                    if (held.isEmpty()) {
                        complete(JsonUtil.err("EMPTY_HAND", "No item held in " + hand.name() + " to use"));
                        return true;
                    }
                    itemBefore = itemId(held);
                    countBefore = held.getCount();

                    if (params.has("yaw") || params.has("pitch")) {
                        float yaw = (float) JsonUtil.getDouble(params, "yaw", player.getYRot());
                        float pitch = clampFloat((float) JsonUtil.getDouble(params, "pitch", player.getXRot()), -90f, 90f);
                        setLookRotation(player, yaw, pitch, true);
                    } else if (hasCoords(params)) {
                        double tx = JsonUtil.getDouble(params, "x", player.getX());
                        double ty = JsonUtil.getDouble(params, "y", player.getEyePosition().y);
                        double tz = JsonUtil.getDouble(params, "z", player.getZ());
                        aimAt(player, tx, ty, tz, true);
                    }
                    usedYaw = player.getYRot();
                    usedPitch = player.getXRot();

                    Screen cur = mc.gui != null ? mc.gui.screen() : null;
                    initialScreenClass = cur != null ? cur.getClass().getName() : "";
                    SwingAnimation swingAnim = held.getInteractAnimation();

                    if (blockMode && hasCoords(params)) {
                        mode = "useItemOn";
                        BlockPos targetPos = new BlockPos(
                                JsonUtil.getInt(params, "x", 0),
                                JsonUtil.getInt(params, "y", 0),
                                JsonUtil.getInt(params, "z", 0));
                        if (!level.isLoaded(targetPos)) {
                            complete(JsonUtil.err("OUT_OF_BOUNDS", "Target block not loaded: " + formatPos(targetPos)));
                            return true;
                        }
                        double effectiveReach = computeEffectiveReach(params, player.blockInteractionRange(), DEFAULT_REACH);
                        Direction pref = parseDirection(JsonUtil.getString(params, "face", ""));
                        CameraSolution cam = solveApproachCamera(level, player, targetPos, player.getEyePosition(), pref, effectiveReach);
                        if (!isWithinReach(player.getEyePosition().x, player.getEyePosition().y, player.getEyePosition().z,
                                cam.hitVec.x, cam.hitVec.y, cam.hitVec.z, effectiveReach)) {
                            complete(JsonUtil.err("OUT_OF_REACH",
                                    "Target block exceeds reach: " + round3(cam.distance) + " > " + round3(effectiveReach)));
                            return true;
                        }
                        float[] yp = aimAt(player, cam.hitVec.x, cam.hitVec.y, cam.hitVec.z, true);
                        usedYaw = yp[0];
                        usedPitch = yp[1];
                        BlockHitResult hit = new BlockHitResult(cam.hitVec, cam.face, targetPos, false);
                        res = withOptionalSneak(player, sneak, () -> gameMode.useItemOn(player, hand, hit));
                    } else {
                        mode = "useItem";
                        res = withOptionalSneak(player, sneak, () -> gameMode.useItem(player, hand));
                    }

                    if (res instanceof InteractionResult.Success success) {
                        if (success.swingSource() == InteractionResult.SwingSource.PREDICTED) {
                            player.swing(hand, swingAnim, false);
                        }
                        player.itemUsed(hand);
                    }

                    if (waitTicks <= 0) {
                        complete(buildUseItemResponse(mc, player, 0));
                        return true;
                    }
                    return false;
                }

                waited++;
                if (waited >= waitTicks) {
                    complete(buildUseItemResponse(mc, player, waited));
                    return true;
                }
                return false;
            }

            private JsonObject buildUseItemResponse(Minecraft mc, LocalPlayer player, int waitedTicks) {
                ItemStack after = player.getItemInHand(hand);
                Screen screen = mc.gui != null ? mc.gui.screen() : null;
                boolean screenOpened = hasNewScreen(mc, initialScreenClass);
                JsonObject out = JsonUtil.ok();
                out.addProperty("mode", mode);
                out.addProperty("result", formatInteractionResult(res));
                out.addProperty("consumed", res != null && res.consumesAction());
                out.addProperty("hand", hand.name());
                out.addProperty("slot", slot);
                out.addProperty("swappedFromSlot", swappedFromSlot);
                out.addProperty("itemBefore", itemBefore);
                out.addProperty("countBefore", countBefore);
                out.addProperty("itemAfter", after.isEmpty() ? "" : itemId(after));
                out.addProperty("countAfter", after.getCount());
                out.addProperty("yaw", round3(usedYaw));
                out.addProperty("pitch", round3(usedPitch));
                out.addProperty("screenOpened", screenOpened);
                out.addProperty("screenClass", screen != null ? screen.getClass().getName() : "");
                out.addProperty("screenTitle", screen != null && screen.getTitle() != null ? screen.getTitle().getString() : "");
                out.addProperty("waitedTicks", waitedTicks);
                return out;
            }
        };
    }

    // -------------------------------------------------------------------------
    // 5. entity.interact (right-click interact/mount/trade OR attack)
    // -------------------------------------------------------------------------

    private TickTask startEntityInteract(Minecraft mc, JsonObject params, int waitTicks) {
        return new TickTask() {
            private boolean executed;
            private int waited;
            private int entityId;
            private String entityUuid = "";
            private String entityType = "";
            private String entityName = "";
            private String action = "interact";
            private InteractionHand hand;
            private boolean sneak;
            private Vec3 hitVec;
            private double distance;
            private InteractionResult res;
            private String initialScreenClass = "";
            private boolean wasRiding;

            @Override
            boolean tick(Minecraft mc) {
                ClientLevel level = mc.level;
                LocalPlayer player = mc.player;
                MultiPlayerGameMode gameMode = mc.gameMode;
                if (level == null || player == null || gameMode == null) {
                    complete(JsonUtil.err("NOT_IN_WORLD", "World or player not available"));
                    return true;
                }

                if (!executed) {
                    executed = true;
                    hand = parseHand(JsonUtil.getString(params, "hand", "main_hand"));
                    sneak = JsonUtil.getBool(params, "sneak",
                            JsonUtil.getBool(params, "shift",
                                    JsonUtil.getBool(params, "shiftClick",
                                            JsonUtil.getBool(params, "shift_click", false))));
                    action = JsonUtil.getString(params, "action", "interact").toLowerCase(Locale.ROOT);
                    boolean isAttack = "attack".equals(action) || "hit".equals(action) || "left_click".equals(action);
                    action = isAttack ? "attack" : "interact";
                    double effectiveReach = computeEffectiveReach(params, player.entityInteractionRange(), DEFAULT_REACH);

                    String requestedItem = JsonUtil.getString(params, "item", "");
                    if (!requestedItem.isBlank()) {
                        SelectionOutcome sel = ensureItemSelected(mc, player, gameMode, hand, requestedItem, true);
                        if (!sel.ok) {
                            complete(sel.error);
                            return true;
                        }
                    }

                    Entity target = findTargetEntity(level, player, params, effectiveReach);
                    if (target == null) {
                        complete(JsonUtil.err("ENTITY_NOT_FOUND", "No matching target entity found within reach " + round3(effectiveReach)));
                        return true;
                    }
                    if (!target.isAlive()) {
                        complete(JsonUtil.err("ENTITY_DEAD", "Target entity is no longer alive"));
                        return true;
                    }

                    Vec3 eye = player.getEyePosition();
                    hitVec = closestPointOnBox(eye, target.getBoundingBox());
                    distance = eye.distanceTo(hitVec);
                    if (!isWithinReach(eye.x, eye.y, eye.z, hitVec.x, hitVec.y, hitVec.z, effectiveReach)) {
                        JsonObject err = JsonUtil.err("OUT_OF_REACH",
                                "Entity exceeds reach: " + round3(distance) + " > " + round3(effectiveReach));
                        err.addProperty("distance", round3(distance));
                        err.addProperty("maxReach", round3(effectiveReach));
                        err.addProperty("entityId", target.getId());
                        complete(err);
                        return true;
                    }

                    entityId = target.getId();
                    entityUuid = target.getUUID().toString();
                    entityType = entityTypeId(target);
                    entityName = target.getName() != null ? target.getName().getString() : "";
                    wasRiding = player.isPassenger();

                    Screen cur = mc.gui != null ? mc.gui.screen() : null;
                    initialScreenClass = cur != null ? cur.getClass().getName() : "";

                    aimAt(player, hitVec.x, hitVec.y, hitVec.z, true);
                    ItemStack held = player.getItemInHand(hand);

                    if (isAttack) {
                        SwingAnimation anim = held.getAttackAnimation();
                        gameMode.attack(player, target);
                        player.swing(InteractionHand.MAIN_HAND, anim, false);
                        if (player.connection != null) {
                            player.connection.send(ServerboundPunchPacket.INSTANCE);
                        }
                        res = InteractionResult.SUCCESS;
                        complete(buildEntityResponse(mc, player, 0));
                        return true;
                    } else {
                        SwingAnimation anim = held.getInteractAnimation();
                        EntityHitResult hit = new EntityHitResult(target, hitVec);
                        res = withOptionalSneak(player, sneak, () ->
                                gameMode.interact(player, target, hit, hand));
                        if (res instanceof InteractionResult.Success success
                                && success.swingSource() == InteractionResult.SwingSource.PREDICTED) {
                            player.swing(hand, anim, false);
                        }
                    }

                    if (waitTicks <= 0 || hasNewScreen(mc, initialScreenClass) || (!wasRiding && player.isPassenger())) {
                        complete(buildEntityResponse(mc, player, 0));
                        return true;
                    }
                    return false;
                }

                waited++;
                boolean screenOpened = hasNewScreen(mc, initialScreenClass);
                boolean mountedNow = !wasRiding && player.isPassenger();
                if (screenOpened || mountedNow || waited >= waitTicks) {
                    complete(buildEntityResponse(mc, player, waited));
                    return true;
                }
                return false;
            }

            private JsonObject buildEntityResponse(Minecraft mc, LocalPlayer player, int waitedTicks) {
                Screen screen = mc.gui != null ? mc.gui.screen() : null;
                boolean screenOpened = hasNewScreen(mc, initialScreenClass);
                Entity vehicle = player.getVehicle();

                JsonObject out = JsonUtil.ok();
                out.addProperty("action", action);
                out.addProperty("entityId", entityId);
                out.addProperty("uuid", entityUuid);
                out.addProperty("entityType", entityType);
                out.addProperty("entityName", entityName);
                out.addProperty("distance", round3(distance));
                out.add("hit", vecJson(hitVec));
                out.addProperty("hand", hand.name());
                out.addProperty("sneak", sneak);
                out.addProperty("result", formatInteractionResult(res));
                out.addProperty("consumed", res != null && res.consumesAction());
                out.addProperty("screenOpened", screenOpened);
                out.addProperty("screenClass", screen != null ? screen.getClass().getName() : "");
                out.addProperty("screenTitle", screen != null && screen.getTitle() != null ? screen.getTitle().getString() : "");
                out.addProperty("riding", vehicle != null);
                out.addProperty("vehicleType", vehicle != null ? entityTypeId(vehicle) : "");
                out.addProperty("waitedTicks", waitedTicks);
                return out;
            }
        };
    }

    private Entity findTargetEntity(ClientLevel level, LocalPlayer player, JsonObject params, double maxReach) {
        if (params.has("entityId") || params.has("entity_id")) {
            int id = JsonUtil.getInt(params, "entityId", JsonUtil.getInt(params, "entity_id", -1));
            return id >= 0 ? level.getEntity(id) : null;
        }
        String uuidStr = JsonUtil.getString(params, "uuid", "");
        if (!uuidStr.isBlank()) {
            try {
                UUID uuid = UUID.fromString(uuidStr.trim());
                return level.getEntity(uuid);
            } catch (IllegalArgumentException e) {
                return null;
            }
        }
        // Nearest entity matching optional type filter (O(N) primitive scan, zero Vec3 per-candidate alloc).
        String typeFilter = JsonUtil.getString(params, "type", "").toLowerCase(Locale.ROOT);
        double ex = player.getX();
        double ey = player.getEyeY();
        double ez = player.getZ();
        double reachPlusTol = maxReach + 1e-6;
        double reachSq = reachPlusTol * reachPlusTol;
        AABB searchBox = new AABB(ex, ey, ez, ex, ey, ez).inflate(maxReach + 2.0);
        List<Entity> candidates = level.getEntities(player, searchBox, e -> {
            if (e == null || e == player || !e.isAlive()) {
                return false;
            }
            if (!typeFilter.isEmpty()) {
                String tid = entityTypeId(e);
                if (!containsIgnoreCaseAscii(tid, typeFilter)) {
                    return false;
                }
            }
            AABB bb = e.getBoundingBox();
            return closestPointDistSq(ex, ey, ez, bb.minX, bb.minY, bb.minZ, bb.maxX, bb.maxY, bb.maxZ) <= reachSq;
        });
        Entity best = null;
        double bestDistSq = Double.POSITIVE_INFINITY;
        for (int i = 0, n = candidates.size(); i < n; i++) {
            Entity e = candidates.get(i);
            AABB bb = e.getBoundingBox();
            double dSq = closestPointDistSq(ex, ey, ez, bb.minX, bb.minY, bb.minZ, bb.maxX, bb.maxY, bb.maxZ);
            if (dSq < bestDistSq) {
                bestDistSq = dSq;
                best = e;
            }
        }
        return best;
    }

    // -------------------------------------------------------------------------
    // Inventory selection & sneak packet helpers
    // -------------------------------------------------------------------------

    private SelectionOutcome ensureItemSelected(
            Minecraft mc,
            LocalPlayer player,
            MultiPlayerGameMode gameMode,
            InteractionHand hand,
            String requestedItem,
            boolean allowInventorySwap
    ) {
        Inventory inv = player.getInventory();
        int currentSlot = inv.getSelectedSlot();
        if (requestedItem == null || requestedItem.isBlank()) {
            return SelectionOutcome.success(currentSlot, -1);
        }
        String target = normalizeItemId(requestedItem);
        Item targetItem = resolveItemById(target);

        if (hand == InteractionHand.OFF_HAND) {
            ItemStack off = player.getItemInHand(InteractionHand.OFF_HAND);
            if (!off.isEmpty() && matchesItem(off, targetItem, target)) {
                return SelectionOutcome.success(currentSlot, -1);
            }
            return SelectionOutcome.fail(JsonUtil.err("ITEM_NOT_IN_OFFHAND",
                    "Requested item not in offhand: " + target));
        }

        // 1. Check hotbar (0..8)
        for (int i = 0; i < Inventory.SELECTION_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (!stack.isEmpty() && matchesItem(stack, targetItem, target)) {
                if (i != currentSlot) {
                    inv.setSelectedSlot(i);
                    if (player.connection != null) {
                        player.connection.send(new ServerboundSetCarriedItemPacket(i));
                    }
                }
                return SelectionOutcome.success(i, -1);
            }
        }

        // 2. Optionally swap from main inventory (9..35)
        if (!allowInventorySwap) {
            return SelectionOutcome.fail(JsonUtil.err("ITEM_NOT_IN_HOTBAR", "Item not in hotbar: " + target));
        }
        if (player.containerMenu != player.inventoryMenu) {
            return SelectionOutcome.fail(JsonUtil.err("MENU_OPEN",
                    "Cannot swap item from main inventory while another container menu is open"));
        }

        for (int i = InventoryMenu.INV_SLOT_START; i < InventoryMenu.INV_SLOT_END; i++) {
            ItemStack stack = inv.getItem(i);
            if (!stack.isEmpty() && matchesItem(stack, targetItem, target)) {
                int targetHotbar = findPreferredHotbarSlot(inv, currentSlot);
                if (targetHotbar != currentSlot) {
                    inv.setSelectedSlot(targetHotbar);
                    if (player.connection != null) {
                        player.connection.send(new ServerboundSetCarriedItemPacket(targetHotbar));
                    }
                }
                // In InventoryMenu, main inventory indices 9..35 map 1:1 to menu slots 9..35.
                gameMode.handleContainerInput(
                        player.inventoryMenu.containerId,
                        i,
                        targetHotbar,
                        ContainerInput.SWAP,
                        player);
                return SelectionOutcome.success(targetHotbar, i);
            }
        }

        return SelectionOutcome.fail(JsonUtil.err("ITEM_NOT_FOUND", "Item not found in inventory: " + target));
    }

    private int findPreferredHotbarSlot(Inventory inv, int currentSlot) {
        if (inv.getItem(currentSlot).isEmpty()) {
            return currentSlot;
        }
        for (int i = 0; i < Inventory.SELECTION_SIZE; i++) {
            if (inv.getItem(i).isEmpty()) {
                return i;
            }
        }
        return currentSlot;
    }

    /**
     * Ensures the active hand is empty (or non-blocking as a last resort when the entire
     * 36-slot inventory is full) without dropping or deleting any item.
     */
    private HandClearOutcome ensureClearHandForGui(
            LocalPlayer player,
            MultiPlayerGameMode gameMode,
            InteractionHand hand
    ) {
        Inventory inv = player.getInventory();
        int currentSlot = inv.getSelectedSlot();
        ItemStack current = player.getItemInHand(hand);
        if (current.isEmpty()) {
            return new HandClearOutcome(true, "already_empty", currentSlot, -1);
        }
        if (hand != InteractionHand.MAIN_HAND) {
            return new HandClearOutcome(false, "offhand_occupied", currentSlot, -1);
        }

        // 1. Prefer an existing empty hotbar slot (0..8) — zero inventory movement.
        for (int i = 0; i < Inventory.SELECTION_SIZE; i++) {
            if (inv.getItem(i).isEmpty()) {
                if (i != currentSlot) {
                    inv.setSelectedSlot(i);
                    if (player.connection != null) {
                        player.connection.send(new ServerboundSetCarriedItemPacket(i));
                    }
                }
                return new HandClearOutcome(true, "empty_hotbar", i, -1);
            }
        }

        // 2. If main inventory (9..35) has an empty slot and no external menu is open, swap safely.
        if (player.containerMenu == player.inventoryMenu) {
            for (int i = InventoryMenu.INV_SLOT_START; i < InventoryMenu.INV_SLOT_END; i++) {
                if (inv.getItem(i).isEmpty()) {
                    gameMode.handleContainerInput(
                            player.inventoryMenu.containerId,
                            i,
                            currentSlot,
                            ContainerInput.SWAP,
                            player);
                    return new HandClearOutcome(true, "swap_to_empty_inv", currentSlot, i);
                }
            }
        }

        // 3. Entire 36-slot inventory is full: pick a non-blocking hotbar item over blocks/wrenches/motors.
        if (!isLikelyBlockingItem(itemId(current), current.getItem() instanceof BlockItem)) {
            return new HandClearOutcome(true, "current_non_blocking", currentSlot, -1);
        }
        for (int i = 0; i < Inventory.SELECTION_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && !isLikelyBlockingItem(itemId(st), st.getItem() instanceof BlockItem)) {
                inv.setSelectedSlot(i);
                if (player.connection != null) {
                    player.connection.send(new ServerboundSetCarriedItemPacket(i));
                }
                return new HandClearOutcome(true, "non_blocking_hotbar", i, -1);
            }
        }

        return new HandClearOutcome(false, "failed_full_inv", currentSlot, -1);
    }

    /**
     * Executes an interaction with authentic MC 26.4 sneak input state
     * ({@code LocalPlayer.isShiftKeyDown()} reads {@code input.keyPresses.shift()},
     * and the server reads {@link ServerboundPlayerInputPacket}).
     * Forces both {@code true} and {@code false} explicitly so a currently held
     * sneak key never suppresses GUI opening when {@code sneak=false}.
     */
    private InteractionResult withOptionalSneak(
            LocalPlayer player,
            boolean sneak,
            Callable<InteractionResult> action
    ) {
        if (player.input == null) {
            try {
                return action.call();
            } catch (Exception e) {
                LOG.warn("[oalgomind] Interaction threw exception", e);
                return InteractionResult.FAIL;
            }
        }
        Input prev = player.input.keyPresses != null ? player.input.keyPresses : Input.EMPTY;
        boolean changed = prev.shift() != sneak;
        if (changed) {
            Input updated = VirtualInputController.cachedInput(
                    prev.forward(), prev.backward(), prev.left(), prev.right(),
                    prev.jump(), sneak, prev.sprint());
            player.input.keyPresses = updated;
            if (player.connection != null) {
                player.connection.send(new ServerboundPlayerInputPacket(updated));
            }
        } else if (player.connection != null && player.isCrouching() != sneak) {
            // Sync server-side sneak state if pose/input drifted on a prior tick.
            player.connection.send(new ServerboundPlayerInputPacket(prev));
        }
        try {
            return action.call();
        } catch (Exception e) {
            LOG.warn("[oalgomind] Interaction (sneak={}) threw exception", sneak, e);
            return InteractionResult.FAIL;
        } finally {
            if (changed) {
                player.input.keyPresses = prev;
                if (player.connection != null) {
                    player.connection.send(new ServerboundPlayerInputPacket(prev));
                }
            }
        }
    }

    private float[] aimAt(LocalPlayer player, double tx, double ty, double tz, boolean sendPacket) {
        float[] yp = computeYawPitch(player.getX(), player.getEyeY(), player.getZ(), tx, ty, tz);
        setLookRotation(player, yp[0], yp[1], sendPacket);
        return yp;
    }

    private void setLookRotation(LocalPlayer player, float yaw, float pitch, boolean sendPacket) {
        float normYaw = normalizeYaw(yaw);
        float clampedPitch = clampFloat(pitch, -90f, 90f);
        player.setYRot(normYaw);
        player.setXRot(clampedPitch);
        player.yRotO = normYaw;
        player.xRotO = clampedPitch;
        player.setYHeadRot(normYaw);
        if (sendPacket && player.connection != null) {
            player.connection.send(new ServerboundMovePlayerPacket.Rot(
                    normYaw, clampedPitch, player.onGround(), player.horizontalCollision));
        }
    }

    private BlockHitResult clipTowardPoint(ClientLevel level, LocalPlayer player, Vec3 eye, Vec3 targetPoint) {
        Vec3 dir = targetPoint.subtract(eye);
        double len = dir.length();
        if (len < 1e-6) {
            return null;
        }
        // Extend slightly past face plane so clip cleanly resolves the hit block face.
        Vec3 end = targetPoint.add(dir.scale(0.05 / len));
        return level.clip(new ClipContext(
                eye, end, ClipContext.Block.OUTLINE, ClipContext.Fluid.NONE, player));
    }

    private BlockHitResult raycastToBlock(ClientLevel level, LocalPlayer player, Vec3 eye, Vec3 targetPoint, BlockPos expectedPos) {
        BlockHitResult ray = clipTowardPoint(level, player, eye, targetPoint);
        if (ray != null && ray.getType() == HitResult.Type.BLOCK && ray.getBlockPos().equals(expectedPos)) {
            return ray;
        }
        return null;
    }

    private boolean checkLineOfSight(ClientLevel level, LocalPlayer player, Vec3 eye, Vec3 targetPoint, BlockPos expectedPos) {
        Vec3 dir = targetPoint.subtract(eye);
        if (dir.length() < 1e-6) {
            return true;
        }
        return raycastToBlock(level, player, eye, targetPoint, expectedPos) != null;
    }

    // -------------------------------------------------------------------------
    // Threading helpers
    // -------------------------------------------------------------------------

    private JsonObject executeMultiTick(java.util.function.Function<Minecraft, TickTask> factory, long timeoutMs) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client not initialized");
        }
        if (mc.isSameThread()) {
            if (mc.level == null || mc.player == null || mc.gameMode == null) {
                return JsonUtil.err("NOT_IN_WORLD", "World or player not available");
            }
            TickTask task = factory.apply(mc);
            return runImmediateTask(task, mc);
        }

        ensureTickListener();
        CompletableFuture<JsonObject> resultFuture = new CompletableFuture<>();
        AtomicReference<TickTask> taskRef = new AtomicReference<>();
        mc.execute(() -> {
            if (mc.level == null || mc.player == null || mc.gameMode == null) {
                resultFuture.complete(JsonUtil.err("NOT_IN_WORLD", "World or player not available"));
                return;
            }
            try {
                TickTask task = factory.apply(mc);
                task.attach(resultFuture);
                taskRef.set(task);
                if (!task.tick(mc)) {
                    activeTasks.add(task);
                }
            } catch (Throwable t) {
                LOG.warn("[oalgomind] BlockInteractionEngine failed starting task", t);
                resultFuture.complete(JsonUtil.err("INTERNAL_ERROR",
                        t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName()));
            }
        });

        try {
            return resultFuture.get(timeoutMs, TimeUnit.MILLISECONDS);
        } catch (TimeoutException e) {
            cancelScheduledTask(mc, taskRef.get());
            return JsonUtil.err("TIMEOUT", "Interaction timed out after " + timeoutMs + "ms");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            cancelScheduledTask(mc, taskRef.get());
            return JsonUtil.err("INTERRUPTED", "Interaction interrupted");
        } catch (ExecutionException e) {
            Throwable cause = e.getCause() != null ? e.getCause() : e;
            return JsonUtil.err("INTERNAL_ERROR", cause.getMessage() != null ? cause.getMessage() : cause.getClass().getSimpleName());
        }
    }

    private void cancelScheduledTask(Minecraft mc, TickTask task) {
        if (task == null) {
            return;
        }
        activeTasks.remove(task);
        mc.execute(() -> {
            try {
                task.cancel(mc);
            } catch (Throwable t) {
                LOG.debug("[oalgomind] Failed cancelling timed-out task", t);
            }
        });
    }

    // -------------------------------------------------------------------------
    // Pure static geometry & parsing helpers (unit-testable without MC runtime)
    // -------------------------------------------------------------------------

    /** Computes Minecraft yaw (-180..+180) and pitch (-90..+90) from eye to target. */
    public static float[] computeYawPitch(double ex, double ey, double ez, double tx, double ty, double tz) {
        double dx = tx - ex;
        double dy = ty - ey;
        double dz = tz - ez;
        double horiz = Math.sqrt(dx * dx + dz * dz);
        float yaw = normalizeYaw((float) (Math.toDegrees(Math.atan2(dz, dx)) - 90.0));
        float pitch = clampFloat((float) -Math.toDegrees(Math.atan2(dy, horiz)), -90.0f, 90.0f);
        return new float[]{yaw, pitch};
    }

    /** Wraps yaw angle into (-180, 180]. */
    public static float normalizeYaw(float yaw) {
        float y = yaw % 360.0f;
        if (y > 180.0f) {
            y -= 360.0f;
        } else if (y <= -180.0f) {
            y += 360.0f;
        }
        return y;
    }

    /** Exact Euclidean reach check with tiny floating-point tolerance. */
    public static boolean isWithinReach(double ex, double ey, double ez, double hx, double hy, double hz, double maxReach) {
        double dx = hx - ex;
        double dy = hy - ey;
        double dz = hz - ez;
        return (dx * dx + dy * dy + dz * dz) <= (maxReach + 1e-6) * (maxReach + 1e-6);
    }

    /**
     * Zero-allocation floor-safe camera position writer into {@code out[0..2]}.
     */
    public static void computeFloorSafeCameraPosInto(
            double tx, double ty, double tz,
            int faceStepX, int faceStepY, int faceStepZ,
            double backoff, double minFloorY,
            double[] out
    ) {
        double safeBackoff = Math.max(0.2, backoff);
        double offset = 0.5 + safeBackoff;
        double rawY = ty + 0.5 + faceStepY * offset;
        out[0] = tx + 0.5 + faceStepX * offset;
        out[1] = Math.max(ty + 0.2, Math.max(minFloorY, rawY));
        out[2] = tz + 0.5 + faceStepZ * offset;
    }

    /**
     * Computes a floor-safe unobstructed camera position facing {@code (tx + 0.5, ty + 0.5, tz + 0.5)}.
     * Always enforces {@code cameraY >= max(ty + 0.2, minFloorY)} so the camera never clips below the floor.
     */
    public static double[] computeFloorSafeCameraPos(
            double tx, double ty, double tz,
            int faceStepX, int faceStepY, int faceStepZ,
            double backoff, double minFloorY
    ) {
        double[] out = new double[3];
        computeFloorSafeCameraPosInto(tx, ty, tz, faceStepX, faceStepY, faceStepZ, backoff, minFloorY, out);
        return out;
    }

    /** Computes a point on the given face of unit cube {@code pos} using (u, v) in [0, 1]. */
    public static Vec3 faceHitPoint(BlockPos pos, Direction face, double u, double v) {
        double cu = Math.max(0.0, Math.min(1.0, u));
        double cv = Math.max(0.0, Math.min(1.0, v));
        double x = pos.getX();
        double y = pos.getY();
        double z = pos.getZ();
        return new Vec3(
                faceHitX(x, face, cu, cv),
                faceHitY(y, face, cu, cv),
                faceHitZ(z, face, cu, cv));
    }

    private static double faceHitX(double x, Direction face, double cu, double cv) {
        return switch (face) {
            case WEST -> x;
            case EAST -> x + 1.0;
            default -> x + cu;
        };
    }

    private static double faceHitY(double y, Direction face, double cu, double cv) {
        return switch (face) {
            case UP -> y + 1.0;
            case DOWN -> y;
            default -> y + cv;
        };
    }

    private static double faceHitZ(double z, Direction face, double cu, double cv) {
        return switch (face) {
            case NORTH -> z;
            case SOUTH -> z + 1.0;
            case UP, DOWN -> z + cv;
            case WEST, EAST -> z + cu;
        };
    }

    private static double boundedFaceX(double tx, Direction face, double u, double v, double minX, double maxX) {
        return switch (face) {
            case WEST -> tx + minX;
            case EAST -> tx + maxX;
            default -> tx + minX + (maxX - minX) * u;
        };
    }

    private static double boundedFaceY(double ty, Direction face, double u, double v, double minY, double maxY) {
        return switch (face) {
            case UP -> ty + maxY;
            case DOWN -> ty + minY;
            default -> ty + minY + (maxY - minY) * v;
        };
    }

    private static double boundedFaceZ(double tz, Direction face, double u, double v, double minZ, double maxZ) {
        return switch (face) {
            case NORTH -> tz + minZ;
            case SOUTH -> tz + maxZ;
            case UP, DOWN -> tz + minZ + (maxZ - minZ) * v;
            case WEST, EAST -> tz + minZ + (maxZ - minZ) * u;
        };
    }

    /**
     * Squared distance from point {@code (px, py, pz)} to axis-aligned box {@code [min, max]} (0 B).
     */
    public static double closestPointDistSq(
            double px, double py, double pz,
            double minX, double minY, double minZ,
            double maxX, double maxY, double maxZ
    ) {
        double cx = px < minX ? minX : (px > maxX ? maxX : px);
        double cy = py < minY ? minY : (py > maxY ? maxY : py);
        double cz = pz < minZ ? minZ : (pz > maxZ ? maxZ : pz);
        double dx = cx - px;
        double dy = cy - py;
        double dz = cz - pz;
        return dx * dx + dy * dy + dz * dz;
    }

    /**
     * Returns true when {@code block.place} should sneak during placement: either explicitly requested,
     * or automatically when placing against a block entity (chest/furnace/machine) and sneak was not
     * explicitly configured.
     */
    public static boolean shouldAutoSneakForPlacement(
            boolean explicitSneakParam,
            boolean requestedSneak,
            boolean supportHasBlockEntity
    ) {
        return requestedSneak || (!explicitSneakParam && supportHasBlockEntity);
    }

    /**
     * Resolves effective sneak state for {@code block.interact}, supporting explicit {@code shiftClick}
     * machine interactions while preserving {@link #shouldForceNoSneak(boolean, boolean, boolean)}.
     */
    public static boolean resolveInteractSneak(
            boolean requestedSneak,
            boolean shiftClickRequested,
            boolean expectScreenExplicit,
            boolean expectScreen,
            boolean allowSneakExplicit,
            boolean allowSneak
    ) {
        if (shiftClickRequested) {
            boolean effExpect = expectScreenExplicit && expectScreen;
            boolean effAllow = !allowSneakExplicit || allowSneak;
            return !shouldForceNoSneak(true, effExpect, effAllow);
        }
        return !shouldForceNoSneak(requestedSneak, expectScreen, allowSneak) && requestedSneak;
    }

    public static boolean shouldClearHandForInteract(
            boolean keepHeldItem,
            String requestedItem,
            boolean hasExplicitClearHand,
            boolean clearHandParam,
            boolean expectScreen
    ) {
        if (requestedItem != null && !requestedItem.isBlank()) {
            return false;
        }
        if (hasExplicitClearHand) {
            return clearHandParam;
        }
        return !keepHeldItem && expectScreen;
    }

    public static boolean shouldForceNoSneak(boolean requestedSneak, boolean expectScreen, boolean allowSneak) {
        return expectScreen && !allowSneak;
    }

    /** Heuristic identifying held items likely to intercept machine right-click GUI opening (0 B). */
    public static boolean isLikelyBlockingItem(String itemId, boolean isBlockItem) {
        if (isBlockItem) {
            return true;
        }
        if (itemId == null || itemId.isBlank()) {
            return false;
        }
        for (String kw : BLOCKING_ITEM_KEYWORDS) {
            if (containsIgnoreCaseAscii(itemId, kw)) {
                return true;
            }
        }
        return false;
    }

    /** Compares two fallback camera candidates: prefer in-reach, then unobstructed front, then closest distance. */
    public static boolean isBetterCameraFallback(
            boolean candInReach, boolean candFrontClear, double candDist,
            boolean curInReach, boolean curFrontClear, double curDist
    ) {
        if (candInReach != curInReach) {
            return candInReach;
        }
        if (candFrontClear != curFrontClear) {
            return candFrontClear;
        }
        return candDist < curDist;
    }

    private static List<Direction> parsePreferredFaces(JsonObject params) {
        if (params == null) {
            return List.of();
        }
        List<Direction> out = null;
        Direction single = parseDirection(JsonUtil.getString(params, "face", ""));
        if (single != null) {
            out = new ArrayList<>(4);
            out.add(single);
        }
        for (String key : APPROACH_FACE_KEYS) {
            if (params.has(key) && params.get(key).isJsonArray()) {
                for (JsonElement el : params.getAsJsonArray(key)) {
                    if (el != null && el.isJsonPrimitive()) {
                        Direction d = parseDirection(el.getAsString());
                        if (d != null) {
                            if (out == null) {
                                out = new ArrayList<>(4);
                            }
                            if (!out.contains(d)) {
                                out.add(d);
                            }
                        }
                    }
                }
            }
        }
        return out != null ? out : List.of();
    }

    public static Direction parseDirection(String name) {
        if (name == null) {
            return null;
        }
        int start = 0;
        int end = name.length();
        while (start < end && name.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && name.charAt(end - 1) <= ' ') {
            end--;
        }
        int len = end - start;
        if (len == 0) {
            return null;
        }
        return switch (len) {
            case 1 -> switch (toLowerAscii(name.charAt(start))) {
                case 'n' -> Direction.NORTH;
                case 's' -> Direction.SOUTH;
                case 'e' -> Direction.EAST;
                case 'w' -> Direction.WEST;
                default -> null;
            };
            case 2 -> {
                char c0 = toLowerAscii(name.charAt(start));
                char c1 = toLowerAscii(name.charAt(start + 1));
                if (c0 == 'u' && c1 == 'p') yield Direction.UP;
                if (c0 == '+') {
                    yield switch (c1) {
                        case 'y' -> Direction.UP;
                        case 'z' -> Direction.SOUTH;
                        case 'x' -> Direction.EAST;
                        default -> null;
                    };
                }
                if (c0 == '-') {
                    yield switch (c1) {
                        case 'y' -> Direction.DOWN;
                        case 'z' -> Direction.NORTH;
                        case 'x' -> Direction.WEST;
                        default -> null;
                    };
                }
                yield null;
            }
            case 3 -> equalsAsciiLower(name, start, end, "top") ? Direction.UP : null;
            case 4 -> {
                if (equalsAsciiLower(name, start, end, "down")) yield Direction.DOWN;
                if (equalsAsciiLower(name, start, end, "east")) yield Direction.EAST;
                if (equalsAsciiLower(name, start, end, "west")) yield Direction.WEST;
                yield null;
            }
            case 5 -> {
                if (equalsAsciiLower(name, start, end, "north")) yield Direction.NORTH;
                if (equalsAsciiLower(name, start, end, "south")) yield Direction.SOUTH;
                yield null;
            }
            case 6 -> equalsAsciiLower(name, start, end, "bottom") ? Direction.DOWN : null;
            default -> Direction.byName(name.substring(start, end).toLowerCase(Locale.ROOT));
        };
    }

    public static InteractionHand parseHand(String handStr) {
        if (handStr == null) {
            return InteractionHand.MAIN_HAND;
        }
        int start = 0;
        int end = handStr.length();
        while (start < end && handStr.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && handStr.charAt(end - 1) <= ' ') {
            end--;
        }
        int len = end - start;
        if ((len == 3 && equalsAsciiLower(handStr, start, end, "off"))
                || (len == 7 && equalsAsciiLower(handStr, start, end, "offhand"))
                || (len == 8 && equalsAsciiLower(handStr, start, end, "off_hand"))) {
            return InteractionHand.OFF_HAND;
        }
        return InteractionHand.MAIN_HAND;
    }

    public static String normalizeItemId(String raw) {
        if (raw == null) {
            return "";
        }
        int start = 0;
        int end = raw.length();
        while (start < end && raw.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && raw.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start == end) {
            return "";
        }
        boolean hasColon = false;
        boolean hasUpper = false;
        for (int i = start; i < end; i++) {
            char c = raw.charAt(i);
            if (c == ':') {
                hasColon = true;
            } else if (c >= 'A' && c <= 'Z') {
                hasUpper = true;
            }
        }
        if (start == 0 && end == raw.length() && hasColon && !hasUpper) {
            return raw;
        }
        String s = (start == 0 && end == raw.length()) ? raw : raw.substring(start, end);
        if (hasUpper) {
            s = s.toLowerCase(Locale.ROOT);
        }
        return hasColon ? s : "minecraft:" + s;
    }

    private static double computeEffectiveReach(JsonObject params, double playerRange, double fallback) {
        double base = playerRange > 0 ? Math.min(playerRange, MAX_ALLOWED_REACH) : fallback;
        double requested = JsonUtil.getDouble(params, "reach",
                JsonUtil.getDouble(params, "maxReach", base));
        if (requested <= 0) {
            return base;
        }
        return Math.min(requested, MAX_ALLOWED_REACH);
    }

    private static Direction directionBetween(BlockPos from, BlockPos to) {
        int dx = to.getX() - from.getX();
        int dy = to.getY() - from.getY();
        int dz = to.getZ() - from.getZ();
        if (Math.abs(dy) >= Math.abs(dx) && Math.abs(dy) >= Math.abs(dz)) {
            return dy >= 0 ? Direction.UP : Direction.DOWN;
        }
        if (Math.abs(dx) >= Math.abs(dz)) {
            return dx >= 0 ? Direction.EAST : Direction.WEST;
        }
        return dz >= 0 ? Direction.SOUTH : Direction.NORTH;
    }

    private static Vec3 closestPointOnBox(Vec3 p, AABB box) {
        double cx = Math.max(box.minX, Math.min(box.maxX, p.x));
        double cy = Math.max(box.minY, Math.min(box.maxY, p.y));
        double cz = Math.max(box.minZ, Math.min(box.maxZ, p.z));
        return new Vec3(cx, cy, cz);
    }

    private static boolean hasCoords(JsonObject params) {
        return params != null && params.has("x") && params.has("y") && params.has("z");
    }

    private static boolean hasNewScreen(Minecraft mc, String initialScreenClass) {
        Screen cur = mc.gui != null ? mc.gui.screen() : null;
        if (cur == null) {
            return false;
        }
        String now = cur.getClass().getName();
        return initialScreenClass.isEmpty() || !now.equals(initialScreenClass);
    }

    private static Item resolveItemById(String normalizedTarget) {
        if (normalizedTarget == null || normalizedTarget.isEmpty()) {
            return null;
        }
        Identifier id = Identifier.tryParse(normalizedTarget);
        if (id == null || !BuiltInRegistries.ITEM.containsKey(id)) {
            return null;
        }
        Item item = BuiltInRegistries.ITEM.getValue(id);
        return item != Items.AIR ? item : null;
    }

    private static boolean matchesItem(ItemStack stack, Item resolvedTarget, String normalizedTarget) {
        if (resolvedTarget != null) {
            return stack.getItem() == resolvedTarget;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key != null && identifierEqualsIgnoreCase(key, normalizedTarget);
    }

    private static boolean identifierEqualsIgnoreCase(Identifier id, String normalizedTarget) {
        int colon = normalizedTarget.indexOf(':');
        if (colon < 0) {
            return "minecraft".equalsIgnoreCase(id.getNamespace())
                    && id.getPath().equalsIgnoreCase(normalizedTarget);
        }
        String ns = id.getNamespace();
        String path = id.getPath();
        int pathLen = normalizedTarget.length() - colon - 1;
        return ns.length() == colon
                && path.length() == pathLen
                && normalizedTarget.regionMatches(true, 0, ns, 0, colon)
                && normalizedTarget.regionMatches(true, colon + 1, path, 0, pathLen);
    }

    private static char toLowerAscii(char c) {
        return (c >= 'A' && c <= 'Z') ? (char) (c + 32) : c;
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

    private static boolean containsIgnoreCaseAscii(String haystack, String lowerNeedle) {
        int hLen = haystack.length();
        int nLen = lowerNeedle.length();
        if (nLen == 0) {
            return true;
        }
        if (nLen > hLen) {
            return false;
        }
        char first = lowerNeedle.charAt(0);
        int maxStart = hLen - nLen;
        for (int i = 0; i <= maxStart; i++) {
            if (toLowerAscii(haystack.charAt(i)) != first) {
                continue;
            }
            boolean match = true;
            for (int j = 1; j < nLen; j++) {
                if (toLowerAscii(haystack.charAt(i + j)) != lowerNeedle.charAt(j)) {
                    match = false;
                    break;
                }
            }
            if (match) {
                return true;
            }
        }
        return false;
    }

    private static String itemId(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key != null ? key.toString() : "";
    }

    private static String blockId(BlockState state) {
        return state == null ? "" : blockId(state.getBlock());
    }

    private static String blockId(Block block) {
        if (block == null) {
            return "";
        }
        Identifier key = BuiltInRegistries.BLOCK.getKey(block);
        return key != null ? key.toString() : "";
    }

    private static String entityTypeId(Entity entity) {
        if (entity == null) {
            return "";
        }
        Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType());
        return key != null ? key.toString() : "";
    }

    private static String formatInteractionResult(InteractionResult res) {
        if (res == null) {
            return "NONE";
        }
        if (res == InteractionResult.CONSUME) {
            return "CONSUME";
        }
        if (res == InteractionResult.SUCCESS_SERVER) {
            return "SUCCESS_SERVER";
        }
        if (res == InteractionResult.SUCCESS || res instanceof InteractionResult.Success) {
            return "SUCCESS";
        }
        if (res == InteractionResult.FAIL) {
            return "FAIL";
        }
        if (res == InteractionResult.TRY_WITH_EMPTY_HAND) {
            return "TRY_WITH_EMPTY_HAND";
        }
        return "PASS";
    }

    private static JsonObject buildHitResultJson(
            ClientLevel level,
            BlockHitResult sent,
            HitResult raycast,
            BlockPos expectedPos
    ) {
        JsonObject o = new JsonObject();
        if (sent != null) {
            o.addProperty("type", "BLOCK");
            o.add("blockPos", posJson(sent.getBlockPos()));
            o.addProperty("face", sent.getDirection() != null ? sent.getDirection().getName() : "");
            o.add("location", vecJson(sent.getLocation()));
            o.addProperty("inside", sent.isInside());
            o.addProperty("matchesTarget", sent.getBlockPos().equals(expectedPos));
        } else {
            o.addProperty("type", "NONE");
            o.addProperty("matchesTarget", false);
        }
        if (raycast instanceof BlockHitResult bhr && bhr.getType() == HitResult.Type.BLOCK) {
            o.addProperty("raycastType", bhr.getType().name());
            o.add("raycastBlockPos", posJson(bhr.getBlockPos()));
            o.addProperty("raycastFace", bhr.getDirection() != null ? bhr.getDirection().getName() : "");
            o.addProperty("raycastMatchesTarget", bhr.getBlockPos().equals(expectedPos));
            o.addProperty("raycastBlockId", level != null && level.isLoaded(bhr.getBlockPos())
                    ? blockId(level.getBlockState(bhr.getBlockPos())) : "");
        } else if (raycast != null) {
            o.addProperty("raycastType", raycast.getType().name());
            o.addProperty("raycastMatchesTarget", false);
        } else {
            o.addProperty("raycastType", "NONE");
            o.addProperty("raycastMatchesTarget", false);
        }
        return o;
    }

    private static JsonObject buildCameraJson(CameraSolution cam, boolean repositioned) {
        JsonObject o = new JsonObject();
        o.addProperty("x", round3(cam.camX));
        o.addProperty("y", round3(cam.camY));
        o.addProperty("z", round3(cam.camZ));
        o.addProperty("face", cam.face != null ? cam.face.getName() : "");
        o.addProperty("hitX", round3(cam.hitVec.x));
        o.addProperty("hitY", round3(cam.hitVec.y));
        o.addProperty("hitZ", round3(cam.hitVec.z));
        o.addProperty("unobstructed", cam.unobstructed);
        o.addProperty("repositioned", repositioned);
        return o;
    }

    private static JsonObject posJson(BlockPos p) {
        JsonObject o = new JsonObject();
        o.addProperty("x", p.getX());
        o.addProperty("y", p.getY());
        o.addProperty("z", p.getZ());
        return o;
    }

    private static JsonObject vecJson(Vec3 v) {
        JsonObject o = new JsonObject();
        if (v != null) {
            o.addProperty("x", round3(v.x));
            o.addProperty("y", round3(v.y));
            o.addProperty("z", round3(v.z));
        }
        return o;
    }

    private static String formatPos(BlockPos p) {
        return "(" + p.getX() + "," + p.getY() + "," + p.getZ() + ")";
    }

    private static double dot(double ax, double ay, double az, double bx, double by, double bz) {
        return ax * bx + ay * by + az * bz;
    }

    private static double round3(double v) {
        return Math.round(v * 1000.0) / 1000.0;
    }

    private static int clampInt(int v, int min, int max) {
        return Math.max(min, Math.min(max, v));
    }

    private static float clampFloat(float v, float min, float max) {
        return Math.max(min, Math.min(max, v));
    }

    // -------------------------------------------------------------------------
    // Internal helper types
    // -------------------------------------------------------------------------

    private abstract static class TickTask {
        CompletableFuture<JsonObject> future = new CompletableFuture<>();

        void attach(CompletableFuture<JsonObject> target) {
            this.future = target;
        }

        void complete(JsonObject result) {
            future.complete(result);
        }

        /** @return true when finished and ready to be removed from the active list. */
        abstract boolean tick(Minecraft mc);

        /** Cleanup hook invoked on timeout/interruption on the client thread. */
        void cancel(Minecraft mc) {
        }
    }

    private record HandClearOutcome(boolean cleared, String method, int selectedSlot, int swappedFromSlot) {
    }

    private record SelectionOutcome(boolean ok, int hotbarSlot, int swappedFromSlot, JsonObject error) {
        static SelectionOutcome success(int hotbarSlot, int swappedFromSlot) {
            return new SelectionOutcome(true, hotbarSlot, swappedFromSlot, null);
        }

        static SelectionOutcome fail(JsonObject error) {
            return new SelectionOutcome(false, -1, -1, error);
        }
    }

    private record PlacementTarget(BlockPos supportPos, Direction clickFace, Vec3 hitVec, boolean lineOfSight, double score) {
        PlacementTarget(BlockPos supportPos, Direction clickFace, Vec3 hitVec, boolean lineOfSight) {
            this(supportPos, clickFace, hitVec, lineOfSight, 0.0);
        }
    }

    private record CameraSolution(Direction face, Vec3 hitVec, double camX, double camY, double camZ, double distance, boolean unobstructed) {
    }
}
