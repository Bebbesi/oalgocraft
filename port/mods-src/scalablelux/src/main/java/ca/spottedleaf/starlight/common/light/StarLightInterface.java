package ca.spottedleaf.starlight.common.light;

import ca.spottedleaf.starlight.common.chunk.ExtendedChunk;
import ca.spottedleaf.starlight.common.config.Config;
import ca.spottedleaf.starlight.common.thread.GlobalExecutors;
import ca.spottedleaf.starlight.common.thread.SchedulingUtil;
import ca.spottedleaf.starlight.common.util.CoordinateUtils;
import ca.spottedleaf.starlight.common.util.WorldUtil;
import ca.spottedleaf.starlight.common.world.ExtendedWorld;
import it.unimi.dsi.fastutil.longs.Long2ObjectLinkedOpenHashMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongCollection;
import it.unimi.dsi.fastutil.longs.LongLinkedOpenHashSet;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import it.unimi.dsi.fastutil.shorts.ShortCollection;
import it.unimi.dsi.fastutil.shorts.ShortOpenHashSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.TicketType;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.chunk.LightChunkGetter;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.level.lighting.LayerLightEventListener;
import net.minecraft.world.level.lighting.LevelLightEngine;

import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.locks.StampedLock;
import java.util.function.Consumer;
import java.util.function.Function;
import java.util.function.IntConsumer;

public final class StarLightInterface {
    private static final Logger LOGGER = LogManager.getLogger("ScalableLux");

    public static final TicketType CHUNK_WORK_TICKET = new TicketType(0L, TicketType.FLAG_LOADING);

    /**
     * Can be {@code null}, indicating the light is all empty.
     */
    protected final Level world;
    protected final LightChunkGetter lightAccess;

    protected final ArrayDeque<SkyStarLightEngine> cachedSkyPropagators;
    protected final ArrayDeque<BlockStarLightEngine> cachedBlockPropagators;
    private final int maxCachedEngines;

    protected final LightQueue lightQueue;

    protected final LayerLightEventListener skyReader;
    protected final LayerLightEventListener blockReader;
    protected final boolean isClientSide;

    protected final int minSection;
    protected final int maxSection;
    protected final int minLightSection;
    protected final int maxLightSection;

    public final LevelLightEngine lightEngine;

    private final boolean hasBlockLight;
    private final boolean hasSkyLight;

    public StarLightInterface(final LightChunkGetter lightAccess, final boolean hasSkyLight, final boolean hasBlockLight, final LevelLightEngine lightEngine) {
        this.lightAccess = lightAccess;
        this.world = lightAccess == null ? null : (Level)lightAccess.getLevel();
        this.cachedSkyPropagators = hasSkyLight && lightAccess != null ? new ArrayDeque<>() : null;
        this.cachedBlockPropagators = hasBlockLight && lightAccess != null ? new ArrayDeque<>() : null;
        this.isClientSide = !(this.world instanceof ServerLevel);
        this.maxCachedEngines = this.isClientSide ? 2 : Math.max(4, Config.PARALLELISM + 2);
        if (this.world == null) {
            this.minSection = -4;
            this.maxSection = 19;
            this.minLightSection = -5;
            this.maxLightSection = 20;
        } else {
            this.minSection = WorldUtil.getMinSection(this.world);
            this.maxSection = WorldUtil.getMaxSection(this.world);
            this.minLightSection = WorldUtil.getMinLightSection(this.world);
            this.maxLightSection = WorldUtil.getMaxLightSection(this.world);
        }
        this.lightEngine = lightEngine;
        this.hasBlockLight = hasBlockLight;
        this.hasSkyLight = hasSkyLight;
        if (this.isClientSide || !GlobalExecutors.ENABLED) {
            this.lightQueue = new SimpleLightQueue(this);
        } else {
            this.lightQueue = new ConcurrentLightQueue(this);
        }
        this.skyReader = !hasSkyLight ? LayerLightEventListener.DummyLightLayerEventListener.INSTANCE : new LayerLightEventListener() {
            @Override
            public void checkBlock(final BlockPos blockPos) {
                StarLightInterface.this.lightEngine.checkBlock(blockPos.immutable());
            }

            @Override
            public void propagateLightSources(final ChunkPos chunkPos) {
                throw new UnsupportedOperationException();
            }

            @Override
            public boolean hasLightWork() {
                // not really correct...
                return StarLightInterface.this.hasUpdates();
            }

            @Override
            public int runLightUpdates() {
                throw new UnsupportedOperationException();
            }

            @Override
            public void setLightEnabled(final ChunkPos chunkPos, final boolean bl) {
                throw new UnsupportedOperationException();
            }

            @Override
            public DataLayer getDataLayerData(final SectionPos pos) {
                final ChunkAccess chunk = StarLightInterface.this.getAnyChunkNow(pos.getX(), pos.getZ());
                if (chunk == null || (!StarLightInterface.this.isClientSide && !chunk.isLightCorrect())) {
                    return null;
                }

                final int sectionY = pos.getY();

                if (sectionY > StarLightInterface.this.maxLightSection || sectionY < StarLightInterface.this.minLightSection) {
                    return null;
                }

//                if (((ExtendedChunk)chunk).scalablelux$getSkyEmptinessMap() == null) {
//                    return null;
//                }

                final SWMRNibbleArray[] nibbles = ((ExtendedChunk)chunk).scalablelux$getSkyNibbles();
                final int idx = sectionY - StarLightInterface.this.minLightSection;
                if (nibbles == null || idx < 0 || idx >= nibbles.length || nibbles[idx] == null) {
                    return null;
                }
                return nibbles[idx].toVanillaNibble();
            }

            @Override
            public int getLightValue(final BlockPos blockPos) {
                return StarLightInterface.this.getSkyLightValue(blockPos, StarLightInterface.this.getAnyChunkNow(blockPos.getX() >> 4, blockPos.getZ() >> 4));
            }

            @Override
            public void updateSectionStatus(final SectionPos pos, final boolean notReady) {
                StarLightInterface.this.sectionChange(pos, notReady);
            }
        };
        this.blockReader = !hasBlockLight ? LayerLightEventListener.DummyLightLayerEventListener.INSTANCE : new LayerLightEventListener() {
            @Override
            public void checkBlock(final BlockPos blockPos) {
                StarLightInterface.this.lightEngine.checkBlock(blockPos.immutable());
            }

            @Override
            public void propagateLightSources(final ChunkPos chunkPos) {
                throw new UnsupportedOperationException();
            }

            @Override
            public boolean hasLightWork() {
                // not really correct...
                return StarLightInterface.this.hasUpdates();
            }

            @Override
            public int runLightUpdates() {
                throw new UnsupportedOperationException();
            }

            @Override
            public void setLightEnabled(final ChunkPos chunkPos, final boolean bl) {
                throw new UnsupportedOperationException();
            }

            @Override
            public DataLayer getDataLayerData(final SectionPos pos) {
                final ChunkAccess chunk = StarLightInterface.this.getAnyChunkNow(pos.getX(), pos.getZ());

                if (chunk == null || (!StarLightInterface.this.isClientSide && !chunk.isLightCorrect())
                        || pos.getY() < StarLightInterface.this.minLightSection || pos.getY() > StarLightInterface.this.maxLightSection) {
                    return null;
                }

                final SWMRNibbleArray[] nibbles = ((ExtendedChunk)chunk).scalablelux$getBlockNibbles();
                final int idx = pos.getY() - StarLightInterface.this.minLightSection;
                if (nibbles == null || idx < 0 || idx >= nibbles.length || nibbles[idx] == null) {
                    return null;
                }
                return nibbles[idx].toVanillaNibble();
            }

            @Override
            public int getLightValue(final BlockPos blockPos) {
                return StarLightInterface.this.getBlockLightValue(blockPos, StarLightInterface.this.getAnyChunkNow(blockPos.getX() >> 4, blockPos.getZ() >> 4));
            }

            @Override
            public void updateSectionStatus(final SectionPos pos, final boolean notReady) {
                StarLightInterface.this.sectionChange(pos, notReady);
            }
        };
    }

