package com.latexcraft.block;

import com.latexcraft.ModIds;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.Set;
import java.util.function.Predicate;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;

/**
 * Resolves goo-trap and solid-goo immunity for entities wearing latex or rubber-steel footwear.
 *
 * <p>Delegates to {@code com.latexcraft.item.armor.WearableHelper#hasGooImmunity(LivingEntity)}
 * when available (covering both armor feet and optional Curios feet slots), with a built-in
 * {@link EquipmentSlot#FEET} registry-ID fallback so this package stays decoupled and unit-testable.
 */
public final class GooImmunityHelper {
    public static final Set<String> IMMUNE_FOOTWEAR_PATHS = Set.of(
            ModIds.LATEX_BOOTS,
            ModIds.LATEX_HEELS,
            ModIds.RUBBER_STEEL_BOOTS
    );

    private static final String WEARABLE_HELPER_CLASS = "com.latexcraft.item.armor.WearableHelper";
    private static volatile Predicate<LivingEntity> externalProvider;
    private static volatile boolean wearableLookupAttempted;
    private static volatile MethodHandle wearableHelperHandle;

    private GooImmunityHelper() {}

    /**
     * Pure-Java check matching canonical footwear item paths (e.g. {@code "latex_boots"} or
     * {@code "latexcraft:latex_heels"}).
     */
    public static boolean isImmuneFootwearId(String itemId) {
        if (itemId == null || itemId.isBlank()) {
            return false;
        }
        int colon = itemId.indexOf(':');
        if (colon >= 0) {
            String namespace = itemId.substring(0, colon);
            if (!ModIds.MOD_ID.equals(namespace)) {
                return false;
            }
            return IMMUNE_FOOTWEAR_PATHS.contains(itemId.substring(colon + 1));
        }
        return IMMUNE_FOOTWEAR_PATHS.contains(itemId);
    }

    /**
     * Allows wearable/compat modules to register an explicit immunity predicate (e.g. checking
     * both vanilla armor slots and Curios slots).
     */
    public static void registerImmunityProvider(Predicate<LivingEntity> provider) {
        externalProvider = provider;
    }

    /**
     * Returns {@code true} if the entity wears {@code latex_boots}, {@code latex_heels}, or
     * {@code rubber_steel_boots} in its feet armor slot or an optional Curios feet slot.
     */
    public static boolean hasGooImmunity(Entity entity) {
        if (!(entity instanceof LivingEntity living)) {
            return false;
        }

        Predicate<LivingEntity> provider = externalProvider;
        if (provider != null && provider.test(living)) {
            return true;
        }

        MethodHandle handle = resolveWearableHelper();
        if (handle != null) {
            try {
                if ((boolean) handle.invokeExact(living)) {
                    return true;
                }
            } catch (Throwable ignored) {
                // Fall back to direct EquipmentSlot.FEET inspection below.
            }
        }

        return hasImmuneArmorBoots(living);
    }

    private static boolean hasImmuneArmorBoots(LivingEntity living) {
        ItemStack feet = living.getItemBySlot(EquipmentSlot.FEET);
        if (feet.isEmpty()) {
            return false;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(feet.getItem());
        return key != null
                && ModIds.MOD_ID.equals(key.getNamespace())
                && IMMUNE_FOOTWEAR_PATHS.contains(key.getPath());
    }

    private static MethodHandle resolveWearableHelper() {
        if (!wearableLookupAttempted) {
            wearableLookupAttempted = true;
            try {
                Class<?> helperClass = Class.forName(WEARABLE_HELPER_CLASS);
                wearableHelperHandle = MethodHandles.publicLookup().findStatic(
                        helperClass,
                        "hasGooImmunity",
                        MethodType.methodType(boolean.class, LivingEntity.class)
                );
            } catch (ReflectiveOperationException ignored) {
                wearableHelperHandle = null;
            }
        }
        return wearableHelperHandle;
    }
}
