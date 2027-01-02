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
import java.lang.invoke.MethodType;
import java.lang.reflect.Method;
import java.net.SocketAddress;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.concurrent.Callable;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.client.multiplayer.PlayerInfo;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.locale.Language;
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
    private static final double[] POW10 = {
            1.0, 10.0, 100.0, 1_000.0, 10_000.0, 100_000.0, 1_000_000.0, 10_000_000.0, 100_000_000.0
    };

    private static final DirtySnapshotCache<JvmPerfKey> JVM_PERF_CACHE = new DirtySnapshotCache<>();

    private record JvmPerfKey(
            double heapUsedMb,
            double heapFreeMb,
            double heapTotalMb,
            double heapMaxMb,
            double heapUsagePct,
            int availableProcessors,
            int threadCount
    ) {
    }

    /**
     * Thread-safe dirty-checked snapshot cache keyed by an immutable state fingerprint.
     * Avoids redundant string formatting and JSON construction when telemetry inputs did not change,
     * while returning a fresh copy so callers can freely mutate response envelopes.
     */
    public static final class DirtySnapshotCache<K> {
        private final Object lock = new Object();
        private K lastKey;
        private JsonObject lastSnapshot;
        private long revision;
        private long hits;
        private long misses;

        public JsonObject getOrCompute(K key, Supplier<JsonObject> builder) {
            synchronized (lock) {
                if (lastSnapshot != null && Objects.equals(lastKey, key)) {
                    hits++;
                    return lastSnapshot.deepCopy();
                }
            }
            JsonObject fresh = builder.get();
            synchronized (lock) {
                lastKey = key;
                lastSnapshot = fresh;
                revision++;
                misses++;
                return fresh != null ? fresh.deepCopy() : null;
            }
        }

        public void invalidate() {
            synchronized (lock) {
                lastKey = null;
                lastSnapshot = null;
            }
        }

        public long hits() {
            synchronized (lock) {
                return hits;
            }
        }

        public long misses() {
            synchronized (lock) {
                return misses;
            }
        }

        public long revision() {
            synchronized (lock) {
                return revision;
            }
        }
    }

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
     * Uses dirty-checked caching to avoid redundant JSON construction when metrics are unchanged.
     */
    public static JsonObject collectJvmPerf() {
        Runtime rt = Runtime.getRuntime();
        long totalBytes = rt.totalMemory();
        long freeBytes = rt.freeMemory();
        long maxBytes = rt.maxMemory();
        long usedBytes = Math.max(0L, totalBytes - freeBytes);
        double usedMb = round(usedBytes / (1024.0 * 1024.0), 2);
        double freeMb = round(freeBytes / (1024.0 * 1024.0), 2);
        double totalMb = round(totalBytes / (1024.0 * 1024.0), 2);
        double maxMb = round(maxBytes / (1024.0 * 1024.0), 2);
        double usagePct = maxMb > 0.0 ? round(((usedBytes / (1024.0 * 1024.0)) / (maxBytes / (1024.0 * 1024.0))) * 100.0, 2) : 0.0;
        int procs = rt.availableProcessors();
        int threads = Thread.activeCount();

        JvmPerfKey key = new JvmPerfKey(usedMb, freeMb, totalMb, maxMb, usagePct, procs, threads);
        return JVM_PERF_CACHE.getOrCompute(key, () -> {
            JsonObject o = new JsonObject();
            o.addProperty("heapUsedMb", usedMb);
            o.addProperty("heapFreeMb", freeMb);
            o.addProperty("heapTotalMb", totalMb);
            o.addProperty("heapMaxMb", maxMb);
            o.addProperty("heapUsagePct", usagePct);
            o.addProperty("availableProcessors", procs);
            o.addProperty("threadCount", threads);
            return o;
        });
    }

    public static long jvmPerfCacheHitsForTests() {
        return JVM_PERF_CACHE.hits();
    }

    /**
     * Pure-reflection helper for unit-testing Tough As Nails {@link ClassValue}-cached {@link MethodHandle}s
     * without Minecraft client bootstrap.
     */
    public static JsonObject probeThirstObjectForTests(Object thirst) {
        JsonObject out = new JsonObject();
        ModProbes.populateThirstValues(thirst, out);
        return out;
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
     * Avoids regex {@link String#format} overhead on the common fast path while matching its exact output.
     */
    public static String formatCoords(double x, double y, double z) {
        StringBuilder sb = new StringBuilder(24);
        appendOneDecimal(sb, Double.isFinite(x) ? x : 0.0);
        sb.append(',');
        appendOneDecimal(sb, Double.isFinite(y) ? y : 0.0);
        sb.append(',');
        appendOneDecimal(sb, Double.isFinite(z) ? z : 0.0);
        return sb.toString();
    }

    private static void appendOneDecimal(StringBuilder sb, double v) {
        if (v == 0.0) {
            if (Double.doubleToRawLongBits(v) < 0L) {
                sb.append("-0.0");
            } else {
                sb.append("0.0");
            }
            return;
        }
        double abs = Math.abs(v);
        if (abs >= 1e14) {
            sb.append(String.format(Locale.ROOT, "%.1f", v));
            return;
        }
        double scaled = abs * 10.0;
        double floor = Math.floor(scaled);
        double frac = scaled - floor;
        if (frac > 0.499999 && frac < 0.500001) {
            sb.append(String.format(Locale.ROOT, "%.1f", v));
            return;
        }
        long tenths = (long) floor + (frac >= 0.5 ? 1L : 0L);
        if (v < 0.0) {
            sb.append('-');
        }
        sb.append(tenths / 10L).append('.').append(tenths % 10L);
    }

    public static double round(double value, int decimals) {
        if (!Double.isFinite(value)) {
            return 0.0;
        }
        if (decimals <= 0) {
            return Math.rint(value);
        }
        double scale = decimals < POW10.length ? POW10[decimals] : Math.pow(10.0, decimals);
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
            String topic = JsonUtil.getString(ev, "topic", "");
            String sev = JsonUtil.getString(ev, "severity", "INFO");
            boolean highSev = "WARN".equalsIgnoreCase(sev) || "WARNING".equalsIgnoreCase(sev)
                    || "ERROR".equalsIgnoreCase(sev) || "FATAL".equalsIgnoreCase(sev);
            if (highSev || "error".equalsIgnoreCase(topic) || "errors".equalsIgnoreCase(topic)
                    || "survival".equalsIgnoreCase(topic)) {
                prioritized.add(ev);
            } else if (isAlertTopic(topic)) {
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

    private static boolean isAlertTopic(String topic) {
        return "toast".equalsIgnoreCase(topic)
                || "chat".equalsIgnoreCase(topic)
                || "audio".equalsIgnoreCase(topic)
                || "log".equalsIgnoreCase(topic)
                || "task".equalsIgnoreCase(topic)
                || "error".equalsIgnoreCase(topic)
                || "errors".equalsIgnoreCase(topic)
                || "survival".equalsIgnoreCase(topic);
    }

    /**
     * Lazy client-side collector isolating all MC 26.4 client &amp; RenderPearl imports.
     * Uses dirty-checked per-section and per-slot caches to avoid redundant string formatting,
     * NBT copying, registry lookups, and JSON reconstruction when nothing changed.
     */
    private static final class ClientCollector {
        private static final EquipmentSlot[] ARMOR_SLOTS = {
                EquipmentSlot.HEAD, EquipmentSlot.CHEST, EquipmentSlot.LEGS, EquipmentSlot.FEET
        };
        private static final String[] ARMOR_NAMES = {"head", "chest", "legs", "feet"};
        private static final int SLOT_CACHE_ARMOR_BASE = MAIN_INV_END; // 36..39
        private static final int SLOT_CACHE_OFFHAND = MAIN_INV_END + 4; // 40
        private static final int SLOT_CACHE_SELECTED = MAIN_INV_END + 5; // 41
        private static final int SLOT_CACHE_TOTAL = MAIN_INV_END + 6; // 42

        // Dirty-checked per-slot serialized ItemStack caches (separate for detailed vs compact).
        private static final SlotCacheEntry[] DETAILED_SLOTS = initSlotCache();
        private static final SlotCacheEntry[] COMPACT_SLOTS = initSlotCache();
        private static final AtomicLong SLOT_GENERATION = new AtomicLong(1L);

        // Cached player identity strings (cleared on player change / disconnect).
        private static LocalPlayer cachedIdentityPlayer;
        private static Language cachedIdentityLang;
        private static String cachedPlayerName = "";
        private static String cachedPlayerUuid = "";

        // Dirty-checked vitals snapshot cache.
        private static VitalsFingerprint lastVitalsKey;
        private static JsonObject lastVitalsModVitals;
        private static JsonObject lastVitalsJson;

        // Dirty-checked full & compact inventory caches.
        private static LocalPlayer lastFullInvPlayer;
        private static Language lastFullInvLang;
        private static int lastFullInvSelectedSlot = -1;
        private static long lastFullInvSelectedGen = -1L;
        private static boolean lastFullInvIncludeEmpty;
        private static boolean lastFullInvIncludeCurios;
        private static JsonObject lastFullInvJson;

        private static LocalPlayer lastCompactInvPlayer;
        private static Language lastCompactInvLang;
        private static int lastCompactInvSelectedSlot = -1;
        private static long lastCompactInvSelectedGen = -1L;
        private static JsonObject lastCompactInvJson;

        // Dirty-checked world metadata & snapshot caches.
        private static Object cachedDimKey;
        private static String cachedDimStr = "unknown";
        private static ClientLevel cachedBiomeLevel;
        private static int cachedBiomeX = Integer.MIN_VALUE;
        private static int cachedBiomeY = Integer.MIN_VALUE;
        private static int cachedBiomeZ = Integer.MIN_VALUE;
        private static String cachedBiomeId = "unknown";
        private static ClientLevel cachedWorldMetaLevel;
        private static boolean cachedWorldMetaSp;
        private static ServerData cachedWorldMetaServerData;
        private static ClientPacketListener cachedWorldMetaConn;
        private static WorldMetaCache cachedWorldMeta;
        private static WorldFingerprint lastWorldKey;
        private static JsonObject lastWorldJson;

        // Dirty-checked UI info cache.
        private static Screen cachedUiScreen;
        private static Component cachedUiTitleComp;
        private static Language cachedUiLang;
        private static int cachedUiWidth = -1;
        private static int cachedUiHeight = -1;
        private static JsonObject cachedUiJson;
        private static Screen cachedPerfScreen;
        private static Component cachedPerfScreenTitleComp;
        private static Language cachedPerfScreenLang;
        private static String cachedPerfScreenClass = "";
        private static String cachedPerfScreenSimple = "";
        private static String cachedPerfScreenTitle = "";

        // Cached RenderPearl GPU device info (static per GpuDevice identity).
        private static GpuDevice cachedGpuDevice;
        private static JsonObject cachedGpuInfoJson;

        private static final class SlotCacheEntry {
            boolean initialized;
            boolean empty;
            ItemStack copy = ItemStack.EMPTY;
            int slot = Integer.MIN_VALUE;
            String slotName;
            Language lang;
            JsonObject json;
            long generation;

            void clear() {
                initialized = false;
                empty = true;
                copy = ItemStack.EMPTY;
                slot = Integer.MIN_VALUE;
                slotName = null;
                lang = null;
                json = null;
                generation = 0L;
            }

            boolean matches(ItemStack live, int targetSlot, String targetSlotName, Language currentLang) {
                if (!initialized || this.slot != targetSlot || this.lang != currentLang
                        || !Objects.equals(this.slotName, targetSlotName)) {
                    return false;
                }
                boolean liveEmpty = live == null || live.isEmpty();
                if (liveEmpty) {
                    return this.empty;
                }
                if (this.empty) {
                    return false;
                }
                return this.copy.getCount() == live.getCount()
                        && ItemStack.isSameItemSameComponents(this.copy, live);
            }

            boolean updateIfDirty(ItemStack live, int targetSlot, String targetSlotName,
                                  boolean detailed, Language currentLang) {
                if (matches(live, targetSlot, targetSlotName, currentLang)) {
                    return false;
                }
                boolean liveEmpty = live == null || live.isEmpty();
                this.initialized = true;
                this.empty = liveEmpty;
                this.copy = liveEmpty ? ItemStack.EMPTY : live.copy();
                this.slot = targetSlot;
                this.slotName = targetSlotName;
                this.lang = currentLang;
                this.json = serializeItem(live, targetSlot, targetSlotName, detailed);
                this.generation = SLOT_GENERATION.incrementAndGet();
                return true;
            }
        }

        private record EffectKey(
                Holder<MobEffect> effect,
                int amplifier,
                int duration,
                boolean infinite,
                boolean ambient,
                boolean visible
        ) {
        }

        private record VitalsFingerprint(
                LocalPlayer player,
                Language lang,
                double x, double y, double z, double eyeY,
                int bx, int by, int bz,
                double vx, double vy, double vz,
                double yaw, double pitch,
                int stateMask,
                int remainingFireTicks,
                int ticksFrozen,
                String gameMode,
                double fallDistance,
                String vehicleId,
                double health, double maxHealth, double absorption,
                int armorValue,
                int foodLevel, double saturation, boolean needsFood,
                int airSupply, int maxAir,
                int xpLevel, double xpProgress, int totalXp,
                double attackStrengthScale,
                int selectedSlot,
                long selectedItemGeneration,
                List<EffectKey> effects,
                boolean includeModProbes
        ) {
        }

        private record WorldMetaCache(
                String levelName,
                String serverName,
                String serverAddr,
                String serverLabel,
                String worldName
        ) {
        }

        private record WorldFingerprint(
                ClientLevel level,
                String dimStr,
                String biomeId,
                int cx, int cz, int bx, int by, int bz,
                long dayTime, long overworldTime, long gameTime,
                boolean isDay, boolean isDark, int skyDarken,
                boolean isRaining, boolean isThundering,
                double rainLevel, double thunderLevel,
                String difficulty, boolean difficultyLocked,
                boolean hasSkyLight, boolean hasCeiling,
                boolean singleplayer,
                WorldMetaCache meta,
                boolean paused
        ) {
        }

        private static SlotCacheEntry[] initSlotCache() {
            SlotCacheEntry[] arr = new SlotCacheEntry[SLOT_CACHE_TOTAL];
            for (int i = 0; i < arr.length; i++) {
                arr[i] = new SlotCacheEntry();
            }
            return arr;
        }

        private static void clearWorldCachesIfPopulated() {
            if (cachedIdentityPlayer == null && lastVitalsJson == null
                    && lastFullInvJson == null && lastCompactInvJson == null
                    && lastWorldJson == null) {
                return;
            }
            cachedIdentityPlayer = null;
            cachedIdentityLang = null;
            cachedPlayerName = "";
            cachedPlayerUuid = "";
            lastVitalsKey = null;
            lastVitalsModVitals = null;
            lastVitalsJson = null;
            lastFullInvPlayer = null;
            lastFullInvLang = null;
            lastFullInvSelectedGen = -1L;
            lastFullInvJson = null;
            lastCompactInvPlayer = null;
            lastCompactInvLang = null;
            lastCompactInvSelectedGen = -1L;
            lastCompactInvJson = null;
            cachedBiomeLevel = null;
            cachedWorldMetaLevel = null;
            cachedWorldMetaServerData = null;
            cachedWorldMetaConn = null;
            cachedWorldMeta = null;
            lastWorldKey = null;
            lastWorldJson = null;
            for (SlotCacheEntry e : DETAILED_SLOTS) {
                e.clear();
            }
            for (SlotCacheEntry e : COMPACT_SLOTS) {
                e.clear();
            }
        }

        private ClientCollector() {
        }

        private static Minecraft safeMinecraft() {
            try {
                return Minecraft.getInstance();
            } catch (LinkageError | RuntimeException e) {
                return null;
            }
        }

        private static Language safeLanguage() {
            try {
                return Language.getInstance();
            } catch (Throwable ignored) {
                return null;
            }
        }

        static JsonObject collectVitalsResponse(boolean includeModProbes) {
            Minecraft mc = safeMinecraft();
            if (mc == null || mc.player == null || mc.level == null) {
                clearWorldCachesIfPopulated();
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
                clearWorldCachesIfPopulated();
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
            } else {
                clearWorldCachesIfPopulated();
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
            Language lang = safeLanguage();
            Vec3 posVec = player.position();
            BlockPos bp = player.blockPosition();
            double rx = round(posVec.x, 4);
            double ry = round(posVec.y, 4);
            double rz = round(posVec.z, 4);
            double eyeY = round(player.getEyePosition().y, 4);
            int bx = bp.getX();
            int by = bp.getY();
            int bz = bp.getZ();

            Vec3 velVec = player.getDeltaMovement();
            double vx = round(velVec.x, 5);
            double vy = round(velVec.y, 5);
            double vz = round(velVec.z, 5);
            double yaw = round(player.getYRot(), 3);
            double pitch = round(player.getXRot(), 3);

            Abilities abilities = player.getAbilities();
            boolean onGround = player.onGround();
            boolean inWater = player.isInWater();
            boolean underWater = player.isUnderWater();
            boolean inLava = player.isInLava();
            boolean inPowderSnow = player.isInPowderSnow;
            boolean onFire = player.isOnFire();
            boolean sneaking = player.isShiftKeyDown();
            boolean crouching = player.isCrouching();
            boolean sprinting = player.isSprinting();
            boolean swimming = player.isSwimming();
            boolean flying = abilities != null && abilities.flying;
            boolean mayFly = player.mayFly();
            boolean invulnerable = abilities != null && abilities.invulnerable;
            boolean instabuild = abilities != null && abilities.instabuild;
            boolean gliding = player.isFallFlying();
            boolean usingItem = player.isUsingItem();
            boolean sleeping = player.isSleeping();
            boolean dead = player.isDeadOrDying();
            boolean passenger = player.isPassenger();
            int stateMask = (onGround ? 1 : 0)
                    | (inWater ? 1 << 1 : 0)
                    | (underWater ? 1 << 2 : 0)
                    | (inLava ? 1 << 3 : 0)
                    | (inPowderSnow ? 1 << 4 : 0)
                    | (onFire ? 1 << 5 : 0)
                    | (sneaking ? 1 << 6 : 0)
                    | (crouching ? 1 << 7 : 0)
                    | (sprinting ? 1 << 8 : 0)
                    | (swimming ? 1 << 9 : 0)
                    | (flying ? 1 << 10 : 0)
                    | (mayFly ? 1 << 11 : 0)
                    | (invulnerable ? 1 << 12 : 0)
                    | (instabuild ? 1 << 13 : 0)
                    | (gliding ? 1 << 14 : 0)
                    | (usingItem ? 1 << 15 : 0)
                    | (sleeping ? 1 << 16 : 0)
                    | (dead ? 1 << 17 : 0)
                    | (passenger ? 1 << 18 : 0);

            int remainingFireTicks = player.getRemainingFireTicks();
            int ticksFrozen = player.getTicksFrozen();
            String gameMode = resolveGameMode(mc, player);
            double fallDistance = round(player.fallDistance, 3);

            String vehicleId = "";
            if (passenger) {
                Entity vehicle = player.getVehicle();
                if (vehicle != null) {
                    Identifier vKey = BuiltInRegistries.ENTITY_TYPE.getKey(vehicle.getType());
                    vehicleId = vKey != null ? vKey.toString() : vehicle.getClass().getSimpleName();
                }
            }

            double health = round(player.getHealth(), 2);
            double maxHealth = round(player.getMaxHealth(), 2);
            double absorption = round(player.getAbsorptionAmount(), 2);
            int armorValue = player.getArmorValue();

            FoodData food = player.getFoodData();
            int foodLevel = food != null ? food.getFoodLevel() : 20;
            double saturation = food != null ? round(food.getSaturationLevel(), 2) : 0.0;
            boolean needsFood = food != null && food.needsFood();

            int airSupply = player.getAirSupply();
            int maxAir = player.getMaxAirSupply();
            int xpLevel = player.experienceLevel;
            double xpProgress = round(player.experienceProgress, 4);
            int totalXp = player.totalExperience;
            double attackStrengthScale = round(player.getAttackStrengthScale(0.0f), 4);

            Inventory inv = player.getInventory();
            int selectedSlot = -1;
            long selectedItemGen = 0L;
            if (inv != null) {
                selectedSlot = inv.getSelectedSlot();
                SlotCacheEntry selCache = DETAILED_SLOTS[SLOT_CACHE_SELECTED];
                selCache.updateIfDirty(inv.getSelectedItem(), selectedSlot, "selected", true, lang);
                selectedItemGen = selCache.generation;
            }

            Collection<MobEffectInstance> activeEffects = player.getActiveEffects();
            List<EffectKey> effectKeys;
            if (activeEffects == null || activeEffects.isEmpty()) {
                effectKeys = List.of();
            } else {
                effectKeys = new ArrayList<>(activeEffects.size());
                for (MobEffectInstance inst : activeEffects) {
                    if (inst != null) {
                        effectKeys.add(new EffectKey(
                                inst.getEffect(),
                                inst.getAmplifier(),
                                inst.getDuration(),
                                inst.isInfiniteDuration(),
                                inst.isAmbient(),
                                inst.isVisible()
                        ));
                    }
                }
            }

            JsonObject liveModVitals = null;
            if (includeModProbes && ModProbes.hasAnyVitalMod()) {
                liveModVitals = new JsonObject();
                liveModVitals.add("nourished", ModProbes.probeNourished(player));
                liveModVitals.add("toughAsNails", ModProbes.probeToughAsNails(player));
            }

            VitalsFingerprint key = new VitalsFingerprint(
                    player, lang,
                    rx, ry, rz, eyeY, bx, by, bz,
                    vx, vy, vz, yaw, pitch,
                    stateMask, remainingFireTicks, ticksFrozen, gameMode, fallDistance, vehicleId,
                    health, maxHealth, absorption, armorValue,
                    foodLevel, saturation, needsFood,
                    airSupply, maxAir, xpLevel, xpProgress, totalXp, attackStrengthScale,
                    selectedSlot, selectedItemGen, effectKeys, includeModProbes
            );

            if (lastVitalsJson != null && key.equals(lastVitalsKey)
                    && Objects.equals(liveModVitals, lastVitalsModVitals)) {
                return lastVitalsJson.deepCopy();
            }

            if (cachedIdentityPlayer != player || cachedIdentityLang != lang) {
                cachedIdentityPlayer = player;
                cachedIdentityLang = lang;
                cachedPlayerName = player.getName().getString();
                cachedPlayerUuid = player.getStringUUID();
            }

            JsonObject o = new JsonObject();
            o.addProperty("name", cachedPlayerName);
            o.addProperty("uuid", cachedPlayerUuid);

            JsonObject pos = new JsonObject();
            pos.addProperty("x", rx);
            pos.addProperty("y", ry);
            pos.addProperty("z", rz);
            pos.addProperty("eyeY", eyeY);
            pos.addProperty("blockX", bx);
            pos.addProperty("blockY", by);
            pos.addProperty("blockZ", bz);
            o.add("position", pos);
            o.add("pos", pos.deepCopy());
            o.addProperty("coords", formatCoords(posVec.x, posVec.y, posVec.z));

            double hSpeed = Math.hypot(velVec.x, velVec.z);
            double speed = Math.sqrt(velVec.x * velVec.x + velVec.y * velVec.y + velVec.z * velVec.z);
            JsonObject vel = new JsonObject();
            vel.addProperty("x", vx);
            vel.addProperty("y", vy);
            vel.addProperty("z", vz);
            vel.addProperty("horizontalSpeed", round(hSpeed, 5));
            vel.addProperty("speed", round(speed, 5));
            o.add("velocity", vel);

            o.addProperty("yaw", yaw);
            o.addProperty("pitch", pitch);

            o.addProperty("onGround", onGround);
            o.addProperty("inWater", inWater);
            o.addProperty("underWater", underWater);
            o.addProperty("inLava", inLava);
            o.addProperty("inPowderSnow", inPowderSnow);
            o.addProperty("onFire", onFire);
            o.addProperty("remainingFireTicks", remainingFireTicks);
            o.addProperty("ticksFrozen", ticksFrozen);

            o.addProperty("sneaking", sneaking);
            o.addProperty("crouching", crouching);
            o.addProperty("sprinting", sprinting);
            o.addProperty("swimming", swimming);
            o.addProperty("flying", flying);
            o.addProperty("mayFly", mayFly);
            o.addProperty("invulnerable", invulnerable);
            o.addProperty("instabuild", instabuild);
            o.addProperty("gliding", gliding);
            o.addProperty("usingItem", usingItem);
            o.addProperty("sleeping", sleeping);
            o.addProperty("dead", dead);
            o.addProperty("gameMode", gameMode);
            o.addProperty("fallDistance", fallDistance);

            o.addProperty("isPassenger", passenger);
            o.addProperty("vehicle", vehicleId);

            o.addProperty("health", health);
            o.addProperty("maxHealth", maxHealth);
            o.addProperty("absorption", absorption);
            o.addProperty("armorValue", armorValue);

            o.addProperty("foodLevel", foodLevel);
            o.addProperty("saturation", saturation);
            o.addProperty("needsFood", needsFood);

            o.addProperty("airSupply", airSupply);
            o.addProperty("maxAir", maxAir);
            o.addProperty("xpLevel", xpLevel);
            o.addProperty("xpProgress", xpProgress);
            o.addProperty("totalXp", totalXp);
            o.addProperty("attackStrengthScale", attackStrengthScale);

            JsonArray effects = new JsonArray();
            for (int i = 0; i < effectKeys.size(); i++) {
                EffectKey ek = effectKeys.get(i);
                JsonObject eObj = new JsonObject();
                Holder<MobEffect> holder = ek.effect();
                String id = holder != null
                        ? holder.unwrapKey()
                            .map(k -> k.identifier().toString())
                            .orElseGet(holder::getRegisteredName)
                        : "unknown";
                eObj.addProperty("id", id);
                eObj.addProperty("amplifier", ek.amplifier());
                eObj.addProperty("duration", ek.duration());
                eObj.addProperty("infinite", ek.infinite());
                eObj.addProperty("ambient", ek.ambient());
                eObj.addProperty("visible", ek.visible());
                effects.add(eObj);
            }
            o.add("effects", effects);

            if (inv != null) {
                o.addProperty("selectedSlot", selectedSlot);
                o.add("selectedItem", DETAILED_SLOTS[SLOT_CACHE_SELECTED].json.deepCopy());
            }

            if (includeModProbes) {
                if (liveModVitals != null) {
                    o.add("modVitals", liveModVitals.deepCopy());
                } else {
                    JsonObject modVitals = new JsonObject();
                    modVitals.add("nourished", ModProbes.absentProbeJson());
                    modVitals.add("toughAsNails", ModProbes.absentProbeJson());
                    o.add("modVitals", modVitals);
                }
            }

            lastVitalsKey = key;
            lastVitalsModVitals = liveModVitals;
            lastVitalsJson = o;
            return o.deepCopy();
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
            Language lang = safeLanguage();
            Inventory inv = player.getInventory();
            int selectedSlot = inv.getSelectedSlot();
            NonNullList<ItemStack> items = inv.getNonEquipmentItems();
            int totalSlots = Math.min(MAIN_INV_END, items.size());

            boolean dirty = lastFullInvJson == null
                    || player != lastFullInvPlayer
                    || lang != lastFullInvLang
                    || selectedSlot != lastFullInvSelectedSlot
                    || includeEmpty != lastFullInvIncludeEmpty
                    || includeCurios != lastFullInvIncludeCurios
                    || (includeCurios && ModProbes.isCuriosPresent());

            if (DETAILED_SLOTS[SLOT_CACHE_SELECTED].updateIfDirty(
                    inv.getSelectedItem(), selectedSlot, "selected", true, lang)
                    || DETAILED_SLOTS[SLOT_CACHE_SELECTED].generation != lastFullInvSelectedGen) {
                dirty = true;
            }
            for (int i = 0; i < totalSlots; i++) {
                if (DETAILED_SLOTS[i].updateIfDirty(items.get(i), i, null, true, lang)) {
                    dirty = true;
                }
            }
            for (int i = 0; i < ARMOR_SLOTS.length; i++) {
                if (DETAILED_SLOTS[SLOT_CACHE_ARMOR_BASE + i].updateIfDirty(
                        player.getItemBySlot(ARMOR_SLOTS[i]), -1, ARMOR_NAMES[i], true, lang)) {
                    dirty = true;
                }
            }
            if (DETAILED_SLOTS[SLOT_CACHE_OFFHAND].updateIfDirty(
                    player.getItemBySlot(EquipmentSlot.OFFHAND), Inventory.SLOT_OFFHAND, "offhand", true, lang)) {
                dirty = true;
            }

            if (!dirty) {
                return lastFullInvJson.deepCopy();
            }

            JsonObject o = new JsonObject();
            o.addProperty("selectedSlot", selectedSlot);
            o.add("selectedItem", DETAILED_SLOTS[SLOT_CACHE_SELECTED].json.deepCopy());

            JsonArray hotbar = new JsonArray();
            JsonArray main = new JsonArray();
            int usedSlots = 0;
            int nonEmptyHotbar = 0;

            for (int i = 0; i < totalSlots; i++) {
                SlotCacheEntry entry = DETAILED_SLOTS[i];
                if (!entry.empty) {
                    usedSlots++;
                    if (i < HOTBAR_SIZE) {
                        nonEmptyHotbar++;
                    }
                }
                if (entry.empty && !includeEmpty) {
                    continue;
                }
                JsonObject serialized = entry.json.deepCopy();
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
            for (int i = 0; i < ARMOR_SLOTS.length; i++) {
                SlotCacheEntry entry = DETAILED_SLOTS[SLOT_CACHE_ARMOR_BASE + i];
                if (!entry.empty) {
                    armorEquipped++;
                }
                armor.add(ARMOR_NAMES[i], entry.json.deepCopy());
            }
            o.add("armor", armor);

            SlotCacheEntry offhandEntry = DETAILED_SLOTS[SLOT_CACHE_OFFHAND];
            boolean offhandOccupied = !offhandEntry.empty;
            o.add("offhand", offhandEntry.json.deepCopy());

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

            lastFullInvPlayer = player;
            lastFullInvLang = lang;
            lastFullInvSelectedSlot = selectedSlot;
            lastFullInvSelectedGen = DETAILED_SLOTS[SLOT_CACHE_SELECTED].generation;
            lastFullInvIncludeEmpty = includeEmpty;
            lastFullInvIncludeCurios = includeCurios;
            lastFullInvJson = o;
            return o.deepCopy();
        }

        private static JsonObject collectCompactInventory(LocalPlayer player) {
            Language lang = safeLanguage();
            Inventory inv = player.getInventory();
            int selectedSlot = inv.getSelectedSlot();
            NonNullList<ItemStack> items = inv.getNonEquipmentItems();
            int totalSlots = Math.min(MAIN_INV_END, items.size());

            boolean dirty = lastCompactInvJson == null
                    || player != lastCompactInvPlayer
                    || lang != lastCompactInvLang
                    || selectedSlot != lastCompactInvSelectedSlot;

            if (COMPACT_SLOTS[SLOT_CACHE_SELECTED].updateIfDirty(
                    inv.getSelectedItem(), selectedSlot, "selected", false, lang)
                    || COMPACT_SLOTS[SLOT_CACHE_SELECTED].generation != lastCompactInvSelectedGen) {
                dirty = true;
            }
            int usedSlots = 0;
            int nonEmptyHotbar = 0;
            for (int i = 0; i < totalSlots; i++) {
                ItemStack stack = items.get(i);
                boolean nonEmpty = stack != null && !stack.isEmpty();
                if (nonEmpty) {
                    usedSlots++;
                }
                if (i < HOTBAR_SIZE) {
                    if (nonEmpty) {
                        nonEmptyHotbar++;
                    }
                    if (COMPACT_SLOTS[i].updateIfDirty(stack, i, null, false, lang)) {
                        dirty = true;
                    }
                } else {
                    SlotCacheEntry slotState = COMPACT_SLOTS[i];
                    boolean prevEmpty = slotState.initialized ? slotState.empty : true;
                    if (!slotState.initialized || prevEmpty == nonEmpty) {
                        slotState.initialized = true;
                        slotState.empty = !nonEmpty;
                        dirty = true;
                    }
                }
            }
            for (int i = 0; i < ARMOR_SLOTS.length; i++) {
                if (COMPACT_SLOTS[SLOT_CACHE_ARMOR_BASE + i].updateIfDirty(
                        player.getItemBySlot(ARMOR_SLOTS[i]), -1, ARMOR_NAMES[i], false, lang)) {
                    dirty = true;
                }
            }
            if (COMPACT_SLOTS[SLOT_CACHE_OFFHAND].updateIfDirty(
                    player.getItemBySlot(EquipmentSlot.OFFHAND), Inventory.SLOT_OFFHAND, "offhand", false, lang)) {
                dirty = true;
            }

            if (!dirty) {
                return lastCompactInvJson.deepCopy();
            }

            JsonObject o = new JsonObject();
            o.addProperty("selectedSlot", selectedSlot);
            o.add("selectedItem", COMPACT_SLOTS[SLOT_CACHE_SELECTED].json.deepCopy());

            JsonArray hotbar = new JsonArray();
            int hotbarLimit = Math.min(HOTBAR_SIZE, totalSlots);
            for (int i = 0; i < hotbarLimit; i++) {
                SlotCacheEntry entry = COMPACT_SLOTS[i];
                if (!entry.empty) {
                    hotbar.add(entry.json.deepCopy());
                }
            }
            o.add("hotbar", hotbar);

            JsonObject armor = new JsonObject();
            int armorEquipped = 0;
            for (int i = 0; i < ARMOR_SLOTS.length; i++) {
                SlotCacheEntry entry = COMPACT_SLOTS[SLOT_CACHE_ARMOR_BASE + i];
                if (!entry.empty) {
                    armorEquipped++;
                    armor.add(ARMOR_NAMES[i], entry.json.deepCopy());
                }
            }
            o.add("armor", armor);

            SlotCacheEntry offhandEntry = COMPACT_SLOTS[SLOT_CACHE_OFFHAND];
            if (!offhandEntry.empty) {
                o.add("offhand", offhandEntry.json.deepCopy());
            }

            o.addProperty("totalSlots", totalSlots);
            o.addProperty("usedSlots", usedSlots);
            o.addProperty("freeSlots", Math.max(0, totalSlots - usedSlots));
            o.addProperty("nonEmptyHotbar", nonEmptyHotbar);
            o.addProperty("armorEquipped", armorEquipped);

            lastCompactInvPlayer = player;
            lastCompactInvLang = lang;
            lastCompactInvSelectedSlot = selectedSlot;
            lastCompactInvSelectedGen = COMPACT_SLOTS[SLOT_CACHE_SELECTED].generation;
            lastCompactInvJson = o;
            return o.deepCopy();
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
            if (enchArr != null && !enchArr.isEmpty()) {
                o.add("enchantments", enchArr);
            }
            JsonArray storedArr = readEnchantments(stack.get(DataComponents.STORED_ENCHANTMENTS));
            if (storedArr != null && !storedArr.isEmpty()) {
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
            if (enchantments == null || enchantments.isEmpty()) {
                return null;
            }
            JsonArray arr = new JsonArray();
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
            Object dimKey = level.dimension();
            String dimStr;
            if (dimKey == cachedDimKey) {
                dimStr = cachedDimStr;
            } else {
                Identifier dimId = level.dimension().identifier();
                dimStr = dimId != null ? dimId.toString() : "unknown";
                cachedDimKey = dimKey;
                cachedDimStr = dimStr;
            }

            BlockPos bp = player.blockPosition();
            int bx = bp.getX();
            int by = bp.getY();
            int bz = bp.getZ();
            String biomeId;
            if (level == cachedBiomeLevel && bx == cachedBiomeX && by == cachedBiomeY && bz == cachedBiomeZ) {
                biomeId = cachedBiomeId;
            } else {
                biomeId = "unknown";
                try {
                    Holder<Biome> biome = level.getBiome(bx, by, bz);
                    if (biome != null) {
                        biomeId = biome.unwrapKey()
                                .map(k -> k.identifier().toString())
                                .orElseGet(biome::getRegisteredName);
                    }
                } catch (RuntimeException ignored) {
                }
                cachedBiomeLevel = level;
                cachedBiomeX = bx;
                cachedBiomeY = by;
                cachedBiomeZ = bz;
                cachedBiomeId = biomeId;
            }

            ChunkPos cp = player.chunkPosition();
            int cx = cp.x();
            int cz = cp.z();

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
            long gameTime = level.getGameTime();

            boolean isDay = true;
            boolean isDark = false;
            try {
                isDay = level.isBrightOutside();
                isDark = level.isDarkOutside();
            } catch (RuntimeException ignored) {
            }
            int skyDarken = level.getSkyDarken();
            boolean isRaining = level.isRaining();
            boolean isThundering = level.isThundering();
            double rainLevel = round(level.getRainLevel(1.0f), 3);
            double thunderLevel = round(level.getThunderLevel(1.0f), 3);
            String difficulty = level.getDifficulty() != null
                    ? level.getDifficulty().getSerializedName()
                    : "unknown";
            boolean difficultyLocked = level.getLevelData() != null
                    && level.getLevelData().isDifficultyLocked();
            boolean hasSkyLight = level.dimensionType() != null && level.dimensionType().hasSkyLight();
            boolean hasCeiling = level.dimensionType() != null && level.dimensionType().hasCeiling();
            boolean sp = mc.hasSingleplayerServer();
            boolean paused = mc.isPaused();

            ClientPacketListener conn = sp ? null : mc.getConnection();
            ServerData serverData = sp ? null : mc.getCurrentServer();
            if (!sp && serverData == null && conn != null) {
                serverData = conn.getServerData();
            }
            WorldMetaCache meta = cachedWorldMeta;
            if (meta == null || level != cachedWorldMetaLevel || sp != cachedWorldMetaSp
                    || serverData != cachedWorldMetaServerData || conn != cachedWorldMetaConn) {
                meta = resolveWorldMeta(mc, sp, serverData, conn, dimStr);
                cachedWorldMetaLevel = level;
                cachedWorldMetaSp = sp;
                cachedWorldMetaServerData = serverData;
                cachedWorldMetaConn = conn;
                cachedWorldMeta = meta;
            }

            WorldFingerprint key = new WorldFingerprint(
                    level, dimStr, biomeId, cx, cz, bx, by, bz,
                    dayTime, overworldTime, gameTime, isDay, isDark, skyDarken,
                    isRaining, isThundering, rainLevel, thunderLevel,
                    difficulty, difficultyLocked, hasSkyLight, hasCeiling, sp, meta, paused
            );
            if (lastWorldJson != null && key.equals(lastWorldKey)) {
                return lastWorldJson.deepCopy();
            }

            JsonObject o = new JsonObject();
            o.addProperty("dimension", dimStr);
            o.addProperty("biome", biomeId);
            o.addProperty("chunkX", cx);
            o.addProperty("chunkZ", cz);
            o.addProperty("blockX", bx);
            o.addProperty("blockY", by);
            o.addProperty("blockZ", bz);
            o.addProperty("dayTime", dayTime);
            o.addProperty("overworldTime", overworldTime);
            o.addProperty("dayTimeMod24000", Math.floorMod(dayTime, 24000L));
            o.addProperty("dayCount", Math.floorDiv(dayTime, 24000L));
            o.addProperty("gameTime", gameTime);
            o.addProperty("isDay", isDay);
            o.addProperty("isDark", isDark);
            o.addProperty("skyDarken", skyDarken);
            o.addProperty("isRaining", isRaining);
            o.addProperty("isThundering", isThundering);
            o.addProperty("rainLevel", rainLevel);
            o.addProperty("thunderLevel", thunderLevel);
            o.addProperty("difficulty", difficulty);
            o.addProperty("difficultyLocked", difficultyLocked);
            o.addProperty("hasSkyLight", hasSkyLight);
            o.addProperty("hasCeiling", hasCeiling);
            o.addProperty("singleplayer", sp);
            o.addProperty("state", sp ? "in_world_singleplayer" : "in_world_multiplayer");
            if (!meta.levelName().isEmpty()) {
                o.addProperty("levelName", meta.levelName());
            }
            if (!meta.serverName().isEmpty()) {
                o.addProperty("serverName", meta.serverName());
            }
            if (!meta.serverAddr().isEmpty()) {
                o.addProperty("serverAddress", meta.serverAddr());
            }
            if (!meta.serverLabel().isEmpty()) {
                o.addProperty("server", meta.serverLabel());
            }
            o.addProperty("worldName", meta.worldName());
            o.addProperty("paused", paused);

            lastWorldKey = key;
            lastWorldJson = o;
            return o.deepCopy();
        }

        private static WorldMetaCache resolveWorldMeta(
                Minecraft mc,
                boolean sp,
                ServerData serverData,
                ClientPacketListener conn,
                String dimStr
        ) {
            String levelName = "";
            String serverName = "";
            String serverAddr = "";
            String serverLabel = "";
            String worldName = "";
            if (sp) {
                IntegratedServer singleServer = mc.getSingleplayerServer();
                if (singleServer != null && singleServer.getWorldData() != null) {
                    levelName = safeStr(singleServer.getWorldData().getLevelName()).trim();
                    if (!levelName.isEmpty()) {
                        worldName = levelName;
                    }
                }
            } else {
                if (serverData != null) {
                    serverName = safeStr(serverData.name).trim();
                    serverAddr = safeStr(serverData.ip).trim();
                }
                if (serverAddr.isEmpty() && conn != null) {
                    serverAddr = extractRemoteAddress(conn);
                }
                serverLabel = !serverAddr.isEmpty() ? serverAddr : serverName;
                if (!serverLabel.isEmpty()) {
                    worldName = serverLabel;
                }
            }
            if (worldName.isEmpty()) {
                worldName = dimStr;
            }
            return new WorldMetaCache(levelName, serverName, serverAddr, serverLabel, worldName);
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
            Screen screen = (mc != null && mc.gui != null) ? mc.gui.screen() : null;
            Language lang = safeLanguage();
            if (screen == null) {
                if (cachedUiJson != null && cachedUiScreen == null && cachedUiWidth == 0 && cachedUiHeight == 0) {
                    return cachedUiJson.deepCopy();
                }
                JsonObject o = new JsonObject();
                o.addProperty("open", false);
                o.addProperty("screenClass", "");
                o.addProperty("simpleName", "");
                o.addProperty("title", "");
                o.addProperty("width", 0);
                o.addProperty("height", 0);
                cachedUiScreen = null;
                cachedUiTitleComp = null;
                cachedUiLang = lang;
                cachedUiWidth = 0;
                cachedUiHeight = 0;
                cachedUiJson = o;
                return o.deepCopy();
            }
            Component titleComp = null;
            try {
                titleComp = screen.getTitle();
            } catch (RuntimeException ignored) {
            }
            if (cachedUiJson != null
                    && screen == cachedUiScreen
                    && screen.width == cachedUiWidth
                    && screen.height == cachedUiHeight
                    && titleComp == cachedUiTitleComp
                    && lang == cachedUiLang) {
                return cachedUiJson.deepCopy();
            }
            JsonObject o = new JsonObject();
            o.addProperty("open", true);
            o.addProperty("screenClass", screen.getClass().getName());
            o.addProperty("simpleName", screen.getClass().getSimpleName());
            String title = "";
            if (titleComp != null) {
                try {
                    title = titleComp.getString();
                } catch (RuntimeException ignored) {
                }
            }
            o.addProperty("title", title);
            o.addProperty("width", screen.width);
            o.addProperty("height", screen.height);
            cachedUiScreen = screen;
            cachedUiTitleComp = titleComp;
            cachedUiLang = lang;
            cachedUiWidth = screen.width;
            cachedUiHeight = screen.height;
            cachedUiJson = o;
            return o.deepCopy();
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
                    if (device == cachedGpuDevice && cachedGpuInfoJson != null) {
                        gpu = cachedGpuInfoJson.deepCopy();
                    } else {
                        DeviceInfo info = device.getDeviceInfo();
                        if (info != null) {
                            gpu.addProperty("backend", safeStr(info.backendName()));
                            gpu.addProperty("name", safeStr(info.name()));
                            gpu.addProperty("vendor", safeStr(info.vendorName()));
                            gpu.addProperty("driver", safeStr(info.driverInfo()));
                            gpu.addProperty("type", info.type() != null ? info.type().toString() : "");
                        }
                        cachedGpuDevice = device;
                        cachedGpuInfoJson = gpu.deepCopy();
                    }
                }
            } catch (LinkageError | RuntimeException ignored) {
            }
            o.add("gpu", gpu);

            Screen screen = mc.gui != null ? mc.gui.screen() : null;
            if (screen == null) {
                cachedPerfScreen = null;
                cachedPerfScreenTitleComp = null;
                cachedPerfScreenClass = "";
                cachedPerfScreenSimple = "";
                cachedPerfScreenTitle = "";
                o.addProperty("activeScreen", "");
                o.addProperty("activeScreenSimple", "");
                o.addProperty("activeScreenTitle", "");
            } else {
                Language lang = safeLanguage();
                Component titleComp = null;
                try {
                    titleComp = screen.getTitle();
                } catch (RuntimeException ignored) {
                }
                if (screen != cachedPerfScreen || titleComp != cachedPerfScreenTitleComp
                        || lang != cachedPerfScreenLang) {
                    cachedPerfScreen = screen;
                    cachedPerfScreenTitleComp = titleComp;
                    cachedPerfScreenLang = lang;
                    cachedPerfScreenClass = screen.getClass().getName();
                    cachedPerfScreenSimple = screen.getClass().getSimpleName();
                    String st = "";
                    if (titleComp != null) {
                        try {
                            st = titleComp.getString();
                        } catch (RuntimeException ignored) {
                        }
                    }
                    cachedPerfScreenTitle = st;
                }
                o.addProperty("activeScreen", cachedPerfScreenClass);
                o.addProperty("activeScreenSimple", cachedPerfScreenSimple);
                o.addProperty("activeScreenTitle", cachedPerfScreenTitle);
            }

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

        private record ThirstHandles(MethodHandle getThirst, MethodHandle getHydration, MethodHandle getExhaustion) {
            static final ThirstHandles EMPTY = new ThirstHandles(null, null, null);
        }

        private static final ClassValue<ThirstHandles> THIRST_HANDLES_CACHE = new ClassValue<>() {
            @Override
            protected ThirstHandles computeValue(Class<?> cls) {
                MethodHandle thirst = findHandleObject(cls, "getThirst");
                MethodHandle hydration = findHandleObject(cls, "getHydration");
                MethodHandle exhaustion = findHandleObject(cls, "getExhaustion");
                if (thirst == null && hydration == null && exhaustion == null) {
                    return ThirstHandles.EMPTY;
                }
                return new ThirstHandles(thirst, hydration, exhaustion);
            }
        };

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

        static JsonObject absentProbeJson() {
            JsonObject out = new JsonObject();
            out.addProperty("present", false);
            return out;
        }

        static boolean hasAnyVitalMod() {
            ensureNourishedInit();
            ensureTanInit();
            return nourishedGetTotal != null || nourishedGetTrackingData != null
                    || tanGetThirst != null || tanGetTemperature != null;
        }

        static boolean isCuriosPresent() {
            ensureCuriosInit();
            return curiosGetInventory != null && curiosGetCurios != null;
        }

        private static void ensureNourishedInit() {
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
        }

        private static void ensureTanInit() {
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
        }

        private static void ensureCuriosInit() {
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
        }

        static JsonObject probeNourished(Player player) {
            ensureNourishedInit();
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

        static void populateThirstValues(Object thirst, JsonObject out) {
            if (thirst == null || out == null) {
                return;
            }
            ThirstHandles handles = THIRST_HANDLES_CACHE.get(thirst.getClass());
            if (handles == ThirstHandles.EMPTY) {
                return;
            }
            try {
                if (handles.getThirst() != null
                        && handles.getThirst().invokeExact(thirst) instanceof Number n) {
                    out.addProperty("thirst", n.intValue());
                }
                if (handles.getHydration() != null
                        && handles.getHydration().invokeExact(thirst) instanceof Number n) {
                    out.addProperty("hydration", round(n.doubleValue(), 2));
                }
                if (handles.getExhaustion() != null
                        && handles.getExhaustion().invokeExact(thirst) instanceof Number n) {
                    out.addProperty("exhaustion", round(n.doubleValue(), 2));
                }
            } catch (Throwable t) {
                out.addProperty("probeError", t.getClass().getSimpleName());
            }
        }

        static JsonObject probeToughAsNails(Player player) {
            ensureTanInit();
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
                        populateThirstValues(thirst, out);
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
            ensureCuriosInit();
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

        private static MethodHandle findHandleObject(Class<?> owner, String name) {
            try {
                Method m = owner.getMethod(name);
                m.trySetAccessible();
                return MethodHandles.lookup().unreflect(m)
                        .asType(MethodType.methodType(Object.class, Object.class));
            } catch (Throwable ignored) {
                return null;
            }
        }
    }
}
