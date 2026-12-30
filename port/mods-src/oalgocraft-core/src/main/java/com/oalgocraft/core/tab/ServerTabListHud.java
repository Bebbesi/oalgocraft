package com.oalgocraft.core.tab;

import com.oalgocraft.core.OalgoCraft;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.protocol.game.ClientboundTabListPacket;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;

/**
 * Broadcasts a per-player Tab List header &amp; footer showing each player's own Ping (ms)
 * along with the server's live TPS and MSPT.
 *
 * <p>Reuses immutable label components, formats tenths without {@code String.format}, and
 * skips redundant {@link ClientboundTabListPacket} allocations/sends when a player's displayed
 * values are unchanged. Kill-switch: {@code -Doalgocraft.hud.dedupeTabList=false}.
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class ServerTabListHud {
    private static final int UPDATE_INTERVAL_TICKS = 20;
    private static final boolean DEDUPE_ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.hud.dedupeTabList", "true"));
    private static final Component HEADER = Component.literal("OalgoCraft")
            .withStyle(ChatFormatting.GOLD, ChatFormatting.BOLD);
    private static final Component LABEL_PING = Component.literal("Ping: ").withStyle(ChatFormatting.GRAY);
    private static final Component LABEL_SEP_TPS = Component.literal("  |  ").withStyle(ChatFormatting.DARK_GRAY);
    private static final Component LABEL_TPS = Component.literal("TPS: ").withStyle(ChatFormatting.GRAY);
    private static final Component LABEL_MSPT = Component.literal("MSPT: ").withStyle(ChatFormatting.GRAY);
    private static final ConcurrentHashMap<UUID, Long> LAST_SENT = new ConcurrentHashMap<>();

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
        int tpsTenths = toTenths(tps);
        int msptTenths = toTenths(mspt);
        for (int i = 0, n = players.size(); i < n; i++) {
            sendToPlayer(players.get(i), tps, mspt, tpsTenths, msptTenths, false);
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
        sendToPlayer(player, tps, mspt, toTenths(tps), toTenths(mspt), true);
    }

    @SubscribeEvent
    public static void onPlayerLoggedOut(PlayerEvent.PlayerLoggedOutEvent event) {
        if (event.getEntity() != null) {
            LAST_SENT.remove(event.getEntity().getUUID());
        }
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        LAST_SENT.clear();
    }

    private static void sendToPlayer(
            ServerPlayer player, double tps, double mspt, int tpsTenths, int msptTenths, boolean force) {
        if (player == null || player.connection == null) {
            return;
        }
        int pingMs = Math.max(0, player.connection.latency());
        if (DEDUPE_ENABLED && !force) {
            long key = packFooterKey(pingMs, tpsTenths, msptTenths);
            Long prev = LAST_SENT.get(player.getUUID());
            if (prev != null && prev == key) {
                return;
            }
            LAST_SENT.put(player.getUUID(), key);
        } else if (DEDUPE_ENABLED) {
            LAST_SENT.put(player.getUUID(), packFooterKey(pingMs, tpsTenths, msptTenths));
        }
        Component footer = buildFooter(pingMs, tps, mspt);
        player.connection.send(new ClientboundTabListPacket(HEADER, footer));
    }

    static int toTenths(double value) {
        if (!Double.isFinite(value) || value <= 0.0) {
            return 0;
        }
        return (int) Math.min(Integer.MAX_VALUE, Math.round(value * 10.0));
    }

    static long packFooterKey(int pingMs, int tpsTenths, int msptTenths) {
        long p = Math.max(0, Math.min(0xFFFFF, pingMs));
        long t = Math.max(0, Math.min(0x3FFFF, tpsTenths));
        long m = Math.max(0, Math.min(0x3FFFFF, msptTenths));
        return (p << 40) | (t << 22) | m;
    }

    static boolean shouldSendUpdate(Long previousKey, int pingMs, double tps, double mspt, boolean force) {
        if (force || previousKey == null) {
            return true;
        }
        return previousKey != packFooterKey(pingMs, toTenths(tps), toTenths(mspt));
    }

    static String formatTenths(double value, boolean appendMs) {
        int tenths = toTenths(value);
        int whole = tenths / 10;
        int frac = tenths % 10;
        StringBuilder sb = new StringBuilder(appendMs ? 10 : 8);
        sb.append(whole).append('.').append(frac);
        if (appendMs) {
            sb.append("ms");
        }
        return sb.toString();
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
        return "Ping: " + Math.max(0, pingMs) + "ms  |  TPS: " + formatTenths(tps, false)
                + "  |  MSPT: " + formatTenths(mspt, true);
    }

    static Component buildFooter(int pingMs, double tps, double mspt) {
        int clampedPing = Math.max(0, pingMs);
        MutableComponent line = Component.empty();
        line.append(LABEL_PING);
        line.append(Component.literal(clampedPing + "ms").withStyle(pingColor(clampedPing)));
        line.append(LABEL_SEP_TPS);
        line.append(LABEL_TPS);
        line.append(Component.literal(formatTenths(tps, false)).withStyle(tpsColor(tps)));
        line.append(LABEL_SEP_TPS);
        line.append(LABEL_MSPT);
        line.append(Component.literal(formatTenths(mspt, true)).withStyle(msptColor(mspt)));
        return line;
    }
}
