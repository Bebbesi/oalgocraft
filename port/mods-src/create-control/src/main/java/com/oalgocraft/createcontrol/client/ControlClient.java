package com.oalgocraft.createcontrol.client;

import com.oalgocraft.createcontrol.net.ActionPayload;
import com.oalgocraft.createcontrol.net.MachinePagePayload;
import java.util.List;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.ConfirmScreen;
import net.minecraft.client.gui.screens.Screen;
import net.neoforged.neoforge.client.network.ClientPacketDistributor;
import org.jetbrains.annotations.Nullable;

public final class ControlClient {
    interface ActiveScreen {
        void update(MachinePagePayload page);

        void clearCaches();
    }

    /** The open screen, also while its delete confirmation is in front of it. */
    @Nullable
    static ActiveScreen current;

    private ControlClient() {
    }

    public static void receive(MachinePagePayload page) {
        if (page.open()) {
            onDisconnect();
            ControlScreen opened = new ControlScreen(page);
            current = opened;
            Minecraft.getInstance().gui.setScreen(opened);
        } else if (current != null) {
            Screen shown = Minecraft.getInstance().gui.screen();
            if (shown == current || shown instanceof ConfirmScreen) {
                current.update(page);
            } else {
                // Something else, such as the death screen, took the place of the confirmation.
                onDisconnect();
                ClientPacketDistributor.sendToServer(new ActionPayload(ActionPayload.Action.CLOSE, List.of(), false));
            }
        }
    }

    public static void onDisconnect() {
        ActiveScreen screen = current;
        current = null;
        if (screen != null) {
            screen.clearCaches();
        }
    }
}