    public boolean hasSkyLight() {
        return this.hasSkyLight;
    }

    public boolean hasBlockLight() {
        return this.hasBlockLight;
    }

    public int getSkyLightValue(final BlockPos blockPos, final ChunkAccess chunk) {
        if (!this.hasSkyLight) {
            return 0;
        }
        final int x = blockPos.getX();
        int y = blockPos.getY();
        final int z = blockPos.getZ();

        final int minSection = this.minSection;
        final int maxSection = this.maxSection;
        final int minLightSection = this.minLightSection;
        final int maxLightSection = this.maxLightSection;

        if (chunk == null || (!this.isClientSide && !chunk.isLightCorrect()) || !chunk.getPersistedStatus().isOrAfter(ChunkStatus.LIGHT)) {
            return 15;
        }

        int sectionY = y >> 4;

        if (sectionY > maxLightSection) {
            return 15;
        }

        if (sectionY < minLightSection) {
            sectionY = minLightSection;
            y = sectionY << 4;
        }

        final SWMRNibbleArray[] nibbles = ((ExtendedChunk)chunk).scalablelux$getSkyNibbles();
        final int immediateIdx = sectionY - minLightSection;
        if (nibbles == null || immediateIdx < 0 || immediateIdx >= nibbles.length) {
            return 15;
        }
        final SWMRNibbleArray immediate = nibbles[immediateIdx];

        if (immediate != null) {
            final int immediateLevel = immediate.getVisibleNonNull(x, y, z);
            if (immediateLevel >= 0) {
                return immediateLevel;
            }
        }

        final boolean[] emptinessMap = ((ExtendedChunk)chunk).scalablelux$getSkyEmptinessMap();

        if (emptinessMap == null) {
            return 15;
        }

        // are we above this chunk's highest non-empty section?
        int lowestY = ((ExtendedChunk)chunk).scalablelux$getHighestNonEmptySkySection();
        if (lowestY == Integer.MIN_VALUE) {
            lowestY = StarLightEngine.computeHighestNonEmptySection(emptinessMap, minSection, maxSection);
            ((ExtendedChunk)chunk).scalablelux$setHighestNonEmptySkySection(lowestY);
        }

        if (sectionY > lowestY) {
            return 15;
        }

        // this nibble is going to depend solely on the skylight data above it
        // find first non-null data above (there does exist one, as we just found it above)
        for (int currY = sectionY + 1; currY <= maxLightSection; ++currY) {
            final int currIdx = currY - minLightSection;
            if (currIdx >= nibbles.length) {
                break;
            }
            final SWMRNibbleArray nibble = nibbles[currIdx];
            if (nibble != null) {
                final int level = nibble.getVisibleNonNull(x, 0, z);
                if (level >= 0) {
                    return level;
                }
            }
        }

        // should never reach here
        return 15;
    }

