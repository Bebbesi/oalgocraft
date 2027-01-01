package com.oalgocraft.core.invview;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.core.HolderLookup;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.NbtAccounter;
import net.minecraft.nbt.NbtIo;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.util.ProblemReporter;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.entity.EntityEquipment;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.ItemStackWithSlot;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.level.storage.TagValueInput;
import net.minecraft.world.level.storage.TagValueOutput;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforge.transfer.item.ItemStacksResourceHandler;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Safe MC 26.4 offline playerdata loader &amp; atomic writer for Inv View.
 * <p>
 * Preserves the entire {@code <world>/playerdata/<uuid>.dat} {@link CompoundTag} and mutates only
 * {@code Inventory} + {@code equipment} (or {@code EnderItems}) on close. If the target player
 * reconnects while an admin has the offline menu open, edits are applied to the live
 * {@link ServerPlayer} instead of overwriting their saved file.
 */
public final class OfflinePlayerDataBridge {
    private static final Logger LOG = LoggerFactory.getLogger("oalgocraft.invview");

    public static final int MAIN_SLOTS = 36; // 0..35 (hotbar 0..8, main 9..35)
    public static final int ARMOR_HELMET_IDX = 36;
    public static final int ARMOR_CHEST_IDX = 37;
    public static final int ARMOR_LEGS_IDX = 38;
    public static final int ARMOR_BOOTS_IDX = 39;
    public static final int OFFHAND_IDX = 40;
    public static final int TOTAL_INV_SLOTS = 41;
    public static final int ENDER_CHEST_SLOTS = 27;

    private OfflinePlayerDataBridge() {
    }

    public static Path playerDataPath(MinecraftServer server, UUID playerUuid) {
        return server.getWorldPath(LevelResource.PLAYER_DATA_DIR).resolve(playerUuid.toString() + ".dat");
    }

    public static boolean hasOfflineData(MinecraftServer server, UUID playerUuid) {
        return Files.isRegularFile(playerDataPath(server, playerUuid));
    }

    public record LoadedOfflineInventory(CompoundTag rootTag, SimpleContainer container) {
    }

    public record OfflineCurioItem(String slotId, int slotIndex, boolean cosmetic, ItemStack stack) {
    }

    public record OfflinePlayerSnapshot(
            CompoundTag rootTag,
            SimpleContainer inventory,
            SimpleContainer enderChest,
            List<OfflineCurioItem> curios
    ) {
    }

    /**
     * Reads an offline player's {@code .dat} file once and extracts main inventory + equipment,
     * Ender Chest, and Curios attachment items ({@code neoforge:attachments -> curios:inventory}).
     */
    public static Optional<OfflinePlayerSnapshot> loadOfflineSnapshot(MinecraftServer server, UUID playerUuid) {
        Path datPath = playerDataPath(server, playerUuid);
        if (!Files.isRegularFile(datPath)) {
            return Optional.empty();
        }
        try {
            CompoundTag root = NbtIo.readCompressed(datPath, NbtAccounter.unlimitedHeap());
            HolderLookup.Provider registries = server.registryAccess();
            ValueInput input = TagValueInput.create(ProblemReporter.DISCARDING, registries, root);

            SimpleContainer inv = new SimpleContainer(TOTAL_INV_SLOTS);
            for (ItemStackWithSlot entry : input.listOrEmpty("Inventory", ItemStackWithSlot.CODEC)) {
                int slot = entry.slot();
                if (slot >= 0 && slot < MAIN_SLOTS && !entry.stack().isEmpty()) {
                    inv.setItem(slot, entry.stack().copy());
                }
            }
            input.read("equipment", EntityEquipment.CODEC).ifPresent(eq -> {
                setIfNonEmpty(inv, ARMOR_HELMET_IDX, eq.get(EquipmentSlot.HEAD));
                setIfNonEmpty(inv, ARMOR_CHEST_IDX, eq.get(EquipmentSlot.CHEST));
                setIfNonEmpty(inv, ARMOR_LEGS_IDX, eq.get(EquipmentSlot.LEGS));
                setIfNonEmpty(inv, ARMOR_BOOTS_IDX, eq.get(EquipmentSlot.FEET));
                setIfNonEmpty(inv, OFFHAND_IDX, eq.get(EquipmentSlot.OFFHAND));
            });

            SimpleContainer ender = new SimpleContainer(ENDER_CHEST_SLOTS);
            for (ItemStackWithSlot entry : input.listOrEmpty("EnderItems", ItemStackWithSlot.CODEC)) {
                int slot = entry.slot();
                if (slot >= 0 && slot < ENDER_CHEST_SLOTS && !entry.stack().isEmpty()) {
                    ender.setItem(slot, entry.stack().copy());
                }
            }

            List<OfflineCurioItem> curios = parseOfflineCurios(input);
            return Optional.of(new OfflinePlayerSnapshot(root, inv, ender, curios));
        } catch (IOException | RuntimeException e) {
            LOG.warn("[oalgocraft-invview] Failed to load offline snapshot for {}: {}", playerUuid, e.toString());
            return Optional.empty();
        }
    }

