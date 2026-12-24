package com.oalgocraft.core.worldgen;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertNotSame;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.mojang.serialization.MapCodec;
import net.minecraft.core.Direction;
import net.minecraft.util.Interval;
import net.minecraft.world.level.levelgen.NoiseRouter;
import net.minecraft.world.level.levelgen.densityfunction.DensityBuffer;
import net.minecraft.world.level.levelgen.densityfunction.DensityFunction;
import net.minecraft.world.level.levelgen.densityfunction.DensityFunctionCompiler;
import net.minecraft.world.level.levelgen.densityfunction.DensitySampler;
import net.minecraft.world.level.levelgen.densityfunction.DensityVolume;
import net.minecraft.world.level.levelgen.densityfunction.DfRewriteRule;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;
import net.minecraft.world.level.levelgen.densityfunction.generator.ConstantFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.BinaryFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.CacheFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.ClampFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.LerpFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.RangeChoiceFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.SliceFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.UnaryFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.upscale.UpscaleFunction;
import org.junit.jupiter.api.Test;

final class DensityGraphOptimizerTest {
    private static final float[] EDGE_FLOATS = {
        0.0f,
        -0.0f,
        1.0f,
        -1.0f,
        0.5f,
        -0.5f,
        2.5f,
        -3.75f,
        Float.MIN_VALUE,
        -Float.MIN_VALUE,
        Float.MAX_VALUE,
        -Float.MAX_VALUE,
        Float.POSITIVE_INFINITY,
        Float.NEGATIVE_INFINITY,
        Float.NaN
    };

    /**
     * Minimal custom/modded DensityFunction stub used to verify:
     * 1. Unknown/modded subclasses are NEVER mutated, stripped, or hash-consed.
     * 2. Algebraic identities preserve bit-exact IEEE-754 output across arbitrary runtime values.
     */
    private static final class ModdedProbeFunction implements DensityFunction {
        private final Interval range;
        private final float[] table;

        ModdedProbeFunction(Interval range, float[] table) {
            this.range = range;
            this.table = table;
        }

        @Override
        public DensitySampler compileSampler(CompileContext context) {
            return new DensitySampler() {
                @Override
                public float sampleValue(SamplerContext ctx, int x, int y, int z) {
                    int idx = Math.floorMod(x * 31 + y * 17 + z * 13, table.length);
                    return table[idx];
                }

                @Override
                public void sampleVolume(SamplerContext ctx, DensityBuffer buffer, DensityVolume volume) {
                    throw new UnsupportedOperationException();
                }
            };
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
    }

    private static void assertBitExact(DensityFunction original, DensityFunction optimized, int points) {
        DensitySampler sOrig = new DensityFunctionCompiler(null).getSampler(original);
        DensitySampler sOpt = new DensityFunctionCompiler(null).getSampler(optimized);
        SamplerContext ctxOrig = SamplerContext.builder().build();
        SamplerContext ctxOpt = SamplerContext.builder().build();
        for (int i = 0; i < points; i++) {
            int x = (i * 7) - 512;
            int y = (i * 3) - 64;
            int z = (i * 11) - 512;
            float vOrig = sOrig.sampleValue(ctxOrig, x, y, z);
            float vOpt = sOpt.sampleValue(ctxOpt, x, y, z);
            if (Float.isNaN(vOrig)) {
                assertTrue(Float.isNaN(vOpt), "Expected NaN at (" + x + "," + y + "," + z + ") but got " + vOpt);
            } else {
                assertEquals(
                        Float.floatToRawIntBits(vOrig),
                        Float.floatToRawIntBits(vOpt),
                        "Bit mismatch (float) at (" + x + "," + y + "," + z + "): orig=" + vOrig + " opt=" + vOpt);
                assertEquals(
                        Double.doubleToRawLongBits(vOrig),
                        Double.doubleToRawLongBits(vOpt),
                        "Bit mismatch (double) at (" + x + "," + y + "," + z + "): orig=" + vOrig + " opt=" + vOpt);
            }
        }
    }

