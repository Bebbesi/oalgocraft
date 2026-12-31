package com.oalgocraft.core.events;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;

final class StructureGateFakePlayerTest {

    @Test
    void realPlayerAlwaysUsesDirectAge() {
        assertEquals(5, StructureGateEvents.resolveActorAge(false, 5, 16, 1));
        assertEquals(1, StructureGateEvents.resolveActorAge(false, 1, null, -1));
    }

    @Test
    void fakePlayerWithOnlineUnlockedOwnerInheritsOwnerAge() {
        assertEquals(16, StructureGateEvents.resolveActorAge(true, 1, 16, 1));
        assertEquals(Integer.MAX_VALUE, StructureGateEvents.resolveActorAge(true, 1, Integer.MAX_VALUE, 1));
    }

    @Test
    void fakePlayerWithOnlineLockedOwnerRemainsBlocked() {
        assertEquals(1, StructureGateEvents.resolveActorAge(true, 1, 1, 16));
    }

    @Test
    void genericFakePlayerWithNoNearbyPlayerIsExemptForAutomation() {
        assertEquals(Integer.MAX_VALUE, StructureGateEvents.resolveActorAge(true, 1, null, -1));
    }

    @Test
    void genericFakePlayerNearLockedPlayerUsesNearbyPlayerAge() {
        assertEquals(1, StructureGateEvents.resolveActorAge(true, 1, null, 1));
        assertEquals(12, StructureGateEvents.resolveActorAge(true, 1, null, 12));
    }
}
