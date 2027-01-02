package com.oalgocraft.core.worldgen;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNotSame;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.mojang.serialization.MapCodec;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Random;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.util.BoundedFloatFunction;
import net.minecraft.util.CubicSpline;
import net.minecraft.util.Interval;
import net.minecraft.world.level.levelgen.densityfunction.DensityBuffer;
import net.minecraft.world.level.levelgen.densityfunction.DensityFunction;
import net.minecraft.world.level.levelgen.densityfunction.DensityFunctionCompiler;
import net.minecraft.world.level.levelgen.densityfunction.DensitySampler;
import net.minecraft.world.level.levelgen.densityfunction.DensityVolume;
import net.minecraft.world.level.levelgen.densityfunction.DfRewriteRule;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;
import net.minecraft.world.level.levelgen.densityfunction.op.SplineFunction;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

final class SplineScratchPoolParityTest {
    @AfterEach
    void cleanupThreadLocalAndFlag() {
        SplineScratchPool.setEnabledForTest(true);
        SplineScratchPool.clearThreadStack();
    }

    /**
     * Exact functional mirror of vanilla package-private {@code SplineFunction$PointSplineInput}
     * plus {@code SplineFunctionPointInputMixin}'s {@link SplinePointInputAccess} contract.
     * Lets tests verify pooling, re-entrancy, arity growth, context clearing, and bit-exact
     * {@link CubicSpline.Multipoint#sample} parity independently of whether Mixin transformers are
     * active in the unit-test JVM.
     */
    private static final class TestPointInput implements SplinePointInputAccess {
        SamplerContext context;
        int blockX;
        int blockY;
        int blockZ;
        float[] cachedValues;

        TestPointInput(SamplerContext context, int blockX, int blockY, int blockZ, int coordinateCount) {
            this.context = context;
            this.blockX = blockX;
            this.blockY = blockY;
            this.blockZ = blockZ;
            this.cachedValues = new float[coordinateCount];
            Arrays.fill(this.cachedValues, Float.NaN);
            SplineScratchPool.onConstructed(this);
        }

        float sampleCoordinate(DensitySampler sampler, int index) {
            float cached = this.cachedValues[index];
            if (!Float.isNaN(cached)) {
                return cached;
            }
            float value = sampler.sampleValue(this.context, this.blockX, this.blockY, this.blockZ);
            this.cachedValues[index] = value;
            return value;
        }

        @Override
        public void oalgo$reset(
                SamplerContext context, int blockX, int blockY, int blockZ, int coordinateCount) {
            this.context = context;
            this.blockX = blockX;
            this.blockY = blockY;
            this.blockZ = blockZ;
            float[] cache = this.cachedValues;
            if (cache.length < coordinateCount) {
                cache = new float[Math.max(coordinateCount, 8)];
                this.cachedValues = cache;
            }
            switch (coordinateCount) {
                case 0 -> {}
                case 1 -> cache[0] = Float.NaN;
                case 2 -> {
                    cache[0] = Float.NaN;
                    cache[1] = Float.NaN;
                }
                case 3 -> {
                    cache[0] = Float.NaN;
                    cache[1] = Float.NaN;
                    cache[2] = Float.NaN;
                }
                case 4 -> {
                    cache[0] = Float.NaN;
                    cache[1] = Float.NaN;
                    cache[2] = Float.NaN;
                    cache[3] = Float.NaN;
                }
                default -> {
                    if (coordinateCount > 0) {
                        Arrays.fill(cache, 0, coordinateCount, Float.NaN);
                    }
                }
            }
        }

        @Override
        public void oalgo$clearContext() {
            this.context = null;
        }
    }

    private record TestCoordinate(DensitySampler sampler, int index, Interval range)
            implements BoundedFloatFunction<TestPointInput> {
        @Override
        public float apply(TestPointInput input) {
            return input.sampleCoordinate(this.sampler, this.index);
        }
    }

    /**
     * Exact mirror of {@code SplineFunctionSamplerMixin}'s pooling state machine against real
     * MC 26.4 {@link CubicSpline.Multipoint#sample}.
     */
    private static final class PooledTestSampler implements DensitySampler {
        private final CubicSpline.Multipoint<TestCoordinate> spline;
        private final int coordinateCount;
        private final AtomicInteger allocations;

        PooledTestSampler(
                CubicSpline.Multipoint<TestCoordinate> spline,
                int coordinateCount,
                AtomicInteger allocations) {
            this.spline = spline;
            this.coordinateCount = coordinateCount;
            this.allocations = allocations;
        }

        float sampleVanilla(SamplerContext context, int x, int y, int z) {
            boolean prev = SplineScratchPool.isEnabled();
            SplineScratchPool.setEnabledForTest(false);
            try {
                TestPointInput fresh = new TestPointInput(context, x, y, z, this.coordinateCount);
                return CubicSpline.Multipoint.sample(this.spline, fresh);
            } finally {
                SplineScratchPool.setEnabledForTest(prev);
            }
        }

