package com.oalgocraft.client.sable;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import net.minecraft.world.phys.HitResult;
import org.junit.jupiter.api.Test;

class SableSubLevelClipTest {
    @Test
    void missesNeverOverrideExistingHitOrMiss() {
        assertFalse(SableClipMath.isCloserHit(HitResult.Type.BLOCK, 2.0, HitResult.Type.MISS, 0.5));
        assertFalse(SableClipMath.isCloserHit(HitResult.Type.MISS, Double.MAX_VALUE, HitResult.Type.MISS, 0.1));
    }

    @Test
    void subLevelHitAlwaysReplacesMiss() {
        assertTrue(SableClipMath.isCloserHit(HitResult.Type.MISS, 4.0, HitResult.Type.BLOCK, 5.0));
    }

    @Test
    void closerSubLevelHitReplacesFartherMainWorldHit() {
        assertTrue(SableClipMath.isCloserHit(HitResult.Type.BLOCK, 4.5, HitResult.Type.BLOCK, 2.1));
        assertFalse(SableClipMath.isCloserHit(HitResult.Type.BLOCK, 1.5, HitResult.Type.BLOCK, 2.1));
    }
}
