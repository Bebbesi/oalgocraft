package com.oalgocraft.core.client;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.contraption.ContraptionRecovery;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.Tooltip;
import net.minecraft.client.gui.screens.PauseScreen;
import net.minecraft.network.chat.Component;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ScreenEvent;

/** Adds the button that runs {@code /unstuck} to the bottom right corner of the pause menu. */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID, value = Dist.CLIENT)
public final class UnstuckButton {
    private static final int WIDTH = 130;
    private static final int MARGIN = 6;
    /** Leaves room for the button that JEG puts in the same corner. In the top corners the clicks do not arrive. */
    private static final int BOTTOM = 56;

    private UnstuckButton() {}

    @SubscribeEvent
    public static void onScreenInit(ScreenEvent.Init.Post event) {
        if (event.getScreen() instanceof PauseScreen screen && screen.showsPauseMenu()
                && ContraptionRecovery.isAvailable()) {
            event.addListener(Button.builder(Component.translatable("gui.oalgocraft.unstuck"), button -> run())
                    .bounds(screen.width - WIDTH - MARGIN, screen.height - BOTTOM, WIDTH, Button.DEFAULT_HEIGHT)
                    .tooltip(Tooltip.create(Component.translatable("gui.oalgocraft.unstuck.tooltip")))
                    .build());
        }
    }

    private static void run() {
        Minecraft minecraft = Minecraft.getInstance();
        minecraft.gui.setScreen(null);
        minecraft.mouseHandler.grabMouse();
        if (minecraft.player != null) {
            minecraft.player.connection.sendCommand(ContraptionRecovery.COMMAND);
        }
    }
}
