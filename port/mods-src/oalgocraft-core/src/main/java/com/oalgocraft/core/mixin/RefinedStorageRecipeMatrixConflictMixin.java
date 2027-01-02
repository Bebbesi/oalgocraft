package com.oalgocraft.core.mixin;

import com.oalgocraft.core.crafting.CraftingConflictManager;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Integrates sticky crafting conflict resolution into Refined Storage's {@code RecipeMatrix}
 * whenever at least one player has a Crafting Grid open viewing it. Gated by {@code OalgoMixinPlugin}.
 */
@Pseudo
@Mixin(targets = "com.refinedmods.refinedstorage.common.support.RecipeMatrix", remap = false)
public abstract class RefinedStorageRecipeMatrixConflictMixin {
    @Inject(
            method = "<init>",
            at = @At("TAIL"),
            remap = false,
            require = 1)
    private void oalgocraft$rsRegisterRecipeMatrix(CallbackInfo ci) {
        CraftingConflictManager.onRefinedStorageRecipeMatrixCreated(this);
    }

    @Inject(
            method = "updateResult(Lnet/minecraft/world/level/Level;)V",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 1)
    private void oalgocraft$rsUpdateResultConflict(Level level, CallbackInfo ci) {
        if (CraftingConflictManager.onRefinedStorageUpdateResult(this, level)) {
            ci.cancel();
        }
    }
}
