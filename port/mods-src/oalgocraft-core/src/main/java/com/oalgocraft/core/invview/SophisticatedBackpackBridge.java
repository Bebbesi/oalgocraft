package com.oalgocraft.core.invview;

import com.oalgocraft.core.compat.CuriosCompat;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.UUID;
import javax.annotation.Nullable;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.Container;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.saveddata.SavedData;
import net.neoforged.fml.ModList;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Soft-dependency reflection/{@link MethodHandle} bridge to Sophisticated Backpacks on MC 26.4.
 * <p>
 * Bypasses {@code BackpackContext$AnotherPlayer.canInteractWith}'s 4-block interaction range check
 * by accessing {@code BackpackWrapper.fromStack(stack).getInventoryHandler()} directly and persisting
 * changes through {@code wrapper.markBackpackContentsChanged()} and {@code BackpackStorage.get().setDirty()}.
 * <p>
 * Safe no-op when {@code sophisticatedbackpacks} is not loaded (or in pure-Java unit tests).
 */
public final class SophisticatedBackpackBridge {
    private static final Logger LOG = LoggerFactory.getLogger("oalgocraft.invview");
    public static final String MOD_ID = "sophisticatedbackpacks";

    private static volatile boolean resolved;
    private static volatile BackpackHandles handles;

    public record DiscoveredBackpack(
            int index,
            String locationLabel,
            ItemStack stack,
            int slotCount,
            int usedSlots
    ) {
    }

    public interface BackpackInventoryHandle {
        int getSlotCount();

        int countUsedSlots();

        ItemStack getItem(int slot);

        void setItem(int slot, ItemStack stack);

        int getSlotLimit(int slot);

        boolean isItemValid(int slot, ItemStack stack);

        void markDirty();
    }

    private record BackpackHandles(
            Class<?> backpackItemClass,
            MethodHandle wrapperFromStack,
            MethodHandle getInventoryHandler,
            MethodHandle markBackpackContentsChanged,
            MethodHandle storageGet,
            MethodHandle handlerSize,
            MethodHandle handlerGetStackInSlot,
            MethodHandle handlerSetStackInSlot,
            MethodHandle handlerGetInternalSlotLimit,
            MethodHandle handlerIsItemValid,
            MethodHandle handlerSaveInventory
    ) {
        static BackpackHandles resolve() throws ReflectiveOperationException {
            MethodHandles.Lookup lookup = MethodHandles.publicLookup();
            Class<?> backpackItemCls = Class.forName("net.p3pp3rf1y.sophisticatedbackpacks.backpack.BackpackItem");
            Class<?> backpackWrapperCls = Class.forName("net.p3pp3rf1y.sophisticatedbackpacks.backpack.wrapper.BackpackWrapper");
            Class<?> iBackpackWrapperCls = Class.forName("net.p3pp3rf1y.sophisticatedbackpacks.backpack.wrapper.IBackpackWrapper");
            Class<?> iStorageWrapperCls = Class.forName("net.p3pp3rf1y.sophisticatedcore.api.IStorageWrapper");
            Class<?> backpackStorageCls = Class.forName("net.p3pp3rf1y.sophisticatedbackpacks.backpack.BackpackStorage");
            Class<?> invHandlerCls = Class.forName("net.p3pp3rf1y.sophisticatedcore.inventory.InventoryHandler");

            return new BackpackHandles(
                    backpackItemCls,
                    lookup.unreflect(backpackWrapperCls.getMethod("fromStack", ItemStack.class))
                            .asType(MethodType.methodType(Object.class, ItemStack.class)),
                    lookup.unreflect(iStorageWrapperCls.getMethod("getInventoryHandler"))
                            .asType(MethodType.methodType(Object.class, Object.class)),
                    lookup.unreflect(iBackpackWrapperCls.getMethod("markBackpackContentsChanged"))
                            .asType(MethodType.methodType(void.class, Object.class)),
                    lookup.unreflect(backpackStorageCls.getMethod("get"))
                            .asType(MethodType.methodType(Object.class)),
                    lookup.unreflect(invHandlerCls.getMethod("size"))
                            .asType(MethodType.methodType(int.class, Object.class)),
                    lookup.unreflect(invHandlerCls.getMethod("getStackInSlot", int.class))
                            .asType(MethodType.methodType(ItemStack.class, Object.class, int.class)),
                    lookup.unreflect(invHandlerCls.getMethod("setStackInSlot", int.class, ItemStack.class))
                            .asType(MethodType.methodType(void.class, Object.class, int.class, ItemStack.class)),
                    lookup.unreflect(invHandlerCls.getMethod("getInternalSlotLimit", int.class))
                            .asType(MethodType.methodType(int.class, Object.class, int.class)),
                    lookup.unreflect(invHandlerCls.getMethod("isItemValid", int.class, ItemStack.class))
                            .asType(MethodType.methodType(boolean.class, Object.class, int.class, ItemStack.class)),
                    lookup.unreflect(invHandlerCls.getMethod("saveInventory"))
                            .asType(MethodType.methodType(void.class, Object.class))
            );
        }
    }

