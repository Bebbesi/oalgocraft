package com.oalgocraft.client.jei;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Consumer;
import org.junit.jupiter.api.Test;

class JeiAsyncPacerTest {

    public static final class FakeAsyncStart {
        public static volatile boolean CANCELLED = false;
        public static volatile boolean ABORTED = false;
        public static final AtomicInteger CANCEL_CALLS = new AtomicInteger();

        public static void cancel() {
            CANCELLED = true;
            CANCEL_CALLS.incrementAndGet();
        }

        public static boolean isAborted() {
            return ABORTED;
        }

        static void reset() {
            CANCELLED = false;
            ABORTED = false;
            CANCEL_CALLS.set(0);
        }
    }

    public static final class FakeFieldOnlyAsyncStart {
        public static volatile boolean CANCELLED = false;
    }

    @Test
    void detectsAsyncJeiThreadByExactName() {
        Thread matching = new Thread(() -> {}, JeiAsyncPacer.ASYNC_THREAD_NAME);
        Thread other = new Thread(() -> {}, "Render thread");

        assertTrue(JeiAsyncPacer.isAsyncJeiThread(matching));
        assertFalse(JeiAsyncPacer.isAsyncJeiThread(other));
        assertFalse(JeiAsyncPacer.isAsyncJeiThread(null));
    }

    @Test
    void targetAsyncPriorityMatchesCoreThreshold() {
        assertEquals(4, JeiAsyncPacer.configuredPaceCores());
        assertEquals(Thread.MIN_PRIORITY, JeiAsyncPacer.targetAsyncPriority(4, 4));
        assertEquals(Thread.NORM_PRIORITY - 1, JeiAsyncPacer.targetAsyncPriority(8, 4));
        assertEquals(Thread.NORM_PRIORITY - 1, JeiAsyncPacer.targetAsyncPriority(16, 4));
        assertEquals(Thread.NORM_PRIORITY - 1, JeiAsyncPacer.targetAsyncPriority(4, 0));
    }

