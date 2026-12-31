package com.oalgocraft.mind.companion.debug;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.entity.CompanionFakePlayerBridge;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponentType;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.permissions.Permissions;
import net.minecraft.util.ProblemReporter;
import net.minecraft.util.context.ContextMap;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.item.crafting.PlacementInfo;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.display.FurnaceRecipeDisplay;
import net.minecraft.world.item.crafting.display.RecipeDisplay;
import net.minecraft.world.item.crafting.display.ShapedCraftingRecipeDisplay;
import net.minecraft.world.item.crafting.display.ShapelessCraftingRecipeDisplay;
import net.minecraft.world.item.crafting.display.SlotDisplay;
import net.minecraft.world.item.crafting.display.SlotDisplayContext;
import net.minecraft.world.item.crafting.display.SmithingRecipeDisplay;
import net.minecraft.world.item.crafting.display.StonecutterRecipeDisplay;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.EntityBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.storage.TagValueInput;
import net.minecraft.world.level.storage.TagValueOutput;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.neoforged.fml.ModList;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.common.util.FakePlayer;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.access.ItemAccess;
import net.neoforged.neoforge.transfer.energy.EnergyHandler;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import net.neoforged.neoforge.transfer.item.ItemResource;

/**
 * Live in-game automated mod smoke-test runner and namespace auditor for MC 26.4 / NeoForge 26.4.
 *
 * <p>All world-mutating actions ({@link #testBlock}, {@link #testEntity}, and mutating
 * {@link #testItem} actions) strictly require either a singleplayer integrated server or an
 * operator with {@link Permissions#COMMANDS_GAMEMASTER} (OP level &gt;= 2).
 */
public final class ModSmokeTester {
    public static final int MAX_CAPTURED_LOGS = 25;
    public static final int MAX_RECIPE_MATCHES = 10;
    public static final int MAX_AUDIT_ISSUES = 50;
    public static final int MAX_AUDIT_SAMPLES = 12;

    private ModSmokeTester() {
    }

    // -------------------------------------------------------------------------
    // Security / permission checks (pure helper is unit-testable)
    // -------------------------------------------------------------------------

    public static boolean isMutationAllowed(boolean isSingleplayer, boolean isOp) {
        return isSingleplayer || isOp;
    }

    public static boolean canMutate(MinecraftServer server, ServerPlayer requester) {
        if (server == null) {
            return false;
        }
        if (server.isSingleplayer()) {
            return true;
        }
        return requester != null && CompanionManager.isOp(requester);
    }

