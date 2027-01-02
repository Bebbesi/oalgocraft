package com.latexcraft.v3.weapon.ranged;

import java.util.UUID;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.item.ItemStack;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;

/**
 * Bounded, zero-leak server tick scheduler for the Chrome-Polymer Repeating Crossbow's staggered
 * 3-bolt pressurized burst ({@code tick 0, +3, +6}).
 *
 * <p>Uses a fixed-capacity primitive slot table (32 concurrent player bursts), holds zero
 * {@code Entity} or {@code Level} references across ticks, validates weapon ownership on every
 * follow-up shot, and wipes cleanly on {@link ServerStoppedEvent}.
 */
public final class RangedBurstScheduler {

    public static final int MAX_SLOTS = 32;

    private static final UUID[] PLAYER_IDS = new UUID[MAX_SLOTS];
    private static final int[] SHOTS_REMAINING = new int[MAX_SLOTS];
    private static final int[] NEXT_SHOT_INDEX = new int[MAX_SLOTS];
    private static final int[] TICKS_UNTIL_NEXT = new int[MAX_SLOTS];
    private static final boolean[] MAIN_HAND = new boolean[MAX_SLOTS];

    private RangedBurstScheduler() {}

    /**
     * Queues follow-up burst shots (typically 2 remaining shots after immediate shot #0) for
     * {@code playerId}. Replaces any already-pending burst for the same player.
     */
    public static synchronized boolean scheduleBurst(
            UUID playerId,
            int remainingShots,
            int firstQueuedIndex,
            int intervalTicks,
            boolean isMainHand
    ) {
        if (playerId == null || remainingShots <= 0) {
            return false;
        }
        int safeInterval = Math.max(1, intervalTicks);
        int freeSlot = -1;
        for (int i = 0; i < MAX_SLOTS; i++) {
            if (playerId.equals(PLAYER_IDS[i])) {
                assignSlot(i, playerId, remainingShots, firstQueuedIndex, safeInterval, isMainHand);
                return true;
            }
            if (freeSlot < 0 && PLAYER_IDS[i] == null) {
                freeSlot = i;
            }
        }
        if (freeSlot < 0) {
            return false;
        }
        assignSlot(freeSlot, playerId, remainingShots, firstQueuedIndex, safeInterval, isMainHand);
        return true;
    }

    private static void assignSlot(
            int slot,
            UUID playerId,
            int remainingShots,
            int nextIndex,
            int intervalTicks,
            boolean isMainHand
    ) {
        PLAYER_IDS[slot] = playerId;
        SHOTS_REMAINING[slot] = remainingShots;
        NEXT_SHOT_INDEX[slot] = nextIndex;
        TICKS_UNTIL_NEXT[slot] = intervalTicks;
        MAIN_HAND[slot] = isMainHand;
    }

    /** Returns count of currently active queued player bursts (for unit tests &amp; diagnostics). */
    public static synchronized int activeBurstCount() {
        int count = 0;
        for (int i = 0; i < MAX_SLOTS; i++) {
            if (PLAYER_IDS[i] != null && SHOTS_REMAINING[i] > 0) {
                count++;
            }
        }
        return count;
    }

    /** Clears all pending burst entries immediately (server stop or test cleanup). */
    public static synchronized void clearAll() {
        for (int i = 0; i < MAX_SLOTS; i++) {
            PLAYER_IDS[i] = null;
            SHOTS_REMAINING[i] = 0;
            NEXT_SHOT_INDEX[i] = 0;
            TICKS_UNTIL_NEXT[i] = 0;
            MAIN_HAND[i] = true;
        }
    }

    /** Game-bus {@link ServerTickEvent.Post} handler driving staggered crossbow follow-up bolts. */
    public static void onServerTickPost(ServerTickEvent.Post event) {
        MinecraftServer server = event.getServer();
        if (server == null) {
            return;
        }

        // Fast-path scan without holding lock during entity spawns
        for (int i = 0; i < MAX_SLOTS; i++) {
            UUID readyPlayerId = null;
            int shotIndex = 0;
            boolean mainHand = true;

            synchronized (RangedBurstScheduler.class) {
                UUID pid = PLAYER_IDS[i];
                if (pid == null || SHOTS_REMAINING[i] <= 0) {
                    continue;
                }
                int ticks = TICKS_UNTIL_NEXT[i] - 1;
                if (ticks > 0) {
                    TICKS_UNTIL_NEXT[i] = ticks;
                    continue;
                }
                readyPlayerId = pid;
                shotIndex = NEXT_SHOT_INDEX[i];
                mainHand = MAIN_HAND[i];

                int left = SHOTS_REMAINING[i] - 1;
                if (left <= 0) {
                    PLAYER_IDS[i] = null;
                    SHOTS_REMAINING[i] = 0;
                    NEXT_SHOT_INDEX[i] = 0;
                    TICKS_UNTIL_NEXT[i] = 0;
                } else {
                    SHOTS_REMAINING[i] = left;
                    NEXT_SHOT_INDEX[i] = shotIndex + 1;
                    TICKS_UNTIL_NEXT[i] = RangedWeaponsV3Math.CROSSBOW_BURST_INTERVAL_TICKS;
                }
            }

            if (readyPlayerId != null) {
                ServerPlayer player = server.getPlayerList().getPlayer(readyPlayerId);
                if (player == null || !player.isAlive() || player.isSpectator()) {
                    cancelPlayer(readyPlayerId);
                    continue;
                }
                InteractionHand hand = mainHand ? InteractionHand.MAIN_HAND : InteractionHand.OFF_HAND;
                ItemStack held = player.getItemInHand(hand);
                if (!(held.getItem() instanceof ChromePolymerCrossbowItem)) {
                    cancelPlayer(readyPlayerId);
                    continue;
                }
                if (player.level() instanceof ServerLevel serverLevel) {
                    ChromePolymerCrossbowItem.fireSinglePressurizedBolt(serverLevel, player, shotIndex);
                }
            }
        }
    }

    /** Cancels any remaining burst shots for a specific player. */
    public static synchronized void cancelPlayer(UUID playerId) {
        if (playerId == null) {
            return;
        }
        for (int i = 0; i < MAX_SLOTS; i++) {
            if (playerId.equals(PLAYER_IDS[i])) {
                PLAYER_IDS[i] = null;
                SHOTS_REMAINING[i] = 0;
                NEXT_SHOT_INDEX[i] = 0;
                TICKS_UNTIL_NEXT[i] = 0;
            }
        }
    }

    /** Game-bus {@link ServerStoppedEvent} cleanup hook. */
    public static void onServerStopped(ServerStoppedEvent event) {
        clearAll();
    }
}
