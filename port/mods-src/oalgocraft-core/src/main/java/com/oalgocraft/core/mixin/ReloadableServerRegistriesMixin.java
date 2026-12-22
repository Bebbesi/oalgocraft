package com.oalgocraft.core.mixin;

import com.oalgocraft.core.compat.ProductiveBeesConditions;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;
import net.minecraft.core.LayeredRegistryAccess;
import net.minecraft.core.Registry;
import net.minecraft.server.RegistryLayer;
import net.minecraft.server.ReloadableServerRegistries;
import net.minecraft.server.packs.resources.ResourceManager;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Runs before recipes are parsed, on world load and on {@code /reload}. See {@link ProductiveBeesConditions}. */
@Mixin(ReloadableServerRegistries.class)
public abstract class ReloadableServerRegistriesMixin {
    @Inject(method = "reload", at = @At("HEAD"))
    private static void oalgocraft$refreshBeeConditions(
            LayeredRegistryAccess<RegistryLayer> context,
            List<Registry.PendingTags<?>> updatedContextTags,
            ResourceManager resources,
            Executor executor,
            CallbackInfoReturnable<CompletableFuture<ReloadableServerRegistries.LoadResult>> cir
    ) {
        ProductiveBeesConditions.refresh(resources);
    }
}
