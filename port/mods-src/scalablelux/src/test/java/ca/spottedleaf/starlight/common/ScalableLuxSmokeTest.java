package ca.spottedleaf.starlight.common;

import ca.spottedleaf.starlight.common.light.SWMRNibbleArray;
import ca.spottedleaf.starlight.common.util.CoordinateUtils;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

class ScalableLuxSmokeTest {

    @Test
    void swmrNibbleArrayRoundTripAndPublish() {
        SWMRNibbleArray arr = new SWMRNibbleArray();
        assertTrue(arr.isUninitialisedUpdating());
        arr.set(3, 5, 7, 15);
        assertEquals(15, arr.getUpdating(3, 5, 7));
        assertTrue(arr.updateVisible());
        assertEquals(15, arr.getVisible(3, 5, 7));
    }

    @Test
    void coordinateUtilsKeyPacking() {
        long key = CoordinateUtils.getChunkKey(-42, 137);
        assertEquals(-42, CoordinateUtils.getChunkX(key));
        assertEquals(137, CoordinateUtils.getChunkZ(key));
    }
}
