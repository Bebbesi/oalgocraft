package com.oalgocraft.core.worldgen;

import java.util.Arrays;
import net.minecraft.util.CubicSpline;

/**
 * Re-entrant thread-local scratch pool for vanilla {@code SplineFunction$PointSplineInput}.
 *
 * <p>Eliminates per-sample allocation of {@code PointSplineInput} and its {@code float[]} cache
 * (Wave 1 S4: ~9,880 MiB / 168s) while executing the exact unmodified
 * {@link CubicSpline.Multipoint#sample(CubicSpline.Multipoint, Object)} and
 * {@code PointSplineInput.sampleCoordinate} bytecode for 100% IEEE-754 bit-exact parity.
 *
 * <p>Nested splines (a {@code SplineFunction} used inside a coordinate {@code DensityFunction} of
 * an outer {@code SplineFunction}) occupy independent stack frames {@code depth = 0, 1, 2, ...}.
 * Kill-switch: {@code -Doalgocraft.worldgen.spline_pool=false}.
 */
public final class SplineScratchPool {
    public static final String PROP_ENABLED = "oalgocraft.worldgen.spline_pool";

    static final int INITIAL_DEPTH_CAPACITY = 8;
    static final int MAX_POOLED_DEPTH = 64;

    private static final boolean DEFAULT_ENABLED =
            !"false".equalsIgnoreCase(System.getProperty(PROP_ENABLED, "true"));
    private static volatile boolean enabled = DEFAULT_ENABLED;

    private static final ThreadLocal<Stack> THREAD_STACK = ThreadLocal.withInitial(Stack::new);

    private SplineScratchPool() {}

    public static boolean isEnabled() {
        return enabled;
    }

    static void setEnabledForTest(boolean value) {
        enabled = value;
    }

    public static Stack threadStack() {
        return THREAD_STACK.get();
    }

    /**
     * Clears the current thread's scratch stack (for tests or thread teardown).
     */
    public static void clearThreadStack() {
        THREAD_STACK.remove();
    }

    /**
     * Invoked from {@code SplineFunction$PointSplineInput.<init>} at {@code RETURN}.
     * Only captures on the cold path when the current thread's stack has armed capture for a
     * previously empty recursion depth.
     */
    public static void onConstructed(SplinePointInputAccess input) {
        if (!enabled || input == null) {
            return;
        }
        Stack stack = THREAD_STACK.get();
        int targetDepth = stack.captureDepth;
        if (targetDepth >= 0) {
            stack.capture(targetDepth, input);
        }
    }

    /**
     * Bridges a pooled {@code PointSplineInput} (accessed via {@link SplinePointInputAccess}
     * because {@code SplineFunction$SplineInput} is package-private) into unmodified
     * {@link CubicSpline.Multipoint#sample(CubicSpline.Multipoint, Object)}.
     */
    @SuppressWarnings({"unchecked", "rawtypes"})
    public static float sampleUntyped(CubicSpline.Multipoint<?> spline, SplinePointInputAccess input) {
        return CubicSpline.Multipoint.sample((CubicSpline.Multipoint) spline, input);
    }

    /**
     * Per-thread re-entrant stack of pooled {@code PointSplineInput} instances.
     */
    public static final class Stack {
        private SplinePointInputAccess[] slots = new SplinePointInputAccess[INITIAL_DEPTH_CAPACITY];
        private int depth;
        private int captureDepth = -1;

        public int enter() {
            int current = this.depth;
            this.depth = current + 1;
            return current;
        }

        public SplinePointInputAccess get(int depth) {
            SplinePointInputAccess[] arr = this.slots;
            return depth < arr.length ? arr[depth] : null;
        }

        public void exit(int depth) {
            this.depth = depth;
        }

        /**
         * Arms cold-path capture for {@code depth} if within {@link #MAX_POOLED_DEPTH}.
         * Returns {@code true} if capture was armed for this frame.
         */
        public boolean armCapture(int depth) {
            if (depth < 0 || depth >= MAX_POOLED_DEPTH) {
                return false;
            }
            this.captureDepth = depth;
            return true;
        }

        /**
         * Disarms any pending capture, clears any captured slot's transient context reference,
         * and restores stack depth.
         */
        public void disarmAndExit(int depth, boolean armed) {
            if (armed) {
                if (this.captureDepth == depth) {
                    this.captureDepth = -1;
                }
                if (depth < this.slots.length) {
                    SplinePointInputAccess captured = this.slots[depth];
                    if (captured != null) {
                        captured.oalgo$clearContext();
                    }
                }
            }
            this.depth = depth;
        }

        void capture(int targetDepth, SplinePointInputAccess input) {
            // Disarm BEFORE storing so any nested spline evaluated later in the same call
            // can safely arm capture at targetDepth + 1.
            this.captureDepth = -1;
            if (targetDepth < 0 || targetDepth >= MAX_POOLED_DEPTH) {
                return;
            }
            SplinePointInputAccess[] arr = this.slots;
            if (targetDepth >= arr.length) {
                int newLen = arr.length;
                while (newLen <= targetDepth) {
                    newLen = Math.min(newLen << 1, MAX_POOLED_DEPTH);
                }
                arr = Arrays.copyOf(arr, newLen);
                this.slots = arr;
            }
            arr[targetDepth] = input;
        }

        int currentDepth() {
            return this.depth;
        }

        int currentCaptureDepth() {
            return this.captureDepth;
        }
    }
}
