package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mojang.serialization.Codec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import org.jetbrains.annotations.Nullable;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.ItemStackWithSlot;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.food.FoodProperties;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.Tool;
import net.minecraft.world.item.component.Weapon;
import net.minecraft.world.item.equipment.Equippable;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;

/**
 * Thread-safe inventory for {@link OalgoCompanionEntity}: 36 main slots (0..8 hotbar, 9..35 pack),
 * 4 armor slots (FEET=0, LEGS=1, CHEST=2, HEAD=3), and 1 offhand slot.
 * <p>
 * All pure matching/scoring helpers are exposed as static methods that do not touch Minecraft
 * registries, allowing thorough unit testing without server bootstrap.
 */
public final class CompanionInventory {
    public static final int MAIN_SIZE = 36;
    public static final int HOTBAR_SIZE = 9;
    public static final int ARMOR_SIZE = 4;
    public static final int OFFHAND_SIZE = 1;

    private static final EquipmentSlot[] ARMOR_SLOTS = {
            EquipmentSlot.FEET,
            EquipmentSlot.LEGS,
            EquipmentSlot.CHEST,
            EquipmentSlot.HEAD
    };

    private static final String KEY_MAIN = "Main";
    private static final String KEY_ARMOR = "Armor";
    private static final String KEY_OFFHAND = "Offhand";
    private static final String KEY_SELECTED_HOTBAR = "SelectedHotbar";

    private final Object lock = new Object();
    private final SimpleContainer main;
    private final SimpleContainer armor;
    private final SimpleContainer offhand;
    private volatile int selectedHotbar;

    public CompanionInventory() {
        this.main = new SimpleContainer(MAIN_SIZE);
        this.armor = new SimpleContainer(ARMOR_SIZE);
        this.offhand = new SimpleContainer(OFFHAND_SIZE);
        this.selectedHotbar = 0;
    }

    public SimpleContainer getMainContainer() {
        return main;
    }

    public SimpleContainer getArmorContainer() {
        return armor;
    }

    public SimpleContainer getOffhandContainer() {
        return offhand;
    }

    public int getSelectedHotbar() {
        return selectedHotbar;
    }

    public void setSelectedHotbar(int slot) {
        this.selectedHotbar = normalizeHotbarSlot(slot);
    }

    public ItemStack getItem(int slot) {
        synchronized (lock) {
            if (slot < 0 || slot >= MAIN_SIZE) {
                return ItemStack.EMPTY;
            }
            return main.getItem(slot);
        }
    }

    public void setItem(int slot, ItemStack stack) {
        synchronized (lock) {
            if (slot < 0 || slot >= MAIN_SIZE) {
                return;
            }
            main.setItem(slot, stack == null ? ItemStack.EMPTY : stack);
        }
    }

    /**
     * Adds as much of {@code stack} as fits into the 36 main slots (stacking first, then empty
     * slots). Returns any leftover remainder (or {@link ItemStack#EMPTY} if completely inserted).
     */
    public ItemStack addItem(ItemStack stack) {
        synchronized (lock) {
            if (stack == null || stack.isEmpty()) {
                return ItemStack.EMPTY;
            }
            ItemStack remaining = stack.copy();
            // First pass: merge into existing partial stacks of the same item & components.
            for (int i = 0; i < MAIN_SIZE && !remaining.isEmpty(); i++) {
                ItemStack existing = main.getItem(i);
                if (!existing.isEmpty() && ItemStack.isSameItemSameComponents(existing, remaining)) {
                    int max = Math.min(existing.getMaxStackSize(), main.getMaxStackSize());
                    int space = max - existing.getCount();
                    if (space > 0) {
                        int moved = Math.min(space, remaining.getCount());
                        existing.grow(moved);
                        remaining.shrink(moved);
                        main.setItem(i, existing);
                    }
                }
            }
            // Second pass: place into empty slots.
            for (int i = 0; i < MAIN_SIZE && !remaining.isEmpty(); i++) {
                if (main.getItem(i).isEmpty()) {
                    int max = Math.min(remaining.getMaxStackSize(), main.getMaxStackSize());
                    int moved = Math.min(max, remaining.getCount());
                    main.setItem(i, remaining.copyWithCount(moved));
                    remaining.shrink(moved);
                }
            }
            return remaining.isEmpty() ? ItemStack.EMPTY : remaining;
        }
    }

