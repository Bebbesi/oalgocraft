package com.oalgocraft.core.spawn;

import java.util.List;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.DistanceManager;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.util.Mth;
import net.minecraft.util.profiling.Profiler;
import net.minecraft.util.profiling.ProfilerFiller;
import net.minecraft.util.random.WeightedList;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.SpawnGroupData;
import net.minecraft.world.entity.SpawnPlacements;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.NaturalSpawner;
import net.minecraft.world.level.StructureManager;
import net.minecraft.world.level.biome.MobSpawnSettings;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.storage.LevelData;
import net.neoforged.neoforge.event.EventHooks;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Coordinates OalgoCraft's parallel natural spawning ("Propose in parallel -> Commit serially")
 * for {@link net.minecraft.server.level.ServerChunkCache#tickChunks}.
 *
 * <p>Thread-safety guarantees:
 * <ol>
 *   <li><b>Snapshot (Server thread):</b> Captures non-spectator player coordinates into an
 *       immutable {@code double[]}, dimension respawn center, {@code minY}, {@code gameTime}, and
 *       per-chunk eligibility flags before dispatching workers.</li>
 *   <li><b>Propose (Parallel workers, read-only):</b> Uses per-chunk deterministic
 *       {@link SplitMix64} seeded from {@code (chunkPos, gameTime, categoryOrdinal)} and reads
 *       strictly from the target {@link LevelChunk} ({@code getHeight}, {@code getBlockState})
 *       and the immutable snapshot. Workers NEVER call {@code ServerLevel.getBlockState},
 *       {@code ServerLevel.random}, {@code ServerLevel.players()}, {@code SpawnState},
 *       {@code EventHooks}, or entity constructors.</li>
 *   <li><b>Commit (Server thread, strictly serial in shuffled chunk order):</b> Runs
 *       {@code incrementInhabitedTime}, {@code tickThunder}, local/global cap checks,
 *       {@code mobsAt} (NeoForge {@code PotentialSpawns}), {@code SpawnPlacements},
 *       {@code noCollision}, {@code EntityType.create}, {@code finalizeSpawn},
 *       {@code addFreshEntityWithPassengers}, and {@code SpawnState.afterSpawn} strictly on the
 *       Server thread. Any worker or commit exception falls back cleanly to vanilla
 *       {@link NaturalSpawner#spawnForChunk} for that chunk.</li>
 * </ol>
 */
public final class ParallelSpawnCoordinator {
    private static final Logger LOGGER = LoggerFactory.getLogger(ParallelSpawnCoordinator.class);
    private static final int PACK_GROUP_COUNT = 3;
    private static final int PACK_SPREAD = 6;
    private static final int MAX_RETAINED_BATCH = 4096;
    private static final int EMPTY_NOT_TICKING_INDEX = -1;
    private static final int EMPTY_TICKING_INDEX = -2;
    private static final boolean CAP_PREFILTER_ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.parallel_spawn.cap_prefilter", "true"));
    private static final ThreadLocal<WorkerScratch> WORKER_SCRATCH =
            ThreadLocal.withInitial(WorkerScratch::new);
    private static final ThreadLocal<SnapshotScratch> SNAPSHOT_SCRATCH =
            ThreadLocal.withInitial(SnapshotScratch::new);

    private static volatile long lastLogGameTime = Long.MIN_VALUE;
    private static volatile boolean loggedInitBanner;

    private ParallelSpawnCoordinator() {}

    public static boolean shouldRunParallel(int chunkCount, List<MobCategory> categories) {
        return ParallelSpawnConfig.ENABLED
                && !categories.isEmpty()
                && chunkCount >= ParallelSpawnConfig.THRESHOLD
                && SpawnStateBridge.isAvailable();
    }

    public static boolean shouldRunParallel(
            ServerLevel level, int chunkCount, List<MobCategory> categories) {
        return shouldRunParallel(chunkCount, categories) && hasEligiblePlayers(level);
    }

    static boolean hasEligiblePlayers(ServerLevel level) {
        if (level == null) {
            return false;
        }
        List<ServerPlayer> players = level.players();
        for (int i = 0, n = players.size(); i < n; i++) {
            ServerPlayer player = players.get(i);
            if (!player.isSpectator() && player.isAlive()) {
                return true;
            }
        }
        return false;
    }

    public static void runBatch(
            ServerLevel level,
            DistanceManager distanceManager,
            List<LevelChunk> spawningChunks,
            List<MobCategory> filteredCategories,
            NaturalSpawner.SpawnState spawnState) {
        int chunkCount = spawningChunks.size();
        if (chunkCount == 0) {
            return;
        }

        if (!loggedInitBanner) {
            loggedInitBanner = true;
            LOGGER.info(
                    "[ParallelSpawn] Active (threads={}, threshold={}, logInterval={}t)",
                    ParallelSpawnConfig.WORKER_THREADS,
                    ParallelSpawnConfig.THRESHOLD,
                    ParallelSpawnConfig.LOG_INTERVAL_TICKS);
        }

        // Phase 1: Snapshot immutable world read-only state on Server thread before dispatch.
        StructureManager structureManager = level.structureManager();
        ChunkGenerator generator = level.getChunkSource().getGenerator();
        SnapshotScratch scratch = SNAPSHOT_SCRATCH.get();
        BatchSnapshot snapshot = captureSnapshot(
                level, distanceManager, generator, spawningChunks, filteredCategories, spawnState, scratch);

        ParallelSpawnMetrics metrics = ParallelSpawnMetrics.global();
        ProfilerFiller profiler = Profiler.get();
        BlockPos.MutableBlockPos commitPos = scratch.commitPos;
        SplitMix64 commitRng = scratch.commitRng;

        // Phase 2 & 3: Write read-only proposals into disjoint reusable primitive slots, then commit
        // strictly serially in exact shuffled chunk order. Skip worker-pool wakeups when active
        // uncapped chunks are below threshold.
        ChunkSlot[] slots = scratch.slots;
        long[] batchStats = scratch.batchStats;
        batchStats[0] = 0L; // pairsEvaluated
        batchStats[1] = 0L; // pairsPruned
        batchStats[2] = 0L; // proposalsGenerated
        batchStats[3] = 0L; // proposalsCommitted (also gates local-cap re-check after first spawn)
        batchStats[4] = 0L; // fallbacks
        batchStats[5] = 0L; // profilerPushed (0/1)
        try {
            if (snapshot.activeChunkCount == 0 || snapshot.playerCoordLen == 0) {
                metrics.recordBatchBypassed();
                for (int i = 0; i < chunkCount; i++) {
                    LevelChunk chunk = spawningChunks.get(i);
                    chunk.incrementInhabitedTime();
                    if (snapshot.inEntityTicking[i]) {
                        level.tickThunder(chunk);
                    }
                }
            } else if (!shouldDispatchParallel(snapshot.activeChunkCount, ParallelSpawnConfig.THRESHOLD)) {
                metrics.recordBatchBypassed();
                for (int i = 0; i < chunkCount; i++) {
                    ChunkSlot slot = slots[i];
                    proposeChunkSlot(snapshot, i, slot);
                    commitChunkSlot(
                            level,
                            snapshot,
                            snapshot.chunks[i],
                            i,
                            slot,
                            filteredCategories,
                            spawnState,
                            structureManager,
                            generator,
                            profiler,
                            commitPos,
                            commitRng,
                            batchStats);
                }
            } else {
                ParallelSpawnPipeline.shared().executeIndexed(
                        chunkCount,
                        ParallelSpawnConfig.THRESHOLD,
                        ParallelSpawnConfig.ENABLED,
                        index -> proposeChunkSlot(snapshot, index, slots[index]),
                        index -> commitChunkSlot(
                                level,
                                snapshot,
                                snapshot.chunks[index],
                                index,
                                slots[index],
                                filteredCategories,
                                spawnState,
                                structureManager,
                                generator,
                                profiler,
                                commitPos,
                                commitRng,
                                batchStats),
                        metrics);
            }
        } finally {
            if (batchStats[5] != 0L) {
                profiler.pop();
            }
            if (batchStats[0] != 0L) metrics.addCategoryPairsEvaluated(batchStats[0]);
            if (batchStats[1] != 0L) metrics.addCategoryPairsPruned(batchStats[1]);
            if (batchStats[2] != 0L) metrics.addProposalsGenerated(batchStats[2]);
            if (batchStats[3] != 0L) metrics.addProposalsCommitted(batchStats[3]);
            for (long f = batchStats[4]; f > 0L; f--) {
                metrics.incrementFallbacks();
            }
            scratch.releaseChunkRefs(chunkCount);
        }

        maybeLogPeriodicSummary(level.getGameTime(), metrics);
    }

    static boolean shouldDispatchParallel(int activeChunkCount, int threshold) {
        return activeChunkCount >= Math.max(2, threshold);
    }

    private static BatchSnapshot captureSnapshot(
            ServerLevel level,
            DistanceManager distanceManager,
            ChunkGenerator generator,
            List<LevelChunk> spawningChunks,
            List<MobCategory> filteredCategories,
            NaturalSpawner.SpawnState spawnState,
            SnapshotScratch scratch) {
        List<ServerPlayer> players = level.players();
        int maxPlayerCoords = players.size() * 3;
        double[] playerCoords = scratch.ensurePlayerCoords(maxPlayerCoords);
        int playerCount = 0;
        for (int i = 0, pn = players.size(); i < pn; i++) {
            ServerPlayer player = players.get(i);
            if (!player.isSpectator() && player.isAlive()) {
                int base = playerCount * 3;
                playerCoords[base] = player.getX();
                playerCoords[base + 1] = player.getY();
                playerCoords[base + 2] = player.getZ();
                playerCount++;
            }
        }
        int playerCoordLen = playerCount * 3;

        LevelData.RespawnData respawnData = level.getRespawnData();
        boolean hasRespawnInDim = respawnData.dimension() == level.dimension();
        double respawnX = 0.0;
        double respawnY = 0.0;
        double respawnZ = 0.0;
        if (hasRespawnInDim) {
            BlockPos rPos = respawnData.pos();
            respawnX = rPos.getX() + 0.5;
            respawnY = rPos.getY() + 0.5;
            respawnZ = rPos.getZ() + 0.5;
        }

        int n = spawningChunks.size();
        scratch.ensureCapacity(n);
        LevelChunk[] chunks = scratch.chunks;
        boolean[] inEntityTicking = scratch.inEntityTicking;
        boolean[] canSpawn = scratch.canSpawn;
        boolean[] chunkHasStructures = scratch.chunkHasStructures;
        int[] allowedCategoryMasks = scratch.allowedCategoryMasks;
        int catCount = filteredCategories.size();
        MobCategory[] categories = scratch.ensureCategories(catCount);
        for (int c = 0; c < catCount; c++) {
            categories[c] = filteredCategories.get(c);
        }
        SpawnPreFilter.DimensionProfile dimensionProfile =
                SpawnPreFilter.getOrBuildProfile(level, generator, categories, catCount);
        SpawnPreFilter.CategoryProfile[] categoryProfiles = scratch.ensureCategoryProfiles(catCount);
        for (int c = 0; c < catCount; c++) {
            categoryProfiles[c] = dimensionProfile.profileFor(categories[c]);
        }

        int allMask = catCount >= 31 ? -1 : ((1 << catCount) - 1);
        boolean canUseMask = catCount > 0 && catCount <= 31;
        boolean checkLocalCap = CAP_PREFILTER_ENABLED && canUseMask;
        boolean capSnapshotExact = checkLocalCap;

        int activeChunkCount = 0;
        for (int i = 0; i < n; i++) {
            LevelChunk chunk = spawningChunks.get(i);
            ChunkPos pos = chunk.getPos();
            chunks[i] = chunk;
            long packed = pos.pack();
            inEntityTicking[i] = distanceManager.inEntityTickingRange(packed);
            boolean chunkCanSpawn = level.canSpawnEntitiesInChunk(pos);
            canSpawn[i] = chunkCanSpawn;
            if (!chunkCanSpawn || playerCoordLen == 0) {
                chunkHasStructures[i] = false;
                allowedCategoryMasks[i] = 0;
            } else if (!canUseMask) {
                chunkHasStructures[i] = !chunk.getAllReferences().isEmpty();
                allowedCategoryMasks[i] = allMask;
                if (allMask != 0) {
                    activeChunkCount++;
                }
            } else {
                boolean hasStructures = !chunk.getAllReferences().isEmpty();
                chunkHasStructures[i] = hasStructures;
                double chunkMinHorizDistSqr = SpawnPreFilter.ENABLED
                        ? SpawnPreFilter.minHorizDistSqrToChunk(
                                playerCoords, playerCoordLen, pos.getMinBlockX(), pos.getMinBlockZ())
                        : 0.0;
                // Local mob counts only increase during commit (afterSpawn), so any category
                // already capped at tick start can never spawn this tick (exact vanilla parity).
                int mask = 0;
                for (int c = 0; c < catCount; c++) {
                    SpawnPreFilter.CategoryProfile catProfile = categoryProfiles[c];
                    if (SpawnPreFilter.ENABLED) {
                        if (SpawnPreFilter.BIOME_PREFILTER_ENABLED
                                && dimensionProfile.exactDimensionCoverage
                                && !hasStructures
                                && !catProfile.anySpawnable()) {
                            continue;
                        }
                        if (!catProfile.anyCanSpawnFarFromPlayer()) {
                            double maxReach = catProfile.maxDespawnDistance() + catProfile.maxWalkMargin();
                            if (chunkMinHorizDistSqr > maxReach * maxReach) {
                                continue;
                            }
                        }
                    }
                    if (!checkLocalCap) {
                        mask |= (1 << c);
                    } else {
                        try {
                            if (SpawnStateBridge.canSpawnForCategoryLocal(spawnState, categories[c], pos)) {
                                mask |= (1 << c);
                            }
                        } catch (Throwable ignored) {
                            capSnapshotExact = false;
                            mask |= (1 << c);
                        }
                    }
                }
                allowedCategoryMasks[i] = mask;
                if (mask != 0) {
                    activeChunkCount++;
                }
            }
        }

        SpawnPreFilter.ChunkIndexMap chunkIndexMap = scratch.chunkIndexMap;
        if (SpawnPreFilter.ENABLED && activeChunkCount > 0) {
            chunkIndexMap.build(chunks, n);
        }

        return new BatchSnapshot(
                chunks,
                inEntityTicking,
                canSpawn,
                chunkHasStructures,
                allowedCategoryMasks,
                chunkIndexMap,
                capSnapshotExact,
                activeChunkCount,
                categories,
                categoryProfiles,
                dimensionProfile,
                catCount,
                playerCoords,
                playerCoordLen,
                hasRespawnInDim,
                respawnX,
                respawnY,
                respawnZ,
                level.getMinY(),
                level.getGameTime());
    }

    /**
     * Read-only parallel worker evaluation for a single chunk writing directly into a disjoint
     * reusable {@link ChunkSlot} (zero heap allocations on steady-state ticks).
     */
    private static void proposeChunkSlot(BatchSnapshot snapshot, int index, ChunkSlot slot) {
        slot.reset();
        if (!snapshot.canSpawn[index] || snapshot.playerCoordLen == 0) {
            return;
        }
        int allowedMask = snapshot.allowedCategoryMasks[index];
        if (allowedMask == 0) {
            slot.pairsEvaluated = snapshot.catCount;
            slot.pairsPruned = snapshot.catCount;
            return;
        }
        try {
            LevelChunk chunk = snapshot.chunks[index];
            ChunkPos chunkPos = chunk.getPos();
            long packedPos = chunkPos.pack();
            int chunkX = chunkPos.x();
            int chunkZ = chunkPos.z();
            int chunkMinX = chunkPos.getMinBlockX();
            int chunkMinZ = chunkPos.getMinBlockZ();
            int minY = snapshot.minY;
            int minAllowedY = minY + 1;
            WorkerScratch workerScratch = WORKER_SCRATCH.get();
            BlockPos.MutableBlockPos scratchPos = workerScratch.pos;
            SplitMix64 rng = workerScratch.rng;
            MobCategory[] categories = snapshot.categories;
            SpawnPreFilter.CategoryProfile[] categoryProfiles = snapshot.categoryProfiles;
            SpawnPreFilter.DimensionProfile dimensionProfile = snapshot.dimensionProfile;
            boolean chunkHasStructures = snapshot.chunkHasStructures[index];
            LevelChunkSection[] sections = chunk.getSections();
            int sectionCount = sections.length;
            int catCount = snapshot.catCount;
            int playerCoordLen = snapshot.playerCoordLen;
            double[] playerCoords = snapshot.playerCoords;
            boolean hasRespawnInDim = snapshot.hasRespawnInDim;
            double respawnX = snapshot.respawnX;
            double respawnY = snapshot.respawnY;
            double respawnZ = snapshot.respawnZ;

            int pairsEvaluated = 0;
            int pairsPruned = 0;

            for (int ci = 0; ci < catCount; ci++) {
                if (catCount <= 31 && (allowedMask & (1 << ci)) == 0) {
                    pairsEvaluated++;
                    pairsPruned++;
                    continue;
                }
                MobCategory category = categories[ci];
                SpawnPreFilter.CategoryProfile catProfile = categoryProfiles[ci];
                pairsEvaluated++;
                rng.setSeed(SplitMix64.seedForChunkCategory(packedPos, snapshot.gameTime, category.ordinal()));

                int startX = chunkMinX + rng.nextInt(16);
                int startZ = chunkMinZ + rng.nextInt(16);
                int maxY = chunk.getHeight(Heightmap.Types.WORLD_SURFACE, startX, startZ) + 1;
                int startY = rng.nextIntBetweenInclusive(minY, maxY);

                if (startY < minAllowedY) {
                    pairsPruned++;
                    continue;
                }

                // Exact vertical + 3D chunk-with-walk-margin despawn distance pre-filter (startY is
                // fixed for the entire pack walk, so vertical dy never changes).
                if (SpawnPreFilter.ENABLED && !catProfile.anyCanSpawnFarFromPlayer()) {
                    double maxDespawnSqr = catProfile.maxDespawnDistSqr();
                    if (SpawnPreFilter.minPlayerDySqr(playerCoords, playerCoordLen, startY) > maxDespawnSqr
                            || SpawnPreFilter.min3dDistSqrToChunkWithMargin(
                                    playerCoords,
                                    playerCoordLen,
                                    chunkMinX,
                                    chunkMinZ,
                                    startY,
                                    catProfile.maxWalkMargin())
                                    > maxDespawnSqr) {
                        pairsPruned++;
                        continue;
                    }
                }

                int curSecIdx = chunk.getSectionIndex(startY);
                LevelChunkSection curSection =
                        (curSecIdx >= 0 && curSecIdx < sectionCount) ? sections[curSecIdx] : null;
                if (curSection != null && !curSection.hasOnlyAir()) {
                    scratchPos.set(startX, startY, startZ);
                    BlockState startState = curSection.getBlockState(startX & 15, startY & 15, startZ & 15);
                    if (startState.isRedstoneConductor(chunk, scratchPos)) {
                        pairsPruned++;
                        continue;
                    }
                }

                int belowSecIdx = chunk.getSectionIndex(startY - 1);
                LevelChunkSection belowSection =
                        (belowSecIdx >= 0 && belowSecIdx < sectionCount) ? sections[belowSecIdx] : null;
                int aboveSecIdx = chunk.getSectionIndex(startY + 1);
                LevelChunkSection aboveSection =
                        (aboveSecIdx >= 0 && aboveSecIdx < sectionCount) ? sections[aboveSecIdx] : null;

                int dimPlacementMask = catProfile.placementMask();
                int edgeMask = SpawnPreFilter.effectiveChunkPlacementMask(
                        SpawnPreFilter.ENABLED, chunkHasStructures, dimPlacementMask);
                int interiorMask = edgeMask;
                if (SpawnPreFilter.ENABLED
                        && SpawnPreFilter.BIOME_PREFILTER_ENABLED
                        && !chunkHasStructures
                        && dimensionProfile.exactDimensionCoverage
                        && curSection != null) {
                    interiorMask = SpawnPreFilter.computeSectionInteriorMask(
                            dimensionProfile,
                            category.ordinal(),
                            startY,
                            curSection,
                            belowSection,
                            aboveSection,
                            workerScratch.biomeMaskAcc);
                }

                boolean hasDespawnBound = SpawnPreFilter.ENABLED && !catProfile.anyCanSpawnFarFromPlayer();
                double maxDespawnSqr = catProfile.maxDespawnDistSqr();
                int maxPackSize = catProfile.maxPackSize();
                SpawnPreFilter.ChunkIndexMap chunkIndexMap = snapshot.chunkIndexMap;
                LevelChunk[] allChunks = snapshot.chunks;
                boolean[] allCanSpawn = snapshot.canSpawn;
                boolean[] allChunkHasStructures = snapshot.chunkHasStructures;

                int catGroupStart = slot.groupCount;
                for (int g = 0; g < PACK_GROUP_COUNT; g++) {
                    int x = startX;
                    int z = startZ;
                    int initialAttempts = Mth.ceil(rng.nextFloat() * 4.0F);
                    int groupCandStart = slot.candCount;

                    boolean hasSeed = false;
                    boolean seedEmitted = false;
                    boolean seedKnownSpawnable = false;
                    int seedX = 0;
                    int seedZ = 0;
                    double seedDistSqr = 0.0;

                    for (int attempt = 0; attempt < initialAttempts; attempt++) {
                        x += rng.nextInt(PACK_SPREAD) - rng.nextInt(PACK_SPREAD);
                        z += rng.nextInt(PACK_SPREAD) - rng.nextInt(PACK_SPREAD);

                        double px = x + 0.5;
                        double py = startY;
                        double pz = z + 0.5;

                        double distSqr = ParallelSpawnPipeline.nearestPlayerDistSqr(
                                playerCoords, playerCoordLen, px, py, pz);
                        if (distSqr <= ParallelSpawnPipeline.MIN_PLAYER_DIST_SQR
                                || Double.isInfinite(distSqr)) {
                            continue;
                        }
                        if (hasRespawnInDim
                                && ParallelSpawnPipeline.isWithinRespawnExclusion(
                                        respawnX, respawnY, respawnZ, px, py, pz)) {
                            continue;
                        }

                        int candChunkX = x >> 4;
                        int candChunkZ = z >> 4;
                        boolean inChunk = candChunkX == chunkX && candChunkZ == chunkZ;
                        LevelChunk targetChunk = inChunk ? chunk : null;
                        boolean knownSpawnable = inChunk;
                        boolean neighborHasStructures = false;

                        if (!inChunk && SpawnPreFilter.ENABLED) {
                            int neighborIdx = chunkIndexMap.find(ChunkPos.pack(candChunkX, candChunkZ));
                            if (neighborIdx >= 0) {
                                if (!allCanSpawn[neighborIdx]) {
                                    // Neighbor chunk cannot spawn entities: vanilla
                                    // isRightDistanceToPlayerAndSpawnPoint returns false (not even a seed).
                                    continue;
                                }
                                targetChunk = allChunks[neighborIdx];
                                neighborHasStructures = allChunkHasStructures[neighborIdx];
                                knownSpawnable = true;
                            }
                        }

                        boolean isSeedAttempt = false;
                        if (!hasSeed) {
                            hasSeed = true;
                            seedX = x;
                            seedZ = z;
                            seedKnownSpawnable = knownSpawnable;
                            seedDistSqr = distSqr;
                            isSeedAttempt = true;
                        }

                        if (hasDespawnBound && distSqr > maxDespawnSqr) {
                            if (knownSpawnable || seedKnownSpawnable) {
                                continue;
                            }
                            double remMargin = Math.max(0, maxPackSize - 1 - attempt)
                                    * SpawnPreFilter.MAX_STEP_HORIZ_EUCLIDEAN;
                            if (SpawnPreFilter.min3dDistSqrToPointWithMargin(
                                    playerCoords, playerCoordLen, px, py, pz, remMargin)
                                    > maxDespawnSqr) {
                                continue;
                            }
                        }

                        if (targetChunk != null) {
                            if (SpawnPreFilter.ENABLED) {
                                if (inChunk) {
                                    int effMask = SpawnPreFilter.isInteriorBlock(x, z, chunkMinX, chunkMinZ)
                                            ? interiorMask
                                            : edgeMask;
                                    if (!SpawnPreFilter.passesInChunkGeometry(
                                            effMask,
                                            chunk,
                                            curSection,
                                            belowSection,
                                            aboveSection,
                                            x,
                                            startY,
                                            z,
                                            scratchPos)) {
                                        continue;
                                    }
                                } else {
                                    int neighborMask = SpawnPreFilter.effectiveChunkPlacementMask(
                                            true, neighborHasStructures, dimPlacementMask);
                                    LevelChunkSection[] nSecs = targetChunk.getSections();
                                    LevelChunkSection nCur =
                                            (curSecIdx >= 0 && curSecIdx < nSecs.length) ? nSecs[curSecIdx] : null;
                                    LevelChunkSection nBelow =
                                            (belowSecIdx >= 0 && belowSecIdx < nSecs.length) ? nSecs[belowSecIdx] : null;
                                    LevelChunkSection nAbove =
                                            (aboveSecIdx >= 0 && aboveSecIdx < nSecs.length) ? nSecs[aboveSecIdx] : null;
                                    if (!SpawnPreFilter.passesInChunkGeometry(
                                            neighborMask,
                                            targetChunk,
                                            nCur,
                                            nBelow,
                                            nAbove,
                                            x,
                                            startY,
                                            z,
                                            scratchPos)) {
                                        continue;
                                    }
                                }
                            } else if (x != startX || z != startZ) {
                                scratchPos.set(x, startY, z);
                                BlockState posState = chunk.getBlockState(scratchPos);
                                if (posState.isRedstoneConductor(chunk, scratchPos)
                                        && posState.isCollisionShapeFullBlock(chunk, scratchPos)) {
                                    continue;
                                }
                            }
                        }

                        if (isSeedAttempt) {
                            seedEmitted = true;
                        }
                        slot.addCandidate(x, z, SpawnProposal.packMeta(attempt, knownSpawnable), distSqr);
                    }

                    if (!hasSeed) {
                        continue;
                    }

                    int walkedAttempts = initialAttempts;
                    // Only run the speculative extension walk off-thread when ZERO initial attempts
                    // survived pre-filtering. This drops dead groups completely (0 proposals, 0
                    // commits) while avoiding speculative over-emission on already-viable groups.
                    if (SpawnPreFilter.ENABLED && slot.candCount == groupCandStart && maxPackSize > initialAttempts) {
                        int specLimit = Math.min(SpawnPreFilter.MAX_SPECULATIVE_ATTEMPTS, maxPackSize);
                        walkedAttempts = specLimit;
                        for (int attempt = initialAttempts; attempt < specLimit; attempt++) {
                            x += rng.nextInt(PACK_SPREAD) - rng.nextInt(PACK_SPREAD);
                            z += rng.nextInt(PACK_SPREAD) - rng.nextInt(PACK_SPREAD);

                            double px = x + 0.5;
                            double py = startY;
                            double pz = z + 0.5;

                            double distSqr = ParallelSpawnPipeline.nearestPlayerDistSqr(
                                    playerCoords, playerCoordLen, px, py, pz);
                            if (distSqr <= ParallelSpawnPipeline.MIN_PLAYER_DIST_SQR
                                    || Double.isInfinite(distSqr)) {
                                continue;
                            }
                            if (hasRespawnInDim
                                    && ParallelSpawnPipeline.isWithinRespawnExclusion(
                                            respawnX, respawnY, respawnZ, px, py, pz)) {
                                continue;
                            }
                            if (hasDespawnBound && distSqr > maxDespawnSqr) {
                                continue;
                            }

                            int candChunkX = x >> 4;
                            int candChunkZ = z >> 4;
                            boolean inChunk = candChunkX == chunkX && candChunkZ == chunkZ;
                            LevelChunk targetChunk = inChunk ? chunk : null;
                            boolean knownSpawnable = inChunk;
                            boolean neighborHasStructures = false;

                            if (!inChunk) {
                                int neighborIdx = chunkIndexMap.find(ChunkPos.pack(candChunkX, candChunkZ));
                                if (neighborIdx >= 0) {
                                    if (!allCanSpawn[neighborIdx]) {
                                        continue;
                                    }
                                    targetChunk = allChunks[neighborIdx];
                                    neighborHasStructures = allChunkHasStructures[neighborIdx];
                                    knownSpawnable = true;
                                }
                            }

                            if (targetChunk != null) {
                                if (inChunk) {
                                    int effMask = SpawnPreFilter.isInteriorBlock(x, z, chunkMinX, chunkMinZ)
                                            ? interiorMask
                                            : edgeMask;
                                    if (!SpawnPreFilter.passesInChunkGeometry(
                                            effMask,
                                            chunk,
                                            curSection,
                                            belowSection,
                                            aboveSection,
                                            x,
                                            startY,
                                            z,
                                            scratchPos)) {
                                        continue;
                                    }
                                } else {
                                    int neighborMask = SpawnPreFilter.effectiveChunkPlacementMask(
                                            true, neighborHasStructures, dimPlacementMask);
                                    LevelChunkSection[] nSecs = targetChunk.getSections();
                                    LevelChunkSection nCur =
                                            (curSecIdx >= 0 && curSecIdx < nSecs.length) ? nSecs[curSecIdx] : null;
                                    LevelChunkSection nBelow =
                                            (belowSecIdx >= 0 && belowSecIdx < nSecs.length) ? nSecs[belowSecIdx] : null;
                                    LevelChunkSection nAbove =
                                            (aboveSecIdx >= 0 && aboveSecIdx < nSecs.length) ? nSecs[aboveSecIdx] : null;
                                    if (!SpawnPreFilter.passesInChunkGeometry(
                                            neighborMask,
                                            targetChunk,
                                            nCur,
                                            nBelow,
                                            nAbove,
                                            x,
                                            startY,
                                            z,
                                            scratchPos)) {
                                        continue;
                                    }
                                }
                            }

                            slot.addCandidate(x, z, SpawnProposal.packMeta(attempt, knownSpawnable), distSqr);
                        }
                    }

                    int groupCandCount = slot.candCount - groupCandStart;
                    if (groupCandCount > 0 || walkedAttempts < maxPackSize) {
                        boolean hasDroppedSeed = !seedEmitted;
                        slot.addGroup(
                                initialAttempts,
                                walkedAttempts,
                                rng.getState(),
                                x,
                                z,
                                groupCandStart,
                                groupCandCount,
                                hasDroppedSeed,
                                seedX,
                                seedZ,
                                seedKnownSpawnable,
                                seedDistSqr);
                    }
                }

                int catGroupCount = slot.groupCount - catGroupStart;
                if (catGroupCount == 0) {
                    pairsPruned++;
                } else {
                    slot.addCategory(ci, startY, catGroupStart, catGroupCount);
                }
            }

            slot.pairsEvaluated = pairsEvaluated;
            slot.pairsPruned = pairsPruned;
        } catch (Throwable error) {
            slot.error = error;
        }
    }

    static boolean shouldSkipCapRecheck(boolean capSnapshotExact, long committedCount, long fallbackCount) {
        return capSnapshotExact && committedCount == 0L && fallbackCount == 0L;
    }

    /**
     * Strictly serial Server-thread commit for a single chunk in exact shuffled chunk order.
     */
    private static void commitChunkSlot(
            ServerLevel level,
            BatchSnapshot snapshot,
            LevelChunk chunk,
            int index,
            ChunkSlot slot,
            List<MobCategory> filteredCategories,
            NaturalSpawner.SpawnState spawnState,
            StructureManager structureManager,
            ChunkGenerator generator,
            ProfilerFiller profiler,
            BlockPos.MutableBlockPos mutablePos,
            SplitMix64 rng,
            long[] batchStats) {
        // Vanilla ServerChunkCache.tickSpawningChunk side effects in exact shuffled chunk order.
        chunk.incrementInhabitedTime();
        if (snapshot.inEntityTicking[index]) {
            level.tickThunder(chunk);
        }

        if (!snapshot.canSpawn[index]) {
            return;
        }

        Throwable error = slot.error;
        if (error != null) {
            batchStats[4]++;
            LOGGER.debug(
                    "[ParallelSpawn] Chunk {} fell back to vanilla serial spawn: {}",
                    chunk.getPos(),
                    error.toString());
            NaturalSpawner.spawnForChunk(level, chunk, spawnState, filteredCategories);
            return;
        }

        batchStats[0] += slot.pairsEvaluated;
        batchStats[1] += slot.pairsPruned;
        batchStats[2] += slot.candCount;

        int slotCatCount = slot.catCount;
        if (slotCatCount == 0) {
            return;
        }

        if (batchStats[5] == 0L) {
            profiler.push("spawner");
            batchStats[5] = 1L;
        }
        ChunkPos chunkPos = chunk.getPos();
        MobCategory[] snapshotCategories = snapshot.categories;
        boolean skipCapRecheck = shouldSkipCapRecheck(snapshot.capSnapshotExact, batchStats[3], batchStats[4]);
        for (int s = 0; s < slotCatCount; s++) {
            MobCategory category = snapshotCategories[slot.catIndex[s]];
            try {
                if (!skipCapRecheck
                        && !SpawnStateBridge.canSpawnForCategoryLocal(spawnState, category, chunkPos)) {
                    continue;
                }
                int committed = commitCategorySlot(
                        level,
                        chunk,
                        category,
                        slot,
                        slot.catStartY[s],
                        slot.catGroupOffset[s],
                        slot.catGroupCount[s],
                        spawnState,
                        structureManager,
                        generator,
                        snapshot,
                        mutablePos,
                        rng);
                if (committed > 0) {
                    batchStats[3] += committed;
                    skipCapRecheck = false;
                }
            } catch (Throwable t) {
                batchStats[4]++;
                LOGGER.debug(
                        "[ParallelSpawn] Commit error in chunk {} category {}, falling back to vanilla: {}",
                        chunkPos,
                        category,
                        t.toString());
                NaturalSpawner.spawnForChunk(level, chunk, spawnState, List.of(category));
                skipCapRecheck = false;
            }
        }
    }

    private static int commitCategorySlot(
            ServerLevel level,
            LevelChunk chunk,
            MobCategory category,
            ChunkSlot slot,
            int y,
            int groupOffset,
            int groupCount,
            NaturalSpawner.SpawnState spawnState,
            StructureManager structureManager,
            ChunkGenerator generator,
            BatchSnapshot snapshot,
            BlockPos.MutableBlockPos mutablePos,
            SplitMix64 rng)
            throws Throwable {
        int totalSpawned = 0;
        int groupEnd = groupOffset + groupCount;
        int[] xs = slot.candXs;
        int[] zs = slot.candZs;
        int[] meta = slot.candMeta;
        double[] distSqrs = slot.candDistSqrs;

        for (int gi = groupOffset; gi < groupEnd; gi++) {
            MobSpawnSettings.SpawnerData spawnerData = null;
            SpawnGroupData groupData = null;
            int groupSpawned = 0;
            int initialAttempts = slot.groupInitialAttempts[gi];
            int walkedAttempts = slot.groupWalkedAttempts[gi];
            int targetAttempts = initialAttempts;
            rng.setSeed(slot.groupPostWalkRng[gi]);

            int candOffset = slot.groupCandOffset[gi];
            int candEnd = candOffset + slot.groupCandCount[gi];
            int candIndex = candOffset;
            int extraStep = walkedAttempts;
            int lastX = slot.groupLastX[gi];
            int lastZ = slot.groupLastZ[gi];

            // If the first distance-valid attempt failed off-thread geometry/despawn pre-filtering
            // while later steps survived, sample spawnerData and targetAttempts at that exact seed
            // position first so pack size and cutoff match vanilla NaturalSpawner 1:1.
            if (slot.groupHasDroppedSeed(gi)) {
                mutablePos.set(slot.groupSeedX[gi], y, slot.groupSeedZ[gi]);
                boolean seedValid = slot.groupSeedInChunk(gi)
                        || SpawnStateBridge.isRightDistanceToPlayerAndSpawnPoint(
                                level, chunk, mutablePos, slot.groupSeedDistSqr[gi]);
                if (seedValid) {
                    if (category == MobCategory.WATER_AMBIENT
                            && level.getBiome(mutablePos).is(net.minecraft.tags.BiomeTags.REDUCED_WATER_AMBIENT_SPAWNS)
                            && rng.nextFloat() < 0.98f) {
                        continue;
                    }
                    WeightedList<MobSpawnSettings.SpawnerData> mobs =
                            SpawnStateBridge.mobsAt(level, structureManager, generator, category, mutablePos);
                    Optional<MobSpawnSettings.SpawnerData> picked =
                            mobs.isEmpty() ? Optional.empty() : mobs.getRandom(rng);
                    if (picked.isEmpty()) {
                        continue;
                    }
                    spawnerData = picked.get();
                    targetAttempts = spawnerData.count().sample(rng);
                }
            }

            // Iterate proposed candidates (respecting sampled targetAttempts), then extend
            // deterministic walk only if targetAttempts > walkedAttempts.
            while (true) {
                int x;
                int z;
                double distSqr;
                boolean needFullDistanceCheck;

                if (candIndex < candEnd) {
                    int m = meta[candIndex];
                    int attemptIdx = SpawnProposal.unpackAttemptIndex(m);
                    if (spawnerData == null && attemptIdx >= initialAttempts) {
                        break;
                    }
                    if (spawnerData != null && attemptIdx >= targetAttempts) {
                        break;
                    }
                    x = xs[candIndex];
                    z = zs[candIndex];
                    distSqr = distSqrs[candIndex];
                    needFullDistanceCheck = !SpawnProposal.unpackInChunk(m);
                    candIndex++;
                } else if (spawnerData != null && extraStep < targetAttempts) {
                    lastX += rng.nextInt(PACK_SPREAD) - rng.nextInt(PACK_SPREAD);
                    lastZ += rng.nextInt(PACK_SPREAD) - rng.nextInt(PACK_SPREAD);
                    x = lastX;
                    z = lastZ;
                    extraStep++;
                    distSqr = ParallelSpawnPipeline.nearestPlayerDistSqr(
                            snapshot.playerCoords, snapshot.playerCoordLen, x + 0.5, y, z + 0.5);
                    if (distSqr <= ParallelSpawnPipeline.MIN_PLAYER_DIST_SQR
                            || Double.isInfinite(distSqr)) {
                        continue;
                    }
                    needFullDistanceCheck = true;
                } else {
                    break;
                }

                mutablePos.set(x, y, z);
                if (needFullDistanceCheck
                        && !SpawnStateBridge.isRightDistanceToPlayerAndSpawnPoint(
                                level, chunk, mutablePos, distSqr)) {
                    continue;
                }

                if (spawnerData == null) {
                    if (category == MobCategory.WATER_AMBIENT
                            && level.getBiome(mutablePos).is(net.minecraft.tags.BiomeTags.REDUCED_WATER_AMBIENT_SPAWNS)
                            && rng.nextFloat() < 0.98f) {
                        break;
                    }
                    WeightedList<MobSpawnSettings.SpawnerData> mobs =
                            SpawnStateBridge.mobsAt(level, structureManager, generator, category, mutablePos);
                    Optional<MobSpawnSettings.SpawnerData> picked =
                            mobs.isEmpty() ? Optional.empty() : mobs.getRandom(rng);
                    if (picked.isEmpty()) {
                        break;
                    }
                    spawnerData = picked.get();
                    targetAttempts = spawnerData.count().sample(rng);
                }

                // Cheap side-effect-free type/distance/placement guard before invoking vanilla
                // isValidSpawnPostitionForType (which re-runs mobsAt / EventHooks.getPotentialSpawns).
                EntityType<?> spawnType = spawnerData.type();
                if (spawnType.getCategory() == MobCategory.MISC
                        || !spawnType.canSummon()
                        || (!spawnType.canSpawnFarFromPlayer()
                                && distSqr > (double) (spawnType.getCategory().getDespawnDistance()
                                        * spawnType.getCategory().getDespawnDistance()))
                        || !SpawnPlacements.isSpawnPositionOk(spawnType, level, mutablePos)) {
                    continue;
                }

                if (!SpawnStateBridge.isValidSpawnPositionForType(
                        level, category, structureManager, generator, spawnerData, mutablePos, distSqr)) {
                    continue;
                }

                if (!SpawnStateBridge.canSpawn(spawnState, spawnerData.type(), level, mutablePos, chunk)) {
                    continue;
                }

                Mob mob = SpawnStateBridge.getMobForSpawn(level, spawnerData.type());
                if (mob == null) {
                    return totalSpawned;
                }

                mob.snapTo(x + 0.5, y, z + 0.5, rng.nextFloat() * 360.0F, 0.0F);
                if (!SpawnStateBridge.isValidPositionForMob(level, mob, distSqr)) {
                    continue;
                }

                groupData = mob.finalizeSpawn(
                        level,
                        level.getCurrentDifficultyAt(mob.blockPosition()),
                        EntitySpawnReason.NATURAL,
                        groupData);
                totalSpawned++;
                groupSpawned++;
                // Modded mobs (e.g. Abnormals Thrasher/Pike/Flare/GrizzlyBear/Slabfish/Chimpanzee) may spawn a
                // replacement inside finalizeSpawn() and call discard() on themselves; skip re-adding removed mobs.
                if (!mob.isRemoved()) {
                    level.addFreshEntityWithPassengers(mob);
                    SpawnStateBridge.afterSpawn(spawnState, mob, chunk);
                }

                if (totalSpawned >= EventHooks.getMaxSpawnClusterSize(mob)) {
                    return totalSpawned;
                }
                if (mob.isMaxGroupSizeReached(groupSpawned)) {
                    break;
                }
            }
        }

        return totalSpawned;
    }

    private record BatchSnapshot(
            LevelChunk[] chunks,
            boolean[] inEntityTicking,
            boolean[] canSpawn,
            boolean[] chunkHasStructures,
            int[] allowedCategoryMasks,
            SpawnPreFilter.ChunkIndexMap chunkIndexMap,
            boolean capSnapshotExact,
            int activeChunkCount,
            MobCategory[] categories,
            SpawnPreFilter.CategoryProfile[] categoryProfiles,
            SpawnPreFilter.DimensionProfile dimensionProfile,
            int catCount,
            double[] playerCoords,
            int playerCoordLen,
            boolean hasRespawnInDim,
            double respawnX,
            double respawnY,
            double respawnZ,
            int minY,
            long gameTime) {}

    private static final class ChunkSlot {
        private static final int[] EMPTY_INT = new int[0];
        private static final long[] EMPTY_LONG = new long[0];
        private static final double[] EMPTY_DOUBLE = new double[0];
        private static final int SEED_FLAG_DROPPED = 1;
        private static final int SEED_FLAG_IN_CHUNK = 1 << 1;

        int pairsEvaluated;
        int pairsPruned;
        Throwable error;

        int catCount;
        int[] catIndex = EMPTY_INT;
        int[] catStartY = EMPTY_INT;
        int[] catGroupOffset = EMPTY_INT;
        int[] catGroupCount = EMPTY_INT;

        int groupCount;
        int[] groupInitialAttempts = EMPTY_INT;
        int[] groupWalkedAttempts = EMPTY_INT;
        long[] groupPostWalkRng = EMPTY_LONG;
        int[] groupLastX = EMPTY_INT;
        int[] groupLastZ = EMPTY_INT;
        int[] groupCandOffset = EMPTY_INT;
        int[] groupCandCount = EMPTY_INT;
        int[] groupSeedFlags = EMPTY_INT;
        int[] groupSeedX = EMPTY_INT;
        int[] groupSeedZ = EMPTY_INT;
        double[] groupSeedDistSqr = EMPTY_DOUBLE;

        int candCount;
        int[] candXs = EMPTY_INT;
        int[] candZs = EMPTY_INT;
        int[] candMeta = EMPTY_INT;
        double[] candDistSqrs = EMPTY_DOUBLE;

        void reset() {
            this.pairsEvaluated = 0;
            this.pairsPruned = 0;
            this.error = null;
            this.catCount = 0;
            this.groupCount = 0;
            this.candCount = 0;
        }

        boolean groupHasDroppedSeed(int gi) {
            return (this.groupSeedFlags[gi] & SEED_FLAG_DROPPED) != 0;
        }

        boolean groupSeedInChunk(int gi) {
            return (this.groupSeedFlags[gi] & SEED_FLAG_IN_CHUNK) != 0;
        }

        void addCategory(int categoryIdx, int startY, int groupOffset, int groupLen) {
            int i = this.catCount;
            if (i >= this.catIndex.length) {
                int next = Math.max(4, this.catIndex.length * 2);
                this.catIndex = java.util.Arrays.copyOf(this.catIndex, next);
                this.catStartY = java.util.Arrays.copyOf(this.catStartY, next);
                this.catGroupOffset = java.util.Arrays.copyOf(this.catGroupOffset, next);
                this.catGroupCount = java.util.Arrays.copyOf(this.catGroupCount, next);
            }
            this.catIndex[i] = categoryIdx;
            this.catStartY[i] = startY;
            this.catGroupOffset[i] = groupOffset;
            this.catGroupCount[i] = groupLen;
            this.catCount = i + 1;
        }

        void addGroup(
                int initialAttempts,
                int walkedAttempts,
                long postWalkRng,
                int lastX,
                int lastZ,
                int candOffset,
                int candLen,
                boolean hasDroppedSeed,
                int seedX,
                int seedZ,
                boolean seedInChunk,
                double seedDistSqr) {
            int i = this.groupCount;
            if (i >= this.groupInitialAttempts.length) {
                int next = Math.max(6, this.groupInitialAttempts.length * 2);
                this.groupInitialAttempts = java.util.Arrays.copyOf(this.groupInitialAttempts, next);
                this.groupWalkedAttempts = java.util.Arrays.copyOf(this.groupWalkedAttempts, next);
                this.groupPostWalkRng = java.util.Arrays.copyOf(this.groupPostWalkRng, next);
                this.groupLastX = java.util.Arrays.copyOf(this.groupLastX, next);
                this.groupLastZ = java.util.Arrays.copyOf(this.groupLastZ, next);
                this.groupCandOffset = java.util.Arrays.copyOf(this.groupCandOffset, next);
                this.groupCandCount = java.util.Arrays.copyOf(this.groupCandCount, next);
                this.groupSeedFlags = java.util.Arrays.copyOf(this.groupSeedFlags, next);
                this.groupSeedX = java.util.Arrays.copyOf(this.groupSeedX, next);
                this.groupSeedZ = java.util.Arrays.copyOf(this.groupSeedZ, next);
                this.groupSeedDistSqr = java.util.Arrays.copyOf(this.groupSeedDistSqr, next);
            }
            this.groupInitialAttempts[i] = initialAttempts;
            this.groupWalkedAttempts[i] = walkedAttempts;
            this.groupPostWalkRng[i] = postWalkRng;
            this.groupLastX[i] = lastX;
            this.groupLastZ[i] = lastZ;
            this.groupCandOffset[i] = candOffset;
            this.groupCandCount[i] = candLen;
            int flags = (hasDroppedSeed ? SEED_FLAG_DROPPED : 0)
                    | (seedInChunk ? SEED_FLAG_IN_CHUNK : 0);
            this.groupSeedFlags[i] = flags;
            this.groupSeedX[i] = seedX;
            this.groupSeedZ[i] = seedZ;
            this.groupSeedDistSqr[i] = seedDistSqr;
            this.groupCount = i + 1;
        }

        void addCandidate(int x, int z, int meta, double distSqr) {
            int i = this.candCount;
            if (i >= this.candXs.length) {
                int next = Math.max(12, this.candXs.length * 2);
                this.candXs = java.util.Arrays.copyOf(this.candXs, next);
                this.candZs = java.util.Arrays.copyOf(this.candZs, next);
                this.candMeta = java.util.Arrays.copyOf(this.candMeta, next);
                this.candDistSqrs = java.util.Arrays.copyOf(this.candDistSqrs, next);
            }
            this.candXs[i] = x;
            this.candZs[i] = z;
            this.candMeta[i] = meta;
            this.candDistSqrs[i] = distSqr;
            this.candCount = i + 1;
        }
    }

    private static void runVanillaTickSpawningChunk(
            ServerLevel level,
            DistanceManager distanceManager,
            LevelChunk chunk,
            List<MobCategory> categories,
            NaturalSpawner.SpawnState spawnState) {
        ChunkPos pos = chunk.getPos();
        chunk.incrementInhabitedTime();
        if (distanceManager.inEntityTickingRange(pos.pack())) {
            level.tickThunder(chunk);
        }
        if (!categories.isEmpty() && level.canSpawnEntitiesInChunk(pos)) {
            NaturalSpawner.spawnForChunk(level, chunk, spawnState, categories);
        }
    }

    private static void maybeLogPeriodicSummary(long gameTime, ParallelSpawnMetrics metrics) {
        long interval = ParallelSpawnConfig.LOG_INTERVAL_TICKS;
        if (interval <= 0L) {
            return;
        }
        long last = lastLogGameTime;
        if (last == Long.MIN_VALUE || gameTime < last) {
            lastLogGameTime = gameTime;
            return;
        }
        if (gameTime - last >= interval) {
            lastLogGameTime = gameTime;
            LOGGER.info("[ParallelSpawn] {}", metrics.snapshot().formatSummary());
        }
    }

    private static final class WorkerScratch {
        final BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        final SplitMix64 rng = new SplitMix64(0L);
        final SpawnPreFilter.BiomeMaskAccumulator biomeMaskAcc = new SpawnPreFilter.BiomeMaskAccumulator();
    }

    private static final class SnapshotScratch {
        final BlockPos.MutableBlockPos commitPos = new BlockPos.MutableBlockPos();
        final SplitMix64 commitRng = new SplitMix64(0L);
        final long[] batchStats = new long[6];
        final SpawnPreFilter.ChunkIndexMap chunkIndexMap = new SpawnPreFilter.ChunkIndexMap();
        LevelChunk[] chunks = new LevelChunk[0];
        ChunkSlot[] slots = new ChunkSlot[0];
        boolean[] inEntityTicking = new boolean[0];
        boolean[] canSpawn = new boolean[0];
        boolean[] chunkHasStructures = new boolean[0];
        int[] allowedCategoryMasks = new int[0];
        MobCategory[] categories = new MobCategory[0];
        SpawnPreFilter.CategoryProfile[] categoryProfiles = new SpawnPreFilter.CategoryProfile[0];
        double[] playerCoords = new double[0];

        void ensureCapacity(int size) {
            if (chunks.length < size) {
                int next = Math.max(size, chunks.length * 2);
                int prevLen = slots.length;
                chunks = new LevelChunk[next];
                slots = java.util.Arrays.copyOf(slots, next);
                for (int i = prevLen; i < next; i++) {
                    slots[i] = new ChunkSlot();
                }
                inEntityTicking = new boolean[next];
                canSpawn = new boolean[next];
                chunkHasStructures = new boolean[next];
                allowedCategoryMasks = new int[next];
            }
        }

        MobCategory[] ensureCategories(int size) {
            if (categories.length < size) {
                categories = new MobCategory[size];
            }
            return categories;
        }

        SpawnPreFilter.CategoryProfile[] ensureCategoryProfiles(int size) {
            if (categoryProfiles.length < size) {
                categoryProfiles = new SpawnPreFilter.CategoryProfile[size];
            }
            return categoryProfiles;
        }

        double[] ensurePlayerCoords(int size) {
            if (playerCoords.length < size) {
                playerCoords = new double[Math.max(size, playerCoords.length * 2)];
            }
            return playerCoords;
        }

        void releaseChunkRefs(int usedCount) {
            if (chunks.length > MAX_RETAINED_BATCH) {
                chunks = new LevelChunk[0];
                slots = new ChunkSlot[0];
                inEntityTicking = new boolean[0];
                canSpawn = new boolean[0];
                chunkHasStructures = new boolean[0];
                allowedCategoryMasks = new int[0];
                chunkIndexMap.trimIfOversized(MAX_RETAINED_BATCH * 4);
                return;
            }
            int limit = Math.min(usedCount, chunks.length);
            java.util.Arrays.fill(chunks, 0, limit, null);
            for (int i = 0; i < limit; i++) {
                slots[i].error = null;
            }
        }
    }
}
