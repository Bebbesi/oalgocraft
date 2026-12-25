package com.oalgocraft.client.mixin;

import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.AbstractContainerMenu;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Draws the filters of the Refined Storage machines in their slots.
 *
 * <p>Minecraft 26.4 no longer moves the drawing to the corner of the window before it draws the slots. Refined Storage
 * still counts on that. Its filter icons ended up in the top left corner of the game, and the slots looked empty.
 */
@Pseudo
@Mixin(targets = "com.refinedmods.refinedstorage.common.support.AbstractBaseScreen")
public abstract class RefinedStorageScreenMixin extends AbstractContainerScreen<AbstractContainerMenu> {
    private RefinedStorageScreenMixin(AbstractContainerMenu menu, Inventory inventory, Component title) {
        super(menu, inventory, title);
    }

    @Inject(method = "extractSlots", remap = false, at = @At(value = "INVOKE", target =
            "Lcom/refinedmods/refinedstorage/common/support/AbstractBaseScreen;"
                    + "renderResourceSlots(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V"))
    private void oalgocraft$moveToWindow(GuiGraphicsExtractor graphics, CallbackInfo ci) {
        graphics.pose().pushMatrix();
        graphics.pose().translate(this.leftPos, this.topPos);
    }

    @Inject(method = "extractSlots", remap = false, at = @At("RETURN"))
    private void oalgocraft$moveBack(GuiGraphicsExtractor graphics, CallbackInfo ci) {
        graphics.pose().popMatrix();
    }
}