    public boolean canAddItem(ItemStack stack) {
        synchronized (lock) {
            if (stack == null || stack.isEmpty()) {
                return true;
            }
            int needed = stack.getCount();
            for (int i = 0; i < MAIN_SIZE && needed > 0; i++) {
                ItemStack existing = main.getItem(i);
                if (existing.isEmpty()) {
                    needed -= Math.min(stack.getMaxStackSize(), main.getMaxStackSize());
                } else if (ItemStack.isSameItemSameComponents(existing, stack)) {
                    int max = Math.min(existing.getMaxStackSize(), main.getMaxStackSize());
                    needed -= Math.max(0, max - existing.getCount());
                }
            }
            return needed <= 0;
        }
    }

    public ItemStack removeItem(int slot, int count) {
        synchronized (lock) {
            if (slot < 0 || slot >= MAIN_SIZE || count <= 0) {
                return ItemStack.EMPTY;
            }
            return main.removeItem(slot, count);
        }
    }

    /**
     * Removes up to {@code maxCount} items whose exact normalized registry ID equals
     * {@code exactItemId} (never substring-matching unrelated items such as {@code sticky_piston}
     * when removing {@code minecraft:stick}).
     *
     * @return the total number of items removed.
     */
    public int removeExactItem(String exactItemId, int maxCount) {
        if (maxCount <= 0 || exactItemId == null || exactItemId.isBlank()) {
            return 0;
        }
        String norm = exactItemId.trim().toLowerCase(Locale.ROOT);
        if (!norm.contains(":")) {
            norm = "minecraft:" + norm;
        }
        synchronized (lock) {
            int remaining = maxCount;
            int removed = 0;
            for (int i = 0; i < MAIN_SIZE && remaining > 0; i++) {
                ItemStack stack = main.getItem(i);
                if (!stack.isEmpty() && itemIdOf(stack).equalsIgnoreCase(norm)) {
                    int take = Math.min(remaining, stack.getCount());
                    ItemStack taken = main.removeItem(i, take);
                    removed += taken.getCount();
                    remaining -= taken.getCount();
                }
            }
            return removed;
        }
    }

    /**
     * Removes up to {@code maxCount} items matching {@code query} from main inventory slots.
     *
     * @return the total number of items removed.
     */
    public int removeItemByQuery(String query, int maxCount) {
        if (maxCount <= 0 || query == null || query.isBlank()) {
            return 0;
        }
        synchronized (lock) {
            int remaining = maxCount;
            int removed = 0;
            for (int i = 0; i < MAIN_SIZE && remaining > 0; i++) {
                ItemStack stack = main.getItem(i);
                if (!stack.isEmpty() && matchesStack(stack, query)) {
                    int take = Math.min(remaining, stack.getCount());
                    ItemStack taken = main.removeItem(i, take);
                    removed += taken.getCount();
                    remaining -= taken.getCount();
                }
            }
            return removed;
        }
    }

    /**
     * Finds the first main-inventory slot (0..35) whose item matches {@code query}.
     */
    public int findItem(String query) {
        if (query == null || query.isBlank()) {
            return -1;
        }
        synchronized (lock) {
            for (int i = 0; i < MAIN_SIZE; i++) {
                ItemStack stack = main.getItem(i);
                if (!stack.isEmpty() && matchesStack(stack, query)) {
                    return i;
                }
            }
            return -1;
        }
    }

    /**
     * Counts all matching items in main inventory slots (0..35) and offhand.
     */
    public int countItem(String query) {
        return countItem(query, false);
    }

    /**
     * Counts all matching items in main inventory slots (and optionally armor/offhand).
     */
    public int countItem(String query, boolean includeArmor) {
        if (query == null || query.isBlank()) {
            return 0;
        }
        synchronized (lock) {
            int total = 0;
            for (int i = 0; i < MAIN_SIZE; i++) {
                ItemStack stack = main.getItem(i);
                if (!stack.isEmpty() && matchesStack(stack, query)) {
                    total += stack.getCount();
                }
            }
            ItemStack off = offhand.getItem(0);
            if (!off.isEmpty() && matchesStack(off, query)) {
                total += off.getCount();
            }
            if (includeArmor) {
                for (int i = 0; i < ARMOR_SIZE; i++) {
                    ItemStack arm = armor.getItem(i);
                    if (!arm.isEmpty() && matchesStack(arm, query)) {
                        total += arm.getCount();
                    }
                }
            }
            return total;
        }
    }

