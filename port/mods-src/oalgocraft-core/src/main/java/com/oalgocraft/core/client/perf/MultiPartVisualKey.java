package com.oalgocraft.core.client.perf;

import java.util.BitSet;
import java.util.List;
import java.util.function.Predicate;

/**
 * Compact, low-allocation equality keys for {@code MultiPartModel.Unbaked.visualEqualityGroup}.
 *
 * <p>Vanilla MC 26.4 allocates a fresh {@code IntArrayList} + backing {@code int[]} + {@code Key}
 * record on every single multipart {@code BlockState} (~1.5M+ states in large modded packs).
 * Packing {@code <= 64} selectors into a single primitive {@code long} bitmask eliminates both the
 * list and array allocations and turns {@code hashCode()}/{@code equals()} into O(1) primitive
 * comparisons. Models with {@code > 64} selectors use a compact {@link BitSet} key.</p>
 */
public final class MultiPartVisualKey {
    private MultiPartVisualKey() {}

    public static Object compute(
            Object ownerModel,
            int selectorCount,
            java.util.function.IntPredicate selectorMatches) {
        if (selectorCount <= 64) {
            long mask = 0L;
            for (int i = 0; i < selectorCount; i++) {
                if (selectorMatches.test(i)) {
                    mask |= (1L << i);
                }
            }
            return new BitmaskKey(ownerModel, mask);
        }
        BitSet bits = new BitSet(selectorCount);
        for (int i = 0; i < selectorCount; i++) {
            if (selectorMatches.test(i)) {
                bits.set(i);
            }
        }
        return new WideBitSetKey(ownerModel, bits);
    }

    public static <T> Object computeFromPredicates(Object ownerModel, List<? extends Predicate<T>> predicates, T state) {
        int n = predicates.size();
        if (n <= 64) {
            long mask = 0L;
            for (int i = 0; i < n; i++) {
                if (predicates.get(i).test(state)) {
                    mask |= (1L << i);
                }
            }
            return new BitmaskKey(ownerModel, mask);
        }
        BitSet bits = new BitSet(n);
        for (int i = 0; i < n; i++) {
            if (predicates.get(i).test(state)) {
                bits.set(i);
            }
        }
        return new WideBitSetKey(ownerModel, bits);
    }

    static final class BitmaskKey {
        private final Object model;
        private final long mask;
        private final int hash;

        BitmaskKey(Object model, long mask) {
            this.model = model;
            this.mask = mask;
            int mh = System.identityHashCode(model);
            int lh = Long.hashCode(mask);
            this.hash = 31 * mh + lh;
        }

        long mask() {
            return mask;
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof BitmaskKey other)) return false;
            return mask == other.mask && model == other.model;
        }
    }

    static final class WideBitSetKey {
        private final Object model;
        private final BitSet bits;
        private final int hash;

        WideBitSetKey(Object model, BitSet bits) {
            this.model = model;
            this.bits = bits;
            this.hash = 31 * System.identityHashCode(model) + bits.hashCode();
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof WideBitSetKey other)) return false;
            return hash == other.hash && model == other.model && bits.equals(other.bits);
        }
    }
}