    @Test
    void unaryConstantFoldingIsBitExactAcrossAllTypesAndEdgeValues() {
        for (UnaryFunction.Type type : UnaryFunction.Type.values()) {
            for (float v : EDGE_FLOATS) {
                if (Float.isNaN(v)) {
                    continue;
                }
                DensityFunction orig = new UnaryFunction(type, new ConstantFunction(v));
                DensityFunction opt = DensityGraphOptimizer.optimizeFunction(orig);
                float expected = DensityGraphOptimizer.evalUnary(type, v);
                if (Float.isNaN(expected)) {
                    // Must NOT produce ConstantFunction(NaN) since ConstantFunction.range() rejects NaN
                    assertInstanceOf(UnaryFunction.class, opt);
                } else {
                    assertInstanceOf(ConstantFunction.class, opt, "Expected constant fold for " + type + "(" + v + ")");
                }
                assertBitExact(orig, opt, 4);
            }
        }
    }

    @Test
    void binaryConstantFoldingIsBitExactAcrossAllTypesAndEdgeValues() {
        for (BinaryFunction.Type type : BinaryFunction.Type.values()) {
            for (float a : EDGE_FLOATS) {
                if (Float.isNaN(a)) {
                    continue;
                }
                for (float b : EDGE_FLOATS) {
                    if (Float.isNaN(b)) {
                        continue;
                    }
                    DensityFunction orig = new BinaryFunction(type, new ConstantFunction(a), new ConstantFunction(b));
                    DensityFunction opt = DensityGraphOptimizer.optimizeFunction(orig);
                    float expected = DensityGraphOptimizer.evalBinary(type, a, b);
                    if (Float.isNaN(expected)) {
                        assertInstanceOf(BinaryFunction.class, opt);
                    } else {
                        assertInstanceOf(ConstantFunction.class, opt, "Expected constant fold for " + type + "(" + a + "," + b + ")");
                    }
                    assertBitExact(orig, opt, 2);
                }
            }
        }
    }

    @Test
    void algebraicIdentitiesPreserveIeee754NegativeZeroAndNaN() {
        ModdedProbeFunction probeAll = new ModdedProbeFunction(Interval.of(-100.0f, 100.0f), EDGE_FLOATS);
        ModdedProbeFunction probePositive = new ModdedProbeFunction(Interval.of(1.0f, 100.0f), new float[]{1.0f, 2.5f, 42.0f});

        // Safe unconditionally: MUL(1, x), MUL(x, 1), DIV(x, 1), ADD(-0.0f, x), SUB(x, +0.0f), NEGATE(NEGATE(x))
        assertSame(probeAll, DensityGraphOptimizer.optimizeFunction(new BinaryFunction(BinaryFunction.Type.MUL, new ConstantFunction(1.0f), probeAll)));
        assertSame(probeAll, DensityGraphOptimizer.optimizeFunction(new BinaryFunction(BinaryFunction.Type.MUL, probeAll, new ConstantFunction(1.0f))));
        assertSame(probeAll, DensityGraphOptimizer.optimizeFunction(new BinaryFunction(BinaryFunction.Type.DIV, probeAll, new ConstantFunction(1.0f))));
        assertSame(probeAll, DensityGraphOptimizer.optimizeFunction(new BinaryFunction(BinaryFunction.Type.ADD, new ConstantFunction(-0.0f), probeAll)));
        assertSame(probeAll, DensityGraphOptimizer.optimizeFunction(new BinaryFunction(BinaryFunction.Type.SUB, probeAll, new ConstantFunction(0.0f))));
        assertSame(probeAll, DensityGraphOptimizer.optimizeFunction(
                new UnaryFunction(UnaryFunction.Type.NEGATE, new UnaryFunction(UnaryFunction.Type.NEGATE, probeAll))));

        // Strictly guarded: ADD(+0.0f, x) must NOT fold when x can be -0.0f (+0.0f + -0.0f == +0.0f != -0.0f!)
        DensityFunction addPosZeroMayBeNegZero = new BinaryFunction(BinaryFunction.Type.ADD, new ConstantFunction(0.0f), probeAll);
        DensityFunction optGuarded = DensityGraphOptimizer.optimizeFunction(addPosZeroMayBeNegZero);
        assertInstanceOf(BinaryFunction.class, optGuarded);
        assertBitExact(addPosZeroMayBeNegZero, optGuarded, 256);

        // Safe when range excludes 0: ADD(+0.0f, probePositive) folds to probePositive
        assertSame(probePositive, DensityGraphOptimizer.optimizeFunction(
                new BinaryFunction(BinaryFunction.Type.ADD, new ConstantFunction(0.0f), probePositive)));

        // Bit-exact verification across 2,048 points for every identity
        DensityFunction[] exprs = {
            new BinaryFunction(BinaryFunction.Type.MUL, new ConstantFunction(1.0f), probeAll),
            new BinaryFunction(BinaryFunction.Type.DIV, probeAll, new ConstantFunction(1.0f)),
            new BinaryFunction(BinaryFunction.Type.ADD, new ConstantFunction(-0.0f), probeAll),
            new BinaryFunction(BinaryFunction.Type.SUB, probeAll, new ConstantFunction(0.0f)),
            new UnaryFunction(UnaryFunction.Type.NEGATE, new UnaryFunction(UnaryFunction.Type.NEGATE, probeAll)),
            new BinaryFunction(BinaryFunction.Type.MUL, new ConstantFunction(0.0f), probeAll),
        };
        for (DensityFunction expr : exprs) {
            assertBitExact(expr, DensityGraphOptimizer.optimizeFunction(expr), 2048);
        }
    }

