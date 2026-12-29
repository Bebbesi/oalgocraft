package dev.shadowsoffire.fastbench.util;

import java.util.ArrayList;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;

import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;

import dev.shadowsoffire.fastbench.FastBench;
import dev.shadowsoffire.fastbench.api.ICraftingContainer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.level.Level;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;

@EventBusSubscriber(modid = FastBench.MODID)
public class SlotUpdateManager {

    private static final Logger LOGGER = LogManager.getLogger(FastBench.MODID);

    /**
     * Map of scheduled updates. Updates are only executed on the server, as the client need not process recipe matches.
     */
    private static final Map<CraftingInventoryExt, Runnable> UPDATES = new IdentityHashMap<>();

    /**
     * Queues an update for the grid that will execute after the next gridUpdateInterval tick window.
     * Multiple queue-ups will not stack, and only the latest one will be processed.
     */
    public static void queueSlotUpdate(Level level, Player player, CraftingInventoryExt inv, ResultContainer result) {
        if (level instanceof ServerLevel sl) {
            if (UPDATES.containsKey(inv)) {
                return;
            }
            Runnable task = () -> {
                if (player instanceof ServerPlayer sp && (sp.hasDisconnected() || sp.isRemoved() || sp.level() != sl)) {
                    return;
                }
                if (!isSameCraftingContainer(player.containerMenu, result)) {
                    return;
                }
                FastBenchUtil.slotChangedCraftingGrid(sl, player, inv, result);
            };
            UPDATES.put(inv, task);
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
        UPDATES.putIfAbsent(inv, task);
    }

    static void flushPending() {
        if (UPDATES.isEmpty()) {
            return;
        }
        List<Runnable> pending = new ArrayList<>(UPDATES.values());
        UPDATES.clear();
        for (Runnable task : pending) {
            try {
                task.run();
            } catch (Throwable t) {
                LOGGER.error("Failed to run queued crafting grid update", t);
            }
        }
    }

    private static long serverTicks = 0;

    @SubscribeEvent
    public static void serverTick(ServerTickEvent.Post e) {
        int interval = Math.max(1, FastBench.gridUpdateInterval);
        if (++serverTicks % interval == 0) {
            flushPending();
        }
    }

    @SubscribeEvent
    public static void stop(ServerStoppedEvent e) {
        UPDATES.clear();
        serverTicks = 0;
    }
}
