package com.latexcraft.compat.curios;

import com.latexcraft.ModConfig;
import com.latexcraft.ModIds;
import com.latexcraft.item.armor.LatexGlovesItem;
import com.latexcraft.item.armor.WearableHelper;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Optional;
import java.util.function.Predicate;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.ModList;

/**
 * Soft-compatibility facade for optional Curios equipment slots.
 *
 * <p><strong>Strict isolation guarantee:</strong> This class has ZERO imports or constant-pool
 * references to {@code top.theillusivec4.curios.*}. All Curios API calls are isolated inside
 * {@link CuriosCompatBridge} and only invoked when {@link #isCuriosLoaded()} returns {@code true}.
 *
 * <p>When Curios is absent (or during standalone JUnit 5 tests where {@code ModList.get()} is
 * unavailable), all queries degrade cleanly to vanilla armor slots and offhand wearable fallbacks.
 */
public final class CuriosCompat {
    public static final String SLOT_HEAD = "head";
    public static final String SLOT_NECKLACE = "necklace";
    public static final String SLOT_BODY = "body";
    public static final String SLOT_HANDS = "hands";
    public static final String SLOT_FEET = "feet";

    private static volatile Boolean curiosModPresent;

    private CuriosCompat() {}

    /** Lazy holder avoids triggering {@code EquipmentSlot.<clinit>} during pure-Java unit tests. */
    private static final class ArmorSlots {
        static final EquipmentSlot[] VALUES = {
                EquipmentSlot.HEAD,
                EquipmentSlot.CHEST,
                EquipmentSlot.LEGS,
                EquipmentSlot.FEET
        };
    }

    /**
     * Returns {@code true} only when Curios compatibility is enabled in {@link ModConfig} AND the
     * {@code curios} mod is actively loaded by FML. Safely returns {@code false} in unit tests.
     */
    public static boolean isCuriosLoaded() {
        if (!ModConfig.enableCuriosCompat()) {
            return false;
        }
        Boolean cached = curiosModPresent;
        if (cached != null) {
            return cached;
        }
        try {
            ModList modList = ModList.get();
            if (modList != null) {
                boolean loaded = modList.isLoaded(ModIds.MOD_CURIOS);
                curiosModPresent = loaded;
                return loaded;
            }
            return false;
        } catch (Throwable ignored) {
            return false;
        }
    }

    /**
     * Hooks optional Curios item capability registrations onto the mod event bus if and only if
     * Curios is loaded.
     */
    public static void registerCurios(IEventBus modEventBus) {
        if (modEventBus != null && isCuriosLoaded()) {
            CuriosCompatBridge.register(modEventBus);
        }
    }

    /**
     * Collects all equipped wearable {@link ItemStack}s on {@code entity} from:
     * <ol>
     *   <li>Vanilla armor slots ({@code HEAD}, {@code CHEST}, {@code LEGS}, {@code FEET})</li>
     *   <li>Optional Curios slots (when Curios is loaded)</li>
     *   <li>Curio-less offhand fallback wearables (gloves and collars)</li>
     * </ol>
     *
     * <p>Used by {@code lc-fbx-engine} and {@code lc-vanilla-render-fx} so wearables render
     * automatically regardless of whether the player equipped them in armor or Curios slots.
     */
    public static List<ItemStack> findEquippedWearables(LivingEntity entity) {
        if (entity == null) {
            return Collections.emptyList();
        }
        List<ItemStack> equipped = new ArrayList<>(8);

        for (EquipmentSlot slot : ArmorSlots.VALUES) {
            ItemStack stack = entity.getItemBySlot(slot);
            if (!stack.isEmpty()) {
                equipped.add(stack);
            }
        }

        if (isCuriosLoaded()) {
            CuriosCompatBridge.collectCuriosStacks(entity, equipped);
        }

        ItemStack offhand = entity.getItemBySlot(EquipmentSlot.OFFHAND);
        if (isWearableOffhandFallback(offhand)) {
            equipped.add(offhand);
        }

        return Collections.unmodifiableList(equipped);
    }

    /**
     * Queries equipped Curios stacks in the specified slot identifiers (e.g., {@code "body"},
     * {@code "hands"}, {@code "feet"}, {@code "head"}, {@code "necklace"}). Returns an empty list
     * cleanly when Curios is absent or {@code entity} is {@code null}.
     */
    public static List<ItemStack> findCurioStacks(LivingEntity entity, String... slotIds) {
        if (entity == null || slotIds == null || slotIds.length == 0 || !isCuriosLoaded()) {
            return Collections.emptyList();
        }
        return CuriosCompatBridge.findCurioStacks(entity, slotIds);
    }

    /**
     * Allocation-free hot-path query finding the first equipped Curios stack matching
     * {@code predicate} inside {@code slotId}, or {@link Optional#empty()} if absent or Curios is
     * not loaded.
     */
    public static Optional<ItemStack> findFirstCurioInSlot(
            LivingEntity entity,
            String slotId,
            Predicate<ItemStack> predicate
    ) {
        if (entity == null || slotId == null || predicate == null || !isCuriosLoaded()) {
            return Optional.empty();
        }
        return CuriosCompatBridge.findFirstCurioInSlot(entity, slotId, predicate);
    }

    /**
     * Allocation-free hot-path check returning {@code true} if {@code entity} has a matching stack
     * equipped in Curios slot {@code slotId}.
     */
    public static boolean hasCurioInSlot(LivingEntity entity, String slotId, Predicate<ItemStack> predicate) {
        if (entity == null || slotId == null || predicate == null || !isCuriosLoaded()) {
            return false;
        }
        return CuriosCompatBridge.hasCurioInSlot(entity, slotId, predicate);
    }

    /**
     * Allocation-free hot-path check returning {@code true} if {@code entity} has any equipped
     * Curio across all slots matching {@code predicate}.
     */
    public static boolean hasAnyCurio(LivingEntity entity, Predicate<ItemStack> predicate) {
        if (entity == null || predicate == null || !isCuriosLoaded()) {
            return false;
        }
        return CuriosCompatBridge.hasAnyCurio(entity, predicate);
    }

    /**
     * Finds the first equipped wearable matching {@code predicate} across armor slots, Curios
     * slots, and offhand fallback wearables.
     */
    public static Optional<ItemStack> findFirstEquipped(LivingEntity entity, Predicate<ItemStack> predicate) {
        if (entity == null || predicate == null) {
            return Optional.empty();
        }
        for (ItemStack stack : findEquippedWearables(entity)) {
            if (predicate.test(stack)) {
                return Optional.of(stack);
            }
        }
        return Optional.empty();
    }

    /**
     * Returns {@code true} if any equipped wearable on {@code entity} matches {@code predicate}.
     */
    public static boolean hasEquipped(LivingEntity entity, Predicate<ItemStack> predicate) {
        return findFirstEquipped(entity, predicate).isPresent();
    }

    /**
     * Determines whether an item held in offhand qualifies as a Curio-less wearable fallback
     * (currently {@link LatexGlovesItem} and collars).
     */
    public static boolean isWearableOffhandFallback(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        return stack.getItem() instanceof LatexGlovesItem || WearableHelper.isCollarStack(stack);
    }
}
