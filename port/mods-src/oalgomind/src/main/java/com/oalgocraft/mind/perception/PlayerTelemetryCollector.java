package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.renderpearl.api.device.DeviceInfo;
import com.mojang.renderpearl.api.device.GpuDevice;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.RpcHandler;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.reflect.Method;
import java.net.SocketAddress;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.Callable;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.client.multiplayer.PlayerInfo;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.network.Connection;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.NonNullList;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponentType;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.TickRateManager;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.player.Abilities;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.food.FoodData;
import net.minecraft.world.food.FoodProperties;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.CustomData;
import net.minecraft.world.item.enchantment.Enchantment;
import net.minecraft.world.item.enchantment.ItemEnchantments;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Comprehensive player vitals, inventory, world environment, mod-integration, and JVM/GPU
 * performance telemetry collector for Minecraft 26.4 (NeoForge 26.4.0.32-beta).
 *
 * <p>Registers RPCs:
 * <ul>
 *   <li>{@code player.vitals} - Position, motion, posture/states, vitals, XP, attack cooldown,
 *       active mob effects, and optional Nourished/Tough As Nails soft probes.</li>
 *   <li>{@code player.inventory} - Full hotbar (0-8), main (9-35), armor, offhand, selected item,
 *       and optional Curios slots with enchantments and custom-data summaries.</li>
 *   <li>{@code state.snapshot} - Unified compact snapshot of player, world, UI, perf, threats,
 *       tasks, and recent alerts for LLM/Console ticks.</li>
 *   <li>{@code perf.stats} - FPS, frame time, RenderPearl GPU info/utilization, JVM heap,
 *       integrated server TPS/MSPT, active screen, and active task count.</li>
 * </ul>
 *
 * <p>All {@link Minecraft} and optional mod references are isolated in lazy inner classes so
 * constructing this service on a dedicated server or in pure JVM unit tests never triggers client
 * classloading or optional mod linkage errors.
 */
public final class PlayerTelemetryCollector {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.telemetry");

    private static final int HOTBAR_SIZE = 9;
    private static final int MAIN_INV_END = 36;
    private static final int MAX_CUSTOM_DATA_KEYS = 16;
    private static final int MAX_CUSTOM_DATA_SNIPPET = 256;
    private static final int MAX_COMPONENT_HINTS = 12;
    private static final long MAIN_THREAD_TIMEOUT_MS = 5000L;
    private static final Set<String> ALERT_TOPICS = Set.of(
            "error", "errors", "survival", "toast", "chat", "audio", "log", "task"
    );

    public PlayerTelemetryCollector() {
        register();
    }

    /**
     * Returns an existing registered collector or creates and registers a new one.
     */
    public static PlayerTelemetryCollector install() {
        MindContext ctx = MindContext.get();
        return ctx.findService(PlayerTelemetryCollector.class)
                .orElseGet(PlayerTelemetryCollector::new);
    }

    /**
     * Registers this collector service and its telemetry RPC endpoints into {@link MindContext}.
     */
    public void register() {
        MindContext ctx = MindContext.get();
        ctx.registerService(PlayerTelemetryCollector.class, this);
        ctx.registerRpc("player.vitals", this::handleVitals);
        ctx.registerRpc("player.inventory", this::handleInventory);
        ctx.registerRpc("state.snapshot", this::handleStateSnapshot);
        ctx.registerRpc("perf.stats", this::handlePerfStats);
    }

    public JsonObject handleVitals(JsonObject params) {
        boolean includeModProbes = JsonUtil.getBool(params, "includeModProbes", true);
        return runOnMainThread(() -> ClientCollector.collectVitalsResponse(includeModProbes));
    }

    public JsonObject handleInventory(JsonObject params) {
        boolean includeEmpty = JsonUtil.getBool(params, "includeEmpty", true);
        boolean includeCurios = JsonUtil.getBool(params, "includeCurios", true);
        return runOnMainThread(() -> ClientCollector.collectInventoryResponse(includeEmpty, includeCurios));
    }

    public JsonObject handleStateSnapshot(JsonObject params) {
        boolean includeInventory = JsonUtil.getBool(params, "includeInventory", false);
        boolean includeModProbes = JsonUtil.getBool(params, "includeModProbes", true);
        boolean includeThreats = JsonUtil.getBool(params, "includeThreats", true);
        boolean includeAlerts = JsonUtil.getBool(params, "includeAlerts", true);
        boolean includeTasks = JsonUtil.getBool(params, "includeTasks", true);
        boolean includeUi = JsonUtil.getBool(params, "includeUi", true);
        boolean includeHazard = JsonUtil.getBool(params, "includeHazard", false);
        int maxThreats = clamp(JsonUtil.getInt(params, "maxThreats", 8), 1, 64);
        int maxAlerts = clamp(JsonUtil.getInt(params, "maxAlerts", 12), 1, 100);

        JsonObject snapshot = runOnMainThread(() -> ClientCollector.collectStateSnapshot(
                includeInventory, includeModProbes, includeUi
        ));

        MindContext ctx = MindContext.get();
        boolean inWorld = JsonUtil.getBool(snapshot, "inWorld", false);

        if (includeTasks) {
            JsonObject tasks = queryTasksSummary(ctx);
            snapshot.add("tasks", tasks);
            if (snapshot.has("perf") && snapshot.get("perf").isJsonObject()) {
                snapshot.getAsJsonObject("perf").addProperty(
                        "activeTasks", JsonUtil.getInt(tasks, "activeCount", 0));
            }
        }

        if (includeThreats && inWorld) {
            snapshot.add("threats", queryThreats(ctx, maxThreats));
        } else if (includeThreats) {
            snapshot.add("threats", new JsonArray());
        }

        if (includeHazard && inWorld) {
            JsonObject hazards = invokeOptionalRpc(ctx, "hazard.scan", new JsonObject());
            if (hazards != null) {
                snapshot.add("hazards", hazards);
            }
        }

        if (includeAlerts) {
            snapshot.add("alerts", queryRecentAlerts(ctx, maxAlerts));
        }

        JsonObject errStats = invokeOptionalRpc(ctx, "errors.stats", new JsonObject());
        if (errStats != null) {
            JsonObject compactErr = new JsonObject();
            compactErr.addProperty("totalCaught", JsonUtil.getLong(errStats, "totalCaught",
                    JsonUtil.getLong(errStats, "total", 0L)));
            compactErr.addProperty("unique", JsonUtil.getInt(errStats, "unique",
                    JsonUtil.getInt(errStats, "uniqueCount", 0)));
            snapshot.add("errors", compactErr);
        }

        if (includeUi && JsonUtil.getBool(snapshot.getAsJsonObject("ui"), "open", false)) {
            JsonObject uiSummary = invokeOptionalRpc(ctx, "ui.summary", new JsonObject());
            if (uiSummary != null && uiSummary.has("summary")) {
                snapshot.getAsJsonObject("ui").add("summary", uiSummary.get("summary"));
            }
        }

        return snapshot;
    }

