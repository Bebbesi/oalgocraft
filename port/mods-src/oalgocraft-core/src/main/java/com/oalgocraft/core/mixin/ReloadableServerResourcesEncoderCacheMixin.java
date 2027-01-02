package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.ModifyReturnValue;
import com.oalgocraft.core.mem.EncoderCacheRegistry;
import java.util.concurrent.CompletableFuture;
import net.minecraft.server.ReloadableServerResources;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Clears all tracked {@code EncoderCache} instances when {@link ReloadableServerResources#loadResources}
 * completes, closing the lifecycle gap for initial server loads and 0-player datapack reloads where
 * {@code OnDatapackSyncEvent} does not fire.
 */
@Mixin(ReloadableServerResources.class)
public abstract class ReloadableServerResourcesEncoderCacheMixin {
    @ModifyReturnValue(method = "loadResources", at = @At("RETURN"))
    private static CompletableFuture<ReloadableServerResources> oalgocraft$clearEncoderCachesOnLoadResources(
            CompletableFuture<ReloadableServerResources> future) {
        return EncoderCacheRegistry.attachClearOnCompletion(future, "server-resources-loaded");
    }
}
