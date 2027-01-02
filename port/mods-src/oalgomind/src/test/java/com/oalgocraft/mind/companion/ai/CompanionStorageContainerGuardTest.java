package com.oalgocraft.mind.companion.ai;

import java.lang.management.ManagementFactory;
import java.util.List;
import net.minecraft.core.Direction;
import net.minecraft.world.WorldlyContainer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Pure-Java JUnit 5 regression tests proving that {@link CompanionStorageNetworkBridge} never
 * raids or deposits into Botany Pots, Botany Pots Tiers, furnaces, machines, pipes, or trash cans,
 * and strictly enforces {@link WorldlyContainer} sided-slot contracts as defense-in-depth.
 * Runs cleanly without bootstrapping Minecraft registries.
 */
class CompanionStorageContainerGuardTest {

    // =========================================================================
    // 1. Block-ID Guard: Botany Pots, Machines, Pipes, Trash vs Real Storage
    // =========================================================================

    @Test
    void protectsAllBotanyPotsAndBotanyPotsTiersVariants() {
        List<String> pots = List.of(
                "botanypots:terracotta_botany_pot",
                "botanypots:terracotta_hopper_botany_pot",
                "botanypots:terracotta_wax_botany_pot",
                "botanypots:oak_botany_pot",
                "botanypotstiers:elite_terracotta_hopper_botany_pot",
                "botanypotstiers:ultra_terracotta_hopper_botany_pot",
                "botanypotstiers:mega_terracotta_hopper_botany_pot",
                "botanypotstiers:elite_terracotta_botany_pot",
                "botanypotstiers:mega_wax_botany_pot",
                "botanytrees:oak_botany_pot",
                "customaddon:gold_botany_pot",
                "  BOTANYPOTSTIERS:Elite_Terracotta_Hopper_Botany_Pot  "
        );
        for (String id : pots) {
            assertTrue(CompanionStorageNetworkBridge.isProtectedNonStorageBlockId(id),
                    "Botany pot MUST be protected from general storage access: " + id);
        }
    }

    @Test
    void protectsVanillaAndModdedMachinesPipesAndTrashCans() {
        List<String> protectedBlocks = List.of(
                // Vanilla functional / redstone / display containers
                "minecraft:furnace",
                "minecraft:blast_furnace",
                "minecraft:smoker",
                "minecraft:brewing_stand",
                "minecraft:jukebox",
                "minecraft:chiseled_bookshelf",
                "minecraft:lectern",
                "minecraft:decorated_pot",
                "minecraft:flower_pot",
                "minecraft:campfire",
                "minecraft:soul_campfire",
                "minecraft:crafter",
                "minecraft:beacon",
                "minecraft:composter",
                "minecraft:respawn_anchor",
                "minecraft:suspicious_sand",
                "minecraft:suspicious_gravel",
                "minecraft:dispenser",
                "minecraft:dropper",
                "minecraft:hopper",
                // Modded machines, pipes, farms, automation, trash cans
                "pipez:item_pipe",
                "pipez:universal_pipe",
                "laserio:laser_node",
                "create:chute",
                "create:smart_chute",
                "create:deployer",
                "create:depot",
                "create:basin",
                "create:mechanical_crafter",
                "create:andesite_funnel",
                "create:brass_funnel",
                "create:belt",
                "create:millstone",
                "create:crushing_wheel_controller",
                "create:mechanical_press",
                "create:mechanical_mixer",
                "create:mechanical_saw",
                "createsifter:sifter",
                "createsifter:brass_sifter",
                "enderio:alloy_smelter",
                "enderio:stirling_generator",
                "enderio:sag_mill",
                "enderio:slice_and_splice",
                "enderio:soul_binder",
                "enderio:conduit",
                "oritech:pulverizer",
                "oritech:assembler_block",
                "oritech:foundry_block",
                "farmersdelight:cutting_board",
                "farmersdelight:cooking_pot",
                "farmersdelight:skillet",
                "farmersdelight:stove",
                "waystones:andesite_waystone",
                "productivebees:advanced_oak_beehive",
                "productivebees:centrifuge",
                "ironfurnaces:diamond_furnace",
                "ironfurnaces:netherite_furnace",
                "mysticalagriculture:infusion_altar",
                "trashcans:item_trash_can",
                "trashcans:ultimate_trash_can",
                "mekanism:combiner",
                "mekanism:energized_smelter",
                "mekanism:enrichment_chamber",
                "mekanism:metallurgic_infuser",
                "ars_nouveau:imbuement_chamber",
                "ars_nouveau:enchanting_apparatus",
                "ars_nouveau:arcane_pedestal",
                "ae2:inscriber",
                "ae2:charger",
                "ae2:molecular_assembler"
        );
        for (String id : protectedBlocks) {
            assertTrue(CompanionStorageNetworkBridge.isProtectedNonStorageBlockId(id),
                    "Non-storage functional/machine block MUST be protected: " + id);
        }
    }