        @Override
        public float sampleValue(SamplerContext context, int blockX, int blockY, int blockZ) {
            if (!SplineScratchPool.isEnabled()) {
                allocations.incrementAndGet();
                return CubicSpline.Multipoint.sample(
                        this.spline, new TestPointInput(context, blockX, blockY, blockZ, this.coordinateCount));
            }
            SplineScratchPool.Stack stack = SplineScratchPool.threadStack();
            int depth = stack.enter();
            SplinePointInputAccess pooled = stack.get(depth);
            if (pooled != null) {
                pooled.oalgo$reset(context, blockX, blockY, blockZ, this.coordinateCount);
                try {
                    return SplineScratchPool.sampleUntyped(this.spline, pooled);
                } finally {
                    pooled.oalgo$clearContext();
                    stack.exit(depth);
                }
            }
            boolean armed = stack.armCapture(depth);
            try {
                allocations.incrementAndGet();
                TestPointInput created =
                        new TestPointInput(context, blockX, blockY, blockZ, this.coordinateCount);
                return CubicSpline.Multipoint.sample(this.spline, created);
            } finally {
                stack.disarmAndExit(depth, armed);
            }
        }

        @Override
        public void sampleVolume(SamplerContext ctx, DensityBuffer buffer, DensityVolume volume) {
            throw new UnsupportedOperationException();
        }
    }

    @FunctionalInterface
    private interface CoordEval {
        float eval(SamplerContext ctx, int x, int y, int z);
    }

    private static DensitySampler samplerOf(CoordEval eval) {
        return new DensitySampler() {
            @Override
            public float sampleValue(SamplerContext ctx, int x, int y, int z) {
                return eval.eval(ctx, x, y, z);
            }

            @Override
            public void sampleVolume(SamplerContext ctx, DensityBuffer buffer, DensityVolume volume) {
                throw new UnsupportedOperationException();
            }
        };
    }

    private static DensityFunction functionOf(Interval range, CoordEval eval) {
        return new DensityFunction() {
            @Override
            public DensitySampler compileSampler(CompileContext context) {
                return samplerOf(eval);
            }

            @Override
            public DensityFunction rewriteChildren(DfRewriteRule rule) {
                return this;
            }

            @Override
            public Interval range() {
                return range;
            }

            @Override
            public int domainAxes() {
                return ALL_AXES;
            }

            @Override
            public MapCodec<? extends DensityFunction> codec() {
                return null;
            }
        };
    }

    private static void assertBitExactFloat(float expected, float actual, String msg) {
        if (Float.isNaN(expected)) {
            assertTrue(Float.isNaN(actual), msg + ": expected NaN, got " + actual);
        } else {
            assertEquals(
                    Float.floatToRawIntBits(expected),
                    Float.floatToRawIntBits(actual),
                    msg + ": expected=" + expected + " (0x" + Integer.toHexString(Float.floatToRawIntBits(expected))
                            + ") actual=" + actual + " (0x" + Integer.toHexString(Float.floatToRawIntBits(actual)) + ")");
        }
    }

    private static float hashCoord(int seed, int x, int y, int z) {
        int h = seed * 0x9E3779B9 ^ (x * 73856093) ^ (y * 19349663) ^ (z * 83492791);
        h ^= (h >>> 16);
        h *= 0x85EBCA6B;
        h ^= (h >>> 13);
        return ((h & 0xFFFF) / 16384.0f) - 2.0f; // [-2.0, +2.0)
    }

