package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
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
 * Server-side crafting helper using MC 26.4 {@link ServerLevel#recipeAccess()} ({@link RecipeManager}),
 * matching ingredients from {@link CompanionInventory}, and planning multi-step dependency chains
 * (logs -&gt; planks -&gt; sticks -&gt; crafting table / tools / torches / chests).
 * <p>
 * Planning helpers ({@link #planMultiStep}, {@link #defaultBasicRecipes}) are pure Java and
 * unit-testable without booting Minecraft.
 */
public final class CompanionCraftingHelper {
    public static final int DEFAULT_MAX_DEPTH = 16;
    private static final int TABLE_SEARCH_RADIUS = 6;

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
                    "minecraft:cobblestone", "minecraft:cobbled_deepslate", "minecraft:blackstone")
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
     * logs -&gt; planks -&gt; sticks -&gt; crafting table / chests / torches / tools / furnace.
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
        list.add(new SimpleRecipe("minecraft:torch", "minecraft:torch", 4,
                Map.of("#minecraft:coals", 1, "minecraft:stick", 1), false));
        list.add(new SimpleRecipe("minecraft:furnace", "minecraft:furnace", 1,
                Map.of("#minecraft:stone_tool_materials", 8), true));

        // Tools & weapons (wooden, stone, iron, diamond).
        addToolSet(list, "wooden", "#minecraft:planks");
        addToolSet(list, "stone", "#minecraft:stone_tool_materials");
        addToolSet(list, "iron", "minecraft:iron_ingot");
        addToolSet(list, "diamond", "minecraft:diamond");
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

    /**
     * Pure-Java cycle-safe multi-step crafting planner.
     */
    public static CraftPlan planMultiStep(
            String targetItem,
            int count,
            Map<String, Integer> availableInventory,
            List<SimpleRecipe> recipes
    ) {
        String normTarget = normalizeItemId(targetItem);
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
        Map<String, List<SimpleRecipe>> byOutput = new LinkedHashMap<>();
        if (recipes != null) {
            for (SimpleRecipe r : recipes) {
                if (r != null && !r.outputItem().isEmpty() && !r.ingredients().isEmpty()) {
                    byOutput.computeIfAbsent(r.outputItem(), k -> new ArrayList<>()).add(r);
                }
            }
        }

        List<CraftStep> steps = new ArrayList<>();
        Map<String, Integer> missing = new LinkedHashMap<>();
        Set<String> visiting = new LinkedHashSet<>();
        boolean[] needsTable = {false};

        boolean ok = planCraftOutput(normTarget, requested, working, byOutput, steps, missing, visiting, needsTable, 0);
        return new CraftPlan(normTarget, requested, ok && missing.isEmpty(), needsTable[0], steps, missing);
    }

    private static boolean planCraftOutput(
            String item,
            int needed,
            Map<String, Integer> inv,
            Map<String, List<SimpleRecipe>> byOutput,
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
                    if (!satisfyIngredient(ing.getKey(), reqQty, trialInv, byOutput, trialSteps, trialMissing,
                            visiting, trialTable, consumed, depth + 1)) {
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
            List<CraftStep> steps,
            Map<String, Integer> missing,
            Set<String> visiting,
            boolean[] needsTable,
            Map<String, Integer> consumed,
            int depth
    ) {
        int remaining = needed;
        if (key.startsWith("#")) {
            Set<String> members = VANILLA_TAGS.getOrDefault(key, Set.of());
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
            if (remaining > 0 && key.equals("#minecraft:planks")) {
                // Auto-craft oak_planks from any available log!
                int plankCrafts = (remaining + 3) / 4;
                if (planCraftOutput("minecraft:oak_planks", plankCrafts * 4, inv, byOutput, steps,
                        missing, visiting, needsTable, depth + 1)) {
                    int have = inv.getOrDefault("minecraft:oak_planks", 0);
                    int take = Math.min(have, remaining);
                    inv.put("minecraft:oak_planks", have - take);
                    consumed.merge("minecraft:oak_planks", take, Integer::sum);
                    remaining -= take;
                    if (remaining == 0) {
                        return true;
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
        if (planCraftOutput(key, remaining, inv, byOutput, steps, missing, visiting, needsTable, depth + 1)) {
            int nowHave = inv.getOrDefault(key, 0);
            int take = Math.min(nowHave, remaining);
            inv.put(key, nowHave - take);
            consumed.merge(key, take, Integer::sum);
            remaining -= take;
        }
        if (remaining > 0) {
            missing.merge(key, remaining, Integer::sum);
            return false;
        }
        return true;
    }

    /**
     * Executes server-side crafting for {@code companion} using {@link ServerLevel#recipeAccess()}
     * plus baseline multi-step fallback recipes.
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
        String targetId = resolveTargetItemId(level, query);

        Map<String, Integer> invSnapshot = snapshotInventory(companion.getInventory());
        List<SimpleRecipe> catalog = new ArrayList<>();
        // Query server RecipeManager first for both vanilla and modded crafting recipes.
        collectServerRecipesForTarget(level, targetId, query, catalog);
        // Append basic survival multi-step chain recipes (logs -> planks -> sticks -> table/tools/torches/chests).
        catalog.addAll(defaultBasicRecipes());

        CraftPlan plan = planMultiStep(targetId, requested, invSnapshot, catalog);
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
            CraftPlan tablePlan = planMultiStep("minecraft:crafting_table", 1, invSnapshot, catalog);
            if (!tablePlan.feasible()) {
                out.addProperty("ok", false);
                out.addProperty("crafted", 0);
                out.addProperty("error", "Crafting table required for " + targetId);
                out.addProperty("message", "Serve un banco da lavoro (crafting_table) per craftare " + targetId);
                return out;
            }
            executeSteps(level, companion, tablePlan.steps());
            // Re-plan after crafting the table so materials spent on the table aren't double-counted.
            Map<String, Integer> afterTableInv = snapshotInventory(companion.getInventory());
            plan = planMultiStep(targetId, requested, afterTableInv, catalog);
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
                inv.removeItemByQuery(cons.getKey(), cons.getValue());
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

    private static void collectServerRecipesForTarget(
            ServerLevel level,
            String targetId,
            String rawQuery,
            List<SimpleRecipe> out
    ) {
        RecipeManager manager = level.recipeAccess();
        if (manager == null) {
            return;
        }
        ContextMap ctx = SlotDisplayContext.fromLevel(level);
        String queryLower = rawQuery.toLowerCase(Locale.ROOT);
        int added = 0;
        for (RecipeHolder<CraftingRecipe> holder : manager.recipeMap().byType(RecipeType.CRAFTING)) {
            if (added >= 24) {
                break;
            }
            String recipeKey = holder.id().identifier().toString();
            CraftingRecipe recipe = holder.value();
            ItemStack result = resolveFirstDisplayResult(recipe, ctx);
            if (result.isEmpty()) {
                continue;
            }
            String outId = itemIdOf(result);
            boolean matches = outId.equals(targetId)
                    || recipeKey.equalsIgnoreCase(rawQuery)
                    || outId.endsWith(":" + queryLower);
            if (!matches) {
                continue;
            }
            SimpleRecipe converted = convertServerRecipe(recipeKey, recipe, outId, result.getCount());
            if (converted != null) {
                out.add(converted);
                added++;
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
            int outCount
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
            String resolved = resolveIngredientId(ing);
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

    private static String resolveIngredientId(Ingredient ing) {
        List<String> ids = new ArrayList<>();
        ing.getValues().stream().map(Holder::value).map(BuiltInRegistries.ITEM::getKey)
                .filter(id -> id != null)
                .map(Identifier::toString)
                .limit(24)
                .forEach(ids::add);
        if (ids.isEmpty()) {
            return "";
        }
        if (ids.size() == 1) {
            return ids.getFirst();
        }
        // Detect standard vanilla tag groups to preserve flexible inventory matching.
        for (Map.Entry<String, Set<String>> tag : VANILLA_TAGS.entrySet()) {
            if (tag.getValue().contains(ids.getFirst())) {
                return tag.getKey();
            }
        }
        return ids.getFirst();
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

    private static String resolveTargetItemId(ServerLevel level, String query) {
        String norm = normalizeItemId(query);
        if (lookupItem(norm) != null && lookupItem(norm) != Items.AIR) {
            return norm;
        }
        String lower = query.toLowerCase(Locale.ROOT);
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
        if (s.startsWith("#")) {
            return s;
        }
        return s.contains(":") ? s : "minecraft:" + s;
    }

    private static String normalizeIngredientKey(String raw) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        String s = raw.trim().toLowerCase(Locale.ROOT);
        if (s.startsWith("#")) {
            return s.contains(":") ? s : "#minecraft:" + s.substring(1);
        }
        return s.contains(":") ? s : "minecraft:" + s;
    }
}
