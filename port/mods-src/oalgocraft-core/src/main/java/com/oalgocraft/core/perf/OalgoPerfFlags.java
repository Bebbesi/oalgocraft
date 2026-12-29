package com.oalgocraft.core.perf;

/**
 * Centralized feature toggles for OalgoCraft Core's MC 26.4 RAM & boot-time optimizations.
 *
 * <p>Every optimization defaults to enabled and can be disabled individually via
 * {@code -Doalgocraft.perf.<flag>=false} or globally via {@code -Doalgocraft.perf.all=false}
 * for clean A/B benchmarking or bisecting.
 */
public final class OalgoPerfFlags {
    private static final boolean ALL_ENABLED = readBoolean("oalgocraft.perf.all", true);

    public static final boolean MODEL_DEDUP =
            ALL_ENABLED && readBoolean("oalgocraft.perf.modelDedup", true);
    public static final boolean LAZY_DFU =
            ALL_ENABLED && readBoolean("oalgocraft.perf.lazyDfu", true);
    public static final boolean BLOCKSTATE_CACHE_DEDUP =
            ALL_ENABLED && readBoolean("oalgocraft.perf.blockStateCacheDedup", true);
    public static final boolean VALUE_INTERNING =
            ALL_ENABLED && readBoolean("oalgocraft.perf.valueInterning", true);
    public static final boolean MIXIN_CACHE_CLEANUP =
            ALL_ENABLED && readBoolean("oalgocraft.perf.mixinCacheCleanup", true);
    public static final boolean AUTO_STREAM_LARGE_AUDIO =
            ALL_ENABLED && readBoolean("oalgocraft.perf.autoStreamLargeAudio", true);
    public static final boolean FAST_STITCHER =
            ALL_ENABLED && readBoolean("oalgocraft.perf.fastStitcher", true);
    public static final boolean PARALLEL_BLOCKSTATE_INIT =
            ALL_ENABLED && readBoolean("oalgocraft.perf.parallelBlockStateInit", true);
    public static final boolean STRIPED_ZIP_READS =
            ALL_ENABLED && readBoolean("oalgocraft.perf.stripedZipReads", true);
    public static final boolean FAST_PARALLEL_MAP_TRANSFORM =
            ALL_ENABLED && readBoolean("oalgocraft.perf.fastParallelMapTransform", true);
    public static final boolean FAST_MODEL_GROUP_COLLECTOR =
            ALL_ENABLED && readBoolean("oalgocraft.perf.fastModelGroupCollector", true);
    public static final boolean FAST_MODEL_DISPATCH =
            ALL_ENABLED && readBoolean("oalgocraft.perf.fastModelDispatch", true);
    public static final boolean FAST_BATCHED_RELOAD =
            ALL_ENABLED && readBoolean("oalgocraft.perf.fastBatchedReload", true);

    /**
     * Compressed OGG threshold in bytes above which unstreamed sounds are promoted to streaming
     * OpenAL playback (256 KiB compressed OGG ~= 2.5-3.5 MiB uncompressed 16-bit PCM).
     */
    public static final long AUDIO_STREAM_THRESHOLD_BYTES =
            readLong("oalgocraft.perf.audioStreamThresholdBytes", 256L * 1024L, 16L * 1024L);

    private OalgoPerfFlags() {}

    static boolean readBoolean(String key, boolean defaultValue) {
        String raw = System.getProperty(key);
        if (raw == null || raw.isBlank()) {
            return defaultValue;
        }
        String normalized = raw.trim().toLowerCase(java.util.Locale.ROOT);
        if ("false".equals(normalized) || "0".equals(normalized) || "off".equals(normalized)) {
            return false;
        }
        if ("true".equals(normalized) || "1".equals(normalized) || "on".equals(normalized)) {
            return true;
        }
        return defaultValue;
    }

    static long readLong(String key, long defaultValue, long minValue) {
        String raw = System.getProperty(key);
        if (raw == null || raw.isBlank()) {
            return defaultValue;
        }
        try {
            long parsed = Long.parseLong(raw.trim());
            return Math.max(minValue, parsed);
        } catch (NumberFormatException ignored) {
            return defaultValue;
        }
    }
}