    public JsonObject handlePerfStats(JsonObject params) {
        JsonObject perf = runOnMainThread(ClientCollector::collectPerfResponse);
        MindContext ctx = MindContext.get();
        JsonObject tasks = queryTasksSummary(ctx);
        perf.addProperty("activeTasks", JsonUtil.getInt(tasks, "activeCount", 0));
        perf.addProperty("rpcMethodCount", ctx.listRpcMethods().size());
        return perf;
    }

    /**
     * Collects pure JVM memory and threading metrics without touching Minecraft classes.
     */
    public static JsonObject collectJvmPerf() {
        Runtime rt = Runtime.getRuntime();
        long totalBytes = rt.totalMemory();
        long freeBytes = rt.freeMemory();
        long maxBytes = rt.maxMemory();
        long usedBytes = Math.max(0L, totalBytes - freeBytes);
        double usedMb = usedBytes / (1024.0 * 1024.0);
        double freeMb = freeBytes / (1024.0 * 1024.0);
        double totalMb = totalBytes / (1024.0 * 1024.0);
        double maxMb = maxBytes / (1024.0 * 1024.0);
        double usagePct = maxMb > 0.0 ? (usedMb / maxMb) * 100.0 : 0.0;

        JsonObject o = new JsonObject();
        o.addProperty("heapUsedMb", round(usedMb, 2));
        o.addProperty("heapFreeMb", round(freeMb, 2));
        o.addProperty("heapTotalMb", round(totalMb, 2));
        o.addProperty("heapMaxMb", round(maxMb, 2));
        o.addProperty("heapUsagePct", round(usagePct, 2));
        o.addProperty("availableProcessors", rt.availableProcessors());
        o.addProperty("threadCount", Thread.activeCount());
        return o;
    }

    /**
     * Computes effective server TPS clamped to {@code targetTps}.
     */
    public static double computeTps(double mspt, double targetTps) {
        double safeTarget = (Double.isFinite(targetTps) && targetTps > 0.0) ? targetTps : 20.0;
        if (!Double.isFinite(mspt) || mspt <= 0.0001) {
            return round(safeTarget, 2);
        }
        return round(Math.min(safeTarget, 1000.0 / mspt), 2);
    }

    /**
     * Formats coordinates compactly as {@code "x,y,z"} with 1 decimal place for console/status display.
     */
    public static String formatCoords(double x, double y, double z) {
        return String.format(Locale.ROOT, "%.1f,%.1f,%.1f",
                Double.isFinite(x) ? x : 0.0,
                Double.isFinite(y) ? y : 0.0,
                Double.isFinite(z) ? z : 0.0);
    }

    public static double round(double value, int decimals) {
        if (!Double.isFinite(value)) {
            return 0.0;
        }
        double scale = Math.pow(10.0, Math.max(0, decimals));
        return Math.rint(value * scale) / scale;
    }

    public static String truncate(String s, int maxLen) {
        if (s == null) {
            return "";
        }
        if (maxLen <= 0 || s.length() <= maxLen) {
            return s;
        }
        return s.substring(0, Math.max(0, maxLen - 3)) + "...";
    }

    private static int clamp(int value, int min, int max) {
        return Math.max(min, Math.min(max, value));
    }

    private static JsonObject runOnMainThread(Callable<JsonObject> task) {
        MindContext ctx = MindContext.get();
        Optional<MindMainThreadExecutor> execOpt = ctx.findService(MindMainThreadExecutor.class);
        if (execOpt.isPresent()) {
            MindMainThreadExecutor exec = execOpt.get();
            if (!exec.isShutdown()) {
                try {
                    JsonObject res = exec.call(task, MAIN_THREAD_TIMEOUT_MS);
                    return res != null ? res : JsonUtil.err("Telemetry call returned null");
                } catch (Exception e) {
                    LOG.debug("[telemetry] Main-thread call failed: {}", e.toString());
                    return JsonUtil.err("MAIN_THREAD_ERROR",
                            e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName());
                }
            }
        }
        try {
            JsonObject res = task.call();
            return res != null ? res : JsonUtil.err("Telemetry call returned null");
        } catch (LinkageError | Exception e) {
            LOG.debug("[telemetry] Direct telemetry call failed: {}", e.toString());
            return JsonUtil.err("TELEMETRY_ERROR",
                    e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName());
        }
    }

    private static JsonObject invokeOptionalRpc(MindContext ctx, String method, JsonObject params) {
        Optional<RpcHandler> handler = ctx.getRpc(method);
        if (handler.isEmpty()) {
            return null;
        }
        try {
            return handler.get().handle(params != null ? params : new JsonObject());
        } catch (Exception e) {
            LOG.debug("[telemetry] Optional RPC '{}' failed: {}", method, e.toString());
            return null;
        }
    }

    private static JsonObject queryTasksSummary(MindContext ctx) {
        JsonObject out = new JsonObject();
        JsonObject params = new JsonObject();
        params.addProperty("includeDone", false);
        JsonObject res = invokeOptionalRpc(ctx, "task.list", params);
        JsonArray items = new JsonArray();
        int activeCount = 0;
        if (res != null && res.has("tasks") && res.get("tasks").isJsonArray()) {
            for (JsonElement el : res.getAsJsonArray("tasks")) {
                if (!el.isJsonObject()) {
                    continue;
                }
                JsonObject t = el.getAsJsonObject();
                String status = JsonUtil.getString(t, "status", "");
                if ("PENDING".equalsIgnoreCase(status) || "RUNNING".equalsIgnoreCase(status)) {
                    activeCount++;
                    if (items.size() < 12) {
                        JsonObject compact = new JsonObject();
                        compact.addProperty("id", JsonUtil.getString(t, "id", ""));
                        compact.addProperty("type", JsonUtil.getString(t, "type", ""));
                        compact.addProperty("status", status);
                        compact.addProperty("progress", round(JsonUtil.getDouble(t, "progress", 0.0), 3));
                        items.add(compact);
                    }
                }
            }
            if (res.has("activeCount")) {
                activeCount = JsonUtil.getInt(res, "activeCount", activeCount);
            }
        }
        out.addProperty("activeCount", activeCount);
        out.add("items", items);
        return out;
    }

    private static JsonArray queryThreats(MindContext ctx, int maxThreats) {
        JsonArray out = new JsonArray();
        JsonObject params = new JsonObject();
        params.addProperty("maxResults", maxThreats);
        JsonObject res = invokeOptionalRpc(ctx, "entity.threats", params);
        if (res == null) {
            return out;
        }
        JsonArray source = null;
        if (res.has("threats") && res.get("threats").isJsonArray()) {
            source = res.getAsJsonArray("threats");
        } else if (res.has("entities") && res.get("entities").isJsonArray()) {
            source = res.getAsJsonArray("entities");
        }
        if (source == null) {
            return out;
        }
        for (int i = 0; i < source.size() && out.size() < maxThreats; i++) {
            JsonElement el = source.get(i);
            if (el.isJsonObject()) {
                out.add(el.getAsJsonObject().deepCopy());
            }
        }
        return out;
    }

