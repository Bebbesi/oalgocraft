package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.CraftingMenu;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import org.jspecify.annotations.Nullable;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Intercepts vanilla {@code CraftingMenu.slotChangedCraftingGrid} when FastWorkbench does not
 * handle the menu (priority 1100 runs after FastWorkbench's priority-1000 redirect).
 */
@Mixin(value = CraftingMenu.class, priority = 1100)
public abstract class CraftingMenuConflictMixin {
    @Inject(method = "slotChangedCraftingGrid", at = @At("HEAD"), cancellable = true, require = 1)
    private static void oalgocraft$applyConflictSelection(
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
