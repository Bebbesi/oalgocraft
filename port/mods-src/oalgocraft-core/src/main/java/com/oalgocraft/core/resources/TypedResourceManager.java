package com.oalgocraft.core.resources;

import net.minecraft.server.packs.PackType;

/**
 * Implemented by {@code MultiPackResourceManagerMixin} so caches such as {@code TagModelCache}
 * can determine in O(1) whether a {@code ResourceManager} serves {@link PackType#CLIENT_RESOURCES}
 * or {@link PackType#SERVER_DATA}.
 */
public interface TypedResourceManager {
    PackType oalgo$getPackType();
}
