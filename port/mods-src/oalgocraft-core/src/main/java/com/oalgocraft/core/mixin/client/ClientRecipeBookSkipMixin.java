package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.mem.MemOptConfig;
import java.util.List;
import java.util.Map;
import net.minecraft.client.ClientRecipeBook;
import net.minecraft.client.gui.screens.recipebook.RecipeCollection;
import net.minecraft.world.item.crafting.ExtendedRecipeBookCategory;
import net.minecraft.world.item.crafting.display.RecipeDisplayEntry;
import net.minecraft.world.item.crafting.display.RecipeDisplayId;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Skips client-side {@link ClientRecipeBook} entry indexing and collection rebuilds when JEI is
 * loaded (saving join-time CPU and client RAM across 75,000+ recipes).
 *
 * <p>Client-only: server-side {@code ServerRecipeBook} and advancement recipe-unlock triggers are
 * never touched. Disable with {@code -Doalgocraft.disableRecipeBook=false}.
 */
@Mixin(ClientRecipeBook.class)
public abstract class ClientRecipeBookSkipMixin {
    @Shadow
    private Map<ExtendedRecipeBookCategory, List<RecipeCollection>> collectionsByTab;

    @Shadow
    private List<RecipeCollection> allCollections;

    @Inject(
            method = "add(Lnet/minecraft/world/item/crafting/display/RecipeDisplayEntry;)V",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgocraft$skipAddRecipeDisplay(RecipeDisplayEntry display, CallbackInfo ci) {
        if (MemOptConfig.shouldSkipClientRecipeBook()) {
            ci.cancel();
        }
    }

    @Inject(
            method = "addHighlight(Lnet/minecraft/world/item/crafting/display/RecipeDisplayId;)V",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgocraft$skipAddHighlight(RecipeDisplayId id, CallbackInfo ci) {
        if (MemOptConfig.shouldSkipClientRecipeBook()) {
            ci.cancel();
        }
    }

    @Inject(method = "rebuildCollections()V", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$skipRebuildCollections(CallbackInfo ci) {
        if (MemOptConfig.shouldSkipClientRecipeBook()) {
            this.collectionsByTab = Map.of();
            this.allCollections = List.of();
            ci.cancel();
        }
    }
}
