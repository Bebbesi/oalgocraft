package com.oalgocraft.core.worldgen.fast;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.mojang.datafixers.DataFixer;
import com.mojang.datafixers.util.Pair;
import com.mojang.serialization.MapCodec;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Random;
import java.util.concurrent.Executor;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.stream.Stream;
import net.minecraft.core.Holder;
import net.minecraft.core.QuartPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.BiomeSource;
import net.minecraft.world.level.biome.Climate;
import net.minecraft.world.level.biome.NoiseBiomeResolver;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.entity.ChunkStatusUpdateListener;
import net.minecraft.world.level.levelgen.densityfunction.DensityBuffer;
import net.minecraft.world.level.levelgen.densityfunction.DensitySampler;
import net.minecraft.world.level.levelgen.densityfunction.DensityVolume;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;
import net.minecraft.world.level.levelgen.structure.templatesystem.StructureTemplateManager;
import net.minecraft.world.level.storage.LevelStorageSource;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodNode;

class FastWorldgenParityTest {

    @Test
    void flatClimateTreeMatchesVanillaRTreeBitExactAcross5000Points() {
        Random rng = new Random(0xC0FFEE1234L);
        List<Pair<Climate.ParameterPoint, String>> entries = new ArrayList<>();
        for (int i = 0; i < 60; i++) {
            Climate.ParameterPoint pp = Climate.parameters(
                    randomSpan(rng),
                    randomSpan(rng),
                    randomSpan(rng),
                    randomSpan(rng),
                    randomSpan(rng),
                    randomSpan(rng),
                    (rng.nextFloat() - 0.5f) * 0.4f
            );
            entries.add(Pair.of(pp, "biome_" + i));
        }

        Climate.ParameterList<String> list = new Climate.ParameterList<>(entries);
        FlatClimateTree<String> flat = FlatClimateTree.copyOf(list);

        // Test 5,000 deterministic points (clustered + random) to verify tie-breaking parity
        for (int i = 0; i < 5000; i++) {
            long t = (long) ((rng.nextDouble() * 2.4 - 1.2) * 10000.0);
            long h = (long) ((rng.nextDouble() * 2.4 - 1.2) * 10000.0);
            long c = (long) ((rng.nextDouble() * 2.4 - 1.2) * 10000.0);
            long e = (long) ((rng.nextDouble() * 2.4 - 1.2) * 10000.0);
            long d = (long) ((rng.nextDouble() * 2.4 - 1.2) * 10000.0);
            long w = (long) ((rng.nextDouble() * 2.4 - 1.2) * 10000.0);
            Climate.TargetPoint tp = new Climate.TargetPoint(t, h, c, e, d, w);

            String expected = list.findValue(tp);
            String actual = flat.search(tp);
            assertEquals(expected, actual, "Mismatch at sample #" + i + " for " + tp);
        }
    }

    @Test
    void flatClimateTreeZeroDistanceShortCircuitMatchesVanillaBitExact() {
        Random rng = new Random(0x5EEDBEEFL);
        List<Pair<Climate.ParameterPoint, String>> entries = new ArrayList<>();
        for (int i = 0; i < 80; i++) {
            Climate.ParameterPoint pp = Climate.parameters(
                    randomSpan(rng),
                    randomSpan(rng),
                    randomSpan(rng),
                    randomSpan(rng),
                    randomSpan(rng),
                    randomSpan(rng),
                    0.0f // zero offset so interior hits yield exact 0 distance
            );
            entries.add(Pair.of(pp, "zero_biome_" + i));
        }

        Climate.ParameterList<String> list = new Climate.ParameterList<>(entries);
        FlatClimateTree<String> flat = FlatClimateTree.copyOf(list);

        // Simulate spatially coherent chunk-quart walks (many consecutive 0-distance hits)
        long t = 0, h = 0, c = 0, e = 0, d = 0, w = 0;
        for (int i = 0; i < 4000; i++) {
            if (i % 16 == 0) {
                t = (long) ((rng.nextDouble() * 2.0 - 1.0) * 10000.0);
                h = (long) ((rng.nextDouble() * 2.0 - 1.0) * 10000.0);
                c = (long) ((rng.nextDouble() * 2.0 - 1.0) * 10000.0);
                e = (long) ((rng.nextDouble() * 2.0 - 1.0) * 10000.0);
                d = (long) ((rng.nextDouble() * 2.0 - 1.0) * 10000.0);
                w = (long) ((rng.nextDouble() * 2.0 - 1.0) * 10000.0);
            } else {
                t += rng.nextInt(41) - 20;
                h += rng.nextInt(41) - 20;
                c += rng.nextInt(41) - 20;
                e += rng.nextInt(41) - 20;
                d += rng.nextInt(41) - 20;
                w += rng.nextInt(41) - 20;
            }
            Climate.TargetPoint tp = new Climate.TargetPoint(t, h, c, e, d, w);
            assertEquals(list.findValue(tp), flat.search(tp), "Mismatch on coherent sample #" + i);
        }
    }

