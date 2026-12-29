package com.oalgocraft.core.rules;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.core.events.CoreEvents;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponents;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodNode;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class AgeLockOverhaulTest {
    @BeforeAll
    static void bindItemComponents() {
        DataComponentMap defaults = DataComponentMap.builder().set(DataComponents.MAX_STACK_SIZE, 64).build();
        for (Item item : List.of(
                Items.FLINT,
                Items.ENDER_PEARL,
                Items.DIAMOND_HELMET,
                Items.DIAMOND_CHESTPLATE,
                Items.LEATHER_HELMET,
                Items.RAW_IRON,
                Items.NETHER_STAR
        )) {
            if (!item.builtInRegistryHolder().areComponentsBound()) {
                item.builtInRegistryHolder().bindComponents(defaults);
            }
        }
    }

    @Test
    void leavesMainInventoryHotbarAndOffhandUntouchedWhileUnequippingLockedArmorOnly() {
        ItemStack[] slots = new ItemStack[41];
        for (int i = 0; i < slots.length; i++) slots[i] = ItemStack.EMPTY;
        slots[0] = new ItemStack(Items.ENDER_PEARL, 4);      // hotbar storage (locked)
        slots[15] = new ItemStack(Items.RAW_IRON, 12);       // main inventory storage (locked)
        slots[35] = new ItemStack(Items.NETHER_STAR, 1);     // last main inventory slot (locked)
        slots[36] = new ItemStack(Items.DIAMOND_CHESTPLATE, 1); // armor slot (locked -> unequip!)
        slots[39] = new ItemStack(Items.LEATHER_HELMET, 1);  // armor slot (unlocked -> keep!)
        slots[40] = new ItemStack(Items.DIAMOND_HELMET, 1);  // offhand storage (locked -> keep!)

        List<ItemStack> inventoryStored = new ArrayList<>();
        List<ItemStack> dropped = new ArrayList<>();
        boolean found = ContainerAgeLock.unequipLockedArmorSlots(
                slots.length,
                i -> slots[i],
                (i, s) -> slots[i] = s,
                stack -> !stack.is(Items.LEATHER_HELMET),
                stack -> ContainerAgeLock.returnToInventoryOrDrop(
                        stack,
                        st -> {
                            inventoryStored.add(st.copy());
                            st.setCount(0);
                            return true;
                        },
                        dropped::add
                )
        );

        assertTrue(found);
        assertEquals(4, slots[0].getCount());
        assertEquals(12, slots[15].getCount());
        assertEquals(1, slots[35].getCount());
        assertTrue(slots[36].isEmpty(), "Locked equipped armor must be removed from armor slot");
        assertTrue(slots[39].is(Items.LEATHER_HELMET), "Unlocked armor must stay equipped");
        assertTrue(slots[40].is(Items.DIAMOND_HELMET), "Offhand storage must not be ejected");
        assertEquals(1, inventoryStored.size());
        assertTrue(inventoryStored.getFirst().is(Items.DIAMOND_CHESTPLATE));
        assertTrue(dropped.isEmpty(), "Must return to inventory instead of dropping when space exists");
    }

    @Test
    void returnToInventoryOrDropReturnsFullFirstPartialSecondAndDropsOnlyOverflow() {
        List<ItemStack> stored = new ArrayList<>();
        List<ItemStack> dropped = new ArrayList<>();

        // 1. Inventory has space -> stored, zero drops.
        ContainerAgeLock.returnToInventoryOrDrop(
                new ItemStack(Items.DIAMOND_HELMET, 1),
                st -> {
                    stored.add(st.copy());
                    st.setCount(0);
                    return true;
                },
                dropped::add
        );
        assertEquals(1, stored.size());
        assertTrue(dropped.isEmpty());

        // 2. Inventory completely full -> full stack dropped.
        stored.clear();
        ContainerAgeLock.returnToInventoryOrDrop(
                new ItemStack(Items.DIAMOND_CHESTPLATE, 1),
                st -> false,
                dropped::add
        );
        assertTrue(stored.isEmpty());
        assertEquals(1, dropped.size());
        assertTrue(dropped.getFirst().is(Items.DIAMOND_CHESTPLATE));
        assertEquals(1, dropped.getFirst().getCount());

        // 3. Partial fit (3 fit, 2 overflow) -> only overflow dropped.
        dropped.clear();
        ContainerAgeLock.returnToInventoryOrDrop(
                new ItemStack(Items.ENDER_PEARL, 5),
                st -> {
                    stored.add(new ItemStack(st.getItem(), 3));
                    st.shrink(3);
                    return false;
                },
                dropped::add
        );
        assertEquals(1, stored.size());
        assertEquals(3, stored.getFirst().getCount());
        assertEquals(1, dropped.size());
        assertEquals(2, dropped.getFirst().getCount());
    }

    @Test
    void allowsAllTransfersBetweenInventoryChestsBarrelsAndBackpacks() {
        for (ContainerInput input : ContainerInput.values()) {
            assertFalse(
                    ContainerAgeLock.shouldCancelClick(
                            10, 54, 0, input,
                            false, false,
                            true, true,
                            btn -> true,
                            () -> false,
                            () -> false
                    ),
                    "Storage transfer must be allowed for " + input
            );
        }
        assertFalse(ContainerAgeLock.shouldCancelClick(
                -999, 54, 0, ContainerInput.PICKUP,
                false, false,
                true, true,
                btn -> true,
                () -> true,
                () -> true
        ));
    }

    @Test
    void blocksTakingLockedItemsFromResultSlotsWhileAllowingUnlockedResults() {
        for (ContainerInput input : ContainerInput.values()) {
            assertTrue(
                    ContainerAgeLock.shouldCancelClick(
                            0, 37, 0, input,
                            false, true,
                            true, false,
                            btn -> false,
                            () -> false,
                            () -> false
                    ),
                    "Locked ResultSlot must block " + input + " before inputs are consumed"
            );
            assertFalse(
                    ContainerAgeLock.shouldCancelClick(
                            0, 37, 0, input,
                            false, true,
                            false, false,
                            btn -> false,
                            () -> false,
                            () -> false
                    ),
                    "Unlocked ResultSlot must allow " + input
            );
        }

        // PICKUP_ALL on a regular slot while carrying a locked item must be blocked if a matching locked output exists.
        assertTrue(ContainerAgeLock.shouldCancelClick(
                12, 37, 0, ContainerInput.PICKUP_ALL,
                false, false,
                true, true,
                btn -> false,
                () -> true,
                () -> false
        ));
        assertFalse(ContainerAgeLock.shouldCancelClick(
                12, 37, 0, ContainerInput.PICKUP_ALL,
                false, false,
                true, true,
                btn -> false,
                () -> false,
                () -> false
        ));
    }

    @Test
    void blocksEquippingLockedItemsIntoArmorAndCuriosWhileAllowingUnequip() {
        // Placing or dragging a locked item into armor/Curios is blocked.
        assertTrue(ContainerAgeLock.shouldCancelClick(
                5, 46, 0, ContainerInput.PICKUP,
                true, false,
                false, true,
                btn -> false, () -> false, () -> false
        ));
        assertTrue(ContainerAgeLock.shouldCancelClick(
                5, 46, 1, ContainerInput.QUICK_CRAFT,
                true, false,
                false, true,
                btn -> false, () -> false, () -> false
        ));
        // Hotbar/offhand SWAP of a locked item into armor/Curios is blocked; unlocked swap is allowed.
        assertTrue(ContainerAgeLock.shouldCancelClick(
                5, 46, 2, ContainerInput.SWAP,
                true, false,
                true, false,
                btn -> btn == 2, () -> false, () -> false
        ));
        assertFalse(ContainerAgeLock.shouldCancelClick(
                5, 46, 3, ContainerInput.SWAP,
                true, false,
                true, false,
                btn -> btn == 2, () -> false, () -> false
        ));
        // Taking a locked item OUT of armor/Curios with empty/unlocked cursor is allowed.
        assertFalse(ContainerAgeLock.shouldCancelClick(
                5, 46, 0, ContainerInput.PICKUP,
                true, false,
                true, false,
                btn -> false, () -> false, () -> false
        ));
        assertFalse(ContainerAgeLock.shouldCancelClick(
                5, 46, 0, ContainerInput.QUICK_MOVE,
                true, false,
                true, false,
                btn -> false, () -> false, () -> false
        ));
        // Shift-clicking a locked wearable in InventoryMenu is blocked ONLY when a compatible equipment slot is empty.
        assertTrue(ContainerAgeLock.shouldCancelClick(
                20, 46, 0, ContainerInput.QUICK_MOVE,
                false, false,
                true, false,
                btn -> false, () -> false, () -> true
        ));
        assertFalse(ContainerAgeLock.shouldCancelClick(
                20, 46, 0, ContainerInput.QUICK_MOVE,
                false, false,
                true, false,
                btn -> false, () -> false, () -> false
        ));
    }

    @Test
    void identifiesArmorBoundsAndModdedEquipmentSlotTypeNames() {
        assertFalse(ContainerAgeLock.isArmorSlotIndex(35));
        assertTrue(ContainerAgeLock.isArmorSlotIndex(36));
        assertTrue(ContainerAgeLock.isArmorSlotIndex(39));
        assertFalse(ContainerAgeLock.isArmorSlotIndex(40));

        assertTrue(ContainerAgeLock.isMatchingEquipmentTypeName(
                "top.theillusivec4.curios.common.inventory.CurioSlot", "CurioSlot"));
        assertTrue(ContainerAgeLock.isMatchingEquipmentTypeName(
                "top.theillusivec4.curios.api.type.ICurioSlot", "ICurioSlot"));
        assertTrue(ContainerAgeLock.isMatchingEquipmentTypeName(
                "io.wispforest.accessories.menu.AccessoriesSlot", "AccessoriesSlot"));
        assertTrue(ContainerAgeLock.isMatchingEquipmentTypeName(
                "dev.emi.trinkets.SurvivalTrinketSlot", "SurvivalTrinketSlot"));
        assertFalse(ContainerAgeLock.isMatchingEquipmentTypeName(
                "net.minecraft.world.inventory.Slot", "Slot"));
        assertFalse(ContainerAgeLock.isMatchingEquipmentTypeName(
                "net.p3pp3rf1y.sophisticatedcore.common.gui.StorageInventorySlot", "StorageInventorySlot"));
    }

    @Test
    void moddedOutputSlotAcceptingEmptyStackIsStillDetectedAsOutputSlot() {
        assertTrue(ContainerAgeLock.isOutputSlotByPlacement(false, false));
        assertFalse(ContainerAgeLock.isOutputSlotByPlacement(true, false));
        assertFalse(ContainerAgeLock.isOutputSlotByPlacement(false, true));

        SimpleContainer container = new SimpleContainer(1);
        container.setItem(0, new ItemStack(Items.NETHER_STAR, 1));
        Slot moddedOutput = new Slot(container, 0, 0, 0, Slot.Section.CONTAINER) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return stack.isEmpty();
            }
        };
        assertTrue(ContainerAgeLock.isOutputSlot(moddedOutput),
                "Modded output slot returning mayPlace(EMPTY)==true and mayPlace(item)==false must be caught");

        Slot normalStorage = new Slot(container, 0, 0, 0, Slot.Section.CONTAINER);
        assertFalse(ContainerAgeLock.isOutputSlot(normalStorage),
                "Normal storage slot must not be treated as an output slot");
    }

    @Test
    void rightClickBlockPolicyAllowsOpeningUnlockedContainersWhileHoldingSealedItem() {
        // (a) Unlocked BlockEntity + locked held item + not sneaking -> deny item use only (allow container open).
        assertEquals(
                CoreEvents.RightClickBlockAction.DENY_ITEM_USE_ONLY,
                CoreEvents.resolveRightClickBlock(true, () -> false, () -> true, false)
        );

        // (b) Unlocked BlockEntity + locked held item + sneaking -> cancel.
        assertEquals(
                CoreEvents.RightClickBlockAction.CANCEL,
                CoreEvents.resolveRightClickBlock(true, () -> false, () -> true, true)
        );

        // (c) Locked BlockEntity -> cancel immediately without checking held item.
        AtomicBoolean heldChecked = new AtomicBoolean(false);
        assertEquals(
                CoreEvents.RightClickBlockAction.CANCEL,
                CoreEvents.resolveRightClickBlock(
                        true,
                        () -> true,
                        () -> {
                            heldChecked.set(true);
                            return false;
                        },
                        false
                )
        );
        assertFalse(heldChecked.get(), "Locked BlockEntity must cancel before checking held item");

        // (d) Regular non-BlockEntity block + locked held item -> cancel without checking block item.
        AtomicBoolean blockChecked = new AtomicBoolean(false);
        assertEquals(
                CoreEvents.RightClickBlockAction.CANCEL,
                CoreEvents.resolveRightClickBlock(
                        false,
                        () -> {
                            blockChecked.set(true);
                            return true;
                        },
                        () -> true,
                        false
                )
        );
        assertFalse(blockChecked.get(), "Non-BlockEntity block must not be checked as a locked machine/container");
        assertEquals(
                CoreEvents.RightClickBlockAction.CANCEL,
                CoreEvents.resolveRightClickBlock(false, () -> false, () -> true, true)
        );

        // Unlocked held item on unlocked BlockEntity or regular block -> allow.
        assertEquals(
                CoreEvents.RightClickBlockAction.ALLOW,
                CoreEvents.resolveRightClickBlock(true, () -> false, () -> false, false)
        );
        assertEquals(
                CoreEvents.RightClickBlockAction.ALLOW,
                CoreEvents.resolveRightClickBlock(false, () -> false, () -> false, false)
        );
    }

    @Test
    void statelessInteractiveStationBlockedWhileDecorativeBlockAllowsUnlockedPlacement() {
        // Locked stateless interactive station (e.g. vanilla/chipped/damaged anvil or menu-provider workstation)
        // cancels right-click even when the player holds an unlocked item or empty hand.
        AtomicBoolean heldChecked = new AtomicBoolean(false);
        assertEquals(
                CoreEvents.RightClickBlockAction.CANCEL,
                CoreEvents.resolveRightClickBlock(
                        true,
                        () -> true,
                        () -> {
                            heldChecked.set(true);
                            return false;
                        },
                        false
                )
        );
        assertFalse(heldChecked.get(), "Locked stateless station must cancel before checking held item");

        // Locked stateless station also cancels while sneaking.
        assertEquals(
                CoreEvents.RightClickBlockAction.CANCEL,
                CoreEvents.resolveRightClickBlock(true, () -> true, () -> false, true)
        );

        // Decorative locked block (e.g. iron_ore, isInteractiveStation == false) allows placing unlocked torches/blocks
        // against it without querying the block's Age lock.
        AtomicBoolean decorativeBlockChecked = new AtomicBoolean(false);
        assertEquals(
                CoreEvents.RightClickBlockAction.ALLOW,
                CoreEvents.resolveRightClickBlock(
                        false,
                        () -> {
                            decorativeBlockChecked.set(true);
                            return true;
                        },
                        () -> false,
                        false
                )
        );
        assertFalse(decorativeBlockChecked.get(), "Decorative block must not be blocked when placing unlocked items against it");

        assertEquals(
                CoreEvents.RightClickBlockAction.ALLOW,
                CoreEvents.resolveRightClickBlock(false, () -> true, () -> false, true)
        );
    }

    @Test
    void blocksDirectCraftSlotWhenLockedAndAllowsNullOrEmptyOrUnlocked() {
        assertTrue(ContainerAgeLock.shouldCancelDirectCraft(true, false, true));
        assertFalse(ContainerAgeLock.shouldCancelDirectCraft(true, false, false));
        assertFalse(ContainerAgeLock.shouldCancelDirectCraft(true, true, true));
        assertFalse(ContainerAgeLock.shouldCancelDirectCraft(false, false, true));

        SimpleContainer emptyContainer = new SimpleContainer(1);
        Slot emptySlot = new Slot(emptyContainer, 0, 0, 0, Slot.Section.RESULT);
        assertFalse(ContainerAgeLock.shouldCancelDirectCraftSlot(null, null));
        assertFalse(ContainerAgeLock.shouldCancelDirectCraftSlot(emptySlot, null));
    }

    @Test
    void ae2CraftingTermSlotMixinTargetsDoClickWithoutInlineConstructorInitializers() throws Exception {
        byte[] bytes;
        try (InputStream in = AgeLockOverhaulTest.class.getResourceAsStream(
                "/com/oalgocraft/core/mixin/Ae2CraftingTermSlotMixin.class")) {
            assertNotNull(in, "Ae2CraftingTermSlotMixin.class must be on test classpath");
            bytes = in.readAllBytes();
        }
        ClassNode node = new ClassNode();
        new ClassReader(bytes).accept(node, 0);

        boolean hasPseudo = false;
        boolean targetsCraftingTermSlot = false;
        List<AnnotationNode> annotations = new ArrayList<>();
        if (node.visibleAnnotations != null) annotations.addAll(node.visibleAnnotations);
        if (node.invisibleAnnotations != null) annotations.addAll(node.invisibleAnnotations);
        for (AnnotationNode ann : annotations) {
            if ("Lorg/spongepowered/asm/mixin/Pseudo;".equals(ann.desc)) {
                hasPseudo = true;
            }
            if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(ann.desc) && ann.values != null) {
                for (int i = 0; i + 1 < ann.values.size(); i += 2) {
                    if ("targets".equals(ann.values.get(i)) && ann.values.get(i + 1) instanceof List<?> targets) {
                        targetsCraftingTermSlot = targets.contains("appeng.menu.slot.CraftingTermSlot");
                    }
                }
            }
        }
        assertTrue(hasPseudo, "Ae2CraftingTermSlotMixin must be @Pseudo");
        assertTrue(targetsCraftingTermSlot, "Ae2CraftingTermSlotMixin must target appeng.menu.slot.CraftingTermSlot");

        MethodNode ctor = null;
        MethodNode handler = null;
        for (MethodNode m : node.methods) {
            assertFalse("<clinit>".equals(m.name), "Ae2CraftingTermSlotMixin must not define <clinit>");
            if ("<init>".equals(m.name)) {
                ctor = m;
            } else if ("oalgocraft$blockLockedAe2Craft".equals(m.name)) {
                handler = m;
            }
        }
        assertNotNull(ctor, "Ae2CraftingTermSlotMixin must have <init>");
        assertNotNull(handler, "Ae2CraftingTermSlotMixin must define oalgocraft$blockLockedAe2Craft");
        assertEquals(
                "(Lappeng/helpers/InventoryAction;Lnet/minecraft/world/entity/player/Player;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
                handler.desc);

        AbstractInsnNode lastReal = null;
        for (AbstractInsnNode insn = ctor.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            assertFalse(insn.getOpcode() == Opcodes.PUTFIELD,
                    "Ae2CraftingTermSlotMixin.<init> must not inline-initialize instance fields");
            if (insn.getOpcode() >= 0) {
                lastReal = insn;
            }
        }
        assertNotNull(lastReal);
        assertEquals(Opcodes.RETURN, lastReal.getOpcode());
        for (AbstractInsnNode prev = lastReal.getPrevious(); prev != null && prev.getOpcode() < 0; prev = prev.getPrevious()) {
            assertFalse(prev instanceof LineNumberNode,
                    "JDK 25 javac trailing LineNumberNode before RETURN breaks SpongeMixin Constructor.getRange()");
        }
    }

    @Test
    void langFilesHaveParityAndMatchAgeLockFallbacks() throws Exception {
        JsonObject en = readLang("assets/oalgocraft/lang/en_us.json");
        JsonObject it = readLang("assets/oalgocraft/lang/it_it.json");
        Set<String> expectedKeys = Set.of(
                AgeLock.SEALED_NOTICE_KEY,
                AgeLock.REQUIRES_AGE_KEY,
                AgeLock.SEALED_STORAGE_HINT_KEY
        );
        assertTrue(en.keySet().containsAll(expectedKeys));
        assertEquals(en.keySet(), it.keySet());
        assertEquals(AgeLock.SEALED_NOTICE_FALLBACK, en.get(AgeLock.SEALED_NOTICE_KEY).getAsString());
        assertEquals(AgeLock.REQUIRES_AGE_FALLBACK, en.get(AgeLock.REQUIRES_AGE_KEY).getAsString());
        assertEquals(AgeLock.SEALED_STORAGE_HINT_FALLBACK, en.get(AgeLock.SEALED_STORAGE_HINT_KEY).getAsString());
        for (String key : it.keySet()) {
            assertFalse(it.get(key).getAsString().isBlank(), "Italian translation must be non-blank for " + key);
        }
    }

    private static JsonObject readLang(String resourcePath) throws Exception {
        try (InputStream in = AgeLockOverhaulTest.class.getClassLoader().getResourceAsStream(resourcePath)) {
            assertNotNull(in, "Missing resource " + resourcePath);
            return JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();
        }
    }
}
