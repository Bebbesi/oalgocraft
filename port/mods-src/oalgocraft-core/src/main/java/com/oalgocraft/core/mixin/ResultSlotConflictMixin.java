package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.core.NonNullList;
import net.minecraft.world.inventory.ResultSlot;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Fixes vanilla {@code ResultSlot.getRemainingItems} so non-default selected conflicting recipes
 * compute remainders from the {@code RecipeCraftingHolder}'s active {@code recipeUsed} rather than
 * querying {@code RecipeManager.getRecipeFor} (which always returns the first/default recipe).
 */
@Mixin(ResultSlot.class)
public abstract class ResultSlotConflictMixin {
    @Inject(method = "getRemainingItems", at = @At("HEAD"), cancellable = true, require = 1)
    private void oalgocraft$useSelectedRecipeRemainingItems(
            CraftingInput input,
            Level level,
            CallbackInfoReturnable<NonNullList<ItemStack>> cir) {
        NonNullList<ItemStack> remaining = CraftingConflictManager.resolveResultSlotRemainingItems(
                ((Slot) (Object) this).container, input, level);
        if (remaining != null) {
            cir.setReturnValue(remaining);
        }
    }
}