    @Test
    void bitExactParitySingleAndMultiPointSplinesOver4000Samples() {
        Random rng = new Random(0x5B11CE1234L);
        SamplerContext ctx = SamplerContext.builder().build();
        AtomicInteger allocs = new AtomicInteger();

        // Build diverse splines: 1-point, 2-point, 5-point, and 10-point Multipoint splines
        int[] pointCounts = {1, 2, 5, 10};
        int samplesPerSpline = 1050;
        List<PooledTestSampler> pooledSamplers = new ArrayList<>(pointCounts.length);
        List<DensitySampler> mcSamplers = new ArrayList<>(pointCounts.length);
        int[][] xs = new int[pointCounts.length][samplesPerSpline];
        int[][] ys = new int[pointCounts.length][samplesPerSpline];
        int[][] zs = new int[pointCounts.length][samplesPerSpline];
        float[][] refs = new float[pointCounts.length][samplesPerSpline];

        for (int sIdx = 0; sIdx < pointCounts.length; sIdx++) {
            int pCount = pointCounts[sIdx];
            float[] locs = new float[pCount];
            float[] derivs = new float[pCount];
            List<CubicSpline<TestCoordinate>> vals = new ArrayList<>(pCount);
            List<CubicSpline<SplineFunction.Coordinate>> vanillaVals = new ArrayList<>(pCount);

            float cursor = -1.8f;
            for (int i = 0; i < pCount; i++) {
                cursor += 0.15f + rng.nextFloat() * 0.45f;
                locs[i] = cursor;
                derivs[i] = (i % 3 == 0) ? 0.0f : (rng.nextFloat() * 4.0f - 2.0f);
                float v = rng.nextFloat() * 10.0f - 5.0f;
                vals.add(CubicSpline.constant(v));
                vanillaVals.add(CubicSpline.constant(v));
            }

            CoordEval coordEval = (c, x, y, z) -> hashCoord(pCount * 97, x, y, z);
            TestCoordinate tc = new TestCoordinate(samplerOf(coordEval), 0, Interval.of(-2.5f, 2.5f));
            CubicSpline.Multipoint<TestCoordinate> pooledSpline =
                    new CubicSpline.Multipoint<>(tc, locs, vals, derivs);
            pooledSamplers.add(new PooledTestSampler(pooledSpline, 1, allocs));

            DensityFunction df = functionOf(Interval.of(-2.5f, 2.5f), coordEval);
            CubicSpline.Multipoint<SplineFunction.Coordinate> mcSpline =
                    new CubicSpline.Multipoint<>(new SplineFunction.Coordinate(df), locs, vanillaVals, derivs);
            mcSamplers.add(new DensityFunctionCompiler(null).getSampler(new SplineFunction(mcSpline)));

            for (int i = 0; i < samplesPerSpline; i++) {
                xs[sIdx][i] = rng.nextInt(400_000) - 200_000;
                ys[sIdx][i] = rng.nextInt(512) - 128;
                zs[sIdx][i] = rng.nextInt(400_000) - 200_000;
            }
        }

        // Pass 1: Synthetic PooledTestSampler pass (isolated thread stack)
        SplineScratchPool.clearThreadStack();
        for (int sIdx = 0; sIdx < pointCounts.length; sIdx++) {
            PooledTestSampler pooledSampler = pooledSamplers.get(sIdx);
            for (int i = 0; i < samplesPerSpline; i++) {
                int x = xs[sIdx][i];
                int y = ys[sIdx][i];
                int z = zs[sIdx][i];
                float ref = pooledSampler.sampleVanilla(ctx, x, y, z);
                refs[sIdx][i] = ref;
                float opt = pooledSampler.sampleValue(ctx, x, y, z);
                assertBitExactFloat(ref, opt, "Pooled mismatch pCount=" + pointCounts[sIdx] + " i=" + i);
            }
        }
        // Only 1 cold allocation across all 4,200 depth-0 evaluations on this thread!
        assertEquals(1, allocs.get(), "Expected exactly 1 cold PointSplineInput allocation at depth 0");
        assertEquals(0, SplineScratchPool.threadStack().currentDepth());
        assertEquals(-1, SplineScratchPool.threadStack().currentCaptureDepth());
        assertNull(((TestPointInput) SplineScratchPool.threadStack().get(0)).context);

        // Pass 2: Live MC 26.4 SplineFunction pass (separate clean thread stack for live Mixin PointSplineInput)
        SplineScratchPool.clearThreadStack();
        SplinePointInputAccess liveSlot0 = null;
        for (int sIdx = 0; sIdx < pointCounts.length; sIdx++) {
            DensitySampler mcSampler = mcSamplers.get(sIdx);
            for (int i = 0; i < samplesPerSpline; i++) {
                float mcVal = mcSampler.sampleValue(ctx, xs[sIdx][i], ys[sIdx][i], zs[sIdx][i]);
                assertBitExactFloat(refs[sIdx][i], mcVal, "MC SplineFunction mismatch pCount=" + pointCounts[sIdx] + " i=" + i);
                if (sIdx == 0 && i == 0) {
                    liveSlot0 = SplineScratchPool.threadStack().get(0);
                } else if (liveSlot0 != null) {
                    assertSame(liveSlot0, SplineScratchPool.threadStack().get(0),
                            "Live PointSplineInput slot 0 must be reused without reallocation");
                }
            }
        }
        assertEquals(0, SplineScratchPool.threadStack().currentDepth());
        assertEquals(-1, SplineScratchPool.threadStack().currentCaptureDepth());
        if (liveSlot0 != null) {
            assertEquals(
                    "net.minecraft.world.level.levelgen.densityfunction.op.SplineFunction$PointSplineInput",
                    liveSlot0.getClass().getName(),
                    "Live pool slot 0 must hold a real MC PointSplineInput instance");
        }
    }

