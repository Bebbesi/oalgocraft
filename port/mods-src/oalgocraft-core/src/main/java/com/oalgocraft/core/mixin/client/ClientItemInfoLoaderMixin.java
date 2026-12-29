package com.oalgocraft.core.mixin.client;

import com.google.gson.JsonElement;
import com.mojang.serialization.DynamicOps;
import com.mojang.serialization.JsonOps;
import com.oalgocraft.core.perf.OalgoPerfFlags;
import com.oalgocraft.core.resources.StripedZipFilePool;
import java.io.Reader;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionStage;
import java.util.concurrent.Executor;
import net.minecraft.client.renderer.item.ClientItem;
import net.minecraft.client.resources.model.ClientItemInfoLoader;
import net.minecraft.core.RegistryAccess;
import net.minecraft.resources.FileToIdConverter;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.Resource;
import net.minecraft.util.Mth;
import net.minecraft.util.PlaceholderLookupProvider;
import net.minecraft.util.StrictJsonParser;
import net.minecraft.util.Util;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Optimizes client item model loading by chunking 35K+ item JSON reads into bounded worker
 * batches (reusing a thread-local {@link PlaceholderLookupProvider} when no placeholders are
 * registered) and stops scheduling / suppresses {@code zip file closed} ERROR noise once the
 * client has entered shutdown.
 */
@Mixin(ClientItemInfoLoader.class)
public abstract class ClientItemInfoLoaderMixin {
    @Shadow
    @Final
    private static Logger LOGGER;

    @Shadow
    @Final
    private static FileToIdConverter LISTER;

    @Inject(method = "lambda$scheduleLoad$1", at = @At("HEAD"), cancellable = true)
    private static void oalgo$batchedScheduleLoad(
            RegistryAccess.Frozen staticRegistries,
            Executor executor,
            Map<Identifier, Resource> resources,
            CallbackInfoReturnable<CompletionStage<ClientItemInfoLoader.LoadedClientInfos>> cir) {
        if (!OalgoPerfFlags.FAST_BATCHED_RELOAD || resources == null || resources.size() < 256) {
            return;
        }
        int total = resources.size();
        @SuppressWarnings("unchecked")
        Map.Entry<Identifier, Resource>[] entries = resources.entrySet().toArray(Map.Entry[]::new);
        int maxTasks = Math.max(1, Util.maxAllowedExecutorThreads() * 4);
        int batchSize = Mth.positiveCeilDiv(total, maxTasks);
        int numBatches = Mth.positiveCeilDiv(total, batchSize);
        @SuppressWarnings("unchecked")
        ArrayList<Object>[] localPairs = new ArrayList[numBatches];
        CompletableFuture<?>[] futures = new CompletableFuture<?>[numBatches];

        for (int b = 0; b < numBatches; b++) {
            final int batchIdx = b;
            final int from = b * batchSize;
            final int to = Math.min(total, from + batchSize);
            futures[b] = CompletableFuture.runAsync(() -> {
                ArrayList<Object> pairs = new ArrayList<>((to - from) * 2);
                // Reuse one PlaceholderLookupProvider + DynamicOps across the batch whenever
                // no placeholders are registered (99.9% of item JSONs), allocating fresh only
                // if a placeholder was actually registered.
                PlaceholderLookupProvider lookup = new PlaceholderLookupProvider(staticRegistries);
                DynamicOps<JsonElement> ops = lookup.createSerializationContext(JsonOps.INSTANCE);
                for (int i = from; i < to; i++) {
                    if (StripedZipFilePool.isClientStopping()) {
                        break;
                    }
                    Map.Entry<Identifier, Resource> entry = entries[i];
                    Identifier resourceId = entry.getKey();
                    Resource resource = entry.getValue();
                    Identifier modelId = LISTER.fileToId(resourceId);
                    try (Reader reader = resource.openAsReader()) {
                        ClientItem parsedInfo = ClientItem.CODEC
                                .parse(ops, StrictJsonParser.parse(reader))
                                .ifError(error -> LOGGER.error(
                                        "Couldn't parse item model '{}' from pack '{}': {}",
                                        modelId, resource.sourcePackId(), error.message()))
                                .result()
                                .orElse(null);
                        if (parsedInfo != null && lookup.hasRegisteredPlaceholders()) {
                            parsedInfo = parsedInfo.withRegistrySwapper(lookup.createSwapper());
                        }
                        if (lookup.hasRegisteredPlaceholders()) {
                            lookup = new PlaceholderLookupProvider(staticRegistries);
                            ops = lookup.createSerializationContext(JsonOps.INSTANCE);
                        }
                        if (parsedInfo != null) {
                            pairs.add(modelId);
                            pairs.add(parsedInfo);
                        }
                    } catch (Exception e) {
                        if (lookup.hasRegisteredPlaceholders()) {
                            lookup = new PlaceholderLookupProvider(staticRegistries);
                            ops = lookup.createSerializationContext(JsonOps.INSTANCE);
                        }
                        if (!StripedZipFilePool.isClientStopping()
                                || !StripedZipFilePool.isZipFileClosedException(e)) {
                            LOGGER.error(
                                    "Failed to open item model {} from pack '{}'",
                                    resourceId, resource.sourcePackId(), e);
                        }
                    }
                }
                localPairs[batchIdx] = pairs;
            }, executor);
        }

        cir.setReturnValue(CompletableFuture.allOf(futures).thenApply(ignored -> {
            int totalPairs = 0;
            for (int b = 0; b < numBatches; b++) {
                if (localPairs[b] != null) {
                    totalPairs += localPairs[b].size() >>> 1;
                }
            }
            Map<Identifier, ClientItem> merged = HashMap.newHashMap(totalPairs);
            for (int b = 0; b < numBatches; b++) {
                ArrayList<Object> pairs = localPairs[b];
                if (pairs == null) {
                    continue;
                }
                for (int i = 0, n = pairs.size(); i < n; i += 2) {
                    merged.put((Identifier) pairs.get(i), (ClientItem) pairs.get(i + 1));
                }
            }
            return new ClientItemInfoLoader.LoadedClientInfos(merged);
        }));
    }

    @Inject(method = "lambda$scheduleLoad$2", at = @At("HEAD"), cancellable = true)
    private static void oalgo$skipSchedulingItemModelOnShutdown(CallbackInfo ci) {
        if (StripedZipFilePool.isClientStopping()) {
            ci.cancel();
        }
    }

    @Redirect(
            method = "lambda$scheduleLoad$3",
            at = @At(
                    value = "INVOKE",
                    target = "Lorg/slf4j/Logger;error(Ljava/lang/String;[Ljava/lang/Object;)V",
                    remap = false
            )
    )
    private static void oalgo$suppressZipClosedErrorOnShutdown(Logger logger, String format, Object[] args) {
        if (StripedZipFilePool.isClientStopping()
                && args != null
                && args.length > 0
                && args[args.length - 1] instanceof Throwable error
                && StripedZipFilePool.isZipFileClosedException(error)) {
            return;
        }
        logger.error(format, args);
    }
}
