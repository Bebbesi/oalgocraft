package com.oalgocraft.client.mixin;

import com.google.gson.Gson;
import com.google.gson.reflect.TypeToken;
import com.oalgocraft.client.cache.PackFingerprint;
import com.oalgocraft.client.cache.SoundDefinitionsAdapter;
import com.oalgocraft.client.cache.SoundDefinitionsDiskCache;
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
        if (!SoundDefinitionsDiskCache.isEnabled() || manager == null) {
            return;
        }
        try {
            PackFingerprint fp = PackFingerprint.forResourceManager(manager);
            Path cacheDir = PackFingerprint.resolveCacheDir();
            List<SoundDefinitionsDiskCache.CachedRegistration> cached = SoundDefinitionsDiskCache.load(cacheDir, fp);

            Object preparations = oalgo$newPreparations();
            SoundManagerPreparationsInvoker invoker = (SoundManagerPreparationsInvoker) preparations;

            try (Zone ignored = profiler.zone("list")) {
                invoker.oalgo$listResources(manager);
            }

            if (cached != null) {
                try (Zone ignored = profiler.zone("oalgo_sound_cache_replay")) {
                    for (SoundDefinitionsDiskCache.CachedRegistration entry : cached) {
                        invoker.oalgo$handleRegistration(
                                SoundDefinitionsAdapter.eventIdentifier(entry),
                                SoundDefinitionsAdapter.toRegistration(entry));
                    }
                }
                cir.setReturnValue(preparations);
                return;
            }

            // Cache miss: parse sounds.json identically to vanilla and record entries for disk cache
            List<SoundDefinitionsDiskCache.CachedRegistration> recorded = new ArrayList<>(2048);
            boolean cacheEligible = true;
            for (String namespace : manager.getNamespaces()) {
                try (Zone ignored = profiler.zone(namespace)) {
                    for (Resource resource : manager.getResourceStack(Identifier.fromNamespaceAndPath(namespace, "sounds.json"))) {
                        profiler.push(resource.sourcePackId());
                        try (Reader reader = resource.openAsReader()) {
                            profiler.push("parse");
                            Map<String, SoundEventRegistration> map = GsonHelper.fromJson(GSON, reader, SOUND_EVENT_REGISTRATION_TYPE);
                            profiler.popPush("register");
                            if (map != null) {
                                for (Map.Entry<String, SoundEventRegistration> entry : map.entrySet()) {
                                    Identifier eventLoc = Identifier.fromNamespaceAndPath(namespace, entry.getKey());
                                    SoundEventRegistration reg = entry.getValue();
                                    invoker.oalgo$handleRegistration(eventLoc, reg);
                                    if (cacheEligible) {
                                        SoundDefinitionsDiskCache.CachedRegistration adapted =
                                                SoundDefinitionsAdapter.fromRegistration(eventLoc, reg);
                                        if (adapted == null) {
                                            cacheEligible = false;
                                        } else {
                                            recorded.add(adapted);
                                        }
                                    }
                                }
                            }
                            profiler.pop();
                        } catch (RuntimeException ex) {
                            cacheEligible = false;
                            LOGGER.warn("Invalid {} in resourcepack: '{}'", "sounds.json", resource.sourcePackId(), ex);
                        }
                        profiler.pop();
                    }
                } catch (IOException ignored) {
                    cacheEligible = false;
                }
            }

            if (cacheEligible) {
                SoundDefinitionsDiskCache.save(cacheDir, fp, recorded);
            }
            cir.setReturnValue(preparations);
        } catch (Throwable ignored) {
            // Fall through cleanly to vanilla SoundManager.prepare
        }
    }
}
