package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.ArrayDeque;
import java.util.ArrayList;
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
import java.util.Set;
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
    private static final int TABLE_SEARCH_RADIUS = 10;
    private static final int STATION_SEARCH_RADIUS = 10;
    private static final int SMELT_SEARCH_RADIUS = 12;
    private static final int MAX_SERVER_BFS_DEPTH = 4;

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
     * {@code @alt:*} ingredients).
     */
    public static CraftPlan planMultiStep(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            List<SimpleRecipe> recipes,
            Map<String, Set<String>> dynamicTagSets
    ) {
        String normTarget = normalizeItemId(resolveCraftAlias(targetItem));
        int requested = Math.max(1, count);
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

        // Merge baseline vanilla tags + live server/dynamic tag sets + modded log items in inventory.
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
        // Automatically recognize any modded logs/planks/wool present in inventory for tag matching.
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
        if (recipes != null) {
            for (SimpleRecipe r : recipes) {
                if (r != null && !r.outputItem().isEmpty() && !r.ingredients().isEmpty()) {
                    byOutput.computeIfAbsent(r.outputItem(), k -> new ArrayList<>()).add(r);
                    // Ensure modded plank recipes are registered under #minecraft:planks too!
                    if (r.outputItem().endsWith("_planks")) {
                        mergedTags.computeIfAbsent("#minecraft:planks", k -> new LinkedHashSet<>()).add(r.outputItem());
                    }
                }
            }
        }

        List<CraftStep> steps = new ArrayList<>();
        Map<String, Integer> missing = new LinkedHashMap<>();
        Set<String> visiting = new LinkedHashSet<>();
        boolean[] needsTable = {false};

        boolean ok = planCraftOutput(normTarget, requested, working, byOutput, mergedTags,
                steps, missing, visiting, needsTable, 0);
        return new CraftPlan(normTarget, requested, ok && missing.isEmpty(), needsTable[0], steps, missing);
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

    private static boolean planCraftOutput(
            String item,
            int needed,
            Map<String, Integer> inv,
            Map<String, List<SimpleRecipe>> byOutput,
            Map<String, Set<String>> tagSets,
            List<CraftStep> steps,
            Map<String, Integer> missing,
            Set<String> visiting,
            boolean[] needsTable,
            int depth
    ) {
        if (needed <= 0) {
            return true;
        }
        if (depth >= DEFAULT_MAX_DEPTH || visiting.contains(item)) {
            missing.merge(item, needed, Integer::sum);
            return false;
        }
        List<SimpleRecipe> rawCandidates = byOutput.get(item);
        if (rawCandidates == null || rawCandidates.isEmpty()) {
            missing.merge(item, needed, Integer::sum);
            return false;
        }
        // Rank candidates by stock satisfiability, fewest missing, and canonical vanilla/tag preference!
        List<SimpleRecipe> candidates = rankCandidateRecipes(rawCandidates, inv, tagSets);

        Map<String, Integer> bestInv = null;
        List<CraftStep> bestSteps = null;
        Map<String, Integer> bestMissing = null;
        int bestMissingTotal = Integer.MAX_VALUE;
        int bestPrefScore = Integer.MIN_VALUE;
        boolean bestNeedsTable = false;

        visiting.add(item);
        try {
            for (SimpleRecipe recipe : candidates) {
                Map<String, Integer> trialInv = new LinkedHashMap<>(inv);
                List<CraftStep> trialSteps = new ArrayList<>(steps);
                Map<String, Integer> trialMissing = new LinkedHashMap<>(missing);
                boolean[] trialTable = {needsTable[0] || recipe.requiresTable()};
                Map<String, Integer> consumed = new LinkedHashMap<>();

                int times = (needed + recipe.outputCount() - 1) / recipe.outputCount();
                boolean branchOk = true;
                for (Map.Entry<String, Integer> ing : recipe.ingredients().entrySet()) {
                    int reqQty = ing.getValue() * times;
                    if (!satisfyIngredient(ing.getKey(), reqQty, trialInv, byOutput, tagSets,
                            trialSteps, trialMissing, visiting, trialTable, consumed, depth + 1)) {
                        branchOk = false;
                    }
                }
                int produced = recipe.outputCount() * times;
                trialInv.merge(item, produced, Integer::sum);
                trialSteps.add(new CraftStep(recipe.id(), item, recipe.outputCount(), times, consumed,
                        recipe.requiresTable(), recipe.station()));

                if (branchOk) {
                    inv.clear();
                    inv.putAll(trialInv);
                    steps.clear();
                    steps.addAll(trialSteps);
                    missing.clear();
                    missing.putAll(trialMissing);
                    needsTable[0] = trialTable[0];
                    return true;
                }
                int trialMissingTotal = sumValues(trialMissing);
                int prefScore = scoreRecipePreference(recipe, inv, tagSets);
                if (bestMissing == null
                        || trialMissingTotal < bestMissingTotal
                        || (trialMissingTotal == bestMissingTotal && prefScore > bestPrefScore)) {
                    bestInv = trialInv;
                    bestSteps = trialSteps;
                    bestMissing = trialMissing;
                    bestMissingTotal = trialMissingTotal;
                    bestPrefScore = prefScore;
                    bestNeedsTable = trialTable[0];
                }
            }
        } finally {
            visiting.remove(item);
        }

        if (bestInv != null) {
            inv.clear();
            inv.putAll(bestInv);
            steps.clear();
            steps.addAll(bestSteps);
            missing.clear();
            missing.putAll(bestMissing);
            needsTable[0] = bestNeedsTable;
        }
        return false;
    }

    private static boolean satisfyIngredient(
            String key,
            int needed,
            Map<String, Integer> inv,
            Map<String, List<SimpleRecipe>> byOutput,
            Map<String, Set<String>> tagSets,
            List<CraftStep> steps,
            Map<String, Integer> missing,
            Set<String> visiting,
            boolean[] needsTable,
            Map<String, Integer> consumed,
            int depth
    ) {
        int remaining = needed;
        if (key.startsWith("#") || key.startsWith("@alt:")) {
            Set<String> members = tagSets.getOrDefault(key, Set.of());
            // 1. Consume any matching items already present in inventory first.
            for (String member : members) {
                int have = inv.getOrDefault(member, 0);
                if (have > 0) {
                    int take = Math.min(have, remaining);
                    inv.put(member, have - take);
                    consumed.merge(member, take, Integer::sum);
                    remaining -= take;
                    if (remaining == 0) {
                        return true;
                    }
                }
            }
            // 2. Recursively try crafting any craftable member of this tag/alternative set
            //    (e.g., modded logs -> modded planks, or vanilla logs -> planks, or nuggets -> ingots).
            if (remaining > 0) {
                List<String> craftableMembers = new ArrayList<>();
                for (String member : members) {
                    if (byOutput.containsKey(member) && !visiting.contains(member)) {
                        craftableMembers.add(member);
                    }
                }
                // Prefer members that have an exact direct-ingredient recipe matching items already in inventory
                // (e.g. latexcraft:latex_tree_log -> latexcraft:latex_planks) BEFORE generic #tag fallbacks!
                craftableMembers.sort((a, b) -> Integer.compare(
                        directMatchPriority(byOutput.get(b), inv),
                        directMatchPriority(byOutput.get(a), inv)));
                for (String member : craftableMembers) {
                    Map<String, Integer> trialInv = new LinkedHashMap<>(inv);
                    List<CraftStep> trialSteps = new ArrayList<>(steps);
                    Map<String, Integer> trialMissing = new LinkedHashMap<>();
                    boolean[] trialTable = {needsTable[0]};
                    if (planCraftOutput(member, remaining, trialInv, byOutput, tagSets,
                            trialSteps, trialMissing, visiting, trialTable, depth + 1)) {
                        int have = trialInv.getOrDefault(member, 0);
                        int take = Math.min(have, remaining);
                        if (take > 0) {
                            trialInv.put(member, have - take);
                            inv.clear();
                            inv.putAll(trialInv);
                            steps.clear();
                            steps.addAll(trialSteps);
                            needsTable[0] = trialTable[0];
                            consumed.merge(member, take, Integer::sum);
                            remaining -= take;
                            if (remaining == 0) {
                                return true;
                            }
                        }
                    }
                }
            }
            if (remaining > 0) {
                missing.merge(key, remaining, Integer::sum);
                return false;
            }
            return true;
        }

        int have = inv.getOrDefault(key, 0);
        if (have > 0) {
            int take = Math.min(have, remaining);
            inv.put(key, have - take);
            consumed.merge(key, take, Integer::sum);
            remaining -= take;
        }
        if (remaining == 0) {
            return true;
        }
        Map<String, Integer> subMissing = new LinkedHashMap<>();
        if (planCraftOutput(key, remaining, inv, byOutput, tagSets, steps, subMissing, visiting, needsTable, depth + 1)) {
            int nowHave = inv.getOrDefault(key, 0);
            int take = Math.min(nowHave, remaining);
            inv.put(key, nowHave - take);
            consumed.merge(key, take, Integer::sum);
            remaining -= take;
        }
        if (remaining > 0) {
            if (!subMissing.isEmpty()) {
                for (Map.Entry<String, Integer> e : subMissing.entrySet()) {
                    missing.merge(e.getKey(), e.getValue(), Integer::sum);
                }
            } else {
                missing.merge(key, remaining, Integer::sum);
            }
            return false;
        }
        return true;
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

        Map<String, Integer> invSnapshot = snapshotInventory(companion.getInventory());
        boolean hasStonecutter = hasStationAccess(level, companion, Blocks.STONECUTTER, "minecraft:stonecutter", STATION_SEARCH_RADIUS);
        boolean hasSmithing = hasStationAccess(level, companion, Blocks.SMITHING_TABLE, "minecraft:smithing_table", STATION_SEARCH_RADIUS);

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
        // Query server RecipeManager recursively (crafting + stonecutting + smithing + log/plank conversions).
        collectServerCraftingGraph(level, targetId, query, combinedStock, catalog, dynamicTags, hasStonecutter, hasSmithing);
        // Append basic survival multi-step chain recipes as fallback.
        catalog.addAll(defaultBasicRecipes());

        // 1. Try crafting from companion inventory alone first.
        CraftPlan plan = planMultiStep(targetId, requested, invSnapshot, catalog, dynamicTags);
        JsonObject pulledFromStorageJson = new JsonObject();

        // 2. If not feasible from inventory alone and pullFromStorage is enabled, try combined stock (inv + storage/terminals).
        if (!plan.feasible() && pullFromStorage && combinedStock != invSnapshot) {
            CraftPlan combinedPlan = planMultiStep(targetId, requested, combinedStock, catalog, dynamicTags);
            if (combinedPlan.feasible()) {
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
                            anyPulled = true;
                        }
                    } catch (Throwable ignored) {
                    }
                }
                if (anyPulled) {
                    invSnapshot = snapshotInventory(companion.getInventory());
                    plan = planMultiStep(targetId, requested, invSnapshot, catalog, dynamicTags);
                }
            } else {
                // Report the cleaner missing list (fewer missing items).
                if (sumValues(combinedPlan.missing()) < sumValues(plan.missing())) {
                    plan = combinedPlan;
                }
            }
        }

        out.addProperty("item", targetId);
        out.addProperty("requested", requested);
        out.add("plan", plan.toJson());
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

        // Verify station access: Stonecutter, Smithing Table, and 3x3 Crafting Table / Crafting Terminal.
        Set<String> neededStations = plan.requiredStations();
        if (neededStations.contains("stonecutter") && !hasStonecutter) {
            out.addProperty("ok", false);
            out.addProperty("crafted", 0);
            out.addProperty("error", "Stonecutter required for " + targetId);
            out.addProperty("message", "Serve uno tagliapietre (stonecutter) entro 10 blocchi o in inventario per " + targetId);
            return out;
        }
        if (neededStations.contains("smithing_table") && !hasSmithing) {
            out.addProperty("ok", false);
            out.addProperty("crafted", 0);
            out.addProperty("error", "Smithing table required for " + targetId);
            out.addProperty("message", "Serve un banco da forgiatura (smithing_table) entro 10 blocchi o in inventario per " + targetId);
            return out;
        }
        if (plan.requiresTable() && !hasCraftingTableAccess(level, companion)) {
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
                            }
                        } catch (Throwable ignored) {
                        }
                    }
                    invSnapshot = snapshotInventory(companion.getInventory());
                    tablePlan = planMultiStep("minecraft:crafting_table", 1, invSnapshot, catalog, dynamicTags);
                }
            }
            if (!tablePlan.feasible()) {
                out.addProperty("ok", false);
                out.addProperty("crafted", 0);
                out.addProperty("error", "Crafting table required for " + targetId);
                out.addProperty("message", "Serve un banco da lavoro (crafting_table) o terminale di crafting per " + targetId);
                return out;
            }
            executeSteps(level, companion, tablePlan.steps());
            Map<String, Integer> afterTableInv = snapshotInventory(companion.getInventory());
            plan = planMultiStep(targetId, requested, afterTableInv, catalog, dynamicTags);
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
            FurnaceCandidate targetFurnace = pickFurnaceForType(furnaces, type);
            if (targetFurnace == null) {
                continue;
            }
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

    private static FurnaceCandidate pickFurnaceForType(
            List<FurnaceCandidate> furnaces,
            RecipeType<? extends AbstractCookingRecipe> type
    ) {
        if (type == RecipeType.BLASTING) {
            return furnaces.stream().filter(f -> f.blockId().contains("blast_furnace")).findFirst().orElse(null);
        }
        if (type == RecipeType.SMOKING) {
            return furnaces.stream().filter(f -> f.blockId().contains("smoker")).findFirst().orElse(null);
        }
        return furnaces.stream()
                .filter(f -> f.blockId().equals("minecraft:furnace")
                        || (!f.blockId().contains("blast_furnace") && !f.blockId().contains("smoker")))
                .findFirst()
                .orElse(null);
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
        int lastProduced = 0;
        for (CraftStep step : steps) {
            for (Map.Entry<String, Integer> cons : step.consumedIngredients().entrySet()) {
                int removed = inv.removeExactItem(cons.getKey(), cons.getValue());
                if (removed < cons.getValue()) {
                    inv.removeItemByQuery(cons.getKey(), cons.getValue() - removed);
                }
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

    /**
     * Collects live server crafting (plus stonecutting &amp; smithing) recipes recursively via BFS
     * from {@code targetId} (up to depth 4) plus plank/wood conversion recipes matching items
     * currently in stock, sorting canonical {@code minecraft:*} recipes first and preserving full
     * tag and multi-choice ingredient sets in {@code dynamicTags}.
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
        Map<String, List<RecipeHolder<?>>> byOutput = new HashMap<>();
        List<RecipeHolder<CraftingRecipe>> invDirectConvertible = new ArrayList<>();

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
            byOutput.computeIfAbsent(outId, k -> new ArrayList<>()).add(holder);
            if (outId.endsWith("_planks")) {
                invDirectConvertible.add(holder);
                dynamicTags.computeIfAbsent("#minecraft:planks", k -> new LinkedHashSet<>()).add(outId);
            }
        }

        if (includeStonecutter) {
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
                    byOutput.computeIfAbsent(outId, k -> new ArrayList<>()).add(holder);
                }
            }
        }

        if (includeSmithing) {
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
                    byOutput.computeIfAbsent(outId, k -> new ArrayList<>()).add(holder);
                }
            }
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
            invDirectConvertible.sort(Comparator.comparingInt(
                    (RecipeHolder<?> h) -> h.id().identifier().toString().startsWith("minecraft:") ? 0 : 1)
                    .thenComparing(h -> h.id().identifier().toString()));
            for (RecipeHolder<CraftingRecipe> plankHolder : invDirectConvertible) {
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
            List<RecipeHolder<?>> rawHolders = byOutput.getOrDefault(curOutput, List.of());
            if (rawHolders.isEmpty()) {
                continue;
            }
            // Sort canonical minecraft:* recipes FIRST so obscure mod recipes never crowd them out!
            List<RecipeHolder<?>> holders = new ArrayList<>(rawHolders);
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
                                if (byOutput.containsKey(m) && visitedOutputs.add(m)) {
                                    frontier.add(m);
                                    depths.add(depth + 1);
                                    seeded++;
                                }
                            }
                        } else if (byOutput.containsKey(ingKey) && visitedOutputs.add(ingKey)) {
                            frontier.add(ingKey);
                            depths.add(depth + 1);
                        }
                    }
                }
            }
        }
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
