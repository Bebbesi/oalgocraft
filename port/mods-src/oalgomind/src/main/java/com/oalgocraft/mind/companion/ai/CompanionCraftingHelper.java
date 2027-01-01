package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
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
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.item.crafting.PlacementInfo;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeManager;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.item.crafting.ShapedRecipe;
import net.minecraft.world.item.crafting.display.RecipeDisplay;
import net.minecraft.world.item.crafting.display.SlotDisplayContext;
import net.minecraft.world.level.block.Blocks;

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
    private static final int TABLE_SEARCH_RADIUS = 6;
    private static final int MAX_SERVER_BFS_DEPTH = 4;

    private static final Map<String, Set<String>> VANILLA_TAGS = Map.of(
            "#minecraft:logs", Set.of(
                    "minecraft:oak_log", "minecraft:spruce_log", "minecraft:birch_log",
                    "minecraft:jungle_log", "minecraft:acacia_log", "minecraft:dark_oak_log",
                    "minecraft:mangrove_log", "minecraft:cherry_log", "minecraft:pale_oak_log",
                    "minecraft:stripped_oak_log", "minecraft:stripped_spruce_log", "minecraft:stripped_birch_log",
                    "minecraft:crimson_stem", "minecraft:warped_stem"),
            "#minecraft:planks", Set.of(
                    "minecraft:oak_planks", "minecraft:spruce_planks", "minecraft:birch_planks",
                    "minecraft:jungle_planks", "minecraft:acacia_planks", "minecraft:dark_oak_planks",
                    "minecraft:mangrove_planks", "minecraft:cherry_planks", "minecraft:pale_oak_planks",
                    "minecraft:bamboo_planks", "minecraft:crimson_planks", "minecraft:warped_planks"),
            "#minecraft:coals", Set.of("minecraft:coal", "minecraft:charcoal"),
            "#minecraft:stone_tool_materials", Set.of(
                    "minecraft:cobblestone", "minecraft:cobbled_deepslate", "minecraft:blackstone"),
            "#minecraft:stone_crafting_materials", Set.of(
                    "minecraft:cobblestone", "minecraft:cobbled_deepslate", "minecraft:blackstone"),
            "#minecraft:wool", Set.of(
                    "minecraft:white_wool", "minecraft:orange_wool", "minecraft:magenta_wool",
                    "minecraft:light_blue_wool", "minecraft:yellow_wool", "minecraft:lime_wool",
                    "minecraft:pink_wool", "minecraft:gray_wool", "minecraft:light_gray_wool",
                    "minecraft:cyan_wool", "minecraft:purple_wool", "minecraft:blue_wool",
                    "minecraft:brown_wool", "minecraft:green_wool", "minecraft:red_wool", "minecraft:black_wool")
    );

    /**
     * Normalized crafting recipe representation (pure Java).
     */
    public record SimpleRecipe(
            String id,
            String outputItem,
            int outputCount,
            Map<String, Integer> ingredients,
            boolean requiresTable
    ) {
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
            boolean requiresTable
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("recipeId", recipeId);
            o.addProperty("outputItem", outputItem);
            o.addProperty("craftTimes", craftTimes);
            o.addProperty("produced", outputPerCraft * craftTimes);
            o.addProperty("requiresTable", requiresTable);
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
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("targetItem", targetItem);
            o.addProperty("requestedCount", requestedCount);
            o.addProperty("feasible", feasible);
            o.addProperty("requiresTable", requiresTable);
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
        List<SimpleRecipe> candidates = byOutput.get(item);
        if (candidates == null || candidates.isEmpty()) {
            missing.merge(item, needed, Integer::sum);
            return false;
        }

        Map<String, Integer> bestInv = null;
        List<CraftStep> bestSteps = null;
        Map<String, Integer> bestMissing = null;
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
                        recipe.requiresTable()));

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
                if (bestMissing == null || sumValues(trialMissing) < sumValues(bestMissing)) {
                    bestInv = trialInv;
                    bestSteps = trialSteps;
                    bestMissing = trialMissing;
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
     * {@link ServerLevel#recipeAccess()} plus baseline survival chains.
     */
    public static JsonObject craft(OalgoCompanionEntity companion, String recipeOrItemId, int count) {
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
        Map<String, Integer> invSnapshot = snapshotInventory(companion.getInventory());
        String targetId = resolveTargetItemId(level, query, invSnapshot);

        List<SimpleRecipe> catalog = new ArrayList<>();
        Map<String, Set<String>> dynamicTags = new LinkedHashMap<>();
        // Query server RecipeManager recursively (target + intermediates + log/plank conversions).
        collectServerCraftingGraph(level, targetId, query, invSnapshot, catalog, dynamicTags);
        // Append basic survival multi-step chain recipes as fallback.
        catalog.addAll(defaultBasicRecipes());

        CraftPlan plan = planMultiStep(targetId, requested, invSnapshot, catalog, dynamicTags);
        out.addProperty("item", targetId);
        out.addProperty("requested", requested);
        out.add("plan", plan.toJson());

        if (!plan.feasible()) {
            out.addProperty("ok", false);
            out.addProperty("crafted", 0);
            out.addProperty("error", "Missing ingredients for " + targetId);
            out.addProperty("message", "Ingredienti mancanti per " + targetId + ": " + plan.missing());
            return out;
        }

        // Verify crafting table availability for 3x3 recipes (nearby within 6 blocks OR in inventory).
        if (plan.requiresTable() && !hasCraftingTableAccess(level, companion)) {
            CraftPlan tablePlan = planMultiStep("minecraft:crafting_table", 1, invSnapshot, catalog, dynamicTags);
            if (!tablePlan.feasible()) {
                out.addProperty("ok", false);
                out.addProperty("crafted", 0);
                out.addProperty("error", "Crafting table required for " + targetId);
                out.addProperty("message", "Serve un banco da lavoro (crafting_table) per craftare " + targetId);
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
        out.addProperty("message", craftedFinal > 0
                ? "Crafted " + craftedFinal + "x " + targetId
                : "Failed to execute craft steps for " + targetId);
        return out;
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
     * Collects live server crafting recipes recursively via BFS from {@code targetId} (up to depth 4)
     * plus plank/wood conversion recipes matching items currently in inventory, preserving full
     * tag and multi-choice ingredient sets in {@code dynamicTags}.
     */
    private static void collectServerCraftingGraph(
            ServerLevel level,
            String targetId,
            String rawQuery,
            Map<String, Integer> invSnapshot,
            List<SimpleRecipe> out,
            Map<String, Set<String>> dynamicTags
    ) {
        RecipeManager manager = level.recipeAccess();
        if (manager == null) {
            return;
        }
        ContextMap ctx = SlotDisplayContext.fromLevel(level);
        Map<String, List<RecipeHolder<CraftingRecipe>>> byOutput = new HashMap<>();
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

        int[] altCounter = {0};
        Set<String> visitedOutputs = new HashSet<>();
        Deque<String> frontier = new ArrayDeque<>();
        Deque<Integer> depths = new ArrayDeque<>();
        frontier.add(targetId);
        depths.add(0);
        visitedOutputs.add(targetId);

        // Also seed planks/logs conversions if inventory contains logs.
        boolean hasAnyLog = false;
        for (String invItem : invSnapshot.keySet()) {
            if (CompanionActionExecutor.isModdedLogId(invItem)) {
                hasAnyLog = true;
                dynamicTags.computeIfAbsent("#minecraft:logs", k -> new LinkedHashSet<>()).add(invItem);
            }
        }
        if (hasAnyLog) {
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
        while (!frontier.isEmpty() && totalCollected < 120) {
            String curOutput = frontier.poll();
            int depth = depths.poll();
            List<RecipeHolder<CraftingRecipe>> holders = byOutput.getOrDefault(curOutput, List.of());
            int perOutput = 0;
            for (RecipeHolder<CraftingRecipe> holder : holders) {
                if (perOutput >= 8 || totalCollected >= 120) {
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

    private static ItemStack resolveFirstDisplayResult(CraftingRecipe recipe, ContextMap ctx) {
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
            CraftingRecipe recipe,
            String outId,
            int outCount,
            Map<String, Set<String>> dynamicTags,
            int[] altCounter
    ) {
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
        boolean requiresTable = ingredients.size() > 4;
        if (recipe instanceof ShapedRecipe shaped) {
            requiresTable = shaped.getWidth() > 2 || shaped.getHeight() > 2;
        }
        return new SimpleRecipe(recipeKey, outId, Math.max(1, outCount), req, requiresTable);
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
            for (int dy = -3; dy <= 3; dy++) {
                for (int dz = -TABLE_SEARCH_RADIUS; dz <= TABLE_SEARCH_RADIUS; dz++) {
                    BlockPos p = center.offset(dx, dy, dz);
                    if (level.isLoaded(p) && level.getBlockState(p).is(Blocks.CRAFTING_TABLE)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static String resolveTargetItemId(ServerLevel level, String query, Map<String, Integer> invSnapshot) {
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
