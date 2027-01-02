package com.oalgocraft.core.light;

import it.unimi.dsi.fastutil.longs.LongOpenHashSet;

/**
 * Duck interface implemented by {@code SkyLightSectionStorageMixin} so
 * {@code LayerLightSectionStorageMixin} can drain dirty sky-light columns during
 * {@code swapSectionMap()} without mixin inheritance coupling or reflection.
 */
public interface SkyLightSectionStorageAccess {
    LongOpenHashSet oalgo$getDirtyTopColumns();

    void oalgo$clearDirtyTopColumns();
}
