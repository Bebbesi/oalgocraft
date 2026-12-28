package com.oalgocraft.client.util;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.mixin.PoseStackAccessor;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Consumer;
import java.util.function.IntSupplier;
import org.jetbrains.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Prevents modded entity, block-entity, or custom-geometry renderers that leak an unbalanced
 * {@link PoseStack#pushPose()} from crashing the client in {@code LevelRenderer.checkPoseStack}
 * or corrupting the transform matrix of subsequent renderers in the same frame.
 */
public final class PoseStackGuard {
    private static final Logger LOGGER = LoggerFactory.getLogger(PoseStackGuard.class);
    private static final int MAX_LOGGED_KEYS = 64;
    private static final Set<String> LOGGED_KEYS = ConcurrentHashMap.newKeySet();

    private PoseStackGuard() {}

    /** Returns the current nesting depth of {@code poseStack} in O(1) time. */
    public static int depth(@Nullable PoseStack poseStack) {
        if (poseStack == null) {
            return 0;
        }
        return ((PoseStackAccessor) (Object) poseStack).oalgo$getLastIndex();
    }

    /**
     * Unwinds any leaked {@link PoseStack} entries above {@code targetDepth} and logs the offending
     * source once per unique key so it can be diagnosed without crashing the client.
     *
     * @return number of leaked pose entries popped (0 on the normal hot path)
     */
    public static int unwindTo(@Nullable PoseStack poseStack, int targetDepth, String sourceTag, String detail) {
        if (poseStack == null) {
            return 0;
        }
        int cur = depth(poseStack);
        if (cur <= targetDepth) {
            return 0;
        }
        int safeTarget = Math.max(0, targetDepth);
        return unwind(
                () -> depth(poseStack),
                poseStack::popPose,
                safeTarget,
                LOGGED_KEYS,
                MAX_LOGGED_KEYS,
                sourceTag + ":" + detail,
                msg -> LOGGER.warn("[oalgocraft-client] {}", msg));
    }

    static int unwind(
            IntSupplier depthSupplier,
            Runnable popper,
            int targetDepth,
            Set<String> seenKeys,
            int maxLoggedKeys,
            String key,
            Consumer<String> warningSink) {
        int startDepth = depthSupplier.getAsInt();
        int safeTarget = Math.max(0, targetDepth);
        if (startDepth <= safeTarget) {
            return 0;
        }
        int popped = 0;
        int guard = startDepth - safeTarget;
        while (depthSupplier.getAsInt() > safeTarget && popped < guard) {
            popper.run();
            popped++;
        }
        if (popped > 0 && seenKeys.size() < maxLoggedKeys && seenKeys.add(key)) {
            warningSink.accept(
                    "Unbalanced PoseStack detected after " + key
                            + " (leaked " + popped + " pose(s), depth " + startDepth + " -> " + safeTarget
                            + "); unwound to prevent client crash");
        }
        return popped;
    }
}
