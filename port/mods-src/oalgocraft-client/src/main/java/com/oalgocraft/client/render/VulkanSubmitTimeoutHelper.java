package com.oalgocraft.client.render;

import java.util.concurrent.atomic.AtomicBoolean;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Extends Mojang's hardcoded 6-second Vulkan submit semaphore wait ({@code 5s} primary + {@code 1s}
 * retry in {@code VulkanCommandEncoder.submit()}) to tolerate slow cold SPIR-V pipeline compilation
 * on AMD GPUs during the first rendered frames.
 *
 * <p>Configurable via {@code -Doalgocraft.vulkan.submitTimeoutSec=<N>} (clamped to {@code [6, 120]},
 * default {@code 30}; {@code false}, {@code off}, or {@code 0} restores vanilla {@code 6s}).
 */
public final class VulkanSubmitTimeoutHelper {
    public static final String PROPERTY_NAME = "oalgocraft.vulkan.submitTimeoutSec";
    public static final int DEFAULT_TIMEOUT_SEC = 30;
    public static final int MIN_TIMEOUT_SEC = 6;
    public static final int MAX_TIMEOUT_SEC = 120;
    public static final long VANILLA_PRIMARY_NANOS = 5_000_000_000L;
    public static final long VANILLA_RETRY_NANOS = 1_000_000_000L;

    private static final long NANOS_PER_SECOND = 1_000_000_000L;
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-vulkan");
    private static final AtomicBoolean LOGGED_CONFIG = new AtomicBoolean(false);

    private static final int TOTAL_TIMEOUT_SEC = resolveTotalTimeoutSec(System.getProperty(PROPERTY_NAME));
    private static final long PRIMARY_TIMEOUT_NANOS = computePrimaryNanos(TOTAL_TIMEOUT_SEC);
    private static final long RETRY_TIMEOUT_NANOS = computeRetryNanos(TOTAL_TIMEOUT_SEC);
    private static final long PRIMARY_TIMEOUT_SEC = PRIMARY_TIMEOUT_NANOS / NANOS_PER_SECOND;
    private static final long RETRY_TIMEOUT_SEC = RETRY_TIMEOUT_NANOS / NANOS_PER_SECOND;

    private VulkanSubmitTimeoutHelper() {}

    static int resolveTotalTimeoutSec(String rawProperty) {
        if (rawProperty == null || rawProperty.isBlank()) {
            return DEFAULT_TIMEOUT_SEC;
        }
        String trimmed = rawProperty.trim();
        if ("false".equalsIgnoreCase(trimmed)
                || "off".equalsIgnoreCase(trimmed)
                || "0".equals(trimmed)) {
            return MIN_TIMEOUT_SEC;
        }
        try {
            int parsed = Integer.parseInt(trimmed);
            if (parsed == 0) {
                return MIN_TIMEOUT_SEC;
            }
            return clampTimeoutSec(parsed);
        } catch (NumberFormatException e) {
            LOGGER.warn(
                    "[oalgocraft-vulkan] Invalid -D{}='{}', falling back to {}s",
                    PROPERTY_NAME,
                    rawProperty,
                    DEFAULT_TIMEOUT_SEC);
            return DEFAULT_TIMEOUT_SEC;
        }
    }

    static int clampTimeoutSec(int timeoutSec) {
        if (timeoutSec < MIN_TIMEOUT_SEC) {
            return MIN_TIMEOUT_SEC;
        }
        if (timeoutSec > MAX_TIMEOUT_SEC) {
            return MAX_TIMEOUT_SEC;
        }
        return timeoutSec;
    }

    public static long computePrimaryNanos(int totalSec) {
        int clamped = clampTimeoutSec(totalSec);
        if (clamped == MIN_TIMEOUT_SEC) {
            return VANILLA_PRIMARY_NANOS;
        }
        long primarySec = (clamped * 2L) / 3L;
        return primarySec * NANOS_PER_SECOND;
    }

    public static long computeRetryNanos(int totalSec) {
        int clamped = clampTimeoutSec(totalSec);
        if (clamped == MIN_TIMEOUT_SEC) {
            return VANILLA_RETRY_NANOS;
        }
        long primarySec = (clamped * 2L) / 3L;
        long retrySec = clamped - primarySec;
        return retrySec * NANOS_PER_SECOND;
    }

    private static void logConfigOnce() {
        if (!LOGGED_CONFIG.get() && LOGGED_CONFIG.compareAndSet(false, true)) {
            LOGGER.info(
                    "[oalgocraft-vulkan] Vulkan submit semaphore timeout configured: {}s (primary {}s + retry {}s; vanilla 6s)",
                    TOTAL_TIMEOUT_SEC,
                    PRIMARY_TIMEOUT_SEC,
                    RETRY_TIMEOUT_SEC);
        }
    }

    public static long primaryTimeoutNanos(long vanillaNanos) {
        logConfigOnce();
        return PRIMARY_TIMEOUT_NANOS;
    }

    public static long retryTimeoutNanos(long vanillaNanos) {
        logConfigOnce();
        LOGGER.warn(
                "[oalgocraft-vulkan] Primary Vulkan submit wait ({}s) elapsed; retrying for {}s (total timeout {}s; vanilla exception message still prints 6s)",
                PRIMARY_TIMEOUT_SEC,
                RETRY_TIMEOUT_SEC,
                TOTAL_TIMEOUT_SEC);
        return RETRY_TIMEOUT_NANOS;
    }
}
