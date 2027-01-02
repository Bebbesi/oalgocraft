package com.oalgocraft.core.light;

import net.minecraft.world.level.lighting.DataLayerStorageMap;
import net.minecraft.world.level.lighting.SkyLightSectionStorage;

/**
 * Zero-AT, zero-reflection factory accessing {@code protected static final}
 * {@link SkyLightSectionStorage.SkyDataLayerStorageMap} via standard Java subclass visibility.
 * Never instantiated.
 */
public final class SkyLightStorageFactory extends SkyLightSectionStorage {
    private SkyLightStorageFactory() {
        super(null);
        throw new AssertionError("Utility class");
    }

    public static boolean isSkyMap(Object map) {
        return map instanceof SkyDataLayerStorageMap;
    }

    public static DataLayerStorageMap<?> newCowSkyMap(
            ShardedDataLayerMap cowMap,
            ShardedTopSectionsMap cowTop,
            int currentLowestY
    ) {
        SkyDataLayerStorageMap copy = new SkyDataLayerStorageMap(
                ShardedDataLayerMap.EMPTY_BACKING_MAP,
                ShardedTopSectionsMap.EMPTY_TOP_MAP,
                currentLowestY);
        ((DataLayerStorageMapAccess) (Object) copy).oalgo$setCowMap(cowMap);
        ((SkyDataLayerStorageMapAccess) (Object) copy).oalgo$setCowTopSections(cowTop);
        return copy;
    }
}