    private static JsonArray queryRecentAlerts(MindContext ctx, int maxAlerts) {
        JsonArray out = new JsonArray();
        JsonObject params = new JsonObject();
        params.addProperty("since", 0L);
        params.addProperty("limit", Math.min(200, maxAlerts * 4));
        JsonObject res = invokeOptionalRpc(ctx, "events.recent", params);
        if (res == null || !res.has("events") || !res.get("events").isJsonArray()) {
            return out;
        }
        JsonArray events = res.getAsJsonArray("events");
        List<JsonObject> prioritized = new ArrayList<>();
        List<JsonObject> secondary = new ArrayList<>();
        for (int i = events.size() - 1; i >= 0; i--) {
            JsonElement el = events.get(i);
            if (!el.isJsonObject()) {
                continue;
            }
            JsonObject ev = el.getAsJsonObject();
            String topic = JsonUtil.getString(ev, "topic", "").toLowerCase(Locale.ROOT);
            String sev = JsonUtil.getString(ev, "severity", "INFO").toUpperCase(Locale.ROOT);
            boolean highSev = "WARN".equals(sev) || "WARNING".equals(sev)
                    || "ERROR".equals(sev) || "FATAL".equals(sev);
            if (highSev || "error".equals(topic) || "errors".equals(topic) || "survival".equals(topic)) {
                prioritized.add(ev);
            } else if (ALERT_TOPICS.contains(topic)) {
                secondary.add(ev);
            }
            if (prioritized.size() >= maxAlerts) {
                break;
            }
        }
        for (JsonObject ev : prioritized) {
            if (out.size() >= maxAlerts) {
                break;
            }
            out.add(ev.deepCopy());
        }
        for (JsonObject ev : secondary) {
            if (out.size() >= maxAlerts) {
                break;
            }
            out.add(ev.deepCopy());
        }
        return out;
    }

    /**
     * Lazy client-side collector isolating all MC 26.4 client &amp; RenderPearl imports.
     */
    private static final class ClientCollector {
        private ClientCollector() {
        }

        private static Minecraft safeMinecraft() {
            try {
                return Minecraft.getInstance();
            } catch (LinkageError | RuntimeException e) {
                return null;
            }
        }

        static JsonObject collectVitalsResponse(boolean includeModProbes) {
            Minecraft mc = safeMinecraft();
            if (mc == null || mc.player == null || mc.level == null) {
                JsonObject o = JsonUtil.err("NOT_IN_WORLD", "Player not in world");
                o.addProperty("inWorld", false);
                return o;
            }
            JsonObject o = collectPlayerVitals(mc, mc.player, mc.level, includeModProbes);
            o.addProperty("ok", true);
            o.addProperty("inWorld", true);
            o.addProperty("ts", System.currentTimeMillis());
            return o;
        }

        static JsonObject collectInventoryResponse(boolean includeEmpty, boolean includeCurios) {
            Minecraft mc = safeMinecraft();
            if (mc == null || mc.player == null) {
                JsonObject o = JsonUtil.err("NOT_IN_WORLD", "Player not in world");
                o.addProperty("inWorld", false);
                return o;
            }
            JsonObject o = collectPlayerInventory(mc.player, includeEmpty, includeCurios);
            o.addProperty("ok", true);
            o.addProperty("inWorld", true);
            o.addProperty("ts", System.currentTimeMillis());
            return o;
        }

        static JsonObject collectPerfResponse() {
            Minecraft mc = safeMinecraft();
            JsonObject o = collectPerfInternal(mc);
            o.addProperty("ok", true);
            o.addProperty("ts", System.currentTimeMillis());
            return o;
        }

        static JsonObject collectStateSnapshot(
                boolean includeInventory,
                boolean includeModProbes,
                boolean includeUi
        ) {
            Minecraft mc = safeMinecraft();
            JsonObject snap = JsonUtil.ok();
            snap.addProperty("ts", System.currentTimeMillis());

            boolean inWorld = mc != null && mc.player != null && mc.level != null;
            snap.addProperty("inWorld", inWorld);

            if (inWorld) {
                snap.add("player", collectPlayerVitals(mc, mc.player, mc.level, includeModProbes));
                snap.add("inventory", includeInventory
                        ? collectPlayerInventory(mc.player, true, includeModProbes)
                        : collectCompactInventory(mc.player));
                snap.add("world", collectWorldInfo(mc, mc.player, mc.level));
            }
            if (includeUi) {
                snap.add("ui", collectUiInfo(mc));
            }
            snap.add("perf", collectPerfInternal(mc));
            return snap;
        }

