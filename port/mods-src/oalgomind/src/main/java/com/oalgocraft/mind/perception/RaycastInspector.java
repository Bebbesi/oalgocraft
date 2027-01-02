package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.Callable;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.function.Predicate;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.ByteArrayTag;
import net.minecraft.nbt.ByteTag;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.DoubleTag;
import net.minecraft.nbt.FloatTag;
import net.minecraft.nbt.IntArrayTag;
import net.minecraft.nbt.IntTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.LongArrayTag;
import net.minecraft.nbt.LongTag;
import net.minecraft.nbt.ShortTag;
import net.minecraft.nbt.StringTag;
import net.minecraft.nbt.Tag;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.energy.EnergyHandler;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import net.neoforged.neoforge.transfer.item.ItemResource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Multi-distance raycast probe, looked-at block/entity inspector, authoritative
 * {@link BlockEntity} NBT dumper, NeoForge 26.4 Transfer API capability inspector,
 * and reusable dot/bracket NBT path query helper (MC 26.4 / NeoForge 26.4.0.32-beta).
 */
public final class RaycastInspector {
    public static final double DEFAULT_DISTANCE = 64.0;
    public static final double MAX_DISTANCE = 128.0;
    public static final double MIN_DISTANCE = 0.5;
    private static final long CLIENT_TIMEOUT_MS = 2500L;
    private static final long SERVER_TIMEOUT_MS = 2500L;
    private static final int DEFAULT_MAX_DEPTH = 12;
    private static final int DEFAULT_MAX_NBT_ENTRIES = 512;
    private static final int DEFAULT_MAX_SLOTS = 128;
    private static final int MAX_SLOTS_LIMIT = 512;
    private static final int MAX_ARRAY_ELEMENTS = 256;
    private static final Direction[] ALL_SIDES = {
            null,
            Direction.DOWN,
            Direction.UP,
            Direction.NORTH,
            Direction.SOUTH,
            Direction.WEST,
            Direction.EAST
    };
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.raycast");

    // Zero-allocation static entity filters for tight AABB broadphase raycasts
    private static final Predicate<Entity> PICKABLE_ENTITY_FILTER =
            e -> e != null && e.isAlive() && !e.isSpectator() && e.isPickable();
    private static final Predicate<Entity> ANY_ENTITY_FILTER =
            e -> e != null && e.isAlive() && !e.isSpectator();

    // Registry key string caches (computed once per registry entry)
    private static final ConcurrentHashMap<Block, String> BLOCK_ID_CACHE = new ConcurrentHashMap<>(512);
    private static final ConcurrentHashMap<BlockEntityType<?>, String> BE_TYPE_ID_CACHE = new ConcurrentHashMap<>(128);
    private static final ConcurrentHashMap<EntityType<?>, String> ENTITY_TYPE_ID_CACHE = new ConcurrentHashMap<>(128);
    private static final ConcurrentHashMap<Item, String> ITEM_ID_CACHE = new ConcurrentHashMap<>(256);
    private static final ConcurrentHashMap<Fluid, String> FLUID_ID_CACHE = new ConcurrentHashMap<>(64);

    // Compiled NBT path cache (bounded; sentinel marks invalid syntax)
    private static final int MAX_NBT_PATH_CACHE_ENTRIES = 512;
    private static final PathStep[] INVALID_NBT_PATH = new PathStep[0];
    private static final ConcurrentHashMap<String, PathStep[]> NBT_PATH_CACHE = new ConcurrentHashMap<>(128);

    private final MindContext context;
    private volatile ProbeTickCache probeTickCache;

    public RaycastInspector() {
        this(MindContext.get());
    }

    public RaycastInspector(MindContext context) {
        this.context = context;
        if (context != null) {
            context.registerService(RaycastInspector.class, this);
            registerRpcs(context);
        }
    }

    /**
     * Clears tick-scoped probe cache (for deterministic unit tests).
     */
    public void clearTickCaches() {
        probeTickCache = null;
    }

    public static void clearCompiledPathCache() {
        NBT_PATH_CACHE.clear();
    }

    public static RaycastInspector install() {
        MindContext ctx = MindContext.get();
        return ctx.findService(RaycastInspector.class).orElseGet(() -> new RaycastInspector(ctx));
    }

    public void registerRpcs() {
        if (context != null) {
            registerRpcs(context);
        }
    }

    private void registerRpcs(MindContext ctx) {
        ctx.registerRpc("raycast.probe", this::handleProbe);
        ctx.registerRpc("raycast.block_entity", this::handleBlockEntity);
        ctx.registerRpc("raycast.capabilities", this::handleCapabilities);
        ctx.registerRpc("raycast.nbt_path", this::handleNbtPath);
    }

    // -------------------------------------------------------------------------
    // RPC: raycast.probe
    // -------------------------------------------------------------------------

    private JsonObject handleProbe(JsonObject params) {
        boolean includeBlockEntity = JsonUtil.getBool(params, "includeBlockEntity", false);
        JsonObject out = runOnClientThread(mc -> probeOnClient(mc, params));
        if (includeBlockEntity
                && JsonUtil.getBool(out, "ok", false)
                && "BLOCK".equals(JsonUtil.getString(out, "hitType", ""))
                && out.has("block")
                && JsonUtil.getBool(out.getAsJsonObject("block"), "hasBlockEntity", false)
                && out.has("blockPos")) {
            JsonObject bp = out.getAsJsonObject("blockPos");
            BlockPos pos = new BlockPos(
                    JsonUtil.getInt(bp, "x", 0),
                    JsonUtil.getInt(bp, "y", 0),
                    JsonUtil.getInt(bp, "z", 0));
            out.add("blockEntity", inspectBlockEntity(
                    pos, "full", null, false, DEFAULT_MAX_DEPTH, DEFAULT_MAX_NBT_ENTRIES, true));
        }
        return out;
    }

