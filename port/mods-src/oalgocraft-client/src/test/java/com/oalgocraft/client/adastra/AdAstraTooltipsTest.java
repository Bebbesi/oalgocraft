package com.oalgocraft.client.adastra;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Arrays;
import java.util.List;
import net.minecraft.network.chat.Component;
import org.junit.jupiter.api.Test;

final class AdAstraTooltipsTest {
    @Test
    void showHandlesNullAndConsumesOnce() {
        AdAstraTooltips.show(null);
        assertTrue(AdAstraTooltips.takePending().isEmpty());

        AdAstraTooltips.show(List.of());
        assertTrue(AdAstraTooltips.takePending().isEmpty());

        Component line = Component.literal("Oxygen: 100%");
        AdAstraTooltips.show(Arrays.asList(line, null));
        List<Component> first = AdAstraTooltips.takePending();
        assertEquals(List.of(line), first);
        assertTrue(AdAstraTooltips.takePending().isEmpty());
    }

    @Test
    void adAstraHudPercentCachesDistinctOxygenAndBatteryWithoutThrashing() {
        String oxy1 = AdAstraHud.percent(0.873);
        String bat1 = AdAstraHud.percent(1.0);
        String oxy2 = AdAstraHud.percent(0.873);
        String bat2 = AdAstraHud.percent(1.0);

        assertEquals("87.3%", oxy1);
        assertEquals("100.0%", bat1);
        assertSame(oxy1, oxy2, "Alternating oxygen/battery percentages must hit cache without reallocating");
        assertSame(bat1, bat2, "Alternating oxygen/battery percentages must hit cache without reallocating");

        assertEquals("0.0%", AdAstraHud.percent(-0.25));
        assertEquals("0.0%", AdAstraHud.percent(0.0));
        assertEquals("100.0%", AdAstraHud.percent(1.5));
        assertEquals(0.0, AdAstraHud.ratio(10, 0));
        assertEquals(0.5, AdAstraHud.ratio(50, 100));
    }
}
