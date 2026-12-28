package com.oalgocraft.core.tab;

import com.oalgocraft.core.OalgoCraft;
import java.util.List;
import java.util.Locale;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.protocol.game.ClientboundTabListPacket;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;

/**
 * Broadcasts a per-player Tab List header &amp; footer showing each player's own Ping (ms)
 * along with the server's live TPS and MSPT.
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class ServerTabListHud {
    private static final int UPDATE_INTERVAL_TICKS = 20;
    private static final Component HEADER = Component.literal("OalgoCraft")
            .withStyle(ChatFormatting.GOLD, ChatFormatting.BOLD);

    private ServerTabListHud() {
    }

    @SubscribeEvent
    public static void onServerTickPost(ServerTickEvent.Post event) {
        MinecraftServer server = event.getServer();
        if (server == null || server.getTickCount() % UPDATE_INTERVAL_TICKS != 0) {
            return;
        }
        List<ServerPlayer> players = server.getPlayerList().getPlayers();
        if (players.isEmpty()) {
            return;
        }
        double mspt = computeMspt(server.getAverageTickTimeNanos());
        double tps = computeTps(mspt);
        for (ServerPlayer player : players) {
            sendToPlayer(player, tps, mspt);
        }
    }

    @SubscribeEvent
    public static void onPlayerLoggedIn(PlayerEvent.PlayerLoggedInEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) {
            return;
        }
        MinecraftServer server = player.level().getServer();
        if (server == null) {
            return;
        }
        double mspt = computeMspt(server.getAverageTickTimeNanos());
        double tps = computeTps(mspt);
        sendToPlayer(player, tps, mspt);
    }

    private static void sendToPlayer(ServerPlayer player, double tps, double mspt) {
        if (player == null || player.connection == null) {
            return;
        }
        int pingMs = Math.max(0, player.connection.latency());
        Component footer = buildFooter(pingMs, tps, mspt);
        player.connection.send(new ClientboundTabListPacket(HEADER, footer));
    }

    static double computeMspt(long averageTickTimeNanos) {
        return Math.max(0.0, averageTickTimeNanos / 1_000_000.0);
    }

    static double computeTps(double mspt) {
        return mspt <= 0.0 ? 20.0 : Math.min(20.0, 1000.0 / Math.max(50.0, mspt));
    }

    static ChatFormatting tpsColor(double tps) {
        if (tps >= 19.5) {
            return ChatFormatting.GREEN;
        }
        if (tps >= 16.0) {
            return ChatFormatting.YELLOW;
        }
        return ChatFormatting.RED;
    }

    static ChatFormatting msptColor(double mspt) {
        if (mspt <= 30.0) {
            return ChatFormatting.GREEN;
        }
        if (mspt <= 45.0) {
            return ChatFormatting.YELLOW;
        }
        return ChatFormatting.RED;
    }

    static ChatFormatting pingColor(int pingMs) {
        if (pingMs <= 60) {
            return ChatFormatting.GREEN;
        }
        if (pingMs <= 150) {
            return ChatFormatting.YELLOW;
        }
        return ChatFormatting.RED;
    }

    static String formatFooterPlain(int pingMs, double tps, double mspt) {
        return String.format(Locale.ROOT, "Ping: %dms  |  TPS: %.1f  |  MSPT: %.1fms",
                Math.max(0, pingMs), tps, mspt);
    }

    static Component buildFooter(int pingMs, double tps, double mspt) {
        int clampedPing = Math.max(0, pingMs);
        MutableComponent line = Component.empty();
        line.append(Component.literal("Ping: ").withStyle(ChatFormatting.GRAY));
        line.append(Component.literal(clampedPing + "ms").withStyle(pingColor(clampedPing)));
        line.append(Component.literal("  |  ").withStyle(ChatFormatting.DARK_GRAY));
        line.append(Component.literal("TPS: ").withStyle(ChatFormatting.GRAY));
        line.append(Component.literal(String.format(Locale.ROOT, "%.1f", tps)).withStyle(tpsColor(tps)));
        line.append(Component.literal("  |  ").withStyle(ChatFormatting.DARK_GRAY));
        line.append(Component.literal("MSPT: ").withStyle(ChatFormatting.GRAY));
        line.append(Component.literal(String.format(Locale.ROOT, "%.1fms", mspt)).withStyle(msptColor(mspt)));
        return line;
    }
}