    public ItemStack getMainHand() {
        synchronized (lock) {
            return main.getItem(selectedHotbar);
        }
    }

    public void setMainHand(ItemStack stack) {
        synchronized (lock) {
            main.setItem(selectedHotbar, stack == null ? ItemStack.EMPTY : stack);
        }
    }

    public ItemStack getOffHand() {
        synchronized (lock) {
            return offhand.getItem(0);
        }
    }

    public void setOffHand(ItemStack stack) {
        synchronized (lock) {
            offhand.setItem(0, stack == null ? ItemStack.EMPTY : stack);
        }
    }

    public ItemStack getArmor(EquipmentSlot slot) {
        int idx = armorIndexForSlot(slot);
        if (idx < 0) {
            return ItemStack.EMPTY;
        }
        synchronized (lock) {
            return armor.getItem(idx);
        }
    }

    public void setArmor(EquipmentSlot slot, ItemStack stack) {
        int idx = armorIndexForSlot(slot);
        if (idx < 0) {
            return;
        }
        synchronized (lock) {
            armor.setItem(idx, stack == null ? ItemStack.EMPTY : stack);
        }
    }

    /**
     * Selects the best mining tool for {@code state} across all 36 main slots. If the best tool
     * lives in slots 9..35, it is swapped into the currently selected hotbar slot.
     * Falls back to modded-block tool category hints (axe for logs/wood, pickaxe for ores/stone,
     * shovel for dirt/sand/gravel) when a modded block lacks vanilla mineable tags.
     *
     * @return the active hotbar slot (0..8), or {@code -1} if no tool improves on bare hands.
     */
    public int selectBestToolFor(BlockState state) {
        if (state == null) {
            return -1;
        }
        Identifier blockKey = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        String toolHint = classifyBlockToolHint(blockKey != null ? blockKey.toString() : "");
        synchronized (lock) {
            double[] scores = new double[MAIN_SIZE];
            for (int i = 0; i < MAIN_SIZE; i++) {
                ItemStack stack = main.getItem(i);
                if (stack.isEmpty()) {
                    scores[i] = 0.0;
                    continue;
                }
                Tool tool = stack.get(DataComponents.TOOL);
                float destroySpeed = stack.getDestroySpeed(state);
                boolean correct = stack.isCorrectToolForDrops(state);
                double durability = durabilityRatio(stack);
                if (tool == null && destroySpeed <= 1.0F && !correct) {
                    scores[i] = 0.0;
                    continue;
                }
                double score = computeToolScore(correct, destroySpeed, durability);
                if (score <= 0.0 && !toolHint.isEmpty() && matchesToolHint(itemIdOf(stack), toolHint)) {
                    // Modded block without vanilla mineable tag: prefer matching tool tier by speed/durability.
                    float baseSpeed = tool != null ? Math.max(2.0F, tool.defaultMiningSpeed()) : 2.0F;
                    score = 25.0 + baseSpeed * 5.0 + durability;
                }
                scores[i] = score;
            }
            int bestIdx = selectBestPositiveScoreIndex(scores);
            if (bestIdx < 0) {
                return -1;
            }
            return bringSlotToHotbar(bestIdx);
        }
    }

    /**
     * Selects the highest-damage weapon across all 36 main slots (swapping into hotbar if needed).
     *
     * @return the active hotbar slot (0..8), or {@code -1} if no weapon is present.
     */
    public int selectBestWeapon() {
        synchronized (lock) {
            double[] scores = new double[MAIN_SIZE];
            for (int i = 0; i < MAIN_SIZE; i++) {
                ItemStack stack = main.getItem(i);
                if (stack.isEmpty()) {
                    scores[i] = 0.0;
                    continue;
                }
                double dmg = extractAttributeSum(stack, EquipmentSlot.MAINHAND, Attributes.ATTACK_DAMAGE);
                Weapon weapon = stack.get(DataComponents.WEAPON);
                if (dmg <= 0.0 && weapon == null) {
                    scores[i] = 0.0;
                    continue;
                }
                double bonus = weapon != null ? 0.5 + weapon.disableBlockingForSeconds() * 0.1 : 0.0;
                scores[i] = computeWeaponScore(dmg + bonus, durabilityRatio(stack));
            }
            int bestIdx = selectBestPositiveScoreIndex(scores);
            if (bestIdx < 0) {
                return -1;
            }
            return bringSlotToHotbar(bestIdx);
        }
    }

