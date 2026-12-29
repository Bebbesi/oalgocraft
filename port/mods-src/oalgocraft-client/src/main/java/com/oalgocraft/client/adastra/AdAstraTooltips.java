package com.oalgocraft.client.adastra;

import com.oalgocraft.client.OalgoCraftClient;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import net.minecraft.client.Minecraft;
import net.minecraft.network.chat.Component;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ScreenEvent;

/** Shows the tooltips of the energy, fluid and progress bars of Ad Astra, which its 26.4 port throws away. */
@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class AdAstraTooltips {
    private static List<Component> next = List.of();

    private AdAstraTooltips() {}

    public static void show(List<Component> lines) {
        if (lines == null || lines.isEmpty()) {
            next = List.of();
            return;
        }
        int n = lines.size();
        boolean hasNull = false;
        for (int i = 0; i < n; i++) {
            if (lines.get(i) == null) {
                hasNull = true;
                break;
            }
        }
        if (!hasNull) {
            next = List.copyOf(lines);
            return;
        }
        List<Component> filtered = new ArrayList<>(n - 1);
        for (int i = 0; i < n; i++) {
            Component c = lines.get(i);
            if (c != null) {
                filtered.add(c);
            }
        }
        next = filtered.isEmpty() ? List.of() : List.copyOf(filtered);
    }

    static List<Component> takePending() {
        List<Component> lines = next;
        if (lines.isEmpty()) {
            return List.of();
        }
        next = List.of();
        return lines;
    }

    @SubscribeEvent
    static void clearOnClose(ScreenEvent.Closing event) {
        next = List.of();
    }

    @SubscribeEvent
    static void clearOnLogout(ClientPlayerNetworkEvent.LoggingOut event) {
        next = List.of();
    }

    @SubscribeEvent
    static void draw(ScreenEvent.Render.Foreground event) {
        List<Component> lines = takePending();
        if (lines.isEmpty()) return;
        var graphics = event.getGuiGraphics();
        graphics.setTooltipForNextFrame(Minecraft.getInstance().font, lines, Optional.empty(), graphics.mouseX(),
                graphics.mouseY());
    }
}
