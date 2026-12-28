package com.oalgocraft.client.sable;

import net.minecraft.world.phys.HitResult;

/** Pure hit-distance comparison helpers for Sable sublevel raycasting (no Sable runtime types). */
public final class SableClipMath {
    private SableClipMath() {}

    public static boolean isCloserHit(
            HitResult.Type currentType, double currentDist, HitResult.Type candidateType, double candidateDist) {
        if (candidateType == HitResult.Type.MISS) {
            return false;
        }
        return candidateDist < currentDist || currentType == HitResult.Type.MISS;
    }
}
