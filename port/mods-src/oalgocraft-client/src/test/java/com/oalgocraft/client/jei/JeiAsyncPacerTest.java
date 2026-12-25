package com.oalgocraft.client.jei;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Consumer;
import org.junit.jupiter.api.Test;

class JeiAsyncPacerTest {

    @Test
    void detectsAsyncJeiThreadByExactName() {
        Thread matching = new Thread(() -> {}, JeiAsyncPacer.ASYNC_THREAD_NAME);
        Thread other = new Thread(() -> {}, "Render thread");

        assertTrue(JeiAsyncPacer.isAsyncJeiThread(matching));
        assertFalse(JeiAsyncPacer.isAsyncJeiThread(other));
        assertFalse(JeiAsyncPacer.isAsyncJeiThread(null));
    }

    @Test
    void lowersPriorityOnlyOnAsyncJeiThread() throws InterruptedException {
        AtomicInteger observedPriority = new AtomicInteger(-1);
        Thread worker = new Thread(() -> {
            JeiAsyncPacer.lowerCurrentThreadPriorityIfAsync();
            observedPriority.set(Thread.currentThread().getPriority());
        }, JeiAsyncPacer.ASYNC_THREAD_NAME);
        worker.setPriority(Thread.NORM_PRIORITY);
        worker.start();
        worker.join(2000L);
        assertEquals(Thread.MIN_PRIORITY, observedPriority.get());

        int before = Thread.currentThread().getPriority();
        JeiAsyncPacer.lowerCurrentThreadPriorityIfAsync();
        assertEquals(before, Thread.currentThread().getPriority());
    }

    @Test
    void shouldPaceOnlyOnLowCoreAsyncThread() {
        assertTrue(JeiAsyncPacer.shouldPace(4, 8, true));
        assertTrue(JeiAsyncPacer.shouldPace(8, 8, true));
        assertFalse(JeiAsyncPacer.shouldPace(16, 8, true));
        assertFalse(JeiAsyncPacer.shouldPace(4, 8, false));
        assertFalse(JeiAsyncPacer.shouldPace(4, 0, true));
    }

    @Test
    void wrapPluginConsumerIsNoOpOnMainThread() {
        Consumer<Object> original = o -> {};
        assertSame(original, JeiAsyncPacer.wrapPluginConsumer("Registering recipes", original));
    }

    @Test
    void wrapPluginConsumerGuardsDisconnectOnAsyncThreadEvenWithoutPacing() throws InterruptedException {
        AtomicInteger calls = new AtomicInteger();
        String prevPaceCores = System.getProperty("oalgocraft.jei.paceCores");
        try {
            // Simulate high-core PC (> threshold) where pacing is disabled: disconnect guard must still apply.
            System.setProperty("oalgocraft.jei.paceCores", "0");
            JeiAsyncPacer.setWorldActiveSupplierForTest(() -> false);
            Thread t1 = new Thread(() -> {
                @SuppressWarnings("unchecked")
                Consumer<Object> wrapped = JeiAsyncPacer.wrapPluginConsumer("Registering recipes", o -> calls.incrementAndGet());
                wrapped.accept("plugin");
            }, JeiAsyncPacer.ASYNC_THREAD_NAME);
            t1.start();
            t1.join(2000L);
            assertEquals(0, calls.get());

            JeiAsyncPacer.setWorldActiveSupplierForTest(() -> true);
            Thread t2 = new Thread(() -> {
                @SuppressWarnings("unchecked")
                Consumer<Object> wrapped = JeiAsyncPacer.wrapPluginConsumer("Registering recipes", o -> calls.incrementAndGet());
                wrapped.accept("plugin");
            }, JeiAsyncPacer.ASYNC_THREAD_NAME);
            t2.start();
            t2.join(2000L);
            assertEquals(1, calls.get());
        } finally {
            JeiAsyncPacer.setWorldActiveSupplierForTest(null);
            if (prevPaceCores == null) {
                System.clearProperty("oalgocraft.jei.paceCores");
            } else {
                System.setProperty("oalgocraft.jei.paceCores", prevPaceCores);
            }
        }
    }
}
