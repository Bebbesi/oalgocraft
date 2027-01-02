package com.oalgocraft.core.light;

import it.unimi.dsi.fastutil.HashCommon;
import it.unimi.dsi.fastutil.longs.Long2IntMap;
import it.unimi.dsi.fastutil.longs.Long2IntMaps;
import it.unimi.dsi.fastutil.longs.Long2IntOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongIterator;
import it.unimi.dsi.fastutil.longs.LongSet;
import it.unimi.dsi.fastutil.objects.ObjectIterator;

/**
 * Strictly immutable, lock-free, 64-shard copy-on-write snapshot of
 * {@code SkyLightSectionStorage.SkyDataLayerStorageMap.topSections}.
 *
 * <p>Uses {@link #ABSENT} ({@link Integer#MIN_VALUE}) as the internal per-shard sentinel so that
 * lowering {@code currentLowestY} in {@code SkyLightSectionStorage.onNodeAdded(long)} requires zero
 * shard copies: absent columns automatically resolve to the snapshot's {@code currentLowestY}.
 * Because MC 26.4 {@code SectionPos.y} is a 20-bit signed integer {@code [-524288, 524287]}, valid
 * top-section values {@code y + 1} lie in {@code [-524287, 524288]} and can never collide with
 * {@link Integer#MIN_VALUE}.
 */
public final class ShardedTopSectionsMap {
    public static final int SHARD_COUNT = 64;
    public static final int SHARD_MASK = SHARD_COUNT - 1;
    public static final int ABSENT = Integer.MIN_VALUE;
    private static final int INITIAL_SHARD_CAPACITY = 8;

    /**
     * Shared immutable empty {@link Long2IntOpenHashMap} passed to lightweight CoW
     * {@code SkyDataLayerStorageMap} snapshots. Overrides {@link #defaultReturnValue(int)} as a
     * no-op because {@code SkyDataLayerStorageMap.<init>} calls {@code topSections.defaultReturnValue(currentLowestY)},
     * ensuring zero shared mutable state or cross-dimension races.
     */
    public static final Long2IntOpenHashMap EMPTY_TOP_MAP = new Long2IntOpenHashMap(0) {
        @Override
        public void defaultReturnValue(int rv) {
            // Intentional no-op: immutable shared empty sentinel.
        }
    };

    /**
     * Singleton empty immutable snapshot (all 64 shards {@code null}).
     */
    public static final ShardedTopSectionsMap EMPTY = new ShardedTopSectionsMap(newShardArray());

    private final Long2IntOpenHashMap[] shards;

    private ShardedTopSectionsMap(Long2IntOpenHashMap[] shards) {
        this.shards = shards;
    }

    private static Long2IntOpenHashMap[] newShardArray() {
        return new Long2IntOpenHashMap[SHARD_COUNT];
    }

    private static Long2IntOpenHashMap newShard(int initialCapacity) {
        Long2IntOpenHashMap shard = new Long2IntOpenHashMap(initialCapacity);
        shard.defaultReturnValue(ABSENT);
        return shard;
    }

    /**
     * Maps a column key ({@code SectionPos.getZeroNode(sectionPos)}) to its shard index in
     * {@code [0, 63]}.
     */
    public static int shardIndex(long zeroNode) {
        return (int) HashCommon.mix(zeroNode >>> 20) & SHARD_MASK;
    }

    /**
     * Builds an immutable snapshot containing all column entries from {@code backingTopSections}.
     */
    public static ShardedTopSectionsMap fromMap(Long2IntOpenHashMap backingTopSections) {
        if (backingTopSections == null || backingTopSections.isEmpty()) {
            return EMPTY;
        }
        Long2IntOpenHashMap[] shards = newShardArray();
        ObjectIterator<Long2IntMap.Entry> it = Long2IntMaps.fastIterator(backingTopSections);
        while (it.hasNext()) {
            Long2IntMap.Entry entry = it.next();
            long col = entry.getLongKey();
            int topY = entry.getIntValue();
            int idx = shardIndex(col);
            Long2IntOpenHashMap shard = shards[idx];
            if (shard == null) {
                shard = newShard(INITIAL_SHARD_CAPACITY);
                shards[idx] = shard;
            }
            shard.put(col, topY);
        }
        return new ShardedTopSectionsMap(shards);
    }