    private static boolean canMutate(OalgoCompanionEntity companion, ServerPlayer requester) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return false;
        }
        MinecraftServer server = level.getServer();
        if (server.isSingleplayer()) {
            return true;
        }
        ServerPlayer effective = requester != null ? requester : companion.findOnlineOwner().orElse(null);
        return effective != null && effective.permissions().hasPermission(Permissions.COMMANDS_GAMEMASTER);
    }

    // -------------------------------------------------------------------------
    // 1. Block smoke test
    // -------------------------------------------------------------------------

    public static JsonObject testBlock(
            OalgoCompanionEntity companion,
            String blockId,
            BlockPos pos,
            boolean interact,
            boolean cleanup
    ) {
        return testBlock(companion, blockId, pos, interact, cleanup, null);
    }

    public static JsonObject testBlock(
            OalgoCompanionEntity companion,
            String blockId,
            BlockPos pos,
            boolean interact,
            boolean cleanup,
            ServerPlayer requester
    ) {
        long startNs = System.nanoTime();
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return failTest("test_block", blockId, "companion is not in a ServerLevel", startNs);
        }
        if (!canMutate(companion, requester)) {
            return failTest("test_block", blockId,
                    "permission denied: requires OP level >= 2 or singleplayer integrated server", startNs);
        }
        Identifier id = parseIdentifier(blockId);
        if (id == null) {
            return failTest("test_block", blockId, "invalid block Identifier: " + blockId, startNs);
        }
        Optional<Block> blockOpt = BuiltInRegistries.BLOCK.getOptional(id);
        if (blockOpt.isEmpty()) {
            return failTest("test_block", id.toString(), "block not registered: " + id, startNs);
        }
        BlockPos target = pos != null ? pos : companion.blockPosition().offset(2, 0, 0);
        if (!level.isInWorldBounds(target)) {
            return failTest("test_block", id.toString(), "position out of world bounds: " + target.toShortString(), startNs);
        }
        if (!level.isLoaded(target)) {
            return failTest("test_block", id.toString(), "chunk not loaded at " + target.toShortString(), startNs);
        }

        Block block = blockOpt.get();
        LogWindow logWindow = LogWindow.open();
        JsonArray exceptions = new JsonArray();
        BlockState originalState = level.getBlockState(target);
        CompoundTag originalBeTag = snapshotBlockEntity(level, target);
        boolean placed = false;
        boolean stateMatched = false;
        boolean bePresent = false;
        boolean cleanedUp = false;
        JsonObject interactionObj = null;
        JsonObject inspection = null;

        try {
            BlockState toPlace = block.defaultBlockState();
            placed = level.setBlock(target, toPlace, Block.UPDATE_ALL);
            BlockState afterPlace = level.getBlockState(target);
            stateMatched = afterPlace.is(block);
            BlockEntity be = level.getBlockEntity(target);
            bePresent = be != null;

            if (interact) {
                try {
                    CompanionFakePlayerBridge bridge = companion.getFakePlayerBridge();
                    CompanionFakePlayerBridge.ActionResult res = bridge.useItemOn(
                            companion, target, Direction.UP, InteractionHand.MAIN_HAND, Vec3.atCenterOf(target));
                    interactionObj = res.toJson();
                } catch (Throwable t) {
                    exceptions.add(formatThrowableBrief("interact", t));
                }
            }

            try {
                inspection = WorldInspector.inspectBlock(level, target);
            } catch (Throwable t) {
                exceptions.add(formatThrowableBrief("inspect", t));
            }
        } catch (Throwable t) {
            exceptions.add(formatThrowableBrief("place", t));
        } finally {
            if (cleanup) {
                cleanedUp = restoreBlock(level, target, originalState, originalBeTag, exceptions);
            }
        }

        LogCapture logs = logWindow.close();
        boolean expectedBeMissing = (block instanceof EntityBlock) && !bePresent;
        boolean interactionFailed = interactionObj != null && !JsonUtil.getBool(interactionObj, "ok", true);
        boolean passed = placed && stateMatched && !expectedBeMissing && !interactionFailed
                && exceptions.isEmpty() && logs.errorCount == 0;

        JsonObject out = baseTestResult("test_block", id.toString(), passed, startNs, logs, exceptions);
        out.add("pos", posJson(target));
        out.addProperty("placed", placed);
        out.addProperty("stateMatched", stateMatched);
        out.addProperty("blockEntityExpected", block instanceof EntityBlock);
        out.addProperty("blockEntityPresent", bePresent);
        out.addProperty("cleanedUp", cleanedUp);
        if (interactionObj != null) {
            out.add("interaction", interactionObj);
        }
        if (inspection != null) {
            out.add("inspection", inspection);
        }
        out.addProperty("summary", buildBlockSummary(placed, stateMatched, expectedBeMissing, interactionFailed, exceptions.size(), logs.errorCount));
        return out;
    }

    private static CompoundTag snapshotBlockEntity(ServerLevel level, BlockPos pos) {
        BlockEntity be = level.getBlockEntity(pos);
        if (be == null) {
            return null;
        }
        try {
            TagValueOutput out = TagValueOutput.createWithContext(ProblemReporter.DISCARDING, level.registryAccess());
            be.saveWithFullMetadata(out);
            return out.buildResult();
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static boolean restoreBlock(
            ServerLevel level,
            BlockPos pos,
            BlockState originalState,
            CompoundTag originalBeTag,
            JsonArray exceptions
    ) {
        try {
            level.removeBlockEntity(pos);
            level.setBlock(pos, originalState, Block.UPDATE_ALL);
            if (originalBeTag != null && originalState.hasBlockEntity()) {
                BlockEntity restored = level.getBlockEntity(pos);
                if (restored != null) {
                    ValueInput input = TagValueInput.create(
                            ProblemReporter.DISCARDING, level.registryAccess(), originalBeTag);
                    restored.loadWithComponents(input);
                    restored.setChanged();
                }
            }
            return true;
        } catch (Throwable t) {
            exceptions.add(formatThrowableBrief("cleanup", t));
            return false;
        }
    }

    // -------------------------------------------------------------------------
    // 2. Item smoke test
    // -------------------------------------------------------------------------

    public static JsonObject testItem(OalgoCompanionEntity companion, String itemId, String action) {
        return testItem(companion, itemId, action, null);
    }

    public static JsonObject testItem(
            OalgoCompanionEntity companion,
            String itemId,
            String action,
            ServerPlayer requester
    ) {
        long startNs = System.nanoTime();
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return failTest("test_item", itemId, "companion is not in a ServerLevel", startNs);
        }
        String normAction = (action == null || action.isBlank()) ? "inspect" : action.trim().toLowerCase(Locale.ROOT);
        boolean mutating = !normAction.equals("inspect") && !normAction.equals("none");
        if (mutating && !canMutate(companion, requester)) {
            return failTest("test_item", itemId,
                    "permission denied: mutating item test requires OP level >= 2 or singleplayer integrated server",
                    startNs);
        }
        Identifier id = parseIdentifier(itemId);
        if (id == null) {
            return failTest("test_item", itemId, "invalid item Identifier: " + itemId, startNs);
        }
        Optional<Item> itemOpt = BuiltInRegistries.ITEM.getOptional(id);
        if (itemOpt.isEmpty()) {
            return failTest("test_item", id.toString(), "item not registered: " + id, startNs);
        }

        Item item = itemOpt.get();
        LogWindow logWindow = LogWindow.open();
        JsonArray exceptions = new JsonArray();
        ItemStack previousMainHand = companion.getInventory().getMainHand().copy();
        JsonObject itemInfo = new JsonObject();
        JsonObject actionResult = null;

        try {
            ItemStack testStack = item.getDefaultInstance().copy();
            if (testStack.isEmpty()) {
                testStack = new ItemStack(item, 1);
            }
            companion.getInventory().setMainHand(testStack);
            companion.syncEquipmentFromInventory();

            itemInfo.addProperty("id", id.toString());
            itemInfo.addProperty("modId", id.getNamespace());
            itemInfo.addProperty("displayName", testStack.getHoverName().getString());
            itemInfo.addProperty("maxStackSize", testStack.getMaxStackSize());
            itemInfo.addProperty("maxDamage", testStack.getMaxDamage());
            itemInfo.addProperty("damageable", testStack.isDamageableItem());

            // DataComponents
            JsonArray components = new JsonArray();
            try {
                DataComponentMap map = testStack.getComponents();
                for (DataComponentType<?> type : map.keySet()) {
                    Identifier ck = BuiltInRegistries.DATA_COMPONENT_TYPE.getKey(type);
                    components.add(ck != null ? ck.toString() : type.toString());
                }
            } catch (Throwable t) {
                exceptions.add(formatThrowableBrief("components", t));
            }
            itemInfo.addProperty("componentCount", components.size());
            itemInfo.add("components", components);

            // Attribute modifiers
            JsonArray attrMods = new JsonArray();
            try {
                testStack.forEachModifier(EquipmentSlot.MAINHAND, (attr, mod) -> {
                    JsonObject ao = new JsonObject();
                    ao.addProperty("attribute", attr.unwrapKey().map(rk -> rk.identifier().toString()).orElse("unknown"));
                    ao.addProperty("modifierId", mod.id().toString());
                    ao.addProperty("amount", mod.amount());
                    ao.addProperty("operation", mod.operation().name());
                    attrMods.add(ao);
                });
            } catch (Throwable t) {
                exceptions.add(formatThrowableBrief("attributes", t));
            }
            itemInfo.add("attributeModifiers", attrMods);

            // Item tags
            JsonArray tags = new JsonArray();
            try {
                testStack.typeHolder().tags().map(t -> t.location().toString()).sorted().forEach(tags::add);
            } catch (Throwable ignored) {
            }
            itemInfo.add("tags", tags);

            // Item capabilities (Transfer API)
            itemInfo.add("capabilities", probeItemCapabilities(testStack));

            // Safe action execution
            if (normAction.equals("use") || normAction.equals("right_click")) {
                try {
                    CompanionFakePlayerBridge.ActionResult res =
                            companion.getFakePlayerBridge().useItem(companion, InteractionHand.MAIN_HAND);
                    actionResult = res.toJson();
                } catch (Throwable t) {
                    exceptions.add(formatThrowableBrief("useItem", t));
                }
            } else if (normAction.equals("swing")) {
                try {
                    FakePlayer fp = companion.getFakePlayerBridge().getOrCreate(level);
                    companion.getFakePlayerBridge().syncFrom(companion, fp);
                    boolean swung = fp.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, false);
                    companion.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
                    actionResult = JsonUtil.ok();
                    actionResult.addProperty("action", "swing");
                    actionResult.addProperty("swung", swung);
                } catch (Throwable t) {
                    exceptions.add(formatThrowableBrief("swing", t));
                }
            }
        } catch (Throwable t) {
            exceptions.add(formatThrowableBrief("testItem", t));
        } finally {
            try {
                companion.getInventory().setMainHand(previousMainHand);
                companion.syncEquipmentFromInventory();
            } catch (Throwable t) {
                exceptions.add(formatThrowableBrief("restoreHand", t));
            }
        }

        LogCapture logs = logWindow.close();
        boolean actionFailed = actionResult != null && !JsonUtil.getBool(actionResult, "ok", true);
        boolean passed = !actionFailed && exceptions.isEmpty() && logs.errorCount == 0;

        JsonObject out = baseTestResult("test_item", id.toString(), passed, startNs, logs, exceptions);
        out.addProperty("action", normAction);
        out.add("item", itemInfo);
        if (actionResult != null) {
            out.add("actionResult", actionResult);
        }
        out.addProperty("summary", passed
                ? "equipped & " + normAction + " OK (" + itemInfo.get("componentCount").getAsInt() + " components)"
                : "issues during " + normAction + " (exc=" + exceptions.size() + ", logErr=" + logs.errorCount + ")");
        return out;
    }

    private static JsonObject probeItemCapabilities(ItemStack stack) {
        JsonObject caps = new JsonObject();
        try {
            ItemAccess access = ItemAccess.forStack(stack);
            try {
                ResourceHandler<ItemResource> ih = Capabilities.Item.ITEM.getCapability(stack, access);
                if (ih != null) {
                    JsonObject o = new JsonObject();
                    o.addProperty("slots", ih.size());
                    caps.add("item", o);
                }
            } catch (Throwable ignored) {
            }
            try {
                ResourceHandler<FluidResource> fh = Capabilities.Fluid.ITEM.getCapability(stack, access);
                if (fh != null) {
                    JsonObject o = new JsonObject();
                    o.addProperty("tanks", fh.size());
                    caps.add("fluid", o);
                }
            } catch (Throwable ignored) {
            }
            try {
                EnergyHandler eh = Capabilities.Energy.ITEM.getCapability(stack, access);
                if (eh != null) {
                    JsonObject o = new JsonObject();
                    o.addProperty("stored", eh.getAmountAsLong());
                    o.addProperty("capacity", eh.getCapacityAsLong());
                    caps.add("energy", o);
                }
            } catch (Throwable ignored) {
            }
        } catch (Throwable ignored) {
        }
        return caps;
    }

    // -------------------------------------------------------------------------
    // 3. Recipe test (read-only)
    // -------------------------------------------------------------------------

    public static JsonObject testRecipe(ServerLevel level, String outputOrId) {
        return testRecipe(level, outputOrId, null);
    }

    public static JsonObject testRecipe(ServerLevel level, String outputOrId, CompanionInventory inventory) {
        long startNs = System.nanoTime();
        if (level == null) {
            return failTest("test_recipe", outputOrId, "ServerLevel is required", startNs);
        }
        if (outputOrId == null || outputOrId.isBlank()) {
            return failTest("test_recipe", outputOrId, "outputOrId is required", startNs);
        }
        String query = outputOrId.trim().toLowerCase(Locale.ROOT);
        Identifier parsed = parseIdentifier(query);
        String normQuery = parsed != null ? parsed.toString() : query;

        LogWindow logWindow = LogWindow.open();
        JsonArray exceptions = new JsonArray();
        JsonArray matches = new JsonArray();
        int brokenCount = 0;
        int craftableCount = 0;

        try {
            ContextMap ctx = SlotDisplayContext.fromLevel(level);
            Collection<RecipeHolder<?>> allRecipes = level.recipeAccess().getRecipes();
            for (RecipeHolder<?> holder : allRecipes) {
                if (holder == null || holder.value() == null) {
                    continue;
                }
                try {
                    String recipeId = holder.id().identifier().toString();
                    Recipe<?> recipe = holder.value();
                    List<RecipeDisplay> displays = safeDisplays(recipe);
                    Set<String> outputIds = extractOutputIds(displays, ctx);

                    boolean idMatch = recipeId.equals(normQuery) || recipeId.equals(query);
                    boolean outputMatch = outputIds.contains(normQuery) || outputIds.contains(query);
                    if (!idMatch && !outputMatch) {
                        continue;
                    }

                    JsonObject ro = new JsonObject();
                    ro.addProperty("recipeId", recipeId);
                    Identifier typeKey = BuiltInRegistries.RECIPE_TYPE.getKey(recipe.getType());
                    ro.addProperty("type", typeKey != null ? typeKey.toString() : "unknown");

                    JsonArray outArr = new JsonArray();
                    outputIds.forEach(outArr::add);
                    ro.add("outputs", outArr);

                    List<List<String>> ingredients = extractIngredientOptions(recipe, displays, ctx);
                    JsonArray ingArr = new JsonArray();
                    boolean hasEmptySlot = false;
                    boolean canCraft = inventory != null && !ingredients.isEmpty();
                    Map<String, Integer> neededCheck = inventory != null ? new HashMap<>() : null;

                    for (List<String> options : ingredients) {
                        if (options.isEmpty()) {
                            hasEmptySlot = true;
                            canCraft = false;
                            continue;
                        }
                        JsonArray optArr = new JsonArray();
                        for (String opt : options) {
                            optArr.add(opt);
                        }
                        ingArr.add(optArr);
                        if (inventory != null && canCraft) {
                            boolean slotSatisfied = false;
                            for (String opt : options) {
                                int used = neededCheck.getOrDefault(opt, 0);
                                if (inventory.countItem(opt, false) > used) {
                                    neededCheck.put(opt, used + 1);
                                    slotSatisfied = true;
                                    break;
                                }
                            }
                            if (!slotSatisfied) {
                                canCraft = false;
                            }
                        }
                    }

                    ro.add("ingredients", ingArr);
                    ro.addProperty("ingredientCount", ingArr.size());
                    boolean valid = !ingredients.isEmpty() && !hasEmptySlot;
                    ro.addProperty("valid", valid);
                    if (!valid) {
                        brokenCount++;
                    }
                    if (inventory != null) {
                        ro.addProperty("craftableByCompanion", canCraft && valid);
                        if (canCraft && valid) {
                            craftableCount++;
                        }
                    }
                    if (matches.size() < MAX_RECIPE_MATCHES) {
                        matches.add(ro);
                    }
                } catch (Throwable t) {
                    brokenCount++;
                    if (exceptions.size() < 10) {
                        exceptions.add(formatThrowableBrief(holder.id().identifier().toString(), t));
                    }
                }
            }
        } catch (Throwable t) {
            exceptions.add(formatThrowableBrief("recipeAccess", t));
        }

        LogCapture logs = logWindow.close();
        boolean found = !matches.isEmpty();
        boolean passed = found && brokenCount == 0 && exceptions.isEmpty();
        JsonObject out = baseTestResult("test_recipe", normQuery, passed, startNs, logs, exceptions);
        out.addProperty("found", found);
        out.addProperty("matchCount", matches.size());
        out.addProperty("brokenCount", brokenCount);
        if (inventory != null) {
            out.addProperty("craftableCount", craftableCount);
        }
        out.add("matches", matches);
        out.addProperty("summary", found
                ? matches.size() + " recipe(s) found" + (brokenCount > 0 ? ", " + brokenCount + " broken" : "")
                : "no recipe matched " + normQuery);
        return out;
    }

    // -------------------------------------------------------------------------
    // 4. Entity smoke test
    // -------------------------------------------------------------------------

    public static JsonObject testEntity(OalgoCompanionEntity companion, String entityTypeId, boolean cleanup) {
        return testEntity(companion, entityTypeId, cleanup, null);
    }

    public static JsonObject testEntity(
            OalgoCompanionEntity companion,
            String entityTypeId,
            boolean cleanup,
            ServerPlayer requester
    ) {
        long startNs = System.nanoTime();
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return failTest("test_entity", entityTypeId, "companion is not in a ServerLevel", startNs);
        }
        if (!canMutate(companion, requester)) {
            return failTest("test_entity", entityTypeId,
                    "permission denied: requires OP level >= 2 or singleplayer integrated server", startNs);
        }
        Identifier id = parseIdentifier(entityTypeId);
        if (id == null) {
            return failTest("test_entity", entityTypeId, "invalid entity Identifier: " + entityTypeId, startNs);
        }
        Optional<EntityType<?>> typeOpt = BuiltInRegistries.ENTITY_TYPE.getOptional(id);
        if (typeOpt.isEmpty()) {
            return failTest("test_entity", id.toString(), "entity type not registered: " + id, startNs);
        }
        EntityType<?> entityType = typeOpt.get();
        if (entityType == EntityTypes.PLAYER || "minecraft:player".equals(id.toString())) {
            return failTest("test_entity", id.toString(), "cannot spawn minecraft:player directly", startNs);
        }

        LogWindow logWindow = LogWindow.open();
        JsonArray exceptions = new JsonArray();
        Entity spawned = null;
        boolean added = false;
        boolean ticked = false;
        boolean cleanedUp = false;
        JsonObject inspection = null;

        try {
            spawned = entityType.create(level, EntitySpawnReason.COMMAND);
            if (spawned == null) {
                LogCapture logs = logWindow.close();
                JsonObject fail = baseTestResult("test_entity", id.toString(), false, startNs, logs, exceptions);
                fail.addProperty("summary", "EntityType.create returned null");
                return fail;
            }
            Vec3 spawnPos = companion.position().add(2.5, 0.25, 0.0);
            spawned.setPos(spawnPos.x, spawnPos.y, spawnPos.z);
            added = level.addFreshEntity(spawned);

            try {
                spawned.tick();
                ticked = true;
            } catch (Throwable t) {
                exceptions.add(formatThrowableBrief("tick", t));
            }

            try {
                inspection = WorldInspector.inspectEntity(spawned);
            } catch (Throwable t) {
                exceptions.add(formatThrowableBrief("inspect", t));
            }
        } catch (Throwable t) {
            exceptions.add(formatThrowableBrief("spawn", t));
        } finally {
            if (cleanup && spawned != null) {
                try {
                    spawned.discard();
                    cleanedUp = true;
                } catch (Throwable t) {
                    exceptions.add(formatThrowableBrief("cleanup", t));
                }
            }
        }

        LogCapture logs = logWindow.close();
        boolean passed = spawned != null && added && ticked && exceptions.isEmpty() && logs.errorCount == 0;
        JsonObject out = baseTestResult("test_entity", id.toString(), passed, startNs, logs, exceptions);
        out.addProperty("summonable", entityType.canSummon());
        out.addProperty("added", added);
        out.addProperty("ticked", ticked);
        out.addProperty("cleanedUp", cleanedUp);
        if (spawned instanceof LivingEntity le) {
            out.addProperty("health", le.getHealth());
            out.addProperty("maxHealth", le.getMaxHealth());
        }
        if (spawned instanceof Mob mob) {
            out.addProperty("noAi", mob.isNoAi());
            out.addProperty("goalCount", mob.goalSelector.getAvailableGoals().size());
        }
        if (inspection != null) {
            out.add("inspection", inspection);
        }
        out.addProperty("summary", passed
                ? "spawned, ticked & inspected OK"
                : "entity test failed (added=" + added + ", ticked=" + ticked + ", exc=" + exceptions.size() + ")");
        return out;
    }

    // -------------------------------------------------------------------------
    // 5. Mod namespace audit (read-only)
    // -------------------------------------------------------------------------

    public static JsonObject auditMod(ServerLevel level, String modId) {
        BlockPos defaultCenter = level != null ? level.getRespawnData().pos() : BlockPos.ZERO;
        return auditMod(level, modId, defaultCenter, 24);
    }

    public static JsonObject auditMod(ServerLevel level, String modId, BlockPos center, int radius) {
        if (level == null) {
            return JsonUtil.err("INVALID_ARG", "ServerLevel is required");
        }
        if (modId == null || modId.isBlank()) {
            return JsonUtil.err("INVALID_ARG", "modId is required");
        }
        String ns = modId.trim().toLowerCase(Locale.ROOT);
        boolean loaded = false;
        try {
            loaded = ModList.get().isLoaded(ns);
        } catch (Throwable ignored) {
        }

        int blocksCount = 0;
        int itemsCount = 0;
        int entitiesCount = 0;
        int blockEntitiesCount = 0;
        int fluidsCount = 0;
        int recipesCount = 0;

        JsonArray issues = new JsonArray();
        JsonArray sampleBlocks = new JsonArray();
        JsonArray sampleItems = new JsonArray();
        JsonArray sampleEntities = new JsonArray();

        // Map Block -> BlockEntityType presence
        Set<Block> blocksWithValidBe = new HashSet<>();
        for (Identifier beId : BuiltInRegistries.BLOCK_ENTITY_TYPE.keySet()) {
            BlockEntityType<?> beType = BuiltInRegistries.BLOCK_ENTITY_TYPE.getValue(beId);
            if (beType != null) {
                if (ns.equals(beId.getNamespace())) {
                    blockEntitiesCount++;
                }
                try {
                    blocksWithValidBe.addAll(beType.getValidBlocks());
                } catch (Throwable t) {
                    if (ns.equals(beId.getNamespace())) {
                        addIssue(issues, "BLOCK_ENTITY_ERROR", beId.toString(), formatError(t));
                    }
                }
            }
        }

        // Blocks
        for (Identifier bId : BuiltInRegistries.BLOCK.keySet()) {
            if (!ns.equals(bId.getNamespace())) {
                continue;
            }
            blocksCount++;
            if (sampleBlocks.size() < MAX_AUDIT_SAMPLES) {
                sampleBlocks.add(bId.toString());
            }
            try {
                Block block = BuiltInRegistries.BLOCK.getValue(bId);
                if (block != null) {
                    BlockState state = block.defaultBlockState();
                    if ((block instanceof EntityBlock || state.hasBlockEntity()) && !blocksWithValidBe.contains(block)) {
                        addIssue(issues, "MISSING_BE_TYPE", bId.toString(),
                                "Block declares EntityBlock/hasBlockEntity but has no matching BlockEntityType");
                    }
                }
            } catch (Throwable t) {
                addIssue(issues, "BLOCK_DEFAULT_STATE_ERROR", bId.toString(), formatError(t));
            }
        }

        // Items
        for (Identifier iId : BuiltInRegistries.ITEM.keySet()) {
            if (!ns.equals(iId.getNamespace())) {
                continue;
            }
            itemsCount++;
            if (sampleItems.size() < MAX_AUDIT_SAMPLES) {
                sampleItems.add(iId.toString());
            }
            try {
                Item item = BuiltInRegistries.ITEM.getValue(iId);
                if (item != null) {
                    item.getDefaultInstance();
                }
            } catch (Throwable t) {
                addIssue(issues, "ITEM_DEFAULT_STACK_ERROR", iId.toString(), formatError(t));
            }
        }

        // Entities
        for (Identifier eId : BuiltInRegistries.ENTITY_TYPE.keySet()) {
            if (!ns.equals(eId.getNamespace())) {
                continue;
            }
            entitiesCount++;
            if (sampleEntities.size() < MAX_AUDIT_SAMPLES) {
                sampleEntities.add(eId.toString());
            }
        }

        // Fluids
        for (Identifier fId : BuiltInRegistries.FLUID.keySet()) {
            if (ns.equals(fId.getNamespace())) {
                fluidsCount++;
            }
        }

        // Recipes
        try {
            ContextMap ctx = SlotDisplayContext.fromLevel(level);
            for (RecipeHolder<?> holder : level.recipeAccess().getRecipes()) {
                if (holder == null) {
                    continue;
                }
                Identifier rId = holder.id().identifier();
                if (!ns.equals(rId.getNamespace())) {
                    continue;
                }
                recipesCount++;
                try {
                    List<RecipeDisplay> displays = safeDisplays(holder.value());
                    List<List<String>> ings = extractIngredientOptions(holder.value(), displays, ctx);
                    if (ings.isEmpty()) {
                        addIssue(issues, "RECIPE_NO_INGREDIENTS", rId.toString(),
                                "Recipe exposes zero readable ingredients");
                    }
                } catch (Throwable t) {
                    addIssue(issues, "RECIPE_ERROR", rId.toString(), formatError(t));
                }
            }
        } catch (Throwable t) {
            addIssue(issues, "RECIPE_SCAN_ERROR", ns, formatError(t));
        }

        // Area check for problematic live states belonging to modId
        int r = Math.max(4, Math.min(WorldInspector.MAX_AREA_RADIUS, radius));
        BlockPos safeCenter = center != null ? center : BlockPos.ZERO;
        int areaEntities = 0;
        int areaBlockEntities = 0;
        int removedBes = 0;
        int noAiMobs = 0;
        try {
            AABB box = new AABB(
                    safeCenter.getX() - r, Math.max(level.getMinY(), safeCenter.getY() - r), safeCenter.getZ() - r,
                    safeCenter.getX() + r + 1, Math.min(level.getMaxY() + 1, safeCenter.getY() + r + 1), safeCenter.getZ() + r + 1
            );
            for (Entity e : level.getEntities((Entity) null, box, ent -> ent != null && !ent.isRemoved())) {
                Identifier ek = BuiltInRegistries.ENTITY_TYPE.getKey(e.getType());
                if (ek != null && ns.equals(ek.getNamespace())) {
                    areaEntities++;
                    if (e instanceof Mob m && m.isNoAi()) {
                        noAiMobs++;
                    }
                }
            }
            int minCx = (safeCenter.getX() - r) >> 4;
            int maxCx = (safeCenter.getX() + r) >> 4;
            int minCz = (safeCenter.getZ() - r) >> 4;
            int maxCz = (safeCenter.getZ() + r) >> 4;
            for (int cx = minCx; cx <= maxCx; cx++) {
                for (int cz = minCz; cz <= maxCz; cz++) {
                    LevelChunk chunk = level.getChunkSource().getChunkNow(cx, cz);
                    if (chunk == null) {
                        continue;
                    }
                    for (Map.Entry<BlockPos, BlockEntity> en : chunk.getBlockEntities().entrySet()) {
                        BlockEntity be = en.getValue();
                        Identifier bek = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(be.getType());
                        if (bek != null && ns.equals(bek.getNamespace())) {
                            areaBlockEntities++;
                            if (be.isRemoved()) {
                                removedBes++;
                                addIssue(issues, "REMOVED_BE_IN_CHUNK", bek + "@" + en.getKey().toShortString(),
                                        "BlockEntity is still indexed in chunk map while marked removed");
                            }
                        }
                    }
                }
            }
        } catch (Throwable t) {
            addIssue(issues, "AREA_SCAN_ERROR", ns, formatError(t));
        }

        JsonObject registered = new JsonObject();
        registered.addProperty("blocks", blocksCount);
        registered.addProperty("items", itemsCount);
        registered.addProperty("entities", entitiesCount);
        registered.addProperty("blockEntities", blockEntitiesCount);
        registered.addProperty("fluids", fluidsCount);
        registered.addProperty("recipes", recipesCount);

        JsonObject area = new JsonObject();
        area.add("center", posJson(safeCenter));
        area.addProperty("radius", r);
        area.addProperty("modEntities", areaEntities);
        area.addProperty("modBlockEntities", areaBlockEntities);
        area.addProperty("removedBlockEntities", removedBes);
        area.addProperty("noAiMobs", noAiMobs);

        JsonObject samples = new JsonObject();
        samples.add("blocks", sampleBlocks);
        samples.add("items", sampleItems);
        samples.add("entities", sampleEntities);

        JsonObject out = JsonUtil.ok();
        out.addProperty("reportType", "mod_audit");
        out.addProperty("modId", ns);
        out.addProperty("loaded", loaded);
        out.add("registered", registered);
        out.add("area", area);
        out.add("samples", samples);
        out.addProperty("issueCount", issues.size());
        out.add("issues", issues);
        return out;
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static List<RecipeDisplay> safeDisplays(Recipe<?> recipe) {
        try {
            List<RecipeDisplay> list = recipe.display();
            return list != null ? list : List.of();
        } catch (Throwable ignored) {
            return List.of();
        }
    }

    private static Set<String> extractOutputIds(List<RecipeDisplay> displays, ContextMap ctx) {
        Set<String> outputs = new LinkedHashSet<>();
        for (RecipeDisplay display : displays) {
            if (display == null || display.result() == null) {
                continue;
            }
            try {
                for (ItemStack stack : display.result().resolveForStacks(ctx)) {
                    if (stack != null && !stack.isEmpty()) {
                        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
                        if (key != null) {
                            outputs.add(key.toString());
                        }
                    }
                }
            } catch (Throwable ignored) {
            }
        }
        return outputs;
    }

    private static List<List<String>> extractIngredientOptions(Recipe<?> recipe, List<RecipeDisplay> displays, ContextMap ctx) {
        List<List<String>> result = new ArrayList<>();
        if (!displays.isEmpty()) {
            RecipeDisplay primary = displays.get(0);
            if (primary instanceof ShapedCraftingRecipeDisplay shaped) {
                for (SlotDisplay slot : shaped.ingredients()) {
                    addSlotOptions(result, slot, ctx);
                }
            } else if (primary instanceof ShapelessCraftingRecipeDisplay shapeless) {
                for (SlotDisplay slot : shapeless.ingredients()) {
                    addSlotOptions(result, slot, ctx);
                }
            } else if (primary instanceof FurnaceRecipeDisplay furnace) {
                addSlotOptions(result, furnace.ingredient(), ctx);
            } else if (primary instanceof StonecutterRecipeDisplay stonecutter) {
                addSlotOptions(result, stonecutter.input(), ctx);
            } else if (primary instanceof SmithingRecipeDisplay smithing) {
                addSlotOptions(result, smithing.template(), ctx);
                addSlotOptions(result, smithing.base(), ctx);
                addSlotOptions(result, smithing.addition(), ctx);
            }
        }
        if (result.isEmpty()) {
            try {
                PlacementInfo info = recipe.placementInfo();
                if (info != null && info.ingredients() != null) {
                    for (Ingredient ing : info.ingredients()) {
                        if (ing == null || ing.isEmpty()) {
                            continue;
                        }
                        List<String> opts = new ArrayList<>();
                        ing.getValues().stream().limit(8).forEach(h -> h.unwrapKey().ifPresent(rk -> opts.add(rk.identifier().toString())));
                        result.add(opts);
                    }
                }
            } catch (Throwable ignored) {
            }
        }
        return result;
    }

    private static void addSlotOptions(List<List<String>> out, SlotDisplay slot, ContextMap ctx) {
        if (slot == null) {
            return;
        }
        List<String> opts = new ArrayList<>();
        try {
            for (ItemStack st : slot.resolveForStacks(ctx)) {
                if (st != null && !st.isEmpty()) {
                    Identifier key = BuiltInRegistries.ITEM.getKey(st.getItem());
                    if (key != null && !opts.contains(key.toString())) {
                        opts.add(key.toString());
                        if (opts.size() >= 8) {
                            break;
                        }
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        if (!opts.isEmpty()) {
            out.add(opts);
        }
    }

    private static Identifier parseIdentifier(String raw) {
        if (raw == null || raw.isBlank()) {
            return null;
        }
        return Identifier.tryParse(raw.trim().toLowerCase(Locale.ROOT));
    }

    private static JsonObject baseTestResult(
            String testType,
            String target,
            boolean passed,
            long startNs,
            LogCapture logs,
            JsonArray exceptions
    ) {
        JsonObject out = JsonUtil.ok();
        out.addProperty("reportType", "smoke_test");
        out.addProperty("testType", testType);
        out.addProperty("target", target);
        out.addProperty("verdict", passed ? "PASS" : "FAIL");
        out.addProperty("passed", passed);
        out.addProperty("elapsedMs", (System.nanoTime() - startNs) / 1_000_000L);
        out.addProperty("capturedErrorCount", logs.errorCount);
        out.addProperty("capturedWarnCount", logs.warnCount);
        out.add("capturedLogs", logs.entries);
        out.add("exceptions", exceptions);
        return out;
    }

    private static JsonObject failTest(String testType, String target, String error, long startNs) {
        JsonObject out = JsonUtil.err("TEST_FAILED", error);
        out.addProperty("reportType", "smoke_test");
        out.addProperty("testType", testType);
        out.addProperty("target", target != null ? target : "");
        out.addProperty("verdict", "FAIL");
        out.addProperty("passed", false);
        out.addProperty("elapsedMs", (System.nanoTime() - startNs) / 1_000_000L);
        out.addProperty("capturedErrorCount", 0);
        out.addProperty("capturedWarnCount", 0);
        out.add("exceptions", new JsonArray());
        out.add("capturedLogs", new JsonArray());
        return out;
    }

    private static String buildBlockSummary(
            boolean placed,
            boolean stateMatched,
            boolean expectedBeMissing,
            boolean interactionFailed,
            int excCount,
            int logErrs
    ) {
        if (placed && stateMatched && !expectedBeMissing && !interactionFailed && excCount == 0 && logErrs == 0) {
            return "placed, verified & inspected OK";
        }
        List<String> problems = new ArrayList<>();
        if (!placed) problems.add("setBlock=false");
        if (!stateMatched) problems.add("state mismatch");
        if (expectedBeMissing) problems.add("missing BlockEntity");
        if (interactionFailed) problems.add("interaction failed");
        if (excCount > 0) problems.add("exceptions=" + excCount);
        if (logErrs > 0) problems.add("logErrors=" + logErrs);
        return String.join(", ", problems);
    }

    private static void addIssue(JsonArray arr, String code, String target, String detail) {
        if (arr.size() >= MAX_AUDIT_ISSUES) {
            return;
        }
        JsonObject o = new JsonObject();
        o.addProperty("code", code);
        o.addProperty("target", target);
        o.addProperty("detail", detail);
        arr.add(o);
    }

    private static JsonObject posJson(BlockPos pos) {
        JsonObject o = new JsonObject();
        o.addProperty("x", pos.getX());
        o.addProperty("y", pos.getY());
        o.addProperty("z", pos.getZ());
        return o;
    }

    private static String formatThrowableBrief(String phase, Throwable t) {
        return phase + ": " + formatError(t);
    }

    private static String formatError(Throwable t) {
        return t.getClass().getSimpleName() + (t.getMessage() != null ? ": " + t.getMessage() : "");
    }

    private record LogCapture(int errorCount, int warnCount, JsonArray entries) {
    }

    private static final class LogWindow {
        private final OalgoServerLogAppender appender;
        private final long cursor;

        private LogWindow(OalgoServerLogAppender appender, long cursor) {
            this.appender = appender;
            this.cursor = cursor;
        }

        static LogWindow open() {
            OalgoServerLogAppender app = OalgoServerLogAppender.getInstance();
            return new LogWindow(app, app != null ? app.snapshotCursor() : 0L);
        }

        LogCapture close() {
            JsonArray arr = new JsonArray();
            if (appender == null) {
                return new LogCapture(0, 0, arr);
            }
            int errors = 0;
            int warns = 0;
            for (OalgoServerLogAppender.LogEntry entry : appender.entriesSince(cursor, MAX_CAPTURED_LOGS)) {
                arr.add(entry.toJson());
                if ("ERROR".equals(entry.level()) || "FATAL".equals(entry.level())) {
                    errors++;
                } else if ("WARN".equals(entry.level())) {
                    warns++;
                }
            }
            return new LogCapture(errors, warns, arr);
        }
    }
}