    /**
     * Parses Curios items from an offline player's root NBT ({@code neoforge:attachments -> curios:inventory}).
     */
    public static List<OfflineCurioItem> loadOfflineCurios(MinecraftServer server, UUID playerUuid) {
        Path datPath = playerDataPath(server, playerUuid);
        if (!Files.isRegularFile(datPath)) {
            return List.of();
        }
        try {
            CompoundTag root = NbtIo.readCompressed(datPath, NbtAccounter.unlimitedHeap());
            ValueInput input = TagValueInput.create(ProblemReporter.DISCARDING, server.registryAccess(), root);
            return parseOfflineCurios(input);
        } catch (IOException | RuntimeException e) {
            LOG.warn("[oalgocraft-invview] Failed to load offline curios for {}: {}", playerUuid, e.toString());
            return List.of();
        }
    }

    private static List<OfflineCurioItem> parseOfflineCurios(ValueInput rootInput) {
        Optional<ValueInput> attachmentsOpt = rootInput.child("neoforge:attachments");
        if (attachmentsOpt.isEmpty()) {
            return List.of();
        }
        Optional<ValueInput> curiosInvOpt = attachmentsOpt.get().child("curios:inventory");
        if (curiosInvOpt.isEmpty()) {
            return List.of();
        }
        List<OfflineCurioItem> result = new ArrayList<>();
        for (ValueInput entry : curiosInvOpt.get().childrenListOrEmpty("Curios")) {
            for (String slotId : entry.keySet()) {
                if (slotId == null || slotId.isEmpty()) {
                    continue;
                }
                ValueInput slotHandlerInput = entry.childOrEmpty(slotId);
                slotHandlerInput.child("Stacks").ifPresent(stacksIn ->
                        readCuriosResourceHandler(slotId, false, stacksIn, result));
                slotHandlerInput.child("Cosmetics").ifPresent(cosmeticsIn ->
                        readCuriosResourceHandler(slotId, true, cosmeticsIn, result));
            }
        }
        return result;
    }

    private static void readCuriosResourceHandler(
            String slotId,
            boolean cosmetic,
            ValueInput handlerInput,
            List<OfflineCurioItem> out
    ) {
        try {
            ItemStacksResourceHandler handler = new ItemStacksResourceHandler(0);
            handler.deserialize(handlerInput);
            int size = handler.size();
            for (int i = 0; i < size; i++) {
                ItemResource resource = handler.getResource(i);
                int amount = handler.getAmountAsInt(i);
                if (!resource.isEmpty() && amount > 0) {
                    ItemStack stack = resource.toStack(amount);
                    if (!stack.isEmpty()) {
                        out.add(new OfflineCurioItem(slotId, i, cosmetic, stack));
                    }
                }
            }
        } catch (RuntimeException e) {
            LOG.debug("[oalgocraft-invview] Skipping unreadable offline Curios handler {} (cosmetic={}): {}",
                    slotId, cosmetic, e.toString());
        }
    }

