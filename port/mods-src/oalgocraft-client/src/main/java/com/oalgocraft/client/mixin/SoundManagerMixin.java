package com.oalgocraft.client.mixin;

import com.google.gson.Gson;
import com.google.gson.reflect.TypeToken;
import com.oalgocraft.client.cache.PackFingerprint;
import com.oalgocraft.client.cache.SoundDefinitionsAdapter;
import com.oalgocraft.client.cache.SoundDefinitionsDiskCache;
import com.oalgocraft.client.util.PotatoMode;
import net.minecraft.client.resources.sounds.SoundEventRegistration;
import net.minecraft.client.sounds.SoundManager;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.Resource;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.util.GsonHelper;
import net.minecraft.util.profiling.ProfilerFiller;
import net.minecraft.util.profiling.Zone;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

import java.io.IOException;
import java.io.Reader;
import java.lang.reflect.Constructor;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@Mixin(SoundManager.class)
public abstract class SoundManagerMixin {
    @Shadow
    @Final
    private static Logger LOGGER;

    @Shadow
    @Final
    private static Gson GSON;

    @Shadow
    @Final
    private static TypeToken<Map<String, SoundEventRegistration>> SOUND_EVENT_REGISTRATION_TYPE;

    @Unique
    private static volatile Constructor<?> oalgo$prepCtor;

    @Unique
    private static Object oalgo$newPreparations() throws Exception {
        Constructor<?> ctor = oalgo$prepCtor;
        if (ctor == null) {
            Class<?> cls = Class.forName("net.minecraft.client.sounds.SoundManager$Preparations");
            ctor = cls.getDeclaredConstructor();
            ctor.setAccessible(true);
            oalgo$prepCtor = ctor;
        }
        return ctor.newInstance();
    }

    @Inject(
            method = "prepare(Lnet/minecraft/server/packs/resources/ResourceManager;Lnet/minecraft/util/profiling/ProfilerFiller;)Lnet/minecraft/client/sounds/SoundManager$Preparations;",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgo$prepareWithDiskCache(
            ResourceManager manager,
            ProfilerFiller profiler,
            CallbackInfoReturnable<Object> cir) {
        boolean cacheEnabled = SoundDefinitionsDiskCache.isEnabled();
        boolean potatoMode = PotatoMode.isEnabled();
        if ((!cacheEnabled && !potatoMode) || manager == null) {
            return;
        }
        try {
            PackFingerprint fp = null;
            Path cacheDir = null;
            List<SoundDefinitionsDiskCache.CachedRegistration> cached = null;
            if (cacheEnabled) {
                fp = PackFingerprint.forResourceManager(manager);
                cacheDir = PackFingerprint.resolveCacheDir();
                cached = SoundDefinitionsDiskCache.load(cacheDir, fp);
            }

            Object preparations = oalgo$newPreparations();
            SoundManagerPreparationsInvoker invoker = (SoundManagerPreparationsInvoker) preparations;

            try (Zone ignored = profiler.zone("list")) {
                invoker.oalgo$listResources(manager);
            }

            if (cached != null) {
                try (Zone ignored = profiler.zone("oalgo_sound_cache_replay")) {
                    for (int i = 0, n = cached.size(); i < n; i++) {
                        SoundDefinitionsDiskCache.CachedRegistration entry = cached.get(i);
                        invoker.oalgo$handleRegistration(
                                SoundDefinitionsAdapter.eventIdentifier(entry),
                                SoundDefinitionsAdapter.toRegistration(entry, potatoMode));
                    }
                }
                cir.setReturnValue(preparations);
                return;
            }

            // Cache miss (or cache disabled in Potato Mode): parse sounds.json identically to vanilla
            boolean cacheEligible = cacheEnabled;
            List<SoundDefinitionsDiskCache.CachedRegistration> recorded =
                    cacheEligible ? new ArrayList<>(2048) : null;
            for (String namespace : manager.getNamespaces()) {
                try (Zone ignored = profiler.zone(namespace)) {
                    for (Resource resource : manager.getResourceStack(Identifier.fromNamespaceAndPath(namespace, "sounds.json"))) {
                        profiler.push(resource.sourcePackId());
                        try (Reader reader = resource.openAsReader()) {
                            profiler.push("parse");
                            try {
                                Map<String, SoundEventRegistration> map = GsonHelper.fromJson(GSON, reader, SOUND_EVENT_REGISTRATION_TYPE);
                                profiler.popPush("register");
                                if (map != null) {
                                    for (Map.Entry<String, SoundEventRegistration> entry : map.entrySet()) {
                                        SoundEventRegistration reg = entry.getValue();
                                        if (reg == null) {
                                            continue;
                                        }
                                        Identifier eventLoc = Identifier.fromNamespaceAndPath(namespace, entry.getKey());
                                        invoker.oalgo$handleRegistration(
                                                eventLoc,
                                                potatoMode ? SoundDefinitionsAdapter.withoutPreload(reg) : reg);
                                        if (cacheEligible) {
                                            SoundDefinitionsDiskCache.CachedRegistration adapted =
                                                    SoundDefinitionsAdapter.fromRegistration(eventLoc, reg);
                                            if (adapted == null) {
                                                cacheEligible = false;
                                                recorded.clear();
                                            } else {
                                                recorded.add(adapted);
                                            }
                                        }
                                    }
                                }
                            } finally {
                                profiler.pop();
                            }
                        } catch (IOException | RuntimeException ex) {
                            if (cacheEligible) {
                                cacheEligible = false;
                                recorded.clear();
                            }
                            LOGGER.warn("Invalid {} in resourcepack: '{}'", "sounds.json", resource.sourcePackId(), ex);
                        } finally {
                            profiler.pop();
                        }
                    }
                }
            }

            if (cacheEligible && !recorded.isEmpty()) {
                SoundDefinitionsDiskCache.save(cacheDir, fp, recorded);
            }
            cir.setReturnValue(preparations);
        } catch (Throwable t) {
            LOGGER.debug("[oalgocraft-cache] SoundManager disk cache skipped, falling back to vanilla: {}", t.toString());
        }
    }
}
