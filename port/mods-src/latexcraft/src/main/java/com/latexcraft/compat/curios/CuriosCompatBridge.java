package com.latexcraft.compat.curios;

import com.latexcraft.LatexCraft;
import com.latexcraft.item.armor.LatexBootsItem;
import com.latexcraft.item.armor.LatexGlovesItem;
import com.latexcraft.item.armor.LatexHarnessItem;
import com.latexcraft.item.armor.LatexHeelsItem;
import com.latexcraft.item.armor.WearableRegistry;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Optional;
import java.util.function.Predicate;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.item.ItemStack;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.event.lifecycle.FMLCommonSetupEvent;
import top.theillusivec4.curios.api.CurioAttributeModifiers;
import top.theillusivec4.curios.api.CuriosApi;
import top.theillusivec4.curios.api.SlotContext;
import top.theillusivec4.curios.api.SlotResult;
import top.theillusivec4.curios.api.type.capability.ICurio;
import top.theillusivec4.curios.api.type.capability.ICurioItem;
import top.theillusivec4.curios.api.type.capability.ICuriosItemHandler;

/**
 * Isolated Curios API bridge.
 *
 * <p>NEVER reference this class directly without guarding via {@link CuriosCompat#isCuriosLoaded()}!
 * Loaded exclusively when the optional {@code curios} mod is present at runtime.
 */
final class CuriosCompatBridge {
    private CuriosCompatBridge() {}

    static void register(IEventBus modEventBus) {
        modEventBus.addListener(CuriosCompatBridge::onCommonSetup);
    }

    private static void onCommonSetup(FMLCommonSetupEvent event) {
        event.enqueueWork(CuriosCompatBridge::registerAllCurios);
    }

    private static void registerAllCurios() {
        // Gas Mask (head slot)
        CuriosApi.registerCurio(
                WearableRegistry.GAS_MASK.get(),
                simpleCurio(
                        SoundEvents.ARMOR_EQUIP_LEATHER.value(),
                        false,
                        CurioAttributeModifiers.EMPTY
                )
        );

        // Tactical Gas Mask (head overlay slot - grants full filtration + NV without stacking raw helmet armor)
        CuriosApi.registerCurio(
                WearableRegistry.TACTICAL_GAS_MASK.get(),
                simpleCurio(
                        SoundEvents.ARMOR_EQUIP_NETHERITE.value(),
                        false,
                        CurioAttributeModifiers.EMPTY
                )
        );

        // Latex Harness (body overlay slot - capped stability bonus without stacking raw chest armor;
        // shared modifier IDs prevent double-stacking with chest slot)
        CuriosApi.registerCurio(
                WearableRegistry.LATEX_HARNESS.get(),
                simpleCurio(
                        SoundEvents.ARMOR_EQUIP_LEATHER.value(),
                        false,
                        CurioAttributeModifiers.builder()
                                .addModifier(
                                        Attributes.ARMOR_TOUGHNESS,
                                        new AttributeModifier(
                                                LatexHarnessItem.TOUGHNESS_MODIFIER_ID,
                                                1.0,
                                                AttributeModifier.Operation.ADD_VALUE
                                        ),
                                        CuriosCompat.SLOT_BODY
                                )
                                .addModifier(
                                        Attributes.KNOCKBACK_RESISTANCE,
                                        new AttributeModifier(
                                                LatexHarnessItem.KNOCKBACK_MODIFIER_ID,
                                                0.08,
                                                AttributeModifier.Operation.ADD_VALUE
                                        ),
                                        CuriosCompat.SLOT_BODY
                                )
                                .build()
                )
        );

        // Latex Gloves (hands slot - right-click equips directly into Curios hands slot)
        CuriosApi.registerCurio(
                WearableRegistry.LATEX_GLOVES.get(),
                simpleCurio(
                        SoundEvents.ARMOR_EQUIP_LEATHER.value(),
                        true,
                        CurioAttributeModifiers.builder()
                                .addModifier(
                                        Attributes.ATTACK_SPEED,
                                        new AttributeModifier(
                                                LatexGlovesItem.ATTACK_SPEED_MODIFIER_ID,
                                                LatexGlovesItem.ATTACK_SPEED_BONUS,
                                                AttributeModifier.Operation.ADD_MULTIPLIED_BASE
                                        ),
                                        CuriosCompat.SLOT_HANDS
                                )
                                .addModifier(
                                        Attributes.BLOCK_BREAK_SPEED,
                                        new AttributeModifier(
                                                LatexGlovesItem.MINING_SPEED_MODIFIER_ID,
                                                LatexGlovesItem.MINING_SPEED_BONUS,
                                                AttributeModifier.Operation.ADD_MULTIPLIED_BASE
                                        ),
                                        CuriosCompat.SLOT_HANDS
                                )
                                .build()
                )
        );

        // Latex Boots (feet overlay slot - preserves water-slide, goo immunity & fall absorb without stacking raw armor)
        CuriosApi.registerCurio(
                WearableRegistry.LATEX_BOOTS.get(),
                simpleCurio(
                        SoundEvents.ARMOR_EQUIP_LEATHER.value(),
                        false,
                        CurioAttributeModifiers.builder()
                                .addModifier(
                                        Attributes.WATER_MOVEMENT_EFFICIENCY,
                                        new AttributeModifier(
                                                LatexBootsItem.WATER_MOVEMENT_MODIFIER_ID,
                                                LatexBootsItem.WATER_MOVEMENT_BONUS,
                                                AttributeModifier.Operation.ADD_VALUE
                                        ),
                                        CuriosCompat.SLOT_FEET
                                )
                                .build()
                )
        );

        // Latex Heels (feet overlay slot - preserves jump boost, goo immunity, stomp & clicks without stacking raw armor)
        CuriosApi.registerCurio(
                WearableRegistry.LATEX_HEELS.get(),
                simpleCurio(
                        SoundEvents.ARMOR_EQUIP_LEATHER.value(),
                        false,
                        CurioAttributeModifiers.builder()
                                .addModifier(
                                        Attributes.JUMP_STRENGTH,
                                        new AttributeModifier(
                                                LatexHeelsItem.JUMP_MODIFIER_ID,
                                                LatexHeelsItem.JUMP_STRENGTH_BONUS,
                                                AttributeModifier.Operation.ADD_VALUE
                                        ),
                                        CuriosCompat.SLOT_FEET
                                )
                                .build()
                )
        );

        LatexCraft.LOGGER.info("LatexCraft Curios compatibility registered for wearable items.");
    }

