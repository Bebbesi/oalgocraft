package com.oalgocraft.core.client;

import org.junit.jupiter.api.Test;

import java.util.Collections;
import java.util.concurrent.atomic.AtomicIntegerArray;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class ParallelMipmapRunnerTest {
    @Test
    void skipsParallelForZeroMipOrSmallAtlases() {
        assertFalse(ParallelMipmapRunner.generateMipmaps(null, 4));
        assertFalse(ParallelMipmapRunner.generateMipmaps(Collections.emptyMap(), 4));
        assertFalse(ParallelMipmapRunner.generateMipmaps(Collections.emptyMap(), 0));
    }

    @Test
    void processesEverySpriteIndexExactlyOnceInParallel() {
        int count = 20_000;
        AtomicIntegerArray hits = new AtomicIntegerArray(count);

        ParallelMipmapRunner.runIndexed(count, 8, index -> hits.incrementAndGet(index));

        for (int i = 0; i < count; i++) {
            assertEquals(1, hits.get(i), "Expected exactly one visit for index " + i);
        }
    }

    @Test
    void handlesSmallCountsSequentiallyWithoutError() {
        int count = 17;
        AtomicIntegerArray hits = new AtomicIntegerArray(count);

        ParallelMipmapRunner.runIndexed(count, 4, hits::incrementAndGet);

        for (int i = 0; i < count; i++) {
            assertEquals(1, hits.get(i));
        }
    }

    @Test
    void propagatesExceptionsFromWorkerTasks() {
        IllegalStateException ex = assertThrows(
                IllegalStateException.class,
                () -> ParallelMipmapRunner.runIndexed(512, 4, index -> {
                    if (index == 333) {
                        throw new IllegalStateException("corrupt sprite 333");
                    }
                })
        );
        assertTrue(ex.getMessage() != null && ex.getMessage().contains("corrupt sprite 333"),
                "Unexpected message: " + ex.getMessage());
    }
}
