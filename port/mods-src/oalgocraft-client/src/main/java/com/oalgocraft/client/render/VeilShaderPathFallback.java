package com.oalgocraft.client.render;

import java.util.function.Predicate;
import net.minecraft.resources.Identifier;

/**
 * Resolves Veil native shader locations that omit the leading {@code shaders/} prefix
 * (e.g. {@code simulated:native/end_sea_shadow.vsh} -&gt; {@code simulated:shaders/native/end_sea_shadow.vsh}).
 */
public final class VeilShaderPathFallback {
    private static final String SHADERS_PREFIX = "shaders/";

    private VeilShaderPathFallback() {}

    public static Identifier resolve(Identifier location, Predicate<Identifier> exists) {
        if (location == null || exists == null || exists.test(location)) {
            return location;
        }
        if (!location.getPath().startsWith(SHADERS_PREFIX)) {
            Identifier prefixed = location.withPrefix(SHADERS_PREFIX);
            if (exists.test(prefixed)) {
                return prefixed;
            }
        }
        return location;
    }
}
