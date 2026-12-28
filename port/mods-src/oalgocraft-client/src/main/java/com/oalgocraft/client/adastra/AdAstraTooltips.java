package com.oalgocraft.client.adastra;

import com.oalgocraft.client.OalgoCraftClient;
import java.util.List;
import java.util.Objects;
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
        next = lines.stream().filter(Objects::nonNull).toList();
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
