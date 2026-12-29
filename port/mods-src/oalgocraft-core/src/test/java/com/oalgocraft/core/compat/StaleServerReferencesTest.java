package com.oalgocraft.core.compat;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.core.compat.StaleServerReferences.Cleanup;
import com.oalgocraft.core.compat.StaleServerReferences.Target;
import io.netty.util.concurrent.DefaultEventExecutorGroup;
import io.netty.util.concurrent.EventExecutor;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

final class StaleServerReferencesTest {
    /** Stands in for the classes of other mods: private static fields that outlive the server. */
    static final class LeakyMod {
        private static final Map<Object, String> BY_LEVEL = new HashMap<>();
        private static final Map<Object, String> CONCURRENT_BY_LEVEL = new ConcurrentHashMap<>();
        private static final Map<Object, String> SOURCES = new HashMap<>();
        private static final ThreadLocal<String> PACKET_PLAYER = new ThreadLocal<>();
        private static Object fakePlayer;
        private static Map<Object, String> nullMap;
        private static ThreadLocal<String> nullThreadLocal;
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
}
