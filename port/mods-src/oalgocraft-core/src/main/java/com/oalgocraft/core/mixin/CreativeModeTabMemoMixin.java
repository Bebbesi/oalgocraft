package com.oalgocraft.core.mixin;

import com.oalgocraft.core.mem.CreativeTabMemoCache;
import com.oalgocraft.core.mem.MemOptConfig;
import java.util.Collection;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Memoizes {@link CreativeModeTab#buildContents(CreativeModeTab.ItemDisplayParameters)} per tab
 * against the active cache epoch and {@code (enabledFeatures, hasPermissions, holders)} identity.
 *
 * <p>Complements {@code oalgocraft-client}'s {@code CreativeModeTabsMixin} (which hooks
 * {@code CreativeModeTabs.tryRebuildTabContents} and {@code buildAllTabContents}) by eliminating
 * redundant per-tab rebuilds triggered directly on {@link CreativeModeTab#buildContents}.
 */
@Mixin(CreativeModeTab.class)
public abstract class CreativeModeTabMemoMixin {
    @Shadow
    private Collection<ItemStack> displayItems;

    @Unique
    private CreativeTabMemoCache.TabMemoState oalgocraft$lastBuild;

    @Inject(
            method = "buildContents(Lnet/minecraft/world/item/CreativeModeTab$ItemDisplayParameters;)V",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgocraft$skipRedundantTabBuild(
            CreativeModeTab.ItemDisplayParameters parameters,
            CallbackInfo ci) {
        if (!MemOptConfig.MEMOIZE_CREATIVE_TABS || parameters == null) {
            return;
        }
        CreativeTabMemoCache.TabMemoState last = this.oalgocraft$lastBuild;
        if (last != null
                && this.displayItems != null
                && last.matches(
                        CreativeTabMemoCache.currentEpoch(),
                        parameters.enabledFeatures(),
                        parameters.hasPermissions(),
                        parameters.holders())) {
            ci.cancel();
        }
    }

    @Inject(
            method = "buildContents(Lnet/minecraft/world/item/CreativeModeTab$ItemDisplayParameters;)V",
            at = @At("RETURN")
    )
    private void oalgocraft$recordTabBuild(
            CreativeModeTab.ItemDisplayParameters parameters,
            CallbackInfo ci) {
        if (!MemOptConfig.MEMOIZE_CREATIVE_TABS || parameters == null) {
            this.oalgocraft$lastBuild = null;
            return;
        }
        this.oalgocraft$lastBuild = CreativeTabMemoCache.capture(
                parameters.enabledFeatures(),
                parameters.hasPermissions(),
                parameters.holders());
    }
}
