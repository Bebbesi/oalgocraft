package com.oalgocraft.core.compat;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.rules.ItemAges;
import net.minecraft.core.NonNullList;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import net.neoforged.fml.ModList;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.BiConsumer;
import java.util.function.Consumer;
import java.util.function.Predicate;

/**
 * Curios keeps its own equipment and cosmetic slots (rings, charms, belts, back slots, Artifacts, Aether accessories)
 * separate from the vanilla player inventory, so both the Age lock and Gravestone restoration interact with them here.
 *
 * <p>Uses cached {@link MethodHandle}s guarded by {@link ModList} so standalone Gradle builds succeed without adding
 * the Curios jar to the compile classpath while running via {@code invokeExact} with zero per-call boxing or
 * reflective array allocations at runtime.
 */
public final class CuriosCompat {
    private static volatile boolean resolved;
    private static volatile CuriosHandles handles;

    public record CurioSlotSnapshot(String slotId, int slotIndex, boolean cosmetic, ItemStack stack) {
    }

    public enum PlaceResult {
        PLACED,
        SWAPPED,
        SKIPPED
    }

    public record SlotPlaceOutcome(PlaceResult result, ItemStack displaced) {
        public static final SlotPlaceOutcome PLACED_EMPTY = new SlotPlaceOutcome(PlaceResult.PLACED, ItemStack.EMPTY);
        public static final SlotPlaceOutcome SKIPPED_EMPTY = new SlotPlaceOutcome(PlaceResult.SKIPPED, ItemStack.EMPTY);
    }