    @Test
    void bitExactParityDeeplyNestedAndReentrantSplinesOver2500Samples() {
        Random rng = new Random(0xDEADBEEF42L);
        SamplerContext ctx = SamplerContext.builder().build();
        AtomicInteger allocs = new AtomicInteger();

        // Depth 3: innermost SplineFunction (2 coordinates, shared coordinate index 0 reused)
        CoordEval cInnerA = (c, x, y, z) -> hashCoord(11, x, y, z);
        CoordEval cInnerB = (c, x, y, z) -> hashCoord(22, x, y, z);
        TestCoordinate tcInnerA = new TestCoordinate(samplerOf(cInnerA), 0, Interval.of(-2.0f, 2.0f));
        TestCoordinate tcInnerB = new TestCoordinate(samplerOf(cInnerB), 1, Interval.of(-2.0f, 2.0f));

        CubicSpline.Multipoint<TestCoordinate> leafBranch1 = new CubicSpline.Multipoint<>(
                tcInnerB,
                new float[]{-1.0f, 0.0f, 1.0f},
                List.of(CubicSpline.constant(-2.5f), CubicSpline.constant(0.25f), CubicSpline.constant(3.75f)),
                new float[]{0.5f, -0.25f, 1.0f});
        CubicSpline.Multipoint<TestCoordinate> leafBranch2 = new CubicSpline.Multipoint<>(
                tcInnerA, // reuses index 0 in nested Multipoint!
                new float[]{-0.5f, 0.75f},
                List.of(CubicSpline.constant(1.5f), CubicSpline.constant(-1.25f)),
                new float[]{0.0f, 0.75f});
        CubicSpline.Multipoint<TestCoordinate> innerMultipoint = new CubicSpline.Multipoint<>(
                tcInnerA,
                new float[]{-1.2f, 0.2f, 1.4f},
                List.of(leafBranch1, leafBranch2, CubicSpline.constant(4.0f)),
                new float[]{-0.3f, 0.6f, 0.0f});
        PooledTestSampler innerSampler = new PooledTestSampler(innerMultipoint, 2, allocs);

        // Depth 2: middle re-entrant spline whose coordinates invoke innerSampler at shifted coords!
        CoordEval cMidA = (c, x, y, z) -> innerSampler.sampleValue(c, x + 17, y - 3, z * -1);
        CoordEval cMidB = (c, x, y, z) -> innerSampler.sampleValue(c, x - 9, y + 5, z + 31);
        CoordEval cMidC = (c, x, y, z) -> hashCoord(33, x, y, z);
        TestCoordinate tcMidA = new TestCoordinate(samplerOf(cMidA), 0, Interval.of(-10.0f, 10.0f));
        TestCoordinate tcMidB = new TestCoordinate(samplerOf(cMidB), 1, Interval.of(-10.0f, 10.0f));
        TestCoordinate tcMidC = new TestCoordinate(samplerOf(cMidC), 2, Interval.of(-2.0f, 2.0f));

        CubicSpline.Multipoint<TestCoordinate> midChild = new CubicSpline.Multipoint<>(
                tcMidB,
                new float[]{-3.0f, 0.0f, 3.0f},
                List.of(
                        new CubicSpline.Multipoint<>(
                                tcMidC,
                                new float[]{-1.0f, 1.0f},
                                List.of(CubicSpline.constant(-0.5f), CubicSpline.constant(2.0f)),
                                new float[]{0.2f, -0.4f}),
                        CubicSpline.constant(0.0f),
                        CubicSpline.constant(5.5f)),
                new float[]{0.1f, 0.0f, -0.2f});
        CubicSpline.Multipoint<TestCoordinate> midMultipoint = new CubicSpline.Multipoint<>(
                tcMidA,
                new float[]{-4.0f, 1.0f, 5.0f},
                List.of(CubicSpline.constant(-1.0f), midChild, CubicSpline.constant(3.25f)),
                new float[]{0.0f, 0.5f, -0.5f});
        PooledTestSampler midSampler = new PooledTestSampler(midMultipoint, 3, allocs);

        // Depth 1: outer re-entrant spline whose coordinate invokes BOTH midSampler AND innerSampler!
        CoordEval cOuterA = (c, x, y, z) -> midSampler.sampleValue(c, x, y, z);
        CoordEval cOuterB = (c, x, y, z) -> innerSampler.sampleValue(c, -x, y, -z);
        TestCoordinate tcOuterA = new TestCoordinate(samplerOf(cOuterA), 0, Interval.of(-10.0f, 10.0f));
        TestCoordinate tcOuterB = new TestCoordinate(samplerOf(cOuterB), 1, Interval.of(-10.0f, 10.0f));

        CubicSpline.Multipoint<TestCoordinate> outerMultipoint = new CubicSpline.Multipoint<>(
                tcOuterA,
                new float[]{-2.0f, 0.5f, 3.5f},
                List.of(
                        CubicSpline.constant(-3.0f),
                        new CubicSpline.Multipoint<>(
                                tcOuterB,
                                new float[]{-1.5f, 1.5f},
                                List.of(CubicSpline.constant(-0.75f), CubicSpline.constant(2.25f)),
                                new float[]{0.3f, -0.3f}),
                        CubicSpline.constant(7.0f)),
                new float[]{0.25f, -0.15f, 0.0f});
        PooledTestSampler outerSampler = new PooledTestSampler(outerMultipoint, 2, allocs);

        // Build exact matching real MC 26.4 nested SplineFunction graph too!
        DensityFunction mcInnerDf = new SplineFunction(new CubicSpline.Multipoint<>(
                new SplineFunction.Coordinate(functionOf(Interval.of(-2.0f, 2.0f), cInnerA)),
                new float[]{-1.2f, 0.2f, 1.4f},
                List.of(
                        new CubicSpline.Multipoint<>(
                                new SplineFunction.Coordinate(functionOf(Interval.of(-2.0f, 2.0f), cInnerB)),
                                new float[]{-1.0f, 0.0f, 1.0f},
                                List.of(CubicSpline.constant(-2.5f), CubicSpline.constant(0.25f), CubicSpline.constant(3.75f)),
                                new float[]{0.5f, -0.25f, 1.0f}),
                        new CubicSpline.Multipoint<>(
                                new SplineFunction.Coordinate(functionOf(Interval.of(-2.0f, 2.0f), cInnerA)),
                                new float[]{-0.5f, 0.75f},
                                List.of(CubicSpline.constant(1.5f), CubicSpline.constant(-1.25f)),
                                new float[]{0.0f, 0.75f}),
                        CubicSpline.constant(4.0f)),
                new float[]{-0.3f, 0.6f, 0.0f}));
        DensitySampler mcInnerCompiled = new DensityFunctionCompiler(null).getSampler(mcInnerDf);
        DensityFunction mcMidDf = new SplineFunction(new CubicSpline.Multipoint<>(
                new SplineFunction.Coordinate(functionOf(Interval.of(-10.0f, 10.0f),
                        (c, x, y, z) -> mcInnerCompiled.sampleValue(c, x + 17, y - 3, z * -1))),
                new float[]{-4.0f, 1.0f, 5.0f},
                List.of(
                        CubicSpline.constant(-1.0f),
                        new CubicSpline.Multipoint<>(
                                new SplineFunction.Coordinate(functionOf(Interval.of(-10.0f, 10.0f),
                                        (c, x, y, z) -> mcInnerCompiled.sampleValue(c, x - 9, y + 5, z + 31))),
                                new float[]{-3.0f, 0.0f, 3.0f},
                                List.of(
                                        new CubicSpline.Multipoint<>(
                                                new SplineFunction.Coordinate(functionOf(Interval.of(-2.0f, 2.0f), cMidC)),
                                                new float[]{-1.0f, 1.0f},
                                                List.of(CubicSpline.constant(-0.5f), CubicSpline.constant(2.0f)),
                                                new float[]{0.2f, -0.4f}),
                                        CubicSpline.constant(0.0f),
                                        CubicSpline.constant(5.5f)),
                                new float[]{0.1f, 0.0f, -0.2f}),
                        CubicSpline.constant(3.25f)),
                new float[]{0.0f, 0.5f, -0.5f}));
        DensitySampler mcMidCompiled = new DensityFunctionCompiler(null).getSampler(mcMidDf);
        DensityFunction mcOuterDf = new SplineFunction(new CubicSpline.Multipoint<>(
                new SplineFunction.Coordinate(functionOf(Interval.of(-10.0f, 10.0f),
                        (c, x, y, z) -> mcMidCompiled.sampleValue(c, x, y, z))),
                new float[]{-2.0f, 0.5f, 3.5f},
                List.of(
                        CubicSpline.constant(-3.0f),
                        new CubicSpline.Multipoint<>(
                                new SplineFunction.Coordinate(functionOf(Interval.of(-10.0f, 10.0f),
                                        (c, x, y, z) -> mcInnerCompiled.sampleValue(c, -x, y, -z))),
                                new float[]{-1.5f, 1.5f},
                                List.of(CubicSpline.constant(-0.75f), CubicSpline.constant(2.25f)),
                                new float[]{0.3f, -0.3f}),
                        CubicSpline.constant(7.0f)),
                new float[]{0.25f, -0.15f, 0.0f}));
        DensitySampler mcOuterCompiled = new DensityFunctionCompiler(null).getSampler(mcOuterDf);

        int samples = 2500;
        int[] xs = new int[samples];
        int[] ys = new int[samples];
        int[] zs = new int[samples];
        float[] expected = new float[samples];

        // Reference pass: unpooled vanilla via real MC SplineFunction with pool disabled
        SplineScratchPool.clearThreadStack();
        SplineScratchPool.setEnabledForTest(false);
        for (int i = 0; i < samples; i++) {
            xs[i] = rng.nextInt(1_000_000) - 500_000;
            ys[i] = rng.nextInt(1024) - 512;
            zs[i] = rng.nextInt(1_000_000) - 500_000;
            expected[i] = mcOuterCompiled.sampleValue(ctx, xs[i], ys[i], zs[i]);
        }

        // Pass 1: Live MC 26.4 nested SplineFunction pass (isolated thread stack for live Mixin)
        SplineScratchPool.setEnabledForTest(true);
        SplineScratchPool.clearThreadStack();
        for (int i = 0; i < samples; i++) {
            float actualMc = mcOuterCompiled.sampleValue(ctx, xs[i], ys[i], zs[i]);
            assertBitExactFloat(expected[i], actualMc, "Nested re-entrant MC mismatch at i=" + i);
        }
        SplineScratchPool.Stack liveStack = SplineScratchPool.threadStack();
        assertEquals(0, liveStack.currentDepth());
        assertEquals(-1, liveStack.currentCaptureDepth());
        if (liveStack.get(0) != null) {
            assertNotSame(liveStack.get(0), liveStack.get(1));
            assertNotSame(liveStack.get(1), liveStack.get(2));
            for (int d = 0; d < 3; d++) {
                assertNotNull(liveStack.get(d), "Expected live PointSplineInput captured at depth " + d);
                assertEquals(
                        "net.minecraft.world.level.levelgen.densityfunction.op.SplineFunction$PointSplineInput",
                        liveStack.get(d).getClass().getName());
            }
        }

        // Pass 2: Synthetic PooledTestSampler pass (clean thread stack, verifying exact allocation count & context nulling)
        SplineScratchPool.clearThreadStack();
        for (int i = 0; i < samples; i++) {
            float actualPooled = outerSampler.sampleValue(ctx, xs[i], ys[i], zs[i]);
            assertBitExactFloat(expected[i], actualPooled, "Nested re-entrant pooled mismatch at i=" + i);
        }

        // Exactly 3 depth slots captured (depth 0 = outer, depth 1 = mid/inner, depth 2 = inner), 0 extra!
        assertEquals(3, allocs.get(), "Expected exactly 3 cold PointSplineInput allocations for 3-level nesting");
        SplineScratchPool.Stack stack = SplineScratchPool.threadStack();
        assertEquals(0, stack.currentDepth());
        assertEquals(-1, stack.currentCaptureDepth());
        assertNotSame(stack.get(0), stack.get(1));
        assertNotSame(stack.get(1), stack.get(2));
        for (int d = 0; d < 3; d++) {
            assertNotNull(stack.get(d));
            assertNull(((TestPointInput) stack.get(d)).context, "Context must be cleared at depth " + d);
        }
    }

