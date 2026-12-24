package com.oalgocraft.core.compat;

import com.oalgocraft.core.OalgoCraft;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import net.neoforged.fml.ModList;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.Map;
import java.util.Optional;
import java.util.function.Consumer;
import java.util.function.Predicate;

/**
 * Curios keeps its own equipment and cosmetic slots (rings, charms, belts, back slots, Artifacts, Aether accessories)
 * separate from the vanilla player inventory, so the Age lock must scan and eject locked stacks from them too.
 *
 * <p>Uses cached {@link MethodHandle}s guarded by {@link ModList} so standalone Gradle builds succeed without adding
 * the Curios jar to the compile classpath while running via {@code invokeExact} with zero per-call boxing or
 * reflective array allocations at runtime.
 */
public final class CuriosCompat {
    private static volatile boolean resolved;
    private static volatile CuriosHandles handles;

    private record CuriosHandles(
            MethodHandle getCuriosInventory,
            MethodHandle getCurios,
            MethodHandle getStacks,
            MethodHandle getCosmeticStacks,
            MethodHandle getSlots,
            MethodHandle getStackInSlot,
            MethodHandle extractItem,
            MethodHandle setStackInSlot
    ) {
        static CuriosHandles resolve() throws ReflectiveOperationException {
            MethodHandles.Lookup lookup = MethodHandles.publicLookup();
            Class<?> apiClass = Class.forName("top.theillusivec4.curios.api.CuriosApi");
            Class<?> invHandlerClass = Class.forName("top.theillusivec4.curios.api.type.capability.ICuriosItemHandler");
            Class<?> stacksHandlerClass = Class.forName("top.theillusivec4.curios.api.type.inventory.ICurioStacksHandler");
            Class<?> dynamicHandlerClass = Class.forName("top.theillusivec4.curios.api.type.inventory.IDynamicStackHandler");
            return new CuriosHandles(
                    lookup.unreflect(apiClass.getMethod("getCuriosInventory", LivingEntity.class))
                            .asType(MethodType.methodType(Object.class, LivingEntity.class)),
                    lookup.unreflect(invHandlerClass.getMethod("getCurios"))
                            .asType(MethodType.methodType(Object.class, Object.class)),
                    lookup.unreflect(stacksHandlerClass.getMethod("getStacks"))
                            .asType(MethodType.methodType(Object.class, Object.class)),
                    lookup.unreflect(stacksHandlerClass.getMethod("getCosmeticStacks"))
                            .asType(MethodType.methodType(Object.class, Object.class)),
                    lookup.unreflect(dynamicHandlerClass.getMethod("getSlots"))
                            .asType(MethodType.methodType(int.class, Object.class)),
                    lookup.unreflect(dynamicHandlerClass.getMethod("getStackInSlot", int.class))
                            .asType(MethodType.methodType(Object.class, Object.class, int.class)),
                    lookup.unreflect(dynamicHandlerClass.getMethod("extractItem", int.class, int.class, boolean.class))
                            .asType(MethodType.methodType(Object.class, Object.class, int.class, int.class, boolean.class)),
                    lookup.unreflect(dynamicHandlerClass.getMethod("setStackInSlot", int.class, ItemStack.class))
                            .asType(MethodType.methodType(void.class, Object.class, int.class, ItemStack.class))
            );
        }
    }

    private CuriosCompat() {
    }

    private static CuriosHandles resolveHandles() {
        if (!resolved) {
            synchronized (CuriosCompat.class) {
                if (!resolved) {
                    if (ModList.get().isLoaded("curios")) {
                        try {
                            handles = CuriosHandles.resolve();
                            OalgoCraft.LOG.info("[oalgocraft] wired CuriosCompat to Curios 26.4");
                        } catch (Throwable t) {
                            OalgoCraft.LOG.warn("[oalgocraft] failed to wire Curios 26.4 Age-lock eject", t);
                        }
                    }
                    resolved = true;
                }
            }
        }
        return handles;
    }

    /**
     * Removes every stack matching {@code locked} from the player's active and cosmetic Curios slots, passing each
     * removed stack to {@code drop}; returns {@code true} if at least one stack was ejected.
     */
    public static boolean eject(ServerPlayer player, Predicate<ItemStack> locked, Consumer<ItemStack> drop) {
        if (player == null) return false;
        CuriosHandles h = resolveHandles();
        if (h == null) return false;
        try {
            Object optInv = h.getCuriosInventory().invokeExact((LivingEntity) player);
            if (!(optInv instanceof Optional<?> opt) || opt.isEmpty()) return false;
            Object mapObj = h.getCurios().invokeExact(opt.get());
            if (!(mapObj instanceof Map<?, ?> curiosMap) || curiosMap.isEmpty()) return false;
            boolean found = false;
            for (Object entry : curiosMap.values()) {
                if (entry == null) continue;
                Object active = h.getStacks().invokeExact(entry);
                if (active != null) {
                    found |= ejectDynamicHandler(active, h.getSlots(), h.getStackInSlot(), h.extractItem(), h.setStackInSlot(), locked, drop);
                }
                Object cosmetic = h.getCosmeticStacks().invokeExact(entry);
                if (cosmetic != null) {
                    found |= ejectDynamicHandler(cosmetic, h.getSlots(), h.getStackInSlot(), h.extractItem(), h.setStackInSlot(), locked, drop);
                }
            }
            return found;
        } catch (Throwable t) {
            OalgoCraft.LOG.warn("[oalgocraft] error scanning Curios slots for {}", player.getGameProfile().name(), t);
            return false;
        }
    }

    static boolean ejectDynamicHandler(
            Object handler,
            MethodHandle getSlots,
            MethodHandle getStackInSlot,
            MethodHandle extractItem,
            MethodHandle setStackInSlot,
            Predicate<ItemStack> locked,
            Consumer<ItemStack> drop
    ) throws Throwable {
        int slots = (int) getSlots.invokeExact(handler);
        boolean found = false;
        for (int i = 0; i < slots; i++) {
            Object stackObj = getStackInSlot.invokeExact(handler, i);
            if (!(stackObj instanceof ItemStack stack) || stack.isEmpty() || !locked.test(stack)) continue;
            // extractItem lets Curios run its unequip hooks; a slot that refuses (e.g. Curse of Binding) is cleared
            // directly so a sealed item cannot stay worn, while preserving a copy for the caller to drop.
            Object extractedObj = extractItem.invokeExact(handler, i, stack.getCount(), false);
            ItemStack removed = extractedObj instanceof ItemStack s ? s : ItemStack.EMPTY;
            if (removed.isEmpty()) {
                removed = stack.copy();
                setStackInSlot.invokeExact(handler, i, ItemStack.EMPTY);
            }
            if (removed.isEmpty()) continue;
            drop.accept(removed);
            found = true;
        }
        return found;
    }
}
