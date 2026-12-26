package com.oalgocraft.core.events;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.rules.AgeLock;
import com.oalgocraft.core.rules.AgeRules;
import com.oalgocraft.core.rules.RulesManager;
import com.oalgocraft.core.sync.ClientState;
import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.network.chat.Component;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.event.entity.player.ItemTooltipEvent;

@EventBusSubscriber(modid = OalgoCraft.MOD_ID, value = Dist.CLIENT)
public final class ClientEvents {
    private record CachedTooltips(AgeRules rules, Component[] requiresLines) {
    }

    private static volatile CachedTooltips cachedTooltips;

    private ClientEvents() {
    }

    @SubscribeEvent
    public static void onLogout(ClientPlayerNetworkEvent.LoggingOut event) {
        cachedTooltips = null;
        ClientState.reset();
        RulesManager.resetClient();
        com.oalgocraft.core.crafting.CraftingConflictClientState.clear();
    }

    @SubscribeEvent
    public static void onClientTick(ClientTickEvent.Post event) {
        var player = Minecraft.getInstance().player;
        ClientState.setCreative(player == null ? null : player.isCreative());
    }

    @SubscribeEvent
    public static void onTooltip(ItemTooltipEvent event) {
        var player = event.getEntity();
        if (player == null) return;
        int required = AgeLock.requiredAge(player, event.getItemStack());
        if (required <= AgeLock.playerAge(player)) return;
        event.getToolTip().clear();
        event.getToolTip().add(AgeLock.HIDDEN_NAME);
        event.getToolTip().add(requiresLine(RulesManager.forSide(true).rules(), required));
    }

    private static Component requiresLine(AgeRules rules, int required) {
        CachedTooltips cache = cachedTooltips;
        if (cache == null || cache.rules() != rules) {
            int max = Math.max(0, rules.maxAge());
            Component[] lines = new Component[max + 1];
            for (int i = 0; i <= max; i++) {
                lines[i] = Component.literal("Requires the " + rules.ageName(i)).withStyle(ChatFormatting.GRAY);
            }
            cache = new CachedTooltips(rules, lines);
            cachedTooltips = cache;
        }
        Component[] lines = cache.requiresLines();
        if (required >= 0 && required < lines.length) {
            return lines[required];
        }
        return Component.literal("Requires the " + rules.ageName(required)).withStyle(ChatFormatting.GRAY);
    }
}