    @Test
    void edgeCasesConstantEmptySinglePointSpecialFloatsAndArityGrowth() {
        SamplerContext ctx = SamplerContext.builder().build();

        // 1. Empty Multipoint must still throw IllegalArgumentException (vanilla invariant)
        TestCoordinate dummyCoord = new TestCoordinate(samplerOf((c, x, y, z) -> 0.0f), 0, Interval.of(0.0f, 1.0f));
        assertThrows(
                IllegalArgumentException.class,
                () -> new CubicSpline.Multipoint<>(dummyCoord, new float[0], List.of(), new float[0]));

        // 2. Constant SplineFunction (including -0.0f, +0.0f, +/-Infinity)
        float[] constValues = {-0.0f, 0.0f, 1.25f, Float.POSITIVE_INFINITY, Float.NEGATIVE_INFINITY};
        for (float cv : constValues) {
            DensitySampler s = new DensityFunctionCompiler(null)
                    .getSampler(new SplineFunction(CubicSpline.constant(cv)));
            assertBitExactFloat(cv, s.sampleValue(ctx, -100, 64, -200), "Constant spline " + cv);
        }
        SplineScratchPool.clearThreadStack();

        // 3. Special coordinate floats (-0.0f, +0.0f, NaN, +/-Inf, subnormals) on single-point & multi-point
        float[] specialInputs = {
            -0.0f, 0.0f, Float.NaN, Float.POSITIVE_INFINITY, Float.NEGATIVE_INFINITY,
            Float.MIN_VALUE, -Float.MIN_VALUE, -1.0f, 0.0f, 1.0f
        };
        AtomicInteger evalCount = new AtomicInteger();
        AtomicInteger allocs = new AtomicInteger();
        TestCoordinate specialCoord = new TestCoordinate(
                samplerOf((c, x, y, z) -> {
                    evalCount.incrementAndGet();
                    return specialInputs[Math.floorMod(x, specialInputs.length)];
                }),
                0,
                Interval.of(-10.0f, 10.0f));

        // Single-point Multipoint with non-zero derivative AND shared coordinate inside sub-spline
        CubicSpline.Multipoint<TestCoordinate> singlePointNonZeroDeriv = new CubicSpline.Multipoint<>(
                specialCoord,
                new float[]{0.5f},
                List.of(CubicSpline.constant(-0.0f)),
                new float[]{2.0f});
        PooledTestSampler spSampler = new PooledTestSampler(singlePointNonZeroDeriv, 1, allocs);

        for (int i = 0; i < specialInputs.length; i++) {
            float ref = spSampler.sampleVanilla(ctx, i, 0, 0);
            float opt = spSampler.sampleValue(ctx, i, 0, 0);
            assertBitExactFloat(ref, opt, "Special float single-point input=" + specialInputs[i]);
        }

        // Verify coordinate caching semantics: shared coordinate is evaluated ONCE for non-NaN,
        // and re-evaluated for NaN (exact vanilla PointSplineInput behavior).
        CubicSpline.Multipoint<TestCoordinate> sharedCoordSpline = new CubicSpline.Multipoint<>(
                specialCoord,
                new float[]{-2.0f, 2.0f},
                List.of(
                        new CubicSpline.Multipoint<>(
                                specialCoord,
                                new float[]{-1.0f, 1.0f},
                                List.of(CubicSpline.constant(1.0f), CubicSpline.constant(2.0f)),
                                new float[]{0.0f, 0.0f}),
                        CubicSpline.constant(3.0f)),
                new float[]{0.0f, 0.0f});
        PooledTestSampler sharedSampler = new PooledTestSampler(sharedCoordSpline, 1, allocs);

        evalCount.set(0);
        float nonNanVal = sharedSampler.sampleValue(ctx, 0, 0, 0); // -0.0f (cached!)
        assertEquals(1, evalCount.get(), "Non-NaN coordinate (-0.0f) must be cached and sampled once");
        assertBitExactFloat(sharedSampler.sampleVanilla(ctx, 0, 0, 0), nonNanVal, "Shared -0.0f parity");

        evalCount.set(0);
        float nanVal = sharedSampler.sampleValue(ctx, 2, 0, 0); // Float.NaN
        assertTrue(Float.isNaN(nanVal));
        assertEquals(1, evalCount.get(), "NaN short-circuits Multipoint.sample at root");

        // 4. Arity growth & cache reset across coordinateCount = 0, 1, 2, 3, 4, 5, 12 on the SAME pooled slot!
        SplineScratchPool.clearThreadStack();
        TestPointInput slot = new TestPointInput(ctx, 0, 0, 0, 1);
        int[] arities = {0, 1, 2, 3, 4, 5, 12, 2, 1, 16};
        for (int arity : arities) {
            slot.oalgo$reset(ctx, arity, -arity, arity * 3, arity);
            assertEquals(arity, slot.blockX);
            assertEquals(-arity, slot.blockY);
            assertEquals(arity * 3, slot.blockZ);
            assertSame(ctx, slot.context);
            assertTrue(slot.cachedValues.length >= arity);
            for (int k = 0; k < arity; k++) {
                assertTrue(Float.isNaN(slot.cachedValues[k]), "Index " + k + " must be NaN after reset");
                slot.cachedValues[k] = k + 42.0f; // dirty before next reset!
            }
            slot.oalgo$clearContext();
            assertNull(slot.context);
        }
    }

