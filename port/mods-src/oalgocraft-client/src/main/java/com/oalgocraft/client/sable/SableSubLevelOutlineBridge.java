package com.oalgocraft.client.sable;

import dev.ryanhcode.sable.Sable;
import dev.ryanhcode.sable.sublevel.ClientSubLevel;
import java.util.List;
import net.minecraft.core.BlockPos;
import org.jspecify.annotations.Nullable;

/**
 * Runtime Sable lookup bridge for outline mixins. Kept outside mixin classes so no synthetic
 * lambda or {@code invokedynamic} bootstrap method is merged into cross-module target classes.
 */
public final class SableSubLevelOutlineBridge {
    private static final SableSubLevelOutlineHelper.SubLevelLookup<ClientSubLevel> CLIENT_LOOKUP =
            (x, z) -> Sable.HELPER.getContainingClient(x, z);

    private SableSubLevelOutlineBridge() {}

    public static SableSubLevelOutlineHelper.@Nullable SubLevelMatch<ClientSubLevel> findClientSubLevel(
            @Nullable List<BlockPos> samplePositions) {
        if (samplePositions == null || samplePositions.isEmpty()) {
            return null;
        }
        return SableSubLevelOutlineHelper.findFirstSubLevelMatch(samplePositions, CLIENT_LOOKUP);
    }
}