    @Test
    void clampRangeChoiceAndLerpFoldBitExact() {
        ModdedProbeFunction a = new ModdedProbeFunction(Interval.of(-10.0f, 10.0f), EDGE_FLOATS);
        ModdedProbeFunction b = new ModdedProbeFunction(Interval.of(-5.0f, 5.0f), new float[]{-2.0f, 0.0f, 3.5f});

        // Clamp on constant (skip NaN since vanilla ConstantFunction(NaN).range() throws)
        for (float v : EDGE_FLOATS) {
            if (Float.isNaN(v)) {
                continue;
            }
            DensityFunction orig = new ClampFunction(new ConstantFunction(v), -1.0f, 2.0f);
            DensityFunction opt = DensityGraphOptimizer.optimizeFunction(orig);
            assertInstanceOf(ConstantFunction.class, opt);
            assertBitExact(orig, opt, 4);
        }

        // RangeChoice on constant (in-range, out-of-range, NaN)
        assertSame(a, DensityGraphOptimizer.optimizeFunction(new RangeChoiceFunction(new ConstantFunction(0.5f), 0.0f, 1.0f, a, b)));
        assertSame(b, DensityGraphOptimizer.optimizeFunction(new RangeChoiceFunction(new ConstantFunction(1.0f), 0.0f, 1.0f, a, b)));
        assertSame(b, DensityGraphOptimizer.optimizeFunction(new RangeChoiceFunction(new ConstantFunction(Float.NaN), 0.0f, 1.0f, a, b)));

        // RangeChoice with identical branches
        assertSame(a, DensityGraphOptimizer.optimizeFunction(new RangeChoiceFunction(b, 0.0f, 1.0f, a, a)));

        // Lerp alpha == 0.0f / -0.0f / 1.0f / all-constant
        assertSame(a, DensityGraphOptimizer.optimizeFunction(new LerpFunction(new ConstantFunction(0.0f), a, b)));
        assertSame(a, DensityGraphOptimizer.optimizeFunction(new LerpFunction(new ConstantFunction(-0.0f), a, b)));
        assertSame(b, DensityGraphOptimizer.optimizeFunction(new LerpFunction(new ConstantFunction(1.0f), a, b)));
        DensityFunction constLerp = new LerpFunction(new ConstantFunction(0.25f), new ConstantFunction(-4.0f), new ConstantFunction(8.0f));
        DensityFunction optLerp = DensityGraphOptimizer.optimizeFunction(constLerp);
        assertInstanceOf(ConstantFunction.class, optLerp);
        assertBitExact(constLerp, optLerp, 4);
    }

