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

    @Inject(method = "loadFrom", at = @At("HEAD"), cancellable = true)
    private static void oalgo$tryLoadCachedLanguage(
            ResourceManager resourceManager,
            List<String> languageStack,
            boolean defaultRightToLeft,
            CallbackInfoReturnable<ClientLanguage> cir) {
        OALGO$PENDING_FP.remove();
        if (!LanguageDiskCache.isEnabled() || resourceManager == null || languageStack == null || languageStack.isEmpty()) {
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
            Map<String, String> storage = ((ClientLanguageMixin) (Object) loaded).oalgo$getStorage();
            if (storage != null && !storage.isEmpty()) {
                LanguageDiskCache.save(PackFingerprint.resolveCacheDir(), languageStack, fp, storage);
            }
        } catch (Throwable ignored) {
        }
    }
}
