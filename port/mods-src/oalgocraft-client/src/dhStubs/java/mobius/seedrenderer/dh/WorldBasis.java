package mobius.seedrenderer.dh;

import net.minecraft.core.Registry;
import net.minecraft.core.RegistryAccess;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.levelgen.NoiseBasedChunkGenerator;
import net.minecraft.world.level.levelgen.RandomState;

public record WorldBasis(
        ResourceKey<Level> dimension,
        long seed,
        RegistryAccess registries,
        NoiseBasedChunkGenerator generator,
        RandomState randomState,
        ServerLevel level,
        Registry<Biome> renderBiomes) {
    public static WorldBasis fromSeed(ResourceKey<Level> dimension, long seed, Identifier worldType) {
        return null;
    }
}
