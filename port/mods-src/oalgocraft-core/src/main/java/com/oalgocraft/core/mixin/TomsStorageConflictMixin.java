package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.world.entity.player.Player;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Integrates per-player sticky crafting conflict resolution into Tom's Simple Storage
 * {@code CraftingTerminalBlockEntity}. Uses {@code @At("HEAD")} hooks exclusively so companion
 * bytecode fixes inside Tom's method bodies never conflict. Gated by {@code OalgoMixinPlugin}.
 */
@Pseudo
@Mixin(targets = "com.tom.storagemod.block.entity.CraftingTerminalBlockEntity", remap = false)
public abstract class TomsStorageConflictMixin {
    @Inject(
            method = "onCraftingMatrixChanged()V",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 1)
    private void oalgocraft$tomsCraftingMatrixConflict(CallbackInfo ci) {
        if (CraftingConflictManager.onTomsCraftingMatrixChanged(this)) {
            ci.cancel();
        }
    }

    @Inject(
            method = "craft(Lnet/minecraft/world/entity/player/Player;)V",
            at = @At("HEAD"),
            remap = false,
            require = 1)
    private void oalgocraft$tomsPreparePlayerRecipeBeforeCraft(Player player, CallbackInfo ci) {
        CraftingConflictManager.onTomsBeforeCraft(this, player);
    }

    @Inject(
            method = "polymorphUpdate(Lnet/minecraft/world/entity/player/Player;)V",
            at = @At("HEAD"),
            remap = false,
            require = 1)
    private void oalgocraft$tomsTrackPolymorphActingPlayer(Player player, CallbackInfo ci) {
        CraftingConflictManager.onTomsPolymorphUpdate(this, player);
    }
}
