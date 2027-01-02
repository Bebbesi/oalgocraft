package com.oalgocraft.core.light;

/**
 * Runtime kill-switch configuration for Wave 8 vanilla lighting optimizations.
 *
 * <p>Flags are cached in volatile booleans for zero-overhead checks on hot paths
 * ({@code swapSectionMap()} and {@code setStoredLevel(long, int)}). Call
 * {@link #refreshFromSystemProperties()} in tests after mutating system properties.
 */
public final class VanillaLightOptConfig {
    public static final String PROP_MASTER = "oalgocraft.light.opt";
    public static final String PROP_SWAP_COW = "oalgocraft.light.swap_cow";
    public static final String PROP_FAST_SET_STORED_LEVEL = "oalgocraft.light.fast_set_stored_level";

    private static volatile boolean swapCowEnabled;
    private static volatile boolean fastSetStoredLevelEnabled;

    static {
        refreshFromSystemProperties();
    }

    private VanillaLightOptConfig() {
    }

    public static boolean isSwapCowEnabled() {
        return swapCowEnabled;
    }

    public static boolean isFastSetStoredLevelEnabled() {
        return fastSetStoredLevelEnabled;
    }

    public static void refreshFromSystemProperties() {
        boolean master = parseEnabled(System.getProperty(PROP_MASTER));
        swapCowEnabled = master && parseEnabled(System.getProperty(PROP_SWAP_COW));
        fastSetStoredLevelEnabled = master && parseEnabled(System.getProperty(PROP_FAST_SET_STORED_LEVEL));
    }

    private static boolean parseEnabled(String prop) {
        if (prop == null) {
            return true;
        }
        String trimmed = prop.trim();
        return !trimmed.equalsIgnoreCase("false") && !trimmed.equals("0");
    }
}
