package com.oalgocraft.core.compat;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.core.compat.StaleServerReferences.Cleanup;
import com.oalgocraft.core.compat.StaleServerReferences.Target;
import io.netty.util.concurrent.DefaultEventExecutorGroup;
import io.netty.util.concurrent.EventExecutor;
import java.lang.ref.WeakReference;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicReference;
import net.neoforged.bus.api.BusBuilder;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

final class StaleServerReferencesTest {
    /** Stands in for the classes of other mods: private static fields that outlive the server. */
    static final class LeakyMod {
        private static final Map<Object, String> BY_LEVEL = new HashMap<>();
        private static final Map<Object, String> CONCURRENT_BY_LEVEL = new ConcurrentHashMap<>();
        private static final Map<Object, String> SOURCES = new HashMap<>();
        private static final Map<Object, String> RELOAD_ENTITIES = new HashMap<>();
        private static final ThreadLocal<String> PACKET_PLAYER = new ThreadLocal<>();
        private static Object fakePlayer;
        private static Object directLevel;
        private static WeakReference<Object> weakLevel;
        private static final WeakReference<Object> FINAL_WEAK_LEVEL = new WeakReference<>(new Object());
        private static final AtomicReference<Object> ATOMIC_LEVEL = new AtomicReference<>();
        private static Map<Object, String> nullMap;
        private static ThreadLocal<String> nullThreadLocal;
        private static final Manager INSTANCE = new Manager();
        private static Manager noInstance;
    }

    static class ManagerBase {
        private Object server = "old server";
    }

    static final class Manager extends ManagerBase {
        private final Listener categories = new Listener();
    }

    /** The shape of Pufferfish's ChangeListener. */
    public static final class Listener {
        private Object value = Optional.of("old");
        private boolean undone;
        private Runnable undo = () -> undone = true;

        public void set(Object value, Runnable undo) {
            this.undo.run();
            this.value = value;
            this.undo = undo;
        }
    }

    private static final Object STOPPED = "stopped level";
    private static final Object RUNNING = "level of another server";

    @BeforeEach
    void fill() {
        for (Map<Object, String> map : List.of(LeakyMod.BY_LEVEL, LeakyMod.CONCURRENT_BY_LEVEL, LeakyMod.SOURCES)) {
            map.clear();
            map.put(STOPPED, "old");
            map.put(RUNNING, "kept");
        }
        LeakyMod.fakePlayer = new Object();
        LeakyMod.directLevel = STOPPED;
        LeakyMod.weakLevel = new WeakReference<>(STOPPED);
        LeakyMod.ATOMIC_LEVEL.set(STOPPED);
        LeakyMod.RELOAD_ENTITIES.clear();
    }

    private static Target target(String field, Cleanup cleanup) {
        return new Target(LeakyMod.class.getName(), field, cleanup);
    }

    private static void release(Iterable<EventExecutor> threads, Target... targets) {
        StaleServerReferences.release(List.of(targets), STOPPED::equals, threads);
    }

    @Test
    void removesOnlyTheLevelsOfTheStoppedServer() {
        release(List.of(), target("BY_LEVEL", Cleanup.REMOVE_STOPPED_LEVELS),
                target("CONCURRENT_BY_LEVEL", Cleanup.REMOVE_STOPPED_LEVELS));
        assertEquals(Set.of(RUNNING), LeakyMod.BY_LEVEL.keySet());
        assertEquals(Set.of(RUNNING), LeakyMod.CONCURRENT_BY_LEVEL.keySet());
    }

    @Test
    void clearsMapsAndCachedObjects() {
        release(List.of(), target("SOURCES", Cleanup.CLEAR_MAP), target("fakePlayer", Cleanup.SET_NULL));
        assertTrue(LeakyMod.SOURCES.isEmpty());
        assertNull(LeakyMod.fakePlayer);
    }

    @Test
    void followsAPathIntoAnObject() {
        LeakyMod.INSTANCE.categories.set("old", () -> LeakyMod.INSTANCE.categories.undone = true);
        release(List.of(), target("INSTANCE.server", Cleanup.SET_NULL), target("noInstance.server", Cleanup.SET_NULL),
                target("INSTANCE.categories", Cleanup.RESET_CHANGE_LISTENER));
        assertNull(((ManagerBase) LeakyMod.INSTANCE).server);
        assertTrue(LeakyMod.INSTANCE.categories.undone);
        assertEquals(Optional.empty(), LeakyMod.INSTANCE.categories.value);
    }

    public static final class ModMainClass {
        private Object chunky = "old server";

