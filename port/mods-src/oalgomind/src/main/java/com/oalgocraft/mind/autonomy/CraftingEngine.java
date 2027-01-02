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
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.BitSet;
import java.util.Collections;
import java.util.Comparator;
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
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.inventory.CraftingScreen;
import net.minecraft.client.gui.screens.inventory.InventoryScreen;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.util.context.ContextMap;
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
import net.minecraft.world.inventory.SmithingMenu;
import net.minecraft.world.inventory.StonecutterMenu;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.SelectableRecipe;
import net.minecraft.world.item.crafting.StonecutterRecipe;
import net.minecraft.world.item.crafting.display.SlotDisplayContext;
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
    public static final String STATION_STONECUTTER = "stonecutter";
    public static final String STATION_SMITHING_TABLE = "smithing_table";

    // Create modded stations
    public static final String STATION_CREATE_PRESS = "create:mechanical_press";
    public static final String STATION_CREATE_MIXER = "create:mechanical_mixer";
    public static final String STATION_CREATE_SAW = "create:mechanical_saw";
    public static final String STATION_CREATE_MILLSTONE = "create:millstone";
    public static final String STATION_CREATE_CRUSHING_WHEEL = "create:crushing_wheel";
    public static final String STATION_CREATE_CRAFTER = "create:mechanical_crafter";
    public static final String STATION_CREATE_DEPLOYER = "create:deployer";
    public static final String STATION_CREATE_SPOUT = "create:spout";
    public static final String STATION_CREATE_FAN = "create:encased_fan";

    // Mekanism modded stations
    public static final String STATION_MEK_METALLURGIC_INFUSER = "mekanism:metallurgic_infuser";
    public static final String STATION_MEK_ENRICHMENT_CHAMBER = "mekanism:enrichment_chamber";
    public static final String STATION_MEK_CRUSHER = "mekanism:crusher";
    public static final String STATION_MEK_ENERGIZED_SMELTER = "mekanism:energized_smelter";
    public static final String STATION_MEK_OSMIUM_COMPRESSOR = "mekanism:osmium_compressor";
    public static final String STATION_MEK_COMBINER = "mekanism:combiner";
    public static final String STATION_MEK_PURIFICATION_CHAMBER = "mekanism:purification_chamber";
    public static final String STATION_MEK_CHEMICAL_INJECTION = "mekanism:chemical_injection_chamber";
    public static final String STATION_MEK_PRECISION_SAWMILL = "mekanism:precision_sawmill";

    // Applied Energistics 2 modded stations
    public static final String STATION_AE2_INSCRIBER = "ae2:inscriber";
    public static final String STATION_AE2_CHARGER = "ae2:charger";
    public static final String STATION_AE2_CRAFTING_TERMINAL = "ae2:crafting_terminal";
    public static final String STATION_AE2_MOLECULAR_ASSEMBLER = "ae2:molecular_assembler";

    public static final int DEFAULT_MAX_PLAN_DEPTH = 16;
    public static final long DEFAULT_INVENTORY_LOCK_TTL_TICKS = 40L;
    private static final int MAX_DAG_MEMO_ENTRIES = 4096;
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
    private static final int[] EMPTY_INT_ARRAY = new int[0];

    // Soft-reflection handle for optional OalgoCraft AgeLock check (fails open outside pack / in JUnit)
    private static volatile boolean ageLockProbed;
    private static volatile java.lang.reflect.Method ageLockIsLockedMethod;

    private static final Map<String, Set<String>> VANILLA_TAG_MEMBERS = Map.ofEntries(
            Map.entry("#minecraft:oak_logs", Set.of(
                    "minecraft:oak_log", "minecraft:stripped_oak_log",
                    "minecraft:oak_wood", "minecraft:stripped_oak_wood")),
            Map.entry("#minecraft:spruce_logs", Set.of(
                    "minecraft:spruce_log", "minecraft:stripped_spruce_log",
                    "minecraft:spruce_wood", "minecraft:stripped_spruce_wood")),
            Map.entry("#minecraft:birch_logs", Set.of(
                    "minecraft:birch_log", "minecraft:stripped_birch_log",
                    "minecraft:birch_wood", "minecraft:stripped_birch_wood")),
            Map.entry("#minecraft:jungle_logs", Set.of(
                    "minecraft:jungle_log", "minecraft:stripped_jungle_log",
                    "minecraft:jungle_wood", "minecraft:stripped_jungle_wood")),
            Map.entry("#minecraft:acacia_logs", Set.of(
                    "minecraft:acacia_log", "minecraft:stripped_acacia_log",
                    "minecraft:acacia_wood", "minecraft:stripped_acacia_wood")),
            Map.entry("#minecraft:dark_oak_logs", Set.of(
                    "minecraft:dark_oak_log", "minecraft:stripped_dark_oak_log",
                    "minecraft:dark_oak_wood", "minecraft:stripped_dark_oak_wood")),
            Map.entry("#minecraft:mangrove_logs", Set.of(
                    "minecraft:mangrove_log", "minecraft:stripped_mangrove_log",
                    "minecraft:mangrove_wood", "minecraft:stripped_mangrove_wood")),
            Map.entry("#minecraft:cherry_logs", Set.of(
                    "minecraft:cherry_log", "minecraft:stripped_cherry_log",
                    "minecraft:cherry_wood", "minecraft:stripped_cherry_wood")),
            Map.entry("#minecraft:pale_oak_logs", Set.of(
                    "minecraft:pale_oak_log", "minecraft:stripped_pale_oak_log",
                    "minecraft:pale_oak_wood", "minecraft:stripped_pale_oak_wood")),
            Map.entry("#minecraft:logs", Set.of(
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
                    "minecraft:warped_stem", "minecraft:stripped_warped_stem", "minecraft:warped_hyphae", "minecraft:stripped_warped_hyphae")),
            Map.entry("#minecraft:planks", Set.of(
                    "minecraft:oak_planks", "minecraft:spruce_planks", "minecraft:birch_planks",
                    "minecraft:jungle_planks", "minecraft:acacia_planks", "minecraft:dark_oak_planks",
                    "minecraft:mangrove_planks", "minecraft:cherry_planks", "minecraft:pale_oak_planks",
                    "minecraft:bamboo_planks", "minecraft:crimson_planks", "minecraft:warped_planks")),
            Map.entry("#minecraft:coals", Set.of("minecraft:coal", "minecraft:charcoal")),
            Map.entry("#minecraft:stone_tool_materials", Set.of(
                    "minecraft:cobblestone", "minecraft:cobbled_deepslate", "minecraft:blackstone")),
            Map.entry("#minecraft:stone_crafting_materials", Set.of(
                    "minecraft:cobblestone", "minecraft:cobbled_deepslate", "minecraft:blackstone")),
            Map.entry("#minecraft:wool", Set.of(
                    "minecraft:white_wool", "minecraft:orange_wool", "minecraft:magenta_wool",
                    "minecraft:light_blue_wool", "minecraft:yellow_wool", "minecraft:lime_wool",
                    "minecraft:pink_wool", "minecraft:gray_wool", "minecraft:light_gray_wool",
                    "minecraft:cyan_wool", "minecraft:purple_wool", "minecraft:blue_wool",
                    "minecraft:brown_wool", "minecraft:green_wool", "minecraft:red_wool", "minecraft:black_wool"))
    );

    private static final AtomicInteger TASK_SEQ = new AtomicInteger(1);
    private static final AtomicLong LOCK_TICK_FALLBACK = new AtomicLong(1L);
    private static final InventoryLockManager GLOBAL_INVENTORY_LOCK = new InventoryLockManager();
    private static volatile CraftingEngine INSTANCE;

    private static final Map<String, StationProfile> STATION_PROFILES = buildStationProfiles();
    private static final Map<String, String> STATION_ALIASES = buildStationAliases();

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
                if (isFurnaceStation(normStation) || isNonGridStation(normStation)) {
                    gridWidth = 1;
                    gridHeight = Math.max(1, normIng.size());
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

            if (normGrid.isEmpty() && !normIng.isEmpty() && !isFurnaceStation(normStation) && !isNonGridStation(normStation)) {
                int cap = Math.max(1, gridWidth * gridHeight);
                for (Map.Entry<String, Integer> e : normIng.entrySet()) {
                    for (int i = 0; i < e.getValue() && normGrid.size() < cap; i++) {
                        normGrid.add(e.getKey());
                    }
                }
            }
            if (normGrid.isEmpty() && (isFurnaceStation(normStation) || isNonGridStation(normStation)) && !normIng.isEmpty()) {
                for (String key : normIng.keySet()) {
                    normGrid.add(key);
                }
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
            String normStation = isFurnaceStation(station) ? resolveStationId(station) : STATION_FURNACE;
            String normInput = normalizeItemId(inputItem);
            return new Recipe(normStation + ":" + normalizeItemId(outputItem),
                    outputItem, outputCount, 1, 1, List.of(normInput), Map.of(normInput, 1), normStation);
        }

        public static Recipe stonecutting(String outputItem, int outputCount, String inputItem) {
            String normInput = normalizeItemId(inputItem);
            return new Recipe(STATION_STONECUTTER + ":" + normalizeItemId(outputItem),
                    outputItem, outputCount, 1, 1, List.of(normInput), Map.of(normInput, 1), STATION_STONECUTTER);
        }

        public static Recipe smithing(String outputItem, String templateItem, String baseItem, String additionItem) {
            String normTpl = normalizeOptionalItemId(templateItem);
            String normBase = normalizeItemId(baseItem);
            String normAdd = normalizeItemId(additionItem);
            List<String> slots = List.of(normTpl, normBase, normAdd);
            Map<String, Integer> ing = new LinkedHashMap<>();
            if (!normTpl.isEmpty()) {
                ing.merge(normTpl, 1, Integer::sum);
            }
            if (!normBase.isEmpty()) {
                ing.merge(normBase, 1, Integer::sum);
            }
            if (!normAdd.isEmpty()) {
                ing.merge(normAdd, 1, Integer::sum);
            }
            return new Recipe(STATION_SMITHING_TABLE + ":" + normalizeItemId(outputItem),
                    outputItem, 1, 3, 1, slots, ing, STATION_SMITHING_TABLE);
        }

        public static Recipe modded(
                String id,
                String outputItem,
                int outputCount,
                Map<String, Integer> ingredients,
                String station) {
            String resolved = resolveStationId(station);
            String finalStation = resolved.isEmpty() ? STATION_CRAFTING_TABLE : resolved;
            return new Recipe(
                    (id == null || id.isBlank()) ? (finalStation + ":" + normalizeItemId(outputItem)) : id,
                    outputItem, outputCount, 1, Math.max(1, ingredients == null ? 1 : ingredients.size()),
                    List.of(), ingredients, finalStation);
        }

        public boolean fits2x2() {
            return STATION_INVENTORY_2X2.equals(station)
                    && gridWidth <= 2
                    && gridHeight <= 2
                    && totalIngredientCount(ingredients) <= 4;
        }

        public boolean isSmelting() {
            return isFurnaceStation(station);
        }

        public boolean isStonecutting() {
            return STATION_STONECUTTER.equals(station);
        }

        public boolean isSmithing() {
            return STATION_SMITHING_TABLE.equals(station);
        }

        public boolean isModdedMachine() {
            return isModdedStationId(station);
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

        public boolean isStonecutting() {
            return STATION_STONECUTTER.equals(station);
        }

        public boolean isSmithing() {
            return STATION_SMITHING_TABLE.equals(station);
        }

        public boolean isModdedMachine() {
            return isModdedStationId(station);
        }

        public boolean fits2x2() {
            return STATION_INVENTORY_2X2.equals(station)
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
        public Set<String> requiredStations() {
            Set<String> stations = new LinkedHashSet<>();
            if (steps != null) {
                for (CraftStep s : steps) {
                    if (s != null && s.station() != null && !s.station().isBlank()) {
                        stations.add(s.station());
                    }
                }
            }
            return Collections.unmodifiableSet(stations);
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("ok", true);
            o.addProperty("targetItem", targetItem);
            o.addProperty("requestedCount", requestedCount);
            o.addProperty("feasible", feasible);
            o.addProperty("cycleDetected", cycleDetected);
            o.addProperty("stepCount", steps.size());

            JsonArray stationArr = new JsonArray();
            for (String st : requiredStations()) {
                stationArr.add(st);
            }
            o.add("requiredStations", stationArr);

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

    /**
     * Exact per-ingredient deficit breakdown entry reporting required total, available stock
     * applied, exact missing shortfall ({@code required - available == missing}), leaf/cycle
     * status, and preferred crafting station.
     */
    public record IngredientDeficit(
            String itemId,
            int required,
            int available,
            int missing,
            boolean isRawLeaf,
            boolean blockedByCycle,
            String preferredStation
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("itemId", itemId);
            o.addProperty("required", required);
            o.addProperty("available", available);
            o.addProperty("missing", missing);
            o.addProperty("isRawLeaf", isRawLeaf);
            o.addProperty("blockedByCycle", blockedByCycle);
            o.addProperty("preferredStation", preferredStation == null ? "" : preferredStation);
            return o;
        }
    }

    /** Telemetry metrics from the memoized recipe dependency DAG solver. */
    public record DagPlanStats(
            int totalItemsIndexed,
            int totalRecipesIndexed,
            int nodesVisited,
            int memoHits,
            int memoMisses,
            int cyclesDetected,
            int sccCycleNodes,
            long solveTimeNanos
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("totalItemsIndexed", totalItemsIndexed);
            o.addProperty("totalRecipesIndexed", totalRecipesIndexed);
            o.addProperty("nodesVisited", nodesVisited);
            o.addProperty("memoHits", memoHits);
            o.addProperty("memoMisses", memoMisses);
            o.addProperty("cyclesDetected", cyclesDetected);
            o.addProperty("sccCycleNodes", sccCycleNodes);
            o.addProperty("solveTimeNanos", solveTimeNanos);
            return o;
        }
    }

    /** Full output of {@link #planCraftingDetailed}, including exact deficit breakdown and DAG stats. */
    public record DetailedCraftPlan(
            CraftPlan plan,
            List<IngredientDeficit> deficitBreakdown,
            Map<String, Integer> directMissingIngredients,
            Set<String> requiredStations,
            List<String> topologicalOrder,
            DagPlanStats stats
    ) {
        public JsonObject toJson() {
            JsonObject o = plan.toJson();
            JsonArray defArr = new JsonArray();
            for (IngredientDeficit d : deficitBreakdown) {
                defArr.add(d.toJson());
            }
            o.add("deficitBreakdown", defArr);

            JsonObject directObj = new JsonObject();
            for (Map.Entry<String, Integer> e : directMissingIngredients.entrySet()) {
                directObj.addProperty(e.getKey(), e.getValue());
            }
            o.add("directMissingIngredients", directObj);

            JsonArray topoArr = new JsonArray();
            for (String item : topologicalOrder) {
                topoArr.add(item);
            }
            o.add("topologicalOrder", topoArr);
            o.add("solverStats", stats.toJson());
            return o;
        }
    }

    // -------------------------------------------------------------------------
    // Multi-station registry & pure-Java auto-router
    // -------------------------------------------------------------------------

    /** Station families supported by the pure-Java auto-router and live executors. */
    public enum StationCategory {
        INVENTORY_2X2,
        CRAFTING_TABLE,
        FURNACE,
        BLAST_FURNACE,
        SMOKER,
        STONECUTTER,
        SMITHING_TABLE,
        CREATE_MACHINE,
        MEKANISM_MACHINE,
        AE2_STATION,
        MODDED_MACHINE
    }

    /** Immutable routing & container profile for a vanilla or modded crafting station. */
    public record StationProfile(
            String canonicalStation,
            StationCategory category,
            List<String> blockIds,
            List<String> fallbackStations,
            int[] defaultInputSlots,
            int[] defaultOutputSlots,
            boolean inWorldProcessor,
            boolean canAutoPlaceFromInventory,
            double speedMultiplier
    ) {
        public StationProfile {
            blockIds = List.copyOf(blockIds != null ? blockIds : List.of());
            fallbackStations = List.copyOf(fallbackStations != null ? fallbackStations : List.of());
            defaultInputSlots = defaultInputSlots != null ? defaultInputSlots.clone() : EMPTY_INT_ARRAY;
            defaultOutputSlots = defaultOutputSlots != null ? defaultOutputSlots.clone() : EMPTY_INT_ARRAY;
        }

        public int[] defaultInputSlotsCopy() {
            return defaultInputSlots.clone();
        }

        public int[] defaultOutputSlotsCopy() {
            return defaultOutputSlots.clone();
        }
    }

    /** Pure-Java snapshot of a nearby station candidate in the world. */
    public record NearbyStation(
            int x,
            int y,
            int z,
            String blockId,
            double distance,
            boolean occupiedWithDifferentItem,
            boolean busy,
            boolean alreadyLitOrPowered,
            boolean hasFuel
    ) {
        public NearbyStation {
            blockId = normalizeItemId(blockId);
        }

        public BlockPos toBlockPos() {
            return new BlockPos(x, y, z);
        }
    }

    /** Deterministic output of {@link #routeStation}. */
    public record StationRouteDecision(
            boolean found,
            String requestedStation,
            String resolvedStation,
            StationCategory category,
            NearbyStation selectedStation,
            boolean shouldAutoPlace,
            String autoPlaceItemId,
            boolean usedFallback,
            boolean inWorldMachine,
            String reason
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("found", found);
            o.addProperty("requestedStation", requestedStation);
            o.addProperty("resolvedStation", resolvedStation);
            o.addProperty("category", category.name());
            o.addProperty("shouldAutoPlace", shouldAutoPlace);
            o.addProperty("autoPlaceItemId", autoPlaceItemId == null ? "" : autoPlaceItemId);
            o.addProperty("usedFallback", usedFallback);
            o.addProperty("inWorldMachine", inWorldMachine);
            o.addProperty("reason", reason == null ? "" : reason);
            if (selectedStation != null) {
                JsonObject s = new JsonObject();
                s.addProperty("x", selectedStation.x());
                s.addProperty("y", selectedStation.y());
                s.addProperty("z", selectedStation.z());
                s.addProperty("blockId", selectedStation.blockId());
                s.addProperty("distance", selectedStation.distance());
                o.add("selectedStation", s);
            }
            return o;
        }
    }

    // -------------------------------------------------------------------------
    // Zero-stale-lock fenced inventory lease manager
    // -------------------------------------------------------------------------

    /** Fenced lease granting exclusive container/inventory crafting ownership to one task. */
    public record LockLease(
            String ownerTaskId,
            long generation,
            long acquiredTick,
            long ttlTicks,
            String scope
    ) {
    }

    /**
     * Thread-safe, pure-Java fenced inventory lock manager with automatic TTL stale-lock reaping.
     * Guarantees zero stale inventory locks after task crashes, cancellations, timeouts, or GUI disconnects.
     */
    public static final class InventoryLockManager {
        private final AtomicLong generationSeq = new AtomicLong(1L);
        private final AtomicLong staleReaps = new AtomicLong(0L);
        private String activeOwner;
        private long activeGeneration;
        private long activeAcquiredTick;
        private long activeLastHeartbeatTick;
        private long activeTtlTicks;
        private String activeScope = "";

        public synchronized Optional<LockLease> tryAcquire(
                String ownerTaskId,
                String scope,
                long nowTick,
                long ttlTicks) {
            if (ownerTaskId == null || ownerTaskId.isBlank()) {
                return Optional.empty();
            }
            long clampedTtl = Math.max(1L, ttlTicks);
            reapIfStaleLocked(nowTick);

            if (activeOwner != null && !activeOwner.equals(ownerTaskId)) {
                return Optional.empty();
            }
            if (activeOwner != null && activeOwner.equals(ownerTaskId)) {
                activeLastHeartbeatTick = nowTick;
                activeTtlTicks = clampedTtl;
                if (scope != null && !scope.isBlank()) {
                    activeScope = scope;
                }
                return Optional.of(new LockLease(activeOwner, activeGeneration, activeAcquiredTick,
                        activeTtlTicks, activeScope));
            }
            long gen = generationSeq.getAndIncrement();
            activeOwner = ownerTaskId;
            activeGeneration = gen;
            activeAcquiredTick = nowTick;
            activeLastHeartbeatTick = nowTick;
            activeTtlTicks = clampedTtl;
            activeScope = scope == null ? "" : scope;
            return Optional.of(new LockLease(activeOwner, activeGeneration, activeAcquiredTick,
                    activeTtlTicks, activeScope));
        }

        public synchronized boolean heartbeat(String ownerTaskId, long generation, long nowTick) {
            reapIfStaleLocked(nowTick);
            if (activeOwner == null || !activeOwner.equals(ownerTaskId) || activeGeneration != generation) {
                return false;
            }
            activeLastHeartbeatTick = nowTick;
            return true;
        }

        public synchronized boolean release(String ownerTaskId, long generation) {
            if (activeOwner == null || !activeOwner.equals(ownerTaskId) || activeGeneration != generation) {
                return false;
            }
            clearActiveLocked();
            return true;
        }

        public synchronized boolean forceReleaseOwner(String ownerTaskId) {
            if (activeOwner == null || ownerTaskId == null || !activeOwner.equals(ownerTaskId)) {
                return false;
            }
            clearActiveLocked();
            return true;
        }

        public synchronized boolean forceReleaseIfStale(long nowTick) {
            return reapIfStaleLocked(nowTick);
        }

        public synchronized boolean isLocked(long nowTick) {
            reapIfStaleLocked(nowTick);
            return activeOwner != null;
        }

        public synchronized Optional<LockLease> activeLease(long nowTick) {
            reapIfStaleLocked(nowTick);
            if (activeOwner == null) {
                return Optional.empty();
            }
            return Optional.of(new LockLease(activeOwner, activeGeneration, activeAcquiredTick,
                    activeTtlTicks, activeScope));
        }

        public long staleReapCount() {
            return staleReaps.get();
        }

        public synchronized void reset() {
            clearActiveLocked();
            staleReaps.set(0L);
        }

        private boolean reapIfStaleLocked(long nowTick) {
            if (activeOwner != null && nowTick - activeLastHeartbeatTick >= activeTtlTicks) {
                clearActiveLocked();
                staleReaps.incrementAndGet();
                return true;
            }
            return false;
        }

        private void clearActiveLocked() {
            activeOwner = null;
            activeGeneration = 0L;
            activeAcquiredTick = 0L;
            activeLastHeartbeatTick = 0L;
            activeTtlTicks = 0L;
            activeScope = "";
        }
    }

    /** Returns the shared inventory lock manager guarding live container tasks. */
    public static InventoryLockManager inventoryLockManager() {
        return GLOBAL_INVENTORY_LOCK;
    }

    // -------------------------------------------------------------------------
    // Pure-logic memoized recipe dependency DAG solver with O(1) cycle detection
    // -------------------------------------------------------------------------

    /**
     * Reusable pre-indexed recipe dependency DAG with Tarjan SCC O(1) cycle membership,
     * bitmask/BitSet transitive closures, and bottom-up topological ordering.
     */
    public static final class RecipeDagIndex {
        final Map<String, Integer> itemToId;
        final String[] idToItem;
        final boolean[] isTag;
        final int[][] tagMembers;
        final IndexedRecipe[][] recipesByOutput;
        final boolean[] inCycleScc;
        final int sccCycleNodeCount;
        final int totalRecipesIndexed;
        final long[] closureMask; // non-null when nodeCount <= 64
        final BitSet[] closureBits; // non-null when nodeCount > 64
        final int[] maxSubgraphDepth;
        final List<String> topologicalOrder;

        RecipeDagIndex(
                Map<String, Integer> itemToId,
                String[] idToItem,
                boolean[] isTag,
                int[][] tagMembers,
                IndexedRecipe[][] recipesByOutput,
                boolean[] inCycleScc,
                int sccCycleNodeCount,
                int totalRecipesIndexed,
                long[] closureMask,
                BitSet[] closureBits,
                int[] maxSubgraphDepth,
                List<String> topologicalOrder) {
            this.itemToId = itemToId;
            this.idToItem = idToItem;
            this.isTag = isTag;
            this.tagMembers = tagMembers;
            this.recipesByOutput = recipesByOutput;
            this.inCycleScc = inCycleScc;
            this.sccCycleNodeCount = sccCycleNodeCount;
            this.totalRecipesIndexed = totalRecipesIndexed;
            this.closureMask = closureMask;
            this.closureBits = closureBits;
            this.maxSubgraphDepth = maxSubgraphDepth;
            this.topologicalOrder = topologicalOrder;
        }

        public int nodeCount() {
            return idToItem.length;
        }

        public int totalRecipesIndexed() {
            return totalRecipesIndexed;
        }

        public int sccCycleNodeCount() {
            return sccCycleNodeCount;
        }

        /** O(1) check returning true if {@code itemId} participates in any recipe cycle SCC. */
        public boolean isInCycleScc(String itemId) {
            Integer idx = itemToId.get(normalizeItemId(itemId));
            return idx != null && inCycleScc[idx];
        }

        public List<String> topologicalOrder() {
            return topologicalOrder;
        }
    }

    private record IndexedRecipe(
            Recipe recipe,
            int[] ingredientIds,
            int[] ingredientCounts,
            int outputCount,
            boolean hasTagIngredient
    ) {
    }

    /**
     * Pre-indexes a recipe catalog into a reusable {@link RecipeDagIndex} with Tarjan SCC
     * cycle detection, transitive closures, and topological ordering.
     */
    public static RecipeDagIndex analyzeRecipeDag(
            List<Recipe> recipeList,
            Map<String, Set<String>> dynamicTags) {
        return buildDagIndex("", recipeList, dynamicTags, false);
    }

    /**
     * Pure-logic, memoized, cycle-safe multi-step crafting dependency planner.
     *
     * @param targetItem         item ID to obtain (bare names default to {@code minecraft:})
     * @param count              desired quantity (&lt;= 0 produces an empty feasible plan)
     * @param availableInventory snapshot of available inventory counts
     * @param recipeList         candidate recipes in priority order
     * @return ordered bottom-up {@link CraftStep} list plus exact missing raw materials
     */
    public static CraftPlan planCrafting(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            List<Recipe> recipeList) {
        return planCrafting(targetItem, count, availableInventory, recipeList, null, DEFAULT_MAX_PLAN_DEPTH);
    }

    public static CraftPlan planCrafting(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            List<Recipe> recipeList,
            int maxDepth) {
        return planCrafting(targetItem, count, availableInventory, recipeList, null, maxDepth);
    }

    public static CraftPlan planCrafting(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            List<Recipe> recipeList,
            Map<String, Set<String>> dynamicTags,
            int maxDepth) {
        return planCraftingDetailed(targetItem, count, availableInventory, recipeList, dynamicTags, maxDepth).plan();
    }

    /**
     * Memoized multi-step recipe dependency DAG solver returning the {@link CraftPlan} together
     * with exact per-ingredient deficit breakdown, required stations, topological order, and
     * solver telemetry.
     */
    public static DetailedCraftPlan planCraftingDetailed(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            List<Recipe> recipeList,
            Map<String, Set<String>> dynamicTags,
            int maxDepth) {
        long startNs = System.nanoTime();
        String normTarget = normalizeItemId(targetItem);
        Map<String, Integer> normInv = normalizeInventory(availableInventory);
        if (normTarget.isEmpty()) {
            CraftPlan empty = new CraftPlan("", Math.max(0, count), false, false, List.of(),
                    Map.of(), Collections.unmodifiableMap(normInv), List.of("Target item must not be blank"));
            return new DetailedCraftPlan(empty, List.of(), Map.of(), Set.of(), List.of(),
                    new DagPlanStats(0, 0, 0, 0, 0, 0, 0, System.nanoTime() - startNs));
        }
        if (count <= 0) {
            CraftPlan zero = new CraftPlan(normTarget, 0, true, false, List.of(),
                    Map.of(), Collections.unmodifiableMap(normInv), List.of("Requested count <= 0; nothing to craft"));
            return new DetailedCraftPlan(zero, List.of(), Map.of(), Set.of(), List.of(),
                    new DagPlanStats(1, 0, 0, 0, 0, 0, 0, System.nanoTime() - startNs));
        }

        RecipeDagIndex index = buildDagIndex(normTarget, recipeList, dynamicTags, true);
        return solveWithDagIndex(normTarget, count, normInv, index, Math.max(1, maxDepth), startNs);
    }

    /**
     * Solves a crafting target directly against a pre-built {@link RecipeDagIndex} without
     * re-indexing the recipe catalog.
     */
    public static DetailedCraftPlan planCraftingWithIndex(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            RecipeDagIndex index,
            int maxDepth) {
        long startNs = System.nanoTime();
        String normTarget = normalizeItemId(targetItem);
        Map<String, Integer> normInv = normalizeInventory(availableInventory);
        if (normTarget.isEmpty()) {
            CraftPlan empty = new CraftPlan("", Math.max(0, count), false, false, List.of(),
                    Map.of(), Collections.unmodifiableMap(normInv), List.of("Target item must not be blank"));
            return new DetailedCraftPlan(empty, List.of(), Map.of(), Set.of(), List.of(),
                    new DagPlanStats(0, 0, 0, 0, 0, 0, 0, System.nanoTime() - startNs));
        }
        if (count <= 0) {
            CraftPlan zero = new CraftPlan(normTarget, 0, true, false, List.of(),
                    Map.of(), Collections.unmodifiableMap(normInv), List.of("Requested count <= 0; nothing to craft"));
            return new DetailedCraftPlan(zero, List.of(), Map.of(), Set.of(), List.of(),
                    new DagPlanStats(index != null ? index.nodeCount() : 1,
                            index != null ? index.totalRecipesIndexed() : 0,
                            0, 0, 0, 0, index != null ? index.sccCycleNodeCount() : 0,
                            System.nanoTime() - startNs));
        }
        if (index == null || !index.itemToId.containsKey(normTarget)) {
            int have = normInv.getOrDefault(normTarget, 0);
            int used = Math.min(have, count);
            int deficit = count - used;
            Map<String, Integer> rem = new LinkedHashMap<>(normInv);
            if (used > 0) {
                rem.put(normTarget, have - used);
            }
            Map<String, Integer> miss = deficit > 0 ? Map.of(normTarget, deficit) : Map.of();
            List<IngredientDeficit> breakdown = deficit > 0
                    ? List.of(new IngredientDeficit(normTarget, count, used, deficit, true, false, ""))
                    : List.of();
            CraftPlan p = new CraftPlan(normTarget, count, deficit == 0, false, List.of(),
                    miss, Collections.unmodifiableMap(rem), List.of());
            return new DetailedCraftPlan(p, breakdown, miss, Set.of(), List.of(normTarget),
                    new DagPlanStats(index != null ? index.nodeCount() : 1,
                            index != null ? index.totalRecipesIndexed() : 0,
                            1, 0, 0, 0, index != null ? index.sccCycleNodeCount() : 0,
                            System.nanoTime() - startNs));
        }
        return solveWithDagIndex(normTarget, count, normInv, index, Math.max(1, maxDepth), startNs);
    }

    private static RecipeDagIndex buildDagIndex(
            String rootTarget,
            List<Recipe> recipeList,
            Map<String, Set<String>> dynamicTags,
            boolean reachableOnly) {
        Map<String, List<Recipe>> rawByOutput = new LinkedHashMap<>();
        int rawRecipeCount = 0;
        if (recipeList != null) {
            for (Recipe r : recipeList) {
                if (r != null && !r.outputItem().isEmpty() && !r.ingredients().isEmpty()) {
                    rawByOutput.computeIfAbsent(r.outputItem(), k -> new ArrayList<>()).add(r);
                    rawRecipeCount++;
                }
            }
        }

        Map<String, Set<String>> mergedTags = new LinkedHashMap<>();
        for (Map.Entry<String, Set<String>> e : VANILLA_TAG_MEMBERS.entrySet()) {
            mergedTags.put(e.getKey(), new LinkedHashSet<>(e.getValue()));
        }
        if (dynamicTags != null) {
            for (Map.Entry<String, Set<String>> e : dynamicTags.entrySet()) {
                String tagKey = normalizeItemId(e.getKey());
                if (tagKey.isEmpty() || e.getValue() == null || e.getValue().isEmpty()) {
                    continue;
                }
                Set<String> members = mergedTags.computeIfAbsent(tagKey, k -> new LinkedHashSet<>());
                for (String m : e.getValue()) {
                    String nm = normalizeItemId(m);
                    if (!nm.isEmpty()) {
                        members.add(nm);
                    }
                }
            }
        }
        for (String out : rawByOutput.keySet()) {
            if (out.endsWith("_planks")) {
                mergedTags.computeIfAbsent("#minecraft:planks", k -> new LinkedHashSet<>()).add(out);
            }
        }

        Map<String, Integer> itemToId = new LinkedHashMap<>();
        List<String> idList = new ArrayList<>();

        if (reachableOnly && !rootTarget.isEmpty()) {
            Deque<String> queue = new ArrayDeque<>();
            internNode(rootTarget, itemToId, idList);
            queue.add(rootTarget);
            while (!queue.isEmpty()) {
                String cur = queue.poll();
                if (isTagOrAltKey(cur)) {
                    Set<String> members = mergedTags.get(cur);
                    if (members != null) {
                        for (String m : members) {
                            if (!itemToId.containsKey(m)) {
                                internNode(m, itemToId, idList);
                                queue.add(m);
                            }
                        }
                    }
                }
                List<Recipe> recs = rawByOutput.get(cur);
                if (recs != null) {
                    for (Recipe r : recs) {
                        for (String ing : r.ingredients().keySet()) {
                            if (!itemToId.containsKey(ing)) {
                                internNode(ing, itemToId, idList);
                                queue.add(ing);
                            }
                        }
                    }
                }
            }
        } else {
            if (!rootTarget.isEmpty()) {
                internNode(rootTarget, itemToId, idList);
            }
            for (Map.Entry<String, List<Recipe>> e : rawByOutput.entrySet()) {
                internNode(e.getKey(), itemToId, idList);
                for (Recipe r : e.getValue()) {
                    for (String ing : r.ingredients().keySet()) {
                        internNode(ing, itemToId, idList);
                        if (isTagOrAltKey(ing)) {
                            Set<String> members = mergedTags.get(ing);
                            if (members != null) {
                                for (String m : members) {
                                    internNode(m, itemToId, idList);
                                }
                            }
                        }
                    }
                }
            }
        }

        int n = idList.size();
        String[] idToItem = idList.toArray(new String[0]);
        boolean[] isTag = new boolean[n];
        int[][] tagMembers = new int[n][];
        IndexedRecipe[][] recipesByOutput = new IndexedRecipe[n][];
        int indexedRecipes = 0;

        for (int u = 0; u < n; u++) {
            String key = idToItem[u];
            isTag[u] = isTagOrAltKey(key);
            if (isTag[u]) {
                Set<String> members = mergedTags.get(key);
                if (members == null || members.isEmpty()) {
                    tagMembers[u] = EMPTY_INT_ARRAY;
                } else {
                    int[] arr = new int[members.size()];
                    int k = 0;
                    for (String m : members) {
                        Integer mid = itemToId.get(m);
                        if (mid != null) {
                            arr[k++] = mid;
                        }
                    }
                    tagMembers[u] = k == arr.length ? arr : Arrays.copyOf(arr, k);
                }
            } else {
                tagMembers[u] = EMPTY_INT_ARRAY;
            }

            List<Recipe> recs = rawByOutput.get(key);
            if (recs == null || recs.isEmpty()) {
                recipesByOutput[u] = new IndexedRecipe[0];
            } else {
                List<IndexedRecipe> built = new ArrayList<>(recs.size());
                for (Recipe r : recs) {
                    int m = r.ingredients().size();
                    int[] ingIds = new int[m];
                    int[] ingCounts = new int[m];
                    int idx = 0;
                    boolean hasTag = false;
                    for (Map.Entry<String, Integer> ie : r.ingredients().entrySet()) {
                        Integer iid = itemToId.get(ie.getKey());
                        if (iid == null) {
                            continue;
                        }
                        ingIds[idx] = iid;
                        ingCounts[idx] = ie.getValue();
                        if (isTag[iid]) {
                            hasTag = true;
                        }
                        idx++;
                    }
                    if (idx > 0) {
                        if (idx < m) {
                            ingIds = Arrays.copyOf(ingIds, idx);
                            ingCounts = Arrays.copyOf(ingCounts, idx);
                        }
                        built.add(new IndexedRecipe(r, ingIds, ingCounts, r.outputCount(), hasTag));
                        indexedRecipes++;
                    }
                }
                recipesByOutput[u] = built.toArray(new IndexedRecipe[0]);
            }
        }

        // Build adjacency lists once for Tarjan's SCC + transitive closure.
        int[][] adj = new int[n][];
        boolean[] selfLoop = new boolean[n];
        int[] scratchDeg = new int[n];
        for (int u = 0; u < n; u++) {
            Set<Integer> outs = new LinkedHashSet<>();
            for (int m : tagMembers[u]) {
                if (m == u) {
                    selfLoop[u] = true;
                }
                outs.add(m);
            }
            for (IndexedRecipe ir : recipesByOutput[u]) {
                for (int iid : ir.ingredientIds) {
                    if (iid == u) {
                        selfLoop[u] = true;
                    }
                    outs.add(iid);
                }
            }
            int[] arr = new int[outs.size()];
            int k = 0;
            for (int v : outs) {
                arr[k++] = v;
            }
            adj[u] = arr;
            scratchDeg[u] = arr.length;
        }

        // Iterative Tarjan's SCC algorithm (zero JVM stack overflow risk on huge graphs).
        int[] disc = new int[n];
        int[] low = new int[n];
        Arrays.fill(disc, -1);
        boolean[] onTarjanStack = new boolean[n];
        int[] tarjanStack = new int[n];
        int tarjanTop = 0;
        int[] sccId = new int[n];
        Arrays.fill(sccId, -1);
        List<int[]> sccs = new ArrayList<>();
        int timer = 0;

        int[] dfsNode = new int[n];
        int[] dfsEdge = new int[n];
        for (int start = 0; start < n; start++) {
            if (disc[start] != -1) {
                continue;
            }
            int dfsTop = 0;
            dfsNode[0] = start;
            dfsEdge[0] = 0;
            disc[start] = low[start] = timer++;
            tarjanStack[tarjanTop++] = start;
            onTarjanStack[start] = true;

            while (dfsTop >= 0) {
                int u = dfsNode[dfsTop];
                int ei = dfsEdge[dfsTop];
                int[] edges = adj[u];
                if (ei < edges.length) {
                    dfsEdge[dfsTop] = ei + 1;
                    int v = edges[ei];
                    if (disc[v] == -1) {
                        disc[v] = low[v] = timer++;
                        tarjanStack[tarjanTop++] = v;
                        onTarjanStack[v] = true;
                        dfsTop++;
                        dfsNode[dfsTop] = v;
                        dfsEdge[dfsTop] = 0;
                    } else if (onTarjanStack[v]) {
                        if (disc[v] < low[u]) {
                            low[u] = disc[v];
                        }
                    }
                } else {
                    if (low[u] == disc[u]) {
                        int compIdx = sccs.size();
                        int countInScc = 0;
                        int scan = tarjanTop;
                        while (true) {
                            scan--;
                            countInScc++;
                            if (tarjanStack[scan] == u) {
                                break;
                            }
                        }
                        int[] comp = new int[countInScc];
                        for (int c = 0; c < countInScc; c++) {
                            int w = tarjanStack[--tarjanTop];
                            onTarjanStack[w] = false;
                            sccId[w] = compIdx;
                            comp[c] = w;
                        }
                        sccs.add(comp);
                    }
                    dfsTop--;
                    if (dfsTop >= 0) {
                        int parent = dfsNode[dfsTop];
                        if (low[u] < low[parent]) {
                            low[parent] = low[u];
                        }
                    }
                }
            }
        }

        boolean[] inCycleScc = new boolean[n];
        int cycleNodes = 0;
        List<String> topoOrder = new ArrayList<>(n);
        for (int[] comp : sccs) {
            boolean cyclic = comp.length > 1 || (comp.length == 1 && selfLoop[comp[0]]);
            for (int u : comp) {
                if (cyclic) {
                    inCycleScc[u] = true;
                    cycleNodes++;
                }
                if (!isTag[u]) {
                    topoOrder.add(idToItem[u]);
                }
            }
        }

        // Compute transitive dependency closures and max acyclic subgraph heights in reverse topological order.
        long[] closureMask = n <= 64 ? new long[n] : null;
        BitSet[] closureBits = n > 64 ? new BitSet[n] : null;
        int[] maxSubgraphDepth = new int[n];

        for (int[] comp : sccs) {
            boolean cyclic = comp.length > 1 || (comp.length == 1 && selfLoop[comp[0]]);
            if (n <= 64) {
                long mask = 0L;
                int maxH = 0;
                for (int u : comp) {
                    mask |= (1L << u);
                    for (int v : adj[u]) {
                        mask |= closureMask[v];
                        if (!cyclic && sccId[v] != sccId[u]) {
                            if (maxSubgraphDepth[v] >= Integer.MAX_VALUE / 8) {
                                maxH = Integer.MAX_VALUE / 4;
                            } else {
                                maxH = Math.max(maxH, 1 + maxSubgraphDepth[v]);
                            }
                        }
                    }
                }
                int h = cyclic ? Integer.MAX_VALUE / 4 : maxH;
                for (int u : comp) {
                    closureMask[u] = mask;
                    maxSubgraphDepth[u] = h;
                }
            } else {
                BitSet bs = new BitSet(n);
                int maxH = 0;
                for (int u : comp) {
                    bs.set(u);
                    for (int v : adj[u]) {
                        if (closureBits[v] != null) {
                            bs.or(closureBits[v]);
                        }
                        if (!cyclic && sccId[v] != sccId[u]) {
                            if (maxSubgraphDepth[v] >= Integer.MAX_VALUE / 8) {
                                maxH = Integer.MAX_VALUE / 4;
                            } else {
                                maxH = Math.max(maxH, 1 + maxSubgraphDepth[v]);
                            }
                        }
                    }
                }
                int h = cyclic ? Integer.MAX_VALUE / 4 : maxH;
                for (int u : comp) {
                    closureBits[u] = (BitSet) bs.clone();
                    maxSubgraphDepth[u] = h;
                }
            }
        }

        return new RecipeDagIndex(
                itemToId,
                idToItem,
                isTag,
                tagMembers,
                recipesByOutput,
                inCycleScc,
                cycleNodes,
                indexedRecipes > 0 ? indexedRecipes : rawRecipeCount,
                closureMask,
                closureBits,
                maxSubgraphDepth,
                Collections.unmodifiableList(topoOrder)
        );
    }

    private static int internNode(String key, Map<String, Integer> map, List<String> list) {
        Integer existing = map.get(key);
        if (existing != null) {
            return existing;
        }
        int id = list.size();
        map.put(key, id);
        list.add(key);
        return id;
    }

    private static DetailedCraftPlan solveWithDagIndex(
            String normTarget,
            int count,
            Map<String, Integer> normInv,
            RecipeDagIndex index,
            int maxDepth,
            long startNs) {
        int n = index.nodeCount();
        int[] initialReachableInv = new int[n];
        Map<String, Integer> untouchedInv = new LinkedHashMap<>();
        for (Map.Entry<String, Integer> e : normInv.entrySet()) {
            Integer id = index.itemToId.get(e.getKey());
            if (id != null) {
                initialReachableInv[id] = e.getValue();
            } else if (e.getValue() > 0) {
                untouchedInv.put(e.getKey(), e.getValue());
            }
        }

        DagSolver solver = new DagSolver(index, initialReachableInv, maxDepth);
        int targetId = index.itemToId.get(normTarget);
        boolean ok = solver.satisfy(targetId, count, 0);
        List<CraftStep> coalesced = coalesceAdjacentSteps(solver.steps);

        Map<String, Integer> missingMap = new LinkedHashMap<>();
        for (int i = 0; i < n; i++) {
            if (solver.missingRaw[i] > 0) {
                missingMap.put(index.idToItem[i], solver.missingRaw[i]);
            }
        }
        boolean feasible = ok && missingMap.isEmpty();

        Map<String, Integer> remainingMap = new LinkedHashMap<>();
        for (int i = 0; i < n; i++) {
            if (solver.workingInv[i] > 0) {
                remainingMap.put(index.idToItem[i], solver.workingInv[i]);
            }
        }
        remainingMap.putAll(untouchedInv);

        // Build exact per-ingredient deficit breakdown.
        List<IngredientDeficit> breakdown = new ArrayList<>();
        for (int i = 0; i < n; i++) {
            int miss = solver.missingRaw[i];
            if (miss <= 0) {
                continue;
            }
            int availUsed;
            if (index.isTag[i]) {
                int sum = 0;
                for (int m : index.tagMembers[i]) {
                    sum += Math.max(0, initialReachableInv[m] - solver.workingInv[m]);
                }
                availUsed = sum;
            } else {
                availUsed = Math.max(0, initialReachableInv[i] - solver.workingInv[i]);
            }
            int required = (int) Math.min((long) availUsed + miss, Integer.MAX_VALUE / 2);
            boolean rawLeaf = solver.blockedByCycle[i]
                    || (!index.isTag[i] && index.recipesByOutput[i].length == 0)
                    || (index.isTag[i] && !hasCraftableMember(index, i));
            String prefStation = (!index.isTag[i] && index.recipesByOutput[i].length > 0)
                    ? index.recipesByOutput[i][0].recipe.station()
                    : "";
            breakdown.add(new IngredientDeficit(
                    index.idToItem[i], required, availUsed, miss, rawLeaf,
                    solver.blockedByCycle[i], prefStation));
        }

        // Compute direct missing ingredients for the root step (if any).
        Map<String, Integer> directMissing = new LinkedHashMap<>();
        if (!feasible) {
            if (!coalesced.isEmpty() && coalesced.get(coalesced.size() - 1).outputItem().equals(normTarget)) {
                CraftStep rootStep = coalesced.get(coalesced.size() - 1);
                for (Map.Entry<String, Integer> e : rootStep.ingredientsPerCraft().entrySet()) {
                    long reqL = (long) e.getValue() * rootStep.craftTimes();
                    int req = (int) Math.min(reqL, Integer.MAX_VALUE / 2);
                    int have = countKeyInRawInventory(e.getKey(), normInv, index);
                    if (req > have) {
                        directMissing.put(e.getKey(), req - have);
                    }
                }
            } else {
                directMissing.putAll(missingMap);
            }
        }

        CraftPlan plan = new CraftPlan(
                normTarget,
                count,
                feasible,
                solver.cycleDetected,
                Collections.unmodifiableList(coalesced),
                Collections.unmodifiableMap(missingMap),
                Collections.unmodifiableMap(remainingMap),
                Collections.unmodifiableList(new ArrayList<>(solver.notes))
        );
        DagPlanStats stats = new DagPlanStats(
                index.nodeCount(),
                index.totalRecipesIndexed(),
                solver.nodesVisited,
                solver.memoHits,
                solver.memoMisses,
                solver.cyclesDetected,
                index.sccCycleNodeCount(),
                System.nanoTime() - startNs
        );
        return new DetailedCraftPlan(
                plan,
                Collections.unmodifiableList(breakdown),
                Collections.unmodifiableMap(directMissing),
                plan.requiredStations(),
                index.topologicalOrder(),
                stats
        );
    }

    private static boolean hasCraftableMember(RecipeDagIndex index, int tagId) {
        for (int m : index.tagMembers[tagId]) {
            if (index.recipesByOutput[m].length > 0) {
                return true;
            }
        }
        return false;
    }

    private static int countKeyInRawInventory(String key, Map<String, Integer> inv, RecipeDagIndex index) {
        Integer id = index.itemToId.get(key);
        if (id != null && index.isTag[id]) {
            int sum = 0;
            for (int m : index.tagMembers[id]) {
                sum += inv.getOrDefault(index.idToItem[m], 0);
            }
            return sum;
        }
        return inv.getOrDefault(key, 0);
    }

    /**
     * Subgraph-scoped memoized DAG solver using primitive {@code int[]} inventory/deficit arrays,
     * O(1) {@code boolean[] onStack} cycle detection, and 64-bit bitmask fast paths.
     */
    private static final class DagSolver {
        private final RecipeDagIndex index;
        private final int n;
        private final int maxDepth;
        private final boolean bitmaskFastPath;

        int[] workingInv;
        long nonZeroInvMask;
        int[] missingRaw;
        boolean[] onStack;
        long onStackMask;
        boolean[] blockedByCycle;
        List<CraftStep> steps = new ArrayList<>();
        List<String> notes = new ArrayList<>();
        boolean cycleDetected;

        int nodesVisited;
        int memoHits;
        int memoMisses;
        int cyclesDetected;

        private final Map<MemoKey, MemoResult> memo = new HashMap<>(64);

        DagSolver(RecipeDagIndex index, int[] initialInv, int maxDepth) {
            this.index = index;
            this.n = index.nodeCount();
            this.maxDepth = maxDepth;
            this.bitmaskFastPath = this.n <= 64;
            this.workingInv = initialInv.clone();
            this.missingRaw = new int[n];
            this.onStack = new boolean[n];
            this.blockedByCycle = new boolean[n];
            if (bitmaskFastPath) {
                long mask = 0L;
                for (int i = 0; i < n; i++) {
                    if (workingInv[i] > 0) {
                        mask |= (1L << i);
                    }
                }
                this.nonZeroInvMask = mask;
            }
        }

        private void setInv(int id, int value) {
            workingInv[id] = value;
            if (bitmaskFastPath) {
                if (value > 0) {
                    nonZeroInvMask |= (1L << id);
                } else {
                    nonZeroInvMask &= ~(1L << id);
                }
            }
        }

        private void addInv(int id, int delta) {
            if (delta == 0) {
                return;
            }
            int next = Math.max(0, (int) Math.min((long) workingInv[id] + delta, Integer.MAX_VALUE / 2));
            setInv(id, next);
        }

        private void pushStack(int id) {
            onStack[id] = true;
            if (bitmaskFastPath) {
                onStackMask |= (1L << id);
            }
        }

        private void popStack(int id) {
            onStack[id] = false;
            if (bitmaskFastPath) {
                onStackMask &= ~(1L << id);
            }
        }

        private void restoreInv(int[] snap) {
            System.arraycopy(snap, 0, workingInv, 0, n);
            if (bitmaskFastPath) {
                long mask = 0L;
                for (int i = 0; i < n; i++) {
                    if (workingInv[i] > 0) {
                        mask |= (1L << i);
                    }
                }
                nonZeroInvMask = mask;
            }
        }

        boolean satisfy(int itemId, int needed, int depth) {
            if (needed <= 0) {
                return true;
            }
            nodesVisited++;

            int deficit = needed;
            if (index.isTag[itemId]) {
                for (int memberId : index.tagMembers[itemId]) {
                    int have = workingInv[memberId];
                    if (have > 0) {
                        int take = Math.min(have, deficit);
                        setInv(memberId, have - take);
                        deficit -= take;
                        if (deficit <= 0) {
                            return true;
                        }
                    }
                }
            } else {
                int have = workingInv[itemId];
                if (have > 0) {
                    int take = Math.min(have, deficit);
                    setInv(itemId, have - take);
                    deficit -= take;
                    if (deficit <= 0) {
                        return true;
                    }
                }
            }

            // O(1) array-indexed cycle detection
            if (onStack[itemId]) {
                cycleDetected = true;
                cyclesDetected++;
                blockedByCycle[itemId] = true;
                addNoteUnique("Cycle detected involving " + index.idToItem[itemId]);
                missingRaw[itemId] = safeAdd(missingRaw[itemId], deficit);
                return false;
            }
            if (depth >= maxDepth) {
                addNoteUnique("Max planning depth (" + maxDepth + ") reached at " + index.idToItem[itemId]);
                missingRaw[itemId] = safeAdd(missingRaw[itemId], deficit);
                return false;
            }

            // Trivial raw leaf check (skip memo allocation overhead for raw leaves)
            if (!index.isTag[itemId] && index.recipesByOutput[itemId].length == 0) {
                missingRaw[itemId] = safeAdd(missingRaw[itemId], deficit);
                return false;
            }
            if (index.isTag[itemId] && !hasCraftableMember(index, itemId)) {
                missingRaw[itemId] = safeAdd(missingRaw[itemId], deficit);
                return false;
            }

            // Subgraph-scoped memoization lookup
            int depthBucket = (index.maxSubgraphDepth[itemId] < Integer.MAX_VALUE / 8
                    && depth + index.maxSubgraphDepth[itemId] <= maxDepth)
                    ? -1
                    : (maxDepth - depth);
            int[] stackSlice = extractActiveStackInClosure(itemId);
            int[] invSlice = extractNonZeroInvInClosure(itemId);
            MemoKey key = new MemoKey(itemId, deficit, depthBucket, stackSlice, invSlice);
            MemoResult cached = memo.get(key);
            if (cached != null) {
                memoHits++;
                applyMemoResult(cached);
                return cached.feasible;
            }
            memoMisses++;

            int[] invBefore = workingInv.clone();
            int[] missBefore = missingRaw.clone();
            int stepsStart = steps.size();
            int notesStart = notes.size();
            boolean prevCycle = cycleDetected;
            cycleDetected = false;

            boolean resultOk = index.isTag[itemId]
                    ? solveTagDeficit(itemId, deficit, depth)
                    : solveItemDeficit(itemId, deficit, depth);

            boolean subHitCycle = !resultOk && cycleDetected;
            cycleDetected = prevCycle || subHitCycle;

            if (memo.size() < MAX_DAG_MEMO_ENTRIES) {
                MemoResult rec = captureMemoResult(
                        resultOk, subHitCycle, invBefore, missBefore, stepsStart, notesStart);
                memo.put(key, rec);
            }
            return resultOk;
        }

        private boolean solveTagDeficit(int tagId, int deficit, int depth) {
            int[] members = index.tagMembers[tagId];
            List<Integer> craftable = new ArrayList<>();
            for (int m : members) {
                if (index.recipesByOutput[m].length > 0 && !onStack[m]) {
                    craftable.add(m);
                }
            }
            if (craftable.isEmpty()) {
                missingRaw[tagId] = safeAdd(missingRaw[tagId], deficit);
                return false;
            }
            craftable.sort((a, b) -> {
                int pCmp = Integer.compare(directMemberStockScore(b), directMemberStockScore(a));
                if (pCmp != 0) {
                    return pCmp;
                }
                boolean aVan = index.idToItem[a].startsWith("minecraft:");
                boolean bVan = index.idToItem[b].startsWith("minecraft:");
                if (aVan != bVan) {
                    return aVan ? -1 : 1;
                }
                return Integer.compare(a, b);
            });

            StateSnapshot base = snapshot();
            StateSnapshot bestFailed = null;
            int bestMissingSum = Integer.MAX_VALUE;
            boolean bestHitCycle = true;

            pushStack(tagId);
            try {
                for (int memberId : craftable) {
                    restore(base);
                    if (satisfy(memberId, deficit, depth + 1)) {
                        this.cycleDetected = false;
                        return true;
                    }
                    int missSum = deltaMissingSum(base.missingRaw, this.missingRaw);
                    boolean hitCycle = this.cycleDetected;
                    if (bestFailed == null
                            || (!hitCycle && bestHitCycle)
                            || (hitCycle == bestHitCycle && missSum < bestMissingSum)) {
                        bestFailed = snapshot();
                        bestMissingSum = missSum;
                        bestHitCycle = hitCycle;
                    }
                }
            } finally {
                popStack(tagId);
            }

            if (bestFailed != null) {
                restore(bestFailed);
                return false;
            }
            restore(base);
            missingRaw[tagId] = safeAdd(missingRaw[tagId], deficit);
            return false;
        }

        private boolean solveItemDeficit(int itemId, int deficit, int depth) {
            IndexedRecipe[] candidates = index.recipesByOutput[itemId];
            StateSnapshot base = snapshot();
            StateSnapshot bestFailed = null;
            int bestMissingSum = Integer.MAX_VALUE;
            boolean bestHitCycle = true;

            pushStack(itemId);
            try {
                for (IndexedRecipe ir : candidates) {
                    restore(base);
                    Recipe recipe = ir.recipe;
                    int craftTimes = safeCeilDiv(deficit, ir.outputCount);
                    boolean branchOk = true;

                    for (int i = 0; i < ir.ingredientIds.length; i++) {
                        int ingId = ir.ingredientIds[i];
                        long totalIngLong = (long) ir.ingredientCounts[i] * craftTimes;
                        int totalIng = (int) Math.min(totalIngLong, Integer.MAX_VALUE / 2);
                        if (!satisfy(ingId, totalIng, depth + 1)) {
                            branchOk = false;
                        }
                    }

                    int produced = (int) Math.min((long) ir.outputCount * craftTimes, Integer.MAX_VALUE / 2);
                    int surplus = Math.max(0, produced - deficit);
                    if (branchOk) {
                        if (surplus > 0) {
                            addInv(itemId, surplus);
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
                        this.cycleDetected = false;
                        return true;
                    }

                    int missSum = deltaMissingSum(base.missingRaw, this.missingRaw);
                    boolean hitCycle = this.cycleDetected;
                    if (bestFailed == null
                            || (!hitCycle && bestHitCycle)
                            || (hitCycle == bestHitCycle && missSum < bestMissingSum)) {
                        if (surplus > 0) {
                            addInv(itemId, surplus);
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
                        bestHitCycle = hitCycle;
                    }
                }
            } finally {
                popStack(itemId);
            }

            if (bestFailed != null) {
                restore(bestFailed);
                return false;
            }
            restore(base);
            missingRaw[itemId] = safeAdd(missingRaw[itemId], deficit);
            return false;
        }

        private int directMemberStockScore(int memberId) {
            int best = 0;
            for (IndexedRecipe ir : index.recipesByOutput[memberId]) {
                boolean allAvail = true;
                for (int i = 0; i < ir.ingredientIds.length; i++) {
                    int ingId = ir.ingredientIds[i];
                    int have = 0;
                    if (index.isTag[ingId]) {
                        for (int m : index.tagMembers[ingId]) {
                            have += workingInv[m];
                        }
                    } else {
                        have = workingInv[ingId];
                    }
                    if (have < ir.ingredientCounts[i]) {
                        allAvail = false;
                        break;
                    }
                }
                if (allAvail) {
                    return ir.hasTagIngredient ? 2 : 3;
                }
                if (!ir.hasTagIngredient) {
                    best = Math.max(best, 1);
                }
            }
            return best;
        }

        private int[] extractActiveStackInClosure(int nodeId) {
            if (bitmaskFastPath) {
                long mask = index.closureMask[nodeId] & onStackMask;
                if (mask == 0L) {
                    return EMPTY_INT_ARRAY;
                }
                int[] arr = new int[Long.bitCount(mask)];
                int k = 0;
                while (mask != 0L) {
                    int bit = Long.numberOfTrailingZeros(mask);
                    arr[k++] = bit;
                    mask &= mask - 1;
                }
                return arr;
            }
            BitSet bs = index.closureBits[nodeId];
            int count = 0;
            for (int i = bs.nextSetBit(0); i >= 0; i = bs.nextSetBit(i + 1)) {
                if (onStack[i]) {
                    count++;
                }
            }
            if (count == 0) {
                return EMPTY_INT_ARRAY;
            }
            int[] arr = new int[count];
            int k = 0;
            for (int i = bs.nextSetBit(0); i >= 0; i = bs.nextSetBit(i + 1)) {
                if (onStack[i]) {
                    arr[k++] = i;
                }
            }
            return arr;
        }

        private int[] extractNonZeroInvInClosure(int nodeId) {
            if (bitmaskFastPath) {
                long mask = index.closureMask[nodeId] & nonZeroInvMask;
                if (mask == 0L) {
                    return EMPTY_INT_ARRAY;
                }
                int[] arr = new int[Long.bitCount(mask) * 2];
                int k = 0;
                while (mask != 0L) {
                    int bit = Long.numberOfTrailingZeros(mask);
                    arr[k++] = bit;
                    arr[k++] = workingInv[bit];
                    mask &= mask - 1;
                }
                return arr;
            }
            BitSet bs = index.closureBits[nodeId];
            int count = 0;
            for (int i = bs.nextSetBit(0); i >= 0; i = bs.nextSetBit(i + 1)) {
                if (workingInv[i] > 0) {
                    count++;
                }
            }
            if (count == 0) {
                return EMPTY_INT_ARRAY;
            }
            int[] arr = new int[count * 2];
            int k = 0;
            for (int i = bs.nextSetBit(0); i >= 0; i = bs.nextSetBit(i + 1)) {
                if (workingInv[i] > 0) {
                    arr[k++] = i;
                    arr[k++] = workingInv[i];
                }
            }
            return arr;
        }

        private MemoResult captureMemoResult(
                boolean feasible,
                boolean hitCycle,
                int[] invBefore,
                int[] missBefore,
                int stepsStart,
                int notesStart) {
            int invDiffCount = 0;
            int missDiffCount = 0;
            int cycleCount = 0;
            for (int i = 0; i < n; i++) {
                if (workingInv[i] != invBefore[i]) {
                    invDiffCount++;
                }
                if (missingRaw[i] != missBefore[i]) {
                    missDiffCount++;
                }
                if (hitCycle && blockedByCycle[i]) {
                    cycleCount++;
                }
            }
            int[] invDelta = invDiffCount == 0 ? EMPTY_INT_ARRAY : new int[invDiffCount * 2];
            int[] missDelta = missDiffCount == 0 ? EMPTY_INT_ARRAY : new int[missDiffCount * 2];
            int[] cycleIds = cycleCount == 0 ? EMPTY_INT_ARRAY : new int[cycleCount];
            int ik = 0;
            int mk = 0;
            int ck = 0;
            for (int i = 0; i < n; i++) {
                if (workingInv[i] != invBefore[i]) {
                    invDelta[ik++] = i;
                    invDelta[ik++] = workingInv[i] - invBefore[i];
                }
                if (missingRaw[i] != missBefore[i]) {
                    missDelta[mk++] = i;
                    missDelta[mk++] = missingRaw[i] - missBefore[i];
                }
                if (hitCycle && blockedByCycle[i]) {
                    cycleIds[ck++] = i;
                }
            }
            List<CraftStep> deltaSteps = steps.size() > stepsStart
                    ? List.copyOf(steps.subList(stepsStart, steps.size()))
                    : List.of();
            List<String> deltaNotes = notes.size() > notesStart
                    ? List.copyOf(notes.subList(notesStart, notes.size()))
                    : List.of();
            return new MemoResult(feasible, hitCycle, invDelta, missDelta, cycleIds, deltaSteps, deltaNotes);
        }

        private void applyMemoResult(MemoResult cached) {
            for (int i = 0; i < cached.invDelta.length; i += 2) {
                addInv(cached.invDelta[i], cached.invDelta[i + 1]);
            }
            for (int i = 0; i < cached.missDelta.length; i += 2) {
                int id = cached.missDelta[i];
                missingRaw[id] = safeAdd(missingRaw[id], cached.missDelta[i + 1]);
            }
            if (!cached.steps.isEmpty()) {
                steps.addAll(cached.steps);
            }
            if (cached.hitCycle) {
                cycleDetected = true;
                for (int cid : cached.cycleIds) {
                    blockedByCycle[cid] = true;
                }
            }
            for (String note : cached.notes) {
                addNoteUnique(note);
            }
        }

        private void addNoteUnique(String note) {
            if (!notes.contains(note)) {
                notes.add(note);
            }
        }

        private StateSnapshot snapshot() {
            return new StateSnapshot(
                    workingInv.clone(),
                    missingRaw.clone(),
                    blockedByCycle.clone(),
                    steps.size(),
                    notes.size(),
                    cycleDetected
            );
        }

        private void restore(StateSnapshot s) {
            restoreInv(s.workingInv);
            System.arraycopy(s.missingRaw, 0, missingRaw, 0, n);
            System.arraycopy(s.blockedByCycle, 0, blockedByCycle, 0, n);
            while (steps.size() > s.stepsSize) {
                steps.remove(steps.size() - 1);
            }
            while (notes.size() > s.notesSize) {
                notes.remove(notes.size() - 1);
            }
            cycleDetected = s.cycleDetected;
        }

        private static int deltaMissingSum(int[] base, int[] cur) {
            long sum = 0;
            for (int i = 0; i < cur.length; i++) {
                int d = cur[i] - base[i];
                if (d > 0) {
                    sum += d;
                }
            }
            return (int) Math.min(sum, Integer.MAX_VALUE);
        }

        private static int safeAdd(int a, int b) {
            return (int) Math.min((long) a + b, Integer.MAX_VALUE / 2);
        }

        private record StateSnapshot(
                int[] workingInv,
                int[] missingRaw,
                boolean[] blockedByCycle,
                int stepsSize,
                int notesSize,
                boolean cycleDetected
        ) {
        }

        private static final class MemoKey {
            final int nodeId;
            final int deficit;
            final int depthBucket;
            final int[] stackSlice;
            final int[] invSlice;
            final int hash;

            MemoKey(int nodeId, int deficit, int depthBucket, int[] stackSlice, int[] invSlice) {
                this.nodeId = nodeId;
                this.deficit = deficit;
                this.depthBucket = depthBucket;
                this.stackSlice = stackSlice;
                this.invSlice = invSlice;
                int h = 17;
                h = 31 * h + nodeId;
                h = 31 * h + deficit;
                h = 31 * h + depthBucket;
                h = 31 * h + Arrays.hashCode(stackSlice);
                h = 31 * h + Arrays.hashCode(invSlice);
                this.hash = h;
            }

            @Override
            public int hashCode() {
                return hash;
            }

            @Override
            public boolean equals(Object obj) {
                if (this == obj) {
                    return true;
                }
                if (!(obj instanceof MemoKey other)) {
                    return false;
                }
                return hash == other.hash
                        && nodeId == other.nodeId
                        && deficit == other.deficit
                        && depthBucket == other.depthBucket
                        && Arrays.equals(stackSlice, other.stackSlice)
                        && Arrays.equals(invSlice, other.invSlice);
            }
        }

        private record MemoResult(
                boolean feasible,
                boolean hitCycle,
                int[] invDelta,
                int[] missDelta,
                int[] cycleIds,
                List<CraftStep> steps,
                List<String> notes
        ) {
        }
    }

    private static boolean isTagOrAltKey(String key) {
        return key != null && (key.startsWith("#") || key.startsWith("@alt:"));
    }

    // -------------------------------------------------------------------------
    // Multi-station profile registry & pure-Java auto-routing
    // -------------------------------------------------------------------------

    private static Map<String, StationProfile> buildStationProfiles() {
        Map<String, StationProfile> m = new LinkedHashMap<>();
        m.put(STATION_INVENTORY_2X2, new StationProfile(
                STATION_INVENTORY_2X2, StationCategory.INVENTORY_2X2,
                List.of(), List.of(STATION_CRAFTING_TABLE),
                new int[]{1, 2, 3, 4}, new int[]{0}, false, false, 1.0));
        m.put(STATION_CRAFTING_TABLE, new StationProfile(
                STATION_CRAFTING_TABLE, StationCategory.CRAFTING_TABLE,
                List.of("minecraft:crafting_table", "ae2:crafting_terminal",
                        "ae2:pattern_encoding_terminal", "ae2:cable_bus",
                        "refinedstorage:crafting_grid", "storagenetwork:request",
                        "storagenetwork:request_expanded"),
                List.of(),
                new int[]{1, 2, 3, 4, 5, 6, 7, 8, 9}, new int[]{0}, false, true, 1.0));
        m.put(STATION_FURNACE, new StationProfile(
                STATION_FURNACE, StationCategory.FURNACE,
                List.of("minecraft:furnace"),
                List.of(STATION_MEK_ENERGIZED_SMELTER),
                new int[]{0}, new int[]{2}, false, true, 1.0));
        m.put(STATION_BLAST_FURNACE, new StationProfile(
                STATION_BLAST_FURNACE, StationCategory.BLAST_FURNACE,
                List.of("minecraft:blast_furnace"),
                List.of(STATION_MEK_ENERGIZED_SMELTER, STATION_FURNACE),
                new int[]{0}, new int[]{2}, false, true, 2.0));
        m.put(STATION_SMOKER, new StationProfile(
                STATION_SMOKER, StationCategory.SMOKER,
                List.of("minecraft:smoker"),
                List.of(STATION_FURNACE),
                new int[]{0}, new int[]{2}, false, true, 2.0));
        m.put(STATION_STONECUTTER, new StationProfile(
                STATION_STONECUTTER, StationCategory.STONECUTTER,
                List.of("minecraft:stonecutter"),
                List.of(),
                new int[]{0}, new int[]{1}, false, true, 1.0));
        m.put(STATION_SMITHING_TABLE, new StationProfile(
                STATION_SMITHING_TABLE, StationCategory.SMITHING_TABLE,
                List.of("minecraft:smithing_table"),
                List.of(),
                new int[]{0, 1, 2}, new int[]{3}, false, true, 1.0));

        // Create stations
        m.put(STATION_CREATE_PRESS, new StationProfile(
                STATION_CREATE_PRESS, StationCategory.CREATE_MACHINE,
                List.of("create:mechanical_press", "create:depot", "create:basin"),
                List.of(), new int[]{0}, new int[]{0}, true, false, 1.5));
        m.put(STATION_CREATE_MIXER, new StationProfile(
                STATION_CREATE_MIXER, StationCategory.CREATE_MACHINE,
                List.of("create:mechanical_mixer", "create:basin"),
                List.of(), new int[]{0}, new int[]{0}, true, false, 1.5));
        m.put(STATION_CREATE_SAW, new StationProfile(
                STATION_CREATE_SAW, StationCategory.CREATE_MACHINE,
                List.of("create:mechanical_saw"),
                List.of(), new int[]{0}, new int[]{0}, true, false, 1.5));
        m.put(STATION_CREATE_MILLSTONE, new StationProfile(
                STATION_CREATE_MILLSTONE, StationCategory.CREATE_MACHINE,
                List.of("create:millstone", "create:crushing_wheel"),
                List.of(STATION_CREATE_CRUSHING_WHEEL), new int[]{0}, new int[]{0}, true, false, 1.0));
        m.put(STATION_CREATE_CRUSHING_WHEEL, new StationProfile(
                STATION_CREATE_CRUSHING_WHEEL, StationCategory.CREATE_MACHINE,
                List.of("create:crushing_wheel", "create:millstone"),
                List.of(STATION_CREATE_MILLSTONE), new int[]{0}, new int[]{0}, true, false, 2.0));
        m.put(STATION_CREATE_CRAFTER, new StationProfile(
                STATION_CREATE_CRAFTER, StationCategory.CREATE_MACHINE,
                List.of("create:mechanical_crafter"),
                List.of(), new int[]{0}, new int[]{0}, true, false, 1.0));
        m.put(STATION_CREATE_DEPLOYER, new StationProfile(
                STATION_CREATE_DEPLOYER, StationCategory.CREATE_MACHINE,
                List.of("create:deployer", "create:depot"),
                List.of(), new int[]{0}, new int[]{0}, true, false, 1.5));
        m.put(STATION_CREATE_SPOUT, new StationProfile(
                STATION_CREATE_SPOUT, StationCategory.CREATE_MACHINE,
                List.of("create:spout", "create:depot"),
                List.of(), new int[]{0}, new int[]{0}, true, false, 1.5));
        m.put(STATION_CREATE_FAN, new StationProfile(
                STATION_CREATE_FAN, StationCategory.CREATE_MACHINE,
                List.of("create:encased_fan"),
                List.of(), new int[]{0}, new int[]{0}, true, false, 1.0));

        // Mekanism stations
        m.put(STATION_MEK_METALLURGIC_INFUSER, new StationProfile(
                STATION_MEK_METALLURGIC_INFUSER, StationCategory.MEKANISM_MACHINE,
                List.of("mekanism:metallurgic_infuser", "mekanism:basic_infusing_factory",
                        "mekanism:advanced_infusing_factory", "mekanism:elite_infusing_factory",
                        "mekanism:ultimate_infusing_factory"),
                List.of(), new int[]{1, 2}, new int[]{3}, false, false, 2.0));
        m.put(STATION_MEK_ENRICHMENT_CHAMBER, new StationProfile(
                STATION_MEK_ENRICHMENT_CHAMBER, StationCategory.MEKANISM_MACHINE,
                List.of("mekanism:enrichment_chamber", "mekanism:basic_enriching_factory",
                        "mekanism:advanced_enriching_factory", "mekanism:elite_enriching_factory",
                        "mekanism:ultimate_enriching_factory"),
                List.of(), new int[]{0}, new int[]{2}, false, false, 2.0));
        m.put(STATION_MEK_CRUSHER, new StationProfile(
                STATION_MEK_CRUSHER, StationCategory.MEKANISM_MACHINE,
                List.of("mekanism:crusher", "mekanism:basic_crushing_factory",
                        "mekanism:advanced_crushing_factory", "mekanism:elite_crushing_factory",
                        "mekanism:ultimate_crushing_factory"),
                List.of(), new int[]{0}, new int[]{2}, false, false, 2.0));
        m.put(STATION_MEK_ENERGIZED_SMELTER, new StationProfile(
                STATION_MEK_ENERGIZED_SMELTER, StationCategory.MEKANISM_MACHINE,
                List.of("mekanism:energized_smelter", "mekanism:basic_smelting_factory",
                        "mekanism:advanced_smelting_factory", "mekanism:elite_smelting_factory",
                        "mekanism:ultimate_smelting_factory"),
                List.of(STATION_BLAST_FURNACE, STATION_FURNACE), new int[]{0}, new int[]{2}, false, false, 2.5));
        m.put(STATION_MEK_OSMIUM_COMPRESSOR, new StationProfile(
                STATION_MEK_OSMIUM_COMPRESSOR, StationCategory.MEKANISM_MACHINE,
                List.of("mekanism:osmium_compressor", "mekanism:basic_compressing_factory",
                        "mekanism:advanced_compressing_factory", "mekanism:elite_compressing_factory",
                        "mekanism:ultimate_compressing_factory"),
                List.of(), new int[]{0, 1}, new int[]{2}, false, false, 2.0));
        m.put(STATION_MEK_COMBINER, new StationProfile(
                STATION_MEK_COMBINER, StationCategory.MEKANISM_MACHINE,
                List.of("mekanism:combiner", "mekanism:basic_combining_factory",
                        "mekanism:advanced_combining_factory", "mekanism:elite_combining_factory",
                        "mekanism:ultimate_combining_factory"),
                List.of(), new int[]{0, 1}, new int[]{2}, false, false, 2.0));
        m.put(STATION_MEK_PURIFICATION_CHAMBER, new StationProfile(
                STATION_MEK_PURIFICATION_CHAMBER, StationCategory.MEKANISM_MACHINE,
                List.of("mekanism:purification_chamber", "mekanism:basic_purifying_factory",
                        "mekanism:advanced_purifying_factory", "mekanism:elite_purifying_factory",
                        "mekanism:ultimate_purifying_factory"),
                List.of(), new int[]{0}, new int[]{2}, false, false, 2.0));
        m.put(STATION_MEK_CHEMICAL_INJECTION, new StationProfile(
                STATION_MEK_CHEMICAL_INJECTION, StationCategory.MEKANISM_MACHINE,
                List.of("mekanism:chemical_injection_chamber", "mekanism:basic_injecting_factory",
                        "mekanism:advanced_injecting_factory", "mekanism:elite_injecting_factory",
                        "mekanism:ultimate_injecting_factory"),
                List.of(), new int[]{0}, new int[]{2}, false, false, 2.0));
        m.put(STATION_MEK_PRECISION_SAWMILL, new StationProfile(
                STATION_MEK_PRECISION_SAWMILL, StationCategory.MEKANISM_MACHINE,
                List.of("mekanism:precision_sawmill", "mekanism:basic_sawing_factory",
                        "mekanism:advanced_sawing_factory", "mekanism:elite_sawing_factory",
                        "mekanism:ultimate_sawing_factory"),
                List.of(), new int[]{0}, new int[]{2, 3}, false, false, 2.0));

        // AE2 stations
        m.put(STATION_AE2_INSCRIBER, new StationProfile(
                STATION_AE2_INSCRIBER, StationCategory.AE2_STATION,
                List.of("ae2:inscriber"),
                List.of(), new int[]{0, 1, 2}, new int[]{3}, false, false, 1.5));
        m.put(STATION_AE2_CHARGER, new StationProfile(
                STATION_AE2_CHARGER, StationCategory.AE2_STATION,
                List.of("ae2:charger"),
                List.of(), new int[]{0}, new int[]{0}, false, false, 1.5));
        m.put(STATION_AE2_CRAFTING_TERMINAL, new StationProfile(
                STATION_AE2_CRAFTING_TERMINAL, StationCategory.AE2_STATION,
                List.of("ae2:crafting_terminal", "ae2:pattern_encoding_terminal", "ae2:cable_bus"),
                List.of(STATION_CRAFTING_TABLE), new int[]{1, 2, 3, 4, 5, 6, 7, 8, 9}, new int[]{0}, false, false, 1.2));
        m.put(STATION_AE2_MOLECULAR_ASSEMBLER, new StationProfile(
                STATION_AE2_MOLECULAR_ASSEMBLER, StationCategory.AE2_STATION,
                List.of("ae2:molecular_assembler", "ae2:pattern_provider"),
                List.of(STATION_AE2_CRAFTING_TERMINAL, STATION_CRAFTING_TABLE),
                new int[]{0}, new int[]{9}, false, false, 3.0));

        return Collections.unmodifiableMap(m);
    }

    private static Map<String, String> buildStationAliases() {
        Map<String, String> a = new LinkedHashMap<>();
        a.put("inventory", STATION_INVENTORY_2X2);
        a.put("inventory_2x2", STATION_INVENTORY_2X2);
        a.put("hand", STATION_INVENTORY_2X2);
        a.put("crafting", STATION_CRAFTING_TABLE);
        a.put("crafting_table", STATION_CRAFTING_TABLE);
        a.put("workbench", STATION_CRAFTING_TABLE);
        a.put("smelting", STATION_FURNACE);
        a.put("furnace", STATION_FURNACE);
        a.put("blasting", STATION_BLAST_FURNACE);
        a.put("blast_furnace", STATION_BLAST_FURNACE);
        a.put("smoking", STATION_SMOKER);
        a.put("smoker", STATION_SMOKER);
        a.put("stonecutting", STATION_STONECUTTER);
        a.put("stonecutter", STATION_STONECUTTER);
        a.put("smithing", STATION_SMITHING_TABLE);
        a.put("smithing_table", STATION_SMITHING_TABLE);
        // Create recipe types -> canonical station
        a.put("create:pressing", STATION_CREATE_PRESS);
        a.put("create:mechanical_press", STATION_CREATE_PRESS);
        a.put("create:mixing", STATION_CREATE_MIXER);
        a.put("create:compacting", STATION_CREATE_MIXER);
        a.put("create:mechanical_mixer", STATION_CREATE_MIXER);
        a.put("create:cutting", STATION_CREATE_SAW);
        a.put("create:mechanical_saw", STATION_CREATE_SAW);
        a.put("create:milling", STATION_CREATE_MILLSTONE);
        a.put("create:millstone", STATION_CREATE_MILLSTONE);
        a.put("create:crushing", STATION_CREATE_CRUSHING_WHEEL);
        a.put("create:crushing_wheel", STATION_CREATE_CRUSHING_WHEEL);
        a.put("create:mechanical_crafting", STATION_CREATE_CRAFTER);
        a.put("create:mechanical_crafter", STATION_CREATE_CRAFTER);
        a.put("create:deploying", STATION_CREATE_DEPLOYER);
        a.put("create:sequenced_assembly", STATION_CREATE_DEPLOYER);
        a.put("create:deployer", STATION_CREATE_DEPLOYER);
        a.put("create:filling", STATION_CREATE_SPOUT);
        a.put("create:spout", STATION_CREATE_SPOUT);
        a.put("create:splashing", STATION_CREATE_FAN);
        a.put("create:haunting", STATION_CREATE_FAN);
        a.put("create:encased_fan", STATION_CREATE_FAN);
        // Mekanism recipe types -> canonical station
        a.put("mekanism:metallurgic_infusing", STATION_MEK_METALLURGIC_INFUSER);
        a.put("mekanism:infusing", STATION_MEK_METALLURGIC_INFUSER);
        a.put("mekanism:metallurgic_infuser", STATION_MEK_METALLURGIC_INFUSER);
        a.put("mekanism:enriching", STATION_MEK_ENRICHMENT_CHAMBER);
        a.put("mekanism:enrichment_chamber", STATION_MEK_ENRICHMENT_CHAMBER);
        a.put("mekanism:crushing", STATION_MEK_CRUSHER);
        a.put("mekanism:crusher", STATION_MEK_CRUSHER);
        a.put("mekanism:smelting", STATION_MEK_ENERGIZED_SMELTER);
        a.put("mekanism:energized_smelter", STATION_MEK_ENERGIZED_SMELTER);
        a.put("mekanism:compressing", STATION_MEK_OSMIUM_COMPRESSOR);
        a.put("mekanism:osmium_compressor", STATION_MEK_OSMIUM_COMPRESSOR);
        a.put("mekanism:combining", STATION_MEK_COMBINER);
        a.put("mekanism:combiner", STATION_MEK_COMBINER);
        a.put("mekanism:purifying", STATION_MEK_PURIFICATION_CHAMBER);
        a.put("mekanism:purification_chamber", STATION_MEK_PURIFICATION_CHAMBER);
        a.put("mekanism:injecting", STATION_MEK_CHEMICAL_INJECTION);
        a.put("mekanism:chemical_injection_chamber", STATION_MEK_CHEMICAL_INJECTION);
        a.put("mekanism:sawing", STATION_MEK_PRECISION_SAWMILL);
        a.put("mekanism:precision_sawmill", STATION_MEK_PRECISION_SAWMILL);
        // AE2 recipe types -> canonical station
        a.put("ae2:inscriber", STATION_AE2_INSCRIBER);
        a.put("ae2:inscribing", STATION_AE2_INSCRIBER);
        a.put("ae2:charger", STATION_AE2_CHARGER);
        a.put("ae2:charging", STATION_AE2_CHARGER);
        a.put("ae2:crafting_terminal", STATION_AE2_CRAFTING_TERMINAL);
        a.put("ae2:molecular_assembler", STATION_AE2_MOLECULAR_ASSEMBLER);
        return Collections.unmodifiableMap(a);
    }

    /** Normalizes a station name or recipe type ID to its canonical station identifier. */
    public static String resolveStationId(String rawStationOrRecipeType) {
        if (rawStationOrRecipeType == null || rawStationOrRecipeType.isBlank()) {
            return "";
        }
        String s = rawStationOrRecipeType.trim().toLowerCase(Locale.ROOT);
        if (s.startsWith("minecraft:")) {
            s = s.substring("minecraft:".length());
        }
        String aliased = STATION_ALIASES.get(s);
        if (aliased != null) {
            return aliased;
        }
        return s;
    }

    /** Returns the {@link StationProfile} for a vanilla or Create/Mekanism/AE2/modded station. */
    public static StationProfile getStationProfile(String rawStationOrRecipeType) {
        String id = resolveStationId(rawStationOrRecipeType);
        if (id.isEmpty()) {
            return STATION_PROFILES.get(STATION_CRAFTING_TABLE);
        }
        StationProfile known = STATION_PROFILES.get(id);
        if (known != null) {
            return known;
        }
        StationCategory cat = classifyStationCategory(id);
        List<String> blocks = id.contains(":") ? List.of(id) : List.of("minecraft:" + id);
        return new StationProfile(id, cat, blocks, List.of(), new int[]{0}, new int[]{1},
                cat == StationCategory.CREATE_MACHINE, false, 1.0);
    }

    /** Classifies any station or recipe-type string into a {@link StationCategory}. */
    public static StationCategory classifyStationCategory(String rawStation) {
        String id = resolveStationId(rawStation);
        StationProfile known = STATION_PROFILES.get(id);
        if (known != null) {
            return known.category();
        }
        if (id.startsWith("create:")) {
            return StationCategory.CREATE_MACHINE;
        }
        if (id.startsWith("mekanism:")) {
            return StationCategory.MEKANISM_MACHINE;
        }
        if (id.startsWith("ae2:")) {
            return StationCategory.AE2_STATION;
        }
        return StationCategory.MODDED_MACHINE;
    }

    /** Returns true if {@code itemId} is a blastable ore, raw metal, or metal gear. */
    public static boolean isBlastableItem(String itemId) {
        String id = normalizeItemId(itemId);
        if (id.isEmpty()) {
            return false;
        }
        int colon = id.indexOf(':');
        String path = colon >= 0 ? id.substring(colon + 1) : id;
        return path.endsWith("_ore")
                || path.startsWith("raw_")
                || path.equals("ancient_debris")
                || path.endsWith("_dust")
                || path.contains("crushed_raw_");
    }

    /** Returns true if {@code itemId} is a cookable raw food item suited for a smoker. */
    public static boolean isSmokableItem(String itemId) {
        String id = normalizeItemId(itemId);
        if (id.isEmpty() || isBlastableItem(id)) {
            return false;
        }
        int colon = id.indexOf(':');
        String path = colon >= 0 ? id.substring(colon + 1) : id;
        return path.equals("beef") || path.equals("porkchop") || path.equals("chicken")
                || path.equals("mutton") || path.equals("rabbit") || path.equals("cod")
                || path.equals("salmon") || path.equals("potato") || path.equals("kelp")
                || path.equals("raw_beef") || path.equals("raw_porkchop")
                || path.equals("raw_chicken") || path.equals("raw_mutton")
                || path.equals("raw_rabbit") || path.equals("raw_cod")
                || path.equals("raw_salmon") || path.equals("raw_fish")
                || path.equals("raw_meat");
    }

    /** Returns true if {@code blockId} can satisfy a 3x3 crafting table step (vanilla or terminal). */
    public static boolean isCraftingStationBlockId(String blockId) {
        String id = normalizeItemId(blockId);
        if (id.isEmpty()) {
            return false;
        }
        int colon = id.indexOf(':');
        String ns = colon >= 0 ? id.substring(0, colon) : "minecraft";
        String path = colon >= 0 ? id.substring(colon + 1) : id;
        if (path.equals("crafting_table") || path.endsWith("_crafting_table")
                || path.equals("crafting_station") || path.endsWith("_crafting_station")) {
            return true;
        }
        if (path.contains("crafting_terminal") || path.contains("crafting_grid")
                || path.contains("pattern_encoding_terminal") || path.contains("pattern_grid")) {
            return true;
        }
        return ("ae2".equals(ns) && (path.contains("terminal") || path.equals("cable_bus")))
                || ("refinedstorage".equals(ns) && path.contains("grid"))
                || ("storagenetwork".equals(ns) && (path.contains("request") || path.contains("crafting")));
    }

    /**
     * Pure-Java multi-station auto-router across {@code inventory_2x2}, {@code crafting_table},
     * {@code furnace}/{@code blast_furnace}/{@code smoker}, {@code stonecutter},
     * {@code smithing_table}, and Create/Mekanism/AE2 modded stations.
     * <p>
     * Automatically prefers specialized faster cooking stations ({@code blast_furnace} for ores,
     * {@code smoker} for food), avoids stations occupied by incompatible items, falls back cleanly
     * along each station's fallback chain, and recommends auto-placing a station from inventory
     * when none is in reach.
     */
    public static StationRouteDecision routeStation(
            String requestedStation,
            String primaryInputItem,
            List<NearbyStation> nearbyStations,
            Map<String, Integer> inventoryCounts) {
        String req = resolveStationId(requestedStation);
        if (req.isEmpty() || "auto".equals(req)) {
            req = STATION_FURNACE;
        }
        StationProfile primaryProfile = getStationProfile(req);
        if (primaryProfile.category() == StationCategory.INVENTORY_2X2) {
            return new StationRouteDecision(true, req, STATION_INVENTORY_2X2, StationCategory.INVENTORY_2X2,
                    null, false, "", false, false, "HAND_2X2");
        }

        // Build ordered priority chain of candidate stations.
        List<String> priorityChain = new ArrayList<>();
        if (STATION_FURNACE.equals(req)) {
            if (isBlastableItem(primaryInputItem)) {
                priorityChain.add(STATION_BLAST_FURNACE);
                priorityChain.add(STATION_MEK_ENERGIZED_SMELTER);
                priorityChain.add(STATION_FURNACE);
            } else if (isSmokableItem(primaryInputItem) && !isBlastableItem(primaryInputItem)) {
                priorityChain.add(STATION_SMOKER);
                priorityChain.add(STATION_FURNACE);
            } else {
                priorityChain.add(STATION_FURNACE);
                priorityChain.add(STATION_MEK_ENERGIZED_SMELTER);
            }
        } else {
            priorityChain.add(req);
            for (String fb : primaryProfile.fallbackStations()) {
                if (!priorityChain.contains(fb)) {
                    priorityChain.add(fb);
                }
            }
        }

        List<NearbyStation> stations = nearbyStations == null ? List.of() : nearbyStations;
        boolean sawOccupiedCompatible = false;

        for (int tier = 0; tier < priorityChain.size(); tier++) {
            String candidateStationId = priorityChain.get(tier);
            StationProfile profile = getStationProfile(candidateStationId);
            NearbyStation best = null;
            int bestScore = Integer.MIN_VALUE;

            for (NearbyStation ns : stations) {
                if (ns == null || !matchesStationBlock(candidateStationId, profile, ns.blockId())) {
                    continue;
                }
                if (ns.occupiedWithDifferentItem()) {
                    sawOccupiedCompatible = true;
                    continue; // Never collide with an incompatible active batch.
                }
                int score = (int) Math.round(profile.speedMultiplier() * 100.0);
                if (!ns.busy()) {
                    score += 400;
                }
                if (ns.alreadyLitOrPowered()) {
                    score += 80;
                }
                if (ns.hasFuel()) {
                    score += 40;
                }
                score -= (int) Math.min(200, Math.round(ns.distance() * 20.0));
                if (best == null || score > bestScore
                        || (score == bestScore && Double.compare(ns.distance(), best.distance()) < 0)
                        || (score == bestScore && Double.compare(ns.distance(), best.distance()) == 0
                                && compareCoords(ns, best) < 0)) {
                    best = ns;
                    bestScore = score;
                }
            }

            if (best != null) {
                boolean usedFallback = !candidateStationId.equals(req);
                return new StationRouteDecision(
                        true,
                        req,
                        candidateStationId,
                        profile.category(),
                        best,
                        false,
                        "",
                        usedFallback,
                        profile.inWorldProcessor(),
                        usedFallback ? ("FALLBACK_TO_" + candidateStationId) : "DIRECT_STATION"
                );
            }
        }

        // No compatible idle station in world -> check auto-placeable station item in inventory.
        Map<String, Integer> inv = normalizeInventory(inventoryCounts);
        for (String candidateStationId : priorityChain) {
            StationProfile profile = getStationProfile(candidateStationId);
            if (!profile.canAutoPlaceFromInventory()) {
                continue;
            }
            for (String blockId : profile.blockIds()) {
                if (inv.getOrDefault(blockId, 0) > 0) {
                    boolean usedFallback = !candidateStationId.equals(req);
                    return new StationRouteDecision(
                            true,
                            req,
                            candidateStationId,
                            profile.category(),
                            null,
                            true,
                            blockId,
                            usedFallback,
                            false,
                            "AUTO_PLACE_FROM_INVENTORY"
                    );
                }
            }
        }

        return new StationRouteDecision(
                false,
                req,
                req,
                primaryProfile.category(),
                null,
                false,
                "",
                false,
                primaryProfile.inWorldProcessor(),
                sawOccupiedCompatible ? "ALL_COMPATIBLE_STATIONS_OCCUPIED" : "NO_STATION_AVAILABLE"
        );
    }

    private static boolean matchesStationBlock(String stationId, StationProfile profile, String blockId) {
        String normBlock = normalizeItemId(blockId);
        if (normBlock.isEmpty()) {
            return false;
        }
        if (STATION_CRAFTING_TABLE.equals(stationId) && isCraftingStationBlockId(normBlock)) {
            return true;
        }
        if (profile.blockIds().contains(normBlock)) {
            return true;
        }
        // Match Mekanism tiered factory variants and Create variants by path suffix.
        if (stationId.contains(":") && normBlock.equals(stationId)) {
            return true;
        }
        return false;
    }

    private static int compareCoords(NearbyStation a, NearbyStation b) {
        int c = Integer.compare(a.x(), b.x());
        if (c != 0) {
            return c;
        }
        c = Integer.compare(a.y(), b.y());
        if (c != 0) {
            return c;
        }
        return Integer.compare(a.z(), b.z());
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
        DetailedCraftPlan detailed = planCraftingDetailed(target, count, inv, recipes, null, maxDepth);
        return detailed.toJson();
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
        DetailedCraftPlan detailed = null;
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
            detailed = planCraftingDetailed(target, count, inv, recipes, null, maxDepth);
            CraftPlan plan = detailed.plan();
            if (!plan.feasible() && !allowMissing) {
                JsonObject err = JsonUtil.err("MISSING_MATERIALS",
                        plan.cycleDetected() ? "Plan encountered a cycle or missing materials" : "Missing raw materials");
                err.add("plan", detailed.toJson());
                return err;
            }
            steps = plan.steps();
            if (steps.isEmpty()) {
                JsonObject out = JsonUtil.ok();
                out.addProperty("alreadySatisfied", true);
                out.add("plan", detailed.toJson());
                return out;
            }
        }

        String taskId = "craft-" + TASK_SEQ.getAndIncrement();
        CraftExecuteTask task = new CraftExecuteTask(context, taskId, steps, maxTicks, closeOnFinish);
        tmOpt.get().submit(task);

        JsonObject out = JsonUtil.ok();
        out.addProperty("taskId", taskId);
        out.addProperty("stepCount", steps.size());
        if (detailed != null) {
            out.add("plan", detailed.toJson());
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
            RUN_STONECUTTER_CHILD,
            RUN_SMITHING_CHILD,
            RUN_MACHINE_CHILD,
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
        private int lockWaitTicks;
        private LockLease activeLease;
        private String lastDiag = "";
        private BlockPos tablePos;
        private BlockPos placeSupportPos;
        private String tablePlaceBlockId = "minecraft:crafting_table";
        private SmeltTask smeltChild;
        private StonecutterTask stonecutterChild;
        private SmithingTask smithingChild;
        private MachineRunTask machineChild;
        private final Set<Integer> rejectedSourceSlots = new HashSet<>();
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
                } else if (stonecutterChild != null) {
                    intra = stonecutterChild.progress();
                } else if (smithingChild != null) {
                    intra = smithingChild.progress();
                } else if (machineChild != null) {
                    intra = machineChild.progress();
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
            try {
                if (smeltChild != null && !smeltChild.isDone()) {
                    smeltChild.cancel();
                }
                if (stonecutterChild != null && !stonecutterChild.isDone()) {
                    stonecutterChild.cancel();
                }
                if (smithingChild != null && !smithingChild.isDone()) {
                    smithingChild.cancel();
                }
                if (machineChild != null && !machineChild.isDone()) {
                    machineChild.cancel();
                }
                Minecraft mc = safeMinecraft();
                if (mc != null && mc.player != null && mc.gameMode != null) {
                    cleanupMenu(mc, mc.player.containerMenu, closeOnFinish);
                }
            } finally {
                releaseLease();
                status = Status.CANCELLED;
                error = "Cancelled";
            }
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
            long nowTick = currentWorldTick(mc);
            if (!ensureLease(nowTick)) {
                if (++lockWaitTicks > DEFAULT_INVENTORY_LOCK_TTL_TICKS + 10) {
                    fail(mc, "Timed out waiting for exclusive crafting inventory lease");
                }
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

            try {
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
                    case RUN_STONECUTTER_CHILD -> tickStonecutterChild(mc);
                    case RUN_SMITHING_CHILD -> tickSmithingChild(mc);
                    case RUN_MACHINE_CHILD -> tickMachineChild(mc);
                    case CLEANUP_DONE -> {
                        cleanupMenu(mc, player.containerMenu, closeOnFinish);
                        releaseLease();
                        status = Status.SUCCEEDED;
                    }
                }
            } catch (Throwable t) {
                fail(mc, "Unexpected crafting container error at phase " + phase + ": "
                        + (t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName()));
            }
        }

        private boolean ensureLease(long nowTick) {
            if (activeLease != null) {
                if (GLOBAL_INVENTORY_LOCK.heartbeat(id, activeLease.generation(), nowTick)) {
                    return true;
                }
                activeLease = null;
            }
            Optional<LockLease> acquired = GLOBAL_INVENTORY_LOCK.tryAcquire(
                    id, "craft.execute", nowTick, DEFAULT_INVENTORY_LOCK_TTL_TICKS);
            if (acquired.isPresent()) {
                activeLease = acquired.get();
                lockWaitTicks = 0;
                return true;
            }
            return false;
        }

        private void releaseLease() {
            LockLease lease = activeLease;
            activeLease = null;
            if (lease != null) {
                GLOBAL_INVENTORY_LOCK.release(id, lease.generation());
            } else {
                GLOBAL_INVENTORY_LOCK.forceReleaseOwner(id);
            }
        }

        private void tickStartStep(Minecraft mc, LocalPlayer player) {
            if (stepIndex >= steps.size()) {
                phase = Phase.CLEANUP_DONE;
                return;
            }
            CraftStep step = steps.get(stepIndex);
            rejectedSourceSlots.clear();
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
                        input, neededInput, "", step.station(), null, Math.max(600, maxTicks - ticks), false, false);
                phase = Phase.RUN_SMELT_CHILD;
                return;
            }
            if (step.isStonecutting()) {
                if (player.containerMenu != player.inventoryMenu) {
                    returnCarriedToInventory(mc, player.containerMenu);
                    player.closeContainer();
                    cooldown = 2;
                    return;
                }
                String input = step.ingredientsPerCraft().isEmpty()
                        ? ""
                        : step.ingredientsPerCraft().keySet().iterator().next();
                if (input.isEmpty()) {
                    fail(mc, "Stonecutting step has no input ingredient: " + step.outputItem());
                    return;
                }
                stonecutterChild = new StonecutterTask(context, id + "-stonecut-" + stepIndex,
                        input, step.outputItem(), step.craftTimes(), Math.max(300, maxTicks - ticks), false);
                phase = Phase.RUN_STONECUTTER_CHILD;
                return;
            }
            if (step.isSmithing()) {
                if (player.containerMenu != player.inventoryMenu) {
                    returnCarriedToInventory(mc, player.containerMenu);
                    player.closeContainer();
                    cooldown = 2;
                    return;
                }
                smithingChild = new SmithingTask(context, id + "-smith-" + stepIndex,
                        step, Math.max(300, maxTicks - ticks), false);
                phase = Phase.RUN_SMITHING_CHILD;
                return;
            }
            if (step.isModdedMachine()) {
                if (player.containerMenu != player.inventoryMenu) {
                    returnCarriedToInventory(mc, player.containerMenu);
                    player.closeContainer();
                    cooldown = 2;
                    return;
                }
                String primaryInput = step.ingredientsPerCraft().isEmpty()
                        ? ""
                        : step.ingredientsPerCraft().keySet().iterator().next();
                List<NearbyStation> nearby = scanNearbyStations(mc.level, player.getEyePosition(),
                        STATION_SEARCH_RADIUS, MAX_INTERACT_REACH);
                StationRouteDecision decision = routeStation(step.station(), primaryInput, nearby,
                        readPlayerInventoryCounts());
                if (!decision.found() || decision.selectedStation() == null) {
                    fail(mc, "Station routing failed for " + step.station() + " (" + decision.reason() + ")");
                    return;
                }
                if (decision.inWorldMachine()) {
                    fail(mc, "In-world modded station " + decision.resolvedStation() + " at "
                            + formatPos(decision.selectedStation().toBlockPos())
                            + " requires depot/basin interaction rather than container UI");
                    return;
                }
                StationProfile profile = getStationProfile(decision.resolvedStation());
                int[] inSlots = profile.defaultInputSlotsCopy();
                int[] outSlots = profile.defaultOutputSlotsCopy();
                List<SlotInputSpec> inputSpecs = new ArrayList<>();
                int cursor = 0;
                for (Map.Entry<String, Integer> e : step.ingredientsPerCraft().entrySet()) {
                    if (cursor >= inSlots.length) {
                        break;
                    }
                    int qty = Math.max(1, e.getValue() * step.craftTimes());
                    inputSpecs.add(new SlotInputSpec(inSlots[cursor++], e.getKey(), qty));
                }
                List<Integer> outList = new ArrayList<>(outSlots.length);
                for (int s : outSlots) {
                    outList.add(s);
                }
                machineChild = new MachineRunTask(context, id + "-machine-" + stepIndex,
                        decision.selectedStation().toBlockPos(), inputSpecs, outList,
                        step.outputItem(), Math.max(1, step.totalProduced()),
                        Math.max(400, maxTicks - ticks), false, false);
                phase = Phase.RUN_MACHINE_CHILD;
                return;
            }

            remainingCrafts = step.craftTimes();
            currentBatch = 1;
            resultWaitSwapRetries = 0;
            clearGridAttempts = 0;
            if (step.fits2x2()) {
                if (player.containerMenu != player.inventoryMenu) {
                    returnCarriedToInventory(mc, player.containerMenu);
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

        private void tickStonecutterChild(Minecraft mc) {
            stonecutterChild.tick(mc);
            if (!stonecutterChild.isDone()) {
                return;
            }
            if (stonecutterChild.status() != Status.SUCCEEDED) {
                fail(mc, "Stonecutting step failed: " + stonecutterChild.errorMessage());
                return;
            }
            JsonObject report = new JsonObject();
            report.addProperty("outputItem", steps.get(stepIndex).outputItem());
            report.addProperty("station", STATION_STONECUTTER);
            report.add("stonecutter", stonecutterChild.resultJson());
            stepReports.add(report);
            stonecutterChild = null;
            stepIndex++;
            phase = Phase.START_STEP;
        }

        private void tickSmithingChild(Minecraft mc) {
            smithingChild.tick(mc);
            if (!smithingChild.isDone()) {
                return;
            }
            if (smithingChild.status() != Status.SUCCEEDED) {
                fail(mc, "Smithing step failed: " + smithingChild.errorMessage());
                return;
            }
            JsonObject report = new JsonObject();
            report.addProperty("outputItem", steps.get(stepIndex).outputItem());
            report.addProperty("station", STATION_SMITHING_TABLE);
            report.add("smithing", smithingChild.resultJson());
            stepReports.add(report);
            smithingChild = null;
            stepIndex++;
            phase = Phase.START_STEP;
        }

        private void tickMachineChild(Minecraft mc) {
            machineChild.tick(mc);
            if (!machineChild.isDone()) {
                return;
            }
            if (machineChild.status() != Status.SUCCEEDED) {
                fail(mc, "Modded machine step failed: " + machineChild.errorMessage());
                return;
            }
            JsonObject report = new JsonObject();
            report.addProperty("outputItem", steps.get(stepIndex).outputItem());
            report.addProperty("station", steps.get(stepIndex).station());
            report.add("machine", machineChild.resultJson());
            stepReports.add(report);
            machineChild = null;
            stepIndex++;
            phase = Phase.START_STEP;
        }

        private void tickFindOrPlaceTable(Minecraft mc, LocalPlayer player) {
            List<NearbyStation> nearby = scanNearbyStations(mc.level, player.getEyePosition(),
                    STATION_SEARCH_RADIUS, MAX_INTERACT_REACH);
            StationRouteDecision decision = routeStation(
                    STATION_CRAFTING_TABLE, "", nearby, readPlayerInventoryCounts());
            if (decision.found() && decision.selectedStation() != null) {
                tablePos = decision.selectedStation().toBlockPos();
                phase = Phase.OPEN_TABLE;
                return;
            }
            if (decision.shouldAutoPlace() && !decision.autoPlaceItemId().isEmpty()) {
                BlockPos placeTarget = findPlaceableSpot(mc.level, player);
                if (placeTarget == null) {
                    fail(mc, "No unobstructed solid spot near player to place " + decision.autoPlaceItemId());
                    return;
                }
                tablePlaceBlockId = decision.autoPlaceItemId();
                tablePos = placeTarget;
                placeSupportPos = placeTarget.below();
                phase = Phase.PLACE_TABLE;
                return;
            }
            fail(mc, "No minecraft:crafting_table or crafting terminal within reach and none in inventory");
        }

        private void tickPlaceTable(Minecraft mc, LocalPlayer player) {
            if (player.containerMenu != player.inventoryMenu) {
                player.closeContainer();
                cooldown = 2;
                return;
            }
            boolean placed = tryPlaceBlock(context, mc, player, tablePlaceBlockId, tablePos, placeSupportPos);
            if (!placed) {
                // Retry once after swap settles
                if (++waitTicks < SWAP_WAIT_TICKS + 3) {
                    cooldown = 1;
                    return;
                }
                fail(mc, "Failed to place " + tablePlaceBlockId + " at " + formatPos(tablePos));
                return;
            }
            waitTicks = 0;
            phase = Phase.WAIT_TABLE_BLOCK;
            cooldown = PLACE_WAIT_TICKS;
        }

        private void tickWaitTableBlock(Minecraft mc, LocalPlayer player) {
            if (isCraftingStationBlockId(blockIdAt(mc.level, tablePos))) {
                waitTicks = 0;
                phase = Phase.OPEN_TABLE;
                return;
            }
            if (++waitTicks > 15) {
                fail(mc, "Placed " + tablePlaceBlockId + " did not appear at " + formatPos(tablePos));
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
            int attemptedSrcSlot = -1;
            if (menu.getCarried().isEmpty() && targetSlot < menu.slots.size()
                    && (menu.getSlot(targetSlot).getItem().isEmpty()
                    || matchesIngredientToken(neededItem, itemId(menu.getSlot(targetSlot).getItem())))) {
                int srcSlot = findMenuPlayerSlot(menu, player.getInventory(), neededItem, player, rejectedSourceSlots);
                if (srcSlot < 0 && !rejectedSourceSlots.isEmpty()) {
                    rejectedSourceSlots.clear();
                    srcSlot = findMenuPlayerSlot(menu, player.getInventory(), neededItem, player, rejectedSourceSlots);
                }
                if (srcSlot >= 0) {
                    attemptedSrcSlot = srcSlot;
                    mc.gameMode.handleContainerInput(menu.containerId, srcSlot, 0, ContainerInput.PICKUP, player);
                    issuedPickup = true;
                    pickupAttempts++;
                    if (menu.getCarried().isEmpty()) {
                        // Slot rejected pickup (e.g. locked slot) -> skip it on next tick.
                        rejectedSourceSlots.add(attemptedSrcSlot);
                    }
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
            try {
                if (mc != null && mc.player != null && mc.gameMode != null) {
                    cleanupMenu(mc, mc.player.containerMenu, closeOnFinish);
                }
            } finally {
                releaseLease();
                status = Status.FAILED;
                error = reason;
            }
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
        private final boolean manageLock;

        private Status status = Status.RUNNING;
        private String error = "";
        private Phase phase = Phase.FIND_OR_PLACE_STATION;
        private int ticks;
        private int cooldown;
        private int waitTicks;
        private int lockWaitTicks;
        private LockLease activeLease;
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
            this(context, id, inputItem, count, requestedFuel, requestedStation,
                    explicitPos, maxTicks, closeOnFinish, true);
        }

        SmeltTask(
                MindContext context,
                String id,
                String inputItem,
                int count,
                String requestedFuel,
                String requestedStation,
                BlockPos explicitPos,
                int maxTicks,
                boolean closeOnFinish,
                boolean manageLock) {
            this.context = context;
            this.id = id;
            this.inputItem = inputItem;
            this.count = Math.max(1, count);
            this.requestedFuel = requestedFuel == null ? "" : requestedFuel;
            this.requestedStation = (requestedStation == null || requestedStation.isBlank()) ? "auto" : requestedStation;
            this.explicitPos = explicitPos;
            this.maxTicks = maxTicks;
            this.closeOnFinish = closeOnFinish;
            this.manageLock = manageLock;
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
            try {
                Minecraft mc = safeMinecraft();
                if (mc != null && mc.player != null && mc.gameMode != null) {
                    returnCarriedToInventory(mc, mc.player.containerMenu);
                    if (closeOnFinish && mc.player.containerMenu != mc.player.inventoryMenu) {
                        mc.player.closeContainer();
                    }
                }
            } finally {
                releaseLease();
                status = Status.CANCELLED;
                error = "Cancelled";
            }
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
            if (manageLock && !ensureLease(currentWorldTick(mc))) {
                if (++lockWaitTicks > DEFAULT_INVENTORY_LOCK_TTL_TICKS + 10) {
                    fail(mc, "Timed out waiting for exclusive smelting inventory lease");
                }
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

            try {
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
                        releaseLease();
                        status = Status.SUCCEEDED;
                    }
                }
            } catch (Throwable t) {
                fail(mc, "Unexpected smelting container error at phase " + phase + ": "
                        + (t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName()));
            }
        }

        private boolean ensureLease(long nowTick) {
            if (activeLease != null) {
                if (GLOBAL_INVENTORY_LOCK.heartbeat(id, activeLease.generation(), nowTick)) {
                    return true;
                }
                activeLease = null;
            }
            Optional<LockLease> acquired = GLOBAL_INVENTORY_LOCK.tryAcquire(
                    id, "craft.smelt", nowTick, DEFAULT_INVENTORY_LOCK_TTL_TICKS);
            if (acquired.isPresent()) {
                activeLease = acquired.get();
                lockWaitTicks = 0;
                return true;
            }
            return false;
        }

        private void releaseLease() {
            if (!manageLock) {
                return;
            }
            LockLease lease = activeLease;
            activeLease = null;
            if (lease != null) {
                GLOBAL_INVENTORY_LOCK.release(id, lease.generation());
            } else {
                GLOBAL_INVENTORY_LOCK.forceReleaseOwner(id);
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
            List<NearbyStation> nearby = scanNearbyStations(mc.level, player.getEyePosition(),
                    STATION_SEARCH_RADIUS, MAX_INTERACT_REACH);
            StationRouteDecision decision = routeStation(
                    requestedStation, inputItem, nearby, readPlayerInventoryCounts());
            if (decision.found() && decision.selectedStation() != null
                    && isFurnaceStation(decision.resolvedStation())) {
                stationPos = decision.selectedStation().toBlockPos();
                resolvedStation = stripNamespace(decision.selectedStation().blockId());
                phase = Phase.OPEN_STATION;
                return;
            }
            if (decision.shouldAutoPlace() && !decision.autoPlaceItemId().isEmpty()
                    && isFurnaceStation(decision.resolvedStation())) {
                BlockPos spot = findPlaceableSpot(mc.level, player);
                if (spot == null) {
                    fail(mc, "No unobstructed solid spot to place " + decision.autoPlaceItemId());
                    return;
                }
                resolvedStation = stripNamespace(decision.autoPlaceItemId());
                stationPos = spot;
                placeSupportPos = spot.below();
                phase = Phase.PLACE_STATION;
                return;
            }
            fail(mc, "No " + requestedStation + " within reach and none in inventory (" + decision.reason() + ")");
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
            try {
                if (mc != null && mc.player != null && mc.gameMode != null) {
                    returnCarriedToInventory(mc, mc.player.containerMenu);
                    if (closeOnFinish && mc.player.containerMenu != mc.player.inventoryMenu) {
                        mc.player.closeContainer();
                    }
                }
            } finally {
                releaseLease();
                status = Status.FAILED;
                error = reason;
            }
        }
    }

    // -------------------------------------------------------------------------
    // Live MindTask: stonecutter automation (MC 26.4 StonecutterMenu)
    // -------------------------------------------------------------------------

    private static final class StonecutterTask implements MindTask {
        private enum Phase {
            FIND_OR_PLACE,
            PLACE_STATION,
            WAIT_STATION_BLOCK,
            OPEN_STATION,
            WAIT_MENU,
            LOAD_INPUT,
            SELECT_RECIPE,
            TAKE_RESULT,
            DONE
        }

        private final MindContext context;
        private final String id;
        private final String inputItem;
        private final String outputItem;
        private final int count;
        private final int maxTicks;
        private final boolean closeOnFinish;

        private Status status = Status.RUNNING;
        private String error = "";
        private Phase phase = Phase.FIND_OR_PLACE;
        private int ticks;
        private int cooldown;
        private int waitTicks;
        private int collected;
        private BlockPos stationPos;
        private BlockPos supportPos;

        StonecutterTask(
                MindContext context,
                String id,
                String inputItem,
                String outputItem,
                int count,
                int maxTicks,
                boolean closeOnFinish) {
            this.context = context;
            this.id = id;
            this.inputItem = normalizeItemId(inputItem);
            this.outputItem = normalizeItemId(outputItem);
            this.count = Math.max(1, count);
            this.maxTicks = maxTicks;
            this.closeOnFinish = closeOnFinish;
        }

        @Override
        public String id() {
            return id;
        }

        @Override
        public String type() {
            return "craft.stonecutter";
        }

        @Override
        public Status status() {
            return status;
        }

        @Override
        public double progress() {
            return status == Status.SUCCEEDED ? 1.0 : Math.min(0.95, (double) collected / count);
        }

        @Override
        public String errorMessage() {
            return error;
        }

        @Override
        public JsonObject resultJson() {
            JsonObject o = new JsonObject();
            o.addProperty("inputItem", inputItem);
            o.addProperty("outputItem", outputItem);
            o.addProperty("requestedCount", count);
            o.addProperty("collected", collected);
            o.addProperty("phase", phase.name());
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
                fail(mc, "Stonecutter timed out after " + maxTicks + " ticks at phase " + phase);
                return;
            }
            if (cooldown > 0) {
                cooldown--;
                return;
            }
            LocalPlayer player = mc.player;
            switch (phase) {
                case FIND_OR_PLACE -> {
                    if (player.containerMenu instanceof StonecutterMenu) {
                        phase = Phase.LOAD_INPUT;
                        return;
                    }
                    List<NearbyStation> nearby = scanNearbyStations(mc.level, player.getEyePosition(),
                            STATION_SEARCH_RADIUS, MAX_INTERACT_REACH);
                    StationRouteDecision decision = routeStation(
                            STATION_STONECUTTER, inputItem, nearby, readPlayerInventoryCounts());
                    if (decision.found() && decision.selectedStation() != null) {
                        stationPos = decision.selectedStation().toBlockPos();
                        phase = Phase.OPEN_STATION;
                        return;
                    }
                    if (decision.shouldAutoPlace()) {
                        BlockPos spot = findPlaceableSpot(mc.level, player);
                        if (spot == null) {
                            fail(mc, "No unobstructed solid spot to place minecraft:stonecutter");
                            return;
                        }
                        stationPos = spot;
                        supportPos = spot.below();
                        phase = Phase.PLACE_STATION;
                        return;
                    }
                    fail(mc, "No minecraft:stonecutter within reach and none in inventory");
                }
                case PLACE_STATION -> {
                    if (player.containerMenu != player.inventoryMenu) {
                        player.closeContainer();
                        cooldown = 2;
                        return;
                    }
                    if (!tryPlaceBlock(context, mc, player, "minecraft:stonecutter", stationPos, supportPos)) {
                        if (++waitTicks < SWAP_WAIT_TICKS + 3) {
                            cooldown = 1;
                            return;
                        }
                        fail(mc, "Failed to place minecraft:stonecutter at " + formatPos(stationPos));
                        return;
                    }
                    waitTicks = 0;
                    phase = Phase.WAIT_STATION_BLOCK;
                    cooldown = PLACE_WAIT_TICKS;
                }
                case WAIT_STATION_BLOCK -> {
                    if (blockIdAt(mc.level, stationPos).equals("minecraft:stonecutter")) {
                        waitTicks = 0;
                        phase = Phase.OPEN_STATION;
                        return;
                    }
                    if (++waitTicks > 15) {
                        fail(mc, "Placed minecraft:stonecutter did not appear at " + formatPos(stationPos));
                    }
                }
                case OPEN_STATION -> {
                    if (!tryInteractBlock(context, mc, player, stationPos)) {
                        fail(mc, "Failed to interact with stonecutter at " + formatPos(stationPos));
                        return;
                    }
                    waitTicks = 0;
                    phase = Phase.WAIT_MENU;
                }
                case WAIT_MENU -> {
                    if (player.containerMenu instanceof StonecutterMenu) {
                        waitTicks = 0;
                        phase = Phase.LOAD_INPUT;
                        return;
                    }
                    if (++waitTicks > OPEN_WAIT_TICKS) {
                        fail(mc, "Timed out waiting for StonecutterMenu at " + formatPos(stationPos));
                    }
                }
                case LOAD_INPUT -> {
                    if (!(player.containerMenu instanceof StonecutterMenu menu)) {
                        fail(mc, "StonecutterMenu closed unexpectedly");
                        return;
                    }
                    int want = Math.min(count - collected, 64);
                    boolean done = stepPlaceItemsIntoSlot(mc, menu, StonecutterMenu.INPUT_SLOT, inputItem, want);
                    if (!done) {
                        int avail = countMenuPlayerItem(menu, player.getInventory(), inputItem, player)
                                + (itemId(menu.getCarried()).equals(inputItem) ? menu.getCarried().getCount() : 0)
                                + menu.getSlot(StonecutterMenu.INPUT_SLOT).getItem().getCount();
                        if (avail == 0) {
                            fail(mc, "Missing stonecutter input: " + inputItem);
                            return;
                        }
                        cooldown = CLICK_COOLDOWN_TICKS;
                        return;
                    }
                    returnCarriedToInventory(mc, menu);
                    phase = Phase.SELECT_RECIPE;
                    cooldown = CLICK_COOLDOWN_TICKS;
                }
                case SELECT_RECIPE -> {
                    if (!(player.containerMenu instanceof StonecutterMenu menu)) {
                        fail(mc, "StonecutterMenu closed unexpectedly");
                        return;
                    }
                    ContextMap ctx = SlotDisplayContext.fromLevel(mc.level);
                    List<SelectableRecipe.SingleInputEntry<StonecutterRecipe>> entries =
                            menu.getVisibleRecipes().entries();
                    int matchIdx = -1;
                    for (int i = 0; i < entries.size(); i++) {
                        try {
                            ItemStack st = entries.get(i).recipe().optionDisplay().resolveForFirstStack(ctx);
                            if (st != null && !st.isEmpty() && itemId(st).equals(outputItem)) {
                                matchIdx = i;
                                break;
                            }
                        } catch (Throwable ignored) {
                        }
                    }
                    if (matchIdx < 0) {
                        fail(mc, "No stonecutter recipe producing " + outputItem + " from " + inputItem);
                        return;
                    }
                    mc.gameMode.handleInventoryButtonClick(menu.containerId, matchIdx);
                    waitTicks = 0;
                    phase = Phase.TAKE_RESULT;
                    cooldown = CLICK_COOLDOWN_TICKS;
                }
                case TAKE_RESULT -> {
                    if (!(player.containerMenu instanceof StonecutterMenu menu)) {
                        fail(mc, "StonecutterMenu closed unexpectedly");
                        return;
                    }
                    ItemStack out = menu.getSlot(StonecutterMenu.RESULT_SLOT).getItem();
                    if (out.isEmpty()) {
                        if (++waitTicks > RESULT_SYNC_WAIT_TICKS) {
                            fail(mc, "Stonecutter result slot stayed empty for " + outputItem);
                        }
                        return;
                    }
                    mc.gameMode.handleContainerInput(menu.containerId, StonecutterMenu.RESULT_SLOT, 0,
                            ContainerInput.QUICK_MOVE, player);
                    collected = count;
                    phase = Phase.DONE;
                    cooldown = RESULT_COLLECT_SYNC_TICKS;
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
    }

    // -------------------------------------------------------------------------
    // Live MindTask: smithing table automation (MC 26.4 SmithingMenu)
    // -------------------------------------------------------------------------

    private static final class SmithingTask implements MindTask {
        private enum Phase {
            FIND_OR_PLACE,
            PLACE_STATION,
            WAIT_STATION_BLOCK,
            OPEN_STATION,
            WAIT_MENU,
            LOAD_SLOTS,
            TAKE_RESULT,
            DONE
        }

        private final MindContext context;
        private final String id;
        private final CraftStep step;
        private final int maxTicks;
        private final boolean closeOnFinish;

        private Status status = Status.RUNNING;
        private String error = "";
        private Phase phase = Phase.FIND_OR_PLACE;
        private int ticks;
        private int cooldown;
        private int waitTicks;
        private int slotCursor;
        private BlockPos stationPos;
        private BlockPos supportPos;
        private final List<SlotInputSpec> smithSlots;

        SmithingTask(
                MindContext context,
                String id,
                CraftStep step,
                int maxTicks,
                boolean closeOnFinish) {
            this.context = context;
            this.id = id;
            this.step = step;
            this.maxTicks = maxTicks;
            this.closeOnFinish = closeOnFinish;
            this.smithSlots = resolveSmithingSlotSpecs(step);
        }

        private static List<SlotInputSpec> resolveSmithingSlotSpecs(CraftStep step) {
            List<SlotInputSpec> specs = new ArrayList<>(3);
            int times = Math.max(1, step.craftTimes());
            if (step.gridSlots().size() >= 3) {
                String tpl = normalizeOptionalItemId(step.gridSlots().get(0));
                String base = normalizeOptionalItemId(step.gridSlots().get(1));
                String add = normalizeOptionalItemId(step.gridSlots().get(2));
                if (!tpl.isEmpty()) {
                    specs.add(new SlotInputSpec(SmithingMenu.TEMPLATE_SLOT, tpl, times));
                }
                if (!base.isEmpty()) {
                    specs.add(new SlotInputSpec(SmithingMenu.BASE_SLOT, base, times));
                }
                if (!add.isEmpty()) {
                    specs.add(new SlotInputSpec(SmithingMenu.ADDITIONAL_SLOT, add, times));
                }
                return specs;
            }
            // Heuristic assignment from unordered ingredients map
            String tpl = "";
            String base = "";
            String add = "";
            for (String item : step.ingredientsPerCraft().keySet()) {
                if (tpl.isEmpty() && (item.contains("template") || item.contains("smithing"))) {
                    tpl = item;
                } else if (add.isEmpty() && (item.endsWith("_ingot") || item.endsWith("_crystal")
                        || item.endsWith("_shard") || item.endsWith("_dust") || item.endsWith("diamond"))) {
                    add = item;
                } else if (base.isEmpty()) {
                    base = item;
                } else if (add.isEmpty()) {
                    add = item;
                } else if (tpl.isEmpty()) {
                    tpl = item;
                }
            }
            if (!tpl.isEmpty()) {
                specs.add(new SlotInputSpec(SmithingMenu.TEMPLATE_SLOT, tpl, times));
            }
            if (!base.isEmpty()) {
                specs.add(new SlotInputSpec(SmithingMenu.BASE_SLOT, base, times));
            }
            if (!add.isEmpty()) {
                specs.add(new SlotInputSpec(SmithingMenu.ADDITIONAL_SLOT, add, times));
            }
            return specs;
        }

        @Override
        public String id() {
            return id;
        }

        @Override
        public String type() {
            return "craft.smithing";
        }

        @Override
        public Status status() {
            return status;
        }

        @Override
        public double progress() {
            return status == Status.SUCCEEDED ? 1.0
                    : Math.min(0.95, smithSlots.isEmpty() ? 0.5 : (double) slotCursor / (smithSlots.size() + 1));
        }

        @Override
        public String errorMessage() {
            return error;
        }

        @Override
        public JsonObject resultJson() {
            JsonObject o = new JsonObject();
            o.addProperty("outputItem", step.outputItem());
            o.addProperty("phase", phase.name());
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
                fail(mc, "Smithing timed out after " + maxTicks + " ticks at phase " + phase);
                return;
            }
            if (cooldown > 0) {
                cooldown--;
                return;
            }
            LocalPlayer player = mc.player;
            switch (phase) {
                case FIND_OR_PLACE -> {
                    if (player.containerMenu instanceof SmithingMenu) {
                        phase = Phase.LOAD_SLOTS;
                        return;
                    }
                    List<NearbyStation> nearby = scanNearbyStations(mc.level, player.getEyePosition(),
                            STATION_SEARCH_RADIUS, MAX_INTERACT_REACH);
                    StationRouteDecision decision = routeStation(
                            STATION_SMITHING_TABLE, "", nearby, readPlayerInventoryCounts());
                    if (decision.found() && decision.selectedStation() != null) {
                        stationPos = decision.selectedStation().toBlockPos();
                        phase = Phase.OPEN_STATION;
                        return;
                    }
                    if (decision.shouldAutoPlace()) {
                        BlockPos spot = findPlaceableSpot(mc.level, player);
                        if (spot == null) {
                            fail(mc, "No unobstructed solid spot to place minecraft:smithing_table");
                            return;
                        }
                        stationPos = spot;
                        supportPos = spot.below();
                        phase = Phase.PLACE_STATION;
                        return;
                    }
                    fail(mc, "No minecraft:smithing_table within reach and none in inventory");
                }
                case PLACE_STATION -> {
                    if (player.containerMenu != player.inventoryMenu) {
                        player.closeContainer();
                        cooldown = 2;
                        return;
                    }
                    if (!tryPlaceBlock(context, mc, player, "minecraft:smithing_table", stationPos, supportPos)) {
                        if (++waitTicks < SWAP_WAIT_TICKS + 3) {
                            cooldown = 1;
                            return;
                        }
                        fail(mc, "Failed to place minecraft:smithing_table at " + formatPos(stationPos));
                        return;
                    }
                    waitTicks = 0;
                    phase = Phase.WAIT_STATION_BLOCK;
                    cooldown = PLACE_WAIT_TICKS;
                }
                case WAIT_STATION_BLOCK -> {
                    if (blockIdAt(mc.level, stationPos).equals("minecraft:smithing_table")) {
                        waitTicks = 0;
                        phase = Phase.OPEN_STATION;
                        return;
                    }
                    if (++waitTicks > 15) {
                        fail(mc, "Placed minecraft:smithing_table did not appear at " + formatPos(stationPos));
                    }
                }
                case OPEN_STATION -> {
                    if (!tryInteractBlock(context, mc, player, stationPos)) {
                        fail(mc, "Failed to interact with smithing_table at " + formatPos(stationPos));
                        return;
                    }
                    waitTicks = 0;
                    phase = Phase.WAIT_MENU;
                }
                case WAIT_MENU -> {
                    if (player.containerMenu instanceof SmithingMenu) {
                        waitTicks = 0;
                        slotCursor = 0;
                        phase = Phase.LOAD_SLOTS;
                        return;
                    }
                    if (++waitTicks > OPEN_WAIT_TICKS) {
                        fail(mc, "Timed out waiting for SmithingMenu at " + formatPos(stationPos));
                    }
                }
                case LOAD_SLOTS -> {
                    if (!(player.containerMenu instanceof SmithingMenu menu)) {
                        fail(mc, "SmithingMenu closed unexpectedly");
                        return;
                    }
                    if (slotCursor >= smithSlots.size()) {
                        returnCarriedToInventory(mc, menu);
                        waitTicks = 0;
                        phase = Phase.TAKE_RESULT;
                        return;
                    }
                    SlotInputSpec spec = smithSlots.get(slotCursor);
                    boolean done = stepPlaceItemsIntoSlot(mc, menu, spec.slotIndex(), spec.itemId(), spec.count());
                    if (!done) {
                        int avail = countMenuPlayerItem(menu, player.getInventory(), spec.itemId(), player)
                                + (itemId(menu.getCarried()).equals(spec.itemId()) ? menu.getCarried().getCount() : 0)
                                + menu.getSlot(spec.slotIndex()).getItem().getCount();
                        if (avail < spec.count()) {
                            fail(mc, "Missing smithing ingredient " + spec.itemId());
                            return;
                        }
                        cooldown = CLICK_COOLDOWN_TICKS;
                        return;
                    }
                    returnCarriedToInventory(mc, menu);
                    slotCursor++;
                    cooldown = CLICK_COOLDOWN_TICKS;
                }
                case TAKE_RESULT -> {
                    if (!(player.containerMenu instanceof SmithingMenu menu)) {
                        fail(mc, "SmithingMenu closed unexpectedly");
                        return;
                    }
                    ItemStack out = menu.getSlot(SmithingMenu.RESULT_SLOT).getItem();
                    if (out.isEmpty()) {
                        if (++waitTicks > RESULT_SYNC_WAIT_TICKS) {
                            fail(mc, "Smithing result slot stayed empty for " + step.outputItem());
                        }
                        return;
                    }
                    mc.gameMode.handleContainerInput(menu.containerId, SmithingMenu.RESULT_SLOT, 0,
                            ContainerInput.QUICK_MOVE, player);
                    phase = Phase.DONE;
                    cooldown = RESULT_COLLECT_SYNC_TICKS;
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
        private final boolean manageLock;

        private Status status = Status.RUNNING;
        private String error = "";
        private Phase phase = Phase.OPEN_MACHINE;
        private int ticks;
        private int cooldown;
        private int waitTicks;
        private int lockWaitTicks;
        private LockLease activeLease;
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
            this(context, id, pos, inputSpecs, outputSlots, expectedOutputItem,
                    expectedMinDelta, maxTicks, closeOnFinish, true);
        }

        MachineRunTask(
                MindContext context,
                String id,
                BlockPos pos,
                List<SlotInputSpec> inputSpecs,
                List<Integer> outputSlots,
                String expectedOutputItem,
                int expectedMinDelta,
                int maxTicks,
                boolean closeOnFinish,
                boolean manageLock) {
            this.context = context;
            this.id = id;
            this.pos = pos;
            this.inputSpecs = List.copyOf(inputSpecs != null ? inputSpecs : List.of());
            this.outputSlots = List.copyOf(outputSlots != null ? outputSlots : List.of());
            this.expectedOutputItem = expectedOutputItem == null ? "" : expectedOutputItem;
            this.expectedMinDelta = Math.max(1, expectedMinDelta);
            this.maxTicks = maxTicks;
            this.closeOnFinish = closeOnFinish;
            this.manageLock = manageLock;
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
            try {
                Minecraft mc = safeMinecraft();
                if (mc != null && mc.player != null && mc.gameMode != null) {
                    returnCarriedToInventory(mc, mc.player.containerMenu);
                    if (closeOnFinish && mc.player.containerMenu != mc.player.inventoryMenu) {
                        mc.player.closeContainer();
                    }
                }
            } finally {
                releaseLease();
                status = Status.CANCELLED;
                error = "Cancelled";
            }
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
            if (manageLock && !ensureLease(currentWorldTick(mc))) {
                if (++lockWaitTicks > DEFAULT_INVENTORY_LOCK_TTL_TICKS + 10) {
                    fail(mc, "Timed out waiting for exclusive machine inventory lease");
                }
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

            try {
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
                        releaseLease();
                        status = Status.SUCCEEDED;
                    }
                }
            } catch (Throwable t) {
                fail(mc, "Unexpected machine container error at phase " + phase + ": "
                        + (t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName()));
            }
        }

        private boolean ensureLease(long nowTick) {
            if (activeLease != null) {
                if (GLOBAL_INVENTORY_LOCK.heartbeat(id, activeLease.generation(), nowTick)) {
                    return true;
                }
                activeLease = null;
            }
            Optional<LockLease> acquired = GLOBAL_INVENTORY_LOCK.tryAcquire(
                    id, "craft.machine_run", nowTick, DEFAULT_INVENTORY_LOCK_TTL_TICKS);
            if (acquired.isPresent()) {
                activeLease = acquired.get();
                lockWaitTicks = 0;
                return true;
            }
            return false;
        }

        private void releaseLease() {
            if (!manageLock) {
                return;
            }
            LockLease lease = activeLease;
            activeLease = null;
            if (lease != null) {
                GLOBAL_INVENTORY_LOCK.release(id, lease.generation());
            } else {
                GLOBAL_INVENTORY_LOCK.forceReleaseOwner(id);
            }
        }

        private void fail(Minecraft mc, String reason) {
            try {
                if (mc != null && mc.player != null && mc.gameMode != null) {
                    returnCarriedToInventory(mc, mc.player.containerMenu);
                    if (closeOnFinish && mc.player.containerMenu != mc.player.inventoryMenu) {
                        mc.player.closeContainer();
                    }
                }
            } finally {
                releaseLease();
                status = Status.FAILED;
                error = reason;
            }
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
        int maxClicks = Inventory.INVENTORY_SIZE + 4;
        int clicks = 0;

        // Prefer merging into an existing matching non-full player slot first, skipping any frozen/locked slot.
        for (Slot slot : menu.slots) {
            if (clicks >= maxClicks) {
                break;
            }
            if (!isPlayerBackpackSlot(slot, inv) || !slot.mayPlace(menu.getCarried())) {
                continue;
            }
            ItemStack st = slot.getItem();
            if (!st.isEmpty() && !isAgeLocked(mc.player, st)
                    && itemId(st).equals(carriedId) && st.getCount() < st.getMaxStackSize()) {
                int before = menu.getCarried().getCount();
                mc.gameMode.handleContainerInput(menu.containerId, slot.index, 0, ContainerInput.PICKUP, mc.player);
                clicks++;
                if (menu.getCarried().isEmpty()) {
                    return true;
                }
                if (menu.getCarried().getCount() >= before) {
                    continue; // Skip locked/frozen slot and keep scanning unlocked slots.
                }
            }
        }
        // Otherwise place into first empty unlocked player inventory slot.
        for (Slot slot : menu.slots) {
            if (clicks >= maxClicks) {
                break;
            }
            if (!isPlayerBackpackSlot(slot, inv) || !slot.mayPlace(menu.getCarried())) {
                continue;
            }
            if (!slot.hasItem()) {
                mc.gameMode.handleContainerInput(menu.containerId, slot.index, 0, ContainerInput.PICKUP, mc.player);
                clicks++;
                if (menu.getCarried().isEmpty()) {
                    return true;
                }
            }
        }
        return menu.getCarried().isEmpty();
    }

    private static boolean isPlayerBackpackSlot(Slot slot, Inventory inv) {
        if (slot == null || slot.container != inv) {
            return false;
        }
        int cs = slot.getContainerSlot();
        return cs >= 0 && cs < Inventory.INVENTORY_SIZE;
    }

    private static int findMenuPlayerSlot(AbstractContainerMenu menu, Inventory inv, String neededItem) {
        return findMenuPlayerSlot(menu, inv, neededItem, null, null);
    }

    private static int findMenuPlayerSlot(AbstractContainerMenu menu, Inventory inv, String neededItem, Player player) {
        return findMenuPlayerSlot(menu, inv, neededItem, player, null);
    }

    private static int findMenuPlayerSlot(
            AbstractContainerMenu menu,
            Inventory inv,
            String neededItem,
            Player player,
            Set<Integer> excludedMenuSlots) {
        for (Slot slot : menu.slots) {
            if (!isPlayerBackpackSlot(slot, inv)) {
                continue;
            }
            if (excludedMenuSlots != null && excludedMenuSlots.contains(slot.index)) {
                continue;
            }
            ItemStack st = slot.getItem();
            if (!st.isEmpty() && matchesIngredientToken(neededItem, itemId(st))
                    && (player == null || (!isAgeLocked(player, st) && slot.mayPickup(player)))) {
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

    private static List<NearbyStation> scanNearbyStations(
            Level level,
            Vec3 eyePos,
            int radius,
            double maxReach) {
        BlockPos center = BlockPos.containing(eyePos);
        List<NearbyStation> found = new ArrayList<>();
        double maxReachSq = maxReach * maxReach;
        for (int dx = -radius; dx <= radius; dx++) {
            for (int dy = -radius; dy <= radius; dy++) {
                for (int dz = -radius; dz <= radius; dz++) {
                    BlockPos p = center.offset(dx, dy, dz);
                    double distSq = eyePos.distanceToSqr(Vec3.atCenterOf(p));
                    if (distSq > maxReachSq) {
                        continue;
                    }
                    String bid = blockIdAt(level, p);
                    if (bid.isEmpty() || "minecraft:air".equals(bid) || "minecraft:stone".equals(bid)
                            || "minecraft:dirt".equals(bid) || "minecraft:grass_block".equals(bid)) {
                        continue;
                    }
                    if (isKnownStationBlock(bid)) {
                        found.add(new NearbyStation(
                                p.getX(), p.getY(), p.getZ(), bid, Math.sqrt(distSq),
                                false, false, false, false));
                    }
                }
            }
        }
        return found;
    }

    private static boolean isKnownStationBlock(String blockId) {
        if (isCraftingStationBlockId(blockId)) {
            return true;
        }
        for (StationProfile profile : STATION_PROFILES.values()) {
            if (profile.blockIds().contains(blockId)) {
                return true;
            }
        }
        return blockId.startsWith("create:") || blockId.startsWith("mekanism:") || blockId.startsWith("ae2:");
    }

    private static long currentWorldTick(Minecraft mc) {
        if (mc != null && mc.level != null) {
            return mc.level.getGameTime();
        }
        return LOCK_TICK_FALLBACK.getAndIncrement();
    }

    private static String normalizeStation(
            String station,
            int gridWidth,
            int gridHeight,
            int gridLen,
            Map<String, Integer> ingredients) {
        if (station != null && !station.isBlank()) {
            String resolved = resolveStationId(station);
            if (!resolved.isEmpty()) {
                return resolved;
            }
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
        String s = resolveStationId(station);
        return STATION_FURNACE.equals(s) || STATION_SMOKER.equals(s) || STATION_BLAST_FURNACE.equals(s);
    }

    private static boolean isNonGridStation(String station) {
        if (station == null || station.isBlank()) {
            return false;
        }
        String s = resolveStationId(station);
        return STATION_STONECUTTER.equals(s) || STATION_SMITHING_TABLE.equals(s) || isModdedStationId(s);
    }

    public static boolean isModdedStationId(String station) {
        if (station == null || station.isBlank()) {
            return false;
        }
        String s = resolveStationId(station);
        return s.contains(":") && !s.startsWith("minecraft:");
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