        private static JsonObject collectPlayerVitals(
                Minecraft mc,
                LocalPlayer player,
                ClientLevel level,
                boolean includeModProbes
        ) {
            JsonObject o = new JsonObject();
            o.addProperty("name", player.getName().getString());
            o.addProperty("uuid", player.getStringUUID());

            Vec3 posVec = player.position();
            BlockPos bp = player.blockPosition();
            JsonObject pos = new JsonObject();
            pos.addProperty("x", round(posVec.x, 4));
            pos.addProperty("y", round(posVec.y, 4));
            pos.addProperty("z", round(posVec.z, 4));
            pos.addProperty("eyeY", round(player.getEyePosition().y, 4));
            pos.addProperty("blockX", bp.getX());
            pos.addProperty("blockY", bp.getY());
            pos.addProperty("blockZ", bp.getZ());
            o.add("position", pos);
            o.add("pos", pos.deepCopy());
            o.addProperty("coords", formatCoords(posVec.x, posVec.y, posVec.z));

            Vec3 velVec = player.getDeltaMovement();
            double hSpeed = Math.hypot(velVec.x, velVec.z);
            double speed = Math.sqrt(velVec.x * velVec.x + velVec.y * velVec.y + velVec.z * velVec.z);
            JsonObject vel = new JsonObject();
            vel.addProperty("x", round(velVec.x, 5));
            vel.addProperty("y", round(velVec.y, 5));
            vel.addProperty("z", round(velVec.z, 5));
            vel.addProperty("horizontalSpeed", round(hSpeed, 5));
            vel.addProperty("speed", round(speed, 5));
            o.add("velocity", vel);

            o.addProperty("yaw", round(player.getYRot(), 3));
            o.addProperty("pitch", round(player.getXRot(), 3));

            o.addProperty("onGround", player.onGround());
            o.addProperty("inWater", player.isInWater());
            o.addProperty("underWater", player.isUnderWater());
            o.addProperty("inLava", player.isInLava());
            o.addProperty("inPowderSnow", player.isInPowderSnow);
            o.addProperty("onFire", player.isOnFire());
            o.addProperty("remainingFireTicks", player.getRemainingFireTicks());
            o.addProperty("ticksFrozen", player.getTicksFrozen());

            o.addProperty("sneaking", player.isShiftKeyDown());
            o.addProperty("crouching", player.isCrouching());
            o.addProperty("sprinting", player.isSprinting());
            o.addProperty("swimming", player.isSwimming());
            Abilities abilities = player.getAbilities();
            o.addProperty("flying", abilities != null && abilities.flying);
            o.addProperty("mayFly", player.mayFly());
            o.addProperty("invulnerable", abilities != null && abilities.invulnerable);
            o.addProperty("instabuild", abilities != null && abilities.instabuild);
            o.addProperty("gliding", player.isFallFlying());
            o.addProperty("usingItem", player.isUsingItem());
            o.addProperty("sleeping", player.isSleeping());
            o.addProperty("dead", player.isDeadOrDying());
            o.addProperty("gameMode", resolveGameMode(mc, player));
            o.addProperty("fallDistance", round(player.fallDistance, 3));

            boolean passenger = player.isPassenger();
            o.addProperty("isPassenger", passenger);
            String vehicleId = "";
            if (passenger) {
                Entity vehicle = player.getVehicle();
                if (vehicle != null) {
                    Identifier vKey = BuiltInRegistries.ENTITY_TYPE.getKey(vehicle.getType());
                    vehicleId = vKey != null ? vKey.toString() : vehicle.getClass().getSimpleName();
                }
            }
            o.addProperty("vehicle", vehicleId);

            o.addProperty("health", round(player.getHealth(), 2));
            o.addProperty("maxHealth", round(player.getMaxHealth(), 2));
            o.addProperty("absorption", round(player.getAbsorptionAmount(), 2));
            o.addProperty("armorValue", player.getArmorValue());

            FoodData food = player.getFoodData();
            if (food != null) {
                o.addProperty("foodLevel", food.getFoodLevel());
                o.addProperty("saturation", round(food.getSaturationLevel(), 2));
                o.addProperty("needsFood", food.needsFood());
            } else {
                o.addProperty("foodLevel", 20);
                o.addProperty("saturation", 0.0);
                o.addProperty("needsFood", false);
            }

            o.addProperty("airSupply", player.getAirSupply());
            o.addProperty("maxAir", player.getMaxAirSupply());
            o.addProperty("xpLevel", player.experienceLevel);
            o.addProperty("xpProgress", round(player.experienceProgress, 4));
            o.addProperty("totalXp", player.totalExperience);
            o.addProperty("attackStrengthScale", round(player.getAttackStrengthScale(0.0f), 4));

            JsonArray effects = new JsonArray();
            Collection<MobEffectInstance> activeEffects = player.getActiveEffects();
            if (activeEffects != null) {
                for (MobEffectInstance inst : activeEffects) {
                    if (inst == null) {
                        continue;
                    }
                    JsonObject eObj = new JsonObject();
                    Holder<MobEffect> holder = inst.getEffect();
                    String id = holder != null
                            ? holder.unwrapKey()
                                .map(k -> k.identifier().toString())
                                .orElseGet(holder::getRegisteredName)
                            : "unknown";
                    eObj.addProperty("id", id);
                    eObj.addProperty("amplifier", inst.getAmplifier());
                    eObj.addProperty("duration", inst.getDuration());
                    eObj.addProperty("infinite", inst.isInfiniteDuration());
                    eObj.addProperty("ambient", inst.isAmbient());
                    eObj.addProperty("visible", inst.isVisible());
                    effects.add(eObj);
                }
            }
            o.add("effects", effects);

            Inventory inv = player.getInventory();
            if (inv != null) {
                int selectedSlot = inv.getSelectedSlot();
                o.addProperty("selectedSlot", selectedSlot);
                o.add("selectedItem", serializeItem(inv.getSelectedItem(), selectedSlot, "selected", true));
            }

            if (includeModProbes) {
                JsonObject modVitals = new JsonObject();
                modVitals.add("nourished", ModProbes.probeNourished(player));
                modVitals.add("toughAsNails", ModProbes.probeToughAsNails(player));
                o.add("modVitals", modVitals);
            }

            return o;
        }

        private static String resolveGameMode(Minecraft mc, LocalPlayer player) {
            try {
                if (mc.gameMode != null) {
                    GameType gt = mc.gameMode.getPlayerMode();
                    if (gt != null) {
                        return gt.getName();
                    }
                }
            } catch (RuntimeException ignored) {
            }
            try {
                ClientPacketListener conn = mc.getConnection();
                if (conn != null) {
                    PlayerInfo info = conn.getPlayerInfo(player.getUUID());
                    if (info != null && info.getGameMode() != null) {
                        return info.getGameMode().getName();
                    }
                }
            } catch (RuntimeException ignored) {
            }
            if (player.isSpectator()) {
                return "spectator";
            }
            if (player.isCreative()) {
                return "creative";
            }
            return "survival";
        }

        private static JsonObject collectPlayerInventory(
                LocalPlayer player,
                boolean includeEmpty,
                boolean includeCurios
        ) {
            JsonObject o = new JsonObject();
            Inventory inv = player.getInventory();
            int selectedSlot = inv.getSelectedSlot();
            o.addProperty("selectedSlot", selectedSlot);
            o.add("selectedItem", serializeItem(inv.getSelectedItem(), selectedSlot, "selected", true));

            NonNullList<ItemStack> items = inv.getNonEquipmentItems();
            JsonArray hotbar = new JsonArray();
            JsonArray main = new JsonArray();
            int totalSlots = Math.min(MAIN_INV_END, items.size());
            int usedSlots = 0;
            int nonEmptyHotbar = 0;

            for (int i = 0; i < totalSlots; i++) {
                ItemStack stack = items.get(i);
                boolean empty = stack == null || stack.isEmpty();
                if (!empty) {
                    usedSlots++;
                    if (i < HOTBAR_SIZE) {
                        nonEmptyHotbar++;
                    }
                }
                if (empty && !includeEmpty) {
                    continue;
                }
                JsonObject serialized = serializeItem(stack, i, null, true);
                if (i < HOTBAR_SIZE) {
                    hotbar.add(serialized);
                } else {
                    main.add(serialized);
                }
            }
            o.add("hotbar", hotbar);
            o.add("main", main);

            JsonObject armor = new JsonObject();
            int armorEquipped = 0;
            EquipmentSlot[] armorSlots = {
                    EquipmentSlot.HEAD, EquipmentSlot.CHEST, EquipmentSlot.LEGS, EquipmentSlot.FEET
            };
            String[] armorNames = {"head", "chest", "legs", "feet"};
            for (int i = 0; i < armorSlots.length; i++) {
                ItemStack stack = player.getItemBySlot(armorSlots[i]);
                if (stack != null && !stack.isEmpty()) {
                    armorEquipped++;
                }
                armor.add(armorNames[i], serializeItem(stack, -1, armorNames[i], true));
            }
            o.add("armor", armor);

            ItemStack offhandStack = player.getItemBySlot(EquipmentSlot.OFFHAND);
            boolean offhandOccupied = offhandStack != null && !offhandStack.isEmpty();
            o.add("offhand", serializeItem(offhandStack, Inventory.SLOT_OFFHAND, "offhand", true));

            JsonObject summary = new JsonObject();
            summary.addProperty("totalSlots", totalSlots);
            summary.addProperty("usedSlots", usedSlots);
            summary.addProperty("freeSlots", Math.max(0, totalSlots - usedSlots));
            summary.addProperty("nonEmptyHotbar", nonEmptyHotbar);
            summary.addProperty("armorEquipped", armorEquipped);
            summary.addProperty("offhandOccupied", offhandOccupied);
            o.add("summary", summary);

            if (includeCurios) {
                o.add("curios", ModProbes.probeCurios(player, includeEmpty));
            }

            return o;
        }

