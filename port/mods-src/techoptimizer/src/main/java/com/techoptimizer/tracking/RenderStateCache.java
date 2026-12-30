package com.techoptimizer.tracking;

import it.unimi.dsi.fastutil.longs.Long2ObjectLinkedOpenHashMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import net.minecraft.core.BlockPos;
import org.jspecify.annotations.Nullable;

/**
 * Bounded, TTL-aware spatial cache for extracted {@code BlockEntityRenderState} instances keyed by
 * {@link BlockPos#asLong()} and indexed by chunk for O(1) chunk-unload and LRU eviction.
 * <p>
 * Rejects stale entries on break progress, {@code BlockEntityType} mismatch, {@code BlockState}
 * change, or age exceeding {@code maxAgeTicks}.
 */
public final class RenderStateCache<S> {
    public static final int DEFAULT_MAX_ENTRIES = 2048;
    public static final int DEFAULT_MAX_AGE_TICKS = 20;

    private static final class Slot<S> {
        S state;
        @Nullable Object blockEntityType;
        @Nullable Object blockState;
        long lastExtractTick;

        Slot(S state, @Nullable Object blockEntityType, @Nullable Object blockState, long lastExtractTick) {
            this.state = state;
            this.blockEntityType = blockEntityType;
            this.blockState = blockState;
            this.lastExtractTick = lastExtractTick;
        }
    }

    private final Long2ObjectLinkedOpenHashMap<Slot<S>> byPos = new Long2ObjectLinkedOpenHashMap<>();
    private final Long2ObjectOpenHashMap<LongOpenHashSet> chunkIndex = new Long2ObjectOpenHashMap<>();
    private final Object indexLock = new Object();
    private volatile int cachedSize;
    private volatile int maxEntries;
    private volatile int maxAgeTicks;

    public RenderStateCache() {
        this(DEFAULT_MAX_ENTRIES, DEFAULT_MAX_AGE_TICKS);
    }

    public RenderStateCache(int maxEntries, int maxAgeTicks) {
        this.maxEntries = Math.max(1, maxEntries);
        this.maxAgeTicks = Math.max(1, maxAgeTicks);
    }

    /**
     * Updates capacity and TTL bounds live, evicting excess oldest entries immediately.
     */
    public void configure(int maxEntries, int maxAgeTicks) {
        int clampedMax = Math.max(1, maxEntries);
        int clampedTtl = Math.max(1, maxAgeTicks);
        this.maxEntries = clampedMax;
        this.maxAgeTicks = clampedTtl;
        synchronized (indexLock) {
            while (byPos.size() > clampedMax) {
                evictOldestLocked();
            }
            cachedSize = byPos.size();
        }
    }

    public @Nullable S get(BlockPos pos, @Nullable Object expectedType, boolean hasBreakProgress) {
        if (pos == null || cachedSize == 0) {
            return null;
        }
        return get(pos.asLong(), expectedType, hasBreakProgress);
    }

    public @Nullable S get(long posLong, @Nullable Object expectedType, boolean hasBreakProgress) {
        return getInternal(posLong, expectedType, null, false, 0L, false, hasBreakProgress);
    }

    /**
     * Returns the cached render state if present, not expired, {@code hasBreakProgress} is false,
     * and both {@code blockEntityType} and {@code blockState} match; otherwise invalidates any
     * stale entry and returns {@code null}.
     */
    public @Nullable S get(
        long posLong,
        @Nullable Object expectedType,
        @Nullable Object expectedBlockState,
        long currentTick,
        boolean hasBreakProgress
    ) {
        return getInternal(posLong, expectedType, expectedBlockState, true, currentTick, true, hasBreakProgress);
    }

    private @Nullable S getInternal(
        long posLong,
        @Nullable Object expectedType,
        @Nullable Object expectedBlockState,
        boolean checkBlockState,
        long currentTick,
        boolean checkAge,
        boolean hasBreakProgress
    ) {
        if (cachedSize == 0) {
            return null;
        }
        if (hasBreakProgress) {
            invalidate(posLong);
            return null;
        }
        synchronized (indexLock) {
            Slot<S> slot = byPos.get(posLong);
            if (slot == null) {
                return null;
            }
            if (expectedType != null && slot.blockEntityType != null && slot.blockEntityType != expectedType) {
                removeLocked(posLong);
                return null;
            }
            if (checkBlockState && slot.blockState != expectedBlockState) {
                removeLocked(posLong);
                return null;
            }
            if (checkAge) {
                long age = currentTick - slot.lastExtractTick;
                if (age < 0L || age > maxAgeTicks) {
                    removeLocked(posLong);
                    return null;
                }
            }
            byPos.getAndMoveToLast(posLong);
            return slot.state;
        }
    }

