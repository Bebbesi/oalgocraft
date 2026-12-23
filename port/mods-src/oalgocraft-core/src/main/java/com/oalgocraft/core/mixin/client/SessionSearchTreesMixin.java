package com.oalgocraft.core.mixin.client;

import java.lang.ref.WeakReference;
import java.util.concurrent.CompletableFuture;
import net.minecraft.client.ClientRecipeBook;
import net.minecraft.client.gui.screens.recipebook.RecipeCollection;
import net.minecraft.client.multiplayer.SessionSearchTrees;
import net.minecraft.client.searchtree.SearchTree;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Defers vanilla {@code SessionSearchTrees.updateRecipes(ClientRecipeBook, Level)} until the
 * player actually queries {@link SessionSearchTrees#recipes()} (vanilla Recipe Book search).
 *
 * <p>In large modpacks (~75,000+ recipes), eagerly building the recipe tooltip search tree on
 * every world join saturates {@code Worker-Main-*} threads (45.7% of all Phase 4 CPU in JFR)
 * and drives heavy GC pauses during {@code Loading terrain...}, even though modded players
 * rarely open the vanilla Recipe Book. Uses {@link WeakReference}s so disconnected
 * {@link Level}/{@link ClientRecipeBook} instances are never retained.
 */
@Mixin(SessionSearchTrees.class)
public abstract class SessionSearchTreesMixin {
    @Shadow
    private CompletableFuture<SearchTree<RecipeCollection>> recipeSearch;

    @Shadow
    public abstract void updateRecipes(ClientRecipeBook recipeBook, Level level);

    @Unique
    private WeakReference<ClientRecipeBook> oalgocraft$deferredRecipeBook;

    @Unique
    private WeakReference<Level> oalgocraft$deferredLevel;

    @Unique
    private boolean oalgocraft$recipesDirty;

    @Unique
    private boolean oalgocraft$buildingRecipes;

    @Inject(method = "updateRecipes", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$deferRecipeSearchBuild(ClientRecipeBook recipeBook, Level level, CallbackInfo ci) {
        if (this.oalgocraft$buildingRecipes) {
            return;
        }
        this.oalgocraft$deferredRecipeBook = new WeakReference<>(recipeBook);
        this.oalgocraft$deferredLevel = new WeakReference<>(level);
        this.oalgocraft$recipesDirty = true;
        this.recipeSearch = CompletableFuture.completedFuture(SearchTree.empty());
        ci.cancel();
    }

    @Inject(method = "recipes", at = @At("HEAD"))
    private void oalgocraft$buildRecipeSearchOnDemand(CallbackInfoReturnable<SearchTree<RecipeCollection>> cir) {
        if (!this.oalgocraft$recipesDirty) {
            return;
        }
        this.oalgocraft$recipesDirty = false;
        WeakReference<ClientRecipeBook> bookRef = this.oalgocraft$deferredRecipeBook;
        WeakReference<Level> levelRef = this.oalgocraft$deferredLevel;
        this.oalgocraft$deferredRecipeBook = null;
        this.oalgocraft$deferredLevel = null;
        ClientRecipeBook book = bookRef != null ? bookRef.get() : null;
        Level level = levelRef != null ? levelRef.get() : null;
        if (book != null && level != null) {
            this.oalgocraft$buildingRecipes = true;
            try {
                this.updateRecipes(book, level);
            } finally {
                this.oalgocraft$buildingRecipes = false;
            }
        }
    }
}
