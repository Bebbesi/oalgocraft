package ca.spottedleaf.starlight.common;

import ca.spottedleaf.starlight.common.config.Config;
import ca.spottedleaf.starlight.common.light.SWMRNibbleArray;
import ca.spottedleaf.starlight.common.light.StarLightEngine;
import ca.spottedleaf.starlight.common.light.StarLightInterface;
import ca.spottedleaf.starlight.common.light.vanillainterface.BaseLevelLightEngineVanillaInterface;
import ca.spottedleaf.starlight.common.thread.LockTokenImpl;
import ca.spottedleaf.starlight.common.util.CoordinateUtils;
import ca.spottedleaf.starlight.interndep.flowsched.executor.BucketTaskPriorityQueue;
import ca.spottedleaf.starlight.interndep.flowsched.executor.ExecutorManager;
import ca.spottedleaf.starlight.interndep.flowsched.executor.LockToken;
import ca.spottedleaf.starlight.interndep.flowsched.executor.Task;
import it.unimi.dsi.fastutil.longs.Long2ObjectLinkedOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.chunk.LightChunk;
import net.minecraft.world.level.chunk.LightChunkGetter;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Properties;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.*;

class ScalableLuxBugFixTest {

    @Test
    void concurrentLightQueueIsEmptyUsesLockAndTracksState() {
        StarLightInterface.ConcurrentLightQueue queue = new StarLightInterface.ConcurrentLightQueue(null);
        assertTrue(queue.isEmpty());

        StarLightInterface.LightQueue.ChunkTasks tasks = queue.queueBlockChange(new BlockPos(5, 64, -7));
        assertNotNull(tasks);
        assertFalse(queue.isEmpty());

        StarLightInterface.LightQueue.ChunkTasks taken = queue.takeTask(CoordinateUtils.getChunkKey(0, -1));
        assertSame(tasks, taken);
        assertTrue(queue.isEmpty());
    }

    @Test
    void simpleLightQueueRemoveChunkCompletesFutureAndClearsTask() {
        StarLightInterface.SimpleLightQueue queue = new StarLightInterface.SimpleLightQueue(null);
        ChunkPos pos = new ChunkPos(3, -4);
        StarLightInterface.LightQueue.ChunkTasks tasks = queue.queueBlockChange(pos.getBlockAt(1, 64, 1));
        assertFalse(queue.isEmpty());
        assertFalse(tasks.onComplete.isDone());

        queue.removeChunk(pos);
        assertTrue(queue.isEmpty());
        assertTrue(tasks.onComplete.isDone());
    }

    @Test
    void clientRemoveLightDataClearsEnabledChunksAndQueuedTasks() {
        LightChunkGetter nonLevelGetter = new LightChunkGetter() {
            @Override
            public LightChunk getChunkForLighting(int chunkX, int chunkZ) {
                return null;
            }

            @Override
            public void onLightUpdate(LightLayer layer, SectionPos pos) {
            }

            @Override
            public BlockGetter getLevel() {
                return LevelHeightAccessor.create(-64, 384) instanceof BlockGetter bg ? bg : null;
            }
        };

        BaseLevelLightEngineVanillaInterface engine = new BaseLevelLightEngineVanillaInterface(nonLevelGetter, true, true);
        ChunkPos pos = new ChunkPos(7, -11);
        long key = CoordinateUtils.getChunkKey(pos);
        engine.scalablelux$getBlockLightMap().put(key, new SWMRNibbleArray[0]);
        engine.scalablelux$getSkyLightMap().put(key, new SWMRNibbleArray[0]);
        engine.setLightEnabled(pos, true);
        assertTrue(engine.scalablelux$getLightingEnabledChunks().contains(pos.pack()));

        engine.scalablelux$clientRemoveLightData(pos);
        assertFalse(engine.scalablelux$getBlockLightMap().containsKey(key));
        assertFalse(engine.scalablelux$getSkyLightMap().containsKey(key));
        assertFalse(engine.scalablelux$getLightingEnabledChunks().contains(pos.pack()));
    }

