package com.latexcraft.v3.mob.volcanic;

import com.latexcraft.v3.fluid.ModMoltenFluidV3;
import com.latexcraft.v3.fluid.MoltenLatexFluidType;
import com.latexcraft.v3.fluid.MoltenLatexMath;
import net.minecraft.tags.DamageTypeTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.Mth;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.pathfinder.PathType;
import org.jspecify.annotations.Nullable;

/**
 * Shared fire &amp; Molten Black Latex immunity helpers, volcanic pathfinding configuration, and
 * pure-Java combat/animation math for LatexCraft V3 Volcanic Biome Creatures.
 *
 * <p>Strictly dedicated-server safe (zero client references, zero per-tick allocations).
 */
public final class VolcanicImmunityHelper {

    public static final int MIN_VOLCANIC_AMBIENT_INTERVAL = 280;
    public static final float MAX_VOLCANIC_SOUND_VOLUME = 0.75F;

    private VolcanicImmunityHelper() {}

    /**
     * Returns {@code true} if {@code fluidState} is Molten Black Latex Lava ({@code #latexcraft:molten_latex})
     * or vanilla lava ({@code #minecraft:lava}).
     */
    public static boolean isMoltenOrLavaFluid(@Nullable FluidState fluidState) {
        if (fluidState == null || fluidState.isEmpty()) {
            return false;
        }
        return fluidState.is(FluidTags.LAVA) || ModMoltenFluidV3.isMoltenLatexFluid(fluidState.getType());
    }

    /** Returns {@code true} if {@code fluidState} is specifically Molten Black Latex Lava. */
    public static boolean isMoltenBlackLatex(@Nullable FluidState fluidState) {
        if (fluidState == null || fluidState.isEmpty()) {
            return false;
        }
        return ModMoltenFluidV3.isMoltenLatexFluid(fluidState.getType());
    }

    /**
     * Returns {@code true} if {@code source} is fire, lava, magma, or Molten Black Latex vulcanizing
     * damage (all routed through {@link DamageTypeTags#IS_FIRE}).
     */
    public static boolean isFireOrMoltenDamage(@Nullable DamageSource source) {
        return source != null && source.is(DamageTypeTags.IS_FIRE);
    }

    /**
     * Pure-Java verification hook delegating to {@link MoltenLatexMath} to prove fire-immune
     * volcanic creatures receive strictly {@code 0.0F} vulcanizing molten-latex damage and
     * {@code 0.0F} ignition seconds.
     */
    public static float computeMoltenDamageForVolcanicMob() {
        return MoltenLatexMath.computeVulcanizingDamage(
                MoltenLatexFluidType.BASE_VULCANIZING_DAMAGE, 0, 0, false, true);
    }

    /**
     * Pure-Java verification hook proving fire-immune volcanic creatures take {@code 0.0F}
     * ignition seconds in Molten Black Latex Lava.
     */
    public static float computeMoltenIgniteForVolcanicMob() {
        return MoltenLatexMath.computeIgniteSeconds(0, 0, false, true);
    }

    /** Zeroes fire/lava pathfinding maluses so volcanic mobs traverse molten biomes naturally. */
    public static void configureVolcanicPathing(@Nullable Mob mob) {
        if (mob == null) {
            return;
        }
        mob.setPathfindingMalus(PathType.LAVA, 0.0F);
        mob.setPathfindingMalus(PathType.FIRE, 0.0F);
        mob.setPathfindingMalus(PathType.FIRE_IN_NEIGHBOR, 0.0F);
    }

    /**
     * Computes radial falloff damage for {@link ObsidianSpireGolemEntity}'s heavy obsidian slam.
     * Finite, non-negative, monotonically decreasing with distance, and zero outside slam reach.
     */
    public static float computeSlamDamage(float baseDamage, double distance, double radius) {
        if (!Float.isFinite(baseDamage) || baseDamage <= 0.0F
                || !Double.isFinite(distance) || !Double.isFinite(radius) || radius <= 0.0) {
            return 0.0F;
        }
        double clampedDist = Math.max(0.0, distance);
        double maxReach = radius + 0.55;
        if (clampedDist > maxReach) {
            return 0.0F;
        }
        float falloff = Math.clamp(1.0F - (float) (clampedDist / maxReach) * 0.52F, 0.48F, 1.0F);
        return baseDamage * falloff;
    }

    /**
     * Computes horizontal/vertical squash factors for {@link VolcanicMagmaSlimeEntity}'s elastic
     * bounce animation ({@code > 1.0F} = stretched horizontally on landing; {@code < 1.0F} = stretched
     * vertically during airborne leap).
     */
    public static float computeSlimeHorizontalScale(float squashProgress, boolean airborne, float ageInTicks) {
        float sq = Float.isFinite(squashProgress) ? Math.clamp(squashProgress, 0.0F, 1.0F) : 0.0F;
        float age = Float.isFinite(ageInTicks) ? ageInTicks : 0.0F;
        float idlePulse = Mth.sin(age * 0.18F) * 0.045F;
        if (sq > 0.001F) {
            float rebound = Mth.sin(sq * Mth.PI);
            return 1.0F + rebound * 0.30F + idlePulse;
        }
        return airborne ? (0.86F + idlePulse * 0.5F) : (1.0F + idlePulse);
    }

    /** Computes smooth figure-eight vertical bob offset for {@link CinderEmberWispEntity}. */
    public static float computeWispHoverOffset(float ageInTicks, boolean darting) {
        float age = Float.isFinite(ageInTicks) ? ageInTicks : 0.0F;
        float speed = darting ? 0.34F : 0.14F;
        float amp = darting ? 1.45F : 1.05F;
        return Mth.sin(age * speed) * amp;
    }
}
