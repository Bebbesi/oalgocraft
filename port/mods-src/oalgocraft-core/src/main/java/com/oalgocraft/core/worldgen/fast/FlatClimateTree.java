package com.oalgocraft.core.worldgen.fast;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.world.level.biome.Climate;

/**
 * Vanilla's 7D biome R-tree stored as contiguous flat arrays, avoiding pointer chasing through
 * {@code Node -> Parameter[] -> Parameter} on every biome lookup.
 *
 * <p>Adapted from TurboChunk (MIT License, Copyright (c) 2026 riyadmondol2006). Visits children
 * in vanilla's exact order and preserves vanilla's per-thread {@code lastResult} tie-breaking rule
 * while pruning distance sums as soon as they reach {@code bestDistance}.
 */
public final class FlatClimateTree<T> {
    private static final int DIMENSIONS = 7;
    private static final int BOUNDS_PER_NODE = DIMENSIONS * 2;
    private static final long NO_CHANCE = Long.MAX_VALUE;
    private static final MethodHandle PARAMETER_LIST_INDEX_GETTER = resolveIndexGetter();

    /** Reference to the vanilla {@code Climate.RTree} snapshot this flat copy was built from. */
    private final Object sourceIndex;
    /** min then max for each dimension of each node. */
    private final long[] bounds;
    /** First child index of each node, or -1 for a leaf. */
    private final int[] firstChild;
    private final int[] endChild;
    private final Object[] leafValues;
    private final ThreadLocal<SearchState> state = ThreadLocal.withInitial(SearchState::new);

    private static final class SearchState {
        final long[] target = new long[DIMENSIONS];
        int best = -1;
        long bestDistance;
    }

    private FlatClimateTree(Object sourceIndex, long[] bounds, int[] firstChild, int[] endChild, Object[] leafValues) {
        this.sourceIndex = sourceIndex;
        this.bounds = bounds;
        this.firstChild = firstChild;
        this.endChild = endChild;
        this.leafValues = leafValues;
    }

    /**
     * Returns {@code true} iff this flat copy still corresponds to the given {@code Climate.RTree}
     * instance. Detects in-place {@code Climate.ParameterList.index} swaps performed by worldgen
     * biome injectors (e.g. Lithostitched) so stale trees are rebuilt automatically.
     */
    public boolean matchesSource(Object index) {
        return this.sourceIndex == index;
    }

    @SuppressWarnings("unchecked")
    public T search(Climate.TargetPoint point) {
        SearchState s = this.state.get();
        long[] target = s.target;
        target[0] = point.temperature();
        target[1] = point.humidity();
        target[2] = point.continentalness();
        target[3] = point.erosion();
        target[4] = point.depth();
        target[5] = point.weirdness();
        // target[6] is the "offset" dimension, always 0 on vanilla TargetPoint.
        if (this.firstChild[0] < 0) {
            return (T) this.leafValues[0];
        }
        if (s.best >= 0) {
            long d0 = distance(s.best, target, NO_CHANCE);
            if (d0 == 0L) {
                // Distance sums are non-negative squares and vanilla uses strict `bestDistance > d`,
                // so a 0-distance hit on the thread-local last leaf can never be beaten by any child.
                return (T) this.leafValues[s.best];
            }
            s.bestDistance = d0;
        } else {
            s.bestDistance = NO_CHANCE;
        }
        searchChildren(0, target, s);
        return (T) this.leafValues[s.best];
    }

    private void searchChildren(int node, long[] target, SearchState s) {
        int end = this.endChild[node];
        for (int child = this.firstChild[node]; child < end; child++) {
            long d = distance(child, target, s.bestDistance);
            if (s.bestDistance > d) {
                if (this.firstChild[child] < 0) {
                    s.best = child;
                    s.bestDistance = d;
                } else {
                    searchChildren(child, target, s);
                }
            }
        }
    }

