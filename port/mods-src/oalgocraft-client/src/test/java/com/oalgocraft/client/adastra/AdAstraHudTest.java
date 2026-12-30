package com.oalgocraft.client.adastra;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

final class AdAstraHudTest {
    @Test
    void ratioClampsSafely() {
        assertEquals(0.0, AdAstraHud.ratio(10, 0));
        assertEquals(0.0, AdAstraHud.ratio(10, -5));
        assertEquals(0.0, AdAstraHud.ratio(-3, 100));
        assertEquals(0.5, AdAstraHud.ratio(50, 100), 1e-9);
        assertEquals(1.0, AdAstraHud.ratio(250, 100), 1e-9);
    }

    @Test
    void percentFormatsAndCachesTenths() {
        assertEquals("0.0%", AdAstraHud.percent(0.0));
        assertEquals("50.0%", AdAstraHud.percent(0.5));
        assertEquals("100.0%", AdAstraHud.percent(1.0));
        assertEquals("100.0%", AdAstraHud.percent(1.5));
        assertEquals("0.0%", AdAstraHud.percent(-0.2));
        assertEquals(AdAstraHud.percent(0.333), AdAstraHud.percent(0.333));
    }
}
