package com.oalgocraft.core.worldgen.fast;

/**
 * Kill-switch configuration for fast worldgen & chunk lookup optimizations.
 */
public final class FastWorldgenConfig {
    public static final String PROP_FLAT_CLIMATE = "oalgocraft.worldgen.flat_climate";
    public static final String PROP_BATCHED_CLIMATE = "oalgocraft.worldgen.batched_climate";
    public static final String PROP_FAST_CHUNK_CACHE = "oalgocraft.worldgen.fast_chunk_cache";

    private FastWorldgenConfig() {
    }

    public static boolean isFlatClimateEnabled() {
        return isEnabled(PROP_FLAT_CLIMATE);
    }

    public static boolean isBatchedClimateEnabled() {
        return isEnabled(PROP_BATCHED_CLIMATE);
    }

    public static boolean isFastChunkCacheEnabled() {
        return isEnabled(PROP_FAST_CHUNK_CACHE);
    }

    private static boolean isEnabled(String key) {
        String prop = System.getProperty(key);
        if (prop == null) {
            return true;
        }
        return !prop.equalsIgnoreCase("false") && !prop.equals("0");
    }
}
