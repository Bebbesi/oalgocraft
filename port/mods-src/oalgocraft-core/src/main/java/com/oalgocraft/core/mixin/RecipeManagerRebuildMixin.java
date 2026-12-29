package com.oalgocraft.core.mixin;

import com.oalgocraft.core.resources.RebuiltRecipes;
import java.util.Collection;
import java.util.List;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeManager;
import net.minecraft.world.item.crafting.RecipeMap;
import org.jspecify.annotations.Nullable;
import org.spongepowered.asm.mixin.Dynamic;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Mutable;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;
import ttv.migami.jeg.gun.MagazineModeRules;

/**
 * Keeps the recipes that mods add while the game runs.
 *
 * <p>Just Enough Guns hides a few of its own recipes, but for that it rebuilds the whole list from the data packs when
 * the server starts. That dropped every recipe that is not in a data pack: the seeds of Mystical Agriculture, all
 * jetpacks and the generated recipes of Slice and Dice and Create Dragons Plus.
 *
 * <p>The priority is higher than the default, because the method belongs to a mixin of that mod.
 */
@Mixin(value = RecipeManager.class, priority = 2000)
public abstract class RecipeManagerRebuildMixin {
    @Shadow
    @Final
    @Mutable
    private RecipeMap recipes;

    @Shadow
    @Final
    @Mutable
    private Collection<RecipeHolder<?>> learnableRecipes;

    @Unique
    private @Nullable RecipeMap oalgocraft$beforeRebuild;

    @Dynamic("Added by MagazineModeRecipeMixin of Just Enough Guns")
    @Inject(method = "jeg$applyMagazineMode", at = @At("HEAD"), remap = false, require = 0)
    private void oalgocraft$rememberRecipes(boolean magazineMode, CallbackInfoReturnable<Boolean> cir) {
        this.oalgocraft$beforeRebuild = this.recipes;
    }

    @Dynamic("Added by MagazineModeRecipeMixin of Just Enough Guns")
    @Inject(method = "jeg$applyMagazineMode", at = @At("RETURN"), remap = false, require = 0)
    private void oalgocraft$keepOtherRecipes(boolean magazineMode, CallbackInfoReturnable<Boolean> cir) {
        RecipeMap before = this.oalgocraft$beforeRebuild;
        this.oalgocraft$beforeRebuild = null;
        if (before == null || before == this.recipes) {
            return;
        }
        List<RecipeHolder<?>> merged = RebuiltRecipes.merge(
                before.values(),
                this.recipes.values(),
                recipe -> recipe.id().identifier().toString(),
                id -> MagazineModeRules.allows(id, magazineMode),
                id -> MagazineModeRules.allows(id, !magazineMode));
        this.recipes = RecipeMap.createClient(merged);
        List<RecipeHolder<?>> learnable = new java.util.ArrayList<>(merged.size());
        for (int i = 0, n = merged.size(); i < n; i++) {
            RecipeHolder<?> recipe = merged.get(i);
            if (!recipe.value().isSpecial()) {
                learnable.add(recipe);
            }
        }
        this.learnableRecipes = List.copyOf(learnable);
    }
}
