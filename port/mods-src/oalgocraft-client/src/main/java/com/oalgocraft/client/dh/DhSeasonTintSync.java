package com.oalgocraft.client.dh;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.invoke.VarHandle;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Objects;
import java.util.function.BooleanSupplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Synchronizes SereneSeasons sub-season state with Distant Horizons' static block-biome tint
 * cache ({@code ClientBlockStateColorCache.clearCachedTints()}) and LOD render cache
 * (preferring non-destructive {@code DhApi.Delayed.renderProxy.reloadRenderDataCache()}, falling
 * back to {@code clearRenderDataCache()} on older DH versions).
 *
 * <p>SereneSeasons replaces {@code BiomeColors.GRASS_COLOR_RESOLVER} and only triggers
 * {@code LevelExtractor.allChanged()} when the sub-season syncs or advances, leaving DH's
 * {@code AbstractDhTintGetter.COLOR_BY_BLOCK_BIOME_PAIR} permanently stuck on the initial
 * pre-sync season (typically {@code EARLY_SPRING} bright green). Uses pure reflection so
 * {@code oalgocraft-client} compiles and runs cleanly if either SereneSeasons or DH is absent.
 */
public final class DhSeasonTintSync {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-dh");

    /** Default pre-sync sub-season on initial join; recorded without nuking DH render caches. */
    static final String DEFAULT_INITIAL_SUB_SEASON = "EARLY_SPRING";

    /** Retries after 20 ticks (1s) if DH's world/renderProxy isn't ready on the first join tick. */
    static final long RETRY_INTERVAL_TICKS = 20L;

    /** Pure state tracker (instance-scoped for deterministic unit testing). */
    public static final class Tracker {
        private Object lastLevelIdentity;
        private String lastAppliedSubSeason;
        private long lastRetryTick = Long.MIN_VALUE;

        /**
         * Observes the current level identity and active sub-season name.
         *
         * @param levelIdentity opaque identity of the current client level ({@code null} when unloaded)
         * @param currentSubSeason active SereneSeasons sub-season name (e.g. {@code "MID_AUTUMN"}), or {@code null}
         * @param tickCounter monotonically increasing tick counter (used only to debounce retries)
         * @param clearAction executes DH tint + render cache refresh; returns {@code true} when DH accepted it
         * @return {@code true} if {@code clearAction} ran and succeeded on this call
         */
        public boolean onObserve(
                Object levelIdentity,
                String currentSubSeason,
                long tickCounter,
                BooleanSupplier clearAction) {
            if (levelIdentity == null) {
                reset();
                return false;
            }
            if (levelIdentity != lastLevelIdentity) {
                lastLevelIdentity = levelIdentity;
                lastAppliedSubSeason = null;
                lastRetryTick = Long.MIN_VALUE;
            }
            if (currentSubSeason == null || currentSubSeason.isEmpty()) {
                return false;
            }
            if (lastAppliedSubSeason == null && DEFAULT_INITIAL_SUB_SEASON.equals(currentSubSeason)) {
                lastAppliedSubSeason = DEFAULT_INITIAL_SUB_SEASON;
                lastRetryTick = Long.MIN_VALUE;
                return false;
            }
            if (Objects.equals(currentSubSeason, lastAppliedSubSeason)) {
                return false;
            }
            if (lastRetryTick != Long.MIN_VALUE
                    && Math.abs(tickCounter - lastRetryTick) < RETRY_INTERVAL_TICKS) {
                return false;
            }
            boolean cleared = clearAction.getAsBoolean();
            if (cleared) {
                lastAppliedSubSeason = currentSubSeason;
                lastRetryTick = Long.MIN_VALUE;
                return true;
            }
            lastRetryTick = tickCounter;
            return false;
        }

        public void reset() {
            lastLevelIdentity = null;
            lastAppliedSubSeason = null;
            lastRetryTick = Long.MIN_VALUE;
        }

        public String getLastAppliedSubSeason() {
            return lastAppliedSubSeason;
        }
    }

    private static final Tracker RUNTIME_TRACKER = new Tracker();
    private static volatile boolean reflectionInitAttempted = false;
    private static volatile boolean reflectionAvailable = false;

    private static MethodHandle seasonHelperGetSeasonStateHandle;
    private static MethodHandle seasonStateGetSubSeasonHandle;
    private static MethodHandle dhClearCachedTintsHandle;
    private static VarHandle dhDelayedRenderProxyHandle;
    private static MethodHandle dhReloadRenderDataCacheHandle;
    private static MethodHandle dhClearRenderDataCacheHandle;
    private static VarHandle dhApiResultSuccessHandle;

    private DhSeasonTintSync() {}

    /**
     * Called periodically from client tick. Safe no-op if SereneSeasons or DH is not installed.
     */
    public static void onClientTick(Object clientLevel, long tickCounter) {
        if (clientLevel == null) {
            RUNTIME_TRACKER.reset();
            return;
        }
        if (!ensureReflectionInitialized()) {
            return;
        }
        String subSeason = readSubSeasonName(clientLevel);
        if (subSeason == null) {
            return;
        }
        if (RUNTIME_TRACKER.onObserve(clientLevel, subSeason, tickCounter, DhSeasonTintSync::clearDhTintAndRenderCache)) {
            LOGGER.info("[oalgocraft-dh] Refreshed DH tint + render cache for SereneSeasons sub-season: {}", subSeason);
        }
    }