    @Test
    void reentrantExceptionCleanupAndDepthOverflowFallback() {
        SamplerContext ctx = SamplerContext.builder().build();
        AtomicInteger allocs = new AtomicInteger();

        // Depth 1 throws RuntimeException after Depth 0 already entered!
        TestCoordinate throwingCoord = new TestCoordinate(
                samplerOf((c, x, y, z) -> {
                    throw new IllegalStateException("boom");
                }),
                0,
                Interval.of(0.0f, 1.0f));
        PooledTestSampler throwingInner = new PooledTestSampler(
                new CubicSpline.Multipoint<>(
                        throwingCoord,
                        new float[]{0.0f},
                        List.of(CubicSpline.constant(1.0f)),
                        new float[]{0.0f}),
                1,
                allocs);
        TestCoordinate outerCoord = new TestCoordinate(
                samplerOf((c, x, y, z) -> throwingInner.sampleValue(c, x, y, z)),
                0,
                Interval.of(0.0f, 1.0f));
        PooledTestSampler outer = new PooledTestSampler(
                new CubicSpline.Multipoint<>(
                        outerCoord,
                        new float[]{0.0f},
                        List.of(CubicSpline.constant(2.0f)),
                        new float[]{0.0f}),
                1,
                allocs);

        // Cold exception + warm exception must BOTH clean context and restore depth/captureDepth
        for (int attempt = 0; attempt < 2; attempt++) {
            assertThrows(IllegalStateException.class, () -> outer.sampleValue(ctx, 1, 2, 3));
            SplineScratchPool.Stack stack = SplineScratchPool.threadStack();
            assertEquals(0, stack.currentDepth(), "Depth must unwind to 0 after exception");
            assertEquals(-1, stack.currentCaptureDepth(), "Capture must disarm after exception");
            for (int d = 0; d < 2; d++) {
                SplinePointInputAccess slot = stack.get(d);
                if (slot != null) {
                    assertNull(((TestPointInput) slot).context, "Context must be nulled on exception at depth " + d);
                }
            }
        }

        // Depth overflow beyond MAX_POOLED_DEPTH (70 levels deep) must cleanly fall back without corrupting stack
        SplineScratchPool.clearThreadStack();
        int deepLevels = SplineScratchPool.MAX_POOLED_DEPTH + 6;
        PooledTestSampler[] chain = new PooledTestSampler[deepLevels];
        for (int lvl = deepLevels - 1; lvl >= 0; lvl--) {
            final int nextLvl = lvl + 1;
            CoordEval eval = (nextLvl == deepLevels)
                    ? (c, x, y, z) -> 0.5f
                    : (c, x, y, z) -> chain[nextLvl].sampleValue(c, x, y, z);
            TestCoordinate coord = new TestCoordinate(samplerOf(eval), 0, Interval.of(-100.0f, 100.0f));
            chain[lvl] = new PooledTestSampler(
                    new CubicSpline.Multipoint<>(
                            coord,
                            new float[]{0.0f, 100.0f},
                            List.of(CubicSpline.constant(1.0f), CubicSpline.constant(101.0f)),
                            new float[]{1.0f, 1.0f}),
                    1,
                    allocs);
        }

        float expectedDeep = chain[0].sampleVanilla(ctx, 5, 6, 7);
        float actualDeep1 = chain[0].sampleValue(ctx, 5, 6, 7);
        float actualDeep2 = chain[0].sampleValue(ctx, 5, 6, 7);
        assertBitExactFloat(expectedDeep, actualDeep1, "Deep overflow pass 1");
        assertBitExactFloat(expectedDeep, actualDeep2, "Deep overflow pass 2");
        assertEquals(0, SplineScratchPool.threadStack().currentDepth());
        assertEquals(-1, SplineScratchPool.threadStack().currentCaptureDepth());
        assertNull(SplineScratchPool.threadStack().get(SplineScratchPool.MAX_POOLED_DEPTH));
    }

