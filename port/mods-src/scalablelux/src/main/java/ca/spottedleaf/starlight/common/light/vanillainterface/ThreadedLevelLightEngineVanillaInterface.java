package ca.spottedleaf.starlight.common.light.vanillainterface;

import ca.spottedleaf.starlight.common.integration.v0.ChunkSystemHooks;
import ca.spottedleaf.starlight.common.light.SWMRNibbleArray;
import ca.spottedleaf.starlight.common.light.StarLightEngine;
import ca.spottedleaf.starlight.common.light.StarLightInterface;
import ca.spottedleaf.starlight.common.light.StarLightLightingProvider;
import ca.spottedleaf.starlight.common.thread.GlobalExecutors;
import ca.spottedleaf.starlight.common.util.CoordinateUtils;
import ca.spottedleaf.starlight.common.util.WorldUtil;
import it.unimi.dsi.fastutil.longs.Long2IntOpenHashMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.server.level.ChunkMap;
import net.minecraft.server.level.ChunkTaskDispatcher;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ThreadedLevelLightEngine;
import net.minecraft.util.thread.ConsecutiveExecutor;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.chunk.LightChunkGetter;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.level.lighting.LayerLightEventListener;
import net.minecraft.world.level.lighting.LayerLightSectionStorage;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.concurrent.CompletableFuture;

public class ThreadedLevelLightEngineVanillaInterface extends ThreadedLevelLightEngine implements StarLightLightingProvider {

    private static final Logger LOGGER = LoggerFactory.getLogger(ThreadedLevelLightEngineVanillaInterface.class);

    protected final StarLightInterface lightEngine;
    protected final LongOpenHashSet lightingEnabledChunks = new LongOpenHashSet(0);
    protected final Long2ObjectOpenHashMap<SWMRNibbleArray[]> blockLightMap = new Long2ObjectOpenHashMap<>(0);
    protected final Long2ObjectOpenHashMap<SWMRNibbleArray[]> skyLightMap = new Long2ObjectOpenHashMap<>(0);

    private final Long2IntOpenHashMap scalablelux$chunksBeingWorkedOn = new Long2IntOpenHashMap();
    private volatile boolean closed;

    public ThreadedLevelLightEngineVanillaInterface(
            final LightChunkGetter lightChunkGetter,
            final ChunkMap chunkMap,
            final boolean hasSkyLight,
            final ConsecutiveExecutor consecutiveExecutor,
            final ChunkTaskDispatcher taskDispatcher
    ) {
        super(lightChunkGetter, chunkMap, hasSkyLight, consecutiveExecutor, taskDispatcher);

        // avoid ClassCastException in cases where custom LightChunkGetters do not return a Level from getLevel()
        if (lightChunkGetter.getLevel() instanceof Level) {
            this.lightEngine = new StarLightInterface(lightChunkGetter, hasSkyLight, true, this);
        } else {
            this.lightEngine = new StarLightInterface(null, hasSkyLight, true, this);
        }
    }

