package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.core.crafting.CraftingConflictManager;
import java.util.List;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;

/**
 * Attributes Refined Storage Crafting Grid {@code transferRecipe} (JEI {@code +}) and {@code clear}
 * packets to the acting {@code gridPlayer} so shared grids never fall back to arbitrary viewer
 * order. Gated by {@code OalgoMixinPlugin}.
 */
@Pseudo
@Mixin(targets = "com.refinedmods.refinedstorage.common.grid.AbstractCraftingGridContainerMenu", remap = false)
public abstract class RefinedStorageMenuConflictMixin {
    @Shadow(remap = false)
    @Final
    private Player gridPlayer;

    @WrapMethod(method = "transferRecipe(Ljava/util/List;)V", remap = false, require = 1)
    private void oalgocraft$rsAttributeTransferRecipe(List<?> recipe, Operation<Void> original) {
        boolean pushed = CraftingConflictManager.pushActingPlayer((AbstractContainerMenu) (Object) this, this.gridPlayer);
        try {
            original.call(recipe);
        } finally {
            if (pushed) {
                CraftingConflictManager.popActingPlayer();
            }
        }
    }

    @WrapMethod(method = "clear(Z)V", remap = false, require = 1)
    private void oalgocraft$rsAttributeClearMatrix(boolean toPlayerInventory, Operation<Void> original) {
        boolean pushed = CraftingConflictManager.pushActingPlayer((AbstractContainerMenu) (Object) this, this.gridPlayer);
        try {
            original.call(toPlayerInventory);
        } finally {
            if (pushed) {
                CraftingConflictManager.popActingPlayer();
            }
        }
    }
}
