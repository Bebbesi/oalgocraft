package com.oalgocraft.core.perf;

import com.mojang.datafixers.DSL;
import com.mojang.datafixers.DataFixer;
import com.mojang.datafixers.DataFixerBuilder;
import com.mojang.datafixers.schemas.Schema;
import com.mojang.serialization.Dynamic;
import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.resources.StructureTemplateLoading;
import java.io.IOException;
import java.nio.file.Path;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Supplier;
import net.minecraft.SharedConstants;
import net.minecraft.util.filefix.FileFixException;
import net.minecraft.util.filefix.FileFixerUpper;
import net.minecraft.util.worldupdate.UpgradeProgress;
import net.minecraft.world.level.storage.LevelStorageSource;

/**
 * Lazy {@link DataFixer} and {@link FileFixerUpper} facade matching ModernFix's
 * {@code dynamic_dfu} strategy for MC 26.4, paired with deterministic idle eviction in
 * {@link DataFixerCaches}.
 *
 * <p>On modern MC 26.4 worlds, {@code update(type, input, version, newVersion)} with
 * {@code version >= newVersion} is an identity operation, and {@code requiresFileFixing(version)}
 * for current-version worlds is always {@code false}. By deferring {@code DataFixers.addFixers}
 * until the first legacy conversion and releasing it atomically alongside DFU's static rule maps
 * via {@link DataFixerCaches} after an idle window, normal boot and steady-state play avoid
 * holding ~380-500 MB of DFU schemas without suffering ZGC {@code SoftReference} premature
 * eviction/rebuild storms under {@code -XX:SoftRefLRUPolicyMSPerMB=10} or breaking
 * {@link StructureTemplateLoading}'s warmed-rule coherence.
 */
public final class LazyDataFixer {
    private static final Object BUILD_LOCK = new Object();
    private static volatile BuiltFixers CACHE;
    private static volatile Supplier<BuiltFixers> BUILDER;
    private static final AtomicInteger BUILD_COUNT = new AtomicInteger();

    private static volatile DataFixer PROXY_DATA_FIXER;
    private static volatile FileFixerUpper PROXY_FILE_FIXER;

    private LazyDataFixer() {}

    public record BuiltFixers(DataFixerBuilder.Result dataFixerResult, FileFixerUpper fileFixer) {}

    public static void configure(Supplier<BuiltFixers> builder) {
        BUILDER = builder;
    }

    public static DataFixer getProxyDataFixer(Supplier<BuiltFixers> defaultBuilder) {
        if (BUILDER == null) {
            BUILDER = defaultBuilder;
        }
        DataFixer proxy = PROXY_DATA_FIXER;
        if (proxy == null) {
            synchronized (BUILD_LOCK) {
                proxy = PROXY_DATA_FIXER;
                if (proxy == null) {
                    proxy = new ProxyDataFixer();
                    PROXY_DATA_FIXER = proxy;
                }
            }
        }
        return proxy;
    }

    public static FileFixerUpper getProxyFileFixer(
            DataFixerBuilder.Result emptyResult, int currentDataVersion, Supplier<BuiltFixers> defaultBuilder) {
        if (BUILDER == null) {
            BUILDER = defaultBuilder;
        }
        FileFixerUpper proxy = PROXY_FILE_FIXER;
        if (proxy == null) {
            synchronized (BUILD_LOCK) {
                proxy = PROXY_FILE_FIXER;
                if (proxy == null) {
                    proxy = new ProxyFileFixerUpper(emptyResult, currentDataVersion);
                    PROXY_FILE_FIXER = proxy;
                }
            }
        }
        return proxy;
    }