    private void scalablelux$queueTaskForSection(final int chunkX, final int chunkY, final int chunkZ,
                                                 @Nullable final ChunkAccess preloadedCenter,
                                                 @Nullable final BlockPos blockChangePos,
                                                 @Nullable final SectionPos sectionChangePos,
                                                 final boolean sectionEmpty) {
        if (this.closed) {
            return;
        }
        if (!(this.scalablelux$getLightEngine().getWorld() instanceof ServerLevel world)) {
            return;
        }

        final ChunkAccess center = preloadedCenter != null ? preloadedCenter : this.scalablelux$getLightEngine().getAnyChunkNow(chunkX, chunkZ);
        if (center == null || !center.getPersistedStatus().isOrAfter(ChunkStatus.LIGHT)) {
            // do not accept updates in unlit chunks, unless we might be generating a chunk. thanks to the amazing
            // chunk scheduling, we could be lighting and generating a chunk at the same time
            return;
        }

        if (!ChunkSystemHooks.isNonFullTicket() && center.getPersistedStatus() != ChunkStatus.FULL) { // TODO check if getHighestGeneratedStatus() is a better idea
            // do not keep chunk loaded, we are probably in a gen thread
            // if we proceed to add a ticket the chunk will be loaded, which is not what we want (avoid cascading gen)
            if (blockChangePos != null) {
                this.lightEngine.blockChange(blockChangePos);
            } else if (sectionChangePos != null) {
                this.lightEngine.sectionChange(sectionChangePos, sectionEmpty);
            }
            return;
        }

        if (!ChunkSystemHooks.isTicketThreadSafe() && !world.getChunkSource().chunkMap.mainThreadExecutor.isSameThread()) {
            // ticket logic is not safe to run off-main, re-schedule (pass null preloadedCenter so chunk status is re-verified)
            world.getChunkSource().chunkMap.mainThreadExecutor.execute(() -> {
                this.scalablelux$queueTaskForSection(chunkX, chunkY, chunkZ, null, blockChangePos, sectionChangePos, sectionEmpty);
            });
            return;
        }

        final long key = CoordinateUtils.getChunkKey(chunkX, chunkZ);

        final StarLightInterface.LightQueue.ChunkTasks updateFuture = blockChangePos != null
                ? this.lightEngine.blockChange(blockChangePos)
                : (sectionChangePos != null ? this.lightEngine.sectionChange(sectionChangePos, sectionEmpty) : null);

        if (updateFuture == null) {
            // not scheduled
            return;
        }

        synchronized (updateFuture) {
            if (updateFuture.isTicketAdded) {
                // ticket already added
                return;
            }
            updateFuture.isTicketAdded = true;
        }

        final ChunkPos pos = new ChunkPos(chunkX, chunkZ);
        final boolean addedTicketRef;
        try {
            synchronized (this.scalablelux$chunksBeingWorkedOn) {
                if (this.closed) {
                    addedTicketRef = false;
                } else {
                    final int references = this.scalablelux$chunksBeingWorkedOn.addTo(key, 1);
                    if (references == 0) {
                        // ticket add inside synchronized to prevent removeLightTicket racing ahead of addLightTicket
                        try {
                            ChunkSystemHooks.addLightTicket(world, pos);
                        } catch (Throwable t) {
                            this.scalablelux$chunksBeingWorkedOn.remove(key);
                            throw t;
                        }
                    }
                    addedTicketRef = true;
                }
            }
        } catch (Throwable t) {
            synchronized (updateFuture) {
                updateFuture.isTicketAdded = false;
            }
            throw t;
        }

        if (!addedTicketRef) {
            synchronized (updateFuture) {
                updateFuture.isTicketAdded = false;
            }
            return;
        }

        if (ChunkSystemHooks.isTicketThreadSafe()) {
            updateFuture.onComplete.whenComplete((final Void ignore, final Throwable thr) -> {
                try {
                    this.releaseChunkTicketRef(world, key, pos);
                } catch (Throwable releaseThr) {
                    LOGGER.error("Failed to remove ticket level for post chunk task {}", pos, releaseThr);
                }
            });
        } else {
            updateFuture.onComplete.whenCompleteAsync((final Void ignore, final Throwable thr) -> {
                try {
                    this.releaseChunkTicketRef(world, key, pos);
                } catch (Throwable releaseThr) {
                    LOGGER.error("Failed to remove ticket level for post chunk task {}", pos, releaseThr);
                }
            }, world.getChunkSource().chunkMap.mainThreadExecutor);
        }
    }

    private void releaseChunkTicketRef(final ServerLevel world, final long key, final ChunkPos pos) {
        synchronized (this.scalablelux$chunksBeingWorkedOn) {
            final int newReferences = this.scalablelux$chunksBeingWorkedOn.addTo(key, -1);
            if (newReferences <= 1) {
                this.scalablelux$chunksBeingWorkedOn.remove(key);
                if (newReferences == 1) {
                    // ticket rm inside synchronized to avoid a race
                    ChunkSystemHooks.removeLightTicket(world, pos);
                }
            }
        }
    }