    public static Optional<LoadedOfflineInventory> loadOfflineInventory(MinecraftServer server, UUID playerUuid) {
        Path datPath = playerDataPath(server, playerUuid);
        if (!Files.isRegularFile(datPath)) {
            return Optional.empty();
        }
        try {
            CompoundTag root = NbtIo.readCompressed(datPath, NbtAccounter.unlimitedHeap());
            SimpleContainer container = new SimpleContainer(TOTAL_INV_SLOTS);
            ValueInput input = TagValueInput.create(ProblemReporter.DISCARDING, server.registryAccess(), root);
            for (ItemStackWithSlot entry : input.listOrEmpty("Inventory", ItemStackWithSlot.CODEC)) {
                int slot = entry.slot();
                if (slot >= 0 && slot < MAIN_SLOTS && !entry.stack().isEmpty()) {
                    container.setItem(slot, entry.stack().copy());
                }
            }
            input.read("equipment", EntityEquipment.CODEC).ifPresent(eq -> {
                setIfNonEmpty(container, ARMOR_HELMET_IDX, eq.get(EquipmentSlot.HEAD));
                setIfNonEmpty(container, ARMOR_CHEST_IDX, eq.get(EquipmentSlot.CHEST));
                setIfNonEmpty(container, ARMOR_LEGS_IDX, eq.get(EquipmentSlot.LEGS));
                setIfNonEmpty(container, ARMOR_BOOTS_IDX, eq.get(EquipmentSlot.FEET));
                setIfNonEmpty(container, OFFHAND_IDX, eq.get(EquipmentSlot.OFFHAND));
            });
            return Optional.of(new LoadedOfflineInventory(root, container));
        } catch (IOException | RuntimeException e) {
            LOG.warn("[oalgocraft-invview] Failed to load offline inventory for {}: {}", playerUuid, e.toString());
            return Optional.empty();
        }
    }

    public static void saveOfflineInventory(
            MinecraftServer server,
            UUID playerUuid,
            CompoundTag preservedRoot,
            SimpleContainer container
    ) {
        ServerPlayer nowOnline = server.getPlayerList().getPlayer(playerUuid);
        if (nowOnline != null) {
            Inventory inv = nowOnline.getInventory();
            for (int i = 0; i < MAIN_SLOTS; i++) {
                inv.setItem(i, container.getItem(i).copy());
            }
            nowOnline.setItemSlot(EquipmentSlot.HEAD, container.getItem(ARMOR_HELMET_IDX).copy());
            nowOnline.setItemSlot(EquipmentSlot.CHEST, container.getItem(ARMOR_CHEST_IDX).copy());
            nowOnline.setItemSlot(EquipmentSlot.LEGS, container.getItem(ARMOR_LEGS_IDX).copy());
            nowOnline.setItemSlot(EquipmentSlot.FEET, container.getItem(ARMOR_BOOTS_IDX).copy());
            nowOnline.setItemSlot(EquipmentSlot.OFFHAND, container.getItem(OFFHAND_IDX).copy());
            inv.setChanged();
            nowOnline.inventoryMenu.broadcastChanges();
            return;
        }

        try {
            TagValueOutput out = TagValueOutput.createWithContext(ProblemReporter.DISCARDING, server.registryAccess());
            ValueOutput.TypedOutputList<ItemStackWithSlot> invList = out.list("Inventory", ItemStackWithSlot.CODEC);
            for (int i = 0; i < MAIN_SLOTS; i++) {
                ItemStack st = container.getItem(i);
                if (!st.isEmpty()) {
                    invList.add(new ItemStackWithSlot(i, st.copy()));
                }
            }
            EntityEquipment eq = new EntityEquipment();
            putEqIfNonEmpty(eq, EquipmentSlot.HEAD, container.getItem(ARMOR_HELMET_IDX));
            putEqIfNonEmpty(eq, EquipmentSlot.CHEST, container.getItem(ARMOR_CHEST_IDX));
            putEqIfNonEmpty(eq, EquipmentSlot.LEGS, container.getItem(ARMOR_LEGS_IDX));
            putEqIfNonEmpty(eq, EquipmentSlot.FEET, container.getItem(ARMOR_BOOTS_IDX));
            putEqIfNonEmpty(eq, EquipmentSlot.OFFHAND, container.getItem(OFFHAND_IDX));
            if (!eq.isEmpty()) {
                out.store("equipment", EntityEquipment.CODEC, eq);
            }

            CompoundTag patch = out.buildResult();
            CompoundTag updated = preservedRoot.copy();
            if (patch.contains("Inventory")) {
                updated.put("Inventory", patch.get("Inventory").copy());
            } else {
                updated.put("Inventory", new ListTag());
            }
            if (patch.contains("equipment")) {
                updated.put("equipment", patch.get("equipment").copy());
            } else {
                updated.remove("equipment");
            }
            writeAtomically(playerDataPath(server, playerUuid), updated);
        } catch (IOException | RuntimeException e) {
            LOG.error("[oalgocraft-invview] Failed to save offline inventory for {}: {}", playerUuid, e.toString());
        }
    }