    static BuiltFixers getOrBuildReal() {
        BuiltFixers existing = CACHE;
        if (existing != null) {
            return existing;
        }
        synchronized (BUILD_LOCK) {
            existing = CACHE;
            if (existing != null) {
                return existing;
            }
            Supplier<BuiltFixers> builder = BUILDER;
            if (builder == null) {
                throw new IllegalStateException("LazyDataFixer builder not configured");
            }
            long startNs = System.nanoTime();
            BuiltFixers built = builder.get();
            int n = BUILD_COUNT.incrementAndGet();
            long elapsedMs = (System.nanoTime() - startNs) / 1_000_000L;
            CACHE = built;
            OalgoCraft.LOG.info(
                    "[oalgocraft-perf] Built lazy DataFixerUpper on demand (#{}, {} ms; managed by DataFixerCaches)",
                    n,
                    elapsedMs);
            return built;
        }
    }

    public static boolean isMaterialized() {
        return CACHE != null;
    }

    public static int buildCount() {
        return BUILD_COUNT.get();
    }

    /** Clears the materialized fixer cache (called by {@link DataFixerCaches} on idle release and tests). */
    public static void clearSoftCache() {
        synchronized (BUILD_LOCK) {
            CACHE = null;
        }
        StructureTemplateLoading.forgetWarmedRules();
    }

    static void resetForTests() {
        synchronized (BUILD_LOCK) {
            CACHE = null;
            BUILDER = null;
            PROXY_DATA_FIXER = null;
            PROXY_FILE_FIXER = null;
            BUILD_COUNT.set(0);
        }
        StructureTemplateLoading.forgetWarmedRules();
    }

    public static int currentDataVersionSafe() {
        try {
            return SharedConstants.getCurrentVersion().dataVersion().version();
        } catch (Throwable ignored) {
            return 0;
        }
    }

    private static final class ProxyDataFixer implements DataFixer {
        @Override
        public <T> Dynamic<T> update(
                DSL.TypeReference type, Dynamic<T> input, int version, int newVersion) {
            if (version >= newVersion) {
                return input;
            }
            return DataFixerCaches.whileInUse(
                    () -> getOrBuildReal().dataFixerResult().fixer().update(type, input, version, newVersion));
        }

        @Override
        public Schema getSchema(int key) {
            return DataFixerCaches.whileInUse(
                    () -> getOrBuildReal().dataFixerResult().fixer().getSchema(key));
        }
    }

    private static final class ProxyFileFixerUpper extends FileFixerUpper {
        private final int currentDataVersion;

        ProxyFileFixerUpper(DataFixerBuilder.Result emptyResult, int currentDataVersion) {
            super(emptyResult, List.of(), 0);
            this.currentDataVersion = currentDataVersion;
        }

        @Override
        public boolean requiresFileFixing(int worldVersion) {
            if (currentDataVersion > 0 && worldVersion >= currentDataVersion) {
                return false;
            }
            return DataFixerCaches.whileInUse(
                    () -> getOrBuildReal().fileFixer().requiresFileFixing(worldVersion));
        }

        @Override
        public Dynamic<?> fix(
                LevelStorageSource.LevelStorageAccess access,
                Dynamic<?> levelData,
                UpgradeProgress progress)
                throws FileFixException {
            return DataFixerCaches.whileInUseChecked(
                    () -> getOrBuildReal().fileFixer().fix(access, levelData, progress));
        }

        @Override
        public Dynamic<?> fix(
                LevelStorageSource.LevelStorageAccess access,
                Dynamic<?> levelData,
                UpgradeProgress progress,
                int targetVersion)
                throws FileFixException {
            return DataFixerCaches.whileInUseChecked(
                    () -> getOrBuildReal().fileFixer().fix(access, levelData, progress, targetVersion));
        }

        @Override
        public void applyFileFixers(
                UpgradeProgress progress, int fromVersion, int toVersion, Path worldDir)
                throws IOException {
            if (fromVersion >= toVersion) {
                return;
            }
            DataFixerCaches.whileInUseChecked(() -> {
                getOrBuildReal().fileFixer().applyFileFixers(progress, fromVersion, toVersion, worldDir);
                return null;
            });
        }
    }
}
