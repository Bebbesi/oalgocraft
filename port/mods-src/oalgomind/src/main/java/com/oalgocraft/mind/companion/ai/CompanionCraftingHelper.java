package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.lang.ref.WeakReference;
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
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.context.ContextMap;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.crafting.AbstractCookingRecipe;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.item.crafting.PlacementInfo;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeManager;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.item.crafting.ShapedRecipe;
import net.minecraft.world.item.crafting.SingleItemRecipe;
import net.minecraft.world.item.crafting.SmithingRecipe;
import net.minecraft.world.item.crafting.StonecutterRecipe;
import net.minecraft.world.item.crafting.display.RecipeDisplay;
import net.minecraft.world.item.crafting.display.SlotDisplayContext;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.AbstractFurnaceBlockEntity;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Server-side recursive multi-step crafting helper using MC 26.4 {@link ServerLevel#recipeAccess()}
 * ({@link RecipeManager}), dynamic tag/alternative ingredient expansion (supporting modded logs,
 * planks, wool, stones, and intermediate modded crafting chains), and exact inventory consumption.
 * <p>
 * Planning helpers ({@link #planMultiStep}, {@link #defaultBasicRecipes}) are pure Java and
 * unit-testable without booting Minecraft.
 */
public final class CompanionCraftingHelper {
    public static final int DEFAULT_MAX_DEPTH = 16;
    public static final int DEFAULT_STORAGE_RADIUS = 16;
    public static final long DEFAULT_LOCK_TTL_MS = 15_000L;
    private static final int TABLE_SEARCH_RADIUS = 10;
    private static final int STATION_SEARCH_RADIUS = 10;
    private static final int SMELT_SEARCH_RADIUS = 12;
    private static final int MAX_SERVER_BFS_DEPTH = 4;
    private static final int MAX_DAG_MEMO_ENTRIES = 4096;
    private static final int[] EMPTY_INT_ARRAY = new int[0];

    // Per-companion fenced inventory locks with automatic TTL stale-lock reaping.
    private static final AtomicLong COMPANION_LOCK_GEN = new AtomicLong(1L);
    private static final AtomicLong COMPANION_STALE_REAPS = new AtomicLong(0L);
    private static final ConcurrentHashMap<UUID, CompanionLockEntry> COMPANION_LOCKS = new ConcurrentHashMap<>();

    // Weakly-referenced RecipeManager output index cache (auto-invalidates on /reload).
    private static volatile CachedRecipeIndex cachedServerIndex;

    private static final Map<String, String> STATION_NORMALIZE_MAP = buildStationNormalizeMap();
    private static final Map<String, Set<String>> STATION_BLOCK_IDS = buildStationBlockIds();

    private static final List<String> PREFERRED_FUELS = List.of(
            "minecraft:coal",
            "minecraft:charcoal",
            "minecraft:blaze_rod",
            "minecraft:oak_planks",
            "minecraft:spruce_planks",
            "minecraft:birch_planks",
            "minecraft:oak_log",
            "minecraft:spruce_log",
            "minecraft:birch_log"
    );

    private static final Map<String, Set<String>> VANILLA_TAGS = Map.ofEntries(
            Map.entry("#minecraft:logs", Set.of(
                    "minecraft:oak_log", "minecraft:spruce_log", "minecraft:birch_log",
                    "minecraft:jungle_log", "minecraft:acacia_log", "minecraft:dark_oak_log",
                    "minecraft:mangrove_log", "minecraft:cherry_log", "minecraft:pale_oak_log",
                    "minecraft:stripped_oak_log", "minecraft:stripped_spruce_log", "minecraft:stripped_birch_log",
                    "minecraft:crimson_stem", "minecraft:warped_stem")),
            Map.entry("#minecraft:oak_logs", Set.of(
                    "minecraft:oak_log", "minecraft:oak_wood", "minecraft:stripped_oak_log", "minecraft:stripped_oak_wood")),
            Map.entry("#minecraft:spruce_logs", Set.of(
                    "minecraft:spruce_log", "minecraft:spruce_wood", "minecraft:stripped_spruce_log", "minecraft:stripped_spruce_wood")),
            Map.entry("#minecraft:birch_logs", Set.of(
                    "minecraft:birch_log", "minecraft:birch_wood", "minecraft:stripped_birch_log", "minecraft:stripped_birch_wood")),
            Map.entry("#minecraft:jungle_logs", Set.of(
                    "minecraft:jungle_log", "minecraft:jungle_wood", "minecraft:stripped_jungle_log", "minecraft:stripped_jungle_wood")),
            Map.entry("#minecraft:acacia_logs", Set.of(
                    "minecraft:acacia_log", "minecraft:acacia_wood", "minecraft:stripped_acacia_log", "minecraft:stripped_acacia_wood")),
            Map.entry("#minecraft:dark_oak_logs", Set.of(
                    "minecraft:dark_oak_log", "minecraft:dark_oak_wood", "minecraft:stripped_dark_oak_log", "minecraft:stripped_dark_oak_wood")),
            Map.entry("#minecraft:mangrove_logs", Set.of(
                    "minecraft:mangrove_log", "minecraft:mangrove_wood", "minecraft:stripped_mangrove_log", "minecraft:stripped_mangrove_wood")),
            Map.entry("#minecraft:cherry_logs", Set.of(
                    "minecraft:cherry_log", "minecraft:cherry_wood", "minecraft:stripped_cherry_log", "minecraft:stripped_cherry_wood")),
            Map.entry("#minecraft:pale_oak_logs", Set.of(
                    "minecraft:pale_oak_log", "minecraft:pale_oak_wood", "minecraft:stripped_pale_oak_log", "minecraft:stripped_pale_oak_wood")),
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

    /**
     * Normalized crafting recipe representation (pure Java).
     */
    public record SimpleRecipe(
            String id,
            String outputItem,
            int outputCount,
            Map<String, Integer> ingredients,
            boolean requiresTable,
            String station
    ) {
        public SimpleRecipe(
                String id,
                String outputItem,
                int outputCount,
                Map<String, Integer> ingredients,
                boolean requiresTable
        ) {
            this(id, outputItem, outputCount, ingredients, requiresTable,
                    requiresTable ? "crafting_table" : "inventory");
        }

        public SimpleRecipe {
            outputItem = normalizeItemId(outputItem);
            outputCount = Math.max(1, outputCount);
            Map<String, Integer> norm = new LinkedHashMap<>();
            if (ingredients != null) {
                for (Map.Entry<String, Integer> e : ingredients.entrySet()) {
                    String k = normalizeIngredientKey(e.getKey());
                    int v = e.getValue() == null ? 0 : e.getValue();
                    if (!k.isEmpty() && v > 0) {
                        norm.merge(k, v, Integer::sum);
                    }
                }
            }
            ingredients = Collections.unmodifiableMap(norm);
            id = (id == null || id.isBlank()) ? ("craft:" + outputItem) : id.trim();
            station = (station == null || station.isBlank())
                    ? (requiresTable ? "crafting_table" : "inventory")
                    : station.trim().toLowerCase(Locale.ROOT);
        }
    }

    /**
     * One executable crafting step inside a {@link CraftPlan}.
     */
    public record CraftStep(
            String recipeId,
            String outputItem,
            int outputPerCraft,
            int craftTimes,
            Map<String, Integer> consumedIngredients,
            boolean requiresTable,
            String station
    ) {
        public CraftStep(
                String recipeId,
                String outputItem,
                int outputPerCraft,
                int craftTimes,
                Map<String, Integer> consumedIngredients,
                boolean requiresTable
        ) {
            this(recipeId, outputItem, outputPerCraft, craftTimes, consumedIngredients, requiresTable,
                    requiresTable ? "crafting_table" : "inventory");
        }

        public CraftStep {
            station = (station == null || station.isBlank())
                    ? (requiresTable ? "crafting_table" : "inventory")
                    : station.trim().toLowerCase(Locale.ROOT);
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("recipeId", recipeId);
            o.addProperty("outputItem", outputItem);
            o.addProperty("craftTimes", craftTimes);
            o.addProperty("produced", outputPerCraft * craftTimes);
            o.addProperty("requiresTable", requiresTable);
            o.addProperty("station", station);
            JsonObject cons = new JsonObject();
            for (Map.Entry<String, Integer> e : consumedIngredients.entrySet()) {
                cons.addProperty(e.getKey(), e.getValue());
            }
            o.add("consumed", cons);
            return o;
        }
    }

    /**
     * Full bottom-up multi-step crafting plan.
     */
    public record CraftPlan(
            String targetItem,
            int requestedCount,
            boolean feasible,
            boolean requiresTable,
            List<CraftStep> steps,
            Map<String, Integer> missing
    ) {
        public Set<String> requiredStations() {
            Set<String> stations = new LinkedHashSet<>();
            if (requiresTable) {
                stations.add("crafting_table");
            }
            if (steps != null) {
                for (CraftStep s : steps) {
                    if (s != null && s.station() != null && !"inventory".equals(s.station())) {
                        stations.add(s.station());
                    }
                }
            }
            return stations;
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("targetItem", targetItem);
            o.addProperty("requestedCount", requestedCount);
            o.addProperty("feasible", feasible);
            o.addProperty("requiresTable", requiresTable);
            JsonArray stArr = new JsonArray();
            for (String st : requiredStations()) {
                stArr.add(st);
            }
            o.add("requiredStations", stArr);
            JsonArray arr = new JsonArray();
            for (CraftStep s : steps) {
                arr.add(s.toJson());
            }
            o.add("steps", arr);
            JsonObject missObj = new JsonObject();
            for (Map.Entry<String, Integer> e : missing.entrySet()) {
                missObj.addProperty(e.getKey(), e.getValue());
            }
            o.add("missing", missObj);
            return o;
        }
    }

    /** Exact missing-ingredient deficit breakdown entry. */
    public record DeficitEntry(
            String itemId,
            int required,
            int available,
            int missing,
            boolean isRawLeaf,
            boolean blockedByCycle,
            String station
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("itemId", itemId);
            o.addProperty("required", required);
            o.addProperty("available", available);
            o.addProperty("missing", missing);
            o.addProperty("isRawLeaf", isRawLeaf);
            o.addProperty("blockedByCycle", blockedByCycle);
            o.addProperty("station", station == null ? "" : station);
            return o;
        }
    }

    /** Telemetry metrics from the memoized companion DAG solver. */
    public record SolverMetrics(
            int itemsIndexed,
            int recipesIndexed,
            int nodesVisited,
            int memoHits,
            int memoMisses,
            int cyclesPruned,
            int sccCycleNodes,
            long elapsedNanos
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("itemsIndexed", itemsIndexed);
            o.addProperty("recipesIndexed", recipesIndexed);
            o.addProperty("nodesVisited", nodesVisited);
            o.addProperty("memoHits", memoHits);
            o.addProperty("memoMisses", memoMisses);
            o.addProperty("cyclesPruned", cyclesPruned);
            o.addProperty("sccCycleNodes", sccCycleNodes);
            o.addProperty("elapsedNanos", elapsedNanos);
            return o;
        }
    }

    /** Detailed multi-step crafting plan with cycle telemetry and exact deficit breakdown. */
    public record DetailedCraftPlan(
            CraftPlan plan,
            boolean cycleDetected,
            List<DeficitEntry> deficitBreakdown,
            Map<String, Integer> directMissing,
            SolverMetrics metrics
    ) {
        public JsonObject toJson() {
            JsonObject o = plan.toJson();
            o.addProperty("cycleDetected", cycleDetected);
            JsonArray defArr = new JsonArray();
            for (DeficitEntry d : deficitBreakdown) {
                defArr.add(d.toJson());
            }
            o.add("deficitBreakdown", defArr);
            JsonObject directObj = new JsonObject();
            for (Map.Entry<String, Integer> e : directMissing.entrySet()) {
                directObj.addProperty(e.getKey(), e.getValue());
            }
            o.add("directMissing", directObj);
            o.add("solverMetrics", metrics.toJson());
            return o;
        }
    }

    /** Pure-Java station candidate for smart server-side auto-routing. */
    public record StationCandidate(
            int x,
            int y,
            int z,
            String blockId,
            double distSq,
            String currentInputItem,
            int currentInputCount,
            int maxInputStack,
            boolean litOrActive,
            boolean hasFuel
    ) {
        public StationCandidate {
            blockId = normalizeItemId(blockId);
            currentInputItem = currentInputItem == null ? "" : normalizeItemId(currentInputItem);
            maxInputStack = Math.max(1, maxInputStack);
        }

        public boolean acceptsInput(String desiredInputItem) {
            if (currentInputCount <= 0 || currentInputItem.isEmpty()) {
                return true;
            }
            String norm = normalizeItemId(desiredInputItem);
            return !norm.isEmpty() && currentInputItem.equals(norm) && currentInputCount < maxInputStack;
        }
    }

    /** Fenced lease preventing stale or overlapping companion inventory craft locks. */
    public record CompanionLockLease(
            UUID companionId,
            long generation,
            long acquiredMs,
            long ttlMs,
            String operation
    ) {
    }

    private record CompanionLockEntry(
            long generation,
            long acquiredMs,
            long ttlMs,
            String operation
    ) {
        boolean isExpired(long nowMs) {
            return nowMs - acquiredMs >= ttlMs;
        }
    }

    /**
     * Acquires a fenced per-companion inventory lock, automatically reaping any expired/stale
     * lock so crashed or timed-out operations can never leave a stale inventory lock behind.
     */
    public static Optional<CompanionLockLease> tryAcquireInventoryLock(
            UUID companionId,
            String operation,
            long nowMs,
            long ttlMs
    ) {
        if (companionId == null) {
            return Optional.empty();
        }
        long clampedTtl = Math.max(1L, ttlMs);
        String op = operation == null ? "" : operation;
        final CompanionLockLease[] acquired = new CompanionLockLease[1];
        COMPANION_LOCKS.compute(companionId, (id, existing) -> {
            if (existing != null) {
                if (existing.isExpired(nowMs)) {
                    COMPANION_STALE_REAPS.incrementAndGet();
                } else {
                    return existing;
                }
            }
            long gen = COMPANION_LOCK_GEN.getAndIncrement();
            acquired[0] = new CompanionLockLease(id, gen, nowMs, clampedTtl, op);
            return new CompanionLockEntry(gen, nowMs, clampedTtl, op);
        });
        return Optional.ofNullable(acquired[0]);
    }

    /** Fenced release: only releases if {@code generation} matches the active lease. */
    public static boolean releaseInventoryLock(UUID companionId, long generation) {
        if (companionId == null) {
            return false;
        }
        final boolean[] released = {false};
        COMPANION_LOCKS.computeIfPresent(companionId, (id, existing) -> {
            if (existing.generation() == generation) {
                released[0] = true;
                return null;
            }
            return existing;
        });
        return released[0];
    }

    /** Reaps all expired companion inventory locks as of {@code nowMs}. */
    public static int reapStaleInventoryLocks(long nowMs) {
        int reaped = 0;
        for (Map.Entry<UUID, CompanionLockEntry> entry : COMPANION_LOCKS.entrySet()) {
            if (entry.getValue().isExpired(nowMs)) {
                if (COMPANION_LOCKS.remove(entry.getKey(), entry.getValue())) {
                    COMPANION_STALE_REAPS.incrementAndGet();
                    reaped++;
                }
            }
        }
        return reaped;
    }

    /** Returns true if {@code companionId} holds a non-expired inventory lock at {@code nowMs}. */
    public static boolean isInventoryLocked(UUID companionId, long nowMs) {
        if (companionId == null) {
            return false;
        }
        CompanionLockEntry entry = COMPANION_LOCKS.get(companionId);
        if (entry == null) {
            return false;
        }
        if (entry.isExpired(nowMs)) {
            if (COMPANION_LOCKS.remove(companionId, entry)) {
                COMPANION_STALE_REAPS.incrementAndGet();
            }
            return false;
        }
        return true;
    }

    public static long staleLockReapCount() {
        return COMPANION_STALE_REAPS.get();
    }

    /** Clears lock table and counters for deterministic unit tests. */
    public static void resetInventoryLocksForTests() {
        COMPANION_LOCKS.clear();
        COMPANION_STALE_REAPS.set(0L);
    }

    /** Clears per-companion inventory locks and cached recipe index on server shutdown. */
    public static void clearServerSessionState() {
        COMPANION_LOCKS.clear();
        cachedServerIndex = null;
    }

    /**
     * Pure-Java pre-execution validator checking whether {@code liveInventory} satisfies every
     * step's consumed ingredients sequentially (accounting for intermediate step outputs).
     */
    public static boolean validateStepsAgainstStock(
            List<CraftStep> steps,
            Map<String, Integer> liveInventory
    ) {
        if (steps == null || steps.isEmpty()) {
            return true;
        }
        Map<String, Integer> sim = new LinkedHashMap<>();
        if (liveInventory != null) {
            for (Map.Entry<String, Integer> e : liveInventory.entrySet()) {
                String k = normalizeItemId(e.getKey());
                int v = e.getValue() == null ? 0 : e.getValue();
                if (!k.isEmpty() && v > 0) {
                    sim.merge(k, v, Integer::sum);
                }
            }
        }
        for (CraftStep step : steps) {
            if (step == null) {
                continue;
            }
            for (Map.Entry<String, Integer> cons : step.consumedIngredients().entrySet()) {
                String id = normalizeItemId(cons.getKey());
                int need = cons.getValue() == null ? 0 : cons.getValue();
                if (need <= 0) {
                    continue;
                }
                int have = sim.getOrDefault(id, 0);
                if (have < need) {
                    return false;
                }
                sim.put(id, have - need);
            }
            int produced = step.outputPerCraft() * step.craftTimes();
            if (produced > 0 && !step.outputItem().isEmpty()) {
                sim.merge(normalizeItemId(step.outputItem()), produced, Integer::sum);
            }
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // Multi-station normalization & pure-Java auto-router
    // -------------------------------------------------------------------------

    private static Map<String, String> buildStationNormalizeMap() {
        Map<String, String> m = new LinkedHashMap<>();
        m.put("inventory", "inventory");
        m.put("inventory_2x2", "inventory");
        m.put("hand", "inventory");
        m.put("crafting", "crafting_table");
        m.put("crafting_table", "crafting_table");
        m.put("workbench", "crafting_table");
        m.put("smelting", "furnace");
        m.put("furnace", "furnace");
        m.put("blasting", "blast_furnace");
        m.put("blast_furnace", "blast_furnace");
        m.put("smoking", "smoker");
        m.put("smoker", "smoker");
        m.put("stonecutting", "stonecutter");
        m.put("stonecutter", "stonecutter");
        m.put("smithing", "smithing_table");
        m.put("smithing_table", "smithing_table");
        // Create
        m.put("create:pressing", "create:mechanical_press");
        m.put("create:mechanical_press", "create:mechanical_press");
        m.put("create:mixing", "create:mechanical_mixer");
        m.put("create:compacting", "create:mechanical_mixer");
        m.put("create:mechanical_mixer", "create:mechanical_mixer");
        m.put("create:cutting", "create:mechanical_saw");
        m.put("create:mechanical_saw", "create:mechanical_saw");
        m.put("create:milling", "create:millstone");
        m.put("create:millstone", "create:millstone");
        m.put("create:crushing", "create:crushing_wheel");
        m.put("create:crushing_wheel", "create:crushing_wheel");
        m.put("create:mechanical_crafting", "create:mechanical_crafter");
        m.put("create:mechanical_crafter", "create:mechanical_crafter");
        m.put("create:deploying", "create:deployer");
        m.put("create:sequenced_assembly", "create:deployer");
        m.put("create:deployer", "create:deployer");
        m.put("create:filling", "create:spout");
        m.put("create:spout", "create:spout");
        m.put("create:emptying", "create:item_drain");
        m.put("create:item_drain", "create:item_drain");
        m.put("create:splashing", "create:encased_fan");
        m.put("create:haunting", "create:encased_fan");
        m.put("create:encased_fan", "create:encased_fan");
        // Mekanism
        m.put("mekanism:metallurgic_infusing", "mekanism:metallurgic_infuser");
        m.put("mekanism:infusing", "mekanism:metallurgic_infuser");
        m.put("mekanism:metallurgic_infuser", "mekanism:metallurgic_infuser");
        m.put("mekanism:enriching", "mekanism:enrichment_chamber");
        m.put("mekanism:enrichment_chamber", "mekanism:enrichment_chamber");
        m.put("mekanism:crushing", "mekanism:crusher");
        m.put("mekanism:crusher", "mekanism:crusher");
        m.put("mekanism:smelting", "mekanism:energized_smelter");
        m.put("mekanism:energized_smelter", "mekanism:energized_smelter");
        m.put("mekanism:compressing", "mekanism:osmium_compressor");
        m.put("mekanism:osmium_compressor", "mekanism:osmium_compressor");
        m.put("mekanism:combining", "mekanism:combiner");
        m.put("mekanism:combiner", "mekanism:combiner");
        m.put("mekanism:purifying", "mekanism:purification_chamber");
        m.put("mekanism:purification_chamber", "mekanism:purification_chamber");
        m.put("mekanism:injecting", "mekanism:chemical_injection_chamber");
        m.put("mekanism:chemical_injection_chamber", "mekanism:chemical_injection_chamber");
        m.put("mekanism:sawing", "mekanism:precision_sawmill");
        m.put("mekanism:precision_sawmill", "mekanism:precision_sawmill");
        m.put("mekanism:reaction", "mekanism:pressurized_reaction_chamber");
        m.put("mekanism:pressurized_reaction_chamber", "mekanism:pressurized_reaction_chamber");
        // AE2
        m.put("ae2:inscriber", "ae2:inscriber");
        m.put("ae2:inscribing", "ae2:inscriber");
        m.put("ae2:charger", "ae2:charger");
        m.put("ae2:charging", "ae2:charger");
        m.put("ae2:crafting_terminal", "ae2:crafting_terminal");
        m.put("ae2:molecular_assembler", "ae2:molecular_assembler");
        // Pack stations
        m.put("xenoflux:alloying", "xenoflux:alloy_foundry");
        m.put("xenoflux:alloy_foundry", "xenoflux:alloy_foundry");
        m.put("enderio:alloy_smelting", "enderio:alloy_smelter");
        m.put("enderio:alloy_smelter", "enderio:alloy_smelter");
        return Collections.unmodifiableMap(m);
    }

    private static Map<String, Set<String>> buildStationBlockIds() {
        Map<String, Set<String>> m = new LinkedHashMap<>();
        m.put("crafting_table", Set.of("minecraft:crafting_table", "ae2:crafting_terminal",
                "ae2:pattern_encoding_terminal", "ae2:cable_bus",
                "refinedstorage:crafting_grid", "storagenetwork:request"));
        m.put("furnace", Set.of("minecraft:furnace"));
        m.put("blast_furnace", Set.of("minecraft:blast_furnace"));
        m.put("smoker", Set.of("minecraft:smoker"));
        m.put("stonecutter", Set.of("minecraft:stonecutter"));
        m.put("smithing_table", Set.of("minecraft:smithing_table"));
        m.put("create:mechanical_press", Set.of("create:mechanical_press", "create:depot", "create:basin"));
        m.put("create:mechanical_mixer", Set.of("create:mechanical_mixer", "create:basin"));
        m.put("create:mechanical_saw", Set.of("create:mechanical_saw"));
        m.put("create:millstone", Set.of("create:millstone", "create:crushing_wheel"));
        m.put("create:crushing_wheel", Set.of("create:crushing_wheel", "create:millstone"));
        m.put("create:mechanical_crafter", Set.of("create:mechanical_crafter"));
        m.put("create:deployer", Set.of("create:deployer", "create:depot"));
        m.put("create:spout", Set.of("create:spout", "create:depot"));
        m.put("create:item_drain", Set.of("create:item_drain"));
        m.put("create:encased_fan", Set.of("create:encased_fan"));
        m.put("mekanism:metallurgic_infuser", Set.of("mekanism:metallurgic_infuser",
                "mekanism:basic_infusing_factory", "mekanism:advanced_infusing_factory",
                "mekanism:elite_infusing_factory", "mekanism:ultimate_infusing_factory"));
        m.put("mekanism:enrichment_chamber", Set.of("mekanism:enrichment_chamber",
                "mekanism:basic_enriching_factory", "mekanism:advanced_enriching_factory",
                "mekanism:elite_enriching_factory", "mekanism:ultimate_enriching_factory"));
        m.put("mekanism:crusher", Set.of("mekanism:crusher",
                "mekanism:basic_crushing_factory", "mekanism:advanced_crushing_factory",
                "mekanism:elite_crushing_factory", "mekanism:ultimate_crushing_factory"));
        m.put("mekanism:energized_smelter", Set.of("mekanism:energized_smelter",
                "mekanism:basic_smelting_factory", "mekanism:advanced_smelting_factory",
                "mekanism:elite_smelting_factory", "mekanism:ultimate_smelting_factory"));
        m.put("mekanism:osmium_compressor", Set.of("mekanism:osmium_compressor",
                "mekanism:basic_compressing_factory", "mekanism:advanced_compressing_factory",
                "mekanism:elite_compressing_factory", "mekanism:ultimate_compressing_factory"));
        m.put("mekanism:combiner", Set.of("mekanism:combiner",
                "mekanism:basic_combining_factory", "mekanism:advanced_combining_factory",
                "mekanism:elite_combining_factory", "mekanism:ultimate_combining_factory"));
        m.put("mekanism:purification_chamber", Set.of("mekanism:purification_chamber",
                "mekanism:basic_purifying_factory", "mekanism:advanced_purifying_factory",
                "mekanism:elite_purifying_factory", "mekanism:ultimate_purifying_factory"));
        m.put("mekanism:chemical_injection_chamber", Set.of("mekanism:chemical_injection_chamber",
                "mekanism:basic_injecting_factory", "mekanism:advanced_injecting_factory",
                "mekanism:elite_injecting_factory", "mekanism:ultimate_injecting_factory"));
        m.put("mekanism:precision_sawmill", Set.of("mekanism:precision_sawmill",
                "mekanism:basic_sawing_factory", "mekanism:advanced_sawing_factory",
                "mekanism:elite_sawing_factory", "mekanism:ultimate_sawing_factory"));
        m.put("ae2:inscriber", Set.of("ae2:inscriber"));
        m.put("ae2:charger", Set.of("ae2:charger"));
        m.put("ae2:crafting_terminal", Set.of("ae2:crafting_terminal",
                "ae2:pattern_encoding_terminal", "ae2:cable_bus"));
        m.put("ae2:molecular_assembler", Set.of("ae2:molecular_assembler", "ae2:pattern_provider"));
        return Collections.unmodifiableMap(m);
    }

    /** Normalizes any station name or recipe type ID to its canonical companion station ID. */
    public static String normalizeStationId(String rawStationOrRecipeType) {
        if (rawStationOrRecipeType == null || rawStationOrRecipeType.isBlank()) {
            return "inventory";
        }
        String s = rawStationOrRecipeType.trim().toLowerCase(Locale.ROOT);
        if (s.startsWith("minecraft:")) {
            s = s.substring("minecraft:".length());
        }
        String mapped = STATION_NORMALIZE_MAP.get(s);
        return mapped != null ? mapped : s;
    }

    /** Returns the broad station family: inventory, crafting_table, smelting, stonecutter, smithing_table, create, mekanism, ae2, or modded. */
    public static String stationFamily(String stationId) {
        String norm = normalizeStationId(stationId);
        if ("inventory".equals(norm)) {
            return "inventory";
        }
        if ("crafting_table".equals(norm)) {
            return "crafting_table";
        }
        if ("furnace".equals(norm) || "blast_furnace".equals(norm) || "smoker".equals(norm)) {
            return "smelting";
        }
        if ("stonecutter".equals(norm)) {
            return "stonecutter";
        }
        if ("smithing_table".equals(norm)) {
            return "smithing_table";
        }
        if (norm.startsWith("create:")) {
            return "create";
        }
        if (norm.startsWith("mekanism:")) {
            return "mekanism";
        }
        if (norm.startsWith("ae2:")) {
            return "ae2";
        }
        return "modded";
    }

    /** Returns the known world block IDs that can execute {@code stationId}. */
    public static Set<String> resolveStationBlockIds(String stationId) {
        String norm = normalizeStationId(stationId);
        Set<String> known = STATION_BLOCK_IDS.get(norm);
        if (known != null) {
            return known;
        }
        return Set.of(norm.contains(":") ? norm : ("minecraft:" + norm));
    }

    /** Returns true if world block {@code blockId} satisfies {@code requiredStation}. */
    public static boolean isCompatibleStationBlock(String requiredStation, String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return false;
        }
        String normReq = normalizeStationId(requiredStation);
        String normBlock = normalizeItemId(blockId);
        if ("crafting_table".equals(normReq)) {
            return isCraftingTerminalOrTableBlockId(normBlock);
        }
        Set<String> allowed = resolveStationBlockIds(normReq);
        return allowed.contains(normBlock);
    }

    /**
     * Pure-Java station auto-router selecting the best compatible, non-conflicting station from
     * {@code candidates} for {@code requiredStation} and {@code inputItemId}.
     */
    public static StationCandidate selectBestStation(
            String requiredStation,
            String inputItemId,
            List<StationCandidate> candidates
    ) {
        if (candidates == null || candidates.isEmpty()) {
            return null;
        }
        String req = normalizeStationId(requiredStation);
        String normInput = normalizeItemId(inputItemId);

        List<String> priority = new ArrayList<>();
        if ("blast_furnace".equals(req)) {
            priority.add("blast_furnace");
            priority.add("mekanism:energized_smelter");
            priority.add("furnace");
        } else if ("smoker".equals(req)) {
            priority.add("smoker");
            priority.add("furnace");
        } else if ("furnace".equals(req) || "auto".equals(req)) {
            if (isBlastableInput(normInput)) {
                priority.add("blast_furnace");
                priority.add("mekanism:energized_smelter");
                priority.add("furnace");
            } else if (isSmokableInput(normInput)) {
                priority.add("smoker");
                priority.add("furnace");
            } else {
                priority.add("furnace");
                priority.add("mekanism:energized_smelter");
            }
        } else if ("create:millstone".equals(req)) {
            priority.add("create:millstone");
            priority.add("create:crushing_wheel");
        } else if ("create:crushing_wheel".equals(req)) {
            priority.add("create:crushing_wheel");
            priority.add("create:millstone");
        } else if ("ae2:crafting_terminal".equals(req)) {
            priority.add("ae2:crafting_terminal");
            priority.add("crafting_table");
        } else {
            priority.add(req);
        }

        for (String tierStation : priority) {
            StationCandidate best = null;
            int bestScore = Integer.MIN_VALUE;
            for (StationCandidate cand : candidates) {
                if (cand == null || !isCompatibleStationBlock(tierStation, cand.blockId())) {
                    continue;
                }
                if (!cand.acceptsInput(normInput)) {
                    continue;
                }
                int score = 0;
                if (!normInput.isEmpty() && normInput.equals(cand.currentInputItem())) {
                    score += 300;
                } else if (cand.currentInputCount() == 0) {
                    score += 250;
                }
                if (cand.litOrActive()) {
                    score += 60;
                }
                if (cand.hasFuel()) {
                    score += 40;
                }
                score -= (int) Math.min(200, Math.round(Math.sqrt(Math.max(0.0, cand.distSq())) * 12.0));
                if (best == null || score > bestScore
                        || (score == bestScore && Double.compare(cand.distSq(), best.distSq()) < 0)
                        || (score == bestScore && Double.compare(cand.distSq(), best.distSq()) == 0
                                && compareStationCoords(cand, best) < 0)) {
                    best = cand;
                    bestScore = score;
                }
            }
            if (best != null) {
                return best;
            }
        }
        return null;
    }

    private static boolean isBlastableInput(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        int colon = itemId.indexOf(':');
        String path = colon >= 0 ? itemId.substring(colon + 1) : itemId;
        return path.endsWith("_ore") || path.startsWith("raw_")
                || path.equals("ancient_debris") || path.endsWith("_dust")
                || path.contains("crushed_raw_");
    }

    private static boolean isSmokableInput(String itemId) {
        if (itemId == null || itemId.isEmpty() || isBlastableInput(itemId)) {
            return false;
        }
        int colon = itemId.indexOf(':');
        String path = colon >= 0 ? itemId.substring(colon + 1) : itemId;
        return path.equals("beef") || path.equals("porkchop") || path.equals("chicken")
                || path.equals("mutton") || path.equals("rabbit") || path.equals("cod")
                || path.equals("salmon") || path.equals("potato") || path.equals("kelp");
    }

    private static int compareStationCoords(StationCandidate a, StationCandidate b) {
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

    private CompanionCraftingHelper() {
    }

    /**
     * Pure-Java baseline recipe catalog covering multi-step survival chains:
     * logs -&gt; planks -&gt; sticks -&gt; crafting table / chests / torches / tools / furnace / door / bed / etc.
     */
    public static List<SimpleRecipe> defaultBasicRecipes() {
        List<SimpleRecipe> list = new ArrayList<>();
        String[] woods = {"oak", "spruce", "birch", "jungle", "acacia", "dark_oak", "mangrove", "cherry", "pale_oak"};
        for (String wood : woods) {
            list.add(new SimpleRecipe("minecraft:" + wood + "_planks",
                    "minecraft:" + wood + "_planks", 4, Map.of("minecraft:" + wood + "_log", 1), false));
        }
        list.add(new SimpleRecipe("minecraft:crimson_planks", "minecraft:crimson_planks", 4,
                Map.of("minecraft:crimson_stem", 1), false));
        list.add(new SimpleRecipe("minecraft:warped_planks", "minecraft:warped_planks", 4,
                Map.of("minecraft:warped_stem", 1), false));
        list.add(new SimpleRecipe("minecraft:oak_planks_from_tag", "minecraft:oak_planks", 4,
                Map.of("#minecraft:logs", 1), false));
        list.add(new SimpleRecipe("minecraft:stick", "minecraft:stick", 4,
                Map.of("#minecraft:planks", 2), false));
        list.add(new SimpleRecipe("minecraft:crafting_table", "minecraft:crafting_table", 1,
                Map.of("#minecraft:planks", 4), false));
        list.add(new SimpleRecipe("minecraft:chest", "minecraft:chest", 1,
                Map.of("#minecraft:planks", 8), true));
        list.add(new SimpleRecipe("minecraft:barrel", "minecraft:barrel", 1,
                Map.of("#minecraft:planks", 6, "minecraft:oak_slab", 2), true));
        list.add(new SimpleRecipe("minecraft:oak_slab", "minecraft:oak_slab", 6,
                Map.of("#minecraft:planks", 3), true));
        list.add(new SimpleRecipe("minecraft:oak_stairs", "minecraft:oak_stairs", 4,
                Map.of("#minecraft:planks", 6), true));
        list.add(new SimpleRecipe("minecraft:oak_door", "minecraft:oak_door", 3,
                Map.of("#minecraft:planks", 6), true));
        list.add(new SimpleRecipe("minecraft:oak_fence", "minecraft:oak_fence", 3,
                Map.of("#minecraft:planks", 4, "minecraft:stick", 2), true));
        list.add(new SimpleRecipe("minecraft:ladder", "minecraft:ladder", 3,
                Map.of("minecraft:stick", 7), true));
        list.add(new SimpleRecipe("minecraft:torch", "minecraft:torch", 4,
                Map.of("#minecraft:coals", 1, "minecraft:stick", 1), false));
        list.add(new SimpleRecipe("minecraft:furnace", "minecraft:furnace", 1,
                Map.of("#minecraft:stone_tool_materials", 8), true));
        list.add(new SimpleRecipe("minecraft:white_bed", "minecraft:white_bed", 1,
                Map.of("#minecraft:wool", 3, "#minecraft:planks", 3), true));
        list.add(new SimpleRecipe("minecraft:bucket", "minecraft:bucket", 1,
                Map.of("minecraft:iron_ingot", 3), true));
        list.add(new SimpleRecipe("minecraft:shears", "minecraft:shears", 1,
                Map.of("minecraft:iron_ingot", 2), false));
        list.add(new SimpleRecipe("minecraft:shield", "minecraft:shield", 1,
                Map.of("#minecraft:planks", 6, "minecraft:iron_ingot", 1), true));
        list.add(new SimpleRecipe("minecraft:bread", "minecraft:bread", 1,
                Map.of("minecraft:wheat", 3), true));
        list.add(new SimpleRecipe("minecraft:stone_bricks", "minecraft:stone_bricks", 4,
                Map.of("minecraft:stone", 4), false));

        // Tools & weapons (wooden, stone, iron, diamond).
        addToolSet(list, "wooden", "#minecraft:planks");
        addToolSet(list, "stone", "#minecraft:stone_tool_materials");
        addToolSet(list, "iron", "minecraft:iron_ingot");
        addToolSet(list, "diamond", "minecraft:diamond");

        // Armor (iron & diamond).
        addArmorSet(list, "iron", "minecraft:iron_ingot");
        addArmorSet(list, "diamond", "minecraft:diamond");
        return Collections.unmodifiableList(list);
    }

    private static void addToolSet(List<SimpleRecipe> list, String tier, String mat) {
        list.add(new SimpleRecipe("minecraft:" + tier + "_pickaxe", "minecraft:" + tier + "_pickaxe", 1,
                Map.of(mat, 3, "minecraft:stick", 2), true));
        list.add(new SimpleRecipe("minecraft:" + tier + "_axe", "minecraft:" + tier + "_axe", 1,
                Map.of(mat, 3, "minecraft:stick", 2), true));
        list.add(new SimpleRecipe("minecraft:" + tier + "_shovel", "minecraft:" + tier + "_shovel", 1,
                Map.of(mat, 1, "minecraft:stick", 2), true));
        list.add(new SimpleRecipe("minecraft:" + tier + "_sword", "minecraft:" + tier + "_sword", 1,
                Map.of(mat, 2, "minecraft:stick", 1), true));
        list.add(new SimpleRecipe("minecraft:" + tier + "_hoe", "minecraft:" + tier + "_hoe", 1,
                Map.of(mat, 2, "minecraft:stick", 2), true));
    }

    private static void addArmorSet(List<SimpleRecipe> list, String tier, String mat) {
        list.add(new SimpleRecipe("minecraft:" + tier + "_helmet", "minecraft:" + tier + "_helmet", 1,
                Map.of(mat, 5), true));
        list.add(new SimpleRecipe("minecraft:" + tier + "_chestplate", "minecraft:" + tier + "_chestplate", 1,
                Map.of(mat, 8), true));
        list.add(new SimpleRecipe("minecraft:" + tier + "_leggings", "minecraft:" + tier + "_leggings", 1,
                Map.of(mat, 7), true));
        list.add(new SimpleRecipe("minecraft:" + tier + "_boots", "minecraft:" + tier + "_boots", 1,
                Map.of(mat, 4), true));
    }

    /**
     * Pure-Java cycle-safe multi-step crafting planner (4-arg overload using baseline vanilla tags).
     */
    public static CraftPlan planMultiStep(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            List<SimpleRecipe> recipes
    ) {
        return planMultiStep(targetItem, count, availableInventory, recipes, Map.of());
    }

    /**
     * Pure-Java cycle-safe multi-step crafting planner with dynamic tag / alternative-item sets
     * (e.g., server-discovered modded logs, modded planks, {@code #c:ingots/*}, or multi-choice
     * {@code @alt:*} ingredients). Backed by the memoized DAG solver with O(1) cycle detection.
     */
    public static CraftPlan planMultiStep(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            List<SimpleRecipe> recipes,
            Map<String, Set<String>> dynamicTagSets
    ) {
        return planMultiStepDetailed(targetItem, count, availableInventory, recipes, dynamicTagSets, DEFAULT_MAX_DEPTH)
                .plan();
    }

    /**
     * Memoized multi-step recipe dependency DAG solver with O(1) array-indexed cycle detection,
     * Tarjan SCC analysis, exact surplus accounting, and structured missing-ingredient breakdown.
     */
    public static DetailedCraftPlan planMultiStepDetailed(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            List<SimpleRecipe> recipes,
            Map<String, Set<String>> dynamicTagSets
    ) {
        return planMultiStepDetailed(targetItem, count, availableInventory, recipes, dynamicTagSets, DEFAULT_MAX_DEPTH);
    }

    public static DetailedCraftPlan planMultiStepDetailed(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            List<SimpleRecipe> recipes,
            Map<String, Set<String>> dynamicTagSets,
            int maxDepth
    ) {
        long startNs = System.nanoTime();
        String normTarget = normalizeItemId(resolveCraftAlias(targetItem));
        int requested = Math.max(1, count);
        int depthLimit = Math.max(1, maxDepth);

        Map<String, Integer> working = new LinkedHashMap<>();
        if (availableInventory != null) {
            for (Map.Entry<String, Integer> e : availableInventory.entrySet()) {
                String k = normalizeItemId(e.getKey());
                int v = e.getValue() == null ? 0 : e.getValue();
                if (!k.isEmpty() && v > 0) {
                    working.merge(k, v, Integer::sum);
                }
            }
        }

        // Merge baseline vanilla tags + live server/dynamic tag sets + modded log/plank/wool items in inventory.
        Map<String, Set<String>> mergedTags = new LinkedHashMap<>();
        for (Map.Entry<String, Set<String>> e : VANILLA_TAGS.entrySet()) {
            mergedTags.put(e.getKey(), new LinkedHashSet<>(e.getValue()));
        }
        if (dynamicTagSets != null) {
            for (Map.Entry<String, Set<String>> e : dynamicTagSets.entrySet()) {
                String tk = normalizeIngredientKey(e.getKey());
                if (tk.isEmpty() || e.getValue() == null || e.getValue().isEmpty()) {
                    continue;
                }
                Set<String> bucket = mergedTags.computeIfAbsent(tk, k -> new LinkedHashSet<>());
                for (String member : e.getValue()) {
                    String m = normalizeItemId(member);
                    if (!m.isEmpty()) {
                        bucket.add(m);
                    }
                }
            }
        }
        for (String invItem : working.keySet()) {
            if (CompanionActionExecutor.isModdedLogId(invItem)) {
                mergedTags.computeIfAbsent("#minecraft:logs", k -> new LinkedHashSet<>()).add(invItem);
            } else if (invItem.endsWith("_planks")) {
                mergedTags.computeIfAbsent("#minecraft:planks", k -> new LinkedHashSet<>()).add(invItem);
            } else if (invItem.endsWith("_wool")) {
                mergedTags.computeIfAbsent("#minecraft:wool", k -> new LinkedHashSet<>()).add(invItem);
            }
        }

        Map<String, List<SimpleRecipe>> byOutput = new LinkedHashMap<>();
        int totalRecipes = 0;
        if (recipes != null) {
            for (SimpleRecipe r : recipes) {
                if (r != null && !r.outputItem().isEmpty() && !r.ingredients().isEmpty()) {
                    byOutput.computeIfAbsent(r.outputItem(), k -> new ArrayList<>()).add(r);
                    totalRecipes++;
                    if (r.outputItem().endsWith("_planks")) {
                        mergedTags.computeIfAbsent("#minecraft:planks", k -> new LinkedHashSet<>()).add(r.outputItem());
                    }
                }
            }
        }

        if (normTarget.isEmpty()) {
            CraftPlan empty = new CraftPlan("", requested, false, false, List.of(), Map.of());
            return new DetailedCraftPlan(empty, false, List.of(), Map.of(),
                    new SolverMetrics(0, totalRecipes, 0, 0, 0, 0, 0, System.nanoTime() - startNs));
        }

        CompanionDagSolver solver = CompanionDagSolver.build(
                normTarget, working, byOutput, mergedTags, depthLimit);
        boolean ok = solver.solveRoot(requested);

        Map<String, Integer> missing = solver.buildMissingMap();
        boolean feasible = ok && missing.isEmpty();
        CraftPlan plan = new CraftPlan(
                normTarget,
                requested,
                feasible,
                solver.needsTable,
                Collections.unmodifiableList(new ArrayList<>(solver.steps)),
                Collections.unmodifiableMap(missing)
        );
        List<DeficitEntry> breakdown = solver.buildDeficitBreakdown();
        Map<String, Integer> directMissing = solver.buildDirectMissing(plan, working);
        SolverMetrics metrics = new SolverMetrics(
                solver.n,
                solver.indexedRecipes,
                solver.nodesVisited,
                solver.memoHits,
                solver.memoMisses,
                solver.cyclesPruned,
                solver.sccCycleNodes,
                System.nanoTime() - startNs
        );
        return new DetailedCraftPlan(plan, solver.cycleDetected, breakdown, directMissing, metrics);
    }

    /**
     * Pure-Java recipe preference scorer used to rank candidate recipes for the same output item:
     * <ol>
     *   <li>100% satisfiable directly from {@code availableStock} (inventory + storage),</li>
     *   <li>fewest directly missing ingredients,</li>
     *   <li>canonical {@code minecraft:*} recipe IDs and tag-based recipes ({@code #minecraft:*},
     *       {@code #c:*}) strictly preferred over obscure single-mod recipes
     *       (e.g. {@code aquaculture:driftwood} -&gt; {@code minecraft:oak_planks}).</li>
     * </ol>
     */
    public static int scoreRecipePreference(
            SimpleRecipe recipe,
            Map<String, Integer> availableStock,
            Map<String, Set<String>> tagSets
    ) {
        if (recipe == null || recipe.ingredients().isEmpty()) {
            return Integer.MIN_VALUE / 4;
        }
        int score = 0;
        int directMissing = 0;
        Map<String, Integer> stockCopy = availableStock == null ? Map.of() : new HashMap<>(availableStock);

        for (Map.Entry<String, Integer> ing : recipe.ingredients().entrySet()) {
            String key = ing.getKey();
            int need = ing.getValue();
            int satisfied = 0;
            if (key.startsWith("#") || key.startsWith("@alt:")) {
                Set<String> members = tagSets != null ? tagSets.getOrDefault(key, Set.of()) : Set.of();
                if (members.isEmpty()) {
                    members = VANILLA_TAGS.getOrDefault(key, Set.of());
                }
                int rem = need;
                for (String m : members) {
                    int have = stockCopy.getOrDefault(m, 0);
                    if (have > 0) {
                        int take = Math.min(have, rem);
                        stockCopy.put(m, have - take);
                        satisfied += take;
                        rem -= take;
                        if (rem <= 0) {
                            break;
                        }
                    }
                }
            } else {
                int have = stockCopy.getOrDefault(key, 0);
                int take = Math.min(have, need);
                stockCopy.put(key, have - take);
                satisfied = take;
            }
            if (satisfied < need) {
                directMissing += (need - satisfied);
            }
        }

        // (a) Strongly prefer recipes 100% satisfiable directly from available stock.
        if (directMissing == 0) {
            score += 1000;
        } else {
            // (b) Fewer directly missing ingredients.
            score -= Math.min(480, directMissing * 40);
        }

        // (c) Canonical vanilla namespace & tag-based recipes strictly preferred over obscure single-mod recipes.
        String rid = recipe.id().toLowerCase(Locale.ROOT);
        String outId = recipe.outputItem().toLowerCase(Locale.ROOT);
        boolean vanillaOutput = outId.startsWith("minecraft:");
        boolean vanillaRecipe = rid.startsWith("minecraft:");

        if (vanillaRecipe) {
            score += 220;
        } else if (vanillaOutput) {
            // Penalize non-vanilla alternate recipes that produce vanilla items (e.g. aquaculture:oak_planks_from_driftwood).
            score -= 180;
        }

        for (String key : recipe.ingredients().keySet()) {
            String low = key.toLowerCase(Locale.ROOT);
            if (low.startsWith("#minecraft:")) {
                score += 140;
            } else if (low.startsWith("#c:") || low.startsWith("#forge:")) {
                score += 90;
            } else if (low.startsWith("#")) {
                score += 45;
            } else if (low.startsWith("minecraft:")) {
                score += 30;
            } else if (!low.startsWith("@alt:") && vanillaOutput) {
                // Obscure single-mod ingredient for a vanilla output (e.g. aquaculture:driftwood).
                score -= 220;
            }
        }

        // Slight preference for simpler stations (inventory > crafting_table > stonecutter/smithing) on ties.
        if ("inventory".equals(recipe.station())) {
            score += 15;
        } else if ("crafting_table".equals(recipe.station())) {
            score += 5;
        }
        return score;
    }

    /**
     * Pure-Java candidate recipe ranker: returns a new list sorted by descending
     * {@link #scoreRecipePreference}, with deterministic tie-breaking by recipe ID.
     */
    public static List<SimpleRecipe> rankCandidateRecipes(
            List<SimpleRecipe> candidates,
            Map<String, Integer> availableStock,
            Map<String, Set<String>> tagSets
    ) {
        if (candidates == null || candidates.size() <= 1) {
            return candidates == null ? List.of() : List.copyOf(candidates);
        }
        List<SimpleRecipe> ranked = new ArrayList<>(candidates);
        ranked.sort((a, b) -> {
            int cmp = Integer.compare(
                    scoreRecipePreference(b, availableStock, tagSets),
                    scoreRecipePreference(a, availableStock, tagSets));
            if (cmp != 0) {
                return cmp;
            }
            return a.id().compareTo(b.id());
        });
        return ranked;
    }

    /**
     * Pure-Java helper that computes ONLY the base ingredients that must be withdrawn from nearby
     * storage/terminals to execute {@code plan}, given what is already in {@code invSnapshot}.
     * Intermediate items produced by earlier steps in the plan are never double-withdrawn.
     */
    public static Map<String, Integer> computeMissingBaseIngredients(
            CraftPlan plan,
            Map<String, Integer> invSnapshot
    ) {
        Map<String, Integer> toWithdraw = new LinkedHashMap<>();
        if (plan == null || plan.steps() == null || plan.steps().isEmpty()) {
            return toWithdraw;
        }
        Map<String, Integer> virtualInv = new LinkedHashMap<>();
        if (invSnapshot != null) {
            for (Map.Entry<String, Integer> e : invSnapshot.entrySet()) {
                String k = normalizeItemId(e.getKey());
                int v = e.getValue() == null ? 0 : e.getValue();
                if (!k.isEmpty() && v > 0) {
                    virtualInv.merge(k, v, Integer::sum);
                }
            }
        }
        for (CraftStep step : plan.steps()) {
            if (step == null) {
                continue;
            }
            for (Map.Entry<String, Integer> cons : step.consumedIngredients().entrySet()) {
                String itemId = normalizeItemId(cons.getKey());
                int need = cons.getValue() == null ? 0 : cons.getValue();
                if (itemId.isEmpty() || need <= 0) {
                    continue;
                }
                int have = virtualInv.getOrDefault(itemId, 0);
                if (have >= need) {
                    virtualInv.put(itemId, have - need);
                } else {
                    int shortfall = need - have;
                    virtualInv.put(itemId, 0);
                    toWithdraw.merge(itemId, shortfall, Integer::sum);
                }
            }
            int produced = step.outputPerCraft() * step.craftTimes();
            if (produced > 0 && !step.outputItem().isEmpty()) {
                virtualInv.merge(normalizeItemId(step.outputItem()), produced, Integer::sum);
            }
        }
        return toWithdraw;
    }

    /**
     * Pure-Java classifier: returns {@code true} if {@code blockId} is a Crafting Table OR an
     * AE2 / Refined Storage 2 / Simple Storage Network Crafting Terminal/Grid that provides
     * 3x3 crafting grid access.
     */
    public static boolean isCraftingTerminalOrTableBlockId(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return false;
        }
        String low = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = low.indexOf(':');
        String ns = colon >= 0 ? low.substring(0, colon) : "minecraft";
        String path = colon >= 0 ? low.substring(colon + 1) : low;

        if (path.equals("crafting_table") || path.endsWith("_crafting_table")
                || path.equals("crafting_station") || path.endsWith("_crafting_station")) {
            return true;
        }
        // AE2 / Refined Storage 2 / Simple Storage Network / Tom's / Integrated Crafting terminals
        if (path.contains("crafting_terminal") || path.contains("crafting_grid")
                || path.contains("pattern_encoding_terminal") || path.contains("pattern_grid")
                || path.equals("request_table") || path.equals("request")) {
            return true;
        }
        if ("storagenetwork".equals(ns) && (path.contains("request") || path.contains("crafting"))) {
            return true;
        }
        if ("refinedstorage".equals(ns) && path.contains("grid")) {
            return true;
        }
        if ("ae2".equals(ns) && (path.contains("terminal") || path.equals("cable_bus"))) {
            return true;
        }
        return false;
    }

    /**
     * Pure-Java fuel selector for smelting: picks the best available fuel from {@code stock}
     * in priority order (coal &gt; charcoal &gt; blaze_rod &gt; planks &gt; logs).
     */
    public static String selectPreferredFuelItem(Map<String, Integer> stock) {
        if (stock == null || stock.isEmpty()) {
            return "";
        }
        for (String pref : PREFERRED_FUELS) {
            if (stock.getOrDefault(pref, 0) > 0) {
                return pref;
            }
        }
        for (Map.Entry<String, Integer> e : stock.entrySet()) {
            if (e.getValue() == null || e.getValue() <= 0) {
                continue;
            }
            String id = normalizeItemId(e.getKey());
            if (id.endsWith("_planks") || id.endsWith("_log") || id.endsWith("_coal") || id.equals("minecraft:coal_block")) {
                return id;
            }
        }
        return "";
    }

    /**
     * Pure-Java estimate of fuel items required to smelt {@code itemsToSmelt} items.
     */
    public static int estimateFuelNeeded(String fuelItemId, int itemsToSmelt) {
        int items = Math.max(1, itemsToSmelt);
        String id = normalizeItemId(fuelItemId);
        if (id.equals("minecraft:coal_block")) {
            return Math.max(1, (items + 79) / 80);
        }
        if (id.equals("minecraft:blaze_rod")) {
            return Math.max(1, (items + 11) / 12);
        }
        if (id.equals("minecraft:coal") || id.equals("minecraft:charcoal") || id.endsWith("_coal")) {
            return Math.max(1, (items + 7) / 8);
        }
        // Planks / logs smelt 1.5 items each (3 items per 2 planks).
        return Math.max(1, (items * 2 + 2) / 3);
    }

    // -------------------------------------------------------------------------
    // Memoized dense-ID companion recipe DAG solver with O(1) cycle detection
    // -------------------------------------------------------------------------

    private static final class CompanionDagSolver {
        private record IndexedSimpleRecipe(
                SimpleRecipe recipe,
                int[] ingIds,
                int[] ingCounts,
                int outputCount,
                boolean hasTag
        ) {
        }

        final int n;
        final int targetId;
        final int maxDepth;
        final int indexedRecipes;
        final int sccCycleNodes;
        final boolean bitmaskFastPath;
        final Map<String, Integer> itemToId;
        final String[] idToItem;
        final boolean[] isTag;
        final int[][] tagMembers;
        final IndexedSimpleRecipe[][] recipesByOutput;
        final Map<String, Set<String>> tagSets;
        final long[] closureMask;
        final BitSet[] closureBits;
        final int[] maxSubgraphDepth;
        final int[] initialInv;

        int[] workingInv;
        long nonZeroInvMask;
        int[] missingRaw;
        boolean[] onStack;
        long onStackMask;
        boolean[] blockedByCycle;
        List<CraftStep> steps = new ArrayList<>();
        boolean needsTable;
        boolean cycleDetected;

        int nodesVisited;
        int memoHits;
        int memoMisses;
        int cyclesPruned;

        private final Map<MemoKey, MemoResult> memo = new HashMap<>(64);

        private CompanionDagSolver(
                int targetId,
                int maxDepth,
                int indexedRecipes,
                int sccCycleNodes,
                Map<String, Integer> itemToId,
                String[] idToItem,
                boolean[] isTag,
                int[][] tagMembers,
                IndexedSimpleRecipe[][] recipesByOutput,
                Map<String, Set<String>> tagSets,
                long[] closureMask,
                BitSet[] closureBits,
                int[] maxSubgraphDepth,
                int[] initialInv) {
            this.n = idToItem.length;
            this.targetId = targetId;
            this.maxDepth = maxDepth;
            this.indexedRecipes = indexedRecipes;
            this.sccCycleNodes = sccCycleNodes;
            this.bitmaskFastPath = this.n <= 64;
            this.itemToId = itemToId;
            this.idToItem = idToItem;
            this.isTag = isTag;
            this.tagMembers = tagMembers;
            this.recipesByOutput = recipesByOutput;
            this.tagSets = tagSets;
            this.closureMask = closureMask;
            this.closureBits = closureBits;
            this.maxSubgraphDepth = maxSubgraphDepth;
            this.initialInv = initialInv;
            this.workingInv = initialInv.clone();
            this.missingRaw = new int[n];
            this.onStack = new boolean[n];
            this.blockedByCycle = new boolean[n];
            if (bitmaskFastPath) {
                long m = 0L;
                for (int i = 0; i < n; i++) {
                    if (workingInv[i] > 0) {
                        m |= (1L << i);
                    }
                }
                this.nonZeroInvMask = m;
            }
        }

        static CompanionDagSolver build(
                String normTarget,
                Map<String, Integer> working,
                Map<String, List<SimpleRecipe>> byOutput,
                Map<String, Set<String>> mergedTags,
                int maxDepth) {
            Map<String, Integer> itemToId = new LinkedHashMap<>();
            List<String> idList = new ArrayList<>();
            Deque<String> queue = new ArrayDeque<>();
            intern(normTarget, itemToId, idList);
            queue.add(normTarget);
            while (!queue.isEmpty()) {
                String cur = queue.poll();
                if (cur.startsWith("#") || cur.startsWith("@alt:")) {
                    Set<String> members = mergedTags.get(cur);
                    if (members != null) {
                        for (String m : members) {
                            if (!itemToId.containsKey(m)) {
                                intern(m, itemToId, idList);
                                queue.add(m);
                            }
                        }
                    }
                }
                List<SimpleRecipe> recs = byOutput.get(cur);
                if (recs != null) {
                    for (SimpleRecipe r : recs) {
                        for (String ing : r.ingredients().keySet()) {
                            if (!itemToId.containsKey(ing)) {
                                intern(ing, itemToId, idList);
                                queue.add(ing);
                            }
                        }
                    }
                }
            }

            int n = idList.size();
            String[] idToItem = idList.toArray(new String[0]);
            boolean[] isTag = new boolean[n];
            int[][] tagMembers = new int[n][];
            IndexedSimpleRecipe[][] recipesByOutput = new IndexedSimpleRecipe[n][];
            int indexedRecipes = 0;

            for (int u = 0; u < n; u++) {
                String key = idToItem[u];
                isTag[u] = key.startsWith("#") || key.startsWith("@alt:");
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

                List<SimpleRecipe> recs = byOutput.get(key);
                if (recs == null || recs.isEmpty()) {
                    recipesByOutput[u] = new IndexedSimpleRecipe[0];
                } else {
                    List<IndexedSimpleRecipe> built = new ArrayList<>(recs.size());
                    for (SimpleRecipe r : recs) {
                        int sz = r.ingredients().size();
                        int[] ingIds = new int[sz];
                        int[] ingCounts = new int[sz];
                        int k = 0;
                        boolean hasTag = false;
                        for (Map.Entry<String, Integer> ie : r.ingredients().entrySet()) {
                            Integer iid = itemToId.get(ie.getKey());
                            if (iid == null) {
                                continue;
                            }
                            ingIds[k] = iid;
                            ingCounts[k] = ie.getValue();
                            if (isTag[iid]) {
                                hasTag = true;
                            }
                            k++;
                        }
                        if (k > 0) {
                            if (k < sz) {
                                ingIds = Arrays.copyOf(ingIds, k);
                                ingCounts = Arrays.copyOf(ingCounts, k);
                            }
                            built.add(new IndexedSimpleRecipe(r, ingIds, ingCounts, r.outputCount(), hasTag));
                            indexedRecipes++;
                        }
                    }
                    recipesByOutput[u] = built.toArray(new IndexedSimpleRecipe[0]);
                }
            }

            // Build adjacency lists + run iterative Tarjan SCC for cycle & closure analysis.
            int[][] adj = new int[n][];
            boolean[] selfLoop = new boolean[n];
            for (int u = 0; u < n; u++) {
                Set<Integer> outs = new LinkedHashSet<>();
                for (int m : tagMembers[u]) {
                    if (m == u) {
                        selfLoop[u] = true;
                    }
                    outs.add(m);
                }
                for (IndexedSimpleRecipe ir : recipesByOutput[u]) {
                    for (int iid : ir.ingIds) {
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
            }

            int[] disc = new int[n];
            int[] low = new int[n];
            Arrays.fill(disc, -1);
            boolean[] onTarjan = new boolean[n];
            int[] tStack = new int[n];
            int tTop = 0;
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
                int top = 0;
                dfsNode[0] = start;
                dfsEdge[0] = 0;
                disc[start] = low[start] = timer++;
                tStack[tTop++] = start;
                onTarjan[start] = true;
                while (top >= 0) {
                    int u = dfsNode[top];
                    int ei = dfsEdge[top];
                    int[] edges = adj[u];
                    if (ei < edges.length) {
                        dfsEdge[top] = ei + 1;
                        int v = edges[ei];
                        if (disc[v] == -1) {
                            disc[v] = low[v] = timer++;
                            tStack[tTop++] = v;
                            onTarjan[v] = true;
                            top++;
                            dfsNode[top] = v;
                            dfsEdge[top] = 0;
                        } else if (onTarjan[v] && disc[v] < low[u]) {
                            low[u] = disc[v];
                        }
                    } else {
                        if (low[u] == disc[u]) {
                            int cid = sccs.size();
                            int cnt = 0;
                            int scan = tTop;
                            while (true) {
                                scan--;
                                cnt++;
                                if (tStack[scan] == u) {
                                    break;
                                }
                            }
                            int[] comp = new int[cnt];
                            for (int c = 0; c < cnt; c++) {
                                int w = tStack[--tTop];
                                onTarjan[w] = false;
                                sccId[w] = cid;
                                comp[c] = w;
                            }
                            sccs.add(comp);
                        }
                        top--;
                        if (top >= 0 && low[u] < low[dfsNode[top]]) {
                            low[dfsNode[top]] = low[u];
                        }
                    }
                }
            }

            int sccCycleNodes = 0;
            long[] closureMask = n <= 64 ? new long[n] : null;
            BitSet[] closureBits = n > 64 ? new BitSet[n] : null;
            int[] maxSubgraphDepth = new int[n];

            for (int[] comp : sccs) {
                boolean cyclic = comp.length > 1 || (comp.length == 1 && selfLoop[comp[0]]);
                if (cyclic) {
                    sccCycleNodes += comp.length;
                }
                if (n <= 64) {
                    long mask = 0L;
                    int maxH = 0;
                    for (int u : comp) {
                        mask |= (1L << u);
                        for (int v : adj[u]) {
                            mask |= closureMask[v];
                            if (!cyclic && sccId[v] != sccId[u]) {
                                maxH = maxSubgraphDepth[v] >= Integer.MAX_VALUE / 8
                                        ? Integer.MAX_VALUE / 4
                                        : Math.max(maxH, 1 + maxSubgraphDepth[v]);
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
                                maxH = maxSubgraphDepth[v] >= Integer.MAX_VALUE / 8
                                        ? Integer.MAX_VALUE / 4
                                        : Math.max(maxH, 1 + maxSubgraphDepth[v]);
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

            int[] initInv = new int[n];
            for (Map.Entry<String, Integer> e : working.entrySet()) {
                Integer id = itemToId.get(e.getKey());
                if (id != null && e.getValue() > 0) {
                    initInv[id] = e.getValue();
                }
            }

            return new CompanionDagSolver(
                    itemToId.get(normTarget), maxDepth, indexedRecipes, sccCycleNodes,
                    itemToId, idToItem, isTag, tagMembers, recipesByOutput, mergedTags,
                    closureMask, closureBits, maxSubgraphDepth, initInv);
        }

        private static int intern(String key, Map<String, Integer> map, List<String> list) {
            Integer existing = map.get(key);
            if (existing != null) {
                return existing;
            }
            int id = list.size();
            map.put(key, id);
            list.add(key);
            return id;
        }

        private void setInv(int id, int val) {
            workingInv[id] = val;
            if (bitmaskFastPath) {
                if (val > 0) {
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
            setInv(id, Math.max(0, (int) Math.min((long) workingInv[id] + delta, Integer.MAX_VALUE / 2)));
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
                long m = 0L;
                for (int i = 0; i < n; i++) {
                    if (workingInv[i] > 0) {
                        m |= (1L << i);
                    }
                }
                nonZeroInvMask = m;
            }
        }

        /** Root entry: always crafts {@code requested} units of target (matching CompanionCraftingHelper semantics). */
        boolean solveRoot(int requested) {
            int[] deliveredOut = {-1};
            return solveCraftDeficit(targetId, requested, 0, deliveredOut);
        }

        /**
         * Satisfies {@code needed} units of ingredient {@code keyId}: first consumes existing stock
         * from {@code workingInv}, then crafts any remaining deficit via the memoized DAG solver.
         * Records exact concrete items consumed into {@code consumedOut}.
         */
        private boolean satisfyIngredient(
                int keyId,
                int needed,
                int depth,
                Map<String, Integer> consumedOut) {
            if (needed <= 0) {
                return true;
            }
            int remaining = needed;
            if (isTag[keyId]) {
                for (int m : tagMembers[keyId]) {
                    int have = workingInv[m];
                    if (have > 0) {
                        int take = Math.min(have, remaining);
                        setInv(m, have - take);
                        consumedOut.merge(idToItem[m], take, Integer::sum);
                        remaining -= take;
                        if (remaining == 0) {
                            return true;
                        }
                    }
                }
            } else {
                int have = workingInv[keyId];
                if (have > 0) {
                    int take = Math.min(have, remaining);
                    setInv(keyId, have - take);
                    consumedOut.merge(idToItem[keyId], take, Integer::sum);
                    remaining -= take;
                    if (remaining == 0) {
                        return true;
                    }
                }
            }

            int[] deliveredOut = {-1};
            boolean ok = solveCraftDeficit(keyId, remaining, depth, deliveredOut);
            if (ok) {
                int concreteId = deliveredOut[0] >= 0 ? deliveredOut[0] : keyId;
                consumedOut.merge(idToItem[concreteId], remaining, Integer::sum);
            }
            return ok;
        }

        /**
         * Memoized crafting solver for {@code deficit} units of {@code nodeId}.
         * Leaves ONLY true surplus ({@code produced - deficit}) in {@code workingInv} — fixing the
         * phantom-surplus bug where failed sub-crafts previously left full {@code produced} in stock.
         */
        private boolean solveCraftDeficit(int nodeId, int deficit, int depth, int[] deliveredOut) {
            if (deficit <= 0) {
                deliveredOut[0] = nodeId;
                return true;
            }
            nodesVisited++;

            // O(1) array-indexed cycle detection
            if (onStack[nodeId]) {
                cycleDetected = true;
                cyclesPruned++;
                blockedByCycle[nodeId] = true;
                missingRaw[nodeId] = safeAdd(missingRaw[nodeId], deficit);
                return false;
            }
            if (depth >= maxDepth) {
                missingRaw[nodeId] = safeAdd(missingRaw[nodeId], deficit);
                return false;
            }

            // Fast leaf check (skip memo allocation for raw leaves)
            if (!isTag[nodeId] && recipesByOutput[nodeId].length == 0) {
                missingRaw[nodeId] = safeAdd(missingRaw[nodeId], deficit);
                return false;
            }
            if (isTag[nodeId] && !hasAnyCraftableMember(nodeId)) {
                missingRaw[nodeId] = safeAdd(missingRaw[nodeId], deficit);
                return false;
            }

            int depthBucket = (maxSubgraphDepth[nodeId] < Integer.MAX_VALUE / 8
                    && depth + maxSubgraphDepth[nodeId] <= maxDepth)
                    ? -1
                    : (maxDepth - depth);
            int[] stackSlice = extractActiveStackInClosure(nodeId);
            int[] invSlice = extractNonZeroInvInClosure(nodeId);
            MemoKey key = new MemoKey(nodeId, deficit, depthBucket, stackSlice, invSlice);
            MemoResult cached = memo.get(key);
            if (cached != null) {
                memoHits++;
                applyMemoResult(cached);
                deliveredOut[0] = cached.deliveredItemId;
                return cached.feasible;
            }
            memoMisses++;

            int[] invBefore = workingInv.clone();
            int[] missBefore = missingRaw.clone();
            int stepsStart = steps.size();
            boolean prevTable = needsTable;
            boolean prevCycle = cycleDetected;
            needsTable = false;
            cycleDetected = false;

            boolean ok = isTag[nodeId]
                    ? solveTagDeficit(nodeId, deficit, depth, deliveredOut)
                    : solveItemDeficit(nodeId, deficit, depth, deliveredOut);

            boolean subNeedsTable = needsTable;
            boolean subHitCycle = !ok && cycleDetected;
            needsTable = prevTable || subNeedsTable;
            cycleDetected = prevCycle || subHitCycle;

            if (memo.size() < MAX_DAG_MEMO_ENTRIES) {
                MemoResult rec = captureMemoResult(
                        ok, subHitCycle, subNeedsTable, deliveredOut[0], invBefore, missBefore, stepsStart);
                memo.put(key, rec);
            }
            return ok;
        }

        private boolean solveTagDeficit(int tagId, int deficit, int depth, int[] deliveredOut) {
            List<Integer> craftable = new ArrayList<>();
            for (int m : tagMembers[tagId]) {
                if (recipesByOutput[m].length > 0 && !onStack[m]) {
                    craftable.add(m);
                }
            }
            if (craftable.isEmpty()) {
                missingRaw[tagId] = safeAdd(missingRaw[tagId], deficit);
                return false;
            }
            Map<String, Integer> stockView = snapshotRelevantStock();
            craftable.sort((a, b) -> {
                int pCmp = Integer.compare(directMemberPriority(b), directMemberPriority(a));
                if (pCmp != 0) {
                    return pCmp;
                }
                int sCmp = Integer.compare(bestRecipeScoreFor(b, stockView), bestRecipeScoreFor(a, stockView));
                if (sCmp != 0) {
                    return sCmp;
                }
                return idToItem[a].compareTo(idToItem[b]);
            });

            StateSnapshot base = snapshot();
            StateSnapshot bestFailed = null;
            int bestMissingSum = Integer.MAX_VALUE;
            int bestPrefScore = Integer.MIN_VALUE;
            boolean bestHitCycle = true;
            int bestDelivered = -1;

            pushStack(tagId);
            try {
                for (int memberId : craftable) {
                    restore(base);
                    int[] subDeliv = {-1};
                    if (solveCraftDeficit(memberId, deficit, depth + 1, subDeliv)) {
                        this.cycleDetected = false;
                        deliveredOut[0] = memberId;
                        return true;
                    }
                    int missSum = deltaMissingSum(base.missingRaw, this.missingRaw);
                    int prefScore = bestRecipeScoreFor(memberId, stockView);
                    boolean hitCycle = this.cycleDetected;
                    if (bestFailed == null
                            || (!hitCycle && bestHitCycle)
                            || (hitCycle == bestHitCycle && missSum < bestMissingSum)
                            || (hitCycle == bestHitCycle && missSum == bestMissingSum && prefScore > bestPrefScore)) {
                        bestFailed = snapshot();
                        bestMissingSum = missSum;
                        bestPrefScore = prefScore;
                        bestHitCycle = hitCycle;
                        bestDelivered = memberId;
                    }
                }
            } finally {
                popStack(tagId);
            }

            if (bestFailed != null) {
                restore(bestFailed);
                deliveredOut[0] = bestDelivered;
                return false;
            }
            restore(base);
            missingRaw[tagId] = safeAdd(missingRaw[tagId], deficit);
            return false;
        }

        private boolean solveItemDeficit(int itemId, int deficit, int depth, int[] deliveredOut) {
            IndexedSimpleRecipe[] raw = recipesByOutput[itemId];
            Map<String, Integer> stockView = snapshotRelevantStock();
            List<IndexedSimpleRecipe> candidates = new ArrayList<>(raw.length);
            Collections.addAll(candidates, raw);
            if (candidates.size() > 1) {
                candidates.sort((a, b) -> {
                    int cmp = Integer.compare(
                            scoreRecipePreference(b.recipe, stockView, tagSets),
                            scoreRecipePreference(a.recipe, stockView, tagSets));
                    return cmp != 0 ? cmp : a.recipe.id().compareTo(b.recipe.id());
                });
            }

            StateSnapshot base = snapshot();
            StateSnapshot bestFailed = null;
            int bestMissingSum = Integer.MAX_VALUE;
            int bestPrefScore = Integer.MIN_VALUE;
            boolean bestHitCycle = true;

            pushStack(itemId);
            try {
                for (IndexedSimpleRecipe ir : candidates) {
                    restore(base);
                    SimpleRecipe recipe = ir.recipe;
                    if (recipe.requiresTable()) {
                        needsTable = true;
                    }
                    int times = (int) (((long) deficit + ir.outputCount - 1) / ir.outputCount);
                    Map<String, Integer> consumed = new LinkedHashMap<>();
                    boolean branchOk = true;
                    for (int i = 0; i < ir.ingIds.length; i++) {
                        int reqQty = (int) Math.min((long) ir.ingCounts[i] * times, Integer.MAX_VALUE / 2);
                        if (!satisfyIngredient(ir.ingIds[i], reqQty, depth + 1, consumed)) {
                            branchOk = false;
                        }
                    }

                    int produced = (int) Math.min((long) ir.outputCount * times, Integer.MAX_VALUE / 2);
                    int surplus = Math.max(0, produced - deficit);
                    // Only surplus beyond parent's consumed deficit enters workingInv (eliminates phantom surplus!).
                    if (surplus > 0) {
                        addInv(itemId, surplus);
                    }
                    steps.add(new CraftStep(recipe.id(), idToItem[itemId], recipe.outputCount(), times, consumed,
                            recipe.requiresTable(), recipe.station()));

                    if (branchOk) {
                        this.cycleDetected = false;
                        deliveredOut[0] = itemId;
                        return true;
                    }

                    int missSum = deltaMissingSum(base.missingRaw, this.missingRaw);
                    int prefScore = scoreRecipePreference(recipe, stockView, tagSets);
                    boolean hitCycle = this.cycleDetected;
                    if (bestFailed == null
                            || (!hitCycle && bestHitCycle)
                            || (hitCycle == bestHitCycle && missSum < bestMissingSum)
                            || (hitCycle == bestHitCycle && missSum == bestMissingSum && prefScore > bestPrefScore)) {
                        bestFailed = snapshot();
                        bestMissingSum = missSum;
                        bestPrefScore = prefScore;
                        bestHitCycle = hitCycle;
                    }
                }
            } finally {
                popStack(itemId);
            }

            if (bestFailed != null) {
                restore(bestFailed);
                deliveredOut[0] = itemId;
                return false;
            }
            restore(base);
            missingRaw[itemId] = safeAdd(missingRaw[itemId], deficit);
            return false;
        }

        private boolean hasAnyCraftableMember(int tagId) {
            for (int m : tagMembers[tagId]) {
                if (recipesByOutput[m].length > 0) {
                    return true;
                }
            }
            return false;
        }

        private int directMemberPriority(int memberId) {
            int best = 0;
            for (IndexedSimpleRecipe ir : recipesByOutput[memberId]) {
                boolean allExact = !ir.hasTag;
                if (allExact) {
                    for (int i = 0; i < ir.ingIds.length; i++) {
                        if (workingInv[ir.ingIds[i]] < ir.ingCounts[i]) {
                            allExact = false;
                            break;
                        }
                    }
                    if (allExact) {
                        return 2;
                    }
                    best = Math.max(best, 1);
                }
            }
            return best;
        }

        private int bestRecipeScoreFor(int memberId, Map<String, Integer> stockView) {
            int best = Integer.MIN_VALUE;
            for (IndexedSimpleRecipe ir : recipesByOutput[memberId]) {
                best = Math.max(best, scoreRecipePreference(ir.recipe, stockView, tagSets));
            }
            return best;
        }

        private Map<String, Integer> snapshotRelevantStock() {
            Map<String, Integer> map = new HashMap<>();
            if (bitmaskFastPath) {
                long m = nonZeroInvMask;
                while (m != 0L) {
                    int b = Long.numberOfTrailingZeros(m);
                    map.put(idToItem[b], workingInv[b]);
                    m &= m - 1;
                }
                return map;
            }
            for (int i = 0; i < n; i++) {
                if (workingInv[i] > 0) {
                    map.put(idToItem[i], workingInv[i]);
                }
            }
            return map;
        }

        private int[] extractActiveStackInClosure(int nodeId) {
            if (bitmaskFastPath) {
                long m = closureMask[nodeId] & onStackMask;
                if (m == 0L) {
                    return EMPTY_INT_ARRAY;
                }
                int[] arr = new int[Long.bitCount(m)];
                int k = 0;
                while (m != 0L) {
                    int b = Long.numberOfTrailingZeros(m);
                    arr[k++] = b;
                    m &= m - 1;
                }
                return arr;
            }
            BitSet bs = closureBits[nodeId];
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
                long m = closureMask[nodeId] & nonZeroInvMask;
                if (m == 0L) {
                    return EMPTY_INT_ARRAY;
                }
                int[] arr = new int[Long.bitCount(m) * 2];
                int k = 0;
                while (m != 0L) {
                    int b = Long.numberOfTrailingZeros(m);
                    arr[k++] = b;
                    arr[k++] = workingInv[b];
                    m &= m - 1;
                }
                return arr;
            }
            BitSet bs = closureBits[nodeId];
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
                boolean subNeedsTable,
                int deliveredItemId,
                int[] invBefore,
                int[] missBefore,
                int stepsStart) {
            int invDiff = 0;
            int missDiff = 0;
            int cycCnt = 0;
            for (int i = 0; i < n; i++) {
                if (workingInv[i] != invBefore[i]) {
                    invDiff++;
                }
                if (missingRaw[i] != missBefore[i]) {
                    missDiff++;
                }
                if (hitCycle && blockedByCycle[i]) {
                    cycCnt++;
                }
            }
            int[] invDelta = invDiff == 0 ? EMPTY_INT_ARRAY : new int[invDiff * 2];
            int[] missDelta = missDiff == 0 ? EMPTY_INT_ARRAY : new int[missDiff * 2];
            int[] cycIds = cycCnt == 0 ? EMPTY_INT_ARRAY : new int[cycCnt];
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
                    cycIds[ck++] = i;
                }
            }
            List<CraftStep> deltaSteps = steps.size() > stepsStart
                    ? List.copyOf(steps.subList(stepsStart, steps.size()))
                    : List.of();
            return new MemoResult(feasible, hitCycle, subNeedsTable, deliveredItemId,
                    invDelta, missDelta, cycIds, deltaSteps);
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
            if (cached.needsTable) {
                needsTable = true;
            }
            if (cached.hitCycle) {
                cycleDetected = true;
                for (int cid : cached.cycleIds) {
                    blockedByCycle[cid] = true;
                }
            }
        }

        Map<String, Integer> buildMissingMap() {
            Map<String, Integer> map = new LinkedHashMap<>();
            for (int i = 0; i < n; i++) {
                if (missingRaw[i] > 0) {
                    map.put(idToItem[i], missingRaw[i]);
                }
            }
            return map;
        }

        List<DeficitEntry> buildDeficitBreakdown() {
            List<DeficitEntry> list = new ArrayList<>();
            for (int i = 0; i < n; i++) {
                int miss = missingRaw[i];
                if (miss <= 0) {
                    continue;
                }
                int availUsed;
                if (isTag[i]) {
                    int sum = 0;
                    for (int m : tagMembers[i]) {
                        sum += Math.max(0, initialInv[m] - workingInv[m]);
                    }
                    availUsed = sum;
                } else {
                    availUsed = Math.max(0, initialInv[i] - workingInv[i]);
                }
                int req = safeAdd(availUsed, miss);
                boolean rawLeaf = blockedByCycle[i]
                        || (!isTag[i] && recipesByOutput[i].length == 0)
                        || (isTag[i] && !hasAnyCraftableMember(i));
                String station = (!isTag[i] && recipesByOutput[i].length > 0)
                        ? recipesByOutput[i][0].recipe.station()
                        : "";
                list.add(new DeficitEntry(idToItem[i], req, availUsed, miss, rawLeaf,
                        blockedByCycle[i], station));
            }
            return Collections.unmodifiableList(list);
        }

        Map<String, Integer> buildDirectMissing(CraftPlan plan, Map<String, Integer> initStock) {
            if (plan.feasible()) {
                return Map.of();
            }
            Map<String, Integer> out = new LinkedHashMap<>();
            if (!plan.steps().isEmpty()) {
                CraftStep rootStep = plan.steps().get(plan.steps().size() - 1);
                if (rootStep.outputItem().equals(plan.targetItem())) {
                    for (IndexedSimpleRecipe ir : recipesByOutput[targetId]) {
                        if (ir.recipe.id().equals(rootStep.recipeId())) {
                            for (int i = 0; i < ir.ingIds.length; i++) {
                                int iid = ir.ingIds[i];
                                int req = (int) Math.min((long) ir.ingCounts[i] * rootStep.craftTimes(), Integer.MAX_VALUE / 2);
                                int have = isTag[iid] ? countTagInInit(iid) : initialInv[iid];
                                if (req > have) {
                                    out.put(idToItem[iid], req - have);
                                }
                            }
                            return Collections.unmodifiableMap(out);
                        }
                    }
                }
            }
            out.putAll(plan.missing());
            return Collections.unmodifiableMap(out);
        }

        private int countTagInInit(int tagId) {
            int sum = 0;
            for (int m : tagMembers[tagId]) {
                sum += initialInv[m];
            }
            return sum;
        }

        private StateSnapshot snapshot() {
            return new StateSnapshot(
                    workingInv.clone(),
                    missingRaw.clone(),
                    blockedByCycle.clone(),
                    steps.size(),
                    needsTable,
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
            needsTable = s.needsTable;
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
                boolean needsTable,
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
                boolean needsTable,
                int deliveredItemId,
                int[] invDelta,
                int[] missDelta,
                int[] cycleIds,
                List<CraftStep> steps
        ) {
        }
    }

    /**
     * Executes server-side recursive multi-step crafting for {@code companion} using
     * {@link ServerLevel#recipeAccess()} plus baseline survival chains, automatically pulling
     * missing base ingredients from nearby chests/terminals within 16 blocks.
     */
    public static JsonObject craft(OalgoCompanionEntity companion, String recipeOrItemId, int count) {
        return craft(companion, recipeOrItemId, count, true, DEFAULT_STORAGE_RADIUS, false);
    }

    /**
     * Executes server-side recursive multi-step crafting for {@code companion} with optional
     * automatic storage/terminal sourcing, multi-station support (Crafting Table/Terminal,
     * Stonecutter, Smithing Table), and AE2/RS2 terminal autocrafting fallback.
     */
    public static JsonObject craft(
            OalgoCompanionEntity companion,
            String recipeOrItemId,
            int count,
            boolean pullFromStorage,
            int storageRadius,
            boolean allowTerminalAutocraft
    ) {
        JsonObject out = new JsonObject();
        out.addProperty("action", "craft");
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            out.addProperty("ok", false);
            out.addProperty("error", "Missing companion or server level");
            return out;
        }
        String query = recipeOrItemId == null ? "" : recipeOrItemId.trim();
        if (query.isEmpty()) {
            out.addProperty("ok", false);
            out.addProperty("error", "Missing item or recipe ID");
            return out;
        }
        int requested = Math.max(1, Math.min(64, count));
        int effectiveRadius = Math.max(1, Math.min(32, storageRadius <= 0 ? DEFAULT_STORAGE_RADIUS : storageRadius));

        Optional<CompanionLockLease> leaseOpt = tryAcquireInventoryLock(
                companion.getUUID(), "craft:" + query, System.currentTimeMillis(), DEFAULT_LOCK_TTL_MS);
        if (leaseOpt.isEmpty()) {
            out.addProperty("ok", false);
            out.addProperty("crafted", 0);
            out.addProperty("error", "CRAFT_BUSY");
            out.addProperty("message", "Operazione di crafting gia' in corso per il companion.");
            return out;
        }
        CompanionLockLease lease = leaseOpt.get();
        try {
            return craftLocked(companion, level, query, requested, pullFromStorage,
                    effectiveRadius, allowTerminalAutocraft, out);
        } finally {
            releaseInventoryLock(companion.getUUID(), lease.generation());
        }
    }

    private static JsonObject craftLocked(
            OalgoCompanionEntity companion,
            ServerLevel level,
            String query,
            int requested,
            boolean pullFromStorage,
            int effectiveRadius,
            boolean allowTerminalAutocraft,
            JsonObject out
    ) {
        Map<String, Integer> invSnapshot = snapshotInventory(companion.getInventory());
        boolean hasStonecutter = hasStationAccess(level, companion, Blocks.STONECUTTER, "minecraft:stonecutter", STATION_SEARCH_RADIUS);
        boolean hasSmithing = hasStationAccess(level, companion, Blocks.SMITHING_TABLE, "minecraft:smithing_table", STATION_SEARCH_RADIUS);
        boolean hasCraftingTable = hasCraftingTableAccess(level, companion);

        Map<String, Integer> combinedStock = invSnapshot;
        if (pullFromStorage) {
            try {
                Map<String, Integer> fetched = CompanionStorageNetworkBridge.getCombinedStockMap(companion, effectiveRadius);
                if (fetched != null && !fetched.isEmpty()) {
                    combinedStock = fetched;
                }
            } catch (Throwable ignored) {
                combinedStock = invSnapshot;
            }
        }

        String targetId = resolveTargetItemId(level, query, combinedStock);

        List<SimpleRecipe> catalog = new ArrayList<>();
        Map<String, Set<String>> dynamicTags = new LinkedHashMap<>();
        // Query cached server RecipeManager index recursively (crafting + stonecutting + smithing + log/plank conversions).
        collectServerCraftingGraph(level, targetId, query, combinedStock, catalog, dynamicTags, hasStonecutter, hasSmithing);
        // Append basic survival multi-step chain recipes as fallback.
        catalog.addAll(defaultBasicRecipes());

        // 1. Try crafting from companion inventory alone first.
        DetailedCraftPlan detailed = planMultiStepDetailed(targetId, requested, invSnapshot, catalog, dynamicTags);
        CraftPlan plan = detailed.plan();
        JsonObject pulledFromStorageJson = new JsonObject();
        Map<String, Integer> pulledItemsRecord = new LinkedHashMap<>();

        // 2. If not feasible from inventory alone and pullFromStorage is enabled, try combined stock (inv + storage/terminals).
        if (!plan.feasible() && pullFromStorage && combinedStock != invSnapshot) {
            DetailedCraftPlan combinedDetailed = planMultiStepDetailed(targetId, requested, combinedStock, catalog, dynamicTags);
            CraftPlan combinedPlan = combinedDetailed.plan();
            if (combinedPlan.feasible()) {
                // Pre-validate station availability BEFORE withdrawing anything from storage (prevents stranded items!).
                String preStationErr = checkMissingRequiredStation(
                        level, companion, combinedPlan, targetId, hasStonecutter, hasSmithing,
                        hasCraftingTable, combinedStock, catalog, dynamicTags);
                if (preStationErr != null) {
                    out.addProperty("item", targetId);
                    out.addProperty("requested", requested);
                    out.add("plan", combinedPlan.toJson());
                    out.addProperty("ok", false);
                    out.addProperty("crafted", 0);
                    out.addProperty("error", preStationErr);
                    out.addProperty("message", preStationErr);
                    return out;
                }

                Map<String, Integer> toWithdraw = computeMissingBaseIngredients(combinedPlan, invSnapshot);
                boolean anyPulled = false;
                for (Map.Entry<String, Integer> req : toWithdraw.entrySet()) {
                    if (req.getValue() <= 0) {
                        continue;
                    }
                    try {
                        JsonObject w = CompanionStorageNetworkBridge.withdrawFromNearbyStorage(
                                companion, req.getKey(), req.getValue(), effectiveRadius, null);
                        int moved = (w != null && w.has("moved")) ? w.get("moved").getAsInt() : 0;
                        if (moved > 0) {
                            pulledFromStorageJson.addProperty(req.getKey(), moved);
                            pulledItemsRecord.merge(req.getKey(), moved, Integer::sum);
                            anyPulled = true;
                        }
                    } catch (Throwable ignored) {
                    }
                }
                if (anyPulled) {
                    invSnapshot = snapshotInventory(companion.getInventory());
                    detailed = planMultiStepDetailed(targetId, requested, invSnapshot, catalog, dynamicTags);
                    plan = detailed.plan();
                    if (!plan.feasible()) {
                        // Partial withdrawal race -> deposit pulled items back cleanly so inventory stays uncluttered.
                        rollbackPulledStorageItems(companion, pulledItemsRecord, effectiveRadius);
                        pulledFromStorageJson = new JsonObject();
                    }
                }
            } else {
                // Report the cleaner missing list (fewer missing items).
                if (sumValues(combinedPlan.missing()) < sumValues(plan.missing())) {
                    detailed = combinedDetailed;
                    plan = combinedPlan;
                }
            }
        }

        out.addProperty("item", targetId);
        out.addProperty("requested", requested);
        out.add("plan", plan.toJson());
        out.add("solverMetrics", detailed.metrics().toJson());
        if (!detailed.deficitBreakdown().isEmpty()) {
            JsonArray defArr = new JsonArray();
            for (DeficitEntry de : detailed.deficitBreakdown()) {
                defArr.add(de.toJson());
            }
            out.add("deficitBreakdown", defArr);
        }
        if (!pulledFromStorageJson.isEmpty()) {
            out.add("pulledFromStorage", pulledFromStorageJson);
        }

        if (!plan.feasible()) {
            boolean terminalAutocraftAvailable = false;
            try {
                Set<String> autocraftables = CompanionStorageNetworkBridge.getAutocraftableItems(
                        level, companion.blockPosition(), effectiveRadius);
                terminalAutocraftAvailable = autocraftables != null && autocraftables.contains(targetId);
            } catch (Throwable ignored) {
            }
            out.addProperty("terminalAutocraftAvailable", terminalAutocraftAvailable);

            if (terminalAutocraftAvailable && allowTerminalAutocraft) {
                try {
                    JsonObject autoRes = CompanionStorageNetworkBridge.requestTerminalAutocraft(
                            companion, targetId, requested, effectiveRadius, null);
                    if (autoRes != null) {
                        out.add("terminalAutocraft", autoRes);
                        if (autoRes.has("ok") && autoRes.get("ok").getAsBoolean()) {
                            out.addProperty("ok", true);
                            out.addProperty("crafted", 0);
                            out.addProperty("autocraftSubmitted", true);
                            out.addProperty("message", autoRes.has("message")
                                    ? autoRes.get("message").getAsString()
                                    : ("Autocraft avviato sul terminale per " + requested + "x " + targetId));
                            return out;
                        }
                    }
                } catch (Throwable ignored) {
                }
            }

            out.addProperty("ok", false);
            out.addProperty("crafted", 0);
            out.addProperty("error", "Missing ingredients for " + targetId);
            out.addProperty("message", "Ingredienti mancanti per " + targetId + ": " + plan.missing()
                    + (terminalAutocraftAvailable ? " (autocraft disponibile sul terminale!)" : ""));
            return out;
        }

        // Verify station access: Stonecutter, Smithing Table, Modded Stations, and 3x3 Crafting Table / Crafting Terminal.
        Set<String> neededStations = plan.requiredStations();
        if (neededStations.contains("stonecutter") && !hasStonecutter) {
            rollbackPulledStorageItems(companion, pulledItemsRecord, effectiveRadius);
            out.addProperty("ok", false);
            out.addProperty("crafted", 0);
            out.addProperty("error", "Stonecutter required for " + targetId);
            out.addProperty("message", "Serve uno tagliapietre (stonecutter) entro 10 blocchi o in inventario per " + targetId);
            return out;
        }
        if (neededStations.contains("smithing_table") && !hasSmithing) {
            rollbackPulledStorageItems(companion, pulledItemsRecord, effectiveRadius);
            out.addProperty("ok", false);
            out.addProperty("crafted", 0);
            out.addProperty("error", "Smithing table required for " + targetId);
            out.addProperty("message", "Serve un banco da forgiatura (smithing_table) entro 10 blocchi o in inventario per " + targetId);
            return out;
        }
        for (String st : neededStations) {
            String fam = stationFamily(st);
            if (("create".equals(fam) || "mekanism".equals(fam) || "ae2".equals(fam) || "modded".equals(fam))
                    && !hasNearbyStationId(level, companion, st, STATION_SEARCH_RADIUS)) {
                rollbackPulledStorageItems(companion, pulledItemsRecord, effectiveRadius);
                out.addProperty("ok", false);
                out.addProperty("crafted", 0);
                out.addProperty("error", "Station " + st + " required for " + targetId);
                out.addProperty("message", "Serve la stazione " + st + " entro " + STATION_SEARCH_RADIUS + " blocchi per " + targetId);
                return out;
            }
        }
        if (plan.requiresTable() && !hasCraftingTable) {
            CraftPlan tablePlan = planMultiStep("minecraft:crafting_table", 1, invSnapshot, catalog, dynamicTags);
            if (!tablePlan.feasible() && pullFromStorage && combinedStock != invSnapshot) {
                CraftPlan combinedTablePlan = planMultiStep("minecraft:crafting_table", 1, combinedStock, catalog, dynamicTags);
                if (combinedTablePlan.feasible()) {
                    Map<String, Integer> tableMissing = computeMissingBaseIngredients(combinedTablePlan, invSnapshot);
                    for (Map.Entry<String, Integer> req : tableMissing.entrySet()) {
                        try {
                            JsonObject w = CompanionStorageNetworkBridge.withdrawFromNearbyStorage(
                                    companion, req.getKey(), req.getValue(), effectiveRadius, null);
                            int moved = (w != null && w.has("moved")) ? w.get("moved").getAsInt() : 0;
                            if (moved > 0) {
                                pulledFromStorageJson.addProperty(req.getKey(),
                                        (pulledFromStorageJson.has(req.getKey()) ? pulledFromStorageJson.get(req.getKey()).getAsInt() : 0) + moved);
                                pulledItemsRecord.merge(req.getKey(), moved, Integer::sum);
                            }
                        } catch (Throwable ignored) {
                        }
                    }
                    invSnapshot = snapshotInventory(companion.getInventory());
                    tablePlan = planMultiStep("minecraft:crafting_table", 1, invSnapshot, catalog, dynamicTags);
                }
            }
            if (!tablePlan.feasible()) {
                rollbackPulledStorageItems(companion, pulledItemsRecord, effectiveRadius);
                out.addProperty("ok", false);
                out.addProperty("crafted", 0);
                out.addProperty("error", "Crafting table required for " + targetId);
                out.addProperty("message", "Serve un banco da lavoro (crafting_table) o terminale di crafting per " + targetId);
                return out;
            }
            executeSteps(level, companion, tablePlan.steps());
            Map<String, Integer> afterTableInv = snapshotInventory(companion.getInventory());
            detailed = planMultiStepDetailed(targetId, requested, afterTableInv, catalog, dynamicTags);
            plan = detailed.plan();
            out.add("plan", plan.toJson());
            if (!plan.feasible()) {
                out.addProperty("ok", false);
                out.addProperty("crafted", 0);
                out.addProperty("error", "Missing ingredients after crafting table for " + targetId);
                out.addProperty("message", "Banco da lavoro creato, ma ingredienti mancanti per "
                        + targetId + ": " + plan.missing());
                return out;
            }
        }

        int craftedFinal = executeSteps(level, companion, plan.steps());
        companion.syncEquipmentFromInventory();

        out.addProperty("ok", craftedFinal > 0);
        out.addProperty("crafted", craftedFinal);
        out.addProperty("terminalAutocraftAvailable", false);
        if (!pulledFromStorageJson.isEmpty()) {
            out.add("pulledFromStorage", pulledFromStorageJson);
        }
        out.addProperty("message", craftedFinal > 0
                ? "Crafted " + craftedFinal + "x " + targetId
                : "Failed to execute craft steps for " + targetId);
        return out;
    }

    private static String checkMissingRequiredStation(
            ServerLevel level,
            OalgoCompanionEntity companion,
            CraftPlan plan,
            String targetId,
            boolean hasStonecutter,
            boolean hasSmithing,
            boolean hasCraftingTable,
            Map<String, Integer> combinedStock,
            List<SimpleRecipe> catalog,
            Map<String, Set<String>> dynamicTags
    ) {
        Set<String> needed = plan.requiredStations();
        if (needed.contains("stonecutter") && !hasStonecutter) {
            return "Stonecutter required for " + targetId;
        }
        if (needed.contains("smithing_table") && !hasSmithing) {
            return "Smithing table required for " + targetId;
        }
        for (String st : needed) {
            String fam = stationFamily(st);
            if (("create".equals(fam) || "mekanism".equals(fam) || "ae2".equals(fam) || "modded".equals(fam))
                    && !hasNearbyStationId(level, companion, st, STATION_SEARCH_RADIUS)) {
                return "Station " + st + " required for " + targetId;
            }
        }
        if (plan.requiresTable() && !hasCraftingTable) {
            CraftPlan tablePlan = planMultiStep("minecraft:crafting_table", 1, combinedStock, catalog, dynamicTags);
            if (!tablePlan.feasible()) {
                return "Crafting table required for " + targetId;
            }
        }
        return null;
    }

    private static void rollbackPulledStorageItems(
            OalgoCompanionEntity companion,
            Map<String, Integer> pulled,
            int radius
    ) {
        if (pulled == null || pulled.isEmpty()) {
            return;
        }
        for (String itemId : pulled.keySet()) {
            try {
                CompanionStorageNetworkBridge.depositToNearbyStorage(companion, itemId, radius, null);
            } catch (Throwable ignored) {
            }
        }
    }

    private static boolean hasNearbyStationId(
            ServerLevel level,
            OalgoCompanionEntity companion,
            String stationId,
            int radius
    ) {
        String norm = normalizeStationId(stationId);
        Set<String> blockIds = resolveStationBlockIds(norm);
        for (String bid : blockIds) {
            if (companion.getInventory().countItem(bid) > 0) {
                return true;
            }
        }
        BlockPos center = companion.blockPosition();
        for (int dx = -radius; dx <= radius; dx++) {
            for (int dy = -4; dy <= 4; dy++) {
                for (int dz = -radius; dz <= radius; dz++) {
                    BlockPos p = center.offset(dx, dy, dz);
                    if (!level.isLoaded(p)) {
                        continue;
                    }
                    Identifier key = BuiltInRegistries.BLOCK.getKey(level.getBlockState(p).getBlock());
                    if (key != null && isCompatibleStationBlock(norm, key.toString())) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    /**
     * Multi-station smelting helper: finds the nearest {@code furnace}, {@code blast_furnace}, or
     * {@code smoker} within 12 blocks, resolves smelting/blasting/smoking recipe (by input OR
     * output), pulls needed input + fuel from inventory or nearby chests/terminals, loads slot 0
     * (input) and slot 1 (fuel), collects any finished output in slot 2, and returns structured JSON.
     */
    public static JsonObject smelt(
            OalgoCompanionEntity companion,
            String itemQuery,
            int count,
            int storageRadius
    ) {
        JsonObject out = new JsonObject();
        out.addProperty("action", "smelt");
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            out.addProperty("ok", false);
            out.addProperty("error", "Missing companion or server level");
            return out;
        }
        String query = itemQuery == null ? "" : itemQuery.trim();
        if (query.isEmpty()) {
            out.addProperty("ok", false);
            out.addProperty("error", "Missing item query to smelt");
            return out;
        }
        int requested = Math.max(1, Math.min(64, count));
        int effectiveRadius = Math.max(1, Math.min(32, storageRadius <= 0 ? DEFAULT_STORAGE_RADIUS : storageRadius));

        Optional<CompanionLockLease> leaseOpt = tryAcquireInventoryLock(
                companion.getUUID(), "smelt:" + query, System.currentTimeMillis(), DEFAULT_LOCK_TTL_MS);
        if (leaseOpt.isEmpty()) {
            out.addProperty("ok", false);
            out.addProperty("inputLoaded", 0);
            out.addProperty("fuelLoaded", 0);
            out.addProperty("error", "CRAFT_BUSY");
            out.addProperty("message", "Operazione di crafting/fusione gia' in corso per il companion.");
            return out;
        }
        CompanionLockLease lease = leaseOpt.get();
        try {
            return smeltLocked(companion, level, query, requested, effectiveRadius, out);
        } finally {
            releaseInventoryLock(companion.getUUID(), lease.generation());
        }
    }

    private static JsonObject smeltLocked(
            OalgoCompanionEntity companion,
            ServerLevel level,
            String query,
            int requested,
            int effectiveRadius,
            JsonObject out
    ) {

        Map<String, Integer> invSnapshot = snapshotInventory(companion.getInventory());
        Map<String, Integer> combinedStock = invSnapshot;
        try {
            Map<String, Integer> fetched = CompanionStorageNetworkBridge.getCombinedStockMap(companion, effectiveRadius);
            if (fetched != null && !fetched.isEmpty()) {
                combinedStock = fetched;
            }
        } catch (Throwable ignored) {
        }

        // Find all nearby furnace-family BlockEntities within 12 blocks (sorted nearest first).
        List<FurnaceCandidate> furnaces = findNearbyFurnaces(level, companion.blockPosition(), SMELT_SEARCH_RADIUS);
        if (furnaces.isEmpty()) {
            out.addProperty("ok", false);
            out.addProperty("inputLoaded", 0);
            out.addProperty("fuelLoaded", 0);
            out.addProperty("error", "NO_FURNACE");
            out.addProperty("message", "Nessuna fornace (furnace / blast_furnace / smoker) trovata entro "
                    + SMELT_SEARCH_RADIUS + " blocchi.");
            return out;
        }

        // Resolve matching smelting/blasting/smoking recipe (by input OR output).
        SmeltRecipeMatch match = resolveSmeltRecipe(level, query, furnaces, combinedStock);
        if (match == null) {
            out.addProperty("ok", false);
            out.addProperty("inputLoaded", 0);
            out.addProperty("fuelLoaded", 0);
            out.addProperty("error", "NO_SMELT_RECIPE");
            out.addProperty("message", "Nessuna ricetta di fusione/cottura trovata per '" + query + "'.");
            return out;
        }

        FurnaceCandidate chosen = match.furnace();
        AbstractFurnaceBlockEntity furnace = chosen.be();

        JsonObject furnacePosJson = new JsonObject();
        furnacePosJson.addProperty("x", chosen.pos().getX());
        furnacePosJson.addProperty("y", chosen.pos().getY());
        furnacePosJson.addProperty("z", chosen.pos().getZ());
        furnacePosJson.addProperty("blockId", chosen.blockId());
        out.add("furnacePos", furnacePosJson);
        out.addProperty("recipeId", match.recipeId());
        out.addProperty("inputItem", match.inputItem());
        out.addProperty("outputItem", match.outputItem());

        // 1. Collect any finished output already waiting in slot 2.
        JsonObject collectedObj = new JsonObject();
        int collectedCount = 0;
        String collectedItemId = "";
        ItemStack slot2 = furnace.getItem(2);
        if (!slot2.isEmpty()) {
            collectedItemId = itemIdOf(slot2);
            collectedCount = slot2.getCount();
            ItemStack copy = slot2.copy();
            furnace.setItem(2, ItemStack.EMPTY);
            ItemStack leftover = companion.getInventory().addItem(copy);
            if (!leftover.isEmpty()) {
                ItemEntity drop = new ItemEntity(level, companion.getX(), companion.getY() + 0.5,
                        companion.getZ(), leftover);
                drop.setDefaultPickUpDelay();
                level.addFreshEntity(drop);
            }
        }
        collectedObj.addProperty("item", collectedItemId);
        collectedObj.addProperty("count", collectedCount);
        out.add("collectedOutput", collectedObj);

        // 2. Ensure input item is available in companion inventory (pull missing from nearby storage).
        String inputItemId = match.inputItem();
        int haveInput = companion.getInventory().countItem(inputItemId);
        if (haveInput < requested) {
            int shortfall = requested - haveInput;
            try {
                CompanionStorageNetworkBridge.withdrawFromNearbyStorage(
                        companion, inputItemId, shortfall, effectiveRadius, null);
            } catch (Throwable ignored) {
            }
            haveInput = companion.getInventory().countItem(inputItemId);
        }

        // 3. Load input into furnace slot 0.
        int inputLoaded = 0;
        if (haveInput > 0) {
            Item inItem = lookupItem(inputItemId);
            if (inItem != null && inItem != Items.AIR) {
                ItemStack slot0 = furnace.getItem(0);
                int maxStack = Math.min(furnace.getMaxStackSize(), Math.max(1, inItem.getDefaultMaxStackSize()));
                int canInsert = 0;
                if (slot0.isEmpty()) {
                    canInsert = Math.min(requested, Math.min(haveInput, maxStack));
                } else if (itemIdOf(slot0).equals(inputItemId)) {
                    canInsert = Math.min(requested, Math.min(haveInput, Math.max(0, maxStack - slot0.getCount())));
                }
                if (canInsert > 0) {
                    int removed = companion.getInventory().removeExactItem(inputItemId, canInsert);
                    if (removed > 0) {
                        if (slot0.isEmpty()) {
                            furnace.setItem(0, new ItemStack(inItem, removed));
                        } else {
                            slot0.grow(removed);
                            furnace.setItem(0, slot0);
                        }
                        inputLoaded = removed;
                    }
                }
            }
        }

        // 4. Ensure fuel in furnace slot 1.
        int fuelLoaded = 0;
        String fuelItemUsed = "";
        int itemsToCook = Math.max(inputLoaded, furnace.getItem(0).getCount());
        if (itemsToCook > 0) {
            ItemStack slot1 = furnace.getItem(1);
            int currentFuelCount = slot1.isEmpty() ? 0 : slot1.getCount();
            Map<String, Integer> currentInv = snapshotInventory(companion.getInventory());
            String preferredFuel = !slot1.isEmpty() ? itemIdOf(slot1) : selectPreferredFuelItem(currentInv);
            if (preferredFuel.isEmpty()) {
                preferredFuel = selectPreferredFuelItem(combinedStock);
            }
            if (!preferredFuel.isEmpty()) {
                fuelItemUsed = preferredFuel;
                int fuelNeeded = estimateFuelNeeded(preferredFuel, itemsToCook);
                int fuelToAdd = Math.max(0, fuelNeeded - currentFuelCount);
                if (fuelToAdd > 0) {
                    int haveFuel = companion.getInventory().countItem(preferredFuel);
                    if (haveFuel < fuelToAdd) {
                        try {
                            CompanionStorageNetworkBridge.withdrawFromNearbyStorage(
                                    companion, preferredFuel, fuelToAdd - haveFuel, effectiveRadius, null);
                        } catch (Throwable ignored) {
                        }
                        haveFuel = companion.getInventory().countItem(preferredFuel);
                    }
                    Item fuelItem = lookupItem(preferredFuel);
                    if (haveFuel > 0 && fuelItem != null && fuelItem != Items.AIR) {
                        int maxFuelStack = Math.min(furnace.getMaxStackSize(), Math.max(1, fuelItem.getDefaultMaxStackSize()));
                        int canAddFuel = slot1.isEmpty()
                                ? Math.min(fuelToAdd, Math.min(haveFuel, maxFuelStack))
                                : (itemIdOf(slot1).equals(preferredFuel)
                                        ? Math.min(fuelToAdd, Math.min(haveFuel, Math.max(0, maxFuelStack - slot1.getCount())))
                                        : 0);
                        if (canAddFuel > 0) {
                            int removedFuel = companion.getInventory().removeExactItem(preferredFuel, canAddFuel);
                            if (removedFuel > 0) {
                                if (slot1.isEmpty()) {
                                    furnace.setItem(1, new ItemStack(fuelItem, removedFuel));
                                } else {
                                    slot1.grow(removedFuel);
                                    furnace.setItem(1, slot1);
                                }
                                fuelLoaded = removedFuel;
                            }
                        }
                    }
                }
            }
        }

        furnace.setChanged();
        boolean ok = inputLoaded > 0 || collectedCount > 0;
        out.addProperty("ok", ok);
        out.addProperty("inputLoaded", inputLoaded);
        out.addProperty("fuelLoaded", fuelLoaded);
        out.addProperty("fuelItem", fuelItemUsed);
        if (!ok) {
            out.addProperty("error", "MISSING_SMELT_INPUT");
            out.addProperty("message", "Nessun input disponibile (" + inputItemId + ") da caricare nella fornace.");
        } else {
            StringBuilder msg = new StringBuilder();
            if (inputLoaded > 0) {
                msg.append("Caricati ").append(inputLoaded).append("x ").append(inputItemId)
                        .append(" -> ").append(match.outputItem());
                if (fuelLoaded > 0) {
                    msg.append(" con ").append(fuelLoaded).append("x ").append(fuelItemUsed);
                }
            }
            if (collectedCount > 0) {
                if (!msg.isEmpty()) {
                    msg.append("; ");
                }
                msg.append("raccolti ").append(collectedCount).append("x ").append(collectedItemId);
            }
            out.addProperty("message", msg.toString());
        }
        return out;
    }

    private record FurnaceCandidate(BlockPos pos, String blockId, AbstractFurnaceBlockEntity be, double distSq) {
    }

    private record SmeltRecipeMatch(FurnaceCandidate furnace, String recipeId, String inputItem, String outputItem) {
    }

    private static List<FurnaceCandidate> findNearbyFurnaces(ServerLevel level, BlockPos center, int radius) {
        List<FurnaceCandidate> list = new ArrayList<>();
        for (int dx = -radius; dx <= radius; dx++) {
            for (int dy = -4; dy <= 4; dy++) {
                for (int dz = -radius; dz <= radius; dz++) {
                    BlockPos p = center.offset(dx, dy, dz);
                    if (!level.isLoaded(p)) {
                        continue;
                    }
                    BlockState state = level.getBlockState(p);
                    if (!state.hasBlockEntity()) {
                        continue;
                    }
                    BlockEntity be = level.getBlockEntity(p);
                    if (be instanceof AbstractFurnaceBlockEntity fbe) {
                        Identifier key = BuiltInRegistries.BLOCK.getKey(state.getBlock());
                        String bid = key != null ? key.toString() : "minecraft:furnace";
                        double dSq = p.distSqr(center);
                        list.add(new FurnaceCandidate(p.immutable(), bid, fbe, dSq));
                    }
                }
            }
        }
        list.sort(Comparator.comparingDouble(FurnaceCandidate::distSq));
        return list;
    }

    private static SmeltRecipeMatch resolveSmeltRecipe(
            ServerLevel level,
            String rawQuery,
            List<FurnaceCandidate> furnaces,
            Map<String, Integer> combinedStock
    ) {
        RecipeManager manager = level.recipeAccess();
        if (manager == null) {
            return null;
        }
        ContextMap ctx = SlotDisplayContext.fromLevel(level);
        String q = rawQuery.trim().toLowerCase(Locale.ROOT);
        String qNorm = normalizeItemId(resolveCraftAlias(q));

        boolean hasBlast = furnaces.stream().anyMatch(f -> f.blockId().contains("blast_furnace"));
        boolean hasSmoker = furnaces.stream().anyMatch(f -> f.blockId().contains("smoker"));
        boolean hasFurnace = furnaces.stream().anyMatch(f -> f.blockId().equals("minecraft:furnace")
                || (!f.blockId().contains("blast_furnace") && !f.blockId().contains("smoker")));

        // Prefer specialized fast furnaces if available, otherwise standard furnace.
        List<RecipeType<? extends AbstractCookingRecipe>> types = new ArrayList<>();
        if (hasBlast) {
            types.add(RecipeType.BLASTING);
        }
        if (hasSmoker) {
            types.add(RecipeType.SMOKING);
        }
        if (hasFurnace || types.isEmpty()) {
            types.add(RecipeType.SMELTING);
        }

        SmeltRecipeMatch bestMatch = null;
        int bestScore = Integer.MIN_VALUE;

        for (RecipeType<? extends AbstractCookingRecipe> type : types) {
            for (RecipeHolder<? extends AbstractCookingRecipe> holder : manager.recipeMap().byType(type)) {
                if (holder == null || holder.value() == null) {
                    continue;
                }
                AbstractCookingRecipe recipe = holder.value();
                ItemStack res = resolveFirstDisplayResult(recipe, ctx);
                String outId = res.isEmpty() ? "" : itemIdOf(res);
                if (outId.isEmpty()) {
                    continue;
                }
                Ingredient inIng = recipe.input();
                if (inIng == null || inIng.isEmpty()) {
                    continue;
                }
                List<String> inputCandidates = extractIngredientItemIds(inIng);
                if (inputCandidates.isEmpty()) {
                    continue;
                }

                boolean matchesOut = outId.equalsIgnoreCase(qNorm)
                        || outId.equalsIgnoreCase(q)
                        || outId.endsWith(":" + q);
                String matchedInput = "";
                for (String cand : inputCandidates) {
                    if (cand.equalsIgnoreCase(qNorm) || cand.equalsIgnoreCase(q) || cand.endsWith(":" + q)) {
                        matchedInput = cand;
                        break;
                    }
                }
                if (!matchesOut && matchedInput.isEmpty()) {
                    continue;
                }

                // Choose the input candidate that we actually have in stock if possible.
                String chosenInput = matchedInput;
                if (chosenInput.isEmpty()) {
                    int bestQty = -1;
                    for (String cand : inputCandidates) {
                        int qty = combinedStock.getOrDefault(cand, 0);
                        if (qty > bestQty) {
                            bestQty = qty;
                            chosenInput = cand;
                        }
                    }
                }
                if (chosenInput.isEmpty()) {
                    chosenInput = inputCandidates.get(0);
                }

                // Route to the best free/compatible furnace for THIS specific input item (never stall on occupied furnace!).
                FurnaceCandidate targetFurnace = pickBestFurnaceForTypeAndInput(furnaces, type, chosenInput);
                if (targetFurnace == null) {
                    continue;
                }

                int score = 0;
                if (combinedStock.getOrDefault(chosenInput, 0) > 0) {
                    score += 500;
                }
                if (matchesOut) {
                    score += 100;
                }
                if (type == RecipeType.BLASTING || type == RecipeType.SMOKING) {
                    score += 50;
                }
                if (holder.id().identifier().toString().startsWith("minecraft:")) {
                    score += 40;
                }
                if (score > bestScore) {
                    bestScore = score;
                    bestMatch = new SmeltRecipeMatch(
                            targetFurnace,
                            holder.id().identifier().toString(),
                            chosenInput,
                            outId);
                }
            }
        }
        return bestMatch;
    }

    private static FurnaceCandidate pickBestFurnaceForTypeAndInput(
            List<FurnaceCandidate> furnaces,
            RecipeType<? extends AbstractCookingRecipe> type,
            String inputItemId
    ) {
        String reqStation = type == RecipeType.BLASTING ? "blast_furnace"
                : (type == RecipeType.SMOKING ? "smoker" : "furnace");
        List<StationCandidate> stationCandidates = new ArrayList<>(furnaces.size());
        Map<BlockPos, FurnaceCandidate> byPos = new HashMap<>(furnaces.size() * 2);
        for (FurnaceCandidate fc : furnaces) {
            if (type == RecipeType.BLASTING && !fc.blockId().contains("blast_furnace")) {
                continue;
            }
            if (type == RecipeType.SMOKING && !fc.blockId().contains("smoker")) {
                continue;
            }
            if (type == RecipeType.SMELTING
                    && (fc.blockId().contains("blast_furnace") || fc.blockId().contains("smoker"))) {
                continue;
            }
            ItemStack slot0 = fc.be().getItem(0);
            ItemStack slot1 = fc.be().getItem(1);
            String curIn = slot0.isEmpty() ? "" : itemIdOf(slot0);
            int maxStack = slot0.isEmpty()
                    ? fc.be().getMaxStackSize()
                    : Math.min(fc.be().getMaxStackSize(), Math.max(1, slot0.getMaxStackSize()));
            stationCandidates.add(new StationCandidate(
                    fc.pos().getX(), fc.pos().getY(), fc.pos().getZ(),
                    fc.blockId(), fc.distSq(), curIn, slot0.getCount(), maxStack,
                    !slot1.isEmpty(), !slot1.isEmpty()));
            byPos.put(fc.pos(), fc);
        }
        StationCandidate chosen = selectBestStation(reqStation, inputItemId, stationCandidates);
        if (chosen != null) {
            return byPos.get(new BlockPos(chosen.x(), chosen.y(), chosen.z()));
        }
        for (FurnaceCandidate fc : furnaces) {
            if (byPos.containsKey(fc.pos()) && !fc.be().getItem(2).isEmpty()) {
                return fc;
            }
        }
        return null;
    }

    private static List<String> extractIngredientItemIds(Ingredient ing) {
        List<String> ids = new ArrayList<>();
        if (ing == null || ing.isEmpty()) {
            return ids;
        }
        try {
            if (!ing.isCustom()) {
                HolderSet<Item> vals = ing.getValues();
                if (vals != null) {
                    vals.stream().map(Holder::value).map(BuiltInRegistries.ITEM::getKey)
                            .filter(id -> id != null)
                            .map(Identifier::toString)
                            .limit(32)
                            .forEach(ids::add);
                }
            }
            if (ids.isEmpty()) {
                ing.items().map(Holder::value).map(BuiltInRegistries.ITEM::getKey)
                        .filter(id -> id != null)
                        .map(Identifier::toString)
                        .limit(32)
                        .forEach(ids::add);
            }
        } catch (RuntimeException ignored) {
        }
        return ids;
    }

    private static int executeSteps(ServerLevel level, OalgoCompanionEntity companion, List<CraftStep> steps) {
        CompanionInventory inv = companion.getInventory();
        Map<String, Integer> liveSnapshot = snapshotInventory(inv);
        if (!validateStepsAgainstStock(steps, liveSnapshot)) {
            return 0;
        }
        int lastProduced = 0;
        for (CraftStep step : steps) {
            List<Map.Entry<String, Integer>> actuallyRemoved = new ArrayList<>();
            boolean stepOk = true;
            for (Map.Entry<String, Integer> cons : step.consumedIngredients().entrySet()) {
                int need = cons.getValue();
                if (need <= 0) {
                    continue;
                }
                int removed = inv.removeExactItem(cons.getKey(), need);
                if (removed < need) {
                    removed += inv.removeItemByQuery(cons.getKey(), need - removed);
                }
                if (removed > 0) {
                    actuallyRemoved.add(Map.entry(cons.getKey(), removed));
                }
                if (removed < need) {
                    stepOk = false;
                    break;
                }
            }
            if (!stepOk) {
                for (Map.Entry<String, Integer> back : actuallyRemoved) {
                    Item backItem = lookupItem(back.getKey());
                    if (backItem != null && backItem != Items.AIR) {
                        int rem = back.getValue();
                        while (rem > 0) {
                            int sz = Math.min(rem, Math.max(1, backItem.getDefaultMaxStackSize()));
                            ItemStack leftover = inv.addItem(new ItemStack(backItem, sz));
                            if (!leftover.isEmpty()) {
                                ItemEntity drop = new ItemEntity(level, companion.getX(), companion.getY() + 0.5,
                                        companion.getZ(), leftover);
                                drop.setDefaultPickUpDelay();
                                level.addFreshEntity(drop);
                            }
                            rem -= sz;
                        }
                    }
                }
                return 0;
            }
            Item outItem = lookupItem(step.outputItem());
            if (outItem == null || outItem == Items.AIR) {
                continue;
            }
            int total = step.outputPerCraft() * step.craftTimes();
            int remaining = total;
            while (remaining > 0) {
                int stackSize = Math.min(remaining, Math.max(1, outItem.getDefaultMaxStackSize()));
                ItemStack stack = new ItemStack(outItem, stackSize);
                ItemStack leftover = inv.addItem(stack);
                if (!leftover.isEmpty()) {
                    ItemEntity drop = new ItemEntity(level, companion.getX(), companion.getY() + 0.5,
                            companion.getZ(), leftover);
                    drop.setDefaultPickUpDelay();
                    level.addFreshEntity(drop);
                }
                remaining -= stackSize;
            }
            lastProduced = total;
        }
        return lastProduced;
    }

    private record CachedRecipeIndex(
            WeakReference<RecipeManager> managerRef,
            int recipeCount,
            Map<String, List<RecipeHolder<CraftingRecipe>>> craftingByOutput,
            Map<String, List<RecipeHolder<StonecutterRecipe>>> stonecuttingByOutput,
            Map<String, List<RecipeHolder<SmithingRecipe>>> smithingByOutput,
            List<RecipeHolder<CraftingRecipe>> plankRecipes,
            Set<String> discoveredPlankIds
    ) {
        boolean matches(RecipeManager manager, int currentCount) {
            return managerRef.get() == manager && recipeCount == currentCount;
        }
    }

    private static CachedRecipeIndex getOrBuildServerRecipeIndex(ServerLevel level, RecipeManager manager) {
        int totalSize = manager.getRecipes().size();
        CachedRecipeIndex existing = cachedServerIndex;
        if (existing != null && existing.matches(manager, totalSize)) {
            return existing;
        }
        ContextMap ctx = SlotDisplayContext.fromLevel(level);
        Map<String, List<RecipeHolder<CraftingRecipe>>> crafting = new HashMap<>();
        Map<String, List<RecipeHolder<StonecutterRecipe>>> stonecutting = new HashMap<>();
        Map<String, List<RecipeHolder<SmithingRecipe>>> smithing = new HashMap<>();
        List<RecipeHolder<CraftingRecipe>> planks = new ArrayList<>();
        Set<String> plankIds = new LinkedHashSet<>();

        for (RecipeHolder<CraftingRecipe> holder : manager.recipeMap().byType(RecipeType.CRAFTING)) {
            if (holder == null || holder.value() == null) {
                continue;
            }
            ItemStack result = resolveFirstDisplayResult(holder.value(), ctx);
            if (result.isEmpty()) {
                continue;
            }
            String outId = itemIdOf(result);
            if (outId.isEmpty()) {
                continue;
            }
            crafting.computeIfAbsent(outId, k -> new ArrayList<>()).add(holder);
            if (outId.endsWith("_planks")) {
                planks.add(holder);
                plankIds.add(outId);
            }
        }
        for (RecipeHolder<StonecutterRecipe> holder : manager.recipeMap().byType(RecipeType.STONECUTTING)) {
            if (holder == null || holder.value() == null) {
                continue;
            }
            ItemStack result = resolveFirstDisplayResult(holder.value(), ctx);
            if (result.isEmpty()) {
                continue;
            }
            String outId = itemIdOf(result);
            if (!outId.isEmpty()) {
                stonecutting.computeIfAbsent(outId, k -> new ArrayList<>()).add(holder);
            }
        }
        for (RecipeHolder<SmithingRecipe> holder : manager.recipeMap().byType(RecipeType.SMITHING)) {
            if (holder == null || holder.value() == null) {
                continue;
            }
            ItemStack result = resolveFirstDisplayResult(holder.value(), ctx);
            if (result.isEmpty()) {
                continue;
            }
            String outId = itemIdOf(result);
            if (!outId.isEmpty()) {
                smithing.computeIfAbsent(outId, k -> new ArrayList<>()).add(holder);
            }
        }
        planks.sort(Comparator.comparingInt(
                (RecipeHolder<?> h) -> h.id().identifier().toString().startsWith("minecraft:") ? 0 : 1)
                .thenComparing(h -> h.id().identifier().toString()));

        CachedRecipeIndex built = new CachedRecipeIndex(
                new WeakReference<>(manager), totalSize, crafting, stonecutting, smithing, planks, plankIds);
        cachedServerIndex = built;
        return built;
    }

    /**
     * Collects live server crafting (plus stonecutting &amp; smithing) recipes recursively via BFS
     * from {@code targetId} (up to depth 4) using a weakly-cached {@link RecipeManager} index,
     * sorting canonical {@code minecraft:*} recipes first and preserving full tag and multi-choice
     * ingredient sets in {@code dynamicTags}.
     */
    static void collectServerCraftingGraph(
            ServerLevel level,
            String targetId,
            String rawQuery,
            Map<String, Integer> invSnapshot,
            List<SimpleRecipe> out,
            Map<String, Set<String>> dynamicTags,
            boolean includeStonecutter,
            boolean includeSmithing
    ) {
        RecipeManager manager = level.recipeAccess();
        if (manager == null) {
            return;
        }
        ContextMap ctx = SlotDisplayContext.fromLevel(level);
        CachedRecipeIndex idx = getOrBuildServerRecipeIndex(level, manager);
        if (!idx.discoveredPlankIds().isEmpty()) {
            dynamicTags.computeIfAbsent("#minecraft:planks", k -> new LinkedHashSet<>())
                    .addAll(idx.discoveredPlankIds());
        }

        int[] altCounter = {0};
        Set<String> visitedOutputs = new HashSet<>();
        Deque<String> frontier = new ArrayDeque<>();
        Deque<Integer> depths = new ArrayDeque<>();
        frontier.add(targetId);
        depths.add(0);
        visitedOutputs.add(targetId);

        // Also seed planks/logs conversions if inventory/storage contains logs.
        boolean hasAnyLog = false;
        if (invSnapshot != null) {
            for (String invItem : invSnapshot.keySet()) {
                if (CompanionActionExecutor.isModdedLogId(invItem)) {
                    hasAnyLog = true;
                    dynamicTags.computeIfAbsent("#minecraft:logs", k -> new LinkedHashSet<>()).add(invItem);
                }
            }
        }
        if (hasAnyLog) {
            for (RecipeHolder<CraftingRecipe> plankHolder : idx.plankRecipes()) {
                ItemStack res = resolveFirstDisplayResult(plankHolder.value(), ctx);
                if (res.isEmpty()) {
                    continue;
                }
                SimpleRecipe conv = convertServerRecipe(
                        plankHolder.id().identifier().toString(),
                        plankHolder.value(),
                        itemIdOf(res),
                        res.getCount(),
                        dynamicTags,
                        altCounter);
                if (conv != null) {
                    out.add(conv);
                }
            }
        }

        int totalCollected = 0;
        while (!frontier.isEmpty() && totalCollected < 160) {
            String curOutput = frontier.poll();
            int depth = depths.poll();

            List<RecipeHolder<?>> holders = new ArrayList<>();
            List<RecipeHolder<CraftingRecipe>> cList = idx.craftingByOutput().get(curOutput);
            if (cList != null) {
                holders.addAll(cList);
            }
            if (includeStonecutter) {
                List<RecipeHolder<StonecutterRecipe>> scList = idx.stonecuttingByOutput().get(curOutput);
                if (scList != null) {
                    holders.addAll(scList);
                }
            }
            if (includeSmithing) {
                List<RecipeHolder<SmithingRecipe>> smList = idx.smithingByOutput().get(curOutput);
                if (smList != null) {
                    holders.addAll(smList);
                }
            }
            if (holders.isEmpty()) {
                continue;
            }
            // Sort canonical minecraft:* recipes FIRST so obscure mod recipes never crowd them out!
            holders.sort(Comparator.comparingInt((RecipeHolder<?> h) -> {
                        String rid = h.id().identifier().toString();
                        boolean isCrafting = h.value() instanceof CraftingRecipe;
                        int nsRank = rid.startsWith("minecraft:") ? 0 : 1;
                        return nsRank * 2 + (isCrafting ? 0 : 1);
                    })
                    .thenComparing(h -> h.id().identifier().toString()));

            int perOutput = 0;
            for (RecipeHolder<?> holder : holders) {
                if (perOutput >= 16 || totalCollected >= 160) {
                    break;
                }
                ItemStack res = resolveFirstDisplayResult(holder.value(), ctx);
                if (res.isEmpty()) {
                    continue;
                }
                SimpleRecipe converted = convertServerRecipe(
                        holder.id().identifier().toString(),
                        holder.value(),
                        itemIdOf(res),
                        res.getCount(),
                        dynamicTags,
                        altCounter);
                if (converted == null) {
                    continue;
                }
                out.add(converted);
                perOutput++;
                totalCollected++;

                if (depth < MAX_SERVER_BFS_DEPTH) {
                    for (String ingKey : converted.ingredients().keySet()) {
                        if (ingKey.startsWith("#") || ingKey.startsWith("@alt:")) {
                            Set<String> members = dynamicTags.getOrDefault(ingKey, Set.of());
                            int seeded = 0;
                            for (String m : members) {
                                if (seeded >= 4) {
                                    break;
                                }
                                if (hasOutputInIndex(idx, m, includeStonecutter, includeSmithing)
                                        && visitedOutputs.add(m)) {
                                    frontier.add(m);
                                    depths.add(depth + 1);
                                    seeded++;
                                }
                            }
                        } else if (hasOutputInIndex(idx, ingKey, includeStonecutter, includeSmithing)
                                && visitedOutputs.add(ingKey)) {
                            frontier.add(ingKey);
                            depths.add(depth + 1);
                        }
                    }
                }
            }
        }
    }

    private static boolean hasOutputInIndex(
            CachedRecipeIndex idx,
            String itemId,
            boolean includeStonecutter,
            boolean includeSmithing
    ) {
        if (idx.craftingByOutput().containsKey(itemId)) {
            return true;
        }
        if (includeStonecutter && idx.stonecuttingByOutput().containsKey(itemId)) {
            return true;
        }
        return includeSmithing && idx.smithingByOutput().containsKey(itemId);
    }

    private static ItemStack resolveFirstDisplayResult(Recipe<?> recipe, ContextMap ctx) {
        try {
            List<RecipeDisplay> displays = recipe.display();
            if (displays != null && !displays.isEmpty()) {
                ItemStack stack = displays.getFirst().result().resolveForFirstStack(ctx);
                if (stack != null && !stack.isEmpty()) {
                    return stack;
                }
            }
        } catch (Exception ignored) {
            // Fall through safely if a modded recipe display requires extra context.
        }
        return ItemStack.EMPTY;
    }

    private static SimpleRecipe convertServerRecipe(
            String recipeKey,
            Recipe<?> recipe,
            String outId,
            int outCount,
            Map<String, Set<String>> dynamicTags,
            int[] altCounter
    ) {
        if (recipe instanceof StonecutterRecipe || recipe instanceof SingleItemRecipe) {
            SingleItemRecipe single = (SingleItemRecipe) recipe;
            Ingredient in = single.input();
            if (in == null || in.isEmpty()) {
                return null;
            }
            String resolved = resolveIngredientKey(in, dynamicTags, altCounter);
            if (resolved.isEmpty()) {
                return null;
            }
            return new SimpleRecipe(recipeKey, outId, Math.max(1, outCount),
                    Map.of(resolved, 1), false, "stonecutter");
        }

        PlacementInfo info = recipe.placementInfo();
        if (info == null || info.isImpossibleToPlace()) {
            return null;
        }
        List<Ingredient> ingredients = info.ingredients();
        if (ingredients == null || ingredients.isEmpty()) {
            return null;
        }
        Map<String, Integer> req = new LinkedHashMap<>();
        for (Ingredient ing : ingredients) {
            if (ing == null || ing.isEmpty()) {
                continue;
            }
            String resolved = resolveIngredientKey(ing, dynamicTags, altCounter);
            if (resolved.isEmpty()) {
                return null;
            }
            req.merge(resolved, 1, Integer::sum);
        }
        if (req.isEmpty()) {
            return null;
        }
        if (recipe instanceof SmithingRecipe) {
            return new SimpleRecipe(recipeKey, outId, Math.max(1, outCount), req, false, "smithing_table");
        }
        boolean requiresTable = ingredients.size() > 4;
        if (recipe instanceof ShapedRecipe shaped) {
            requiresTable = shaped.getWidth() > 2 || shaped.getHeight() > 2;
        }
        return new SimpleRecipe(recipeKey, outId, Math.max(1, outCount), req, requiresTable,
                requiresTable ? "crafting_table" : "inventory");
    }

    static String resolveIngredientKey(
            Ingredient ing,
            Map<String, Set<String>> dynamicTags,
            int[] altCounter
    ) {
        if (ing == null || ing.isEmpty()) {
            return "";
        }
        String tagKey = "";
        HolderSet<Item> values = null;
        if (!ing.isCustom()) {
            try {
                values = ing.getValues();
                if (values != null) {
                    tagKey = values.unwrapKey().map(k -> "#" + k.location()).orElse("");
                }
            } catch (RuntimeException ignored) {
                values = null;
            }
        }
        Set<String> ids = new LinkedHashSet<>();
        try {
            if (values != null) {
                values.stream().map(Holder::value).map(BuiltInRegistries.ITEM::getKey)
                        .filter(id -> id != null)
                        .map(Identifier::toString)
                        .limit(64)
                        .forEach(ids::add);
            } else {
                ing.items().map(Holder::value).map(BuiltInRegistries.ITEM::getKey)
                        .filter(id -> id != null)
                        .map(Identifier::toString)
                        .limit(64)
                        .forEach(ids::add);
            }
        } catch (RuntimeException ignored) {
            return "";
        }
        if (ids.isEmpty()) {
            return "";
        }
        if (!tagKey.isEmpty()) {
            dynamicTags.computeIfAbsent(tagKey, k -> new LinkedHashSet<>()).addAll(ids);
            return tagKey;
        }
        if (ids.size() == 1) {
            return ids.iterator().next();
        }
        // Check if this multi-item ingredient matches a known baseline tag.
        String first = ids.iterator().next();
        for (Map.Entry<String, Set<String>> tag : VANILLA_TAGS.entrySet()) {
            if (tag.getValue().contains(first)) {
                dynamicTags.computeIfAbsent(tag.getKey(), k -> new LinkedHashSet<>()).addAll(ids);
                return tag.getKey();
            }
        }
        // Preserve ALL alternative items in a synthetic @alt key instead of dropping alternatives!
        String altKey = "@alt:" + (++altCounter[0]);
        dynamicTags.put(altKey, ids);
        return altKey;
    }

    private static boolean hasCraftingTableAccess(ServerLevel level, OalgoCompanionEntity companion) {
        if (companion.getInventory().countItem("minecraft:crafting_table") > 0) {
            return true;
        }
        BlockPos center = companion.blockPosition();
        for (int dx = -TABLE_SEARCH_RADIUS; dx <= TABLE_SEARCH_RADIUS; dx++) {
            for (int dy = -4; dy <= 4; dy++) {
                for (int dz = -TABLE_SEARCH_RADIUS; dz <= TABLE_SEARCH_RADIUS; dz++) {
                    BlockPos p = center.offset(dx, dy, dz);
                    if (!level.isLoaded(p)) {
                        continue;
                    }
                    BlockState state = level.getBlockState(p);
                    if (state.is(Blocks.CRAFTING_TABLE)) {
                        return true;
                    }
                    Identifier key = BuiltInRegistries.BLOCK.getKey(state.getBlock());
                    if (key != null && isCraftingTerminalOrTableBlockId(key.toString())) {
                        return true;
                    }
                }
            }
        }
        try {
            if (CompanionStorageNetworkBridge.hasNearbyCraftingTerminal(level, center, TABLE_SEARCH_RADIUS)) {
                return true;
            }
        } catch (Throwable ignored) {
        }
        return false;
    }

    private static boolean hasStationAccess(
            ServerLevel level,
            OalgoCompanionEntity companion,
            Block stationBlock,
            String itemId,
            int radius
    ) {
        if (companion.getInventory().countItem(itemId) > 0) {
            return true;
        }
        BlockPos center = companion.blockPosition();
        for (int dx = -radius; dx <= radius; dx++) {
            for (int dy = -4; dy <= 4; dy++) {
                for (int dz = -radius; dz <= radius; dz++) {
                    BlockPos p = center.offset(dx, dy, dz);
                    if (level.isLoaded(p) && level.getBlockState(p).is(stationBlock)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    static String resolveTargetItemId(ServerLevel level, String query, Map<String, Integer> invSnapshot) {
        String aliased = resolveCraftAlias(query);
        // If caller asked for generic "planks", prefer matching planks for a log already in inventory.
        if (aliased.equals("minecraft:oak_planks") && query.trim().equalsIgnoreCase("planks") && invSnapshot != null) {
            for (String invItem : invSnapshot.keySet()) {
                if (invItem.endsWith("_log")) {
                    String candidatePlank = invItem.substring(0, invItem.length() - 4) + "_planks";
                    if (lookupItem(candidatePlank) != null && lookupItem(candidatePlank) != Items.AIR) {
                        return candidatePlank;
                    }
                }
            }
        }
        String norm = normalizeItemId(aliased);
        if (lookupItem(norm) != null && lookupItem(norm) != Items.AIR) {
            return norm;
        }
        String lower = aliased.toLowerCase(Locale.ROOT);
        for (Identifier key : BuiltInRegistries.ITEM.keySet()) {
            if (key.getPath().equals(lower) || key.toString().equals(lower)) {
                return key.toString();
            }
        }
        // Check RecipeManager recipe key exact match if caller passed a recipe ID.
        RecipeManager manager = level.recipeAccess();
        if (manager != null) {
            ContextMap ctx = SlotDisplayContext.fromLevel(level);
            for (RecipeHolder<CraftingRecipe> holder : manager.recipeMap().byType(RecipeType.CRAFTING)) {
                if (holder.id().identifier().toString().equalsIgnoreCase(query)) {
                    ItemStack res = resolveFirstDisplayResult(holder.value(), ctx);
                    if (!res.isEmpty()) {
                        return itemIdOf(res);
                    }
                }
            }
        }
        return norm;
    }

    /**
     * Maps common English &amp; Italian shorthand crafting names to canonical item IDs.
     */
    public static String resolveCraftAlias(String raw) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        String s = raw.trim().toLowerCase(Locale.ROOT);
        return switch (s) {
            case "planks", "assi", "assi_di_legno" -> "minecraft:oak_planks";
            case "sticks", "bastoni", "bastoncini" -> "minecraft:stick";
            case "table", "bench", "workbench", "banco", "banco_da_lavoro" -> "minecraft:crafting_table";
            case "cassa", "baule" -> "minecraft:chest";
            case "torches", "torcia", "torce" -> "minecraft:torch";
            case "fornace" -> "minecraft:furnace";
            case "door", "porta" -> "minecraft:oak_door";
            case "bed", "letto" -> "minecraft:white_bed";
            case "pickaxe", "piccone" -> "minecraft:wooden_pickaxe";
            case "axe", "ascia" -> "minecraft:wooden_axe";
            case "sword", "spada" -> "minecraft:wooden_sword";
            case "shovel", "pala" -> "minecraft:wooden_shovel";
            case "ladder", "scala" -> "minecraft:ladder";
            case "fence", "recinzione" -> "minecraft:oak_fence";
            case "bucket", "secchio" -> "minecraft:bucket";
            case "shield", "scudo" -> "minecraft:shield";
            case "bread", "pane" -> "minecraft:bread";
            default -> s;
        };
    }

    private static Map<String, Integer> snapshotInventory(CompanionInventory inv) {
        Map<String, Integer> counts = new LinkedHashMap<>();
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack s = inv.getItem(i);
            if (!s.isEmpty()) {
                counts.merge(itemIdOf(s), s.getCount(), Integer::sum);
            }
        }
        return counts;
    }

    private static Item lookupItem(String itemId) {
        Identifier id = Identifier.tryParse(normalizeItemId(itemId));
        if (id == null) {
            return null;
        }
        return BuiltInRegistries.ITEM.containsKey(id) ? BuiltInRegistries.ITEM.getValue(id) : null;
    }

    private static String itemIdOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key != null ? key.toString() : "";
    }

    private static int directMatchPriority(List<SimpleRecipe> recipes, Map<String, Integer> inv) {
        if (recipes == null || recipes.isEmpty() || inv == null || inv.isEmpty()) {
            return 0;
        }
        int best = 0;
        for (SimpleRecipe r : recipes) {
            boolean allExactInInv = true;
            boolean hasTag = false;
            for (Map.Entry<String, Integer> e : r.ingredients().entrySet()) {
                String k = e.getKey();
                if (k.startsWith("#") || k.startsWith("@alt:")) {
                    hasTag = true;
                    allExactInInv = false;
                } else if (inv.getOrDefault(k, 0) < e.getValue()) {
                    allExactInInv = false;
                }
            }
            if (allExactInInv && !hasTag) {
                return 2;
            }
            if (!hasTag) {
                best = Math.max(best, 1);
            }
        }
        return best;
    }

    private static int sumValues(Map<String, Integer> map) {
        int sum = 0;
        for (int v : map.values()) {
            sum += v;
        }
        return sum;
    }

    public static String normalizeItemId(String raw) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        String s = raw.trim().toLowerCase(Locale.ROOT);
        int bracket = s.indexOf('[');
        if (bracket >= 0) {
            s = s.substring(0, bracket);
        }
        if (s.startsWith("#") || s.startsWith("@alt:")) {
            return s;
        }
        return s.contains(":") ? s : "minecraft:" + s;
    }

    private static String normalizeIngredientKey(String raw) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        String s = raw.trim().toLowerCase(Locale.ROOT);
        if (s.startsWith("@alt:")) {
            return s;
        }
        if (s.startsWith("#")) {
            return s.contains(":") ? s : "#minecraft:" + s.substring(1);
        }
        return s.contains(":") ? s : "minecraft:" + s;
    }
}
