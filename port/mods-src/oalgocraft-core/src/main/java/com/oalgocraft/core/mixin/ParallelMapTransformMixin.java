package com.oalgocraft.core.mixin;

import com.oalgocraft.core.perf.OalgoPerfFlags;
import com.oalgocraft.core.perf.ParallelMapTransformHelper;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;
import java.util.function.BiFunction;
import net.minecraft.util.Mth;
import net.minecraft.util.thread.ParallelMapTransform;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Eliminates {@code synchronized (result)} monitor contention and mid-copy {@link HashMap}
 * rehashing in {@code ParallelMapTransform$BatchedTaskSplitter} (measured at 3,747ms monitor wait
 * + 707 samples during MC 26.4 model baking across 2.12M block states).
 *
 * <p>Computes all transformed values lock-free into a flat {@code Object[]} array across batched
 * worker tasks, then assembles a pre-sized zero-rehash {@link HashMap#newHashMap(int)} in one
 * sequential pass once all batches complete.
 */
@Mixin(ParallelMapTransform.class)
public abstract class ParallelMapTransformMixin {
    @Inject(
            method = "schedule(Ljava/util/Map;Ljava/util/function/BiFunction;ILjava/util/concurrent/Executor;)Ljava/util/concurrent/CompletableFuture;",
            at = @At("HEAD"),
            cancellable = true)
    private static <K, U, V> void oalgocraft$lockFreeBatchedTransform(
            Map<K, U> input,
            BiFunction<K, U, V> operation,
            int maxTasks,
            Executor executor,
            CallbackInfoReturnable<CompletableFuture<Map<K, V>>> cir) {
        if (!OalgoPerfFlags.FAST_PARALLEL_MAP_TRANSFORM || input == null) {
            return;
        }
        int size = input.size();
        if (size <= 1 || size <= maxTasks || maxTasks <= 0) {
            return;
        }

        ParallelMapTransformHelper.EntrySnapshot snapshot = ParallelMapTransformHelper.snapshotEntries(input);
        final int count = snapshot.count();
        if (count == 0) {
            cir.setReturnValue(CompletableFuture.completedFuture(Map.of()));
            return;
        }
        if (count <= 1 || count <= maxTasks) {
            return;
        }
        final Object[] keys = snapshot.keys();
        final Object[] values = snapshot.values();
        final Object[] outputs = new Object[count];
        final int batchSize = Mth.positiveCeilDiv(count, maxTasks);
        final int numBatches = Mth.positiveCeilDiv(count, batchSize);
        final CompletableFuture<?>[] futures = new CompletableFuture<?>[numBatches];

        for (int b = 0; b < numBatches; b++) {
            final int from = b * batchSize;
            final int to = Math.min(count, from + batchSize);
            futures[b] = CompletableFuture.runAsync(
                    () -> {
                        for (int i = from; i < to; i++) {
                            @SuppressWarnings("unchecked")
                            K k = (K) keys[i];
                            @SuppressWarnings("unchecked")
                            U u = (U) values[i];
                            outputs[i] = operation.apply(k, u);
                            values[i] = null;
                        }
                    },
                    executor);
        }

        final boolean preserveIdentity = input instanceof IdentityHashMap<?, ?>;
        CompletableFuture<Map<K, V>> combined = CompletableFuture.allOf(futures).thenApply(ignored -> {
            Map<K, V> result = preserveIdentity
                    ? new IdentityHashMap<>(count)
                    : HashMap.newHashMap(count);
            for (int i = 0; i < count; i++) {
                @SuppressWarnings("unchecked")
                V v = (V) outputs[i];
                if (v != null) {
                    @SuppressWarnings("unchecked")
                    K k = (K) keys[i];
                    result.put(k, v);
                }
            }
            return result;
        });
        cir.setReturnValue(combined);
    }
}
