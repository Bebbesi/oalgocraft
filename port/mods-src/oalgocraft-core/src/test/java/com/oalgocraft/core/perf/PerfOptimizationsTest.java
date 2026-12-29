package com.oalgocraft.core.perf;

import static org.junit.jupiter.api.Assertions.*;

import com.google.gson.JsonPrimitive;
import com.mojang.datafixers.DSL;
import com.mojang.datafixers.DataFixer;
import com.mojang.datafixers.DataFixerBuilder;
import com.mojang.datafixers.schemas.Schema;
import com.mojang.serialization.Dynamic;
import com.mojang.serialization.JsonOps;
import com.oalgocraft.core.mixin.VoxelShapeAccessor;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.resources.Identifier;
import net.minecraft.util.datafix.DataFixers;
import net.minecraft.util.filefix.FileFixerUpper;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.level.biome.Climate;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

class PerfOptimizationsTest {
    @AfterEach
    void tearDown() {
        BlockStateCacheDedup.clearAfterBoot();
        ValueInterner.beginResourceReloadWindow();
        LazyDataFixer.clearSoftCache();
    }

    @Test
    void lazyDataFixerSkipsBuildOnSameOrNewerVersionAndRebuildsSoftlyOnLegacy() {
        LazyDataFixer.resetForTests();
        AtomicInteger builds = new AtomicInteger();

        DataFixerBuilder.Result emptyResult = new DataFixerBuilder(4700).build();
        DSL.TypeReference typeRef = () -> "test_type";
        DataFixerBuilder realBuilder = new DataFixerBuilder(4700);
        Schema s100 = realBuilder.addSchema(100, (version, parent) -> new Schema(version, parent) {
            @Override
            public Map<String, java.util.function.Supplier<com.mojang.datafixers.types.templates.TypeTemplate>>
                    registerEntities(Schema schema) {
                return Map.of();
            }

            @Override
            public Map<String, java.util.function.Supplier<com.mojang.datafixers.types.templates.TypeTemplate>>
                    registerBlockEntities(Schema schema) {
                return Map.of();
            }

            @Override
            public void registerTypes(
                    Schema schema,
                    Map<String, java.util.function.Supplier<com.mojang.datafixers.types.templates.TypeTemplate>> entityTypes,
                    Map<String, java.util.function.Supplier<com.mojang.datafixers.types.templates.TypeTemplate>> blockEntityTypes) {
                schema.registerType(true, typeRef, DSL::remainder);
            }
        });
        realBuilder.addFixer(new com.mojang.datafixers.DataFix(s100, false) {
            @Override
            protected com.mojang.datafixers.TypeRewriteRule makeRule() {
                return com.mojang.datafixers.TypeRewriteRule.nop();
            }
        });
        LazyDataFixer.BuiltFixers fakeReal = new LazyDataFixer.BuiltFixers(
                realBuilder.build(),
                new FileFixerUpper(emptyResult, List.of(), 4700));

        DataFixer proxy = LazyDataFixer.getProxyDataFixer(() -> {
            builds.incrementAndGet();
            return fakeReal;
        });
        FileFixerUpper fileProxy = LazyDataFixer.getProxyFileFixer(emptyResult, 4700, () -> {
            builds.incrementAndGet();
            return fakeReal;
        });

        Dynamic<?> sample = new Dynamic<>(JsonOps.INSTANCE, new JsonPrimitive("ok"));

        // Current-version update must fast-path without materializing DFU.
        assertSame(sample, proxy.update(typeRef, sample, 4700, 4700));
        assertSame(sample, proxy.update(typeRef, sample, 4800, 4700));
        assertFalse(fileProxy.requiresFileFixing(4700));
        assertFalse(fileProxy.requiresFileFixing(4800));
        assertEquals(0, builds.get());
        assertFalse(LazyDataFixer.isMaterialized());

        // Legacy version must materialize DFU on demand and reuse soft cache.
        assertTrue(fileProxy.requiresFileFixing(3955));
        assertEquals(1, builds.get());
        assertTrue(LazyDataFixer.isMaterialized());
        assertTrue(fileProxy.requiresFileFixing(3955));
        assertEquals(1, builds.get());

        // Clearing soft cache simulates GC reclamation; next legacy call rebuilds cleanly.
        LazyDataFixer.clearSoftCache();
        assertFalse(LazyDataFixer.isMaterialized());
        Dynamic<?> migrated = proxy.update(typeRef, sample, 100, 4700);
        assertEquals(sample.getValue(), migrated.getValue());
        assertEquals(2, builds.get());
        assertTrue(LazyDataFixer.isMaterialized());
    }

