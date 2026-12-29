package com.techoptimizer.tracking;

import com.techoptimizer.api.IMachineTracker;
import com.techoptimizer.api.LodLevel;
import com.techoptimizer.api.TechModAdapter;
import com.techoptimizer.api.TrackedMachineState;
import com.techoptimizer.api.VisualDecision;
import com.techoptimizer.config.ConfigManager;
import com.techoptimizer.detection.DetectionResult;
import com.techoptimizer.detection.ModDetectionManager;
import com.techoptimizer.lod.LODManager;
import com.techoptimizer.update.AdaptiveUpdateManager;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongArrayList;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.function.Consumer;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.block.entity.BlockEntity;
import org.jspecify.annotations.Nullable;

/**
 * Spatial index and amortized visual-state tracker for tech-mod {@link BlockEntity} instances.
 * <p>
 * Organizes tracked machines by {@link ChunkPos} key ({@code long}) and {@link BlockPos#asLong()}
 * to avoid full-world scans and per-frame allocations.
 */
public final class BlockEntityTracker implements IMachineTracker {
    public static final int DEFAULT_MAX_UPDATES_PER_TICK = 128;
    public static final long DEFAULT_TICK_BUDGET_NANOS = 250_000L; // 0.25 ms

    private final ModDetectionManager detectionManager;
    private final LODManager lodManager;
    private final AdaptiveUpdateManager adaptiveUpdateManager;

    private final Long2ObjectOpenHashMap<LongOpenHashSet> chunkIndex = new Long2ObjectOpenHashMap<>();
    private final Long2ObjectOpenHashMap<TrackedMachineState> byPos = new Long2ObjectOpenHashMap<>();
    private final LongArrayList roundRobinKeys = new LongArrayList();
    private final LongOpenHashSet roundRobinKeySet = new LongOpenHashSet();
    private final Object indexLock = new Object();
    private volatile int trackedCount;

    private volatile double cameraX;
    private volatile double cameraY;
    private volatile double cameraZ;
    private volatile long currentClientTick;

    private int maxUpdatesPerTick = DEFAULT_MAX_UPDATES_PER_TICK;
    private long maxTickBudgetNanos = DEFAULT_TICK_BUDGET_NANOS;
    private int roundRobinCursor = 0;

    public BlockEntityTracker(
        ConfigManager configManager,
        ModDetectionManager detectionManager,
        LODManager lodManager,
        AdaptiveUpdateManager adaptiveUpdateManager
    ) {
        this(detectionManager, lodManager, adaptiveUpdateManager);
    }

    public BlockEntityTracker(
        ModDetectionManager detectionManager,
        LODManager lodManager,
        AdaptiveUpdateManager adaptiveUpdateManager
    ) {
        this.detectionManager = detectionManager;
        this.lodManager = lodManager;
        this.adaptiveUpdateManager = adaptiveUpdateManager;
    }

    public void setCameraPosition(double x, double y, double z) {
        this.cameraX = x;
        this.cameraY = y;
        this.cameraZ = z;
    }

    public void setTickBudget(int maxMachinesPerTick, long maxNanosPerTick) {
        this.maxUpdatesPerTick = Math.max(1, maxMachinesPerTick);
        this.maxTickBudgetNanos = Math.max(1_000L, maxNanosPerTick);
    }

    @Override
    public VisualDecision evaluateBlockEntity(
        BlockEntity blockEntity,
        double cameraX,
        double cameraY,
        double cameraZ,
        boolean inFrustum
    ) {
        if (blockEntity == null) {
            return VisualDecision.FULL;
        }
        return evaluateBlockEntity(blockEntity, detectionManager.detect(blockEntity), cameraX, cameraY, cameraZ, inFrustum);
    }

    public VisualDecision evaluateBlockEntity(
        BlockEntity blockEntity,
        DetectionResult detection,
        double cameraX,
        double cameraY,
        double cameraZ,
        boolean inFrustum
    ) {
        if (blockEntity == null) {
            return VisualDecision.FULL;
        }
        if (detection == null) {
            return VisualDecision.FULL;
        }
        if (this.cameraX != cameraX) {
            this.cameraX = cameraX;
        }
        if (this.cameraY != cameraY) {
            this.cameraY = cameraY;
        }
        if (this.cameraZ != cameraZ) {
            this.cameraZ = cameraZ;
        }

        if (!detection.shouldTrack()) {
            return VisualDecision.FULL;
        }

        TechModAdapter adapter = detection.adapter();
        boolean hasActiveAnimation = adapter == null || safeHasActiveAnimation(adapter, blockEntity);

        BlockPos pos = blockEntity.getBlockPos();
        return evaluateEntry(
            pos.asLong(),
            pos,
            detection,
            cameraX,
            cameraY,
            cameraZ,
            inFrustum,
            false,
            hasActiveAnimation
        );
    }

