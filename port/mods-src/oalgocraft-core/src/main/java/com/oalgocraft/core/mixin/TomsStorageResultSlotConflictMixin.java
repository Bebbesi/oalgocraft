package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.world.Container;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.ResultSlot;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;

/**
 * Returns each viewer's independently resolved output stack on Tom's Simple Storage
 * {@code CraftingTerminalMenu$Result} so two players sharing a terminal never clobber each
 * other's output preview or crafted result. Gated by {@code OalgoMixinPlugin}.
 */
@Pseudo
@Mixin(targets = "com.tom.storagemod.menu.CraftingTerminalMenu$Result", remap = false)
public abstract class TomsStorageResultSlotConflictMixin extends ResultSlot {
    protected TomsStorageResultSlotConflictMixin(
            Player player, CraftingContainer craftSlots, Container container, int slot, int x, int y) {
        super(player, craftSlots, container, slot, x, y);
    }

    @Override
    public ItemStack getItem() {
        ItemStack perViewer = CraftingConflictManager.resolveTomsResultSlotItem(
                this, ((ResultSlotAccessor) this).oalgocraft$getPlayer());
        return perViewer != null ? perViewer : super.getItem();
    }

    @Override
    public ItemStack remove(int amount) {
        CraftingConflictManager.onTomsBeforeResultRemove(
                this, ((ResultSlotAccessor) this).oalgocraft$getPlayer());
        return super.remove(amount);
    }
}
