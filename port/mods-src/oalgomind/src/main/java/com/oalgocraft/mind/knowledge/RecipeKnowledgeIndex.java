package com.oalgocraft.mind.knowledge;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.AbstractList;
import java.util.AbstractMap;
import java.util.AbstractSet;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.ConcurrentModificationException;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.NoSuchElementException;
import java.util.Objects;
import java.util.Optional;
import java.util.RandomAccess;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.BiConsumer;
import java.util.function.Consumer;
import java.util.stream.Stream;
import net.minecraft.client.Minecraft;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.util.context.ContextMap;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackTemplate;
import net.minecraft.world.item.crafting.AbstractCookingRecipe;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.item.crafting.PlacementInfo;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeManager;
import net.minecraft.world.item.crafting.RecipeMap;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.item.crafting.ShapedRecipe;
import net.minecraft.world.item.crafting.ShapelessRecipe;
import net.minecraft.world.item.crafting.SingleItemRecipe;
import net.minecraft.world.item.crafting.display.FurnaceRecipeDisplay;
import net.minecraft.world.item.crafting.display.RecipeDisplay;
import net.minecraft.world.item.crafting.display.ShapedCraftingRecipeDisplay;
import net.minecraft.world.item.crafting.display.ShapelessCraftingRecipeDisplay;
import net.minecraft.world.item.crafting.display.SlotDisplay;
import net.minecraft.world.item.crafting.display.SlotDisplayContext;
import net.minecraft.world.item.crafting.display.SmithingRecipeDisplay;
import net.minecraft.world.item.crafting.display.StonecutterRecipeDisplay;
import net.minecraft.world.level.Level;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.RecipesReceivedEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Live recipe and crafting dependency graph knowledge engine for Minecraft 26.4 / NeoForge 26.4.
 *
 * <p>Aggregates recipes from:
 * <ol>
 *   <li>Integrated singleplayer server {@link RecipeManager#getRecipes()} (full server-side set)</li>
 *   <li>Client {@link RecipesReceivedEvent#getRecipeMap()} (synced multiplayer/client subset)</li>
 *   <li>Soft-reflection JEI runtime categories ({@code mezz.jei.common.Internal}) for modded
 *       machine recipes (Create, Mekanism, AE2, Oritech, EnderIO, Powah, etc.) with zero
 *       compile-time dependency on JEI</li>
 * </ol>
 *
 * <p>Maintains immutable snapshots of {@code byOutput}, {@code byIngredient}, and {@code byType}
 * maps swapped atomically, and exposes pure static {@link #buildRecipeTree} and
 * {@link #buildIndexes} helpers that run in JUnit 5 without booting Minecraft.
 */
public final class RecipeKnowledgeIndex {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.knowledge.recipes");

    private static final int DEFAULT_RESULT_LIMIT = 20;
    private static final int MAX_RESULT_LIMIT = 200;
    private static final int DEFAULT_TYPES_LIMIT = 100;
    private static final int MAX_TYPES_LIMIT = 500;
    private static final int DEFAULT_TREE_DEPTH = 3;
    private static final int MAX_TREE_DEPTH = 10;
    private static final int DEFAULT_MAX_TREE_NODES = 512;
    private static final int MAX_TREE_NODES_CAP = 2048;

    private static final int MAX_TAG_STORE_ITEMS = 64;
    private static final int MAX_TAG_JSON_ITEMS = 32;
    private static final int MAX_TAG_INDEX_ITEMS = 256;
    private static final int MAX_SAMPLES_PER_TYPE = 5;

    private static final int MAX_JEI_RECIPES_PER_TYPE = 200;
    private static final int MAX_JEI_TOTAL_RECIPES = 6000;
    private static final int MAX_JEI_FOCUS_RECIPES_PER_TYPE = 20;
    private static final int MAX_JEI_FOCUS_TOTAL_RECIPES = 120;
    private static final long JEI_FOCUS_TIMEOUT_MS = 3500L;
    private static final long JEI_SWEEP_TIMEOUT_MS = 8000L;

    private static final int MAX_DISPLAY_RECURSION = 6;
    private static final long CACHE_TTL_MS = 120_000L;
    private static final String[] OUTPUT_METHOD_CANDIDATES = {
            "result", "getResult", "getOutput", "getResults", "getOutputs", "getResultItem"
    };
    private static final MethodHandle[] NO_OUTPUT_HANDLES = new MethodHandle[0];
    private static final Map<Class<?>, MethodHandle[]> RECIPE_OUTPUT_HANDLE_CACHE = new ConcurrentHashMap<>();
    private static final VarHandle OBJ_ARRAY_VH = MethodHandles.arrayElementVarHandle(Object[].class);

    // Immutable Gson JsonPrimitive flyweights to avoid per-node boxing/JsonPrimitive churn in toJson().
    private static final JsonPrimitive JSON_TRUE = new JsonPrimitive(Boolean.TRUE);
    private static final int JSON_INT_CACHE_MAX = 256;
    private static final JsonPrimitive[] JSON_INT_CACHE = buildJsonIntCache();
    private static final JsonPrimitive JSON_TYPE_CRAFTING = new JsonPrimitive("minecraft:crafting");
    private static final JsonPrimitive JSON_TYPE_SMELTING = new JsonPrimitive("minecraft:smelting");
    private static final JsonPrimitive JSON_TYPE_BLASTING = new JsonPrimitive("minecraft:blasting");
    private static final JsonPrimitive JSON_TYPE_SMOKING = new JsonPrimitive("minecraft:smoking");
    private static final JsonPrimitive JSON_TYPE_CAMPFIRE = new JsonPrimitive("minecraft:campfire_cooking");
    private static final JsonPrimitive JSON_TYPE_STONECUTTING = new JsonPrimitive("minecraft:stonecutting");
    private static final JsonPrimitive JSON_TYPE_SMITHING = new JsonPrimitive("minecraft:smithing");
    private static final JsonPrimitive JSON_TYPE_BREWING = new JsonPrimitive("minecraft:brewing");

    private static JsonPrimitive[] buildJsonIntCache() {
        JsonPrimitive[] arr = new JsonPrimitive[JSON_INT_CACHE_MAX + 1];
        for (int i = 0; i <= JSON_INT_CACHE_MAX; i++) {
            arr[i] = new JsonPrimitive(i);
        }
        return arr;
    }

    private static final int JSON_STR_CACHE_MASK = 511;
    private static final JsonPrimitive[] JSON_STR_CACHE = new JsonPrimitive[JSON_STR_CACHE_MASK + 1];

    private static final ThreadLocal<TreeBuildState> TREE_STATE_POOL =
            ThreadLocal.withInitial(() -> new TreeBuildState(DEFAULT_MAX_TREE_NODES, MAX_TREE_DEPTH));
    private static final ThreadLocal<RawMaterialAccumulator> RAW_ACC_POOL =
            ThreadLocal.withInitial(RawMaterialAccumulator::new);

    private static JsonPrimitive jsonString(String s) {
        if (s == null || s.isEmpty()) {
            return JSON_EMPTY_STRING;
        }
        int slot = mixHash(s.hashCode()) & JSON_STR_CACHE_MASK;
        JsonPrimitive cached = (JsonPrimitive) OBJ_ARRAY_VH.getAcquire(JSON_STR_CACHE, slot);
        if (cached != null) {
            String cs = cached.getAsString();
            if (cs == s || cs.equals(s)) {
                return cached;
            }
        }
        JsonPrimitive fresh = new JsonPrimitive(s);
        OBJ_ARRAY_VH.setRelease(JSON_STR_CACHE, slot, fresh);
        return fresh;
    }

    private static final JsonPrimitive JSON_EMPTY_STRING = new JsonPrimitive("");

    private static JsonPrimitive jsonInt(int v) {
        return (v >= 0 && v <= JSON_INT_CACHE_MAX) ? JSON_INT_CACHE[v] : new JsonPrimitive(v);
    }

    private static JsonPrimitive jsonRecipeType(String type) {
        return switch (type) {
            case "minecraft:crafting" -> JSON_TYPE_CRAFTING;
            case "minecraft:smelting" -> JSON_TYPE_SMELTING;
            case "minecraft:blasting" -> JSON_TYPE_BLASTING;
            case "minecraft:smoking" -> JSON_TYPE_SMOKING;
            case "minecraft:campfire_cooking" -> JSON_TYPE_CAMPFIRE;
            case "minecraft:stonecutting" -> JSON_TYPE_STONECUTTING;
            case "minecraft:smithing" -> JSON_TYPE_SMITHING;
            case "minecraft:brewing" -> JSON_TYPE_BREWING;
            default -> new JsonPrimitive(type);
        };
    }

    private final MindContext context;
    private final Object rebuildLock = new Object();

    private volatile RecipeIndexSnapshot baseSnapshot = RecipeIndexSnapshot.empty("none");
    private volatile RecipeIndexSnapshot mergedSnapshot = RecipeIndexSnapshot.empty("none");
    private volatile List<RecipeSummary> eventRecipes = List.of();
    private volatile Map<String, String> eventRecipeTypes = Map.of();
    private volatile List<RecipeSummary> jeiSweepRecipes = List.of();
    private volatile Map<String, TypeMeta> jeiTypeMeta = Map.of();
    private volatile boolean jeiSwept;
    private volatile long lastBaseIndexMs;
    private volatile long lastJeiSweepMs;
    private volatile boolean eventsRegistered;

    private Consumer<RecipesReceivedEvent> recipesReceivedListener;
    private Consumer<ClientPlayerNetworkEvent.LoggingOut> logoutListener;

    public RecipeKnowledgeIndex() {
        this(MindContext.get(), true, true);
    }

    public RecipeKnowledgeIndex(MindContext context, boolean registerInContext, boolean registerEvents) {
        this.context = Objects.requireNonNull(context, "context");
        if (registerInContext) {
            register();
        }
        if (registerEvents) {
            registerEvents();
        }
    }

    public static RecipeKnowledgeIndex install() {
        return install(MindContext.get());
    }

    public static RecipeKnowledgeIndex install(MindContext context) {
        return context.findService(RecipeKnowledgeIndex.class)
                .orElseGet(() -> new RecipeKnowledgeIndex(context, true, true));
    }

    public void register() {
        context.registerService(RecipeKnowledgeIndex.class, this);
        context.registerRpc("knowledge.recipes", this::handleRecipes);
        context.registerRpc("knowledge.uses", this::handleUses);
        context.registerRpc("knowledge.recipe_tree", this::handleRecipeTree);
        context.registerRpc("knowledge.recipe_types", this::handleRecipeTypes);
    }

    public void registerEvents() {
        synchronized (rebuildLock) {
            if (eventsRegistered) {
                return;
            }
            try {
                recipesReceivedListener = this::onRecipesReceived;
                logoutListener = this::onClientLogout;
                NeoForge.EVENT_BUS.addListener(RecipesReceivedEvent.class, recipesReceivedListener);
                NeoForge.EVENT_BUS.addListener(ClientPlayerNetworkEvent.LoggingOut.class, logoutListener);
                eventsRegistered = true;
                LOG.info("[oalgomind] RecipeKnowledgeIndex registered client recipe event listeners");
            } catch (LinkageError | RuntimeException e) {
                LOG.debug("[oalgomind] RecipeKnowledgeIndex running without NeoForge event bus: {}", e.toString());
            }
        }
    }

    public void unregister() {
        unregisterEvents();
    }

    public void unregisterEvents() {
        synchronized (rebuildLock) {
            if (!eventsRegistered) {
                return;
            }
            try {
                if (recipesReceivedListener != null) {
                    NeoForge.EVENT_BUS.unregister(recipesReceivedListener);
                }
                if (logoutListener != null) {
                    NeoForge.EVENT_BUS.unregister(logoutListener);
                }
            } catch (LinkageError | RuntimeException ignored) {
                // Safe shutdown if bus already torn down.
            } finally {
                recipesReceivedListener = null;
                logoutListener = null;
                eventsRegistered = false;
            }
        }
    }

    // -------------------------------------------------------------------------
    // Client Event Hooks
    // -------------------------------------------------------------------------

    private void onRecipesReceived(RecipesReceivedEvent event) {
        if (event == null) {
            return;
        }
        try {
            RecipeMap recipeMap = event.getRecipeMap();
            Map<String, String> requestedTypes = new LinkedHashMap<>();
            Set<RecipeType<?>> types = event.getRecipeTypes();
            if (types != null) {
                for (RecipeType<?> rt : types) {
                    String key = resolveRecipeTypeId(rt);
                    if (!key.isEmpty()) {
                        requestedTypes.put(key, "client_event");
                    }
                }
            }
            List<RecipeSummary> extracted = extractFromHolders(
                    recipeMap != null ? recipeMap.values() : List.of(),
                    "client_event",
                    currentDisplayContext());
            synchronized (rebuildLock) {
                eventRecipes = Collections.unmodifiableList(extracted);
                eventRecipeTypes = Collections.unmodifiableMap(requestedTypes);
                rebuildMergedLocked("client_event");
            }
            LOG.info("[oalgomind] Indexed {} recipes from RecipesReceivedEvent ({} requested types)",
                    extracted.size(), requestedTypes.size());
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to process RecipesReceivedEvent: {}", t.toString());
        }
    }

    private void onClientLogout(ClientPlayerNetworkEvent.LoggingOut event) {
        clear();
    }

    public void clear() {
        synchronized (rebuildLock) {
            baseSnapshot = RecipeIndexSnapshot.empty("none");
            mergedSnapshot = RecipeIndexSnapshot.empty("none");
            eventRecipes = List.of();
            eventRecipeTypes = Map.of();
            jeiSweepRecipes = List.of();
            jeiTypeMeta = Map.of();
            jeiSwept = false;
            lastBaseIndexMs = 0L;
            lastJeiSweepMs = 0L;
        }
    }

    // -------------------------------------------------------------------------
    // RPC Handlers
    // -------------------------------------------------------------------------

    public JsonObject handleRecipes(JsonObject params) {
        long startNs = System.nanoTime();
        String rawItem = firstNonBlank(
                JsonUtil.getString(params, "item", ""),
                JsonUtil.getString(params, "id", ""));
        if (rawItem.isBlank()) {
            return JsonUtil.err("MISSING_ITEM", "Parameter 'item' is required");
        }
        String itemId = normalizeItemId(rawItem);
        String typeFilter = normalizeTypeFilter(JsonUtil.getString(params, "type", ""));
        int limit = clamp(JsonUtil.getInt(params, "limit", DEFAULT_RESULT_LIMIT), 1, MAX_RESULT_LIMIT);
        boolean includeJei = JsonUtil.getBool(params, "includeJei", true);
        boolean refresh = JsonUtil.getBool(params, "refresh", false);

        RecipeIndexSnapshot snapshot = ensureIndexed(refresh, includeJei && refresh);
        List<RecipeSummary> baseList = snapshot.byOutput().getOrDefault(itemId, List.of());
        boolean jeiUsed = false;
        boolean jeiAvailable = JeiRecipeBridge.isAvailable();
        List<RecipeSummary> filtered;
        if (includeJei && jeiAvailable) {
            List<RecipeSummary> jeiMatches = queryJeiByFocus(itemId, true, MAX_JEI_FOCUS_TOTAL_RECIPES);
            if (!jeiMatches.isEmpty()) {
                jeiUsed = true;
                List<RecipeSummary> merged = mergeRecipeLists(baseList, jeiMatches);
                filtered = filterByType(merged, typeFilter);
                filtered.sort(RECIPE_DISPLAY_ORDER);
            } else {
                filtered = typeFilter.isEmpty() ? baseList : filterByType(baseList, typeFilter);
            }
        } else {
            // Snapshot buckets are already sorted in RECIPE_DISPLAY_ORDER.
            filtered = typeFilter.isEmpty() ? baseList : filterByType(baseList, typeFilter);
        }

        int count = Math.min(limit, filtered.size());
        JsonArray arr = new JsonArray(count);
        for (int i = 0; i < count; i++) {
            arr.add(filtered.get(i).toJson());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("item", itemId);
        if (!typeFilter.isEmpty()) {
            out.addProperty("typeFilter", typeFilter);
        }
        out.addProperty("count", count);
        out.addProperty("totalMatches", filtered.size());
        out.addProperty("source", snapshot.source() + (jeiUsed ? "+jei_focus" : ""));
        out.addProperty("jeiAvailable", jeiAvailable);
        out.add("recipes", arr);
        out.addProperty("elapsedMs", elapsedMs(startNs));
        return out;
    }

    public JsonObject handleUses(JsonObject params) {
        long startNs = System.nanoTime();
        String rawItem = firstNonBlank(
                JsonUtil.getString(params, "item", ""),
                JsonUtil.getString(params, "id", ""));
        if (rawItem.isBlank()) {
            return JsonUtil.err("MISSING_ITEM", "Parameter 'item' is required");
        }
        String lookupKey = normalizeIngredientLookupKey(rawItem);
        String typeFilter = normalizeTypeFilter(JsonUtil.getString(params, "type", ""));
        int limit = clamp(JsonUtil.getInt(params, "limit", DEFAULT_RESULT_LIMIT), 1, MAX_RESULT_LIMIT);
        boolean includeJei = JsonUtil.getBool(params, "includeJei", true);
        boolean refresh = JsonUtil.getBool(params, "refresh", false);

        RecipeIndexSnapshot snapshot = ensureIndexed(refresh, includeJei && refresh);
        List<RecipeSummary> baseList = snapshot.byIngredient().getOrDefault(lookupKey, List.of());
        boolean jeiUsed = false;
        boolean jeiAvailable = JeiRecipeBridge.isAvailable();
        List<RecipeSummary> filtered;
        if (includeJei && jeiAvailable && !lookupKey.startsWith("#")) {
            List<RecipeSummary> jeiMatches = queryJeiByFocus(lookupKey, false, MAX_JEI_FOCUS_TOTAL_RECIPES);
            if (!jeiMatches.isEmpty()) {
                jeiUsed = true;
                List<RecipeSummary> merged = mergeRecipeLists(baseList, jeiMatches);
                filtered = filterByType(merged, typeFilter);
                filtered.sort(RECIPE_DISPLAY_ORDER);
            } else {
                filtered = typeFilter.isEmpty() ? baseList : filterByType(baseList, typeFilter);
            }
        } else {
            filtered = typeFilter.isEmpty() ? baseList : filterByType(baseList, typeFilter);
        }

        int count = Math.min(limit, filtered.size());
        JsonArray arr = new JsonArray(count);
        for (int i = 0; i < count; i++) {
            arr.add(filtered.get(i).toJson());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("item", lookupKey);
        if (!typeFilter.isEmpty()) {
            out.addProperty("typeFilter", typeFilter);
        }
        out.addProperty("count", count);
        out.addProperty("totalMatches", filtered.size());
        out.addProperty("source", snapshot.source() + (jeiUsed ? "+jei_focus" : ""));
        out.addProperty("jeiAvailable", jeiAvailable);
        out.add("recipes", arr);
        out.addProperty("elapsedMs", elapsedMs(startNs));
        return out;
    }

    public JsonObject handleRecipeTree(JsonObject params) {
        long startNs = System.nanoTime();
        String rawItem = firstNonBlank(
                JsonUtil.getString(params, "item", ""),
                JsonUtil.getString(params, "id", ""));
        if (rawItem.isBlank()) {
            return JsonUtil.err("MISSING_ITEM", "Parameter 'item' is required");
        }
        String itemId = normalizeItemId(rawItem);
        int maxDepth = clamp(JsonUtil.getInt(params, "depth", DEFAULT_TREE_DEPTH), 0, MAX_TREE_DEPTH);
        int requestedCount = Math.max(1, JsonUtil.getInt(params, "count", 1));
        boolean includeJei = JsonUtil.getBool(params, "includeJei", true);
        boolean refresh = JsonUtil.getBool(params, "refresh", false);

        RecipeIndexSnapshot snapshot = ensureIndexed(refresh, includeJei && refresh);
        Map<String, List<RecipeSummary>> graph = snapshot.byOutput();
        boolean jeiAvailable = JeiRecipeBridge.isAvailable();
        if (includeJei && jeiAvailable && !graph.containsKey(itemId)) {
            // Seed missing root + immediate modded dependencies from JEI focus lookup without stalling.
            Map<String, List<RecipeSummary>> augmented = new HashMap<>(graph);
            seedTreeFromJei(itemId, Math.min(maxDepth, 2), augmented);
            graph = augmented;
        }

        TreeBuildState stats = acquireTreeState(DEFAULT_MAX_TREE_NODES, maxDepth);
        CompactRecipeMap compactGraph = (graph instanceof CompactRecipeMap crm) ? crm : null;
        RecipeTreeNode root;
        int nodeCount;
        boolean truncated;
        List<String> cycles;
        try {
            root = buildNode(itemId, requestedCount, 0, maxDepth, graph, compactGraph, stats);
            nodeCount = stats.nodeCount;
            truncated = stats.truncated;
            cycles = (stats.cycleItems == null || stats.cycleItems.isEmpty())
                    ? List.of()
                    : List.copyOf(stats.cycleItems);
        } finally {
            stats.release();
        }

        JsonObject rawJson = new JsonObject();
        writeRawMaterialsJson(root, rawJson);
        boolean hasCycles = !cycles.isEmpty();
        JsonArray cyclesJson = new JsonArray(cycles.size());
        for (int i = 0, n = cycles.size(); i < n; i++) {
            cyclesJson.add(cycles.get(i));
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("item", itemId);
        out.addProperty("count", requestedCount);
        out.addProperty("maxDepth", maxDepth);
        out.addProperty("nodeCount", nodeCount);
        out.addProperty("truncated", truncated);
        out.addProperty("cycleDetected", hasCycles);
        out.add("cycleItems", cyclesJson);
        out.add("rawMaterials", rawJson);
        out.add("tree", root.toJson());
        out.addProperty("source", snapshot.source());
        out.addProperty("jeiAvailable", jeiAvailable);
        out.addProperty("elapsedMs", elapsedMs(startNs));
        return out;
    }

    public JsonObject handleRecipeTypes(JsonObject params) {
        long startNs = System.nanoTime();
        String query = JsonUtil.getString(params, "query", "").trim().toLowerCase(Locale.ROOT);
        String sourceFilter = JsonUtil.getString(params, "source", "").trim().toLowerCase(Locale.ROOT);
        int limit = clamp(JsonUtil.getInt(params, "limit", DEFAULT_TYPES_LIMIT), 1, MAX_TYPES_LIMIT);
        boolean includeJei = JsonUtil.getBool(params, "includeJei", true);
        boolean refresh = JsonUtil.getBool(params, "refresh", false);

        RecipeIndexSnapshot snapshot = ensureIndexed(refresh, includeJei);
        List<RecipeTypeStats> allTypes = new ArrayList<>(snapshot.byType().values());
        allTypes.sort(Comparator.comparingInt(RecipeTypeStats::count).reversed()
                .thenComparing(RecipeTypeStats::type));

        JsonArray typesJson = new JsonArray(Math.min(limit, allTypes.size()));
        int matched = 0;
        for (int i = 0, n = allTypes.size(); i < n; i++) {
            RecipeTypeStats typeStats = allTypes.get(i);
            if (!query.isEmpty()) {
                boolean hit = typeStats.type().contains(query)
                        || containsIgnoreCaseAscii(typeStats.title(), query);
                if (!hit) {
                    continue;
                }
            }
            if (!sourceFilter.isEmpty() && !containsIgnoreCaseAscii(typeStats.source(), sourceFilter)) {
                continue;
            }
            matched++;
            if (typesJson.size() < limit) {
                typesJson.add(typeStats.toJson());
            }
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("totalTypes", snapshot.byType().size());
        out.addProperty("matchedTypes", matched);
        out.addProperty("returnedTypes", typesJson.size());
        out.addProperty("totalRecipes", snapshot.totalRecipes());
        out.addProperty("source", snapshot.source());
        out.addProperty("jeiAvailable", JeiRecipeBridge.isAvailable());
        out.addProperty("jeiSwept", jeiSwept);
        out.add("types", typesJson);
        out.addProperty("elapsedMs", elapsedMs(startNs));
        return out;
    }

    // -------------------------------------------------------------------------
    // Snapshot Access & Live Indexing
    // -------------------------------------------------------------------------

    public RecipeIndexSnapshot snapshot() {
        return mergedSnapshot;
    }

    public RecipeIndexSnapshot ensureIndexed(boolean forceRefresh, boolean sweepJei) {
        long now = System.currentTimeMillis();
        boolean needBase = forceRefresh
                || baseSnapshot.totalRecipes() == 0 && eventRecipes.isEmpty()
                || (now - lastBaseIndexMs) > CACHE_TTL_MS;
        boolean needJei = sweepJei
                && JeiRecipeBridge.isAvailable()
                && (forceRefresh || !jeiSwept || (now - lastJeiSweepMs) > CACHE_TTL_MS);

        if (!needBase && !needJei) {
            return mergedSnapshot;
        }

        synchronized (rebuildLock) {
            now = System.currentTimeMillis();
            if (forceRefresh
                    || baseSnapshot.totalRecipes() == 0 && eventRecipes.isEmpty()
                    || (now - lastBaseIndexMs) > CACHE_TTL_MS) {
                rebuildBaseLocked();
                lastBaseIndexMs = System.currentTimeMillis();
            }
            if (sweepJei
                    && JeiRecipeBridge.isAvailable()
                    && (forceRefresh || !jeiSwept || (now - lastJeiSweepMs) > CACHE_TTL_MS)) {
                runJeiSweepLocked();
                lastJeiSweepMs = System.currentTimeMillis();
            }
            rebuildMergedLocked(baseSnapshot.source());
            return mergedSnapshot;
        }
    }

    private void rebuildBaseLocked() {
        Minecraft mc = safeMinecraft();
        if (mc == null) {
            return;
        }
        ContextMap displayCtx = currentDisplayContext();
        IntegratedServer server = mc.getSingleplayerServer();
        if (server != null) {
            try {
                RecipeManager rm = server.getRecipeManager();
                if (rm != null) {
                    List<RecipeSummary> serverRecipes = extractFromRecipeManager(rm, displayCtx);
                    if (!serverRecipes.isEmpty()) {
                        baseSnapshot = buildIndexes(serverRecipes, Map.of(), "integrated_server");
                        LOG.info("[oalgomind] Indexed {} recipes from integrated server RecipeManager",
                                serverRecipes.size());
                        return;
                    }
                }
            } catch (Throwable t) {
                LOG.warn("[oalgomind] Failed reading integrated server RecipeManager: {}", t.toString());
            }
        }

        // Secondary fallback: JEI-captured synced client RecipeMap (works on multiplayer servers too).
        if (JeiRecipeBridge.isAvailable()) {
            try {
                RecipeMap synced = JeiRecipeBridge.getClientSyncedRecipeMap();
                if (synced != null) {
                    List<RecipeSummary> syncedRecipes = extractFromHolders(synced.values(), "jei_synced", displayCtx);
                    if (!syncedRecipes.isEmpty()) {
                        baseSnapshot = buildIndexes(syncedRecipes, Map.of(), "jei_synced");
                        LOG.info("[oalgomind] Indexed {} recipes from JEI client synced RecipeMap",
                                syncedRecipes.size());
                        return;
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] Failed reading JEI synced RecipeMap: {}", t.toString());
            }
        }

        if (!eventRecipes.isEmpty()) {
            baseSnapshot = buildIndexes(eventRecipes, toEventMeta(eventRecipeTypes), "client_event");
        }
    }

    private void runJeiSweepLocked() {
        try {
            JeiSweepResult sweep = callOnClientThread(
                    () -> JeiRecipeBridge.sweepCategories(MAX_JEI_RECIPES_PER_TYPE, MAX_JEI_TOTAL_RECIPES),
                    JEI_SWEEP_TIMEOUT_MS,
                    JeiSweepResult.EMPTY);
            if (sweep != null) {
                jeiSweepRecipes = Collections.unmodifiableList(sweep.recipes());
                jeiTypeMeta = Collections.unmodifiableMap(sweep.typeMeta());
                jeiSwept = !sweep.typeMeta().isEmpty() || !sweep.recipes().isEmpty();
                if (jeiSwept) {
                    LOG.info("[oalgomind] JEI soft-reflection sweep indexed {} categories and {} sample recipes",
                            sweep.typeMeta().size(), sweep.recipes().size());
                }
            }
        } catch (Throwable t) {
            LOG.debug("[oalgomind] JEI category sweep skipped: {}", t.toString());
        }
    }

    private void rebuildMergedLocked(String preferredSource) {
        int expectedTotal = baseSnapshot.totalRecipes() + eventRecipes.size() + jeiSweepRecipes.size();
        Map<String, RecipeSummary> dedup = LinkedHashMap.newLinkedHashMap(Math.max(16, expectedTotal));
        List<String> sources = new ArrayList<>(3);

        if (baseSnapshot.totalRecipes() > 0) {
            addAllDeduplicated(dedup, baseSnapshot.allRecipes());
            sources.add(baseSnapshot.source());
        }
        if (!eventRecipes.isEmpty()) {
            addAllDeduplicated(dedup, eventRecipes);
            if (!sources.contains("client_event")) {
                sources.add("client_event");
            }
        }
        if (!jeiSweepRecipes.isEmpty()) {
            addAllDeduplicated(dedup, jeiSweepRecipes);
            sources.add("jei");
        }

        Map<String, TypeMeta> mergedMeta = new LinkedHashMap<>(toEventMeta(eventRecipeTypes));
        for (Map.Entry<String, TypeMeta> e : jeiTypeMeta.entrySet()) {
            mergedMeta.merge(e.getKey(), e.getValue(), (existing, incoming) -> {
                String title = !existing.title().isEmpty() ? existing.title() : incoming.title();
                int count = Math.max(existing.reportedCount(), incoming.reportedCount());
                String src = existing.source().equals(incoming.source())
                        ? existing.source()
                        : existing.source() + "+" + incoming.source();
                return new TypeMeta(title, src, count);
            });
        }

        String sourceLabel = sources.isEmpty() ? (preferredSource == null ? "none" : preferredSource)
                : String.join("+", sources);
        mergedSnapshot = buildIndexes(dedup.values(), mergedMeta, sourceLabel);
    }

    private List<RecipeSummary> queryJeiByFocus(String itemId, boolean asOutput, int maxTotal) {
        ItemStack stack = createItemStack(itemId);
        if (stack == null || stack.isEmpty()) {
            return List.of();
        }
        try {
            return callOnClientThread(
                    () -> JeiRecipeBridge.queryByFocus(stack, asOutput, MAX_JEI_FOCUS_RECIPES_PER_TYPE, maxTotal),
                    JEI_FOCUS_TIMEOUT_MS,
                    List.of());
        } catch (Throwable t) {
            LOG.debug("[oalgomind] JEI focus query failed for {}: {}", itemId, t.toString());
            return List.of();
        }
    }

    private void seedTreeFromJei(String rootItemId, int maxSeedDepth, Map<String, List<RecipeSummary>> augmented) {
        Deque<String[]> queue = new ArrayDeque<>();
        Set<String> seen = new HashSet<>();
        queue.add(new String[]{rootItemId, "0"});
        seen.add(rootItemId);
        int queries = 0;
        while (!queue.isEmpty() && queries < 16) {
            String[] cur = queue.poll();
            String id = cur[0];
            int depth = Integer.parseInt(cur[1]);
            if (augmented.containsKey(id)) {
                continue;
            }
            queries++;
            List<RecipeSummary> found = queryJeiByFocus(id, true, 12);
            if (found.isEmpty()) {
                continue;
            }
            augmented.put(id, found);
            if (depth >= maxSeedDepth) {
                continue;
            }
            RecipeSummary first = found.get(0);
            for (IngredientChoice choice : first.ingredients()) {
                String next = choice.primaryItemId();
                if (!next.isEmpty() && !augmented.containsKey(next) && seen.add(next)) {
                    queue.add(new String[]{next, Integer.toString(depth + 1)});
                }
            }
        }
    }

    private <T> T callOnClientThread(ThrowingSupplier<T> action, long timeoutMs, T fallback) {
        Minecraft mc = safeMinecraft();
        if (mc == null || mc.isSameThread()) {
            try {
                return action.get();
            } catch (Throwable t) {
                LOG.debug("[oalgomind] Client-thread recipe op failed: {}", t.toString());
                return fallback;
            }
        }
        Optional<MindMainThreadExecutor> exec = context.findService(MindMainThreadExecutor.class);
        if (exec.isPresent()) {
            try {
                return exec.get().submit(action::get).get(timeoutMs, TimeUnit.MILLISECONDS);
            } catch (Throwable t) {
                LOG.debug("[oalgomind] Dispatched recipe op failed/timed out: {}", t.toString());
                return fallback;
            }
        }
        CompletableFuture<T> future = new CompletableFuture<>();
        mc.execute(() -> {
            try {
                future.complete(action.get());
            } catch (Throwable t) {
                future.completeExceptionally(t);
            }
        });
        try {
            return future.get(timeoutMs, TimeUnit.MILLISECONDS);
        } catch (Throwable t) {
            future.cancel(true);
            LOG.debug("[oalgomind] Minecraft.execute recipe op failed/timed out: {}", t.toString());
            return fallback;
        }
    }

    // -------------------------------------------------------------------------
    // MC 26.4 Recipe Extraction (Integrated Server / Client Event / RecipeMap)
    // -------------------------------------------------------------------------

    private static List<RecipeSummary> extractFromRecipeManager(RecipeManager manager, ContextMap displayCtx) {
        for (int attempt = 0; attempt < 2; attempt++) {
            try {
                Collection<RecipeHolder<?>> raw = manager.getRecipes();
                if (raw == null || raw.isEmpty()) {
                    return List.of();
                }
                List<RecipeHolder<?>> copy = new ArrayList<>(raw);
                return extractFromHolders(copy, "integrated_server", displayCtx);
            } catch (ConcurrentModificationException retry) {
                // Retry once if datapack reload swapped entries concurrently.
            }
        }
        return List.of();
    }

    private static List<RecipeSummary> extractFromHolders(
            Collection<RecipeHolder<?>> holders, String source, ContextMap displayCtx) {
        if (holders == null || holders.isEmpty()) {
            return List.of();
        }
        List<RecipeSummary> results = new ArrayList<>(holders.size());
        for (RecipeHolder<?> holder : holders) {
            if (holder == null || holder.value() == null) {
                continue;
            }
            try {
                RecipeSummary summary = extractRecipeHolder(holder, source, displayCtx);
                if (summary != null) {
                    results.add(summary);
                }
            } catch (Throwable t) {
                // Isolate malformed modded recipes so remaining recipes index cleanly.
            }
        }
        return results;
    }

    private static RecipeSummary extractRecipeHolder(RecipeHolder<?> holder, String source, ContextMap displayCtx) {
        String id = holder.id() != null && holder.id().identifier() != null
                ? holder.id().identifier().toString()
                : "";
        Recipe<?> recipe = holder.value();
        String typeId = resolveRecipeTypeId(recipe.getType());

        List<RecipeOutput> outputs = new ArrayList<>();
        List<IngredientChoice> ingredients = new ArrayList<>();
        Set<String> tags = new LinkedHashSet<>();
        String station = "";
        int width = 0;
        int height = 0;
        int durationTicks = 0;
        float experience = 0f;

        // 1. Prefer MC 26.4 RecipeDisplay API (exact structured inputs/outputs/stations).
        List<RecipeDisplay> displays = List.of();
        try {
            List<RecipeDisplay> d = recipe.display();
            if (d != null) {
                displays = d;
            }
        } catch (Throwable ignored) {
            displays = List.of();
        }

        if (!displays.isEmpty()) {
            RecipeDisplay primary = displays.get(0);
            if (primary != null) {
                station = extractFirstItemId(primary.craftingStation(), displayCtx);
                extractOutputsFromSlot(primary.result(), outputs, displayCtx);

                if (primary instanceof ShapedCraftingRecipeDisplay shaped) {
                    width = shaped.width();
                    height = shaped.height();
                    addSlotDisplaysAsIngredients(shaped.ingredients(), ingredients, tags, displayCtx);
                } else if (primary instanceof ShapelessCraftingRecipeDisplay shapeless) {
                    addSlotDisplaysAsIngredients(shapeless.ingredients(), ingredients, tags, displayCtx);
                } else if (primary instanceof FurnaceRecipeDisplay furnace) {
                    durationTicks = furnace.duration();
                    experience = furnace.experience();
                    addSingleSlotIngredient(furnace.ingredient(), ingredients, tags, displayCtx);
                } else if (primary instanceof StonecutterRecipeDisplay stonecutter) {
                    addSingleSlotIngredient(stonecutter.input(), ingredients, tags, displayCtx);
                } else if (primary instanceof SmithingRecipeDisplay smithing) {
                    addSingleSlotIngredient(smithing.template(), ingredients, tags, displayCtx);
                    addSingleSlotIngredient(smithing.base(), ingredients, tags, displayCtx);
                    addSingleSlotIngredient(smithing.addition(), ingredients, tags, displayCtx);
                }
            }
        }

        // 2. Fallback/supplement directly from concrete Recipe classes (critical for custom modded recipes).
        if (recipe instanceof ShapedRecipe shaped) {
            if (width == 0) {
                width = shaped.getWidth();
            }
            if (height == 0) {
                height = shaped.getHeight();
            }
            if (ingredients.isEmpty()) {
                for (Optional<Ingredient> opt : shaped.getIngredients()) {
                    if (opt != null && opt.isPresent()) {
                        addIngredient(opt.get(), ingredients, tags, displayCtx);
                    }
                }
            }
        } else if (recipe instanceof ShapelessRecipe shapeless) {
            if (outputs.isEmpty()) {
                addTemplateOutput(shapeless.result(), outputs);
            }
        } else if (recipe instanceof AbstractCookingRecipe cooking) {
            if (durationTicks == 0) {
                durationTicks = cooking.cookingTime();
            }
            if (experience == 0f) {
                experience = cooking.experience();
            }
        } else if (recipe instanceof SingleItemRecipe single) {
            if (ingredients.isEmpty() && single.input() != null) {
                addIngredient(single.input(), ingredients, tags, displayCtx);
            }
        }

        if (ingredients.isEmpty()) {
            try {
                PlacementInfo placement = recipe.placementInfo();
                if (placement != null && !placement.ingredients().isEmpty()) {
                    for (Ingredient ing : placement.ingredients()) {
                        addIngredient(ing, ingredients, tags, displayCtx);
                    }
                }
            } catch (Throwable ignored) {
                // Some modded recipes return null or throw on placementInfo.
            }
        }

        if (outputs.isEmpty()) {
            extractModdedRecipeOutputsReflective(recipe, outputs);
        }

        if (outputs.isEmpty() && ingredients.isEmpty()) {
            return null;
        }
        return new RecipeSummary(
                id,
                typeId,
                source,
                station,
                width,
                height,
                durationTicks,
                experience,
                Collections.unmodifiableList(outputs),
                Collections.unmodifiableList(ingredients),
                Collections.unmodifiableList(new ArrayList<>(tags)));
    }

    private static void addSlotDisplaysAsIngredients(
            List<SlotDisplay> displays,
            List<IngredientChoice> ingredients,
            Set<String> tags,
            ContextMap displayCtx) {
        if (displays == null) {
            return;
        }
        for (SlotDisplay slot : displays) {
            addSingleSlotIngredient(slot, ingredients, tags, displayCtx);
        }
    }

    private static void addSingleSlotIngredient(
            SlotDisplay slot,
            List<IngredientChoice> ingredients,
            Set<String> tags,
            ContextMap displayCtx) {
        if (slot == null) {
            return;
        }
        if (slot instanceof SlotDisplay.ItemSlotDisplay itemSlot) {
            String id = resolveItemHolderId(itemSlot.item());
            if (!id.isEmpty()) {
                ingredients.add(IngredientChoice.ofItem(id, 1));
            }
            return;
        }
        if (slot instanceof SlotDisplay.ItemStackSlotDisplay stackSlot) {
            ItemStackTemplate template = stackSlot.stack();
            if (template != null) {
                String id = resolveItemHolderId(template.item());
                if (!id.isEmpty()) {
                    ingredients.add(IngredientChoice.ofItem(id, 1));
                }
            }
            return;
        }
        List<String> itemIds = new ArrayList<>(4);
        Set<String> foundTags = new LinkedHashSet<>(2);
        collectSlotDisplayItems(slot, itemIds, foundTags, displayCtx, 0);
        if (itemIds.isEmpty() && foundTags.isEmpty()) {
            return;
        }
        tags.addAll(foundTags);
        String primaryTag = foundTags.isEmpty() ? "" : foundTags.iterator().next();
        ingredients.add(new IngredientChoice(dedupeLimited(itemIds, MAX_TAG_STORE_ITEMS), 1, primaryTag));
    }

    private static void addIngredient(
            Ingredient ingredient,
            List<IngredientChoice> ingredients,
            Set<String> tags,
            ContextMap displayCtx) {
        if (ingredient == null || ingredient.isEmpty()) {
            return;
        }
        List<String> itemIds = new ArrayList<>(4);
        Set<String> foundTags = null;
        try {
            HolderSet<Item> values = ingredient.getValues();
            if (values != null) {
                Optional<net.minecraft.tags.TagKey<Item>> keyOpt = values.unwrapKey();
                if (keyOpt.isPresent()) {
                    foundTags = new LinkedHashSet<>(2);
                    foundTags.add("#" + keyOpt.get().location());
                }
                int count = 0;
                for (Holder<Item> holder : values) {
                    if (count >= MAX_TAG_INDEX_ITEMS) {
                        break;
                    }
                    String id = resolveItemHolderId(holder);
                    if (!id.isEmpty()) {
                        itemIds.add(id);
                        count++;
                    }
                }
            }
        } catch (Throwable ignored) {
            // Fallback to SlotDisplay below.
        }
        if (itemIds.isEmpty() && (foundTags == null || foundTags.isEmpty())) {
            try {
                if (foundTags == null) {
                    foundTags = new LinkedHashSet<>(2);
                }
                collectSlotDisplayItems(ingredient.display(), itemIds, foundTags, displayCtx, 0);
            } catch (Throwable ignored) {
                // Ignore custom ingredient display errors.
            }
        }
        if (itemIds.isEmpty() && (foundTags == null || foundTags.isEmpty())) {
            return;
        }
        String primaryTag = "";
        if (foundTags != null && !foundTags.isEmpty()) {
            tags.addAll(foundTags);
            primaryTag = foundTags.iterator().next();
        }
        ingredients.add(new IngredientChoice(dedupeLimited(itemIds, MAX_TAG_STORE_ITEMS), 1, primaryTag));
    }

    private static void extractOutputsFromSlot(SlotDisplay slot, List<RecipeOutput> outputs, ContextMap displayCtx) {
        if (slot == null) {
            return;
        }
        if (slot instanceof SlotDisplay.ItemStackSlotDisplay stackSlot) {
            addTemplateOutput(stackSlot.stack(), outputs);
            return;
        }
        if (slot instanceof SlotDisplay.ItemSlotDisplay itemSlot) {
            String id = resolveItemHolderId(itemSlot.item());
            if (!id.isEmpty()) {
                outputs.add(new RecipeOutput(id, 1));
            }
            return;
        }
        if (slot instanceof SlotDisplay.Composite composite) {
            for (SlotDisplay sub : composite.contents()) {
                extractOutputsFromSlot(sub, outputs, displayCtx);
                if (!outputs.isEmpty()) {
                    return;
                }
            }
            return;
        }
        if (slot instanceof SlotDisplay.WithRemainder withRem) {
            extractOutputsFromSlot(withRem.input(), outputs, displayCtx);
            return;
        }
        if (slot instanceof SlotDisplay.OnlyWithComponent onlyWith) {
            extractOutputsFromSlot(onlyWith.source(), outputs, displayCtx);
            return;
        }
        if (displayCtx != null) {
            try {
                ItemStack first = slot.resolveForFirstStack(displayCtx);
                if (first != null && !first.isEmpty()) {
                    addStackOutput(first, outputs);
                }
            } catch (Throwable ignored) {
                // Skip non-resolvable slot display.
            }
        }
    }

    private static String extractFirstItemId(SlotDisplay slot, ContextMap displayCtx) {
        return extractFirstItemId(slot, displayCtx, 0);
    }

    private static String extractFirstItemId(SlotDisplay slot, ContextMap displayCtx, int depth) {
        if (slot == null || depth > MAX_DISPLAY_RECURSION) {
            return "";
        }
        if (slot instanceof SlotDisplay.ItemSlotDisplay itemSlot) {
            return resolveItemHolderId(itemSlot.item());
        }
        if (slot instanceof SlotDisplay.ItemStackSlotDisplay stackSlot) {
            ItemStackTemplate template = stackSlot.stack();
            return template != null ? resolveItemHolderId(template.item()) : "";
        }
        if (slot instanceof SlotDisplay.TagSlotDisplay tagSlot) {
            HolderSet<Item> holderSet = tagSlot.tag();
            if (holderSet != null) {
                for (Holder<Item> holder : holderSet) {
                    String id = resolveItemHolderId(holder);
                    if (!id.isEmpty()) {
                        return id;
                    }
                }
            }
            return "";
        }
        if (slot instanceof SlotDisplay.Composite composite) {
            for (SlotDisplay sub : composite.contents()) {
                String id = extractFirstItemId(sub, displayCtx, depth + 1);
                if (!id.isEmpty()) {
                    return id;
                }
            }
            return "";
        }
        if (slot instanceof SlotDisplay.WithRemainder withRem) {
            return extractFirstItemId(withRem.input(), displayCtx, depth + 1);
        }
        if (slot instanceof SlotDisplay.OnlyWithComponent onlyWith) {
            return extractFirstItemId(onlyWith.source(), displayCtx, depth + 1);
        }
        if (displayCtx != null) {
            try {
                ItemStack first = slot.resolveForFirstStack(displayCtx);
                if (first != null && !first.isEmpty()) {
                    return resolveItemId(first.getItem());
                }
            } catch (Throwable ignored) {
                // Ignore custom SlotDisplay resolve errors.
            }
        }
        return "";
    }

    private static void collectSlotDisplayItems(
            SlotDisplay slot,
            List<String> itemIds,
            Set<String> tags,
            ContextMap displayCtx,
            int depth) {
        if (slot == null || depth > MAX_DISPLAY_RECURSION || itemIds.size() >= MAX_TAG_INDEX_ITEMS) {
            return;
        }
        if (slot instanceof SlotDisplay.ItemSlotDisplay itemSlot) {
            String id = resolveItemHolderId(itemSlot.item());
            if (!id.isEmpty()) {
                itemIds.add(id);
            }
        } else if (slot instanceof SlotDisplay.ItemStackSlotDisplay stackSlot) {
            ItemStackTemplate template = stackSlot.stack();
            if (template != null) {
                String id = resolveItemHolderId(template.item());
                if (!id.isEmpty()) {
                    itemIds.add(id);
                }
            }
        } else if (slot instanceof SlotDisplay.TagSlotDisplay tagSlot) {
            HolderSet<Item> holderSet = tagSlot.tag();
            if (holderSet != null) {
                holderSet.unwrapKey().ifPresent(key -> tags.add("#" + key.location()));
                for (Holder<Item> holder : holderSet) {
                    if (itemIds.size() >= MAX_TAG_INDEX_ITEMS) {
                        break;
                    }
                    String id = resolveItemHolderId(holder);
                    if (!id.isEmpty()) {
                        itemIds.add(id);
                    }
                }
            }
        } else if (slot instanceof SlotDisplay.Composite composite) {
            for (SlotDisplay sub : composite.contents()) {
                collectSlotDisplayItems(sub, itemIds, tags, displayCtx, depth + 1);
                if (itemIds.size() >= MAX_TAG_INDEX_ITEMS) {
                    break;
                }
            }
        } else if (slot instanceof SlotDisplay.WithRemainder withRem) {
            collectSlotDisplayItems(withRem.input(), itemIds, tags, displayCtx, depth + 1);
        } else if (slot instanceof SlotDisplay.OnlyWithComponent onlyWith) {
            collectSlotDisplayItems(onlyWith.source(), itemIds, tags, displayCtx, depth + 1);
        } else if (displayCtx != null) {
            try {
                List<ItemStack> stacks = slot.resolveForStacks(displayCtx);
                for (ItemStack s : stacks) {
                    if (s != null && !s.isEmpty()) {
                        String id = resolveItemId(s.getItem());
                        if (!id.isEmpty()) {
                            itemIds.add(id);
                        }
                    }
                    if (itemIds.size() >= MAX_TAG_INDEX_ITEMS) {
                        break;
                    }
                }
            } catch (Throwable ignored) {
                // Ignore custom SlotDisplay resolve errors.
            }
        }
    }

    private static void extractModdedRecipeOutputsReflective(Recipe<?> recipe, List<RecipeOutput> outputs) {
        MethodHandle[] handles = RECIPE_OUTPUT_HANDLE_CACHE.computeIfAbsent(recipe.getClass(), cls -> {
            MethodHandles.Lookup lookup = MethodHandles.publicLookup();
            List<MethodHandle> found = null;
            for (String name : OUTPUT_METHOD_CANDIDATES) {
                try {
                    Method m = cls.getMethod(name);
                    if (m.getParameterCount() != 0) {
                        continue;
                    }
                    if (found == null) {
                        found = new ArrayList<>(2);
                    }
                    found.add(lookup.unreflect(m));
                } catch (ReflectiveOperationException ignored) {
                    // Try next candidate name.
                }
            }
            return found == null ? NO_OUTPUT_HANDLES : found.toArray(MethodHandle[]::new);
        });
        for (MethodHandle handle : handles) {
            try {
                Object val = handle.invoke(recipe);
                if (val instanceof ItemStack stack && !stack.isEmpty()) {
                    addStackOutput(stack, outputs);
                    return;
                }
                if (val instanceof ItemStackTemplate template) {
                    addTemplateOutput(template, outputs);
                    if (!outputs.isEmpty()) {
                        return;
                    }
                }
                if (val instanceof Collection<?> col) {
                    for (Object elem : col) {
                        if (elem instanceof ItemStack s && !s.isEmpty()) {
                            addStackOutput(s, outputs);
                        } else if (elem instanceof ItemStackTemplate t) {
                            addTemplateOutput(t, outputs);
                        }
                    }
                    if (!outputs.isEmpty()) {
                        return;
                    }
                }
            } catch (Throwable ignored) {
                // Try next cached candidate handle.
            }
        }
    }

    private static void addTemplateOutput(ItemStackTemplate template, List<RecipeOutput> outputs) {
        if (template == null) {
            return;
        }
        String id = resolveItemHolderId(template.item());
        if (!id.isEmpty() && !id.equals("minecraft:air")) {
            outputs.add(new RecipeOutput(id, Math.max(1, template.count())));
        }
    }

    private static void addStackOutput(ItemStack stack, List<RecipeOutput> outputs) {
        if (stack == null || stack.isEmpty()) {
            return;
        }
        String id = resolveItemId(stack.getItem());
        if (!id.isEmpty() && !id.equals("minecraft:air")) {
            outputs.add(new RecipeOutput(id, Math.max(1, stack.getCount())));
        }
    }

    private static String resolveRecipeTypeId(RecipeType<?> type) {
        if (type == null) {
            return "unknown";
        }
        try {
            Identifier key = BuiltInRegistries.RECIPE_TYPE.getKey(type);
            if (key != null) {
                return key.toString();
            }
        } catch (Throwable ignored) {
            // Fall through to toString().
        }
        String fallback = type.toString();
        return fallback == null || fallback.isBlank() ? "unknown" : fallback.trim().toLowerCase(Locale.ROOT);
    }

    private static String resolveItemHolderId(Holder<Item> holder) {
        if (holder == null) {
            return "";
        }
        try {
            Optional<String> fromKey = holder.unwrapKey().map(k -> k.identifier().toString());
            if (fromKey.isPresent()) {
                return fromKey.get();
            }
            return resolveItemId(holder.value());
        } catch (Throwable ignored) {
            return "";
        }
    }

    private static String resolveItemId(Item item) {
        if (item == null) {
            return "";
        }
        try {
            Identifier id = BuiltInRegistries.ITEM.getKey(item);
            return id != null ? id.toString() : "";
        } catch (Throwable ignored) {
            return "";
        }
    }

    private static ItemStack createItemStack(String itemId) {
        try {
            Identifier id = Identifier.tryParse(itemId);
            if (id == null || !BuiltInRegistries.ITEM.containsKey(id)) {
                return null;
            }
            Item item = BuiltInRegistries.ITEM.getValue(id);
            return item == null ? null : new ItemStack(item, 1);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static ContextMap currentDisplayContext() {
        Minecraft mc = safeMinecraft();
        if (mc == null) {
            return null;
        }
        Level level = mc.level;
        if (level == null && mc.getSingleplayerServer() != null) {
            level = mc.getSingleplayerServer().overworld();
        }
        if (level == null) {
            return null;
        }
        try {
            return SlotDisplayContext.fromLevel(level);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static Minecraft safeMinecraft() {
        try {
            return Minecraft.getInstance();
        } catch (LinkageError | RuntimeException ignored) {
            return null;
        }
    }

    // -------------------------------------------------------------------------
    // Pure Static Indexer & Cycle-Safe Recipe Tree Resolver (Unit-Testable)
    // -------------------------------------------------------------------------

    /**
     * Pure static builder producing immutable {@code byOutput}, {@code byIngredient}, and
     * {@code byType} maps from a collection of {@link RecipeSummary} objects without touching
     * Minecraft runtime state.
     */
    public static RecipeIndexSnapshot buildIndexes(Collection<RecipeSummary> recipes) {
        return buildIndexes(recipes, Map.of(), "custom");
    }

    public static RecipeIndexSnapshot buildIndexes(
            Collection<RecipeSummary> recipes,
            Map<String, TypeMeta> extraTypeMeta,
            String source) {
        String sourceLabel = (source == null || source.isBlank()) ? "unknown" : source;
        boolean hasExtraMeta = extraTypeMeta != null && !extraTypeMeta.isEmpty();
        if ((recipes == null || recipes.isEmpty()) && !hasExtraMeta) {
            return RecipeIndexSnapshot.empty(sourceLabel);
        }

        // 1. Single-pass deduplication into flat array with open-addressed (type, id) hash table.
        int incomingSize = recipes != null ? recipes.size() : 0;
        RecipeSummary[] allArr;
        if (incomingSize == 0) {
            allArr = EMPTY_RECIPES;
        } else {
            RecipeSummary[] allBuf = new RecipeSummary[incomingSize];
            int allCount = 0;
            int dedupCap = tableSizeFor(incomingSize);
            int[] dedupSlots = new int[dedupCap];
            int dedupMask = dedupCap - 1;
            Map<String, Integer> anonDedup = null;

            if (recipes instanceof List<RecipeSummary> list && recipes instanceof RandomAccess) {
                for (int i = 0; i < incomingSize; i++) {
                    RecipeSummary r = list.get(i);
                    if (r == null) {
                        continue;
                    }
                    String id = r.id();
                    if (!id.isEmpty()) {
                        String type = r.type();
                        int slot = mixHash(id.hashCode() ^ (type.hashCode() * 31)) & dedupMask;
                        while (true) {
                            int cur = dedupSlots[slot];
                            if (cur == 0) {
                                allBuf[allCount] = r;
                                dedupSlots[slot] = allCount + 1;
                                allCount++;
                                break;
                            }
                            RecipeSummary existing = allBuf[cur - 1];
                            if (existing.id().equals(id) && existing.type().equals(type)) {
                                if (r.richness() > existing.richness()) {
                                    allBuf[cur - 1] = r;
                                }
                                break;
                            }
                            slot = (slot + 1) & dedupMask;
                        }
                    } else {
                        if (anonDedup == null) {
                            anonDedup = new HashMap<>(8);
                        }
                        String key = r.dedupeKey();
                        Integer prevIdx = anonDedup.get(key);
                        if (prevIdx == null) {
                            anonDedup.put(key, allCount);
                            allBuf[allCount++] = r;
                        } else if (r.richness() > allBuf[prevIdx].richness()) {
                            allBuf[prevIdx] = r;
                        }
                    }
                }
            } else {
                for (RecipeSummary r : recipes) {
                    if (r == null) {
                        continue;
                    }
                    String id = r.id();
                    if (!id.isEmpty()) {
                        String type = r.type();
                        int slot = mixHash(id.hashCode() ^ (type.hashCode() * 31)) & dedupMask;
                        while (true) {
                            int cur = dedupSlots[slot];
                            if (cur == 0) {
                                allBuf[allCount] = r;
                                dedupSlots[slot] = allCount + 1;
                                allCount++;
                                break;
                            }
                            RecipeSummary existing = allBuf[cur - 1];
                            if (existing.id().equals(id) && existing.type().equals(type)) {
                                if (r.richness() > existing.richness()) {
                                    allBuf[cur - 1] = r;
                                }
                                break;
                            }
                            slot = (slot + 1) & dedupMask;
                        }
                    } else {
                        if (anonDedup == null) {
                            anonDedup = new HashMap<>(8);
                        }
                        String key = r.dedupeKey();
                        Integer prevIdx = anonDedup.get(key);
                        if (prevIdx == null) {
                            anonDedup.put(key, allCount);
                            allBuf[allCount++] = r;
                        } else if (r.richness() > allBuf[prevIdx].richness()) {
                            allBuf[prevIdx] = r;
                        }
                    }
                }
            }
            allArr = (allCount == 0) ? EMPTY_RECIPES
                    : (allCount == allBuf.length ? allBuf : Arrays.copyOf(allBuf, allCount));
        }

        // 2. Single-pass build of pre-sized byOutput (CompactRecipeMap) and byType buckets.
        //    byIngredient + tagId->items inverted indices are built lazily on first access.
        CompactRecipeMapBuilder byOutputBuilder = new CompactRecipeMapBuilder(Math.max(16, allArr.length));
        Map<String, MutableTypeBucket> byTypeMut = HashMap.newHashMap(
                hasExtraMeta ? Math.max(16, extraTypeMeta.size() + 8) : 16);

        for (int i = 0, len = allArr.length; i < len; i++) {
            RecipeSummary r = allArr[i];
            String typeKey = r.type(); // Already normalized in RecipeSummary constructor.
            MutableTypeBucket bucket = byTypeMut.get(typeKey);
            if (bucket == null) {
                bucket = new MutableTypeBucket(typeKey, "", r.source());
                byTypeMut.put(typeKey, bucket);
            }
            bucket.record(r);

            List<RecipeOutput> outputs = r.outputs();
            int outLen = outputs.size();
            if (outLen == 1) {
                String outId = outputs.get(0).itemId(); // Already normalized in RecipeOutput constructor.
                if (!outId.isEmpty()) {
                    byOutputBuilder.add(outId, r);
                }
            } else {
                for (int j = 0; j < outLen; j++) {
                    String outId = outputs.get(j).itemId();
                    if (!outId.isEmpty()) {
                        byOutputBuilder.add(outId, r);
                    }
                }
            }
        }

        if (hasExtraMeta) {
            for (Map.Entry<String, TypeMeta> entry : extraTypeMeta.entrySet()) {
                String typeKey = normalizeTypeId(entry.getKey());
                TypeMeta meta = entry.getValue();
                MutableTypeBucket bucket = byTypeMut.get(typeKey);
                if (bucket == null) {
                    bucket = new MutableTypeBucket(typeKey, meta.title(), meta.source());
                    byTypeMut.put(typeKey, bucket);
                }
                bucket.mergeMeta(meta);
            }
        }

        Map<String, List<RecipeSummary>> byOutput = byOutputBuilder.size() == 0
                ? Map.of()
                : byOutputBuilder.freeze();
        Map<String, List<RecipeSummary>> byIngredient = allArr.length == 0
                ? Map.of()
                : new LazyInvertedRecipeMap(allArr);

        Map<String, RecipeTypeStats> byType;
        if (byTypeMut.isEmpty()) {
            byType = Map.of();
        } else {
            MutableTypeBucket[] typeArr = byTypeMut.values().toArray(new MutableTypeBucket[0]);
            Arrays.sort(typeArr, Comparator.comparing(b -> b.type));
            Map<String, RecipeTypeStats> sortedByType = LinkedHashMap.newLinkedHashMap(typeArr.length);
            for (MutableTypeBucket b : typeArr) {
                sortedByType.put(b.type, b.freeze());
            }
            byType = Collections.unmodifiableMap(sortedByType);
        }

        List<RecipeSummary> allList = allArr.length == 0 ? List.of() : new FixedList<>(allArr);
        return new RecipeIndexSnapshot(
                sourceLabel,
                allArr.length,
                allList,
                byOutput,
                byIngredient,
                byType);
    }

    /**
     * Pure static, cycle-safe recursive crafting dependency resolver (no Minecraft runtime needed).
     *
     * @param targetItem target item ID (auto-prefixed with {@code minecraft:} when no colon is present)
     * @param byOutput   map of {@code itemId -> List<RecipeSummary>}
     * @param maxDepth   maximum expansion depth ({@code 0} inspects only the root node)
     */
    public static RecipeTreeNode buildRecipeTree(
            String targetItem,
            Map<String, List<RecipeSummary>> byOutput,
            int maxDepth) {
        return buildRecipeTree(targetItem, 1, byOutput, maxDepth, DEFAULT_MAX_TREE_NODES);
    }

    public static RecipeTreeNode buildRecipeTree(
            String targetItem,
            int requestedCount,
            Map<String, List<RecipeSummary>> byOutput,
            int maxDepth) {
        return buildRecipeTree(targetItem, requestedCount, byOutput, maxDepth, DEFAULT_MAX_TREE_NODES);
    }

    public static RecipeTreeNode buildRecipeTree(
            String targetItem,
            int requestedCount,
            Map<String, List<RecipeSummary>> byOutput,
            int maxDepth,
            int maxNodes) {
        String normalizedTarget = normalizeItemId(targetItem);
        int safeCount = Math.max(1, requestedCount);
        int safeDepth = clamp(maxDepth, 0, MAX_TREE_DEPTH);
        int safeMaxNodes = clamp(maxNodes, 1, MAX_TREE_NODES_CAP);
        Map<String, List<RecipeSummary>> safeGraph = byOutput != null ? byOutput : Map.of();
        CompactRecipeMap compactGraph = (safeGraph instanceof CompactRecipeMap crm) ? crm : null;
        TreeBuildState state = acquireTreeState(safeMaxNodes, safeDepth);
        try {
            return buildNode(normalizedTarget, safeCount, 0, safeDepth, safeGraph, compactGraph, state);
        } finally {
            state.release();
        }
    }

    private static TreeBuildState acquireTreeState(int maxNodes, int maxDepth) {
        TreeBuildState pooled = TREE_STATE_POOL.get();
        if (!pooled.inUse && pooled.visitingStack.length > maxDepth) {
            pooled.reset(maxNodes);
            return pooled;
        }
        TreeBuildState fresh = new TreeBuildState(maxNodes, maxDepth);
        fresh.inUse = true;
        return fresh;
    }

    private static RecipeTreeNode buildNode(
            String itemId,
            int requiredCount,
            int depth,
            int maxDepth,
            Map<String, List<RecipeSummary>> byOutput,
            CompactRecipeMap compactGraph,
            TreeBuildState state) {
        state.nodeCount++;
        if (itemId == null || itemId.isEmpty()) {
            return new RecipeTreeNode("", requiredCount, depth, false, false, true,
                    "", "", 0, 0, List.of());
        }
        if (state.isVisiting(itemId)) {
            state.recordCycle(itemId);
            return new RecipeTreeNode(itemId, requiredCount, depth, true, false, false,
                    "", "", 0, 0, List.of());
        }

        RecipeSummary chosen;
        if (compactGraph != null) {
            Object raw = compactGraph.getRawForTree(itemId);
            if (raw == null) {
                return new RecipeTreeNode(itemId, requiredCount, depth, false, false, true,
                        "", "", 0, 0, List.of());
            }
            if (raw instanceof RecipeSummary single) {
                chosen = single;
            } else if (raw instanceof RecipeBucket bucket) {
                chosen = selectBestRecipeFromArray(itemId, bucket.items, bucket.size, state);
            } else {
                @SuppressWarnings("unchecked")
                List<RecipeSummary> list = (List<RecipeSummary>) raw;
                chosen = selectBestRecipe(itemId, list, state);
            }
        } else {
            List<RecipeSummary> candidates = byOutput.get(itemId);
            if (candidates == null || candidates.isEmpty()) {
                return new RecipeTreeNode(itemId, requiredCount, depth, false, false, true,
                        "", "", 0, 0, List.of());
            }
            chosen = selectBestRecipe(itemId, candidates, state);
        }

        if (chosen == null || chosen.ingredients().isEmpty()) {
            return new RecipeTreeNode(itemId, requiredCount, depth, false, false, true,
                    chosen != null ? chosen.id() : "",
                    chosen != null ? chosen.type() : "",
                    chosen != null ? chosen.outputCountFor(itemId) : 0,
                    0,
                    List.of());
        }

        int outCount = Math.max(1, chosen.outputCountFor(itemId));
        int batches = ceilDivSafe(requiredCount, outCount);

        if (depth >= maxDepth) {
            return new RecipeTreeNode(itemId, requiredCount, depth, false, true, false,
                    chosen.id(), chosen.type(), outCount, batches, List.of());
        }
        if (state.nodeCount >= state.maxNodes) {
            state.truncated = true;
            return new RecipeTreeNode(itemId, requiredCount, depth, false, true, false,
                    chosen.id(), chosen.type(), outCount, batches, List.of());
        }

        List<IngredientChoice> ingredients = chosen.ingredients();
        int ingLen = ingredients.size();

        // Fast path for single-ingredient recipes: zero scratch stack or array churn.
        if (ingLen == 1) {
            IngredientChoice singleChoice = ingredients.get(0);
            String ingId = pickPreferredIngredient(singleChoice, state, byOutput, compactGraph);
            if (ingId.isEmpty()) {
                return new RecipeTreeNode(itemId, requiredCount, depth, false, false, false,
                        chosen.id(), chosen.type(), outCount, batches, List.of());
            }
            int childRequired = saturatingMul(Math.max(1, singleChoice.count()), batches);
            state.pushVisiting(itemId);
            RecipeTreeNode child;
            try {
                child = buildNode(ingId, childRequired, depth + 1, maxDepth, byOutput, compactGraph, state);
            } finally {
                state.popVisiting();
            }
            return new RecipeTreeNode(itemId, requiredCount, depth, false, false, false,
                    chosen.id(), chosen.type(), outCount, batches, List.of(child));
        }

        // Aggregate duplicate ingredients directly in TreeBuildState's reusable flat scratch stack.
        int base = state.scratchTop;
        state.ensureScratchCapacity(base + ingLen);
        String[] sIds = state.scratchIds;
        int[] sCounts = state.scratchCounts;
        int unique = 0;
        for (int i = 0; i < ingLen; i++) {
            IngredientChoice choice = ingredients.get(i);
            String ingId = pickPreferredIngredient(choice, state, byOutput, compactGraph);
            if (ingId.isEmpty()) {
                continue;
            }
            int qty = Math.max(1, choice.count());
            int found = -1;
            for (int u = 0; u < unique; u++) {
                String existing = sIds[base + u];
                if (existing == ingId || existing.equals(ingId)) {
                    found = u;
                    break;
                }
            }
            if (found >= 0) {
                sCounts[base + found] = saturatingAdd(sCounts[base + found], qty);
            } else {
                sIds[base + unique] = ingId;
                sCounts[base + unique] = qty;
                unique++;
            }
        }

        state.scratchTop = base + unique;
        state.pushVisiting(itemId);
        List<RecipeTreeNode> children;
        try {
            if (unique == 0) {
                children = List.of();
            } else if (unique == 1) {
                int childRequired = saturatingMul(state.scratchCounts[base], batches);
                children = List.of(buildNode(
                        state.scratchIds[base], childRequired, depth + 1, maxDepth, byOutput, compactGraph, state));
            } else {
                RecipeTreeNode[] childArr = new RecipeTreeNode[unique];
                int built = 0;
                for (int u = 0; u < unique; u++) {
                    if (state.nodeCount >= state.maxNodes) {
                        state.truncated = true;
                        break;
                    }
                    // Re-read state arrays in case a deeper recursive frame grew the scratch stack.
                    String cid = state.scratchIds[base + u];
                    int cqty = state.scratchCounts[base + u];
                    int childRequired = saturatingMul(cqty, batches);
                    childArr[built++] = buildNode(
                            cid, childRequired, depth + 1, maxDepth, byOutput, compactGraph, state);
                }
                if (built == 0) {
                    children = List.of();
                } else if (built == 1) {
                    children = List.of(childArr[0]);
                } else if (built == childArr.length) {
                    children = new FixedList<>(childArr);
                } else {
                    children = new FixedList<>(Arrays.copyOf(childArr, built));
                }
            }
        } finally {
            state.popVisiting();
            state.scratchTop = base;
        }

        return new RecipeTreeNode(
                itemId,
                requiredCount,
                depth,
                false,
                false,
                false,
                chosen.id(),
                chosen.type(),
                outCount,
                batches,
                children);
    }

    private static RecipeSummary selectBestRecipe(
            String targetItem,
            List<RecipeSummary> candidates,
            TreeBuildState state) {
        int n = candidates.size();
        if (n == 1) {
            return candidates.get(0);
        }
        RecipeSummary best = null;
        int bestScore = Integer.MAX_VALUE;
        for (int i = 0; i < n; i++) {
            RecipeSummary r = candidates.get(i);
            if (r == null) {
                continue;
            }
            int score = scoreCandidateRecipe(r, targetItem, state);
            if (best == null
                    || score < bestScore
                    || (score == bestScore && r.id().compareTo(best.id()) < 0)) {
                best = r;
                bestScore = score;
            }
        }
        return best;
    }

    private static RecipeSummary selectBestRecipeFromArray(
            String targetItem,
            RecipeSummary[] candidates,
            int count,
            TreeBuildState state) {
        if (count == 1) {
            return candidates[0];
        }
        RecipeSummary best = null;
        int bestScore = Integer.MAX_VALUE;
        for (int i = 0; i < count; i++) {
            RecipeSummary r = candidates[i];
            if (r == null) {
                continue;
            }
            int score = scoreCandidateRecipe(r, targetItem, state);
            if (best == null
                    || score < bestScore
                    || (score == bestScore && r.id().compareTo(best.id()) < 0)) {
                best = r;
                bestScore = score;
            }
        }
        return best;
    }

    private static int scoreCandidateRecipe(RecipeSummary r, String targetItem, TreeBuildState state) {
        boolean referencesAncestor = false;
        List<IngredientChoice> ings = r.ingredients();
        int ingSize = ings.size();
        for (int j = 0; j < ingSize; j++) {
            String p = ings.get(j).primaryItemId();
            if (p.equals(targetItem) || state.isVisiting(p)) {
                referencesAncestor = true;
                break;
            }
        }
        int score = referencesAncestor ? 10_000 : 0;
        score += recipeTypePriority(r.type()) * 100;
        if ("jei".equals(r.source())) {
            score += 50;
        }
        score += Math.min(40, ingSize);
        return score;
    }

    private static String pickPreferredIngredient(
            IngredientChoice choice,
            TreeBuildState state,
            Map<String, List<RecipeSummary>> byOutput,
            CompactRecipeMap compactGraph) {
        List<String> ids = choice.itemIds();
        int n = ids.size();
        if (n == 0) {
            return choice.tag();
        }
        if (n == 1) {
            return ids.get(0);
        }
        // Single pass: prefer first non-visiting vanilla/base item, else first non-visiting, else ids[0].
        String firstFallback = ids.get(0);
        String firstNonVisiting = null;
        for (int i = 0; i < n; i++) {
            String norm = ids.get(i);
            if (!norm.isEmpty() && !state.isVisiting(norm)) {
                boolean hasRecipe = compactGraph != null
                        ? compactGraph.containsKey(norm)
                        : byOutput.containsKey(norm);
                if (norm.startsWith("minecraft:") || !hasRecipe) {
                    return norm;
                }
                if (firstNonVisiting == null) {
                    firstNonVisiting = norm;
                }
            }
        }
        return firstNonVisiting != null ? firstNonVisiting : (firstFallback != null ? firstFallback : "");
    }

    /**
     * Sums leaf {@code baseMaterial} requirements across a resolved {@link RecipeTreeNode}.
     */
    public static Map<String, Integer> collectRawMaterials(RecipeTreeNode root) {
        if (root == null) {
            return Map.of();
        }
        RawMaterialAccumulator acc = acquireRawAccumulator();
        try {
            accumulateRaw(root, acc);
            return acc.freezeSorted();
        } finally {
            acc.release();
        }
    }

    private static void writeRawMaterialsJson(RecipeTreeNode root, JsonObject out) {
        if (root == null) {
            return;
        }
        RawMaterialAccumulator acc = acquireRawAccumulator();
        try {
            accumulateRaw(root, acc);
            acc.writeSortedToJson(out);
        } finally {
            acc.release();
        }
    }

    private static RawMaterialAccumulator acquireRawAccumulator() {
        RawMaterialAccumulator pooled = RAW_ACC_POOL.get();
        if (!pooled.inUse) {
            pooled.reset();
            return pooled;
        }
        RawMaterialAccumulator fresh = new RawMaterialAccumulator();
        fresh.inUse = true;
        return fresh;
    }

    private static void accumulateRaw(RecipeTreeNode node, RawMaterialAccumulator acc) {
        List<RecipeTreeNode> children = node.children();
        int n = children.size();
        if (n == 0) {
            if ((node.baseMaterial() || node.depthLimited()) && !node.cycle() && !node.itemId().isEmpty()) {
                acc.add(node.itemId(), node.requiredCount());
            }
            return;
        }
        for (int i = 0; i < n; i++) {
            accumulateRaw(children.get(i), acc);
        }
    }

    public static boolean containsCycle(RecipeTreeNode root) {
        if (root == null) {
            return false;
        }
        if (root.cycle()) {
            return true;
        }
        List<RecipeTreeNode> children = root.children();
        for (int i = 0, n = children.size(); i < n; i++) {
            if (containsCycle(children.get(i))) {
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // Deduplication, Normalization & Math Helpers
    // -------------------------------------------------------------------------

    private static final RecipeSummary[] EMPTY_RECIPES = new RecipeSummary[0];
    private static final String[] EMPTY_STRINGS = new String[0];

    private static final Comparator<RecipeSummary> RECIPE_DISPLAY_ORDER = (a, b) -> {
        int c = Integer.compare(recipeTypePriority(a.type()), recipeTypePriority(b.type()));
        if (c != 0) return c;
        c = a.source().compareTo(b.source());
        if (c != 0) return c;
        c = a.type().compareTo(b.type());
        if (c != 0) return c;
        return a.id().compareTo(b.id());
    };

    private static int recipeTypePriority(String type) {
        if (type == null) {
            return 9;
        }
        return switch (type) {
            case "minecraft:crafting" -> 0;
            case "minecraft:smelting" -> 1;
            case "minecraft:blasting", "minecraft:smoking", "minecraft:campfire_cooking" -> 2;
            case "minecraft:stonecutting" -> 3;
            case "minecraft:smithing" -> 4;
            case "minecraft:brewing" -> 5;
            default -> 6;
        };
    }

    private static int mixHash(int x) {
        int h = x * 0x9E3779B9;
        return h ^ (h >>> 16);
    }

    private static int tableSizeFor(int expectedEntries) {
        // Target load factor <= 0.65 (at least 1.5x expected entries, rounded up to power of 2).
        long needed = Math.max(16L, ((long) expectedEntries * 3L) / 2L + 2L);
        if (needed >= (1L << 30)) {
            return 1 << 30;
        }
        int cap = Integer.highestOneBit((int) needed - 1) << 1;
        return Math.max(16, cap);
    }

    private static void addAllDeduplicated(Map<String, RecipeSummary> target, Collection<RecipeSummary> incoming) {
        for (RecipeSummary r : incoming) {
            if (r == null) {
                continue;
            }
            String key = r.dedupeKey();
            RecipeSummary existing = target.get(key);
            if (existing == null || r.richness() > existing.richness()) {
                target.put(key, r);
            }
        }
    }

    private static List<RecipeSummary> mergeRecipeLists(List<RecipeSummary> a, List<RecipeSummary> b) {
        Map<String, RecipeSummary> dedup = LinkedHashMap.newLinkedHashMap(a.size() + b.size());
        addAllDeduplicated(dedup, a);
        addAllDeduplicated(dedup, b);
        return new ArrayList<>(dedup.values());
    }

    private static List<RecipeSummary> filterByType(List<RecipeSummary> list, String typeFilter) {
        if (typeFilter == null || typeFilter.isEmpty()) {
            return new ArrayList<>(list);
        }
        List<RecipeSummary> out = new ArrayList<>(Math.min(list.size(), 16));
        for (int i = 0, n = list.size(); i < n; i++) {
            RecipeSummary r = list.get(i);
            String rt = r.type(); // Already normalized in RecipeSummary constructor.
            if (rt.equals(typeFilter) || rt.contains(typeFilter)) {
                out.add(r);
            }
        }
        return out;
    }

    private static Map<String, TypeMeta> toEventMeta(Map<String, String> eventTypes) {
        if (eventTypes == null || eventTypes.isEmpty()) {
            return Map.of();
        }
        Map<String, TypeMeta> out = LinkedHashMap.newLinkedHashMap(eventTypes.size());
        for (Map.Entry<String, String> e : eventTypes.entrySet()) {
            out.put(e.getKey(), new TypeMeta("", e.getValue(), 0));
        }
        return out;
    }

    private static List<String> dedupeLimited(List<String> input, int limit) {
        if (input == null || input.isEmpty() || limit <= 0) {
            return List.of();
        }
        int inSize = input.size();
        if (inSize == 1) {
            String s = input.get(0);
            if (s == null || s.isBlank()) {
                return List.of();
            }
            return List.of(normalizeIngredientLookupKey(s));
        }
        if (inSize <= 8) {
            String[] buf = new String[Math.min(inSize, limit)];
            int count = 0;
            for (int i = 0; i < inSize; i++) {
                String s = input.get(i);
                if (s == null || s.isBlank()) {
                    continue;
                }
                String norm = normalizeIngredientLookupKey(s);
                boolean dup = false;
                for (int j = 0; j < count; j++) {
                    if (buf[j].equals(norm)) {
                        dup = true;
                        break;
                    }
                }
                if (!dup) {
                    buf[count++] = norm;
                    if (count >= limit) {
                        break;
                    }
                }
            }
            if (count == 0) return List.of();
            if (count == 1) return List.of(buf[0]);
            return new FixedList<>(count == buf.length ? buf : Arrays.copyOf(buf, count));
        }
        LinkedHashSet<String> set = LinkedHashSet.newLinkedHashSet(Math.min(inSize, limit));
        for (int i = 0; i < inSize; i++) {
            String s = input.get(i);
            if (s != null && !s.isBlank()) {
                set.add(normalizeIngredientLookupKey(s));
                if (set.size() >= limit) {
                    break;
                }
            }
        }
        return set.isEmpty() ? List.of() : new FixedList<>(set.toArray(new String[0]));
    }

    public static String normalizeItemId(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        int len = raw.length();
        int start = 0;
        while (start < len && raw.charAt(start) <= ' ') {
            start++;
        }
        if (start == len) {
            return "";
        }
        int end = len;
        while (end > start && raw.charAt(end - 1) <= ' ') {
            end--;
        }
        boolean needsLower = false;
        int colonIdx = -1;
        for (int i = start; i < end; i++) {
            char c = raw.charAt(i);
            if ((c >= 'A' && c <= 'Z') || c >= 128) {
                needsLower = true;
            } else if (c == ':' && colonIdx < 0) {
                colonIdx = i;
            }
        }
        char first = raw.charAt(start);
        if (first == '#') {
            if (!needsLower && start == 0 && end == len && colonIdx >= 1) {
                return raw;
            }
            String s = (start == 0 && end == len) ? raw : raw.substring(start, end);
            if (needsLower) {
                s = s.toLowerCase(Locale.ROOT);
            }
            int bodyColon = s.indexOf(':', 1);
            return bodyColon >= 1 ? s : "#minecraft:" + s.substring(1);
        }
        if (!needsLower && start == 0 && end == len && colonIdx >= 0) {
            return raw;
        }
        String s = (start == 0 && end == len) ? raw : raw.substring(start, end);
        if (needsLower) {
            s = s.toLowerCase(Locale.ROOT);
            colonIdx = s.indexOf(':');
        } else if (colonIdx >= 0) {
            colonIdx -= start;
        }
        if (s.startsWith("fluid:")) {
            return s;
        }
        return colonIdx >= 0 ? s : "minecraft:" + s;
    }

    private static String normalizeIngredientLookupKey(String raw) {
        return normalizeItemId(raw);
    }

    public static String normalizeTypeId(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "unknown";
        }
        int len = raw.length();
        int start = 0;
        while (start < len && raw.charAt(start) <= ' ') {
            start++;
        }
        if (start == len) {
            return "unknown";
        }
        int end = len;
        while (end > start && raw.charAt(end - 1) <= ' ') {
            end--;
        }
        boolean needsLower = false;
        int colonIdx = -1;
        for (int i = start; i < end; i++) {
            char c = raw.charAt(i);
            if ((c >= 'A' && c <= 'Z') || c >= 128) {
                needsLower = true;
            } else if (c == ':' && colonIdx < 0) {
                colonIdx = i;
            }
        }
        if (!needsLower && start == 0 && end == len && colonIdx >= 0) {
            return raw;
        }
        String s = (start == 0 && end == len) ? raw : raw.substring(start, end);
        if (needsLower) {
            s = s.toLowerCase(Locale.ROOT);
            colonIdx = s.indexOf(':');
        } else if (colonIdx >= 0) {
            colonIdx -= start;
        }
        return colonIdx >= 0 ? s : "minecraft:" + s;
    }

    private static String trimLowerAsciiFast(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        int len = raw.length();
        int start = 0;
        while (start < len && raw.charAt(start) <= ' ') {
            start++;
        }
        if (start == len) {
            return "";
        }
        int end = len;
        while (end > start && raw.charAt(end - 1) <= ' ') {
            end--;
        }
        boolean needsLower = false;
        for (int i = start; i < end; i++) {
            char c = raw.charAt(i);
            if ((c >= 'A' && c <= 'Z') || c >= 128) {
                needsLower = true;
                break;
            }
        }
        if (!needsLower) {
            return (start == 0 && end == len) ? raw : raw.substring(start, end);
        }
        String sub = (start == 0 && end == len) ? raw : raw.substring(start, end);
        return sub.toLowerCase(Locale.ROOT);
    }

    private static boolean containsIgnoreCaseAscii(String haystack, String needleLower) {
        if (needleLower.isEmpty()) {
            return true;
        }
        if (haystack == null || haystack.length() < needleLower.length()) {
            return false;
        }
        int nLen = needleLower.length();
        int max = haystack.length() - nLen;
        char first = needleLower.charAt(0);
        for (int i = 0; i <= max; i++) {
            char c = haystack.charAt(i);
            if (c >= 'A' && c <= 'Z') {
                c = (char) (c + 32);
            }
            if (c == first) {
                int j = 1;
                while (j < nLen) {
                    char hc = haystack.charAt(i + j);
                    if (hc >= 'A' && hc <= 'Z') {
                        hc = (char) (hc + 32);
                    }
                    if (hc != needleLower.charAt(j)) {
                        break;
                    }
                    j++;
                }
                if (j == nLen) {
                    return true;
                }
            }
        }
        return false;
    }

    private static <T> List<T> immutableListNoCopy(List<T> input) {
        if (input == null || input.isEmpty()) {
            return List.of();
        }
        if (input instanceof FixedList<T>) {
            return input;
        }
        String clsName = input.getClass().getName();
        if (clsName.startsWith("java.util.ImmutableCollections$")) {
            return input;
        }
        if (input.size() == 1) {
            T elem = input.get(0);
            return elem != null ? List.of(elem) : Collections.singletonList(null);
        }
        @SuppressWarnings("unchecked")
        T[] arr = (T[]) input.toArray();
        return new FixedList<>(arr);
    }

    private static String normalizeTypeFilter(String raw) {
        if (raw == null) {
            return "";
        }
        return raw.trim().toLowerCase(Locale.ROOT);
    }

    private static String firstNonBlank(String a, String b) {
        if (a != null && !a.isBlank()) {
            return a;
        }
        return b != null ? b : "";
    }

    private static int clamp(int value, int min, int max) {
        return Math.max(min, Math.min(max, value));
    }

    private static int ceilDivSafe(int numerator, int denominator) {
        int d = Math.max(1, denominator);
        long n = Math.max(1, numerator);
        long res = (n + d - 1L) / d;
        return (int) Math.min(Integer.MAX_VALUE, res);
    }

    private static int saturatingAdd(int a, int b) {
        long sum = (long) a + (long) b;
        return sum > Integer.MAX_VALUE ? Integer.MAX_VALUE : (int) Math.max(0L, sum);
    }

    private static int saturatingMul(int a, int b) {
        long prod = (long) a * (long) b;
        return prod > Integer.MAX_VALUE ? Integer.MAX_VALUE : (int) Math.max(0L, prod);
    }

    private static double elapsedMs(long startNs) {
        return Math.round((System.nanoTime() - startNs) / 10_000.0) / 100.0;
    }

    @FunctionalInterface
    private interface ThrowingSupplier<T> {
        T get() throws Exception;
    }

    // -------------------------------------------------------------------------
    // Public Immutable Data Structures
    // -------------------------------------------------------------------------

    public record RecipeOutput(String itemId, int count) {
        public RecipeOutput {
            itemId = normalizeItemId(itemId);
            count = Math.max(1, count);
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("item", itemId);
            o.add("count", jsonInt(count));
            return o;
        }
    }

    private static List<String> normalizeStringListNoCopy(List<String> input) {
        if (input == null || input.isEmpty()) {
            return List.of();
        }
        int n = input.size();
        if (n == 1) {
            String raw = input.get(0);
            String norm = normalizeIngredientLookupKey(raw);
            if (raw == norm && (input instanceof FixedList<String>
                    || input.getClass().getName().startsWith("java.util.ImmutableCollections$"))) {
                return input;
            }
            return List.of(norm);
        }
        boolean allSame = (input instanceof FixedList<String>
                || input.getClass().getName().startsWith("java.util.ImmutableCollections$"));
        String[] copy = null;
        for (int i = 0; i < n; i++) {
            String raw = input.get(i);
            String norm = normalizeIngredientLookupKey(raw);
            if (copy != null) {
                copy[i] = norm;
            } else if (!allSame || raw != norm) {
                copy = new String[n];
                for (int j = 0; j < i; j++) {
                    copy[j] = input.get(j);
                }
                copy[i] = norm;
            }
        }
        return copy == null ? input : new FixedList<>(copy);
    }

    public record IngredientChoice(List<String> itemIds, int count, String tag) {
        public IngredientChoice {
            itemIds = normalizeStringListNoCopy(itemIds);
            count = Math.max(1, count);
            if (tag == null || tag.isEmpty()) {
                tag = "";
            } else if (tag.charAt(0) == '#') {
                tag = normalizeIngredientLookupKey(tag);
            } else {
                String trimmed = tag.trim();
                tag = trimmed.isEmpty() ? "" : normalizeIngredientLookupKey(
                        trimmed.charAt(0) == '#' ? trimmed : "#" + trimmed);
            }
        }

        public static IngredientChoice ofItem(String itemId) {
            return ofItem(itemId, 1);
        }

        public static IngredientChoice ofItem(String itemId, int count) {
            String norm = normalizeIngredientLookupKey(itemId);
            return new IngredientChoice(norm.isEmpty() ? List.of() : List.of(norm), count, "");
        }

        public static IngredientChoice ofTag(String tag, List<String> members, int count) {
            String normTag = tag == null || tag.isBlank() ? "" : normalizeIngredientLookupKey(
                    tag.startsWith("#") ? tag : "#" + tag);
            return new IngredientChoice(dedupeLimited(members, MAX_TAG_STORE_ITEMS), count, normTag);
        }

        public String primaryItemId() {
            if (!itemIds.isEmpty()) {
                return itemIds.get(0);
            }
            return tag;
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.add("count", jsonInt(count));
            if (!tag.isEmpty()) {
                o.addProperty("tag", tag);
            }
            int cap = Math.min(MAX_TAG_JSON_ITEMS, itemIds.size());
            JsonArray arr = new JsonArray(cap);
            for (int i = 0; i < cap; i++) {
                arr.add(itemIds.get(i));
            }
            o.add("items", arr);
            if (itemIds.size() > cap) {
                o.add("totalItems", jsonInt(itemIds.size()));
            }
            return o;
        }
    }

    public record RecipeSummary(
            String id,
            String type,
            String source,
            String station,
            int width,
            int height,
            int durationTicks,
            float experience,
            List<RecipeOutput> outputs,
            List<IngredientChoice> ingredients,
            List<String> ingredientTags) {
        public RecipeSummary {
            id = id == null ? "" : id.trim();
            type = normalizeTypeId(type);
            source = source == null || source.isBlank() ? "unknown" : source.trim();
            station = station == null ? "" : station.trim();
            outputs = immutableListNoCopy(outputs);
            ingredients = immutableListNoCopy(ingredients);
            ingredientTags = normalizeStringListNoCopy(ingredientTags);
        }

        /**
         * Convenience factory for unit tests and simple synthetic crafting graphs.
         */
        public static RecipeSummary ofSimple(
                String id,
                String type,
                String outputItem,
                int outputCount,
                List<String> ingredientIds) {
            List<IngredientChoice> choices;
            if (ingredientIds == null || ingredientIds.isEmpty()) {
                choices = List.of();
            } else {
                IngredientChoice[] arr = new IngredientChoice[ingredientIds.size()];
                for (int i = 0; i < arr.length; i++) {
                    arr[i] = IngredientChoice.ofItem(ingredientIds.get(i), 1);
                }
                choices = new FixedList<>(arr);
            }
            return new RecipeSummary(
                    id,
                    type,
                    "synthetic",
                    "",
                    0,
                    0,
                    0,
                    0f,
                    List.of(new RecipeOutput(outputItem, outputCount)),
                    choices,
                    List.of());
        }

        public int outputCountFor(String itemId) {
            int n = outputs.size();
            if (n == 0) {
                return 1;
            }
            if (n == 1) {
                return Math.max(1, outputs.get(0).count());
            }
            String norm = normalizeItemId(itemId);
            for (int i = 0; i < n; i++) {
                RecipeOutput out = outputs.get(i);
                if (out.itemId().equals(norm)) {
                    return Math.max(1, out.count());
                }
            }
            return Math.max(1, outputs.get(0).count());
        }

        String dedupeKey() {
            if (!id.isEmpty()) {
                return type + "|" + id;
            }
            StringBuilder sb = new StringBuilder(type.length() + 48).append(type).append("|anon|");
            for (int i = 0, n = outputs.size(); i < n; i++) {
                RecipeOutput o = outputs.get(i);
                sb.append(o.itemId()).append('x').append(o.count()).append(',');
            }
            sb.append("<-");
            for (int i = 0, n = ingredients.size(); i < n; i++) {
                IngredientChoice c = ingredients.get(i);
                sb.append(c.primaryItemId()).append('x').append(c.count()).append(',');
            }
            return sb.toString();
        }

        int richness() {
            int score = outputs.size() * 10 + ingredients.size() * 5 + ingredientTags.size() * 2;
            if (!station.isEmpty()) {
                score += 2;
            }
            if (durationTicks > 0) {
                score += 1;
            }
            return score;
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("id", id);
            o.add("type", jsonRecipeType(type));
            o.addProperty("source", source);
            if (!station.isEmpty()) {
                o.addProperty("station", station);
            }
            if (width > 0 && height > 0) {
                o.add("width", jsonInt(width));
                o.add("height", jsonInt(height));
            }
            if (durationTicks > 0) {
                o.add("durationTicks", jsonInt(durationTicks));
            }
            if (experience > 0f) {
                o.addProperty("experience", experience);
            }
            JsonArray outs = new JsonArray(outputs.size());
            for (int i = 0, n = outputs.size(); i < n; i++) {
                outs.add(outputs.get(i).toJson());
            }
            o.add("outputs", outs);

            JsonArray ings = new JsonArray(ingredients.size());
            for (int i = 0, n = ingredients.size(); i < n; i++) {
                ings.add(ingredients.get(i).toJson());
            }
            o.add("ingredients", ings);

            if (!ingredientTags.isEmpty()) {
                JsonArray tagsArr = new JsonArray(ingredientTags.size());
                for (int i = 0, n = ingredientTags.size(); i < n; i++) {
                    tagsArr.add(ingredientTags.get(i));
                }
                o.add("tags", tagsArr);
            }
            return o;
        }
    }

    public record TypeMeta(String title, String source, int reportedCount) {
        public TypeMeta {
            title = title == null ? "" : title.trim();
            source = source == null || source.isBlank() ? "unknown" : source.trim();
            reportedCount = Math.max(0, reportedCount);
        }
    }

    public record RecipeTypeStats(
            String type,
            String title,
            String source,
            int count,
            List<RecipeSummary> samples) {
        public RecipeTypeStats {
            type = normalizeTypeId(type);
            title = title == null ? "" : title;
            source = source == null ? "unknown" : source;
            count = Math.max(0, count);
            samples = immutableListNoCopy(samples);
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.add("type", jsonRecipeType(type));
            if (!title.isEmpty()) {
                o.addProperty("title", title);
            }
            o.addProperty("source", source);
            o.add("count", jsonInt(count));
            JsonArray arr = new JsonArray(samples.size());
            for (int i = 0, n = samples.size(); i < n; i++) {
                RecipeSummary s = samples.get(i);
                JsonObject compact = new JsonObject();
                compact.addProperty("id", s.id());
                List<RecipeOutput> roList = s.outputs();
                JsonArray outs = new JsonArray(roList.size());
                for (int j = 0, m = roList.size(); j < m; j++) {
                    RecipeOutput ro = roList.get(j);
                    outs.add(ro.count() > 1 ? ro.itemId() + "x" + ro.count() : ro.itemId());
                }
                compact.add("outputs", outs);
                arr.add(compact);
            }
            o.add("samples", arr);
            return o;
        }
    }

    public record RecipeIndexSnapshot(
            String source,
            int totalRecipes,
            List<RecipeSummary> allRecipes,
            Map<String, List<RecipeSummary>> byOutput,
            Map<String, List<RecipeSummary>> byIngredient,
            Map<String, RecipeTypeStats> byType) {
        public static RecipeIndexSnapshot empty(String source) {
            return new RecipeIndexSnapshot(
                    source == null ? "none" : source,
                    0,
                    List.of(),
                    Map.of(),
                    Map.of(),
                    Map.of());
        }

        /**
         * Lazily built inverted {@code #tagId -> List<itemId>} index derived from indexed recipes.
         */
        public Map<String, List<String>> tagToItems() {
            if (byIngredient instanceof LazyInvertedRecipeMap lazy) {
                return lazy.tagToItems();
            }
            return buildTagToItemsFallback(allRecipes);
        }

        /**
         * O(1) lookup of member item IDs for a tag (with or without leading {@code #}).
         */
        public List<String> itemsForTag(String tagId) {
            if (tagId == null || tagId.isBlank()) {
                return List.of();
            }
            String norm = normalizeIngredientLookupKey(tagId.startsWith("#") ? tagId : "#" + tagId);
            return tagToItems().getOrDefault(norm, List.of());
        }

        /**
         * O(1) lookup of recipes producing {@code itemId} (auto-normalizes namespace).
         */
        public List<RecipeSummary> recipesForOutput(String itemId) {
            String norm = normalizeItemId(itemId);
            return norm.isEmpty() ? List.of() : byOutput.getOrDefault(norm, List.of());
        }

        /**
         * O(1) lookup of recipes consuming {@code itemIdOrTag} (auto-normalizes namespace/tag prefix).
         */
        public List<RecipeSummary> recipesForIngredient(String itemIdOrTag) {
            String norm = normalizeIngredientLookupKey(itemIdOrTag);
            return norm.isEmpty() ? List.of() : byIngredient.getOrDefault(norm, List.of());
        }
    }

    public record RecipeTreeNode(
            String itemId,
            int requiredCount,
            int depth,
            boolean cycle,
            boolean depthLimited,
            boolean baseMaterial,
            String recipeId,
            String recipeType,
            int outputCount,
            int batches,
            List<RecipeTreeNode> children) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.add("item", jsonString(itemId));
            o.add("requiredCount", jsonInt(requiredCount));
            o.add("depth", jsonInt(depth));
            if (cycle) {
                o.add("cycle", JSON_TRUE);
            }
            if (depthLimited) {
                o.add("depthLimited", JSON_TRUE);
            }
            if (baseMaterial) {
                o.add("baseMaterial", JSON_TRUE);
            }
            if (!recipeId.isEmpty()) {
                o.add("recipeId", jsonString(recipeId));
            }
            if (!recipeType.isEmpty()) {
                o.add("recipeType", jsonRecipeType(recipeType));
            }
            if (outputCount > 0) {
                o.add("outputCount", jsonInt(outputCount));
            }
            if (batches > 0) {
                o.add("batches", jsonInt(batches));
            }
            int childCount = children.size();
            if (childCount > 0) {
                JsonArray arr = new JsonArray(childCount);
                for (int i = 0; i < childCount; i++) {
                    arr.add(children.get(i).toJson());
                }
                o.add("children", arr);
            }
            return o;
        }
    }

    private static final class TreeBuildState {
        int maxNodes;
        int nodeCount;
        boolean truncated;
        boolean inUse;
        Set<String> cycleItems;

        final String[] visitingStack;
        int visitingDepth;

        String[] scratchIds = new String[32];
        int[] scratchCounts = new int[32];
        int scratchTop;

        TreeBuildState(int maxNodes, int maxDepth) {
            this.maxNodes = maxNodes;
            this.visitingStack = new String[maxDepth + 1];
        }

        void reset(int maxNodes) {
            this.maxNodes = maxNodes;
            this.nodeCount = 0;
            this.truncated = false;
            this.inUse = true;
            this.visitingDepth = 0;
            this.scratchTop = 0;
            if (this.cycleItems != null) {
                this.cycleItems.clear();
            }
        }

        void release() {
            Arrays.fill(visitingStack, 0, visitingDepth, null);
            Arrays.fill(scratchIds, 0, scratchTop, null);
            this.visitingDepth = 0;
            this.scratchTop = 0;
            if (this.cycleItems != null) {
                this.cycleItems.clear();
            }
            this.inUse = false;
        }

        boolean isVisiting(String itemId) {
            for (int i = visitingDepth - 1; i >= 0; i--) {
                String v = visitingStack[i];
                if (v == itemId || v.equals(itemId)) {
                    return true;
                }
            }
            return false;
        }

        void pushVisiting(String itemId) {
            visitingStack[visitingDepth++] = itemId;
        }

        void popVisiting() {
            visitingStack[--visitingDepth] = null;
        }

        void recordCycle(String itemId) {
            if (cycleItems == null) {
                cycleItems = new LinkedHashSet<>(4);
            }
            cycleItems.add(itemId);
        }

        void ensureScratchCapacity(int minCap) {
            if (minCap <= scratchIds.length) {
                return;
            }
            int newCap = Math.max(minCap, scratchIds.length << 1);
            scratchIds = Arrays.copyOf(scratchIds, newCap);
            scratchCounts = Arrays.copyOf(scratchCounts, newCap);
        }
    }

    private static final class MutableTypeBucket {
        final String type;
        String title;
        String firstSource;
        String secondSource;
        Set<String> extraSources;
        int count;
        int reportedCount;
        final RecipeSummary[] samples = new RecipeSummary[MAX_SAMPLES_PER_TYPE];
        final String[] sampleOutputs = new String[MAX_SAMPLES_PER_TYPE];
        int sampleCount;

        MutableTypeBucket(String type, String title, String source) {
            this.type = type;
            this.title = title == null ? "" : title;
            if (source != null && !source.isBlank()) {
                this.firstSource = source;
            }
        }

        private void addSource(String src) {
            if (src == null || src.isBlank()) {
                return;
            }
            if (firstSource == null) {
                firstSource = src;
                return;
            }
            if (firstSource.equals(src)) {
                return;
            }
            if (secondSource == null) {
                secondSource = src;
                return;
            }
            if (secondSource.equals(src)) {
                return;
            }
            if (extraSources == null) {
                extraSources = new LinkedHashSet<>(4);
                extraSources.add(firstSource);
                extraSources.add(secondSource);
            }
            extraSources.add(src);
        }

        void record(RecipeSummary r) {
            count++;
            addSource(r.source());
            if (sampleCount < MAX_SAMPLES_PER_TYPE) {
                String outKey = r.outputs().isEmpty() ? r.id() : r.outputs().get(0).itemId();
                boolean duplicate = false;
                for (int i = 0; i < sampleCount; i++) {
                    if (sampleOutputs[i].equals(outKey)) {
                        duplicate = true;
                        break;
                    }
                }
                if (!duplicate || sampleCount == 0) {
                    sampleOutputs[sampleCount] = outKey;
                    samples[sampleCount] = r;
                    sampleCount++;
                }
            }
        }

        void mergeMeta(TypeMeta meta) {
            if (title.isEmpty() && !meta.title().isEmpty()) {
                title = meta.title();
            }
            if (!meta.source().isBlank() && !meta.source().equals("unknown")) {
                addSource(meta.source());
            }
            reportedCount = Math.max(reportedCount, meta.reportedCount());
        }

        RecipeTypeStats freeze() {
            String src;
            if (extraSources != null) {
                src = String.join("+", extraSources);
            } else if (secondSource != null) {
                src = firstSource + "+" + secondSource;
            } else if (firstSource != null) {
                src = firstSource;
            } else {
                src = "unknown";
            }
            List<RecipeSummary> frozenSamples;
            if (sampleCount == 0) {
                frozenSamples = List.of();
            } else if (sampleCount == 1) {
                frozenSamples = List.of(samples[0]);
            } else {
                frozenSamples = new FixedList<>(Arrays.copyOf(samples, sampleCount));
            }
            return new RecipeTypeStats(type, title, src, Math.max(count, reportedCount), frozenSamples);
        }
    }

    // -------------------------------------------------------------------------
    // Pre-Sized Compact Flat Collections & Lazy Inverted Recipe/Tag Indices
    // -------------------------------------------------------------------------

    private static final class FixedList<T> extends AbstractList<T> implements RandomAccess {
        private final T[] data;

        FixedList(T[] data) {
            this.data = data;
        }

        @Override
        public T get(int index) {
            return data[index];
        }

        @Override
        public int size() {
            return data.length;
        }

        @Override
        public Object[] toArray() {
            return Arrays.copyOf(data, data.length, Object[].class);
        }
    }

    private static final class RecipeBucket {
        RecipeSummary[] items;
        int size;

        RecipeBucket(RecipeSummary first, RecipeSummary second) {
            this.items = new RecipeSummary[4];
            this.items[0] = first;
            this.items[1] = second;
            this.size = 2;
        }

        void addIfNotLast(RecipeSummary r) {
            if (items[size - 1] == r) {
                return;
            }
            if (size == items.length) {
                items = Arrays.copyOf(items, size << 1);
            }
            items[size++] = r;
        }

        void addUnchecked(RecipeSummary r) {
            if (size == items.length) {
                items = Arrays.copyOf(items, size << 1);
            }
            items[size++] = r;
        }

        boolean containsIdentity(RecipeSummary r) {
            for (int i = 0; i < size; i++) {
                if (items[i] == r) {
                    return true;
                }
            }
            return false;
        }
    }

    /**
     * Single-pass open-addressed accumulator that freezes in O(1) directly into an immutable
     * {@link CompactRecipeMap} with zero second-copy HashMap allocation and zero per-recipe HashSet churn.
     */
    private static final class CompactRecipeMapBuilder {
        private String[] keys;
        private Object[] values; // RecipeSummary (count=1) or RecipeBucket (count>=2)
        private int mask;
        private int size;
        private int threshold;

        CompactRecipeMapBuilder(int expectedKeys) {
            int cap = tableSizeFor(expectedKeys);
            this.keys = new String[cap];
            this.values = new Object[cap];
            this.mask = cap - 1;
            this.threshold = (cap * 2) / 3;
        }

        int size() {
            return size;
        }

        boolean containsKey(String key) {
            return findSlot(key) >= 0;
        }

        Object getRaw(String key) {
            int slot = findSlot(key);
            return slot >= 0 ? values[slot] : null;
        }

        boolean lastIs(String key, RecipeSummary r) {
            int slot = findSlot(key);
            if (slot < 0) {
                return false;
            }
            Object v = values[slot];
            if (v instanceof RecipeSummary s) {
                return s == r;
            }
            RecipeBucket b = (RecipeBucket) v;
            return b.items[b.size - 1] == r;
        }

        boolean contains(String key, RecipeSummary r) {
            int slot = findSlot(key);
            if (slot < 0) {
                return false;
            }
            Object v = values[slot];
            if (v instanceof RecipeSummary s) {
                return s == r;
            }
            return ((RecipeBucket) v).containsIdentity(r);
        }

        void addMaybeScan(String key, RecipeSummary r, boolean scan) {
            if (scan) {
                addDedupScan(key, r);
            } else {
                add(key, r);
            }
        }

        private int findSlot(String key) {
            int slot = mixHash(key.hashCode()) & mask;
            while (true) {
                String k = keys[slot];
                if (k == null) {
                    return -1;
                }
                if (k == key || k.equals(key)) {
                    return slot;
                }
                slot = (slot + 1) & mask;
            }
        }

        void add(String key, RecipeSummary r) {
            int slot = mixHash(key.hashCode()) & mask;
            while (true) {
                String k = keys[slot];
                if (k == null) {
                    keys[slot] = key;
                    values[slot] = r;
                    if (++size >= threshold) {
                        rehash();
                    }
                    return;
                }
                if (k == key || k.equals(key)) {
                    Object v = values[slot];
                    if (v instanceof RecipeSummary single) {
                        if (single == r) {
                            return;
                        }
                        values[slot] = new RecipeBucket(single, r);
                    } else {
                        ((RecipeBucket) v).addIfNotLast(r);
                    }
                    return;
                }
                slot = (slot + 1) & mask;
            }
        }

        void addDedupScan(String key, RecipeSummary r) {
            int slot = mixHash(key.hashCode()) & mask;
            while (true) {
                String k = keys[slot];
                if (k == null) {
                    keys[slot] = key;
                    values[slot] = r;
                    if (++size >= threshold) {
                        rehash();
                    }
                    return;
                }
                if (k == key || k.equals(key)) {
                    Object v = values[slot];
                    if (v instanceof RecipeSummary single) {
                        if (single == r) {
                            return;
                        }
                        values[slot] = new RecipeBucket(single, r);
                    } else {
                        RecipeBucket b = (RecipeBucket) v;
                        if (b.items[b.size - 1] != r && !b.containsIdentity(r)) {
                            b.addUnchecked(r);
                        }
                    }
                    return;
                }
                slot = (slot + 1) & mask;
            }
        }

        private void rehash() {
            String[] oldKeys = keys;
            Object[] oldVals = values;
            int newCap = oldKeys.length << 1;
            int newMask = newCap - 1;
            String[] newKeys = new String[newCap];
            Object[] newVals = new Object[newCap];
            for (int i = 0; i < oldKeys.length; i++) {
                String k = oldKeys[i];
                if (k != null) {
                    int slot = mixHash(k.hashCode()) & newMask;
                    while (newKeys[slot] != null) {
                        slot = (slot + 1) & newMask;
                    }
                    newKeys[slot] = k;
                    newVals[slot] = oldVals[i];
                }
            }
            this.keys = newKeys;
            this.values = newVals;
            this.mask = newMask;
            this.threshold = (newCap * 2) / 3;
        }

        CompactRecipeMap freeze() {
            return new CompactRecipeMap(keys, values, size);
        }
    }

    /**
     * Immutable open-addressed {@code Map<String, List<RecipeSummary>>} with lock-free lazy per-bucket
     * sorting and {@link List} materialization via {@link VarHandle} acquire/release CAS.
     */
    private static final class CompactRecipeMap extends AbstractMap<String, List<RecipeSummary>> {
        private final String[] keys;
        private final Object[] values;
        private final int mask;
        private final int size;

        CompactRecipeMap(String[] keys, Object[] values, int size) {
            this.keys = keys;
            this.values = values;
            this.mask = keys.length - 1;
            this.size = size;
        }

        @Override
        public int size() {
            return size;
        }

        @Override
        public boolean isEmpty() {
            return size == 0;
        }

        int findSlot(Object key) {
            if (!(key instanceof String s)) {
                return -1;
            }
            int slot = mixHash(s.hashCode()) & mask;
            while (true) {
                String k = keys[slot];
                if (k == null) {
                    return -1;
                }
                if (k == s || k.equals(s)) {
                    return slot;
                }
                slot = (slot + 1) & mask;
            }
        }

        @Override
        public boolean containsKey(Object key) {
            return findSlot(key) >= 0;
        }

        Object getRawForTree(String key) {
            int slot = findSlot(key);
            return slot >= 0 ? OBJ_ARRAY_VH.getAcquire(values, slot) : null;
        }

        @Override
        public List<RecipeSummary> get(Object key) {
            int slot = findSlot(key);
            return slot >= 0 ? materialize(slot) : null;
        }

        @Override
        public List<RecipeSummary> getOrDefault(Object key, List<RecipeSummary> defaultValue) {
            int slot = findSlot(key);
            return slot >= 0 ? materialize(slot) : defaultValue;
        }

        @SuppressWarnings("unchecked")
        List<RecipeSummary> materialize(int slot) {
            Object v = OBJ_ARRAY_VH.getAcquire(values, slot);
            if (v instanceof List<?> list) {
                return (List<RecipeSummary>) list;
            }
            if (v instanceof RecipeSummary single) {
                List<RecipeSummary> list = List.of(single);
                Object witness = OBJ_ARRAY_VH.compareAndExchange(values, slot, single, list);
                return witness == single ? list : (List<RecipeSummary>) witness;
            }
            RecipeBucket bucket = (RecipeBucket) v;
            RecipeSummary[] sorted = Arrays.copyOf(bucket.items, bucket.size);
            Arrays.sort(sorted, RECIPE_DISPLAY_ORDER);
            List<RecipeSummary> list = new FixedList<>(sorted);
            Object witness = OBJ_ARRAY_VH.compareAndExchange(values, slot, bucket, list);
            return witness == bucket ? list : (List<RecipeSummary>) witness;
        }

        String[] rawKeys() {
            return keys;
        }

        @Override
        public void forEach(BiConsumer<? super String, ? super List<RecipeSummary>> action) {
            Objects.requireNonNull(action);
            for (int i = 0; i < keys.length; i++) {
                String k = keys[i];
                if (k != null) {
                    action.accept(k, materialize(i));
                }
            }
        }

        @Override
        public Set<String> keySet() {
            return new AbstractSet<>() {
                @Override
                public int size() {
                    return size;
                }

                @Override
                public boolean contains(Object o) {
                    return findSlot(o) >= 0;
                }

                @Override
                public Iterator<String> iterator() {
                    return new Iterator<>() {
                        private int idx = advance(0);

                        private int advance(int from) {
                            while (from < keys.length && keys[from] == null) {
                                from++;
                            }
                            return from;
                        }

                        @Override
                        public boolean hasNext() {
                            return idx < keys.length;
                        }

                        @Override
                        public String next() {
                            if (idx >= keys.length) {
                                throw new NoSuchElementException();
                            }
                            String k = keys[idx];
                            idx = advance(idx + 1);
                            return k;
                        }
                    };
                }
            };
        }

        @Override
        public Set<Entry<String, List<RecipeSummary>>> entrySet() {
            return new AbstractSet<>() {
                @Override
                public int size() {
                    return size;
                }

                @Override
                public Iterator<Entry<String, List<RecipeSummary>>> iterator() {
                    return new Iterator<>() {
                        private int idx = advance(0);

                        private int advance(int from) {
                            while (from < keys.length && keys[from] == null) {
                                from++;
                            }
                            return from;
                        }

                        @Override
                        public boolean hasNext() {
                            return idx < keys.length;
                        }

                        @Override
                        public Entry<String, List<RecipeSummary>> next() {
                            if (idx >= keys.length) {
                                throw new NoSuchElementException();
                            }
                            int cur = idx;
                            idx = advance(cur + 1);
                            return new SimpleImmutableEntry<>(keys[cur], materialize(cur));
                        }
                    };
                }
            };
        }
    }

    /**
     * Lazy, thread-safe two-level inverted index storing:
     * <ul>
     *   <li>{@code itemId -> recipes} (direct ingredients) and {@code #tagId -> recipes} in a pre-sized
     *       {@link CompactRecipeMap}</li>
     *   <li>{@code #tagId -> items} and reverse {@code itemId -> #tagIds} so hundreds of recipes sharing
     *       a tag like {@code #minecraft:planks} or {@code #c:ingots} never duplicate recipe lists per member</li>
     * </ul>
     */
    private static final class LazyInvertedRecipeMap extends AbstractMap<String, List<RecipeSummary>> {
        private static final class TagGroup {
            final String tagId;
            final List<String> canonicalRaw;
            String[] normItems;
            boolean uniform = true;
            Set<String> extraUnion;

            TagGroup(String tagId, List<String> canonicalRaw, String[] normItems) {
                this.tagId = tagId;
                this.canonicalRaw = canonicalRaw;
                this.normItems = normItems;
            }
        }

        private static final class Materialized {
            final CompactRecipeMap directAndTag;
            final Map<String, Object> itemToUniformTags; // itemId -> String (1 tag) or String[] (N tags)
            final Map<String, List<String>> tagToItems;
            final int totalDistinctKeys;
            volatile ConcurrentHashMap<String, List<RecipeSummary>> mergedCache;

            Materialized(
                    CompactRecipeMap directAndTag,
                    Map<String, Object> itemToUniformTags,
                    Map<String, List<String>> tagToItems,
                    int totalDistinctKeys) {
                this.directAndTag = directAndTag;
                this.itemToUniformTags = itemToUniformTags;
                this.tagToItems = tagToItems;
                this.totalDistinctKeys = totalDistinctKeys;
            }

            List<RecipeSummary> lookup(Object key) {
                if (!(key instanceof String s)) {
                    return null;
                }
                List<RecipeSummary> direct = directAndTag.get(s);
                Object tagRef = itemToUniformTags.isEmpty() ? null : itemToUniformTags.get(s);
                if (tagRef == null) {
                    return direct;
                }
                if (direct == null && tagRef instanceof String singleTag) {
                    return directAndTag.get(singleTag);
                }
                ConcurrentHashMap<String, List<RecipeSummary>> cache = mergedCache;
                if (cache == null) {
                    synchronized (this) {
                        cache = mergedCache;
                        if (cache == null) {
                            cache = new ConcurrentHashMap<>(16);
                            mergedCache = cache;
                        }
                    }
                }
                List<RecipeSummary> cached = cache.get(s);
                if (cached != null) {
                    return cached;
                }
                List<RecipeSummary> merged = mergeItemWithTags(direct, tagRef);
                List<RecipeSummary> prev = cache.putIfAbsent(s, merged);
                return prev != null ? prev : merged;
            }

            private List<RecipeSummary> mergeItemWithTags(List<RecipeSummary> direct, Object tagRef) {
                int est = direct != null ? direct.size() : 0;
                List<RecipeSummary> firstTagList = null;
                String[] multiTags = null;
                if (tagRef instanceof String st) {
                    firstTagList = directAndTag.get(st);
                    if (firstTagList != null) {
                        est += firstTagList.size();
                    }
                } else {
                    multiTags = (String[]) tagRef;
                    for (String t : multiTags) {
                        List<RecipeSummary> tl = directAndTag.get(t);
                        if (tl != null) {
                            est += tl.size();
                        }
                    }
                }
                Set<RecipeSummary> seen = Collections.newSetFromMap(new java.util.IdentityHashMap<>(Math.max(8, est)));
                List<RecipeSummary> out = new ArrayList<>(Math.max(4, est));
                if (direct != null) {
                    for (int i = 0, n = direct.size(); i < n; i++) {
                        RecipeSummary r = direct.get(i);
                        if (seen.add(r)) {
                            out.add(r);
                        }
                    }
                }
                if (firstTagList != null) {
                    for (int i = 0, n = firstTagList.size(); i < n; i++) {
                        RecipeSummary r = firstTagList.get(i);
                        if (seen.add(r)) {
                            out.add(r);
                        }
                    }
                } else if (multiTags != null) {
                    for (String t : multiTags) {
                        List<RecipeSummary> tl = directAndTag.get(t);
                        if (tl != null) {
                            for (int i = 0, n = tl.size(); i < n; i++) {
                                RecipeSummary r = tl.get(i);
                                if (seen.add(r)) {
                                    out.add(r);
                                }
                            }
                        }
                    }
                }
                if (out.isEmpty()) {
                    return List.of();
                }
                if (out.size() == 1) {
                    return List.of(out.get(0));
                }
                RecipeSummary[] arr = out.toArray(new RecipeSummary[0]);
                Arrays.sort(arr, RECIPE_DISPLAY_ORDER);
                return new FixedList<>(arr);
            }
        }

        private final RecipeSummary[] recipes;
        private volatile Materialized state;

        LazyInvertedRecipeMap(RecipeSummary[] recipes) {
            this.recipes = recipes;
        }

        private Materialized ensureBuilt() {
            Materialized m = state;
            if (m != null) {
                return m;
            }
            synchronized (this) {
                m = state;
                if (m != null) {
                    return m;
                }
                m = build(recipes);
                state = m;
                return m;
            }
        }

        private static Materialized build(RecipeSummary[] allArr) {
            int expectedKeys = Math.max(32, Math.min(allArr.length / 4 + 32, 16_384));
            CompactRecipeMapBuilder builder = new CompactRecipeMapBuilder(expectedKeys);
            Map<String, TagGroup> tagGroups = null;

            for (int i = 0, len = allArr.length; i < len; i++) {
                RecipeSummary r = allArr[i];
                List<IngredientChoice> ings = r.ingredients();
                String lastTagAdded = null;
                boolean demotedThisRecipe = false;
                for (int j = 0, ingLen = ings.size(); j < ingLen; j++) {
                    IngredientChoice choice = ings.get(j);
                    String normTag = choice.tag(); // Already normalized in IngredientChoice constructor.
                    List<String> itemIds = choice.itemIds(); // Already normalized in IngredientChoice constructor.
                    if (!normTag.isEmpty()) {
                        lastTagAdded = normTag;
                        if (tagGroups == null) {
                            tagGroups = HashMap.newHashMap(16);
                        }
                        TagGroup tg = tagGroups.get(normTag);
                        if (tg == null) {
                            if (builder.containsKey(normTag)) {
                                String[] normItems = dedupeItemArray(itemIds);
                                tg = new TagGroup(normTag, itemIds, normItems);
                                tg.uniform = false;
                                tagGroups.put(normTag, tg);
                                builder.addMaybeScan(normTag, r, demotedThisRecipe);
                                for (String item : normItems) {
                                    builder.addMaybeScan(item, r, demotedThisRecipe);
                                }
                            } else {
                                String[] normItems = dedupeItemArray(itemIds);
                                tg = new TagGroup(normTag, itemIds, normItems);
                                tagGroups.put(normTag, tg);
                                builder.addMaybeScan(normTag, r, demotedThisRecipe);
                            }
                        } else if (tg.uniform) {
                            if (itemIds == tg.canonicalRaw || sameItems(itemIds, tg.normItems)) {
                                builder.addMaybeScan(normTag, r, demotedThisRecipe);
                            } else {
                                demoteTagGroup(tg, builder);
                                demotedThisRecipe = true;
                                builder.addDedupScan(normTag, r);
                                addDivergentTagItems(tg, itemIds, r, builder);
                            }
                        } else {
                            builder.addMaybeScan(normTag, r, demotedThisRecipe);
                            addDivergentTagItems(tg, itemIds, r, builder);
                        }
                    } else {
                        for (int k = 0, m = itemIds.size(); k < m; k++) {
                            String norm = itemIds.get(k);
                            if (!norm.isEmpty()) {
                                builder.addMaybeScan(norm, r, demotedThisRecipe);
                            }
                        }
                    }
                }

                List<String> extraTags = r.ingredientTags();
                for (int j = 0, tLen = extraTags.size(); j < tLen; j++) {
                    String normTag = extraTags.get(j); // Already normalized in RecipeSummary constructor.
                    if (normTag.isEmpty()) {
                        continue;
                    }
                    if (!demotedThisRecipe && normTag.equals(lastTagAdded)) {
                        continue;
                    }
                    boolean present = demotedThisRecipe ? builder.contains(normTag, r) : builder.lastIs(normTag, r);
                    if (!present) {
                        if (tagGroups != null) {
                            TagGroup tg = tagGroups.get(normTag);
                            if (tg != null && tg.uniform) {
                                demoteTagGroup(tg, builder);
                                demotedThisRecipe = true;
                            }
                        }
                        builder.addMaybeScan(normTag, r, demotedThisRecipe);
                    }
                }
            }

            if (tagGroups == null || tagGroups.isEmpty()) {
                CompactRecipeMap frozen = builder.freeze();
                return new Materialized(frozen, Map.of(), Map.of(), frozen.size());
            }

            Map<String, List<String>> tagToItemsMut = HashMap.newHashMap(tagGroups.size());
            Map<String, Object> itemToUniformTags = HashMap.newHashMap(tagGroups.size() * 4);
            int extraItemKeys = 0;

            for (TagGroup tg : tagGroups.values()) {
                List<String> itemsList;
                if (tg.extraUnion != null) {
                    itemsList = new FixedList<>(tg.extraUnion.toArray(new String[0]));
                } else if (tg.normItems.length == 0) {
                    itemsList = List.of();
                } else if (tg.normItems.length == 1) {
                    itemsList = List.of(tg.normItems[0]);
                } else {
                    itemsList = new FixedList<>(tg.normItems);
                }
                tagToItemsMut.put(tg.tagId, itemsList);

                if (tg.uniform && tg.normItems.length > 0) {
                    for (String item : tg.normItems) {
                        Object prev = itemToUniformTags.get(item);
                        if (prev == null) {
                            itemToUniformTags.put(item, tg.tagId);
                            if (!builder.containsKey(item)) {
                                extraItemKeys++;
                            }
                        } else if (prev instanceof String prevTag) {
                            if (!prevTag.equals(tg.tagId)) {
                                itemToUniformTags.put(item, new String[]{prevTag, tg.tagId});
                            }
                        } else {
                            String[] arr = (String[]) prev;
                            boolean exists = false;
                            for (String t : arr) {
                                if (t.equals(tg.tagId)) {
                                    exists = true;
                                    break;
                                }
                            }
                            if (!exists) {
                                String[] grown = Arrays.copyOf(arr, arr.length + 1);
                                grown[arr.length] = tg.tagId;
                                itemToUniformTags.put(item, grown);
                            }
                        }
                    }
                }
            }

            CompactRecipeMap frozen = builder.freeze();
            return new Materialized(
                    frozen,
                    itemToUniformTags.isEmpty() ? Map.of() : Collections.unmodifiableMap(itemToUniformTags),
                    Collections.unmodifiableMap(tagToItemsMut),
                    frozen.size() + extraItemKeys);
        }

        private static void demoteTagGroup(TagGroup tg, CompactRecipeMapBuilder builder) {
            tg.uniform = false;
            Object prior = builder.getRaw(tg.tagId);
            if (prior instanceof RecipeSummary single) {
                for (String item : tg.normItems) {
                    builder.addDedupScan(item, single);
                }
            } else if (prior instanceof RecipeBucket bucket) {
                for (int rIdx = 0; rIdx < bucket.size; rIdx++) {
                    RecipeSummary pr = bucket.items[rIdx];
                    for (String item : tg.normItems) {
                        builder.addDedupScan(item, pr);
                    }
                }
            }
        }

        private static void addDivergentTagItems(
                TagGroup tg, List<String> itemIds, RecipeSummary r, CompactRecipeMapBuilder builder) {
            if (tg.extraUnion == null) {
                tg.extraUnion = LinkedHashSet.newLinkedHashSet(tg.normItems.length + itemIds.size());
                Collections.addAll(tg.extraUnion, tg.normItems);
            }
            for (int k = 0, m = itemIds.size(); k < m; k++) {
                String norm = itemIds.get(k);
                if (!norm.isEmpty()) {
                    tg.extraUnion.add(norm);
                    builder.addDedupScan(norm, r);
                }
            }
        }

        private static String[] dedupeItemArray(List<String> itemIds) {
            int n = itemIds.size();
            if (n == 0) {
                return EMPTY_STRINGS;
            }
            String[] out = new String[n];
            int count = 0;
            for (int i = 0; i < n; i++) {
                String norm = itemIds.get(i);
                if (norm.isEmpty()) {
                    continue;
                }
                boolean dup = false;
                for (int j = 0; j < count; j++) {
                    if (out[j].equals(norm)) {
                        dup = true;
                        break;
                    }
                }
                if (!dup) {
                    out[count++] = norm;
                }
            }
            if (count == 0) {
                return EMPTY_STRINGS;
            }
            return count == out.length ? out : Arrays.copyOf(out, count);
        }

        private static boolean sameItems(List<String> incoming, String[] canonicalNorm) {
            if (incoming.size() != canonicalNorm.length) {
                return false;
            }
            for (int i = 0; i < canonicalNorm.length; i++) {
                String item = incoming.get(i);
                if (item != canonicalNorm[i] && !item.equals(canonicalNorm[i])) {
                    return false;
                }
            }
            return true;
        }

        Map<String, List<String>> tagToItems() {
            return ensureBuilt().tagToItems;
        }

        @Override
        public int size() {
            return ensureBuilt().totalDistinctKeys;
        }

        @Override
        public boolean isEmpty() {
            return ensureBuilt().totalDistinctKeys == 0;
        }

        @Override
        public boolean containsKey(Object key) {
            Materialized m = ensureBuilt();
            return m.directAndTag.containsKey(key) || m.itemToUniformTags.containsKey(key);
        }

        @Override
        public List<RecipeSummary> get(Object key) {
            return ensureBuilt().lookup(key);
        }

        @Override
        public List<RecipeSummary> getOrDefault(Object key, List<RecipeSummary> defaultValue) {
            List<RecipeSummary> res = ensureBuilt().lookup(key);
            return res != null ? res : defaultValue;
        }

        @Override
        public Set<String> keySet() {
            Materialized m = ensureBuilt();
            if (m.itemToUniformTags.isEmpty()) {
                return m.directAndTag.keySet();
            }
            return new AbstractSet<>() {
                @Override
                public int size() {
                    return m.totalDistinctKeys;
                }

                @Override
                public boolean contains(Object o) {
                    return m.directAndTag.containsKey(o) || m.itemToUniformTags.containsKey(o);
                }

                @Override
                public Iterator<String> iterator() {
                    return new Iterator<>() {
                        private final Iterator<String> directIt = m.directAndTag.keySet().iterator();
                        private final Iterator<String> extraIt = m.itemToUniformTags.keySet().iterator();
                        private String nextExtra = advanceExtra();

                        private String advanceExtra() {
                            while (extraIt.hasNext()) {
                                String cand = extraIt.next();
                                if (!m.directAndTag.containsKey(cand)) {
                                    return cand;
                                }
                            }
                            return null;
                        }

                        @Override
                        public boolean hasNext() {
                            return directIt.hasNext() || nextExtra != null;
                        }

                        @Override
                        public String next() {
                            if (directIt.hasNext()) {
                                return directIt.next();
                            }
                            if (nextExtra != null) {
                                String cur = nextExtra;
                                nextExtra = advanceExtra();
                                return cur;
                            }
                            throw new NoSuchElementException();
                        }
                    };
                }
            };
        }

        @Override
        public Set<Entry<String, List<RecipeSummary>>> entrySet() {
            Materialized m = ensureBuilt();
            if (m.itemToUniformTags.isEmpty()) {
                return m.directAndTag.entrySet();
            }
            return new AbstractSet<>() {
                @Override
                public int size() {
                    return m.totalDistinctKeys;
                }

                @Override
                public Iterator<Entry<String, List<RecipeSummary>>> iterator() {
                    Iterator<String> keyIt = keySet().iterator();
                    return new Iterator<>() {
                        @Override
                        public boolean hasNext() {
                            return keyIt.hasNext();
                        }

                        @Override
                        public Entry<String, List<RecipeSummary>> next() {
                            String k = keyIt.next();
                            return new SimpleImmutableEntry<>(k, m.lookup(k));
                        }
                    };
                }
            };
        }
    }

    private static Map<String, List<String>> buildTagToItemsFallback(List<RecipeSummary> recipes) {
        if (recipes == null || recipes.isEmpty()) {
            return Map.of();
        }
        Map<String, LinkedHashSet<String>> map = new HashMap<>();
        for (int i = 0, n = recipes.size(); i < n; i++) {
            RecipeSummary r = recipes.get(i);
            for (IngredientChoice c : r.ingredients()) {
                if (!c.tag().isEmpty() && !c.itemIds().isEmpty()) {
                    String normTag = normalizeIngredientLookupKey(c.tag());
                    LinkedHashSet<String> set = map.computeIfAbsent(normTag, k -> new LinkedHashSet<>());
                    for (String id : c.itemIds()) {
                        String norm = normalizeIngredientLookupKey(id);
                        if (!norm.isEmpty()) {
                            set.add(norm);
                        }
                    }
                }
            }
        }
        if (map.isEmpty()) {
            return Map.of();
        }
        Map<String, List<String>> out = HashMap.newHashMap(map.size());
        for (Map.Entry<String, LinkedHashSet<String>> e : map.entrySet()) {
            out.put(e.getKey(), new FixedList<>(e.getValue().toArray(new String[0])));
        }
        return Collections.unmodifiableMap(out);
    }

    /**
     * Zero-boxing flat accumulator for {@link #collectRawMaterials(RecipeTreeNode)}.
     */
    private static final class RawMaterialAccumulator {
        private static final int LINEAR_LIMIT = 24;

        private String[] keys = new String[16];
        private int[] counts = new int[16];
        private int size;
        private int[] indexTable; // Lazily allocated only if size exceeds LINEAR_LIMIT.
        private int tableMask;
        boolean inUse;

        void reset() {
            this.size = 0;
            this.inUse = true;
            if (this.indexTable != null) {
                Arrays.fill(this.indexTable, 0);
            }
        }

        void release() {
            Arrays.fill(keys, 0, size, null);
            this.size = 0;
            if (this.indexTable != null) {
                if (this.indexTable.length > 256) {
                    this.indexTable = null;
                } else {
                    Arrays.fill(this.indexTable, 0);
                }
            }
            if (this.keys.length > 128) {
                this.keys = new String[16];
                this.counts = new int[16];
            }
            this.inUse = false;
        }

        void add(String key, int delta) {
            if (indexTable != null) {
                int slot = mixHash(key.hashCode()) & tableMask;
                while (true) {
                    int entry = indexTable[slot];
                    if (entry == 0) {
                        int idx = append(key, delta);
                        indexTable[slot] = idx + 1;
                        if (size * 3 >= indexTable.length * 2) {
                            rebuildIndexTable(indexTable.length << 1);
                        }
                        return;
                    }
                    int idx = entry - 1;
                    if (keys[idx] == key || keys[idx].equals(key)) {
                        counts[idx] = saturatingAdd(counts[idx], delta);
                        return;
                    }
                    slot = (slot + 1) & tableMask;
                }
            }
            for (int i = 0; i < size; i++) {
                if (keys[i] == key || keys[i].equals(key)) {
                    counts[i] = saturatingAdd(counts[i], delta);
                    return;
                }
            }
            append(key, delta);
            if (size >= LINEAR_LIMIT) {
                rebuildIndexTable(64);
            }
        }

        private int append(String key, int delta) {
            if (size == keys.length) {
                int newCap = keys.length << 1;
                keys = Arrays.copyOf(keys, newCap);
                counts = Arrays.copyOf(counts, newCap);
            }
            int idx = size++;
            keys[idx] = key;
            counts[idx] = Math.max(0, delta);
            return idx;
        }

        private void rebuildIndexTable(int newCap) {
            int[] table = new int[newCap];
            int mask = newCap - 1;
            for (int i = 0; i < size; i++) {
                int slot = mixHash(keys[i].hashCode()) & mask;
                while (table[slot] != 0) {
                    slot = (slot + 1) & mask;
                }
                table[slot] = i + 1;
            }
            this.indexTable = table;
            this.tableMask = mask;
        }

        private void sortInPlace() {
            if (size <= 1) {
                return;
            }
            if (size <= 32) {
                // Insertion sort for tiny BOMs (typical 4..16 leaves): zero auxiliary allocations.
                for (int i = 1; i < size; i++) {
                    String k = keys[i];
                    int c = counts[i];
                    int j = i - 1;
                    while (j >= 0 && keys[j].compareTo(k) > 0) {
                        keys[j + 1] = keys[j];
                        counts[j + 1] = counts[j];
                        j--;
                    }
                    keys[j + 1] = k;
                    counts[j + 1] = c;
                }
            } else {
                Integer[] order = new Integer[size];
                for (int i = 0; i < size; i++) {
                    order[i] = i;
                }
                Arrays.sort(order, Comparator.comparing(i -> keys[i]));
                String[] sk = new String[size];
                int[] sc = new int[size];
                for (int i = 0; i < size; i++) {
                    int idx = order[i];
                    sk[i] = keys[idx];
                    sc[i] = counts[idx];
                }
                keys = sk;
                counts = sc;
            }
        }

        Map<String, Integer> freezeSorted() {
            if (size == 0) {
                return Map.of();
            }
            if (size == 1) {
                return Map.of(keys[0], counts[0]);
            }
            sortInPlace();
            // Always copy out because RawMaterialAccumulator arrays are pooled & reused.
            String[] fk = Arrays.copyOf(keys, size);
            int[] fc = Arrays.copyOf(counts, size);
            return new SortedStringIntMap(fk, fc);
        }

        void writeSortedToJson(JsonObject out) {
            if (size == 0) {
                return;
            }
            sortInPlace();
            for (int i = 0; i < size; i++) {
                out.add(keys[i], jsonInt(counts[i]));
            }
        }
    }

    /**
     * Compact immutable alphabetically-sorted {@code Map<String, Integer>} backed by parallel arrays.
     */
    private static final class SortedStringIntMap extends AbstractMap<String, Integer> {
        private final String[] keys;
        private final int[] values;

        SortedStringIntMap(String[] keys, int[] values) {
            this.keys = keys;
            this.values = values;
        }

        private int findIndex(Object key) {
            if (!(key instanceof String s)) {
                return -1;
            }
            if (keys.length <= 8) {
                for (int i = 0; i < keys.length; i++) {
                    if (keys[i].equals(s)) {
                        return i;
                    }
                }
                return -1;
            }
            return Arrays.binarySearch(keys, s);
        }

        @Override
        public int size() {
            return keys.length;
        }

        @Override
        public boolean isEmpty() {
            return keys.length == 0;
        }

        @Override
        public boolean containsKey(Object key) {
            return findIndex(key) >= 0;
        }

        @Override
        public Integer get(Object key) {
            int idx = findIndex(key);
            return idx >= 0 ? Integer.valueOf(values[idx]) : null;
        }

        @Override
        public void forEach(BiConsumer<? super String, ? super Integer> action) {
            Objects.requireNonNull(action);
            for (int i = 0; i < keys.length; i++) {
                action.accept(keys[i], Integer.valueOf(values[i]));
            }
        }

        @Override
        public Set<Entry<String, Integer>> entrySet() {
            return new AbstractSet<>() {
                @Override
                public int size() {
                    return keys.length;
                }

                @Override
                public Iterator<Entry<String, Integer>> iterator() {
                    return new Iterator<>() {
                        private int idx;

                        @Override
                        public boolean hasNext() {
                            return idx < keys.length;
                        }

                        @Override
                        public Entry<String, Integer> next() {
                            if (idx >= keys.length) {
                                throw new NoSuchElementException();
                            }
                            int i = idx++;
                            return new SimpleImmutableEntry<>(keys[i], Integer.valueOf(values[i]));
                        }
                    };
                }
            };
        }
    }

    private record JeiSweepResult(List<RecipeSummary> recipes, Map<String, TypeMeta> typeMeta) {
        static final JeiSweepResult EMPTY = new JeiSweepResult(List.of(), Map.of());
    }

    // -------------------------------------------------------------------------
    // Soft-Reflection JEI 26.4 Bridge (ZERO compile-time dependency on JEI)
    // -------------------------------------------------------------------------

    private static final class JeiRecipeBridge {
        private static volatile boolean initialized;
        private static volatile boolean classesFound;

        private static Method internalGetOptionalRuntime;
        private static Method internalGetClientSyncedRecipes;
        private static Method runtimeGetRecipeManager;
        private static Method runtimeGetJeiHelpers;
        private static Method helpersGetFocusFactory;
        private static Method focusFactoryCreateFocus;
        private static Method rmCreateCategoryLookup;
        private static Method rmCreateRecipeLookup;
        private static Method rmGetRecipeIngredients;
        private static Method catLookupLimitFocus;
        private static Method catLookupGet;
        private static Method recipeLookupLimitFocus;
        private static Method recipeLookupGet;
        private static Method categoryGetRecipeType;
        private static Method categoryGetTitle;
        private static Method categoryGetRegistryName;
        private static Method categoryGetIdentifier;
        private static Method jeiRecipeTypeGetUid;
        private static Method ingredientSupplierGetIngredients;
        private static Method typedIngredientGetItemStack;
        private static Method typedIngredientGetIngredient;

        private static Object roleInput;
        private static Object roleOutput;
        private static Object roleStation;
        private static Object vanillaItemStackType;

        private static void ensureInit() {
            if (initialized) {
                return;
            }
            synchronized (JeiRecipeBridge.class) {
                if (initialized) {
                    return;
                }
                try {
                    Class<?> internalCls = Class.forName("mezz.jei.common.Internal");
                    Class<?> runtimeCls = Class.forName("mezz.jei.api.runtime.IJeiRuntime");
                    Class<?> rmCls = Class.forName("mezz.jei.api.recipe.IRecipeManager");
                    Class<?> helpersCls = Class.forName("mezz.jei.api.helpers.IJeiHelpers");
                    Class<?> focusFactoryCls = Class.forName("mezz.jei.api.recipe.IFocusFactory");
                    Class<?> catLookupCls = Class.forName("mezz.jei.api.recipe.IRecipeCategoriesLookup");
                    Class<?> recipeLookupCls = Class.forName("mezz.jei.api.recipe.IRecipeLookup");
                    Class<?> categoryCls = Class.forName("mezz.jei.api.recipe.category.IRecipeCategory");
                    Class<?> jeiTypeCls = Class.forName("mezz.jei.api.recipe.types.IRecipeType");
                    Class<?> supplierCls = Class.forName("mezz.jei.api.ingredients.IIngredientSupplier");
                    Class<?> typedCls = Class.forName("mezz.jei.api.ingredients.ITypedIngredient");
                    Class<?> ingTypeCls = Class.forName("mezz.jei.api.ingredients.IIngredientType");
                    Class<?> roleCls = Class.forName("mezz.jei.api.recipe.RecipeIngredientRole");
                    Class<?> vanillaTypesCls = Class.forName("mezz.jei.api.constants.VanillaTypes");

                    internalGetOptionalRuntime = internalCls.getMethod("getOptionalJeiRuntime");
                    try {
                        internalGetClientSyncedRecipes = internalCls.getMethod("getClientSyncedRecipes");
                    } catch (NoSuchMethodException ignored) {
                        internalGetClientSyncedRecipes = null;
                    }
                    runtimeGetRecipeManager = runtimeCls.getMethod("getRecipeManager");
                    runtimeGetJeiHelpers = runtimeCls.getMethod("getJeiHelpers");
                    helpersGetFocusFactory = helpersCls.getMethod("getFocusFactory");
                    focusFactoryCreateFocus = focusFactoryCls.getMethod(
                            "createFocus", roleCls, ingTypeCls, Object.class);
                    rmCreateCategoryLookup = rmCls.getMethod("createRecipeCategoryLookup");
                    rmCreateRecipeLookup = rmCls.getMethod("createRecipeLookup", jeiTypeCls);
                    rmGetRecipeIngredients = rmCls.getMethod("getRecipeIngredients", categoryCls, Object.class);
                    catLookupLimitFocus = catLookupCls.getMethod("limitFocus", Collection.class);
                    catLookupGet = catLookupCls.getMethod("get");
                    recipeLookupLimitFocus = recipeLookupCls.getMethod("limitFocus", Collection.class);
                    recipeLookupGet = recipeLookupCls.getMethod("get");
                    categoryGetRecipeType = categoryCls.getMethod("getRecipeType");
                    categoryGetTitle = categoryCls.getMethod("getTitle");
                    try {
                        categoryGetRegistryName = categoryCls.getMethod("getRegistryName", Object.class);
                    } catch (NoSuchMethodException ignored) {
                        categoryGetRegistryName = null;
                    }
                    try {
                        categoryGetIdentifier = categoryCls.getMethod("getIdentifier", Object.class);
                    } catch (NoSuchMethodException ignored) {
                        categoryGetIdentifier = null;
                    }
                    jeiRecipeTypeGetUid = jeiTypeCls.getMethod("getUid");
                    ingredientSupplierGetIngredients = supplierCls.getMethod("getIngredients", roleCls);
                    typedIngredientGetItemStack = typedCls.getMethod("getItemStack");
                    typedIngredientGetIngredient = typedCls.getMethod("getIngredient");

                    Field inputField = roleCls.getField("INPUT");
                    Field outputField = roleCls.getField("OUTPUT");
                    Field stationField = roleCls.getField("CRAFTING_STATION");
                    roleInput = inputField.get(null);
                    roleOutput = outputField.get(null);
                    roleStation = stationField.get(null);
                    vanillaItemStackType = vanillaTypesCls.getField("ITEM_STACK").get(null);

                    classesFound = true;
                } catch (Throwable ignored) {
                    classesFound = false;
                } finally {
                    initialized = true;
                }
            }
        }

        static boolean isAvailable() {
            ensureInit();
            if (!classesFound) {
                return false;
            }
            return getRuntime() != null;
        }

        static Object getRuntime() {
            ensureInit();
            if (!classesFound) {
                return null;
            }
            try {
                Object opt = internalGetOptionalRuntime.invoke(null);
                if (opt instanceof Optional<?> o) {
                    return o.orElse(null);
                }
            } catch (Throwable ignored) {
                // JEI not initialized yet.
            }
            return null;
        }

        static RecipeMap getClientSyncedRecipeMap() {
            ensureInit();
            if (!classesFound || internalGetClientSyncedRecipes == null) {
                return null;
            }
            try {
                Object result = internalGetClientSyncedRecipes.invoke(null);
                return result instanceof RecipeMap rm ? rm : null;
            } catch (Throwable ignored) {
                return null;
            }
        }

        static JeiSweepResult sweepCategories(int maxPerType, int maxTotal) {
            Object runtime = getRuntime();
            if (runtime == null) {
                return JeiSweepResult.EMPTY;
            }
            List<RecipeSummary> collected = new ArrayList<>();
            Map<String, TypeMeta> typeMeta = new LinkedHashMap<>();
            try {
                Object recipeManager = runtimeGetRecipeManager.invoke(runtime);
                Object catLookup = rmCreateCategoryLookup.invoke(recipeManager);
                Object catStreamObj = catLookupGet.invoke(catLookup);
                if (!(catStreamObj instanceof Stream<?> catStream)) {
                    return JeiSweepResult.EMPTY;
                }
                List<?> categories;
                try (Stream<?> s = catStream) {
                    categories = s.toList();
                }

                for (Object category : categories) {
                    if (category == null) {
                        continue;
                    }
                    try {
                        Object jeiType = categoryGetRecipeType.invoke(category);
                        String typeUid = resolveJeiTypeUid(jeiType);
                        String title = resolveComponentText(categoryGetTitle.invoke(category));

                        Object recipeLookup = rmCreateRecipeLookup.invoke(recipeManager, jeiType);
                        Object streamObj = recipeLookupGet.invoke(recipeLookup);
                        if (!(streamObj instanceof Stream<?> recStream)) {
                            typeMeta.put(typeUid, new TypeMeta(title, "jei", 0));
                            continue;
                        }
                        int remainingBudget = Math.max(0, maxTotal - collected.size());
                        int takeLimit = Math.min(maxPerType, remainingBudget);
                        AtomicInteger counted = new AtomicInteger();
                        List<Object> sampleRecipes = new ArrayList<>(takeLimit);
                        try (Stream<?> s = recStream) {
                            s.forEach(r -> {
                                int n = counted.incrementAndGet();
                                if (n <= takeLimit && r != null) {
                                    sampleRecipes.add(r);
                                }
                            });
                        }
                        typeMeta.put(typeUid, new TypeMeta(title, "jei", counted.get()));
                        for (Object r : sampleRecipes) {
                            RecipeSummary summary = extractJeiRecipe(recipeManager, category, r, typeUid);
                            if (summary != null) {
                                collected.add(summary);
                            }
                        }
                    } catch (Throwable ignored) {
                        // Skip buggy modded JEI category without aborting sweep.
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] JEI sweep error: {}", t.toString());
            }
            return new JeiSweepResult(collected, typeMeta);
        }

        static List<RecipeSummary> queryByFocus(
                ItemStack stack, boolean asOutput, int maxPerType, int maxTotal) {
            Object runtime = getRuntime();
            if (runtime == null || stack == null || stack.isEmpty()) {
                return List.of();
            }
            List<RecipeSummary> collected = new ArrayList<>();
            try {
                Object recipeManager = runtimeGetRecipeManager.invoke(runtime);
                Object helpers = runtimeGetJeiHelpers.invoke(runtime);
                Object focusFactory = helpersGetFocusFactory.invoke(helpers);
                Object role = asOutput ? roleOutput : roleInput;
                Object focus = focusFactoryCreateFocus.invoke(focusFactory, role, vanillaItemStackType, stack);
                List<Object> focuses = List.of(focus);

                Object catLookup = rmCreateCategoryLookup.invoke(recipeManager);
                catLookup = catLookupLimitFocus.invoke(catLookup, focuses);
                List<?> categories;
                try (Stream<?> s = (Stream<?>) catLookupGet.invoke(catLookup)) {
                    categories = s.toList();
                }

                for (Object category : categories) {
                    if (collected.size() >= maxTotal) {
                        break;
                    }
                    if (category == null) {
                        continue;
                    }
                    try {
                        Object jeiType = categoryGetRecipeType.invoke(category);
                        String typeUid = resolveJeiTypeUid(jeiType);
                        Object recLookup = rmCreateRecipeLookup.invoke(recipeManager, jeiType);
                        recLookup = recipeLookupLimitFocus.invoke(recLookup, focuses);
                        int take = Math.min(maxPerType, maxTotal - collected.size());
                        List<?> recipes;
                        try (Stream<?> s = (Stream<?>) recipeLookupGet.invoke(recLookup)) {
                            recipes = s.limit(take).toList();
                        }
                        for (Object r : recipes) {
                            RecipeSummary summary = extractJeiRecipe(recipeManager, category, r, typeUid);
                            if (summary != null) {
                                collected.add(summary);
                                if (collected.size() >= maxTotal) {
                                    break;
                                }
                            }
                        }
                    } catch (Throwable ignored) {
                        // Isolate single modded category failure.
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] JEI focus query error: {}", t.toString());
            }
            return collected;
        }

        private static RecipeSummary extractJeiRecipe(
                Object recipeManager, Object category, Object recipe, String typeUid) {
            if (recipe == null) {
                return null;
            }
            String recipeId = resolveJeiRecipeId(category, recipe);
            List<RecipeOutput> outputs = new ArrayList<>();
            List<IngredientChoice> inputs = new ArrayList<>();
            String station = "";

            try {
                Object supplier = rmGetRecipeIngredients.invoke(recipeManager, category, recipe);
                if (supplier != null) {
                    extractJeiRoleOutputs(supplier, outputs);
                    extractJeiRoleInputs(supplier, inputs);
                    station = extractJeiStation(supplier);
                }
            } catch (Throwable ignored) {
                return null;
            }

            if (outputs.isEmpty() && inputs.isEmpty()) {
                return null;
            }
            return new RecipeSummary(
                    recipeId,
                    typeUid,
                    "jei",
                    station,
                    0,
                    0,
                    0,
                    0f,
                    Collections.unmodifiableList(outputs),
                    Collections.unmodifiableList(inputs),
                    List.of());
        }

        private static void extractJeiRoleOutputs(Object supplier, List<RecipeOutput> outputs) throws Exception {
            Object rawList = ingredientSupplierGetIngredients.invoke(supplier, roleOutput);
            if (!(rawList instanceof List<?> list)) {
                return;
            }
            Map<String, Integer> seen = new LinkedHashMap<>();
            for (Object typed : list) {
                if (typed == null) {
                    continue;
                }
                Optional<ItemStack> stackOpt = extractTypedItemStack(typed);
                if (stackOpt.isPresent() && !stackOpt.get().isEmpty()) {
                    String id = resolveItemId(stackOpt.get().getItem());
                    if (!id.isEmpty() && !id.equals("minecraft:air")) {
                        seen.merge(id, Math.max(1, stackOpt.get().getCount()), Math::max);
                    }
                    continue;
                }
                String fluidKey = extractReflectiveFluidKey(typedIngredientGetIngredient.invoke(typed));
                if (!fluidKey.isEmpty()) {
                    seen.putIfAbsent(fluidKey, 1);
                }
            }
            for (Map.Entry<String, Integer> e : seen.entrySet()) {
                outputs.add(new RecipeOutput(e.getKey(), e.getValue()));
            }
        }

        private static void extractJeiRoleInputs(Object supplier, List<IngredientChoice> inputs) throws Exception {
            Object rawList = ingredientSupplierGetIngredients.invoke(supplier, roleInput);
            if (!(rawList instanceof List<?> list)) {
                return;
            }
            for (Object typed : list) {
                if (typed == null) {
                    continue;
                }
                Optional<ItemStack> stackOpt = extractTypedItemStack(typed);
                if (stackOpt.isPresent() && !stackOpt.get().isEmpty()) {
                    String id = resolveItemId(stackOpt.get().getItem());
                    if (!id.isEmpty() && !id.equals("minecraft:air")) {
                        inputs.add(IngredientChoice.ofItem(id, Math.max(1, stackOpt.get().getCount())));
                    }
                    continue;
                }
                String fluidKey = extractReflectiveFluidKey(typedIngredientGetIngredient.invoke(typed));
                if (!fluidKey.isEmpty()) {
                    inputs.add(IngredientChoice.ofItem(fluidKey, 1));
                }
            }
        }

        private static String extractJeiStation(Object supplier) {
            try {
                Object rawList = ingredientSupplierGetIngredients.invoke(supplier, roleStation);
                if (rawList instanceof List<?> list && !list.isEmpty()) {
                    Optional<ItemStack> stackOpt = extractTypedItemStack(list.get(0));
                    if (stackOpt.isPresent() && !stackOpt.get().isEmpty()) {
                        return resolveItemId(stackOpt.get().getItem());
                    }
                }
            } catch (Throwable ignored) {
                // Optional station lookup.
            }
            return "";
        }

        @SuppressWarnings("unchecked")
        private static Optional<ItemStack> extractTypedItemStack(Object typedIngredient) {
            try {
                Object opt = typedIngredientGetItemStack.invoke(typedIngredient);
                if (opt instanceof Optional<?> o && o.isPresent() && o.get() instanceof ItemStack s) {
                    return Optional.of(s);
                }
            } catch (Throwable ignored) {
                // Not an item stack ingredient.
            }
            return Optional.empty();
        }

        private static final MethodHandle NO_FLUID_HANDLE = MethodHandles.constant(Object.class, null);
        private static final Map<Class<?>, MethodHandle> FLUID_GETTER_CACHE = new ConcurrentHashMap<>();

        private static String extractReflectiveFluidKey(Object ingredient) {
            if (ingredient == null) {
                return "";
            }
            Class<?> cls = ingredient.getClass();
            MethodHandle mh = FLUID_GETTER_CACHE.computeIfAbsent(cls, c -> {
                if (!c.getName().contains("FluidStack")) {
                    return NO_FLUID_HANDLE;
                }
                try {
                    Method getFluid = c.getMethod("getFluid");
                    return MethodHandles.publicLookup().unreflect(getFluid);
                } catch (Throwable ignored) {
                    return NO_FLUID_HANDLE;
                }
            });
            if (mh == NO_FLUID_HANDLE) {
                return "";
            }
            try {
                Object fluid = mh.invoke(ingredient);
                if (fluid instanceof net.minecraft.world.level.material.Fluid f) {
                    Identifier key = BuiltInRegistries.FLUID.getKey(f);
                    if (key != null) {
                        return "fluid:" + key;
                    }
                }
            } catch (Throwable ignored) {
                // Skip non-standard fluid wrapper.
            }
            return "";
        }

        private static String resolveJeiTypeUid(Object jeiType) {
            if (jeiType == null) {
                return "jei:unknown";
            }
            try {
                Object uid = jeiRecipeTypeGetUid.invoke(jeiType);
                if (uid != null) {
                    return normalizeTypeId(uid.toString());
                }
            } catch (Throwable ignored) {
                // Fallback below.
            }
            return "jei:unknown";
        }

        private static String resolveJeiRecipeId(Object category, Object recipe) {
            if (recipe instanceof RecipeHolder<?> rh && rh.id() != null && rh.id().identifier() != null) {
                return rh.id().identifier().toString();
            }
            if (categoryGetRegistryName != null) {
                try {
                    Object reg = categoryGetRegistryName.invoke(category, recipe);
                    if (reg != null) {
                        return reg.toString();
                    }
                } catch (Throwable ignored) {
                    // Try getIdentifier next.
                }
            }
            if (categoryGetIdentifier != null) {
                try {
                    Object id = categoryGetIdentifier.invoke(category, recipe);
                    if (id != null) {
                        return id.toString();
                    }
                } catch (Throwable ignored) {
                    // Leave blank for content-based dedupe key.
                }
            }
            return "";
        }

        private static String resolveComponentText(Object component) {
            if (component instanceof Component c) {
                return c.getString();
            }
            return component == null ? "" : component.toString();
        }
    }
}
