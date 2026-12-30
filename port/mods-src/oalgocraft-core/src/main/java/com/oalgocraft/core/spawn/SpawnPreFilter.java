package com.oalgocraft.core.spawn;

import com.oalgocraft.core.OalgoCraft;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.WeakHashMap;
import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.core.Registry;
import net.minecraft.core.registries.Registries;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.random.Weighted;
import net.minecraft.world.attribute.EnvironmentAttributes;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.SpawnPlacementType;
import net.minecraft.world.entity.SpawnPlacementTypes;
import net.minecraft.world.entity.SpawnPlacements;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.MobSpawnSettings;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.levelgen.structure.StructureSpawnOverride;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.timeline.Timeline;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;

/**
 * Exact, registry-derived read-only pre-filters for {@link ParallelSpawnCoordinator}.
 *
 * <p>Eliminates wasted spawn proposals (empty dimension/biome categories, out-of-despawn-range
 * chunks/heights/candidates, dry sections for water categories, mid-air or solid-occupied cells
 * for ground categories) while preserving exact vanilla mob spawn rates, pack sizes, and caps.
 *
 * <p>Kill-switches:
 * <ul>
 *   <li>{@code -Doalgocraft.parallel_spawn.prefilter=false} disables all distance/geometry/biome
 *       pre-filters and restores legacy proposal generation.</li>
 *   <li>{@code -Doalgocraft.parallel_spawn.biome_prefilter=false} disables dimension/section biome
 *       empty-category pruning while keeping distance and block-geometry pre-filters active.</li>
 * </ul>
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class SpawnPreFilter {
    static final int PLACEMENT_ON_GROUND = 1;
    static final int PLACEMENT_IN_WATER = 1 << 1;
    static final int PLACEMENT_IN_LAVA = 1 << 2;
    static final int PLACEMENT_UNRESTRICTED = 1 << 3;

    /**
     * Maximum horizontal Euclidean displacement of one pack-walk step
     * ({@code dx, dz in [-5, +5]} -> {@code sqrt(5^2 + 5^2) = sqrt(50)}).
     */
    static final double MAX_STEP_HORIZ_EUCLIDEAN = Math.sqrt(50.0);

    static final int DEFAULT_BASE_PACK_SIZE = 4;
    static final int MAX_SPECULATIVE_ATTEMPTS = 8;

    static final boolean ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.parallel_spawn.prefilter", "true"));
    static final boolean BIOME_PREFILTER_ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.parallel_spawn.biome_prefilter", "true"));

    /**
     * Weak-keyed Server-thread cache of immutable dimension spawn profiles so unloaded worlds are
     * never retained. Also cleared eagerly on {@link ServerStoppedEvent}.
     */
    private static final Map<ServerLevel, CachedDimensionProfile> DIMENSION_CACHE =
            Collections.synchronizedMap(new WeakHashMap<>());

    private SpawnPreFilter() {}

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        clearCache();
    }

    static void clearCache() {
        DIMENSION_CACHE.clear();
    }

    static DimensionProfile getOrBuildProfile(
            ServerLevel level,
            ChunkGenerator generator,
            MobCategory[] categories,
            int catCount) {
        if (!ENABLED || level == null || generator == null) {
            return DimensionProfile.conservative();
        }
        int despawnStamp = computeDespawnStamp(categories, catCount);
        CachedDimensionProfile cached = DIMENSION_CACHE.get(level);
        if (cached != null
                && cached.generator == generator
                && cached.despawnStamp == despawnStamp) {
            return cached.profile;
        }
        DimensionProfile built = buildDimensionProfile(level, generator);
        DIMENSION_CACHE.put(level, new CachedDimensionProfile(generator, despawnStamp, built));
        return built;
    }

    static int computeDespawnStamp(MobCategory[] categories, int catCount) {
        int h = catCount;
        for (int i = 0; i < catCount; i++) {
            MobCategory c = categories[i];
            h = 31 * h + (c != null ? (c.ordinal() * 131 + c.getDespawnDistance()) : 0);
        }
        return h;
    }

    private static DimensionProfile buildDimensionProfile(ServerLevel level, ChunkGenerator generator) {
        try {
            // If any dimension timeline dynamically modifies NATURAL_MOB_SPAWNS at runtime, stay
            // conservative so time-gated spawns are never pruned.
            for (Holder<Timeline> timelineHolder : level.dimensionType().timelines()) {
                if (timelineHolder != null
                        && timelineHolder.value().attributes().contains(EnvironmentAttributes.NATURAL_MOB_SPAWNS)) {
                    return DimensionProfile.conservative();
                }
            }

            Set<Holder<Biome>> possibleBiomes = generator.getBiomeSource().possibleBiomes();
            if (possibleBiomes == null || possibleBiomes.isEmpty()) {
                return DimensionProfile.conservative();
            }

            MobCategory[] allCategories = MobCategory.values();
            int numCats = allCategories.length;

            boolean[] anySpawnable = new boolean[numCats];
            boolean[] anyFarSpawn = new boolean[numCats];
            int[] maxDespawn = new int[numCats];
            int[] placementMasks = new int[numCats];
            int[] maxPackSize = new int[numCats];
            for (int i = 0; i < numCats; i++) {
                maxDespawn[i] = allCategories[i].getDespawnDistance();
                maxPackSize[i] = DEFAULT_BASE_PACK_SIZE;
            }

            MobSpawnSettings dimBase = level.dimensionType()
                    .attributes()
                    .applyModifier(EnvironmentAttributes.NATURAL_MOB_SPAWNS, MobSpawnSettings.EMPTY);

            IdentityHashMap<Biome, int[]> biomePlacementMasks =
                    new IdentityHashMap<>(Math.max(16, possibleBiomes.size() * 2));

            for (Holder<Biome> biomeHolder : possibleBiomes) {
                if (biomeHolder == null || !biomeHolder.isBound()) {
                    continue;
                }
                Biome biome = biomeHolder.value();
                MobSpawnSettings settings = biome.getModifiedEnvironmentAttributes()
                        .applyModifier(EnvironmentAttributes.NATURAL_MOB_SPAWNS, dimBase);
                int[] perBiomeMasks = new int[numCats];
                for (int ci = 0; ci < numCats; ci++) {
                    MobCategory cat = allCategories[ci];
                    List<Weighted<MobSpawnSettings.SpawnerData>> entries =
                            settings.getMobsToSpawn(cat).unwrap();
                    if (entries.isEmpty()) {
                        continue;
                    }
                    int bMask = 0;
                    for (int e = 0, en = entries.size(); e < en; e++) {
                        MobSpawnSettings.SpawnerData data = entries.get(e).value();
                        EntityType<?> type = data.type();
                        if (type == null || type.getCategory() == MobCategory.MISC || !type.canSummon()) {
                            continue;
                        }
                        anySpawnable[ci] = true;
                        if (type.canSpawnFarFromPlayer()) {
                            anyFarSpawn[ci] = true;
                        }
                        int typeDespawn = type.getCategory().getDespawnDistance();
                        if (typeDespawn > maxDespawn[ci]) {
                            maxDespawn[ci] = typeDespawn;
                        }
                        int packMax = data.count().maxInclusive();
                        if (packMax > maxPackSize[ci]) {
                            maxPackSize[ci] = packMax;
                        }
                        int ptMask = classifyPlacementType(SpawnPlacements.getPlacementType(type));
                        bMask |= ptMask;
                        placementMasks[ci] |= ptMask;
                    }
                    perBiomeMasks[ci] = bMask;
                }
                biomePlacementMasks.put(biome, perBiomeMasks);
            }

            // Include structure spawn overrides for any structure whose biome set intersects this dimension.
            Registry<Structure> structureRegistry =
                    level.registryAccess().lookup(Registries.STRUCTURE).orElse(null);
            if (structureRegistry != null) {
                for (Structure structure : structureRegistry) {
                    Map<MobCategory, StructureSpawnOverride> overrides = structure.spawnOverrides();
                    if (overrides == null || overrides.isEmpty()) {
                        continue;
                    }
                    if (!intersectsAnyBiome(structure.biomes(), possibleBiomes)) {
                        continue;
                    }
                    for (Map.Entry<MobCategory, StructureSpawnOverride> entry : overrides.entrySet()) {
                        MobCategory cat = entry.getKey();
                        StructureSpawnOverride override = entry.getValue();
                        if (cat == null || override == null) {
                            continue;
                        }
                        int ci = cat.ordinal();
                        if (ci < 0 || ci >= numCats) {
                            continue;
                        }
                        List<Weighted<MobSpawnSettings.SpawnerData>> spawns = override.spawns().unwrap();
                        for (int s = 0, sn = spawns.size(); s < sn; s++) {
                            MobSpawnSettings.SpawnerData data = spawns.get(s).value();
                            EntityType<?> type = data.type();
                            if (type == null || type.getCategory() == MobCategory.MISC || !type.canSummon()) {
                                continue;
                            }
                            anySpawnable[ci] = true;
                            if (type.canSpawnFarFromPlayer()) {
                                anyFarSpawn[ci] = true;
                            }
                            int typeDespawn = type.getCategory().getDespawnDistance();
                            if (typeDespawn > maxDespawn[ci]) {
                                maxDespawn[ci] = typeDespawn;
                            }
                            int packMax = data.count().maxInclusive();
                            if (packMax > maxPackSize[ci]) {
                                maxPackSize[ci] = packMax;
                            }
                            placementMasks[ci] |= classifyPlacementType(SpawnPlacements.getPlacementType(type));
                        }
                    }
                }
            }

            CategoryProfile[] profiles = new CategoryProfile[numCats];
            for (int i = 0; i < numCats; i++) {
                profiles[i] = CategoryProfile.of(
                        anySpawnable[i],
                        anyFarSpawn[i],
                        maxDespawn[i],
                        placementMasks[i],
                        maxPackSize[i]);
            }
            return new DimensionProfile(profiles, biomePlacementMasks, true);
        } catch (Throwable ignored) {
            return DimensionProfile.conservative();
        }
    }

    private static boolean intersectsAnyBiome(
            HolderSet<Biome> structureBiomes, Set<Holder<Biome>> possibleBiomes) {
        if (structureBiomes == null) {
            return true;
        }
        for (Holder<Biome> holder : possibleBiomes) {
            if (holder != null && structureBiomes.contains(holder)) {
                return true;
            }
        }
        return false;
    }

    static int classifyPlacementType(SpawnPlacementType type) {
        if (type == SpawnPlacementTypes.ON_GROUND) {
            return PLACEMENT_ON_GROUND;
        }
        if (type == SpawnPlacementTypes.IN_WATER) {
            return PLACEMENT_IN_WATER;
        }
        if (type == SpawnPlacementTypes.IN_LAVA) {
            return PLACEMENT_IN_LAVA;
        }
        return PLACEMENT_UNRESTRICTED;
    }

    /**
     * Resolves the safe placement mask for a chunk. Chunks intersecting any structure
     * ({@code chunkHasStructures == true}) fall back to {@link #PLACEMENT_UNRESTRICTED} so mods
     * that dynamically swap structure spawn lists via {@code LevelEvent.PotentialSpawns} (such as
     * Twilight Forest {@code ControlledSpawns}) can spawn flying/custom-placement mobs even when
     * the dimension's base biomes only list {@code ON_GROUND}/{@code IN_WATER} mobs.
     */
    static int effectiveChunkPlacementMask(
            boolean prefilterEnabled, boolean chunkHasStructures, int dimPlacementMask) {
        return (prefilterEnabled && !chunkHasStructures)
                ? dimPlacementMask
                : PLACEMENT_UNRESTRICTED;
    }

    /**
     * Returns {@code true} when {@code (x, z)} is at least 2 blocks inside the 16x16 chunk so
     * {@code BiomeManager}'s {@code +-2} Voronoi jitter stays strictly inside this chunk.
     */
    static boolean isInteriorBlock(int x, int z, int chunkMinX, int chunkMinZ) {
        int lx = x - chunkMinX;
        int lz = z - chunkMinZ;
        return lx >= 2 && lx <= 13 && lz >= 2 && lz <= 13;
    }

    /**
     * Minimum squared horizontal distance from any player to the 16x16 chunk footprint
     * {@code [chunkMinX, chunkMinX + 16] x [chunkMinZ, chunkMinZ + 16]}.
     */
    static double minHorizDistSqrToChunk(
            double[] playerCoords, int playerCoordLen, int chunkMinX, int chunkMinZ) {
        int len = Math.min(playerCoordLen, playerCoords.length);
        if (len < 3) {
            return Double.POSITIVE_INFINITY;
        }
        double minX = chunkMinX;
        double maxX = chunkMinX + 16.0;
        double minZ = chunkMinZ;
        double maxZ = chunkMinZ + 16.0;
        double best = Double.POSITIVE_INFINITY;
        for (int i = 0; i + 2 < len; i += 3) {
            double dx = clampDist(playerCoords[i], minX, maxX);
            double dz = clampDist(playerCoords[i + 2], minZ, maxZ);
            double d2 = dx * dx + dz * dz;
            if (d2 < best) {
                best = d2;
            }
        }
        return best;
    }

    /**
     * Minimum squared vertical distance {@code (playerY - y)^2} across snapshot players.
     * Because {@code startY} never changes during a pack walk, if this exceeds
     * {@code maxDespawnDistSqr}, no step in the group can ever come within despawn distance.
     */
    static double minPlayerDySqr(double[] playerCoords, int playerCoordLen, double y) {
        int len = Math.min(playerCoordLen, playerCoords.length);
        if (len < 3) {
            return Double.POSITIVE_INFINITY;
        }
        double best = Double.POSITIVE_INFINITY;
        for (int i = 0; i + 2 < len; i += 3) {
            double dy = playerCoords[i + 1] - y;
            double d2 = dy * dy;
            if (d2 < best) {
                best = d2;
            }
        }
        return best;
    }

    /**
     * Lower bound on squared 3D distance from any player to any block at fixed {@code y} reachable
     * within {@code horizMargin} blocks of chunk {@code [chunkMinX, chunkMinX + 16] x [chunkMinZ, chunkMinZ + 16]}.
     */
    static double min3dDistSqrToChunkWithMargin(
            double[] playerCoords,
            int playerCoordLen,
            int chunkMinX,
            int chunkMinZ,
            double y,
            double horizMargin) {
        int len = Math.min(playerCoordLen, playerCoords.length);
        if (len < 3) {
            return Double.POSITIVE_INFINITY;
        }
        double minX = chunkMinX;
        double maxX = chunkMinX + 16.0;
        double minZ = chunkMinZ;
        double maxZ = chunkMinZ + 16.0;
        double margin = Math.max(0.0, horizMargin);
        double best = Double.POSITIVE_INFINITY;
        for (int i = 0; i + 2 < len; i += 3) {
            double dx = clampDist(playerCoords[i], minX, maxX);
            double dy = playerCoords[i + 1] - y;
            double dz = clampDist(playerCoords[i + 2], minZ, maxZ);
            double hDist = Math.hypot(dx, dz) - margin;
            double effH = hDist > 0.0 ? hDist : 0.0;
            double d2 = effH * effH + dy * dy;
            if (d2 < best) {
                best = d2;
            }
        }
        return best;
    }

    /**
     * Lower bound on squared 3D distance from any player to any point at fixed {@code y} reachable
     * within {@code horizMargin} horizontal blocks of {@code (x, y, z)}.
     */
    static double min3dDistSqrToPointWithMargin(
            double[] playerCoords,
            int playerCoordLen,
            double x,
            double y,
            double z,
            double horizMargin) {
        int len = Math.min(playerCoordLen, playerCoords.length);
        if (len < 3) {
            return Double.POSITIVE_INFINITY;
        }
        double margin = Math.max(0.0, horizMargin);
        double best = Double.POSITIVE_INFINITY;
        for (int i = 0; i + 2 < len; i += 3) {
            double dx = playerCoords[i] - x;
            double dy = playerCoords[i + 1] - y;
            double dz = playerCoords[i + 2] - z;
            double hDist = Math.hypot(dx, dz) - margin;
            double effH = hDist > 0.0 ? hDist : 0.0;
            double d2 = effH * effH + dy * dy;
            if (d2 < best) {
                best = d2;
            }
        }
        return best;
    }

    private static double clampDist(double p, double min, double max) {
        if (p < min) {
            return min - p;
        }
        if (p > max) {
            return p - max;
        }
        return 0.0;
    }

    /**
     * Pure-boolean decision core for {@link #passesInChunkGeometry} so unit tests can exhaustively
     * verify every combination of placement mask and block/fluid/ground predicates.
     */
    static boolean matchesGeometryPredicates(
            int placementMask,
            boolean posFullCollision,
            boolean posFluidEmpty,
            boolean posWater,
            boolean posLava,
            boolean posSignalOrPrevent,
            boolean belowAirOrVanillaLiquid,
            boolean aboveRedstoneConductor,
            boolean aboveValidEmptyGroundHeadroom) {
        if (placementMask == 0 || posFullCollision) {
            return false;
        }
        if ((placementMask & PLACEMENT_UNRESTRICTED) != 0) {
            return true;
        }
        if ((placementMask & PLACEMENT_IN_WATER) != 0 && posWater && !aboveRedstoneConductor) {
            return true;
        }
        if ((placementMask & PLACEMENT_IN_LAVA) != 0 && posLava) {
            return true;
        }
        return (placementMask & PLACEMENT_ON_GROUND) != 0
                && posFluidEmpty
                && !posSignalOrPrevent
                && !belowAirOrVanillaLiquid
                && aboveValidEmptyGroundHeadroom;
    }

    /**
     * Read-only in-chunk block/fluid/ground geometry pre-filter executed on parallel worker threads
     * strictly against the target quiescent {@link LevelChunk}.
     *
     * <p>Every rejection corresponds 1:1 to a condition that vanilla
     * {@code NaturalSpawner.isValidSpawnPostitionForType} ({@code noCollision} and
     * {@code SpawnPlacements.isSpawnPositionOk}) is guaranteed to reject for every entity allowed
     * by {@code placementMask}.
     */
    static boolean passesInChunkGeometry(
            int placementMask,
            LevelChunk chunk,
            LevelChunkSection curSection,
            LevelChunkSection belowSection,
            LevelChunkSection aboveSection,
            int x,
            int y,
            int z,
            BlockPos.MutableBlockPos scratchPos) {
        if (placementMask == 0) {
            return false;
        }
        int lx = x & 15;
        int ly = y & 15;
        int lz = z & 15;
        boolean curOnlyAir = curSection == null || curSection.hasOnlyAir();

        if ((placementMask & PLACEMENT_UNRESTRICTED) != 0) {
            if (curOnlyAir) {
                return true;
            }
            BlockState posState = curSection.getBlockState(lx, ly, lz);
            scratchPos.set(x, y, z);
            return !posState.isCollisionShapeFullBlock(chunk, scratchPos);
        }

        // O(1) section-level air/fluid shortcuts before any PalettedContainer lookup.
        boolean curHasFluid = !curOnlyAir && curSection.hasFluid();
        boolean allowGround = (placementMask & PLACEMENT_ON_GROUND) != 0;
        boolean allowWater = (placementMask & PLACEMENT_IN_WATER) != 0 && curHasFluid;
        boolean allowLava = (placementMask & PLACEMENT_IN_LAVA) != 0 && curHasFluid;

        boolean belowOnlyAir = belowSection == null || belowSection.hasOnlyAir();
        if (belowOnlyAir) {
            allowGround = false;
        }
        if (!allowGround && !allowWater && !allowLava) {
            return false;
        }

        BlockState posState = curOnlyAir
                ? Blocks.AIR.defaultBlockState()
                : curSection.getBlockState(lx, ly, lz);
        if (!curOnlyAir) {
            scratchPos.set(x, y, z);
            if (posState.isCollisionShapeFullBlock(chunk, scratchPos)) {
                return false;
            }
        }

        FluidState posFluid = curHasFluid ? posState.getFluidState() : Fluids.EMPTY.defaultFluidState();

        if (allowWater && posFluid.is(FluidTags.WATER)) {
            if (aboveSection == null || aboveSection.hasOnlyAir()) {
                return true;
            }
            BlockState aboveState = aboveSection.getBlockState(lx, (y + 1) & 15, lz);
            if (aboveState.isAir()) {
                return true;
            }
            scratchPos.set(x, y + 1, z);
            if (!aboveState.isRedstoneConductor(chunk, scratchPos)) {
                return true;
            }
        }

        if (allowLava && posFluid.is(FluidTags.LAVA)) {
            return true;
        }

        if (allowGround
                && posFluid.isEmpty()
                && !posState.isSignalSource()
                && !posState.is(BlockTags.PREVENT_MOB_SPAWNING_INSIDE)) {
            BlockState belowState = belowSection.getBlockState(lx, (y - 1) & 15, lz);
            if (!belowState.isAir()
                    && !belowState.is(Blocks.WATER)
                    && !belowState.is(Blocks.LAVA)) {
                if (aboveSection == null || aboveSection.hasOnlyAir()) {
                    return true;
                }
                BlockState aboveState = aboveSection.getBlockState(lx, (y + 1) & 15, lz);
                if (aboveState.isAir()) {
                    return true;
                }
                scratchPos.set(x, y + 1, z);
                if (!aboveState.isCollisionShapeFullBlock(chunk, scratchPos)
                        && !aboveState.isSignalSource()
                        && aboveState.getFluidState().isEmpty()
                        && !aboveState.is(BlockTags.PREVENT_MOB_SPAWNING_INSIDE)) {
                    return true;
                }
            }
        }

        return false;
    }

    /**
     * Reusable zero-allocation palette consumer computing the union of allowed placement masks for
     * a {@link MobCategory} across a {@link LevelChunkSection}'s biome palette.
     */
    static final class BiomeMaskAccumulator implements Consumer<Holder<Biome>> {
        private Map<Biome, int[]> biomeMasks;
        private int catOrdinal;
        int mask;

        void reset(Map<Biome, int[]> biomeMasks, int catOrdinal) {
            this.biomeMasks = biomeMasks;
            this.catOrdinal = catOrdinal;
            this.mask = 0;
        }

        @Override
        public void accept(Holder<Biome> holder) {
            if (holder == null || !holder.isBound()) {
                this.mask |= PLACEMENT_UNRESTRICTED;
                return;
            }
            int[] masks = this.biomeMasks.get(holder.value());
            if (masks == null || this.catOrdinal < 0 || this.catOrdinal >= masks.length) {
                this.mask |= PLACEMENT_UNRESTRICTED;
            } else {
                this.mask |= masks[this.catOrdinal];
            }
        }
    }

    static int computeSectionInteriorMask(
            DimensionProfile dimProfile,
            int catOrdinal,
            int startY,
            LevelChunkSection curSection,
            LevelChunkSection belowSection,
            LevelChunkSection aboveSection,
            BiomeMaskAccumulator acc) {
        if (!dimProfile.exactDimensionCoverage || curSection == null) {
            return dimProfile.profileForOrdinal(catOrdinal).placementMask;
        }
        acc.reset(dimProfile.biomePlacementMasks, catOrdinal);
        curSection.getBiomes().forEachInPalette(acc);
        int localY = startY & 15;
        if (localY < 2 && belowSection != null) {
            belowSection.getBiomes().forEachInPalette(acc);
        } else if (localY > 13 && aboveSection != null) {
            aboveSection.getBiomes().forEachInPalette(acc);
        }
        return acc.mask;
    }

    record CategoryProfile(
            boolean anySpawnable,
            boolean anyCanSpawnFarFromPlayer,
            int maxDespawnDistance,
            double maxDespawnDistSqr,
            int placementMask,
            int maxPackSize,
            double maxWalkMargin) {

        static final CategoryProfile CONSERVATIVE = new CategoryProfile(
                true,
                true,
                128,
                Double.POSITIVE_INFINITY,
                PLACEMENT_UNRESTRICTED,
                DEFAULT_BASE_PACK_SIZE,
                DEFAULT_BASE_PACK_SIZE * MAX_STEP_HORIZ_EUCLIDEAN);

        static CategoryProfile of(
                boolean anySpawnable,
                boolean anyCanSpawnFarFromPlayer,
                int maxDespawnDistance,
                int placementMask,
                int maxPackSize) {
            int safePack = Math.max(DEFAULT_BASE_PACK_SIZE, maxPackSize);
            int safeDespawn = Math.max(0, maxDespawnDistance);
            boolean far = anyCanSpawnFarFromPlayer || safeDespawn <= 0;
            double despawnSqr = far ? Double.POSITIVE_INFINITY : ((double) safeDespawn * (double) safeDespawn);
            double walkMargin = safePack * MAX_STEP_HORIZ_EUCLIDEAN;
            return new CategoryProfile(
                    anySpawnable, far, safeDespawn, despawnSqr, placementMask, safePack, walkMargin);
        }
    }

    static final class DimensionProfile {
        private static final DimensionProfile CONSERVATIVE =
                new DimensionProfile(new CategoryProfile[0], Map.of(), false);

        final CategoryProfile[] byCategoryOrdinal;
        final Map<Biome, int[]> biomePlacementMasks;
        final boolean exactDimensionCoverage;

        DimensionProfile(
                CategoryProfile[] byCategoryOrdinal,
                Map<Biome, int[]> biomePlacementMasks,
                boolean exactDimensionCoverage) {
            this.byCategoryOrdinal = byCategoryOrdinal;
            this.biomePlacementMasks = biomePlacementMasks;
            this.exactDimensionCoverage = exactDimensionCoverage;
        }

        static DimensionProfile conservative() {
            return CONSERVATIVE;
        }

        CategoryProfile profileFor(MobCategory category) {
            return category != null ? profileForOrdinal(category.ordinal()) : CategoryProfile.CONSERVATIVE;
        }

        CategoryProfile profileForOrdinal(int ordinal) {
            if (!exactDimensionCoverage || ordinal < 0 || ordinal >= byCategoryOrdinal.length) {
                return CategoryProfile.CONSERVATIVE;
            }
            CategoryProfile p = byCategoryOrdinal[ordinal];
            return p != null ? p : CategoryProfile.CONSERVATIVE;
        }
    }

    private record CachedDimensionProfile(
            ChunkGenerator generator, int despawnStamp, DimensionProfile profile) {}

    /**
     * Reusable zero-allocation open-addressed map from packed {@code ChunkPos} ({@code long}) to
     * chunk index {@code [0 .. count-1]} inside the current quiescent {@code BatchSnapshot}.
     *
     * <p>Uses {@code value == 0} as the empty-slot sentinel (storing {@code index + 1}), so every
     * possible 64-bit {@code ChunkPos.pack(x, z)} key—including {@code (0, 0) -> 0L}—is supported
     * without collisions. Built strictly on the Server thread before parallel dispatch and read
     * concurrently without mutation during the Propose phase.
     */
    static final class ChunkIndexMap {
        private long[] keys = new long[0];
        private int[] values = new int[0]; // 0 = empty, >0 = index + 1
        private int mask;

        void build(LevelChunk[] chunks, int count) {
            if (count <= 0) {
                this.mask = 0;
                if (this.values.length > 0) {
                    java.util.Arrays.fill(this.values, 0);
                }
                return;
            }
            int minCapacity = Math.max(16, Integer.highestOneBit(Math.max(1, count * 2 - 1)) << 1);
            if (this.keys.length < minCapacity) {
                this.keys = new long[minCapacity];
                this.values = new int[minCapacity];
            } else {
                java.util.Arrays.fill(this.values, 0);
            }
            int m = this.keys.length - 1;
            this.mask = m;
            long[] ks = this.keys;
            int[] vs = this.values;
            for (int i = 0; i < count; i++) {
                long key = chunks[i].getPos().pack();
                int slot = mixKey(key) & m;
                while (vs[slot] != 0) {
                    slot = (slot + 1) & m;
                }
                ks[slot] = key;
                vs[slot] = i + 1;
            }
        }

        void buildFromPackedKeys(long[] packedKeys, int count) {
            if (count <= 0) {
                this.mask = 0;
                if (this.values.length > 0) {
                    java.util.Arrays.fill(this.values, 0);
                }
                return;
            }
            int minCapacity = Math.max(16, Integer.highestOneBit(Math.max(1, count * 2 - 1)) << 1);
            if (this.keys.length < minCapacity) {
                this.keys = new long[minCapacity];
                this.values = new int[minCapacity];
            } else {
                java.util.Arrays.fill(this.values, 0);
            }
            int m = this.keys.length - 1;
            this.mask = m;
            long[] ks = this.keys;
            int[] vs = this.values;
            for (int i = 0; i < count; i++) {
                long key = packedKeys[i];
                int slot = mixKey(key) & m;
                while (vs[slot] != 0) {
                    slot = (slot + 1) & m;
                }
                ks[slot] = key;
                vs[slot] = i + 1;
            }
        }

        int find(long packedChunkPos) {
            int[] vs = this.values;
            if (vs.length == 0) {
                return -1;
            }
            long[] ks = this.keys;
            int m = this.mask;
            int slot = mixKey(packedChunkPos) & m;
            while (true) {
                int v = vs[slot];
                if (v == 0) {
                    return -1;
                }
                if (ks[slot] == packedChunkPos) {
                    return v - 1;
                }
                slot = (slot + 1) & m;
            }
        }

        void trimIfOversized(int maxEntries) {
            if (this.keys.length > maxEntries) {
                this.keys = new long[0];
                this.values = new int[0];
                this.mask = 0;
            }
        }

        private static int mixKey(long k) {
            k ^= (k >>> 33);
            k *= 0xff51afd7ed558ccdL;
            k ^= (k >>> 33);
            return (int) k;
        }
    }
}