    @Override
    public void checkBlock(BlockPos pos) {
        if (this.closed) {
            return;
        }
        // Redirect scheduling call away from the vanilla light engine, as well as enforce
        // that chunk neighbors are loaded before the processing can occur
        final Level world = this.lightEngine.getWorld();
        if (world == null || pos.getY() < WorldUtil.getMinBlockY(world) || pos.getY() > WorldUtil.getMaxBlockY(world)) {
            return;
        }
        final int chunkX = pos.getX() >> 4;
        final int chunkZ = pos.getZ() >> 4;
        final ChunkAccess center = this.lightEngine.getAnyChunkNow(chunkX, chunkZ);
        if (center == null || !center.getPersistedStatus().isOrAfter(ChunkStatus.LIGHT)) {
            return;
        }

        final BlockPos posCopy = pos.immutable();
        this.scalablelux$queueTaskForSection(chunkX, posCopy.getY() >> 4, chunkZ, center, posCopy, null, false);
    }

    @Override
    public boolean hasLightWork() {
        return CommonLightEngineUtils.hasLightWork(this);
    }

    @Override
    public int runLightUpdates() {
        return CommonLightEngineUtils.runLightUpdates(this);
    }

    @Override
    public void updateSectionStatus(SectionPos pos, boolean sectionEmpty) {
        if (this.closed) {
            return;
        }
        // Redirect to schedule for our own logic, as well as ensure 1 radius neighbors are loaded
        // Note: Our scheduling logic will discard this call if the chunk is not lit, unloaded, or not at LIGHT stage yet.
        final Level world = this.lightEngine.getWorld();
        if (world == null || pos.getY() < WorldUtil.getMinSection(world) || pos.getY() > WorldUtil.getMaxSection(world)) {
            return;
        }
        final int chunkX = pos.getX();
        final int chunkZ = pos.getZ();
        final ChunkAccess center = this.lightEngine.getAnyChunkNow(chunkX, chunkZ);
        if (center == null || !center.getPersistedStatus().isOrAfter(ChunkStatus.LIGHT)) {
            return;
        }

        this.scalablelux$queueTaskForSection(chunkX, pos.getY(), chunkZ, center, null, pos, sectionEmpty);
    }

    @Override
    public void setLightEnabled(ChunkPos pos, boolean enable) {
        // Avoid messing with the vanilla light engine state
        // light impl does not need to do this
    }

    @Override
    public void propagateLightSources(ChunkPos pos) {
        // Avoid messing with the vanilla light engine state

        // handled by light()
    }

    @Override
    public LayerLightEventListener getLayerListener(LightLayer layer) {
        return CommonLightEngineUtils.getLayerListener(this, layer);
    }

    @Override
    public String getDebugData(LightLayer layer, SectionPos pos) {
        return CommonLightEngineUtils.getDebugData(this, layer, pos);
    }

    @Override
    public LayerLightSectionStorage.SectionType getDebugSectionType(LightLayer layer, SectionPos pos) {
        return CommonLightEngineUtils.getDebugSectionType(this, layer, pos);
    }

    @Override
    public void queueSectionData(LightLayer layer, SectionPos pos, @Nullable DataLayer data) {
        // Light data is now attached to chunks, and this means we need to hook into chunk loading logic
        // to load the data rather than rely on this call. This call also would mess with the vanilla light engine state.

        // load hooks inside ChunkSerializer
    }

    @Override
    public void retainData(ChunkPos pos, boolean retain) {
        // Avoid messing with the vanilla light engine state

        // light impl does not need to do this
    }

    @Override
    public int getRawBrightness(BlockPos pos, int skyDampen) {
        return CommonLightEngineUtils.getRawBrightness(this, pos, skyDampen);
    }

    @Override
    public boolean lightOnInColumn(long sectionZeroNode) {
        return CommonLightEngineUtils.lightOnInColumn(this, sectionZeroNode);
    }

    @Override
    public int getLightSectionCount() {
        return super.getLightSectionCount(); // use vanilla impl
    }

    @Override
    public int getMinLightSection() {
        return super.getMinLightSection(); // use vanilla impl
    }

    @Override
    public int getMaxLightSection() {
        return super.getMaxLightSection(); // use vanilla impl
    }

    @Override
    public void updateSectionStatus(BlockPos pos, boolean sectionEmpty) {
        super.updateSectionStatus(pos, sectionEmpty); // use vanilla impl
    }

