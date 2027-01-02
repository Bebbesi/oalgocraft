package com.oalgocraft.core.light;

import net.minecraft.world.level.lighting.DataLayerStorageMap;

/**
 * Duck interface implemented by {@code LayerLightSectionStorageMixin} to read the volatile
 * {@code visibleSectionData} snapshot cleanly from {@code SkyLightSectionStorageMixin} without
 * reflection, access transformers, or mixin superclass constructors.
 */
public interface LayerLightSectionStorageAccess {
    DataLayerStorageMap<?> oalgo$getVisibleSectionData();
}
