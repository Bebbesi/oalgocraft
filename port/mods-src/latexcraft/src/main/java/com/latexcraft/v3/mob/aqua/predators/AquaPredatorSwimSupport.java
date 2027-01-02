package com.latexcraft.v3.mob.aqua.predators;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.fluid.ModMoltenFluidV3;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.material.FluidState;
import org.jspecify.annotations.Nullable;

/**
 * Dedicated-server-safe swimming, fluid-compatibility, spawn-rule, and combat-math support for the
 * 3 LatexCraft V3 Deep-Sea Bioluminescent Aquatic Predators.
 *
 * <p>All three predators swim effortlessly in vanilla water AND LatexCraft's custom creamy/black/white
 * liquid latex and liquid goo pools while strictly avoiding lava and molten black latex.
 */
public final class AquaPredatorSwimSupport {

    public static final String ANGLER_EEL_ID = "v3_abyssal_angler_eel";
    public static final String BIOLUM_SHARK_ID = "v3_biolum_latex_shark";
    public static final String SEA_SERPENT_ID = "v3_radiant_sea_serpent";

    public static final String ANGLER_FANG_ID = "v3_abyssal_angler_fang";
    public static final String SHARK_SCALE_ID = "v3_biolum_latex_shark_scale";
    public static final String SHARK_SINEW_ID = "v3_biolum_latex_shark_sinew";
    public static final String SERPENT_CORE_ID = "v3_radiant_sea_serpent_core";

    public static final String ANGLER_EEL_SPAWN_EGG_ID = ANGLER_EEL_ID + "_spawn_egg";
    public static final String BIOLUM_SHARK_SPAWN_EGG_ID = BIOLUM_SHARK_ID + "_spawn_egg";
    public static final String SEA_SERPENT_SPAWN_EGG_ID = SEA_SERPENT_ID + "_spawn_egg";

    public static final java.util.List<String> REGISTERED_ENTITY_IDS = java.util.List.of(
            ANGLER_EEL_ID,
            BIOLUM_SHARK_ID,
            SEA_SERPENT_ID
    );

    public static final java.util.List<String> REGISTERED_DROP_ITEM_IDS = java.util.List.of(
            ANGLER_FANG_ID,
            SHARK_SCALE_ID,
            SHARK_SINEW_ID,
            SERPENT_CORE_ID
    );

    public static final java.util.List<String> REGISTERED_SPAWN_EGG_IDS = java.util.List.of(
            ANGLER_EEL_SPAWN_EGG_ID,
            BIOLUM_SHARK_SPAWN_EGG_ID,
            SEA_SERPENT_SPAWN_EGG_ID
    );

    /** Strict audio ceiling enforced across all V3 aquatic predators. */
    public static final int MIN_AMBIENT_INTERVAL_TICKS = 260;
    public static final float MAX_AMBIENT_SOUND_VOLUME = 0.78F;
    public static final float MAX_PLAYSOUND_VOLUME = 1.05F;

    /** Reusable spawn-check cursor avoiding per-check BlockPos allocations. */
    public static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private AquaPredatorSwimSupport() {}

    /**
     * Returns {@code true} if {@code fluidState} is a swimmable aquatic or liquid-latex/goo medium
     * (water, creamy/black/white liquid latex, liquid goo, or any non-lava/non-molten fluid).
     */
    public static boolean isSwimmableFluid(@Nullable FluidState fluidState) {
        if (fluidState == null || fluidState.isEmpty()) {
            return false;
        }
        if (fluidState.is(FluidTags.LAVA) || ModMoltenFluidV3.isMoltenLatexFluid(fluidState.getType())) {
            return false;
        }
        if (fluidState.is(FluidTags.WATER)
                || ModFluidsV2.isAnyV2Fluid(fluidState.getType())
                || FluidRegistry.isLatexFluid(fluidState.getType())) {
            return true;
        }
        return true;
    }

    /**
     * Checks whether {@code entity} is currently immersed in water, liquid latex, or liquid goo
     * using the caller's preallocated {@code probePos} (zero allocations).
     */
    public static boolean isEntityInSwimmableFluid(Entity entity, BlockPos.MutableBlockPos probePos) {
        if (entity == null || probePos == null) {
            return false;
        }
        if (entity.isInWater()) {
            return true;
        }
        Level level = entity.level();
        int bx = Mth.floor(entity.getX());
        int bz = Mth.floor(entity.getZ());
        int minY = level.getMinY() + 1;
        int maxY = level.getMaxY() - 2;
        int lowerY = Math.clamp(Mth.floor(entity.getY() + 0.25), minY, maxY);
        probePos.set(bx, lowerY, bz);
        if (level.isLoaded(probePos) && isSwimmableFluid(level.getFluidState(probePos))) {
            return true;
        }
        int midY = Math.clamp(Mth.floor(entity.getY() + 0.65), minY, maxY);
        if (midY != lowerY) {
            probePos.set(bx, midY, bz);
            return level.isLoaded(probePos) && isSwimmableFluid(level.getFluidState(probePos));
        }
        return false;
    }