    public void put(BlockPos pos, S state, @Nullable Object blockEntityType) {
        if (pos == null || state == null) {
            return;
        }
        put(pos.asLong(), pos.getX() >> 4, pos.getZ() >> 4, state, blockEntityType, null, 0L);
    }

    public void put(long posLong, S state, @Nullable Object blockEntityType) {
        if (state == null) {
            return;
        }
        put(posLong, BlockPos.getX(posLong) >> 4, BlockPos.getZ(posLong) >> 4, state, blockEntityType, null, 0L);
    }

    public void put(
        long posLong,
        S state,
        @Nullable Object blockEntityType,
        @Nullable Object blockState,
        long currentTick
    ) {
        if (state == null) {
            return;
        }
        put(posLong, BlockPos.getX(posLong) >> 4, BlockPos.getZ(posLong) >> 4, state, blockEntityType, blockState, currentTick);
    }

    private void put(
        long posLong,
        int chunkX,
        int chunkZ,
        S state,
        @Nullable Object blockEntityType,
        @Nullable Object blockState,
        long currentTick
    ) {
        long chunkKey = chunkKey(chunkX, chunkZ);
        synchronized (indexLock) {
            Slot<S> existing = byPos.getAndMoveToLast(posLong);
            if (existing != null) {
                existing.state = state;
                existing.blockEntityType = blockEntityType;
                existing.blockState = blockState;
                existing.lastExtractTick = currentTick;
                return;
            }
            while (byPos.size() >= maxEntries) {
                evictOldestLocked();
            }
            byPos.putAndMoveToLast(posLong, new Slot<>(state, blockEntityType, blockState, currentTick));
            LongOpenHashSet bucket = chunkIndex.get(chunkKey);
            if (bucket == null) {
                bucket = new LongOpenHashSet();
                chunkIndex.put(chunkKey, bucket);
            }
            bucket.add(posLong);
            cachedSize = byPos.size();
        }
    }

    private void evictOldestLocked() {
        if (byPos.isEmpty()) {
            return;
        }
        long oldestKey = byPos.firstLongKey();
        byPos.removeFirst();
        removeFromChunkIndexLocked(oldestKey);
    }

    public void invalidate(BlockPos pos) {
        if (pos == null || cachedSize == 0) {
            return;
        }
        invalidate(pos.asLong());
    }

    public void invalidate(long posLong) {
        if (cachedSize == 0) {
            return;
        }
        synchronized (indexLock) {
            removeLocked(posLong);
        }
    }

    private void removeLocked(long posLong) {
        if (byPos.remove(posLong) == null) {
            return;
        }
        removeFromChunkIndexLocked(posLong);
        cachedSize = byPos.size();
    }

    private void removeFromChunkIndexLocked(long posLong) {
        long chunkKey = chunkKey(BlockPos.getX(posLong) >> 4, BlockPos.getZ(posLong) >> 4);
        LongOpenHashSet bucket = chunkIndex.get(chunkKey);
        if (bucket != null) {
            bucket.remove(posLong);
            if (bucket.isEmpty()) {
                chunkIndex.remove(chunkKey);
            }
        }
    }

    public void invalidateChunk(int chunkX, int chunkZ) {
        if (cachedSize == 0) {
            return;
        }
        long chunkKey = chunkKey(chunkX, chunkZ);
        synchronized (indexLock) {
            LongOpenHashSet removed = chunkIndex.remove(chunkKey);
            if (removed != null) {
                for (var it = removed.longIterator(); it.hasNext(); ) {
                    byPos.remove(it.nextLong());
                }
                cachedSize = byPos.size();
            }
        }
    }

    public void clear() {
        synchronized (indexLock) {
            chunkIndex.clear();
            byPos.clear();
            cachedSize = 0;
        }
    }

    public int size() {
        return cachedSize;
    }

    public int getMaxEntries() {
        return maxEntries;
    }

    public int getMaxAgeTicks() {
        return maxAgeTicks;
    }

    private static long chunkKey(int chunkX, int chunkZ) {
        return ((long) chunkX & 0xFFFFFFFFL) | (((long) chunkZ & 0xFFFFFFFFL) << 32);
    }
}
