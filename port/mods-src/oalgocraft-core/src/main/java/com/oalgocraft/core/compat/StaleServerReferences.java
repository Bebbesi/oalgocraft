package com.oalgocraft.core.compat;

import com.oalgocraft.core.OalgoCraft;
import io.netty.util.concurrent.EventExecutor;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.Predicate;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.network.EventLoopGroupHolder;

/**
 * Releases the static references that other mods keep to a server after it has stopped.
 *
 * <p>In singleplayer the game outlives its server. One static field that still points to the old server, one of its
 * levels or one of its players keeps all of it in memory: every level, the recipes and the tags. Each mod listed here
 * did that on its own in a heap dump taken after leaving a world and entering it again.
 *
 * <p>A mod that is not installed is skipped. A field that no longer exists is logged and skipped, so a mod update can
 * bring a leak back but cannot break the game.
 */
public final class StaleServerReferences {
    /** How to let go of the old server without touching anything else in the field. */
    enum Cleanup {
        /** A map keyed by level: remove the levels of the stopped server. */
        REMOVE_STOPPED_LEVELS,
        /** A map that holds nothing worth keeping once the server is gone. */
        CLEAR_MAP,
        /** A cached object that the mod fills in again when it needs it. */
        SET_NULL,
        /** A thread local that is set on the network threads and never removed. */
        REMOVE_FROM_NETWORK_THREADS,
        /** Pufferfish's ChangeListener: set it to nothing, as the mod does when it has no config. */
        RESET_CHANGE_LISTENER
    }

    /** The field is static, or a path from a static field: {@code instance.server} is the field server of instance. */
    record Target(String className, String fieldName, Cleanup cleanup) {
        @Override
        public String toString() {
            return className + "." + fieldName;
        }
    }