    /**
     * Evaluates and indexes a machine entry by coordinates and {@link DetectionResult}.
     * Exposed for both runtime callers (with occlusion state) and unit tests.
     */
    public VisualDecision evaluateEntry(
        long posLong,
        BlockPos pos,
        DetectionResult detection,
        double cameraX,
        double cameraY,
        double cameraZ,
        boolean inFrustum,
        boolean occluded,
        boolean hasActiveAnimation
    ) {
        if (detection == null || !detection.shouldTrack()) {
            return VisualDecision.FULL;
        }

        double dx = (pos.getX() + 0.5) - cameraX;
        double dy = (pos.getY() + 0.5) - cameraY;
        double dz = (pos.getZ() + 0.5) - cameraZ;
        double distanceSq = dx * dx + dy * dy + dz * dz;

        long tick = currentClientTick;
        TrackedMachineState existing = getTrackedStateOrNull(posLong);
        LodLevel previousLod = existing != null ? existing.lodLevel() : null;
        LodLevel newLod = lodManager.resolveLod(distanceSq, previousLod, detection.whitelisted(), detection.blacklisted());

        VisualDecision decision = adaptiveUpdateManager.evaluateVisualDecision(
            posLong,
            tick,
            newLod,
            inFrustum,
            occluded,
            detection.whitelisted(),
            hasActiveAnimation
        );

        long lastUpdate = decision.shouldExtractAndSubmit()
            ? tick
            : (existing != null ? existing.lastVisualUpdateTick() : tick);
        boolean effectiveOccluded = occluded
            || (!decision.shouldExtractAndSubmit()
                && inFrustum
                && newLod != LodLevel.SUSPENDED
                && existing != null
                && existing.occluded());
        int interval = decision.effectiveIntervalTicks();

        if (existing != null
            && Double.compare(existing.distanceSq(), distanceSq) == 0
            && existing.lodLevel() == newLod
            && existing.updateIntervalTicks() == interval
            && existing.lastVisualUpdateTick() == lastUpdate
            && existing.visibleInFrustum() == inFrustum
            && existing.occluded() == effectiveOccluded
            && existing.whitelisted() == detection.whitelisted()
            && existing.blacklisted() == detection.blacklisted()
            && existing.category() == detection.category()
            && existing.blockEntityId().equals(detection.blockEntityId())) {
            return decision;
        }

        BlockPos immutablePos = existing != null ? existing.pos() : pos.immutable();
        TrackedMachineState updated = new TrackedMachineState(
            immutablePos,
            detection.blockEntityId(),
            detection.modId(),
            detection.category(),
            distanceSq,
            newLod,
            interval,
            lastUpdate,
            inFrustum,
            effectiveOccluded,
            detection.whitelisted(),
            detection.blacklisted()
        );

        putState(posLong, immutablePos, updated);
        return decision;
    }

    public void updateOcclusion(BlockPos pos, boolean occluded) {
        if (pos == null || trackedCount == 0) {
            return;
        }
        updateOcclusion(pos.asLong(), occluded);
    }

    public void updateOcclusion(long posLong, boolean occluded) {
        if (trackedCount == 0) {
            return;
        }
        synchronized (indexLock) {
            TrackedMachineState existing = byPos.get(posLong);
            if (existing != null && existing.occluded() != occluded) {
                byPos.put(posLong, existing.withVisualDecision(
                    existing.lodLevel(),
                    existing.updateIntervalTicks(),
                    existing.lastVisualUpdateTick(),
                    existing.visibleInFrustum(),
                    occluded
                ));
            }
        }
    }

    public @Nullable TrackedMachineState getTrackedStateOrNull(long posLong) {
        if (trackedCount == 0) {
            return null;
        }
        synchronized (indexLock) {
            return byPos.get(posLong);
        }
    }