    @Test
    void realDataFixersMixinReturnsLazyProxyAndBuildsVanillaSchemasOnDemand() throws Exception {
        LazyDataFixer.resetForTests();
        DataFixer fixer = DataFixers.getDataFixer();
        assertNotNull(fixer);
        CompletableFuture<?> opt = DataFixers.optimize(Set.of(() -> "dummy"));
        assertTrue(opt.isDone());
        FileFixerUpper fileFixer = DataFixers.getFileFixer();
        assertNotNull(fileFixer);
        int currentVersion = LazyDataFixer.currentDataVersionSafe();
        assertTrue(currentVersion > 0);
        assertFalse(fileFixer.requiresFileFixing(currentVersion));
        assertFalse(LazyDataFixer.isMaterialized(), "MC 26.4 fast-path must not materialize DFU");

        // Trigger real vanilla DataFixers.addFixers(...) lazily on a legacy schema lookup.
        Schema legacy = fixer.getSchema(com.mojang.datafixers.DataFixUtils.makeKey(currentVersion));
        assertNotNull(legacy);
        assertTrue(LazyDataFixer.isMaterialized());
        LazyDataFixer.clearSoftCache();
        assertFalse(LazyDataFixer.isMaterialized());

        // Verify BlockStateCacheDedupMixin initialized all 5 VarHandles cleanly on MC 26.4 BlockStateBase.
        Class<?> bsb = net.minecraft.world.level.block.state.BlockBehaviour.BlockStateBase.class;
        var cacheField = bsb.getDeclaredField("OALGOCRAFT$CACHE_FIELD");
        cacheField.setAccessible(true);
        assertNotNull(cacheField.get(null), "BlockStateCacheDedupMixin VarHandle must bind to MC 26.4 BlockStateBase.cache");
    }

    @Test
    void blockStateCacheDedupCanonicalizesShapesFaceArraysAndCacheWrappers() {
        BlockStateCacheDedup.clearAfterBoot();

        VoxelShape slabA = Shapes.box(0.0, 0.0, 0.0, 1.0, 0.5, 1.0);
        VoxelShape slabB = Shapes.box(0.0, 0.0, 0.0, 1.0, 0.5, 1.0);
        VoxelShape quarter = Shapes.box(0.0, 0.0, 0.0, 1.0, 0.25, 1.0);
        assertNotSame(slabA, slabB);

        VoxelShape canonA = BlockStateCacheDedup.internShape(
                slabA, ((VoxelShapeAccessor) slabA).oalgocraft$getShape());
        VoxelShape canonB = BlockStateCacheDedup.internShape(
                slabB, ((VoxelShapeAccessor) slabB).oalgocraft$getShape());
        VoxelShape canonQ = BlockStateCacheDedup.internShape(
                quarter, ((VoxelShapeAccessor) quarter).oalgocraft$getShape());

        assertSame(canonA, canonB);
        assertNotSame(canonA, canonQ);

        VoxelShape[] faces1 = new VoxelShape[] {canonA, canonA, canonQ, canonQ, canonA, canonA};
        VoxelShape[] faces2 = new VoxelShape[] {canonB, canonA, canonQ, canonQ, canonA, canonB};
        VoxelShape[] facesDiff = new VoxelShape[] {canonQ, canonA, canonQ, canonQ, canonA, canonA};
        assertSame(BlockStateCacheDedup.internFaceArray(faces1), BlockStateCacheDedup.internFaceArray(faces2));
        assertNotSame(BlockStateCacheDedup.internFaceArray(faces1), BlockStateCacheDedup.internFaceArray(facesDiff));

        Object cache1 = new Object();
        Object cache2 = new Object();
        Object cacheDiff = new Object();
        boolean[] sturdy1 = new boolean[] {true, false, true};
        boolean[] sturdy2 = new boolean[] {true, false, true};
        boolean[] sturdyDiff = new boolean[] {false, false, true};

        Object c1 = BlockStateCacheDedup.internCache(cache1, canonA, false, sturdy1, false);
        Object c2 = BlockStateCacheDedup.internCache(cache2, canonB, false, sturdy2, false);
        Object c3 = BlockStateCacheDedup.internCache(cacheDiff, canonA, false, sturdyDiff, false);
        assertSame(c1, c2);
        assertNotSame(c1, c3);
        assertTrue(BlockStateCacheDedup.totalPoolEntries() > 0);

        BlockStateCacheDedup.clearAfterBoot();
        assertEquals(0, BlockStateCacheDedup.totalPoolEntries());
        assertEquals(0, BlockStateCacheDedup.liveThreadCacheRefCountForTest());
    }