    @Test
    void concurrentMultiThreadIsolationAndKillSwitch() throws Exception {
        int threads = 8;
        int samplesPerThread = 500;
        AtomicInteger totalAllocs = new AtomicInteger();

        CoordEval cA = (c, x, y, z) -> hashCoord(77, x, y, z);
        TestCoordinate tcA = new TestCoordinate(samplerOf(cA), 0, Interval.of(-2.0f, 2.0f));
        PooledTestSampler inner = new PooledTestSampler(
                new CubicSpline.Multipoint<>(
                        tcA,
                        new float[]{-1.5f, 0.0f, 1.5f},
                        List.of(CubicSpline.constant(-2.0f), CubicSpline.constant(0.5f), CubicSpline.constant(3.0f)),
                        new float[]{0.5f, -0.5f, 0.25f}),
                1,
                totalAllocs);
        TestCoordinate tcOuter = new TestCoordinate(
                samplerOf((c, x, y, z) -> inner.sampleValue(c, x ^ 0x55, y, z ^ 0xAA)),
                0,
                Interval.of(-5.0f, 5.0f));
        PooledTestSampler outer = new PooledTestSampler(
                new CubicSpline.Multipoint<>(
                        tcOuter,
                        new float[]{-2.0f, 0.5f, 3.0f},
                        List.of(CubicSpline.constant(1.0f), CubicSpline.constant(-4.0f), CubicSpline.constant(2.5f)),
                        new float[]{-0.2f, 0.8f, -0.4f}),
                1,
                totalAllocs);

        // Precompute golden values single-threaded with unpooled vanilla, then reset alloc counter
        SamplerContext refCtx = SamplerContext.builder().build();
        float[] golden = new float[samplesPerThread];
        for (int i = 0; i < samplesPerThread; i++) {
            golden[i] = outer.sampleVanilla(refCtx, i * 19 - 4000, (i % 64) - 32, i * -23 + 3000);
        }
        totalAllocs.set(0);

        ExecutorService pool = Executors.newFixedThreadPool(threads);
        try {
            List<Callable<Void>> tasks = new ArrayList<>();
            for (int t = 0; t < threads; t++) {
                tasks.add(() -> {
                    try {
                        SamplerContext ctx = SamplerContext.builder().build();
                        for (int i = 0; i < samplesPerThread; i++) {
                            float v = outer.sampleValue(ctx, i * 19 - 4000, (i % 64) - 32, i * -23 + 3000);
                            assertBitExactFloat(golden[i], v, "Concurrent mismatch at i=" + i);
                        }
                        assertEquals(0, SplineScratchPool.threadStack().currentDepth());
                        return null;
                    } finally {
                        SplineScratchPool.clearThreadStack();
                    }
                });
            }
            for (Future<Void> f : pool.invokeAll(tasks)) {
                f.get();
            }
        } finally {
            pool.shutdownNow();
        }

        // Exactly 2 cold allocations per thread (outer depth 0 + inner depth 1) across 4,000 samples!
        assertEquals(threads * 2, totalAllocs.get(), "Expected exactly 2 cold allocations per worker thread");

        // Kill-switch test
        SplineScratchPool.clearThreadStack();
        SplineScratchPool.setEnabledForTest(false);
        assertFalse(SplineScratchPool.isEnabled());
        SplineScratchPool.Stack stack = SplineScratchPool.threadStack();
        stack.armCapture(0);
        new TestPointInput(refCtx, 1, 2, 3, 1);
        assertNull(stack.get(0), "onConstructed must not capture when disabled");
        stack.disarmAndExit(0, true);
    }
}
