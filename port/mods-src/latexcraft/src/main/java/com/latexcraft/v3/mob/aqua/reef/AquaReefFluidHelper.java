package com.latexcraft.v3.mob.aqua.reef;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.fluid.ModMoltenFluidV3;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.neoforged.neoforge.common.Tags;
import org.jspecify.annotations.Nullable;

/**
 * Shared dedicated-server-safe fluid, spawning, and aquatic steering helper for the 3 LatexCraft
 * V3 Bioluminescent Reef Aquatic Creatures ({@code v3_crystal_reef_seahorse},
 * {@code v3_phosphor_nautilus}, {@code v3_glowing_sea_dragon}).
 *
 * <p>Supports swimming and breathing in vanilla water as well as all non-molten LatexCraft liquid
 * latex and liquid goo fluids while strictly excluding lava and molten black latex.
 */
public final class AquaReefFluidHelper {

    /** Zero-allocation per-thread spawn-probe coordinate reused across natural spawn checks. */
    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private AquaReefFluidHelper() {}

    /**
     * Returns {@code true} if {@code fluidState} is safe and swimmable for bioluminescent reef
     * creatures: vanilla water, creamy liquid latex, black/white liquid latex, liquid goo, or any
     * non-molten {@code #c:latex} fluid (never lava or molten black latex).
     */
    public static boolean isSwimmableFluid(@Nullable FluidState fluidState) {
        if (fluidState == null || fluidState.isEmpty()) {
            return false;
        }
        if (fluidState.is(Tags.Fluids.LAVA)) {
            return false;
        }
        Fluid fluid = fluidState.getType();
        if (fluid == Fluids.LAVA || ModMoltenFluidV3.isMoltenLatexFluid(fluid)) {
            return false;
        }
        return fluid == Fluids.WATER
                || fluidState.is(Tags.Fluids.WATER)
                || fluidState.is(FluidRegistry.FLUID_TAG_LATEX)
                || FluidRegistry.isLatexFluid(fluid)
                || ModFluidsV2.isAnyV2Fluid(fluid);
    }

    /**
     * Returns {@code true} if {@code fluid} is a swimmable/breathable water or liquid-latex fluid.
     */
    public static boolean isSwimmableFluid(@Nullable Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return false;
        }
        if (ModMoltenFluidV3.isMoltenLatexFluid(fluid)) {
            return false;
        }
        return isSwimmableFluid(fluid.defaultFluidState());
    }

    /**
     * Zero-allocation spawn predicate allowing reef species to spawn inside water, liquid latex,
     * or liquid goo (and just above liquid basins when needed), strictly excluding lava and molten
     * latex.
     */
    public static <T extends Mob> boolean checkReefAquaticSpawnRules(
            EntityType<T> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        if (isSwimmableFluid(level.getFluidState(pos))) {
            return true;
        }
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos checkPos = SPAWN_CHECK_POS.get();
        checkPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(checkPos)) {
            return false;
        }
        return isSwimmableFluid(level.getFluidState(checkPos));
    }

    /**
     * Checks whether {@code mob} is currently immersed in water or any non-molten liquid latex /
     * liquid goo block without allocating a {@link BlockPos}.
     */
    public static boolean isEntityInSwimmableLiquid(Mob mob, BlockPos.MutableBlockPos probePos) {
        if (mob == null) {
            return false;
        }
        if (mob.isInWater()) {
            return true;
        }
        Level level = mob.level();
        int bx = Mth.floor(mob.getX());
        int bz = Mth.floor(mob.getZ());
        int midY = Math.clamp(
                Mth.floor(mob.getY() + mob.getBbHeight() * 0.45),
                level.getMinY() + 1,
                level.getMaxY() - 2);
        probePos.set(bx, midY, bz);
        if (!level.isOutsideBuildHeight(probePos)
                && level.isLoaded(probePos)
                && isSwimmableFluid(level.getFluidState(probePos))) {
            return true;
        }
        int feetY = Math.clamp(Mth.floor(mob.getY() + 0.05), level.getMinY() + 1, level.getMaxY() - 2);
        if (feetY != midY) {
            probePos.set(bx, feetY, bz);
            return !level.isOutsideBuildHeight(probePos)
                    && level.isLoaded(probePos)
                    && isSwimmableFluid(level.getFluidState(probePos));
        }
        return false;
    }

    /**
     * Checks whether a world coordinate lies inside a loaded swimmable water or liquid-latex cell
     * without allocating a {@link BlockPos}.
     */
    public static boolean isLoadedSwimmableCoordinate(
            Level level,
            double x,
            double y,
            double z,
            BlockPos.MutableBlockPos probePos
    ) {
        int bx = Mth.floor(x);
        int by = Mth.floor(y);
        int bz = Mth.floor(z);
        probePos.set(bx, by, bz);
        if (level.isOutsideBuildHeight(probePos) || !level.isLoaded(probePos)) {
            return false;
        }
        return isSwimmableFluid(level.getFluidState(probePos));
    }

    // -------------------------------------------------------------------------
    // Pure-Java Aquatic Steering & Sync Math (Zero-GC, Unit-Testable)
    // -------------------------------------------------------------------------

    /** Smoothly steps {@code currentYaw} toward {@code targetYaw} bounded by {@code maxStepDeg}. */
    public static float stepYawTowards(float currentYaw, float targetYaw, float maxStepDeg) {
        if (!Float.isFinite(currentYaw) || !Float.isFinite(targetYaw)) {
            return 0.0F;
        }
        float step = Math.max(0.5F, Float.isFinite(maxStepDeg) ? maxStepDeg : 12.0F);
        float delta = Mth.wrapDegrees(targetYaw - currentYaw);
        return currentYaw + Math.clamp(delta, -step, step);
    }

    /** Computes a bounded vertical pitch angle in radians from vertical swim velocity. */
    public static float computeVerticalPitch(double velocityY, float maxRadians) {
        if (!Double.isFinite(velocityY)) {
            return 0.0F;
        }
        float cap = Math.max(0.05F, Float.isFinite(maxRadians) ? maxRadians : 0.45F);
        return (float) Math.clamp(-velocityY * 1.25, -cap, cap);
    }

    /** Quantizes a normalized {@code [0, 1]} sync parameter to minimize entity-data packet churn. */
    public static float quantizeUnit(float value, int buckets) {
        if (!Float.isFinite(value)) {
            return 0.0F;
        }
        int safeBuckets = Math.max(1, buckets);
        float clamped = Math.clamp(value, 0.0F, 1.0F);
        return Math.round(clamped * safeBuckets) / (float) safeBuckets;
    }

    /**
     * Computes a scalar cohesion pull factor toward a schooling companion at distance {@code dist},
     * returning {@code 0} inside comfort spacing and ramping smoothly up to {@code 1} when trailing.
     */
    public static double computeSchoolingPullWeight(double dist, double comfortRadius, double maxRadius) {
        if (!Double.isFinite(dist) || dist <= comfortRadius || maxRadius <= comfortRadius) {
            return 0.0;
        }
        if (dist >= maxRadius) {
            return 1.0;
        }
        return (dist - comfortRadius) / (maxRadius - comfortRadius);
    }
}
