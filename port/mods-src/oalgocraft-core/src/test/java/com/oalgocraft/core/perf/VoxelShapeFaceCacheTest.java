package com.oalgocraft.core.perf;

import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.Direction;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

final class VoxelShapeFaceCacheTest {

    @Test
    void concurrent16ThreadsWithFerriteStyleNullSwapNeverThrowsNpe() throws Exception {
        VoxelShape slab = Shapes.box(0.0, 0.0, 0.0, 1.0, 0.5, 1.0);
        VoxelShape pillar = Shapes.box(0.25, 0.0, 0.25, 0.75, 1.0, 0.75);
        VoxelShape stairLike = Shapes.or(slab, Shapes.box(0.0, 0.5, 0.0, 1.0, 1.0, 0.5));
        VoxelShape[] shapes = {slab, pillar, stairLike, Shapes.empty(), Shapes.block()};
        Direction[] dirs = Direction.values();

        // Capture expected face shapes sequentially first
        VoxelShape[][] expected = new VoxelShape[shapes.length][dirs.length];
        for (int s = 0; s < shapes.length; s++) {
            for (int d = 0; d < dirs.length; d++) {
                expected[s][d] = shapes[s].getFaceShape(dirs[d]);
            }
        }

        Field facesField = VoxelShape.class.getDeclaredField("faces");
        facesField.setAccessible(true);

        int workers = 16;
        ExecutorService pool = Executors.newFixedThreadPool(workers + 1);
        CountDownLatch start = new CountDownLatch(1);
        AtomicBoolean stopNuller = new AtomicBoolean(false);
        List<Future<?>> futures = new ArrayList<>();

        // Simulate FerriteCore BlockStateCacheImpl#replaceInternals concurrently resetting faces = null
        Future<?> nuller = pool.submit(() -> {
            start.await();
            while (!stopNuller.get()) {
                for (int s = 0; s < 3; s++) {
                    facesField.set(shapes[s], null);
                }
            }
            return null;
        });

        for (int w = 0; w < workers; w++) {
            final int workerId = w;
            futures.add(pool.submit(() -> {
                start.await();
                for (int iter = 0; iter < 1_000; iter++) {
                    int s = (workerId + iter) % shapes.length;
                    int dIdx = (workerId + iter) % dirs.length;
                    VoxelShape got = shapes[s].getFaceShape(dirs[dIdx]);
                    assertNotNull(got);
                    assertEquals(expected[s][dIdx].isEmpty(), got.isEmpty());
                    if (!got.isEmpty()) {
                        assertEquals(expected[s][dIdx].bounds(), got.bounds());
                    }
                }
                return null;
            }));
        }

        start.countDown();
        try {
            for (Future<?> f : futures) {
                f.get();
            }
        } finally {
            stopNuller.set(true);
            nuller.get();
            pool.shutdownNow();
        }
    }
}
