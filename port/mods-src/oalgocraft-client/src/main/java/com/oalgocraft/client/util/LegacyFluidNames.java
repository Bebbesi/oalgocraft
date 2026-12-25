package com.oalgocraft.client.util;

import java.util.Map;

/**
 * Finds the name of a fluid under its old translation key.
 *
 * <p>NeoForge names a fluid {@code fluid.<mod>.<name>} now. It was {@code fluid_type.<mod>.<name>} before, and about
 * 15 ported mods still ship only that key.
 */
public final class LegacyFluidNames {
    private static final String NEW_PREFIX = "fluid.";
    private static final String OLD_PREFIX = "fluid_type.";

    private LegacyFluidNames() {}

    /** Returns null if the key is not a fluid name, has a translation, or has no old one either. */
    public static String find(Map<String, String> translations, String key) {
        if (key == null || !key.startsWith(NEW_PREFIX) || translations.containsKey(key)) {
            return null;
        }
        String oldKey = OLD_PREFIX + key.substring(NEW_PREFIX.length());
        String name = translations.get(oldKey);
        return name != null ? name : translations.get(oldKey + "_type");
    }
}
