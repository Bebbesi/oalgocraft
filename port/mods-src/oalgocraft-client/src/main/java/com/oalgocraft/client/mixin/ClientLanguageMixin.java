package com.oalgocraft.client.mixin;

import com.oalgocraft.client.cache.LanguageDiskCache;
import com.oalgocraft.client.cache.PackFingerprint;
import net.minecraft.client.resources.language.ClientLanguage;
import net.minecraft.server.packs.resources.ResourceManager;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.gen.Accessor;
import org.spongepowered.asm.mixin.gen.Invoker;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

import java.nio.file.Path;
import java.util.List;
import java.util.Map;

@Mixin(ClientLanguage.class)
public abstract class ClientLanguageMixin {
    @Unique
    private static final ThreadLocal<PackFingerprint> OALGO$PENDING_FP = new ThreadLocal<>();

    @Invoker("<init>")
    private static ClientLanguage oalgo$create(Map<String, String> storage, boolean defaultRightToLeft) {
        throw new AssertionError();
    }

    @Accessor("storage")
    abstract Map<String, String> oalgo$getStorage();

    @Accessor("componentStorage")
    abstract Map<String, net.minecraft.network.chat.Component> oalgo$getComponentStorage();

    @Inject(method = "loadFrom", at = @At("HEAD"), cancellable = true)
    private static void oalgo$tryLoadCachedLanguage(
            ResourceManager resourceManager,
            List<String> languageStack,
            boolean defaultRightToLeft,
            CallbackInfoReturnable<ClientLanguage> cir) {
        OALGO$PENDING_FP.remove();
        if (!LanguageDiskCache.shouldUseDiskCache() || resourceManager == null || languageStack == null || languageStack.isEmpty()) {
            return;
        }
        try {
            PackFingerprint fp = PackFingerprint.forResourceManager(resourceManager);
            Path cacheDir = PackFingerprint.resolveCacheDir();
            Map<String, String> cached = LanguageDiskCache.load(cacheDir, languageStack, fp);
            if (cached != null) {
                cir.setReturnValue(oalgo$create(Map.copyOf(cached), defaultRightToLeft));
                return;
            }
            OALGO$PENDING_FP.set(fp);
        } catch (Throwable ignored) {
            OALGO$PENDING_FP.remove();
        }
    }

    @Inject(method = "loadFrom", at = @At("RETURN"))
    private static void oalgo$saveCachedLanguage(
            ResourceManager resourceManager,
            List<String> languageStack,
            boolean defaultRightToLeft,
            CallbackInfoReturnable<ClientLanguage> cir) {
        PackFingerprint fp = OALGO$PENDING_FP.get();
        OALGO$PENDING_FP.remove();
        if (fp == null || !LanguageDiskCache.isEnabled()) {
            return;
        }
        ClientLanguage loaded = cir.getReturnValue();
        if (loaded == null) {
            return;
        }
        try {
            ClientLanguageMixin accessor = (ClientLanguageMixin) (Object) loaded;
            Map<String, net.minecraft.network.chat.Component> componentStorage = accessor.oalgo$getComponentStorage();
            // LanguageDiskCache serializes string entries only; skip saving if componentStorage is non-empty so
            // getComponent() entries are never wiped on subsequent disk-cache hits.
            if (componentStorage != null && !componentStorage.isEmpty()) {
                return;
            }
            Map<String, String> storage = accessor.oalgo$getStorage();
            if (LanguageDiskCache.isLazyDynamicMap(storage)) {
                LanguageDiskCache.markDynamicLanguagesObserved();
                return;
            }
            if (storage != null && !storage.isEmpty()) {
                LanguageDiskCache.save(PackFingerprint.resolveCacheDir(), languageStack, fp, storage);
            }
        } catch (Throwable ignored) {
        }
    }
}