        @SubscribeEvent
        public void onServerStopped(ServerStoppedEvent event) { }
    }

    @Test
    void findsTheMainClassOfAModOnTheEventBus() throws Exception {
        IEventBus bus = BusBuilder.builder().build();
        ModMainClass mod = new ModMainClass();
        assertNull(StaleServerReferences.listener(bus, ModMainClass.class));
        bus.register(mod);
        assertSame(mod, StaleServerReferences.listener(bus, ModMainClass.class));
    }

    @Test
    void removesThreadLocalsOnTheThreadsThatHoldThem() throws Exception {
        DefaultEventExecutorGroup threads = new DefaultEventExecutorGroup(2);
        try {
            for (EventExecutor thread : threads) thread.submit(() -> LeakyMod.PACKET_PLAYER.set("old player")).sync();
            release(threads, target("PACKET_PLAYER", Cleanup.REMOVE_FROM_NETWORK_THREADS));
            for (EventExecutor thread : threads) assertNull(thread.submit(LeakyMod.PACKET_PLAYER::get).sync().getNow());
        } finally {
            threads.shutdownGracefully();
        }
    }

    @Test
    void goesOnWhenAModIsMissingOrHasChanged() {
        release(List.of(), new Target("not.installed.Mod", "FIELD", Cleanup.CLEAR_MAP),
                target("renamedField", Cleanup.CLEAR_MAP),
                target("fakePlayer", Cleanup.CLEAR_MAP),
                target("BY_LEVEL", Cleanup.REMOVE_STOPPED_LEVELS));
        assertEquals(Set.of(RUNNING), LeakyMod.BY_LEVEL.keySet());
    }

    @Test
    void skipsNullStaticFieldsAndShuttingDownNetworkExecutorsCleanly() throws Exception {
        DefaultEventExecutorGroup threads = new DefaultEventExecutorGroup(1);
        threads.shutdownGracefully().sync();
        release(threads,
                target("nullMap", Cleanup.REMOVE_STOPPED_LEVELS),
                target("nullMap", Cleanup.CLEAR_MAP),
                target("nullThreadLocal", Cleanup.REMOVE_FROM_NETWORK_THREADS),
                target("PACKET_PLAYER", Cleanup.REMOVE_FROM_NETWORK_THREADS),
                target("BY_LEVEL", Cleanup.REMOVE_STOPPED_LEVELS));
        assertEquals(Set.of(RUNNING), LeakyMod.BY_LEVEL.keySet());
    }

    @Test
    void handlesWeakAndAtomicReferencesSafelyOnSetNullAndMatchingLevel() {
        Object strongTarget = new Object();
        WeakReference<Object> weakRef = new WeakReference<>(strongTarget);
        LeakyMod.weakLevel = weakRef;
        LeakyMod.ATOMIC_LEVEL.set(strongTarget);

        release(List.of(),
                target("weakLevel", Cleanup.SET_NULL),
                target("FINAL_WEAK_LEVEL", Cleanup.SET_NULL),
                target("ATOMIC_LEVEL", Cleanup.SET_NULL));

        assertSame(weakRef, LeakyMod.weakLevel, "WeakReference wrapper must stay intact to avoid NPE/final failure");
        assertNull(LeakyMod.weakLevel.get(), "WeakReference referent must be cleared");
        assertNull(LeakyMod.FINAL_WEAK_LEVEL.get(), "final WeakReference referent must be cleared");
        assertNull(LeakyMod.ATOMIC_LEVEL.get(), "AtomicReference referent must be cleared");

        // CLEAR_MATCHING_LEVEL clears only when referent matches the unloading level predicate.
        LeakyMod.directLevel = RUNNING;
        LeakyMod.weakLevel = new WeakReference<>(RUNNING);
        LeakyMod.ATOMIC_LEVEL.set(STOPPED);
        StaleServerReferences.release(
                List.of(
                        target("directLevel", Cleanup.CLEAR_MATCHING_LEVEL),
                        target("weakLevel", Cleanup.CLEAR_MATCHING_LEVEL),
                        target("ATOMIC_LEVEL", Cleanup.CLEAR_MATCHING_LEVEL)),
                STOPPED::equals,
                key -> false,
                List.of());
        assertSame(RUNNING, LeakyMod.directLevel);
        assertSame(RUNNING, LeakyMod.weakLevel.get());
        assertNull(LeakyMod.ATOMIC_LEVEL.get());

        LeakyMod.directLevel = STOPPED;
        LeakyMod.weakLevel = new WeakReference<>(STOPPED);
        StaleServerReferences.release(
                List.of(
                        target("directLevel", Cleanup.CLEAR_MATCHING_LEVEL),
                        target("weakLevel", Cleanup.CLEAR_MATCHING_LEVEL)),
                STOPPED::equals,
                key -> false,
                List.of());
        assertNull(LeakyMod.directLevel);
        assertNotNull(LeakyMod.weakLevel);
        assertNull(LeakyMod.weakLevel.get());
    }

