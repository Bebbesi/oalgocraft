package com.oalgocraft.core.perf;

import java.util.Arrays;
import java.util.Map;

/**
 * Safe entry-snapshot helper for {@link com.oalgocraft.core.mixin.ParallelMapTransformMixin}.
 *
 * <p>Handles concurrent map growth or shrinkage between {@link Map#size()} and iterating
 * {@link Map#entrySet()} without throwing {@link ArrayIndexOutOfBoundsException} or triggering
 * division by zero when {@code count == 0}.
 */
public final class ParallelMapTransformHelper {
    public record EntrySnapshot(Object[] keys, Object[] values, int count) {}

    private ParallelMapTransformHelper() {}

    public static <K, U> EntrySnapshot snapshotEntries(Map<K, U> input) {
        if (input == null) {
            return new EntrySnapshot(new Object[0], new Object[0], 0);
        }
        int capacity = Math.max(0, input.size());
        Object[] keys = new Object[capacity];
        Object[] values = new Object[capacity];
        int idx = 0;
        for (Map.Entry<K, U> entry : input.entrySet()) {
            if (idx == keys.length) {
                int newCap = Math.max(4, keys.length + (keys.length >>> 1));
                keys = Arrays.copyOf(keys, newCap);
                values = Arrays.copyOf(values, newCap);
            }
            keys[idx] = entry.getKey();
            values[idx] = entry.getValue();
            idx++;
        }
        return new EntrySnapshot(keys, values, idx);
    }
}
