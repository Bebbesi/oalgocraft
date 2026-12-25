package com.oalgocraft.client.mixin;

import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.Slot;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Draws the contents of a storage drawer in the window; see {@link RefinedStorageScreenMixin} for the reason. */
@Pseudo
@Mixin(targets = "com.jaquadro.minecraft.storagedrawers.inventory.DrawerScreen")
public abstract class DrawerScreenMixin extends AbstractContainerScreen<AbstractContainerMenu> {
    private DrawerScreenMixin(AbstractContainerMenu menu, Inventory inventory, Component title) {
        super(menu, inventory, title);
    }

    @Inject(method = "extractDrawerSlot", remap = false, at = @At("HEAD"))
    private void oalgocraft$moveToWindow(GuiGraphicsExtractor graphics, Slot slot, CallbackInfo ci) {
        graphics.pose().pushMatrix();
        graphics.pose().translate(this.leftPos, this.topPos);
    }

    @Inject(method = "extractDrawerSlot", remap = false, at = @At("RETURN"))
    private void oalgocraft$moveBack(GuiGraphicsExtractor graphics, Slot slot, CallbackInfo ci) {
        graphics.pose().popMatrix();
    }
}