    @Test
    void prunesStaleAndUnloadingEntitiesOnLevelUnload() {
        Object liveInOtherDim = "live-other";
        Object unloadingEntity = "unloading-dim";
        Object deadEntity = "dead-entity";
        LeakyMod.RELOAD_ENTITIES.put(liveInOtherDim, "keep");
        LeakyMod.RELOAD_ENTITIES.put(unloadingEntity, "drop");
        LeakyMod.RELOAD_ENTITIES.put(deadEntity, "drop");
        LeakyMod.RELOAD_ENTITIES.put(null, "drop-null");

        StaleServerReferences.release(
                List.of(target("RELOAD_ENTITIES", Cleanup.PRUNE_STALE_ENTITIES)),
                STOPPED::equals,
                key -> key == null || key == unloadingEntity || key == deadEntity,
                List.of());

        assertEquals(Set.of(liveInOtherDim), LeakyMod.RELOAD_ENTITIES.keySet());
    }

    @Test
    void registersAllWave7ServerAndLevelUnloadLeakTargets() {
        List<Target> expectedServerTargets = List.of(
                new Target("ttv.migami.jeg.entity.ai.GunAttackGoal", "SHARED_ROUTE_CACHE",
                        Cleanup.REMOVE_STOPPED_LEVELS),
                new Target("ttv.migami.jeg.faction.patrol.PatrolEncounterManager", "ACTIVE_PATROLS",
                        Cleanup.REMOVE_STOPPED_LEVELS),
                new Target("ttv.migami.jeg.faction.raid.FactionRaidManager", "ACTIVE_RAIDS",
                        Cleanup.REMOVE_STOPPED_LEVELS),
                new Target("com.bawnorton.neruina.handler.PersitanceHandler", "level", Cleanup.SET_NULL),
                new Target("me.desht.pneumaticcraft.common.variables.GlobalVariableManager", "overworld",
                        Cleanup.SET_NULL),
                new Target("dev.simulated_team.simulated.util.SimDebugThing", "level", Cleanup.SET_NULL),
                new Target("com.jesz.createdieselgenerators.events.GameEvents", "toExplode",
                        Cleanup.REMOVE_STOPPED_LEVELS),
                new Target("io.redspace.ironsspellbooks.command.GenerateSiteData", "level", Cleanup.SET_NULL),
                new Target("com.nukateam.ntgl.common.handlers.EntityEvents", "PLAYER_MODIFIERS", Cleanup.CLEAR_MAP),
                new Target("com.nukateam.ntgl.common.util.trackers.EntityReloadTracker", "RELOAD_TRACKER_MAP",
                        Cleanup.CLEAR_MAP));
        for (Target expected : expectedServerTargets) {
            assertTrue(StaleServerReferences.TARGETS.contains(expected),
                    () -> "Missing server-stop target: " + expected);
        }

        List<Target> expectedUnloadTargets = List.of(
                new Target("ttv.migami.jeg.entity.ai.GunAttackGoal", "SHARED_ROUTE_CACHE",
                        Cleanup.REMOVE_STOPPED_LEVELS),
                new Target("ttv.migami.jeg.faction.patrol.PatrolEncounterManager", "ACTIVE_PATROLS",
                        Cleanup.REMOVE_STOPPED_LEVELS),
                new Target("ttv.migami.jeg.faction.raid.FactionRaidManager", "ACTIVE_RAIDS",
                        Cleanup.REMOVE_STOPPED_LEVELS),
                new Target("com.jesz.createdieselgenerators.events.GameEvents", "toExplode",
                        Cleanup.REMOVE_STOPPED_LEVELS),
                new Target("com.nukateam.ntgl.common.util.trackers.EntityReloadTracker", "RELOAD_TRACKER_MAP",
                        Cleanup.PRUNE_STALE_ENTITIES));
        for (Target expected : expectedUnloadTargets) {
            assertTrue(StaleServerReferences.LEVEL_UNLOAD_TARGETS.contains(expected),
                    () -> "Missing level-unload target: " + expected);
        }
    }
}