    @Test
    void flatClimateTreeHandlesSingleLeaf() {
        Climate.ParameterPoint pp = Climate.parameters(0f, 0f, 0f, 0f, 0f, 0f, 0f);
        Climate.ParameterList<String> list = new Climate.ParameterList<>(List.of(Pair.of(pp, "only_biome")));
        FlatClimateTree<String> flat = FlatClimateTree.copyOf(list);
        Climate.TargetPoint tp = new Climate.TargetPoint(100, -200, 300, -400, 500, -600);
        assertEquals("only_biome", flat.search(tp));
    }

    @Test
    void flatClimateTreeDetectsInPlaceIndexSwapAndRebuildsAccurately() throws Exception {
        Climate.ParameterPoint p1 = Climate.parameters(-0.5f, 0f, 0f, 0f, 0f, 0f, 0f);
        Climate.ParameterPoint p2 = Climate.parameters(0.5f, 0f, 0f, 0f, 0f, 0f, 0f);
        Climate.ParameterList<String> listA = new Climate.ParameterList<>(List.of(
                Pair.of(p1, "biome_old_cold"),
                Pair.of(p2, "biome_old_warm")
        ));
        Climate.ParameterList<String> listB = new Climate.ParameterList<>(List.of(
                Pair.of(p1, "biome_injected_cold"),
                Pair.of(p2, "biome_injected_warm")
        ));

        Object oldIndex = FlatClimateTree.readIndex(listA);
        Object newIndex = FlatClimateTree.readIndex(listB);
        assertNotNull(oldIndex);
        assertNotNull(newIndex);
        assertFalse(oldIndex == newIndex);

        FlatClimateTree<String> cached = FlatClimateTree.copyOf(listA);
        assertTrue(cached.matchesSource(oldIndex), "Cached flat tree must match its original Climate.RTree");
        assertFalse(cached.matchesSource(newIndex), "In-place Climate.RTree swap must invalidate cached flat tree");
        assertFalse(cached.matchesSource(null), "Null index must never match a cached flat tree");

        Climate.TargetPoint coldPt = new Climate.TargetPoint(-5000, 0, 0, 0, 0, 0);
        Climate.TargetPoint warmPt = new Climate.TargetPoint(5000, 0, 0, 0, 0, 0);
        assertEquals("biome_old_cold", cached.search(coldPt));
        assertEquals("biome_old_warm", cached.search(warmPt));

        // Simulate Lithostitched swapping ParameterList.index in-place on listA
        java.lang.reflect.Field indexField = Climate.ParameterList.class.getDeclaredField("index");
        indexField.setAccessible(true);
        indexField.set(listA, newIndex);
        Object swapped = FlatClimateTree.readIndex(listA);
        assertFalse(cached.matchesSource(swapped), "Swapped index read via readIndex must invalidate cached tree");

        FlatClimateTree<String> rebuilt = FlatClimateTree.copyOfTree(swapped);
        assertTrue(rebuilt.matchesSource(swapped));
        assertEquals("biome_injected_cold", rebuilt.search(coldPt));
        assertEquals("biome_injected_warm", rebuilt.search(warmPt));
    }

