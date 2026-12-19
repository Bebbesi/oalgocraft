package com.oalgocraft.playtest.mixin.profiler;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.playtest.RegistryLoadTaskAccess;
import com.oalgocraft.playtest.StartupProfiler;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;
import net.minecraft.core.HolderGetter;
import net.minecraft.resources.RegistryDataLoader;
import net.minecraft.resources.RegistryLoadTask;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(RegistryDataLoader.class)
public abstract class RegistryDataLoaderMixin {
    @WrapOperation(
            method = "lambda$load$0",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/resources/RegistryLoadTask;load(Lnet/minecraft/core/HolderGetter$Provider;Ljava/util/concurrent/Executor;)Ljava/util/concurrent/CompletableFuture;"
            )
    )
    private static CompletableFuture<?> oalgo$wrapRegistryLoad(
            RegistryLoadTask<?> task,
            HolderGetter.Provider lookup,
            Executor executor,
            Operation<CompletableFuture<?>> original
    ) {
        long start = System.nanoTime();
        String name = task instanceof RegistryLoadTaskAccess acc
                ? acc.oalgo$registryKey().identifier().toString()
                : task.getClass().getSimpleName();
        CompletableFuture<?> future = original.call(task, lookup, executor);
        return future.whenComplete((v, err) -> StartupProfiler.recordSlow("registry_load", name, System.nanoTime() - start));
    }
}
