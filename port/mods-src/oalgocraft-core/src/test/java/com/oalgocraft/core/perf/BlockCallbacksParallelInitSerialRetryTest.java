package com.oalgocraft.core.perf;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

final class BlockCallbacksParallelInitSerialRetryTest {

    @Test
    void drainSerialRetriesRecoversTransientErrorsAndSwallowsPersistentFailure() {
        ConcurrentLinkedQueue<String> queue = new ConcurrentLinkedQueue<>();
        queue.add("transient-1");
        queue.add("persistent-fail");
        queue.add("transient-2");

        List<String> succeeded = new ArrayList<>();
        int count = BlockCallbacksParallelInit.drainSerialRetries(queue, item -> {
            if ("persistent-fail".equals(item)) {
                throw new NullPointerException("simulated broken mod block");
            }
            succeeded.add(item);
        });

        assertEquals(3, count);
        assertEquals(List.of("transient-1", "transient-2"), succeeded);
        assertTrue(queue.isEmpty());
    }

    @Test
    void parallelWorkStealingWithRetryQueueNeverAbortsOnWorkerException() {
        List<Integer> items = new ArrayList<>();
        for (int i = 0; i < 64; i++) {
            items.add(i);
        }
        ConcurrentLinkedQueue<Integer> retries = new ConcurrentLinkedQueue<>();
        AtomicInteger parallelOk = new AtomicInteger();

        BlockCallbacksParallelInit.runWorkStealing(items, 8, idx -> {
            try {
                if (idx % 7 == 0) {
                    throw new NullPointerException("simulated parallel race");
                }
                parallelOk.incrementAndGet();
            } catch (Throwable t) {
                retries.add(idx);
            }
        });

        AtomicInteger serialOk = new AtomicInteger();
        int retried = BlockCallbacksParallelInit.drainSerialRetries(retries, idx -> serialOk.incrementAndGet());

        assertEquals(64, parallelOk.get() + serialOk.get());
        assertEquals(10, retried);
        assertTrue(retries.isEmpty());
    }
}
