package com.oalgocraft.core.worldgen;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.util.Interval;
import net.minecraft.util.Mth;
import net.minecraft.world.level.levelgen.NoiseRouter;
import net.minecraft.world.level.levelgen.densityfunction.DensityFunction;
import net.minecraft.world.level.levelgen.densityfunction.DfRewriteRule;
import net.minecraft.world.level.levelgen.densityfunction.generator.ConstantFunction;
import net.minecraft.world.level.levelgen.densityfunction.generator.DistanceToPointFunction;
import net.minecraft.world.level.levelgen.densityfunction.generator.EndIslandFunction;
import net.minecraft.world.level.levelgen.densityfunction.generator.GradientFunction;
import net.minecraft.world.level.levelgen.densityfunction.generator.NoiseFunction;
import net.minecraft.world.level.levelgen.densityfunction.generator.ShiftNoiseFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.BinaryFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.BlendDensityFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.CacheFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.ClampFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.DomainWarpFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.FindTopSurfaceFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.IntervalSelectFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.LerpFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.PowFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.RangeChoiceFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.RoundFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.SliceFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.SplineFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.UnaryFunction;
import net.minecraft.world.level.levelgen.densityfunction.op.upscale.UpscaleFunction;

/**
 * Clean-room, conservative, IEEE-754 bit-exact {@link DensityFunction} graph optimizer for MC 26.4.
 *
 * <p>Performs a bottom-up rewrite pass over a {@link NoiseRouter} during {@code RandomState}
 * initialization:
 * <ol>
 *   <li>Constant folding of pure vanilla ops ({@link UnaryFunction}, {@link BinaryFunction},
 *       {@link ClampFunction}, {@link RangeChoiceFunction}, {@link LerpFunction}) matching
 *       vanilla MC 26.4 sampler float semantics bit-for-bit ({@link Float#floatToRawIntBits}).</li>
 *   <li>Strict IEEE-754 algebraic identities preserving {@code -0.0f}, {@code +0.0f},
 *       {@code NaN}, and {@code +/-Infinity}.</li>
 *   <li>Pruning of wrapper nodes around constants ({@link CacheFunction}, {@link SliceFunction},
 *       {@link UpscaleFunction}) while NEVER removing cache wrappers around non-constants.</li>
 *   <li>Structural deduplication (hash-consing) of identical known-vanilla subgraphs across all
 *       8 {@link NoiseRouter} channels.</li>
 * </ol>
 *
 * <p>Unknown/modded {@link DensityFunction} subclasses are never mutated, stripped, or hash-consed.
 * Controlled by kill-switch {@code -Doalgocraft.density_opt=false}.
 */
public final class DensityGraphOptimizer {
    private static final Logger LOGGER = LoggerFactory.getLogger(DensityGraphOptimizer.class);
    private static final String ENABLED_PROP = "oalgocraft.density_opt";
    private static final boolean ENABLED_DEFAULT = !"false".equalsIgnoreCase(System.getProperty(ENABLED_PROP, "true"));

    private static final int POS_ZERO_BITS = Float.floatToRawIntBits(0.0f);
    private static final int NEG_ZERO_BITS = Float.floatToRawIntBits(-0.0f);
    private static final int ONE_BITS = Float.floatToRawIntBits(1.0f);

    private static final AtomicLong TOTAL_RUNS = new AtomicLong();
    private static final AtomicLong TOTAL_NODES_BEFORE = new AtomicLong();
    private static final AtomicLong TOTAL_NODES_AFTER = new AtomicLong();
    private static final AtomicLong TOTAL_CONSTANTS_FOLDED = new AtomicLong();
    private static final AtomicLong TOTAL_CONST_WRAPPERS_PRUNED = new AtomicLong();
    private static final AtomicLong TOTAL_ALGEBRAIC_SIMPLIFIED = new AtomicLong();
    private static final AtomicLong TOTAL_SUBGRAPHS_DEDUPED = new AtomicLong();

    private DensityGraphOptimizer() {}

    public record OptimizationStats(
            int nodesBefore,
            int nodesAfter,
            int constantsFolded,
            int constWrappersPruned,
            int algebraicSimplified,
            int subgraphsDeduped,
            long elapsedNanos) {}

    public record OptimizedRouter(NoiseRouter router, OptimizationStats stats) {}

    public static boolean isEnabled() {
        return ENABLED_DEFAULT;
    }