    private SophisticatedBackpackBridge() {
    }

    private static BackpackHandles resolveHandles() {
        if (!resolved) {
            synchronized (SophisticatedBackpackBridge.class) {
                if (!resolved) {
                    ModList modList = ModList.get();
                    if (modList != null && modList.isLoaded(MOD_ID)) {
                        try {
                            handles = BackpackHandles.resolve();
                            LOG.info("[oalgocraft-invview] Wired SophisticatedBackpackBridge to Sophisticated Backpacks 26.4");
                        } catch (Throwable t) {
                            LOG.warn("[oalgocraft-invview] Failed to wire Sophisticated Backpacks 26.4", t);
                        }
                    }
                    resolved = true;
                }
            }
        }
        return handles;
    }

    public static boolean isAvailable() {
        return resolveHandles() != null;
    }

    /**
     * Pure-Java item ID predicate for Sophisticated Backpacks items (used as fallback and in unit tests).
     */
    public static boolean isBackpackItemId(@Nullable String namespace, @Nullable String path) {
        if (namespace == null || path == null) {
            return false;
        }
        return MOD_ID.equals(namespace) && path.toLowerCase(Locale.ROOT).contains("backpack");
    }

    /**
     * Returns {@code true} if {@code stack} is a Sophisticated Backpack item.
     */
    public static boolean isBackpackStack(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        BackpackHandles h = resolveHandles();
        if (h != null && h.backpackItemClass().isInstance(stack.getItem())) {
            return true;
        }
        try {
            Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
            return key != null && isBackpackItemId(key.getNamespace(), key.getPath());
        } catch (Throwable ignored) {
            return false;
        }
    }

    /**
     * Scans all Sophisticated Backpacks belonging to an online or offline player in priority order:
     * <ol>
     *   <li>Curios slots (live when online; {@code neoforge:attachments -> curios:inventory} when offline)</li>
     *   <li>Armor (Chestplate first, then Helmet/Leggings/Boots)</li>
     *   <li>Offhand</li>
     *   <li>Main inventory + hotbar ({@code 0..35})</li>
     *   <li>Ender Chest ({@code 0..26})</li>
     * </ol>
     */
    public static List<DiscoveredBackpack> discoverBackpacks(
            @Nullable MinecraftServer server,
            @Nullable ServerPlayer online,
            @Nullable UUID targetId,
            @Nullable String targetName
    ) {
        if (!isAvailable() || (online == null && (server == null || targetId == null))) {
            return List.of();
        }
        List<DiscoveredBackpack> found = new ArrayList<>();
        if (online != null) {
            discoverOnline(online, found);
        } else {
            discoverOffline(server, targetId, found);
        }
        return found;
    }

    private static void discoverOnline(ServerPlayer online, List<DiscoveredBackpack> out) {
        // 1. Curios slots
        for (CuriosCompat.CurioSlotSnapshot snap : CuriosCompat.snapshotEquipped(online)) {
            if (isBackpackStack(snap.stack())) {
                addDiscovered(out, formatCuriosLabel(snap.slotId(), snap.slotIndex(), snap.cosmetic()), snap.stack());
            }
        }
        // 2. Armor (Chestplate first)
        checkSlot(out, "[Chestplate]", online.getItemBySlot(EquipmentSlot.CHEST));
        checkSlot(out, "[Helmet]", online.getItemBySlot(EquipmentSlot.HEAD));
        checkSlot(out, "[Leggings]", online.getItemBySlot(EquipmentSlot.LEGS));
        checkSlot(out, "[Boots]", online.getItemBySlot(EquipmentSlot.FEET));
        // 3. Offhand
        checkSlot(out, "[Offhand]", online.getItemBySlot(EquipmentSlot.OFFHAND));
        // 4. Main inventory + hotbar (0..35)
        var inv = online.getInventory();
        for (int i = 0; i < OfflinePlayerDataBridge.MAIN_SLOTS; i++) {
            ItemStack st = inv.getItem(i);
            if (isBackpackStack(st)) {
                addDiscovered(out, formatInventoryLabel(i), st);
            }
        }
        // 5. Ender Chest (0..26)
        Container ec = online.getEnderChestInventory();
        for (int i = 0; i < ec.getContainerSize(); i++) {
            ItemStack st = ec.getItem(i);
            if (isBackpackStack(st)) {
                addDiscovered(out, "[Ender Chest #" + (i + 1) + "]", st);
            }
        }
    }

