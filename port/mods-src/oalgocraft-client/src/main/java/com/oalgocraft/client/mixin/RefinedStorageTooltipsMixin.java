package com.oalgocraft.client.mixin;

import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.AbstractContainerMenu;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;

/**
 * Shows the tooltips of Refined Storage again.
 *
 * <p>Minecraft 26.4 no longer has {@code extractTooltip}: vanilla slots show their own tooltip. Refined Storage still
 * puts every other tooltip there, such as the items in a grid, the filters and the side buttons, and nothing called it.
 */
@Pseudo
@Mixin(targets = "com.refinedmods.refinedstorage.common.support.AbstractBaseScreen")
public abstract class RefinedStorageTooltipsMixin extends AbstractContainerScreen<AbstractContainerMenu> {
    private RefinedStorageTooltipsMixin(AbstractContainerMenu menu, Inventory inventory, Component title) {
        super(menu, inventory, title);
    }

    @Shadow(remap = false)
    protected abstract void extractTooltip(GuiGraphicsExtractor graphics, int mouseX, int mouseY);

    @Override
    public void extractRenderState(GuiGraphicsExtractor graphics) {
        super.extractRenderState(graphics);
        graphics.nextStratum();
        this.extractTooltip(graphics, graphics.mouseX(), graphics.mouseY());
    }
}
