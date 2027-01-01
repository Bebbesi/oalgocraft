package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import org.jspecify.annotations.Nullable;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Routes Cooking for Blockheads's {@code CuttingBoardMenu.slotChangedCraftingGrid} (which extends
 * {@code AbstractCraftingMenu} and thus inherits FastWorkbench's no-op {@code CraftResultSlotExt})
 * through {@link CraftingConflictManager}. Gated by {@code OalgoMixinPlugin}.
 */
@Pseudo
@Mixin(targets = "net.blay09.mods.cookingforblockheads.menu.CuttingBoardMenu", remap = false)
public abstract class CuttingBoardMenuConflictMixin {
    @Inject(
            method = "slotChangedCraftingGrid(Lnet/minecraft/world/inventory/AbstractContainerMenu;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/inventory/CraftingContainer;Lnet/minecraft/world/inventory/ResultContainer;Lnet/minecraft/world/item/crafting/RecipeHolder;)V",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 1)
    private static void oalgocraft$cuttingBoardConflictSlotChanged(
            AbstractContainerMenu menu,
            ServerLevel level,
            Player player,
            CraftingContainer container,
            ResultContainer resultSlots,
            @Nullable RecipeHolder<CraftingRecipe> recipeHint,
            CallbackInfo ci) {
        CraftingConflictManager.onVanillaSlotChanged(menu, level, player, container, resultSlots, recipeHint);
        ci.cancel();
    }
}
