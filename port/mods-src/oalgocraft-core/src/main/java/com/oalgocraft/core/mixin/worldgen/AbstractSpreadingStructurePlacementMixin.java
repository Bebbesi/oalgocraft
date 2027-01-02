package com.oalgocraft.core.mixin.worldgen;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.core.worldgen.RandomSpreadMath;
import net.minecraft.world.level.levelgen.structure.placement.AbstractSpreadingStructurePlacement;
import org.spongepowered.asm.mixin.Mixin;

/**
 * Eliminates per-call {@code WorldgenRandom(new LegacyRandomSource(0L))} allocations in all 4
 * static frequency-reduction helpers of {@link AbstractSpreadingStructurePlacement} using
 * bit-exact 48-bit primitive LCG arithmetic ({@link RandomSpreadMath}).
 */
@Mixin(AbstractSpreadingStructurePlacement.class)
public abstract class AbstractSpreadingStructurePlacementMixin {
    @WrapMethod(method = "probabilityReducer(JIIIF)Z")
    private static boolean oalgo$fastProbabilityReducer(
            long levelSeed,
            int salt,
            int chunkX,
            int chunkZ,
            float frequency,
            Operation<Boolean> original) {
        if (!RandomSpreadMath.isEnabled()) {
            return original.call(levelSeed, salt, chunkX, chunkZ, frequency);
        }
        return RandomSpreadMath.probabilityReducer(levelSeed, salt, chunkX, chunkZ, frequency);
    }

    @WrapMethod(method = "legacyProbabilityReducerWithDouble(JIIIF)Z")
    private static boolean oalgo$fastLegacyProbabilityReducerWithDouble(
            long levelSeed,
            int salt,
            int chunkX,
            int chunkZ,
            float frequency,
            Operation<Boolean> original) {
        if (!RandomSpreadMath.isEnabled()) {
            return original.call(levelSeed, salt, chunkX, chunkZ, frequency);
        }
        return RandomSpreadMath.legacyProbabilityReducerWithDouble(
                levelSeed, salt, chunkX, chunkZ, frequency);
    }

    @WrapMethod(method = "legacyArbitrarySaltProbabilityReducer(JIIIF)Z")
    private static boolean oalgo$fastLegacyArbitrarySaltProbabilityReducer(
            long levelSeed,
            int salt,
            int chunkX,
            int chunkZ,
            float frequency,
            Operation<Boolean> original) {
        if (!RandomSpreadMath.isEnabled()) {
            return original.call(levelSeed, salt, chunkX, chunkZ, frequency);
        }
        return RandomSpreadMath.legacyArbitrarySaltProbabilityReducer(
                levelSeed, salt, chunkX, chunkZ, frequency);
    }

    @WrapMethod(method = "legacyPillagerOutpostReducer(JIIIF)Z")
    private static boolean oalgo$fastLegacyPillagerOutpostReducer(
            long levelSeed,
            int salt,
            int chunkX,
            int chunkZ,
            float frequency,
            Operation<Boolean> original) {
        if (!RandomSpreadMath.isEnabled()) {
            return original.call(levelSeed, salt, chunkX, chunkZ, frequency);
        }
        return RandomSpreadMath.legacyPillagerOutpostReducer(
                levelSeed, salt, chunkX, chunkZ, frequency);
    }
}