    /**
     * Scans main inventory slots and equips strictly better armor into HEAD/CHEST/LEGS/FEET.
     * Replaced pieces are swapped back into the main inventory slot.
     *
     * @return number of armor slots upgraded.
     */
    public int autoEquipBestArmor() {
        synchronized (lock) {
            int upgraded = 0;
            for (int armorIdx = 0; armorIdx < ARMOR_SLOTS.length; armorIdx++) {
                EquipmentSlot slot = ARMOR_SLOTS[armorIdx];
                ItemStack current = armor.getItem(armorIdx);
                double currentScore = current.isEmpty() ? 0.0 : computeStackArmorScore(current, slot);
                int bestMainSlot = -1;
                double bestScore = currentScore;

                for (int i = 0; i < MAIN_SIZE; i++) {
                    ItemStack candidate = main.getItem(i);
                    if (candidate.isEmpty()) {
                        continue;
                    }
                    Equippable equippable = candidate.get(DataComponents.EQUIPPABLE);
                    if (equippable == null || equippable.slot() != slot) {
                        continue;
                    }
                    double score = computeStackArmorScore(candidate, slot);
                    if (score > bestScore + 1.0e-6) {
                        bestScore = score;
                        bestMainSlot = i;
                    }
                }

                if (bestMainSlot >= 0) {
                    ItemStack replacement = main.getItem(bestMainSlot);
                    main.setItem(bestMainSlot, current);
                    armor.setItem(armorIdx, replacement);
                    upgraded++;
                }
            }
            return upgraded;
        }
    }

    /**
     * Finds the best edible food slot in main inventory (0..35), or {@code -1} if none exists.
     */
    public int findFoodSlot() {
        synchronized (lock) {
            double[] scores = new double[MAIN_SIZE];
            for (int i = 0; i < MAIN_SIZE; i++) {
                ItemStack stack = main.getItem(i);
                if (stack.isEmpty()) {
                    scores[i] = 0.0;
                    continue;
                }
                FoodProperties food = stack.get(DataComponents.FOOD);
                if (food == null || food.nutrition() <= 0) {
                    scores[i] = 0.0;
                    continue;
                }
                scores[i] = computeFoodScore(food.nutrition(), food.saturation());
            }
            return selectBestPositiveScoreIndex(scores);
        }
    }

    public boolean isEmpty() {
        synchronized (lock) {
            for (int i = 0; i < MAIN_SIZE; i++) {
                if (!main.getItem(i).isEmpty()) {
                    return false;
                }
            }
            for (int i = 0; i < ARMOR_SIZE; i++) {
                if (!armor.getItem(i).isEmpty()) {
                    return false;
                }
            }
            return offhand.getItem(0).isEmpty();
        }
    }

    public int usedSlotCount() {
        synchronized (lock) {
            int used = 0;
            for (int i = 0; i < MAIN_SIZE; i++) {
                if (!main.getItem(i).isEmpty()) {
                    used++;
                }
            }
            return used;
        }
    }

    /**
     * Counts all non-empty slots across main (36), armor (4), and offhand (1).
     */
    public int totalNonEmptySlotCount() {
        synchronized (lock) {
            int used = 0;
            for (int i = 0; i < MAIN_SIZE; i++) {
                if (!main.getItem(i).isEmpty()) {
                    used++;
                }
            }
            for (int i = 0; i < ARMOR_SIZE; i++) {
                if (!armor.getItem(i).isEmpty()) {
                    used++;
                }
            }
            if (!offhand.getItem(0).isEmpty()) {
                used++;
            }
            return used;
        }
    }

