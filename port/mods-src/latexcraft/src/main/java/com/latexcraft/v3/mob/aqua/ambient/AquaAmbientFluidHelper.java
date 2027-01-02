package com.latexcraft.v3.mob.aqua.ambient;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.fluid.ModMoltenFluidV3;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.util.Mth;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.border.WorldBorder;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.neoforged.neoforge.common.Tags;
import org.jspecify.annotations.Nullable;

/**
 * Pure-Java, zero-GC fluid, world-border, and spawn-safety utilities shared across the 3 V3
 * Bioluminescent Ambient Aquatic &amp; Cave-Aquifer species.
 *
 * <p>Accepts water, v1 liquid latex, v2 black/white liquid latex, and liquid goo while strictly
 * excluding vanilla lava and V3 molten black latex lava ({@link ModMoltenFluidV3}). Dedicated-server
 * safe with zero client imports.
 */
public final class AquaAmbientFluidHelper {

    public static final double BORDER_MARGIN = 3.0;

    private AquaAmbientFluidHelper() {}

    /**
     * Returns {@code true} if {@code fluidState} is a habitable cool liquid (water, liquid latex,
     * black/white latex, liquid goo, or non-lava custom fluid), strictly excluding lava and V3
     * molten black latex lava.
     */
    public static boolean isHabitableFluid(@Nullable FluidState fluidState) {
        if (fluidState == null || fluidState.isEmpty() || fluidState.is(Tags.Fluids.LAVA)) {
            return false;
        }
        Fluid fluid = fluidState.getType();
        if (ModMoltenFluidV3.isMoltenLatexFluid(fluid)) {
            return false;
        }
        return fluidState.is(Tags.Fluids.WATER)
                || ModFluidsV2.isAnyV2Fluid(fluid)
                || FluidRegistry.isLatexFluid(fluid)
                || !fluidState.isEmpty();
    }

    /**
     * Returns {@code true} if {@code fluidState} is a hazardous volcanic/molten fluid that ambient
     * aquatic species must actively steer away from.
     */
    public static boolean isHazardousFluid(@Nullable FluidState fluidState) {
        if (fluidState == null || fluidState.isEmpty()) {
            return false;
        }
        return fluidState.is(Tags.Fluids.LAVA)
                || ModMoltenFluidV3.isMoltenLatexFluid(fluidState.getType());
    }

    /**
     * Checks chunk-loaded, build-height, and world-border safety for natural spawn placement
     * without triggering synchronous chunk generation.
     */
    public static boolean isSafeSpawnChunkPosition(
            @Nullable ServerLevelAccessor level,
            @Nullable BlockPos pos
    ) {
        if (level == null || pos == null) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos) || !level.getWorldBorder().isWithinBounds(pos)) {
            return false;
        }
        return level.hasChunk(
                SectionPos.blockToSectionCoord(pos.getX()),
                SectionPos.blockToSectionCoord(pos.getZ())
        );
    }

    /**
     * Checks whether the block coordinate {@code (x, y, z)} lies in a loaded chunk containing a
     * habitable non-hazardous fluid, using the caller's reusable {@link BlockPos.MutableBlockPos}.
     */
    public static boolean isHabitableFluidAt(
            Level level,
            BlockPos.MutableBlockPos probe,
            double x,
            double y,
            double z
    ) {
        int bx = Mth.floor(x);
        int by = Math.clamp(Mth.floor(y), level.getMinY() + 1, level.getMaxY() - 2);
        int bz = Mth.floor(z);
        probe.set(bx, by, bz);
        if (level.isOutsideBuildHeight(probe) || !level.isLoaded(probe)) {
            return false;
        }
        return isHabitableFluid(level.getFluidState(probe));
    }

    /** Clamps an X coordinate comfortably inside the active world border. */
    public static double clampBorderX(Level level, double x) {
        WorldBorder border = level.getWorldBorder();
        double lo = border.getMinX() + BORDER_MARGIN;
        double hi = border.getMaxX() - BORDER_MARGIN;
        return lo <= hi ? Math.clamp(x, lo, hi) : (border.getMinX() + border.getMaxX()) * 0.5;
    }

    /** Clamps a Z coordinate comfortably inside the active world border. */
    public static double clampBorderZ(Level level, double z) {
        WorldBorder border = level.getWorldBorder();
        double lo = border.getMinZ() + BORDER_MARGIN;
        double hi = border.getMaxZ() - BORDER_MARGIN;
        return lo <= hi ? Math.clamp(z, lo, hi) : (border.getMinZ() + border.getMaxZ()) * 0.5;
    }

    /**
     * Computes a pure-Java separation/cohesion steering blend factor in {@code [0, 1]} given squared
     * distance to a shoal neighbor and desired comfortable spacing.
     */
    public static double computeSeparationWeight(double distSq, double minSpacing) {
        if (!Double.isFinite(distSq) || !Double.isFinite(minSpacing) || minSpacing <= 0.0) {
            return 0.0;
        }
        double minSq = minSpacing * minSpacing;
        if (distSq <= 1.0E-6) {
            return 1.0;
        }
        if (distSq >= minSq) {
            return 0.0;
        }
        double dist = Math.sqrt(distSq);
        return Math.clamp((minSpacing - dist) / minSpacing, 0.0, 1.0);
    }
}
