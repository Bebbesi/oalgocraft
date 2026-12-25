package com.oalgocraft.client.events;

import com.oalgocraft.client.OalgoCraftClient;
import java.util.List;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientChatReceivedEvent;

/**
 * Hides the advertising and alpha notices that several mods send to the chat every time a player joins.
 *
 * <p>Only system messages that begin with one of the known texts are hidden. Messages of players, and useful notices
 * such as the food groups of Nourished or the ammunition rules, stay.
 */
@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class JoinMessageFilter {
    private static final List<String> HIDDEN = List.of(
            "Hello, thank you for downloading Terralith",
            "Beware the thunder bringing forth demonic arachnid overlords",
            "TIER 1 Patreon perks found",
            "TIER 2 Patreon perks found",
            "TIER 3 Patreon perks found",
            "[Warning] Ender IO is in alpha",
            "[Mekanism] Warning: Mekanism is currently in alpha",
            "Thank you for using Effortless Building!");

    private JoinMessageFilter() {}

    @SubscribeEvent
    public static void onSystemMessage(ClientChatReceivedEvent.System event) {
        if (!event.isOverlay() && isHidden(event.getMessage().getString())) {
            event.setCanceled(true);
        }
    }

    static boolean isHidden(String message) {
        String text = withoutFormatting(message).strip();
        return HIDDEN.stream().anyMatch(text::startsWith);
    }

    private static String withoutFormatting(String message) {
        return message.replaceAll("\u00a7.", "");
    }
}
