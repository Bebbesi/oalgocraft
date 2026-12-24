package com.oalgocraft.core.resources;

import net.minecraft.core.Direction;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.phys.shapes.BooleanOp;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class SupportTypeShapeCacheTest {
    private static final VoxelShape CENTER_SUPPORT = Block.column(2.0, 0.0, 10.0);
    private static final VoxelShape RIGID_SUPPORT =
            Shapes.join(Shapes.block(), Block.column(12.0, 0.0, 16.0), BooleanOp.ONLY_FIRST);

    private static List<VoxelShape> sampleShapes() {
        return List.of(
                Shapes.block(),
                Shapes.empty(),
                Block.box(0, 0, 0, 16, 8, 16),          // bottom slab
                Block.box(0, 8, 0, 16, 16, 16),         // top slab
                Block.box(6, 0, 6, 10, 16, 10),         // center post (supports CENTER, not RIGID)
                Block.box(7, 0, 7, 9, 10, 9),           // exact 2x2 center column
                Block.box(0, 0, 0, 16, 2, 16),          // thin carpet-like plate
                Shapes.or(                              // stair shape
                        Block.box(0, 0, 0, 16, 8, 16),
                        Block.box(0, 8, 0, 16, 16, 8)
                ),
                Shapes.join(                            // hollow frame (supports RIGID, not CENTER)
                        Shapes.block(),
                        Block.box(4, 0, 4, 12, 16, 12),
                        BooleanOp.ONLY_FIRST
                ),
                Block.box(6, 0, 6, 10, 24, 10),         // overhanging fence post (maxY = 1.5)
                Block.box(0, 18, 0, 16, 24, 16),        // floating box above y=1.0 (minY > 1.0)
                Block.box(0, 0, 0, 16, 10, 16),         // exact y=10/16 height (CENTER side boundary)
                Block.box(0, 0, 0, 16, 9, 16),          // y=9/16 height (just below CENTER side)
                Block.box(2, 0, 2, 14, 16, 14),         // inset pillar (misses RIGID border)
                Block.box(0, 0, 0, 16, 16, 2),          // north wall plate
                Block.box(14, 0, 0, 16, 16, 16),        // east wall plate
                Shapes.or(                              // cable hub + 2 arms
                        Block.box(6, 6, 6, 10, 10, 10),
                        Block.box(6, 10, 6, 10, 16, 10),
                        Block.box(10, 6, 6, 16, 10, 10)
                )
        );
    }

    @Test
    void matchesUncachedComputationExactlyAcrossAllDirections() {
        SupportTypeShapeCache.clearForTesting();
        List<VoxelShape> shapes = sampleShapes();

        // Pass 1 (populate) and Pass 2 (cache hit) must both match uncached math identically.
        for (int pass = 0; pass < 2; pass++) {
            for (VoxelShape shape : shapes) {
                for (Direction dir : Direction.values()) {
                    boolean expectedCenter = SupportTypeShapeCache.compute(shape, dir, CENTER_SUPPORT);
                    boolean actualCenter = SupportTypeShapeCache.isSupporting(
                            shape, dir, CENTER_SUPPORT, SupportTypeShapeCache.TYPE_CENTER);
                    assertEquals(expectedCenter, actualCenter,
                            "CENTER mismatch on pass " + pass + " dir=" + dir + " shape=" + shape);

                    boolean expectedRigid = SupportTypeShapeCache.compute(shape, dir, RIGID_SUPPORT);
                    boolean actualRigid = SupportTypeShapeCache.isSupporting(
                            shape, dir, RIGID_SUPPORT, SupportTypeShapeCache.TYPE_RIGID);
                    assertEquals(expectedRigid, actualRigid,
                            "RIGID mismatch on pass " + pass + " dir=" + dir + " shape=" + shape);

                    boolean expectedFull = SupportTypeShapeCache.computeFull(shape, dir);
                    boolean actualFull = SupportTypeShapeCache.isSupportingFull(shape, dir);
                    assertEquals(expectedFull, actualFull,
                            "FULL mismatch on pass " + pass + " dir=" + dir + " shape=" + shape);
                }
            }
        }

        // Sanity checks on trivial fast paths
        assertTrue(SupportTypeShapeCache.isSupporting(Shapes.block(), Direction.UP, CENTER_SUPPORT, SupportTypeShapeCache.TYPE_CENTER));
        assertTrue(SupportTypeShapeCache.isSupporting(Shapes.block(), Direction.UP, RIGID_SUPPORT, SupportTypeShapeCache.TYPE_RIGID));
        assertTrue(SupportTypeShapeCache.isSupportingFull(Shapes.block(), Direction.UP));
        assertFalse(SupportTypeShapeCache.isSupporting(Shapes.empty(), Direction.UP, CENTER_SUPPORT, SupportTypeShapeCache.TYPE_CENTER));
        assertFalse(SupportTypeShapeCache.isSupporting(Shapes.empty(), Direction.UP, RIGID_SUPPORT, SupportTypeShapeCache.TYPE_RIGID));
        assertFalse(SupportTypeShapeCache.isSupportingFull(Shapes.empty(), Direction.UP));
    }

    @Test
    void concurrentQueriesMatchUncachedSemantics() throws Exception {
        SupportTypeShapeCache.clearForTesting();
        List<VoxelShape> shapes = sampleShapes();
        ExecutorService pool = Executors.newFixedThreadPool(6);
        try {
            CountDownLatch gate = new CountDownLatch(1);
            List<Future<Void>> futures = new ArrayList<>();
            for (int t = 0; t < 12; t++) {
                futures.add(pool.submit(() -> {
                    gate.await();
                    for (int iter = 0; iter < 50; iter++) {
                        for (VoxelShape shape : shapes) {
                            for (Direction dir : Direction.values()) {
                                assertEquals(
                                        SupportTypeShapeCache.compute(shape, dir, CENTER_SUPPORT),
                                        SupportTypeShapeCache.isSupporting(shape, dir, CENTER_SUPPORT, SupportTypeShapeCache.TYPE_CENTER)
                                );
                                assertEquals(
                                        SupportTypeShapeCache.compute(shape, dir, RIGID_SUPPORT),
                                        SupportTypeShapeCache.isSupporting(shape, dir, RIGID_SUPPORT, SupportTypeShapeCache.TYPE_RIGID)
                                );
                                assertEquals(
                                        SupportTypeShapeCache.computeFull(shape, dir),
                                        SupportTypeShapeCache.isSupportingFull(shape, dir)
                                );
                            }
                        }
                    }
                    return null;
                }));
            }
            gate.countDown();
            for (Future<Void> f : futures) {
                f.get();
            }
        } finally {
            pool.shutdownNow();
        }
    }
}