    private record CuriosHandles(
            MethodHandle getCuriosInventory,
            MethodHandle getCurios,
            MethodHandle getStacks,
            MethodHandle getCosmeticStacks,
            MethodHandle hasCosmetic,
            MethodHandle getRenders,
            MethodHandle getSlots,
            MethodHandle getStackInSlot,
            MethodHandle extractItem,
            MethodHandle setStackInSlot,
            MethodHandle newSlotContext,
            MethodHandle isStackValid,
            MethodHandle getCurio,
            MethodHandle canEquip,
            MethodHandle canUnequip,
            MethodHandle getItemSlotTypes
    ) {
        static CuriosHandles resolve() throws ReflectiveOperationException {
            MethodHandles.Lookup lookup = MethodHandles.publicLookup();
            Class<?> apiClass = Class.forName("top.theillusivec4.curios.api.CuriosApi");
            Class<?> slotTypesClass = Class.forName("top.theillusivec4.curios.api.CuriosSlotTypes");
            Class<?> slotContextClass = Class.forName("top.theillusivec4.curios.api.SlotContext");
            Class<?> curioClass = Class.forName("top.theillusivec4.curios.api.type.capability.ICurio");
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
                    lookup.unreflect(stacksHandlerClass.getMethod("hasCosmetic"))
                            .asType(MethodType.methodType(boolean.class, Object.class)),
                    lookup.unreflect(stacksHandlerClass.getMethod("getRenders"))
                            .asType(MethodType.methodType(Object.class, Object.class)),
                    lookup.unreflect(dynamicHandlerClass.getMethod("getSlots"))
                            .asType(MethodType.methodType(int.class, Object.class)),
                    lookup.unreflect(dynamicHandlerClass.getMethod("getStackInSlot", int.class))
                            .asType(MethodType.methodType(Object.class, Object.class, int.class)),
                    lookup.unreflect(dynamicHandlerClass.getMethod("extractItem", int.class, int.class, boolean.class))
                            .asType(MethodType.methodType(Object.class, Object.class, int.class, int.class, boolean.class)),
                    lookup.unreflect(dynamicHandlerClass.getMethod("setStackInSlot", int.class, ItemStack.class))
                            .asType(MethodType.methodType(void.class, Object.class, int.class, ItemStack.class)),
                    lookup.unreflectConstructor(slotContextClass.getConstructor(
                                    String.class, LivingEntity.class, int.class, boolean.class, boolean.class))
                            .asType(MethodType.methodType(Object.class, String.class, LivingEntity.class, int.class, boolean.class, boolean.class)),
                    lookup.unreflect(apiClass.getMethod("isStackValid", slotContextClass, ItemStack.class))
                            .asType(MethodType.methodType(boolean.class, Object.class, ItemStack.class)),
                    lookup.unreflect(apiClass.getMethod("getCurio", ItemStack.class))
                            .asType(MethodType.methodType(Object.class, ItemStack.class)),
                    lookup.unreflect(curioClass.getMethod("canEquip", slotContextClass))
                            .asType(MethodType.methodType(boolean.class, Object.class, Object.class)),
                    lookup.unreflect(curioClass.getMethod("canUnequip", slotContextClass))
                            .asType(MethodType.methodType(boolean.class, Object.class, Object.class)),
                    lookup.unreflect(slotTypesClass.getMethod("getItemSlotTypes", ItemStack.class, LivingEntity.class))
                            .asType(MethodType.methodType(Object.class, ItemStack.class, LivingEntity.class))
            );
        }
    }

    private CuriosCompat() {
    }

    private static CuriosHandles resolveHandles() {
        if (!resolved) {
            synchronized (CuriosCompat.class) {
                if (!resolved) {
                    ModList modList = ModList.get();
                    if (modList != null && modList.isLoaded("curios")) {
                        try {
                            handles = CuriosHandles.resolve();
                            OalgoCraft.LOG.info("[oalgocraft] wired CuriosCompat to Curios 26.4");
                        } catch (Throwable t) {
                            OalgoCraft.LOG.warn("[oalgocraft] failed to wire Curios 26.4", t);
                        }
                    }
                    resolved = true;
                }
            }
        }
        return handles;
    }

    /**
     * Allocation-free tick hot-path variant of {@link #eject(ServerPlayer, Predicate, Consumer)}: removes every stack
     * whose resolved Age exceeds {@code playerAge} from active and cosmetic Curios slots without allocating per-tick
     * predicate or consumer lambdas.
     */
    public static boolean ejectLocked(
            ServerPlayer player, ItemAges ages, int playerAge, BiConsumer<ServerPlayer, ItemStack> drop) {
        if (player == null || ages == null || drop == null) return false;
        CuriosHandles h = resolveHandles();
        if (h == null) return false;
        try {
            Map<?, ?> curiosMap = getCuriosMap(h, player);
            if (curiosMap == null || curiosMap.isEmpty()) return false;
            boolean found = false;
            for (Object entry : curiosMap.values()) {
                if (entry == null) continue;
                Object active = h.getStacks().invokeExact(entry);
                if (active != null) {
                    found |= ejectDynamicHandlerLocked(
                            active, h.getSlots(), h.getStackInSlot(), h.extractItem(), h.setStackInSlot(),
                            player, ages, playerAge, drop);
                }
                if ((boolean) h.hasCosmetic().invokeExact(entry)) {
                    Object cosmetic = h.getCosmeticStacks().invokeExact(entry);
                    if (cosmetic != null) {
                        found |= ejectDynamicHandlerLocked(
                                cosmetic, h.getSlots(), h.getStackInSlot(), h.extractItem(), h.setStackInSlot(),
                                player, ages, playerAge, drop);
                    }
                }
            }
            return found;
        } catch (Throwable t) {
            OalgoCraft.LOG.warn("[oalgocraft] error scanning Curios slots for {}", player.getGameProfile().name(), t);
            return false;
        }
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
            Map<?, ?> curiosMap = getCuriosMap(h, player);
            if (curiosMap == null || curiosMap.isEmpty()) return false;
            boolean found = false;
            for (Object entry : curiosMap.values()) {
                if (entry == null) continue;
                Object active = h.getStacks().invokeExact(entry);
                if (active != null) {
                    found |= ejectDynamicHandler(active, h.getSlots(), h.getStackInSlot(), h.extractItem(), h.setStackInSlot(), locked, drop);
                }
                if ((boolean) h.hasCosmetic().invokeExact(entry)) {
                    Object cosmetic = h.getCosmeticStacks().invokeExact(entry);
                    if (cosmetic != null) {
                        found |= ejectDynamicHandler(cosmetic, h.getSlots(), h.getStackInSlot(), h.extractItem(), h.setStackInSlot(), locked, drop);
                    }
                }
            }
            return found;
        } catch (Throwable t) {
            OalgoCraft.LOG.warn("[oalgocraft] error scanning Curios slots for {}", player.getGameProfile().name(), t);
            return false;
        }
    }

    /** Captures a snapshot of every non-empty active and cosmetic Curios slot currently equipped by {@code player}. */
    public static List<CurioSlotSnapshot> snapshotEquipped(ServerPlayer player) {
        if (player == null) return List.of();
        CuriosHandles h = resolveHandles();
        if (h == null) return List.of();
        try {
            Map<?, ?> curiosMap = getCuriosMap(h, player);
            if (curiosMap == null || curiosMap.isEmpty()) return List.of();
            List<CurioSlotSnapshot> result = new ArrayList<>();
            for (Map.Entry<?, ?> e : curiosMap.entrySet()) {
                if (!(e.getKey() instanceof String slotId) || e.getValue() == null) continue;
                Object stacksHandler = e.getValue();
                snapshotHandler(h, slotId, false, h.getStacks().invokeExact(stacksHandler), result);
                if ((boolean) h.hasCosmetic().invokeExact(stacksHandler)) {
                    snapshotHandler(h, slotId, true, h.getCosmeticStacks().invokeExact(stacksHandler), result);
                }
            }
            return result;
        } catch (Throwable t) {
            OalgoCraft.LOG.warn("[oalgocraft] error snapshotting Curios slots for {}", player.getGameProfile().name(), t);
            return List.of();
        }
    }

    private static void snapshotHandler(
            CuriosHandles h, String slotId, boolean cosmetic, Object dynHandler, List<CurioSlotSnapshot> out
    ) throws Throwable {
        if (dynHandler == null) return;
        int slots = (int) h.getSlots().invokeExact(dynHandler);
        for (int i = 0; i < slots; i++) {
            Object stackObj = h.getStackInSlot().invokeExact(dynHandler, i);
            if (stackObj instanceof ItemStack stack && !stack.isEmpty()) {
                out.add(new CurioSlotSnapshot(slotId, i, cosmetic, stack.copy()));
            }
        }
    }

    /**
     * Attempts to place {@code stack} into the exact Curios slot {@code (slotId, slotIndex, cosmetic)}.
     * If the slot is occupied by a removable stack, swaps it and returns the displaced copy in {@link SlotPlaceOutcome}.
     */
    public static SlotPlaceOutcome tryPlaceInSlot(
            ServerPlayer player, String slotId, int slotIndex, boolean cosmetic, ItemStack stack
    ) {
        if (player == null || slotId == null || slotIndex < 0 || stack == null || stack.isEmpty()) {
            return SlotPlaceOutcome.SKIPPED_EMPTY;
        }
        CuriosHandles h = resolveHandles();
        if (h == null) return SlotPlaceOutcome.SKIPPED_EMPTY;
        try {
            Map<?, ?> curiosMap = getCuriosMap(h, player);
            if (curiosMap == null) return SlotPlaceOutcome.SKIPPED_EMPTY;
            Object stacksHandler = curiosMap.get(slotId);
            if (stacksHandler == null) return SlotPlaceOutcome.SKIPPED_EMPTY;
            if (cosmetic && !(boolean) h.hasCosmetic().invokeExact(stacksHandler)) {
                return SlotPlaceOutcome.SKIPPED_EMPTY;
            }
            Object dynHandler = cosmetic
                    ? h.getCosmeticStacks().invokeExact(stacksHandler)
                    : h.getStacks().invokeExact(stacksHandler);
            if (dynHandler == null) return SlotPlaceOutcome.SKIPPED_EMPTY;
            int slots = (int) h.getSlots().invokeExact(dynHandler);
            if (slotIndex >= slots) return SlotPlaceOutcome.SKIPPED_EMPTY;

            boolean visible = isSlotVisible(h, stacksHandler, slotIndex);
            Object ctx = h.newSlotContext().invokeExact(slotId, (LivingEntity) player, slotIndex, cosmetic, visible);
            if (!(boolean) h.isStackValid().invokeExact(ctx, stack)) {
                return SlotPlaceOutcome.SKIPPED_EMPTY;
            }
            if (!cosmetic && !canEquipCurio(h, ctx, stack)) {
                return SlotPlaceOutcome.SKIPPED_EMPTY;
            }

            Object existingObj = h.getStackInSlot().invokeExact(dynHandler, slotIndex);
            ItemStack existing = existingObj instanceof ItemStack s ? s : ItemStack.EMPTY;
            if (existing.isEmpty()) {
                h.setStackInSlot().invokeExact(dynHandler, slotIndex, stack.copy());
                return SlotPlaceOutcome.PLACED_EMPTY;
            }
            if (!cosmetic && !canUnequipCurio(h, ctx, existing)) {
                return SlotPlaceOutcome.SKIPPED_EMPTY;
            }
            ItemStack displaced = existing.copy();
            h.setStackInSlot().invokeExact(dynHandler, slotIndex, stack.copy());
            return new SlotPlaceOutcome(PlaceResult.SWAPPED, displaced);
        } catch (Throwable t) {
            OalgoCraft.LOG.warn("[oalgocraft] error placing Curio into {}[{}] for {}", slotId, slotIndex, player.getGameProfile().name(), t);
            return SlotPlaceOutcome.SKIPPED_EMPTY;
        }
    }

    /**
     * Fallback for legacy gravestones or resized slot counts: equips {@code stack} into the first empty active Curios
     * slot that accepts it. Non-Curio items return {@code false} immediately without touching any slot.
     */
    public static boolean tryEquipFirstEmptySlot(ServerPlayer player, ItemStack stack) {
        if (player == null || stack == null || stack.isEmpty()) return false;
        CuriosHandles h = resolveHandles();
        if (h == null) return false;
        try {
            Object validTypesObj = h.getItemSlotTypes().invokeExact(stack, (LivingEntity) player);
            if (!(validTypesObj instanceof Map<?, ?> validTypes) || validTypes.isEmpty()) {
                return false;
            }
            Map<?, ?> curiosMap = getCuriosMap(h, player);
            if (curiosMap == null || curiosMap.isEmpty()) return false;
            for (Object key : validTypes.keySet()) {
                if (!(key instanceof String slotId)) continue;
                Object stacksHandler = curiosMap.get(slotId);
                if (stacksHandler == null) continue;
                Object dynHandler = h.getStacks().invokeExact(stacksHandler);
                if (dynHandler == null) continue;
                int slots = (int) h.getSlots().invokeExact(dynHandler);
                for (int i = 0; i < slots; i++) {
                    Object existingObj = h.getStackInSlot().invokeExact(dynHandler, i);
                    if (existingObj instanceof ItemStack existing && !existing.isEmpty()) continue;
                    boolean visible = isSlotVisible(h, stacksHandler, i);
                    Object ctx = h.newSlotContext().invokeExact(slotId, (LivingEntity) player, i, false, visible);
                    if (!(boolean) h.isStackValid().invokeExact(ctx, stack)) continue;
                    if (!canEquipCurio(h, ctx, stack)) continue;
                    h.setStackInSlot().invokeExact(dynHandler, i, stack.copy());
                    return true;
                }
            }
            return false;
        } catch (Throwable t) {
            OalgoCraft.LOG.warn("[oalgocraft] error auto-equipping Curio for {}", player.getGameProfile().name(), t);
            return false;
        }
    }

    private static Map<?, ?> getCuriosMap(CuriosHandles h, ServerPlayer player) throws Throwable {
        Object optInv = h.getCuriosInventory().invokeExact((LivingEntity) player);
        if (!(optInv instanceof Optional<?> opt) || opt.isEmpty()) return null;
        Object mapObj = h.getCurios().invokeExact(opt.get());
        return mapObj instanceof Map<?, ?> map ? map : null;
    }

    private static boolean isSlotVisible(CuriosHandles h, Object stacksHandler, int slotIndex) throws Throwable {
        Object rendersObj = h.getRenders().invokeExact(stacksHandler);
        if (rendersObj instanceof NonNullList<?> renders && slotIndex >= 0 && slotIndex < renders.size()) {
            Object val = renders.get(slotIndex);
            if (val instanceof Boolean b) return b;
        }
        return true;
    }

    private static boolean canEquipCurio(CuriosHandles h, Object ctx, ItemStack stack) throws Throwable {
        Object optObj = h.getCurio().invokeExact(stack);
        if (optObj instanceof Optional<?> opt && opt.isPresent()) {
            return (boolean) h.canEquip().invokeExact(opt.get(), ctx);
        }
        return true;
    }

    private static boolean canUnequipCurio(CuriosHandles h, Object ctx, ItemStack stack) throws Throwable {
        Object optObj = h.getCurio().invokeExact(stack);
        if (optObj instanceof Optional<?> opt && opt.isPresent()) {
            return (boolean) h.canUnequip().invokeExact(opt.get(), ctx);
        }
        return true;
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
                // Guard against read-only/custom handlers that ignore setStackInSlot so we never duplicate items.
                Object afterObj = getStackInSlot.invokeExact(handler, i);
                if (afterObj instanceof ItemStack after && !after.isEmpty()) {
                    continue;
                }
            }
            if (removed.isEmpty()) continue;
            drop.accept(removed);
            found = true;
        }
        return found;
    }

    private static boolean ejectDynamicHandlerLocked(
            Object handler,
            MethodHandle getSlots,
            MethodHandle getStackInSlot,
            MethodHandle extractItem,
            MethodHandle setStackInSlot,
            ServerPlayer player,
            ItemAges ages,
            int playerAge,
            BiConsumer<ServerPlayer, ItemStack> drop
    ) throws Throwable {
        int slots = (int) getSlots.invokeExact(handler);
        boolean found = false;
        for (int i = 0; i < slots; i++) {
            Object stackObj = getStackInSlot.invokeExact(handler, i);
            if (!(stackObj instanceof ItemStack stack) || stack.isEmpty() || ages.age(stack) <= playerAge) continue;
            Object extractedObj = extractItem.invokeExact(handler, i, stack.getCount(), false);
            ItemStack removed = extractedObj instanceof ItemStack s ? s : ItemStack.EMPTY;
            if (removed.isEmpty()) {
                removed = stack.copy();
                setStackInSlot.invokeExact(handler, i, ItemStack.EMPTY);
                Object afterObj = getStackInSlot.invokeExact(handler, i);
                if (afterObj instanceof ItemStack after && !after.isEmpty()) {
                    continue;
                }
            }
            if (removed.isEmpty()) continue;
            drop.accept(player, removed);
            found = true;
        }
        return found;
    }
}
