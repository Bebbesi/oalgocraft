package com.oalgocraft.core.compat;

import com.oalgocraft.core.OalgoCraft;
import io.netty.util.concurrent.EventExecutor;
import java.lang.ref.Reference;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Predicate;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.network.EventLoopGroupHolder;
import net.minecraft.world.entity.Entity;
import net.neoforged.neoforge.common.NeoForge;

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
        /** A map keyed by level: remove the levels of the stopped server (or unloading level). */
        REMOVE_STOPPED_LEVELS,
        /** A map that holds nothing worth keeping once the server is gone. */
        CLEAR_MAP,
        /** A cached object (or {@link Reference}/{@link AtomicReference}) that the mod fills in again when needed. */
        SET_NULL,
        /** A cached level reference cleared only when it matches the unloading/stopped level predicate. */
        CLEAR_MATCHING_LEVEL,
        /** A map keyed by entity: prune entries whose entity belongs to the unloading level or is removed/dead. */
        PRUNE_STALE_ENTITIES,
        /** A thread local that is set on the network threads and never removed. */
        REMOVE_FROM_NETWORK_THREADS,
        /** Pufferfish's ChangeListener: set it to nothing, as the mod does when it has no config. */
        RESET_CHANGE_LISTENER,
        /** Distant Horizons' task queue: drop the tasks that load detail levels for drawing the closed world. */
        REMOVE_RENDER_TASKS
    }

    /** Where the path to the field starts. */
    enum Root {
        /** At a static field of the class. */
        STATIC,
        /** At a field of the object of this class that listens on NeoForge's event bus: a mod's main class. */
        EVENT_LISTENER
    }

    /** The field is a name, or a path: {@code instance.server} is the field server of the object in instance. */
    record Target(Root root, String className, String fieldName, Cleanup cleanup) {
        Target(String className, String fieldName, Cleanup cleanup) {
            this(Root.STATIC, className, fieldName, cleanup);
        }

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
            new Target("com.seibel.distanthorizons.core.util.threading.ThreadPoolUtil", "fileHandlerThreadPool.taskQueue",
                    Cleanup.REMOVE_RENDER_TASKS),
            new Target("net.puffish.skillsmod.SkillsMod", "instance.categories", Cleanup.RESET_CHANGE_LISTENER),
            new Target("net.conczin.immersive_optimization.TickScheduler", "INSTANCE.knownLevels", Cleanup.CLEAR_MAP),
            // Entities of Immersive Vehicles that follow each player of the stopped server.
            new Target("mcinterface261.WrapperWorld", "playerFollowers", Cleanup.CLEAR_MAP),
            new Target("com.hrznstudio.titanium.block_network.NetworkManager", "OALGO$CACHE", Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("earth.terrarium.adastra.compat264.OalgoSavedDataBridge", "CACHE", Cleanup.CLEAR_MAP),
            new Target("flaxbeard.immersivepetroleum.common.datastorage.reservoir.ReservoirRegionDataStorage",
                    "active_instance", Cleanup.SET_NULL),
            new Target("hunternif.mc.impl.atlas.AntiqueAtlas", "globalMarkersData.data", Cleanup.SET_NULL),
            new Target(Root.EVENT_LISTENER, "org.popcraft.chunky.ChunkyNeoForge", "chunky", Cleanup.SET_NULL),
            // Simple Voice Chat sets these again when its server starts.
            voiceChannel("updateStateChannel"), voiceChannel("requestSecretChannel"), voiceChannel("joinGroupChannel"),
            voiceChannel("createGroupChannel"), voiceChannel("leaveGroupChannel"),
            // Compact Machines replaces all of them when a server starts.
            new Target("dev.compactmods.machines.api.CompactMachines", "ROOM_REGISTRAR", Cleanup.SET_NULL),
            new Target("dev.compactmods.machines.api.CompactMachines", "ROOM_DATA_ACCESSOR", Cleanup.SET_NULL),
            new Target("dev.compactmods.machines.api.CompactMachines", "PLAYER_HISTORY_API", Cleanup.SET_NULL),
            new Target("dev.compactmods.machines.api.CompactMachines", "SPAWN_MANAGERS", Cleanup.SET_NULL),
            new Target("dev.compactmods.machines.api.CompactMachines", "ROOM_UPGRADE_DATA_ACCESSOR", Cleanup.SET_NULL),
            // Wave 7 (L-05..L-07, L-12, L-13, L-25, L-27): server/level/entity static retention leaks.
            new Target("ttv.migami.jeg.entity.ai.GunAttackGoal", "SHARED_ROUTE_CACHE", Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("ttv.migami.jeg.faction.patrol.PatrolEncounterManager", "ACTIVE_PATROLS",
                    Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("ttv.migami.jeg.faction.raid.FactionRaidManager", "ACTIVE_RAIDS", Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("com.bawnorton.neruina.handler.PersitanceHandler", "level", Cleanup.SET_NULL),
            new Target("me.desht.pneumaticcraft.common.variables.GlobalVariableManager", "overworld", Cleanup.SET_NULL),
            new Target("dev.simulated_team.simulated.util.SimDebugThing", "level", Cleanup.SET_NULL),
            new Target("com.jesz.createdieselgenerators.events.GameEvents", "toExplode", Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("io.redspace.ironsspellbooks.command.GenerateSiteData", "level", Cleanup.SET_NULL),
            new Target("com.nukateam.ntgl.common.handlers.EntityEvents", "PLAYER_MODIFIERS", Cleanup.CLEAR_MAP),
            new Target("com.nukateam.ntgl.common.util.trackers.EntityReloadTracker", "RELOAD_TRACKER_MAP",
                    Cleanup.CLEAR_MAP));

    /**
     * Targets safe to prune on every {@code LevelEvent.Unload} for a {@link ServerLevel} on both
     * singleplayer and dedicated servers so unloaded dimensions and dead/unloaded entities are
     * reclaimed without waiting for server shutdown.
     */
    static final List<Target> LEVEL_UNLOAD_TARGETS = List.of(
            new Target("ttv.migami.jeg.entity.ai.GunAttackGoal", "SHARED_ROUTE_CACHE", Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("ttv.migami.jeg.faction.patrol.PatrolEncounterManager", "ACTIVE_PATROLS",
                    Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("ttv.migami.jeg.faction.raid.FactionRaidManager", "ACTIVE_RAIDS", Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("com.jesz.createdieselgenerators.events.GameEvents", "toExplode", Cleanup.REMOVE_STOPPED_LEVELS),
            new Target("com.nukateam.ntgl.common.util.trackers.EntityReloadTracker", "RELOAD_TRACKER_MAP",
                    Cleanup.PRUNE_STALE_ENTITIES),
            new Target("com.bawnorton.neruina.handler.PersitanceHandler", "level", Cleanup.CLEAR_MATCHING_LEVEL),
            new Target("me.desht.pneumaticcraft.common.variables.GlobalVariableManager", "overworld",
                    Cleanup.CLEAR_MATCHING_LEVEL),
            new Target("dev.simulated_team.simulated.util.SimDebugThing", "level", Cleanup.CLEAR_MATCHING_LEVEL),
            new Target("io.redspace.ironsspellbooks.command.GenerateSiteData", "level", Cleanup.CLEAR_MATCHING_LEVEL));

    private StaleServerReferences() {
    }

    private static Target voiceChannel(String name) {
        return new Target("de.maxhenkel.voicechat.intercompatibility.CommonCompatibilityManager",
                "INSTANCE.netManager." + name + ".serverListener", Cleanup.SET_NULL);
    }

    public static void release(MinecraftServer stopped) {
        if (stopped == null || stopped.isDedicatedServer()) return; // The process ends with it.
        Predicate<Object> isStoppedLevel = key -> key instanceof ServerLevel level && level.getServer() == stopped;
        List<EventExecutor> networkThreads = new ArrayList<>();
        EventLoopGroupHolder.local().eventLoopGroup().forEach(networkThreads::add);
        EventLoopGroupHolder.local().serverEventLoopGroup().forEach(networkThreads::add);
        release(TARGETS, isStoppedLevel, key -> false, networkThreads);
    }

    /**
     * Prunes entries referencing an unloading {@link ServerLevel} (and dead/removed/unloading
     * entities in {@code EntityReloadTracker.RELOAD_TRACKER_MAP}) on both dedicated servers and
     * singleplayer worlds.
     */
    public static void releaseUnloadingLevel(ServerLevel unloading) {
        if (unloading == null) return;
        Predicate<Object> isUnloadingLevel = key -> key == unloading;
        Predicate<Object> isStaleEntity = key -> key == null
                || (key instanceof Entity entity
                        && (entity.level() == unloading || entity.isRemoved() || !entity.isAlive()));
        release(LEVEL_UNLOAD_TARGETS, isUnloadingLevel, isStaleEntity, List.of());
    }

    static void release(List<Target> targets, Predicate<Object> isStoppedLevel, Iterable<EventExecutor> networkThreads) {
        release(targets, isStoppedLevel, key -> false, networkThreads);
    }

    static void release(
            List<Target> targets,
            Predicate<Object> isStoppedLevel,
            Predicate<Object> isStaleEntity,
            Iterable<EventExecutor> networkThreads) {
        for (Target target : targets) {
            try {
                release(target, isStoppedLevel, isStaleEntity, networkThreads);
            } catch (ClassNotFoundException e) {
                OalgoCraft.LOG.debug("[oalgocraft] {} is not installed, nothing to release", target);
            } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
                OalgoCraft.LOG.warn("[oalgocraft] Could not release {}, the stopped server may stay in memory", target, e);
            }
        }
    }

    private static void release(
            Target target,
            Predicate<Object> isStoppedLevel,
            Predicate<Object> isStaleEntity,
            Iterable<EventExecutor> networkThreads)
            throws ReflectiveOperationException {
        Class<?> owner = Class.forName(target.className(), false, StaleServerReferences.class.getClassLoader());
        String[] path = target.fieldName().split("\\.");
        Field field = field(owner, path[0]);
        Object holder = null; // A static field belongs to no object.
        if (target.root() == Root.EVENT_LISTENER) {
            holder = listener(NeoForge.EVENT_BUS, owner);
            if (holder == null) return;
        }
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
            case SET_NULL -> clearReferenceOrNullField(field, holder);
            case CLEAR_MATCHING_LEVEL -> clearMatchingReferenceOrField(field, holder, isStoppedLevel);
            case PRUNE_STALE_ENTITIES -> {
                Object raw = field.get(holder);
                if (raw != null) {
                    ((Map<?, ?>) raw).keySet().removeIf(isStaleEntity);
                }
            }
            case REMOVE_RENDER_TASKS -> {
                Object raw = field.get(holder);
                if (raw != null) ((Collection<?>) raw).removeIf(StaleServerReferences::isRenderTask);
            }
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

    /**
     * Clears a direct field to {@code null}, or clears the referent in-place when the field holds a
     * {@link Reference} (e.g. {@code WeakReference}) or {@link AtomicReference} so bytecode patches
     * wrapping fields in weak/atomic references remain completely safe.
     */
    private static void clearReferenceOrNullField(Field field, Object holder) throws IllegalAccessException {
        Object raw = field.get(holder);
        if (raw instanceof Reference<?> ref) {
            ref.clear();
            return;
        }
        if (raw instanceof AtomicReference<?> atomicRef) {
            atomicRef.set(null);
            return;
        }
        if (Reference.class.isAssignableFrom(field.getType())
                || AtomicReference.class.isAssignableFrom(field.getType())) {
            return;
        }
        field.set(holder, null);
    }

    private static void clearMatchingReferenceOrField(Field field, Object holder, Predicate<Object> matcher)
            throws IllegalAccessException {
        Object raw = field.get(holder);
        if (raw instanceof Reference<?> ref) {
            if (matcher.test(ref.get())) {
                ref.clear();
            }
            return;
        }
        if (raw instanceof AtomicReference<?> atomicRef) {
            if (matcher.test(atomicRef.get())) {
                atomicRef.set(null);
            }
            return;
        }
        if (Reference.class.isAssignableFrom(field.getType())
                || AtomicReference.class.isAssignableFrom(field.getType())) {
            return;
        }
        if (matcher.test(raw)) {
            field.set(holder, null);
        }
    }

    /** Tasks that save data must stay: only what the renderer asked for is dropped. */
    private static boolean isRenderTask(Object task) {
        try {
            Object command = field(task.getClass(), "command").get(task);
            return command != null && command.getClass().getName().contains(".core.render.");
        } catch (ReflectiveOperationException | RuntimeException e) {
            return false;
        }
    }

    /** The object of this class that is registered on the bus, or null. */
    static Object listener(Object bus, Class<?> owner) throws ReflectiveOperationException {
        for (Object listener : ((Map<?, ?>) field(bus.getClass(), "listeners").get(bus)).keySet()) {
            if (listener.getClass() == owner) return listener;
        }
        return null;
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
