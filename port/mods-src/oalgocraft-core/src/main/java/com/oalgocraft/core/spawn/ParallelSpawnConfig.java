package com.oalgocraft.core.spawn;

import java.util.Locale;

/**
 * Runtime configuration and kill-switch flags for OalgoCraft's parallel natural spawning
 * ("Propose in parallel -> Commit serially").
 *
 * <ul>
 *   <li>{@code -Doalgocraft.parallel_spawn=false} disables parallel spawning and restores vanilla
 *       serial {@code NaturalSpawner} execution.</li>
 *   <li>{@code -Doalgocraft.parallel_spawn.threshold=<N>} sets the minimum candidate chunk count
 *       required to dispatch parallel workers (default: {@value #DEFAULT_THRESHOLD}).</li>
 *   <li>{@code -Doalgocraft.parallel_spawn.threads=<N>} sets the bounded worker pool size
 *       (default: {@code clamp(availableProcessors / 2, 2, 8)}).</li>
 *   <li>{@code -Doalgocraft.parallel_spawn.log_interval=<ticks>} controls periodic metrics summary
 *       logging (default: {@value #DEFAULT_LOG_INTERVAL_TICKS} ticks; {@code 0} disables).</li>
 * </ul>
 */
public final class ParallelSpawnConfig {
    public static final int DEFAULT_THRESHOLD = 16;
    public static final long DEFAULT_LOG_INTERVAL_TICKS = 6000L;

    public static final boolean ENABLED = readBoolean("oalgocraft.parallel_spawn", true);
    public static final int THRESHOLD = readInt("oalgocraft.parallel_spawn.threshold", DEFAULT_THRESHOLD, 2, 4096);
    public static final int WORKER_THREADS = readInt(
            "oalgocraft.parallel_spawn.threads",
            defaultWorkerThreads(),
            2,
            16);
    public static final long LOG_INTERVAL_TICKS = readLong(
            "oalgocraft.parallel_spawn.log_interval",
            DEFAULT_LOG_INTERVAL_TICKS,
            0L,
            Long.MAX_VALUE);

    private ParallelSpawnConfig() {}

    static int defaultWorkerThreads() {
        int cpus = Runtime.getRuntime().availableProcessors();
        if (cpus <= 8) {
            return 2;
        }
        return Math.max(2, Math.min(8, cpus / 2));
    }

    static boolean readBoolean(String key, boolean defaultValue) {
        String raw = System.getProperty(key);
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

    static int readInt(String key, int defaultValue, int min, int max) {
        String raw = System.getProperty(key);
        if (raw == null || raw.isBlank()) {
            return defaultValue;
        }
        try {
            int parsed = Integer.parseInt(raw.trim());
            return Math.max(min, Math.min(max, parsed));
        } catch (NumberFormatException ignored) {
            return defaultValue;
        }
    }

    static long readLong(String key, long defaultValue, long min, long max) {
        String raw = System.getProperty(key);
        if (raw == null || raw.isBlank()) {
            return defaultValue;
        }
        try {
            long parsed = Long.parseLong(raw.trim());
            return Math.max(min, Math.min(max, parsed));
        } catch (NumberFormatException ignored) {
            return defaultValue;
        }
    }
}