    public static Optional<LoadedOfflineInventory> loadOfflineEnderChest(MinecraftServer server, UUID playerUuid) {
        Path datPath = playerDataPath(server, playerUuid);
        if (!Files.isRegularFile(datPath)) {
            return Optional.empty();
        }
        try {
            CompoundTag root = NbtIo.readCompressed(datPath, NbtAccounter.unlimitedHeap());
            SimpleContainer container = new SimpleContainer(ENDER_CHEST_SLOTS);
            ValueInput input = TagValueInput.create(ProblemReporter.DISCARDING, server.registryAccess(), root);
            for (ItemStackWithSlot entry : input.listOrEmpty("EnderItems", ItemStackWithSlot.CODEC)) {
                int slot = entry.slot();
                if (slot >= 0 && slot < ENDER_CHEST_SLOTS && !entry.stack().isEmpty()) {
                    container.setItem(slot, entry.stack().copy());
                }
            }
            return Optional.of(new LoadedOfflineInventory(root, container));
        } catch (IOException | RuntimeException e) {
            LOG.warn("[oalgocraft-invview] Failed to load offline ender chest for {}: {}", playerUuid, e.toString());
            return Optional.empty();
        }
    }

    public static void saveOfflineEnderChest(
            MinecraftServer server,
            UUID playerUuid,
            CompoundTag preservedRoot,
            SimpleContainer container
    ) {
        ServerPlayer nowOnline = server.getPlayerList().getPlayer(playerUuid);
        if (nowOnline != null) {
            var ec = nowOnline.getEnderChestInventory();
            for (int i = 0; i < ENDER_CHEST_SLOTS; i++) {
                ec.setItem(i, container.getItem(i).copy());
            }
            ec.setChanged();
            return;
        }

        try {
            TagValueOutput out = TagValueOutput.createWithContext(ProblemReporter.DISCARDING, server.registryAccess());
            ValueOutput.TypedOutputList<ItemStackWithSlot> list = out.list("EnderItems", ItemStackWithSlot.CODEC);
            for (int i = 0; i < ENDER_CHEST_SLOTS; i++) {
                ItemStack st = container.getItem(i);
                if (!st.isEmpty()) {
                    list.add(new ItemStackWithSlot(i, st.copy()));
                }
            }
            CompoundTag patch = out.buildResult();
            CompoundTag updated = preservedRoot.copy();
            if (patch.contains("EnderItems")) {
                updated.put("EnderItems", patch.get("EnderItems").copy());
            } else {
                updated.put("EnderItems", new ListTag());
            }
            writeAtomically(playerDataPath(server, playerUuid), updated);
        } catch (IOException | RuntimeException e) {
            LOG.error("[oalgocraft-invview] Failed to save offline ender chest for {}: {}", playerUuid, e.toString());
        }
    }

    private static void setIfNonEmpty(SimpleContainer c, int slot, ItemStack stack) {
        if (stack != null && !stack.isEmpty()) {
            c.setItem(slot, stack.copy());
        }
    }

    private static void putEqIfNonEmpty(EntityEquipment eq, EquipmentSlot slot, ItemStack stack) {
        if (stack != null && !stack.isEmpty()) {
            eq.set(slot, stack.copy());
        }
    }

    private static void writeAtomically(Path target, CompoundTag tag) throws IOException {
        Path parent = target.getParent();
        if (parent != null) {
            Files.createDirectories(parent);
        }
        Path tmp = target.resolveSibling(target.getFileName().toString() + ".invview.tmp");
        NbtIo.writeCompressed(tag, tmp);
        try {
            Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (IOException atomicUnsupported) {
            Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