    private static boolean ensureReflectionInitialized() {
        if (reflectionInitAttempted) {
            return reflectionAvailable;
        }
        synchronized (DhSeasonTintSync.class) {
            if (reflectionInitAttempted) {
                return reflectionAvailable;
            }
            boolean available = false;
            try {
                MethodHandles.Lookup publicLookup = MethodHandles.publicLookup();
                Class<?> levelClass = Class.forName("net.minecraft.world.level.Level");
                Class<?> seasonHelperClass = Class.forName("sereneseasons.api.season.SeasonHelper");
                seasonHelperGetSeasonStateHandle = publicLookup
                        .unreflect(seasonHelperClass.getMethod("getSeasonState", levelClass))
                        .asType(MethodType.methodType(Object.class, Object.class));

                Class<?> seasonStateClass = Class.forName("sereneseasons.api.season.ISeasonState");
                seasonStateGetSubSeasonHandle = publicLookup
                        .unreflect(seasonStateClass.getMethod("getSubSeason"))
                        .asType(MethodType.methodType(Object.class, Object.class));

                Class<?> colorCacheClass = Class.forName(
                        "com.seibel.distanthorizons.common.wrappers.block.ClientBlockStateColorCache");
                dhClearCachedTintsHandle = publicLookup
                        .unreflect(colorCacheClass.getMethod("clearCachedTints"))
                        .asType(MethodType.methodType(void.class));

                Class<?> dhDelayedClass = Class.forName("com.seibel.distanthorizons.api.DhApi$Delayed");
                dhDelayedRenderProxyHandle = publicLookup.unreflectVarHandle(dhDelayedClass.getField("renderProxy"));

                Class<?> renderProxyClass = Class.forName(
                        "com.seibel.distanthorizons.api.interfaces.render.IDhApiRenderProxy");
                Method reloadMethod = findOptionalMethod(renderProxyClass, "reloadRenderDataCache");
                Method clearMethod = findOptionalMethod(renderProxyClass, "clearRenderDataCache");
                dhReloadRenderDataCacheHandle = reloadMethod != null
                        ? publicLookup.unreflect(reloadMethod).asType(MethodType.methodType(Object.class, Object.class))
                        : null;
                dhClearRenderDataCacheHandle = clearMethod != null
                        ? publicLookup.unreflect(clearMethod).asType(MethodType.methodType(Object.class, Object.class))
                        : null;
                if (dhReloadRenderDataCacheHandle != null || dhClearRenderDataCacheHandle != null) {
                    Class<?> apiResultClass = Class.forName("com.seibel.distanthorizons.api.objects.DhApiResult");
                    dhApiResultSuccessHandle = publicLookup.unreflectVarHandle(apiResultClass.getField("success"));
                    available = true;
                }
            } catch (Throwable ignored) {
                available = false;
            } finally {
                reflectionAvailable = available;
                reflectionInitAttempted = true;
            }
            return available;
        }
    }

    private static Method findOptionalMethod(Class<?> owner, String name) {
        try {
            return owner.getMethod(name);
        } catch (NoSuchMethodException ignored) {
            return null;
        }
    }

    private static String readSubSeasonName(Object clientLevel) {
        try {
            Object seasonState = seasonHelperGetSeasonStateHandle.invokeExact(clientLevel);
            if (seasonState == null) {
                return null;
            }
            Object subSeason = seasonStateGetSubSeasonHandle.invokeExact(seasonState);
            return subSeason != null ? subSeason.toString() : null;
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static boolean clearDhTintAndRenderCache() {
        try {
            Object renderProxy = dhDelayedRenderProxyHandle.get();
            if (renderProxy == null || (dhReloadRenderDataCacheHandle == null && dhClearRenderDataCacheHandle == null)) {
                return false;
            }
            if (dhClearCachedTintsHandle != null) {
                dhClearCachedTintsHandle.invokeExact();
            }
            if (dhReloadRenderDataCacheHandle != null) {
                try {
                    return unwrapApiResultHandle(dhReloadRenderDataCacheHandle.invokeExact(renderProxy));
                } catch (Throwable ignored) {
                    if (dhClearRenderDataCacheHandle == null) {
                        return false;
                    }
                }
            }
            return dhClearRenderDataCacheHandle != null
                    && unwrapApiResultHandle(dhClearRenderDataCacheHandle.invokeExact(renderProxy));
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean unwrapApiResultHandle(Object result) {
        if (result == null || dhApiResultSuccessHandle == null) {
            return true;
        }
        return (boolean) dhApiResultSuccessHandle.get(result);
    }

    static boolean refreshTintAndRenderCache(
            Object renderProxy,
            Method clearCachedTints,
            Method reloadRenderDataCache,
            Method clearRenderDataCache,
            Field apiResultSuccessField) {
        if (renderProxy == null || (reloadRenderDataCache == null && clearRenderDataCache == null)) {
            return false;
        }
        try {
            if (clearCachedTints != null) {
                clearCachedTints.invoke(null);
            }
        } catch (Throwable ignored) {
            return false;
        }
        if (reloadRenderDataCache != null) {
            try {
                return unwrapApiResult(reloadRenderDataCache.invoke(renderProxy), apiResultSuccessField);
            } catch (Throwable ignored) {
                if (clearRenderDataCache == null) {
                    return false;
                }
            }
        }
        if (clearRenderDataCache == null) {
            return false;
        }
        try {
            return unwrapApiResult(clearRenderDataCache.invoke(renderProxy), apiResultSuccessField);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean unwrapApiResult(Object result, Field apiResultSuccessField) throws IllegalAccessException {
        if (result == null || apiResultSuccessField == null) {
            return true;
        }
        return apiResultSuccessField.getBoolean(result);
    }
}
