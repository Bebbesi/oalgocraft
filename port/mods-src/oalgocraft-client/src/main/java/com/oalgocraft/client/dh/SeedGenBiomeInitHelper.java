package com.oalgocraft.client.dh;

import com.mojang.datafixers.util.Pair;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import mobius.seedrenderer.dh.WorldBasis;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderGetter;
import net.minecraft.core.Registry;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.BiomeSource;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.dimension.DimensionType;
import net.minecraft.world.level.dimension.LevelStem;
import net.minecraft.world.level.levelgen.NoiseBasedChunkGenerator;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Initializes modded biome sources (TerraBlender, Blueprint {@code ModdedBiomeSource}, Biolith)
 * on client-side {@link WorldBasis} instances created by {@code DistantHorizonsSeedGen} AFTER the
 * server worldgen fingerprint handshake succeeds.
 *
 * <p>Without this, {@code WorldBasis.fromSeed} constructs a vanilla 57-biome
 * {@code MultiNoiseBiomeSource} on multiplayer clients while the server runs TerraBlender +
 * Blueprint {@code ModdedBiomeSource} (170 biomes), causing distant LOD biomes to mismatch real
 * server chunks.
 */
public final class SeedGenBiomeInitHelper {
    private static final Logger LOGGER = LoggerFactory.getLogger(SeedGenBiomeInitHelper.class);

    private SeedGenBiomeInitHelper() {}

    public static WorldBasis initializeClientBiomes(WorldBasis basis) {
        if (basis == null) {
            return null;
        }
        NoiseBasedChunkGenerator generator = basis.generator();
        RegistryAccess registries = basis.registries();
        ResourceKey<Level> dimension = basis.dimension();
        if (generator == null || registries == null || dimension == null) {
            return basis;
        }

        long seed = basis.seed();
        BiomeSource beforeBs = generator.getBiomeSource();
        String beforeName = beforeBs.getClass().getSimpleName();
        int beforeCount = safeBiomeCount(beforeBs);

        // Step 1: TerraBlender (must run while generator.getBiomeSource() is still MultiNoiseBiomeSource / TheEndBiomeSource)
        applyTerraBlender(registries, dimension, generator, seed);

        // Step 2: Blueprint ModdedBiomeSource (wraps TerraBlender-initialized BiomeSource identically to ModdedBiomeSlicesManager)
        NoiseBasedChunkGenerator finalGenerator = applyBlueprintSlices(registries, dimension, generator, seed);

        // Step 3: Biolith early biome lookup / registryAccess
        applyBiolith(registries);

        BiomeSource afterBs = finalGenerator.getBiomeSource();
        String afterName = afterBs.getClass().getSimpleName();
        int afterCount = safeBiomeCount(afterBs);
        LOGGER.info(
                "[OalgoCraft] SeedGen client biomes initialized for {} (seed={}): {} ({} biomes) -> {} ({} biomes)",
                dimension.identifier(), seed, beforeName, beforeCount, afterName, afterCount);

        if (finalGenerator == generator) {
            return basis;
        }
        return new WorldBasis(
                dimension,
                seed,
                registries,
                finalGenerator,
                basis.randomState(),
                basis.level(),
                basis.renderBiomes()
        );
    }

    private static int safeBiomeCount(BiomeSource bs) {
        try {
            return bs.possibleBiomes().size();
        } catch (Throwable t) {
            return -1;
        }
    }

