package com.oalgocraft.client.net;

import com.oalgocraft.client.mixin.PacketProcessorAccessor;
import java.util.Queue;
import java.util.function.BooleanSupplier;
import java.util.function.Supplier;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.network.PacketProcessor;
import net.minecraft.network.protocol.common.ClientCommonPacketListener;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Discards stale play-phase custom payload work queued in {@link PacketProcessor} after a
 * {@link ClientPacketListener} has started closing or disconnected, preventing post-disconnect
 * {@code UnsupportedOperationException} / {@code NullPointerException} bursts when queued tasks
 * drain on the next client tick after {@code Minecraft.player} is cleared.
 *
 * <p>Configuration-phase listeners and active play listeners (including login transition before
 * {@code Minecraft.player} is assigned, respawn, and dimension switches) are never skipped, so
 * legitimate payloads and genuine in-game errors remain untouched.
 */
public final class DisconnectPayloadGuard {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-net");

    private DisconnectPayloadGuard() {}

    /**
     * Pure predicate: skips only play-phase listeners that are no longer accepting messages.
     */
    public static boolean shouldSkipPlayTask(boolean isPlayListener, boolean acceptingMessages) {
        return isPlayListener && !acceptingMessages;
    }

    /**
     * Returns {@code true} only when {@code listener} is a play-phase {@link ClientPacketListener}
     * whose connection is closed or no longer accepting messages.
     */
    public static boolean isStalePlayListener(ClientCommonPacketListener listener) {
        if (!(listener instanceof ClientPacketListener playListener)) {
            return false;
        }
        return shouldSkipPlayTask(true, playListener.isAcceptingMessages());
    }

    /**
     * Wraps a play-phase {@link Runnable} so it becomes a no-op if the listener closes between
     * scheduling on the network thread and draining on the render thread.
     */
    public static Runnable wrapPlayTask(ClientCommonPacketListener listener, Runnable task) {
        if (task == null || !(listener instanceof ClientPacketListener playListener)) {
            return task;
        }
        return wrapRunnable(() -> !playListener.isAcceptingMessages(), task);
    }

    /**
     * Wraps a play-phase {@link Supplier} so it returns {@code null} without executing if the
     * listener closes between scheduling on the network thread and draining on the render thread.
     */
    public static <T> Supplier<T> wrapPlayTask(ClientCommonPacketListener listener, Supplier<T> task) {
        if (task == null || !(listener instanceof ClientPacketListener playListener)) {
            return task;
        }
        return wrapSupplier(() -> !playListener.isAcceptingMessages(), task);
    }

    static Runnable wrapRunnable(BooleanSupplier isStale, Runnable task) {
        if (task == null) {
            return null;
        }
        return () -> {
            if (!isStale.getAsBoolean()) {
                task.run();
            }
        };
    }

    static <T> Supplier<T> wrapSupplier(BooleanSupplier isStale, Supplier<T> task) {
        if (task == null) {
            return null;
        }
        return () -> isStale.getAsBoolean() ? null : task.get();
    }

    /**
     * Drains all pending packets/payload tasks from the client {@link PacketProcessor} queue on
     * disconnect so stale tasks cannot run on subsequent ticks or pin old world references.
     */
    public static int clearQueuedPackets(PacketProcessor processor) {
        if (processor == null) {
            return 0;
        }
        Queue<?> queue = ((PacketProcessorAccessor) processor).oalgocraft$getPacketsToBeHandled();
        int dropped = drainQueue(queue);
        if (dropped > 0) {
            LOGGER.debug("[oalgocraft-net] Dropped {} stale queued packet task(s) on disconnect", dropped);
        }
        return dropped;
    }

    static int drainQueue(Queue<?> queue) {
        if (queue == null) {
            return 0;
        }
        int dropped = 0;
        while (queue.poll() != null) {
            dropped++;
        }
        return dropped;
    }
}
