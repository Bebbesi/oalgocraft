package com.oalgocraft.client.render;

import java.util.function.Predicate;
import net.minecraft.resources.Identifier;
import org.jspecify.annotations.Nullable;

/**
 * Guards vanilla MC 26.4's unconditional {@code minecraft:end_of_frame} post-effect hook so
 * {@code ShaderManager} does not emit a warning on every client boot and resource reload when
 * no pack provides {@code assets/minecraft/post_effect/end_of_frame.json}.
 */
public final class EndOfFramePostEffectGuard {
    private EndOfFramePostEffectGuard() {}

    /**
     * Maps a post-effect identifier to its resource path under {@code assets/<namespace>/}.
     */
    public static Identifier postEffectResourceId(Identifier postEffectId) {
        return Identifier.fromNamespaceAndPath(
                postEffectId.getNamespace(), "post_effect/" + postEffectId.getPath() + ".json");
    }

    /**
     * Returns {@code true} when {@code requestedId} equals {@code endOfFrameId} and no matching
     * {@code post_effect/*.json} resource exists, allowing the caller to mark it failed silently
     * without triggering {@code ShaderManager}'s missing-effect warning.
     */
    public static boolean shouldSkipMissing(
            @Nullable Identifier requestedId,
            @Nullable Identifier endOfFrameId,
            Predicate<Identifier> resourceExists) {
        if (requestedId == null || !requestedId.equals(endOfFrameId)) {
            return false;
        }
        return !resourceExists.test(postEffectResourceId(requestedId));
    }
}
