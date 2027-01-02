package com.oalgocraft.core.light;

import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import net.minecraft.world.level.chunk.DataLayer;

/**
 * Duck interface implemented by {@code DataLayerStorageMapMixin} to expose the backing
 * {@link Long2ObjectOpenHashMap} and optional immutable copy-on-write shard map without reflection
 * or access transformers.
 */
public interface DataLayerStorageMapAccess {
    Long2ObjectOpenHashMap<DataLayer> oalgo$getBackingMap();

    ShardedDataLayerMap oalgo$getCowMap();

    void oalgo$setCowMap(ShardedDataLayerMap cowMap);
}
