package com.oalgocraft.mind.knowledge;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.concurrent.ConcurrentHashMap;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.ConcurrentModificationException;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.TreeMap;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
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
        List<RecipeSummary> collected = new ArrayList<>(snapshot.byOutput().getOrDefault(itemId, List.of()));
        boolean jeiUsed = false;
        boolean jeiAvailable = JeiRecipeBridge.isAvailable();
        if (includeJei && jeiAvailable) {
            List<RecipeSummary> jeiMatches = queryJeiByFocus(itemId, true, MAX_JEI_FOCUS_TOTAL_RECIPES);
            if (!jeiMatches.isEmpty()) {
                jeiUsed = true;
                collected = mergeRecipeLists(collected, jeiMatches);
            }
        }

        List<RecipeSummary> filtered = filterByType(collected, typeFilter);
        filtered.sort(RECIPE_DISPLAY_ORDER);

        JsonArray arr = new JsonArray();
        int count = Math.min(limit, filtered.size());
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
        List<RecipeSummary> collected = new ArrayList<>(snapshot.byIngredient().getOrDefault(lookupKey, List.of()));
        boolean jeiUsed = false;
        boolean jeiAvailable = JeiRecipeBridge.isAvailable();
        if (includeJei && jeiAvailable && !lookupKey.startsWith("#")) {
            List<RecipeSummary> jeiMatches = queryJeiByFocus(lookupKey, false, MAX_JEI_FOCUS_TOTAL_RECIPES);
            if (!jeiMatches.isEmpty()) {
                jeiUsed = true;
                collected = mergeRecipeLists(collected, jeiMatches);
            }
        }

        List<RecipeSummary> filtered = filterByType(collected, typeFilter);
        filtered.sort(RECIPE_DISPLAY_ORDER);

        JsonArray arr = new JsonArray();
        int count = Math.min(limit, filtered.size());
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

        TreeBuildState stats = new TreeBuildState(DEFAULT_MAX_TREE_NODES);
        Set<String> visiting = new LinkedHashSet<>();
        RecipeTreeNode root = buildNode(itemId, requestedCount, 0, maxDepth, graph, visiting, stats);
        Map<String, Integer> rawMaterials = collectRawMaterials(root);

        JsonObject rawJson = new JsonObject();
        for (Map.Entry<String, Integer> e : rawMaterials.entrySet()) {
            rawJson.addProperty(e.getKey(), e.getValue());
        }
        JsonArray cyclesJson = new JsonArray();
        for (String c : stats.cycleItems) {
            cyclesJson.add(c);
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("item", itemId);
        out.addProperty("count", requestedCount);
        out.addProperty("maxDepth", maxDepth);
        out.addProperty("nodeCount", stats.nodeCount);
        out.addProperty("truncated", stats.truncated);
        out.addProperty("cycleDetected", !stats.cycleItems.isEmpty());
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

        JsonArray typesJson = new JsonArray();
        int matched = 0;
        for (RecipeTypeStats typeStats : allTypes) {
            if (!query.isEmpty()) {
                boolean hit = typeStats.type().toLowerCase(Locale.ROOT).contains(query)
                        || typeStats.title().toLowerCase(Locale.ROOT).contains(query);
                if (!hit) {
                    continue;
                }
            }
            if (!sourceFilter.isEmpty() && !typeStats.source().toLowerCase(Locale.ROOT).contains(sourceFilter)) {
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
        Map<String, RecipeSummary> dedup = new LinkedHashMap<>();
        List<String> sources = new ArrayList<>();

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
        List<RecipeSummary> results = new ArrayList<>(Math.min(holders.size(), 1024));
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
        List<String> itemIds = new ArrayList<>();
        Set<String> foundTags = new LinkedHashSet<>();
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
        List<String> itemIds = new ArrayList<>();
        Set<String> foundTags = new LinkedHashSet<>();
        try {
            HolderSet<Item> values = ingredient.getValues();
            if (values != null) {
                values.unwrapKey().ifPresent(key -> {
                    String tagStr = "#" + key.location();
                    foundTags.add(tagStr);
                });
                values.stream().limit(MAX_TAG_INDEX_ITEMS).forEach(holder -> {
                    String id = resolveItemHolderId(holder);
                    if (!id.isEmpty()) {
                        itemIds.add(id);
                    }
                });
            }
        } catch (Throwable ignored) {
            // Fallback to SlotDisplay below.
        }
        if (itemIds.isEmpty() && foundTags.isEmpty()) {
            try {
                collectSlotDisplayItems(ingredient.display(), itemIds, foundTags, displayCtx, 0);
            } catch (Throwable ignored) {
                // Ignore custom ingredient display errors.
            }
        }
        if (itemIds.isEmpty() && foundTags.isEmpty()) {
            return;
        }
        tags.addAll(foundTags);
        String primaryTag = foundTags.isEmpty() ? "" : foundTags.iterator().next();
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
        if (slot == null) {
            return "";
        }
        List<String> ids = new ArrayList<>();
        Set<String> tags = new LinkedHashSet<>();
        collectSlotDisplayItems(slot, ids, tags, displayCtx, 0);
        return ids.isEmpty() ? "" : ids.get(0);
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
                holderSet.stream().limit(MAX_TAG_INDEX_ITEMS - itemIds.size()).forEach(holder -> {
                    String id = resolveItemHolderId(holder);
                    if (!id.isEmpty()) {
                        itemIds.add(id);
                    }
                });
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
        Map<String, RecipeSummary> dedup = new LinkedHashMap<>();
        if (recipes != null) {
            addAllDeduplicated(dedup, recipes);
        }

        List<RecipeSummary> all = new ArrayList<>(dedup.values());
        Map<String, List<RecipeSummary>> byOutputMut = new HashMap<>();
        Map<String, List<RecipeSummary>> byIngredientMut = new HashMap<>();
        Map<String, MutableTypeBucket> byTypeMut = new TreeMap<>();

        for (RecipeSummary r : all) {
            String typeKey = normalizeTypeId(r.type());
            MutableTypeBucket bucket = byTypeMut.computeIfAbsent(
                    typeKey, k -> new MutableTypeBucket(k, "", r.source()));
            bucket.record(r);

            Set<String> seenOutputs = new HashSet<>();
            for (RecipeOutput out : r.outputs()) {
                String outId = normalizeItemId(out.itemId());
                if (!outId.isEmpty() && seenOutputs.add(outId)) {
                    byOutputMut.computeIfAbsent(outId, k -> new ArrayList<>()).add(r);
                }
            }

            Set<String> seenInputs = new HashSet<>();
            for (IngredientChoice choice : r.ingredients()) {
                if (!choice.tag().isEmpty() && seenInputs.add(choice.tag())) {
                    byIngredientMut.computeIfAbsent(choice.tag(), k -> new ArrayList<>()).add(r);
                }
                for (String ingId : choice.itemIds()) {
                    String norm = normalizeIngredientLookupKey(ingId);
                    if (!norm.isEmpty() && seenInputs.add(norm)) {
                        byIngredientMut.computeIfAbsent(norm, k -> new ArrayList<>()).add(r);
                    }
                }
            }
            for (String tag : r.ingredientTags()) {
                String normTag = normalizeIngredientLookupKey(tag);
                if (!normTag.isEmpty() && seenInputs.add(normTag)) {
                    byIngredientMut.computeIfAbsent(normTag, k -> new ArrayList<>()).add(r);
                }
            }
        }

        if (extraTypeMeta != null) {
            for (Map.Entry<String, TypeMeta> entry : extraTypeMeta.entrySet()) {
                String typeKey = normalizeTypeId(entry.getKey());
                TypeMeta meta = entry.getValue();
                MutableTypeBucket bucket = byTypeMut.computeIfAbsent(
                        typeKey, k -> new MutableTypeBucket(k, meta.title(), meta.source()));
                bucket.mergeMeta(meta);
            }
        }

        Map<String, List<RecipeSummary>> byOutput = freezeListMap(byOutputMut);
        Map<String, List<RecipeSummary>> byIngredient = freezeListMap(byIngredientMut);
        Map<String, RecipeTypeStats> byType = new LinkedHashMap<>();
        for (MutableTypeBucket b : byTypeMut.values()) {
            byType.put(b.type, b.freeze());
        }

        return new RecipeIndexSnapshot(
                source == null || source.isBlank() ? "unknown" : source,
                all.size(),
                Collections.unmodifiableList(all),
                byOutput,
                byIngredient,
                Collections.unmodifiableMap(byType));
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
        TreeBuildState state = new TreeBuildState(safeMaxNodes);
        Set<String> visiting = new LinkedHashSet<>();
        return buildNode(normalizedTarget, safeCount, 0, safeDepth, safeGraph, visiting, state);
    }

    private static RecipeTreeNode buildNode(
            String itemId,
            int requiredCount,
            int depth,
            int maxDepth,
            Map<String, List<RecipeSummary>> byOutput,
            Set<String> visiting,
            TreeBuildState state) {
        state.nodeCount++;
        if (itemId == null || itemId.isEmpty()) {
            return new RecipeTreeNode("", requiredCount, depth, false, false, true,
                    "", "", 0, 0, List.of());
        }
        if (visiting.contains(itemId)) {
            state.cycleItems.add(itemId);
            return new RecipeTreeNode(itemId, requiredCount, depth, true, false, false,
                    "", "", 0, 0, List.of());
        }

        List<RecipeSummary> candidates = byOutput.getOrDefault(itemId, List.of());
        if (candidates.isEmpty()) {
            return new RecipeTreeNode(itemId, requiredCount, depth, false, false, true,
                    "", "", 0, 0, List.of());
        }

        RecipeSummary chosen = selectBestRecipe(itemId, candidates, visiting);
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

        // Aggregate duplicate ingredients within the selected recipe (e.g., 3 iron_ingot + 2 stick).
        Map<String, Integer> aggregated = new LinkedHashMap<>();
        for (IngredientChoice choice : chosen.ingredients()) {
            String ingId = pickPreferredIngredient(choice, visiting, byOutput);
            if (ingId.isEmpty()) {
                continue;
            }
            int qty = Math.max(1, choice.count());
            aggregated.merge(ingId, qty, RecipeKnowledgeIndex::saturatingAdd);
        }

        visiting.add(itemId);
        List<RecipeTreeNode> children = new ArrayList<>(aggregated.size());
        try {
            for (Map.Entry<String, Integer> entry : aggregated.entrySet()) {
                if (state.nodeCount >= state.maxNodes) {
                    state.truncated = true;
                    break;
                }
                int childRequired = saturatingMul(entry.getValue(), batches);
                children.add(buildNode(
                        entry.getKey(), childRequired, depth + 1, maxDepth, byOutput, visiting, state));
            }
        } finally {
            visiting.remove(itemId);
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
                Collections.unmodifiableList(children));
    }

    private static RecipeSummary selectBestRecipe(
            String targetItem,
            List<RecipeSummary> candidates,
            Set<String> visiting) {
        RecipeSummary best = null;
        int bestScore = Integer.MAX_VALUE;
        for (RecipeSummary r : candidates) {
            if (r == null) {
                continue;
            }
            boolean referencesAncestor = false;
            for (IngredientChoice c : r.ingredients()) {
                String p = c.primaryItemId();
                if (p.equals(targetItem) || visiting.contains(p)) {
                    referencesAncestor = true;
                    break;
                }
            }
            int score = 0;
            if (referencesAncestor) {
                score += 10_000;
            }
            score += recipeTypePriority(r.type()) * 100;
            if ("jei".equals(r.source())) {
                score += 50;
            }
            score += Math.min(40, r.ingredients().size());
            if (best == null
                    || score < bestScore
                    || (score == bestScore && r.id().compareTo(best.id()) < 0)) {
                best = r;
                bestScore = score;
            }
        }
        return best;
    }

    private static String pickPreferredIngredient(
            IngredientChoice choice,
            Set<String> visiting,
            Map<String, List<RecipeSummary>> byOutput) {
        List<String> ids = choice.itemIds();
        if (ids.isEmpty()) {
            return choice.tag();
        }
        // Prefer first item that doesn't loop back into an ancestor; prefer items with a recipe or raw vanilla items.
        String fallback = normalizeIngredientLookupKey(ids.get(0));
        for (String raw : ids) {
            String norm = normalizeIngredientLookupKey(raw);
            if (!norm.isEmpty() && !visiting.contains(norm)) {
                if (norm.startsWith("minecraft:") || !byOutput.containsKey(norm)) {
                    return norm;
                }
                fallback = norm;
            }
        }
        for (String raw : ids) {
            String norm = normalizeIngredientLookupKey(raw);
            if (!norm.isEmpty() && !visiting.contains(norm)) {
                return norm;
            }
        }
        return fallback;
    }

    /**
     * Sums leaf {@code baseMaterial} requirements across a resolved {@link RecipeTreeNode}.
     */
    public static Map<String, Integer> collectRawMaterials(RecipeTreeNode root) {
        Map<String, Integer> totals = new TreeMap<>();
        if (root != null) {
            accumulateRaw(root, totals);
        }
        return Collections.unmodifiableMap(totals);
    }

    private static void accumulateRaw(RecipeTreeNode node, Map<String, Integer> totals) {
        if (node.children().isEmpty()) {
            if ((node.baseMaterial() || node.depthLimited()) && !node.cycle() && !node.itemId().isEmpty()) {
                totals.merge(node.itemId(), node.requiredCount(), RecipeKnowledgeIndex::saturatingAdd);
            }
            return;
        }
        for (RecipeTreeNode child : node.children()) {
            accumulateRaw(child, totals);
        }
    }

    public static boolean containsCycle(RecipeTreeNode root) {
        if (root == null) {
            return false;
        }
        if (root.cycle()) {
            return true;
        }
        for (RecipeTreeNode child : root.children()) {
            if (containsCycle(child)) {
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // Deduplication, Normalization & Math Helpers
    // -------------------------------------------------------------------------

    private static final Comparator<RecipeSummary> RECIPE_DISPLAY_ORDER =
            Comparator.comparingInt((RecipeSummary r) -> recipeTypePriority(r.type()))
                    .thenComparing(RecipeSummary::source)
                    .thenComparing(RecipeSummary::type)
                    .thenComparing(RecipeSummary::id);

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
        Map<String, RecipeSummary> dedup = new LinkedHashMap<>();
        addAllDeduplicated(dedup, a);
        addAllDeduplicated(dedup, b);
        return new ArrayList<>(dedup.values());
    }

    private static List<RecipeSummary> filterByType(List<RecipeSummary> list, String typeFilter) {
        if (typeFilter == null || typeFilter.isEmpty()) {
            return new ArrayList<>(list);
        }
        List<RecipeSummary> out = new ArrayList<>();
        for (RecipeSummary r : list) {
            String rt = normalizeTypeId(r.type());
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
        Map<String, TypeMeta> out = new LinkedHashMap<>();
        for (Map.Entry<String, String> e : eventTypes.entrySet()) {
            out.put(e.getKey(), new TypeMeta("", e.getValue(), 0));
        }
        return out;
    }

    private static Map<String, List<RecipeSummary>> freezeListMap(Map<String, List<RecipeSummary>> raw) {
        Map<String, List<RecipeSummary>> frozen = new HashMap<>(raw.size());
        for (Map.Entry<String, List<RecipeSummary>> e : raw.entrySet()) {
            List<RecipeSummary> list = e.getValue();
            list.sort(RECIPE_DISPLAY_ORDER);
            frozen.put(e.getKey(), Collections.unmodifiableList(list));
        }
        return Collections.unmodifiableMap(frozen);
    }

    private static List<String> dedupeLimited(List<String> input, int limit) {
        if (input == null || input.isEmpty()) {
            return List.of();
        }
        LinkedHashSet<String> set = new LinkedHashSet<>();
        for (String s : input) {
            if (s != null && !s.isBlank()) {
                set.add(normalizeIngredientLookupKey(s));
                if (set.size() >= limit) {
                    break;
                }
            }
        }
        return Collections.unmodifiableList(new ArrayList<>(set));
    }

    public static String normalizeItemId(String raw) {
        if (raw == null) {
            return "";
        }
        String s = raw.trim().toLowerCase(Locale.ROOT);
        if (s.isEmpty()) {
            return "";
        }
        if (s.startsWith("#")) {
            return normalizeIngredientLookupKey(s);
        }
        if (s.startsWith("fluid:")) {
            return s;
        }
        return s.indexOf(':') >= 0 ? s : "minecraft:" + s;
    }

    private static String normalizeIngredientLookupKey(String raw) {
        if (raw == null) {
            return "";
        }
        String s = raw.trim().toLowerCase(Locale.ROOT);
        if (s.isEmpty()) {
            return "";
        }
        if (s.startsWith("#")) {
            String body = s.substring(1);
            return body.indexOf(':') >= 0 ? "#" + body : "#minecraft:" + body;
        }
        if (s.startsWith("fluid:")) {
            return s;
        }
        return s.indexOf(':') >= 0 ? s : "minecraft:" + s;
    }

    public static String normalizeTypeId(String raw) {
        if (raw == null) {
            return "unknown";
        }
        String s = raw.trim().toLowerCase(Locale.ROOT);
        if (s.isEmpty()) {
            return "unknown";
        }
        return s.indexOf(':') >= 0 ? s : "minecraft:" + s;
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
            o.addProperty("count", count);
            return o;
        }
    }

    public record IngredientChoice(List<String> itemIds, int count, String tag) {
        public IngredientChoice {
            itemIds = itemIds == null ? List.of() : Collections.unmodifiableList(new ArrayList<>(itemIds));
            count = Math.max(1, count);
            tag = tag == null ? "" : tag.trim().toLowerCase(Locale.ROOT);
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
            o.addProperty("count", count);
            if (!tag.isEmpty()) {
                o.addProperty("tag", tag);
            }
            JsonArray arr = new JsonArray();
            int cap = Math.min(MAX_TAG_JSON_ITEMS, itemIds.size());
            for (int i = 0; i < cap; i++) {
                arr.add(itemIds.get(i));
            }
            o.add("items", arr);
            if (itemIds.size() > cap) {
                o.addProperty("totalItems", itemIds.size());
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
            outputs = outputs == null ? List.of() : Collections.unmodifiableList(new ArrayList<>(outputs));
            ingredients = ingredients == null ? List.of() : Collections.unmodifiableList(new ArrayList<>(ingredients));
            ingredientTags = ingredientTags == null ? List.of()
                    : Collections.unmodifiableList(new ArrayList<>(ingredientTags));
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
            List<IngredientChoice> choices = new ArrayList<>();
            if (ingredientIds != null) {
                for (String ing : ingredientIds) {
                    choices.add(IngredientChoice.ofItem(ing, 1));
                }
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
            String norm = normalizeItemId(itemId);
            for (RecipeOutput out : outputs) {
                if (out.itemId().equals(norm)) {
                    return Math.max(1, out.count());
                }
            }
            return outputs.isEmpty() ? 1 : Math.max(1, outputs.get(0).count());
        }

        String dedupeKey() {
            if (!id.isEmpty()) {
                return type + "|" + id;
            }
            StringBuilder sb = new StringBuilder(type).append("|anon|");
            for (RecipeOutput o : outputs) {
                sb.append(o.itemId()).append('x').append(o.count()).append(',');
            }
            sb.append("<-");
            for (IngredientChoice c : ingredients) {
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
            o.addProperty("type", type);
            o.addProperty("source", source);
            if (!station.isEmpty()) {
                o.addProperty("station", station);
            }
            if (width > 0 && height > 0) {
                o.addProperty("width", width);
                o.addProperty("height", height);
            }
            if (durationTicks > 0) {
                o.addProperty("durationTicks", durationTicks);
            }
            if (experience > 0f) {
                o.addProperty("experience", experience);
            }
            JsonArray outs = new JsonArray();
            for (RecipeOutput out : outputs) {
                outs.add(out.toJson());
            }
            o.add("outputs", outs);

            JsonArray ings = new JsonArray();
            for (IngredientChoice ing : ingredients) {
                ings.add(ing.toJson());
            }
            o.add("ingredients", ings);

            if (!ingredientTags.isEmpty()) {
                JsonArray tagsArr = new JsonArray();
                for (String t : ingredientTags) {
                    tagsArr.add(t);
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
            samples = samples == null ? List.of() : Collections.unmodifiableList(new ArrayList<>(samples));
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("type", type);
            if (!title.isEmpty()) {
                o.addProperty("title", title);
            }
            o.addProperty("source", source);
            o.addProperty("count", count);
            JsonArray arr = new JsonArray();
            for (RecipeSummary s : samples) {
                JsonObject compact = new JsonObject();
                compact.addProperty("id", s.id());
                JsonArray outs = new JsonArray();
                for (RecipeOutput ro : s.outputs()) {
                    outs.add(ro.itemId() + (ro.count() > 1 ? "x" + ro.count() : ""));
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
            o.addProperty("item", itemId);
            o.addProperty("requiredCount", requiredCount);
            o.addProperty("depth", depth);
            if (cycle) {
                o.addProperty("cycle", true);
            }
            if (depthLimited) {
                o.addProperty("depthLimited", true);
            }
            if (baseMaterial) {
                o.addProperty("baseMaterial", true);
            }
            if (!recipeId.isEmpty()) {
                o.addProperty("recipeId", recipeId);
            }
            if (!recipeType.isEmpty()) {
                o.addProperty("recipeType", recipeType);
            }
            if (outputCount > 0) {
                o.addProperty("outputCount", outputCount);
            }
            if (batches > 0) {
                o.addProperty("batches", batches);
            }
            if (!children.isEmpty()) {
                JsonArray arr = new JsonArray();
                for (RecipeTreeNode child : children) {
                    arr.add(child.toJson());
                }
                o.add("children", arr);
            }
            return o;
        }
    }

    private static final class TreeBuildState {
        final int maxNodes;
        int nodeCount;
        boolean truncated;
        final Set<String> cycleItems = new LinkedHashSet<>();

        TreeBuildState(int maxNodes) {
            this.maxNodes = maxNodes;
        }
    }

    private static final class MutableTypeBucket {
        final String type;
        String title;
        final Set<String> sources = new LinkedHashSet<>();
        int count;
        int reportedCount;
        final List<RecipeSummary> samples = new ArrayList<>();
        final Set<String> sampleOutputs = new HashSet<>();

        MutableTypeBucket(String type, String title, String source) {
            this.type = type;
            this.title = title == null ? "" : title;
            if (source != null && !source.isBlank()) {
                this.sources.add(source);
            }
        }

        void record(RecipeSummary r) {
            count++;
            if (r.source() != null && !r.source().isBlank()) {
                sources.add(r.source());
            }
            if (samples.size() < MAX_SAMPLES_PER_TYPE) {
                String outKey = r.outputs().isEmpty() ? r.id() : r.outputs().get(0).itemId();
                if (sampleOutputs.add(outKey) || samples.isEmpty()) {
                    samples.add(r);
                }
            }
        }

        void mergeMeta(TypeMeta meta) {
            if (title.isEmpty() && !meta.title().isEmpty()) {
                title = meta.title();
            }
            if (!meta.source().isBlank() && !meta.source().equals("unknown")) {
                sources.add(meta.source());
            }
            reportedCount = Math.max(reportedCount, meta.reportedCount());
        }

        RecipeTypeStats freeze() {
            String src = sources.isEmpty() ? "unknown" : String.join("+", sources);
            return new RecipeTypeStats(type, title, src, Math.max(count, reportedCount), samples);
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

        private static String extractReflectiveFluidKey(Object ingredient) {
            if (ingredient == null) {
                return "";
            }
            String clsName = ingredient.getClass().getName();
            if (!clsName.contains("FluidStack")) {
                return "";
            }
            try {
                Method getFluid = ingredient.getClass().getMethod("getFluid");
                Object fluid = getFluid.invoke(ingredient);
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
