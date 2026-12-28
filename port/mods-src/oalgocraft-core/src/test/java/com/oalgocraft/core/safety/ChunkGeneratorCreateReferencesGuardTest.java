package com.oalgocraft.core.safety;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.CrashReport;
import net.minecraft.ReportedException;
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.levelgen.structure.StructureStart;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class ChunkGeneratorCreateReferencesGuardTest {
    @BeforeEach
    @AfterEach
    void reset() {
        ChunkGeneratorCreateReferencesGuard.resetForTest();
    }

    @Test
    void nullChunkReturnsEmptyStartsMap() {
        Map<Structure, StructureStart> starts = ChunkGeneratorCreateReferencesGuard.getAllStartsSafely(null);
        assertTrue(starts.isEmpty());
    }

    @Test
    void normalLookupPassesThroughWithoutWarning() {
        Object sentinel = new Object();
        AtomicInteger warnings = new AtomicInteger();
        Object result = ChunkGeneratorCreateReferencesGuard.getChunkSafely(
                () -> sentinel, 12, -34, (count, err) -> warnings.incrementAndGet());
        assertSame(sentinel, result);
        assertEquals(0, warnings.get());
    }

    @Test
    void catchesIllegalStateAndReportedExceptionWithRateLimitedWarnings() {
        AtomicInteger warnings = new AtomicInteger();
        for (int i = 0; i < 8; i++) {
            final int idx = i;
            Object result = ChunkGeneratorCreateReferencesGuard.getChunkSafely(
                    () -> {
                        if ((idx & 1) == 0) {
                            throw new IllegalStateException("Requested chunk unavailable during world generation");
                        }
                        throw new ReportedException(CrashReport.forThrowable(
                                new IllegalStateException("Requested chunk unavailable during world generation"),
                                "Exception generating new chunk"));
                    },
                    idx,
                    -idx,
                    (count, err) -> warnings.incrementAndGet()
            );
            assertNull(result);
        }
        assertEquals(ChunkGeneratorCreateReferencesGuard.MAX_WARN_LOGS, warnings.get());
    }
}