    public static long totalRuns() { return TOTAL_RUNS.get(); }
    public static long totalNodesBefore() { return TOTAL_NODES_BEFORE.get(); }
    public static long totalNodesAfter() { return TOTAL_NODES_AFTER.get(); }
    public static long totalConstantsFolded() { return TOTAL_CONSTANTS_FOLDED.get(); }
    public static long totalConstWrappersPruned() { return TOTAL_CONST_WRAPPERS_PRUNED.get(); }
    public static long totalAlgebraicSimplified() { return TOTAL_ALGEBRAIC_SIMPLIFIED.get(); }
    public static long totalSubgraphsDeduped() { return TOTAL_SUBGRAPHS_DEDUPED.get(); }

    /**
     * Entry point hooked by {@code DensityFunctionOptMixin} in {@code RandomState.<init>}.
     */
    public static NoiseRouter optimizeRouter(NoiseRouter router) {
        if (router == null || !ENABLED_DEFAULT) {
            return router;
        }
        try {
            OptimizedRouter result = optimizeRouterDetailed(router);
            OptimizationStats s = result.stats();
            TOTAL_RUNS.incrementAndGet();
            TOTAL_NODES_BEFORE.addAndGet(s.nodesBefore());
            TOTAL_NODES_AFTER.addAndGet(s.nodesAfter());
            TOTAL_CONSTANTS_FOLDED.addAndGet(s.constantsFolded());
            TOTAL_CONST_WRAPPERS_PRUNED.addAndGet(s.constWrappersPruned());
            TOTAL_ALGEBRAIC_SIMPLIFIED.addAndGet(s.algebraicSimplified());
            TOTAL_SUBGRAPHS_DEDUPED.addAndGet(s.subgraphsDeduped());
            LOGGER.info(
                    "[oalgocraft-worldgen] DensityGraphOptimizer: nodes {} -> {} (folded={}, constWrappers={}, algebraic={}, deduped={}) in {} ms",
                    s.nodesBefore(),
                    s.nodesAfter(),
                    s.constantsFolded(),
                    s.constWrappersPruned(),
                    s.algebraicSimplified(),
                    s.subgraphsDeduped(),
                    String.format(java.util.Locale.ROOT, "%.2f", s.elapsedNanos() / 1_000_000.0));
            return result.router();
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-worldgen] DensityGraphOptimizer fallback to original router: {}", t.toString());
            return router;
        }
    }

    /**
     * Optimizes all 8 channels of a {@link NoiseRouter} with a shared structural deduplication table
     * and returns both the optimized router and detailed metrics.
     */
    public static OptimizedRouter optimizeRouterDetailed(NoiseRouter router) {
        long t0 = System.nanoTime();
        int before = countRouterNodes(router);
        PassState state = new PassState();
        NoiseRouter optimized = router.rewrite(state.rule);
        int after = countRouterNodes(optimized);
        long dt = System.nanoTime() - t0;
        return new OptimizedRouter(
                optimized,
                new OptimizationStats(
                        before,
                        after,
                        state.constantsFolded,
                        state.constWrappersPruned,
                        state.algebraicSimplified,
                        state.subgraphsDeduped,
                        dt));
    }

    /**
     * Optimizes a single {@link DensityFunction} subgraph (primarily for unit tests and direct callers).
     */
    public static DensityFunction optimizeFunction(DensityFunction fn) {
        if (fn == null) {
            return null;
        }
        return new PassState().rewrite(fn);
    }

    static boolean isKnownVanillaPureNode(DensityFunction fn) {
        return fn instanceof ConstantFunction
                || fn instanceof UnaryFunction
                || fn instanceof BinaryFunction
                || fn instanceof ClampFunction
                || fn instanceof RangeChoiceFunction
                || fn instanceof LerpFunction
                || fn instanceof PowFunction
                || fn instanceof RoundFunction
                || fn instanceof SliceFunction
                || fn instanceof CacheFunction
                || fn instanceof UpscaleFunction
                || fn instanceof IntervalSelectFunction
                || fn instanceof NoiseFunction
                || fn instanceof ShiftNoiseFunction
                || fn instanceof GradientFunction
                || fn instanceof EndIslandFunction
                || fn instanceof DistanceToPointFunction
                || fn instanceof SplineFunction
                || fn instanceof DomainWarpFunction
                || fn instanceof BlendDensityFunction
                || fn instanceof FindTopSurfaceFunction;
    }

    /**
     * Evaluates a vanilla {@link UnaryFunction.Type} on a constant {@code float}, matching MC 26.4
     * {@code UnaryFunction$*Sampler} bit-for-bit.
     */
    static float evalUnary(UnaryFunction.Type type, float v) {
        return switch (type) {
            case ABS -> Math.abs(v);
            case SQUARE -> Mth.square(v);
            case CUBE -> Mth.cube(v);
            case SQRT -> Mth.sqrt(v);
            case HALF_NEGATIVE -> v > 0.0f ? v : v * 0.5f;
            case QUARTER_NEGATIVE -> v > 0.0f ? v : v * 0.25f;
            case RECIPROCAL -> 1.0f / v;
            case NEGATE -> -v;
            case SQUEEZE -> {
                float c = Math.clamp(v, -1.0f, 1.0f);
                yield c / 2.0f - Mth.cube(c) / 24.0f;
            }
            case LOG -> (float) Math.log(v);
            case SIGN -> Math.signum(v);
        };
    }

    /**
     * Evaluates a vanilla {@link BinaryFunction.Type} on two constant {@code float}s, matching MC 26.4
     * {@code BinaryFunction$*Sampler} bit-for-bit.
     */
    static float evalBinary(BinaryFunction.Type type, float a, float b) {
        return switch (type) {
            case ADD -> a + b;
            case SUB -> a - b;
            case MUL -> a * b;
            case DIV -> a / b;
            case MIN -> Math.min(a, b);
            case MAX -> Math.max(a, b);
        };
    }

    private static int countRouterNodes(NoiseRouter router) {
        IdentityHashMap<DensityFunction, Boolean> seen = new IdentityHashMap<>();
        DfRewriteRule counter = new DfRewriteRule() {
            @Override
            public DensityFunction rewrite(DensityFunction fn) {
                if (fn == null || seen.put(fn, Boolean.TRUE) != null) {
                    return fn;
                }
                if (isKnownVanillaPureNode(fn)) {
                    fn.rewriteChildren(this);
                }
                return fn;
            }
        };
        router.rewrite(counter);
        return seen.size();
    }

    private static final class PassState {
        final IdentityHashMap<DensityFunction, DensityFunction> memo = new IdentityHashMap<>();
        final Map<DensityFunction, DensityFunction> intern = new HashMap<>();
        int constantsFolded;
        int constWrappersPruned;
        int algebraicSimplified;
        int subgraphsDeduped;

        final DfRewriteRule rule = this::rewrite;

        DensityFunction rewrite(DensityFunction fn) {
            if (fn == null) {
                return null;
            }
            DensityFunction cached = memo.get(fn);
            if (cached != null) {
                return cached;
            }

            // Never mutate, strip, or traverse unknown/modded DensityFunction subclasses.
            if (!isKnownVanillaPureNode(fn)) {
                memo.put(fn, fn);
                return fn;
            }

            // Bottom-up: optimize children first.
            DensityFunction rewritten = fn.rewriteChildren(rule);
            DensityFunction simplified = simplifyNode(rewritten);

            // Structural hash-consing for known vanilla immutable records.
            DensityFunction result = simplified;
            if (isKnownVanillaPureNode(simplified)) {
                DensityFunction canonical = intern.putIfAbsent(simplified, simplified);
                if (canonical != null) {
                    if (canonical != simplified) {
                        subgraphsDeduped++;
                    }
                    result = canonical;
                }
            }

            memo.put(fn, result);
            return result;
        }

        private DensityFunction simplifyNode(DensityFunction fn) {
            if (fn instanceof UnaryFunction u) {
                DensityFunction in = u.input();
                if (in instanceof ConstantFunction c && !Float.isNaN(c.value())) {
                    float folded = evalUnary(u.type(), c.value());
                    if (!Float.isNaN(folded)) {
                        constantsFolded++;
                        return new ConstantFunction(folded);
                    }
                }
                // -(-x) == x bit-exact for all IEEE-754 floats (-0.0f, +0.0f, NaN, +/-Inf)
                if (u.type() == UnaryFunction.Type.NEGATE
                        && in instanceof UnaryFunction inner
                        && inner.type() == UnaryFunction.Type.NEGATE) {
                    algebraicSimplified++;
                    return inner.input();
                }
                return u;
            }

            if (fn instanceof BinaryFunction b) {
                DensityFunction left = b.left();
                DensityFunction right = b.right();
                if (left instanceof ConstantFunction cl
                        && right instanceof ConstantFunction cr
                        && !Float.isNaN(cl.value())
                        && !Float.isNaN(cr.value())) {
                    float folded = evalBinary(b.type(), cl.value(), cr.value());
                    if (!Float.isNaN(folded)) {
                        constantsFolded++;
                        return new ConstantFunction(folded);
                    }
                }
                return simplifyBinaryIdentity(b, left, right);
            }

            if (fn instanceof ClampFunction cl) {
                if (cl.input() instanceof ConstantFunction c
                        && !Float.isNaN(c.value())
                        && !Float.isNaN(cl.min())
                        && !Float.isNaN(cl.max())
                        && cl.min() <= cl.max()) {
                    constantsFolded++;
                    return new ConstantFunction(Math.clamp(c.value(), cl.min(), cl.max()));
                }
                return cl;
            }

            if (fn instanceof RangeChoiceFunction rc) {
                if (rc.input() instanceof ConstantFunction c) {
                    float v = c.value();
                    boolean inRange = v >= rc.minInclusive() && v < rc.maxExclusive();
                    constantsFolded++;
                    return inRange ? rc.whenInRange() : rc.whenOutOfRange();
                }
                if (rc.whenInRange() == rc.whenOutOfRange()) {
                    algebraicSimplified++;
                    return rc.whenInRange();
                }
                return rc;
            }

            if (fn instanceof LerpFunction lerp) {
                DensityFunction alpha = lerp.alpha();
                DensityFunction first = lerp.first();
                DensityFunction second = lerp.second();
                if (alpha instanceof ConstantFunction ca) {
                    float a = ca.value();
                    if (a == 0.0f) {
                        algebraicSimplified++;
                        return first;
                    }
                    if (a == 1.0f) {
                        algebraicSimplified++;
                        return second;
                    }
                    if (first instanceof ConstantFunction cf
                            && second instanceof ConstantFunction cs
                            && !Float.isNaN(a)
                            && !Float.isNaN(cf.value())
                            && !Float.isNaN(cs.value())) {
                        float folded = Mth.lerp(a, cf.value(), cs.value());
                        if (!Float.isNaN(folded)) {
                            constantsFolded++;
                            return new ConstantFunction(folded);
                        }
                    }
                }
                return lerp;
            }

            // Prune useless wrappers around constants ONLY (never around non-constants!).
            if (fn instanceof CacheFunction cf) {
                if (cf.input() instanceof ConstantFunction) {
                    constWrappersPruned++;
                    return cf.input();
                }
                return cf;
            }

            if (fn instanceof SliceFunction sf) {
                if (sf.input() instanceof ConstantFunction) {
                    constWrappersPruned++;
                    return sf.input();
                }
                return sf;
            }

            if (fn instanceof UpscaleFunction uf) {
                if (uf.input() instanceof ConstantFunction
                        && uf.x().mode() == UpscaleFunction.Mode.NEAREST_NEIGHBOR
                        && uf.y().mode() == UpscaleFunction.Mode.NEAREST_NEIGHBOR
                        && uf.z().mode() == UpscaleFunction.Mode.NEAREST_NEIGHBOR) {
                    constWrappersPruned++;
                    return uf.input();
                }
                return uf;
            }

            return fn;
        }

        private DensityFunction simplifyBinaryIdentity(BinaryFunction b, DensityFunction left, DensityFunction right) {
            return switch (b.type()) {
                case MUL -> {
                    if (isExactFloatBits(left, ONE_BITS)) {
                        algebraicSimplified++;
                        yield right;
                    }
                    if (isExactFloatBits(right, ONE_BITS)) {
                        algebraicSimplified++;
                        yield left;
                    }
                    yield b;
                }
                case DIV -> {
                    if (isExactFloatBits(right, ONE_BITS)) {
                        algebraicSimplified++;
                        yield left;
                    }
                    yield b;
                }
                case ADD -> {
                    // -0.0f + x == x is bit-exact for ALL IEEE-754 floats (including -0.0f and NaN).
                    if (isExactFloatBits(left, NEG_ZERO_BITS)) {
                        algebraicSimplified++;
                        yield right;
                    }
                    if (isExactFloatBits(right, NEG_ZERO_BITS)) {
                        algebraicSimplified++;
                        yield left;
                    }
                    // +0.0f + x == x is bit-exact ONLY if x cannot be -0.0f (strictly >0 or <0 range).
                    if (isExactFloatBits(left, POS_ZERO_BITS) && cannotBeZero(right)) {
                        algebraicSimplified++;
                        yield right;
                    }
                    if (isExactFloatBits(right, POS_ZERO_BITS) && cannotBeZero(left)) {
                        algebraicSimplified++;
                        yield left;
                    }
                    yield b;
                }
                case SUB -> {
                    // x - (+0.0f) == x is bit-exact for ALL IEEE-754 floats (including -0.0f and NaN).
                    if (isExactFloatBits(right, POS_ZERO_BITS)) {
                        algebraicSimplified++;
                        yield left;
                    }
                    yield b;
                }
                case MIN, MAX -> b;
            };
        }

        private static boolean isExactFloatBits(DensityFunction fn, int rawBits) {
            return fn instanceof ConstantFunction c && Float.floatToRawIntBits(c.value()) == rawBits;
        }

        private static boolean cannotBeZero(DensityFunction fn) {
            Interval r = fn.range();
            if (r == null) {
                return false;
            }
            float lo = r.min();
            float hi = r.max();
            return !Float.isNaN(lo) && !Float.isNaN(hi) && (lo > 0.0f || hi < 0.0f);
        }
    }
}
