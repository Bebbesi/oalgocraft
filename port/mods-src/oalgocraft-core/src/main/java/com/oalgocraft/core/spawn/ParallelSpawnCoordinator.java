package com.oalgocraft.core.spawn;

import java.util.ArrayList;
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
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.SpawnGroupData;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.NaturalSpawner;
import net.minecraft.world.level.StructureManager;
import net.minecraft.world.level.biome.MobSpawnSettings;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.chunk.LevelChunk;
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
    private static final SpawnProposal.ChunkSpawnProposal EMPTY_NO_CANDIDATES_NOT_TICKING =
            SpawnProposal.ChunkSpawnProposal.empty(EMPTY_NOT_TICKING_INDEX, null, 0, 0);
    private static final SpawnProposal.ChunkSpawnProposal EMPTY_NO_CANDIDATES_TICKING =
            SpawnProposal.ChunkSpawnProposal.empty(EMPTY_TICKING_INDEX, null, 0, 0);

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
        SnapshotScratch scratch = SNAPSHOT_SCRATCH.get();
        BatchSnapshot snapshot = captureSnapshot(
                level, distanceManager, spawningChunks, filteredCategories, spawnState, scratch);

        StructureManager structureManager = level.structureManager();
        ChunkGenerator generator = level.getChunkSource().getGenerator();
        ParallelSpawnMetrics metrics = ParallelSpawnMetrics.global();
        ProfilerFiller profiler = Profiler.get();
        BlockPos.MutableBlockPos commitPos = scratch.commitPos;
        SplitMix64 commitRng = scratch.commitRng;

        // Phase 2 & 3: Skip worker-pool wakeups when active uncapped chunks are below threshold
        // (avoids CountDownLatch.await() overhead exceeding propose work on capped/small ticks).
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
                    LevelChunk chunk = spawningChunks.get(i);
                    try {
                        SpawnProposal.ChunkSpawnProposal proposal = proposeChunk(snapshot, i);
                        commitChunk(
                                level,
                                snapshot,
                                chunk,
                                proposal,
                                filteredCategories,
                                spawnState,
                                structureManager,
                                generator,
                                metrics,
                                profiler,
                                commitPos,
                                commitRng);
                    } catch (Throwable error) {
                        metrics.incrementFallbacks();
                        LOGGER.debug(
                                "[ParallelSpawn] Inline chunk {} fell back to vanilla serial spawn: {}",
                                chunk.getPos(),
                                error.toString());
                        runVanillaTickSpawningChunk(
                                level, distanceManager, chunk, filteredCategories, spawnState);
                    }
                }
            } else {
                ParallelSpawnPipeline.shared().executeBatch(
                        spawningChunks,
                        ParallelSpawnConfig.THRESHOLD,
                        ParallelSpawnConfig.ENABLED,
                        index -> proposeChunk(snapshot, index),
                        (chunk, proposal) -> commitChunk(
                                level,
                                snapshot,
                                chunk,
                                proposal,
                                filteredCategories,
                                spawnState,
                                structureManager,
                                generator,
                                metrics,
                                profiler,
                                commitPos,
                                commitRng),
                        (chunk, error) -> {
                            if (error != null) {
                                LOGGER.debug(
                                        "[ParallelSpawn] Chunk {} fell back to vanilla serial spawn: {}",
                                        chunk.getPos(),
                                        error.toString());
                            }
                            runVanillaTickSpawningChunk(
                                    level, distanceManager, chunk, filteredCategories, spawnState);
                        },
                        metrics);
            }
        } finally {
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
        int[] allowedCategoryMasks = scratch.allowedCategoryMasks;
        MobCategory[] categories = filteredCategories.toArray(MobCategory[]::new);
        int catCount = categories.length;
        int allMask = catCount >= 31 ? -1 : ((1 << catCount) - 1);
        boolean checkLocalCap = CAP_PREFILTER_ENABLED && catCount > 0 && catCount <= 31;

        int activeChunkCount = 0;
        for (int i = 0; i < n; i++) {
            LevelChunk chunk = spawningChunks.get(i);
            ChunkPos pos = chunk.getPos();
            chunks[i] = chunk;
            long packed = pos.pack();
            inEntityTicking[i] = distanceManager.inEntityTickingRange(packed);
            boolean chunkCanSpawn = level.canSpawnEntitiesInChunk(pos);
            canSpawn[i] = chunkCanSpawn;
            if (!chunkCanSpawn) {
                allowedCategoryMasks[i] = 0;
            } else if (!checkLocalCap) {
                allowedCategoryMasks[i] = allMask;
                if (allMask != 0) {
                    activeChunkCount++;
                }
            } else {
                // Local mob counts only increase during commit (afterSpawn), so any category
                // already capped at tick start can never spawn this tick (exact vanilla parity).
                int mask = 0;
                for (int c = 0; c < catCount; c++) {
                    try {
                        if (SpawnStateBridge.canSpawnForCategoryLocal(spawnState, categories[c], pos)) {
                            mask |= (1 << c);
                        }
                    } catch (Throwable ignored) {
                        mask |= (1 << c);
                    }
                }
                allowedCategoryMasks[i] = mask;
                if (mask != 0) {
                    activeChunkCount++;
                }
            }
        }

        return new BatchSnapshot(
                chunks,
                inEntityTicking,
                canSpawn,
                allowedCategoryMasks,
                activeChunkCount,
                categories,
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
     * Read-only parallel worker evaluation for a single chunk.
     */
    private static SpawnProposal.ChunkSpawnProposal proposeChunk(BatchSnapshot snapshot, int index) {
        if (!snapshot.canSpawn[index] || snapshot.playerCoordLen == 0) {
            return snapshot.inEntityTicking[index]
                    ? EMPTY_NO_CANDIDATES_TICKING
                    : EMPTY_NO_CANDIDATES_NOT_TICKING;
        }
        int allowedMask = snapshot.allowedCategoryMasks[index];
        if (allowedMask == 0) {
            return snapshot.inEntityTicking[index]
                    ? EMPTY_NO_CANDIDATES_TICKING
                    : EMPTY_NO_CANDIDATES_NOT_TICKING;
        }

        LevelChunk chunk = snapshot.chunks[index];
        ChunkPos chunkPos = chunk.getPos();
        long packedPos = chunkPos.pack();
        int chunkMinX = chunkPos.getMinBlockX();
        int chunkMinZ = chunkPos.getMinBlockZ();
        int minY = snapshot.minY;
        int minAllowedY = minY + 1;
        WorkerScratch workerScratch = WORKER_SCRATCH.get();
        BlockPos.MutableBlockPos scratchPos = workerScratch.pos;
        SplitMix64 rng = workerScratch.rng;
        MobCategory[] categories = snapshot.categories;
        int catCount = categories.length;
        int playerCoordLen = snapshot.playerCoordLen;
        double[] playerCoords = snapshot.playerCoords;

        List<SpawnProposal.CategoryProposal> categoryProposals = null;
        int pairsEvaluated = 0;
        int pairsPruned = 0;
        int totalCandidates = 0;

        for (int ci = 0; ci < catCount; ci++) {
            if (catCount <= 31 && (allowedMask & (1 << ci)) == 0) {
                pairsEvaluated++;
                pairsPruned++;
                continue;
            }
            MobCategory category = categories[ci];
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

            scratchPos.set(startX, startY, startZ);
            BlockState startState = chunk.getBlockState(scratchPos);
            if (startState.isRedstoneConductor(chunk, scratchPos)) {
                pairsPruned++;
                continue;
            }

            List<SpawnProposal.GroupProposal> groups = null;
            for (int g = 0; g < PACK_GROUP_COUNT; g++) {
                int x = startX;
                int z = startZ;
                int initialAttempts = Mth.ceil(rng.nextFloat() * 4.0F);
                int[] xs = null;
                int[] zs = null;
                int[] meta = null;
                double[] distSqrs = null;
                int candCount = 0;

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
                    if (snapshot.hasRespawnInDim
                            && ParallelSpawnPipeline.isWithinRespawnExclusion(
                                    snapshot.respawnX,
                                    snapshot.respawnY,
                                    snapshot.respawnZ,
                                    px,
                                    py,
                                    pz)) {
                        continue;
                    }

                    boolean inChunk = (x >> 4) == chunkPos.x() && (z >> 4) == chunkPos.z();
                    if (inChunk) {
                        scratchPos.set(x, startY, z);
                        BlockState posState = chunk.getBlockState(scratchPos);
                        if (posState.isRedstoneConductor(chunk, scratchPos)
                                && posState.isCollisionShapeFullBlock(chunk, scratchPos)) {
                            continue;
                        }
                    }

                    if (xs == null) {
                        xs = new int[initialAttempts];
                        zs = new int[initialAttempts];
                        meta = new int[initialAttempts];
                        distSqrs = new double[initialAttempts];
                    }
                    xs[candCount] = x;
                    zs[candCount] = z;
                    meta[candCount] = SpawnProposal.packMeta(attempt, inChunk);
                    distSqrs[candCount] = distSqr;
                    candCount++;
                }

                if (candCount > 0) {
                    if (groups == null) {
                        groups = new ArrayList<>(PACK_GROUP_COUNT);
                    }
                    groups.add(new SpawnProposal.GroupProposal(
                            initialAttempts, rng.getState(), x, z, candCount, xs, zs, meta, distSqrs));
                    totalCandidates += candCount;
                }
            }

            if (groups == null || groups.isEmpty()) {
                pairsPruned++;
            } else {
                if (categoryProposals == null) {
                    categoryProposals = new ArrayList<>(catCount);
                }
                categoryProposals.add(new SpawnProposal.CategoryProposal(category, startY, groups));
            }
        }

        if (categoryProposals == null || categoryProposals.isEmpty()) {
            return SpawnProposal.ChunkSpawnProposal.empty(
                    index, chunkPos, pairsEvaluated, pairsPruned);
        }
        return new SpawnProposal.ChunkSpawnProposal(
                index, chunkPos, categoryProposals, pairsEvaluated, pairsPruned, totalCandidates, false);
    }

    /**
     * Strictly serial Server-thread commit for a single chunk in exact shuffled chunk order.
     */
    private static void commitChunk(
            ServerLevel level,
            BatchSnapshot snapshot,
            LevelChunk chunk,
            SpawnProposal.ChunkSpawnProposal proposal,
            List<MobCategory> filteredCategories,
            NaturalSpawner.SpawnState spawnState,
            StructureManager structureManager,
            ChunkGenerator generator,
            ParallelSpawnMetrics metrics,
            ProfilerFiller profiler,
            BlockPos.MutableBlockPos mutablePos,
            SplitMix64 rng) {
        int index = proposal.chunkIndex();
        if (index < 0) {
            chunk.incrementInhabitedTime();
            if (index == EMPTY_TICKING_INDEX) {
                level.tickThunder(chunk);
            }
            return;
        }
        ChunkPos chunkPos = chunk.getPos();

        // Vanilla ServerChunkCache.tickSpawningChunk side effects in exact shuffled chunk order.
        chunk.incrementInhabitedTime();
        if (snapshot.inEntityTicking[index]) {
            level.tickThunder(chunk);
        }

        if (!snapshot.canSpawn[index]) {
            return;
        }

        if (proposal.fallback()) {
            metrics.incrementFallbacks();
            NaturalSpawner.spawnForChunk(level, chunk, spawnState, filteredCategories);
            return;
        }

        metrics.addCategoryPairsEvaluated(proposal.pairsEvaluated());
        metrics.addCategoryPairsPruned(proposal.pairsPruned());
        if (proposal.candidateCount() > 0) {
            metrics.addProposalsGenerated(proposal.candidateCount());
        }

        List<SpawnProposal.CategoryProposal> categories = proposal.categories();
        if (categories.isEmpty()) {
            return;
        }

        profiler.push("spawner");
        try {
            for (SpawnProposal.CategoryProposal catProp : categories) {
                MobCategory category = catProp.category();
                try {
                    if (!SpawnStateBridge.canSpawnForCategoryLocal(spawnState, category, chunkPos)) {
                        continue;
                    }
                    int committed = commitCategory(
                            level,
                            chunk,
                            catProp,
                            spawnState,
                            structureManager,
                            generator,
                            snapshot,
                            mutablePos,
                            rng);
                    if (committed > 0) {
                        metrics.addProposalsCommitted(committed);
                    }
                } catch (Throwable t) {
                    metrics.incrementFallbacks();
                    LOGGER.debug(
                            "[ParallelSpawn] Commit error in chunk {} category {}, falling back to vanilla: {}",
                            chunkPos,
                            category,
                            t.toString());
                    NaturalSpawner.spawnForChunk(level, chunk, spawnState, List.of(category));
                }
            }
        } finally {
            profiler.pop();
        }
    }

    private static int commitCategory(
            ServerLevel level,
            LevelChunk chunk,
            SpawnProposal.CategoryProposal catProp,
            NaturalSpawner.SpawnState spawnState,
            StructureManager structureManager,
            ChunkGenerator generator,
            BatchSnapshot snapshot,
            BlockPos.MutableBlockPos mutablePos,
            SplitMix64 rng)
            throws Throwable {
        MobCategory category = catProp.category();
        int totalSpawned = 0;

        for (SpawnProposal.GroupProposal group : catProp.groups()) {
            MobSpawnSettings.SpawnerData spawnerData = null;
            SpawnGroupData groupData = null;
            int groupSpawned = 0;
            int targetAttempts = group.initialAttempts();
            rng.setSeed(group.postWalkRngState());

            int candCount = group.candidateCount();
            int[] xs = group.xs();
            int[] zs = group.zs();
            int[] meta = group.meta();
            double[] distSqrs = group.nearestPlayerDistSqrs();
            int candIndex = 0;
            int extraStep = group.initialAttempts();
            int lastX = group.lastX();
            int lastZ = group.lastZ();
            int y = catProp.startY();

            // Iterate proposed candidates (respecting sampled targetAttempts), then extend
            // deterministic walk only if targetAttempts > initialAttempts.
            while (true) {
                int x;
                int z;
                double distSqr;
                boolean needFullDistanceCheck;

                if (candIndex < candCount) {
                    int m = meta[candIndex];
                    if (spawnerData != null && SpawnProposal.unpackAttemptIndex(m) >= targetAttempts) {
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
                level.addFreshEntityWithPassengers(mob);
                SpawnStateBridge.afterSpawn(spawnState, mob, chunk);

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

    private record BatchSnapshot(
            LevelChunk[] chunks,
            boolean[] inEntityTicking,
            boolean[] canSpawn,
            int[] allowedCategoryMasks,
            int activeChunkCount,
            MobCategory[] categories,
            double[] playerCoords,
            int playerCoordLen,
            boolean hasRespawnInDim,
            double respawnX,
            double respawnY,
            double respawnZ,
            int minY,
            long gameTime) {}

    private static final class WorkerScratch {
        final BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        final SplitMix64 rng = new SplitMix64(0L);
    }

    private static final class SnapshotScratch {
        final BlockPos.MutableBlockPos commitPos = new BlockPos.MutableBlockPos();
        final SplitMix64 commitRng = new SplitMix64(0L);
        LevelChunk[] chunks = new LevelChunk[0];
        boolean[] inEntityTicking = new boolean[0];
        boolean[] canSpawn = new boolean[0];
        int[] allowedCategoryMasks = new int[0];
        double[] playerCoords = new double[0];

        void ensureCapacity(int size) {
            if (chunks.length < size) {
                int next = Math.max(size, chunks.length * 2);
                chunks = new LevelChunk[next];
                inEntityTicking = new boolean[next];
                canSpawn = new boolean[next];
                allowedCategoryMasks = new int[next];
            }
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
                inEntityTicking = new boolean[0];
                canSpawn = new boolean[0];
                allowedCategoryMasks = new int[0];
                return;
            }
            java.util.Arrays.fill(chunks, 0, Math.min(usedCount, chunks.length), null);
        }
    }
}