    @Override
    public Optional<TrackedMachineState> getTrackedState(BlockPos pos) {
        if (pos == null) {
            return Optional.empty();
        }
        return Optional.ofNullable(getTrackedStateOrNull(pos.asLong()));
    }

    @Override
    public Collection<TrackedMachineState> getAllTrackedStates() {
        if (trackedCount == 0) {
            return List.of();
        }
        synchronized (indexLock) {
            return byPos.isEmpty() ? List.of() : List.copyOf(byPos.values());
        }
    }

    public Collection<TrackedMachineState> getTrackedInChunk(ChunkPos chunkPos) {
        if (chunkPos == null) {
            return List.of();
        }
        return getTrackedInChunk(chunkPos.x(), chunkPos.z());
    }

    public Collection<TrackedMachineState> getTrackedInChunk(int chunkX, int chunkZ) {
        if (trackedCount == 0) {
            return List.of();
        }
        long chunkKey = chunkKey(chunkX, chunkZ);
        synchronized (indexLock) {
            LongOpenHashSet bucket = chunkIndex.get(chunkKey);
            if (bucket == null || bucket.isEmpty()) {
                return List.of();
            }
            List<TrackedMachineState> result = new ArrayList<>(bucket.size());
            for (var it = bucket.longIterator(); it.hasNext(); ) {
                TrackedMachineState s = byPos.get(it.nextLong());
                if (s != null) {
                    result.add(s);
                }
            }
            return result;
        }
    }

    public void removeBlockEntity(BlockPos pos) {
        if (pos == null || trackedCount == 0) {
            return;
        }
        removeBlockEntity(pos.asLong());
    }

    public void removeBlockEntity(long posLong) {
        if (trackedCount == 0) {
            return;
        }
        synchronized (indexLock) {
            if (byPos.remove(posLong) == null) {
                return;
            }
            long chunkKey = chunkKey(BlockPos.getX(posLong) >> 4, BlockPos.getZ(posLong) >> 4);
            LongOpenHashSet bucket = chunkIndex.get(chunkKey);
            if (bucket != null) {
                bucket.remove(posLong);
                if (bucket.isEmpty()) {
                    chunkIndex.remove(chunkKey);
                }
            }
            trackedCount = byPos.size();
        }
    }

    public void removeChunk(int chunkX, int chunkZ) {
        if (trackedCount == 0) {
            return;
        }
        long chunkKey = chunkKey(chunkX, chunkZ);
        synchronized (indexLock) {
            LongOpenHashSet removed = chunkIndex.remove(chunkKey);
            if (removed != null) {
                for (var it = removed.longIterator(); it.hasNext(); ) {
                    byPos.remove(it.nextLong());
                }
                trackedCount = byPos.size();
            }
        }
    }

    @Override
    public void onClientTick(long clientTick) {
        this.currentClientTick = clientTick;
        processAmortizedTick(clientTick);
    }

    /**
     * Incrementally refreshes distance and LOD for a bounded slice of tracked machines
     * within {@link #maxUpdatesPerTick} and {@link #maxTickBudgetNanos}.
     *
     * @return number of tracked machines updated in this slice.
     */
    public int processAmortizedTick(long clientTick) {
        return processAmortizedTick(clientTick, null, null);
    }

