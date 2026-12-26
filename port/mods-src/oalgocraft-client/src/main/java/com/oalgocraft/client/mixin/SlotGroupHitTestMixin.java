package com.oalgocraft.client.mixin;

import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.inventory.SlotGroup;
import net.minecraft.client.gui.components.inventory.SlotWidget;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Narrows MC 26.4 {@link SlotGroup#isMouseOver(double, double)} to active child
 * {@link SlotWidget} bounds instead of the group's entire axis-aligned bounding box.
 *
 * <p>On {@code InventoryScreen} and {@code CuriosScreen}, {@code Slot.Section.EQUIPMENT}
 * spans from the armor column {@code (8,8)} across the player portrait to the offhand slot
 * {@code (77,62)}. Inheriting {@link AbstractWidget#isMouseOver(double, double)} causes
 * {@code ContainerEventHandler.getChildAt} to hit the {@link SlotGroup} before buttons
 * added during {@code ScreenEvent.Init.Post} (such as Aether's {@code AccessoryButton} at
 * {@code (27,68)} and Macabre's {@code EyeButton} at {@code (77,44)}), swallowing clicks.
 */
@Mixin(AbstractWidget.class)
public abstract class SlotGroupHitTestMixin {
    @Inject(method = "isMouseOver(DD)Z", at = @At("RETURN"), cancellable = true)
    private void oalgocraft$narrowSlotGroupHitTest(
            double mouseX, double mouseY, CallbackInfoReturnable<Boolean> cir) {
        if (!cir.getReturnValueZ() || !((Object) this instanceof SlotGroup group)) {
            return;
        }
        for (SlotWidget slotWidget : group.children()) {
            if (slotWidget.slot().isActive() && slotWidget.isMouseOver(mouseX, mouseY)) {
                return;
            }
        }
        cir.setReturnValue(false);
    }
}
