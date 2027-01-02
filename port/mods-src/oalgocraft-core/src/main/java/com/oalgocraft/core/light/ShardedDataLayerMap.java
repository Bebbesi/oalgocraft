package com.oalgocraft.core.light;

import it.unimi.dsi.fastutil.HashCommon;
import it.unimi.dsi.fastutil.longs.Long2ObjectMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectMaps;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongIterator;
import it.unimi.dsi.fastutil.longs.LongSet;
import it.unimi.dsi.fastutil.objects.ObjectIterator;
import net.minecraft.world.level.chunk.DataLayer;

/**
 * Strictly immutable, lock-free, column-sharded copy-on-write snapshot of a lighting
 * {@link Long2ObjectOpenHashMap}{@code <DataLayer>}.
 *
 * <p>Eliminates vanilla {@code LayerLightSectionStorage.swapSectionMap()} monolithic map cloning
 * (S10: ~2,068 MiB / 168s) while preserving 100% snapshot isolation for concurrent lock-free readers
 * across server ticks, chunk workers, Distant Horizons LOD builders, client meshers, and Sable
 * sub-level plots.
 *
 * <p>All vertical sections in a chunk column {@code (sx, *, sz)} map to the same shard via
 * {@code sectionPos >>> 20} (dropping the 20-bit section Y coordinate), so lighting or unloading an
 * entire 24-section chunk column dirties at most 1 of 256 shards (~1 KiB shard table + 1 small
 * shard clone vs. ~512–768 KiB monolithic clone). Empty shards are stored as {@code null} so empty
 * dimensions and small Sable plots allocate zero shard maps.
 */
public final class ShardedDataLayerMap {
    public static final int SHARD_COUNT = 256;
    public static final int SHARD_MASK = SHARD_COUNT - 1;
    private static final int INITIAL_SHARD_CAPACITY = 8;

    /**
     * Shared read-only empty backing map passed to lightweight CoW {@code DataLayerStorageMap}
     * snapshots so constructing a visible snapshot allocates no hash table. Never mutated.
     */
    public static final Long2ObjectOpenHashMap<DataLayer> EMPTY_BACKING_MAP = new Long2ObjectOpenHashMap<>(0);

    /**
     * Singleton empty immutable snapshot (all 256 shards {@code null}).
     */
    public static final ShardedDataLayerMap EMPTY = new ShardedDataLayerMap(newShardArray());

    private final Long2ObjectOpenHashMap<DataLayer>[] shards;

    private ShardedDataLayerMap(Long2ObjectOpenHashMap<DataLayer>[] shards) {
        this.shards = shards;
    }

    @SuppressWarnings("unchecked")
    private static Long2ObjectOpenHashMap<DataLayer>[] newShardArray() {
        return (Long2ObjectOpenHashMap<DataLayer>[]) new Long2ObjectOpenHashMap<?>[SHARD_COUNT];
    }

    /**
     * Maps any packed {@code SectionPos} to its column-aligned shard index in {@code [0, 255]}.
     *
     * <p>In MC 26.4 {@code SectionPos.asLong(x, y, z)}, the low 20 bits hold {@code y}, bits
     * {@code 20..41} hold {@code z}, and bits {@code 42..63} hold {@code x}. Shifting right by 20
     * discards {@code y} cleanly (identical column key to {@code SectionPos.getZeroNode(pos)})
     * before applying {@link HashCommon#mix(long)} for uniform distribution across all 256 shards.
     */
    public static int shardIndex(long sectionPos) {
        return (int) HashCommon.mix(sectionPos >>> 20) & SHARD_MASK;
    }

    /**
     * Builds an immutable snapshot containing all entries from {@code backingMap}.
     */
    public static ShardedDataLayerMap fromMap(Long2ObjectOpenHashMap<DataLayer> backingMap) {
        if (backingMap == null || backingMap.isEmpty()) {
            return EMPTY;
        }
        Long2ObjectOpenHashMap<DataLayer>[] shards = newShardArray();
        ObjectIterator<Long2ObjectMap.Entry<DataLayer>> it = Long2ObjectMaps.fastIterator(backingMap);
        while (it.hasNext()) {
            Long2ObjectMap.Entry<DataLayer> entry = it.next();
            long key = entry.getLongKey();
            DataLayer val = entry.getValue();
            if (val == null) {
                continue;
            }
            int idx = shardIndex(key);
            Long2ObjectOpenHashMap<DataLayer> shard = shards[idx];
            if (shard == null) {
                shard = new Long2ObjectOpenHashMap<>(INITIAL_SHARD_CAPACITY);
                shards[idx] = shard;
            }
            shard.put(key, val);
        }
        return new ShardedDataLayerMap(shards);
    }

    /**
     * Lock-free snapshot lookup equivalent to {@link Long2ObjectOpenHashMap#get(long)}.
     */
    public DataLayer get(long sectionPos) {
        Long2ObjectOpenHashMap<DataLayer> shard = this.shards[shardIndex(sectionPos)];
        return shard == null ? null : shard.get(sectionPos);
    }