    @Test
    void batchedClimateMatchesUnbatchedBitExactAndSamplesVolumeOncePerChannel() {
        AtomicInteger volumeCalls = new AtomicInteger();
        AtomicInteger pointCalls = new AtomicInteger();

        Climate.Sampler base = new Climate.Sampler(
                makeBound(1, volumeCalls, pointCalls),
                makeBound(2, volumeCalls, pointCalls),
                makeBound(3, volumeCalls, pointCalls),
                makeBound(4, volumeCalls, pointCalls),
                makeBound(5, volumeCalls, pointCalls),
                makeBound(6, volumeCalls, pointCalls)
        );

        int qx = 4;
        int qy = -16;
        int qz = 8;
        int sx = 4;
        int sy = 6;
        int sz = 4;
        Climate.Sampler batched = BatchedClimate.forChunk(base, qx, qy, qz, sx, sy, sz);

        // Query every single point inside the 4x6x4 quart grid twice
        for (int pass = 0; pass < 2; pass++) {
            for (int dx = 0; dx < sx; dx++) {
                for (int dy = 0; dy < sy; dy++) {
                    for (int dz = 0; dz < sz; dz++) {
                        int bx = QuartPos.toBlock(qx + dx);
                        int by = QuartPos.toBlock(qy + dy);
                        int bz = QuartPos.toBlock(qz + dz);
                        assertEquals(base.temperature().sampleValue(bx, by, bz), batched.temperature().sampleValue(bx, by, bz));
                        assertEquals(base.humidity().sampleValue(bx, by, bz), batched.humidity().sampleValue(bx, by, bz));
                        assertEquals(base.continentalness().sampleValue(bx, by, bz), batched.continentalness().sampleValue(bx, by, bz));
                        assertEquals(base.erosion().sampleValue(bx, by, bz), batched.erosion().sampleValue(bx, by, bz));
                        assertEquals(base.depth().sampleValue(bx, by, bz), batched.depth().sampleValue(bx, by, bz));
                        assertEquals(base.weirdness().sampleValue(bx, by, bz), batched.weirdness().sampleValue(bx, by, bz));
                    }
                }
            }
        }
        // Exactly 6 batch volume calls (1 per channel), 0 point calls for in-grid lookups!
        assertEquals(6, volumeCalls.get(), "Each of the 6 climate channels must evaluate sampleVolume exactly once");

        // Query a point outside the chunk volume -> must fall back cleanly with bit-exact value
        int outX = QuartPos.toBlock(qx + sx + 2);
        int outY = QuartPos.toBlock(qy);
        int outZ = QuartPos.toBlock(qz);
        int beforeFallback = pointCalls.get();
        assertEquals(base.temperature().sampleValue(outX, outY, outZ), batched.temperature().sampleValue(outX, outY, outZ));
        assertTrue(pointCalls.get() > beforeFallback, "Out-of-volume sample must fall back to point sampling");
    }

    @Test
    void batchedClimateAppliesToModdedSourceAndRespectsKillSwitch() {
        BiomeSource modded = new BiomeSource() {
            @Override
            protected MapCodec<? extends BiomeSource> codec() {
                return null;
            }

            @Override
            protected Stream<Holder<Biome>> collectPossibleBiomes() {
                return Stream.empty();
            }

            @Override
            public NoiseBiomeResolver createResolver(Climate.Sampler sampler) {
                return (x, y, z) -> null;
            }
        };

        String prev = System.getProperty(FastWorldgenConfig.PROP_BATCHED_CLIMATE);
        try {
            System.clearProperty(FastWorldgenConfig.PROP_BATCHED_CLIMATE);
            assertTrue(BatchedClimate.appliesTo(modded));
            assertFalse(BatchedClimate.appliesTo(null));

            System.setProperty(FastWorldgenConfig.PROP_BATCHED_CLIMATE, "false");
            assertFalse(BatchedClimate.appliesTo(modded));
        } finally {
            restoreProp(FastWorldgenConfig.PROP_BATCHED_CLIMATE, prev);
        }
    }

    @Test
    void serverChunkCacheFastMixinTargetMethodsExist() throws Exception {
        Class<?> scc = net.minecraft.server.level.ServerChunkCache.class;
        assertNotNull(scc.getDeclaredConstructor(
                ServerLevel.class,
                LevelStorageSource.LevelStorageAccess.class,
                DataFixer.class,
                StructureTemplateManager.class,
                Executor.class,
                ChunkGenerator.class,
                int.class,
                int.class,
                boolean.class,
                ChunkStatusUpdateListener.class));
        assertTrue(scc.getDeclaredMethod("getChunkNow", int.class, int.class).getReturnType()
                == net.minecraft.world.level.chunk.LevelChunk.class);
        assertTrue(scc.getDeclaredMethod(
                "storeInCache",
                long.class,
                net.minecraft.world.level.chunk.ChunkAccess.class,
                net.minecraft.world.level.chunk.status.ChunkStatus.class).getReturnType() == void.class);
    }

