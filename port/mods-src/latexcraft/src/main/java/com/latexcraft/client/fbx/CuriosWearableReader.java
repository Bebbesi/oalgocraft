package com.latexcraft.client.fbx;

import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import org.jetbrains.annotations.Nullable;
import top.theillusivec4.curios.api.CuriosApi;
import top.theillusivec4.curios.api.type.capability.ICuriosItemHandler;
import top.theillusivec4.curios.api.type.inventory.ICurioStacksHandler;
import top.theillusivec4.curios.api.type.inventory.IDynamicStackHandler;

/**
 * Isolated optional Curios API inventory reader.
 *
 * <p><strong>IMPORTANT:</strong> This is the ONLY class inside {@code com.latexcraft.client.fbx}
 * referencing {@code top.theillusivec4.curios.*}. It is ONLY invoked after
 * {@code ModConfig.enableCuriosCompat() && ModList.get().isLoaded("curios")} returns {@code true}.
 *
 * <p>Iterates {@link ICuriosItemHandler#getCurios()} and {@link IDynamicStackHandler} slots
 * directly without allocating temporary {@code ArrayList}, {@code SlotResult}, or {@code Optional}
 * wrappers on the render thread.
 */
final class CuriosWearableReader {
    private CuriosWearableReader() {}

    static @Nullable FbxWearableRenderData collectEquippedCurios(
            LivingEntity entity,
            @Nullable FbxWearableRenderData existing
    ) {
        ICuriosItemHandler handler = CuriosApi.getCuriosInventoryOrNull(entity);
        if (handler == null) {
            return existing;
        }
        FbxWearableRenderData data = existing;
        for (ICurioStacksHandler slotHandler : handler.getCurios().values()) {
            if (slotHandler == null || !slotHandler.isVisible()) {
                continue;
            }
            IDynamicStackHandler stacks = slotHandler.getStacks();
            if (stacks == null) {
                continue;
            }
            int slots = stacks.getSlots();
            for (int i = 0; i < slots; i++) {
                ItemStack stack = stacks.getStackInSlot(i);
                if (!stack.isEmpty()) {
                    data = FbxWearableRenderData.recordStackInto(data, stack);
                }
            }
        }
        return data;
    }

    static ItemStack findEquippedGasMask(LivingEntity entity) {
        ICuriosItemHandler handler = CuriosApi.getCuriosInventoryOrNull(entity);
        if (handler == null) {
            return ItemStack.EMPTY;
        }
        for (ICurioStacksHandler slotHandler : handler.getCurios().values()) {
            if (slotHandler == null) {
                continue;
            }
            IDynamicStackHandler stacks = slotHandler.getStacks();
            if (stacks == null) {
                continue;
            }
            int slots = stacks.getSlots();
            for (int i = 0; i < slots; i++) {
                ItemStack stack = stacks.getStackInSlot(i);
                if (!stack.isEmpty()
                        && FbxWearableSlot.isGasMaskItem(BuiltInRegistries.ITEM.getKey(stack.getItem()))) {
                    return stack;
                }
            }
        }
        return ItemStack.EMPTY;
    }
}
