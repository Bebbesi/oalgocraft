package com.oalgocraft.core.compat;

import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponents;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import java.lang.reflect.Method;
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

        FakeDynamicStackHandler(boolean refuseExtract, ItemStack... items) {
            this.refuseExtract = refuseExtract;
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
            slots[slot] = stack;
        }
    }

    @Test
    void ejectsLockedStacksViaExtractAndKeepsUnlocked() throws Exception {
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
    void fallsBackToSetStackInSlotWhenExtractIsRefused() throws Exception {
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
    void returnsFalseWhenNoLockedItemsPresent() throws Exception {
        FakeDynamicStackHandler handler = new FakeDynamicStackHandler(false, new ItemStack(Items.FLINT, 1), ItemStack.EMPTY);
        List<ItemStack> dropped = new ArrayList<>();
        assertFalse(invokeEject(handler, stack -> false, dropped));
        assertTrue(dropped.isEmpty());
        assertFalse(CuriosCompat.eject(null, s -> true, dropped::add));
    }

    private static boolean invokeEject(FakeDynamicStackHandler handler, java.util.function.Predicate<ItemStack> locked, List<ItemStack> dropped)
            throws Exception {
        Class<?> cls = FakeDynamicStackHandler.class;
        Method getSlots = cls.getMethod("getSlots");
        Method getStackInSlot = cls.getMethod("getStackInSlot", int.class);
        Method extractItem = cls.getMethod("extractItem", int.class, int.class, boolean.class);
        Method setStackInSlot = cls.getMethod("setStackInSlot", int.class, ItemStack.class);
        return CuriosCompat.ejectDynamicHandler(handler, getSlots, getStackInSlot, extractItem, setStackInSlot, locked, dropped::add);
    }
}