    /** Returns squared distance, or {@code NO_CHANCE} as soon as the running sum reaches {@code limit}. */
    private long distance(int node, long[] target, long limit) {
        long[] b = this.bounds;
        int i = node * BOUNDS_PER_NODE;
        long sum = 0;
        for (int dimension = 0; dimension < DIMENSIONS; dimension++, i += 2) {
            long t = target[dimension];
            // Match MC 26.4 Climate$Parameter.distance(long): above = val - max + 1L (half-open upper bound).
            long above = t - b[i + 1] + 1L;
            long below = b[i] - t;
            long d = above > 0 ? above : Math.max(below, 0);
            sum += d * d;
            if (sum >= limit) {
                return NO_CHANCE;
            }
        }
        return sum;
    }

    /**
     * Reads {@code Climate.ParameterList.index} via a cached {@code static final MethodHandle}
     * (inlined by C2 to a direct field load) without referencing package/protected {@code Climate.RTree}.
     */
    public static Object readIndex(Object parameterList) {
        if (parameterList == null) {
            return null;
        }
        try {
            return PARAMETER_LIST_INDEX_GETTER.invokeExact(parameterList);
        } catch (Throwable t) {
            if (t instanceof Error e) {
                throw e;
            }
            throw new IllegalStateException("Failed to read Climate.ParameterList.index", t);
        }
    }

    private static MethodHandle resolveIndexGetter() {
        try {
            Field f = field(Climate.ParameterList.class, "index");
            return MethodHandles.lookup()
                    .unreflectGetter(f)
                    .asType(MethodType.methodType(Object.class, Object.class));
        } catch (ReflectiveOperationException e) {
            throw new ExceptionInInitializerError(e);
        }
    }

    /** Copies a vanilla {@link Climate.ParameterList} R-tree into flat arrays (runs once per tree instance). */
    public static <T> FlatClimateTree<T> copyOf(Object parameterList) {
        return copyOfTree(readIndex(parameterList));
    }

    /** Copies a vanilla {@code Climate.RTree} instance directly into contiguous flat arrays. */
    public static <T> FlatClimateTree<T> copyOfTree(Object vanillaTree) {
        try {
            Object root = field(vanillaTree.getClass(), "root").get(vanillaTree);

            // Breadth-first traversal so siblings occupy contiguous ranges.
            List<Object> order = new ArrayList<>();
            order.add(root);
            List<int[]> ranges = new ArrayList<>();
            for (int i = 0; i < order.size(); i++) {
                Object[] children = childrenOf(order.get(i));
                if (children == null) {
                    ranges.add(new int[]{-1, -1});
                } else {
                    ranges.add(new int[]{order.size(), order.size() + children.length});
                    for (Object child : children) {
                        order.add(child);
                    }
                }
            }

            int count = order.size();
            long[] bounds = new long[count * BOUNDS_PER_NODE];
            int[] first = new int[count];
            int[] end = new int[count];
            Object[] values = new Object[count];
            for (int i = 0; i < count; i++) {
                Object node = order.get(i);
                Climate.Parameter[] space = (Climate.Parameter[]) field(node.getClass(), "parameterSpace").get(node);
                for (int d = 0; d < DIMENSIONS; d++) {
                    bounds[i * BOUNDS_PER_NODE + d * 2] = space[d].min();
                    bounds[i * BOUNDS_PER_NODE + d * 2 + 1] = space[d].max();
                }
                first[i] = ranges.get(i)[0];
                end[i] = ranges.get(i)[1];
                if (first[i] < 0) {
                    values[i] = field(node.getClass(), "value").get(node);
                }
            }
            return new FlatClimateTree<>(vanillaTree, bounds, first, end, values);
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException("The biome tree layout changed in this game version", e);
        }
    }

    private static Object[] childrenOf(Object node) throws ReflectiveOperationException {
        for (Class<?> c = node.getClass(); c != null; c = c.getSuperclass()) {
            for (Field f : c.getDeclaredFields()) {
                if (f.getName().equals("children")) {
                    f.setAccessible(true);
                    return (Object[]) f.get(node);
                }
            }
        }
        return null;
    }

    private static Field field(Class<?> type, String name) throws NoSuchFieldException {
        for (Class<?> c = type; c != null; c = c.getSuperclass()) {
            try {
                Field f = c.getDeclaredField(name);
                f.setAccessible(true);
                return f;
            } catch (NoSuchFieldException ignored) {
                // Keep searching superclass
            }
        }
        throw new NoSuchFieldException(type.getName() + "." + name);
    }
}