    public int getBlockLightValue(final BlockPos blockPos, final ChunkAccess chunk) {
        if (!this.hasBlockLight) {
            return 0;
        }
        final int y = blockPos.getY();
        final int cy = y >> 4;

        final int minLightSection = this.minLightSection;
        final int maxLightSection = this.maxLightSection;

        if (cy < minLightSection || cy > maxLightSection) {
            return 0;
        }

        if (chunk == null) {
            return 0;
        }

        final SWMRNibbleArray[] nibbles = ((ExtendedChunk)chunk).scalablelux$getBlockNibbles();
        final int idx = cy - minLightSection;
        if (nibbles == null || idx < 0 || idx >= nibbles.length) {
            return 0;
        }
        final SWMRNibbleArray nibble = nibbles[idx];
        return nibble == null ? 0 : nibble.getVisible(blockPos.getX(), y, blockPos.getZ());
    }

    public int getRawBrightness(final BlockPos pos, final int ambientDarkness) {
        final ChunkAccess chunk = this.getAnyChunkNow(pos.getX() >> 4, pos.getZ() >> 4);

        final int sky = this.getSkyLightValue(pos, chunk) - ambientDarkness;
        // Don't fetch the block light level if the skylight level is 15, since the value will never be higher.
        if (sky == 15) {
            return 15;
        }
        final int block = this.getBlockLightValue(pos, chunk);
        return Math.max(sky, block);
    }

    public LayerLightEventListener getSkyReader() {
        return this.skyReader;
    }

    public LayerLightEventListener getBlockReader() {
        return this.blockReader;
    }

    public boolean hasSectionSkyLight(SectionPos sectionPos) {
        final ChunkAccess chunk = this.getAnyChunkNow(sectionPos.x(), sectionPos.z());

        if (chunk == null || sectionPos.y() > this.maxLightSection || sectionPos.y() < this.minLightSection) {
            return false;
        }

        final SWMRNibbleArray[] nibbles = ((ExtendedChunk) chunk).scalablelux$getSkyNibbles();
        final int idx = sectionPos.y() - this.minLightSection;
        return nibbles != null && idx >= 0 && idx < nibbles.length && nibbles[idx] != null && !nibbles[idx].isNullNibbleVisible();
    }

    public boolean hasSectionBlockLight(SectionPos sectionPos) {
        final ChunkAccess chunk = this.getAnyChunkNow(sectionPos.x(), sectionPos.z());

        if (chunk == null || sectionPos.y() > this.maxLightSection || sectionPos.y() < this.minLightSection) {
            return false;
        }

        final SWMRNibbleArray[] nibbles = ((ExtendedChunk) chunk).scalablelux$getBlockNibbles();
        final int idx = sectionPos.y() - this.minLightSection;
        return nibbles != null && idx >= 0 && idx < nibbles.length && nibbles[idx] != null && !nibbles[idx].isNullNibbleVisible();
    }

    public boolean isClientSide() {
        return this.isClientSide;
    }

    public ChunkAccess getAnyChunkNow(final int chunkX, final int chunkZ) {
        if (this.world == null) {
            // empty world
            return null;
        }
        return ((ExtendedWorld)this.world).scalablelux$getAnyChunkImmediately(chunkX, chunkZ);
    }

    public boolean hasUpdates() {
        return !this.lightQueue.isEmpty();
    }

    public Level getWorld() {
        return this.world;
    }

    public LightChunkGetter getLightAccess() {
        return this.lightAccess;
    }

    protected final SkyStarLightEngine getSkyLightEngine() {
        if (this.cachedSkyPropagators == null) {
            return null;
        }
        final SkyStarLightEngine ret;
        synchronized (this.cachedSkyPropagators) {
            ret = this.cachedSkyPropagators.pollFirst();
        }

        if (ret == null) {
            return new SkyStarLightEngine(this.world);
        }
        return ret;
    }

    protected final void releaseSkyLightEngine(final SkyStarLightEngine engine) {
        if (engine == null || this.cachedSkyPropagators == null) {
            return;
        }
        synchronized (this.cachedSkyPropagators) {
            if (this.cachedSkyPropagators.size() < this.maxCachedEngines) {
                this.cachedSkyPropagators.addFirst(engine);
            }
        }
    }

    protected final BlockStarLightEngine getBlockLightEngine() {
        if (this.cachedBlockPropagators == null) {
            return null;
        }
        final BlockStarLightEngine ret;
        synchronized (this.cachedBlockPropagators) {
            ret = this.cachedBlockPropagators.pollFirst();
        }

        if (ret == null) {
            return new BlockStarLightEngine(this.world);
        }
        return ret;
    }

    protected final void releaseBlockLightEngine(final BlockStarLightEngine engine) {
        if (engine == null || this.cachedBlockPropagators == null) {
            return;
        }
        synchronized (this.cachedBlockPropagators) {
            if (this.cachedBlockPropagators.size() < this.maxCachedEngines) {
                this.cachedBlockPropagators.addFirst(engine);
            }
        }
    }

    public LightQueue.ChunkTasks blockChange(final BlockPos pos) {
        if (this.world == null || pos.getY() < WorldUtil.getMinBlockY(this.world) || pos.getY() > WorldUtil.getMaxBlockY(this.world)) { // empty world
            return null;
        }

        return this.lightQueue.queueBlockChange(pos);
    }

    public LightQueue.ChunkTasks sectionChange(final SectionPos pos, final boolean newEmptyValue) {
        if (this.world == null || pos.getY() < this.minSection || pos.getY() > this.maxSection) { // empty world or out-of-bounds padding section
            return null;
        }

        return this.lightQueue.queueSectionChange(pos, newEmptyValue);
    }