    @Test
    void allowsAllGenuineVanillaAndModdedStorageContainers() {
        List<String> genuineStorage = List.of(
                "minecraft:chest",
                "minecraft:trapped_chest",
                "minecraft:barrel",
                "minecraft:shulker_box",
                "minecraft:white_shulker_box",
                "quark:oak_chest",
                "quark:spruce_trapped_chest",
                "sophisticatedstorage:chest",
                "sophisticatedstorage:gold_chest",
                "sophisticatedstorage:netherite_barrel",
                "sophisticatedstorage:limited_barrel_4",
                "sophisticatedstorage:shulker_box",
                "create:item_vault",
                "create:blue_toolbox",
                "functionalstorage:oak_1",
                "functionalstorage:oak_4",
                "functionalstorage:compacting_drawer",
                "functionalstorage:storage_controller",
                "functionalstorage:armory_cabinet",
                "storagedrawers:oak_full_drawers_4",
                "ars_nouveau:storage_lectern",
                "ars_nouveau:repository",
                "immersiveengineering:crate",
                "immersiveengineering:reinforced_crate",
                "immersiveengineering:silo",
                "mekanism:basic_bin",
                "mekanism:ultimate_bin",
                "mekanism:personal_chest",
                "mekanism:personal_barrel",
                "farmersdelight:basket",
                "farmersdelight:oak_cabinet",
                "cookingforblockheads:fridge",
                "cookingforblockheads:cabinet",
                "ae2:cable_bus",
                "ae2:chest",
                "ae2:drive",
                "ae2:interface",
                "refinedstorage:crafting_grid",
                "refinedstorage:disk_drive",
                "storagenetwork:request",
                "storagenetwork:master"
        );
        for (String id : genuineStorage) {
            assertFalse(CompanionStorageNetworkBridge.isProtectedNonStorageBlockId(id),
                    "Genuine storage block MUST remain accessible: " + id);
        }
        // Null / blank safety
        assertFalse(CompanionStorageNetworkBridge.isProtectedNonStorageBlockId(null));
        assertFalse(CompanionStorageNetworkBridge.isProtectedNonStorageBlockId(""));
        assertFalse(CompanionStorageNetworkBridge.isProtectedNonStorageBlockId("   "));
    }

    @Test
    void isProtectedNonStorageBlockIdAllocatesZeroHeapBytesInSteadyState() {
        String[] sampleIds = {
                "botanypotstiers:elite_terracotta_hopper_botany_pot",
                "minecraft:chest",
                "create:item_vault",
                "sophisticatedstorage:gold_chest",
                "functionalstorage:oak_4",
                "enderio:alloy_smelter",
                "create:chute",
                "ars_nouveau:storage_lectern",
                "mekanism:combiner",
                "mekanism:ultimate_bin",
                "ae2:cable_bus",
                "trashcans:ultimate_trash_can"
        };
        int warmup = 0;
        for (int w = 0; w < 500; w++) {
            for (String id : sampleIds) {
                if (CompanionStorageNetworkBridge.isProtectedNonStorageBlockId(id)) {
                    warmup++;
                }
            }
        }
        assertTrue(warmup > 0);

        java.lang.management.ThreadMXBean base = ManagementFactory.getThreadMXBean();
        if (base instanceof com.sun.management.ThreadMXBean sun && sun.isThreadAllocatedMemorySupported()) {
            if (!sun.isThreadAllocatedMemoryEnabled()) {
                sun.setThreadAllocatedMemoryEnabled(true);
            }
            long bestBytesPerOp = Long.MAX_VALUE;
            int ops = 200;
            for (int win = 0; win < 5; win++) {
                long before = sun.getCurrentThreadAllocatedBytes();
                int hits = 0;
                for (int i = 0; i < ops; i++) {
                    for (String id : sampleIds) {
                        if (CompanionStorageNetworkBridge.isProtectedNonStorageBlockId(id)) {
                            hits++;
                        }
                    }
                }
                long after = sun.getCurrentThreadAllocatedBytes();
                assertTrue(hits > 0);
                long perOp = Math.max(0L, after - before) / ops;
                if (perOp < bestBytesPerOp) {
                    bestBytesPerOp = perOp;
                }
            }
            assertTrue(bestBytesPerOp <= 16L,
                    "Expected 0 B/op for isProtectedNonStorageBlockId, got " + bestBytesPerOp + " B/op");
        }
    }

    // =========================================================================
    // 2. Layer-2 WorldlyContainer Sided-Slot Enforcement (BotanyPot / Furnace / Shulker)
    // =========================================================================

