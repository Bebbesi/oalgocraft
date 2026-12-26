package com.oalgocraft.core.compat;

import net.minecraft.world.entity.Entity;

/**
 * Recognises entities of ported mods that still smooth their movement through {@code lerpTo}, which the game
 * stopped calling. Without an interpolation handler they jump to every position the server sends.
 */
public final class LegacyInterpolation {
    private static final ClassValue<Boolean> OVERRIDES_LERP_TO = new ClassValue<>() {
        @Override
        protected Boolean computeValue(Class<?> type) {
            for (Class<?> c = type; c != null && c != Entity.class; c = c.getSuperclass()) {
                try {
                    c.getDeclaredMethod(
                            "lerpTo", double.class, double.class, double.class, float.class, float.class, int.class);
                    return true;
                } catch (NoSuchMethodException | LinkageError ignored) {
                    // Not declared here, or a class of a missing optional mod: keep looking further up.
                }
            }
            return false;
        }
    };

    private LegacyInterpolation() {}

    public static boolean overridesLerpTo(Class<?> type) {
        return OVERRIDES_LERP_TO.get(type);
    }
}
