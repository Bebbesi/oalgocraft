package com.oalgocraft.client.mixin;

import com.oalgocraft.client.util.LegacyFluidNames;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.resources.language.ClientLanguage;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Shows names like "Creosote Oil" instead of "fluid.immersiveengineering.creosote", see {@link LegacyFluidNames}. */
@Mixin(ClientLanguage.class)
public abstract class LegacyFluidNamesMixin {
    @Unique
    private static final String OALGOCRAFT$MISS = new String();

    @Unique
    private static final int OALGOCRAFT$MAX_CACHE_ENTRIES = 2048;

    @Shadow
    @Final
    private Map<String, String> storage;

    @Unique
    private volatile ConcurrentHashMap<String, String> oalgocraft$legacyFluidCache;

    @Inject(method = "getOrDefault", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$oldFluidName(String key, String fallback, CallbackInfoReturnable<String> cir) {
        if (key == null || !key.startsWith("fluid.")) {
            return;
        }
        String direct = this.storage.get(key);
        if (direct != null) {
            cir.setReturnValue(direct);
            return;
        }
        String name = this.oalgocraft$resolveLegacyFluid(key);
        if (name != null) {
            cir.setReturnValue(name);
        }
    }

    @Inject(method = "has", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$hasOldFluidName(String key, CallbackInfoReturnable<Boolean> cir) {
        if (key == null || !key.startsWith("fluid.")) {
            return;
        }
        if (this.storage.containsKey(key)) {
            cir.setReturnValue(true);
            return;
        }
        if (this.oalgocraft$resolveLegacyFluid(key) != null) {
            cir.setReturnValue(true);
        }
    }

    @Unique
    private String oalgocraft$resolveLegacyFluid(String key) {
        ConcurrentHashMap<String, String> cache = this.oalgocraft$legacyFluidCache;
        if (cache != null) {
            String cached = cache.get(key);
            if (cached != null) {
                return cached == OALGOCRAFT$MISS ? null : cached;
            }
        }
        String resolved = LegacyFluidNames.find(this.storage, key);
        if (cache == null) {
            synchronized (this) {
                cache = this.oalgocraft$legacyFluidCache;
                if (cache == null) {
                    cache = new ConcurrentHashMap<>(32);
                    this.oalgocraft$legacyFluidCache = cache;
                }
            }
        }
        if (cache.size() < OALGOCRAFT$MAX_CACHE_ENTRIES) {
            cache.putIfAbsent(key, resolved != null ? resolved : OALGOCRAFT$MISS);
        }
        return resolved;
    }
}
