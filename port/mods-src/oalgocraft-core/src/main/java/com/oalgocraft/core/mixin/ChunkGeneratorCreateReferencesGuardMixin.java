package com.oalgocraft.core.mixin;

import com.oalgocraft.core.safety.ChunkGeneratorCreateReferencesGuard;
import java.util.Map;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.levelgen.structure.StructureStart;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Prevents {@link ChunkGenerator#createReferences} from crashing {@code Worker-Main} and
 * permanently deadlocking {@code Server thread} when an outer neighbor chunk in {@code [-8..+8]}
 * is unavailable in {@code WorldGenRegion}.
 */
@Mixin(ChunkGenerator.class)
public abstract class ChunkGeneratorCreateReferencesGuardMixin {
    @Redirect(
            method = "createReferences(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/world/level/StructureManager;Lnet/minecraft/world/level/chunk/ChunkAccess;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/WorldGenLevel;getChunk(II)Lnet/minecraft/world/level/chunk/ChunkAccess;"
            )
    )
    private ChunkAccess oalgocraft$getNeighborChunkSafely(WorldGenLevel level, int chunkX, int chunkZ) {
        return ChunkGeneratorCreateReferencesGuard.getChunkSafely(level, chunkX, chunkZ);
    }

    @Redirect(
            method = "createReferences(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/world/level/StructureManager;Lnet/minecraft/world/level/chunk/ChunkAccess;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/chunk/ChunkAccess;getAllStarts()Ljava/util/Map;"
            )
    )
    private Map<Structure, StructureStart> oalgocraft$getAllStartsSafely(ChunkAccess chunk) {
        return ChunkGeneratorCreateReferencesGuard.getAllStartsSafely(chunk);
    }
}
