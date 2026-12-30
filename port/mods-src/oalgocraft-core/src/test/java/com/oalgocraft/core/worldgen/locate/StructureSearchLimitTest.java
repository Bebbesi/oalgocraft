package com.oalgocraft.core.worldgen.locate;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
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
    void defaultLimitCapsMainThreadSearchStallsAndTargetMethodExists() throws Exception {
        assertTrue(StructureSearchLimit.LIMIT_NANOS <= java.util.concurrent.TimeUnit.MILLISECONDS.toNanos(2_500L),
                "default structure search limit must stay <= 2.5s to prevent long tick stalls");
        assertNotNull(net.minecraft.world.level.chunk.ChunkGenerator.class.getDeclaredMethod(
                "getNearestGeneratedStructure",
                java.util.Set.class,
                net.minecraft.world.level.LevelReader.class,
                net.minecraft.world.level.StructureManager.class,
                int.class,
                int.class,
                int.class,
                boolean.class,
                long.class,
                net.minecraft.world.level.levelgen.structure.placement.RandomSpreadStructurePlacement.class));
        assertNotNull(net.minecraft.world.level.chunk.ChunkGenerator.class.getDeclaredMethod(
                "getStructureGeneratingAt",
                java.util.Set.class,
                net.minecraft.world.level.LevelReader.class,
                net.minecraft.world.level.StructureManager.class,
                boolean.class,
                net.minecraft.world.level.levelgen.structure.placement.StructurePlacement.class,
                net.minecraft.world.level.ChunkPos.class));
        assertNotNull(net.minecraft.world.level.levelgen.structure.placement.StructurePlacement.class.getMethod(
                "isStructureChunk",
                net.minecraft.world.level.chunk.ChunkGeneratorStructureState.class,
                int.class,
                int.class));
        assertNotNull(net.minecraft.world.level.LevelReader.class.getMethod(
                "getChunk",
                int.class,
                int.class,
                net.minecraft.world.level.chunk.status.ChunkStatus.class));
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