    /**
     * Immutable Codec-serializable inventory snapshot persisted in {@link CompanionSavedData}
     * so explicit companion recovery never loses main, armor, or offhand items.
     */
    public record SavedSnapshot(
            int selectedHotbar,
            List<ItemStackWithSlot> main,
            List<ItemStackWithSlot> armor,
            List<ItemStackWithSlot> offhand
    ) {
        public static final SavedSnapshot EMPTY = new SavedSnapshot(0, List.of(), List.of(), List.of());

        public SavedSnapshot {
            selectedHotbar = normalizeHotbarSlot(selectedHotbar);
            main = main == null ? List.of() : List.copyOf(main);
            armor = armor == null ? List.of() : List.copyOf(armor);
            offhand = offhand == null ? List.of() : List.copyOf(offhand);
        }

        public static final Codec<SavedSnapshot> CODEC = RecordCodecBuilder.create(inst -> inst.group(
                Codec.INT.optionalFieldOf("selected_hotbar", 0).forGetter(SavedSnapshot::selectedHotbar),
                ItemStackWithSlot.CODEC.listOf().optionalFieldOf("main", List.of()).forGetter(SavedSnapshot::main),
                ItemStackWithSlot.CODEC.listOf().optionalFieldOf("armor", List.of()).forGetter(SavedSnapshot::armor),
                ItemStackWithSlot.CODEC.listOf().optionalFieldOf("offhand", List.of()).forGetter(SavedSnapshot::offhand)
        ).apply(inst, SavedSnapshot::new));

        public boolean isEmpty() {
            return main.isEmpty() && armor.isEmpty() && offhand.isEmpty();
        }

        public int totalNonEmptySlots() {
            return main.size() + armor.size() + offhand.size();
        }
    }

    /**
     * Captures a defensive deep-copy snapshot of all 36 main slots, 4 armor slots, offhand,
     * and selected hotbar index for {@link CompanionSavedData} persistence.
     */
    public SavedSnapshot toSavedSnapshot() {
        synchronized (lock) {
            return new SavedSnapshot(
                    selectedHotbar,
                    snapshotContainer(main),
                    snapshotContainer(armor),
                    snapshotContainer(offhand)
            );
        }
    }

    /**
     * Restores all 36 main slots, 4 armor slots, offhand, and selected hotbar index from a
     * persisted {@link SavedSnapshot}.
     */
    public void restoreFromSavedSnapshot(@Nullable SavedSnapshot snapshot) {
        synchronized (lock) {
            main.clearContent();
            armor.clearContent();
            offhand.clearContent();
            if (snapshot == null) {
                selectedHotbar = 0;
                return;
            }
            selectedHotbar = normalizeHotbarSlot(snapshot.selectedHotbar());
            restoreContainer(snapshot.main(), main);
            restoreContainer(snapshot.armor(), armor);
            restoreContainer(snapshot.offhand(), offhand);
        }
    }

    private static List<ItemStackWithSlot> snapshotContainer(SimpleContainer container) {
        List<ItemStackWithSlot> out = new ArrayList<>();
        for (int i = 0; i < container.getContainerSize(); i++) {
            ItemStack stack = container.getItem(i);
            if (!stack.isEmpty()) {
                out.add(new ItemStackWithSlot(i, stack.copy()));
            }
        }
        return out;
    }

    private static void restoreContainer(List<ItemStackWithSlot> entries, SimpleContainer container) {
        if (entries == null) {
            return;
        }
        int size = container.getContainerSize();
        for (ItemStackWithSlot entry : entries) {
            if (entry != null && entry.isValidInContainer(size) && !entry.stack().isEmpty()) {
                container.setItem(entry.slot(), entry.stack().copy());
            }
        }
    }

    public void clear() {
        synchronized (lock) {
            main.clearContent();
            armor.clearContent();
            offhand.clearContent();
            selectedHotbar = 0;
        }
    }

    public void dropAll(ServerLevel level, double x, double y, double z) {
        if (level == null || level.isClientSide()) {
            return;
        }
        synchronized (lock) {
            for (int i = 0; i < MAIN_SIZE; i++) {
                dropSlot(level, x, y, z, main.removeItemNoUpdate(i));
            }
            for (int i = 0; i < ARMOR_SIZE; i++) {
                dropSlot(level, x, y, z, armor.removeItemNoUpdate(i));
            }
            dropSlot(level, x, y, z, offhand.removeItemNoUpdate(0));
        }
    }

