package com.oalgocraft.client.mixin;

import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.AbstractContainerMenu;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;

/** Shows energy, fuel and progress of these machines again; see {@link RefinedStorageTooltipsMixin} for the reason. */
@Pseudo
@Mixin(targets = {
        "com.blakebr0.extendedcrafting.client.screen.AdvancedAutoTableScreen",
        "com.blakebr0.extendedcrafting.client.screen.BasicAutoTableScreen",
        "com.blakebr0.extendedcrafting.client.screen.CompressorScreen",
        "com.blakebr0.extendedcrafting.client.screen.CraftingCoreScreen",
        "com.blakebr0.extendedcrafting.client.screen.EliteAutoTableScreen",
        "com.blakebr0.extendedcrafting.client.screen.UltimateAutoTableScreen",
        "com.blakebr0.mysticalagriculture.client.screen.EssenceFurnaceScreen",
        "com.blakebr0.mysticalagriculture.client.screen.HarvesterScreen",
        "com.blakebr0.mysticalagriculture.client.screen.OreInfuserScreen",
        "com.blakebr0.mysticalagriculture.client.screen.ReprocessorScreen",
        "com.blakebr0.mysticalagriculture.client.screen.SoulExtractorScreen",
        "com.blakebr0.mysticalagriculture.client.screen.SouliumSpawnerScreen"})
public abstract class MachineTooltipsMixin extends AbstractContainerScreen<AbstractContainerMenu> {
    private MachineTooltipsMixin(AbstractContainerMenu menu, Inventory inventory, Component title) {
        super(menu, inventory, title);
    }

    @Shadow(remap = false)
    protected abstract void extractTooltip(GuiGraphicsExtractor graphics);

    @Override
    public void extractRenderState(GuiGraphicsExtractor graphics) {
        super.extractRenderState(graphics);
        this.extractTooltip(graphics);
    }
}
