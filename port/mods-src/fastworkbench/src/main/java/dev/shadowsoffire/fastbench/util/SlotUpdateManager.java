package dev.shadowsoffire.fastbench.util;

import java.util.ArrayList;
import java.util.IdentityHashMap;
import java.util.Map;
import java.util.UUID;

import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;
import org.jetbrains.annotations.Nullable;

import dev.shadowsoffire.fastbench.FastBench;
import dev.shadowsoffire.fastbench.api.ICraftingContainer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.AbstractCraftingMenu;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.level.Level;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.entity.player.PlayerContainerEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;

@EventBusSubscriber(modid = FastBench.MODID)
public class SlotUpdateManager {

    private static final Logger LOGGER = LogManager.getLogger(FastBench.MODID);
    static final int MAX_PENDING_UPDATES = 4096;

    private static final Object LOCK = new Object();

    /**
     * Map of scheduled updates. Updates are only executed on the server, as the client need not process recipe matches.
     */
    private static final Map<CraftingInventoryExt, Runnable> UPDATES = new IdentityHashMap<>();
    private static volatile boolean hasPending = false;

    /**
     * Reusable drain buffer (swapped out during flush for zero steady-state allocations and safe re-entrancy).
     */
    @Nullable
    private static ArrayList<Runnable> drainBuffer = new ArrayList<>();

    private static long serverTicks = 0;

    private static final class PendingUpdate implements Runnable {
        private final ServerLevel level;
        private final Player player;
        @Nullable
        private final UUID playerId;
        private final CraftingInventoryExt inv;
        private final ResultContainer result;

        PendingUpdate(ServerLevel level, Player player, CraftingInventoryExt inv, ResultContainer result) {
            this.level = level;
            this.player = player;
            this.playerId = player.getUUID();
            this.inv = inv;
            this.result = result;
        }

        boolean isStale() {
            if (this.player instanceof ServerPlayer sp && (sp.hasDisconnected() || sp.isRemoved() || sp.level() != this.level)) {
                return true;
            }
            return !isSameCraftingContainer(this.player.containerMenu, this.result);
        }

        @Override
        public void run() {
            if (isStale()) {
                return;
            }
            FastBenchUtil.slotChangedCraftingGrid(this.level, this.player, this.inv, this.result);
        }
    }

    /**
     * Queues an update for the grid that will execute after the next gridUpdateInterval tick window.
     * Multiple queue-ups will not stack, and only the latest one will be processed.
     */
    public static void queueSlotUpdate(Level level, Player player, CraftingInventoryExt inv, ResultContainer result) {
        if (level instanceof ServerLevel sl && player != null && inv != null && result != null) {
            synchronized (LOCK) {
                if (UPDATES.containsKey(inv)) {
                    return;
                }
                if (UPDATES.size() >= MAX_PENDING_UPDATES) {
                    pruneStaleLocked();
                }
                UPDATES.put(inv, new PendingUpdate(sl, player, inv, result));
                hasPending = true;
            }
        }
    }

    /**
     * Removes any pending deferred update for the given grid (e.g. after a synchronous resync or menu close).
     */
    static void cancelPending(@Nullable CraftingInventoryExt inv) {
        if (inv == null || !hasPending) {
            return;
        }
        synchronized (LOCK) {
            if (!UPDATES.isEmpty()) {
                UPDATES.remove(inv);
                hasPending = !UPDATES.isEmpty();
            }
        }
    }

    static boolean hasPending(@Nullable CraftingInventoryExt inv) {
        if (inv == null || !hasPending) {
            return false;
        }
        synchronized (LOCK) {
            return UPDATES.containsKey(inv);
        }
    }

    /**
     * Drops any queued updates belonging to the disconnected player immediately so player/level/menu
     * references are not retained until the next flush interval.
     */
    static void removePlayer(@Nullable UUID playerId) {
        if (playerId == null || !hasPending) {
            return;
        }
        synchronized (LOCK) {
            if (!UPDATES.isEmpty()) {
                UPDATES.values().removeIf(r -> r instanceof PendingUpdate pu && playerId.equals(pu.playerId));
                hasPending = !UPDATES.isEmpty();
            }
        }
    }

    private static void pruneStaleLocked() {
        UPDATES.values().removeIf(r -> r instanceof PendingUpdate pu && pu.isStale());
        hasPending = !UPDATES.isEmpty();
    }

    static int pendingCount() {
        synchronized (LOCK) {
            return UPDATES.size();
        }
    }

    /**
     * Ensures the player's currently active menu is still the exact crafting container that queued
     * this update (skipping stale updates after closing a table or switching to a non-crafting menu).
     */
    static boolean isSameCraftingContainer(AbstractContainerMenu activeMenu, ResultContainer expectedResult) {
        return activeMenu instanceof ICraftingContainer cc && cc.getResult() == expectedResult;
    }

    static void enqueueRaw(CraftingInventoryExt inv, Runnable task) {
        synchronized (LOCK) {
            UPDATES.putIfAbsent(inv, task);
            hasPending = !UPDATES.isEmpty();
        }
    }

    static void flushPending() {
        if (!hasPending) {
            return;
        }
        ArrayList<Runnable> pending;
        synchronized (LOCK) {
            if (UPDATES.isEmpty()) {
                hasPending = false;
                return;
            }
            pending = drainBuffer;
            drainBuffer = null;
            if (pending == null) {
                pending = new ArrayList<>(UPDATES.size());
            } else {
                pending.ensureCapacity(UPDATES.size());
            }
            pending.addAll(UPDATES.values());
            UPDATES.clear();
            hasPending = false;
        }

        try {
            for (int i = 0, n = pending.size(); i < n; i++) {
                Runnable task = pending.get(i);
                if (task == null) {
                    continue;
                }
                try {
                    task.run();
                } catch (Throwable t) {
                    LOGGER.error("Failed to run queued crafting grid update", t);
                }
            }
        } finally {
            pending.clear();
            synchronized (LOCK) {
                if (drainBuffer == null) {
                    drainBuffer = pending;
                }
            }
        }
    }

    @SubscribeEvent
    public static void serverTick(ServerTickEvent.Post e) {
        int interval = Math.max(1, FastBench.gridUpdateInterval);
        if (interval == 1 || ++serverTicks % interval == 0) {
            flushPending();
        }
    }

    @SubscribeEvent
    public static void onContainerClose(PlayerContainerEvent.Close e) {
        if (e.getContainer() instanceof AbstractCraftingMenu cm && cm.craftSlots instanceof CraftingInventoryExt ext) {
            cancelPending(ext);
        }
    }

    @SubscribeEvent
    public static void onPlayerLogout(PlayerEvent.PlayerLoggedOutEvent e) {
        if (e.getEntity() != null) {
            removePlayer(e.getEntity().getUUID());
        }
    }

    @SubscribeEvent
    public static void stop(ServerStoppedEvent e) {
        synchronized (LOCK) {
            UPDATES.clear();
            hasPending = false;
            if (drainBuffer != null) {
                drainBuffer.clear();
            }
            serverTicks = 0;
        }
        FastBenchUtil.clearRecipeCache();
    }
}
