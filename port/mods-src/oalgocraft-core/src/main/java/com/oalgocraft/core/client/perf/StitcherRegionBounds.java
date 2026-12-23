package com.oalgocraft.core.client.perf;

/**
 * Duck interface implemented by {@code Stitcher$Region} via {@code StitcherRegionMixin} to expose
 * per-subtree free-space upper bounds for O(1) pruning of full or too-small guillotine subtrees.
 */
public interface StitcherRegionBounds {
    int oalgocraft$getMaxFreeWidth();

    int oalgocraft$getMaxFreeHeight();
}
