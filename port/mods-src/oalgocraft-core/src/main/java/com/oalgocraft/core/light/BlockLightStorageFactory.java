package com.oalgocraft.core.light;

import net.minecraft.world.level.lighting.BlockLightSectionStorage;
import net.minecraft.world.level.lighting.DataLayerStorageMap;

/**
 * Zero-AT, zero-reflection factory accessing {@code protected static final}
 * {@link BlockLightSectionStorage.BlockDataLayerStorageMap} via standard Java subclass visibility.
 * Never instantiated.
 */
public final class BlockLightStorageFactory extends BlockLightSectionStorage {
    private BlockLightStorageFactory() {
        super(null);
        throw new AssertionError("Utility class");
    }

    public static boolean isBlockMap(Object map) {
        return map instanceof BlockDataLayerStorageMap;
    }

    public static DataLayerStorageMap<?> newCowBlockMap(ShardedDataLayerMap cowMap) {
        BlockDataLayerStorageMap copy = new BlockDataLayerStorageMap(ShardedDataLayerMap.EMPTY_BACKING_MAP);
        ((DataLayerStorageMapAccess) (Object) copy).oalgo$setCowMap(cowMap);
        return copy;
    }
}
