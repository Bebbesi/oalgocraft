package com.oalgocraft.core.compat;

import com.oalgocraft.core.OalgoCraft;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import net.neoforged.fml.ModList;

import java.lang.reflect.Method;
import java.util.Map;
import java.util.Optional;
import java.util.function.Consumer;
import java.util.function.Predicate;

/**
 * Curios keeps its own equipment and cosmetic slots (rings, charms, belts, back slots, Artifacts, Aether accessories)
 * separate from the vanilla player inventory, so the Age lock must scan and eject locked stacks from them too.
 *
 * <p>Uses cached reflection handles guarded by {@link ModList} so standalone Gradle builds succeed without adding the
 * Curios jar to the compile classpath while running without per-tick class lookups at runtime.
 */
public final class CuriosCompat {
    private static volatile boolean resolved;
    private static volatile CuriosHandles handles;

    private record CuriosHandles(
            Method getCuriosInventory,
            Method getCurios,
            Method getStacks,
            Method getCosmeticStacks,
            Method getSlots,
            Method getStackInSlot,
            Method extractItem,
            Method setStackInSlot
    ) {
        static CuriosHandles resolve() throws ReflectiveOperationException {
            Class<?> apiClass = Class.forName("top.theillusivec4.curios.api.CuriosApi");
            Class<?> invHandlerClass = Class.forName("top.theillusivec4.curios.api.type.capability.ICuriosItemHandler");
            Class<?> stacksHandlerClass = Class.forName("top.theillusivec4.curios.api.type.inventory.ICurioStacksHandler");
            Class<?> dynamicHandlerClass = Class.forName("top.theillusivec4.curios.api.type.inventory.IDynamicStackHandler");
            return new CuriosHandles(
                    apiClass.getMethod("getCuriosInventory", LivingEntity.class),
                    invHandlerClass.getMethod("getCurios"),
                    stacksHandlerClass.getMethod("getStacks"),
                    stacksHandlerClass.getMethod("getCosmeticStacks"),
                    dynamicHandlerClass.getMethod("getSlots"),
                    dynamicHandlerClass.getMethod("getStackInSlot", int.class),
                    dynamicHandlerClass.getMethod("extractItem", int.class, int.class, boolean.class),
                    dynamicHandlerClass.getMethod("setStackInSlot", int.class, ItemStack.class)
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
            Object optInv = h.getCuriosInventory().invoke(null, player);
            if (!(optInv instanceof Optional<?> opt) || opt.isEmpty()) return false;
            Object mapObj = h.getCurios().invoke(opt.get());
            if (!(mapObj instanceof Map<?, ?> curiosMap) || curiosMap.isEmpty()) return false;
            boolean found = false;
            for (Object entry : curiosMap.values()) {
                if (entry == null) continue;
                Object active = h.getStacks().invoke(entry);
                if (active != null) {
                    found |= ejectDynamicHandler(active, h.getSlots(), h.getStackInSlot(), h.extractItem(), h.setStackInSlot(), locked, drop);
                }
                Object cosmetic = h.getCosmeticStacks().invoke(entry);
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
            Method getSlots,
            Method getStackInSlot,
            Method extractItem,
            Method setStackInSlot,
            Predicate<ItemStack> locked,
            Consumer<ItemStack> drop
    ) throws ReflectiveOperationException {
        int slots = ((Number) getSlots.invoke(handler)).intValue();
        boolean found = false;
        for (int i = 0; i < slots; i++) {
            Object stackObj = getStackInSlot.invoke(handler, i);
            if (!(stackObj instanceof ItemStack stack) || stack.isEmpty() || !locked.test(stack)) continue;
            // extractItem lets Curios run its unequip hooks; a slot that refuses (e.g. Curse of Binding) is cleared
            // directly so a sealed item cannot stay worn, while preserving a copy for the caller to drop.
            Object extractedObj = extractItem.invoke(handler, i, stack.getCount(), false);
            ItemStack removed = extractedObj instanceof ItemStack s ? s : ItemStack.EMPTY;
            if (removed.isEmpty()) {
                removed = stack.copy();
                setStackInSlot.invoke(handler, i, ItemStack.EMPTY);
            }
            if (removed.isEmpty()) continue;
            drop.accept(removed);
            found = true;
        }
        return found;
    }
}
