package com.oalgocraft.core.cache.model;

import java.lang.reflect.Method;
import java.nio.file.Path;

/**
 * Configuration and safety constants for the persistent TagLoader disk cache.
 * Kill-switch: {@code -Doalgocraft.cache.models=false}.
 */
public final class TagModelCacheConfig {
    public static final String KILL_SWITCH_PROPERTY = "oalgocraft.cache.models";
    public static final int MAGIC = 0x4F414C47; // "OALG"
    public static final int FORMAT_VERSION = 1;
    public static final int MAX_STRING_TABLE = 1_000_000;
    public static final int MAX_TAGS = 1_000_000;
    public static final int MAX_ENTRIES_PER_TAG = 1_000_000;

    private static volatile Path cachedDir;
    private static volatile Path cachedGameDir;

    private TagModelCacheConfig() {
    }

    public static boolean isEnabled() {
        String prop = System.getProperty(KILL_SWITCH_PROPERTY);
        if (prop == null) {
            return true;
        }
        return !prop.equalsIgnoreCase("false") && !prop.equals("0");
    }

    public static Path getCacheDirectory() {
        Path existing = cachedDir;
        if (existing != null) {
            return existing;
        }
        Path resolved = resolveGameDir().resolve(".oalgocraft-cache").resolve("tags");
        cachedDir = resolved;
        return resolved;
    }

    public static Path resolveGameDir() {
        Path existing = cachedGameDir;
        if (existing != null) {
            return existing;
        }
        try {
            Class<?> fmlPaths = Class.forName("net.neoforged.fml.loading.FMLPaths");
            Object gameDirEnum = fmlPaths.getField("GAMEDIR").get(null);
            Method getMethod = gameDirEnum.getClass().getMethod("get");
            Object result = getMethod.invoke(gameDirEnum);
            if (result instanceof Path path) {
                cachedGameDir = path;
                return path;
            }
        } catch (Throwable ignored) {
            // Standalone unit test or non-FML environment
        }
        Path fallback = Path.of(".").toAbsolutePath().normalize();
        cachedGameDir = fallback;
        return fallback;
    }
}