        private static JsonObject collectCompactInventory(LocalPlayer player) {
            JsonObject o = new JsonObject();
            Inventory inv = player.getInventory();
            int selectedSlot = inv.getSelectedSlot();
            o.addProperty("selectedSlot", selectedSlot);
            o.add("selectedItem", serializeItem(inv.getSelectedItem(), selectedSlot, "selected", false));

            NonNullList<ItemStack> items = inv.getNonEquipmentItems();
            int totalSlots = Math.min(MAIN_INV_END, items.size());
            int usedSlots = 0;
            int nonEmptyHotbar = 0;
            JsonArray hotbar = new JsonArray();
            for (int i = 0; i < totalSlots; i++) {
                ItemStack stack = items.get(i);
                if (stack != null && !stack.isEmpty()) {
                    usedSlots++;
                    if (i < HOTBAR_SIZE) {
                        nonEmptyHotbar++;
                        hotbar.add(serializeItem(stack, i, null, false));
                    }
                }
            }
            o.add("hotbar", hotbar);

            JsonObject armor = new JsonObject();
            int armorEquipped = 0;
            EquipmentSlot[] armorSlots = {
                    EquipmentSlot.HEAD, EquipmentSlot.CHEST, EquipmentSlot.LEGS, EquipmentSlot.FEET
            };
            String[] armorNames = {"head", "chest", "legs", "feet"};
            for (int i = 0; i < armorSlots.length; i++) {
                ItemStack stack = player.getItemBySlot(armorSlots[i]);
                if (stack != null && !stack.isEmpty()) {
                    armorEquipped++;
                    armor.add(armorNames[i], serializeItem(stack, -1, armorNames[i], false));
                }
            }
            o.add("armor", armor);

            ItemStack offhand = player.getItemBySlot(EquipmentSlot.OFFHAND);
            if (offhand != null && !offhand.isEmpty()) {
                o.add("offhand", serializeItem(offhand, Inventory.SLOT_OFFHAND, "offhand", false));
            }

            o.addProperty("totalSlots", totalSlots);
            o.addProperty("usedSlots", usedSlots);
            o.addProperty("freeSlots", Math.max(0, totalSlots - usedSlots));
            o.addProperty("nonEmptyHotbar", nonEmptyHotbar);
            o.addProperty("armorEquipped", armorEquipped);
            return o;
        }

        static JsonObject serializeItem(ItemStack stack, int slot, String slotName, boolean detailed) {
            JsonObject o = new JsonObject();
            if (slot >= 0) {
                o.addProperty("slot", slot);
            }
            if (slotName != null && !slotName.isEmpty()) {
                o.addProperty("slotName", slotName);
            }
            if (stack == null || stack.isEmpty()) {
                o.addProperty("empty", true);
                return o;
            }
            o.addProperty("empty", false);
            Identifier itemKey = BuiltInRegistries.ITEM.getKey(stack.getItem());
            o.addProperty("itemId", itemKey != null ? itemKey.toString() : "minecraft:air");
            o.addProperty("count", stack.getCount());
            o.addProperty("maxStackSize", stack.getMaxStackSize());

            boolean damageable = stack.isDamageableItem();
            o.addProperty("damageable", damageable);
            o.addProperty("damage", stack.getDamageValue());
            o.addProperty("maxDamage", stack.getMaxDamage());

            Component hover = stack.getHoverName();
            o.addProperty("displayName", hover != null ? hover.getString() : "");
            o.addProperty("hasCustomName", stack.getCustomName() != null);

            JsonArray enchArr = readEnchantments(
                    stack.getOrDefault(DataComponents.ENCHANTMENTS, ItemEnchantments.EMPTY));
            if (!enchArr.isEmpty()) {
                o.add("enchantments", enchArr);
            }
            JsonArray storedArr = readEnchantments(stack.get(DataComponents.STORED_ENCHANTMENTS));
            if (!storedArr.isEmpty()) {
                o.add("storedEnchantments", storedArr);
            }

            if (detailed) {
                CustomData customData = stack.get(DataComponents.CUSTOM_DATA);
                if (customData != null && !customData.isEmpty()) {
                    try {
                        CompoundTag tag = customData.copyTag();
                        if (tag != null && !tag.isEmpty()) {
                            JsonObject cdObj = new JsonObject();
                            cdObj.addProperty("present", true);
                            cdObj.addProperty("size", tag.size());
                            JsonArray keys = new JsonArray();
                            int keyCount = 0;
                            for (String k : tag.keySet()) {
                                if (keyCount++ >= MAX_CUSTOM_DATA_KEYS) {
                                    break;
                                }
                                keys.add(k);
                            }
                            cdObj.add("keys", keys);
                            cdObj.addProperty("snippet", truncate(tag.toString(), MAX_CUSTOM_DATA_SNIPPET));
                            o.add("customData", cdObj);
                        }
                    } catch (RuntimeException ignored) {
                    }
                }

                FoodProperties food = stack.get(DataComponents.FOOD);
                if (food != null) {
                    JsonObject fObj = new JsonObject();
                    fObj.addProperty("nutrition", food.nutrition());
                    fObj.addProperty("saturation", round(food.saturation(), 2));
                    fObj.addProperty("canAlwaysEat", food.canAlwaysEat());
                    o.add("food", fObj);
                }

                DataComponentMap comps = stack.getComponents();
                if (comps != null && !comps.isEmpty()) {
                    o.addProperty("componentCount", comps.size());
                    JsonArray compHints = new JsonArray();
                    int idx = 0;
                    for (DataComponentType<?> type : comps.keySet()) {
                        if (idx++ >= MAX_COMPONENT_HINTS) {
                            break;
                        }
                        Identifier cId = BuiltInRegistries.DATA_COMPONENT_TYPE.getKey(type);
                        if (cId != null) {
                            compHints.add(cId.toString());
                        }
                    }
                    o.add("componentKeys", compHints);
                }
            }

            return o;
        }

        private static JsonArray readEnchantments(ItemEnchantments enchantments) {
            JsonArray arr = new JsonArray();
            if (enchantments == null || enchantments.isEmpty()) {
                return arr;
            }
            for (Holder<Enchantment> holder : enchantments.keySet()) {
                if (holder == null) {
                    continue;
                }
                int level = enchantments.getLevel(holder);
                if (level <= 0) {
                    continue;
                }
                JsonObject e = new JsonObject();
                String id = holder.unwrapKey()
                        .map(k -> k.identifier().toString())
                        .orElseGet(holder::getRegisteredName);
                e.addProperty("id", id);
                e.addProperty("level", level);
                arr.add(e);
            }
            return arr;
        }