    /**
     * Lock-free snapshot membership check equivalent to {@link Long2ObjectOpenHashMap#containsKey(long)}.
     */
    public boolean containsKey(long sectionPos) {
        Long2ObjectOpenHashMap<DataLayer> shard = this.shards[shardIndex(sectionPos)];
        return shard != null && shard.containsKey(sectionPos);
    }

    /**
     * Produces a new immutable snapshot by applying only the keys in {@code changedSections} from
     * the authoritative {@code backingMap}.
     *
     * <p>Never mutates {@code this} or any shard reachable from {@code this}. Returns {@code this}
     * with zero allocations if {@code changedSections} is empty or every dirty key matches the
     * existing reference already stored in {@code this}.
     */
    public ShardedDataLayerMap applyDelta(
            LongSet changedSections,
            Long2ObjectOpenHashMap<DataLayer> backingMap
    ) {
        if (changedSections == null || changedSections.isEmpty()) {
            return this;
        }
        Long2ObjectOpenHashMap<DataLayer>[] nextShards = null;
        // 256-bit stack-allocated bitmask tracking shards already cloned during this swap.
        long m0 = 0L;
        long m1 = 0L;
        long m2 = 0L;
        long m3 = 0L;

        LongIterator it = changedSections.iterator();
        while (it.hasNext()) {
            long key = it.nextLong();
            DataLayer val = backingMap.get(key);
            int idx = shardIndex(key);
            int word = idx >>> 6;
            long bit = 1L << (idx & 63);
            boolean alreadyCloned = switch (word) {
                case 0 -> (m0 & bit) != 0L;
                case 1 -> (m1 & bit) != 0L;
                case 2 -> (m2 & bit) != 0L;
                default -> (m3 & bit) != 0L;
            };

            Long2ObjectOpenHashMap<DataLayer> shard =
                    nextShards != null ? nextShards[idx] : this.shards[idx];

            if (!alreadyCloned) {
                DataLayer existing = shard == null ? null : shard.get(key);
                if (existing == val) {
                    continue;
                }
                if (nextShards == null) {
                    nextShards = this.shards.clone();
                }
                if (shard == null) {
                    // val is guaranteed non-null because existing was null and existing != val.
                    shard = new Long2ObjectOpenHashMap<>(INITIAL_SHARD_CAPACITY);
                } else {
                    shard = shard.clone();
                }
                nextShards[idx] = shard;
                switch (word) {
                    case 0 -> m0 |= bit;
                    case 1 -> m1 |= bit;
                    case 2 -> m2 |= bit;
                    default -> m3 |= bit;
                }
            }

            if (val != null) {
                shard.put(key, val);
            } else {
                shard.remove(key);
            }
        }

        if (nextShards == null) {
            return this;
        }

        pruneEmptyShards(nextShards, 0, m0);
        pruneEmptyShards(nextShards, 64, m1);
        pruneEmptyShards(nextShards, 128, m2);
        pruneEmptyShards(nextShards, 192, m3);
        return new ShardedDataLayerMap(nextShards);
    }

    private static void pruneEmptyShards(
            Long2ObjectOpenHashMap<DataLayer>[] shards,
            int baseIndex,
            long mask
    ) {
        while (mask != 0L) {
            int bit = Long.numberOfTrailingZeros(mask);
            int idx = baseIndex + bit;
            Long2ObjectOpenHashMap<DataLayer> shard = shards[idx];
            if (shard != null && shard.isEmpty()) {
                shards[idx] = null;
            }
            mask &= mask - 1L;
        }
    }

    /**
     * Materializes a standalone mutable {@link Long2ObjectOpenHashMap} containing all entries in
     * this snapshot (used defensively if external code calls {@code visibleSectionData.copy()}).
     */
    public Long2ObjectOpenHashMap<DataLayer> toBackingMap() {
        int total = size();
        if (total == 0) {
            return new Long2ObjectOpenHashMap<>(0);
        }
        Long2ObjectOpenHashMap<DataLayer> out = new Long2ObjectOpenHashMap<>(total);
        for (int i = 0; i < SHARD_COUNT; i++) {
            Long2ObjectOpenHashMap<DataLayer> shard = this.shards[i];
            if (shard != null && !shard.isEmpty()) {
                out.putAll(shard);
            }
        }
        return out;
    }

    public int size() {
        int total = 0;
        for (int i = 0; i < SHARD_COUNT; i++) {
            Long2ObjectOpenHashMap<DataLayer> shard = this.shards[i];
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

    /**
     * Package-private diagnostic helper returning how many of the 256 shard slots share the exact
     * same reference (including matching {@code null} slots) between two snapshots.
     */
    int sharedShardSlots(ShardedDataLayerMap other) {
        int shared = 0;
        for (int i = 0; i < SHARD_COUNT; i++) {
            if (this.shards[i] == other.shards[i]) {
                shared++;
            }
        }
        return shared;
    }
}
