package com.oalgocraft.core.worldgen.locate;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.concurrent.atomic.AtomicLong;
import org.junit.jupiter.api.Test;

final class StructureSearchLimitTest {
    private final AtomicLong now = new AtomicLong(42);

    private <T> T run(java.util.function.Supplier<T> search) {
        return StructureSearchLimit.run(() -> "test", search, now::get);
    }

    @Test
    void noLimitOutsideOfASearch() {
        assertFalse(StructureSearchLimit.isOver());
    }

    @Test
    void endsWhenTheTimeIsUp() {
        run(() -> {
            now.addAndGet(StructureSearchLimit.LIMIT_NANOS - 1);
            assertFalse(StructureSearchLimit.isOver());
            now.incrementAndGet();
            assertTrue(StructureSearchLimit.isOver());
            return null;
        });
        assertFalse(StructureSearchLimit.isOver());
    }

    @Test
    void aSearchInsideAnotherSharesItsLimit() {
        run(() -> {
            now.addAndGet(StructureSearchLimit.LIMIT_NANOS);
            assertTrue(run(StructureSearchLimit::isOver));
            assertTrue(StructureSearchLimit.isOver());
            return null;
        });
    }

    @Test
    void theNextSearchStartsAgain() {
        assertThrows(IllegalStateException.class, () -> run(() -> {
            now.addAndGet(StructureSearchLimit.LIMIT_NANOS);
            throw new IllegalStateException();
        }));
        assertFalse(run(StructureSearchLimit::isOver));
        assertEquals("found", run(() -> "found"));
    }
}
