package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.AbstractCraftingMenu;
import net.minecraft.world.inventory.RecipeBookMenu;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Captures the explicit recipe clicked in the vanilla Recipe Book for ALL {@link AbstractCraftingMenu}
 * subclasses (including 2x2 {@code InventoryMenu}, which does not override {@code finishPlacingRecipe}
 * to forward the hint to {@code CraftingMenu.slotChangedCraftingGrid}).
 */
@Mixin(AbstractCraftingMenu.class)
public abstract class AbstractCraftingMenuHintMixin {
    @SuppressWarnings("unchecked")
    @Inject(method = "handlePlacement", at = @At("HEAD"), require = 1)
    private void oalgocraft$captureRecipeBookPlacementHint(
            boolean useMaxItems,
            boolean isCreative,
            RecipeHolder<?> recipe,
            ServerLevel level,
            Inventory playerInventory,
            CallbackInfoReturnable<RecipeBookMenu.PostPlaceAction> cir) {
        if (recipe != null && recipe.value() instanceof CraftingRecipe && playerInventory != null) {
            CraftingConflictManager.recordRecipeHint(
                    (AbstractContainerMenu) (Object) this,
                    playerInventory.player,
                    (RecipeHolder<CraftingRecipe>) recipe);
        }
    }
}