    @Test
    void prunesConstWrappersOnlyAndPreservesNonConstCachesAndModdedNodes() {
        ConstantFunction c = new ConstantFunction(3.25f);
        assertInstanceOf(ConstantFunction.class, DensityGraphOptimizer.optimizeFunction(new CacheFunction(c)));
        assertInstanceOf(ConstantFunction.class, DensityGraphOptimizer.optimizeFunction(new SliceFunction(Direction.Axis.Y, 64, c)));
        UpscaleFunction.Axis nnAxis = new UpscaleFunction.Axis(UpscaleFunction.Mode.NEAREST_NEIGHBOR, 4);
        assertInstanceOf(ConstantFunction.class, DensityGraphOptimizer.optimizeFunction(
                new UpscaleFunction(c, nnAxis, nnAxis, nnAxis)));

        // Non-constant CacheFunction must NEVER be stripped
        ModdedProbeFunction probe = new ModdedProbeFunction(Interval.of(-1.0f, 1.0f), EDGE_FLOATS);
        DensityFunction cached = new CacheFunction(probe);
        DensityFunction optCached = DensityGraphOptimizer.optimizeFunction(cached);
        assertInstanceOf(CacheFunction.class, optCached);
        assertSame(probe, ((CacheFunction) optCached).input());

        // Distinct unknown/modded instances are never hash-consed or mutated
        ModdedProbeFunction m1 = new ModdedProbeFunction(Interval.of(0.0f, 1.0f), new float[]{1.0f});
        ModdedProbeFunction m2 = new ModdedProbeFunction(Interval.of(0.0f, 1.0f), new float[]{1.0f});
        NoiseRouter router = new NoiseRouter(m1, m2, c, c, c, c, c, c);
        NoiseRouter optRouter = DensityGraphOptimizer.optimizeRouterDetailed(router).router();
        assertSame(m1, optRouter.temperature());
        assertSame(m2, optRouter.vegetation());
        assertNotSame(optRouter.temperature(), optRouter.vegetation());
    }

    @Test
    void noiseRouterDeduplicatesIdenticalSubgraphsAndFoldsConstants() {
        ModdedProbeFunction probe = new ModdedProbeFunction(Interval.of(-2.0f, 2.0f), EDGE_FLOATS);

        // Two structurally identical but distinct subgraphs
        DensityFunction sub1 = new BinaryFunction(
                BinaryFunction.Type.ADD,
                new UnaryFunction(UnaryFunction.Type.ABS, probe),
                new BinaryFunction(BinaryFunction.Type.MUL, new ConstantFunction(2.0f), new ConstantFunction(3.0f)));
        DensityFunction sub2 = new BinaryFunction(
                BinaryFunction.Type.ADD,
                new UnaryFunction(UnaryFunction.Type.ABS, probe),
                new CacheFunction(new ConstantFunction(6.0f)));

        NoiseRouter router = new NoiseRouter(
                sub1,
                sub2,
                new BinaryFunction(BinaryFunction.Type.MUL, new ConstantFunction(1.0f), sub1),
                new ConstantFunction(0.0f),
                new ConstantFunction(0.0f),
                new ConstantFunction(0.0f),
                new ConstantFunction(0.0f),
                new RangeChoiceFunction(new ConstantFunction(0.5f), 0.0f, 1.0f, sub1, sub2));

        DensityGraphOptimizer.OptimizedRouter res = DensityGraphOptimizer.optimizeRouterDetailed(router);
        DensityGraphOptimizer.OptimizationStats stats = res.stats();
        NoiseRouter opt = res.router();

        assertTrue(stats.nodesAfter() < stats.nodesBefore(), "Expected node reduction: " + stats);
        assertTrue(stats.constantsFolded() >= 2, "Expected >=2 constants folded: " + stats);
        assertTrue(stats.constWrappersPruned() >= 1, "Expected >=1 const wrapper pruned: " + stats);
        assertTrue(stats.algebraicSimplified() >= 1, "Expected >=1 algebraic simplification: " + stats);
        assertTrue(stats.subgraphsDeduped() >= 1, "Expected >=1 subgraph deduped: " + stats);

        // All three channels collapse to the exact same canonical instance
        assertSame(opt.temperature(), opt.vegetation());
        assertSame(opt.temperature(), opt.continents());
        assertSame(opt.temperature(), opt.finalDensity());

        assertBitExact(router.temperature(), opt.temperature(), 4096);
        assertBitExact(router.finalDensity(), opt.finalDensity(), 4096);
    }
}
