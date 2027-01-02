package com.oalgocraft.core.light;

import it.unimi.dsi.fastutil.longs.Long2IntOpenHashMap;

/**
 * Duck interface implemented by {@code SkyDataLayerStorageMapMixin} to expose {@code currentLowestY},
 * the backing {@code topSections} map, and the optional immutable copy-on-write sharded top-sections
 * snapshot without reflection or access transformers.
 */
public interface SkyDataLayerStorageMapAccess {
    int oalgo$getCurrentLowestY();

    Long2IntOpenHashMap oalgo$getTopSectionsMap();

    ShardedTopSectionsMap oalgo$getCowTopSections();

    void oalgo$setCowTopSections(ShardedTopSectionsMap cowTopSections);
}
