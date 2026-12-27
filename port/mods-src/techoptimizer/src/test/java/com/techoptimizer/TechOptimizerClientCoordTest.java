package com.techoptimizer;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

final class TechOptimizerClientCoordTest {
    @Test
    void rejectsNonFiniteAndOutOfBoundsParticleCoordinatesToPreventBlockPosBitWrap() {
        assertTrue(TechOptimizerClient.isValidParticleBlockCoord(0.0, 64.0, 0.0));
        assertTrue(TechOptimizerClient.isValidParticleBlockCoord(-29_999_999.0, -64.0, 29_999_999.0));
        assertFalse(TechOptimizerClient.isValidParticleBlockCoord(Double.NaN, 64.0, 0.0));
        assertFalse(TechOptimizerClient.isValidParticleBlockCoord(0.0, Double.POSITIVE_INFINITY, 0.0));
        assertFalse(TechOptimizerClient.isValidParticleBlockCoord(0.0, 64.0, Double.NEGATIVE_INFINITY));
        assertFalse(TechOptimizerClient.isValidParticleBlockCoord(0.0, 4096.0, 0.0),
                "Y outside 12-bit signed BlockPos.asLong range must not bit-wrap onto an occluded block");
        assertFalse(TechOptimizerClient.isValidParticleBlockCoord(0.0, -3000.0, 0.0));
        assertFalse(TechOptimizerClient.isValidParticleBlockCoord(50_000_000.0, 64.0, 0.0));
    }
}