    private static void discoverOffline(MinecraftServer server, UUID targetId, List<DiscoveredBackpack> out) {
        Optional<OfflinePlayerDataBridge.OfflinePlayerSnapshot> snapOpt =
                OfflinePlayerDataBridge.loadOfflineSnapshot(server, targetId);
        if (snapOpt.isEmpty()) {
            return;
        }
        OfflinePlayerDataBridge.OfflinePlayerSnapshot snap = snapOpt.get();
        // 1. Offline Curios
        for (OfflinePlayerDataBridge.OfflineCurioItem curio : snap.curios()) {
            if (isBackpackStack(curio.stack())) {
                addDiscovered(out, formatCuriosLabel(curio.slotId(), curio.slotIndex(), curio.cosmetic()), curio.stack());
            }
        }
        // 2. Armor (Chestplate first)
        Container inv = snap.inventory();
        checkSlot(out, "[Chestplate]", inv.getItem(OfflinePlayerDataBridge.ARMOR_CHEST_IDX));
        checkSlot(out, "[Helmet]", inv.getItem(OfflinePlayerDataBridge.ARMOR_HELMET_IDX));
        checkSlot(out, "[Leggings]", inv.getItem(OfflinePlayerDataBridge.ARMOR_LEGS_IDX));
        checkSlot(out, "[Boots]", inv.getItem(OfflinePlayerDataBridge.ARMOR_BOOTS_IDX));
        // 3. Offhand
        checkSlot(out, "[Offhand]", inv.getItem(OfflinePlayerDataBridge.OFFHAND_IDX));
        // 4. Main inventory + hotbar (0..35)
        for (int i = 0; i < OfflinePlayerDataBridge.MAIN_SLOTS; i++) {
            ItemStack st = inv.getItem(i);
            if (isBackpackStack(st)) {
                addDiscovered(out, formatInventoryLabel(i), st);
            }
        }
        // 5. Ender Chest (0..26)
        Container ec = snap.enderChest();
        for (int i = 0; i < ec.getContainerSize(); i++) {
            ItemStack st = ec.getItem(i);
            if (isBackpackStack(st)) {
                addDiscovered(out, "[Ender Chest #" + (i + 1) + "]", st);
            }
        }
    }

    private static void checkSlot(List<DiscoveredBackpack> out, String label, ItemStack stack) {
        if (isBackpackStack(stack)) {
            addDiscovered(out, label, stack);
        }
    }

    private static void addDiscovered(List<DiscoveredBackpack> out, String label, ItemStack stack) {
        int slotCount = 0;
        int usedSlots = 0;
        Optional<BackpackInventoryHandle> handleOpt = openBackpackInventory(stack);
        if (handleOpt.isPresent()) {
            BackpackInventoryHandle h = handleOpt.get();
            slotCount = h.getSlotCount();
            usedSlots = h.countUsedSlots();
        }
        out.add(new DiscoveredBackpack(out.size() + 1, label, stack, slotCount, usedSlots));
    }

    public static String formatCuriosLabel(String slotId, int slotIndex, boolean cosmetic) {
        StringBuilder sb = new StringBuilder("[Curios: ").append(slotId);
        if (slotIndex > 0) {
            sb.append(" #").append(slotIndex + 1);
        }
        if (cosmetic) {
            sb.append(" (cosmetic)");
        }
        sb.append(']');
        return sb.toString();
    }

    public static String formatInventoryLabel(int invSlot) {
        if (invSlot >= 0 && invSlot < 9) {
            return "[Hotbar #" + (invSlot + 1) + "]";
        }
        return "[Inv #" + invSlot + "]";
    }