    static final List<Target> TARGETS = List.of(
            new Target("com.github.alexthe666.alexsmobs.event.ServerEvents", "BEACHED_CACHALOT_WHALE_SPAWNER_MAP",
                    Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("com.github.alexthe666.alexsmobs.world.AMWorldData", "dataMap", Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("sereneseasons.season.SeasonHandler", "lastDayTimes", Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("sereneseasons.season.SeasonHandler", "updateTicks", Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("ttv.migami.jeg.entity.monster.phantom.TerrorRaidManager", "ACTIVE_RAIDS",
                    Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("ttv.migami.jeg.entity.monster.phantom.TerrorRaidManager", "RECENT_RAID_TRIGGERS",
                    Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("ttv.migami.jeg.entity.monster.phantom.TerrorRaidScheduler", "TASKS",
                    Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("ttv.migami.jeg.event.MainThreadLevelActionScheduler", "TASKS", Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("org.popcraft.chunky.command.brigadier.PermissionRequirement", "PARSE_CONTEXT_SOURCES",
                    Cleanup.CLEAR_MAP),
            new Target("de.markusbordihn.easymobfarm.loot.LootManager", "fakePlayer", Cleanup.SET_NULL),
            // Jade never calls the disconnect() that clears it, and compares entities by id only: an entity with the same id in
            // the next world keeps the old one in place.
            new Target("snownee.jade.impl.ObjectDataCenter", "lastObject", Cleanup.SET_NULL),
            new Target("com.moakiee.ae2lt.celestweave.PhaseFlightMovementGuard", "MOVEMENT_PACKET_PLAYER",
                    Cleanup.REMOVE_FROM_NETWORK_THREADS),
            new Target("com.klikli_dev.modonomicon.data.BookDataManager", "instance.server", Cleanup.SET_NULL),
            new Target("earth.terrarium.adastra.AdAstra", "registryAccessSupplier", Cleanup.SET_NULL),
            new Target("com.github.alexmodguy.alexscaves.OalgoOpt7Fast", "citadelCache", Cleanup.SET_NULL),
            new Target("com.copycatsplus.copycats.utility.LogicalSidedProvider", "server", Cleanup.SET_NULL),
            new Target("com.seibel.distanthorizons.core.api.internal.SharedApi$DelayedAccessors", "CHUNKY.boundChunkyApiObj",
                    Cleanup.SET_NULL),
            new Target("net.puffish.skillsmod.SkillsMod", "instance.categories", Cleanup.RESET_CHANGE_LISTENER),
            // Compact Machines replaces all of them when a server starts.
            new Target("dev.compactmods.machines.api.CompactMachines", "ROOM_REGISTRAR", Cleanup.SET_NULL),
            new Target("dev.compactmods.machines.api.CompactMachines", "ROOM_DATA_ACCESSOR", Cleanup.SET_NULL),
            new Target("dev.compactmods.machines.api.CompactMachines", "PLAYER_HISTORY_API", Cleanup.SET_NULL),
            new Target("dev.compactmods.machines.api.CompactMachines", "SPAWN_MANAGERS", Cleanup.SET_NULL),
            new Target("dev.compactmods.machines.api.CompactMachines", "ROOM_UPGRADE_DATA_ACCESSOR", Cleanup.SET_NULL));

    private StaleServerReferences() {
    }

    public static void release(MinecraftServer stopped) {
        if (stopped == null || stopped.isDedicatedServer()) return; // The process ends with it.
        Predicate<Object> isStoppedLevel = key -> key instanceof ServerLevel level && level.getServer() == stopped;
        List<EventExecutor> networkThreads = new ArrayList<>();
        EventLoopGroupHolder.local().eventLoopGroup().forEach(networkThreads::add);
        EventLoopGroupHolder.local().serverEventLoopGroup().forEach(networkThreads::add);
        release(TARGETS, isStoppedLevel, networkThreads);
    }

    static void release(List<Target> targets, Predicate<Object> isStoppedLevel, Iterable<EventExecutor> networkThreads) {
        for (Target target : targets) {
            try {
                release(target, isStoppedLevel, networkThreads);
            } catch (ClassNotFoundException e) {
                OalgoCraft.LOG.debug("[oalgocraft] {} is not installed, nothing to release", target);
            } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
                OalgoCraft.LOG.warn("[oalgocraft] Could not release {}, the stopped server may stay in memory", target, e);
            }
        }
    }

    private static void release(Target target, Predicate<Object> isStoppedLevel, Iterable<EventExecutor> networkThreads)
            throws ReflectiveOperationException {
        Class<?> owner = Class.forName(target.className(), false, StaleServerReferences.class.getClassLoader());
        String[] path = target.fieldName().split("\\.");
        Field field = field(owner, path[0]);
        Object holder = null; // The field of a static field is read from its object, a static field from nothing.
        for (int i = 1; i < path.length; i++) {
            holder = field.get(holder);
            if (holder == null) return;
            field = field(holder.getClass(), path[i]);
        }
        switch (target.cleanup()) {
            case REMOVE_STOPPED_LEVELS -> {
                Object raw = field.get(holder);
                if (raw != null) {
                    ((Map<?, ?>) raw).keySet().removeIf(isStoppedLevel);
                }
            }
            case CLEAR_MAP -> {
                Object raw = field.get(holder);
                if (raw != null) {
                    ((Map<?, ?>) raw).clear();
                }
            }
            case SET_NULL -> field.set(holder, null);
            case RESET_CHANGE_LISTENER -> {
                Object listener = field.get(holder);
                if (listener != null) {
                    listener.getClass().getMethod("set", Object.class, Runnable.class)
                            .invoke(listener, Optional.empty(), (Runnable) () -> { });
                }
            }
            case REMOVE_FROM_NETWORK_THREADS -> {
                // Only the thread itself can remove its value.
                Object raw = field.get(holder);
                if (raw != null) {
                    ThreadLocal<?> value = (ThreadLocal<?>) raw;
                    for (EventExecutor thread : networkThreads) {
                        if (thread != null && !thread.isShuttingDown()) {
                            thread.execute(value::remove);
                        }
                    }
                }
            }
        }
    }

    private static Field field(Class<?> owner, String name) throws NoSuchFieldException {
        for (Class<?> type = owner; type != null; type = type.getSuperclass()) {
            for (Field field : type.getDeclaredFields()) {
                if (field.getName().equals(name)) {
                    field.setAccessible(true);
                    return field;
                }
            }
        }
        throw new NoSuchFieldException(owner.getName() + "." + name);
    }
}