    public void forceLoadInChunk(final ChunkAccess chunk, final Boolean[] emptySections) {
        final SkyStarLightEngine skyEngine = this.getSkyLightEngine();
        final BlockStarLightEngine blockEngine = this.getBlockLightEngine();

        try {
            if (skyEngine != null) {
                skyEngine.forceHandleEmptySectionChanges(this.lightAccess, chunk, emptySections);
            }
            if (blockEngine != null) {
                blockEngine.forceHandleEmptySectionChanges(this.lightAccess, chunk, emptySections);
            }
        } finally {
            this.releaseSkyLightEngine(skyEngine);
            this.releaseBlockLightEngine(blockEngine);
        }
    }

    public void forceLoadInChunkAndCheckEdges(final ChunkAccess chunk, final Boolean[] emptySections) {
        final SkyStarLightEngine skyEngine = this.getSkyLightEngine();
        final BlockStarLightEngine blockEngine = this.getBlockLightEngine();

        try {
            if (skyEngine != null) {
                skyEngine.forceHandleEmptySectionChangesAndCheckEdges(this.lightAccess, chunk, emptySections);
            }
            if (blockEngine != null) {
                blockEngine.forceHandleEmptySectionChangesAndCheckEdges(this.lightAccess, chunk, emptySections);
            }
        } finally {
            this.releaseSkyLightEngine(skyEngine);
            this.releaseBlockLightEngine(blockEngine);
        }
    }

    public void loadInChunk(final int chunkX, final int chunkZ, final Boolean[] emptySections) {
        final SkyStarLightEngine skyEngine = this.getSkyLightEngine();
        final BlockStarLightEngine blockEngine = this.getBlockLightEngine();

        try {
            if (skyEngine != null) {
                skyEngine.handleEmptySectionChanges(this.lightAccess, chunkX, chunkZ, emptySections);
            }
            if (blockEngine != null) {
                blockEngine.handleEmptySectionChanges(this.lightAccess, chunkX, chunkZ, emptySections);
            }
        } finally {
            this.releaseSkyLightEngine(skyEngine);
            this.releaseBlockLightEngine(blockEngine);
        }
    }

    public void lightChunk(final ChunkAccess chunk, final Boolean[] emptySections) {
        final SkyStarLightEngine skyEngine = this.getSkyLightEngine();
        final BlockStarLightEngine blockEngine = this.getBlockLightEngine();

        try {
            if (skyEngine != null) {
                skyEngine.light(this.lightAccess, chunk, emptySections);
            }
            if (blockEngine != null) {
                blockEngine.light(this.lightAccess, chunk, emptySections);
            }
        } finally {
            this.releaseSkyLightEngine(skyEngine);
            this.releaseBlockLightEngine(blockEngine);
        }
    }

    public void relightChunks(final Set<ChunkPos> chunks, final Consumer<ChunkPos> chunkLightCallback,
                              final IntConsumer onComplete) {
        final SkyStarLightEngine skyEngine = this.getSkyLightEngine();
        final BlockStarLightEngine blockEngine = this.getBlockLightEngine();

        try {
            if (skyEngine != null) {
                skyEngine.relightChunks(this.lightAccess, chunks, blockEngine == null ? chunkLightCallback : null,
                        blockEngine == null ? onComplete : null);
            }
            if (blockEngine != null) {
                blockEngine.relightChunks(this.lightAccess, chunks, chunkLightCallback, onComplete);
            }
        } finally {
            this.releaseSkyLightEngine(skyEngine);
            this.releaseBlockLightEngine(blockEngine);
        }
    }

    public void checkChunkEdges(final int chunkX, final int chunkZ) {
        this.checkSkyEdges(chunkX, chunkZ);
        this.checkBlockEdges(chunkX, chunkZ);
    }

    public void checkSkyEdges(final int chunkX, final int chunkZ) {
        final SkyStarLightEngine skyEngine = this.getSkyLightEngine();

        try {
            if (skyEngine != null) {
                skyEngine.checkChunkEdges(this.lightAccess, chunkX, chunkZ);
            }
        } finally {
            this.releaseSkyLightEngine(skyEngine);
        }
    }

    public void checkBlockEdges(final int chunkX, final int chunkZ) {
        final BlockStarLightEngine blockEngine = this.getBlockLightEngine();
        try {
            if (blockEngine != null) {
                blockEngine.checkChunkEdges(this.lightAccess, chunkX, chunkZ);
            }
        } finally {
            this.releaseBlockLightEngine(blockEngine);
        }
    }

    public void checkSkyEdges(final int chunkX, final int chunkZ, final ShortCollection sections) {
        final SkyStarLightEngine skyEngine = this.getSkyLightEngine();

        try {
            if (skyEngine != null) {
                skyEngine.checkChunkEdges(this.lightAccess, chunkX, chunkZ, sections);
            }
        } finally {
            this.releaseSkyLightEngine(skyEngine);
        }
    }

    public void checkBlockEdges(final int chunkX, final int chunkZ, final ShortCollection sections) {
        final BlockStarLightEngine blockEngine = this.getBlockLightEngine();
        try {
            if (blockEngine != null) {
                blockEngine.checkChunkEdges(this.lightAccess, chunkX, chunkZ, sections);
            }
        } finally {
            this.releaseBlockLightEngine(blockEngine);
        }
    }

