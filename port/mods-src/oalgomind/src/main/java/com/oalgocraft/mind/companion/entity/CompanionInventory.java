package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mojang.serialization.Codec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import it.unimi.dsi.fastutil.objects.Object2IntMap;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.ItemStackWithSlot;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.food.FoodProperties;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.Tool;
import net.minecraft.world.item.component.Weapon;
import net.minecraft.world.item.enchantment.Enchantment;
import net.minecraft.world.item.enchantment.ItemEnchantments;
import net.minecraft.world.item.equipment.Equippable;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import org.jetbrains.annotations.Nullable;

/**
 * Thread-safe inventory for {@link OalgoCompanionEntity}: 36 main slots (0..8 hotbar, 9..35 pack),
 * 4 armor slots (FEET=0, LEGS=1, CHEST=2, HEAD=3), and 1 offhand slot.
 * <p>
 * Maintains a lazy O(1) bitmask slot/item-id lookup index ({@link SlotLookupIndex}) invalidated on
 * any slot mutation ({@link #setItem}, {@link #addItem}, {@link #removeItem}, container listeners,
 * etc.) to eliminate repeated full-inventory linear scans without any item-loss or duplication
 * risk. Also provides enchantment-aware modded tool/weapon/armor equip scoring and an O(N)
 * conservation-safe stack compacting helper ({@link #compactStacks()}).
 * <p>
 * All pure matching/scoring/indexing/compacting helpers are exposed as static APIs that do not
 * require Minecraft registry bootstrap, allowing thorough unit testing.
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
    private static final double BASE_ATTACK_SPEED = 4.0;

    private final Object lock = new Object();
    private final SimpleContainer main;
    private final SimpleContainer armor;
    private final SimpleContainer offhand;
    private volatile int selectedHotbar;

    // Lazy O(1) lookup indices invalidated on any slot mutation via monotonic epoch counters.
    private final AtomicLong mainMutationEpoch = new AtomicLong(1L);
    private final AtomicLong armorMutationEpoch = new AtomicLong(1L);
    private final AtomicLong offhandMutationEpoch = new AtomicLong(1L);

    private long indexedMainEpoch = 0L;
    private long indexedArmorEpoch = 0L;
    private long indexedOffhandEpoch = 0L;

    private final SlotLookupIndex mainIndex = new SlotLookupIndex();
    private final IdentityHashMap<Item, Long> mainItemMasks = new IdentityHashMap<>(32);

    private int armorNonEmptyMask = 0;
    private final String[] armorIds = new String[ARMOR_SIZE];
    private final String[] armorNames = new String[ARMOR_SIZE];

    private boolean offhandNonEmpty = false;
    private @Nullable Item offhandItem = null;
    private String offhandId = "";
    private String offhandName = "";

    public CompanionInventory() {
        this.main = new TrackingContainer(MAIN_SIZE, this::invalidateMainIndex);
        this.armor = new TrackingContainer(ARMOR_SIZE, this::invalidateArmorIndex);
        this.offhand = new TrackingContainer(OFFHAND_SIZE, this::invalidateOffhandIndex);
        this.selectedHotbar = 0;
        Arrays.fill(this.armorIds, "");
        Arrays.fill(this.armorNames, "");
    }

    /**
     * {@link SimpleContainer} subclass that automatically invalidates the corresponding O(1)
     * lookup index if any caller mutates the container directly (including {@code removeItemNoUpdate}).
     */
    private static final class TrackingContainer extends SimpleContainer {
        private final Runnable onMutate;

        private TrackingContainer(int size, Runnable onMutate) {
            super(size);
            this.onMutate = onMutate;
        }

        @Override
        public void setChanged() {
            super.setChanged();
            if (onMutate != null) {
                onMutate.run();
            }
        }

        @Override
        public ItemStack removeItemNoUpdate(int slot) {
            ItemStack removed = super.removeItemNoUpdate(slot);
            if (!removed.isEmpty() && onMutate != null) {
                onMutate.run();
            }
            return removed;
        }
    }

    private void invalidateMainIndex() {
        mainMutationEpoch.incrementAndGet();
    }

    private void invalidateArmorIndex() {
        armorMutationEpoch.incrementAndGet();
    }

    private void invalidateOffhandIndex() {
        offhandMutationEpoch.incrementAndGet();
    }

    private void invalidateAllIndices() {
        mainMutationEpoch.incrementAndGet();
        armorMutationEpoch.incrementAndGet();
        offhandMutationEpoch.incrementAndGet();
    }

    /**
     * Monotonic mutation epoch for main slots; increments whenever any main slot mutates.
     */
    public long getMainMutationEpoch() {
        return mainMutationEpoch.get();
    }

    private void ensureMainIndexLocked() {
        long epoch = mainMutationEpoch.get();
        if (indexedMainEpoch == epoch && !mainIndex.isDirty()) {
            return;
        }
        rebuildMainIndexLocked();
        indexedMainEpoch = epoch;
    }

    private void rebuildMainIndexLocked() {
        mainItemMasks.clear();
        mainIndex.beginRebuild();
        for (int i = 0; i < MAIN_SIZE; i++) {
            ItemStack stack = main.getItem(i);
            if (stack.isEmpty()) {
                continue;
            }
            Item item = stack.getItem();
            long bit = 1L << i;
            Long prev = mainItemMasks.get(item);
            mainItemMasks.put(item, prev == null ? bit : (prev | bit));

            String id = itemIdOf(stack);
            String name = safeHoverName(stack);
            FoodProperties food = stack.get(DataComponents.FOOD);
            double foodScore = (food != null && food.nutrition() > 0)
                    ? computeFoodScore(food.nutrition(), food.saturation())
                    : 0.0;

            int equipArmorIdx = -1;
            Equippable eq = stack.get(DataComponents.EQUIPPABLE);
            if (eq != null) {
                int idx = armorIndexForSlot(eq.slot());
                if (idx >= 0 && !hasBindingCurse(stack)) {
                    equipArmorIdx = idx;
                }
            }
            mainIndex.indexSlot(i, id, name, foodScore, equipArmorIdx);
        }
        mainIndex.finishRebuild();
    }

    private void ensureArmorIndexLocked() {
        long epoch = armorMutationEpoch.get();
        if (indexedArmorEpoch == epoch) {
            return;
        }
        int mask = 0;
        for (int i = 0; i < ARMOR_SIZE; i++) {
            ItemStack stack = armor.getItem(i);
            if (stack.isEmpty()) {
                armorIds[i] = "";
                armorNames[i] = "";
            } else {
                mask |= (1 << i);
                armorIds[i] = itemIdOf(stack).toLowerCase(Locale.ROOT);
                armorNames[i] = safeHoverName(stack).toLowerCase(Locale.ROOT);
            }
        }
        armorNonEmptyMask = mask;
        indexedArmorEpoch = epoch;
    }

    private void ensureOffhandIndexLocked() {
        long epoch = offhandMutationEpoch.get();
        if (indexedOffhandEpoch == epoch) {
            return;
        }
        ItemStack stack = offhand.getItem(0);
        if (stack.isEmpty()) {
            offhandNonEmpty = false;
            offhandItem = null;
            offhandId = "";
            offhandName = "";
        } else {
            offhandNonEmpty = true;
            offhandItem = stack.getItem();
            offhandId = itemIdOf(stack).toLowerCase(Locale.ROOT);
            offhandName = safeHoverName(stack).toLowerCase(Locale.ROOT);
        }
        indexedOffhandEpoch = epoch;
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
            invalidateMainIndex();
        }
    }

    /**
     * Adds as much of {@code stack} as fits into the 36 main slots (stacking first, then empty
     * slots) using the O(1) item/empty-slot bitmask index. Returns any leftover remainder (or
     * {@link ItemStack#EMPTY} if completely inserted).
     */
    public ItemStack addItem(ItemStack stack) {
        synchronized (lock) {
            if (stack == null || stack.isEmpty()) {
                return ItemStack.EMPTY;
            }
            ensureMainIndexLocked();
            ItemStack remaining = stack.copy();
            int containerMax = main.getMaxStackSize();
            boolean mutated = false;

            // First pass: merge ONLY into existing slots holding the same Item.
            long sameMask = mainItemMasks.getOrDefault(remaining.getItem(), 0L);
            while (sameMask != 0L && !remaining.isEmpty()) {
                int i = Long.numberOfTrailingZeros(sameMask);
                sameMask &= sameMask - 1L;
                ItemStack existing = main.getItem(i);
                if (!existing.isEmpty() && ItemStack.isSameItemSameComponents(existing, remaining)) {
                    int max = Math.min(existing.getMaxStackSize(), containerMax);
                    int space = max - existing.getCount();
                    if (space > 0) {
                        int moved = Math.min(space, remaining.getCount());
                        existing.grow(moved);
                        remaining.shrink(moved);
                        main.setItem(i, existing);
                        mutated = true;
                    }
                }
            }

            // Second pass: place ONLY into empty slots via O(1) empty-slot bitmask.
            if (!remaining.isEmpty()) {
                long emptyMask = SlotLookupIndex.ALL_SLOTS_MASK & ~mainIndex.nonEmptyMask();
                int max = Math.min(remaining.getMaxStackSize(), containerMax);
                if (max > 0) {
                    while (emptyMask != 0L && !remaining.isEmpty()) {
                        int i = Long.numberOfTrailingZeros(emptyMask);
                        emptyMask &= emptyMask - 1L;
                        if (!main.getItem(i).isEmpty()) {
                            continue;
                        }
                        int moved = Math.min(max, remaining.getCount());
                        main.setItem(i, remaining.copyWithCount(moved));
                        remaining.shrink(moved);
                        mutated = true;
                    }
                }
            }

            if (mutated) {
                invalidateMainIndex();
            }
            return remaining.isEmpty() ? ItemStack.EMPTY : remaining;
        }
    }

    public boolean canAddItem(ItemStack stack) {
        synchronized (lock) {
            if (stack == null || stack.isEmpty()) {
                return true;
            }
            ensureMainIndexLocked();
            int needed = stack.getCount();
            int containerMax = main.getMaxStackSize();
            int maxPerEmpty = Math.min(stack.getMaxStackSize(), containerMax);
            if (maxPerEmpty <= 0) {
                return false;
            }
            int emptyCount = MAIN_SIZE - Long.bitCount(mainIndex.nonEmptyMask());
            if (emptyCount > 0 && (long) emptyCount * maxPerEmpty >= needed) {
                return true;
            }
            needed -= emptyCount * maxPerEmpty;

            long sameMask = mainItemMasks.getOrDefault(stack.getItem(), 0L);
            while (sameMask != 0L && needed > 0) {
                int i = Long.numberOfTrailingZeros(sameMask);
                sameMask &= sameMask - 1L;
                ItemStack existing = main.getItem(i);
                if (!existing.isEmpty() && ItemStack.isSameItemSameComponents(existing, stack)) {
                    int max = Math.min(existing.getMaxStackSize(), containerMax);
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
            ItemStack removed = main.removeItem(slot, count);
            if (!removed.isEmpty()) {
                invalidateMainIndex();
            }
            return removed;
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
        String norm = normalizeExactItemId(exactItemId);
        synchronized (lock) {
            ensureMainIndexLocked();
            long mask = mainIndex.getExactIdMask(norm);
            if (mask == 0L) {
                return 0;
            }
            int remaining = maxCount;
            int removed = 0;
            while (mask != 0L && remaining > 0) {
                int i = Long.numberOfTrailingZeros(mask);
                mask &= mask - 1L;
                ItemStack stack = main.getItem(i);
                if (!stack.isEmpty() && itemIdOf(stack).equalsIgnoreCase(norm)) {
                    int take = Math.min(remaining, stack.getCount());
                    ItemStack taken = main.removeItem(i, take);
                    removed += taken.getCount();
                    remaining -= taken.getCount();
                }
            }
            if (removed > 0) {
                invalidateMainIndex();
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
        String q = normalizeQuery(query);
        if (q.isEmpty()) {
            return 0;
        }
        synchronized (lock) {
            ensureMainIndexLocked();
            long mask = mainIndex.getMatchingMask(q);
            if (mask == 0L) {
                return 0;
            }
            int remaining = maxCount;
            int removed = 0;
            while (mask != 0L && remaining > 0) {
                int i = Long.numberOfTrailingZeros(mask);
                mask &= mask - 1L;
                ItemStack stack = main.getItem(i);
                if (!stack.isEmpty() && matchesStack(stack, query)) {
                    int take = Math.min(remaining, stack.getCount());
                    ItemStack taken = main.removeItem(i, take);
                    removed += taken.getCount();
                    remaining -= taken.getCount();
                }
            }
            if (removed > 0) {
                invalidateMainIndex();
            }
            return removed;
        }
    }

    /**
     * O(1) lookup of the first main-inventory slot (0..35) whose exact normalized registry ID
     * matches {@code exactItemId}, or {@code -1} if absent.
     */
    public int findExactItem(String exactItemId) {
        String norm = normalizeExactItemId(exactItemId);
        if (norm.isEmpty()) {
            return -1;
        }
        synchronized (lock) {
            ensureMainIndexLocked();
            long mask = mainIndex.getExactIdMask(norm);
            while (mask != 0L) {
                int i = Long.numberOfTrailingZeros(mask);
                mask &= mask - 1L;
                if (!main.getItem(i).isEmpty()) {
                    return i;
                }
            }
            return -1;
        }
    }

    /**
     * O(1) lookup of the first main-inventory slot (0..35) holding {@code item}, or {@code -1}.
     */
    public int findExactItem(@Nullable Item item) {
        if (item == null || item == Items.AIR) {
            return -1;
        }
        synchronized (lock) {
            ensureMainIndexLocked();
            long mask = mainItemMasks.getOrDefault(item, 0L);
            while (mask != 0L) {
                int i = Long.numberOfTrailingZeros(mask);
                mask &= mask - 1L;
                if (!main.getItem(i).isEmpty()) {
                    return i;
                }
            }
            return -1;
        }
    }

    /**
     * O(1) bitmask of main-inventory slots (0..35) currently holding {@code exactItemId}.
     */
    public long getMainSlotMaskForItemId(String exactItemId) {
        String norm = normalizeExactItemId(exactItemId);
        if (norm.isEmpty()) {
            return 0L;
        }
        synchronized (lock) {
            ensureMainIndexLocked();
            return mainIndex.getExactIdMask(norm);
        }
    }

    /**
     * O(1) count of all items in main inventory + offhand matching {@code item}.
     */
    public int countExactItem(@Nullable Item item) {
        if (item == null || item == Items.AIR) {
            return 0;
        }
        synchronized (lock) {
            ensureMainIndexLocked();
            ensureOffhandIndexLocked();
            int total = 0;
            long mask = mainItemMasks.getOrDefault(item, 0L);
            while (mask != 0L) {
                int i = Long.numberOfTrailingZeros(mask);
                mask &= mask - 1L;
                ItemStack stack = main.getItem(i);
                if (!stack.isEmpty() && stack.is(item)) {
                    total += stack.getCount();
                }
            }
            if (offhandNonEmpty && offhandItem == item) {
                ItemStack off = offhand.getItem(0);
                if (!off.isEmpty() && off.is(item)) {
                    total += off.getCount();
                }
            }
            return total;
        }
    }

    /**
     * O(1) count of all items in main inventory + offhand whose exact normalized registry ID
     * equals {@code exactItemId}.
     */
    public int countExactItem(String exactItemId) {
        return countExactItem(exactItemId, false);
    }

    /**
     * O(1) count of all items in main inventory + offhand (and optionally armor) whose exact
     * normalized registry ID equals {@code exactItemId}.
     */
    public int countExactItem(String exactItemId, boolean includeArmor) {
        String norm = normalizeExactItemId(exactItemId);
        if (norm.isEmpty()) {
            return 0;
        }
        synchronized (lock) {
            ensureMainIndexLocked();
            ensureOffhandIndexLocked();
            int total = 0;
            long mask = mainIndex.getExactIdMask(norm);
            while (mask != 0L) {
                int i = Long.numberOfTrailingZeros(mask);
                mask &= mask - 1L;
                ItemStack stack = main.getItem(i);
                if (!stack.isEmpty()) {
                    total += stack.getCount();
                }
            }
            if (offhandNonEmpty && offhandId.equals(norm)) {
                ItemStack off = offhand.getItem(0);
                if (!off.isEmpty()) {
                    total += off.getCount();
                }
            }
            if (includeArmor) {
                ensureArmorIndexLocked();
                int armMask = armorNonEmptyMask;
                while (armMask != 0) {
                    int i = Integer.numberOfTrailingZeros(armMask);
                    armMask &= armMask - 1;
                    if (armorIds[i].equals(norm)) {
                        ItemStack arm = armor.getItem(i);
                        if (!arm.isEmpty()) {
                            total += arm.getCount();
                        }
                    }
                }
            }
            return total;
        }
    }

    /**
     * Finds the first main-inventory slot (0..35) whose item matches {@code query}.
     */
    public int findItem(String query) {
        String q = normalizeQuery(query);
        if (q.isEmpty()) {
            return -1;
        }
        synchronized (lock) {
            ensureMainIndexLocked();
            long mask = mainIndex.getMatchingMask(q);
            while (mask != 0L) {
                int i = Long.numberOfTrailingZeros(mask);
                mask &= mask - 1L;
                if (!main.getItem(i).isEmpty()) {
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
        String q = normalizeQuery(query);
        if (q.isEmpty()) {
            return 0;
        }
        synchronized (lock) {
            ensureMainIndexLocked();
            ensureOffhandIndexLocked();
            int total = 0;
            long mask = mainIndex.getMatchingMask(q);
            while (mask != 0L) {
                int i = Long.numberOfTrailingZeros(mask);
                mask &= mask - 1L;
                ItemStack stack = main.getItem(i);
                if (!stack.isEmpty()) {
                    total += stack.getCount();
                }
            }
            if (offhandNonEmpty && matchesNormalizedFields(offhandId, offhandName, q)) {
                ItemStack off = offhand.getItem(0);
                if (!off.isEmpty()) {
                    total += off.getCount();
                }
            }
            if (includeArmor) {
                ensureArmorIndexLocked();
                int armMask = armorNonEmptyMask;
                while (armMask != 0) {
                    int i = Integer.numberOfTrailingZeros(armMask);
                    armMask &= armMask - 1;
                    if (matchesNormalizedFields(armorIds[i], armorNames[i], q)) {
                        ItemStack arm = armor.getItem(i);
                        if (!arm.isEmpty()) {
                            total += arm.getCount();
                        }
                    }
                }
            }
            return total;
        }
    }

    /**
     * Immutable outcome summary from {@link #compactStacksDetailed()} / {@link #compactSlotArrays}.
     */
    public record CompactResult(int mergesPerformed, int slotsFreed, int itemsMoved) {
        public static final CompactResult NO_OP = new CompactResult(0, 0, 0);
    }

    /**
     * Fast O(N) conservation-safe stack compactor across the 36 main slots.
     * <p>
     * Uses the O(1) {@code Item -> slotMask} index to skip all singleton and unstackable items in
     * O(1) and merges only partial stacks with identical item &amp; data components
     * ({@link ItemStack#isSameItemSameComponents}). Prioritizes {@code selectedHotbar} as a target
     * so the companion's held stack is topped up rather than drained. Guarantees exact per-item
     * count conservation with zero item loss and zero duplication (even if two slots alias the
     * same {@link ItemStack} reference).
     *
     * @return number of inventory slots freed.
     */
    public int compactStacks() {
        return compactStacksDetailed().slotsFreed();
    }

    /**
     * Detailed variant of {@link #compactStacks()} returning merges performed, slots freed, and
     * total items shifted.
     */
    public CompactResult compactStacksDetailed() {
        synchronized (lock) {
            ensureMainIndexLocked();
            if (Long.bitCount(mainIndex.nonEmptyMask()) < 2) {
                return CompactResult.NO_OP;
            }
            int containerMax = main.getMaxStackSize();
            int merges = 0;
            int freed = 0;
            int movedTotal = 0;
            int[] candidates = new int[MAIN_SIZE];
            int preferred = selectedHotbar;

            for (Long maskObj : mainItemMasks.values()) {
                long mask = maskObj;
                // O(1) skip: fewer than 2 slots hold this Item.
                if ((mask & (mask - 1L)) == 0L) {
                    continue;
                }
                int count = 0;
                // Put selectedHotbar first if present so held stack is topped up rather than emptied.
                long prefBit = 1L << preferred;
                if ((mask & prefBit) != 0L) {
                    ItemStack st = main.getItem(preferred);
                    if (!st.isEmpty()) {
                        int max = Math.min(st.getMaxStackSize(), containerMax);
                        if (max > 1 && st.getCount() < max) {
                            candidates[count++] = preferred;
                        }
                    }
                    mask &= ~prefBit;
                }
                while (mask != 0L) {
                    int slot = Long.numberOfTrailingZeros(mask);
                    mask &= mask - 1L;
                    ItemStack st = main.getItem(slot);
                    if (st.isEmpty()) {
                        continue;
                    }
                    int max = Math.min(st.getMaxStackSize(), containerMax);
                    if (max <= 1) {
                        continue;
                    }
                    if (st.getCount() < max) {
                        candidates[count++] = slot;
                    }
                }
                if (count < 2) {
                    continue;
                }

                for (int a = 0; a < count; a++) {
                    int targetSlot = candidates[a];
                    ItemStack target = main.getItem(targetSlot);
                    if (target.isEmpty()) {
                        continue;
                    }
                    int targetMax = Math.min(target.getMaxStackSize(), containerMax);
                    int space = targetMax - target.getCount();
                    if (space <= 0) {
                        continue;
                    }
                    for (int b = a + 1; b < count && space > 0; b++) {
                        int sourceSlot = candidates[b];
                        ItemStack source = main.getItem(sourceSlot);
                        if (source.isEmpty()) {
                            continue;
                        }
                        if (!ItemStack.isSameItemSameComponents(target, source)) {
                            continue;
                        }
                        int move = Math.min(space, source.getCount());
                        if (move <= 0) {
                            continue;
                        }
                        // Guard against pathological reference aliasing between two slots.
                        if (target == source) {
                            int newTargetCount = target.getCount() + move;
                            int newSourceCount = source.getCount() - move;
                            target = target.copyWithCount(newTargetCount);
                            source = newSourceCount <= 0 ? ItemStack.EMPTY : source.copyWithCount(newSourceCount);
                        } else {
                            target.grow(move);
                            source.shrink(move);
                        }
                        main.setItem(targetSlot, target);
                        if (source.isEmpty()) {
                            main.setItem(sourceSlot, ItemStack.EMPTY);
                            freed++;
                        } else {
                            main.setItem(sourceSlot, source);
                        }
                        space -= move;
                        merges++;
                        movedTotal += move;
                    }
                }
            }

            if (movedTotal > 0) {
                invalidateMainIndex();
                return new CompactResult(merges, freed, movedTotal);
            }
            return CompactResult.NO_OP;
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
            invalidateMainIndex();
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
            invalidateOffhandIndex();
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
            invalidateArmorIndex();
        }
    }

    /**
     * Atomically mirrors this companion inventory into {@code player}'s inventory and equipment
     * slots, copying only slots whose item, count, or data components actually differ (never
     * aliasing {@link ItemStack} references between companion and player).
     *
     * @return number of slots updated on {@code player}.
     */
    int syncToPlayerInventory(Player player) {
        if (player == null) {
            return 0;
        }
        Inventory playerInv = player.getInventory();
        var playerMain = playerInv.getNonEquipmentItems();
        int mainCount = Math.min(MAIN_SIZE, playerMain.size());
        int updated = 0;
        synchronized (lock) {
            for (int i = 0; i < mainCount; i++) {
                ItemStack src = main.getItem(i);
                ItemStack dst = playerMain.get(i);
                if (src.isEmpty()) {
                    if (!dst.isEmpty()) {
                        playerMain.set(i, ItemStack.EMPTY);
                        updated++;
                    }
                } else if (src == dst || !isExactStackMatch(src, dst)) {
                    playerMain.set(i, src.copy());
                    updated++;
                }
            }
            if (playerInv.getSelectedSlot() != selectedHotbar) {
                playerInv.setSelectedSlot(selectedHotbar);
            }
            updated += syncEquipmentToPlayer(player, EquipmentSlot.OFFHAND, offhand.getItem(0));
            for (int i = 0; i < ARMOR_SLOTS.length; i++) {
                updated += syncEquipmentToPlayer(player, ARMOR_SLOTS[i], armor.getItem(i));
            }
        }
        return updated;
    }

    /**
     * Atomically mirrors any inventory or equipment mutations from {@code player} back into this
     * companion inventory, copying only changed slots so no-op interactions keep the O(1) lookup
     * index warm and avoid redundant {@link ItemStack#copy()} allocations.
     *
     * @return number of companion slots updated.
     */
    int syncFromPlayerInventory(Player player) {
        if (player == null) {
            return 0;
        }
        Inventory playerInv = player.getInventory();
        var playerMain = playerInv.getNonEquipmentItems();
        int mainCount = Math.min(MAIN_SIZE, playerMain.size());
        int updated = 0;
        boolean mainChanged = false;
        boolean armorChanged = false;
        boolean offhandChanged = false;
        synchronized (lock) {
            for (int i = 0; i < mainCount; i++) {
                ItemStack src = playerMain.get(i);
                ItemStack dst = main.getItem(i);
                if (src.isEmpty()) {
                    if (!dst.isEmpty()) {
                        main.setItem(i, ItemStack.EMPTY);
                        mainChanged = true;
                        updated++;
                    }
                } else if (src == dst || !isExactStackMatch(src, dst)) {
                    main.setItem(i, src.copy());
                    mainChanged = true;
                    updated++;
                }
            }
            int normalizedSlot = normalizeHotbarSlot(playerInv.getSelectedSlot());
            if (selectedHotbar != normalizedSlot) {
                selectedHotbar = normalizedSlot;
            }

            ItemStack fpOff = player.getItemBySlot(EquipmentSlot.OFFHAND);
            ItemStack curOff = offhand.getItem(0);
            if (fpOff.isEmpty()) {
                if (!curOff.isEmpty()) {
                    offhand.setItem(0, ItemStack.EMPTY);
                    offhandChanged = true;
                    updated++;
                }
            } else if (fpOff == curOff || !isExactStackMatch(fpOff, curOff)) {
                offhand.setItem(0, fpOff.copy());
                offhandChanged = true;
                updated++;
            }

            for (int i = 0; i < ARMOR_SLOTS.length; i++) {
                ItemStack fpArm = player.getItemBySlot(ARMOR_SLOTS[i]);
                ItemStack curArm = armor.getItem(i);
                if (fpArm.isEmpty()) {
                    if (!curArm.isEmpty()) {
                        armor.setItem(i, ItemStack.EMPTY);
                        armorChanged = true;
                        updated++;
                    }
                } else if (fpArm == curArm || !isExactStackMatch(fpArm, curArm)) {
                    armor.setItem(i, fpArm.copy());
                    armorChanged = true;
                    updated++;
                }
            }

            if (mainChanged) {
                invalidateMainIndex();
            }
            if (armorChanged) {
                invalidateArmorIndex();
            }
            if (offhandChanged) {
                invalidateOffhandIndex();
            }
        }
        return updated;
    }

    private static int syncEquipmentToPlayer(Player player, EquipmentSlot slot, ItemStack src) {
        ItemStack dst = player.getItemBySlot(slot);
        if (src.isEmpty()) {
            if (!dst.isEmpty()) {
                player.setItemSlot(slot, ItemStack.EMPTY);
                return 1;
            }
            return 0;
        }
        if (src == dst || !isExactStackMatch(src, dst)) {
            player.setItemSlot(slot, src.copy());
            return 1;
        }
        return 0;
    }

    static boolean isExactStackMatch(ItemStack a, ItemStack b) {
        if (a.isEmpty() && b.isEmpty()) {
            return true;
        }
        if (a.isEmpty() || b.isEmpty()) {
            return false;
        }
        return a.getCount() == b.getCount() && ItemStack.isSameItemSameComponents(a, b);
    }

    /**
     * Selects the best mining tool for {@code state} across all non-empty main slots, factoring
     * in correct-for-drops, destroy speed, Efficiency / Fortune / Silk Touch / Unbreaking /
     * Mending and modded enchantments, unbreakable status, modded material tiers, and modded-block
     * tool category hints. If the best tool lives in slots 9..35, it is swapped into the currently
     * selected hotbar slot.
     *
     * @return the active hotbar slot (0..8), or {@code -1} if no tool improves on bare hands.
     */
    public int selectBestToolFor(BlockState state) {
        if (state == null) {
            return -1;
        }
        Identifier blockKey = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        String blockId = blockKey != null ? blockKey.toString() : "";
        String toolHint = classifyBlockToolHint(blockId);
        synchronized (lock) {
            ensureMainIndexLocked();
            long mask = mainIndex.nonEmptyMask();
            if (mask == 0L) {
                return -1;
            }
            int bestIdx = -1;
            double bestScore = 0.0;
            while (mask != 0L) {
                int i = Long.numberOfTrailingZeros(mask);
                mask &= mask - 1L;
                ItemStack stack = main.getItem(i);
                if (stack.isEmpty()) {
                    continue;
                }
                double score = computeStackToolScore(stack, state, blockId, toolHint, mainIndex.slotId(i));
                if (Double.isFinite(score) && score > bestScore) {
                    bestScore = score;
                    bestIdx = i;
                }
            }
            if (bestIdx < 0) {
                return -1;
            }
            return bringSlotToHotbar(bestIdx);
        }
    }

    /**
     * Selects the highest-scoring melee weapon across all non-empty main slots, factoring in
     * attack damage, attack speed, Sharpness / Smite / Fire Aspect / Breach / Density / modded
     * weapon enchantments, shield-breaking utility, and durability (swapping into hotbar if
     * needed).
     *
     * @return the active hotbar slot (0..8), or {@code -1} if no weapon is present.
     */
    public int selectBestWeapon() {
        synchronized (lock) {
            ensureMainIndexLocked();
            long mask = mainIndex.nonEmptyMask();
            if (mask == 0L) {
                return -1;
            }
            int bestIdx = -1;
            double bestScore = 0.0;
            while (mask != 0L) {
                int i = Long.numberOfTrailingZeros(mask);
                mask &= mask - 1L;
                ItemStack stack = main.getItem(i);
                if (stack.isEmpty()) {
                    continue;
                }
                double score = computeStackWeaponScore(stack, mainIndex.slotId(i));
                if (Double.isFinite(score) && score > bestScore) {
                    bestScore = score;
                    bestIdx = i;
                }
            }
            if (bestIdx < 0) {
                return -1;
            }
            return bringSlotToHotbar(bestIdx);
        }
    }

    /**
     * Scans equippable armor candidates in main inventory (via O(1) per-slot bitmask) and equips
     * strictly better armor into HEAD/CHEST/LEGS/FEET. Evaluates armor, toughness, knockback
     * resistance, max-health bonuses, Protection / Feather Falling / Thorns / Unbreaking / Mending
     * and modded enchantments, unbreakable status, and modded powered-armor fallbacks while never
     * auto-equipping Curse of Binding pieces. Replaced pieces are swapped back into the main
     * inventory slot with zero item loss.
     *
     * @return number of armor slots upgraded.
     */
    public int autoEquipBestArmor() {
        synchronized (lock) {
            ensureMainIndexLocked();
            int upgraded = 0;
            long occupiedMask = mainIndex.nonEmptyMask();
            for (int armorIdx = 0; armorIdx < ARMOR_SLOTS.length; armorIdx++) {
                long candMask = mainIndex.equippableArmorMask(armorIdx);
                if (candMask == 0L) {
                    continue;
                }
                EquipmentSlot slot = ARMOR_SLOTS[armorIdx];
                ItemStack current = armor.getItem(armorIdx);
                if (!current.isEmpty() && hasBindingCurse(current)) {
                    continue;
                }
                double currentScore = current.isEmpty() ? 0.0 : computeStackArmorScore(current, slot);
                int bestMainSlot = -1;
                double bestScore = currentScore;

                while (candMask != 0L) {
                    int i = Long.numberOfTrailingZeros(candMask);
                    candMask &= candMask - 1L;
                    ItemStack candidate = main.getItem(i);
                    if (candidate.isEmpty() || hasBindingCurse(candidate)) {
                        continue;
                    }
                    Equippable equippable = candidate.get(DataComponents.EQUIPPABLE);
                    if (equippable == null || equippable.slot() != slot) {
                        continue;
                    }
                    double score = computeStackArmorScore(candidate, slot);
                    if (Double.isFinite(score) && score > bestScore + 1.0e-6) {
                        bestScore = score;
                        bestMainSlot = i;
                    }
                }

                if (bestMainSlot >= 0) {
                    ItemStack replacement = main.getItem(bestMainSlot);
                    if (replacement.getCount() <= 1) {
                        main.setItem(bestMainSlot, current);
                        armor.setItem(armorIdx, replacement);
                        upgraded++;
                    } else if (current.isEmpty()) {
                        ItemStack single = replacement.split(1);
                        main.setItem(bestMainSlot, replacement);
                        armor.setItem(armorIdx, single);
                        upgraded++;
                    } else {
                        // Stackable modded armor piece while current slot is occupied: only swap
                        // if we can preserve current in an empty main slot without losing any item.
                        long emptyMask = SlotLookupIndex.ALL_SLOTS_MASK & ~occupiedMask;
                        while (emptyMask != 0L) {
                            int emptySlot = Long.numberOfTrailingZeros(emptyMask);
                            emptyMask &= emptyMask - 1L;
                            if (main.getItem(emptySlot).isEmpty()) {
                                ItemStack single = replacement.split(1);
                                main.setItem(bestMainSlot, replacement);
                                main.setItem(emptySlot, current);
                                armor.setItem(armorIdx, single);
                                occupiedMask |= (1L << emptySlot);
                                upgraded++;
                                break;
                            }
                        }
                    }
                }
            }
            if (upgraded > 0) {
                invalidateMainIndex();
                invalidateArmorIndex();
            }
            return upgraded;
        }
    }

    /**
     * O(1) lookup of the best edible food slot in main inventory (0..35), or {@code -1} if none
     * exists.
     */
    public int findFoodSlot() {
        synchronized (lock) {
            ensureMainIndexLocked();
            int cached = mainIndex.bestFoodSlot();
            if (cached >= 0) {
                ItemStack st = main.getItem(cached);
                if (!st.isEmpty()) {
                    FoodProperties food = st.get(DataComponents.FOOD);
                    if (food != null && food.nutrition() > 0) {
                        return cached;
                    }
                }
            } else if (mainIndex.foodMask() == 0L) {
                return -1;
            }
            return scanBestFoodSlotLocked();
        }
    }

    private int scanBestFoodSlotLocked() {
        int bestIdx = -1;
        double bestScore = 0.0;
        for (int i = 0; i < MAIN_SIZE; i++) {
            ItemStack stack = main.getItem(i);
            if (stack.isEmpty()) {
                continue;
            }
            FoodProperties food = stack.get(DataComponents.FOOD);
            if (food == null || food.nutrition() <= 0) {
                continue;
            }
            double score = computeFoodScore(food.nutrition(), food.saturation());
            if (Double.isFinite(score) && score > bestScore) {
                bestScore = score;
                bestIdx = i;
            }
        }
        return bestIdx;
    }

    public boolean isEmpty() {
        synchronized (lock) {
            ensureMainIndexLocked();
            ensureArmorIndexLocked();
            ensureOffhandIndexLocked();
            return mainIndex.nonEmptyMask() == 0L && armorNonEmptyMask == 0 && !offhandNonEmpty;
        }
    }

    public int usedSlotCount() {
        synchronized (lock) {
            ensureMainIndexLocked();
            return mainIndex.usedSlotCount();
        }
    }

    /**
     * Counts all non-empty slots across main (36), armor (4), and offhand (1) in O(1).
     */
    public int totalNonEmptySlotCount() {
        synchronized (lock) {
            ensureMainIndexLocked();
            ensureArmorIndexLocked();
            ensureOffhandIndexLocked();
            return mainIndex.usedSlotCount()
                    + Integer.bitCount(armorNonEmptyMask)
                    + (offhandNonEmpty ? 1 : 0);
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
                invalidateAllIndices();
                return;
            }
            selectedHotbar = normalizeHotbarSlot(snapshot.selectedHotbar());
            restoreContainer(snapshot.main(), main);
            restoreContainer(snapshot.armor(), armor);
            restoreContainer(snapshot.offhand(), offhand);
            invalidateAllIndices();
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
            invalidateAllIndices();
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
            invalidateAllIndices();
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
            invalidateAllIndices();
        }
    }

    public JsonObject toJson() {
        synchronized (lock) {
            ensureMainIndexLocked();
            JsonObject obj = new JsonObject();
            obj.addProperty("selectedHotbar", selectedHotbar);
            obj.addProperty("usedSlots", mainIndex.usedSlotCount());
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
            long mask = mainIndex.nonEmptyMask();
            while (mask != 0L) {
                int i = Long.numberOfTrailingZeros(mask);
                mask &= mask - 1L;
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
            ensureMainIndexLocked();
            ensureOffhandIndexLocked();
            JsonObject obj = new JsonObject();
            obj.addProperty("selectedHotbar", selectedHotbar);
            obj.addProperty("usedSlots", mainIndex.usedSlotCount());
            obj.addProperty("capacity", MAIN_SIZE);
            ItemStack mainHand = main.getItem(selectedHotbar);
            obj.addProperty("mainHandId", mainHand.isEmpty() ? "" : mainIndex.slotId(selectedHotbar));
            obj.addProperty("mainHandCount", mainHand.getCount());
            obj.addProperty("offHandId", offhandNonEmpty ? offhandId : "");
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
        invalidateMainIndex();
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

    // ---- Live ItemStack scoring helpers (enchantment + modded attribute aware) ----

    private static double computeStackToolScore(
            ItemStack stack,
            BlockState state,
            String blockId,
            String toolHint,
            String cachedItemId
    ) {
        Tool tool = stack.get(DataComponents.TOOL);
        float destroySpeed = stack.getDestroySpeed(state);
        boolean correct = stack.isCorrectToolForDrops(state);
        String itemId = (cachedItemId != null && !cachedItemId.isEmpty()) ? cachedItemId : itemIdOf(stack);
        boolean hintMatch = !toolHint.isEmpty() && matchesToolHint(itemId, toolHint);
        if (tool == null && destroySpeed <= 1.0F && !correct && !hintMatch) {
            return 0.0;
        }
        boolean unbreakable = stack.has(DataComponents.UNBREAKABLE);
        double durability = unbreakable ? 1.0 : durabilityRatio(stack);
        boolean effective = correct || destroySpeed > 1.0F || hintMatch;
        double enchBonus = computeStackToolEnchantmentBonus(stack, blockId, correct || (hintMatch && destroySpeed <= 1.0F));
        double tierBonus = estimateModdedToolTierBonus(itemId) + (unbreakable ? 4.0 : 0.0);

        if (correct || destroySpeed > 1.0F) {
            return computeToolScore(correct, destroySpeed, durability, enchBonus, tierBonus);
        }
        if (hintMatch && effective) {
            // Modded block without vanilla mineable tag: prefer matching tool tier, enchantments, speed, durability.
            float baseSpeed = tool != null ? Math.max(2.0F, tool.defaultMiningSpeed()) : 2.0F;
            return 25.0 + baseSpeed * 5.0 + durability + enchBonus + tierBonus;
        }
        return 0.0;
    }

    private static double computeStackWeaponScore(ItemStack stack, String cachedItemId) {
        String itemId = (cachedItemId != null && !cachedItemId.isEmpty()) ? cachedItemId : itemIdOf(stack);
        double dmg = extractAttributeContribution(stack, EquipmentSlot.MAINHAND, Attributes.ATTACK_DAMAGE, 1.0);
        Weapon weapon = stack.get(DataComponents.WEAPON);
        boolean hasWeaponComponent = weapon != null
                || stack.has(DataComponents.PIERCING_WEAPON)
                || stack.has(DataComponents.KINETIC_WEAPON);
        if (dmg <= 0.0 && !hasWeaponComponent) {
            return 0.0;
        }
        double speedMod = extractAttributeContribution(stack, EquipmentSlot.MAINHAND, Attributes.ATTACK_SPEED, 0.0);
        double attackSpeed = Math.max(0.4, Math.min(4.0, BASE_ATTACK_SPEED + speedMod));
        double shieldBreakBonus = weapon != null ? 0.5 + weapon.disableBlockingForSeconds() * 0.1 : 0.0;
        double enchBonus = computeStackWeaponEnchantmentBonus(stack);
        boolean unbreakable = stack.has(DataComponents.UNBREAKABLE);
        double durability = unbreakable ? 1.0 : durabilityRatio(stack);
        if (unbreakable) {
            enchBonus += 0.35;
        }
        boolean dedicated = isDedicatedWeaponId(itemId) || (hasWeaponComponent && !isMiningUtilityId(itemId));
        return computeWeaponScore(dmg + shieldBreakBonus, durability, enchBonus, attackSpeed, dedicated);
    }

    private static double computeStackArmorScore(ItemStack stack, EquipmentSlot slot) {
        if (hasBindingCurse(stack)) {
            return 0.0;
        }
        double armorVal = extractAttributeContribution(stack, slot, Attributes.ARMOR, 0.0);
        double toughness = extractAttributeContribution(stack, slot, Attributes.ARMOR_TOUGHNESS, 0.0);
        double knockbackRes = extractAttributeContribution(stack, slot, Attributes.KNOCKBACK_RESISTANCE, 0.0);
        double maxHealth = extractAttributeContribution(stack, slot, Attributes.MAX_HEALTH, 0.0);
        double enchBonus = computeStackArmorEnchantmentBonus(stack, slot);
        boolean unbreakable = stack.has(DataComponents.UNBREAKABLE);
        double durability = unbreakable ? 1.0 : durabilityRatio(stack);
        if (unbreakable && (armorVal > 0.0 || toughness > 0.0 || knockbackRes > 0.0 || maxHealth > 0.0 || enchBonus > 0.0)) {
            enchBonus += 4.0;
        }
        if (armorVal <= 0.0 && toughness <= 0.0 && knockbackRes <= 0.0 && maxHealth <= 0.0) {
            String itemId = itemIdOf(stack);
            double fallback = estimateModdedArmorFallback(itemId, slot);
            if (fallback > 0.0) {
                armorVal = fallback;
            } else if (enchBonus <= 0.0) {
                return 0.0;
            }
        }
        return computeArmorScore(armorVal, toughness, knockbackRes, maxHealth, enchBonus, durability);
    }

    private static boolean hasBindingCurse(ItemStack stack) {
        ItemEnchantments enchs = stack.get(DataComponents.ENCHANTMENTS);
        if (enchs == null || enchs.isEmpty()) {
            return false;
        }
        for (Object2IntMap.Entry<Holder<Enchantment>> entry : enchs.entrySet()) {
            if (entry.getIntValue() <= 0) {
                continue;
            }
            if ("binding_curse".equals(normalizeEnchantmentPath(enchantmentIdOf(entry.getKey())))) {
                return true;
            }
        }
        return false;
    }

    private static double computeStackToolEnchantmentBonus(ItemStack stack, String blockId, boolean effectiveTool) {
        ItemEnchantments enchs = stack.get(DataComponents.ENCHANTMENTS);
        if (enchs == null || enchs.isEmpty()) {
            return 0.0;
        }
        double total = 0.0;
        for (Object2IntMap.Entry<Holder<Enchantment>> entry : enchs.entrySet()) {
            int lvl = entry.getIntValue();
            if (lvl > 0) {
                total += scoreToolEnchantment(enchantmentIdOf(entry.getKey()), lvl, blockId, effectiveTool);
            }
        }
        return total;
    }

    private static double computeStackWeaponEnchantmentBonus(ItemStack stack) {
        ItemEnchantments enchs = stack.get(DataComponents.ENCHANTMENTS);
        if (enchs == null || enchs.isEmpty()) {
            return 0.0;
        }
        double total = 0.0;
        for (Object2IntMap.Entry<Holder<Enchantment>> entry : enchs.entrySet()) {
            int lvl = entry.getIntValue();
            if (lvl > 0) {
                total += scoreWeaponEnchantment(enchantmentIdOf(entry.getKey()), lvl);
            }
        }
        return total;
    }

    private static double computeStackArmorEnchantmentBonus(ItemStack stack, EquipmentSlot slot) {
        ItemEnchantments enchs = stack.get(DataComponents.ENCHANTMENTS);
        if (enchs == null || enchs.isEmpty()) {
            return 0.0;
        }
        double total = 0.0;
        for (Object2IntMap.Entry<Holder<Enchantment>> entry : enchs.entrySet()) {
            int lvl = entry.getIntValue();
            if (lvl > 0) {
                double delta = scoreArmorEnchantment(enchantmentIdOf(entry.getKey()), lvl, slot);
                if (!Double.isFinite(delta)) {
                    return Double.NEGATIVE_INFINITY;
                }
                total += delta;
            }
        }
        return total;
    }

    private static String enchantmentIdOf(Holder<Enchantment> holder) {
        if (holder == null) {
            return "";
        }
        return holder.unwrapKey()
                .map(k -> k.identifier().toString())
                .orElseGet(holder::getRegisteredName);
    }

    /**
     * Computes net attribute contribution for {@code attribute} in {@code slot} using Minecraft's
     * three attribute modifier operations ({@code ADD_VALUE}, {@code ADD_MULTIPLIED_BASE},
     * {@code ADD_MULTIPLIED_TOTAL}).
     */
    private static double extractAttributeContribution(
            ItemStack stack,
            EquipmentSlot slot,
            Holder<Attribute> attribute,
            double fallbackBase
    ) {
        ItemAttributeModifiers mods = stack.get(DataComponents.ATTRIBUTE_MODIFIERS);
        if (mods == null) {
            return 0.0;
        }
        double add = 0.0;
        double multBase = 0.0;
        double multTotal = 1.0;
        boolean matched = false;
        for (ItemAttributeModifiers.Entry entry : mods.modifiers()) {
            if (entry.slot().test(slot) && entry.attribute().equals(attribute)) {
                matched = true;
                AttributeModifier mod = entry.modifier();
                switch (mod.operation()) {
                    case ADD_VALUE -> add += mod.amount();
                    case ADD_MULTIPLIED_BASE -> multBase += mod.amount();
                    case ADD_MULTIPLIED_TOTAL -> multTotal *= (1.0 + mod.amount());
                }
            }
        }
        if (!matched) {
            return 0.0;
        }
        if (multBase == 0.0 && multTotal == 1.0) {
            return add;
        }
        double effectiveBase = add != 0.0 ? add : fallbackBase;
        double scaled = effectiveBase * (1.0 + multBase) * multTotal;
        return add != 0.0 ? scaled : (scaled - fallbackBase);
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
        String name = safeHoverName(stack);
        return matchesQuery(id, name, query);
    }

    private static String safeHoverName(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        try {
            return stack.getHoverName().getString();
        } catch (Throwable ignored) {
            return "";
        }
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
        o.addProperty("name", safeHoverName(stack));
        o.addProperty("count", stack.getCount());
        if (stack.isDamageableItem()) {
            o.addProperty("damage", stack.getDamageValue());
            o.addProperty("maxDamage", stack.getMaxDamage());
        }
        return o;
    }

    private static boolean matchesNormalizedFields(String idLower, String nameLower, String normalizedQuery) {
        return idLower.contains(normalizedQuery) || nameLower.contains(normalizedQuery);
    }

    // ---- Pure-Java O(1) Slot / Item-ID Lookup Index (unit-testable without MC bootstrap) ----

    /**
     * Compact 36-slot bitmask lookup index providing O(1) exact item-ID lookup, O(1) path lookup,
     * O(1) empty/used slot counting, O(1) cached query matching, O(1) best-food lookup, and O(1)
     * per-armor-slot equippable candidate masks. Invalidated immediately on any slot mutation.
     */
    public static final class SlotLookupIndex {
        public static final int CAPACITY = MAIN_SIZE;
        public static final long ALL_SLOTS_MASK = (1L << CAPACITY) - 1L;
        private static final int MAX_QUERY_CACHE_ENTRIES = 128;

        private final String[] slotIds = new String[CAPACITY];
        private final String[] slotPaths = new String[CAPACITY];
        private final String[] slotNames = new String[CAPACITY];
        private final Map<String, Long> exactIdMasks = new HashMap<>(64);
        private final Map<String, Long> exactPathMasks = new HashMap<>(64);
        private final Map<String, Long> queryMaskCache = new HashMap<>(32);
        private final long[] equippableArmorMasks = new long[ARMOR_SIZE];

        private long nonEmptyMask = 0L;
        private long foodMask = 0L;
        private int bestFoodSlot = -1;
        private double bestFoodScore = 0.0;
        private boolean dirty = true;
        private long revision = 0L;
        private long rebuildCount = 0L;

        public SlotLookupIndex() {
            Arrays.fill(slotIds, "");
            Arrays.fill(slotPaths, "");
            Arrays.fill(slotNames, "");
        }

        public void markDirty() {
            dirty = true;
            revision++;
        }

        public boolean isDirty() {
            return dirty;
        }

        public long revision() {
            return revision;
        }

        public long rebuildCount() {
            return rebuildCount;
        }

        public void beginRebuild() {
            Arrays.fill(slotIds, "");
            Arrays.fill(slotPaths, "");
            Arrays.fill(slotNames, "");
            Arrays.fill(equippableArmorMasks, 0L);
            exactIdMasks.clear();
            exactPathMasks.clear();
            queryMaskCache.clear();
            nonEmptyMask = 0L;
            foodMask = 0L;
            bestFoodSlot = -1;
            bestFoodScore = 0.0;
        }

        public void indexSlot(int slot, @Nullable String itemId, @Nullable String displayName) {
            indexSlot(slot, itemId, displayName, 0.0, -1);
        }

        public void indexSlot(
                int slot,
                @Nullable String itemId,
                @Nullable String displayName,
                double foodScore,
                int equippableArmorIdx
        ) {
            if (slot < 0 || slot >= CAPACITY) {
                return;
            }
            String idLower = itemId == null ? "" : itemId.trim().toLowerCase(Locale.ROOT);
            String nameLower = displayName == null ? "" : displayName.toLowerCase(Locale.ROOT);
            int colon = idLower.indexOf(':');
            String path = colon >= 0 ? idLower.substring(colon + 1) : idLower;

            slotIds[slot] = idLower;
            slotPaths[slot] = path;
            slotNames[slot] = nameLower;

            long bit = 1L << slot;
            nonEmptyMask |= bit;

            if (!idLower.isEmpty()) {
                Long prev = exactIdMasks.get(idLower);
                exactIdMasks.put(idLower, prev == null ? bit : (prev | bit));
            }
            if (!path.isEmpty()) {
                Long prevPath = exactPathMasks.get(path);
                exactPathMasks.put(path, prevPath == null ? bit : (prevPath | bit));
            }
            if (Double.isFinite(foodScore) && foodScore > 0.0) {
                foodMask |= bit;
                if (foodScore > bestFoodScore) {
                    bestFoodScore = foodScore;
                    bestFoodSlot = slot;
                }
            }
            if (equippableArmorIdx >= 0 && equippableArmorIdx < ARMOR_SIZE) {
                equippableArmorMasks[equippableArmorIdx] |= bit;
            }
        }

        public void finishRebuild() {
            dirty = false;
            rebuildCount++;
        }

        public long nonEmptyMask() {
            return nonEmptyMask;
        }

        public int usedSlotCount() {
            return Long.bitCount(nonEmptyMask);
        }

        public int emptySlotCount() {
            return CAPACITY - Long.bitCount(nonEmptyMask);
        }

        public int firstEmptySlot() {
            long empty = ALL_SLOTS_MASK & ~nonEmptyMask;
            return empty == 0L ? -1 : Long.numberOfTrailingZeros(empty);
        }

        public long getExactIdMask(String normalizedExactId) {
            if (normalizedExactId == null || normalizedExactId.isEmpty() || nonEmptyMask == 0L) {
                return 0L;
            }
            return exactIdMasks.getOrDefault(normalizedExactId, 0L);
        }

        public int findFirstExactIdSlot(String normalizedExactId) {
            long mask = getExactIdMask(normalizedExactId);
            return mask == 0L ? -1 : Long.numberOfTrailingZeros(mask);
        }

        public long getExactPathMask(String normalizedPath) {
            if (normalizedPath == null || normalizedPath.isEmpty() || nonEmptyMask == 0L) {
                return 0L;
            }
            return exactPathMasks.getOrDefault(normalizedPath, 0L);
        }

        public long getMatchingMask(String normalizedQuery) {
            if (normalizedQuery == null || normalizedQuery.isEmpty() || nonEmptyMask == 0L) {
                return 0L;
            }
            Long cached = queryMaskCache.get(normalizedQuery);
            if (cached != null) {
                return cached;
            }
            long mask = 0L;
            long rem = nonEmptyMask;
            while (rem != 0L) {
                int i = Long.numberOfTrailingZeros(rem);
                rem &= rem - 1L;
                if (matchesNormalizedFields(slotIds[i], slotNames[i], normalizedQuery)) {
                    mask |= (1L << i);
                }
            }
            if (queryMaskCache.size() < MAX_QUERY_CACHE_ENTRIES) {
                queryMaskCache.put(normalizedQuery, mask);
            }
            return mask;
        }

        public int findFirstMatchingSlot(String normalizedQuery) {
            long mask = getMatchingMask(normalizedQuery);
            return mask == 0L ? -1 : Long.numberOfTrailingZeros(mask);
        }

        public long foodMask() {
            return foodMask;
        }

        public int bestFoodSlot() {
            return bestFoodSlot;
        }

        public long equippableArmorMask(int armorIdx) {
            if (armorIdx < 0 || armorIdx >= ARMOR_SIZE) {
                return 0L;
            }
            return equippableArmorMasks[armorIdx];
        }

        public String slotId(int slot) {
            return (slot >= 0 && slot < CAPACITY) ? slotIds[slot] : "";
        }

        public String slotPath(int slot) {
            return (slot >= 0 && slot < CAPACITY) ? slotPaths[slot] : "";
        }

        public String slotName(int slot) {
            return (slot >= 0 && slot < CAPACITY) ? slotNames[slot] : "";
        }

        public int queryCacheSize() {
            return queryMaskCache.size();
        }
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

    public static String normalizeExactItemId(String exactItemId) {
        if (exactItemId == null || exactItemId.isBlank()) {
            return "";
        }
        String norm = exactItemId.trim().toLowerCase(Locale.ROOT);
        return norm.contains(":") ? norm : "minecraft:" + norm;
    }

    public static String normalizeEnchantmentPath(String enchantmentId) {
        if (enchantmentId == null || enchantmentId.isBlank()) {
            return "";
        }
        String lower = enchantmentId.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        return colon >= 0 ? lower.substring(colon + 1) : lower;
    }

    /**
     * Pure-Java O(N) conservation-safe stack compacting algorithm mirroring
     * {@link #compactStacksDetailed()}. Mutates {@code counts} and {@code stackKeys} in-place,
     * merging partial stacks sharing an exact non-blank stack key (representing item + data
     * components) while preserving {@code preferredSlot} as the primary merge sink when valid.
     * Guarantees exact per-key item count conservation and never truncates overstacked slots.
     */
    public static CompactResult compactSlotArrays(
            String[] stackKeys,
            int[] counts,
            int[] maxStackSizes,
            int preferredSlot
    ) {
        if (stackKeys == null || counts == null || maxStackSizes == null) {
            return CompactResult.NO_OP;
        }
        int len = Math.min(stackKeys.length, Math.min(counts.length, maxStackSizes.length));
        if (len < 2) {
            return CompactResult.NO_OP;
        }
        Map<String, List<Integer>> byKey = new HashMap<>(len);
        boolean hasPref = preferredSlot >= 0 && preferredSlot < len;
        if (hasPref) {
            String k = stackKeys[preferredSlot];
            if (k != null && !k.isEmpty() && counts[preferredSlot] > 0
                    && maxStackSizes[preferredSlot] > 1 && counts[preferredSlot] < maxStackSizes[preferredSlot]) {
                byKey.computeIfAbsent(k, ignored -> new ArrayList<>(4)).add(preferredSlot);
            }
        }
        for (int i = 0; i < len; i++) {
            if (hasPref && i == preferredSlot) {
                continue;
            }
            String k = stackKeys[i];
            if (k == null || k.isEmpty() || counts[i] <= 0) {
                continue;
            }
            int max = maxStackSizes[i];
            if (max <= 1 || counts[i] >= max) {
                continue;
            }
            byKey.computeIfAbsent(k, ignored -> new ArrayList<>(4)).add(i);
        }

        int merges = 0;
        int freed = 0;
        int movedTotal = 0;

        for (List<Integer> slots : byKey.values()) {
            int n = slots.size();
            if (n < 2) {
                continue;
            }
            int targetIdx = 0;
            int sourceIdx = 1;
            while (targetIdx < n && sourceIdx < n) {
                if (targetIdx == sourceIdx) {
                    sourceIdx++;
                    continue;
                }
                int tSlot = slots.get(targetIdx);
                int sSlot = slots.get(sourceIdx);
                int tSpace = maxStackSizes[tSlot] - counts[tSlot];
                if (counts[tSlot] <= 0 || tSpace <= 0) {
                    targetIdx++;
                    continue;
                }
                if (counts[sSlot] <= 0) {
                    sourceIdx++;
                    continue;
                }
                int move = Math.min(tSpace, counts[sSlot]);
                counts[tSlot] += move;
                counts[sSlot] -= move;
                merges++;
                movedTotal += move;
                if (counts[sSlot] == 0) {
                    stackKeys[sSlot] = "";
                    freed++;
                    sourceIdx++;
                }
                if (counts[tSlot] >= maxStackSizes[tSlot]) {
                    targetIdx++;
                }
            }
        }

        return movedTotal > 0 ? new CompactResult(merges, freed, movedTotal) : CompactResult.NO_OP;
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
     * {@code "shovel"}, {@code "shears"}, {@code "hoe"}, or {@code ""}) for modded blocks that
     * may omit vanilla {@code #minecraft:mineable/*} tags.
     */
    public static String classifyBlockToolHint(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return "";
        }
        String lower = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        if (path.contains("enchanting_table") || path.contains("anvil")) {
            return "pickaxe";
        }
        if (path.endsWith("_log") || path.endsWith("_wood") || path.endsWith("_stem")
                || path.endsWith("_hyphae") || path.endsWith("_planks") || path.contains("chest")
                || path.contains("barrel") || path.contains("crafting_table") || path.endsWith("_fence")
                || path.endsWith("_door") || path.endsWith("_trapdoor") || path.endsWith("_gate")
                || path.contains("crate") || path.contains("drawer") || path.contains("bookshelf")
                || path.contains("lectern") || path.contains("beehive") || path.contains("timber")
                || path.contains("lumber") || path.contains("pumpkin") || path.contains("melon")) {
            return "axe";
        }
        if (path.endsWith("_ore") || path.contains("_ore_") || path.startsWith("ore_")
                || path.contains("stone") || path.contains("deepslate") || path.contains("basalt")
                || path.contains("obsidian") || path.contains("brick") || path.contains("granite")
                || path.contains("diorite") || path.contains("andesite") || path.contains("terracotta")
                || path.contains("concrete") || path.contains("iron_block") || path.contains("copper")
                || path.contains("furnace") || path.contains("casing") || path.contains("machine")
                || path.contains("reactor") || path.contains("generator") || path.contains("crusher")
                || path.contains("pulverizer") || path.contains("smelter") || path.contains("foundry")
                || path.contains("alloy") || path.contains("steel") || path.contains("metal_block")
                || path.contains("chassis") || path.contains("hull") || path.contains("quarry")
                || path.contains("tuff") || path.contains("calcite") || path.contains("prismarine")
                || path.contains("netherrack") || path.contains("quartz") || path.contains("amethyst")
                || path.contains("marble") || path.contains("limestone") || path.contains("slate")
                || path.contains("cobble") || path.contains("mineral")) {
            return "pickaxe";
        }
        if (path.contains("dirt") || path.contains("grass_block") || path.contains("sand")
                || path.contains("gravel") || path.contains("clay") || path.contains("mud")
                || path.contains("podzol") || path.contains("mycelium") || path.contains("snow")
                || path.contains("soil") || path.contains("loam") || path.contains("peat")
                || path.contains("farmland")) {
            return "shovel";
        }
        if (path.endsWith("_leaves") || path.endsWith("_wool") || path.contains("cobweb")
                || path.endsWith("_vines")) {
            return "shears";
        }
        if (path.contains("hay_block") || path.contains("hay_bale") || path.contains("sculk")
                || path.contains("sponge") || path.contains("wart_block") || path.contains("shroomlight")) {
            return "hoe";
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
        boolean omni = path.contains("paxel") || path.contains("aiot")
                || path.contains("atomic_disassembler") || path.contains("meka_tool")
                || path.contains("omni_tool") || path.contains("multitool")
                || path.contains("multi_tool") || path.contains("vajra");
        return switch (toolHint) {
            case "axe" -> omni || ((path.contains("axe") || path.contains("hatchet")
                    || path.contains("chainsaw") || path.contains("lumber") || path.contains("mattock"))
                    && !path.contains("pickaxe"));
            case "pickaxe" -> omni || path.contains("pickaxe") || path.contains("drill")
                    || path.contains("jackhammer") || path.contains("mining_hammer")
                    || path.contains("sledgehammer") || path.contains("mattock");
            case "shovel" -> omni || path.contains("shovel") || path.contains("spade")
                    || path.contains("excavator") || path.contains("mattock") || path.contains("drill");
            case "shears" -> path.contains("shears") || path.contains("clippers");
            case "hoe" -> omni || path.contains("hoe") || path.contains("scythe")
                    || path.contains("kama") || path.contains("sickle") || path.contains("mattock");
            default -> false;
        };
    }

    public static boolean isFortunePreferredBlock(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return false;
        }
        String lower = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        return path.endsWith("_ore") || path.contains("_ore_") || path.startsWith("ore_")
                || path.contains("amethyst_cluster") || path.contains("gilded_blackstone")
                || path.contains("nether_wart") || path.contains("wheat")
                || path.contains("carrot") || path.contains("potato") || path.contains("beetroot");
    }

    public static boolean isSilkTouchPreferredBlock(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return false;
        }
        String lower = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        return path.contains("glass") || path.contains("ice") || path.contains("spawner")
                || path.contains("sculk") || path.contains("bookshelf") || path.contains("glowstone")
                || path.contains("sea_lantern") || path.contains("bee_nest") || path.contains("beehive")
                || path.contains("ender_chest") || path.contains("budding_amethyst")
                || path.equals("grass_block") || path.equals("mycelium") || path.equals("podzol")
                || path.contains("coral") || path.contains("mushroom_block")
                || path.contains("turtle_egg") || path.contains("sniffer_egg");
    }

    /**
     * Scores a single tool enchantment contribution. Efficiency scales monotonically past level 5
     * for modded/Apotheosis enchantments; Fortune and Silk Touch are only rewarded on effective
     * tools so a wrong tool with enchants can never outrank a valid-drops tool.
     */
    public static double scoreToolEnchantment(
            String enchantmentId,
            int level,
            String blockId,
            boolean effectiveTool
    ) {
        if (level <= 0) {
            return 0.0;
        }
        String path = normalizeEnchantmentPath(enchantmentId);
        if (path.isEmpty()) {
            return 0.0;
        }
        if ("vanishing_curse".equals(path)) {
            return -1.5;
        }
        if (!effectiveTool) {
            if ("unbreaking".equals(path)) {
                return 0.5 * level;
            }
            if ("mending".equals(path)) {
                return 1.0 * level;
            }
            return 0.0;
        }
        return switch (path) {
            case "efficiency" -> {
                double eff = level <= 5 ? (level * level + 1) : (26.0 + (level - 5) * 8.0);
                yield eff * 2.0;
            }
            case "fortune" -> (isFortunePreferredBlock(blockId) ? 12.0 : 3.5) * level;
            case "silk_touch" -> {
                if (isSilkTouchPreferredBlock(blockId)) {
                    yield 18.0 * level;
                }
                yield (isFortunePreferredBlock(blockId) ? 1.0 : 2.5) * level;
            }
            case "unbreaking" -> 2.5 * level;
            case "mending" -> 6.0 * level;
            default -> {
                if (path.contains("efficiency") || path.contains("haste")
                        || path.contains("fervor") || path.contains("mining_speed")) {
                    yield 5.0 * level;
                }
                if (path.contains("fortune") || path.contains("prosperity") || path.contains("luck")) {
                    yield (isFortunePreferredBlock(blockId) ? 10.0 : 3.0) * level;
                }
                if (path.contains("vein") || path.contains("excavat") || path.contains("tunnel")
                        || path.contains("smelt") || path.contains("magnet")
                        || path.contains("telekinesis") || path.contains("reach")
                        || path.contains("insight") || path.contains("experience")) {
                    yield 3.5 * level;
                }
                if (path.contains("unbreaking") || path.contains("durability")
                        || path.contains("reinforced") || path.contains("mend")
                        || path.contains("repair")) {
                    yield 3.0 * level;
                }
                yield 0.0;
            }
        };
    }

    public static double computeToolEnchantmentBonus(
            @Nullable Map<String, Integer> enchantments,
            String blockId,
            boolean effectiveTool
    ) {
        if (enchantments == null || enchantments.isEmpty()) {
            return 0.0;
        }
        double total = 0.0;
        for (Map.Entry<String, Integer> entry : enchantments.entrySet()) {
            Integer lvl = entry.getValue();
            if (lvl != null && lvl > 0) {
                total += scoreToolEnchantment(entry.getKey(), lvl, blockId, effectiveTool);
            }
        }
        return total;
    }

    /**
     * Modded material/multi-tool tier tie-breaker bonus for tools (helps rank modded tools like
     * MekaTool, Atomic Disassembler, Allthemodium, Manyullyn, Refined Obsidian, etc.).
     */
    public static double estimateModdedToolTierBonus(String itemId) {
        if (itemId == null || itemId.isBlank()) {
            return 0.0;
        }
        String lower = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        if (path.contains("meka_tool") || path.contains("atomic_disassembler")
                || path.contains("draconic") || path.contains("infinity")
                || path.contains("unobtainium") || path.contains("awakened")
                || path.contains("vajra") || path.contains("chaotic")) {
            return 10.0;
        }
        if (path.contains("vibranium") || path.contains("allthemodium")
                || path.contains("supremium") || path.contains("insanium")
                || path.contains("manyullyn") || path.contains("refined_obsidian")
                || path.contains("enderium") || path.contains("quantum")
                || path.contains("void") || path.contains("netherite")) {
            return 6.0;
        }
        if (path.contains("diamond") || path.contains("cobalt") || path.contains("osmium")
                || path.contains("titanium") || path.contains("platinum")
                || path.contains("obsidian") || path.contains("emerald")
                || path.contains("nethersteel")) {
            return 4.0;
        }
        if (path.contains("steel") || path.contains("iron") || path.contains("bronze")
                || path.contains("brass") || path.contains("invar") || path.contains("silver")) {
            return 2.0;
        }
        if (path.contains("stone") || path.contains("copper")) {
            return 1.0;
        }
        if (path.contains("gold")) {
            return 0.5;
        }
        return 0.0;
    }

    public static double scoreWeaponEnchantment(String enchantmentId, int level) {
        if (level <= 0) {
            return 0.0;
        }
        String path = normalizeEnchantmentPath(enchantmentId);
        if (path.isEmpty()) {
            return 0.0;
        }
        return switch (path) {
            case "sharpness" -> 0.5 * level + 0.5;
            case "smite", "bane_of_arthropods", "impaling" -> 0.8 * level;
            case "fire_aspect" -> 1.2 * level;
            case "sweeping_edge" -> 0.7 * level;
            case "density", "breach" -> 1.0 * level;
            case "knockback" -> 0.35 * level;
            case "looting" -> 0.4 * level;
            case "unbreaking" -> 0.2 * level;
            case "mending" -> 0.5 * level;
            case "vanishing_curse" -> -0.2;
            default -> {
                if (path.contains("sharp") || path.contains("damage") || path.contains("vorpal")
                        || path.contains("crit") || path.contains("lifesteal")
                        || path.contains("vampir") || path.contains("bleed")
                        || path.contains("execution") || path.contains("slayer")
                        || path.contains("wrath") || path.contains("berserk")
                        || path.contains("venom") || path.contains("poison")
                        || path.contains("frost") || path.contains("lightning")
                        || path.contains("rend") || path.contains("sunder")) {
                    yield 0.6 * level;
                }
                if (path.contains("durability") || path.contains("reinforced")
                        || path.contains("repair") || path.contains("mend")) {
                    yield 0.25 * level;
                }
                yield 0.0;
            }
        };
    }

    public static double computeWeaponEnchantmentBonus(@Nullable Map<String, Integer> enchantments) {
        if (enchantments == null || enchantments.isEmpty()) {
            return 0.0;
        }
        double total = 0.0;
        for (Map.Entry<String, Integer> entry : enchantments.entrySet()) {
            Integer lvl = entry.getValue();
            if (lvl != null && lvl > 0) {
                total += scoreWeaponEnchantment(entry.getKey(), lvl);
            }
        }
        return total;
    }

    public static boolean isDedicatedWeaponId(String itemId) {
        if (itemId == null || itemId.isBlank()) {
            return false;
        }
        String lower = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        return path.contains("sword") || path.contains("katana") || path.contains("blade")
                || path.contains("saber") || path.contains("sabre") || path.contains("rapier")
                || path.contains("claymore") || path.contains("greatsword") || path.contains("dagger")
                || path.contains("spear") || path.contains("halberd") || path.contains("glaive")
                || path.contains("lance") || path.contains("mace") || path.contains("trident")
                || path.contains("battleaxe") || path.contains("warhammer") || path.contains("cleaver")
                || path.contains("scythe")
                || (path.contains("axe") && !path.contains("pickaxe"));
    }

    public static boolean isMiningUtilityId(String itemId) {
        if (itemId == null || itemId.isBlank()) {
            return false;
        }
        String lower = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        return path.contains("pickaxe") || path.contains("shovel")
                || path.contains("spade") || path.contains("hoe");
    }

    /**
     * Scores a single armor enchantment. Returns {@link Double#NEGATIVE_INFINITY} for
     * {@code binding_curse} so cursed pieces are never auto-equipped.
     */
    public static double scoreArmorEnchantment(
            String enchantmentId,
            int level,
            @Nullable EquipmentSlot slot
    ) {
        if (level <= 0) {
            return 0.0;
        }
        String path = normalizeEnchantmentPath(enchantmentId);
        if (path.isEmpty()) {
            return 0.0;
        }
        return switch (path) {
            case "binding_curse" -> Double.NEGATIVE_INFINITY;
            case "vanishing_curse" -> -2.0;
            case "protection" -> 7.5 * level;
            case "blast_protection", "fire_protection", "projectile_protection" -> 3.5 * level;
            case "feather_falling" -> (slot == null || slot == EquipmentSlot.FEET ? 4.5 : 1.5) * level;
            case "thorns" -> 2.5 * level;
            case "respiration", "aqua_affinity" -> (slot == null || slot == EquipmentSlot.HEAD ? 3.0 : 1.0) * level;
            case "depth_strider", "soul_speed", "frost_walker" ->
                    (slot == null || slot == EquipmentSlot.FEET ? 3.0 : 1.0) * level;
            case "swift_sneak" -> (slot == null || slot == EquipmentSlot.LEGS ? 2.5 : 1.0) * level;
            case "unbreaking" -> 2.0 * level;
            case "mending" -> 6.0 * level;
            default -> {
                if (path.contains("protection") || path.contains("ward") || path.contains("aegis")
                        || path.contains("shield") || path.contains("resilien")
                        || path.contains("fortif") || path.contains("vitality")
                        || path.contains("health") || path.contains("absorp")) {
                    yield 3.5 * level;
                }
                if (path.contains("durability") || path.contains("reinforced")
                        || path.contains("repair") || path.contains("mend")) {
                    yield 2.5 * level;
                }
                yield 0.0;
            }
        };
    }

    public static double computeArmorEnchantmentBonus(
            @Nullable Map<String, Integer> enchantments,
            @Nullable EquipmentSlot slot
    ) {
        if (enchantments == null || enchantments.isEmpty()) {
            return 0.0;
        }
        double total = 0.0;
        for (Map.Entry<String, Integer> entry : enchantments.entrySet()) {
            Integer lvl = entry.getValue();
            if (lvl != null && lvl > 0) {
                double delta = scoreArmorEnchantment(entry.getKey(), lvl, slot);
                if (!Double.isFinite(delta)) {
                    return Double.NEGATIVE_INFINITY;
                }
                total += delta;
            }
        }
        return total;
    }

    /**
     * Fallback armor rating for modded/energy armor items whose protection is hook-driven rather
     * than declared via static {@link Attributes#ARMOR} modifiers (e.g. MekaSuit, Quantum/Nano
     * armor). Explicitly rejects non-armor equippables (pumpkins, skulls, elytra, goggles).
     */
    public static double estimateModdedArmorFallback(String itemId, @Nullable EquipmentSlot slot) {
        if (itemId == null || itemId.isBlank()) {
            return 0.0;
        }
        String lower = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        if (path.contains("pumpkin") || path.contains("skull") || path.endsWith("_head")
                || path.contains("elytra") || path.contains("wings") || path.contains("cape")
                || path.contains("goggles") || path.contains("banner") || path.contains("saddle")) {
            return 0.0;
        }
        boolean looksLikeArmor = path.contains("helmet") || path.contains("helm")
                || path.contains("chestplate") || path.contains("cuirass") || path.contains("tunic")
                || path.contains("bodyarmor") || path.contains("leggings") || path.contains("greaves")
                || path.contains("pants") || path.contains("boots") || path.contains("sabatons")
                || path.contains("mekasuit") || path.contains("suit") || path.contains("armor")
                || path.contains("armour") || path.contains("robe") || path.contains("mantle")
                || path.contains("hood") || path.contains("coif") || path.contains("visor")
                || path.contains("chest") || path.contains("legs") || path.contains("feet");
        if (!looksLikeArmor) {
            return 0.0;
        }
        double slotWeight = slot == null ? 1.0 : switch (slot) {
            case CHEST -> 1.0;
            case LEGS -> 0.85;
            case HEAD -> 0.65;
            case FEET -> 0.60;
            default -> 0.0;
        };
        if (slotWeight <= 0.0) {
            return 0.0;
        }
        double tierBase;
        if (path.contains("mekasuit") || path.contains("draconic") || path.contains("infinity")
                || path.contains("unobtainium") || path.contains("awakened") || path.contains("chaotic")
                || path.contains("quantum") || path.contains("cosmic") || path.contains("celestial")) {
            tierBase = 11.0;
        } else if (path.contains("vibranium") || path.contains("allthemodium")
                || path.contains("supremium") || path.contains("insanium")
                || path.contains("refined_obsidian") || path.contains("manyullyn")
                || path.contains("nano") || path.contains("flux") || path.contains("power_armor")
                || path.contains("void") || path.contains("enderium") || path.contains("netherite")
                || path.contains("dragon") || path.contains("ignitium") || path.contains("cursium")) {
            tierBase = 9.0;
        } else if (path.contains("diamond") || path.contains("osmium") || path.contains("titanium")
                || path.contains("cobalt") || path.contains("platinum") || path.contains("emerald")
                || path.contains("steel") || path.contains("brass") || path.contains("archmage")
                || path.contains("battlemage") || path.contains("paladin") || path.contains("nethersteel")
                || path.contains("obsidian")) {
            tierBase = 7.0;
        } else if (path.contains("iron") || path.contains("bronze") || path.contains("invar")
                || path.contains("electrum") || path.contains("silver") || path.contains("gold")
                || path.contains("chain") || path.contains("copper") || path.contains("sorcerer")
                || path.contains("mage") || path.contains("knight")) {
            tierBase = 5.0;
        } else if (path.contains("leather") || path.contains("cloth") || path.contains("fur")
                || path.contains("wool") || path.contains("wood") || path.contains("bone")
                || path.contains("novice") || path.contains("apprentice")) {
            tierBase = 2.5;
        } else {
            tierBase = 3.5;
        }
        return tierBase * slotWeight;
    }

    public static double computeToolScore(boolean correctForDrops, float destroySpeed, double durabilityRatio) {
        if (destroySpeed <= 1.0F && !correctForDrops) {
            return 0.0;
        }
        double dur = Math.max(0.0, Math.min(1.0, durabilityRatio));
        double base = Math.max(0.0, destroySpeed);
        return (correctForDrops ? 100.0 : 0.0) + base * 10.0 + dur;
    }

    public static double computeToolScore(
            boolean correctForDrops,
            float destroySpeed,
            double durabilityRatio,
            double enchantBonus,
            double moddedTierBonus
    ) {
        double base = computeToolScore(correctForDrops, destroySpeed, durabilityRatio);
        if (base <= 0.0) {
            return 0.0;
        }
        double eb = Double.isFinite(enchantBonus) ? enchantBonus : 0.0;
        double tb = Double.isFinite(moddedTierBonus) ? Math.max(0.0, moddedTierBonus) : 0.0;
        return Math.max(0.0, base + eb + tb);
    }

    public static double computeWeaponScore(double attackDamage, double durabilityRatio) {
        if (attackDamage <= 0.0) {
            return 0.0;
        }
        double dur = Math.max(0.0, Math.min(1.0, durabilityRatio));
        return attackDamage * 10.0 + dur;
    }

    public static double computeWeaponScore(
            double attackDamage,
            double durabilityRatio,
            double enchantDamageBonus,
            double attackSpeed,
            boolean dedicatedWeapon
    ) {
        double eb = Double.isFinite(enchantDamageBonus) ? enchantDamageBonus : 0.0;
        double effectiveDamage = attackDamage + eb;
        if (effectiveDamage <= 0.0) {
            return 0.0;
        }
        double dur = Math.max(0.0, Math.min(1.0, durabilityRatio));
        double speedFactor = (Double.isFinite(attackSpeed) && attackSpeed > 0.0)
                ? Math.max(0.55, Math.min(2.0, attackSpeed / 1.6))
                : 1.0;
        double blended = effectiveDamage * (0.60 + 0.40 * speedFactor);
        double score = blended * 10.0 + dur + (dedicatedWeapon ? 4.0 : 0.0);
        return Math.max(0.0, score);
    }

    public static double computeArmorScore(double armor, double toughness, double durabilityRatio) {
        if (armor <= 0.0 && toughness <= 0.0) {
            return 0.0;
        }
        double dur = Math.max(0.0, Math.min(1.0, durabilityRatio));
        return armor * 10.0 + toughness * 4.0 + dur;
    }

    public static double computeArmorScore(
            double armor,
            double toughness,
            double knockbackResistance,
            double maxHealthBonus,
            double enchantBonus,
            double durabilityRatio
    ) {
        if (!Double.isFinite(enchantBonus)) {
            return 0.0;
        }
        double a = Math.max(0.0, Double.isFinite(armor) ? armor : 0.0);
        double t = Math.max(0.0, Double.isFinite(toughness) ? toughness : 0.0);
        double kb = Math.max(0.0, Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0);
        double hp = Math.max(0.0, Double.isFinite(maxHealthBonus) ? maxHealthBonus : 0.0);
        if (a <= 0.0 && t <= 0.0 && kb <= 0.0 && hp <= 0.0 && enchantBonus <= 0.0) {
            return 0.0;
        }
        double dur = Math.max(0.0, Math.min(1.0, durabilityRatio));
        return Math.max(0.0, a * 10.0 + t * 4.0 + kb * 15.0 + hp * 5.0 + enchantBonus + dur);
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
