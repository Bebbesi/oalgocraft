package com.oalgocraft.core.client.perf;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;
import java.util.function.Function;
import net.minecraft.util.Mth;
import net.minecraft.util.Util;

/**
 * Helpers that cut client resource-reload and model-baking overhead without altering vanilla
 * behavior or third-party mixin hooks.
 */
public final class ClientReloadPerfHelper {
    private static final int MIN_BATCH_ITEMS = 256;

    private ClientReloadPerfHelper() {}

    /**
     * Evaluates {@code loader} over {@code items} in bounded worker chunks instead of scheduling
     * tens of thousands of individual {@code CompletableFuture.supplyAsync} tasks (e.g. 45K sprites
     * in {@code SpriteLoader.runSpriteSuppliers}). Preserves exact input order and filters nulls.
     */
    public static <T, R> CompletableFuture<List<R>> runBatchedNonNull(
            List<T> items, Function<T, R> loader, Executor executor) {
        int total = items.size();
        if (total == 0) {
            return CompletableFuture.completedFuture(List.of());
        }
        int maxTasks = Math.max(1, Util.maxAllowedExecutorThreads() * 4);
        if (total < MIN_BATCH_ITEMS || maxTasks <= 1) {
            return CompletableFuture.supplyAsync(() -> {
                List<R> out = new ArrayList<>(total);
                for (int i = 0; i < total; i++) {
                    R value = loader.apply(items.get(i));
                    if (value != null) {
                        out.add(value);
                    }
                }
                return out;
            }, executor);
        }

        int batchSize = Mth.positiveCeilDiv(total, maxTasks);
        int numBatches = Mth.positiveCeilDiv(total, batchSize);
        @SuppressWarnings("unchecked")
        List<R>[] partials = new List[numBatches];
        CompletableFuture<?>[] futures = new CompletableFuture<?>[numBatches];

        for (int b = 0; b < numBatches; b++) {
            final int batchIdx = b;
            final int from = b * batchSize;
            final int to = Math.min(total, from + batchSize);
            futures[b] = CompletableFuture.runAsync(() -> {
                List<R> local = new ArrayList<>(to - from);
                for (int i = from; i < to; i++) {
                    R value = loader.apply(items.get(i));
                    if (value != null) {
                        local.add(value);
                    }
                }
                partials[batchIdx] = local;
            }, executor);
        }

        return CompletableFuture.allOf(futures).thenApply(ignored -> {
            int nonNullCount = 0;
            for (int b = 0; b < numBatches; b++) {
                if (partials[b] != null) {
                    nonNullCount += partials[b].size();
                }
            }
            List<R> merged = new ArrayList<>(nonNullCount);
            for (int b = 0; b < numBatches; b++) {
                List<R> local = partials[b];
                if (local != null && !local.isEmpty()) {
                    merged.addAll(local);
                }
            }
            return merged;
        });
    }

