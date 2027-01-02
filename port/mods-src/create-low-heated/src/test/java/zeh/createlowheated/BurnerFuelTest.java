package zeh.createlowheated;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class BurnerFuelTest {
    @Test
    void theNextPieceIsTakenBeforeTheFireGoesOut() {
        BurnerFuel fire = new BurnerFuel();
        fire.add(1600);
        int ticks = 0;
        while (!fire.wantsFuel()) {
            fire.tick();
            ticks++;
        }
        assertTrue(fire.isBurning());
        assertEquals(1600 - BurnerFuel.REFILL_AT, ticks);
        fire.add(1600);
        assertEquals(1600 + BurnerFuel.REFILL_AT, fire.remaining());
    }

    @Test
    void withoutFuelItGoesOutAndStaysOut() {
        BurnerFuel fire = new BurnerFuel();
        fire.add(1);
        fire.tick();
        assertFalse(fire.isBurning());
        fire.tick();
        assertEquals(0, fire.remaining());
    }

    @Test
    void aBrokenSaveCannotMakeItNegative() {
        BurnerFuel fire = new BurnerFuel();
        fire.setRemaining(-5);
        assertEquals(0, fire.remaining());
    }

    @Test
    void nonPositiveFuelAdditionDoesNotReduceBurnTime() {
        BurnerFuel fire = new BurnerFuel();
        fire.add(100);
        fire.add(0);
        fire.add(-50);
        assertEquals(100, fire.remaining());
    }
}
