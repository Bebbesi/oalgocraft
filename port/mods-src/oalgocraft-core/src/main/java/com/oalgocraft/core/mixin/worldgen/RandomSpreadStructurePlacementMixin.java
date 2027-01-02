package com.oalgocraft.core.mixin.worldgen;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.core.worldgen.RandomSpreadMath;
import java.util.Optional;
import net.minecraft.core.Vec3i;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.chunk.ChunkGeneratorStructureState;
import net.minecraft.world.level.levelgen.structure.placement.AbstractSpreadingStructurePlacement;
import net.minecraft.world.level.levelgen.structure.placement.RandomSpreadStructurePlacement;
import net.minecraft.world.level.levelgen.structure.placement.RandomSpreadType;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;

/**
 * Replaces per-call {@code WorldgenRandom(new LegacyRandomSource(0L))} allocation in vanilla
 * {@link RandomSpreadStructurePlacement} with bit-exact stack-only 48-bit LCG arithmetic
 * ({@link RandomSpreadMath}), plus a zero-{@link ChunkPos} {@code isPlacementChunk} fast path for
 * exact {@link RandomSpreadStructurePlacement} instances.
 */
@Mixin(RandomSpreadStructurePlacement.class)
public abstract class RandomSpreadStructurePlacementMixin extends AbstractSpreadingStructurePlacement {
    @Shadow
    @Final
    private int spacing;

    @Shadow
    @Final
    private int separation;

    @Shadow
    @Final
    private RandomSpreadType spreadType;

    @SuppressWarnings("deprecation")
    protected RandomSpreadStructurePlacementMixin(
            Vec3i locateOffset,
            FrequencyReductionMethod frequencyReductionMethod,
            float frequency,
            int salt,
            Optional<ExclusionZone> exclusionZone) {
        super(locateOffset, frequencyReductionMethod, frequency, salt, exclusionZone);
    }

    @WrapMethod(method = "getPotentialStructureChunk(JII)Lnet/minecraft/world/level/ChunkPos;")
    private ChunkPos oalgo$fastPotentialStructureChunk(
            long levelSeed, int chunkX, int chunkZ, Operation<ChunkPos> original) {
        if (!RandomSpreadMath.isEnabled()) {
            return original.call(levelSeed, chunkX, chunkZ);
        }
        return RandomSpreadMath.getPotentialStructureChunk(
                levelSeed,
                chunkX,
                chunkZ,
                this.spacing,
                this.separation,
                this.spreadType,
                this.salt());
    }

    @WrapMethod(method = "isPlacementChunk(Lnet/minecraft/world/level/chunk/ChunkGeneratorStructureState;II)Z")
    private boolean oalgo$fastIsPlacementChunk(
            ChunkGeneratorStructureState state, int chunkX, int chunkZ, Operation<Boolean> original) {
        if (RandomSpreadMath.isEnabled()
                && ((Object) this).getClass() == RandomSpreadStructurePlacement.class) {
            return RandomSpreadMath.isPlacementChunk(
                    state.getLevelSeed(),
                    chunkX,
                    chunkZ,
                    this.spacing,
                    this.separation,
                    this.spreadType,
                    this.salt());
        }
        return original.call(state, chunkX, chunkZ);
    }
}
