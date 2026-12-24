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
}
