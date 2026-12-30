package com.oalgocraft.core.compat;

import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponents;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.ArrayList;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class CuriosCompatTest {
    @BeforeAll
    static void bindItemComponents() {
        DataComponentMap defaults = DataComponentMap.builder().set(DataComponents.MAX_STACK_SIZE, 64).build();
        for (Item item : List.of(Items.FLINT, Items.DIAMOND, Items.NETHER_STAR)) {
            if (!item.builtInRegistryHolder().areComponentsBound()) {
                item.builtInRegistryHolder().bindComponents(defaults);
            }
        }
    }

    public static final class FakeDynamicStackHandler {
        final ItemStack[] slots;
        final boolean refuseExtract;
        final boolean ignoreSet;

        FakeDynamicStackHandler(boolean refuseExtract, ItemStack... items) {
            this(refuseExtract, false, items);
        }

        FakeDynamicStackHandler(boolean refuseExtract, boolean ignoreSet, ItemStack... items) {
            this.refuseExtract = refuseExtract;
            this.ignoreSet = ignoreSet;
            this.slots = items;
        }

        public int getSlots() {
            return slots.length;
        }

        public ItemStack getStackInSlot(int slot) {
            return slots[slot];
        }

        public ItemStack extractItem(int slot, int amount, boolean simulate) {
            if (refuseExtract) return ItemStack.EMPTY;
            ItemStack cur = slots[slot];
            if (cur.isEmpty()) return ItemStack.EMPTY;
            ItemStack copy = cur.copy();
            if (!simulate) slots[slot] = ItemStack.EMPTY;
            return copy;
        }

        public void setStackInSlot(int slot, ItemStack stack) {
            if (!ignoreSet) {
                slots[slot] = stack;
            }
        }
    }

    @Test
    void ejectsLockedStacksViaExtractAndKeepsUnlocked() throws Throwable {
        FakeDynamicStackHandler handler = new FakeDynamicStackHandler(
                false,
                new ItemStack(Items.FLINT, 2),
                new ItemStack(Items.DIAMOND, 1),
                ItemStack.EMPTY,
                new ItemStack(Items.NETHER_STAR, 3)
        );
        List<ItemStack> dropped = new ArrayList<>();
        boolean found = invokeEject(handler, stack -> !stack.is(Items.FLINT), dropped);

        assertTrue(found);
        assertEquals(2, dropped.size());
        assertTrue(dropped.get(0).is(Items.DIAMOND));
        assertEquals(1, dropped.get(0).getCount());
        assertTrue(dropped.get(1).is(Items.NETHER_STAR));
        assertEquals(3, dropped.get(1).getCount());
        assertTrue(handler.getStackInSlot(0).is(Items.FLINT));
        assertTrue(handler.getStackInSlot(1).isEmpty());
        assertTrue(handler.getStackInSlot(3).isEmpty());
    }

    @Test
    void fallsBackToSetStackInSlotWhenExtractIsRefused() throws Throwable {
        FakeDynamicStackHandler handler = new FakeDynamicStackHandler(
                true,
                new ItemStack(Items.DIAMOND, 1)
        );
        List<ItemStack> dropped = new ArrayList<>();
        boolean found = invokeEject(handler, stack -> true, dropped);

        assertTrue(found);
        assertEquals(1, dropped.size());
        assertTrue(dropped.get(0).is(Items.DIAMOND));
        assertTrue(handler.getStackInSlot(0).isEmpty(), "Locked stack must be cleared even when extractItem refuses");
    }

    @Test
    void doesNotDuplicateItemWhenReadOnlyHandlerIgnoresSetStackInSlot() throws Throwable {
        FakeDynamicStackHandler readOnly = new FakeDynamicStackHandler(
                true,
                true,
                new ItemStack(Items.NETHER_STAR, 1)
        );
        List<ItemStack> dropped = new ArrayList<>();
        boolean found = invokeEject(readOnly, stack -> true, dropped);

        assertFalse(found, "Unchanged slot must not report an ejection");
        assertTrue(dropped.isEmpty(), "Must not drop a copy when the slot refused to clear");
        assertTrue(readOnly.getStackInSlot(0).is(Items.NETHER_STAR));
    }

    @Test
    void returnsFalseWhenNoLockedItemsPresent() throws Throwable {
        FakeDynamicStackHandler handler = new FakeDynamicStackHandler(false, new ItemStack(Items.FLINT, 1), ItemStack.EMPTY);
        List<ItemStack> dropped = new ArrayList<>();
        assertFalse(invokeEject(handler, stack -> false, dropped));
        assertTrue(dropped.isEmpty());
        assertFalse(CuriosCompat.eject(null, s -> true, dropped::add));
    }

    @Test
    void ejectDynamicHandlerLockedUsesSharedNoDupeGuardWithoutLambdaAllocation() throws Throwable {
        FakeDynamicStackHandler handler = new FakeDynamicStackHandler(
                true,
                true,
                new ItemStack(Items.NETHER_STAR, 1)
        );
        com.oalgocraft.core.rules.ItemAges ages = new com.oalgocraft.core.rules.ItemAges(
                com.oalgocraft.core.rules.AgeRules.parse("{\"items\":{\"minecraft:nether_star\":5}}")
        );
        List<ItemStack> dropped = new ArrayList<>();
        MethodHandles.Lookup lookup = MethodHandles.publicLookup();
        Class<?> cls = FakeDynamicStackHandler.class;
        MethodHandle getSlots = lookup.unreflect(cls.getMethod("getSlots"))
                .asType(MethodType.methodType(int.class, Object.class));
        MethodHandle getStackInSlot = lookup.unreflect(cls.getMethod("getStackInSlot", int.class))
                .asType(MethodType.methodType(Object.class, Object.class, int.class));
        MethodHandle extractItem = lookup.unreflect(cls.getMethod("extractItem", int.class, int.class, boolean.class))
                .asType(MethodType.methodType(Object.class, Object.class, int.class, int.class, boolean.class));
        MethodHandle setStackInSlot = lookup.unreflect(cls.getMethod("setStackInSlot", int.class, ItemStack.class))
                .asType(MethodType.methodType(void.class, Object.class, int.class, ItemStack.class));
        boolean found = CuriosCompat.ejectDynamicHandlerLocked(
                handler, getSlots, getStackInSlot, extractItem, setStackInSlot,
                null, ages, 1, (p, s) -> dropped.add(s));
        assertFalse(found);
        assertTrue(dropped.isEmpty());
        assertTrue(handler.getStackInSlot(0).is(Items.NETHER_STAR));
    }

    @Test
    void antiEquipReturnsToInventoryFirstAndDropsOnlyWhenInventoryIsFull() throws Throwable {
        FakeDynamicStackHandler handler = new FakeDynamicStackHandler(
                false,
                new ItemStack(Items.FLINT, 1),
                new ItemStack(Items.NETHER_STAR, 2)
        );
        List<ItemStack> inventory = new ArrayList<>();
        List<ItemStack> dropped = new ArrayList<>();

        boolean found = invokeEjectWithCallback(
                handler,
                stack -> !stack.is(Items.FLINT),
                stack -> com.oalgocraft.core.rules.ContainerAgeLock.returnToInventoryOrDrop(
                        stack,
                        st -> {
                            inventory.add(st.copy());
                            st.setCount(0);
                            return true;
                        },
                        dropped::add
                )
        );
        assertTrue(found);
        assertTrue(handler.getStackInSlot(0).is(Items.FLINT));
        assertTrue(handler.getStackInSlot(1).isEmpty());
        assertEquals(1, inventory.size());
        assertTrue(inventory.getFirst().is(Items.NETHER_STAR));
        assertEquals(2, inventory.getFirst().getCount());
        assertTrue(dropped.isEmpty());

        // Now simulate a full inventory: item must drop safely instead of being lost.
        handler.slots[1] = new ItemStack(Items.DIAMOND, 1);
        inventory.clear();
        found = invokeEjectWithCallback(
                handler,
                stack -> !stack.is(Items.FLINT),
                stack -> com.oalgocraft.core.rules.ContainerAgeLock.returnToInventoryOrDrop(
                        stack,
                        st -> false,
                        dropped::add
                )
        );
        assertTrue(found);
        assertTrue(handler.getStackInSlot(1).isEmpty());
        assertTrue(inventory.isEmpty());
        assertEquals(1, dropped.size());
        assertTrue(dropped.getFirst().is(Items.DIAMOND));
    }

    private static boolean invokeEject(FakeDynamicStackHandler handler, java.util.function.Predicate<ItemStack> locked, List<ItemStack> dropped)
            throws Throwable {
        return invokeEjectWithCallback(handler, locked, dropped::add);
    }

    private static boolean invokeEjectWithCallback(
            FakeDynamicStackHandler handler,
            java.util.function.Predicate<ItemStack> locked,
            java.util.function.Consumer<ItemStack> onRemoved)
            throws Throwable {
        MethodHandles.Lookup lookup = MethodHandles.publicLookup();
        Class<?> cls = FakeDynamicStackHandler.class;
        MethodHandle getSlots = lookup.unreflect(cls.getMethod("getSlots"))
                .asType(MethodType.methodType(int.class, Object.class));
        MethodHandle getStackInSlot = lookup.unreflect(cls.getMethod("getStackInSlot", int.class))
                .asType(MethodType.methodType(Object.class, Object.class, int.class));
        MethodHandle extractItem = lookup.unreflect(cls.getMethod("extractItem", int.class, int.class, boolean.class))
                .asType(MethodType.methodType(Object.class, Object.class, int.class, int.class, boolean.class));
        MethodHandle setStackInSlot = lookup.unreflect(cls.getMethod("setStackInSlot", int.class, ItemStack.class))
                .asType(MethodType.methodType(void.class, Object.class, int.class, ItemStack.class));
        return CuriosCompat.ejectDynamicHandler(handler, getSlots, getStackInSlot, extractItem, setStackInSlot, locked, onRemoved);
    }
}
