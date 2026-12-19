package com.oalgocraft.core.resources;

import com.google.common.cache.CacheBuilder;
import com.mojang.datafixers.DSL;
import com.mojang.datafixers.DataFixer;
import com.mojang.datafixers.schemas.Schema;
import com.mojang.serialization.Dynamic;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderGetter;
import net.minecraft.core.HolderSet;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.NbtOps;
import net.minecraft.nbt.Tag;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.tags.TagKey;
import net.minecraft.util.datafix.DataFixTypes;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.levelgen.structure.templatesystem.StructureTemplate;
import net.minecraft.world.level.levelgen.structure.templatesystem.StructureTemplateManager;
import net.minecraft.world.level.levelgen.structure.templatesystem.loader.TemplateSource;
import net.minecraft.world.level.storage.LevelStorageSource;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.junit.jupiter.api.io.TempDir;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ForkJoinPool;
import java.util.concurrent.ForkJoinWorkerThread;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Function;
import java.util.stream.Stream;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNotSame;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class StructureTemplateLoadingTest {
    @TempDir
    Path tempDir;

    private final List<LevelStorageSource.LevelStorageAccess> openAccesses = new ArrayList<>();

    @AfterEach
    void closeAccesses() throws Exception {
        for (LevelStorageSource.LevelStorageAccess access : openAccesses) {
            access.close();
        }
        openAccesses.clear();
    }

    private static final HolderGetter<Block> EMPTY_BLOCKS = new HolderGetter<>() {
        @Override
        public Optional<Holder.Reference<Block>> get(ResourceKey<Block> resourceKey) {
            return Optional.empty();
        }

        @Override
        public Optional<HolderSet.Named<Block>> get(TagKey<Block> tagKey) {
            return Optional.empty();
        }
    };

    private static final DataFixer NOOP_FIXER = new DataFixer() {
        @Override
        public <T> Dynamic<T> update(DSL.TypeReference type, Dynamic<T> input, int version, int newVersion) {
            return input;
        }

        @Override
        public Schema getSchema(int key) {
            return null;
        }
    };

    private StructureTemplateManager newManagerWithGuavaCache(
            String worldName,
            Function<Identifier, Optional<StructureTemplate>> loader
    ) throws Exception {
        LevelStorageSource.LevelStorageAccess access =
                LevelStorageSource.createDefault(tempDir).createAccess(worldName);
        openAccesses.add(access);
        StructureTemplateManager mgr = new StructureTemplateManager(
                ResourceManager.Empty.INSTANCE,
                access,
                NOOP_FIXER,
                EMPTY_BLOCKS
        );
        // Mirror Integrated API's StructureTemplateCacheExpiryMixin (4 default segments, soft values, expiry).
        Map<Identifier, Optional<StructureTemplate>> guavaMap = CacheBuilder.newBuilder()
                .concurrencyLevel(4)
                .expireAfterAccess(5, TimeUnit.MINUTES)
                .softValues()
                .<Identifier, Optional<StructureTemplate>>build()
                .asMap();
        Field repoField = StructureTemplateManager.class.getDeclaredField("structureRepository");
        repoField.setAccessible(true);
        repoField.set(mgr, guavaMap);

        TemplateSource customSource = new TemplateSource(NOOP_FIXER, EMPTY_BLOCKS) {
            @Override
            public Optional<StructureTemplate> load(Identifier id) {
                return loader.apply(id);
            }

            @Override
            public Stream<Identifier> list() {
                return Stream.empty();
            }
        };
        Field sourcesField = StructureTemplateManager.class.getDeclaredField("sources");
        sourcesField.setAccessible(true);
        sourcesField.set(mgr, List.of(customSource));
        return mgr;
    }

    @Test
    void mixinsAppliedToStructureTemplateManagerAndDataFixTypes() throws Exception {
        assertNotNull(StructureTemplateManager.class.getDeclaredField("oalgocraft$invalidationEpoch"));
        boolean hasDfuHandler = Arrays.stream(DataFixTypes.class.getDeclaredMethods())
                .map(Method::getName)
                .anyMatch(name -> name.contains("offloadColdDfuFromForkJoin"));
        assertTrue(hasDfuHandler, "Expected DataFixTypesMixin handler on DataFixTypes");
    }

    @Test
    @Timeout(5)
    void realManagerLoadsWithoutHoldingSegmentLocksAndRespectsReloadAndRemove() throws Exception {
        Identifier blockedId = Identifier.fromNamespaceAndPath("test", "blocked");
        Identifier missingId = Identifier.fromNamespaceAndPath("test", "missing");
        Identifier raceId = Identifier.fromNamespaceAndPath("test", "race");
        Identifier reloadId = Identifier.fromNamespaceAndPath("test", "reload_target");
        Identifier removeId = Identifier.fromNamespaceAndPath("test", "remove_target");

        CountDownLatch enteredBlocked = new CountDownLatch(1);
        CountDownLatch releaseBlocked = new CountDownLatch(1);
        CountDownLatch enteredReload = new CountDownLatch(1);
        CountDownLatch releaseReload = new CountDownLatch(1);
        CountDownLatch enteredRemove = new CountDownLatch(1);
        CountDownLatch releaseRemove = new CountDownLatch(1);
        CountDownLatch raceGate = new CountDownLatch(1);
        AtomicInteger missingLoads = new AtomicInteger();
        AtomicInteger reloadLoads = new AtomicInteger();
        AtomicInteger removeLoads = new AtomicInteger();

        StructureTemplateManager mgr = newManagerWithGuavaCache("w_parity", id -> {
            if (id.equals(blockedId)) {
                enteredBlocked.countDown();
                awaitQuietly(releaseBlocked);
                return Optional.of(new StructureTemplate());
            }
            if (id.equals(missingId)) {
                missingLoads.incrementAndGet();
                return Optional.empty();
            }
            if (id.equals(raceId)) {
                awaitQuietly(raceGate);
                return Optional.of(new StructureTemplate());
            }
            if (id.equals(reloadId)) {
                if (reloadLoads.incrementAndGet() == 1) {
                    enteredReload.countDown();
                    awaitQuietly(releaseReload);
                }
                return Optional.of(new StructureTemplate());
            }
            if (id.equals(removeId)) {
                if (removeLoads.incrementAndGet() == 1) {
                    enteredRemove.countDown();
                    awaitQuietly(releaseRemove);
                }
                return Optional.of(new StructureTemplate());
            }
            return Optional.of(new StructureTemplate());
        });

        ExecutorService pool = Executors.newCachedThreadPool();
        try {
            // 1. Holding blockedId mid-load must NOT block loading 32 other IDs across all 4 Guava segments.
            Future<Optional<StructureTemplate>> blockedFut = pool.submit(() -> mgr.get(blockedId));
            assertTrue(enteredBlocked.await(2, TimeUnit.SECONDS));
            for (int i = 0; i < 32; i++) {
                assertTrue(mgr.get(Identifier.fromNamespaceAndPath("test", "other_" + i)).isPresent());
            }
            releaseBlocked.countDown();
            assertTrue(blockedFut.get(2, TimeUnit.SECONDS).isPresent());

            // 2. Missing template caches Optional.empty() (only 1 load).
            assertTrue(mgr.get(missingId).isEmpty());
            assertTrue(mgr.get(missingId).isEmpty());
            assertEquals(1, missingLoads.get());

            // 3. Concurrent miss race returns the single canonical winning Optional instance.
            List<Future<Optional<StructureTemplate>>> racers = new ArrayList<>();
            for (int i = 0; i < 8; i++) {
                racers.add(pool.submit(() -> mgr.get(raceId)));
            }
            raceGate.countDown();
            Optional<StructureTemplate> winner = racers.get(0).get(2, TimeUnit.SECONDS);
            assertTrue(winner.isPresent());
            for (Future<Optional<StructureTemplate>> f : racers) {
                assertSame(winner, f.get(2, TimeUnit.SECONDS));
            }

            // 4. Concurrent onResourceManagerReload during a miss prevents caching the stale template.
            Future<Optional<StructureTemplate>> staleFut = pool.submit(() -> mgr.get(reloadId));
            assertTrue(enteredReload.await(2, TimeUnit.SECONDS));
            mgr.onResourceManagerReload(ResourceManager.Empty.INSTANCE);
            releaseReload.countDown();
            Optional<StructureTemplate> stale = staleFut.get(2, TimeUnit.SECONDS);
            assertTrue(stale.isPresent());
            Optional<StructureTemplate> fresh = mgr.get(reloadId);
            assertTrue(fresh.isPresent());
            assertNotSame(stale.get(), fresh.get());
            assertEquals(2, reloadLoads.get());

            // 5. Concurrent remove during a miss prevents re-inserting the removed template.
            Future<Optional<StructureTemplate>> remFut = pool.submit(() -> mgr.get(removeId));
            assertTrue(enteredRemove.await(2, TimeUnit.SECONDS));
            mgr.remove(removeId);
            releaseRemove.countDown();
            assertTrue(remFut.get(2, TimeUnit.SECONDS).isPresent());
            assertTrue(mgr.get(removeId).isPresent());
            assertEquals(2, removeLoads.get());
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    @Timeout(5)
    void forkJoinPool8WorkersNoDeadlockUnderGuavaLocalCacheAndHelpAsyncBlocker() throws Exception {
        ForkJoinPool pool = new ForkJoinPool(8);
        Map<Integer, CompletableFuture<Void>> pendingRewrites = new ConcurrentHashMap<>();
        Set<Integer> completedRewrites = ConcurrentHashMap.newKeySet();
        AtomicReference<StructureTemplateManager> mgrRef = new AtomicReference<>();

        StructureTemplateManager mgr = newManagerWithGuavaCache("w_fjp", id -> {
            int bucket = Math.abs(id.getPath().hashCode()) % 4;
            if (!completedRewrites.contains(bucket)) {
                AtomicReference<CompletableFuture<Void>> owned = new AtomicReference<>();
                CompletableFuture<Void> pending = pendingRewrites.computeIfAbsent(bucket, k -> {
                    CompletableFuture<Void> f = new CompletableFuture<>();
                    owned.set(f);
                    return f;
                });
                if (owned.get() != null) {
                    try {
                        // Enqueue an unrelated template fetch onto the same ForkJoinPool and force
                        // a brief yield so peer workers hit pending.join() -> helpAsyncBlocker().
                        Identifier buddy = Identifier.fromNamespaceAndPath("test", "buddy_" + bucket);
                        CompletableFuture.supplyAsync(() -> mgrRef.get().get(buddy), pool);
                        Thread.sleep(15);
                    } catch (InterruptedException ignored) {
                        Thread.currentThread().interrupt();
                    } finally {
                        completedRewrites.add(bucket);
                        pending.complete(null);
                        pendingRewrites.remove(bucket);
                    }
                } else {
                    pending.join();
                }
            }
            return Optional.of(new StructureTemplate());
        });
        mgrRef.set(mgr);

        try {
            List<CompletableFuture<Optional<StructureTemplate>>> tasks = new ArrayList<>();
            for (int i = 0; i < 64; i++) {
                Identifier id = Identifier.fromNamespaceAndPath("test", "tpl_" + (i % 32));
                tasks.add(CompletableFuture.supplyAsync(() -> mgr.get(id), pool));
            }
            CompletableFuture.allOf(tasks.toArray(CompletableFuture[]::new)).join();
            for (CompletableFuture<Optional<StructureTemplate>> task : tasks) {
                assertTrue(task.join().isPresent());
            }
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    @Timeout(5)
    void dataFixTypesOffloadsColdForkJoinCallsAndRunsWarmOrSameVersionInline() throws Exception {
        List<Thread> observedThreads = new ArrayList<>();
        DataFixer fixer = new DataFixer() {
            @Override
            public synchronized <T> Dynamic<T> update(DSL.TypeReference type, Dynamic<T> input, int v, int nv) {
                observedThreads.add(Thread.currentThread());
                return input;
            }

            @Override
            public Schema getSchema(int key) {
                return null;
            }
        };

        ForkJoinPool pool = new ForkJoinPool(4);
        try {
            Dynamic<Tag> dyn = new Dynamic<>(NbtOps.INSTANCE, new CompoundTag());

            // 1. Cold call on ForkJoinWorkerThread -> offloaded to OalgoCraft-DFU-Compiler.
            pool.submit(() -> DataFixTypes.STRUCTURE.update(fixer, dyn, 100, 200)).get();
            assertEquals(1, observedThreads.size());
            assertFalse(observedThreads.get(0) instanceof ForkJoinWorkerThread);
            assertEquals("OalgoCraft-DFU-Compiler", observedThreads.get(0).getName());

            // 2. Warm call with same (STRUCTURE, 100, 200) -> inline on ForkJoinWorkerThread.
            pool.submit(() -> DataFixTypes.STRUCTURE.update(fixer, dyn, 100, 200)).get();
            assertEquals(2, observedThreads.size());
            assertTrue(observedThreads.get(1) instanceof ForkJoinWorkerThread);

            // 3. Same or newer version -> inline on ForkJoinWorkerThread even if never seen before.
            pool.submit(() -> DataFixTypes.STRUCTURE.update(fixer, dyn, 200, 200)).get();
            pool.submit(() -> DataFixTypes.STRUCTURE.update(fixer, dyn, 300, 200)).get();
            assertTrue(observedThreads.get(2) instanceof ForkJoinWorkerThread);
            assertTrue(observedThreads.get(3) instanceof ForkJoinWorkerThread);

            // 4. Different DataFixTypes (CHUNK) is cold -> offloads once, then warm inline.
            pool.submit(() -> DataFixTypes.CHUNK.update(fixer, new CompoundTag(), 100, 200)).get();
            assertFalse(observedThreads.get(4) instanceof ForkJoinWorkerThread);
            pool.submit(() -> DataFixTypes.CHUNK.update(fixer, new CompoundTag(), 100, 200)).get();
            assertTrue(observedThreads.get(5) instanceof ForkJoinWorkerThread);

            // 5. Cold call on a plain (non-ForkJoin) thread runs inline and warms for ForkJoin callers.
            Thread plainCaller = Thread.currentThread();
            assertFalse(plainCaller instanceof ForkJoinWorkerThread);
            DataFixTypes.ENTITY_CHUNK.update(fixer, dyn, 100, 200);
            assertSame(plainCaller, observedThreads.get(6));
            pool.submit(() -> DataFixTypes.ENTITY_CHUNK.update(fixer, dyn, 100, 200)).get();
            assertTrue(observedThreads.get(7) instanceof ForkJoinWorkerThread);
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    @Timeout(5)
    void dataFixTypesNestedCallAndErrorPropagationDoNotDeadlockOrPoison() throws Exception {
        AtomicInteger attempts = new AtomicInteger();
        AtomicReference<DataFixer> fixerRef = new AtomicReference<>();
        AtomicInteger nestedDepth = new AtomicInteger();
        AtomicReference<String> thirdAttemptThread = new AtomicReference<>();

        DataFixer fixer = new DataFixer() {
            @Override
            public <T> Dynamic<T> update(DSL.TypeReference type, Dynamic<T> input, int v, int nv) {
                if (v == 111) {
                    int n = attempts.incrementAndGet();
                    if (n == 1) {
                        throw new IllegalStateException("boom-runtime");
                    }
                    if (n == 2) {
                        throw new AssertionError("boom-error");
                    }
                    thirdAttemptThread.set(Thread.currentThread().getName());
                    return input;
                }
                if (v == 222 && nestedDepth.incrementAndGet() == 1) {
                    DataFixTypes.ENTITY_CHUNK.update(
                            fixerRef.get(),
                            new Dynamic<>(NbtOps.INSTANCE, new CompoundTag()),
                            333,
                            400
                    );
                }
                return input;
            }

            @Override
            public Schema getSchema(int key) {
                return null;
            }
        };
        fixerRef.set(fixer);

        ForkJoinPool pool = new ForkJoinPool(2);
        try {
            Dynamic<Tag> dyn = new Dynamic<>(NbtOps.INSTANCE, new CompoundTag());

            // Capture directly inside the ForkJoinWorkerThread so ForkJoinTask.getThrowableException
            // cross-thread exception cloning does not obscure the exact instance rethrown by our helper.
            AtomicReference<Throwable> thrown1 = new AtomicReference<>();
            pool.submit(() -> {
                try {
                    DataFixTypes.STRUCTURE.update(fixer, dyn, 111, 400);
                } catch (Throwable t) {
                    thrown1.set(t);
                }
            }).get();
            assertTrue(thrown1.get() instanceof IllegalStateException);
            assertEquals("boom-runtime", thrown1.get().getMessage());

            // Error propagates verbatim and does NOT poison the executor.
            AtomicReference<Throwable> thrown2 = new AtomicReference<>();
            pool.submit(() -> {
                try {
                    DataFixTypes.STRUCTURE.update(fixer, dyn, 111, 400);
                } catch (Throwable t) {
                    thrown2.set(t);
                }
            }).get();
            assertTrue(thrown2.get() instanceof AssertionError);
            assertEquals("boom-error", thrown2.get().getMessage());

            // Third attempt succeeds and still runs on the DFU compiler thread (not warmed by failures).
            assertSame(dyn, pool.submit(() -> DataFixTypes.STRUCTURE.update(fixer, dyn, 111, 400)).get());
            assertEquals(3, attempts.get());
            assertEquals("OalgoCraft-DFU-Compiler", thirdAttemptThread.get());

            // Nested recursive DFU update inside DFU compiler executes inline without self-deadlock.
            assertSame(dyn, pool.submit(() -> DataFixTypes.STRUCTURE.update(fixer, dyn, 222, 400)).get());
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    @Timeout(5)
    void dataFixTypesForkJoinStressNeverRunsColdRewriteOnForkJoinThread() throws Exception {
        Set<Integer> compiled = ConcurrentHashMap.newKeySet();
        AtomicInteger coldOnForkJoin = new AtomicInteger();
        DataFixer fixer = new DataFixer() {
            @Override
            public <T> Dynamic<T> update(DSL.TypeReference type, Dynamic<T> input, int v, int nv) {
                if (compiled.add(v)) {
                    if (Thread.currentThread() instanceof ForkJoinWorkerThread) {
                        coldOnForkJoin.incrementAndGet();
                    }
                    try {
                        Thread.sleep(10);
                    } catch (InterruptedException ignored) {
                        Thread.currentThread().interrupt();
                    }
                }
                return input;
            }

            @Override
            public Schema getSchema(int key) {
                return null;
            }
        };

        ForkJoinPool pool = new ForkJoinPool(8);
        try {
            Dynamic<Tag> dyn = new Dynamic<>(NbtOps.INSTANCE, new CompoundTag());
            List<CompletableFuture<Dynamic<Tag>>> futures = new ArrayList<>();
            for (int i = 0; i < 64; i++) {
                int ver = 3000 + (i % 6);
                futures.add(CompletableFuture.supplyAsync(
                        () -> DataFixTypes.STRUCTURE.update(fixer, dyn, ver, 4780), pool
                ));
            }
            CompletableFuture.allOf(futures.toArray(CompletableFuture[]::new)).join();
            for (CompletableFuture<Dynamic<Tag>> f : futures) {
                assertSame(dyn, f.join());
            }
            assertEquals(0, coldOnForkJoin.get());
        } finally {
            pool.shutdownNow();
        }
    }

    private static void awaitQuietly(CountDownLatch latch) {
        try {
            latch.await(3, TimeUnit.SECONDS);
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        }
    }
}