    private static void dropSlot(ServerLevel level, double x, double y, double z, ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return;
        }
        ItemEntity drop = new ItemEntity(level, x, y + 0.5, z, stack.copy());
        drop.setDefaultPickUpDelay();
        level.addFreshEntity(drop);
    }

    public void save(ValueOutput out) {
        if (out == null) {
            return;
        }
        synchronized (lock) {
            out.putInt(KEY_SELECTED_HOTBAR, selectedHotbar);
            saveContainer(out.list(KEY_MAIN, ItemStackWithSlot.CODEC), main);
            saveContainer(out.list(KEY_ARMOR, ItemStackWithSlot.CODEC), armor);
            saveContainer(out.list(KEY_OFFHAND, ItemStackWithSlot.CODEC), offhand);
        }
    }

    public void load(ValueInput in) {
        if (in == null) {
            return;
        }
        synchronized (lock) {
            main.clearContent();
            armor.clearContent();
            offhand.clearContent();
            selectedHotbar = normalizeHotbarSlot(in.getIntOr(KEY_SELECTED_HOTBAR, 0));
            loadContainer(in.listOrEmpty(KEY_MAIN, ItemStackWithSlot.CODEC), main);
            loadContainer(in.listOrEmpty(KEY_ARMOR, ItemStackWithSlot.CODEC), armor);
            loadContainer(in.listOrEmpty(KEY_OFFHAND, ItemStackWithSlot.CODEC), offhand);
        }
    }

    public JsonObject toJson() {
        synchronized (lock) {
            JsonObject obj = new JsonObject();
            obj.addProperty("selectedHotbar", selectedHotbar);
            obj.addProperty("usedSlots", usedSlotCount());
            obj.addProperty("capacity", MAIN_SIZE);
            obj.add("mainHand", stackToJson(main.getItem(selectedHotbar), selectedHotbar));
            obj.add("offHand", stackToJson(offhand.getItem(0), 0));

            JsonObject armorObj = new JsonObject();
            for (int i = 0; i < ARMOR_SLOTS.length; i++) {
                EquipmentSlot slot = ARMOR_SLOTS[i];
                armorObj.add(slot.getName(), stackToJson(armor.getItem(i), i));
            }
            obj.add("armor", armorObj);

            JsonArray slots = new JsonArray();
            for (int i = 0; i < MAIN_SIZE; i++) {
                ItemStack stack = main.getItem(i);
                if (!stack.isEmpty()) {
                    slots.add(stackToJson(stack, i));
                }
            }
            obj.add("slots", slots);
            return obj;
        }
    }

    /**
     * Compact inventory summary for frequent roster/snapshot payloads.
     */
    public JsonObject toSummaryJson() {
        synchronized (lock) {
            JsonObject obj = new JsonObject();
            obj.addProperty("selectedHotbar", selectedHotbar);
            obj.addProperty("usedSlots", usedSlotCount());
            obj.addProperty("capacity", MAIN_SIZE);
            obj.addProperty("mainHandId", itemIdOf(main.getItem(selectedHotbar)));
            obj.addProperty("mainHandCount", main.getItem(selectedHotbar).getCount());
            obj.addProperty("offHandId", itemIdOf(offhand.getItem(0)));
            obj.addProperty("hasFood", findFoodSlot() >= 0);
            return obj;
        }
    }

    private int bringSlotToHotbar(int slotIdx) {
        if (slotIdx < HOTBAR_SIZE) {
            selectedHotbar = slotIdx;
            return slotIdx;
        }
        ItemStack target = main.getItem(slotIdx);
        ItemStack displaced = main.getItem(selectedHotbar);
        main.setItem(selectedHotbar, target);
        main.setItem(slotIdx, displaced);
        return selectedHotbar;
    }

    private static void saveContainer(ValueOutput.TypedOutputList<ItemStackWithSlot> out, SimpleContainer container) {
        for (int i = 0; i < container.getContainerSize(); i++) {
            ItemStack stack = container.getItem(i);
            if (!stack.isEmpty()) {
                out.add(new ItemStackWithSlot(i, stack.copy()));
            }
        }
    }

    private static void loadContainer(ValueInput.TypedInputList<ItemStackWithSlot> in, SimpleContainer container) {
        int size = container.getContainerSize();
        for (ItemStackWithSlot entry : in) {
            if (entry != null && entry.isValidInContainer(size) && !entry.stack().isEmpty()) {
                container.setItem(entry.slot(), entry.stack().copy());
            }
        }
    }

    private static double computeStackArmorScore(ItemStack stack, EquipmentSlot slot) {
        double armorVal = extractAttributeSum(stack, slot, Attributes.ARMOR);
        double toughness = extractAttributeSum(stack, slot, Attributes.ARMOR_TOUGHNESS);
        return computeArmorScore(armorVal, toughness, durabilityRatio(stack));
    }

    private static double extractAttributeSum(
            ItemStack stack,
            EquipmentSlot slot,
            net.minecraft.core.Holder<net.minecraft.world.entity.ai.attributes.Attribute> attribute
    ) {
        ItemAttributeModifiers mods = stack.get(DataComponents.ATTRIBUTE_MODIFIERS);
        if (mods == null) {
            return 0.0;
        }
        double add = 0.0;
        for (ItemAttributeModifiers.Entry entry : mods.modifiers()) {
            if (entry.slot().test(slot) && entry.attribute().equals(attribute)) {
                AttributeModifier mod = entry.modifier();
                if (mod.operation() == AttributeModifier.Operation.ADD_VALUE) {
                    add += mod.amount();
                } else {
                    add += Math.abs(mod.amount());
                }
            }
        }
        return add;
    }

    private static double durabilityRatio(ItemStack stack) {
        if (!stack.isDamageableItem()) {
            return 1.0;
        }
        int max = stack.getMaxDamage();
        if (max <= 0) {
            return 1.0;
        }
        int remaining = Math.max(0, max - stack.getDamageValue());
        return (double) remaining / (double) max;
    }

    private static boolean matchesStack(ItemStack stack, String query) {
        String id = itemIdOf(stack);
        String name = stack.getHoverName().getString();
        return matchesQuery(id, name, query);
    }

    private static String itemIdOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key != null ? key.toString() : "";
    }

    private static JsonObject stackToJson(ItemStack stack, int slot) {
        JsonObject o = new JsonObject();
        o.addProperty("slot", slot);
        if (stack == null || stack.isEmpty()) {
            o.addProperty("empty", true);
            o.addProperty("id", "");
            o.addProperty("count", 0);
            return o;
        }
        o.addProperty("empty", false);
        o.addProperty("id", itemIdOf(stack));
        o.addProperty("name", stack.getHoverName().getString());
        o.addProperty("count", stack.getCount());
        if (stack.isDamageableItem()) {
            o.addProperty("damage", stack.getDamageValue());
            o.addProperty("maxDamage", stack.getMaxDamage());
        }
        return o;
    }

    // ---- Pure-Java unit-testable static helpers (no MC registry bootstrap required) ----

    public static int normalizeHotbarSlot(int slot) {
        if (slot < 0) {
            return 0;
        }
        return Math.min(slot, HOTBAR_SIZE - 1);
    }

    public static int armorIndexForSlot(EquipmentSlot slot) {
        if (slot == null) {
            return -1;
        }
        return switch (slot) {
            case FEET -> 0;
            case LEGS -> 1;
            case CHEST -> 2;
            case HEAD -> 3;
            default -> -1;
        };
    }

    public static EquipmentSlot slotForArmorIndex(int index) {
        if (index < 0 || index >= ARMOR_SLOTS.length) {
            return null;
        }
        return ARMOR_SLOTS[index];
    }

    public static String normalizeQuery(String query) {
        if (query == null) {
            return "";
        }
        return query.trim().toLowerCase(Locale.ROOT);
    }

    /**
     * Matches an item ID (e.g. {@code minecraft:diamond_pickaxe}) or display name against a user
     * query (exact id, path suffix without namespace, or substring match).
     */
    public static boolean matchesQuery(String itemId, String displayName, String query) {
        String q = normalizeQuery(query);
        if (q.isEmpty()) {
            return false;
        }
        String idLower = itemId == null ? "" : itemId.toLowerCase(Locale.ROOT);
        String nameLower = displayName == null ? "" : displayName.toLowerCase(Locale.ROOT);

        if (idLower.equals(q) || nameLower.equals(q)) {
            return true;
        }
        int colon = idLower.indexOf(':');
        String path = colon >= 0 ? idLower.substring(colon + 1) : idLower;
        if (path.equals(q)) {
            return true;
        }
        return idLower.contains(q) || path.contains(q) || nameLower.contains(q);
    }

    /**
     * Classifies a block ID into a preferred tool category ({@code "axe"}, {@code "pickaxe"},
     * {@code "shovel"}, {@code "shears"}, or {@code ""}) for modded blocks that may omit vanilla
     * {@code #minecraft:mineable/*} tags.
     */
    public static String classifyBlockToolHint(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return "";
        }
        String lower = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        if (path.endsWith("_log") || path.endsWith("_wood") || path.endsWith("_stem")
                || path.endsWith("_hyphae") || path.endsWith("_planks") || path.contains("chest")
                || path.contains("barrel") || path.contains("crafting_table") || path.endsWith("_fence")
                || path.endsWith("_door")) {
            return "axe";
        }
        if (path.endsWith("_ore") || path.contains("_ore_") || path.startsWith("ore_")
                || path.contains("stone") || path.contains("deepslate") || path.contains("basalt")
                || path.contains("obsidian") || path.contains("brick") || path.contains("granite")
                || path.contains("diorite") || path.contains("andesite") || path.contains("terracotta")
                || path.contains("concrete") || path.contains("iron_block") || path.contains("copper")
                || path.contains("furnace") || path.contains("casing")) {
            return "pickaxe";
        }
        if (path.contains("dirt") || path.contains("grass_block") || path.contains("sand")
                || path.contains("gravel") || path.contains("clay") || path.contains("mud")
                || path.contains("podzol") || path.contains("mycelium") || path.contains("snow")) {
            return "shovel";
        }
        if (path.endsWith("_leaves") || path.endsWith("_wool")) {
            return "shears";
        }
        return "";
    }

    public static boolean matchesToolHint(String itemId, String toolHint) {
        if (itemId == null || itemId.isBlank() || toolHint == null || toolHint.isBlank()) {
            return false;
        }
        String lower = itemId.toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        return switch (toolHint) {
            case "axe" -> path.contains("axe") && !path.contains("pickaxe");
            case "pickaxe" -> path.contains("pickaxe") || path.contains("drill") || path.contains("paxel") || path.contains("aiot");
            case "shovel" -> path.contains("shovel") || path.contains("spade") || path.contains("paxel") || path.contains("aiot");
            case "shears" -> path.contains("shears");
            default -> false;
        };
    }

    public static double computeToolScore(boolean correctForDrops, float destroySpeed, double durabilityRatio) {
        if (destroySpeed <= 1.0F && !correctForDrops) {
            return 0.0;
        }
        double dur = Math.max(0.0, Math.min(1.0, durabilityRatio));
        double base = Math.max(0.0, destroySpeed);
        return (correctForDrops ? 100.0 : 0.0) + base * 10.0 + dur;
    }

    public static double computeWeaponScore(double attackDamage, double durabilityRatio) {
        if (attackDamage <= 0.0) {
            return 0.0;
        }
        double dur = Math.max(0.0, Math.min(1.0, durabilityRatio));
        return attackDamage * 10.0 + dur;
    }

    public static double computeArmorScore(double armor, double toughness, double durabilityRatio) {
        if (armor <= 0.0 && toughness <= 0.0) {
            return 0.0;
        }
        double dur = Math.max(0.0, Math.min(1.0, durabilityRatio));
        return armor * 10.0 + toughness * 4.0 + dur;
    }

    public static double computeFoodScore(int nutrition, float saturationModifier) {
        if (nutrition <= 0) {
            return 0.0;
        }
        return nutrition + Math.max(0.0, saturationModifier) * 2.0;
    }

    public static int selectBestPositiveScoreIndex(double[] scores) {
        if (scores == null || scores.length == 0) {
            return -1;
        }
        int bestIdx = -1;
        double best = 0.0;
        for (int i = 0; i < scores.length; i++) {
            double s = scores[i];
            if (Double.isFinite(s) && s > best) {
                best = s;
                bestIdx = i;
            }
        }
        return bestIdx;
    }

    public static int findFirstMatchingIndex(List<String> itemIds, List<String> displayNames, String query) {
        if (itemIds == null || itemIds.isEmpty()) {
            return -1;
        }
        for (int i = 0; i < itemIds.size(); i++) {
            String name = displayNames != null && i < displayNames.size() ? displayNames.get(i) : "";
            if (matchesQuery(itemIds.get(i), name, query)) {
                return i;
            }
        }
        return -1;
    }

    public static int countMatching(List<String> itemIds, List<Integer> counts, String query) {
        if (itemIds == null || counts == null) {
            return 0;
        }
        int total = 0;
        int len = Math.min(itemIds.size(), counts.size());
        for (int i = 0; i < len; i++) {
            Integer c = counts.get(i);
            if (c != null && c > 0 && matchesQuery(itemIds.get(i), "", query)) {
                total += c;
            }
        }
        return total;
    }
}
