package com.oalgocraft.client.dh;

import com.mojang.datafixers.util.Pair;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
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
        if (!isSeedGenEnabled()) {
            return basis;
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

        // Step 1: Biolith (must run BEFORE TerraBlender, Blueprint, and any possibleBiomes() memoization
        // so MultiNoiseBiomeSource.biolith$injectEntries sees biolith$getDimensionType() and injects all Biolith biomes)
        Holder<DimensionType> dimTypeHolder = resolveDimensionType(registries, dimension);
        applyBiolith(registries, dimension, dimTypeHolder, beforeBs, seed);

        // Step 2: TerraBlender (must run while generator.getBiomeSource() is still MultiNoiseBiomeSource / TheEndBiomeSource)
        applyTerraBlender(registries, dimension, generator, seed);

        // Step 3: Blueprint ModdedBiomeSource (wraps Biolith + TerraBlender BiomeSource identically to ModdedBiomeSlicesManager)
        NoiseBasedChunkGenerator finalGenerator = applyBlueprintSlices(registries, dimension, generator, seed);
        if (finalGenerator != generator && dimTypeHolder != null) {
            setBiolithDimensionType(finalGenerator.getBiomeSource(), dimTypeHolder);
        }

        BiomeSource afterBs = finalGenerator.getBiomeSource();
        String afterName = afterBs.getClass().getSimpleName();
        int afterCount = safeBiomeCount(afterBs);
        LOGGER.info(
                "[OalgoCraft] SeedGen client biomes initialized for {} (seed={}): {} -> {} ({} biomes)",
                dimension.identifier(), seed, beforeName, afterName, afterCount);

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

    static boolean isSeedGenEnabled() {
        try {
            Class<?> cfgCls = Class.forName("mobius.seedrenderer.config.SeedGenConfig");
            Object cfg = cfgCls.getMethod("get").invoke(null);
            if (cfg == null) {
                return true;
            }
            return cfgCls.getField("enabled").getBoolean(cfg);
        } catch (ClassNotFoundException ignored) {
            return false;
        } catch (Throwable ignored) {
            return true;
        }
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

    private static volatile boolean bpInitAttempted;
    private static volatile BlueprintHandles bpHandles;
    private static volatile boolean biolithInitAttempted;
    private static volatile BiolithHandles biolithHandles;

    private record BlueprintHandles(
            ResourceKey<?> slicesKey,
            ResourceKey<?> markerKey,
            Object origProvInstance,
            MethodHandle weightHandle,
            MethodHandle levelsHandle,
            MethodHandle providerHandle,
            MethodHandle getAdditionalHandle,
            MethodHandle finalizeHandle,
            Constructor<?> mbsCtor,
            Object dmType,
            MethodHandle getDataMapHandle,
            int defaultSliceSize) {}

    private record BiolithHandles(
            MethodHandle setEarlyHandle,
            Field raField,
            MethodHandle isServerStartedHandle,
            Field overworldField,
            Field netherField,
            Field endField,
            Constructor<?> noiseCtor,
            Field noiseField,
            Field randField,
            Field seedletsField,
            Field replacementReqField,
            Field subBiomeReqField) {}

    @SuppressWarnings({"unchecked", "rawtypes"})
    private static BlueprintHandles resolveBlueprintHandles() {
        if (bpInitAttempted) {
            return bpHandles;
        }
        synchronized (SeedGenBiomeInitHelper.class) {
            if (bpInitAttempted) {
                return bpHandles;
            }
            BlueprintHandles built = null;
            try {
                MethodHandles.Lookup pub = MethodHandles.publicLookup();
                Class<?> bpRegsCls = Class.forName("com.teamabnormals.blueprint.core.registry.BlueprintDataPackRegistries");
                ResourceKey slicesKey = (ResourceKey) bpRegsCls.getField("MODDED_BIOME_SLICES").get(null);
                Class<?> bpBiomesCls = Class.forName("com.teamabnormals.blueprint.core.registry.BlueprintBiomes");
                ResourceKey markerKey = (ResourceKey) bpBiomesCls.getField("ORIGINAL_SOURCE_MARKER").get(null);
                Class<?> origProvCls = Class.forName("com.teamabnormals.blueprint.core.util.BiomeUtil$OriginalModdedBiomeProvider");
                Object origProvInstance = origProvCls.getField("INSTANCE").get(null);
                Class<?> sliceCls = Class.forName("com.teamabnormals.blueprint.common.world.modification.ModdedBiomeSlice");
                Class<?> provIface = Class.forName("com.teamabnormals.blueprint.core.util.BiomeUtil$ModdedBiomeProvider");
                MethodHandle weightHandle = pub.unreflect(sliceCls.getMethod("weight")).asType(MethodType.methodType(int.class, Object.class));
                MethodHandle levelsHandle = pub.unreflect(sliceCls.getMethod("levels")).asType(MethodType.methodType(HashSet.class, Object.class));
                MethodHandle providerHandle = pub.unreflect(sliceCls.getMethod("provider")).asType(MethodType.methodType(Object.class, Object.class));
                MethodHandle getAdditionalHandle = pub.unreflect(provIface.getMethod("getAdditionalPossibleBiomes", Registry.class))
                        .asType(MethodType.methodType(Set.class, Object.class, Registry.class));
                MethodHandle finalizeHandle = pub.unreflect(provIface.getMethod("finalize", MinecraftServer.class, long.class))
                        .asType(MethodType.methodType(void.class, Object.class, MinecraftServer.class, long.class));
                Class<?> mbsCls = Class.forName("com.teamabnormals.blueprint.common.world.modification.ModdedBiomeSource");
                Constructor<?> mbsCtor = mbsCls.getConstructor(
                        Registry.class, BiomeSource.class, ArrayList.class, int.class, long.class, long.class);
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
                Object dmType = null;
                MethodHandle getDataMapHandle = null;
                try {
                    Class<?> dmCls = Class.forName("com.teamabnormals.blueprint.core.other.BlueprintDataMaps");
                    dmType = dmCls.getField("MODDED_BIOME_SLICE_SIZES").get(null);
                    Class<?> dmTypeCls = Class.forName("net.neoforged.neoforge.registries.datamaps.DataMapType");
                    getDataMapHandle = pub.unreflect(Registry.class.getMethod("getDataMap", dmTypeCls))
                            .asType(MethodType.methodType(Map.class, Registry.class, Object.class));
                } catch (Throwable ignored) {
                }
                built = new BlueprintHandles(
                        slicesKey, markerKey, origProvInstance,
                        weightHandle, levelsHandle, providerHandle, getAdditionalHandle, finalizeHandle,
                        mbsCtor, dmType, getDataMapHandle, sliceSize);
            } catch (ClassNotFoundException ignored) {
                built = null;
            } catch (Throwable t) {
                LOGGER.warn("[OalgoCraft] Blueprint handle initialization failed: {}", t.toString());
                built = null;
            } finally {
                bpHandles = built;
                bpInitAttempted = true;
            }
            return built;
        }
    }

    private static BiolithHandles resolveBiolithHandles() {
        if (biolithInitAttempted) {
            return biolithHandles;
        }
        synchronized (SeedGenBiomeInitHelper.class) {
            if (biolithInitAttempted) {
                return biolithHandles;
            }
            BiolithHandles built = null;
            try {
                MethodHandles.Lookup pub = MethodHandles.publicLookup();
                Class<?> coordCls = Class.forName("com.terraformersmc.biolith.impl.biome.BiomeCoordinator");
                MethodHandle setEarlyHandle = pub.unreflect(coordCls.getMethod("setEarlyBiomeLookup", HolderGetter.class))
                        .asType(MethodType.methodType(void.class, HolderGetter.class));
                Field raField = coordCls.getDeclaredField("registryAccess");
                raField.setAccessible(true);
                MethodHandle isServerStartedHandle = pub.unreflect(coordCls.getMethod("isServerStarted"))
                        .asType(MethodType.methodType(boolean.class));
                Field overworldField = coordCls.getField("OVERWORLD");
                Field netherField = coordCls.getField("NETHER");
                Field endField = coordCls.getField("END");
                Class<?> dbpCls = Class.forName("com.terraformersmc.biolith.impl.biome.DimensionBiomePlacement");
                Class<?> noiseCls = Class.forName("com.terraformersmc.biolith.impl.noise.OpenSimplexNoise2");
                Constructor<?> noiseCtor = noiseCls.getConstructor(long.class);
                Field noiseField = dbpCls.getDeclaredField("replacementNoise");
                noiseField.setAccessible(true);
                Field randField = dbpCls.getDeclaredField("seedRandom");
                randField.setAccessible(true);
                Field seedletsField = dbpCls.getDeclaredField("seedlets");
                seedletsField.setAccessible(true);
                Field replacementReqField = dbpCls.getDeclaredField("replacementRequests");
                replacementReqField.setAccessible(true);
                Field subBiomeReqField = dbpCls.getDeclaredField("subBiomeRequests");
                subBiomeReqField.setAccessible(true);
                built = new BiolithHandles(
                        setEarlyHandle, raField, isServerStartedHandle,
                        overworldField, netherField, endField,
                        noiseCtor, noiseField, randField, seedletsField,
                        replacementReqField, subBiomeReqField);
            } catch (ClassNotFoundException ignored) {
                built = null;
            } catch (Throwable t) {
                LOGGER.warn("[OalgoCraft] Biolith handle initialization failed: {}", t.toString());
                built = null;
            } finally {
                biolithHandles = built;
                biolithInitAttempted = true;
            }
            return built;
        }
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    private static NoiseBasedChunkGenerator applyBlueprintSlices(
            RegistryAccess registries,
            ResourceKey<Level> dimension,
            NoiseBasedChunkGenerator generator,
            long seed) {
        BlueprintHandles h = resolveBlueprintHandles();
        if (h == null) {
            return generator;
        }
        try {
            Optional<Registry<Object>> slicesRegOpt = registries.lookup((ResourceKey) h.slicesKey());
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
            Holder.Reference<Biome> markerHolder = biomeRegistry.getOrThrow((ResourceKey) h.markerKey());
            Object origProvInstance = h.origProvInstance();

            Identifier dimId = dimension.identifier();
            ArrayList<Pair<Identifier, Object>> sliceList = new ArrayList<>();
            for (Map.Entry<ResourceKey<Object>, Object> entry : entries) {
                Object slice = entry.getValue();
                int weight = (int) h.weightHandle().invokeExact(slice);
                if (weight <= 0) {
                    continue;
                }
                HashSet<?> levels = (HashSet<?>) h.levelsHandle().invokeExact(slice);
                if (!matchesDimension(levels, dimension, dimId)) {
                    continue;
                }
                Object provider = (Object) h.providerHandle().invokeExact(slice);
                if (provider != origProvInstance) {
                    Set<?> extra = (Set<?>) h.getAdditionalHandle().invokeExact(provider, (Registry) biomeRegistry);
                    if (extra == null || extra.isEmpty() || (extra.size() == 1 && extra.contains(markerHolder))) {
                        continue;
                    }
                    try {
                        h.finalizeHandle().invokeExact(provider, (MinecraftServer) null, seed);
                    } catch (Throwable ignored) {
                        // Safe fallback if a custom provider dereferences MinecraftServer on client
                    }
                }
                sliceList.add(Pair.of(entry.getKey().identifier(), slice));
            }
            if (sliceList.isEmpty()) {
                return generator;
            }
            if (sliceList.size() == 1 && (Object) h.providerHandle().invokeExact(sliceList.getFirst().getSecond()) == origProvInstance) {
                return generator;
            }
            sliceList.sort(Comparator.comparing(Pair::getFirst, Identifier::compareTo));

            int sliceSize = resolveDimensionSliceSize(registries, dimId, h.defaultSliceSize());
            BiomeSource moddedBs = (BiomeSource) h.mbsCtor().newInstance(
                    biomeRegistry,
                    generator.getBiomeSource(),
                    sliceList,
                    sliceSize,
                    seed,
                    (long) dimId.hashCode()
            );
            return new NoiseBasedChunkGenerator(moddedBs, generator.generatorSettings());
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
        BlueprintHandles h = resolveBlueprintHandles();
        if (h == null || h.dmType() == null || h.getDataMapHandle() == null) {
            return defaultSize;
        }
        try {
            Registry<?> stems = registries.lookup(Registries.LEVEL_STEM).orElse(null);
            if (stems == null) {
                Class<?> cwCls = Class.forName("mobius.seedrenderer.dh.ClientWorldgen");
                Object cwStems = cwCls.getMethod("dimensions").invoke(null);
                if (cwStems instanceof Registry<?> r) {
                    stems = r;
                }
            }
            if (stems != null) {
                Map<?, ?> map = (Map<?, ?>) h.getDataMapHandle().invokeExact(stems, h.dmType());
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

    private static void setBiolithDimensionType(BiomeSource biomeSource, Holder<DimensionType> dimTypeHolder) {
        if (biomeSource == null || dimTypeHolder == null) {
            return;
        }
        try {
            Method setDimType = biomeSource.getClass().getMethod("biolith$setDimensionType", Holder.class);
            setDimType.invoke(biomeSource, dimTypeHolder);
        } catch (Throwable ignored) {
        }
    }

    @SuppressWarnings("unchecked")
    private static void applyBiolith(
            RegistryAccess registries,
            ResourceKey<Level> dimension,
            Holder<DimensionType> dimTypeHolder,
            BiomeSource biomeSource,
            long seed) {
        BiolithHandles h = resolveBiolithHandles();
        if (h == null) {
            return;
        }
        try {
            Registry<Biome> biomeRegistry = registries.lookupOrThrow(Registries.BIOME);
            h.setEarlyHandle().invokeExact((HolderGetter) biomeRegistry);

            if (h.raField().get(null) == null) {
                h.raField().set(null, registries);
            }

            // Initialize DimensionBiomePlacement noise + seedlets + finalized request sets on MP clients
            // where BiomeCoordinator.handleWorldStarting(ServerLevel) never ran.
            boolean serverStarted = (boolean) h.isServerStartedHandle().invokeExact();
            if (!serverStarted) {
                Field placementField = null;
                if (Level.OVERWORLD.equals(dimension)) {
                    placementField = h.overworldField();
                } else if (Level.NETHER.equals(dimension)) {
                    placementField = h.netherField();
                } else if (Level.END.equals(dimension)) {
                    placementField = h.endField();
                }
                if (placementField != null) {
                    Object placement = placementField.get(null);
                    if (placement != null) {
                        Object noise = h.noiseCtor().newInstance(seed);
                        h.noiseField().set(placement, noise);
                        h.randField().set(placement, new java.util.Random(seed));

                        int[] seedlets = (int[]) h.seedletsField().get(placement);
                        if (seedlets != null && seedlets.length >= 8) {
                            for (int i = 0; i < 8; i++) {
                                seedlets[i] = (int) ((seed >> (i * 8)) & 255L);
                            }
                        }

                        Method cachedComplete = null;
                        Class<?> cachedReqClass = null;
                        for (Field reqField : new Field[]{h.replacementReqField(), h.subBiomeReqField()}) {
                            Map<?, ?> reqMap = (Map<?, ?>) reqField.get(placement);
                            if (reqMap != null) {
                                for (Object reqSet : reqMap.values()) {
                                    if (reqSet != null) {
                                        Class<?> cls = reqSet.getClass();
                                        if (cls != cachedReqClass) {
                                            cachedComplete = cls.getDeclaredMethod("complete", HolderGetter.class);
                                            cachedComplete.setAccessible(true);
                                            cachedReqClass = cls;
                                        }
                                        cachedComplete.invoke(reqSet, biomeRegistry);
                                    }
                                }
                            }
                        }
                    }
                }
            }

            if (dimTypeHolder != null) {
                setBiolithDimensionType(biomeSource, dimTypeHolder);
            }
            try {
                Method refresh = biomeSource.getClass().getMethod("biolith$refreshBiomeEntries");
                refresh.invoke(biomeSource);
            } catch (NoSuchMethodException ignored) {
                // Not a MultiNoiseBiomeSource
            }
        } catch (Throwable t) {
            if (isSeedGenEnabled()) {
                LOGGER.warn("[OalgoCraft] Biolith client biome init failed for {}: {}", dimension.identifier(), t.toString());
            } else {
                LOGGER.debug("[OalgoCraft] Biolith client biome init skipped (SeedGen disabled) for {}: {}", dimension.identifier(), t.toString());
            }
        }
    }
}
