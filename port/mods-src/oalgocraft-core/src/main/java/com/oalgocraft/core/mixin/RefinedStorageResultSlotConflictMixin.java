package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.world.Container;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.ResultSlot;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Isolates per-player output previews and activates the crafting player's selected recipe prior to
 * normal and shift-craft takes on Refined Storage's {@code CraftingGridResultSlot}. Gated by
 * {@code OalgoMixinPlugin}.
 */
@Pseudo
@Mixin(targets = "com.refinedmods.refinedstorage.common.grid.CraftingGridResultSlot", remap = false)
public abstract class RefinedStorageResultSlotConflictMixin extends ResultSlot {
    protected RefinedStorageResultSlotConflictMixin(
            Player player, CraftingContainer craftSlots, Container container, int slot, int x, int y) {
        super(player, craftSlots, container, slot, x, y);
    }

    @Override
    public ItemStack getItem() {
        ItemStack perViewer = CraftingConflictManager.resolveRefinedStorageSlotItem(
                this, ((ResultSlotAccessor) this).oalgocraft$getPlayer());
        return perViewer != null ? perViewer : super.getItem();
    }

    @Override
    public ItemStack remove(int amount) {
        CraftingConflictManager.onRefinedStorageBeforeCraft(
                this, ((ResultSlotAccessor) this).oalgocraft$getPlayer());
        return super.remove(amount);
    }

    @Inject(
            method = "onQuickCraft(Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/world/item/ItemStack;",
            at = @At("HEAD"),
            remap = false,
            require = 1)
    private void oalgocraft$rsActivateRecipeBeforeQuickCraft(
            Player player, CallbackInfoReturnable<ItemStack> cir) {
        CraftingConflictManager.onRefinedStorageBeforeCraft(this, player);
    }

    @Inject(
            method = "onTake(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)V",
            at = @At("HEAD"),
            remap = false,
            require = 1)
    private void oalgocraft$rsActivateRecipeBeforeTake(
            Player player, ItemStack stack, CallbackInfo ci) {
        CraftingConflictManager.onRefinedStorageBeforeCraft(this, player);
    }
}
