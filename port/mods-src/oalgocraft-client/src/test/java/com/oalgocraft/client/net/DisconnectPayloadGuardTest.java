package com.oalgocraft.client.net;

import static org.junit.jupiter.api.Assertions.*;

import java.util.Queue;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Supplier;
import org.junit.jupiter.api.Test;

final class DisconnectPayloadGuardTest {

    @Test
    void predicateSkipsOnlyClosedPlayListener() {
        assertFalse(DisconnectPayloadGuard.shouldSkipPlayTask(false, false));
        assertFalse(DisconnectPayloadGuard.shouldSkipPlayTask(false, true));
        assertFalse(DisconnectPayloadGuard.shouldSkipPlayTask(true, true));
        assertTrue(DisconnectPayloadGuard.shouldSkipPlayTask(true, false));
    }

    @Test
    void nullListenerNeverSkipped() {
        assertFalse(DisconnectPayloadGuard.isStalePlayListener(null));
    }

    @Test
    void runnableWrapperRespectsListenerStateAtExecutionTime() {
        AtomicBoolean stale = new AtomicBoolean(false);
        AtomicInteger runs = new AtomicInteger();

        Runnable wrapped = DisconnectPayloadGuard.wrapRunnable(stale::get, runs::incrementAndGet);
        assertNotNull(wrapped);

        wrapped.run();
        assertEquals(1, runs.get());

        stale.set(true);
        wrapped.run();
        assertEquals(1, runs.get());
    }

    @Test
    void runnableWrapperPreservesNullAndPropagatesRealErrors() {
        assertNull(DisconnectPayloadGuard.wrapRunnable(() -> false, null));

        Runnable wrapped = DisconnectPayloadGuard.wrapRunnable(
                () -> false,
                () -> {
                    throw new IllegalStateException("real gameplay bug");
                });
        IllegalStateException ex = assertThrows(IllegalStateException.class, wrapped::run);
        assertEquals("real gameplay bug", ex.getMessage());
    }

    @Test
    void supplierWrapperRespectsListenerStateAndPropagatesRealErrors() {
        AtomicBoolean stale = new AtomicBoolean(false);
        AtomicInteger runs = new AtomicInteger();

        Supplier<String> wrapped = DisconnectPayloadGuard.wrapSupplier(
                stale::get,
                () -> {
                    runs.incrementAndGet();
                    return "ok";
                });
        assertEquals("ok", wrapped.get());
        assertEquals(1, runs.get());

        stale.set(true);
        assertNull(wrapped.get());
        assertEquals(1, runs.get());

        assertNull(DisconnectPayloadGuard.wrapSupplier(() -> false, null));

        Supplier<String> failing = DisconnectPayloadGuard.wrapSupplier(
                () -> false,
                () -> {
                    throw new IllegalArgumentException("active failure");
                });
        assertThrows(IllegalArgumentException.class, failing::get);
    }

    @Test
    void drainQueueEmptiesQueueAndCountsDroppedItems() {
        assertEquals(0, DisconnectPayloadGuard.drainQueue(null));
        assertEquals(0, DisconnectPayloadGuard.clearQueuedPackets(null));

        Queue<String> queue = new ConcurrentLinkedQueue<>();
        assertEquals(0, DisconnectPayloadGuard.drainQueue(queue));

        queue.add("a");
        queue.add("b");
        queue.add("c");
        assertEquals(3, DisconnectPayloadGuard.drainQueue(queue));
        assertTrue(queue.isEmpty());
    }
}
