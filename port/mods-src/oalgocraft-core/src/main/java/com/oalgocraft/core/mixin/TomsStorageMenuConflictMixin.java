package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.RecipeBookMenu;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeHolder;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Captures Recipe Book placement hints and prepares the acting player's selected recipe prior to
 * shift-crafting on Tom's Simple Storage {@code CraftingTerminalMenu}. Uses {@code @At("HEAD")}
 * hooks exclusively. Gated by {@code OalgoMixinPlugin}.
 */
@Pseudo
@Mixin(targets = "com.tom.storagemod.menu.CraftingTerminalMenu", remap = false)
public abstract class TomsStorageMenuConflictMixin {
    @Inject(
            method = "handlePlacement(ZZLnet/minecraft/world/item/crafting/RecipeHolder;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/player/Inventory;)Lnet/minecraft/world/inventory/RecipeBookMenu$PostPlaceAction;",
            at = @At("HEAD"),
            remap = false,
            require = 1)
    private void oalgocraft$tomsCapturePlacementHint(
            boolean useMaxItems,
            boolean isCreative,
            RecipeHolder<?> recipe,
            ServerLevel level,
            Inventory playerInventory,
            CallbackInfoReturnable<RecipeBookMenu.PostPlaceAction> cir) {
        CraftingConflictManager.onTomsHandlePlacement(
                (AbstractContainerMenu) (Object) this, recipe, playerInventory);
    }

    @Inject(
            method = "shiftClickItems(Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/item/ItemStack;",
            at = @At("HEAD"),
            remap = false,
            require = 1)
    private void oalgocraft$tomsPrepareShiftCraft(
            Player player,
            int index,
            CallbackInfoReturnable<ItemStack> cir) {
        if (index == 0) {
            CraftingConflictManager.onTomsBeforeShiftCraft((AbstractContainerMenu) (Object) this, player);
        }
    }
}
