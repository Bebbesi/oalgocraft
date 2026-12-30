package com.oalgocraft.core.compat;

import com.oalgocraft.core.OalgoCraft;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Function;
import net.neoforged.fml.ModList;
import net.neoforged.fml.loading.FMLPaths;

/**
 * Materializes the 17 Nourished / MarieCore config documentation READMEs from
 * {@code META-INF/nourished_config_docs/} into {@code config/nourished/Read_Me/} before Nourished
 * and MarieCore load their registries.
 *
 * <p>Those uppercase {@code *_README.md} files were relocated out of {@code data/nourished/config/}
 * to avoid Minecraft {@code Identifier} uppercase path warnings, which caused Nourished and
 * MarieCore's {@code writeReadmeIfAbsent} helpers to log 43 {@code No bundled *_README.md} warnings
 * per server boot. Because every helper short-circuits on {@code Files.exists(target)}, copying the
 * real bundled docs into {@code config/nourished/Read_Me/} eliminates all 43 warnings while giving
 * server admins the original documentation.
 */
public final class NourishedReadmeBridge {
    static final String RESOURCE_PREFIX = "META-INF/nourished_config_docs/";

    static final List<String> README_FILES = List.of(
            "ACTIVITY_CONFIG_README.md",
            "COLORS_README.md",
            "DEFICIENCY_README.md",
            "EFFECTS_README.md",
            "EXCLUDED_ITEMS_README.md",
            "FOOD_VALUES_README.md",
            "INSTANCE_TAGS_README.md",
            "LOCKS_README.md",
            "NUTRIENTS_MICRO_README.md",
            "NUTRIENTS_README.md",
            "NUTRIENT_CURVES_README.md",
            "OVERRIDES_README.md",
            "RAW_FOOD_README.md",
            "SCANNER_SPEC_README.md",
            "SOURCE_CLASSIFICATIONS_README.md",
            "TOOLTIP_COLORS_README.md",
            "TOOLTIP_MESSAGES_README.md"
    );

    static final List<String> OVERRIDES_README_FILES = List.of(
            "OVERRIDES_README.md",
            "EXCLUDED_ITEMS_README.md"
    );

    static final List<String> ITEM_EDITOR_README_FILES = List.of(
            "SOURCE_CLASSIFICATIONS_README.md"
    );

    private static final AtomicBoolean MATERIALIZED = new AtomicBoolean(false);

    private NourishedReadmeBridge() {
    }

    public static void materializeBundledReadmes() {
        if (!isNourishedLoaded() || !MATERIALIZED.compareAndSet(false, true)) {
            return;
        }
        Path nourishedRoot = FMLPaths.CONFIGDIR.get().resolve("nourished");
        int copied = materializeAllBundledReadmes(nourishedRoot, NourishedReadmeBridge::openBundledResource);
        if (copied > 0) {
            OalgoCraft.LOG.debug("[oalgocraft] Materialized {} Nourished config README file(s) under {}", copied, nourishedRoot);
        }
    }

    static int materializeAllBundledReadmes(Path nourishedRoot, Function<String, InputStream> resourceOpener) {
        if (nourishedRoot == null || resourceOpener == null) {
            return 0;
        }
        int copied = 0;
        copied += materializeBundledReadmes(nourishedRoot.resolve("Read_Me"), README_FILES, resourceOpener);
        copied += materializeBundledReadmes(nourishedRoot.resolve("overrides").resolve("Read_Me"), OVERRIDES_README_FILES, resourceOpener);
        copied += materializeBundledReadmes(nourishedRoot.resolve("item_editor").resolve("Read_Me"), ITEM_EDITOR_README_FILES, resourceOpener);
        return copied;
    }

    static int materializeBundledReadmes(Path targetDir, Function<String, InputStream> resourceOpener) {
        return materializeBundledReadmes(targetDir, README_FILES, resourceOpener);
    }

    static int materializeBundledReadmes(Path targetDir, List<String> files, Function<String, InputStream> resourceOpener) {
        if (targetDir == null || files == null || files.isEmpty() || resourceOpener == null) {
            return 0;
        }
        try {
            Files.createDirectories(targetDir);
        } catch (IOException e) {
            OalgoCraft.LOG.debug("[oalgocraft] Could not create {}: {}", targetDir, e.getMessage());
            return 0;
        }
        int copied = 0;
        for (String name : files) {
            Path target = targetDir.resolve(name);
            if (Files.exists(target)) {
                continue;
            }
            String resourcePath = RESOURCE_PREFIX + name;
            try (InputStream in = resourceOpener.apply(resourcePath)) {
                if (in == null) {
                    continue;
                }
                Files.copy(in, target);
                copied++;
            } catch (IOException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Could not materialize {}: {}", name, e.getMessage());
            }
        }
        return copied;
    }

    private static InputStream openBundledResource(String resourcePath) {
        ClassLoader tccl = Thread.currentThread().getContextClassLoader();
        if (tccl != null) {
            InputStream in = tccl.getResourceAsStream(resourcePath);
            if (in != null) {
                return in;
            }
        }
        ClassLoader modCl = NourishedReadmeBridge.class.getClassLoader();
        return modCl != null ? modCl.getResourceAsStream(resourcePath) : null;
    }

    private static boolean isNourishedLoaded() {
        try {
            ModList list = ModList.get();
            return list != null && list.isLoaded("nourished");
        } catch (Throwable ignored) {
            return false;
        }
    }
}
