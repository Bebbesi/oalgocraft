package com.oalgocraft.playtest.mixin.profiler;

import com.oalgocraft.playtest.StartupProfiler;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;
import net.minecraft.commands.Commands;
import net.minecraft.core.LayeredRegistryAccess;
import net.minecraft.core.Registry;
import net.minecraft.server.RegistryLayer;
import net.minecraft.server.ReloadableServerResources;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.server.permissions.PermissionSet;
import net.minecraft.world.flag.FeatureFlagSet;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(ReloadableServerResources.class)
public abstract class ReloadableServerResourcesMixin {
    @Unique
    private static final ThreadLocal<Long> oalgo$rsrStart = new ThreadLocal<>();

    @Inject(method = "loadResources", at = @At("HEAD"))
    private static void oalgo$onLoadHead(
            ResourceManager resourceManager,
            LayeredRegistryAccess<RegistryLayer> registryAccess,
            List<Registry.PendingTags<?>> updatedContextTags,
            FeatureFlagSet enabledFeatures,
            Commands.CommandSelection commandSelection,
            PermissionSet functionCompilationPermissions,
            Executor backgroundExecutor,
            Executor gameExecutor,
            CallbackInfoReturnable<CompletableFuture<ReloadableServerResources>> cir
    ) {
        oalgo$rsrStart.set(System.nanoTime());
    }

    @Inject(method = "loadResources", at = @At("RETURN"))
    private static void oalgo$onLoadReturn(
            ResourceManager resourceManager,
            LayeredRegistryAccess<RegistryLayer> registryAccess,
            List<Registry.PendingTags<?>> updatedContextTags,
            FeatureFlagSet enabledFeatures,
            Commands.CommandSelection commandSelection,
            PermissionSet functionCompilationPermissions,
            Executor backgroundExecutor,
            Executor gameExecutor,
            CallbackInfoReturnable<CompletableFuture<ReloadableServerResources>> cir
    ) {
        Long start = oalgo$rsrStart.get();
        oalgo$rsrStart.remove();
        CompletableFuture<ReloadableServerResources> future = cir.getReturnValue();
        if (start != null && future != null) {
            long s = start;
            future.whenComplete((v, err) ->
                    StartupProfiler.recordAlways("reloadable_server_resources", "loadResources", System.nanoTime() - s));
        }
    }
}