    public void scheduleChunkLight(final ChunkPos pos, final Runnable run) {
        this.lightQueue.queueChunkLighting(pos, run);
    }

    public void clearChunkTasks(final ChunkPos pos) {
        if (this.lightQueue instanceof SimpleLightQueue simpleLightQueue) {
            simpleLightQueue.removeChunk(pos);
        } else if (this.lightQueue instanceof ConcurrentLightQueue concurrentLightQueue) {
            concurrentLightQueue.removeChunk(pos);
        }
    }

    public void clearAllChunkTasks() {
        if (this.lightQueue instanceof SimpleLightQueue simpleLightQueue) {
            simpleLightQueue.clearAll();
        } else if (this.lightQueue instanceof ConcurrentLightQueue concurrentLightQueue) {
            concurrentLightQueue.clearAll();
        }
        if (this.cachedSkyPropagators != null) {
            synchronized (this.cachedSkyPropagators) {
                this.cachedSkyPropagators.clear();
            }
        }
        if (this.cachedBlockPropagators != null) {
            synchronized (this.cachedBlockPropagators) {
                this.cachedBlockPropagators.clear();
            }
        }
    }

    public CompletableFuture<Void> syncFuture(final int chunkX, final int chunkZ) {
        final CompletableFuture<Void> future = this.lightQueue.getChunkSyncFuture(chunkX, chunkZ);
        return future == COMPLETED_FUTURE ? COMPLETED_FUTURE : future.thenApply(Function.identity());
    }

    public void propagateChanges() {
        if (this.lightQueue.isEmpty()) {
            return;
        }

        if (this.lightQueue instanceof ConcurrentLightQueue) {
            this.schedulePropagation0();
            return;
        }

        final SimpleLightQueue queue = (SimpleLightQueue) this.lightQueue;
        LightQueue.ChunkTasks task = queue.removeFirstTask();
        if (task == null) {
            return;
        }

        final SkyStarLightEngine skyEngine = this.getSkyLightEngine();
        final BlockStarLightEngine blockEngine = this.getBlockLightEngine();

        try {
            do {
                handleUpdateInternal(task, skyEngine, blockEngine);
            } while ((task = queue.removeFirstTask()) != null);
        } finally {
            this.releaseSkyLightEngine(skyEngine);
            this.releaseBlockLightEngine(blockEngine);
        }
    }

    public boolean needsScheduling() {
        if (this.lightQueue instanceof ConcurrentLightQueue concurrentLightQueue) {
            return concurrentLightQueue.hasDirtyPositions();
        } else {
            return this.hasUpdates();
        }
    }

    private static final AtomicInteger INSTANCE_COUNTER = new AtomicInteger(0);
    private static final CompletableFuture<Void> COMPLETED_FUTURE = CompletableFuture.completedFuture(null);
    private final int instanceId = INSTANCE_COUNTER.getAndIncrement();

    private void schedulePropagation0() {
        final ConcurrentLightQueue queue = (ConcurrentLightQueue) this.lightQueue;
        while (true) {
            final long pos;
            synchronized (queue.dirtyPosLock) {
                if (queue.dirtyPos.isEmpty()) {
                    queue.hasDirty = false;
                    break;
                }
                pos = queue.dirtyPos.removeFirstLong();
                if (queue.dirtyPos.isEmpty()) {
                    queue.hasDirty = false;
                }
            }
            if (!queue.hasTask(pos)) {
                continue;
            }
            SchedulingUtil.scheduleTask(
                    this.instanceId,
                    () -> {
                        try {
                            final LightQueue.ChunkTasks tasks = queue.takeTask(pos);
                            if (tasks != null) {
                                final SkyStarLightEngine skyEngine = this.getSkyLightEngine();
                                final BlockStarLightEngine blockEngine = this.getBlockLightEngine();
                                try {
                                    handleUpdateInternal(tasks, skyEngine, blockEngine);
                                } finally {
                                    this.releaseSkyLightEngine(skyEngine);
                                    this.releaseBlockLightEngine(blockEngine);
                                }
                            }
                        } catch (Throwable t) {
                            LOGGER.error("[ScalableLux] Light propagation failed for chunk ({}, {})",
                                    CoordinateUtils.getChunkX(pos), CoordinateUtils.getChunkZ(pos), t);
                        } finally {
                            // Drain newly dirtied positions directly (immune to ThreadedLevelLightEngine.scheduled race & exceptions).
                            if (queue.hasDirtyPositions()) {
                                this.schedulePropagation0();
                            }
                        }
                    },
                    CoordinateUtils.getChunkX(pos),
                    CoordinateUtils.getChunkZ(pos),
                    2
            );
        }
    }

    private void handleUpdateInternal(LightQueue.ChunkTasks task, SkyStarLightEngine skyEngine, BlockStarLightEngine blockEngine) {
        try {
            if (task.lightTasks != null) {
                for (final Runnable run : task.lightTasks) {
                    run.run();
                }
            }

            final long coordinate = task.chunkCoordinate;
            final int chunkX = CoordinateUtils.getChunkX(coordinate);
            final int chunkZ = CoordinateUtils.getChunkZ(coordinate);

            final LongCollection positions = task.changedPositions;
            final Boolean[] sectionChanges = task.changedSectionSet;

            if (skyEngine != null && (!positions.isEmpty() || sectionChanges != null)) {
                skyEngine.blocksChangedInChunk(this.lightAccess, chunkX, chunkZ, positions, sectionChanges);
            }
            if (blockEngine != null && (!positions.isEmpty() || sectionChanges != null)) {
                blockEngine.blocksChangedInChunk(this.lightAccess, chunkX, chunkZ, positions, sectionChanges);
            }

            if (skyEngine != null && task.queuedEdgeChecksSky != null) {
                skyEngine.checkChunkEdges(this.lightAccess, chunkX, chunkZ, task.queuedEdgeChecksSky);
            }
            if (blockEngine != null && task.queuedEdgeChecksBlock != null) {
                blockEngine.checkChunkEdges(this.lightAccess, chunkX, chunkZ, task.queuedEdgeChecksBlock);
            }
        } catch (Throwable t) {
            task.onComplete.completeExceptionally(t);
            throw t;
        } finally {
            task.onComplete.complete(null);
        }
    }