    /**
     * Lock-free lookup matching {@code SkyDataLayerStorageMap.topSections.get(zeroNode)} where
     * absent columns return {@code currentLowestY}.
     */
    public int get(long zeroNode, int currentLowestY) {
        Long2IntOpenHashMap shard = this.shards[shardIndex(zeroNode)];
        if (shard == null) {
            return currentLowestY;
        }
        int val = shard.get(zeroNode);
        return val == ABSENT ? currentLowestY : val;
    }

    /**
     * Produces a new immutable snapshot by applying only the column keys in {@code dirtyColumns}
     * from {@code backingTopSections}.
     *
     * <p>During ordinary light propagation inside already-loaded chunks (no section add/remove),
     * {@code dirtyColumns} is empty and this returns {@code this} with zero allocations.
     */
    public ShardedTopSectionsMap applyDelta(
            LongSet dirtyColumns,
            Long2IntOpenHashMap backingTopSections
    ) {
        if (dirtyColumns == null || dirtyColumns.isEmpty()) {
            return this;
        }
        Long2IntOpenHashMap[] nextShards = null;
        long clonedMask = 0L;

        LongIterator it = dirtyColumns.iterator();
        while (it.hasNext()) {
            long col = it.nextLong();
            int val = backingTopSections.getOrDefault(col, ABSENT);
            int idx = shardIndex(col);
            long bit = 1L << idx;
            boolean alreadyCloned = (clonedMask & bit) != 0L;

            Long2IntOpenHashMap shard =
                    nextShards != null ? nextShards[idx] : this.shards[idx];

            if (!alreadyCloned) {
                int existing = shard == null ? ABSENT : shard.get(col);
                if (existing == val) {
                    continue;
                }
                if (nextShards == null) {
                    nextShards = this.shards.clone();
                }
                if (shard == null) {
                    // val != ABSENT because existing == ABSENT and existing != val.
                    shard = newShard(INITIAL_SHARD_CAPACITY);
                } else {
                    shard = shard.clone();
                }
                nextShards[idx] = shard;
                clonedMask |= bit;
            }

            if (val != ABSENT) {
                shard.put(col, val);
            } else {
                shard.remove(col);
            }
        }

        if (nextShards == null) {
            return this;
        }

        long mask = clonedMask;
        while (mask != 0L) {
            int idx = Long.numberOfTrailingZeros(mask);
            Long2IntOpenHashMap shard = nextShards[idx];
            if (shard != null && shard.isEmpty()) {
                nextShards[idx] = null;
            }
            mask &= mask - 1L;
        }
        return new ShardedTopSectionsMap(nextShards);
    }

    /**
     * Materializes a standalone mutable {@link Long2IntOpenHashMap} configured with
     * {@code defaultReturnValue(currentLowestY)} (used defensively if external code calls
     * {@code SkyDataLayerStorageMap.copy()} on a CoW snapshot).
     */
    public Long2IntOpenHashMap toBackingMap(int currentLowestY) {
        int total = size();
        Long2IntOpenHashMap out = new Long2IntOpenHashMap(total);
        out.defaultReturnValue(currentLowestY);
        if (total == 0) {
            return out;
        }
        for (int i = 0; i < SHARD_COUNT; i++) {
            Long2IntOpenHashMap shard = this.shards[i];
            if (shard != null && !shard.isEmpty()) {
                out.putAll(shard);
            }
        }
        return out;
    }

    public int size() {
        int total = 0;
        for (int i = 0; i < SHARD_COUNT; i++) {
            Long2IntOpenHashMap shard = this.shards[i];
            if (shard != null) {
                total += shard.size();
            }
        }
        return total;
    }

    public int activeShardCount() {
        int count = 0;
        for (int i = 0; i < SHARD_COUNT; i++) {
            if (this.shards[i] != null) {
                count++;
            }
        }
        return count;
    }

    int sharedShardSlots(ShardedTopSectionsMap other) {
        int shared = 0;
        for (int i = 0; i < SHARD_COUNT; i++) {
            if (this.shards[i] == other.shards[i]) {
                shared++;
            }
        }
        return shared;
    }
}