    private JsonObject probeOnClient(Minecraft mc, JsonObject params) {
        ClientLevel level = mc.level;
        LocalPlayer player = mc.player;
        if (level == null || player == null) {
            return JsonUtil.err("NOT_IN_WORLD", "No active level or player");
        }

        double maxDistance = clamp(JsonUtil.getDouble(params, "distance", DEFAULT_DISTANCE), MIN_DISTANCE, MAX_DISTANCE);
        boolean includeEntities = JsonUtil.getBool(params, "includeEntities", true);
        boolean onlyPickable = JsonUtil.getBool(params, "onlyPickable", true);
        float entityMargin = (float) clamp(JsonUtil.getDouble(params, "entityMargin", 0.0), 0.0, 1.5);

        ClipContext.Block blockMode = parseBlockMode(JsonUtil.getString(params, "blockMode", "outline"));
        ClipContext.Fluid fluidMode = parseFluidMode(params);

        boolean hasCustomOrigin = hasAll3(params, "ox", "oy", "oz");
        Vec3 origin;
        if (hasCustomOrigin) {
            origin = new Vec3(
                    JsonUtil.getDouble(params, "ox", 0.0),
                    JsonUtil.getDouble(params, "oy", 0.0),
                    JsonUtil.getDouble(params, "oz", 0.0)
            );
        } else {
            origin = player.getEyePosition();
        }

        boolean hasYaw = hasNumber(params, "yaw");
        boolean hasPitch = hasNumber(params, "pitch");
        float yaw = hasYaw ? (float) JsonUtil.getDouble(params, "yaw", player.getYRot()) : player.getYRot();
        float pitch = hasPitch
                ? (float) clamp(JsonUtil.getDouble(params, "pitch", player.getXRot()), -90.0, 90.0)
                : player.getXRot();

        long gameTime = level.getGameTime();
        int playerId = player.getId();
        ProbeTickCache cached = probeTickCache;
        if (cached != null && cached.matches(
                level, gameTime, playerId, origin.x, origin.y, origin.z,
                yaw, pitch, maxDistance, blockMode, fluidMode, includeEntities, onlyPickable, entityMargin)) {
            return cached.result.deepCopy();
        }

        Vec3 look = (hasYaw || hasPitch)
                ? Entity.calculateViewVector(pitch, yaw)
                : player.getViewVector(1.0f);
        if (look.lengthSqr() < 1.0e-12) {
            look = Entity.calculateViewVector(pitch, yaw);
        }
        Vec3 end = origin.add(look.scale(maxDistance));

        BlockHitResult blockHit = level.clip(new ClipContext(origin, end, blockMode, fluidMode, player));
        boolean hitBlock = blockHit != null && blockHit.getType() == HitResult.Type.BLOCK;
        double blockDistSq = hitBlock ? origin.distanceToSqr(blockHit.getLocation()) : (maxDistance * maxDistance);
        double maxEntityDist = hitBlock ? Math.sqrt(blockDistSq) : maxDistance;
        Vec3 entityEnd = hitBlock ? blockHit.getLocation() : end;

        Entity hitEntity = null;
        double hitEntityDist = maxEntityDist;
        if (includeEntities) {
            // Tight AABB broadphase bounded to entityEnd (never scans entities behind a closer wall!)
            double pad = 1.0 + entityMargin;
            AABB searchBox = new AABB(
                    Math.min(origin.x, entityEnd.x) - pad,
                    Math.min(origin.y, entityEnd.y) - pad,
                    Math.min(origin.z, entityEnd.z) - pad,
                    Math.max(origin.x, entityEnd.x) + pad,
                    Math.max(origin.y, entityEnd.y) + pad,
                    Math.max(origin.z, entityEnd.z) + pad
            );
            Predicate<Entity> filter = onlyPickable ? PICKABLE_ENTITY_FILTER : ANY_ENTITY_FILTER;
            List<Entity> candidates = level.getEntities(player, searchBox, filter);

            // Fast zero-allocation primitive ray-AABB slab test matching ProjectileUtil pick-radius semantics
            double ox = origin.x;
            double oy = origin.y;
            double oz = origin.z;
            double dx = look.x;
            double dy = look.y;
            double dz = look.z;
            boolean explicitMargin = entityMargin > 0.0f;

            for (int i = 0, n = candidates.size(); i < n; i++) {
                Entity e = candidates.get(i);
                if (e == player) {
                    continue;
                }
                AABB bb = e.getBoundingBox();
                double inflate = explicitMargin ? entityMargin : e.getPickRadius();
                double t = intersectRayAabb(
                        ox, oy, oz, dx, dy, dz,
                        bb.minX - inflate, bb.minY - inflate, bb.minZ - inflate,
                        bb.maxX + inflate, bb.maxY + inflate, bb.maxZ + inflate,
                        hitEntityDist
                );
                if (t >= 0.0 && (t < hitEntityDist || (t == 0.0 && hitEntity == null))) {
                    hitEntityDist = t;
                    hitEntity = e;
                    if (t == 0.0) {
                        break;
                    }
                }
            }
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("maxDistance", maxDistance);
        out.addProperty("yaw", yaw);
        out.addProperty("pitch", pitch);
        out.add("origin", vecJson(origin));
        out.add("direction", vecJson(look));
        out.addProperty("blockMode", blockMode.name().toLowerCase(Locale.ROOT));
        out.addProperty("fluidMode", fluidMode.name().toLowerCase(Locale.ROOT));

        if (hitEntity != null) {
            Vec3 hitPos = hitEntityDist == 0.0
                    ? origin
                    : new Vec3(origin.x + look.x * hitEntityDist, origin.y + look.y * hitEntityDist, origin.z + look.z * hitEntityDist);
            out.addProperty("hitType", "ENTITY");
            out.addProperty("distance", hitEntityDist);
            out.add("position", vecJson(hitPos));
            out.add("face", JsonNull.INSTANCE);
            out.add("entity", describeEntity(hitEntity));
            if (hitBlock) {
                JsonObject behind = describeBlockHit(level, blockHit);
                behind.addProperty("distance", maxEntityDist);
                out.add("blockBehind", behind);
            }
            probeTickCache = new ProbeTickCache(
                    level, gameTime, playerId, origin.x, origin.y, origin.z,
                    yaw, pitch, maxDistance, blockMode, fluidMode, includeEntities, onlyPickable, entityMargin,
                    out.deepCopy()
            );
            return out;
        }

        if (hitBlock) {
            Vec3 hitPos = blockHit.getLocation();
            BlockPos pos = blockHit.getBlockPos();
            JsonObject blockInfo = describeBlockHit(level, blockHit);
            out.addProperty("hitType", "BLOCK");
            out.addProperty("distance", maxEntityDist);
            out.add("position", vecJson(hitPos));
            out.addProperty("face", blockHit.getDirection().getName());
            out.add("block", blockInfo);
            out.add("blockPos", posJson(pos));
            out.addProperty("blockId", JsonUtil.getString(blockInfo, "id", "unknown"));
            if (blockInfo.has("properties")) {
                out.add("properties", blockInfo.get("properties").deepCopy());
            }
            probeTickCache = new ProbeTickCache(
                    level, gameTime, playerId, origin.x, origin.y, origin.z,
                    yaw, pitch, maxDistance, blockMode, fluidMode, includeEntities, onlyPickable, entityMargin,
                    out.deepCopy()
            );
            return out;
        }

        out.addProperty("hitType", "MISS");
        out.addProperty("distance", maxDistance);
        out.add("position", vecJson(end));
        out.add("face", JsonNull.INSTANCE);
        probeTickCache = new ProbeTickCache(
                level, gameTime, playerId, origin.x, origin.y, origin.z,
                yaw, pitch, maxDistance, blockMode, fluidMode, includeEntities, onlyPickable, entityMargin,
                out.deepCopy()
        );
        return out;
    }

    // -------------------------------------------------------------------------
    // RPC: raycast.block_entity
    // -------------------------------------------------------------------------

    private JsonObject handleBlockEntity(JsonObject params) {
        String mode = JsonUtil.getString(params, "mode", "full");
        boolean includeSnbt = JsonUtil.getBool(params, "includeSnbt", false);
        boolean preferServer = JsonUtil.getBool(params, "preferServer", true);
        boolean onlyPath = JsonUtil.getBool(params, "onlyPath", false);
        int maxDepth = clampInt(JsonUtil.getInt(params, "maxDepth", DEFAULT_MAX_DEPTH), 1, 32);
        int maxEntries = clampInt(JsonUtil.getInt(params, "maxEntries", DEFAULT_MAX_NBT_ENTRIES), 16, 8192);
        String nbtPath = JsonUtil.getString(params, "nbtPath", JsonUtil.getString(params, "path", null));

        TargetContext target = resolveTargetContext(params, preferServer);
        if (target.error != null) {
            return target.error;
        }
        JsonObject result = inspectBlockEntity(
                target.pos, mode, nbtPath, includeSnbt, maxDepth, maxEntries, preferServer);
        if (onlyPath && nbtPath != null && !nbtPath.isBlank()) {
            result.remove("nbt");
        }
        return result;
    }

    private JsonObject inspectBlockEntity(
            BlockPos pos,
            String mode,
            String nbtPath,
            boolean includeSnbt,
            int maxDepth,
            int maxEntries,
            boolean preferServer
    ) {
        ServerHandle handle = captureServerHandle(preferServer);
        if (handle.error != null) {
            return handle.error;
        }
        String fallbackReason = null;

        if (handle.server != null && handle.dimension != null) {
            try {
                JsonObject serverResult = runOnServerThread(handle.server, () -> {
                    ServerLevel serverLevel = handle.server.getLevel(handle.dimension);
                    if (serverLevel == null) {
                        return null;
                    }
                    if (!serverLevel.isInWorldBounds(pos) || !serverLevel.isLoaded(pos)) {
                        JsonObject unloaded = JsonUtil.err("CHUNK_NOT_LOADED",
                                "Block position is out of bounds or unloaded on server: " + pos.toShortString());
                        unloaded.add("pos", posJson(pos));
                        return unloaded;
                    }
                    return dumpBlockEntityFromLevel(
                            serverLevel, pos, mode, nbtPath, includeSnbt, maxDepth, maxEntries,
                            "integrated_server", true, null);
                });
                if (serverResult != null) {
                    return serverResult;
                }
                fallbackReason = "server_level_unavailable";
            } catch (Exception e) {
                fallbackReason = "server_read_failed: " + shortMsg(e);
                LOG.debug("[oalgomind] Integrated server BE read failed at {}, falling back to client", pos, e);
            }
        } else if (handle.fallbackReason != null) {
            fallbackReason = handle.fallbackReason;
        }

        final String finalFallback = fallbackReason;
        return runOnClientThread(mc -> {
            ClientLevel clientLevel = mc.level;
            if (clientLevel == null) {
                return JsonUtil.err("NOT_IN_WORLD", "No active level");
            }
            if (!clientLevel.isInWorldBounds(pos) || !clientLevel.isLoaded(pos)) {
                JsonObject unloaded = JsonUtil.err("CHUNK_NOT_LOADED",
                        "Block position is out of bounds or unloaded: " + pos.toShortString());
                unloaded.add("pos", posJson(pos));
                return unloaded;
            }
            return dumpBlockEntityFromLevel(
                    clientLevel, pos, mode, nbtPath, includeSnbt, maxDepth, maxEntries,
                    "client_level", false, finalFallback);
        });
    }

    private JsonObject dumpBlockEntityFromLevel(
            Level level,
            BlockPos pos,
            String mode,
            String nbtPath,
            boolean includeSnbt,
            int maxDepth,
            int maxEntries,
            String source,
            boolean authoritative,
            String fallbackReason
    ) {
        BlockState state = level.getBlockState(pos);
        String blockId = blockId(state);
        BlockEntity be = level.getBlockEntity(pos);
        if (be == null) {
            JsonObject err = JsonUtil.err("NO_BLOCK_ENTITY", "No BlockEntity at " + pos.toShortString());
            err.addProperty("x", pos.getX());
            err.addProperty("y", pos.getY());
            err.addProperty("z", pos.getZ());
            err.addProperty("blockId", blockId);
            err.addProperty("source", source);
            err.addProperty("authoritative", authoritative);
            if (fallbackReason != null) {
                err.addProperty("fallbackReason", fallbackReason);
            }
            return err;
        }

        String normalizedMode = normalizeSaveMode(mode);
        CompoundTag tag;
        try {
            tag = switch (normalizedMode) {
                case "without_metadata" -> be.saveWithoutMetadata(level.registryAccess());
                case "custom" -> be.saveCustomOnly(level.registryAccess());
                default -> be.saveWithFullMetadata(level.registryAccess());
            };
        } catch (Throwable t) {
            JsonObject err = JsonUtil.err("NBT_SAVE_FAILED",
                    "Failed to serialize BlockEntity NBT: " + shortMsg(t));
            err.addProperty("x", pos.getX());
            err.addProperty("y", pos.getY());
            err.addProperty("z", pos.getZ());
            err.addProperty("blockId", blockId);
            err.addProperty("blockEntityClass", be.getClass().getName());
            err.addProperty("source", source);
            err.addProperty("authoritative", authoritative);
            return err;
        }

        int[] budget = { maxEntries };
        boolean[] truncated = { false };
        JsonElement nbtJson = tagToJson(tag, maxDepth, budget, truncated);

        JsonObject out = JsonUtil.ok();
        out.addProperty("x", pos.getX());
        out.addProperty("y", pos.getY());
        out.addProperty("z", pos.getZ());
        out.addProperty("blockId", blockId);
        out.add("blockProperties", extractBlockProperties(state));
        out.addProperty("blockEntityType", blockEntityTypeId(be.getType()));
        out.addProperty("blockEntityClass", be.getClass().getName());
        out.addProperty("mode", normalizedMode);
        out.addProperty("source", source);
        out.addProperty("authoritative", authoritative);
        if (fallbackReason != null) {
            out.addProperty("fallbackReason", fallbackReason);
        }
        out.addProperty("truncated", truncated[0]);
        out.add("nbt", nbtJson);
        if (includeSnbt && tag != null) {
            out.addProperty("snbt", tag.toString());
        }
        if (nbtPath != null && !nbtPath.isBlank()) {
            Tag queried = queryNbtPath(tag, nbtPath);
            out.addProperty("nbtPath", nbtPath);
            out.addProperty("found", queried != null);
            if (queried != null) {
                int[] qBudget = { maxEntries };
                boolean[] qTrunc = { false };
                out.addProperty("tagType", tagTypeName(queried));
                out.add("value", tagToJson(queried, maxDepth, qBudget, qTrunc));
                if (qTrunc[0]) {
                    out.addProperty("valueTruncated", true);
                }
            } else {
                out.add("value", JsonNull.INSTANCE);
            }
        }
        return out;
    }

    // -------------------------------------------------------------------------
    // RPC: raycast.capabilities (NeoForge 26.4 Transfer API)
    // -------------------------------------------------------------------------

    private JsonObject handleCapabilities(JsonObject params) {
        boolean preferServer = JsonUtil.getBool(params, "preferServer", true);
        boolean includeEmptySlots = JsonUtil.getBool(params, "includeEmptySlots", false);
        int maxSlots = clampInt(JsonUtil.getInt(params, "maxSlots", DEFAULT_MAX_SLOTS), 1, MAX_SLOTS_LIMIT);
        String faceParam = JsonUtil.getString(params, "face", null);

        Direction[] sides;
        if (faceParam != null && !faceParam.isBlank()) {
            String f = faceParam.trim().toLowerCase(Locale.ROOT);
            if (f.equals("null") || f.equals("none") || f.equals("center")) {
                sides = new Direction[] { null };
            } else {
                Direction d = Direction.byName(f);
                if (d == null) {
                    return JsonUtil.err("INVALID_FACE",
                            "Unknown face '" + faceParam + "'. Expected down/up/north/south/west/east/null.");
                }
                sides = new Direction[] { d };
            }
        } else {
            sides = ALL_SIDES;
        }

        TargetContext target = resolveTargetContext(params, preferServer);
        if (target.error != null) {
            return target.error;
        }
        BlockPos pos = target.pos;
        String fallbackReason = target.fallbackReason;

        if (target.server != null && target.dimension != null) {
            try {
                JsonObject serverResult = runOnServerThread(target.server, () -> {
                    ServerLevel serverLevel = target.server.getLevel(target.dimension);
                    if (serverLevel == null) {
                        return null;
                    }
                    if (!serverLevel.isInWorldBounds(pos) || !serverLevel.isLoaded(pos)) {
                        JsonObject unloaded = JsonUtil.err("CHUNK_NOT_LOADED",
                                "Block position is out of bounds or unloaded on server: " + pos.toShortString());
                        unloaded.add("pos", posJson(pos));
                        return unloaded;
                    }
                    return inspectCapabilitiesOnLevel(
                            serverLevel, pos, sides, maxSlots, includeEmptySlots,
                            "integrated_server", true, null);
                });
                if (serverResult != null) {
                    return serverResult;
                }
                fallbackReason = "server_level_unavailable";
            } catch (Exception e) {
                fallbackReason = "server_read_failed: " + shortMsg(e);
                LOG.debug("[oalgomind] Integrated server capability read failed at {}", pos, e);
            }
        }

        final String finalFallback = fallbackReason;
        return runOnClientThread(mc -> {
            ClientLevel clientLevel = mc.level;
            if (clientLevel == null) {
                return JsonUtil.err("NOT_IN_WORLD", "No active level");
            }
            if (!clientLevel.isInWorldBounds(pos) || !clientLevel.isLoaded(pos)) {
                JsonObject unloaded = JsonUtil.err("CHUNK_NOT_LOADED",
                        "Block position is out of bounds or unloaded: " + pos.toShortString());
                unloaded.add("pos", posJson(pos));
                return unloaded;
            }
            return inspectCapabilitiesOnLevel(
                    clientLevel, pos, sides, maxSlots, includeEmptySlots,
                    "client_level", false, finalFallback);
        });
    }

    private JsonObject inspectCapabilitiesOnLevel(
            Level level,
            BlockPos pos,
            Direction[] sides,
            int maxSlots,
            boolean includeEmptySlots,
            String source,
            boolean authoritative,
            String fallbackReason
    ) {
        BlockState state = level.getBlockState(pos);
        BlockEntity be = level.getBlockEntity(pos);

        JsonObject facesJson = new JsonObject();
        JsonArray itemFaces = new JsonArray();
        JsonArray fluidFaces = new JsonArray();
        JsonArray energyFaces = new JsonArray();

        for (Direction side : sides) {
            String sideKey = side == null ? "null" : side.getName();
            JsonObject faceObj = new JsonObject();
            JsonObject errors = new JsonObject();
            boolean hasAny = false;

            // Items: Capabilities.Item.BLOCK -> ResourceHandler<ItemResource>
            try {
                ResourceHandler<ItemResource> itemHandler =
                        level.getCapability(Capabilities.Item.BLOCK, pos, state, be, side);
                if (itemHandler != null) {
                    faceObj.add("item", readItemHandler(itemHandler, maxSlots, includeEmptySlots));
                    itemFaces.add(sideKey);
                    hasAny = true;
                }
            } catch (Throwable t) {
                errors.addProperty("item", shortMsg(t));
            }

            // Fluids: Capabilities.Fluid.BLOCK -> ResourceHandler<FluidResource>
            try {
                ResourceHandler<FluidResource> fluidHandler =
                        level.getCapability(Capabilities.Fluid.BLOCK, pos, state, be, side);
                if (fluidHandler != null) {
                    faceObj.add("fluid", readFluidHandler(fluidHandler, maxSlots, includeEmptySlots));
                    fluidFaces.add(sideKey);
                    hasAny = true;
                }
            } catch (Throwable t) {
                errors.addProperty("fluid", shortMsg(t));
            }

            // Energy: Capabilities.Energy.BLOCK -> EnergyHandler
            try {
                EnergyHandler energyHandler =
                        level.getCapability(Capabilities.Energy.BLOCK, pos, state, be, side);
                if (energyHandler != null) {
                    faceObj.add("energy", readEnergyHandler(energyHandler));
                    energyFaces.add(sideKey);
                    hasAny = true;
                }
            } catch (Throwable t) {
                errors.addProperty("energy", shortMsg(t));
            }

            faceObj.addProperty("hasAny", hasAny);
            if (!errors.isEmpty()) {
                faceObj.add("errors", errors);
            }
            facesJson.add(sideKey, faceObj);
        }

        JsonObject summary = new JsonObject();
        summary.addProperty("hasItem", !itemFaces.isEmpty());
        summary.addProperty("hasFluid", !fluidFaces.isEmpty());
        summary.addProperty("hasEnergy", !energyFaces.isEmpty());
        summary.add("itemFaces", itemFaces);
        summary.add("fluidFaces", fluidFaces);
        summary.add("energyFaces", energyFaces);

        JsonObject out = JsonUtil.ok();
        out.addProperty("x", pos.getX());
        out.addProperty("y", pos.getY());
        out.addProperty("z", pos.getZ());
        out.addProperty("blockId", blockId(state));
        out.addProperty("hasBlockEntity", be != null);
        if (be != null) {
            out.addProperty("blockEntityType", blockEntityTypeId(be.getType()));
        }
        out.addProperty("source", source);
        out.addProperty("authoritative", authoritative);
        if (fallbackReason != null) {
            out.addProperty("fallbackReason", fallbackReason);
        }
        out.add("summary", summary);
        out.add("faces", facesJson);
        return out;
    }

    private static JsonObject readItemHandler(
            ResourceHandler<ItemResource> handler,
            int maxSlots,
            boolean includeEmptySlots
    ) {
        int slotCount = Math.max(0, handler.size());
        int limit = Math.min(slotCount, maxSlots);
        long totalItems = 0L;
        int occupiedSlots = 0;
        JsonArray slots = new JsonArray();

        for (int i = 0; i < limit; i++) {
            ItemResource res = handler.getResource(i);
            long amount = handler.getAmountAsLong(i);
            long capacity = handler.getCapacityAsLong(i, res);
            boolean empty = res == null || res.isEmpty() || amount <= 0L;
            if (!empty) {
                occupiedSlots++;
                totalItems += amount;
            }
            if (!empty || includeEmptySlots) {
                JsonObject slot = new JsonObject();
                slot.addProperty("slot", i);
                if (res != null && !res.isEmpty() && res.getItem() != null) {
                    slot.addProperty("item", itemId(res.getItem()));
                    Component hover = res.getHoverName();
                    if (hover != null) {
                        slot.addProperty("name", hover.getString());
                    }
                } else {
                    slot.addProperty("item", "minecraft:air");
                }
                slot.addProperty("amount", amount);
                slot.addProperty("capacity", capacity);
                slot.addProperty("empty", empty);
                slots.add(slot);
            }
        }

        JsonObject obj = new JsonObject();
        obj.addProperty("handlerClass", handler.getClass().getName());
        obj.addProperty("slotCount", slotCount);
        obj.addProperty("inspectedSlots", limit);
        obj.addProperty("occupiedSlots", occupiedSlots);
        obj.addProperty("totalItems", totalItems);
        obj.addProperty("truncated", slotCount > maxSlots);
        obj.add("slots", slots);
        return obj;
    }

    private static JsonObject readFluidHandler(
            ResourceHandler<FluidResource> handler,
            int maxSlots,
            boolean includeEmptySlots
    ) {
        int tankCount = Math.max(0, handler.size());
        int limit = Math.min(tankCount, maxSlots);
        long totalAmount = 0L;
        long totalCapacity = 0L;
        int occupiedTanks = 0;
        JsonArray tanks = new JsonArray();

        for (int i = 0; i < limit; i++) {
            FluidResource res = handler.getResource(i);
            long amount = handler.getAmountAsLong(i);
            long capacity = handler.getCapacityAsLong(i, res);
            boolean empty = res == null || res.isEmpty() || amount <= 0L;
            totalCapacity += Math.max(0L, capacity);
            if (!empty) {
                occupiedTanks++;
                totalAmount += amount;
            }
            if (!empty || includeEmptySlots || tankCount <= 8) {
                JsonObject tank = new JsonObject();
                tank.addProperty("tank", i);
                if (res != null && !res.isEmpty() && res.getFluid() != null) {
                    tank.addProperty("fluid", fluidId(res.getFluid()));
                    Component hover = res.getHoverName();
                    if (hover != null) {
                        tank.addProperty("name", hover.getString());
                    }
                } else {
                    tank.addProperty("fluid", "minecraft:empty");
                }
                tank.addProperty("amountMb", amount);
                tank.addProperty("capacityMb", capacity);
                tank.addProperty("empty", empty);
                tanks.add(tank);
            }
        }

        JsonObject obj = new JsonObject();
        obj.addProperty("handlerClass", handler.getClass().getName());
        obj.addProperty("tankCount", tankCount);
        obj.addProperty("inspectedTanks", limit);
        obj.addProperty("occupiedTanks", occupiedTanks);
        obj.addProperty("totalAmountMb", totalAmount);
        obj.addProperty("totalCapacityMb", totalCapacity);
        obj.addProperty("truncated", tankCount > maxSlots);
        obj.add("tanks", tanks);
        return obj;
    }

    private static JsonObject readEnergyHandler(EnergyHandler handler) {
        long amount = handler.getAmountAsLong();
        long capacity = handler.getCapacityAsLong();
        double fillRatio = capacity > 0L ? (double) amount / (double) capacity : 0.0;
        JsonObject obj = new JsonObject();
        obj.addProperty("handlerClass", handler.getClass().getName());
        obj.addProperty("amount", amount);
        obj.addProperty("capacity", capacity);
        obj.addProperty("fillRatio", fillRatio);
        return obj;
    }

    // -------------------------------------------------------------------------
    // RPC: raycast.nbt_path + static pure-NBT query helper
    // -------------------------------------------------------------------------

    private JsonObject handleNbtPath(JsonObject params) {
        String path = JsonUtil.getString(params, "path", JsonUtil.getString(params, "nbtPath", null));
        if (path == null) {
            return JsonUtil.err("MISSING_PARAM", "Parameter 'path' (or 'nbtPath') is required");
        }
        String mode = JsonUtil.getString(params, "mode", "full");
        boolean preferServer = JsonUtil.getBool(params, "preferServer", true);
        int maxDepth = clampInt(JsonUtil.getInt(params, "maxDepth", DEFAULT_MAX_DEPTH), 1, 32);
        int maxEntries = clampInt(JsonUtil.getInt(params, "maxEntries", DEFAULT_MAX_NBT_ENTRIES), 16, 8192);

        TargetContext target = resolveTargetContext(params, preferServer);
        if (target.error != null) {
            return target.error;
        }
        JsonObject full = inspectBlockEntity(
                target.pos, mode, path, false, maxDepth, maxEntries, preferServer);
        if (!JsonUtil.getBool(full, "ok", false)) {
            return full;
        }
        full.remove("nbt");
        return full;
    }

    /**
     * Evaluates a dot/bracket NBT path against {@code root}. Pure NBT helper safe to call
     * from unit tests or {@code FactoryVerifier} without a live Minecraft client.
     *
     * <p>Supported forms:
     * <ul>
     *   <li>{@code ""} / {@code "."} / {@code "$"}: returns {@code root}</li>
     *   <li>{@code Items[0].id}: compound key {@code Items}, list index {@code 0}, key {@code id}</li>
     *   <li>{@code Energy.stored}: nested compound lookup</li>
     *   <li>{@code ["some.dotted:key"].value}: quoted key containing dots/colons/spaces</li>
     *   <li>{@code data[-1]}: negative index counts backwards from the end of a list/array</li>
     * </ul>
     *
     * @return matched {@link Tag}, or {@code null} if missing, out of bounds, type mismatch, or invalid syntax
     */
    public static Tag queryNbtPath(Tag root, String dotPath) {
        if (root == null || dotPath == null) {
            return null;
        }
        // Ultra-fast zero-allocation path for simple single-segment compound keys (no '.', '[', ']', '$', whitespace)
        if (root instanceof CompoundTag compound && isSimpleKey(dotPath)) {
            return compound.get(dotPath);
        }

        String p = dotPath.trim();
        if (p.isEmpty() || p.equals(".") || p.equals("$")) {
            return root;
        }
        if (p.startsWith("$.")) {
            p = p.substring(2);
        } else if (p.startsWith("$[")) {
            p = p.substring(1);
        } else if (p.startsWith(".")) {
            p = p.substring(1);
        }
        if (p.isEmpty()) {
            return root;
        }

        PathStep[] steps = getOrCompileNbtPath(p);
        if (steps == INVALID_NBT_PATH) {
            return null;
        }

        Tag current = root;
        for (int i = 0; i < steps.length; i++) {
            if (current == null) {
                return null;
            }
            PathStep step = steps[i];
            if (step.isIndex) {
                current = getByIndex(current, step.index);
            } else {
                if (current instanceof CompoundTag compound) {
                    current = compound.get(step.key);
                } else {
                    return null;
                }
            }
        }
        return current;
    }

    /**
     * Zero-allocation primitive ray-vs-AABB slab intersection helper used by tight broadphase
     * entity raycasting (unit-testable without Minecraft).
     *
     * @return entry distance {@code t in [0, maxDist]} ({@code 0.0} if origin is inside box),
     *         or {@code -1.0} if the ray misses or hits beyond {@code maxDist}.
     */
    public static double intersectRayAabb(
            double ox, double oy, double oz,
            double dx, double dy, double dz,
            double minX, double minY, double minZ,
            double maxX, double maxY, double maxZ,
            double maxDist
    ) {
        if (ox >= minX && ox <= maxX && oy >= minY && oy <= maxY && oz >= minZ && oz <= maxZ) {
            return 0.0;
        }
        double tMin = 0.0;
        double tMax = maxDist;

        if (Math.abs(dx) < 1e-12) {
            if (ox < minX || ox > maxX) {
                return -1.0;
            }
        } else {
            double invD = 1.0 / dx;
            double t1 = (minX - ox) * invD;
            double t2 = (maxX - ox) * invD;
            if (t1 > t2) {
                double tmp = t1;
                t1 = t2;
                t2 = tmp;
            }
            if (t1 > tMin) {
                tMin = t1;
            }
            if (t2 < tMax) {
                tMax = t2;
            }
            if (tMin > tMax) {
                return -1.0;
            }
        }

        if (Math.abs(dy) < 1e-12) {
            if (oy < minY || oy > maxY) {
                return -1.0;
            }
        } else {
            double invD = 1.0 / dy;
            double t1 = (minY - oy) * invD;
            double t2 = (maxY - oy) * invD;
            if (t1 > t2) {
                double tmp = t1;
                t1 = t2;
                t2 = tmp;
            }
            if (t1 > tMin) {
                tMin = t1;
            }
            if (t2 < tMax) {
                tMax = t2;
            }
            if (tMin > tMax) {
                return -1.0;
            }
        }

        if (Math.abs(dz) < 1e-12) {
            if (oz < minZ || oz > maxZ) {
                return -1.0;
            }
        } else {
            double invD = 1.0 / dz;
            double t1 = (minZ - oz) * invD;
            double t2 = (maxZ - oz) * invD;
            if (t1 > t2) {
                double tmp = t1;
                t1 = t2;
                t2 = tmp;
            }
            if (t1 > tMin) {
                tMin = t1;
            }
            if (t2 < tMax) {
                tMax = t2;
            }
            if (tMin > tMax) {
                return -1.0;
            }
        }

        return (tMin >= 0.0 && tMin <= maxDist) ? tMin : -1.0;
    }

    private static boolean isSimpleKey(String s) {
        int len = s.length();
        if (len == 0 || s.charAt(0) <= ' ' || s.charAt(len - 1) <= ' ') {
            return false;
        }
        for (int i = 0; i < len; i++) {
            char c = s.charAt(i);
            if (c == '.' || c == '[' || c == ']' || c == '$') {
                return false;
            }
        }
        return true;
    }

    private static PathStep[] getOrCompileNbtPath(String normalizedPath) {
        PathStep[] cached = NBT_PATH_CACHE.get(normalizedPath);
        if (cached != null) {
            return cached;
        }
        List<PathStep> parsed = parseNbtPath(normalizedPath);
        PathStep[] compiled = parsed == null ? INVALID_NBT_PATH : parsed.toArray(new PathStep[0]);
        if (NBT_PATH_CACHE.size() >= MAX_NBT_PATH_CACHE_ENTRIES) {
            NBT_PATH_CACHE.clear();
        }
        NBT_PATH_CACHE.putIfAbsent(normalizedPath, compiled);
        return compiled;
    }

    private static Tag getByIndex(Tag tag, int rawIndex) {
        int size;
        if (tag instanceof ListTag list) {
            size = list.size();
            int idx = rawIndex < 0 ? size + rawIndex : rawIndex;
            return (idx >= 0 && idx < size) ? list.get(idx) : null;
        }
        if (tag instanceof ByteArrayTag arr) {
            size = arr.size();
            int idx = rawIndex < 0 ? size + rawIndex : rawIndex;
            return (idx >= 0 && idx < size) ? arr.get(idx) : null;
        }
        if (tag instanceof IntArrayTag arr) {
            size = arr.size();
            int idx = rawIndex < 0 ? size + rawIndex : rawIndex;
            return (idx >= 0 && idx < size) ? arr.get(idx) : null;
        }
        if (tag instanceof LongArrayTag arr) {
            size = arr.size();
            int idx = rawIndex < 0 ? size + rawIndex : rawIndex;
            return (idx >= 0 && idx < size) ? arr.get(idx) : null;
        }
        return null;
    }

    private static List<PathStep> parseNbtPath(String path) {
        List<PathStep> steps = new ArrayList<>();
        int n = path.length();
        int i = 0;
        while (i < n) {
            char ch = path.charAt(i);
            if (ch == '.') {
                i++;
                if (i >= n) {
                    return null; // trailing dot
                }
                if (path.charAt(i) == '.') {
                    return null; // double dot
                }
                continue;
            }
            if (ch == '[') {
                i++;
                if (i >= n) {
                    return null;
                }
                char q = path.charAt(i);
                if (q == '"' || q == '\'') {
                    StringBuilder key = new StringBuilder();
                    i++;
                    boolean closed = false;
                    while (i < n) {
                        char c = path.charAt(i);
                        if (c == '\\' && i + 1 < n) {
                            key.append(path.charAt(i + 1));
                            i += 2;
                            continue;
                        }
                        if (c == q) {
                            i++;
                            closed = true;
                            break;
                        }
                        key.append(c);
                        i++;
                    }
                    if (!closed || i >= n || path.charAt(i) != ']') {
                        return null;
                    }
                    i++;
                    steps.add(PathStep.key(key.toString()));
                } else {
                    int start = i;
                    while (i < n && path.charAt(i) != ']') {
                        i++;
                    }
                    if (i >= n) {
                        return null;
                    }
                    String idxStr = path.substring(start, i).trim();
                    if (idxStr.isEmpty()) {
                        return null;
                    }
                    int idx;
                    try {
                        idx = Integer.parseInt(idxStr);
                    } catch (NumberFormatException e) {
                        return null;
                    }
                    i++;
                    steps.add(PathStep.index(idx));
                }
            } else {
                int start = i;
                while (i < n && path.charAt(i) != '.' && path.charAt(i) != '[') {
                    if (path.charAt(i) == ']') {
                        return null;
                    }
                    i++;
                }
                String key = path.substring(start, i);
                if (key.isEmpty()) {
                    return null;
                }
                steps.add(PathStep.key(key));
            }
        }
        return steps;
    }

    private static final class PathStep {
        final boolean isIndex;
        final String key;
        final int index;

        private PathStep(boolean isIndex, String key, int index) {
            this.isIndex = isIndex;
            this.key = key;
            this.index = index;
        }

        static PathStep key(String key) {
            return new PathStep(false, key, 0);
        }

        static PathStep index(int index) {
            return new PathStep(true, null, index);
        }
    }

    // -------------------------------------------------------------------------
    // NBT -> JSON conversion
    // -------------------------------------------------------------------------

    /**
     * Converts an NBT {@link Tag} into a bounded Gson {@link JsonElement}.
     */
    public static JsonElement tagToJson(Tag tag) {
        return tagToJson(tag, DEFAULT_MAX_DEPTH, new int[] { DEFAULT_MAX_NBT_ENTRIES }, new boolean[1]);
    }

    private static JsonElement tagToJson(Tag tag, int maxDepth, int[] budget, boolean[] truncated) {
        if (tag == null) {
            return JsonNull.INSTANCE;
        }
        return switch (tag) {
            case ByteTag b -> new JsonPrimitive(b.value());
            case ShortTag s -> new JsonPrimitive(s.value());
            case IntTag i -> new JsonPrimitive(i.value());
            case LongTag l -> new JsonPrimitive(l.value());
            case FloatTag f -> Float.isFinite(f.value())
                    ? new JsonPrimitive(f.value())
                    : new JsonPrimitive(Float.toString(f.value()));
            case DoubleTag d -> Double.isFinite(d.value())
                    ? new JsonPrimitive(d.value())
                    : new JsonPrimitive(Double.toString(d.value()));
            case StringTag s -> new JsonPrimitive(s.value());
            case ByteArrayTag arr -> {
                byte[] bytes = arr.getAsByteArray();
                JsonArray ja = new JsonArray();
                int limit = Math.min(bytes.length, Math.min(MAX_ARRAY_ELEMENTS, Math.max(0, budget[0])));
                for (int i = 0; i < limit; i++) {
                    ja.add(bytes[i]);
                    budget[0]--;
                }
                if (limit < bytes.length) {
                    truncated[0] = true;
                }
                yield ja;
            }
            case IntArrayTag arr -> {
                int[] ints = arr.getAsIntArray();
                JsonArray ja = new JsonArray();
                int limit = Math.min(ints.length, Math.min(MAX_ARRAY_ELEMENTS, Math.max(0, budget[0])));
                for (int i = 0; i < limit; i++) {
                    ja.add(ints[i]);
                    budget[0]--;
                }
                if (limit < ints.length) {
                    truncated[0] = true;
                }
                yield ja;
            }
            case LongArrayTag arr -> {
                long[] longs = arr.getAsLongArray();
                JsonArray ja = new JsonArray();
                int limit = Math.min(longs.length, Math.min(MAX_ARRAY_ELEMENTS, Math.max(0, budget[0])));
                for (int i = 0; i < limit; i++) {
                    ja.add(longs[i]);
                    budget[0]--;
                }
                if (limit < longs.length) {
                    truncated[0] = true;
                }
                yield ja;
            }
            case ListTag list -> {
                if (maxDepth <= 0 || budget[0] <= 0) {
                    truncated[0] = true;
                    yield new JsonPrimitive("<truncated list size=" + list.size() + ">");
                }
                JsonArray ja = new JsonArray();
                for (int i = 0; i < list.size(); i++) {
                    if (budget[0] <= 0) {
                        truncated[0] = true;
                        break;
                    }
                    budget[0]--;
                    ja.add(tagToJson(list.get(i), maxDepth - 1, budget, truncated));
                }
                yield ja;
            }
            case CompoundTag compound -> {
                if (maxDepth <= 0 || budget[0] <= 0) {
                    truncated[0] = true;
                    yield new JsonPrimitive("<truncated compound size=" + compound.size() + ">");
                }
                JsonObject obj = new JsonObject();
                for (String key : compound.keySet()) {
                    if (budget[0] <= 0) {
                        truncated[0] = true;
                        break;
                    }
                    budget[0]--;
                    obj.add(key, tagToJson(compound.get(key), maxDepth - 1, budget, truncated));
                }
                yield obj;
            }
            default -> new JsonPrimitive(tag.toString());
        };
    }

    private static String tagTypeName(Tag tag) {
        return switch (tag.getId()) {
            case Tag.TAG_END -> "end";
            case Tag.TAG_BYTE -> "byte";
            case Tag.TAG_SHORT -> "short";
            case Tag.TAG_INT -> "int";
            case Tag.TAG_LONG -> "long";
            case Tag.TAG_FLOAT -> "float";
            case Tag.TAG_DOUBLE -> "double";
            case Tag.TAG_BYTE_ARRAY -> "byte_array";
            case Tag.TAG_STRING -> "string";
            case Tag.TAG_LIST -> "list";
            case Tag.TAG_COMPOUND -> "compound";
            case Tag.TAG_INT_ARRAY -> "int_array";
            case Tag.TAG_LONG_ARRAY -> "long_array";
            default -> "unknown";
        };
    }

    // -------------------------------------------------------------------------
    // World / Hit / Entity serialization helpers
    // -------------------------------------------------------------------------

    private static BlockPos resolveTargetPos(ClientLevel level, LocalPlayer player, JsonObject params) {
        if (hasAll3(params, "x", "y", "z")) {
            return new BlockPos(
                    JsonUtil.getInt(params, "x", 0),
                    JsonUtil.getInt(params, "y", 0),
                    JsonUtil.getInt(params, "z", 0)
            );
        }
        double dist = clamp(JsonUtil.getDouble(params, "distance", DEFAULT_DISTANCE), MIN_DISTANCE, MAX_DISTANCE);
        ClipContext.Block blockMode = parseBlockMode(JsonUtil.getString(params, "blockMode", "outline"));
        ClipContext.Fluid fluidMode = parseFluidMode(params);
        Vec3 origin = player.getEyePosition();
        Vec3 look = player.getViewVector(1.0f);
        Vec3 end = origin.add(look.scale(dist));
        BlockHitResult hit = level.clip(new ClipContext(origin, end, blockMode, fluidMode, player));
        if (hit != null && hit.getType() == HitResult.Type.BLOCK) {
            return hit.getBlockPos();
        }
        return null;
    }

    private static JsonObject describeBlockHit(Level level, BlockHitResult hit) {
        BlockPos pos = hit.getBlockPos();
        BlockState state = level.getBlockState(pos);
        JsonObject obj = new JsonObject();
        obj.addProperty("x", pos.getX());
        obj.addProperty("y", pos.getY());
        obj.addProperty("z", pos.getZ());
        obj.addProperty("id", blockId(state));
        obj.add("properties", extractBlockProperties(state));
        obj.addProperty("stateString", state.toString());
        obj.addProperty("face", hit.getDirection().getName());
        obj.addProperty("inside", hit.isInside());
        obj.addProperty("worldBorderHit", hit.isWorldBorderHit());
        obj.addProperty("hasBlockEntity", state.hasBlockEntity());
        obj.addProperty("isAir", state.isAir());
        FluidState fs = state.getFluidState();
        if (fs != null && !fs.isEmpty()) {
            JsonObject fluid = new JsonObject();
            fluid.addProperty("id", fluidId(fs.getType()));
            fluid.addProperty("source", fs.isSource());
            obj.add("fluid", fluid);
        }
        return obj;
    }

    private static JsonObject describeEntity(Entity entity) {
        JsonObject obj = new JsonObject();
        obj.addProperty("id", entity.getId());
        obj.addProperty("uuid", entity.getUUID().toString());
        obj.addProperty("typeId", entityTypeId(entity.getType()));
        obj.addProperty("className", entity.getClass().getName());
        Component name = entity.getName();
        obj.addProperty("name", name != null ? name.getString() : "");
        Component customName = entity.getCustomName();
        if (customName != null) {
            obj.addProperty("customName", customName.getString());
        }
        Vec3 pos = entity.position();
        obj.addProperty("x", pos.x);
        obj.addProperty("y", pos.y);
        obj.addProperty("z", pos.z);
        Vec3 vel = entity.getDeltaMovement();
        obj.addProperty("vx", vel.x);
        obj.addProperty("vy", vel.y);
        obj.addProperty("vz", vel.z);
        obj.addProperty("yaw", entity.getYRot());
        obj.addProperty("pitch", entity.getXRot());
        obj.addProperty("alive", entity.isAlive());
        obj.addProperty("invisible", entity.isInvisible());
        obj.addProperty("pickable", entity.isPickable());
        AABB bb = entity.getBoundingBox();
        if (bb != null) {
            JsonObject box = new JsonObject();
            box.addProperty("minX", bb.minX);
            box.addProperty("minY", bb.minY);
            box.addProperty("minZ", bb.minZ);
            box.addProperty("maxX", bb.maxX);
            box.addProperty("maxY", bb.maxY);
            box.addProperty("maxZ", bb.maxZ);
            obj.add("boundingBox", box);
        }
        if (entity instanceof LivingEntity living) {
            obj.addProperty("hp", living.getHealth());
            obj.addProperty("maxHp", living.getMaxHealth());
            obj.addProperty("armor", living.getArmorValue());
            obj.add("mainHand", summarizeItem(living.getMainHandItem()));
            obj.add("offHand", summarizeItem(living.getOffhandItem()));
        } else if (entity instanceof ItemEntity itemEntity) {
            obj.add("item", summarizeItem(itemEntity.getItem()));
        }
        return obj;
    }

    private static JsonObject summarizeItem(ItemStack stack) {
        JsonObject o = new JsonObject();
        if (stack == null || stack.isEmpty()) {
            o.addProperty("empty", true);
            o.addProperty("item", "minecraft:air");
            o.addProperty("count", 0);
            return o;
        }
        o.addProperty("empty", false);
        o.addProperty("item", itemId(stack.getItem()));
        o.addProperty("count", stack.getCount());
        o.addProperty("maxStackSize", stack.getMaxStackSize());
        int maxDmg = stack.getMaxDamage();
        if (maxDmg > 0) {
            o.addProperty("damage", stack.getDamageValue());
            o.addProperty("maxDamage", maxDmg);
        }
        Component hover = stack.getHoverName();
        if (hover != null) {
            o.addProperty("name", hover.getString());
        }
        return o;
    }

    private static JsonObject extractBlockProperties(BlockState state) {
        JsonObject props = new JsonObject();
        for (Property<?> prop : state.getProperties()) {
            props.addProperty(prop.getName(), formatPropertyValue(state, prop));
        }
        return props;
    }

    private static <T extends Comparable<T>> String formatPropertyValue(BlockState state, Property<T> prop) {
        return prop.getName(state.getValue(prop));
    }

    private static String blockId(BlockState state) {
        if (state == null || state.getBlock() == null) {
            return "unknown";
        }
        Block block = state.getBlock();
        String cached = BLOCK_ID_CACHE.get(block);
        if (cached != null) {
            return cached;
        }
        String resolved = safeKey(BuiltInRegistries.BLOCK.getKey(block));
        BLOCK_ID_CACHE.putIfAbsent(block, resolved);
        return resolved;
    }

    private static String blockEntityTypeId(BlockEntityType<?> type) {
        if (type == null) {
            return "unknown";
        }
        String cached = BE_TYPE_ID_CACHE.get(type);
        if (cached != null) {
            return cached;
        }
        String resolved = safeKey(BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(type));
        BE_TYPE_ID_CACHE.putIfAbsent(type, resolved);
        return resolved;
    }

    private static String entityTypeId(EntityType<?> type) {
        if (type == null) {
            return "unknown";
        }
        String cached = ENTITY_TYPE_ID_CACHE.get(type);
        if (cached != null) {
            return cached;
        }
        String resolved = safeKey(BuiltInRegistries.ENTITY_TYPE.getKey(type));
        ENTITY_TYPE_ID_CACHE.putIfAbsent(type, resolved);
        return resolved;
    }

    private static String itemId(Item item) {
        if (item == null) {
            return "unknown";
        }
        String cached = ITEM_ID_CACHE.get(item);
        if (cached != null) {
            return cached;
        }
        String resolved = safeKey(BuiltInRegistries.ITEM.getKey(item));
        ITEM_ID_CACHE.putIfAbsent(item, resolved);
        return resolved;
    }

    private static String fluidId(Fluid fluid) {
        if (fluid == null) {
            return "unknown";
        }
        String cached = FLUID_ID_CACHE.get(fluid);
        if (cached != null) {
            return cached;
        }
        String resolved = safeKey(BuiltInRegistries.FLUID.getKey(fluid));
        FLUID_ID_CACHE.putIfAbsent(fluid, resolved);
        return resolved;
    }

    private static final class ProbeTickCache {
        final WeakReference<ClientLevel> levelRef;
        final long gameTime;
        final int playerId;
        final double ox, oy, oz;
        final float yaw, pitch;
        final double maxDistance;
        final ClipContext.Block blockMode;
        final ClipContext.Fluid fluidMode;
        final boolean includeEntities;
        final boolean onlyPickable;
        final float entityMargin;
        final JsonObject result;

        ProbeTickCache(
                ClientLevel level, long gameTime, int playerId,
                double ox, double oy, double oz, float yaw, float pitch,
                double maxDistance, ClipContext.Block blockMode, ClipContext.Fluid fluidMode,
                boolean includeEntities, boolean onlyPickable, float entityMargin,
                JsonObject result
        ) {
            this.levelRef = new WeakReference<>(level);
            this.gameTime = gameTime;
            this.playerId = playerId;
            this.ox = ox;
            this.oy = oy;
            this.oz = oz;
            this.yaw = yaw;
            this.pitch = pitch;
            this.maxDistance = maxDistance;
            this.blockMode = blockMode;
            this.fluidMode = fluidMode;
            this.includeEntities = includeEntities;
            this.onlyPickable = onlyPickable;
            this.entityMargin = entityMargin;
            this.result = result;
        }

        boolean matches(
                ClientLevel level, long tick, int pid,
                double x, double y, double z, float yRot, float xRot,
                double maxDist, ClipContext.Block bMode, ClipContext.Fluid fMode,
                boolean incEnt, boolean pickable, float margin
        ) {
            return levelRef.get() == level
                    && gameTime == tick
                    && playerId == pid
                    && Double.compare(ox, x) == 0
                    && Double.compare(oy, y) == 0
                    && Double.compare(oz, z) == 0
                    && Float.compare(yaw, yRot) == 0
                    && Float.compare(pitch, xRot) == 0
                    && Double.compare(maxDistance, maxDist) == 0
                    && blockMode == bMode
                    && fluidMode == fMode
                    && includeEntities == incEnt
                    && onlyPickable == pickable
                    && Float.compare(entityMargin, margin) == 0;
        }
    }

    private static String safeKey(Identifier id) {
        return id != null ? id.toString() : "unknown";
    }

    private static JsonObject vecJson(Vec3 v) {
        JsonObject o = new JsonObject();
        o.addProperty("x", v.x);
        o.addProperty("y", v.y);
        o.addProperty("z", v.z);
        return o;
    }

    private static JsonObject posJson(BlockPos pos) {
        JsonObject o = new JsonObject();
        o.addProperty("x", pos.getX());
        o.addProperty("y", pos.getY());
        o.addProperty("z", pos.getZ());
        return o;
    }

    // -------------------------------------------------------------------------
    // Threading & parameter parsing helpers
    // -------------------------------------------------------------------------

    @FunctionalInterface
    private interface ClientAction {
        JsonObject run(Minecraft mc) throws Exception;
    }

    private static JsonObject runOnClientThread(ClientAction action) {
        Minecraft mc;
        try {
            mc = Minecraft.getInstance();
        } catch (Throwable t) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client instance unavailable: " + shortMsg(t));
        }
        if (mc == null) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client instance is null");
        }
        if (mc.isSameThread()) {
            try {
                return action.run(mc);
            } catch (Throwable t) {
                return JsonUtil.err("RAYCAST_ERROR", shortMsg(t));
            }
        }
        CompletableFuture<JsonObject> future = mc.submit(() -> {
            try {
                return action.run(mc);
            } catch (Throwable t) {
                return JsonUtil.err("RAYCAST_ERROR", shortMsg(t));
            }
        });
        try {
            return future.get(CLIENT_TIMEOUT_MS, TimeUnit.MILLISECONDS);
        } catch (Exception e) {
            return JsonUtil.err("CLIENT_THREAD_TIMEOUT", "Failed executing on MC client thread: " + shortMsg(e));
        }
    }

    private static JsonObject runOnServerThread(IntegratedServer server, Callable<JsonObject> action)
            throws Exception {
        if (server.isSameThread()) {
            return action.call();
        }
        CompletableFuture<JsonObject> future = server.submit(() -> {
            try {
                return action.call();
            } catch (Exception e) {
                throw new RuntimeException(e);
            }
        });
        return future.get(SERVER_TIMEOUT_MS, TimeUnit.MILLISECONDS);
    }

    private static ClipContext.Block parseBlockMode(String raw) {
        if (raw == null) {
            return ClipContext.Block.OUTLINE;
        }
        return switch (raw.trim().toLowerCase(Locale.ROOT)) {
            case "collider", "collision" -> ClipContext.Block.COLLIDER;
            case "visual" -> ClipContext.Block.VISUAL;
            default -> ClipContext.Block.OUTLINE;
        };
    }

    private static ClipContext.Fluid parseFluidMode(JsonObject params) {
        String mode = JsonUtil.getString(params, "fluidMode", null);
        if (mode != null && !mode.isBlank()) {
            return switch (mode.trim().toLowerCase(Locale.ROOT)) {
                case "any", "all" -> ClipContext.Fluid.ANY;
                case "source", "source_only" -> ClipContext.Fluid.SOURCE_ONLY;
                case "water" -> ClipContext.Fluid.WATER;
                default -> ClipContext.Fluid.NONE;
            };
        }
        return JsonUtil.getBool(params, "includeFluids", false)
                ? ClipContext.Fluid.ANY
                : ClipContext.Fluid.NONE;
    }

    private static String normalizeSaveMode(String mode) {
        if (mode == null) {
            return "full";
        }
        return switch (mode.trim().toLowerCase(Locale.ROOT)) {
            case "without_metadata", "without_meta", "nometa" -> "without_metadata";
            case "custom", "custom_only" -> "custom";
            default -> "full";
        };
    }

    private record ServerHandle(IntegratedServer server, ResourceKey<Level> dimension,
                                String fallbackReason, JsonObject error) { }

    private record TargetContext(BlockPos pos, IntegratedServer server, ResourceKey<Level> dimension,
                                 String fallbackReason, JsonObject error) { }

    private static ServerHandle captureServerHandle(boolean preferServer) {
        ServerHandle[] holder = new ServerHandle[1];
        JsonObject err = runOnClientThread(mc -> {
            ClientLevel clientLevel = mc.level;
            if (clientLevel == null) {
                return JsonUtil.err("NOT_IN_WORLD", "No active level");
            }
            ResourceKey<Level> dim = clientLevel.dimension();
            IntegratedServer server = null;
            String fallback = null;
            if (preferServer && mc.hasSingleplayerServer()) {
                IntegratedServer sp = mc.getSingleplayerServer();
                if (sp != null && sp.isRunning()) {
                    server = sp;
                } else {
                    fallback = "integrated_server_not_running";
                }
            }
            holder[0] = new ServerHandle(server, dim, fallback, null);
            return JsonUtil.ok();
        });
        if (!JsonUtil.getBool(err, "ok", false)) {
            return new ServerHandle(null, null, null, err);
        }
        return holder[0] != null
                ? holder[0]
                : new ServerHandle(null, null, null, JsonUtil.err("NO_CLIENT", "Failed reading client state"));
    }

    private static TargetContext resolveTargetContext(JsonObject params, boolean preferServer) {
        TargetContext[] holder = new TargetContext[1];
        JsonObject err = runOnClientThread(mc -> {
            ClientLevel clientLevel = mc.level;
            LocalPlayer player = mc.player;
            if (clientLevel == null || player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "No active level or player");
            }
            BlockPos pos = resolveTargetPos(clientLevel, player, params);
            if (pos == null) {
                return JsonUtil.err("NO_BLOCK_TARGET", "No (x,y,z) provided and raycast hit no block");
            }
            ResourceKey<Level> dim = clientLevel.dimension();
            IntegratedServer server = null;
            String fallback = null;
            if (preferServer && mc.hasSingleplayerServer()) {
                IntegratedServer sp = mc.getSingleplayerServer();
                if (sp != null && sp.isRunning()) {
                    server = sp;
                } else {
                    fallback = "integrated_server_not_running";
                }
            }
            holder[0] = new TargetContext(pos, server, dim, fallback, null);
            return JsonUtil.ok();
        });
        if (!JsonUtil.getBool(err, "ok", false)) {
            return new TargetContext(null, null, null, null, err);
        }
        return holder[0] != null
                ? holder[0]
                : new TargetContext(null, null, null, null, JsonUtil.err("NO_CLIENT", "Failed reading client state"));
    }

    private static boolean hasNumber(JsonObject obj, String key) {
        return obj != null
                && obj.has(key)
                && !obj.get(key).isJsonNull()
                && obj.get(key).isJsonPrimitive()
                && obj.get(key).getAsJsonPrimitive().isNumber();
    }

    private static boolean hasAll3(JsonObject obj, String k1, String k2, String k3) {
        return obj != null && hasNumber(obj, k1) && hasNumber(obj, k2) && hasNumber(obj, k3);
    }

    private static double clamp(double value, double min, double max) {
        if (Double.isNaN(value)) {
            return min;
        }
        return Math.max(min, Math.min(max, value));
    }

    private static int clampInt(int value, int min, int max) {
        return Math.max(min, Math.min(max, value));
    }

    private static String shortMsg(Throwable t) {
        if (t == null) {
            return "unknown error";
        }
        String m = t.getMessage();
        return (m != null && !m.isBlank()) ? (t.getClass().getSimpleName() + ": " + m) : t.getClass().getSimpleName();
    }
}