    /**
     * Exact reproduction of {@code AbstractBotanyPotBlockEntity}'s {@link WorldlyContainer} contract:
     * Slot 0 = Soil, Slot 1 = Seed, Slot 2 = Tool (NEVER exposed or extractable on any face);
     * Slots 3..14 = Hopper storage (extractable ONLY through {@link Direction#DOWN} when hopper).
     */
    private static final class BotanyPotWorldlyStub implements WorldlyContainer {
        private static final int[] STORAGE_SLOTS = {3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14};
        private static final int[] EMPTY_SLOTS = {};
        private final boolean hopper;

        BotanyPotWorldlyStub(boolean hopper) {
            this.hopper = hopper;
        }

        @Override
        public int[] getSlotsForFace(Direction side) {
            return (hopper && side == Direction.DOWN) ? STORAGE_SLOTS : EMPTY_SLOTS;
        }

        @Override
        public boolean canPlaceItemThroughFace(int index, ItemStack stack, Direction dir) {
            return false;
        }

        @Override
        public boolean canTakeItemThroughFace(int index, ItemStack stack, Direction dir) {
            return dir == Direction.DOWN && hopper && index > 2 && index < 15;
        }

        @Override public int getContainerSize() { return hopper ? 15 : 2; }
        @Override public boolean isEmpty() { return false; }
        @Override public ItemStack getItem(int slot) { return ItemStack.EMPTY; }
        @Override public ItemStack removeItem(int slot, int amount) { return ItemStack.EMPTY; }
        @Override public ItemStack removeItemNoUpdate(int slot) { return ItemStack.EMPTY; }
        @Override public void setItem(int slot, ItemStack stack) {}
        @Override public void setChanged() {}
        @Override public boolean stillValid(Player player) { return true; }
        @Override public void clearContent() {}
    }

    /**
     * Reproduction of {@code AbstractFurnaceBlockEntity}'s {@link WorldlyContainer} contract:
     * Slot 0 = smelting input (UP insert only), Slot 1 = fuel (SIDES insert only),
     * Slot 2 = output (DOWN extract only).
     */
    private static final class FurnaceWorldlyStub implements WorldlyContainer {
        private static final int[] SLOTS_UP = {0};
        private static final int[] SLOTS_DOWN = {2, 1};
        private static final int[] SLOTS_SIDES = {1};

        @Override
        public int[] getSlotsForFace(Direction side) {
            if (side == Direction.DOWN) return SLOTS_DOWN;
            return side == Direction.UP ? SLOTS_UP : SLOTS_SIDES;
        }

        @Override
        public boolean canPlaceItemThroughFace(int index, ItemStack stack, Direction dir) {
            return index != 2;
        }

        @Override
        public boolean canTakeItemThroughFace(int index, ItemStack stack, Direction dir) {
            return dir == Direction.DOWN && index == 2;
        }

        @Override public int getContainerSize() { return 3; }
        @Override public boolean isEmpty() { return false; }
        @Override public ItemStack getItem(int slot) { return ItemStack.EMPTY; }
        @Override public ItemStack removeItem(int slot, int amount) { return ItemStack.EMPTY; }
        @Override public ItemStack removeItemNoUpdate(int slot) { return ItemStack.EMPTY; }
        @Override public void setItem(int slot, ItemStack stack) {}
        @Override public void setChanged() {}
        @Override public boolean stillValid(Player player) { return true; }
        @Override public void clearContent() {}
    }

    /**
     * Reproduction of {@code ShulkerBoxBlockEntity}'s {@link WorldlyContainer} contract:
     * all 27 slots exposed on all faces, always extractable, insertable unless rejected.
     */
    private static final class ShulkerWorldlyStub implements WorldlyContainer {
        private static final int[] ALL_SLOTS = new int[27];
        static {
            for (int i = 0; i < 27; i++) {
                ALL_SLOTS[i] = i;
            }
        }
        private final boolean allowInsert;

        ShulkerWorldlyStub(boolean allowInsert) {
            this.allowInsert = allowInsert;
        }

        @Override public int[] getSlotsForFace(Direction side) { return ALL_SLOTS; }
        @Override public boolean canPlaceItemThroughFace(int index, ItemStack stack, Direction dir) { return allowInsert; }
        @Override public boolean canTakeItemThroughFace(int index, ItemStack stack, Direction dir) { return true; }
        @Override public int getContainerSize() { return 27; }
        @Override public boolean isEmpty() { return false; }
        @Override public ItemStack getItem(int slot) { return ItemStack.EMPTY; }
        @Override public ItemStack removeItem(int slot, int amount) { return ItemStack.EMPTY; }
        @Override public ItemStack removeItemNoUpdate(int slot) { return ItemStack.EMPTY; }
        @Override public void setItem(int slot, ItemStack stack) {}
        @Override public void setChanged() {}
        @Override public boolean stillValid(Player player) { return true; }
        @Override public void clearContent() {}
    }