        private static JsonObject collectWorldInfo(Minecraft mc, LocalPlayer player, ClientLevel level) {
            JsonObject o = new JsonObject();
            Identifier dimId = level.dimension().identifier();
            String dimStr = dimId != null ? dimId.toString() : "unknown";
            o.addProperty("dimension", dimStr);

            BlockPos bp = player.blockPosition();
            String biomeId = "unknown";
            try {
                Holder<Biome> biome = level.getBiome(bp.getX(), bp.getY(), bp.getZ());
                if (biome != null) {
                    biomeId = biome.unwrapKey()
                            .map(k -> k.identifier().toString())
                            .orElseGet(biome::getRegisteredName);
                }
            } catch (RuntimeException ignored) {
            }
            o.addProperty("biome", biomeId);

            ChunkPos cp = player.chunkPosition();
            o.addProperty("chunkX", cp.x());
            o.addProperty("chunkZ", cp.z());
            o.addProperty("blockX", bp.getX());
            o.addProperty("blockY", bp.getY());
            o.addProperty("blockZ", bp.getZ());

            long dayTime = 0L;
            long overworldTime = 0L;
            try {
                dayTime = level.getDefaultClockTime();
            } catch (RuntimeException ignored) {
            }
            try {
                overworldTime = level.getOverworldClockTime();
            } catch (RuntimeException ignored) {
            }
            o.addProperty("dayTime", dayTime);
            o.addProperty("overworldTime", overworldTime);
            o.addProperty("dayTimeMod24000", Math.floorMod(dayTime, 24000L));
            o.addProperty("dayCount", Math.floorDiv(dayTime, 24000L));
            o.addProperty("gameTime", level.getGameTime());

            boolean isDay = true;
            boolean isDark = false;
            try {
                isDay = level.isBrightOutside();
                isDark = level.isDarkOutside();
            } catch (RuntimeException ignored) {
            }
            o.addProperty("isDay", isDay);
            o.addProperty("isDark", isDark);
            o.addProperty("skyDarken", level.getSkyDarken());

            o.addProperty("isRaining", level.isRaining());
            o.addProperty("isThundering", level.isThundering());
            o.addProperty("rainLevel", round(level.getRainLevel(1.0f), 3));
            o.addProperty("thunderLevel", round(level.getThunderLevel(1.0f), 3));

            o.addProperty("difficulty", level.getDifficulty() != null
                    ? level.getDifficulty().getSerializedName()
                    : "unknown");
            o.addProperty("difficultyLocked", level.getLevelData() != null
                    && level.getLevelData().isDifficultyLocked());
            o.addProperty("hasSkyLight", level.dimensionType() != null && level.dimensionType().hasSkyLight());
            o.addProperty("hasCeiling", level.dimensionType() != null && level.dimensionType().hasCeiling());
            boolean sp = mc.hasSingleplayerServer();
            IntegratedServer singleServer = sp ? mc.getSingleplayerServer() : null;
            o.addProperty("singleplayer", sp);
            o.addProperty("state", sp ? "in_world_singleplayer" : "in_world_multiplayer");
            String worldName = "";
            if (sp && singleServer != null && singleServer.getWorldData() != null) {
                String levelName = safeStr(singleServer.getWorldData().getLevelName()).trim();
                if (!levelName.isEmpty()) {
                    worldName = levelName;
                    o.addProperty("levelName", levelName);
                }
            } else {
                ClientPacketListener conn = mc.getConnection();
                ServerData serverData = mc.getCurrentServer();
                if (serverData == null && conn != null) {
                    serverData = conn.getServerData();
                }
                String serverName = "";
                String serverAddr = "";
                if (serverData != null) {
                    serverName = safeStr(serverData.name).trim();
                    serverAddr = safeStr(serverData.ip).trim();
                }
                if (serverAddr.isEmpty() && conn != null) {
                    serverAddr = extractRemoteAddress(conn);
                }
                if (!serverName.isEmpty()) {
                    o.addProperty("serverName", serverName);
                }
                if (!serverAddr.isEmpty()) {
                    o.addProperty("serverAddress", serverAddr);
                }
                String serverLabel = !serverAddr.isEmpty() ? serverAddr : serverName;
                if (!serverLabel.isEmpty()) {
                    o.addProperty("server", serverLabel);
                    worldName = serverLabel;
                }
            }
            if (worldName.isEmpty()) {
                worldName = dimStr;
            }
            o.addProperty("worldName", worldName);
            o.addProperty("paused", mc.isPaused());
            return o;
        }

        private static String extractRemoteAddress(ClientPacketListener listener) {
            try {
                Connection net = listener.getConnection();
                if (net == null) {
                    return "";
                }
                SocketAddress remote = net.getRemoteAddress();
                if (remote == null) {
                    return "";
                }
                String s = remote.toString().trim();
                if (s.startsWith("/")) {
                    s = s.substring(1);
                }
                return s;
            } catch (RuntimeException ignored) {
                return "";
            }
        }

        private static JsonObject collectUiInfo(Minecraft mc) {
            JsonObject o = new JsonObject();
            Screen screen = (mc != null && mc.gui != null) ? mc.gui.screen() : null;
            if (screen == null) {
                o.addProperty("open", false);
                o.addProperty("screenClass", "");
                o.addProperty("simpleName", "");
                o.addProperty("title", "");
                o.addProperty("width", 0);
                o.addProperty("height", 0);
                return o;
            }
            o.addProperty("open", true);
            o.addProperty("screenClass", screen.getClass().getName());
            o.addProperty("simpleName", screen.getClass().getSimpleName());
            String title = "";
            try {
                Component t = screen.getTitle();
                title = t != null ? t.getString() : "";
            } catch (RuntimeException ignored) {
            }
            o.addProperty("title", title);
            o.addProperty("width", screen.width);
            o.addProperty("height", screen.height);
            return o;
        }

