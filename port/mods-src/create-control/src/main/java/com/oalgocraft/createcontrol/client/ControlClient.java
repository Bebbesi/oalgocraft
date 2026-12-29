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
    /** The open screen, also while its delete confirmation is in front of it. */
    @Nullable
    static ControlScreen current;

    private ControlClient() {
    }

    public static void receive(MachinePagePayload page) {
        if (page.open()) {
            current = new ControlScreen(page);
            Minecraft.getInstance().gui.setScreen(current);
        } else if (current != null) {
            Screen shown = Minecraft.getInstance().gui.screen();
            if (shown == current || shown instanceof ConfirmScreen) {
                current.update(page);
            } else {
                // Something else, such as the death screen, took the place of the confirmation.
                current = null;
                ClientPacketDistributor.sendToServer(new ActionPayload(ActionPayload.Action.CLOSE, List.of(), false));
            }
        }
    }
}