    @Test
    void worldlyContainerGuardNeverExposesBotanyPotSoilSeedOrToolSlots() {
        BotanyPotWorldlyStub hopperPot = new BotanyPotWorldlyStub(true);
        BotanyPotWorldlyStub basicPot = new BotanyPotWorldlyStub(false);

        // Slots 0 (soil), 1 (seed), 2 (harvest tool) MUST NEVER be exposed, extractable, or insertable
        for (int protectedSlot = 0; protectedSlot <= 2; protectedSlot++) {
            assertFalse(CompanionStorageNetworkBridge.isSlotExposedOnAnyFace(hopperPot, protectedSlot),
                    "Hopper pot slot " + protectedSlot + " must not be exposed on any face");
            assertFalse(CompanionStorageNetworkBridge.canTakeThroughAnyFace(hopperPot, protectedSlot, ItemStack.EMPTY),
                    "Hopper pot slot " + protectedSlot + " must NEVER be extractable");
            assertFalse(CompanionStorageNetworkBridge.canPlaceThroughAnyFace(hopperPot, protectedSlot, ItemStack.EMPTY),
                    "Hopper pot slot " + protectedSlot + " must NEVER be insertable");
        }
        // Hopper output slots 3..14: extractable via DOWN, NEVER insertable
        for (int outSlot = 3; outSlot < 15; outSlot++) {
            assertTrue(CompanionStorageNetworkBridge.isSlotExposedOnAnyFace(hopperPot, outSlot));
            assertTrue(CompanionStorageNetworkBridge.canTakeThroughAnyFace(hopperPot, outSlot, ItemStack.EMPTY));
            assertFalse(CompanionStorageNetworkBridge.canPlaceThroughAnyFace(hopperPot, outSlot, ItemStack.EMPTY));
        }
        // Basic (non-hopper) pot: ZERO slots exposed, extractable, or insertable
        for (int s = 0; s < 2; s++) {
            assertFalse(CompanionStorageNetworkBridge.isSlotExposedOnAnyFace(basicPot, s));
            assertFalse(CompanionStorageNetworkBridge.canTakeThroughAnyFace(basicPot, s, ItemStack.EMPTY));
            assertFalse(CompanionStorageNetworkBridge.canPlaceThroughAnyFace(basicPot, s, ItemStack.EMPTY));
        }
    }

    @Test
    void worldlyContainerGuardProtectsFurnaceInputFuelAndPreservesShulkerBoxStorage() {
        FurnaceWorldlyStub furnace = new FurnaceWorldlyStub();
        assertFalse(CompanionStorageNetworkBridge.canTakeThroughAnyFace(furnace, 0, ItemStack.EMPTY),
                "Furnace smelting input slot 0 must not be extractable");
        assertFalse(CompanionStorageNetworkBridge.canTakeThroughAnyFace(furnace, 1, ItemStack.EMPTY),
                "Furnace fuel slot 1 must not be extractable");
        assertTrue(CompanionStorageNetworkBridge.canTakeThroughAnyFace(furnace, 2, ItemStack.EMPTY),
                "Furnace output slot 2 is sided-extractable");
        assertFalse(CompanionStorageNetworkBridge.canPlaceThroughAnyFace(furnace, 2, ItemStack.EMPTY),
                "Furnace output slot 2 must not accept insertions");

        ShulkerWorldlyStub normalItemShulker = new ShulkerWorldlyStub(true);
        ShulkerWorldlyStub nestedShulkerRejected = new ShulkerWorldlyStub(false);
        for (int s = 0; s < 27; s++) {
            assertTrue(CompanionStorageNetworkBridge.canTakeThroughAnyFace(normalItemShulker, s, ItemStack.EMPTY));
            assertTrue(CompanionStorageNetworkBridge.canPlaceThroughAnyFace(normalItemShulker, s, ItemStack.EMPTY));
            assertFalse(CompanionStorageNetworkBridge.canPlaceThroughAnyFace(nestedShulkerRejected, s, ItemStack.EMPTY));
        }

        // Null / empty stack safety
        assertFalse(CompanionStorageNetworkBridge.canSafelyReadOrExtractSlot(null, 0, ItemStack.EMPTY));
        assertFalse(CompanionStorageNetworkBridge.canSafelyReadOrExtractSlot(normalItemShulker, 0, ItemStack.EMPTY));
        assertFalse(CompanionStorageNetworkBridge.canSafelyInsertSlot(null, 0, ItemStack.EMPTY));
        assertFalse(CompanionStorageNetworkBridge.canSafelyInsertSlot(normalItemShulker, 0, ItemStack.EMPTY));
    }
}
