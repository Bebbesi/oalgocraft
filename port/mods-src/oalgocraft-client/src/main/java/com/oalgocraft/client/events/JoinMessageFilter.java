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
        if (!event.isOverlay() && event.getMessage() != null && isHidden(event.getMessage().getString())) {
            event.setCanceled(true);
        }
    }

    static boolean isHidden(String message) {
        String text = withoutFormatting(message).strip();
        for (int i = 0, n = HIDDEN.size(); i < n; i++) {
            if (text.startsWith(HIDDEN.get(i))) {
                return true;
            }
        }
        return false;
    }

    private static String withoutFormatting(String message) {
        int first = message.indexOf('\u00a7');
        if (first < 0) {
            return message;
        }
        int len = message.length();
        StringBuilder sb = new StringBuilder(len);
        sb.append(message, 0, first);
        for (int i = first; i < len; i++) {
            char c = message.charAt(i);
            if (c == '\u00a7' && i + 1 < len) {
                i++;
                continue;
            }
            sb.append(c);
        }
        return sb.toString();
    }
}
