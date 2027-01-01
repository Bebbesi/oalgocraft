package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Integrates sticky crafting conflict selection into Simple Storage Network's
 * {@code ContainerNetwork} crafting table & crafting remote (including shift-craft).
 * Gated by {@code OalgoMixinPlugin}.
 */
@Pseudo
@Mixin(targets = "com.lothrazar.storagenetwork.gui.ContainerNetwork", remap = false)
public abstract class StorageNetworkConflictMixin {
    @Shadow(remap = false)
    protected Player player;

    @Shadow(remap = false)
    protected CraftingRecipe recipeCurrent;

    @Inject(
            method = "findMatchingRecipe(ILnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/inventory/CraftingContainer;Lnet/minecraft/world/inventory/ResultContainer;)V",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 1)
    private void oalgocraft$ssnConflictFindRecipe(
            int containerId,
            Level level,
            Player player,
            CraftingContainer craftMatrix,
            ResultContainer craftResult,
            CallbackInfo ci) {
        if (level.isClientSide()) {
            return;
        }
        AbstractContainerMenu self = (AbstractContainerMenu) (Object) this;
        this.recipeCurrent = CraftingConflictManager.onStorageNetworkSlotChanged(
                self, level, player, craftMatrix, craftResult);
        ci.cancel();
    }

    @Inject(
            method = "findMatchingRecipeClient(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/inventory/CraftingContainer;Lnet/minecraft/world/inventory/ResultContainer;)V",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 1)
    private void oalgocraft$ssnConflictResolveShiftRecipe(
            Level level,
            CraftingContainer craftMatrix,
            ResultContainer craftResult,
            CallbackInfo ci) {
        AbstractContainerMenu self = (AbstractContainerMenu) (Object) this;
        CraftingRecipe resolved = CraftingConflictManager.resolveStorageNetworkStickyRecipe(
                self, level, this.player, craftMatrix);
        if (resolved != null) {
            this.recipeCurrent = resolved;
            ci.cancel();
        }
    }
}
