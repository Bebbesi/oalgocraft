package com.oalgocraft.client.adastra;

import static org.junit.jupiter.api.Assertions.assertEquals;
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
}
