package com.oalgocraft.core.mem;

import com.google.common.cache.LoadingCache;
import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.mixin.EncoderCacheAccessor;
import java.util.ArrayList;
import java.util.List;
import java.util.WeakHashMap;
import java.util.concurrent.CompletableFuture;
import net.minecraft.util.EncoderCache;

/**
 * Weakly tracks live {@link EncoderCache} instances (vanilla {@code DataComponents} and modded)
 * so cached DFU/Codec encodings referencing world-scoped {@code RegistryOps} can be invalidated on
 * world disconnect, configuration finish, and datapack reloads instead of leaking across worlds.
 */
public final class EncoderCacheRegistry {
    private static final WeakHashMap<EncoderCache, Boolean> REGISTRY = new WeakHashMap<>();

    private EncoderCacheRegistry() {}

    public static void register(EncoderCache cache) {
        if (!MemOptConfig.ENCODER_CACHE_CLEAR || cache == null) {
            return;
        }
        synchronized (REGISTRY) {
            REGISTRY.put(cache, Boolean.TRUE);
        }
    }

    /**
     * Invalidates all registered {@link EncoderCache} instances and bumps the creative-tab memo
     * epoch so world transitions and datapack reloads start with clean caches.
     *
     * @return number of caches cleared
     */
    public static int clearAll(String reason) {
        CreativeTabMemoCache.invalidateAll();
        if (!MemOptConfig.ENCODER_CACHE_CLEAR) {
            return 0;
        }
        List<EncoderCache> snapshot;
        synchronized (REGISTRY) {
            if (REGISTRY.isEmpty()) {
                return 0;
            }
            snapshot = new ArrayList<>(REGISTRY.keySet());
        }
        int cleared = 0;
        for (EncoderCache cache : snapshot) {
            if (cache == null) {
                continue;
            }
            if (invalidateSingle(cache)) {
                cleared++;
            }
        }
        if (cleared > 0) {
            OalgoCraft.LOG.debug(
                    "[oalgocraft-mem] Cleared {} EncoderCache instance(s) on {}",
                    cleared,
                    reason);
        }
        return cleared;
    }

    /**
     * Attaches a completion callback to {@code future} so all registered {@link EncoderCache}
     * instances are cleared once the async resource load finishes (whether normally or
     * exceptionally), closing 0-player datapack reload and initial server load gaps.
     */
    public static <T> CompletableFuture<T> attachClearOnCompletion(
            CompletableFuture<T> future, String reason) {
        if (future == null) {
            return null;
        }
        return future.whenComplete((result, error) -> clearAll(reason));
    }

    static boolean invalidateSingle(EncoderCache cache) {
        if (cache instanceof EncoderCacheAccessor accessor) {
            LoadingCache<?, ?> backing = accessor.oalgocraft$getCache();
            if (backing != null) {
                backing.invalidateAll();
                return true;
            }
        }
        return false;
    }

    static int trackedCount() {
        synchronized (REGISTRY) {
            return REGISTRY.size();
        }
    }

    static void resetForTest() {
        synchronized (REGISTRY) {
            REGISTRY.clear();
        }
    }
}
