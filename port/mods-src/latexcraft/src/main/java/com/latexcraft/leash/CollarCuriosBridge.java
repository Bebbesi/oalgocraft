package com.latexcraft.leash;

import com.latexcraft.ModConfig;
import com.latexcraft.ModIds;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import net.neoforged.fml.ModList;
import top.theillusivec4.curios.api.CuriosApi;
import top.theillusivec4.curios.api.SlotResult;
import top.theillusivec4.curios.api.type.capability.ICuriosItemHandler;

import java.util.Optional;
import java.util.function.Predicate;

/**
 * Soft-dependency bridge for inspecting Curios {@code necklace} slots without ever loading
 * Curios classes when the optional Curios mod is absent.
 */
final class CollarCuriosBridge {

    private CollarCuriosBridge() {
    }

    static boolean isCuriosAvailable() {
        if (!ModConfig.enableCuriosCompat()) {
            return false;
        }
        ModList modList = ModList.get();
        return modList != null && modList.isLoaded(ModIds.MOD_CURIOS);
    }

    static ItemStack findEquippedCollar(LivingEntity entity) {
        if (entity == null || !isCuriosAvailable()) {
            return ItemStack.EMPTY;
        }
        return CuriosImpl.findEquippedCollar(entity);
    }

    private static final class CuriosImpl {
        private static final Predicate<ItemStack> IS_COLLAR =
                stack -> stack.getItem() instanceof LatexCollarItem;

        private static ItemStack findEquippedCollar(LivingEntity entity) {
            ICuriosItemHandler handler = CuriosApi.getCuriosInventoryOrNull(entity);
            if (handler == null) {
                return ItemStack.EMPTY;
            }
            Optional<SlotResult> necklace = handler.findFirstCurio(IS_COLLAR, "necklace");
            if (necklace.isPresent()) {
                return necklace.get().stack();
            }
            Optional<SlotResult> any = handler.findFirstCurio(IS_COLLAR);
            return any.isPresent() ? any.get().stack() : ItemStack.EMPTY;
        }
    }
}