    @Test
    void clientUpdateLightIgnoresNullWorldWithoutThrowing() {
        LightChunkGetter nonLevelGetter = new LightChunkGetter() {
            @Override
            public LightChunk getChunkForLighting(int chunkX, int chunkZ) {
                return null;
            }

            @Override
            public void onLightUpdate(LightLayer layer, SectionPos pos) {
            }

            @Override
            public BlockGetter getLevel() {
                return null;
            }
        };

        BaseLevelLightEngineVanillaInterface engine = new BaseLevelLightEngineVanillaInterface(nonLevelGetter, true, true);
        assertDoesNotThrow(() -> engine.scalablelux$clientUpdateLight(LightLayer.BLOCK, SectionPos.of(0, 0, 0), new DataLayer(), true));
        assertDoesNotThrow(() -> engine.scalablelux$clientUpdateLight(LightLayer.SKY, SectionPos.of(0, 99, 0), new DataLayer(), true));
    }

    @Test
    void levelMixinUsesChunkZNotChunkX() throws Exception {
        // Verify compiled bytecode of LevelMixin.scalablelux$getAnyChunkImmediately loads arg1 (chunkX)
        // followed by arg2 (chunkZ), not arg1 twice.
        try (var in = getClass().getClassLoader().getResourceAsStream(
                "ca/spottedleaf/starlight/mixin/common/world/LevelMixin.class")) {
            assertNotNull(in, "LevelMixin.class must be readable from classpath");
            byte[] bytes = in.readAllBytes();
            java.util.List<Integer> iloadVars = new java.util.ArrayList<>();
            new org.objectweb.asm.ClassReader(bytes).accept(new org.objectweb.asm.ClassVisitor(org.objectweb.asm.Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    if ("scalablelux$getAnyChunkImmediately".equals(name)) {
                        return new org.objectweb.asm.MethodVisitor(org.objectweb.asm.Opcodes.ASM9) {
                            @Override
                            public void visitVarInsn(int opcode, int varIndex) {
                                if (opcode == org.objectweb.asm.Opcodes.ILOAD) {
                                    iloadVars.add(varIndex);
                                }
                            }
                        };
                    }
                    return null;
                }
            }, 0);
            assertEquals(java.util.List.of(1, 2), iloadVars,
                    "LevelMixin.scalablelux$getAnyChunkImmediately must pass (chunkX=1, chunkZ=2)");
        }
    }

    @Test
    void handleUpdateInternalCompletesFutureExceptionallyOnTaskFailure() throws Exception {
        StarLightInterface iface = new StarLightInterface(null, false, false, null);
        StarLightInterface.LightQueue.ChunkTasks tasks = new StarLightInterface.LightQueue.ChunkTasks(CoordinateUtils.getChunkKey(0, 0));
        RuntimeException boom = new RuntimeException("boom");
        tasks.lightTasks = java.util.List.of(() -> {
            throw boom;
        });

        Method handleUpdate = StarLightInterface.class.getDeclaredMethod(
                "handleUpdateInternal",
                StarLightInterface.LightQueue.ChunkTasks.class,
                ca.spottedleaf.starlight.common.light.SkyStarLightEngine.class,
                ca.spottedleaf.starlight.common.light.BlockStarLightEngine.class
        );
        handleUpdate.setAccessible(true);

        var thrown = assertThrows(java.lang.reflect.InvocationTargetException.class,
                () -> handleUpdate.invoke(iface, tasks, null, null));
        assertSame(boom, thrown.getCause());
        assertTrue(tasks.onComplete.isDone(), "onComplete must finish even when a light task throws");
        assertTrue(tasks.onComplete.isCompletedExceptionally(), "onComplete must record the thrown failure");
    }

    @Test
    void concurrentLightQueueHandlesConcurrentEnqueueAndTake() throws Exception {
        StarLightInterface.ConcurrentLightQueue queue = new StarLightInterface.ConcurrentLightQueue(null);
        CountDownLatch start = new CountDownLatch(1);
        AtomicBoolean failed = new AtomicBoolean(false);
        long key = CoordinateUtils.getChunkKey(2, 3);

        Thread producer = new Thread(() -> {
            try {
                start.await();
                for (int i = 0; i < 500; i++) {
                    queue.queueBlockChange(new BlockPos(32 + (i & 15), 64, 48 + ((i >> 4) & 15)));
                }
            } catch (Throwable t) {
                failed.set(true);
            }
        });
        Thread consumer = new Thread(() -> {
            try {
                start.await();
                for (int i = 0; i < 500; i++) {
                    if (!queue.isEmpty()) {
                        queue.takeTask(key);
                    }
                }
            } catch (Throwable t) {
                failed.set(true);
            }
        });
        producer.start();
        consumer.start();
        start.countDown();
        producer.join(TimeUnit.SECONDS.toMillis(5));
        consumer.join(TimeUnit.SECONDS.toMillis(5));
        assertFalse(producer.isAlive(), "Producer thread must finish within timeout");
        assertFalse(consumer.isAlive(), "Consumer thread must finish within timeout");
        assertFalse(failed.get(), "Concurrent enqueue/isEmpty/take must not throw NPE or other errors");
        assertNull(queue.takeTask(CoordinateUtils.getChunkKey(99, 99)),
                "takeTask on missing key must return null instead of throwing NPE");
    }

    @Test
    void configLoadsExistingPropertiesFileWithoutUnsupportedCreateOption(@TempDir Path tempDir) throws Exception {
        Path propFile = tempDir.resolve("scalablelux.properties");
        Files.writeString(propFile, "parallelism=4\n", StandardCharsets.UTF_8);

        Properties loaded = assertDoesNotThrow(() -> Config.loadPropertiesFile(propFile));
        assertEquals("4", loaded.getProperty("parallelism"));
    }

    @Test
    void concurrentLightQueueRemoveChunkDropsDirtyPosAndHandlesMultiThreadDisjointChunks() throws Exception {
        StarLightInterface.ConcurrentLightQueue queue = new StarLightInterface.ConcurrentLightQueue(null);
        ChunkPos removed = new ChunkPos(10, -10);
        queue.queueBlockChange(removed.getBlockAt(1, 64, 1));
        queue.queueBlockChange(removed.getBlockAt(2, 64, 2));
        assertEquals(1, queue.dirtyPositionCount(), "Multiple changes in same chunk must deduplicate dirtyPos");

        queue.removeChunk(removed);
        assertEquals(0, queue.dirtyPositionCount(), "removeChunk must drop stale key from dirtyPos");
        assertTrue(queue.isEmpty());

        int threads = 8;
        int chunksPerThread = 64;
        CountDownLatch start = new CountDownLatch(1);
        CountDownLatch done = new CountDownLatch(threads);
        AtomicBoolean failed = new AtomicBoolean(false);
        for (int t = 0; t < threads; t++) {
            final int tid = t;
            new Thread(() -> {
                try {
                    start.await();
                    for (int c = 0; c < chunksPerThread; c++) {
                        int cx = tid * 100 + c;
                        queue.queueBlockChange(new BlockPos(cx << 4, 64, 0));
                        queue.queueBlockChange(new BlockPos((cx << 4) + 5, 65, 5));
                    }
                } catch (Throwable ex) {
                    failed.set(true);
                } finally {
                    done.countDown();
                }
            }).start();
        }
        start.countDown();
        assertTrue(done.await(5, TimeUnit.SECONDS));
        assertFalse(failed.get());
        assertEquals(threads * chunksPerThread, queue.dirtyPositionCount(),
                "Concurrent disjoint-chunk enqueues must not lose any dirty chunk keys");

        queue.clearAll();
        assertTrue(queue.isEmpty());
        assertEquals(0, queue.dirtyPositionCount());
    }

    @Test
    void chunkTasksUsesPrimitiveLongOpenHashSet() throws Exception {
        var field = StarLightInterface.LightQueue.ChunkTasks.class.getDeclaredField("changedPositions");
        assertEquals(LongOpenHashSet.class, field.getType(),
                "ChunkTasks.changedPositions must store primitive packed longs via LongOpenHashSet");
        assertThrows(NoSuchFieldException.class,
                () -> StarLightInterface.SimpleLightQueue.class.getDeclaredField("queueDirty"),
                "Dead SimpleLightQueue.queueDirty field must be removed");
    }

    @Test
    void bucketTaskPriorityQueueBitmaskRespectsPriorityOrderAndDrainsRaceFree() throws Exception {
        BucketTaskPriorityQueue pq = new BucketTaskPriorityQueue(64);
        AtomicInteger orderCheck = new AtomicInteger(0);
        Task low = new Task() {
            @Override public void run(Runnable releaseLocks) { orderCheck.compareAndSet(0, 2); releaseLocks.run(); }
            @Override public void propagateException(Throwable t) {}
            @Override public LockToken[] lockTokens() { return new LockToken[0]; }
        };
        Task high = new Task() {
            @Override public void run(Runnable releaseLocks) { orderCheck.compareAndSet(0, 1); releaseLocks.run(); }
            @Override public void propagateException(Throwable t) {}
            @Override public LockToken[] lockTokens() { return new LockToken[0]; }
        };
        assertTrue(pq.requeue(low, 60));
        assertTrue(pq.requeue(high, 0));

        Task first = pq.dequeue();
        Task second = pq.dequeue();
        assertSame(high, first, "Bitmask dequeue must pick lowest priority index first");
        assertSame(low, second);
        assertNull(pq.dequeue());

        int producers = 4;
        int perProducer = 250;
        BucketTaskPriorityQueue stress = new BucketTaskPriorityQueue(4);
        CountDownLatch start = new CountDownLatch(1);
        CountDownLatch prodDone = new CountDownLatch(producers);
        for (int p = 0; p < producers; p++) {
            final int prio = p;
            new Thread(() -> {
                try {
                    start.await();
                    for (int i = 0; i < perProducer; i++) {
                        Task t = new Task() {
                            @Override public void run(Runnable releaseLocks) { releaseLocks.run(); }
                            @Override public void propagateException(Throwable ex) {}
                            @Override public LockToken[] lockTokens() { return new LockToken[0]; }
                        };
                        stress.requeue(t, prio);
                    }
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                } finally {
                    prodDone.countDown();
                }
            }).start();
        }
        start.countDown();
        assertTrue(prodDone.await(5, TimeUnit.SECONDS));
        int drained = 0;
        while (stress.dequeue() != null) {
            drained++;
        }
        assertEquals(producers * perProducer, drained, "Bitmask queue must never lose enqueued tasks");
    }

    @Test
    void executorManagerHandlesContentionAndReleasesLocksOnException() throws Exception {
        ExecutorManager exec = new ExecutorManager(2, t -> t.setDaemon(true), 4);
        try {
            LockToken[] shared = new LockToken[]{new LockTokenImpl(7, CoordinateUtils.getChunkKey(1, 2))};
            AtomicInteger active = new AtomicInteger(0);
            AtomicInteger maxActive = new AtomicInteger(0);
            CountDownLatch sawBoom = new CountDownLatch(1);
            CountDownLatch completed = new CountDownLatch(5);

            exec.schedule(new Task() {
                @Override
                public void run(Runnable releaseLocks) {
                    int now = active.incrementAndGet();
                    maxActive.accumulateAndGet(now, Math::max);
                    try {
                        throw new IllegalStateException("intentional");
                    } finally {
                        active.decrementAndGet();
                        completed.countDown();
                    }
                }

                @Override
                public void propagateException(Throwable t) {
                    sawBoom.countDown();
                }

                @Override
                public LockToken[] lockTokens() {
                    return shared;
                }
            }, 0);

            for (int i = 0; i < 4; i++) {
                exec.schedule(new ca.spottedleaf.starlight.common.thread.SimpleTask(() -> {
                    int now = active.incrementAndGet();
                    maxActive.accumulateAndGet(now, Math::max);
                    try {
                        Thread.yield();
                    } finally {
                        active.decrementAndGet();
                        completed.countDown();
                    }
                }, shared), 0);
            }

            assertTrue(completed.await(5, TimeUnit.SECONDS), "Locks must release after task exception so waiters complete");
            assertTrue(sawBoom.await(5, TimeUnit.SECONDS), "Task exception must propagate");
            assertEquals(1, maxActive.get(), "Overlapping LockTokens must enforce mutual exclusion");
        } finally {
            exec.shutdown();
        }
    }

    @Test
    void swmrNibbleArrayIsAllZeroDetectsEveryBytePosition() {
        byte[] zeros = new byte[SWMRNibbleArray.ARRAY_SIZE];
        assertNull(new SWMRNibbleArray(zeros).getSaveState().data, "All-zero initialized nibble must collapse to UNINIT save state");

        for (int idx : new int[]{0, 1, 7, 8, 15, 512, 1023, 2040, 2047}) {
            byte[] data = new byte[SWMRNibbleArray.ARRAY_SIZE];
            data[idx] = (byte) 0x10;
            SWMRNibbleArray.SaveState state = new SWMRNibbleArray(data).getSaveState(false);
            assertNotNull(state, "Non-zero byte at index " + idx + " must produce save state");
            assertNotNull(state.data, "Non-zero byte at index " + idx + " must not be misclassified as all-zero");
        }
    }

    @Test
    void starLightEngineHighestNonEmptySectionAndSharedEmptySaveState() {
        boolean[] empty = new boolean[]{true, true, true, true};
        assertEquals(-5, StarLightEngine.computeHighestNonEmptySection(empty, -4, -1));

        boolean[] partial = new boolean[]{false, true, false, true};
        assertEquals(-2, StarLightEngine.computeHighestNonEmptySection(partial, -4, -1));

        var arr = StarLightEngine.getFilledEmptySaveState(net.minecraft.world.level.LevelHeightAccessor.create(-64, 384));
        assertTrue(arr.length > 1);
        assertSame(arr[0], arr[arr.length - 1], "Empty SaveState slots must reuse a single shared immutable instance");
    }

    @Test
    void pendingClientLightCacheIsBoundedLru() {
        Long2ObjectLinkedOpenHashMap<SWMRNibbleArray[]> pending = new Long2ObjectLinkedOpenHashMap<>();
        int cap = BaseLevelLightEngineVanillaInterface.pendingLightMaxChunks();
        for (int i = 0; i < cap + 50; i++) {
            BaseLevelLightEngineVanillaInterface.getOrCreatePendingNibbles(pending, i, 2);
        }
        assertEquals(cap, pending.size(), "Pending client light map must stay bounded to cap");
        assertFalse(pending.containsKey(0L), "Oldest chunk must be evicted when pending cap is exceeded");
        assertTrue(pending.containsKey((long) (cap + 49)), "Newest chunk must be retained");
    }

    @Test
    void lightEngineMixinsUseWrapOperationAndZeroRedirect() throws Exception {
        for (String mixin : java.util.List.of(
                "ca/spottedleaf/starlight/mixin/common/lightengine/ChunkMapMixin",
                "ca/spottedleaf/starlight/mixin/common/lightengine/ClientChunkCacheMixin")) {
            try (var in = getClass().getClassLoader().getResourceAsStream(mixin + ".class")) {
                assertNotNull(in, mixin + ".class must be readable");
                java.util.List<String> annotations = new java.util.ArrayList<>();
                new org.objectweb.asm.ClassReader(in.readAllBytes()).accept(new org.objectweb.asm.ClassVisitor(org.objectweb.asm.Opcodes.ASM9) {
                    @Override
                    public org.objectweb.asm.MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                        if ("wrapLightEngine".equals(name)) {
                            return new org.objectweb.asm.MethodVisitor(org.objectweb.asm.Opcodes.ASM9) {
                                @Override
                                public org.objectweb.asm.AnnotationVisitor visitAnnotation(String desc, boolean visible) {
                                    annotations.add(desc);
                                    return null;
                                }
                            };
                        }
                        return null;
                    }
                }, 0);
                assertTrue(annotations.contains("Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;"),
                        mixin + " must use @WrapOperation");
                assertFalse(annotations.contains("Lorg/spongepowered/asm/mixin/injection/Redirect;"),
                        mixin + " must not use @Redirect");
            }
        }
    }

    @Test
    void threadedLightEngineCloseClearsTasksAndDeadClassesRemoved() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream(
                "ca/spottedleaf/starlight/common/light/vanillainterface/ThreadedLevelLightEngineVanillaInterface.class")) {
            assertNotNull(in);
            AtomicBoolean closeClearsTasks = new AtomicBoolean(false);
            new org.objectweb.asm.ClassReader(in.readAllBytes()).accept(new org.objectweb.asm.ClassVisitor(org.objectweb.asm.Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    if ("close".equals(name)) {
                        return new org.objectweb.asm.MethodVisitor(org.objectweb.asm.Opcodes.ASM9) {
                            @Override
                            public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                                if ("clearAllChunkTasks".equals(mName)) {
                                    closeClearsTasks.set(true);
                                }
                            }
                        };
                    }
                    return null;
                }
            }, 0);
            assertTrue(closeClearsTasks.get(), "close() must invoke clearAllChunkTasks()");
        }

        ClassLoader cl = getClass().getClassLoader();
        assertNull(cl.getResource("ca/spottedleaf/starlight/interndep/flowsched/executor/test/TestThroughput.class"));
        assertNull(cl.getResource("ca/spottedleaf/starlight/interndep/flowsched/structs/OneTaskAtATimeExecutor.class"));
        assertNull(cl.getResource("ca/spottedleaf/starlight/interndep/flowsched/structs/SimpleObjectPool.class"));
        assertNull(cl.getResource("ca/spottedleaf/starlight/interndep/flowsched/executor/UrgentWorkerThread.class"));
    }

    @Test
    void blockReaderChecksLightCorrectParityWithSkyReader() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream(
                "ca/spottedleaf/starlight/common/light/StarLightInterface$2.class")) {
            assertNotNull(in, "StarLightInterface blockReader anonymous class must be readable");
            AtomicBoolean checksLightCorrect = new AtomicBoolean(false);
            new org.objectweb.asm.ClassReader(in.readAllBytes()).accept(new org.objectweb.asm.ClassVisitor(org.objectweb.asm.Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    if ("getDataLayerData".equals(name)) {
                        return new org.objectweb.asm.MethodVisitor(org.objectweb.asm.Opcodes.ASM9) {
                            @Override
                            public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                                if ("isLightCorrect".equals(mName)) {
                                    checksLightCorrect.set(true);
                                }
                            }
                        };
                    }
                    return null;
                }
            }, 0);
            assertTrue(checksLightCorrect.get(), "blockReader.getDataLayerData must guard !isClientSide && !chunk.isLightCorrect()");
        }
    }

    @Test
    void threadedLightEngineAddsLightTicketInsideSynchronizedBlock() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream(
                "ca/spottedleaf/starlight/common/light/vanillainterface/ThreadedLevelLightEngineVanillaInterface.class")) {
            assertNotNull(in, "ThreadedLevelLightEngineVanillaInterface.class must be readable");
            AtomicInteger addTicketMonitorDepth = new AtomicInteger(-1);
            new org.objectweb.asm.ClassReader(in.readAllBytes()).accept(new org.objectweb.asm.ClassVisitor(org.objectweb.asm.Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    if ("scalablelux$queueTaskForSection".equals(name)) {
                        return new org.objectweb.asm.MethodVisitor(org.objectweb.asm.Opcodes.ASM9) {
                            int depth = 0;

                            @Override
                            public void visitInsn(int opcode) {
                                if (opcode == org.objectweb.asm.Opcodes.MONITORENTER) {
                                    depth++;
                                } else if (opcode == org.objectweb.asm.Opcodes.MONITOREXIT) {
                                    depth = Math.max(0, depth - 1);
                                }
                            }

                            @Override
                            public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                                if ("addLightTicket".equals(mName)) {
                                    addTicketMonitorDepth.set(depth);
                                }
                            }
                        };
                    }
                    return null;
                }
            }, 0);
            assertTrue(addTicketMonitorDepth.get() >= 1,
                    "ChunkSystemHooks.addLightTicket must run inside synchronized(chunksBeingWorkedOn), observed depth=" + addTicketMonitorDepth.get());
        }
    }

    @Test
    void swmrNibbleArrayInitAndHiddenRoundTrip() {
        SWMRNibbleArray arr = new SWMRNibbleArray();
        arr.set(1, 2, 3, 12);
        assertTrue(arr.updateVisible());
        arr.setHidden();
        assertTrue(arr.isHiddenUpdating());
        assertTrue(arr.updateVisible());
        assertNull(arr.toVanillaNibble());
        arr.setNonNull();
        assertTrue(arr.isInitialisedUpdating());
        assertTrue(arr.updateVisible());
        DataLayer vanilla = arr.toVanillaNibble();
        assertNotNull(vanilla);
        assertEquals(12, vanilla.get(1, 2, 3));
    }

    @Test
    void schedulingUtilAllocatesDirectLockTokenArrayWithoutArrayList() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream(
                "ca/spottedleaf/starlight/common/thread/SchedulingUtil.class")) {
            assertNotNull(in, "SchedulingUtil.class must be readable");
            AtomicBoolean usesArrayList = new AtomicBoolean(false);
            new org.objectweb.asm.ClassReader(in.readAllBytes()).accept(new org.objectweb.asm.ClassVisitor(org.objectweb.asm.Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    return new org.objectweb.asm.MethodVisitor(org.objectweb.asm.Opcodes.ASM9) {
                        @Override
                        public void visitTypeInsn(int opcode, String type) {
                            if ("java/util/ArrayList".equals(type)) {
                                usesArrayList.set(true);
                            }
                        }
                    };
                }
            }, 0);
            assertFalse(usesArrayList.get(), "SchedulingUtil must allocate LockToken[] directly without ArrayList");
        }
    }

    @Test
    void globalExecutorsUsesLoggerInsteadOfStdout() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream(
                "ca/spottedleaf/starlight/common/thread/GlobalExecutors.class")) {
            assertNotNull(in, "GlobalExecutors.class must be readable");
            AtomicBoolean usesStdout = new AtomicBoolean(false);
            new org.objectweb.asm.ClassReader(in.readAllBytes()).accept(new org.objectweb.asm.ClassVisitor(org.objectweb.asm.Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    return new org.objectweb.asm.MethodVisitor(org.objectweb.asm.Opcodes.ASM9) {
                        @Override
                        public void visitFieldInsn(int opcode, String owner, String fieldName, String fieldDesc) {
                            if ("java/lang/System".equals(owner) && "out".equals(fieldName)) {
                                usesStdout.set(true);
                            }
                        }
                    };
                }
            }, 0);
            assertFalse(usesStdout.get(), "GlobalExecutors must log through Log4j2 instead of System.out");
        }
    }

    @Test
    void concurrentLightQueueRemoveChunkCompletesFutureAndSyncFutureReusesCompleted() {
        StarLightInterface.ConcurrentLightQueue queue = new StarLightInterface.ConcurrentLightQueue(null);
        ChunkPos pos = new ChunkPos(4, -5);
        StarLightInterface.LightQueue.ChunkTasks tasks = queue.queueBlockChange(pos.getBlockAt(2, 64, 2));
        assertFalse(tasks.onComplete.isDone());

        queue.removeChunk(pos);
        assertTrue(queue.isEmpty());
        assertTrue(tasks.onComplete.isDone());

        StarLightInterface iface = new StarLightInterface(null, false, false, null);
        var f1 = iface.syncFuture(99, 99);
        var f2 = iface.syncFuture(100, 100);
        assertTrue(f1.isDone());
        assertSame(f1, f2, "syncFuture on idle chunks should reuse shared COMPLETED_FUTURE without allocating");
    }

    @Test
    void flowschedTaskPendingPriorityIsVolatileAndSaveUtilAvoidsRemovedThreadDeath() throws Exception {
        var field = ca.spottedleaf.starlight.interndep.flowsched.executor.Task.class.getDeclaredField("pendingPriority");
        assertTrue(java.lang.reflect.Modifier.isVolatile(field.getModifiers()),
                "Task.pendingPriority must be volatile for cross-thread listener reschedule visibility");

        try (var in = getClass().getClassLoader().getResourceAsStream(
                "ca/spottedleaf/starlight/common/util/SaveUtil.class")) {
            assertNotNull(in, "SaveUtil.class must be readable");
            java.util.List<String> typeChecks = new java.util.ArrayList<>();
            new org.objectweb.asm.ClassReader(in.readAllBytes()).accept(new org.objectweb.asm.ClassVisitor(org.objectweb.asm.Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    return new org.objectweb.asm.MethodVisitor(org.objectweb.asm.Opcodes.ASM9) {
                        @Override
                        public void visitTypeInsn(int opcode, String type) {
                            if (opcode == org.objectweb.asm.Opcodes.INSTANCEOF) {
                                typeChecks.add(type);
                            }
                        }
                    };
                }
            }, 0);
            assertFalse(typeChecks.contains("java/lang/ThreadDeath"),
                    "SaveUtil must not reference deprecated-for-removal java.lang.ThreadDeath");
            assertTrue(typeChecks.contains("java/lang/VirtualMachineError"),
                    "SaveUtil must rethrow fatal VirtualMachineError");
        }
    }

    @Test
    void chunkMixinsUseWrapOperationInsteadOfRedirect() throws Exception {
        for (String mixin : java.util.List.of(
                "ca/spottedleaf/starlight/mixin/common/chunk/LevelChunkMixin",
                "ca/spottedleaf/starlight/mixin/common/chunk/ProtoChunkMixin")) {
            try (var in = getClass().getClassLoader().getResourceAsStream(mixin + ".class")) {
                assertNotNull(in, mixin + ".class must be readable");
                java.util.List<String> annotations = new java.util.ArrayList<>();
                new org.objectweb.asm.ClassReader(in.readAllBytes()).accept(new org.objectweb.asm.ClassVisitor(org.objectweb.asm.Opcodes.ASM9) {
                    @Override
                    public org.objectweb.asm.MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                        if ("skipLightSources".equals(name)) {
                            return new org.objectweb.asm.MethodVisitor(org.objectweb.asm.Opcodes.ASM9) {
                                @Override
                                public org.objectweb.asm.AnnotationVisitor visitAnnotation(String desc, boolean visible) {
                                    annotations.add(desc);
                                    return null;
                                }
                            };
                        }
                        return null;
                    }
                }, 0);
                assertTrue(annotations.contains("Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;"),
                        mixin + " must use @WrapOperation for mod compatibility");
                assertFalse(annotations.contains("Lorg/spongepowered/asm/mixin/injection/Redirect;"),
                        mixin + " must not use @Redirect");
            }
        }
    }

    @Test
    void concurrentLightQueueHasDirtyPositionsTracksAddRemoveAndClear() {
        StarLightInterface.ConcurrentLightQueue queue = new StarLightInterface.ConcurrentLightQueue(null);
        assertFalse(queue.hasDirtyPositions());

        ChunkPos cp1 = new ChunkPos(1, 2);
        ChunkPos cp2 = new ChunkPos(3, 4);
        queue.queueBlockChange(cp1.getBlockAt(0, 64, 0));
        assertTrue(queue.hasDirtyPositions());

        queue.queueBlockChange(cp2.getBlockAt(0, 64, 0));
        assertTrue(queue.hasDirtyPositions());

        queue.removeChunk(cp1);
        assertTrue(queue.hasDirtyPositions());

        queue.removeChunk(cp2);
        assertFalse(queue.hasDirtyPositions());

        queue.queueBlockChange(cp1.getBlockAt(0, 64, 0));
        assertTrue(queue.hasDirtyPositions());
        queue.clearAll();
        assertFalse(queue.hasDirtyPositions());
    }
}