    @Test
    void worldgenFastMixinsHaveNoInlineConstructorInitializers() throws Exception {
        for (String mixinName : List.of("ServerChunkCacheFastMixin", "ClimateParameterListFastMixin")) {
            byte[] bytes;
            try (InputStream in = FastWorldgenParityTest.class.getResourceAsStream(
                    "/com/oalgocraft/core/mixin/" + mixinName + ".class")) {
                assertNotNull(in, mixinName + ".class must be on test classpath");
                bytes = in.readAllBytes();
            }
            ClassNode node = new ClassNode();
            new ClassReader(bytes).accept(node, 0);

            MethodNode ctor = null;
            for (MethodNode m : node.methods) {
                assertFalse("<clinit>".equals(m.name), mixinName + " must not define <clinit>");
                if ("<init>".equals(m.name)) {
                    ctor = m;
                }
            }
            assertNotNull(ctor, mixinName + " must have <init>");

            AbstractInsnNode lastReal = null;
            for (AbstractInsnNode insn = ctor.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                assertFalse(insn.getOpcode() == Opcodes.PUTFIELD,
                        mixinName + ".<init> must not inline-initialize instance fields");
                if (insn.getOpcode() >= 0) {
                    lastReal = insn;
                }
            }
            assertNotNull(lastReal);
            assertEquals(Opcodes.RETURN, lastReal.getOpcode());
            for (AbstractInsnNode prev = lastReal.getPrevious(); prev != null && prev.getOpcode() < 0; prev = prev.getPrevious()) {
                assertFalse(prev instanceof LineNumberNode,
                        mixinName + ": JDK 25 javac trailing LineNumberNode before RETURN breaks SpongeMixin Constructor.getRange()");
            }
        }
    }

    @Test
    void killSwitchesDefaultOnAndDisableCleanly() {
        for (String key : List.of(
                FastWorldgenConfig.PROP_FLAT_CLIMATE,
                FastWorldgenConfig.PROP_BATCHED_CLIMATE,
                FastWorldgenConfig.PROP_FAST_CHUNK_CACHE
        )) {
            String prev = System.getProperty(key);
            try {
                System.clearProperty(key);
                assertTrue(readFlag(key));
                System.setProperty(key, "false");
                assertFalse(readFlag(key));
                System.setProperty(key, "0");
                assertFalse(readFlag(key));
                System.setProperty(key, "true");
                assertTrue(readFlag(key));
            } finally {
                restoreProp(key, prev);
            }
        }
    }

    private static boolean readFlag(String key) {
        return switch (key) {
            case FastWorldgenConfig.PROP_FLAT_CLIMATE -> FastWorldgenConfig.isFlatClimateEnabled();
            case FastWorldgenConfig.PROP_BATCHED_CLIMATE -> FastWorldgenConfig.isBatchedClimateEnabled();
            case FastWorldgenConfig.PROP_FAST_CHUNK_CACHE -> FastWorldgenConfig.isFastChunkCacheEnabled();
            default -> throw new IllegalArgumentException(key);
        };
    }

    private static void restoreProp(String key, String prev) {
        if (prev == null) {
            System.clearProperty(key);
        } else {
            System.setProperty(key, prev);
        }
    }

    private static Climate.Parameter randomSpan(Random rng) {
        float a = (rng.nextFloat() * 2.0f) - 1.0f;
        float b = (rng.nextFloat() * 2.0f) - 1.0f;
        return Climate.Parameter.span(Math.min(a, b), Math.max(a, b));
    }

    private static DensitySampler.Bound makeBound(int seed, AtomicInteger volumeCalls, AtomicInteger pointCalls) {
        DensitySampler sampler = new DensitySampler() {
            private float formula(int x, int y, int z) {
                return (float) Math.sin(x * 0.031 * seed + y * 0.017 - z * 0.023 * seed);
            }

            @Override
            public float sampleValue(SamplerContext context, int x, int y, int z) {
                pointCalls.incrementAndGet();
                return formula(x, y, z);
            }

            @Override
            public void sampleVolume(SamplerContext context, DensityBuffer out, DensityVolume v) {
                volumeCalls.incrementAndGet();
                for (int ix = 0; ix < v.sizeX(); ix++) {
                    for (int iy = 0; iy < v.sizeY(); iy++) {
                        for (int iz = 0; iz < v.sizeZ(); iz++) {
                            int bx = v.blockX(ix);
                            int by = v.blockY(iy);
                            int bz = v.blockZ(iz);
                            int idx = v.indexOfBlock(bx, by, bz);
                            out.set(idx, formula(bx, by, bz));
                        }
                    }
                }
            }
        };
        return new DensitySampler.Bound(sampler, SamplerContext.EMPTY_UNCACHED);
    }
}
