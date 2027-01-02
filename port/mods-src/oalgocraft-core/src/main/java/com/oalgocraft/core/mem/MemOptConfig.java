package com.oalgocraft.core.mem;

import java.util.Locale;
import net.neoforged.fml.ModList;

/**
 * Feature flags for OalgoCraft Core's Wave 2 memory, world-transition, and client recipe-book
 * optimizations.
 *
 * <p>Every optimization defaults to enabled and can be disabled individually via JVM system
 * properties for A/B benchmarking or bisecting:
 * <ul>
 *   <li>{@code -Doalgocraft.mem.encoderCacheClear=false}</li>
 *   <li>{@code -Doalgocraft.mem.releaseProtoChunks=false}</li>
 *   <li>{@code -Doalgocraft.mem.wallShapeDedup=false}</li>
 *   <li>{@code -Doalgocraft.mem.memoizeCreativeTabs=false}</li>
 *   <li>{@code -Doalgocraft.disableRecipeBook=false}</li>
 * </ul>
 */
public final class MemOptConfig {
    private static final boolean ALL_PERF_ENABLED = readBoolean("oalgocraft.perf.all", true);

    public static final boolean ENCODER_CACHE_CLEAR =
            ALL_PERF_ENABLED && readBoolean("oalgocraft.mem.encoderCacheClear", true);
    // Gated opt-in by default: ProtoChunkReleaseHelper now enforces both a radius-8 neighbor
    // dependency guard (no neighbor within 8 chunks with task != null || generationRefCount > 0 ||
    // ticketLevel <= 33) and a 200-tick idle threshold to prevent ChunkMap.applyStep parent-chunk
    // races. TODO(W13): keep default false until flight/teleport soak test proves 0 deadlocks.
    public static final boolean RELEASE_PROTOCHUNKS =
            ALL_PERF_ENABLED && readBoolean("oalgocraft.mem.releaseProtoChunks", false);
    public static final boolean WALL_SHAPE_DEDUP =
            ALL_PERF_ENABLED && readBoolean("oalgocraft.mem.wallShapeDedup", true);
    public static final boolean MEMOIZE_CREATIVE_TABS =
            ALL_PERF_ENABLED && readBoolean("oalgocraft.mem.memoizeCreativeTabs", true);
    public static final boolean DISABLE_RECIPE_BOOK =
            ALL_PERF_ENABLED && readBoolean("oalgocraft.disableRecipeBook", true);

    private static volatile Boolean jeiLoadedCache;

    private MemOptConfig() {}

    /**
     * Returns {@code true} when client-side {@code ClientRecipeBook} indexing should be skipped:
     * requires both {@code -Doalgocraft.disableRecipeBook} (default {@code true}) and JEI present
     * in the active mod list so non-JEI setups keep vanilla recipe-book search intact.
     */
    public static boolean shouldSkipClientRecipeBook() {
        return shouldSkipClientRecipeBook(DISABLE_RECIPE_BOOK, isJeiLoaded());
    }

    static boolean shouldSkipClientRecipeBook(boolean disableFlag, boolean jeiLoaded) {
        return disableFlag && jeiLoaded;
    }

    private static boolean isJeiLoaded() {
        Boolean cached = jeiLoadedCache;
        if (cached != null) {
            return cached;
        }
        try {
            ModList modList = ModList.get();
            if (modList != null) {
                boolean loaded = modList.isLoaded("jei");
                jeiLoadedCache = loaded;
                return loaded;
            }
        } catch (Throwable ignored) {
            // ModList not yet initialized in unit-test or early-bootstrap contexts.
        }
        return false;
    }

    static boolean readBoolean(String key, boolean defaultValue) {
        return parseBoolean(System.getProperty(key), defaultValue);
    }

    static boolean parseBoolean(String raw, boolean defaultValue) {
        if (raw == null || raw.isBlank()) {
            return defaultValue;
        }
        String normalized = raw.trim().toLowerCase(Locale.ROOT);
        if ("false".equals(normalized) || "0".equals(normalized) || "off".equals(normalized)) {
            return false;
        }
        if ("true".equals(normalized) || "1".equals(normalized) || "on".equals(normalized)) {
            return true;
        }
        return defaultValue;
    }
}