        private static JsonObject collectPerfInternal(Minecraft mc) {
            JsonObject o = collectJvmPerf();
            if (mc == null) {
                o.addProperty("clientAvailable", false);
                return o;
            }
            o.addProperty("clientAvailable", true);
            o.addProperty("fps", mc.getFps());
            o.addProperty("frameTimeMs", round(mc.getFrameTimeNs() / 1_000_000.0, 3));
            o.addProperty("paused", mc.isPaused());

            try {
                o.addProperty("gpuUtilization", round(mc.getGpuUtilization(), 3));
            } catch (LinkageError | RuntimeException ignored) {
                o.addProperty("gpuUtilization", -1.0);
            }

            JsonObject gpu = new JsonObject();
            try {
                GpuDevice device = RenderSystem.tryGetDevice();
                if (device != null) {
                    DeviceInfo info = device.getDeviceInfo();
                    if (info != null) {
                        gpu.addProperty("backend", safeStr(info.backendName()));
                        gpu.addProperty("name", safeStr(info.name()));
                        gpu.addProperty("vendor", safeStr(info.vendorName()));
                        gpu.addProperty("driver", safeStr(info.driverInfo()));
                        gpu.addProperty("type", info.type() != null ? info.type().toString() : "");
                    }
                }
            } catch (LinkageError | RuntimeException ignored) {
            }
            o.add("gpu", gpu);

            Screen screen = mc.gui != null ? mc.gui.screen() : null;
            o.addProperty("activeScreen", screen != null ? screen.getClass().getName() : "");
            o.addProperty("activeScreenSimple", screen != null ? screen.getClass().getSimpleName() : "");
            String screenTitle = "";
            if (screen != null) {
                try {
                    Component t = screen.getTitle();
                    screenTitle = t != null ? t.getString() : "";
                } catch (RuntimeException ignored) {
                }
            }
            o.addProperty("activeScreenTitle", screenTitle);

            boolean sp = mc.hasSingleplayerServer();
            o.addProperty("singleplayer", sp);
            JsonObject srv = new JsonObject();
            boolean gotServerTps = false;
            if (sp) {
                IntegratedServer server = mc.getSingleplayerServer();
                if (server != null) {
                    srv.addProperty("present", true);
                    double mspt = server.getAverageTickTimeNanos() / 1_000_000.0;
                    double smoothedMspt = server.getCurrentSmoothedTickTime();
                    double targetTps = 20.0;
                    boolean frozen = false;
                    TickRateManager trm = server.tickRateManager();
                    if (trm != null) {
                        targetTps = trm.tickrate();
                        frozen = trm.isFrozen();
                    }
                    double roundedMspt = round(mspt, 3);
                    double roundedSmoothedMspt = round(smoothedMspt, 3);
                    double roundedTargetTps = round(targetTps, 2);
                    double computedTps = computeTps(mspt, targetTps);
                    srv.addProperty("tickCount", server.getTickCount());
                    srv.addProperty("mspt", roundedMspt);
                    srv.addProperty("smoothedMspt", roundedSmoothedMspt);
                    srv.addProperty("targetTps", roundedTargetTps);
                    srv.addProperty("tps", computedTps);
                    srv.addProperty("frozen", frozen);
                    srv.addProperty("playerCount", server.getPlayerCount());
                    if (server.getWorldData() != null) {
                        srv.addProperty("levelName", safeStr(server.getWorldData().getLevelName()));
                    }
                    o.addProperty("tps", computedTps);
                    o.addProperty("mspt", roundedMspt);
                    o.addProperty("smoothedMspt", roundedSmoothedMspt);
                    o.addProperty("targetTps", roundedTargetTps);
                    o.addProperty("frozen", frozen);
                    o.addProperty("tpsSource", "integrated_server");
                    o.addProperty("tpsEstimated", false);
                    gotServerTps = true;
                } else {
                    srv.addProperty("present", false);
                }
            } else {
                srv.addProperty("present", false);
            }
            if (!gotServerTps) {
                boolean multiplayer = !sp && (mc.level != null || mc.getConnection() != null);
                if (multiplayer) {
                    o.addProperty("tps", 20.0);
                    o.addProperty("tpsSource", "multiplayer_fallback");
                    o.addProperty("tpsEstimated", true);
                    o.addProperty("tpsNote", "20.0 nominal fallback (multiplayer server TPS unavailable client-side)");
                } else {
                    o.addProperty("tpsSource", "unavailable");
                    o.addProperty("tpsEstimated", false);
                }
            }
            o.add("integratedServer", srv);
            return o;
        }

        private static String safeStr(String s) {
            return s != null ? s : "";
        }
    }

    /**
     * Zero-hard-dependency reflection probes for optional mods:
     * Nourished ({@code dev.maire.nourished.api.NourishedAPI}),
     * Tough As Nails ({@code toughasnails.api.*}), and
     * Curios ({@code top.theillusivec4.curios.api.CuriosApi}).
     */
    private static final class ModProbes {
        private static volatile boolean nourishedInit;
        private static MethodHandle nourishedGetTotal;
        private static MethodHandle nourishedGetTodayCalories;
        private static MethodHandle nourishedGetYesterdayCalories;
        private static MethodHandle nourishedGetTrackingData;
        private static MethodHandle marieValues;

        private static volatile boolean tanInit;
        private static MethodHandle tanGetThirst;
        private static MethodHandle tanGetTemperature;
        private static volatile MethodHandle thirstLevelMethod;
        private static volatile MethodHandle hydrationLevelMethod;
        private static volatile MethodHandle exhaustionLevelMethod;

        private static volatile boolean curiosInit;
        private static MethodHandle curiosGetInventory;
        private static MethodHandle curiosGetVisibleSlots;
        private static MethodHandle curiosGetCurios;
        private static MethodHandle stacksHandlerGetStacks;
        private static MethodHandle stacksHandlerIsVisible;
        private static MethodHandle dynGetSlots;
        private static MethodHandle dynGetStackInSlot;

        private ModProbes() {
        }

        static JsonObject probeNourished(Player player) {
            if (!nourishedInit) {
                synchronized (ModProbes.class) {
                    if (!nourishedInit) {
                        try {
                            Class<?> api = Class.forName("dev.maire.nourished.api.NourishedAPI");
                            nourishedGetTotal = findHandle(api, "getTotal", Player.class);
                            nourishedGetTodayCalories = findHandle(api, "getTodayCalories", Player.class);
                            nourishedGetYesterdayCalories = findHandle(api, "getYesterdayCalories", Player.class);
                            nourishedGetTrackingData = findHandle(api, "getTrackingData", Player.class);
                            Class<?> marieData = Class.forName("dev.marie.framework.api.marie.MariePlayerData");
                            marieValues = findHandle(marieData, "values");
                        } catch (Throwable ignored) {
                            nourishedGetTotal = null;
                            nourishedGetTrackingData = null;
                        } finally {
                            nourishedInit = true;
                        }
                    }
                }
            }
            JsonObject out = new JsonObject();
            if (nourishedGetTotal == null && nourishedGetTrackingData == null) {
                out.addProperty("present", false);
                return out;
            }
            out.addProperty("present", true);
            try {
                if (nourishedGetTotal != null && nourishedGetTotal.invoke(player) instanceof Number n) {
                    out.addProperty("total", round(n.doubleValue(), 3));
                }
                if (nourishedGetTodayCalories != null
                        && nourishedGetTodayCalories.invoke(player) instanceof Number n) {
                    out.addProperty("todayCalories", round(n.doubleValue(), 2));
                }
                if (nourishedGetYesterdayCalories != null
                        && nourishedGetYesterdayCalories.invoke(player) instanceof Number n) {
                    out.addProperty("yesterdayCalories", round(n.doubleValue(), 2));
                }
                if (nourishedGetTrackingData != null && marieValues != null) {
                    Object data = nourishedGetTrackingData.invoke(player);
                    if (data != null && marieValues.invoke(data) instanceof Map<?, ?> map) {
                        JsonObject values = new JsonObject();
                        for (Map.Entry<?, ?> entry : map.entrySet()) {
                            if (entry.getKey() != null && entry.getValue() instanceof Number v) {
                                values.addProperty(String.valueOf(entry.getKey()), round(v.doubleValue(), 3));
                            }
                        }
                        out.add("values", values);
                    }
                }
            } catch (Throwable t) {
                out.addProperty("probeError", t.getClass().getSimpleName());
            }
            return out;
        }

