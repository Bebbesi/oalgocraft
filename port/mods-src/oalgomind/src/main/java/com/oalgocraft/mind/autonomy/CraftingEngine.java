package com.oalgocraft.mind.autonomy;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.api.RpcHandler;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import com.oalgocraft.mind.core.TaskManager;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.inventory.CraftingScreen;
import net.minecraft.client.gui.screens.inventory.InventoryScreen;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.AbstractFurnaceMenu;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.inventory.CraftingMenu;
import net.minecraft.world.inventory.InventoryMenu;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Autonomous crafting dependency planner and live MC 26.4 container UI executor.
 * <p>
 * Pure-logic planning APIs ({@link #planCrafting}, {@link #mapRecipeToMenuSlots},
 * {@link #isFuelItem}, {@link #defaultVanillaRecipes}) have zero Minecraft runtime dependency
 * and can be tested directly in JUnit 5 without booting Minecraft.
 */
public final class CraftingEngine {
    public static final String STATION_INVENTORY_2X2 = "inventory_2x2";
    public static final String STATION_CRAFTING_TABLE = "crafting_table";
    public static final String STATION_FURNACE = "furnace";
    public static final String STATION_SMOKER = "smoker";
    public static final String STATION_BLAST_FURNACE = "blast_furnace";

    public static final int DEFAULT_MAX_PLAN_DEPTH = 16;
    private static final double MAX_INTERACT_REACH = 4.5;
    private static final int STATION_SEARCH_RADIUS = 4;
    private static final int OPEN_WAIT_TICKS = 25;
    private static final int RESULT_SYNC_WAIT_TICKS = 15;
    private static final int SWAP_WAIT_TICKS = 2;
    private static final int PLACE_WAIT_TICKS = 4;
    private static final int CLICK_COOLDOWN_TICKS = 1;
    private static final int RESULT_COLLECT_SYNC_TICKS = 3;
    private static final int MAX_FILL_SLOT_STALL_TICKS = 12;
    private static final int MAX_FILL_PICKUP_ATTEMPTS = 4;
    private static final int MAX_GRID_VERIFY_WAIT_TICKS = 3;
    private static final int MAX_CLEAR_GRID_ATTEMPTS = 12;
    private static final int MAX_ATOMIC_BURST_SLOTS = 9;
    private static final int FASTBENCH_BLIND_PROBE_WAIT_TICKS = 4;
    private static final int FASTBENCH_BLIND_COLLECT_WAIT_TICKS = 6;

    // Soft-reflection handle for optional OalgoCraft AgeLock check (fails open outside pack / in JUnit)
    private static volatile boolean ageLockProbed;
    private static volatile java.lang.reflect.Method ageLockIsLockedMethod;

    private static final Map<String, Set<String>> VANILLA_TAG_MEMBERS = Map.of(
            "#minecraft:oak_logs", Set.of(
                    "minecraft:oak_log", "minecraft:stripped_oak_log",
                    "minecraft:oak_wood", "minecraft:stripped_oak_wood"),
            "#minecraft:logs", Set.of(
                    "minecraft:oak_log", "minecraft:stripped_oak_log", "minecraft:oak_wood", "minecraft:stripped_oak_wood",
                    "minecraft:spruce_log", "minecraft:stripped_spruce_log", "minecraft:spruce_wood", "minecraft:stripped_spruce_wood",
                    "minecraft:birch_log", "minecraft:stripped_birch_log", "minecraft:birch_wood", "minecraft:stripped_birch_wood",
                    "minecraft:jungle_log", "minecraft:stripped_jungle_log", "minecraft:jungle_wood", "minecraft:stripped_jungle_wood",
                    "minecraft:acacia_log", "minecraft:stripped_acacia_log", "minecraft:acacia_wood", "minecraft:stripped_acacia_wood",
                    "minecraft:dark_oak_log", "minecraft:stripped_dark_oak_log", "minecraft:dark_oak_wood", "minecraft:stripped_dark_oak_wood",
                    "minecraft:mangrove_log", "minecraft:stripped_mangrove_log", "minecraft:mangrove_wood", "minecraft:stripped_mangrove_wood",
                    "minecraft:cherry_log", "minecraft:stripped_cherry_log", "minecraft:cherry_wood", "minecraft:stripped_cherry_wood",
                    "minecraft:pale_oak_log", "minecraft:stripped_pale_oak_log", "minecraft:pale_oak_wood", "minecraft:stripped_pale_oak_wood",
                    "minecraft:crimson_stem", "minecraft:stripped_crimson_stem", "minecraft:crimson_hyphae", "minecraft:stripped_crimson_hyphae",
                    "minecraft:warped_stem", "minecraft:stripped_warped_stem", "minecraft:warped_hyphae", "minecraft:stripped_warped_hyphae"),
            "#minecraft:planks", Set.of(
                    "minecraft:oak_planks", "minecraft:spruce_planks", "minecraft:birch_planks",
                    "minecraft:jungle_planks", "minecraft:acacia_planks", "minecraft:dark_oak_planks",
                    "minecraft:mangrove_planks", "minecraft:cherry_planks", "minecraft:pale_oak_planks",
                    "minecraft:bamboo_planks", "minecraft:crimson_planks", "minecraft:warped_planks")
    );

    private static final AtomicInteger TASK_SEQ = new AtomicInteger(1);
    private static volatile CraftingEngine INSTANCE;

    private static final List<String> DEFAULT_FUEL_ORDER = List.of(
            "minecraft:coal",
            "minecraft:charcoal",
            "minecraft:coal_block",
            "minecraft:dried_kelp_block",
            "minecraft:blaze_rod",
            "minecraft:oak_planks",
            "minecraft:spruce_planks",
            "minecraft:birch_planks",
            "minecraft:jungle_planks",
            "minecraft:acacia_planks",
            "minecraft:dark_oak_planks",
            "minecraft:mangrove_planks",
            "minecraft:cherry_planks",
            "minecraft:bamboo_planks",
            "minecraft:oak_log",
            "minecraft:spruce_log",
            "minecraft:birch_log",
            "minecraft:jungle_log",
            "minecraft:acacia_log",
            "minecraft:dark_oak_log",
            "minecraft:mangrove_log",
            "minecraft:cherry_log",
            "minecraft:stick",
            "minecraft:bamboo"
    );

    private final MindContext context;

    public CraftingEngine() {
        this(MindContext.get(), true);
    }

    public CraftingEngine(MindContext context, boolean registerInContext) {
        this.context = Objects.requireNonNull(context, "context");
        if (registerInContext) {
            register(context);
        }
    }

    /** Zero-arg static initializer discovered automatically by {@code OalgoMindMod}. */
    public static CraftingEngine init() {
        CraftingEngine existing = INSTANCE;
        if (existing != null) {
            existing.register(MindContext.get());
            return existing;
        }
        synchronized (CraftingEngine.class) {
            if (INSTANCE == null) {
                INSTANCE = new CraftingEngine(MindContext.get(), true);
            } else {
                INSTANCE.register(MindContext.get());
            }
            return INSTANCE;
        }
    }

    public void register() {
        register(this.context);
    }

    public void register(MindContext ctx) {
        ctx.registerService(CraftingEngine.class, this);
        ctx.registerRpc("craft.plan", this::rpcPlan);
        ctx.registerRpc("craft.execute", this::rpcExecute);
        ctx.registerRpc("craft.smelt", this::rpcSmelt);
        ctx.registerRpc("craft.machine_run", this::rpcMachineRun);
    }

    // -------------------------------------------------------------------------
    // Pure-logic data models (zero Minecraft runtime dependency)
    // -------------------------------------------------------------------------

    /**
     * Normalized crafting or smelting recipe definition used by the pure-logic planner
     * and the live UI execution tasks.
     */
    public record Recipe(
            String id,
            String outputItem,
            int outputCount,
            int gridWidth,
            int gridHeight,
            List<String> gridSlots,
            Map<String, Integer> ingredients,
            String station
    ) {
        public Recipe {
            outputItem = normalizeItemId(outputItem);
            if (outputItem.isEmpty()) {
                throw new IllegalArgumentException("Recipe outputItem must not be blank");
            }
            outputCount = Math.max(1, outputCount);

            List<String> normGrid = new ArrayList<>();
            if (gridSlots != null) {
                for (String slotItem : gridSlots) {
                    String n = normalizeOptionalItemId(slotItem);
                    normGrid.add(n);
                }
            }

            Map<String, Integer> normIng = new LinkedHashMap<>();
            if (ingredients != null && !ingredients.isEmpty()) {
                for (Map.Entry<String, Integer> e : ingredients.entrySet()) {
                    String k = normalizeOptionalItemId(e.getKey());
                    int v = e.getValue() == null ? 0 : e.getValue();
                    if (!k.isEmpty() && v > 0) {
                        normIng.merge(k, v, Integer::sum);
                    }
                }
            } else if (!normGrid.isEmpty()) {
                for (String slotItem : normGrid) {
                    if (!slotItem.isEmpty()) {
                        normIng.merge(slotItem, 1, Integer::sum);
                    }
                }
            }

            String normStation = normalizeStation(station, gridWidth, gridHeight, normGrid.size(), normIng);
            if (gridWidth <= 0 || gridHeight <= 0) {
                if (isFurnaceStation(normStation)) {
                    gridWidth = 1;
                    gridHeight = 1;
                } else {
                    int total = totalIngredientCount(normIng);
                    if (total <= 1) {
                        gridWidth = 1;
                        gridHeight = 1;
                    } else if (total <= 4) {
                        gridWidth = 2;
                        gridHeight = 2;
                    } else {
                        gridWidth = 3;
                        gridHeight = 3;
                    }
                }
            }

            if (normGrid.isEmpty() && !normIng.isEmpty() && !isFurnaceStation(normStation)) {
                int cap = Math.max(1, gridWidth * gridHeight);
                for (Map.Entry<String, Integer> e : normIng.entrySet()) {
                    for (int i = 0; i < e.getValue() && normGrid.size() < cap; i++) {
                        normGrid.add(e.getKey());
                    }
                }
            }
            if (normGrid.isEmpty() && isFurnaceStation(normStation) && !normIng.isEmpty()) {
                normGrid.add(normIng.keySet().iterator().next());
            }

            if (id == null || id.isBlank()) {
                id = normStation + ":" + outputItem;
            }

            gridSlots = Collections.unmodifiableList(normGrid);
            ingredients = Collections.unmodifiableMap(normIng);
            station = normStation;
        }

        public static Recipe shaped(
                String outputItem,
                int outputCount,
                int width,
                int height,
                List<String> gridSlots) {
            String station = (width <= 2 && height <= 2) ? STATION_INVENTORY_2X2 : STATION_CRAFTING_TABLE;
            return new Recipe(station + ":" + normalizeItemId(outputItem),
                    outputItem, outputCount, width, height, gridSlots, Map.of(), station);
        }

        public static Recipe shaped(
                String id,
                String outputItem,
                int outputCount,
                int width,
                int height,
                List<String> gridSlots) {
            String station = (width <= 2 && height <= 2) ? STATION_INVENTORY_2X2 : STATION_CRAFTING_TABLE;
            return new Recipe(id, outputItem, outputCount, width, height, gridSlots, Map.of(), station);
        }

        public static Recipe shapeless(
                String outputItem,
                int outputCount,
                Map<String, Integer> ingredients) {
            int total = totalIngredientCount(ingredients);
            int w = total <= 1 ? 1 : 2;
            int h = total <= 2 ? 1 : (total <= 4 ? 2 : 3);
            if (total > 4) {
                w = 3;
            }
            String station = total <= 4 ? STATION_INVENTORY_2X2 : STATION_CRAFTING_TABLE;
            return new Recipe(station + ":" + normalizeItemId(outputItem),
                    outputItem, outputCount, w, h, List.of(), ingredients, station);
        }

        public static Recipe smelting(String outputItem, int outputCount, String inputItem) {
            return smelting(outputItem, outputCount, inputItem, STATION_FURNACE);
        }

        public static Recipe smelting(String outputItem, int outputCount, String inputItem, String station) {
            String normStation = isFurnaceStation(station) ? station.toLowerCase(Locale.ROOT) : STATION_FURNACE;
            String normInput = normalizeItemId(inputItem);
            return new Recipe(normStation + ":" + normalizeItemId(outputItem),
                    outputItem, outputCount, 1, 1, List.of(normInput), Map.of(normInput, 1), normStation);
        }

        public boolean fits2x2() {
            return !isFurnaceStation(station)
                    && !STATION_CRAFTING_TABLE.equals(station)
                    && gridWidth <= 2
                    && gridHeight <= 2
                    && totalIngredientCount(ingredients) <= 4;
        }

        public boolean isSmelting() {
            return isFurnaceStation(station);
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("id", id);
            o.addProperty("outputItem", outputItem);
            o.addProperty("outputCount", outputCount);
            o.addProperty("gridWidth", gridWidth);
            o.addProperty("gridHeight", gridHeight);
            o.addProperty("station", station);
            JsonArray grid = new JsonArray();
            for (String s : gridSlots) {
                grid.add(s);
            }
            o.add("gridSlots", grid);
            JsonObject ing = new JsonObject();
            for (Map.Entry<String, Integer> e : ingredients.entrySet()) {
                ing.addProperty(e.getKey(), e.getValue());
            }
            o.add("ingredients", ing);
            return o;
        }

        public static Recipe fromJson(JsonObject o) {
            String out = JsonUtil.getString(o, "outputItem", JsonUtil.getString(o, "output", ""));
            if (out.isBlank()) {
                throw new IllegalArgumentException("Recipe JSON missing outputItem/output");
            }
            int outCount = JsonUtil.getInt(o, "outputCount", JsonUtil.getInt(o, "count", 1));
            int w = JsonUtil.getInt(o, "gridWidth", JsonUtil.getInt(o, "width", 0));
            int h = JsonUtil.getInt(o, "gridHeight", JsonUtil.getInt(o, "height", 0));
            String station = JsonUtil.getString(o, "station", "");
            String id = JsonUtil.getString(o, "id", "");

            List<String> grid = new ArrayList<>();
            if (o.has("gridSlots") && o.get("gridSlots").isJsonArray()) {
                for (JsonElement el : o.getAsJsonArray("gridSlots")) {
                    grid.add(el.isJsonNull() ? "" : el.getAsString());
                }
            } else if (o.has("grid") && o.get("grid").isJsonArray()) {
                for (JsonElement el : o.getAsJsonArray("grid")) {
                    grid.add(el.isJsonNull() ? "" : el.getAsString());
                }
            }

            Map<String, Integer> ing = new LinkedHashMap<>();
            if (o.has("ingredients") && o.get("ingredients").isJsonObject()) {
                for (Map.Entry<String, JsonElement> e : o.getAsJsonObject("ingredients").entrySet()) {
                    if (e.getValue() != null && e.getValue().isJsonPrimitive()) {
                        ing.put(e.getKey(), e.getValue().getAsInt());
                    }
                }
            } else if (o.has("ingredients") && o.get("ingredients").isJsonArray()) {
                for (JsonElement el : o.getAsJsonArray("ingredients")) {
                    if (el.isJsonPrimitive()) {
                        ing.merge(el.getAsString(), 1, Integer::sum);
                    } else if (el.isJsonObject()) {
                        JsonObject io = el.getAsJsonObject();
                        String item = JsonUtil.getString(io, "item", "");
                        int cnt = JsonUtil.getInt(io, "count", 1);
                        if (!item.isBlank() && cnt > 0) {
                            ing.merge(item, cnt, Integer::sum);
                        }
                    }
                }
            } else if (o.has("input") && o.get("input").isJsonPrimitive()) {
                ing.put(o.get("input").getAsString(), 1);
            }

            return new Recipe(id, out, outCount, w, h, grid, ing, station);
        }
    }

    /** Single ordered step within a {@link CraftPlan}. */
    public record CraftStep(
            String recipeId,
            String outputItem,
            int outputCountPerCraft,
            int craftTimes,
            int totalProduced,
            int gridWidth,
            int gridHeight,
            List<String> gridSlots,
            Map<String, Integer> ingredientsPerCraft,
            String station
    ) {
        public CraftStep {
            outputItem = normalizeItemId(outputItem);
            gridSlots = Collections.unmodifiableList(new ArrayList<>(gridSlots != null ? gridSlots : List.of()));
            ingredientsPerCraft = Collections.unmodifiableMap(
                    new LinkedHashMap<>(ingredientsPerCraft != null ? ingredientsPerCraft : Map.of()));
            station = normalizeStation(station, gridWidth, gridHeight, gridSlots.size(), ingredientsPerCraft);
        }

        public boolean isSmelting() {
            return isFurnaceStation(station);
        }

        public boolean fits2x2() {
            return !isFurnaceStation(station)
                    && !STATION_CRAFTING_TABLE.equals(station)
                    && gridWidth <= 2
                    && gridHeight <= 2
                    && totalIngredientCount(ingredientsPerCraft) <= 4;
        }

        public Recipe toRecipe() {
            return new Recipe(recipeId, outputItem, outputCountPerCraft, gridWidth, gridHeight,
                    gridSlots, ingredientsPerCraft, station);
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("recipeId", recipeId);
            o.addProperty("outputItem", outputItem);
            o.addProperty("outputCountPerCraft", outputCountPerCraft);
            o.addProperty("craftTimes", craftTimes);
            o.addProperty("totalProduced", totalProduced);
            o.addProperty("gridWidth", gridWidth);
            o.addProperty("gridHeight", gridHeight);
            o.addProperty("station", station);
            JsonArray grid = new JsonArray();
            for (String s : gridSlots) {
                grid.add(s);
            }
            o.add("gridSlots", grid);
            JsonObject ing = new JsonObject();
            for (Map.Entry<String, Integer> e : ingredientsPerCraft.entrySet()) {
                ing.addProperty(e.getKey(), e.getValue());
            }
            o.add("ingredientsPerCraft", ing);
            return o;
        }

        public static CraftStep fromJson(JsonObject o) {
            String recipeId = JsonUtil.getString(o, "recipeId", "");
            String outputItem = JsonUtil.getString(o, "outputItem", JsonUtil.getString(o, "output", ""));
            int perCraft = JsonUtil.getInt(o, "outputCountPerCraft", 1);
            int times = Math.max(1, JsonUtil.getInt(o, "craftTimes", 1));
            int total = JsonUtil.getInt(o, "totalProduced", perCraft * times);
            int w = JsonUtil.getInt(o, "gridWidth", 0);
            int h = JsonUtil.getInt(o, "gridHeight", 0);
            String station = JsonUtil.getString(o, "station", "");
            List<String> grid = new ArrayList<>();
            if (o.has("gridSlots") && o.get("gridSlots").isJsonArray()) {
                for (JsonElement el : o.getAsJsonArray("gridSlots")) {
                    grid.add(el.isJsonNull() ? "" : el.getAsString());
                }
            }
            Map<String, Integer> ing = new LinkedHashMap<>();
            if (o.has("ingredientsPerCraft") && o.get("ingredientsPerCraft").isJsonObject()) {
                for (Map.Entry<String, JsonElement> e : o.getAsJsonObject("ingredientsPerCraft").entrySet()) {
                    if (e.getValue() != null && e.getValue().isJsonPrimitive()) {
                        ing.put(e.getKey(), e.getValue().getAsInt());
                    }
                }
            }
            return new CraftStep(recipeId, outputItem, perCraft, times, total, w, h, grid, ing, station);
        }
    }

    /** Complete output of {@link #planCrafting}. */
    public record CraftPlan(
            String targetItem,
            int requestedCount,
            boolean feasible,
            boolean cycleDetected,
            List<CraftStep> steps,
            Map<String, Integer> missingRawMaterials,
            Map<String, Integer> remainingInventory,
            List<String> notes
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("ok", true);
            o.addProperty("targetItem", targetItem);
            o.addProperty("requestedCount", requestedCount);
            o.addProperty("feasible", feasible);
            o.addProperty("cycleDetected", cycleDetected);
            o.addProperty("stepCount", steps.size());

            JsonArray stepArr = new JsonArray();
            for (CraftStep step : steps) {
                stepArr.add(step.toJson());
            }
            o.add("steps", stepArr);

            JsonObject missingObj = new JsonObject();
            for (Map.Entry<String, Integer> e : missingRawMaterials.entrySet()) {
                missingObj.addProperty(e.getKey(), e.getValue());
            }
            o.add("missingRawMaterials", missingObj);

            JsonObject remObj = new JsonObject();
            for (Map.Entry<String, Integer> e : remainingInventory.entrySet()) {
                if (e.getValue() > 0) {
                    remObj.addProperty(e.getKey(), e.getValue());
                }
            }
            o.add("remainingInventory", remObj);

            JsonArray notesArr = new JsonArray();
            for (String n : notes) {
                notesArr.add(n);
            }
            o.add("notes", notesArr);
            return o;
        }
    }

    // -------------------------------------------------------------------------
    // Pure-logic recursive crafting dependency planner
    // -------------------------------------------------------------------------

    /**
     * Pure-logic, cycle-safe recursive crafting dependency planner.
     *
     * @param targetItem         item ID to obtain (bare names default to {@code minecraft:})
     * @param count              desired quantity (&lt;= 0 produces an empty feasible plan)
     * @param availableInventory snapshot of available inventory counts
     * @param recipeList         candidate recipes in priority order
     * @return ordered bottom-up {@link CraftStep} list plus missing raw materials
     */
    public static CraftPlan planCrafting(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            List<Recipe> recipeList) {
        return planCrafting(targetItem, count, availableInventory, recipeList, DEFAULT_MAX_PLAN_DEPTH);
    }

    public static CraftPlan planCrafting(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            List<Recipe> recipeList,
            int maxDepth) {
        String normTarget = normalizeItemId(targetItem);
        Map<String, Integer> workingInv = normalizeInventory(availableInventory);
        if (normTarget.isEmpty()) {
            return new CraftPlan("", Math.max(0, count), false, false, List.of(),
                    Map.of(), Collections.unmodifiableMap(workingInv), List.of("Target item must not be blank"));
        }
        if (count <= 0) {
            return new CraftPlan(normTarget, 0, true, false, List.of(),
                    Map.of(), Collections.unmodifiableMap(workingInv), List.of("Requested count <= 0; nothing to craft"));
        }

        Map<String, List<Recipe>> byOutput = new LinkedHashMap<>();
        if (recipeList != null) {
            for (Recipe r : recipeList) {
                if (r != null && !r.outputItem().isEmpty() && !r.ingredients().isEmpty()) {
                    byOutput.computeIfAbsent(r.outputItem(), k -> new ArrayList<>()).add(r);
                }
            }
        }

        PlannerState state = new PlannerState(workingInv, byOutput, Math.max(1, maxDepth));
        boolean ok = state.satisfy(normTarget, count, 0);
        List<CraftStep> coalesced = coalesceAdjacentSteps(state.steps);
        boolean feasible = ok && state.missingRaw.isEmpty();

        return new CraftPlan(
                normTarget,
                count,
                feasible,
                state.cycleDetected,
                Collections.unmodifiableList(coalesced),
                Collections.unmodifiableMap(new LinkedHashMap<>(state.missingRaw)),
                Collections.unmodifiableMap(new LinkedHashMap<>(state.inventory)),
                Collections.unmodifiableList(new ArrayList<>(state.notes))
        );
    }

    private static final class PlannerState {
        Map<String, Integer> inventory;
        final Map<String, List<Recipe>> recipesByOutput;
        final int maxDepth;
        final Set<String> activePath = new HashSet<>();
        List<CraftStep> steps = new ArrayList<>();
        Map<String, Integer> missingRaw = new LinkedHashMap<>();
        List<String> notes = new ArrayList<>();
        boolean cycleDetected;

        PlannerState(Map<String, Integer> inventory, Map<String, List<Recipe>> recipesByOutput, int maxDepth) {
            this.inventory = new LinkedHashMap<>(inventory);
            this.recipesByOutput = recipesByOutput;
            this.maxDepth = maxDepth;
        }

        boolean satisfy(String item, int needed, int depth) {
            if (needed <= 0) {
                return true;
            }

            int have = inventory.getOrDefault(item, 0);
            int usedFromInv = Math.min(have, needed);
            int deficit = needed - usedFromInv;
            if (usedFromInv > 0) {
                inventory.put(item, have - usedFromInv);
            }
            if (deficit <= 0) {
                return true;
            }

            if (activePath.contains(item)) {
                cycleDetected = true;
                notes.add("Cycle detected involving " + item);
                missingRaw.merge(item, deficit, Integer::sum);
                return false;
            }
            if (depth >= maxDepth) {
                notes.add("Max planning depth (" + maxDepth + ") reached at " + item);
                missingRaw.merge(item, deficit, Integer::sum);
                return false;
            }

            List<Recipe> candidates = recipesByOutput.get(item);
            if (candidates == null || candidates.isEmpty()) {
                missingRaw.merge(item, deficit, Integer::sum);
                return false;
            }

            // Try each candidate recipe transactionally; return immediately on first feasible branch.
            Snapshot base = snapshot();
            Snapshot bestFailed = null;
            int bestMissingSum = Integer.MAX_VALUE;
            boolean sawCycleInBranch = false;

            activePath.add(item);
            try {
                for (Recipe recipe : candidates) {
                    restore(base);
                    if (recipe.ingredients().isEmpty()) {
                        continue;
                    }
                    int craftTimes = safeCeilDiv(deficit, recipe.outputCount());
                    boolean branchOk = true;

                    for (Map.Entry<String, Integer> e : recipe.ingredients().entrySet()) {
                        String ing = e.getKey();
                        long totalIngLong = (long) e.getValue() * craftTimes;
                        int totalIng = (int) Math.min(totalIngLong, Integer.MAX_VALUE / 2);
                        if (!satisfy(ing, totalIng, depth + 1)) {
                            branchOk = false;
                        }
                    }

                    int produced = (int) Math.min((long) recipe.outputCount() * craftTimes, Integer.MAX_VALUE / 2);
                    int surplus = Math.max(0, produced - deficit);
                    if (branchOk) {
                        if (surplus > 0) {
                            inventory.merge(item, surplus, Integer::sum);
                        }
                        steps.add(new CraftStep(
                                recipe.id(),
                                recipe.outputItem(),
                                recipe.outputCount(),
                                craftTimes,
                                produced,
                                recipe.gridWidth(),
                                recipe.gridHeight(),
                                recipe.gridSlots(),
                                recipe.ingredients(),
                                recipe.station()
                        ));
                        // Clear cycle warning inherited only from earlier rejected candidates.
                        this.cycleDetected = base.cycleDetected;
                        return true;
                    }

                    if (this.cycleDetected && !base.cycleDetected) {
                        sawCycleInBranch = true;
                    }
                    int missSum = sumValues(missingRaw);
                    boolean branchHitCycle = this.cycleDetected && !base.cycleDetected;
                    boolean bestHitCycle = bestFailed != null && bestFailed.cycleDetected && !base.cycleDetected;
                    if (bestFailed == null
                            || (!branchHitCycle && bestHitCycle)
                            || (branchHitCycle == bestHitCycle && missSum < bestMissingSum)) {
                        if (surplus > 0) {
                            inventory.merge(item, surplus, Integer::sum);
                        }
                        steps.add(new CraftStep(
                                recipe.id(),
                                recipe.outputItem(),
                                recipe.outputCount(),
                                craftTimes,
                                produced,
                                recipe.gridWidth(),
                                recipe.gridHeight(),
                                recipe.gridSlots(),
                                recipe.ingredients(),
                                recipe.station()
                        ));
                        bestFailed = snapshot();
                        bestMissingSum = missSum;
                    }
                }
            } finally {
                activePath.remove(item);
            }

            if (bestFailed != null) {
                restore(bestFailed);
                if (sawCycleInBranch) {
                    this.cycleDetected = true;
                }
                return false;
            }
            restore(base);
            missingRaw.merge(item, deficit, Integer::sum);
            return false;
        }

        private Snapshot snapshot() {
            return new Snapshot(
                    new LinkedHashMap<>(inventory),
                    new ArrayList<>(steps),
                    new LinkedHashMap<>(missingRaw),
                    new ArrayList<>(notes),
                    cycleDetected
            );
        }

        private void restore(Snapshot s) {
            this.inventory = new LinkedHashMap<>(s.inventory);
            this.steps = new ArrayList<>(s.steps);
            this.missingRaw = new LinkedHashMap<>(s.missingRaw);
            this.notes = new ArrayList<>(s.notes);
            this.cycleDetected = s.cycleDetected;
        }

        private record Snapshot(
                Map<String, Integer> inventory,
                List<CraftStep> steps,
                Map<String, Integer> missingRaw,
                List<String> notes,
                boolean cycleDetected
        ) {
        }
    }

    private static List<CraftStep> coalesceAdjacentSteps(List<CraftStep> raw) {
        List<CraftStep> out = new ArrayList<>();
        for (CraftStep step : raw) {
            if (!out.isEmpty()) {
                CraftStep prev = out.get(out.size() - 1);
                if (prev.recipeId().equals(step.recipeId())
                        && prev.outputItem().equals(step.outputItem())
                        && prev.station().equals(step.station())
                        && prev.outputCountPerCraft() == step.outputCountPerCraft()
                        && prev.gridWidth() == step.gridWidth()
                        && prev.gridHeight() == step.gridHeight()
                        && prev.gridSlots().equals(step.gridSlots())
                        && prev.ingredientsPerCraft().equals(step.ingredientsPerCraft())) {
                    int combinedTimes = (int) Math.min((long) prev.craftTimes() + step.craftTimes(), Integer.MAX_VALUE / 2);
                    int combinedProduced = (int) Math.min((long) prev.totalProduced() + step.totalProduced(), Integer.MAX_VALUE / 2);
                    out.set(out.size() - 1, new CraftStep(
                            prev.recipeId(),
                            prev.outputItem(),
                            prev.outputCountPerCraft(),
                            combinedTimes,
                            combinedProduced,
                            prev.gridWidth(),
                            prev.gridHeight(),
                            prev.gridSlots(),
                            prev.ingredientsPerCraft(),
                            prev.station()
                    ));
                    continue;
                }
            }
            out.add(step);
        }
        return out;
    }

    /**
     * Maps a recipe's grid slots to Minecraft container menu grid slot indices
     * ({@code 1..4} for {@link InventoryMenu} 2x2, {@code 1..9} for {@link CraftingMenu} 3x3).
     */
    public static Map<Integer, String> mapRecipeToMenuSlots(Recipe recipe, int menuGridWidth, int menuGridHeight) {
        Map<Integer, String> mapping = new LinkedHashMap<>();
        if (recipe == null || menuGridWidth <= 0 || menuGridHeight <= 0) {
            return mapping;
        }
        int rw = Math.max(1, recipe.gridWidth());
        int rh = Math.max(1, recipe.gridHeight());
        List<String> grid = recipe.gridSlots();

        if (!grid.isEmpty()) {
            if (rw <= menuGridWidth && rh <= menuGridHeight) {
                for (int r = 0; r < rh; r++) {
                    for (int c = 0; c < rw; c++) {
                        int srcIdx = r * rw + c;
                        if (srcIdx >= grid.size()) {
                            continue;
                        }
                        String item = normalizeOptionalItemId(grid.get(srcIdx));
                        if (!item.isEmpty()) {
                            int menuSlot = 1 + r * menuGridWidth + c;
                            mapping.put(menuSlot, item);
                        }
                    }
                }
                return mapping;
            }
            // Fallback: pack non-empty slots linearly only if they fit inside target menu capacity.
            int cap = menuGridWidth * menuGridHeight;
            List<String> nonEmpty = new ArrayList<>();
            for (String s : grid) {
                String n = normalizeOptionalItemId(s);
                if (!n.isEmpty()) {
                    nonEmpty.add(n);
                }
            }
            if (nonEmpty.size() <= cap) {
                for (int i = 0; i < nonEmpty.size(); i++) {
                    mapping.put(1 + i, nonEmpty.get(i));
                }
            }
            return mapping;
        }

        // Shapeless fallback from ingredients map.
        int cap = menuGridWidth * menuGridHeight;
        int cursor = 0;
        for (Map.Entry<String, Integer> e : recipe.ingredients().entrySet()) {
            for (int i = 0; i < e.getValue() && cursor < cap; i++) {
                mapping.put(1 + cursor, e.getKey());
                cursor++;
            }
        }
        return mapping;
    }

    /** Returns true if the given item ID is a standard furnace fuel. */
    public static boolean isFuelItem(String itemId) {
        String id = normalizeOptionalItemId(itemId);
        if (id.isEmpty()) {
            return false;
        }
        if (DEFAULT_FUEL_ORDER.contains(id)) {
            return true;
        }
        return id.endsWith("_planks")
                || id.endsWith("_log")
                || id.endsWith("_wood")
                || id.endsWith("_sapling")
                || id.endsWith("_slab")
                || id.endsWith("_fence")
                || id.endsWith("_fence_gate")
                || id.endsWith("_stairs")
                || id.endsWith("_trapdoor")
                || id.endsWith("_door")
                || id.equals("minecraft:lava_bucket")
                || id.equals("minecraft:blaze_rod")
                || id.equals("minecraft:charcoal")
                || id.equals("minecraft:coal")
                || id.equals("minecraft:coal_block")
                || id.equals("minecraft:dried_kelp_block")
                || id.equals("minecraft:bamboo")
                || id.equals("minecraft:stick");
    }

    /** Pure bounds check helper for generic container slots. */
    public static boolean isValidContainerSlot(int slotIndex, int containerSlotCount) {
        return slotIndex >= 0 && slotIndex < containerSlotCount;
    }

    /** Pure bounds check for player hotbar slot index ({@code 0..8}). */
    public static boolean isValidHotbarIndex(int hotbarIndex) {
        return hotbarIndex >= 0 && hotbarIndex < 9;
    }

    /**
     * Returns true when a single-slot, single-batch craft should bypass the cursor item via
     * {@link ContainerInput#SWAP} after a {@link ContainerInput#PICKUP} attempt failed to stick.
     */
    public static boolean shouldFallbackToSwap(
            int occupiedGridSlots,
            int currentBatch,
            int pickupAttempts,
            boolean swapFallbackTried) {
        return occupiedGridSlots == 1
                && currentBatch == 1
                && pickupAttempts >= 1
                && !swapFallbackTried;
    }

    /** Pure stall-threshold gate preventing infinite {@code FILL_GRID} loops. */
    public static boolean isFillStalled(int stallTicks, int maxStallTicks) {
        return stallTicks >= Math.max(1, maxStallTicks);
    }

    /**
     * Returns true when taking result slot 0 must perform a single craft ({@code SWAP}/{@code PICKUP})
     * instead of {@code QUICK_MOVE} so surplus ingredients in the grid are never over-crafted.
     */
    public static boolean shouldUseExactSingleCraftTake(
            boolean usedDirectSwap,
            int maxGridSlotCount,
            int currentBatch) {
        return usedDirectSwap || maxGridSlotCount > currentBatch;
    }

    /**
     * Returns true when {@code FastWorkbench}'s {@code RecipePayload$Provider} will drop client
     * result-slot updates for the currently open menu/screen combination (e.g. {@code screen=none}
     * or {@code CreativeModeInventoryScreen} while using {@code InventoryMenu}).
     */
    public static boolean isFastBenchBlindScreen(
            boolean isInventoryMenu,
            boolean isCraftingMenu,
            boolean screenIsInventory,
            boolean screenIsCrafting) {
        return (isInventoryMenu && !screenIsInventory) || (isCraftingMenu && !screenIsCrafting);
    }

    /**
     * Returns how many crafts to commit after a single collected take. A blind server-side
     * {@code SWAP(0, emptyHotbar)} take executes exactly one craft regardless of {@code currentBatch}.
     */
    public static int computeCompletedCraftsForTake(boolean usedBlindTake, int currentBatch) {
        return usedBlindTake ? 1 : Math.max(1, currentBatch);
    }

    /**
     * Counts consecutive ordered grid slots starting at {@code startIdx} that require the exact
     * same normalized ingredient token (capped to {@code limit}).
     */
    public static int countConsecutiveMatchingSlots(
            List<Integer> orderedSlots,
            Map<Integer, String> targetMap,
            int startIdx,
            int limit) {
        if (orderedSlots == null || targetMap == null || startIdx < 0
                || startIdx >= orderedSlots.size() || limit <= 0) {
            return 0;
        }
        String first = targetMap.get(orderedSlots.get(startIdx));
        if (first == null || first.isEmpty()) {
            return 0;
        }
        int count = 1;
        while (startIdx + count < orderedSlots.size() && count < limit) {
            String next = targetMap.get(orderedSlots.get(startIdx + count));
            if (!first.equals(next)) {
                break;
            }
            count++;
        }
        return count;
    }

    /** Returns true if {@code token} represents an item tag ({@code #...} or {@code tag:...}). */
    public static boolean isTagToken(String token) {
        if (token == null) {
            return false;
        }
        String s = token.trim().toLowerCase(Locale.ROOT);
        return s.startsWith("#") || s.startsWith("tag:");
    }

    /**
     * Pure item-or-tag matcher supporting exact item IDs and common vanilla item tags
     * ({@code #minecraft:oak_logs}, {@code #minecraft:logs}, {@code #minecraft:planks}).
     */
    public static boolean matchesIngredientToken(String ingredientToken, String candidateItemId) {
        String req = normalizeItemId(ingredientToken);
        String cand = normalizeItemId(candidateItemId);
        if (req.isEmpty() || cand.isEmpty()) {
            return false;
        }
        if (req.equals(cand)) {
            return true;
        }
        if (isTagToken(req)) {
            String canonicalTag = req.startsWith("#") ? req : "#" + req.substring("tag:".length());
            Set<String> members = VANILLA_TAG_MEMBERS.get(canonicalTag);
            return members != null && members.contains(cand);
        }
        return false;
    }

    /** Normalizes bare item names to {@code minecraft:<name>} while preserving {@code #tag} syntax. */
    public static String normalizeItemId(String raw) {
        if (raw == null) {
            return "";
        }
        String s = raw.trim().toLowerCase(Locale.ROOT);
        if (s.isEmpty() || "minecraft:air".equals(s) || "air".equals(s)) {
            return "";
        }
        if (s.startsWith("#")) {
            String tagBody = s.substring(1);
            if (tagBody.isEmpty()) {
                return "";
            }
            return tagBody.contains(":") ? "#" + tagBody : "#minecraft:" + tagBody;
        }
        if (s.startsWith("tag:")) {
            String tagBody = s.substring("tag:".length());
            if (tagBody.isEmpty()) {
                return "";
            }
            return tagBody.contains(":") ? "#" + tagBody : "#minecraft:" + tagBody;
        }
        return s.contains(":") ? s : "minecraft:" + s;
    }

    private static String normalizeOptionalItemId(String raw) {
        return normalizeItemId(raw);
    }

    /** Default core vanilla recipe subset used when callers do not supply explicit recipes. */
    public static List<Recipe> defaultVanillaRecipes() {
        List<Recipe> r = new ArrayList<>();
        String[] woods = {"oak", "spruce", "birch", "jungle", "acacia", "dark_oak", "mangrove", "cherry"};
        for (String w : woods) {
            r.add(Recipe.shapeless("minecraft:" + w + "_planks", 4, Map.of("minecraft:" + w + "_log", 1)));
        }
        r.add(Recipe.shaped("minecraft:stick", 4, 1, 2, List.of("minecraft:oak_planks", "minecraft:oak_planks")));
        r.add(Recipe.shaped("minecraft:crafting_table", 1, 2, 2, List.of(
                "minecraft:oak_planks", "minecraft:oak_planks",
                "minecraft:oak_planks", "minecraft:oak_planks")));
        r.add(Recipe.shaped("minecraft:chest", 1, 3, 3, List.of(
                "minecraft:oak_planks", "minecraft:oak_planks", "minecraft:oak_planks",
                "minecraft:oak_planks", "", "minecraft:oak_planks",
                "minecraft:oak_planks", "minecraft:oak_planks", "minecraft:oak_planks")));
        r.add(Recipe.shaped("minecraft:furnace", 1, 3, 3, List.of(
                "minecraft:cobblestone", "minecraft:cobblestone", "minecraft:cobblestone",
                "minecraft:cobblestone", "", "minecraft:cobblestone",
                "minecraft:cobblestone", "minecraft:cobblestone", "minecraft:cobblestone")));
        r.add(Recipe.shaped("minecraft:torch", 4, 1, 2, List.of("minecraft:coal", "minecraft:stick")));
        r.add(Recipe.shaped("minecraft:torch", 4, 1, 2, List.of("minecraft:charcoal", "minecraft:stick")));

        // Tools (pickaxe, axe, sword, shovel)
        addToolSet(r, "wooden", "minecraft:oak_planks");
        addToolSet(r, "stone", "minecraft:cobblestone");
        addToolSet(r, "iron", "minecraft:iron_ingot");
        addToolSet(r, "diamond", "minecraft:diamond");

        r.add(Recipe.shaped("minecraft:bucket", 1, 3, 2, List.of(
                "minecraft:iron_ingot", "", "minecraft:iron_ingot",
                "", "minecraft:iron_ingot", "")));
        r.add(Recipe.shaped("minecraft:shears", 1, 2, 2, List.of(
                "", "minecraft:iron_ingot",
                "minecraft:iron_ingot", "")));
        r.add(Recipe.shaped("minecraft:shield", 1, 3, 3, List.of(
                "minecraft:oak_planks", "minecraft:iron_ingot", "minecraft:oak_planks",
                "minecraft:oak_planks", "minecraft:oak_planks", "minecraft:oak_planks",
                "", "minecraft:oak_planks", "")));

        // Core smelting recipes
        r.add(Recipe.smelting("minecraft:iron_ingot", 1, "minecraft:raw_iron", STATION_FURNACE));
        r.add(Recipe.smelting("minecraft:gold_ingot", 1, "minecraft:raw_gold", STATION_FURNACE));
        r.add(Recipe.smelting("minecraft:copper_ingot", 1, "minecraft:raw_copper", STATION_FURNACE));
        r.add(Recipe.smelting("minecraft:glass", 1, "minecraft:sand", STATION_FURNACE));
        r.add(Recipe.smelting("minecraft:stone", 1, "minecraft:cobblestone", STATION_FURNACE));
        r.add(Recipe.smelting("minecraft:charcoal", 1, "minecraft:oak_log", STATION_FURNACE));
        return Collections.unmodifiableList(r);
    }

    private static void addToolSet(List<Recipe> out, String tier, String mat) {
        out.add(Recipe.shaped("minecraft:" + tier + "_pickaxe", 1, 3, 3, List.of(
                mat, mat, mat,
                "", "minecraft:stick", "",
                "", "minecraft:stick", "")));
        out.add(Recipe.shaped("minecraft:" + tier + "_axe", 1, 2, 3, List.of(
                mat, mat,
                mat, "minecraft:stick",
                "", "minecraft:stick")));
        out.add(Recipe.shaped("minecraft:" + tier + "_sword", 1, 1, 3, List.of(
                mat,
                mat,
                "minecraft:stick")));
        out.add(Recipe.shaped("minecraft:" + tier + "_shovel", 1, 1, 3, List.of(
                mat,
                "minecraft:stick",
                "minecraft:stick")));
    }

    // -------------------------------------------------------------------------
    // RPC handlers
    // -------------------------------------------------------------------------

    private JsonObject rpcPlan(JsonObject params) {
        String target = JsonUtil.getString(params, "item", JsonUtil.getString(params, "targetItem", ""));
        int count = JsonUtil.getInt(params, "count", 1);
        int maxDepth = JsonUtil.getInt(params, "maxDepth", DEFAULT_MAX_PLAN_DEPTH);
        boolean useDefaults = JsonUtil.getBool(params, "useDefaults", true);

        if (target.isBlank()) {
            return JsonUtil.err("INVALID_PARAMS", "Missing required parameter: item");
        }

        Map<String, Integer> inv = resolveInventoryParam(params);
        List<Recipe> recipes = resolveRecipesParam(params, useDefaults);
        CraftPlan plan = planCrafting(target, count, inv, recipes, maxDepth);
        return plan.toJson();
    }

    private JsonObject rpcExecute(JsonObject params) {
        Optional<TaskManager> tmOpt = context.findService(TaskManager.class);
        if (tmOpt.isEmpty()) {
            return JsonUtil.err("NO_TASK_MANAGER", "TaskManager service is not registered");
        }

        int maxTicks = Math.max(40, JsonUtil.getInt(params, "maxTicks", 1800));
        boolean closeOnFinish = JsonUtil.getBool(params, "closeOnFinish", true);
        boolean allowMissing = JsonUtil.getBool(params, "allowMissing", false);

        List<CraftStep> steps;
        CraftPlan plan = null;
        if (params != null && params.has("steps") && params.get("steps").isJsonArray()) {
            steps = new ArrayList<>();
            for (JsonElement el : params.getAsJsonArray("steps")) {
                if (el.isJsonObject()) {
                    steps.add(CraftStep.fromJson(el.getAsJsonObject()));
                }
            }
            if (steps.isEmpty()) {
                return JsonUtil.err("INVALID_PARAMS", "steps array is empty");
            }
        } else {
            String target = JsonUtil.getString(params, "item", JsonUtil.getString(params, "targetItem", ""));
            int count = JsonUtil.getInt(params, "count", 1);
            int maxDepth = JsonUtil.getInt(params, "maxDepth", DEFAULT_MAX_PLAN_DEPTH);
            boolean useDefaults = JsonUtil.getBool(params, "useDefaults", true);
            if (target.isBlank()) {
                return JsonUtil.err("INVALID_PARAMS", "Missing required parameter: item (or steps)");
            }
            Map<String, Integer> inv = resolveInventoryParam(params);
            List<Recipe> recipes = resolveRecipesParam(params, useDefaults);
            plan = planCrafting(target, count, inv, recipes, maxDepth);
            if (!plan.feasible() && !allowMissing) {
                JsonObject err = JsonUtil.err("MISSING_MATERIALS",
                        plan.cycleDetected() ? "Plan encountered a cycle or missing materials" : "Missing raw materials");
                err.add("plan", plan.toJson());
                return err;
            }
            steps = plan.steps();
            if (steps.isEmpty()) {
                JsonObject out = JsonUtil.ok();
                out.addProperty("alreadySatisfied", true);
                out.add("plan", plan.toJson());
                return out;
            }
        }

        String taskId = "craft-" + TASK_SEQ.getAndIncrement();
        CraftExecuteTask task = new CraftExecuteTask(context, taskId, steps, maxTicks, closeOnFinish);
        tmOpt.get().submit(task);

        JsonObject out = JsonUtil.ok();
        out.addProperty("taskId", taskId);
        out.addProperty("stepCount", steps.size());
        if (plan != null) {
            out.add("plan", plan.toJson());
        }
        return out;
    }

    private JsonObject rpcSmelt(JsonObject params) {
        Optional<TaskManager> tmOpt = context.findService(TaskManager.class);
        if (tmOpt.isEmpty()) {
            return JsonUtil.err("NO_TASK_MANAGER", "TaskManager service is not registered");
        }
        String inputItem = normalizeItemId(JsonUtil.getString(params, "item",
                JsonUtil.getString(params, "inputItem", "")));
        if (inputItem.isEmpty()) {
            return JsonUtil.err("INVALID_PARAMS", "Missing required parameter: item / inputItem");
        }
        int count = Math.max(1, JsonUtil.getInt(params, "count", 1));
        String fuelItem = normalizeOptionalItemId(JsonUtil.getString(params, "fuel",
                JsonUtil.getString(params, "fuelItem", "")));
        String station = JsonUtil.getString(params, "station", "auto").trim().toLowerCase(Locale.ROOT);
        int maxTicks = Math.max(60, JsonUtil.getInt(params, "maxTicks", 2400));
        boolean closeOnFinish = JsonUtil.getBool(params, "closeOnFinish", true);
        BlockPos explicitPos = readOptionalBlockPos(params);

        String taskId = "smelt-" + TASK_SEQ.getAndIncrement();
        SmeltTask task = new SmeltTask(context, taskId, inputItem, count, fuelItem, station,
                explicitPos, maxTicks, closeOnFinish);
        tmOpt.get().submit(task);

        JsonObject out = JsonUtil.ok();
        out.addProperty("taskId", taskId);
        out.addProperty("inputItem", inputItem);
        out.addProperty("count", count);
        out.addProperty("station", station);
        return out;
    }

    private JsonObject rpcMachineRun(JsonObject params) {
        Optional<TaskManager> tmOpt = context.findService(TaskManager.class);
        if (tmOpt.isEmpty()) {
            return JsonUtil.err("NO_TASK_MANAGER", "TaskManager service is not registered");
        }
        BlockPos pos = readOptionalBlockPos(params);
        if (pos == null) {
            return JsonUtil.err("INVALID_PARAMS", "Missing required block coordinates: x, y, z");
        }

        List<SlotInputSpec> inputs = parseSlotInputs(params);
        List<Integer> outputSlots = parseOutputSlots(params);
        if (outputSlots.isEmpty()) {
            return JsonUtil.err("INVALID_PARAMS", "Missing required parameter: outputSlots or outputSlot");
        }

        String expectedOutput = normalizeOptionalItemId(JsonUtil.getString(params, "expectedOutputItem",
                JsonUtil.getString(params, "expectedItem", "")));
        int expectedMinDelta = Math.max(1, JsonUtil.getInt(params, "expectedMinDelta",
                JsonUtil.getInt(params, "minDelta", 1)));
        int maxTicks = Math.max(40, JsonUtil.getInt(params, "maxTicks", 600));
        boolean closeOnFinish = JsonUtil.getBool(params, "closeOnFinish", true);

        String taskId = "machine-" + TASK_SEQ.getAndIncrement();
        MachineRunTask task = new MachineRunTask(context, taskId, pos, inputs, outputSlots,
                expectedOutput, expectedMinDelta, maxTicks, closeOnFinish);
        tmOpt.get().submit(task);

        JsonObject out = JsonUtil.ok();
        out.addProperty("taskId", taskId);
        out.addProperty("x", pos.getX());
        out.addProperty("y", pos.getY());
        out.addProperty("z", pos.getZ());
        out.addProperty("inputSpecCount", inputs.size());
        out.addProperty("outputSlotCount", outputSlots.size());
        return out;
    }

    /** Public helper to submit a generic machine load/wait/collect run via {@link TaskManager}. */
    public String runMachine(
            BlockPos pos,
            List<SlotInputSpec> inputSpecs,
            List<Integer> outputSlots,
            String expectedOutputItem,
            int expectedMinDelta,
            int maxTicks,
            boolean closeOnFinish) {
        TaskManager tm = context.getService(TaskManager.class);
        String taskId = "machine-" + TASK_SEQ.getAndIncrement();
        tm.submit(new MachineRunTask(context, taskId, pos, inputSpecs, outputSlots,
                normalizeOptionalItemId(expectedOutputItem), Math.max(1, expectedMinDelta),
                Math.max(40, maxTicks), closeOnFinish));
        return taskId;
    }

    /** Slot loading specification for {@link MachineRunTask}. */
    public record SlotInputSpec(int slotIndex, String itemId, int count) {
        public SlotInputSpec {
            itemId = normalizeItemId(itemId);
            count = Math.max(1, count);
        }
    }

    // -------------------------------------------------------------------------
    // Live MindTask: multi-step crafting executor (2x2 + 3x3 + smelting steps)
    // -------------------------------------------------------------------------

    private static final class CraftExecuteTask implements MindTask {
        private enum Phase {
            START_STEP,
            FIND_OR_PLACE_TABLE,
            PLACE_TABLE,
            WAIT_TABLE_BLOCK,
            OPEN_TABLE,
            WAIT_TABLE_MENU,
            CLEAR_GRID,
            FILL_GRID,
            WAIT_RESULT_SYNC,
            TAKE_RESULT,
            WAIT_RESULT_COLLECT,
            RUN_SMELT_CHILD,
            CLEANUP_DONE
        }

        private final MindContext context;
        private final String id;
        private final List<CraftStep> steps;
        private final int maxTicks;
        private final boolean closeOnFinish;

        private Status status = Status.RUNNING;
        private String error = "";
        private Phase phase = Phase.START_STEP;
        private int ticks;
        private int cooldown;
        private int waitTicks;
        private int stepIndex;
        private int remainingCrafts;
        private int currentBatch;
        private int craftedOutputBefore;
        private int completedCrafts;
        private int gridSlotCursor;
        private int slotWaitStartCount;
        private int clearGridAttempts;
        private int lastGridCursor = -1;
        private int lastGridTargetCount = -1;
        private int gridSlotStallTicks;
        private int pickupAttempts;
        private boolean swapFallbackTried;
        private boolean usedDirectSwap;
        private boolean openedInventoryScreen;
        private boolean blindTakeTried;
        private boolean usedBlindTake;
        private int resultWaitSwapRetries;
        private int takeResultRetries;
        private String lastDiag = "";
        private BlockPos tablePos;
        private BlockPos placeSupportPos;
        private SmeltTask smeltChild;
        private Map<Integer, String> targetGridMap = Map.of();
        private List<Integer> orderedGridSlots = List.of();
        private final JsonArray stepReports = new JsonArray();

        CraftExecuteTask(
                MindContext context,
                String id,
                List<CraftStep> steps,
                int maxTicks,
                boolean closeOnFinish) {
            this.context = context;
            this.id = id;
            this.steps = List.copyOf(steps);
            this.maxTicks = maxTicks;
            this.closeOnFinish = closeOnFinish;
        }

        @Override
        public String id() {
            return id;
        }

        @Override
        public String type() {
            return "craft.execute";
        }

        @Override
        public Status status() {
            return status;
        }

        @Override
        public double progress() {
            if (steps.isEmpty()) {
                return 1.0;
            }
            if (status == Status.SUCCEEDED) {
                return 1.0;
            }
            CraftStep cur = stepIndex < steps.size() ? steps.get(stepIndex) : null;
            double intra = 0.0;
            if (cur != null) {
                if (smeltChild != null) {
                    intra = smeltChild.progress();
                } else if (cur.craftTimes() > 0) {
                    intra = (double) (cur.craftTimes() - Math.max(0, remainingCrafts)) / cur.craftTimes();
                }
            }
            return Math.max(0.0, Math.min(1.0, (stepIndex + intra) / steps.size()));
        }

        @Override
        public String errorMessage() {
            return error;
        }

        @Override
        public JsonObject resultJson() {
            JsonObject o = new JsonObject();
            o.addProperty("stepIndex", stepIndex);
            o.addProperty("stepCount", steps.size());
            o.addProperty("completedCrafts", completedCrafts);
            o.addProperty("phase", phase.name());
            o.addProperty("ticks", ticks);
            o.addProperty("usedDirectSwap", usedDirectSwap);
            o.addProperty("usedBlindTake", usedBlindTake);
            o.addProperty("pickupAttempts", pickupAttempts);
            if (!lastDiag.isEmpty()) {
                o.addProperty("diag", lastDiag);
            }
            o.add("stepReports", stepReports.deepCopy());
            return o;
        }

        @Override
        public void cancel() {
            if (isDone()) {
                return;
            }
            if (smeltChild != null && !smeltChild.isDone()) {
                smeltChild.cancel();
            }
            Minecraft mc = safeMinecraft();
            if (mc != null && mc.player != null && mc.gameMode != null) {
                cleanupMenu(mc, mc.player.containerMenu, closeOnFinish);
            }
            status = Status.CANCELLED;
            error = "Cancelled";
        }

        @Override
        public void tick(Minecraft mc) {
            if (isDone()) {
                return;
            }
            if (mc == null || mc.player == null || mc.level == null || mc.gameMode == null) {
                fail(mc, "Minecraft player/level/gameMode unavailable");
                return;
            }
            if (++ticks > maxTicks) {
                fail(mc, "Crafting timed out after " + maxTicks + " ticks at phase " + phase);
                return;
            }
            if (cooldown > 0) {
                cooldown--;
                return;
            }

            LocalPlayer player = mc.player;
            switch (phase) {
                case START_STEP -> tickStartStep(mc, player);
                case FIND_OR_PLACE_TABLE -> tickFindOrPlaceTable(mc, player);
                case PLACE_TABLE -> tickPlaceTable(mc, player);
                case WAIT_TABLE_BLOCK -> tickWaitTableBlock(mc, player);
                case OPEN_TABLE -> tickOpenTable(mc, player);
                case WAIT_TABLE_MENU -> tickWaitTableMenu(mc, player);
                case CLEAR_GRID -> tickClearGrid(mc, player);
                case FILL_GRID -> tickFillGrid(mc, player);
                case WAIT_RESULT_SYNC -> tickWaitResultSync(mc, player);
                case TAKE_RESULT -> tickTakeResult(mc, player);
                case WAIT_RESULT_COLLECT -> tickWaitResultCollect(mc, player);
                case RUN_SMELT_CHILD -> tickSmeltChild(mc);
                case CLEANUP_DONE -> {
                    cleanupMenu(mc, player.containerMenu, closeOnFinish);
                    status = Status.SUCCEEDED;
                }
            }
        }

        private void tickStartStep(Minecraft mc, LocalPlayer player) {
            if (stepIndex >= steps.size()) {
                phase = Phase.CLEANUP_DONE;
                return;
            }
            CraftStep step = steps.get(stepIndex);
            if (step.isSmelting()) {
                String input = step.ingredientsPerCraft().isEmpty()
                        ? ""
                        : step.ingredientsPerCraft().keySet().iterator().next();
                if (input.isEmpty()) {
                    fail(mc, "Smelting step has no input ingredient: " + step.outputItem());
                    return;
                }
                int neededInput = Math.max(1, step.craftTimes() * step.ingredientsPerCraft().getOrDefault(input, 1));
                smeltChild = new SmeltTask(context, id + "-smelt-" + stepIndex,
                        input, neededInput, "", step.station(), null, Math.max(600, maxTicks - ticks), false);
                phase = Phase.RUN_SMELT_CHILD;
                return;
            }

            remainingCrafts = step.craftTimes();
            currentBatch = 1;
            resultWaitSwapRetries = 0;
            clearGridAttempts = 0;
            if (step.fits2x2()) {
                if (player.containerMenu != player.inventoryMenu) {
                    player.closeContainer();
                    cooldown = 2;
                    return;
                }
                if (!player.hasInfiniteMaterials() && mc.gui != null && mc.gui.screen() == null) {
                    mc.gui.setScreen(new InventoryScreen(player));
                    openedInventoryScreen = true;
                    cooldown = 1;
                    return;
                }
                targetGridMap = mapRecipeToMenuSlots(step.toRecipe(), 2, 2);
                if (targetGridMap.isEmpty()) {
                    fail(mc, "Unable to map 2x2 grid for " + step.outputItem());
                    return;
                }
                orderedGridSlots = new ArrayList<>(targetGridMap.keySet());
                Collections.sort(orderedGridSlots);
                phase = Phase.CLEAR_GRID;
            } else {
                if (openedInventoryScreen && mc.gui != null && mc.gui.screen() instanceof InventoryScreen) {
                    mc.gui.setScreen(null);
                    openedInventoryScreen = false;
                }
                targetGridMap = mapRecipeToMenuSlots(step.toRecipe(), 3, 3);
                if (targetGridMap.isEmpty()) {
                    fail(mc, "Unable to map 3x3 grid for " + step.outputItem());
                    return;
                }
                orderedGridSlots = new ArrayList<>(targetGridMap.keySet());
                Collections.sort(orderedGridSlots);
                if (player.containerMenu instanceof CraftingMenu) {
                    phase = Phase.CLEAR_GRID;
                } else {
                    phase = Phase.FIND_OR_PLACE_TABLE;
                }
            }
        }

        private void tickSmeltChild(Minecraft mc) {
            smeltChild.tick(mc);
            if (!smeltChild.isDone()) {
                return;
            }
            if (smeltChild.status() != Status.SUCCEEDED) {
                fail(mc, "Smelting step failed: " + smeltChild.errorMessage());
                return;
            }
            JsonObject report = new JsonObject();
            report.addProperty("outputItem", steps.get(stepIndex).outputItem());
            report.addProperty("station", steps.get(stepIndex).station());
            report.add("smelt", smeltChild.resultJson());
            stepReports.add(report);
            smeltChild = null;
            stepIndex++;
            phase = Phase.START_STEP;
        }

        private void tickFindOrPlaceTable(Minecraft mc, LocalPlayer player) {
            BlockPos nearby = findNearestBlock(mc.level, player.getEyePosition(),
                    Set.of("minecraft:crafting_table"), STATION_SEARCH_RADIUS, MAX_INTERACT_REACH);
            if (nearby != null) {
                tablePos = nearby;
                phase = Phase.OPEN_TABLE;
                return;
            }
            int invSlot = findPlayerInventorySlot(player.getInventory(), "minecraft:crafting_table");
            if (invSlot < 0) {
                fail(mc, "No minecraft:crafting_table within reach and none in inventory");
                return;
            }
            BlockPos placeTarget = findPlaceableSpot(mc.level, player);
            if (placeTarget == null) {
                fail(mc, "No unobstructed solid spot near player to place crafting_table");
                return;
            }
            tablePos = placeTarget;
            placeSupportPos = placeTarget.below();
            phase = Phase.PLACE_TABLE;
        }

        private void tickPlaceTable(Minecraft mc, LocalPlayer player) {
            if (player.containerMenu != player.inventoryMenu) {
                player.closeContainer();
                cooldown = 2;
                return;
            }
            boolean placed = tryPlaceBlock(context, mc, player, "minecraft:crafting_table", tablePos, placeSupportPos);
            if (!placed) {
                // Retry once after swap settles
                if (++waitTicks < SWAP_WAIT_TICKS + 3) {
                    cooldown = 1;
                    return;
                }
                fail(mc, "Failed to place crafting_table at " + formatPos(tablePos));
                return;
            }
            waitTicks = 0;
            phase = Phase.WAIT_TABLE_BLOCK;
            cooldown = PLACE_WAIT_TICKS;
        }

        private void tickWaitTableBlock(Minecraft mc, LocalPlayer player) {
            if (blockIdAt(mc.level, tablePos).equals("minecraft:crafting_table")) {
                waitTicks = 0;
                phase = Phase.OPEN_TABLE;
                return;
            }
            if (++waitTicks > 15) {
                fail(mc, "Placed crafting_table did not appear at " + formatPos(tablePos));
            }
        }

        private void tickOpenTable(Minecraft mc, LocalPlayer player) {
            if (player.containerMenu instanceof CraftingMenu) {
                phase = Phase.CLEAR_GRID;
                return;
            }
            boolean opened = tryInteractBlock(context, mc, player, tablePos);
            if (!opened) {
                fail(mc, "Failed to interact with crafting_table at " + formatPos(tablePos));
                return;
            }
            waitTicks = 0;
            phase = Phase.WAIT_TABLE_MENU;
        }

        private void tickWaitTableMenu(Minecraft mc, LocalPlayer player) {
            if (player.containerMenu instanceof CraftingMenu) {
                waitTicks = 0;
                phase = Phase.CLEAR_GRID;
                return;
            }
            if (++waitTicks > OPEN_WAIT_TICKS) {
                fail(mc, "Timed out waiting for CraftingMenu after interacting at " + formatPos(tablePos));
            }
        }

        private void tickClearGrid(Minecraft mc, LocalPlayer player) {
            AbstractContainerMenu menu = player.containerMenu;
            if (!returnCarriedToInventory(mc, menu)) {
                lastDiag = buildContainerDiag(mc, menu, player, -1, "", currentBatch, pickupAttempts, swapFallbackTried);
                fail(mc, "No inventory space to clear carried cursor item (" + lastDiag + ")");
                return;
            }
            int gridCount = steps.get(stepIndex).fits2x2() ? 4 : 9;
            for (int slotIdx = 1; slotIdx <= gridCount && slotIdx < menu.slots.size(); slotIdx++) {
                if (menu.getSlot(slotIdx).hasItem()) {
                    if (++clearGridAttempts > MAX_CLEAR_GRID_ATTEMPTS) {
                        lastDiag = buildContainerDiag(mc, menu, player, slotIdx, "", currentBatch, pickupAttempts, swapFallbackTried);
                        fail(mc, "Failed to clear crafting grid slot " + slotIdx + " (" + lastDiag + ")");
                        return;
                    }
                    mc.gameMode.handleContainerInput(menu.containerId, slotIdx, 0, ContainerInput.QUICK_MOVE, player);
                    if (menu.getSlot(slotIdx).hasItem()) {
                        // Fallback if QUICK_MOVE is blocked (e.g. locked slot / mod mixin)
                        mc.gameMode.handleContainerInput(menu.containerId, slotIdx, 0, ContainerInput.PICKUP, player);
                        returnCarriedToInventory(mc, menu);
                    }
                    cooldown = CLICK_COOLDOWN_TICKS;
                    return;
                }
            }
            clearGridAttempts = 0;
            CraftStep step = steps.get(stepIndex);
            currentBatch = computeSafeBatch(player, remainingCrafts, step.ingredientsPerCraft());
            if (currentBatch <= 0) {
                lastDiag = buildContainerDiag(mc, menu, player, -1, step.outputItem(), remainingCrafts, pickupAttempts, swapFallbackTried);
                fail(mc, "Insufficient unlocked ingredients in inventory for " + step.outputItem() + " (" + lastDiag + ")");
                return;
            }
            gridSlotCursor = 0;
            lastGridCursor = -1;
            lastGridTargetCount = -1;
            gridSlotStallTicks = 0;
            pickupAttempts = 0;
            swapFallbackTried = false;
            usedDirectSwap = false;
            blindTakeTried = false;
            usedBlindTake = false;
            takeResultRetries = 0;
            slotWaitStartCount = countInventoryItems(player.getInventory(), step.outputItem());
            phase = Phase.FILL_GRID;
        }

        private void tickFillGrid(Minecraft mc, LocalPlayer player) {
            AbstractContainerMenu menu = player.containerMenu;
            if (gridSlotCursor >= orderedGridSlots.size()) {
                returnCarriedToInventory(mc, menu);
                waitTicks = 0;
                phase = Phase.WAIT_RESULT_SYNC;
                return;
            }
            int targetSlot = orderedGridSlots.get(gridSlotCursor);
            if (targetSlot < 0 || targetSlot >= menu.slots.size()) {
                lastDiag = buildContainerDiag(mc, menu, player, targetSlot, "", currentBatch, pickupAttempts, swapFallbackTried);
                fail(mc, "Target crafting slot out of bounds: " + targetSlot + " (" + lastDiag + ")");
                return;
            }
            String neededItem = targetGridMap.get(targetSlot);
            int beforeCount = menu.getSlot(targetSlot).getItem().getCount();

            if (gridSlotCursor != lastGridCursor || beforeCount > lastGridTargetCount) {
                lastGridCursor = gridSlotCursor;
                lastGridTargetCount = beforeCount;
                gridSlotStallTicks = 0;
            }

            boolean hasUnlockedTarget = beforeCount >= currentBatch
                    && matchesIngredientToken(neededItem, itemId(menu.getSlot(targetSlot).getItem()));
            boolean hasUnlockedCarried = !menu.getCarried().isEmpty()
                    && matchesIngredientToken(neededItem, itemId(menu.getCarried()));
            if (!hasUnlockedTarget && !hasUnlockedCarried && hasOnlyAgeLockedMatches(menu, player, neededItem)) {
                lastDiag = buildContainerDiag(mc, menu, player, targetSlot, neededItem, currentBatch, pickupAttempts, swapFallbackTried);
                fail(mc, "Ingredient " + neededItem + " is sealed by player's current Age (" + lastDiag + ")");
                return;
            }

            // Atomic same-tick PICKUP burst prevents cursor items from dangling across tick boundaries.
            int burstLen = countConsecutiveMatchingSlots(orderedGridSlots, targetGridMap, gridSlotCursor, MAX_ATOMIC_BURST_SLOTS);
            boolean issuedPickup = false;
            if (menu.getCarried().isEmpty() && targetSlot < menu.slots.size()
                    && (menu.getSlot(targetSlot).getItem().isEmpty()
                    || matchesIngredientToken(neededItem, itemId(menu.getSlot(targetSlot).getItem())))) {
                int srcSlot = findMenuPlayerSlot(menu, player.getInventory(), neededItem, player);
                if (srcSlot >= 0) {
                    mc.gameMode.handleContainerInput(menu.containerId, srcSlot, 0, ContainerInput.PICKUP, player);
                    issuedPickup = true;
                    pickupAttempts++;
                }
            }

            int advanced = 0;
            if (!menu.getCarried().isEmpty() && matchesIngredientToken(neededItem, itemId(menu.getCarried()))) {
                String activeItemId = itemId(menu.getCarried());
                for (int i = 0; i < burstLen; i++) {
                    int sIdx = orderedGridSlots.get(gridSlotCursor + i);
                    if (sIdx < 0 || sIdx >= menu.slots.size()) {
                        break;
                    }
                    ItemStack cur = menu.getSlot(sIdx).getItem();
                    if (!cur.isEmpty() && !itemId(cur).equals(activeItemId)) {
                        break;
                    }
                    int rem = currentBatch - cur.getCount();
                    if (rem <= 0) {
                        advanced++;
                        continue;
                    }
                    ItemStack carried = menu.getCarried();
                    if (carried.isEmpty() || !itemId(carried).equals(activeItemId)) {
                        break;
                    }
                    if (carried.getCount() <= rem) {
                        mc.gameMode.handleContainerInput(menu.containerId, sIdx, 0, ContainerInput.PICKUP, player);
                    } else {
                        for (int k = 0; k < rem && !menu.getCarried().isEmpty(); k++) {
                            int slotPrev = menu.getSlot(sIdx).getItem().getCount();
                            mc.gameMode.handleContainerInput(menu.containerId, sIdx, 1, ContainerInput.PICKUP, player);
                            if (menu.getSlot(sIdx).getItem().getCount() <= slotPrev) {
                                break;
                            }
                        }
                    }
                    if (menu.getSlot(sIdx).getItem().getCount() >= currentBatch
                            && itemId(menu.getSlot(sIdx).getItem()).equals(activeItemId)) {
                        advanced++;
                    } else {
                        break;
                    }
                }
                returnCarriedToInventory(mc, menu);
            } else if (!menu.getCarried().isEmpty() && !matchesIngredientToken(neededItem, itemId(menu.getCarried()))) {
                returnCarriedToInventory(mc, menu);
                gridSlotStallTicks++;
                cooldown = CLICK_COOLDOWN_TICKS;
                return;
            } else if (menu.getSlot(targetSlot).getItem().getCount() >= currentBatch
                    && matchesIngredientToken(neededItem, itemId(menu.getSlot(targetSlot).getItem()))) {
                advanced = 1;
            } else if (!issuedPickup) {
                // Non-empty wrong item in target slot or empty src slot — use single step helper.
                boolean doneSlot = stepPlaceItemsIntoSlot(mc, menu, targetSlot, neededItem, currentBatch);
                if (doneSlot) {
                    returnCarriedToInventory(mc, menu);
                    advanced = 1;
                } else {
                    returnCarriedToInventory(mc, menu);
                }
            }

            if (advanced > 0) {
                gridSlotCursor += advanced;
                gridSlotStallTicks = 0;
                pickupAttempts = 0;
                lastGridTargetCount = -1;
                if (gridSlotCursor >= orderedGridSlots.size()) {
                    waitTicks = 0;
                    phase = Phase.WAIT_RESULT_SYNC;
                    return;
                }
                cooldown = CLICK_COOLDOWN_TICKS;
                return;
            }

            int afterCount = targetSlot < menu.slots.size() ? menu.getSlot(targetSlot).getItem().getCount() : 0;
            if (afterCount > beforeCount) {
                lastGridTargetCount = afterCount;
                gridSlotStallTicks = 0;
                cooldown = CLICK_COOLDOWN_TICKS;
                return;
            }

            gridSlotStallTicks++;
            int available = countMenuPlayerItem(menu, player.getInventory(), neededItem, player)
                    + (matchesIngredientToken(neededItem, itemId(menu.getCarried())) ? menu.getCarried().getCount() : 0)
                    + (targetSlot < menu.slots.size() && matchesIngredientToken(neededItem, itemId(menu.getSlot(targetSlot).getItem()))
                    ? menu.getSlot(targetSlot).getItem().getCount() : 0);
            if (available < currentBatch) {
                lastDiag = buildContainerDiag(mc, menu, player, targetSlot, neededItem, currentBatch, pickupAttempts, swapFallbackTried);
                fail(mc, "Missing ingredient " + neededItem + " for " + steps.get(stepIndex).outputItem()
                        + " (need " + currentBatch + ", have " + available + "; " + lastDiag + ")");
                return;
            }

            // Cursor-bypassing ContainerInput.SWAP fallback for single-slot, single-batch recipes (e.g. log -> planks).
            if (shouldFallbackToSwap(orderedGridSlots.size(), currentBatch, pickupAttempts, swapFallbackTried)) {
                swapFallbackTried = true;
                if (tryDirectSwapIntoGridSlot(mc, menu, player, targetSlot, neededItem)) {
                    usedDirectSwap = true;
                    gridSlotCursor++;
                    gridSlotStallTicks = 0;
                    waitTicks = 0;
                    phase = Phase.WAIT_RESULT_SYNC;
                    return;
                }
            }

            if (isFillStalled(gridSlotStallTicks, MAX_FILL_SLOT_STALL_TICKS)
                    || (issuedPickup && pickupAttempts >= MAX_FILL_PICKUP_ATTEMPTS && !shouldFallbackToSwap(orderedGridSlots.size(), currentBatch, pickupAttempts, swapFallbackTried))) {
                lastDiag = buildContainerDiag(mc, menu, player, targetSlot, neededItem, currentBatch, pickupAttempts, swapFallbackTried);
                fail(mc, "Stalled in FILL_GRID placing " + neededItem + " into slot " + targetSlot + " (" + lastDiag + ")");
                return;
            }
            cooldown = CLICK_COOLDOWN_TICKS;
        }

        private void tickWaitResultSync(Minecraft mc, LocalPlayer player) {
            AbstractContainerMenu menu = player.containerMenu;
            CraftStep step = steps.get(stepIndex);
            if (menu.slots.isEmpty()) {
                fail(mc, "Container menu has no result slot 0");
                return;
            }
            ItemStack result = menu.getSlot(0).getItem();
            if (!result.isEmpty()) {
                String actualId = itemId(result);
                if (actualId.equals(step.outputItem())) {
                    craftedOutputBefore = countInventoryItems(player.getInventory(), step.outputItem());
                    phase = Phase.TAKE_RESULT;
                    return;
                }
                if (++waitTicks > RESULT_SYNC_WAIT_TICKS) {
                    lastDiag = buildContainerDiag(mc, menu, player, 0, step.outputItem(), currentBatch, pickupAttempts, swapFallbackTried);
                    fail(mc, "Expected " + step.outputItem() + " in result slot 0, got " + actualId + " (" + lastDiag + ")");
                }
                return;
            }
            waitTicks++;
            int missingSlot = -1;
            if (waitTicks >= MAX_GRID_VERIFY_WAIT_TICKS) {
                missingSlot = findMissingOrRevertedGridSlot(menu, targetGridMap, currentBatch);
                if (missingSlot >= 0) {
                    String neededItem = targetGridMap.get(missingSlot);
                    if (shouldFallbackToSwap(orderedGridSlots.size(), currentBatch, 1, swapFallbackTried)) {
                        swapFallbackTried = true;
                        if (tryDirectSwapIntoGridSlot(mc, menu, player, missingSlot, neededItem)) {
                            usedDirectSwap = true;
                            waitTicks = 0;
                            return;
                        }
                    }
                    if (resultWaitSwapRetries < 1) {
                        resultWaitSwapRetries++;
                        phase = Phase.CLEAR_GRID;
                        return;
                    }
                    lastDiag = buildContainerDiag(mc, menu, player, missingSlot, neededItem, currentBatch, pickupAttempts, swapFallbackTried);
                    fail(mc, "Crafting grid slot " + missingSlot + " reverted before result synced (" + lastDiag + ")");
                    return;
                }
            }
            if (waitTicks >= FASTBENCH_BLIND_PROBE_WAIT_TICKS && !blindTakeTried && missingSlot < 0) {
                boolean screenIsInv = mc.gui != null && mc.gui.screen() instanceof InventoryScreen;
                boolean screenIsCraft = mc.gui != null && mc.gui.screen() instanceof CraftingScreen;
                if (isFastBenchBlindScreen(menu instanceof InventoryMenu, menu instanceof CraftingMenu, screenIsInv, screenIsCraft)) {
                    // FastWorkbench's CraftResultSlotExt.set() is a no-op and RecipePayload$Provider
                    // drops updates when screen is null or CreativeModeInventoryScreen; probe slot 0 server-side.
                    blindTakeTried = true;
                    usedBlindTake = true;
                    craftedOutputBefore = countInventoryItems(player.getInventory(), step.outputItem());
                    performExactSingleCraftTake(mc, menu, player);
                    waitTicks = 0;
                    phase = Phase.WAIT_RESULT_COLLECT;
                    cooldown = RESULT_COLLECT_SYNC_TICKS;
                    return;
                }
            }
            if (waitTicks > RESULT_SYNC_WAIT_TICKS) {
                lastDiag = buildContainerDiag(mc, menu, player, 0, step.outputItem(), currentBatch, pickupAttempts, swapFallbackTried);
                fail(mc, "Result slot 0 stayed empty for recipe " + step.recipeId() + " (" + step.outputItem()
                        + "; check if recipe is overridden/disabled by modpack; " + lastDiag + ")");
            }
        }

        private void tickTakeResult(Minecraft mc, LocalPlayer player) {
            AbstractContainerMenu menu = player.containerMenu;
            CraftStep step = steps.get(stepIndex);
            if (!returnCarriedToInventory(mc, menu)) {
                lastDiag = buildContainerDiag(mc, menu, player, 0, step.outputItem(), currentBatch, pickupAttempts, swapFallbackTried);
                fail(mc, "Cannot clear cursor before taking result (" + lastDiag + ")");
                return;
            }
            if (menu.slots.isEmpty()) {
                fail(mc, "Container menu has no result slot 0");
                return;
            }
            ItemStack result = menu.getSlot(0).getItem();
            if (result.isEmpty() || !itemId(result).equals(step.outputItem())) {
                fail(mc, "Result slot 0 changed unexpectedly before pickup");
                return;
            }
            int maxGridCount = 0;
            for (int sIdx : orderedGridSlots) {
                if (sIdx >= 0 && sIdx < menu.slots.size()) {
                    maxGridCount = Math.max(maxGridCount, menu.getSlot(sIdx).getItem().getCount());
                }
            }
            if (shouldUseExactSingleCraftTake(usedDirectSwap, maxGridCount, currentBatch)) {
                performExactSingleCraftTake(mc, menu, player);
            } else {
                mc.gameMode.handleContainerInput(menu.containerId, 0, 0, ContainerInput.QUICK_MOVE, player);
            }
            waitTicks = 0;
            phase = Phase.WAIT_RESULT_COLLECT;
            cooldown = RESULT_COLLECT_SYNC_TICKS;
        }

        private void tickWaitResultCollect(Minecraft mc, LocalPlayer player) {
            CraftStep step = steps.get(stepIndex);
            AbstractContainerMenu menu = player.containerMenu;
            returnCarriedToInventory(mc, menu);
            int afterCount = countInventoryItems(player.getInventory(), step.outputItem());
            boolean collected = afterCount > craftedOutputBefore
                    || (!usedDirectSwap && !usedBlindTake && !menu.slots.isEmpty() && !menu.getSlot(0).hasItem());
            if (collected) {
                int doneThisTake = computeCompletedCraftsForTake(usedBlindTake, currentBatch);
                remainingCrafts = Math.max(0, remainingCrafts - doneThisTake);
                completedCrafts += doneThisTake;
                if (remainingCrafts > 0) {
                    resultWaitSwapRetries = 0;
                    phase = Phase.CLEAR_GRID;
                    return;
                }
                // Return any surplus ingredients left in the crafting grid before advancing steps.
                if (menu instanceof InventoryMenu || menu instanceof CraftingMenu) {
                    int gridCount = menu instanceof InventoryMenu ? 4 : 9;
                    for (int s = 1; s <= gridCount && s < menu.slots.size(); s++) {
                        if (menu.getSlot(s).hasItem()) {
                            mc.gameMode.handleContainerInput(menu.containerId, s, 0, ContainerInput.QUICK_MOVE, player);
                            if (menu.getSlot(s).hasItem()) {
                                mc.gameMode.handleContainerInput(menu.containerId, s, 0, ContainerInput.PICKUP, player);
                                returnCarriedToInventory(mc, menu);
                            }
                        }
                    }
                }
                JsonObject report = new JsonObject();
                report.addProperty("outputItem", step.outputItem());
                report.addProperty("craftTimes", step.craftTimes());
                report.addProperty("station", step.fits2x2() ? STATION_INVENTORY_2X2 : STATION_CRAFTING_TABLE);
                report.addProperty("gainedApprox", Math.max(0, afterCount - slotWaitStartCount));
                report.addProperty("usedDirectSwap", usedDirectSwap);
                report.addProperty("usedBlindTake", usedBlindTake);
                stepReports.add(report);
                stepIndex++;
                phase = Phase.START_STEP;
                return;
            }
            if (++waitTicks == 5 && !usedBlindTake && takeResultRetries == 0 && !menu.slots.isEmpty()
                    && menu.getSlot(0).hasItem()
                    && itemId(menu.getSlot(0).getItem()).equals(step.outputItem())) {
                takeResultRetries++;
                performExactSingleCraftTake(mc, menu, player);
                cooldown = RESULT_COLLECT_SYNC_TICKS;
                return;
            }
            if (usedBlindTake && waitTicks > FASTBENCH_BLIND_COLLECT_WAIT_TICKS) {
                lastDiag = buildContainerDiag(mc, menu, player, 0, step.outputItem(), currentBatch, pickupAttempts, swapFallbackTried);
                fail(mc, "Result slot 0 stayed empty and server blind-take yielded no " + step.outputItem()
                        + " for recipe " + step.recipeId() + " (recipe may be overridden/disabled by modpack; " + lastDiag + ")");
                return;
            }
            if (waitTicks > 10) {
                lastDiag = buildContainerDiag(mc, menu, player, 0, step.outputItem(), currentBatch, pickupAttempts, swapFallbackTried);
                fail(mc, "Failed to collect crafted result " + step.outputItem() + " (" + lastDiag + ")");
            }
        }

        private void fail(Minecraft mc, String reason) {
            if (mc != null && mc.player != null && mc.gameMode != null) {
                cleanupMenu(mc, mc.player.containerMenu, closeOnFinish);
            }
            status = Status.FAILED;
            error = reason;
        }

        private void cleanupMenu(Minecraft mc, AbstractContainerMenu menu, boolean closeContainer) {
            if (menu == null || mc.player == null || mc.gameMode == null) {
                return;
            }
            try {
                returnCarriedToInventory(mc, menu);
                if (menu instanceof InventoryMenu || menu instanceof CraftingMenu) {
                    int gridCount = menu instanceof InventoryMenu ? 4 : 9;
                    for (int s = 1; s <= gridCount && s < menu.slots.size(); s++) {
                        if (menu.getSlot(s).hasItem()) {
                            mc.gameMode.handleContainerInput(menu.containerId, s, 0, ContainerInput.QUICK_MOVE, mc.player);
                            if (menu.getSlot(s).hasItem()) {
                                mc.gameMode.handleContainerInput(menu.containerId, s, 0, ContainerInput.PICKUP, mc.player);
                                returnCarriedToInventory(mc, menu);
                            }
                        }
                    }
                }
                if (closeContainer && menu != mc.player.inventoryMenu) {
                    mc.player.closeContainer();
                } else if (closeContainer && openedInventoryScreen && mc.gui != null
                        && mc.gui.screen() instanceof InventoryScreen) {
                    mc.gui.setScreen(null);
                    openedInventoryScreen = false;
                }
            } catch (Throwable ignored) {
                // Cleanup must never mask the primary task result or cancel signal.
            }
        }

        private static int computeSafeBatch(
                LocalPlayer player,
                int remainingCrafts,
                Map<String, Integer> ingredientsPerCraft) {
            if (remainingCrafts <= 0) {
                return 0;
            }
            int maxPossible = Math.min(remainingCrafts, 64);
            for (Map.Entry<String, Integer> e : ingredientsPerCraft.entrySet()) {
                int have = countInventoryItems(player.getInventory(), e.getKey(), player);
                int per = Math.max(1, e.getValue());
                maxPossible = Math.min(maxPossible, have / per);
            }
            return Math.max(0, maxPossible);
        }
    }

    // -------------------------------------------------------------------------
    // Live MindTask: furnace / smoker / blast_furnace automation
    // -------------------------------------------------------------------------

    private static final class SmeltTask implements MindTask {
        private enum Phase {
            FIND_OR_PLACE_STATION,
            PLACE_STATION,
            WAIT_STATION_BLOCK,
            OPEN_STATION,
            WAIT_MENU,
            LOAD_INPUT,
            LOAD_FUEL,
            WAIT_OUTPUT,
            COLLECT_OUTPUT,
            DONE
        }

        private final MindContext context;
        private final String id;
        private final String inputItem;
        private final int count;
        private final String requestedFuel;
        private final String requestedStation;
        private final BlockPos explicitPos;
        private final int maxTicks;
        private final boolean closeOnFinish;

        private Status status = Status.RUNNING;
        private String error = "";
        private Phase phase = Phase.FIND_OR_PLACE_STATION;
        private int ticks;
        private int cooldown;
        private int waitTicks;
        private int collectedCount;
        private int beforeCollectInvCount;
        private int lastSeenResultCount;
        private int pendingCollectBefore;
        private int collectRetries;
        private int idleTicks;
        private String resolvedStation = STATION_FURNACE;
        private BlockPos stationPos;
        private BlockPos placeSupportPos;
        private String activeFuelItem = "";
        private String outputItemObserved = "";

        SmeltTask(
                MindContext context,
                String id,
                String inputItem,
                int count,
                String requestedFuel,
                String requestedStation,
                BlockPos explicitPos,
                int maxTicks,
                boolean closeOnFinish) {
            this.context = context;
            this.id = id;
            this.inputItem = inputItem;
            this.count = Math.max(1, count);
            this.requestedFuel = requestedFuel == null ? "" : requestedFuel;
            this.requestedStation = (requestedStation == null || requestedStation.isBlank()) ? "auto" : requestedStation;
            this.explicitPos = explicitPos;
            this.maxTicks = maxTicks;
            this.closeOnFinish = closeOnFinish;
        }

        @Override
        public String id() {
            return id;
        }

        @Override
        public String type() {
            return "craft.smelt";
        }

        @Override
        public Status status() {
            return status;
        }

        @Override
        public double progress() {
            if (status == Status.SUCCEEDED) {
                return 1.0;
            }
            return Math.max(0.0, Math.min(1.0, (double) (collectedCount + lastSeenResultCount) / count));
        }

        @Override
        public String errorMessage() {
            return error;
        }

        @Override
        public JsonObject resultJson() {
            JsonObject o = new JsonObject();
            o.addProperty("inputItem", inputItem);
            o.addProperty("outputItem", outputItemObserved);
            o.addProperty("station", resolvedStation);
            o.addProperty("requestedCount", count);
            o.addProperty("collectedCount", collectedCount);
            o.addProperty("pendingOutputCount", lastSeenResultCount);
            o.addProperty("fuelItem", activeFuelItem);
            o.addProperty("phase", phase.name());
            o.addProperty("ticks", ticks);
            if (stationPos != null) {
                o.addProperty("x", stationPos.getX());
                o.addProperty("y", stationPos.getY());
                o.addProperty("z", stationPos.getZ());
            }
            return o;
        }

        @Override
        public void cancel() {
            if (isDone()) {
                return;
            }
            Minecraft mc = safeMinecraft();
            if (mc != null && mc.player != null && mc.gameMode != null) {
                returnCarriedToInventory(mc, mc.player.containerMenu);
                if (closeOnFinish && mc.player.containerMenu != mc.player.inventoryMenu) {
                    mc.player.closeContainer();
                }
            }
            status = Status.CANCELLED;
            error = "Cancelled";
        }

        @Override
        public void tick(Minecraft mc) {
            if (isDone()) {
                return;
            }
            if (mc == null || mc.player == null || mc.level == null || mc.gameMode == null) {
                fail(mc, "Minecraft player/level/gameMode unavailable");
                return;
            }
            if (++ticks > maxTicks) {
                fail(mc, "Smelting timed out after " + maxTicks + " ticks (collected " + collectedCount + "/" + count + ")");
                return;
            }
            if (cooldown > 0) {
                cooldown--;
                return;
            }

            LocalPlayer player = mc.player;
            switch (phase) {
                case FIND_OR_PLACE_STATION -> tickFindStation(mc, player);
                case PLACE_STATION -> tickPlaceStation(mc, player);
                case WAIT_STATION_BLOCK -> tickWaitStationBlock(mc);
                case OPEN_STATION -> tickOpenStation(mc, player);
                case WAIT_MENU -> tickWaitMenu(player);
                case LOAD_INPUT -> tickLoadInput(mc, player);
                case LOAD_FUEL -> tickLoadFuel(mc, player);
                case WAIT_OUTPUT -> tickWaitOutput(mc, player);
                case COLLECT_OUTPUT -> tickCollectOutput(mc, player);
                case DONE -> {
                    returnCarriedToInventory(mc, player.containerMenu);
                    if (closeOnFinish && player.containerMenu != player.inventoryMenu) {
                        player.closeContainer();
                    }
                    status = Status.SUCCEEDED;
                }
            }
        }

        private void tickFindStation(Minecraft mc, LocalPlayer player) {
            if (player.containerMenu instanceof AbstractFurnaceMenu) {
                phase = Phase.LOAD_INPUT;
                return;
            }
            if (explicitPos != null) {
                stationPos = explicitPos;
                resolvedStation = stripNamespace(blockIdAt(mc.level, explicitPos));
                phase = Phase.OPEN_STATION;
                return;
            }
            Set<String> targets = switch (requestedStation) {
                case STATION_SMOKER -> Set.of("minecraft:smoker");
                case STATION_BLAST_FURNACE -> Set.of("minecraft:blast_furnace");
                case STATION_FURNACE -> Set.of("minecraft:furnace");
                default -> Set.of("minecraft:furnace", "minecraft:blast_furnace", "minecraft:smoker");
            };
            BlockPos nearby = findNearestBlock(mc.level, player.getEyePosition(),
                    targets, STATION_SEARCH_RADIUS, MAX_INTERACT_REACH);
            if (nearby != null) {
                stationPos = nearby;
                resolvedStation = stripNamespace(blockIdAt(mc.level, nearby));
                phase = Phase.OPEN_STATION;
                return;
            }
            for (String candidateId : targets) {
                if (findPlayerInventorySlot(player.getInventory(), candidateId) >= 0) {
                    BlockPos spot = findPlaceableSpot(mc.level, player);
                    if (spot == null) {
                        fail(mc, "No unobstructed solid spot to place " + candidateId);
                        return;
                    }
                    resolvedStation = stripNamespace(candidateId);
                    stationPos = spot;
                    placeSupportPos = spot.below();
                    phase = Phase.PLACE_STATION;
                    return;
                }
            }
            fail(mc, "No " + requestedStation + " within reach and none in inventory");
        }

        private void tickPlaceStation(Minecraft mc, LocalPlayer player) {
            if (player.containerMenu != player.inventoryMenu) {
                player.closeContainer();
                cooldown = 2;
                return;
            }
            String blockId = "minecraft:" + resolvedStation;
            if (!tryPlaceBlock(context, mc, player, blockId, stationPos, placeSupportPos)) {
                if (++waitTicks < SWAP_WAIT_TICKS + 3) {
                    cooldown = 1;
                    return;
                }
                fail(mc, "Failed to place " + blockId + " at " + formatPos(stationPos));
                return;
            }
            waitTicks = 0;
            phase = Phase.WAIT_STATION_BLOCK;
            cooldown = PLACE_WAIT_TICKS;
        }

        private void tickWaitStationBlock(Minecraft mc) {
            String blockId = "minecraft:" + resolvedStation;
            if (blockIdAt(mc.level, stationPos).equals(blockId)) {
                waitTicks = 0;
                phase = Phase.OPEN_STATION;
                return;
            }
            if (++waitTicks > 15) {
                fail(mc, "Placed " + blockId + " did not appear at " + formatPos(stationPos));
            }
        }

        private void tickOpenStation(Minecraft mc, LocalPlayer player) {
            if (!tryInteractBlock(context, mc, player, stationPos)) {
                fail(mc, "Failed to open furnace station at " + formatPos(stationPos));
                return;
            }
            waitTicks = 0;
            phase = Phase.WAIT_MENU;
        }

        private void tickWaitMenu(LocalPlayer player) {
            if (player.containerMenu instanceof AbstractFurnaceMenu) {
                waitTicks = 0;
                phase = Phase.LOAD_INPUT;
                return;
            }
            if (++waitTicks > OPEN_WAIT_TICKS) {
                fail(safeMinecraft(), "Timed out waiting for AbstractFurnaceMenu at " + formatPos(stationPos));
            }
        }

        private void tickLoadInput(Minecraft mc, LocalPlayer player) {
            if (!(player.containerMenu instanceof AbstractFurnaceMenu menu)) {
                fail(mc, "Furnace menu closed unexpectedly while loading input");
                return;
            }
            ItemStack inStack = menu.getSlot(AbstractFurnaceMenu.INGREDIENT_SLOT).getItem();
            if (!inStack.isEmpty() && !itemId(inStack).equals(inputItem)) {
                fail(mc, "Furnace input slot already occupied by " + itemId(inStack));
                return;
            }
            int wantInSlot = Math.min(count, 64);
            boolean done = stepPlaceItemsIntoSlot(mc, menu, AbstractFurnaceMenu.INGREDIENT_SLOT, inputItem, wantInSlot);
            if (!done) {
                int avail = countMenuPlayerItem(menu, player.getInventory(), inputItem)
                        + (itemId(menu.getCarried()).equals(inputItem) ? menu.getCarried().getCount() : 0)
                        + inStack.getCount();
                if (avail == 0) {
                    fail(mc, "Missing smelting input item: " + inputItem);
                    return;
                }
                if (inStack.getCount() >= avail) {
                    returnCarriedToInventory(mc, menu);
                    phase = Phase.LOAD_FUEL;
                    return;
                }
                cooldown = CLICK_COOLDOWN_TICKS;
                return;
            }
            returnCarriedToInventory(mc, menu);
            phase = Phase.LOAD_FUEL;
            cooldown = CLICK_COOLDOWN_TICKS;
        }

        private void tickLoadFuel(Minecraft mc, LocalPlayer player) {
            if (!(player.containerMenu instanceof AbstractFurnaceMenu menu)) {
                fail(mc, "Furnace menu closed unexpectedly while loading fuel");
                return;
            }
            ItemStack fuelSlot = menu.getSlot(AbstractFurnaceMenu.FUEL_SLOT).getItem();
            if (menu.isLit() || !fuelSlot.isEmpty()) {
                activeFuelItem = fuelSlot.isEmpty() ? activeFuelItem : itemId(fuelSlot);
                idleTicks = 0;
                phase = Phase.WAIT_OUTPUT;
                return;
            }
            String fuelId = !requestedFuel.isEmpty() ? requestedFuel : findBestFuelInMenu(menu, player.getInventory());
            if (fuelId.isEmpty()) {
                fail(mc, "No fuel item found in inventory for smelting");
                return;
            }
            activeFuelItem = fuelId;
            boolean done = stepPlaceItemsIntoSlot(mc, menu, AbstractFurnaceMenu.FUEL_SLOT, fuelId, 1);
            if (!done) {
                int avail = countMenuPlayerItem(menu, player.getInventory(), fuelId)
                        + (itemId(menu.getCarried()).equals(fuelId) ? menu.getCarried().getCount() : 0);
                if (avail == 0) {
                    fail(mc, "Missing fuel item: " + fuelId);
                    return;
                }
                cooldown = CLICK_COOLDOWN_TICKS;
                return;
            }
            returnCarriedToInventory(mc, menu);
            idleTicks = 0;
            phase = Phase.WAIT_OUTPUT;
            cooldown = CLICK_COOLDOWN_TICKS;
        }

        private void tickWaitOutput(Minecraft mc, LocalPlayer player) {
            if (!(player.containerMenu instanceof AbstractFurnaceMenu menu)) {
                fail(mc, "Furnace menu closed unexpectedly while waiting for output");
                return;
            }
            ItemStack outStack = menu.getSlot(AbstractFurnaceMenu.RESULT_SLOT).getItem();
            int outCount = outStack.getCount();
            if (!outStack.isEmpty()) {
                outputItemObserved = itemId(outStack);
            }
            if (outCount > lastSeenResultCount) {
                idleTicks = 0;
            }
            lastSeenResultCount = outCount;

            ItemStack inStack = menu.getSlot(AbstractFurnaceMenu.INGREDIENT_SLOT).getItem();
            ItemStack fuelStack = menu.getSlot(AbstractFurnaceMenu.FUEL_SLOT).getItem();

            // Collect when we have enough, stack is full, or furnace finished current input queue.
            if (outCount > 0 && (collectedCount + outCount >= count
                    || outCount >= outStack.getMaxStackSize()
                    || (inStack.isEmpty() && (!menu.isLit() || menu.getBurnProgress() <= 0.0f)))) {
                beforeCollectInvCount = countInventoryItems(player.getInventory(), outputItemObserved);
                pendingCollectBefore = 0;
                collectRetries = 0;
                phase = Phase.COLLECT_OUTPUT;
                return;
            }

            if (!menu.isLit() && fuelStack.isEmpty() && !inStack.isEmpty()) {
                // Attempt to refuel automatically before giving up.
                String nextFuel = !requestedFuel.isEmpty() ? requestedFuel : findBestFuelInMenu(menu, player.getInventory());
                if (!nextFuel.isEmpty()) {
                    phase = Phase.LOAD_FUEL;
                    return;
                }
                if (outCount > 0) {
                    beforeCollectInvCount = countInventoryItems(player.getInventory(), outputItemObserved);
                    pendingCollectBefore = 0;
                    collectRetries = 0;
                    phase = Phase.COLLECT_OUTPUT;
                    return;
                }
                fail(mc, "Furnace ran out of fuel before finishing (" + collectedCount + "/" + count + ")");
                return;
            }

            if (++idleTicks > 260 && !menu.isLit() && menu.getBurnProgress() <= 0.0f) {
                if (outCount > 0) {
                    beforeCollectInvCount = countInventoryItems(player.getInventory(), outputItemObserved);
                    pendingCollectBefore = 0;
                    collectRetries = 0;
                    phase = Phase.COLLECT_OUTPUT;
                } else {
                    fail(mc, "Furnace idle with no smelting progress for " + inputItem);
                }
            }
        }

        private void tickCollectOutput(Minecraft mc, LocalPlayer player) {
            if (!(player.containerMenu instanceof AbstractFurnaceMenu menu)) {
                fail(mc, "Furnace menu closed unexpectedly while collecting output");
                return;
            }
            if (!returnCarriedToInventory(mc, menu)) {
                fail(mc, "Cannot clear cursor before collecting furnace output");
                return;
            }
            ItemStack outStack = menu.getSlot(AbstractFurnaceMenu.RESULT_SLOT).getItem();
            int curOutCount = outStack.getCount();
            if (pendingCollectBefore > 0) {
                int moved = Math.max(0, pendingCollectBefore - curOutCount);
                if (moved > 0) {
                    collectedCount += moved;
                    pendingCollectBefore = 0;
                    collectRetries = 0;
                } else if (++collectRetries > 5) {
                    fail(mc, "Failed to shift-move furnace output (inventory full?)");
                    return;
                } else {
                    cooldown = RESULT_COLLECT_SYNC_TICKS;
                    return;
                }
            }
            if (!outStack.isEmpty()) {
                outputItemObserved = itemId(outStack);
                pendingCollectBefore = curOutCount;
                mc.gameMode.handleContainerInput(menu.containerId, AbstractFurnaceMenu.RESULT_SLOT, 0,
                        ContainerInput.QUICK_MOVE, player);
                lastSeenResultCount = 0;
                cooldown = RESULT_COLLECT_SYNC_TICKS;
                return;
            }
            int invNow = countInventoryItems(player.getInventory(), outputItemObserved);
            if (collectedCount >= count || !menu.getSlot(AbstractFurnaceMenu.INGREDIENT_SLOT).hasItem()) {
                if (collectedCount >= count || invNow > beforeCollectInvCount) {
                    phase = Phase.DONE;
                } else {
                    fail(mc, "Collected " + collectedCount + "/" + count + " (input exhausted)");
                }
                return;
            }
            phase = Phase.WAIT_OUTPUT;
        }

        private void fail(Minecraft mc, String reason) {
            if (mc != null && mc.player != null && mc.gameMode != null) {
                returnCarriedToInventory(mc, mc.player.containerMenu);
                if (closeOnFinish && mc.player.containerMenu != mc.player.inventoryMenu) {
                    mc.player.closeContainer();
                }
            }
            status = Status.FAILED;
            error = reason;
        }
    }

    // -------------------------------------------------------------------------
    // Live MindTask: generic modded/vanilla machine load -> wait -> extract
    // -------------------------------------------------------------------------

    private static final class MachineRunTask implements MindTask {
        private enum Phase {
            OPEN_MACHINE,
            WAIT_MENU,
            SNAPSHOT_BEFORE,
            LOAD_INPUTS,
            WAIT_OUTPUT,
            EXTRACT_OUTPUTS,
            DONE
        }

        private final MindContext context;
        private final String id;
        private final BlockPos pos;
        private final List<SlotInputSpec> inputSpecs;
        private final List<Integer> outputSlots;
        private final String expectedOutputItem;
        private final int expectedMinDelta;
        private final int maxTicks;
        private final boolean closeOnFinish;

        private Status status = Status.RUNNING;
        private String error = "";
        private Phase phase = Phase.OPEN_MACHINE;
        private int ticks;
        private int cooldown;
        private int waitTicks;
        private int inputCursor;
        private int extractCursor;
        private int beforeOutputCount;
        private int afterOutputCount;
        private int extractedCount;
        private int pendingExtractSlot = -1;
        private int pendingExtractBefore;
        private int extractRetries;

        MachineRunTask(
                MindContext context,
                String id,
                BlockPos pos,
                List<SlotInputSpec> inputSpecs,
                List<Integer> outputSlots,
                String expectedOutputItem,
                int expectedMinDelta,
                int maxTicks,
                boolean closeOnFinish) {
            this.context = context;
            this.id = id;
            this.pos = pos;
            this.inputSpecs = List.copyOf(inputSpecs != null ? inputSpecs : List.of());
            this.outputSlots = List.copyOf(outputSlots != null ? outputSlots : List.of());
            this.expectedOutputItem = expectedOutputItem == null ? "" : expectedOutputItem;
            this.expectedMinDelta = Math.max(1, expectedMinDelta);
            this.maxTicks = maxTicks;
            this.closeOnFinish = closeOnFinish;
        }

        @Override
        public String id() {
            return id;
        }

        @Override
        public String type() {
            return "craft.machine_run";
        }

        @Override
        public Status status() {
            return status;
        }

        @Override
        public double progress() {
            if (status == Status.SUCCEEDED) {
                return 1.0;
            }
            return switch (phase) {
                case OPEN_MACHINE, WAIT_MENU -> 0.1;
                case SNAPSHOT_BEFORE -> 0.2;
                case LOAD_INPUTS -> 0.25 + 0.25 * (inputSpecs.isEmpty() ? 1.0 : (double) inputCursor / inputSpecs.size());
                case WAIT_OUTPUT -> {
                    int delta = Math.max(0, afterOutputCount - beforeOutputCount);
                    yield 0.5 + 0.35 * Math.min(1.0, (double) delta / expectedMinDelta);
                }
                case EXTRACT_OUTPUTS -> 0.85 + 0.15 * (outputSlots.isEmpty() ? 1.0 : (double) extractCursor / outputSlots.size());
                case DONE -> 1.0;
            };
        }

        @Override
        public String errorMessage() {
            return error;
        }

        @Override
        public JsonObject resultJson() {
            JsonObject o = new JsonObject();
            o.addProperty("x", pos.getX());
            o.addProperty("y", pos.getY());
            o.addProperty("z", pos.getZ());
            o.addProperty("phase", phase.name());
            o.addProperty("beforeOutputCount", beforeOutputCount);
            o.addProperty("afterOutputCount", afterOutputCount);
            o.addProperty("delta", afterOutputCount - beforeOutputCount);
            o.addProperty("extractedCount", extractedCount);
            o.addProperty("ticks", ticks);
            return o;
        }

        @Override
        public void cancel() {
            if (isDone()) {
                return;
            }
            Minecraft mc = safeMinecraft();
            if (mc != null && mc.player != null && mc.gameMode != null) {
                returnCarriedToInventory(mc, mc.player.containerMenu);
                if (closeOnFinish && mc.player.containerMenu != mc.player.inventoryMenu) {
                    mc.player.closeContainer();
                }
            }
            status = Status.CANCELLED;
            error = "Cancelled";
        }

        @Override
        public void tick(Minecraft mc) {
            if (isDone()) {
                return;
            }
            if (mc == null || mc.player == null || mc.level == null || mc.gameMode == null) {
                fail(mc, "Minecraft player/level/gameMode unavailable");
                return;
            }
            if (++ticks > maxTicks) {
                fail(mc, "Machine run timed out after " + maxTicks + " ticks at phase " + phase
                        + " (before=" + beforeOutputCount + ", after=" + afterOutputCount + ")");
                return;
            }
            if (cooldown > 0) {
                cooldown--;
                return;
            }

            LocalPlayer player = mc.player;
            switch (phase) {
                case OPEN_MACHINE -> {
                    if (!tryInteractBlock(context, mc, player, pos)) {
                        fail(mc, "Failed to interact with machine at " + formatPos(pos));
                        return;
                    }
                    waitTicks = 0;
                    phase = Phase.WAIT_MENU;
                }
                case WAIT_MENU -> {
                    if (player.containerMenu != player.inventoryMenu) {
                        waitTicks = 0;
                        phase = Phase.SNAPSHOT_BEFORE;
                        return;
                    }
                    if (++waitTicks > OPEN_WAIT_TICKS) {
                        fail(mc, "Timed out waiting for machine container menu at " + formatPos(pos));
                    }
                }
                case SNAPSHOT_BEFORE -> {
                    AbstractContainerMenu menu = player.containerMenu;
                    int slotCount = menu.slots.size();
                    for (SlotInputSpec spec : inputSpecs) {
                        if (!isValidContainerSlot(spec.slotIndex(), slotCount)) {
                            fail(mc, "Input slot index out of bounds: " + spec.slotIndex() + " (size=" + slotCount + ")");
                            return;
                        }
                    }
                    for (int outIdx : outputSlots) {
                        if (!isValidContainerSlot(outIdx, slotCount)) {
                            fail(mc, "Output slot index out of bounds: " + outIdx + " (size=" + slotCount + ")");
                            return;
                        }
                    }
                    beforeOutputCount = sumOutputSlots(menu, outputSlots, expectedOutputItem);
                    afterOutputCount = beforeOutputCount;
                    inputCursor = 0;
                    phase = inputSpecs.isEmpty() ? Phase.WAIT_OUTPUT : Phase.LOAD_INPUTS;
                }
                case LOAD_INPUTS -> {
                    AbstractContainerMenu menu = player.containerMenu;
                    if (menu == player.inventoryMenu) {
                        fail(mc, "Machine menu closed unexpectedly while loading inputs");
                        return;
                    }
                    if (inputCursor >= inputSpecs.size()) {
                        returnCarriedToInventory(mc, menu);
                        phase = Phase.WAIT_OUTPUT;
                        return;
                    }
                    SlotInputSpec spec = inputSpecs.get(inputCursor);
                    ItemStack cur = menu.getSlot(spec.slotIndex()).getItem();
                    if (!cur.isEmpty() && !itemId(cur).equals(spec.itemId())) {
                        fail(mc, "Machine slot " + spec.slotIndex() + " already occupied by " + itemId(cur));
                        return;
                    }
                    boolean done = stepPlaceItemsIntoSlot(mc, menu, spec.slotIndex(), spec.itemId(), spec.count());
                    if (!done) {
                        int avail = countMenuPlayerItem(menu, player.getInventory(), spec.itemId())
                                + (itemId(menu.getCarried()).equals(spec.itemId()) ? menu.getCarried().getCount() : 0)
                                + cur.getCount();
                        if (avail < spec.count()) {
                            fail(mc, "Missing machine input " + spec.itemId() + " (need " + spec.count() + ", have " + avail + ")");
                            return;
                        }
                        cooldown = CLICK_COOLDOWN_TICKS;
                        return;
                    }
                    returnCarriedToInventory(mc, menu);
                    inputCursor++;
                    cooldown = CLICK_COOLDOWN_TICKS;
                }
                case WAIT_OUTPUT -> {
                    AbstractContainerMenu menu = player.containerMenu;
                    if (menu == player.inventoryMenu) {
                        fail(mc, "Machine menu closed unexpectedly while waiting for output");
                        return;
                    }
                    afterOutputCount = sumOutputSlots(menu, outputSlots, expectedOutputItem);
                    if (afterOutputCount - beforeOutputCount >= expectedMinDelta) {
                        extractCursor = 0;
                        phase = Phase.EXTRACT_OUTPUTS;
                    }
                }
                case EXTRACT_OUTPUTS -> {
                    AbstractContainerMenu menu = player.containerMenu;
                    if (menu == player.inventoryMenu) {
                        fail(mc, "Machine menu closed unexpectedly while extracting outputs");
                        return;
                    }
                    if (!returnCarriedToInventory(mc, menu)) {
                        fail(mc, "Cannot clear cursor before extracting output");
                        return;
                    }
                    if (pendingExtractSlot >= 0) {
                        int cur = pendingExtractSlot < menu.slots.size()
                                ? menu.getSlot(pendingExtractSlot).getItem().getCount()
                                : 0;
                        int moved = Math.max(0, pendingExtractBefore - cur);
                        if (moved > 0) {
                            extractedCount += moved;
                            pendingExtractSlot = -1;
                            pendingExtractBefore = 0;
                            extractRetries = 0;
                        } else if (++extractRetries > 5) {
                            fail(mc, "Failed to extract output from machine slot " + pendingExtractSlot + " (inventory full?)");
                            return;
                        } else {
                            cooldown = RESULT_COLLECT_SYNC_TICKS;
                            return;
                        }
                    }
                    if (extractCursor >= outputSlots.size()) {
                        phase = Phase.DONE;
                        return;
                    }
                    int outIdx = outputSlots.get(extractCursor);
                    ItemStack outStack = menu.getSlot(outIdx).getItem();
                    if (!outStack.isEmpty()
                            && (expectedOutputItem.isEmpty() || itemId(outStack).equals(expectedOutputItem))) {
                        pendingExtractSlot = outIdx;
                        pendingExtractBefore = outStack.getCount();
                        mc.gameMode.handleContainerInput(menu.containerId, outIdx, 0, ContainerInput.QUICK_MOVE, player);
                        extractCursor++;
                        cooldown = RESULT_COLLECT_SYNC_TICKS;
                        return;
                    }
                    extractCursor++;
                }
                case DONE -> {
                    returnCarriedToInventory(mc, player.containerMenu);
                    if (closeOnFinish && player.containerMenu != player.inventoryMenu) {
                        player.closeContainer();
                    }
                    status = Status.SUCCEEDED;
                }
            }
        }

        private void fail(Minecraft mc, String reason) {
            if (mc != null && mc.player != null && mc.gameMode != null) {
                returnCarriedToInventory(mc, mc.player.containerMenu);
                if (closeOnFinish && mc.player.containerMenu != mc.player.inventoryMenu) {
                    mc.player.closeContainer();
                }
            }
            status = Status.FAILED;
            error = reason;
        }

        private static int sumOutputSlots(AbstractContainerMenu menu, List<Integer> slots, String itemFilter) {
            int sum = 0;
            for (int idx : slots) {
                if (idx >= 0 && idx < menu.slots.size()) {
                    ItemStack st = menu.getSlot(idx).getItem();
                    if (!st.isEmpty() && (itemFilter.isEmpty() || itemId(st).equals(itemFilter))) {
                        sum += st.getCount();
                    }
                }
            }
            return sum;
        }
    }

    // -------------------------------------------------------------------------
    // Live MC 26.4 container & world helpers
    // -------------------------------------------------------------------------

    /**
     * Advances placement of {@code targetCount} units of {@code neededItem} into {@code targetSlot}
     * by one click step. Returns {@code true} once the target slot holds at least {@code targetCount}.
     */
    private static boolean stepPlaceItemsIntoSlot(
            Minecraft mc,
            AbstractContainerMenu menu,
            int targetSlot,
            String neededItem,
            int targetCount) {
        if (targetSlot < 0 || targetSlot >= menu.slots.size()) {
            return false;
        }
        LocalPlayer player = mc.player;
        ItemStack target = menu.getSlot(targetSlot).getItem();
        if (!target.isEmpty() && !matchesIngredientToken(neededItem, itemId(target))) {
            mc.gameMode.handleContainerInput(menu.containerId, targetSlot, 0, ContainerInput.QUICK_MOVE, player);
            return false;
        }
        int current = target.getCount();
        int remaining = targetCount - current;
        if (remaining <= 0) {
            return true;
        }

        ItemStack carried = menu.getCarried();
        if (carried.isEmpty()) {
            int srcSlot = findMenuPlayerSlot(menu, player.getInventory(), neededItem, player);
            if (srcSlot < 0) {
                return false;
            }
            mc.gameMode.handleContainerInput(menu.containerId, srcSlot, 0, ContainerInput.PICKUP, player);
            return false;
        }

        if (!matchesIngredientToken(neededItem, itemId(carried))) {
            returnCarriedToInventory(mc, menu);
            return false;
        }

        if (carried.getCount() <= remaining) {
            // Left-click deposits entire carried stack.
            mc.gameMode.handleContainerInput(menu.containerId, targetSlot, 0, ContainerInput.PICKUP, player);
            return current + carried.getCount() >= targetCount;
        }
        // Right-click deposits exactly 1 item at a time so surplus stays on cursor safely.
        mc.gameMode.handleContainerInput(menu.containerId, targetSlot, 1, ContainerInput.PICKUP, player);
        return current + 1 >= targetCount;
    }

    private static void performExactSingleCraftTake(
            Minecraft mc,
            AbstractContainerMenu menu,
            LocalPlayer player) {
        int emptyHotbar = findEmptyHotbarSlot(player.getInventory());
        if (isValidHotbarIndex(emptyHotbar)) {
            mc.gameMode.handleContainerInput(menu.containerId, 0, emptyHotbar, ContainerInput.SWAP, player);
            return;
        }
        mc.gameMode.handleContainerInput(menu.containerId, 0, 0, ContainerInput.PICKUP, player);
        returnCarriedToInventory(mc, menu);
    }

    private static boolean tryDirectSwapIntoGridSlot(
            Minecraft mc,
            AbstractContainerMenu menu,
            LocalPlayer player,
            int targetSlot,
            String neededItem) {
        if (targetSlot < 0 || targetSlot >= menu.slots.size()) {
            return false;
        }
        if (!menu.getCarried().isEmpty() && !returnCarriedToInventory(mc, menu)) {
            return false;
        }
        Inventory inv = player.getInventory();
        int srcMenuSlot = findMenuPlayerSlot(menu, inv, neededItem, player);
        if (srcMenuSlot < 0) {
            return false;
        }
        int cs = menu.getSlot(srcMenuSlot).getContainerSlot();
        int hotbarIdx;
        if (isValidHotbarIndex(cs)) {
            hotbarIdx = cs;
        } else {
            hotbarIdx = chooseEmptyOrReserveHotbarSlot(inv);
            mc.gameMode.handleContainerInput(menu.containerId, srcMenuSlot, hotbarIdx, ContainerInput.SWAP, player);
            if (!matchesIngredientToken(neededItem, itemId(inv.getItem(hotbarIdx)))) {
                return false;
            }
        }
        mc.gameMode.handleContainerInput(menu.containerId, targetSlot, hotbarIdx, ContainerInput.SWAP, player);
        return !menu.getSlot(targetSlot).getItem().isEmpty()
                && matchesIngredientToken(neededItem, itemId(menu.getSlot(targetSlot).getItem()));
    }

    private static int findMissingOrRevertedGridSlot(
            AbstractContainerMenu menu,
            Map<Integer, String> targetGridMap,
            int expectedCount) {
        for (Map.Entry<Integer, String> e : targetGridMap.entrySet()) {
            int s = e.getKey();
            if (s < 0 || s >= menu.slots.size()) {
                return s;
            }
            ItemStack st = menu.getSlot(s).getItem();
            if (st.isEmpty() || st.getCount() < expectedCount
                    || !matchesIngredientToken(e.getValue(), itemId(st))) {
                return s;
            }
        }
        return -1;
    }

    private static int findEmptyHotbarSlot(Inventory inv) {
        for (int i = 0; i < Inventory.SELECTION_SIZE; i++) {
            if (inv.getItem(i).isEmpty()) {
                return i;
            }
        }
        return -1;
    }

    private static boolean returnCarriedToInventory(Minecraft mc, AbstractContainerMenu menu) {
        if (menu == null || mc.player == null || mc.gameMode == null) {
            return true;
        }
        ItemStack carried = menu.getCarried();
        if (carried.isEmpty()) {
            return true;
        }
        String carriedId = itemId(carried);
        Inventory inv = mc.player.getInventory();

        // Prefer merging into an existing matching non-full player slot first.
        for (Slot slot : menu.slots) {
            if (!isPlayerBackpackSlot(slot, inv) || !slot.mayPlace(carried)) {
                continue;
            }
            ItemStack st = slot.getItem();
            if (!st.isEmpty() && !isAgeLocked(mc.player, st)
                    && itemId(st).equals(carriedId) && st.getCount() < st.getMaxStackSize()) {
                int before = menu.getCarried().getCount();
                mc.gameMode.handleContainerInput(menu.containerId, slot.index, 0, ContainerInput.PICKUP, mc.player);
                if (menu.getCarried().isEmpty()) {
                    return true;
                }
                if (menu.getCarried().getCount() >= before) {
                    break; // Prevent spinning on a rejected/frozen slot.
                }
            }
        }
        // Otherwise place into first empty unlocked player inventory slot.
        for (Slot slot : menu.slots) {
            if (!isPlayerBackpackSlot(slot, inv) || !slot.mayPlace(menu.getCarried())) {
                continue;
            }
            if (!slot.hasItem()) {
                mc.gameMode.handleContainerInput(menu.containerId, slot.index, 0, ContainerInput.PICKUP, mc.player);
                return menu.getCarried().isEmpty();
            }
        }
        return false;
    }

    private static boolean isPlayerBackpackSlot(Slot slot, Inventory inv) {
        if (slot == null || slot.container != inv) {
            return false;
        }
        int cs = slot.getContainerSlot();
        return cs >= 0 && cs < Inventory.INVENTORY_SIZE;
    }

    private static int findMenuPlayerSlot(AbstractContainerMenu menu, Inventory inv, String neededItem) {
        return findMenuPlayerSlot(menu, inv, neededItem, null);
    }

    private static int findMenuPlayerSlot(AbstractContainerMenu menu, Inventory inv, String neededItem, Player player) {
        for (Slot slot : menu.slots) {
            if (!isPlayerBackpackSlot(slot, inv)) {
                continue;
            }
            ItemStack st = slot.getItem();
            if (!st.isEmpty() && matchesIngredientToken(neededItem, itemId(st))
                    && (player == null || !isAgeLocked(player, st))) {
                return slot.index;
            }
        }
        return -1;
    }

    private static int countMenuPlayerItem(AbstractContainerMenu menu, Inventory inv, String neededItem) {
        return countMenuPlayerItem(menu, inv, neededItem, null);
    }

    private static int countMenuPlayerItem(AbstractContainerMenu menu, Inventory inv, String neededItem, Player player) {
        int sum = 0;
        for (Slot slot : menu.slots) {
            if (!isPlayerBackpackSlot(slot, inv)) {
                continue;
            }
            ItemStack st = slot.getItem();
            if (!st.isEmpty() && matchesIngredientToken(neededItem, itemId(st))
                    && (player == null || !isAgeLocked(player, st))) {
                sum += st.getCount();
            }
        }
        return sum;
    }

    private static boolean hasOnlyAgeLockedMatches(AbstractContainerMenu menu, Player player, String neededItem) {
        boolean sawLocked = false;
        Inventory inv = player.getInventory();
        for (Slot slot : menu.slots) {
            if (!isPlayerBackpackSlot(slot, inv)) {
                continue;
            }
            ItemStack st = slot.getItem();
            if (!st.isEmpty() && matchesIngredientToken(neededItem, itemId(st))) {
                if (!isAgeLocked(player, st)) {
                    return false;
                }
                sawLocked = true;
            }
        }
        return sawLocked;
    }

    private static boolean isAgeLocked(Player player, ItemStack stack) {
        if (player == null || stack == null || stack.isEmpty()) {
            return false;
        }
        if (!ageLockProbed) {
            ageLockProbed = true;
            try {
                Class<?> cls = Class.forName("com.oalgocraft.core.rules.AgeLock");
                ageLockIsLockedMethod = cls.getMethod("isLocked", Player.class, ItemStack.class);
            } catch (Throwable ignored) {
                ageLockIsLockedMethod = null;
            }
        }
        java.lang.reflect.Method m = ageLockIsLockedMethod;
        if (m == null) {
            return false;
        }
        try {
            Object res = m.invoke(null, player, stack);
            return Boolean.TRUE.equals(res);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static String buildContainerDiag(
            Minecraft mc,
            AbstractContainerMenu menu,
            LocalPlayer player,
            int targetSlot,
            String neededItem,
            int currentBatch,
            int pickupAttempts,
            boolean swapFallbackTried) {
        StringBuilder sb = new StringBuilder();
        sb.append("cid=").append(menu != null ? menu.containerId : -1);
        sb.append(",sid=").append(menu != null ? menu.getStateId() : -1);
        sb.append(",menu=").append(menu != null ? menu.getClass().getSimpleName() : "null");
        String scr = (mc != null && mc.gui != null && mc.gui.screen() != null)
                ? mc.gui.screen().getClass().getSimpleName() : "none";
        sb.append(",screen=").append(scr);
        sb.append(",creative=").append(player != null && player.isCreative());
        ItemStack carried = menu != null ? menu.getCarried() : ItemStack.EMPTY;
        sb.append(",carried=").append(carried.isEmpty() ? "empty" : itemId(carried) + "x" + carried.getCount());
        if (menu != null && targetSlot >= 0 && targetSlot < menu.slots.size()) {
            ItemStack ts = menu.getSlot(targetSlot).getItem();
            sb.append(",slot").append(targetSlot).append("=")
                    .append(ts.isEmpty() ? "empty" : itemId(ts) + "x" + ts.getCount());
        }
        if (neededItem != null && !neededItem.isEmpty() && menu != null && player != null) {
            int src = findMenuPlayerSlot(menu, player.getInventory(), neededItem, player);
            int cnt = countMenuPlayerItem(menu, player.getInventory(), neededItem, player);
            sb.append(",need=").append(neededItem).append("x").append(currentBatch);
            sb.append(",src=").append(src).append(",inv=").append(cnt);
        }
        if (menu instanceof InventoryMenu || menu instanceof CraftingMenu) {
            int gridCount = menu instanceof InventoryMenu ? 4 : 9;
            StringBuilder g = new StringBuilder();
            for (int s = 1; s <= gridCount && s < menu.slots.size(); s++) {
                ItemStack gs = menu.getSlot(s).getItem();
                if (!gs.isEmpty()) {
                    if (g.length() > 0) {
                        g.append(';');
                    }
                    g.append(s).append(':').append(itemId(gs)).append('x').append(gs.getCount());
                }
            }
            sb.append(",grid=[").append(g).append(']');
        }
        sb.append(",pickups=").append(pickupAttempts);
        sb.append(",swapTried=").append(swapFallbackTried);
        return sb.toString();
    }

    private static String findBestFuelInMenu(AbstractContainerMenu menu, Inventory inv) {
        for (String preferred : DEFAULT_FUEL_ORDER) {
            if (findMenuPlayerSlot(menu, inv, preferred) >= 0) {
                return preferred;
            }
        }
        for (Slot slot : menu.slots) {
            if (!isPlayerBackpackSlot(slot, inv)) {
                continue;
            }
            ItemStack st = slot.getItem();
            if (!st.isEmpty()) {
                String id = itemId(st);
                if (isFuelItem(id)) {
                    return id;
                }
            }
        }
        return "";
    }

    private static int findPlayerInventorySlot(Inventory inv, String neededItem) {
        for (int i = 0; i < Inventory.INVENTORY_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && itemId(st).equals(neededItem)) {
                return i;
            }
        }
        return -1;
    }

    private static int countInventoryItems(Inventory inv, String neededItem) {
        return countInventoryItems(inv, neededItem, null);
    }

    private static int countInventoryItems(Inventory inv, String neededItem, Player player) {
        int total = 0;
        for (int i = 0; i < Inventory.INVENTORY_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && matchesIngredientToken(neededItem, itemId(st))
                    && (player == null || !isAgeLocked(player, st))) {
                total += st.getCount();
            }
        }
        return total;
    }

    private static BlockPos findNearestBlock(
            Level level,
            Vec3 eyePos,
            Set<String> targetIds,
            int radius,
            double maxReach) {
        BlockPos center = BlockPos.containing(eyePos);
        List<BlockPos> matches = new ArrayList<>();
        double maxReachSq = maxReach * maxReach;
        for (int dx = -radius; dx <= radius; dx++) {
            for (int dy = -radius; dy <= radius; dy++) {
                for (int dz = -radius; dz <= radius; dz++) {
                    BlockPos p = center.offset(dx, dy, dz);
                    if (eyePos.distanceToSqr(Vec3.atCenterOf(p)) > maxReachSq) {
                        continue;
                    }
                    if (targetIds.contains(blockIdAt(level, p))) {
                        matches.add(p);
                    }
                }
            }
        }
        matches.sort(Comparator.comparingDouble(p -> eyePos.distanceToSqr(Vec3.atCenterOf(p))));
        return matches.isEmpty() ? null : matches.get(0);
    }

    private static BlockPos findPlaceableSpot(Level level, LocalPlayer player) {
        BlockPos feet = player.blockPosition();
        Vec3 eye = player.getEyePosition();
        double px = player.getX();
        double pz = player.getZ();
        List<BlockPos> candidates = new ArrayList<>();
        for (int dx = -2; dx <= 2; dx++) {
            for (int dz = -2; dz <= 2; dz++) {
                if (dx == 0 && dz == 0) {
                    continue;
                }
                for (int dy = -1; dy <= 1; dy++) {
                    BlockPos pos = feet.offset(dx, dy, dz);
                    if (eye.distanceToSqr(Vec3.atCenterOf(pos)) > MAX_INTERACT_REACH * MAX_INTERACT_REACH) {
                        continue;
                    }
                    // Avoid placing inside the player's bounding column.
                    if (Math.abs(px - (pos.getX() + 0.5)) < 0.85 && Math.abs(pz - (pos.getZ() + 0.5)) < 0.85) {
                        continue;
                    }
                    BlockState target = level.getBlockState(pos);
                    BlockState below = level.getBlockState(pos.below());
                    if ((target.isAir() || target.canBeReplaced()) && below.isSolid()) {
                        candidates.add(pos);
                    }
                }
            }
        }
        candidates.sort(Comparator.comparingDouble(p -> eye.distanceToSqr(Vec3.atCenterOf(p))));
        return candidates.isEmpty() ? null : candidates.get(0);
    }

    private static boolean tryInteractBlock(MindContext ctx, Minecraft mc, LocalPlayer player, BlockPos pos) {
        Optional<RpcHandler> rpcOpt = ctx.getRpc("block.interact");
        if (rpcOpt.isPresent()) {
            try {
                JsonObject req = new JsonObject();
                req.addProperty("x", pos.getX());
                req.addProperty("y", pos.getY());
                req.addProperty("z", pos.getZ());
                req.addProperty("waitTicks", 10);
                JsonObject res = rpcOpt.get().handle(req);
                if (res != null && JsonUtil.getBool(res, "ok", false)) {
                    return true;
                }
            } catch (Throwable ignored) {
                // Fall back to direct MC 26.4 useItemOn below.
            }
        }
        Vec3 hitVec = Vec3.atCenterOf(pos);
        aimToward(player, hitVec);
        Direction face = chooseFacingTowardPlayer(player.getEyePosition(), pos);
        BlockHitResult bhr = new BlockHitResult(hitVec, face, pos, false);
        InteractionResult result = mc.gameMode.useItemOn(player, InteractionHand.MAIN_HAND, bhr);
        return result != null && result.consumesAction();
    }

    private static boolean tryPlaceBlock(
            MindContext ctx,
            Minecraft mc,
            LocalPlayer player,
            String blockItemId,
            BlockPos targetPos,
            BlockPos supportPos) {
        Optional<RpcHandler> rpcOpt = ctx.getRpc("block.place");
        if (rpcOpt.isPresent()) {
            try {
                JsonObject req = new JsonObject();
                req.addProperty("x", targetPos.getX());
                req.addProperty("y", targetPos.getY());
                req.addProperty("z", targetPos.getZ());
                req.addProperty("item", blockItemId);
                req.addProperty("sneak", true);
                JsonObject res = rpcOpt.get().handle(req);
                if (res != null && JsonUtil.getBool(res, "ok", false)) {
                    return true;
                }
            } catch (Throwable ignored) {
                // Fall back to direct placement below.
            }
        }

        Inventory inv = player.getInventory();
        int slot = findPlayerInventorySlot(inv, blockItemId);
        if (slot < 0) {
            return false;
        }
        if (slot < Inventory.SELECTION_SIZE) {
            inv.setSelectedSlot(slot);
        } else {
            int targetHotbar = chooseEmptyOrReserveHotbarSlot(inv);
            mc.gameMode.handleContainerInput(player.inventoryMenu.containerId, slot, targetHotbar,
                    ContainerInput.SWAP, player);
            inv.setSelectedSlot(targetHotbar);
            if (!itemId(inv.getItem(targetHotbar)).equals(blockItemId)) {
                return false;
            }
        }

        Vec3 hitVec = Vec3.atCenterOf(supportPos).add(0.0, 0.5, 0.0);
        aimToward(player, hitVec);
        BlockHitResult bhr = new BlockHitResult(hitVec, Direction.UP, supportPos, false);
        InteractionResult res = mc.gameMode.useItemOn(player, InteractionHand.MAIN_HAND, bhr);
        return res != null && res.consumesAction();
    }

    private static int chooseEmptyOrReserveHotbarSlot(Inventory inv) {
        int current = inv.getSelectedSlot();
        if (current >= 0 && current < Inventory.SELECTION_SIZE && inv.getItem(current).isEmpty()) {
            return current;
        }
        for (int i = 0; i < Inventory.SELECTION_SIZE; i++) {
            if (inv.getItem(i).isEmpty()) {
                return i;
            }
        }
        return Inventory.SELECTION_SIZE - 1;
    }

    private static Direction chooseFacingTowardPlayer(Vec3 eye, BlockPos pos) {
        double dx = eye.x - (pos.getX() + 0.5);
        double dy = eye.y - (pos.getY() + 0.5);
        double dz = eye.z - (pos.getZ() + 0.5);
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

    private static void aimToward(LocalPlayer player, Vec3 target) {
        Vec3 eye = player.getEyePosition();
        double dx = target.x - eye.x;
        double dy = target.y - eye.y;
        double dz = target.z - eye.z;
        double horiz = Math.sqrt(dx * dx + dz * dz);
        float yaw = (float) (Math.toDegrees(Math.atan2(dz, dx)) - 90.0);
        float pitch = (float) (-Math.toDegrees(Math.atan2(dy, Math.max(1e-6, horiz))));
        player.setYRot(yaw);
        player.setXRot(Math.max(-90.0f, Math.min(90.0f, pitch)));
    }

    private static String itemId(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key == null ? "" : key.toString();
    }

    private static String blockIdAt(Level level, BlockPos pos) {
        BlockState state = level.getBlockState(pos);
        Identifier key = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        return key == null ? "" : key.toString();
    }

    private static Minecraft safeMinecraft() {
        try {
            return Minecraft.getInstance();
        } catch (Throwable ignored) {
            return null;
        }
    }

    // -------------------------------------------------------------------------
    // Parameter & inventory snapshot helpers
    // -------------------------------------------------------------------------

    private Map<String, Integer> resolveInventoryParam(JsonObject params) {
        if (params != null && params.has("inventory") && params.get("inventory").isJsonObject()) {
            Map<String, Integer> map = new LinkedHashMap<>();
            for (Map.Entry<String, JsonElement> e : params.getAsJsonObject("inventory").entrySet()) {
                if (e.getValue() != null && e.getValue().isJsonPrimitive()) {
                    map.put(e.getKey(), e.getValue().getAsInt());
                }
            }
            return normalizeInventory(map);
        }
        return snapshotLiveInventory();
    }

    private Map<String, Integer> snapshotLiveInventory() {
        Optional<MindMainThreadExecutor> execOpt = context.findService(MindMainThreadExecutor.class);
        if (execOpt.isPresent()) {
            try {
                return execOpt.get().call(CraftingEngine::readPlayerInventoryCounts, 2000L);
            } catch (Throwable ignored) {
                return Map.of();
            }
        }
        try {
            return readPlayerInventoryCounts();
        } catch (Throwable ignored) {
            return Map.of();
        }
    }

    private static Map<String, Integer> readPlayerInventoryCounts() {
        Minecraft mc = safeMinecraft();
        if (mc == null || mc.player == null) {
            return Map.of();
        }
        Inventory inv = mc.player.getInventory();
        Map<String, Integer> counts = new LinkedHashMap<>();
        for (int i = 0; i < Inventory.INVENTORY_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty()) {
                String id = itemId(st);
                if (!id.isEmpty()) {
                    counts.merge(id, st.getCount(), Integer::sum);
                }
            }
        }
        return counts;
    }

    private List<Recipe> resolveRecipesParam(JsonObject params, boolean useDefaults) {
        List<Recipe> out = new ArrayList<>();
        if (params != null && params.has("recipes") && params.get("recipes").isJsonArray()) {
            for (JsonElement el : params.getAsJsonArray("recipes")) {
                if (el.isJsonObject()) {
                    out.add(Recipe.fromJson(el.getAsJsonObject()));
                }
            }
        }
        if (useDefaults) {
            out.addAll(defaultVanillaRecipes());
        }
        return out;
    }

    private static BlockPos readOptionalBlockPos(JsonObject params) {
        if (params == null || !params.has("x") || !params.has("y") || !params.has("z")) {
            return null;
        }
        return new BlockPos(
                JsonUtil.getInt(params, "x", 0),
                JsonUtil.getInt(params, "y", 0),
                JsonUtil.getInt(params, "z", 0));
    }

    private static List<SlotInputSpec> parseSlotInputs(JsonObject params) {
        List<SlotInputSpec> specs = new ArrayList<>();
        if (params != null && params.has("inputSlots") && params.get("inputSlots").isJsonArray()) {
            for (JsonElement el : params.getAsJsonArray("inputSlots")) {
                if (el.isJsonObject()) {
                    JsonObject so = el.getAsJsonObject();
                    int slot = JsonUtil.getInt(so, "slot", -1);
                    String item = JsonUtil.getString(so, "item", "");
                    int count = JsonUtil.getInt(so, "count", 1);
                    if (slot >= 0 && !item.isBlank() && count > 0) {
                        specs.add(new SlotInputSpec(slot, item, count));
                    }
                }
            }
        } else if (params != null && params.has("inputSlot") && params.has("inputItem")) {
            int slot = JsonUtil.getInt(params, "inputSlot", -1);
            String item = JsonUtil.getString(params, "inputItem", "");
            int count = JsonUtil.getInt(params, "inputCount", 1);
            if (slot >= 0 && !item.isBlank() && count > 0) {
                specs.add(new SlotInputSpec(slot, item, count));
            }
        }
        return specs;
    }

    private static List<Integer> parseOutputSlots(JsonObject params) {
        List<Integer> slots = new ArrayList<>();
        if (params != null && params.has("outputSlots") && params.get("outputSlots").isJsonArray()) {
            for (JsonElement el : params.getAsJsonArray("outputSlots")) {
                if (el.isJsonPrimitive()) {
                    slots.add(el.getAsInt());
                }
            }
        } else if (params != null && params.has("outputSlot")) {
            slots.add(JsonUtil.getInt(params, "outputSlot", -1));
        }
        slots.removeIf(i -> i == null || i < 0);
        return slots;
    }

    private static Map<String, Integer> normalizeInventory(Map<String, Integer> raw) {
        Map<String, Integer> out = new LinkedHashMap<>();
        if (raw == null) {
            return out;
        }
        for (Map.Entry<String, Integer> e : raw.entrySet()) {
            String k = normalizeOptionalItemId(e.getKey());
            int v = e.getValue() == null ? 0 : e.getValue();
            if (!k.isEmpty() && v > 0) {
                out.merge(k, v, Integer::sum);
            }
        }
        return out;
    }

    private static String normalizeStation(
            String station,
            int gridWidth,
            int gridHeight,
            int gridLen,
            Map<String, Integer> ingredients) {
        if (station != null && !station.isBlank()) {
            String s = station.trim().toLowerCase(Locale.ROOT);
            if (s.startsWith("minecraft:")) {
                s = s.substring("minecraft:".length());
            }
            return s;
        }
        int total = totalIngredientCount(ingredients);
        if (gridWidth > 2 || gridHeight > 2 || gridLen > 4 || total > 4) {
            return STATION_CRAFTING_TABLE;
        }
        return STATION_INVENTORY_2X2;
    }

    private static boolean isFurnaceStation(String station) {
        if (station == null) {
            return false;
        }
        String s = station.toLowerCase(Locale.ROOT);
        if (s.startsWith("minecraft:")) {
            s = s.substring("minecraft:".length());
        }
        return STATION_FURNACE.equals(s) || STATION_SMOKER.equals(s) || STATION_BLAST_FURNACE.equals(s);
    }

    private static int totalIngredientCount(Map<String, Integer> map) {
        if (map == null) {
            return 0;
        }
        int sum = 0;
        for (Integer v : map.values()) {
            if (v != null && v > 0) {
                sum += v;
            }
        }
        return sum;
    }

    private static int sumValues(Map<String, Integer> map) {
        int sum = 0;
        for (int v : map.values()) {
            if (v > 0) {
                long next = (long) sum + v;
                sum = (int) Math.min(next, Integer.MAX_VALUE);
            }
        }
        return sum;
    }

    private static int safeCeilDiv(int numerator, int denominator) {
        if (numerator <= 0) {
            return 0;
        }
        int d = Math.max(1, denominator);
        return (int) (((long) numerator + d - 1) / d);
    }

    private static String stripNamespace(String id) {
        if (id == null) {
            return "";
        }
        int idx = id.indexOf(':');
        return idx >= 0 ? id.substring(idx + 1) : id;
    }

    private static String formatPos(BlockPos pos) {
        return pos == null ? "null" : "(" + pos.getX() + "," + pos.getY() + "," + pos.getZ() + ")";
    }
}
