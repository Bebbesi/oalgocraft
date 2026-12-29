package com.oalgocraft.core.contraption;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import net.minecraft.nbt.CompoundTag;
import org.joml.Quaterniond;
import org.joml.Vector3d;
import org.junit.jupiter.api.Test;

class ContraptionRulesTest {
    private static final Quaterniond NO_TURN = new Quaterniond();

    @Test
    void aHighFlightIsNotLostButOrbitAndVoidAre() {
        assertFalse(ContraptionRules.isOutOfWorld(400, -64, 319));
        assertTrue(ContraptionRules.isOutOfWorld(7000, -64, 319));
        assertFalse(ContraptionRules.isOutOfWorld(-100, -64, 319));
        assertTrue(ContraptionRules.isOutOfWorld(-200, -64, 319));
    }

    @Test
    void movingOrTurningIsNotStandingStill() {
        Vector3d here = new Vector3d(1, 2, 3);
        assertTrue(ContraptionRules.isStill(here, NO_TURN, new Vector3d(1.01, 2, 3), NO_TURN));
        assertFalse(ContraptionRules.isStill(here, NO_TURN, new Vector3d(1.5, 2, 3), NO_TURN));
        assertFalse(ContraptionRules.isStill(here, NO_TURN, here, new Quaterniond().rotationY(0.1)));
        assertTrue(ContraptionRules.isStill(here, NO_TURN, here, new Quaterniond(0, 0, 0, -1)));
    }

    @Test
    void thePlayerHasToBeAtThePlaceItGoesBackTo() {
        Vector3d place = new Vector3d(0, 64, 0);
        assertTrue(ContraptionRules.isInRange(20, 70, 20, place, false));
        assertFalse(ContraptionRules.isInRange(30, 64, 30, place, false));
        assertFalse(ContraptionRules.isInRange(0, 200, 0, place, false));
        assertTrue(ContraptionRules.isInRange(0, 7000, 0, place, true));
    }

    @Test
    void anOverturnedContraptionKeepsOnlyItsHeading() {
        Quaterniond heading = new Quaterniond().rotationY(1.0);
        Quaterniond onItsSide = new Quaterniond(heading).rotateZ(Math.toRadians(100));
        assertEquals(0, ContraptionRules.angleBetween(heading, ContraptionRules.levelled(onItsSide)), 1.0e-6);
        Quaterniond onASlope = new Quaterniond(heading).rotateX(Math.toRadians(15));
        assertEquals(0, ContraptionRules.angleBetween(onASlope, ContraptionRules.levelled(onASlope)), 1.0e-6);
    }

    @Test
    void theWaitCountsDown() {
        assertEquals(0, ContraptionRules.secondsLeft(null, 5_000, 60_000));
        assertEquals(60, ContraptionRules.secondsLeft(5_000L, 5_000, 60_000));
        assertEquals(1, ContraptionRules.secondsLeft(5_000L, 64_500, 60_000));
        assertEquals(0, ContraptionRules.secondsLeft(5_000L, 65_000, 60_000));
    }

    @Test
    void aRestPointIsSavedNextToTheDataOfOtherMods() {
        CompoundTag data = new CompoundTag();
        data.putString("other", "kept");
        RestPoint rest = RestPoint.at(new Vector3d(1.5, 64, -3), new Quaterniond().rotationY(0.5), "a:b", 42)
                .withFlung(true);
        CompoundTag saved = rest.writeTo(data);
        assertEquals("kept", saved.getStringOr("other", ""));
        assertEquals(rest.position(), RestPoint.read(saved).position());
        assertEquals("a:b", RestPoint.read(saved).dimension());
        assertEquals(42, RestPoint.read(saved).stamp());
        assertTrue(RestPoint.read(saved).flung());
        assertNull(RestPoint.read(data));
        assertNull(RestPoint.read(null));
    }
}
