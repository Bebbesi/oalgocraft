package com.oalgocraft.core.mixin;

import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.world.item.Item;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * NeoForge keeps one ItemResource per item, with the default components of the moment. It drops it when all components
 * are bound again, but not when a mod (or LegacyDataMapBridge) binds the components of a single item later. The old
 * resource then never matches a real stack, and machines cannot take the item out of a container: a Refined Storage importer
 * left apples in the chest. Drop the resource on every change.
 */
@Mixin(Holder.Reference.class)
public abstract class HolderReferenceMixin<T> {
    @Shadow
    private T value;

    @Inject(method = "bindComponents", at = @At("TAIL"))
    private void oalgocraft$dropStaleResource(DataComponentMap components, CallbackInfo ci) {
        if (value instanceof Item item) item.resetDefaultResource();
    }
}