    @Override
    public StarLightInterface scalablelux$getLightEngine() {
        return this.lightEngine;
    }

    @Override
    public LongOpenHashSet scalablelux$getLightingEnabledChunks() {
        return this.lightingEnabledChunks;
    }

    @Override
    public Long2ObjectOpenHashMap<SWMRNibbleArray[]> scalablelux$getBlockLightMap() {
        return this.blockLightMap;
    }

    @Override
    public Long2ObjectOpenHashMap<SWMRNibbleArray[]> scalablelux$getSkyLightMap() {
        return this.skyLightMap;
    }

    @Override
    public void close() {
        this.closed = true;
        this.lightEngine.clearAllChunkTasks();
        final Level world = this.lightEngine.getWorld();
        if (world instanceof ServerLevel serverLevel) {
            final long[] keys;
            synchronized (this.scalablelux$chunksBeingWorkedOn) {
                this.closed = true;
                if (this.scalablelux$chunksBeingWorkedOn.isEmpty()) {
                    keys = null;
                } else {
                    keys = this.scalablelux$chunksBeingWorkedOn.keySet().toLongArray();
                    this.scalablelux$chunksBeingWorkedOn.clear();
                }
            }
            if (keys != null) {
                for (final long key : keys) {
                    try {
                        ChunkSystemHooks.removeLightTicket(serverLevel, new ChunkPos(CoordinateUtils.getChunkX(key), CoordinateUtils.getChunkZ(key)));
                    } catch (Throwable t) {
                        LOGGER.warn("Failed to release light ticket during close for chunk ({}, {})",
                                CoordinateUtils.getChunkX(key), CoordinateUtils.getChunkZ(key), t);
                    }
                }
            }
        } else {
            synchronized (this.scalablelux$chunksBeingWorkedOn) {
                this.closed = true;
                this.scalablelux$chunksBeingWorkedOn.clear();
            }
        }
        super.close();
    }

    @Override
    protected void updateChunkStatus(ChunkPos pos) {
        // Avoid messing with the vanilla light engine state
    }

    @Override
    public CompletableFuture<ChunkAccess> initializeLight(ChunkAccess chunk, boolean lighted) {
        // Starlight does not have to do this

        return CompletableFuture.completedFuture(chunk);
    }

    @Override
    public CompletableFuture<ChunkAccess> lightChunk(ChunkAccess chunk, boolean lit) {
        if (this.closed) {
            return CompletableFuture.completedFuture(chunk);
        }
        // Route to new logic to either light or just load the data

        final ChunkPos chunkPos = chunk.getPos();

        return CompletableFuture.supplyAsync(() -> {
            final Boolean[] emptySections = StarLightEngine.getEmptySectionsForChunk(chunk);
            if (!lit) {
                chunk.setLightCorrect(false);
                this.scalablelux$getLightEngine().lightChunk(chunk, emptySections);
                chunk.setLightCorrect(true);
            } else {
                this.scalablelux$getLightEngine().forceLoadInChunkAndCheckEdges(chunk, emptySections);
            }

//            this.chunkMap.releaseLightTicket(chunkPos); // vanilla 1.21 no longer does this
            return chunk;
        }, (runnable) -> {
            this.scalablelux$getLightEngine().scheduleChunkLight(chunkPos, runnable);
            this.tryScheduleUpdate();
        }).whenComplete((final ChunkAccess c, final Throwable throwable) -> {
            if (throwable != null) {
                LOGGER.error("Failed to light chunk " + chunkPos, throwable);
            }
        });
    }

    @Override
    public void tryScheduleUpdate() {
        super.tryScheduleUpdate();
    }

    @Override
    public CompletableFuture<?> waitForPendingTasks(int chunkX, int chunkZ) {
        final CompletableFuture<Void> future = this.lightEngine.syncFuture(chunkX, chunkZ);
        if (!future.isDone() && !this.closed) {
            this.tryScheduleUpdate();
            if (this.lightEngine.needsScheduling() && GlobalExecutors.ENABLED) {
                this.lightEngine.propagateChanges();
            }
        }
        return future;
    }
}
