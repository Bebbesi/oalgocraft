package com.oalgocraft.client.mixin;

import com.oalgocraft.client.adastra.AdAstraRecipes;
import java.util.List;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeManager;
import net.minecraft.world.item.crafting.RecipeType;
import org.jspecify.annotations.Nullable;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Minecraft 26.4 has no recipe manager on the client, so Ad Astra found no recipes there. The planet menu showed no
 * cost for a space station and did not let the player build one.
 */
@Pseudo
@Mixin(targets = "earth.terrarium.adastra.compat264.Pass36Compat", remap = false)
abstract class AdAstraRecipesMixin {
    @Inject(method = "getAllRecipesFor", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$useReceivedRecipes(@Nullable RecipeManager manager, @Nullable RecipeType<?> type,
                                                      CallbackInfoReturnable<List<RecipeHolder<?>>> result) {
        if (manager == null && type != null) result.setReturnValue(AdAstraRecipes.ofType(type));
    }
}
