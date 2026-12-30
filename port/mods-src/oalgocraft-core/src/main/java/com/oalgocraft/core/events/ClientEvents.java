package com.oalgocraft.core.events;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.rules.AgeLock;
import com.oalgocraft.core.rules.AgeRules;
import com.oalgocraft.core.rules.RulesManager;
import com.oalgocraft.core.sync.ClientState;
import java.util.List;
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
    private static final Component SEALED_STORAGE_HINT_LINE =
            Component.translatableWithFallback(AgeLock.SEALED_STORAGE_HINT_KEY, AgeLock.SEALED_STORAGE_HINT_FALLBACK)
                    .withStyle(ChatFormatting.GRAY);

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
        com.oalgocraft.core.client.PlayerSkinResolver.clearSession();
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
        var ages = RulesManager.forSide(true);
        AgeRules rules = ages.rules();
        if (player.isCreative() && rules.exemptCreative()) return;
        int current = AgeLock.playerAge(player);
        if (current >= rules.maxAge()) return;
        int required = ages.age(event.getItemStack());
        appendLockedTooltip(event.getToolTip(), rules, required, current);
    }

    static void appendLockedTooltip(List<Component> tooltip, AgeRules rules, int requiredAge, int playerAge) {
        if (tooltip == null || requiredAge <= playerAge) {
            return;
        }
        tooltip.add(requiresLine(rules, requiredAge));
        tooltip.add(SEALED_STORAGE_HINT_LINE);
    }

    private static Component requiresLine(AgeRules rules, int required) {
        CachedTooltips cache = cachedTooltips;
        if (cache == null || cache.rules() != rules) {
            int max = Math.max(0, rules.maxAge());
            Component[] lines = new Component[max + 1];
            for (int i = 0; i <= max; i++) {
                lines[i] = buildRequiresLine(rules, i);
            }
            cache = new CachedTooltips(rules, lines);
            cachedTooltips = cache;
        }
        Component[] lines = cache.requiresLines();
        if (required >= 0 && required < lines.length) {
            return lines[required];
        }
        return buildRequiresLine(rules, required);
    }

    private static Component buildRequiresLine(AgeRules rules, int required) {
        return Component.translatableWithFallback(
                AgeLock.REQUIRES_AGE_KEY,
                AgeLock.REQUIRES_AGE_FALLBACK,
                rules.ageName(required)
        ).withStyle(ChatFormatting.GOLD);
    }
}