    /**
     * Evaluates {@code entryLoader} over a resource map in bounded worker chunks instead of
     * submitting one {@code CompletableFuture} per resource, returning a pre-sized {@link HashMap}
     * with exact key/value parity (null values omitted).
     */
    public static <K, V, K2, V2> CompletableFuture<Map<K2, V2>> loadMapBatched(
            Map<K, V> resources,
            java.util.function.BiConsumer<Map.Entry<K, V>, java.util.function.BiConsumer<K2, V2>> entryLoader,
            Executor executor) {
        int total = resources.size();
        if (total == 0) {
            return CompletableFuture.completedFuture(Map.of());
        }
        @SuppressWarnings("unchecked")
        Map.Entry<K, V>[] entries = resources.entrySet().toArray(Map.Entry[]::new);
        int maxTasks = Math.max(1, Util.maxAllowedExecutorThreads() * 4);
        if (total < MIN_BATCH_ITEMS || maxTasks <= 1) {
            return CompletableFuture.supplyAsync(() -> {
                Map<K2, V2> out = HashMap.newHashMap(total);
                for (Map.Entry<K, V> entry : entries) {
                    entryLoader.accept(entry, (k, v) -> {
                        if (v != null) {
                            out.put(k, v);
                        }
                    });
                }
                return out;
            }, executor);
        }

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
                for (int i = from; i < to; i++) {
                    entryLoader.accept(entries[i], (k, v) -> {
                        if (v != null) {
                            pairs.add(k);
                            pairs.add(v);
                        }
                    });
                }
                localPairs[batchIdx] = pairs;
            }, executor);
        }

        return CompletableFuture.allOf(futures).thenApply(ignored -> {
            int totalPairs = 0;
            for (int b = 0; b < numBatches; b++) {
                if (localPairs[b] != null) {
                    totalPairs += localPairs[b].size() >>> 1;
                }
            }
            Map<K2, V2> merged = HashMap.newHashMap(totalPairs);
            for (int b = 0; b < numBatches; b++) {
                ArrayList<Object> pairs = localPairs[b];
                if (pairs == null) {
                    continue;
                }
                for (int i = 0, n = pairs.size(); i < n; i += 2) {
                    @SuppressWarnings("unchecked")
                    K2 k = (K2) pairs.get(i);
                    @SuppressWarnings("unchecked")
                    V2 v = (V2) pairs.get(i + 1);
                    merged.put(k, v);
                }
            }
            return merged;
        });
    }

    /**
     * Fast {@code ModelManager.createBlockStateToModelDispatch} helper.
     *
     * <p>When {@code bakedModels} is already an {@link IdentityHashMap} (or after single-pass
     * missing-state validation), avoids allocating and rehashing a duplicate 2M-entry
     * {@link IdentityHashMap} (~64 MiB array + 2M probes), while ensuring every missing
     * {@code BlockState} is logged and populated identically.</p>
     */
    public static <S, M> Map<S, M> buildBlockStateDispatch(
            Map<S, M> bakedModels,
            M missingModel,
            Iterable<? extends Iterable<S>> allBlocksStates,
            java.util.function.Consumer<S> missingLogger) {
        Map<S, M> dispatch = (bakedModels instanceof IdentityHashMap<S, M>)
                ? bakedModels
                : new IdentityHashMap<>(bakedModels);
        for (Iterable<S> states : allBlocksStates) {
            for (S state : states) {
                if (!dispatch.containsKey(state)) {
                    dispatch.put(state, missingModel);
                    if (dispatch != bakedModels) {
                        bakedModels.putIfAbsent(state, missingModel);
                    }
                    missingLogger.accept(state);
                }
            }
        }
        return dispatch;
    }

    /**
     * Computes effective atlas padding matching {@code oalgocraft-client}'s {@code SpriteLoaderMixin}:
     * {@code blocks.png} zeroes {@code anisotropyBit} when {@code atlasPaddingOpt} is enabled so
     * {@code AtlasStitchCache} hashes and caches the exact same padding that {@code Stitcher} uses.
     */
    public static int computeEffectiveAtlasAnisotropyBit(
            String atlasLocation, int mipLevel, int rawAnisotropyBit, boolean atlasPaddingOpt) {
        if (atlasPaddingOpt && mipLevel > 0 && "minecraft:textures/atlas/blocks.png".equals(atlasLocation)) {
            return 0;
        }
        return rawAnisotropyBit;
    }

    public static int computeEffectiveAtlasPadding(
            String atlasLocation, int mipLevel, int rawAnisotropyBit, boolean atlasPaddingOpt) {
        if (atlasPaddingOpt && mipLevel <= 0) {
            return 0;
        }
        int effectiveAniso = computeEffectiveAtlasAnisotropyBit(
                atlasLocation, mipLevel, rawAnisotropyBit, atlasPaddingOpt);
        return 1 << mipLevel << (int) Math.clamp((long) (effectiveAniso - 1), 0L, 4L);
    }
}