    private static Holder<DimensionType> resolveDimensionType(RegistryAccess registries, ResourceKey<Level> dimension) {
        try {
            Registry<DimensionType> dimTypes = registries.lookupOrThrow(Registries.DIMENSION_TYPE);
            ResourceKey<DimensionType> dtKey = ResourceKey.create(Registries.DIMENSION_TYPE, dimension.identifier());
            Optional<Holder.Reference<DimensionType>> direct = dimTypes.get(dtKey);
            if (direct.isPresent()) {
                return direct.get();
            }
        } catch (Throwable ignored) {
        }
        try {
            Class<?> cwCls = Class.forName("mobius.seedrenderer.dh.ClientWorldgen");
            Object stemsObj = cwCls.getMethod("dimensions").invoke(null);
            if (stemsObj instanceof Registry<?> stems) {
                ResourceKey<LevelStem> stemKey = ResourceKey.create(Registries.LEVEL_STEM, dimension.identifier());
                @SuppressWarnings("unchecked")
                Optional<? extends Holder.Reference<?>> opt = ((Registry) stems).get(stemKey);
                if (opt.isPresent() && opt.get().value() instanceof LevelStem stem) {
                    return stem.type();
                }
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    private static void applyTerraBlender(
            RegistryAccess registries,
            ResourceKey<Level> dimension,
            NoiseBasedChunkGenerator generator,
            long seed) {
        try {
            Holder<DimensionType> dimType = resolveDimensionType(registries, dimension);
            if (dimType == null) {
                LOGGER.warn("[OalgoCraft] TerraBlender client biome init skipped: no DimensionType for {}", dimension.identifier());
                return;
            }
            ResourceKey<LevelStem> stemKey = ResourceKey.create(Registries.LEVEL_STEM, dimension.identifier());
            Class<?> levelUtilsCls = Class.forName("terrablender.util.LevelUtils");
            Method initBiomes = levelUtilsCls.getMethod(
                    "initializeBiomes",
                    RegistryAccess.class,
                    Holder.class,
                    ResourceKey.class,
                    ChunkGenerator.class,
                    long.class
            );
            initBiomes.invoke(null, registries, dimType, stemKey, generator, seed);
        } catch (ClassNotFoundException ignored) {
            // TerraBlender not installed
        } catch (Throwable t) {
            LOGGER.warn("[OalgoCraft] TerraBlender client biome init failed for {}: {}", dimension.identifier(), t.toString());
        }
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    private static NoiseBasedChunkGenerator applyBlueprintSlices(
            RegistryAccess registries,
            ResourceKey<Level> dimension,
            NoiseBasedChunkGenerator generator,
            long seed) {
        try {
            Class<?> bpRegsCls = Class.forName("com.teamabnormals.blueprint.core.registry.BlueprintDataPackRegistries");
            ResourceKey slicesKey = (ResourceKey) bpRegsCls.getField("MODDED_BIOME_SLICES").get(null);
            Optional<Registry<Object>> slicesRegOpt = registries.lookup(slicesKey);
            if (slicesRegOpt.isEmpty()) {
                LOGGER.warn("[OalgoCraft] Blueprint MODDED_BIOME_SLICES registry missing in SeedGen RegistryAccess for {}", dimension.identifier());
                return generator;
            }
            Set<Map.Entry<ResourceKey<Object>, Object>> entries = slicesRegOpt.get().entrySet();
            if (entries.isEmpty()) {
                LOGGER.warn("[OalgoCraft] Blueprint MODDED_BIOME_SLICES registry is empty for {}", dimension.identifier());
                return generator;
            }

            BiomeSource currentBs = generator.getBiomeSource();
            String currentBsName = currentBs.getClass().getSimpleName();
            if ("FixedBiomeSource".equals(currentBsName) || "CheckerboardColumnBiomeSource".equals(currentBsName)) {
                return generator;
            }

            Registry<Biome> biomeRegistry = registries.lookupOrThrow(Registries.BIOME);
            Class<?> bpBiomesCls = Class.forName("com.teamabnormals.blueprint.core.registry.BlueprintBiomes");
            ResourceKey markerKey = (ResourceKey) bpBiomesCls.getField("ORIGINAL_SOURCE_MARKER").get(null);
            Holder.Reference<Biome> markerHolder = biomeRegistry.getOrThrow(markerKey);

            Class<?> origProvCls = Class.forName("com.teamabnormals.blueprint.core.util.BiomeUtil$OriginalModdedBiomeProvider");
            Object origProvInstance = origProvCls.getField("INSTANCE").get(null);

            Class<?> sliceCls = Class.forName("com.teamabnormals.blueprint.common.world.modification.ModdedBiomeSlice");
            Method weightMethod = sliceCls.getMethod("weight");
            Method levelsMethod = sliceCls.getMethod("levels");
            Method providerMethod = sliceCls.getMethod("provider");

            Class<?> provIface = Class.forName("com.teamabnormals.blueprint.core.util.BiomeUtil$ModdedBiomeProvider");
            Method getAdditional = provIface.getMethod("getAdditionalPossibleBiomes", Registry.class);
            Method finalizeMethod = provIface.getMethod("finalize", MinecraftServer.class, long.class);

            Identifier dimId = dimension.identifier();
            ArrayList<Pair<Identifier, Object>> sliceList = new ArrayList<>();
            for (Map.Entry<ResourceKey<Object>, Object> entry : entries) {
                Object slice = entry.getValue();
                int weight = (Integer) weightMethod.invoke(slice);
                if (weight <= 0) {
                    continue;
                }
                HashSet<?> levels = (HashSet<?>) levelsMethod.invoke(slice);
                if (!matchesDimension(levels, dimension, dimId)) {
                    continue;
                }
                Object provider = providerMethod.invoke(slice);
                if (provider != origProvInstance) {
                    Set<?> extra = (Set<?>) getAdditional.invoke(provider, biomeRegistry);
                    if (extra == null || extra.isEmpty() || (extra.size() == 1 && extra.contains(markerHolder))) {
                        continue;
                    }
                    try {
                        finalizeMethod.invoke(provider, null, seed);
                    } catch (Throwable ignored) {
                        // Safe fallback if a custom provider dereferences MinecraftServer on client
                    }
                }
                sliceList.add(Pair.of(entry.getKey().identifier(), slice));
            }
            if (sliceList.isEmpty()) {
                return generator;
            }
            if (sliceList.size() == 1 && providerMethod.invoke(sliceList.getFirst().getSecond()) == origProvInstance) {
                return generator;
            }
            sliceList.sort(Comparator.comparing(Pair::getFirst, Identifier::compareTo));

            int sliceSize = 9;
            try {
                Class<?> cfgCls = Class.forName("com.teamabnormals.blueprint.core.BlueprintConfig");
                Object common = cfgCls.getField("COMMON").get(null);
                Object sizeVal = common.getClass().getField("defaultModdedBiomeSliceSize").get(common);
                int cfgSize = (Integer) sizeVal.getClass().getMethod("get").invoke(sizeVal);
                if (cfgSize > 0) {
                    sliceSize = cfgSize;
                }
            } catch (Throwable ignored) {
            }
            sliceSize = resolveDimensionSliceSize(registries, dimId, sliceSize);

            Class<?> mbsCls = Class.forName("com.teamabnormals.blueprint.common.world.modification.ModdedBiomeSource");
            Constructor<?> ctor = mbsCls.getConstructor(
                    Registry.class,
                    BiomeSource.class,
                    ArrayList.class,
                    int.class,
                    long.class,
                    long.class
            );
            BiomeSource moddedBs = (BiomeSource) ctor.newInstance(
                    biomeRegistry,
                    generator.getBiomeSource(),
                    sliceList,
                    sliceSize,
                    seed,
                    (long) dimId.hashCode()
            );
            return new NoiseBasedChunkGenerator(moddedBs, generator.generatorSettings());
        } catch (ClassNotFoundException ignored) {
            // Blueprint not installed
            return generator;
        } catch (Throwable t) {
            LOGGER.warn("[OalgoCraft] Blueprint ModdedBiomeSource client init failed for {}: {}", dimension.identifier(), t.toString());
            return generator;
        }
    }

    /**
     * Blueprint's {@code ModdedBiomeSlice#levels()} is a {@code HashSet<ResourceKey<Level>>}.
     * Match by exact {@code ResourceKey}, by {@code Identifier}, or by any {@code ResourceKey}
     * carrying the same dimension {@code Identifier} (e.g. {@code LEVEL_STEM} vs {@code DIMENSION}).
     */
    static boolean matchesDimension(Set<?> levels, ResourceKey<Level> dimension, Identifier dimId) {
        return matchesDimension(levels, dimension, dimId, entry -> entry instanceof ResourceKey<?> rk ? rk.identifier() : null);
    }

    static boolean matchesDimension(
            Set<?> levels,
            Object dimension,
            Object dimId,
            java.util.function.Function<Object, Object> keyToId) {
        if (levels == null || levels.isEmpty()) {
            return false;
        }
        if ((dimension != null && levels.contains(dimension)) || (dimId != null && levels.contains(dimId))) {
            return true;
        }
        if (dimId != null && keyToId != null) {
            for (Object entry : levels) {
                if (dimId.equals(keyToId.apply(entry))) {
                    return true;
                }
            }
        }
        return false;
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    private static int resolveDimensionSliceSize(RegistryAccess registries, Identifier dimId, int defaultSize) {
        try {
            Class<?> dmCls = Class.forName("com.teamabnormals.blueprint.core.other.BlueprintDataMaps");
            Object dmType = dmCls.getField("MODDED_BIOME_SLICE_SIZES").get(null);
            Registry<?> stems = registries.lookup(Registries.LEVEL_STEM).orElse(null);
            if (stems == null) {
                Class<?> cwCls = Class.forName("mobius.seedrenderer.dh.ClientWorldgen");
                Object cwStems = cwCls.getMethod("dimensions").invoke(null);
                if (cwStems instanceof Registry<?> r) {
                    stems = r;
                }
            }
            if (stems != null) {
                Method getDataMap = Registry.class.getMethod("getDataMap", Class.forName("net.neoforged.neoforge.registries.datamaps.DataMapType"));
                Map<?, ?> map = (Map<?, ?>) getDataMap.invoke(stems, dmType);
                if (map != null) {
                    ResourceKey<LevelStem> stemKey = ResourceKey.create(Registries.LEVEL_STEM, dimId);
                    Object entry = map.get(stemKey);
                    if (entry != null) {
                        int sz = (Integer) entry.getClass().getMethod("size").invoke(entry);
                        if (sz > 0) {
                            return sz;
                        }
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        return defaultSize;
    }

    private static void applyBiolith(RegistryAccess registries) {
        try {
            Class<?> coordCls = Class.forName("com.terraformersmc.biolith.impl.biome.BiomeCoordinator");
            Registry<Biome> biomeRegistry = registries.lookupOrThrow(Registries.BIOME);
            Method setEarly = coordCls.getMethod("setEarlyBiomeLookup", HolderGetter.class);
            setEarly.invoke(null, biomeRegistry);

            Field raField = coordCls.getDeclaredField("registryAccess");
            raField.setAccessible(true);
            if (raField.get(null) == null) {
                raField.set(null, registries);
            }
        } catch (ClassNotFoundException ignored) {
            // Biolith not installed
        } catch (Throwable t) {
            LOGGER.warn("[OalgoCraft] Biolith client biome lookup init failed: {}", t.toString());
        }
    }
}
