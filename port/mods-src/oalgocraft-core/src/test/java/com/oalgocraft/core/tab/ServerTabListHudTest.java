package com.oalgocraft.core.tab;

import net.minecraft.ChatFormatting;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class ServerTabListHudTest {
    @Test
    void computesMsptAndTpsAccurately() {
        assertEquals(0.0, ServerTabListHud.computeMspt(-500L), 1.0E-6);
        assertEquals(12.5, ServerTabListHud.computeMspt(12_500_000L), 1.0E-6);
        assertEquals(20.0, ServerTabListHud.computeTps(0.0), 1.0E-6);
        assertEquals(20.0, ServerTabListHud.computeTps(12.5), 1.0E-6);
        assertEquals(20.0, ServerTabListHud.computeTps(50.0), 1.0E-6);
        assertEquals(10.0, ServerTabListHud.computeTps(100.0), 1.0E-6);
    }

    @Test
    void selectsColorThresholdsCorrectly() {
        assertEquals(ChatFormatting.GREEN, ServerTabListHud.tpsColor(20.0));
        assertEquals(ChatFormatting.YELLOW, ServerTabListHud.tpsColor(18.0));
        assertEquals(ChatFormatting.RED, ServerTabListHud.tpsColor(12.0));

        assertEquals(ChatFormatting.GREEN, ServerTabListHud.msptColor(15.0));
        assertEquals(ChatFormatting.YELLOW, ServerTabListHud.msptColor(38.0));
        assertEquals(ChatFormatting.RED, ServerTabListHud.msptColor(55.0));

        assertEquals(ChatFormatting.GREEN, ServerTabListHud.pingColor(35));
        assertEquals(ChatFormatting.YELLOW, ServerTabListHud.pingColor(110));
        assertEquals(ChatFormatting.RED, ServerTabListHud.pingColor(240));
    }

    @Test
    void formatsFooterCleanly() {
        assertEquals("Ping: 28ms  |  TPS: 20.0  |  MSPT: 6.5ms",
                ServerTabListHud.formatFooterPlain(28, 20.0, 6.5));
        assertEquals("Ping: 0ms  |  TPS: 16.7  |  MSPT: 60.0ms",
                ServerTabListHud.formatFooterPlain(-5, 16.6667, 60.0));
        assertEquals("0.0ms", ServerTabListHud.formatTenths(Double.NaN, true));
        assertEquals("20.0", ServerTabListHud.formatTenths(20.04, false));
    }

    @Test
    void deduplicatesUnchangedFooterUpdates() {
        long key = ServerTabListHud.packFooterKey(30, ServerTabListHud.toTenths(20.0), ServerTabListHud.toTenths(12.3));
        assertTrue(ServerTabListHud.shouldSendUpdate(null, 30, 20.0, 12.3, false));
        assertFalse(ServerTabListHud.shouldSendUpdate(key, 30, 20.0, 12.34, false));
        assertTrue(ServerTabListHud.shouldSendUpdate(key, 30, 20.0, 12.34, true));
        assertTrue(ServerTabListHud.shouldSendUpdate(key, 31, 20.0, 12.3, false));
        assertTrue(ServerTabListHud.shouldSendUpdate(key, 30, 19.9, 12.3, false));
        assertTrue(ServerTabListHud.shouldSendUpdate(key, 30, 20.0, 12.4, false));
    }
}