    static void collectCuriosStacks(LivingEntity entity, List<ItemStack> out) {
        Optional<ICuriosItemHandler> invOpt = CuriosApi.getCuriosInventory(entity);
        if (invOpt.isEmpty()) {
            return;
        }
        List<SlotResult> results = invOpt.get().findCurios(stack -> !stack.isEmpty());
        for (SlotResult result : results) {
            ItemStack stack = result.stack();
            if (!stack.isEmpty()) {
                out.add(stack);
            }
        }
    }

    static List<ItemStack> findCurioStacks(LivingEntity entity, String... slotIds) {
        ICuriosItemHandler handler = CuriosApi.getCuriosInventoryOrNull(entity);
        if (handler == null) {
            return Collections.emptyList();
        }
        List<SlotResult> results = handler.findCurios(slotIds);
        if (results.isEmpty()) {
            return Collections.emptyList();
        }
        List<ItemStack> stacks = new ArrayList<>(results.size());
        for (SlotResult result : results) {
            ItemStack stack = result.stack();
            if (!stack.isEmpty()) {
                stacks.add(stack);
            }
        }
        return stacks;
    }

    static Optional<ItemStack> findFirstCurioInSlot(
            LivingEntity entity,
            String slotId,
            Predicate<ItemStack> predicate
    ) {
        ICuriosItemHandler handler = CuriosApi.getCuriosInventoryOrNull(entity);
        if (handler == null) {
            return Optional.empty();
        }
        Optional<SlotResult> found = handler.findFirstCurio(predicate, slotId);
        if (found.isEmpty()) {
            return Optional.empty();
        }
        ItemStack stack = found.get().stack();
        return stack.isEmpty() ? Optional.empty() : Optional.of(stack);
    }

    static boolean hasCurioInSlot(
            LivingEntity entity,
            String slotId,
            Predicate<ItemStack> predicate
    ) {
        ICuriosItemHandler handler = CuriosApi.getCuriosInventoryOrNull(entity);
        if (handler == null) {
            return false;
        }
        Optional<SlotResult> found = handler.findFirstCurio(predicate, slotId);
        return found.isPresent() && !found.get().stack().isEmpty();
    }

    static boolean hasAnyCurio(LivingEntity entity, Predicate<ItemStack> predicate) {
        ICuriosItemHandler handler = CuriosApi.getCuriosInventoryOrNull(entity);
        if (handler == null) {
            return false;
        }
        Optional<SlotResult> found = handler.findFirstCurio(predicate);
        return found.isPresent() && !found.get().stack().isEmpty();
    }

    private static ICurioItem simpleCurio(
            SoundEvent equipSound,
            boolean equipFromUse,
            CurioAttributeModifiers defaultModifiers
    ) {
        return new ICurioItem() {
            @Override
            public boolean canEquipFromUse(SlotContext slotContext, ItemStack stack) {
                return equipFromUse;
            }

            @Override
            public ICurio.SoundInfo getEquipSound(SlotContext slotContext, ItemStack stack) {
                return new ICurio.SoundInfo(equipSound, 1.0f, 1.0f);
            }

            @Override
            public CurioAttributeModifiers getDefaultCurioAttributeModifiers(ItemStack stack) {
                return defaultModifiers;
            }
        };
    }
}