    public static final class ConcurrentLightQueue implements LightQueue {

        protected final StampedLock tasksLock = new StampedLock();
        protected final Long2ObjectOpenHashMap<ChunkTasks> chunkTasks = new Long2ObjectOpenHashMap<>() {
            @Override
            protected void rehash(int newN) {
                if (n < newN) {
                    super.rehash(newN);
                }
            }
        };
        protected final StarLightInterface manager;
        private final Object dirtyPosLock = new Object();
        private final LongLinkedOpenHashSet dirtyPos = new LongLinkedOpenHashSet();
        private volatile boolean hasDirty;

        public ConcurrentLightQueue(final StarLightInterface manager) {
            this.manager = manager;
        }

        public boolean hasDirtyPositions() {
            return this.hasDirty;
        }

        public int dirtyPositionCount() {
            synchronized (this.dirtyPosLock) {
                return this.dirtyPos.size();
            }
        }

        public boolean hasTask(final long key) {
            return this.getChunkTasksOrNull(key) != null;
        }

        private void markDirty(final long key) {
            synchronized (this.dirtyPosLock) {
                this.dirtyPos.add(key);
                this.hasDirty = true;
            }
        }

        @Override
        public boolean isEmpty() {
            long stamp = this.tasksLock.tryOptimisticRead();
            if (stamp != 0L) {
                boolean empty = this.chunkTasks.isEmpty();
                if (this.tasksLock.validate(stamp)) {
                    return empty;
                }
            }
            stamp = this.tasksLock.readLock();
            try {
                return this.chunkTasks.isEmpty();
            } finally {
                this.tasksLock.unlockRead(stamp);
            }
        }

        @Override
        public LightQueue.ChunkTasks queueBlockChange(final BlockPos pos) {
            final long key = CoordinateUtils.getChunkKey(pos);
            final long packedPos = pos.asLong();
            while (true) {
                final ChunkTasks tasks = this.getOrCreateChunkTasks(key);
                synchronized (tasks) {
                    if (tasks.isExecuting) {
                        continue;
                    }
                    tasks.changedPositions.add(packedPos);
                    if (!tasks.isQueued) {
                        tasks.isQueued = true;
                        this.markDirty(key);
                    }
                    return tasks;
                }
            }
        }

        @Override
        public LightQueue.ChunkTasks queueSectionChange(final SectionPos pos, final boolean newEmptyValue) {
            final long key = CoordinateUtils.getChunkKey(pos);
            final int sectionIdx = pos.getY() - this.manager.minSection;
            final Boolean boxed = Boolean.valueOf(newEmptyValue);
            while (true) {
                final ChunkTasks tasks = this.getOrCreateChunkTasks(key);
                synchronized (tasks) {
                    if (tasks.isExecuting) {
                        continue;
                    }
                    if (tasks.changedSectionSet == null) {
                        tasks.changedSectionSet = new Boolean[this.manager.maxSection - this.manager.minSection + 1];
                    }
                    tasks.changedSectionSet[sectionIdx] = boxed;
                    if (!tasks.isQueued) {
                        tasks.isQueued = true;
                        this.markDirty(key);
                    }
                    return tasks;
                }
            }
        }

        @Override
        public LightQueue.ChunkTasks queueChunkLighting(final ChunkPos pos, final Runnable lightTask) {
            final long key = CoordinateUtils.getChunkKey(pos);
            while (true) {
                final ChunkTasks tasks = this.getOrCreateChunkTasks(key);
                synchronized (tasks) {
                    if (tasks.isExecuting) {
                        continue;
                    }
                    if (tasks.lightTasks == null) {
                        tasks.lightTasks = new ArrayList<>();
                    }
                    tasks.lightTasks.add(lightTask);
                    if (!tasks.isQueued) {
                        tasks.isQueued = true;
                        this.markDirty(key);
                    }
                    return tasks;
                }
            }
        }

        @Override
        public LightQueue.ChunkTasks queueChunkSkylightEdgeCheck(final SectionPos pos, final ShortCollection sections) {
            final long key = CoordinateUtils.getChunkKey(pos);
            while (true) {
                final ChunkTasks tasks = this.getOrCreateChunkTasks(key);
                synchronized (tasks) {
                    if (tasks.isExecuting) {
                        continue;
                    }
                    ShortOpenHashSet queuedEdges = tasks.queuedEdgeChecksSky;
                    if (queuedEdges == null) {
                        queuedEdges = tasks.queuedEdgeChecksSky = new ShortOpenHashSet();
                    }
                    queuedEdges.addAll(sections);
                    if (!tasks.isQueued) {
                        tasks.isQueued = true;
                        this.markDirty(key);
                    }
                    return tasks;
                }
            }
        }