    /**
     * Incrementally refreshes distance and LOD for a bounded slice of tracked machines
     * within {@link #maxUpdatesPerTick} and {@link #maxTickBudgetNanos}, optionally pruning
     * stale/removed entries where {@code validityPredicate} returns {@code false}.
     *
     * @return number of tracked machines updated or pruned in this slice.
     */
    public int processAmortizedTick(
        long clientTick,
        @Nullable Predicate<TrackedMachineState> validityPredicate,
        @Nullable Consumer<BlockPos> onPruned
    ) {
        this.currentClientTick = clientTick;
        int total;
        synchronized (indexLock) {
            total = roundRobinKeys.size();
        }
        if (total == 0) {
            return 0;
        }

        long startNanos = System.nanoTime();
        int processed = 0;
        int limit = Math.min(maxUpdatesPerTick, total);

        for (int i = 0; i < limit; i++) {
            if (i > 0 && (System.nanoTime() - startNanos) >= maxTickBudgetNanos) {
                break;
            }

            long posKey;
            TrackedMachineState state;
            synchronized (indexLock) {
                if (roundRobinKeys.isEmpty()) {
                    break;
                }
                if (roundRobinCursor >= roundRobinKeys.size()) {
                    roundRobinCursor = 0;
                }
                posKey = roundRobinKeys.getLong(roundRobinCursor);
                state = byPos.get(posKey);
                if (state == null) {
                    // Lazy compaction of removed entries in O(1) swap-remove.
                    int lastIdx = roundRobinKeys.size() - 1;
                    roundRobinKeys.set(roundRobinCursor, roundRobinKeys.getLong(lastIdx));
                    roundRobinKeys.removeLong(lastIdx);
                    roundRobinKeySet.remove(posKey);
                    continue;
                }
                roundRobinCursor++;
            }

            BlockPos pos = state.pos();
            if (validityPredicate != null && !validityPredicate.test(state)) {
                removeBlockEntity(posKey);
                if (onPruned != null) {
                    onPruned.accept(pos);
                }
                processed++;
                continue;
            }

            double dx = (pos.getX() + 0.5) - cameraX;
            double dy = (pos.getY() + 0.5) - cameraY;
            double dz = (pos.getZ() + 0.5) - cameraZ;
            double distanceSq = dx * dx + dy * dy + dz * dz;

            LodLevel newLod = lodManager.resolveLod(
                distanceSq,
                state.lodLevel(),
                state.whitelisted(),
                state.blacklisted()
            );
            int interval = adaptiveUpdateManager.getEffectiveIntervalTicks(newLod);

            if (Double.compare(state.distanceSq(), distanceSq) != 0
                || state.lodLevel() != newLod
                || state.updateIntervalTicks() != interval) {
                updateExistingState(posKey, distanceSq, newLod, interval);
            }
            processed++;
        }

        return processed;
    }

    @Override
    public void clear() {
        synchronized (indexLock) {
            chunkIndex.clear();
            byPos.clear();
            roundRobinKeys.clear();
            roundRobinKeySet.clear();
            roundRobinCursor = 0;
            trackedCount = 0;
        }
    }

    int getRoundRobinQueueSize() {
        synchronized (indexLock) {
            return roundRobinKeys.size();
        }
    }

    public int getTrackedCount() {
        return trackedCount;
    }

    public int getChunkCount() {
        synchronized (indexLock) {
            return chunkIndex.size();
        }
    }

    private void putState(long posLong, BlockPos pos, TrackedMachineState state) {
        synchronized (indexLock) {
            boolean isNew = byPos.put(posLong, state) == null;
            if (isNew) {
                long chunkKey = chunkKey(pos.getX() >> 4, pos.getZ() >> 4);
                LongOpenHashSet bucket = chunkIndex.get(chunkKey);
                if (bucket == null) {
                    bucket = new LongOpenHashSet();
                    chunkIndex.put(chunkKey, bucket);
                }
                bucket.add(posLong);
                if (roundRobinKeySet.add(posLong)) {
                    roundRobinKeys.add(posLong);
                }
                trackedCount = byPos.size();
            }
        }
    }

    private void updateExistingState(long posLong, double distanceSq, LodLevel newLod, int interval) {
        synchronized (indexLock) {
            TrackedMachineState current = byPos.get(posLong);
            if (current == null) {
                return;
            }
            if (Double.compare(current.distanceSq(), distanceSq) == 0
                && current.lodLevel() == newLod
                && current.updateIntervalTicks() == interval) {
                return;
            }
            byPos.put(posLong, new TrackedMachineState(
                current.pos(),
                current.blockEntityId(),
                current.modId(),
                current.category(),
                distanceSq,
                newLod,
                interval,
                current.lastVisualUpdateTick(),
                current.visibleInFrustum(),
                current.occluded(),
                current.whitelisted(),
                current.blacklisted()
            ));
        }
    }

    private static long chunkKey(int chunkX, int chunkZ) {
        return ((long) chunkX & 0xFFFFFFFFL) | (((long) chunkZ & 0xFFFFFFFFL) << 32);
    }

    private static boolean safeHasActiveAnimation(TechModAdapter adapter, BlockEntity blockEntity) {
        try {
            return adapter.hasActiveVisualAnimation(blockEntity);
        } catch (Throwable ignored) {
            return true;
        }
    }
}
