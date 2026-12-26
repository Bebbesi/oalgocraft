package com.oalgocraft.core.compat;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class LegacyInterpolationTest {
    static class Plain {
        public void lerpTo(double x, double y, double z) {}
    }

    static class Old {
        public void lerpTo(double x, double y, double z, float yRot, float xRot, int steps) {}
    }

    static class OldChild extends Old {}

    @Test
    void findsTheOldMethodAlsoInParents() {
        assertTrue(LegacyInterpolation.overridesLerpTo(Old.class));
        assertTrue(LegacyInterpolation.overridesLerpTo(OldChild.class));
        assertFalse(LegacyInterpolation.overridesLerpTo(Plain.class));
    }
}