        @Override
        public LightQueue.ChunkTasks queueChunkBlocklightEdgeCheck(final SectionPos pos, final ShortCollection sections) {
            final long key = CoordinateUtils.getChunkKey(pos);
            while (true) {
                final ChunkTasks tasks = this.getOrCreateChunkTasks(key);
                synchronized (tasks) {
                    if (tasks.isExecuting) {
                        continue;
                    }
                    ShortOpenHashSet queuedEdges = tasks.queuedEdgeChecksBlock;
                    if (queuedEdges == null) {
                        queuedEdges = tasks.queuedEdgeChecksBlock = new ShortOpenHashSet();
                    }
                    queuedEdges.addAll(sections);
                    if (!tasks.isQueued) {
                        tasks.isQueued = true;
                        this.markDirty(key);
                    }
                    return tasks;
                }
            }
        }

        @Override
        public CompletableFuture<Void> getChunkSyncFuture(final int chunkX, final int chunkZ) {
            final ChunkTasks tasks = this.getChunkTasksOrNull(CoordinateUtils.getChunkKey(chunkX, chunkZ));
            if (tasks == null) {
                return COMPLETED_FUTURE;
            } else {
                return tasks.onComplete;
            }
        }

        public void removeChunk(final ChunkPos pos) {
            final long key = CoordinateUtils.getChunkKey(pos);
            final ChunkTasks tasks = this.takeTask(key);
            // Lock DAG: dirtyPosLock -> tasksLock (tasksLock is strictly a leaf lock).
            // Only drop key from dirtyPos if no replacement ChunkTasks was concurrently inserted for the same key.
            synchronized (this.dirtyPosLock) {
                if (this.getChunkTasksOrNull(key) == null) {
                    this.dirtyPos.remove(key);
                    if (this.dirtyPos.isEmpty()) {
                        this.hasDirty = false;
                    }
                }
            }
            if (tasks != null) {
                tasks.onComplete.complete(null);
            }
        }

        public void clearAll() {
            final List<ChunkTasks> drained;
            final long stamp = this.tasksLock.writeLock();
            try {
                if (this.chunkTasks.isEmpty()) {
                    drained = List.of();
                } else {
                    drained = new ArrayList<>(this.chunkTasks.values());
                    this.chunkTasks.clear();
                }
            } finally {
                this.tasksLock.unlockWrite(stamp);
            }
            synchronized (this.dirtyPosLock) {
                this.dirtyPos.clear();
                this.dirtyPos.trim(64);
                this.hasDirty = false;
            }
            for (final ChunkTasks tasks : drained) {
                synchronized (tasks) {
                    tasks.isExecuting = true;
                }
                tasks.onComplete.complete(null);
            }
        }

        public ChunkTasks takeTask(long key) {
            ChunkTasks tasks;
            long stamp = this.tasksLock.writeLock();
            try {
                tasks = this.chunkTasks.remove(key);
            } finally {
                this.tasksLock.unlockWrite(stamp);
            }
            if (tasks == null) {
                return null;
            }
            synchronized (tasks) {
                tasks.isExecuting = true;
            }
            return tasks;
        }

        private ChunkTasks getChunkTasksOrNull(long key) {
            long stamp = this.tasksLock.tryOptimisticRead();
            if (stamp != 0L) {
                try {
                    ChunkTasks tasks = this.chunkTasks.get(key);
                    if (this.tasksLock.validate(stamp)) {
                        return tasks;
                    }
                    // fall through
                } catch (Throwable ignored) {
                    // fall through
                }
            }

            stamp = this.tasksLock.readLock();
            try {
                return this.chunkTasks.get(key);
            } finally {
                this.tasksLock.unlockRead(stamp);
            }
        }

        private ChunkTasks getOrCreateChunkTasks(long key) {
            long stamp = this.tasksLock.tryOptimisticRead();
            ChunkTasks tasks;
            boolean tryReadAgain = true;
            if (stamp != 0L) {
                try {
                    tasks = this.chunkTasks.get(key);
                    if (this.tasksLock.validate(stamp)) {
                        tryReadAgain = false;
                        if (tasks != null) {
                            return tasks;
                        }
                    }
                    // fall through
                } catch (Throwable ignored) {
                    // fall through
                }
            }
            long writeStamp;
            if (tryReadAgain) {
                stamp = this.tasksLock.readLock();
                try {
                    tasks = this.chunkTasks.get(key);
                } catch (Throwable t) {
                    LOGGER.error("[ScalableLux] Failed to read chunk light task for key {}", key, t);
                    this.tasksLock.unlockRead(stamp);
                    throw t;
                }
                if (tasks != null) {
                    this.tasksLock.unlockRead(stamp);
                    return tasks;
                }
                tasks = new ChunkTasks(key); // move creation out of write lock region
                writeStamp = this.tasksLock.tryConvertToWriteLock(stamp);
                if (writeStamp == 0L) {
                    this.tasksLock.unlockRead(stamp);
                    writeStamp = this.tasksLock.writeLock();
                }
            } else {
                tasks = new ChunkTasks(key); // move creation out of write lock region
                writeStamp = this.tasksLock.writeLock();
            }
            try {
                ChunkTasks inMap = this.chunkTasks.putIfAbsent(key, tasks);
                if (inMap != null) {
                    tasks = inMap; // return the correct thing
                }
            } finally {
                this.tasksLock.unlockWrite(writeStamp);
            }
            return tasks;
        }
    }

