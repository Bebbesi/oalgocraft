package com.oalgocraft.core.events;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class SpawnGateEventsTest {
    @Test
    void clearCacheResetsTableToEmptyAndSubscribesToServerStop() throws Exception {
        SpawnGateEvents.clearCache();
        assertEquals(0, SpawnGateEvents.cachedTableLength());
        var onStop = SpawnGateEvents.class.getMethod(
                "onServerStopped", net.neoforged.neoforge.event.server.ServerStoppedEvent.class);
        assertTrue(onStop.isAnnotationPresent(net.neoforged.bus.api.SubscribeEvent.class));
    }
}