    /**
     * Opens a live, distance-independent handle to a Sophisticated Backpack's {@code InventoryHandler}.
     * Returns {@link Optional#empty()} if Sophisticated Backpacks is not loaded or {@code stack} is invalid.
     */
    public static Optional<BackpackInventoryHandle> openBackpackInventory(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return Optional.empty();
        }
        BackpackHandles h = resolveHandles();
        if (h == null || !isBackpackStack(stack)) {
            return Optional.empty();
        }
        try {
            Object wrapper = h.wrapperFromStack().invokeExact(stack);
            if (wrapper == null) {
                return Optional.empty();
            }
            Object invHandler = h.getInventoryHandler().invokeExact(wrapper);
            if (invHandler == null) {
                return Optional.empty();
            }
            return Optional.of(new LiveBackpackInventoryHandle(h, wrapper, invHandler));
        } catch (Throwable t) {
            LOG.warn("[oalgocraft-invview] Failed to open Sophisticated Backpack inventory: {}", t.toString());
            return Optional.empty();
        }
    }

    private static final class LiveBackpackInventoryHandle implements BackpackInventoryHandle {
        private final BackpackHandles h;
        private final Object wrapper;
        private final Object invHandler;

        LiveBackpackInventoryHandle(BackpackHandles h, Object wrapper, Object invHandler) {
            this.h = h;
            this.wrapper = wrapper;
            this.invHandler = invHandler;
        }

        @Override
        public int getSlotCount() {
            try {
                return (int) h.handlerSize().invokeExact(invHandler);
            } catch (Throwable t) {
                LOG.warn("[oalgocraft-invview] Failed to read backpack slot count: {}", t.toString());
                return 0;
            }
        }

        @Override
        public int countUsedSlots() {
            int count = getSlotCount();
            int used = 0;
            for (int i = 0; i < count; i++) {
                if (!getItem(i).isEmpty()) {
                    used++;
                }
            }
            return used;
        }

        @Override
        public ItemStack getItem(int slot) {
            if (slot < 0 || slot >= getSlotCount()) {
                return ItemStack.EMPTY;
            }
            try {
                ItemStack stack = (ItemStack) h.handlerGetStackInSlot().invokeExact(invHandler, slot);
                return stack == null ? ItemStack.EMPTY : stack;
            } catch (Throwable t) {
                LOG.warn("[oalgocraft-invview] Failed to read backpack slot {}: {}", slot, t.toString());
                return ItemStack.EMPTY;
            }
        }

        @Override
        public void setItem(int slot, ItemStack stack) {
            if (slot < 0 || slot >= getSlotCount()) {
                return;
            }
            ItemStack safe = stack == null ? ItemStack.EMPTY : stack;
            try {
                h.handlerSetStackInSlot().invokeExact(invHandler, slot, safe);
                markDirty();
            } catch (Throwable t) {
                LOG.warn("[oalgocraft-invview] Failed to write backpack slot {}: {}", slot, t.toString());
            }
        }

        @Override
        public int getSlotLimit(int slot) {
            if (slot < 0 || slot >= getSlotCount()) {
                return 64;
            }
            try {
                int limit = (int) h.handlerGetInternalSlotLimit().invokeExact(invHandler, slot);
                return limit > 0 ? limit : 64;
            } catch (Throwable t) {
                return 64;
            }
        }

        @Override
        public boolean isItemValid(int slot, ItemStack stack) {
            if (slot < 0 || slot >= getSlotCount()) {
                return false;
            }
            if (stack == null || stack.isEmpty()) {
                return true;
            }
            try {
                return (boolean) h.handlerIsItemValid().invokeExact(invHandler, slot, stack);
            } catch (Throwable t) {
                return true;
            }
        }

        @Override
        public void markDirty() {
            try {
                h.handlerSaveInventory().invokeExact(invHandler);
            } catch (Throwable t) {
                LOG.debug("[oalgocraft-invview] saveInventory() warning: {}", t.toString());
            }
            try {
                h.markBackpackContentsChanged().invokeExact(wrapper);
            } catch (Throwable t) {
                LOG.debug("[oalgocraft-invview] markBackpackContentsChanged() warning: {}", t.toString());
            }
            try {
                Object storage = h.storageGet().invokeExact();
                if (storage instanceof SavedData savedData) {
                    savedData.setDirty();
                }
            } catch (Throwable t) {
                LOG.warn("[oalgocraft-invview] BackpackStorage.get().setDirty() failed: {}", t.toString());
            }
        }
    }
}
