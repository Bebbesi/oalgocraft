package com.oalgocraft.client.mixin;

import net.minecraft.client.gui.screens.inventory.AbstractRecipeBookScreen;
import net.minecraft.client.gui.screens.recipebook.RecipeBookComponent;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes the vanilla {@link RecipeBookComponent} on {@link AbstractRecipeBookScreen}
 * so the crafting conflict cycler hides itself when the narrow-screen Recipe Book
 * covers the container grid and invalidates layout cleanly when visibility toggles.
 */
@Mixin(AbstractRecipeBookScreen.class)
public interface AbstractRecipeBookScreenAccessor {
    @Accessor("recipeBookComponent")
    RecipeBookComponent<?> oalgocraft$getRecipeBookComponent();
}