    @Test
    void lowersPriorityOnlyOnAsyncJeiThread() throws InterruptedException {
        String prevPaceCores = System.getProperty("oalgocraft.jei.paceCores");
        try {
            // Low-core threshold: drops to Thread.MIN_PRIORITY (1) on JEI-AsyncStart.
            System.setProperty("oalgocraft.jei.paceCores", String.valueOf(Runtime.getRuntime().availableProcessors()));
            AtomicInteger lowCorePriority = new AtomicInteger(-1);
            Thread lowCoreWorker = new Thread(() -> {
                JeiAsyncPacer.lowerCurrentThreadPriorityIfAsync();
                lowCorePriority.set(Thread.currentThread().getPriority());
            }, JeiAsyncPacer.ASYNC_THREAD_NAME);
            lowCoreWorker.setPriority(Thread.NORM_PRIORITY);
            lowCoreWorker.start();
            lowCoreWorker.join(2000L);
            assertEquals(Thread.MIN_PRIORITY, lowCorePriority.get());

            // High-core PC (> threshold): keeps Thread.NORM_PRIORITY - 1 (4), never MIN_PRIORITY.
            System.setProperty("oalgocraft.jei.paceCores", "0");
            AtomicInteger highCorePriority = new AtomicInteger(-1);
            Thread highCoreWorker = new Thread(() -> {
                JeiAsyncPacer.lowerCurrentThreadPriorityIfAsync();
                highCorePriority.set(Thread.currentThread().getPriority());
            }, JeiAsyncPacer.ASYNC_THREAD_NAME);
            highCoreWorker.setPriority(Thread.NORM_PRIORITY);
            highCoreWorker.start();
            highCoreWorker.join(2000L);
            assertEquals(Thread.NORM_PRIORITY - 1, highCorePriority.get());

            int before = Thread.currentThread().getPriority();
            JeiAsyncPacer.lowerCurrentThreadPriorityIfAsync();
            assertEquals(before, Thread.currentThread().getPriority());
        } finally {
            if (prevPaceCores == null) {
                System.clearProperty("oalgocraft.jei.paceCores");
            } else {
                System.setProperty("oalgocraft.jei.paceCores", prevPaceCores);
            }
        }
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

    @Test
    void cancelAsyncStartAbortsPluginCallbacksAndPhasePacingWhileWorldStillActive() throws InterruptedException {
        AtomicInteger calls = new AtomicInteger();
        AtomicInteger cancelInvocations = new AtomicInteger();
        AtomicBoolean cancelled = new AtomicBoolean(false);
        String prevPaceCores = System.getProperty("oalgocraft.jei.paceCores");
        String prevPaceMs = System.getProperty("oalgocraft.jei.paceMs");
        try {
            // Simulate disconnect HEAD: mc.level/player/connection are STILL active.
            System.setProperty("oalgocraft.jei.paceCores", "0");
            System.setProperty("oalgocraft.jei.paceMs", "5000");
            JeiAsyncPacer.setWorldActiveSupplierForTest(() -> true);
            JeiAsyncPacer.setCancelHookForTest(() -> {
                cancelInvocations.incrementAndGet();
                cancelled.set(true);
            });
            JeiAsyncPacer.setExternalAbortedSupplierForTest(cancelled::get);

            // Before cancel: plugin runs normally.
            Thread t1 = new Thread(() -> {
                @SuppressWarnings("unchecked")
                Consumer<Object> wrapped = JeiAsyncPacer.wrapPluginConsumer("Registering recipes", o -> calls.incrementAndGet());
                wrapped.accept("plugin-1");
            }, JeiAsyncPacer.ASYNC_THREAD_NAME);
            t1.start();
            t1.join(2000L);
            assertEquals(1, calls.get());

            // Signal disconnect HEAD cancellation while worldActive is still true.
            JeiAsyncPacer.cancelAsyncStart();
            assertEquals(1, cancelInvocations.get());

            Thread t2 = new Thread(() -> {
                @SuppressWarnings("unchecked")
                Consumer<Object> wrapped = JeiAsyncPacer.wrapPluginConsumer("Registering recipes", o -> calls.incrementAndGet());
                wrapped.accept("plugin-2");
            }, JeiAsyncPacer.ASYNC_THREAD_NAME);
            t2.start();
            t2.join(2000L);
            assertEquals(1, calls.get());

            // Phase pacing must NOT sleep after cancellation even when paceCores enables pacing.
            System.setProperty("oalgocraft.jei.paceCores", String.valueOf(Runtime.getRuntime().availableProcessors()));
            long startNs = System.nanoTime();
            Thread t3 = new Thread(JeiAsyncPacer::paceBetweenPhasesIfAsync, JeiAsyncPacer.ASYNC_THREAD_NAME);
            t3.start();
            t3.join(2000L);
            long elapsedMs = (System.nanoTime() - startNs) / 1_000_000L;
            assertTrue(elapsedMs < 1000L, "Expected cancelled pacing to return immediately, took " + elapsedMs + "ms");

            // Simulate next world launch clearing OalgoJeiAsyncStart.CANCELLED.
            cancelled.set(false);
            System.setProperty("oalgocraft.jei.paceCores", "0");
            Thread t4 = new Thread(() -> {
                @SuppressWarnings("unchecked")
                Consumer<Object> wrapped = JeiAsyncPacer.wrapPluginConsumer("Registering recipes", o -> calls.incrementAndGet());
                wrapped.accept("plugin-3");
            }, JeiAsyncPacer.ASYNC_THREAD_NAME);
            t4.start();
            t4.join(2000L);
            assertEquals(2, calls.get());
        } finally {
            JeiAsyncPacer.setWorldActiveSupplierForTest(null);
            JeiAsyncPacer.setCancelHookForTest(null);
            JeiAsyncPacer.setExternalAbortedSupplierForTest(null);
            if (prevPaceCores == null) {
                System.clearProperty("oalgocraft.jei.paceCores");
            } else {
                System.setProperty("oalgocraft.jei.paceCores", prevPaceCores);
            }
            if (prevPaceMs == null) {
                System.clearProperty("oalgocraft.jei.paceMs");
            } else {
                System.setProperty("oalgocraft.jei.paceMs", prevPaceMs);
            }
        }
    }

    @Test
    void reflectiveCancelAndAbortHandleMethodFieldAndNullTargets() {
        FakeAsyncStart.reset();
        FakeFieldOnlyAsyncStart.CANCELLED = false;

        assertFalse(JeiAsyncPacer.cancelTarget(null));
        assertFalse(JeiAsyncPacer.isTargetAborted(null));

        assertFalse(JeiAsyncPacer.isTargetAborted(FakeAsyncStart.class));
        assertTrue(JeiAsyncPacer.cancelTarget(FakeAsyncStart.class));
        assertTrue(FakeAsyncStart.CANCELLED);
        assertEquals(1, FakeAsyncStart.CANCEL_CALLS.get());
        assertTrue(JeiAsyncPacer.isTargetAborted(FakeAsyncStart.class));

        FakeAsyncStart.CANCELLED = false;
        assertFalse(JeiAsyncPacer.isTargetAborted(FakeAsyncStart.class));
        FakeAsyncStart.ABORTED = true;
        assertTrue(JeiAsyncPacer.isTargetAborted(FakeAsyncStart.class));

        assertFalse(JeiAsyncPacer.isTargetAborted(FakeFieldOnlyAsyncStart.class));
        assertTrue(JeiAsyncPacer.cancelTarget(FakeFieldOnlyAsyncStart.class));
        assertTrue(FakeFieldOnlyAsyncStart.CANCELLED);
        assertTrue(JeiAsyncPacer.isTargetAborted(FakeFieldOnlyAsyncStart.class));
    }

    @Test
    void shouldAbortAsyncWorkOnlyOnCancelledOrDisconnectedAsyncThread() throws InterruptedException {
        AtomicBoolean aborted = new AtomicBoolean(false);
        try {
            JeiAsyncPacer.setWorldActiveSupplierForTest(() -> true);
            JeiAsyncPacer.setExternalAbortedSupplierForTest(aborted::get);

            // Never aborts on the main/non-async thread even if cancelled.
            aborted.set(true);
            assertFalse(JeiAsyncPacer.shouldAbortAsyncWork());

            // On JEI-AsyncStart: false when active and not cancelled, true once cancelled or disconnected.
            aborted.set(false);
            AtomicBoolean activeResult = new AtomicBoolean(true);
            AtomicBoolean cancelledResult = new AtomicBoolean(false);
            AtomicBoolean disconnectedResult = new AtomicBoolean(false);
            Thread t = new Thread(() -> {
                activeResult.set(JeiAsyncPacer.shouldAbortAsyncWork());
                aborted.set(true);
                cancelledResult.set(JeiAsyncPacer.shouldAbortAsyncWork());
                aborted.set(false);
                JeiAsyncPacer.setWorldActiveSupplierForTest(() -> false);
                disconnectedResult.set(JeiAsyncPacer.shouldAbortAsyncWork());
            }, JeiAsyncPacer.ASYNC_THREAD_NAME);
            t.start();
            t.join(2000L);
            assertFalse(activeResult.get());
            assertTrue(cancelledResult.get());
            assertTrue(disconnectedResult.get());
        } finally {
            JeiAsyncPacer.setWorldActiveSupplierForTest(null);
            JeiAsyncPacer.setExternalAbortedSupplierForTest(null);
        }
    }

    @Test
    void cancelAsyncStartHandlesThrowingHookSafely() {
        try {
            JeiAsyncPacer.setCancelHookForTest(() -> {
                throw new IllegalStateException("simulated cancel error");
            });
            JeiAsyncPacer.cancelAsyncStart();
        } finally {
            JeiAsyncPacer.setCancelHookForTest(null);
        }
    }

    @Test
    void wrappedPluginConsumerAbortsOnRenderThreadTrampolineAfterDisconnectAndNeverSleeps() throws InterruptedException {
        AtomicInteger calls = new AtomicInteger();
        @SuppressWarnings("unchecked")
        final Consumer<Object>[] holder = new Consumer[1];
        String prevPaceCores = System.getProperty("oalgocraft.jei.paceCores");
        String prevPaceMs = System.getProperty("oalgocraft.jei.paceMs");
        try {
            System.setProperty("oalgocraft.jei.paceCores", String.valueOf(Runtime.getRuntime().availableProcessors()));
            System.setProperty("oalgocraft.jei.paceMs", "5000");

            // While world is active: Render-thread trampoline runs plugin normally without pacing sleep.
            JeiAsyncPacer.setWorldActiveSupplierForTest(() -> true);
            Thread async = new Thread(() -> {
                holder[0] = JeiAsyncPacer.wrapPluginConsumer("Registering recipes", o -> calls.incrementAndGet());
            }, JeiAsyncPacer.ASYNC_THREAD_NAME);
            async.start();
            async.join(2000L);

            long startNs = System.nanoTime();
            holder[0].accept("fallback-plugin-active");
            long elapsedMs = (System.nanoTime() - startNs) / 1_000_000L;
            assertEquals(1, calls.get());
            assertTrue(elapsedMs < 1000L, "Render-thread fallback must never pace-sleep, took " + elapsedMs + "ms");

            // Once disconnected/cancelled while queued on Render thread (OalgoJeiAsyncStart mode 2):
            // trampoline must abort cleanly instead of dereferencing cleared mc.level/mc.player.
            JeiAsyncPacer.setWorldActiveSupplierForTest(() -> false);
            holder[0].accept("fallback-plugin-after-disconnect");
            assertEquals(1, calls.get());
        } finally {
            JeiAsyncPacer.setWorldActiveSupplierForTest(null);
            if (prevPaceCores == null) {
                System.clearProperty("oalgocraft.jei.paceCores");
            } else {
                System.setProperty("oalgocraft.jei.paceCores", prevPaceCores);
            }
            if (prevPaceMs == null) {
                System.clearProperty("oalgocraft.jei.paceMs");
            } else {
                System.setProperty("oalgocraft.jei.paceMs", prevPaceMs);
            }
        }
    }
}