    /**
     * Checks whether a world coordinate holds a loaded swimmable fluid cell using {@code probePos}.
     */
    public static boolean isSwimmableFluidAt(
            Level level,
            double x,
            double y,
            double z,
            BlockPos.MutableBlockPos probePos) {
        int bx = Mth.floor(x);
        int by = Math.clamp(Mth.floor(y), level.getMinY() + 2, level.getMaxY() - 2);
        int bz = Mth.floor(z);
        probePos.set(bx, by, bz);
        return level.isLoaded(probePos) && isSwimmableFluid(level.getFluidState(probePos));
    }

    /**
     * Shared natural spawn predicate for deep-sea V3 aquatic predators: requires non-peaceful
     * difficulty, valid loaded bounds, and swimmable water/liquid-latex/goo at or just below the
     * candidate spawn position (never lava or molten latex).
     */
    public static <T extends Entity> boolean checkDeepPredatorSpawnRules(
            EntityType<T> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random) {
        if (level == null || pos == null || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        FluidState here = level.getFluidState(pos);
        if (isSwimmableFluid(here)) {
            return true;
        }
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        BlockPos.MutableBlockPos cursor = SPAWN_CHECK_POS.get();
        cursor.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (!level.isOutsideBuildHeight(cursor) && isSwimmableFluid(level.getFluidState(cursor))) {
            return true;
        }
        cursor.set(pos.getX(), pos.getY() - 2, pos.getZ());
        return !level.isOutsideBuildHeight(cursor) && isSwimmableFluid(level.getFluidState(cursor));
    }

    // -------------------------------------------------------------------------
    // Pure-Java Combat & Kinematics Math Helpers (100% Unit-Testable)
    // -------------------------------------------------------------------------

    /**
     * Computes the organic bioluminescent esca-lure flicker intensity in {@code [0.15, 1.0]} for
     * {@link AbyssalAnglerEelEntity}. Gently pulses while cruising and flares brightly on ambush.
     */
    public static float computeLureFlicker(int tickCount, float ambushFlare) {
        float safeFlare = Float.isFinite(ambushFlare) ? Math.clamp(ambushFlare, 0.0F, 1.0F) : 0.0F;
        double slow = 0.5 + 0.5 * Math.sin(tickCount * 0.16);
        double rapid = 0.5 + 0.5 * Math.sin(tickCount * 0.73 + 1.1);
        float idlePulse = (float) (0.20 + 0.28 * slow + 0.10 * rapid);
        float flareBoost = safeFlare * (0.42F + 0.18F * (float) rapid);
        return Math.clamp(idlePulse + flareBoost, 0.15F, 1.0F);
    }

    /**
     * Computes the hydrodynamic swim speed for {@link BiolumLatexSharkEntity}, accelerating during
     * darting strikes and gaining a predatory scent surge when prey is injured.
     */
    public static double computeSharkSwimSpeed(boolean inLiquid, boolean darting, float targetHealthRatio) {
        float safeRatio = Float.isFinite(targetHealthRatio) ? Math.clamp(targetHealthRatio, 0.0F, 1.0F) : 1.0F;
        double base = inLiquid ? (darting ? 0.58 : 0.34) : (darting ? 0.34 : 0.22);
        double scentBonus = (safeRatio < 0.60F) ? (0.60F - safeRatio) * 0.18 : 0.0;
        return Math.min(inLiquid ? 0.68 : 0.40, base + scentBonus);
    }

    /**
     * Computes radial bio-electric shock-coil bonus damage for {@link RadiantSeaSerpentEntity}.
     * Returns full damage inside the tight inner coil and smoothly tapers to zero at {@code radius}.
     */
    public static float computeShockCoilDamage(double distanceSq, double radius, float maxShockDamage) {
        if (!Double.isFinite(distanceSq) || !Double.isFinite(radius) || radius <= 0.0
                || !Float.isFinite(maxShockDamage) || maxShockDamage <= 0.0F) {
            return 0.0F;
        }
        double radiusSq = radius * radius;
        if (distanceSq > radiusSq) {
            return 0.0F;
        }
        double dist = Math.sqrt(Math.max(0.0, distanceSq));
        double norm = Math.clamp(dist / radius, 0.0, 1.0);
        float falloff = (float) (1.0 - 0.55 * norm * norm);
        return Math.clamp(maxShockDamage * falloff, 0.0F, maxShockDamage);
    }

    /** Clamps predator playSound call-site volume cleanly within {@value #MAX_PLAYSOUND_VOLUME}. */
    public static float clampPlaySoundVolume(float rawVolume) {
        if (!Float.isFinite(rawVolume)) {
            return 0.72F;
        }
        return Math.clamp(rawVolume, 0.10F, MAX_PLAYSOUND_VOLUME);
    }

    /** Clamps predator ambient/hurt/death voice volume cleanly within {@value #MAX_AMBIENT_SOUND_VOLUME}. */
    public static float clampAmbientVolume(float rawVolume) {
        if (!Float.isFinite(rawVolume)) {
            return 0.62F;
        }
        return Math.clamp(rawVolume, 0.10F, MAX_AMBIENT_SOUND_VOLUME);
    }
}