    @Test
    void blockStateCacheDedupReleasesWorkerThreadCachesOnClearAfterBoot() throws Exception {
        BlockStateCacheDedup.clearAfterBoot();
        VoxelShape slabA = Shapes.box(0.0, 0.0, 0.0, 1.0, 0.5, 1.0);
        VoxelShape slabB = Shapes.box(0.0, 0.0, 0.0, 1.0, 0.5, 1.0);
        Thread worker = new Thread(() -> {
            BlockStateCacheDedup.internShape(slabA, ((VoxelShapeAccessor) slabA).oalgocraft$getShape());
            BlockStateCacheDedup.internShape(slabB, ((VoxelShapeAccessor) slabB).oalgocraft$getShape());
        });
        worker.start();
        worker.join();
        assertTrue(BlockStateCacheDedup.liveThreadCacheRefCountForTest() >= 1);

        BlockStateCacheDedup.clearAfterBoot();
        assertEquals(0, BlockStateCacheDedup.totalPoolEntries());
        assertEquals(0, BlockStateCacheDedup.liveThreadCacheRefCountForTest());

        // Subsequent intern calls after boot clear must remain safe and allocate fresh caches.
        VoxelShape canon = BlockStateCacheDedup.internShape(slabA, ((VoxelShapeAccessor) slabA).oalgocraft$getShape());
        assertNotNull(canon);
        BlockStateCacheDedup.clearAfterBoot();
        assertEquals(0, BlockStateCacheDedup.liveThreadCacheRefCountForTest());

        // A long-lived worker thread reused across multiple clearAfterBoot() generations must
        // re-register itself so subsequent clears release its ThreadCache maps too.
        var pool = java.util.concurrent.Executors.newSingleThreadExecutor();
        try {
            pool.submit(() -> BlockStateCacheDedup.internShape(
                    slabA, ((VoxelShapeAccessor) slabA).oalgocraft$getShape())).get();
            assertTrue(BlockStateCacheDedup.liveThreadCacheRefCountForTest() >= 1);
            BlockStateCacheDedup.clearAfterBoot();
            assertEquals(0, BlockStateCacheDedup.liveThreadCacheRefCountForTest());

            pool.submit(() -> BlockStateCacheDedup.internShape(
                    slabB, ((VoxelShapeAccessor) slabB).oalgocraft$getShape())).get();
            assertTrue(BlockStateCacheDedup.liveThreadCacheRefCountForTest() >= 1);
            BlockStateCacheDedup.clearAfterBoot();
            assertEquals(0, BlockStateCacheDedup.liveThreadCacheRefCountForTest());

            // Concurrent clearAfterBoot() racing against internCache() / internFaceArray() must never NPE.
            java.util.concurrent.atomic.AtomicBoolean stop = new java.util.concurrent.atomic.AtomicBoolean();
            java.util.concurrent.atomic.AtomicReference<Throwable> err = new java.util.concurrent.atomic.AtomicReference<>();
            boolean[] sturdy = new boolean[18];
            sturdy[0] = true;
            VoxelShape[] faces = new VoxelShape[] {slabA, Shapes.empty(), Shapes.block(), slabA, Shapes.empty(), Shapes.block()};
            var workerFuture = pool.submit(() -> {
                try {
                    for (int i = 0; i < 4000 && !stop.get(); i++) {
                        BlockStateCacheDedup.internCache(new Object(), slabA, false, sturdy, false);
                        BlockStateCacheDedup.internFaceArray(faces);
                    }
                } catch (Throwable t) {
                    err.compareAndSet(null, t);
                }
            });
            for (int c = 0; c < 40 && !workerFuture.isDone(); c++) {
                BlockStateCacheDedup.clearAfterBoot();
                Thread.yield();
            }
            stop.set(true);
            workerFuture.get();
            assertNull(err.get(), () -> "Concurrent clearAfterBoot raced with ThreadCache: " + err.get());
            BlockStateCacheDedup.clearAfterBoot();
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void valueInternerDeduplicatesIdentifiersClimateParametersAndAttributeSuppliers() {
        ValueInterner.beginResourceReloadWindow();
        Identifier id1 = Identifier.fromNamespaceAndPath(new String("minecraft"), new String("stone_brick_test"));
        Identifier id2 = Identifier.fromNamespaceAndPath(new String("minecraft"), new String("stone_brick_test"));
        assertSame(id1, id2);
        assertSame(id1.getNamespace(), id2.getNamespace());
        assertSame(id1.getPath(), id2.getPath());

        ValueInterner.clearBootTables();
        assertEquals(0, ValueInterner.bootTableEntries());
        // Namespace stays interned even after boot tables are cleared.
        Identifier id3 = Identifier.fromNamespaceAndPath(new String("minecraft"), new String("post_boot_a"));
        Identifier id4 = Identifier.fromNamespaceAndPath(new String("minecraft"), new String("post_boot_b"));
        assertSame(id3.getNamespace(), id4.getNamespace());

        Climate.Parameter p1 = Climate.Parameter.span(0.125f, 0.75f);
        Climate.Parameter p2 = Climate.Parameter.span(0.125f, 0.75f);
        Climate.Parameter p3 = Climate.Parameter.span(0.125f, 0.80f);
        assertSame(p1, p2);
        assertNotSame(p1, p3);

        AttributeSupplier sup1 = AttributeSupplier.builder()
                .add(Attributes.MAX_HEALTH, 20.0)
                .add(Attributes.MOVEMENT_SPEED, 0.25)
                .build();
        AttributeSupplier sup2 = AttributeSupplier.builder()
                .add(Attributes.MAX_HEALTH, 20.0)
                .add(Attributes.MOVEMENT_SPEED, 0.25)
                .build();
        AttributeSupplier supDiff = AttributeSupplier.builder()
                .add(Attributes.MAX_HEALTH, 40.0)
                .add(Attributes.MOVEMENT_SPEED, 0.25)
                .build();
        assertSame(sup1, sup2);
        assertNotSame(sup1, supDiff);
    }

    @Test
    void mixinCacheCleanerPrunesDeadEntriesWhilePreservingObjectAndMixins() throws Exception {
        Object objectSentinel = new Object();
        Object mixinEntry = "MIXIN";
        Object targetEntry = "TARGET";
        Object deadEntry1 = "DEAD1";
        Object deadEntry2 = "DEAD2";

        Map<String, Object> fakeCache = new HashMap<>();
        fakeCache.put("java/lang/Object", objectSentinel);
        fakeCache.put("com/example/MyMixin", mixinEntry);
        fakeCache.put("net/minecraft/Target", targetEntry);
        fakeCache.put("com/google/common/Unused1", deadEntry1);
        fakeCache.put("com/google/common/Unused2", deadEntry2);

        MixinCacheCleaner.PruneResult res = MixinCacheCleaner.pruneMap(
                fakeCache,
                objectSentinel,
                val -> val == mixinEntry || val == targetEntry);

        assertEquals(5, res.before());
        assertEquals(2, res.removed());
        assertEquals(3, res.kept());
        assertTrue(fakeCache.containsKey("java/lang/Object"));
        assertTrue(fakeCache.containsKey("com/example/MyMixin"));
        assertTrue(fakeCache.containsKey("net/minecraft/Target"));
        assertFalse(fakeCache.containsKey("com/google/common/Unused1"));
        assertFalse(fakeCache.containsKey("com/google/common/Unused2"));

        // Verify reflective inspection succeeds cleanly against live SpongeMixin ClassInfo.
        Class<?> realClassInfo = Class.forName("org.spongepowered.asm.mixin.transformer.ClassInfo");
        MixinCacheCleaner.PruneResult liveRes = MixinCacheCleaner.pruneClassInfoCacheReflective(realClassInfo);
        assertTrue(liveRes.kept() >= 1, "java/lang/Object sentinel must always be preserved");
    }
}
