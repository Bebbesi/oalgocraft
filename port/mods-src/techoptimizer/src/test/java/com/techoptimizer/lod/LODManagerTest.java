package com.techoptimizer.lod;

import com.techoptimizer.api.LodLevel;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class LODManagerTest {
    @Test
    void resolvesDistanceTiersWithoutPreviousState() {
        LODManager manager = new LODManager(LodSettings.fixed(true, 16.0, 32.0, 64.0, 128.0, 3.0));

        assertEquals(LodLevel.LOD0, manager.resolveLod(10.0 * 10.0, null, false, false));
        assertEquals(LodLevel.LOD1, manager.resolveLod(24.0 * 24.0, null, false, false));
        assertEquals(LodLevel.LOD2, manager.resolveLod(48.0 * 48.0, null, false, false));
        assertEquals(LodLevel.LOD3, manager.resolveLod(96.0 * 96.0, null, false, false));
        assertEquals(LodLevel.SUSPENDED, manager.resolveLod(140.0 * 140.0, null, false, false));
    }

    @Test
    void hysteresisPreventsBoundaryFlickering() {
        LODManager manager = new LODManager(LodSettings.fixed(true, 16.0, 32.0, 64.0, 128.0, 3.0));

        // Moving outward from LOD0 past 16.0 to 18.0 stays LOD0 (within 16 + 3 = 19).
        assertEquals(LodLevel.LOD0, manager.resolveLod(18.0 * 18.0, LodLevel.LOD0, false, false));
        // Crossing 19.1 downgrades to LOD1.
        assertEquals(LodLevel.LOD1, manager.resolveLod(19.1 * 19.1, LodLevel.LOD0, false, false));

        // Moving inward from LOD1 to 14.5 stays LOD1 (must cross 16 - 3 = 13 to upgrade).
        assertEquals(LodLevel.LOD1, manager.resolveLod(14.5 * 14.5, LodLevel.LOD1, false, false));
        // Crossing 12.9 upgrades back to LOD0.
        assertEquals(LodLevel.LOD0, manager.resolveLod(12.9 * 12.9, LodLevel.LOD1, false, false));
    }

    @Test
    void whitelistBlacklistAndDisabledLodBehaveCorrectly() {
        LODManager manager = new LODManager(LodSettings.fixed(true, 16.0, 32.0, 64.0, 128.0, 3.0));
        assertEquals(LodLevel.LOD0, manager.resolveLod(200.0 * 200.0, LodLevel.SUSPENDED, true, false));
        assertEquals(LodLevel.SUSPENDED, manager.resolveLod(40.0 * 40.0, LodLevel.LOD1, false, true));

        LODManager disabled = new LODManager(LodSettings.fixed(false, 16.0, 32.0, 64.0, 128.0, 3.0));
        assertEquals(LodLevel.LOD0, disabled.resolveLod(200.0 * 200.0, null, false, false));
    }

    @Test
    void visualProfilesReflectLodCapabilities() {
        LODManager manager = new LODManager(LodSettings.fixed(true, 16.0, 32.0, 64.0, 128.0, 3.0));

        LodVisualProfile p0 = manager.getVisualProfile(LodLevel.LOD0);
        assertTrue(p0.renderParticles());
        assertTrue(p0.renderSecondaryAnimations());

        LodVisualProfile p1 = manager.getVisualProfile(LodLevel.LOD1);
        assertTrue(p1.renderPrimaryAnimations());
        assertFalse(p1.renderSecondaryAnimations());
        assertFalse(p1.renderParticles());

        LodVisualProfile p2 = manager.getVisualProfile(LodLevel.LOD2);
        assertFalse(p2.renderDecorativeAnimations());
        assertFalse(p2.renderInternalOverlays());

        LodVisualProfile p3 = manager.getVisualProfile(LodLevel.LOD3);
        assertTrue(p3.staticMinimalOnly());
        assertTrue(p3.renderModel());
    }

    @Test
    void nanDistanceDoesNotSuspendMachine() {
        LODManager manager = new LODManager(LodSettings.fixed(true, 16.0, 32.0, 64.0, 128.0, 3.0));
        assertEquals(LodLevel.LOD0, manager.resolveLod(Double.NaN, null, false, false));
        assertEquals(LodLevel.LOD1, manager.resolveLod(Double.NaN, LodLevel.LOD1, false, false));
    }

    @Test
    void nonMonotonicDistancesAreNormalizedSoBlacklistedLod0MachineIsNotSuspended() {
        // Misconfigured lod0=40 > lod1=20: normalized d1 must be >= d0=40.
        LODManager manager = new LODManager(LodSettings.fixed(true, 40.0, 20.0, 15.0, 10.0, 3.0));
        assertEquals(LodLevel.LOD0, manager.resolveLod(30.0 * 30.0, null, false, true),
                "Blacklisted machine inside LOD0 must not jump to SUSPENDED when lod0 > lod1");
        assertEquals(LodLevel.SUSPENDED, manager.resolveLod(45.0 * 45.0, null, false, true));
    }
}