    public static final class SimpleLightQueue implements LightQueue {
        protected final Long2ObjectLinkedOpenHashMap<ChunkTasks> chunkTasks = new Long2ObjectLinkedOpenHashMap<>();
        protected final StarLightInterface manager;

        public SimpleLightQueue(final StarLightInterface manager) {
            this.manager = manager;
        }

        public synchronized boolean isEmpty() {
            return this.chunkTasks.isEmpty();
        }

        public synchronized LightQueue.ChunkTasks queueBlockChange(final BlockPos pos) {
            final ChunkTasks tasks = this.chunkTasks.computeIfAbsent(CoordinateUtils.getChunkKey(pos), ChunkTasks::new);
            tasks.changedPositions.add(pos.asLong());
            return tasks;
        }

        public synchronized LightQueue.ChunkTasks queueSectionChange(final SectionPos pos, final boolean newEmptyValue) {
            final ChunkTasks tasks = this.chunkTasks.computeIfAbsent(CoordinateUtils.getChunkKey(pos), ChunkTasks::new);

            if (tasks.changedSectionSet == null) {
                tasks.changedSectionSet = new Boolean[this.manager.maxSection - this.manager.minSection + 1];
            }
            tasks.changedSectionSet[pos.getY() - this.manager.minSection] = Boolean.valueOf(newEmptyValue);

            return tasks;
        }

        public synchronized LightQueue.ChunkTasks queueChunkLighting(final ChunkPos pos, final Runnable lightTask) {
            final ChunkTasks tasks = this.chunkTasks.computeIfAbsent(CoordinateUtils.getChunkKey(pos), ChunkTasks::new);
            if (tasks.lightTasks == null) {
                tasks.lightTasks = new ArrayList<>();
            }
            tasks.lightTasks.add(lightTask);

            return tasks;
        }

        public synchronized LightQueue.ChunkTasks queueChunkSkylightEdgeCheck(final SectionPos pos, final ShortCollection sections) {
            final ChunkTasks tasks = this.chunkTasks.computeIfAbsent(CoordinateUtils.getChunkKey(pos), ChunkTasks::new);

            ShortOpenHashSet queuedEdges = tasks.queuedEdgeChecksSky;
            if (queuedEdges == null) {
                queuedEdges = tasks.queuedEdgeChecksSky = new ShortOpenHashSet();
            }
            queuedEdges.addAll(sections);

            return tasks;
        }

        public synchronized LightQueue.ChunkTasks queueChunkBlocklightEdgeCheck(final SectionPos pos, final ShortCollection sections) {
            final ChunkTasks tasks = this.chunkTasks.computeIfAbsent(CoordinateUtils.getChunkKey(pos), ChunkTasks::new);

            ShortOpenHashSet queuedEdges = tasks.queuedEdgeChecksBlock;
            if (queuedEdges == null) {
                queuedEdges = tasks.queuedEdgeChecksBlock = new ShortOpenHashSet();
            }
            queuedEdges.addAll(sections);

            return tasks;
        }

        public synchronized CompletableFuture<Void> getChunkSyncFuture(final int chunkX, final int chunkZ) {
            final ChunkTasks tasks = this.chunkTasks.get(CoordinateUtils.getChunkKey(chunkX, chunkZ));
            if (tasks == null) {
                return COMPLETED_FUTURE;
            } else {
                return tasks.onComplete;
            }
        }

        public void removeChunk(final ChunkPos pos) {
            final ChunkTasks tasks;
            synchronized (this) {
                tasks = this.chunkTasks.remove(CoordinateUtils.getChunkKey(pos));
            }
            if (tasks != null) {
                tasks.onComplete.complete(null);
            }
        }

        public void clearAll() {
            final List<ChunkTasks> drained;
            synchronized (this) {
                if (this.chunkTasks.isEmpty()) {
                    return;
                }
                drained = new ArrayList<>(this.chunkTasks.values());
                this.chunkTasks.clear();
            }
            for (final ChunkTasks tasks : drained) {
                tasks.onComplete.complete(null);
            }
        }

        public synchronized ChunkTasks removeFirstTask() {
            if (this.chunkTasks.isEmpty()) {
                return null;
            }
            return this.chunkTasks.removeFirst();
        }
    }

    public static sealed interface LightQueue permits SimpleLightQueue, ConcurrentLightQueue {
        boolean isEmpty();

        ChunkTasks queueBlockChange(BlockPos pos);

        ChunkTasks queueSectionChange(SectionPos pos, boolean newEmptyValue);

        ChunkTasks queueChunkLighting(ChunkPos pos, Runnable lightTask);

        ChunkTasks queueChunkSkylightEdgeCheck(SectionPos pos, ShortCollection sections);

        ChunkTasks queueChunkBlocklightEdgeCheck(SectionPos pos, ShortCollection sections);

        CompletableFuture<Void> getChunkSyncFuture(int chunkX, int chunkZ);

        public static final class ChunkTasks {
            public final LongOpenHashSet changedPositions = new LongOpenHashSet(2);
            public Boolean[] changedSectionSet;
            public ShortOpenHashSet queuedEdgeChecksSky;
            public ShortOpenHashSet queuedEdgeChecksBlock;
            public List<Runnable> lightTasks;

            public boolean isTicketAdded = false;
            public final CompletableFuture<Void> onComplete = new CompletableFuture<>();

            public boolean isQueued = false;
            public boolean isExecuting = false;

            public final long chunkCoordinate;

            public ChunkTasks(final long chunkCoordinate) {
                this.chunkCoordinate = chunkCoordinate;
            }
        }
    }
}
