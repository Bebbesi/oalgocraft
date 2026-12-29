package com.oalgocraft.client.gui;

import com.mojang.blaze3d.platform.Window;
import com.oalgocraft.client.OalgoCraftClient;
import java.lang.ref.WeakReference;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import org.jspecify.annotations.Nullable;

/**
 * Lowers the GUI scale while a {@link FittedScreen} is open that does not fit in the window.
 *
 * <p>Minecraft picks a scale that leaves at least 320x240. The Draconium Chest needs 478x268, so with the automatic
 * scale the outer slots and the hotbar were outside a 2560x1440 screen or a small window. The option of the player does
 * not change, and its scale comes back when the screen closes.
 */
@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class ScreenFit {
    private static @Nullable WeakReference<Screen> lastScreenRef;

    private ScreenFit() {}

    /** Sets the scale once for each new screen. The size of a screen is known only after the game has opened it. */
    @SubscribeEvent
    public static void onClientTick(ClientTickEvent.Post event) {
        Minecraft minecraft = Minecraft.getInstance();
        Screen screen = minecraft.gui.screen();
        Screen previous = lastScreenRef != null ? lastScreenRef.get() : null;
        if (screen == previous) {
            return;
        }
        lastScreenRef = screen != null ? new WeakReference<>(screen) : null;
        if (!(screen instanceof FittedScreen) && !(previous instanceof FittedScreen)) {
            return;
        }
        Window window = minecraft.getWindow();
        int wanted = window.calculateScale(minecraft.options.guiScale().get(), minecraft.isEnforceUnicode());
        if (window.getGuiScale() != wanted) {
            minecraft.resizeGui();
        }
    }

    @SubscribeEvent
    public static void onLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        lastScreenRef = null;
    }

    /** The scale to use instead of {@code normal} for the screen that is open now. */
    public static int scaleFor(Window window, int normal) {
        Minecraft minecraft = Minecraft.getInstance();
        if (minecraft == null || minecraft.gui == null || !(minecraft.gui.screen() instanceof FittedScreen screen)) {
            return normal;
        }
        return fit(
                normal,
                window.getWidth(),
                window.getHeight(),
                screen.oalgocraft$fittedWidth(),
                screen.oalgocraft$fittedHeight());
    }

    static int fit(int scale, int windowWidth, int windowHeight, int width, int height) {
        int fitted = scale;
        while (fitted > 1 && (scaled(windowWidth, fitted) < width || scaled(windowHeight, fitted) < height)) {
            fitted--;
        }
        return fitted;
    }

    /** Rounds up like {@code Window.setGuiScale}, so that a screen as big as the window always fits. */
    private static int scaled(int size, int scale) {
        return Math.ceilDiv(size, scale);
    }
}
