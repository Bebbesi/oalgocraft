package com.oalgocraft.core.worldgen;

import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;

/**
 * Duck interface mixed into package-private {@code SplineFunction$PointSplineInput} to allow
 * re-entrant thread-local reuse without Access Transformers or reflection.
 */
public interface SplinePointInputAccess {
    /**
     * Resets this scratch input for a new point evaluation and fills {@code [0, coordinateCount)}
     * of its coordinate cache with {@link Float#NaN}, growing the backing array if needed.
     */
    void oalgo$reset(SamplerContext context, int blockX, int blockY, int blockZ, int coordinateCount);

    /**
     * Clears the transient {@link SamplerContext} reference before returning to the thread-local
     * stack so pooled slots never retain worldgen arenas across chunks or world unloads.
     */
    void oalgo$clearContext();
}
