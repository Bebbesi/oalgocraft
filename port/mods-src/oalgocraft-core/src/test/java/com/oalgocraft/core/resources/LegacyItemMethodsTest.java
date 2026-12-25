package com.oalgocraft.core.resources;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import org.junit.jupiter.api.Test;
import sun.misc.Unsafe;

class LegacyItemMethodsTest {
    public static class Base {}

    public static class Old extends Base {
        public int getBurnTime(String stack) {
            return stack.length();
        }
    }

    public static class ReentrantItem extends Item {
        int hasCalls;
        int getCalls;
        boolean reentrantHasResult;
        ItemStack reentrantGetResult;
        boolean throwOnHas;
        boolean throwOnGet;
        ItemStack expectedRemainder;

        public ReentrantItem(Properties properties) {
            super(properties);
        }

        public boolean hasCraftingRemainingItem(ItemStack stack) {
            hasCalls++;
            reentrantHasResult = LegacyItemMethods.hasLegacyRemainder(this, stack);
            reentrantGetResult = LegacyItemMethods.legacyRemainder(this, stack);
            if (throwOnHas) {
                throw new IllegalStateException("has failed");
            }
            return true;
        }

        public ItemStack getCraftingRemainingItem(ItemStack stack) {
            getCalls++;
            reentrantHasResult = LegacyItemMethods.hasLegacyRemainder(this, stack);
            reentrantGetResult = LegacyItemMethods.legacyRemainder(this, stack);
            if (throwOnGet) {
                throw new IllegalStateException("get failed");
            }
            return expectedRemainder;
        }
    }

    private static ReentrantItem allocateReentrantItem() throws Exception {
        Field theUnsafe = Unsafe.class.getDeclaredField("theUnsafe");
        theUnsafe.setAccessible(true);
        Unsafe unsafe = (Unsafe) theUnsafe.get(null);
        return (ReentrantItem) unsafe.allocateInstance(ReentrantItem.class);
    }

    @Test
    void findsTheOldMethodOnlyWhereItExists() throws Throwable {
        var handlers =
                LegacyItemMethods.handlers("getBurnTime", MethodType.methodType(int.class, Base.class, String.class));
        Base old = new Old();
        assertEquals(4, (int) handlers.get(Old.class).handle().invokeExact(old, "coke"));
        assertNull(handlers.get(Base.class).handle());
    }

    @Test
    void guardsReentrantRemainderLookupsAndResetsFlag() throws Exception {
        ReentrantItem item = allocateReentrantItem();
        ItemStack expected = new ItemStack(Items.FLINT, 1);
        item.expectedRemainder = expected;

        // Re-entrant calls from hasCraftingRemainingItem return false / ItemStack.EMPTY instead of overflowing.
        assertTrue(LegacyItemMethods.hasLegacyRemainder(item, ItemStack.EMPTY));
        assertEquals(1, item.hasCalls);
        assertFalse(item.reentrantHasResult);
        assertSame(ItemStack.EMPTY, item.reentrantGetResult);

        // Normal return resets IN_REMAINDER so a follow-up call invokes the callback again.
        assertTrue(LegacyItemMethods.hasLegacyRemainder(item, ItemStack.EMPTY));
        assertEquals(2, item.hasCalls);

        // Re-entrant calls from getCraftingRemainingItem return false / ItemStack.EMPTY instead of overflowing.
        assertSame(expected, LegacyItemMethods.legacyRemainder(item, ItemStack.EMPTY));
        assertEquals(1, item.getCalls);
        assertFalse(item.reentrantHasResult);
        assertSame(ItemStack.EMPTY, item.reentrantGetResult);

        assertSame(expected, LegacyItemMethods.legacyRemainder(item, ItemStack.EMPTY));
        assertEquals(2, item.getCalls);

        // Exceptions reset IN_REMAINDER cleanly for both methods.
        item.throwOnHas = true;
        assertThrows(IllegalStateException.class, () -> LegacyItemMethods.hasLegacyRemainder(item, ItemStack.EMPTY));
        assertEquals(3, item.hasCalls);
        item.throwOnHas = false;
        assertTrue(LegacyItemMethods.hasLegacyRemainder(item, ItemStack.EMPTY));
        assertEquals(4, item.hasCalls);

        item.throwOnGet = true;
        assertThrows(IllegalStateException.class, () -> LegacyItemMethods.legacyRemainder(item, ItemStack.EMPTY));
        assertEquals(3, item.getCalls);
        item.throwOnGet = false;
        assertSame(expected, LegacyItemMethods.legacyRemainder(item, ItemStack.EMPTY));
        assertEquals(4, item.getCalls);
    }
}
