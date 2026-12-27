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
 * Runs at priority 900 (before FastWorkbench's priority-1000 redirect) solely to preserve
 * {@code recipeHint} from Recipe Book / JEI placement clicks before FastWorkbench cancels
 * {@code CraftingMenu.slotChangedCraftingGrid} and queues a deferred update without the hint.
 */
@Mixin(value = CraftingMenu.class, priority = 900)
public abstract class CraftingMenuHintMixin {
    @Inject(method = "slotChangedCraftingGrid", at = @At("HEAD"), require = 1)
    private static void oalgocraft$captureRecipeHintBeforeFastBench(
            AbstractContainerMenu menu,
            ServerLevel level,
            Player player,
            CraftingContainer container,
            ResultContainer resultSlots,
            @Nullable RecipeHolder<CraftingRecipe> recipeHint,
            CallbackInfo ci) {
        if (recipeHint != null) {
            CraftingConflictManager.recordRecipeHint(menu, player, recipeHint);
        }
    }
}