        static JsonObject probeToughAsNails(Player player) {
            if (!tanInit) {
                synchronized (ModProbes.class) {
                    if (!tanInit) {
                        try {
                            Class<?> thirstApi = Class.forName("toughasnails.api.thirst.ThirstHelper");
                            tanGetThirst = findHandle(thirstApi, "getThirst", Player.class);
                        } catch (Throwable ignored) {
                            tanGetThirst = null;
                        }
                        try {
                            Class<?> tempApi = Class.forName("toughasnails.api.temperature.TemperatureHelper");
                            tanGetTemperature = findHandle(tempApi, "getTemperatureForPlayer", Player.class);
                        } catch (Throwable ignored) {
                            tanGetTemperature = null;
                        }
                        tanInit = true;
                    }
                }
            }
            JsonObject out = new JsonObject();
            if (tanGetThirst == null && tanGetTemperature == null) {
                out.addProperty("present", false);
                return out;
            }
            out.addProperty("present", true);
            try {
                if (tanGetThirst != null) {
                    Object thirst = tanGetThirst.invoke(player);
                    if (thirst != null) {
                        if (thirstLevelMethod == null) {
                            thirstLevelMethod = findHandle(thirst.getClass(), "getThirst");
                        }
                        if (hydrationLevelMethod == null) {
                            hydrationLevelMethod = findHandle(thirst.getClass(), "getHydration");
                        }
                        if (exhaustionLevelMethod == null) {
                            exhaustionLevelMethod = findHandle(thirst.getClass(), "getExhaustion");
                        }
                        if (thirstLevelMethod != null
                                && thirstLevelMethod.invoke(thirst) instanceof Number n) {
                            out.addProperty("thirst", n.intValue());
                        }
                        if (hydrationLevelMethod != null
                                && hydrationLevelMethod.invoke(thirst) instanceof Number n) {
                            out.addProperty("hydration", round(n.doubleValue(), 2));
                        }
                        if (exhaustionLevelMethod != null
                                && exhaustionLevelMethod.invoke(thirst) instanceof Number n) {
                            out.addProperty("exhaustion", round(n.doubleValue(), 2));
                        }
                    }
                }
                if (tanGetTemperature != null) {
                    Object temp = tanGetTemperature.invoke(player);
                    if (temp != null) {
                        out.addProperty("temperature", String.valueOf(temp));
                    }
                }
            } catch (Throwable t) {
                out.addProperty("probeError", t.getClass().getSimpleName());
            }
            return out;
        }

        static JsonObject probeCurios(Player player, boolean includeEmpty) {
            if (!curiosInit) {
                synchronized (ModProbes.class) {
                    if (!curiosInit) {
                        try {
                            Class<?> api = Class.forName("top.theillusivec4.curios.api.CuriosApi");
                            Class<?> livingCls = Class.forName("net.minecraft.world.entity.LivingEntity");
                            curiosGetInventory = findHandle(api, "getCuriosInventory", livingCls);
                            Class<?> handlerCls = Class.forName(
                                    "top.theillusivec4.curios.api.type.capability.ICuriosItemHandler");
                            curiosGetVisibleSlots = findHandle(handlerCls, "getVisibleSlots");
                            curiosGetCurios = findHandle(handlerCls, "getCurios");
                            Class<?> stacksHandlerCls = Class.forName(
                                    "top.theillusivec4.curios.api.type.inventory.ICurioStacksHandler");
                            stacksHandlerGetStacks = findHandle(stacksHandlerCls, "getStacks");
                            stacksHandlerIsVisible = findHandle(stacksHandlerCls, "isVisible");
                            Class<?> dynCls = Class.forName(
                                    "top.theillusivec4.curios.api.type.inventory.IDynamicStackHandler");
                            dynGetSlots = findHandle(dynCls, "getSlots");
                            dynGetStackInSlot = findHandle(dynCls, "getStackInSlot", int.class);
                        } catch (Throwable ignored) {
                            curiosGetInventory = null;
                        } finally {
                            curiosInit = true;
                        }
                    }
                }
            }
            JsonObject out = new JsonObject();
            if (curiosGetInventory == null || curiosGetCurios == null) {
                out.addProperty("present", false);
                return out;
            }
            out.addProperty("present", true);
            JsonArray slotsArr = new JsonArray();
            int equipped = 0;
            try {
                Object optObj = curiosGetInventory.invoke(player);
                if (optObj instanceof Optional<?> opt && opt.isPresent()) {
                    Object invHandler = opt.get();
                    if (curiosGetVisibleSlots != null
                            && curiosGetVisibleSlots.invoke(invHandler) instanceof Number n) {
                        out.addProperty("visibleSlots", n.intValue());
                    }
                    if (curiosGetCurios.invoke(invHandler) instanceof Map<?, ?> map) {
                        for (Map.Entry<?, ?> entry : map.entrySet()) {
                            String slotType = String.valueOf(entry.getKey());
                            Object stacksHandler = entry.getValue();
                            if (stacksHandler == null || stacksHandlerGetStacks == null
                                    || dynGetSlots == null || dynGetStackInSlot == null) {
                                continue;
                            }
                            boolean visible = true;
                            if (stacksHandlerIsVisible != null
                                    && stacksHandlerIsVisible.invoke(stacksHandler) instanceof Boolean b) {
                                visible = b;
                            }
                            Object dyn = stacksHandlerGetStacks.invoke(stacksHandler);
                            if (dyn == null) {
                                continue;
                            }
                            int count = dynGetSlots.invoke(dyn) instanceof Number n ? n.intValue() : 0;
                            for (int i = 0; i < count; i++) {
                                Object stackObj = dynGetStackInSlot.invoke(dyn, i);
                                ItemStack stack = stackObj instanceof ItemStack s ? s : ItemStack.EMPTY;
                                boolean empty = stack.isEmpty();
                                if (!empty) {
                                    equipped++;
                                }
                                if (empty && !includeEmpty) {
                                    continue;
                                }
                                JsonObject slotObj = new JsonObject();
                                slotObj.addProperty("slotType", slotType);
                                slotObj.addProperty("index", i);
                                slotObj.addProperty("visible", visible);
                                slotObj.add("item", ClientCollector.serializeItem(stack, i, slotType, true));
                                slotsArr.add(slotObj);
                            }
                        }
                    }
                }
            } catch (Throwable t) {
                out.addProperty("probeError", t.getClass().getSimpleName());
            }
            out.addProperty("equippedCount", equipped);
            out.add("slots", slotsArr);
            return out;
        }

        private static MethodHandle findHandle(Class<?> owner, String name, Class<?>... params) {
            try {
                Method m = owner.getMethod(name, params);
                m.trySetAccessible();
                return MethodHandles.lookup().unreflect(m);
            } catch (Throwable ignored) {
                return null;
            }
        }
    }
}
