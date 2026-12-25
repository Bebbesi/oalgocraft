package com.oalgocraft.core.resources;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import net.minecraft.core.component.DataComponents;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeType;
import net.neoforged.neoforge.event.ModifyDefaultComponentsEvent;
import org.jspecify.annotations.Nullable;

/**
 * Item methods that NeoForge removed but items of ported mods still implement.
 *
 * <ul>
 *   <li>{@code getBurnTime}: the furnace reads the component {@link DataComponents#COOKING_FUEL} now, so coal coke of
 *       Immersive Engineering and the wooden blocks of Macaw's did not burn.</li>
 *   <li>{@code getCraftingRemainingItem}: crafting asks {@code getCraftingRemainder} now, so the Totem of Souls and the
 *       Philosopher's Stone of Goety were used up in every recipe.</li>
 * </ul>
 */
public final class LegacyItemMethods {
    private static final ClassValue<Handler> BURN_TIME =
            handlers("getBurnTime", MethodType.methodType(int.class, Item.class, ItemStack.class, RecipeType.class));
    private static final ClassValue<Handler> BURN_TIME_SHORT =
            handlers("getBurnTime", MethodType.methodType(int.class, Item.class, ItemStack.class));
    private static final ClassValue<Handler> HAS_REMAINDER =
            handlers("hasCraftingRemainingItem", MethodType.methodType(boolean.class, Item.class, ItemStack.class));
    private static final ClassValue<Handler> REMAINDER =
            handlers("getCraftingRemainingItem", MethodType.methodType(ItemStack.class, Item.class, ItemStack.class));
    private static final ThreadLocal<Boolean> IN_REMAINDER = ThreadLocal.withInitial(() -> Boolean.FALSE);

    private LegacyItemMethods() {}

    public static void onModifyDefaultComponents(ModifyDefaultComponentsEvent event) {
        event.modifyMatching(
                (item, components) -> !components.has(DataComponents.COOKING_FUEL) && burnTime(item) > 0,
                (builder, _, item) -> builder.set(
                        DataComponents.COOKING_FUEL, LegacyDataMapBridge.toCookingFuel(burnTime(item))));
    }

    static int burnTime(Item item) {
        MethodHandle handle = BURN_TIME.get(item.getClass()).handle();
        MethodHandle shortHandle = BURN_TIME_SHORT.get(item.getClass()).handle();
        try {
            // Item stacks do not exist this early. None of the shipped items looks at the stack.
            if (handle != null) {
                return (int) handle.invokeExact(item, ItemStack.EMPTY, (RecipeType) RecipeType.SMELTING);
            }
            return shortHandle == null ? 0 : (int) shortHandle.invokeExact(item, ItemStack.EMPTY);
        } catch (Throwable t) {
            throw rethrow(t);
        }
    }

    public static boolean hasLegacyRemainder(Item item, ItemStack stack) {
        if (Boolean.TRUE.equals(IN_REMAINDER.get())) {
            return false;
        }
        MethodHandle handle = HAS_REMAINDER.get(item.getClass()).handle();
        if (handle == null || REMAINDER.get(item.getClass()).handle() == null) {
            return false;
        }
        IN_REMAINDER.set(Boolean.TRUE);
        try {
            return (boolean) handle.invokeExact(item, stack);
        } catch (Throwable t) {
            throw rethrow(t);
        } finally {
            IN_REMAINDER.set(Boolean.FALSE);
        }
    }

    /** What stays in the grid; empty if the item is used up. */
    public static ItemStack legacyRemainder(Item item, ItemStack stack) {
        if (Boolean.TRUE.equals(IN_REMAINDER.get())) {
            return ItemStack.EMPTY;
        }
        MethodHandle handle = REMAINDER.get(item.getClass()).handle();
        if (handle == null) {
            return ItemStack.EMPTY;
        }
        IN_REMAINDER.set(Boolean.TRUE);
        try {
            return (ItemStack) handle.invokeExact(item, stack);
        } catch (Throwable t) {
            throw rethrow(t);
        } finally {
            IN_REMAINDER.set(Boolean.FALSE);
        }
    }

    /** {@code type} is the method with its owner as first parameter. */
    static ClassValue<Handler> handlers(String name, MethodType type) {
        MethodType signature = type.dropParameterTypes(0, 1);
        return new ClassValue<>() {
            @Override
            protected Handler computeValue(Class<?> owner) {
                try {
                    return new Handler(MethodHandles.publicLookup().findVirtual(owner, name, signature).asType(type));
                } catch (ReflectiveOperationException | LinkageError ignored) {
                    return new Handler(null);
                }
            }
        };
    }

    record Handler(@Nullable MethodHandle handle) {}

    private static RuntimeException rethrow(Throwable t) {
        if (t instanceof Error e) {
            throw e;
        }
        return t instanceof RuntimeException e ? e : new IllegalStateException(t);
    }
}
