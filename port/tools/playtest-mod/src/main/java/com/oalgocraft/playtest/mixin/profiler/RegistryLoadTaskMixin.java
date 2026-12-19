package com.oalgocraft.playtest.mixin.profiler;

import com.oalgocraft.playtest.RegistryLoadTaskAccess;
import com.oalgocraft.playtest.StartupProfiler;
import java.util.Map;
import java.util.Optional;
import net.minecraft.core.Registry;
import net.minecraft.resources.RegistryLoadTask;
import net.minecraft.resources.ResourceKey;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(RegistryLoadTask.class)
public abstract class RegistryLoadTaskMixin<T> implements RegistryLoadTaskAccess {
    @Shadow
    protected abstract ResourceKey<? extends Registry<T>> registryKey();

    @Unique
    private static final ThreadLocal<Long> oalgo$taskStart = new ThreadLocal<>();

    @Override
    public ResourceKey<? extends Registry<?>> oalgo$registryKey() {
        return this.registryKey();
    }

    @Inject(method = "freezeRegistry", at = @At("HEAD"))
    private void oalgo$onFreezeHead(Map<ResourceKey<?>, Exception> errors, CallbackInfoReturnable<Boolean> cir) {
        oalgo$taskStart.set(System.nanoTime());
    }

    @Inject(method = "freezeRegistry", at = @At("RETURN"))
    private void oalgo$onFreezeReturn(Map<ResourceKey<?>, Exception> errors, CallbackInfoReturnable<Boolean> cir) {
        Long start = oalgo$taskStart.get();
        oalgo$taskStart.remove();
        if (start != null) {
            StartupProfiler.recordSlow("registry_freeze", registryKey().identifier().toString(), System.nanoTime() - start);
        }
    }

    @Inject(method = "validateRegistry", at = @At("HEAD"))
    private void oalgo$onValidateHead(Map<ResourceKey<?>, Exception> errors, CallbackInfoReturnable<Optional<Registry<T>>> cir) {
        oalgo$taskStart.set(System.nanoTime());
    }

    @Inject(method = "validateRegistry", at = @At("RETURN"))
    private void oalgo$onValidateReturn(Map<ResourceKey<?>, Exception> errors, CallbackInfoReturnable<Optional<Registry<T>>> cir) {
        Long start = oalgo$taskStart.get();
        oalgo$taskStart.remove();
        if (start != null) {
            StartupProfiler.recordSlow("registry_validate", registryKey().identifier().toString(), System.nanoTime() - start);
        }
    }
}
